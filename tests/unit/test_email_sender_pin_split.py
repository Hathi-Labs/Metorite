"""The sender pin is asked after the commit, with no session open.

Spec: ``email_app_master_plan.md`` §10.4.6, "EM-T4a-3", item 8 (task 6488).
Before item 8, ``runner._apply_and_log_match`` asked the model whether a
sender may be pinned to a rule INSIDE the block that applied the rule. That
block then held its message rows, and one database connection, for the whole
model call.

R7 fences:

* ``email-sender-pin-no-session-across-the-ask``. The watched model sees zero
  open blocks in the rules job, in "Process past emails" and in the Apply of
  one mail, and no two blocks are open at once. A companion plants the ask in
  a block and shows that the fence fails.
* ``email-sender-pin-current-mail-counts-once``. The bar is the bar of before:
  five different messages, and the current one is one of them. Hermetic for
  each caller, and R8 with the real SQL.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_sender_pin_split.py -v -rs
"""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

pytest.importorskip("sqlalchemy")

import acb_llm
import acb_llm.context as llm_context
import structlog
from acb_auth import UserContext
from acb_common.db import BackgroundSlotTimeout
from gateway.routes.email.automation import engine as engine_mod
from gateway.routes.email.automation import learning as learning_mod
from gateway.routes.email.automation import rules as rules_mod
from gateway.routes.email.automation import runner as runner_mod
from sqlalchemy import text
from sqlalchemy.exc import TimeoutError as PoolTimeout

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_automation_tenancy import (
    _BY_ACCOUNT,
    _DC_ACC,
    _DC_OWNER,
    _b1_env,
    _b1_row,
    _bound,
    _dc_provider,
    _FakeProvider,
    _isolated,
    _patch_providers,
    _rows,
    _scalar,
    _seed_message,
    _watch_sessions,
    decide_env,  # noqa: F401  (a fixture)
)
from tests.unit.test_email_decide_questions import FakeDecide
from tests.unit.test_email_scheduler_tenancy import (
    _assert_non_priv,
    _count_as,
    _seed_account,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_SENDER = "billing@vendor-b1.test"  # the sender of ``_b1_row``
_RULE = {"id": "r-news", "name": "Newsletter", "enabled": True,
         "instructions": "newsletters", "system_type": None, "automated": True,
         "actions": [{"type": "LABEL", "label": "Newsletter"}]}
_CURRENT = "m-b1"  # the id of ``_b1_row``
_BAR = 5


def test_the_bar_did_not_change() -> None:
    assert learning_mod._AUTO_LEARN_MIN_CONSISTENT == _BAR


class _World:
    """The few tables that the pin reads and writes. The log holds what the
    apply inserts, so the count of the current mail is the real question."""

    def __init__(self, *, before: int, rerun: bool = False) -> None:
        self.log: list[tuple[str, str, str]] = [
            (_RULE["id"], f"old-{i}", "APPLIED") for i in range(before)]
        if rerun:
            self.log.append((_RULE["id"], _CURRENT, "APPLIED"))
        self.stamped = False
        self.correspondent = False
        self.patterns: list[SimpleNamespace] = []
        self.pins: list[dict] = []
        self.db = AsyncMock()
        self.db.execute = AsyncMock(side_effect=self._execute)

    def teach(self, *, rule: str = "r-other", exclude: bool = False) -> None:
        """An act of the member on a pattern of the sender."""
        self.patterns.append(SimpleNamespace(
            rule_id=rule, exclude=exclude, source="FIX",
            created_at=datetime.now(UTC), approved_at=None, rejected_at=None))

    async def _execute(self, stmt, params=None):
        sql, params = str(stmt), params or {}
        many: list = []
        one = SimpleNamespace(
            user_id=_DC_OWNER, email_address="box@t4a2.test",
            provider="microsoft", credentials_encrypted="x",
            cold_email_blocker="OFF", multi_rule_execution=False,
            org_domains=None, categories=["Newsletter"], folder="inbox", c=1)
        if "INSERT INTO email_executed_rules" in sql:
            if "status" in params:
                self.log.append((params["rid"], params["mid"], params["status"]))
        elif "COUNT(DISTINCT message_id)" in sql:
            ids: dict[str, set] = {}
            for rid, mid, status in self.log:
                if status == "APPLIED":
                    ids.setdefault(rid, set()).add(mid)
            many = [SimpleNamespace(rule_id=r, n=len(m)) for r, m in ids.items()]
        elif "SELECT subject, snippet" in sql:
            many = [SimpleNamespace(subject="Weekly", snippet="news")] * 4
        elif "categories &&" in sql:
            one = SimpleNamespace() if self.correspondent else None
        elif "INSERT INTO email_rule_patterns" in sql:
            self.pins.append(params)
            self.teach(rule=params["rid"])
        elif "rejected_at IS NOT NULL" in sql:
            # The guard of the upsert reads the rule and the value only, and
            # not the kind of the pattern.
            one = next((q for q in self.patterns if q.rejected_at is not None
                        and q.rule_id == params["rid"]), None)
        elif "FROM email_rule_patterns" in sql:
            many = list(self.patterns)
        elif "SELECT name, system_type, one_time FROM email_rules" in sql:
            one = SimpleNamespace(name="Newsletter", system_type=None)
        elif "SET rules_processed_at" in sql:
            self.stamped = True
        elif "FROM email_messages" in sql and "SELECT" in sql:
            many, one = [_b1_row()], SimpleNamespace(
                **{**vars(_b1_row()), **vars(one)})
        return MagicMock(fetchall=MagicMock(return_value=many),
                         fetchone=MagicMock(return_value=one),
                         scalar=MagicMock(return_value="pm-b1"))


def _watch(monkeypatch, open_now, *, always: bool = True, on_ask=None,
           raises: BaseException | None = None) -> list[tuple[str, int]]:
    """Watch both model leaves. Returns ``(leaf, open blocks)`` of each ASK OF
    THE PIN. The other calls answer that the first rule fits."""
    asks: list[tuple[str, int]] = []
    fake = FakeDecide(by_key={"always": 0.95 if always else 0.1}, p=0.92)

    async def _pin_ask(leaf: str) -> None:
        asks.append((leaf, open_now()))
        if on_ask is not None:
            await on_ask()
        if raises is not None:
            raise raises

    async def _decide(state, questions, **kw):
        if "always" in questions:
            await _pin_ask("decide")
        return await fake(state, questions, **kw)

    async def _completion(model=None, messages=None, **kw):
        reply = ('{"index": 0, "reason": "fits", "matches": [{"index": 0, '
                 '"reason": "fits", "primary": true}], "status": "DONE"}')
        if "should ALWAYS be filed" in str(messages):
            await _pin_ask("completion")
            reply = json.dumps({"always": always, "why": "w"})
        msg = SimpleNamespace(content=reply)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)]), model

    monkeypatch.setattr(acb_llm, "decide", _decide)
    monkeypatch.setattr(llm_context, "acompletion_with_fallback", _completion)
    return asks


async def _process_past() -> None:
    await runner_mod._process_past_emails_job(
        _DC_ACC, None, None, 10, False, _DC_OWNER, skip_processed=False)


async def _run_message() -> None:
    answer = await runner_mod.run_rules_on_message(
        runner_mod.RuleRunMessageRequest(
            account_id=_DC_ACC, message_id=_CURRENT, is_test=False),
        user=MagicMock(spec=UserContext, email=_DC_OWNER))
    assert answer["applied"] is True and answer["applied_rules"] == ["Newsletter"]


#: Each caller of the one apply.
_CALLERS = {
    "rules-job": lambda: runner_mod._run_rules_job(
        _DC_ACC, 50, False, "scheduler"),
    "process-past": _process_past,
    "run-message": _run_message,
}


def _env(monkeypatch, clear, *, before: int = _BAR - 1, mode: str = "off",
         rerun: bool = False, fail=None, **watch):
    """One caller over one new mail that matches the Newsletter rule. The apply,
    the audit row, the stamp and the learner are the real ones."""
    real = {n: getattr(runner_mod, n)
            for n in ("_apply_matches", "_stamp_processed_watermark")}
    _b1_env(monkeypatch, clear, "off")
    for name, fn in real.items():
        monkeypatch.setattr(runner_mod, name, fn)
    monkeypatch.setenv("DECIDE_FEATURE_MODES",
                       "" if mode == "off" else f"email.sender_pin={mode}")
    clear()
    world = _World(before=before, rerun=rerun)
    state = {"open": 0, "opens": 0, "most": 0}

    @asynccontextmanager
    async def _ts():
        state["opens"] += 1
        if fail is not None and fail(world, state["opens"]):
            raise fail(world, state["opens"])
        state["open"] += 1
        state["most"] = max(state["most"], state["open"])
        try:
            yield world.db
        finally:
            state["open"] -= 1

    _watch_sessions(monkeypatch, state, world.db, double=_ts)
    match = {"rule": _RULE, "reason": "fits", "source": "ai"}
    monkeypatch.setattr(engine_mod, "_load_rules", AsyncMock(return_value=[_RULE]))
    monkeypatch.setattr(rules_mod, "_load_rules", AsyncMock(return_value=[_RULE]))
    monkeypatch.setattr(rules_mod, "resolve_self", AsyncMock(
        return_value=SimpleNamespace(address="box@t4a2.test",
                                     self_addresses=frozenset())))
    # EM-T4a-4 owns the match ask of these two callers, so it is no part here.
    monkeypatch.setattr(runner_mod, "_match_email_to_rule",
                        AsyncMock(return_value=match))
    monkeypatch.setattr(runner_mod, "classify_matches",
                        AsyncMock(return_value=[match]))
    monkeypatch.setattr(runner_mod, "_apply_rule_actions",
                        AsyncMock(return_value=["LABEL"]))
    monkeypatch.setattr(runner_mod, "_assert_account_owner", AsyncMock())
    monkeypatch.setattr(runner_mod, "_account_self_email",
                        AsyncMock(return_value="box@t4a2.test"))
    monkeypatch.setattr(runner_mod, "_download_past_range",
                        AsyncMock(return_value=None))
    monkeypatch.setattr(runner_mod, "_project_thread_status_for_backfill",
                        AsyncMock())
    _dc_provider(monkeypatch)
    asks = _watch(monkeypatch, lambda: state["open"], **watch)
    return world, state, asks


def _landed(world: _World) -> None:
    """The rule result: one audit row of the current mail, and the stamp."""
    assert world.log[-1] == (_RULE["id"], _CURRENT, "APPLIED")
    assert world.stamped


_LEAVES = {"off": {"completion"}, "shadow": {"completion", "decide"},
           "on": {"decide"}}


@pytest.mark.parametrize("mode", sorted(_LEAVES))
@pytest.mark.parametrize("caller", sorted(_CALLERS))
async def test_the_pin_ask_runs_with_no_session_open(
    caller, mode, monkeypatch, decide_env,  # noqa: F811
):
    """R7 fence ``email-sender-pin-no-session-across-the-ask``."""
    world, state, asks = _env(monkeypatch, decide_env, mode=mode)
    await _CALLERS[caller]()
    assert {leaf for leaf, _n in asks} == _LEAVES[mode]
    assert [n for _leaf, n in asks] == [0] * len(asks), (
        f"a session was open during the ask of the pin: {asks}")
    assert state["most"] == 1, "two sessions were open at once"
    assert [p["val"] for p in world.pins] == [_SENDER]
    assert world.pins[0]["rid"] == _RULE["id"] and world.pins[0]["src"] == "AI"
    _landed(world)


async def test_the_ask_starts_after_the_stamp(monkeypatch, decide_env):  # noqa: F811
    """The block of the mail is over when the ask starts, with its audit row
    and its stamp. So a restart during the ask loses neither."""
    seen: list[tuple[bool, int]] = []

    async def _note() -> None:
        seen.append((world.stamped, len(world.log)))

    world, _state, _asks = _env(monkeypatch, decide_env, on_ask=_note)
    await _CALLERS["rules-job"]()
    assert seen == [(True, _BAR)]


async def test_the_fence_can_fail(monkeypatch, decide_env):  # noqa: F811
    """The plant is the shape before item 8: the learner inside a block."""
    _world, state, asks = _env(monkeypatch, decide_env, before=_BAR)
    pin = learning_mod.SenderPin(_DC_ACC, _SENDER, _RULE, _CURRENT, "t-b1")
    async with runner_mod._tenant_session():
        await learning_mod.learn_sender_pin(pin)
    assert asks == [("completion", 1)]
    assert state["most"] == 2


@pytest.mark.parametrize(("before", "rerun", "pinned"), [
    (0, False, False),
    (_BAR - 2, False, False),  # 4 with the current mail: one below the bar
    (_BAR - 1, False, True),   # 5 with the current mail: at the bar
    (_BAR, False, True),       # above the bar
    (_BAR - 2, True, False),   # 4 mails, the current one applied twice
    (_BAR - 1, True, True),
])
@pytest.mark.parametrize("caller", sorted(_CALLERS))
async def test_the_current_mail_counts_once(
    caller, before, rerun, pinned, monkeypatch, decide_env,  # noqa: F811
):
    """R7 fence ``email-sender-pin-current-mail-counts-once``. Below the bar
    there is no ask at all, so no model call is paid."""
    world, _state, asks = _env(monkeypatch, decide_env, before=before, rerun=rerun)
    await _CALLERS[caller]()
    assert len(asks) == int(pinned)
    assert len(world.pins) == int(pinned)
    _landed(world)


@pytest.mark.parametrize("mode", ["off", "shadow", "on"])
@pytest.mark.parametrize("error", [
    RuntimeError("the model is down"), TimeoutError(),
    engine_mod.LLMUnavailable("down")], ids=["down", "timeout", "unavailable"])
async def test_a_failed_ask_costs_only_the_pin(
    mode, error, monkeypatch, decide_env,  # noqa: F811
):
    world, _state, asks = _env(monkeypatch, decide_env, mode=mode, raises=error)
    with structlog.testing.capture_logs() as caps:
        await _CALLERS["rules-job"]()
    assert asks and world.pins == []
    _landed(world)
    assert not [c for c in caps if c["event"] == "email.run_rules_failed"]


async def test_a_no_writes_no_pin(monkeypatch, decide_env):  # noqa: F811
    world, _state, asks = _env(monkeypatch, decide_env, always=False)
    await _CALLERS["rules-job"]()
    assert len(asks) == 1 and world.pins == []
    _landed(world)


async def test_a_restart_during_the_ask_costs_only_the_pin(
    monkeypatch, decide_env,  # noqa: F811
):
    world, _state, _asks = _env(
        monkeypatch, decide_env, raises=asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        await _CALLERS["rules-job"]()
    assert world.pins == []
    _landed(world)


@pytest.mark.parametrize("error", [
    BackgroundSlotTimeout(4, 30.0), PoolTimeout("full")], ids=["gate", "pool"])
@pytest.mark.parametrize(("where", "times", "asked", "pinned"), [
    ("read", 1, 0, 0), ("write", 1, 1, 1), ("write", 2, 1, 0)])
async def test_no_connection_costs_only_the_pin(
    where, times, asked, pinned, error, monkeypatch, decide_env,  # noqa: F811
):
    """The read gets one try. The write follows a paid ask, so it gets two."""
    left = [times]

    def _fail(world, _n):
        # Called twice for a block that fails: to ask, and to raise.
        after = world.stamped and (bool(asks) == (where == "write"))
        if not after or left[0] <= 0:
            return None
        left[0] -= 0.5
        return error

    asks: list = []
    world, _state, seen = _env(monkeypatch, decide_env, fail=_fail,
                               on_ask=AsyncMock(side_effect=lambda: asks.append(1)))
    await _CALLERS["run-message"]()
    assert (len(seen), len(world.pins)) == (asked, pinned)
    _landed(world)


@pytest.mark.parametrize("act", [
    "taught", "excluded", "rejected", "conversation", "undone", "other-rule"])
async def test_an_act_of_the_member_during_the_ask_wins(
    act, monkeypatch, decide_env,  # noqa: F811
):
    async def _act() -> None:
        if act == "taught":
            world.teach()
        elif act == "excluded":
            world.teach(rule=_RULE["id"], exclude=True)
        elif act == "rejected":
            world.patterns[0].rejected_at = datetime.now(UTC)
        elif act == "conversation":
            world.correspondent = True
        elif act == "undone":
            world.log[0] = (_RULE["id"], "old-0", "UNDONE")
        else:
            world.log.append(("r-other", "new-1", "APPLIED"))

    world, _state, asks = _env(monkeypatch, decide_env, on_ask=_act)
    if act == "rejected":
        world.teach(rule="r-other")
    with structlog.testing.capture_logs() as caps:
        await _CALLERS["rules-job"]()
    assert len(asks) == 1 and world.pins == []
    assert [c["event"] for c in caps if "auto_learn_pin" in c["event"]] == [
        "email.auto_learn_pin_not_written"]


@pytest.mark.parametrize(("rule", "exclude", "rejected", "pinned"), [
    (_RULE["id"], True, False, False),  # "never this rule for this sender"
    (_RULE["id"], True, True, False),   # rejected: the upsert refuses it too
    (_RULE["id"], False, True, False),
    ("r-other", True, False, True),     # it is about another rule
    ("r-other", False, True, True),
])
@pytest.mark.parametrize("caller", sorted(_CALLERS))
async def test_a_no_saved_during_the_apply_refuses_the_pin(
    caller, rule, exclude, rejected, pinned, monkeypatch, decide_env,  # noqa: F811
):
    """The job read its patterns before the apply, so it still matched the
    rule. The first read of the learner sees the "no" and pays no ask."""
    world, _state, asks = _env(monkeypatch, decide_env)

    async def _apply(*_a, **_kw):
        world.teach(rule=rule, exclude=exclude)
        if rejected:
            world.patterns[-1].rejected_at = datetime.now(UTC)
        return ["LABEL"]

    monkeypatch.setattr(runner_mod, "_apply_rule_actions", _apply)
    await _CALLERS[caller]()
    assert (len(asks), len(world.pins)) == (int(pinned), int(pinned))
    _landed(world)


async def test_a_failure_log_holds_no_sender(monkeypatch, decide_env):  # noqa: F811
    world, _state, _asks = _env(monkeypatch, decide_env)
    monkeypatch.setattr(learning_mod, "_upsert_rule_pattern", AsyncMock(
        side_effect=RuntimeError(f"insert failed for {_SENDER}")))
    with structlog.testing.capture_logs() as caps:
        await _CALLERS["rules-job"]()
    _landed(world)
    [line] = [c for c in caps if c["event"] == "email.auto_learn_pattern_failed"]
    assert line["error_type"] == "RuntimeError" and _SENDER not in str(line)


# ── R8 ──────────────────────────────────────────────────────────────────────


@_DB_GATE
class TestTheSenderPinOnPostgres:
    """On a real Postgres, as the non-owner role ``acb_app_h3rls`` under FORCE
    RLS. Only the provider and the two model leaves are fakes."""

    _FROM = "weekly@list.test"

    def _seed(self, p, *, before: int, new: int = 1) -> SimpleNamespace:
        """``before`` mails of the sender that the rule took, and ``new`` mails
        that no run has seen. Org B holds all of it."""
        acc = _seed_account(p.admin_engine, org=p.org_b, owner="b@pin.test")
        now = datetime.now(UTC)
        with p.admin_engine.begin() as c:
            rid = str(c.execute(text(
                "INSERT INTO email_rules (account_id, name, instructions, "
                "enabled, created_at, organization_id) VALUES "
                "(CAST(:a AS uuid), 'Newsletter', 'newsletters', true, :c, "
                "CAST(:o AS uuid)) RETURNING id"),
                {"a": acc, "c": now - timedelta(days=30), "o": p.org_b}).scalar_one())
            c.execute(text(
                "INSERT INTO email_actions (rule_id, type, label, organization_id) "
                "VALUES (CAST(:r AS uuid), 'LABEL', 'Newsletter', CAST(:o AS uuid))"),
                {"r": rid, "o": p.org_b})
        for i in range(before):
            mid = _seed_message(p.admin_engine, org=p.org_b, account_id=acc,
                                sender=self._FROM, thread_id=f"old{i}-{acc}",
                                received_at=now - timedelta(days=2 + i))
            self._applied(p, acc, rid, mid)
            with p.admin_engine.begin() as c:
                c.execute(text("UPDATE email_messages SET rules_processed_at = "
                               "now() WHERE id = CAST(:m AS uuid)"), {"m": mid})
        fresh = [_seed_message(p.admin_engine, org=p.org_b, account_id=acc,
                               sender=self._FROM, thread_id=f"new{i}-{acc}",
                               received_at=now - timedelta(minutes=i))
                 for i in range(new)]
        return SimpleNamespace(acc=acc, rule=rid, fresh=fresh)

    def _applied(self, p, acc: str, rid: str, mid: str) -> None:
        with p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO email_executed_rules (account_id, rule_id, "
                "rule_name, message_id, from_address, status, organization_id) "
                "VALUES (CAST(:a AS uuid), CAST(:r AS uuid), 'Newsletter', "
                "CAST(:m AS uuid), :f, 'APPLIED', CAST(:o AS uuid))"),
                {"a": acc, "r": rid, "m": mid, "f": self._FROM, "o": p.org_b})

    @staticmethod
    def _world(monkeypatch, **watch) -> tuple[dict, list]:
        """The real sessions, counted, with the model and the provider faked."""
        state = {"open": 0, "most": 0}
        real = learning_mod._tenant_session

        @asynccontextmanager
        async def _counted(*a, **kw):
            async with real(*a, **kw) as db:
                state["open"] += 1
                state["most"] = max(state["most"], state["open"])
                try:
                    yield db
                finally:
                    state["open"] -= 1

        _watch_sessions(monkeypatch, state, None, double=_counted)
        _patch_providers(monkeypatch, _FakeProvider())
        return state, _watch(monkeypatch, lambda: state["open"], **watch)

    @staticmethod
    def _pins(p, acc: str) -> list[dict]:
        return [dict(r) for r in _rows(
            p.admin_engine, "SELECT rule_id::text AS rule, value, exclude, "
            "source, organization_id::text AS org FROM email_rule_patterns "
            f"{_BY_ACCOUNT} ORDER BY source", {"a": acc})]

    @pytest.mark.parametrize(("before", "pinned"), [
        (_BAR - 2, False), (_BAR - 1, True), (_BAR, True)])
    async def test_the_pin_lands_in_b_at_the_bar(
        self, before, pinned, promoted, app_engine, monkeypatch, decide_env,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        p = promoted
        s = self._seed(p, before=before)
        state, asks = self._world(monkeypatch)
        async with tenant_engine_scope(
                p.app_url.render_as_string(hide_password=False)):
            with _bound(p.org_b):
                await runner_mod._run_rules_job(s.acc, 50, False, "scheduler")
        assert asks == ([("completion", 0)] if pinned else [])
        assert state["most"] == 1, "two sessions were open at once"
        assert self._pins(p, s.acc) == ([{
            "rule": s.rule, "value": self._FROM, "exclude": False,
            "source": "AI", "org": p.org_b}] if pinned else [])
        _isolated(p, "email_rule_patterns", s.acc, expect_b=int(pinned))
        _isolated(p, "email_executed_rules", s.acc, expect_b=before + 1)
        stamped = ("SELECT count(*) FROM email_messages "
                   f"{_BY_ACCOUNT} AND rules_processed_at IS NOT NULL")
        assert _count_as(p.app_url, p.org_b, stamped, {"a": s.acc}) == before + 1
        assert _count_as(p.app_url, p.org_a, stamped, {"a": s.acc}) == 0

    async def test_a_mail_applied_twice_counts_once(
        self, promoted, app_engine, monkeypatch, decide_env,  # noqa: F811
    ):
        """Four mails, and the new one already has an audit row."""
        _assert_non_priv(app_engine)
        p = promoted
        s = self._seed(p, before=_BAR - 2)
        self._applied(p, s.acc, s.rule, s.fresh[0])
        _state, asks = self._world(monkeypatch)
        async with tenant_engine_scope(
                p.app_url.render_as_string(hide_password=False)):
            with _bound(p.org_b):
                await runner_mod._run_rules_job(s.acc, 50, False, "scheduler")
        _isolated(p, "email_executed_rules", s.acc, expect_b=_BAR)
        assert asks == [] and self._pins(p, s.acc) == []

    async def test_the_next_mail_of_the_run_sees_the_pin(
        self, promoted, app_engine, monkeypatch, decide_env,  # noqa: F811
    ):
        """Three new mails in one run. The first one reaches the bar, and the
        pin then decides the other two, so there is one ask."""
        _assert_non_priv(app_engine)
        p = promoted
        s = self._seed(p, before=_BAR - 1, new=3)
        _state, asks = self._world(monkeypatch)
        async with tenant_engine_scope(
                p.app_url.render_as_string(hide_password=False)):
            with _bound(p.org_b):
                await runner_mod._run_rules_job(s.acc, 50, False, "scheduler")
        assert len(asks) == 1 and len(self._pins(p, s.acc)) == 1
        sources = [r["match_source"] for r in _rows(
            p.admin_engine, "SELECT match_source FROM email_executed_rules "
            f"{_BY_ACCOUNT} AND match_source IS NOT NULL", {"a": s.acc})]
        assert sources.count("ai") == 1 and len(sources) == 3, sources

    async def test_a_failed_ask_leaves_the_rule_result(
        self, promoted, app_engine, monkeypatch, decide_env,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        p = promoted
        s = self._seed(p, before=_BAR - 1)
        _state, asks = self._world(monkeypatch, raises=RuntimeError("down"))
        async with tenant_engine_scope(
                p.app_url.render_as_string(hide_password=False)):
            with _bound(p.org_b):
                await runner_mod._run_rules_job(s.acc, 50, False, "scheduler")
        assert len(asks) == 1 and self._pins(p, s.acc) == []
        _isolated(p, "email_executed_rules", s.acc, expect_b=_BAR)
        assert _scalar(p.admin_engine, "SELECT rules_processed_at FROM "
                       "email_messages WHERE id = CAST(:m AS uuid)",
                       {"m": s.fresh[0]}) is not None

    async def test_a_fix_during_the_ask_wins(
        self, promoted, app_engine, monkeypatch, decide_env,  # noqa: F811
    ):
        """The member says "never this rule for this sender" while the model
        thinks. The upsert of the learner would delete that pattern."""
        _assert_non_priv(app_engine)
        p = promoted
        s = self._seed(p, before=_BAR - 1)

        async def _fix() -> None:
            async with learning_mod._tenant_session() as db:
                assert await rules_mod._upsert_rule_pattern(
                    db, s.acc, s.rule, self._FROM, True, "FIX", "no", None, None)

        _state, asks = self._world(monkeypatch, on_ask=_fix)
        async with tenant_engine_scope(
                p.app_url.render_as_string(hide_password=False)):
            with _bound(p.org_b):
                await runner_mod._run_rules_job(s.acc, 50, False, "scheduler")
        assert len(asks) == 1
        assert [(r["source"], r["exclude"]) for r in self._pins(p, s.acc)] == [
            ("FIX", True)]

    @pytest.mark.parametrize(("exclude", "rejected"), [
        (True, False), (True, True), (False, True)])
    async def test_a_no_saved_during_the_apply_stays(
        self, exclude, rejected, promoted, app_engine, monkeypatch, decide_env,  # noqa: F811
    ):
        """The member says no while the job applies the rule, after its pattern
        read. The row stays as it is, and there is no ask."""
        _assert_non_priv(app_engine)
        p = promoted
        s = self._seed(p, before=_BAR - 1)
        _state, asks = self._world(monkeypatch)
        real = runner_mod._apply_rule_actions

        async def _apply(*a, **kw):
            with p.admin_engine.begin() as c:
                c.execute(text(
                    "INSERT INTO email_rule_patterns (account_id, rule_id, "
                    "pattern_type, value, exclude, source, rejected_at, "
                    "organization_id) VALUES (CAST(:a AS uuid), "
                    "CAST(:r AS uuid), 'FROM', :v, :x, 'FIX', "
                    "CASE WHEN :rej THEN now() END, CAST(:o AS uuid))"),
                    {"a": s.acc, "r": s.rule, "v": self._FROM, "x": exclude,
                     "rej": rejected, "o": p.org_b})
            return await real(*a, **kw)

        monkeypatch.setattr(runner_mod, "_apply_rule_actions", _apply)
        async with tenant_engine_scope(
                p.app_url.render_as_string(hide_password=False)):
            with _bound(p.org_b):
                await runner_mod._run_rules_job(s.acc, 50, False, "scheduler")
        assert asks == []
        assert [(r["source"], r["exclude"]) for r in self._pins(p, s.acc)] == [
            ("FIX", exclude)]
        assert _scalar(p.admin_engine, "SELECT rejected_at IS NOT NULL FROM "
                       f"email_rule_patterns {_BY_ACCOUNT}", {"a": s.acc}
                       ) is rejected
        _isolated(p, "email_executed_rules", s.acc, expect_b=_BAR)

    @pytest.mark.parametrize("same_moment", [False, True])
    async def test_two_runs_at_once_leave_one_pin(
        self, same_moment, promoted, app_engine, monkeypatch, decide_env,  # noqa: F811
    ):
        """Both runs ask about the sender at the same time. With
        ``same_moment`` both also pass the look of the write block before
        either one writes, so only the unique index decides."""
        _assert_non_priv(app_engine)
        p = promoted
        s = self._seed(p, before=_BAR)

        def _meeting():
            inside, both = [], asyncio.Event()

            async def _meet() -> None:
                inside.append(1)
                if len(inside) == 2:
                    both.set()
                await asyncio.wait_for(both.wait(), 30)
            return _meet

        _state, asks = self._world(monkeypatch, on_ask=_meeting())
        if same_moment:
            real, meet = learning_mod._upsert_rule_pattern, _meeting()

            async def _write(*a, **kw):
                await meet()
                return await real(*a, **kw)
            monkeypatch.setattr(learning_mod, "_upsert_rule_pattern", _write)
        pin = learning_mod.SenderPin(
            s.acc, self._FROM, {**_RULE, "id": s.rule}, s.fresh[0], None)
        async with tenant_engine_scope(
                p.app_url.render_as_string(hide_password=False)):
            with _bound(p.org_b), structlog.testing.capture_logs() as caps:
                await asyncio.wait_for(asyncio.gather(
                    learning_mod.learn_sender_pin(pin),
                    learning_mod.learn_sender_pin(pin)), 60)
        assert len(asks) == 2, "the two runs did not overlap"
        assert not [c for c in caps
                    if c["event"] == "email.auto_learn_pattern_failed"], caps
        assert [r["source"] for r in self._pins(p, s.acc)] == ["AI"]
        _isolated(p, "email_rule_patterns", s.acc, expect_b=1)
