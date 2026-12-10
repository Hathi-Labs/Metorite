"""Send, change or cancel a meeting from Metorite (MEET-1 task 5915, MEET-3
task 5917).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.5.

The route saves the event first, as ``pending``, with ``push_connection_id``
(migration 679), and commits. Then :func:`send` makes ONE provider create, with
NO database session open during the call. The answer goes on the SAME row:
``connection_id``, ``external_id``, ``etag``, ``external_url``, the call link,
and ``sent``. A failure puts ``failed`` and a short code, and keeps the event.

**Never two invites (rule 7).** :func:`client_id` is a hash of the entry and
the account. Google takes it as the event id, so a repeat answers 409 and the
event is adopted. Outlook takes it as the ``transactionId``, and Graph answers
a repeat with the event that the first create made. A Try again on Google
reads the event first (``find_meeting``).

**Who sends.** The row names its owner, and the account must be a connected
calendar account of that same member in the same org (RLS gives the org, and
:func:`_load` checks the member). The member comes from the session in the
route, never from the body.

**Change or cancel (MEET-3, rules 13 to 19).** The route saves the change
as ``pending`` and commits, and :func:`send` picks the act from the row: no
``external_id`` is a create, ``cancelled`` is a cancel, and any other row is
an update with ``If-Match``. Each write-back stores the new etag, and sets
``sent`` only when ``updated_at`` is still the value that the round read. A
row that moved gets one more round, at most :data:`MAX_ROUNDS`. A 412 reads
the event and :func:`decide` compares the fields of rule 16. A cancel that
went deletes the row.

**Dark.** :func:`send` does nothing, and sends no request, unless
``flags.send_invites_allowed(org, member)`` is true.

The codes in ``provider_sync_error`` are short words, never a provider
message: ``needs_permission``, ``no_teams``, ``needs_reconnect``,
``rate_limited``, ``not_connected`` and the provider codes.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger
from acb_common.db import tenant_session
from sqlalchemy import text

from gateway.calendar_sync import connections, flags
from gateway.calendar_sync.google import can_send as google_can_send
from gateway.calendar_sync.provider import (
    Guest,
    NeedsReconnect,
    OutMeeting,
    OutResult,
    ProviderError,
    RateLimited,
    RemoteEvent,
    clean_title,
    sent_place,
)

_log = get_logger("calendar_sync.meetings")

ERROR_MAX = 500
#: How often the send reads a Meet event again for its link (rule 8).
CALL_REREADS = 3
CALL_REREAD_SECONDS = 1.0
#: A ``pending`` row older than this may be sent again (Try again).
STALE_PENDING_MINUTES = 2
#: The most meetings one member sends in 24 hours (rule 5).
DAILY_LIMIT = 50
#: The most guests of one meeting (rule 2).
MAX_GUESTS = 100

#: The provider word of a connection row -> ``push_to_provider``.
PUSH_WORD = connections.SOURCES  # google_calendar -> google, outlook_calendar -> outlook
#: The calls that each provider makes.
CALL_OF_PROVIDER = {"google": "meet", "outlook": "teams"}


def client_id(entry_id: str, connection_id: str) -> str:
    """A stable id for the create of one entry on one account.

    Base32hex, lower case, 32 characters: legal for a Google event ``id`` and
    for a Graph ``transactionId``. A new entry is a new id. The same entry on
    the same account is the same id, for every retry."""
    parts = ("metorite-meeting", str(entry_id), str(connection_id))
    digest = hashlib.sha256(chr(31).join(parts).encode()).digest()[:20]
    return base64.b32hexencode(digest).decode("ascii").lower().rstrip("=")


def _code(exc: BaseException) -> str:
    """A short word. Never a message: a message could carry a token."""
    if isinstance(exc, NeedsReconnect):
        return "needs_reconnect"
    if isinstance(exc, RateLimited):
        return "rate_limited"
    code = getattr(exc, "code", None) or type(exc).__name__
    return str(code)[:ERROR_MAX]


@dataclass(frozen=True)
class SendOutcome:
    state: str  # sent, failed, skipped, deleted (a cancel went), pending
    error: str | None = None


_LOAD_SQL = (
    "SELECT id, owner_email, title, notes, location, starts_at, ends_at, "
    "start_date, end_date, tz, busy, status, conference_url, call_kind, "
    "push_connection_id, push_to_provider, provider_sync_state, external_id, "
    "etag, updated_at "
    "FROM calendar_entries WHERE organization_id = CAST(:org AS uuid) "
    "AND id = CAST(:id AS uuid) AND owner_email = :me AND kind = 'event' "
    "AND push_connection_id IS NOT NULL")

_GUESTS_SQL = (
    "SELECT email, display_name FROM calendar_entry_attendees "
    "WHERE organization_id = CAST(:org AS uuid) AND entry_id = CAST(:id AS uuid) "
    "AND role = 'attendee' AND email IS NOT NULL ORDER BY created_at, id")

#: The row of THIS send: still pending, still on the same account, and not
#: changed since the send read it (``:seen``, MEET-3 rule 15).
_SAME_ROW = (
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid) "
    "AND owner_email = :me AND push_connection_id = CAST(:cid AS uuid) "
    "AND provider_sync_state = 'pending'")
_UNMOVED = "updated_at = CAST(:seen AS timestamptz)"

_FAILED_SQL = (
    "UPDATE calendar_entries SET provider_sync_state = 'failed', "
    "provider_sync_error = :err, updated_at = now() "
    f"{_SAME_ROW} AND {_UNMOVED} RETURNING id")

#: The provider id goes on the SAME row. A sync that ran between the create and
#: this write may have made an `external` copy with the same key: it goes
#: first, in the same transaction, so the row stays the one copy (rule 10).
_DROP_COPY_SQL = (
    "DELETE FROM calendar_entries WHERE organization_id = CAST(:org AS uuid) "
    "AND connection_id = CAST(:cid AS uuid) AND external_id = :eid "
    "AND kind = 'external'")

#: The write-back of a create. The ids and the etag always go on the row, so
#: the next round updates and never creates again (rule 15). ``sent`` only
#: when the row did not move, and when the event is not an older copy.
_SENT_IF = f"({_UNMOVED} AND NOT CAST(:stale AS boolean))"
_SENT_SQL = (
    "UPDATE calendar_entries SET connection_id = CAST(:cid AS uuid), "
    "external_id = :eid, etag = :etag, external_url = :url, "
    "conference_url = COALESCE(:link, conference_url), "
    f"provider_sync_state = CASE WHEN {_SENT_IF} THEN 'sent' ELSE 'pending' END, "
    "provider_sync_error = NULL, "
    f"updated_at = CASE WHEN {_SENT_IF} THEN now() ELSE updated_at END "
    f"{_SAME_ROW} RETURNING provider_sync_state AS state")

#: The write-back of an update (MEET-3 rule 15). The new etag always goes on
#: the row, and the etag write never moves ``updated_at``.
_UPDATED_SQL = (
    "UPDATE calendar_entries SET etag = :etag, "
    "external_url = COALESCE(:url, external_url), "
    "conference_url = COALESCE(conference_url, :link), "
    f"provider_sync_state = CASE WHEN {_UNMOVED} THEN 'sent' ELSE 'pending' END, "
    # The sent write moves updated_at, so a sync read that began before it
    # never writes its older fields (fix round P2-1). The etag-only write of
    # a moved row keeps updated_at (rule 15).
    f"updated_at = CASE WHEN {_UNMOVED} THEN now() ELSE updated_at END, "
    f"provider_sync_error = NULL {_SAME_ROW} AND external_id = :eid "
    "RETURNING provider_sync_state AS state")

#: An update that got 404 or 410: the event is gone at the provider.
_GONE_SQL = (
    "UPDATE calendar_entries SET status = 'cancelled', provider_sync_state = 'sent', "
    f"provider_sync_error = NULL, updated_at = now() {_SAME_ROW} RETURNING id")

#: The provider wins (rule 16): its fields go on the row, the other time pair
#: is cleared, and the row says ``changed_at_provider``. Never the notes.
_PROVIDER_WINS_SQL = (
    "UPDATE calendar_entries SET title = :title, location = :location, "
    "starts_at = :starts_at, ends_at = :ends_at, start_date = :start_date, "
    "end_date = :end_date, etag = :etag, provider_sync_state = 'failed', "
    "provider_sync_error = 'changed_at_provider', updated_at = now() "
    f"{_SAME_ROW} AND {_UNMOVED} RETURNING id")

#: Rule 18. The cancel went: the row goes, in a new session, only when no
#: change came after the send read it.
_DROP_SQL = (
    f"DELETE FROM calendar_entries {_SAME_ROW} AND status = 'cancelled' "
    f"AND {_UNMOVED} RETURNING id")

#: The guest rows of a meeting become *keep* (MEET-3 rules 13 and 20). A row
#: that stays keeps its name and its answer. The organizer row is not a guest.
GUESTS_DROP_SQL = (
    "DELETE FROM calendar_entry_attendees WHERE organization_id = CAST(:org AS uuid) "
    "AND entry_id = CAST(:id AS uuid) AND role = 'attendee' AND member_email IS NULL "
    "AND NOT (lower(email) = ANY(CAST(:keep AS text[])))")
GUEST_ADD_SQL = (
    "INSERT INTO calendar_entry_attendees "
    "(organization_id, entry_id, email, display_name, role, rsvp) "
    "VALUES (CAST(:org AS uuid), CAST(:id AS uuid), :email, :name, 'attendee', "
    "'needs_action') ON CONFLICT (entry_id, (COALESCE(member_email, email))) "
    "DO UPDATE SET display_name = COALESCE(EXCLUDED.display_name, "
    "calendar_entry_attendees.display_name)")


async def replace_guests(
    db: Any, org: str, entry_id: str, guests: Sequence[tuple[str, str | None]],
) -> None:
    """The guest rows of *entry_id* become *guests* (address, name)."""
    keep = [e.lower() for e, _ in guests]
    await db.execute(text(GUESTS_DROP_SQL), {"org": org, "id": entry_id, "keep": keep})
    for email, name in guests:
        await db.execute(text(GUEST_ADD_SQL), {
            "org": org, "id": entry_id, "email": email.lower(), "name": name})


#: Try again (rule 7): take a failed row, or a pending row that no send holds
#: any more, under the row lock. A sent row is never sent again.
_CLAIM_SQL = (
    "UPDATE calendar_entries SET provider_sync_state = 'pending', "
    "provider_sync_error = NULL, updated_at = now() "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid) "
    "AND owner_email = :me AND kind = 'event' AND push_connection_id IS NOT NULL "
    "AND (provider_sync_state = 'failed' OR (provider_sync_state = 'pending' "
    f"AND updated_at < now() - interval '{STALE_PENDING_MINUTES} minutes')) "
    "RETURNING id")

#: MEET-3 fix round P2-2. A cancel of an Outlook meeting whose create may
#: have landed, with no provider id: Metorite cannot find it to cancel it.
CANCEL_AT_PROVIDER = "cancel_at_provider"

#: The codes of a send that failed BEFORE any provider request. Nothing went
#: out, so the member may delete such a meeting (review P2).
NOTHING_SENT = frozenset({"needs_permission", "not_connected", "not_configured",
                          "no_teams"})

#: Rule 5. The meetings that a member sent in the last 24 hours.
COUNT_SQL = (
    "SELECT count(*) FROM calendar_entries WHERE owner_email = :me "
    "AND kind = 'event' AND push_connection_id IS NOT NULL "
    "AND created_at > now() - interval '24 hours'")

#: Serialises the count and the insert of one member, so two fast requests
#: cannot both pass the limit.
LIMIT_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"


async def claim_retry(db: Any, org: str, entry_id: str, me: str) -> bool:
    """True when this caller took the row for one more send."""
    row = (await db.execute(text(_CLAIM_SQL), {"org": org, "id": entry_id, "me": me})).fetchone()
    return row is not None


ProviderFor = Callable[[str], Any]


def _default_provider(provider_row: str) -> Any:
    from gateway.calendar_sync.scheduler import PROVIDERS

    factory = PROVIDERS.get(provider_row)
    return factory() if factory is not None else None


async def _credential_of(org: str, conn: Any, provider: Any) -> Any:
    """The token of THIS account, by its row id (audit P1-1). The shared
    helper finds a row by provider and member. When a member holds two
    accounts of one provider (task 5910), ``accept`` refuses every row but
    this one, and the send then fails with ``not_connected``."""
    from datetime import UTC, datetime

    from gateway.calendar_sync.provider import OWNING_APP
    from gateway.connections import shared_token, store

    want = str(conn.id)
    return await shared_token.fresh_credential(
        org, provider=conn.provider, owning_app=OWNING_APP,
        refresh=provider.refresh, needs_refresh=provider.needs_refresh,
        now=lambda: datetime.now(UTC), accept=lambda row: str(row.id) == want,
        scope_kind=store.SCOPE_MEMBER, member_email=conn.member_email)


#: The most rounds of one send (rule 15). After them the row stays pending,
#: and Try again takes it after :data:`STALE_PENDING_MINUTES`.
MAX_ROUNDS = 3
#: The place that Graph writes on a Teams meeting with no place.
_TEAMS_PLACE = "microsoft teams meeting"

Fields = tuple[str, str, str, str, tuple[str, ...]]


def _when(instant: Any, day: Any) -> str:
    if day is not None:
        return day.isoformat()
    if isinstance(instant, datetime):
        return instant.astimezone(UTC).replace(microsecond=0).isoformat()
    return ""


def meeting_fields(
    *, title: str | None, starts_at: Any, ends_at: Any, start_date: Any,
    end_date: Any, place: str | None, guests: Sequence[str], sender: str,
    call: str | None,
) -> Fields:
    """The fields of rule 16 in one normal form: the title, the start, the
    end (UTC instants, or dates), the place, and the set of guest addresses
    in lower case without the sender. The notes are not a field."""
    where = " ".join((place or "").split())
    if call == "teams" and where.lower() == _TEAMS_PLACE:
        where = ""
    who = {g.strip().lower() for g in guests if g and g.strip()} - {sender, ""}
    return (clean_title(title), _when(starts_at, start_date), _when(ends_at, end_date),
            where, tuple(sorted(who)))


def fields_hash(fields: Fields) -> str:
    """The hash that each create and update writes to the event (rule 16)."""
    raw = json.dumps(list(fields), ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("ascii")).hexdigest()[:40]


def full_hash(fields: Fields, notes: str | None, link: str | None) -> str:
    """The hash of all that one send carries: the fields of rule 16, the
    notes and the member's own link. ``same`` needs it equal (fix round)."""
    raw = json.dumps([*fields, (notes or "").strip(), (link or "").strip()],
                     ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("ascii")).hexdigest()[:40]


def _want(meeting: OutMeeting, sender: str) -> Fields:
    return meeting_fields(
        title=meeting.title, starts_at=meeting.starts_at, ends_at=meeting.ends_at,
        start_date=meeting.start_date, end_date=meeting.end_date,
        place=sent_place(meeting), guests=[g.email for g in meeting.guests],
        sender=sender, call=meeting.call)


def _have(ev: RemoteEvent, sender: str, call: str | None) -> Fields | None:
    if ev.guests is None:
        return None
    return meeting_fields(
        title=ev.title, starts_at=ev.starts_at, ends_at=ev.ends_at,
        start_date=ev.start_date, end_date=ev.end_date, place=ev.location,
        guests=ev.guests, sender=sender, call=call)


def decide(
    remote: RemoteEvent | None, want: Fields, sender: str, call: str | None,
    want_full: str | None = None,
) -> str:
    """Rule 16, after a 412 or before a Try again: ``gone``, ``same`` (store
    the etag and send nothing), ``resend`` (the provider holds an older send
    of Metorite, and only a guest's answer changed it), or ``provider`` (a
    change at the provider wins).

    ``same`` needs the fields AND the full hash of the last send equal to the
    row now (*want_full*), so a change of the notes or the link still goes.
    An event from before the full hash (none stored) is ``same`` on the fields."""
    if remote is None or remote.deleted or remote.status == "cancelled":
        return "gone"
    have = _have(remote, sender, call)
    if have is None:
        return "provider"
    if have == want and (remote.full_hash is None or want_full is None
                         or remote.full_hash == want_full):
        return "same"
    if have == want:
        return "resend"  # only the notes or the link differ: Metorite changed them
    if remote.fields_hash and remote.fields_hash == fields_hash(have):
        return "resend"
    return "provider"


@dataclass(frozen=True)
class _Round:
    """What one round read, with no session open after the read."""

    org: str
    entry_id: str
    me: str
    row: Any
    conn: Any
    sender: str
    meeting: OutMeeting
    want: Fields
    want_full: str

    @property
    def keys(self) -> dict[str, Any]:
        return {"org": self.org, "id": self.entry_id, "me": self.me,
                "cid": str(self.conn.id), "seen": self.row.updated_at}


async def _mark_failed(org: str, entry_id: str, me: str, code: str,
                       cid: str, seen: Any) -> SendOutcome | None:
    """``failed`` and a short code, or ``None`` when the row moved."""
    async with tenant_session(org) as db:
        done = (await db.execute(text(_FAILED_SQL), {
            "org": org, "id": entry_id, "me": me, "cid": cid, "seen": seen,
            "err": code[:ERROR_MAX]})).fetchone()
    if done is None:
        return None
    _log.info("calendar_sync.meeting_failed", organization_id=org, code=code)
    return SendOutcome("failed", code)


async def send(
    org: str, entry_id: str, me: str, *, retry: bool = False,
    provider_for: ProviderFor | None = None,
    sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
) -> SendOutcome:
    """Send one pending meeting of *me*. See the module text.

    The caller holds no session. Each read and write here opens its own short
    tenant session, and none is open during a provider call.

    MEET-3 (rule 15): the row picks the act. No ``external_id`` is a create,
    ``cancelled`` is a cancel, and any other row is an update. When the row
    moved during a round, the next round reads it again, at most
    :data:`MAX_ROUNDS` times. *retry* reads the event first, so a lost
    answer never sends twice."""
    me = (me or "").strip().lower()
    if not flags.send_invites_allowed(org, me):
        return SendOutcome("skipped", "flag_off")  # no session, no request
    for turn in range(MAX_ROUNDS):
        outcome = await _one_round(org, entry_id, me, retry=retry, first=turn == 0,
                                   provider_for=provider_for, sleep=sleep)
        if outcome is not None:
            return outcome
    _log.warning("calendar_sync.meeting_rounds_spent", organization_id=org)
    return SendOutcome("pending", "rounds")


async def _one_round(
    org: str, entry_id: str, me: str, *, retry: bool, first: bool,
    provider_for: ProviderFor | None, sleep: Callable[[float], Awaitable[Any]],
) -> SendOutcome | None:
    # 1. Read the row, its guests and the account. Close the session.
    async with tenant_session(org) as db:
        row = (await db.execute(text(_LOAD_SQL), {"org": org, "id": entry_id, "me": me})).fetchone()
        if row is None or row.provider_sync_state != "pending":
            return SendOutcome("skipped", "not_pending")
        conn = await connections.get_connection(db, org, str(row.push_connection_id))
        guests = (await db.execute(text(_GUESTS_SQL), {"org": org, "id": entry_id})).fetchall()
    cid = str(row.push_connection_id)

    async def fail(code: str) -> SendOutcome | None:
        return await _mark_failed(org, entry_id, me, code, cid, row.updated_at)

    if (conn is None or (conn.member_email or "").strip().lower() != me
            or conn.status != "connected" or str(conn.id) != cid):
        return await fail("not_connected")
    word = PUSH_WORD.get(conn.provider)
    if word is None or word != row.push_to_provider:
        return await fail("not_connected")
    if word == "google" and not google_can_send(conn.scopes):
        # Rule 8: before any request, a token refresh included.
        return await fail("needs_permission")
    provider = (provider_for or _default_provider)(conn.provider)
    if provider is None:
        return await fail("not_configured")
    sender = str((conn.provider_meta or {}).get(connections.META_ACCOUNT_EMAIL) or "").strip().lower()
    meeting = OutMeeting(
        title=row.title, client_id=client_id(entry_id, cid),
        guests=tuple(Guest(g.email, g.display_name) for g in guests
                     if (g.email or "").lower() not in (sender, me)),
        call=row.call_kind, link=row.conference_url if row.call_kind == "link" else None,
        notes=row.notes, location=row.location, starts_at=row.starts_at,
        ends_at=row.ends_at, start_date=row.start_date, end_date=row.end_date,
        tz=row.tz, busy=row.busy)
    want = _want(meeting, sender)
    want_full = full_hash(want, meeting.notes, meeting.link)
    meeting = replace(meeting, fields_hash=fields_hash(want), full_hash=want_full)
    turn = _Round(org, entry_id, me, row, conn, sender, meeting, want, want_full)
    # 2. The provider, with no session open. 3. The answer on the SAME row.
    try:
        cred = await _credential_of(org, conn, provider)
        if cred is None:
            return await fail("not_connected")
        if row.status == "cancelled":
            return await _cancel(turn, provider, cred)
        if row.external_id is None:
            return await _create(turn, provider, cred, retry=retry and first,
                                 word=word, sleep=sleep, guests=len(guests))
        return await _update(turn, provider, cred, retry=retry)
    except _WriteFailed as exc:
        raise exc.__cause__ from None  # type: ignore[misc]
    except Exception as exc:
        return await fail(_code(exc))


class _WriteFailed(Exception):
    """A database write-back failed. It is not a provider code: it raises."""


async def _write(turn: _Round, sql: str, extra: dict[str, Any]) -> Any:
    try:
        async with tenant_session(turn.org) as db:
            return (await db.execute(text(sql), {**turn.keys, **extra})).fetchone()
    except Exception as exc:
        raise _WriteFailed() from exc


async def _create(
    turn: _Round, provider: Any, cred: Any, *, retry: bool, word: str,
    sleep: Callable[[float], Awaitable[Any]], guests: int,
) -> SendOutcome | None:
    """MEET-1 rules 6 to 8: ONE create, or the adopt of an earlier one."""
    meeting = turn.meeting
    result: OutResult | None = None
    if retry and hasattr(provider, "find_meeting"):
        result = await provider.find_meeting(cred, meeting.client_id)
    if result is None:
        result = await provider.create_meeting(cred, meeting)
    reads = 0
    while (result.call_pending and reads < CALL_REREADS
           and hasattr(provider, "find_meeting")):
        reads += 1
        await sleep(CALL_REREAD_SECONDS)
        again = await provider.find_meeting(cred, result.external_id)
        if again is None:
            break
        result = again
    # A Try again can adopt the event of an older create, with older fields.
    # The row then stays pending, and the next round sends the update.
    stale = bool(retry and result.event is not None
                 and _have(result.event, turn.sender, meeting.call) != turn.want)
    # A sync can add the copy between the delete and the update (review P2).
    # The unique key then refuses the update, and one more round takes it.
    from sqlalchemy.exc import IntegrityError

    done: Any = None
    for attempt in (1, 2):
        try:
            async with tenant_session(turn.org) as db:
                await db.execute(text(_DROP_COPY_SQL), {
                    "org": turn.org, "cid": str(turn.conn.id), "eid": result.external_id})
                done = (await db.execute(text(_SENT_SQL), {
                    **turn.keys, "eid": result.external_id, "etag": result.etag,
                    "url": result.url, "link": result.conference_url,
                    "stale": stale})).fetchone()
            break
        except IntegrityError as exc:
            if attempt == 2:
                raise _WriteFailed() from exc
        except Exception as exc:
            raise _WriteFailed() from exc
    if done is None:
        # The row changed under the send (a disconnect). The invite went
        # once, and nothing sends it again.
        _log.warning("calendar_sync.meeting_row_moved", organization_id=turn.org)
        return SendOutcome("sent", "row_moved")
    if done.state != "sent":
        return None  # a change came during the create: the next round updates
    _log.info("calendar_sync.meeting_sent", organization_id=turn.org,
              provider=word, call=meeting.call or "none", guests=guests)
    return SendOutcome("sent")


async def _update(turn: _Round, provider: Any, cred: Any, *, retry: bool) -> SendOutcome | None:
    """Rules 15 to 17: ONE update with ``If-Match``. A 412 reads the event
    and compares the fields. A Try again reads first, and when the provider
    still holds the etag of the row, nothing changed there: the update goes
    with that etag and no compare (fix round P1-A)."""
    eid = str(turn.row.external_id)
    etag = turn.row.etag
    for attempt in (0, 1):
        if retry or attempt == 1:
            remote = await provider.read_meeting(cred, eid)
            if (attempt == 0 and remote is not None and not remote.deleted
                    and remote.status != "cancelled" and etag and remote.etag == etag):
                verdict = "resend"
            else:
                verdict = decide(remote, turn.want, turn.sender, turn.meeting.call,
                                 turn.want_full)
            if verdict == "gone":
                return await _gone(turn)
            if verdict == "same":
                assert remote is not None
                return await _updated(turn, eid, OutResult(external_id=eid, etag=remote.etag))
            if verdict == "provider":
                assert remote is not None
                return await _provider_wins(turn, remote)
            assert remote is not None
            etag = remote.etag
        try:
            result = await provider.update_meeting(cred, eid, turn.meeting, etag)
        except ProviderError as exc:
            if exc.code == "gone":
                return await _gone(turn)
            if exc.code != "conflict" or attempt == 1:
                raise
            continue
        return await _updated(turn, eid, result)
    raise ProviderError("conflict")  # pragma: no cover - the loop returns


async def _updated(turn: _Round, eid: str, result: OutResult) -> SendOutcome | None:
    done = await _write(turn, _UPDATED_SQL, {
        "eid": eid, "etag": result.etag, "url": result.url,
        "link": result.conference_url})
    if done is None:
        _log.warning("calendar_sync.meeting_row_moved", organization_id=turn.org)
        return SendOutcome("sent", "row_moved")
    if done.state != "sent":
        return None  # the member changed it again: the next round sends that
    _log.info("calendar_sync.meeting_updated", organization_id=turn.org)
    return SendOutcome("sent")


async def _gone(turn: _Round) -> SendOutcome:
    await _write(turn, _GONE_SQL, {})
    _log.info("calendar_sync.meeting_gone", organization_id=turn.org)
    return SendOutcome("sent", "gone")


async def _provider_wins(turn: _Round, remote: RemoteEvent) -> SendOutcome | None:
    """Rule 16: a change at the provider is never overwritten in silence."""
    try:
        async with tenant_session(turn.org) as db:
            done = (await db.execute(text(_PROVIDER_WINS_SQL), {
                **turn.keys, "title": clean_title(remote.title), "location": remote.location,
                "starts_at": remote.starts_at, "ends_at": remote.ends_at,
                "start_date": remote.start_date, "end_date": remote.end_date,
                "etag": remote.etag})).fetchone()
            if done is not None and remote.guests is not None:
                await replace_guests(db, turn.org, turn.entry_id, [
                    (g, None) for g in remote.guests if g not in (turn.sender, turn.me)])
    except Exception as exc:
        raise _WriteFailed() from exc
    if done is None:
        return None
    _log.info("calendar_sync.meeting_changed_at_provider", organization_id=turn.org)
    return SendOutcome("failed", "changed_at_provider")


async def _cancel(turn: _Round, provider: Any, cred: Any) -> SendOutcome | None:
    """Rule 18: ONE cancel, with no ``If-Match``. Then the row goes.

    A row with no provider id reaches here only when its create may have
    landed: the route deletes a send that never left (``NOTHING_SENT``) as a
    plain event. So Google always looks the event up by its client id. Graph
    has no such read: the row stays ``cancelled`` and ``failed`` with
    ``cancel_at_provider``, so the member cancels it in Outlook too."""
    eid = turn.row.external_id
    if eid is None and not hasattr(provider, "find_meeting"):
        return await _mark_failed(turn.org, turn.entry_id, turn.me, CANCEL_AT_PROVIDER,
                                  str(turn.conn.id), turn.row.updated_at)
    if eid is None:
        # A create that failed may still have landed: find it by its id.
        try:
            found = await provider.find_meeting(cred, turn.meeting.client_id)
        except ProviderError as exc:
            if exc.code != "deleted_at_provider":
                raise
            found = None
        eid = found.external_id if found is not None else None
    if eid is not None:
        await provider.cancel_meeting(cred, str(eid))
    done = await _write(turn, _DROP_SQL, {})
    if done is None:
        return None  # a change came after the read: the next round sees it
    _log.info("calendar_sync.meeting_cancelled", organization_id=turn.org,
              sent=eid is not None)
    return SendOutcome("deleted")


__all__ = [
    "CALL_OF_PROVIDER",
    "CANCEL_AT_PROVIDER",
    "COUNT_SQL",
    "DAILY_LIMIT",
    "LIMIT_LOCK_SQL",
    "MAX_GUESTS",
    "MAX_ROUNDS",
    "PUSH_WORD",
    "SendOutcome",
    "claim_retry",
    "client_id",
    "decide",
    "fields_hash",
    "full_hash",
    "meeting_fields",
    "replace_guests",
    "send",
]
