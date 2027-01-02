"""My answer to a mailed invite, by mail (WS-CAL CE-19b).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 rule 7 and Q13.

    POST /tasks/calendar/invites/{id}/reply   {answer, to}

One iTIP ``REPLY`` goes from the mailbox that received the invite, to the
organizer, after the member confirms it.

⚠️ A reply reaches a real person. Dark behind ``CALENDAR_RSVP_ORGS`` with
``CALENDAR_INVITES_ORGS``, and the flip is the owner's.

* **The recipient** is the stored organizer, and only when the organizer also
  mailed the invite. A mail that names another person as organizer cannot make
  the member write to that person. ``to`` is the address that the confirm
  showed: a different stored one sends nothing.
* **Which invites.** My own, on my grid, with no synced copy, not cancelled,
  from a mailbox of mine that is not shared.
* **Once.** The same answer again sends nothing. A send with no known result
  stores nothing and is never tried again here.

Fence: ``tests/unit/test_calendar_rsvp_itip.py``.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from acb_common.itip import build_reply
from fastapi import Depends, HTTPException
from gateway.calendar_sync import flags
from gateway.routes.tasks import entries
from gateway.routes.tasks.core import _tenant_session, router
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

_log = get_logger("gateway.tasks.invite_reply")

_WORDS = {"accepted": "Accepted", "tentative": "Tentative", "declined": "Declined"}

#: My invite, under the rules of the grid: no dismissed or waiting stranger, no
#: invite that a synced copy replaced, and no twin that another invite of the
#: same meeting hides (CE-16k). The mailbox is mine and not shared.
_ANSWERABLE_SQL = (
    "SELECT e.title, e.starts_at, e.ends_at, e.start_date, e.end_date, e.ical_uid, "
    "e.recurrence_id, COALESCE(e.ical_sequence, 0) AS sequence, "
    "lower(e.organizer_email) AS organizer, lower(e.invite_sender) AS sender, "
    "e.mail_account_id, lower(m.email_address) AS address, a.rsvp "
    "FROM calendar_entries e "
    "JOIN calendar_entry_attendees a ON a.organization_id = e.organization_id "
    "AND a.entry_id = e.id AND a.member_email = :me "
    "JOIN email_accounts m ON m.id = e.mail_account_id "
    "AND m.organization_id = e.organization_id AND lower(m.user_id) = :me "
    "AND m.shared_since IS NULL "
    "WHERE e.organization_id = CAST(:org AS uuid) AND e.id = CAST(:entry AS uuid) "
    "AND e.owner_email = :me AND e.kind = 'invite' AND e.status <> 'cancelled' "
    f"AND {entries._ON_THE_GRID} AND {entries._NOT_SHADOWED_INVITE} "
    f"AND {entries._NOT_TWIN_INVITE}")

#: Only for the version that the reply answered. A change of the meeting that
#: arrived during the send keeps it open. The answer also goes on my hidden
#: twins of the meeting with no higher SEQUENCE (CE-16k), so a twin that shows
#: later does not ask again.
_STORE_SQL = (
    "UPDATE calendar_entry_attendees a SET rsvp = :answer "
    "FROM calendar_entries s, calendar_entries e "
    "WHERE s.organization_id = CAST(:org AS uuid) AND s.id = CAST(:entry AS uuid) "
    "AND s.owner_email = :me AND COALESCE(s.ical_sequence, 0) = :sequence "
    "AND e.organization_id = s.organization_id AND e.owner_email = :me "
    "AND (e.id = s.id OR (e.kind = 'invite' AND s.kind = 'invite' "
    f"AND e.ical_uid IS NOT NULL AND {entries._same_event('e', 's')} "
    "AND e.organizer_email = s.organizer_email "
    "AND COALESCE(e.ical_sequence, 0) <= :sequence)) "
    "AND a.organization_id = e.organization_id AND a.entry_id = e.id "
    "AND a.member_email = :me")

#: One send in flight for one invite in THIS worker, as CE-19.
_answering: set[tuple[str, str, str]] = set()


def reply_target(organizer: str | None, sender: str | None, me: str) -> str | None:
    """The one address a reply may go to, or ``None``."""
    who = (organizer or "").lower()
    # ASCII only: the confirm must show the address as it is, with no look-alike
    # or direction character.
    ok = who.isascii() and who.isprintable() and who != me
    return who if who and ok and who == (sender or "").lower() else None


async def _require_mail_rsvp(user: UserContext = Depends(get_current_user)) -> None:
    """404 while a flag is off or for a dispatched run, before the body."""
    org = str(user.organization_id) if user.organization_id else None
    if getattr(user, "run_agent", None) or not (
            entries.events_enabled() and flags.mail_rsvp_allowed(org, user.email)):
        raise HTTPException(status_code=404, detail="Not Found")


class ReplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: Literal["accepted", "tentative", "declined"]
    #: The address that the confirm showed. It is compared, never used.
    to: str = Field(max_length=320)


@router.post("/calendar/invites/{entry_id}/reply",
             dependencies=[Depends(_require_mail_rsvp)])
async def reply_to_invite(
    entry_id: UUID, body: ReplyIn, user: UserContext = Depends(get_current_user),
) -> dict[str, str]:
    """Send my answer to one mailed invite, and then store it."""
    me = entries._member(user)
    org = str(user.organization_id)
    key = (org, me, str(entry_id))
    if key in _answering:
        raise HTTPException(status_code=409, detail="in_progress")
    _answering.add(key)
    try:
        return await _reply(user, org, me, str(entry_id), body)
    finally:
        _answering.discard(key)


async def _reply(
    user: UserContext, org: str, me: str, entry_id: str, body: ReplyIn,
) -> dict[str, str]:
    who = {"org": org, "me": me, "entry": entry_id}
    async with _tenant_session() as db:
        row = (await db.execute(text(_ANSWERABLE_SQL), who)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Invite not found")
    to = reply_target(row.organizer, row.sender, me)
    if to is None or to == row.address:
        raise HTTPException(status_code=409, detail="no_reply_address")
    if body.to.strip().lower() != to:
        raise HTTPException(status_code=409, detail="changed")
    if row.rsvp == body.answer:
        return {"status": "unchanged", "answer": body.answer}
    calendar = build_reply(
        uid=row.ical_uid or "", organizer=to, attendee=row.address, answer=body.answer,
        now=datetime.now(UTC), sequence=row.sequence, recurrence_id=row.recurrence_id,
        title=row.title or "", starts_at=row.starts_at, ends_at=row.ends_at,
        start_date=row.start_date, end_date=row.end_date)
    if calendar is None:
        raise HTTPException(status_code=409, detail="no_reply_address")
    title = re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+", " ", row.title or "").strip()
    subject = f"{_WORDS[body.answer]}: {title or 'Invite'}"[:200]
    await _send(user, me, str(row.mail_account_id), to, subject, calendar)
    async with _tenant_session() as db:
        await db.execute(text(_STORE_SQL),
                         who | {"answer": body.answer, "sequence": row.sequence})
    return {"status": "sent", "answer": body.answer}


async def _send(
    user: UserContext, me: str, account_id: str, to: str, subject: str, calendar: str,
) -> None:
    """One mail through the provider of the mailbox. No signature and no CC.

    A failure before the provider call is ``needs_reconnect``. A failure of the
    call itself is ``unknown``: the mail may have gone. No session is open
    while the provider signs in and sends (EM-T4a-4 slice 6), and a token store
    that fails after the send changes no answer."""
    from gateway.routes.email.core import _provider_for_account, signed_in_provider

    started = False
    try:
        async with _tenant_session() as db:
            provider, store, _address = await _provider_for_account(db, account_id, me)
        async with signed_in_provider(provider, store, account_id):
            started = True
            await provider.send_message(
                to=[to], subject=subject, body_text=subject,
                attachments=[{
                    "filename": "reply.ics", "mime_type": "text/calendar",
                    "content": calendar.encode("utf-8"), "calendar_method": "REPLY",
                }])
            refused = getattr(provider, "last_refused", None)
    except Exception as exc:
        _log.warning("calendar.invite_reply_failed",
                     error=type(exc).__name__, started=started)
        if not started:
            raise HTTPException(status_code=409, detail="needs_reconnect") from None
        raise HTTPException(status_code=502, detail="unknown") from None
    if refused:
        raise HTTPException(status_code=502, detail="refused")
