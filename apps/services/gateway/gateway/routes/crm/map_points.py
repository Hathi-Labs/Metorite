"""CRM · map points: the places of the filtered list (CRX rung 11d).

Spec: ``project-docs/specs/crm_complete.md`` §18, slice 11d (task 6243). Dark
behind ``CRM_MAP_ORGS`` (one reader, ``flags.map_allowed``), and only for an org
on ``CRM_PLACES_ORGS`` too.

    GET /crm/map/leads            → the points of the filtered leads
    GET /crm/map/contacts         → … contacts
    GET /crm/map/organizations    → … companies
    GET /crm/map/deals            → … deals

Each route takes the filters of the list (``export.ExportParams``, the same
names as ``GET /crm/<entity>``) and builds its WHERE with ``records.list_query``,
the ONE list builder. So the map shows exactly the records that the list shows.
No filter is copied here.

**A point** is a record with ``lat`` and ``lng`` both set (:data:`HAS_POINT`),
and that is the only meaning of "has a point". A record with a GSTIN state or an
unknown city has a place and no point, so it counts in ``no_place`` too.

**A deal has no place column.** It takes its point from its company. When the
company has none, it takes the point of its primary contact (``is_primary``
first, then the lowest contact id, so the pick is the same each time). The
point of a deal says which one it took, in ``from`` (``company`` or ``contact``).

**A contact** takes its own point, else the point of its company (design
decision E). Its ``from`` says ``own`` or ``company``.

**Who to call.** A point of a deal holds ``company_id`` and ``contact_id`` (its
primary contact, with or without a place), and a point of a contact holds
``company_id``. The card reads the phone and the email of those records, because
a deal has neither.

**Points or bubbles.** The answer holds the points of the view when there are
at most :data:`BUBBLE_ABOVE` of them. Past that it holds bubbles, one for each
cell of a grid that fits the zoom. The view is ``bbox=west,south,east,north``
and ``zoom``. With no ``bbox`` the view is the whole world. The same predicate
(:func:`_view_sql`) picks the points and the bubbles, so the counts of the
bubbles add up to ``in_view``, and ``in_view`` is the count of the list with
the same filters inside the box.

**The list while bubbles show** (``inview=true``, with the box). The answer holds
the records of the box, :data:`UNPLACED_LIMIT` at a time (``offset`` pages), with
the predicate of the bubbles, so the count of the bubbles and the list agree.

**Two currencies are never added.** A bubble of deals holds ``totals`` keyed by
currency, and a bubble of anything else holds none.

**Tenancy.** The read goes through ``_tenant_session()``, so row level security
holds the tenant. The tenant and the identity come from the session and the
token, never from the query.

**Colour ranks** (CRX 11d-d, task 6316). Each point gives ``owner_rank``, and a
point of a lead or a deal gives ``source_rank``. A rank is the place of the owner
or the source in the order of the whole organization, from 0. It never comes from
the filters or the view, so the colour of a person is the same on each screen.
:data:`_OWNER_RANKS_SQL` ranks the members by ``app_user.created_at`` (each
member, so a disabled one keeps its place), then each record owner who is not a
member by their oldest record. :data:`_SOURCE_RANKS_SQL` ranks each lead source
by its oldest lead or deal.

**Off the flag** each route answers 404, as does a Mirror CRM (Zoho owns its
records, and 11h brings its places).

**The points of named records** (STU-MAPS MAPS-1b-i, task 6256, D1a).
``GET /crm/map/points?entity=leads&ids=<id>,<id>`` gives the points of up to
:data:`POINTS_MAX_IDS` records that the chat names. The chat tool ``show_map``
(``acb_skills/map_tools.py``) is its one caller, as the member. It reuses
:func:`_source` and :data:`HAS_POINT`, so a deal takes the point of its company
or its contact, as on the Map layout. The ids name the records, so no list
filter applies. The CRM router holds the access rule of the member, and row
level security holds the org. An id of another org, an id that does not exist
and an id with no point give ONE count, ``not_on_map``, so the answer never says
that a record exists. It needs ``MAPS_ORGS`` (``acb_common.maps_flag.maps_on``)
and the places (:func:`flags.places_allowed`). Off either, it answers 404
``map_points_off``. A Mirror CRM answers 404 ``map_points_mirror``. Fence:
``tests/unit/test_map_tools_r8.py``.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common.maps_flag import maps_on
from fastapi import Depends, HTTPException, Query
from gateway.routes.crm import flags
from gateway.routes.crm.core import (
    CONTACTS,
    DEALS,
    LEADS,
    ORGANIZATIONS,
    Entity,
    _tenant_session,
    current_tenant,
    is_mirror_mode,
    router,
)
from gateway.routes.crm.export import ExportParams
from gateway.routes.crm.records import list_query
from sqlalchemy import text

#: The most points that one answer holds. Past it, the answer holds bubbles.
BUBBLE_ABOVE = 20_000
#: The most records of one page of the "no place" list.
UNPLACED_LIMIT = 200
#: The width of one bubble cell, in px of the map at the zoom of the request.
CELL_PX = 60
#: The lowest and the highest zoom that a request may name.
ZOOM_MIN, ZOOM_MAX = 0.0, 22.0

#: A record has a point when both numbers are set. ``p.lat`` and ``p.lng`` are
#: the columns of the CTE of :func:`_source`.
HAS_POINT = "p.lat IS NOT NULL AND p.lng IS NOT NULL"

_NAME_SQL = {
    LEADS.table: "b.lead_name",
    DEALS.table: "b.name",
    CONTACTS.table: "trim(concat_ws(' ', b.first_name, b.last_name))",
    ORGANIZATIONS.table: "b.name",
}
_STATUS_TABLE = {LEADS.table: "crm_lead_statuses", DEALS.table: "crm_deal_statuses"}

#: The key of an owner or a source: case and outer spaces fold. A rank query and
#: the CTE of :func:`_source` use this ONE expression, so their keys match.
_KEY = "lower(btrim({}))"

#: The rank of each owner of the tenant (row level security holds the tenant).
#: Members come first, so a member rank never depends on a record.
_OWNER_RANKS_SQL = f"""
WITH members AS (
    SELECT {_KEY.format('email')} AS key, 0 AS grp, created_at AS since FROM app_user
),
others AS (
    SELECT {_KEY.format('o.owner_email')} AS key, 1 AS grp, o.created_at AS since FROM (
        SELECT owner_email, created_at FROM crm_leads
        UNION ALL SELECT owner_email, created_at FROM crm_deals
        UNION ALL SELECT owner_email, created_at FROM crm_contacts
        UNION ALL SELECT owner_email, created_at FROM crm_companies
    ) o
    WHERE btrim(COALESCE(o.owner_email, '')) <> ''
      AND NOT EXISTS (SELECT 1 FROM members m WHERE m.key = {_KEY.format('o.owner_email')})
)
SELECT key, row_number() OVER (ORDER BY min(grp), min(since), key) - 1 AS rank
FROM (SELECT * FROM members UNION ALL SELECT * FROM others) p GROUP BY key
"""

#: The rank of each lead source of the tenant, by its oldest lead or deal.
_SOURCE_RANKS_SQL = f"""
SELECT key, row_number() OVER (ORDER BY min(created_at), key) - 1 AS rank FROM (
    SELECT {_KEY.format('lead_source')} AS key, created_at FROM crm_leads
    UNION ALL SELECT {_KEY.format('lead_source')} AS key, created_at FROM crm_deals
) s WHERE key <> '' GROUP BY key
"""

#: The ranks of the owners and of the sources, by key.
Ranks = tuple[dict[str, int], dict[str, int]]


def _refused(message: str) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": "map_view", "message": message})


class MapView:
    """The box and the zoom of a map request, validated."""

    def __init__(
        self,
        bbox: str | None = Query(None, max_length=80),
        zoom: float | None = Query(None),
        unplaced: bool = False,
        inview: bool = False,
        offset: int = Query(0, ge=0, le=1_000_000),
    ) -> None:
        self.bbox = parse_bbox(bbox)
        if zoom is not None and not (ZOOM_MIN <= zoom <= ZOOM_MAX):
            raise _refused(f"The zoom is a number from {ZOOM_MIN:g} to {ZOOM_MAX:g}.")
        self.zoom = 3.0 if zoom is None else float(zoom)
        #: The records with no point, for the chip "N have no place".
        self.unplaced = unplaced
        #: The records of the box, a page at a time (CRX 11d-b), for the list while bubbles show.
        self.inview = inview
        #: The first record of a "no place" or an in-view page.
        self.offset = offset


def parse_bbox(raw: str | None) -> tuple[float, float, float, float] | None:
    """``west,south,east,north`` in degrees, or None. West may be past east, for a
    box across the antimeridian. Anything else is a 422 in plain words."""
    if raw is None or not raw.strip():
        return None
    try:
        west, south, east, north = (float(p) for p in raw.split(","))
    except ValueError:
        raise _refused("The box is four numbers: west,south,east,north.") from None
    values = (west, south, east, north)
    if not all(math.isfinite(v) for v in values):
        raise _refused("The box is four numbers: west,south,east,north.")
    if not (-90 <= south <= north <= 90) or not (-180 <= west <= 180 and -180 <= east <= 180):
        raise _refused("The box is out of range: south to north in -90 to 90, west and east in -180 to 180.")
    return west, south, east, north


def _view_sql(bbox: tuple[float, float, float, float] | None) -> tuple[str, dict[str, Any]]:
    """The ONE predicate of the view. A bubble and an in-view point both use it."""
    if bbox is None:
        return "TRUE", {}
    west, south, east, north = bbox
    lng = ("p.lng BETWEEN :v_w AND :v_e" if west <= east
           else "(p.lng >= :v_w OR p.lng <= :v_e)")
    return (f"p.lat BETWEEN :v_s AND :v_n AND {lng}",
            {"v_w": west, "v_s": south, "v_e": east, "v_n": north})


def _source(entity: Entity, where: str) -> str:
    """The CTE ``p``: one row for each record of the list, with its point.

    The WHERE of the list is unqualified, so it runs on the base table inside
    ``base`` and the joins stay outside (as ``core.project_joined`` does)."""
    name = _NAME_SQL[entity.table]
    status = _STATUS_TABLE.get(entity.table)
    kind = "st.type" if status else "NULL::text"
    status_join = f" LEFT JOIN {status} st ON st.id = b.status_id" if status else ""
    status_id = "b.status_id::text" if status else "NULL::text"
    # MAPS-1b-i: the colour and the name of the stage, so the chat card gives a pin the hue of
    # its stage (``stageHue``), as the Map layout does with the statuses of its page.
    stage = "st.color AS status_color, st.name AS status_name" if status else \
        "NULL::text AS status_color, NULL::text AS status_name"
    base = f"base AS (SELECT * FROM {entity.table}{where})"
    lead_source = "NULLIF(trim(b.lead_source), '')" if entity in (LEADS, DEALS) else "NULL::text"
    head = (f"SELECT b.id, {name} AS name, {kind} AS kind, {status_id} AS status_id, {stage}, "
            f"b.owner_email AS owner, {lead_source} AS lead_source, "
            f"{_KEY.format('b.owner_email')} AS owner_key, {_KEY.format(lead_source)} AS source_key, ")
    if entity is DEALS:
        co = "co.lat IS NOT NULL AND co.lng IS NOT NULL"
        return (
            f"WITH {base}, p AS ({head}b.amount, b.currency, "
            f"CASE WHEN {co} THEN co.lat ELSE pc.lat END AS lat, "
            f"CASE WHEN {co} THEN co.lng ELSE pc.lng END AS lng, "
            f"CASE WHEN {co} THEN co.place_precision ELSE pc.place_precision END AS prec, "
            f"CASE WHEN {co} THEN 'company' WHEN pc.lat IS NOT NULL THEN 'contact' END AS source, "
            "b.company_id::text AS company_id, pk.contact_id::text AS contact_id "
            f"FROM base b{status_join} "
            "LEFT JOIN crm_companies co ON co.id = b.company_id "
            "LEFT JOIN LATERAL (SELECT ct.lat, ct.lng, ct.place_precision "
            "FROM crm_deal_contacts dc JOIN crm_contacts ct ON ct.id = dc.contact_id "
            "WHERE dc.deal_id = b.id AND ct.lat IS NOT NULL AND ct.lng IS NOT NULL "
            "ORDER BY dc.is_primary DESC, dc.contact_id LIMIT 1) pc ON TRUE "
            "LEFT JOIN LATERAL (SELECT dc.contact_id FROM crm_deal_contacts dc "
            "WHERE dc.deal_id = b.id ORDER BY dc.is_primary DESC, dc.contact_id LIMIT 1) pk ON TRUE)"
        )
    if entity is CONTACTS:
        own = "b.lat IS NOT NULL AND b.lng IS NOT NULL"
        return (
            f"WITH {base}, p AS ({head}NULL::numeric AS amount, NULL::text AS currency, "
            f"CASE WHEN {own} THEN b.lat ELSE co.lat END AS lat, "
            f"CASE WHEN {own} THEN b.lng ELSE co.lng END AS lng, "
            f"CASE WHEN {own} THEN b.place_precision ELSE co.place_precision END AS prec, "
            f"CASE WHEN {own} THEN 'own' WHEN co.lat IS NOT NULL AND co.lng IS NOT NULL "
            "THEN 'company' END AS source, "
            "b.company_id::text AS company_id, NULL::text AS contact_id "
            f"FROM base b LEFT JOIN crm_companies co ON co.id = b.company_id)"
        )
    return (
        f"WITH {base}, p AS ({head}NULL::numeric AS amount, NULL::text AS currency, "
        "b.lat, b.lng, b.place_precision AS prec, NULL::text AS source, "
        "NULL::text AS company_id, NULL::text AS contact_id "
        f"FROM base b{status_join})"
    )


def _num(value: Any) -> float | None:
    return float(value) if value is not None else None


async def _ranks(db: Any, entity: Entity) -> Ranks:
    """The colour ranks of the bound tenant. Contacts and companies have no source.

    Off ``CRM_MAP_ORGS`` (``flags.map_allowed``) it runs no query and gives no rank, so the
    answer of ``GET /crm/map/points`` for the chat equals the answer before CRX 11d-d."""
    if not flags.map_allowed(current_tenant()):
        return {}, {}
    owners = {r.key: int(r.rank) for r in (await db.execute(text(_OWNER_RANKS_SQL))).fetchall()}
    sources: dict[str, int] = {}
    if entity in (LEADS, DEALS):
        sources = {r.key: int(r.rank)
                   for r in (await db.execute(text(_SOURCE_RANKS_SQL))).fetchall()}
    return owners, sources


def _point(row: Any, ranks: Ranks) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": str(row.id), "name": row.name or "", "lat": _num(row.lat), "lng": _num(row.lng),
        "precision": row.prec, "kind": row.kind, "status_id": row.status_id,
        "owner": row.owner,
    }
    owners, sources = ranks
    if row.owner_key in owners:
        out["owner_rank"] = owners[row.owner_key]
    if row.lead_source:
        out["lead_source"] = row.lead_source
        if row.source_key in sources:
            out["source_rank"] = sources[row.source_key]
    if row.amount is not None or row.currency:
        out["amount"] = _num(row.amount)
        out["currency"] = row.currency
    if row.source:
        out["from"] = row.source
    if getattr(row, "status_color", None) or getattr(row, "status_name", None):
        out["status_color"] = row.status_color
        out["status_name"] = row.status_name
    for key in ("company_id", "contact_id"):
        if getattr(row, key, None):
            out[key] = getattr(row, key)
    return out


def cell_degrees(zoom: float) -> float:
    """The width of one bubble cell in degrees at *zoom*. The world is 512 px wide
    at zoom 0 on the map part (MapLibre), so a cell is :data:`CELL_PX` px there."""
    return 360.0 * CELL_PX / (512.0 * 2.0 ** zoom)


async def read_points(
    db: Any, entity: Entity, params: ExportParams, user: Any, view: MapView,
    *, limit: int | None = None,
) -> dict[str, Any]:
    """The answer of one map read. *limit* is the switch to bubbles. The route
    never takes it from the request: only a test lowers it. It reads
    :data:`BUBBLE_ABOVE` on each call, so a test lowers the module constant."""
    limit = BUBBLE_ABOVE if limit is None else limit
    query = await list_query(db, entity, params, user)
    source = _source(entity, query.where)
    shown, shown_params = _view_sql(view.bbox)
    bound: dict[str, Any] = {**query.params, **shown_params}
    counts = (await db.execute(text(
        f"{source} SELECT count(*) AS total, "
        f"count(*) FILTER (WHERE {HAS_POINT}) AS with_point, "
        f"count(*) FILTER (WHERE {HAS_POINT} AND {shown}) AS in_view FROM p"), bound,
    )).one()
    out: dict[str, Any] = {
        "entity": entity.slug, "limit": limit, "total": int(counts.total),
        "with_point": int(counts.with_point), "no_place": int(counts.total - counts.with_point),
        "in_view": int(counts.in_view), "points": [], "bubbles": [],
    }
    if view.unplaced:
        ranks = await _ranks(db, entity)
        rows = (await db.execute(text(
            f"{source} SELECT p.* FROM p WHERE NOT ({HAS_POINT}) "
            "ORDER BY p.name, p.id LIMIT :cap OFFSET :off"),
            {**bound, "cap": UNPLACED_LIMIT, "off": view.offset})).fetchall()
        out.update(mode="unplaced", points=[_point(r, ranks) for r in rows], offset=view.offset)
        return out
    if view.inview:
        ranks = await _ranks(db, entity)
        # The same predicate as the bubbles (`shown`), so the pages hold exactly `in_view` records.
        rows = (await db.execute(text(
            f"{source} SELECT p.* FROM p WHERE {HAS_POINT} AND {shown} "
            "ORDER BY p.name, p.id LIMIT :cap OFFSET :off"),
            {**bound, "cap": UNPLACED_LIMIT, "off": view.offset})).fetchall()
        out.update(mode="inview", points=[_point(r, ranks) for r in rows], offset=view.offset)
        return out
    if out["in_view"] <= limit:
        ranks = await _ranks(db, entity)
        rows = (await db.execute(text(
            f"{source} SELECT p.* FROM p WHERE {HAS_POINT} AND {shown} ORDER BY p.id LIMIT :cap"),
            {**bound, "cap": limit})).fetchall()
        out.update(mode="points", points=[_point(r, ranks) for r in rows])
        return out
    out.update(mode="bubbles", bubbles=await _bubbles(db, source, shown, bound, view.zoom))
    return out


async def _bubbles(
    db: Any, source: str, shown: str, bound: Mapping[str, Any], zoom: float,
) -> list[dict[str, Any]]:
    """One bubble for each grid cell in view, with the count and, for deals, a total
    in each currency. Cells with the same index join, whatever the currency."""
    cell = cell_degrees(zoom)
    rows = (await db.execute(text(
        f"{source} SELECT floor(p.lng / :cell)::bigint AS gx, floor(p.lat / :cell)::bigint AS gy, "
        "p.currency AS currency, count(*) AS n, sum(p.lat) AS sum_lat, sum(p.lng) AS sum_lng, "
        "sum(p.amount) AS money "
        f"FROM p WHERE {HAS_POINT} AND {shown} GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"),
        {**bound, "cell": cell})).fetchall()
    cells: dict[tuple[int, int], dict[str, Any]] = {}
    for r in rows:
        key = (int(r.gx), int(r.gy))
        one = cells.setdefault(key, {"count": 0, "sum_lat": 0.0, "sum_lng": 0.0, "totals": {}})
        one["count"] += int(r.n)
        one["sum_lat"] += float(r.sum_lat)
        one["sum_lng"] += float(r.sum_lng)
        if r.currency and r.money is not None:
            one["totals"][r.currency] = one["totals"].get(r.currency, 0.0) + float(r.money)
    return [
        {"id": f"b{gx}:{gy}", "lat": c["sum_lat"] / c["count"], "lng": c["sum_lng"] / c["count"],
         "count": c["count"], "totals": c["totals"]}
        for (gx, gy), c in sorted(cells.items())
    ]


async def _route(entity: Entity, params: ExportParams, user: UserContext, view: MapView) -> dict[str, Any]:
    async with _tenant_session() as db:
        # Zoho owns a Mirror CRM and holds no place: the route is not there.
        if await is_mirror_mode(db, current_tenant()):
            raise HTTPException(status_code=404, detail="Not Found")
        return await read_points(db, entity, params, user, view)


@router.get("/map/leads", dependencies=[Depends(flags.require_crm_map)])
async def map_leads(
    params: ExportParams = Depends(), view: MapView = Depends(),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await _route(LEADS, params, user, view)


@router.get("/map/deals", dependencies=[Depends(flags.require_crm_map)])
async def map_deals(
    params: ExportParams = Depends(), view: MapView = Depends(),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await _route(DEALS, params, user, view)


@router.get("/map/contacts", dependencies=[Depends(flags.require_crm_map)])
async def map_contacts(
    params: ExportParams = Depends(), view: MapView = Depends(),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await _route(CONTACTS, params, user, view)


@router.get("/map/organizations", dependencies=[Depends(flags.require_crm_map)])
async def map_organizations(
    params: ExportParams = Depends(), view: MapView = Depends(),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await _route(ORGANIZATIONS, params, user, view)


# ── The points of named records (STU-MAPS MAPS-1b-i, D1a) ─────────────────────

#: The most ids of one read. It equals ``MAX_MARKERS`` of ``acb_skills/map_tools.py``,
#: and ``test_map_tools.py`` holds the two equal.
POINTS_MAX_IDS = 200
#: The entity of each slug that the read takes.
_POINT_ENTITIES: dict[str, Entity] = {
    LEADS.slug: LEADS, DEALS.slug: DEALS, CONTACTS.slug: CONTACTS, ORGANIZATIONS.slug: ORGANIZATIONS,
}
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
#: The words of the 404 of a company with no map in the chat, or with no places.
POINTS_OFF = "The map of the chat or the places of the CRM are not on for this company."
#: The words of the 404 of a Mirror CRM: Zoho owns its records, and they hold no place yet.
POINTS_MIRROR = "This CRM is a mirror of Zoho, and the mirror holds no places yet (CRX 11h brings them)."


async def require_chat_points(
    user: UserContext = Depends(get_current_user),
) -> None:
    """404 ``map_points_off`` unless the caller's org is on ``MAPS_ORGS`` and has
    the places of CRX 11a. It reads ``user.organization_id`` and nothing else."""
    org = user.organization_id
    if not (maps_on(org) and flags.places_allowed(org)):
        raise HTTPException(status_code=404, detail={"code": "map_points_off", "message": POINTS_OFF})


def parse_point_ids(raw: str) -> list[str]:
    """The ids of a read: 1 to :data:`POINTS_MAX_IDS` UUIDs with a comma between
    them, each once, in the order given. Anything else is a 422 in plain words."""
    ids: list[str] = []
    for part in (raw or "").split(","):
        value = part.strip().lower()
        if not value:
            continue
        if not _UUID.match(value):
            raise _refused("Each id is the id of a CRM record, with a comma between ids.")
        if value not in ids:
            ids.append(value)
    if not ids:
        raise _refused("Name at least one record.")
    if len(ids) > POINTS_MAX_IDS:
        raise _refused(f"A map takes {POINTS_MAX_IDS} records at most.")
    return ids


async def read_named_points(db: Any, entity: Entity, ids: list[str]) -> dict[str, Any]:
    """The points of the records *ids* of *entity*, in the bound tenant. The same
    CTE as the Map layout (:func:`_source`), over the named rows only."""
    source = _source(entity, " WHERE id = ANY(CAST(:map_ids AS uuid[]))")
    ranks = await _ranks(db, entity)
    rows = (await db.execute(text(
        f"{source} SELECT p.* FROM p WHERE {HAS_POINT} ORDER BY p.id LIMIT :cap"),
        {"map_ids": ids, "cap": POINTS_MAX_IDS})).fetchall()
    points = [_point(r, ranks) for r in rows]
    return {"entity": entity.slug, "asked": len(ids), "points": points,
            "not_on_map": len(ids) - len(points)}


@router.get("/map/points", dependencies=[Depends(require_chat_points)])
async def map_named_points(
    entity: str = Query(..., max_length=20),
    ids: str = Query(..., max_length=POINTS_MAX_IDS * 37),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The points of the records that the chat names (STU-MAPS MAPS-1b-i)."""
    found = _POINT_ENTITIES.get(entity.strip().lower())
    if found is None:
        raise _refused("The entity is one of leads, deals, contacts and organizations.")
    wanted = parse_point_ids(ids)
    async with _tenant_session() as db:
        # Zoho owns a Mirror CRM and holds no place. The 404 names it, so the chat does not say
        # that the CRM is off.
        if await is_mirror_mode(db, current_tenant()):
            raise HTTPException(status_code=404, detail={"code": "map_points_mirror", "message": POINTS_MIRROR})
        return await read_named_points(db, found, wanted)


__all__ = [
    "BUBBLE_ABOVE", "POINTS_MAX_IDS", "cell_degrees", "parse_bbox", "parse_point_ids",
    "read_named_points", "read_points",
]
