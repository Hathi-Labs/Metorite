"""The ONE normal form of an iCalendar UID and of a RECURRENCE-ID (WS-CAL CE-17).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 rule 3. One
meeting comes from a synced calendar (CE-10) and from a mailed invite (CE-16).
The match compares these two strings, so every writer calls this module. It is
here, in ``acb_common``, because the calendar sync of the gateway and the mail
ingestion both write them.

Everything here is pure: no database, no network, no clock.

* **UID.** Unfolded and trimmed. The case is kept. A stranger writes it, so a
  UID longer than :data:`UID_MAX` bytes becomes ``None``. It is never cut, because
  two cut values can collide.
* **Exchange and Outlook.** Graph gives each occurrence of a series its own
  ``iCalUId``: a GlobalObjectId in hex whose characters 32 to 39 hold the date
  of the instance. The UID of the mail holds zeros there. So this module writes
  zeros there, and one hex case, for that prefix only. For a meeting that
  another system organized (Google, Zoom), Exchange wraps the foreign UID in
  such an id, behind the marker ``vCal-Uid`` (MS-OXCICAL, UID conversion).
  This module takes the foreign UID out again.
* **RECURRENCE-ID.** The ORIGINAL start of one instance, never the moved
  start. A timed instance is ``YYYYMMDDTHHMMSSZ`` in UTC. An all-day instance
  is ``YYYYMMDD``, with no zone conversion. A single event has none. A value
  that cannot be known (a floating time, a zone that does not resolve) is
  ``None``, and no caller guesses.

Fence: ``tests/unit/test_calendar_uid_match_r8.py``.
"""
from __future__ import annotations

import re
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from acb_common.pg_text import storable

#: The most BYTES of a UID in UTF-8. The match index holds it, and a btree row
#: takes about 2700 bytes. A count of characters would let 1000 of them through
#: at 3 bytes each, and one such UID would fail a whole sync batch.
UID_MAX = 1024

#: The first 32 hex characters of an Outlook GlobalObjectId.
_GLOBAL_OBJECT_ID = "040000008200E00074C5B7101A82E008"
_HEX = re.compile(r"[0-9A-F]+\Z")
#: ``vCal-Uid`` and the version ``01000000``, in hex. It starts at character 80:
#: after the prefix, the date, the creation time, 8 zero bytes and the size.
_FOREIGN = "7643616C2D55696401000000"
_FOREIGN_AT = 80

#: Windows zone names that an Outlook invite uses in ``TZID``.
WINDOWS_ZONES: dict[str, str] = {
    "UTC": "Etc/UTC",
    "GMT Standard Time": "Europe/London",
    "Greenwich Standard Time": "Atlantic/Reykjavik",
    "W. Europe Standard Time": "Europe/Berlin",
    "Central Europe Standard Time": "Europe/Budapest",
    "Central European Standard Time": "Europe/Warsaw",
    "Romance Standard Time": "Europe/Paris",
    "GTB Standard Time": "Europe/Bucharest",
    "FLE Standard Time": "Europe/Kiev",
    "E. Europe Standard Time": "Europe/Chisinau",
    "Israel Standard Time": "Asia/Jerusalem",
    "South Africa Standard Time": "Africa/Johannesburg",
    "Russian Standard Time": "Europe/Moscow",
    "Turkey Standard Time": "Europe/Istanbul",
    "Arab Standard Time": "Asia/Riyadh",
    "Arabian Standard Time": "Asia/Dubai",
    "Pakistan Standard Time": "Asia/Karachi",
    "India Standard Time": "Asia/Kolkata",
    "Sri Lanka Standard Time": "Asia/Colombo",
    "Nepal Standard Time": "Asia/Kathmandu",
    "Bangladesh Standard Time": "Asia/Dhaka",
    "SE Asia Standard Time": "Asia/Bangkok",
    "China Standard Time": "Asia/Shanghai",
    "Singapore Standard Time": "Asia/Singapore",
    "W. Australia Standard Time": "Australia/Perth",
    "Taipei Standard Time": "Asia/Taipei",
    "Tokyo Standard Time": "Asia/Tokyo",
    "Korea Standard Time": "Asia/Seoul",
    "Cen. Australia Standard Time": "Australia/Adelaide",
    "AUS Eastern Standard Time": "Australia/Sydney",
    "E. Australia Standard Time": "Australia/Brisbane",
    "New Zealand Standard Time": "Pacific/Auckland",
    "Hawaiian Standard Time": "Pacific/Honolulu",
    "Alaskan Standard Time": "America/Anchorage",
    "Pacific Standard Time": "America/Los_Angeles",
    "US Mountain Standard Time": "America/Phoenix",
    "Mountain Standard Time": "America/Denver",
    "Central Standard Time": "America/Chicago",
    "Central America Standard Time": "America/Guatemala",
    "Eastern Standard Time": "America/New_York",
    "SA Pacific Standard Time": "America/Bogota",
    "Atlantic Standard Time": "America/Halifax",
    "E. South America Standard Time": "America/Sao_Paulo",
    "Argentina Standard Time": "America/Buenos_Aires",
}


def norm_uid(raw: object) -> str | None:
    """*raw* as the UID that the match compares, or ``None``."""
    if not isinstance(raw, str):
        return None
    # Unfold (RFC 5545 §3.1): a line break and one space or tab join the line.
    value = re.sub(r"\r?\n[ \t]", "", raw).strip()
    # A wrapped UID is hex, at two characters a byte. Nothing longer can fit.
    if len(value) > 4 * UID_MAX:
        return None
    upper = value.upper()
    exchange = (len(upper) >= 40 and upper.startswith(_GLOBAL_OBJECT_ID)
                and _HEX.match(upper) is not None)
    if exchange:
        foreign = _foreign_uid(upper)
        if foreign is None:
            value = upper[:32] + "00000000" + upper[40:]
        else:
            value = foreign.strip()
    value = storable(value)
    if not value or len(value.encode("utf-8")) > UID_MAX:
        return None
    return value


def _foreign_uid(goid: str) -> str | None:
    """The UID that Exchange wrapped in the GlobalObjectId *goid*, else
    ``None``. A payload that does not decode stays an Exchange id."""
    if goid[_FOREIGN_AT:_FOREIGN_AT + len(_FOREIGN)] != _FOREIGN:
        return None
    try:
        data = bytes.fromhex(goid[_FOREIGN_AT + len(_FOREIGN):])
        return data.split(b"\x00", 1)[0].decode("utf-8") or None
    except ValueError:  # an odd length, or bytes that are not UTF-8
        return None


def recurrence_id_timed(original_start: datetime | None) -> str | None:
    """The RECURRENCE-ID of a timed instance, from its original start.

    A naive time has no known instant, so it is ``None``."""
    if original_start is None or original_start.utcoffset() is None:
        return None
    try:
        return original_start.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    except (OverflowError, ValueError):
        return None


def recurrence_id_date(original_date: date | None) -> str | None:
    """The RECURRENCE-ID of an all-day instance. No zone moves a date."""
    if original_date is None:
        return None
    return f"{original_date.year:04d}{original_date.month:02d}{original_date.day:02d}"


def zone_of(tzid: object) -> ZoneInfo | None:
    """The zone of a ``TZID``: an IANA name or a Windows name, else ``None``."""
    if not isinstance(tzid, str) or not tzid.strip():
        return None
    name = tzid.strip().strip('"')
    try:
        return ZoneInfo(WINDOWS_ZONES.get(name, name))
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None


_ICAL_DATE = re.compile(r"(\d{4})(\d{2})(\d{2})\Z")
_ICAL_TIME = re.compile(r"(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})(Z?)\Z")


def recurrence_id_from_ical(value: object, tzid: object = None) -> str | None:
    """The normal form of a ``RECURRENCE-ID`` property of a mailed invite.

    *value* is the property value, and *tzid* its ``TZID`` parameter. A local
    time with no zone that resolves is ``None``. A mailed instance whose id is
    ``None`` must not be matched as a single event (CE-16).
    """
    if not isinstance(value, str):
        return None
    text = value.strip().upper()
    try:
        found = _ICAL_DATE.match(text)
        if found:
            return recurrence_id_date(date(*(int(g) for g in found.groups())))
        found = _ICAL_TIME.match(text)
        if not found:
            return None
        *parts, zulu = found.groups()
        zone = UTC if zulu else zone_of(tzid)
        if zone is None:
            return None
        return recurrence_id_timed(datetime(*(int(p) for p in parts), tzinfo=zone))
    except (ValueError, OverflowError):
        return None
