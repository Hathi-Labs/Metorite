"""The provider seam of the calendar sync (WS-CAL CE-10, CE-11).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.1 and §8.2.

The engine, the writer and the loop know :class:`CalendarProvider` and never
a provider client. Google (``google.py``) and Outlook (``outlook.py``) each
implement it. A provider holds NO state: the member's token enters as an
argument, and the app client enters through the constructor.

Errors reuse ``crm_sources.base`` (:class:`SourceError`, :class:`NeedsReconnect`,
:class:`RateLimited`), so ``connections/shared_token.py`` serves the calendar
too. A code is a short word. No error text holds a token.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Protocol

from acb_common.brand import current_brand

from gateway.crm_sources.base import (
    NeedsReconnect,
    RateLimited,
    SourceCredential,
    SourceError,
)

#: ``owning_app`` of the connection registry row of every calendar connection.
OWNING_APP = "calendar"

#: The window of a full list (spec §8.1 item 4).
WINDOW_DAYS_BACK = 30
WINDOW_DAYS_AHEAD = 180

#: The most characters of a title (``calendar_entries_title`` CHECK).
TITLE_MAX = 200
UNTITLED = "(No title)"

#: The name of the calendar that Metorite writes to (CE-13).
METORITE_CALENDAR_NAME = current_brand().product_name


class ProviderError(SourceError):
    """A provider refused or failed. ``code`` is a short word."""

    def __init__(self, code: str, message: str | None = None) -> None:
        super().__init__(message or f"The calendar provider answered {code}")
        self.code = code


class CursorExpired(SourceError):
    """The sync token or delta link is dead (HTTP 410). The engine lists again."""

    code = "cursor_expired"


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime

    @classmethod
    def around(cls, now: datetime) -> Window:
        return cls(now - timedelta(days=WINDOW_DAYS_BACK),
                   now + timedelta(days=WINDOW_DAYS_AHEAD))


@dataclass(frozen=True)
class AccountIdentity:
    email: str
    account_id: str


@dataclass(frozen=True)
class CalendarInfo:
    id: str
    name: str
    primary: bool
    writable: bool
    #: CE-10e: a holiday or birthday calendar of the provider. The sync never
    #: reads one, even when the member may edit it.
    special: bool = False


@dataclass(frozen=True)
class RemoteEvent:
    """One instance of a provider event, in provider-neutral words.

    A timed event has ``starts_at`` and ``ends_at`` (UTC, aware) and no dates.
    An all-day event has ``start_date`` and an EXCLUSIVE ``end_date`` and no
    instants. ``deleted`` is a hard delete in the feed.
    """

    external_id: str
    title: str = ""
    etag: str | None = None
    url: str | None = None
    notes: str | None = None
    location: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    tz: str | None = None
    busy: bool = True
    status: str = "confirmed"
    conference_url: str | None = None
    external_series_id: str | None = None
    original_start: datetime | None = None
    original_start_date: date | None = None
    deleted: bool = False
    #: The member's own answer: ``needs_action``, ``accepted``, ``tentative`` or
    #: ``declined``. ``None`` when the event asks the member for none (CE-18).
    my_rsvp: str | None = None
    updated: datetime | None = None  # provider last-change instant, UTC aware
    #: CE-17: the iCalendar UID and, for an instance of a series, its original
    #: start, both in the normal form of ``acb_common.ical``.
    ical_uid: str | None = None
    recurrence_id: str | None = None
    #: CE-16a: the organizer's address, lower case. A synced copy takes the
    #: place of a mailed invite only when both name the same one.
    organizer_email: str | None = None
    #: MEET-3 (§8.5 rule 16). The guest addresses, lower case, without the
    #: organizer and without the account itself. ``None`` when the provider
    #: did not give the whole list (a read that cuts the attendees).
    guests: tuple[str, ...] | None = None
    #: MEET-3. The hash of the fields that Metorite sent last, from a private
    #: extended property of the event. ``None`` on any other event.
    fields_hash: str | None = None
    #: MEET-3 fix round. The hash of ALL that Metorite sent last: the fields
    #: of rule 16, the notes and the member's own link.
    full_hash: str | None = None


@dataclass(frozen=True)
class SyncResult:
    """A read. ``full`` is True when the feed lists the whole window, so the
    writer also deletes the rows that the feed no longer lists."""

    changes: list[RemoteEvent]
    next_cursor: str | None
    full: bool


@dataclass(frozen=True)
class OutEvent:
    """An event that Metorite writes out (CE-13)."""

    title: str
    notes: str | None = None
    location: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    tz: str | None = None
    busy: bool = True
    task_url: str | None = None
    client_id: str | None = None  # id to send on insert, so a lost answer can retry
    #: True only on the adopt PATCH after a 409: the event may be CANCELLED
    #: (Google keeps the id of a deleted event), and only this revives it. An
    #: ordinary update must NOT revive an event the member deleted.
    revive: bool = False


@dataclass(frozen=True)
class OutResult:
    external_id: str
    etag: str | None = None
    url: str | None = None
    #: MEET-1. The join link that the provider made, when it gave one.
    conference_url: str | None = None
    #: MEET-1. True when the provider is still making the call link (Google
    #: answers a Meet request with the status ``pending``). Read it again.
    call_pending: bool = False
    #: MEET-3. The event as the provider holds it, when the answer carried
    #: it. A Try again compares it with the row, because an adopted event can
    #: hold the fields of an older create.
    event: RemoteEvent | None = None


#: MEET-1 (§8.5). The calls that a meeting can carry.
CALLS: tuple[str, ...] = ("meet", "teams", "link")


@dataclass(frozen=True)
class Guest:
    email: str
    name: str | None = None


@dataclass(frozen=True)
class OutMeeting:
    """A meeting that Metorite sends (MEET-1, §8.5). The provider sends the
    invite to each guest, from the member's own account.

    ``client_id`` is stable for one entry on one account. Google takes it as
    the event id, and Outlook as the ``transactionId``, so a repeat after a
    lost answer never makes a second event and never sends a second invite.
    ``call`` is ``meet``, ``teams``, ``link`` or ``None``. ``link`` is the
    member's own join link, for ``call == "link"``."""

    title: str
    client_id: str
    guests: tuple[Guest, ...] = ()
    call: str | None = None
    link: str | None = None
    notes: str | None = None
    location: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    tz: str | None = None
    busy: bool = True
    #: MEET-3 (§8.5 rule 16). The hash of the fields of this send. The
    #: provider stores it in a private extended property of the event.
    fields_hash: str | None = None
    #: MEET-3 fix round. The hash of all that this send carries, the notes
    #: and the link included. A second private property holds it.
    full_hash: str | None = None


#: MEET-3. The name of the private extended property that holds the hash.
FIELDS_PROPERTY = "metoriteFields"
#: MEET-3 fix round. The private property of the full hash.
FULL_PROPERTY = "metoriteSent"


def sent_place(meeting: OutMeeting) -> str | None:
    """The place that the provider gets for *meeting*. The member's own link
    stands in for an empty place (rule 2, ``call == "link"``)."""
    if meeting.call == "link" and meeting.link:
        return meeting.location or meeting.link
    return meeting.location


def sent_notes(meeting: OutMeeting) -> str | None:
    """The notes that the provider gets for *meeting*, with the member's own
    link at the end."""
    notes = meeting.notes or ""
    if meeting.call == "link" and meeting.link:
        notes = f"{notes}\n\nJoin: {meeting.link}".strip()
    return notes or None


class CalendarProvider(Protocol):
    provider: str  # provider column of the connection row
    source: str  # calendar_entries.source

    def consent_url(self, *, state: str, login_hint: str | None = None) -> str: ...

    async def exchange_code(self, code: str) -> SourceCredential: ...

    async def account_identity(self, cred: SourceCredential) -> AccountIdentity: ...

    async def refresh(self, cred: SourceCredential) -> SourceCredential: ...

    def needs_refresh(self, cred: SourceCredential, now: datetime) -> bool: ...

    async def revoke(self, cred: SourceCredential) -> bool: ...

    async def list_calendars(self, cred: SourceCredential) -> list[CalendarInfo]: ...

    async def sync(
        self, cred: SourceCredential, cursor: str | None, window: Window,
        *, calendar_id: str | None = None,
    ) -> SyncResult: ...

    async def create_calendar(self, cred: SourceCredential, name: str) -> str: ...

    async def upsert_event(
        self, cred: SourceCredential, calendar_id: str, event: OutEvent,
        external_id: str | None,
    ) -> OutResult: ...

    async def delete_event(
        self, cred: SourceCredential, calendar_id: str, external_id: str,
    ) -> None: ...


def clean_title(raw: str | None) -> str:
    """A title for ``calendar_entries``: 1 to 200 characters, never empty."""
    title = " ".join((raw or "").split())
    if not title:
        return UNTITLED
    if len(title) > TITLE_MAX:
        return title[: TITLE_MAX - 1].rstrip() + "…"
    return title


__all__ = [
    "CALLS",
    "FIELDS_PROPERTY",
    "FULL_PROPERTY",
    "METORITE_CALENDAR_NAME",
    "OWNING_APP",
    "TITLE_MAX",
    "UNTITLED",
    "AccountIdentity",
    "CalendarInfo",
    "CalendarProvider",
    "CursorExpired",
    "Guest",
    "NeedsReconnect",
    "OutEvent",
    "OutMeeting",
    "OutResult",
    "ProviderError",
    "RateLimited",
    "RemoteEvent",
    "SyncResult",
    "Window",
    "clean_title",
    "sent_notes",
    "sent_place",
]
