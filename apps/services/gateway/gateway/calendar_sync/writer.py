"""The row writer of the calendar sync (WS-CAL CE-10).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.1 items 3 and 5,
and migration 331.

One statement per event: an INSERT on the unique key
``calendar_entries_external_uq`` (org, connection, external id). A second
sync of the same event adds no row. An ``external`` row takes every provider
field. A row that Metorite wrote out (``kind='event'``, CE-11) keeps its own
fields: the sync updates its etag and url only, and calls ``on_matched`` so
the write-out code (CE-13) can move the block.

⚠️ **The series skip (§8.1 item 5).** With ``singleEvents`` the provider sends
each instance of a series with its own id. An instance whose master id is the
``external_id`` of a ``metorite`` row on the same connection comes from a
series that Metorite wrote out, so it is skipped.

**The identity (CE-17).** Each row keeps the iCalendar UID and, for an
instance, its original start (``acb_common.ical``). The writer stores them with
no flag, because they change nothing that a member sees, and a row left empty
would miss the match at the flip.

The title is cut to 200 characters and an untitled event gets a title
(``provider.clean_title``), so the CHECK of 331 never fails the batch.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text

from gateway.calendar_sync.flags import invites_allowed
from gateway.calendar_sync.provider import RemoteEvent, SyncResult, Window, clean_title
from gateway.connections import store

_COLS = ("title", "notes", "location", "starts_at", "ends_at", "start_date",
         "end_date", "tz", "status", "busy", "conference_url",
         "external_series_id", "original_start", "original_start_date")
#: MEET-3 (§8.5 rules 16 and 20). A meeting that Metorite sent, with no send
#: in flight, takes these fields from the provider when its etag changed: a
#: change at Google or Outlook wins. Never the notes, because Graph cuts them
#: and a Teams meeting adds join text.
SENT_MEETING = ("(calendar_entries.push_connection_id IS NOT NULL "
                "AND calendar_entries.provider_sync_state = 'sent')")
_MEETING_COLS = ("title", "location", "starts_at", "ends_at", "start_date", "end_date")
#: MEET-3 (rule 20). A meeting with a send in flight, or a failed one, keeps
#: its fields, its etag and its ``updated_at``: the sync skips it, and the
#: If-Match of its send decides.
_SENDING = ("(calendar_entries.push_connection_id IS NOT NULL "
            "AND calendar_entries.provider_sync_state IN ('pending', 'failed'))")
#: MEET-3 fix round P1-C. Google's sync read cuts the guest list
#: (``maxAttendees``), so a guest change there is not seen. A sent meeting
#: takes the other provider fields, but keeps its OLD etag: its next update
#: gets 412 and reads the whole event, and the provider wins a guest change.
#: With no change of its fields, the row is not written at all, so each sync
#: does not write it again.
_GUESTS_CUT = "NOT CAST(:guests_known AS boolean)"
_LINK_FILL = "(calendar_entries.conference_url IS NULL AND EXCLUDED.conference_url IS NOT NULL)"
_NEW_CANCEL = "(EXCLUDED.status = 'cancelled' AND calendar_entries.status <> 'cancelled')"
#: MEET-3 fix round P2-1. A read that began before the last write of a sent
#: meeting may hold older fields: the row is skipped. The compare has NO
#: slack (fix round 2): a read that began after the write holds a real
#: change, and the next incremental read does not list it again.
_WRITTEN_SINCE_READ = ("calendar_entries.updated_at >= "
                       "COALESCE(CAST(:read_at AS timestamptz), 'infinity'::timestamptz)")
#: Each of the two keeps the etag of a sent meeting.
_STALE_READ = f"({_GUESTS_CUT} OR {_WRITTEN_SINCE_READ})"
_ETAG = (f"CASE WHEN {SENT_MEETING} AND {_STALE_READ} THEN calendar_entries.etag "
         "ELSE EXCLUDED.etag END")
_MEETING_MOVED = " OR ".join(
    f"calendar_entries.{c} IS DISTINCT FROM EXCLUDED.{c}" for c in _MEETING_COLS)
_KEEP = ", ".join(
    f"{c} = CASE WHEN calendar_entries.kind = 'external' "
    + (f"OR ({SENT_MEETING} AND NOT {_WRITTEN_SINCE_READ}) " if c in _MEETING_COLS else "")
    + f"THEN EXCLUDED.{c} ELSE calendar_entries.{c} END" for c in _COLS
    if c not in ("conference_url", "status"))
#: MEET-1 review P1. A meeting that Metorite sent and that the member then
#: cancelled at Google or Outlook is cancelled here too. MEET-3 takes the
#: other provider fields of a sent meeting (:data:`SENT_MEETING`).
_KEEP += (", status = CASE WHEN calendar_entries.kind = 'external' THEN EXCLUDED.status "
          "WHEN EXCLUDED.status = 'cancelled' THEN 'cancelled' "
          "ELSE calendar_entries.status END")
#: MEET-1 (§8.5 rules 8 and 10). A meeting that Metorite sent keeps its own
#: fields, but an EMPTY link takes the provider's: Google can make a Meet link
#: a moment after the create.
_KEEP += (", conference_url = CASE WHEN calendar_entries.kind = 'external' "
          "THEN EXCLUDED.conference_url "
          "ELSE COALESCE(calendar_entries.conference_url, EXCLUDED.conference_url) END")

#: CE-17. The identity of the event across sources. A copy of a provider event
#: takes the new value, and a Metorite row keeps its own. A null never clears a
#: stored value.
_IDENTITY = ("ical_uid", "recurrence_id", "organizer_email")
_KEEP_IDENTITY = ", ".join(
    f"{c} = CASE WHEN calendar_entries.kind = 'external' "
    f"THEN COALESCE(EXCLUDED.{c}, calendar_entries.{c}) "
    f"ELSE COALESCE(calendar_entries.{c}, EXCLUDED.{c}) END" for c in _IDENTITY)
#: A copy that was read before CE-17 has an unchanged etag and no UID. It is
#: written again, once, so the match can see it.
_NEW_IDENTITY = " OR ".join(
    f"(EXCLUDED.{c} IS NOT NULL AND calendar_entries.{c} IS DISTINCT FROM EXCLUDED.{c})"
    for c in _IDENTITY)

_UPSERT_SQL = (
    "INSERT INTO calendar_entries (organization_id, owner_email, kind, title, "
    "notes, location, starts_at, ends_at, start_date, end_date, tz, status, "
    "busy, conference_url, source, connection_id, external_id, etag, "
    "external_url, external_series_id, original_start, original_start_date, "
    "ical_uid, recurrence_id, organizer_email, external_calendar_id, external_calendar_primary) "
    "VALUES (CAST(:org AS uuid), :owner, 'external', :title, :notes, :location, "
    ":starts_at, :ends_at, :start_date, :end_date, :tz, :status, :busy, "
    ":conference_url, :source, CAST(:conn AS uuid), :external_id, :etag, :url, "
    ":series, :original_start, :original_start_date, :ical_uid, :recurrence_id, "
    ":organizer_email, CAST(:cal AS text), "
    "CASE WHEN CAST(:cal AS text) IS NULL THEN NULL ELSE CAST(:primary AS boolean) END) "
    "ON CONFLICT (organization_id, connection_id, external_id) "
    "WHERE connection_id IS NOT NULL AND external_id IS NOT NULL DO UPDATE SET "
    f"{_KEEP}, {_KEEP_IDENTITY}, etag = {_ETAG}, external_url = EXCLUDED.external_url, "
    # CE-10e. The FIRST calendar that holds an event keeps it, so one Google
    # event in two calendars of one account is one row, and a read of the
    # second calendar never moves it. A row from before CE-10e (NULL) takes
    # the calendar of its next read.
    "external_calendar_primary = CASE WHEN calendar_entries.kind = 'external' "
    "AND calendar_entries.external_calendar_id IS NULL "
    "THEN EXCLUDED.external_calendar_primary ELSE calendar_entries.external_calendar_primary END, "
    "external_calendar_id = CASE WHEN calendar_entries.kind = 'external' "
    "THEN COALESCE(calendar_entries.external_calendar_id, EXCLUDED.external_calendar_id) "
    "ELSE calendar_entries.external_calendar_id END, "
    "updated_at = now() "
    "WHERE (EXCLUDED.etag IS NULL OR calendar_entries.etag IS DISTINCT FROM EXCLUDED.etag "
    f"OR (calendar_entries.kind = 'external' AND ({_NEW_IDENTITY})) "
    "OR (calendar_entries.kind = 'external' AND calendar_entries.external_calendar_id IS NULL "
    f"AND EXCLUDED.external_calendar_id IS NOT NULL)) AND NOT {_SENDING} "
    f"AND NOT ({SENT_MEETING} AND {_WRITTEN_SINCE_READ} AND NOT ({_LINK_FILL} OR {_NEW_CANCEL})) "
    f"AND NOT ({SENT_MEETING} AND {_GUESTS_CUT} "
    f"AND NOT ({_MEETING_MOVED} OR {_LINK_FILL} OR {_NEW_CANCEL})) "
    "RETURNING id, kind, (xmax = 0) AS inserted, "
    "(push_connection_id IS NOT NULL) AS meeting, etag")

#: CE-10e. The rows of ONE calendar. A row from before CE-10e (NULL) came from
#: the primary calendar. A read with no calendar (``:cal`` NULL) is the old
#: one-calendar read, and owns every row of the connection.
_OF_CALENDAR = (
    "(CAST(:cal AS text) IS NULL OR external_calendar_id = CAST(:cal AS text) "
    "OR (external_calendar_id IS NULL AND CAST(:primary AS boolean)))")

_DELETE_SQL = (
    "DELETE FROM calendar_entries WHERE organization_id = CAST(:org AS uuid) "
    "AND connection_id = CAST(:conn AS uuid) AND kind = 'external' "
    "AND external_id = :external_id AND " + _OF_CALENDAR + " "
    "RETURNING owner_email, ical_uid, recurrence_id, external_series_id, organizer_email")

#: CE-17, behind ``CALENDAR_INVITES_ORGS``. The provider deleted an event, so
#: the mailed invite of the same event must not come back as a live one. It
#: runs only when no other synced copy of the event is left, and after the whole
#: read, so a series that is written again keeps its invite. A disconnect and
#: the prune of a full read run no such statement. Two arms: a series invite
#: ends when no copy with its UID is left. Any other invite ends with the last
#: copy of its own instance. ``:one`` is False when the deleted copy was an
#: instance with no known original start, which names no one invite.
_SERIES_INVITE = "i.recurrence IS NOT NULL AND i.recurrence_id IS NULL"
_CANCEL_INVITE_SQL = (
    "UPDATE calendar_entries i SET status = 'cancelled', updated_at = now(), "
    "cancelled_at = COALESCE(i.cancelled_at, now()) "
    "WHERE i.organization_id = CAST(:org AS uuid) AND i.owner_email = :owner "
    "AND i.kind = 'invite' AND i.ical_uid = :uid AND i.status <> 'cancelled' "
    "AND i.organizer_email = :organizer "
    "AND (COALESCE(i.invite_list, 'grid') = 'grid' OR i.invite_sender = i.organizer_email) "
    "AND i.sender_auth IS DISTINCT FROM 'fail' "
    f"AND (({_SERIES_INVITE}) OR (CAST(:one AS boolean) "
    "AND i.recurrence_id IS NOT DISTINCT FROM CAST(:rid AS text))) "
    "AND NOT EXISTS (SELECT 1 FROM calendar_entries s "
    "WHERE s.organization_id = i.organization_id AND s.owner_email = i.owner_email "
    "AND s.ical_uid = i.ical_uid AND s.connection_id IS NOT NULL "
    "AND s.organizer_email = i.organizer_email "
    f"AND (({_SERIES_INVITE}) OR s.recurrence_id IS NOT DISTINCT FROM i.recurrence_id))")

#: MEET-1 review P1. The provider deleted a meeting that Metorite sent: the
#: row stays, cancelled, so the member sees it and may delete it.
_CANCEL_SENT_SQL = (
    "UPDATE calendar_entries SET status = 'cancelled', updated_at = now() "
    "WHERE organization_id = CAST(:org AS uuid) AND connection_id = CAST(:conn AS uuid) "
    "AND external_id = :external_id AND kind = 'event' AND status <> 'cancelled' "
    f"AND NOT {_SENDING.replace('calendar_entries.', '')} AND " + _OF_CALENDAR)

#: MEET-3 (§8.5 rule 22). A full read that no longer lists a sent meeting
#: cancels it, as :data:`_CANCEL_SENT_SQL` does, and never deletes it. Only a
#: meeting well inside the read window, and not written since the read began
#: (``:read_at``): a create that landed after the list is not in the list.
_PRUNE_SENT_SQL = (
    "UPDATE calendar_entries SET status = 'cancelled', updated_at = now() "
    "WHERE organization_id = CAST(:org AS uuid) AND connection_id = CAST(:conn AS uuid) "
    "AND kind = 'event' AND push_connection_id IS NOT NULL "
    "AND provider_sync_state = 'sent' AND status <> 'cancelled' "
    "AND external_id IS NOT NULL AND NOT (external_id = ANY(:seen)) "
    "AND updated_at < CAST(:read_at AS timestamptz) "
    "AND COALESCE(ends_at, CAST(end_date AS timestamptz)) > CAST(:w_start AS timestamptz) "
    "AND COALESCE(starts_at, CAST(start_date AS timestamptz)) < CAST(:w_end AS timestamptz) "
    "AND " + _OF_CALENDAR)
#: The margin of :data:`_PRUNE_SENT_SQL`: one day inside each edge of the
#: window, and a minute before the read for a clock that is not exact.
_PRUNE_MARGIN = timedelta(days=1)
_READ_SLACK = timedelta(minutes=1)

_PRUNE_SQL = (
    "DELETE FROM calendar_entries WHERE organization_id = CAST(:org AS uuid) "
    "AND connection_id = CAST(:conn AS uuid) AND kind = 'external' "
    "AND NOT (external_id = ANY(:seen)) AND " + _OF_CALENDAR)

#: CE-10e. A Google event that moved between two calendars of one account:
#: the calendar that lists it live takes the row.
MOVE_SQL = (
    "UPDATE calendar_entries SET external_calendar_id = CAST(:cal AS text), "
    "external_calendar_primary = CAST(:primary AS boolean), updated_at = now() "
    "WHERE organization_id = CAST(:org AS uuid) AND connection_id = CAST(:conn AS uuid) "
    "AND external_id = :external_id AND kind = 'external'")

#: CE-10e. The rows of the calendars that the sync no longer reads: unticked,
#: or gone from the list. A row from before CE-10e (NULL) goes only when the
#: primary calendar is not read.
DROP_CALENDARS_SQL = (
    "DELETE FROM calendar_entries WHERE organization_id = CAST(:org AS uuid) "
    "AND connection_id = CAST(:conn AS uuid) AND kind = 'external' "
    "AND CASE WHEN external_calendar_id IS NULL THEN NOT CAST(:primary_read AS boolean) "
    "ELSE NOT (external_calendar_id = ANY(CAST(:read AS text[]))) END")

_OWN_MASTERS_SQL = (
    "SELECT external_id FROM calendar_entries "
    "WHERE organization_id = CAST(:org AS uuid) AND connection_id = CAST(:conn AS uuid) "
    "AND kind = 'event' AND external_id = ANY(:ids)")

#: CE-18. The member's own answer at the provider, as the member's seat on the
#: copy. The owner comes from the connection row, never from the provider.
ANSWER_SQL = (
    "INSERT INTO calendar_entry_attendees "
    "(organization_id, entry_id, member_email, role, rsvp) "
    "VALUES (CAST(:org AS uuid), :entry, :owner, 'attendee', :rsvp) "
    "ON CONFLICT (entry_id, (COALESCE(member_email, email))) "
    "DO UPDATE SET rsvp = EXCLUDED.rsvp")
_NO_ANSWER_SQL = (
    "DELETE FROM calendar_entry_attendees WHERE organization_id = CAST(:org AS uuid) "
    "AND entry_id = :entry AND member_email = :owner")

OnMatched = Callable[[Any, str, RemoteEvent], Awaitable[None]]


@dataclass(frozen=True)
class WriteStats:
    added: int = 0
    updated: int = 0
    removed: int = 0
    skipped: int = 0


async def apply_changes(
    db: Any, org: str, conn: store.Connection, source: str, result: SyncResult,
    *, on_matched: OnMatched | None = None, calendar_id: str | None = None,
    primary: bool = True, window: Window | None = None, read_at: datetime | None = None,
) -> WriteStats:
    """Write one read into ``calendar_entries``. The owner is the connection's
    member, from the row, never from a provider field.

    CE-10e: *calendar_id* is the calendar of the read. Its delete and its
    prune touch the rows of that calendar only. The member's own answer is
    stored from the *primary* calendar only: in a calendar that a colleague
    shares, the provider's answer is the colleague's, not the member's.

    MEET-3: *window* and *read_at* are the window of a full read and the
    instant it began. With both, the prune also cancels a sent meeting that
    the read no longer lists (rule 22)."""
    scope = {"cal": calendar_id, "primary": primary}
    owner = (conn.member_email or "").strip().lower()
    if not owner:
        raise ValueError("a calendar connection has a member")
    series_ids = sorted({e.external_series_id for e in result.changes
                         if e.external_series_id and not e.deleted})
    own_masters: set[str] = set()
    if series_ids:
        rows = (await db.execute(text(_OWN_MASTERS_SQL), {
            "org": org, "conn": conn.id, "ids": series_ids})).fetchall()
        own_masters = {r.external_id for r in rows}
    added = updated = removed = skipped = 0
    seen: list[str] = []
    deleted: list[Any] = []
    for ev in result.changes:
        if ev.deleted:
            await db.execute(text(_CANCEL_SENT_SQL), {
                "org": org, "conn": conn.id, "external_id": ev.external_id, **scope})
            gone = (await db.execute(text(_DELETE_SQL), {
                "org": org, "conn": conn.id, "external_id": ev.external_id,
                **scope})).fetchall()
            removed += len(gone)
            deleted.extend(gone)
            continue
        if ev.external_series_id and ev.external_series_id in own_masters:
            skipped += 1
            continue
        seen.append(ev.external_id)
        row = (await db.execute(text(_UPSERT_SQL), {
            "org": org, "owner": owner, "title": clean_title(ev.title),
            "notes": ev.notes, "location": ev.location,
            "starts_at": ev.starts_at, "ends_at": ev.ends_at,
            "start_date": ev.start_date, "end_date": ev.end_date, "tz": ev.tz,
            "status": ev.status, "busy": ev.busy, "conference_url": ev.conference_url,
            "source": source, "conn": conn.id, "external_id": ev.external_id,
            "etag": ev.etag, "url": ev.url, "series": ev.external_series_id,
            "original_start": ev.original_start,
            "original_start_date": ev.original_start_date,
            "ical_uid": ev.ical_uid, "recurrence_id": ev.recurrence_id,
            "organizer_email": ev.organizer_email, "cal": calendar_id, "primary": primary,
            "guests_known": ev.guests is not None,
            "read_at": read_at,
        })).first()
        if row is None:
            continue  # same etag: nothing to do
        if row.kind == "event":
            if row.meeting and ev.guests is not None and row.etag == ev.etag:
                # MEET-3 rule 20: the guests of a sent meeting follow the
                # provider. A read that cut the list changes no guest.
                await _follow_guests(db, org, str(row.id), ev, conn, owner)
            if on_matched is not None:
                await on_matched(db, str(row.id), ev)
        else:
            added += row.inserted
            updated += not row.inserted
            if ev.my_rsvp and primary:
                await db.execute(text(ANSWER_SQL), {
                    "org": org, "entry": row.id, "owner": owner, "rsvp": ev.my_rsvp})
            elif not row.inserted and primary:
                await db.execute(text(_NO_ANSWER_SQL), {
                    "org": org, "entry": row.id, "owner": owner})
    if result.full:
        removed += await _prune(db, org, conn.id, seen, scope, window, read_at)
    for old in deleted if invites_allowed(org) else ():
        if old.ical_uid:
            await db.execute(text(_CANCEL_INVITE_SQL), {
                "org": org, "owner": old.owner_email, "uid": old.ical_uid,
                "rid": old.recurrence_id, "organizer": old.organizer_email,
                "one": bool(old.recurrence_id) or not old.external_series_id})
    return WriteStats(added, updated, removed, skipped)


async def _prune(
    db: Any, org: str, conn_id: str, seen: list[str], scope: dict[str, Any],
    window: Window | None, read_at: datetime | None,
) -> int:
    """The prune of a full read. A copy goes. A sent meeting is cancelled."""
    removed = (await db.execute(text(_PRUNE_SQL), {
        "org": org, "conn": conn_id, "seen": seen, **scope})).rowcount or 0
    if window is not None and read_at is not None:
        await db.execute(text(_PRUNE_SENT_SQL), {
            "org": org, "conn": conn_id, "seen": seen, **scope,
            "read_at": read_at - _READ_SLACK,
            "w_start": window.start + _PRUNE_MARGIN, "w_end": window.end - _PRUNE_MARGIN})
    return int(removed)


async def _follow_guests(
    db: Any, org: str, entry_id: str, ev: RemoteEvent, conn: store.Connection, owner: str,
) -> None:
    from gateway.calendar_sync.meetings import replace_guests

    sender = str((conn.provider_meta or {}).get("account_email") or "").strip().lower()
    await replace_guests(db, org, entry_id, [
        (g, None) for g in ev.guests or () if g not in (sender, owner)])
