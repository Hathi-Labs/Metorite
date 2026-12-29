"""Mark done sticks, on a real database (task 3995, R8).

Spec: ``email_app_master_plan.md`` §6.6. A member marks a thread done. No
automated writer may move it back to Needs Reply, Awaiting Reply or Follow-up
until a new inbound message arrives.

Against a REAL Postgres, under FORCE RLS, as the non-privileged app role. With
no ``TENANT_LADDER_DATABASE_URL`` the suite skips, and a skip is not a pass.
Only the provider and the model are fakes.

Mutations this file catches (R7):

* ``mark_done.upsert_expressions`` returns the plain expressions ->
  ``test_an_automated_write_keeps_a_held_thread``;
* ``mark_done.held_threads`` returns nothing -> the label, rules, resolver and
  sync tests;
* the held ``ORDER BY`` differs from the backfill's ->
  ``test_the_backfill_does_not_select_a_done_thread_again``;
* ``mark_done.recheck_after_io`` does nothing ->
  ``test_a_hold_that_begins_during_a_rule_apply_ends_done``;
* ``followups`` asks the hold once, before its rows ->
  ``test_a_mark_done_during_the_follow_up_scan_stays_done``;
* ``mark_done.heal_held`` does nothing ->
  ``test_the_sweep_heals_a_label_that_came_with_no_delta``;
* ``mark_done.converge`` sends once and does not read the labels again ->
  ``test_an_older_done_job_does_not_undo_a_move_back``;
* ``owned_sql`` leaves out a recent move back ->
  ``test_a_sync_before_the_job_of_a_move_back_keeps_the_move_back``;
* the move back writes with no hold in its WHERE ->
  ``test_a_move_back_after_new_mail_changes_nothing``;
* ``from_other_sql`` reads the folder only ->
  ``test_the_members_own_mail_in_any_folder_keeps_the_hold``;
* the anchor counts mail that waits for its rules ->
  ``test_inbound_mail_that_waits_for_its_rules_ends_the_hold``;
* ``approve_execution`` or ``retry_failed_executions`` skips the ask ->
  ``test_approve_and_repair_run_no_rule_in_a_held_thread``;
* the reconcile puts a label on a draft ->
  ``test_mark_done_sets_the_status_and_the_labels_in_one_call``;
* the request waits for a message row, or a writer holds the status row or a
  message row across its I/O (F1, F2) ->
  ``test_a_click_during_the_follow_up_scan_never_waits_and_stays_done`` and
  ``test_a_click_during_the_rules_job_never_waits_and_stays_done``. Each
  asserts that the database counted no deadlock;
* a label job sends a diff and stops when another write owns the row (F3) ->
  ``test_a_later_write_of_the_member_beats_an_older_done_job``;
* the move back ignores a reply of the member (F4) ->
  ``test_a_move_back_after_the_members_own_reply_changes_nothing``;
* the approval or the repair skips its ask after the I/O (F5) ->
  ``test_a_hold_that_begins_during_an_approval_or_a_repair_ends_done``;
* an automated write on a held row re-arms the reminder (F6) ->
  ``test_an_automated_write_on_a_held_row_keeps_the_reminder``;
* the sweep stops at a refused or raising authenticate, or tries it once for
  each thread (fix round 5, F1) ->
  ``test_the_sweep_repairs_each_thread_when_the_provider_fails``;
* the learner's write replaces a row that the member wrote after the learner
  read it (fix round 5, F2) ->
  ``test_a_member_write_during_a_correction_beats_the_learner``. A guard
  that refuses each changed row ->
  ``test_new_inbound_mail_during_a_correction_lets_the_learner_work``;
* ``scheduler._write_kept`` gives the learner a mail whose categories are not
  authoritative (task 6635) ->
  ``test_an_imap_mail_that_is_read_again_teaches_nothing`` and
  ``test_a_gmail_read_with_no_label_list_teaches_nothing``. The same test
  turned around -> ``test_an_honest_label_list_still_teaches``.

Section 9, a read that is older than the push (task 6501):

* the verdict ignores ``labels_before`` ->
  ``test_a_third_label_inside_the_sync_wins``. It ignores the end of the push
  -> ``test_a_later_change_in_the_mail_client_beats_the_fix``. It ignores the
  start of the sync, or the scheduler does not send it ->
  ``test_a_sync_that_read_before_the_fix_keeps_the_fix``. It wants an end that
  is set -> ``test_a_sync_after_a_push_that_never_came_keeps_the_fix``;
* the mark ignores the stamp ->
  ``test_the_late_push_of_an_older_act_marks_nothing``. It ignores a label
  that did not leave, or a job does not count a refusal ->
  ``test_a_partial_push_is_not_whole``;
* a new act drops the labels of an open one, or keeps its own label ->
  ``test_two_acts_inside_one_push``. It reads the labels before it holds the
  status row -> ``test_an_act_that_waits_reads_the_labels_of_the_other_writer``;
* the columns count after a later status write ->
  ``test_columns_of_an_earlier_on_time_judge_nothing_later``;
* an act writes the columns in a second UPDATE ->
  ``test_an_act_waits_for_no_new_row``;
* the verdict, an act, or a mark runs with the flag off ->
  ``test_with_the_flag_off_again_an_open_act_judges_nothing`` and
  ``test_with_the_flag_off_an_act_sends_nothing_new``. The flag fails open ->
  ``test_the_flag_fails_closed``;
* the repair ignores a newer write ->
  ``test_the_repair_of_an_older_act_changes_no_label``. The repair or the act
  drops "Follow-up" ->
  ``test_a_stale_label_keeps_the_follow_up_of_a_move_back``;
* the proof ignores a label that a message still wears ->
  ``test_a_label_that_a_message_still_wears_is_not_gone``.

Section 10, the open cases of task 6501. Each test there names the point of
part 2a that it guards, and it is red without that code.

Section 11, the sweep that sends a refused label again (part 2b). The mark of
each test is in its first line.

Section 13, the sweep beside other work on the thread (task 6797): a rule in
work, "Process past emails", and a mail server that stops in the middle.

Section 15, a job that writes a status over an open act (task 6905). Mutations:

* ``stale_labels.carry_sql`` carries a kept Done only, or ``replyzero`` calls it
  for ``preserve_done`` only -> ``test_a_reply_after_a_refused_fix_stands``;
* ``label_settle.push_carried`` does nothing -> the same test, and
  ``test_a_label_by_hand_after_the_reply_is_learned``. It skips the test of the
  time of the act -> ``test_a_job_leaves_the_act_that_came_after_it`` and
  ``test_a_job_with_no_open_act_reads_no_label_at_the_server``. It skips the test
  of the label ->
  ``test_a_job_that_keeps_a_done_leaves_the_repair_to_the_sweep``;
* ``act_time_sql`` counts for a Done only ->
  ``test_a_label_by_hand_while_the_server_refuses_the_job``;
* ``_new_status_over`` is False ->
  ``test_a_newsletter_of_a_rule_stays_when_a_status_carries_an_act``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_mark_done_r8.py -v -rs
"""
# ruff: noqa: F811 -- `db` is a fixture that an import brings in.
from __future__ import annotations

import asyncio
import json
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_email_keep_separate import _account, _address, _as_member
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_read_tool_paging_r8 import (  # noqa: F401
    ME,
    _direct,
    _user,
    db,
)

pytestmark = _DB_GATE

THEM = "buyer@acme.example"
#: The test's 'now'. A fixture pins it when the test starts, never at import:
#: CI runs a file up to 30 minutes after import (the clock-flake fence,
#: #951). The code under test reads SQL now() and has no _now() seam, so a
#: fixed instant cannot work. A pin at run time keeps the import gap out.
NOW: datetime


@pytest.fixture(autouse=True)
def _pin_now() -> None:
    global NOW
    NOW = datetime.now(UTC)


# ── seeding and reading ──────────────────────────────────────────────────────

def _flag(monkeypatch, value: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "email_mark_done_orgs", value)


class _Provider:
    """A provider that authenticates, records each label call, and keeps the
    labels of each message (``remote``), as a mail server does.

    ``pause`` is an optional ``(test, entered, release)``: the first call for
    which ``test(pmid, add, remove)`` is true sets ``entered`` and waits for
    ``release`` before it lands. ``drafts`` records each nudge draft.
    """

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = []
        self.remote: dict[str, set[str]] = {}
        self.pause: tuple[Any, asyncio.Event, asyncio.Event] | None = None
        self.drafts: list[str | None] = []

    async def authenticate(self) -> bool:
        return True

    def credentials_dirty(self) -> bool:
        return False

    async def set_labels(self, pmid, add=None, remove=None) -> None:
        if self.pause and self.pause[0](pmid, add or [], remove or []):
            _test, entered, release = self.pause
            self.pause = None
            entered.set()
            await release.wait()
        self.calls.append((pmid, tuple(add or ()), tuple(remove or ())))
        labels = self.remote.setdefault(pmid, set())
        labels |= set(add or ())
        labels -= set(remove or ())

    async def create_draft(self, **kw) -> None:
        self.drafts.append(kw.get("thread_id"))


@pytest.fixture
def provider(monkeypatch) -> _Provider:
    from acb_llm import key_store
    from gateway.routes.email import core
    from gateway.routes.email.automation import followups, mark_done, replyzero, runner

    fake = _Provider()
    store = SimpleNamespace(decrypt=lambda raw: json.dumps({}),
                            encrypt=lambda raw: raw)
    monkeypatch.setattr(key_store, "get_key_store", lambda: store)
    for mod in (core, followups, mark_done, replyzero, runner):
        monkeypatch.setattr(mod, "_instantiate_provider",
                            lambda *_a, **_kw: fake)
    return fake


def _mail(db, box: str, thread: str, *, days_ago: float | None,
          folder: str = "inbox", categories: list[str] | None = None,
          sender: str = THEM, org: str | None = None) -> str:
    """One message. Sent mail and drafts come from the address of the mailbox,
    as the provider stores them."""
    mine = folder.lower() in ("sent", "drafts")
    me = _address(db.admin_engine, box)
    with db.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, "
            "thread_id, folder, from_address, to_addresses, subject, body_text, "
            "received_at, categories, organization_id) VALUES "
            "(CAST(:a AS uuid), :p, :t, :f, CAST(:frm AS jsonb), "
            "CAST(:to AS jsonb), 's', 'b', :r, CAST(:c AS text[]), "
            "CAST(:o AS uuid)) RETURNING id"),
            {"a": box, "p": f"pm-{uuid.uuid4().hex[:10]}", "t": thread,
             "f": folder,
             "frm": json.dumps({"email": me if mine else sender}),
             "to": json.dumps([{"email": sender if mine else me}]),
             "r": None if days_ago is None else NOW - timedelta(days=days_ago),
             "c": categories or [], "o": org or db.org_b}).scalar_one())


def _status_row(db, box: str, thread: str, status: str, msg: str,
                *, reason: str, days_ago: float = 5) -> None:
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_thread_status (account_id, thread_id, status, "
            "last_message_id, last_message_at, reason, classified_at, "
            "organization_id) VALUES (CAST(:a AS uuid), :t, :s, "
            "CAST(:m AS uuid), :at, :r, :at, CAST(:o AS uuid))"),
            {"a": box, "t": thread, "s": status, "m": msg, "r": reason,
             "at": NOW - timedelta(days=days_ago), "o": db.org_b})


def _row(db, box: str, thread: str) -> Any:
    with db.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT status, reason, last_message_id::text AS mid, "
            "last_message_at, classified_at FROM email_thread_status "
            "WHERE account_id = CAST(:a AS uuid) AND thread_id = :t"),
            {"a": box, "t": thread}).one_or_none()


def _labels(db, message_id: str) -> set[str]:
    with db.admin_engine.connect() as c:
        return set(c.execute(text(
            "SELECT categories FROM email_messages WHERE id = CAST(:m AS uuid)"),
            {"m": message_id}).scalar_one() or [])


def _set_labels(db, message_id: str, labels: list[str]) -> None:
    with db.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE email_messages SET categories = CAST(:c AS text[]) "
            "WHERE id = CAST(:m AS uuid)"), {"m": message_id, "c": labels})


def _message(db, message_id: str) -> Any:
    with db.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT * FROM email_messages WHERE id = CAST(:m AS uuid)"),
            {"m": message_id}).one()


def _follow_up_thread(db, box: str) -> tuple[str, str, str, str, str]:
    """The owner's case: an Awaiting thread in the Follow-up list.

    Returns ``(thread, first inbound, sent, undated draft, nudge draft)``. The
    status is a guess (``· auto``) of long ago, and it names the oldest
    message, so the backfill selects the thread. The nudge draft of the
    follow-up scan is the newest dated message (D3): no label of the
    conversation may land on it.
    """
    thread = f"fu-{uuid.uuid4().hex[:8]}"
    first = _mail(db, box, thread, days_ago=9, categories=["Newsletter"])
    sent = _mail(db, box, thread, days_ago=6, folder="sent",
                 categories=["Awaiting Reply", "Follow-up"])
    undated = _mail(db, box, thread, days_ago=None, folder="drafts")
    _status_row(db, box, thread, "AWAITING", first,
                reason="Backfill — AWAITING_REPLY · auto", days_ago=6)
    nudge = _mail(db, box, thread, days_ago=1, folder="drafts")
    return thread, first, sent, undated, nudge


def _pmid(db, message_id: str) -> str:
    return _message(db, message_id).provider_message_id


def _seed_remote(db, provider: _Provider, *message_ids: str) -> None:
    """The mail server holds the labels of the mirror."""
    for m in message_ids:
        provider.remote[_pmid(db, m)] = set(_labels(db, m))


_CONVERSATION = {"Needs Reply", "Awaiting Reply", "Done", "FYI", "Follow-up"}


def _remote_matches_mirror(db, provider: _Provider, *message_ids: str) -> None:
    for m in message_ids:
        remote = provider.remote.get(_pmid(db, m), set()) & _CONVERSATION
        assert remote == _labels(db, m) & _CONVERSATION, m


def _rule(db, box: str, name: str, label: str, system_type: str | None) -> str:
    """A rule with one LABEL action. The label learner reads such rules."""
    with db.admin_engine.begin() as c:
        rid = str(c.execute(text(
            "INSERT INTO email_rules (account_id, name, system_type, enabled, "
            "organization_id) VALUES (CAST(:a AS uuid), :n, :s, true, "
            "CAST(:o AS uuid)) RETURNING id"),
            {"a": box, "n": name, "s": system_type, "o": db.org_b}).scalar_one())
        c.execute(text(
            "INSERT INTO email_actions (rule_id, type, label, organization_id) "
            "VALUES (CAST(:r AS uuid), 'LABEL', :l, CAST(:o AS uuid))"),
            {"r": rid, "l": label, "o": db.org_b})
    return rid


def _follow_up_settings(db, box: str, *, auto_draft: bool) -> None:
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_assistant_settings (account_id, "
            "follow_up_awaiting_days, follow_up_needs_reply_days, "
            "follow_up_auto_draft, organization_id) VALUES "
            "(CAST(:a AS uuid), 1, 1, :d, CAST(:o AS uuid))"),
            {"a": box, "o": db.org_b, "d": auto_draft})


async def _learn(db, box: str, deltas: dict[str, tuple[list[str], list[str]]]) -> None:
    """The label learner of a sync over ``{message: (old, new)}``."""
    from gateway.routes.email.transport import sync

    changes = [(SimpleNamespace(thread_id=_message(db, m).thread_id,
                                categories=new, from_address=None, id=m), old)
               for m, (old, new) in deltas.items()]
    async with _as_member(db, db.org_b):
        await sync.learn_from_label_change_events(box, changes)


async def _sync_stores_the_remote(db, box: str, provider: _Provider,
                                  *message_ids: str) -> None:
    """A sync: it stores the labels of the mail server in the mirror, then
    runs the label learner over the change, as the scheduler does."""
    deltas = {}
    for m in message_ids:
        new = sorted(provider.remote.get(_pmid(db, m), set()))
        deltas[m] = (sorted(_labels(db, m)), new)
        _set_labels(db, m, new)
    await _learn(db, box, deltas)


# ── the calls ────────────────────────────────────────────────────────────────

@asynccontextmanager
async def _session(db):
    from gateway.routes.email.core import _tenant_session

    async with _as_member(db, db.org_b), _tenant_session() as s:
        yield s


async def _resolve(db, box: str, thread: str, *, org: str | None = None,
                   run_jobs: bool = True, **body: Any):
    from fastapi import BackgroundTasks
    from gateway.routes.email.automation import replyzero

    jobs = BackgroundTasks()
    async with _as_member(db, org or db.org_b):
        got = await replyzero.resolve_thread(
            replyzero.ThreadResolveRequest(
                account_id=box, thread_id=thread, **body),
            jobs, user=_user(org or db.org_b, "feature:email"))
        if run_jobs:
            await jobs()
    return got, jobs


async def _project(db, box: str, message_id: str, status_key: str | None):
    """The runner's tail for one message: project, then reconcile the labels."""
    from gateway.routes.email.automation import replyzero

    matches = [] if status_key is None else [
        {"rule": {"system_type": status_key, "name": status_key}, "reason": "ai"}]
    message = _message(db, message_id)
    async with _session(db) as s:
        label = await replyzero.project_reply_status_from_matches(
            s, box, message, matches)
        if label:
            await replyzero._reconcile_thread_labels(
                s, None, box, message.thread_id, label)
    return label


async def _backlog(db, box: str) -> int:
    from gateway.routes.email.automation import replyzero

    async with _session(db) as s:
        return await replyzero._count_reply_zero_backlog(s, box)


_OPEN = {"Needs Reply", "Awaiting Reply", "Follow-up"}


def _all(db, *message_ids: str) -> set[str]:
    """The labels of each of *message_ids*, together."""
    return set().union(*(_labels(db, m) for m in message_ids))


# ── 1. Mark done ─────────────────────────────────────────────────────────────

async def test_mark_done_sets_the_status_and_the_labels_in_one_call(
    db, monkeypatch, provider,
):
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, first, sent, undated, nudge = _follow_up_thread(db, box)

    got, _ = await _resolve(db, box, thread, run_jobs=False)

    assert got == {"ok": True, "thread_id": thread, "done": True,
                   "previous": {"status": "AWAITING", "follow_up": True}}
    row = _row(db, box, thread)
    assert (row.status, row.reason) == ("DONE", "Marked done by you")
    # The anchor is the newest dated message, here the member's nudge draft.
    assert row.last_message_at == _message(db, nudge).received_at
    # The mirror is right before any background job runs.
    assert not _all(db, first, sent, undated, nudge) & _OPEN
    # "Done" goes on the latest inbound message. A draft is no inbound mail,
    # and the list shows no label on it (D3).
    assert "Done" in _labels(db, first)
    assert not _all(db, undated, nudge)
    assert provider.calls == []


async def test_the_provider_hears_the_removals_after_the_request(
    db, monkeypatch, provider,
):
    """The label job makes the mail server show the committed local labels,
    one whole set for each message that is not a draft."""
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, first, sent, undated, nudge = _follow_up_thread(db, box)
    _seed_remote(db, provider, first, sent, undated, nudge)

    await _resolve(db, box, thread)

    assert provider.remote[_pmid(db, sent)] & _CONVERSATION == set()
    assert provider.remote[_pmid(db, first)] & _CONVERSATION == {"Done"}
    _remote_matches_mirror(db, provider, first, sent, undated, nudge)
    # No label call reaches a draft (D3).
    drafts = {_pmid(db, undated), _pmid(db, nudge)}
    assert not [c for c in provider.calls if c[0] in drafts]


async def test_an_older_done_job_does_not_undo_a_move_back(
    db, monkeypatch, provider,
):
    """(D2a) The label job of Done is inside its first provider call when the
    member moves the thread back. The job finds a newer generation, and the
    mail server ends with the labels of the move back. The next sync keeps
    the move back."""
    from gateway.routes.email.automation import mark_done

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    _rule(db, box, "Done", "Done", "DONE")
    thread, first, sent, undated, nudge = _follow_up_thread(db, box)
    everything = (first, sent, undated, nudge)
    _seed_remote(db, provider, *everything)
    entered, release = asyncio.Event(), asyncio.Event()
    provider.pause = (lambda *_a: True, entered, release)
    done, done_jobs = await _resolve(db, box, thread, run_jobs=False)

    async with _as_member(db, db.org_b):
        job = asyncio.create_task(done_jobs())
        await asyncio.wait_for(entered.wait(), 30)
        await asyncio.wait_for(_resolve(
            db, box, thread, done=False, restore=done["previous"]), 30)
        release.set()
        await asyncio.wait_for(job, 30)

    row = _row(db, box, thread)
    assert (row.status, row.reason) == (
        "AWAITING", mark_done.RESTORED_FOLLOW_UP_REASON)
    _remote_matches_mirror(db, provider, *everything)
    await _sync_stores_the_remote(db, box, provider, *everything)
    assert _row(db, box, thread).status == "AWAITING"
    assert "Awaiting Reply" in _labels(db, first)
    assert "Follow-up" in _labels(db, sent)
    assert "Done" not in _all(db, *everything)


async def test_a_sync_before_the_job_of_a_move_back_keeps_the_move_back(
    db, monkeypatch, provider,
):
    """(D2b) A sync stores the old labels of the mail server between the
    commit of the move back and its label job. The job still sends the move
    back, and the learner reads the old "Done" as stale."""
    from gateway.routes.email.automation import mark_done

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    _rule(db, box, "Done", "Done", "DONE")
    thread, first, sent, undated, nudge = _follow_up_thread(db, box)
    everything = (first, sent, undated, nudge)
    _seed_remote(db, provider, *everything)
    done, _ = await _resolve(db, box, thread)
    _got, back_jobs = await _resolve(db, box, thread, done=False,
                                     run_jobs=False, restore=done["previous"])
    # The sync stores the labels of the mail server, which still say Done,
    # before the job of the move back runs. Its learner runs after the job.
    moved = {m: sorted(_labels(db, m)) for m in everything}
    stale = {m: sorted(provider.remote.get(_pmid(db, m), set()))
             for m in everything}
    assert "Done" in set().union(*map(set, stale.values()))
    for m in everything:
        _set_labels(db, m, stale[m])
    provider.calls.clear()
    async with _as_member(db, db.org_b):
        await back_jobs()
    assert provider.calls, "the job of the move back sent nothing"
    await _learn(db, box, {m: (moved[m], stale[m]) for m in everything})

    row = _row(db, box, thread)
    assert (row.status, row.reason) == (
        "AWAITING", mark_done.RESTORED_FOLLOW_UP_REASON)
    assert "Awaiting Reply" in _labels(db, first)
    assert "Follow-up" in _labels(db, sent)
    _remote_matches_mirror(db, provider, *everything)


async def test_the_backfill_does_not_select_a_done_thread_again(
    db, monkeypatch, provider,
):
    """(a) A ``· auto`` row with a stale message id, and an undated row that
    the backfill reads as the latest one."""
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, _first, _sent, undated, _nudge = _follow_up_thread(db, box)
    assert await _backlog(db, box) == 1

    await _resolve(db, box, thread)

    assert _row(db, box, thread).mid == undated
    assert await _backlog(db, box) == 0


# ── 2. The hold ──────────────────────────────────────────────────────────────

async def test_an_automated_write_keeps_a_held_thread(
    db, monkeypatch, provider,
):
    """(b) A FYI and then a Needs Reply for OLD mail. The first write must not
    erase the mark that the second one reads."""
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, first, sent, undated, nudge = _follow_up_thread(db, box)
    await _resolve(db, box, thread)
    before = _row(db, box, thread)

    await _project(db, box, first, None)
    label = await _project(db, box, first, "REPLY")

    assert label == "Needs Reply"  # the rule did match
    after = _row(db, box, thread)
    assert (after.status, after.reason, after.last_message_at,
            after.classified_at) == (
        "DONE", "Marked done by you", before.last_message_at,
        before.classified_at)
    assert after.mid == first  # the backfill sees the write
    assert not _all(db, first, sent, undated, nudge) & _OPEN


async def test_the_guarded_writes_of_the_status_keep_a_held_thread(
    db, monkeypatch, provider,
):
    """(d) The outbound recompute and the reply of the member."""
    from gateway.routes.email.automation import replyzero

    async def _says_awaiting(*_a, **_kw):
        return "AWAITING_REPLY", True

    monkeypatch.setattr(replyzero, "_llm_determine_thread_status", _says_awaiting)
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, first, sent, undated, nudge = _follow_up_thread(db, box)
    await _resolve(db, box, thread)
    _mail(db, box, thread, days_ago=0, folder="sent")

    async with _session(db) as s:
        await replyzero.recompute_thread_status(
            s, box, thread, trigger="outbound", acc_email=ME)
    async with _as_member(db, db.org_b):
        await replyzero._mark_thread_replied(box, thread, "My reply", "Re: s")

    row = _row(db, box, thread)
    assert (row.status, row.reason) == ("DONE", "Marked done by you")
    assert not _all(db, first, sent, undated, nudge) & _OPEN
    assert not any(set(add) & _OPEN for _p, add, _rem in provider.calls)


async def test_a_held_thread_asks_no_model_and_runs_no_rule(
    db, monkeypatch, provider,
):
    """The resolver and the apply tail. Process past reaches the tail with no
    resolver, and a re-run falls back to the raw match."""
    from gateway.routes.email.automation import replyzero, runner

    async def _never(*_a, **_kw):
        raise AssertionError("a held thread asks no model")

    monkeypatch.setattr(replyzero, "_llm_determine_thread_status", _never)
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, first, _sent, _undated, _nudge = _follow_up_thread(db, box)
    await _resolve(db, box, thread)
    provider.calls.clear()
    message = _message(db, first)
    reply_rule = {"rule": {"id": None, "name": "Needs Reply",
                           "system_type": "REPLY", "automated": True,
                           "actions": [{"type": "LABEL", "label": "Needs Reply"}]},
                  "reason": "ai", "source": "ai"}

    async with _session(db) as s:
        resolved = await replyzero.resolve_conversation_status_matches(
            s, box, message, [reply_rule], provider=provider)
        assert [m["suppressed"] for m in resolved] == ["held"]
        assert await replyzero.read_job_status(s, box, message) is None
        # The rules job then opens no run, for a rule or for the cold check.
        for got in ([reply_rule], []):
            assert await runner._plan_split(
                s, provider, box, message, {"from": THEM}, got, apply=True,
                cold_blocker="LABEL") is None
        # The raw match, as Process past gives it.
        await runner._apply_matches(
            s, provider, message, {"email": THEM}, {}, [reply_rule],
            apply=True, dry_run=False, about="", forms=runner.SignatureForms("", ""),
            account_user=ME, account_id=box)

    assert provider.calls == []
    assert "Needs Reply" not in _labels(db, first)
    with db.admin_engine.connect() as c:
        logged = c.execute(text(
            "SELECT status, reason FROM email_executed_rules "
            "WHERE account_id = CAST(:a AS uuid)"), {"a": box}).all()
    assert [tuple(r) for r in logged] == [
        ("SKIPPED", "Suppressed: you marked this conversation done.")]


async def test_a_rerun_of_the_rules_on_held_mail_says_that_nothing_ran(
    db, monkeypatch, provider,
):
    """The re-run falls back to the raw match, and its answer is honest."""
    from gateway.routes.email.automation import engine, runner

    async def _picks_needs_reply(*_a, **_kw):
        return {"rule": {"id": None, "name": "Needs Reply", "system_type": "REPLY",
                         "automated": True,
                         "actions": [{"type": "LABEL", "label": "Needs Reply"}]},
                "reason": "ai", "source": "ai"}

    monkeypatch.setattr(runner, "_match_email_to_rule", _picks_needs_reply)
    monkeypatch.setattr(engine, "_match_email_to_rule", _picks_needs_reply)
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, first, *_ = _follow_up_thread(db, box)
    await _resolve(db, box, thread)
    provider.calls.clear()

    async with _as_member(db, db.org_b):
        got = await runner.run_rules_on_message(
            runner.RuleRunMessageRequest(
                account_id=box, message_id=first, is_test=False),
            user=_user(db.org_b, "feature:email"))

    assert (got["matched"], got["applied"], got["reason"]) == (
        True, False, "Suppressed: you marked this conversation done.")
    assert "Needs Reply" not in _labels(db, first)
    assert _row(db, box, thread).status == "DONE"
    assert provider.calls == []


async def test_a_new_inbound_message_ends_the_hold(
    db, monkeypatch, provider,
):
    """(c) A sent mail and a draft do not end it. A new inbound mail does."""
    from gateway.routes.email.automation import mark_done

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, *_ = _follow_up_thread(db, box)
    await _resolve(db, box, thread)
    _mail(db, box, thread, days_ago=-0.01, folder="sent")
    _mail(db, box, thread, days_ago=-0.01, folder="Drafts")
    async with _session(db) as s:
        assert await mark_done.thread_is_held(s, box, thread)

    answer = _mail(db, box, thread, days_ago=-0.02)
    async with _session(db) as s:
        assert not await mark_done.thread_is_held(s, box, thread)
    await _project(db, box, answer, "REPLY")

    row = _row(db, box, thread)
    assert (row.status, row.mid) == ("NEEDS_REPLY", answer)
    assert "Needs Reply" in _labels(db, answer)


async def test_the_follow_up_scan_leaves_a_held_thread(
    db, monkeypatch, provider,
):
    """(d) An Awaiting thread beside it gets its Follow-up label."""
    from gateway.routes.email.automation import followups

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    held, first, sent, undated, nudge = _follow_up_thread(db, box)
    await _resolve(db, box, held)
    waiting = f"w-{uuid.uuid4().hex[:8]}"
    nudged = _mail(db, box, waiting, days_ago=8, folder="sent")
    _status_row(db, box, waiting, "AWAITING", nudged, reason="r", days_ago=8)
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_assistant_settings (account_id, "
            "follow_up_awaiting_days, follow_up_needs_reply_days, "
            "follow_up_auto_draft, organization_id) VALUES "
            "(CAST(:a AS uuid), 1, 1, false, CAST(:o AS uuid))"),
            {"a": box, "o": db.org_b})

    async with _as_member(db, db.org_b):
        got = await followups._maybe_send_follow_up_reminders(box)

    assert got["labeled"] == 1
    assert "Follow-up" in _labels(db, nudged)
    assert not _all(db, first, sent, undated, nudge) & _OPEN


async def test_a_label_that_a_resync_brings_back_goes_again(
    db, monkeypatch, provider,
):
    """(d) The learner's correction and a lone "Follow-up"."""
    from gateway.routes.email.transport import sync

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, _first, sent, _undated, _nudge = _follow_up_thread(db, box)
    await _resolve(db, box, thread)

    # The provider still had the old labels, and the sync stored them.
    for returned in (["Needs Reply", "Follow-up"], ["Follow-up"]):
        provider.calls.clear()
        _set_labels(db, sent, returned)
        change = SimpleNamespace(thread_id=thread, categories=returned,
                                 from_address=None, id=sent)
        async with _as_member(db, db.org_b):
            await sync.learn_from_label_change_events(box, [(change, [])])
        assert not _labels(db, sent) & _OPEN, returned
        removed = {lab for p, _a, rem in provider.calls
                   if p == _pmid(db, sent) for lab in rem}
        assert set(returned) <= removed, returned

    _set_labels(db, sent, ["Needs Reply"])
    async with _as_member(db, db.org_b):
        await sync._apply_label_status_corrections(box, {thread: "REPLY"})
    row = _row(db, box, thread)
    assert (row.status, row.reason) == ("DONE", "Marked done by you")
    assert not _labels(db, sent) & _OPEN


async def test_a_write_of_the_member_still_wins(
    db, monkeypatch, provider,
):
    """The Fix of the member, a reopen and a dismiss each move a held thread."""
    from gateway.routes.email.automation import mark_done, replyzero

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, first, _sent, undated, nudge = _follow_up_thread(db, box)

    await _resolve(db, box, thread)
    async with _as_member(db, db.org_b):
        got = await replyzero.apply_thread_status_correction(box, thread, "REPLY")
    assert got["ok"]
    assert _row(db, box, thread).status == "NEEDS_REPLY"
    assert "Needs Reply" in _labels(db, first)
    assert not _all(db, undated, nudge)

    # A reopen reads the folder of the latest dated message. Here that is the
    # nudge draft, which is not in Sent, so the code of before says Needs Reply.
    for body, status in (({"done": False}, "NEEDS_REPLY"),
                         ({"dismiss": True}, "FYI")):
        await _resolve(db, box, thread)
        await _resolve(db, box, thread, **body)
        async with _session(db) as s:
            assert not await mark_done.thread_is_held(s, box, thread)
        assert _row(db, box, thread).status == status


# ── 3. Move back ─────────────────────────────────────────────────────────────

async def test_move_back_restores_the_status_and_follow_up(
    db, monkeypatch, provider,
):
    """(e)"""
    from gateway.routes.email.automation import mark_done

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, first, sent, undated, nudge = _follow_up_thread(db, box)
    done, _ = await _resolve(db, box, thread)
    provider.calls.clear()

    got, _ = await _resolve(db, box, thread, done=False,
                            restore=done["previous"])

    assert got == {"ok": True, "thread_id": thread, "done": False}
    row = _row(db, box, thread)
    assert (row.status, row.reason) == (
        "AWAITING", "Moved back to Follow-up by you")
    # The labels go on the mail of the list, never on a draft (D3).
    assert "Awaiting Reply" in _labels(db, first)
    assert "Follow-up" in _labels(db, sent)
    assert not _all(db, undated, nudge)
    assert "Done" not in _all(db, first, sent, undated, nudge)
    async with _session(db) as s:
        assert not await mark_done.thread_is_held(s, box, thread)
    added = {lab for _p, add, _r in provider.calls for lab in add}
    assert added == {"Awaiting Reply", "Follow-up"}
    assert "Done" in {lab for _p, _a, rem in provider.calls for lab in rem}


async def test_a_second_done_offers_no_move_back(
    db, monkeypatch, provider,
):
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, *_ = _follow_up_thread(db, box)
    await _resolve(db, box, thread)
    again, _ = await _resolve(db, box, thread)
    assert again["previous"] is None


async def test_a_thread_with_no_status_row_gets_one(
    db, monkeypatch, provider,
):
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"new-{uuid.uuid4().hex[:8]}"
    only = _mail(db, box, thread, days_ago=2)
    got, _ = await _resolve(db, box, thread)
    assert got["previous"] == {"status": "FYI", "follow_up": False}
    row = _row(db, box, thread)
    assert (row.status, row.mid) == ("DONE", only)


async def test_done_closes_the_tasks_and_a_failure_there_keeps_the_done(
    db, monkeypatch, provider,
):
    """Done asks the one task hop, as before. A database error inside it rolls
    back that hop only, and the status and the labels stay."""
    from gateway.routes.tasks import email_link

    asked: list[tuple[str, str, str]] = []

    async def _broken(s, uid, account_id, thread_id):
        asked.append((uid, account_id, thread_id))
        await s.execute(text("SELECT 1 / 0"))

    monkeypatch.setattr(email_link, "propagate_thread_done_to_tasks", _broken)
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, first, _sent, _undated, _nudge = _follow_up_thread(db, box)

    got, _ = await _resolve(db, box, thread)
    await _resolve(db, box, thread, done=False, restore=got["previous"])
    await _resolve(db, box, thread)

    # A move back opens no task again, so only the two Done acts ask.
    assert asked == [(ME, box, thread)] * 2
    assert _row(db, box, thread).status == "DONE"
    assert "Done" in _labels(db, first)


async def test_a_restore_of_another_status_is_refused(
    db, monkeypatch, provider,
):
    from gateway.routes.email.automation import replyzero
    from pydantic import ValidationError

    for bad in ({"status": "DONE"}, {"status": "Follow-up"}, {}):
        with pytest.raises(ValidationError):
            replyzero.ThreadResolveRequest(
                account_id="a", thread_id="t", done=False, restore=bad)


# ── 4. The flag off, and the tenant ──────────────────────────────────────────

async def test_with_the_flag_off_the_route_and_the_writers_are_as_before(
    db, monkeypatch, provider,
):
    """(f) No ``previous``, no hold: a Needs Reply opens a Done thread, and a
    restore is a plain reopen."""
    from gateway.routes.email.automation import mark_done

    _flag(monkeypatch, "")
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, first, _sent, _undated, _nudge = _follow_up_thread(db, box)

    got, _ = await _resolve(db, box, thread)
    assert got == {"ok": True, "thread_id": thread, "done": True}
    row = _row(db, box, thread)
    assert (row.status, row.reason) == (
        "DONE", "Backfill — AWAITING_REPLY · auto")
    assert await _backlog(db, box) == 1

    await _project(db, box, first, "REPLY")
    assert _row(db, box, thread).status == "NEEDS_REPLY"

    await _resolve(db, box, thread)
    got, _ = await _resolve(db, box, thread, done=False,
                            restore={"status": "FYI", "follow_up": True})
    assert got == {"ok": True, "thread_id": thread, "done": False}
    assert _row(db, box, thread).status != "FYI"
    async with _as_member(db, db.org_b):
        state = await mark_done.mark_done_state(
            user=_user(db.org_b, "feature:email"))
    assert state == {"enabled": False}


async def test_a_held_row_stops_holding_when_the_flag_goes_off(
    db, monkeypatch, provider,
):
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, first, *_ = _follow_up_thread(db, box)
    await _resolve(db, box, thread)
    _flag(monkeypatch, "")
    await _project(db, box, first, "REPLY")
    assert _row(db, box, thread).status == "NEEDS_REPLY"


async def test_the_two_routes_over_http(db, monkeypatch, provider):
    """The JSON of the app, through the real email router and its feature gate:
    the read of the flag, Done, a bad restore, and the move back."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes.email import core

    from tests.unit._tenant_ladder import tenant_engine_scope

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, *_ = _follow_up_thread(db, box)
    user = _user(db.org_b, "feature:email")

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(core.router)
    app.dependency_overrides[get_current_user] = _caller
    body = {"account_id": box, "thread_id": thread}
    scope = clear_tenant()
    try:
        async with (
            tenant_engine_scope(db.app_url.render_as_string(hide_password=False)),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                              base_url="http://email.test") as client,
        ):
            state = await client.get("/email/reply-zero/mark-done")
            done = await client.post("/email/reply-zero/resolve", json=body)
            bad = await client.post(
                "/email/reply-zero/resolve",
                json={**body, "done": False, "restore": {"status": "DONE"}})
            back = await client.post(
                "/email/reply-zero/resolve",
                json={**body, "done": False,
                      "restore": done.json()["previous"]})
            # The thread is no longer held, so a second move back is refused.
            again = await client.post(
                "/email/reply-zero/resolve",
                json={**body, "done": False,
                      "restore": {"status": "FYI", "follow_up": False}})
    finally:
        release_tenant(scope)

    assert (state.status_code, state.json()) == (200, {"enabled": True})
    assert done.json()["previous"] == {"status": "AWAITING", "follow_up": True}
    assert bad.status_code == 422
    assert back.json() == {"ok": True, "thread_id": thread, "done": False}
    assert again.status_code == 409
    assert _row(db, box, thread).status == "AWAITING"


async def test_a_member_of_another_organization_marks_nothing(
    db, monkeypatch, provider,
):
    """(g) The route reads through the tenant seam, so org A finds no box."""
    from fastapi import HTTPException

    _flag(monkeypatch, "*")
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, *_ = _follow_up_thread(db, box)
    with pytest.raises(HTTPException) as refused:
        await _resolve(db, box, thread, org=db.org_a)
    assert refused.value.status_code in (403, 404)
    assert _row(db, box, thread).status == "AWAITING"


# ── 5. The races and the edges (fix round 2) ─────────────────────────────────

async def test_a_mark_done_during_the_follow_up_scan_stays_done(
    db, monkeypatch, provider,
):
    """(D1) The scan read its rows, and it is inside the label call of the
    first thread when the member marks the second one done. The second thread
    gets no "Follow-up" and no nudge draft."""
    from gateway.routes.email.automation import followups

    async def _nudge(*_a, **_kw):
        return "Any news on this?"

    monkeypatch.setattr(followups, "_agent_draft_reply", _nudge)
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    first_t, second_t = (f"{p}-{uuid.uuid4().hex[:6]}" for p in "ab")
    a = _mail(db, box, first_t, days_ago=7, folder="sent",
              categories=["Awaiting Reply"])
    b = _mail(db, box, second_t, days_ago=8, folder="sent",
              categories=["Awaiting Reply"])
    _status_row(db, box, first_t, "AWAITING", a, reason="r", days_ago=7)
    _status_row(db, box, second_t, "AWAITING", b, reason="r", days_ago=8)
    _follow_up_settings(db, box, auto_draft=True)
    pmid_a = _pmid(db, a)
    entered, release = asyncio.Event(), asyncio.Event()
    provider.pause = (lambda pmid, add, _r: pmid == pmid_a and "Follow-up" in add,
                      entered, release)

    async with _as_member(db, db.org_b):
        scan = asyncio.create_task(followups._maybe_send_follow_up_reminders(box))
        await asyncio.wait_for(entered.wait(), 30)
        await asyncio.wait_for(_resolve(db, box, second_t), 30)
        after_done = len(provider.calls)
        release.set()
        got = await asyncio.wait_for(scan, 30)

    assert _labels(db, b) == {"Done"}
    assert (got["labeled"], got["drafted"]) == (1, 1)
    assert provider.drafts == [first_t]
    pmid_b = _pmid(db, b)
    assert not [c for c in provider.calls[after_done:]
                if c[0] == pmid_b and set(c[1]) & _OPEN]
    assert provider.remote.get(pmid_b, set()) & _OPEN == set()
    assert _row(db, box, second_t).status == "DONE"


async def test_the_sweep_heals_a_label_that_came_with_no_delta(
    db, monkeypatch, provider,
):
    """(D9) An import or a folder load stored "Follow-up" on a held thread,
    so the learner saw no change. The sweep of the next sync cycle removes
    it, here and at the mail server."""
    from gateway.routes.email.automation import followups

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, first, sent, undated, nudge = _follow_up_thread(db, box)
    await _resolve(db, box, thread)
    _set_labels(db, sent, ["Follow-up"])
    provider.remote[_pmid(db, sent)] = {"Follow-up"}
    await _learn(db, box, {sent: (["Follow-up"], ["Follow-up"])})
    assert "Follow-up" in _labels(db, sent)  # no delta, so the learner left it

    async with _as_member(db, db.org_b):
        got = await followups._maybe_send_follow_up_reminders(box)

    assert got["configured"] is False  # the sweep runs with no follow-up setting
    assert not _all(db, first, sent, undated, nudge) & _OPEN
    assert provider.remote[_pmid(db, sent)] == set()
    assert _row(db, box, thread).reason == "Marked done by you"


async def test_a_hold_that_begins_during_a_rule_apply_ends_done(
    db, monkeypatch, provider,
):
    """(D6) The runner asked the hold, and it is inside its provider call when
    the member marks the thread done. The runner asks again after the call, so
    the thread ends with "Done" only, here and at the mail server."""
    from gateway.routes.email.automation import runner

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"r-{uuid.uuid4().hex[:6]}"
    first = _mail(db, box, thread, days_ago=6)
    _status_row(db, box, thread, "AWAITING", first, reason="r", days_ago=6)
    rule = {"rule": {"id": None, "name": "Needs Reply", "system_type": "REPLY",
                     "automated": True,
                     "actions": [{"type": "LABEL", "label": "Needs Reply"}]},
            "reason": "ai", "source": "ai"}
    row = _message(db, first)
    entered, release = asyncio.Event(), asyncio.Event()
    provider.pause = (lambda _p, add, _r: "Needs Reply" in add, entered, release)

    async def _block_w():
        async with _session(db) as s:
            await runner._apply_matches(
                s, provider, row, {"email": THEM}, {"subject": "s", "from": THEM},
                [rule], apply=True, dry_run=False, about="", forms=runner.SignatureForms("", ""),
                account_user=ME, account_id=box)

    async with _as_member(db, db.org_b):
        job = asyncio.create_task(_block_w())
        await asyncio.wait_for(entered.wait(), 30)
        await asyncio.wait_for(_resolve(db, box, thread), 30)
        release.set()
        await asyncio.wait_for(job, 30)

    got = _row(db, box, thread)
    assert (got.status, got.reason) == ("DONE", "Marked done by you")
    assert _labels(db, first) == {"Done"}
    assert provider.remote[_pmid(db, first)] == {"Done"}


async def test_approve_and_repair_run_no_rule_in_a_held_thread(
    db, monkeypatch, provider,
):
    """(D5) An approval of a proposal and the repair of a failed run each
    replay a rule. In a held thread neither runs, and History says why."""
    from gateway.routes.email.automation import mark_done, runner

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    out = {}
    for status in ("PENDING", "FAILED"):
        thread = f"p-{uuid.uuid4().hex[:6]}"
        first = _mail(db, box, thread, days_ago=6)
        _status_row(db, box, thread, "NEEDS_REPLY", first, reason="r", days_ago=6)
        rid = _rule(db, box, f"NR-{status}", "Needs Reply", None)
        await _resolve(db, box, thread)
        with db.admin_engine.begin() as c:
            eid = str(c.execute(text(
                "INSERT INTO email_executed_rules (account_id, rule_id, "
                "rule_name, message_id, provider_message_id, thread_id, subject, "
                "from_address, status, automated, actions_taken, action_errors, "
                "organization_id) VALUES (CAST(:a AS uuid), CAST(:r AS uuid), "
                "'x', CAST(:m AS uuid), :p, :t, 's', :f, :st, true, '{}', "
                "CAST('[]' AS jsonb), CAST(:o AS uuid)) RETURNING id"),
                {"a": box, "r": rid, "m": first, "p": _pmid(db, first),
                 "t": thread, "f": THEM, "st": status, "o": db.org_b}).scalar_one())
        provider.calls.clear()
        async with _as_member(db, db.org_b):
            if status == "PENDING":
                out[status] = await runner.approve_execution(
                    eid, user=_user(db.org_b, "feature:email"))
            else:
                out[status] = await runner.retry_failed_executions(
                    box, limit=10, user_email=ME)
        assert "Needs Reply" not in _labels(db, first), status
        assert provider.calls == [], status
        assert _row(db, box, thread).status == "DONE", status
        with db.admin_engine.connect() as c:
            logged = c.execute(text(
                "SELECT status, reason FROM email_executed_rules "
                "WHERE id = CAST(:e AS uuid)"), {"e": eid}).one()
        assert tuple(logged) == ("SKIPPED", mark_done.HELD_SKIP_REASON), status

    assert out["PENDING"]["status"] == "SKIPPED"
    assert (out["FAILED"]["considered"], out["FAILED"]["repaired"]) == (1, 0)


async def test_a_move_back_after_new_mail_changes_nothing(
    db, monkeypatch, provider,
):
    """(D4) A new inbound message ended the hold, and its rules set Needs
    Reply. A late Ctrl+Z answers 409 and writes nothing."""
    from fastapi import HTTPException

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"c-{uuid.uuid4().hex[:6]}"
    sent = _mail(db, box, thread, days_ago=6, folder="sent",
                 categories=["Awaiting Reply"])
    _status_row(db, box, thread, "AWAITING", sent, reason="r", days_ago=6)
    done, _ = await _resolve(db, box, thread)
    answer = _mail(db, box, thread, days_ago=-0.001)
    await _project(db, box, answer, "REPLY")
    before = _row(db, box, thread)
    assert before.status == "NEEDS_REPLY"

    with pytest.raises(HTTPException) as refused:
        await _resolve(db, box, thread, done=False, restore=done["previous"])

    assert refused.value.status_code == 409
    assert tuple(_row(db, box, thread)) == tuple(before)
    assert _labels(db, answer) == {"Needs Reply"}


@pytest.mark.parametrize("folder", ["inbox", "archive", "trash", "junk", "Sent Items"])
async def test_the_members_own_mail_in_any_folder_keeps_the_hold(
    db, monkeypatch, provider, folder,
):
    """(D7) The sender decides, not the folder. A copy of the member's own
    mail keeps the hold, and mail of another person in the same folder ends
    it."""
    from gateway.routes.email.automation import mark_done

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    me = _address(db.admin_engine, box)
    thread = f"h-{uuid.uuid4().hex[:6]}"
    sent = _mail(db, box, thread, days_ago=6, folder="sent",
                 categories=["Awaiting Reply"])
    _status_row(db, box, thread, "AWAITING", sent, reason="r", days_ago=6)
    await _resolve(db, box, thread)

    _mail(db, box, thread, days_ago=-0.01, folder=folder, sender=me.upper())
    async with _session(db) as s:
        assert await mark_done.thread_is_held(s, box, thread)
    _mail(db, box, thread, days_ago=-0.02, folder=folder)
    async with _session(db) as s:
        assert not await mark_done.thread_is_held(s, box, thread)


async def test_inbound_mail_that_waits_for_its_rules_ends_the_hold(
    db, monkeypatch, provider,
):
    """(D8) Mail that arrived after the last status write, and that no rule
    run has seen, is not under the anchor. Its classification sets the status.
    The same mail after a rule run is under the anchor."""
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    for processed, status in ((False, "NEEDS_REPLY"), (True, "DONE")):
        thread = f"d-{uuid.uuid4().hex[:6]}"
        sent = _mail(db, box, thread, days_ago=6, folder="sent",
                     categories=["Awaiting Reply"])
        _status_row(db, box, thread, "AWAITING", sent, reason="r", days_ago=6)
        unseen = _mail(db, box, thread, days_ago=0.001)
        if processed:
            with db.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE email_messages SET rules_processed_at = now() "
                    "WHERE id = CAST(:m AS uuid)"), {"m": unseen})

        got, _ = await _resolve(db, box, thread)
        assert got["previous"] == {"status": "AWAITING", "follow_up": False}
        await _project(db, box, unseen, "REPLY")

        assert _row(db, box, thread).status == status, processed
        assert ("Needs Reply" in _labels(db, unseen)) is (not processed)


# ── 6. The locks (fix round 3) ───────────────────────────────────────────────
#
# Two connections: the real scan or the real rules job in one task, the click
# of the member on the SAME thread in another. A fake I/O call stops the writer
# at a chosen point. The click must answer while the writer still waits in its
# I/O, so the request waits for no provider call and no model call (F1, F2).

#: The longest time that a click may take while a writer waits in its I/O.
_CLICK_S = 10


def _deadlocks(db) -> int:
    with db.admin_engine.connect() as c:
        c.execute(text("SELECT pg_stat_clear_snapshot()"))
        return int(c.execute(text(
            "SELECT deadlocks FROM pg_stat_database "
            "WHERE datname = current_database()")).scalar_one() or 0)


async def _no_deadlock(db, before: int, caps: list[dict]) -> None:
    """No deadlock in the database, and no writer or job failed."""
    # The server counts a deadlock when the stats of the backend flush.
    await asyncio.sleep(1.2)
    assert _deadlocks(db) == before, "the database counted a deadlock"
    failed = [e for e in caps if e.get("log_level") in ("warning", "error")
              and (e.get("event", "").endswith("_failed")
                   or "deadlock" in json.dumps(e, default=str).lower())]
    assert failed == [], failed


def _quick_jobs(monkeypatch) -> None:
    from gateway.routes.email.automation import mark_done

    monkeypatch.setattr(mark_done, "SETTLE_DELAYS",
                        (0, 0.05, 0.1, 0.2, 0.4, 0.8, 1.6, 3.2), raising=False)


async def _click_during(db, box: str, thread: str, entered: asyncio.Event,
                        release: asyncio.Event, writer: asyncio.Task, *,
                        jobs: bool = True) -> dict:
    """The member clicks Mark done while *writer* waits in its I/O. The click
    must answer before the I/O ends. Its label job then runs beside the
    writer, as it does after a real answer."""
    try:
        await asyncio.wait_for(entered.wait(), 30)
        got, done_jobs = await asyncio.wait_for(
            _resolve(db, box, thread, run_jobs=False), _CLICK_S)
        job = asyncio.create_task(done_jobs()) if jobs else None
    finally:
        release.set()
    await asyncio.wait_for(writer, 60)
    if job is not None:
        await asyncio.wait_for(job, 60)
    return got


def _scan_threads(db, box: str) -> tuple[str, str, str, str, str]:
    """Two Awaiting threads in the Follow-up list. The scan reads T first,
    because its last message is newer. Returns ``(T, inbound of T, sent of T,
    U, sent of U)``."""
    t, u = (f"{p}-{uuid.uuid4().hex[:6]}" for p in "tu")
    inbound = _mail(db, box, t, days_ago=9)
    sent = _mail(db, box, t, days_ago=7, folder="sent",
                 categories=["Awaiting Reply"])
    other = _mail(db, box, u, days_ago=8, folder="sent",
                  categories=["Awaiting Reply"])
    _status_row(db, box, t, "AWAITING", sent, reason="r", days_ago=7)
    _status_row(db, box, u, "AWAITING", other, reason="r", days_ago=8)
    _follow_up_settings(db, box, auto_draft=True)
    return t, inbound, sent, u, other


def _assert_done(db, provider: _Provider, box: str, thread: str,
                 *message_ids: str) -> None:
    """The final state of a thread that the member marked done: the status,
    the local labels and the mail server."""
    row = _row(db, box, thread)
    assert (row.status, row.reason) == ("DONE", "Marked done by you")
    assert not _all(db, *message_ids) & _OPEN
    assert "Done" in _all(db, *message_ids)
    _remote_matches_mirror(db, provider, *message_ids)


@pytest.mark.parametrize("timing", ["label", "model", "later_thread"])
async def test_a_click_during_the_follow_up_scan_never_waits_and_stays_done(
    db, monkeypatch, provider, timing,
):
    """(F1, F2) The real scan, and a Mark done of the thread T in its work:
    during the Follow-up label call of T, during the model call of the nudge
    of T, and while the scan waits in the I/O of a later thread U after it
    wrote T. The click answers at once. No deadlock, and T ends Done here and
    at the mail server, with no nudge drafted after the click."""
    import structlog
    from gateway.routes.email.automation import followups

    entered, release = asyncio.Event(), asyncio.Event()
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    t, inbound, sent, u, other = _scan_threads(db, box)
    _seed_remote(db, provider, inbound, sent, other)
    pmid_sent, pmid_other = _pmid(db, sent), _pmid(db, other)

    async def _nudge(email, *_a, **_kw):
        if timing == "model" and email.get("thread_id") == t:
            entered.set()
            await release.wait()
        return "Any news on this?"

    monkeypatch.setattr(followups, "_agent_draft_reply", _nudge)
    if timing == "label":
        provider.pause = (lambda p, add, _r: p == pmid_sent and "Follow-up" in add,
                          entered, release)
    elif timing == "later_thread":
        provider.pause = (lambda p, add, _r: p == pmid_other and "Follow-up" in add,
                          entered, release)
    _flag(monkeypatch, db.org_b)
    _quick_jobs(monkeypatch)
    before = _deadlocks(db)

    with structlog.testing.capture_logs() as caps:
        async with _as_member(db, db.org_b):
            scan = asyncio.create_task(
                followups._maybe_send_follow_up_reminders(box))
            await _click_during(db, box, t, entered, release, scan)
            got = scan.result()

    await _no_deadlock(db, before, caps)
    assert got["scanned"] == 2, got  # the block of the scan did not fail
    _assert_done(db, provider, box, t, inbound, sent)
    # A nudge of T exists only when the scan drafted it before the click.
    assert provider.drafts == ([t, u] if timing == "later_thread" else [u])
    assert "Follow-up" in _labels(db, other)
    assert _row(db, box, u).status == "AWAITING"


def _runner_thread(
    db, box: str, labels: tuple[str, ...] = ("Needs Reply", "Customer"),
) -> tuple[str, str, str]:
    """A thread whose new inbound mail waits for the rules job. A static rule
    of Needs Reply matches its sender, with an action for each label. Returns
    ``(thread, sent, inbound)``."""
    thread = f"r-{uuid.uuid4().hex[:6]}"
    sent = _mail(db, box, thread, days_ago=3, folder="sent",
                 categories=["Awaiting Reply"])
    inbound = _mail(db, box, thread, days_ago=0.001)
    _status_row(db, box, thread, "AWAITING", sent, reason="r", days_ago=3)
    # The status was written after the mail arrived, so the mail is under the
    # anchor of a Done (D8), and the hold begins at the click.
    with db.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE email_thread_status SET classified_at = now() "
            "WHERE account_id = CAST(:a AS uuid) AND thread_id = :t"),
            {"a": box, "t": thread})
    with db.admin_engine.begin() as c:
        rid = str(c.execute(text(
            "INSERT INTO email_rules (account_id, name, system_type, "
            "from_pattern, enabled, organization_id) VALUES (CAST(:a AS uuid), "
            "'Needs Reply', 'REPLY', :f, true, CAST(:o AS uuid)) RETURNING id"),
            {"a": box, "f": THEM, "o": db.org_b}).scalar_one())
        for label in labels:
            c.execute(text(
                "INSERT INTO email_actions (rule_id, type, label, "
                "organization_id) VALUES (CAST(:r AS uuid), 'LABEL', :l, "
                "CAST(:o AS uuid))"), {"r": rid, "l": label, "o": db.org_b})
    return thread, sent, inbound


@pytest.mark.parametrize("timing", ["ask", "action", "reconcile"])
async def test_a_click_during_the_rules_job_never_waits_and_stays_done(
    db, monkeypatch, provider, timing,
):
    """(F1, F2) The real rules job (Block R, the ask, Block W), and a Mark
    done of the thread in its work: during the rule-match ask (no block
    open), during the label call of the rule's action (the block holds the
    message rows), and during the provider call of the reconcile (before the
    status row, with the flag on). The click answers at once. No deadlock,
    and the thread ends Done here and at the mail server."""
    import structlog
    from gateway.routes.email.automation import replyzero, runner

    async def _says_reply(*_a, **_kw):
        return "REPLY", True

    monkeypatch.setattr(replyzero, "_llm_determine_thread_status", _says_reply)
    entered, release = asyncio.Event(), asyncio.Event()
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, sent, inbound = _runner_thread(db, box)
    _seed_remote(db, provider, sent, inbound)
    pmid_in = _pmid(db, inbound)
    if timing == "ask":
        real_ask = runner.ask_rule_match

        async def _ask(*a, **kw):
            entered.set()
            await release.wait()
            return await real_ask(*a, **kw)

        monkeypatch.setattr(runner, "ask_rule_match", _ask)
    elif timing == "action":
        # The second action: the first one already wrote its local label, so
        # the block holds the row of the inbound mail.
        provider.pause = (lambda p, add, _r: p == pmid_in and "Customer" in add,
                          entered, release)
    else:
        # The reconcile takes "Awaiting Reply" off the sent mail.
        pmid_sent = _pmid(db, sent)
        provider.pause = (
            lambda p, _a, rem: p == pmid_sent and "Awaiting Reply" in rem,
            entered, release)
    _flag(monkeypatch, db.org_b)
    _quick_jobs(monkeypatch)
    before = _deadlocks(db)

    with structlog.testing.capture_logs() as caps:
        async with _as_member(db, db.org_b):
            job = asyncio.create_task(runner._run_rules_job(box, 50, False, ME))
            await _click_during(db, box, thread, entered, release, job)

    await _no_deadlock(db, before, caps)
    _assert_done(db, provider, box, thread, sent, inbound)
    assert _message(db, inbound).rules_processed_at is not None


async def test_a_click_during_a_later_mail_of_the_thread_stays_done(
    db, monkeypatch, provider,
):
    """EM-T4a-3 PR 4a, item 19. The job takes the newest mail first, and only
    that one projects the thread. The click lands while the job labels the
    OLDER mail, and "Needs Reply" lands after it. The hold recheck after the
    acts is then the only guard of the run. The label job of the click does
    not run here, so it cannot hide a missing recheck."""
    from gateway.routes.email.automation import replyzero, runner

    async def _says_reply(*_a, **_kw):
        return "REPLY", True

    monkeypatch.setattr(replyzero, "_llm_determine_thread_status", _says_reply)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, sent, inbound = _runner_thread(db, box, ("Customer", "Needs Reply"))
    older = _mail(db, box, thread, days_ago=0.01)
    _seed_remote(db, provider, sent, inbound, older)
    entered, release = asyncio.Event(), asyncio.Event()
    pmid_older = _pmid(db, older)
    provider.pause = (lambda p, add, _r: p == pmid_older and "Customer" in add,
                      entered, release)
    _flag(monkeypatch, db.org_b)
    _quick_jobs(monkeypatch)

    async with _as_member(db, db.org_b):
        job = asyncio.create_task(runner._run_rules_job(box, 50, False, ME))
        await _click_during(db, box, thread, entered, release, job, jobs=False)

    assert (pmid_older, ("Needs Reply",), ()) in provider.calls
    _assert_done(db, provider, box, thread, sent, inbound, older)
    assert _message(db, older).rules_processed_at is not None


@pytest.mark.parametrize("body", [{"done": False}, {"dismiss": True}],
                         ids=["reopen", "dismiss"])
async def test_a_later_write_of_the_member_beats_an_older_done_job(
    db, monkeypatch, provider, body,
):
    """(F3) The label job of Done is inside its first provider call when the
    member reopens the thread (the chat tool sends the same body) or
    dismisses it. The mail server ends with the labels of the later write,
    and a reopen says so in its reason."""
    _flag(monkeypatch, db.org_b)
    _quick_jobs(monkeypatch)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"o-{uuid.uuid4().hex[:6]}"
    first = _mail(db, box, thread, days_ago=6, categories=["Needs Reply"])
    _status_row(db, box, thread, "NEEDS_REPLY", first, reason="r", days_ago=6)
    _seed_remote(db, provider, first)
    entered, release = asyncio.Event(), asyncio.Event()
    provider.pause = (lambda _p, add, _r: "Done" in add, entered, release)
    _done, done_jobs = await _resolve(db, box, thread, run_jobs=False)

    async with _as_member(db, db.org_b):
        job = asyncio.create_task(done_jobs())
        try:
            await asyncio.wait_for(entered.wait(), 30)
            await asyncio.wait_for(_resolve(db, box, thread, **body), 30)
        finally:
            release.set()
        await asyncio.wait_for(job, 30)

    assert "Done" not in provider.remote[_pmid(db, first)]
    assert "Done" not in _labels(db, first)
    _remote_matches_mirror(db, provider, first)
    row = _row(db, box, thread)
    want = ("NEEDS_REPLY", "Reopened by you") if "done" in body else (
        "FYI", "Dismissed by the user")
    assert (row.status, row.reason) == want


async def test_a_move_back_after_the_members_own_reply_changes_nothing(
    db, monkeypatch, provider,
):
    """(F4) The member replied after Done. The state of before is no longer
    true, so a move back answers 409 and the thread stays held."""
    from fastapi import HTTPException
    from gateway.routes.email.automation import mark_done

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"m-{uuid.uuid4().hex[:6]}"
    first = _mail(db, box, thread, days_ago=6, categories=["Needs Reply"])
    _status_row(db, box, thread, "NEEDS_REPLY", first, reason="r", days_ago=6)
    done, _ = await _resolve(db, box, thread)
    assert done["previous"] == {"status": "NEEDS_REPLY", "follow_up": False}
    _mail(db, box, thread, days_ago=-0.001, folder="sent")
    # A new draft alone does not count.
    _mail(db, box, thread, days_ago=-0.002, folder="drafts")
    before = _row(db, box, thread)

    with pytest.raises(HTTPException) as refused:
        await _resolve(db, box, thread, done=False, restore=done["previous"])

    assert refused.value.status_code == 409
    assert tuple(_row(db, box, thread)) == tuple(before)
    async with _session(db) as s:
        assert await mark_done.thread_is_held(s, box, thread)


async def test_a_move_back_with_only_a_new_draft_still_works(
    db, monkeypatch, provider,
):
    """(F4) The control: a draft is not a reply."""
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"m-{uuid.uuid4().hex[:6]}"
    first = _mail(db, box, thread, days_ago=6, categories=["Needs Reply"])
    _status_row(db, box, thread, "NEEDS_REPLY", first, reason="r", days_ago=6)
    done, _ = await _resolve(db, box, thread)
    _mail(db, box, thread, days_ago=-0.002, folder="drafts")
    got, _ = await _resolve(db, box, thread, done=False, restore=done["previous"])
    assert got["done"] is False
    assert _row(db, box, thread).status == "NEEDS_REPLY"


@pytest.mark.parametrize("path", ["approve", "repair"])
async def test_a_hold_that_begins_during_an_approval_or_a_repair_ends_done(
    db, monkeypatch, provider, path,
):
    """(F5) The approval of a proposal and the repair of a failed run ask
    the hold before they run, and the member clicks during their label call.
    They ask again after it, so the label of the rule does not stay. The
    label job of the click does not run here, so only that second ask can
    put "Done" back."""
    _flag(monkeypatch, db.org_b)
    from gateway.routes.email.automation import runner

    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread = f"p-{uuid.uuid4().hex[:6]}"
    first = _mail(db, box, thread, days_ago=6)
    _status_row(db, box, thread, "NEEDS_REPLY", first, reason="r", days_ago=6)
    rid = _rule(db, box, f"NR-{path}", "Needs Reply", None)
    with db.admin_engine.begin() as c:
        eid = str(c.execute(text(
            "INSERT INTO email_executed_rules (account_id, rule_id, "
            "rule_name, message_id, provider_message_id, thread_id, subject, "
            "from_address, status, automated, actions_taken, action_errors, "
            "organization_id) VALUES (CAST(:a AS uuid), CAST(:r AS uuid), "
            "'x', CAST(:m AS uuid), :p, :t, 's', :f, :st, true, '{}', "
            "CAST('[]' AS jsonb), CAST(:o AS uuid)) RETURNING id"),
            {"a": box, "r": rid, "m": first, "p": _pmid(db, first),
             "t": thread, "f": THEM,
             "st": "PENDING" if path == "approve" else "FAILED",
             "o": db.org_b}).scalar_one())
    entered, release = asyncio.Event(), asyncio.Event()
    provider.pause = (lambda _p, add, _r: "Needs Reply" in add, entered, release)

    async def _work():
        if path == "approve":
            return await runner.approve_execution(
                eid, user=_user(db.org_b, "feature:email"))
        return await runner.retry_failed_executions(box, limit=10, user_email=ME)

    async with _as_member(db, db.org_b):
        work = asyncio.create_task(_work())
        await _click_during(db, box, thread, entered, release, work, jobs=False)

    row = _row(db, box, thread)
    assert (row.status, row.reason) == ("DONE", "Marked done by you")
    assert _labels(db, first) == {"Done"}
    assert provider.remote[_pmid(db, first)] == {"Done"}


async def test_an_automated_write_on_a_held_row_keeps_the_reminder(
    db, monkeypatch, provider,
):
    """(F6) An automated write moves ``last_message_id`` of a held row. It
    must not re-arm the follow-up reminder, so "Move back" gives no second
    nudge."""
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, first, *_ = _follow_up_thread(db, box)
    await _resolve(db, box, thread)
    with db.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE email_thread_status SET follow_up_reminded_at = now() "
            "WHERE account_id = CAST(:a AS uuid) AND thread_id = :t"),
            {"a": box, "t": thread})
    assert _row(db, box, thread).mid != first

    await _project(db, box, first, "REPLY")

    with db.admin_engine.connect() as c:
        got = c.execute(text(
            "SELECT status, last_message_id::text AS mid, follow_up_reminded_at "
            "FROM email_thread_status WHERE account_id = CAST(:a AS uuid) "
            "AND thread_id = :t"), {"a": box, "t": thread}).one()
    assert (got.status, got.mid) == ("DONE", first)
    assert got.follow_up_reminded_at is not None


# ── 6. The label learner: a click during its corrections (N1) ───────────────

def _learner_thread(db, box: str, *, old_fyi: bool = False) -> tuple[str, str, str]:
    """A thread whose member put "Needs Reply" on the latest inbound message
    in the mail client. The status is FYI. With *old_fyi*, an older message
    still wears "FYI" here and at the mail server, so the correction of the
    learner calls the provider to remove it. Returns ``(thread, older, latest)``."""
    thread = f"ln-{uuid.uuid4().hex[:8]}"
    older = _mail(db, box, thread, days_ago=4,
                  categories=["FYI"] if old_fyi else [])
    latest = _mail(db, box, thread, days_ago=3)
    _status_row(db, box, thread, "FYI", latest, reason="r", days_ago=3)
    return thread, older, latest


def _pause_authenticate(provider: _Provider, entered: asyncio.Event,
                        release: asyncio.Event) -> None:
    """The first ``authenticate`` call waits for *release*."""
    real = provider.authenticate

    async def _auth() -> bool:
        if not entered.is_set():
            entered.set()
            await release.wait()
        return await real()

    provider.authenticate = _auth  # type: ignore[method-assign]


@pytest.mark.parametrize("flag", ["on", "off"])
async def test_a_click_on_a_later_thread_during_a_correction_stays_done(
    db, monkeypatch, provider, flag,
):
    """(N1) The learner asks the hold once, before its corrections. The member
    marks B done while the correction of A waits for the provider. The
    correction of B must not end the hold: B ends Done here and at the mail
    server. With the flag off, the correction of B writes as before."""
    entered, release = asyncio.Event(), asyncio.Event()
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    _rule(db, box, "Needs Reply", "Needs Reply", "REPLY")
    a, a_old, a_new = _learner_thread(db, box)
    b, b_old, b_new = _learner_thread(db, box)
    _seed_remote(db, provider, a_old, a_new, b_old, b_new)
    for m in (a_new, b_new):
        provider.remote[_pmid(db, m)] = {"Needs Reply"}
    if flag == "on":
        _flag(monkeypatch, db.org_b)
    _quick_jobs(monkeypatch)
    _pause_authenticate(provider, entered, release)
    before = _deadlocks(db)

    import structlog

    with structlog.testing.capture_logs() as caps:
        async with _as_member(db, db.org_b):
            learner = asyncio.create_task(_sync_stores_the_remote(
                db, box, provider, a_new, b_new))
            await _click_during(db, box, b, entered, release, learner)

    await _no_deadlock(db, before, caps)
    assert _row(db, box, a).status == "NEEDS_REPLY"
    if flag == "off":
        row = _row(db, box, b)
        assert (row.status, row.reason) == ("NEEDS_REPLY", "Fix correction")
        return
    _assert_done(db, provider, box, b, b_old, b_new)


async def test_a_click_during_the_same_correction_stays_done(
    db, monkeypatch, provider,
):
    """(N1) The member marks A done while the correction of A sends its
    labels to the provider, and the label job of the click does not run.
    The correction asks the hold again after its I/O, so A ends Done here
    and at the mail server."""
    _flag(monkeypatch, db.org_b)
    entered, release = asyncio.Event(), asyncio.Event()
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    _rule(db, box, "Needs Reply", "Needs Reply", "REPLY")
    a, a_old, a_new = _learner_thread(db, box, old_fyi=True)
    _seed_remote(db, provider, a_old, a_new)
    provider.remote[_pmid(db, a_new)] = {"Needs Reply"}
    pmid_old = _pmid(db, a_old)
    provider.pause = (lambda p, _add, rem: p == pmid_old and "FYI" in rem,
                      entered, release)
    before = _deadlocks(db)

    import structlog

    with structlog.testing.capture_logs() as caps:
        learner = asyncio.create_task(_sync_stores_the_remote(
            db, box, provider, a_new))
        await _click_during(db, box, a, entered, release, learner, jobs=False)

    await _no_deadlock(db, before, caps)
    _assert_done(db, provider, box, a, a_old, a_new)


async def test_a_member_fix_during_a_hold_still_wins_over_the_learner(
    db, monkeypatch, provider,
):
    """(N1) Only the learner's correction keeps a held row. The Fix of the
    member, the other caller of the correction, still ends the hold."""
    from gateway.routes.email.automation import replyzero

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    a, _a_old, a_new = _learner_thread(db, box)
    await _resolve(db, box, a)
    async with _as_member(db, db.org_b):
        held = await replyzero.apply_thread_status_correction(
            box, a, "REPLY", automated=True)
        fixed = await replyzero.apply_thread_status_correction(box, a, "REPLY")
    assert held == {"ok": False, "held": True}
    assert fixed["ok"]
    row = _row(db, box, a)
    assert (row.status, row.reason) == ("NEEDS_REPLY", "Fix correction")
    assert "Needs Reply" in _labels(db, a_new)


# ── 6b. A mail with no honest label list teaches nothing (task 6635) ────────
#
# Real here: Postgres under RLS, ``scheduler._sync_account`` with its phases,
# the parser of each provider, the persist upsert, the label learner hook and
# the rule match. Fake: the mail servers, the key store and the label writes.

_SENDER = "news@contoso.example"


def _label_world(db, monkeypatch, kind: str, mail_provider: Any) -> Any:
    """A mailbox of *kind* with the rule "Newsletter", and a real sync that
    reads *mail_provider*. The rule matches :data:`_SENDER` with no model."""
    import email_ingestion.scheduler as sched
    from acb_common import get_settings
    from email_ingestion.post_sync import hooks
    from gateway.routes.email import scheduler_hooks
    from gateway.routes.email.automation import engine

    monkeypatch.setattr(get_settings(), "email_semantic_search_enabled", False)
    monkeypatch.setattr(sched, "build_provider", lambda *_a: mail_provider)
    monkeypatch.setattr(
        hooks, "learn_label_changes", scheduler_hooks.learn_label_changes)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    rule = _rule(db, box, "Newsletter", "Newsletter", None)
    with db.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE email_accounts SET provider = :k, initial_sync_done = true, "
            "import_phase = 'done', import_since = :s, last_synced_at = now() "
            "WHERE id = CAST(:a AS uuid)"),
            {"a": box, "k": kind, "s": NOW - timedelta(days=30)})
        c.execute(text("UPDATE email_rules SET from_pattern = :f "
                       "WHERE id = CAST(:r AS uuid)"), {"r": rule, "f": _SENDER})

    async def sync(**kw: Any) -> None:
        got = await sched._sync_account(box, organization_id=db.org_b, **kw)
        assert "error" not in got, got

    def patterns() -> set[tuple[str, str, bool]]:
        with db.admin_engine.connect() as c:
            return {(r.source, r.value, r.exclude) for r in c.execute(text(
                "SELECT source, value, exclude FROM email_rule_patterns "
                "WHERE account_id = CAST(:a AS uuid)"), {"a": box})}

    def ids() -> list[str]:
        with db.admin_engine.connect() as c:
            return [str(r.id) for r in c.execute(text(
                "SELECT id FROM email_messages WHERE account_id = "
                "CAST(:a AS uuid) ORDER BY received_at"), {"a": box})]

    async def next_mail_matches() -> bool:
        """The rule engine, for the next mail of the sender."""
        async with _session(db) as s:
            got = await engine._match_email_to_rule(
                s, box, {"from": _SENDER, "subject": "The next issue"})
        return got is not None and str(got["rule"]["id"]) == rule

    return SimpleNamespace(box=box, sync=sync, patterns=patterns, ids=ids,
                           next_mail_matches=next_mail_matches)


def _imap_mailbox(server: Any) -> Any:
    """The real IMAP provider over the in-memory *server*."""
    from email_ingestion.providers.imap import IMAPProvider

    async def _yes() -> bool:
        return True

    async def _imap() -> Any:
        return server

    p = IMAPProvider({})
    p.authenticate = _yes  # type: ignore[method-assign]
    p._get_imap = _imap  # type: ignore[method-assign]
    return p


def _imap_server(*, late: bool) -> Any:
    """An INBOX with one mail. With *late*, that mail lands after the first
    STATUS and before the SEARCH, so the cursor stays below its UID."""
    from tests.unit.test_email_imap_import import DatedImap

    old, new = (NOW.replace(microsecond=0) - timedelta(days=d) for d in (2, 1))

    class _Server(DatedImap):
        def _fetch(self, wanted: str, items: str) -> Any:
            status, data = super()._fetch(wanted, items)
            return status, [
                (d[0], d[1].replace(b"s@x.test", _SENDER.encode()))
                if isinstance(d, tuple) else d for d in data]

        def status(self, name: str, items: str) -> Any:
            answer = super().status(name, items)
            if late:
                self.boxes["INBOX"].setdefault(2, new)
            return answer

    return _Server([old] if late else [old, new])


@pytest.mark.parametrize("again", ["resync", "uidvalidity", "late_mail"])
async def test_an_imap_mail_that_is_read_again_teaches_nothing(
    db, monkeypatch, provider, again,
):
    """(6635) IMAP has no labels. A rule put its label on a stored mail, and
    a sync reads the mail again. The member did nothing. So no pattern may
    exist, the label stays, and the rule matches the next mail. *again* is
    each way that a real sweep reads a stored mail again."""
    server = _imap_server(late=again == "late_mail")
    w = _label_world(db, monkeypatch, "imap", _imap_mailbox(server))
    async with _as_member(db, db.org_b):
        if again == "late_mail":
            with db.admin_engine.begin() as c:
                c.execute(text("UPDATE email_accounts SET last_history_id = '1:7' "
                               "WHERE id = CAST(:a AS uuid)"), {"a": w.box})
        await w.sync()
        latest = w.ids()[-1]
        assert _labels(db, latest) == set() and await w.next_mail_matches()
        _set_labels(db, latest, ["Newsletter"])
        reads = len(server.fetched_full)
        if again == "uidvalidity":
            server.validity += 1
        await w.sync(**({"deep": True, "reset_cursor": True}
                        if again == "resync" else {}))
        assert len(server.fetched_full) > reads, "the sweep read no mail again"
        assert w.patterns() == set()
        assert await w.next_mail_matches()
    assert _labels(db, latest) == {"Newsletter"}


async def test_an_imap_cycle_with_a_cursor_reads_no_mail_again(
    db, monkeypatch, provider,
):
    """(6635) The bound of the fault: a flag change or a "Sync now" with a
    full import reads a stored mail in no SWEEP, and only the sweep feeds the
    learner."""
    server = _imap_server(late=False)
    w = _label_world(db, monkeypatch, "imap", _imap_mailbox(server))
    async with _as_member(db, db.org_b):
        await w.sync()
        _set_labels(db, w.ids()[-1], ["Newsletter"])
        reads = len(server.fetched_full)
        await w.sync()
        assert len(server.fetched_full) == reads
        await w.sync(deep=True)
        assert len(server.fetched_full) == reads + 1, "only the import read"
        assert w.patterns() == set()


_GMAIL_LABELS = {"Label_1": "Newsletter", "Label_2": "Needs Reply",
                 "Label_3": "FYI"}


def _serve(p: Any, answer: Any) -> None:
    """Send each request of provider *p* to the function *answer*."""
    import httpx

    p._http = httpx.AsyncClient(
        transport=httpx.MockTransport(answer), base_url="https://mail.test")


def _labelled_mailbox(kind: str, mails: dict[str, dict], *,
                      label_list: bool = True) -> Any:
    """The real provider of *kind* with the read of a sync over *mails*:
    ``{provider id: {"thread", "sender", "labels"}}``. The real parser makes
    each message. With *label_list* False, Gmail answers 503 for its labels."""
    import httpx

    async def _yes() -> bool:
        return True

    async def _no_body(_pid: str) -> Any:
        raise RuntimeError("no body backfill here")

    if kind == "gmail":
        from email_ingestion.providers.gmail import GmailProvider

        def _answer(request: httpx.Request) -> httpx.Response:
            assert request.url.path.endswith("/labels"), request.url
            return httpx.Response(200, json={"labels": [
                {"id": i, "name": n, "type": "user"}
                for i, n in _GMAIL_LABELS.items()]}) if label_list \
                else httpx.Response(503)

        p: Any = GmailProvider({"access_token": "x", "refresh_token": "y"})
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(_answer), base_url="https://gmail.test")

        async def _client() -> Any:
            return client

        p._get_client = _client

        def _parse(pid: str, m: dict) -> Any:
            ids = {n: i for i, n in _GMAIL_LABELS.items()}
            return p._parse_gmail_message({
                "id": pid, "threadId": m["thread"], "snippet": "b",
                "labelIds": ["INBOX", *(ids[n] for n in m["labels"])],
                "internalDate": str(int(m["at"].timestamp() * 1000)),
                "payload": {"mimeType": "text/plain", "body": {"data": "Yg"},
                            "headers": [{"name": "From", "value": m["sender"]},
                                        {"name": "Subject", "value": "s"}]}})
    else:
        from email_ingestion.providers.outlook import OutlookProvider

        p = OutlookProvider({"access_token": "x", "refresh_token": "y"})
        _serve(p, lambda _request: httpx.Response(200, json={"value": [
            {"displayName": n} for n in _GMAIL_LABELS.values()]}))

        def _parse(pid: str, m: dict) -> Any:
            return p._parse_graph_message({
                "id": pid, "conversationId": m["thread"], "subject": "s",
                "parentFolderId": "inbox", "categories": list(m["labels"]),
                "receivedDateTime": m["at"].isoformat(),
                "from": {"emailAddress": {"address": m["sender"]}},
                "body": {"contentType": "text", "content": "b"}})

    async def _sync_messages(**_kw: Any) -> Any:
        from email_ingestion.providers.base import SyncResult

        if kind == "gmail":
            await p._ensure_label_names()
        read = [_parse(pid, m) for pid, m in mails.items()]
        return SyncResult(messages=read, messages_synced=len(read))

    p.authenticate, p.get_message = _yes, _no_body
    p.sync_messages = _sync_messages
    return p


def _set_provider_labels(db, message_id: str, before: list[str] | None) -> None:
    """The label set that the provider gave at the last read of the mail."""
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE email_messages SET labels = CAST(:l AS text[]) "
                       "WHERE id = CAST(:m AS uuid)"),
                  {"l": before, "m": message_id})


def _stored(db, box: str, *, sender: str, labels: list[str],
            remote: list[str]) -> tuple[str, str, dict]:
    """A stored mail with *labels*, which the provider gave at the last read
    (its Gmail ids and its Outlook names, so it serves both). Returns
    ``(message, provider id, the mail as the server holds it with the labels
    *remote*)``."""
    thread = f"lb-{uuid.uuid4().hex[:8]}"
    mid = _mail(db, box, thread, days_ago=1, sender=sender, categories=labels)
    ids = {n: i for i, n in _GMAIL_LABELS.items()}
    _set_provider_labels(
        db, mid, [*labels, *(ids[n] for n in labels if n in ids)])
    return mid, _pmid(db, mid), {
        "thread": thread, "sender": sender, "labels": remote,
        "at": NOW - timedelta(days=1)}


async def test_a_gmail_read_with_no_label_list_teaches_nothing(
    db, monkeypatch, provider,
):
    """(6635) Gmail did not answer the label list. The mail still has its
    label there, and the parse knows no name. The member did nothing."""
    mails: dict[str, dict] = {}
    w = _label_world(db, monkeypatch, "gmail",
                     _labelled_mailbox("gmail", mails, label_list=False))
    mid, pid, mails[pid] = _stored(
        db, w.box, sender=_SENDER, labels=["Newsletter"], remote=["Newsletter"])
    async with _as_member(db, db.org_b):
        assert await w.next_mail_matches()
        await w.sync()
        assert w.patterns() == set()
        assert await w.next_mail_matches()
    assert _labels(db, mid) == {"Newsletter"}


@pytest.mark.parametrize("kind", ["gmail", "microsoft"])
async def test_an_honest_label_list_still_teaches(
    db, monkeypatch, provider, kind,
):
    """(6635) The member removed one label, added one label and added a
    status label in the mail client. The learner still takes each act."""
    mails: dict[str, dict] = {}
    w = _label_world(db, monkeypatch, kind, _labelled_mailbox(kind, mails))
    _rule(db, w.box, "Needs Reply", "Needs Reply", "REPLY")
    removed, pid, mails[pid] = _stored(
        db, w.box, sender=_SENDER, labels=["Newsletter"], remote=[])
    added, pid, mails[pid] = _stored(
        db, w.box, sender="tips@example.com", labels=[], remote=["Newsletter"])
    asked, pid, mails[pid] = _stored(
        db, w.box, sender="buyer@example.com", labels=["FYI"],
        remote=["Needs Reply"])
    _status_row(db, w.box, mails[pid]["thread"], "FYI", asked, reason="ai")
    async with _as_member(db, db.org_b):
        await w.sync()
        assert w.patterns() == {("LABEL_REMOVED", _SENDER, True),
                                ("LABEL_ADDED", "tips@example.com", False)}
        assert not await w.next_mail_matches()
    assert (_labels(db, removed), _labels(db, added)) == (set(), {"Newsletter"})
    row = _row(db, w.box, mails[pid]["thread"])
    assert (row.status, row.reason) == ("NEEDS_REPLY", "Fix correction")


# ── 6c. A missing label is not always a removal (task 6640) ─────────────────
#
# Real here too: ``GmailProvider.sync_messages`` with its history read, its
# message fetch and its label list. ``_GmailServer`` answers the HTTP calls.


class _GmailServer:
    """The Gmail REST answers of one mailbox.

    ``lists`` holds the answer of each read of the label list, in order, and
    the last one repeats. An answer is ``{label id: name}``, a raw JSON body
    (``{"body": ...}``) or a status code. ``mails`` maps a provider id to
    ``(thread, sender, label ids)``. The history names a mail once for each
    :meth:`change`, and only for a history type that the read asks for."""

    def __init__(self, *lists: Any) -> None:
        self.lists = list(lists)
        self.mails: dict[str, tuple[str, str, list[str]]] = {}
        self.calls: list[str] = []
        self.events: list[tuple[str, str]] = []

    def change(self, pid: str, *, add: Any = (), remove: Any = ()) -> None:
        """A label change at Gmail, by the member or by an API call."""
        ids = self.mails[pid][2]
        ids[:] = [*(i for i in ids if i not in remove), *add]
        self.events.append(("labelAdded" if add else "labelRemoved", pid))

    def label_reads(self) -> int:
        return sum(path.endswith("/labels") for path in self.calls)

    def answer(self, request: Any) -> Any:
        import httpx

        path = request.url.path
        self.calls.append(path)
        if path.endswith("/labels"):
            got = self.lists.pop(0) if len(self.lists) > 1 else self.lists[0]
            if isinstance(got, int):
                return httpx.Response(got)
            if "body" in got:
                return httpx.Response(200, json=got["body"])
            return httpx.Response(200, json={"labels": [
                {"id": "INBOX", "name": "INBOX", "type": "system"},
                *({"id": i, "name": n, "type": "user"} for i, n in got.items())]})
        if path.endswith("/history"):
            start = int(request.url.params["startHistoryId"])
            kinds = request.url.params.get_list("historyTypes")
            return httpx.Response(200, json={
                "historyId": str(100 + len(self.events)), "history": [
                    {"id": str(n), "messages": [{"id": pid}],
                     kind.replace("label", "labels"): [
                         {"message": {"id": pid}, "labelIds": []}]}
                    for n, (kind, pid) in enumerate(self.events, 101)
                    if n > start and kind in kinds]})
        if path.endswith("/modify"):
            asked = json.loads(request.content)
            self.change(path.split("/")[-2], add=asked.get("addLabelIds", ()),
                        remove=asked.get("removeLabelIds", ()))
            return httpx.Response(200, json={})
        thread, sender, ids = self.mails[path.rsplit("/", 1)[1]]
        return httpx.Response(200, json={
            "id": path.rsplit("/", 1)[1], "threadId": thread, "snippet": "b",
            "labelIds": ids, "internalDate": str(int(
                (NOW - timedelta(days=1)).timestamp() * 1000)),
            "payload": {"mimeType": "text/plain", "body": {"data": "Yg"},
                        "headers": [{"name": "From", "value": sender},
                                    {"name": "Subject", "value": "s"}]}})

    def provider(self) -> Any:
        from email_ingestion.providers.gmail import GmailProvider

        async def _yes() -> bool:
            return True

        p = GmailProvider({"access_token": "x", "refresh_token": "y"})
        p.authenticate = _yes  # type: ignore[method-assign]
        _serve(p, self.answer)
        return p


def _gmail_world(db, monkeypatch, server: _GmailServer) -> Any:
    """:func:`_label_world` over *server*, with a history cursor. Each sync
    gets its own provider object, as in production."""
    import email_ingestion.scheduler as sched

    w = _label_world(db, monkeypatch, "gmail", None)
    monkeypatch.setattr(sched, "build_provider", lambda *_a: server.provider())
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE email_accounts SET last_history_id = '100' "
                       "WHERE id = CAST(:a AS uuid)"), {"a": w.box})

    def mail(labels: list[str], remote: list[str], sender: str = _SENDER, *,
             before: list[str] | None = None) -> str:
        """A stored mail with the names *labels*. Gmail gave the ids *before*
        at the last read, and it has the ids *remote* now."""
        thread = f"lb-{uuid.uuid4().hex[:8]}"
        mid = _mail(db, w.box, thread, days_ago=1, sender=sender,
                    categories=labels)
        _set_provider_labels(db, mid, before or [
            "INBOX", *(["Label_1"] if "Newsletter" in labels else [])])
        pid = _pmid(db, mid)
        server.mails[pid] = (thread, sender, list(remote))
        server.change(pid)
        return mid

    w.mail = mail
    return w


_NEWS = {"Label_1": "Newsletter"}
_REMOVED = {("LABEL_REMOVED", _SENDER, True)}


async def test_a_label_newer_than_the_cached_list_is_read_again(
    db, monkeypatch, provider,
):
    """(6640, 1) The label came after the sync read the list. The sync reads
    the list ONE more time for three mails, and it then knows the name."""
    server = _GmailServer({"Label_7": "Other"}, {"Label_7": "Other", **_NEWS})
    w = _gmail_world(db, monkeypatch, server)
    mids = [w.mail(["Newsletter"], ["INBOX", "Label_1"]) for _ in range(3)]
    async with _as_member(db, db.org_b):
        await w.sync()
        assert w.patterns() == set()
        assert await w.next_mail_matches()
    assert [_labels(db, m) for m in mids] == [{"Newsletter"}] * 3
    assert server.label_reads() == 2


@pytest.mark.parametrize("second", [{"Label_7": "Other"}, 503, {"body": {}}])
async def test_a_label_id_that_stays_unknown_teaches_nothing(
    db, monkeypatch, provider, second, caplog,
):
    """(6640, 1) The second read of the list does not know the id, or it
    fails. The mail then says nothing about its labels, and the sync asks no
    third time. A mail with known labels beside it still teaches. A failed read
    logs one warning, with the type of the error and nothing else."""
    server = _GmailServer({"Label_7": "Other", **_NEWS}, second,
                          {"Label_7": "Other", **_NEWS})
    w = _gmail_world(db, monkeypatch, server)
    mids = [w.mail(["Newsletter"], ["INBOX", "Label_9"]) for _ in range(3)]
    tips = w.mail([], ["INBOX", "Label_7"], "tips@example.com")
    _rule(db, w.box, "Other", "Other", None)
    async with _as_member(db, db.org_b):
        await w.sync()
        assert w.patterns() == {("LABEL_ADDED", "tips@example.com", False)}
        assert await w.next_mail_matches()
    assert [_labels(db, m) for m in mids] == [{"Newsletter"}] * 3
    assert _labels(db, tips) == {"Other"}
    assert server.label_reads() == 2
    assert [r.getMessage() for r in caplog.records
            if "label_list_failed" in r.getMessage()] == (
        ["gmail.label_list_failed error=HTTPStatusError"] if second == 503 else [])


async def test_a_sync_with_no_unknown_label_reads_the_list_once(
    db, monkeypatch, provider,
):
    """(6640) The count of calls is the count of main: one list, one history
    page and one read for each mail. A system id is never unknown, also when
    the list does not name it."""
    server = _GmailServer(_NEWS)
    w = _gmail_world(db, monkeypatch, server)
    w.mail(["Newsletter"], ["INBOX", "UNREAD", "IMPORTANT", "Label_1"])
    w.mail([], ["CATEGORY_UPDATES", "SENT", "STARRED", "YELLOW_STAR"])
    w.mail([], ["Label_1"], "tips@example.com")
    async with _as_member(db, db.org_b):
        await w.sync()
        assert w.patterns() == {("LABEL_ADDED", "tips@example.com", False)}
    assert sorted(p.rsplit("/", 1)[1][:2] for p in server.calls) == [
        "hi", "la", "pm", "pm", "pm"]


@pytest.mark.parametrize("mails", [1, 3])
async def test_a_label_that_the_member_removes_in_gmail_still_teaches(
    db, monkeypatch, provider, mails,
):
    """(6640, 3) The label is still in the list. One more read of the list
    proves it, for one mail and for several. The system ids of the mail hide
    no removal."""
    server = _GmailServer(_NEWS)
    w = _gmail_world(db, monkeypatch, server)
    mids = [w.mail(["Newsletter"], ["INBOX", "CATEGORY_UPDATES", "YELLOW_STAR"])
            for _ in range(mails)]
    async with _as_member(db, db.org_b):
        await w.sync()
        assert w.patterns() == _REMOVED
        assert not await w.next_mail_matches()
    assert [_labels(db, m) for m in mids] == [set()] * mails
    assert server.label_reads() == 2


@pytest.mark.parametrize(("then", "remote", "stored", "reads"), [
    pytest.param([{"Label_7": "Other"}], [], set(), 1, id="deleted"),
    pytest.param([_NEWS, {"Label_7": "Other"}], [], set(), 2,
                 id="deleted_after_the_first_list"),
    pytest.param([{"Label_1": "Marketing"}], ["Label_1"], {"Marketing"}, 1,
                 id="renamed"),
    pytest.param([{"Label_9": "Newsletter"}], [], set(), 1,
                 id="deleted_and_made_again"),
    pytest.param([_NEWS, {"Label_9": "Newsletter"}], [], set(), 2,
                 id="deleted_and_made_again_after_the_first_list"),
    pytest.param([_NEWS, 503], [], set(), 2, id="the_second_list_fails"),
    pytest.param([_NEWS, {"body": {}}], [], set(), 2,
                 id="the_second_list_is_empty"),
])
async def test_a_label_that_left_the_gmail_list_teaches_nothing(
    db, monkeypatch, provider, then, remote, stored, reads,
):
    """(6640, 3) The member deleted or renamed the label for the whole
    mailbox, so nobody judged one sender. Our copy follows the read. The id
    tells it with no second list, unless the label went during the sync."""
    server = _GmailServer(*then)
    w = _gmail_world(db, monkeypatch, server)
    _rule(db, w.box, "Marketing", "Marketing", None)
    mids = [w.mail(["Newsletter"], ["INBOX", *remote]) for _ in range(2)]
    async with _as_member(db, db.org_b):
        await w.sync()
        assert w.patterns() == set()
        assert await w.next_mail_matches()
    assert [_labels(db, m) for m in mids] == [stored] * 2
    assert server.label_reads() == reads


@pytest.mark.parametrize("body", [{}, {"labels": []}, {"labels": None}])
async def test_an_empty_answer_for_the_gmail_list_teaches_nothing(
    db, monkeypatch, provider, body,
):
    """(6640, 4) Gmail answered 200 with no label. Its list always names
    INBOX, so this is no list. The stored labels stay."""
    server = _GmailServer({"body": body})
    w = _gmail_world(db, monkeypatch, server)
    known = w.mail(["Newsletter"], ["INBOX", "Label_1"])
    plain = w.mail(["Newsletter"], ["INBOX"])
    async with _as_member(db, db.org_b):
        await w.sync()
        assert w.patterns() == set()
        assert await w.next_mail_matches()
    assert _labels(db, known) == _labels(db, plain) == {"Newsletter"}
    assert server.label_reads() == 2, "one for the sync, one for Label_1"


async def test_a_label_list_that_never_answers_costs_no_more_than_main(
    db, monkeypatch, provider,
):
    """(6640) Gmail answers 503 for its list. The sync asks once for each
    mail, as on main, and an unknown id adds no second read."""
    server = _GmailServer(503)
    w = _gmail_world(db, monkeypatch, server)
    mids = [w.mail(["Newsletter"], ["INBOX", "Label_1"]) for _ in range(2)]
    async with _as_member(db, db.org_b):
        await w.sync()
        assert w.patterns() == set()
    assert [_labels(db, m) for m in mids] == [{"Newsletter"}] * 2
    assert server.label_reads() == 2


async def test_a_gmail_label_renamed_and_named_back_during_a_sync_teaches_nothing(
    db, monkeypatch, provider,
):
    """(6640, 3) The first list has the new name, so the read has no
    "Newsletter". The second list has the old name again. The mail wears the
    label id all the time, so nobody took it off."""
    server = _GmailServer({"Label_1": "Digest"}, {**_NEWS, "Label_7": "Other"})
    w = _gmail_world(db, monkeypatch, server)
    mid = w.mail(["Newsletter"], ["INBOX", "Label_1"])
    w.mail([], ["INBOX", "Label_7"], "tips@example.com")
    async with _as_member(db, db.org_b):
        await w.sync()
        assert w.patterns() == set()
        assert await w.next_mail_matches()
    assert _labels(db, mid) == {"Digest"}, "our copy follows the read"


def _outlook_world(db, monkeypatch, answer: Any) -> Any:
    """:func:`_label_world` over Outlook. ``answer`` is the list of category
    names, a status code or a raw body. ``reads`` counts the list reads."""
    import httpx

    def _list(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/masterCategories"), request.url
        reads.append(1)
        if isinstance(answer, int):
            return httpx.Response(answer)
        return httpx.Response(200, json=answer if isinstance(answer, dict) else {
            "value": [{"displayName": n} for n in answer]})

    mails: dict[str, dict] = {}
    reads: list[int] = []
    p = _labelled_mailbox("microsoft", mails)
    _serve(p, _list)
    w = _label_world(db, monkeypatch, "microsoft", p)
    w.mails, w.reads, w.provider = mails, reads, p
    return w


@pytest.mark.parametrize(("answer", "remote", "want"), [
    pytest.param(["Newsletter"], [], _REMOVED, id="removed"),
    pytest.param(["Other"], [], set(), id="deleted"),
    pytest.param(["Marketing"], ["Marketing"], set(), id="renamed"),
    pytest.param(403, [], set(), id="no_access_to_the_list"),
    pytest.param(503, [], set(), id="no_answer"),
    pytest.param({}, [], set(), id="empty_answer"),
])
async def test_an_outlook_category_teaches_only_while_the_list_names_it(
    db, monkeypatch, provider, answer, remote, want,
):
    """(6640, 3) Outlook has the same rule, over its master categories. Our
    copy follows the read in each case. One list read covers two mails."""
    w = _outlook_world(db, monkeypatch, answer)
    _rule(db, w.box, "Marketing", "Marketing", None)
    mids = []
    for _ in range(2):
        mid, pid, w.mails[pid] = _stored(
            db, w.box, sender=_SENDER, labels=["Newsletter"], remote=remote)
        mids.append(mid)
    async with _as_member(db, db.org_b):
        await w.sync()
        assert w.patterns() == want
        assert await w.next_mail_matches() is (want == set())
    assert [_labels(db, m) for m in mids] == [set(remote)] * 2
    assert len(w.reads) == 1


async def test_an_outlook_sync_with_no_removal_reads_no_category_list(
    db, monkeypatch, provider,
):
    """(6640) An unchanged mail and an added label cost no call. A name that
    only changed its case is no removal. An old name of a label ("To Reply") is
    no removal of its new name."""
    w = _outlook_world(db, monkeypatch, ["Newsletter"])
    for sender, labels, remote in (
            (_SENDER, ["Newsletter"], ["Newsletter"]),
            ("shop@example.com", ["Newsletter"], ["newsletter"]),
            ("buyer@example.com", ["Needs Reply"], ["To Reply"]),
            ("tips@example.com", [], ["Newsletter"])):
        mid, pid, w.mails[pid] = _stored(
            db, w.box, sender=sender, labels=labels, remote=remote)
        if remote == ["To Reply"]:
            _set_provider_labels(db, mid, remote)
    async with _as_member(db, db.org_b):
        await w.sync()
        assert w.patterns() == {("LABEL_ADDED", "tips@example.com", False)}
    assert w.reads == []


@pytest.mark.parametrize("null", [False, True])
async def test_an_outlook_item_with_no_categories_key_teaches_nothing(
    db, monkeypatch, provider, null,
):
    """(6640, 4) Graph sent the item without ``categories``. The item says
    nothing about its labels, so the stored ones stay."""
    w = _outlook_world(db, monkeypatch, ["Newsletter"])
    mid, pid, w.mails[pid] = _stored(
        db, w.box, sender=_SENDER, labels=["Newsletter"], remote=[])
    parse = w.provider._parse_graph_message

    def _no_key(raw: dict) -> Any:
        raw.pop("categories")
        return parse({**raw, "categories": None} if null else raw)

    w.provider._parse_graph_message = _no_key
    async with _as_member(db, db.org_b):
        await w.sync()
        assert w.patterns() == set()
        assert await w.next_mail_matches()
    assert _labels(db, mid) == {"Newsletter"}


# ── 6d. Only a label that the provider moved teaches (task 6640, point 2) ───
#
# ``email_messages.labels`` holds the label set of the last honest provider
# read. Real here: both ``sync_messages``, both ``set_labels``, and the two
# halves of a rule label (``push_label`` and ``mirror_label``).


class _GraphServer:
    """The Graph REST answers of one Outlook mailbox. All mail is in the
    Inbox, and each sweep lists it. ``master`` holds the category list."""

    def __init__(self, *master: str) -> None:
        self.master = list(master)
        self.mails: dict[str, tuple[str, str, list[str]]] = {}
        self.list_reads = 0

    def change(self, pid: str, *, add: Any = (), remove: Any = ()) -> None:
        names = self.mails[pid][2]
        names[:] = [*(n for n in names if n not in remove), *add]

    def _item(self, pid: str) -> dict:
        thread, sender, names = self.mails[pid]
        return {"id": pid, "conversationId": thread, "subject": "s",
                "parentFolderId": "inbox", "categories": list(names),
                "receivedDateTime": (NOW - timedelta(days=1)).isoformat(),
                "from": {"emailAddress": {"address": sender}},
                "body": {"contentType": "text", "content": "b"}}

    def answer(self, request: Any) -> Any:
        import httpx

        path = request.url.path
        if path.endswith("/masterCategories"):
            if request.method == "POST":
                self.master.append(json.loads(request.content)["displayName"])
                return httpx.Response(201, json={})
            self.list_reads += 1
            return httpx.Response(200, json={
                "value": [{"displayName": n} for n in self.master]})
        if path.startswith("/me/messages/"):
            pid = path.rsplit("/", 1)[1]
            if request.method == "PATCH":
                self.mails[pid][2][:] = json.loads(request.content)["categories"]
            return httpx.Response(200, json=self._item(pid))
        if path == "/me/mailFolders/inbox/messages":
            return httpx.Response(200, json={
                "value": [self._item(pid) for pid in self.mails]})
        return httpx.Response(200, json={"value": []})

    def provider(self) -> Any:
        from email_ingestion.providers.outlook import OutlookProvider

        async def _yes() -> bool:
            return True

        p = OutlookProvider({"access_token": "x", "refresh_token": "y"})
        p.authenticate = _yes  # type: ignore[method-assign]
        _serve(p, self.answer)
        return p


#: The label ids of the Gmail server of :func:`_live_world`.
_LIVE = {"Newsletter": "Label_1", "Needs Reply": "Label_2", "FYI": "Label_3",
         "To Reply": "Label_4", "Tips": "Label_5"}


def _live_world(db, monkeypatch, kind: str) -> Any:
    """:func:`_label_world` over a server of *kind* whose mail changes between
    two syncs. ``arrive`` puts a mail at the provider, ``member`` changes its
    labels there, and ``rule`` writes a label as a rule action does."""
    import email_ingestion.scheduler as sched
    from gateway.routes.email.automation import actions

    server: Any = (_GmailServer({i: n for n, i in _LIVE.items()})
                   if kind == "gmail" else _GraphServer(*_LIVE))
    w = _label_world(db, monkeypatch, kind, None)
    monkeypatch.setattr(sched, "build_provider", lambda *_a: server.provider())
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE email_accounts SET last_history_id = :h "
                       "WHERE id = CAST(:a AS uuid)"),
                  {"a": w.box, "h": "100" if kind == "gmail" else None})

    def ids(names: Any) -> list[str]:
        return [_LIVE[n] if kind == "gmail" else n for n in names]

    def arrive(*names: str, sender: str = _SENDER) -> str:
        pid = f"pm-{uuid.uuid4().hex[:10]}"
        inbox = ["INBOX", "UNREAD"] if kind == "gmail" else []
        server.mails[pid] = (f"lb-{pid}", sender, [*inbox, *ids(names)])
        server.change(pid)
        return pid

    def member(pid: str, *, add: Any = (), remove: Any = ()) -> None:
        server.change(pid, add=ids(add), remove=ids(remove))

    def reads(pid: str) -> None:
        """The member opens the mail, so the provider sends it again."""
        if kind == "gmail":
            server.change(pid, remove=["UNREAD"])

    def mid(pid: str) -> str:
        with db.admin_engine.connect() as c:
            return str(c.execute(text(
                "SELECT id FROM email_messages WHERE provider_message_id = :p"),
                {"p": pid}).scalar_one())

    async def rule(pid: str, name: str, *, push: bool = True) -> None:
        if push:
            await actions.push_label(server.provider(), mid(pid), pid, name)
        async with _session(db) as s:
            await actions.mirror_label(s, mid(pid), name)

    w.server, w.arrive, w.member, w.rule = server, arrive, member, rule
    w.reads, w.mid, w.ids_of = reads, mid, ids
    w.stored = lambda pid: _labels(db, mid(pid))
    w.provider_set = lambda pid: set(_message(db, mid(pid)).labels or [])
    return w


_KINDS = pytest.mark.parametrize("kind", ["gmail", "microsoft"])


@_KINDS
async def test_a_rule_label_that_the_member_removes_later_teaches(
    db, monkeypatch, provider, kind,
):
    """(6640, 2) The normal life of a rule label, over three syncs. A rule
    writes it here and at the provider. The next sync reads the mail again,
    and the provider set then holds the label. The member removes it."""
    w = _live_world(db, monkeypatch, kind)
    pid = w.arrive()
    async with _as_member(db, db.org_b):
        await w.sync()
        await w.rule(pid, "Newsletter")
        assert not set(w.ids_of(["Newsletter"])) & w.provider_set(pid)
        await w.sync()
        assert set(w.ids_of(["Newsletter"])) <= w.provider_set(pid)
        assert (w.stored(pid), w.patterns()) == ({"Newsletter"}, set())
        w.member(pid, remove=["Newsletter"])
        await w.sync()
        assert (w.stored(pid), w.patterns()) == (set(), _REMOVED)
        assert not await w.next_mail_matches()


@_KINDS
async def test_a_label_of_a_provider_filter_that_the_member_removes_teaches(
    db, monkeypatch, provider, kind,
):
    """(6640, 2) The mail arrives with the label. Then the member removes it."""
    w = _live_world(db, monkeypatch, kind)
    pid = w.arrive("Newsletter")
    async with _as_member(db, db.org_b):
        await w.sync()
        assert (w.stored(pid), w.patterns()) == ({"Newsletter"}, set())
        w.member(pid, remove=["Newsletter"])
        await w.sync()
        assert w.patterns() == _REMOVED


@_KINDS
async def test_a_label_that_the_provider_does_not_have_yet_teaches_nothing(
    db, monkeypatch, provider, kind,
):
    """(6640, 2) Metorite wrote the label here, and the push failed or did not
    run yet. A sync reads the mail. Nobody removed the label. When the push
    did reach the provider before the read, nothing teaches either."""
    w = _live_world(db, monkeypatch, kind)
    failed, pushed = w.arrive(), w.arrive(sender="tips@example.com")
    async with _as_member(db, db.org_b):
        await w.sync()
        await w.rule(failed, "Newsletter", push=False)
        await w.rule(pushed, "Newsletter")
        w.reads(failed)
        await w.sync()
        assert w.patterns() == set()
        assert await w.next_mail_matches()
    assert (w.stored(failed), w.stored(pushed)) == (set(), {"Newsletter"})


@_KINDS
async def test_a_label_that_only_metorite_removed_teaches_no_add(
    db, monkeypatch, provider, kind,
):
    """(6640, 2) Metorite took the label off here, and the provider never got
    that. The next read brings it back. Nobody added it. A label that the
    member adds to the same mail still teaches."""
    w = _live_world(db, monkeypatch, kind)
    _rule(db, w.box, "Tips", "Tips", None)
    pid = w.arrive("Newsletter")
    both = w.arrive("Tips", sender="tips@example.com")
    async with _as_member(db, db.org_b):
        await w.sync()
        _set_labels(db, w.mid(pid), [])
        _set_labels(db, w.mid(both), [])
        w.reads(pid)
        w.member(both, add=["Newsletter"])
        await w.sync()
        assert w.patterns() == {("LABEL_ADDED", "tips@example.com", False)}
    assert w.stored(pid) == {"Newsletter"}
    assert w.stored(both) == {"Tips", "Newsletter"}
    with db.admin_engine.connect() as c:
        rows = c.execute(text("SELECT count(*) FROM email_rule_patterns "
                              "WHERE account_id = CAST(:a AS uuid)"), {"a": w.box})
        assert rows.scalar_one() == 1, "Tips came back, and it is no add"


def _label_run(db, box: str, label: str, pid: str, mid: str | None) -> str:
    """The one rule of *box* put *label* on the mail *pid*. Returns the id of
    the run in the History."""
    with db.admin_engine.begin() as c:
        rid = c.execute(text(
            "UPDATE email_actions SET label = :l WHERE rule_id = (SELECT id "
            "FROM email_rules WHERE account_id = CAST(:a AS uuid)) "
            "RETURNING rule_id"), {"a": box, "l": label}).scalar_one()
        return str(c.execute(text(
            "INSERT INTO email_executed_rules (account_id, rule_id, message_id, "
            "provider_message_id, actions_taken, organization_id) VALUES "
            "(CAST(:a AS uuid), :r, CAST(:m AS uuid), :p, '[\"LABEL\"]', "
            "CAST(:o AS uuid)) RETURNING id"),
            {"a": box, "r": rid, "m": mid, "p": pid, "o": db.org_b}).scalar_one())


async def test_the_undo_of_a_rule_works_when_our_row_of_the_mail_is_gone(
    db, monkeypatch, provider,
):
    """(6640, 2) The run then has no message. Undo still takes the label off at
    the provider."""
    from gateway.routes.email.automation import runner

    w = _live_world(db, monkeypatch, "gmail")
    monkeypatch.setattr(
        runner, "_instantiate_provider", lambda *_a: w.server.provider())
    pid = w.arrive("Newsletter")
    async with _as_member(db, db.org_b):
        run = _label_run(db, w.box, "Newsletter", pid, None)
        got = await runner.undo_execution(run, user=SimpleNamespace(email=ME))
    assert got["reversed"] == ["removed label(s): Newsletter"]
    assert _LIVE["Newsletter"] not in w.server.mails[pid][2]


@pytest.mark.parametrize(("kind", "label", "push"), [
    pytest.param("gmail", "Newsletter", True, id="gmail"),
    pytest.param("gmail", "newsletter", True, id="gmail_other_case"),
    pytest.param("gmail", "Newsletter", False, id="gmail_push_fails"),
    pytest.param("microsoft", "Newsletter", True, id="graph"),
    pytest.param("microsoft", "Newsletter", False, id="graph_push_fails"),
])
async def test_the_undo_of_a_rule_teaches_nothing(
    db, monkeypatch, provider, kind, label, push,
):
    """(6640, 2) Undo in the History of the rules takes the label off at the
    provider, so it takes it off here too. The other label of the mail stays.
    When the provider refuses, the label stays on both sides. The next sync
    finds no act of the member in either case."""
    from gateway.routes.email.automation import runner

    w = _live_world(db, monkeypatch, kind)
    monkeypatch.setattr(
        runner, "_instantiate_provider", lambda *_a: w.server.provider())
    pid = w.arrive("Tips")
    async with _as_member(db, db.org_b):
        await w.sync()
        await w.rule(pid, "Newsletter")
        w.reads(pid)
        await w.sync()
        run = _label_run(db, w.box, label, pid, w.mid(pid))
        if not push:
            async def _refuses(*_a: Any, **_kw: Any) -> None:
                raise RuntimeError("the provider refuses")

            monkeypatch.setattr(type(w.server.provider()), "set_labels", _refuses)
        got = await runner.undo_execution(
            run, user=SimpleNamespace(email=ME))
        assert got == {"status": "UNDONE", "reversed": (
            [f"removed label(s): {label}"] if push else [])}
        left = {"Tips"} if push else {"Tips", "Newsletter"}
        here = w.stored(pid)
        w.reads(pid)
        await w.sync()
        assert (w.patterns(), here, w.stored(pid)) == (set(), left, left)
        assert await w.next_mail_matches()


@pytest.mark.parametrize(("kind", "before", "labels", "remote", "want"), [
    pytest.param("gmail", None, ["Newsletter"], [], set(), id="gmail_null"),
    pytest.param("gmail", None, [], ["Newsletter"], set(), id="gmail_null_add"),
    pytest.param("gmail", [], ["Newsletter"], [], set(), id="gmail_empty"),
    pytest.param("gmail", ["Newsletter"], ["Newsletter"], [], set(),
                 id="gmail_names"),
    pytest.param("microsoft", None, ["Newsletter"], [], set(), id="graph_null"),
    pytest.param("microsoft", None, [], ["Newsletter"], set(),
                 id="graph_null_add"),
    pytest.param("microsoft", ["newsletter"], ["newsletter"], [], _REMOVED,
                 id="graph_lower_case"),
])
async def test_an_old_row_teaches_right_or_nothing(
    db, monkeypatch, provider, kind, before, labels, remote, want,
):
    """(6640, 2) A row with no provider set, or with one in another form."""
    w = _live_world(db, monkeypatch, kind)
    pid = w.arrive()
    async with _as_member(db, db.org_b):
        await w.sync()
        _set_labels(db, w.mid(pid), labels)
        _set_provider_labels(db, w.mid(pid), before)
        w.member(pid, add=remote)
        await w.sync()
        assert w.patterns() == want


@_KINDS
@pytest.mark.parametrize("label", ["Needs Reply", "To Reply"])
async def test_a_status_label_that_the_member_adds_still_sets_the_status(
    db, monkeypatch, provider, kind, label,
):
    """(6640, 2) As on main, for the name of today and for the old one. The
    mail also has a local "FYI" that the provider never got. That label hides
    no act of the member."""
    w = _live_world(db, monkeypatch, kind)
    _rule(db, w.box, label, label, "REPLY")
    pid = w.arrive(sender="buyer@example.com")
    async with _as_member(db, db.org_b):
        await w.sync()
        await w.rule(pid, "FYI", push=False)
        thread = _message(db, w.mid(pid)).thread_id
        _status_row(db, w.box, thread, "FYI", w.mid(pid), reason="ai")
        w.member(pid, add=[label])
        await w.sync()
        assert w.patterns() == set()
    row = _row(db, w.box, thread)
    assert (row.status, row.reason) == ("NEEDS_REPLY", "Fix correction")


async def test_a_removal_during_a_sync_with_no_label_list_teaches_later(
    db, monkeypatch, provider,
):
    """(6640, 2) ``persist`` keeps the provider set of the last HONEST read,
    so a read with no label list hides no act of the member."""
    w = _live_world(db, monkeypatch, "gmail")
    pid = w.arrive("Newsletter")
    good = w.server.lists
    async with _as_member(db, db.org_b):
        await w.sync()
        w.member(pid, remove=["Newsletter"])
        w.server.lists = [503]
        await w.sync()
        assert (w.stored(pid), w.patterns()) == ({"Newsletter"}, set())
        w.server.lists = good
        w.reads(pid)
        await w.sync()
        assert (w.stored(pid), w.patterns()) == (set(), _REMOVED)


@pytest.mark.parametrize("second", [503, "names_no_new_id"])
async def test_a_named_label_beside_an_unknown_id_is_still_news(
    db, monkeypatch, provider, second,
):
    """(6640, 1) The member adds "Needs Reply", "Tips" and a brand-new label,
    and takes "Newsletter" off. The label list never names the new id. The sync
    adds the two names and teaches them, and it takes nothing off. The next
    honest read still finds the removal and the new label, each one time."""
    w = _live_world(db, monkeypatch, "gmail")
    old, new = w.server.lists[0], {**w.server.lists[0], "Label_9": "Brand New"}
    _rule(db, w.box, "Needs Reply", "Needs Reply", "REPLY")
    for name in ("Tips", "Brand New"):
        _rule(db, w.box, name, name, None)

    def learned() -> set[tuple[str, str]]:
        with db.admin_engine.connect() as c:
            return {(r.name, r.source) for r in c.execute(text(
                "SELECT r.name, p.source FROM email_rule_patterns p JOIN "
                "email_rules r ON r.id = p.rule_id WHERE p.account_id = "
                "CAST(:a AS uuid)"), {"a": w.box})}

    pid = w.arrive("Newsletter")
    async with _as_member(db, db.org_b):
        await w.sync()
        _set_labels(db, w.mid(pid), ["newsletter"])
        thread = _message(db, w.mid(pid)).thread_id
        _status_row(db, w.box, thread, "FYI", w.mid(pid), reason="ai")
        w.member(pid, add=["Needs Reply", "Tips"], remove=["Newsletter"])
        w.server.change(pid, add=["Label_9"])
        w.server.lists = [old, 503 if second == 503 else old]
        await w.sync()
        row = _row(db, w.box, thread)
        assert (row.status, row.reason) == ("NEEDS_REPLY", "Fix correction")
        assert learned() == {("Tips", "LABEL_ADDED")}
        assert w.stored(pid) == {"newsletter", "Needs Reply", "Tips"}
        assert {"Label_1", "Label_2", "Label_5"} <= w.provider_set(pid)
        assert "Label_9" not in w.provider_set(pid)
        w.server.lists = [new]
        w.reads(pid)
        await w.sync()
        assert learned() == {
            ("Tips", "LABEL_ADDED"), ("Brand New", "LABEL_ADDED"),
            ("Newsletter", "LABEL_REMOVED")}
        assert w.stored(pid) == {"Needs Reply", "Tips", "Brand New"}


async def test_a_named_label_that_we_store_in_another_form_is_not_doubled(
    db, monkeypatch, provider,
):
    """(6640, 1) The same read, over "newsletter" and "Needs Reply" here, and
    "Newsletter" and the old name "To Reply" at Gmail."""
    w = _live_world(db, monkeypatch, "gmail")
    pid = w.arrive("Newsletter", "To Reply")
    async with _as_member(db, db.org_b):
        await w.sync()
        _set_labels(db, w.mid(pid), ["newsletter", "Needs Reply"])
        w.server.change(pid, add=["Label_9"])
        await w.sync()
        assert w.patterns() == set()
    assert sorted(_message(db, w.mid(pid)).categories) == [
        "Needs Reply", "Newsletter"]


async def test_an_unknown_id_on_a_row_with_no_provider_set_changes_nothing(
    db, monkeypatch, provider,
):
    """(6640, 1) The row has nothing to compare with, so it keeps its labels."""
    w = _live_world(db, monkeypatch, "gmail")
    pid = w.arrive("Tips")
    async with _as_member(db, db.org_b):
        await w.sync()
        _set_labels(db, w.mid(pid), ["Newsletter"])
        _set_provider_labels(db, w.mid(pid), None)
        w.server.change(pid, add=["Label_9"])
        await w.sync()
        assert (w.stored(pid), w.patterns()) == ({"Newsletter"}, set())
    assert _message(db, w.mid(pid)).labels is None


@_KINDS
async def test_one_deleted_label_silences_the_whole_mail(
    db, monkeypatch, provider, kind,
):
    """(6640, 3) The member removes "Newsletter" from the mail, and deletes the
    label "Tips" for the whole mailbox in the same sync. The mail teaches
    nothing. A mail beside it that lost only "Newsletter" teaches."""
    w = _live_world(db, monkeypatch, kind)
    both = w.arrive("Newsletter", "Tips", sender="tips@example.com")
    one = w.arrive("Newsletter")
    async with _as_member(db, db.org_b):
        await w.sync()
        w.member(both, remove=["Newsletter", "Tips"])
        w.member(one, remove=["Newsletter"])
        if kind == "gmail":
            names = w.server.lists[0]
            w.server.lists = [names, {
                i: n for i, n in names.items() if n != "Tips"}]
        else:
            w.server.master.remove("Tips")
        await w.sync()
        assert w.patterns() == _REMOVED
    assert (w.stored(both), w.stored(one)) == (set(), set())


@_KINDS
async def test_the_mark_done_cleaner_still_sees_a_label_that_came_back(
    db, monkeypatch, provider, kind,
):
    """(6640, 2) The provider set did not move, so nothing teaches. But the
    hook still gets the mail, and a Done thread gets its labels again."""
    _flag(monkeypatch, db.org_b)
    w = _live_world(db, monkeypatch, kind)
    _rule(db, w.box, "Needs Reply", "Needs Reply", "REPLY")
    pid = w.arrive("Needs Reply")
    async with _as_member(db, db.org_b):
        await w.sync()
        thread = _message(db, w.mid(pid)).thread_id
        await _resolve(db, w.box, thread)
        assert w.stored(pid) == {"Done"}
        w.reads(pid)
        await w.sync()
    assert w.stored(pid) == {"Done"}
    assert _row(db, w.box, thread).status == "DONE"


# ── 7. The locks of the click and the sweep (N5, N4) ────────────────────────

async def test_a_key_share_lock_does_not_make_the_click_skip_the_labels(
    db, monkeypatch, provider,
):
    """(N5) An insert of a child row holds ``FOR KEY SHARE`` on its message
    row. The click takes the rows ``FOR NO KEY UPDATE NOWAIT``, which does not
    conflict, so it sets the local labels in the request."""
    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    thread, first, sent, undated, nudge = _follow_up_thread(db, box)
    with db.admin_engine.connect() as c:
        tx = c.begin()
        c.execute(text(
            "SELECT id FROM email_messages WHERE id = CAST(:m AS uuid) "
            "FOR KEY SHARE"), {"m": sent})
        try:
            await asyncio.wait_for(
                _resolve(db, box, thread, run_jobs=False), _CLICK_S)
        finally:
            tx.rollback()
    assert not _all(db, first, sent, undated, nudge) & _OPEN
    assert "Done" in _all(db, first, sent)


async def test_the_sweep_authenticates_once(db, monkeypatch, provider):
    """(N4) The sweep heals each held thread with ONE provider."""
    from gateway.routes.email.automation import mark_done

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    threads = [_follow_up_thread(db, box) for _ in range(3)]
    for thread, *_rest in threads:
        await _resolve(db, box, thread)
    for _thread, _first, sent, *_rest in threads:
        _set_labels(db, sent, ["Follow-up"])
    calls = []
    real = provider.authenticate

    async def _auth() -> bool:
        calls.append(1)
        return await real()

    provider.authenticate = _auth  # type: ignore[method-assign]
    async with _as_member(db, db.org_b):
        healed = await mark_done.heal_held(box)
    assert healed == 3
    assert len(calls) == 1
    for _thread, first, sent, undated, nudge in threads:
        assert not _all(db, first, sent, undated, nudge) & _OPEN
        assert provider.remote[_pmid(db, sent)] == set()


# ── 8. Fix round 5: the sweep with no provider, and a member write (F1, F2) ──

@pytest.mark.parametrize("fault", ["refused", "raises"])
async def test_the_sweep_repairs_each_thread_when_the_provider_fails(
    db, monkeypatch, provider, fault,
):
    """(F1) The provider refuses to authenticate, or the try raises. The sweep
    still repairs the local labels of each held thread, and it tries the
    provider once. Both faults behave the same."""
    from gateway.routes.email.automation import mark_done

    _flag(monkeypatch, db.org_b)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    threads = [_follow_up_thread(db, box) for _ in range(3)]
    for thread, *_rest in threads:
        await _resolve(db, box, thread)
    for _thread, _first, sent, *_rest in threads:
        _set_labels(db, sent, ["Follow-up"])
    calls = []

    async def _auth() -> bool:
        calls.append(1)
        if fault == "raises":
            raise RuntimeError("the token endpoint is down")
        return False

    provider.authenticate = _auth  # type: ignore[method-assign]
    provider.calls.clear()
    async with _as_member(db, db.org_b):
        healed = await mark_done.heal_held(box)
    assert healed == 3
    assert len(calls) == 1
    assert provider.calls == []
    for _thread, first, sent, undated, nudge in threads:
        assert not _all(db, first, sent, undated, nudge) & _OPEN
        assert "Done" in _all(db, first, sent)


@pytest.mark.parametrize("act", ["move_back", "reopen", "dismiss", "fix"])
async def test_a_member_write_during_a_correction_beats_the_learner(
    db, monkeypatch, provider, act,
):
    """(F2) The learner reads the rows once, before its corrections. While
    the correction of A waits for the provider, the member writes B: Mark
    done and then "Move back", Mark done and then a reopen, a dismiss, or the
    Fix. The later correction of B must not replace that write."""
    from gateway.routes.email.automation import mark_done, replyzero

    _flag(monkeypatch, db.org_b)
    entered, release = asyncio.Event(), asyncio.Event()
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    _rule(db, box, "Needs Reply", "Needs Reply", "REPLY")
    a, a_old, a_new = _learner_thread(db, box)
    b, b_old, b_new = _learner_thread(db, box)
    _seed_remote(db, provider, a_old, a_new, b_old, b_new)
    for m in (a_new, b_new):
        provider.remote[_pmid(db, m)] = {"Needs Reply"}
    _quick_jobs(monkeypatch)
    _pause_authenticate(provider, entered, release)
    want = {"move_back": ("AWAITING", mark_done.RESTORED_REASON),
            "reopen": ("NEEDS_REPLY", mark_done.REOPENED_REASON),
            "dismiss": ("FYI", "Dismissed by the user"),
            "fix": ("AWAITING", "Fix correction")}[act]

    async with _as_member(db, db.org_b):
        learner = asyncio.create_task(_sync_stores_the_remote(
            db, box, provider, a_new, b_new))
        try:
            await asyncio.wait_for(entered.wait(), 30)
            if act == "fix":
                await replyzero.apply_thread_status_correction(
                    box, b, "AWAITING_REPLY")
            elif act == "dismiss":
                await _resolve(db, box, b, dismiss=True)
            else:
                await _resolve(db, box, b)
                body: dict[str, Any] = {"done": False}
                if act == "move_back":
                    body["restore"] = {"status": "AWAITING"}
                await _resolve(db, box, b, **body)
        finally:
            release.set()
        await asyncio.wait_for(learner, 60)

    assert _row(db, box, a).status == "NEEDS_REPLY"
    row = _row(db, box, b)
    assert (row.status, row.reason) == want
    if act == "move_back":
        assert "Awaiting Reply" in _labels(db, b_new)
        assert "Needs Reply" not in _all(db, b_old, b_new)
        _remote_matches_mirror(db, provider, b_old, b_new)


async def test_new_inbound_mail_during_a_correction_lets_the_learner_work(
    db, monkeypatch, provider,
):
    """(F2) The guard reads the reason of the member. New inbound mail on B,
    which an automated write classifies during the correction of A, is no
    write of the member. So the correction of B still writes."""
    _flag(monkeypatch, db.org_b)
    entered, release = asyncio.Event(), asyncio.Event()
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    _rule(db, box, "Needs Reply", "Needs Reply", "REPLY")
    _a, a_old, a_new = _learner_thread(db, box)
    b, b_old, b_new = _learner_thread(db, box)
    _seed_remote(db, provider, a_old, a_new, b_old, b_new)
    for m in (a_new, b_new):
        provider.remote[_pmid(db, m)] = {"Needs Reply"}
    _quick_jobs(monkeypatch)
    _pause_authenticate(provider, entered, release)

    async with _as_member(db, db.org_b):
        learner = asyncio.create_task(_sync_stores_the_remote(
            db, box, provider, a_new, b_new))
        try:
            await asyncio.wait_for(entered.wait(), 30)
            newer = _mail(db, box, b, days_ago=0.5)
            await _project(db, box, newer, "FYI")
            assert _row(db, box, b).status == "FYI"
        finally:
            release.set()
        await asyncio.wait_for(learner, 60)

    row = _row(db, box, b)
    assert (row.status, row.reason) == ("NEEDS_REPLY", "Fix correction")


# ── 9. A sync that read the mail before the push of a Fix (task 6501) ────────
#
# Real here: Postgres under RLS, ``scheduler._sync_account`` with its lock and
# phases, the persist upsert, the label learner hook, the Fix and its label
# job. Fake: the mail server (``_MailServer``), the key store and the invites
# hook, which stays unset.

class _MailServer(_Provider):
    """``_Provider`` with the read of a sync. ``sync_messages`` copies the
    labels as the server holds them NOW. With ``hold_read``, it then sets the
    first event and waits for the second, so a write can land after the read."""

    REKEYS_MESSAGE_IDS = False

    def __init__(self, db, *message_ids: str) -> None:
        super().__init__()
        self._mails = [_message(db, m) for m in message_ids]
        _seed_remote(db, self, *message_ids)
        self.hold_read: tuple[asyncio.Event, asyncio.Event] | None = None
        #: The same wait BEFORE the read: the sync started, and it read nothing.
        self.hold_start: tuple[asyncio.Event, asyncio.Event] | None = None
        #: The messages that refuse a label, by provider id.
        self.refuse_pmids: set[str] = set()
        #: IMAP: a label call does nothing, and it is no error.
        self.no_labels = False
        #: Each ``set_labels`` raises, as Graph does on a 429 or a 5xx.
        self.refuse_labels = False
        #: The messages that the server does not know, by provider id.
        self.gone: set[str] = set()
        #: Each :meth:`message_labels` read, and what it raises, if anything.
        self.reads: list[str] = []
        self.read_fault: Exception | None = None
        #: Runs after a :meth:`message_labels` read, before its answer.
        self.after_read: Any = None
        #: How many ``authenticate`` calls came, and their answer.
        self.sign_ins = 0
        self.signed_in = True
        #: Outlook: a sync reads only the mails whose labels changed since the
        #: last one. ``None``: each sync reads each mail.
        self.told: dict[str, set[str]] | None = None

    async def authenticate(self) -> bool:
        self.sign_ins += 1
        return self.signed_in

    async def message_labels(self, pmid: str) -> set[str] | None:
        self.reads.append(pmid)
        if self.read_fault:
            raise self.read_fault
        got = None if pmid in self.gone else set(self.remote[pmid])
        if self.after_read:
            await self.after_read()
        return got

    def export_credentials(self) -> dict:
        return {}

    def label_name(self, label_id):
        return label_id

    async def labels_listed_now(self, label_ids):
        return {name: name for name in label_ids}

    async def get_message(self, _pid):
        raise RuntimeError("no body backfill here")

    async def set_labels(self, pmid, add=None, remove=None) -> None:
        if self.no_labels:
            return
        if self.refuse_labels or pmid in self.refuse_pmids:
            raise RuntimeError("the mail server is busy")
        await super().set_labels(pmid, add, remove)

    async def sync_messages(self, **_kw):
        from email_ingestion.providers.base import (
            EmailAddress,
            EmailMessage,
            SyncResult,
        )

        if self.hold_start:
            (entered, release), self.hold_start = self.hold_start, None
            entered.set()
            await release.wait()
        read = [EmailMessage(
            provider_message_id=m.provider_message_id, thread_id=m.thread_id,
            folder=m.folder, subject=m.subject, body_text=m.body_text,
            from_address=EmailAddress(name="", email=THEM),
            received_at=m.received_at, categories_authoritative=True,
            # Outlook gives the same names in both.
            labels=sorted(self.remote[m.provider_message_id]),
            categories=sorted(self.remote[m.provider_message_id]))
            for m in self._mails
            if self.told is None
            or self.told.get(m.provider_message_id)
            != self.remote[m.provider_message_id]]
        if self.told is not None:
            self.told = {pmid: set(labs) for pmid, labs in self.remote.items()}
        if self.hold_read:
            (entered, release), self.hold_read = self.hold_read, None
            entered.set()
            await release.wait()
        return SyncResult(messages=read, messages_synced=len(read))


def _stored_long_ago(db, *threads: str) -> None:
    """The sync stored each mail of *threads* when it came."""
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE email_messages SET created_at = received_at "
                       "WHERE thread_id = ANY(:t)"), {"t": list(threads)})


def _fix_world(db, monkeypatch, *, flag: str, rules: bool = True,
               older: int = 0, stale: bool = True):
    """A thread that is FYI here and at the mail server, and a real sync.
    *flag* is ``EMAIL_MARK_DONE_ORGS``. *stale* is ``EMAIL_STALE_LABEL_ORGS``.
    *older* is the count of older messages of the thread that wear "FYI"."""
    import email_ingestion.scheduler as sched
    from acb_common import get_settings
    from acb_llm import key_store
    from email_ingestion.post_sync import hooks
    from gateway.routes.email import core, scheduler_hooks
    from gateway.routes.email.automation import mark_done, replyzero

    _flag(monkeypatch, db.org_b if flag == "on" else "")
    monkeypatch.setattr(get_settings(), "email_stale_label_orgs",
                        db.org_b if stale else "")
    monkeypatch.setattr(get_settings(), "email_semantic_search_enabled", False)
    box = _account(db.admin_engine, org=db.org_b, owner=ME)
    with db.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE email_accounts SET initial_sync_done = true, "
            "import_phase = 'done', import_since = :s, last_synced_at = now() "
            "WHERE id = CAST(:a AS uuid)"),
            {"a": box, "s": NOW - timedelta(days=30)})
    if rules:
        for name, key in (("Needs Reply", "REPLY"), ("FYI", "FYI"),
                          ("Awaiting Reply", "AWAITING_REPLY"),
                          ("Done", "DONE")):
            _rule(db, box, name, name, key)
    thread = f"fx-{uuid.uuid4().hex[:8]}"
    mail = _mail(db, box, thread, days_ago=2, categories=["FYI"])
    _status_row(db, box, thread, "FYI", mail, reason="ai", days_ago=1)
    others = [_mail(db, box, thread, days_ago=3 + n, categories=["FYI"])
              for n in range(older)]
    _stored_long_ago(db, thread)
    server = _MailServer(db, mail, *others)

    store = SimpleNamespace(decrypt=lambda _raw: "{}", encrypt=lambda raw: raw)
    monkeypatch.setattr(key_store, "get_key_store", lambda: store)
    monkeypatch.setattr(sched, "build_provider", lambda *_a: server)
    for mod in (core, mark_done, replyzero):
        monkeypatch.setattr(mod, "_instantiate_provider", lambda *_a, **_kw: server)
    monkeypatch.setattr(
        hooks, "learn_label_changes", scheduler_hooks.learn_label_changes)

    async def sync(**kw: Any) -> None:
        got = await sched._sync_account(box, organization_id=db.org_b, **kw)
        assert "error" not in got, got

    async def fix(key: str = "REPLY") -> None:
        got = await replyzero.apply_thread_status_correction(box, thread, key)
        assert got["ok"], got

    def state() -> tuple[str, set[str], set[str]]:
        """The status, the label in the app and the label at the server."""
        return (_row(db, box, thread).status, _labels(db, mail),
                server.remote[_pmid(db, mail)])

    return SimpleNamespace(server=server, sync=sync, fix=fix, state=state,
                           mail=mail, pmid=_pmid(db, mail), box=box,
                           thread=thread, others=others,
                           opinion=lambda: _opinion(db, box, thread))


def _opinion(db, box: str, thread: str) -> tuple[list[str] | None, bool]:
    """The labels that the LAST write of the row replaced, and whether its push
    finished. ``(None, False)`` when that write was no act with labels."""
    with db.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT labels_before AS labels, "
            "labels_pushed_at >= classified_at AS counts, "
            "labels_pushed_at > classified_at AS whole "
            "FROM email_thread_status WHERE account_id = CAST(:a AS uuid) AND thread_id = :t"),
            {"a": box, "t": thread}).one()
    return (row.labels, row.whole) if row.counts else (None, False)


async def _in_a_sync(w, act, *, before_read: bool) -> None:
    """Run *act* inside a sync, before or after it reads the mail."""
    entered, release = asyncio.Event(), asyncio.Event()
    setattr(w.server, "hold_start" if before_read else "hold_read",
            (entered, release))
    sync = asyncio.create_task(w.sync())
    try:
        await asyncio.wait_for(entered.wait(), 30)
        await act()
    finally:
        release.set()
    await asyncio.wait_for(sync, 60)


_FIXED = ("NEEDS_REPLY", {"Needs Reply"}, {"Needs Reply"})


async def _fix_inside_a_read(w) -> None:
    """A sync reads the mail. Then the whole Fix runs. Then the sync stores."""
    async def act() -> None:
        await w.fix()
        assert w.state() == _FIXED, "the Fix is whole before the sync stores"

    await _in_a_sync(w, act, before_read=False)


@pytest.mark.parametrize("flag", ["on", "off"])
async def test_a_sync_that_read_before_the_fix_keeps_the_fix(
    db, monkeypatch, flag,
):
    """(6501) The sync read "FYI", and then the member fixed the thread to
    Needs Reply. Nobody changed a label in the mail client."""
    w = _fix_world(db, monkeypatch, flag=flag)
    async with _as_member(db, db.org_b):
        await _fix_inside_a_read(w)
    assert w.state() == _FIXED


@pytest.mark.parametrize("flag", ["on", "off"])
async def test_a_sync_between_the_fix_and_its_push_keeps_the_fix(
    db, monkeypatch, flag,
):
    """(6501) The Fix set the status and the local label. Its push waits at
    the mail server, and a whole sync reads and stores meanwhile."""
    w = _fix_world(db, monkeypatch, flag=flag)
    entered, release = asyncio.Event(), asyncio.Event()
    w.server.pause = (lambda *_a: True, entered, release)
    async with _as_member(db, db.org_b):
        fix = asyncio.create_task(w.fix())
        try:
            await asyncio.wait_for(entered.wait(), 30)
            assert w.state() == ("NEEDS_REPLY", {"Needs Reply"}, {"FYI"})
            await w.sync()
        finally:
            release.set()
        await asyncio.wait_for(fix, 60)
    assert w.state() == _FIXED


@pytest.mark.parametrize("flag", ["on", "off"])
async def test_a_sync_after_a_push_that_never_came_keeps_the_fix(
    db, monkeypatch, flag,
):
    """(6501) The mail server refused the label of the Fix. The next syncs
    read the old label there. The status and the app stay right. ⚠️ The mail
    server keeps the old label: part 2 of task 6501 sends the label again, and
    it turns the last line of this test around."""
    w = _fix_world(db, monkeypatch, flag=flag)
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        w.server.refuse_labels = False
        assert w.opinion() == (["FYI"], False)
        for _ in range(2):
            await w.sync()
            assert w.state() == ("NEEDS_REPLY", {"Needs Reply"}, {"FYI"})
    assert w.opinion() == (["FYI"], False)


async def test_a_stale_read_does_not_change_the_label_in_the_app(
    db, monkeypatch,
):
    """(6501) The mailbox has no conversation rule, so the learner does
    nothing. The persist alone must not put the old label in the app."""
    w = _fix_world(db, monkeypatch, flag="off", rules=False)
    async with _as_member(db, db.org_b):
        await _fix_inside_a_read(w)
    assert w.state() == _FIXED


@pytest.mark.parametrize("flag", ["on", "off"])
@pytest.mark.parametrize("minutes", [0, 5, 60])
@pytest.mark.parametrize("label,status", [
    ("Awaiting Reply", "AWAITING"), ("FYI", "FYI")])
async def test_a_later_change_in_the_mail_client_beats_the_fix(
    db, monkeypatch, flag, label, status, minutes,
):
    """(6501) The Fix and its push are whole. Then the member changes the
    label in the mail client, to a third label or back to the old one. The
    next sync takes the later act of the member, at once, 5 minutes or 1 hour
    after the push."""
    w = _fix_world(db, monkeypatch, flag=flag)
    async with _as_member(db, db.org_b):
        await w.fix()
        assert w.opinion() == (["FYI"], True)
        with db.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE email_thread_status SET "
                "classified_at = classified_at - make_interval(mins => :m), "
                "labels_pushed_at = labels_pushed_at - make_interval(mins => :m), "
                "labels_act_at = labels_act_at - make_interval(mins => :m) "
                "WHERE thread_id = :t"), {"m": minutes, "t": w.thread})
        w.server.remote[w.pmid] = {label}
        await w.sync()
    assert w.state() == (status, {label}, {label})


async def test_a_second_change_in_the_mail_client_beats_the_first(
    db, monkeypatch,
):
    """(6501) The learner stores "Fix correction" too. So its own write must
    not protect the thread from the next change in the mail client."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        for label, status in (("Needs Reply", "NEEDS_REPLY"),
                              ("Awaiting Reply", "AWAITING")):
            w.server.remote[w.pmid] = {label}
            await w.sync()
            assert w.state() == (status, {label}, {label})
            assert w.opinion() == (None, False), "the learner is no act"


async def _write_automated(db, w, status: str) -> None:
    from gateway.routes.email.automation import replyzero

    async with _session(db) as s:
        await replyzero._upsert_thread_status(
            s, w.box, w.thread, status, w.mail, NOW, "ai", preserve_done=True)


def _act(db, w, name: str):
    """One act of the member, with its label job. Returns ``(run, status,
    label)``. A reopen and a move back start from a Done by hand."""
    from gateway.routes.email.automation import replyzero
    from gateway.routes.tasks import email_link

    async def tick() -> None:
        async with _session(db) as s:
            marked = await email_link.propagate_task_done_to_thread(
                s, SimpleNamespace(id=uuid.uuid4(), origin={
                    "kind": "email", "account_id": w.box,
                    "thread_id": w.thread}), closer_email=ME)
        assert marked is not None
        await replyzero.settle_closed_task(*marked)

    def resolve(**body: Any):
        async def run() -> None:
            await _resolve(db, w.box, w.thread, **body)
        return run

    return {
        "fix": (lambda: w.fix("AWAITING_REPLY"), "AWAITING", "Awaiting Reply"),
        "tick": (tick, "DONE", "Done"),
        "done": (resolve(), "DONE", "Done"),
        "dismiss": (resolve(dismiss=True), "FYI", "FYI"),
        "reopen": (resolve(done=False), "NEEDS_REPLY", "Needs Reply"),
        "move_back": (resolve(done=False, restore={"status": "AWAITING"}),
                      "AWAITING", "Awaiting Reply")}[name]


async def _start(db, w, act: str) -> str:
    """The state before *act*, whole here and at the server. Returns the
    label that the act replaces."""
    if act in ("reopen", "move_back"):
        await _resolve(db, w.box, w.thread)
        # Another act owns the columns of that Done.
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_thread_status SET labels_before = NULL "
                           "WHERE thread_id = :t"), {"t": w.thread})
        return "Done"
    await w.fix()
    return "Needs Reply"


@pytest.mark.parametrize("flag,act", [
    *[(f, a) for f in ("on", "off")
      for a in ("fix", "tick", "done", "dismiss", "reopen")],
    ("on", "move_back")])
@pytest.mark.parametrize("when", ["read_before", "refused"])
async def test_each_act_of_the_member_outlives_a_stale_label(
    db, monkeypatch, flag, act, when,
):
    """(6501) Each writer of an act stores the labels that it replaced, and
    each label job stores the end of its push."""
    w = _fix_world(db, monkeypatch, flag=flag)
    async with _as_member(db, db.org_b):
        old = await _start(db, w, act)
        run, status, label = _act(db, w, act)
        if when == "read_before":
            await _in_a_sync(w, run, before_read=False)
            assert w.state() == (status, {label}, {label})
            assert w.opinion() == ([old], True)
            return
        w.server.refuse_labels = True
        await run()
        assert w.opinion() == ([old], False)
        # The hold owns a Done and a new move back, with the flag on. It sends
        # their labels again, as before, so the server refuses on.
        w.server.refuse_labels = flag == "on" and act in ("done", "move_back")
        await w.sync()
    assert w.state() == (status, {label}, {old})


@pytest.mark.parametrize("flag", ["on", "off"])
async def test_a_third_label_inside_the_sync_wins(db, monkeypatch, flag):
    """(6501) The sync started. Then the member fixed the thread, and changed
    the label in the mail client to a third one. Then the sync read the mail."""
    w = _fix_world(db, monkeypatch, flag=flag)

    async def act() -> None:
        await w.fix()
        w.server.remote[w.pmid] = {"Awaiting Reply"}

    async with _as_member(db, db.org_b):
        await _in_a_sync(w, act, before_read=True)
    assert w.state() == ("AWAITING", {"Awaiting Reply"}, {"Awaiting Reply"})


async def test_a_third_label_beside_a_stale_one_wins(db, monkeypatch):
    """(6501) The push was refused, so the old label is still there. The member
    then adds a third label in the mail client. The learner sees both."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        w.server.refuse_labels = False
        w.server.remote[w.pmid] = {"FYI", "Awaiting Reply"}
        await w.sync()
    assert w.state() == ("AWAITING", {"Awaiting Reply"}, {"Awaiting Reply"})


async def test_the_old_label_inside_the_sync_waits_for_the_next_one(
    db, monkeypatch,
):
    """(6501) A KNOWN LIMIT. The sync started. The Fix was whole, and the
    member put the exact old label back in the mail client. Then the sync read
    it. The label looks stale, so it waits. An Outlook sweep reads it again."""
    w = _fix_world(db, monkeypatch, flag="off")

    async def act() -> None:
        await w.fix()
        w.server.remote[w.pmid] = {"FYI"}

    async with _as_member(db, db.org_b):
        await _in_a_sync(w, act, before_read=True)
        assert w.state() == ("NEEDS_REPLY", {"Needs Reply"}, {"FYI"})
        await w.sync()
    assert w.state() == ("FYI", {"FYI"}, {"FYI"})


async def test_two_acts_inside_one_push(db, monkeypatch):
    """(6501) The union. FYI became Needs Reply and then Awaiting Reply, and no
    push landed: both old labels are stale. Then the member goes back to Needs
    Reply: that label is the current one, and it is not stale."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        await w.fix("AWAITING_REPLY")
        assert w.opinion() == (["FYI", "Needs Reply"], False)
        for old in ("FYI", "Needs Reply"):
            w.server.remote[w.pmid] = {old}
            await w.sync()
            assert w.state() == ("AWAITING", {"Awaiting Reply"}, {old})
        await w.fix()
        assert w.opinion() == (["Awaiting Reply", "FYI"], False)
        await w.sync()
        assert w.state() == ("NEEDS_REPLY", {"Needs Reply"}, {"Needs Reply"})
        # A push that is whole ends the union. The next act starts a new one.
        w.server.refuse_labels = False
        w.server.remote[w.pmid] = {"Needs Reply"}
        await w.fix("AWAITING_REPLY")
    assert w.opinion()[0] == ["FYI", "Needs Reply"]


async def test_the_late_push_of_an_older_act_marks_nothing(db, monkeypatch):
    """(6501) The stamp. The push of the first Fix waits at the mail server.
    The member fixes the thread again, and that push is refused. Then the first
    push ends. It must not say that the second act arrived."""
    w = _fix_world(db, monkeypatch, flag="off")
    entered, release = asyncio.Event(), asyncio.Event()
    w.server.pause = (lambda *_a: True, entered, release)
    async with _as_member(db, db.org_b):
        first = asyncio.create_task(w.fix())
        try:
            await asyncio.wait_for(entered.wait(), 30)
            w.server.refuse_labels = True
            await w.fix("AWAITING_REPLY")
            w.server.refuse_labels = False
        finally:
            release.set()
        await asyncio.wait_for(first, 60)
    assert _row(db, w.box, w.thread).status == "AWAITING"
    assert w.opinion() == (["FYI", "Needs Reply"], False)


@pytest.mark.parametrize("act", ["fix", "dismiss", "done"])
async def test_a_partial_push_is_not_whole(db, monkeypatch, act):
    """(6501) One message of three refuses its label. The act stays open, so
    the label of that one message is stale and changes nothing. "fix" uses
    ``settle_thread``, "dismiss" ``_reconcile_labels_bg``, "done"
    ``converge``."""
    w = _fix_world(db, monkeypatch, flag="on", older=2)
    if act == "dismiss":  # the act must replace a label
        for m in (w.mail, *w.others):
            _set_labels(db, m, ["Needs Reply"])
            w.server.remote[_pmid(db, m)] = {"Needs Reply"}
    run, status, label = _act(db, w, act)
    if act == "done":
        # Only the hold is out of the way here: it has its own tests.
        from gateway.routes.email.automation import mark_done

        async def none_owned(_aid, _tids):
            return set(), {}

        monkeypatch.setattr(mark_done, "owned_and_seen", none_owned)
    old = "Needs Reply" if act == "dismiss" else "FYI"
    w.server.refuse_pmids = {_pmid(db, w.others[0])}
    async with _as_member(db, db.org_b):
        await run()
        assert w.opinion() == ([old], False)
        assert w.server.remote[_pmid(db, w.others[0])] == {old}
        await w.sync()
        row = _row(db, w.box, w.thread)
        assert row.status == status
        assert _all(db, w.mail, *w.others) == {label}
        # The same act again sends nothing for the message that refused, so
        # its success proves nothing (``converge`` sends each label again).
        w.server.refuse_pmids = set()
        await run()
    left = w.server.remote[_pmid(db, w.others[0])]
    assert w.opinion()[1] is (old not in left)


async def test_a_mailbox_with_no_labels_ends_its_push(db, monkeypatch):
    """(6501) IMAP has no labels, and its label call does nothing. The act does
    not look open for ever."""
    w = _fix_world(db, monkeypatch, flag="off")
    w.server.no_labels = True
    async with _as_member(db, db.org_b):
        await w.fix()
    assert w.opinion() == (["FYI"], True)


async def test_the_new_label_beside_a_stale_one_is_no_third_label(
    db, monkeypatch,
):
    """(6501) The push added the new label and did not take the old one off,
    and the app lost the new one. Both come back. The new one is no choice of
    the member, so the act keeps its columns, and nothing goes to the server."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        w.server.refuse_labels = False
        w.server.remote[w.pmid] = {"FYI", "Needs Reply"}
        _set_labels(db, w.mail, [])
        w.server.calls.clear()
        await w.sync()
    assert w.state() == (
        "NEEDS_REPLY", {"Needs Reply"}, {"FYI", "Needs Reply"})
    assert w.opinion() == (["FYI"], False)
    assert w.server.calls == []


async def test_a_write_of_older_code_is_not_stale(db, monkeypatch):
    """(6501) A rolling release. Older code writes a status and names neither
    column. Its new ``classified_at`` ends the act, so the old label counts."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        w.server.refuse_labels = False
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_thread_status SET "
                           "status = 'AWAITING', classified_at = now() WHERE thread_id = :t"), {"t": w.thread})
        await w.sync()
    assert w.state() == ("FYI", {"FYI"}, {"FYI"})


async def test_an_automated_write_carries_a_refused_act(db, monkeypatch):
    """(6501, 6905) A rule writes a status over a refused act. The old label is
    still at the mail server, so the act goes on and no sync learns it. A held row
    keeps its two columns, as it keeps the rest."""
    w = _fix_world(db, monkeypatch, flag="on")
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        w.server.refuse_labels = False
        await _write_automated(db, w, "AWAITING")
        assert w.opinion() == (["FYI"], False)
        await w.sync()
        assert w.state() == ("AWAITING", {"Awaiting Reply"}, {"FYI"})
        await _resolve(db, w.box, w.thread)
        kept = w.opinion()
        assert kept == (["Awaiting Reply", "FYI"], True)
        await _write_automated(db, w, "NEEDS_REPLY")
    assert w.opinion() == kept


@pytest.mark.parametrize("orgs", ["", "org_a"])
@pytest.mark.parametrize("when", ["read_before", "refused"])
async def test_with_the_flag_off_the_learner_acts_as_before(
    db, monkeypatch, orgs, when,
):
    """(6501) ``EMAIL_STALE_LABEL_ORGS`` is empty, or it names another
    organization. The old label undoes the Fix, as on main."""
    from acb_common import get_settings
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    monkeypatch.setattr(get_settings(), "email_stale_label_orgs",
                        getattr(db, orgs) if orgs else "")
    async with _as_member(db, db.org_b):
        assert not stale_labels.stale_label_on()
        if when == "read_before":
            await _fix_inside_a_read(w)
            assert w.state() == ("FYI", {"FYI"}, {"Needs Reply"})
            return
        w.server.refuse_labels = True
        await w.fix()
        assert w.opinion() == (None, False)
        w.server.refuse_labels = False
        await w.sync()
    assert w.state() == ("FYI", {"FYI"}, {"FYI"})


async def test_with_the_flag_off_again_an_open_act_judges_nothing(
    db, monkeypatch,
):
    """(6501) The act stored its labels, and its push was refused. Then the
    flag went off. The next sync acts as on main."""
    from acb_common import get_settings

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        assert w.opinion() == (["FYI"], False)
        w.server.refuse_labels = False
        monkeypatch.setattr(get_settings(), "email_stale_label_orgs", "")
        await w.sync()
    assert w.state() == ("FYI", {"FYI"}, {"FYI"})


#: Each act, with ``EMAIL_MARK_DONE_ORGS`` on and off.
_ACTS = [*[(f, a) for f in ("on", "off")
           for a in ("fix", "tick", "done", "dismiss", "reopen")],
         ("on", "move_back")]


#: How many transactions each act opens on main, measured there with
#: :func:`_traffic` and the world of ``_fix_world``.
_BEGINS_ON_MAIN = {
    ("on", "fix"): 4, ("on", "tick"): 4, ("on", "done"): 5,
    ("on", "dismiss"): 2, ("on", "reopen"): 5, ("on", "move_back"): 5,
    ("off", "fix"): 4, ("off", "tick"): 4, ("off", "done"): 2,
    ("off", "dismiss"): 2, ("off", "reopen"): 2}


async def _blocked_by(look, pid: int, task: asyncio.Task) -> str:
    """The statement that waits for the locks of *pid*, or "" when *task* ends.

    PostgreSQL names a blocked session at once, so no fixed wait is necessary.
    The same statement must block in two looks, 0.1 s apart. A wait that ends by
    itself, such as a lock timeout, is then not the answer."""
    seen, end = "", asyncio.get_running_loop().time() + 30
    while not task.done():
        now = look.execute(text(
            "SELECT query FROM pg_stat_activity WHERE :me = ANY(pg_blocking_pids(pid)) "
            "AND datname = current_database()"), {"me": pid}).scalar() or ""
        look.rollback()  # pg_stat_activity is a snapshot of the transaction
        if now and now == seen:
            return now
        if asyncio.get_running_loop().time() > end:
            raise AssertionError("the act neither ended nor waited for a lock in 30 s")
        seen = now
        await asyncio.wait({task}, timeout=0.1 if now else 0.02)
    return ""


async def _waits(w, run, engine, row: str) -> str:
    """The statement of *run* that waits for a row that another session holds
    ``FOR UPDATE``: the mailbox, its organization, or the status row, which the
    other session takes when the push begins. Empty when nothing waits."""
    table, where = {
        "mailbox": ("email_accounts", "id = CAST(:a AS uuid)"),
        "organization": ("organization", "id = (SELECT organization_id FROM "
                         "email_accounts WHERE id = CAST(:a AS uuid))"),
        "status": ("email_thread_status", "account_id = CAST(:a AS uuid)"),
    }[row]
    entered, release = asyncio.Event(), asyncio.Event()
    if row == "status":
        w.server.pause = (lambda *_a: True, entered, release)
    else:
        entered.set()
    with engine.connect() as c:
        tx = c.begin()
        task = None
        try:
            if row == "status":
                task = asyncio.create_task(run())
                await asyncio.wait_for(entered.wait(), 30)
            c.execute(text("SET LOCAL lock_timeout = 3000"))
            assert c.execute(text(
                f"SELECT 1 FROM {table} WHERE {where} FOR UPDATE"),
                {"a": w.box}).all()
            release.set()
            task = task or asyncio.create_task(run())
            mine = c.execute(text("SELECT pg_backend_pid()")).scalar()
            with engine.connect() as look:
                waits = await _blocked_by(look, mine, task)
        finally:
            release.set()
            tx.rollback()
    await asyncio.wait_for(task, 60)
    return " ".join(waits.split())


@pytest.mark.parametrize("flag,act", _ACTS)
@pytest.mark.parametrize("stale,row", [
    (False, "mailbox"), (False, "organization"), (False, "status"),
    (True, "mailbox"), (True, "organization")])
async def test_an_act_waits_for_no_new_row(
    db, monkeypatch, flag, act, stale, row,
):
    """(6501) A delete of the mailbox holds its row. The status step of an act
    must not wait for it. A second UPDATE of the status row in one transaction
    checks the foreign keys again and takes those rows, and the two can
    deadlock. The label step can wait, as before task 6501: it updates one
    message row two times. Task 599 can end that, and this stays green. With
    the flag off, the act also does not come back to the status row after its
    push."""
    w = _fix_world(db, monkeypatch, flag=flag, stale=stale)
    async with _as_member(db, db.org_b):
        await _start(db, w, act)
        run, status, label = _act(db, w, act)
        waits = await _waits(w, run, db.admin_engine, row)
    assert "email_thread_status" not in waits, waits
    if row == "status":
        assert waits == ""
    assert w.state() == (status, {label}, {label})


async def _traffic(run) -> tuple[int, list[str]]:
    """How many transactions *run* opens, and each statement that it sends."""
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    begins: list[int] = []
    sent: list[str] = []

    def begin(_c) -> None:
        begins.append(1)

    def execute(_c, _cur, sql, *_a) -> None:
        sent.append(" ".join(sql.split()))

    event.listen(Engine, "begin", begin)
    event.listen(Engine, "before_cursor_execute", execute)
    try:
        await run()
    finally:
        event.remove(Engine, "begin", begin)
        event.remove(Engine, "before_cursor_execute", execute)
    return len(begins), sent


@pytest.mark.parametrize("flag,act", _ACTS)
async def test_with_the_flag_off_an_act_sends_nothing_new(
    db, monkeypatch, flag, act,
):
    """(6501) With the flag off no statement names the two columns, and no act
    opens one more transaction than on main. The label job reads no stamp. The
    row keeps NULL in both."""
    from gateway.routes.email.automation import stale_labels

    async def no_read(*_a):
        raise AssertionError("a read of task 6501 with its flag off")

    monkeypatch.setattr(stale_labels, "settle_open", no_read)
    w = _fix_world(db, monkeypatch, flag=flag, stale=False)
    async with _as_member(db, db.org_b):
        await _start(db, w, act)
        run, status, label = _act(db, w, act)
        begins, sent = await _traffic(run)
        _none, rule = await _traffic(lambda: _write_automated(db, w, "FYI"))
        sent += rule
    if act not in ("fix", "reopen", "move_back"):  # the rule keeps no other
        assert w.state() == (status, {label}, {label})
    want = _BEGINS_ON_MAIN[flag, act]
    assert begins == want, (
        f"{act} opened {begins} transactions with EMAIL_STALE_LABEL_ORGS off, "
        f"and main opened {want}. When stale_labels opens the new one, gate it "
        "on the flag. When you changed this act for another reason, put the new "
        "count in _BEGINS_ON_MAIN.")
    assert not [s for s in sent if "labels_before" in s
                or "labels_pushed_at" in s]
    with db.admin_engine.connect() as c:
        assert c.execute(text(
            "SELECT labels_before, labels_pushed_at FROM email_thread_status "
            "WHERE thread_id = :t"), {"t": w.thread}).one() == (None, None)


@pytest.mark.parametrize("writer", ["fix", "rule", "reopen"])
async def test_columns_of_an_earlier_on_time_judge_nothing_later(
    db, monkeypatch, writer,
):
    """(6501) The flag was on, and a push was refused, so the act stayed open.
    The flag went off. A Fix, a rule or a reopen wrote the status and named no
    column. Then the flag went on again. The old label from the mail client is
    a new act of the member, and it wins."""
    from acb_common import get_settings

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        assert w.opinion() == (["FYI"], False)
        w.server.refuse_labels = False
        monkeypatch.setattr(get_settings(), "email_stale_label_orgs", "")
        if writer == "fix":
            await w.fix("AWAITING_REPLY")
        elif writer == "rule":
            await _write_automated(db, w, "AWAITING")
        else:
            await _resolve(db, w.box, w.thread, done=False)
        monkeypatch.setattr(get_settings(), "email_stale_label_orgs", db.org_b)
        assert w.opinion() == (None, False)
        w.server.remote[w.pmid] = {"FYI"}
        await w.sync()
    assert w.state() == ("FYI", {"FYI"}, {"FYI"})


async def test_an_act_that_waits_reads_the_labels_of_the_other_writer(
    db, monkeypatch,
):
    """(6501) A rules job holds the status row and changes the label. The
    dismiss waits for it. The label that the job left is the one that the
    dismiss replaces."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        with db.admin_engine.connect() as c:
            tx = c.begin()
            c.execute(text(
                "UPDATE email_thread_status SET status = 'NEEDS_REPLY', "
                "classified_at = now() WHERE thread_id = :t"), {"t": w.thread})
            c.execute(text(
                "UPDATE email_messages SET categories = ARRAY['Needs Reply'] "
                "WHERE id = CAST(:m AS uuid)"), {"m": w.mail})
            task = asyncio.create_task(
                _resolve(db, w.box, w.thread, dismiss=True))
            done, _ = await asyncio.wait({task}, timeout=1)
            tx.commit()
        assert not done
        await asyncio.wait_for(task, 30)
    assert w.opinion()[0] == ["Needs Reply"]


async def test_a_stale_label_keeps_the_follow_up_of_a_move_back(
    db, monkeypatch,
):
    """(6501) A move back that keeps "Follow-up" does not list it, and the
    repair of the app after a stale read puts it back. The hold owns a new move
    back and repairs it too, so the repair here also runs on its own."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="on")
    _set_labels(db, w.mail, ["Awaiting Reply", "Follow-up"])
    w.server.remote[w.pmid] = {"Awaiting Reply", "Follow-up"}

    async def move_back() -> None:
        await _resolve(db, w.box, w.thread, done=False, restore={
            "status": "AWAITING", "follow_up": True})

    async with _as_member(db, db.org_b):
        await _resolve(db, w.box, w.thread)
        _set_labels(db, w.mail, ["Done", "Follow-up"])
        await _in_a_sync(w, move_back, before_read=False)
        assert w.opinion() == (["Done"], True)
        assert _labels(db, w.mail) == {"Awaiting Reply", "Follow-up"}
        _set_labels(db, w.mail, ["Done"])
        await stale_labels._put_back(
            w.box, w.thread, _row(db, w.box, w.thread).classified_at)
    assert _labels(db, w.mail) == {"Awaiting Reply", "Follow-up"}


async def test_the_repair_of_an_older_act_changes_no_label(db, monkeypatch):
    """(6501) Another write took the status after the verdict read it. The
    labels are its own, so the repair leaves them."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await w.fix()
        stamp = _row(db, w.box, w.thread).classified_at
        await w.fix("AWAITING_REPLY")
        _set_labels(db, w.mail, ["FYI"])
        await stale_labels._put_back(w.box, w.thread, stamp)
    assert _labels(db, w.mail) == {"FYI"}


def test_a_label_that_a_message_still_wears_is_not_gone():
    """(6501) The proof of a push: the job took the label off one message, and
    another message wears it."""
    from gateway.routes.email.automation.stale_labels import PushReport

    assert PushReport(0, {"FYI", "Done"}, {"Done"}).gone() == {"FYI"}
    assert PushReport(1, {"FYI"}, set()).gone() is None


def test_the_flag_fails_closed(monkeypatch):
    """(6501) Settings that cannot be read are no "on"."""
    import acb_common
    from gateway.routes.email.automation import stale_labels

    def broken():
        raise RuntimeError("no settings")

    monkeypatch.setattr(acb_common, "get_settings", broken)
    assert stale_labels.stale_label_on("any") is False


async def test_the_columns_stay_inside_one_organization(db, monkeypatch):
    """(6501) Two mailboxes of two organizations hold one thread id. An act in
    one, its mark and its verdict touch no row of the other."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    other = _account(db.admin_engine, org=db.org_a, owner=ME)
    mail = _mail(db, other, w.thread, days_ago=2, categories=["FYI"],
                 org=db.org_a)
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_thread_status (account_id, thread_id, status, "
            "last_message_id, reason, labels_before, labels_pushed_at, "
            "organization_id) VALUES "
            "(CAST(:a AS uuid), :t, 'NEEDS_REPLY', CAST(:m AS uuid), "
            "'Fix correction', ARRAY['Done'], now(), CAST(:o AS uuid))"),
            {"a": other, "t": w.thread, "m": mail, "o": db.org_a})
    stamp = _row(db, other, w.thread).classified_at
    change = [(SimpleNamespace(thread_id=w.thread, categories=["Done"]), [])]
    async with _as_member(db, db.org_b):
        await w.fix()
        async with _session(db) as s:
            seen = await stale_labels.before_act(s, other, w.thread, "FYI")
        assert seen.params == {"labels_before": []}
        await stale_labels.mark_pushed(other, w.thread, stamp, ["Done"])
        assert await stale_labels.settle_stale(other, change, None) == change
    assert w.opinion() == (["FYI"], True)
    assert _opinion(db, other, w.thread) == (["Done"], False)
    assert _labels(db, mail) == {"FYI"}


async def test_a_fault_of_the_two_columns_does_not_stop_the_fix(
    db, monkeypatch,
):
    """(6501) A fault of the read of the labels is logged. The Fix, its labels
    and its push stand."""
    import structlog
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    monkeypatch.setattr(stale_labels, "_NOW_SQL", "SELECT no_such_column")
    with structlog.testing.capture_logs() as caps:
        async with _as_member(db, db.org_b):
            await w.fix()
    assert w.state() == _FIXED
    assert "email.stale_label_remember_failed" in {c["event"] for c in caps}


async def test_a_busy_status_row_does_not_hold_the_fix(db, monkeypatch):
    """(6501) Another writer takes the status row during the push and holds it.
    The mark waits a moment and gives up. The Fix answers."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    monkeypatch.setattr(stale_labels, "_MARK_LOCK_MS", 100)
    entered, release = asyncio.Event(), asyncio.Event()
    w.server.pause = (lambda *_a: True, entered, release)
    async with _as_member(db, db.org_b):
        fix = asyncio.create_task(w.fix())
        await asyncio.wait_for(entered.wait(), 30)
        with db.admin_engine.connect() as c:
            tx = c.begin()
            c.execute(text("SELECT 1 FROM email_thread_status "
                           "WHERE thread_id = :t FOR UPDATE"), {"t": w.thread})
            release.set()
            try:
                await asyncio.wait_for(fix, 5)
            finally:
                tx.rollback()
    assert w.state() == _FIXED
    assert w.opinion() == (["FYI"], False)


# ── 10. The open cases of task 6501, part 2a ─────────────────────────────────

def _patterns(db, box: str) -> set[tuple[str, str, bool]]:
    with db.admin_engine.connect() as c:
        return {(r.source, r.value, r.exclude) for r in c.execute(text(
            "SELECT source, value, exclude FROM email_rule_patterns "
            "WHERE account_id = CAST(:a AS uuid)"), {"a": box})}


@pytest.mark.parametrize("flag", ["on", "off"])
async def test_a_notification_does_not_end_an_open_tick(db, monkeypatch, flag):
    """(6501, 1) The tick is Done, and the mail server refused its label. A
    notification arrives, and the rules job writes FYI, which keeps the Done.
    The next sync brings "Needs Reply" back. The Done stands."""
    w = _fix_world(db, monkeypatch, flag=flag)
    async with _as_member(db, db.org_b):
        await w.fix()
        w.server.refuse_labels = True
        await _act(db, w, "tick")[0]()
        w.server.refuse_labels = False
        before = _row(db, w.box, w.thread).classified_at
        await _write_automated(db, w, "FYI")
        assert _row(db, w.box, w.thread).classified_at > before
        assert w.opinion() == (["Needs Reply"], False)
        await w.sync()
    assert w.state() == ("DONE", {"Done"}, {"Needs Reply"})


async def test_a_notification_that_opens_the_thread_carries_an_open_tick(
    db, monkeypatch,
):
    """(6501, 1 and 6905) The tick is open, and a rule then writes Needs Reply. The
    mail server can still show the label that the tick replaced, so the act goes
    on under the new status."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await _act(db, w, "tick")[0]()
        assert w.opinion() == (["FYI"], False)
        await _write_automated(db, w, "NEEDS_REPLY")
    assert _row(db, w.box, w.thread).status == "NEEDS_REPLY"
    assert w.opinion() == (["FYI"], False)


async def test_a_notification_ends_a_whole_tick_known_limit(db, monkeypatch):
    """(6501, 1) A KNOWN LIMIT. The sync read the mail. Then the tick was
    whole, and a notification kept its Done. That write ends a whole act, so
    the late label undoes the Done, as with the flag off. The other choice
    would hide a label that the member set after the push."""
    w = _fix_world(db, monkeypatch, flag="off")

    async def act() -> None:
        await _act(db, w, "tick")[0]()
        assert w.opinion() == (["Needs Reply"], True)
        await _write_automated(db, w, "FYI")
        assert w.opinion() == (None, False)

    async with _as_member(db, db.org_b):
        await w.fix()
        await _in_a_sync(w, act, before_read=False)
    assert w.state()[0] == "NEEDS_REPLY"


@pytest.mark.parametrize("whole", [True, False])
async def test_a_write_that_began_before_the_act_judges_no_later_sync(
    db, monkeypatch, whole,
):
    """(6501, 7) A rules job began its transaction before the Fix, and it
    writes the status after the push. Its time is OLDER than the act. A label
    that the member sets after that wins all the same. When the server refused the
    Fix, that label is the one that the Fix left there, so it teaches nothing
    (6905)."""
    from gateway.routes.email.automation import replyzero

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        async with _session(db) as s:
            await s.execute(text("SELECT now()"))
            w.server.refuse_labels = not whole
            await w.fix()
            stamp = _row(db, w.box, w.thread).classified_at
            await replyzero._upsert_thread_status(
                s, w.box, w.thread, "AWAITING", w.mail, NOW, "ai",
                preserve_done=True)
        assert _row(db, w.box, w.thread).classified_at < stamp
        w.server.refuse_labels = False
        w.server.remote[w.pmid] = {"FYI"}
        await w.sync()
    assert w.state() == (("FYI", {"FYI"}, {"FYI"}) if whole else (
        "AWAITING", {"Awaiting Reply"}, {"FYI"}))


async def test_a_second_mark_does_not_move_the_end_of_the_push(db, monkeypatch):
    """(6501, 7) ``converge`` can run again for one act. The first end stays, so
    a sync between the two is not judged by the second."""
    from gateway.routes.email.automation import stale_labels

    def end():
        with db.admin_engine.connect() as c:
            return c.execute(text(
                "SELECT labels_pushed_at FROM email_thread_status WHERE "
                "thread_id = :t"), {"t": w.thread}).scalar_one()

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await w.fix()
        first = end()
        await stale_labels.mark_pushed(
            w.box, w.thread, _row(db, w.box, w.thread).classified_at, ["FYI"])
    assert end() == first


async def test_an_act_that_keeps_follow_up_does_not_list_it(db, monkeypatch):
    """(6501, 7) A move back to Needs Reply with "Follow-up". No status of its
    own allows that label, so only the choice of the act keeps it."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="on")
    _set_labels(db, w.mail, ["Done", "Follow-up"])
    async with _session(db) as s:
        got = await stale_labels.before_act(
            s, w.box, w.thread, "NEEDS_REPLY", follow_up=True)
    assert got.params == {"labels_before": ["Done"]}


@pytest.mark.parametrize("act", ["fix", "dismiss", "tick"])
async def test_one_message_that_still_wears_the_old_label_leaves_the_act_open(
    db, monkeypatch, act,
):
    """(6501, 2) Two messages wear the label. One refuses its removal. The
    member goes back, and the label goes on the OTHER message only. Then the
    act comes again. Its job takes the label off that other message, and it
    knows nothing of the first one. So the push is not whole."""
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    old, key = ("Needs Reply", "FYI") if act == "dismiss" else ("FYI", "REPLY")
    back = "REPLY" if act == "dismiss" else "FYI"
    pmid = _pmid(db, w.others[0])
    for m in (w.mail, w.others[0]):
        _set_labels(db, m, [old])
        w.server.remote[_pmid(db, m)] = {old}

    async def run() -> None:
        if act == "fix":
            await w.fix(key)
        else:
            await _act(db, w, act)[0]()

    async with _as_member(db, db.org_b):
        w.server.refuse_pmids = {pmid}
        await run()
        w.server.refuse_pmids = set()
        await w.fix(back)
        w.server.calls.clear()
        await run()
        assert w.server.remote[pmid] == {old}
        assert w.opinion()[1] is False
        # No call goes to the message that refused. A sweep sends it later.
        assert {c[0] for c in w.server.calls} == {w.pmid}
        status = _row(db, w.box, w.thread).status
        await w.sync()
        await w.sync()
    assert _row(db, w.box, w.thread).status == status
    assert old not in _all(db, w.mail, w.others[0])


async def test_a_done_that_sends_each_label_ends_the_union(db, monkeypatch):
    """(6501, 2) ``converge`` sends each message each label, so its push proves
    an earlier open act too."""
    w = _fix_world(db, monkeypatch, flag="on", older=1)
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        w.server.refuse_labels = False
        await _resolve(db, w.box, w.thread)
    assert w.opinion() == (["FYI", "Needs Reply"], True)
    assert w.server.remote[_pmid(db, w.others[0])] == set()


async def test_a_stale_label_is_hidden_on_its_own_message_only(db, monkeypatch):
    """(6501, 3) One message brings the stale label and a third one. Another
    message of the thread lost a label. The stale label is no label that the
    other message lost, so it must not be in its old list."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")

    def pair(now: list[str], old: list[str]):
        return SimpleNamespace(thread_id=w.thread, categories=now), old

    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        got = await stale_labels.settle_stale(w.box, [
            pair(["FYI", "Awaiting Reply"], ["Needs Reply"]),
            pair([], ["Needs Reply"])], None)
    assert [old for _m, old in got] == [["Needs Reply", "FYI"], ["Needs Reply"]]


async def test_a_newsletter_beside_a_stale_label_teaches_and_stays(
    db, monkeypatch,
):
    """(6501, 4) The push was refused. The member then adds "Newsletter" in the
    mail client. The old status label beside it is stale, and Newsletter is
    not: the learner learns it, and the repair leaves it."""
    w = _fix_world(db, monkeypatch, flag="off")
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    async with _as_member(db, db.org_b):
        await w.sync()  # the labels of the server, for the learner (task 6640)
        w.server.refuse_labels = True
        await w.fix()
        w.server.remote[w.pmid] = {"FYI", "Newsletter"}
        await w.sync()
    assert w.state()[:2] == ("NEEDS_REPLY", {"Needs Reply", "Newsletter"})
    assert _patterns(db, w.box) == {("LABEL_ADDED", THEM, False)}


@pytest.mark.parametrize("worn", [["FYI", "Newsletter"], ["Newsletter"]])
async def test_a_newsletter_that_the_act_took_off_is_stale_too(
    db, monkeypatch, worn,
):
    """(6501, 4) The Fix takes "Newsletter" off its thread. A late read brings
    it back. The member did not add it, so it teaches nothing and goes."""
    w = _fix_world(db, monkeypatch, flag="off")
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    _set_labels(db, w.mail, worn)
    w.server.remote[w.pmid] = set(worn)
    async with _as_member(db, db.org_b):
        await w.sync()
        await _fix_inside_a_read(w)
    assert w.state() == _FIXED
    assert _patterns(db, w.box) == set()
    assert w.opinion() == (worn, True)


async def test_a_done_by_hand_takes_the_newsletter_off_at_the_server(
    db, monkeypatch,
):
    """(6501, 2b.4) A Done by hand takes "Newsletter" off in the app, and its
    label job (``converge``) takes it off at the server too. So the next sync
    does not bring it back."""
    w = _fix_world(db, monkeypatch, flag="on")
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    w.server.remote[w.pmid] = {"FYI", "Newsletter"}
    async with _as_member(db, db.org_b):
        await _resolve(db, w.box, w.thread)
        assert w.opinion() == (["FYI", "Newsletter"], True)
        assert w.state() == ("DONE", {"Done"}, {"Done"})
        await w.sync()
    assert w.state() == ("DONE", {"Done"}, {"Done"})


async def test_converge_leaves_a_newsletter_that_the_member_added(
    db, monkeypatch,
):
    """(6501, 2b.4) The act did not take "Newsletter" off, so it is not in the
    list. The label job leaves it at the server and in the app."""
    from gateway.routes.email.automation import mark_done

    w = _fix_world(db, monkeypatch, flag="on")
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await _resolve(db, w.box, w.thread)
        w.server.refuse_labels = False
        _set_labels(db, w.mail, ["FYI", "Newsletter"])
        w.server.remote[w.pmid] = {"FYI", "Newsletter"}
        await mark_done.converge(w.server, w.box, w.thread)
    assert w.state() == (
        "DONE", {"Done", "Newsletter"}, {"Done", "Newsletter"})
    assert w.opinion() == (["FYI"], True)


async def test_a_label_that_the_member_set_during_an_import_wins(
    db, monkeypatch,
):
    """(6501, 5) An import runs for minutes before the sweep reads the mail.
    Inside it, a Fix is whole, and the member then sets the old label in the
    mail client. The read is newer than the push, so the label wins."""
    import email_ingestion.scheduler as sched

    w = _fix_world(db, monkeypatch, flag="off")

    async def importing(*_a, **_kw):
        await w.fix()
        assert w.opinion() == (["FYI"], True)
        w.server.remote[w.pmid] = {"FYI"}
        await asyncio.sleep(0.5)
        return 0, None, False, None

    async def seed(_org, _aid, _provider, history_id):
        return history_id

    monkeypatch.setattr(sched, "_import_in_batches", importing)
    monkeypatch.setattr(sched, "_seed_and_store", seed)
    async with _as_member(db, db.org_b):
        await w.sync(deep=True)
    assert w.state() == ("FYI", {"FYI"}, {"FYI"})


@pytest.mark.parametrize("busy", [False, True])
async def test_the_job_of_a_reopen_never_sends_the_old_label_back(
    db, monkeypatch, busy,
):
    """(6501, 6) A reopen commits. A late sync writes "Done" over the local
    label, and then the label job runs. It puts the label of the reopen back
    and sends that. When another writer holds the message row, it sends no
    "Done", and the act stays open."""
    w = _fix_world(db, monkeypatch, flag="on")
    async with _as_member(db, db.org_b):
        await _resolve(db, w.box, w.thread)
        assert w.state() == ("DONE", {"Done"}, {"Done"})
        _got, jobs = await _resolve(
            db, w.box, w.thread, done=False, run_jobs=False)
        _set_labels(db, w.mail, ["Done"])
        with db.admin_engine.connect() as c:
            tx = c.begin()
            if busy:
                c.execute(text("SELECT 1 FROM email_messages WHERE id = "
                               "CAST(:m AS uuid) FOR UPDATE"), {"m": w.mail})
            await jobs()
            tx.rollback()
    assert _row(db, w.box, w.thread).status == "NEEDS_REPLY"
    if busy:
        assert w.server.remote[w.pmid] == set()
        assert w.opinion() == (["Done"], False)
    else:
        assert w.state() == _FIXED
        assert w.opinion() == (["Done"], True)


async def test_the_repairs_of_one_sync_have_a_time_limit(db, monkeypatch):
    """(6501, 9) After the limit a thread gets no repair in the app. Its label
    still teaches nothing, so the status stands."""
    import structlog
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        monkeypatch.setattr(stale_labels, "_REPAIR_TOTAL_S", 0)
        with structlog.testing.capture_logs() as caps:
            await w.sync()
    assert w.state() == ("NEEDS_REPLY", {"FYI"}, {"FYI"})
    [line] = [c for c in caps if c["event"] == "email.stale_labels"]
    assert line["not_repaired"] == 1


class _FakeTime:
    """The clock and the sleep of ``stale_labels``. Only the test moves it."""

    def __init__(self, monkeypatch) -> None:
        from gateway.routes.email.automation import stale_labels

        self.now = 100.0
        monkeypatch.setattr(stale_labels, "time", self)
        monkeypatch.setattr(stale_labels, "asyncio", self)

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds


@pytest.mark.parametrize("left,tries", [(0.1, 1), (0.3, 2), (10, 4)])
async def test_a_repair_begins_no_wait_that_ends_after_the_limit(
    db, monkeypatch, left, tries,
):
    """(6501, 9) The rows stay busy. The repair tries at 0 s, 0.2 s, 0.7 s and
    1.7 s, and it stops before the first wait that ends after the limit."""
    from gateway.routes.email.automation import mark_done, stale_labels

    took: list[float] = []
    clock = _FakeTime(monkeypatch)

    async def busy(*_a) -> bool:
        took.append(clock.now)
        return False

    monkeypatch.setattr(mark_done, "_take_thread_rows", busy)
    async with _as_member(db, db.org_b):
        got = await stale_labels._put_back(
            str(uuid.uuid4()), "t", NOW, clock.now + left)
    assert got is False
    assert len(took) == tries


async def test_five_locked_status_rows_share_the_limit_of_one_sync(
    db, monkeypatch,
):
    """(6501, 9) Newsletter came back on five threads. No row is locked here: a
    fake write moves a fake clock by the 2 s that a locked row costs. The five
    writes share the 5 s of the sync: the third one starts at 4 s, and no
    other one starts. The real lock limit has its own test below."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    threads = [f"five-{n}" for n in range(5)]
    for t in threads:
        _status_row(db, w.box, t, "NEEDS_REPLY",
                    _mail(db, w.box, t, days_ago=1), reason="Fix correction")
    with db.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE email_thread_status SET labels_before = "
            "ARRAY['Newsletter'], labels_pushed_at = classified_at "
            "+ interval '1 second' WHERE account_id = CAST(:a AS uuid) "
            "AND thread_id = ANY(:t)"), {"a": w.box, "t": threads})
    clock, began = _FakeTime(monkeypatch), []

    async def waits(_aid, row, _back) -> None:
        began.append((row.thread_id, clock.now - 100))
        clock.now += stale_labels._MARK_LOCK_MS / 1000

    monkeypatch.setattr(stale_labels, "_forget", waits)
    changes = [(SimpleNamespace(thread_id=t, categories=["Newsletter"]), [])
               for t in threads]
    async with _as_member(db, db.org_b):
        got = await stale_labels.settle_stale(w.box, changes, None)
    assert got == changes  # each one still teaches
    assert [at for _t, at in began] == [0, 2, 4]


async def _ends_while_locked(work, tx, guard_s: float = 20) -> Any:
    """The result of *work*, which must end while *tx* holds its lock. The 20 s
    are a hang guard: with no lock limit it never ends. The lock goes first
    then, so that the work can end too."""
    task = asyncio.ensure_future(work)
    done, _ = await asyncio.wait({task}, timeout=guard_s)
    tx.rollback()
    got = await task
    assert done, "it waited for as long as the lock was held"
    return got


async def test_the_list_write_never_waits_long_for_the_status_row(
    db, monkeypatch,
):
    """(6501, F1) Another writer holds the status row. The write that takes a
    label out of the list gives up, and the list stays."""
    import structlog
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    monkeypatch.setattr(stale_labels, "_MARK_LOCK_MS", 300)
    async with _as_member(db, db.org_b):
        await w.fix()
        with db.admin_engine.connect() as c:
            tx = c.begin()
            row = c.execute(text(
                "SELECT thread_id, labels_before, labels_pushed_at FROM "
                "email_thread_status WHERE thread_id = :t FOR UPDATE"),
                {"t": w.thread}).one()
            with structlog.testing.capture_logs() as caps:
                await _ends_while_locked(
                    stale_labels._forget(w.box, row, {"newsletter"}), tx)
    assert [c["event"] for c in caps] == ["email.stale_label_forget_failed"]
    assert w.opinion() == (["FYI", "Newsletter"], True)


@pytest.mark.parametrize("rule_writes", [False, True])
@pytest.mark.parametrize("why", ["spent", "busy"])
async def test_a_thread_with_no_repair_teaches_no_exclude(
    db, monkeypatch, why, rule_writes,
):
    """(6501, 4 and 9) The Fix takes "FYI" and "Newsletter" off. A sync that
    read the mail before writes both back, and no repair runs: the time is
    spent, or another writer holds the row. The next sync reads the mail
    without Newsletter. The Fix took it off, so its sender gets no exclude,
    also when a rule wrote the status between the two syncs."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    w.server.remote[w.pmid] = {"FYI", "Newsletter"}
    repair = stale_labels._put_back

    async def busy(*a) -> None:
        with db.admin_engine.connect() as c:
            tx = c.begin()
            c.execute(text("SELECT 1 FROM email_messages WHERE id = "
                           "CAST(:m AS uuid) FOR UPDATE"), {"m": w.mail})
            await repair(*a)
            tx.rollback()

    if why == "spent":
        monkeypatch.setattr(stale_labels, "_REPAIR_TOTAL_S", 0)
    else:
        monkeypatch.setattr(stale_labels, "_put_back", busy)
    async with _as_member(db, db.org_b):
        await w.sync()
        await _fix_inside_a_read(w)
        assert w.state() == (
            "NEEDS_REPLY", {"FYI", "Newsletter"}, {"Needs Reply"})
        if rule_writes:
            await _write_automated(db, w, "NEEDS_REPLY")
        await w.sync()
    assert w.state() == _FIXED
    assert _patterns(db, w.box) == set()


@pytest.mark.parametrize("taken", [False, True])
async def test_a_newsletter_that_the_member_takes_off_teaches(
    db, monkeypatch, taken,
):
    """(6501, 4) After a Fix, the member adds "Newsletter" in the mail client,
    and later takes it off. Both teach, also when the Fix had taken one off:
    the label leaves ``labels_before`` when it comes back."""
    w = _fix_world(db, monkeypatch, flag="off")
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    worn = {"FYI", "Newsletter"} if taken else {"FYI"}
    _set_labels(db, w.mail, sorted(worn))
    w.server.remote[w.pmid] = set(worn)
    async with _as_member(db, db.org_b):
        await w.sync()
        await w.fix()
        await w.sync()
        w.server.remote[w.pmid] = {"Needs Reply", "Newsletter"}
        await w.sync()
        added = {("LABEL_ADDED", THEM, False)}
        assert _patterns(db, w.box) == added
        w.server.remote[w.pmid] = {"Needs Reply"}
        await w.sync()
    assert _patterns(db, w.box) == {("LABEL_REMOVED", THEM, True)}
    assert w.opinion() == (["FYI"], True)


async def test_a_sync_between_two_reads_of_converge_sends_no_old_label(
    db, monkeypatch,
):
    """(6501, 6) The job of a reopen reads clean labels. A late sync writes
    "Done" right after that read. The job sends what it checked, so "Done"
    never goes out, and the next round repairs the row."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="on")
    read, hits = stale_labels._worn, []

    async def then_a_sync(*a):
        state = await read(*a)
        if not hits:
            hits.append(1)
            _set_labels(db, w.mail, ["Done"])
        return state

    async with _as_member(db, db.org_b):
        await _resolve(db, w.box, w.thread)
        _got, jobs = await _resolve(
            db, w.box, w.thread, done=False, run_jobs=False)
        w.server.calls.clear()
        monkeypatch.setattr(stale_labels, "_worn", then_a_sync)
        await jobs()
    assert hits
    assert not [c for c in w.server.calls if "Done" in (c[1] or ())]
    assert w.state() == _FIXED
    assert w.opinion() == (["Done"], True)


async def test_a_newsletter_that_a_message_still_wears_is_no_new_one(
    db, monkeypatch,
):
    """(6501, 4) The Fix took "Newsletter" off. One message of the thread lost
    it, and that teaches nothing. Another message wears it before and after
    this sync, beside a new label. So it must stay in the old list there, or it
    reads as one that the member added."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    _set_labels(db, w.mail, ["FYI", "Newsletter"])

    def pair(now: list[str], old: list[str]):
        return SimpleNamespace(thread_id=w.thread, categories=now), old

    async with _as_member(db, db.org_b):
        await w.fix()
        got = await stale_labels.settle_stale(w.box, [
            pair(["Newsletter", "VIP"], ["Newsletter"]),
            pair([], ["Newsletter"])], None)
    assert [old for _m, old in got] == [["Newsletter"]]


@pytest.mark.parametrize("act", ["done", "reopen", "move_back"])
async def test_the_member_undoes_a_newsletter_that_the_server_kept(
    db, monkeypatch, act,
):
    """(6501, F1) The act takes "Newsletter" off, here and at the server. The
    member puts it on again in the mail client, so it leaves the list. The
    member then takes it off, and that teaches the exclude, as on main."""
    w = _fix_world(db, monkeypatch, flag="on")
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    async with _as_member(db, db.org_b):
        old = await _start(db, w, act)
        worn = {old, "Newsletter"}
        _set_labels(db, w.mail, sorted(worn))
        w.server.remote[w.pmid] = set(worn)
        await w.sync()
        run, status, label = _act(db, w, act)
        await run()
        assert w.state() == (status, {label}, {label})
        assert w.opinion() == (sorted(worn), True)
        stamp = _row(db, w.box, w.thread).classified_at
        await w.sync()
        assert w.state() == (status, {label}, {label})
        assert _patterns(db, w.box) == set()
        w.server.remote[w.pmid] = {label, "Newsletter"}
        await w.sync()
        assert w.state()[1] == {label, "Newsletter"}
        assert w.opinion() == ([old], True)
        assert _row(db, w.box, w.thread).classified_at == stamp
        w.server.remote[w.pmid] = {label}
        await w.sync()
    assert w.state() == (status, {label}, {label})
    assert _patterns(db, w.box) >= {("LABEL_REMOVED", THEM, True)}


@pytest.mark.parametrize("later", ["act", "rule"])
async def test_a_newer_act_keeps_its_list_when_a_label_comes_back(
    db, monkeypatch, later,
):
    """(6501, F1) A sync read the row, and the label is back. Before it writes,
    the member acts again: the list of that act stays whole. A status write of
    a rule is no act, so the label leaves the list."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    async with _as_member(db, db.org_b):
        await w.fix()
        with db.admin_engine.connect() as c:
            row = c.execute(text(
                "SELECT thread_id, labels_before, labels_pushed_at FROM "
                "email_thread_status WHERE thread_id = :t"),
                {"t": w.thread}).one()
        if later == "act":
            _set_labels(db, w.mail, ["Needs Reply", "Newsletter"])
            await w.fix("AWAITING_REPLY")
        else:
            await _write_automated(db, w, "AWAITING")
        await stale_labels._forget(w.box, row, {"newsletter"})
    with db.admin_engine.connect() as c:
        kept = c.execute(text(
            "SELECT labels_before, labels_pushed_at FROM email_thread_status "
            "WHERE thread_id = :t"), {"t": w.thread}).one()
    assert kept.labels_before == (
        ["Needs Reply", "Newsletter"] if later == "act" else ["FYI"])
    if later == "rule":  # the end of the push is not its business
        assert kept.labels_pushed_at == row.labels_pushed_at


async def test_a_newsletter_of_a_rule_that_the_member_takes_off_known_limit(
    db, monkeypatch,
):
    """(6501, F2) A KNOWN LIMIT. The Fix took "Newsletter" off, and a rule puts
    it on again later. The local row then has it before the sync, so no sync
    sees it come back. The member takes it off, and that teaches nothing."""
    w = _fix_world(db, monkeypatch, flag="off")
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    w.server.remote[w.pmid] = {"FYI", "Newsletter"}
    async with _as_member(db, db.org_b):
        await w.sync()
        await w.fix()
        await w.sync()
        _set_labels(db, w.mail, ["Needs Reply", "Newsletter"])
        w.server.remote[w.pmid] = {"Needs Reply", "Newsletter"}
        await w.sync()
        w.server.remote[w.pmid] = {"Needs Reply"}
        await w.sync()
    assert _patterns(db, w.box) == set()


@pytest.mark.parametrize("why", ["busy", "fault"])
async def test_a_thread_with_no_repair_is_counted(db, monkeypatch, why):
    """(6501, F5) The rows stay busy, or the try fails. The log counts the
    thread, as it does after the time limit."""
    import structlog
    from gateway.routes.email.automation import mark_done, stale_labels

    async def take(*_a) -> bool:
        if why == "fault":
            raise RuntimeError("no connection")
        return False

    w = _fix_world(db, monkeypatch, flag="off")
    monkeypatch.setattr(stale_labels, "_REPAIR_DELAYS", (0,))
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        monkeypatch.setattr(mark_done, "_take_thread_rows", take)
        with structlog.testing.capture_logs() as caps:
            await w.sync()
        monkeypatch.undo()
    [line] = [c for c in caps if c["event"] == "email.stale_labels"]
    assert (line["threads"], line["not_repaired"]) == (1, 1)
    assert w.state()[0] == "NEEDS_REPLY"


async def test_a_mark_with_no_proof_changes_nothing(db, monkeypatch):
    """(6501, F6) No message refused, but the job never took "FYI" off. That
    push is not whole. With the proof it is."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        stamp = _row(db, w.box, w.thread).classified_at
        await stale_labels.mark_pushed(w.box, w.thread, stamp, ["Done"])
        assert w.opinion() == (["FYI"], False)
        await stale_labels.mark_pushed(w.box, w.thread, stamp, ["FYI"])
        assert w.opinion() == (["FYI"], True)


async def test_the_job_reads_the_act_again_after_the_lock(db, monkeypatch):
    """(6501, F6) A newer act commits while the job of an open one waits for
    the message rows. The job then sends the label of the newer act, and its
    stamp is the newer one."""
    from gateway.routes.email.automation import mark_done, stale_labels

    w = _fix_world(db, monkeypatch, flag="on")
    take = mark_done._take_thread_rows

    async def after_a_newer_act(*a) -> bool:
        with db.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE email_thread_status SET status = 'AWAITING', "
                "classified_at = now(), labels_pushed_at = now(), "
                "labels_before = ARRAY['FYI', 'Needs Reply'] "
                "WHERE thread_id = :t"), {"t": w.thread})
        return await take(*a)

    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        _set_labels(db, w.mail, ["FYI"])
        monkeypatch.setattr(mark_done, "_take_thread_rows", after_a_newer_act)
        async with _session(db) as s:
            stamp, state, _more = await stale_labels.settle_open(
                s, w.box, w.thread)
    assert stamp == _row(db, w.box, w.thread).classified_at
    assert state == {w.pmid: frozenset({"Awaiting Reply"})}


async def test_a_repair_never_waits_long_for_the_mailbox_row(db, monkeypatch):
    """(6501, F6) A delete of the mailbox holds its row. The repair updates one
    message row two times, so the database checks its keys and waits for that
    row. The sync holds its own lock meanwhile, so the wait must end."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    monkeypatch.setattr(stale_labels, "_MARK_LOCK_MS", 300)
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        _set_labels(db, w.mail, ["FYI", "Newsletter"])
        stamp = _row(db, w.box, w.thread).classified_at
        with db.admin_engine.connect() as c:
            tx = c.begin()
            c.execute(text("SELECT 1 FROM email_accounts WHERE id = "
                           "CAST(:a AS uuid) FOR UPDATE"), {"a": w.box})
            got = await _ends_while_locked(
                stale_labels._put_back(w.box, w.thread, stamp), tx)
        assert got is False
        assert await stale_labels._put_back(w.box, w.thread, stamp) is True
    assert _labels(db, w.mail) == {"Needs Reply", "Newsletter"}


@pytest.mark.parametrize("open_before", [False, True])
async def test_the_later_label_job_of_a_busy_fix_ends_the_act(
    db, monkeypatch, open_before,
):
    """(6501 and 6488) Another writer holds a message row, so the Fix answers
    first and its label job runs later. That push ends the act too. On top of
    an act that a message refused it proves nothing, and the act stays open."""
    from fastapi import BackgroundTasks
    from gateway.routes.email.automation import label_settle, replyzero

    w = _fix_world(db, monkeypatch, flag="off", older=1)
    monkeypatch.setattr(label_settle, "_MEMBER_FIRST_DELAYS", (0,))
    other = _pmid(db, w.others[0])
    async with _as_member(db, db.org_b):
        if open_before:
            w.server.refuse_pmids = {other}
            await w.fix()
            w.server.refuse_pmids = set()
            await w.fix("FYI")
        jobs = BackgroundTasks()
        with db.admin_engine.connect() as c:
            tx = c.begin()
            c.execute(text("SELECT 1 FROM email_messages WHERE id = "
                           "CAST(:m AS uuid) FOR UPDATE"), {"m": w.mail})
            got = await replyzero.apply_thread_status_correction(
                w.box, w.thread, "REPLY", background=jobs)
            tx.rollback()
        assert got["label_later"] is True
        assert w.opinion()[1] is False
        await jobs()
    assert w.state() == _FIXED
    # The message that refused wears "FYI" there, and the job did not know it.
    assert ("FYI" in w.server.remote[other]) is open_before
    assert w.opinion()[1] is not open_before


async def test_a_read_from_before_the_push_ends_no_rule_about_removals(
    db, monkeypatch,
):
    """(6501, F1) The sync reads the mail with "Newsletter". The Fix takes it
    off, whole. A rule writes the status, so the act ends. Then the sync stores
    its old read. That label did not come back, so it stays in the list, and
    its absence in the next sync teaches no exclude."""
    w = _fix_world(db, monkeypatch, flag="off")
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    _set_labels(db, w.mail, ["Newsletter"])
    w.server.remote[w.pmid] = {"Newsletter"}

    async def act() -> None:
        await w.fix()
        assert w.opinion() == (["Newsletter"], True)
        await _write_automated(db, w, "NEEDS_REPLY")

    async with _as_member(db, db.org_b):
        await w.sync()
        await _in_a_sync(w, act, before_read=False)
        assert w.state()[1] == {"Newsletter"}
        await w.sync()
    assert w.state() == _FIXED
    assert _patterns(db, w.box) == set()


async def test_a_label_leaves_the_list_only_inside_the_time_limit(
    db, monkeypatch,
):
    """(6501, 9) The write that takes a label out of the list is under the
    limit of the repairs. A KNOWN LIMIT: after it, the next removal of that
    label teaches nothing."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    w.server.remote[w.pmid] = {"FYI", "Newsletter"}
    async with _as_member(db, db.org_b):
        await w.sync()
        await w.fix()
        await w.sync()
        monkeypatch.setattr(stale_labels, "_REPAIR_TOTAL_S", 0)
        w.server.remote[w.pmid] = {"Needs Reply", "Newsletter"}
        await w.sync()
        assert w.opinion() == (["FYI", "Newsletter"], True)
        w.server.remote[w.pmid] = {"Needs Reply"}
        await w.sync()
    assert _patterns(db, w.box) == {("LABEL_ADDED", THEM, False)}


async def test_a_read_after_the_push_ends_the_rule_though_a_rule_writes_later(
    db, monkeypatch,
):
    """(6501, F1) ``fresh`` asks the end of the PUSH and not the last status
    write. The act is whole. A sync starts, and the member put "Newsletter"
    back. A rule writes the status before the sync reads. The label came back
    all the same, so it leaves the list, and its next removal teaches."""
    w = _fix_world(db, monkeypatch, flag="off")
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    w.server.remote[w.pmid] = {"FYI", "Newsletter"}

    async def rule_writes() -> None:
        await _write_automated(db, w, "NEEDS_REPLY")

    async with _as_member(db, db.org_b):
        await w.sync()
        await w.fix()
        await w.sync()
        w.server.remote[w.pmid] = {"Needs Reply", "Newsletter"}
        await _in_a_sync(w, rule_writes, before_read=True)
        assert _before(db, w.thread) == ["FYI"]
        w.server.remote[w.pmid] = {"Needs Reply"}
        await w.sync()
    assert ("LABEL_REMOVED", THEM, True) in _patterns(db, w.box)


async def test_a_newsletter_put_back_beside_a_late_push_known_limit(
    db, monkeypatch,
):
    """(6501, F1) A KNOWN LIMIT. A sync starts, and then the Fix ends whole. A
    rule writes the status, and the member puts "Newsletter" back before that
    sync reads. The read began before the end of the push, so the label stays
    in the list. Its next removal teaches nothing, and the one after it does."""
    w = _fix_world(db, monkeypatch, flag="off")
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    _set_labels(db, w.mail, ["Newsletter"])
    w.server.remote[w.pmid] = {"Newsletter"}

    async def inside() -> None:
        await w.fix()
        await _write_automated(db, w, "NEEDS_REPLY")
        w.server.remote[w.pmid] = {"Needs Reply", "Newsletter"}

    removed = ("LABEL_REMOVED", THEM, True)
    async with _as_member(db, db.org_b):
        await w.sync()
        await _in_a_sync(w, inside, before_read=True)
        assert _before(db, w.thread) == ["Newsletter"]
        for teaches in (False, True):
            w.server.remote[w.pmid] = {"Needs Reply"}
            await w.sync()
            assert (removed in _patterns(db, w.box)) is teaches
            w.server.remote[w.pmid] = {"Needs Reply", "Newsletter"}
            await w.sync()


def _before(db, thread: str) -> list[str] | None:
    with db.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT labels_before FROM email_thread_status "
            "WHERE thread_id = :t"), {"t": thread}).scalar_one()


async def test_the_repairs_of_a_sync_come_before_the_list_writes(
    db, monkeypatch,
):
    """(6501, 9) One sync brings "Newsletter" back on threads whose act is
    whole, and the old label on one open act. The repair of the open act runs
    first, so slow list writes cannot use up its time."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    order = []

    async def forget(_aid, row, _back) -> None:
        order.append(("forget", row.thread_id))

    async def put_back(_aid, thread, *_a, **_kw) -> bool:
        order.append(("repair", thread))
        return True

    monkeypatch.setattr(stale_labels, "_forget", forget)
    monkeypatch.setattr(stale_labels, "_put_back", put_back)
    threads = ["a-whole", "z-whole"]
    for t in threads:
        _status_row(db, w.box, t, "NEEDS_REPLY",
                    _mail(db, w.box, t, days_ago=1), reason="Fix correction")
    with db.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE email_thread_status SET labels_before = "
            "ARRAY['Newsletter'], labels_pushed_at = classified_at "
            "+ interval '1 second' WHERE thread_id = ANY(:t)"), {"t": threads})
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        await stale_labels.settle_stale(w.box, [
            *((SimpleNamespace(thread_id=t, categories=["Newsletter"]), [])
              for t in threads),
            (SimpleNamespace(thread_id=w.thread, categories=["FYI"]),
             ["Needs Reply"])], None)
    assert order[0] == ("repair", w.thread)
    assert sorted(order[1:]) == [("forget", t) for t in threads]


# ── 11. The sweep that sends a refused label again (task 6501, part 2b) ──────

def _age(db, thread: str, minutes: float) -> None:
    """The act, the last try of the sweep, and what the sync and the rules did
    with the mails so far, are *minutes* older."""
    with db.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE email_messages SET "
            "created_at = created_at - make_interval(mins => :m), "
            "rules_processed_at = rules_processed_at - make_interval(mins => :m) "
            "WHERE thread_id = :t"), {"t": thread, "m": minutes})
        c.execute(text(
            "UPDATE email_thread_status SET "
            "classified_at = classified_at - make_interval(mins => :m), "
            "labels_pushed_at = labels_pushed_at - make_interval(mins => :m), "
            "labels_act_at = labels_act_at - make_interval(mins => :m), "
            "labels_tried_at = labels_tried_at - make_interval(mins => :m) "
            "WHERE thread_id = :t"), {"t": thread, "m": minutes})


def _tries(db, thread: str) -> tuple[bool, int | None]:
    with db.admin_engine.connect() as c:
        return tuple(c.execute(text(
            "SELECT labels_tried_at IS NOT NULL, labels_tries "
            "FROM email_thread_status WHERE thread_id = :t"),
            {"t": thread}).one())


async def _sweep(w) -> int:
    from gateway.routes.email.automation import label_sweep

    return await label_sweep.push_again(w.box)


async def _refused_fix(db, w, *, minutes: float = 21, key: str = "REPLY") -> None:
    """A Fix that the server refused, *minutes* ago."""
    w.server.refuse_labels = True
    await w.fix(key)
    w.server.refuse_labels = False
    w.server.calls.clear()
    _age(db, w.thread, minutes)


class _Answer(Exception):
    """A failed HTTP call, as a provider raises it."""

    def __init__(self, status: int) -> None:
        super().__init__(status)
        self.response = SimpleNamespace(status_code=status)


@pytest.mark.parametrize("flag,act", [
    *[(f, a) for f in ("on", "off") for a in ("fix", "tick", "dismiss",
                                              "reopen")],
    ("off", "done"), ("on", "done"), ("on", "move_back")])
async def test_the_sweep_sends_a_refused_label_again(
    db, monkeypatch, flag, act,
):
    """(6501, 2b) Each act of the member. The server refused the label. The
    sweep sends it, closes the act, and keeps its list and its time. The next
    syncs learn nothing, and the sweep has nothing left to do."""
    w = _fix_world(db, monkeypatch, flag=flag, older=1)
    async with _as_member(db, db.org_b):
        old = await _start(db, w, act)
        run, status, label = _act(db, w, act)
        w.server.refuse_labels = True
        await run()
        w.server.refuse_labels = False
        _age(db, w.thread, 21)
        stamp = _row(db, w.box, w.thread).classified_at
        assert old in w.server.remote[w.pmid]
        assert await _sweep(w) == 1
        assert w.state() == (status, {label}, {label})
        assert not w.server.remote[_pmid(db, w.others[0])] & _CONVERSATION
        assert w.opinion()[1] is True
        assert old in w.opinion()[0]
        assert _row(db, w.box, w.thread).classified_at == stamp
        w.server.calls.clear()
        for _ in range(2):
            await w.sync()
        _age(db, w.thread, 100)  # past the wait of a claim too
        assert await _sweep(w) == 0
    assert w.state() == (status, {label}, {label})
    assert w.server.calls == []
    assert _patterns(db, w.box) == set()


@pytest.mark.parametrize("minutes,taken", [(19, 0), (21, 1)])
async def test_the_sweep_leaves_a_young_act_to_its_label_job(
    db, monkeypatch, minutes, taken,
):
    """(6501, 2b.2) An act of 19 minutes ago can still have its job running."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, minutes=minutes)
        assert await _sweep(w) == taken
        assert w.server.sign_ins == 1 + taken  # one was the Fix
    assert w.state()[2] == ({"Needs Reply"} if taken else {"FYI"})


def test_the_sweep_waits_longer_than_the_longest_label_job():
    """(6501, 2b.2) The waits of the Fix and of its later job, and 40 s for the
    connection of each block, leave half of the limit for the provider."""
    from gateway.routes.email.automation import label_settle as ls
    from gateway.routes.email.automation import label_sweep

    rows = (sum(ls._MEMBER_FIRST_DELAYS) + sum(ls._FIRST_DELAYS)
            + (ls._ROUNDS - 1) * sum(ls._LOOK_DELAYS))
    # The account, the first block and its second try, two looks, the
    # credentials, and the mark.
    blocks = 40 * 7
    assert rows + blocks < label_sweep._OLD_MINUTES * 60 / 2


async def test_the_sweep_leaves_a_label_that_the_member_set_by_hand(
    db, monkeypatch,
):
    """(6501, 2b, the worst fault) The server refused the Fix. The member then
    sets another status label in the mail client, and no sync read it yet. The
    sweep sends nothing. The next sync learns that label."""
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.remote[w.pmid] = {"Awaiting Reply"}
        assert await _sweep(w) == 1
        assert w.server.calls == []
        assert w.opinion() == (["FYI"], False)
        assert _tries(db, w.thread) == (True, 1)
        await w.sync()
        assert w.state()[0] == "AWAITING"
        _age(db, w.thread, 2000)
        await _sweep(w)
    assert w.state() == ("AWAITING", {"Awaiting Reply"}, {"Awaiting Reply"})


async def test_a_label_that_the_member_sets_during_the_send_stays(
    db, monkeypatch,
):
    """(6501, 2b, the worst fault) The member sets another status label between
    the read of the sweep and its write. The sweep takes off only what the act
    took off, so that label stays, and the next sync learns it."""
    w = _fix_world(db, monkeypatch, flag="off")
    entered, release = asyncio.Event(), asyncio.Event()
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.pause = (lambda *_a: True, entered, release)
        sweep = asyncio.create_task(_sweep(w))
        try:
            await asyncio.wait_for(entered.wait(), 30)
            w.server.remote[w.pmid] = {"Awaiting Reply"}
        finally:
            release.set()
        await asyncio.wait_for(sweep, 60)
        assert w.server.remote[w.pmid] == {"Awaiting Reply", "Needs Reply"}
        await w.sync()
    assert w.state()[0] == "AWAITING"
    assert "Awaiting Reply" in w.server.remote[w.pmid]


async def test_the_sweep_adds_no_label_that_the_member_took_off(
    db, monkeypatch,
):
    """(6501, 2b) The label of the act arrived, but its mark did not. The member
    takes the label off in the mail client, and a sync reads that. The app
    shows no label then, so the sweep adds none."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.remote[w.pmid] = {"Needs Reply"}
        await w.sync()
        w.server.remote[w.pmid] = set()
        await w.sync()
        assert w.state() == ("NEEDS_REPLY", set(), set())
        assert await _sweep(w) == 1
    assert w.server.calls == []
    assert w.state() == ("NEEDS_REPLY", set(), set())
    assert w.opinion() == (["FYI"], True)


async def test_the_old_label_by_hand_on_an_open_act_known_limit(
    db, monkeypatch,
):
    """(6501, 2b) A KNOWN LIMIT. The label of the act arrived, but its mark did
    not. The member then puts the exact OLD label back. The server shows the
    same as after a refusal, so the sweep takes that label off once. The next
    try of the member wins, because the act is closed then."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.remote[w.pmid] = {"FYI"}
        await _sweep(w)
        assert w.state() == _FIXED
        w.server.remote[w.pmid] = {"FYI"}
        await w.sync()
        assert w.state() == ("FYI", {"FYI"}, {"FYI"})


async def test_the_sweep_writes_nothing_where_the_label_is_right(
    db, monkeypatch,
):
    """(6501, 2b.2) Open does not mean refused: a second quick Fix, or a
    restart before the mark. The sweep reads, closes the act, and sends no
    call, so no label flips. An old name of the label is right too."""
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.remote[w.pmid] = {"To Reply", "Receipts of 2026"}
        w.server.remote[_pmid(db, w.others[0])] = set()
        assert await _sweep(w) == 1
    assert len(w.server.reads) == 2
    assert w.server.calls == []
    assert w.opinion() == (["FYI"], True)


async def test_the_sweep_takes_an_old_name_of_the_label_off(db, monkeypatch):
    """(6501, 2b.3) The server holds "To Reply", which the app calls "Needs
    Reply". The act replaced it, so the sweep takes it off by its own name."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await w.fix()
        await _refused_fix(db, w, key="AWAITING_REPLY")
        w.server.remote[w.pmid] = {"To Reply", "Receipts of 2026"}
        await _sweep(w)
    assert w.server.remote[w.pmid] == {"Awaiting Reply", "Receipts of 2026"}


async def test_the_sweep_and_a_newsletter(db, monkeypatch):
    """(6501, 2b.3) The act took "Newsletter" off one message: the sweep takes
    it off at the server too. The member added "Marketing" later, so the sweep
    leaves it, here and there. Nothing of this teaches an exclude."""
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    other = _pmid(db, w.others[0])
    _set_labels(db, w.others[0], ["FYI", "Newsletter"])
    w.server.remote[other] = {"FYI", "Newsletter"}
    async with _as_member(db, db.org_b):
        await w.sync()
        await _refused_fix(db, w)
        w.server.remote[w.pmid].add("Marketing")
        await w.sync()
        await _sweep(w)
        assert w.server.remote == {
            w.pmid: {"Needs Reply", "Marketing"}, other: set()}
        for _ in range(2):
            await w.sync()
    assert w.state() == ("NEEDS_REPLY", {"Needs Reply", "Marketing"},
                         {"Needs Reply", "Marketing"})
    assert _patterns(db, w.box) == set()


async def test_the_sweep_repairs_the_app_before_it_sends(db, monkeypatch):
    """(6501, 2b.3) A sync wrote the old label over the app, and its repair did
    not run. The sweep puts the label of the act back first, and sends that."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        _set_labels(db, w.mail, ["FYI"])
        await _sweep(w)
    assert w.state() == _FIXED
    assert w.opinion() == (["FYI"], True)


async def test_a_message_that_refuses_for_ever_ends_in_a_log_line(
    db, monkeypatch,
):
    """(6501, 2b.5) One message of two refuses each time. The other one gets its
    label at the first try. The waits grow, and after 6 refusals the sweep
    stops and says so once. The act stays open, so the status stands. A new act
    of the member starts at zero."""
    import structlog
    from gateway.routes.email.automation import label_sweep

    w = _fix_world(db, monkeypatch, flag="off", older=1)
    other = _pmid(db, w.others[0])
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.refuse_pmids = {other}
        with structlog.testing.capture_logs() as caps:
            assert await _sweep(w) == 1
            assert w.server.remote[w.pmid] == {"Needs Reply"}
            for n, wait in enumerate(label_sweep._WAIT_MINUTES[1:], 1):
                assert _tries(db, w.thread) == (True, n)
                _age(db, w.thread, wait - 1)
                assert await _sweep(w) == 0
                _age(db, w.thread, 2)
                assert await _sweep(w) == 1
            _age(db, w.thread, 100_000)
            assert await _sweep(w) == 0
        assert [c["tries"] for c in caps
                if c["event"] == "email.label_sweep_gave_up"] == [6]
        await w.sync()
        assert w.state() == _FIXED
        assert w.opinion() == (["FYI"], False)
        w.server.refuse_pmids = set()
        await _refused_fix(db, w, key="AWAITING_REPLY")
        assert await _sweep(w) == 1
    assert _tries(db, w.thread) == (True, 0)
    assert w.opinion()[1] is True
    assert w.server.remote[other] == set()


@pytest.mark.parametrize("moves,folder,done", [
    (False, "inbox", True), (True, "inbox", False), (True, "trash", True)])
async def test_a_message_that_the_server_does_not_know(
    db, monkeypatch, moves, folder, done,
):
    """(6501, 2b.5) Gmail deleted the message: it needs no label, and the act
    can close. ⚠️ Outlook gives a MOVED mail a new id. The act stays open until
    the sync knows that id, or until the row is in the trash. The other message
    gets its label in each case."""
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    w.server.REKEYS_MESSAGE_IDS = moves
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE email_messages SET folder = :f "
                       "WHERE id = CAST(:m AS uuid)"),
                  {"f": folder, "m": w.others[0]})
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.gone = {_pmid(db, w.others[0])}
        assert await _sweep(w) == 1
    assert w.opinion() == (["FYI"], done)
    assert _tries(db, w.thread) == (True, 0 if done else 1)
    assert w.state() == _FIXED


async def test_the_sweep_waits_for_no_writer_that_holds_a_message(
    db, monkeypatch,
):
    """(6501, 2b.3) A rules job holds a message row. The sweep sends nothing,
    counts no refusal and marks nothing. It tries again after 15 minutes."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        with db.admin_engine.connect() as c:
            tx = c.begin()
            c.execute(text("SELECT 1 FROM email_messages WHERE id = "
                           "CAST(:m AS uuid) FOR UPDATE"), {"m": w.mail})
            assert await _ends_while_locked(_sweep(w), tx) == 1
        assert w.server.calls == []
        assert _tries(db, w.thread) == (True, 0)
        assert w.opinion() == (["FYI"], False)
        _age(db, w.thread, 14)
        assert await _sweep(w) == 0
        _age(db, w.thread, 2)
        assert await _sweep(w) == 1
    assert w.state() == _FIXED


@pytest.mark.parametrize("when", ["read", "send"])
@pytest.mark.parametrize("writer", ["act", "rule"])
async def test_a_newer_write_wins_over_the_sweep(db, monkeypatch, when, writer):
    """(6501, 2b.3) The member clicks, or a rule writes the status, while the
    sweep reads or sends. At the end the server shows the newer status, and the
    older act does not count as whole."""
    w = _fix_world(db, monkeypatch, flag="off")
    entered, release = asyncio.Event(), asyncio.Event()

    async def newer() -> None:
        if writer == "act":
            await w.fix("AWAITING_REPLY")
            return
        await _write_automated(db, w, "AWAITING")
        _set_labels(db, w.mail, ["Awaiting Reply"])
        await w.server.set_labels(
            w.pmid, add=["Awaiting Reply"], remove=["Needs Reply", "FYI"])

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        if when == "read":
            async def once() -> None:
                w.server.after_read = None
                await newer()
                w.server.calls.clear()

            w.server.after_read = once
            await _sweep(w)
            assert w.server.calls == []
            if writer == "act":
                # A second act sends its own difference only, so it is open
                # too. The sweep takes it later.
                assert "FYI" in w.server.remote[w.pmid]
                _age(db, w.thread, 21)
                assert await _sweep(w) == 1
        else:
            w.server.pause = (lambda *_a: True, entered, release)
            sweep = asyncio.create_task(_sweep(w))
            try:
                await asyncio.wait_for(entered.wait(), 30)
                await newer()
            finally:
                release.set()
            await asyncio.wait_for(sweep, 60)
    assert w.state() == ("AWAITING", {"Awaiting Reply"}, {"Awaiting Reply"})


async def test_new_mail_after_the_read_waits_for_the_next_try(db, monkeypatch):
    """(6501, 2b.3) A mail of the thread is stored after the sweep read the
    labels. Nobody knows what that mail wears, so the sweep sends nothing."""
    w = _fix_world(db, monkeypatch, flag="off")

    async def arrives() -> None:
        _mail(db, w.box, w.thread, days_ago=0)

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.after_read = arrives
        await _sweep(w)
    assert w.server.calls == []
    assert w.opinion() == (["FYI"], False)
    assert _tries(db, w.thread) == (True, 0)


@pytest.mark.parametrize("why", ["signed_out", "stopped", "error"])
async def test_a_mailbox_that_does_not_sync_uses_no_try(db, monkeypatch, why):
    """(6501, 2b.6) The sign-in is refused, the member stopped the sync, or the
    last sync failed. No thread is claimed, so nothing counts to the end."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.signed_in = why != "signed_out"
        with db.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE email_accounts SET sync_enabled = :on, "
                "sync_status = :st WHERE id = CAST(:a AS uuid)"),
                {"a": w.box, "on": why != "stopped",
                 "st": "error" if why == "error" else "idle"})
        assert await _sweep(w) == 0
    assert _tries(db, w.thread) == (False, None)
    assert w.server.reads == w.server.calls == []


def _more_open_acts(db, w, count: int) -> list[str]:
    """*count* more threads with a refused act of long ago."""
    out = []
    for n in range(count):
        t = f"more-{n:02d}"
        mid = _mail(db, w.box, t, days_ago=3, categories=["Needs Reply"])
        _status_row(db, w.box, t, "NEEDS_REPLY", mid, reason="Fix correction",
                    days_ago=2 - n / 100)
        w.server.remote[_pmid(db, mid)] = {"FYI"}
        out.append(t)
    with db.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE email_thread_status SET labels_before = ARRAY['FYI'], "
            "labels_pushed_at = classified_at WHERE thread_id = ANY(:t)"),
            {"t": out})
    _stored_long_ago(db, *out)
    return out


@pytest.mark.parametrize("where", ["read", "send"])
@pytest.mark.parametrize("status", [401, 429])
async def test_a_mailbox_that_refuses_stops_the_sweep(
    db, monkeypatch, where, status,
):
    """(6501, 2b.6) The mail server wants a pause, or the sign-in is gone. That
    says nothing about a message: the sweep stops, and nothing counts."""
    w = _fix_world(db, monkeypatch, flag="off")
    _more_open_acts(db, w, 3)
    async with _as_member(db, db.org_b):
        if where == "read":
            w.server.read_fault = _Answer(status)
        else:
            async def refuse(*_a, **_kw):
                w.server.calls.append(("refused", (), ()))
                raise _Answer(status)

            w.server.set_labels = refuse
        assert await _sweep(w) == 1
    # The message is read again right before its write.
    assert len(w.server.reads) == (2 if where == "send" else 1)
    assert len(w.server.calls) == (where == "send")
    assert _tries(db, "more-00") == (True, 0)
    assert _tries(db, "more-01") == (False, None)


async def test_a_fault_of_one_thread_stops_no_other_one(db, monkeypatch):
    """(6501, 2b) No message of a thread can be read. The sweep sends nothing
    there, counts one try, and goes on with the next thread."""
    w = _fix_world(db, monkeypatch, flag="off")
    _more_open_acts(db, w, 2)
    w.server.read_fault = _Answer(500)

    async with _as_member(db, db.org_b):
        assert await _sweep(w) == 2
    assert w.server.calls == []
    assert [_tries(db, t) for t in ("more-00", "more-01")] == [(True, 1)] * 2


async def test_one_cycle_takes_ten_threads_and_the_oldest_first(
    db, monkeypatch,
):
    """(6501, 2b.6) 12 open acts, one sign-in, and 10 threads in one cycle. The
    next cycle takes the other two before it takes one again."""
    w = _fix_world(db, monkeypatch, flag="off")
    threads = _more_open_acts(db, w, 12)
    w.server.refuse_labels = True
    async with _as_member(db, db.org_b):
        assert await _sweep(w) == 10
        assert w.server.sign_ins == 1
        assert [t for t in threads if _tries(db, t)[0]] == threads[:10]
        for t in threads:
            _age(db, t, 61)
        w.server.reads.clear()
        await _sweep(w)
        with db.admin_engine.connect() as c:
            first = c.execute(text(
                "SELECT thread_id FROM email_messages WHERE "
                "provider_message_id = ANY(:p)"),
                {"p": w.server.reads[:4]}).scalars().all()  # two for each
    assert set(first) == set(threads[10:])


async def test_no_thread_starts_after_the_time_of_the_sweep(db, monkeypatch):
    """(6501, 2b.6) A slow mail server. Each thread costs 25 s of a fake clock
    in its two reads, so the third one starts at 50 s, and no other one starts after 60 s."""
    from gateway.routes.email.automation import label_sweep

    w = _fix_world(db, monkeypatch, flag="off")
    _more_open_acts(db, w, 5)
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(label_sweep, "time",
                        SimpleNamespace(monotonic=lambda: clock.now))

    async def slow() -> None:
        clock.now += 12.5

    w.server.after_read = slow
    async with _as_member(db, db.org_b):
        assert await _sweep(w) == 3


async def test_two_replicas_take_a_thread_once(db, monkeypatch):
    """(6501, 2b.8) Two replicas sweep the mailbox at the same time. The claim
    commits before the first call, so the second one finds nothing due."""
    w = _fix_world(db, monkeypatch, flag="off")
    entered, release = asyncio.Event(), asyncio.Event()
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.pause = (lambda *_a: True, entered, release)
        first = asyncio.create_task(_sweep(w))
        try:
            await asyncio.wait_for(entered.wait(), 30)
            assert await _sweep(w) == 0
        finally:
            release.set()
        assert await asyncio.wait_for(first, 60) == 1
    assert len(w.server.calls) == 1


async def test_a_claim_waits_for_no_writer_of_the_status_row(db, monkeypatch):
    """(6501, 2b.8) A rules job, or the delete of the mailbox, holds the status
    row. The claim skips it."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        with db.admin_engine.connect() as c:
            tx = c.begin()
            c.execute(text("SELECT 1 FROM email_thread_status WHERE "
                           "thread_id = :t FOR UPDATE"), {"t": w.thread})
            assert await _ends_while_locked(_sweep(w), tx) == 0
    assert w.server.reads == []


async def test_the_sweep_holds_no_session_across_a_provider_call(
    db, monkeypatch,
):
    """(6501, 2b.6) No block is open while the mail server works, in the sweep
    and in the ``converge`` after a newer write."""
    from gateway.routes.email.automation import (
        label_sweep,
        mark_done,
        replyzero,
        stale_labels,
    )

    w = _fix_world(db, monkeypatch, flag="off")
    opened, seen = [], []
    real = label_sweep._tenant_session

    @asynccontextmanager
    async def counted(*a, **kw):
        async with real(*a, **kw) as s:
            opened.append(1)
            try:
                yield s
            finally:
                opened.pop()

    for mod in (label_sweep, mark_done, replyzero, stale_labels):
        monkeypatch.setattr(mod, "_tenant_session", counted)
    for name in ("authenticate", "message_labels", "set_labels"):
        call = getattr(w.server, name)

        async def watched(*a, _call=call, _name=name, **kw):
            seen.append((_name, len(opened)))
            return await _call(*a, **kw)

        setattr(w.server, name, watched)
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        seen.clear()

        async def click() -> None:
            await _write_automated(db, w, "AWAITING")

        inner = w.server.set_labels

        async def then_a_rule(*a, **kw):
            await inner(*a, **kw)
            w.server.set_labels = inner
            await click()

        w.server.set_labels = then_a_rule
        await _sweep(w)
    names = [n for n, _open in seen]
    assert names[:4] == [
        "authenticate", "message_labels", "message_labels", "set_labels"]
    assert names.count("set_labels") > 1  # converge ran
    assert {open_ for _n, open_ in seen} == {0}


@pytest.mark.parametrize("value", ["", "other"])
async def test_with_the_flag_off_the_sweep_does_nothing(db, monkeypatch, value):
    """(6501, 2b.1) The flag is empty, or it names another organization. No
    session opens, and the mail server hears nothing."""
    from acb_common import get_settings

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        monkeypatch.setattr(get_settings(), "email_stale_label_orgs",
                            db.org_a if value else "")
        w.server.sign_ins = 0
        begins, sent = await _traffic(lambda: _sweep(w))
    assert (begins, sent, w.server.sign_ins) == (0, [], 0)


async def test_the_sweep_stays_inside_one_organization(db, monkeypatch):
    """(6501, 2b.8) The same mailbox id under the binding of another
    organization: row-level security shows no open act."""
    from acb_common import get_settings

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
    monkeypatch.setattr(get_settings(), "email_stale_label_orgs", "*")
    async with _as_member(db, db.org_a):
        assert await _sweep(w) == 0
    assert _tries(db, w.thread) == (False, None)


async def test_the_loop_of_the_mailbox_runs_the_sweep(db, monkeypatch):
    """(6501, 2b) The hook of the sync loop runs the sweep after the follow-up
    scan."""
    from email_ingestion.post_sync import hooks, run_hook
    from gateway.routes.email import scheduler_hooks

    for name in vars(hooks):
        monkeypatch.setattr(hooks, name, getattr(hooks, name))
    w = _fix_world(db, monkeypatch, flag="off")
    scheduler_hooks.register_email_post_sync_hooks()
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        await run_hook(hooks.send_follow_up_reminders, w.box)
    assert w.state() == _FIXED


async def test_a_flip_of_the_sweep_starts_no_ai_and_no_rule(db, monkeypatch):
    """(6501, 2b.7) The sweep changes a label at the server, so the next sync
    stores a changed mail and runs the pipeline for new mail. That run asks no
    model, runs no rule and writes no status."""
    import importlib

    from acb_llm import context
    from gateway.routes.email import scheduler_hooks
    from gateway.routes.email.automation import engine, replyzero, senders

    asked = []

    async def model(*_a, **_kw):
        asked.append(1)
        raise RuntimeError("no model in this test")

    monkeypatch.setattr(context, "acompletion_with_fallback", model)
    monkeypatch.setattr(
        importlib.import_module("acb_llm.decide"), "decide", model)
    for mod in (engine, replyzero, senders):
        monkeypatch.setattr(mod, "_llm_json", model)
    w = _fix_world(db, monkeypatch, flag="off")
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE email_messages SET rules_processed_at = now() "
                       "WHERE id = CAST(:m AS uuid)"), {"m": w.mail})
        c.execute(text(
            "INSERT INTO email_assistant_settings (account_id, auto_run, "
            "organization_id) VALUES (CAST(:a AS uuid), true, "
            "CAST(:o AS uuid))"), {"a": w.box, "o": db.org_b})

    def counts() -> tuple[int, int]:
        with db.admin_engine.connect() as c:
            return tuple(c.execute(text(
                "SELECT (SELECT count(*) FROM email_executed_rules WHERE "
                "account_id = CAST(:a AS uuid)), (SELECT count(*) FROM "
                "email_rule_patterns WHERE account_id = CAST(:a AS uuid))"),
                {"a": w.box}).one())

    async with _as_member(db, db.org_b):
        await w.sync()
        await _refused_fix(db, w)
        # The senders of the mailbox are known before the sweep.
        await scheduler_hooks.process_new_mail(w.box)
        asked.clear()
        before = counts(), _row(db, w.box, w.thread)
        await _sweep(w)
        await w.sync()
        assert set(_message(db, w.mail).labels) == {"Needs Reply"}
        await scheduler_hooks.process_new_mail(w.box)
    assert asked == []
    after = _row(db, w.box, w.thread)
    assert counts() == before[0]
    assert (after.status, after.reason, after.classified_at) == (
        before[1].status, before[1].reason, before[1].classified_at)
    # The control: a mail newer than the rules does ask the model.
    _mail(db, w.box, w.thread, days_ago=-0.01)
    async with _as_member(db, db.org_b):
        await scheduler_hooks.process_new_mail(w.box)
    assert asked


@pytest.mark.parametrize("kind", ["gmail", "microsoft"])
async def test_the_provider_says_what_a_message_wears(kind):
    """(6501, 2b.3) The real provider classes over a fake server: the names of
    the labels, None for a message that does not exist, and an error for any
    other answer. No body comes back."""
    import httpx

    server: Any = (_GmailServer({i: n for n, i in _LIVE.items()})
                   if kind == "gmail" else _GraphServer(*_LIVE))
    server.mails["pm-1"] = ("t", THEM, (
        ["INBOX", "Label_3", "Label_1"] if kind == "gmail"
        else ["FYI", "Newsletter"]))
    asked: list[Any] = []

    def answer(request: Any) -> Any:
        asked.append(request)
        path = request.url.path
        if path.endswith("pm-2"):
            return httpx.Response(404, json={"error": {"errors": [
                {"reason": "notFound"}]}})
        if path.endswith("pm-3"):
            return httpx.Response(500)
        return server.answer(request)

    p = server.provider()
    _serve(p, answer)
    assert await p.message_labels("pm-1") == {"FYI", "Newsletter"}
    params = asked[-1].url.params
    assert params.get("format", params.get("$select")) in (
        "minimal", "categories")
    assert await p.message_labels("pm-2") is None
    with pytest.raises(httpx.HTTPStatusError):
        await p.message_labels("pm-3")


@pytest.mark.parametrize("listed", [True, False])
async def test_a_gmail_label_newer_than_the_list_is_never_missed(listed):
    """(6501, 2b, the worst fault) The member makes a label after the sweep read
    the label list. The read asks for the list again. A label that has no name
    then raises, because it could be a status that the member chose."""
    old = {"Label_3": "FYI"}
    server = _GmailServer(
        old, {**old, "Label_9": "Awaiting Reply"} if listed else old)
    server.mails["pm-1"] = ("t", THEM, ["INBOX", "Label_9"])
    p = server.provider()
    if listed:
        assert await p.message_labels("pm-1") == {"Awaiting Reply"}
    else:
        with pytest.raises(LookupError):
            await p.message_labels("pm-1")
    assert server.label_reads() == 2


async def test_a_provider_with_no_labels_wears_none():
    """(6501, 2b) IMAP has no labels, so each message reads as bare."""
    from email_ingestion.providers.imap import IMAPProvider

    assert await IMAPProvider({}).message_labels("1") == set()


async def test_the_sweep_sends_nothing_while_a_job_holds_the_status(
    db, monkeypatch,
):
    """(6501, 2b.3) A rules job wrote a new status after the claim, and it did
    not commit yet. Its message rows are free. The sweep cannot read that
    status, so it sends nothing, counts nothing and tries later."""
    w = _fix_world(db, monkeypatch, flag="off")
    held: list[Any] = []

    async def a_job_writes() -> None:
        w.server.after_read = None
        c = db.admin_engine.connect()
        held.append((c, c.begin()))
        c.execute(text("UPDATE email_thread_status SET status = 'AWAITING', "
                       "classified_at = now() WHERE thread_id = :t"),
                  {"t": w.thread})

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.after_read = a_job_writes
        try:
            await _sweep(w)
        finally:
            for c, tx in held:
                tx.rollback()
                c.close()
    assert held
    assert w.server.calls == []
    assert _tries(db, w.thread) == (True, 0)


async def test_a_refusal_counts_for_its_own_act_only(db, monkeypatch):
    """(6501, 2b.5) The member acts again while the server refuses the label of
    the older act. That refusal says nothing about the new act."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)

        async def click_then_refuse(*_a, **_kw) -> None:
            del w.server.set_labels
            await w.fix("AWAITING_REPLY")
            raise _Answer(500)

        w.server.set_labels = click_then_refuse
        assert await _sweep(w) == 1
    assert _tries(db, w.thread) == (True, 0)


async def test_converge_repairs_a_newsletter_that_a_late_sync_brought(
    db, monkeypatch,
):
    """(6501, 2b.4) A late sync wrote back only the "Newsletter" that the open
    act took off. The label job takes it off in the app and at the server."""
    from gateway.routes.email.automation import mark_done

    w = _fix_world(db, monkeypatch, flag="on")
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    w.server.remote[w.pmid] = {"FYI", "Newsletter"}
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await _resolve(db, w.box, w.thread)
        w.server.refuse_labels = False
        _set_labels(db, w.mail, ["Done", "Newsletter"])
        await mark_done.converge(w.server, w.box, w.thread)
    assert w.state() == ("DONE", {"Done"}, {"Done"})


async def test_an_act_that_closed_before_the_lock_takes_no_cleanup_label_off(
    db, monkeypatch,
):
    """(6501, 2b.4) ``converge`` waits for the rows, and the act closes
    meanwhile. A Newsletter at the server can be a new one of the member then,
    so the push names no cleanup label."""
    from gateway.routes.email.automation import mark_done, stale_labels

    w = _fix_world(db, monkeypatch, flag="on")
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    take = mark_done._take_thread_rows

    async def after_the_mark(*a) -> bool:
        with db.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE email_thread_status SET labels_pushed_at = "
                "classified_at + interval '1 second' WHERE thread_id = :t"),
                {"t": w.thread})
        return await take(*a)

    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        _set_labels(db, w.mail, ["FYI"])
        monkeypatch.setattr(mark_done, "_take_thread_rows", after_the_mark)
        async with _session(db) as s:
            _stamp, _state, cleanup = await stale_labels.settle_open(
                s, w.box, w.thread)
    assert cleanup == frozenset()


# ── 12. The sweep and what the member did in the mail client ─────────────────

#: Where the member acts: before the sweep with a sync after it, right before
#: the claim, after the first read, and after the local commit of the sweep.
_POINTS = ("synced", "before_claim", "after_read", "after_local")


async def _open_world(db, monkeypatch, *, flag: str, moves: bool, older: int,
                      push: str):
    """A Fix from "FYI" to "Needs Reply" that is open for 21 minutes. *push*:
    ``refused``, ``partial`` (only the newest message took the label), or
    ``arrived`` (each one did, and the mark is missing). *moves* is Outlook."""
    w = _fix_world(db, monkeypatch, flag=flag, older=older)
    if moves:
        w.server.REKEYS_MESSAGE_IDS = True
        w.server.told = {pmid: set(x) for pmid, x in w.server.remote.items()}
    w.server.refuse_labels = push == "refused"
    w.server.refuse_pmids = (
        {_pmid(db, o) for o in w.others} if push == "partial" else set())
    await w.fix()
    w.server.refuse_labels, w.server.refuse_pmids = False, set()
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE email_thread_status SET labels_pushed_at = "
                       "classified_at WHERE thread_id = :t"), {"t": w.thread})
    _age(db, w.thread, 21)
    return w


async def _at_point(w, monkeypatch, point: str, change) -> None:
    """Run the sweep, and *change* the labels at the server at *point*."""
    from gateway.routes.email.automation import label_sweep

    if point in ("synced", "before_claim"):
        change()
        if point == "synced":
            await w.sync()
        w.server.calls.clear()  # the label job of what that sync learned
        await _sweep(w)
        return
    w.server.calls.clear()
    settle, done = label_sweep._settle_here, []

    async def wrapped(*a):
        if point == "after_read":
            change()
        got = await settle(*a)
        if point == "after_local":
            change()
        done.append(1)
        return got

    with monkeypatch.context() as m:
        m.setattr(label_sweep, "_settle_here", wrapped)
        await _sweep(w)
    assert done == [1]


async def _stands(db, w, case: Any = None) -> None:
    """Five syncs that read each message change no status, no reason and no
    learned row: a closed act never goes back by itself."""
    def kept() -> Any:
        row = _row(db, w.box, w.thread)
        return row.status, row.reason, row.classified_at, _patterns(db, w.box)

    before = kept()
    for _ in range(5):
        if w.server.told is not None:
            w.server.told = {}
        await w.sync()
    assert kept() == before, case


async def _later(db, w) -> None:
    """The next syncs and the next tries of the sweep."""
    await w.sync()
    for _ in range(2):
        _age(db, w.thread, 2000)
        await _sweep(w)
        await w.sync()


@pytest.mark.parametrize("flag,moves,older,push", [
    *[("off", moves, older, push) for moves in (False, True)
      for older, push in ((0, "refused"), (0, "arrived"), (2, "refused"),
                          (2, "partial"), (2, "arrived"))],
    ("on", False, 0, "refused"), ("on", True, 2, "partial")])
async def test_the_member_wins_over_the_sweep(
    db, monkeypatch, flag, moves, older, push,
):
    """(6501, F1 to F3) What the member does in the mail client at each point of
    the sweep, with one message and with three, on Gmail and on Outlook. A label
    that the member took off never comes back, a label that the member set
    stays, and the sweep adds nothing but the label of the act.

    The member can set the third label on an OLD Outlook mail before the sweep
    sends. The sync learns it, and that ends the act. The newest mail still
    wears the refused old label, so the learner tells the server the labels of
    each message (task 6797, R2). The status that the member set last then stands
    through five more reads of each mail (task 6778)."""
    for point in _POINTS:
        for gesture in ("nothing", "marketing_off", "third", "all_off",
                        "third_on_an_old_one"):
            if gesture == "third_on_an_old_one" and not older:
                continue
            case = (point, gesture)
            async with _as_member(db, db.org_b):
                w = await _open_world(db, monkeypatch, flag=flag, moves=moves,
                                      older=older, push=push)
                newest = w.server.remote[w.pmid]
                if gesture == "marketing_off":
                    newest.add("Marketing")
                    await w.sync()
                    assert "Marketing" in w.state()[1], case

                def change(w=w, gesture=gesture) -> None:
                    newest = w.server.remote[w.pmid]
                    if gesture == "marketing_off":
                        newest.discard("Marketing")
                    elif gesture == "third":
                        w.server.remote[w.pmid] = {"Awaiting Reply"}
                    elif gesture == "all_off":
                        w.server.remote[w.pmid] = set()
                    elif gesture == "third_on_an_old_one":
                        w.server.remote[_pmid(db, w.others[0])] = {
                            "Awaiting Reply"}

                await _at_point(w, monkeypatch, point, change)
                sent = [a for _p, a, _r in w.server.calls]
                await _later(db, w)
                await _stands(db, w, case)
            assert {lab for a in sent for lab in a} <= {"Needs Reply"}, case
            old = [w.server.remote[_pmid(db, o)] for o in w.others]
            status, here, there = w.state()
            assert here == there, case
            if gesture in ("nothing", "marketing_off"):
                assert (status, there) == ("NEEDS_REPLY", {"Needs Reply"}), case
                assert old == [set()] * older, case
            elif gesture == "all_off":
                assert (status, there) == ("NEEDS_REPLY", set()), case
                assert old == [set()] * older, case
            else:
                assert status == "AWAITING", case
                assert there == {"Awaiting Reply"}, case


async def test_the_sync_puts_no_label_back_that_the_member_took_off(
    db, monkeypatch,
):
    """(6501, F2) Outlook, three messages. The newest one took the new label,
    and two refused. The member takes the label off the newest one. The next
    sync reads the old label of the other two, and its repair takes it off the
    app. It must not put the new label on the newest message again."""
    async with _as_member(db, db.org_b):
        w = await _open_world(db, monkeypatch, flag="off", moves=True, older=2,
                              push="partial")
        w.server.remote[w.pmid] = set()
        w.server.told = {}  # the sync reads each message
        await w.sync()
        assert _labels(db, w.mail) == set()
        assert [_labels(db, o) for o in w.others] == [set(), set()]
        await _sweep(w)
    assert w.server.remote[w.pmid] == set()
    assert not set().union(*w.server.remote.values())


@pytest.mark.parametrize("before,taken", [([], 0), (["Newsletter"], 1)])
async def test_a_thread_that_had_no_status_label_known_limit(
    db, monkeypatch, before, taken,
):
    """(6501) A KNOWN LIMIT. The thread wore no status label, and the server
    refused the Fix. That looks like a label that the member took off, so the
    sweep adds none. The act uses no try and logs no broken mailbox, and the
    status stands."""
    import structlog

    w = _fix_world(db, monkeypatch, flag="off")
    _set_labels(db, w.mail, before)
    w.server.remote[w.pmid] = set(before)
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        with structlog.testing.capture_logs() as caps:
            assert await _sweep(w) == taken
            await _later(db, w)
    assert w.state() == ("NEEDS_REPLY", set(), set())
    assert _tries(db, w.thread) == ((True, 0) if taken else (False, None))
    assert not [c for c in caps if c["event"] in (
        "email.label_sweep_gave_up", "email.label_sweep_ended")]


@pytest.mark.parametrize("beside", [set(), {"FYI"}])
async def test_a_status_label_that_the_app_shows_too_stays(
    db, monkeypatch, beside,
):
    """(6501) A message wears another status label, in the app too. The sweep
    leaves it and repairs the other message. With an old label beside it the
    act cannot close: that sync would undo the status. The sweep ends quietly
    then, for the mailbox is fine."""
    import structlog

    w = _fix_world(db, monkeypatch, flag="off", older=1)
    other = _pmid(db, w.others[0])
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.remote[other] = {"Awaiting Reply"} | beside
        _set_labels(db, w.others[0], ["Awaiting Reply"])
        with structlog.testing.capture_logs() as caps:
            await _sweep(w)
            assert w.state() == _FIXED
            assert w.server.remote[other] == {"Awaiting Reply"} | beside
            assert _labels(db, w.others[0]) == {"Awaiting Reply"}
            assert w.opinion() == (["FYI"], not beside)
            assert _tries(db, w.thread) == (True, 1 if beside else 0)
            for _ in range(8):
                _age(db, w.thread, 2000)
                await _sweep(w)
    events = [(c["event"], c["log_level"], c.get("why")) for c in caps
              if c["event"].startswith("email.label_sweep_")]
    assert events == (
        [("email.label_sweep_ended", "info", "left")] if beside else [])


async def test_a_mail_that_moved_ends_the_sweep_with_no_warning(
    db, monkeypatch,
):
    """(6501) Outlook does not know a message, and no sync brings its new id.
    The others are right. After 6 tries the sweep ends, and that is no warning
    about the mailbox. A draft with an old id uses no try at all."""
    import structlog

    w = _fix_world(db, monkeypatch, flag="off", older=1)
    w.server.REKEYS_MESSAGE_IDS = True
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.gone = {_pmid(db, w.others[0])}
        with structlog.testing.capture_logs() as caps:
            for _ in range(8):
                await _sweep(w)
                _age(db, w.thread, 2000)
        assert _tries(db, w.thread) == (True, 6)
        assert w.opinion() == (["FYI"], False)
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_messages SET folder = 'drafts' "
                           "WHERE id = CAST(:m AS uuid)"), {"m": w.others[0]})
        await _refused_fix(db, w, key="AWAITING_REPLY")
        await _sweep(w)
    assert _tries(db, w.thread) == (True, 0)
    assert w.opinion()[1] is True
    assert [(c["log_level"], c["why"]) for c in caps
            if c["event"] == "email.label_sweep_ended"] == [("info", "unknown")]
    assert not [c for c in caps if c["event"] == "email.label_sweep_gave_up"]


async def test_a_mail_newer_than_the_act_takes_no_label_from_it(
    db, monkeypatch,
):
    """(6501) A mail came after the refused Fix, and no rule wrote a status. A
    late sync wrote the old label over the app. The label of the act belongs to
    the message that wears the old one, not to the newer mail."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        new = _pmid(db, _mail(db, w.box, w.thread, days_ago=-0.01))
        w.server.remote[new] = set()
        _set_labels(db, w.mail, ["FYI"])
        await _sweep(w)
    assert w.state() == _FIXED
    assert w.server.remote[new] == set()


async def test_the_old_label_by_hand_after_a_sync_known_limit(
    db, monkeypatch,
):
    """(6501, F4) A KNOWN LIMIT. The label arrived, but its mark did not. The
    member takes it off, a sync reads that, and the member puts the OLD label
    on. The app writes empty rows itself, and no table says when a sync read a
    message. So the status of the act wins, and the sweep takes that label off
    once. The next try of the member wins."""
    async with _as_member(db, db.org_b):
        w = await _open_world(db, monkeypatch, flag="off", moves=False, older=0,
                              push="arrived")
        w.server.remote[w.pmid] = set()
        await w.sync()
        w.server.remote[w.pmid] = {"FYI"}
        await _sweep(w)
        assert w.state() == _FIXED
        w.server.remote[w.pmid] = {"FYI"}
        await w.sync()
    assert w.state() == ("FYI", {"FYI"}, {"FYI"})


async def test_the_sweep_sends_the_follow_up_of_a_move_back(db, monkeypatch):
    """(6501) A move back that restored "Follow-up" was refused. It is a label
    of the act, so it goes with "Awaiting Reply" to the message that still
    wears the old label."""
    from gateway.routes.email.automation import mark_done

    w = _fix_world(db, monkeypatch, flag="on")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, key="AWAITING_REPLY")
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_thread_status SET reason = :r "
                           "WHERE thread_id = :t"),
                      {"t": w.thread, "r": mark_done.RESTORED_FOLLOW_UP_REASON})
        _set_labels(db, w.mail, ["Awaiting Reply", "Follow-up"])
        await _sweep(w)
    both = {"Awaiting Reply", "Follow-up"}
    assert w.state() == ("AWAITING", both, both)


@pytest.mark.parametrize("act", ["done", "move_back"])
@pytest.mark.parametrize("change", ["third", "off"])
async def test_a_held_thread_takes_no_label_from_the_mail_client_known_limit(
    db, monkeypatch, act, change,
):
    """(6501, P2) With EMAIL_MARK_DONE_ORGS on, a Done by hand is held, and a
    move back is safe for 10 minutes. The SYNC puts the label of the member's
    act back over a change in the mail client. The sweep changes nothing of
    that. A Fix has no such hold (the matrix above)."""
    w = _fix_world(db, monkeypatch, flag="on")
    async with _as_member(db, db.org_b):
        await _start(db, w, act)
        run, status, label = _act(db, w, act)
        await run()
        w.server.remote[w.pmid] = (
            {"FYI"} if change == "third" else set())
        await w.sync()
    assert w.state() == (status, {label}, {label})


async def test_two_quick_acts_have_two_old_labels_known_limit(db, monkeypatch):
    """(6501) A KNOWN LIMIT. Two acts came quickly, and both arrived, but the
    second one stays open. Its list holds both old labels. The member puts one
    of them back by hand, and the sweep takes that one off once too."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await w.fix()
        w.server.refuse_labels = False
        await w.fix("AWAITING_REPLY")
        assert w.opinion() == (["FYI", "Needs Reply"], False)
        _age(db, w.thread, 21)
        w.server.remote[w.pmid] = {"Needs Reply"}
        await _sweep(w)
    assert w.state() == ("AWAITING", {"Awaiting Reply"}, {"Awaiting Reply"})


async def test_the_sweep_adds_no_second_name_of_the_label(db, monkeypatch):
    """(6501) The message wears "To Reply", an old name of the label of the act,
    and the old status label. The sweep takes the old label off, and it does not
    put "Needs Reply" beside "To Reply"."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.remote[w.pmid] = {"To Reply", "FYI"}
        await _sweep(w)
    assert w.server.remote[w.pmid] == {"To Reply"}
    assert w.state()[1] == {"Needs Reply"}


@pytest.mark.parametrize("pushed,start,shown", [
    (None, -1, True), (10, 5, True), (None, 5, False)])
async def test_a_read_from_before_the_push_repairs_the_whole_thread(
    db, monkeypatch, pushed, start, shown,
):
    """(6501, F2) Only an older mail wore the old label, so the act put its
    label on the newest one, which wore none. A read that began before the act,
    or before the end of its push, cannot show a removal by the member. Its
    repair puts that label back in the app. A read from after an open act can
    show one, so the repair then takes only the old label off. *pushed* and
    *start* are the seconds after the act."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off", older=1)
    _set_labels(db, w.mail, [])
    w.server.remote[w.pmid] = set()
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        assert w.state()[1] == {"Needs Reply"}
        act = _row(db, w.box, w.thread).classified_at
        if pushed:
            with db.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE email_thread_status SET labels_pushed_at = "
                    "classified_at + make_interval(secs => :s) "
                    "WHERE thread_id = :t"), {"t": w.thread, "s": pushed})
        _set_labels(db, w.mail, [])
        _set_labels(db, w.others[0], ["FYI"])
        old = SimpleNamespace(thread_id=w.thread, categories=["FYI"])
        await stale_labels.settle_stale(
            w.box, [(old, [])], act + timedelta(seconds=start))
    assert _labels(db, w.others[0]) == set()
    assert w.state()[1] == ({"Needs Reply"} if shown else set())


@pytest.mark.parametrize("late_fault", [False, True])
async def test_a_newer_act_wins_also_when_a_message_refused(
    db, monkeypatch, late_fault,
):
    """(6501, 2b.3) One message refuses the sweep. The other one gets the label
    of the older act after the member clicked again. The server must show the
    newer act there, although the older one is not whole. *late_fault*: the
    server writes the label of the sweep, and the answer is a fault."""
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    entered, release = asyncio.Event(), asyncio.Event()
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.refuse_pmids = {_pmid(db, w.others[0])}
        w.server.pause = (lambda p, *_a: p == w.pmid, entered, release)
        write = w.server.set_labels

        async def then_a_fault(*a, **kw) -> None:
            w.server.set_labels = write
            await write(*a, **kw)
            raise _Answer(500)

        if late_fault:
            w.server.refuse_pmids = set()
            w.server.remote[_pmid(db, w.others[0])] = set()
            w.server.set_labels = then_a_fault
        sweep = asyncio.create_task(_sweep(w))
        try:
            await asyncio.wait_for(entered.wait(), 30)
            await w.fix("AWAITING_REPLY")
        finally:
            release.set()
        await asyncio.wait_for(sweep, 60)
    assert w.state() == ("AWAITING", {"Awaiting Reply"}, {"Awaiting Reply"})
    assert _tries(db, w.thread) == (True, 0)


async def test_the_sweep_repairs_the_app_where_the_server_is_right(
    db, monkeypatch,
):
    """(6501) The label arrived, and a late sync wrote the old one over the app.
    The sweep sends nothing, and it repairs the local row before the act
    closes."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.remote[w.pmid] = {"Needs Reply"}
        _set_labels(db, w.mail, ["FYI"])
        await _sweep(w)
    assert w.server.calls == []
    assert w.state() == _FIXED
    assert w.opinion() == (["FYI"], True)


async def test_a_message_that_cannot_be_read_keeps_the_act_open(
    db, monkeypatch,
):
    """(6501) One message of two gives a fault. The other one gets its label.
    The act stays open, because the old label can still be on the first one."""
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    other, read = _pmid(db, w.others[0]), w.server.message_labels

    async def one_fault(pmid: str):
        if pmid == other:
            raise _Answer(500)
        return await read(pmid)

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.message_labels = one_fault
        await _sweep(w)
        assert w.state() == _FIXED
        assert w.server.remote[other] == {"FYI"}
        assert w.opinion() == (["FYI"], False)
        assert _tries(db, w.thread) == (True, 1)
        w.server.message_labels = read
        _age(db, w.thread, 61)
        await _sweep(w)
    assert w.server.remote[other] == set()
    assert w.opinion() == (["FYI"], True)


async def test_a_follow_up_label_is_no_third_status(db, monkeypatch):
    """(6501) "Follow-up" names no status. When it is at the server and not in
    the app, it does not stop the sweep, and it stays there."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.remote[w.pmid].add("Follow-up")
        await _sweep(w)
    assert w.server.remote[w.pmid] == {"Needs Reply", "Follow-up"}
    assert w.opinion()[1] is True


def _newest(db, w, kind: str) -> str:
    """One more mail on top of the thread, with no label, here and there."""
    new = _mail(db, w.box, w.thread, days_ago=1, folder=kind)
    w.server._mails.append(_message(db, new))
    w.server.remote[_pmid(db, new)] = set()
    return new


@pytest.mark.parametrize("flag", ["on", "off"])
@pytest.mark.parametrize("moves", [True, False])
@pytest.mark.parametrize("newest", [
    "draft_after", "draft_before", "sent", "deleted"])
async def test_a_refused_act_stands_whatever_the_newest_row_is(
    db, monkeypatch, flag, moves, newest,
):
    """(6501, F4) The newest row of the thread is a draft, a sent mail, or it is
    gone. With EMAIL_MARK_DONE_ORGS off, the app shows the label on the draft,
    and the mail of the other person shows none. That is no choice of the
    member. The sweep replaces the old label for each act, and the act closes
    only when five full reads change nothing. *moves* is Outlook, where a full
    read comes before the sweep too."""
    for act in ("fix", "tick", "dismiss", "done", "move_back"):
        if act == "move_back" and flag == "off":
            continue  # the flag owns the move back
        async with _as_member(db, db.org_b):
            w = _fix_world(db, monkeypatch, flag=flag,
                           older=1 if newest == "deleted" else 0)
            w.server.REKEYS_MESSAGE_IDS = moves
            if newest == "draft_before":
                _newest(db, w, "drafts")
            if newest == "sent" and act == "move_back":
                _newest(db, w, "sent")  # a later one refuses the move back
            old = await _start(db, w, act)
            if newest == "draft_after" or (
                    newest == "sent" and act != "move_back"):
                _newest(db, w, "drafts" if newest == "draft_after" else "sent")
            w.server.refuse_labels = True
            run, status, label = _act(db, w, act)
            await run()
            w.server.refuse_labels = False
            if newest == "deleted":
                w.server._mails = w.server._mails[1:]
                del w.server.remote[w.pmid]
                w.server.remote[_pmid(db, w.others[0])] = {old}
                with db.admin_engine.begin() as c:
                    c.execute(text("DELETE FROM email_messages WHERE id = "
                                   "CAST(:m AS uuid)"), {"m": w.mail})
            _age(db, w.thread, 21)
            if moves:
                await w.sync()
            # The hold of a Done settles the thread in that sync already.
            held = act == "done" and flag == "on" and moves
            assert await _sweep(w) == (not held), act
            # Only the draft wore the old label, and a late read took the new
            # one off it in the app. No other mail wears an old label, so the
            # new one never arrives (a known limit). The status stands.
            shown = set() if (newest, flag, moves) == (
                "draft_before", "off", True) else {label}
            assert set().union(*w.server.remote.values()) == shown, act
            assert w.opinion()[1] is True, act
            await _stands(db, w, act)
            assert _row(db, w.box, w.thread).status == status, act
            assert set().union(*w.server.remote.values()) == shown, act


async def test_the_label_goes_to_the_received_mail_beside_a_draft(
    db, monkeypatch,
):
    """(6501, F4, F5) The draft shows the label of the act in the app, and the
    received mail wears the old one at the server. The received mail gets the
    label, here and there, and the draft gets none at the server."""
    w = _fix_world(db, monkeypatch, flag="off")
    draft = _newest(db, w, "drafts")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        assert (_labels(db, draft), w.state()[1]) == ({"Needs Reply"}, set())
        await _sweep(w)
    assert w.state() == _FIXED
    assert w.server.remote[_pmid(db, draft)] == set()


@pytest.mark.parametrize("folder", ["sent", "drafts"])
async def test_a_repair_puts_the_label_on_the_received_mail(
    db, monkeypatch, folder,
):
    """(6501, F5) A late sync wrote the old label over the app, on the received
    mail and on the newest one, a sent mail or a draft. No row shows the label
    of the act then. It belongs to the received mail, not to the newest one."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        new = _newest(db, w, folder)
        w.server.remote[_pmid(db, new)] = {"FYI"}
        for m in (w.mail, new):
            _set_labels(db, m, ["FYI"])
        await _sweep(w)
    assert w.state() == _FIXED
    assert (_labels(db, new), w.server.remote[_pmid(db, new)]) == (set(), set())


async def test_an_old_label_on_a_draft_goes_too(db, monkeypatch):
    """(6501, F4) The draft wears the old label at the server. It must go before
    the act closes, or the next read of the draft undoes the status."""
    w = _fix_world(db, monkeypatch, flag="on")
    draft = _newest(db, w, "drafts")
    w.server.remote[_pmid(db, draft)] = {"FYI"}
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        await _sweep(w)
        assert w.server.remote[_pmid(db, draft)] == set()
        assert w.opinion()[1] is True
        await _stands(db, w)
    assert w.state() == _FIXED


async def test_a_sync_during_the_sweep_keeps_the_app_right(db, monkeypatch):
    """(6501, F4) The app shows no label on the received mail. After the first
    read of the sweep, the member takes the old label off, and an Outlook sync
    reads that. No later sync reads the mail again. So the sweep must not show
    the label of the act there, and the act stays open."""
    from gateway.routes.email.automation import label_sweep

    async with _as_member(db, db.org_b):
        w = await _open_world(db, monkeypatch, flag="off", moves=True, older=0,
                              push="refused")
        _set_labels(db, w.mail, [])
        settle = label_sweep._settle_here

        async def after_a_sync(*a):
            w.server.remote[w.pmid] = set()
            await w.sync()
            return await settle(*a)

        with monkeypatch.context() as m:
            m.setattr(label_sweep, "_settle_here", after_a_sync)
            await _sweep(w)
        assert w.state() == ("NEEDS_REPLY", set(), set())
        assert w.opinion()[1] is False
        assert _tries(db, w.thread) == (True, 0)


@pytest.mark.parametrize("newer", [False, True])
async def test_the_app_shows_the_label_after_the_send(db, monkeypatch, newer):
    """(6501, F4) The app shows no label on the mail, and the server the old
    one. The app shows the label of the act right after the send, so the next
    sync learns nothing. A newer act during the send keeps its own label."""
    w = _fix_world(db, monkeypatch, flag="off")
    entered, release = asyncio.Event(), asyncio.Event()
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        _set_labels(db, w.mail, [])
        w.server.pause = (lambda *_a: True, entered, release)
        sweep = asyncio.create_task(_sweep(w))
        try:
            await asyncio.wait_for(entered.wait(), 30)
            assert _labels(db, w.mail) == set()
            if newer:
                await w.fix("AWAITING_REPLY")
        finally:
            release.set()
        await asyncio.wait_for(sweep, 60)
        stamp = _row(db, w.box, w.thread).classified_at
        assert w.state() == (
            ("AWAITING", {"Awaiting Reply"}, {"Awaiting Reply"}) if newer
            else _FIXED)
        await _stands(db, w)
    assert _row(db, w.box, w.thread).classified_at == stamp


async def test_a_choice_that_no_sync_reads_ends_with_no_warning(
    db, monkeypatch,
):
    """(6501, F6) The member set another status label, and no sync reads it. The
    sweep stops after 6 tries. That says nothing about the mailbox, so it is no
    warning."""
    import structlog

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.remote[w.pmid] = {"Awaiting Reply"}
        with structlog.testing.capture_logs() as caps:
            for _ in range(8):
                await _sweep(w)
                _age(db, w.thread, 2000)
    assert [(c["event"], c["log_level"], c["why"]) for c in caps
            if c["event"] in ("email.label_sweep_gave_up",
                              "email.label_sweep_ended")] == [
        ("email.label_sweep_ended", "info", "member")]


async def test_the_follow_up_stays_on_the_mail_that_shows_it(db, monkeypatch):
    """(6501, P3) A move back that restored "Follow-up". The app shows the
    status label on the received mail, and "Follow-up" on the Sent copy, which
    is newer. The received mail gets the status label only. The Sent copy wears
    no old label, so it gets nothing: a refusal looks like a removal there."""
    from gateway.routes.email.automation import mark_done

    w = _fix_world(db, monkeypatch, flag="on")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, key="AWAITING_REPLY")
        sent = _newest(db, w, "sent")
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_thread_status SET reason = :r "
                           "WHERE thread_id = :t"),
                      {"t": w.thread, "r": mark_done.RESTORED_FOLLOW_UP_REASON})
        for shown in (["Follow-up"], []):  # and when a sync took it off
            _set_labels(db, sent, shown)
            w.server.remote[w.pmid] = {"FYI"}
            _set_labels(db, w.mail, ["FYI"])
            with db.admin_engine.begin() as c:
                c.execute(text("UPDATE email_thread_status SET labels_tried_at "
                               "= NULL, labels_pushed_at = classified_at "
                               "WHERE thread_id = :t"), {"t": w.thread})
            await _sweep(w)
            assert w.state() == (
                "AWAITING", {"Awaiting Reply"}, {"Awaiting Reply"})
            assert _labels(db, sent) == set(shown)
            assert w.server.remote[_pmid(db, sent)] == set()


async def test_the_app_shows_the_labels_of_the_mail_itself(db, monkeypatch):
    """(6501, P3) A move back that restored "Follow-up". A late sync wrote the
    old label over each mail, and the Sent copy is the newest. The app shows on
    each mail what the server gets: "Follow-up" on the Sent copy, and the status
    label on the received mail."""
    from gateway.routes.email.automation import mark_done

    w = _fix_world(db, monkeypatch, flag="on")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, key="AWAITING_REPLY")
        sent = _newest(db, w, "sent")
        w.server.remote[_pmid(db, sent)] = {"FYI"}
        for m in (w.mail, sent):
            _set_labels(db, m, ["FYI"])
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_thread_status SET reason = :r "
                           "WHERE thread_id = :t"),
                      {"t": w.thread, "r": mark_done.RESTORED_FOLLOW_UP_REASON})
        await _sweep(w)
    assert w.state() == ("AWAITING", {"Awaiting Reply"}, {"Awaiting Reply"})
    assert (_labels(db, sent), w.server.remote[_pmid(db, sent)]) == (
        {"Follow-up"}, {"Follow-up"})


async def test_a_thread_with_only_sent_mail_gets_the_label(db, monkeypatch):
    """(6501, F5) Each mail of the thread is a sent one, and a late sync wrote
    the old label over the app. The newest mail gets the label of the act."""
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE email_messages SET folder = 'sent' "
                       "WHERE thread_id = :t"), {"t": w.thread})
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        _set_labels(db, w.mail, ["FYI"])
        await _sweep(w)
    assert w.state() == _FIXED
    assert _labels(db, w.others[0]) == set()


# ── 13. The sweep beside a rule, "Process past emails" and a stop (task 6797) ─

async def _beside_a_rule(db, monkeypatch, flag: str, *, minutes: int = 21,
                         stale: bool = True):
    """A thread whose Fix to FYI was refused, so its old mail still wears "Needs
    Reply" at the server. The rules job runs for real, and its answer is a
    reply that the member owes."""
    from gateway.routes.email.automation import replyzero, runner

    w = _fix_world(db, monkeypatch, flag=flag, stale=stale)

    async def says(*_a, **_kw):
        return "REPLY", True

    monkeypatch.setattr(replyzero, "_llm_determine_thread_status", says)
    monkeypatch.setattr(runner, "_instantiate_provider", lambda *_a, **_kw: w.server)
    _quick_jobs(monkeypatch)
    with db.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE email_rules SET from_pattern = :f WHERE account_id = "
            "CAST(:a AS uuid) AND name = 'Needs Reply'"),
            {"f": THEM, "a": w.box})
        c.execute(text("UPDATE email_messages SET rules_processed_at = now() "
                       "WHERE id = CAST(:m AS uuid)"), {"m": w.mail})
    await w.fix("REPLY")
    await _refused_fix(db, w, key="FYI", minutes=minutes)
    assert w.server.remote[w.pmid] == {"Needs Reply"}
    return w


def _comes(db, w, *, minutes: float, labels: tuple[str, ...] = ()) -> str:
    """One more mail of the thread, received and stored *minutes* ago."""
    mail = _mail(db, w.box, w.thread, days_ago=minutes / 1440)
    _stored_long_ago(db, w.thread)
    w.server.remote[_pmid(db, mail)] = set(labels)
    w.server._mails.append(_message(db, mail))
    return mail


def _taken(db, mail: str, *, minutes: float) -> None:
    """The rules took *mail*, *minutes* ago."""
    with db.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE email_messages SET rules_processed_at = now() "
            "- make_interval(mins => :n) WHERE id = CAST(:m AS uuid)"),
            {"m": mail, "n": minutes})


async def _syncs_and_sweeps(db, w) -> None:
    for _ in range(2):
        await w.sync()
    _age(db, w.thread, 21)
    await _sweep(w)
    await w.sync()


@pytest.mark.parametrize("flag", ["on", "off"])
@pytest.mark.parametrize("came", ["after_the_act", "before_the_act"])
async def test_the_sweep_leaves_the_label_that_a_rule_puts_on_now(
    db, monkeypatch, flag, came,
):
    """(6797, F4) A rule put "Needs Reply" on a mail at the server, and the app
    did not store it yet. The act replaced that label on the OLD mail. The sweep
    runs in that moment and leaves the new mail alone. The mail can be older
    than the act too, when the rules come late to it. Then nothing goes out."""
    from gateway.routes.email.automation import runner

    entered, release = asyncio.Event(), asyncio.Event()
    async with _as_member(db, db.org_b):
        w = await _beside_a_rule(db, monkeypatch, flag)
        new = _comes(db, w, minutes=1 if came == "after_the_act" else 40)
        pmid, real = _pmid(db, new), w.server.set_labels

        async def set_labels(to, add=None, remove=None) -> None:
            await real(to, add, remove)
            if to == pmid and not entered.is_set():
                entered.set()
                await release.wait()

        w.server.set_labels = set_labels
        job = asyncio.create_task(runner._run_rules_job(w.box, 50, False, ME))
        try:
            await asyncio.wait_for(entered.wait(), 30)
            assert w.server.remote[pmid] == {"Needs Reply"}
            assert _labels(db, new) == set()
            assert await _sweep(w) == 1
            assert w.server.remote[pmid] == {"Needs Reply"}
            assert w.server.remote[w.pmid] == {
                "FYI" if came == "after_the_act" else "Needs Reply"}
            assert _tries(db, w.thread) == (True, 0)
        finally:
            release.set()
        await asyncio.wait_for(job, 60)
        await _syncs_and_sweeps(db, w)
    assert _row(db, w.box, w.thread).status == "NEEDS_REPLY"
    assert _labels(db, new) == w.server.remote[pmid] == {"Needs Reply"}
    assert not w.server.remote[w.pmid] & {"FYI"}


async def test_the_sweep_leaves_a_newsletter_of_a_rule_on_a_newer_mail(
    db, monkeypatch,
):
    """(6797) The act took "Newsletter" off the thread, and the server refused.
    A rule put it on a mail that came later. It writes no status, so the act is
    still open. The sweep repairs the old mail only, and it closes the act."""
    w = _fix_world(db, monkeypatch, flag="off")
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    w.server.remote[w.pmid] = {"FYI", "Newsletter"}
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        new = _comes(db, w, minutes=2, labels=("Newsletter",))
        _set_labels(db, new, ["Newsletter"])
        _taken(db, new, minutes=1)
        assert await _sweep(w) == 1
        assert w.server.remote[w.pmid] == {"Needs Reply"}
        assert w.server.remote[_pmid(db, new)] == {"Newsletter"}
        assert _labels(db, new) == {"Newsletter"}
        assert w.opinion()[1] is True


async def test_a_new_mail_that_the_rules_never_take_stops_no_repair(
    db, monkeypatch,
):
    """(6797) Auto-run is off, and another person wrote after the act. The
    sweep repairs the old mail in its first try."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        new = _comes(db, w, minutes=2)
        assert await _sweep(w) == 1
    assert w.state() == _FIXED
    assert _labels(db, new) == w.server.remote[_pmid(db, new)] == set()
    assert w.opinion()[1] is True


@pytest.mark.parametrize("why", ["not_taken", "taken"])
async def test_the_sweep_waits_four_hours_for_the_rules(db, monkeypatch, why):
    """(6797) The mail with the old label is one that the rules can take now, or
    one that they took after the act. "Process past emails" writes the status
    long after it took the mail. The sweep sends nothing and counts no try.
    After 4 hours it repairs the mail, so no mail stops it for ever."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        if why == "taken":
            _taken(db, w.mail, minutes=1)
        else:
            with db.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE email_messages SET created_at = now() - "
                    "interval '22 minutes' WHERE id = CAST(:m AS uuid)"),
                    {"m": w.mail})
        for _ in range(3):
            assert await _sweep(w) == 1
            assert w.server.calls == []
            assert _tries(db, w.thread) == (True, 0)
            _age(db, w.thread, 70)
        _age(db, w.thread, 30)
        assert await _sweep(w) == 1
    assert w.state() == _FIXED


async def test_a_label_that_the_app_got_after_the_read_stays(db, monkeypatch):
    """(6797) The sweep reads the labels, and then a rule puts "Newsletter" on
    the mail, at the server and in the app. The rules came late to this mail, so
    it is older than the act that took "Newsletter" off. The label stays."""
    w = _fix_world(db, monkeypatch, flag="off")
    _set_labels(db, w.mail, ["FYI", "Newsletter"])

    async def rule() -> None:
        w.server.after_read = None
        w.server.remote[w.pmid] = {"Newsletter"}
        _set_labels(db, w.mail, ["Newsletter"])

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_messages SET created_at = now() - "
                           "interval '1 hour' WHERE id = CAST(:m AS uuid)"),
                      {"m": w.mail})
        w.server.remote[w.pmid] = set()
        w.server.after_read = rule
        assert await _sweep(w) == 1
    assert w.state()[1:] == ({"Newsletter"}, {"Newsletter"})
    assert _tries(db, w.thread) == (True, 0)


@pytest.mark.parametrize("why", ["taken_before_the_act", "archived", "moved",
                                 "clock"])
async def test_the_sweep_does_not_wait_for_a_mail_with_no_rule_in_work(
    db, monkeypatch, why,
):
    """(6797) No rule can have this mail in work, so the first try repairs it:
    the rules took it before the act, it is not in the inbox, Outlook stored it
    again after a move (its ``received_at`` is older than the act), or the
    clock of the mail server is ahead of ours."""
    w = _fix_world(db, monkeypatch, flag="off")
    sets = {"taken_before_the_act": "rules_processed_at = now() - interval '2 hours'",
            "archived": "folder = 'archive', created_at = now() - interval '1 hour'",
            "moved": "folder = 'archive', created_at = now()",
            "clock": "received_at = now()"}[why]
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        with db.admin_engine.begin() as c:
            c.execute(text(f"UPDATE email_messages SET {sets} "
                           "WHERE id = CAST(:m AS uuid)"), {"m": w.mail})
        assert await _sweep(w) == 1
    assert w.server.remote[w.pmid] == {"Needs Reply"}
    assert w.opinion()[1] is True


@pytest.mark.parametrize("flag", ["on", "off"])
@pytest.mark.parametrize("ends", ["in_time", "too_late"])
async def test_the_sweep_waits_for_a_writer_that_sends_before_its_commit(
    db, monkeypatch, flag, ends,
):
    """(6797, F1b) "Process past emails" sends its labels and then commits. The
    send of the sweep lands between the two. The sweep waits for the rows, sees
    the new status, and shows it at the server. When the rows stay busy for too
    long, the act stays open and does not count as whole."""
    from gateway.routes.email.automation import label_sweep, replyzero, runner

    at_send, send, sent, commit, looked = (asyncio.Event() for _ in range(5))
    async with _as_member(db, db.org_b):
        w = await _beside_a_rule(db, monkeypatch, flag)
        new = _comes(db, w, minutes=1, labels=("Needs Reply",))
        _set_labels(db, new, ["Needs Reply"])
        _taken(db, new, minutes=0)
        real = replyzero.project_and_reconcile
        hold = getattr(label_sweep, "_hold", None)

        async def project(*a, **kw):
            got = await real(*a, **kw)
            sent.set()
            await commit.wait()
            return got

        looks = []

        async def held(*a):
            looks.append(await hold(*a))
            if looks.count(False) == 2:  # it came back, so it waits
                looked.set()
            return looks[-1]

        monkeypatch.setattr(replyzero, "project_and_reconcile", project)
        monkeypatch.setattr(label_sweep, "_hold", held, raising=False)
        w.server.pause = (lambda _p, add, _r: "FYI" in add, at_send, send)
        sweep = asyncio.create_task(_sweep(w))
        await asyncio.wait_for(at_send.wait(), 30)
        rule = [{"rule": {"system_type": "REPLY", "name": "Needs Reply"},
                 "reason": "ai"}]
        job = asyncio.create_task(runner._project_thread_status_for_backfill(
            w.server, w.box, {w.thread: (_message(db, new), rule)}))
        try:
            await asyncio.wait_for(sent.wait(), 30)
            send.set()
            busy = asyncio.create_task(looked.wait())
            await asyncio.wait({sweep, busy}, timeout=60,
                               return_when=asyncio.FIRST_COMPLETED)
            busy.cancel()
            if ends == "too_late":
                await asyncio.wait_for(sweep, 60)
                assert w.opinion() == (["Needs Reply"], False)
                assert _tries(db, w.thread) == (True, 0)
        finally:
            send.set()
            commit.set()
        await asyncio.wait_for(job, 60)
        await asyncio.wait_for(sweep, 60)
        assert _row(db, w.box, w.thread).status == "NEEDS_REPLY"
        if ends == "in_time":
            assert w.server.remote[w.pmid] == set()
            await _syncs_and_sweeps(db, w)
            assert _row(db, w.box, w.thread).status == "NEEDS_REPLY"
            assert w.server.remote[w.pmid] == set()
            assert w.server.remote[_pmid(db, new)] == {"Needs Reply"}


@pytest.mark.parametrize("status", [401, 429])
@pytest.mark.parametrize("writer", ["rule", "act"])
async def test_a_stop_in_the_sends_leaves_no_label_beside_a_newer_status(
    db, monkeypatch, status, writer,
):
    """(6797, F5) The sweep sends to one of two mails. Then a rule or the member
    writes a newer status, and the mail server refuses the mailbox. The label
    of the old act stays on that mail. The next sync learns nothing from it, and
    a later sweep takes it off."""
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    other = _pmid(db, w.others[0])
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    real, landed = w.server.set_labels, []

    async def set_labels(pmid, add=None, remove=None) -> None:
        await real(pmid, add, remove)
        landed.append(pmid)
        w.server.set_labels = real
        if writer == "rule":
            await _write_automated(db, w, "AWAITING")
            for mail in (w.mail, *w.others):
                _set_labels(db, mail, [])
            _set_labels(db, w.mail, ["Awaiting Reply"])
            # The label step of the job knew nothing of the send of the sweep.
            await real(w.pmid, ["Awaiting Reply"], ["FYI"])
        else:
            w.server.refuse_labels = True
            await w.fix("AWAITING_REPLY")
            w.server.refuse_labels = False
        w.server.read_fault = _Answer(status)

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.set_labels = set_labels
        assert await _sweep(w) == 1
        assert len(landed) == 1
        labels, whole = w.opinion()
        w.server.read_fault = None
        await w.sync()
        assert w.state()[0] == "AWAITING"
        _age(db, w.thread, 21)
        assert await _sweep(w) == 1
        for _ in range(2):
            await w.sync()
    assert w.state() == ("AWAITING", {"Awaiting Reply"}, {"Awaiting Reply"})
    assert not w.server.remote[other] & _CONVERSATION
    assert w.opinion()[1] is True
    # The list keeps the cleanup label for the verdict of a sync (6905). Under the
    # status of a rule no repair takes it off a mail.
    assert set(labels) == {"FYI", "Needs Reply", "Newsletter"}
    assert whole is False


async def test_a_stop_after_one_of_two_mails_keeps_the_act_open(db, monkeypatch):
    """(6797, F5) The mailbox refuses in the middle, and no newer status came.
    The other mail still wears the old label, so the act does not count as
    whole, and the next try repairs that mail."""
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    real = w.server.set_labels

    async def once(pmid, add=None, remove=None) -> None:
        await real(pmid, add, remove)
        w.server.read_fault = _Answer(429)

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.set_labels = once
        assert await _sweep(w) == 1
        assert len(w.server.calls) == 1
        assert w.opinion() == (["FYI"], False)
        assert _tries(db, w.thread) == (True, 0)
        w.server.set_labels, w.server.read_fault = real, None
        _age(db, w.thread, 16)
        assert await _sweep(w) == 1
    assert w.server.remote[w.pmid] == {"Needs Reply"}
    assert w.server.remote[_pmid(db, w.others[0])] == set()
    assert w.opinion()[1] is True


@pytest.mark.parametrize("stops", [False, True])
async def test_an_act_does_not_close_while_a_writer_holds_a_message(
    db, monkeypatch, stops,
):
    """(6797, F1b) A writer took a message row during the send, and it did not
    write the status yet. Its labels can be on their way, so the act stays open
    and the sweep looks at the thread again later. When the mailbox stops too,
    the sweep takes no other thread."""
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    _more_open_acts(db, w, 1)
    real, entered, release = w.server.set_labels, asyncio.Event(), asyncio.Event()

    async def first(pmid, add=None, remove=None) -> None:
        w.server.set_labels = real
        entered.set()
        await release.wait()
        await real(pmid, add, remove)
        if stops:
            w.server.read_fault = _Answer(429)

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, minutes=4500)  # the oldest act goes first
        w.server.set_labels = first
        sweep = asyncio.create_task(_sweep(w))
        await asyncio.wait_for(entered.wait(), 30)
        with db.admin_engine.connect() as c:
            tx = c.begin()
            c.execute(text("SELECT 1 FROM email_messages WHERE id = "
                           "CAST(:m AS uuid) FOR UPDATE"), {"m": w.mail})
            release.set()
            assert await _ends_while_locked(sweep, tx, 60) == (1 if stops else 2)
        assert w.opinion() == (["FYI"], False)
        assert _tries(db, w.thread) == (True, 0)
        w.server.read_fault = None
        _age(db, w.thread, 16)
        await _sweep(w)
    assert w.state() == _FIXED
    assert w.opinion()[1] is True


@pytest.mark.parametrize("status,shows,want", [
    ("AWAITING", [], ["FYI", "Needs Reply"]),
    ("FYI", [], ["Needs Reply"]),  # the label of the status is right
    ("AWAITING", ["Needs Reply"], ["FYI"]),  # the app shows it: no difference
    ("FYI", ["Needs Reply"], None),  # nothing is left, so nothing opens
])
async def test_the_list_of_a_status_that_opens_again(
    db, monkeypatch, status, shows, want,
):
    """(6797, F5) The list holds the status labels of the old act. It never holds
    the label of the status now, a label that the app still shows, "Follow-up"
    or a cleanup label. With an empty list the status stays closed."""
    import structlog
    from gateway.routes.email.automation import replyzero, stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    _set_labels(db, w.mail, ["FYI", "Follow-up", "Newsletter"])
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        async with _session(db) as s:
            act = await stale_labels._act_of(s, w.box, w.thread)
        assert set(act.labels_before) == {"FYI", "Follow-up", "Newsletter"}
        async with _session(db) as s:  # the learner: its write ends the act
            await replyzero._upsert_thread_status(
                s, w.box, w.thread, status, w.mail, NOW, "ai", keep_held=True)
        _set_labels(db, w.mail, shows)
        await stale_labels.open_again(w.box, act)
        assert w.opinion() == (want, False)
        with db.admin_engine.begin() as c:
            c.execute(text("DELETE FROM email_thread_status "
                           "WHERE thread_id = :t"), {"t": w.thread})
        with structlog.testing.capture_logs() as logs:
            await stale_labels.open_again(w.box, act)  # the thread is gone
    assert _row(db, w.box, w.thread) is None
    assert logs == []


@pytest.mark.parametrize("answer,ends", [(401, "stopped"), (429, "stopped"),
                                         (500, "newer"), (None, "newer")])
@pytest.mark.parametrize("writer", ["rule", "act"])
async def test_a_refusal_after_the_last_send_leaves_no_old_label(
    db, monkeypatch, answer, ends, writer,
):
    """(6797, R1) The thread has one mail. A newer status comes during its send,
    and the mail server refuses the call that shows that status. A 401 or a 429
    stops the sweep of the mailbox. The next sync learns nothing from the label
    of the old act, and a later sweep takes it off."""
    import structlog

    w = _fix_world(db, monkeypatch, flag="off")
    _more_open_acts(db, w, 1)
    real = w.server.set_labels

    async def refuses(*_a, **_kw) -> None:
        raise _Answer(answer)

    async def first(pmid, add=None, remove=None) -> None:
        w.server.set_labels = real
        if writer == "rule":
            await _write_automated(db, w, "AWAITING")
            _set_labels(db, w.mail, ["Awaiting Reply"])
            await real(pmid, ["Awaiting Reply"], ["Needs Reply"])
        else:
            await w.fix("AWAITING_REPLY")
        await real(pmid, add, remove)  # the send of the sweep lands last
        if answer:
            w.server.set_labels = refuses

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, minutes=4500)  # the oldest act goes first
        w.server.set_labels = first
        with structlog.testing.capture_logs() as logs:
            assert await _sweep(w) == (1 if ends == "stopped" else 2)
        assert ("email.label_sweep_stopped" in [c["event"] for c in logs]) is (
            ends == "stopped")
        assert w.opinion()[1] is (answer is None)
        assert ("Needs Reply" in w.server.remote[w.pmid]) is (answer is not None)
        w.server.set_labels = real
        await w.sync()
        assert w.state()[0] == "AWAITING"
        _age(db, w.thread, 21)
        await _sweep(w)
        await w.sync()
    assert w.state() == ("AWAITING", {"Awaiting Reply"}, {"Awaiting Reply"})
    assert w.opinion()[1] is True


@pytest.mark.parametrize("held", ["for_long", "for_a_moment"])
async def test_a_busy_status_row_does_not_hide_a_stop(db, monkeypatch, held):
    """(6797, R4) The newer status is there, and another writer holds its row.
    Each try waits 2 s, and there are four. When the row stays busy, the log
    names it, and the sweep still reports the stop of the mailbox."""
    import structlog
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off", older=1)
    real, tries = w.server.set_labels, []
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        with db.admin_engine.connect() as c:
            async def first(pmid, add=None, remove=None) -> None:
                await real(pmid, add, remove)
                await _write_automated(db, w, "AWAITING")
                for mail in (w.mail, *w.others):
                    _set_labels(db, mail, [])
                c.begin()
                c.execute(text("SELECT 1 FROM email_thread_status WHERE "
                               "thread_id = :t FOR UPDATE"), {"t": w.thread})
                w.server.read_fault = _Answer(401)

            session = stale_labels._tenant_session

            @asynccontextmanager
            async def counted():
                tries.append(1)
                if held == "for_a_moment" and len(tries) == 2:
                    c.rollback()
                async with session() as s:
                    yield s

            w.server.set_labels = first
            monkeypatch.setattr(stale_labels, "_tenant_session", counted)
            with structlog.testing.capture_logs() as logs:
                tx = SimpleNamespace(rollback=c.rollback)
                assert await _ends_while_locked(_sweep(w), tx, 60) == 1
    names = [x["event"] for x in logs]
    assert "email.label_sweep_stopped" in names
    assert "email.label_sweep_failed" not in names
    assert ("email.stale_label_not_opened" in names) is (held == "for_long")
    assert len(tries) == (4 if held == "for_long" else 2)
    assert w.opinion() == (
        ["FYI"] if held == "for_long" else ["FYI", "Needs Reply"], False)


async def test_the_end_of_the_push_is_the_end_of_the_sends(db, monkeypatch):
    """(6797, R3) The look waits for a busy row. What the member does in that
    time comes after the push, so a sync that starts then is a new one."""
    from gateway.routes.email.automation import label_sweep

    w = _fix_world(db, monkeypatch, flag="off")
    entered, release = asyncio.Event(), asyncio.Event()
    hold, later = label_sweep._hold, []
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        with db.admin_engine.connect() as c:
            async def held(*a):
                free = await hold(*a)
                if not free and not later:
                    c.rollback()
                    with db.admin_engine.connect() as clock:
                        later.append(clock.execute(
                            text("SELECT clock_timestamp()")).scalar_one())
                return free

            w.server.pause = (lambda *_a: True, entered, release)
            monkeypatch.setattr(label_sweep, "_hold", held)
            sweep = asyncio.create_task(_sweep(w))
            await asyncio.wait_for(entered.wait(), 30)
            c.begin()
            c.execute(text("SELECT 1 FROM email_messages WHERE id = "
                           "CAST(:m AS uuid) FOR UPDATE"), {"m": w.mail})
            release.set()
            assert await asyncio.wait_for(sweep, 60) == 1
    assert w.opinion()[1] is True
    with db.admin_engine.connect() as c:
        pushed = c.execute(text("SELECT labels_pushed_at FROM email_thread_status "
                                "WHERE thread_id = :t"), {"t": w.thread}).scalar()
    assert pushed < later[0]


@pytest.mark.parametrize("server", ["gmail", "outlook"])
@pytest.mark.parametrize("flag", ["on", "off"])
@pytest.mark.parametrize("first", ["sync", "sweep"])
async def test_a_label_by_hand_on_a_newer_mail_wins(
    db, monkeypatch, first, flag, server,
):
    """(6797, R2) The act replaced "Needs Reply" on the old mail, and the server
    refused. Then a mail came, and the member put "Needs Reply" on it in the mail
    client. That is a new choice: the act replaced no label on that mail. The
    status follows it, and the app and the server agree on each mail."""
    w = _fix_world(db, monkeypatch, flag=flag)
    async with _as_member(db, db.org_b):
        await w.fix("REPLY")
        await _refused_fix(db, w, key="FYI")
        new = _comes(db, w, minutes=2)
        pmid = _pmid(db, new)
        if server == "outlook":  # a sync reads only what changed
            w.server.told = {p: set(labs) for p, labs in w.server.remote.items()}
        w.server.remote[pmid] = {"Needs Reply"}
        if first == "sweep":
            assert await _sweep(w) == 1
            assert w.state() == ("FYI", {"FYI"}, {"FYI"})
            assert w.server.remote[pmid] == {"Needs Reply"}
        await w.sync()
        assert _row(db, w.box, w.thread).status == "NEEDS_REPLY"
        assert _labels(db, new) == w.server.remote[pmid] == {"Needs Reply"}
        await _syncs_and_sweeps(db, w)
    assert _row(db, w.box, w.thread).status == "NEEDS_REPLY"
    assert _labels(db, new) == w.server.remote[pmid] == {"Needs Reply"}
    assert _labels(db, w.mail) == w.server.remote[w.pmid]


@pytest.mark.parametrize("flag", ["on", "off"])
@pytest.mark.parametrize("act", ["done", "tick"])
@pytest.mark.parametrize("mails", [1, 2])
async def test_a_rule_that_keeps_a_done_does_not_move_the_act(
    db, monkeypatch, flag, act, mails,
):
    """(6797, V1) The member closed the thread, and the server refused. The real
    rules job takes one or two mails that came later, puts "Newsletter" on them
    and keeps the Done. The act keeps its time, so the sweep repairs the old mail
    and leaves the label of the rule."""
    from gateway.routes.email.automation import runner

    w = _fix_world(db, monkeypatch, flag=flag, rules=False)
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    monkeypatch.setattr(runner, "_instantiate_provider", lambda *_a, **_kw: w.server)
    _quick_jobs(monkeypatch)
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE email_rules SET from_pattern = :f WHERE "
                       "account_id = CAST(:a AS uuid)"), {"f": THEM, "a": w.box})
        c.execute(text("UPDATE email_messages SET rules_processed_at = "
                       "received_at WHERE thread_id = :t"), {"t": w.thread})
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    w.server.remote[w.pmid] = {"FYI", "Newsletter"}
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await _act(db, w, act)[0]()
        w.server.refuse_labels = False
        new = []
        for _ in range(mails):
            _age(db, w.thread, 25)
            new.append(_comes(db, w, minutes=0.01))
            await runner._run_rules_job(w.box, 50, False, ME)
        assert _row(db, w.box, w.thread).status == "DONE"
        assert w.opinion() == (["FYI", "Newsletter"], False)
        _age(db, w.thread, 21)
        assert await _sweep(w) == 1
        for mail in new:
            assert "Newsletter" in w.server.remote[_pmid(db, mail)]
            assert "Newsletter" in _labels(db, mail)
        assert not w.server.remote[w.pmid] & {"FYI", "Newsletter"}
        assert w.opinion()[1] is True


@pytest.mark.parametrize("then", ["rules", "past", "move_back", "newer_mail"])
@pytest.mark.parametrize("stale", [True, False])
async def test_a_second_done_counts_the_mail_that_a_kept_done_read(
    db, monkeypatch, stale, then,
):
    """(6797, round 2) The server refused the first Done, and M2 of another
    person came. Auto-run is off, so the backfill writes FYI and keeps the Done.
    The member marks the thread done again and saw M2. So no later run on M2
    opens the thread, and a move back works. A mail that came after the backfill
    still waits for the rules, and it opens the thread (D8)."""
    from gateway.routes.email.automation import replyzero, runner

    async def fyi(*_a, **_kw):
        return "FYI", True

    async def nothing_new(*_a, **_kw) -> None:
        return None

    monkeypatch.setattr(runner, "_download_past_range", nothing_new)
    async with _as_member(db, db.org_b):
        w = await _beside_a_rule(db, monkeypatch, "on", stale=stale)
        says = replyzero._llm_determine_thread_status
        with db.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO email_assistant_settings (account_id, auto_run, "
                "organization_id) VALUES (CAST(:a AS uuid), false, "
                "CAST(:o AS uuid))"), {"a": w.box, "o": db.org_b})
            # The backfill takes no mail that is older than the rules.
            c.execute(text("UPDATE email_rules SET created_at = now() - "
                           "interval '9 days' WHERE account_id = "
                           "CAST(:a AS uuid)"), {"a": w.box})
        w.server.refuse_labels = True
        await _resolve(db, w.box, w.thread)
        w.server.refuse_labels = False
        _age(db, w.thread, 25)
        _comes(db, w, minutes=5)
        monkeypatch.setattr(replyzero, "_llm_determine_thread_status", fyi)
        await replyzero._maybe_classify_threads(w.box)
        row = _row(db, w.box, w.thread)
        assert row.status == "DONE"
        assert row.reason != "Marked done by you", "the backfill wrote the row"
        if then == "newer_mail":
            with db.admin_engine.begin() as c:
                c.execute(text("UPDATE email_thread_status SET classified_at = "
                               "classified_at - interval '3 minutes', "
                               "labels_pushed_at = labels_pushed_at - "
                               "interval '3 minutes' WHERE thread_id = :t"),
                          {"t": w.thread})
            _comes(db, w, minutes=0.5)
        await _resolve(db, w.box, w.thread)
        if then == "move_back":
            got, _ = await _resolve(
                db, w.box, w.thread, done=False, restore={"status": "FYI"})
            assert got["ok"]
            assert _row(db, w.box, w.thread).status == "FYI"
            return
        monkeypatch.setattr(replyzero, "_llm_determine_thread_status", says)
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_assistant_settings SET auto_run = true "
                           "WHERE account_id = CAST(:a AS uuid)"), {"a": w.box})
        if then == "past":
            await runner._process_past_emails_job(
                w.box, NOW - timedelta(days=1), None, 50, False, ME)
            with db.admin_engine.connect() as c:
                assert c.execute(text(
                    "SELECT bool_and(rules_processed_at IS NOT NULL) FROM "
                    "email_messages WHERE thread_id = :t"),
                    {"t": w.thread}).scalar(), "the job took each mail"
        else:
            await runner._run_rules_job(w.box, 50, False, ME)
    row = _row(db, w.box, w.thread)
    assert row.status == ("NEEDS_REPLY" if then == "newer_mail" else "DONE")


@pytest.mark.parametrize("last", ["the_act", "after_a_whole_act", "opens_again",
                                  "a_guess"])
async def test_a_mail_that_no_write_read_still_waits(db, monkeypatch, last):
    """(6797, round 2) No later write kept the time here, so ``classified_at`` is
    the time of the last write. A mail came after it. Then the rules took the
    older mail and wrote no status. The next Done does not count the new mail,
    so its own classification decides (D8), as it does with the flag off."""
    from gateway.routes.email.automation import replyzero

    w = _fix_world(db, monkeypatch, flag="on")
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = last in ("the_act", "a_guess")
        await _act(db, w, "tick")[0]()
        w.server.refuse_labels = False
        if last == "after_a_whole_act":
            await _write_automated(db, w, "FYI")
        elif last == "a_guess":
            async with _session(db) as s:
                await replyzero._upsert_thread_status(
                    s, w.box, w.thread, "FYI", w.mail, NOW, "ai · auto",
                    preserve_done=True)
        elif last == "opens_again":
            await w.fix("REPLY")
            await _write_automated(db, w, "AWAITING")
            with db.admin_engine.begin() as c:
                c.execute(text("UPDATE email_thread_status SET labels_pushed_at "
                               "= classified_at, labels_before = '{FYI}' "
                               "WHERE thread_id = :t"), {"t": w.thread})
        assert w.opinion()[1] is False
        _age(db, w.thread, 25)
        new = _comes(db, w, minutes=5)
        _taken(db, w.mail, minutes=0)
        await _resolve(db, w.box, w.thread)
    with db.admin_engine.connect() as c:
        anchor, came = c.execute(text(
            "SELECT s.last_message_at, m.received_at FROM email_thread_status s, "
            "email_messages m WHERE s.thread_id = :t AND m.id = CAST(:m AS uuid)"),
            {"t": w.thread, "m": new}).one()
    assert anchor < came


_KEEPS = ("nobody", "rules", "backfill", "guess", "member", "learner")
_ENDS = ("open", "own_push_first", "own_push_late", "late_converge", "sweep")


@pytest.mark.parametrize("stale,ends,writer", [
    *[(True, e, k) for e in _ENDS for k in _KEEPS],
    *[(False, "open", k) for k in _KEEPS]])
async def test_the_next_done_counts_what_the_last_write_read(
    db, monkeypatch, stale, ends, writer,
):
    """(6797, rounds 3 and 4) Each state of the act against each last write. M2
    comes after the act, and *writer* writes the status after that. The act stays
    open, or it ends whole before or after the write (*ends*). Then M3 comes.

    - The sweep leaves M2 out while that act is open. M2 is older than a second
      act of the member.
    - The next Mark done counts M2, unless nobody wrote. It never counts M3. The
      cases with the flag off show that this is the rule of before."""
    from gateway.routes.email.automation import (
        mark_done,
        replyzero,
        runner,
        stale_labels,
    )
    from gateway.routes.tasks import email_link

    async def says(*_a, **_kw):
        return "FYI", writer != "guess"

    async with _as_member(db, db.org_b):
        w = await _beside_a_rule(db, monkeypatch, "on", stale=stale)
        monkeypatch.setattr(replyzero, "_llm_determine_thread_status", says)
        with db.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO email_assistant_settings (account_id, auto_run, "
                "organization_id) VALUES (CAST(:a AS uuid), :on, "
                "CAST(:o AS uuid))"),
                {"a": w.box, "o": db.org_b, "on": writer == "rules"})
            c.execute(text("UPDATE email_rules SET created_at = now() - "
                           "interval '9 days' WHERE account_id = "
                           "CAST(:a AS uuid)"), {"a": w.box})
        # The setup leaves its Fix open. No label job can close an act after that.
        await mark_done.converge(w.server, w.box, w.thread)
        async with _session(db) as s:
            marked = await email_link.propagate_task_done_to_thread(
                s, SimpleNamespace(id=uuid.uuid4(), origin={
                    "kind": "email", "account_id": w.box,
                    "thread_id": w.thread}), closer_email=ME)
        assert marked is not None
        w.server.refuse_labels = ends not in ("own_push_first", "own_push_late")
        if ends != "own_push_late":
            await replyzero.settle_closed_task(*marked)
        w.server.refuse_labels = False
        assert w.opinion()[1] is (stale and ends == "own_push_first")

        _age(db, w.thread, 60)
        m2 = _comes(db, w, minutes=5)
        if writer == "rules":
            await runner._run_rules_job(w.box, 50, False, ME)
        elif writer == "backfill":
            await replyzero._maybe_classify_threads(w.box)
        elif writer == "guess":  # no job calls this now, but old rows exist
            async with _session(db) as s:
                assert await replyzero.recompute_thread_status(
                    s, w.box, w.thread, trigger="backfill")
        elif writer == "member":
            w.server.refuse_labels = ends != "own_push_first"
            await _resolve(db, w.box, w.thread)
            w.server.refuse_labels = False
        elif writer == "learner":
            got = await replyzero.apply_thread_status_correction(
                w.box, w.thread, "DONE", automated=True)
            assert got["ok"], got
        row = _row(db, w.box, w.thread)
        assert row.status == "DONE"
        assert row.reason.endswith("· auto") is (writer == "guess"), row.reason
        assert (row.reason in mark_done.STATUS_REASONS_WITH_LABELS) is (
            writer in ("nobody", "member", "learner")), row.reason

        if ends == "own_push_late":
            hour = timedelta(minutes=60)
            await replyzero.settle_closed_task(*marked[:2], *(
                at and at - hour for at in marked[2:]))
        elif ends == "late_converge":
            await mark_done.converge(w.server, w.box, w.thread)
        _age(db, w.thread, 30)
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_messages SET received_at = received_at "
                           "- interval '30 minutes' WHERE thread_id = :t"),
                      {"t": w.thread})
        async with _session(db) as s:
            act = await stale_labels._act_of(s, w.box, w.thread)
            out = {str(m.id): m.after_act for m in await stale_labels.rows_of(
                s, w.box, w.thread, act)}
        assert out[w.mail] is False
        if act.open:
            assert out[m2] is (writer != "member")
        else:  # a kept Done after a whole act is no act, and the sweep takes none
            assert (not stale or writer == "learner"
                    or ends in _ENDS[1:4]), "the act is open"
        if ends == "sweep":
            await _sweep(w)
        if stale and writer in ("rules", "backfill", "guess"):
            # The late push of the act does not know the later write (main).
            assert w.opinion()[1] is (ends in ("late_converge", "sweep"))
        if not stale:
            with db.admin_engine.connect() as c:
                assert c.execute(text(
                    "SELECT labels_act_at IS NULL FROM email_thread_status "
                    "WHERE thread_id = :t"), {"t": w.thread}).scalar()
        _comes(db, w, minutes=1)
        await _resolve(db, w.box, w.thread)
    with db.admin_engine.connect() as c:
        anchor, came = c.execute(text(
            "SELECT s.last_message_at, m.received_at FROM email_thread_status s, "
            "email_messages m WHERE s.thread_id = :t AND m.id = CAST(:m AS uuid)"),
            {"t": w.thread, "m": m2}).one()
    assert (anchor == came) if writer != "nobody" else (anchor < came)


@pytest.mark.parametrize("stale", [True, False])
@pytest.mark.parametrize("then", ["rule_by_hand", "moved", "future"])
async def test_a_kept_done_and_what_comes_to_its_message(
    db, monkeypatch, stale, then,
):
    """(6797, round 4) The backfill read M2 and kept the Done, and M3 came. Then
    the member runs a rule on M2 by hand, or M2 moves in Outlook, or M2 has a
    date in the future. The next Done counts M2 and never M3, as it does with
    the flag off. With a date in the future, M2 is the newest mail for ever."""
    from gateway.routes.email.automation import replyzero, runner

    async def fyi(*_a, **_kw):
        return "FYI", True

    async with _as_member(db, db.org_b):
        w = await _beside_a_rule(db, monkeypatch, "on", stale=stale)
        monkeypatch.setattr(replyzero, "_llm_determine_thread_status", fyi)
        with db.admin_engine.begin() as c:
            c.execute(text(
                "INSERT INTO email_assistant_settings (account_id, auto_run, "
                "organization_id) VALUES (CAST(:a AS uuid), false, "
                "CAST(:o AS uuid))"), {"a": w.box, "o": db.org_b})
            c.execute(text("UPDATE email_rules SET created_at = now() - "
                           "interval '9 days' WHERE account_id = "
                           "CAST(:a AS uuid)"), {"a": w.box})
        w.server.refuse_labels = True
        await _resolve(db, w.box, w.thread)
        w.server.refuse_labels = False
        _age(db, w.thread, 60)
        m2 = _comes(db, w, minutes=5)
        if then == "future":
            with db.admin_engine.begin() as c:
                c.execute(text("UPDATE email_messages SET received_at = now() + "
                               "interval '1 day' WHERE id = CAST(:m AS uuid)"),
                          {"m": m2})
        await replyzero._maybe_classify_threads(w.box)
        assert _row(db, w.box, w.thread).mid == m2
        _age(db, w.thread, 30)
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_messages SET received_at = received_at "
                           "- interval '30 minutes' WHERE thread_id = :t"),
                      {"t": w.thread})
            came = c.execute(text("SELECT received_at FROM email_messages "
                                  "WHERE id = CAST(:m AS uuid)"),
                             {"m": m2}).scalar()
        _comes(db, w, minutes=1)
        with db.admin_engine.begin() as c:  # _comes sets it to received_at
            c.execute(text("UPDATE email_messages SET created_at = now() - "
                           "interval '35 minutes' WHERE id = CAST(:m AS uuid)"),
                      {"m": m2})
        if then == "rule_by_hand":
            stamp = _row(db, w.box, w.thread).classified_at
            _rule(db, w.box, "Newsletter", "Newsletter", None)
            with db.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE email_rules SET from_pattern = CASE name WHEN "
                    "'Newsletter' THEN :f END WHERE account_id = "
                    "CAST(:a AS uuid)"), {"f": THEM, "a": w.box})
            got = await runner.run_rules_on_message(
                runner.RuleRunMessageRequest(
                    account_id=w.box, message_id=m2, is_test=False),
                user=_user(db.org_b, "feature:email"))
            assert got["matched"], got
            with db.admin_engine.connect() as c:
                assert c.execute(text(
                    "SELECT rules_processed_at FROM email_messages "
                    "WHERE id = CAST(:m AS uuid)"), {"m": m2}).scalar()
            assert _row(db, w.box, w.thread).classified_at == stamp
        elif then == "moved":
            with db.admin_engine.begin() as c:
                c.execute(text("UPDATE email_messages SET id = "
                               "gen_random_uuid(), created_at = now() "
                               "WHERE id = CAST(:m AS uuid)"), {"m": m2})
        await _resolve(db, w.box, w.thread)
    assert _row(db, w.box, w.thread).last_message_at == came


@pytest.mark.parametrize("old", ["Reply", "To Reply"])
async def test_the_learner_takes_an_old_name_off_too(db, monkeypatch, old):
    """(6797, round 3) The mail server shows "Needs Reply" under its old name on
    the mail that refused. A sync stores both as "Needs Reply", so a later read
    of that name would teach it."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await w.fix("REPLY")
        w.server.remote[w.pmid] = {old}
        await _refused_fix(db, w, key="FYI")
        new = _comes(db, w, minutes=2)
        w.server.remote[_pmid(db, new)] = {"Awaiting Reply"}
        w.server.told = {w.pmid: {old}}  # the sync reads the new mail only
        await w.sync()
    assert _row(db, w.box, w.thread).status == "AWAITING"
    assert w.server.remote[w.pmid] == set()


async def test_the_time_of_the_last_write_of_a_kept_done(db, monkeypatch):
    """(6797, round 2) A rules run can keep the Done for an OLDER mail, while a
    newer one waits. The run stamps the older mail in its own transaction, and
    that stamp is the time of the write. A mail from before it counts as seen
    by the next Done, as it does with the flag off."""
    w = _fix_world(db, monkeypatch, flag="on")
    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await _resolve(db, w.box, w.thread)
        w.server.refuse_labels = False
        _age(db, w.thread, 25)
        new = _comes(db, w, minutes=5)
        await _write_automated(db, w, "FYI")  # it names the older mail
        _taken(db, w.mail, minutes=0)
        await _resolve(db, w.box, w.thread)
    with db.admin_engine.connect() as c:
        anchor, came = c.execute(text(
            "SELECT s.last_message_at, m.received_at FROM email_thread_status s, "
            "email_messages m WHERE s.thread_id = :t AND m.id = CAST(:m AS uuid)"),
            {"t": w.thread, "m": new}).one()
    assert anchor == came


@pytest.mark.parametrize("order", ["a_then_b", "b_only", "two_acts"])
async def test_the_learner_leaves_a_later_choice_on_a_newer_mail(
    db, monkeypatch, order,
):
    """(6797, round 2) An act is open. The member labels the new mail A, and a
    sync reads that. Before the learner sends its labels, the member labels the
    new mail B. The learner repairs the old mail only, so the next sync reads
    the later choice of the member. After two quick acts, the later choice can
    be a replaced label too."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await w.fix("REPLY")
        await _refused_fix(db, w, key="FYI")
        a, b = _comes(db, w, minutes=3), _comes(db, w, minutes=2)
        first = b if order == "b_only" else a
        if order == "two_acts":
            with db.admin_engine.begin() as c:
                c.execute(text("UPDATE email_thread_status SET labels_before = "
                               "'{Awaiting Reply,Needs Reply}' "
                               "WHERE thread_id = :t"), {"t": w.thread})
        w.server.remote[_pmid(db, first)] = {"Needs Reply"}
        real = w.server.set_labels

        async def later(pmid, add=None, remove=None) -> None:
            w.server.set_labels = real
            w.server.remote[_pmid(db, b)] = {"Awaiting Reply"}
            await real(pmid, add, remove)

        w.server.set_labels = later
        await w.sync()
        assert w.server.set_labels is real
        assert w.server.remote[w.pmid] == set()
        assert "Awaiting Reply" in w.server.remote[_pmid(db, b)]
        await w.sync()
    assert _row(db, w.box, w.thread).status == "AWAITING"


@pytest.mark.parametrize("whole", [True, False])
async def test_the_learner_repairs_only_after_an_open_act(
    db, monkeypatch, whole,
):
    """(6797, round 2) The act ended whole, so no old label can stay at the
    server. The learner then sends what it changed and nothing more."""
    from gateway.routes.email.automation import mark_done

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await (w.fix() if whole else _refused_fix(db, w))
        new = _comes(db, w, minutes=1)
        w.server.remote[_pmid(db, new)] = {"Awaiting Reply"}
        calls, real = [], mark_done.converge

        async def counted(*a, **kw):
            calls.append(kw.get("only"))
            return await real(*a, **kw)

        monkeypatch.setattr(mark_done, "converge", counted)
        await w.sync()
    assert _row(db, w.box, w.thread).status == "AWAITING"
    assert calls == ([] if whole else [({w.pmid}, {"FYI"})])


async def test_a_repair_of_the_learner_closes_no_act(db, monkeypatch):
    """(6797, round 2) The member acts again before the learner sends its
    repair. That repair names some messages and some labels, so it is no proof
    that the push of the new act is whole."""
    from gateway.routes.email.automation import mark_done

    w = _fix_world(db, monkeypatch, flag="off", older=1)
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    # The member set the last one, and no sync read it yet.
    w.server.remote[w.pmid] = {"FYI", "Newsletter", "Awaiting Reply"}
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        await mark_done.converge(
            w.server, w.box, w.thread, only=({w.pmid}, {"FYI"}))
    assert w.server.remote[w.pmid] == {"Newsletter", "Awaiting Reply"}
    assert set(w.opinion()[0]) == {"FYI", "Newsletter"}
    assert w.opinion()[1] is False


@pytest.mark.parametrize("case", ["moved", "newer"])
async def test_a_moved_mail_is_no_newer_mail_for_the_learner(
    db, monkeypatch, case,
):
    """(6797, round 2) Outlook stores a moved mail as a new row, with its old
    ``received_at``. The act did change that mail, so its old label is stale. A
    mail that came after the act teaches, and a sync that began before the act
    takes no label off it in the app."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        mail = _comes(db, w, minutes=1)
        if case == "moved":
            with db.admin_engine.begin() as c:
                c.execute(text("UPDATE email_messages SET received_at = "
                               "now() - interval '1 day' "
                               "WHERE id = CAST(:m AS uuid)"), {"m": mail})
        _set_labels(db, mail, ["FYI"])
        began = _row(db, w.box, w.thread).classified_at - timedelta(minutes=1)
        change = SimpleNamespace(
            thread_id=w.thread, provider_message_id=_pmid(db, mail),
            categories=["FYI"])
        left = await stale_labels.settle_stale(w.box, [(change, [])], began)
    assert [m for m, _old in left] == ([] if case == "moved" else [change])
    assert ("FYI" in _labels(db, mail)) is (case == "newer")


async def _act_time(db, w) -> tuple[Any, Any]:
    """The stored time of the act, and the one that the code reads."""
    from gateway.routes.email.automation import stale_labels

    async with _session(db) as s:
        act = await stale_labels._act_of(s, w.box, w.thread)
        return ((await s.execute(text(
            "SELECT labels_act_at FROM email_thread_status "
            "WHERE thread_id = :t"), {"t": w.thread})).scalar(), act.act_at)


@pytest.mark.parametrize("reason", ["ai", "ai · auto"])
async def test_the_time_of_the_act_and_the_time_of_the_last_write(
    db, monkeypatch, reason,
):
    """(6797, round 4) A write that keeps a Done moves ``classified_at``, and the
    act stays open with its own time. An act from before the column has no such
    time, so ``classified_at`` stands for it. A new status over an open act keeps
    the time too (6905). The learner ends the act, and nobody reads the column
    then."""
    from gateway.routes.email.automation import replyzero

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, key="DONE")
        acted = _row(db, w.box, w.thread).classified_at
        assert await _act_time(db, w) == (acted, acted)
        async with _session(db) as s:
            await replyzero._upsert_thread_status(
                s, w.box, w.thread, "AWAITING", w.mail, NOW, reason,
                preserve_done=True)
        wrote = _row(db, w.box, w.thread)
        assert (wrote.status, wrote.reason) == ("DONE", reason)
        assert wrote.classified_at > acted
        assert w.opinion() == (["FYI"], False)
        assert await _act_time(db, w) == (acted, acted)
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_thread_status SET labels_act_at = NULL "
                           "WHERE thread_id = :t"), {"t": w.thread})
        assert await _act_time(db, w) == (None, wrote.classified_at)
        await w.fix("AWAITING_REPLY")
        second = _row(db, w.box, w.thread).classified_at
        assert await _act_time(db, w) == (second, second)
        await _write_automated(db, w, "NEEDS_REPLY")
        third = _row(db, w.box, w.thread).classified_at
        assert third > second
        assert await _act_time(db, w) == (second, second)
        async with _session(db) as s:
            await replyzero._upsert_thread_status(
                s, w.box, w.thread, "FYI", w.mail, NOW, "ai", keep_held=True)
        last = _row(db, w.box, w.thread).classified_at
        assert last > third
        assert await _act_time(db, w) == (second, last)


@pytest.mark.parametrize("newer", [
    "the_learner", "a_rule", "an_act_that_a_rule_kept", "and_that_is_whole"])
async def test_the_time_of_a_status_that_opens_again(db, monkeypatch, newer):
    """(6797, round 4) A status that ended the act, of the learner, opens as an act
    of its own time. A status that a rule wrote over the act, or a Done that it
    kept, keeps the time that it has, also when its push is whole by now."""
    from gateway.routes.email.automation import mark_done, replyzero, stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        async with _session(db) as s:
            act = await stale_labels._act_of(s, w.box, w.thread)
        want = _row(db, w.box, w.thread).classified_at
        if newer == "a_rule":
            await _write_automated(db, w, "AWAITING")
            assert _row(db, w.box, w.thread).classified_at > want
        elif newer == "the_learner":
            async with _session(db) as s:
                await replyzero._upsert_thread_status(
                    s, w.box, w.thread, "AWAITING", w.mail, NOW, "ai",
                    keep_held=True)
            want = _row(db, w.box, w.thread).classified_at
        else:
            await _refused_fix(db, w, key="DONE", minutes=0)
            want = _row(db, w.box, w.thread).classified_at
            await _write_automated(db, w, "FYI")
            assert _row(db, w.box, w.thread).classified_at > want
        if newer == "and_that_is_whole":
            await mark_done.converge(w.server, w.box, w.thread)
            assert w.opinion()[1] is True
        _set_labels(db, w.mail, [])
        await stale_labels.open_again(w.box, act)
        assert await _act_time(db, w) == (want, want)
    assert w.opinion()[0] is not None


async def test_a_kept_done_starts_no_new_count_of_tries(db, monkeypatch):
    """(6797, round 4) The mail server refuses for ever, and rules keep the Done
    after each try. It is one act, so its tries go on counting and end."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, key="DONE")
        w.server.refuse_labels = True
        for tries in (1, 2):
            assert await _sweep(w) == 1
            assert _tries(db, w.thread) == (True, tries)
            await _write_automated(db, w, "FYI")
            _age(db, w.thread, 21)
            assert await _sweep(w) == 0, "the wait after a refusal goes on"
            _age(db, w.thread, 800)


async def test_a_mail_that_the_rules_took_before_a_kept_done(db, monkeypatch):
    """(6797, round 4) The rules took the old mail after the act, and then
    another write kept the Done. The status of that run can still come, so the
    sweep sends nothing for 4 hours."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, key="DONE", minutes=30)
        _taken(db, w.mail, minutes=10)
        await _write_automated(db, w, "FYI")
        _age(db, w.thread, 21)
        assert await _sweep(w) == 1
        assert w.server.remote[w.pmid] == {"FYI"}
        _age(db, w.thread, 240)
        assert await _sweep(w) == 1
    assert w.server.remote[w.pmid] == {"Done"}


@pytest.mark.parametrize("flag", ["on", "off"])
async def test_a_rule_that_keeps_the_done_during_the_sends(
    db, monkeypatch, flag,
):
    """(6797, round 4) The rules job puts "Newsletter" on a new mail and keeps the
    Done while the sweep sends. It is the same act, so the sweep closes it. It
    sends the labels of the app again to its own mail, and not to the new one."""
    from gateway.routes.email.automation import mark_done, runner

    w = _fix_world(db, monkeypatch, flag=flag, rules=False)
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    monkeypatch.setattr(runner, "_instantiate_provider", lambda *_a, **_kw: w.server)
    _quick_jobs(monkeypatch)
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE email_rules SET from_pattern = :f WHERE "
                       "account_id = CAST(:a AS uuid)"), {"f": THEM, "a": w.box})
        c.execute(text("UPDATE email_messages SET rules_processed_at = "
                       "received_at WHERE thread_id = :t"), {"t": w.thread})
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    w.server.remote[w.pmid] = {"FYI", "Newsletter"}
    real, new = w.server.set_labels, []

    async def first(pmid, add=None, remove=None) -> None:
        w.server.set_labels = real
        new.append(_comes(db, w, minutes=0.01))
        stamp = _row(db, w.box, w.thread).classified_at
        await runner._run_rules_job(w.box, 50, False, ME)
        assert _row(db, w.box, w.thread).classified_at > stamp
        await real(pmid, add, remove)

    converge, only = mark_done.converge, []

    async def repair(*a: Any, **kw: Any) -> bool:
        only.append(kw["only"][0])
        return await converge(*a, **kw)

    async with _as_member(db, db.org_b):
        w.server.refuse_labels = True
        await _act(db, w, "tick")[0]()
        w.server.refuse_labels = False
        _age(db, w.thread, 25)
        _set_labels(db, w.mail, [])  # a sync took it off, so it comes back later
        w.server.set_labels = first
        monkeypatch.setattr(mark_done, "converge", repair)
        assert await _sweep(w) == 1
    assert only == [{w.pmid}]
    assert "Newsletter" in w.server.remote[_pmid(db, new[0])]
    assert _labels(db, w.mail) == w.server.remote[w.pmid] == {"Done"}
    assert w.opinion()[1] is True


#: Who writes the status while the sweep sends, and the label that the thread
#: then shows, and on which mail: the new one, or the newest of before.
_SEND_WRITERS = {
    "rule_keeps": ("FYI", "new"), "rule_keeps_no_step": ("Done", "old"),
    "rule_reply": ("Needs Reply", "new"), "member_fyi": ("FYI", "old"),
    "second_done": ("Done", "old"), "tick": ("Done", "old"),
    "reply": ("Awaiting Reply", "old")}
_SEND_MOMENTS = ("before_the_sends", "between", "after_the_sends", "after_the_look")


class _SendRace:
    """A sweep that sends a refused act to three mails, the newest one last, and
    a *writer* that commits a status at *moment* with the real function. Its
    label step runs *at_once*, or when :meth:`end` lets it."""

    def __init__(self, db, monkeypatch, w, writer: str, moment: str, step: str):
        from gateway.routes.email.automation import label_sweep, replyzero, runner

        self.db, self.patch, self.w = db, monkeypatch, w
        self.writer, self.moment, self.step = writer, moment, step
        self.new: list[str] = []
        self.job: asyncio.Future | None = None
        self.answer = {"rule_reply": "REPLY", "reply": "AWAITING_REPLY"}.get(
            writer, "FYI")
        self.entered, self.release = asyncio.Event(), asyncio.Event()
        if step == "at_once":
            self.release.set()
        #: Runs after the look of the sweep, before the sweep goes on.
        self.after_look: Any = None
        self.real_send, self.real_look = w.server.set_labels, label_sweep._look
        self.sends = 0

        async def says(*_a, **_kw):
            return self.answer, True

        _quick_jobs(monkeypatch)
        monkeypatch.setattr(replyzero, "_llm_determine_thread_status", says)
        monkeypatch.setattr(
            runner, "_instantiate_provider", lambda *_a, **_kw: w.server)
        monkeypatch.setattr(
            label_sweep, "sorted", lambda sends: sorted(
                sends, key=lambda one: (one[0] == w.pmid, one[0])), raising=False)
        monkeypatch.setattr(label_sweep, "_look", self._look)
        _rule(db, w.box, "Newsletter", "Newsletter", None)
        self.matches("Newsletter" if writer == "rule_keeps_no_step"
                     else "Needs Reply")
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_messages SET rules_processed_at = "
                           "received_at WHERE thread_id = :t"), {"t": w.thread})

    def matches(self, rule: str) -> None:
        """Only *rule* takes the new mail. "Newsletter" runs with no rule of a
        status, so that job has no label step."""
        with self.db.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE email_rules SET from_pattern = CASE name WHEN :n THEN :f "
                "END, enabled = (name = :n OR :n <> 'Newsletter') WHERE account_id = CAST(:a AS uuid)"),
                {"n": rule, "f": THEM, "a": self.w.box})

    async def refused(self, key: str, *, earlier: bool = False) -> None:
        """The refused act: a tick, or a Fix to *key*. The three mails wear the
        old label at the server. *earlier*: the act before was refused too."""
        w = self.w
        w.server.refuse_labels = earlier
        await w.fix("REPLY")
        w.server.refuse_labels = True
        await (_act(self.db, w, "tick")[0]() if key == "DONE" else w.fix(key))
        w.server.refuse_labels = False
        for mail in (w.mail, *w.others):
            w.server.remote[_pmid(self.db, mail)] = {
                "FYI" if earlier else "Needs Reply"}
        _age(self.db, w.thread, 25)
        w.server.set_labels = self._send

    async def _send(self, pmid, add=None, remove=None) -> None:
        self.sends += 1
        if (self.moment, self.sends) == ("before_the_sends", 1):
            await self._writes()
        await self.real_send(pmid, add, remove)
        if (self.moment, self.sends) in (("between", 1), ("after_the_sends", 3)):
            await self._writes()

    async def _look(self, *a: Any) -> Any:
        self.w.server.set_labels = self.real_send
        got = await self.real_look(*a)
        if self.moment == "after_the_look" and self.job is None:
            await self._writes()
        if self.after_look:
            await self.after_look()
        return got

    def _gate(self, module: Any, name: str) -> None:
        real = getattr(module, name)

        async def waits(*a: Any, **kw: Any) -> Any:
            self.entered.set()
            await self.release.wait()
            return await real(*a, **kw)

        self.patch.setattr(module, name, waits)

    async def _writes(self) -> None:
        from gateway.routes.email.automation import mark_done, replyzero, runner

        db, w = self.db, self.w
        w.server.set_labels = self.real_send
        stamp = _row(db, w.box, w.thread).classified_at
        for module, name in ((runner, "settle_step"), (replyzero, "settle_thread"),
                             (replyzero, "_reconcile_labels_bg"),
                             (mark_done, "push_labels")):
            self._gate(module, name)
        if self.writer.startswith("rule"):
            self.new.append(_comes(db, w, minutes=0.01))
            run = runner._run_rules_job(w.box, 50, False, ME)
        else:
            run = {"member_fyi": lambda: w.fix("FYI"),
                   "second_done": lambda: _resolve(db, w.box, w.thread),
                   "tick": _act(db, w, "tick")[0],
                   "reply": lambda: replyzero._mark_thread_replied(
                       w.box, w.thread, "My reply", "Re: s")}[self.writer]()
        self.job = asyncio.ensure_future(run)
        there = asyncio.ensure_future(self.entered.wait())
        await asyncio.wait({self.job, there}, timeout=30,
                           return_when=asyncio.FIRST_COMPLETED)
        there.cancel()
        if self.step == "at_once":
            await self.job
        assert _row(db, w.box, w.thread).classified_at > stamp

    async def end(self) -> None:
        assert self.job is not None, "nobody wrote"
        self.release.set()
        await self.job

    def agree(self) -> None:
        for mail in (self.w.mail, *self.w.others, *self.new):
            assert _labels(self.db, mail) == self.w.server.remote[
                _pmid(self.db, mail)]


@pytest.mark.parametrize("flag", ["on", "off"])
@pytest.mark.parametrize("step", ["at_once", "after_the_sweep"])
@pytest.mark.parametrize("writer,moment,app", [
    *[(who, when, "right") for who in _SEND_WRITERS for when in _SEND_MOMENTS],
    *[("rule_keeps", when, app) for when in _SEND_MOMENTS
      for app in ("empty", "two_acts")]])
async def test_each_writer_at_each_moment_of_the_sends(
    db, monkeypatch, writer, moment, app, step, flag,
):
    """(6797, round 5) :class:`_SendRace`. At the end the app and the mail server
    agree on each mail, the thread wears one label, and a sync learns nothing. A
    mail that needs a reply comes after that. A sync reads it first, and the
    thread opens.

    *app* ``empty``: a sync took the label of the act off the app, so the sweep
    shows it again after its send. ``two_acts``: the act before was refused too,
    so the act replaced the label that the rule puts on the new mail now."""
    from gateway.routes.email.automation import runner

    w = _fix_world(db, monkeypatch, flag=flag, older=2)
    async with _as_member(db, db.org_b):
        race = _SendRace(db, monkeypatch, w, writer, moment, step)
        # A tick of a thread that is Done writes nothing, so it follows a Fix.
        await race.refused("FYI" if writer == "tick" else "DONE",
                           earlier=app == "two_acts")
        if app == "empty":
            _set_labels(db, w.mail, [])
        assert await _sweep(w) == 1
        await race.end()

        race.agree()
        label, where = _SEND_WRITERS[writer]
        for mail in (w.mail, *w.others, *race.new):
            shows = mail == (race.new[0] if where == "new" else w.mail)
            assert _labels(db, mail) == ({label} if shows else (
                {"Newsletter"} if writer == "rule_keeps_no_step"
                and mail in race.new else set()))
        before = _row(db, w.box, w.thread)
        await w.sync()
        assert _row(db, w.box, w.thread) == before
        _age(db, w.thread, 25)
        await _sweep(w)
        race.agree()

        race.answer = "REPLY"
        race.matches("Needs Reply")
        _comes(db, w, minutes=0)
        await w.sync()
        await runner._run_rules_job(w.box, 50, False, ME)
        await w.sync()
        race.agree()
    assert _row(db, w.box, w.thread).status == "NEEDS_REPLY"


async def test_a_second_done_during_the_sends_is_another_act(db, monkeypatch):
    """(6797, round 5) A mail that needs a reply comes during the sends, and the
    member marks the thread done again. That push is refused. The status is the
    same, but the time is not, and the new act labels the new mail too."""
    w = _fix_world(db, monkeypatch, flag="off")
    real = w.server.set_labels
    new: list[str] = []

    async def first(pmid, add=None, remove=None) -> None:
        w.server.set_labels = real
        new.append(_comes(db, w, minutes=0.01, labels=("Needs Reply",)))
        _set_labels(db, new[0], ["Needs Reply"])
        w.server.refuse_labels = True
        await _resolve(db, w.box, w.thread)
        w.server.refuse_labels = False
        await real(pmid, add, remove)

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, key="DONE")
        w.server.set_labels = first
        assert await _sweep(w) == 1
    for mail in (w.mail, new[0]):
        assert _labels(db, mail) == w.server.remote[_pmid(db, mail)] == {"Done"}


@pytest.mark.parametrize("why", ["refused", "stopped", "busy", "whole"])
async def test_the_repair_after_a_kept_done(db, monkeypatch, why):
    """(6797, round 5) A rule kept the Done during the sends, so the sweep sends
    the labels of the app to its mails again. When a mail refuses that, or a
    writer holds a row, the act stays open. A refusal uses one try. When it is
    whole, the end of the push is the end of THIS send."""
    w = _fix_world(db, monkeypatch, flag="off", older=2)
    seen: list[Any] = []
    right = _pmid(db, w.others[0])
    async with _as_member(db, db.org_b):
        race = _SendRace(db, monkeypatch, w, "rule_keeps", "between", "at_once")
        await race.refused("DONE")
        w.server.remote[right] = set()  # it took the label, so it gets no send
        with db.admin_engine.connect() as c, db.admin_engine.connect() as clock:
            async def again(pmid, add=None, remove=None) -> None:
                assert pmid not in (right, _pmid(db, race.new[0])), "not our mail"
                if why == "refused":
                    raise RuntimeError("the mail server is busy")
                if why == "stopped":
                    raise _Answer(429)
                await race.real_send(pmid, add, remove)
                seen.append(clock.execute(
                    text("SELECT clock_timestamp()")).scalar_one())

            async def looked() -> None:
                w.server.set_labels = again
                if why == "busy":  # a late sync wrote the old label, too
                    _set_labels(db, w.mail, ["Needs Reply"])
                    c.execute(text("SELECT 1 FROM email_messages WHERE id = "
                                   "CAST(:m AS uuid) FOR UPDATE"), {"m": w.mail})

            race.after_look = looked
            assert await _sweep(w) == 1
            c.rollback()
        await race.end()
    assert w.opinion()[1] is (why == "whole")
    assert _tries(db, w.thread) == (True, 1 if why == "refused" else 0)
    if why == "whole":
        with db.admin_engine.connect() as c:
            assert seen and seen[-1] < c.execute(text(
                "SELECT labels_pushed_at FROM email_thread_status "
                "WHERE thread_id = :t"), {"t": w.thread}).scalar()


@pytest.mark.parametrize("why", ["refused", "member"])
async def test_a_try_counts_after_a_kept_done(db, monkeypatch, why):
    """(6797, round 5) A rule keeps the Done while the sweep sends, and the last
    mail refuses. The try belongs to the act, so it counts. The third label of
    the member is the case with no send."""
    w = _fix_world(db, monkeypatch, flag="off", older=2)
    async with _as_member(db, db.org_b):
        race = _SendRace(db, monkeypatch, w, "rule_keeps", "between", "at_once")
        await race.refused("DONE")
        if why == "refused":
            w.server.refuse_pmids = {w.pmid}
        else:
            w.server.remote[w.pmid] = {"Awaiting Reply"}
        assert await _sweep(w) == 1
    assert (race.job is not None) is (why == "refused")
    assert _tries(db, w.thread) == (True, 1)
    assert w.opinion()[1] is False


@pytest.mark.parametrize("act,status", [("DONE", "NEEDS_REPLY"), ("FYI", "DONE")])
async def test_a_rule_that_began_before_the_act_ends_it(
    db, monkeypatch, act, status,
):
    """(6797, round 5) A rule began before the act, and it commits its status
    during the sends. Its time is older than the act, so the time of the act
    stays. It is another status, and the sweep makes room for it."""
    from gateway.routes.email.automation import label_sweep, stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    opened: list[str] = []
    real_again, real_send = stale_labels.open_again, w.server.set_labels

    async def again(account_id: str, old: Any) -> None:
        opened.append(old.status)
        await real_again(account_id, old)

    async def first(pmid, add=None, remove=None) -> None:
        w.server.set_labels = real_send
        await real_send(pmid, add, remove)
        await _write_automated(db, w, status)
        with db.admin_engine.begin() as c:  # its transaction began earlier
            c.execute(text(
                "UPDATE email_thread_status SET classified_at = "
                "labels_act_at - interval '1 minute' WHERE thread_id = :t"),
                {"t": w.thread})
        _set_labels(db, w.mail, [])  # the label step of that rule, in the app

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, key="REPLY")
        await _refused_fix(db, w, key=act)
        w.server.remote[w.pmid] = {"Needs Reply"}
        monkeypatch.setattr(stale_labels, "open_again", again)
        w.server.set_labels = first
        assert await _sweep(w) == 1
    assert label_sweep.stale_labels is stale_labels
    assert opened == [act]
    assert w.state() == (status, set(), set())


@pytest.mark.parametrize("flag", ["on", "off"])
@pytest.mark.parametrize("name", ["fix", "tick", "done"])
async def test_the_time_of_an_act_on_a_thread_with_no_status(
    db, monkeypatch, name, flag,
):
    """(6797, round 5) The act writes the first status row of the thread, and it
    stores its time there too."""
    w = _fix_world(db, monkeypatch, flag=flag)
    with db.admin_engine.begin() as c:
        c.execute(text("DELETE FROM email_thread_status WHERE thread_id = :t"),
                  {"t": w.thread})
    async with _as_member(db, db.org_b):
        await _act(db, w, name)[0]()
        acted = _row(db, w.box, w.thread).classified_at
        assert await _act_time(db, w) == (acted, acted)


async def test_an_act_of_an_older_version_of_the_code_known_limit(
    db, monkeypatch,
):
    """(6797, round 5, and 6905) ⚠️ A KNOWN LIMIT. That code writes an act and leaves
    the column. Since a job carries an act under each status, nothing stored tells
    the two apart, so the old time counts. The flag goes off before a rollback to
    such a version (§6.6)."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, key="REPLY")
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_thread_status SET labels_act_at = "
                           "labels_act_at - interval '1 hour' "
                           "WHERE thread_id = :t"), {"t": w.thread})
        stored, read = await _act_time(db, w)
    assert stored == read < _row(db, w.box, w.thread).classified_at


@pytest.mark.parametrize("ends", ["open", "whole"])
async def test_a_sync_after_a_kept_done_asks_the_time_of_the_act(
    db, monkeypatch, ends,
):
    """(6797, round 4) M2 came after the act, and then a rule kept the Done. The
    member puts an old label on M2, and that teaches, also after the push of the
    act ended. The old label on an old mail is stale. The sync began after the
    act, so the repair leaves the mail that the member took "Done" off."""
    from gateway.routes.email.automation import mark_done, stale_labels

    w = _fix_world(db, monkeypatch, flag="off", older=1)
    old = w.others[0]
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, key="DONE", minutes=25)
        m2 = _comes(db, w, minutes=5)
        began = _row(db, w.box, w.thread).classified_at + timedelta(minutes=2)
        await _write_automated(db, w, "FYI")
        if ends == "whole":
            await mark_done.converge(w.server, w.box, w.thread)
        assert w.opinion()[1] is (ends == "whole")
        for mail, labels in ((w.mail, []), (old, ["FYI"]), (m2, ["FYI"])):
            _set_labels(db, mail, labels)
        new, stale = (SimpleNamespace(
            thread_id=w.thread, provider_message_id=_pmid(db, mail),
            categories=["FYI"]) for mail in (m2, old))
        left = await stale_labels.settle_stale(
            w.box, [(new, []), (stale, [])], began)
        assert left == [(new, [])]
        if ends == "open":
            assert _labels(db, m2) == {"FYI"}
            await stale_labels.settle_stale(w.box, [(stale, [])], began)
            assert _labels(db, w.mail) == set()
            assert _labels(db, old) == set()


@pytest.mark.parametrize("stale", [True, False])
async def test_what_the_learner_may_take_off(db, monkeypatch, stale):
    """(6797, round 4) The status labels of the act with their old names, and no
    cleanup label. With the flag off it is nothing, also for a row that an act
    left open before the flag went off."""
    from acb_common import get_settings
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off")
    _set_labels(db, w.mail, ["Needs Reply", "Newsletter"])
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, key="FYI")
        if not stale:
            monkeypatch.setattr(get_settings(), "email_stale_label_orgs", "")
        async with _session(db) as s:
            got = await stale_labels.may_wear(s, w.box, w.thread)
    assert got == (({w.pmid}, {"Needs Reply", "Reply", "To Reply"})
                   if stale else None)


async def test_a_repair_of_a_sync_leaves_a_mail_that_came_after_the_act(
    db, monkeypatch,
):
    """(6797) The old label came back on the old mail. A rule put "Newsletter" on
    a newer one, and the act had taken a Newsletter off the thread. The local
    repair changes the old mail only."""
    w = _fix_world(db, monkeypatch, flag="off")
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        new = _comes(db, w, minutes=2, labels=("Newsletter",))
        _set_labels(db, new, ["Newsletter"])
        await w.sync()
    assert w.state() == ("NEEDS_REPLY", {"Needs Reply"}, {"FYI"})
    assert _labels(db, new) == {"Newsletter"}


async def test_a_newer_status_ends_the_look_while_the_rows_are_busy(
    db, monkeypatch,
):
    """(6797) The member clicks during the send, and another writer holds a
    message row for long. The sweep sees the newer status and does not wait for
    that row."""
    from gateway.routes.email.automation import label_sweep

    w = _fix_world(db, monkeypatch, flag="off")
    entered, release = asyncio.Event(), asyncio.Event()
    looks, hold = [], label_sweep._hold

    async def held(*a):
        looks.append(await hold(*a))
        return looks[-1]

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        monkeypatch.setattr(label_sweep, "_hold", held)
        w.server.pause = (lambda *_a: True, entered, release)
        sweep = asyncio.create_task(_sweep(w))
        await asyncio.wait_for(entered.wait(), 30)
        await w.fix("AWAITING_REPLY")
        with db.admin_engine.connect() as c:
            tx = c.begin()
            c.execute(text("SELECT 1 FROM email_messages WHERE id = "
                           "CAST(:m AS uuid) FOR UPDATE"), {"m": w.mail})
            release.set()
            assert await _ends_while_locked(sweep, tx) == 1
    assert looks == [True, False]  # the plan, and one look
    assert w.state() == ("AWAITING", {"Awaiting Reply"}, {"Awaiting Reply"})


async def test_a_younger_act_that_was_refused_too_is_not_sent_for_the_older_one(
    db, monkeypatch,
):
    """(6797) The member clicks again after the claim, and the server refuses
    that label too. So its labels did not change, and only the time of the act
    tells the two apart. The younger act waits for its own 20 minutes."""
    w = _fix_world(db, monkeypatch, flag="off")

    async def again() -> None:
        w.server.after_read = None
        w.server.refuse_labels = True
        await w.fix("AWAITING_REPLY")
        w.server.refuse_labels = False

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.after_read = again
        assert await _sweep(w) == 1
    assert w.server.calls == []
    assert w.state() == ("AWAITING", {"Awaiting Reply"}, {"FYI"})
    assert w.opinion()[1] is False


async def test_a_mailbox_that_goes_before_the_sign_in_ends_the_sweep(
    db, monkeypatch,
):
    """(6797) The member removes the mailbox after the sweep found a due act.
    There is no provider then, and that is no fault."""
    import structlog
    from gateway.routes.email.automation import mark_done

    w = _fix_world(db, monkeypatch, flag="off")
    real = mark_done.open_mailbox

    async def gone(account_id: str):
        with db.admin_engine.begin() as c:
            c.execute(text("DELETE FROM email_accounts "
                           "WHERE id = CAST(:a AS uuid)"), {"a": account_id})
        got = await real(account_id)
        assert got is None
        return got

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        before = w.server.sign_ins
        monkeypatch.setattr(mark_done, "open_mailbox", gone)
        with structlog.testing.capture_logs() as logs:
            assert await _sweep(w) == 0
    assert w.server.sign_ins == before
    assert [c for c in logs if "label_sweep" in c["event"]] == []


# ── 14. What the sweep leaves behind (task 6778) ─────────────────────────────

async def _needs_a_reply(db, w, race) -> None:
    """A mail that needs a reply comes, and the rules take it before a sync reads
    the old mails. Then five full syncs run. The thread stays open, and the app
    and the mail server agree."""
    from gateway.routes.email.automation import runner

    race.answer = "REPLY"
    race.matches("Needs Reply")
    race.new.append(_comes(db, w, minutes=0))
    await runner._run_rules_job(w.box, 50, False, ME)
    assert _row(db, w.box, w.thread).status == "NEEDS_REPLY"
    # A mail that got no send can still teach its own "Needs Reply".
    await w.sync()
    assert _row(db, w.box, w.thread).status == "NEEDS_REPLY"
    await _stands(db, w)
    race.agree()


@pytest.mark.parametrize("why,flag", [
    *[(why, flag) for why in ("refused", "stopped", "stopped_first")
      for flag in ("on", "off")],
    ("draft", "off")])  # with the flag on, no label goes on that draft
@pytest.mark.parametrize("swept", [False, True])
async def test_a_done_that_stays_at_the_server_teaches_nothing(
    db, monkeypatch, why, flag, swept,
):
    """(6778) A rule keeps the Done while the sweep sends, and its label step takes
    "Done" off the old mail in the app. The send of the sweep lands after that,
    and the second send does not take it off: the server refuses the message
    (``refused``) or the mailbox (``stopped``), a 429 came in the first sends
    (``stopped_first``), or the mail is a draft. The app then shows that "Done"
    too. So no sync learns it, and the next status takes it off at both."""
    from gateway.routes.email.automation import label_sweep

    w = _fix_world(db, monkeypatch, flag=flag, older=2)
    real, calls_then = w.server.set_labels, []
    async with _as_member(db, db.org_b):
        wears = _newest(db, w, "drafts") if why == "draft" else w.mail
        race = _SendRace(db, monkeypatch, w, "rule_keeps", "before_the_sends",
                         "at_once")
        await race.refused("DONE")
        w.server.remote[_pmid(db, wears)] = {"Needs Reply"}
        monkeypatch.setattr(label_sweep, "sorted", lambda sends: sorted(
            sends, key=lambda one: one[0] != _pmid(db, wears)), raising=False)

        async def lands(pmid, add=None, remove=None) -> None:
            await real(pmid, add, remove)
            if race.job is not None and race.job.done():  # our own first send
                w.server.read_fault = _Answer(429)
                calls_then.append(len(w.server.calls))

        async def refuses(*_a, **_kw) -> None:
            raise _Answer(429) if why == "stopped" else RuntimeError("busy")

        async def looked() -> None:
            if why in ("refused", "stopped"):
                w.server.set_labels = refuses

        race.after_look = looked
        if why == "stopped_first":
            race.real_send = lands
        assert await _sweep(w) == 1
        if why == "stopped_first":
            assert [len(w.server.calls)] == calls_then, "a call after the 429"
        w.server.set_labels, w.server.read_fault = real, None
        assert w.server.remote[_pmid(db, wears)] == {"Done"}
        assert _labels(db, wears) == {"Done"}
        if swept:
            _age(db, w.thread, 70)  # after a refusal it waits an hour
            assert await _sweep(w) == (why != "draft")
            assert w.opinion()[1] is True
        await _needs_a_reply(db, w, race)
    assert w.server.remote[_pmid(db, wears)] == set()


@pytest.mark.parametrize("writer,status", [
    ("rule_reply", "NEEDS_REPLY"), ("reply", "AWAITING")])
async def test_a_draft_that_the_sweep_sent_to_under_a_newer_status(
    db, monkeypatch, writer, status,
):
    """(6778) The newest row is a draft that shows "Done" in the app. A newer status
    comes during the sends, and its label step runs before the send lands. The
    repair sends to no draft, so the newer status stays open: no sync learns that
    "Done", and a later sweep takes it off."""
    from gateway.routes.email.automation import label_sweep

    w = _fix_world(db, monkeypatch, flag="off", older=1)
    async with _as_member(db, db.org_b):
        draft = _newest(db, w, "drafts")
        race = _SendRace(db, monkeypatch, w, writer, "before_the_sends",
                         "at_once")
        await race.refused("DONE")
        w.server.remote[_pmid(db, draft)] = {"Needs Reply"}
        # The draft goes first: a label that the writer puts on it stops our send.
        monkeypatch.setattr(label_sweep, "sorted", lambda sends: sorted(
            sends, key=lambda one: one[0] != _pmid(db, draft)), raising=False)
        assert await _sweep(w) == 1
        assert "Done" in w.server.remote[_pmid(db, draft)]
        await _stands(db, w)
        assert _row(db, w.box, w.thread).status == status
        _age(db, w.thread, 25)
        await _sweep(w)
        assert "Done" not in w.server.remote[_pmid(db, draft)]
        await _stands(db, w)
    assert _row(db, w.box, w.thread).status == status


async def test_a_send_with_a_lost_answer_gets_the_second_send(db, monkeypatch):
    """(6778) The send to the newest mail lands, and its answer is a fault. A rule
    kept the Done before that and shows no label there. The second send takes
    "Done" off that mail too."""
    w = _fix_world(db, monkeypatch, flag="off", older=2)
    real = w.server.set_labels
    async with _as_member(db, db.org_b):
        race = _SendRace(db, monkeypatch, w, "rule_keeps", "between", "at_once")
        await race.refused("DONE")

        async def lost(pmid, add=None, remove=None) -> None:
            await real(pmid, add, remove)
            if pmid == w.pmid and "Done" in (add or ()):
                raise RuntimeError("no answer")

        race.real_send = lost
        assert await _sweep(w) == 1
        assert w.server.remote[w.pmid] == set()
        w.server.set_labels = real
        await _needs_a_reply(db, w, race)


async def test_the_second_send_names_only_the_mails_of_the_plan(
    db, monkeypatch,
):
    """(6778) The mail server gives a fault for one mail at the first read, so the
    sweep plans no send to it. A rule keeps the Done during the sends. The second
    send says nothing to that mail."""
    w = _fix_world(db, monkeypatch, flag="off", older=2)
    odd, read = _pmid(db, w.others[0]), w.server.message_labels

    async def reads(pmid):
        if pmid == odd:
            raise RuntimeError("busy")
        return await read(pmid)

    async with _as_member(db, db.org_b):
        race = _SendRace(db, monkeypatch, w, "rule_keeps", "before_the_sends",
                         "at_once")
        await race.refused("DONE")
        w.server.message_labels = reads
        w.server.calls.clear()
        assert await _sweep(w) == 1
    assert race.job is not None
    assert _tries(db, w.thread) == (True, 1)  # the fault of the first read
    assert w.pmid in [pmid for pmid, *_ in w.server.calls]
    assert odd not in [pmid for pmid, *_ in w.server.calls]
    assert w.server.remote[odd] == {"Needs Reply"}


@pytest.mark.parametrize("where", ["newest", "older"])
async def test_a_third_label_before_the_second_send_stays(
    db, monkeypatch, where,
):
    """(6778) A rule keeps the Done, and before the second send the member puts a
    third label on a mail that the sweep sent to. The second send names only the
    labels of the first one, so that label stays, and the next sync learns it."""
    w = _fix_world(db, monkeypatch, flag="off", older=2)
    mail = w.mail if where == "newest" else w.others[0]
    async with _as_member(db, db.org_b):
        race = _SendRace(db, monkeypatch, w, "rule_keeps", "before_the_sends",
                         "at_once")
        await race.refused("DONE")

        async def by_hand() -> None:
            w.server.remote[_pmid(db, mail)].add("Awaiting Reply")

        race.after_look = by_hand
        assert await _sweep(w) == 1
        assert w.server.remote[_pmid(db, mail)] == {"Awaiting Reply"}
        await w.sync()
        await _stands(db, w)
    assert _row(db, w.box, w.thread).status == "AWAITING"


@pytest.mark.parametrize("moves", [True, False])
@pytest.mark.parametrize("again", ["Awaiting Reply", None])
async def test_a_label_that_the_member_set_stands_while_the_server_refuses(
    db, monkeypatch, moves, again,
):
    """(6778) The server refuses the Fix to "Needs Reply". The member then replaces
    "FYI" with "Awaiting Reply" on the OLD mail, in the mail client. The sync
    learns that, and the server refuses the repair of the newest mail too. Each
    later sync reads the "FYI" there and learns nothing. When the server answers
    again, the sweep takes it off. *again*: the member then sets one more label.
    *moves* is Outlook, where the first sync reads the old mail only."""
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    if moves:
        w.server.REKEYS_MESSAGE_IDS = True
        w.server.told = {pmid: set(x) for pmid, x in w.server.remote.items()}
    old = _pmid(db, w.others[0])
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.remote[old] = {"Awaiting Reply"}
        w.server.refuse_labels = True
        await w.sync()
        assert _row(db, w.box, w.thread).status == "AWAITING"
        await _stands(db, w)
        assert w.server.remote[w.pmid] == {"FYI"}
        w.server.refuse_labels = False
        if again is None:
            w.server.remote[old] = {"Needs Reply"}
            await w.sync()
            assert _row(db, w.box, w.thread).status == "NEEDS_REPLY"
        _age(db, w.thread, 21)
        await _sweep(w)
        await _stands(db, w)
    assert _row(db, w.box, w.thread).status == (
        "AWAITING" if again else "NEEDS_REPLY")
    assert not w.server.remote[w.pmid] & {"FYI"}


async def test_the_learner_sends_no_repair_while_the_rows_are_busy(
    db, monkeypatch,
):
    """(6778) Another writer holds a message row, so the label step of the learner
    ends as busy. The app is not right then, and nothing goes out."""
    from gateway.routes.email.automation import label_settle, replyzero

    monkeypatch.setattr(label_settle, "_FIRST_DELAYS", (0, 0.05))
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        with db.admin_engine.connect() as c:
            c.execute(text("SELECT 1 FROM email_messages WHERE id = "
                           "CAST(:m AS uuid) FOR UPDATE"), {"m": w.mail})
            got = await replyzero.apply_thread_status_correction(
                w.box, w.thread, "AWAITING_REPLY", automated=True)
            c.rollback()
    assert got["label_problem"] == "busy"
    assert w.server.calls == []


async def test_a_refusal_does_not_count_on_an_act_that_closed(db, monkeypatch):
    """(6778) A label job of the act ends whole after the look of the sweep. The
    refusal that the sweep saw is then old, and it counts no try."""
    from gateway.routes.email.automation import mark_done

    w = _fix_world(db, monkeypatch, flag="off", older=1)
    async with _as_member(db, db.org_b):
        race = _SendRace(db, monkeypatch, w, "tick", "never", "at_once")
        await _refused_fix(db, w, key="DONE")
        w.server.refuse_pmids = {w.pmid}

        async def whole() -> None:
            w.server.refuse_pmids = set()
            assert await mark_done.converge(w.server, w.box, w.thread)

        race.after_look = whole
        assert await _sweep(w) == 1
    assert w.opinion()[1] is True
    assert _tries(db, w.thread) == (True, 0)


async def test_an_old_row_with_a_label_does_not_stop_the_late_label(
    db, monkeypatch,
):
    """(6778) The app shows "Done" on a draft and nothing on the received mail. A
    write keeps the Done during the sends, and it brings no label step. Only a
    label on a NEWER mail keeps the label of the act off the app. So the received
    mail shows "Done" right after its send."""
    w = _fix_world(db, monkeypatch, flag="off", older=0)
    async with _as_member(db, db.org_b):
        draft = _newest(db, w, "drafts")
        await _refused_fix(db, w, key="DONE")
        _set_labels(db, w.mail, [])
        real = w.server.set_labels

        async def first(pmid, add=None, remove=None) -> None:
            w.server.set_labels = real
            await _write_automated(db, w, "FYI")
            await real(pmid, add, remove)

        w.server.set_labels = first
        assert await _sweep(w) == 1
    assert w.server.set_labels is real
    assert _labels(db, draft) == {"Done"}
    assert _labels(db, w.mail) == w.server.remote[w.pmid] == {"Done"}


@pytest.mark.parametrize("during", [True, False])
async def test_a_newer_act_loses_its_cleanup_labels_known_limit(
    db, monkeypatch, during,
):
    """(6778) The member marks the thread done while the sweep sends, and that push
    is whole. The act took a Newsletter off. The sweep opens it again and keeps no cleanup
    label in its list: a rule can have put one on since, and the repair would take
    that one off. ⚠️ The cost: a late sync brings the Newsletter back in the app
    and no repair runs. The next sync then teaches a false exclude. An act with no
    sweep beside it teaches none. With ``EMAIL_OWN_LABEL_ORGS`` on, the note of the
    act closes this limit, so this test is for that flag off."""
    w = _fix_world(db, monkeypatch, flag="on")
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    real = w.server.set_labels

    async def first(pmid, add=None, remove=None) -> None:
        w.server.set_labels = real
        await _resolve(db, w.box, w.thread)
        assert w.opinion()[1] is True
        await real(pmid, add, remove)

    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.remote[w.pmid].add("Newsletter")
        await w.sync()  # the last read of the mail has the Newsletter
        assert "Newsletter" in _labels(db, w.mail)
        if during:
            w.server.set_labels = first
            assert await _sweep(w) == 1
        else:
            await _resolve(db, w.box, w.thread)
        assert ("Newsletter" in w.opinion()[0]) is (not during)
        assert w.server.remote[w.pmid] == {"Done"}
        _set_labels(db, w.mail, ["Done", "Newsletter"])
        await w.sync()
    assert w.state() == ("DONE", {"Done"}, {"Done"})
    learned = {(source, exclude) for source, _v, exclude in _patterns(db, w.box)}
    assert (("LABEL_REMOVED", True) in learned) is during


@pytest.mark.parametrize("other", ["newer_status", "holds_a_row"])
async def test_a_done_that_stays_beside_another_writer(db, monkeypatch, other):
    """(6778) The mail server refuses the second send. Meanwhile another writer
    commits "Needs Reply", and it changed no label: the app showed no "Done". That
    status then opens, so no sync learns the "Done", and a later sweep takes it
    off. Or the other writer holds a message row for a moment. The sweep then
    tries again, and the app shows the "Done"."""
    from gateway.routes.email.automation import label_sweep

    w = _fix_world(db, monkeypatch, flag="off", older=2)
    real, hold, held = w.server.set_labels, label_sweep._hold, []
    async with _as_member(db, db.org_b):
        race = _SendRace(db, monkeypatch, w, "rule_keeps", "before_the_sends",
                         "at_once")
        await race.refused("DONE")
        with db.admin_engine.connect() as c:
            async def refuses(*_a, **_kw) -> None:
                if not held:
                    held.append("refused")
                    if other == "newer_status":
                        await _write_automated(db, w, "NEEDS_REPLY")
                    else:
                        c.execute(text(
                            "SELECT 1 FROM email_messages WHERE id = "
                            "CAST(:m AS uuid) FOR UPDATE"), {"m": w.mail})
                raise RuntimeError("busy")

            async def takes(*a) -> bool:
                got = await hold(*a)
                if held:
                    held.append(got)
                    c.rollback()
                return got

            async def looked() -> None:
                w.server.set_labels = refuses
                monkeypatch.setattr(label_sweep, "_hold", takes)

            race.after_look = looked
            assert await _sweep(w) == 1
        w.server.set_labels = real
        assert w.server.remote[w.pmid] == {"Done"}
        if other == "holds_a_row":
            assert held == ["refused", False, True]
            assert _labels(db, w.mail) == {"Done"}
            return
        assert w.opinion() == (["Done"], False)
        await _stands(db, w)
        _age(db, w.thread, 21)
        assert await _sweep(w) == 1
        await _stands(db, w)
    assert _row(db, w.box, w.thread).status == "NEEDS_REPLY"
    assert not w.server.remote[w.pmid] & {"Done"}


async def test_a_message_that_refuses_its_last_call_is_not_told():
    """(6778) The second send can name one message two times. The last answer
    decides whether the app must show what stays at the mail server."""
    from gateway.routes.email.automation import stale_labels

    fake = _Provider()
    watched = stale_labels.WatchedProvider(fake)
    for pmid in ("a", "b"):
        await watched.set_labels(pmid, add=["Done"])
    assert watched.told == {"a", "b"}

    async def refuses(*_a, **_kw) -> None:
        raise RuntimeError("busy")

    fake.set_labels = refuses
    with pytest.raises(RuntimeError):
        await watched.set_labels("a", remove=["Done"])
    assert watched.told == {"b"}


async def test_a_label_that_stays_shows_once(db, monkeypatch):
    """(6778) The app can show the label already. It keeps the other labels, and it
    gets no second copy. The other mails stay as they are."""
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off", older=1)
    _set_labels(db, w.mail, ["Newsletter"])
    async with _as_member(db, db.org_b):
        for _ in range(2):
            async with _session(db) as s:
                await stale_labels.show_more(s, w.box, {w.pmid: ["Done"]})
    with db.admin_engine.connect() as c:
        rows = dict(c.execute(text(
            "SELECT id::text, categories FROM email_messages "
            "WHERE thread_id = :t"), {"t": w.thread}).fetchall())
    assert rows == {w.mail: ["Newsletter", "Done"], w.others[0]: ["FYI"]}


async def test_a_busy_row_after_the_send_does_not_stop_the_sweep(
    db, monkeypatch,
):
    """(6778) The app shows no label on the mail, and another writer holds its row
    when the sweep wants to show the label. The sweep does not wait for that row.
    It goes on, the act closes, and the next sync shows the label."""
    import structlog
    from gateway.routes.email.automation import label_sweep

    w = _fix_world(db, monkeypatch, flag="off")
    real, look = w.server.set_labels, label_sweep._look
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        _set_labels(db, w.mail, [])
        with db.admin_engine.connect() as c:
            async def holds(pmid, add=None, remove=None) -> None:
                await real(pmid, add, remove)
                c.execute(text("SELECT 1 FROM email_messages WHERE id = "
                               "CAST(:m AS uuid) FOR UPDATE"), {"m": w.mail})

            async def looks(*a) -> Any:
                c.rollback()
                return await look(*a)

            w.server.set_labels = holds
            monkeypatch.setattr(label_sweep, "_look", looks)
            with structlog.testing.capture_logs() as logs:
                assert await _sweep(w) == 1
        assert [x["event"] for x in logs if "sweep" in x["event"]] == [
            "email.label_sweep"]
        assert (_labels(db, w.mail), w.opinion()[1]) == (set(), True)
        w.server.set_labels = real
        await w.sync()
    assert w.state() == _FIXED


async def test_a_refused_newer_act_keeps_its_list_beside_a_draft(
    db, monkeypatch,
):
    """(6778) The sweep sends "Done" to a draft. Meanwhile the member makes a Fix
    that takes a Newsletter off, and the server refuses that push. The repair of
    the sweep closes the Fix, and the draft opens it again. The Fix keeps its own
    list, so the Newsletter is still on it."""
    from gateway.routes.email.automation import label_sweep

    w = _fix_world(db, monkeypatch, flag="off", older=1)
    real = w.server.set_labels
    async with _as_member(db, db.org_b):
        draft = _newest(db, w, "drafts")
        await w.fix("REPLY")
        await _refused_fix(db, w, key="DONE")
        w.server.remote[_pmid(db, draft)] = {"Needs Reply"}
        w.server.remote[w.pmid] = {"Newsletter"}
        _set_labels(db, w.mail, ["Newsletter"])
        monkeypatch.setattr(label_sweep, "sorted", lambda sends: sorted(
            sends, key=lambda one: one[0] != _pmid(db, draft)), raising=False)

        async def first(pmid, add=None, remove=None) -> None:
            w.server.set_labels = real
            w.server.refuse_labels = True
            await w.fix("FYI")
            w.server.refuse_labels = False
            assert "Newsletter" in w.opinion()[0]
            await real(pmid, add, remove)

        w.server.set_labels = first
        assert await _sweep(w) == 1
        labels, whole = w.opinion()
        assert ("Newsletter" in labels, "Done" in labels, whole) == (
            True, True, False)
        assert "Done" in w.server.remote[_pmid(db, draft)]
        await _stands(db, w)
    assert _row(db, w.box, w.thread).status == "FYI"


@pytest.mark.parametrize("why", ["sign_in", "sign_in_fault", "busy", "push_fault"])
async def test_a_label_that_the_member_set_stands_when_the_repair_is_skipped(
    db, monkeypatch, why,
):
    """(6778) The learner cannot start its repair: the provider refuses the sign-in
    or gives no answer, another writer holds the rows, or the push fails. The
    refused old label is still on the newest mail. It teaches nothing, and the
    sweep takes it off. This is Outlook: the first sync reads the old mail only, so
    the app does not show that label."""
    from gateway.routes.email.automation import label_settle, replyzero

    async def refuses(*_a, **_kw) -> bool:
        if why.endswith("fault"):
            raise RuntimeError("no answer")
        return False

    w = _fix_world(db, monkeypatch, flag="off", older=1)
    w.server.REKEYS_MESSAGE_IDS = True
    w.server.told = {pmid: set(x) for pmid, x in w.server.remote.items()}
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w)
        w.server.remote[_pmid(db, w.others[0])] = {"Awaiting Reply"}
        with monkeypatch.context() as m:
            if why.startswith("sign_in"):
                m.setattr(label_settle.Mailbox, "sign_in", refuses)
            else:
                m.setattr(replyzero, "settle_thread", refuses)
            await w.sync()
        assert _row(db, w.box, w.thread).status == "AWAITING"
        assert w.server.remote[w.pmid] == {"FYI"}
        await _stands(db, w)
        _age(db, w.thread, 21)
        assert await _sweep(w) == 1
        assert "FYI" not in w.server.remote[w.pmid]
        await _stands(db, w)
    assert _row(db, w.box, w.thread).status == "AWAITING"


async def test_a_fault_of_the_app_does_not_hide_a_stop(db, monkeypatch):
    """(6778) A 429 stops the second send, and then the app cannot store the "Done"
    that stays. The log names both, and the sweep of the mailbox reports a stop."""
    import structlog
    from gateway.routes.email.automation import stale_labels

    w = _fix_world(db, monkeypatch, flag="off", older=2)

    async def refuses(*_a, **_kw) -> None:
        raise _Answer(429)

    async def broken(*_a, **_kw) -> None:
        raise RuntimeError("the database is away")

    async def looked() -> None:
        w.server.set_labels = refuses

    async with _as_member(db, db.org_b):
        race = _SendRace(db, monkeypatch, w, "rule_keeps", "before_the_sends",
                         "at_once")
        await race.refused("DONE")
        race.after_look = looked
        monkeypatch.setattr(stale_labels, "show_more", broken)
        with structlog.testing.capture_logs() as logs:
            assert await _sweep(w) == 1
    names = [x["event"] for x in logs if "label_sweep" in x["event"]]
    assert names == ["email.label_sweep_not_shown", "email.label_sweep_stopped",
                     "email.label_sweep"]


# ── 15. A job writes the status over an open act (task 6905) ─────────────────

async def _replies(monkeypatch, w, answer: str = "AWAITING_REPLY") -> None:
    """The member sends a reply, and the reply job runs to its end."""
    from gateway.routes.email.automation import replyzero

    async def says(*_a, **_kw):
        return answer, True

    monkeypatch.setattr(replyzero, "_llm_determine_thread_status", says)
    await replyzero._mark_thread_replied(w.box, w.thread, "My reply", "Re: s")


async def _a_rule_takes(db, monkeypatch, w, *, answer: str) -> str:
    """A new mail comes, and the real rules job gives the thread *answer*."""
    from gateway.routes.email.automation import replyzero, runner

    async def says(*_a, **_kw):
        return answer, True

    monkeypatch.setattr(replyzero, "_llm_determine_thread_status", says)
    monkeypatch.setattr(
        runner, "_instantiate_provider", lambda *_a, **_kw: w.server)
    _quick_jobs(monkeypatch)
    with db.admin_engine.begin() as c:
        c.execute(text("UPDATE email_rules SET from_pattern = :f WHERE account_id "
                       "= CAST(:a AS uuid) AND name = 'Needs Reply'"),
                  {"f": THEM, "a": w.box})
        c.execute(text("UPDATE email_messages SET rules_processed_at = received_at "
                       "WHERE thread_id = :t"), {"t": w.thread})
    new = _comes(db, w, minutes=0)
    await runner._run_rules_job(w.box, 50, False, ME)
    return new


def _outlook(w) -> None:
    w.server.REKEYS_MESSAGE_IDS = True
    w.server.told = {pmid: set(x) for pmid, x in w.server.remote.items()}


async def _needs_reply_then_a_refused_fyi(db, w, *, minutes: float = 1) -> None:
    await w.fix("REPLY")
    await _refused_fix(db, w, key="FYI", minutes=minutes)
    assert w.server.remote[w.pmid] == {"Needs Reply"}
    assert w.opinion() == (["Needs Reply"], False)


async def _nothing_left(db, w) -> None:
    """The act is closed, and a later sweep takes no thread and sends nothing."""
    assert w.opinion()[1] is True
    w.server.calls.clear()
    _age(db, w.thread, 2000)
    assert await _sweep(w) == 0
    assert w.server.calls == []


@pytest.mark.parametrize("flag", ["on", "off"])
@pytest.mark.parametrize("moves", [True, False])
@pytest.mark.parametrize("why", ["refused", "sweep_stopped"])
async def test_a_reply_after_a_refused_fix_stands(
    db, monkeypatch, flag, moves, why,
):
    """(6905) The server refused the Fix to "FYI", so the old mail wears "Needs
    Reply". The member then replies. Or a sweep gets a 429 on its first send
    while the reply goes out. The status stays Awaiting, and the old label goes."""
    w = _fix_world(db, monkeypatch, flag=flag, older=1)
    if moves:
        _outlook(w)
    async with _as_member(db, db.org_b):
        await _needs_reply_then_a_refused_fyi(
            db, w, minutes=1 if why == "refused" else 25)
        if why == "refused":
            await _replies(monkeypatch, w)
        else:
            real = w.server.set_labels

            async def stops(*_a, **_kw) -> None:
                w.server.set_labels = real
                await _replies(monkeypatch, w)
                raise _Answer(429)

            w.server.set_labels = stops
            assert await _sweep(w) == 1
            assert w.server.set_labels == real
        assert _row(db, w.box, w.thread).status == "AWAITING"
        await _stands(db, w)
        assert w.state() == ("AWAITING", {"Awaiting Reply"}, {"Awaiting Reply"})
        if why == "sweep_stopped":  # the sweep opened the status once more
            _age(db, w.thread, 2000)
            await _sweep(w)
        await _nothing_left(db, w)
        await _stands(db, w)


@pytest.mark.parametrize("flag", ["on", "off"])
@pytest.mark.parametrize("moves", [True, False])
async def test_a_rule_after_a_refused_fix_stands(db, monkeypatch, flag, moves):
    """(6905) The same when a rule writes the new status, for a new mail. The label
    of the rule on that mail stays."""
    w = _fix_world(db, monkeypatch, flag=flag, older=1)
    if moves:
        _outlook(w)
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, key="AWAITING_REPLY", minutes=1)
        new = await _a_rule_takes(db, monkeypatch, w, answer="REPLY")
        assert _row(db, w.box, w.thread).status == "NEEDS_REPLY"
        await _stands(db, w)
        assert w.server.remote == {
            w.pmid: set(), _pmid(db, w.others[0]): set(),
            _pmid(db, new): {"Needs Reply"}}
        await _nothing_left(db, w)
        await _stands(db, w)


@pytest.mark.parametrize("flag", ["on", "off"])
@pytest.mark.parametrize("writer", ["reply", "rule", "no_step"])
async def test_a_job_whose_labels_are_refused_too_stands(
    db, monkeypatch, flag, writer,
):
    """(6905) The server refuses the labels of the job as well, or the write
    brings no label step (a filed thread, or Auto-run off). The status stays open,
    so no sync learns the old label, and a later sweep takes it off."""
    w = _fix_world(db, monkeypatch, flag=flag, older=1)
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, key="AWAITING_REPLY", minutes=1)
        w.server.refuse_labels = True
        if writer == "rule":
            await _a_rule_takes(db, monkeypatch, w, answer="REPLY")
        elif writer == "reply":
            await _replies(monkeypatch, w, "DONE")
        else:
            await _write_automated(db, w, "NEEDS_REPLY")
        w.server.refuse_labels = False
        status = "DONE" if writer == "reply" else "NEEDS_REPLY"
        assert _row(db, w.box, w.thread).status == status
        await _stands(db, w)
        assert w.opinion() == (["FYI"], False)
        _age(db, w.thread, 2000)
        assert await _sweep(w) == 1
        assert not any("FYI" in labs for labs in w.server.remote.values())
        await _stands(db, w)
        await _nothing_left(db, w)
    assert _row(db, w.box, w.thread).status == status


@pytest.mark.parametrize("flag", ["on", "off"])
@pytest.mark.parametrize("writer", ["rule", "reply"])
async def test_a_job_after_a_failed_repair_of_the_learner_stands(
    db, monkeypatch, flag, writer,
):
    """(6905) The limit that task 6778 left. The member replaced the old label by
    hand, and the repair of the learner failed at its sign-in. Then a rule or
    the reply job writes a new status before the next sweep. No sync learns the
    label that is left."""
    from gateway.routes.email.automation import label_settle

    async def refuses(*_a, **_kw) -> bool:
        return False

    w = _fix_world(db, monkeypatch, flag=flag, older=1)
    _outlook(w)
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, minutes=1)
        w.server.remote[_pmid(db, w.others[0])] = {"Awaiting Reply"}
        with monkeypatch.context() as m:
            m.setattr(label_settle.Mailbox, "sign_in", refuses)
            await w.sync()
        assert _row(db, w.box, w.thread).status == "AWAITING"
        assert w.server.remote[w.pmid] == {"FYI"}
        if writer == "rule":
            await _a_rule_takes(db, monkeypatch, w, answer="REPLY")
        else:
            await _replies(monkeypatch, w, "DONE")
        status = "NEEDS_REPLY" if writer == "rule" else "DONE"
        assert _row(db, w.box, w.thread).status == status
        await _stands(db, w)
        assert "FYI" not in w.server.remote[w.pmid]
        await _nothing_left(db, w)
        await _stands(db, w)


@pytest.mark.parametrize("flag", ["on", "off"])
@pytest.mark.parametrize("where", ["old", "new"])
@pytest.mark.parametrize("label,status", [
    ("Needs Reply", "NEEDS_REPLY"), ("FYI", "FYI")])
async def test_a_label_by_hand_after_the_reply_is_learned(
    db, monkeypatch, flag, where, label, status,
):
    """(6905) After the reply the member sets a label in the mail client: the one
    that the refused act replaced, or the one of that act. The next sync learns
    it, on the old mail and on a mail that came after the Fix."""
    w = _fix_world(db, monkeypatch, flag=flag, older=1)
    async with _as_member(db, db.org_b):
        await _needs_reply_then_a_refused_fyi(db, w, minutes=5)
        new = _comes(db, w, minutes=2)
        _taken(db, new, minutes=2)
        await _replies(monkeypatch, w)
        await w.sync()
        assert _row(db, w.box, w.thread).status == "AWAITING"
        mail = w.pmid if where == "old" else _pmid(db, new)
        w.server.remote[mail] = {label}
        await w.sync()
        await _stands(db, w)
    assert _row(db, w.box, w.thread).status == status


@pytest.mark.parametrize("flag", ["on", "off"])
@pytest.mark.parametrize("where,label,status", [
    ("old", "Done", "DONE"), ("old", "FYI", "FYI"),
    ("new", "Needs Reply", "NEEDS_REPLY"),
    ("old", "Needs Reply", "AWAITING")])  # a known limit, until the sweep ran
async def test_a_label_by_hand_while_the_server_refuses_the_job(
    db, monkeypatch, flag, where, label, status,
):
    """(6905) The server refused the labels of the reply job too, so the status is
    open. A label by hand is still learned: each other label on the old mail, and
    the replaced one on a mail that came after the Fix. ⚠️ A KNOWN LIMIT: the
    replaced label on the old mail is not, because it looks the same as the
    refusal."""
    w = _fix_world(db, monkeypatch, flag=flag)
    async with _as_member(db, db.org_b):
        await _needs_reply_then_a_refused_fyi(db, w, minutes=5)
        new = _comes(db, w, minutes=2)
        _taken(db, new, minutes=2)
        w.server.refuse_labels = True
        await _replies(monkeypatch, w)
        w.server.refuse_labels = False
        w.server.remote[w.pmid if where == "old" else _pmid(db, new)] = {label}
        await w.sync()
        await _stands(db, w)
    assert _row(db, w.box, w.thread).status == status


@pytest.mark.parametrize("before,status,want", [
    (["Needs Reply", "Newsletter"], "AWAITING", ["Needs Reply", "Newsletter"]),
    (["Follow-up", "Needs Reply"], "AWAITING", ["Needs Reply"]),
    (["Follow-up", "Needs Reply"], "FYI", ["Follow-up", "Needs Reply"]),
    (["Done", "Needs Reply"], "NEEDS_REPLY", ["Done"]),
    (["Awaiting Reply", "Done"], "DONE", ["Awaiting Reply"]),
    (["FYI"], "FYI", None)])
@pytest.mark.parametrize("was_open", [True, False])
async def test_the_list_that_a_job_carries_on(
    db, monkeypatch, before, status, want, was_open,
):
    """(6905) The label of the new status leaves the list, and "Follow-up" leaves it
    when the thread waits. With no label left the act ends. The time of the act
    stays. A whole act ends, as before."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, minutes=5)
        with db.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE email_thread_status SET labels_before = CAST(:b AS text[]), "
                "labels_pushed_at = classified_at + make_interval(secs => :d) "
                "WHERE thread_id = :t"),
                {"b": before, "t": w.thread, "d": 0 if was_open else 1})
        acted = _row(db, w.box, w.thread).classified_at
        await _write_automated(db, w, status)
        wrote = _row(db, w.box, w.thread)
        assert wrote.status == status
        assert wrote.classified_at > acted
        if was_open and want:
            assert w.opinion() == (want, False)
            assert await _act_time(db, w) == (acted, acted)
        else:
            assert w.opinion() == (None, False)
            assert _before(db, w.thread) == before


@pytest.mark.parametrize("came", ["before", "after"])
@pytest.mark.parametrize("by", ["label_job", "sweep"])
async def test_a_newsletter_of_a_rule_stays_when_a_status_carries_an_act(
    db, monkeypatch, came, by,
):
    """(6905) The act took "Newsletter" off the thread, and the server refused. A
    rule then put one on a mail, and a rule wrote a status. A label job of the
    member sends the labels of the thread, or the sweep runs. That mail keeps its
    Newsletter, here and at the mail server. *came*: before or after the act."""
    from gateway.routes.email.automation import mark_done

    w = _fix_world(db, monkeypatch, flag="off")
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    w.server.remote[w.pmid] = {"FYI", "Newsletter"}
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, minutes=25)
        new = _comes(db, w, minutes=2 if came == "after" else 40,
                     labels=("Newsletter",))
        _set_labels(db, new, ["Newsletter"])
        _taken(db, new, minutes=2)
        await _write_automated(db, w, "AWAITING")
        assert w.opinion() == (["FYI", "Newsletter"], False)
        if by == "sweep":
            _age(db, w.thread, 25)
            assert await _sweep(w) == 1
        else:
            _set_labels(db, w.mail, ["FYI"])  # a late sync brought it back
            await mark_done.converge(w.server, w.box, w.thread)
        assert w.opinion()[1] is True
        assert _labels(db, new) == w.server.remote[
            _pmid(db, new)] == {"Newsletter"}
        assert "FYI" not in w.server.remote[w.pmid]


async def test_a_job_with_no_open_act_reads_no_label_at_the_server(
    db, monkeypatch,
):
    """(6905) No act is open, or the hold kept the row of the member. The job then
    reads nothing at the mail server, and it leaves the act to its own job."""
    w = _fix_world(db, monkeypatch, flag="on")
    async with _as_member(db, db.org_b):
        await w.fix("REPLY")
        await _replies(monkeypatch, w)
        assert _row(db, w.box, w.thread).status == "AWAITING"
        assert w.server.reads == []
        w.server.refuse_labels = True
        await _resolve(db, w.box, w.thread)
        w.server.refuse_labels = False
        stamp = _row(db, w.box, w.thread).classified_at
        await _replies(monkeypatch, w, "DONE")
        row = _row(db, w.box, w.thread)
        assert (row.status, row.classified_at) == ("DONE", stamp)
        assert w.server.reads == []


async def test_a_job_leaves_the_act_that_came_after_it(db, monkeypatch):
    """(6905) The member makes a new Fix while the reply job tells the server its
    labels, and that Fix is refused. The job reads nothing for it, also when the
    status is the same, and the Fix stays open for its own label job."""
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    real = w.server.set_labels

    async def first(pmid, add=None, remove=None) -> None:
        w.server.set_labels = real
        await real(pmid, add, remove)
        w.server.refuse_labels = True
        await w.fix("AWAITING_REPLY")

    async with _as_member(db, db.org_b):
        await _needs_reply_then_a_refused_fyi(db, w)
        w.server.set_labels = first
        await _replies(monkeypatch, w)
        w.server.refuse_labels = False
        row = _row(db, w.box, w.thread)
        assert (row.status, row.reason) == ("AWAITING", "Fix correction")
        assert w.server.reads == []
        assert "Needs Reply" in w.opinion()[0]
        await _stands(db, w)


async def test_a_job_that_keeps_a_done_leaves_the_repair_to_the_sweep(
    db, monkeypatch,
):
    """(6905) The tick was refused, and a rule writes FYI for a new mail. The Done
    stands, and the label step puts "FYI" on the new mail. The job puts no "Done"
    beside it on the old mail. The act stays open for the sweep, as before."""
    from gateway.routes.email.automation import runner

    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        race = _SendRace(db, monkeypatch, w, "rule_keeps", "never", "at_once")
        await race.refused("DONE")
        w.server.set_labels = race.real_send
        new = _comes(db, w, minutes=0)
        await runner._run_rules_job(w.box, 50, False, ME)
        assert _row(db, w.box, w.thread).status == "DONE"
        assert w.server.remote[_pmid(db, new)] == {"FYI"}
        assert "Done" not in w.server.remote[w.pmid]
        assert w.server.reads == []
        assert w.opinion() == (["Needs Reply"], False)
        await _stands(db, w)


@pytest.mark.parametrize("read_between", [True, False])
async def test_a_job_that_writes_the_replaced_label_known_limit(
    db, monkeypatch, read_between,
):
    """(6905) ⚠️ A KNOWN LIMIT. A rule writes the status whose label the refused act
    replaced, so the act ends. The old mail still wears that label, and the app
    shows it on the new mail only. After the reply, a full read of the old mail
    teaches it. A read of the old mail before the reply shows it in the app, and
    then the label step of the reply takes it off."""
    w = _fix_world(db, monkeypatch, flag="off")
    async with _as_member(db, db.org_b):
        await _needs_reply_then_a_refused_fyi(db, w)
        await _a_rule_takes(db, monkeypatch, w, answer="REPLY")
        assert w.opinion() == (None, False)
        if read_between:
            await w.sync()
        await _replies(monkeypatch, w)
        assert _row(db, w.box, w.thread).status == "AWAITING"
        await w.sync()
    assert _row(db, w.box, w.thread).status == (
        "AWAITING" if read_between else "NEEDS_REPLY")


async def test_a_job_keeps_a_new_token_after_a_stop(db, monkeypatch):
    """(6905) The mail server takes the labels of the job. Then a 401 makes the
    client refresh its token, and a 429 stops the repair. The new token is
    stored."""
    from gateway.routes.email.automation import label_settle

    w = _fix_world(db, monkeypatch, flag="off", older=1)
    token, stored = ["old"], []

    async def persist(*_a, **_kw) -> None:
        stored.append(token[0])

    async def refreshes(_pmid) -> None:
        token[0] = "new"
        raise _Answer(429)

    monkeypatch.setattr(label_settle, "_persist_rotated_creds", persist)
    async with _as_member(db, db.org_b):
        await _needs_reply_then_a_refused_fyi(db, w)
        monkeypatch.setattr(w.server, "message_labels", refreshes)
        monkeypatch.setattr(w.server, "credentials_dirty",
                            lambda: token[0] == "new", raising=False)
        monkeypatch.setattr(w.server, "export_credentials",
                            lambda: {"token": token[0]})
        await _replies(monkeypatch, w)
    assert stored == ["new"]
    assert w.opinion() == (["Needs Reply"], False)


async def test_a_refused_job_uses_no_try_of_the_sweep(db, monkeypatch):
    """(6905) The server refuses one sweep, and then the labels of eight jobs. The
    sweep has six tries for one act, and the jobs use none of them. When the
    server answers again, the next sweep takes the old label off and closes the
    act."""
    w = _fix_world(db, monkeypatch, flag="off", older=1)
    async with _as_member(db, db.org_b):
        await _needs_reply_then_a_refused_fyi(db, w, minutes=25)
        w.server.refuse_labels = True
        assert await _sweep(w) == 1
        assert _tries(db, w.thread) == (True, 1)
        for _ in range(8):
            await _replies(monkeypatch, w)
        w.server.refuse_labels = False
        assert _tries(db, w.thread) == (True, 1)
        _age(db, w.thread, 61)
        assert await _sweep(w) == 1
        assert "Needs Reply" not in w.server.remote[w.pmid]
        await _nothing_left(db, w)


async def test_a_new_done_of_a_job_takes_a_newsletter_off_known_limit(
    db, monkeypatch,
):
    """(6905) ⚠️ A KNOWN LIMIT. The refused act took "Newsletter" off. A rule put one
    on a new mail, and a job writes Done. Nothing stored tells that Done from one
    that a rule kept, so the list keeps the label. A label job of the member then
    takes it off the new mail at the mail server."""
    from gateway.routes.email.automation import mark_done

    w = _fix_world(db, monkeypatch, flag="off")
    _set_labels(db, w.mail, ["FYI", "Newsletter"])
    w.server.remote[w.pmid] = {"FYI", "Newsletter"}
    async with _as_member(db, db.org_b):
        await _refused_fix(db, w, minutes=25)
        new = _comes(db, w, minutes=2, labels=("Newsletter",))
        _set_labels(db, new, ["Newsletter"])
        _taken(db, new, minutes=2)
        await _write_automated(db, w, "DONE")
        await mark_done.converge(w.server, w.box, w.thread)
    assert "Newsletter" not in w.server.remote[_pmid(db, new)]


async def test_a_newsletter_at_the_server_after_a_job_known_limit(
    db, monkeypatch,
):
    """(6905) ⚠️ A KNOWN LIMIT, as before. The refused Fix took "Newsletter" off. The
    repair of the reply job takes the old status label off and leaves the
    Newsletter, because a rule can have put it there. The act is closed, so the
    next sync brings it back in the app and learns it."""
    w = _fix_world(db, monkeypatch, flag="off")
    _rule(db, w.box, "Newsletter", "Newsletter", None)
    async with _as_member(db, db.org_b):
        w.server.remote[w.pmid] = {"FYI", "Newsletter"}
        _set_labels(db, w.mail, ["FYI", "Newsletter"])
        await _refused_fix(db, w, minutes=1)
        await _replies(monkeypatch, w)
        assert w.server.remote[w.pmid] == {"Awaiting Reply", "Newsletter"}
        assert w.opinion()[1] is True
        await w.sync()
        await w.sync()
    assert "Newsletter" in _labels(db, w.mail)
    assert ("LABEL_ADDED", THEM, False) in _patterns(db, w.box)
