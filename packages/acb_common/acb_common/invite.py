"""A mailed calendar invite, read into plain values (WS-CAL CE-16a).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 rules 1, 2, 4.

**A stranger writes this text.** So the reader is small and bounded, and it
never raises. It reads at most :data:`SIZE_MAX` bytes and :data:`LINE_MAX`
lines. It takes the first ``VEVENT``, and the master of a series before a
changed instance. It reads no alarm and no time-zone rule of the file: a
``TZID`` resolves through :func:`acb_common.ical.zone_of` only. A time that
cannot be known makes no invite.

Only ``METHOD:REQUEST`` and ``METHOD:CANCEL`` are invites. Everything here is
pure: no database, no network, no clock.

Fence: ``tests/unit/test_calendar_mail_invites.py``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

from acb_common.ical import norm_uid, recurrence_id_from_ical, zone_of
from acb_common.pg_text import storable

SIZE_MAX = 256 * 1024
LINE_MAX = 5000
TITLE_MAX = 200
NOTES_MAX = 20000
LOCATION_MAX = 1000
URL_MAX = 2000
RULE_MAX = 500
_SEQUENCE_MAX = 2**31 - 1

_ADDRESS = re.compile(r"[^\s@<>,;\"]{1,64}@[^\s@<>,;\"]{1,190}\Z")
#: A join link of a known meeting service. No other link is a call link.
_CALL = re.compile(
    r"https://(?:[a-z0-9-]{1,63}\.){0,4}"
    r"(?:zoom\.us|meet\.google\.com|teams\.microsoft\.com|teams\.live\.com)"
    r"/[^\s<>\"'\x00-\x1f\x7f]{0,1500}", re.IGNORECASE)
_DURATION = re.compile(
    r"\+?P(?:(\d{1,4})W)?(?:(\d{1,5})D)?(?:T(?:(\d{1,5})H)?(?:(\d{1,6})M)?(?:(\d{1,7})S)?)?\Z")


@dataclass(frozen=True)
class Invite:
    """One invite. A timed invite has ``starts_at`` and ``ends_at`` (UTC). An
    all-day invite has ``start_date`` and an EXCLUSIVE ``end_date``. Only a
    CANCEL may have neither."""

    method: str  # "REQUEST" or "CANCEL"
    uid: str
    organizer: str | None
    attendees: tuple[str, ...]
    sequence: int = 0
    stamp: datetime | None = None
    title: str = ""
    notes: str | None = None
    location: str | None = None
    conference_url: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    start_date: date | None = None
    end_date: date | None = None
    tz: str | None = None
    recurrence: str | None = None
    recurrence_id: str | None = None


@dataclass(frozen=True)
class _Prop:
    name: str
    params: dict[str, str]
    value: str


def _split(line: str) -> _Prop | None:
    """One content line. A colon or a semicolon inside quotes does not split."""
    quoted = False
    marks: list[int] = []
    for at, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        elif not quoted and char == ";":
            marks.append(at)
        elif not quoted and char == ":":
            cuts = [-1, *marks, at]
            parts = [line[a + 1:b] for a, b in pairwise(cuts)]
            params = {}
            for part in parts[1:]:
                key, _, value = part.partition("=")
                params[key.strip().upper()] = value.strip().strip('"')
            return _Prop(parts[0].strip().upper(), params, line[at + 1:])
    return None


def _blocks(text: str) -> tuple[str, list[list[_Prop]]]:
    """The METHOD and the properties of each ``VEVENT``."""
    lines = re.sub(r"\r?\n[ \t]", "", text).splitlines()[:LINE_MAX]
    method = ""
    events: list[list[_Prop]] = []
    stack: list[str] = []
    for line in lines:
        prop = _split(line)
        if prop is None:
            continue
        kind = prop.value.strip().upper()
        if prop.name == "BEGIN":
            stack.append(kind)
            if kind == "VEVENT":
                events.append([])
        elif prop.name == "END":
            if stack:
                stack.pop()
        elif stack == ["VCALENDAR"] and prop.name == "METHOD":
            method = kind
        elif stack[-1:] == ["VEVENT"] and events:
            events[-1].append(prop)
    return method, events


def _unescape(value: str) -> str:
    return re.sub(r"\\([\\;,nN])",
                  lambda m: "\n" if m.group(1) in "nN" else m.group(1), value)


def _text(prop: _Prop | None, limit: int) -> str | None:
    if prop is None:
        return None
    clean = str(storable(_unescape(prop.value).strip()))[:limit].strip()
    return clean or None


def address(value: object) -> str | None:
    """A mail address, lower case, from ``mailto:`` or plain, else ``None``."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text[:7].lower() == "mailto:":
        text = text[7:]
    text = text.strip().lower()
    return str(storable(text)) if _ADDRESS.match(text) else None


def _when(prop: _Prop | None) -> datetime | date | None:
    """A ``DTSTART`` or ``DTEND``: an aware instant in UTC, or a date."""
    if prop is None:
        return None
    value = prop.value.strip().upper()
    try:
        if re.fullmatch(r"\d{8}", value):
            return date(int(value[:4]), int(value[4:6]), int(value[6:]))
        found = re.fullmatch(r"(\d{8})T(\d{6})(Z?)", value)
        if not found:
            return None
        day, clock, zulu = found.groups()
        zone = UTC if zulu else zone_of(prop.params.get("TZID"))
        if zone is None:
            return None
        return datetime(
            int(day[:4]), int(day[4:6]), int(day[6:]),
            int(clock[:2]), int(clock[2:4]), int(clock[4:]), tzinfo=zone,
        ).astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def _length(prop: _Prop | None) -> timedelta | None:
    if prop is None:
        return None
    found = _DURATION.match(prop.value.strip().upper())
    if not found:
        return None
    weeks, days, hours, minutes, seconds = (int(g or 0) for g in found.groups())
    try:
        return timedelta(weeks=weeks, days=days, hours=hours,
                         minutes=minutes, seconds=seconds)
    except OverflowError:
        return None


def _times(first: dict[str, _Prop]) -> dict[str, object] | None:
    start = _when(first.get("DTSTART"))
    end = _when(first.get("DTEND"))
    length = _length(first.get("DURATION"))
    try:
        if isinstance(start, datetime):
            if not isinstance(end, datetime):
                end = start + (length or timedelta(0))
            tz = first["DTSTART"].params.get("TZID")
            zone = zone_of(tz)
            return {"starts_at": start, "ends_at": max(start, end),
                    "tz": zone.key if zone else None}
        if isinstance(start, date):
            if not isinstance(end, date) or isinstance(end, datetime):
                end = start + (length or timedelta(days=1))
            if end <= start:
                end = start + timedelta(days=1)
            return {"start_date": start, "end_date": end}
    except (OverflowError, TypeError, ValueError):
        return None
    return None


def _call_url(first: dict[str, _Prop]) -> str | None:
    """The join link of a known service. A named property first, where the
    whole value is the link. Then a link in the place, the URL or the notes."""
    for name in ("X-GOOGLE-CONFERENCE", "X-MICROSOFT-SKYPETEAMSMEETINGURL"):
        prop = first.get(name)
        found = _CALL.fullmatch(prop.value.strip()) if prop else None
        if found and _ascii_host(found.group(0)):
            return str(storable(found.group(0)[:URL_MAX]))
    for name in ("LOCATION", "URL", "DESCRIPTION"):
        prop = first.get(name)
        found = _CALL.search(_unescape(prop.value)) if prop else None
        if found and _ascii_host(found.group(0)):
            return str(storable(found.group(0)[:URL_MAX]))
    return None


def _ascii_host(link: str) -> bool:
    """Ignore-case lets a dotless i pass as i, so a lookalike host is not ASCII."""
    return link.split("/")[2].isascii()


def parse_invite(data: str | bytes) -> Invite | None:
    """*data* (an ``.ics`` file or a ``text/calendar`` part) as an invite, or
    ``None`` when it is none: another method, no UID, no known time, too big."""
    if isinstance(data, bytes):
        if len(data) > SIZE_MAX:
            return None
        data = data.decode("utf-8", "replace")
    if not isinstance(data, str) or len(data) > SIZE_MAX:
        return None
    method, events = _blocks(data.lstrip("﻿"))
    if method not in ("REQUEST", "CANCEL") or not events:
        return None
    event = next((e for e in events if not any(p.name == "RECURRENCE-ID" for p in e)),
                 events[0])
    first: dict[str, _Prop] = {}
    for prop in event:
        first.setdefault(prop.name, prop)
    uid = norm_uid(first["UID"].value) if "UID" in first else None
    times = _times(first)
    if uid is None or (times is None and (method != "CANCEL" or "DTSTART" in first)):
        return None  # a CANCEL may name no time (RFC 5546)
    instance = first.get("RECURRENCE-ID")
    recurrence_id = None
    if instance is not None:
        recurrence_id = recurrence_id_from_ical(instance.value, instance.params.get("TZID"))
        if recurrence_id is None:
            return None  # an instance that names no instance never passes as single
    # LINE_MAX bounds the count. A smaller cap would drop the member of a big meeting.
    attendees = dict.fromkeys(
        found for p in event if p.name == "ATTENDEE" and (found := address(p.value)))
    sequence = first["SEQUENCE"].value.strip() if "SEQUENCE" in first else "0"
    stamp = _when(first.get("DTSTAMP"))
    rule = first.get("RRULE")
    organizer = first.get("ORGANIZER")
    return Invite(
        method=method,
        uid=uid,
        organizer=address(organizer.value) if organizer else None,
        attendees=tuple(attendees),
        sequence=min(int(sequence), _SEQUENCE_MAX) if re.fullmatch(r"\d{1,10}", sequence) else 0,
        stamp=stamp if isinstance(stamp, datetime) else None,
        title=_text(first.get("SUMMARY"), TITLE_MAX) or "",
        notes=_text(first.get("DESCRIPTION"), NOTES_MAX),
        location=_text(first.get("LOCATION"), LOCATION_MAX),
        conference_url=_call_url(first),
        recurrence=(str(storable(rule.value.strip()))[:RULE_MAX] or None)
        if rule and instance is None else None,
        recurrence_id=recurrence_id,
        **(times or {}),  # type: ignore[arg-type]
    )
