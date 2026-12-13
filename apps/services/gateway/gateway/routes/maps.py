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

**The checks, in this order (D10).**

1. The member. The app-wide guard answers 401 with no session.
2. The flag. With :func:`acb_common.maps_flag.tiles_on` false for the org,
   each route answers the one 404 body, before any file opens. 404 means only
   this: ``host.ts`` of the page shows "Maps are not turned on for this company".
3. The grammar (D9). A part or a path outside it gets 400 ``bad_map_request``,
   never 404, and no file opens.
4. The cap. Each member makes at most 1,200 calls a minute to the two routes
   together, through ``acb_common.door_limiter``. Past it, the answer is 429
   ``maps_busy`` with ``Retry-After``. With no Redis, the route fails closed
   with 503 ``store_busy``.
5. The file. A tile that the file does not hold gets 204 with no body. No
   file gets 503 ``street_map_missing``. A tile past 512 KiB gets 500
   ``tile_too_large``.

Only a 200 carries ``Cache-Control: private, max-age=86400`` and an ``ETag``.
So a 404 of a flag that is off never stays in a cache after a flip.

**Tenancy (R5).** The org is ``user.organization_id`` of the session, and the
member is ``user.email``. No value comes from the path, the query or a header.
Each key of the cap is ``cc:<org>:door-rl:maps:call:...``, through
``acb_common.tenant_redis``. The routes run no SQL and call no other host.

Fences: ``tests/unit/test_maps_routes.py``, ``tests/unit/test_tenant_redis.py``.
"""

from __future__ import annotations

from acb_auth import UserContext, get_current_user
from acb_common import door_limiter, get_logger
from acb_common.maps_flag import tiles_on
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, Response
from gateway.maps import street_map

__all__ = [
    "BAD",
    "BUSY",
    "CACHE_CONTROL",
    "DOOR_ID",
    "NOT_FOUND",
    "STORE_BUSY",
    "WINDOWS",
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


async def take_call(organization_id: str, member: str) -> JSONResponse | None:
    """Count one call of the member against the cap. None when it may pass.

    The org is the session's, never request input. A session with no address
    counts as one member of its org (``-``)."""
    addr = door_limiter.address_hash(DOOR_ID, member or "-")
    try:
        verdict = await door_limiter.take(organization_id, DOOR_ID, _ACTION, addr, WINDOWS)
    except door_limiter.LimiterUnavailable:
        _log.warning("maps.cap_unavailable")
        return _refusal(503, STORE_BUSY, STORE_BUSY_TEXT)
    if not verdict.allowed:
        return _refusal(429, BUSY, BUSY_TEXT, {"Retry-After": str(verdict.retry_after)})
    return None


@router.get("/tiles/{z}/{x}/{y}")
async def tile(z: str, x: str, y: str, user: UserContext = Depends(get_current_user)) -> Response:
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
        found = await street_map.read_tile(*wanted)
    except street_map.StreetMapMissing:
        return _refusal(503, street_map.MISSING, MISSING_TEXT)
    except street_map.TileTooLarge as exc:
        _log.warning("maps.tile_too_large", z=wanted[0], x=wanted[1], y=wanted[2], size=str(exc))
        return _refusal(500, street_map.TOO_LARGE, TOO_LARGE_TEXT)
    if found is None:
        return Response(status_code=204)
    return Response(found.data, media_type=found.content_type,
                    headers={"Cache-Control": CACHE_CONTROL, "ETag": found.etag})


@router.get("/boundary/{name}")
async def boundary(name: str, user: UserContext = Depends(get_current_user)) -> Response:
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
