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
    _SENDER,
    _deadlocks,
    _label_run,
    _live_world,
    _pin_now,
    _rule,
    _session,
    _user,
    app_engine,
    db,
    promoted,
    provider,
)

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
    server. The name is in lower case, and a second change sets a new time."""
    from gateway.routes.email.automation import actions

    w = _world(db, monkeypatch, "gmail")
    pid = w.arrive()
    async with _as_member(db, db.org_b):
        await w.sync()
        mid = w.mid(pid)
        async with _session(db) as s:
            for name in ("Needs Reply", "Follow-up", " done "):
                await actions.mirror_label(s, mid, name)
            await actions.apply_label(s, None, mid, pid, "Newsletter")
            await actions.remove_label(s, None, mid, pid, "Newsletter")
        assert w.notes() == set()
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
