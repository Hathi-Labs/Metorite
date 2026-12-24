"""The ONE display mask of a server URL (task 5154, INT-SEC-1a).

An MCP server URL can hold a key. A Zoho generated URL holds it in the path
(``https://<server>.zohomcp.<dc>/mcp/<key>/message``). Another server holds it
in the query, or as a user and a password before the host. The registry keeps
the full URL, because the run sends to it. Each reader that a person or a log
sees shows :func:`mask_server_url` of it.

The rules, in order:

1. **Zoho.** On a host ``*.zohomcp.<dc>`` (any case, a trailing dot too), the
   mask hides each segment after the first ``mcp`` segment, whatever its
   shape. An endpoint word (:data:`_ZOHO_ENDPOINT_WORDS`) is not a key, so the
   catalog URL ``/mcp/message`` stays. Empty segments do not count.
2. **Each path segment** that :func:`key_like` finds is masked.
3. **Each query value** (:func:`_masked_value`). Protection wins over
   display. The mask hides a value when its whole name holds a secret word
   (:data:`_SECRET_NAME_WORDS`, as a part of the name, brackets included).
   It hides a value of :data:`HELD_MIN` characters or more too, under any
   name. A part with no ``=`` is a value with no name. The name stays.

   Only a whole name on :data:`_PLAIN_NAMES` keeps a long value in clear. A
   name with brackets is never plain. The value must be made of
   ``A-Z a-z 0-9 . _ : -`` only (:data:`_PLAIN_VALUE_SHAPE`). It must hold
   one of ``. _ : -``, and :func:`key_like` must not find it. So
   ``?version=2025-03-26`` stays. The mask hides ``?page=12345678`` and
   ``?mode=read;sig=abcd``.
4. **The user info** (a user and a password) is dropped.
5. **The fragment** follows the query rule.

A URL with no key comes out unchanged, so each catalog URL of
``connector_list.json`` shows as it is. A URL that does not parse shows
:data:`MASK` only. The mask never raises.

:func:`key_like` is the ONE rule of a key-like URL part. The MAF error scrub
(``orchestrator._maf_mcp``) reads it and :data:`HELD_MIN`. The scrub holds
each query value of :data:`HELD_MIN` characters or more, with no allow list.

:func:`holds_mask` finds :data:`MASK` in a place that the mask writes. A save
refuses such a URL unless it is the mask of the stored URL
(``gateway.connections.mcp.save``), so the mask is never stored as a URL.

Two log filters. :class:`ServerUrlMaskFilter` sits on the ``httpx`` logger,
because httpx logs each request URL at INFO. :class:`ServerUrlRootFilter`
sits on each handler of the root logger. It masks the full message, the
exception text and the stack text of each record that reaches the root, from
any logger, such as the ``mcp`` library. :func:`install_url_mask_filter` puts
them in place. ``configure_logging`` installs both, after its root handler
exists. The import of ``gateway.outbound_guard`` installs the ``httpx`` one.

The module imports the standard library only, so each service can import it.
Fences: ``tests/unit/test_mcp_url_mask.py``,
``tests/unit/test_mcp_url_masked_r8.py`` (R8) and
``tests/unit/test_mcp_url_reader_fence.py``.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import unquote, urlsplit, urlunsplit

__all__ = [
    "HELD_MIN",
    "MASK",
    "ServerUrlMaskFilter",
    "ServerUrlRootFilter",
    "holds_mask",
    "install_url_mask_filter",
    "key_like",
    "mask_server_url",
    "mask_urls_in_text",
]

#: The mask of a hidden URL part. The MAF error scrub uses the same mask.
MASK = "***"
#: The shortest URL part that :func:`key_like` can find, and the shortest
#: query value that the mask hides under any name off :data:`_PLAIN_NAMES`.
#: A shorter part is a word such as ``mcp`` or ``v1``. The MAF error scrub
#: reads it too.
HELD_MIN = 8
#: The secret words. A query name is secret when it holds one of them
#: anywhere, so ``userPassword``, ``keyid``, ``signing`` and
#: ``user[password]`` are secret. A keyless name such as ``design``
#: (``sig``) is masked too, and that is cosmetic: a save of the mask keeps
#: the stored URL.
_SECRET_NAME_WORDS = (
    "key", "token", "secret", "pass", "passwd", "pwd", "passcode", "pin", "otp",
    "auth", "sig", "credential", "session", "code", "bearer", "jwt", "sid", "hmac",
)
#: The plain query names. Only a whole name on this list keeps a value of
#: :data:`HELD_MIN` characters or more in clear. The value must have the
#: rule 3 shape. The mask hides each other long value under these names too.
#: Add a name only when it can never name a secret. Each name has the shape
#: of :data:`_PLAIN_NAME_SHAPE`.
_PLAIN_NAMES = frozenset({
    "version", "api-version", "api_version", "transport", "format", "lang",
    "locale", "mode", "region", "page", "limit", "offset", "sort", "order",
    "read_only", "readonly", "debug", "v",
})
#: The only shape of a plain name. A name with brackets, a dot or any other
#: mark is never plain.
_PLAIN_NAME_SHAPE = re.compile(r"[a-z0-9_-]+")
#: The only shape of a long value that stays under a plain name. The pairs
#: split on ``&`` only. So any other mark masks the value, such as ``;``,
#: ``%``, ``+``, ``/``, ``~``, ``,``, ``=`` or a space.
_PLAIN_VALUE_SHAPE = re.compile(r"[A-Za-z0-9._:-]+")
#: A long value under a plain name must hold one of these marks.
_PLAIN_VALUE_MARKS = frozenset("._:-")
_ZOHO_HOST = re.compile(r"(?:^|\.)zohomcp\.[a-z]{2,}(?:\.[a-z]{2,})?$")
#: A segment after ``mcp`` on a Zoho host that is an endpoint, not a key.
_ZOHO_ENDPOINT_WORDS = frozenset({"message", "sse", "mcp", "stream"})
_URL_IN_TEXT = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s\"'<>]+")
#: One whole URL with no white space. An argument of this shape goes to
#: :func:`mask_server_url` whole, so a quote in it does not end it.
_ONE_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://\S+")
#: A mark of a sentence at the end of a URL in a text. It is not a part of it.
_TRAILING_MARKS = ".,;:!?)]}"
#: The text of a record when its mask fails. It holds no part of the record.
_MASK_FAILED = "log line hidden: the URL mask failed"


def key_like(part: str) -> bool:
    """True for a URL part that can be a key: long, or letters with digits."""
    return len(part) >= 16 or (
        len(part) >= HELD_MIN and any(c.isdigit() for c in part)
        and any(c.isalpha() for c in part))


def _masked_value(name: str, value: str) -> bool:
    """True when the query *value* under *name* must be masked (rule 3).

    The name checks read the whole name, lower-cased and with its
    percent-encoding read. Nothing is stripped from it.

    1. A name that holds a secret word masks the value, whatever its length.
    2. A value under :data:`HELD_MIN` characters stays.
    3. A longer value stays only under a name on :data:`_PLAIN_NAMES`. The
       raw value must fully match :data:`_PLAIN_VALUE_SHAPE` and hold a mark
       of :data:`_PLAIN_VALUE_MARKS`. :func:`key_like` must not find it. The
       mask hides each other value."""
    whole = unquote(name).lower()
    if any(word in whole for word in _SECRET_NAME_WORDS):
        return True
    text = unquote(value)
    if len(text) < HELD_MIN:
        return False
    plain = bool(_PLAIN_NAME_SHAPE.fullmatch(whole)) and whole in _PLAIN_NAMES
    if not plain or not _PLAIN_VALUE_SHAPE.fullmatch(value):
        return True
    if not any(c in _PLAIN_VALUE_MARKS for c in value):
        return True
    return key_like(value)


def _masked_pairs(text: str) -> str:
    """A query or a fragment with each secret value masked (rule 3)."""
    parts = []
    for piece in text.split("&"):
        name, sep, value = piece.partition("=")
        if not sep:
            name, value = "", piece
        if value and _masked_value(name, value):
            value = MASK
        parts.append(f"{name}={value}" if sep else value)
    return "&".join(parts)


def _zoho_key_at(segments: list[str]) -> set[int]:
    """The places of the Zoho key segments (rule 1).

    Each segment after the first ``mcp`` segment that is not an endpoint
    word. Empty segments do not count."""
    lowered = [unquote(seg).lower() for seg in segments]
    if "mcp" not in lowered:
        return set()
    first = lowered.index("mcp")
    return {i for i in range(first + 1, len(segments))
            if lowered[i] and lowered[i] not in _ZOHO_ENDPOINT_WORDS}


def _masked_path(path: str, *, zoho: bool) -> str:
    segments = path.split("/")
    out = [MASK if seg and key_like(unquote(seg)) else seg for seg in segments]
    if zoho:
        for i in _zoho_key_at(segments):
            out[i] = MASK
    return "/".join(out)


def _zoho_host(host: str) -> bool:
    return bool(_ZOHO_HOST.search(host.lower().rstrip(".")))


def mask_server_url(url: Any) -> str:
    """*url* safe to show to a person or a log. See the module rules."""
    if url is None:
        return ""
    try:
        text = url if isinstance(url, str) else str(url)
        if not text:
            return ""
        parts = urlsplit(text)
        netloc = parts.netloc.rpartition("@")[2]
        path = _masked_path(parts.path, zoho=_zoho_host(parts.hostname or ""))
        query = _masked_pairs(parts.query) if parts.query else parts.query
        fragment = _masked_pairs(parts.fragment) if parts.fragment else parts.fragment
        if (netloc, path, query, fragment) == (
                parts.netloc, parts.path, parts.query, parts.fragment):
            return text
        return urlunsplit((parts.scheme, netloc, path, query, fragment))
    except Exception:  # a URL that does not parse shows nothing of itself
        return MASK


def _pairs_hold_mask(text: str) -> bool:
    for piece in text.split("&"):
        value = piece.partition("=")[2] if "=" in piece else piece
        if unquote(value) == MASK:
            return True
    return False


def holds_mask(url: Any) -> bool:
    """True when *url* holds :data:`MASK` in a place that the mask writes.

    The places are a path segment, a query value and a fragment value. A
    URL that does not parse is true when its text holds :data:`MASK`, so a
    check of it fails closed. It never raises."""
    try:
        text = url if isinstance(url, str) else str(url or "")
        if MASK not in unquote(text):
            return False
        parts = urlsplit(text)
        return (any(unquote(seg) == MASK for seg in parts.path.split("/"))
                or _pairs_hold_mask(parts.query) or _pairs_hold_mask(parts.fragment))
    except Exception:  # fail closed
        return True


def mask_urls_in_text(text: str) -> str:
    """*text* with each URL in it masked by :func:`mask_server_url`.

    A URL in free text ends at a white space, a quote or an angle mark, so
    a URL that holds a quote is cut there. An argument of a record that is
    one whole URL does not go through this (:func:`_masked_arg`)."""
    if "://" not in text:
        return text
    return _URL_IN_TEXT.sub(_masked_match, text)


def _masked_match(match: re.Match[str]) -> str:
    """One URL of a text, masked. A stop mark at its end stays outside it."""
    found = match.group(0)
    url = found.rstrip(_TRAILING_MARKS)
    return mask_server_url(url) + found[len(url):]


def _masked_arg(value: Any) -> Any:
    """One argument of a log record, masked. A number stays a number.

    An argument that is one whole URL, such as an ``httpx.URL``, goes whole
    to :func:`mask_server_url`. A quote in it does not end it. Other text
    goes through :func:`mask_urls_in_text`."""
    if value is None or isinstance(value, bool | int | float | bytes | bytearray):
        return value
    text = value if isinstance(value, str) else str(value)
    if "://" not in text:
        return value
    if _ONE_URL.fullmatch(text):
        return mask_server_url(text)
    return mask_urls_in_text(text)


def _mask_record_args(record: logging.LogRecord) -> None:
    if isinstance(record.args, tuple):
        record.args = tuple(_masked_arg(a) for a in record.args)
    elif isinstance(record.args, Mapping):
        record.args = {k: _masked_arg(v) for k, v in record.args.items()}


class ServerUrlMaskFilter(logging.Filter):
    """A stdlib filter on the ``httpx`` logger: mask each URL in a record.

    It masks the message and each argument. It never raises, and it never
    drops a record. When a mask fails, the record keeps a fixed text and no
    argument, so no part of the URL leaves."""

    server_url_mask = True  # keeps a second install from adding a second filter

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            try:
                _mask_record_args(record)
                if isinstance(record.msg, str):
                    record.msg = mask_urls_in_text(record.msg)
            except Exception:
                record.msg, record.args = _MASK_FAILED, None
        except Exception:  # the filter never raises
            pass
        return True


class ServerUrlRootFilter(logging.Filter):
    """A stdlib filter on each root handler: mask each URL of each record.

    It masks each argument first, so a whole-URL argument keeps its quote
    rule. Then it masks the full message, the exception text and the stack
    text. It reads every record that reaches the handler, from any logger,
    so the cover does not hang on a logger name. A record with no ``://``
    stays as it is. It never raises, and it never drops a record."""

    server_url_root_mask = True  # keeps a second install from adding a second filter

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            try:
                self._mask(record)
            except Exception:
                record.msg, record.args = _MASK_FAILED, None
                record.exc_info, record.exc_text, record.stack_info = None, None, None
        except Exception:  # the filter never raises
            pass
        return True

    @staticmethod
    def _mask(record: logging.LogRecord) -> None:
        _mask_record_args(record)
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        if "://" in message:
            masked = mask_urls_in_text(message)
            if masked != message:
                record.msg, record.args = masked, None
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text and "://" in record.exc_text:
            record.exc_text = mask_urls_in_text(record.exc_text)
        if record.stack_info and "://" in record.stack_info:
            record.stack_info = mask_urls_in_text(record.stack_info)


def install_url_mask_filter(
    logger: logging.Logger | None = None, *, root_handlers: bool = True,
) -> None:
    """Put the URL mask filters in place. Idempotent.

    One :class:`ServerUrlMaskFilter` goes on the ``httpx`` logger. With
    *root_handlers*, one :class:`ServerUrlRootFilter` goes on each handler of
    *logger* (the default is the root logger), as ``install_box_token_filter``
    does. ``configure_logging`` asks for both. A handler added later does not
    get the filter, so call it again after you add one."""
    target = logging.getLogger("httpx")
    if not any(getattr(f, "server_url_mask", False) for f in target.filters):
        target.addFilter(ServerUrlMaskFilter())
    if not root_handlers:
        return
    root = logger or logging.getLogger()
    for handler in root.handlers:
        if not any(getattr(f, "server_url_root_mask", False) for f in handler.filters):
            handler.addFilter(ServerUrlRootFilter())
