"""The two process budgets of the map routes (STU-MAPS MAPS-CAP, task 6292).

The tile routes run in the one uvicorn process of the gateway, with no
``--workers``. The cap of a member (1,200 a minute) and the cap of an org
(3,600 a minute) bound one member and one org. Neither bounds the sum, so with
``MAPS_ORGS`` on ``*`` and an open sign-up, a few orgs at their cap could fill
the process for every tenant. Two budgets bound the sum, each one second long.

**The cost is in the leaf miss.** Measured on 2026-12-13 (this PC, fixture and a
synthetic leaf of 4,096 entries): a miss that parses a leaf costs 7.8 ms, and a
hit that reads and unzips a tile costs 0.7 ms (93 KB) to 1.7 ms (251 KB).

* :data:`LEAF_BUDGET`: 25 leaf parses a second, for the whole process. 25 x
  7.8 ms = 195 ms, so 20% of one core. ``street_map`` calls :func:`take_leaf`
  where it parses a leaf, and a spent budget means no parse. A view at zoom 15
  needs 1 to 3 leaves, so the budget allows 10 to 25 new views a second across
  all orgs. A hostile walk over many leaves is bounded here, for any number of
  orgs.
* :data:`CEILING`: 300 calls a second, over both routes. 300 x 0.7 ms = 21%
  of one core on small hits, and 300 x 1.7 ms = 51% on the largest. A pan inside
  known leaves rides this looser total, and a page that opens 20 to 30 tiles
  passes for ten pages in a second.

**Why process memory, not Redis.** Each budget guards the CPU of ONE process,
so the count belongs to that process. A counter in Redis would add a round trip
to each call, and ``acb_common.tenant_redis`` refuses a key with no tenant (R5).
Each counter holds two numbers. It holds no org, no member and no address.

**The order.** The route calls :func:`take` only after the cap of the member and
the cap of the org let the call pass, so a call that those caps refuse never
spends a budget. The leaf budget comes last, at the parse.

Fence: ``tests/unit/test_maps_process_cap.py``.
"""

from __future__ import annotations

import math
import threading
import time

__all__ = ["CEILING", "LEAF_BUDGET", "reset", "take", "take_leaf"]

#: Calls in one second, for the whole process, over both routes together.
CEILING = 300

#: Leaf directory parses in one second, for the whole process.
LEAF_BUDGET = 25

_lock = threading.Lock()
_state: dict[str, int] = {"call_s": -1, "calls": 0, "leaf_s": -1, "leaves": 0}


def _spend(second_key: str, count_key: str, limit: int) -> int:
    """Count one in a fixed window of one second. 0 when it may pass, else the
    seconds to wait. A lock holds the count, because the leaf reads run in threads."""
    at = time.time()
    second = int(at)
    with _lock:
        if _state[second_key] != second:
            _state[second_key], _state[count_key] = second, 0
        _state[count_key] += 1
        if _state[count_key] > limit:
            return max(1, math.ceil(second + 1 - at))
    return 0


def take() -> int:
    """Count one call against :data:`CEILING`. 0 when it may pass, else the wait."""
    return _spend("call_s", "calls", CEILING)


def take_leaf() -> int:
    """Count one leaf parse against :data:`LEAF_BUDGET`. 0 when it may pass."""
    return _spend("leaf_s", "leaves", LEAF_BUDGET)


def reset() -> None:
    """Forget the counts. For tests."""
    with _lock:
        _state.update(call_s=-1, calls=0, leaf_s=-1, leaves=0)
