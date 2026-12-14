"""CRM · the flow chart and the cumulative flow (CRX rung 5c, task 6113).

Spec: ``project-docs/specs/crm_complete.md`` §7a, "5c. The flow chart and the
cumulative flow".

    GET /crm/reports/flow                  source → lead outcome → deal outcome
    GET /crm/reports/flow/records          the records of one band, 50 a page
    GET /crm/reports/cumulative            the records in each stage, week by week
    GET /crm/reports/cumulative/records    the records of one stage at one day

**Read only, and dark.** The CRM router runs the kill switch (404),
``feature:crm`` (403) and the access rule (403). Then ``flags.require_crm_flow``
gives 404 to an org off ``CRM_FLOW_ORGS``, or off ``CRM_FUNNEL_ORGS``: the two
charts stand under the funnel and share its choices. A Mirror organization gets
409, unless it may read its moves (CRX 7b): ``funnel._open`` asks
``core.refuse_unread_moves``, so the charts and the funnel always agree.

The inputs are the ones of the funnel (``funnel.FunnelAsk``), and each rule that
this module names by number is a rule of ``funnel.py``.

The flow
========

1. **One cohort.** It is ``funnel._cohort``, so each column adds up to
   ``entered`` of the funnel with the same inputs. The leads of a lead pipeline
   go on into the deal pipeline that they feed, so the flow of leads is always
   the one of the chain.
2. **The lead outcome.** "Became a deal": the lead has a deal, which is
   "Deal created" of the funnel. Else "Lost": the lead is in a Lost stage now.
   Else "Still open".
3. **The deal outcome.** "Won": the deal reached Won, as in the funnel, so a deal
   that was opened again counts as won. Else "Lost" and "Still open", by the
   stage of now. "In another pipeline" is ``deals_elsewhere`` of the funnel.
4. **The sources.** Two spellings of one source are one source, as in the
   ``source`` of the funnel, and a value group is one source (2b). The 6 largest
   show, and "Other sources" holds the rest. "No source" is a row of its own.
5. A deal pipeline has no lead outcome: its flow has two columns.

The cumulative flow
===================

1. **What a point is.** The records in each stage at the END of one day, on the
   clock of the CRM zone. Each Sunday is a point for a span of up to 26 weeks,
   and else the last day of each month, 24 points at most. The last point is the
   last day of the window. When that is today, the point is NOW.
2. **The board.** The point of now counts by ``status_id``. So for each stage it
   holds: the point of now, plus ``no_date``, plus ``left_out``, equals the lane
   of the board with the same filters. A chain shows both boards: the open leads
   of the one pipeline, and each deal of the other. A lead that became a deal
   leaves its board at that time (``core.OPEN_LEAD_SQL``).
3. **No date, no week.** A record with no entry date (rule 1) is in no point.
   ``no_date`` counts it, by its stage of now.
4. **The past.** The log says the stage of a past day: the last row at or before
   it, by the rules of "Which log rows count". Before the first move, the record
   is in the ``from`` of that move. A row of the backfill is a start, and never a
   move: it dates the entry, and its stage is the one of the day of the backfill.
   So a record with no move is drawn in its stage of now, and ``estimated``
   counts it. A record whose stage of now is not the last one of the log, or
   whose last row is of another pipeline, is counted there too.
5. A record that moved here from another pipeline counts from its first row here.
   One that left counts in its pipeline of now only, and a deleted one nowhere.
   A stage that is deleted is "Deleted stages".

Fences: ``tests/unit/test_crm_flow_r8.py`` (R8).
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Query
from gateway.crm_sync import value_groups as vg
from gateway.routes.crm import value_groups
from gateway.routes.crm.core import (
    OPEN_LEAD_SQL,
    _tenant_session,
    current_tenant,
    now,
    parse_iso_date,
    router,
)
from gateway.routes.crm.flags import require_crm_flow
from gateway.routes.crm.funnel import (
    DEFAULT_LEADS,
    PAGE_SIZE,
    FunnelAsk,
    FunnelPipeline,
    _bare,
    _Cohort,
    _filters,
    _Funnel,
    _half_ctes,
    _open,
    _pipeline,
)
from gateway.routes.crm.records import refuse_nul
from pydantic import BaseModel
from sqlalchemy import text

#: The sources that the flow shows by name. "Other sources" holds the rest.
SOURCES = 6
#: The longest span in weeks. A longer one is in months.
WEEKS = 26
#: The most points of a chart in months.
MONTHS = 24

#: The keys of the two sources that are no stored value.
NO_SOURCE, OTHER = "none", "other"
#: The outcome keys, in the order of the chart, with the words to show.
LEAD_OUTCOMES = {
    "lead:deal": "Became a deal", "lead:lost": "Lost", "lead:open": "Still open",
}
DEAL_OUTCOMES = {
    "deal:won": "Won", "deal:lost": "Lost", "deal:open": "Still open",
    "deal:elsewhere": "In another pipeline",
}
#: The key of the stages that the CRM holds no more.
GONE = "gone"


# ── The answers ─────────────────────────────────────────────────────────────


class FlowNode(BaseModel):
    """One source, or one outcome."""

    #: Send it as ``start`` or ``end`` to ``/crm/reports/flow/records``.
    key: str
    label: str
    records: int


class FlowBand(BaseModel):
    """The records that went from one node to the next."""

    start: str
    end: str
    records: int


class FlowReport(BaseModel):
    """``GET /crm/reports/flow``. Each band holds one record or more."""

    pipeline: FunnelPipeline
    #: The deal pipeline that the leads feed, or null for a deal pipeline.
    feeds: FunnelPipeline | None
    date_from: str | None
    date_to: str | None
    zone: str
    #: As in the funnel. Empty: no lead has the source of the question.
    source_values: list[str] | None
    recorded_only: bool
    #: The records of the cohort: ``entered`` of the funnel.
    entered: int
    estimated: int
    estimates_left_out: int
    undated: int
    #: The sources, the most records first, then "Other sources", then "No source".
    sources: list[FlowNode]
    #: Empty for a deal pipeline.
    lead_outcomes: list[FlowNode]
    deal_outcomes: list[FlowNode]
    bands: list[FlowBand]


class FlowRecord(BaseModel):
    """One record of a band, or of a stage."""

    id: str
    #: ``lead`` or ``deal``.
    kind: str
    name: str
    owner_email: str | None
    #: The name of its stage now. For a lead with a deal, the stage of the deal.
    stage: str
    deal_name: str | None = None


class FlowRecords(BaseModel):
    """One page of records. ``total`` is the count of the band or of the cell."""

    total: int
    #: The page of this answer, from 1.
    page: int
    page_size: int = PAGE_SIZE
    rows: list[FlowRecord]


class FlowPoint(BaseModel):
    """One column of the cumulative flow."""

    #: The day, ``YYYY-MM-DD``, whose end it counts.
    day: str
    #: The point is now, and not the end of a day.
    now: bool


class FlowStage(BaseModel):
    """One stage of the cumulative flow."""

    #: Send it as ``stage`` to ``/crm/reports/cumulative/records``.
    key: str
    label: str
    #: The type of the stage (``open``, ``ongoing``, ``on_hold``, ``won``,
    #: ``lost``), or ``gone``.
    type: str
    #: ``lead`` or ``deal``: which half of a chain it is in.
    half: str
    #: The records at each point.
    counts: list[int]
    #: The records in the stage now that have no entry date.
    no_date: int
    #: The records in the stage now that ``recorded_only`` left out.
    left_out: int


class CumulativeReport(BaseModel):
    """``GET /crm/reports/cumulative``."""

    pipeline: FunnelPipeline
    feeds: FunnelPipeline | None
    date_from: str | None
    date_to: str | None
    zone: str
    source_values: list[str] | None
    recorded_only: bool
    #: ``week`` or ``month``.
    unit: str
    #: The points start after the start of the window (:data:`MONTHS`).
    cut: bool
    points: list[FlowPoint]
    #: In the order of the board, the leads first.
    stages: list[FlowStage]
    #: The records on the board now whose past is an estimate.
    estimated: int
    #: The sum of ``no_date`` of each stage.
    no_date: int
    #: The sum of ``left_out`` of each stage.
    estimates_left_out: int


# ── The flow ────────────────────────────────────────────────────────────────


async def _flow_ask(db: Any, ask: FunnelAsk) -> None:
    """The flow of leads is the one of the chain, whatever the caller asked."""
    if ask.pipeline.lower() == DEFAULT_LEADS:
        ask.chain = True
    else:
        ask.chain = (await _pipeline(db, ask.pipeline)).kind == "lead"


def _flow_sql(funnel: _Funnel, cohort: _Cohort) -> str:
    """The cohort with its source and its outcomes, as the CTE ``flow``."""
    chain = len(funnel.halves) > 1
    lead = "src.id = c.id" if chain else (
        "src.id = (SELECT d.lead_id FROM crm_deals d WHERE d.id = c.id)")
    lead_out = ("CASE WHEN c.deal_id IS NOT NULL THEN 'lead:deal' "
                "WHEN c.lost THEN 'lead:lost' ELSE 'lead:open' END") if chain else (
        "CAST(NULL AS text)")
    deal_out = (f"CASE WHEN c.elsewhere THEN 'deal:elsewhere' "
                f"WHEN c.furthest = {funnel.end} THEN 'deal:won' "
                "WHEN c.lost THEN 'deal:lost' ELSE 'deal:open' END")
    if chain:
        deal_out = f"CASE WHEN c.deal_id IS NOT NULL THEN {deal_out} END"
    return (
        f"{cohort.sql}, flow AS (SELECT c.*, src.lead_source AS source, "
        f"{lead_out} AS lead_out, {deal_out} AS deal_out FROM cohort c "
        f"LEFT JOIN crm_leads src ON {lead} AND src.organization_id = CAST(:org AS uuid))"
    )


@dataclass(frozen=True)
class _Source:
    """One source of the chart, and the stored values that it counts."""

    key: str
    label: str
    #: None is "no source": a NULL, or a blank value.
    values: list[str] | None
    records: int


async def _sources(db: Any, raw: dict[str | None, int]) -> list[_Source]:
    """The stored sources as the sources of the chart (rule 4 of the flow)."""
    stored = [(v, n) for v, n in raw.items() if v and v.strip()]
    blank = sum(n for v, n in raw.items() if not (v and v.strip()))
    named: list[tuple[str, list[str], int]] = []
    field = value_groups.field_of("leads", "lead_source")
    if field is not None:
        rows = vg.rows_of(stored, vg.approved(await value_groups.read_groups(db, field)))
        named = [(r.name, [v for v, _n in r.values], r.count) for r in rows if r.values]
    else:
        same: dict[str, list[tuple[str, int]]] = {}
        for value, n in sorted(stored, key=lambda s: (-s[1], s[0])):
            same.setdefault(_bare(value) or value, []).append((value, n))
        named = [(s[0][0], [v for v, _n in s], sum(n for _v, n in s)) for s in same.values()]
    named.sort(key=lambda s: (-s[2], s[0].lower()))
    out = [_Source(f"source:{label}", vg.shown(label), values, n)
           for label, values, n in named[:SOURCES]]
    rest = named[SOURCES:]
    if rest:
        out.append(_Source(OTHER, "Other sources", [v for s in rest for v in s[1]],
                           sum(s[2] for s in rest)))
    if blank:
        out.append(_Source(NO_SOURCE, "No source", None, blank))
    return out


async def _bands(
    db: Any, funnel: _Funnel, cohort: _Cohort,
) -> tuple[list[_Source], list[tuple[_Source, str | None, str | None, int]]]:
    """The sources of the cohort, and its records by source and outcome."""
    rows = (await db.execute(text(
        f"{_flow_sql(funnel, cohort)} SELECT f.source, f.lead_out, f.deal_out, "
        "count(*) AS n FROM flow f GROUP BY 1, 2, 3"
    ), cohort.binds)).fetchall()
    raw: dict[str | None, int] = {}
    for r in rows:
        raw[r.source] = raw.get(r.source, 0) + int(r.n)
    sources = await _sources(db, raw)
    home = {v: s for s in sources for v in s.values or []}
    none = next((s for s in sources if s.key == NO_SOURCE), None)
    return sources, [(home.get(r.source) or none, r.lead_out, r.deal_out, int(r.n))  # type: ignore[misc]
                     for r in rows]


def _nodes(words: dict[str, str], counts: dict[str, int]) -> list[FlowNode]:
    return [FlowNode(key=k, label=words[k], records=counts[k]) for k in words if counts.get(k)]


@router.get(
    "/reports/flow", response_model=FlowReport, dependencies=[Depends(require_crm_flow)],
)
async def flow_report(
    ask: FunnelAsk = Depends(),
    user: UserContext = Depends(get_current_user),
) -> FlowReport:
    """Where the records of one pipeline came from, and how they ended.

    The module docstring holds the rules. 404: the flag is off, or the pipeline
    is not one of this organization. 409: a Mirror CRM that may not read its
    moves. 422: an input that does not fit."""
    ask.check()
    async with _tenant_session() as db:
        await _flow_ask(db, ask)
        funnel, cohort, zone = await _open(db, ask, user)
        sources, cells = await _bands(db, funnel, cohort)
        totals = (await db.execute(text(
            f"{cohort.sql} SELECT (SELECT count(*) FROM cohort c WHERE c.estimated) "
            f"AS estimated, (SELECT count(*) FROM person p WHERE p.entered_at IS NULL "
            f"AND {cohort.recorded}) AS undated, (SELECT count(*) FROM person p "
            f"WHERE {cohort.window} AND NOT ({cohort.recorded})) AS left_out"
        ), cohort.binds)).one()
    bands: dict[tuple[str, str], int] = {}
    leads: dict[str, int] = {}
    deals: dict[str, int] = {}
    for source, lead, deal, n in cells:
        for start, end in ((source.key, lead or deal), (lead, deal)):
            if start and end:
                bands[start, end] = bands.get((start, end), 0) + n
        if lead:
            leads[lead] = leads.get(lead, 0) + n
        if deal:
            deals[deal] = deals.get(deal, 0) + n
    order = [*(s.key for s in sources), *LEAD_OUTCOMES, *DEAL_OUTCOMES]
    since, until = ask.window()
    return FlowReport(
        pipeline=funnel.halves[0].wire(),
        feeds=funnel.halves[1].wire() if len(funnel.halves) > 1 else None,
        date_from=since.isoformat() if since else None,
        date_to=until.isoformat() if until else None,
        zone=zone, source_values=cohort.sources, recorded_only=ask.recorded_only,
        entered=sum(s.records for s in sources),
        estimated=int(totals.estimated), undated=int(totals.undated),
        estimates_left_out=int(totals.left_out),
        sources=[FlowNode(key=s.key, label=s.label, records=s.records) for s in sources],
        lead_outcomes=_nodes(LEAD_OUTCOMES, leads),
        deal_outcomes=_nodes(DEAL_OUTCOMES, deals),
        bands=[FlowBand(start=s, end=e, records=n) for (s, e), n in sorted(
            bands.items(), key=lambda b: (order.index(b[0][0]), order.index(b[0][1])))],
    )


def _page_sql(source: str) -> str:
    """One page of the records of *source*, which has the columns of
    :class:`FlowRecord`, with the total on each row."""
    return (
        f", hit AS ({source}), page AS (SELECT h.*, row_number() OVER "
        "(ORDER BY lower(h.name), h.id) AS nth FROM hit h) "
        "SELECT t.total, p.* FROM (SELECT count(*) AS total FROM hit) t "
        "LEFT JOIN page p ON p.nth > CAST(:skip AS bigint) "
        f"AND p.nth <= CAST(:skip AS bigint) + {PAGE_SIZE} ORDER BY p.nth"
    )


def _page(found: list[Any], kind: str, page: int) -> FlowRecords:
    return FlowRecords(
        total=int(found[0].total) if found else 0, page=page,
        rows=[FlowRecord(
            id=str(r.id), kind=kind, name=r.name or "", owner_email=r.owner_email,
            stage=r.stage, deal_name=r.deal_name,
        ) for r in found if r.id is not None],
    )


@router.get(
    "/reports/flow/records", response_model=FlowRecords,
    dependencies=[Depends(require_crm_flow)],
)
async def flow_records(
    ask: FunnelAsk = Depends(),
    start: str = Query(description="The start of a band."),
    end: str = Query(description="The end of a band."),
    page: int = Query(1, ge=1, le=1_000_000),
    user: UserContext = Depends(get_current_user),
) -> FlowRecords:
    """The records of one band. 404: the chart has no such band now."""
    ask.check()
    refuse_nul([("start", start), ("end", end)])
    async with _tenant_session() as db:
        await _flow_ask(db, ask)
        funnel, cohort, _zone = await _open(db, ask, user)
        sources, _cells = await _bands(db, funnel, cohort)
        source = next((s for s in sources if s.key == start), None)
        if (source is None and start not in LEAD_OUTCOMES) or (
                end not in LEAD_OUTCOMES and end not in DEAL_OUTCOMES):
            raise HTTPException(
                status_code=404,
                detail="That band is not in the chart any more. Read the chart again.",
            )
        terms = [f"{'f.lead_out' if end in LEAD_OUTCOMES else 'f.deal_out'} = :end"]
        binds: dict[str, Any] = {**cohort.binds, "end": end, "skip": (page - 1) * PAGE_SIZE}
        if source is None:
            terms.append("f.lead_out = :start")
            binds["start"] = start
        elif source.values is None:
            terms.append("COALESCE(trim(f.source), '') = ''")
        else:
            terms.append("f.source = ANY(CAST(:band_sources AS text[]))")
            binds["band_sources"] = source.values
        found = (await db.execute(text(_flow_sql(funnel, cohort) + _page_sql(
            "SELECT f.id, f.name, f.owner_email, f.stage, f.deal_name FROM flow f "
            f"WHERE {' AND '.join(terms)}"
        )), binds)).fetchall()
    return _page(list(found), funnel.halves[0].kind.word, page)


# ── The cumulative flow ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Board:
    """One half of the funnel, as its own board."""

    funnel: _Funnel
    sql: str
    binds: dict[str, Any]

    @property
    def word(self) -> str:
        return self.funnel.halves[0].kind.word


async def _boards(db: Any, funnel: _Funnel, ask: FunnelAsk, user: Any) -> list[_Board]:
    out = []
    for half, places in zip(funnel.halves, funnel.places, strict=True):
        own = _Funnel((half,), (places,), funnel.steps)
        where, bound = await _filters(db, own, ask, user)
        k = half.kind.word
        # When the record left its board, and whether it is there now.
        left = (f", ({OPEN_LEAD_SQL}) AS on_board, r.converted_at" if k == "lead"
                else ", true AS on_board, CAST(NULL AS timestamptz) AS converted_at")
        ctes = _half_ctes(
            half, f"{half.kind.records} r WHERE {where}", base=0, mine="true", extra=left)
        recorded = "NOT n.estimated" if ask.recorded_only else "true"
        ctes += [
            # The first and the last row of a record that are not of the backfill.
            f"ends AS (SELECT DISTINCT ON (g.entity_id) g.*, "
            "first_value(g.to_id) OVER (PARTITION BY g.entity_id ORDER BY g.nth DESC) "
            "AS last_id, first_value(g.here) OVER (PARTITION BY g.entity_id "
            f"ORDER BY g.nth DESC) AS last_here FROM {k}_log g WHERE NOT g.filled ORDER BY g.entity_id, g.nth)",

            # Each visit to a stage, and the start of a record with no such row.
            f"visits AS (SELECT g.entity_id AS record, g.changed_at AS at, g.nth, "
            f"g.to_id AS stage, g.here FROM {k}_log g WHERE NOT g.filled UNION ALL "
            "SELECT n.id, LEAST(n.entered_at, e.changed_at), 0, "
            "CASE WHEN e.entity_id IS NULL THEN n.status_id ELSE e.from_id END, "
            "e.entity_id IS NULL OR (e.here AND e.starts AND e.from_step IS NOT NULL) "
            f"FROM {k}_now n LEFT JOIN ends e ON e.entity_id = n.id "
            "WHERE e.entity_id IS NULL OR e.event <> 'entered')",

            "spans AS (SELECT v.*, n.name, n.owner_email, n.stage AS stage_now, "
            "LEAST(v.next_at, CASE WHEN NOT n.on_board "
            "THEN COALESCE(n.converted_at, '-infinity'::timestamptz) END) AS until "
            "FROM (SELECT v.*, lead(v.at) OVER (PARTITION BY v.record "
            "ORDER BY v.at, v.nth) AS next_at FROM visits v) v "
            f"JOIN {k}_now n ON n.id = v.record "
            f"WHERE n.entered_at IS NOT NULL AND {recorded})",

            f"board AS (SELECT n.*, {recorded} AS kept, n.estimated OR "
            "(e.entity_id IS NOT NULL AND (e.last_id IS DISTINCT FROM n.status_id "
            "OR NOT e.last_here)) AS guessed "
            f"FROM {k}_now n LEFT JOIN ends e ON e.entity_id = n.id WHERE n.on_board)",
        ]
        bound |= {**half.binds(), "org": current_tenant()}
        bound |= {
            f"{k}_ids": [p.id for p in places], f"{k}_names": [p.name for p in places],
            f"{k}_types": [p.type for p in places], f"{k}_steps": [p.step for p in places],
            f"{k}_exact": [p.exact for p in places], f"{k}_guess": [p.guess for p in places],
        }
        out.append(_Board(own, "WITH " + ", ".join(ctes), bound))
    return out


def _clock(zone: str) -> Any:
    try:
        return ZoneInfo(zone)
    except (KeyError, ValueError):
        return UTC


def _end_of(day: date, clock: Any) -> datetime:
    """The first instant after *day* on *clock*."""
    return datetime.combine(day + timedelta(days=1), time(), tzinfo=clock).astimezone(UTC)


def _points(start: date, end: date) -> tuple[str, bool, list[date]]:
    """The unit, whether the points were cut, and the days, the oldest first. The
    last one is *end* (rule 1)."""
    start = min(start, end)
    if (end - start).days <= WEEKS * 7:
        sunday = start + timedelta(days=6 - start.weekday())
        days = []
        while sunday < end:
            days.append(sunday)
            sunday += timedelta(days=7)
        return "week", False, [*days, end]
    days = []
    at = start
    while True:
        last = at.replace(day=calendar.monthrange(at.year, at.month)[1])
        if last >= end:
            break
        days.append(last)
        at = last + timedelta(days=1)
    return "month", len(days) >= MONTHS, [*days[-(MONTHS - 1):], end]


async def _past(db: Any, board: _Board, ends: list[datetime]) -> dict[str, list[int]]:
    """The records in each stage at each of *ends*."""
    out: dict[str, list[int]] = {}
    if not ends:
        return out
    # A visit counts at each end that is after its start and not after its own end.
    rows = (await db.execute(text(
        f"{board.sql} SELECT s.stage, width_bucket(s.at, CAST(:ends AS timestamptz[])) AS a, "
        "width_bucket(s.until, CAST(:ends AS timestamptz[])) AS b, count(*) AS n "
        "FROM spans s WHERE s.here AND s.at < COALESCE(s.until, 'infinity'::timestamptz) "
        "GROUP BY 1, 2, 3"
    ), {**board.binds, "ends": ends})).fetchall()
    for r in rows:
        counts = out.setdefault(str(r.stage) if r.stage else GONE, [0] * len(ends))
        for i in range(int(r.a), len(ends) if r.b is None else int(r.b)):
            counts[i] += int(r.n)
    return out


@router.get(
    "/reports/cumulative", response_model=CumulativeReport,
    dependencies=[Depends(require_crm_flow)],
)
async def cumulative_report(
    ask: FunnelAsk = Depends(),
    user: UserContext = Depends(get_current_user),
) -> CumulativeReport:
    """The records in each stage, week by week. The module docstring holds the
    rules. 404, 409 and 422 as for the flow."""
    ask.check()
    since, until = ask.window()
    async with _tenant_session() as db:
        funnel, cohort, zone = await _open(db, ask, user)
        clock = _clock(zone)
        moment = now()
        today = moment.astimezone(clock).date()
        boards = await _boards(db, funnel, ask, user)
        lanes = []
        first = None
        for board in boards:
            rows = (await db.execute(text(
                f"{board.sql} SELECT b.status_id, "
                "count(*) FILTER (WHERE b.kept AND b.entered_at IS NOT NULL) AS drawn, "
                "count(*) FILTER (WHERE b.kept AND b.entered_at IS NULL) AS no_date, "
                "count(*) FILTER (WHERE NOT b.kept) AS left_out, "
                "count(*) FILTER (WHERE b.kept AND b.entered_at IS NOT NULL AND b.guessed) "
                "AS guessed, "
                "CAST(NULL AS timestamptz) AS first FROM board b GROUP BY 1 "
                "UNION ALL SELECT NULL, 0, 0, 0, 0, min(s.at) FROM spans s WHERE s.here"
            ), board.binds)).fetchall()
            lanes.append({str(r.status_id): r for r in rows if r.status_id is not None})
            starts = [r.first for r in rows if r.first is not None]
            first = min([s for s in [first, *starts] if s is not None], default=None)
        end = min(until, today) if until else today
        begin = since or (first.astimezone(clock).date() if first else end)
        unit, cut, days = _points(begin, end)
        live = end == today
        ends = [_end_of(d, clock) for d in (days[:-1] if live else days)]
        stages: list[FlowStage] = []
        guessed = 0
        for board, lane in zip(boards, lanes, strict=True):
            past = await _past(db, board, ends)
            guessed += sum(int(r.guessed) for r in lane.values())
            places = [(p.id, p.name, p.type, p.exact) for p in board.funnel.places[0]]
            for key, label, type_, exact in [*places, (GONE, "Deleted stages", GONE, False)]:
                here = lane.get(key)
                counts = past.get(key, [0] * len(ends))
                if live:
                    counts = [*counts, int(here.drawn) if here else 0]
                stage = FlowStage(
                    key=f"{board.word}:{key}", label=label, type=type_, half=board.word,
                    counts=counts, no_date=int(here.no_date) if here else 0,
                    left_out=int(here.left_out) if here else 0,
                )
                if exact or here is not None or any(counts):
                    stages.append(stage)
    return CumulativeReport(
        pipeline=funnel.halves[0].wire(),
        feeds=funnel.halves[1].wire() if len(funnel.halves) > 1 else None,
        date_from=since.isoformat() if since else None,
        date_to=until.isoformat() if until else None,
        zone=zone, source_values=cohort.sources, recorded_only=ask.recorded_only,
        unit=unit, cut=cut and unit == "month",
        points=[FlowPoint(day=d.isoformat(), now=live and d == end) for d in days],
        stages=stages, estimated=guessed,
        no_date=sum(s.no_date for s in stages),
        estimates_left_out=sum(s.left_out for s in stages),
    )


@router.get(
    "/reports/cumulative/records", response_model=FlowRecords,
    dependencies=[Depends(require_crm_flow)],
)
async def cumulative_records(
    ask: FunnelAsk = Depends(),
    stage: str = Query(description="The key of a stage."),
    on: str | None = Query(None, description="The day of a point. None: the records with no date."),
    page: int = Query(1, ge=1, le=1_000_000),
    user: UserContext = Depends(get_current_user),
) -> FlowRecords:
    """The records that one cell counts: a stage at one day, or the records of the
    stage with no date. 404: no such stage."""
    ask.check()
    refuse_nul([("stage", stage)])
    day = parse_iso_date("on", on)
    word, _colon, key = stage.partition(":")
    async with _tenant_session() as db:
        funnel, _cohort, zone = await _open(db, ask, user)
        board = next((b for b in await _boards(db, funnel, ask, user) if b.word == word), None)
        known = board is not None and key in {GONE, *(p.id for p in board.funnel.places[0])}
        if board is None or not known:
            raise HTTPException(
                status_code=404,
                detail="That stage is not in the chart any more. Read the chart again.",
            )
        clock = _clock(zone)
        binds = {**board.binds, "skip": (page - 1) * PAGE_SIZE}
        columns = "b.id, b.name, b.owner_email, b.stage, CAST(NULL AS text) AS deal_name"
        if day is None or day >= now().astimezone(clock).date():
            dated = "IS NULL" if day is None else "IS NOT NULL"
            hits = (f"SELECT {columns} FROM board b WHERE b.kept AND b.entered_at {dated} "
                    "AND b.status_id = CAST(:stage AS uuid)")
            binds["stage"] = None if key == GONE else key
        else:
            hits = (
                "SELECT s.record AS id, s.name, s.owner_email, s.stage_now AS stage, "
                "CAST(NULL AS text) AS deal_name FROM spans s WHERE s.here "
                "AND s.at < :at AND (s.until IS NULL OR s.until >= :at) "
                "AND s.stage IS NOT DISTINCT FROM CAST(:stage AS uuid)"
            )
            binds |= {"at": _end_of(day, clock), "stage": None if key == GONE else key}
        found = (await db.execute(text(board.sql + _page_sql(hits)), binds)).fetchall()
    return _page(list(found), word, page)
