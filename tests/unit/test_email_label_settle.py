"""EM-T4a-3 PR 3 — the reply job and the status correction hold no session
across a provider call.

Spec: ``project-docs/specs/email_app_master_plan.md`` §10.4.6, item 3.

Fences:

* ``email-label-settle-no-session-across-io``. In ``_mark_thread_replied``,
  ``apply_thread_status_correction`` and the Fix route, each sign-in, model
  call and ``set_labels`` sees zero open blocks, and no two blocks are open at
  once. With mark-done on and off. A companion plants a call in a block.
* ``email-label-settle-mirror-first``. The local labels are committed before
  the provider hears them, and the normal case sends one call for each message
  that changed.
* ``email-label-settle-saved-is-saved``. After the status row is committed, no
  full gate, full pool or provider error turns the answer into a failure, and
  no answer names a lesson that was not stored.
* ``email-label-settle-newest-wins`` (R8). A write of the member during the
  model call beats the reply job, a machine write does not. In each order that
  the tests here run, an older split job leaves no label over a newer status.
  The orders that still end wrong have a test named ``..._known_limit``, and
  §10.4.6 of the spec names the task that owns each one.
* ``tick-writes-status-only`` (R8, task 6520). While the transaction of a tick
  is open, it uses one connection, it calls no provider, and it waits for no
  message row. ``test_the_tick_waits_for_no_mail_row`` and
  ``test_a_tick_beside_a_rules_job_ends``.
* ``tick-labels-after-commit`` (R8, task 6520). The label step of a tick runs
  after its commit. A fault of that step leaves the tick and the answer 200,
  and a tick that rolls back starts none.
* ``fix-late-label`` (task 6488). A Fix whose label step ends as ``busy``
  queues one step for after the answer, and no other end of a Fix does. That
  step holds no session across a provider call or a sleep, it takes the long
  waits, and it puts no label over a newer status. The companion is
  ``test_the_late_label_fence_can_fail``.

Run (real Postgres)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_label_settle.py -v -rs
"""
from __future__ import annotations

import asyncio
import inspect
import itertools
import json
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

pytest.importorskip("sqlalchemy")

import structlog
from acb_common import db as common_db
from acb_common import get_settings
from email_ingestion.providers.base import ProviderSignInUnchecked
from fastapi import BackgroundTasks, HTTPException
from gateway.routes.email import automation as automation_pkg
from gateway.routes.email import core as email_core
from gateway.routes.email.automation import label_settle, mark_done
from gateway.routes.email.automation import replyzero as replyzero_mod
from gateway.routes.email.automation import rules as rules_mod
from gateway.routes.projects import personal as pm_personal
from gateway.routes.tasks import email_link
from sqlalchemy import event as sa_event
from sqlalchemy import text
from sqlalchemy.exc import TimeoutError as PoolTimeout

from tests.unit import _agent_board_r8 as board
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_automation_tenancy import (  # noqa: F401
    _BY_ACCOUNT,
    _DC_ACC,
    _asks_inside_a_block,
    _bound,
    _dc_context,
    _dc_mode,
    _FakeProvider,
    _isolated,
    _open_count_session,
    _patch_providers,
    _rows,
    _scalar,
    _seed_message,
    _watch_model,
    _watch_sessions,
    decide_env,
)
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
from tests.unit.test_read_tool_paging_r8 import _user

#: The member of organization B, who owns the mailbox of the R8 world.
_B = "b@contoso.test"

_T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def _flag(monkeypatch, on: bool) -> None:
    monkeypatch.setattr(get_settings(), "email_mark_done_orgs",
                        "*" if on else "", raising=False)


# ── The hermetic world ─────────────────────────────────────────────────────


class _Db:
    """One thread of one mailbox. It answers by the text of the statement. The
    SQL itself runs on a real Postgres in the R8 class below."""

    def __init__(self) -> None:
        self.log: list[str] = []
        self.creds: list[str] = []
        self.busy = 0  # how many NOWAIT tries find a locked row
        #: ``{start of a statement: hook}``. It runs once, after the answer:
        #: what another block commits right then.
        self.after: dict[str, object] = {}
        self.clock = 0
        self.status: SimpleNamespace | None = None
        self.write("NEEDS_REPLY", "seed")
        self.messages = [
            SimpleNamespace(id="m1", provider_message_id="p1", folder="inbox",
                            categories=["Needs Reply", "Receipt"]),
            SimpleNamespace(id="m2", provider_message_id="p2", folder="sent",
                            categories=["Follow-up"]),
            SimpleNamespace(id="m3", provider_message_id="p3", folder="inbox",
                            categories=[]),
        ]

    def write(self, status: str, reason: str) -> None:
        self.clock += 1
        self.status = SimpleNamespace(
            status=status, reason=reason,
            classified_at=_T0 + timedelta(minutes=self.clock))

    def labels(self) -> dict[str, list[str]]:
        return {m.provider_message_id: list(m.categories) for m in self.messages}

    def _write_labels(self, p: dict) -> None:
        rows = [m for m in self.messages if m.id == p.get("id", m.id)]
        if "lbl" in p:
            rows = [m for m in rows if p["lbl"] not in m.categories]
        else:
            rows = [m for m in rows if set(m.categories) & set(p["rm"])]
        for m in rows:
            m.categories = [c for c in m.categories if c not in p.get("rm", ())]
            m.categories += [p["lbl"]] if "lbl" in p else []
        if rows:
            self.log.append("mirror")

    async def execute(self, clause, params=None):
        sql, p = " ".join(str(clause).split()), params or {}
        one, many = None, []
        if "NOWAIT" in sql:
            if self.busy:
                self.busy -= 1
                if "SAVE" in self.after:
                    self.after.pop("SAVE")()  # type: ignore[operator]
                exc = RuntimeError("locked")
                exc.sqlstate = "55P03"  # type: ignore[attr-defined]
                raise exc
        elif sql.startswith("SELECT status, reason, classified_at"):
            one = self.status
        elif sql.startswith("SELECT s.thread_id FROM email_thread_status s"):
            if self.status and self.status.reason == mark_done.MANUAL_DONE_REASON:
                many = [SimpleNamespace(thread_id="t1")]
        elif sql.startswith(("SELECT id, provider_message_id, categories",
                             "SELECT id, categories",
                             "SELECT provider_message_id, categories")):
            many = [SimpleNamespace(**vars(m)) for m in self.messages]
        elif sql.startswith("SELECT id, received_at FROM email_messages"):
            one = SimpleNamespace(id="m3", received_at=_T0)
        elif sql.startswith("INSERT INTO email_thread_status"):
            self.write(p["st"], p["reason"])
            self.log.append("status")
            one = (1,)
        elif sql.startswith("UPDATE email_messages"):
            self._write_labels(p)
        elif sql.startswith("UPDATE email_accounts"):
            self.creds.append(p["creds"])
            self.log.append("creds")
        elif "credentials_encrypted FROM email_accounts" in sql:
            one = SimpleNamespace(email_address="me@contoso.test",
                                  provider="microsoft",
                                  credentials_encrypted="x")
        for start in [k for k in self.after if sql.startswith(k)]:
            self.after.pop(start)()  # type: ignore[operator]
        res = MagicMock()
        res.fetchone.return_value = one
        res.fetchall.return_value = many
        return res


class _Provider(_FakeProvider):
    """Records each call with the blocks that are open now, and keeps the
    labels that the mail server has."""

    def __init__(self, db: _Db, state: dict) -> None:
        super().__init__()
        self.db, self.state = db, state
        self.seen: list[tuple[str, int]] = []
        self.sent: list[tuple[str, list[str], list[str]]] = []
        self.remote = {k: set(v) for k, v in db.labels().items()}
        self.token: str | None = "t1"
        self.authed: bool | Exception = True
        self.on_label = None

    async def authenticate(self) -> bool:
        self.seen.append(("authenticate", self.state["open"]))
        self.db.log.append("authenticate")
        if isinstance(self.authed, Exception):
            raise self.authed
        return self.authed

    def credentials_dirty(self) -> bool:
        return self.token is not None

    def export_credentials(self) -> dict:
        return {"access_token": self.token}

    async def set_labels(self, pmid, add=None, remove=None):
        self.seen.append(("set_labels", self.state["open"]))
        self.db.log.append("set_labels")
        self.sent.append((pmid, list(add or []), list(remove or [])))
        if self.on_label is not None:
            await self.on_label(len(self.sent))
        self.remote[pmid] = (
            self.remote[pmid] | set(add or [])) - set(remove or [])


#: The three paths, and the label that each one ends with. The model of
#: :func:`_watch_model` answers DONE.
_PATHS = {
    "reply": (lambda: replyzero_mod._mark_thread_replied(
        _DC_ACC, "t1", sent_body="Thanks", sent_subject="Re"), "Done"),
    "fix": (lambda: replyzero_mod.apply_thread_status_correction(
        _DC_ACC, "t1", "AWAITING_REPLY"), "Awaiting Reply"),
    "learner": (lambda: replyzero_mod.apply_thread_status_correction(
        _DC_ACC, "t1", "AWAITING_REPLY", automated=True, seen={}),
        "Awaiting Reply"),
}


@pytest.fixture()
def env(monkeypatch, decide_env):  # noqa: F811
    """The real steps over :class:`_Db`. ``fail(n)`` is true, or an error, for
    each block by number that must get no connection."""
    db = _Db()
    state = {"open": 0, "opens": 0, "most": 0}
    provider = _Provider(db, state)
    out = SimpleNamespace(db=db, state=state, provider=provider, fail=None,
                          model=[], slept=[])
    counted = _open_count_session(state, db)

    def _double():
        bad = out.fail(state["opens"] + 1) if out.fail else False
        if bad:
            state["opens"] += 1
            raise bad if isinstance(bad, Exception) \
                else common_db.BackgroundSlotTimeout(1, 30)
        return counted()

    _dc_mode(monkeypatch, decide_env, "off")
    _flag(monkeypatch, False)
    patched = _watch_sessions(monkeypatch, state, db, double=_double)
    assert "gateway.routes.email.automation.label_settle" in patched
    _watch_model(monkeypatch, state, out.model)
    _patch_providers(monkeypatch, provider)
    for name, value in (
            ("build_thread_context", _dc_context()),
            ("_thread_is_self_only", False),
            ("_status_corrections_block", ""),
            ("_load_assistant_about", ("", ""))):
        monkeypatch.setattr(replyzero_mod, name, AsyncMock(return_value=value))

    async def _sleep(delay):
        out.slept.append((delay, state["open"]))

    monkeypatch.setattr(label_settle.asyncio, "sleep", _sleep)
    return out


@pytest.mark.parametrize("held_on", [False, True])
@pytest.mark.parametrize("path", sorted(_PATHS))
async def test_no_session_is_open_across_a_provider_or_model_call(
        path, held_on, env, monkeypatch):
    """``email-label-settle-no-session-across-io`` and
    ``email-label-settle-mirror-first``."""
    _flag(monkeypatch, held_on)
    run, label = _PATHS[path]
    await run()
    assert {n for n, _o in env.provider.seen} == {"authenticate", "set_labels"}
    assert _asks_inside_a_block(env.provider.seen) == []
    assert bool(env.model) == (path == "reply")
    assert _asks_inside_a_block(env.model) == []
    assert env.state["most"] == 1, "two sessions were open at once"
    # One call for each message that changed, and no more.
    follow = [("p2", [], ["Follow-up"])] if label == "Done" else []
    assert env.provider.sent == [
        ("p1", [], ["Needs Reply", "Receipt"]), *follow, ("p3", [label], [])]
    assert env.db.labels()["p3"] == [label]
    assert {k: set(v) for k, v in env.db.labels().items()} == env.provider.remote
    # The status, the sign-in, the token, the local labels, the provider.
    log = env.db.log
    order = [log.index(s) for s in (
        "status", "authenticate", "creds", "mirror", "set_labels")]
    assert order == sorted(order), log
    assert "mirror" not in log[log.index("set_labels"):]
    assert env.db.creds == ['enc:{"access_token": "t1"}'], "one token write"
    assert env.slept == []


async def test_the_fence_can_fail(env, monkeypatch):
    """The companion: a push inside the mirror block, and a second block inside
    it. Both checks see them."""
    real = label_settle._mirror_step

    async def _inside(*a):
        async with label_settle._tenant_session():
            got = await real(*a)
            for pmid, add, remove in label_settle._difference(*got):
                await env.provider.set_labels(pmid, add=add, remove=remove)
        return got[1], got[1]

    monkeypatch.setattr(label_settle, "_mirror_step", _inside)
    await _PATHS["fix"][0]()
    assert _asks_inside_a_block(env.provider.seen) == [("set_labels", 1)] * 2
    assert env.state["most"] == 2


async def test_a_thread_that_needs_no_change_calls_no_provider(env):
    for m in env.db.messages:
        m.categories = []
    env.db.messages[2].categories = ["Awaiting Reply"]
    await _PATHS["fix"][0]()
    assert env.provider.sent == []
    # The status, the account, the token and one mirror block. No look.
    assert env.state["opens"] == 4


# ── The token ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("path", sorted(_PATHS))
async def test_a_token_that_rotates_in_a_failed_call_is_stored(path, env):
    """A 401 in ``set_labels`` rotates the token, and the call then fails. Each
    message is refused, the local labels stay, and both tokens are stored."""
    async def _rotate(_n):
        env.provider.token = "t2"
        raise RuntimeError("Graph 503")

    env.provider.on_label = _rotate
    run, label = _PATHS[path]
    got = await run()
    assert env.db.creds == ['enc:{"access_token": "t1"}',
                            'enc:{"access_token": "t2"}']
    assert env.db.labels()["p3"] == [label]
    if path != "reply":
        assert got["ok"] is True


@pytest.mark.parametrize("path", sorted(_PATHS))
@pytest.mark.parametrize("authed", [
    False,
    ProviderSignInUnchecked("microsoft", "sign-in", "timeout")])
async def test_a_failed_sign_in_stores_the_token_and_changes_no_label(
        path, authed, env):
    env.provider.authed = authed
    before = env.db.labels()
    got = await _PATHS[path][0]()
    assert len(env.db.creds) == 1
    assert env.db.labels() == before and env.provider.sent == []
    if path != "reply":
        # A refused sign-in needs the member. A provider that did not answer
        # proves nothing, so that answer names no cause.
        why = {} if authed is not False else {"label_problem": "sign_in"}
        assert got == {"ok": True, "status": "AWAITING",
                       "label": "Awaiting Reply", "label_changed": False, **why}


async def test_the_token_is_stored_when_each_label_block_fails(env):
    # 1 the status, 2 the account, 3 the token, then the mirror twice.
    env.fail = lambda n: n >= 4
    got = await _PATHS["fix"][0]()
    assert got["ok"] is True
    assert len(env.db.creds) == 1 and env.provider.sent == []


@pytest.mark.parametrize("held_on", [False, True])
@pytest.mark.parametrize("reason", sorted(mark_done.STATUS_REASONS_WITH_LABELS))
def test_a_machine_write_never_stores_a_reason_of_the_member(
        reason, held_on, monkeypatch):
    _flag(monkeypatch, held_on)
    assert mark_done.automated_reason(reason) == "Auto-classified"
    assert mark_done.automated_reason("It asks a question.") == \
        "It asks a question."


# ── A full gate or a full pool ─────────────────────────────────────────────


_NO_CONN = {"gate": True, "pool": PoolTimeout("QueuePool limit")}


@pytest.mark.parametrize("why", sorted(_NO_CONN))
@pytest.mark.parametrize("block", [2, 3, 4, 5])
async def test_a_saved_status_is_never_reported_as_lost(why, block, env):
    """``email-label-settle-saved-is-saved``. One block after the status gets
    no connection. The answer stays a success, and only the account read (block
    2) and a second failure cost the labels."""
    env.fail = lambda n: _NO_CONN[why] if n == block else False
    got = await _PATHS["fix"][0]()
    assert got == {"ok": True, "status": "AWAITING", "label": "Awaiting Reply",
                   **({"label_changed": False} if block == 2 else {})}
    assert env.db.status.reason == "Fix correction"
    done = env.db.labels()["p3"] == ["Awaiting Reply"]
    assert done == (block != 2), "a block after the sign-in gets one retry"


async def test_a_status_that_was_not_written_is_reported(env):
    env.fail = lambda n: n == 1
    assert await _PATHS["fix"][0]() == {"ok": False}
    assert "status" not in env.db.log


async def test_the_status_write_of_a_reply_gets_one_retry(env):
    """The model answered, so one busy moment does not lose its answer."""
    env.fail = lambda n: n == 2
    await _PATHS["reply"][0]()
    assert env.db.status.status == "DONE"
    assert env.db.labels()["p3"] == ["Done"]


# ── The loop ends ──────────────────────────────────────────────────────────


async def test_two_workers_that_disagree_end_with_no_error(env):
    """Another worker changes a label during each round. The loop stops after
    its rounds, and nothing raises."""
    async def _other(_n):
        env.db.messages[0].categories = (
            ["Awaiting Reply"] if env.state["opens"] % 2 == 0 else [])

    env.provider.on_label = _other
    with structlog.testing.capture_logs() as caps:
        got = await _PATHS["fix"][0]()
    assert got["ok"] is True
    assert env.state["opens"] == 3 + label_settle._ROUNDS
    assert "email.label_rounds_spent" in {c["event"] for c in caps}


async def test_the_first_block_waits_for_a_busy_row_with_no_session(env):
    """The rules job holds a row. The step tries again, and the labels land."""
    env.db.busy = 3
    got = await _PATHS["fix"][0]()
    assert "label_changed" not in got
    assert env.slept == [(d, 0) for d in label_settle._MEMBER_FIRST_DELAYS[1:4]]
    assert env.db.labels()["p3"] == ["Awaiting Reply"]


@pytest.mark.parametrize("path", sorted(_PATHS))
async def test_rows_that_stay_busy_leave_the_label_and_say_so(path, env):
    """A Fix takes the short waits, because the member waits for its answer.
    The reply job and the learner take the long ones."""
    env.db.busy = 999
    before = env.db.labels()
    with structlog.testing.capture_logs() as caps:
        got = await _PATHS[path][0]()
    if path != "reply":
        assert got["ok"] is True and got["label_changed"] is False
        assert got["label_problem"] == "busy"
    assert env.db.labels() == before and env.provider.sent == []
    delays = (label_settle._MEMBER_FIRST_DELAYS if path == "fix"
              else label_settle._FIRST_DELAYS)
    assert env.slept == [(d, 0) for d in delays[1:]]
    [log] = [c for c in caps if c["event"] == "email.label_rows_busy"]
    assert log["thread_id"] == "t1"


async def test_the_label_step_of_a_fix_waits_less_than_15_seconds(env):
    """The worst case for busy rows: each step gets the rows at its last try,
    and each push finds a new difference. The waits of the label step stay
    under 15 s, and the proxy ends a request at 30 s. The lesson of the second
    block is not in this limit (§10.4.6, the known limits)."""
    env.db.busy = len(label_settle._MEMBER_FIRST_DELAYS) - 1

    async def _again(n):
        # Another writer brings a new status and its label during each push.
        env.db.busy = len(label_settle._MEMBER_LOOK_DELAYS) - 1
        status, label = ("FYI", "FYI") if n <= 2 else (
            "NEEDS_REPLY", "Needs Reply")
        env.db.write(status, "Auto-classified")
        env.db.messages[0].categories = [label]

    env.provider.on_label = _again
    got = await _PATHS["fix"][0]()
    assert "label_changed" not in got
    waits = [d for d, _open in env.slept]
    assert waits == [
        *label_settle._MEMBER_FIRST_DELAYS[1:],
        *label_settle._MEMBER_LOOK_DELAYS[1:] * (label_settle._ROUNDS - 1)]
    assert 10 < sum(waits) < 15


async def test_mail_that_arrives_between_the_two_reads_gets_its_label(env):
    """The sync adds a message between the two reads of the first block. The
    label goes on it, and the provider must hear that label."""
    def _mail() -> None:
        env.db.messages.append(SimpleNamespace(
            id="m4", provider_message_id="p4", folder="inbox", categories=[]))
        env.provider.remote["p4"] = set()

    env.db.after["SELECT id, provider_message_id, categories"] = _mail
    await _PATHS["fix"][0]()
    assert env.db.labels()["p4"] == ["Awaiting Reply"]
    assert env.provider.remote["p4"] == {"Awaiting Reply"}


async def test_a_label_of_another_writer_during_the_push_leaves_the_provider(
        env):
    """Another label job commits "Done" and sends it during the push. The
    status is still the one of this job, so its look takes "Done" off here. The
    provider must lose it too."""
    async def _other(n):
        if n == 1:
            env.db.messages[2].categories = ["Done"]
            env.provider.remote["p3"] = {"Done"}

    env.provider.on_label = _other
    await _PATHS["fix"][0]()
    assert env.db.labels()["p3"] == ["Awaiting Reply"]
    assert env.provider.remote["p3"] == {"Awaiting Reply"}


@pytest.mark.parametrize("status,ends", [("DONE", ["Done"]),
                                         ("NEEDS_REPLY", ["Needs Reply"])])
async def test_a_closed_task_ends_done_and_a_reopen_after_it_does_not(
        status, ends, env):
    """A task closed during the wait: "Done" goes on the thread. With the flag
    off, a reopen keeps the reason of the task, and its own job brings its
    labels. So the status decides too."""
    env.db.busy = 1
    env.db.messages[2].categories = ["Needs Reply"]
    env.db.after["SAVE"] = lambda: env.db.write(
        status, mark_done.TASK_DONE_REASON)
    await _PATHS["fix"][0]()
    assert env.db.labels()["p3"] == ends


def test_the_close_of_a_task_stores_the_reason_that_the_settle_step_reads():
    source = inspect.getsource(email_link.propagate_task_done_to_thread)
    assert source.count(f"'{mark_done.TASK_DONE_REASON}'") == 2


@pytest.mark.parametrize("busy", [0, 3])
async def test_the_label_step_of_a_tick_holds_no_session_and_waits_long(
        busy, env):
    """``tick-labels-after-commit`` (task 6520). The tick committed DONE. Its
    label step signs in and pushes with no session open, stores the rotated
    token, and takes the long waits, because no member waits for it."""
    env.db.write("DONE", mark_done.TASK_DONE_REASON)
    env.db.busy = busy
    await replyzero_mod.settle_closed_task(
        _DC_ACC, "t1", env.db.status.classified_at)
    assert {n for n, _o in env.provider.seen} == {"authenticate", "set_labels"}
    assert _asks_inside_a_block(env.provider.seen) == []
    assert env.state["most"] == 1, "two sessions were open at once"
    assert env.db.labels()["p3"] == ["Done"]
    assert {k: set(v) for k, v in env.db.labels().items()} == env.provider.remote
    assert env.db.creds == ['enc:{"access_token": "t1"}']
    assert env.slept == [(d, 0) for d in label_settle._FIRST_DELAYS[1:busy + 1]]


async def test_the_label_step_of_a_tick_tries_the_account_read_once_more(env):
    """One full pool at the first block must not lose the labels."""
    env.db.write("DONE", mark_done.TASK_DONE_REASON)
    env.fail = lambda n: n == 1
    await replyzero_mod.settle_closed_task(_DC_ACC, "t1", None)
    assert env.db.labels()["p3"] == ["Done"]


async def test_the_label_step_of_a_tick_waits_as_long_as_the_reply_job(env):
    env.db.write("DONE", mark_done.TASK_DONE_REASON)
    env.db.busy = 999
    with structlog.testing.capture_logs() as caps:
        await replyzero_mod.settle_closed_task(_DC_ACC, "t1", None)
    assert env.slept == [(d, 0) for d in label_settle._FIRST_DELAYS[1:]]
    [log] = [c for c in caps if c["event"] == "email.closed_task_labels_skipped"]
    assert log["problem"] == "busy"


async def test_a_look_that_gives_up_names_the_thread(env):
    """The rows stay busy after the push, so nobody can check it. The log says
    which thread."""
    async def _busy(_n):
        env.db.busy = 999

    env.provider.on_label = _busy
    with structlog.testing.capture_logs() as caps:
        got = await _PATHS["fix"][0]()
    assert "label_changed" not in got, "the local label did change"
    assert env.slept == [(d, 0) for d in label_settle._MEMBER_LOOK_DELAYS[1:]]
    [log] = [c for c in caps if c["event"] == "email.label_look_gave_up"]
    assert set(log) == {"event", "log_level", "account_id", "thread_id",
                        "why"}


async def test_no_read_comes_before_the_lock(env):
    """``email-label-settle-newest-wins``: a read before the wait is old when
    the lock arrives. Here a newer status and its label land during the wait."""
    env.db.busy = 1

    def _other() -> None:
        env.db.write("FYI", "Auto-classified")
        env.db.messages[1].categories = ["FYI"]
        env.provider.remote["p2"] = {"FYI"}

    env.db.after["SAVE"] = _other
    await _PATHS["fix"][0]()
    assert not any("Awaiting Reply" in add for _p, add, _r in env.provider.sent)
    assert env.db.labels()["p2"] == ["FYI"] == sorted(env.provider.remote["p2"])


async def test_an_older_job_leaves_the_labels_of_a_move_back_alone(env):
    """"Move back" puts "Follow-up" on a thread that needs a reply. The older
    Fix gets the rows after it, and it changes nothing."""
    env.db.busy = 1

    def _move_back() -> None:
        env.db.write("NEEDS_REPLY", mark_done.RESTORED_FOLLOW_UP_REASON)

    env.db.after["SAVE"] = _move_back
    before = env.db.labels()
    await _PATHS["fix"][0]()
    assert env.db.labels() == before and env.provider.sent == []


async def test_the_learner_puts_done_back_when_its_look_gave_up(env, monkeypatch):
    """The rows stay busy, so the look ends. A Done by hand that came during
    the push still gets its label (``mark_done.recheck_in_own_block``)."""
    _flag(monkeypatch, True)
    async def _click(n):
        env.db.busy = 999
        if n == 1:
            env.db.write("DONE", mark_done.MANUAL_DONE_REASON)

    env.provider.on_label = _click
    await _PATHS["learner"][0]()
    assert env.db.labels()["p3"] == ["Done"]
    assert env.provider.remote["p3"] == {"Done"}
    assert _asks_inside_a_block(env.provider.seen) == []


# ── The Fix route ──────────────────────────────────────────────────────────


def _rule(rid: str, name: str) -> dict:
    return {"id": rid, "name": name, "system_type": None, "enabled": True,
            "actions": []}


@pytest.fixture()
def fix(env, monkeypatch):
    """The route over :class:`_Db`, with the owner check and each write of a
    lesson as mocks."""
    mocks = SimpleNamespace(
        owner=AsyncMock(), rules=AsyncMock(return_value=[
            _rule("r-reply", "Needs Reply"), _rule("r-await", "Awaiting Reply"),
            _rule("r-news", "Newsletter")]),
        pattern=AsyncMock(return_value=True), guidance=AsyncMock(),
        mail=AsyncMock(), thread=AsyncMock())
    for name, mock in (("_assert_account_owner", mocks.owner),
                       ("_load_rules", mocks.rules),
                       ("_upsert_rule_pattern", mocks.pattern),
                       ("_upsert_rule_guidance", mocks.guidance),
                       ("_assert_mail_in_mailbox", mocks.mail),
                       ("_assert_thread_in_mailbox", mocks.thread)):
        monkeypatch.setattr(rules_mod, name, mock)

    async def _post(**kw):
        out.jobs = BackgroundTasks()
        body = {"account_id": _DC_ACC, "sender": "a@contoso.test",
                "expected": "r-await", "thread_id": "t1",
                "matched_rule_ids": ["r-news"], "pin_sender": True,
                "guidance": "Quotes wait for them.", **kw}
        return await rules_mod.rule_feedback(
            rules_mod.RuleFeedbackRequest(**body), background=out.jobs,
            user=SimpleNamespace(email="me@contoso.test"))

    out = SimpleNamespace(env=env, post=_post, jobs=None, **vars(mocks))
    return out


async def test_the_fix_route_holds_no_session_across_the_correction(fix):
    got = await fix.post()
    assert _asks_inside_a_block(fix.env.provider.seen) == []
    assert fix.env.state["most"] == 1, "the route held its block"
    assert got["learned"] == [
        {"rule_id": "r-await", "status_set": "AWAITING_REPLY"},
        {"rule_id": "r-news", "exclude": True}]
    assert got["created"] is True and "lesson_saved" not in got
    # The second block asks the owner and the pair again.
    assert fix.owner.await_count == 2 and fix.thread.await_count == 2


async def test_a_fix_with_no_lesson_opens_no_second_block(fix):
    got = await fix.post(matched_rule_ids=[], guidance=None)
    assert fix.owner.await_count == 1
    assert got["learned"] == [
        {"rule_id": "r-await", "status_set": "AWAITING_REPLY"}]
    assert got["created"] is True and "lesson_saved" not in got


@pytest.mark.parametrize("what", ["owner", "thread"])
async def test_a_foreign_pair_is_refused_before_any_act(what, fix):
    getattr(fix, what).side_effect = HTTPException(status_code=404)
    with pytest.raises(HTTPException):
        await fix.post()
    assert fix.env.db.log == [] and fix.env.provider.seen == []


@pytest.mark.parametrize("what", ["rule gone", "thread gone", "gate", "write"])
async def test_a_failed_lesson_does_not_hide_the_saved_status(what, fix):
    """``email-label-settle-saved-is-saved``: the status is saved, the lesson
    is not, and the answer says both."""
    env = fix.env
    if what == "rule gone":
        fix.rules.side_effect = [fix.rules.return_value,
                                 fix.rules.return_value[:1]]
    elif what == "thread gone":
        fix.thread.side_effect = [None, HTTPException(status_code=404)]
    elif what == "gate":
        # Blocks 1 to 5 are the route, the status, the account, the token and
        # the mirror. Block 6 is the look.
        env.fail = lambda n: n >= 7
    else:
        fix.guidance.side_effect = RuntimeError("no such column")
    got = await fix.post()
    assert env.db.status.reason == "Fix correction"
    assert got["status_correction"]["ok"] is True
    assert got["lesson_saved"] is False
    assert got["learned"] == [
        {"rule_id": "r-await", "status_set": "AWAITING_REPLY"}]
    assert got["label_correction"] is None


async def test_a_failed_lesson_with_no_saved_status_is_an_error(
        fix, monkeypatch):
    monkeypatch.setattr(replyzero_mod, "apply_thread_status_correction",
                        AsyncMock(return_value={"ok": False}))
    fix.guidance.side_effect = RuntimeError("no such column")
    with pytest.raises(RuntimeError):
        await fix.post()


async def test_a_full_gate_gives_the_lesson_one_retry(fix):
    fix.env.fail = lambda n: n == 7
    got = await fix.post()
    assert "lesson_saved" not in got
    fix.guidance.assert_awaited_once()


async def test_a_cleanup_fix_keeps_its_one_block(fix):
    got = await fix.post(expected="r-news", matched_rule_ids=[])
    assert fix.env.state["opens"] == 1
    assert got["status_correction"] is None
    assert got["learned"] == [{"rule_id": "r-news", "exclude": False}]


# ── The late label of a busy Fix (task 6488) ───────────────────────────────


#: A row that is busy for each try of the member's first block.
_PAST_THE_MEMBER = len(label_settle._MEMBER_FIRST_DELAYS)


@pytest.mark.parametrize("held_on", [False, True])
async def test_a_busy_fix_gets_its_label_after_the_answer(
        held_on, fix, monkeypatch):
    """``fix-late-label``. The rows get free after the waits of the member."""
    _flag(monkeypatch, held_on)
    env = fix.env
    env.db.busy = _PAST_THE_MEMBER + 3
    before = env.db.labels()
    got = await fix.post()
    assert got["status_correction"] == {
        "ok": True, "status": "AWAITING", "label": "Awaiting Reply",
        "label_changed": False, "label_problem": "busy", "label_later": True}
    # The answer is JSON, and the stamp of the write is not in it.
    assert json.loads(json.dumps(got)) == got
    assert str(env.db.status.classified_at.year) not in json.dumps(got)
    assert env.db.labels() == before and env.provider.sent == []
    assert len(fix.jobs.tasks) == 1

    env.provider.seen.clear()
    env.slept.clear()
    await fix.jobs()
    assert env.db.labels()["p3"] == ["Awaiting Reply"]
    assert {k: set(v) for k, v in env.db.labels().items()} == env.provider.remote
    assert {n for n, _o in env.provider.seen} == {"authenticate", "set_labels"}
    assert _asks_inside_a_block(env.provider.seen) == []
    assert env.slept == [(d, 0) for d in label_settle._FIRST_DELAYS[1:4]]
    assert env.state["most"] == 1, "two sessions were open at once"


async def test_the_late_label_fence_can_fail(fix, monkeypatch):
    """The companion: a step that runs inside a block of its caller. The two
    checks of ``fix-late-label`` see it."""
    env, real = fix.env, replyzero_mod.settle_thread

    async def _inside(*a, **kw):
        async with label_settle._tenant_session():
            return await real(*a, **kw)

    env.db.busy = _PAST_THE_MEMBER + 1
    await fix.post()
    monkeypatch.setattr(replyzero_mod, "settle_thread", _inside)
    env.provider.seen.clear()
    env.slept.clear()
    await fix.jobs()
    assert _asks_inside_a_block(env.provider.seen) != []
    assert [o for _d, o in env.slept] == [1]
    assert env.state["most"] == 2


@pytest.mark.parametrize("end", [
    "not busy", "sign_in", "sign_in raises", "not saved", "cleanup rule"])
async def test_no_other_end_of_a_fix_queues_a_label_step(end, fix):
    env, body = fix.env, {}
    if end == "sign_in":
        env.provider.authed = False
    elif end == "sign_in raises":
        env.provider.authed = RuntimeError("timeout")
    elif end == "not saved":
        env.db.busy = 999
        env.fail = lambda n: n == 2  # block 1 is the route
    elif end == "cleanup rule":
        body = {"expected": "r-news", "matched_rule_ids": []}
    got = await fix.post(**body)
    assert fix.jobs.tasks == []
    assert "label_later" not in json.dumps(got)
    if end == "not busy":
        assert got["status_correction"] == {
            "ok": True, "status": "AWAITING", "label": "Awaiting Reply"}


async def test_the_learner_queues_no_label_step(env):
    jobs = BackgroundTasks()
    env.db.busy = 999
    got = await replyzero_mod.apply_thread_status_correction(
        _DC_ACC, "t1", "AWAITING_REPLY", automated=True, seen={},
        background=jobs)
    assert got["label_problem"] == "busy" and "label_later" not in got
    assert jobs.tasks == []


async def test_a_late_label_that_meets_busy_rows_says_so_once(fix):
    env = fix.env
    env.db.busy = 999
    await fix.post()
    before = env.db.labels()
    env.slept.clear()
    with structlog.testing.capture_logs() as caps:
        await fix.jobs()
    assert env.slept == [(d, 0) for d in label_settle._FIRST_DELAYS[1:]]
    assert env.db.labels() == before and env.provider.sent == []
    [log] = [c for c in caps if c["event"].startswith("email.fix_labels")]
    assert log["event"] == "email.fix_labels_skipped"
    assert log["account_id"] == _DC_ACC and log["problem"] == "busy"


@pytest.mark.parametrize("why", sorted(_NO_CONN))
@pytest.mark.parametrize("block", [1, 3])
@pytest.mark.parametrize("times", [1, 2])
async def test_a_late_label_block_with_no_connection_gets_one_retry(
        times, block, why, fix):
    """Block 1 of the step reads the mailbox, block 2 stores the token, and
    block 3 is the first label block."""
    env = fix.env
    env.db.busy = _PAST_THE_MEMBER
    await fix.post()
    first = env.state["opens"] + block
    env.fail = lambda n: _NO_CONN[why] if first <= n < first + times else False
    with structlog.testing.capture_logs() as caps:
        await fix.jobs()
    assert (env.db.labels()["p3"] == ["Awaiting Reply"]) is (times == 1)
    failed = [c for c in caps if c["event"] == "email.fix_labels_failed"]
    assert [c["account_id"] for c in failed] == [_DC_ACC] * (times - 1)


@pytest.mark.parametrize("what", ["thread gone", "write"])
async def test_a_failed_lesson_keeps_the_late_label(what, fix):
    """FastAPI drops the queue of a request that ends with an error. A failed
    lesson is a success of the route, so the step still runs."""
    if what == "thread gone":
        fix.thread.side_effect = [None, HTTPException(status_code=404)]
    else:
        fix.guidance.side_effect = RuntimeError("no such column")
    fix.env.db.busy = _PAST_THE_MEMBER
    got = await fix.post()
    assert got["lesson_saved"] is False
    assert got["status_correction"]["label_later"] is True
    await fix.jobs()
    assert fix.env.db.labels()["p3"] == ["Awaiting Reply"]


# ── R8 ─────────────────────────────────────────────────────────────────────


class _Remote(_FakeProvider):
    """A mail server that keeps the labels of each message. ``during`` is one
    ``(call, async hook)``: the hook runs once, before that call lands."""

    def __init__(self) -> None:
        super().__init__()
        self.remote: dict[str, set[str]] = {}
        self.during: tuple[str, object] | None = None
        #: The organization that was bound at each sign-in.
        self.tenants: list[str | None] = []

    async def _hook(self, name: str) -> None:
        if self.during and self.during[0] == name:
            hook, self.during = self.during[1], None
            await hook()

    async def authenticate(self) -> bool:
        self.tenants.append(common_db.current_tenant())
        await self._hook("authenticate")
        return True

    async def set_labels(self, pmid, add=None, remove=None):
        await self._hook("set_labels")
        labels = self.remote.setdefault(pmid, set())
        labels |= set(add or [])
        labels -= set(remove or [])


_WRITERS = ("fix", "reply", "rules", "done", "dismiss", "task")

#: The pair that ends wrong in the orders that :meth:`_pair` runs, as on main:
#: two writers that wait for one held row, and a provider that signs in at once.
#: Each writer here reads the labels before it waits for a row, or holds a row
#: across a provider call. §10.4.6 of the spec has the table. ⚠️ This is not the
#: list of all wrong ends. A slow sign-in has tests of its own
#: (``test_a_slow_sign_in_beats_a_later_write_known_limit``). EM-T4a-3 PR 5 took
#: the pairs of the rules job out. EM-T4a-4 takes this one out.
_STILL_WRONG = {frozenset(("dismiss", "done"))}


def test_the_matrix_excuses_no_pair_with_a_split_writer():
    """In the orders of the matrix only. It says nothing about other orders.
    The split writers are the Fix, the reply, the tick of a task (task 6520)
    and the rules job (EM-T4a-3 PR 5)."""
    assert not {"fix", "reply", "task", "rules"} & set().union(*_STILL_WRONG)


@_DB_GATE
class TestTheLabelsOnPostgres:
    """The guards on a real Postgres, as the non-owner role ``acb_app_h3rls``
    under FORCE RLS. Only the provider and the model are fakes."""

    @pytest.fixture()
    async def world(self, promoted, app_engine, monkeypatch, decide_env):  # noqa: F811
        _assert_non_priv(app_engine)
        p = promoted
        _dc_mode(monkeypatch, decide_env, "off")
        _flag(monkeypatch, False)
        acc = _seed_account(p.admin_engine, org=p.org_b, owner="b@contoso.test")
        tid = f"t-ls-{uuid.uuid4().hex[:8]}"
        at = datetime.now(UTC) - timedelta(hours=2)
        old = _seed_message(p.admin_engine, org=p.org_b, account_id=acc,
                            thread_id=tid, received_at=at - timedelta(hours=1),
                            categories=["Needs Reply"])
        new = _seed_message(p.admin_engine, org=p.org_b, account_id=acc,
                            thread_id=tid, received_at=at, categories=["Receipt"])
        w = SimpleNamespace(p=p, acc=acc, tid=tid, old=old, new=new, at=at,
                            on_model=None, monkeypatch=monkeypatch)
        self._sql(w, "INSERT INTO email_thread_status (account_id, thread_id, "
                  "status, last_message_id, last_message_at, reason, "
                  "classified_at, organization_id) VALUES (CAST(:a AS uuid), :t, "
                  "'NEEDS_REPLY', CAST(:m AS uuid), :at, 'seed', :at, "
                  "CAST(:o AS uuid))", m=new, at=at, o=p.org_b)
        w.provider = _Remote()
        for mid in (old, new):
            w.provider.remote[self._pmid(w, mid)] = set(self._labels(w, mid))
        _patch_providers(monkeypatch, w.provider)
        monkeypatch.setattr(mark_done, "_instantiate_provider",
                            lambda *_a, **_kw: w.provider)

        async def _ask(*_a, **_kw):
            if w.on_model is not None:
                hook, w.on_model = w.on_model, None
                await hook()
            return "AWAITING_REPLY", True

        monkeypatch.setattr(replyzero_mod, "_llm_determine_thread_status", _ask)
        app_dsn = p.app_url.render_as_string(hide_password=False)
        async with tenant_engine_scope(app_dsn):
            with _bound(p.org_b):
                yield w

    @staticmethod
    def _sql(w, sql: str, **params) -> None:
        with w.p.admin_engine.begin() as c:
            c.execute(text(sql), {"a": w.acc, "t": w.tid, **params})

    @staticmethod
    def _pmid(w, mid: str) -> str:
        return _scalar(w.p.admin_engine, "SELECT provider_message_id FROM "
                       "email_messages WHERE id = CAST(:m AS uuid)", {"m": mid})

    @staticmethod
    def _labels(w, mid: str) -> list[str]:
        return list(_scalar(w.p.admin_engine, "SELECT categories FROM "
                            "email_messages WHERE id = CAST(:m AS uuid)",
                            {"m": mid}) or [])

    def _all(self, w) -> set[str]:
        return {lab for r in _rows(
            w.p.admin_engine, "SELECT categories FROM email_messages "
            f"{_BY_ACCOUNT} AND thread_id = :t", {"a": w.acc, "t": w.tid})
            for lab in r["categories"] or []}

    @staticmethod
    def _status(w) -> tuple[str, str]:
        [r] = _rows(w.p.admin_engine, "SELECT status, reason FROM "
                    f"email_thread_status {_BY_ACCOUNT} AND thread_id = :t",
                    {"a": w.acc, "t": w.tid})
        return r["status"], r["reason"]

    def _same_there(self, w) -> None:
        """The mail server shows the local labels."""
        for r in _rows(w.p.admin_engine, "SELECT provider_message_id AS p, "
                       f"categories AS c FROM email_messages {_BY_ACCOUNT}",
                       {"a": w.acc}):
            assert w.provider.remote.get(r["p"], set()) == set(r["c"] or [])

    @staticmethod
    async def _reply(w):
        await replyzero_mod._mark_thread_replied(
            w.acc, w.tid, sent_body="Thanks", sent_subject="Re")

    @staticmethod
    async def _fix(w, key: str = "FYI", **kw):
        return await replyzero_mod.apply_thread_status_correction(
            w.acc, w.tid, key, **kw)

    def _machine(self, w, status: str = "FYI", reason: str = "Auto-classified"):
        """An automated write of the status that brings no label, as a filed
        thread, a match with no conversation rule or Auto-run off does."""
        async def _write() -> None:
            async with email_core._tenant_session() as db:
                await replyzero_mod._upsert_thread_status(
                    db, w.acc, w.tid, status, w.new, w.at, reason,
                    preserve_done=True)
        return _write

    # ── org B only ──

    @pytest.mark.parametrize("held_on", [False, True])
    @pytest.mark.parametrize("path", ["reply", "fix", "learner"])
    async def test_the_writes_land_in_b(self, path, held_on, world, monkeypatch):
        w = world
        _flag(monkeypatch, held_on)
        if path == "reply":
            await self._reply(w)
        elif path == "fix":
            got = await self._fix(w, "AWAITING_REPLY")
            assert got["ok"] is True
        else:
            _owned, seen = await mark_done.owned_and_seen(w.acc, [w.tid])
            got = await self._fix(w, "AWAITING_REPLY", automated=True, seen=seen)
            assert got["ok"] is True
        assert self._status(w)[0] == "AWAITING"
        assert self._labels(w, w.old) == []
        assert self._labels(w, w.new) == ["Awaiting Reply"]
        self._same_there(w)
        _isolated(w.p, "email_thread_status", w.acc, expect_b=1)
        labelled = (f"SELECT count(*) FROM email_messages {_BY_ACCOUNT} "
                    "AND 'Awaiting Reply' = ANY(categories)")
        assert _count_as(w.p.app_url, w.p.org_b, labelled, {"a": w.acc}) == 1
        assert _count_as(w.p.app_url, w.p.org_a, labelled, {"a": w.acc}) == 0
        assert _scalar(w.p.admin_engine, "SELECT credentials_encrypted FROM "
                       "email_accounts WHERE id = CAST(:a AS uuid)",
                       {"a": w.acc}) == 'enc:{"access_token": "rotated"}'

    # ── a write during the model call ──

    @pytest.mark.parametrize("held_on", [False, True])
    async def test_a_fix_during_the_model_call_wins(
            self, held_on, world, monkeypatch):
        """``email-label-settle-newest-wins``: the member's act is newer than
        the first read of the reply job, so the reply writes nothing."""
        _flag(monkeypatch, held_on)
        world.on_model = lambda: self._fix(world, "FYI")
        await self._reply(world)
        assert self._status(world) == ("FYI", "Fix correction")
        assert self._all(world) == {"FYI"}
        self._same_there(world)

    @pytest.mark.parametrize("reason,status", [
        (mark_done.MANUAL_DONE_REASON, "DONE"),
        (mark_done.RESTORED_REASON, "NEEDS_REPLY"),
        (mark_done.REOPENED_REASON, "NEEDS_REPLY"),
        ("Dismissed by the user", "FYI"),
        ("Marked done", "DONE")])
    async def test_each_other_act_of_the_member_wins(
            self, reason, status, world, monkeypatch):
        # "Marked done" is the first Done of a thread with the flag off.
        _flag(monkeypatch, reason != "Marked done")

        async def _act() -> None:
            self._sql(world, "UPDATE email_thread_status SET status = :s, "
                      "reason = :r, classified_at = now() WHERE thread_id = :t "
                      "AND account_id = CAST(:a AS uuid)", s=status, r=reason)

        world.on_model = _act
        await self._reply(world)
        assert self._status(world) == (status, reason)
        assert "Awaiting Reply" not in self._all(world)

    @pytest.mark.parametrize("held_on", [False, True])
    async def test_an_older_act_of_the_member_does_not_void_the_reply(
            self, held_on, world, monkeypatch):
        """The other order: the Fix came first, and then the member sent."""
        _flag(monkeypatch, held_on)
        await self._fix(world, "FYI")
        await self._reply(world)
        assert self._status(world)[0] == "AWAITING"
        assert self._all(world) == {"Awaiting Reply"}
        self._same_there(world)

    @pytest.mark.parametrize("held_on", [False, True])
    @pytest.mark.parametrize("reason", ["Auto-classified", None])
    async def test_a_machine_write_during_the_model_call_does_not(
            self, reason, held_on, world, monkeypatch):
        """A rules job stores NEEDS_REPLY for the older inbound mail while the
        model thinks. The reply still wins. A row with no reason too."""
        _flag(monkeypatch, held_on)

        async def _write() -> None:
            await self._machine(world, "NEEDS_REPLY")()
            if reason is None:
                self._sql(world, "UPDATE email_thread_status SET reason = NULL "
                          "WHERE thread_id = :t AND account_id = CAST(:a AS uuid)")

        world.on_model = _write
        await self._reply(world)
        assert self._status(world) == ("AWAITING", "Replied — AWAITING_REPLY")
        assert self._all(world) == {"Awaiting Reply"}
        self._same_there(world)

    @pytest.mark.parametrize("held_on", [False, True])
    async def test_newer_inbound_mail_keeps_its_guard(
            self, held_on, world, monkeypatch):
        _flag(monkeypatch, held_on)
        w = world

        async def _mail() -> None:
            _seed_message(w.p.admin_engine, org=w.p.org_b, account_id=w.acc,
                          thread_id=w.tid, received_at=datetime.now(UTC))

        w.on_model = _mail
        await self._reply(w)
        assert self._status(w) == ("NEEDS_REPLY", "seed")
        assert self._all(w) == {"Needs Reply", "Receipt"}

    async def test_a_done_with_the_flag_off_keeps_the_behaviour_of_main(
            self, world):
        """The case that the row cannot tell: with the flag off, a Done of a
        thread that has a row keeps the reason of the row. So the reply wins,
        as on main. It is a known limit of the spec."""
        async def _done() -> None:
            self._sql(world, "UPDATE email_thread_status SET status = 'DONE', "
                      "classified_at = now() WHERE thread_id = :t "
                      "AND account_id = CAST(:a AS uuid)")

        world.on_model = _done
        await self._reply(world)
        assert self._status(world)[0] == "AWAITING"

    # ── a write after the status ──

    @pytest.mark.parametrize("held_on", [False, True])
    @pytest.mark.parametrize("call", ["authenticate", "set_labels"])
    @pytest.mark.parametrize("older", ["reply", "fix"])
    async def test_a_fix_after_the_status_keeps_its_labels(
            self, older, call, held_on, world, monkeypatch):
        """A newer Fix commits, and sends its labels, while the older job signs
        in or sends its own. The older calls land last at the mail server. Both
        sides end with the label of the Fix."""
        _flag(monkeypatch, held_on)
        world.provider.during = (call, lambda: self._fix(world, "FYI"))
        if older == "reply":
            await self._reply(world)
        else:
            await self._fix(world, "AWAITING_REPLY")
        assert self._status(world) == ("FYI", "Fix correction")
        assert self._all(world) == {"FYI"}
        self._same_there(world)

    @pytest.mark.parametrize("call", ["authenticate", "set_labels"])
    async def test_a_newer_machine_write_with_no_label_leaves_no_old_one(
            self, call, world):
        """Some automated writers bring no label. The older job then takes off
        each label that the new status does not allow, and adds none."""
        world.provider.during = (call, self._machine(world, "FYI"))
        await self._reply(world)
        assert self._status(world) == ("FYI", "Auto-classified")
        assert not self._all(world) & {"Needs Reply", "Awaiting Reply"}
        self._same_there(world)

    async def test_a_newer_machine_write_of_the_same_status_keeps_the_label(
            self, world):
        world.provider.during = (
            "authenticate", self._machine(world, "AWAITING", "Inbound"))
        await self._reply(world)
        assert self._all(world) == {"Awaiting Reply"}
        self._same_there(world)

    @pytest.mark.parametrize("path", ["reply", "learner"])
    async def test_a_done_by_hand_during_the_push_ends_done(
            self, path, world, monkeypatch):
        """The job of the click does not run here. The older job puts "Done"
        on the thread, because the click leaves busy rows to the writer."""
        w = world
        _flag(monkeypatch, True)

        async def _click() -> None:
            self._sql(w, "UPDATE email_thread_status SET status = 'DONE', "
                      "reason = :r, classified_at = now(), last_message_at = "
                      "now() WHERE thread_id = :t AND account_id = "
                      "CAST(:a AS uuid)", r=mark_done.MANUAL_DONE_REASON)

        w.provider.during = ("set_labels", _click)
        if path == "reply":
            await self._reply(w)
        else:
            await self._fix(w, "AWAITING_REPLY", automated=True, seen={
                w.tid: w.at})
        assert self._status(w) == ("DONE", mark_done.MANUAL_DONE_REASON)
        assert self._all(w) == {"Done"}
        self._same_there(w)

    async def test_two_replies_at_once_agree(self, world):
        """A second reply job runs whole while the first one sends labels."""
        world.provider.during = ("set_labels", lambda: self._reply(world))
        await self._reply(world)
        assert self._all(world) == {"Awaiting Reply"}
        self._same_there(world)

    async def test_the_fix_route_teaches_after_the_status(
            self, world, monkeypatch):
        """The route with its real SQL, and a rule that goes away between the
        two blocks."""
        w = world
        with w.p.admin_engine.begin() as c:
            rid = str(c.execute(text(
                "INSERT INTO email_rules (account_id, name, instructions, "
                "enabled, system_type, organization_id) VALUES "
                "(CAST(:a AS uuid), 'FYI', 'x', true, 'FYI', "
                "CAST(:o AS uuid)) RETURNING id"),
                {"a": w.acc, "o": w.p.org_b}).scalar_one())
        monkeypatch.setattr(rules_mod, "_assert_account_owner", AsyncMock())
        req = rules_mod.RuleFeedbackRequest(
            account_id=w.acc, sender="", expected=rid, message_id=w.new,
            guidance="A receipt needs no reply.")
        user = SimpleNamespace(email="b@contoso.test")
        got = await rules_mod.rule_feedback(
            req, background=BackgroundTasks(), user=user)
        assert got["status_correction"]["ok"] is True
        assert "lesson_saved" not in got
        _isolated(w.p, "email_rule_guidance", w.acc, expect_b=1)

        async def _gone() -> None:
            self._sql(w, "DELETE FROM email_rules WHERE id = CAST(:r AS uuid)",
                      r=rid)

        w.provider.during = ("authenticate", _gone)
        got = await rules_mod.rule_feedback(
            req, background=BackgroundTasks(), user=user)
        assert got["status_correction"]["ok"] is True
        assert got["lesson_saved"] is False

    # ── two writers and a row that another one holds ──

    @staticmethod
    async def _rules_job(w, before_commit=None):
        """The projection of the rules job in its final block, and then its
        label step (EM-T4a-3 PR 5). *before_commit* runs at the end of the
        block."""
        async with email_core._tenant_session() as db:
            step = await replyzero_mod.project_for_labels(
                db, w.acc,
                SimpleNamespace(id=w.new, thread_id=w.tid, received_at=w.at),
                [{"rule": {"name": "Needs Reply", "system_type": "REPLY"},
                  "reason": "It asks a question."}], labels=True)
            if before_commit is not None:
                await before_commit()
        await label_settle.settle_step(
            label_settle.Mailbox(w.acc, w.provider, None), step)

    @staticmethod
    async def _resolve(w, **body):
        jobs = BackgroundTasks()
        await replyzero_mod.resolve_thread(
            replyzero_mod.ThreadResolveRequest(
                account_id=w.acc, thread_id=w.tid, **body),
            jobs, user=_user(w.p.org_b, "feature:email"))
        await jobs()

    @staticmethod
    def _linked_task(w) -> str:
        """An open task of the member, captured from the thread of *w*."""
        if getattr(w, "board", None) is None:
            w.board = board.project(w.p, w.p.org_b, _B)
        tid = board.task(w.p, w.p.org_b, _B, w.board, assignee=_B)
        with w.p.admin_engine.begin() as c:
            c.execute(text("UPDATE pm_tasks SET origin = CAST(:o AS jsonb) "
                           "WHERE id = CAST(:t AS uuid)"),
                      {"t": tid, "o": json.dumps({
                          "kind": "email", "account_id": w.acc,
                          "thread_id": w.tid})})
        return tid

    async def _tick(self, w, task_id: str, route: str = "complete") -> list:
        """The REAL route, up to its answer. Returns the background jobs, which
        the server runs after that."""
        jobs, who = BackgroundTasks(), board._principal(_B, w.p.org_b)
        if route == "complete":
            await pm_personal.complete_task(task_id, jobs, user=who)
        else:
            await pm_personal.organize_my_task(
                task_id, pm_personal.OrganizeIn(kind="do-now"), jobs, user=who)
        return jobs

    async def _closed_task(self, w):
        await (await self._tick(w, self._linked_task(w)))()

    @staticmethod
    def _task_is_done(w, task_id: str) -> bool:
        return _scalar(w.p.admin_engine, "SELECT s.category FROM pm_tasks t JOIN "
                       "pm_task_statuses s ON s.id = t.status_id WHERE "
                       "t.id = CAST(:t AS uuid)", {"t": task_id}) == "done"

    def _writer(self, w, name: str, other: str):
        return {
            "fix": lambda: self._fix(
                w, "FYI" if other == "reply" else "AWAITING_REPLY"),
            "reply": lambda: self._reply(w),
            "rules": lambda: self._rules_job(w),
            "done": lambda: self._resolve(w, done=True),
            "dismiss": lambda: self._resolve(w, done=True, dismiss=True),
            "task": lambda: self._closed_task(w),
        }[name]()

    def _thread(self, w):
        """A new thread in the mailbox of *w*, as :meth:`world` seeds it."""
        n = SimpleNamespace(**vars(w))
        n.tid = f"t-pair-{uuid.uuid4().hex[:8]}"
        for name, hours, labels in (("old", 1, ["Needs Reply"]),
                                    ("new", 0, ["Receipt"])):
            mid = _seed_message(
                w.p.admin_engine, org=w.p.org_b, account_id=w.acc,
                thread_id=n.tid, received_at=w.at - timedelta(hours=hours),
                categories=labels)
            setattr(n, name, mid)
            w.provider.remote[self._pmid(w, mid)] = set(labels)
        self._sql(n, "INSERT INTO email_thread_status (account_id, thread_id, "
                  "status, last_message_id, last_message_at, reason, "
                  "classified_at, organization_id) VALUES (CAST(:a AS uuid), :t, "
                  "'NEEDS_REPLY', CAST(:m AS uuid), :at, 'seed', :at, "
                  "CAST(:o AS uuid))", m=n.new, at=w.at, o=w.p.org_b)
        return n

    async def _pair(self, w, first: str, second: str, held: str) -> dict:
        """*first* starts, then *second*, while a third block holds one message
        row. Returns what each place says at the end."""
        got, free = asyncio.Event(), asyncio.Event()

        async def _hold() -> None:
            async with email_core._tenant_session() as db:
                await db.execute(text(
                    "UPDATE email_messages SET updated_at = now() "
                    "WHERE id = CAST(:m AS uuid)"), {"m": getattr(w, held)})
                got.set()
                await free.wait()

        holder = asyncio.create_task(_hold())
        await got.wait()
        one = asyncio.create_task(self._writer(w, first, second))
        await asyncio.sleep(0.15)
        two = asyncio.create_task(self._writer(w, second, first))
        await asyncio.sleep(0.15)
        free.set()
        # Two writers that wait for each other wait for 10 minutes. A busy box
        # needs some seconds, so only a pair that is known to hang gets 4 s.
        jobs = asyncio.gather(holder, one, two)
        limit = 4 if frozenset((first, second)) in _STILL_WRONG else 20
        done, _open = await asyncio.wait({jobs}, timeout=limit)
        if not done:
            waits = _rows(w.p.admin_engine, "SELECT left(query, 80) AS q, "
                          "wait_event_type AS e FROM pg_stat_activity WHERE "
                          "datname = current_database() AND state <> 'idle' "
                          "AND pid <> pg_backend_pid()", {})
            jobs.cancel()
            await asyncio.gather(jobs, return_exceptions=True)
            return {"hang": waits}
        jobs.result()
        # "Mark done" with the flag on sends the conversation labels only, so
        # a cleanup label stays at the provider with no second writer too.
        talk = set(mark_done._CONVERSATION_LABELS)
        there = {lab for mid in (w.old, w.new)
                 for lab in w.provider.remote[self._pmid(w, mid)]}
        return {"status": label_settle._STATUS_LABELS[self._status(w)[0]],
                "here": sorted(self._all(w) & talk),
                "there": sorted(there & talk)}

    @staticmethod
    def _quick(w, monkeypatch) -> None:
        """Short waits, a provider that takes time, and the owner check of the
        two routes as mocks."""
        for name in ("_FIRST_DELAYS", "_LOOK_DELAYS", "_MEMBER_FIRST_DELAYS",
                     "_MEMBER_LOOK_DELAYS"):
            monkeypatch.setattr(label_settle, name, (0, *[0.02] * 500))
        monkeypatch.setattr(mark_done, "SETTLE_DELAYS", (0, *[0.02] * 500))
        monkeypatch.setattr(replyzero_mod, "_assert_account_owner", AsyncMock())
        real = w.provider.set_labels

        async def _slow(pmid, add=None, remove=None):
            await asyncio.sleep(0.06)
            await real(pmid, add=add, remove=remove)

        w.provider.set_labels = _slow

    @pytest.mark.parametrize("held_on", [False, True])
    @pytest.mark.parametrize("first", _WRITERS)
    async def test_the_final_state_of_two_writers(
            self, first, held_on, world, monkeypatch):
        """Each pair in both orders, with each message row held. The status, the
        local label and the provider agree at the end, except for the pairs of
        ``_STILL_WRONG``. Each sign-in is quick here."""
        _flag(monkeypatch, held_on)
        self._quick(world, monkeypatch)
        wrong = {}
        for second in _WRITERS:
            for held in ("old", "new"):
                got = await self._pair(
                    self._thread(world), first, second, held)
                if got != {k: got.get("status") if k == "status"
                           else [got.get("status")]
                           for k in ("status", "here", "there")}:
                    wrong[(first, second, held)] = got
        wrong = {k: v for k, v in wrong.items()
                 if frozenset(k[:2]) not in _STILL_WRONG}
        assert wrong == {}

    def _deadlocks(self, w) -> int:
        with w.p.admin_engine.connect() as c:
            c.execute(text("SELECT pg_stat_clear_snapshot()"))
            return int(c.execute(text(
                "SELECT deadlocks FROM pg_stat_database "
                "WHERE datname = current_database()")).scalar_one() or 0)

    @pytest.mark.parametrize("held_on", [False, True])
    async def test_the_split_writers_deadlock_with_nobody(
            self, held_on, world, monkeypatch):
        """Both writers at once, beside each other writer. The server counts a
        deadlock when the backend sends its stats."""
        _flag(monkeypatch, held_on)
        self._quick(world, monkeypatch)
        before = self._deadlocks(world)
        for other in _WRITERS:
            w = self._thread(world)
            async with asyncio.timeout(20):
                await asyncio.gather(*(self._writer(w, n, "rules") for n in (
                    "fix", other, "reply", "fix")))
        await asyncio.sleep(1.2)
        assert self._deadlocks(world) == before

    @pytest.mark.parametrize("held_on", [False, True])
    @pytest.mark.parametrize("where", ["block", "push"])
    async def test_a_fix_beside_a_rules_job_ends_with_one_label(
            self, where, held_on, world, monkeypatch):
        """Fix round 1, point 1. The member fixes the status while the rules job
        is in its final block, or in its label call after the commit (PR 5).
        In the label call the Fix is the newer write, so it wins, here and at
        the provider. No Fix waits for a label call."""
        w = world
        _flag(monkeypatch, held_on)
        self._quick(w, monkeypatch)
        self._sql(w, "UPDATE email_messages SET categories = '{FYI}' WHERE "
                  "thread_id = :t AND account_id = CAST(:a AS uuid)")
        for mid in (w.old, w.new):
            w.provider.remote[self._pmid(w, mid)] = {"FYI"}
        inside, fixed, real = (
            asyncio.Event(), asyncio.Event(), w.provider.set_labels)

        async def _block() -> None:
            inside.set()
            await asyncio.sleep(0.4)

        async def _slow(pmid, add=None, remove=None):
            if where == "push" and asyncio.current_task().get_name() == "rules":
                inside.set()
                await fixed.wait()
            await real(pmid, add=add, remove=remove)

        w.provider.set_labels = _slow
        async with asyncio.timeout(20):
            job = asyncio.create_task(self._rules_job(
                w, _block if where == "block" else None), name="rules")
            await inside.wait()
            await self._fix(w, "AWAITING_REPLY")
            fixed.set()
            await job
        if where == "push":
            assert self._status(w)[0] == "AWAITING"
        want = label_settle._STATUS_LABELS[self._status(w)[0]]
        assert self._all(w) == {want}
        self._same_there(w)

    @pytest.mark.parametrize("order", list(itertools.permutations(
        ("done", "rules", "fix"))), ids="-".join)
    async def test_a_done_a_rules_job_and_a_fix_agree(
            self, order, world, monkeypatch):
        """Three writers wait for one held row, with the flag on. Before PR 5,
        one order ended with a status and no local label."""
        _flag(monkeypatch, True)
        self._quick(world, monkeypatch)
        w = self._thread(world)
        got, free = asyncio.Event(), asyncio.Event()

        async def _hold() -> None:
            async with email_core._tenant_session() as db:
                await db.execute(text(
                    "UPDATE email_messages SET updated_at = now() "
                    "WHERE id = CAST(:m AS uuid)"), {"m": w.old})
                got.set()
                await free.wait()

        jobs = [asyncio.create_task(_hold())]
        async with asyncio.timeout(20):
            await got.wait()
            for name in order:
                jobs.append(asyncio.create_task(self._writer(w, name, "rules")))
                await asyncio.sleep(0.1)
            free.set()
            await asyncio.gather(*jobs)
        talk = set(mark_done._CONVERSATION_LABELS)
        there = {lab for mid in (w.old, w.new)
                 for lab in w.provider.remote[self._pmid(w, mid)]}
        want = {label_settle._STATUS_LABELS[self._status(w)[0]]}
        assert (self._all(w) & talk, there & talk) == (want, want)

    @pytest.mark.parametrize("held_on", [False, True])
    async def test_a_fix_and_a_fix_back_while_a_row_is_held(
            self, held_on, world, monkeypatch):
        """Fix round 1, point 2. The second Fix finds its label in place. The
        first one gets the rows last, and it must change nothing."""
        w = world
        _flag(monkeypatch, held_on)
        self._quick(w, monkeypatch)
        self._sql(w, "UPDATE email_messages SET categories = '{Done}' WHERE "
                  "thread_id = :t AND account_id = CAST(:a AS uuid)")
        for mid in (w.old, w.new):
            w.provider.remote[self._pmid(w, mid)] = {"Done"}
        got, free = asyncio.Event(), asyncio.Event()

        async def _hold() -> None:
            async with email_core._tenant_session() as db:
                await db.execute(text(
                    "UPDATE email_messages SET updated_at = now() "
                    "WHERE id = CAST(:m AS uuid)"), {"m": w.old})
                got.set()
                await free.wait()

        async with asyncio.timeout(20):
            holder = asyncio.create_task(_hold())
            await got.wait()
            one = asyncio.create_task(self._fix(w, "AWAITING_REPLY"))
            await asyncio.sleep(0.2)
            two = asyncio.create_task(self._fix(w, "DONE"))
            await asyncio.sleep(0.2)
            free.set()
            await asyncio.gather(holder, one, two)
        assert self._status(w)[0] == "DONE"
        assert self._all(w) == {"Done"}
        self._same_there(w)

    async def test_a_push_that_lands_last_is_put_right(self, world, monkeypatch):
        """Fix round 1, point 2, the push. A dismiss commits during the push of
        a Fix. Its job sends its labels and holds the rows. Then the push of the
        Fix lands. The look of the Fix waits for the rows and corrects it."""
        w = world
        self._quick(w, monkeypatch)
        real, jobs = w.provider.set_labels, []

        async def _set(pmid, add=None, remove=None):
            if asyncio.current_task().get_name() == "dismiss":
                await real(pmid, add=add, remove=remove)
                await asyncio.sleep(0.3)
                return
            if not jobs:
                self._sql(w, "UPDATE email_thread_status SET status = 'FYI', "
                          "reason = 'Dismissed by the user', classified_at = "
                          "now() WHERE thread_id = :t AND account_id = "
                          "CAST(:a AS uuid)")
                jobs.append(asyncio.create_task(
                    replyzero_mod._reconcile_labels_bg(w.acc, w.tid, "FYI"),
                    name="dismiss"))
                await asyncio.sleep(0.2)
            await real(pmid, add=add, remove=remove)

        w.provider.set_labels = _set
        async with asyncio.timeout(20):
            await self._fix(w, "AWAITING_REPLY")
            await jobs[0]
        assert self._all(w) == {"FYI"}
        self._same_there(w)

    # ── the known limits: each test asserts the wrong end of today ──

    @pytest.mark.parametrize("second,first,held_on", [
        *((s, f, h) for s in ("fix", "reply") for f, h in (
            ("dismiss", False), ("dismiss", True), ("done", False))),
        ("task", "dismiss", False), ("task", "dismiss", True)])
    async def test_a_slow_sign_in_beats_a_later_write_known_limit(
            self, first, held_on, second, world, monkeypatch):
        """⚠️ A known limit, as on main. The label job of a dismiss, or of a
        Done by hand with the flag off, is slow at its sign-in. A Fix or a reply
        runs whole meanwhile. The older job writes last. EM-T4a-4 (task 599)
        splits ``_reconcile_labels_bg``, and it must turn this test around: the
        label is then "Awaiting Reply". A tick has the same limit beside a slow
        dismiss, and the label is then "Done"."""
        w = world
        _flag(monkeypatch, held_on)
        self._quick(w, monkeypatch)
        w.provider.during = ("authenticate", lambda: (
            self._fix(w, "AWAITING_REPLY") if second == "fix"
            else self._writer(w, second, first)))
        await self._writer(w, first, second)
        assert self._status(w)[0] == (
            "DONE" if second == "task" else "AWAITING")
        assert self._all(w) == {"FYI" if first == "dismiss" else "Done"}

    # ── the late label of a busy Fix (task 6488) ──

    async def _busy_fix(self, w, key: str = "AWAITING_REPLY"):
        """The REAL route, up to its answer, while a second transaction holds
        one message row for longer than the member waits. Returns the jobs,
        which the server runs after the answer."""
        with w.p.admin_engine.begin() as c:
            rid = str(c.execute(text(
                "INSERT INTO email_rules (account_id, name, instructions, "
                "enabled, system_type, organization_id) VALUES "
                "(CAST(:a AS uuid), :n, 'x', true, :k, CAST(:o AS uuid)) "
                "RETURNING id"), {"a": w.acc, "o": w.p.org_b, "k": key,
                                  "n": f"{key} {uuid.uuid4().hex[:6]}"},
            ).scalar_one())
        jobs = BackgroundTasks()
        w.monkeypatch.setattr(
            label_settle, "_MEMBER_FIRST_DELAYS", (0, 0.02, 0.02))
        with w.p.admin_engine.begin() as holder:
            holder.execute(text(
                "UPDATE email_messages SET updated_at = now() "
                "WHERE id = CAST(:m AS uuid)"), {"m": w.old})
            async with asyncio.timeout(20):
                got = await rules_mod.rule_feedback(
                    rules_mod.RuleFeedbackRequest(
                        account_id=w.acc, sender="", expected=rid,
                        thread_id=w.tid),
                    background=jobs, user=SimpleNamespace(email=_B))
        assert got["status_correction"]["label_problem"] == "busy"
        assert got["status_correction"]["label_later"] is True
        assert self._status(w)[1] == "Fix correction"
        assert len(jobs.tasks) == 1
        return jobs

    def _stamps(self, w) -> dict:
        [r] = _rows(w.p.admin_engine, "SELECT status, reason, classified_at, "
                    "labels_before, labels_pushed_at FROM email_thread_status "
                    f"{_BY_ACCOUNT} AND thread_id = :t", {"a": w.acc, "t": w.tid})
        return dict(r)

    @pytest.mark.parametrize("held_on", [False, True])
    async def test_a_busy_fix_gets_its_label_later(
            self, held_on, world, monkeypatch):
        """``fix-late-label``. The status, the local label and the provider
        agree in org B. Org A has a thread with the same id, and it keeps its
        labels."""
        w = world
        _flag(monkeypatch, held_on)
        self._quick(w, monkeypatch)
        acc = _seed_account(w.p.admin_engine, org=w.p.org_a, owner="a@example.com")
        mid = _seed_message(
            w.p.admin_engine, org=w.p.org_a, account_id=acc, thread_id=w.tid,
            received_at=w.at, categories=["Needs Reply"])
        w.provider.remote[self._pmid(w, mid)] = {"Needs Reply"}
        jobs = await self._busy_fix(w)
        assert self._all(w) == {"Needs Reply", "Receipt"}, "the label is old"
        await jobs()
        assert self._status(w) == ("AWAITING", "Fix correction")
        assert self._all(w) == {"Awaiting Reply"}
        self._same_there(w)
        assert set(w.provider.tenants) == {w.p.org_b}
        assert self._labels(w, mid) == ["Needs Reply"]
        assert w.provider.remote[self._pmid(w, mid)] == {"Needs Reply"}
        _isolated(w.p, "email_thread_status", w.acc, expect_b=1)
        assert _count_as(w.p.app_url, w.p.org_a, "SELECT count(*) FROM "
                         f"email_thread_status {_BY_ACCOUNT}", {"a": acc}) == 0

    @pytest.mark.parametrize("held_on", [False, True])
    @pytest.mark.parametrize("key,label", [
        ("DONE", "Done"), ("AWAITING_REPLY", "Awaiting Reply")])
    async def test_a_second_fix_before_the_late_label_wins(
            self, key, label, held_on, world, monkeypatch):
        """Another status, and the same one. The late step of the first Fix
        then changes nothing and sends nothing."""
        w = world
        _flag(monkeypatch, held_on)
        self._quick(w, monkeypatch)
        jobs = await self._busy_fix(w)
        assert "label_changed" not in await self._fix(w, key)
        row = self._stamps(w)
        sent = AsyncMock()
        monkeypatch.setattr(w.provider, "set_labels", sent)
        await jobs()
        assert self._stamps(w) == row
        assert self._all(w) == {label}
        self._same_there(w)
        sent.assert_not_awaited()

    @pytest.mark.parametrize("held_on", [False, True])
    @pytest.mark.parametrize("newest_first", [False, True])
    async def test_two_busy_fixes_end_with_the_label_of_the_second(
            self, newest_first, held_on, world, monkeypatch):
        w = world
        _flag(monkeypatch, held_on)
        self._quick(w, monkeypatch)
        jobs = [await self._busy_fix(w), await self._busy_fix(w, "FYI")]
        for job in reversed(jobs) if newest_first else jobs:
            await job()
        assert self._status(w) == ("FYI", "Fix correction")
        assert self._all(w) == {"FYI"}
        self._same_there(w)

    @pytest.mark.parametrize("held_on", [False, True])
    @pytest.mark.parametrize("when", ["before", "authenticate"])
    @pytest.mark.parametrize("writer", ["rules", "no label"])
    async def test_a_newer_rules_status_beats_the_late_label(
            self, writer, when, held_on, world, monkeypatch):
        """A rules job, or an automated write that brings no label, stores its
        status before the late step or during its sign-in. The label of the old
        Fix does not come back."""
        w = world
        _flag(monkeypatch, held_on)
        self._quick(w, monkeypatch)
        jobs = await self._busy_fix(w)

        async def _newer() -> None:
            await (self._rules_job(w) if writer == "rules"
                   else self._machine(w, "FYI")())

        if when == "before":
            await _newer()
        else:
            w.provider.during = ("authenticate", _newer)
        await jobs()
        want, talk = (("NEEDS_REPLY", {"Needs Reply"}) if writer == "rules"
                      else ("FYI", set()))
        assert self._status(w)[0] == want
        assert self._all(w) & set(mark_done._CONVERSATION_LABELS) == talk
        self._same_there(w)

    @pytest.mark.parametrize("held_on", [False, True])
    async def test_the_late_label_marks_the_push_of_its_own_act(
            self, held_on, world, monkeypatch):
        """Task 6501, with ``EMAIL_STALE_LABEL_ORGS`` on. Equal stamps mean that
        the push did not finish. A late job never marks the push of a newer
        act.

        A KNOWN LIMIT: the second Fix comes while the first one is open. Its own
        job ends whole, and the act stays open until part 2b. Nothing stored
        says that no message refused the first one."""
        w = world
        _flag(monkeypatch, held_on)
        monkeypatch.setattr(get_settings(), "email_stale_label_orgs",
                            w.p.org_b, raising=False)
        self._quick(w, monkeypatch)
        first = await self._busy_fix(w)
        row = self._stamps(w)
        assert row["labels_pushed_at"] == row["classified_at"]
        assert row["labels_before"] == ["Needs Reply", "Receipt"]
        second = await self._busy_fix(w, "FYI")
        newer = self._stamps(w)
        assert newer["classified_at"] > row["classified_at"]
        await first()
        assert self._stamps(w) == newer, "it marked the push of a newer act"
        await second()
        assert self._stamps(w) == newer
        assert self._all(w) == {"FYI"}
        self._same_there(w)

    # ── the tick of a task from an email (task 6520) ──

    @pytest.mark.parametrize("held_on", [False, True])
    @pytest.mark.parametrize("when", ["authenticate", "set_labels", "end"])
    async def test_a_task_that_closes_beside_a_fix_ends_done(
            self, when, held_on, world, monkeypatch):
        """The tick commits during the sign-in of a Fix, during its push, or
        after its last look. The label follows the last status each time."""
        w = world
        _flag(monkeypatch, held_on)
        self._quick(w, monkeypatch)
        async with asyncio.timeout(20):
            if when != "end":
                w.provider.during = (when, lambda: self._closed_task(w))
            await self._fix(w, "AWAITING_REPLY")
            if when == "end":
                await self._closed_task(w)
        assert self._status(w) == ("DONE", "Task completed")
        assert self._all(w) == {"Done"}
        self._same_there(w)

    async def test_a_lost_label_step_is_done_by_the_job_beside_it(
            self, world, monkeypatch):
        """Why ``label_settle._apply`` keeps its "Task completed" branch. The
        gateway restarts after the tick, so its label step never runs. A Fix
        that signs in meanwhile sets "Done"."""
        w = world
        self._quick(w, monkeypatch)
        w.provider.during = (
            "authenticate", lambda: self._tick(w, self._linked_task(w)))
        await self._fix(w, "AWAITING_REPLY")
        assert self._status(w)[0] == "DONE"
        assert self._all(w) == {"Done"}
        self._same_there(w)

    @pytest.mark.parametrize("held_on", [False, True])
    @pytest.mark.parametrize("stored", [True, False])
    @pytest.mark.parametrize("route", ["complete", "do-now"])
    async def test_the_tick_waits_for_no_mail_row(
            self, route, stored, held_on, world, monkeypatch):
        """``tick-writes-status-only``. Another writer holds each message row
        for the whole tick. The tick ends, on one connection, with no provider
        call. The label step then waits for the rows, and "Done" lands."""
        w = world
        _flag(monkeypatch, held_on)
        self._quick(w, monkeypatch)
        if not stored:
            self._sql(w, "DELETE FROM email_thread_status WHERE thread_id = :t "
                      "AND account_id = CAST(:a AS uuid)")
        task = self._linked_task(w)
        pool = common_db.get_engine().sync_engine
        out = {"now": 0, "most": 0}

        def _taken(*_a):
            out["now"] += 1
            out["most"] = max(out["most"], out["now"])

        def _given(*_a):
            out["now"] -= 1

        sa_event.listen(pool, "checkout", _taken)
        sa_event.listen(pool, "checkin", _given)
        with w.p.admin_engine.begin() as holder:
            holder.execute(text(
                "UPDATE email_messages SET updated_at = now() WHERE "
                "account_id = CAST(:a AS uuid) AND thread_id = :t"),
                {"a": w.acc, "t": w.tid})
            async with asyncio.timeout(8):
                jobs = await self._tick(w, task, route)
            assert out["most"] == 1, "the tick used a second connection"
            assert w.provider.tenants == [], "the tick called the provider"
            assert self._status(w) == ("DONE", "Task completed")
            assert self._task_is_done(w, task)
            assert "Done" not in self._all(w)
        await jobs()
        assert self._all(w) == {"Done"}
        self._same_there(w)

    async def test_a_tick_beside_a_rules_job_ends(self, world, monkeypatch):
        """The hang of task 6520. The tick holds the status row, and the final
        block of the rules job waits for it. Before the repair, the tick waited
        for the message rows on a second connection, and nobody went on for 10
        minutes."""
        w = world
        _flag(monkeypatch, True)
        self._quick(w, monkeypatch)
        ticked, blocked = asyncio.Event(), []

        async def _emit(*_a):
            """The last act of the tick before its commit."""
            ticked.set()
            for _ in range(100):
                await asyncio.sleep(0.02)
                if _rows(w.p.admin_engine, "SELECT 1 AS one FROM "
                         "pg_stat_activity WHERE datname = current_database() "
                         "AND wait_event_type = 'Lock'", {}):
                    blocked.append(True)
                    return

        monkeypatch.setattr(pm_personal, "emit", _emit)

        async def _rules() -> None:
            await ticked.wait()
            await self._rules_job(w)

        task = self._linked_task(w)
        rules = asyncio.create_task(_rules())
        try:
            async with asyncio.timeout(8):
                jobs = await self._tick(w, task)
                await asyncio.gather(rules, jobs())
        finally:
            rules.cancel()
            await asyncio.gather(rules, return_exceptions=True)
        assert blocked == [True], "the rules job never waited for the tick"
        assert self._task_is_done(w, task)
        want = label_settle._STATUS_LABELS[self._status(w)[0]]
        assert self._all(w) == {want}
        self._same_there(w)

    @pytest.mark.parametrize("held_on", [False, True])
    async def test_a_tick_waits_for_no_label_call_of_a_rules_job(
            self, held_on, world, monkeypatch):
        """EM-T4a-3 PR 5. The rules job is in its label call, and it goes on only
        after the tick answered. With the flag off, the rules job held the status
        row before PR 5, so the tick waited for the provider."""
        w = world
        _flag(monkeypatch, held_on)
        self._quick(w, monkeypatch)
        real, inside, answered = (
            w.provider.set_labels, asyncio.Event(), asyncio.Event())

        async def _set(pmid, add=None, remove=None):
            if asyncio.current_task().get_name() == "rules":
                inside.set()
                await answered.wait()
            await real(pmid, add=add, remove=remove)

        w.provider.set_labels = _set
        task = self._linked_task(w)
        # "Needs Reply" is on the older mail, so the job has a label to send.
        rules = asyncio.create_task(self._rules_job(w), name="rules")
        try:
            async with asyncio.timeout(8):
                await inside.wait()
                jobs = await self._tick(w, task)
                answered.set()
                await asyncio.gather(rules, jobs())
        finally:
            rules.cancel()
            await asyncio.gather(rules, return_exceptions=True)
        assert self._task_is_done(w, task)
        assert self._status(w)[0] == "DONE"
        assert self._all(w) == {"Done"}
        self._same_there(w)

    @pytest.mark.parametrize("fault", [
        "sign_in_refused", "sign_in_raises", "push_raises", "rows_busy",
        "no_connection", "step_raises"])
    async def test_a_fault_of_the_label_step_leaves_the_tick(
            self, fault, world, monkeypatch):
        """``tick-labels-after-commit``. The answer is 200, and the task and
        the status stand. The real router runs here, so an error that the step
        raises goes up through the test client."""
        w = world
        self._quick(w, monkeypatch)
        task = self._linked_task(w)
        holder = None
        if fault == "sign_in_refused":
            monkeypatch.setattr(w.provider, "authenticate",
                                AsyncMock(return_value=False))
        elif fault == "sign_in_raises":
            monkeypatch.setattr(w.provider, "authenticate", AsyncMock(
                side_effect=ProviderSignInUnchecked(
                    "microsoft", "sign-in", "timeout")))
        elif fault == "push_raises":
            monkeypatch.setattr(w.provider, "set_labels", AsyncMock(
                side_effect=RuntimeError("refused")))
        elif fault == "rows_busy":
            monkeypatch.setattr(label_settle, "_FIRST_DELAYS", (0, 0.05))
            holder = w.p.admin_engine.connect()
            holder.execute(text(
                "UPDATE email_messages SET updated_at = now() WHERE "
                "account_id = CAST(:a AS uuid)"), {"a": w.acc})
        elif fault == "no_connection":
            monkeypatch.setattr(replyzero_mod, "_account_row", AsyncMock(
                side_effect=common_db.BackgroundSlotTimeout(1, 30)))
        else:
            monkeypatch.setattr(replyzero_mod, "settle_thread", AsyncMock(
                side_effect=RuntimeError("no such column")))
        try:
            with structlog.testing.capture_logs() as caps:
                async with board._session(w.p) as call, asyncio.timeout(20):
                    got = await call(board._principal(_B, w.p.org_b), "POST",
                                     f"/projects/tasks/{task}/complete")
        finally:
            if holder is not None:
                holder.close()
        assert got.status_code == 200, got.text
        assert self._task_is_done(w, task)
        assert self._status(w) == ("DONE", "Task completed")
        # A message that refuses keeps the local label, as in each settle job.
        assert ("Done" in self._all(w)) is (fault == "push_raises")
        logged = {c["event"] for c in caps}
        assert logged & {
            "push_raises": {"email.label_push_refused"}}.get(fault, {
                "email.closed_task_labels_skipped",
                "email.closed_task_labels_failed"}), logged

    async def test_a_tick_that_rolls_back_starts_no_label_step(
            self, world, monkeypatch):
        w = world
        self._quick(w, monkeypatch)
        step = AsyncMock()
        monkeypatch.setattr(automation_pkg, "settle_closed_task", step)
        monkeypatch.setattr(pm_personal, "attach_agent_state", AsyncMock(
            side_effect=HTTPException(status_code=409, detail="no")))
        task, jobs = self._linked_task(w), BackgroundTasks()
        with pytest.raises(HTTPException):
            await pm_personal.complete_task(
                task, jobs, user=board._principal(_B, w.p.org_b))
        assert jobs.tasks == []
        assert not self._task_is_done(w, task)
        assert self._status(w) == ("NEEDS_REPLY", "seed")

    @pytest.mark.parametrize("where", ["_closer_owns_mailbox", "status_stamp"])
    async def test_an_sql_error_of_the_hop_does_not_abort_the_tick(
            self, where, world, monkeypatch):
        """An error that is only suppressed leaves the transaction aborted, and
        the next statement of the tick then fails. With the savepoint, the tick
        stands, the status write of the hop goes back, and no label changes."""
        w = world
        self._quick(w, monkeypatch)

        async def _broken(db, *_a):
            await db.execute(text("SELECT 1 / 0"))

        monkeypatch.setattr(
            email_link if where == "_closer_owns_mailbox" else label_settle,
            where, _broken)
        task = self._linked_task(w)
        jobs = await self._tick(w, task)
        assert jobs.tasks == []
        assert self._task_is_done(w, task)
        assert self._status(w) == ("NEEDS_REPLY", "seed")

    @pytest.mark.parametrize("held_on", [False, True])
    @pytest.mark.parametrize("when", ["before", "authenticate", "set_labels"])
    @pytest.mark.parametrize("act,ends", [
        ("reopen", "Needs Reply"), ("undo", "Done")])
    async def test_a_tick_and_an_undo_at_once(
            self, act, ends, when, held_on, world, monkeypatch):
        """The member ticks, and then reopens the thread before the label step
        of the tick, during its sign-in or during its push. The labels follow
        the last status. An Undo of the tick moves the task only, so the thread
        stays Done (owner choice A)."""
        w = world
        _flag(monkeypatch, held_on)
        self._quick(w, monkeypatch)
        task = self._linked_task(w)

        async def _act() -> None:
            if act == "reopen":
                await self._resolve(w, done=False)
                return
            async with board._session(w.p) as call:
                got = await call(
                    board._principal(_B, w.p.org_b), "PATCH",
                    f"/projects/tasks/{task}",
                    {"status_id": w.board["lanes"]["todo"]})
            assert got.status_code == 200, got.text

        jobs = await self._tick(w, task)
        if when == "before":
            await _act()
        else:
            w.provider.during = (when, _act)
        async with asyncio.timeout(20):
            await jobs()
        assert self._task_is_done(w, task) is (act == "reopen")
        assert label_settle._STATUS_LABELS[self._status(w)[0]] == ends
        assert self._all(w) == {ends}
        # A reopen with the flag on sends the conversation labels only, so the
        # cleanup label can stay at the provider, with no tick too.
        talk = set(mark_done._CONVERSATION_LABELS)
        assert {lab for mid in (w.old, w.new) for lab in
                w.provider.remote[self._pmid(w, mid)]} & talk == {ends}

    async def test_two_companies_tick_the_same_thread_id_at_once(
            self, world, monkeypatch):
        """Each label step runs in the organization of its own request. A task
        of company A that names the mailbox of company B marks nothing."""
        w = world
        self._quick(w, monkeypatch)
        a_mail = "a@example.com"
        acc = _seed_account(w.p.admin_engine, org=w.p.org_a, owner=a_mail)
        mid = _seed_message(
            w.p.admin_engine, org=w.p.org_a, account_id=acc, thread_id=w.tid,
            received_at=w.at, categories=["Needs Reply"])
        w.provider.remote[self._pmid(w, mid)] = {"Needs Reply"}
        home = board.project(w.p, w.p.org_a, a_mail)

        def _task_of_a(account: str) -> str:
            tid = board.task(w.p, w.p.org_a, a_mail, home)
            with w.p.admin_engine.begin() as c:
                c.execute(text("UPDATE pm_tasks SET origin = CAST(:o AS jsonb) "
                               "WHERE id = CAST(:t AS uuid)"),
                          {"t": tid, "o": json.dumps({
                              "kind": "email", "account_id": account,
                              "thread_id": w.tid})})
            return tid

        who_a = board._principal(a_mail, w.p.org_a)
        who_b = board._principal(_B, w.p.org_b)
        async with board._session(w.p) as call, asyncio.timeout(20):
            got = await call(who_a, "POST",
                             f"/projects/tasks/{_task_of_a(w.acc)}/complete")
            assert got.status_code == 200, got.text
            assert w.provider.tenants == []
            assert self._status(w) == ("NEEDS_REPLY", "seed")
            both = await asyncio.gather(
                call(who_a, "POST", f"/projects/tasks/{_task_of_a(acc)}/complete"),
                call(who_b, "POST",
                     f"/projects/tasks/{self._linked_task(w)}/complete"))
        assert [g.status_code for g in both] == [200, 200]
        assert sorted(w.provider.tenants) == sorted([w.p.org_a, w.p.org_b])
        assert self._all(w) == {"Done"}
        self._same_there(w)
        assert self._labels(w, mid) == ["Done"]
        assert w.provider.remote[self._pmid(w, mid)] == {"Done"}
        _isolated(w.p, "email_thread_status", w.acc, expect_b=1)
        for org, count in ((w.p.org_a, 1), (w.p.org_b, 0)):
            assert _count_as(w.p.app_url, org, "SELECT count(*) FROM "
                             f"email_thread_status {_BY_ACCOUNT} AND "
                             "status = 'DONE'", {"a": acc}) == count

    # ── the author of a machine write ──

    @pytest.mark.parametrize("held_on", [False, True])
    @pytest.mark.parametrize(
        "reason", sorted(mark_done.STATUS_REASONS_WITH_LABELS))
    async def test_a_model_cannot_write_as_the_member(
            self, reason, held_on, world, monkeypatch):
        """Fix round 1, point 5. A rule match gives a reason that mail text can
        shape. It must not void the reply of the member."""
        _flag(monkeypatch, held_on)
        world.on_model = self._machine(world, "NEEDS_REPLY", reason)
        await self._reply(world)
        assert self._status(world) == ("AWAITING", "Replied — AWAITING_REPLY")
