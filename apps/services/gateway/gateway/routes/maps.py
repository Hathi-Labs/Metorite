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
``tests/unit/test_maps_process_cap.py``.
"""

from __future__ import annotations

from acb_auth import UserContext, get_current_user
from acb_common import door_limiter, get_logger
from acb_common.maps_flag import tiles_on
from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse, Response
from gateway.maps import process_cap, street_map

__all__ = [
    "BAD",
    "BUSY",
    "CACHE_CONTROL",
    "DOOR_ID",
    "NOT_FOUND",
    "ORG_WINDOWS",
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


def _process_busy(kind: str, wait: int) -> JSONResponse:
    """The 429 of a process budget (MAPS-CAP). One line counts the refusals of
    *kind*, at most once a second. It names no org and no member."""
    count = process_cap.refused(kind)
    if count:
        _log.warning("maps.process_busy", kind=kind, refused=count)
    return _refusal(429, BUSY, BUSY_TEXT, {"Retry-After": str(wait)})


async def take_call(organization_id: str, member: str) -> JSONResponse | None:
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
        return _refusal(503, STORE_BUSY, STORE_BUSY_TEXT)
    if not verdict.allowed:
        return _refusal(429, BUSY, BUSY_TEXT, {"Retry-After": str(verdict.retry_after)})
    wait, kind = process_cap.take(organization_id)
    if wait:
        return _process_busy(kind, wait)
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
