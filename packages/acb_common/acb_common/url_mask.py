"""The ONE display mask of a server URL (task 5154, INT-SEC-1a).

An MCP server URL can hold a key. A Zoho generated URL holds it in the path
(``https://<server>.zohomcp.<dc>/mcp/<key>/message``). Another server holds it
in the query, or as a user and a password before the host. The registry keeps
the full URL, because the run sends to it. Each reader that a person or a log
sees shows :func:`mask_server_url` of it.

The rules, in order:

1. **Zoho.** On a host ``*.zohomcp.<dc>``, the segment after ``/mcp/`` is the
   key when another segment follows it. The mask hides it, whatever its shape.
2. **Each path segment** that :func:`key_like` finds is masked.
3. **Each query value** is masked when it has :data:`HELD_MIN` characters or
   more (the rule of the MAF error scrub), or when its name holds a secret
   word. A part with no ``=`` is a value with no name. The name stays.
4. **The user info** (a user and a password) is dropped.
5. **The fragment** follows the query rule.

A URL with no key comes out unchanged, so each catalog URL of
``connector_list.json`` shows as it is. A URL that does not parse shows
:data:`MASK` only. The mask never raises.

:func:`key_like` is the ONE rule of a key-like URL part. The MAF error scrub
(``orchestrator._maf_mcp``) reads it, so the scrub and the display agree.

:class:`ServerUrlMaskFilter` masks each URL of a record of the ``httpx``
logger, because httpx logs each request URL at INFO.
:func:`install_url_mask_filter` puts it there once. ``configure_logging`` and
``gateway.outbound_guard`` (the client of each MCP call) call it. ``httpcore``
logs only the host and the port, at DEBUG, so it needs no filter.

The module imports the standard library only, so each service can import it.
Fences: ``tests/unit/test_mcp_url_mask.py`` and
``tests/unit/test_mcp_url_masked_r8.py`` (R8).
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
    "install_url_mask_filter",
    "key_like",
    "mask_server_url",
    "mask_urls_in_text",
]

#: The mask of a hidden URL part. The MAF error scrub uses the same mask.
MASK = "***"
#: The shortest URL part or query value that is held as a key. A shorter part
#: is a word such as ``mcp`` or ``v1``.
HELD_MIN = 8
#: A word in the name of a query value that makes the value a secret.
_SECRET_NAME_WORDS = ("key", "token", "secret", "pass", "auth", "sig", "credential",
                      "session", "code")
_ZOHO_HOST = re.compile(r"(?:^|\.)zohomcp\.[a-z]{2,}(?:\.[a-z]{2,})?$")
_URL_IN_TEXT = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s\"'<>]+")
#: A mark of a sentence at the end of a URL in a text. It is not a part of it.
_TRAILING_MARKS = ".,;:!?)]}"
#: The text of a record when its mask fails. It holds no part of the record.
_MASK_FAILED = "httpx log line hidden: the URL mask failed"


def key_like(part: str) -> bool:
    """True for a URL part that can be a key: long, or letters with digits."""
    return len(part) >= 16 or (
        len(part) >= HELD_MIN and any(c.isdigit() for c in part)
        and any(c.isalpha() for c in part))


def _secret_name(name: str) -> bool:
    lowered = unquote(name).lower()
    return any(word in lowered for word in _SECRET_NAME_WORDS)


def _masked_pairs(text: str) -> str:
    """A query or a fragment with each secret value masked (rule 3)."""
    parts = []
    for piece in text.split("&"):
        name, sep, value = piece.partition("=")
        if not sep:
            name, value = "", piece
        if value and (len(unquote(value)) >= HELD_MIN or _secret_name(name)):
            value = MASK
        parts.append(f"{name}={value}" if sep else value)
    return "&".join(parts)


def _masked_path(path: str, *, zoho: bool) -> str:
    segments = path.split("/")
    out = [MASK if seg and key_like(unquote(seg)) else seg for seg in segments]
    # Rule 1: ``/mcp/<key>/<more>`` on a Zoho host.
    if zoho and len(segments) >= 4 and segments[1] == "mcp" and segments[2]:
        out[2] = MASK
    return "/".join(out)


def mask_server_url(url: Any) -> str:
    """*url* safe to show to a person or a log. See the module rules."""
    if url is None:
        return ""
    try:
        text = url if isinstance(url, str) else str(url)
        if not text:
            return ""
        parts = urlsplit(text)
        host = (parts.hostname or "").lower()
        netloc = parts.netloc.rpartition("@")[2]
        path = _masked_path(parts.path, zoho=bool(_ZOHO_HOST.search(host)))
        query = _masked_pairs(parts.query) if parts.query else parts.query
        fragment = _masked_pairs(parts.fragment) if parts.fragment else parts.fragment
        if (netloc, path, query, fragment) == (
                parts.netloc, parts.path, parts.query, parts.fragment):
            return text
        return urlunsplit((parts.scheme, netloc, path, query, fragment))
    except Exception:  # a URL that does not parse shows nothing of itself
        return MASK


def mask_urls_in_text(text: str) -> str:
    """*text* with each URL in it masked by :func:`mask_server_url`."""
    if "://" not in text:
        return text
    return _URL_IN_TEXT.sub(_masked_match, text)


def _masked_match(match: re.Match[str]) -> str:
    """One URL of a text, masked. A stop mark at its end stays outside it."""
    found = match.group(0)
    url = found.rstrip(_TRAILING_MARKS)
    return mask_server_url(url) + found[len(url):]


def _masked_arg(value: Any) -> Any:
    """One argument of a log record, masked. A number stays a number."""
    if value is None or isinstance(value, bool | int | float | bytes | bytearray):
        return value
    text = value if isinstance(value, str) else str(value)
    if "://" not in text:
        return value
    return mask_urls_in_text(text)


class ServerUrlMaskFilter(logging.Filter):
    """A stdlib filter: mask each URL in a record (task 5154).

    It masks the message and each argument. It never raises. When a mask
    fails, the record keeps a fixed text and no argument, so no part of the
    URL leaves."""

    server_url_mask = True  # keeps a second install from adding a second filter

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            try:
                if isinstance(record.args, tuple):
                    record.args = tuple(_masked_arg(a) for a in record.args)
                elif isinstance(record.args, Mapping):
                    record.args = {k: _masked_arg(v) for k, v in record.args.items()}
                if isinstance(record.msg, str):
                    record.msg = mask_urls_in_text(record.msg)
            except Exception:
                record.msg, record.args = _MASK_FAILED, None
        except Exception:  # the filter never raises
            pass
        return True


def install_url_mask_filter() -> None:
    """Put one :class:`ServerUrlMaskFilter` on the ``httpx`` logger. Idempotent.

    A logger filter reads each record that the logger itself makes. httpx
    makes its request line on the logger ``httpx``."""
    target = logging.getLogger("httpx")
    if not any(getattr(f, "server_url_mask", False) for f in target.filters):
        target.addFilter(ServerUrlMaskFilter())
