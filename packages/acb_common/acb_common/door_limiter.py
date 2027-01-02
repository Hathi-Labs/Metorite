"""The shared rate limiter of the public door (STU-O1, task 1506).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", "The
door", and ``project-docs/specs/ai_studio_rows/O1.md``.

The token of a public door is in a snippet on a public page, so it is not a
secret. The limits are the real guard. This module is the ONE limiter of every
public surface (a CRM form, later a report page and a Studio surface). Do not
write a second counter for a door.

**What it counts.** One count for each request, in each window of
:data:`SUBMIT_WINDOWS` or :data:`VIEW_WINDOWS`. The key is the door id, the
action, the window, the start of the window and the hashed client address.
A request over the limit of any window is refused, and the answer names the
seconds to the end of the latest window that is full (``Retry-After``).

**Fixed windows.** Each window starts at a multiple of its length (UTC epoch).
So a burst at the edge of two minutes can pass up to two times the limit in
60 seconds. The spec accepts that: the limit is a working default, and the
daily window caps the sum.

**Two processes, one count.** The counters live in Redis, never in process
memory. Each count is one ``MULTI`` block of ``INCR`` and ``EXPIREAT``, so two
gateway processes on one Redis share each count, and no key lives without an
end.

**The tenant comes first.** The counters go through
``acb_common.tenant_redis`` and never through a raw client. The wrapper
refuses a key with no tenant. So the door looks up the token first, binds the
org of the token row, and only then counts. The accepted cost: a flood of
forged tokens is not counted here. Each forged post costs one indexed lookup
of the token hash and nothing more (``crm_conversational.md`` CRM-M10 accepts
this cost).

**A count with no organization.** :func:`take_public` is the one other entry
(WS-55 EA-7a). It is right only for a public route that learns the organization
from a lookup of its own, and that must count BEFORE that lookup. The two OAuth
routes, ``/mcp``, the three machine routes, the three link routes and the start
and the poll of a pairing on the agent edge are the cases. The count goes through :func:`take` and
the same wrapper, in the one reserved scope :data:`PUBLIC_SCOPE`. An
organization id is a UUID, and the scope is not one, so no key of it can be a
key of an organization. The wrapper does not change, and it still refuses a key
with no scope. A route that knows its organization uses :func:`take`. Never put
an organization id, a client id or a plain address in a key of this scope.
It takes one or more :class:`Count` parts in one ``MULTI`` block. A caller that
refuses the request calls :func:`give_back_public` with the same parts and the
same time, so a window holds the requests that passed and no other.
``agent_edge/door_count.py`` also takes a request with a live token out (EA-7b to
EA-7d). The two are apart, because the caller keeps the answer before the second one starts.

**The address.** :func:`normalize_address` counts an IPv6 address by its /64,
and an IPv4-mapped address as IPv4. :func:`address_hash` keys a BLAKE2b hash with the door id,
so one address gives a different key on each door, and no key holds a plain
address. The caller decides which address to pass (the door takes
``X-Real-IP`` from the proxy, see ``gateway/public_door.py``).

**A Redis fault.** :func:`take` and :func:`take_public` raise
:class:`LimiterUnavailable`. The door then refuses the request (it fails
closed), because the limits are the guard. A caller with another choice writes
its reason beside the choice (``agent_edge/oauth_limit.py`` and
``agent_edge/door_count.py``).

Fences: ``tests/unit/test_public_door.py`` (the windows, the keys and the
answer), ``tests/unit/test_agent_oauth_limit.py`` and
``tests/unit/test_door_limiter_scope.py`` (the reserved scope), and
``tests/unit/test_public_door_r8.py`` (two clients on one real Redis share the
count).
"""

from __future__ import annotations

import hashlib
import ipaddress
import math
import time
from dataclasses import dataclass
from typing import Any

from acb_common import tenant_redis

__all__ = [
    "NAMESPACE",
    "PUBLIC_SCOPE",
    "SUBMIT_WINDOWS",
    "VIEW_WINDOWS",
    "Count",
    "LimiterUnavailable",
    "Verdict",
    "Window",
    "address_hash",
    "give_back_public",
    "normalize_address",
    "normalize_site",
    "now",
    "take",
    "take_public",
]

#: The namespace of every counter key: ``cc:<org>:door-rl:...``.
NAMESPACE = "door-rl"

#: The reserved scope of :func:`take_public`: ``cc:public-doors:door-rl:...``.
#: It is not a UUID, so it never equals an organization id. No other module
#: names it. Fence: ``tests/unit/test_door_limiter_scope.py``.
PUBLIC_SCOPE = "public-doors"

#: Seconds that a counter key lives after the end of its window.
_GRACE_S = 5


@dataclass(frozen=True, slots=True)
class Window:
    """One fixed window: a name for the key, its length and its limit."""

    name: str
    seconds: int
    limit: int


#: The posts of one address to one door. The spec refuses the 11th post in a
#: minute. The number is a working default.
SUBMIT_WINDOWS: tuple[Window, ...] = (
    Window("minute", 60, 10),
    Window("day", 86_400, 200),
)

#: The page reads of one address to one door. Higher than the posts, because
#: a person can open a page more times than they post it.
VIEW_WINDOWS: tuple[Window, ...] = (
    Window("minute", 60, 60),
    Window("day", 86_400, 2_000),
)


@dataclass(frozen=True, slots=True)
class Verdict:
    """The answer of :func:`take`. ``retry_after`` is 0 when allowed."""

    allowed: bool
    retry_after: int


@dataclass(frozen=True, slots=True)
class Count:
    """One part of :func:`take_public`: an action, whom it counts, and the
    windows. *addr* is :func:`address_hash`, or a fixed word for all sources."""

    action: str
    addr: str
    windows: tuple[Window, ...]


class LimiterUnavailable(RuntimeError):
    """Redis did not answer, so the limiter cannot count. The caller refuses."""


def now() -> float:
    """The time that the windows use (Unix seconds)."""
    return time.time()


def normalize_address(address: str) -> str:
    """The unit that the limiter counts for one client address.

    An IPv6 address counts by its /64, because one host often holds a whole
    /64 and can change its address in it at will. An IPv4-mapped IPv6 address
    (``::ffff:a.b.c.d``) counts as its IPv4 address. Any other text is kept,
    in lower case."""
    text = address.strip().lower()
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return text
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network(f"{ip}/64", strict=False))
    return str(ip)


def normalize_site(address: str) -> str | None:
    """The /48 of an IPv6 address, the network of one site, or ``None``.

    It is wider than the /64 that :func:`normalize_address` gives. ``None`` for
    an IPv4 address, for an IPv4-mapped address and for any other text."""
    try:
        ip = ipaddress.ip_address(address.strip().lower())
    except ValueError:
        return None
    if not isinstance(ip, ipaddress.IPv6Address) or ip.ipv4_mapped is not None:
        return None
    return str(ipaddress.ip_network((int(ip), 48), strict=False))


def address_hash(door_id: str, address: str) -> str:
    """A hash of the client address, keyed with the door id (32 hex chars).

    The key is the door id, so one address gives a different hash on each
    door. No key in Redis holds a plain address. The address goes through
    :func:`normalize_address` first."""
    h = hashlib.blake2b(
        normalize_address(address).encode("utf-8"),
        digest_size=16,
        key=door_id.encode("utf-8")[:64],
        person=b"door-addr",
    )
    return h.hexdigest()


def _key(door_id: str, action: str, window: Window, bucket: int, addr: str) -> Any:
    return tenant_redis.key(NAMESPACE, door_id, action, window.name, str(bucket), addr)


async def _add(
    scope: str,
    door_id: str,
    counts: tuple[Count, ...],
    at: float,
    redis: tenant_redis.TenantRedis,
    amount: int = 1,
) -> tuple[Verdict, ...]:
    """Add *amount* to each window of *counts* in one ``MULTI`` block.

    One :class:`Verdict` for each part, in the order of *counts*. Each key gets
    its end in the same block, also when *amount* is negative."""
    ends: list[tuple[int, Window, float]] = []
    try:
        with tenant_redis.organization_scope(scope):
            pipe = redis.pipeline(transaction=True)
            for part, c in enumerate(counts):
                for w in c.windows:
                    bucket = int(at // w.seconds)
                    k = _key(door_id, c.action, w, bucket, c.addr)
                    pipe.incr(k, amount)
                    pipe.expireat(k, (bucket + 1) * w.seconds + _GRACE_S)
                    ends.append((part, w, (bucket + 1) * w.seconds))
            replies = await pipe.execute()
    except tenant_redis.OUTAGE_ERRORS as exc:
        raise LimiterUnavailable(type(exc).__name__) from None
    retry = [0] * len(counts)
    for i, (part, w, end) in enumerate(ends):
        if int(replies[2 * i]) > w.limit:
            retry[part] = max(retry[part], max(1, math.ceil(end - at)))
    return tuple(Verdict(allowed=r == 0, retry_after=r) for r in retry)


async def take(
    organization_id: str,
    door_id: str,
    action: str,
    addr: str,
    windows: tuple[Window, ...],
    *,
    client: tenant_redis.TenantRedis | None = None,
    now: float | None = None,
) -> Verdict:
    """Count one request of *addr* on the door, and say if it may pass.

    *organization_id* is the org of the token row, never request input.
    *addr* is :func:`address_hash` of the client address. *action* is
    ``view`` or ``submit``. Each window counts, also on a refusal.

    Raises :class:`LimiterUnavailable` when Redis does not answer."""
    at = time.time() if now is None else now
    redis = client if client is not None else tenant_redis.get_tenant_redis()
    (verdict,) = await _add(
        organization_id, door_id, (Count(action, addr, windows),), at, redis)
    return verdict


async def take_public(
    door_id: str,
    counts: tuple[Count, ...],
    *,
    client: tenant_redis.TenantRedis | None = None,
    now: float | None = None,
) -> tuple[Verdict, ...]:
    """Count one request that has no organization yet: a verdict for each part.

    For a route that must count before the lookup that finds its organization
    (the module docstring, "A count with no organization"). The request may
    pass only when each verdict allows it. When one does not, the caller calls
    :func:`give_back_public`.

    Raises :class:`LimiterUnavailable` when Redis does not answer."""
    at = time.time() if now is None else now
    redis = client if client is not None else tenant_redis.get_tenant_redis()
    return await _add(PUBLIC_SCOPE, door_id, counts, at, redis)


async def give_back_public(
    door_id: str,
    counts: tuple[Count, ...],
    *,
    at: float,
    client: tenant_redis.TenantRedis | None = None,
) -> None:
    """Take one refused request out of each window of *counts* again.

    *at* is the ``now`` of the :func:`take_public` call, so the same windows
    get it back. Raises :class:`LimiterUnavailable` when Redis does not answer."""
    redis = client if client is not None else tenant_redis.get_tenant_redis()
    await _add(PUBLIC_SCOPE, door_id, counts, at, redis, -1)
