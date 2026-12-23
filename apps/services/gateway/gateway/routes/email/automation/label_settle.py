"""Automation · the labels of a thread after a status write, with no session
open across a provider call (WS-17 EM-T4a-3 PR 3).

Spec: ``email_app_master_plan.md`` §10.4.6, item 3. Two status writers use
this: ``replyzero._mark_thread_replied`` and
``replyzero.apply_thread_status_correction``. Each one commits its status row
first. Then :func:`settle_thread` works in rounds:

1. One short block locks the message rows, reads the status row, and sets the
   LOCAL labels to it. It returns what changed.
2. The provider gets those changes, with no session open.
3. A new short block looks again. While the labels differ from what the
   provider got, it sends the difference.

The normal case is one push and one look. With nothing to push there is no
second block. The loop has :data:`_ROUNDS` rounds at most, and it ends with no
error when two workers still disagree.

**The status row decides, not the job.** Between two blocks another write can
change the thread. The job compares ``classified_at`` with the value of its
own write (:func:`_mirror_step`), so an older result never replaces the labels
of a newer one here. The look puts the provider right.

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
import contextlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from acb_common.db import BackgroundSlotTimeout
from gateway.routes.email.automation import mark_done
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
#: session open. The rules job holds its rows across its provider calls until
#: EM-T4a-3 PR 5, and ``_reconcile_labels_bg`` until EM-T4a-4. Rows that nobody
#: holds wait 0 s. The first block is the only one that sets the labels, so it
#: waits 60 s at most. A look waits 15.5 s at most.
_FIRST_DELAYS: tuple[float, ...] = (0, 0.1, 0.4, 1, 2, 4, 8, 8, 8, 8, 10, 10.5)
_LOOK_DELAYS: tuple[float, ...] = (0, 0.5, 1, 2, 4, 8)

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
    provider: Any
    store: Any
    #: The credentials that :meth:`keep` wrote last.
    _written: str | None = field(default=None, repr=False)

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
    - The member wrote it later. Each write of the member brings its own
      labels in its own job, so this changes nothing. One exception: a held
      thread gets "Done", because the job of the click leaves the rows to the
      writer that held them.
    - An automated write came later with another status. Some of these writes
      bring no label: a filed thread, mail that no conversation rule matched,
      or Auto-run off. So this takes off each label that the new status does
      not allow, and it adds none. The label that the new status needs stays.
    """
    if (row is None or getattr(row, "classified_at", None) == written_at
            or (row.status == status
                and row.reason not in mark_done.STATUS_REASONS_WITH_LABELS)):
        await mark_done.settle_labels(db, account_id, thread_id, label)
    elif row.reason in mark_done.STATUS_REASONS_WITH_LABELS:
        if await mark_done.thread_is_held(db, account_id, thread_id):
            await mark_done.settle_labels(db, account_id, thread_id, "Done")
    else:
        await mark_done.strip_labels(
            db, account_id, thread_id, _STATUS_LABELS.get(row.status))


async def _mirror_step(
    account_id: str, thread_id: str, status: str, label: str, written_at: Any,
) -> tuple[_State, _State] | None:
    """One block: lock the message rows, then read, then set the local labels.
    Returns the labels before and after, or None when another writer holds a
    row.

    ⚠️ The lock is the first statement. Each read after it sees what the last
    holder committed, its status row too (READ COMMITTED). While the block
    holds the rows, no other writer changes a label of the thread."""
    async with _tenant_session() as db:
        if not await mark_done._take_thread_rows(db, account_id, thread_id):
            return None
        before = await _labels_of(db, account_id, thread_id)
        row = await _status_row(db, account_id, thread_id)
        await _apply(
            db, account_id, thread_id, row, status, label, written_at)
        return before, await _labels_of(db, account_id, thread_id)


def _difference(old: _State, new: _State) -> _Push:
    """What turns the labels *old* into *new*, for each message of *new*. A
    message that *old* does not know arrived later, and it is left out."""
    push: _Push = []
    for mid, (pmid, labels) in new.items():
        if not pmid or mid not in old:
            continue
        had = old[mid][1]
        if had != labels:
            push.append((pmid, sorted(labels - had), sorted(had - labels)))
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
    written_at: Any,
) -> bool:
    """Put the labels of a committed status write on the thread, here first and
    then at the provider. *written_at* is :func:`status_stamp` of that write.
    False when the local labels could not be set, because another writer held a
    message row for the whole wait.

    A message that the provider refuses is skipped, and the others go on. Its
    local label stays, as before the split. A block that gets no connection
    passes its error up: the first one after one retry. The status row is
    committed by then, so the caller must not report it as lost. A look that
    fails raises nothing, because the local labels are right by then.

    ⚠️ One case leaves the provider wrong. A writer that holds the rows can
    send its labels BEFORE a push of this job lands. When it then holds the rows
    for longer than the look waits, nobody corrects this push, and the provider
    shows both labels until the next change. The log
    ``email.label_look_gave_up`` names the thread."""
    account_id = mailbox.account_id

    async def _step() -> tuple[_State, _State] | None:
        return await _mirror_step(
            account_id, thread_id, status, label, written_at)

    first = await _when_free(lambda: once_more(_step), _FIRST_DELAYS)
    if first is None:
        _log.warning("email.label_rows_busy", account_id=account_id,
                     thread_id=thread_id)
        return False
    there, here = first
    for turn in range(1, _ROUNDS + 1):
        push = _difference(there, here)
        if not push:
            return True
        for pmid, add, remove in push:
            with contextlib.suppress(Exception):  # best effort, each message
                await mailbox.provider.set_labels(pmid, add=add, remove=remove)
        await mailbox.keep()
        there = here
        if turn == _ROUNDS:
            _log.info("email.label_rounds_spent", account_id=account_id,
                      thread_id=thread_id)
            return True
        why = "rows_busy"
        try:
            looked = await _when_free(_step, _LOOK_DELAYS)
        except Exception as exc:
            looked, why = None, type(exc).__name__
        if looked is None:
            _log.warning("email.label_look_gave_up", account_id=account_id,
                         thread_id=thread_id, why=why)
            return True
        # A message that arrived since the push has the labels of its sync, so
        # only what this look changed on it is news for the provider.
        before, here = looked
        there = {**before, **there}
    return True
