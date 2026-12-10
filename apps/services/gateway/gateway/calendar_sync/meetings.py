"""Send a meeting from Metorite (MEET-1, task 5915).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.5.

The route saves the event first, as ``pending``, with ``push_connection_id``
(migration 675), and commits. Then :func:`send` makes ONE provider create, with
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
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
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
    RateLimited,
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
    state: str  # sent, failed, skipped
    error: str | None = None


_LOAD_SQL = (
    "SELECT id, owner_email, title, notes, location, starts_at, ends_at, "
    "start_date, end_date, tz, busy, conference_url, call_kind, "
    "push_connection_id, push_to_provider, provider_sync_state "
    "FROM calendar_entries WHERE organization_id = CAST(:org AS uuid) "
    "AND id = CAST(:id AS uuid) AND owner_email = :me AND kind = 'event' "
    "AND push_connection_id IS NOT NULL")

_GUESTS_SQL = (
    "SELECT email, display_name FROM calendar_entry_attendees "
    "WHERE organization_id = CAST(:org AS uuid) AND entry_id = CAST(:id AS uuid) "
    "AND role = 'attendee' AND email IS NOT NULL ORDER BY created_at, id")

_FAILED_SQL = (
    "UPDATE calendar_entries SET provider_sync_state = 'failed', "
    "provider_sync_error = :err, updated_at = now() "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid) "
    "AND owner_email = :me AND provider_sync_state = 'pending'")

#: The provider id goes on the SAME row. A sync that ran between the create and
#: this write may have made an `external` copy with the same key: it goes
#: first, in the same transaction, so the row stays the one copy (rule 10).
_DROP_COPY_SQL = (
    "DELETE FROM calendar_entries WHERE organization_id = CAST(:org AS uuid) "
    "AND connection_id = CAST(:cid AS uuid) AND external_id = :eid "
    "AND kind = 'external'")

_SENT_SQL = (
    "UPDATE calendar_entries SET connection_id = CAST(:cid AS uuid), "
    "external_id = :eid, etag = :etag, external_url = :url, "
    "conference_url = COALESCE(:link, conference_url), "
    "provider_sync_state = 'sent', provider_sync_error = NULL, updated_at = now() "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid) "
    "AND owner_email = :me AND push_connection_id = CAST(:cid AS uuid) "
    "AND provider_sync_state = 'pending'")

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

#: The codes of a send that failed BEFORE any provider request. Nothing went
#: out, so the member may delete such a meeting (review P2).
NOTHING_SENT = frozenset({"needs_permission", "not_connected", "not_configured",
                          "no_teams", "needs_reconnect"})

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


async def _mark_failed(org: str, entry_id: str, me: str, code: str) -> SendOutcome:
    async with tenant_session(org) as db:
        await db.execute(text(_FAILED_SQL), {
            "org": org, "id": entry_id, "me": me, "err": code[:ERROR_MAX]})
    _log.info("calendar_sync.meeting_failed", organization_id=org, code=code)
    return SendOutcome("failed", code)


async def send(
    org: str, entry_id: str, me: str, *, retry: bool = False,
    provider_for: ProviderFor | None = None,
    sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
) -> SendOutcome:
    """Send one pending meeting of *me*. See the module text.

    The caller holds no session. Each read and write here opens its own short
    tenant session, and none is open during a provider call."""
    me = (me or "").strip().lower()
    if not flags.send_invites_allowed(org, me):
        return SendOutcome("skipped", "flag_off")  # no session, no request
    # 1. Read the row, its guests and the account. Close the session.
    async with tenant_session(org) as db:
        row = (await db.execute(text(_LOAD_SQL), {"org": org, "id": entry_id, "me": me})).fetchone()
        if row is None or row.provider_sync_state != "pending":
            return SendOutcome("skipped", "not_pending")
        conn = await connections.get_connection(db, org, str(row.push_connection_id))
        guests = (await db.execute(text(_GUESTS_SQL), {"org": org, "id": entry_id})).fetchall()
    if (conn is None or (conn.member_email or "").strip().lower() != me
            or conn.status != "connected"):
        return await _mark_failed(org, entry_id, me, "not_connected")
    word = PUSH_WORD.get(conn.provider)
    if word is None or word != row.push_to_provider:
        return await _mark_failed(org, entry_id, me, "not_connected")
    if word == "google" and not google_can_send(conn.scopes):
        # Rule 8: before any request, a token refresh included.
        return await _mark_failed(org, entry_id, me, "needs_permission")
    provider = (provider_for or _default_provider)(conn.provider)
    if provider is None:
        return await _mark_failed(org, entry_id, me, "not_configured")
    meeting = OutMeeting(
        title=row.title, client_id=client_id(entry_id, str(conn.id)),
        guests=tuple(Guest(g.email, g.display_name) for g in guests),
        call=row.call_kind, link=row.conference_url if row.call_kind == "link" else None,
        notes=row.notes, location=row.location, starts_at=row.starts_at,
        ends_at=row.ends_at, start_date=row.start_date, end_date=row.end_date,
        tz=row.tz, busy=row.busy)
    # 2. The provider, with no session open.
    try:
        cred = await _credential_of(org, conn, provider)
        if cred is None:
            return await _mark_failed(org, entry_id, me, "not_connected")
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
    except Exception as exc:
        return await _mark_failed(org, entry_id, me, _code(exc))
    # 3. The answer on the SAME row.
    # A sync can add the copy between the delete and the update (review P2).
    # The unique key then refuses the update, and one more round takes it.
    from sqlalchemy.exc import IntegrityError

    for attempt in (1, 2):
        try:
            async with tenant_session(org) as db:
                await db.execute(text(_DROP_COPY_SQL), {
                    "org": org, "cid": str(conn.id), "eid": result.external_id})
                done = await db.execute(text(_SENT_SQL), {
                    "org": org, "id": entry_id, "me": me, "cid": str(conn.id),
                    "eid": result.external_id, "etag": result.etag, "url": result.url,
                    "link": result.conference_url})
            break
        except IntegrityError:
            if attempt == 2:
                raise
    if not done.rowcount:
        # The row changed under the send (a delete, or a disconnect). The
        # invite went once, and nothing sends it again.
        _log.warning("calendar_sync.meeting_row_moved", organization_id=org)
        return SendOutcome("sent", "row_moved")
    _log.info("calendar_sync.meeting_sent", organization_id=org,
              provider=word, call=row.call_kind or "none", guests=len(guests))
    return SendOutcome("sent")


__all__ = [
    "CALL_OF_PROVIDER",
    "COUNT_SQL",
    "DAILY_LIMIT",
    "LIMIT_LOCK_SQL",
    "MAX_GUESTS",
    "PUSH_WORD",
    "SendOutcome",
    "claim_retry",
    "client_id",
    "send",
]
