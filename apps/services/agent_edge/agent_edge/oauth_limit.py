"""The request counts of ``/oauth/token`` and ``/oauth/revoke`` (WS-55 EA-7a).

Spec ``project-docs/specs/external_agent_access.md`` §15, row EA-7a. The count
is ``acb_common.door_limiter``, the one shared limiter. The setting and the
numbers are in ``acb_auth.agent_oauth``. This module joins them to a request
and nothing else. ``AGENT_OAUTH_LIMIT_ENABLED`` turns it on.

## The rules

1. **The count comes first.** Each handler calls :func:`refusal` before it
   reads the body and before any database read. So a refused refresh never
   spends its token, and the client can send the same token again.
2. **A source counts for each route.** ``token`` and ``revoke`` have a count
   each, with the same numbers. So a full count of one route does not touch the
   other. An IPv6 source counts by its /64, and also by its /48, the network of
   one site. Sources of one IPv6 site share the site window.
3. **The count of all sources is for the operator.** Past its number, the edge
   logs one line.
4. **A refused request takes no room.** ``door_limiter.give_back_public`` takes
   it out again. So ``Retry-After`` is at most 60 seconds, unless the requests
   that passed did fill the hour. The give-back runs in a task of its own, so
   the time limit of the count never ends it, and the request does not wait
   for it.
5. **The memo.** :data:`_refused` keeps the end of each refusal, and a source in
   it gets its 429 with no call to Redis. The memo gets the answer at once,
   before the give-back. It is a memo of the answer of the shared counter, and
   it is not a second counter: it counts nothing, and only that answer writes
   it. The edge is one process. With more processes, each one asks the shared
   counter once more for each refusal.
6. **Few connections.** :data:`_slots` lets :data:`REDIS_AT_ONCE` counts run at
   the same time, and a give-back keeps the place of its count. The count uses a
   few connections.
7. **The source is ``request.client.host``.** Caddy proxies on loopback, and
   uvicorn takes the client from ``X-Forwarded-For`` for a loopback peer only.
   It takes the last address of that header that is not a trusted proxy. No
   other header counts. A request with no client address counts in the one fixed
   bucket :data:`NO_ADDRESS`.
8. **One answer.** Past a limit, each request gets the same 429 with
   ``Retry-After``. The answer never depends on the body, so it is the same for
   a known and an unknown client, token or source.
9. **A fault of the store does not stop a sign-in.**
10. **No address, token, code or hash goes into a log line.** A line names the
    event and the class of the fault. Each event logs at most once in
    :data:`LOG_EVERY_S` seconds for each process.

Fences: ``tests/unit/test_agent_oauth_limit.py``,
``tests/unit/test_agent_edge_client_address_gcp.py`` and the real Redis cases
of ``tests/unit/test_public_door_r8.py``.
"""
from __future__ import annotations

import asyncio
import contextlib
import math
import time

from acb_auth import agent_oauth
from acb_common import door_limiter, get_logger
from acb_common.door_limiter import Count, Window
from fastapi import Request
from fastapi.responses import JSONResponse

_log = get_logger("agent_edge.oauth_limit")

#: The door id of the keys. The keys are
#: ``cc:<public scope>:door-rl:agent-oauth:<route>:<window>:<bucket>:<hash>``.
DOOR_ID = "agent-oauth"

#: The two routes (rule 2).
TOKEN = "token"
REVOKE = "revoke"

SOURCE_WINDOWS: tuple[Window, ...] = (
    Window("minute", 60, agent_oauth.OAUTH_LIMIT_SOURCE_PER_MINUTE),
    Window("hour", 3_600, agent_oauth.OAUTH_LIMIT_SOURCE_PER_HOUR),
)
SITE_WINDOWS: tuple[Window, ...] = (
    Window("minute", 60, agent_oauth.OAUTH_LIMIT_SITE_PER_MINUTE),
)
#: The count for the operator (rule 3).
ALL_WINDOWS: tuple[Window, ...] = (
    Window("minute", 60, agent_oauth.OAUTH_ALARM_ALL_PER_MINUTE),
)

#: The bucket of a request with no client address (rule 7).
NO_ADDRESS = "no-address"

#: The longest time that the count may take.
COUNT_TIMEOUT_S = 0.25

#: The counts that run at the same time (rule 6).
REDIS_AT_ONCE = 4
_slots = asyncio.Semaphore(REDIS_AT_ONCE)

#: The longest time that a give-back may take, and the live ones (rule 4). The
#: loop keeps only a weak reference to a task, so the set holds each one.
GIVE_BACK_TIMEOUT_S = 1.0
_give_backs: set[asyncio.Task[None]] = set()

#: The most entries of the memo. The oldest goes out first.
MEMO_MAX = 10_000

#: The memo (rule 5): the action and the hash of a count, to the monotonic time
#: when its refusal ends.
_refused: dict[tuple[str, str], float] = {}

#: One log line for each event in this many seconds (rule 10).
LOG_EVERY_S = 60.0

#: The monotonic time of the last line of each event, for this process.
_last_line: dict[str, float] = {}


def _due(event: str) -> bool:
    """True when *event* may log now. It then notes the time."""
    now = time.monotonic()
    last = _last_line.get(event)
    if last is not None and now - last < LOG_EVERY_S:
        return False
    _last_line[event] = now
    return True


def _remember(count: Count, seconds: int,
              memo: dict[tuple[str, str], float] | None = None) -> None:
    """Note that the shared counter refuses *count* for *seconds* (rule 5).

    *memo* is the memo of another door (``door_count``). The default is the one
    of the OAuth routes."""
    memo = _refused if memo is None else memo
    key = (count.action, count.addr)
    memo.pop(key, None)  # a new entry goes to the end of the order
    while len(memo) >= MEMO_MAX:
        del memo[next(iter(memo))]
    memo[key] = time.monotonic() + seconds


def _remembered(counts: tuple[Count, ...],
                memo: dict[tuple[str, str], float] | None = None) -> int:
    """The seconds that *memo* still refuses one of *counts*, else 0."""
    memo = _refused if memo is None else memo
    now = time.monotonic()
    wait = 0
    for count in counts:
        until = memo.get((count.action, count.addr))
        if until is None:
            continue
        if until <= now:
            memo.pop((count.action, count.addr), None)
            continue
        # The small step keeps a whole number whole after the float sum.
        wait = max(wait, math.ceil(until - now - 1e-6), 1)
    return wait


def source_of(request: Request, door_id: str | None = None) -> tuple[str, str | None]:
    """The hash of the source of *request*, and the hash of its IPv6 site or
    ``None`` (rules 2 and 7). ``oauth_turn`` uses the same two.
    ``door_count`` passes its own *door_id*, so the hashes differ."""
    door = DOOR_ID if door_id is None else door_id
    address = (request.client.host if request.client else "") or NO_ADDRESS
    site = door_limiter.normalize_site(address)
    return (door_limiter.address_hash(door, address),
            None if site is None else door_limiter.address_hash(door, site))


def _counts_of(route: str, source: str, site: str | None) -> tuple[Count, ...]:
    """The counts of one source on one route (rule 2)."""
    counts = (Count(route, source, SOURCE_WINDOWS),)
    if site is None:
        return counts
    return (*counts, Count(f"{route}-site", site, SITE_WINDOWS))


async def _give_back(counts: tuple[Count, ...], at: float) -> None:
    """Take a refused request out of its windows again (rule 4). A fault here
    changes no answer."""
    with contextlib.suppress(Exception):
        async with asyncio.timeout(GIVE_BACK_TIMEOUT_S):
            await door_limiter.give_back_public(DOOR_ID, counts, at=at)


def _start_give_back(counts: tuple[Count, ...], at: float) -> None:
    """Run :func:`_give_back` apart. It takes the place of the count in
    :data:`_slots` over, and frees it at its end."""
    task = asyncio.create_task(_give_back(counts, at))
    _give_backs.add(task)
    slots = _slots

    def _end(done: asyncio.Task[None]) -> None:
        _give_backs.discard(done)
        slots.release()

    task.add_done_callback(_end)


async def _seconds_to_wait(counts: tuple[Count, ...]) -> int:
    """Count one request. 0 when it may pass, else the seconds to wait."""
    slots = _slots
    await slots.acquire()
    mine = True
    try:
        # A request before this one may have learned the answer.
        wait = _remembered(counts)
        if wait:
            return wait
        at = door_limiter.now()
        verdicts = await door_limiter.take_public(DOOR_ID, counts, now=at)
        wait = max(v.retry_after for v in verdicts)
        if wait:
            # No await from the answer to the return, so nothing can lose it.
            for count, verdict in zip(counts, verdicts, strict=True):
                if not verdict.allowed:
                    _remember(count, verdict.retry_after)
            _start_give_back(counts, at)
            mine = False
            return wait
        (alarm,) = await door_limiter.take_public(
            DOOR_ID, (Count("all", "all", ALL_WINDOWS),), now=at)
    finally:
        if mine:
            slots.release()
    if not alarm.allowed and _due("alarm"):
        _log.error("agent_edge.oauth_limit_alarm", number=ALL_WINDOWS[0].limit)
    return 0


def _too_many(wait: int) -> JSONResponse:
    return JSONResponse(
        {"error": "too_many_requests",
         "error_description": "Too many requests. Try again after the time in Retry-After."},
        status_code=429,
        headers={"Retry-After": str(wait), "Cache-Control": "no-store"})


async def refusal(request: Request, route: str) -> JSONResponse | None:
    """The 429 for *request*, or ``None`` when it may go on.

    *route* is :data:`TOKEN` or :data:`REVOKE`. It reads the client address
    only, never the body or a header."""
    if not agent_oauth.oauth_limit_enabled():
        return None
    counts = _counts_of(route, *source_of(request))
    wait = _remembered(counts)
    if not wait:
        try:
            wait = await asyncio.wait_for(_seconds_to_wait(counts), COUNT_TIMEOUT_S)
        except Exception as exc:  # rule 9
            if _due("fault"):
                # The text of LimiterUnavailable is the class name of the Redis error.
                known = isinstance(exc, door_limiter.LimiterUnavailable)
                _log.warning("agent_edge.oauth_limit_unavailable",
                             error=str(exc) if known else type(exc).__name__)
            # A request that waited here may have an answer in the memo now.
            wait = _remembered(counts)
    return _too_many(wait) if wait else None
