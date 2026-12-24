"""The iTIP ``REPLY`` of one mailed invite (WS-CAL CE-19b).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4 rule 7. A reply
carries one answer of one attendee to the organizer (RFC 5546 §3.2.3).

A stranger wrote the UID and the title. So each text value is escaped, each
line is folded, and a UID with a control character makes no reply: a line break
in it would add a property to a mail that the member sends.

Pure: no database, no network, no clock.

Fence: ``tests/unit/test_calendar_rsvp_itip.py``.
"""
from __future__ import annotations

import re
from datetime import UTC, date, datetime

from acb_common.brand import product_name

PARTSTAT = {"accepted": "ACCEPTED", "tentative": "TENTATIVE", "declined": "DECLINED"}

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_RID = re.compile(r"\d{8}(T\d{6}Z)?\Z")
#: An address that is safe inside a property: no space, quote, colon or ``;``.
_ADDRESS = re.compile(r"[^\s\x00-\x1f\x7f<>\"',;:\\]+@[^\s\x00-\x1f\x7f<>\"',;:\\@]+\Z")


def _escape(value: str) -> str:
    value = value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return _CONTROL.sub(" ", value.replace("\r\n", "\\n").replace("\n", "\\n"))


def _fold(line: str) -> str:
    """At most 75 octets a line (RFC 5545 §3.1), never inside a character."""
    out, part, size = [], "", 0
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > 75:
            out.append(part)
            part, size = " ", 1
        part, size = part + char, size + width
    out.append(part)
    return "\r\n".join(out)


def _utc(when: datetime) -> str:
    return when.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _time(name: str, when: datetime | None, day: date | None) -> str | None:
    if when is not None:
        return f"{name}:{_utc(when)}"
    return None if day is None else f"{name};VALUE=DATE:{day:%Y%m%d}"


def build_reply(
    *, uid: str, organizer: str, attendee: str, answer: str, now: datetime,
    sequence: int = 0, recurrence_id: str | None = None, title: str = "",
    starts_at: datetime | None = None, ends_at: datetime | None = None,
    start_date: date | None = None, end_date: date | None = None,
) -> str | None:
    """The ``text/calendar`` body of one reply, or ``None`` when a value cannot
    go into it safely."""
    partstat = PARTSTAT.get(answer)
    if (partstat is None or not uid or _CONTROL.search(uid)
            or not _ADDRESS.match(organizer or "") or not _ADDRESS.match(attendee or "")
            or (recurrence_id is not None and not _RID.match(recurrence_id))):
        return None
    lines = [
        "BEGIN:VCALENDAR", f"PRODID:-//{product_name()}//Calendar//EN", "VERSION:2.0",
        "METHOD:REPLY", "BEGIN:VEVENT", f"UID:{uid}", f"DTSTAMP:{_utc(now)}",
        f"SEQUENCE:{max(0, int(sequence))}",
        f"ORGANIZER:mailto:{organizer}",
        f"ATTENDEE;PARTSTAT={partstat}:mailto:{attendee}",
    ]
    if recurrence_id is not None:
        kind = ";VALUE=DATE" if len(recurrence_id) == 8 else ""
        lines.append(f"RECURRENCE-ID{kind}:{recurrence_id}")
    lines += [t for t in (_time("DTSTART", starts_at, start_date),
                          _time("DTEND", ends_at, end_date)) if t]
    if title:
        lines.append(f"SUMMARY:{_escape(title)}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
