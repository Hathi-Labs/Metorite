"""The text of an attached mail (``.eml``), by pure parsing (task 6040).

:func:`acb_skills.attachment_text.extract_text` calls :func:`mail_text` for a
``.eml`` file. It gives the headers, the names of the files of the mail and
the text of its body. It never reads the bytes of a file inside the mail.

The parser is :mod:`email` of the standard library. A thread cannot stop a
parser, so the caps below stand IN FRONT of it:

* The bytes go in by small chunks (:data:`_FEED_BYTES`), with a deadline check
  before each one.
* A mail holds at most :data:`MAX_MAIL_LINES` lines. The rest is cut.
* A part holds at most :data:`MAX_MAIL_HEADERS` headers of at most
  :data:`MAX_MAIL_HEADER_CHARS` characters (:class:`_Part`). The standard
  library splits the parameters of a header in quadratic time.
* A mail holds at most :data:`MAX_MAIL_PARTS` parts. Each level of nesting
  costs a frame and a test of each line, so this also bounds the depth.
* A mail inside a mail is read to a depth of :data:`MAX_MAIL_DEPTH`. A deeper
  one is only named.
* A charset that is not on the list of :data:`_MAIL_CODECS` is read as UTF-8.
  A sender chooses it, and ``punycode`` decodes in quadratic time.

Fence: ``tests/unit/test_attachment_mail.py``.
"""
from __future__ import annotations

import base64
import codecs
import contextlib
import re
from collections.abc import Iterator
from email.header import decode_header
from email.message import Message
from email.parser import BytesFeedParser
from email.policy import compat32
from typing import Any

from acb_skills.attachment_text import (
    MAX_EXTRACT_CHARS,
    MAX_HTML_CHARS,
    AttachmentRefused,
    Extracted,
    _Deadline,
    html_to_lines,
)

__all__ = ["mail_text"]

#: The lines of a mail that the parser reads. A file of 25 MB in base64 has
#: about 340,000. Each line costs about 60 bytes of memory.
MAX_MAIL_LINES = 500_000
#: The characters of one header that the parser keeps.
MAX_MAIL_HEADER_CHARS = 8 * 1024
#: The headers of one part that the parser keeps.
MAX_MAIL_HEADERS = 500
#: The parts of one mail, at every depth. More refuse it.
MAX_MAIL_PARTS = 300
#: The mails inside mails that are read.
MAX_MAIL_DEPTH = 3
#: The file names that the text shows for one mail.
MAX_MAIL_FILES = 100
#: The characters of one header, and of one file name, in the text.
_SHOWN_HEADER = 2_000
_SHOWN_NAME = 200
_FEED_BYTES = 8 * 1024
_EOL = re.compile(rb"\r\n|\r|\n")
#: The codecs that a mail may name, by the name that Python gives each one.
#: Each decodes in C, in linear time.
_MAIL_CODECS = re.compile(
    r"utf-(?:7|8|8-sig|16|16-le|16-be|32|32-le|32-be)|ascii|iso8859-\d{1,2}|cp\d{3,5}"
    r"|koi8-[rtu]|kz1048|mac-[a-z]+|tis-620|ptcp154|gb2312|gbk|gb18030|hz|big5(?:hkscs)?"
    r"|johab|(?:euc|shift|iso2022)_[a-z0-9_]+")
#: The headers that the text shows, in this order.
_SHOWN = ("From", "To", "Cc", "Date", "Subject")
#: A file with none of these headers is no mail.
_MAIL_HEADERS = ("from", "to", "date", "subject", "received", "message-id")
#: The types that a mail shows as its text. Each other part is a file.
_TEXT_TYPES = frozenset({"text/plain", "text/html"})

_NOT_MAIL = (
    "I could not read this file as a mail. Ask the member to open it in the "
    "mail app, and to paste the text here."
)
#: The body of a mail whose parts do not parse, and of one with no text.
_NO_BODY = (
    "(I could not read the text of this mail. It can be damaged. Ask the member "
    "to open it in the mail app, and to paste the text here.)"
)
_EMPTY_BODY = "(This mail holds no text that I can read.)"
_TOO_COMPLEX = (
    "This mail holds too many parts, so I did not read it. Ask the member to "
    "open it in the mail app, and to paste the text here."
)


class _Part(Message):
    """One part of a mail, with the two caps on its headers."""

    def set_raw(self, name: str, value: str) -> None:
        if len(self) < MAX_MAIL_HEADERS:
            super().set_raw(name, value[:MAX_MAIL_HEADER_CHARS])


def _parse(data: bytes, deadline: _Deadline) -> Message:
    """The parsed mail. :exc:`AttachmentRefused` at :data:`MAX_MAIL_PARTS`."""
    made = 0

    def _new(policy: Any = compat32) -> _Part:
        nonlocal made
        made += 1
        if made > MAX_MAIL_PARTS:
            raise AttachmentRefused(_TOO_COMPLEX)
        return _Part(policy=policy)

    parser = BytesFeedParser(_new, policy=compat32)
    for at in range(0, len(data), _FEED_BYTES):
        deadline.check()
        parser.feed(data[at:at + _FEED_BYTES])
    deadline.check()
    return parser.close()


def _cut_lines(data: bytes) -> tuple[bytes, bool]:
    """*data* up to :data:`MAX_MAIL_LINES` lines, and whether that cut it."""
    if data.count(b"\n") + data.count(b"\r") <= MAX_MAIL_LINES:
        return data, False
    for number, end in enumerate(_EOL.finditer(data), start=1):
        if number >= MAX_MAIL_LINES and end.end() < len(data):
            return data[:end.end()], True
    return data, False


def _codec(name: str | None) -> str:
    """The codec of the charset *name* of a sender, else UTF-8."""
    try:
        found = codecs.lookup(name or "utf-8").name
    except (LookupError, ValueError):
        return "utf-8"
    return found if _MAIL_CODECS.fullmatch(found) else "utf-8"


def _words(value: str, limit: int) -> str:
    """A header value on one line, with its encoded words decoded."""
    line = " ".join(
        value.encode("utf-8", "surrogateescape").decode("utf-8", "replace").split())
    with contextlib.suppress(Exception):  # a broken encoded word stays as it is
        line = "".join(
            part if isinstance(part, str)
            else part.decode(_codec(charset) if charset else "raw-unicode-escape", "replace")
            for part, charset in decode_header(line[:limit * 2]))
    line = " ".join(line.split())
    return line if len(line) <= limit else line[:limit] + "..."


def _header(mail: Message, name: str) -> str:
    """The first header *name* of *mail*, as the parser kept it."""
    raw = next((v for k, v in mail.raw_items() if k.lower() == name.lower()), "")
    return _words(str(raw), _SHOWN_HEADER)


def _file_name(part: Message) -> str:
    """The file name of *part* on one line, or ``""``."""
    try:
        return _words(str(part.get_filename() or ""), _SHOWN_NAME)
    except Exception:  # a broken name parameter (RFC 2231)
        return ""


def _is_mail(part: Message) -> bool:
    return part.get_content_type() == "message/rfc822" and part.is_multipart()


def _leaves(mail: Message) -> Iterator[Message]:
    """The parts of *mail* with no part of their own, in order. An attached
    mail counts as one part, and the walk never enters it."""
    stack: list[Any] = [mail]
    while stack:
        part = stack.pop()
        if part is not mail and part.get_content_maintype() == "message":
            yield part
        elif part.is_multipart():
            stack.extend(reversed(part.get_payload()))
        else:
            yield part


def _inner(part: Message, deadline: _Deadline) -> Message:
    """The mail inside the ``message/rfc822`` part *part*.

    RFC 2046 gives such a part no base64, and some senders use it. The parser
    then reads the base64 text as the body of a mail with no header."""
    mail = part.get_payload(0)
    encoding = str(part.get("Content-Transfer-Encoding", "")).strip().lower()
    if encoding == "base64" and not len(mail):
        # ``decode=True`` gives the bytes. Without it, the parser decodes them
        # in the charset that the sender names.
        try:
            return _parse(base64.b64decode(mail.get_payload(decode=True) or b""), deadline)
        except ValueError:  # it was no base64 (AttachmentRefused is one too)
            deadline.check()
    return mail


def _is_file(part: Message, mail: Message) -> bool:
    """True when *part* of *mail* is a file. The text of a mail with one part is
    the mail itself, also with a name."""
    if part.get_content_type() not in _TEXT_TYPES:
        return True
    disposition = str(part.get("Content-Disposition", "")).strip().lower()
    return part is not mail and (
        disposition.startswith("attachment") or bool(_file_name(part)))


def _decoded(part: Message) -> tuple[str, bool]:
    """The text of a text part, in the charset that it names, and whether a
    cap cut it. The lines of a longer text would cost hundreds of MB."""
    raw = part.get_payload(decode=True)
    if not isinstance(raw, bytes):
        return "", False
    try:
        charset = part.get_content_charset()
    except Exception:  # a broken charset parameter
        charset = None
    text = raw[:MAX_HTML_CHARS].decode(_codec(charset), "replace")
    return text, len(raw) > MAX_HTML_CHARS


class _Reader:
    """The text of one mail and of the mails inside it."""

    def __init__(self, deadline: _Deadline) -> None:
        self.deadline = deadline
        self.out: list[str] = []
        self.chars = 0
        self.mails = 0
        self.stopped = False

    def add(self, text: str) -> None:
        """Keep *text*, up to :data:`MAX_EXTRACT_CHARS` in all."""
        room = MAX_EXTRACT_CHARS - self.chars
        if len(text) > room:
            self.stopped = True
            text = text[:max(0, room)]
        self.out.append(text)
        self.chars += len(text) + 1

    def read(self, mail: Message, depth: int) -> None:
        self.mails += 1
        for name in _SHOWN:
            value = _header(mail, name)
            if value:
                self.add(f"{name}: {value}")
        plain: list[Message] = []
        html: list[Message] = []
        broken = False
        inner: list[tuple[Message, Message]] = []
        names: list[str] = []
        for part in _leaves(mail):
            self.deadline.check()
            if part.get_content_maintype() == "multipart":
                broken = True  # its boundary is wrong, so its parts are lost
            elif _is_mail(part):
                inner.append((part, _inner(part, self.deadline)))
            elif _is_file(part, mail):
                name = _file_name(part)
                if name:
                    names.append(name)
            else:
                (html if part.get_content_type() == "text/html" else plain).append(part)
        # A mail past the depth is only named, as a file is.
        deep = depth >= MAX_MAIL_DEPTH
        for part, attached in inner:
            subject = _header(attached, "Subject")
            names.append(_file_name(part) or (f"{subject}.eml" if subject else "attached.eml"))
        if names:
            more = len(names) - MAX_MAIL_FILES
            names = names[:MAX_MAIL_FILES] + ([f"and {more} more"] if more > 0 else [])
            self.add("Files in this mail: " + "; ".join(names))
        self.add("")
        self.stopped = self.stopped or broken
        if not self.body(plain, html):
            self.add(_NO_BODY if broken else _EMPTY_BODY)
        for number, (_part, attached) in enumerate(inner, start=1):
            if deep or self.chars >= MAX_EXTRACT_CHARS:
                self.stopped = True
                return
            self.add(f"\n--- Attached mail {number} ---")
            self.read(attached, depth + 1)

    def body(self, plain: list[Message], html: list[Message]) -> bool:
        """The plain text of the mail. With none, the text of its HTML. True
        when there was any."""
        words = found = False
        for part in plain:
            self.deadline.check()
            text, cut = _decoded(part)
            self.stopped = self.stopped or cut
            text = "\n".join(line.rstrip() for line in text.splitlines()).strip()
            if text:
                words = True
                self.add(text)
        for part in [] if words else html:
            text, cut = _decoded(part)
            self.stopped = self.stopped or cut
            try:
                lines, stopped = html_to_lines(text, self.deadline)
            except (AttachmentRefused, MemoryError):
                raise
            except Exception:  # a broken HTML body keeps the headers of the mail
                lines, stopped = [_NO_BODY], True
            self.stopped = self.stopped or stopped
            if lines:
                found = True
                self.add("\n".join(lines))
        return words or found


def mail_text(data: bytes, deadline: _Deadline) -> Extracted:
    """The headers, the file names and the body of the mail *data*."""
    data, cut = _cut_lines(data)
    reader = _Reader(deadline)
    try:
        mail = _parse(data, deadline)
        if not any(name in mail for name in _MAIL_HEADERS):
            raise AttachmentRefused(_NOT_MAIL)
        reader.read(mail, 1)
    except (AttachmentRefused, MemoryError):
        raise
    except Exception:  # every parser failure is one clean refusal
        raise AttachmentRefused(_NOT_MAIL) from None
    stopped = cut or reader.stopped
    return Extracted(
        text="\n".join(reader.out)[:MAX_EXTRACT_CHARS].strip(), kind="eml", unit="mail",
        read=reader.mails, total=None if stopped else reader.mails, stopped=stopped,
    )
