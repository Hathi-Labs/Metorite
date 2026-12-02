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

**The address.** :func:`normalize_address` counts an IPv6 address by its /64,
and an IPv4-mapped address as IPv4. :func:`address_hash` keys a BLAKE2b hash with the door id,
so one address gives a different key on each door, and no key holds a plain
address. The caller decides which address to pass (the door takes
``X-Real-IP`` from the proxy, see ``gateway/public_door.py``).

**A Redis fault.** :func:`take` raises :class:`LimiterUnavailable`. The door
then refuses the request (it fails closed), because the limits are the guard.

Fences: ``tests/unit/test_public_door.py`` (the windows, the keys and the
answer) and ``tests/unit/test_public_door_r8.py`` (two clients on one real
Redis share the count).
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
    "SUBMIT_WINDOWS",
    "VIEW_WINDOWS",
    "LimiterUnavailable",
    "Verdict",
    "Window",
    "address_hash",
    "normalize_address",
    "take",
]

#: The namespace of every counter key: ``cc:<org>:door-rl:...``.
NAMESPACE = "door-rl"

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


class LimiterUnavailable(RuntimeError):
    """Redis did not answer, so the limiter cannot count. The caller refuses."""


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
    plan: list[tuple[Window, int]] = []
    try:
        with tenant_redis.organization_scope(organization_id):
            pipe = redis.pipeline(transaction=True)
            for w in windows:
                bucket = int(at // w.seconds)
                k = _key(door_id, action, w, bucket, addr)
                pipe.incr(k)
                pipe.expireat(k, (bucket + 1) * w.seconds + _GRACE_S)
                plan.append((w, bucket))
            replies = await pipe.execute()
    except tenant_redis.OUTAGE_ERRORS as exc:
        raise LimiterUnavailable(type(exc).__name__) from None
    retry = 0
    for i, (w, bucket) in enumerate(plan):
        count = int(replies[2 * i])
        if count > w.limit:
            left = (bucket + 1) * w.seconds - at
            retry = max(retry, max(1, math.ceil(left)))
    return Verdict(allowed=retry == 0, retry_after=retry)
