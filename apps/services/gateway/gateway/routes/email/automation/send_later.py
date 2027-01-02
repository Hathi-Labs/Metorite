"""Send later: a draft that goes at a time the member chose (H-375, §19).

Owner, 2026-10-20: the chat must do each email task. "Send this tomorrow at
9" had no backend. This module is the whole of it:

* ``POST /email/drafts/schedule`` records one draft, its time, and the To,
  Cc and Bcc that the member's card showed (``expect``). The caller's own
  mailbox only, a draft only, a time in the future only. One open schedule
  for each draft (a unique index), so a draft never goes twice.
* ``GET /email/drafts/scheduled`` lists the caller's open schedules.
* ``POST /email/drafts/scheduled/{id}/cancel`` cancels a queued one.
* The job (:func:`run_tick`, every :data:`TICK_SECONDS`) sends each due row
  through the ONE draft-send path, ``send_draft_endpoint``, with ``expect``.
  So a draft whose recipients changed after the card answers 409, and the
  row is ``failed``, never sent to new people.

**No double send.** The job claims a row with ``FOR UPDATE SKIP LOCKED`` and
moves it to ``sending`` in the same transaction, so two gateway workers never
take one row. A row left in ``sending`` (a crash in the send) is marked
``failed`` after :data:`STUCK_AFTER`, and never sent again: a mail that might
have gone must not go twice. The member sees it in the list.

**Tenancy (R5).** The job reads the orgs from the one tenant-discovery read of
email (``email_ingestion.scheduler._list_organizations``). Every statement
runs in ``tenant_session(org)``, and the send runs with the org bound. The
member of a send is the ``owner_email`` of the row, which the schedule route
took from the session, never from request input.

**Dark by default.** ``email_send_later`` is off. Then the routes answer 404,
and :func:`start_send_later_loop` starts no task.
Fence: ``tests/unit/test_email_send_later.py`` (hermetic and R8).
"""
from __future__ import annotations

import asyncio
import contextlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_auth.roles import UserRole
from acb_common import get_settings, member_actions
from acb_common.db import bind_tenant, release_tenant, tenant_session
from email_ingestion.providers.base import ProviderDidNotAnswer
from fastapi import BackgroundTasks, Depends, HTTPException
from gateway.routes.email.automation.drafting import (
    DRAFT_FILES_CHANGED_DETAIL,
    DRAFT_HIDDEN_TEXT_DETAIL,
    DRAFT_RECIPIENTS_CHANGED_DETAIL,
    DRAFT_SENDING_DETAIL,
    DRAFT_TEXT_CHANGED_DETAIL,
    DRAFT_UNSURE_DETAIL,
    DraftExpect,
    DraftSendRequest,
    _assert_account_owner,
    _draft_matches,
    _refuse_bad_draft_id,
    check_draft_files,
    send_draft_endpoint,
)
from gateway.routes.email.core import _log, _savepoint, _tenant_session, router
from gateway.routes.email.provider_errors import RECONNECT_DETAIL
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

#: Seconds between two ticks of the job.
TICK_SECONDS = 60
#: The most rows that one org sends in one tick.
BATCH = 20
#: A row in ``sending`` for this long crashed in the send. It is never retried.
STUCK_AFTER = timedelta(minutes=15)
#: The latest time that a schedule may name.
MAX_AHEAD = timedelta(days=365)
#: The seconds that a stop waits for a tick in progress.
STOP_GRACE_SECONDS = 30

_task: asyncio.Task[None] | None = None
_stopping = asyncio.Event()


def send_later_enabled() -> bool:
    """The switch of the whole feature (``email_send_later``, default off)."""
    return bool(getattr(get_settings(), "email_send_later", False))


def _off() -> None:
    if not send_later_enabled():
        raise HTTPException(status_code=404, detail="Send later is not on.")


def _when(value: str) -> datetime:
    """A schedule time: ISO 8601 with an offset, in the future, within a year."""
    try:
        when = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(status_code=422, detail="send_at is not an ISO 8601 time.") from None
    if when.tzinfo is None:
        raise HTTPException(status_code=422, detail="send_at needs an offset, such as +05:30.")
    now = datetime.now(UTC)
    if when <= now:
        raise HTTPException(status_code=422, detail="send_at has passed.")
    if when > now + MAX_AHEAD:
        raise HTTPException(status_code=422, detail="send_at is more than a year ahead.")
    return when


class ScheduleRequest(BaseModel):
    """One draft to send later. ``expect`` is what the member's card showed."""

    model_config = ConfigDict(extra="forbid")

    account_id: str
    draft_id: str
    send_at: str
    expect: DraftExpect


class ScheduleRow(BaseModel):
    id: str
    account_id: str
    draft_id: str
    send_at: str
    status: str
    subject: str = ""
    to: list[str] = Field(default_factory=list)
    error: str | None = None


def _row(r: Any) -> ScheduleRow:
    exp = r.expect if isinstance(r.expect, dict) else json.loads(r.expect or "{}")
    return ScheduleRow(
        id=str(r.id), account_id=str(r.account_id), draft_id=str(r.draft_id or ""),
        send_at=r.send_at.isoformat(), status=r.status,
        subject=str(getattr(r, "subject", "") or ""),
        to=[str(a) for a in exp.get("to") or []], error=r.error)


@router.post("/drafts/schedule", response_model=ScheduleRow)
async def schedule_draft(
    req: ScheduleRequest,
    user: UserContext = Depends(get_current_user),
) -> ScheduleRow:
    """Schedule one draft of the caller's own mailbox. A second open
    schedule of the same draft is a 409."""
    _off()
    # The session's own spelling: the send checks the mailbox owner exactly
    # (review of #1209, P1). Every read compares lower case.
    owner = (user.email or "").strip()
    if not owner:
        raise HTTPException(status_code=401, detail="No member.")
    _refuse_bad_draft_id(req.draft_id)
    _refuse_bad_draft_id(req.account_id)
    when = _when(req.send_at)
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous", level="send")
        # Task 6226: the address columns only while the sent-mail mark is on,
        # so with CHAT_LATE_PLAIN_SEND_ORGS and
        # CHAT_LATE_FORWARD_DRAFT_SEND_ORGS off the statement is as before.
        from gateway.routes.email.transport import sent_mark

        people = (", to_addresses, cc_addresses, bcc_addresses"
                  if sent_mark.mark_on(str(getattr(user, "organization_id", None) or ""))
                  else "")
        draft = (await db.execute(text(
            f"SELECT id, subject{people} FROM email_messages WHERE id = CAST(:id AS uuid) "
            "AND account_id = CAST(:aid AS uuid) AND LOWER(folder) IN ('drafts', 'draft')"
        ), {"id": req.draft_id, "aid": req.account_id})).fetchone()
        if draft is None:
            raise HTTPException(status_code=404, detail="Draft not found")
        if req.expect.files_digest is not None:
            await _refuse_changed(db, req.draft_id, req.expect)
        taken = (await db.execute(text(
            "SELECT 1 FROM email_scheduled_sends WHERE draft_id = CAST(:id AS uuid) "
            "AND status IN ('queued', 'sending')"), {"id": req.draft_id})).fetchone()
        if taken is not None:
            raise HTTPException(status_code=409, detail="This draft is already scheduled.")
        try:
            async with _savepoint(db):
                row = (await db.execute(text(
                    "INSERT INTO email_scheduled_sends "
                    "(account_id, draft_id, owner_email, send_at, expect, subject) VALUES "
                    "(CAST(:aid AS uuid), CAST(:did AS uuid), :owner, :at, "
                    "CAST(:exp AS jsonb), :subject) RETURNING id, account_id, "
                    "draft_id, send_at, status, expect, error, subject"
                ), {"aid": req.account_id, "did": req.draft_id, "owner": owner,
                    "at": when, "exp": json.dumps(req.expect.stored()),
                    "subject": str(draft.subject or "")[:500]})).fetchone()
        except IntegrityError:
            # Two schedules of one draft at once: the unique index wins.
            raise HTTPException(
                status_code=409, detail="This draft is already scheduled.") from None
    # Task 6226: the sent-mail mark at the time of the schedule, because the
    # send comes later. Off unless CHAT_LATE_PLAIN_SEND_ORGS or
    # CHAT_LATE_FORWARD_DRAFT_SEND_ORGS names the org.
    await _note_scheduled(user, owner, draft)
    out = _row(row)
    _log.info("email.send_later_scheduled", schedule_id=out.id)
    return out


async def _note_scheduled(user: UserContext, owner: str, draft: Any) -> None:
    """The sent-mail mark of a scheduled draft (task 6226). It never fails
    the schedule: a column that does not read gives no mark."""
    from gateway.routes.email.automation.drafting import _draft_addresses
    from gateway.routes.email.transport import sent_mark

    org = str(getattr(user, "organization_id", None) or "")
    if not sent_mark.mark_on(org):
        return
    try:
        people = {c: _draft_addresses(getattr(draft, f"{c}_addresses", None))
                  for c in ("to", "cc", "bcc")}
    except Exception as exc:  # the class only
        _log.warning("email.sent_mark_failed", error=type(exc).__name__)
        return
    await sent_mark.note_send(org, owner, subject=str(draft.subject or ""), **people)


async def _refuse_changed(db: Any, draft_id: str, expect: DraftExpect) -> None:
    """409 before the insert when the draft no longer holds the people or the
    files of the card (HRD-10d-2). Only an ``expect`` with ``files_digest``
    runs it: the email assistant with ``CHAT_CARD_PRECONDITION_ORGS`` on. The
    fire of the schedule checks the text too, and it checks all again."""
    drow = (await db.execute(text(
        "SELECT to_addresses, cc_addresses, bcc_addresses FROM email_messages "
        "WHERE id = CAST(:id AS uuid)"), {"id": draft_id})).fetchone()
    if drow is None or not _draft_matches(drow, expect):
        raise HTTPException(status_code=409, detail=DRAFT_RECIPIENTS_CHANGED_DETAIL)
    await check_draft_files(db, draft_id, expect)


@router.get("/drafts/scheduled", response_model=list[ScheduleRow])
async def list_scheduled(
    user: UserContext = Depends(get_current_user),
) -> list[ScheduleRow]:
    """The caller's open schedules, and those of the last week that failed or
    that hold a note: the mail went, and its draft still shows (task 6779)."""
    _off()
    owner = (user.email or "").strip()
    async with _tenant_session() as db:
        rows = (await db.execute(text(
            "SELECT s.id, s.account_id, s.draft_id, s.send_at, s.status, s.expect, "
            "s.error, s.subject FROM email_scheduled_sends s "
            "WHERE lower(s.owner_email) = lower(:owner) AND (s.status IN ('queued', 'sending') "
            "OR ((s.status = 'failed' OR (s.status = 'sent' AND s.error IS NOT NULL)) "
            "AND s.updated_at > now() - interval '7 days')) "
            "ORDER BY s.send_at LIMIT 100"), {"owner": owner})).fetchall()
    return [_row(r) for r in rows]


@router.post("/drafts/scheduled/{schedule_id}/cancel", response_model=ScheduleRow)
async def cancel_scheduled(
    schedule_id: str,
    user: UserContext = Depends(get_current_user),
) -> ScheduleRow:
    """Cancel one queued schedule of the caller. A row that is sending, sent
    or done is a 409, and a row of another member is a 404."""
    _off()
    owner = (user.email or "").strip()
    _refuse_bad_draft_id(schedule_id)
    async with _tenant_session() as db:
        row = (await db.execute(text(
            "SELECT id, status FROM email_scheduled_sends "
            "WHERE id = CAST(:id AS uuid) AND lower(owner_email) = lower(:owner) "
            "FOR UPDATE"
        ), {"id": schedule_id, "owner": owner})).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Schedule not found")
        if row.status != "queued":
            raise HTTPException(status_code=409, detail=f"This schedule is {row.status}.")
        done = (await db.execute(text(
            "UPDATE email_scheduled_sends SET status = 'cancelled', updated_at = now() "
            "WHERE id = CAST(:id AS uuid) "
            "RETURNING id, account_id, draft_id, send_at, status, expect, error, subject"
        ), {"id": schedule_id})).fetchone()
    return _row(done)


# ── The job ──────────────────────────────────────────────────────────────────


async def _orgs() -> list[str]:
    from email_ingestion.scheduler import _list_organizations  # noqa: PLC0415

    return await _list_organizations()


async def _sweep(org: str) -> None:
    """Once for each org and tick: fail a stuck send, and a row whose draft
    went. Neither is ever sent."""
    async with tenant_session(org) as db:
        await db.execute(text(
            "UPDATE email_scheduled_sends SET status = 'failed', updated_at = now(), "
            "error = 'The send stopped part way. It was not sent again, so it does "
            "not go twice. Check Sent, and send it by hand if it is not there.' "
            "WHERE status = 'sending' AND updated_at < :stuck"),
            {"stuck": datetime.now(UTC) - STUCK_AFTER})
        # The draft row went (a Gmail web edit gives a new id, and the member
        # can delete it): SET NULL left the schedule, so it fails with a reason.
        await db.execute(text(
            "UPDATE email_scheduled_sends SET status = 'failed', updated_at = now(), "
            "error = 'The draft changed or was deleted after it was scheduled, so "
            "it was not sent. Schedule it again.' "
            "WHERE status = 'queued' AND draft_id IS NULL"))


async def _claim(org: str) -> list[Any]:
    """At most ONE due row of *org*, moved to ``sending`` in its own
    transaction (review of #1209, P2). A stop in mid-tick then leaves at most
    the one row in ``sending``, never a batch that was claimed and not tried."""
    async with tenant_session(org) as db:
        return list((await db.execute(text(
            "UPDATE email_scheduled_sends SET status = 'sending', updated_at = now() "
            "WHERE id IN (SELECT id FROM email_scheduled_sends "
            "  WHERE status = 'queued' AND send_at <= now() AND draft_id IS NOT NULL "
            "  ORDER BY send_at LIMIT 1 FOR UPDATE SKIP LOCKED) "
            "RETURNING id, account_id, draft_id, owner_email, expect"
        ))).fetchall())


async def _finish(org: str, schedule_id: str, *, error: str | None) -> None:
    """Mark a row sent or failed. The send drops the draft row, and SET NULL
    keeps this row, so a sent row keeps its history. A sent row keeps the note
    of ``_note_stays`` too."""
    async with tenant_session(org) as db:
        await db.execute(text(
            "UPDATE email_scheduled_sends SET status = CAST(:st AS text), "
            "error = CASE WHEN CAST(:st AS text) = 'sent' THEN error "
            "ELSE CAST(:err AS text) END, updated_at = now(), "
            "sent_at = CASE WHEN CAST(:st AS text) = 'sent' THEN now() END "
            "WHERE id = CAST(:id AS uuid)"),
            {"st": "failed" if error else "sent", "err": (error or None) and error[:500],
             "id": schedule_id})


def _why(exc: BaseException) -> str:
    if isinstance(exc, ProviderDidNotAnswer):
        # The send may have gone out. The row stays failed and is never sent
        # again (HRD-20).
        return (f"{exc.provider} did not answer, and the mail may have gone "
                "out. Check Sent before you schedule it again.")
    if isinstance(exc, HTTPException):
        if exc.status_code == 422 and exc.detail == DRAFT_HIDDEN_TEXT_DETAIL:
            # §21 fix round 2.
            return ("The draft holds hidden characters, so it was not sent. "
                    "Clean the text, and schedule it again.")
        if exc.status_code == 422:
            # §21 fix round 3: a long subject, or spaces that a card cannot show.
            return f"The draft could not be sent as it is. {exc.detail}"[:500]
        if exc.status_code == 409 and exc.detail == DRAFT_TEXT_CHANGED_DETAIL:
            # §21 fix round 1 (P1-b): the text is sealed too.
            return ("The subject or the text of the draft changed after it was "
                    "scheduled, so it was not sent.")
        if exc.status_code == 409 and exc.detail == DRAFT_FILES_CHANGED_DETAIL:
            # HRD-10d-2: only a schedule with ``files_digest`` gives it.
            return ("The files of the draft changed after it was scheduled, so "
                    "it was not sent.")
        if exc.status_code == 409 and exc.detail == DRAFT_SENDING_DETAIL:
            # Task 599 slice 5: another send of the draft ran at that time.
            return ("Another send of this draft was running, so the schedule did "
                    "not send it again. Check Sent.")
        if exc.status_code == 409 and exc.detail == DRAFT_UNSURE_DETAIL:
            return ("An earlier send of this draft ended with no clear answer, so "
                    "the schedule did not send it again. Check Sent, and send it "
                    "by hand if it is not there.")
        if exc.status_code == 409 and exc.detail == RECONNECT_DETAIL:
            return f"It was not sent. {RECONNECT_DETAIL}"
        if exc.status_code == 409:
            return ("The recipients of the draft changed after it was scheduled, "
                    "so it was not sent.")
        if exc.status_code == 404 and "account" in str(exc.detail).lower():
            return ("The mailbox is no longer connected for this member, so it "
                    "was not sent.")
        if exc.status_code == 404:
            return "The draft is gone, so it was not sent."
        return f"The send was refused: {exc.detail}"[:500]
    return f"The send failed ({type(exc).__name__})."


class _ReadFailed(Exception):
    """The directory could not be read. That says nothing about the member,
    so the row goes back to ``queued`` (second review of #1209, P2)."""


async def _requeue(org: str, schedule_id: str) -> None:
    async with tenant_session(org) as db:
        await db.execute(text(
            "UPDATE email_scheduled_sends SET status = 'queued', updated_at = now() "
            "WHERE id = CAST(:id AS uuid) AND status = 'sending'"), {"id": schedule_id})


async def _member(owner: str, org: str) -> UserContext | str:
    """The member of a send, resolved NOW, or why the send must not go.

    A member removed or suspended after they scheduled resolves to no access
    (``resolve_access``, ``is_active=False``), and a member of another org
    now has another home org. Neither send goes (review of #1209, P1). No
    sign-in request is filed (``record_request`` stays False)."""
    from acb_auth.access import (  # noqa: PLC0415
        IdentityUnavailable,
        identity_read_failed,
        resolve_access,
        resolve_identity,
        role_read_failed,
    )

    try:
        access = await resolve_access(owner, use_cache=False)
        if role_read_failed():
            raise _ReadFailed("roles")
        user_id, home = await resolve_identity(owner)
        if not home and identity_read_failed():
            raise _ReadFailed("identity")
    except IdentityUnavailable as exc:
        raise _ReadFailed("pool") from exc
    if not access.is_active:
        return "The member is no longer active in the organization, so it was not sent."
    if str(home or "") != org:
        return "The member is no longer in this organization, so it was not sent."
    return UserContext(email=owner, role=UserRole.EMPLOYEE).with_access(
        access, user_id=user_id, organization_id=org)


#: The note of a scheduled mail that went out while its draft stays (task 6779).
SENT_DRAFT_STAYS = ("The email was sent, but its draft still shows in Drafts. "
                    "Do not send it again.")


async def _note_stays(org: str, schedule_id: str) -> None:
    """Put the note on the row that sends now. ``_finish`` keeps it on a sent row,
    and the list shows it. It never raises: the mail went, so no fault here may
    make the row ``failed``."""
    try:
        async with tenant_session(org) as db:
            await db.execute(text(
                "UPDATE email_scheduled_sends SET error = CAST(:note AS text) "
                "WHERE id = CAST(:id AS uuid) AND status = 'sending'"),
                {"note": SENT_DRAFT_STAYS, "id": schedule_id})
    except Exception as exc:  # noqa: BLE001 - see above
        _log.warning("email.send_later_note_lost", error=type(exc).__name__)


async def _send_one(org: str, row: Any) -> tuple[str | None, BackgroundTasks | None]:
    """Send one claimed row as its owner. ``(None, tasks)`` when it went, else
    ``(why, None)``. The caller records the result, and only then runs the
    tasks, so a slow task never leaves a sent row in ``sending``."""
    exp = row.expect if isinstance(row.expect, dict) else json.loads(row.expect or "{}")
    member = await _member(row.owner_email, org)
    if isinstance(member, str):
        return member, None
    background = BackgroundTasks()
    try:
        # WS-PZ MM-1: the job sends, and the member pressed nothing now. So
        # the act record takes no row for this send (personalization.md §19.4).
        with member_actions.job_acts():
            out = await send_draft_endpoint(
                DraftSendRequest(account_id=str(row.account_id), draft_id=str(row.draft_id),
                                 expect=DraftExpect(**exp)),
                background, member)
    except Exception as exc:  # noqa: BLE001 - each row reports its own failure
        return _why(exc), None
    if isinstance(out, dict) and out.get("recorded") is False:
        await _note_stays(org, str(row.id))
    return None, background


async def run_tick() -> dict[str, int]:
    """One pass over every org: send the due rows. Never raises."""
    if not send_later_enabled():
        return {}
    sent: dict[str, int] = {}
    for org in await _orgs():
        if _stopping.is_set():
            break
        token = bind_tenant(org)
        try:
            await _sweep(org)
            for _ in range(BATCH):
                if _stopping.is_set():
                    break
                claimed = await _claim(org)
                if not claimed:
                    break
                row = claimed[0]
                try:
                    why, background = await _send_one(org, row)
                except _ReadFailed as exc:
                    # Not the member's fault: try again on a later tick.
                    await _requeue(org, str(row.id))
                    _log.warning("email.send_later_retry", schedule_id=str(row.id),
                                 read=str(exc))
                    break
                await _finish(org, str(row.id), error=why)
                if why is None:
                    sent[org] = sent.get(org, 0) + 1
                    _log.info("email.send_later_sent", schedule_id=str(row.id))
                else:
                    _log.warning("email.send_later_failed", schedule_id=str(row.id),
                                 reason=why[:120])
                if background is not None:
                    with contextlib.suppress(Exception):
                        await background()
        except Exception as exc:  # noqa: BLE001 - one org never stops the rest
            _log.warning("email.send_later_org_failed", error=type(exc).__name__)
        finally:
            release_tenant(token)
    return sent


async def _loop() -> None:
    while not _stopping.is_set():
        try:
            await run_tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - never let one tick end the loop
            _log.warning("email.send_later_loop_error", error=type(exc).__name__)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(_stopping.wait(), timeout=TICK_SECONDS)


async def start_send_later_loop() -> bool:
    """Start the job when ``email_send_later`` is on. Idempotent."""
    global _task
    if not send_later_enabled():
        _log.info("email.send_later_loop_disabled")
        return False
    if _task is not None and not _task.done():
        return True
    _stopping.clear()
    _task = asyncio.get_running_loop().create_task(_loop(), name="email-send-later")
    _log.info("email.send_later_loop_started", tick_secs=TICK_SECONDS)
    return True


async def stop_send_later_loop() -> None:
    """Stop the job and wait for a tick in progress. Safe when it never started."""
    global _task
    _stopping.set()
    task, _task = _task, None
    if task is None or task.done():
        return
    _done, pending = await asyncio.wait({task}, timeout=STOP_GRACE_SECONDS)
    for still in pending:
        still.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await still
