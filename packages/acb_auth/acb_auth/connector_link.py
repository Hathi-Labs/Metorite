"""The link of a local connector: the one place of the link wire (WS-LNK LNK-3a).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.5 (decisions D1 to
D12 of the LNK-3 audit), §3.8.6, §3.8.7 rule b and §3.8.14.

**What it holds.** The key builders, the item frame, the header allow list,
the caps, the timers and the Redis acts of the link. The agent edge (the
door, ``agent_edge/connector_link.py``) and the gateway (the link transport
of LNK-3b) both import this module, because the edge cannot import the
gateway (D2).

**The keys (D3, D6, D9).** Every key goes through ``acb_common.tenant_redis``,
so each one starts with the org of the caller. Each act takes the org and the
connection as arguments and binds that org itself. The door passes the org
and the connection of the credential row, and the gateway passes the org of
the run. Neither comes from a request input (R5).

========================  ===================================================
``lnk:q:<connection>``    The stream of waiting requests. TTL 60 s.
``lnk:p:<connection>:<id>`` The pending marker of one request. It holds the
                          deadline. TTL 30 s.
``lnk:r:<connection>:<id>`` The reply to one request. TTL = the time left.
``lnk:h:<connection>``    The health of the program. TTL 7 days.
``lnk:u:<credential>``    "This credential was used this hour". TTL 1 hour.
========================  ===================================================

**The claim (D3).** The door reads the stream with ``xrange``, with no block,
and takes an item only when its ``xdel`` returns 1. So two pollers never hand
out one item, and no poll holds a connection of a Redis pool while it waits.

**A late reply (D6).** A reply needs the pending marker of its request, under
the connection of the credential row. The door writes the reply with
``SET NX`` first, and then takes the marker with ``getdel``. So a fault
between the two steps never loses a reply. A reply for another connection,
another org, a request that ended or a second reply all find no marker, and
the door answers 404.

**Text only (repair round 1).** A body that does not encode as strict UTF-8,
such as one with a lone surrogate, is refused at the producer and at the reply
check (:class:`BodyNotText`). An item of the stream with such a body never
leaves the door.

**The gateway side (LNK-3b).** ``gateway/connections/link_transport.py``
calls :func:`enqueue` and :func:`take_reply`. The run read of
``gateway/connections/mcp.py`` calls :func:`read_health` for the 60 s filter
(:data:`HEALTH_FRESH_S`), and ``mcp.remove`` calls :func:`forget` (D12).

**The slots of the door (LNK-4a).** Each Redis act of the door (:func:`look`,
:func:`claim`, :func:`answer`, :func:`note_health`, :func:`drop_health` and
:func:`first_use_this_hour`) takes a slot of :func:`door_slots` for its
commands only. A held poll sleeps between two short reads with no slot. A
full slot waits, for :data:`DOOR_SLOT_WAIT_S` at most. Then the act fails with
:class:`DoorBusy`, as a Redis fault fails it, so a hung Redis cannot pile up
waiters with no end. The gateway acts take the slots of the
gateway (``link_transport.redis_slots``) instead.

**No secret and no body in a log.** No line of this module holds a body, a
header value or a credential. A line names a connection id or a count only.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import math
import re
import secrets
import time
import weakref
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from acb_common import get_logger, tenant_redis

from acb_auth.connector_pairing import VERSION_PATTERN

_log = get_logger("acb_auth.connector_link")

# ── The keys ────────────────────────────────────────────────────────────────

#: The namespace of every link key in the tenant Redis wrapper.
NAMESPACE = "lnk"

_QUEUE = "q"
_PENDING = "p"
_REPLY = "r"
_HEALTH = "h"
_USED = "u"


def queue_key(connection_id: str) -> tenant_redis.TenantKey:
    """``cc:<org>:lnk:q:<connection>``, the stream of one connection."""
    return tenant_redis.key(NAMESPACE, _QUEUE, str(connection_id))


def pending_key(connection_id: str, request_id: str) -> tenant_redis.TenantKey:
    """``cc:<org>:lnk:p:<connection>:<id>``, the marker of one request."""
    return tenant_redis.key(NAMESPACE, _PENDING, str(connection_id), str(request_id))


def reply_key(connection_id: str, request_id: str) -> tenant_redis.TenantKey:
    """``cc:<org>:lnk:r:<connection>:<id>``, the reply to one request."""
    return tenant_redis.key(NAMESPACE, _REPLY, str(connection_id), str(request_id))


def health_key(connection_id: str) -> tenant_redis.TenantKey:
    """``cc:<org>:lnk:h:<connection>``, the health of the program (D9)."""
    return tenant_redis.key(NAMESPACE, _HEALTH, str(connection_id))


def used_key(credential_id: str) -> tenant_redis.TenantKey:
    """``cc:<org>:lnk:u:<credential>``, the hourly mark of the idle clock (D10)."""
    return tenant_redis.key(NAMESPACE, _USED, str(credential_id))


# ── The timers and the caps ─────────────────────────────────────────────────

#: The door holds a poll this long at most (§3.8.5).
HOLD_S = 25.0
#: The door reads the stream once in each step of the hold (D3).
READ_STEP_S = 0.25
#: A request ends this many seconds after the producer writes it (§3.8.5
#: step 7). ``deadline_s`` of a hand-out is never larger (§3.8.14).
DEADLINE_S = 30
#: One read takes this many items at most, and one poll answer holds this
#: many at most (§3.8.14).
READ_COUNT = 32
#: The producer keeps the stream near this length (``xadd`` approximate).
QUEUE_MAXLEN = 64
#: The stream ends this long after the last request.
QUEUE_TTL_S = 60
#: The pending marker lives as long as the request.
PENDING_TTL_S = DEADLINE_S
#: The health key lives 7 days. A missing key reads as "no poll" (D9).
HEALTH_TTL_S = 7 * 24 * 60 * 60
#: The door writes ``last_used_at`` of a credential once in this time (D10).
USED_EVERY_S = 60 * 60
#: A run leaves out a ``link`` row whose program has not polled in this time
#: (§3.8.3, D9, LNK-3b). The door writes the health key at each poll, and a
#: poll comes at least every :data:`HOLD_S`.
HEALTH_FRESH_S = 60

#: The most Redis acts of the door that one edge process runs at once
#: (LNK-4a, row (i) of §3.8.12). The main pool of the tenant wrapper has a
#: ceiling (``tenant_redis.POOL_MAX_CONNECTIONS``) and refuses one more at
#: once, and the MCP path of the edge shares it. So the door takes a part of
#: it, and an act waits for a slot in place of a refusal. The idiom of
#: ``LINK_REDIS_SLOTS`` of the gateway (``gateway/connections/link_transport.py``).
DOOR_REDIS_SLOTS = 8
#: The longest wait of a door act for a slot (LNK-4a repair 2). In the normal
#: case a slot comes free in milliseconds. Only a hung Redis, which holds
#: all 8 slots, reaches this limit. Then the act fails as a Redis fault, and
#: waiters cannot pile up with no end. The value is near :data:`HOLD_S`, but
#: it is its own constant: the hold time of a poll is not the outage limit.
DOOR_SLOT_WAIT_S = 25.0
_DOOR_SLOTS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = (
    weakref.WeakKeyDictionary())

#: The cap of the body of one request and of one reply, after the JSON
#: decode (D7). The program cuts a body at 1,000,000 bytes (§3.8.14).
MAX_BODY_BYTES = 1024 * 1024
#: The cap of the raw HTTP body of a reply. The body travels as a JSON
#: string inside the reply, and the escape of each quote and backslash makes
#: it longer. So the raw read takes twice the cap and some room for the rest.
REPLY_ENVELOPE_BYTES = 2 * MAX_BODY_BYTES + 64 * 1024
#: The cap of the raw HTTP body of a poll. A real poll is about 80 bytes.
POLL_BODY_BYTES = 4096

#: The door reads the whole body of a poll or a reply in this time, or it
#: answers 408. The idiom of ``LARGE_BODY_READ_TIMEOUT_S`` of the MCP endpoint
#: (CIV-14b). A request ends 30 s after the producer writes it, so a read of
#: 30 s would come too late anyway.
BODY_READ_TIMEOUT_S = 20.0
#: A reply with a declared ``Content-Length`` over this, or with no declared
#: length, is large. A large reply takes a slot before the door reads it.
LARGE_REPLY_BYTES = 64 * 1024
#: The most large replies that one edge process reads at once, and the most
#: for one connection. One more answers 503 with
#: :data:`LARGE_REPLY_RETRY_AFTER_S`, and the door reads no byte of it. The
#: idiom of ``LARGE_BODIES_AT_ONCE`` of the MCP endpoint (CIV-14b). The slot
#: comes after the credential check, so a caller with no credential takes
#: none. 16 slots of 2 MiB hold 32 MiB at most.
LARGE_REPLIES_AT_ONCE = 16
LARGE_REPLIES_PER_CONNECTION = 8
LARGE_REPLY_RETRY_AFTER_S = 2

#: The only headers that pass, in each direction (§3.8.14).
LINK_HEADERS: frozenset[str] = frozenset({
    "content-type", "accept", "mcp-session-id", "mcp-protocol-version", "last-event-id",
})
#: The longest header value that passes.
HEADER_VALUE_MAX = 1024
#: The only method that an item carries. The link transport answers a GET
#: and a DELETE with 405 itself (D8).
LINK_METHODS: frozenset[str] = frozenset({"POST"})

#: The shape of a request id: :func:`new_request_id` makes 32 characters.
REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{22,64}")

#: The Tally states of a poll (§3.8.14).
TALLY_STATES: tuple[str, ...] = ("up", "down")
#: The longest ``copy_at`` that a poll may send.
COPY_AT_MAX = 40


# ── The values ──────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Item:
    """One HTTP request of the MCP client, waiting for the program (D5)."""

    id: str
    method: str
    headers: dict[str, str]
    body: str = field(repr=False)
    deadline_at: float


@dataclass(frozen=True, slots=True)
class Reply:
    """The answer of the program to one request."""

    status: int
    headers: dict[str, str]
    body: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class PollFields:
    """The checked fields of one poll (§3.8.14)."""

    tally: str
    version: str
    copy_at: str | None


@dataclass(frozen=True, slots=True)
class Claimed:
    """The result of one :func:`claim`: the live items it took, and
    ``failed`` when a Redis fault stopped it before the last entry."""

    items: list[Item]
    failed: bool = False


@dataclass(frozen=True, slots=True)
class Health:
    """The health key of one connection, as the gateway reads it (D9)."""

    at: float
    tally: str
    version: str
    copy_at: str | None

    def fresh(self, now: float) -> bool:
        """True when the last poll is at most :data:`HEALTH_FRESH_S` old. A
        time in the future by more than that reads as not fresh too."""
        return abs(now - self.at) <= HEALTH_FRESH_S


class BodyTooLarge(ValueError):
    """A body over :data:`MAX_BODY_BYTES`. The door answers 413."""


class BodyNotText(ValueError):
    """A body that does not encode as strict UTF-8, such as a body with a lone
    surrogate. The door answers 400 for a reply, and LNK-3b turns it into a
    refusal of the call. No such body goes to the stream or to a reply key."""


class DoorBusy(TimeoutError):
    """No door slot came free in :data:`DOOR_SLOT_WAIT_S` (LNK-4a). It is a
    ``TimeoutError``, so it is one of ``tenant_redis.OUTAGE_ERRORS``, and
    each caller handles it as a Redis fault: an empty step of a hold, a
    stopped claim, or 503."""


class NotQueued(OSError):
    """A Redis fault before :func:`enqueue` sent the ``xadd``. No item went to
    the queue, so the caller may try again with a new id. A fault at or
    after the ``xadd`` raises the Redis error itself: the item may be in the
    queue, and a second add would run the call twice (LNK-3b, repair P1).
    It is an :class:`OSError`, so each ``OUTAGE_ERRORS`` handler still takes it."""


# ── The checks ──────────────────────────────────────────────────────────────


def new_request_id() -> str:
    """32 URL-safe random characters."""
    return secrets.token_urlsafe(24)


def well_formed_id(raw: object) -> bool:
    """True when *raw* has the shape of a request id."""
    return isinstance(raw, str) and REQUEST_ID_PATTERN.fullmatch(raw) is not None


def _plain_value(value: object) -> bool:
    return (isinstance(value, str) and len(value) <= HEADER_VALUE_MAX
            and all(" " <= ch <= "~" for ch in value))


def clean_headers(raw: object) -> dict[str, str]:
    """The headers of *raw* that may pass, with lower-case names.

    A name off :data:`LINK_HEADERS`, a value that is not text, a value over
    :data:`HEADER_VALUE_MAX` and a value with a character outside printable
    ASCII drop out. So no line break reaches a header of the other side.
    """
    if not isinstance(raw, Mapping):
        return {}
    out: dict[str, str] = {}
    for name, value in raw.items():
        if not isinstance(name, str):
            continue
        low = name.strip().lower()
        if low in LINK_HEADERS and _plain_value(value):
            out[low] = value
    return out


def body_size(body: str) -> int:
    """The size of *body* in bytes, as UTF-8."""
    return len(body.encode("utf-8", errors="surrogatepass"))


def is_text(body: str) -> bool:
    """True when *body* encodes as strict UTF-8. A lone surrogate fails."""
    try:
        body.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _check_body(body: str, what: str) -> None:
    """Raise :class:`BodyNotText` or :class:`BodyTooLarge` for a bad body."""
    if not is_text(body):
        raise BodyNotText(f"the {what} body is not UTF-8 text")
    if body_size(body) > MAX_BODY_BYTES:
        raise BodyTooLarge(f"the {what} body is over the cap")


def check_poll(value: Mapping[str, Any]) -> PollFields | None:
    """The fields of a poll body, or ``None`` for any bad field.

    ``tally`` is ``up`` or ``down``. ``version`` has the shape of a pairing
    version. ``copy_at`` is ``null``, absent, or an ISO 8601 time.
    """
    tally = value.get("tally")
    version = value.get("version")
    copy_at = value.get("copy_at")
    if tally not in TALLY_STATES:
        return None
    if not isinstance(version, str) or VERSION_PATTERN.fullmatch(version) is None:
        return None
    if copy_at is not None:
        if not isinstance(copy_at, str) or not 1 <= len(copy_at) <= COPY_AT_MAX:
            return None
        try:
            datetime.fromisoformat(copy_at)
        except ValueError:
            return None
    return PollFields(tally=str(tally), version=version, copy_at=copy_at)


def check_reply(value: Mapping[str, Any]) -> tuple[str, Reply] | None:
    """The request id and the reply of a reply body, or ``None`` for a bad
    field. A body over :data:`MAX_BODY_BYTES` raises :class:`BodyTooLarge`,
    and a body that is not strict UTF-8 raises :class:`BodyNotText`.

    ``status`` is an integer from 100 to 599. ``headers`` is an object, and
    only the allowed headers stay. ``body`` is text.
    """
    request_id = value.get("id")
    status = value.get("status")
    headers = value.get("headers", {})
    body = value.get("body", "")
    if not well_formed_id(request_id):
        return None
    if isinstance(status, bool) or not isinstance(status, int) or not 100 <= status <= 599:
        return None
    if headers is None:
        headers = {}
    if not isinstance(headers, Mapping) or not isinstance(body, str):
        return None
    _check_body(body, "reply")
    return str(request_id), Reply(status=status, headers=clean_headers(headers), body=body)


# ── The frames ──────────────────────────────────────────────────────────────


def encode_item(item: Item) -> str:
    """The JSON of one item in the stream (D5). It escapes each character
    outside ASCII, so a lone surrogate of a decoded body cannot fail the
    UTF-8 encode of the Redis client."""
    return json.dumps({"id": item.id, "method": item.method, "headers": item.headers,
                       "body": item.body, "deadline_at": item.deadline_at},
                      separators=(",", ":"))


def decode_item(raw: object) -> Item | None:
    """The item of a stream value, or ``None`` when the value is bad."""
    try:
        data = json.loads(str(raw))
        request_id = data["id"]
        method = data["method"]
        body = data["body"]
        deadline_at = float(data["deadline_at"])
    except (TypeError, ValueError, KeyError):
        return None
    if (not well_formed_id(request_id) or method not in LINK_METHODS
            or not isinstance(body, str) or not is_text(body)
            or not math.isfinite(deadline_at)):
        return None
    return Item(id=request_id, method=method, headers=clean_headers(data.get("headers")),
                body=body, deadline_at=deadline_at)


def handout(item: Item, now: float) -> dict[str, Any]:
    """The item in the shape of a poll answer (§3.8.14): ``id``, ``method``,
    ``headers``, ``body`` and ``deadline_s``, the seconds left (30 or less)."""
    left = min(float(DEADLINE_S), max(0.0, item.deadline_at - now))
    return {"id": item.id, "method": item.method, "headers": dict(item.headers),
            "body": item.body, "deadline_s": round(left, 3)}


def encode_reply(reply: Reply) -> str:
    """The JSON of one reply under its reply key."""
    return json.dumps({"status": reply.status, "headers": reply.headers, "body": reply.body},
                      separators=(",", ":"))


def decode_reply(raw: object) -> Reply | None:
    """The reply of a reply value, or ``None`` when the value is bad."""
    try:
        data = json.loads(str(raw))
        status = data["status"]
        body = data["body"]
    except (TypeError, ValueError, KeyError):
        return None
    if isinstance(status, bool) or not isinstance(status, int) or not isinstance(body, str):
        return None
    return Reply(status=status, headers=clean_headers(data.get("headers")), body=body)


# ── The Redis acts ──────────────────────────────────────────────────────────
#
# Each act binds the org that the caller passes, and builds each key inside
# that scope. A key built for one org never meets another org's scope.


def _client() -> tenant_redis.TenantRedis:
    return tenant_redis.get_tenant_redis()


def door_slots() -> asyncio.Semaphore:
    """The door slots of the running event loop (LNK-4a). One loop serves an
    edge process, and each test loop gets its own, because a semaphore
    belongs to one loop. Each Redis act of the door takes one slot for its
    commands only, never for the sleep of a held poll. No act takes a second
    slot, so the slots cannot deadlock."""
    loop = asyncio.get_running_loop()
    sem = _DOOR_SLOTS.get(loop)
    if sem is None:
        sem = _DOOR_SLOTS[loop] = asyncio.Semaphore(DOOR_REDIS_SLOTS)
    return sem


@contextlib.asynccontextmanager
async def _door_slot() -> AsyncIterator[None]:
    """One door slot for the block, or :class:`DoorBusy` after
    :data:`DOOR_SLOT_WAIT_S`. A full slot waits in the normal case. The deadline only
    ends the wait when Redis hangs and all the slots stay taken."""
    slots = door_slots()
    try:
        async with asyncio.timeout(DOOR_SLOT_WAIT_S):
            await slots.acquire()
    except TimeoutError:
        raise DoorBusy("no door slot came free") from None
    try:
        yield
    finally:
        slots.release()


async def enqueue(organization_id: str, connection_id: str, *, method: str,
                  headers: Mapping[str, Any], body: str,
                  deadline_s: float = DEADLINE_S, now: float | None = None) -> str:
    """Write one request to the queue of a connection, and give its id.

    The producer helper: the gateway (LNK-3b) and the tests call it. It sets
    the pending marker first, so a reply can never come before its marker.
    Then it adds the item with ``maxlen`` near :data:`QUEUE_MAXLEN`, and the
    stream ends :data:`QUEUE_TTL_S` after the last item. Raises
    :class:`ValueError` for a method off :data:`LINK_METHODS` or a deadline
    outside 0 to 30 s, :class:`BodyNotText` for a body that is not strict
    UTF-8, and :class:`BodyTooLarge` for a body over the cap.

    **The faults (LNK-3b, repair P1).** A fault of the marker ``set`` raises
    :class:`NotQueued`: no item went out, so a retry is safe. A fault of the
    ``xadd`` raises the Redis error itself, because Redis may have taken
    the item (a timeout after the send). A fault of the ``expire`` only
    logs, because the item is in the queue and ``maxlen`` bounds the stream.
    A new stream then has no TTL until the next add or a Disconnect
    (:func:`forget`). The next add sets the TTL again.
    """
    if method not in LINK_METHODS:
        raise ValueError("the link carries POST only")
    if not 0 < float(deadline_s) <= DEADLINE_S:
        raise ValueError("the deadline is 30 seconds or less")
    if not isinstance(body, str):
        raise ValueError("the body is text")
    _check_body(body, "request")
    start = time.time() if now is None else float(now)
    item = Item(id=new_request_id(), method=method, headers=clean_headers(headers),
                body=body, deadline_at=start + float(deadline_s))
    client = _client()
    with tenant_redis.organization_scope(str(organization_id)):
        try:
            await client.set(pending_key(connection_id, item.id), f"{item.deadline_at:.3f}",
                             ex=max(1, math.ceil(float(deadline_s))))
        except tenant_redis.OUTAGE_ERRORS as exc:
            raise NotQueued(type(exc).__name__) from exc
        stream = queue_key(connection_id)
        await client.xadd(stream, {"item": encode_item(item)},
                          maxlen=QUEUE_MAXLEN, approximate=True)
        try:
            await client.expire(stream, QUEUE_TTL_S)
        except tenant_redis.OUTAGE_ERRORS as exc:
            _log.warning("connector_link.expire_failed", connection=connection_id,
                         error=type(exc).__name__)
    return item.id


async def look(organization_id: str, connection_id: str) -> list[tuple[str, str]]:
    """The waiting entries of a connection: ``(entry id, item JSON)``, at
    most :data:`READ_COUNT`. One ``xrange`` with no block. It takes nothing."""
    client = _client()
    async with _door_slot():
        with tenant_redis.organization_scope(str(organization_id)):
            rows = await client.xrange(queue_key(connection_id), "-", "+", count=READ_COUNT)
    out: list[tuple[str, str]] = []
    for entry_id, fields in rows or []:
        out.append((str(entry_id), str((fields or {}).get("item", ""))))
    return out


async def claim(organization_id: str, connection_id: str,
                entries: Sequence[tuple[str, str]], *, now: float | None = None) -> Claimed:
    """Take each entry whose ``xdel`` returns 1, and give the live items.

    An entry that another poller took first gives 0, and this poll skips it.
    An item past its deadline and a value that does not decode go too, and
    the door never sends them (D5). A Redis fault stops the claim. The items
    taken before it stay in the result, and ``failed`` is true.
    """
    at = time.time() if now is None else float(now)
    client = _client()
    taken: list[Item] = []
    dropped = 0
    failed = False
    try:
        async with _door_slot():
            with tenant_redis.organization_scope(str(organization_id)):
                stream = queue_key(connection_id)
                for entry_id, raw in entries:
                    try:
                        won = int(await client.xdel(stream, entry_id) or 0) == 1
                    except tenant_redis.OUTAGE_ERRORS as exc:
                        # Keep what this poll took already: each of those is gone
                        # from the stream, so it must reach the program now.
                        _log.warning("connector_link.claim_failed", connection=str(connection_id),
                                     error=type(exc).__name__)
                        failed = True
                        break
                    if not won:
                        continue
                    item = decode_item(raw)
                    if item is None or item.deadline_at <= at:
                        dropped += 1
                        continue
                    taken.append(item)
    except DoorBusy:
        # The same answer as a Redis fault before the first ``xdel``.
        _log.warning("connector_link.claim_failed", connection=str(connection_id),
                     error=DoorBusy.__name__)
        failed = True
    if dropped:
        _log.info("connector_link.items_dropped", connection=str(connection_id), count=dropped)
    return Claimed(items=taken, failed=failed)


async def answer(organization_id: str, connection_id: str, request_id: str, reply: Reply, *,
                 now: float | None = None) -> bool:
    """Write the reply to one request. ``False`` when no live marker exists.

    The steps, in this order, so a Redis fault never loses a reply:

    1. ``get`` the pending marker under *connection_id*. A marker of another
       connection is another key, so it is never found here (rule b). No
       marker, or a deadline that passed, gives ``False``.
    2. ``SET NX`` the reply key, with the time left as its TTL. A reply key
       that exists already gives ``False``: a second reply.
    3. ``getdel`` the marker. When another reply took it first, the act
       deletes its own reply again (``delete_if``) and gives ``False``.

    A fault after step 2 leaves the reply and the marker. The gateway still
    reads the reply, and the marker ends at its TTL. A fault before step 2
    leaves only the marker, so the program can send the reply again.
    """
    if not well_formed_id(request_id):
        return False
    at = time.time() if now is None else float(now)
    client = _client()
    async with _door_slot():
        with tenant_redis.organization_scope(str(organization_id)):
            marker_key = pending_key(connection_id, request_id)
            marker = await client.get(marker_key)
            if marker is None:
                return False
            try:
                deadline_at = float(marker)
            except (TypeError, ValueError):
                return False
            left = deadline_at - at
            if not math.isfinite(left) or left <= 0:
                return False
            reply_at = reply_key(connection_id, request_id)
            value = encode_reply(reply)
            if not await client.set(reply_at, value, nx=True,
                                    ex=max(1, min(PENDING_TTL_S, math.ceil(left)))):
                return False
            if await client.getdel(marker_key) is None:
                await client.delete_if(reply_at, value)
                return False
    return True


async def take_reply(organization_id: str, connection_id: str, request_id: str) -> Reply | None:
    """Read and delete the reply to one request, or ``None`` (LNK-3b)."""
    client = _client()
    with tenant_redis.organization_scope(str(organization_id)):
        raw = await client.getdel(reply_key(connection_id, request_id))
    return None if raw is None else decode_reply(raw)


async def note_health(organization_id: str, connection_id: str, fields: PollFields, *,
                      now: float | None = None) -> str | None:
    """Write the health of one poll (D9), and give the Tally state of the poll
    before it: ``up``, ``down``, or ``None`` when no key was there."""
    at = time.time() if now is None else float(now)
    client = _client()
    async with _door_slot():
        with tenant_redis.organization_scope(str(organization_id)):
            k = health_key(connection_id)
            before = await client.hget(k, "tally")
            await client.hset(k, mapping={"at": f"{at:.3f}", "tally": fields.tally,
                                          "version": fields.version,
                                          "copy_at": fields.copy_at or ""})
            await client.expire(k, HEALTH_TTL_S)
    return str(before) if before in TALLY_STATES else None


def decode_health(raw: object) -> Health | None:
    """The :class:`Health` of a hash value, or ``None`` for a missing or bad
    value. ``at`` must be a finite number, and ``tally`` up or down."""
    if not isinstance(raw, Mapping) or not raw:
        return None
    try:
        at = float(raw.get("at"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    tally = raw.get("tally")
    if not math.isfinite(at) or tally not in TALLY_STATES:
        return None
    copy_at = raw.get("copy_at")
    return Health(at=at, tally=str(tally), version=str(raw.get("version") or ""),
                  copy_at=str(copy_at) if copy_at else None)


async def read_health(organization_id: str, connection_id: str) -> Health | None:
    """The health key of one connection (D9), or ``None`` when no poll wrote
    it. The gateway reads it for the 60 s filter and the row write (LNK-3b).
    A Redis fault raises, so the caller picks its own fail side."""
    client = _client()
    with tenant_redis.organization_scope(str(organization_id)):
        raw = await client.hgetall(health_key(connection_id))
    return decode_health(raw)


async def drop_health(organization_id: str, connection_id: str) -> bool:
    """Delete the health key of one connection (LNK-4b part a). The door
    calls it after a program revoke, so a run stops listing the row at once
    and does not wait :data:`HEALTH_FRESH_S` for the key to age. It takes a
    door slot. ``True`` when a key went. A Redis fault raises, and the door
    only logs it, because the credential has ended already."""
    client = _client()
    async with _door_slot():
        with tenant_redis.organization_scope(str(organization_id)):
            return bool(await client.delete(health_key(connection_id)))


async def forget(organization_id: str, connection_id: str) -> int:
    """Delete the link keys of one connection (D12): the queue, the health,
    each pending marker and each reply. ``mcp.remove`` of a ``link`` row
    calls it after the delete commits. It gives the count of keys it named.

    The markers and the replies need a scan, under the tenant prefix and the
    connection only (``tenant_redis.match``). Each raw name gives its request
    id, and the act builds the key again with the builder of this module, so
    a name of another org or connection can never reach the delete.
    """
    conn = str(connection_id)
    client = _client()
    names: list[tenant_redis.TenantKey] = []
    with tenant_redis.organization_scope(str(organization_id)):
        names.extend((queue_key(conn), health_key(conn)))
        for part, build in ((_PENDING, pending_key), (_REPLY, reply_key)):
            prefix = f"{NAMESPACE}:{part}:{conn}:"
            async for raw in client.scan_iter(tenant_redis.match(NAMESPACE, part, conn)):
                rid = str(raw).rsplit(prefix, 1)[-1]
                if well_formed_id(rid):
                    names.append(build(conn, rid))
        await client.delete(*names)
    return len(names)


async def first_use_this_hour(organization_id: str, credential_id: str) -> bool:
    """True once in each :data:`USED_EVERY_S` for one credential (D10). One
    ``SET NX EX``, so two pollers in two processes write the column once."""
    client = _client()
    async with _door_slot():
        with tenant_redis.organization_scope(str(organization_id)):
            return bool(await client.set(used_key(credential_id), "1", nx=True, ex=USED_EVERY_S))


__all__ = [
    "BODY_READ_TIMEOUT_S",
    "DEADLINE_S",
    "DOOR_REDIS_SLOTS",
    "DOOR_SLOT_WAIT_S",
    "HEADER_VALUE_MAX",
    "HEALTH_FRESH_S",
    "HEALTH_TTL_S",
    "HOLD_S",
    "LARGE_REPLIES_AT_ONCE",
    "LARGE_REPLIES_PER_CONNECTION",
    "LARGE_REPLY_BYTES",
    "LARGE_REPLY_RETRY_AFTER_S",
    "LINK_HEADERS",
    "LINK_METHODS",
    "MAX_BODY_BYTES",
    "NAMESPACE",
    "PENDING_TTL_S",
    "POLL_BODY_BYTES",
    "QUEUE_MAXLEN",
    "QUEUE_TTL_S",
    "READ_COUNT",
    "READ_STEP_S",
    "REPLY_ENVELOPE_BYTES",
    "TALLY_STATES",
    "USED_EVERY_S",
    "BodyNotText",
    "BodyTooLarge",
    "Claimed",
    "DoorBusy",
    "Health",
    "Item",
    "NotQueued",
    "PollFields",
    "Reply",
    "answer",
    "body_size",
    "check_poll",
    "check_reply",
    "claim",
    "clean_headers",
    "decode_health",
    "decode_item",
    "decode_reply",
    "door_slots",
    "drop_health",
    "encode_item",
    "encode_reply",
    "enqueue",
    "first_use_this_hour",
    "forget",
    "handout",
    "health_key",
    "is_text",
    "look",
    "new_request_id",
    "note_health",
    "pending_key",
    "queue_key",
    "read_health",
    "reply_key",
    "take_reply",
    "used_key",
    "well_formed_id",
]
