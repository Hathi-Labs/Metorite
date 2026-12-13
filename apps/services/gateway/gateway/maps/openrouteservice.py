"""The adapter of hosted openrouteservice (STU-MAPS MAPS-2 D2 to D5, task 6250).

Spec: ``project-docs/specs/ai_studio_rows/STU-MAPS.md``, MAPS-2. The owner said yes to the
exception of CRX rule 6 (Q-MAPS-4, answer ``1ea555df``): hosted openrouteservice of HeiGIT
serves the routes until our own router (MAPS-6).

* **What leaves.** Only the coordinates of the points and the profile. No address, no name
  and no record text. The points go in the JSON body of a POST, never in a URL.
* **The one host.** :data:`HOST`, as the official client ``openrouteservice-py`` names it
  since 2026-11-12. The key goes in the header ``Authorization``. The live call of done-when
  11 proves the host, the header and the field names.
* **The call.** :func:`gateway.outbound_guard.request_https`, with a cap of
  :data:`MAX_ANSWER_BYTES` and :data:`TIMEOUT_S`. ``request_https`` has no list of hosts. It
  takes https on port 443 to a public address only, and it follows no redirect.
* **The answer.** :func:`parse` maps the JSON answer to the one result of D4. It reads the
  error codes of the provider (2004, 2009 and 2010), never the text of an error, because
  that text can hold the coordinates. No log line holds a coordinate, the key or the body.
* **What the route counts.** :class:`RouteFailed` says whether the count of the day goes
  back (``refund``). It goes back for a 429, a 5xx, a 401 or a 403, a timeout and a
  transport fault: the provider gave no route for a reason of its own.

**The guard of the one key (fix round 1).** One key serves every org: 2,000 directions a day
and 40 a minute. :class:`KeyGuard` holds the whole gateway process under :data:`KEY_MINUTE_CAP`
and :data:`KEY_DAY_CAP` (a little under the plan), and refuses past them with no call. After a
401 or a 403 of the service it opens a breaker: no call for :data:`BREAKER_S`, or until the next
UTC day for a 403 (the daily quota). The guard holds counts and times only, no tenant data, so
it needs no Redis key across orgs. ⚠️ The gateway runs ONE process
(``deploy/hostinger/acb-gateway.service.d/50-hardening.conf``, no ``--workers``). N workers
would each hold a guard, and multiply its limits by N.

The module reads one setting, ``MAPS_ORS_API_KEY`` (:func:`api_key`). The fence replaces
:func:`gateway.outbound_guard.request_https` with a fake, so no test calls the service.

Fence: ``tests/unit/test_maps_route.py``.
"""

from __future__ import annotations

import asyncio
import json
import math
import time
import unicodedata
from collections import deque
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from acb_common import get_logger

from gateway import outbound_guard
from gateway.maps import line as route_line

__all__ = [
    "ATTRIBUTION",
    "BREAKER_S",
    "HOST",
    "KEY_DAY_CAP",
    "KEY_MINUTE_CAP",
    "MAX_ANSWER_BYTES",
    "MAX_STEPS",
    "MAX_TEXT",
    "PROFILES",
    "PROVIDER",
    "TIMEOUT_S",
    "KeyGuard",
    "RouteFailed",
    "api_key",
    "key_guard",
    "lookup",
    "parse",
    "request_body",
    "url_for",
]

_log = get_logger("gateway.maps.openrouteservice")

#: The one host of the service (MAPS-2 D2).
HOST = "api.heigit.org"
#: The path of a directions request. The answer is JSON, with the line as an encoded polyline.
PATH = "/openrouteservice/v2/directions/{profile}/json"
#: Our profile to the profile of the service (MAPS-2 D3). Each costs one lookup.
PROFILES: dict[str, str] = {"car": "driving-car", "bike": "cycling-regular", "walk": "foot-walking"}
#: The answer cap. A route answer is larger than the 64 KiB default of the guard.
MAX_ANSWER_BYTES = 2 * 1024 * 1024
#: The time cap of one call, the lookup of the host included.
TIMEOUT_S = 15.0
#: The source of the result (D4).
PROVIDER = "openrouteservice"
#: The credit of each route. A constant: no text of the provider goes into it.
ATTRIBUTION = "Route by openrouteservice (HeiGIT), OpenStreetMap contributors"
#: The most steps of a result (D4).
MAX_STEPS = 200
#: The longest step text or road name. Each one is outside text (OpenStreetMap).
MAX_TEXT = 200
#: The wait of a 429 of the provider with no usable ``Retry-After``, in seconds.
DEFAULT_RETRY_S = 60
#: The error codes of the service that mean "no route here" (no road near a point, or no route).
NO_ROUTE_CODES = frozenset({2009, 2010})
#: The error code of the service for a request past its limits, such as 6,000 km.
TOO_LONG_CODE = 2004
#: The calls of the whole process to the key in any 60 seconds: the 40 a minute of the plan.
KEY_MINUTE_CAP = 40
#: The calls of the whole process to the key in one UTC day, a little under the 2,000 of the
#: plan. The day of the plan is 24 hours from its first request, so the margin covers the drift.
KEY_DAY_CAP = 1_900
#: The time of the breaker after a 401 of the service (a refused key), in seconds.
BREAKER_S = 15 * 60


class RouteFailed(Exception):
    """A lookup that gave no route.

    ``kind`` is one of ``no_route``, ``too_long``, ``busy``, ``used_up``, ``unavailable``,
    ``unavailable_today`` and ``upstream``.
    ``refund`` is True when the count of the day goes back. ``retry_after`` is the wait of a
    429, in seconds. ``status`` is the HTTP status of the provider, when it answered. No field
    holds a coordinate or text of the provider."""

    def __init__(self, kind: str, *, refund: bool, retry_after: int | None = None,
                 status: int | None = None) -> None:
        super().__init__(kind)
        self.kind = kind
        self.refund = refund
        self.retry_after = retry_after
        self.status = status


def _clock() -> float:
    """Now, in seconds. A test replaces it."""
    return time.time()


def _seconds_to_next_day(now_s: float) -> int:
    moment = datetime.fromtimestamp(now_s, UTC)
    midnight = (moment + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, math.ceil((midnight - moment).total_seconds()))


class KeyGuard:
    """The guard of the one key for this process: the minute cap, the day cap and the breaker.

    :meth:`take` counts one call, or gives the :class:`RouteFailed` of a refusal and counts
    nothing. :meth:`trip` opens the breaker after a 401 or a 403 of the service."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.minute: deque[float] = deque()
        self.day = ""
        self.day_count = 0
        self.open_until = 0.0
        self.open_kind = ""

    def take(self, now_s: float) -> RouteFailed | None:
        if now_s < self.open_until:
            return RouteFailed(self.open_kind, refund=True, retry_after=max(1, math.ceil(self.open_until - now_s)))
        day = datetime.fromtimestamp(now_s, UTC).strftime("%Y-%m-%d")
        if day != self.day:
            self.day, self.day_count = day, 0
        while self.minute and self.minute[0] <= now_s - 60:
            self.minute.popleft()
        if self.day_count >= KEY_DAY_CAP:
            return RouteFailed("used_up", refund=True, retry_after=_seconds_to_next_day(now_s))
        if len(self.minute) >= KEY_MINUTE_CAP:
            return RouteFailed("busy", refund=True, retry_after=max(1, math.ceil(self.minute[0] + 60 - now_s)))
        self.minute.append(now_s)
        self.day_count += 1
        return None

    def trip(self, status: int, now_s: float) -> str:
        """Open the breaker, and give the kind of its refusal. A 403 is the daily quota of the
        key, so the breaker stays open until the next UTC day, and at least :data:`BREAKER_S`."""
        if status == 403:
            self.open_until = now_s + max(BREAKER_S, _seconds_to_next_day(now_s))
            self.open_kind = "unavailable_today"
        else:
            self.open_until = now_s + BREAKER_S
            self.open_kind = "unavailable"
        return self.open_kind


#: The one guard of the key in this process.
_GUARD = KeyGuard()


def key_guard() -> KeyGuard:
    """The guard of the key in this process."""
    return _GUARD


def api_key() -> str:
    """``MAPS_ORS_API_KEY``, trimmed. Empty when the box has no key."""
    from acb_common import get_settings

    try:
        return str(getattr(get_settings(), "maps_ors_api_key", "") or "").strip()
    except Exception:  # a fault of the settings read reads as no key
        return ""


def url_for(profile: str) -> str:
    """The URL of a directions request for one of :data:`PROFILES`."""
    return f"https://{HOST}{PATH.format(profile=PROFILES[profile])}"


def request_body(points: list[tuple[float, float]]) -> dict[str, Any]:
    """The JSON body: the points as ``[lng, lat]``, the order of the service. No elevation, so
    the line is a standard polyline."""
    return {
        "coordinates": [[lng, lat] for lat, lng in points],
        "instructions": True,
        "instructions_format": "text",
        "language": "en",
        "units": "m",
        "geometry": True,
        "elevation": False,
    }


def _retry_after(headers: httpx.Headers) -> int:
    raw = (headers.get("Retry-After") or "").strip()
    if raw.isdigit():
        return max(1, min(int(raw), 3600))
    return DEFAULT_RETRY_S


def _error_code(body: bytes) -> int | None:
    """The number of the error of the service, never its text."""
    try:
        data = json.loads(body)
    except ValueError:
        return None
    err = data.get("error") if isinstance(data, dict) else None
    code = err.get("code") if isinstance(err, dict) else None
    return code if isinstance(code, int) and not isinstance(code, bool) else None


def _text(value: Any) -> str:
    """One step text or road name: a string with no control character and no format character
    (such as a bidi override, which can turn the words around), at most :data:`MAX_TEXT`."""
    if not isinstance(value, str):
        return ""
    plain = "".join(" " if unicodedata.category(ch) in ("Cc", "Cf") else ch
                    for ch in unicodedata.normalize("NFC", value))
    return " ".join(plain.split())[:MAX_TEXT]


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value) or value < 0:
        return 0.0
    return float(value)


def _bbox(raw: Any, points: list[tuple[float, float]]) -> list[float]:
    """``[west, south, east, north]``: the box of the service, or the box of the line."""
    if (isinstance(raw, list) and len(raw) == 4
            and all(isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) for v in raw)):
        return [float(v) for v in raw]
    lngs = [p[0] for p in points]
    lats = [p[1] for p in points]
    return [min(lngs), min(lats), max(lngs), max(lats)]


def _now_text(now: datetime) -> str:
    return now.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse(body: bytes, now: datetime) -> dict[str, Any]:
    """The result of D4 from a JSON answer of 200. A bad answer raises :class:`RouteFailed`
    ``upstream``. The line becomes simpler until it fits (:func:`gateway.maps.line.fit`).

    This runs in a thread: the decode and the simplification of a long line cost CPU."""
    try:
        data = json.loads(body)
        route = data["routes"][0]
        geometry = route["geometry"]
        if not isinstance(geometry, str) or not geometry:
            raise TypeError("no line")
        points = route_line.decode(geometry)
        if len(points) < 2:
            raise TypeError("a line of one point")
        summary = route.get("summary") or {}
        segments = route.get("segments") or []
        if not isinstance(summary, dict) or not isinstance(segments, list):
            raise TypeError("a bad summary")
        legs = []
        steps = []
        for seg in segments:
            if not isinstance(seg, dict):
                raise TypeError("a bad segment")
            legs.append({"distance_m": round(_number(seg.get("distance"))),
                         "duration_s": round(_number(seg.get("duration")))})
            for step in seg.get("steps") or []:
                if len(steps) >= MAX_STEPS:
                    break
                if not isinstance(step, dict):
                    continue
                road = _text(step.get("name"))
                steps.append({
                    "text": _text(step.get("instruction")),
                    "road": "" if road == "-" else road,
                    "distance_m": round(_number(step.get("distance"))),
                    "duration_s": round(_number(step.get("duration"))),
                })
        text, _tolerance = route_line.fit(points)
    except (KeyError, IndexError, TypeError, ValueError):
        raise RouteFailed("upstream", refund=False) from None
    return {
        "distance_m": round(_number(summary.get("distance"))),
        "duration_s": round(_number(summary.get("duration"))),
        "line": text,
        "bbox": _bbox(route.get("bbox"), points),
        "legs": legs,
        "steps": steps,
        "provider": PROVIDER,
        "at": _now_text(now),
        "attribution": ATTRIBUTION,
    }


async def lookup(points: list[tuple[float, float]], profile: str, key: str, now: datetime) -> dict[str, Any]:
    """One route from the service. *points* are ``(lat, lng)`` at 6 decimals, 2 to 25 of them,
    checked by the route. *key* is :func:`api_key`, never empty here.

    Raises :class:`RouteFailed` for each answer that is not a route. Logs the status only.
    The guard of the key runs first: past its caps, or with its breaker open, no call goes."""
    refused = _GUARD.take(_clock())
    if refused is not None:
        _log.warning("maps.route_key_guard", kind=refused.kind)
        raise refused
    try:
        answer = await outbound_guard.request_https(
            "POST", url_for(profile),
            headers={"Authorization": key, "Content-Type": "application/json",
                     "Accept": "application/json"},
            json=request_body(points), max_bytes=MAX_ANSWER_BYTES, total_s=TIMEOUT_S)
    except outbound_guard.OutboundRefused as exc:
        # The reason only: it never holds the path, the body or the key.
        _log.warning("maps.route_refused", reason=exc.reason)
        raise RouteFailed("upstream", refund=True) from None
    except (httpx.HTTPError, OSError) as exc:
        _log.warning("maps.route_transport", error=type(exc).__name__)
        raise RouteFailed("upstream", refund=True) from None
    status = answer.status_code
    if status == 200:
        if answer.cut:
            raise RouteFailed("too_long", refund=False, status=status)
        return await asyncio.to_thread(parse, answer.body, now)
    _log.warning("maps.route_status", status=status)
    if status == 429:
        raise RouteFailed("busy", refund=True, retry_after=_retry_after(answer.headers), status=status)
    if status in (401, 403):
        # A refused key, or the day of the key is spent: no call goes until the breaker closes.
        raise RouteFailed(_GUARD.trip(status, _clock()), refund=True, status=status)
    if status >= 500:
        raise RouteFailed("upstream", refund=True, status=status)
    if status == 413:
        raise RouteFailed("too_long", refund=False, status=status)
    code = None if answer.cut else _error_code(answer.body)
    if code in NO_ROUTE_CODES:
        raise RouteFailed("no_route", refund=False, status=status)
    if code == TOO_LONG_CODE:
        raise RouteFailed("too_long", refund=False, status=status)
    raise RouteFailed("upstream", refund=False, status=status)
