"""The words of a failed MCP Test (task 4625, ``integrations_console.md``).

The console Test of an MCP server runs ``mcp_tools.handshake``, a real MCP
``initialize`` and ``tools/list`` through the pinned client. This module turns
what failed into a short code. The console holds the sentence of each code
(``workbench/control_plane/src/app/integrations/lib/connections.ts``).

It reads the types of ``httpx`` faults only. It builds no client and sends
nothing. A code holds no message of the server, no header and no URL.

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
            if status in (401, 403):
                return UNAUTHORIZED
            return SERVER_ERROR if status >= 500 or status == 429 else NOT_MCP
    if isinstance(exc, mcp_tools.NotMcp):
        return NOT_MCP
    if any(isinstance(e, TimeoutError | httpx.TimeoutException) for e in found):
        return TIMEOUT
    if any(isinstance(e, httpx.ConnectError) for e in found):
        return CONNECT_FAILED
    return NOT_MCP


__all__ = ["failure_code"]
