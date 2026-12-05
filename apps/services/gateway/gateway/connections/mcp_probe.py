"""The words of a failed MCP Test (task 4625, ``integrations_console.md``).

The console Test of an MCP server runs ``mcp_tools.handshake``, a real MCP
``initialize`` and ``tools/list`` through the pinned client. This module turns
what failed into a short code. The console holds the sentence of each code
(``workbench/control_plane/src/app/integrations/lib/connections.ts``).

It reads the types of ``httpx`` faults. For a 400 only, it also looks for
``invalid_token`` in the answer. It builds no client and sends nothing. A code
holds no message of the server, no header and no URL.

Fence: ``tests/unit/test_integrations_mcp_handshake.py``.
"""

from __future__ import annotations

import httpx

from gateway import outbound_guard
from gateway.connections import mcp_tools

TIMEOUT = "timeout"
URL_REFUSED = "url_refused"
REDIRECT = "redirect"
CONNECT_FAILED = "connect_failed"
UNAUTHORIZED = "unauthorized"
SERVER_ERROR = "server_error"
TOO_LARGE = "too_large"
NOT_MCP = "not_mcp"

#: Every code that :func:`failure_code` gives. INT-WALK-2 (task 5187) stores
#: only these on the registry row, so a stored code is always one of them.
CODES = frozenset({
    TIMEOUT, URL_REFUSED, REDIRECT, CONNECT_FAILED, UNAUTHORIZED, SERVER_ERROR,
    TOO_LARGE, NOT_MCP,
})


def _bad_token(response: httpx.Response) -> bool:
    """True when a 400 names ``invalid_token`` (RFC 6750). GitHub answers a bad
    token so, and not with 401 (task 4721)."""
    if "invalid_token" in response.headers.get("www-authenticate", ""):
        return True
    try:
        return b"invalid_token" in response.content
    except httpx.ResponseNotRead:
        return False


def failure_code(exc: BaseException) -> str:
    """The code of a failed ``mcp_tools.handshake``."""
    found = mcp_tools.causes(exc)
    if any(isinstance(e, outbound_guard.AnswerTooLarge) for e in found):
        return TOO_LARGE
    for e in found:
        if isinstance(e, outbound_guard.OutboundRefused):
            if e.reason == "timeout":
                return TIMEOUT
            return REDIRECT if e.reason.startswith("redirect") else URL_REFUSED
    # A status is the most exact fact, also when the server answered first.
    for e in found:
        if isinstance(e, httpx.HTTPStatusError):
            status = e.response.status_code
            if status in (401, 403) or (status == 400 and _bad_token(e.response)):
                return UNAUTHORIZED
            return SERVER_ERROR if status >= 500 or status == 429 else NOT_MCP
    if isinstance(exc, mcp_tools.NotMcp):
        return NOT_MCP
    if any(isinstance(e, TimeoutError | httpx.TimeoutException) for e in found):
        return TIMEOUT
    if any(isinstance(e, httpx.ConnectError) for e in found):
        return CONNECT_FAILED
    return NOT_MCP


__all__ = ["CODES", "failure_code"]
