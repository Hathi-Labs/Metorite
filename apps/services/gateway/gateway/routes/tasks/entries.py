"""Tasks · calendar entries — the event store of the Calendar.

Spec: ``project-docs/specs/calendar_events_reminders.md`` §3.3, §3.4, §4.1,
§9 and §10 CE-4 · **D138** · board WS-CAL.

    POST   /tasks/calendar/entries              → make one event, with my organizer row
    PATCH  /tasks/calendar/entries/{entry_id}   → change one of my events
    DELETE /tasks/calendar/entries/{entry_id}   → delete one of my events
    GET    /tasks/calendar/invites/new          → the invites of strangers (CE-16d)
    POST   /tasks/calendar/invites/{id}/choice  → Add to calendar, or Dismiss (CE-16f)

**The read is not here.** ``GET /projects/my/calendar`` stays the one read of
the Calendar (§3.4). It calls :func:`read_my_entries` inside its own tenant
session and puts the answer under the key ``entries``. The SQL of who sees an
entry lives here, beside the table it reads.

**Who sees an entry (§4.1, D138 Q2).** RLS binds the ORGANIZATION only. The
person is a second axis: the owner, and each member with an attendee row that
names them in ``member_email``. Nobody else. A guest row (``member_email``
NULL) gives nobody the entry. :data:`OWNER_ARM` and :data:`ATTENDEE_ARM`
hold the read rule once, as the two arms of :func:`_visible_ids`.

**Who changes an entry.** Only its owner, and only an entry of kind
``event``. :data:`MINE_SQL` holds that rule once, and the load, the UPDATE
and the DELETE each use it. Any other row answers 404, never 403: a
colleague's entry, an entry I only attend, and every ``external`` copy of a
provider event. So the code does not tell a caller that the row exists.

**Identity.** The owner is ``user.email``, lower case (:func:`_member`), never
a body field or a query parameter (R5). The body model forbids extra keys, so
``owner_email``, ``kind``, ``source`` and ``attendees`` answer 422.

**Attendees.** CE-4 writes ONE attendee row: the organizer row of the owner,
in the transaction of the entry. Attendee input, invite cards and RSVP belong
to CE-9.

**A meeting with guests (MEET-1, §8.5).** With ``CALENDAR_SEND_INVITES_ORGS``
on, the POST also takes ``guests``, ``connection_id`` and ``call``. The row and
its guest rows save first, as ``pending``. After the commit, with no session
open, ``calendar_sync.meetings.send`` makes ONE provider create, and Google or
Microsoft sends the invites. With the flag off, a body that names one of the
three is a 422, and no request goes. ``POST .../{id}/send`` is Try again.

**A change or a cancel of a sent meeting (MEET-3, §8.5 rules 13 to 19).**
With the flag on, a PATCH saves the change as ``pending``, and a DELETE
saves ``cancelled`` and ``pending``. After the commit, the send makes ONE
update or ONE cancel, and only when the route moved the row out of a state
that was not ``pending``. With the flag off, both answer 409
(:func:`_refuse_sent_meeting`).

**Time.** A timed entry takes ``starts_at`` and ``ends_at`` WITH a UTC offset.
A naive time is a 422, because it reads in the zone of the database session.
An all-day entry takes ``start_date`` and ``end_date`` as dates, with no zone
shift, and ``end_date`` is EXCLUSIVE (migration 331). ``tz`` is stored once
``zoneinfo`` knows it, and nothing here applies it. ``recurrence``,
``series_id`` and ``original_start`` are stored as given. CE-8 expands a
series, and nothing here does.

**The gate.** The ``/tasks`` router gives ``feature:tasks`` (D138 Q10).
``CALENDAR_EVENTS`` off makes every route here answer 404 before the shape of
the body is checked (:func:`_require_events_on`, a route dependency), and the
read runs no entry query.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from acb_auth import UserContext, get_current_user
from acb_common import get_settings
from acb_common.invite import address
from acb_common.pg_text import storable
from fastapi import Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from gateway.calendar_sync import meetings
from gateway.calendar_sync.flags import invites_allowed, send_invites_allowed
from gateway.routes.tasks.core import _tenant_session, router
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

TITLE_MAX = 200
NOTES_MAX = 10_000
LOCATION_MAX = 500
URL_MAX = 2_000
RECURRENCE_MAX = 2_000
#: Migration 331's status CHECK.
STATUSES: tuple[str, ...] = ("confirmed", "tentative", "cancelled")

_TIMED: tuple[str, str] = ("starts_at", "ends_at")
_DAYS: tuple[str, str] = ("start_date", "end_date")


# ── The flag ───────────────────────────────────────────────────────────────


def events_enabled() -> bool:
    """The switch of the event store (``calendar_events``, default off).

    The ONE reader of the setting. ``/version``, :func:`_require_events_on`
    and the read in ``routes/projects/personal.py::my_calendar`` call it.
    """
    return bool(getattr(get_settings(), "calendar_events", False))


async def _require_events_on() -> None:
    """404 while the flag is off, and nothing is written.

    A route dependency, so it runs before FastAPI checks the SHAPE of the
    body: with the flag off, valid JSON of the wrong shape answers 404, not
    422. A body that is not JSON at all still answers 422, because FastAPI
    decodes the JSON before any dependency runs. Neither writes a row.
    """
    if not events_enabled():
        raise HTTPException(status_code=404, detail="Not Found")


_ON = [Depends(_require_events_on)]


# ── Models ─────────────────────────────────────────────────────────────────


class GuestIn(BaseModel):
    """One guest of a meeting (MEET-1). The address is checked by
    ``acb_common.invite.address``."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(max_length=320)
    name: str | None = Field(None, max_length=200)


class EntryIn(BaseModel):
    """A new event. A timed pair or an all-day pair, never both.

    ``extra="forbid"``: the server decides the owner, the kind and the
    source. ``guests``, ``connection_id`` and ``call`` make a meeting that
    the provider sends (MEET-1). Each needs ``CALENDAR_SEND_INVITES_ORGS``.
    """

    model_config = ConfigDict(extra="forbid")

    guests: list[GuestIn] | None = Field(None, max_length=meetings.MAX_GUESTS)
    connection_id: UUID | None = None
    call: Literal["meet", "teams", "link", "none"] | None = None

    title: str
    notes: str | None = Field(None, max_length=NOTES_MAX)
    location: str | None = Field(None, max_length=LOCATION_MAX)
    starts_at: str | None = None
    ends_at: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    tz: str | None = None
    recurrence: str | None = Field(None, max_length=RECURRENCE_MAX)
    series_id: UUID | None = None
    original_start: str | None = None
    original_start_date: str | None = None
    status: Literal["confirmed", "tentative", "cancelled"] = "confirmed"
    busy: bool = True
    conference_url: str | None = Field(None, max_length=URL_MAX)
    task_id: UUID | None = None
    crm_deal_id: UUID | None = None
    crm_contact_id: UUID | None = None
    meeting_id: UUID | None = None


class EntryPatch(BaseModel):
    """A change to one of my events. Only the fields sent change. ``null``
    clears a nullable field. A time pair sent whole replaces the other pair.

    MEET-3: ``guests`` is the whole new guest list of a sent meeting. Any
    other event answers 422 for it."""

    model_config = ConfigDict(extra="forbid")

    guests: list[GuestIn] | None = Field(None, max_length=meetings.MAX_GUESTS)
    title: str | None = None
    notes: str | None = Field(None, max_length=NOTES_MAX)
    location: str | None = Field(None, max_length=LOCATION_MAX)
    starts_at: str | None = None
    ends_at: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    tz: str | None = None
    recurrence: str | None = Field(None, max_length=RECURRENCE_MAX)
    series_id: UUID | None = None
    original_start: str | None = None
    original_start_date: str | None = None
    status: Literal["confirmed", "tentative", "cancelled"] | None = None
    busy: bool | None = None
    conference_url: str | None = Field(None, max_length=URL_MAX)
    task_id: UUID | None = None
    crm_deal_id: UUID | None = None
    crm_contact_id: UUID | None = None
    meeting_id: UUID | None = None


class EntryModel(BaseModel):
    """One entry on the wire. It carries no tenant, and none of the sync
    columns (``connection_id``, ``external_id``, ``etag`` and the write-out
    state). ``my_role``, ``my_rsvp`` and ``my_lead_minutes`` come from MY
    attendee row, and are NULL when I have none."""

    id: str
    kind: str
    source: str
    owner_email: str
    is_mine: bool
    my_role: str | None = None
    my_rsvp: str | None = None
    my_lead_minutes: int | None = None
    title: str
    notes: str | None = None
    location: str | None = None
    all_day: bool
    starts_at: str | None = None
    ends_at: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    tz: str | None = None
    recurrence: str | None = None
    series_id: str | None = None
    original_start: str | None = None
    original_start_date: str | None = None
    status: str
    busy: bool
    conference_url: str | None = None
    external_url: str | None = None
    task_id: str | None = None
    crm_deal_id: str | None = None
    crm_contact_id: str | None = None
    meeting_id: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    #: CE-19. Where I answer a synced meeting: ``here`` (Outlook, from
    #: Metorite) or ``provider`` (Google, in Google Calendar). NULL with
    #: ``CALENDAR_RSVP_ORGS`` off, and where I have no answer to give.
    answer: Literal["here", "provider", "mail"] | None = None
    #: CE-19b. With ``answer`` = ``mail``, the address that my reply goes to.
    reply_to: str | None = None
    #: CAL-UX-4. Which synced calendar the entry came from, as
    #: ``<connection>:<calendar>``. It lets the page hide one calendar on this
    #: device. NULL for an entry of Metorite. The sync columns stay off the wire.
    calendar: str | None = None
    #: MEET-1. On my own meeting that Metorite sends: ``pending``, ``sent`` or
    #: ``failed``, and a short code for a failure. NULL for any other row.
    invite_state: str | None = None
    invite_error: str | None = None
    #: MEET-1. ``meet``, ``teams`` or ``link`` on my own meeting, else NULL.
    call: str | None = None
    #: MEET-3. On my own meeting only: the guest addresses, and the address of
    #: the account that sends it. The window of a change shows both.
    guests: list[str] | None = None
    send_from: str | None = None
    #: MEET-3 fix round P3-2. True when the meeting reached the provider once,
    #: so a cancel tells the guests even after a later send failed.
    at_provider: bool | None = None


def _answer_place(data: dict[str, Any]) -> str | None:
    if (not data["is_mine"] or data["kind"] != "external" or data["my_rsvp"] is None
            or data["status"] == "cancelled"):
        return None
    if data["source"] == "outlook":
        return "here"
    return "provider" if data["source"] == "google" and data["external_url"] else None


def _offer_mail_reply(data: dict[str, Any], row: Any, me: str) -> None:
    """CE-19b: my invite takes an answer by mail when its organizer mailed it.
    The route checks the same rule again, and more."""
    if (not data["is_mine"] or data["kind"] != "invite" or data["my_rsvp"] is None
            or data["status"] == "cancelled"):
        return
    who = (getattr(row, "organizer_email", None) or "").lower()
    if who and who != me and who == (getattr(row, "invite_sender", None) or "").lower():
        data["answer"], data["reply_to"] = "mail", who


def _wire(value: Any) -> Any:
    """A value for JSON. An instant goes out in UTC, so the answer does not
    depend on the zone of the database session. A date goes out as it is."""
    if isinstance(value, datetime):
        return (value.astimezone(UTC) if value.tzinfo else value).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    return value


_MEETING_FIELDS = ("invite_state", "invite_error", "call", "guests", "send_from",
                   "at_provider")


def _out(row: Any, me: str) -> dict[str, Any]:
    data = {
        name: _wire(getattr(row, name, None))
        for name in EntryModel.model_fields
        if name not in ("is_mine", "all_day", "calendar", *_MEETING_FIELDS)
    }
    connection = getattr(row, "connection_id", None)
    data["calendar"] = (
        f"{connection}:{getattr(row, 'external_calendar_id', None) or ''}" if connection else None
    )
    data["is_mine"] = row.owner_email == me
    data["all_day"] = row.start_date is not None
    if data["is_mine"] and getattr(row, "push_connection_id", None) is not None:
        data["invite_state"] = getattr(row, "provider_sync_state", None)
        data["invite_error"] = getattr(row, "provider_sync_error", None)
        data["call"] = getattr(row, "call_kind", None)
        data["guests"] = list(getattr(row, "guest_emails", None) or [])
        data["at_provider"] = getattr(row, "external_id", None) is not None
    return EntryModel(**data).model_dump()


# ── Inputs, checked before any write ─────────────────────────────────────


def _member(user: Any) -> str:
    """The owner, from the authenticated session only (R5), lower case.

    A caller with no address would share one bucket with every other caller
    with no address, so it is refused.
    """
    email = (getattr(user, "email", None) or "").strip().lower()
    if "@" not in email:
        raise HTTPException(
            status_code=403, detail="A calendar entry needs a signed-in member.",
        )
    return email


def _instant(value: Any, field: str) -> datetime:
    """An ISO 8601 instant WITH an offset, as UTC. A naive time is a 422."""
    raw = str(value or "").strip()
    try:
        when = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(
            status_code=422, detail=f"{field} is not an ISO 8601 time: {raw!r}.",
        ) from None
    if when.tzinfo is None or when.utcoffset() is None:
        raise HTTPException(
            status_code=422,
            detail=f"{field} needs a UTC offset, such as 2026-10-31T09:00:00+05:30.",
        )
    try:
        # A time at the edge of the calendar has no UTC form.
        return when.astimezone(UTC)
    except OverflowError:
        raise HTTPException(
            status_code=422, detail=f"{field} is out of range: {raw!r}.",
        ) from None


def _day(value: Any, field: str) -> date:
    """A calendar date, ``YYYY-MM-DD``. It has no zone and never moves."""
    raw = str(value or "").strip()
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise HTTPException(
            status_code=422, detail=f"{field} is not a date (YYYY-MM-DD): {raw!r}.",
        ) from None


def _zone(value: str | None) -> str | None:
    """An IANA zone, stored as given, or None. An unknown zone is a 422."""
    clean = (value or "").strip()
    if not clean:
        return None
    try:
        ZoneInfo(clean)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        # OSError: a key that names a directory of the zone database, such as
        # "America", fails to open as a file, and is not a zone.
        raise HTTPException(
            status_code=422, detail=f"tz is not an IANA zone: {clean!r}.",
        ) from None
    return clean


def _title(value: str | None) -> str:
    clean: str = storable((value or "").strip())
    if not clean:
        raise HTTPException(status_code=422, detail="An entry needs a title.")
    if len(clean) > TITLE_MAX:
        raise HTTPException(
            status_code=422, detail=f"A title is at most {TITLE_MAX} characters.",
        )
    return clean


def _text(value: str | None) -> str | None:
    """Free text, with each character that Postgres refuses replaced."""
    if value is None:
        return None
    clean: str = storable(value.strip())
    return clean or None


def _url(value: str | None) -> str | None:
    """A join link: ``https://`` or ``http://`` only, so a link that runs
    script never reaches the event sheet."""
    clean: str = storable((value or "").strip())
    if not clean:
        return None
    if not clean.lower().startswith(("https://", "http://")):
        raise HTTPException(
            status_code=422, detail="conference_url must start with https:// or http://.",
        )
    return clean


def _time_pair(values: dict[str, Any]) -> dict[str, Any]:
    """Exactly one complete pair, checked. The other pair comes back None.

    A timed pair is two instants with ``ends_at >= starts_at``. An all-day
    pair is two dates with ``end_date > start_date``: the end is EXCLUSIVE,
    so a one-day entry on 8 March ends on 9 March. A value that is already a
    ``datetime`` or a ``date`` comes from the stored row and is not parsed
    again.
    """
    starts, ends = values.get("starts_at"), values.get("ends_at")
    first, last = values.get("start_date"), values.get("end_date")
    timed = starts is not None or ends is not None
    all_day = first is not None or last is not None
    if timed == all_day:
        raise HTTPException(
            status_code=422,
            detail=(
                "Send one pair: starts_at and ends_at for a timed entry, or "
                "start_date and end_date for an all-day entry."
            ),
        )
    if timed:
        if starts is None or ends is None:
            raise HTTPException(
                status_code=422, detail="A timed entry needs starts_at and ends_at.",
            )
        start = starts if isinstance(starts, datetime) else _instant(starts, "starts_at")
        end = ends if isinstance(ends, datetime) else _instant(ends, "ends_at")
        if end < start:
            raise HTTPException(
                status_code=422, detail="ends_at must not be before starts_at.",
            )
        return {"starts_at": start, "ends_at": end, "start_date": None, "end_date": None}
    if first is None or last is None:
        raise HTTPException(
            status_code=422, detail="An all-day entry needs start_date and end_date.",
        )
    day0 = first if isinstance(first, date) else _day(first, "start_date")
    day1 = last if isinstance(last, date) else _day(last, "end_date")
    if day1 <= day0:
        raise HTTPException(
            status_code=422,
            detail=(
                "end_date is exclusive, so it must be after start_date. A "
                "one-day entry on 2026-03-08 ends on 2026-03-09."
            ),
        )
    return {"starts_at": None, "ends_at": None, "start_date": day0, "end_date": day1}


def _plain_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """The fields that are not a time pair, checked. Only the keys sent."""
    out: dict[str, Any] = {}
    if "title" in fields:
        out["title"] = _title(fields["title"])
    for name in ("notes", "location", "recurrence"):
        if name in fields:
            out[name] = _text(fields[name])
    if "tz" in fields:
        out["tz"] = _zone(fields["tz"])
    if "conference_url" in fields:
        out["conference_url"] = _url(fields["conference_url"])
    if "original_start" in fields:
        raw = fields["original_start"]
        out["original_start"] = None if raw is None else _instant(raw, "original_start")
    if "original_start_date" in fields:
        raw = fields["original_start_date"]
        out["original_start_date"] = None if raw is None else _day(raw, "original_start_date")
    for name in ("status", "busy"):
        if name in fields:
            out[name] = fields[name]
    for name in ("series_id", "task_id", "crm_deal_id", "crm_contact_id", "meeting_id"):
        if name in fields:
            out[name] = None if fields[name] is None else str(fields[name])
    return out


# ── SQL ────────────────────────────────────────────────────────────────────
#
# RLS adds the organization to each statement. The person is the predicate.

#: The ONE rule of who changes an entry: its owner, and only an event made in
#: Metorite. The load, the UPDATE and the DELETE each use it. An `external`
#: copy belongs to the sync of CE-10, never to a route.
MINE_SQL = "owner_email = :me AND kind = 'event'"

_MINE_FOR_UPDATE_SQL = (
    "SELECT id, starts_at, ends_at, start_date, end_date, push_connection_id, "
    "status, provider_sync_state, provider_sync_error, external_id, call_kind "
    "FROM calendar_entries "
    f"WHERE id = CAST(:id AS uuid) AND {MINE_SQL} FOR UPDATE"
)

#: The ONE rule of who sees an entry (§4.1, D138 Q2), in two arms: the
#: owner, or a member with an attendee row that names them in
#: `member_email`. The attendee arm reads `member_email` only, so a guest row
#: never matches a member. CE-10g: the attendee arm never matches a synced
#: copy (`external`). The copy is the owner's alone, and it may be a private
#: event at Google or Outlook. Fence: ``test_calendar_private_events_r8.py``.
OWNER_ARM = "e.owner_email = :me"
ATTENDEE_ARM = "x.member_email = :me AND e.kind <> 'external'"


def _visible_ids(conditions: tuple[str, ...]) -> str:
    """A UNION of the ids that I may see and that meet one of *conditions*.

    Each condition names the entry as ``e``. For each condition, one SELECT
    takes :data:`OWNER_ARM` and one takes :data:`ATTENDEE_ARM`. So each
    SELECT can use its own index: (org, owner, start) for the owner, and
    (org, member, entry) for an attendee. An OR across the two arms made the
    planner read the whole org (repair round 1, the EXPLAIN is in
    ``test_calendar_entries_r8.py``).
    """
    parts: list[str] = []
    for cond in conditions:
        parts.append(f"SELECT e.id FROM calendar_entries e WHERE {OWNER_ARM} AND {cond}")
        parts.append(
            "SELECT e.id FROM calendar_entry_attendees x "
            "JOIN calendar_entries e "
            "ON e.organization_id = x.organization_id AND e.id = x.entry_id "
            f"WHERE {ATTENDEE_ARM} AND {cond}"
        )
    return " UNION ".join(parts)


#: MEET-3. Only on my own meeting: its guests and the account that sends it.
_MY_MEETING = "e.push_connection_id IS NOT NULL AND e.owner_email = :me"
_MEETING_FACTS = (
    f"CASE WHEN {_MY_MEETING} THEN (SELECT array_agg(g.email ORDER BY g.created_at, g.id) "
    "FROM calendar_entry_attendees g WHERE g.organization_id = e.organization_id "
    "AND g.entry_id = e.id AND g.role = 'attendee' AND g.member_email IS NULL "
    "AND g.email IS NOT NULL) END AS guest_emails")


async def _fill_send_from(db: Any, me: str, found: list[dict[str, Any]], rows: Any) -> None:
    """``send_from`` of my own meetings: the address of the account that sends
    each one. It reads the account through the calendar connections seam, the
    one reader of the connections table (``test_crm_connection_scan.py``), and
    only an account of *me*."""
    from gateway.calendar_sync import connections

    seen: dict[str, str | None] = {}
    for data, row in zip(found, rows, strict=True):
        cid = getattr(row, "push_connection_id", None)
        if not data.get("is_mine") or cid is None:
            continue
        key = str(cid)
        if key not in seen:
            conn = await connections.get_connection(db, str(row.organization_id), key)
            mine = conn is not None and (conn.member_email or "").strip().lower() == me
            meta = (conn.provider_meta or {}) if mine else {}
            seen[key] = meta.get("account_email") if isinstance(meta, dict) else None
        data["send_from"] = seen[key]


def _select_sql(conditions: tuple[str, ...]) -> str:
    """The entries of :func:`_visible_ids`, each with MY attendee row."""
    return (
        "SELECT e.*, a.role AS my_role, a.rsvp AS my_rsvp, "
        f"a.lead_minutes AS my_lead_minutes, {_MEETING_FACTS} "
        f"FROM ({_visible_ids(conditions)}) v "
        "JOIN calendar_entries e ON e.id = v.id "
        "LEFT JOIN calendar_entry_attendees a "
        "ON a.entry_id = e.id AND a.member_email = :me"
    )


#: The window `[start, end)`, as two conditions, one for each index. A timed
#: entry overlaps it, and an entry of no length counts at its start. An
#: all-day entry is compared by date, on the UTC window with one day of slack
#: on each side, as `projects/calendar.py` does. The client places it, and
#: only the client knows the zone of the viewer.
_TIMED_SQL = "e.starts_at < :end AND (e.ends_at > :start OR e.starts_at = :start)"
_ALL_DAY_SQL = "e.start_date < :end_date AND e.end_date > :start_date"
_WINDOW = (_TIMED_SQL, _ALL_DAY_SQL)

_ORDER_SQL = (
    " ORDER BY COALESCE(e.start_date, (e.starts_at AT TIME ZONE 'UTC')::date), "
    "e.starts_at NULLS FIRST, e.created_at, e.id"
)

#: Each column that a POST or a PATCH may write, in a fixed order.
#: Identifiers come from this tuple only. Every value is a bound parameter.
_WRITE_COLUMNS: tuple[str, ...] = (
    "title", "notes", "location", "starts_at", "ends_at", "start_date",
    "end_date", "tz", "recurrence", "series_id", "original_start",
    "original_start_date", "status", "busy", "conference_url", "task_id",
    "crm_deal_id", "crm_contact_id", "meeting_id",
)
_UUID_COLUMNS = frozenset({"series_id", "task_id", "crm_deal_id", "crm_contact_id", "meeting_id"})


def _bind(column: str) -> str:
    return f"CAST(:{column} AS uuid)" if column in _UUID_COLUMNS else f":{column}"


# ── One event across sources (CE-17, §8.4 rule 3) ──────────────────────────
#
# A READ rule, and nothing is deleted. So a disconnect brings the mailed entry
# back. Each EXISTS reads the whole table, never the window: a synced copy that
# moved out of the window still wins.


def _same_event(a: str, b: str) -> str:
    """True when rows *a* and *b* are one event: one UID and one instance.

    A row with no RECURRENCE-ID matches only another single event. An instance
    whose original start is unknown has a series id and no RECURRENCE-ID, so it
    matches nothing."""
    return (
        f"{a}.ical_uid = {b}.ical_uid "
        f"AND {a}.recurrence_id IS NOT DISTINCT FROM {b}.recurrence_id "
        f"AND ({a}.recurrence_id IS NOT NULL "
        f"OR ({a}.external_series_id IS NULL AND {b}.external_series_id IS NULL))"
    )


def trusted_invite(invite: str) -> str:
    """True when the organizer that *invite* claims may be believed: its sender
    is known, or the organizer mailed it. A mail whose sender check failed is
    never believed (CE-16i item 1). ``writer._CANCEL_INVITE_SQL`` holds the
    same rule."""
    return (f"((COALESCE({invite}.invite_list, 'grid') = 'grid' "
            f"OR {invite}.invite_sender = {invite}.organizer_email) "
            f"AND {invite}.sender_auth IS DISTINCT FROM 'fail')")


def _invite_of(invite: str, synced: str) -> str:
    """True when the synced row *synced* is the event of the invite *invite*.
    Both name the same organizer (CE-16a). A stranger who knows a UID can put
    an event with it in an account, but then the organizer differs, and both
    show. An invite of the list ``new`` matches only when its organizer mailed
    it. So a stranger who names the real organizer never links their mail to
    the real event.
    An invite for a whole series (a rule and no RECURRENCE-ID) is the event of
    every synced instance with its UID."""
    return (
        f"{invite}.organizer_email = {synced}.organizer_email AND "
        f"{trusted_invite(invite)} AND "
        f"(({invite}.recurrence IS NOT NULL AND {invite}.recurrence_id IS NULL "
        f"AND {invite}.ical_uid = {synced}.ical_uid) "
        f"OR (({invite}.recurrence IS NULL OR {invite}.recurrence_id IS NOT NULL) "
        f"AND {_same_event(invite, synced)}))"
    )


#: A mailed invite hides when I hold a synced copy of it. A cancelled copy
#: hides it too, because the provider holds the live state.
_NOT_SHADOWED_INVITE = (
    "NOT (e.kind = 'invite' AND e.owner_email = :me AND e.ical_uid IS NOT NULL "
    "AND EXISTS (SELECT 1 FROM calendar_entries s "
    "WHERE s.organization_id = e.organization_id AND s.owner_email = :me "
    f"AND s.connection_id IS NOT NULL AND {_invite_of('e', 's')}))"
)

#: Google and Outlook may both hold one meeting. One copy shows: a live copy
#: before a cancelled one, then the copy that I answered best (CE-18), then an
#: Outlook copy, because Metorite can answer it (CE-10i-4), then a fixed order. Two rows of ONE calendar of one account are the
#: provider's own two events, so both stay. Two calendars of one account may
#: hold the same meeting (CE-10e), so one copy shows: the copy of the
#: member's own (primary) calendar first. A row from before CE-10e
#: has no calendar, and such a pair of one account both stay. The two copies
#: must also start together. A stranger who knows a UID can put an event with it in one
#: account, and one account may not hold a move yet. In each case both show.
def _answer_rank(row: str) -> str:
    """0 for an accept, up to 4 for a decline. A copy that asks me (2) comes
    before a copy with no seat of mine (3), so the buttons show (CE-10i-4)."""
    return (
        "COALESCE((SELECT CASE y.rsvp WHEN 'accepted' THEN 0 WHEN 'tentative' THEN 1 "
        "WHEN 'needs_action' THEN 2 ELSE 4 END FROM calendar_entry_attendees y "
        f"WHERE y.organization_id = {row}.organization_id AND y.entry_id = {row}.id "
        "AND y.member_email = :me), 3)")


def same_meeting(a: str, b: str) -> str:
    """True when the synced rows *a* and *b* are copies of one meeting in two
    accounts: one event (:func:`_same_event`) of one organizer that starts
    together. So a stranger who knows the UID hides nothing, and takes no
    answer."""
    return (f"{_same_event(a, b)} "
            f"AND {a}.organizer_email IS NOT DISTINCT FROM {b}.organizer_email "
            f"AND {a}.starts_at IS NOT DISTINCT FROM {b}.starts_at "
            f"AND {a}.start_date IS NOT DISTINCT FROM {b}.start_date")


_NOT_SECOND_COPY = (
    "NOT (e.kind = 'external' AND e.owner_email = :me AND e.ical_uid IS NOT NULL "
    "AND EXISTS (SELECT 1 FROM calendar_entries t "
    "WHERE t.organization_id = e.organization_id AND t.owner_email = :me "
    f"AND t.kind = 'external' AND {same_meeting('t', 'e')} "
    "AND (t.connection_id <> e.connection_id "
    "OR t.external_calendar_id <> e.external_calendar_id) "
    "AND (t.status = 'cancelled', COALESCE(t.external_calendar_primary, true) = false, "
    f"{_answer_rank('t')}, t.source <> 'outlook', t.source, t.connection_id, COALESCE(t.external_calendar_id, '')) "
    "< (e.status = 'cancelled', COALESCE(e.external_calendar_primary, true) = false, "
    f"{_answer_rank('e')}, e.source <> 'outlook', e.source, e.connection_id, COALESCE(e.external_calendar_id, ''))))"
)

# ── One meeting from two senders (CE-16k, §8.4 rule 3) ─────────────────────
#
# An entry belongs to the address that sent it. When the organizer and a known
# colleague (or a delegate) both mail one meeting, I hold two grid rows. A READ
# rule shows one, and nothing is deleted.


def _twin_rank(row: str) -> str:
    """The order of the invites of one meeting. The lowest row shows: a trusted
    row, then the row that the organizer mailed, then a checked sender, then
    the higher SEQUENCE, then the newer DTSTAMP, then the id."""
    return (
        f"(NOT {trusted_invite(row)}, "
        f"{row}.invite_sender IS DISTINCT FROM {row}.organizer_email, "
        f"{row}.sender_auth IS DISTINCT FROM 'pass', "
        f"-COALESCE({row}.ical_sequence, 0), "
        f"COALESCE(-extract(epoch FROM {row}.ical_dtstamp)::float8, "
        "'Infinity'::float8), "
        f"{row}.id)")


def _twin_of(twin: str, row: str) -> str:
    """True when *twin* is another of my invites of the meeting of *row* (one
    UID, one instance and one organizer), and it may hide *row*. Only a trusted row on the grid hides: a row of "New
    invites" that I did not add, a dismissed row and a failed sender never do.
    A cancelled twin still hides, so the struck meeting never gives way to a
    live copy of another sender."""
    return (
        f"{twin}.organization_id = {row}.organization_id "
        f"AND {twin}.owner_email = :me AND {twin}.kind = 'invite' "
        f"AND {twin}.id <> {row}.id AND {_same_event(twin, row)} "
        # Review P1: a meeting of another organizer with the same UID is
        # another meeting. It shows beside this one, and it hides nothing.
        f"AND {twin}.organizer_email = {row}.organizer_email "
        f"AND {trusted_invite(twin)} "
        f"AND (COALESCE({twin}.invite_list, 'grid') = 'grid' "
        f"OR {twin}.member_choice IS NOT DISTINCT FROM 'added') "
        f"AND {twin}.member_choice IS DISTINCT FROM 'dismissed'")


#: Of my invites of one meeting, one shows. Each EXISTS reads the whole table,
#: never the window, as CE-17 does.
_NOT_TWIN_INVITE = (
    "NOT (e.kind = 'invite' AND e.owner_email = :me AND e.ical_uid IS NOT NULL "
    "AND EXISTS (SELECT 1 FROM calendar_entries t "
    f"WHERE {_twin_of('t', 'e')} AND {_twin_rank('t')} < {_twin_rank('e')}))"
)


#: The mail of the invite, on the synced copy that took its place. Only on my
#: own row, from my own invite. An invite with no mail takes the mail of a
#: twin that it hides (CE-16k).
_LINKED_MAIL = (
    "(SELECT i.mail_message_id FROM calendar_entries i "
    "WHERE e.owner_email = :me "
    "AND i.organization_id = e.organization_id AND i.owner_email = :me AND i.kind = 'invite' AND i.mail_message_id IS NOT NULL "
    f"AND ((e.connection_id IS NOT NULL AND {_invite_of('i', 'e')}) "
    "OR (e.kind = 'invite' AND e.mail_message_id IS NULL AND i.id <> e.id "
    f"AND {_same_event('i', 'e')} AND i.organizer_email = e.organizer_email "
    f"AND {trusted_invite('i')})) "
    "ORDER BY (i.recurrence_id IS NULL), i.created_at, i.id LIMIT 1)"
)


#: A mailed invite of a stranger waits in "New invites", and never on the grid
#: or in the chat (rule 8). A cancelled invite shows struck for 24 hours.
_ON_THE_GRID = (
    "NOT (e.kind = 'invite' AND (e.member_choice IS NOT DISTINCT FROM 'dismissed' "
    "OR (e.invite_list IS NOT DISTINCT FROM 'new' "
    "AND e.member_choice IS DISTINCT FROM 'added') "
    "OR (e.status = 'cancelled' AND e.cancelled_at < now() - interval '24 hours')))"
)


def _read_sql(invites: bool) -> str:
    """The window read. With the invites flag off, no mailed entry shows and no
    match with a mailed invite runs. One meeting in several accounts shows once
    with the flag on or off (CE-10i-4, D267)."""
    sql = _select_sql(_WINDOW)
    if not invites:
        return sql + f" WHERE e.kind <> 'invite' AND {_NOT_SECOND_COPY}" + _ORDER_SQL
    sql = sql.replace(
        "SELECT e.*, ", f"SELECT e.*, {_LINKED_MAIL} AS linked_mail_id, ", 1)
    where = " AND ".join((
        _ON_THE_GRID, _NOT_SHADOWED_INVITE, _NOT_TWIN_INVITE, _NOT_SECOND_COPY))
    return sql + " WHERE " + where + _ORDER_SQL


def _with_mail(data: dict[str, Any], row: Any) -> dict[str, Any]:
    """*data* with ``mail_message_id``, on my own row only."""
    if data["is_mine"]:
        mail = row.mail_message_id or row.linked_mail_id
        data["mail_message_id"] = None if mail is None else str(mail)
    return data


async def read_my_entries(
    db: Any, me: str, start: datetime, end: datetime, *, invites: bool = False,
    rsvp: bool = False, mail_rsvp: bool = False,
) -> list[dict[str, Any]]:
    """The entries in ``[start, end)`` that I own or attend, on *db*.

    The caller opened *db* with the tenant session, so RLS gives the org, and
    the two arms of :func:`_visible_ids` give the person. *me* is the
    session's address, lower case. A cancelled entry comes back with its
    ``status`` (CE-8 hides it). A repeat rule is not expanded (CE-8).
    """
    if "@" not in me:
        return []
    params = {
        "me": me, "start": start, "end": end,
        "start_date": _utc_day(start, -1),
        "end_date": _utc_day(end, 1),
    }
    rows = (await db.execute(text(_read_sql(invites)), params)).fetchall()
    if invites:
        found = [_with_mail(_out(row, me), row) for row in rows]
    else:
        found = [_out(row, me) for row in rows]
    if rsvp:
        for data in found:
            data["answer"] = _answer_place(data)
    if invites and mail_rsvp:
        for data, row in zip(found, rows, strict=True):
            _offer_mail_reply(data, row, me)
    await _fill_send_from(db, me, found, rows)
    return found


#: CRX 8c. The instant that an entry sits at: its start, or midnight UTC of its
#: first day. One expression, so the order of a page is the same on every page.
_AT_SQL = "COALESCE(e.starts_at, (e.start_date::timestamp AT TIME ZONE 'UTC'))"

#: The columns of a meeting on a CRM timeline. No ``notes``: a timeline line
#: names the meeting and places it. The entry holds the rest.
_RECORD_COLUMNS = (
    "e.id, e.title, e.location, e.starts_at, e.ends_at, e.start_date, e.end_date, "
    "e.status, e.owner_email, e.conference_url"
)


async def read_record_entries(
    db: Any, me: str, *, column: str, record_id: str, addresses: tuple[str, ...],
    limit: int,
) -> list[dict[str, Any]]:
    """The entries that I may see, and that a CRM record owns, newest first.

    CRX 8c, ``crm_complete.md`` §14. An entry belongs to the record when its
    ``column`` (``crm_deal_id`` or ``crm_contact_id``, migration 331) names it,
    or when a guest row of the entry holds one of *addresses*. The person is
    the two arms of :func:`_visible_ids`, the rule of the Calendar, and no
    second rule. So the private entry of a colleague never comes back, even
    when its guest is the contact of the record. A cancelled entry and a
    mailed invite are left out, as the grid leaves them out. ONE query,
    whatever the number of entries.
    """
    if column not in ("crm_deal_id", "crm_contact_id") or "@" not in me:
        return []
    params: dict[str, Any] = {"me": me, "rid": record_id, "limit": limit}
    conditions = [f"e.{column} = CAST(:rid AS uuid)"]
    if addresses:
        marks = []
        for index, address in enumerate(sorted(set(addresses))):
            params[f"addr_{index}"] = address.strip().lower()
            marks.append(f":addr_{index}")
        conditions.append(
            "EXISTS (SELECT 1 FROM calendar_entry_attendees g "
            "WHERE g.organization_id = e.organization_id AND g.entry_id = e.id "
            "AND g.member_email IS NULL "
            f"AND LOWER(g.email) IN ({', '.join(marks)}))"
        )
    rows = (await db.execute(text(
        f"SELECT {_RECORD_COLUMNS}, {_AT_SQL} AS at "
        f"FROM ({_visible_ids(tuple(conditions))}) v "
        "JOIN calendar_entries e ON e.id = v.id "
        f"WHERE e.status <> 'cancelled' AND e.kind <> 'invite' AND {_NOT_SECOND_COPY} "
        "ORDER BY at DESC, e.id DESC LIMIT :limit"
    ), params)).fetchall()
    return [
        {
            "id": str(row.id),
            "title": row.title,
            "location": row.location,
            "conference_url": row.conference_url,
            "starts_at": _wire(row.starts_at),
            "ends_at": _wire(row.ends_at),
            "start_date": _wire(row.start_date),
            "end_date": _wire(row.end_date),
            "all_day": row.start_date is not None,
            "status": row.status,
            "owner_email": row.owner_email,
            "is_mine": row.owner_email == me,
            "at": _wire(row.at),
        }
        for row in rows
    ]


#: Rule 8 of §8.4: the invites of strangers that still wait. The same two arms
#: as each read, and only MY rows. A past or cancelled invite is not listed.
_NEW_INVITES_SQL = (
    _select_sql((
        "e.kind = 'invite' AND e.invite_list = 'new' AND e.member_choice IS NULL "
        "AND e.status <> 'cancelled' "
        "AND (e.ends_at > now() OR e.starts_at > now() OR e.end_date > CURRENT_DATE)",
    ))
    + " WHERE e.owner_email = :me AND " + _NOT_SHADOWED_INVITE
    + " AND " + _NOT_TWIN_INVITE + _ORDER_SQL + " LIMIT :limit"
)
NEW_INVITES_MAX = 50


async def read_new_invites(db: Any, me: str) -> list[dict[str, Any]]:
    """My "New invites" list, in the shape of the read, with ``sender``: the
    address that mailed the invite. Every text field is a stranger's text."""
    rows = (await db.execute(
        text(_NEW_INVITES_SQL), {"me": me, "limit": NEW_INVITES_MAX},
    )).fetchall()
    return [{**_out(row, me), "sender": row.invite_sender or row.organizer_email}
            for row in rows]


#: CE-16f: my choice on one waiting invite of a stranger. ``invite_list``
#: stays ``new``, so the UID match still does not trust the invite. The choice
#: takes each waiting date of the same UID from the same sender. One choice
#: only: a second call finds no waiting row.
_CHOOSE_INVITE_SQL = (
    "UPDATE calendar_entries SET member_choice = :choice, updated_at = now() "
    "WHERE owner_email = :me AND kind = 'invite' "
    "AND invite_list = 'new' AND member_choice IS NULL "
    "AND (id = CAST(:id AS uuid) OR (ical_uid, invite_sender) IN ("
    "SELECT ical_uid, invite_sender FROM calendar_entries "
    "WHERE id = CAST(:id AS uuid) AND owner_email = :me AND kind = 'invite' "
    "AND invite_list = 'new' AND member_choice IS NULL)) RETURNING id"
)


#: The Undo of a choice: the same rows wait again.
_UNCHOOSE_INVITE_SQL = (
    "UPDATE calendar_entries SET member_choice = NULL, updated_at = now() "
    "WHERE owner_email = :me AND kind = 'invite' "
    "AND invite_list = 'new' AND member_choice IS NOT NULL "
    "AND (id = CAST(:id AS uuid) OR (ical_uid, invite_sender) IN ("
    "SELECT ical_uid, invite_sender FROM calendar_entries "
    "WHERE id = CAST(:id AS uuid) AND owner_email = :me AND kind = 'invite' "
    "AND invite_list = 'new' AND member_choice IS NOT NULL)) RETURNING id"
)


async def choose_new_invite(db: Any, me: str, entry_id: Any, choice: str) -> list[str]:
    """Store *choice* on my invite *entry_id*, and return the ids that changed.
    ``waiting`` takes a choice back. An empty list: no row of mine was there."""
    sql = _UNCHOOSE_INVITE_SQL if choice == "waiting" else _CHOOSE_INVITE_SQL
    params = {"id": str(entry_id), "me": me}
    if choice != "waiting":
        params["choice"] = choice
    return [str(r.id) for r in (await db.execute(text(sql), params)).fetchall()]


def _utc_day(when: datetime, slack: int) -> date:
    """The UTC date of *when*, moved by *slack* days, inside the range of
    ``date``. A window at the edge of the calendar (year 1 or year 9999)
    then reads the entries as any window does, and never raises
    ``OverflowError`` (repair round 1)."""
    try:
        return when.astimezone(UTC).date() + timedelta(days=slack)
    except OverflowError:
        return date.max if slack > 0 else date.min


async def _read_one(db: Any, entry_id: Any, me: str) -> dict[str, Any]:
    """One entry in the shape of the read, under the same rule, or 404."""
    row = (await db.execute(
        text(_select_sql(("e.id = CAST(:id AS uuid)",))),
        {"id": str(entry_id), "me": me},
    )).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    found = [_out(row, me)]
    await _fill_send_from(db, me, found, [row])
    return found[0]


async def _load_mine(db: Any, entry_id: UUID, me: str) -> Any:
    """My event, locked for this transaction, with its time pair, or 404.

    The lock serialises two writes to one entry. Any row that is not mine,
    and every `external` row, is a 404, the same answer as a row that does
    not exist.
    """
    row = (await db.execute(
        text(_MINE_FOR_UPDATE_SQL), {"id": str(entry_id), "me": me},
    )).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    return row


def _free_meeting(stored: Any) -> bool:
    """A meeting row that a route changes as a plain event (review P1 and
    P2, §8.5 rule 13): a meeting that the provider cancelled (the sync, or an
    update that found it gone, wrote ``cancelled`` and ``sent``), and a send
    that failed before any request, with no provider event."""
    if getattr(stored, "push_connection_id", None) is None:
        return True
    state = getattr(stored, "provider_sync_state", None)
    if getattr(stored, "status", None) == "cancelled" and state in ("sent", None):
        return True
    if (getattr(stored, "status", None) == "cancelled" and state == "failed"
            and getattr(stored, "provider_sync_error", None) == meetings.CANCEL_AT_PROVIDER):
        return True  # Metorite could not find it to cancel it: the member did, in Outlook
    return (state == "failed" and getattr(stored, "external_id", None) is None
            and getattr(stored, "provider_sync_error", None) in meetings.NOTHING_SENT)


def _refuse_sent_meeting(stored: Any) -> None:
    """With ``CALENDAR_SEND_INVITES_ORGS`` off, a meeting that Metorite sends
    (or sent) is not changed or deleted here (§8.5 rules 6 and 13): the
    guests would not hear of it, and a delete during the send would leave a
    live invite that Metorite no longer tracks (audit P1-3)."""
    if _free_meeting(stored):
        return
    raise HTTPException(
        status_code=409,
        detail="Change or cancel a sent meeting in Google or Outlook for now.")


def _sends_change(stored: Any, org: str | None, me: str) -> bool:
    """MEET-3. True when a change of *stored* goes to the provider. With the
    flag off, a sent meeting answers 409 here and changes nothing."""
    if stored.push_connection_id is None:
        return False
    if not send_invites_allowed(org, me):
        _refuse_sent_meeting(stored)
        return False
    return not _free_meeting(stored)


#: Rule 13. A change of a sent meeting cannot name these.
_NOT_A_MEETING_CHANGE = ("status", "recurrence", "series_id")


async def _require_my_series(db: Any, series_id: str, me: str, *, entry_id: str | None) -> None:
    """``series_id`` names a master: one of MY events, not the entry itself,
    and not an instance of another series. An entry that is already the
    master of others cannot become an instance. So a link is one step deep,
    and no cycle such as A to B and B to A can form (repair round 1).

    It is stored as given (CE-8 expands it). The check also stops a link
    from my entry to an entry of a colleague, which CE-8 could otherwise
    read. The master row is locked for the transaction, so two crossed
    writes wait for each other and cannot both pass.
    """
    if entry_id is not None and series_id == entry_id:
        raise HTTPException(status_code=422, detail="An entry cannot be its own series.")
    master = (await db.execute(
        text(
            "SELECT series_id FROM calendar_entries "
            f"WHERE id = CAST(:sid AS uuid) AND {MINE_SQL} FOR UPDATE"
        ),
        {"sid": series_id, "me": me},
    )).fetchone()
    if master is None:
        raise HTTPException(status_code=422, detail="series_id names no event of yours.")
    if master.series_id is not None:
        raise HTTPException(
            status_code=422,
            detail="series_id names an instance of another series. Name its master.",
        )
    if entry_id is not None and (await db.execute(
        text("SELECT 1 FROM calendar_entries WHERE series_id = CAST(:id AS uuid) LIMIT 1"),
        {"id": entry_id},
    )).fetchone() is not None:
        raise HTTPException(
            status_code=422,
            detail="This entry is the master of a series, so it cannot join another series.",
        )


# ── Routes ─────────────────────────────────────────────────────────────────


@router.get("/calendar/invites/new", dependencies=_ON)
async def list_new_invites(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The invites of strangers (CE-16d). Empty while ``CALENDAR_INVITES_ORGS``
    does not name the org. A dispatched run reads no calendar entry (H-444)."""
    me = _member(user)
    if getattr(user, "run_agent", None) or not invites_allowed(
            str(user.organization_id or "") or None):
        return {"invites": []}
    async with _tenant_session() as db:
        return {"invites": await read_new_invites(db, me)}


class InviteChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    choice: Literal["added", "dismissed", "waiting"]


@router.post("/calendar/invites/{entry_id}/choice", dependencies=_ON)
async def choose_invite(
    entry_id: UUID, payload: InviteChoice,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Add to calendar, Dismiss, or ``waiting`` for their Undo (CE-16f). None
    sends anything to the sender. A flag-off org, a dispatched run and a row
    that is not mine in the right state all answer 404."""
    me = _member(user)
    if getattr(user, "run_agent", None) or not invites_allowed(
            str(user.organization_id or "") or None):
        raise HTTPException(status_code=404, detail="Not Found")
    async with _tenant_session() as db:
        ids = await choose_new_invite(db, me, entry_id, payload.choice)
        if not ids:
            raise HTTPException(status_code=404, detail="Invite not found")
    return {"ok": True, "choice": payload.choice, "ids": ids}


# ── A meeting with guests (MEET-1, §8.5) ───────────────────────────────────

#: One answer for every account that is not mine, so the answer does not tell
#: that a row of another member or another org exists (rule 2).
NOT_MY_ACCOUNT = "connection_id names no calendar account of yours."


def _is_meeting(payload: EntryIn) -> bool:
    return (payload.guests is not None or payload.connection_id is not None
            or payload.call is not None)


def _require_person(user: Any) -> None:
    """Rule 4: a guest comes from the member's own press. An outside agent, a
    sandbox and a dispatched run send no invite."""
    if (getattr(user, "agent", None) is not None or getattr(user, "sandbox", None) is not None
            or getattr(user, "run_agent", None)):
        raise HTTPException(
            status_code=403, detail="Only the member can send a meeting, with a press.")


def _guests(raw: list[GuestIn] | None, me: str) -> list[tuple[str, str | None]]:
    """The guest list, checked, lower case, with no twin and without me."""
    out: dict[str, str | None] = {}
    for guest in raw or ():
        email = address(guest.email)
        if email is None:
            raise HTTPException(status_code=422, detail=f"Not an email address: {guest.email!r}.")
        if email == me or email in out:
            continue
        name = _text(guest.name)
        out[email] = name[:200] if name else None
    return list(out.items())


def _check_call(call: str | None, guests: list[Any], values: dict[str, Any]) -> str | None:
    """The call of the row: ``meet``, ``teams``, ``link`` or ``None``."""
    if call in (None, "none"):
        return None
    if call == "link":
        if not values.get("conference_url"):
            raise HTTPException(status_code=422, detail="call link needs conference_url.")
        return "link"
    if values.get("conference_url"):
        raise HTTPException(
            status_code=422, detail="conference_url goes with call link only.")
    return call


async def _meeting_account(db: Any, org: str, me: str, connection_id: UUID) -> Any:
    """A connected calendar account of *me* in this org, else 422 (rule 2)."""
    from gateway.calendar_sync import connections

    conn = await connections.get_connection(db, org, str(connection_id))
    if (conn is None or (conn.member_email or "").strip().lower() != me
            or conn.status != "connected"):
        raise HTTPException(status_code=422, detail=NOT_MY_ACCOUNT)
    return conn


async def _check_limit(db: Any, org: str, me: str) -> None:
    """Rule 5, under a lock of the member, so two fast requests cannot both
    pass it."""
    await db.execute(text(meetings.LIMIT_LOCK_SQL), {"key": f"calendar.meeting:{org}:{me}"})
    sent = (await db.execute(text(meetings.COUNT_SQL), {"me": me})).scalar() or 0
    if int(sent) >= meetings.DAILY_LIMIT:
        raise HTTPException(
            status_code=429,
            detail=f"You can send {meetings.DAILY_LIMIT} meetings in 24 hours. Try again later.")


#: MEET-3 rule 18. The cancel of a sent meeting, saved first.
_CANCEL_PENDING_SQL = (
    "UPDATE calendar_entries SET status = 'cancelled', provider_sync_state = 'pending', "
    f"provider_sync_error = NULL, updated_at = now() WHERE id = CAST(:id AS uuid) AND {MINE_SQL}")


def _check_meeting_change(
    user: Any, stored: Any, changes: dict[str, Any], values: dict[str, Any],
) -> None:
    """Rule 13 and rule 4, before any write."""
    _require_person(user)
    named = [k for k in _NOT_A_MEETING_CHANGE if k in changes]
    if named:
        raise HTTPException(
            status_code=422, detail=f"A sent meeting cannot change {', '.join(named)}.")
    if stored.status == "cancelled":
        raise HTTPException(status_code=409, detail="This meeting is being cancelled.")
    if "conference_url" in values:
        if stored.call_kind != "link":
            raise HTTPException(
                status_code=422, detail="conference_url goes with call link only.")
        if not values["conference_url"]:
            raise HTTPException(status_code=422, detail="call link needs conference_url.")


async def _meeting_guests(
    db: Any, org: str, me: str, stored: Any, raw: list[GuestIn] | None,
) -> list[tuple[str, str | None]]:
    """Rules 2 and 3 on a new guest list: checked, with no twin, without me
    and without the account that sends."""
    from gateway.calendar_sync import connections

    guests = _guests(raw, me)
    conn = await connections.get_connection(db, org, str(stored.push_connection_id))
    account = str((conn.provider_meta if conn else {}).get("account_email") or "").strip().lower()
    return [(e, n) for e, n in guests if e != account]


async def _send_after(org: str | None, entry_id: UUID, me: str, stored: Any) -> None:
    """Rule 14: a route starts a send only when it moved the row out of a
    state that is not ``pending``. A send in flight finds the change at its
    write-back (rule 15). A row that failed may have reached the provider,
    so its send reads the event first."""
    if stored.provider_sync_state == "pending":
        return
    assert org is not None
    # After ``changed_at_provider`` the row holds the provider's fields and
    # etag, so the next change goes with If-Match and no read (fix round P1-A).
    retry = (stored.provider_sync_state == "failed"
             and stored.provider_sync_error != "changed_at_provider")
    await meetings.send(org, str(entry_id), me, retry=retry)


_INSERT_GUEST_SQL = (
    "INSERT INTO calendar_entry_attendees (entry_id, email, display_name, role, rsvp) "
    "VALUES (CAST(:id AS uuid), :email, :name, 'attendee', 'needs_action')")


@router.post("/calendar/entries", status_code=201, dependencies=_ON)
async def create_entry(
    payload: EntryIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Make one event of kind ``event`` and source ``metorite``, and the
    organizer row of the caller, in one transaction.

    With ``guests``, ``connection_id`` or ``call`` (MEET-1), the row and its
    guest rows save as ``pending``, and after the commit the provider sends
    the meeting once (§8.5 rule 6). No session is open during that call."""
    me = _member(user)
    org = str(user.organization_id or "") or None
    meeting = _is_meeting(payload)
    if meeting:
        if not send_invites_allowed(org, me):
            raise HTTPException(
                status_code=422,
                detail="Sending invites is not on for this organization.")
        _require_person(user)
    fields = payload.model_dump(exclude={"guests", "connection_id", "call"})
    values = _plain_fields(fields)
    values.update(_time_pair(fields))
    guests: list[tuple[str, str | None]] = []
    call: str | None = None
    if meeting:
        guests = _guests(payload.guests, me)
        call = _check_call(payload.call, guests, values)
        if payload.connection_id is None:
            raise HTTPException(
                status_code=422, detail="A meeting needs connection_id: the account to send from.")
        if values.get("recurrence") or values.get("series_id"):
            raise HTTPException(
                status_code=422, detail="A meeting that repeats cannot be sent yet.")
    columns = [c for c in _WRITE_COLUMNS if c in values]
    async with _tenant_session() as db:
        push: dict[str, Any] = {}
        if meeting:
            assert org is not None and payload.connection_id is not None
            conn = await _meeting_account(db, org, me, payload.connection_id)
            word = meetings.PUSH_WORD.get(conn.provider)
            if call in ("meet", "teams") and meetings.CALL_OF_PROVIDER.get(word or "") != call:
                raise HTTPException(
                    status_code=422,
                    detail=("Google Meet needs a Google account, and Teams needs an "
                            "Outlook account."))
            account = str(conn.provider_meta.get("account_email") or "").strip().lower()
            # Rule 3: the address of the account that sends is not a guest.
            guests = [(e, n) for e, n in guests if e != account]
            await _check_limit(db, org, me)
            push = {"push_to_provider": word, "provider_sync_state": "pending",
                    "push_connection_id": conn.id, "call_kind": call}
        if values.get("series_id") is not None:
            await _require_my_series(db, values["series_id"], me, entry_id=None)
        extra = list(push)
        binds = [_bind(c) for c in columns] + [
            "CAST(:push_connection_id AS uuid)" if c == "push_connection_id" else f":{c}"
            for c in extra]
        row = (await db.execute(
            text(
                f"INSERT INTO calendar_entries (owner_email, kind, source, "
                f"{', '.join([*columns, *extra])}) "
                f"VALUES (:me, 'event', 'metorite', {', '.join(binds)}) RETURNING id"
            ),
            {"me": me, **{c: values[c] for c in columns}, **push},
        )).fetchone()
        await db.execute(
            text(
                "INSERT INTO calendar_entry_attendees (entry_id, member_email, role, rsvp) "
                "VALUES (CAST(:id AS uuid), :me, 'organizer', 'accepted')"
            ),
            {"id": str(row.id), "me": me},
        )
        for email, name in guests:
            await db.execute(text(_INSERT_GUEST_SQL), {"id": str(row.id), "email": email, "name": name})
        if not meeting:
            return await _read_one(db, row.id, me)
    # The commit is done, and no session is open: one provider create.
    assert org is not None
    await meetings.send(org, str(row.id), me)
    async with _tenant_session() as db:
        return await _read_one(db, row.id, me)


@router.post("/calendar/entries/{entry_id}/send", dependencies=_ON)
async def send_again(
    entry_id: UUID, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Try again for one of my meetings that failed, or that waits with no
    send (§8.5 rule 7). A sent meeting answers 409 and sends nothing. Google
    reads the event first, so a lost answer never sends a second invite."""
    me = _member(user)
    org = str(user.organization_id or "") or None
    if not send_invites_allowed(org, me):
        raise HTTPException(status_code=404, detail="Not Found")
    _require_person(user)
    assert org is not None
    async with _tenant_session() as db:
        await _load_mine(db, entry_id, me)
        if not await meetings.claim_retry(db, org, str(entry_id), me):
            raise HTTPException(status_code=409, detail="This meeting is not waiting to send.")
    await meetings.send(org, str(entry_id), me, retry=True)
    async with _tenant_session() as db:
        return await _read_one(db, entry_id, me)


@router.patch("/calendar/entries/{entry_id}", dependencies=_ON)
async def update_entry(
    entry_id: UUID, payload: EntryPatch,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Change one of my events. Any other row is a 404 and changes nothing.

    A time pair sent whole replaces the stored pair, so a PATCH can turn a
    timed entry into an all-day one and back. Half a pair keeps the other
    half of the stored pair, and the result must still be one complete pair.
    """
    me = _member(user)
    org = str(user.organization_id or "") or None
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=422, detail="Nothing to change.")
    named_guests = "guests" in changes
    changes.pop("guests", None)
    for field in ("title", "status", "busy"):
        if field in changes and changes[field] is None:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null.")
    values = _plain_fields(changes)
    sent = [k for k in (*_TIMED, *_DAYS) if k in changes]
    async with _tenant_session() as db:
        stored = await _load_mine(db, entry_id, me)
        meeting = _sends_change(stored, org, me)
        if named_guests and not meeting:
            raise HTTPException(status_code=422, detail="guests go with a sent meeting only.")
        if meeting:
            _check_meeting_change(user, stored, changes, values)
        if sent:
            merged: dict[str, Any] = {k: getattr(stored, k) for k in (*_TIMED, *_DAYS)}
            new_timed = any(changes.get(k) is not None for k in _TIMED)
            new_days = any(changes.get(k) is not None for k in _DAYS)
            if new_timed and not new_days:
                merged.update(dict.fromkeys(_DAYS))
            if new_days and not new_timed:
                merged.update(dict.fromkeys(_TIMED))
            merged.update({k: changes[k] for k in sent})
            values.update(_time_pair(merged))
        if values.get("series_id") is not None:
            await _require_my_series(db, values["series_id"], me, entry_id=str(entry_id))
        columns = [c for c in _WRITE_COLUMNS if c in values]
        assignments = [f"{c} = {_bind(c)}" for c in columns]
        if meeting:
            # Rule 14: save first, as pending, then send once.
            assignments += ["provider_sync_state = 'pending'", "provider_sync_error = NULL"]
        assignments.append("updated_at = now()")
        await db.execute(
            text(
                f"UPDATE calendar_entries SET {', '.join(assignments)} "
                f"WHERE id = CAST(:id AS uuid) AND {MINE_SQL}"
            ),
            {**{c: values[c] for c in columns}, "id": str(entry_id), "me": me},
        )
        if meeting and named_guests:
            assert org is not None
            await meetings.replace_guests(db, org, str(entry_id), await _meeting_guests(
                db, org, me, stored, payload.guests))
        if not meeting:
            return await _read_one(db, entry_id, me)
    # The commit is done, and no session is open (rule 14).
    await _send_after(org, entry_id, me, stored)
    async with _tenant_session() as db:
        return await _read_one(db, entry_id, me)


@router.delete("/calendar/entries/{entry_id}", status_code=204, dependencies=_ON)
async def delete_entry(
    entry_id: UUID, user: UserContext = Depends(get_current_user),
) -> Response:
    """Delete one of my events, and its attendee rows by the cascade of
    migration 331. Any other row is a 404 and deletes nothing.

    A changed instance of a deleted series keeps its ``series_id``: the
    column has no foreign key, and CE-8 decides what a series delete does.
    """
    me = _member(user)
    org = str(user.organization_id or "") or None
    async with _tenant_session() as db:
        stored = await _load_mine(db, entry_id, me)
        if not _sends_change(stored, org, me):
            await db.execute(
                text(f"DELETE FROM calendar_entries WHERE id = CAST(:id AS uuid) AND {MINE_SQL}"),
                {"id": str(entry_id), "me": me},
            )
            return Response(status_code=204)
        # MEET-3 rule 18: the row stays, cancelled and pending, until the
        # provider took the cancel. A cancel in flight is not started again.
        _require_person(user)
        if stored.status != "cancelled" or stored.provider_sync_state != "pending":
            await db.execute(text(_CANCEL_PENDING_SQL), {"id": str(entry_id), "me": me})
    if stored.status != "cancelled" or stored.provider_sync_state != "pending":
        await _send_after(org, entry_id, me, stored)
    async with _tenant_session() as db:
        try:
            entry = await _read_one(db, entry_id, me)
        except HTTPException:
            return Response(status_code=204)  # the cancel went, and the row is gone
    # The cancel failed or waits: the member sees the row and Try again.
    return JSONResponse(status_code=200, content=entry)
