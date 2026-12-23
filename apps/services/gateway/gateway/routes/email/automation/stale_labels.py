"""A label that a sync brings back after an act of the member (WS-17, task
6501).

Spec: ``email_app_master_plan.md`` §6.6, "A read that is older than the push".
Dark behind ``EMAIL_STALE_LABEL_ORGS``. With the flag off, nothing here reads,
writes or locks anything, and each statement of an act is the one of before.

The member sets the status of a thread: a Fix, a dismiss, a Done, a reopen, a
move back, or the tick of a task. The status and the local label change first,
and the mail server hears later. A sync that read the mail before that brings
the old label back. The label learner cannot tell it from a member who put the
old label on in the mail client, so it undid the act.

The status row now holds what decides it:

- ``labels_before``: the conversation labels that the act replaced
  (:func:`before_act`).
- ``labels_pushed_at``: the act stores its own ``classified_at`` here, in the
  same statement. A later time is the end of the push (:func:`mark_pushed`).

Each status write sets a new ``classified_at``. So the two columns count only
while ``labels_pushed_at >= classified_at``. A later write of anyone ends them,
also of older code and with the flag off, and it does not name them. EQUAL
means that the push did not finish.

**The verdict** (:func:`settle_stale`). A label that came back is stale only
when it is in ``labels_before``, AND the push did not finish or the sync
started before its end. So a third label always wins, and so does the old label
in a sync that started after the push. A stale label teaches nothing. The local
labels go right again, and the mail server hears nothing from here.

Each time is the ``now()`` of the database, so no process clock takes part.

⚠️ ``mark_done`` and ``replyzero`` import this module, so this module imports
``mark_done`` inside its functions only.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from gateway.routes.email.core import _log, _savepoint, _tenant_session
from sqlalchemy import text

_FOLLOW_UP = "Follow-up"

#: How long :func:`mark_pushed` waits for the status row. The Fix route waits
#: for it, and a rules job can hold the row across its provider calls. A writer
#: that holds it that long replaces the act, so the mark is then worth nothing.
_MARK_LOCK_MS = 2000

#: The waits, in seconds, between the tries to lock the message rows for the
#: local repair. The sync holds its mailbox lock meanwhile, so they are short.
_REPAIR_DELAYS: tuple[float, ...] = (0, 0.2, 0.5, 1)


def stale_label_on(org: object = None) -> bool:
    """True when ``EMAIL_STALE_LABEL_ORGS`` names *org*. THE reader.

    A comma list of organization ids, or ``*``. Empty is off, the default. It
    reads the settings at each call, so a flag reload applies with no restart.
    *org* defaults to the bound tenant (R5). It fails closed."""
    try:
        from acb_common import get_settings
        from acb_common.assistant_profile import _parse_orgs

        orgs = _parse_orgs(
            str(getattr(get_settings(), "email_stale_label_orgs", "") or ""),
            star=True)
        if not orgs or "*" in orgs:
            return bool(orgs)
        if org is None:
            from acb_common.db import current_tenant

            org = current_tenant()
        return str(org or "").strip().lower() in orgs
    except Exception:
        return False


# ── The writes ───────────────────────────────────────────────────────────────

def _label_of(status: str) -> str | None:
    from gateway.routes.email.automation import mark_done

    return {**mark_done._RESTORE_LABELS, "DONE": "Done"}.get(status)


#: The stamp of the act, and each label that a message of the thread wears.
_NOW_SQL = """
    SELECT now() AS at,
           ARRAY(SELECT DISTINCT unnest(categories) FROM email_messages
                  WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid
           ) AS labels
"""


@dataclass(frozen=True)
class Memory:
    """What an act adds to ITS OWN status statement. Empty with the flag off,
    so the statement is then the one of before.

    ⚠️ Never write the two columns with a second UPDATE in the same transaction.
    Postgres checks the foreign keys again when a transaction updates its own
    new row, and that locks the mailbox row and the organization row."""

    #: For a SET list, an INSERT column list and its VALUES. Each one starts
    #: with a comma, or it is empty.
    sets: str = ""
    cols: str = ""
    vals: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    #: ``classified_at`` of the act: the ``now()`` of its transaction.
    written_at: Any = None


async def before_act(
    db: Any, account_id: str, thread_id: str, status: str,
    *, follow_up: bool = False,
) -> Memory:
    """Read the labels that this act of the member replaces. Call it in the
    block of the act, right BEFORE the write of the status, and add the result
    to that statement. With the flag off it runs no statement.

    *follow_up* says that the act keeps "Follow-up". The labels of an earlier
    act whose push did not finish stay in the list. A label that the act sets
    is never in it.

    ⚠️ It locks the status row first, so it can wait for another writer of that
    row, for as long as the write of the act would. The labels are then the
    ones that the other writer left. It runs in a savepoint, and a fault is
    logged: the act of the member must stand."""
    if not stale_label_on():
        return Memory()
    from gateway.routes.email.automation import mark_done

    label = _label_of(status)
    keep = {label} if label else set()
    if follow_up or label == "Awaiting Reply":
        keep.add(_FOLLOW_UP)
    params = {"aid": account_id, "tid": thread_id}
    try:
        async with _savepoint(db):
            row = (await db.execute(text(
                "SELECT labels_before, labels_pushed_at = classified_at AS open "
                "FROM email_thread_status "
                "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
                "FOR NO KEY UPDATE"), params)).fetchone()
            now = (await db.execute(text(_NOW_SQL), params)).one()
    except Exception as exc:
        _log.warning("email.stale_label_remember_failed",
                     account_id=account_id, error=str(exc)[:160])
        return Memory()
    before = set(now.labels) & set(mark_done._CONVERSATION_LABELS)
    if row is not None and row.open:
        before |= set(row.labels_before or ())
    return Memory(
        sets=(", labels_before = CAST(:labels_before AS text[]), "
              "labels_pushed_at = now()"),
        cols=", labels_before, labels_pushed_at",
        vals=", CAST(:labels_before AS text[]), now()",
        params={"labels_before": sorted(before - keep)}, written_at=now.at)


@dataclass
class PushReport:
    """What one label job told the provider."""

    #: The calls that the provider refused.
    refused: int = 0
    #: The labels that a call took off, and the ones that a message wears now.
    removed: set[str] = field(default_factory=set)
    worn: set[str] = field(default_factory=set)

    def gone(self) -> set[str] | None:
        """The labels that the provider shows no more, or None when it refused
        a call."""
        return None if self.refused else self.removed - self.worn


class WatchedProvider:
    """*provider* with a :class:`PushReport` of its ``set_labels`` calls, for
    the reconcile, which hides each refusal."""

    def __init__(self, provider: Any) -> None:
        self._provider = provider
        self.report = PushReport()

    async def set_labels(
        self, pmid: str, add: list[str] | None = None,
        remove: list[str] | None = None,
    ) -> None:
        try:
            await self._provider.set_labels(pmid, add=add, remove=remove)
        except Exception:
            self.report.refused += 1
            raise
        self.report.removed.update(remove or ())
        self.report.worn.update(add or ())


async def mark_pushed(
    account_id: str, thread_id: str, written_at: Any,
    gone: Iterable[str] | None,
) -> None:
    """The push of the act of *written_at* ended. *gone* is
    :meth:`PushReport.gone`. Call it with no session open, after the last
    provider call. Best effort. With the flag off it opens no session.

    - The stamp: a newer act has another ``classified_at``, so the late push of
      an older act marks nothing.
    - The proof: each label of ``labels_before`` must be gone. A job that sends
      a difference sends nothing for a label that an earlier push left behind,
      so its own success does not prove that one."""
    if written_at is None or gone is None or not stale_label_on():
        return
    try:
        async with _tenant_session() as db:
            await db.execute(text(
                f"SET LOCAL lock_timeout = {_MARK_LOCK_MS}"))
            await db.execute(text(
                "UPDATE email_thread_status SET labels_pushed_at = "
                "GREATEST(now(), classified_at + interval '1 microsecond') "
                "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
                "AND classified_at = CAST(:at AS timestamptz) "
                "AND labels_pushed_at = classified_at "
                "AND labels_before <@ CAST(:gone AS text[])"
            ), {"aid": account_id, "tid": thread_id, "at": written_at,
                "gone": sorted(gone)})
    except Exception as exc:
        _log.warning("email.stale_label_mark_failed", account_id=account_id,
                     error_type=type(exc).__name__)


# ── The verdict of a sync ────────────────────────────────────────────────────

#: The rows whose LAST write is an act with labels, and whose push did not
#: finish, or finished after ``:started``. A read with no known start counts as
#: a new one.
_OPEN_SQL = """
    SELECT s.thread_id, s.status, s.classified_at, s.labels_before
      FROM email_thread_status s
     WHERE s.account_id = CAST(:aid AS uuid) AND s.thread_id = ANY(:tids)
       AND s.labels_before IS NOT NULL
       AND s.labels_pushed_at >= s.classified_at
       AND (s.labels_pushed_at = s.classified_at
            OR CAST(:started AS timestamptz) < s.labels_pushed_at)
"""


def _low(labels: Iterable[Any] | None) -> set[str]:
    return {str(lab).strip().lower() for lab in (labels or [])}


async def settle_stale(
    account_id: str, changes: list, started_at: datetime | None,
) -> list:
    """Take each stale label out of *changes*, the ``(message, old labels)``
    pairs of a sync that started at *started_at*. Returns what the learner may
    learn from. With the flag off it reads nothing and returns *changes*.

    - Only stale labels came back on a thread: its pairs go, and its local
      labels go right again (:func:`_put_back`).
    - A third label came back too: the member chose it. The learner gets the
      pairs with no sign of the stale label.

    The label of the status now is never in ``labels_before``. A fault of the
    read leaves the learner as before."""
    if not changes or not stale_label_on():
        return changes
    from gateway.routes.email.automation import mark_done

    came: dict[str, set[str]] = {}
    for message, old in changes:
        thread_id = getattr(message, "thread_id", None)
        back = ((_low(getattr(message, "categories", None)) - _low(old))
                & mark_done._CONVERSATION_LOWER)
        if thread_id and back:
            came.setdefault(thread_id, set()).update(back)
    if not came:
        return changes
    try:
        async with _tenant_session() as db:
            rows = (await db.execute(text(_OPEN_SQL), {
                "aid": account_id, "tids": sorted(came),
                "started": started_at})).fetchall()
    except Exception as exc:
        _log.warning("email.stale_label_read_failed", account_id=account_id,
                     error=str(exc)[:160])
        return changes

    whole: set[str] = set()
    hidden: dict[str, set[str]] = {}
    for row in rows:
        stale = came[row.thread_id] & _low(row.labels_before)
        if not stale:
            continue
        # The label of the status now is no news, and "Follow-up" names no
        # status. So neither is a choice of a third label.
        known = {(_label_of(row.status) or "").lower(), _FOLLOW_UP.lower()}
        if came[row.thread_id] - stale - known:
            hidden[row.thread_id] = stale
        else:
            whole.add(row.thread_id)
            await _put_back(account_id, row.thread_id, row.classified_at)
    if whole or hidden:
        _log.info("email.stale_labels", account_id=account_id,
                  threads=len(whole), beside_a_new_one=len(hidden))
    return [
        (message, [*(old or []), *sorted(hidden.get(tid, ()))])
        for message, old in changes
        if (tid := getattr(message, "thread_id", None)) not in whole]


async def _put_back(account_id: str, thread_id: str, written_at: Any) -> None:
    """Put the labels of the act of *written_at* on the LOCAL rows again. The
    mail server hears nothing. A newer write of the status owns the labels, so
    this then does nothing. Best effort: it gives up on a busy thread."""
    from gateway.routes.email.automation import mark_done

    try:
        for delay in _REPAIR_DELAYS:
            if delay:
                await asyncio.sleep(delay)
            async with _tenant_session() as db:
                if not await mark_done._take_thread_rows(
                        db, account_id, thread_id):
                    continue
                row = (await db.execute(text(
                    "SELECT status, reason FROM email_thread_status "
                    "WHERE account_id = CAST(:aid AS uuid) "
                    "AND thread_id = :tid "
                    "AND classified_at = CAST(:at AS timestamptz)"
                ), {"aid": account_id, "tid": thread_id,
                    "at": written_at})).fetchone()
                label = _label_of(row.status) if row is not None else None
                if label:
                    await mark_done.settle_labels(
                        db, account_id, thread_id, label, follow_up=(
                            row.reason == mark_done.RESTORED_FOLLOW_UP_REASON))
                return
        _log.info("email.stale_label_rows_busy", account_id=account_id)
    except Exception as exc:
        _log.warning("email.stale_label_repair_failed", account_id=account_id,
                     error=str(exc)[:160])
