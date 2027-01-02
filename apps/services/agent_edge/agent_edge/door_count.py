"""The request counts of ``/mcp``, of the machines and of the connectors.

Spec ``project-docs/specs/external_agent_access.md`` §15, rows EA-7b to EA-7d
(WS-MCP). The machine routes are the three that ``foreman_door._caller`` serves.
The link routes are the three of ``connector_link``, and the pairing routes are
the start and the poll of ``connector_pairing``.
The count is ``acb_common.door_limiter``, the one shared limiter. The setting and
the numbers are in ``acb_auth.agent_oauth``. The memo, the log rule and the source
rule are the ones of ``agent_edge.oauth_limit``, so this module adds no second
copy of them. ``AGENT_DOOR_LIMIT_ENABLED`` turns it on. While it is off, no
function here calls Redis or keeps a value.

## The rules

1. **The count comes before the lookup.** ``mcp._caller_of`` calls
   :func:`enter_mcp` before ``bearer.authenticate``, and only for a request
   whose token gets a lookup. ``foreman_door._caller``, the one token check of
   the machine routes, calls :func:`enter_machine` in the same place. One
   request takes one count, also when it makes a second lookup.
   ``connector_pairing.poll`` calls :func:`poll_refused` as its first act after
   the flag. ``connector_link`` calls :func:`enter_link` before the first lookup
   of a request, so a held poll counts once. ``connector_pairing.start`` calls
   :func:`start_wait` right before its first act in the database.
2. **Five counts.** ``/mcp`` and ``/mcp/readonly`` share one count, the machine
   routes share one, the link routes share one, and the start and the poll of a
   pairing have one each. So a full count of ``/mcp`` does not stop a machine.
   The machine routes use the slots of ``/mcp``, and the link routes and the
   start use the slots of the poll. Add no slot: the edge shares one Redis pool. None shares a count, a memo or a slot with
   the OAuth routes.
3. **A live token takes no room.** An agent sends many calls in normal work, and
   hosted agents of many customers share a few addresses. So
   :meth:`Entry.passed` takes the request out of the count again. A token that
   the check refused stays in the count.
4. **The memo of live tokens.** :data:`_live` holds the hash of each token that
   passed the whole check in the last :data:`LIVE_FOR_S` seconds. A request with
   such a token takes no count, and a full count of its address does not stop
   it. :func:`remember_issued` puts a token in when the edge issues it, so a
   client keeps its place after each refresh. The memo grants nothing:
   ``bearer.authenticate`` still decides each request. ``/mcp`` and the machine
   routes read the same tokens, so they share the memo. A 401 takes the token
   out. A lookup that gave no answer on the token keeps it, at a 503 and at a 401.
   After a 401 ``revoked``, a machine gets a place of its own
   (:meth:`Entry.revoked`): its next :data:`PLACE_USES` requests take no count,
   for :data:`PLACE_FOR_S` at most. A Foreman acts on two such answers in a row.
   A request on a place gives no new place, so a dead token meets the count again.
   The link credentials are of another store, so they have a memo of their own.
   The pairing poll notes one when it hands it out. A revoke and each lookup that
   finds none take it out (:func:`forget_link`).
5. **An outage.** :meth:`Entry.failed` gives the hour back and keeps the minute.
   A client tries again some seconds after a 503, and an outage must not fill
   the hour of an honest address.
   The machine routes have no hour: each minute has room again (the numbers of
   ``acb_auth.agent_oauth`` say why).
6. **Only a known count goes back.** When the counter did not answer in time, it
   is unknown if the request counts. Then nothing goes back.
7. **The count of all sources is for the operator.** Past its number, the edge
   logs one line and refuses nothing.
8. **The answers.** ``mcp.py`` answers 429 with ``Retry-After``, never a 401,
   because a client drops a good token at a 401. A machine route answers 429
   ``rate_limited`` with ``Retry-After``. It never answers 400, 401, 403, 404 or
   503 for a count, because a Foreman reads each of them as another fact. The
   poll answers 400 ``slow_down``, because the program on the customer's machine
   stops at any status but 200 and 400. A link poll, a reply and a start answer
   429 ``rate_limited``, and never the 401 that deletes a credential. ⚠️ A link
   revoke answers **403** ``too_many_requests``: an installed program reads only
   a 401 or a 403 as "the revoke did not happen".
9. **A fault of the counter lets the request pass**, in :data:`COUNT_TIMEOUT_S`
   seconds at most.
10. **No address, token, code or hash goes into a log line.**

Fences: ``tests/unit/test_agent_door_count.py``,
``tests/unit/test_agent_door_count_machines.py``,
``tests/unit/test_agent_door_count_links.py`` and the real Redis case of
``tests/unit/test_public_door_r8.py``.
"""
from __future__ import annotations

import asyncio
import contextlib
import time
from dataclasses import dataclass, field

from acb_auth import agent_oauth, agent_tokens
from acb_common import door_limiter, get_logger
from acb_common.door_limiter import Count, Window
from fastapi import Request

from agent_edge import oauth_limit

_log = get_logger("agent_edge.door_count")

#: The door id of the keys.
DOOR_ID = "agent-door"

SOURCE_WINDOWS: tuple[Window, ...] = (
    Window("minute", 60, agent_oauth.DOOR_LIMIT_SOURCE_PER_MINUTE),
    Window("hour", 3_600, agent_oauth.DOOR_LIMIT_SOURCE_PER_HOUR),
)
SITE_WINDOWS: tuple[Window, ...] = (
    Window("minute", 60, agent_oauth.DOOR_LIMIT_SITE_PER_MINUTE),
)
MACHINE_WINDOWS: tuple[Window, ...] = (
    Window("minute", 60, agent_oauth.DOOR_LIMIT_MACHINE_PER_MINUTE),
)
MACHINE_SITE_WINDOWS: tuple[Window, ...] = (
    Window("minute", 60, agent_oauth.DOOR_LIMIT_MACHINE_SITE_PER_MINUTE),
)
LINK_WINDOWS: tuple[Window, ...] = (
    Window("minute", 60, agent_oauth.DOOR_LIMIT_LINK_PER_MINUTE),
)
LINK_SITE_WINDOWS: tuple[Window, ...] = (
    Window("minute", 60, agent_oauth.DOOR_LIMIT_LINK_SITE_PER_MINUTE),
)
START_WINDOWS: tuple[Window, ...] = (
    Window("minute", 60, agent_oauth.DOOR_LIMIT_START_PER_MINUTE),
    Window("hour", 3_600, agent_oauth.DOOR_LIMIT_START_PER_HOUR),
)
START_SITE_WINDOWS: tuple[Window, ...] = (
    Window("minute", 60, agent_oauth.DOOR_LIMIT_START_SITE_PER_MINUTE),
)
#: The count for the operator (rule 7).
ALL_WINDOWS: tuple[Window, ...] = (
    Window("minute", 60, agent_oauth.DOOR_ALARM_ALL_PER_MINUTE),
)

#: The longest time that a count may take, and that a give-back may take.
COUNT_TIMEOUT_S = 0.25
GIVE_BACK_TIMEOUT_S = 1.0


@dataclass
class _Door:
    """One count: its action, its slots and its own memo of refusals. A door can
    also have numbers of its own, the places of rule 4, and a memo of live
    credentials of its own. With ``live`` None, it uses :data:`_live`."""

    action: str
    slots: asyncio.Semaphore
    refused: dict[tuple[str, str], float] = field(default_factory=dict)
    source: tuple[Window, ...] | None = None
    site: tuple[Window, ...] | None = None
    #: The hash of a token, to the end of its place and the uses that are left.
    places: dict[str, tuple[float, int]] = field(default_factory=dict)
    live: dict[str, float] | None = None


#: The Redis calls that run at the same time. With the slots of
#: ``oauth_limit`` they stay under the connections of the shared pool.
MCP_AT_ONCE = 4
POLL_AT_ONCE = 2
_mcp = _Door("mcp", asyncio.Semaphore(MCP_AT_ONCE))
_poll = _Door("pair-poll", asyncio.Semaphore(POLL_AT_ONCE))
#: The machine routes (EA-7c): their own count, and the slots of ``/mcp``.
_machine = _Door("machine", _mcp.slots, source=MACHINE_WINDOWS,
                 site=MACHINE_SITE_WINDOWS)
#: The connectors (EA-7d): their own counts, and the slots of the pairing poll.
_link = _Door("link", _poll.slots, source=LINK_WINDOWS, site=LINK_SITE_WINDOWS,
              live={})
_start = _Door("pair-start", _poll.slots, source=START_WINDOWS,
               site=START_SITE_WINDOWS)

#: The memo of live tokens (rule 4): the hash of a token, to the monotonic time
#: when its entry ends. The oldest goes out first.
LIVE_MAX = 10_000
LIVE_FOR_S = 3_600.0
#: The place of a machine after a ``revoked`` answer (rule 4).
PLACE_FOR_S = 600.0
PLACE_USES = 5
_live: dict[str, float] = {}

#: The live give-backs. The loop keeps only a weak reference to a task.
_give_backs: set[asyncio.Task[None]] = set()


async def _give_back(door: _Door, counts: tuple[Count, ...], at: float) -> None:
    """Take a request out of *counts* again. A fault here changes no answer."""
    with contextlib.suppress(Exception):
        async with asyncio.timeout(GIVE_BACK_TIMEOUT_S), door.slots:
            await door_limiter.give_back_public(DOOR_ID, counts, at=at)


def _start_give_back(door: _Door, counts: tuple[Count, ...], at: float) -> None:
    """Run :func:`_give_back` apart, so no request waits for it."""
    task = asyncio.create_task(_give_back(door, counts, at))
    _give_backs.add(task)
    task.add_done_callback(_give_backs.discard)


def _counts_of(door: _Door, request: Request) -> tuple[Count, ...]:
    """The counts that can refuse *request*: its source, and its IPv6 site."""
    source, site = oauth_limit.source_of(request, DOOR_ID)
    counts = (Count(door.action, source, door.source or SOURCE_WINDOWS),)
    if site is None:
        return counts
    return (*counts, Count(f"{door.action}-site", site, door.site or SITE_WINDOWS))


async def _take(door: _Door, counts: tuple[Count, ...]) -> tuple[int, float]:
    """Count one request: the seconds to wait, or 0, and the time of the count."""
    async with door.slots:
        # A request before this one may have learned the answer.
        wait = oauth_limit._remembered(counts, door.refused)
        if wait:
            return wait, 0.0
        at = door_limiter.now()
        every = (*counts, Count(f"{door.action}-all", "all", ALL_WINDOWS))
        *verdicts, alarm = await door_limiter.take_public(DOOR_ID, every, now=at)
        # No await from here to the return, so nothing can lose the answer.
        if not alarm.allowed and oauth_limit._due(f"{door.action}-alarm"):
            _log.error("agent_edge.door_count_alarm", door=door.action,
                       number=ALL_WINDOWS[0].limit)
        wait = max(v.retry_after for v in verdicts)
        if wait:
            for count, verdict in zip(counts, verdicts, strict=True):
                if not verdict.allowed:
                    oauth_limit._remember(count, verdict.retry_after, door.refused)
            _start_give_back(door, every, at)
        return wait, at


@dataclass(frozen=True)
class _Taken:
    """A request in the count. ``counts`` is empty when no count is known."""

    wait: int = 0
    counts: tuple[Count, ...] = ()
    at: float = 0.0


async def _enter(door: _Door, request: Request) -> _Taken:
    """Count *request* at *door*. ``wait`` is 0 when it may go on."""
    counts = _counts_of(door, request)
    wait = oauth_limit._remembered(counts, door.refused)
    if wait:
        return _Taken(wait)
    try:
        wait, at = await asyncio.wait_for(_take(door, counts), COUNT_TIMEOUT_S)
    except Exception as exc:  # rule 9
        if oauth_limit._due(f"{door.action}-fault"):
            # The text of LimiterUnavailable is the class name of the Redis error.
            known = isinstance(exc, door_limiter.LimiterUnavailable)
            _log.warning("agent_edge.door_count_unavailable", door=door.action,
                         error=str(exc) if known else type(exc).__name__)
        # A request that waited here may have an answer in the memo now.
        return _Taken(oauth_limit._remembered(counts, door.refused))
    if wait:
        return _Taken(wait)
    return _Taken(0, (*counts, Count(f"{door.action}-all", "all", ALL_WINDOWS)), at)


def _memo(door: _Door) -> dict[str, float]:
    """The memo of live credentials that *door* uses (rule 4)."""
    return _live if door.live is None else door.live


def _note_live(token_hash: str, door: _Door | None = None) -> None:
    """Put a token in the memo, or move it to the end of the order."""
    memo = _live if door is None else _memo(door)
    memo.pop(token_hash, None)
    while len(memo) >= LIVE_MAX:
        del memo[next(iter(memo))]
    memo[token_hash] = time.monotonic() + LIVE_FOR_S


def _take_place(door: _Door, token_hash: str) -> bool:
    """Use the place of a token once (rule 4). False when it has none."""
    until, left = door.places.pop(token_hash, (0.0, 0))
    if until <= time.monotonic():
        return False
    if left > 1:
        door.places[token_hash] = (until, left - 1)
    return True


def remember_issued(token: str) -> None:
    """Note an access token that the edge issues now (rule 4)."""
    if agent_oauth.door_limit_enabled():
        _note_live(agent_tokens.hash_token(token))


def remember_link(credential: str) -> None:
    """Note a link credential that a pairing poll hands out now (rule 4)."""
    if agent_oauth.door_limit_enabled():
        _note_live(agent_tokens.hash_token(credential), _link)


def forget_link(credential: str) -> None:
    """Take a link credential that is not live out of the memo (rule 4)."""
    if agent_oauth.door_limit_enabled():
        _memo(_link).pop(agent_tokens.hash_token(credential), None)


def _is_live(token_hash: str, door: _Door | None = None) -> bool:
    memo = _live if door is None else _memo(door)
    until = memo.get(token_hash)
    if until is None:
        return False
    if until <= time.monotonic():
        del memo[token_hash]
        return False
    return True


@dataclass(frozen=True)
class Entry:
    """One request between its count and the end of its token check.

    ``wait`` is the seconds of ``Retry-After``, or 0 when the check may run.
    The caller then ends the entry with :meth:`passed`, :meth:`failed` or
    :meth:`revoked`. ``door`` is the door that counted it.
    """

    wait: int = 0
    token_hash: str | None = None
    counts: tuple[Count, ...] = ()
    at: float = 0.0
    door: _Door = field(default_factory=lambda: _mcp)
    placed: bool = False

    def passed(self) -> None:
        """The token is live (rules 3 and 4)."""
        if self.token_hash is None:
            return
        _note_live(self.token_hash, self.door)
        if self.counts:
            _start_give_back(self.door, self.counts, self.at)

    def failed(self, *, status: int, outage: bool) -> None:
        """The check refused the token with *status*. *outage* is true when the
        store gave no answer on the token (rules 4 and 5)."""
        if self.token_hash is None:
            return
        if status == 401 and not outage:
            _memo(self.door).pop(self.token_hash, None)
        if outage and self.counts:
            hours = tuple(
                Count(c.action, c.addr, tuple(w for w in c.windows if w.seconds > 60))
                for c in self.counts if any(w.seconds > 60 for w in c.windows))
            if hours:
                _start_give_back(self.door, hours, self.at)

    def revoked(self) -> None:
        """A person ended the connection of the token (rule 4). It is not live,
        and its next requests get a place. A request on a place gives none."""
        if self.token_hash is None:
            return
        _memo(self.door).pop(self.token_hash, None)
        if self.placed:
            return
        places = self.door.places
        while len(places) >= LIVE_MAX:
            del places[next(iter(places))]
        places[self.token_hash] = (time.monotonic() + PLACE_FOR_S, PLACE_USES)


async def _enter_with(door: _Door, request: Request, token: str) -> Entry:
    """Count *request* at *door*, or let a live *token* skip the count."""
    if not agent_oauth.door_limit_enabled():
        return Entry()
    token_hash = agent_tokens.hash_token(token)
    if _is_live(token_hash, door):
        return Entry(token_hash=token_hash, door=door)
    if _take_place(door, token_hash):
        return Entry(token_hash=token_hash, door=door, placed=True)
    taken = await _enter(door, request)
    return Entry(taken.wait, token_hash, taken.counts, taken.at, door)


async def enter_mcp(request: Request, token: str) -> Entry:
    """Count one ``/mcp`` request whose *token* gets a lookup next (rule 1)."""
    return await _enter_with(_mcp, request, token)


async def enter_machine(request: Request, token: str) -> Entry:
    """Count one request of a machine route (EA-7c, rules 1, 2 and 8)."""
    return await _enter_with(_machine, request, token)


async def enter_link(request: Request, credential: str) -> Entry:
    """Count one request of a link route (EA-7d, rules 1, 2 and 8)."""
    return await _enter_with(_link, request, credential)


async def start_wait(request: Request) -> int:
    """Count one pairing start: the seconds to wait, or 0. A start has no
    credential, so each one stays in the count (EA-7d)."""
    if not agent_oauth.door_limit_enabled():
        return 0
    return (await _enter(_start, request)).wait


async def poll_refused(request: Request) -> bool:
    """Count one poll of a pairing. True when it must wait (rule 8)."""
    if not agent_oauth.door_limit_enabled():
        return False
    return (await _enter(_poll, request)).wait > 0


__all__ = ["DOOR_ID", "Entry", "enter_link", "enter_machine", "enter_mcp",
           "forget_link", "poll_refused", "remember_issued", "remember_link",
           "start_wait"]
