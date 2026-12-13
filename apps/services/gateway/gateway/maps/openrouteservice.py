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

The module reads one setting, ``MAPS_ORS_API_KEY`` (:func:`api_key`). The fence replaces
:func:`gateway.outbound_guard.request_https` with a fake, so no test calls the service.

Fence: ``tests/unit/test_maps_route.py``.
"""

from __future__ import annotations

import asyncio
import json
import math
import unicodedata
from datetime import UTC, datetime
from typing import Any

import httpx
from acb_common import get_logger

from gateway import outbound_guard
from gateway.maps import line as route_line

__all__ = [
    "ATTRIBUTION",
    "HOST",
    "MAX_ANSWER_BYTES",
    "MAX_STEPS",
    "MAX_TEXT",
    "PROFILES",
    "PROVIDER",
    "TIMEOUT_S",
    "RouteFailed",
    "api_key",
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


class RouteFailed(Exception):
    """A lookup that gave no route.

    ``kind`` is one of ``no_route``, ``too_long``, ``busy``, ``unavailable`` and ``upstream``.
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

    Raises :class:`RouteFailed` for each answer that is not a route. Logs the status only."""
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
        raise RouteFailed("unavailable", refund=True, status=status)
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
