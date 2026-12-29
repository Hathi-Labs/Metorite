"""A label change of Metorite teaches the label learner nothing (task 6680, R8).

Spec: ``email_app_master_plan.md`` §6.6.1. The criteria below are its list
"Done when".

Real here: Postgres under FORCE RLS as the app role, ``scheduler._sync_account``
with its phases, both providers with their ``sync_messages`` and ``set_labels``,
the label writers, the PATCH route, the Fix, the Undo and the label learner.
Fake: the HTTP answers of the mail servers, the key store and the AI draft.
With no ``TENANT_LADDER_DATABASE_URL`` the suite skips, and a skip is not a pass.

Mutations this file catches (R7):

* ``mirror_label``, ``mirror_removal`` or the PATCH route writes no note, or
  ``own_labels.settle`` drops no label -> ``test_the_four_cases_teach_nothing``;
* a note blocks both directions, or each label of the mail ->
  ``test_the_member_still_teaches_beside_an_open_note``;
* a note never ends, or it ends before its state shows ->
  ``test_a_note_ends_at_the_read_that_shows_it``;
* the end by age goes -> ``test_the_note_of_a_refused_push_ends_by_age``;
* an older note outlives the newest one ->
  ``test_the_older_note_of_a_label_ends_with_the_newest``;
* a read from before two changes ends both notes ->
  ``test_two_opposite_changes_and_an_old_read_teach_nothing``;
* the DELETE waits for a writer -> ``test_the_learner_waits_for_no_writer``;
* the DELETE ends a note that got a newer time ->
  ``test_a_change_between_the_read_and_the_end_keeps_its_note``;
* the flag fails open, or a read or write runs with the flag off ->
  ``test_with_the_flag_off_no_statement_changes``;
* the note runs outside its savepoint ->
  ``test_a_fault_of_the_note_table_stops_nothing``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_own_labels_r8.py -v -rs
"""
# ruff: noqa: F811 -- `db` is a fixture that an import brings in.
from __future__ import annotations

import asyncio
import contextlib
import random
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import event, text
from sqlalchemy.engine import Engine

from tests.unit.test_email_keep_separate import _as_member
from tests.unit.test_email_mark_done_r8 import (  # noqa: F401
    _DB_GATE,
    _KINDS,
    _LIVE,
    _SENDER,
    _deadlocks,
    _follow_up_settings,
    _label_run,
    _live_world,
    _pin_now,
    _resolve,
    _rule,
    _session,
    _status_row,
    _stored_long_ago,
    _user,
    app_engine,
    db,
    promoted,
    provider,
)
from tests.unit.test_email_mark_done_r8 import _age as _age_act

pytestmark = _DB_GATE

_ADDED = {("LABEL_ADDED", _SENDER, False)}
_REMOVED = {("LABEL_REMOVED", _SENDER, True)}
_TABLE = "email_own_label_changes"


def _flag(monkeypatch, value: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "email_own_label_orgs", value)


def _world(db, monkeypatch, kind: str, *, on: bool = True) -> Any:
    """:func:`_live_world` with the flag, and with each act of Metorite on the
    same mail server. ``calls`` lists each HTTP call, with no mail id."""
    from gateway.routes.email import core
    from gateway.routes.email.automation import runner

    w = _live_world(db, monkeypatch, kind)
    _flag(monkeypatch, db.org_b if on else "")
    w.kind, w.calls, w.pids = kind, [], []
    answer, arrive = w.server.answer, w.arrive

    def _answer(request: Any) -> Any:
        path = request.url.path
        for pid in w.pids:
            path = path.replace(pid, "<mail>")
        w.calls.append((request.method, path))
        return answer(request)

    def _arrive(*names: str, **kw: Any) -> str:
        w.pids.append(arrive(*names, **kw))
        return w.pids[-1]

    w.server.answer, w.arrive = _answer, _arrive
    for mod in (core, runner):
        monkeypatch.setattr(
            mod, "_instantiate_provider", lambda *_a, **_kw: w.server.provider())
    w.rule_id = str(_sql(db, "SELECT id FROM email_rules WHERE account_id = "
                             "CAST(:a AS uuid)", a=w.box)[0].id)
    w.user = _user(db.org_b, "feature:email")
    w.notes = lambda: {(r.label, r.removed) for r in _sql(
        db, f"SELECT label, removed FROM {_TABLE} WHERE account_id = "
            "CAST(:a AS uuid)", a=w.box)}
    return w


def _sql(db, statement: str, **params: Any) -> list[Any]:
    """Run *statement* as the owner of the database."""
    with db.admin_engine.begin() as c:
        got = c.execute(text(statement), params)
        return got.all() if got.returns_rows else []


def _age(db, w: Any, minutes: float, *, removed: bool | None = None) -> None:
    """Make the notes of the mailbox *minutes* old."""
    _sql(db, f"UPDATE {_TABLE} SET created_at = now() - "
             "make_interval(secs => :s) WHERE account_id = CAST(:a AS uuid) "
             "AND (CAST(:r AS boolean) IS NULL OR removed = :r)",
         s=minutes * 60, a=w.box, r=removed)


async def _patch(w: Any, pid: str, **labels: list[str]) -> None:
    """The member changes the labels in Metorite."""
    from gateway.routes.email.transport import messages

    await messages.update_message(
        w.mid(pid), messages.MessageUpdateModel(**labels), user=w.user)


async def _fix(w: Any, pid: str) -> None:
    """The member says in a Fix that the rule is wrong, and pins no sender."""
    from fastapi import BackgroundTasks
    from gateway.routes.email.automation import rules

    got = await rules.rule_feedback(
        rules.RuleFeedbackRequest(
            account_id=w.box, sender=_SENDER, expected="none",
            matched_rule_ids=[w.rule_id], message_id=w.mid(pid)),
        BackgroundTasks(), user=w.user)
    assert got["label_correction"] == {"removed": ["Newsletter"], "added": []}
    assert got["learned"] == []


async def _undo(db, w: Any, pid: str) -> None:
    from gateway.routes.email.automation import runner

    run = _label_run(db, w.box, "Newsletter", pid, w.mid(pid))
    got = await runner.undo_execution(run, user=w.user)
    assert got["reversed"] == ["removed label(s): Newsletter"]


@asynccontextmanager
async def _old_read(w: Any):
    """A sync that read each mail BEFORE the body, and that stores after it."""
    entered, release = asyncio.Event(), asyncio.Event()
    make = w.server.provider

    def _held() -> Any:
        p = make()
        read = p.sync_messages

        async def _sync_messages(**kw: Any) -> Any:
            got = await read(**kw)
            assert got.messages, "the sync read no mail"
            entered.set()
            await release.wait()
            return got

        p.sync_messages = _sync_messages
        return p

    w.server.provider = _held
    task = asyncio.create_task(w.sync())
    try:
        await asyncio.wait_for(entered.wait(), 30)
        w.server.provider = make
        yield
    finally:
        w.server.provider = make
        release.set()
        await asyncio.wait_for(task, 60)


async def _someone_waits(db) -> None:
    """Return when a session of this database waits for a lock."""
    for _ in range(400):
        if _sql(db, "SELECT pid FROM pg_stat_activity WHERE datname = "
                    "current_database() AND cardinality(pg_blocking_pids(pid)) > 0"):
            return
        await asyncio.sleep(0.05)
    raise AssertionError("no session waited for a lock")


async def _sync_during(db, w: Any, act: Awaitable[Any],
                       entered: asyncio.Event, release: asyncio.Event) -> None:
    """*act* waits inside its block, after the label call and before its
    commit. A sync reads the mail then, and it waits for the row."""
    task = asyncio.ensure_future(act)
    sync = None
    try:
        await asyncio.wait_for(entered.wait(), 30)
        sync = asyncio.create_task(w.sync())
        await _someone_waits(db)
    finally:
        release.set()
        await asyncio.wait_for(task, 60)
        if sync is not None:
            await asyncio.wait_for(sync, 60)


# ── The four cases (criteria 1 to 5, and 8) ──────────────────────────────────

async def _case_draft(db, monkeypatch, w: Any) -> None:
    """Case 1. ``run_rules_on_message`` puts the label, and then its AI draft
    waits with the block open."""
    from gateway.routes.email.automation import actions, runner

    entered, release = asyncio.Event(), asyncio.Event()

    async def _slow_draft(*_a: Any, **_kw: Any) -> str:
        assert w.ids_of(["Newsletter"])[0] in w.server.mails[pid][2]
        entered.set()
        await release.wait()
        return "NO_DRAFT"

    monkeypatch.setattr(actions, "_agent_draft_reply", _slow_draft)
    _sql(db, "INSERT INTO email_actions (rule_id, type, organization_id, "
             "created_at) VALUES (CAST(:r AS uuid), 'DRAFT_EMAIL', "
             "CAST(:o AS uuid), now() + interval '1 second')",
         r=w.rule_id, o=db.org_b)
    pid = w.arrive()
    await w.sync()
    await _sync_during(db, w, runner.run_rules_on_message(
        runner.RuleRunMessageRequest(
            account_id=w.box, message_id=w.mid(pid), is_test=False),
        user=w.user), entered, release)
    assert w.stored(pid) == {"Newsletter"}


async def _case_fix(db, monkeypatch, w: Any) -> None:
    """Case 2. The Fix took the label off at the server, and its block is
    still open."""
    from gateway.routes.email.automation import actions

    entered, release = asyncio.Event(), asyncio.Event()
    persist = actions._persist_rotated_creds

    async def _slow(*a: Any) -> None:
        entered.set()
        await release.wait()
        await persist(*a)

    pid = w.arrive("Newsletter")
    await w.sync()
    monkeypatch.setattr(actions, "_persist_rotated_creds", _slow)
    try:
        await _sync_during(db, w, _fix(w, pid), entered, release)
    finally:
        monkeypatch.setattr(actions, "_persist_rotated_creds", persist)
    assert w.stored(pid) == set()


def _after_an_old_read(names: tuple[str, ...], act: Any) -> Any:
    """Cases 3 and 4. A sync reads the mail, then *act* changes the label in
    both places. That sync ends, and the next one runs."""
    async def _case(db, _monkeypatch, w: Any) -> None:
        pid = w.arrive(*names)
        await w.sync()
        w.reads(pid)
        async with _old_read(w):
            await act(db, w, pid)
        assert w.stored(pid) == set(names), "the old read lands here"
        await w.sync()
        assert w.stored(pid) == {"Newsletter"} - set(names)

    return _case


#: ``{case: (its body, the false pattern with no repair)}``.
_CASES: dict[str, tuple[Callable[..., Awaitable[None]], set]] = {
    "1_a_draft_in_the_block": (_case_draft, _ADDED),
    "2_an_open_fix": (_case_fix, _REMOVED),
    "3_the_patch_route": (_after_an_old_read(
        ("Newsletter",), lambda _db, w, pid: _patch(
            w, pid, remove_labels=["Newsletter"])), _REMOVED),
    "3_the_patch_route_adds": (_after_an_old_read(
        (), lambda _db, w, pid: _patch(
            w, pid, add_labels=["Newsletter"])), _ADDED),
    "4_a_rule_label": (_after_an_old_read(
        (), lambda _db, w, pid: w.rule(pid, "Newsletter")), _ADDED),
    "5_a_fix": (_after_an_old_read(
        ("Newsletter",), lambda _db, w, pid: _fix(w, pid)), _REMOVED),
    "5_an_undo": (_after_an_old_read(("Newsletter",), _undo), _REMOVED),
}


@_KINDS
@pytest.mark.parametrize("case", _CASES)
async def test_the_four_cases_teach_nothing(
    db, monkeypatch, provider, kind, case,
):
    """(1 to 5, 8) The same run with the flag off stores the false pattern, so
    the case is real. With the flag on it stores none, it leaves no note, and
    it sends the same calls to the mail server. The rule still matches."""
    body, false_pattern = _CASES[case]
    async with _as_member(db, db.org_b):
        off = _world(db, monkeypatch, kind, on=False)
        await body(db, monkeypatch, off)
        assert (off.patterns(), off.notes()) == (false_pattern, set())
        on = _world(db, monkeypatch, kind)
        await body(db, monkeypatch, on)
        assert (on.patterns(), on.notes()) == (set(), set())
        assert await on.next_mail_matches()
    assert on.calls == off.calls


# ── The status writers (S2: criteria 13 to 15) ───────────────────────────────

def _status_world(db, monkeypatch, kind: str, writer: str, *, on: bool = True):
    """:func:`_world` for one of :data:`_WRITERS`: its flags, a rule for its
    label, and each label writer on the same mail server."""
    from acb_common import get_settings
    from gateway.routes.email.automation import followups, mark_done, replyzero

    for n, name in enumerate(("Task", "Follow-up", "Done", "Awaiting Reply"), 6):
        monkeypatch.setitem(_LIVE, name, f"Label_{n}")
    w = _world(db, monkeypatch, kind, on=on)
    for mod in (followups, mark_done, replyzero):
        monkeypatch.setattr(
            mod, "_instantiate_provider", lambda *_a, **_kw: w.server.provider())
    act = _WRITERS[writer]
    for flag in ("email_mark_done_orgs", "email_stale_label_orgs"):
        monkeypatch.setattr(get_settings(), flag,
                            db.org_b if flag in act.flags else "")
    if act.label != "Newsletter":
        _rule(db, w.box, act.label, act.label, None)
    return w


def _tid(pid: str) -> str:
    return f"lb-{pid}"


def _held(db, w: Any, pid: str) -> None:
    """The member marked the thread done by hand, long ago."""
    from gateway.routes.email.automation.mark_done import MANUAL_DONE_REASON

    _status_row(db, w.box, _tid(pid), "DONE", w.mid(pid),
                reason=MANUAL_DONE_REASON, days_ago=0)


async def _open_act(db, w: Any, pid: str, act: Any = None) -> None:
    """A Fix, or *act*, that the mail server refused, 21 minutes ago."""
    cls = type(w.server.provider())
    push = cls.set_labels

    async def _refuses(*_a: Any, **_kw: Any) -> None:
        raise RuntimeError("the mail server refuses")

    cls.set_labels = _refuses
    try:
        await (act or _status_fix)(db, w, pid)
    finally:
        cls.set_labels = push
    _stored_long_ago(db, _tid(pid))
    _age_act(db, _tid(pid), 21)
    _sql(db, f"DELETE FROM {_TABLE} WHERE account_id = CAST(:a AS uuid)",
         a=w.box)


async def _status_fix(_db, w: Any, pid: str) -> None:
    from gateway.routes.email.automation import replyzero

    got = await replyzero.apply_thread_status_correction(
        w.box, _tid(pid), "REPLY")
    assert got["ok"] and "label_changed" not in got


async def _done(db, w: Any, pid: str) -> None:
    await _resolve(db, w.box, _tid(pid))


async def _moves_back(db, w: Any, pid: str) -> None:
    """A move back that puts "Follow-up" on again."""
    await _resolve(db, w.box, _tid(pid), done=False,
                   restore={"status": "AWAITING", "follow_up": True})


async def _refused_move_back(db, w: Any, pid: str) -> None:
    await _done(db, w, pid)
    await _open_act(db, w, pid, _moves_back)
    assert w.stored(pid) == {"Awaiting Reply", "Follow-up"}


async def _learns(_db, w: Any, pid: str) -> None:
    """The label learner of a sync sets the status."""
    from gateway.routes.email.automation import replyzero

    got = await replyzero.apply_thread_status_correction(
        w.box, _tid(pid), "FYI", automated=True)
    assert got["ok"] and "label_changed" not in got


async def _label_job(_db, w: Any, pid: str) -> None:
    from gateway.routes.email.automation import mark_done

    await mark_done.push_labels(w.box, _tid(pid))


async def _after_io(db, w: Any, pid: str) -> None:
    from gateway.routes.email.automation import mark_done

    async with _session(db) as s:
        assert await mark_done.recheck_after_io(
            s, w.server.provider(), w.box, [_tid(pid)])


async def _own_block(_db, w: Any, pid: str) -> None:
    from gateway.routes.email.automation import mark_done

    assert await mark_done.recheck_in_own_block(
        w.server.provider(), w.box, [_tid(pid)])


async def _sweeps(_db, w: Any, _pid: str) -> None:
    from gateway.routes.email.automation import label_sweep

    assert await label_sweep.push_again(w.box) == 1


async def _converges(_db, w: Any, pid: str) -> None:
    from gateway.routes.email.automation import mark_done

    assert await mark_done.converge(w.server.provider(), w.box, _tid(pid))


async def _task(db, w: Any, pid: str) -> None:
    from gateway.routes.tasks import capture_email

    async with _session(db) as s:
        await capture_email._tag_thread_task_category(
            s, w.box, _tid(pid), w.user.email)


async def _awaits(db, w: Any, pid: str) -> None:
    _status_row(db, w.box, _tid(pid), "AWAITING", w.mid(pid), reason="r",
                days_ago=8)
    _follow_up_settings(db, w.box, auto_draft=False)


async def _reminds(_db, w: Any, _pid: str) -> None:
    from gateway.routes.email.automation import followups

    got = await followups._maybe_send_follow_up_reminders(w.box)
    assert got["labeled"] == 1


async def _nothing(*_a: Any) -> None:
    return None


async def _holds(db, w: Any, pid: str) -> None:
    _held(db, w, pid)


_DONE_FLAG, _STALE_FLAG = "email_mark_done_orgs", "email_stale_label_orgs"


async def _second_fix(_db, w: Any, pid: str) -> None:
    """The member sets the status again. ``labels_before`` is then the list of
    that act, so ``stale_labels`` does not know our removal any more."""
    from gateway.routes.email.automation import replyzero

    got = await replyzero.apply_thread_status_correction(
        w.box, _tid(pid), "FYI")
    assert got["ok"]


async def _a_rule_writes(db, w: Any, pid: str) -> None:
    """A rule writes the status, so the member owns the labels no more."""
    _sql(db, "UPDATE email_thread_status SET reason = 'r', status = 'FYI', "
             "classified_at = now() WHERE thread_id = :t", t=_tid(pid))


def _writer(act: Any, *, label: str = "Newsletter", adds: bool = False,
            flags: tuple[str, ...] = (), first: Any = _nothing,
            after: Any = _nothing) -> Any:
    return SimpleNamespace(act=act, label=label, adds=adds, flags=flags,
                           first=first, after=after)


_FU: Any = {"label": "Follow-up", "flags": (_DONE_FLAG,), "after": _a_rule_writes}
_OPEN_ACT: Any = {"flags": (_STALE_FLAG,), "first": _open_act,
                  "after": _second_fix}
#: Each status writer that changes a label which can teach a rule. *first*
#: prepares the thread after the first sync. *after* is a later status write,
#: which ends the guard of ``mark_done`` or of ``stale_labels``. Without it,
#: that guard hides the race.
_WRITERS = {
    "a_fix": _writer(_status_fix),
    "a_fix_f": _writer(_status_fix, label="Follow-up"),
    "a_done": _writer(_done, flags=(_DONE_FLAG, _STALE_FLAG),
                      after=_second_fix),
    "a_done_f": _writer(_done, **_FU),
    "a_done_of_before": _writer(_done),
    "a_done_of_before_f": _writer(_done, label="Follow-up"),
    "a_move_back": _writer(_moves_back, adds=True, first=_holds, **_FU),
    "the_label_job": _writer(_label_job, first=_holds, **_FU),
    "a_hold_after_io": _writer(_after_io, first=_holds, **_FU),
    "a_hold_in_its_block": _writer(_own_block, first=_holds, **_FU),
    "the_sweep": _writer(_sweeps, **_OPEN_ACT),
    "the_sweep_f": _writer(_sweeps, label="Follow-up", **_OPEN_ACT),
    "the_sweep_adds_f": _writer(
        _sweeps, label="Follow-up", adds=True, first=_refused_move_back,
        flags=(_DONE_FLAG, _STALE_FLAG), after=_a_rule_writes),
    "converge": _writer(_converges, **_OPEN_ACT),
    "converge_f": _writer(_converges, label="Follow-up", **_OPEN_ACT),
    "the_learner_f": _writer(_learns, label="Follow-up",
                             flags=(_STALE_FLAG,), first=_open_act),
    "a_task": _writer(_task, label="Task", adds=True),
    "a_reminder": _writer(_reminds, label="Follow-up", adds=True, first=_awaits),
}


async def _begin(db, w: Any, writer: str) -> str:
    """A mail that wears the label of *writer* when it takes that off."""
    act = _WRITERS[writer]
    pid = w.arrive(*(() if act.adds else (act.label,)))
    await w.sync()
    await act.first(db, w, pid)
    return pid


@_KINDS
@pytest.mark.parametrize("race", ["old_read", "opposite"])
@pytest.mark.parametrize("writer", _WRITERS)
async def test_a_status_writer_teaches_nothing(
    db, monkeypatch, provider, kind, writer, race,
):
    """(13) Two races for each writer. ``old_read``: a sync read the mail before
    the writer, and it stores after it. The next sync then sees our change.
    ``opposite``: a sync read the mail after the writer, and the member changes
    the label back in the app before that sync stores.

    With the flag off, the race stores the false pattern."""
    act = _WRITERS[writer]
    back = {"remove_labels" if act.adds else "add_labels": [act.label]}

    async def _run(w: Any) -> tuple[set, set]:
        pid = await _begin(db, w, writer)
        w.reads(pid)
        if race == "old_read":
            async with _old_read(w):
                await act.act(db, w, pid)
                await act.after(db, w, pid)
        else:
            await act.act(db, w, pid)
            await act.after(db, w, pid)
            async with _old_read(w):
                await _patch(w, pid, **back)
        first = w.patterns()
        await w.sync()
        return first, w.patterns()

    async with _as_member(db, db.org_b):
        off = _status_world(db, monkeypatch, kind, writer, on=False)
        false = _ADDED if act.adds else _REMOVED
        seen = await _run(off)
        assert false in seen, seen
        assert off.notes() == set()
        on = _status_world(db, monkeypatch, kind, writer)
        assert await _run(on) == (set(), set())
        assert on.notes() == set()
    assert on.calls == off.calls


@_KINDS
@pytest.mark.parametrize("writer", _WRITERS)
async def test_the_member_still_teaches_after_a_status_writer(
    db, monkeypatch, provider, kind, writer,
):
    """(14) The next sync shows the change of the writer, and its note ends.
    Then the first act of the member teaches, and so does the opposite one."""
    act = _WRITERS[writer]
    w = _status_world(db, monkeypatch, kind, writer)
    async with _as_member(db, db.org_b):
        pid = await _begin(db, w, writer)
        await act.act(db, w, pid)
        assert (act.label.lower(), not act.adds) in w.notes()
        w.reads(pid)
        await w.sync()
        assert (w.patterns(), w.notes()) == (set(), set())
        if act.after is _a_rule_writes:
            # The member owns the labels of a held thread, so a sync learns
            # nothing there (task 3995). A later status ends that.
            await _a_rule_writes(db, w, pid)
        for adds in (not act.adds, act.adds):
            w.member(pid, **{"add" if adds else "remove": [act.label]})
            await w.sync()
            assert w.patterns() == (_ADDED if adds else _REMOVED)


@_KINDS
@pytest.mark.parametrize("writer", [
    "a_fix", "a_fix_f", "a_done_f", "a_done_of_before", "the_sweep", "converge"])
async def test_a_refused_push_of_a_status_writer_hides_no_later_act(
    db, monkeypatch, provider, kind, writer,
):
    """(15) The mail server refuses the push of the writer, so no read shows
    the removal. The note ends by its age, as in criterion 7. The member then
    takes the label off in the mail client, and that teaches."""
    act = _WRITERS[writer]
    w = _status_world(db, monkeypatch, kind, writer)
    async with _as_member(db, db.org_b):
        pid = await _begin(db, w, writer)
        with monkeypatch.context() as m:
            async def _refuses(*_a: Any, **_kw: Any) -> None:
                raise RuntimeError("the mail server refuses")

            m.setattr(type(w.server.provider()), "set_labels", _refuses)
            with contextlib.suppress(AssertionError):  # it says "refused"
                await act.act(db, w, pid)
        assert (act.label.lower(), True) in w.notes()
        if act.flags:  # else that guard hides the act (tasks 3995 and 6501)
            await _a_rule_writes(db, w, pid)
        _age(db, w, 11)
        w.reads(pid)
        w.server.change(pid, add=w.ids_of(["Tips"]))
        await w.sync()
        assert act.label in w.stored(pid)
        assert (w.patterns(), w.notes()) == (set(), set())
        w.member(pid, remove=[act.label])
        await w.sync()
        assert w.patterns() == _REMOVED


async def test_a_label_that_the_server_never_hears_of_gets_no_note(
    db, monkeypatch, provider,
):
    """(13) With ``EMAIL_STALE_LABEL_ORGS`` off, a Done by hand takes
    "Newsletter" off in the app only. The push names "Follow-up" only, so only
    that one gets a note. A refused sign-in sends nothing, so it leaves none."""
    from gateway.routes.email.automation import label_settle, mark_done

    w = _status_world(db, monkeypatch, "gmail", "a_done_f")
    pid, other = w.arrive("Newsletter", "Follow-up"), w.arrive("Newsletter")
    async with _as_member(db, db.org_b):
        await w.sync()
        await _done(db, w, pid)
        assert w.stored(pid) == {"Done"}
        assert w.ids_of(["Newsletter"])[0] in w.server.mails[pid][2]
        assert w.notes() == {("follow-up", True)}
        _sql(db, f"DELETE FROM {_TABLE}")
        assert await label_settle.settle_thread(
            label_settle.Mailbox(w.box, None, None), _tid(other), status="FYI",
            label="FYI", written_at=None)
        assert w.stored(other) == {"FYI"}
        await _a_rule_writes(db, w, pid)
        _held(db, w, other)
        _sql(db, "UPDATE email_messages SET categories = '{Follow-up}' "
                 "WHERE thread_id = :t", t=_tid(other))
        async with _session(db) as s:
            assert await mark_done.recheck_after_io(s, None, w.box, [_tid(other)])
        assert w.stored(other) == {"Done"}
        assert w.notes() == set()


@pytest.mark.parametrize("writer", ["a_fix", "a_done_of_before", "converge"])
async def test_one_statement_notes_a_whole_thread(
    db, monkeypatch, provider, writer,
):
    """(16) A thread of four mails. One INSERT holds the four notes, whatever
    the writer is."""
    w = _status_world(db, monkeypatch, "gmail", writer)
    pids = [w.arrive("Newsletter") for _ in range(4)]
    for pid in pids:  # one thread
        w.server.mails[pid] = (_tid(pids[0]), *w.server.mails[pid][1:])
    async with _as_member(db, db.org_b):
        await w.sync()
        await _WRITERS[writer].first(db, w, pids[0])
        _sql(db, f"DELETE FROM {_TABLE}")
        with _statements() as seen:
            await _WRITERS[writer].act(db, w, pids[0])
    assert len([s for s in seen if _TABLE in s]) == 1
    assert _sql(db, f"SELECT count(*) FROM {_TABLE} WHERE label = "
                    "'newsletter' AND removed")[0][0] == 4


async def test_a_note_waits_for_no_mail_that_another_writer_holds(
    db, monkeypatch, provider,
):
    """(16) ``converge`` locks no mail. Another writer holds one of two mails:
    that mail gets no note, the other one gets its note, and nobody waits."""
    from gateway.routes.email.automation import own_labels

    w = _status_world(db, monkeypatch, "gmail", "converge")
    busy, free = w.arrive("Newsletter"), w.arrive("Newsletter")
    async with _as_member(db, db.org_b):
        await w.sync()
        async with _session(db) as holder:
            await holder.execute(text(
                "UPDATE email_messages SET updated_at = now() "
                "WHERE id = CAST(:m AS uuid)"), {"m": w.mid(busy)})
            async with _session(db) as s:
                await asyncio.wait_for(own_labels.note_all(
                    s, {p: ((), ["Newsletter"]) for p in (busy, free)},
                    account_id=w.box), 5)
    assert [str(r.message_id) for r in _sql(
        db, f"SELECT message_id FROM {_TABLE}")] == [w.mid(free)]


@pytest.mark.parametrize("writer", _WRITERS)
async def test_with_the_flag_off_no_status_writer_changes(
    db, monkeypatch, provider, writer,
):
    """(9) :func:`test_with_the_flag_off_no_statement_changes`, for each status
    writer. The flag on adds the statements of the notes, and no other."""
    async def _run(value: str) -> tuple[list[str], list[tuple[str, str]]]:
        w = _status_world(db, monkeypatch, "gmail", writer)
        _flag(monkeypatch, value)
        async with _as_member(db, db.org_b):
            pid = await _begin(db, w, writer)
            with _statements() as seen:
                await _WRITERS[writer].act(db, w, pid)
        return seen, w.calls

    off, other, on = await _run(""), await _run(db.org_a), await _run(db.org_b)
    assert other == off
    assert on[1] == off[1]
    assert not [s for s in off[0] if _TABLE in s]
    extra = _minus(on[0], off[0])
    assert _minus(off[0], on[0]) == []
    assert {s.split()[0] for s in extra} == {"SAVEPOINT", "INSERT", "RELEASE"}
    assert len(extra) <= 9, "three notes at most: here, and in the last block"


# ── The member still teaches (criterion 6) ───────────────────────────────────

@_KINDS
async def test_a_note_ends_at_the_read_that_shows_it(
    db, monkeypatch, provider, kind,
):
    """(6) The normal life of a rule label. The next sync shows it, and the
    note ends. Then each act of the member in the mail client teaches."""
    w = _world(db, monkeypatch, kind)
    pid = w.arrive()
    async with _as_member(db, db.org_b):
        await w.sync()
        w.reads(pid)
        async with _old_read(w):
            await w.rule(pid, "Newsletter")
        assert w.notes() == {("newsletter", False)}, "no read showed it yet"
        await w.sync()
        assert (w.patterns(), w.notes()) == (set(), set())
        w.member(pid, remove=["Newsletter"])
        await w.sync()
        assert w.patterns() == _REMOVED
        w.member(pid, add=["Newsletter"])
        await w.sync()
        assert w.patterns() == _ADDED


@_KINDS
async def test_the_member_still_teaches_beside_an_open_note(
    db, monkeypatch, provider, kind,
):
    """(6) A note is open, because no read showed the change yet. The member
    changes the same label in the other direction, and another label too."""
    w = _world(db, monkeypatch, kind)
    _rule(db, w.box, "Tips", "Tips", None)
    # Metorite "adds" a label that the mail wears, and "removes" one that it
    # does not wear. So the notes are open, and the member can still act.
    off, on = w.arrive("Newsletter"), w.arrive(sender="on@example.com")
    beside = w.arrive(sender="tips@example.com")
    async with _as_member(db, db.org_b):
        await w.sync()
        await w.rule(off, "Newsletter")
        await _patch(w, on, remove_labels=["Newsletter"])
        await w.rule(beside, "Newsletter", push=False)
        w.member(off, remove=["Newsletter"])
        w.member(on, add=["Newsletter"])
        w.member(beside, add=["Tips"])
        await w.sync()
        assert w.patterns() == _REMOVED | {
            ("LABEL_ADDED", "on@example.com", False),
            ("LABEL_ADDED", "tips@example.com", False)}


@_KINDS
async def test_the_older_note_of_a_label_ends_with_the_newest(
    db, monkeypatch, provider, kind,
):
    """(6) A rule adds a label, and the member undoes it before the next sync.
    That sync shows no label, so both changes are over. An add by the member
    then teaches."""
    w = _world(db, monkeypatch, kind)
    pid = w.arrive()
    async with _as_member(db, db.org_b):
        await w.sync()
        await w.rule(pid, "Newsletter")
        await _undo(db, w, pid)
        assert w.notes() == {("newsletter", False), ("newsletter", True)}
        await w.sync()
        assert (w.patterns(), w.notes()) == (set(), set())
        w.member(pid, add=["Newsletter"])
        await w.sync()
        assert w.patterns() == _ADDED


@_KINDS
async def test_an_old_removal_hides_no_later_add_of_the_member(
    db, monkeypatch, provider, kind,
):
    """(6) As above, but no sync read the mail for 11 minutes. The removal is
    the newest change, so a label that is there now came from the member."""
    w = _world(db, monkeypatch, kind)
    pid = w.arrive()
    async with _as_member(db, db.org_b):
        await w.sync()
        await w.rule(pid, "Newsletter")
        await _undo(db, w, pid)
        _age(db, w, 20, removed=False)
        _age(db, w, 11, removed=True)
        w.member(pid, add=["Newsletter"])
        await w.sync()
        assert (w.patterns(), w.notes()) == (_ADDED, set())


@_KINDS
async def test_two_opposite_changes_and_an_old_read_teach_nothing(
    db, monkeypatch, provider, kind,
):
    """(3) A sync reads the mail. The member takes the label off in Metorite
    and puts it on again. The old read shows the label, so it looks like the
    end of both changes. But the next sync reads between the two pushes."""
    w = _world(db, monkeypatch, kind)
    pid = w.arrive("Newsletter")
    entered, release = asyncio.Event(), asyncio.Event()
    cls = type(w.server.provider())
    push = cls.set_labels

    async def _slow(self: Any, *a: Any, **kw: Any) -> None:
        entered.set()
        await release.wait()
        await push(self, *a, **kw)

    async with _as_member(db, db.org_b):
        await w.sync()
        w.reads(pid)
        async with _old_read(w):
            await _patch(w, pid, remove_labels=["Newsletter"])
            monkeypatch.setattr(cls, "set_labels", _slow)
            late = asyncio.create_task(
                _patch(w, pid, add_labels=["Newsletter"]))
            await asyncio.wait_for(entered.wait(), 30)
        try:
            await w.sync()
            assert (w.stored(pid), w.patterns()) == (set(), set())
        finally:
            release.set()
            await asyncio.wait_for(late, 30)
        await w.sync()
        assert (w.stored(pid), w.patterns()) == ({"Newsletter"}, set())
    assert w.notes() == set()


# ── A note that nothing shows (criterion 7) ──────────────────────────────────

@_KINDS
async def test_the_note_of_a_refused_push_ends_by_age(
    db, monkeypatch, provider, kind,
):
    """(7) The mail server refuses the push, so no read shows the removal. A
    sync that began within 10 minutes keeps the note. A later one ends it. The
    next change of the member teaches."""
    w = _world(db, monkeypatch, kind)
    pid = w.arrive("Newsletter")
    async with _as_member(db, db.org_b):
        await w.sync()
        with monkeypatch.context() as m:
            async def _refuses(*_a: Any, **_kw: Any) -> None:
                raise RuntimeError("the mail server refuses")

            m.setattr(type(w.server.provider()), "set_labels", _refuses)
            await _patch(w, pid, remove_labels=["Newsletter"])
        assert w.stored(pid) == set()
        for minutes, left in ((9, {("newsletter", True)}), (11, set())):
            _age(db, w, minutes)
            w.reads(pid)
            w.server.change(pid, add=w.ids_of(["FYI"]))
            await w.sync()
            assert (w.patterns(), w.notes()) == (set(), left)
        assert "Newsletter" in w.stored(pid)
        w.member(pid, remove=["Newsletter"])
        await w.sync()
        assert w.patterns() == _REMOVED


async def test_a_note_ends_after_thirty_days(db, monkeypatch, provider):
    """The note of a mail that no sync reads again ends at the next sync that
    reads another mail. A younger note stays."""
    w = _world(db, monkeypatch, "gmail")
    old, young, other = w.arrive(), w.arrive(), w.arrive()
    async with _as_member(db, db.org_b):
        await w.sync()
        await w.rule(old, "Newsletter", push=False)
        _age(db, w, 31 * 24 * 60)
        await w.rule(young, "Tips", push=False)
        _sql(db, f"UPDATE {_TABLE} SET created_at = now() - interval '29 days' "
                 "WHERE label = 'tips'")
        w.reads(other)
        await w.sync()
    assert w.notes() == {("tips", False)}


# ── Which change gets a note ─────────────────────────────────────────────────

async def test_which_change_leaves_a_note(db, monkeypatch, provider):
    """No note for a status label, for IMAP, or when no call went to the mail
    server. "Follow-up" and "Task" are no status, so each gets one. The name is in lower case, and a second change sets a new time."""
    from gateway.routes.email.automation import actions

    w = _world(db, monkeypatch, "gmail")
    pid = w.arrive()
    async with _as_member(db, db.org_b):
        await w.sync()
        mid = w.mid(pid)
        async with _session(db) as s:
            for name in ("Needs Reply", "FYI", " done "):
                await actions.mirror_label(s, mid, name)
            await actions.apply_label(s, None, mid, pid, "Newsletter")
            await actions.remove_label(s, None, mid, pid, "Newsletter")
        assert w.notes() == set()
        async with _session(db) as s:
            await actions.mirror_label(s, mid, "Follow-up")
            await actions.mirror_label(s, mid, "Task")
        assert w.notes() == {("follow-up", False), ("task", False)}
        _sql(db, f"DELETE FROM {_TABLE}")
        async with _session(db) as s:
            await actions.mirror_label(s, mid, "Newsletter")
        first = _sql(db, f"SELECT created_at FROM {_TABLE}")
        async with _session(db) as s:
            await actions.mirror_label(s, mid, "NEWSLETTER")
            await actions.mirror_removal(s, mid, ["Tips", "Done"])
        assert w.notes() == {("newsletter", False), ("tips", True)}
        again = _sql(db, f"SELECT created_at FROM {_TABLE} WHERE NOT removed")
        assert len(first) == len(again) == 1 and again[0] > first[0]
        # The member moves a name in one call both ways: it is off here.
        await _patch(w, pid, add_labels=["FYI", "Offers"], remove_labels=["offers"])
        assert ("offers", False) not in w.notes()
        assert ("offers", True) in w.notes()
        _sql(db, f"DELETE FROM {_TABLE}")
        _sql(db, "UPDATE email_accounts SET provider = 'imap' "
                 "WHERE id = CAST(:a AS uuid)", a=w.box)
        async with _session(db) as s:
            await actions.mirror_label(s, mid, "Newsletter")
        assert w.notes() == set()


# ── The flag (criterion 9) ───────────────────────────────────────────────────

@contextmanager
def _statements():
    """Each SQL statement of the process, in its order."""
    seen: list[str] = []

    def _add(_conn, _cursor, statement, _params, _context, _many) -> None:
        seen.append(" ".join(statement.split()))

    event.listen(Engine, "before_cursor_execute", _add)
    try:
        yield seen
    finally:
        event.remove(Engine, "before_cursor_execute", _add)


@_KINDS
async def test_with_the_flag_off_no_statement_changes(
    db, monkeypatch, provider, kind,
):
    """(9) The same run three times: the flag is empty, it names another org,
    and it names this one. The first two are equal, and they name no note. The
    third one adds the statements of the notes only, and it changes no other."""
    async def _run(value: str) -> list[str]:
        w = _world(db, monkeypatch, kind)
        _flag(monkeypatch, value)
        pid = w.arrive("Tips")
        async with _as_member(db, db.org_b):
            await w.sync()
            with _statements() as seen:
                await w.rule(pid, "Newsletter")
                await _patch(w, pid, remove_labels=["Tips"], add_labels=["FYI"])
                await w.sync()
                await _undo(db, w, pid)
                await w.sync()
        return seen

    off, other, on = await _run(""), await _run(db.org_a), await _run(db.org_b)
    assert other == off
    assert not [s for s in off if _TABLE in s]
    notes = [s for s in on if _TABLE in s]
    # The notes of the rule, the PATCH and the Undo, then two syncs that read
    # and end them.
    assert [s.split()[0] for s in notes] == [
        "INSERT", "INSERT", "SELECT", "DELETE", "INSERT", "SELECT", "DELETE"]
    tail = [s for s in on if _TABLE not in s]
    extra = _minus(tail, off)
    assert _minus(off, tail) == []
    # One savepoint for each of the three notes, and one short block for each
    # of the two syncs.
    assert sorted(s.split()[0] for s in extra) == [
        *["RELEASE"] * 3, *["SAVEPOINT"] * 3, *["SELECT"] * 2], extra
    assert sum("set_config" in s for s in extra) == 2


def _minus(a: list[str], b: list[str]) -> list[str]:
    left = list(b)
    return [s for s in a if not (s in left and (left.remove(s) or True))]


# ── The tenant (criterion 10) ────────────────────────────────────────────────

async def test_no_other_org_reaches_a_note(db, monkeypatch, provider):
    """(10) Org A cannot read, end, write or change a note of org B, also with
    the ids of org B in its hand."""
    from gateway.routes.email.automation import own_labels
    from gateway.routes.email.core import _tenant_session
    from sqlalchemy.exc import DBAPIError

    w = _world(db, monkeypatch, "gmail")
    pid = w.arrive()
    async with _as_member(db, db.org_b):
        await w.sync()
        await w.rule(pid, "Newsletter")
    mid = w.mid(pid)
    before = _sql(db, f"SELECT * FROM {_TABLE}")
    assert [str(r.organization_id) for r in before] == [db.org_b]
    _flag(monkeypatch, "*")
    message = SimpleNamespace(
        provider_message_id=pid, categories=["Newsletter"],
        label_moves=({"newsletter"}, set()))
    async with _as_member(db, db.org_a):
        await own_labels.settle(w.box, [(message, [])], datetime.now(UTC))
        assert message.label_moves == ({"newsletter"}, set()), "nothing judged"
        async with _tenant_session() as s:
            await own_labels.note(s, mid, added=["Tips"])
            assert (await s.execute(text(
                f"SELECT count(*) FROM {_TABLE}"))).scalar_one() == 0
            for change in (f"DELETE FROM {_TABLE}",
                           f"UPDATE {_TABLE} SET label = 'x'"):
                assert (await s.execute(text(change))).rowcount == 0
        with pytest.raises(DBAPIError, match="row-level security"):
            async with _tenant_session() as s:
                await s.execute(text(
                    f"INSERT INTO {_TABLE} (organization_id, account_id, "
                    "message_id, label, removed) VALUES (CAST(:o AS uuid), "
                    "CAST(:a AS uuid), CAST(:m AS uuid), 'x', true)"),
                    {"o": db.org_b, "a": w.box, "m": mid})
    assert _sql(db, f"SELECT * FROM {_TABLE}") == before


@pytest.mark.parametrize("what", ["email_messages", "email_accounts"])
async def test_the_delete_of_a_mail_or_a_mailbox_takes_its_notes(
    db, monkeypatch, provider, what,
):
    """(10) The app role deletes, as the sync and a disconnect do."""
    w = _world(db, monkeypatch, "gmail")
    pid = w.arrive()
    async with _as_member(db, db.org_b):
        await w.sync()
        await w.rule(pid, "Newsletter")
        assert w.notes() == {("newsletter", False)}
        async with _session(db) as s:
            await s.execute(text(f"DELETE FROM {what} WHERE id = CAST(:i AS uuid)"),
                            {"i": w.box if what == "email_accounts" else w.mid(pid)})
    assert w.notes() == set()


# ── A fault (criterion 11) ───────────────────────────────────────────────────

@_KINDS
async def test_a_fault_of_the_note_table_stops_nothing(
    db, monkeypatch, provider, kind,
):
    """(11) The table is gone. Each label write and each sync goes on, and the
    learner learns from the member as before."""
    w = _world(db, monkeypatch, kind)
    pid, mine = w.arrive(), w.arrive("Newsletter", sender="tips@example.com")
    _sql(db, f"ALTER TABLE {_TABLE} RENAME TO {_TABLE}_away")
    try:
        async with _as_member(db, db.org_b):
            await w.sync()
            await w.rule(pid, "Newsletter")
            assert w.stored(pid) == {"Newsletter"}
            await _patch(w, pid, add_labels=["Tips"])
            assert w.stored(pid) == {"Newsletter", "Tips"}
            await _undo(db, w, pid)
            assert w.stored(pid) == {"Tips"}
            w.member(mine, remove=["Newsletter"])
            await w.sync()
            assert w.patterns() == {("LABEL_REMOVED", "tips@example.com", True)}
        assert w.stored(pid) == {"Tips"}
    finally:
        _sql(db, f"ALTER TABLE {_TABLE}_away RENAME TO {_TABLE}")


# ── The locks ────────────────────────────────────────────────────────────────

async def test_the_learner_waits_for_no_writer(db, monkeypatch, provider):
    """A writer holds the note, and it has not committed. The learner reads the
    committed note, judges it, and leaves the row to the writer. The new time
    of the writer stays."""
    from gateway.routes.email.automation import actions, own_labels

    w = _world(db, monkeypatch, "gmail")
    pid = w.arrive()
    async with _as_member(db, db.org_b):
        await w.sync()
        await w.rule(pid, "Newsletter")
        message = SimpleNamespace(
            provider_message_id=pid, categories=["Newsletter"],
            label_moves=({"newsletter"}, set()))
        async with _session(db) as s:
            await actions.mirror_label(s, w.mid(pid), "Newsletter")
            await asyncio.wait_for(
                own_labels.settle(w.box, [(message, [])], None), 5)
        assert message.label_moves == (set(), set())
        assert w.notes() == {("newsletter", False)}
        await own_labels.settle(w.box, [(message, [])], None)
        assert w.notes() == set()


async def test_a_change_between_the_read_and_the_end_keeps_its_note(
    db, monkeypatch, provider,
):
    """The learner read the note. Metorite then changes the label again, and
    that commits before the DELETE. The new change has no read yet, so its note
    stays."""
    from gateway.routes.email.automation import actions, own_labels

    w = _world(db, monkeypatch, "gmail")
    pid = w.arrive()
    tenant_session = own_labels._tenant_session

    class _Late:
        def __init__(self, s: Any) -> None:
            self._s = s

        async def execute(self, statement: Any, params: Any) -> Any:
            if statement is own_labels._END:
                async with _session(db) as other:
                    await actions.mirror_label(other, w.mid(pid), "Newsletter")
            return await self._s.execute(statement, params)

    @asynccontextmanager
    async def _with_a_late_writer():
        async with tenant_session() as s:
            yield _Late(s)

    async with _as_member(db, db.org_b):
        await w.sync()
        await w.rule(pid, "Newsletter")
        message = SimpleNamespace(
            provider_message_id=pid, categories=["Newsletter"],
            label_moves=({"newsletter"}, set()))
        with monkeypatch.context() as m:
            m.setattr(own_labels, "_tenant_session", _with_a_late_writer)
            await own_labels.settle(w.box, [(message, [])], None)
        assert w.notes() == {("newsletter", False)}


@pytest.mark.parametrize("on", [False, True])
async def test_the_writers_and_the_learner_never_deadlock(
    db, monkeypatch, provider, on,
):
    """The writers of a label take the status row, a pattern and the message
    row in their own orders. Syncs store and learn the same mails in the other
    order at the same time. The database counts no deadlock, as with the flag
    off, and no writer fails."""
    from gateway.routes.email.automation import actions, own_labels
    from gateway.routes.email.automation.rules import _upsert_rule_pattern

    w = _world(db, monkeypatch, "gmail", on=on)
    dice = random.Random(6680)
    pids = [w.arrive() for _ in range(12)]
    async with _as_member(db, db.org_b):
        await w.sync()
        mids = {p: w.mid(p) for p in pids}
        for pid, mid in mids.items():
            _sql(db, "INSERT INTO email_thread_status (account_id, thread_id, "
                     "status, last_message_id, organization_id) VALUES "
                     "(CAST(:a AS uuid), :t, 'FYI', CAST(:m AS uuid), "
                     "CAST(:o AS uuid))", a=w.box, t=pid, m=mid, o=db.org_b)

        async def _writer(order: list[str], first: str) -> None:
            for pid in order:
                async with _session(db) as s:
                    if first == "pattern":  # a Fix teaches before the label
                        # One direction: two opposite patterns deadlock by
                        # themselves, with the flag off too.
                        await _upsert_rule_pattern(
                            s, w.box, w.rule_id, _SENDER, False, "FIX",
                            "r", None, None, pattern_type="FROM")
                    elif first == "status":
                        await s.execute(text(
                            "UPDATE email_thread_status SET reason = 'r' WHERE "
                            "account_id = CAST(:a AS uuid) AND thread_id = :t"),
                            {"a": w.box, "t": pid})
                    await actions.mirror_label(s, mids[pid], "Newsletter")
                    await actions.mirror_label(s, mids[pid], "Tips")
                    await asyncio.sleep(0)
                    await actions.mirror_removal(
                        s, mids[pid], ["Tips", "Newsletter"])

        async def _learner(order: list[str]) -> None:
            for n in range(6):
                changes = [(SimpleNamespace(
                    provider_message_id=p, thread_id=None,
                    from_address=SimpleNamespace(email=_SENDER),
                    categories=["Newsletter"] if n % 2 else [],
                    label_moves=({"newsletter"}, set())),
                    [] if n % 2 else ["Newsletter"]) for p in order]
                async with _session(db) as s:  # the store of a sync, one block
                    for p in sorted(order):
                        await s.execute(text(
                            "UPDATE email_messages SET updated_at = now() "
                            "WHERE id = CAST(:m AS uuid)"), {"m": mids[p]})
                await own_labels.settle(w.box, changes, datetime.now(UTC))
                async with _session(db) as s:
                    await _upsert_rule_pattern(
                        s, w.box, w.rule_id, _SENDER, False, "LABEL_ADDED",
                        "r", None, None, pattern_type="FROM")

        def _shuffled() -> list[str]:
            return dice.sample(pids, len(pids))

        before = _deadlocks(db)
        await asyncio.wait_for(asyncio.gather(
            *(_writer(_shuffled(), first)
              for first in ("pattern", "status", "none", "pattern")),
            _learner(_shuffled()), _learner(_shuffled())), 120)
    assert _deadlocks(db) == before
    assert not on or w.notes() <= {
        (name, removed) for name in ("newsletter", "tips")
        for removed in (False, True)}


def _an_open_act_again(db, tid: str) -> None:
    """The sweep takes the thread: its act is open, and 21 minutes old."""
    for row in _sql(db, "SELECT id FROM email_messages WHERE thread_id = :t",
                    t=tid):  # one lock at a time, so this test is in no cycle
        _sql(db, "UPDATE email_messages SET created_at = received_at "
                 "WHERE id = :i", i=row.id)
    _sql(db, "UPDATE email_thread_status SET labels_before = '{Newsletter}', "
             "labels_tried_at = NULL, "
             "classified_at = now() - interval '21 minutes', "
             "labels_pushed_at = now() - interval '21 minutes' "
             "WHERE thread_id = :t", t=tid)


def _busy_jobs(db, w: Any, tids: list[str], small: list[str],
               ran: dict[str, int]) -> list[Any]:
    """The jobs of the stress run. *ran* counts what each one did.

    Two of the writers wait for the rows of a thread one by one, and a sync
    takes them in another order. Those can deadlock with no note too. So they
    run on the threads of one mail, *small*."""
    from gateway.routes.email.automation import (
        label_sweep,
        mark_done,
        replyzero,
        runner,
    )

    dice = random.Random(6680)

    async def _syncs() -> None:
        for pid in dice.sample(w.pids, len(w.pids)):
            w.member(pid, remove=["Newsletter"])
            w.member(pid, add=["Newsletter"])
            await w.sync()
            ran["sync"] += 1

    async def _rules() -> None:
        for pid in dice.sample(w.pids, len(w.pids)):
            await runner.run_rules_on_message(runner.RuleRunMessageRequest(
                account_id=w.box, message_id=w.mid(pid), is_test=False),
                user=w.user)
            ran["rule"] += 1

    async def _sweeper() -> None:
        for _ in range(8):
            for tid in dice.sample(tids, len(tids)):
                # In a thread: a job of this loop can hold the row.
                await asyncio.to_thread(_an_open_act_again, db, tid)
                ran["sweep"] += await label_sweep.push_again(w.box)

    async def _each(name: str, act: Any, on: list[str]) -> None:
        for _ in range(3):
            for tid in dice.sample(on, len(on)):
                await act(tid)
                ran[name] += 1

    async def _fix_it(tid: str) -> None:
        got = await replyzero.apply_thread_status_correction(
            w.box, tid, dice.choice(["REPLY", "FYI"]))
        assert got["ok"], got

    async def _done_it(tid: str) -> None:
        await _resolve(db, w.box, tid)

    async def _hold_it(tid: str) -> None:
        await _resolve(db, w.box, tid)
        await mark_done.recheck_in_own_block(w.server.provider(), w.box, [tid])

    async def _old_job(tid: str) -> None:
        await replyzero._reconcile_labels_bg(w.box, tid, "FYI")

    return [_syncs(), _rules(), _sweeper(), _each("fix", _fix_it, tids),
            _each("done", _done_it, tids), _each("hold", _hold_it, small),
            _each("old_job", _old_job, small)]


@pytest.mark.parametrize("on", [False, True])
async def test_the_status_writers_never_deadlock(db, monkeypatch, provider, on):
    """(16) Four threads of three mails, and three of one mail. A sync, a rules
    job, the sweep and each kind of status writer run on them at the same time,
    in random orders. All of it is the real code. The database counts no
    deadlock, and nobody logs a fault of a note."""
    import structlog
    from acb_common import get_settings

    w = _status_world(db, monkeypatch, "gmail", "converge", on=on)
    monkeypatch.setattr(get_settings(), _DONE_FLAG, db.org_b)
    tids = []
    for _ in range(4):
        pids = [w.arrive("Newsletter") for _ in range(3)]
        tids.append(_tid(pids[0]))
        for pid in pids:
            w.server.mails[pid] = (tids[-1], *w.server.mails[pid][1:])
    small = [_tid(w.arrive("Newsletter")) for _ in range(3)]
    ran = dict.fromkeys(
        ("sync", "rule", "sweep", "fix", "done", "hold", "old_job"), 0)
    async with _as_member(db, db.org_b):
        await w.sync()
        before = _deadlocks(db)
        with structlog.testing.capture_logs() as logs:
            await asyncio.wait_for(
                asyncio.gather(*_busy_jobs(db, w, tids, small, ran)), 240)
    assert _deadlocks(db) == before
    assert min(ran.values()) > 0, ran
    assert not [e for e in logs if e["event"].startswith("email.own_label")
                or "eadlock" in str(e)]
    if not on:
        assert w.notes() == set()


def test_the_table_is_tenant_scoped_and_locks_no_mailbox(db):
    """(10) FORCE RLS, and one foreign key to the mail and one to the org. A
    key to the mailbox would lock its row under the row of the mail."""
    assert [tuple(r) for r in _sql(db, (
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
        "WHERE oid = to_regclass(:t)"), t=_TABLE)] == [(True, True)]
    assert {r[0] for r in _sql(db, (
        "SELECT confrelid::regclass::text FROM pg_constraint "
        "WHERE conrelid = to_regclass(:t) AND contype = 'f'"), t=_TABLE)} == {
        "email_messages", "organization"}
