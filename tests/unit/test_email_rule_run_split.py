"""The rules job runs the acts of a rule in short blocks.

Spec: ``email_app_master_plan.md`` §10.4.6, "PR 4, the design" (EM-T4a-3
PR 4a, task 6488, items 1 and 2). Before PR 4a, one block held each provider
call, each template ask and each webhook of a mail. A restart in the middle
lost every local write of the block, and the next cycle ran each act again.

R7 fences:

* ``email-rule-run-no-session-across-io``. Each act sees zero open blocks, and
  no two blocks are open at once. A companion plants an act in a block.
* ``email-rule-run-no-second-act``. A reply draft, a forward and a webhook do
  not run again after a stop, and two jobs at once send one webhook.
* ``email-rule-run-keeps-the-new-id``. Each move keeps the id that the
  provider gave, for the next act, the next rule, the audit row and Undo.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_rule_run_split.py -v -rs
"""
from __future__ import annotations

import asyncio
import copy
import json
import uuid
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

pytest.importorskip("sqlalchemy")

import acb_llm.context as llm_context
import httpx
import structlog
from acb_common.db import BackgroundSlotTimeout
from gateway.reach import requests as reach_requests
from gateway.routes.email.automation import actions as actions_mod
from gateway.routes.email.automation import analytics as analytics_mod
from gateway.routes.email.automation import engine as engine_mod
from gateway.routes.email.automation import replyzero as replyzero_mod
from gateway.routes.email.automation import rule_run as run_mod
from gateway.routes.email.automation import runner as runner_mod
from gateway.routes.email.provider_errors import MESSAGE_GONE_DETAIL
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_automation_tenancy import (
    _BY_ACCOUNT,
    _DC_ACC,
    _DC_OWNER,
    _b1_env,
    _b1_row,
    _bound,
    _count_as,
    _isolated,
    _patch_providers,
    _rows,
    _seed_message,
    _Store,
    _watch_sessions,
    decide_env,  # noqa: F401  (a fixture)
)
from tests.unit.test_email_scheduler_tenancy import _assert_non_priv, _seed_account
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

_MID, _OLD = "m-b1", "pm-b1"  # the ids of ``_b1_row``
_NO_CONNECTION = pytest.mark.parametrize("error", [
    BackgroundSlotTimeout(4, 30.0), PoolTimeout("full")], ids=["gate", "pool"])

_Hook = Callable[[], Awaitable[None]]


class _Stop(BaseException):
    """The process stops here: no handler of the job catches it."""


def _gone() -> httpx.HTTPStatusError:
    req = httpx.Request("POST", "https://graph.microsoft.com/v1.0/me/messages/x")
    return httpx.HTTPStatusError("404", request=req,
                                 response=httpx.Response(404, request=req))


class _Box:
    """A mail server with one mail. With *rekeys*, a move gives the mail a new
    id and the old one answers 404, as Graph does. It records each call as
    ``(name, id, open blocks)``. ``on`` runs code inside a named call."""

    REKEYS_MESSAGE_IDS = True

    def __init__(self, pmid: str = _OLD, *, rekeys: bool = True,
                 state: dict | None = None) -> None:
        self.id, self.rekeys = pmid, rekeys
        self.state = state or {"open": 0}
        self.folder, self.labels = "inbox", set()
        self.calls: list[tuple[str, str, int]] = []
        self.on: dict[str, _Hook] = {}
        self.token, self.rotate_in = 1, ""

    def names(self) -> list[str]:
        return [c[0] for c in self.calls if c[0] != "authenticate"]

    async def _call(self, name: str, pmid: str | None = None) -> None:
        self.calls.append((name, pmid or "", self.state["open"]))
        if name == self.rotate_in:
            self.token += 1
        if name in self.on:
            await self.on[name]()
        if pmid is not None and pmid != self.id:
            raise _gone()

    def credentials_dirty(self) -> bool:
        return self.token > 1

    def export_credentials(self) -> dict:
        return {"v": self.token}

    async def authenticate(self) -> bool:
        await self._call("authenticate")
        return True

    async def move_to_folder(self, pmid: str, folder: str) -> str | None:
        await self._call(f"move:{folder}", pmid)
        self.folder = folder
        if not self.rekeys:
            return None
        self.id = f"g-{uuid.uuid4().hex[:10]}"
        return self.id

    async def trash_message(self, pmid: str) -> str | None:
        return await self.move_to_folder(pmid, "trash")

    async def apply_flags(self, pmid: str, **flags: bool) -> None:
        await self._call("flags", pmid)

    async def set_labels(self, pmid: str, add=None, remove=None) -> None:
        await self._call("labels", pmid)
        self.labels = (self.labels | set(add or [])) - set(remove or [])

    async def create_draft(self, **kw: Any) -> str:
        await self._call("draft")
        return f"d-{uuid.uuid4().hex[:8]}"


class _World:
    """The mail row, the audit rows and the drafts, with the guards of each
    statement. A block that raises rolls back. ``fail`` gives the error of a
    block that does not open: it gets the world and the number of the block."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {
            "pmid": _OLD, "folder": "inbox", "stamped": False, "labels": [],
            "flags": set(), "log": [], "drafts": [], "tokens": []}
        self.others: set[str] = set()  # ids that another row holds
        self.state = {"open": 0, "opens": 0, "most": 0}
        self.fail: Callable[[_World, int], Exception | None] = lambda _w, _n: None
        self.db = AsyncMock()
        self.db.execute = AsyncMock(side_effect=self._execute)

    def __getattr__(self, name: str) -> Any:
        if name == "data" or name not in self.data:
            raise AttributeError(name)
        return self.data[name]

    @asynccontextmanager
    async def session(self, *_a):
        self.state["opens"] += 1
        error = self.fail(self, self.state["opens"])
        if error is not None:
            raise error
        self.state["open"] += 1
        self.state["most"] = max(self.state["most"], self.state["open"])
        before = copy.deepcopy(self.data)
        try:
            yield self.db
        except BaseException:
            self.data = before
            raise
        finally:
            self.state["open"] -= 1

    async def _execute(self, stmt, params=None):
        sql, q, d = str(stmt), params or {}, self.data
        many: list = []
        one: Any = SimpleNamespace(
            user_id=_DC_OWNER, email_address="box@t4a2.test",
            provider="microsoft", credentials_encrypted="x",
            cold_email_blocker="OFF", multi_rule_execution=False,
            org_domains=None, draft_confidence=None)
        value: Any = d["pmid"]
        if "INSERT INTO email_executed_rules" in sql:
            value = f"x-{len(d['log'])}"
            d["log"].append({"id": value, "status": "SKIPPED", **q})
        elif "UPDATE email_executed_rules" in sql:
            [row] = [x for x in d["log"] if x["id"] == q["eid"]]
            row.update(q)
        elif "action_errors @>" in sql:
            many = [SimpleNamespace(rule_id=x["rid"]) for x in d["log"]
                    if run_mod.RUN_NOT_ENDED in (x.get("aerr") or "")]
        elif "FOR UPDATE" in sql:
            one = None if d["stamped"] else SimpleNamespace(
                provider_message_id=d["pmid"], folder=d["folder"])
        elif "SET credentials_encrypted" in sql:
            d["tokens"].append(q["creds"])
        elif "INSERT INTO email_messages" in sql:
            d["drafts"].append(q["pmid"])
            one = SimpleNamespace(id=q["id"])
        elif "UPDATE email_messages" in sql:
            return MagicMock(rowcount=self._update_mail(sql, q, d))
        elif "rules_processed_at IS NULL" in sql:
            many = [] if d["stamped"] or d["folder"] != "inbox" else [
                SimpleNamespace(**{**vars(_b1_row()),
                                   "provider_message_id": d["pmid"]})]
        return MagicMock(fetchone=MagicMock(return_value=one), rowcount=1,
                         fetchall=MagicMock(return_value=many),
                         scalar=MagicMock(return_value=value))

    def _update_mail(self, sql: str, q: dict, d: dict) -> int:
        """One UPDATE of the mail row, with its guard. Returns the row count."""
        if "SET provider_message_id = :pid" in sql:
            if d["pmid"] != q["old"]:
                return 0
            if q["pid"] in self.others:
                raise IntegrityError(sql, q, Exception("unique"))
            d["pmid"] = q["pid"]
        elif "folder IS NOT DISTINCT FROM" in sql:
            if d["folder"] != q["was"]:
                return 0
            d["folder"] = q["f"]
        elif "SET folder=" in sql:
            d["folder"] = q["f"]
        elif "SET categories" in sql:
            d["labels"].append(q["lbl"])
        elif "SET is_" in sql:
            d["flags"].add(sql.split("SET ")[1].split("=")[0])
        elif "SET rules_processed_at" in sql:
            d["stamped"] = True
        return 1


def _rule(*acts: Any, rid: str = "r-1", **kw: Any) -> dict:
    """A rule. An action is a type, or a whole action."""
    actions = [{"type": a} if isinstance(a, str) else a for a in acts]
    return {"id": rid, "name": rid, "automated": True, "system_type": None,
            "actions": actions, **kw}


_LABEL = {"type": "LABEL", "label": "Receipt"}
_MOVE = {"type": "MOVE_FOLDER", "label": "Cold Email"}
_HOOK = {"type": "CALL_WEBHOOK", "url": "https://hook.example.test/x"}
_FORWARD = {"type": "FORWARD", "to_address": "ops@x.test", "content": "{{note}}"}
_REPLY = {"type": "REPLY", "content": "Thanks, we have it."}
_TELL = {"type": "NOTIFY_ME", "label": "normal"}


@pytest.fixture()
def world(monkeypatch, decide_env) -> SimpleNamespace:  # noqa: F811
    """The rules job over one mail, with the real plan, acts, final block and
    stamp. ``rules`` are the rules that the resolver gives. ``acts`` holds the
    open blocks of each act that is no provider call."""
    real = {n: getattr(runner_mod, n)
            for n in ("_apply_matches", "_stamp_processed_watermark")}
    _b1_env(monkeypatch, decide_env, "off")
    for name, fn in real.items():
        monkeypatch.setattr(runner_mod, name, fn)
    w = _World()
    box = _Box(state=w.state)
    _watch_sessions(monkeypatch, w.state, w.db, double=w.session)
    _patch_providers(monkeypatch, box)
    env = SimpleNamespace(w=w, box=box, rules=[], acts=[], on={}, matches=None)

    async def _resolve(*_a, **_kw):
        if env.matches is not None:
            return env.matches
        return [{"rule": r, "reason": "fits", "source": "ai"} for r in env.rules]

    async def _act(name: str) -> None:
        env.acts.append((name, w.state["open"]))
        if name in env.on:
            await env.on[name]()

    async def _completion(model=None, messages=None, **_kw):
        await _act("template" if "You fill in templates" in str(messages) else "ask")
        msg = SimpleNamespace(content="filled")
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)]), model

    async def _post(*_a, **_kw):
        await _act("webhook")

    async def _reach(*_a, **_kw):
        await _act("notify")
        return True, True

    async def _project(*_a, **_kw):
        await _act("project")

    monkeypatch.setattr(runner_mod, "_load_assistant_about", AsyncMock(
        return_value=("", actions_mod._NO_FORMS)))
    monkeypatch.setattr(runner_mod, "resolve_classification", _resolve)
    monkeypatch.setattr(runner_mod, "ask_rule_match", AsyncMock(return_value=[]))
    monkeypatch.setattr(runner_mod, "learn_sender_pin", AsyncMock())
    monkeypatch.setattr(replyzero_mod, "project_and_reconcile", _project)
    monkeypatch.setattr(llm_context, "acompletion_with_fallback", _completion)
    monkeypatch.setattr(actions_mod.outbound_guard, "request", _post)
    monkeypatch.setattr(reach_requests, "reach_status", _reach)
    monkeypatch.setattr(reach_requests, "tell_me", AsyncMock())
    monkeypatch.setattr(actions_mod, "_record_rule_draft", AsyncMock())
    monkeypatch.setattr(actions_mod, "_resolve_existing_thread_draft",
                        AsyncMock(return_value="none"))
    monkeypatch.setattr(actions_mod, "_skip_for_paired_mailbox",
                        AsyncMock(return_value=False))
    return env


async def _job() -> None:
    await runner_mod._run_rules_job(_DC_ACC, 50, False, "scheduler")


def _raises(exc: BaseException) -> _Hook:
    async def _hook() -> None:
        raise exc
    return _hook


def _audit(world: SimpleNamespace) -> list[tuple]:
    return [(x["rid"], x["status"], json.loads(x["acts"])) for x in world.w.log]


def _assert_no_session_across_an_act(world: SimpleNamespace) -> None:
    """The one test of the fence ``email-rule-run-no-session-across-io``. The
    projection stays in the final block until PR 5."""
    held = [c for c in world.box.calls if c[2]] + [
        a for a in world.acts if a[1] and a[0] != "project"]
    assert held == [], f"a session was open during {held}"
    assert world.w.state["most"] <= 1, "two sessions were open at once"


# ── 1. no session across an act ─────────────────────────────────────────────


async def test_no_act_of_the_rules_job_holds_a_session(world) -> None:
    world.rules = [_rule(
        "MARK_READ", "STAR", {**_LABEL, "label": "{{kind}}", "label_ai": True},
        _FORWARD, _HOOK, _TELL, "ARCHIVE", "MARK_SPAM", _MOVE, "TRASH")]
    with structlog.testing.capture_logs() as caps:
        await _job()
    assert not [c for c in caps if c["log_level"] != "info"], caps
    _assert_no_session_across_an_act(world)
    assert world.box.names() == [
        "flags", "flags", "labels", "draft", "move:archive", "move:junk",
        "move:Cold Email", "move:trash"]
    assert [a[0] for a in world.acts] == [
        "template", "template", "webhook", "notify", "project"]
    w = world.w
    assert _audit(world) == [("r-1", "APPLIED", [
        "MARK_READ", "STAR", "LABEL", "FORWARD", "CALL_WEBHOOK", "NOTIFY_ME",
        "ARCHIVE", "MARK_SPAM", "MOVE_FOLDER", "TRASH"])]
    assert json.loads(w.log[0]["aerr"]) == []
    assert (w.stamped, w.folder, w.labels, w.flags, len(w.drafts)) == (
        True, "trash", ["filled"], {"is_read", "is_starred"}, 1)


async def test_the_fence_can_fail(world) -> None:
    """The plant is the shape before PR 4a: the caller gives its block."""
    async with runner_mod._tenant_session() as db:
        await actions_mod._apply_rule_actions(
            db, world.box, _MID, _OLD, [_LABEL, _HOOK], {})
    assert world.box.calls == [("labels", _OLD, 1)]
    assert world.acts == [("webhook", 1)]
    with pytest.raises(AssertionError, match="a session was open during"):
        _assert_no_session_across_an_act(world)


async def test_a_reply_draft_keeps_one_block_of_its_own(world) -> None:
    """Until PR 4b. The pair lock ends with that block, so the block holds the
    draft and its local copy."""
    world.rules = [_rule(_LABEL, _REPLY, "ARCHIVE")]
    await _job()
    assert [(c[0], c[2]) for c in world.box.calls if c[0] != "authenticate"] == [
        ("labels", 0), ("draft", 1), ("move:archive", 0)]
    assert world.w.state["most"] == 1
    assert _audit(world) == [("r-1", "APPLIED", ["LABEL", "REPLY", "ARCHIVE"])]


async def test_a_reply_that_gets_no_database_never_shows_the_pool_error(world) -> None:
    world.rules = [_rule(_LABEL, _REPLY)]
    # Block 1 reads the mails. Then: the read, the plan, the label. Then the
    # reply gets nothing, twice.
    drafting = [2]

    def _fail(w: _World, _n: int) -> Exception | None:
        if w.labels and not w.stamped and drafting[0]:
            drafting[0] -= 1
            return PoolTimeout("QueuePool limit of size 5")
        return None

    world.w.fail = _fail
    await _job()
    [row] = world.w.log
    assert json.loads(row["aerr"]) == [
        {"type": "REPLY", "error": run_mod.NO_DATABASE}]
    assert (row["status"], json.loads(row["acts"])) == ("APPLIED", ["LABEL"])
    assert "draft" not in world.box.names() and world.w.stamped


# ── 2. the new id ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("move", ["ARCHIVE", "TRASH", "MARK_SPAM", _MOVE],
                         ids=["archive", "trash", "spam", "move"])
async def test_a_move_keeps_the_new_id(world, move) -> None:
    """R7 fence ``email-rule-run-keeps-the-new-id``."""
    world.rules = [_rule(move, _LABEL), _rule(_LABEL, rid="r-2")]
    await _job()
    new = world.box.id
    assert new != _OLD
    assert [c[1] for c in world.box.calls if c[0] == "labels"] == [new, new]
    assert world.w.pmid == new
    assert [x["pmid"] for x in world.w.log] == [new, new]
    assert [x["status"] for x in world.w.log] == ["APPLIED", "APPLIED"]


@pytest.mark.parametrize("move", ["ARCHIVE", "TRASH", "MARK_SPAM", _MOVE],
                         ids=["archive", "trash", "spam", "move"])
async def test_a_caller_with_its_own_block_keeps_the_new_id_too(world, move) -> None:
    w = world.w
    async with runner_mod._tenant_session() as db:
        await runner_mod._apply_matches(
            db, world.box, _b1_row(), {}, {},
            [{"rule": _rule(move, _LABEL), "reason": "x"},
             {"rule": _rule(_LABEL, rid="r-2"), "reason": "x"}],
            apply=True, dry_run=False, about="", forms=actions_mod._NO_FORMS,
            account_user="u", account_id=_DC_ACC)
    new = world.box.id
    assert new != _OLD and w.pmid == new and w.folder != "inbox"
    assert [c[1] for c in world.box.calls if c[0] == "labels"] == [new, new]
    assert [x["pmid"] for x in w.log] == [new, new]
    assert w.state["opens"] == 1, "a block opened for an act"


async def test_a_move_with_no_new_id_changes_no_id(world) -> None:
    world.box.rekeys = False
    world.rules = [_rule("ARCHIVE", _LABEL)]
    await _job()
    assert (world.w.pmid, world.w.folder) == (_OLD, "archive")
    assert [x["pmid"] for x in world.w.log] == [_OLD]


async def test_the_new_id_of_a_sync_does_not_cost_the_folder(world) -> None:
    """A sync gave the new id to another row, so the unique key refuses it.
    The row keeps the old id, and the next act still calls the new one."""
    real = world.box.move_to_folder

    async def _move(pmid, folder):
        new = await real(pmid, folder)
        world.w.others.add(new)
        return new

    world.box.move_to_folder = _move
    world.rules = [_rule("ARCHIVE", _LABEL)]
    await _job()
    assert (world.w.pmid, world.w.folder, world.w.labels) == (
        _OLD, "archive", ["Receipt"])
    assert _audit(world) == [("r-1", "APPLIED", ["ARCHIVE", "LABEL"])]
    assert world.w.log[0]["pmid"] == world.box.id and world.w.stamped


async def test_the_next_act_uses_a_newer_id_of_a_sync(world) -> None:
    world.rules = [_rule(_LABEL, "ARCHIVE")]
    real = world.box.set_labels

    async def _labels(pmid, add=None, remove=None):
        await real(pmid, add=add, remove=remove)
        world.w.data["pmid"] = world.box.id = "g-newer"

    world.box.set_labels = _labels
    await _job()
    assert ("move:archive", "g-newer", 0) in world.box.calls


# ── 3. a refused act ────────────────────────────────────────────────────────


@pytest.mark.parametrize("act", [
    "ARCHIVE", "TRASH", "MARK_SPAM", _MOVE, "MARK_READ", "STAR", _LABEL],
    ids=["archive", "trash", "spam", "move", "read", "star", "label"])
@pytest.mark.parametrize("gone", [False, True])
async def test_a_refused_act_writes_no_local_change(world, act, gone) -> None:
    for name in ("move:archive", "move:trash", "move:junk", "move:Cold Email",
                 "flags", "labels"):
        world.box.on[name] = _raises(_gone() if gone else RuntimeError("refused"))
    world.rules = [_rule(act)]
    await _job()
    w = world.w
    assert (w.folder, w.labels, w.flags, w.pmid) == ("inbox", [], set(), _OLD)
    [row] = w.log
    assert row["status"] == ("SKIPPED" if gone else "FAILED")
    assert json.loads(row["aerr"])[0]["error"] == (
        MESSAGE_GONE_DETAIL if gone else "refused")
    assert w.stamped


async def test_an_unavailable_model_fails_that_act_only(world) -> None:
    world.on["webhook"] = _raises(engine_mod.LLMUnavailable("down"))
    world.rules = [_rule(_HOOK, _LABEL)]
    await _job()
    assert _audit(world) == [("r-1", "APPLIED", ["LABEL"])]
    assert world.w.stamped and world.w.labels == ["Receipt"]


async def test_an_undecided_resolver_writes_nothing(world, monkeypatch) -> None:
    monkeypatch.setattr(runner_mod, "resolve_classification", AsyncMock(
        side_effect=engine_mod.DecisionUnavailable("no status")))
    await _job()
    assert world.w.log == [] and not world.w.stamped and world.box.names() == []


# ── 4. a stop in the middle ─────────────────────────────────────────────────


@pytest.mark.parametrize(("act", "name"), [
    (_HOOK, "CALL_WEBHOOK"), (_FORWARD, "FORWARD"), (_REPLY, "REPLY"),
    ({**_REPLY, "type": "DRAFT_EMAIL"}, "DRAFT_EMAIL")],
    ids=["webhook", "forward", "reply", "draft"])
async def test_a_stop_never_repeats_the_act(world, act, name) -> None:
    """R7 fence ``email-rule-run-no-second-act``. The process stops in the
    label call, right after the act."""
    world.rules = [_rule(act, _LABEL)]
    world.box.on["labels"] = _raises(_Stop())
    with pytest.raises(_Stop):
        await _job()
    w = world.w
    done = [a for a in world.box.names() + [x[0] for x in world.acts]
            if a in ("draft", "webhook")]
    assert len(done) == 1
    assert not w.stamped and w.folder == "inbox"
    assert _audit(world) == [("r-1", "FAILED", [])]
    first = json.loads(w.log[0]["aerr"])
    assert first == [{"type": name, "error": run_mod.RUN_NOT_ENDED}]

    del world.box.on["labels"]
    await _job()
    again = [a for a in world.box.names() + [x[0] for x in world.acts]
             if a in ("draft", "webhook")]
    assert again == done, "the next run repeated the act"
    assert _audit(world) == [("r-1", "FAILED", []), ("r-1", "APPLIED", ["LABEL"])]
    assert json.loads(w.log[0]["aerr"]) == first
    assert w.stamped and w.labels == ["Receipt"]


async def test_a_stopped_rule_with_nothing_left_writes_no_new_row(world) -> None:
    world.rules = [_rule(_HOOK)]
    world.on["webhook"] = _raises(_Stop())
    with pytest.raises(_Stop):
        await _job()
    world.on.clear()
    await _job()
    assert [a[0] for a in world.acts] == ["webhook", "project"]
    assert _audit(world) == [("r-1", "FAILED", [])] and world.w.stamped


async def test_a_stop_after_an_archive_leaves_the_mail_for_the_next_run(world) -> None:
    world.rules = [_rule("ARCHIVE", _LABEL)]
    world.box.on["labels"] = _raises(_Stop())
    with pytest.raises(_Stop):
        await _job()
    w = world.w
    assert (w.folder, w.stamped, w.log) == ("inbox", False, [])
    assert w.pmid == world.box.id != _OLD
    del world.box.on["labels"]
    await _job()
    assert (w.folder, w.stamped, w.labels) == ("archive", True, ["Receipt"])
    assert _audit(world) == [("r-1", "APPLIED", ["ARCHIVE", "LABEL"])]


async def test_a_mail_that_another_run_ended_is_skipped(world, monkeypatch) -> None:
    real = runner_mod.resolve_classification

    async def _late(*a, **kw):
        world.w.data["stamped"] = True  # the other run ended since the read
        return await real(*a, **kw)

    monkeypatch.setattr(runner_mod, "resolve_classification", _late)
    world.rules = [_rule(_LABEL)]
    with structlog.testing.capture_logs() as caps:
        await _job()
    assert world.box.names() == [] and world.w.log == []
    assert [c["message_id"] for c in caps
            if c["event"] == "email.rule_run_skipped"] == [_MID]


# ── 5. a block with no connection ───────────────────────────────────────────


@_NO_CONNECTION
@pytest.mark.parametrize("times", [1, 2])
async def test_a_short_block_with_no_connection_loses_no_write(
    world, error, times,
) -> None:
    """The label call is done when the block fails. A second try writes it, or
    the final block does."""
    world.rules = [_rule(_LABEL, "ARCHIVE")]
    left = [times]

    def _fail(w: _World, _n: int) -> Exception | None:
        if world.box.names() == ["labels"] and left[0]:
            left[0] -= 1
            return error
        return None

    world.w.fail = _fail
    await _job()
    w = world.w
    assert (w.labels, w.folder, w.stamped) == (["Receipt"], "archive", True)
    assert w.pmid == world.box.id
    assert _audit(world) == [("r-1", "APPLIED", ["LABEL", "ARCHIVE"])]


async def test_two_forward_copies_that_wait_keep_their_own_words(
    world, monkeypatch,
) -> None:
    """The copy of each forward waits for the final block. It must not take the
    values of the last action."""
    saved: list[tuple[str, str]] = []

    async def _copy(_db, _acc, pid, *, to_email, **_kw):
        saved.append((pid, to_email))

    ids = iter(["d-1", "d-2"])
    monkeypatch.setattr(world.box, "create_draft",
                        AsyncMock(side_effect=lambda **_kw: next(ids)))
    monkeypatch.setattr(actions_mod, "_upsert_local_draft", _copy)
    monkeypatch.setattr(actions_mod, "_draft_from_address",
                        AsyncMock(return_value="box@t4a2.test"))
    world.rules = [_rule({**_FORWARD, "content": "a"},
                         {**_FORWARD, "content": "b", "to_address": "two@x.test"})]
    drafts, left = world.box.create_draft, [4]  # two tries of each copy

    def _fail(w: _World, _n: int) -> Exception | None:
        late = drafts.await_count and not saved and left[0]
        left[0] -= bool(late)
        return PoolTimeout("full") if late else None

    world.w.fail = _fail
    await _job()
    assert left == [0]
    assert saved == [("d-1", "ops@x.test"), ("d-2", "two@x.test")]
    assert _audit(world) == [("r-1", "APPLIED", ["FORWARD", "FORWARD"])]


@_NO_CONNECTION
async def test_a_new_id_that_waits_lands_in_the_final_block(world, error) -> None:
    world.rules = [_rule("ARCHIVE")]
    left = [2]

    def _fail(_w: _World, _n: int) -> Exception | None:
        if world.box.names() == ["move:archive"] and left[0]:
            left[0] -= 1
            return error
        return None

    world.w.fail = _fail
    await _job()
    assert (world.w.pmid, world.w.folder) == (world.box.id, "archive")
    assert world.w.log[0]["pmid"] == world.box.id


@_NO_CONNECTION
@pytest.mark.parametrize("times", [1, 2])
async def test_a_final_block_with_no_connection(world, error, times) -> None:
    """One more try, and then the job ends: no stamp, no folder change and no
    audit row. The next cycle takes the mail."""
    world.box.rekeys = False  # so the final block is the next one after the act
    world.rules = [_rule("ARCHIVE")]
    left = [times]

    def _fail(_w: _World, _n: int) -> Exception | None:
        if world.box.names() == ["move:archive"] and left[0]:
            left[0] -= 1
            return error
        return None

    world.w.fail = _fail
    with structlog.testing.capture_logs() as caps:
        await _job()
    ended = [c for c in caps if c["event"] == "email.run_rules_failed"]
    w = world.w
    if times == 1:
        assert (w.folder, w.stamped, len(w.log), ended) == ("archive", True, 1, [])
    else:
        assert (w.folder, w.stamped, w.log, len(ended)) == ("inbox", False, [], 1)


async def test_a_move_of_the_member_during_the_run_wins(world) -> None:
    async def _member() -> None:
        world.w.data["folder"] = "suppliers"

    world.box.on["move:archive"] = _member
    world.rules = [_rule("ARCHIVE")]
    await _job()
    assert world.w.folder == "suppliers" and world.w.stamped


# ── 6. what does not split ──────────────────────────────────────────────────


@pytest.mark.parametrize("case", ["preview", "proposal", "suppressed", "none"])
async def test_a_mail_with_no_act_keeps_its_one_block(world, case) -> None:
    rule = _rule(_LABEL, _HOOK, automated=case != "proposal")
    world.matches = [] if case == "none" else [{
        "rule": rule, "reason": "fits", "source": "ai",
        **({"suppressed": "conversation"} if case == "suppressed" else {})}]
    await runner_mod._run_rules_job(_DC_ACC, 50, case == "preview", "scheduler")
    w = world.w
    assert world.box.names() == [] and [a[0] for a in world.acts] in (
        [], ["project"])
    [row] = w.log
    assert row["status"] == ("SKIPPED" if case in ("suppressed", "none")
                             else "PENDING")
    assert w.stamped is (case != "preview")
    # The mails, the read of the mail, and Block W.
    assert w.state["opens"] == 3


async def test_a_suppressed_match_beside_an_act_is_logged_at_the_end(world) -> None:
    world.matches = [
        {"rule": _rule(_LABEL), "reason": "fits", "source": "ai"},
        {"rule": _rule(_HOOK, rid="r-2"), "reason": "x", "suppressed": "conversation"},
        {"rule": _rule(_HOOK, rid="r-3", automated=False), "reason": "x"}]
    await _job()
    assert [(x["rid"], x["status"]) for x in world.w.log] == [
        ("r-1", "APPLIED"), ("r-2", "SKIPPED"), ("r-3", "PENDING")]
    assert [a[0] for a in world.acts] == ["project"]


# ── 7. the token ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("fails", [False, True], ids=["read", "no-connection"])
async def test_the_hold_is_asked_again_after_the_last_act(
    world, monkeypatch, fails,
) -> None:
    """The member can mark the thread done during an act. The projection asks
    the hold too, but only for the first mail of a thread. With no database
    after the act, the final block asks it."""
    asked: list[tuple[str, Any, list[str], int, int]] = []

    def _ask(name: str, error: Exception | None) -> Any:
        async def _fn(*args: Any) -> set[str]:
            provider, thread_ids = args[-3], args[-1]
            asked.append((name, provider, thread_ids, world.w.state["open"],
                          len(world.box.names())))
            if error is not None:
                raise error
            return set()
        return _fn

    monkeypatch.setattr(run_mod.mark_done, "recheck_in_own_block", _ask(
        "own", BackgroundSlotTimeout(4, 30.0) if fails else None))
    monkeypatch.setattr(run_mod.mark_done, "recheck_after_io", _ask("final", None))
    world.rules = [_rule(_LABEL, "ARCHIVE")]
    await _job()
    thread = [_b1_row().thread_id]
    own = ("own", world.box, thread, 0, 2)
    assert asked == ([own, own, ("final", None, thread, 1, 2)] if fails else [own])
    assert world.w.stamped


async def test_a_rotated_token_is_stored_before_the_final_block(
    world, monkeypatch,
) -> None:
    """The label refreshes the token, a later act raises, and the final block
    fails. The token is safe before that block starts."""
    world.box.rotate_in = "labels"
    world.rules = [_rule(_LABEL, _HOOK)]
    world.on["webhook"] = _raises(RuntimeError("the hook is down"))
    kept = [_Store().encrypt(json.dumps({"v": 2}))]
    seen: list[list[str]] = []

    async def _fails(*_a, **_kw):
        seen.append(list(world.w.tokens))
        raise RuntimeError("the final block fails")

    monkeypatch.setattr(runner_mod, "_project_and_stamp", _fails)
    await _job()
    assert seen == [kept] and world.w.tokens == kept
    assert not world.w.stamped


async def test_a_token_that_rotates_in_the_final_block_is_stored(world) -> None:
    """The projection still calls the provider in the block, until PR 5."""
    async def _rotate() -> None:
        world.box.token = 2

    world.on["project"] = _rotate
    world.rules = [_rule(_LABEL)]
    await _job()
    assert world.w.tokens == [_Store().encrypt(json.dumps({"v": 2}))]


# ── R8 ──────────────────────────────────────────────────────────────────────


def _seed_rule(p, acc: str, name: str, *acts: dict) -> dict:
    """A rule of org B with its actions, and the match that the ask gives."""
    with p.admin_engine.begin() as c:
        rid = str(c.execute(text(
            "INSERT INTO email_rules (account_id, name, instructions, enabled, "
            "created_at, organization_id) VALUES (CAST(:a AS uuid), :n, 'x', "
            "true, :c, CAST(:o AS uuid)) RETURNING id"),
            {"a": acc, "n": name, "o": p.org_b,
             "c": datetime.now(UTC) - timedelta(days=1)}).scalar_one())
        for a in acts:
            c.execute(text(
                "INSERT INTO email_actions (rule_id, type, label, url, "
                "organization_id) VALUES (CAST(:r AS uuid), :t, :l, :u, "
                "CAST(:o AS uuid))"), {"r": rid, "t": a["type"], "o": p.org_b,
                                       "l": a.get("label"), "u": a.get("url")})
    return {"rule": _rule(*acts, rid=rid) | {"name": name}, "reason": "fits",
            "source": "ai"}


@_DB_GATE
class TestTheRuleRunOnPostgres:
    """As the non-owner role ``acb_app_h3rls`` under FORCE RLS. Only the
    provider, the rule-match ask and the webhook are fakes."""

    OWNER = "b@rule-run.test"

    @pytest.fixture()
    def seeded(self, promoted, app_engine, monkeypatch) -> SimpleNamespace:  # noqa: F811
        _assert_non_priv(app_engine)
        p = promoted
        acc = _seed_account(p.admin_engine, org=p.org_b, owner=self.OWNER)
        mid = _seed_message(p.admin_engine, org=p.org_b, account_id=acc,
                            thread_id=f"t-{acc}")
        s = SimpleNamespace(p=p, acc=acc, mid=mid, hooks=[], on_hook=None)
        s.box = _Box(self._mail(s).provider_message_id)
        _patch_providers(monkeypatch, s.box)

        async def _post(*_a, **_kw):
            s.hooks.append(1)
            if s.on_hook is not None:
                await s.on_hook()

        monkeypatch.setattr(actions_mod.outbound_guard, "request", _post)
        s.match = lambda *found: monkeypatch.setattr(
            runner_mod, "ask_rule_match", AsyncMock(return_value=list(found)))
        return s

    def _mail(self, s) -> Any:
        with s.p.admin_engine.connect() as c:
            return c.execute(text(
                "SELECT * FROM email_messages WHERE id = CAST(:m AS uuid)"),
                {"m": s.mid}).one()

    def _log(self, s) -> list:
        return _rows(s.p.admin_engine,
                     "SELECT id::text AS id, rule_name, status, actions_taken, "
                     "action_errors, provider_message_id AS pmid, "
                     "organization_id::text AS org FROM email_executed_rules "
                     f"{_BY_ACCOUNT} ORDER BY rule_name, created_at", {"a": s.acc})

    @asynccontextmanager
    async def _in_b(self, s):
        async with tenant_engine_scope(
                s.p.app_url.render_as_string(hide_password=False)):
            with _bound(s.p.org_b):
                yield

    async def _run(self, s) -> None:
        await runner_mod._run_rules_job(s.acc, 50, False, "scheduler")

    async def test_every_write_lands_in_b(self, seeded) -> None:
        s = seeded
        s.match(_seed_rule(s.p, s.acc, "R", _LABEL, _HOOK, {"type": "STAR"},
                           {"type": "ARCHIVE"}))
        async with self._in_b(s):
            await self._run(s)
        mail = self._mail(s)
        assert (mail.folder, mail.is_starred, mail.categories) == (
            "archive", True, ["Receipt"])
        assert mail.provider_message_id == s.box.id
        assert mail.rules_processed_at is not None
        [row] = self._log(s)
        assert (row["status"], row["org"], row["pmid"], row["action_errors"]) == (
            "APPLIED", s.p.org_b, s.box.id, [])
        assert row["actions_taken"] == ["LABEL", "CALL_WEBHOOK", "STAR", "ARCHIVE"]
        _isolated(s.p, "email_executed_rules", s.acc, expect_b=1)
        stamped = (f"SELECT count(*) FROM email_messages {_BY_ACCOUNT} "
                   "AND rules_processed_at IS NOT NULL AND folder = 'archive'")
        assert _count_as(s.p.app_url, s.p.org_b, stamped, {"a": s.acc}) == 1
        assert _count_as(s.p.app_url, s.p.org_a, stamped, {"a": s.acc}) == 0

    async def test_two_jobs_at_once_send_one_webhook(self, seeded, monkeypatch) -> None:
        """Both jobs read the mail before either one plans it."""
        s = seeded
        s.match(_seed_rule(s.p, s.acc, "R", _HOOK, _LABEL))
        real, inside, both = runner_mod.read_classification, [], asyncio.Event()

        async def _meet(*a, **kw):
            inside.append(1)
            if len(inside) == 2:
                both.set()
            await asyncio.wait_for(both.wait(), 30)
            return await real(*a, **kw)

        monkeypatch.setattr(runner_mod, "read_classification", _meet)
        s.on_hook = lambda: asyncio.sleep(1)
        async with self._in_b(s):
            await asyncio.wait_for(asyncio.gather(self._run(s), self._run(s)), 60)
        assert len(inside) == 2 and s.hooks == [1]
        mail = self._mail(s)
        assert mail.rules_processed_at is not None and mail.categories == ["Receipt"]
        log = self._log(s)
        assert [r["status"] for r in log] == ["APPLIED"] * len(log)
        assert sum("CALL_WEBHOOK" in r["actions_taken"] for r in log) == 1

    async def test_a_stop_keeps_the_mark_and_repeats_nothing(self, seeded) -> None:
        s = seeded
        s.match(_seed_rule(s.p, s.acc, "R", _HOOK, _LABEL))
        s.box.on["labels"] = _raises(_Stop())
        async with self._in_b(s):
            with pytest.raises(_Stop):
                await self._run(s)
            s.box.on.clear()
            await self._run(s)
        assert s.hooks == [1]
        assert [(r["status"], r["actions_taken"]) for r in self._log(s)] == [
            ("FAILED", []), ("APPLIED", ["LABEL"])]
        assert self._mail(s).rules_processed_at is not None

    async def test_an_id_that_another_row_holds_costs_the_id_only(self, seeded) -> None:
        s = seeded
        other = _seed_message(s.p.admin_engine, org=s.p.org_b, account_id=s.acc,
                              folder="archive")
        real = s.box.move_to_folder

        async def _synced(pmid, folder):
            new = await real(pmid, folder)
            with s.p.admin_engine.begin() as c:
                c.execute(text("UPDATE email_messages SET provider_message_id = :n "
                               "WHERE id = CAST(:m AS uuid)"), {"n": new, "m": other})
            return new

        s.box.move_to_folder = _synced
        old = self._mail(s).provider_message_id
        s.match(_seed_rule(s.p, s.acc, "R", {"type": "ARCHIVE"}, _LABEL))
        async with self._in_b(s):
            await self._run(s)
        mail = self._mail(s)
        assert (mail.folder, mail.categories, mail.provider_message_id) == (
            "archive", ["Receipt"], old)
        assert mail.rules_processed_at is not None
        assert [(r["status"], r["pmid"]) for r in self._log(s)] == [
            ("APPLIED", s.box.id)]

    async def test_a_move_of_the_member_during_the_run_wins(self, seeded) -> None:
        s = seeded

        async def _member() -> None:
            with s.p.admin_engine.begin() as c:
                c.execute(text("UPDATE email_messages SET folder = 'suppliers' "
                               "WHERE id = CAST(:m AS uuid)"), {"m": s.mid})

        s.box.on["move:archive"] = _member
        s.match(_seed_rule(s.p, s.acc, "R", {"type": "ARCHIVE"}))
        async with self._in_b(s):
            await self._run(s)
        mail = self._mail(s)
        assert (mail.folder, mail.provider_message_id) == ("suppliers", s.box.id)
        assert mail.rules_processed_at is not None

    async def test_a_slow_act_holds_no_row(self, seeded) -> None:
        s = seeded
        s.match(_seed_rule(s.p, s.acc, "R", _LABEL, {"type": "STAR"}, _HOOK))

        async def _member() -> None:
            eng = create_engine(s.p.app_url, future=True)
            try:
                with eng.begin() as c:
                    c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                              {"o": s.p.org_b})
                    c.execute(text("SET LOCAL lock_timeout = '300ms'"))
                    try:
                        done = c.execute(text(
                            "UPDATE email_messages SET is_flagged = true "
                            "WHERE id = CAST(:m AS uuid)"), {"m": s.mid}).rowcount
                    except OperationalError as exc:  # pragma: no cover
                        pytest.fail(f"the run holds the mail row: {exc}")
                assert done == 1
            finally:
                eng.dispose()

        s.on_hook = _member
        async with self._in_b(s):
            await self._run(s)
        [row] = self._log(s)
        assert row["action_errors"] == [], "the update of the member had to wait"
        assert self._mail(s).is_flagged

    @pytest.mark.parametrize("act", ["ARCHIVE", "MOVE_FOLDER", "TRASH", "MARK_SPAM"])
    @pytest.mark.parametrize("moved_again", [False, True])
    async def test_undo_brings_an_outlook_mail_back(
        self, seeded, act, moved_again,
    ) -> None:
        """Before PR 4a, Undo called the id from before the move, and Graph
        answered 404. The label comes off at the id of the move back."""
        s = seeded
        found = [_seed_rule(s.p, s.acc, "A", _LABEL,
                            {"type": act, "label": "Cold Email"})]
        if moved_again:
            found.append(_seed_rule(s.p, s.acc, "B", _MOVE))
        s.match(*found)
        async with self._in_b(s):
            await self._run(s)
            assert s.box.folder != "inbox"
            first = self._log(s)[0]
            got = await runner_mod.undo_execution(
                first["id"], user=SimpleNamespace(email=self.OWNER))
        assert got["reversed"] == [
            "restored to inbox", "removed label(s): Receipt"]
        assert (s.box.folder, s.box.labels) == ("inbox", set())
        mail = self._mail(s)
        assert (mail.folder, mail.provider_message_id, mail.categories) == (
            "inbox", s.box.id, [])

    async def test_undo_of_a_mail_that_we_no_longer_hold(self, seeded) -> None:
        """The audit id is the fallback, and it is the id after the move."""
        s = seeded
        s.match(_seed_rule(s.p, s.acc, "A", {"type": "ARCHIVE"}))
        async with self._in_b(s):
            await self._run(s)
            with s.p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM email_messages WHERE id = "
                               "CAST(:m AS uuid)"), {"m": s.mid})
            [row] = self._log(s)
            await runner_mod.undo_execution(
                row["id"], user=SimpleNamespace(email=self.OWNER))
        assert s.box.folder == "inbox"

    async def test_an_approval_calls_the_id_of_now(self, seeded) -> None:
        s = seeded
        match = _seed_rule(s.p, s.acc, "A", _LABEL)
        match["rule"]["automated"] = False
        s.match(match)
        async with self._in_b(s):
            await self._run(s)
            [row] = self._log(s)
            assert row["status"] == "PENDING"
            s.box.id = "g-moved"  # the member moved the mail, and a sync ran
            with s.p.admin_engine.begin() as c:
                c.execute(text("UPDATE email_messages SET provider_message_id = "
                               "'g-moved' WHERE id = CAST(:m AS uuid)"), {"m": s.mid})
            got = await runner_mod.approve_execution(
                row["id"], user=SimpleNamespace(email=self.OWNER))
        assert got["actions"] == ["LABEL"] and s.box.labels == {"Receipt"}

    async def test_a_mail_that_goes_during_the_run_ends_with_its_row(self, seeded) -> None:
        s = seeded

        async def _deleted() -> None:
            with s.p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM email_messages WHERE id = "
                               "CAST(:m AS uuid)"), {"m": s.mid})

        s.box.on["labels"] = _deleted
        s.match(_seed_rule(s.p, s.acc, "A", _LABEL))
        with structlog.testing.capture_logs() as caps:
            async with self._in_b(s):
                await self._run(s)
        assert not [c for c in caps if c["event"] == "email.run_rules_failed"], caps
        assert [r["status"] for r in self._log(s)] == ["APPLIED"]

    async def test_repair_leaves_out_a_mail_that_the_job_owns(self, seeded) -> None:
        s = seeded
        s.match(_seed_rule(s.p, s.acc, "R", _HOOK, _LABEL))
        s.box.on["labels"] = _raises(_Stop())

        async def _counts() -> tuple[int, int, int]:
            async with runner_mod._tenant_session() as db:
                trust = await analytics_mod._automation_trust(
                    db, {"aid": s.acc, "days": 30}, "er.account_id = :aid")
            got = await runner_mod.retry_failed_executions(
                s.acc, user_email=self.OWNER)
            return (trust["repairable"], trust["permanent_failures"],
                    got["considered"])

        async with self._in_b(s):
            with pytest.raises(_Stop):
                await self._run(s)
            assert await _counts() == (0, 0, 0)
            s.box.on.clear()
            with s.p.admin_engine.begin() as c:
                c.execute(text("UPDATE email_messages SET rules_processed_at = now() "
                               "WHERE id = CAST(:m AS uuid)"), {"m": s.mid})
            assert await _counts() == (1, 0, 1)
        assert s.hooks == [1], "Repair sent a second webhook"
