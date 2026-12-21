"""CRM · Home — ``GET /crm/home``, the one read of the CRM Home (AH-4).

Spec: ``project-docs/specs/navigation_shell.md`` §4.6.9a (rules 1 to 10, the
link table and the reuse list), with §4.6.2 and §4.6.3. AH-5 draws the page.

**Dark.** The route is on the shared CRM router, so the kill switch (404),
the feature check (403) and the access rule (403) run first. Then the handler
answers 404 ``app_home_off`` while ``APP_HOME_ORGS`` does not hold the org
(``gateway/app_home_flag.app_home_allowed``, the one reader).

**Home computes nothing new** (D253.5). Each number is the number of the page
that it links to:

* The open pipeline is :func:`reports.pipeline_totals`, the body of
  ``GET /crm/reports/pipeline`` (rule 1).
* "Closing this month" and "Won this month" take their WHERE from
  ``records.list_query``, the one list builder, with the filters of the
  deal list that the tile links to (``state``, ``close_*``, ``closed_*``).
* A pipeline tile reads the lanes of the board (``pipeline._board_lanes``)
  with the pipeline term of the board (``core.pipeline_scope_sql`` and
  ``core.pipeline_takes_unset``). With fewer than 2 deal pipelines the tile
  uses no pipeline filter, so it counts what the whole board shows.
* Leads count only open leads (``core.OPEN_LEAD_SQL``, rule 8).
* Needs me reuses ``aggregate.my_overdue_deals``,
  ``aggregate.my_close_passed_deals`` and ``activities.my_due_activities``.
  "My overdue follow-ups" is ``activities.my_overdue_followup_count``.

**Money never adds two currencies** (rule 2). Each money figure has the shape
of the pipeline report: ``currency``, ``amount`` and ``others``.

**Tenancy** (rule 7). Each NEW statement here names ``organization_id`` on
each side of each join. The reused report, board and list statements keep the
row level security scope of the session. The org is the bound tenant and the
member is the session's address, never a request value.

**Mirror mode** (rule 6). The sync writes no ``closed_at`` and no stage move.
So the read sets ``won_this_month`` and ``needs_me.overdue_deals`` to null,
leaves out the stage moves and the won and lost rows of Recent, and names
each in ``hidden``. It never shows a false zero.

**An overlaid slot** (CRM-Q20-3). In Mirror mode an approved plan can say
that a Zoho module plays a core slot. The core table of that slot then holds
no record, so each count of it would be a false zero. The read names the slot
and its module in ``overlays``, sets each part of :data:`OVERLAY_HIDDEN` to
null, and names it in ``hidden``.

No email timeline and no change log: Recent reads ``crm_status_changes`` and
``crm_leads`` only (rule 5).

**Places filled** (CRX 11b-1, task 6241). With ``CRM_PLACES_ORGS`` on, in
Native mode, ``places_filled`` holds, for leads, contacts and companies, the
records with a place and all records of the list. It counts with the rule of
``places.has_place``, so ``total - with_place`` is the list with ``place=none``.
Off the flag, the key is left out. An overlaid slot is null.

**Targets** (CRX 9c, task 6151). With ``CRM_TARGETS_ORGS`` on, in Native mode,
``targets`` holds the lines of this month and this quarter that the member reads,
from ``targets.home_targets``. Its won side is the one of Win/loss. Off the flag,
the key is left out and no statement reads ``crm_targets``.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException
from gateway.app_home_flag import app_home_allowed
from gateway.routes.crm import activities
from gateway.routes.crm.aggregate import my_close_passed_deals, my_overdue_deals
from gateway.routes.crm.core import (
    CLOSING_TYPES,
    DEALS,
    OPEN_LEAD_SQL,
    WEIGHTED_TYPES,
    _tenant_session,
    current_tenant,
    default_pipeline_id,
    is_mirror_mode,
    now,
    pipeline_scope_sql,
    router,
)
from gateway.routes.crm.currency import (
    CURRENCY_SQL,
    DEFAULT_CURRENCY,
    normalise_currency,
    ordered_currencies,
)
from gateway.routes.crm.field_sql import crm_zone
from gateway.routes.crm.flags import places_allowed, targets_allowed
from gateway.routes.crm.mapping_plans import approved_overlays
from gateway.routes.crm.pipeline import _LANE_SQL, _board_lanes
from gateway.routes.crm.places import HAS_PLACE_SQL
from gateway.routes.crm.records import list_query
from gateway.routes.crm.reports import MoneyTotals, pipeline_totals
from gateway.routes.crm.targets import HomeTargets, home_targets
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

#: §4.6.2: the most rows of each kind in Needs me, then a "more" mark.
NEEDS_ME_ROWS = 5
#: §4.6.2: the most rows in Recent, then a "more" mark.
RECENT_ROWS = 6
#: §4.6.2: the most pipeline tiles in Places, then "All pipelines".
PLACE_TILES = 12
#: Rule 4 and the Recent region: the window of a new lead and of a stage move.
WINDOW_DAYS = 7

#: Rule 6: what the page hides in Mirror mode, by the key of this answer.
MIRROR_HIDDEN: tuple[str, ...] = (
    "numbers.won_this_month",
    "needs_me.overdue_deals",
    "recent.stage_moves",
    "recent.won_lost",
)

#: An approved overlay (CRM-Q20-3, ``crm_platform.md`` §18.13.5) says that a
#: Zoho module plays a core slot, so the core table of that slot holds no
#: record. The read then hides each part that counts that table, and never
#: shows its zero. The keys of each slot.
OVERLAY_HIDDEN: dict[str, tuple[str, ...]] = {
    "deal": ("header.open_deals", "header.pipelines", "numbers.open", "numbers.closing_this_month",
             "numbers.won_this_month", "places.pipelines", "places.pipelines_total",
             "needs_me.overdue_deals",
             "needs_me.close_passed_deals", "recent.stage_moves", "recent.won_lost"),
    "lead": ("places.leads", "needs_me.new_leads", "recent.leads"),
    "contact": ("places.contacts",),
    "company": ("places.companies",),
}

#: The 404 of an org outside ``APP_HOME_ORGS``. A named code, so the chat
#: tool does not read it as the bare 404 of the CRM kill switch.
HOME_OFF = {"code": "app_home_off",
            "message": "The CRM Home is not on for this organization."}


def _now() -> datetime:
    """The one clock of this read: ``core.now``, so a test freezes it here."""
    return now()


# ── Models ──────────────────────────────────────────────────────────────────

class AmountOther(BaseModel):
    """The amount of one other currency."""

    currency: str
    amount: float


class OpenNumber(BaseModel):
    """The open pipeline: the totals of ``GET /crm/reports/pipeline``."""

    count: int
    currency: str = DEFAULT_CURRENCY
    amount: float
    weighted: float
    others: list[MoneyTotals] = []


class DealCount(BaseModel):
    """A count of deals and their amount, one currency at a time."""

    count: int
    currency: str = DEFAULT_CURRENCY
    amount: float
    others: list[AmountOther] = []


class WonNumber(DealCount):
    #: Won deals with no ``closed_at``. They are in no month (reports fact 4).
    closed_without_date: int = 0


class Numbers(BaseModel):
    #: Null when the deal slot is overlaid. Each null key is in ``hidden``.
    open: OpenNumber | None
    closing_this_month: DealCount | None
    #: Null in Mirror mode (rule 6).
    won_this_month: WonNumber | None
    my_overdue_followups: int


class StageCount(BaseModel):
    status_id: str
    name: str
    type: str
    count: int


class PipelineTile(BaseModel):
    """One deal pipeline: its open deals and its deals by stage. No weighted
    value (§4.6.9a, Places)."""

    #: Null for the one tile of an org with no deal pipeline.
    id: str | None
    name: str
    is_default: bool
    #: True when the tile counts by ``pipeline_id`` (2 or more pipelines), so
    #: its link names the pipeline. False: the tile is the whole board.
    scoped: bool
    #: Deals whose stage type is not won and not lost, as the deal list
    #: ``state=open`` counts them. So it holds an ``on_hold`` deal, and
    #: ``header.open_deals`` (the pipeline report) does not.
    open_count: int
    currency: str = DEFAULT_CURRENCY
    amount: float
    others: list[AmountOther] = []
    #: Each lane of the board, in the order of the board read.
    stages: list[StageCount]


class Places(BaseModel):
    #: Null when the deal slot is overlaid.
    pipelines: list[PipelineTile] | None
    #: Null when the deal slot is overlaid, as ``header.pipelines``.
    pipelines_total: int | None
    #: The stage types that a tile's ``open_count`` leaves out.
    open_count_excludes: list[str] = list(CLOSING_TYPES)
    #: Each count is null when its slot is overlaid.
    leads: int | None
    contacts: int | None
    companies: int | None


class PlaceFill(BaseModel):
    """The records of one list that name a place, and all of them."""

    with_place: int
    total: int


class PlacesFilled(BaseModel):
    #: Each is null when its slot is overlaid.
    leads: PlaceFill | None
    contacts: PlaceFill | None
    companies: PlaceFill | None


class NeedsItem(BaseModel):
    #: ``deal``, ``lead``, ``contact`` or ``organization``.
    kind: str
    record_id: str
    name: str | None
    stage: str | None = None
    subject: str | None = None
    #: The instant or the day of the row: the stage clock, the close date,
    #: the due time or the create time. ISO text.
    at: str | None = None
    limit_days: int | None = None


class NeedsMe(BaseModel):
    #: Null in Mirror mode (rule 6), and when the deal slot is overlaid.
    overdue_deals: list[NeedsItem] | None
    close_passed_deals: list[NeedsItem] | None
    due_today: list[NeedsItem]
    #: Null when the lead slot is overlaid.
    new_leads: list[NeedsItem] | None
    #: True for a kind with more rows than :data:`NEEDS_ME_ROWS`.
    more: dict[str, bool]


class RecentItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    #: ``stage_move``, ``won``, ``lost`` or ``lead``.
    kind: str
    record_id: str
    name: str | None
    from_: str | None = Field(default=None, alias="from")
    to: str | None = None
    at: str


class Recent(BaseModel):
    items: list[RecentItem]
    more: bool


class Header(BaseModel):
    #: The count of ``numbers.open``, the pipeline report: deals in a stage
    #: of the types of ``open_deals_types``. Null when the deal slot is overlaid.
    open_deals: int | None
    open_deals_types: list[str] = list(WEIGHTED_TYPES)
    #: Null when the deal slot is overlaid: the module of the slot has no
    #: pipeline here, so the count of ``crm_pipelines`` names no board.
    pipelines: int | None


class CrmHome(BaseModel):
    #: ``native`` or ``mirror``.
    mode: str
    #: The keys that the page hides (rule 6, and each overlaid slot). Each
    #: hidden value is null or left out, never a zero. Empty in Native mode.
    hidden: list[str]
    #: Each core slot that a Zoho module plays, and the module.
    overlays: dict[str, str] = {}
    #: The member's zone, which names ``today``.
    zone: str
    #: The CRM zone, which names the month.
    crm_zone: str
    today: date
    #: Today in the CRM zone (AH-5). "Won this month" counts ``closed_at``
    #: from ``month_start`` to this day, and its link sends the same range.
    crm_today: date
    month_start: date
    header: Header
    numbers: Numbers
    places: Places
    needs_me: NeedsMe
    recent: Recent
    #: CRX 9c (task 6151): the target lines of this month and of this quarter that
    #: the member reads on the Home: the company and their own, for each
    #: pipeline (``targets.read_lines``). Left OUT while ``CRM_TARGETS_ORGS`` does
    #: not hold the org, and in Mirror mode. Then the body is as before, and no
    #: statement reads a target.
    targets: HomeTargets | None = Field(default=None, exclude_if=lambda value: value is None)
    #: CRX 11b-1: how many records of each list name a place. Left OUT while
    #: ``CRM_PLACES_ORGS`` does not hold the org, and in Mirror mode.
    places_filled: PlacesFilled | None = Field(
        default=None, exclude_if=lambda value: value is None)


# ── New statements: each names organization_id on each side of each join ────

#: The deal pipelines in the order of ``GET /crm/pipelines``.
_PIPELINES_SQL = (
    "SELECT id, name, is_default FROM crm_pipelines "
    "WHERE organization_id = CAST(:org AS uuid) AND kind = 'deal' "
    "ORDER BY is_default DESC, position, created_at, id"
)

#: The deals of each lane and currency, for one tile. ``{scope}`` is empty or
#: `` AND `` plus ``core.pipeline_scope_sql``.
_LANE_MONEY_SQL = (
    f"SELECT status_id, {CURRENCY_SQL} AS currency, count(*) AS count, "
    "COALESCE(SUM(amount), 0) AS amount FROM crm_deals "
    "WHERE organization_id = CAST(:org AS uuid){scope} "
    f"GROUP BY status_id, {CURRENCY_SQL}"
)

#: The deals of a list WHERE, by currency. ``{where}`` comes from
#: ``records.list_query`` and holds the org term of this module.
_LIST_MONEY_SQL = (
    f"SELECT {CURRENCY_SQL} AS currency, count(*) AS count, "
    "COALESCE(SUM(amount), 0) AS amount FROM crm_deals{where} "
    f"GROUP BY {CURRENCY_SQL}"
)

#: The org term that this module adds to each list WHERE.
_LIST_ORG = "organization_id = CAST(:home_org AS uuid)"

#: Won deals with no close time (reports fact 4).
_WON_NO_DATE_SQL = (
    "SELECT count(*) AS total FROM crm_deals d "
    "JOIN crm_deal_statuses s ON s.id = d.status_id "
    "AND s.organization_id = d.organization_id "
    "WHERE d.organization_id = CAST(:org AS uuid) AND s.type = 'won' "
    "AND d.closed_at IS NULL"
)

#: The default count of each list (§4.6.9a, Places). A lead counts while it is
#: open (rule 8), as ``GET /crm/leads`` shows it.
_COUNT_SQL: dict[str, str] = {
    "leads": "SELECT count(*) AS total FROM crm_leads "
             f"WHERE organization_id = CAST(:org AS uuid) AND {OPEN_LEAD_SQL}",
    "contacts": "SELECT count(*) AS total FROM crm_contacts "
                "WHERE organization_id = CAST(:org AS uuid)",
    "companies": "SELECT count(*) AS total FROM crm_companies "
                 "WHERE organization_id = CAST(:org AS uuid)",
}

#: Each count of :data:`_COUNT_SQL` with the records that name a place, so the
#: total is the total of the tile and of the list (CRX 11b-1).
_FILLED_SQL: dict[str, str] = {
    key: sql.replace(
        "count(*) AS total",
        f"count(*) AS total, count(*) FILTER (WHERE {HAS_PLACE_SQL}) AS with_place")
    for key, sql in _COUNT_SQL.items()
}

#: My open leads, made in the window (rule 4). No column records the time of
#: assignment, so "new" is the create time.
_MY_NEW_LEADS_SQL = (
    "SELECT id, lead_name, created_at FROM crm_leads "
    "WHERE organization_id = CAST(:org AS uuid) AND lower(owner_email) = :member "
    f"AND created_at >= :since AND {OPEN_LEAD_SQL} "
    "ORDER BY created_at DESC, id LIMIT :limit"
)

#: The newest open leads of the org, in the window.
_RECENT_LEADS_SQL = (
    "SELECT id, lead_name, created_at FROM crm_leads "
    "WHERE organization_id = CAST(:org AS uuid) "
    f"AND created_at >= :since AND {OPEN_LEAD_SQL} "
    "ORDER BY created_at DESC, id LIMIT :limit"
)

#: The stage moves of deals in the window, from ``crm_status_changes`` (rule
#: 5). The log stores stage NAMES, so the type of the new stage is the type
#: of the stage of that name in the org. An ``entered`` row (CRX 4a) is the
#: birth of a deal and no move, so it is never here.
_RECENT_MOVES_SQL = (
    "SELECT sc.id, sc.entity_id, d.name, sc.from_status, sc.to_status, sc.changed_at, "
    "(SELECT s.type FROM crm_deal_statuses s "
    "WHERE s.organization_id = sc.organization_id AND s.name = sc.to_status "
    "ORDER BY s.position, s.id LIMIT 1) AS to_type "
    "FROM crm_status_changes sc "
    "JOIN crm_deals d ON d.id = sc.entity_id AND d.organization_id = sc.organization_id "
    "WHERE sc.organization_id = CAST(:org AS uuid) AND sc.entity_type = 'deal' "
    "AND sc.event = 'move' "
    "AND sc.changed_at >= :since "
    "ORDER BY sc.changed_at DESC, sc.id LIMIT :limit"
)


# ── Helpers ─────────────────────────────────────────────────────────────────

def _iso(value: Any) -> str | None:
    return None if value is None else value.isoformat()


def _money(rows: list[tuple[str, int, float]]) -> tuple[int, str, float, list[AmountOther]]:
    """Count, primary currency, its amount, and the other currencies, from
    ``(currency, count, amount)`` rows. Never adds two currencies."""
    by_code: dict[str, list[float]] = {}
    for code, count, amount in rows:
        slot = by_code.setdefault(normalise_currency(code), [0, 0.0])
        slot[0] += int(count or 0)
        slot[1] += float(amount or 0)
    live = [c for c in ordered_currencies(by_code) if by_code[c][0]]
    total = sum(int(v[0]) for v in by_code.values())
    if not live:
        return total, DEFAULT_CURRENCY, 0.0, []
    primary = live[0]
    return total, primary, by_code[primary][1], [
        AmountOther(currency=c, amount=by_code[c][1]) for c in live[1:]
    ]


def _deal_count(rows: list[tuple[str, int, float]]) -> DealCount:
    count, currency, amount, others = _money(rows)
    return DealCount(count=count, currency=currency, amount=amount, others=others)


def _list_params(**given: Any) -> SimpleNamespace:
    """The params of the deal list that a tile links to, in the shape that
    ``records.list_query`` reads. Each filter left out is None."""
    keys = (
        "q", "status_id", "owner", "source", "pipeline_id", "company_id", "contact_id",
        "created_from", "created_to", "updated_from", "updated_to", "close_from",
        "close_to", "closed_from", "closed_to", "state",
    )
    base: dict[str, Any] = dict.fromkeys(keys)
    base.update(sort=None, direction="desc", page=1, page_size=1,
                include_converted=False, custom=())
    base.update(given)
    return SimpleNamespace(**base)


async def _list_money(db: Any, user: UserContext, org: str, **filters: Any) -> DealCount:
    """The count and the amount of the deal list with *filters*. The WHERE is
    the list's own (``records.list_query``), so the tile equals the list."""
    query = await list_query(db, DEALS, _list_params(**filters), user)
    where = (f"{query.where} AND {_LIST_ORG}" if query.where else f" WHERE {_LIST_ORG}")
    rows = (await db.execute(
        text(_LIST_MONEY_SQL.format(where=where)), {**query.params, "home_org": org},
    )).fetchall()
    return _deal_count([(r.currency, r.count, r.amount) for r in rows])


async def _tile(db: Any, org: str, row: Any | None, *, scoped: bool,
                takes_unset: bool = False) -> PipelineTile:
    """One pipeline tile from the lanes of the board. *takes_unset* is the
    answer of ``core.pipeline_takes_unset`` for this pipeline, which the
    caller reads once for all tiles."""
    pipeline_id = str(row.id) if row is not None else None
    params: dict[str, Any] = {}
    scope = ""
    if scoped and pipeline_id:
        scope = " AND " + pipeline_scope_sql(takes_unset)
        params["pipeline_id"] = pipeline_id
    lanes = await _board_lanes(
        db, pipeline_id if scoped else None, _LANE_SQL + scope, params,
    )
    found = (await db.execute(
        text(_LANE_MONEY_SQL.format(scope=scope)), {**params, "org": org},
    )).fetchall()
    by_lane: dict[str, list[tuple[str, int, float]]] = {}
    for r in found:
        by_lane.setdefault(str(r.status_id), []).append((r.currency, r.count, r.amount))
    stages: list[StageCount] = []
    open_rows: list[tuple[str, int, float]] = []
    for lane in lanes:
        kind = str(getattr(lane, "type", "open") or "open")
        lane_rows = by_lane.get(str(lane.id), [])
        stages.append(StageCount(
            status_id=str(lane.id), name=str(lane.name), type=kind,
            count=sum(int(c or 0) for _, c, _ in lane_rows),
        ))
        if kind not in CLOSING_TYPES:
            open_rows += lane_rows
    count, currency, amount, others = _money(open_rows)
    return PipelineTile(
        id=pipeline_id,
        name=str(row.name) if row is not None else "Deals",
        is_default=bool(getattr(row, "is_default", True)) if row is not None else True,
        scoped=bool(scoped and pipeline_id),
        open_count=count, currency=currency, amount=amount, others=others,
        stages=stages,
    )


#: The slot of each count of Places.
_COUNT_SLOT = {"leads": "lead", "contacts": "contact", "companies": "company"}


async def _places(db: Any, org: str, overlays: dict[str, str]) -> Places:
    pipelines = (await db.execute(text(_PIPELINES_SQL), {"org": org})).fetchall()
    tiles: list[PipelineTile] | None = None
    if "deal" in overlays:
        tiles = None
    elif len(pipelines) < 2:
        # One board with no pipeline filter, as the user asked for (§4.6.9a).
        tiles = [await _tile(db, org, pipelines[0] if pipelines else None, scoped=False)]
    else:
        # `core.pipeline_takes_unset`, read once: with 2 or more pipelines, a
        # deal with no pipeline is on the board of the default one only.
        default = str(await default_pipeline_id(db) or "").lower()
        tiles = [await _tile(db, org, row, scoped=True,
                             takes_unset=str(row.id).lower() == default)
                 for row in pipelines[:PLACE_TILES]]
    counts = {
        key: (None if _COUNT_SLOT[key] in overlays
              else int((await db.execute(text(sql), {"org": org})).scalar() or 0))
        for key, sql in _COUNT_SQL.items()
    }
    return Places(pipelines=tiles,
                  pipelines_total=None if "deal" in overlays else len(pipelines), **counts)


async def _places_filled(db: Any, org: str, overlays: dict[str, str]) -> PlacesFilled:
    """The records with a place of each list (CRX 11b-1)."""
    out: dict[str, PlaceFill | None] = {}
    for key, sql in _FILLED_SQL.items():
        if _COUNT_SLOT[key] in overlays:
            out[key] = None
            continue
        row = (await db.execute(text(sql), {"org": org})).one()
        out[key] = PlaceFill(with_place=int(row.with_place or 0), total=int(row.total or 0))
    return PlacesFilled(**out)


def _capped(items: list[NeedsItem]) -> tuple[list[NeedsItem], bool]:
    return items[:NEEDS_ME_ROWS], len(items) > NEEDS_ME_ROWS


async def _needs_me(
    db: Any, user: UserContext, org: str, *, today: date, tz: ZoneInfo, mirror: bool,
    since: datetime, member: str, overlays: dict[str, str] | None = None,
) -> NeedsMe:
    wanted = NEEDS_ME_ROWS + 1
    more: dict[str, bool] = {}
    overlays = overlays or {}
    overdue: list[NeedsItem] | None = None
    passed: list[NeedsItem] | None = None
    leads: list[NeedsItem] | None = None
    if not mirror and "deal" not in overlays:
        overdue, more["overdue_deals"] = _capped([
            NeedsItem(kind="deal", record_id=r["id"], name=r["name"], stage=r["stage"],
                      at=_iso(r["status_changed_at"]), limit_days=r["limit_days"])
            for r in await my_overdue_deals(db, user, limit=wanted)
        ])
    if "deal" not in overlays:
        passed, more["close_passed_deals"] = _capped([
            NeedsItem(kind="deal", record_id=r["id"], name=r["name"], stage=r["stage"],
                      at=_iso(r["expected_close_date"]))
            for r in await my_close_passed_deals(db, user, today=today, limit=wanted)
        ])
    due, more["due_today"] = _capped([
        NeedsItem(kind=r["record_kind"], record_id=r["record_id"], name=r["label"],
                  subject=r["subject"], at=_iso(r["due_at"]))
        for r in await activities.my_due_activities(db, user, today=today, tz=tz,
                                                    limit=wanted)
        if r["fresh"]
    ])
    if "lead" not in overlays:
        rows = (await db.execute(text(_MY_NEW_LEADS_SQL), {
            "org": org, "member": member, "since": since, "limit": wanted,
        })).fetchall()
        leads, more["new_leads"] = _capped([
            NeedsItem(kind="lead", record_id=str(r.id), name=r.lead_name,
                      at=_iso(r.created_at))
            for r in rows
        ])
    return NeedsMe(overdue_deals=overdue, close_passed_deals=passed, due_today=due,
                   new_leads=leads, more=more)


async def _recent(db: Any, org: str, *, since: datetime, mirror: bool,
                  overlays: dict[str, str] | None = None) -> Recent:
    wanted = RECENT_ROWS + 1
    items: list[RecentItem] = []
    overlays = overlays or {}
    if not mirror and "deal" not in overlays:
        for r in (await db.execute(text(_RECENT_MOVES_SQL), {
            "org": org, "since": since, "limit": wanted,
        })).fetchall():
            to_type = str(r.to_type or "")
            items.append(RecentItem(
                kind=to_type if to_type in CLOSING_TYPES else "stage_move",
                record_id=str(r.entity_id), name=r.name, from_=r.from_status,
                to=r.to_status, at=r.changed_at.isoformat(),
            ))
    lead_rows = [] if "lead" in overlays else (await db.execute(text(_RECENT_LEADS_SQL), {
        "org": org, "since": since, "limit": wanted,
    })).fetchall()
    for r in lead_rows:
        items.append(RecentItem(kind="lead", record_id=str(r.id), name=r.lead_name,
                                at=r.created_at.isoformat()))
    items.sort(key=lambda i: i.at, reverse=True)
    return Recent(items=items[:RECENT_ROWS], more=len(items) > RECENT_ROWS)


# ── The route ───────────────────────────────────────────────────────────────

@router.get("/home", response_model=CrmHome)
async def crm_home(user: UserContext = Depends(get_current_user)) -> CrmHome:
    """The CRM Home: numbers, places, needs me and recent, in one read.

    See the module docstring for where each number comes from. The org is
    the bound tenant, and the member is the session's address.
    """
    from gateway.routes.projects.personal import stored_zone, zone_name

    if not app_home_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail=HOME_OFF)
    org = current_tenant()
    member = (getattr(user, "email", None) or "").strip().lower()
    if not org or not member:
        raise HTTPException(status_code=404, detail=HOME_OFF)
    org = str(org)
    clock = _now()
    since = clock - timedelta(days=WINDOW_DAYS)
    async with _tenant_session() as db:
        mirror = await is_mirror_mode(db, org)
        zone = zone_name(await stored_zone(db, member))
        tz = ZoneInfo(zone)
        today = clock.astimezone(tz).date()
        month_zone = await crm_zone(db, org)
        crm_today = clock.astimezone(ZoneInfo(month_zone)).date()
        month_start = crm_today.replace(day=1)
        month_end = crm_today.replace(
            day=calendar.monthrange(crm_today.year, crm_today.month)[1])

        # One read of the approved roles: empty in Native mode (CRM-Q20-2).
        overlays = {slot: module for slot, module in
                    (await approved_overlays(db, org)).items() if slot in OVERLAY_HIDDEN}
        deals_here = "deal" not in overlays
        open_number: OpenNumber | None = None
        closing: DealCount | None = None
        if deals_here:
            report = await pipeline_totals(db)
            open_number = OpenNumber(count=report.count, currency=report.currency,
                                     amount=report.amount, weighted=report.weighted,
                                     others=report.others)
            closing = await _list_money(
                db, user, org, state="open",
                close_from=month_start.isoformat(), close_to=month_end.isoformat())
        won: WonNumber | None = None
        if not mirror:
            got = await _list_money(
                db, user, org, state="won",
                closed_from=month_start.isoformat(), closed_to=crm_today.isoformat())
            no_date = int((await db.execute(
                text(_WON_NO_DATE_SQL), {"org": org})).scalar() or 0)
            won = WonNumber(**got.model_dump(), closed_without_date=no_date)
        overdue_followups = await activities.my_overdue_followup_count(
            db, user, today=today, tz=tz)
        places = await _places(db, org, overlays)
        needs = await _needs_me(db, user, org, today=today, tz=tz, mirror=mirror,
                                since=since, member=member, overlays=overlays)
        recent = await _recent(db, org, since=since, mirror=mirror, overlays=overlays)
        targets = (await home_targets(db, user)
                   if not mirror and targets_allowed(org) else None)
        filled = (await _places_filled(db, org, overlays)
                  if not mirror and places_allowed(org) else None)
    hidden = list(MIRROR_HIDDEN) if mirror else []
    for slot in overlays:
        hidden += [key for key in OVERLAY_HIDDEN[slot] if key not in hidden]
    return CrmHome(
        mode="mirror" if mirror else "native",
        hidden=hidden, overlays=overlays,
        zone=zone, crm_zone=month_zone, today=today, crm_today=crm_today,
        month_start=month_start,
        header=Header(open_deals=open_number.count if open_number else None,
                      pipelines=places.pipelines_total),
        numbers=Numbers(open=open_number, closing_this_month=closing,
                        won_this_month=won, my_overdue_followups=overdue_followups),
        places=places, needs_me=needs, recent=recent, targets=targets,
        places_filled=filled,
    )
