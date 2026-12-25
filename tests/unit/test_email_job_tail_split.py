"""The cold check, the restore and the labels of the two jobs in short blocks.

Spec: ``email_app_master_plan.md`` §10.4.6, "PR 5, the design" (EM-T4a-3 PR 5,
task 6488): items 9 and 10, and item 3 in ``_run_rules_job`` and
``_maybe_classify_threads``. Before PR 5, each of the three ran inside the block
of the mail. So one block held the mail row across a model call or a provider
call.

R7 fences:

* ``email-job-tail-no-session-across-io``. The cold ask, each move and each
  ``set_labels`` see zero open blocks. A companion plants a call in a block.
* ``email-cold-check-newest-wins``. An act of the member during the cold ask
  wins, and no connection before the first act leaves the mail for the next
  cycle.
* ``email-restore-before-the-acts``. A conversation comes back before the acts
  of its rule and before the stamp, and a lost write costs no other mail.

``test_email_label_settle.py`` holds the final state of the rules job beside
each other writer.

Run (real Postgres)::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_job_tail_split.py -v -rs
"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

pytest.importorskip("sqlalchemy")

import structlog
from acb_common import get_settings
from fastapi import BackgroundTasks
from gateway.routes.email.automation import analytics as analytics_mod
from gateway.routes.email.automation import engine as engine_mod
from gateway.routes.email.automation import label_settle, mark_done
from gateway.routes.email.automation import replyzero as replyzero_mod
from gateway.routes.email.automation import rule_run as run_mod
from gateway.routes.email.automation import runner as runner_mod
from gateway.routes.email.automation import senders as senders_mod
from gateway.routes.email.provider_errors import MESSAGE_GONE_DETAIL
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_email_automation_tenancy import (
    _BY_ACCOUNT,
    _bound,
    _count_as,
    _isolated,
    _patch_providers,
    _rows,
    _scalar,
    _seed_message,
    _seed_settings,
    decide_env,  # noqa: F401  (a fixture)
)
from tests.unit.test_email_rule_run_split import (
    _LABEL,
    _MID,
    _NO_CONNECTION,
    _OLD,
    _audit,
    _Box,
    _gone,
    _job,
    _raises,
    _refuse,
    _rule,
    _Stop,
    _World,
    world,  # noqa: F401  (a fixture)
)
from tests.unit.test_email_scheduler_tenancy import _assert_non_priv, _seed_account
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

# ── Hermetic: the rules job over one mail ──────────────────────────────────


class _TailWorld(_World):
    """:class:`_World` with a cold blocker, the cold senders, and a second mail
    ``m-old`` of the same thread that a cleanup rule filed."""

    async def _execute(self, stmt, params=None):
        sql, q, d = str(stmt), params or {}, self.data
        if "cold_email_blocker" in sql:
            return self._one(SimpleNamespace(
                cold_email_blocker=d["policy"], multi_rule_execution=False,
                org_domains=None))
        if "INSERT INTO email_cold_senders" in sql:
            d["verdict"] = d["verdict"] or "AI_LABELED_COLD"
            return self._one(None)
        if "FROM email_cold_senders" in sql:
            return self._one(d["verdict"] and SimpleNamespace(status=d["verdict"]))
        if "jsonb_array_elements" in sql:
            return self._one(d["wrote_to"])
        if "AS move_labels" in sql:
            return MagicMock(fetchall=MagicMock(return_value=[
                SimpleNamespace(id=i, provider_message_id=x[0], folder=x[1],
                                move_labels=["Receipt"])
                for i, x in d["filed"].items() if x[1] != "inbox"]))
        if "LOWER(COALESCE(folder, '')) = :was" in sql and "SELECT prov" in sql:
            row = d["filed"][q["id"]]
            return self._one(SimpleNamespace(provider_message_id=row[0])
                             if row[1] == q["was"] else None)
        if q.get("id") in d["filed"] and "UPDATE email_messages" in sql:
            row = d["filed"][q["id"]]
            if "SET folder = 'inbox'" in sql and row[1] == q["was"]:
                row[1] = "inbox"
            elif "SET provider_message_id" in sql and row[0] == q["old"]:
                row[0] = q["pid"]
            return MagicMock(rowcount=1)
        return await super()._execute(stmt, params)

    @staticmethod
    def _one(row: Any) -> MagicMock:
        return MagicMock(fetchone=MagicMock(return_value=row), rowcount=1)


class _TailBox(_Box):
    """The mail server also holds the filed mails. A move back is ``restore``."""

    filed: dict[str, str]

    async def move_to_folder(self, pmid: str, folder: str) -> str | None:
        if pmid not in self.filed:
            return await super().move_to_folder(pmid, folder)
        await self._call("restore")
        return self.filed[pmid]


@pytest.fixture()
def tail(world, monkeypatch) -> SimpleNamespace:  # noqa: F811
    """The rules job of ``test_email_rule_run_split.py``. ``ask`` runs inside
    the cold ask, and ``asks`` holds the open blocks of each one."""
    w, box = world.w, world.box
    w.__class__, box.__class__ = _TailWorld, _TailBox
    w.data.update(policy="LABEL", verdict=None, wrote_to=None, filed={})
    box.filed = {}
    w.db.execute.side_effect = w._execute
    world.asks, world.ask, world.cold = [], None, True

    async def _llm(*_a, **_kw):
        world.asks.append(w.state["open"])
        if world.ask is not None:
            await world.ask()
        return {"cold": world.cold, "reason": "a pitch"}, "", ""

    monkeypatch.setattr(senders_mod, "_llm_json", _llm)
    world.matches = []
    return world


def _calls(tail) -> list[tuple[str, int]]:
    return [(c[0], c[2]) for c in tail.box.calls if c[0] != "authenticate"]


def _assert_no_session_across_io(tail) -> None:
    """The one test of the fence ``email-job-tail-no-session-across-io``."""
    held = [c for c in _calls(tail) if c[1]] + [n for n in tail.asks if n]
    assert held == [], f"a session was open during {held}"
    assert tail.w.state["most"] <= 1, "two sessions were open at once"


# ── Item 9: the cold check ─────────────────────────────────────────────────


@pytest.mark.parametrize("policy", ["LABEL", "ARCHIVE"])
async def test_the_cold_check_holds_no_session(tail, policy) -> None:
    tail.w.data["policy"] = policy
    await _job()
    _assert_no_session_across_io(tail)
    w, moves = tail.w, policy == "ARCHIVE"
    acts = ["ARCHIVE", "LABEL"] if moves else ["LABEL"]
    assert tail.asks == [0]
    assert tail.box.names() == (["move:archive", "labels"] if moves else ["labels"])
    assert (w.folder, w.labels, w.verdict, w.stamped) == (
        "archive" if moves else "inbox", ["Cold Email"], "AI_LABELED_COLD", True)
    # Outlook gave the mail a new id. The label, the row and Undo use it.
    assert w.pmid == tail.box.id and tail.box.labels == {"Cold Email"}
    assert (w.pmid != _OLD) is moves
    skipped, blocked = w.log
    assert (skipped["status"], skipped["pmid"]) == ("SKIPPED", tail.box.id)
    assert (blocked["rname"], blocked["status"], json.loads(blocked["acts"]),
            blocked["pmid"], blocked["reason"]) == (
        "Cold Email Blocker", "APPLIED", acts, tail.box.id, "a pitch")


async def test_the_fence_can_fail(tail, monkeypatch) -> None:
    """The plant is the shape before PR 5: the check inside a block."""
    real = runner_mod._maybe_block_cold

    async def _inside(*a, **kw):
        async with runner_mod._tenant_session():
            await real(*a, **kw)

    monkeypatch.setattr(runner_mod, "_maybe_block_cold", _inside)
    await _job()
    assert tail.asks == [1] and _calls(tail) == [("labels", 1)]
    with pytest.raises(AssertionError, match="a session was open during"):
        _assert_no_session_across_io(tail)


@pytest.mark.parametrize("why", ["flagged", "whitelisted", "wrote to"])
async def test_a_known_sender_costs_no_ask_and_one_block(tail, why) -> None:
    if why == "wrote to":
        tail.w.data["wrote_to"] = SimpleNamespace(one=1)
    else:
        tail.w.data["verdict"] = why
    await _job()
    assert tail.asks == [] and tail.box.names() == []
    assert [x["status"] for x in tail.w.log] == ["SKIPPED"] and tail.w.stamped


async def test_a_mail_that_is_not_cold_is_logged_and_stamped(tail) -> None:
    tail.cold = False
    await _job()
    assert tail.asks == [0] and tail.box.names() == []
    assert [x["status"] for x in tail.w.log] == ["SKIPPED"]
    assert tail.w.stamped and tail.w.verdict is None


@pytest.mark.parametrize(("what", "value"), [
    ("verdict", "USER_REJECTED_COLD"), ("wrote_to", SimpleNamespace(one=1)),
    ("folder", "suppliers"), ("stamped", True)])
async def test_a_newer_act_during_the_ask_wins(tail, what, value) -> None:
    """``email-cold-check-newest-wins``. The member whitelists the sender,
    writes to them or files the mail, or another run ends the mail."""
    async def _act() -> None:
        tail.w.data[what] = value

    tail.ask = _act
    with structlog.testing.capture_logs() as caps:
        await _job()
    assert tail.box.names() == [] and tail.w.labels == []
    assert tail.w.data[what] == value
    assert "Cold Email Blocker" not in [x.get("rname") for x in tail.w.log]
    assert "email.cold_check_overtaken" in [c["event"] for c in caps]


async def test_a_thread_marked_done_during_the_ask_gets_no_act(
        tail, monkeypatch) -> None:
    """``email-cold-check-newest-wins``. The look asks the hold in its own
    block, beside the lock of the mail."""
    held: list[int] = []

    async def _held(_db, _acc, thread_id) -> bool:
        return thread_id == "t-b1" and bool(held)

    async def _done() -> None:
        held.append(1)

    monkeypatch.setattr(run_mod.mark_done, "thread_is_held", _held)
    tail.w.data["policy"], tail.ask = "ARCHIVE", _done
    await _job()
    assert tail.asks == [0] and tail.box.names() == []
    assert (tail.w.folder, tail.w.labels, tail.w.verdict, tail.w.stamped) == (
        "inbox", [], None, True)


@_NO_CONNECTION
async def test_no_connection_after_the_ask_leaves_the_mail(tail, error) -> None:
    """``email-cold-check-newest-wins``. No act ran, so the mail waits, and the
    next cycle does the whole check."""
    _refuse(tail, lambda: bool(tail.asks), error, 2)
    await _job()
    assert tail.box.names() == []
    assert (tail.w.stamped, tail.w.log, tail.w.verdict) == (False, [], None)
    await _job()
    assert tail.asks == [0, 0] and tail.box.names() == ["labels"]
    assert tail.w.stamped and tail.w.verdict == "AI_LABELED_COLD"


@pytest.mark.parametrize("gone", [False, True])
async def test_a_refused_act_writes_no_local_change(tail, gone) -> None:
    """The provider acts first. Before PR 5, a refused archive still moved the
    mail out of the inbox here, and History said that it was applied."""
    tail.w.data["policy"] = "ARCHIVE"
    tail.box.on["move:archive"] = _raises(_gone() if gone else RuntimeError("no"))
    await _job()
    assert (tail.w.folder, tail.w.labels, tail.w.stamped) == ("inbox", [], True)
    row = tail.w.log[-1]
    assert (row["status"], json.loads(row["acts"])) == (
        "SKIPPED" if gone else "FAILED", [])
    assert json.loads(row["aerr"]) == [
        {"type": "ARCHIVE", "error": MESSAGE_GONE_DETAIL if gone else "no"}]


async def test_a_stop_during_the_acts_repeats_the_label_only(tail) -> None:
    tail.box.on["labels"] = _raises(_Stop())
    with pytest.raises(_Stop):
        await _job()
    assert (tail.w.stamped, tail.w.verdict, tail.w.log) == (False, None, [])
    tail.box.on.clear()
    await _job()
    assert tail.w.stamped and tail.w.labels == ["Cold Email"]
    assert [x["status"] for x in tail.w.log] == ["SKIPPED", "APPLIED"]


# ── Item 10: the restore of a conversation ─────────────────────────────────


def _conversation(tail, *acts: Any, filed: int = 1, **rule: Any) -> None:
    """The status of the thread picked the rule, and *filed* older mails of the
    thread sit in the folder of a cleanup rule."""
    tail.matches = [{"rule": _rule(*acts, **rule), "reason": "Thread status: DONE",
                     "source": "thread_status"}]
    for n in range(filed):
        tail.w.data["filed"][f"m-old-{n}"] = [f"pm-old-{n}", "receipt"]
        tail.box.filed[f"pm-old-{n}"] = f"pm-new-{n}"


_BACK = [["pm-new-0", "inbox"], ["pm-new-1", "inbox"]]


async def test_the_restore_holds_no_session_and_comes_first(tail) -> None:
    """``email-restore-before-the-acts``. Each new id is stored before the next
    move, and before the first act of the rule."""
    seen: list[Any] = []
    tail.box.on["restore"] = AsyncMock(side_effect=lambda: seen.append(
        [x[1] for x in tail.w.filed.values()]))
    tail.box.on["labels"] = AsyncMock(side_effect=lambda: seen.append(
        [x[1] for x in tail.w.filed.values()]))
    _conversation(tail, _LABEL, filed=2)
    await _job()
    _assert_no_session_across_io(tail)
    assert tail.box.names() == ["restore", "restore", "labels"]
    assert seen == [["receipt", "receipt"], ["inbox", "receipt"], ["inbox", "inbox"]]
    assert list(tail.w.filed.values()) == _BACK
    assert _audit(tail) == [("r-1", "APPLIED", ["LABEL"])] and tail.w.stamped


async def test_a_rule_that_proposes_brings_the_conversation_back_too(tail) -> None:
    """No rule acts, so there is no run. The stamp still waits for the move."""
    _conversation(tail, _LABEL, automated=False)
    stamped: list[bool] = []
    tail.box.on["restore"] = AsyncMock(
        side_effect=lambda: stamped.append(tail.w.stamped))
    await _job()
    _assert_no_session_across_io(tail)
    assert tail.box.names() == ["restore"] and stamped == [False]
    assert list(tail.w.filed.values()) == _BACK[:1]
    assert _audit(tail) == [("r-1", "PENDING", ["LABEL"])] and tail.w.stamped


async def test_no_status_match_restores_nothing(tail) -> None:
    _conversation(tail, _LABEL)
    tail.matches = [{**tail.matches[0], "source": "ai"}]
    await _job()
    assert tail.box.names() == ["labels"]


async def test_a_mail_that_another_run_ended_restores_nothing(tail, monkeypatch) -> None:
    _conversation(tail, _LABEL)
    real = replyzero_mod.read_moved_out

    async def _late(*a, **kw):
        tail.w.data["stamped"] = True
        return await real(*a, **kw)

    monkeypatch.setattr(replyzero_mod, "read_moved_out", _late)
    await _job()
    assert tail.box.names() == []


async def test_a_refused_restore_stops_nothing(tail) -> None:
    _conversation(tail, _LABEL, filed=2)
    left = [1]

    async def _once() -> None:
        if left:
            left.pop()
            raise RuntimeError("404")

    tail.box.on["restore"] = _once
    await _job()
    assert list(tail.w.filed.values()) == [["pm-old-0", "receipt"], _BACK[1]]
    assert _audit(tail) == [("r-1", "APPLIED", ["LABEL"])] and tail.w.stamped


@_NO_CONNECTION
@pytest.mark.parametrize("filed", [2, 1])
async def test_a_restore_write_with_no_connection(tail, error, filed) -> None:
    """The write goes in the block of the next mail. With no next mail, the log
    has one error line, and the rule still runs."""
    _refuse(tail, lambda: "restore" in tail.box.names(), error, 2)
    _conversation(tail, _LABEL, filed=filed)
    with structlog.testing.capture_logs() as caps:
        await _job()
    lost = [c for c in caps if c["event"] == "email.conversation_restore_lost"]
    if filed == 2:
        assert list(tail.w.filed.values()) == _BACK and lost == []
    else:
        assert [c["count"] for c in lost] == [1]
    assert tail.w.stamped and tail.box.names()[-1] == "labels"


async def test_a_member_who_files_the_mail_during_the_move_keeps_it(tail) -> None:
    _conversation(tail, _LABEL)

    async def _member() -> None:
        tail.w.data["filed"]["m-old-0"][1] = "suppliers"

    tail.box.on["restore"] = _member
    await _job()
    assert list(tail.w.filed.values()) == [["pm-new-0", "suppliers"]]


@pytest.mark.parametrize("to", ["suppliers", "trash"])
async def test_a_mail_that_left_before_its_move_stays_there(tail, to) -> None:
    """``email-restore-before-the-acts``. The member files the second mail while
    the first one moves. The provider gets no call for it."""
    _conversation(tail, _LABEL, filed=2)

    async def _member() -> None:
        tail.w.data["filed"]["m-old-1"][1] = to

    tail.box.on["restore"] = _member
    await _job()
    assert tail.box.names() == ["restore", "labels"]
    assert list(tail.w.filed.values()) == [_BACK[0], ["pm-old-1", to]]


@_NO_CONNECTION
async def test_a_look_with_no_connection_moves_nothing(
        tail, error, monkeypatch) -> None:
    """Nobody knows where the mail is, so the provider gets no move."""
    _conversation(tail, _LABEL)
    planned, real = [], replyzero_mod.read_moved_out

    async def _read(*a, **kw):
        planned.append(1)
        return await real(*a, **kw)

    monkeypatch.setattr(replyzero_mod, "read_moved_out", _read)
    _refuse(tail, lambda: bool(planned), error, 2)
    await _job()
    assert tail.box.names() == ["labels"] and tail.w.stamped
    assert list(tail.w.filed.values()) == [["pm-old-0", "receipt"]]


async def test_a_failed_read_costs_the_restore_only(tail, monkeypatch) -> None:
    _conversation(tail, _LABEL)
    monkeypatch.setattr(replyzero_mod, "_find_moved_out",
                        AsyncMock(side_effect=RuntimeError("no such column")))
    await _job()
    assert tail.box.names() == ["labels"] and tail.w.stamped


async def test_the_new_mail_itself_comes_back_under_its_new_id(tail) -> None:
    """The mail of the run is one of the filed ones. Each act calls the id that
    the move back gave, and the folder write starts from the inbox."""
    _conversation(tail, _LABEL, "ARCHIVE", filed=0)
    tail.w.data["filed"][_MID] = [_OLD, "receipt"]

    async def _move(pmid, folder, real=tail.box.move_to_folder):
        if folder == "inbox":
            tail.box.id = tail.w.data["pmid"] = "pm-back"
            return "pm-back"
        return await real(pmid, folder)

    tail.box.move_to_folder = _move
    tail.w.data["folder"] = "inbox"
    await _job()
    assert [(c[0], c[1]) for c in tail.box.calls[1:]] == [
        ("labels", "pm-back"), ("move:archive", "pm-back")]
    assert _audit(tail) == [("r-1", "APPLIED", ["LABEL", "ARCHIVE"])]


# ── Item 3: the labels of the thread, after the last block ─────────────────


@pytest.mark.parametrize("path", ["act", "no act", "no match"])
@pytest.mark.parametrize("fails", [False, True])
async def test_the_label_step_follows_the_last_commit(
        tail, monkeypatch, path, fails) -> None:
    """The step sees zero open blocks, and the stamp is committed. A step that
    fails costs the label only: the learner of the sender still runs."""
    tail.w.data["policy"] = "OFF"
    if path != "no match":
        tail.matches = [{"rule": _rule(_LABEL, automated=path == "act"),
                         "reason": "fits", "source": "ai"}]
    step = label_settle.LabelStep("t-b1", "DONE", "Done", "stamp")
    monkeypatch.setattr(replyzero_mod, "project_for_labels",
                        AsyncMock(return_value=step))
    seen: list[tuple] = []

    async def _settle(mailbox, thread_id, *, status, label, written_at):
        seen.append((tail.w.state["open"], tail.w.stamped, mailbox.provider,
                     thread_id, status, label, written_at))
        if fails:
            raise RuntimeError("no such column")

    monkeypatch.setattr(label_settle, "settle_thread", _settle)
    with structlog.testing.capture_logs() as caps:
        await _job()
    assert seen == [(0, True, tail.box, "t-b1", "DONE", "Done", "stamp")]
    runner_mod.learn_sender_pin.assert_awaited_once()
    assert ("email.project_labels_failed" in [c["event"] for c in caps]) is fails


async def test_each_thread_of_a_job_has_its_own_push_report(monkeypatch) -> None:
    """One mailbox serves each thread of a job. A label that the first one
    refused is not a refusal of the second one."""
    box = SimpleNamespace(set_labels=AsyncMock(side_effect=[RuntimeError(), None]),
                          credentials_dirty=lambda: False)
    state = {"m": ("p", frozenset())}
    monkeypatch.setattr(label_settle, "_mirror_step", AsyncMock(
        side_effect=[(state, {"m": ("p", frozenset({"Done"}))}), None] * 2))
    monkeypatch.setattr(label_settle, "_LOOK_DELAYS", (0,))
    mailbox = label_settle.Mailbox("acc", box, None)
    refused = []
    for thread in ("t1", "t2"):
        await label_settle.settle_step(
            mailbox, label_settle.LabelStep(thread, "DONE", "Done", None))
        refused.append(mailbox.push.refused)
    assert refused == [1, 0]


async def test_a_refused_sign_in_keeps_the_labels_local(monkeypatch) -> None:
    """The backfill with a refused sign-in: as before, the local labels only."""
    mirror = AsyncMock(return_value=({}, {"m": ("p", frozenset({"Done"}))}))
    monkeypatch.setattr(label_settle, "_mirror_step", mirror)
    mailbox = label_settle.Mailbox("acc", None, None)
    with structlog.testing.capture_logs() as caps:
        assert await label_settle.settle_thread(
            mailbox, "t", status="DONE", label="Done", written_at=None)
        await mailbox.keep()
    mirror.assert_awaited_once()
    assert caps == []


# ── R8 ─────────────────────────────────────────────────────────────────────


class _Server:
    """A mail server for some mails. Each call first runs a check: a second
    transaction must be able to update each mail row of the mailbox."""

    REKEYS_MESSAGE_IDS = True

    def __init__(self, check: Any) -> None:
        self.check, self.labels, self.folders = check, {}, {}
        self.calls: list[tuple[str, str]] = []
        #: Runs inside each move, after the check.
        self.on_move: Any = None

    def credentials_dirty(self) -> bool:
        return False

    async def authenticate(self) -> bool:
        return True

    async def move_to_folder(self, pmid: str, folder: str) -> str:
        self.check()
        self.calls.append((f"move:{folder}", pmid))
        if self.on_move is not None:
            self.on_move()
        new = f"new-{pmid}"
        self.labels[new] = self.labels.pop(pmid, set())
        self.folders[new] = folder
        return new

    async def set_labels(self, pmid: str, add=None, remove=None) -> None:
        self.check()
        self.calls.append(("labels", pmid))
        self.labels[pmid] = (
            self.labels.get(pmid, set()) | set(add or [])) - set(remove or [])


@_DB_GATE
class TestTheTailOnPostgres:
    """As the non-owner role ``acb_app_h3rls`` under FORCE RLS. Only the
    provider, the rule-match ask and the cold ask are fakes."""

    @pytest.fixture()
    def seeded(self, promoted, app_engine, monkeypatch, decide_env):  # noqa: F811
        _assert_non_priv(app_engine)
        monkeypatch.setenv("DECIDE_FEATURE_MODES", "")
        decide_env()
        p = promoted
        acc = _seed_account(p.admin_engine, org=p.org_b, owner="b@job-tail.test")
        s = SimpleNamespace(p=p, acc=acc, tid=f"t-{acc}", checks=0,
                            now=datetime.now(UTC))
        s.server = _Server(lambda: self._member_can_write(s))
        _patch_providers(monkeypatch, s.server)
        monkeypatch.setattr(runner_mod, "ask_rule_match", AsyncMock(return_value=[]))
        monkeypatch.setattr(engine_mod, "ask_rule_match", AsyncMock(return_value=[]))
        self._rule_row(s, "Receipt", None, "MOVE_FOLDER", "Receipt")
        return s

    @staticmethod
    def _rule_row(s, name: str, kind: str | None, act: str, label: str) -> str:
        with s.p.admin_engine.begin() as c:
            rid = str(c.execute(text(
                "INSERT INTO email_rules (account_id, name, instructions, "
                "enabled, system_type, created_at, organization_id) VALUES "
                "(CAST(:a AS uuid), :n, 'x', true, :k, :c, CAST(:o AS uuid)) "
                "RETURNING id"), {
                    "a": s.acc, "n": name, "k": kind, "o": s.p.org_b,
                    "c": s.now - timedelta(days=3)}).scalar_one())
            c.execute(text(
                "INSERT INTO email_actions (rule_id, type, label, "
                "organization_id) VALUES (CAST(:r AS uuid), :t, :l, "
                "CAST(:o AS uuid))"), {"r": rid, "t": act, "l": label,
                                       "o": s.p.org_b})
        return rid

    @staticmethod
    def _member_can_write(s) -> None:
        """The job has no open block, and nothing holds a mail row."""
        with s.p.admin_engine.connect() as c:
            assert c.execute(text(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = "
                "current_database() AND state LIKE 'idle in transaction%'"
            )).scalar_one() == 0, "a block is open during the call"
        eng = create_engine(s.p.app_url, future=True)
        try:
            with eng.begin() as c:
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                          {"o": s.p.org_b})
                c.execute(text("SET LOCAL lock_timeout = '300ms'"))
                try:
                    assert c.execute(text(
                        "UPDATE email_messages SET is_flagged = true "
                        f"{_BY_ACCOUNT}"), {"a": s.acc}).rowcount
                except OperationalError as exc:  # pragma: no cover
                    pytest.fail(f"the job holds a mail row: {exc}")
        finally:
            eng.dispose()
        s.checks += 1

    @staticmethod
    def _mail(s, mid: str) -> Any:
        [row] = _rows(s.p.admin_engine,
                      "SELECT folder, categories, provider_message_id AS pmid, "
                      "rules_processed_at IS NOT NULL AS stamped FROM "
                      "email_messages WHERE id = CAST(:m AS uuid)", {"m": mid})
        return SimpleNamespace(**row)

    @asynccontextmanager
    async def _in_b(self, s):
        async with tenant_engine_scope(
                s.p.app_url.render_as_string(hide_password=False)):
            with _bound(s.p.org_b):
                yield

    # ── the cold check ──

    @pytest.mark.parametrize("policy", ["LABEL", "ARCHIVE"])
    async def test_a_cold_mail_is_blocked_in_b(self, seeded, monkeypatch, policy):
        s = seeded
        _seed_settings(s.p.admin_engine, org=s.p.org_b, account_id=s.acc,
                       cold_email_blocker=policy)
        mid = _seed_message(s.p.admin_engine, org=s.p.org_b, account_id=s.acc,
                            sender="Pitch@Cold-tail.test", thread_id=s.tid)

        async def _ask(*_a, **_kw):
            s.server.check()
            return {"cold": True, "reason": "a pitch"}, "", ""

        monkeypatch.setattr(senders_mod, "_llm_json", _ask)
        async with self._in_b(s):
            await runner_mod._run_rules_job(s.acc, 50, False, "scheduler")
        mail, moves = self._mail(s, mid), policy == "ARCHIVE"
        assert s.checks == (3 if moves else 2)
        assert (mail.folder, mail.categories, mail.stamped) == (
            "archive" if moves else "inbox", ["Cold Email"], True)
        assert mail.pmid.startswith("new-") is moves
        assert s.server.labels == {mail.pmid: {"Cold Email"}}
        log = _rows(s.p.admin_engine,
                    "SELECT rule_name, status, actions_taken, "
                    "provider_message_id AS pmid FROM email_executed_rules "
                    f"{_BY_ACCOUNT} ORDER BY rule_name NULLS LAST", {"a": s.acc})
        assert log == [
            {"rule_name": "Cold Email Blocker", "status": "APPLIED",
             "actions_taken": ["ARCHIVE", "LABEL"] if moves else ["LABEL"],
             "pmid": mail.pmid},
            {"rule_name": None, "status": "SKIPPED", "actions_taken": [],
             "pmid": mail.pmid}]
        assert _rows(s.p.admin_engine, "SELECT from_email, status FROM "
                     f"email_cold_senders {_BY_ACCOUNT}", {"a": s.acc}) == [
            {"from_email": "pitch@cold-tail.test", "status": "AI_LABELED_COLD"}]
        _isolated(s.p, "email_cold_senders", s.acc, expect_b=1)
        _isolated(s.p, "email_executed_rules", s.acc, expect_b=2)

    async def test_a_whitelist_during_the_ask_wins(self, seeded, monkeypatch):
        s = seeded
        _seed_settings(s.p.admin_engine, org=s.p.org_b, account_id=s.acc,
                       cold_email_blocker="ARCHIVE")
        mid = _seed_message(s.p.admin_engine, org=s.p.org_b, account_id=s.acc,
                            sender="pitch@cold-tail.test", thread_id=s.tid)

        async def _ask(*_a, **_kw):
            with s.p.admin_engine.begin() as c:
                c.execute(text(
                    "INSERT INTO email_cold_senders (account_id, from_email, "
                    "status, organization_id) VALUES (CAST(:a AS uuid), "
                    "'pitch@cold-tail.test', 'USER_REJECTED_COLD', "
                    "CAST(:o AS uuid))"), {"a": s.acc, "o": s.p.org_b})
            return {"cold": True, "reason": "a pitch"}, "", ""

        monkeypatch.setattr(senders_mod, "_llm_json", _ask)
        async with self._in_b(s):
            await runner_mod._run_rules_job(s.acc, 50, False, "scheduler")
        mail = self._mail(s, mid)
        assert (mail.folder, mail.categories, mail.stamped) == ("inbox", [], True)
        assert s.server.calls == []
        assert _scalar(s.p.admin_engine, "SELECT status FROM email_cold_senders "
                       f"{_BY_ACCOUNT}", {"a": s.acc}) == "USER_REJECTED_COLD"

    @staticmethod
    def _file(s, mid: str, folder: str) -> None:
        with s.p.admin_engine.begin() as c:
            c.execute(text("UPDATE email_messages SET folder = :f "
                           "WHERE id = CAST(:m AS uuid)"), {"f": folder, "m": mid})

    def _cold(self, s, monkeypatch, ask=None) -> str:
        """A cold mail with the blocker at ARCHIVE. *ask* runs inside the ask."""
        _seed_settings(s.p.admin_engine, org=s.p.org_b, account_id=s.acc,
                       cold_email_blocker="ARCHIVE")
        mid = _seed_message(s.p.admin_engine, org=s.p.org_b, account_id=s.acc,
                            sender="pitch@cold-tail.test", thread_id=s.tid)

        async def _ask(*_a, **_kw):
            if ask is not None:
                await ask()
            return {"cold": True, "reason": "a pitch"}, "", ""

        monkeypatch.setattr(senders_mod, "_llm_json", _ask)
        return mid

    async def test_a_done_by_hand_during_the_ask_gets_no_cold_act(
            self, seeded, monkeypatch):
        """The real route of the member, with ``EMAIL_MARK_DONE_ORGS`` on."""
        s = seeded
        monkeypatch.setattr(get_settings(), "email_mark_done_orgs", "*")
        monkeypatch.setattr(replyzero_mod, "_assert_account_owner", AsyncMock())
        monkeypatch.setattr(mark_done, "_instantiate_provider",
                            lambda *_a, **_kw: s.server)

        async def _done() -> None:
            await replyzero_mod.resolve_thread(
                replyzero_mod.ThreadResolveRequest(
                    account_id=s.acc, thread_id=s.tid, done=True),
                BackgroundTasks(), user=SimpleNamespace(
                    email="b@job-tail.test", organization_id=s.p.org_b))

        mid = self._cold(s, monkeypatch, _done)
        async with self._in_b(s):
            await runner_mod._run_rules_job(s.acc, 50, False, "scheduler")
        mail = self._mail(s, mid)
        assert (mail.folder, mail.categories, mail.stamped) == (
            "inbox", ["Done"], True)
        assert [c for c in s.server.calls if c[0].startswith("move")] == []
        assert _rows(s.p.admin_engine, "SELECT 1 FROM email_cold_senders "
                     f"{_BY_ACCOUNT}", {"a": s.acc}) == []

    async def test_a_refused_cold_act_is_no_moved_or_deleted_mail(
            self, seeded, monkeypatch):
        """The trust card says "failed for good (the message was moved or
        deleted)" for ``permanent_failures``. The mail of a refused cold act is
        still here, so it does not count. In the bin or deleted, it does."""
        s = seeded
        mid = self._cold(s, monkeypatch)
        s.server.on_move = MagicMock(side_effect=RuntimeError("refused"))

        async def _count() -> tuple[int, int]:
            async with runner_mod._tenant_session() as db:
                got = await analytics_mod._automation_trust(
                    db, {"aid": s.acc, "days": 30}, "er.account_id = :aid")
            return got["repairable"], got["permanent_failures"]

        async with self._in_b(s):
            await runner_mod._run_rules_job(s.acc, 50, False, "scheduler")
            assert _rows(s.p.admin_engine, "SELECT status, rule_id FROM "
                         f"email_executed_rules {_BY_ACCOUNT} AND rule_name = "
                         "'Cold Email Blocker'", {"a": s.acc}) == [
                {"status": "FAILED", "rule_id": None}]
            seen = [await _count()]
            for folder in ("archive", "junk", "trash"):
                self._file(s, mid, folder)
                seen.append(await _count())
            with s.p.admin_engine.begin() as c:
                c.execute(text("DELETE FROM email_messages WHERE id = "
                               "CAST(:m AS uuid)"), {"m": mid})
            seen.append(await _count())
        assert seen == [(0, 0), (0, 0), (0, 1), (0, 1), (0, 1)]

    # ── the restore and the labels, in the two jobs ──

    def _thread(self, s, monkeypatch) -> SimpleNamespace:
        """A conversation. The Receipt rule filed its older mail, and both mails
        wear an old label. The status of the thread is now DONE."""
        done = self._rule_row(s, "Done", "DONE", "LABEL", "Done")
        old, new = (_seed_message(
            s.p.admin_engine, org=s.p.org_b, account_id=s.acc, thread_id=s.tid,
            sender="buyer@ext-tail.test", folder=folder, categories=[label],
            received_at=s.now - timedelta(hours=hours))
            for folder, label, hours in (
                ("receipt", "Receipt", 5), ("inbox", "Needs Reply", 1)))
        with s.p.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO email_executed_rules (account_id, rule_id, "
                "rule_name, message_id, provider_message_id, thread_id, status, "
                "automated, actions_taken, organization_id) SELECT account_id, "
                "id, name, CAST(:m AS uuid), 'x', :t, 'APPLIED', true, "
                "'[\"MOVE_FOLDER\"]', organization_id FROM email_rules "
                "WHERE account_id = CAST(:a AS uuid) AND name = 'Receipt'"),
                {"m": old, "t": s.tid, "a": s.acc})
        t = SimpleNamespace(old=old, new=new, done=done,
                            was=self._mail(s, old).pmid)
        for mid in (old, new):
            mail = self._mail(s, mid)
            s.server.labels[mail.pmid] = set(mail.categories)
        monkeypatch.setattr(replyzero_mod, "_thread_is_conversation",
                            AsyncMock(return_value=True))
        monkeypatch.setattr(replyzero_mod, "_llm_determine_thread_status",
                            AsyncMock(return_value=("DONE", True)))
        return t

    @pytest.mark.parametrize("job", ["rules", "backfill"])
    async def test_a_filed_conversation_comes_back_with_one_label(
            self, seeded, monkeypatch, job):
        s = seeded
        t = self._thread(s, monkeypatch)
        if job == "backfill":
            _seed_settings(s.p.admin_engine, org=s.p.org_b, account_id=s.acc,
                           auto_run=True)
        async with self._in_b(s):
            if job == "rules":
                await runner_mod._run_rules_job(s.acc, 50, False, "scheduler")
            else:
                await replyzero_mod._maybe_classify_threads(s.acc)
        old, new = self._mail(s, t.old), self._mail(s, t.new)
        assert (old.folder, old.pmid, old.categories) == (
            "inbox", f"new-{t.was}", [])
        assert (new.folder, new.categories) == ("inbox", ["Done"])
        assert new.stamped is (job == "rules")
        assert s.server.calls[0] == ("move:inbox", t.was)
        assert s.checks == len(s.server.calls) >= 3
        assert s.server.labels == {old.pmid: set(), new.pmid: {"Done"}}
        assert _rows(s.p.admin_engine, "SELECT status, last_message_id::text AS m "
                     f"FROM email_thread_status {_BY_ACCOUNT}", {"a": s.acc}) == [
            {"status": "DONE", "m": t.new}]
        _isolated(s.p, "email_thread_status", s.acc, expect_b=1)
        back = (f"SELECT count(*) FROM email_messages {_BY_ACCOUNT} "
                "AND folder = 'inbox' AND provider_message_id LIKE 'new-%'")
        assert _count_as(s.p.app_url, s.p.org_b, back, {"a": s.acc}) == 1
        assert _count_as(s.p.app_url, s.p.org_a, back, {"a": s.acc}) == 0

    @pytest.mark.parametrize("job", ["rules", "backfill"])
    @pytest.mark.parametrize("when", ["before", "during"])
    async def test_a_mail_that_the_member_files_keeps_its_folder(
            self, seeded, monkeypatch, when, job):
        """Before the move: the provider gets no move. During the move: the
        folder of the member stays here, with the new id."""
        s = seeded
        t = self._thread(s, monkeypatch)
        if job == "backfill":
            _seed_settings(s.p.admin_engine, org=s.p.org_b, account_id=s.acc,
                           auto_run=True)
        if when == "during":
            s.server.on_move = lambda: self._file(s, t.old, "suppliers")
        else:
            real = replyzero_mod.read_moved_out

            async def _read(*a, **kw):
                got = await real(*a, **kw)
                self._file(s, t.old, "suppliers")
                return got

            monkeypatch.setattr(replyzero_mod, "read_moved_out", _read)
        async with self._in_b(s):
            if job == "rules":
                await runner_mod._run_rules_job(s.acc, 50, False, "scheduler")
            else:
                await replyzero_mod._maybe_classify_threads(s.acc)
        old = self._mail(s, t.old)
        moves = [c for c in s.server.calls if c[0] == "move:inbox"]
        if when == "during":
            assert (old.folder, old.pmid) == ("suppliers", f"new-{t.was}")
            assert moves == [("move:inbox", t.was)]
        else:
            assert (old.folder, old.pmid) == ("suppliers", t.was)
            assert moves == []
        assert self._mail(s, t.new).categories == ["Done"]

    async def test_an_id_that_a_sync_stored_first_costs_the_id_only(
            self, seeded, monkeypatch):
        s = seeded
        t = self._thread(s, monkeypatch)
        other = _seed_message(s.p.admin_engine, org=s.p.org_b, account_id=s.acc,
                              folder="archive", thread_id="t-other",
                              received_at=s.now - timedelta(days=9))
        with s.p.admin_engine.begin() as c:
            c.execute(text("UPDATE email_messages SET provider_message_id = :p "
                           "WHERE id = CAST(:m AS uuid)"),
                      {"p": f"new-{t.was}", "m": other})
        async with self._in_b(s):
            await runner_mod._run_rules_job(s.acc, 50, False, "scheduler")
        old = self._mail(s, t.old)
        assert (old.folder, old.pmid) == ("inbox", t.was)
        assert self._mail(s, t.new).stamped


