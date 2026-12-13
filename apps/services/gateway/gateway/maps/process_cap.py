"""The ceiling of the map routes for the whole gateway process (STU-MAPS MAPS-CAP, task 6292).

The tile routes run in the one uvicorn process of the gateway, with no
``--workers``. A leaf directory that the LRU does not hold costs about 10 ms of
pure Python under the GIL. The cap of a member (1,200 a minute) and the cap of
an org (3,600 a minute) bound one member and one org. Neither bounds the sum, so
with ``MAPS_ORGS`` on ``*`` and an open sign-up, a few orgs at their cap could
fill the process for every tenant. This ceiling bounds the sum.

**The ceiling.** :data:`CEILING` calls in each second, for the whole process.
Measured on 2026-12-13 (this PC, fixture and a synthetic leaf of 4,096 entries):
a miss that parses a leaf costs 7.8 ms, and a hit that reads and unzips a
tile costs 0.7 to 1.7 ms (93 to 251 KB). At 50 calls a second:

* all hits: 50 x 1.7 ms = 85 ms, so 9% of one core;
* one call in ten is a miss: 50 x (1.7 + 0.1 x 7.8) = 124 ms, so 12%;
* each call a miss (a hostile walk over 50 leaves a second): 50 x 9.5 ms =
  475 ms, so 48% of one core. Only a member who walks the whole file can do
  this, and the cap of the member (20 a second) needs three such members.

A lower ceiling would hold the worst case under 25%, but it would refuse real
pages: one page opens 20 to 30 tiles at once.

**Why process memory, not Redis.** The ceiling guards the CPU of ONE process,
so the count belongs to that process. Two gateway processes would each guard
their own GIL. A counter in Redis would add a round trip to each call, and
``acb_common.tenant_redis`` refuses a key with no tenant (R5). The counter holds
a number and a second. It holds no org, no member and no address, so it leaks no
data of a tenant, and it is not a key.

**The order.** The route calls :func:`take` only after the cap of the member and
the cap of the org let the call pass. So a call that those caps refuse never
spends the ceiling, and one member who floods the route cannot drain it.

Fence: ``tests/unit/test_maps_process_cap.py``.
"""

from __future__ import annotations

import math
import time

__all__ = ["CEILING", "reset", "take"]

#: Calls in one second, for the whole process, over both routes together.
CEILING = 50

_second: int = -1
_count: int = 0


def take() -> int:
    """Count one call. Return 0 when it may pass, or the seconds to wait.

    A fixed window of one second. There is no await in it, so the event loop
    cannot split a count."""
    global _second, _count
    at = time.time()
    second = int(at)
    if second != _second:
        _second, _count = second, 0
    _count += 1
    if _count > CEILING:
        return max(1, math.ceil(second + 1 - at))
    return 0


def reset() -> None:
    """Forget the count. For tests."""
    global _second, _count
    _second, _count = -1, 0
