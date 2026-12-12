"""Text steps that run in linear time on the text of a stranger (task 6069).

🔴 **Why.** The gateway is one process for every organization, and a regular
expression holds the whole process while it runs. ``<[^>]+>`` tries each ``<``
to the end of the text when no ``>`` follows. So one mail of 200 KB, sent by
anyone, stopped the server for minutes.

Use these functions on the text of a mail, a web page or a file. Do not write
a second copy of one.

Fence: ``tests/unit/test_mail_text_linear.py``.
"""

from __future__ import annotations

import codecs
import contextlib
import html as _html
import re
from collections.abc import Callable

__all__ = ["CHARSETS", "decode", "strip_tags", "sub_closed", "unescape"]

#: The charsets that :func:`decode` reads, each by the name of its codec.
CHARSETS = frozenset({
    "ascii", "utf-7", "utf-8", "utf-8-sig", "utf-16", "utf-16-be", "utf-16-le",
    "utf-32", "utf-32-be", "utf-32-le",
    *(f"iso8859-{n}" for n in (*range(1, 12), *range(13, 17))),
    *(f"cp{n}" for n in range(1250, 1259)),
    *(f"cp{n}" for n in (437, 720, 737, 775, 850, 852, 855, 856, 857, 858, 860, 861,
                         862, 863, 864, 865, 866, 869, 874, 932, 949, 950, 1125)),
    "big5", "big5hkscs", "gb2312", "gbk", "gb18030", "hz",
    "euc_jp", "euc_jis_2004", "euc_jisx0213", "euc_kr", "johab",
    "shift_jis", "shift_jis_2004", "shift_jisx0213",
    "iso2022_jp", "iso2022_jp_1", "iso2022_jp_2", "iso2022_jp_2004", "iso2022_jp_3",
    "iso2022_jp_ext", "iso2022_kr",
    "koi8-r", "koi8-t", "koi8-u", "kz1048", "ptcp154", "tis-620", "hp-roman8",
    *(f"mac-{name}" for name in (
        "arabic", "croatian", "cyrillic", "farsi", "greek", "iceland", "latin2",
        "roman", "romanian", "turkish")),
})
#: No name of a charset is longer. Python keeps each unknown name for ever.
_CHARSET_MAX_CHARS = 40


def decode(data: bytes, charset: str | None) -> str:
    """*data* as text, in the *charset* that a stranger names, else in UTF-8.

    🔴 A sender writes the charset of a mail. ``punycode`` is a codec of
    Python, and 512 KB of it took 152 s. ``idna`` and ``undefined`` raise, also
    with ``errors="replace"``. So only a charset of :data:`CHARSETS` decodes
    *data*. Each bad byte becomes U+FFFD, and this function never raises.
    """
    name = charset or "utf-8"
    codec = ""
    if len(name) <= _CHARSET_MAX_CHARS:
        with contextlib.suppress(LookupError, ValueError):  # no such charset
            codec = codecs.lookup(name).name
    return data.decode(codec if codec in CHARSETS else "utf-8", "replace")


_TAG = re.compile(r"<[^>]+>")

#: The zeros before the number of a character reference.
_REF_ZEROS = re.compile(r"&#0+(?=[0-9])")
#: A number over the last character of Unicode, which has 7 digits.
_REF_TOO_LARGE = re.compile(r"&#[0-9]{8,}+;?")


def sub_closed(
    pattern: re.Pattern[str], by: str | Callable[[re.Match[str]], str],
    text: str, close: str,
) -> str:
    """``pattern.sub(by, text)``, in linear time.

    It is for a pattern with this form: an opening mark, then any text up to
    the first *close*. Such a pattern looks for *close* to the end of the
    text. After the last *close* it can find none, and it looks again from
    each opening mark. So the text after the last *close* stays as it is.
    """
    last = text.rfind(close)
    if last < 0:
        return text
    cut = last + len(close)
    return pattern.sub(by, text[:cut]) + text[cut:]


def strip_tags(text: str, by: str = "") -> str:
    """``re.sub(r"<[^>]+>", by, text)``, in linear time."""
    return sub_closed(_TAG, by, text, ">")


def unescape(text: str) -> str:
    """``html.unescape``, for a text that can hold a very long number.

    ``html.unescape`` raises ``ValueError`` on ``&#`` with more than 4,300
    digits, because Python refuses to read such a number. So one mail stopped
    each step that reads its HTML. A number over the last character of
    Unicode reads as U+FFFD, as ``html.unescape`` reads a shorter one.
    """
    if "&#" in text:
        text = _REF_TOO_LARGE.sub("\ufffd", _REF_ZEROS.sub("&#", text))
    return _html.unescape(text)
