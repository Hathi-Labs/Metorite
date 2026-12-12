"""Read a WhatsApp "Export chat" file (task 6033, TC-1).

A company exports one WhatsApp group from a phone, and Metorite reads it so
that the AI chat can answer questions about the group. This module is the
parser only. It is pure: no database, no network, no route, no flag, no log
line and no file write. Nothing imports it yet, and ``team_channels/__init__``
must not import it, because that file keeps the package import light.

Public names: ``parse_export`` (bytes of a ``.txt`` or a ``.zip``),
``parse_chat_text`` (text that the caller decoded), ``ParsedExport``,
``ParsedMessage``, ``ExportError``, and the limit constants.

What it reads
-------------
* Android ``12/10/26, 4:12 pm - Arun: text`` (also ``16:12``) and iOS
  ``[10/12/26, 4:12:03 PM] Arun: text``. The date separator is ``/``, ``.``
  or ``-``. The year has 2 digits (read as 20yy) or 4 digits.
* Other phone languages (Android, 24 hour): ``25.10.26, 16:12``, ``25/10/2026
  16:12`` (no comma), ``25/10/26 16.12`` (a dot in the time), and a word between
  date and time (``25/10/2026 à 16:12``, also ``um``, ``kl.``, ``alle``, ``às``).
* 12 hour marks ``am``, ``pm``, ``a.m.``, ``p.m.`` and ``p. m.`` (a space, a
  no-break space or U+202F inside), in any case.
* Deleted: ``This message was deleted`` (a final dot is allowed), ``You
  deleted this message`` and ``This message was deleted by admin Name``.
* WhatsApp's own text with no sender (a group event, an encryption notice).
  Placeholder bodies: ``<Media omitted>``, ``null`` (Android, a missing file),
  ``<View once ... omitted>``, ``Name.vcf (file attached)`` and the iOS
  ``image omitted`` family. A poll stays one message.
* The hidden direction marks U+200E, U+200F, U+202A to U+202E and U+2066 to
  U+2069, the byte-order mark, and the narrow space U+202F.
* A ``.zip`` that holds exactly one ``.txt`` chat. The zip is read from
  memory. No archive name is a path, and nothing is ever written.

A line starts a message only when it has a full header (date, time and the
``" - "`` or ``"] "`` that ends it) and the date is a real date in the
chosen date order. Every other line is a continuation of the message before.
A file with more than ``MAX_MESSAGES`` header-shaped lines is refused, and a
few body lines that look like headers count toward that limit.

Date order
----------
Day-first against month-first comes from the whole file, by evidence. A
first number over 12 votes dmy, and a second number over 12 votes mdy. A vote
that is more than twice the other side wins. With no vote, the order with
clearly fewer backward date steps wins (fewer than half as many). Anything
else is ``date_order = "unknown"`` and ``messages`` is empty. The module never
guesses. The caller then asks a person and calls again with
``date_order="dmy"`` or ``"mdy"``. One stray line never refuses a file: a
header that is not a real date in the chosen order is body text.

One header style: the most common style among the first 200 header-shaped
lines sets it (brackets or dash, with or without seconds, 12 or 24 hour). A tie
goes to the style of the first of them. A header-shaped line in another style is body text.

A paste: people copy messages and paste them in a group. A run of header-shaped
lines is a paste only when ALL hold: the run is contiguous, it has at most 10
lines, each line is more than one hour before the newest time so far, and the
first header after the run is at the newest time or later, or at most 10
minutes before it. The run then stays in the body of the message before it, and
``ParsedExport.pasted_lines`` counts its lines. Otherwise every line is a real
message. No text is lost by these rules.

Text above the first header (and lines of another style above it) is DROPPED:
it belongs to no message. ``ParsedExport.dropped_lines`` counts its non-blank
lines, so that the caller can tell a person. It is 0 when ``date_order`` is
"unknown", because nothing is read then.

System lines: WhatsApp's own text (``Arun created group "Ops: Sales"``) has no
sender. A short list of its phrases in the part before the first colon marks
it, with straight or curly quotes. The iOS mark U+200E at the start of the
text after ``Name: `` counts only together with a phrase.

Time
----
The caller passes the time zone of the phone that made the export. The result
is UTC. A local time that a clock change makes ambiguous reads as the first
occurrence. A local time that does not exist reads with the offset before
the change. Neither one raises.

The message key
---------------
``ParsedMessage.key`` is ``"wa1:"`` and 32 hex digits. It hashes the UTC
minute, the kind, the normalised text and a repeat number. The sender label
is NOT in it, so a second person who exports the same group gets the same
keys. The time is cut to the minute, because iOS has seconds and Android has
none. A media message hashes its kind and its caption only, and never its
wording or file name, because iOS and Android word it differently. The
hidden marks and the edited mark are removed before the hash. A deleted
message hashes as one kind with no text, because ``You deleted this message``
and ``This message was deleted`` are the same event seen by two people.

Two equal messages in one minute get repeat numbers 0, 1, 2 by file order,
so they get two keys. The number counts from the start of the minute.

What the key CANNOT do:

* An edited message keeps no link to its earlier key. A later export holds
  the new text, so it gets a new key. The same holds for a message that a
  person deletes after the first export (it gets the deleted key).
* A system line that names the exporter (``You created group``) differs
  between two exporters, so it gets two keys.
* Two exports must use the same ``tz``, or the minutes differ.
* The repeat number can disagree when one export starts in the middle of a
  minute that holds equal messages. The earlier ones are missing, so the
  later ones count from 0. This cannot be solved with one number. The module
  sets ``repeat_edge=True`` on every message that has an equal twin inside
  the FIRST minute of the export. A caller may match those by minute and
  kind, and not by key. A cut at the END of an export is safe, because the
  numbers count from the start.

Limits (a typed ``ExportError`` on each)
---------------------------------------
25 MiB of text, 100,000 messages, a zip with a chat larger than the text
limit (the declared size AND the bytes read are both checked, because a zip
can lie), an encrypted chat, no chat, or two chats. The zip itself must be
under ``MAX_ARCHIVE_BYTES`` and hold at most ``MAX_ZIP_ENTRIES`` entries.
A long message is no error: it is cut at ``MAX_MESSAGE_CHARS`` characters.

Run time is linear. Every regex is anchored and runs on a bounded prefix of a
line. The sender label is searched in a bounded prefix only.

The parse runs in a thread, and one C call on a long text holds the GIL, so it
stops the event loop of the gateway. Any person in the group can write that
text. So a message is cut at ``MAX_MESSAGE_CHARS`` before any work on it, and
``unicodedata.normalize``, which is QUADRATIC on a run of combining marks, gets
at most ``NFC_SLICE`` characters at a time.

Privacy: the module has no logger. Error text is fixed text. The ``repr`` of
a message hides the sender, phone, body and file name.
"""

from __future__ import annotations

import hashlib
import io
import re
import struct
import unicodedata
import zipfile
import zlib
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_TEXT_BYTES = 25 * 1024 * 1024
MAX_MESSAGES = 100_000
#: A message is cut here before any work on it. The store keeps 65,536
#: characters (``ingest.MAX_BODY``), and WhatsApp sends no more than that.
MAX_MESSAGE_CHARS = 2 * 65_536
#: The longest text of one ``unicodedata.normalize`` call.
NFC_SLICE = 256
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
MAX_ZIP_ENTRIES = 100_000

_HEADER_SCAN = 80  # a header never needs more characters than this
_SENDER_SCAN = 66  # the sender label is at most 64 characters
_MAX_MEDIA_NAME = 255
_CHUNK = 64 * 1024

KIND_TEXT = "text"
KIND_MEDIA = "media"
KIND_SYSTEM = "system"
KIND_DELETED = "deleted"

ORDER_DMY = "dmy"
ORDER_MDY = "mdy"
ORDER_UNKNOWN = "unknown"


class ExportError(Exception):
    """A refused export. ``code`` is one of the ``E_*`` constants."""

    E_TOO_LARGE = "too_large"
    E_TOO_MANY_MESSAGES = "too_many_messages"
    E_ZIP_BAD = "zip_bad"
    E_ZIP_ENCRYPTED = "zip_encrypted"
    E_ZIP_NO_CHAT = "zip_no_chat"
    E_ZIP_MANY_CHATS = "zip_many_chats"
    E_BAD_TIMEZONE = "bad_timezone"
    E_BAD_DATE_ORDER = "bad_date_order"

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ParsedMessage:
    key: str
    sent_at: datetime  # UTC, timezone-aware
    kind: str  # text | media | system | deleted
    edited: bool
    repeat_edge: bool
    sender: str | None = field(default=None, repr=False)
    phone: str | None = field(default=None, repr=False)
    body: str = field(default="", repr=False)
    media_name: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class ParsedExport:
    date_order: str  # dmy | mdy | unknown
    platform: str  # android | ios | unknown
    messages: tuple[ParsedMessage, ...]
    pasted_lines: int = 0  # header-shaped lines kept as body text (a paste)
    dropped_lines: int = 0  # non-blank lines above the first header (not read)

    @property
    def needs_date_order(self) -> bool:
        return self.date_order == ORDER_UNKNOWN


# ---------------------------------------------------------------- text helpers

_MARKS = "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"
_STRIP_MARKS = {ord(c): None for c in _MARKS}
_SPACES = {0x202F: " ", 0x00A0: " "}

_SP = "[ \\u202f\\u00a0]"
#: The word some phone languages write between the date and the time: French
#: ``à``, German ``um``, Swedish and Danish ``kl.``, Italian ``alle``, and
#: Portuguese ``às``. The set is closed, so the regex stays linear.
_CONNECT = r"(?:(?:à|um|kl\.|alle|às)" + _SP + r"{1,2})?"
_DATE_TIME = (
    r"(\d{1,2})([/.\-])(\d{1,2})\2(\d{4}|\d{2}),?"
    + _SP
    + r"{1,2}"
    + _CONNECT
    + r"(\d{1,2})[:.](\d{2})(?::(\d{2}))?"
    + _SP
    + r"?(?:([AaPp])\.?"
    + _SP
    + r"?[Mm]\.?)?"
)
_ANDROID = re.compile(_DATE_TIME + _SP + r"- ")
_IOS = re.compile(r"\[" + _DATE_TIME + r"\] ?")

_EDITED = "<This message was edited>"
_DELETED = ("this message was deleted", "you deleted this message")
_OMITTED = {
    "<media omitted>",
    "image omitted",
    "video omitted",
    "audio omitted",
    "sticker omitted",
    "document omitted",
    "gif omitted",
    "contact card omitted",
    "video note omitted",
    "voice message omitted",
}
#: Newer WhatsApp: ``This message was deleted by admin Arun``. A name follows.
_DELETED_BY_ADMIN = "this message was deleted by admin "
_ATTACHED_SUFFIX = " (file attached)"
_PHONE = re.compile(r"\+?[\d ()\-.]{6,24}")


def _is_view_once(low: str) -> bool:
    """``<View once voice message omitted>`` and its kin. ``low`` is lower case."""
    return low.startswith("<view once ") and low.endswith(" omitted>") and len(low) < 80


def _is_deleted_by_admin(body: str) -> bool:
    """``This message was deleted by admin Dee``: one line, then a short name.

    The name is at most 64 characters and it does not start with a lower case
    letter. So a sentence such as ``...deleted by admin and I asked why`` is text.
    """
    b = body.strip().rstrip(".")
    if "\n" in b or not b.lower().startswith(_DELETED_BY_ADMIN):
        return False
    name = b[len(_DELETED_BY_ADMIN) :].strip()
    return 0 < len(name) <= 64 and not name[0].islower()


def _strip_marks(s: str) -> str:
    return s.translate(_STRIP_MARKS)


def _lstrip_marks(s: str) -> str:
    return s.lstrip(_MARKS)


def _nfc(s: str) -> str:
    """*s* in NFC, at most ``NFC_SLICE`` characters for each call.

    NFC sorts each run of combining marks, and a run of two marks in turn costs
    the square of its length. A slice ends before an ASCII character when one
    is there. Nothing joins an ASCII character to the text before it, so that
    cut gives the NFC of the whole text. A text with no ASCII character in a
    whole slice is cut anyway, and it gives the same key each time.
    """
    if s.isascii():
        return s
    out: list[str] = []
    start, n = 0, len(s)
    while start < n:
        end = min(start + NFC_SLICE, n)
        if end < n:
            cut = end
            while cut > start and not s[cut].isascii():
                cut -= 1
            end = cut if cut > start else end
        out.append(unicodedata.normalize("NFC", s[start:end]))
        start = end
    return "".join(out)


def _norm_text(s: str) -> str:
    return _nfc(_strip_marks(s).translate(_SPACES)).strip()


#: The part of a line from its first character that shows to its end. One match
#: for each line that is not blank.
_SHOWN = re.compile(r"[^\n \t" + _MARKS + r"][^\n]*")


def _shown_lines(text: str, end: int) -> int:
    """How many lines of ``text[:end]`` are not blank. It copies no line."""
    return sum(1 for _ in _SHOWN.finditer(text, 0, end))


# ---------------------------------------------------------------- header scan


@dataclass
class _Header:
    first: int
    second: int
    year: int
    hour: int
    minute: int
    second_: int
    ampm: str
    style: str
    has_sec: bool
    line_start: int  # offset of the line in the text
    rest_start: int  # offset of the first character after the header


def _match_header(text: str, start: int, end: int) -> _Header | None:
    """Return the header of the line ``text[start:end]``, or None.

    Work is bounded: it reads a short prefix of the line, never the whole line.
    """
    head = text[start : min(end, start + _HEADER_SCAN + 16)]
    s = head.lstrip(_MARKS)
    lead = len(head) - len(s)
    s = s[:_HEADER_SCAN]
    if s.startswith("["):
        m, style = _IOS.match(s), "ios"
    else:
        m, style = _ANDROID.match(s), "android"
    if m is None:
        return None
    a, _sep, b, y, hh, mm, ss, ap = m.groups()
    year = int(y)
    if len(y) == 2:
        year += 2000
    return _Header(
        int(a),
        int(b),
        year,
        int(hh),
        int(mm),
        int(ss) if ss else 0,
        ap.lower() if ap else "",
        style,
        ss is not None,
        start,
        start + lead + m.end(),
    )


def _style_of(h: _Header) -> tuple[str, bool, bool]:
    return (h.style, h.has_sec, bool(h.ampm))


_STYLE_SAMPLE = 200


def _common_style(headers: list[_Header]) -> tuple[str, bool, bool]:
    """The most common style in the first 200 headers. A tie goes to the first seen."""
    counts: dict[tuple[str, bool, bool], int] = {}
    for h in headers[:_STYLE_SAMPLE]:
        sig = _style_of(h)
        counts[sig] = counts.get(sig, 0) + 1
    best = _style_of(headers[0])
    for sig, c in counts.items():
        if c > counts[best]:
            best = sig
    return best


def _date_in(h: _Header, order: str) -> date | None:
    day, month = (h.first, h.second) if order == ORDER_DMY else (h.second, h.first)
    try:
        return date(h.year, month, day)
    except ValueError:
        return None


def _time_ok(h: _Header) -> int | None:
    """Return the 24-hour hour, or None when the time is not valid."""
    if h.minute > 59 or h.second_ > 59:
        return None
    if h.ampm:
        if not 1 <= h.hour <= 12:
            return None
        return h.hour % 12 + (12 if h.ampm == "p" else 0)
    return h.hour if h.hour <= 23 else None


def _backward_steps(headers: list[_Header], order: str) -> int:
    """Count how often the date steps back, over the headers valid in ``order``."""
    prev: date | None = None
    steps = 0
    for h in headers:
        d = _date_in(h, order)
        if d is None:
            continue
        if prev is not None and d < prev:
            steps += 1
        prev = d
    return steps


def _infer_order(headers: list[_Header]) -> str:
    """Pick the date order by evidence. A tie is ``unknown``. It never guesses.

    First evidence: a first number over 12 votes dmy, a second number over 12
    votes mdy. A clear majority (more than twice the other side) wins. With no
    such vote, the order with clearly fewer backward date steps wins.
    """
    dmy_votes = sum(1 for h in headers if h.first > 12)
    mdy_votes = sum(1 for h in headers if h.second > 12)
    if dmy_votes > 2 * mdy_votes:
        return ORDER_DMY
    if mdy_votes > 2 * dmy_votes:
        return ORDER_MDY
    if dmy_votes or mdy_votes:
        return ORDER_UNKNOWN  # votes split with no clear majority: ask a person
    dmy = _backward_steps(headers, ORDER_DMY)
    mdy = _backward_steps(headers, ORDER_MDY)
    if dmy * 2 < mdy:
        return ORDER_DMY
    if mdy * 2 < dmy:
        return ORDER_MDY
    return ORDER_UNKNOWN


# ---------------------------------------------------------------- one message


_SYSTEM_LABEL_PHRASES = (
    " created group ",
    " created this group",
    " changed the subject",
    " changed the group name",
    " changed this group",
    " changed the group description",
    " added ",
    " removed ",
    " left ",
    " joined using",
    " pinned a message",
    " changed their phone number",
)
_SYSTEM_LABEL_STARTS = ("your security code with",)
_SYSTEM_BODY_PHRASES = (
    "messages and calls are end-to-end encrypted",
    "created this group",
    "changed the subject",
    "changed this group",
    "changed the group",
    "joined using",
    "pinned a message",
    "security code changed",
)


def _is_system_label(label: str) -> bool:
    hay = _strip_marks(label).lower().strip() + " "
    return hay.startswith(_SYSTEM_LABEL_STARTS) or any(p in hay for p in _SYSTEM_LABEL_PHRASES)


def _split_sender(rest: str) -> tuple[str | None, str]:
    """Split ``Name: body``. A system line has no sender.

    WhatsApp writes its own text as ``Arun created group "Ops: Sales"``. The
    part before the first colon holds one of its phrases, so it is not a name.
    On iOS the app puts U+200E at the start of its own text after ``Name: ``.
    That mark counts only together with a phrase, because a media line has it too.
    """
    i = rest.find(": ", 0, _SENDER_SCAN)
    if i < 0 and rest.endswith(":") and len(rest) < _SENDER_SCAN:
        i = len(rest) - 1
    if i <= 0:
        return None, rest
    # A group name with ``: `` in it sits before the mark: ``Ops: Sales: <mark>text``.
    j = rest.find(": \u200e", 0, _SENDER_SCAN + 2)
    if j >= 0 and any(p in rest[j + 3 : j + 203].lower() for p in _SYSTEM_BODY_PHRASES):
        return None, rest
    label = rest[:i]
    if _is_system_label(label):
        return None, rest
    body = rest[i + 2 :]
    if body.startswith("\u200e") and any(p in body[:200].lower() for p in _SYSTEM_BODY_PHRASES):
        return None, rest
    label = _strip_marks(label).strip().lstrip("~").strip()
    if not label:
        return None, rest
    return label, body


def _phone_of(label: str) -> str | None:
    if not _PHONE.fullmatch(label):
        return None
    digits = "".join(c for c in label if c.isdigit())
    if not 7 <= len(digits) <= 15:
        return None
    return ("+" if label.startswith("+") else "") + digits


def _classify(body: str) -> tuple[str, str | None, str]:
    """Return (kind, media_name, text for the key). ``body`` has no marks."""
    first, _, caption = body.partition("\n")
    first = first.strip()
    low = first.lower()
    whole = body.strip().lower().rstrip(".")
    if whole in _DELETED or _is_deleted_by_admin(body):
        return KIND_DELETED, None, ""
    if low in _OMITTED or _is_view_once(low) or body.strip().lower() == "null":
        return KIND_MEDIA, None, _norm_text(caption)
    if low.endswith(_ATTACHED_SUFFIX):
        name = first[: -len(_ATTACHED_SUFFIX)].strip()
        if 0 < len(name) <= _MAX_MEDIA_NAME:
            return KIND_MEDIA, name, _norm_text(caption)
    if low.startswith("<attached:") and first.endswith(">"):
        name = first[len("<attached:") : -1].strip()
        if 0 < len(name) <= _MAX_MEDIA_NAME:
            return KIND_MEDIA, name, _norm_text(caption)
    return KIND_TEXT, None, _norm_text(body)


def _to_utc(h: _Header, hour: int, order: str, tz: tzinfo) -> datetime | None:
    d = _date_in(h, order)
    if d is None:
        return None
    try:
        local = datetime(d.year, d.month, d.day, hour, h.minute, h.second_, tzinfo=tz)
        return local.astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def _resolve_tz(tz: str | tzinfo) -> tzinfo:
    if isinstance(tz, tzinfo):
        return tz
    try:
        return ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError, OSError, TypeError):
        raise ExportError(ExportError.E_BAD_TIMEZONE) from None


# ---------------------------------------------------------------- public parse


def _scan_headers(text: str) -> list[_Header]:
    """Pass 1: every line that has a header shape.

    Only header lines are kept, so a file of 25 million empty lines costs no
    list of lines. A line whose time is impossible, or whose date is impossible
    in BOTH orders, is body text. It must not poison the date-order check.
    """
    headers: list[_Header] = []
    pos, n_text = 0, len(text)
    while pos <= n_text:
        nl = text.find("\n", pos)
        end = n_text if nl < 0 else nl
        h = _match_header(text, pos, end) if end - pos >= 12 else None
        if (
            h is not None
            and _time_ok(h) is not None
            and (_date_in(h, ORDER_DMY) is not None or _date_in(h, ORDER_MDY) is not None)
        ):
            headers.append(h)
            if len(headers) > MAX_MESSAGES:
                raise ExportError(ExportError.E_TOO_MANY_MESSAGES)
        if nl < 0:
            break
        pos = nl + 1
    return headers


_PASTE_BACK = timedelta(hours=1)
_PASTE_RETURN = timedelta(minutes=10)
_PASTE_MAX_RUN = 10


def _drop_pastes(
    starts: list[tuple[_Header, int, datetime]],
) -> tuple[list[tuple[_Header, int, datetime]], int]:
    """Keep a pasted run of header lines in the body of the message before it.

    A run is a paste only when ALL of these hold: it is contiguous, it has at
    most 10 header lines, each line is more than one hour before the newest
    time so far, and the first header after the run is at the newest time or
    later, or at most 10 minutes before it. Otherwise every line is real, and
    the first line of the run sets a new newest time. The look-ahead is at
    most 11 lines, so the work stays linear. No text is lost: a dropped line
    stays in the body of the message before it.
    """
    kept: list[tuple[_Header, int, datetime]] = []
    pasted = 0
    newest: datetime | None = None
    i, n = 0, len(starts)
    while i < n:
        item = starts[i]
        t = item[2]
        if newest is not None and t < newest - _PASTE_BACK and kept:
            run = 1
            while (
                run <= _PASTE_MAX_RUN and i + run < n and starts[i + run][2] < newest - _PASTE_BACK
            ):
                run += 1
            if (
                run <= _PASTE_MAX_RUN
                and i + run < n
                and starts[i + run][2] >= newest - _PASTE_RETURN
            ):
                pasted += run
                i += run
                continue
            newest = t
        elif newest is None or t > newest:
            newest = t
        kept.append(item)
        i += 1
    return kept, pasted


def parse_chat_text(
    text: str,
    *,
    tz: str | tzinfo,
    date_order: str | None = None,
) -> ParsedExport:
    """Parse decoded chat text. ``date_order`` is ``None``, ``"dmy"`` or ``"mdy"``."""
    zone = _resolve_tz(tz)
    if date_order not in (None, ORDER_DMY, ORDER_MDY):
        raise ExportError(ExportError.E_BAD_DATE_ORDER)
    if len(text) > MAX_TEXT_BYTES or len(text.encode("utf-8", "replace")) > MAX_TEXT_BYTES:
        raise ExportError(ExportError.E_TOO_LARGE)

    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")

    headers = _scan_headers(text)
    # One header style for the file: the most common one in the first 200 headers. A header-shaped
    # line in another style is body text.
    if headers:
        sig = _common_style(headers)
        headers = [h for h in headers if _style_of(h) == sig]

    order = date_order or _infer_order(headers)
    platform = headers[0].style if headers else "unknown"
    if order == ORDER_UNKNOWN:
        return ParsedExport(ORDER_UNKNOWN, platform, ())

    # Pass 2: a header that is a real date in the order starts a message. The
    # message runs to the line before the next one that starts a message.
    starts: list[tuple[_Header, int, datetime]] = []
    for h in headers:
        hour = _time_ok(h)
        utc = _to_utc(h, hour, order, zone) if hour is not None else None
        if utc is not None:
            starts.append((h, hour or 0, utc))
    starts, pasted = _drop_pastes(starts)
    dropped = _shown_lines(text, starts[0][0].line_start) if starts else 0

    # Pass 3: build messages and keys. A message is cut here, before any work.
    built: list[tuple[ParsedMessage, str, str]] = []  # message, minute, base digest
    seen: dict[str, int] = {}
    totals: dict[str, int] = {}
    for i, (h, _hour, utc) in enumerate(starts):
        stop = starts[i + 1][0].line_start - 1 if i + 1 < len(starts) else len(text)
        stop = min(max(stop, h.rest_start), h.rest_start + MAX_MESSAGE_CHARS)
        sender, body = _split_sender(_lstrip_marks(text[h.rest_start : stop]))
        body = _strip_marks(body)
        edited = False
        stripped = body.rstrip()
        if stripped.endswith(_EDITED):
            edited = True
            body = stripped[: -len(_EDITED)]
        body = body.strip("\n ")
        kind, media_name, key_text = _classify(body)
        if kind == KIND_TEXT and sender is None:
            kind = KIND_SYSTEM
        minute = utc.strftime("%Y%m%d%H%M")
        base = hashlib.sha256(f"wa1|{minute}|{kind}|{key_text}".encode()).hexdigest()
        n = seen.get(base, 0)
        seen[base] = n + 1
        totals[base] = n + 1
        key = "wa1:" + hashlib.sha256(f"{base}|{n}".encode()).hexdigest()[:32]
        msg = ParsedMessage(
            key=key,
            sent_at=utc,
            kind=kind,
            edited=edited,
            repeat_edge=False,
            sender=sender,
            phone=_phone_of(sender) if sender else None,
            body=body,
            media_name=media_name,
        )
        built.append((msg, minute, base))

    first_minute = built[0][1] if built else ""
    out: list[ParsedMessage] = []
    for msg, minute, base in built:
        if minute == first_minute and totals[base] > 1:
            msg = ParsedMessage(
                key=msg.key,
                sent_at=msg.sent_at,
                kind=msg.kind,
                edited=msg.edited,
                repeat_edge=True,
                sender=msg.sender,
                phone=msg.phone,
                body=msg.body,
                media_name=msg.media_name,
            )
        out.append(msg)
    return ParsedExport(order, platform, tuple(out), pasted, dropped)


def _read_capped(fp: io.BufferedIOBase | zipfile.ZipExtFile) -> bytes:
    """Read at most ``MAX_TEXT_BYTES``, counting the bytes as they come."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = fp.read(_CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_TEXT_BYTES:
            raise ExportError(ExportError.E_TOO_LARGE)
        chunks.append(chunk)
    return b"".join(chunks)


#: What ``zipfile`` and its decoders raise for a damaged file. The decoders
#: raise their own errors, and a file can ask for any of them.
_ZIP_FAULTS = (
    zipfile.BadZipFile,
    zlib.error,
    struct.error,
    RuntimeError,
    OSError,
    ValueError,
    EOFError,
    LookupError,
    OverflowError,
    MemoryError,
)


def _chat_bytes_from_zip(data: bytes) -> bytes:
    # `ZipFile` reads the whole list of the entries before anybody can count it.
    if data.count(b"PK\x01\x02") > MAX_ZIP_ENTRIES:
        raise ExportError(ExportError.E_TOO_LARGE)
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except _ZIP_FAULTS:
        raise ExportError(ExportError.E_ZIP_BAD) from None
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ExportError(ExportError.E_TOO_LARGE)
        chats = []
        for info in infos:
            name = info.filename.replace("\\", "/")
            base = name.rsplit("/", 1)[-1]
            if info.is_dir() or name.startswith("__MACOSX/") or base.startswith("._"):
                continue
            if base.lower().endswith(".txt"):
                chats.append(info)
        if not chats:
            raise ExportError(ExportError.E_ZIP_NO_CHAT)
        if len(chats) > 1:
            raise ExportError(ExportError.E_ZIP_MANY_CHATS)
        info = chats[0]
        if info.flag_bits & 0x1:
            raise ExportError(ExportError.E_ZIP_ENCRYPTED)
        # WhatsApp makes DEFLATE only. `zipfile` caps the output of one read for
        # these two. With BZIP2 or LZMA one read unpacks ALL of it, before
        # `_read_capped` counts a byte, and the declared size can lie.
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise ExportError(ExportError.E_ZIP_BAD)
        if info.file_size > MAX_TEXT_BYTES:
            raise ExportError(ExportError.E_TOO_LARGE)
        try:
            with zf.open(info) as fp:  # memory only: nothing is extracted
                return _read_capped(fp)
        except ExportError:
            raise
        except _ZIP_FAULTS:
            raise ExportError(ExportError.E_ZIP_BAD) from None


def parse_export(
    data: bytes,
    *,
    tz: str | tzinfo,
    date_order: str | None = None,
) -> ParsedExport:
    """Parse the bytes of an Android ``.txt``, an iOS ``_chat.txt`` or a ``.zip``."""
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ExportError(ExportError.E_TOO_LARGE)
    if data[:2] == b"PK":
        raw = _chat_bytes_from_zip(data)
    else:
        if len(data) > MAX_TEXT_BYTES:
            raise ExportError(ExportError.E_TOO_LARGE)
        raw = data
    return parse_chat_text(raw.decode("utf-8", errors="replace"), tz=tz, date_order=date_order)
