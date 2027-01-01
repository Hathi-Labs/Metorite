"""One database call of the OAuth routes at a time (WS-55 EA-7a).

Spec ``project-docs/specs/external_agent_access.md`` §15, row EA-7a.
``/oauth/token``, ``/oauth/revoke`` and ``/foreman/enroll`` (SRV-2a) each run
their database part inside :func:`turn`. ``AGENT_OAUTH_LIMIT_ENABLED`` turns it on, together with
:mod:`agent_edge.oauth_limit`.

## The rules

1. **One at a time.** The whole database part of a handler holds the one turn,
   from its first read to its last write.
2. **After the count and the form.** A handler asks for the turn after
   ``oauth_limit.refusal``, after it read the form and after each check that
   needs no database.
3. **A queue with bounds.** At most :data:`WAITERS_MAX` requests wait, each at
   most :data:`WAIT_S` seconds. Past a bound the answer is :func:`busy`, before
   the request spends a code or a token. So the client can send it again.
4. **A share for each source.** One source holds at most :data:`SOURCE_SHARE`
   places, and one IPv6 site at most :data:`SITE_SHARE`. A place is a request
   that waits or runs. Each share is smaller than the queue. The source is
   ``oauth_limit.source_of``, the one of the count.
5. **A place always ends.** An exception and a cancel free the turn and the
   share too.
6. **It asks no store.** It does not depend on the count.
7. **One log line for a busy answer.** It holds the reason and a count, and
   nothing about the source or the client. Each reason logs at most once in
   :data:`LOG_EVERY_S` seconds. The count is the number of the lines of that
   reason that were left out since its last line.

One semaphore is the turn of the unit. Fence:
``tests/unit/test_agent_oauth_turn.py``.
"""
from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager

from acb_auth import agent_oauth
from acb_common import get_logger
from fastapi import Request
from fastapi.responses import JSONResponse

from agent_edge import oauth_limit

_log = get_logger("agent_edge.oauth_turn")

#: The most requests that wait for the turn.
WAITERS_MAX = 600

#: The longest wait of one request, in seconds. It stays under the setting
#: ``db_pool_timeout`` (10 s). The fence reads both numbers.
WAIT_S = 8.0

#: The most places of one source and of one IPv6 site (rule 4).
SOURCE_SHARE = 400
SITE_SHARE = 500

_turn = asyncio.Semaphore(1)
_waiting = 0

#: The places of each source and each site now, by hash. A place that ends goes
#: out, so the map holds live places only.
_places: dict[str, int] = {}

#: The reasons of :class:`Busy`, as the log line names them (rule 7).
QUEUE_FULL = "queue_full"
SOURCE_FULL = "source_share_full"
SITE_FULL = "site_share_full"
WAIT_ENDED = "wait_ended"

#: One log line for each reason in this many seconds.
LOG_EVERY_S = 1.0

#: The time of the last line of each reason, and the lines left out after it.
_lines: dict[str, tuple[float, int]] = {}


class Busy(Exception):
    """No place for the request, or its wait ended. Nothing was spent. The text
    is the reason."""


def _log_busy(reason: str) -> None:
    """Log one busy answer, or count it as left out (rule 7)."""
    now = time.monotonic()
    last, left_out = _lines.get(reason, (None, 0))
    if last is not None and now - last < LOG_EVERY_S:
        _lines[reason] = (last, left_out + 1)
        return
    _lines[reason] = (now, 0)
    _log.warning("agent_edge.oauth_turn_busy", reason=reason, left_out=left_out)


def busy() -> JSONResponse:
    """The answer for :class:`Busy`."""
    return JSONResponse(
        {"error": "temporarily_unavailable",
         "error_description": "The server is busy. Try again."},
        status_code=503,
        headers={"Retry-After": "1", "Cache-Control": "no-store"})


async def _wait_for_turn(turns: asyncio.Semaphore) -> None:
    global _waiting
    if turns.locked() and _waiting >= WAITERS_MAX:
        raise Busy(QUEUE_FULL)
    _waiting += 1
    try:
        await asyncio.wait_for(turns.acquire(), WAIT_S)
    except TimeoutError:
        raise Busy(WAIT_ENDED) from None
    finally:
        _waiting -= 1


@contextmanager
def _place(source: str, site: str | None) -> Iterator[None]:
    """Hold one place of *source* and of *site*, or raise :class:`Busy`."""
    if _places.get(source, 0) >= SOURCE_SHARE:
        raise Busy(SOURCE_FULL)
    if site is not None and _places.get(site, 0) >= SITE_SHARE:
        raise Busy(SITE_FULL)
    held = [source] if site is None else [source, site]
    for key in held:
        _places[key] = _places.get(key, 0) + 1
    try:
        yield
    finally:
        for key in held:
            _places[key] -= 1
            if not _places[key]:
                del _places[key]


@asynccontextmanager
async def turn(request: Request) -> AsyncIterator[None]:
    """Hold the one turn for the body, or raise :class:`Busy`."""
    if not agent_oauth.oauth_limit_enabled():
        yield
        return
    turns = _turn
    try:
        with _place(*oauth_limit.source_of(request)):
            await _wait_for_turn(turns)
            try:
                yield
            finally:
                turns.release()
    except Busy as exc:
        _log_busy(str(exc))
        raise
