"""Automation · the labels of a thread after a status write, with no session
open across a provider call (WS-17 EM-T4a-3 PR 3).

Spec: ``email_app_master_plan.md`` §10.4.6, item 3. Five status writers use
this: ``replyzero._mark_thread_replied``,
``replyzero.apply_thread_status_correction``, the close of a task
(``replyzero.settle_closed_task``, task 6520), and since PR 5 the rules job and
the Reply Zero backfill (:func:`settle_step`). Each one commits its status row
first. Then :func:`settle_thread` works in rounds:

1. One short block locks the message rows, reads the status row, and sets the
   LOCAL labels to it. It returns what changed.
2. The provider gets those changes, with no session open.
3. A new short block looks again. While the labels differ from what the
   provider got, it sends the difference.

The normal case is one push and one look. With nothing to push there is no
second block. The loop has :data:`_ROUNDS` rounds at most, and it ends with no
error when two workers still disagree.

⚠️ This protects the labels against the writers that commit before the last
look. A label job that starts later, or that is slow at its sign-in, can still
write an older label after it. §10.4.6 of the spec lists each such order, under
"Known limits of PR 3", with the task that owns it.

**The status row decides, not the job.** Between two blocks another write can
change the thread. The job compares ``classified_at`` with the value of its
own write (:func:`_mirror_step`), so it does not put its own label over a newer
status that it can read. A look then sends the provider what changed.

**The lock comes before each read.** A read before the wait for a lock is old
when the lock arrives, so it must decide no label. The lock is
``mark_done._take_thread_rows``: each row of the thread with ``NOWAIT``, or
none. The other writers take the rows in other orders, and some hold them
across provider calls. A job that waits while it holds a row could deadlock with
them. This one holds nothing while it waits, so it is in no cycle.

The rule of the labels stays in ``replyzero._reconcile_thread_labels``. This
module reaches it through ``mark_done.settle_labels``.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from acb_common.db import BackgroundSlotTimeout
from gateway.routes.email.automation import mark_done, own_labels, stale_labels
from gateway.routes.email.core import (
    CLEANUP_CATEGORIES,
    _log,
    _persist_rotated_creds,
    _tenant_session,
)
from sqlalchemy import text
from sqlalchemy.exc import TimeoutError as PoolTimeout

#: A block got no database connection: the background gate stayed full (30 s),
#: or the pool did (10 s). Nothing of the block ran, so a second try is safe.
NO_CONNECTION = (BackgroundSlotTimeout, PoolTimeout)

#: The blocks of :func:`settle_thread`: one mirror, and two looks at most.
_ROUNDS = 3

#: The waits, in seconds, between the tries to lock the message rows, with no
#: session open. ``_reconcile_labels_bg`` holds its rows across its provider
#: calls until EM-T4a-4. Rows that nobody
#: holds wait 0 s. With no first block, no label of this job lands at all, so it
#: waits longest: 60 s at most. A look waits 15.5 s at most.
_FIRST_DELAYS: tuple[float, ...] = (0, 0.1, 0.4, 1, 2, 4, 8, 8, 8, 8, 10, 10.5)
_LOOK_DELAYS: tuple[float, ...] = (0, 0.5, 1, 2, 4, 8)

#: The same waits when a member waits for the answer: the Fix route. The proxy
#: ends a request at 30 s, so these waits must stay well under that. One first
#: block (7.5 s) and two looks (3 s each) wait 13.5 s at most, all together.
#: ⚠️ This is the label step only. The sign-in and each ``set_labels`` come on
#: top. So does ``correct_applied_labels`` in the second block of the route: it
#: waits for a busy row with no limit until task 599.
_MEMBER_FIRST_DELAYS: tuple[float, ...] = (0, 0.1, 0.4, 1, 2, 4)
_MEMBER_LOOK_DELAYS: tuple[float, ...] = (0, 0.5, 1, 1.5)

#: The labels that a status write can add or remove.
_LABELS = frozenset((*mark_done._CONVERSATION_LABELS, *CLEANUP_CATEGORIES))

#: The label of each status.
_STATUS_LABELS = {**mark_done._RESTORE_LABELS, "DONE": "Done"}

#: ``{message id: (provider message id, labels)}``.
_State = dict[str, tuple[str | None, frozenset[str]]]
#: ``[(provider message id, add, remove)]``.
_Push = list[tuple[str, list[str], list[str]]]


async def once_more[T](step: Callable[[], Awaitable[T]]) -> T:
    """Run a block that comes after an act, and try it once more when it got
    no connection (:data:`NO_CONNECTION`). The act is done by then, so one
    busy moment must not lose its record. Any other error passes up."""
    try:
        return await step()
    except NO_CONNECTION as exc:
        _log.warning("email.label_block_retry", error_type=type(exc).__name__)
        return await step()


@dataclass
class Mailbox:
    """The provider of one job, and the credentials that the job stored."""

    account_id: str
    #: None after a refused sign-in: a label step then stays local.
    provider: Any
    store: Any
    #: The credentials that :meth:`keep` wrote last.
    _written: str | None = field(default=None, repr=False)
    #: What :func:`settle_thread` told the provider. ``push.gone()`` is None
    #: when a message refused a label (task 6501).
    push: stale_labels.PushReport = field(
        default_factory=stale_labels.PushReport)

    async def sign_in(self) -> bool:
        """Authenticate with no session open. A rotated token is stored at
        once, so a later failure cannot lose it."""
        try:
            return bool(await self.provider.authenticate())
        finally:
            await self.keep()

    async def keep(self) -> None:
        """Store the credentials when a refresh changed them after the last
        write of this job. It opens no session with no change, and it never
        raises. A token that is not stored costs the member a new sign-in, so
        the log is an error."""
        if self.provider is None:
            return
        try:
            if not self.provider.credentials_dirty():
                return
            now = json.dumps(self.provider.export_credentials())
            if now == self._written:
                return

            async def _write() -> None:
                async with _tenant_session() as db:
                    await _persist_rotated_creds(
                        db, self.store, self.account_id, self.provider)

            await once_more(_write)
            self._written = now
        except Exception as exc:
            # The type only: the text can hold a token.
            _log.error("email.label_creds_lost", account_id=self.account_id,
                       error_type=type(exc).__name__)


async def status_stamp(db: Any, account_id: str, thread_id: str) -> Any:
    """``classified_at`` of the status row, or None for no row. Each write of
    the status sets it, so it names one write. Right after a write in the same
    block it is the value of that write, or of the row that a hold kept."""
    row = await _status_row(db, account_id, thread_id)
    return getattr(row, "classified_at", None)


@dataclass(frozen=True)
class LabelStep:
    """The labels that a committed status write of a job still needs."""

    thread_id: str
    status: str
    label: str
    written_at: Any


async def label_step(
    db: Any, account_id: str, thread_id: str, label: str,
) -> LabelStep:
    """The step of the status that this block just wrote. Read it in the same
    block, and give it to :func:`settle_step` after the commit."""
    row = await _status_row(db, account_id, thread_id)
    return LabelStep(thread_id, getattr(row, "status", "") or "", label,
                     getattr(row, "classified_at", None))


async def settle_step(mailbox: Mailbox, step: LabelStep | None) -> None:
    """The label step of a job after its block committed, with no session open
    (EM-T4a-3 PR 5). It never raises: the status stands, and the job goes on
    to the next mail."""
    if step is None:
        return
    try:
        await settle_thread(
            mailbox, step.thread_id, status=step.status, label=step.label,
            written_at=step.written_at)
        await push_carried(mailbox, step.thread_id, step.label)
    except Exception as exc:
        _log.warning("email.project_labels_failed",
                     account_id=mailbox.account_id, thread_id=step.thread_id,
                     error_type=type(exc).__name__)


async def push_carried(mailbox: Mailbox, thread_id: str, label: str) -> None:
    """After the label step of a job that wrote the status of *label* over an open
    act (task 6905, ``stale_labels.carry_sql``). The label step sent what changed
    in the app, and an old label at the mail server shows no difference there. So
    this runs the sweep for the one thread now. It closes the act when each
    message answers. Else the act stays open for a later sweep.

    Nothing for a status that is not open. Nothing for an act that no job wrote
    over, such as a newer one or a held one: it has a label job of its own. And
    nothing for a Done that the write kept, while the label step put *label* on
    the thread: the sweep does that one later, as before. It uses no
    try of the sweep. It never raises. With the flag off it reads nothing."""
    if mailbox.provider is None or not stale_labels.stale_label_on():
        return
    # The sweep imports this module too.
    from gateway.routes.email.automation import label_sweep

    try:
        async with _tenant_session() as db:
            act = await stale_labels._act_of(db, mailbox.account_id, thread_id)
        if (act is not None and act.open and act.act_at != act.classified_at
                and _STATUS_LABELS.get(act.status) == label):
            try:
                await label_sweep._push_thread(
                    mailbox.provider, mailbox.account_id, act, count=False)
            finally:  # a 401 can bring a new token before a stop
                await mailbox.keep()
    except Exception as exc:
        _log.warning("email.label_carry_not_pushed",
                     account_id=mailbox.account_id, thread_id=thread_id,
                     error_type=type(exc).__name__)


async def _status_row(db: Any, account_id: str, thread_id: str) -> Any:
    return (await db.execute(text(
        "SELECT status, reason, classified_at FROM email_thread_status "
        "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid"
    ), {"aid": account_id, "tid": thread_id})).fetchone()


async def _labels_of(db: Any, account_id: str, thread_id: str) -> _State:
    rows = (await db.execute(text(
        "SELECT id, provider_message_id, categories FROM email_messages "
        "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid"
    ), {"aid": account_id, "tid": thread_id})).fetchall()
    return {str(r.id): (r.provider_message_id, frozenset(
        lab for lab in (r.categories or []) if lab in _LABELS)) for r in rows}


async def _apply(
    db: Any, account_id: str, thread_id: str, row: Any,
    status: str, label: str, written_at: Any,
) -> None:
    """Set the local labels for the status row *row*. The block holds the
    message rows, and it read *row* after it got them.

    - The row is still the one of this job, or there is no row: *label* goes
      on the thread, as before the split. The same for a newer automated write
      of the same status.
    - A closed task wrote it later (``tasks/email_link.py``). This sets "Done".
      The label step of the tick does the same after its commit (task 6520).
      But it is best effort: a restart of the gateway or a refused sign-in
      loses it. "Done" is right in each case, so this job does not wait for it.
    - The member wrote it later. A write of the member starts a label job of
      its own, so this changes nothing. One exception: a held thread gets
      "Done", because the job of the click leaves the rows to the writer that
      held them.
    - An automated write came later with another status. Some of these writes
      bring no label: a filed thread, mail that no conversation rule matched,
      or Auto-run off. So this takes off each label that the new status does
      not allow, and it adds none. The label that the new status needs stays.

    It leaves no note (``told=False``), because :func:`_mirror_step` does."""
    if (row is None or getattr(row, "classified_at", None) == written_at
            or (row.status == status
                and row.reason not in mark_done.STATUS_REASONS_WITH_LABELS)):
        await mark_done.settle_labels(
            db, account_id, thread_id, label, told=False)
    elif row.reason in mark_done.STATUS_REASONS_WITH_LABELS:
        # A reopen with the flag off keeps the reason of the task, so the
        # status decides too.
        closed = row.status == "DONE" and row.reason == mark_done.TASK_DONE_REASON
        if closed or await mark_done.thread_is_held(db, account_id, thread_id):
            await mark_done.settle_labels(
                db, account_id, thread_id, "Done", told=False)
    else:
        await mark_done.strip_labels(
            db, account_id, thread_id, _STATUS_LABELS.get(row.status))


async def _mirror_step(
    account_id: str, thread_id: str, status: str, label: str, written_at: Any,
    told: bool = False,
) -> tuple[_State, _State] | None:
    """One block: lock the message rows, then read, then set the local labels.
    Returns the labels before and after, or None when another writer holds a
    row.

    ⚠️ The lock is the first statement. Each read after it sees what the last
    holder committed, its status row too (READ COMMITTED). While the block
    holds the rows, no other writer changes a label of the thread.

    *told*: the provider hears what changed here, right after the block. So the
    block leaves a note of it for the label learner (``own_labels``)."""
    async with _tenant_session() as db:
        if not await mark_done._take_thread_rows(db, account_id, thread_id):
            return None
        before = await _labels_of(db, account_id, thread_id)
        row = await _status_row(db, account_id, thread_id)
        await _apply(
            db, account_id, thread_id, row, status, label, written_at)
        after = await _labels_of(db, account_id, thread_id)
        if told:
            await own_labels.note_all(db, {
                mid: (labels - before[mid][1], before[mid][1] - labels)
                for mid, (pmid, labels) in after.items()
                if pmid and mid in before})
        return before, after


def _difference(old: _State, new: _State, told: _State | None = None) -> _Push:
    """What turns the labels *old* into *new*, for each message of *new*. A
    message that *old* does not know arrived between the two reads. It counts
    as one with no labels, so each label that it has now is sent. An add that
    the provider has already changes nothing there.

    *told* is what this job sent before. When *old* differs from it, another
    writer changed the message, and nobody knows which push landed last. So an
    add goes out unless both have the label, and a removal when one has it."""
    push: _Push = []
    for mid, (pmid, labels) in new.items():
        if not pmid:
            continue
        had = [state[mid][1] for state in (old, told or {}) if mid in state]
        add = labels - frozenset.intersection(*had) if had else labels
        remove = frozenset().union(*had) - labels
        if add or remove:
            push.append((pmid, sorted(add), sorted(remove)))
    return push


async def _when_free[T](
    step: Callable[[], Awaitable[T | None]], delays: tuple[float, ...],
) -> T | None:
    """Run *step* until it gets the message rows. It sleeps with no session
    open. None when they stay busy after the last of *delays*."""
    for delay in delays:
        if delay:
            await asyncio.sleep(delay)
        got = await step()
        if got is not None:
            return got
    return None


async def settle_thread(
    mailbox: Mailbox, thread_id: str, *, status: str, label: str,
    written_at: Any, member_waits: bool = False,
) -> bool:
    """Put the labels of a committed status write on the thread, here first and
    then at the provider. *written_at* is :func:`status_stamp` of that write.
    False when the local labels could not be set, because another writer held a
    message row for the whole wait. *member_waits* takes the short waits
    (:data:`_MEMBER_FIRST_DELAYS`), for a request that a member waits for.

    A message that the provider refuses is skipped, and the others go on. Its
    local label stays, as before the split. ``mailbox.push`` counts it, and one
    ``email.label_push_refused`` line names the mailbox and the thread. With no
    provider (a refused sign-in of the backfill), only the local labels change.

    A block that gets no connection passes its error up: the first one after
    one retry. The status row is committed by then, so the caller must not report it as lost. A look that
    fails raises nothing, because the local labels are set by then.

    ⚠️ A look that gives up can leave the provider wrong. A writer that holds
    the rows can send its labels BEFORE a push of this job lands. When it then
    holds the rows for longer than the look waits, nobody corrects this push,
    and the provider shows both labels until the next change. The log
    ``email.label_look_gave_up`` names the thread. The other known wrong ends
    are in §10.4.6 of the spec."""
    account_id = mailbox.account_id
    mailbox.push = stale_labels.PushReport()  # one report for each thread
    first_delays, look_delays = (
        (_MEMBER_FIRST_DELAYS, _MEMBER_LOOK_DELAYS) if member_waits
        else (_FIRST_DELAYS, _LOOK_DELAYS))

    async def _step() -> tuple[_State, _State] | None:
        return await _mirror_step(
            account_id, thread_id, status, label, written_at,
            mailbox.provider is not None)

    first = await _when_free(lambda: once_more(_step), first_delays)
    if first is None:
        _log.warning("email.label_rows_busy", account_id=account_id,
                     thread_id=thread_id)
        return False
    if mailbox.provider is None:
        return True
    try:
        await _push_rounds(mailbox, thread_id, first, _step, look_delays)
    finally:
        if mailbox.push.refused:
            _log.warning("email.label_push_refused", account_id=account_id,
                         thread_id=thread_id, count=mailbox.push.refused)
    return True


async def _push_rounds(
    mailbox: Mailbox, thread_id: str, first: tuple[_State, _State],
    step: Callable[[], Awaitable[tuple[_State, _State] | None]],
    look_delays: tuple[float, ...],
) -> None:
    """The pushes and the looks of :func:`settle_thread`, after its first
    block. ``mailbox.push`` holds what the provider took."""
    account_id, report = mailbox.account_id, mailbox.push
    before, here = first
    told: _State | None = None
    for turn in range(1, _ROUNDS + 1):
        push = _difference(before, here, told)
        report.worn = set().union(
            *(labels for pmid, labels in here.values() if pmid))
        if not push:
            return
        for pmid, add, remove in push:
            try:  # best effort, each message
                await mailbox.provider.set_labels(pmid, add=add, remove=remove)
                report.removed.update(remove)
            except Exception:
                report.refused += 1
        await mailbox.keep()
        told = here
        if turn == _ROUNDS:
            _log.info("email.label_rounds_spent", account_id=account_id,
                      thread_id=thread_id)
            return
        why = "rows_busy"
        try:
            looked = await _when_free(step, look_delays)
        except Exception as exc:
            looked, why = None, type(exc).__name__
        if looked is None:
            _log.warning("email.label_look_gave_up", account_id=account_id,
                         thread_id=thread_id, why=why)
            return
        before, here = looked
