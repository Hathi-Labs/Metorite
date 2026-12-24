"""The BC map over ``base.guarded`` (BC-D8, §3.8.15.2 "The errors").

Each BC reader error becomes its result code and one plain sentence for the
member. The log keeps the code and the detail, which names only a status or
a path, never a header, a query or a body.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlsplit

from mcp.types import CallToolResult

from tally_bridge.bc.reader import (
    BcAuth,
    BcBusy,
    BcDown,
    BcError,
    BcForbidden,
    BcNotFound,
    BcPageMissing,
    BcServiceOff,
    BcTimeout,
    BcTls,
)
from tally_bridge.tools.base import ErrorMap
from tally_bridge.tools.base import guarded as base_guarded

log = logging.getLogger("tally_bridge.bc.tools")

#: The OData V4 page of each default service name (§3.8.15.5).
PAGES = {"CustomerLedgerEntries": "25", "VendorLedgerEntries": "29"}

UNREADABLE = "Business Central sent an answer that the program cannot read."


def bc_errors(settings: Any, tool: str) -> ErrorMap:
    """The error map of one BC call. A subclass comes before its base class."""

    def said(code: str, sentence: str) -> Callable[[BaseException], tuple[str, str]]:
        def say(exc: BaseException) -> tuple[str, str]:
            log.warning("bc tool %s: %s, %s", tool, code, getattr(exc, "detail", "") or code)
            return code, sentence

        return say

    def down(exc: BaseException) -> tuple[str, str]:
        server = getattr(exc, "server", "") or urlsplit(settings.bc_url).hostname or "the server"
        log.warning("bc tool %s: bc_down, %s", tool, getattr(exc, "detail", ""))
        return (
            "bc_down",
            f"Business Central does not answer at {server}. "
            "Check that the Business Central server runs.",
        )

    def page_missing(exc: BaseException) -> tuple[str, str]:
        service = getattr(exc, "service", "") or ""
        log.warning("bc tool %s: bc_page_missing, %s", tool, service)
        return (
            "bc_page_missing",
            f"The page {PAGES.get(service, service)} is not published as a web service "
            "in Business Central. Its admin publishes it.",
        )

    timeout = said(
        "bc_timeout",
        f"Business Central did not answer in {settings.call_deadline_s:g} seconds. "
        "Try again in a minute.",
    )
    return {
        BcDown: down,
        (BcTimeout, TimeoutError): timeout,
        BcBusy: said("bc_busy", "Business Central is busy. Try again in a minute."),
        BcAuth: said(
            "bc_auth",
            "Business Central refused the sign-in. "
            "An admin checks the user and the key in the program setup.",
        ),
        BcForbidden: said(
            "bc_forbidden",
            "The Business Central user of the program has no permission to read this.",
        ),
        BcServiceOff: said(
            "bc_service_off",
            "The API or the OData services are off on the Business Central server. "
            "Its admin turns them on.",
        ),
        BcPageMissing: page_missing,
        BcNotFound: said(
            "bc_not_found",
            "Business Central has no such page. "
            "Check the server instance name in the program setup.",
        ),
        BcTls: said(
            "bc_tls",
            "The certificate of the Business Central server is not trusted. "
            "An admin checks it in the program setup.",
        ),
        # BcUnreadable, and any other BC error: the reader names no better code.
        BcError: said("bc_unreadable", UNREADABLE),
    }


async def guarded(
    settings: Any, tool: str, work: Callable[[], Awaitable[dict[str, Any]]]
) -> CallToolResult:
    """Run one BC call through ``base.guarded`` with the BC map."""
    return await base_guarded(settings, tool, work, bc_errors(settings, tool))
