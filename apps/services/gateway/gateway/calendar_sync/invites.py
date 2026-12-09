"""The writer of a mailed invite (WS-CAL CE-16a).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 rules 1, 2, 4
and 8. :func:`apply_invite` takes one parsed invite
(``acb_common.invite.parse_invite``) and writes at most one private ``invite``
entry of one member. Gmail mail reaches it through :func:`apply_mail_invite` (CE-16b). CE-16c adds
Outlook.

**Identity (R5).** The caller gives the organization of its own session and the
id of the mailbox. The owner, the address and the shared mark come from the
``email_accounts`` row, read in this transaction. No field of the mail ever
names the owner.

**Who may change an invite.** An entry belongs to the address that sent it,
and ``invite_sender`` keeps that address. The key of an entry holds it too.
``organizer_email`` keeps the ``ORGANIZER`` that the mail claims, and the match
with a synced copy uses it.
So mail from another sender never changes, cancels or blocks an entry, even
with the same UID and the same ``ORGANIZER`` line.

**A forged From line (CE-16i item 1).** A sender can forge a From line. So the
caller gives ``sender_auth``: the word of the receiving service for the From
domain (``email_ingestion.sender_auth``). With ``fail`` the invite is a
stranger's: its row goes to the list ``new``, it never changes or cancels a
row of a checked mail, and it makes no cancel at all. A checked mail of the
same sender later takes that row over, whatever its numbers say, because the
numbers of a forged mail are not believed. ``none`` (no check, as in mail inside
one organization) keeps the other rules.

**A stranger** (rule 8) is a sender or an organizer that the stored data does
not know: not a member of the organization, not a contact that a person added,
and not an address that the member wrote to. The answer is stored when the
invite arrives.

Fence: ``tests/unit/test_calendar_mail_invites.py``.
"""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_common.invite import Invite, address, parse_invite
from sqlalchemy import text

from gateway.calendar_sync.flags import invites_allowed
from gateway.calendar_sync.provider import clean_title

#: Mail in these folders makes no invite: the member's own, or unwanted.
SKIPPED_FOLDERS = frozenset({"SENT", "DRAFT", "DRAFTS", "TRASH", "JUNK", "SPAM"})

_ACCOUNT_SQL = (
    "SELECT lower(user_id) AS owner, lower(email_address) AS address, "
    "shared_since IS NOT NULL AS shared FROM email_accounts "
    "WHERE id = CAST(:account AS uuid) AND organization_id = CAST(:org AS uuid)")


def _recipients(column: str) -> str:
    return (f"CASE WHEN jsonb_typeof(g.{column}) = 'array' "
            f"THEN g.{column} ELSE '[]'::jsonb END")


#: One row, true when the stored data knows the address.
_KNOWN_SQL = (
    "SELECT EXISTS (SELECT 1 FROM app_user u "
    "WHERE u.organization_id = CAST(:org AS uuid) AND lower(u.email) = :who "
    "AND u.status IS DISTINCT FROM 'removed') "
    "OR EXISTS (SELECT 1 FROM crm_contacts c "
    "WHERE c.organization_id = CAST(:org AS uuid) AND lower(c.email) = :who "
    "AND c.source IN ('manual', 'import')) "
    # A `signature` contact comes from received mail, so a stranger makes one.
    "OR EXISTS (SELECT 1 FROM email_contacts k "
    "JOIN email_accounts m ON m.id = k.account_id "
    "WHERE m.organization_id = CAST(:org AS uuid) AND lower(m.user_id) = :owner "
    "AND m.shared_since IS NULL AND lower(k.email) = :who "
    "AND (k.source IN ('user', 'import') OR cardinality(k.manual_fields) > 0)) "
    # CE-16i item 5: a plain equality on ``folder`` (``texteq`` is LEAKPROOF),
    # so under FORCE row level security the planner reads only the sent mail of
    # each mailbox through ``idx_email_messages_account_folder``. The sync
    # stores ``sent`` (D-EM-33). The two other spellings are older rows.
    "OR EXISTS (SELECT 1 FROM email_accounts m JOIN email_messages g "
    "ON g.account_id = m.id AND g.folder IN ('sent', 'SENT', 'Sent') "
    "WHERE m.organization_id = CAST(:org AS uuid) AND lower(m.user_id) = :owner "
    "AND m.shared_since IS NULL "
    "AND EXISTS (SELECT 1 FROM jsonb_array_elements("
    f"{_recipients('to_addresses')} || {_recipients('cc_addresses')} "
    f"|| {_recipients('bcc_addresses')}) x WHERE lower(x->>'email') = :who)) AS known")

#: The entries of one UID that one sender made.
_FIND_SQL = (
    "SELECT id, ical_sequence, ical_dtstamp, recurrence_id, status, member_choice, "
    "sender_auth "
    "FROM calendar_entries WHERE organization_id = CAST(:org AS uuid) "
    "AND owner_email = :owner AND kind = 'invite' AND ical_uid = :uid "
    "AND invite_sender = :sender ORDER BY id FOR UPDATE")

_FIELDS = ("title", "notes", "location", "starts_at", "ends_at", "start_date",
           "end_date", "tz", "recurrence", "conference_url")

_INSERT_SQL = (
    "INSERT INTO calendar_entries (organization_id, owner_email, kind, source, "
    f"{', '.join(_FIELDS)}, status, cancelled_at, ical_uid, recurrence_id, "
    "organizer_email, invite_sender, ical_sequence, ical_dtstamp, invite_list, "
    "mail_message_id, mail_account_id, member_choice, sender_auth) "
    "VALUES (CAST(:org AS uuid), :owner, 'invite', 'email', "
    f"{', '.join(':' + f for f in _FIELDS)}, :status, "
    "CASE WHEN :status = 'cancelled' THEN now() END, :uid, :rid, :organizer, "
    ":sender, :sequence, :stamp, :list, CAST(:message AS uuid), CAST(:account AS uuid), :choice, "
    ":auth) "
    "ON CONFLICT DO NOTHING RETURNING id")

_UPDATE_SQL = (
    f"UPDATE calendar_entries SET {', '.join(f'{f} = :{f}' for f in _FIELDS)}, "
    "status = 'confirmed', cancelled_at = NULL, ical_sequence = :sequence, "
    "ical_dtstamp = :stamp, mail_message_id = CAST(:message AS uuid), "
    "mail_account_id = CAST(:account AS uuid), sender_auth = :auth, updated_at = now() "
    "WHERE organization_id = CAST(:org AS uuid) AND id = :id")

#: CE-16i: a checked mail takes over the row of a forged one. The list follows
#: the checked mail, unless I already chose.
_RELIST_SQL = (
    "UPDATE calendar_entries SET invite_list = :list "
    "WHERE organization_id = CAST(:org AS uuid) AND id = :id AND member_choice IS NULL")

_OLD_CANCEL_SQL = (
    "UPDATE calendar_entries SET cancelled_at = now() - interval '25 hours' "
    "WHERE organization_id = CAST(:org AS uuid) AND id = :id")

#: GREATEST: a series cancel never lowers the number of an instance, so an old
#: mail of that instance cannot bring it back.
_CANCEL_SQL = (
    "UPDATE calendar_entries SET status = 'cancelled', "
    "cancelled_at = COALESCE(cancelled_at, now()), "
    "ical_sequence = GREATEST(COALESCE(ical_sequence, 0), :sequence), "
    "ical_dtstamp = GREATEST(ical_dtstamp, CAST(:stamp AS timestamptz)), "
    "updated_at = now() "
    "WHERE organization_id = CAST(:org AS uuid) AND id = :id")

_ATTENDEE_SQL = (
    "INSERT INTO calendar_entry_attendees "
    "(organization_id, entry_id, member_email, email, role, rsvp) "
    "VALUES (CAST(:org AS uuid), :entry, :member, :email, :role, 'needs_action') "
    "ON CONFLICT DO NOTHING")


_ASK_AGAIN_SQL = (
    "UPDATE calendar_entry_attendees SET rsvp = 'needs_action' "
    "WHERE organization_id = CAST(:org AS uuid) AND entry_id = :entry "
    "AND member_email = :owner")


def _newer(invite: Invite, row: Any) -> bool:
    """A higher SEQUENCE wins. In one SEQUENCE, a newer DTSTAMP wins."""
    stored = row.ical_sequence or 0
    if invite.sequence != stored:
        return invite.sequence > stored
    return invite.stamp is not None and (
        row.ical_dtstamp is None or invite.stamp > row.ical_dtstamp)


async def _known(db: Any, org: str, owner: str, mailbox: str, who: str) -> bool:
    if who in (owner, mailbox):
        return True
    row = (await db.execute(text(_KNOWN_SQL), {
        "org": org, "owner": owner, "who": who})).one()
    return bool(row.known)


async def apply_invite(
    db: Any, org: str, account_id: str, invite: Invite, *,
    message_id: str | None, from_email: str | None, folder: str,
    new_only_ahead: bool = False, sender_auth: str | None = None,
) -> str:
    """Write *invite*, which came in one mail of one mailbox. The answer is a
    word for the log: ``off``, ``skipped``, ``unchanged``,
    ``added``, ``updated``, ``cancelled`` or ``unmatched`` (a cancel with no
    time that found no row, so it wrote nothing). The caller commits.
    ``new_only_ahead`` makes no NEW row for a request of a meeting that is
    over. A change or a cancel of a stored row still applies, and an old cancel
    keeps its memory as a row that no screen draws. ``sender_auth`` is the
    sender check of the mail (``pass``, ``fail`` or ``none``)."""
    if not invites_allowed(org):
        return "off"
    if (folder or "").strip().upper() in SKIPPED_FOLDERS:
        return "skipped"
    box = (await db.execute(text(_ACCOUNT_SQL), {"account": account_id, "org": org})).first()
    # A shared mailbox adds no event to the calendar of any member (rule 1).
    if box is None or box.shared or not box.owner or box.address not in invite.attendees:
        return "skipped"
    sender = address(from_email)
    if sender is None:
        return "skipped"
    auth = sender_auth if sender_auth in ("pass", "fail", "none") else None
    if auth == "fail" and invite.method == "CANCEL":
        return "skipped"  # a forged cancel changes nothing and keeps no memory
    # The second turn runs only after another read of the same mail inserted
    # first. It then finds that row, so a newer version is not lost.
    for _ in range(2):
        word = await _write(db, org, box, account_id, invite, sender, message_id,
                            new_only_ahead, auth)
        if word is not None:
            return word
    return "unchanged"


async def _write(
    db: Any, org: str, box: Any, account_id: str, invite: Invite, sender: str,
    message_id: str | None, new_only_ahead: bool, auth: str | None,
) -> str | None:
    """One try. ``None`` means that an insert met a row of another read."""
    forged = auth == "fail"
    cancel = invite.method == "CANCEL"
    who = {"org": org, "owner": box.owner, "uid": invite.uid, "sender": sender}
    rows = (await db.execute(text(_FIND_SQL), who)).fetchall()
    exact = next((r for r in rows if r.recurrence_id == invite.recurrence_id), None)
    hit: list[Any] = []
    if exact is not None:
        took_over = exact.sender_auth == "fail" and not forged
        if forged and exact.sender_auth != "fail":
            return "unchanged"  # a forged mail never changes a checked row
        if not took_over and not _newer(invite, exact):
            return "unchanged"
        if not cancel:
            await _update(db, org, box, account_id, invite, sender, message_id,
                          exact, auth, took_over=took_over)
            return "updated"
    elif not cancel and invite.recurrence_id is not None:
        series = next((r for r in rows if r.recurrence_id is None), None)
        if series is not None and series.status == "cancelled" and not (
                invite.stamp and series.ical_dtstamp and invite.stamp > series.ical_dtstamp):
            return "unchanged"  # a mail from before the cancel of the series
    if cancel:
        # A cancel of a whole series takes each date, whatever its number is.
        hit = [r for r in rows if invite.recurrence_id in (None, r.recurrence_id)]
        for row in hit:
            await db.execute(text(_CANCEL_SQL), {
                "org": org, "id": row.id, "sequence": invite.sequence, "stamp": invite.stamp})
        if exact is not None:
            return "cancelled"
        if invite.starts_at is None and invite.start_date is None:
            # No time, so no row to make. ``unmatched`` tells the queue that an
            # older mail can still hold the request (CE-16h review P1).
            return "cancelled" if hit else "unmatched"
    over = new_only_ahead and _is_over(invite)
    if over and not cancel:
        return "skipped"
    # CE-16f: a new date of one series from one sender keeps my choice.
    # A forged mail never takes my choice, so it never reaches the grid.
    choice = None if forged else next(
        (r.member_choice for r in sorted(rows, key=lambda r: r.recurrence_id is not None)
         if r.member_choice), None)
    made = await _insert(db, org, box, account_id, invite, sender, message_id, choice, auth)
    if made is None:
        return None
    if over:
        # A series cancel can look like one old date. So the row stays as the
        # memory that stops an older request, and its strike is already over.
        await db.execute(text(_OLD_CANCEL_SQL), {"org": org, "id": made.id})
    return "cancelled" if cancel else "added"


async def _update(
    db: Any, org: str, box: Any, account_id: str, invite: Invite, sender: str,
    message_id: str | None, exact: Any, auth: str | None, *, took_over: bool,
) -> None:
    """Write a newer request over the stored row *exact*."""
    await db.execute(text(_UPDATE_SQL), _values(invite) | {
        "org": org, "id": exact.id, "sequence": invite.sequence,
        "stamp": invite.stamp, "message": message_id, "account": account_id,
        "auth": auth})
    if took_over:
        known = await _trusted(db, org, box, invite, sender, auth)
        await db.execute(text(_RELIST_SQL), {
            "org": org, "id": exact.id, "list": "grid" if known else "new"})
    if invite.sequence > (exact.ical_sequence or 0):
        # CE-19b: a changed meeting asks for a new answer (RFC 5546).
        await db.execute(text(_ASK_AGAIN_SQL), {
            "org": org, "entry": exact.id, "owner": box.owner})


async def _insert(
    db: Any, org: str, box: Any, account_id: str, invite: Invite, sender: str,
    message_id: str | None, choice: str | None, auth: str | None,
) -> Any:
    cancel = invite.method == "CANCEL"
    organizer = invite.organizer or sender
    known = await _trusted(db, org, box, invite, sender, auth)
    made = (await db.execute(text(_INSERT_SQL), _values(invite) | {
        "org": org, "owner": box.owner, "status": "cancelled" if cancel else "confirmed",
        "uid": invite.uid, "rid": invite.recurrence_id, "organizer": organizer,
        "sender": sender,
        "sequence": invite.sequence, "stamp": invite.stamp,
        "list": "grid" if known else "new",
        "message": message_id, "account": account_id, "choice": choice,
        "auth": auth})).first()
    if made is None:
        return None
    await db.execute(text(_ATTENDEE_SQL), {
        "org": org, "entry": made.id, "member": box.owner, "email": None, "role": "attendee"})
    if organizer not in (box.owner, box.address):
        await db.execute(text(_ATTENDEE_SQL), {
            "org": org, "entry": made.id, "member": None, "email": organizer,
            "role": "organizer"})
    return made


async def _trusted(db: Any, org: str, box: Any, invite: Invite, sender: str,
                   auth: str | None) -> bool:
    """True when the invite goes to the grid: the mail passed or had no
    sender check, and the sender and the organizer are known (rule 8)."""
    if auth == "fail":
        return False
    organizer = invite.organizer or sender
    known = await _known(db, org, box.owner, box.address, sender)
    if known and organizer != sender:
        known = await _known(db, org, box.owner, box.address, organizer)
    return known


def _is_over(invite: Invite) -> bool:
    """True for one meeting that has ended. A series is never over here, and an
    invite with no time is not."""
    if invite.recurrence:
        return False
    now = datetime.now(UTC)
    if invite.starts_at is not None:
        return (invite.ends_at or invite.starts_at) <= now
    if invite.start_date is None:
        return False
    # ``end_date`` is the day after. One more day covers each time zone. The
    # math moves today back, because a date of a stranger can be the last one.
    if invite.end_date is not None:
        return invite.end_date <= now.date() - timedelta(days=1)
    return invite.start_date <= now.date() - timedelta(days=2)


async def apply_mail_invite(
    db: Any, org: str, account_id: str, data: str, *,
    message_id: str, from_email: str | None, folder: str,
    sender_auth: str | None = None,
) -> str:
    """The post-sync hook of ``email_ingestion`` (CE-16b): the text of the
    calendar part of one mail. An old mail of an import makes no row for a
    meeting that is over. The caller commits. The parse runs in a worker
    thread (CE-16i item 2), because a stranger writes the text."""
    invite = await asyncio.to_thread(parse_invite, data)
    if invite is None:
        return "skipped"
    return await apply_invite(
        db, org, account_id, invite, message_id=message_id,
        from_email=from_email, folder=folder, new_only_ahead=True,
        sender_auth=sender_auth)


def _values(invite: Invite) -> dict[str, Any]:
    out = {f: getattr(invite, f) for f in _FIELDS}
    out["title"] = clean_title(invite.title or None)
    return out
