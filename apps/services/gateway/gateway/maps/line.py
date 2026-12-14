"""The line of a route: the polyline codec and the simplification (STU-MAPS MAPS-2 D4, task 6250).

Spec: ``project-docs/specs/ai_studio_rows/STU-MAPS.md``, MAPS-2 D4 and D8.

* :func:`decode` and :func:`encode` are the twin of ``decodeLine`` and ``encodeLine`` of
  ``workbench/control_plane/src/lib/maps/geo.ts`` (11c): an encoded polyline of precision 5,
  as ``[lng, lat]`` pairs. One test vector holds the two equal (``test_maps_route.py``).
* :func:`fit` makes a line simpler (Douglas-Peucker) until its text fits in
  :data:`MAX_LINE_CHARS`, so a ``longText`` field holds it. It keeps only points of the line
  that it got, so each point of the result is on that line. The tolerance stays at
  :data:`FAITHFUL_M` or less while the line fits at that tolerance.

The module is pure. It reads no setting and opens no socket. The route runs :func:`fit` in a
thread (``asyncio.to_thread``), because a long line costs CPU: about 0.2 s for 50,000 points on
2026-12-13. :data:`DP_BUDGET` bounds the work. Past it, the line keeps every k-th point.

Fence: ``tests/unit/test_maps_route.py``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

__all__ = ["DP_BUDGET", "FAITHFUL_M", "MAX_LINE_CHARS", "LineError", "decode", "encode", "fit"]

#: The longest text of a line (MAPS-2 D4). A ``longText`` field holds 20,000 characters.
MAX_LINE_CHARS = 16_000
#: The tolerance, in metres, that keeps the line within 50 m of the line of the provider
#: (MAPS-2 done-when 3). A longer line takes a larger tolerance only when it does not fit.
FAITHFUL_M = 50.0
#: The most steps of the inner loop of one Douglas-Peucker pass. A road line of 250,000
#: points needs about 4,000,000. A line past the budget keeps every k-th point.
DP_BUDGET = 4_000_000

_SCALE = 1e5


class LineError(ValueError):
    """A line text that is not an encoded polyline of precision 5."""


def decode(line: str) -> list[tuple[float, float]]:
    """An encoded polyline (precision 5) to ``(lng, lat)`` pairs. A bad text raises
    :class:`LineError`, so a broken answer of a provider never draws half a line."""
    out: list[tuple[float, float]] = []
    i = 0
    n = len(line)
    lat = 0
    lng = 0
    while i < n:
        values: list[int] = []
        for _ in range(2):
            shift = 0
            result = 0
            while True:
                if i >= n:
                    raise LineError("the line ends inside a number")
                b = ord(line[i]) - 63
                i += 1
                if b < 0 or b > 63:
                    raise LineError("the line holds a character outside the code")
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
                if shift > 30:
                    raise LineError("a number of the line is too long")
            values.append(~(result >> 1) if result & 1 else result >> 1)
        lat += values[0]
        lng += values[1]
        out.append((lng / _SCALE, lat / _SCALE))
    return out


def _put(out: list[str], v: int) -> None:
    n = ~(v << 1) if v < 0 else v << 1
    while n >= 0x20:
        out.append(chr((0x20 | (n & 0x1F)) + 63))
        n >>= 5
    out.append(chr(n + 63))


def encode(points: Sequence[tuple[float, float]]) -> str:
    """``(lng, lat)`` pairs to an encoded polyline (precision 5). The inverse of :func:`decode`."""
    out: list[str] = []
    last_lat = 0
    last_lng = 0
    for lng, lat in points:
        la = round(lat * _SCALE)
        lo = round(lng * _SCALE)
        _put(out, la - last_lat)
        _put(out, lo - last_lng)
        last_lat = la
        last_lng = lo
    return "".join(out)


def _importance(points: Sequence[tuple[float, float]], budget: int) -> list[float] | None:
    """For each point, the largest tolerance in metres at which Douglas-Peucker keeps it. The
    two ends get ``inf``. A point is kept at tolerance ``t`` when its value is more than ``t``.
    None when the pass needs more than *budget* steps.

    The distance is on a flat plane at the mean latitude of the line, which is close enough
    for a road. The value of a point is the smaller of its own distance and the value of the
    split above it, so the kept set at any tolerance is one pass of the classic method."""
    n = len(points)
    lat0 = math.radians(sum(p[1] for p in points) / n)
    kx = 111_320.0 * math.cos(lat0)
    ky = 110_540.0
    xs = [p[0] * kx for p in points]
    ys = [p[1] * ky for p in points]
    imp = [0.0] * n
    imp[0] = imp[-1] = math.inf
    stack: list[tuple[int, int, float]] = [(0, n - 1, math.inf)]
    steps = 0
    while stack:
        a, b, cap = stack.pop()
        if b - a < 2:
            continue
        steps += b - a - 1
        if steps > budget:
            return None
        ax, ay, bx, by = xs[a], ys[a], xs[b], ys[b]
        dx = bx - ax
        dy = by - ay
        seg = dx * dx + dy * dy
        best = -1.0
        at = a + 1
        for i in range(a + 1, b):
            px = xs[i] - ax
            py = ys[i] - ay
            if seg == 0.0:
                d = px * px + py * py
            else:
                t = (px * dx + py * dy) / seg
                if t <= 0.0:
                    d = px * px + py * py
                elif t >= 1.0:
                    ex = xs[i] - bx
                    ey = ys[i] - by
                    d = ex * ex + ey * ey
                else:
                    c = px * dy - py * dx
                    d = c * c / seg
            if d > best:
                best = d
                at = i
        value = min(math.sqrt(best), cap)
        imp[at] = value
        stack.append((a, at, value))
        stack.append((at, b, value))
    return imp


def _decimate(points: Sequence[tuple[float, float]], max_chars: int) -> str:
    """Keep every k-th point and the two ends, with the least k whose text fits. The rescue
    of a line past :data:`DP_BUDGET`."""
    k = 2
    while True:
        kept = list(points[::k])
        if kept[-1] != points[-1]:
            kept.append(points[-1])
        text = encode(kept)
        if len(text) <= max_chars or len(kept) <= 2:
            return text
        k *= 2


def fit(points: Sequence[tuple[float, float]], max_chars: int = MAX_LINE_CHARS,
        budget: int = DP_BUDGET) -> tuple[str, float]:
    """The encoded line of *points* that fits in *max_chars*, and the tolerance in metres that
    it took (0 when the whole line fits, ``inf`` for the rescue of :func:`_decimate`).

    The result keeps only points of *points*, in order, with both ends. The tolerance is the
    least value of the method whose line fits."""
    if len(points) < 2:
        raise LineError("a line needs two points")
    whole = encode(points)
    if len(whole) <= max_chars:
        return whole, 0.0
    imp = _importance(points, budget)
    if imp is None:
        return _decimate(points, max_chars), math.inf
    levels = sorted({v for v in imp if v != math.inf})

    def at(tol: float) -> str:
        return encode([p for p, v in zip(points, imp, strict=True) if v > tol])

    # The least tolerance whose line fits. A larger tolerance keeps fewer points, so a
    # binary search over the levels finds it.
    lo, hi = 0, len(levels) - 1
    best = at(levels[hi]) if levels else encode([points[0], points[-1]])
    best_tol = levels[hi] if levels else math.inf
    while lo <= hi:
        mid = (lo + hi) // 2
        text = at(levels[mid])
        if len(text) <= max_chars:
            best, best_tol = text, levels[mid]
            hi = mid - 1
        else:
            lo = mid + 1
    return best, best_tol
