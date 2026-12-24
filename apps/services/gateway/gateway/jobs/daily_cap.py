"""The daily cap of one org: a request counter for each UTC day (WS-SF SF-3b).

Spec: ``project-docs/specs/software_factory.md`` §3.3b "The cap". This module
is the ONE shared form of the counter that the note labels of the CRM sync
kept as a private copy (``note_labels.reserve_request``).
That module now calls this one. A new capped job calls it too, and adds no
copy of its own.

**The rule.** :func:`reserve` counts one request against the cap of the org
for one UTC day, BEFORE the request goes out. A request that times out or
fails is billed too, so it counts. At the cap, :func:`reserve` gives the
count back and answers False.

**Tenancy (R5).** The counter lives in Redis, under the key
``cc:<org>:<namespace>:requests:<utc date>`` that ``acb_common.tenant_redis``
builds. The org is bound for the block with ``organization_scope``, so a key
of one org never names another org. The caller passes the org that its
session binds, never a request value.

Fences: the suite of the note labels (their cap) and
``tests/unit/test_alignment_findings.py`` (the cap of the triage job).
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from typing import Any

#: The life of one counter. A day and two hours, so a counter outlives its day.
TTL_S = 26 * 3600


def utc_date(now: datetime | None = None) -> str:
    """The UTC date of *now* (the clock when None), as ``YYYY-MM-DD``."""
    return (now or datetime.now(UTC)).astimezone(UTC).date().isoformat()


def next_utc_day(now: datetime | None = None) -> datetime:
    """The start of the next UTC day after *now*."""
    today = (now or datetime.now(UTC)).astimezone(UTC).date()
    return datetime.combine(today + timedelta(days=1), time(0, 0), tzinfo=UTC)


def _key(namespace: str, day: str) -> Any:
    from acb_common.tenant_redis import key

    return key(namespace, "requests", day)


def _redis() -> Any:
    from acb_common.tenant_redis import get_tenant_redis

    return get_tenant_redis()


async def used(namespace: str, org: str, day: str) -> int:
    """The requests that the org counted on *day* under *namespace*."""
    from acb_common.tenant_redis import organization_scope

    with organization_scope(org):
        return int(await _redis().get(_key(namespace, day)) or 0)


async def reserve(namespace: str, org: str, day: str, cap: int, *,
                  ttl_s: int = TTL_S) -> bool:
    """Count one request against the *cap* of the org for *day*, BEFORE it
    goes out. Answers False, and gives the count back, at the cap."""
    from acb_common.tenant_redis import organization_scope

    with organization_scope(org):
        redis = _redis()
        k = _key(namespace, day)
        count = int(await redis.incr(k, 1))
        await redis.expire(k, ttl_s)
        if count > cap:
            await redis.decrby(k, 1)
            return False
    return True


__all__ = ["TTL_S", "next_utc_day", "reserve", "used", "utc_date"]
