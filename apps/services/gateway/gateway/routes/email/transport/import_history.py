"""Transport · the mail history of a mailbox (WS-17 HIST-2, task 5263).

``POST /email/accounts/{account_id}/import/extend`` moves the start of the
window of a mailbox earlier. The scheduler then reads the older mail in the
history phase. ``POST /email/accounts/{account_id}/import/stop`` ends that
run. Spec: ``email_app_master_plan.md`` §14.4.5b. Owner decision D-EM-74.

The rules of this module:

* While ``EMAIL_HISTORY_EXTEND`` is off, both routes answer 404 and open no
  session (``window_policy.history_on``).
* :func:`extend_window` is the ONE function that checks and writes an
  extend. The POST calls it, and so does ``PATCH /email/accounts/{id}`` with
  ``import_months`` while the flag is on.
* The owner read runs first, through ``mailbox_predicate``. A mailbox of
  another member, or of another organization, is 404. The tenant and the
  member come from the session, never from the request.
* The bound is ``window_policy.window_max_days(None)``. A start past it
  answers 409, and a start more than ``MAX_WINDOW_DAYS`` back answers 422.
* The write holds the mailbox lock (``scheduler.hold_mailbox``), which it
  takes with no session open. One UPDATE writes every column of §14.4.5b.
  It never writes ``initial_sync_done``.
* Stop takes no lock, so it works during a share. Its UPDATE and each batch
  of the run hold ``WHERE import_phase = 'history'``, so the first writer
  wins.

The one history predicate is ``import_window.history_sql``. This module
writes the two columns that it reads, and holds no copy of it.

Fences: ``tests/unit/test_email_history_extend.py`` and
``tests/unit/test_email_history_extend_r8.py`` (R8).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, NoReturn

from acb_auth import UserContext, get_current_user
from email_ingestion import window_policy
from email_ingestion.import_window import (
    DAYS_PER_MONTH,
    MAX_WINDOW_DAYS,
    cut_start_sql,
    sync_floor,
)
from email_ingestion.storage import at_limit
from fastapi import Depends, HTTPException
from gateway.routes.email.account_ref import resolve_account_filter
from gateway.routes.email.core import _log, _tenant_session, router
from gateway.routes.email.mailbox_access import mailbox_predicate
from gateway.routes.email.transport.storage import (
    REMOVAL_BUSY_DETAIL,
    REMOVAL_LOCK_WAIT_S,
)
from pydantic import BaseModel, StrictInt
from sqlalchemy import text

__all__ = ["EXTEND_MAX_MONTHS", "extend_window"]

#: The longest preset of an extend, in months of 30 days (D-EM-74).
EXTEND_MAX_MONTHS = 24

ONE_START_DETAIL = "Send months or since, and not both."
MONTHS_DETAIL = f"months is a whole number from 1 to {EXTEND_MAX_MONTHS}."
FUTURE_DETAIL = "The start date is in the future."
TOO_OLD_DETAIL = "The start date is more than 24 months back."
NOT_YET_DETAIL = "This window is not available yet."
NOT_EARLIER_DETAIL = "The new start must be earlier than the current start."
NOT_READY_DETAIL = "The first import of this mailbox is not done yet."
OPEN_RUN_DETAIL = "Older mail is still coming in. Stop it first."
FULL_DETAIL = "This mailbox is at its storage limit. Remove older mail first."
NO_RUN_DETAIL = "No import of older mail is running."
CHANGED_DETAIL = "The mailbox changed while it was busy. Try again."


class ExtendRequest(BaseModel):
    """The body of the extend: ``months`` (1 to 24) or ``since``."""

    months: StrictInt | None = None
    since: date | None = None


class HistoryStateModel(BaseModel):
    """The window of a mailbox after an extend or a Stop."""

    account_id: str
    import_since: str | None = None
    import_phase: str | None = None
    import_reached_at: str | None = None
    import_count: int | None = None


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def _start_of(months: int | None, since: date | None, now: datetime) -> datetime:
    """The new start of a request. 422 for a request of the wrong shape."""
    if (months is None) == (since is None):
        raise HTTPException(status_code=422, detail=ONE_START_DETAIL)
    if months is not None:
        if isinstance(months, bool) or not 1 <= months <= EXTEND_MAX_MONTHS:
            raise HTTPException(status_code=422, detail=MONTHS_DETAIL)
        return now - timedelta(days=DAYS_PER_MONTH * months)
    assert since is not None
    if since > now.date():
        raise HTTPException(status_code=422, detail=FUTURE_DETAIL)
    return datetime(since.year, since.month, since.day, tzinfo=UTC)


def _check_bound(start: datetime, now: datetime) -> None:
    """422 past 24 months, and 409 past the bound of today."""
    back = (now.date() - start.date()).days
    if back > MAX_WINDOW_DAYS:
        raise HTTPException(status_code=422, detail=TOO_OLD_DETAIL)
    if back > window_policy.window_max_days(None):
        raise HTTPException(status_code=409, detail=NOT_YET_DETAIL)


def current_start(row: Any, now: datetime) -> datetime:
    """The start of the mail that the mailbox holds today: ``import_since``,
    or for a row with ``import_since`` NULL the floor of its sync
    (``sync_floor``, 180 days or the chosen window). An extend must start
    earlier than this, so it never makes the window smaller (agent decision
    2026-12-05, task 5263, review)."""
    if row.import_since is not None:
        return row.import_since
    return sync_floor(since=None, import_since=None, now=now,
                      max_days=window_policy.window_max_days(row))


def _check_state(row: Any, start: datetime, now: datetime) -> None:
    """The refusals that read the account row (§14.4.5b).

    The phase ``limit`` is a first import that the storage limit stopped, and
    ``awaiting_range`` waits for the confirm of EM-S6. Both count as a first
    import that is not done. ``history`` is a run that is open."""
    if start >= current_start(row, now):
        raise HTTPException(status_code=422, detail=NOT_EARLIER_DETAIL)
    if not row.initial_sync_done or row.import_phase in ("awaiting_range", "limit"):
        raise HTTPException(status_code=409, detail=NOT_READY_DETAIL)
    if row.import_phase == "history":
        raise HTTPException(status_code=409, detail=OPEN_RUN_DETAIL)
    if at_limit(row.stored_bytes):
        raise HTTPException(status_code=409, detail=FULL_DETAIL)


#: The ONE write of an extend (§14.4.5b). The right side reads the old row.
#:
#: * ``history_before`` takes the later of its value and the old start. The
#:   old start of a row with ``import_since`` NULL is the catch-up watermark
#:   of the sweep (``scheduler._catch_up_watermark``): the last sync less
#:   the margin, else the connect (``created_at``), else now. So mail that
#:   the sweep has not stored yet is not history. (Agent decision
#:   2026-12-05, task 5263: the spec said now() for a mailbox that never
#:   synced. Mail of the time since the connect was then history.)
#:   HIST-2c (task 5400): a row with ``import_since`` NULL that already has
#:   a mark keeps it. That row is an extend that a Stop ended before its
#:   first batch. Its watermark moved on since the first extend, and each
#:   row that the sweep stored in between is new mail, not history. A
#:   removal (``storage.advance_import_since``) leaves a start that is not
#:   NULL, so a removal still moves the mark to the later start.
#: * ``history_set_at`` takes now only when it is NULL.
#: * ``import_reached_at`` takes the old start, NULL for a row with none, so
#:   the run then reads from now.
#: * A row with ``import_since`` NULL closes its guided setup (§10.4.18).
#:
#: The WHERE repeats the checks, so a row that changed since the read is not
#: written. It never writes ``initial_sync_done``.
_EXTEND_SQL = (
    "UPDATE email_accounts SET "
    "history_before = CASE WHEN import_since IS NULL AND history_before IS NOT NULL "
    "THEN history_before ELSE GREATEST(history_before, COALESCE(import_since, "
    "last_synced_at - make_interval(secs => :margin_secs), created_at, now())) END, "
    "history_set_at = COALESCE(history_set_at, now()), "
    "import_reached_at = import_since, "
    "onboarding_done_at = CASE WHEN import_since IS NULL "
    "THEN COALESCE(onboarding_done_at, now()) ELSE onboarding_done_at END, "
    "import_since = :start, window_chosen_at = now(), "
    "import_phase = 'history', import_count = 0, import_estimate = NULL, "
    "updated_at = now() "
    "WHERE id = :id AND initial_sync_done "
    "AND COALESCE(import_phase, '') NOT IN ('history', 'awaiting_range', 'limit') "
    "AND (import_since IS NULL OR import_since > :start) AND "
)

_RETURNING = (
    " RETURNING id, import_since, import_phase, import_reached_at, import_count"
)

#: The extend also returns ``sync_enabled`` as the UPDATE saw it, under the
#: lock. The restart reads it from here, never from the read before the lock,
#: so a pause that commits in between is kept (review, 2026-12-05).
_EXTEND_RETURNING = _RETURNING + ", sync_enabled"

_OWNED_SQL = (
    "SELECT id, import_since, initial_sync_done, import_phase, stored_bytes, "
    "window_chosen_at "
    "FROM email_accounts WHERE id = :id AND "
)

#: Stop (§14.4.5b end 2). The same columns as the end at the storage limit
#: (``scheduler._HISTORY_CUT``), from ``import_window.cut_start_sql``: never
#: later than the last sync before the extend (EM-T6i). ``import_reached_at`` NULL gives
#: ``import_since`` NULL again, and ``history_before`` stays.
_STOP_SQL = (
    f"UPDATE email_accounts SET {cut_start_sql()}, "
    "import_phase = 'done', updated_at = now() "
    "WHERE id = :id AND import_phase = 'history' AND "
)


def _state(row: Any) -> HistoryStateModel:
    return HistoryStateModel(
        account_id=str(row.id), import_since=_iso(row.import_since),
        import_phase=row.import_phase,
        import_reached_at=_iso(row.import_reached_at),
        import_count=row.import_count)


@dataclass(frozen=True)
class OwnerProof:
    """The owner predicate of one extend, built ONCE in the handler.

    WS-17 HIST-2b (task 5363). The text of ``mailbox_predicate`` follows the
    flag of the shared mailbox. Before, :func:`extend_window` built the text
    again and compared it with the text of the caller. A flag reload between
    the two builds made them differ, and the request answered 500. Now the
    handler builds the text once, in its own body, so the owner scope fence
    sees ``mailbox_predicate`` there. :func:`owner_proof` wraps it, and
    :func:`extend_window` uses that one text for the read and the UPDATE.

    Only :func:`owner_proof` makes a valid proof. It sets ``_key`` to an
    object that no caller holds. ``_key`` is not an argument of the
    constructor, so ``OwnerProof(...)`` and ``dataclasses.replace`` both give
    a proof with no key, which :func:`extend_window` refuses."""

    sql: str
    _key: object = field(default=None, init=False, repr=False, compare=False)


#: The key that only :func:`owner_proof` puts in an :class:`OwnerProof`.
_PROOF_KEY = object()


def owner_proof(pred: str) -> OwnerProof:
    """The owner proof of an extend, from ``pred``, the text that the handler
    built with ``mailbox_predicate(uid="uid", level="manage")``.

    ``pred`` must be one of the two texts of that call, with the flag of the
    shared mailbox off or on. So a caller cannot pass a weaker owner check,
    and a flag reload after the build does not matter. Else ValueError."""
    variants = {mailbox_predicate(uid="uid", level="manage", shared=state)
                for state in (False, True)}
    if pred not in variants:
        raise ValueError("owner_proof takes mailbox_predicate(uid, manage)")
    proof = OwnerProof(pred)
    object.__setattr__(proof, "_key", _PROOF_KEY)
    return proof


async def extend_window(
    account_id: str, owner: str, organization_id: str | None, *,
    owned: OwnerProof, months: int | None = None, since: date | None = None,
) -> HistoryStateModel:
    """Check and write one extend, then restart the sync loop.

    ``account_id`` is the canonical id. ``owner`` and ``organization_id``
    come from the session of the member. ``owned`` is :func:`owner_proof`. The
    owner read and the UPDATE both hold it. The owner read runs first, so a
    stranger gets 404 and learns nothing else."""
    from email_ingestion.scheduler import CATCH_UP_MARGIN, MailboxBusy, hold_mailbox

    if not isinstance(owned, OwnerProof) or owned._key is not _PROOF_KEY:
        raise ValueError("extend_window takes the owner proof of owner_proof()")
    pred = owned.sql
    params = {"id": account_id, "uid": owner}
    async with _tenant_session() as db:
        row = (await db.execute(text(_OWNED_SQL + pred), params)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Account not found")
    now = datetime.now(UTC)
    start = _start_of(months, since, now)
    _check_bound(start, now)
    _check_state(row, start, now)

    try:
        # The lock first, with no session open, so no session waits for it.
        async with hold_mailbox(account_id, wait_secs=REMOVAL_LOCK_WAIT_S), \
                _tenant_session() as db:
            done = (await db.execute(
                text(_EXTEND_SQL + pred + _EXTEND_RETURNING),
                {**params, "start": start,
                 "margin_secs": int(CATCH_UP_MARGIN.total_seconds())},
            )).fetchone()
            again = None if done is not None else (await db.execute(
                text(_OWNED_SQL + pred), params)).fetchone()
    except MailboxBusy:
        _log.info("email.history.extend_busy", account_id=account_id)
        raise HTTPException(status_code=409, detail=REMOVAL_BUSY_DETAIL) from None
    if done is None:
        _refuse_changed(again, start, now)
    _log.info("email.history.extended", account_id=account_id,
              days=(now - start).days)
    # A paused mailbox stays paused. Its history run starts when the member
    # turns the sync on again (review, 2026-12-05). The value comes from the
    # guarded UPDATE, under the lock.
    if done.sync_enabled:
        await _restart(account_id, organization_id)
    return _state(done)


def _refuse_changed(row: Any, start: datetime, now: datetime) -> NoReturn:
    """The answer when the guarded UPDATE found no row: the row changed
    between the read and the lock. The checks run again on the new row, so
    the answer names the real case, such as an open run or a start that a
    removal moved. Else a neutral 409."""
    if row is None:
        raise HTTPException(status_code=404, detail="Account not found")
    _check_state(row, start, now)
    raise HTTPException(status_code=409, detail=CHANGED_DETAIL)


async def _restart(account_id: str, organization_id: str | None) -> None:
    """Restart the sync loop, so the history run starts at once. Best effort:
    the loop picks the phase up at its next cycle anyway."""
    try:
        from email_ingestion.scheduler import refresh_account_sync
        await refresh_account_sync(account_id, organization_id=organization_id)
    except Exception as exc:  # the write stands, the loop catches up
        _log.warning("email.history.restart_failed", account_id=account_id,
                     error=type(exc).__name__)


@router.post("/accounts/{account_id}/import/extend",
             response_model=HistoryStateModel)
async def extend_import(
    account_id: str,
    body: ExtendRequest,
    user: UserContext = Depends(get_current_user),
) -> HistoryStateModel:
    """Extend the window of a mailbox to an earlier start (WS-17 HIST-2).

    See the module text for the rules."""
    if not window_policy.history_on():
        raise HTTPException(status_code=404, detail="Not found")
    owner = user.email or "anonymous"
    aid = await resolve_account_filter(
        None, account_id, owner, required=True, bad_is_not_found=True)
    # The owner proof: the read and the UPDATE of the extend both hold the
    # mailbox predicate of this member, so a stranger gets 404. It is built
    # once, so a flag reload cannot make two texts differ (HIST-2b).
    owned = owner_proof(mailbox_predicate(uid="uid", level="manage"))
    return await extend_window(aid, owner, user.organization_id, owned=owned,
                               months=body.months, since=body.since)


@router.post("/accounts/{account_id}/import/stop",
             response_model=HistoryStateModel)
async def stop_import(
    account_id: str,
    user: UserContext = Depends(get_current_user),
) -> HistoryStateModel:
    """End the history run of a mailbox (WS-17 HIST-2, §14.4.5b end 2).

    It takes no lock. A batch in flight then finds the phase ended, and its
    writes roll back. 404 for a stranger, and 409 when no run is open."""
    if not window_policy.history_on():
        raise HTTPException(status_code=404, detail="Not found")
    owner = user.email or "anonymous"
    aid = await resolve_account_filter(
        None, account_id, owner, required=True, bad_is_not_found=True)
    pred = mailbox_predicate(uid="uid", level="manage")
    params = {"id": aid, "uid": owner}
    async with _tenant_session() as db:
        done = (await db.execute(
            text(_STOP_SQL + pred + _RETURNING), params)).fetchone()
        owned = done is not None or (await db.execute(
            text(_OWNED_SQL + pred), params)).fetchone() is not None
    if not owned:
        raise HTTPException(status_code=404, detail="Account not found")
    if done is None:
        raise HTTPException(status_code=409, detail=NO_RUN_DETAIL)
    _log.info("email.history.stopped", account_id=aid)
    return _state(done)
