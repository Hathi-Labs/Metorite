"""The one parse of the raw mail of a stranger (task 6069).

The parser of the standard library is slow on a hostile mail, and it raises on
some. :func:`parse_mail` is ``email.message_from_string`` with a limit on each:

* **A long header.** The library copies the rest of a header for each word of
  it. A ``Subject`` of 1 MB took 23 s. It reads a ``Content-Type`` some 20
  times, and one of 3,000 characters took 600 ms. So a header stops at
  :data:`HEADER_MAX_CHARS`, the library reads each one once, and a
  ``Content-Type`` over :data:`SHORT_HEADER_CHARS` reads as plain text. So does each ``Content-``
  header after the first :data:`CONTENT_MAX_CHARS` of a mail.
* **A header that raises.** A ``Content-`` header then reads as plain text, and
  each other one as empty. One log line for each mail names the first. A
  header never loses a mail, because the sync does not read a mail again.
* **Many headers, parts or lines, and deep parts.** The parse stops at :data:`MAX_PARTS`,
  :data:`MAX_DEPTH` or :data:`PARSE_MAX_S`. The parts before the stop stay, so
  the mail keeps its text.

The address headers do not come through the header parser of the library.
:mod:`email_ingestion.addresses` reads them raw.

Fence: ``tests/unit/test_mail_text_linear.py``.
"""

from __future__ import annotations

import contextlib
import logging
import re
import time
from collections import Counter
from email.feedparser import FeedParser
from email.header import decode_header
from email.message import EmailMessage, Message
from email.policy import Compat32, EmailPolicy
from typing import Any

from acb_common.linear_text import decode

from email_ingestion.persist import TRUNCATION_MARKER

logger = logging.getLogger(__name__)

#: The characters of one header that the parser reads. A file name of 255
#: Devanagari letters takes some 3,000 in percent encoding, and a mail can give
#: the name two times.
HEADER_MAX_CHARS = 5_000
#: A header that is not longer costs little.
SHORT_HEADER_CHARS = 500
#: The parameters of one long ``Content-`` header.
MAX_PARAMS = 200
#: The long ``Content-Disposition`` headers of one mail that the library reads.
#: Each later one reads as plain text.
MAX_LONG_NAMES = 10
#: The characters of the ``Content-`` headers of one mail that the library
#: reads. It takes up to 10 ms for a hostile header of 500 characters, and a
#: mail can hold 3,000 of them. A mail with 100 files holds some 30,000. Each
#: later header reads as plain text.
CONTENT_MAX_CHARS = 40_000
#: The headers of one mail, or of one part.
MAX_HEADERS = 1_000
#: The parts of one mail. Python cannot walk parts that are 1,000 deep.
MAX_PARTS = 1_000
MAX_DEPTH = 200
#: The CPU seconds of one parse. A mail of 36 MB with files takes under 1 s.
PARSE_MAX_S = 4.0
_FEED_CHARS = 8 * 1024

#: The two headers that the library reads for each part, some 20 times.
_READ_OFTEN = frozenset({"content-type", "content-transfer-encoding"})

#: One whole encoded word. No part of it holds a ``?``, so it reads in linear time.
_ENCODED_WORD = re.compile(r"=\?[^?]+\?[bBqQ]\?[^?]*\?=")


def _cut(name: str, value: str) -> str:
    """*value* of the header *name* (lower case), not over its limits.

    A ``Content-`` header ends at a parameter that is whole. A parameter of
    RFC 2231 that stops after ``filename*`` raises in the library."""
    if name.startswith("content-") and len(value) > SHORT_HEADER_CHARS:
        value = ";".join(value.split(";", MAX_PARAMS)[:MAX_PARAMS])
    if len(value) <= HEADER_MAX_CHARS:
        return value
    if name == "list-unsubscribe":
        return ""  # a cut link is another link
    head = value[:HEADER_MAX_CHARS]
    if name.startswith("content-"):
        return head.rpartition(";")[0] or head
    if name == "subject":
        # A word that is cut goes, if it is encoded. It holds no white space.
        words = head.rsplit(None, 1)
        if words and not value[HEADER_MAX_CHARS].isspace() and (
                words[-1].startswith("=") or "=?" in words[-1]):
            head = words[0] if len(words) > 1 else ""
        return head + TRUNCATION_MARKER
    return head


def _as_text(name: str, value: str) -> str:
    """The header as plain text, which ``Message`` reads with no parse. The
    parameters go when one of them raises there."""
    text = value.replace("\r", "").replace("\n", "")
    part = Message()
    part[name] = text
    try:
        part.get_params(header=name)
        part.get_content_charset()
        part.get_filename()
    except Exception:
        return text.partition(";")[0]
    return text


class _Mail(EmailMessage):
    """One mail or one part, with at most :data:`MAX_HEADERS` headers."""

    def get_filename(self, failobj: Any = None) -> Any:
        """The file name, also when :func:`_as_text` left its encoded words.

        ``decode_header`` takes quadratic time on a word that does not end, and
        a mail can hold such a name in each of 1,000 parts. So it reads only a
        name whose encoded words are all whole."""
        name = super().get_filename(failobj)
        if isinstance(name, str) and "=?" in name and all(
                _ENCODED_WORD.fullmatch(w) for w in name.split() if "=?" in w):
            with contextlib.suppress(Exception):  # a broken word stays as it came
                return "".join(
                    piece if isinstance(piece, str)
                    else decode(piece, charset) if charset
                    else piece.decode("raw-unicode-escape")
                    for piece, charset in decode_header(name))
        return name

    def is_attachment(self) -> bool:
        """The library asks a parsed header, and :func:`_as_text` gives a text."""
        return self.get_content_disposition() == "attachment"

    def set_raw(self, name: str, value: Any) -> None:
        if len(self) < MAX_HEADERS:
            super().set_raw(name, value)


class _MailPolicy(EmailPolicy):
    """``email.policy.default`` for ONE mail, with the limits of a header."""

    message_factory = _Mail

    def __init__(self, **kw: Any) -> None:
        super().__init__(**kw)
        # A policy refuses a new attribute.
        object.__setattr__(self, "_read", {})  # each header of the mail, read once
        object.__setattr__(self, "_count", Counter())

    def header_fetch_parse(self, name: str, value: Any) -> Any:
        if not isinstance(value, str) or hasattr(value, "name"):
            return super().header_fetch_parse(name, value)
        key = (name.lower(), value)
        if key not in self._read:
            self._read[key] = self._first_read(name, value)
        return self._read[key]

    def _first_read(self, name: str, value: str) -> Any:
        key = name.lower()
        if len(value) > SHORT_HEADER_CHARS:
            value = _cut(key, value)
            self._count[key] += 1
            if key in _READ_OFTEN or (key == "content-disposition"
                                      and self._count[key] > MAX_LONG_NAMES):
                return _as_text(key, value)
        if key.startswith("content-"):
            self._count["content"] += len(value)
            if self._count["content"] > CONTENT_MAX_CHARS:
                return _as_text(key, value)
        try:
            return super().header_fetch_parse(name, value)
        except Exception as exc:  # RecursionError too
            self._count["faults"] += 1
            if self._count["faults"] == 1:
                logger.warning("email_ingestion: a %s header of a mail did not parse (%s), "
                               "so the mail goes on with no parse of it", key, type(exc).__name__)
            if key.startswith("content-"):
                return _as_text(key, value)
            return self.header_factory(name, "")


class _MailCompat32(Compat32):
    """``email.policy.compat32``, with the limit on the ``Content-`` headers.

    A parameter of one can name its own charset (RFC 2231), and the library
    decodes it with any codec of Python, ``punycode`` too."""

    def header_fetch_parse(self, name: str, value: Any) -> Any:
        key = name.lower()
        if isinstance(value, str) and key.startswith("content-"):
            value = _cut(key, value)
        return super().header_fetch_parse(name, value)


MAIL_COMPAT32 = _MailCompat32()


class _Enough(Exception):
    """The mail has too many parts, or they are too deep."""


def parse_mail(raw: str | bytes) -> Any:
    """``email.message_from_string`` or ``message_from_bytes``, with
    ``email.policy.default`` and the limits of this module."""
    text = raw if isinstance(raw, str) else raw.decode("ascii", "surrogateescape")
    made: list[Any] = []
    parser: Any = None

    def part(policy: Any) -> Any:
        depth = len(parser._msgstack) if parser else 0
        if len(made) >= MAX_PARTS or depth >= MAX_DEPTH:
            raise _Enough
        made.append(_Mail(policy=policy))
        return made[-1]

    parser = FeedParser(part, policy=_MailPolicy())
    made.clear()  # the constructor makes one, as a test
    began = time.thread_time()
    try:
        for at in range(0, len(text), _FEED_CHARS):
            parser.feed(text[at:at + _FEED_CHARS])
            if time.thread_time() - began > PARSE_MAX_S:
                break
        else:
            return parser.close()
        parser.close()
        # The last part is not whole. It goes, if a part before it has text.
        if any(p.get_content_maintype() == "text" and p.get_payload() for p in made[:-1]):
            made[-1].set_payload("")
    except _Enough:
        pass
    logger.warning("email_ingestion: the parse of a mail stopped after %d parts", len(made))
    for one in made:
        if one.get_payload() is None:  # it had no part yet
            one.set_payload("")
    return made[0]
