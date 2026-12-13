"""The process budgets of the map routes (STU-MAPS MAPS-CAP, task 6292).

The gateway runs ONE uvicorn process (no ``--workers``,
``deploy/hostinger/acb-gateway.service`` and its drop-in
``acb-gateway.service.d/50-hardening.conf``), so these are the bounds of the
whole gateway. With N workers each budget is N times larger, because each
worker counts its own. ``WEB_CONCURRENCY`` above 1 makes N workers too. The
fence ``test_the_gateway_unit_runs_one_process_for_the_hello_rule`` in
``tests/unit/test_sandbox_broker_socket.py`` reads the unit and each drop-in
for both. It cannot read the ``EnvironmentFile`` of the unit
(``/opt/acb/app/.env``), because that file is only on the box. That is a known
gap.

The cap of a member (1,200 a minute) and the cap of an org (3,600 a minute)
bound one member and one org. Neither bounds the sum. They count in fixed
windows of 60 s (``door_limiter``), so a burst is legal: one member may send
its 1,200 calls at once, 300 a second for 4 s, and an org of three members for
12 s. A minute edge doubles both. So with ``MAPS_ORGS`` on ``*`` and an open
sign-up, one org could fill the process for every tenant. The budgets below
bound the sum, each one second long, and each has a share for each org.

**The cost is in the leaf miss.** Measured on 2026-12-13 (this PC, fixture and a
synthetic leaf of 4,096 entries): a miss that parses a leaf costs 7.8 ms, and a
hit that reads and unzips a tile costs 0.7 ms (93 KB) to 1.7 ms (251 KB).

* :data:`CEILING`: 300 calls a second, over both routes. 300 x 0.7 ms = 21%
  of one core on small hits, and 300 x 1.7 ms = 51% on the largest. A pan inside
  known leaves rides this looser total.
* :data:`CEILING_SHARE`: 100 of those 300, for each org in each second (fix
  round 2). With no share, the burst of one member filled the ceiling for 4 s.
  Each other org then got 429 for its hits, its 304s and its boundary files,
  and its one retry after 1 s got 429 again. With the share, one org takes at
  most 100 (33%). Two orgs at their share leave 100, and it takes three orgs to
  take all 300. So the cost to starve the others goes from one org to three. A
  page opens 20 to 30 tiles, so 100 lets one org open 3 to 5 pages in the same
  second. This number comes from that count of a page, not from a live load.
* :data:`LEAF_BUDGET`: 25 leaf parses a second, for the whole process. 25 x
  7.8 ms = 195 ms, so 20% of one core. ``street_map`` calls :func:`take_leaf`
  where it parses a leaf, and a spent budget means no parse. A view at zoom 15
  needs 1 to 3 leaves, so the budget allows 10 to 25 new views a second across
  all orgs.
* :data:`LEAF_SHARE`: 6 of those 25, for each org in each second (fix round 1).
  Inside its call share, one org can cause up to 100 misses a second. With no
  share, it spends all 25 in the first part of each second, and the cold tile
  of each other org gets 429 again on its one retry. With the share, one org
  takes at most 6 (24%). Four orgs at their share take 24 and leave 1, and it
  takes five orgs to take all 25. So the cost to starve the others goes from
  one org to five. The share allows 2 to 6 new views a second for each org.

**A share is a cap, not a reserve.** It stops one org from taking more than
its share. It does not keep a part free for each org. So the orgs above (three
for the calls, five for the leaves) at their share can still fill a budget.

**The LRU has no share of its own.** One org now puts at most 6 new leaves a
second into the LRU of 64, so it flushes the LRU in 10.7 s (64 / 6), not in
2.6 s (64 / 25). An org whose leaf went out parses it again from its own share,
which no other org can spend.

**Why process memory, not Redis.** Each budget guards the CPU of ONE process,
so the count belongs to that process. A counter in Redis would add a round trip
to each call, and ``acb_common.tenant_redis`` refuses a key with no tenant (R5).
The two counts are numbers only. Each share is a map of org id to count. The
first count of a later second empties it, and only a count that passes adds an
org. So a share holds the orgs of one second: at most :data:`CEILING` for the
calls and :data:`LEAF_BUDGET` for the leaves. It holds no member and no address.

**The clock.** :data:`_clock` is ``time.monotonic``. Each count reads it inside
the lock, and a window never moves back.

**The log.** :func:`refused` counts each refusal by its kind, and gives the
count to log at most once a second for each kind. The route writes one line
``maps.process_busy`` with the kind and that count, and no org.

**The order.** The route calls :func:`take` only after the cap of the member and
the cap of the org let the call pass, so a call that those caps refuse never
spends a budget. The leaf budget comes last, at the parse.

Fence: ``tests/unit/test_maps_process_cap.py``.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable

__all__ = [
    "CEILING",
    "CEILING_SHARE",
    "LEAF_BUDGET",
    "LEAF_SHARE",
    "REFUSED_CALLS",
    "REFUSED_CALL_SHARE",
    "REFUSED_LEAF",
    "REFUSED_LEAF_SHARE",
    "refused",
    "reset",
    "take",
    "take_leaf",
]

#: Calls in one second, for the whole process, over both routes together.
CEILING = 300

#: Calls in one second, for one org, inside :data:`CEILING`.
CEILING_SHARE = 100

#: Leaf directory parses in one second, for the whole process.
LEAF_BUDGET = 25

#: Leaf directory parses in one second, for one org, inside :data:`LEAF_BUDGET`.
LEAF_SHARE = 6

#: The kinds of a refusal: the ceiling of the process, the call share of one
#: org, the leaf budget of the process, and the leaf share of one org. Only
#: these go into the log line.
REFUSED_CALLS = "calls"
REFUSED_CALL_SHARE = "call_share"
REFUSED_LEAF = "leaf"
REFUSED_LEAF_SHARE = "leaf_share"
_KINDS = frozenset({REFUSED_CALLS, REFUSED_CALL_SHARE, REFUSED_LEAF, REFUSED_LEAF_SHARE})

#: The share key of a count with no org. Only a direct call (a test) has none.
#: The route always passes the org of the session.
_NO_ORG = "-"

#: The clock of each window. A name of this module, so a test that moves
#: ``time.monotonic`` cannot move a window into the future.
_clock: Callable[[], float] = time.monotonic

_lock = threading.Lock()
_state: dict[str, int] = {"call_s": -1, "calls": 0, "leaf_s": -1, "leaves": 0}
_call_shares: dict[str, int] = {}
_leaf_shares: dict[str, int] = {}
_pending: dict[str, int] = {}
_last_line: dict[str, float] = {}


def _roll(second_key: str, count_key: str, second: int) -> bool:
    """Start a new window when *second* is past the window. True when it did.
    The window never moves back. The caller holds the lock."""
    if second <= _state[second_key]:
        return False
    _state[second_key], _state[count_key] = second, 0
    return True


def _wait(at: float, second_key: str) -> int:
    """The seconds to wait for the next window, at least 1."""
    return max(1, math.ceil(_state[second_key] + 1 - at))


def _spend(window: str, count: str, shares: dict[str, int], org: str | None,
           budget: int, share: int, kinds: tuple[str, str]) -> tuple[int, str]:
    """Count one for *org* in a budget of one second with a share for each org.

    ``(0, "")`` when it may pass, else the wait and the kind: ``kinds[1]`` when
    the org spent its share, and ``kinds[0]`` when the process spent the budget.
    A refusal spends nothing from this budget or this share, so an org past its
    share never takes from the budget of the others. The caller passes the numbers at each call, so a test
    may change them."""
    key = org or _NO_ORG
    with _lock:
        at = _clock()
        if _roll(window, count, math.floor(at)):
            shares.clear()
        if shares.get(key, 0) >= share:
            return _wait(at, window), kinds[1]
        if _state[count] >= budget:
            return _wait(at, window), kinds[0]
        _state[count] += 1
        shares[key] = shares.get(key, 0) + 1
    return 0, ""


def take(org: str | None) -> tuple[int, str]:
    """Count one call for *org* against :data:`CEILING` and
    :data:`CEILING_SHARE`. ``(0, "")`` when it may pass, else the wait and the
    kind (:data:`REFUSED_CALL_SHARE` or :data:`REFUSED_CALLS`)."""
    return _spend("call_s", "calls", _call_shares, org, CEILING, CEILING_SHARE,
                  (REFUSED_CALLS, REFUSED_CALL_SHARE))


def take_leaf(org: str | None) -> tuple[int, str]:
    """Count one leaf parse for *org* against :data:`LEAF_BUDGET` and
    :data:`LEAF_SHARE`. ``(0, "")`` when it may pass, else the wait and the
    kind (:data:`REFUSED_LEAF_SHARE` or :data:`REFUSED_LEAF`)."""
    return _spend("leaf_s", "leaves", _leaf_shares, org, LEAF_BUDGET, LEAF_SHARE,
                  (REFUSED_LEAF, REFUSED_LEAF_SHARE))


def refused(kind: str) -> int:
    """Count one refusal of *kind*. The count to log when a line is due, else 0.

    A line is due at most once a second for each kind. Its count holds each
    refusal since the line before, this one too. So the first line of a burst
    says 1, and the rest of the burst goes into the next line, however late."""
    if kind not in _KINDS:
        raise ValueError(kind)
    with _lock:
        at = _clock()
        _pending[kind] = _pending.get(kind, 0) + 1
        if at - _last_line.get(kind, -math.inf) < 1.0:
            return 0
        _last_line[kind] = at
        return _pending.pop(kind)


def reset() -> None:
    """Forget the counts. For tests."""
    with _lock:
        _state.update(call_s=-1, calls=0, leaf_s=-1, leaves=0)
        _call_shares.clear()
        _leaf_shares.clear()
        _pending.clear()
        _last_line.clear()
