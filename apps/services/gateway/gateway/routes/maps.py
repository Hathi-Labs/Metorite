"""``/maps`` — the tiles of our own street map and the boundary files (STU-MAPS MAPS-1a D6).

Spec: ``project-docs/specs/ai_studio_rows/STU-MAPS.md``, MAPS-1a D1, D6, D9 and
D10 (task 6249). The BFF ``src/app/api/maps/[[...path]]/route.ts`` is the one
caller. A CRM page, the chat and the lane of a screen frame all fetch the same
two paths through it.

* ``GET /maps/tiles/{z}/{x}/{y}`` — one tile of the street map, as plain bytes.
* ``GET /maps/boundary/{name}`` — one boundary file of 11c, from
  ``gateway/maps/data/``.
* ``GET /maps/{rest}`` — each other path under ``/maps``. It gets 400
  ``bad_map_request`` for an org on a flag, so no path of ``/maps`` answers 404
  for such an org.
* ``POST /maps/route`` — one road route from hosted openrouteservice (MAPS-2,
  task 6250). :func:`route` holds its checks, its caps and its answers.
* ``POST /maps/place`` — the places that one name or PIN code names, from the
  table of the gateway (MAPS-3a, task 6251). :func:`place` holds its checks.

**The checks, in this order (D10).**

1. The member. The app-wide guard answers 401 with no session.
2. The flag. With :func:`acb_common.maps_flag.tiles_on` false for the org,
   each route answers the one 404 body, before any file opens. 404 means only
   this: ``host.ts`` of the page shows "Maps are not turned on for this company".
3. The grammar (D9). A part or a path outside it gets 400 ``bad_map_request``,
   never 404, and no file opens.
4. The cap. Each member makes at most 1,200 calls a minute to the two routes
   together, and each org at most 3,600, through ``acb_common.door_limiter``.
   Past either, the answer is 429 ``maps_busy`` with ``Retry-After``. With no
   Redis, the route fails closed with 503 ``store_busy``. The org cap bounds
   the CPU that one org takes in the one gateway process: a leaf directory
   that the LRU does not hold costs 7.8 ms to parse (measured). After both
   pass, a ceiling of ``process_cap.CEILING`` (300) calls a second holds for the
   whole process, and a budget of ``process_cap.LEAF_BUDGET`` (25) leaf parses a
   second holds at the parse (MAPS-CAP, task 6292). Each org has a share of
   ``process_cap.LEAF_SHARE`` (6) of those 25, charged to the org of the
   session. Past any of them: the same 429 ``maps_busy``. They count in process
   memory. Each org also has a share of ``process_cap.CEILING_SHARE`` (100) of
   the 300 calls, because the fixed windows of ``door_limiter`` let one member
   send its minute in one burst. Only the shares hold org ids, the orgs of one
   second only. The refusals of each kind (``calls``, ``call_share``, ``leaf``,
   ``leaf_share``) give one line ``maps.process_busy`` with the kind and the
   count, at most once a second, with no org and no member.
5. The file. A tile that the file does not hold gets 204 with no body. No
   file gets 503 ``street_map_missing``. A tile past 512 KiB gets 500
   ``tile_too_large``.

Only a 200 and a 304 carry ``Cache-Control: private, max-age=86400`` and an
``ETag``. So a 404 of a flag that is off never stays in a cache after a flip.
An ``If-None-Match`` that holds the ``ETag`` gets 304 with no body, and the
tile is not read. The call still counts against the cap.

**Tenancy (R5).** The org is ``user.organization_id`` of the session, and the
member is ``user.email``. No value comes from the path, the query or a header.
Each key of the cap is ``cc:<org>:door-rl:maps:call:...`` for the member and
``cc:<org>:door-rl:maps:org:...:all`` for the org, through
``acb_common.tenant_redis``. The routes run no SQL and call no other host.

Fences: ``tests/unit/test_maps_routes.py``, ``tests/unit/test_maps_redis_keys.py``,
``tests/unit/test_maps_route.py``, ``tests/unit/test_maps_process_cap.py``,
``tests/unit/test_maps_place.py``.
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import json
import math
from datetime import UTC, datetime
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import door_limiter, get_logger, tenant_redis
from acb_common.maps_flag import place_on, route_on, tiles_on
from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse, Response
from gateway.connections import api_egress
from gateway.maps import openrouteservice, places, process_cap, street_map

__all__ = [
    "BAD",
    "BUSY",
    "CACHE_CONTROL",
    "DOOR_ID",
    "NOT_FOUND",
    "ORG_WINDOWS",
    "ROUTE_CACHE_S",
    "ROUTE_DAY_CAP",
    "ROUTE_MAX_KM",
    "ROUTE_WINDOWS",
    "STORE_BUSY",
    "WINDOWS",
    "route_request",
    "router",
    "take_call",
]

_log = get_logger("gateway.routes.maps")

router = APIRouter(prefix="/maps", tags=["maps"])

#: The one 404 body: the same bytes as a path that no route serves. So a member
#: off the flag cannot tell an org that is off from a route that is absent. Only
#: an org on neither flag gets it.
NOT_FOUND = {"detail": "Not Found"}

#: The cache rule of a 200. A tile holds no data of the org, and a new file
#: comes only with a deploy.
CACHE_CONTROL = "private, max-age=86400"

#: The door id and the action of the cap in ``door_limiter``. The keys are
#: ``cc:<org>:door-rl:maps:call:minute:<bucket>:<member hash>``.
DOOR_ID = "maps"
_ACTION = "call"

#: The cap of one member, in one org (D6): 1,200 calls a minute.
WINDOWS: tuple[door_limiter.Window, ...] = (door_limiter.Window("minute", 60, 1_200),)

#: The cap of one org (D6, fix round 1): 3,600 calls a minute, 3 times the cap of
#: a member. Its key is ``cc:<org>:door-rl:maps:org:minute:<bucket>:all``.
ORG_WINDOWS: tuple[door_limiter.Window, ...] = (door_limiter.Window("minute", 60, 3_600),)
_ORG_ACTION = "org"
_ORG_ADDR = "all"

BAD = "bad_map_request"
BAD_TEXT = "The map asked for a tile or a file outside its closed set, so the map cannot draw it."
BUSY = "maps_busy"
BUSY_TEXT = "The map asked for many tiles in a short time, so wait a moment and move the map again."
STORE_BUSY = "store_busy"
STORE_BUSY_TEXT = "The map cannot count its calls now, so try again in a moment."
MISSING_TEXT = "The street map is not on this server yet, so the map cannot draw."
TOO_LARGE_TEXT = "A tile of the street map is too large to send, so the map skips it."


def _refusal(status: int, code: str, message: str, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse({"detail": {"code": code, "message": message}}, status_code=status, headers=headers)


def _not_found() -> JSONResponse:
    return JSONResponse(NOT_FOUND, status_code=404)


def _org(user: UserContext) -> str | None:
    org = getattr(user, "organization_id", None)
    return str(org) if org else None


def _process_busy(kind: str, wait: int, busy_text: str = BUSY_TEXT) -> JSONResponse:
    """The 429 of a process budget (MAPS-CAP). One line counts the refusals of
    *kind*, at most once a second. It names no org and no member."""
    count = process_cap.refused(kind)
    if count:
        _log.warning("maps.process_busy", kind=kind, refused=count)
    return _refusal(429, BUSY, busy_text, {"Retry-After": str(wait)})


async def take_call(organization_id: str, member: str, busy_text: str = BUSY_TEXT,
                    store_text: str = STORE_BUSY_TEXT) -> JSONResponse | None:
    """Count one call against the cap of the member, then against the cap of
    the org. None when it may pass. A call that the member cap refuses does not
    count for the org.

    The org is the session's, never request input. A session with no address
    counts as one member of its org (``-``)."""
    addr = door_limiter.address_hash(DOOR_ID, member or "-")
    try:
        verdict = await door_limiter.take(organization_id, DOOR_ID, _ACTION, addr, WINDOWS)
        if verdict.allowed:
            verdict = await door_limiter.take(organization_id, DOOR_ID, _ORG_ACTION, _ORG_ADDR, ORG_WINDOWS)
    except door_limiter.LimiterUnavailable:
        _log.warning("maps.cap_unavailable")
        return _refusal(503, STORE_BUSY, store_text)
    if not verdict.allowed:
        return _refusal(429, BUSY, busy_text, {"Retry-After": str(verdict.retry_after)})
    wait, kind = process_cap.take(organization_id)
    if wait:
        return _process_busy(kind, wait, busy_text)
    return None


def _not_modified(etag: str) -> Response:
    return Response(status_code=304, headers={"Cache-Control": CACHE_CONTROL, "ETag": etag})


@router.get("/tiles/{z}/{x}/{y}")
async def tile(z: str, x: str, y: str, user: UserContext = Depends(get_current_user),
               if_none_match: str | None = Header(default=None)) -> Response:
    """One tile of the street map (D6). The parts are text, so a bad part gets
    400 ``bad_map_request`` and never the 422 of a typed path parameter."""
    org = _org(user)
    if not org or not tiles_on(org):
        return _not_found()
    wanted = street_map.tile_request(z, x, y)
    if wanted is None:
        return _refusal(400, BAD, BAD_TEXT)
    refused = await take_call(org, getattr(user, "email", None) or "")
    if refused is not None:
        return refused
    try:
        found = await street_map.read_tile(*wanted, if_none_match, org)
    except street_map.LeafBudgetSpent as busy:
        return _process_busy(busy.kind, busy.retry_after)
    except street_map.StreetMapMissing:
        return _refusal(503, street_map.MISSING, MISSING_TEXT)
    except street_map.TileTooLarge as exc:
        _log.warning("maps.tile_too_large", z=wanted[0], x=wanted[1], y=wanted[2], size=str(exc))
        return _refusal(500, street_map.TOO_LARGE, TOO_LARGE_TEXT)
    if found is None:
        return Response(status_code=204)
    if found.not_modified:
        return _not_modified(found.etag)
    return Response(found.data, media_type=found.content_type,
                    headers={"Cache-Control": CACHE_CONTROL, "ETag": found.etag})


@router.get("/boundary/{name}")
async def boundary(name: str, user: UserContext = Depends(get_current_user),
                   if_none_match: str | None = Header(default=None)) -> Response:
    """One built boundary file of 11c: the official outline of India, its states
    or the countries (CRX rule 7)."""
    org = _org(user)
    if not org or not tiles_on(org):
        return _not_found()
    if name not in street_map.BOUNDARY_FILES:
        return _refusal(400, BAD, BAD_TEXT)
    refused = await take_call(org, getattr(user, "email", None) or "")
    if refused is not None:
        return refused
    found = await street_map.read_boundary(name)
    if street_map.etag_matches(if_none_match, found.etag):
        return _not_modified(found.etag)
    return Response(found.data, media_type="application/geo+json",
                    headers={"Cache-Control": CACHE_CONTROL, "ETag": found.etag})


@router.get("/{rest:path}")
async def outside(rest: str, user: UserContext = Depends(get_current_user)) -> Response:
    """Each other path under ``/maps``. FastAPI tries it last, because it is the
    last route of the router. An org on neither flag gets the one 404, and an
    org on a flag gets 400 ``bad_map_request``. No file opens."""
    org = _org(user)
    if not org or not tiles_on(org):
        return _not_found()
    return _refusal(400, BAD, BAD_TEXT)


# ── POST /maps/route: one road route (STU-MAPS MAPS-2 D3 to D5, task 6250) ──────────────────────
#
# The checks run in this order: the session, the flag, the grammar, the call cap of ``/maps``
# (``take_call``, the flood cap of the tiles), the longest route, the key, the cache, the lookup
# cap of the member, the lookup cap of the org, and then the provider. So a cache hit and each
# early refusal also count against the call cap, and none of them writes an audit row: only a
# call past the lookup cap of the member writes one. The org is the session's (R5). Each Redis
# key has the prefix of the org (``tenant_redis``). No log line, no audit row and no answer holds
# a coordinate or the key.

#: The action of the member cap in ``door_limiter``: ``cc:<org>:door-rl:maps:route:minute:...``.
_ROUTE_ACTION = "route"
#: The cap of one member: 20 lookups a minute, half of the 40 a minute of the key (D5).
ROUTE_WINDOWS: tuple[door_limiter.Window, ...] = (door_limiter.Window("minute", 60, 20),)
#: The cap of one org: 400 lookups a day (D5, fix round 1), through ``api_egress.spend_day``.
#: The owner's 2,000 is the ceiling, but one key serves every org with 2,000 a day. So one org
#: may take a fifth of it, and no org can empty the key for the others.
ROUTE_DAY_CAP = 400
_DAY_NAMESPACE = "maps"
_DAY_COUNTER = "lookups"
#: The cache of a route: ``cc:<org>:maps-route:<sha256>``, for 24 hours (D5).
_CACHE_NAMESPACE = "maps-route"
ROUTE_CACHE_S = 86_400
#: The longest route: the sum of the great-circle legs (D3). The provider refuses more.
ROUTE_MAX_KM = 6_000.0
#: The points of a route (D3). The provider takes 50.
_MIN_POINTS, _MAX_POINTS = 2, 25
#: The largest body. 25 points need about 1 KiB.
_MAX_BODY = 4_096
_EARTH_KM = 6_371.0088

TOO_LONG = "route_too_long"
TOO_LONG_TEXT = ("The route is too long for the road map. Pick points that are less than "
                 "6,000 km apart in all.")
NO_ROUTE = "no_route"
NO_ROUTE_TEXT = ("No road route joins these points. Move each point nearer to a road, then try again.")
UNAVAILABLE = "maps_route_unavailable"
UNAVAILABLE_TEXT = "Road routes are not available right now. Try again later."
#: A 403 of the service, or its breaker: the day of the one key is spent.
UNAVAILABLE_TODAY_TEXT = "Road routes are not available right now. Try again tomorrow."
#: The day cap of the one key in this process (``openrouteservice.KEY_DAY_CAP``).
USED_UP_TEXT = "Road routes are used up for today. Try again tomorrow."
DAY_CAP = "maps_daily_cap"
DAY_CAP_TEXT = "This company has used all of its road routes for today. Try again tomorrow."
PROVIDER_BUSY = "maps_provider_busy"
PROVIDER_BUSY_TEXT = "The route service is busy. Wait a minute, then try again."
UPSTREAM = "maps_upstream"
UPSTREAM_TEXT = "The route service did not give a route. Try again in a minute."
ROUTE_BAD_TEXT = "A route needs 2 to 25 points on the map, each with a latitude and a longitude."
ROUTE_BUSY_TEXT = "You asked for many routes in a short time. Wait a minute, then try again."
ROUTE_STORE_TEXT = "The route service cannot count its lookups now. Try again in a moment."

#: Each failure of the adapter to its answer.
_FAILED: dict[str, tuple[int, str, str]] = {
    "no_route": (422, NO_ROUTE, NO_ROUTE_TEXT),
    "too_long": (422, TOO_LONG, TOO_LONG_TEXT),
    "busy": (429, PROVIDER_BUSY, PROVIDER_BUSY_TEXT),
    "used_up": (429, PROVIDER_BUSY, USED_UP_TEXT),
    "unavailable": (503, UNAVAILABLE, UNAVAILABLE_TEXT),
    "unavailable_today": (503, UNAVAILABLE, UNAVAILABLE_TODAY_TEXT),
    "upstream": (502, UPSTREAM, UPSTREAM_TEXT),
}


def _coordinate(value: Any, limit: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    v = float(value)
    if not math.isfinite(v) or abs(v) > limit:
        return None
    return round(v, 6)


def route_request(raw: Any) -> tuple[list[tuple[float, float]], str] | None:
    """The points as ``(lat, lng)`` at 6 decimals and the profile, or None for a body outside
    the grammar of D3: ``{points, profile?}``, 2 to 25 points of ``{lat, lng}`` in range, and a
    profile of :data:`openrouteservice.PROFILES` (``car`` when absent). No other key passes."""
    if not isinstance(raw, dict) or not set(raw) <= {"points", "profile"}:
        return None
    profile = raw.get("profile", "car")
    if not isinstance(profile, str) or profile not in openrouteservice.PROFILES:
        return None
    given = raw.get("points")
    if not isinstance(given, list) or not _MIN_POINTS <= len(given) <= _MAX_POINTS:
        return None
    points: list[tuple[float, float]] = []
    for p in given:
        if not isinstance(p, dict) or set(p) != {"lat", "lng"}:
            return None
        lat = _coordinate(p["lat"], 90.0)
        lng = _coordinate(p["lng"], 180.0)
        if lat is None or lng is None:
            return None
        points.append((lat, lng))
    return points, profile


def _leg_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * _EARTH_KM * math.asin(min(1.0, math.sqrt(h)))


def _too_far(points: list[tuple[float, float]]) -> bool:
    return sum(_leg_km(a, b) for a, b in itertools.pairwise(points)) > ROUTE_MAX_KM


def _digest(points: list[tuple[float, float]], profile: str) -> str:
    """The cache key of a route: the profile and each point at 6 decimals. The hash holds no
    coordinate that a key listing could read."""
    text = profile + "|" + "|".join(f"{lat:.6f},{lng:.6f}" for lat, lng in points)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _redis() -> tenant_redis.TenantRedis:
    return tenant_redis.get_tenant_redis()


async def _cached(org: str, digest: str) -> dict[str, Any] | None:
    """The cached route, or None. A Redis fault raises (the route fails closed). A value that
    does not parse reads as no route."""
    with tenant_redis.organization_scope(org):
        client = _redis()
        raw = await client.get(client.key(_CACHE_NAMESPACE, digest))
    if raw is None:
        return None
    try:
        found = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return found if isinstance(found, dict) and isinstance(found.get("line"), str) else None


async def _keep(org: str, digest: str, result: dict[str, Any]) -> None:
    """Keep a route for :data:`ROUTE_CACHE_S`. Best effort: the lookup is already spent, so a
    fault logs its class and the member still gets the route."""
    try:
        with tenant_redis.organization_scope(org):
            client = _redis()
            await client.setex(client.key(_CACHE_NAMESPACE, digest), ROUTE_CACHE_S,
                               json.dumps(result, separators=(",", ":")))
    except Exception as exc:  # the class only
        _log.warning("maps.route_cache_unwritten", error=type(exc).__name__)


async def take_route(organization_id: str, member: str) -> JSONResponse | None:
    """Count one lookup against the cap of the member (20 a minute). None when it may pass."""
    addr = door_limiter.address_hash(DOOR_ID, member or "-")
    try:
        verdict = await door_limiter.take(organization_id, DOOR_ID, _ROUTE_ACTION, addr, ROUTE_WINDOWS)
    except door_limiter.LimiterUnavailable:
        _log.warning("maps.route_cap_unavailable")
        return _refusal(503, STORE_BUSY, ROUTE_STORE_TEXT)
    if not verdict.allowed:
        return _refusal(429, BUSY, ROUTE_BUSY_TEXT, {"Retry-After": str(verdict.retry_after)})
    return None


def _now() -> datetime:
    return datetime.now(UTC)


def _audit(org: str, member: str, points: int, profile: str, code: str) -> None:
    """One audit row of a call past the lookup cap of the member: counts and codes only, never a
    coordinate (D5). A cache hit and an early refusal write none, so no loop of them fills the
    audit table."""
    try:
        from acb_audit import AuditEvent, record

        record(AuditEvent(
            actor=f"user:{member or '-'}", action="maps.route", target="maps:route",
            payload={"points": points, "profile": profile, "code": code},
            organization_id=org))
    except Exception as exc:  # an audit fault never fails a route
        _log.warning("maps.route_audit_failed", error=type(exc).__name__)


@router.post("/route")
async def route(request: Request, user: UserContext = Depends(get_current_user)) -> Response:
    """One road route between 2 to 25 points (MAPS-2). The body is ``{points, profile?}``.

    It answers the result of D4, or a refusal with a code and a plain sentence. The one 404
    body means only that the org is off the route flag."""
    org = _org(user)
    if not org or not route_on(org):
        return _not_found()
    member = getattr(user, "email", None) or ""
    body = await request.body()
    try:
        asked = route_request(json.loads(body)) if len(body) <= _MAX_BODY else None
    except ValueError:
        asked = None
    if asked is None:
        return _refusal(400, BAD, ROUTE_BAD_TEXT)
    # The flood cap of /maps first: a cache hit costs a Redis read, so it counts too.
    flooded = await take_call(org, member, ROUTE_BUSY_TEXT, ROUTE_STORE_TEXT)
    if flooded is not None:
        return flooded
    points, profile = asked
    if _too_far(points):
        return _refusal(422, TOO_LONG, TOO_LONG_TEXT)
    key = openrouteservice.api_key()
    if not key:
        _log.warning("maps.route_no_key")
        return _refusal(503, UNAVAILABLE, UNAVAILABLE_TEXT)
    digest = _digest(points, profile)
    try:
        hit = await _cached(org, digest)
    except tenant_redis.OUTAGE_ERRORS as exc:
        _log.warning("maps.route_cache_unavailable", error=type(exc).__name__)
        return _refusal(503, STORE_BUSY, ROUTE_STORE_TEXT)
    if hit is not None:
        return JSONResponse(hit)
    refused = await take_route(org, member)
    if refused is not None:
        return refused
    now = _now()
    try:
        await api_egress.spend_day(org, _redis, now, namespace=_DAY_NAMESPACE, counter=_DAY_COUNTER,
                                   cap=ROUTE_DAY_CAP, code=DAY_CAP)
    except api_egress.Refused as exc:
        if exc.status == 503:
            return _refusal(503, STORE_BUSY, ROUTE_STORE_TEXT)
        _audit(org, member, len(points), profile, DAY_CAP)
        return _refusal(429, DAY_CAP, DAY_CAP_TEXT, {"Retry-After": str(max(1, exc.retry_after or 1))})
    try:
        result = await openrouteservice.lookup(points, profile, key, now)
    except openrouteservice.RouteFailed as failed:
        if failed.refund:
            await api_egress.refund_day(org, _redis, now, namespace=_DAY_NAMESPACE, counter=_DAY_COUNTER)
        status, code, text = _FAILED.get(failed.kind, _FAILED["upstream"])
        _audit(org, member, len(points), profile, code)
        headers = {"Retry-After": str(failed.retry_after)} if failed.retry_after else None
        return _refusal(status, code, text, headers)
    await _keep(org, digest, result)
    _audit(org, member, len(points), profile, "ok")
    return JSONResponse(result)


# ── POST /maps/place: the places that a name names (STU-MAPS MAPS-3a D2, task 6251) ─────────────
#
# The checks run in this order: the session, the flag, the grammar, the call cap of ``/maps``
# (``take_call``), and then the table. The table is a file of the gateway, so the route calls no
# host and it never spends a lookup of the day (``spend_day``). ⚠️ No log line and no audit row
# holds the text of the query or a coordinate. The route writes no audit row at all.

#: The largest body: 200 characters of 4 bytes, or of a JSON escape, and the key.
_PLACE_MAX_BODY = 4_096
PLACE_BAD_TEXT = "A place is a city or a PIN code, in one line of 1 to 200 characters."
PLACE_BUSY_TEXT = "You asked for many places in a short time. Wait a minute, then try again."
PLACE_STORE_TEXT = "The place lookup cannot count its calls now. Try again in a moment."


@router.post("/place")
async def place(request: Request, user: UserContext = Depends(get_current_user)) -> Response:
    """The places that one name or PIN code names (MAPS-3a D3). The body is ``{q}``, so the text
    never goes into a URL. No match is an answer with an empty list, never an error. The one 404
    body means only that the org is off the place flag."""
    org = _org(user)
    if not org or not place_on(org):
        return _not_found()
    body = await request.body()
    try:
        raw = json.loads(body) if len(body) <= _PLACE_MAX_BODY else None
    except ValueError:
        raw = None
    query = places.clean_query(raw["q"]) if isinstance(raw, dict) and set(raw) == {"q"} else None
    if query is None:
        return _refusal(400, BAD, PLACE_BAD_TEXT)
    flooded = await take_call(org, getattr(user, "email", None) or "", PLACE_BUSY_TEXT, PLACE_STORE_TEXT)
    if flooded is not None:
        return flooded
    # A thread: the first call reads the files, and a prefix scan is a linear scan.
    found = await asyncio.to_thread(places.lookup, query, _now())
    _log.info("maps.place", matches=len(found.matches), exact=found.exact)
    return JSONResponse(found.wire())
