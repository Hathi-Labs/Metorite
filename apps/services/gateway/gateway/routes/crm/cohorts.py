"""CRM · leads by month, and which source pays (CRX rung 5d, task 6126).

Spec: ``project-docs/specs/crm_complete.md`` §7a, "5d. Cohorts and source to
revenue".

    GET /crm/reports/cohorts           each month: the leads, the deals, the won
    GET /crm/reports/cohorts/records   the records behind one number of a month
    GET /crm/reports/sources           each source: leads, deals, won, the money
    GET /crm/reports/sources/records   the records behind one number of a source

**Read only, and dark.** The CRM router runs the kill switch (404),
``feature:crm`` (403) and the access rule (403), as for Win/loss. So a member
sees this money only when the member sees the money there. Then
``flags.require_crm_cohorts`` gives 404 to an org off ``CRM_COHORTS_ORGS`` or off
``CRM_FUNNEL_ORGS``, before any input is checked. A Mirror organization gets 409,
unless it may read its moves (CRX 7b, ``core.refuse_unread_moves``).

The rules
=========

Each rule has a test in ``tests/unit/test_crm_cohorts_r8.py``.

1. **The records are the ones of the funnel.** ``funnel._cohort`` builds them, so
   the entry day, the window, the owner and an undated record mean what rule 1 of
   ``funnel.py`` says. With no ``pipeline``, they are all the leads of the CRM.
   A chain goes into ANY deal pipeline here, so no deal is "elsewhere".
2. **A month** is the month of the entry day, in the CRM zone. An undated record
   is in no month, and ``undated`` counts it. "Became a deal" and "won" follow
   rules 3 and 5 of the funnel. The median is over the records whose log dates
   both ends, and it is null with fewer than 5 of them (rule 6).
3. **A source row** is one value group (2b), or one value outside each group, in
   each spelling of it. ``none`` is the row of the records with no source. So
   the rows add up to the total, and no record counts twice.
4. **First touch or latest touch.** The first touch is ``lead_source``, the field
   of the lead that 2a fills. The latest touch is the tag of the last web form of
   the lead, when a later form has one (``touch.latest_source_sql``), else the
   first touch. An org off ``CRM_TOUCH_ORGS`` has no choice. ⚠️ A lead has ONE
   source for each choice, so the money of a deal never splits. A deal of a
   lead with no source has its own, as in the funnel (``funnel._filters``).
5. **The money is the one of Win/loss.** "Won" counts the deals that are in a Won
   stage NOW, because only those have won money. Rule 3 of the funnel also counts
   a deal that was won and then opened again, so the two can differ. Each deal of
   a lead counts. Two currencies never add up.
6. **A deal with no lead** counts in the source rows too, when the question is
   about all the leads. It has its own ``lead_source``, the one that a deal form
   wrote, and its own entry day. It is in no month and in no lead count.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Query
from gateway.crm_sync import value_groups as vg
from gateway.crm_sync.terms import value_key
from gateway.routes.crm import flags, reports
from gateway.routes.crm.core import (
    _tenant_session,
    current_tenant,
    refuse_unread_moves,
    router,
    wire,
)
from gateway.routes.crm.currency import normalise_currency, ordered_currencies
from gateway.routes.crm.field_sql import ZONE_PARAM, crm_zone
from gateway.routes.crm.flags import require_crm_cohorts
from gateway.routes.crm.funnel import (
    _DEAL,
    _LEAD,
    _NO_ROW_BY_ROW,
    DEFAULT_LEADS,
    MEDIAN_SAMPLES,
    PAGE_SIZE,
    FunnelAsk,
    FunnelPipeline,
    _built,
    _Cohort,
    _cohort,
    _Funnel,
    _Half,
    _pipeline,
    _times_sql,
)
from gateway.routes.crm.reports import DEFAULT_LEAD_LIST, SECONDS_PER_DAY
from gateway.routes.crm.touch import latest_source_sql
from gateway.routes.crm.value_groups import field_of, read_groups
from pydantic import BaseModel
from sqlalchemy import text

#: The key of the records with no source, and of the records with no entry day.
NO_SOURCE = "none"
UNDATED = "undated"
FIRST, LATEST = "first", "latest"

_MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")


# ── The answer ──────────────────────────────────────────────────────────────


class MonthRow(BaseModel):
    """The leads that came in during one month."""

    #: ``YYYY-MM``, in the zone of the answer.
    month: str
    #: The leads that came in.
    entered: int
    #: The part of them that became a deal, up to now.
    deals: int
    #: The part of them that reached Won, up to now.
    won: int
    #: The median days from the entry to the deal. Null with fewer than 5 samples.
    days_to_deal: float | None
    deal_samples: int
    #: The median days from the entry to Won. Null with fewer than 5 samples.
    days_to_won: float | None
    won_samples: int


class CohortsReport(BaseModel):
    """``GET /crm/reports/cohorts``."""

    #: The lead pipeline of the question, or null for all the leads.
    pipeline: FunnelPipeline | None
    date_from: str | None
    date_to: str | None
    #: The zone of a day and of a month.
    zone: str
    #: The stored sources that ``source`` counted. Null with no ``source``.
    source_values: list[str] | None
    #: The leads with no entry day. They are in no month.
    undated: int
    #: The newest month first. A month with no lead between two others has zeros.
    months: list[MonthRow]


class SourceMoney(BaseModel):
    """The won amount of ONE currency."""

    currency: str
    amount: float


class SourceNumbers(BaseModel):
    """The numbers of one source, or of all of them."""

    #: The leads that came in.
    leads: int
    #: The deals of these leads. One lead can have two.
    deals: int
    #: The deals in a Won stage now, as Win/loss counts them.
    won: int
    #: The amount of those, one entry for each currency.
    won_amounts: list[SourceMoney]


class SourceRow(SourceNumbers):
    """One source: a value group, one value, or "No source"."""

    #: ``group:<id>``, ``value:<key>`` or ``none``. Send it as ``source`` to
    #: ``/crm/reports/sources/records``.
    key: str
    #: The words to show.
    name: str
    #: True for a value group.
    group: bool


class SourcesReport(BaseModel):
    """``GET /crm/reports/sources``. The rows add up to ``total``."""

    #: The lead pipeline of the question, or null for all the leads.
    pipeline: FunnelPipeline | None
    date_from: str | None
    date_to: str | None
    zone: str
    #: ``first`` or ``latest``. Null for an org off ``CRM_TOUCH_ORGS``.
    touch: str | None
    #: The records with no entry day. A window leaves them out, and with no
    #: window they are part of the rows.
    undated: int
    total: SourceNumbers
    #: The most won money first. "No source" is the last one.
    rows: list[SourceRow]


class CohortRecord(BaseModel):
    """One record behind a number."""

    id: str
    #: ``lead`` or ``deal``.
    kind: str
    name: str
    owner_email: str | None
    #: The name of its stage now. Of a lead with a deal: the stage of the deal.
    stage: str
    entered_at: str | None
    #: The amount and the currency of a deal, else null.
    amount: float | None
    currency: str | None


class CohortRecords(BaseModel):
    """The records of one number. ``total`` is that number."""

    total: int
    page: int
    page_size: int = PAGE_SIZE
    #: The newest entry first.
    rows: list[CohortRecord]


# ── The question ────────────────────────────────────────────────────────────


def _ask(pipeline: str | None, date_from: str | None, date_to: str | None,
         source: str | None, owner: str | None) -> FunnelAsk:
    """The question as the one of the funnel, checked. Only a pipeline may be
    missing: that is all the leads."""
    ask = FunnelAsk(pipeline=pipeline, chain=True, date_from=date_from, date_to=date_to,
                    source=source, owner=owner, recorded_only=False)
    wanted, ask.pipeline = ask.pipeline, ask.pipeline or DEFAULT_LEADS
    ask.check()
    ask.pipeline = wanted
    return ask


class CohortAsk:
    """The inputs of the two reads of the months."""

    def __init__(
        self,
        pipeline: str | None = Query(
            None, description="A lead pipeline id, 'leads', or none for all the leads."),
        date_from: str | None = Query(None, alias="from", description="YYYY-MM-DD"),
        date_to: str | None = Query(None, alias="to", description="YYYY-MM-DD"),
        source: str | None = Query(None, description="A lead source."),
        owner: str | None = Query(None, description="An email address, or 'me'."),
    ) -> None:
        self._given = (pipeline, date_from, date_to, source, owner)

    def checked(self) -> FunnelAsk:
        return _ask(*self._given)


class SourceAsk:
    """The inputs of the two reads of the sources."""

    def __init__(
        self,
        pipeline: str | None = Query(
            None, description="A lead pipeline id, 'leads', or none for all the leads."),
        date_from: str | None = Query(None, alias="from", description="YYYY-MM-DD"),
        date_to: str | None = Query(None, alias="to", description="YYYY-MM-DD"),
        owner: str | None = Query(None, description="An email address, or 'me'."),
        touch: str = Query(FIRST, pattern="^(first|latest)$",
                           description="Which touch gives the source of a lead."),
    ) -> None:
        self._given = (pipeline, date_from, date_to, None, owner)
        self._touch = touch

    def checked(self) -> FunnelAsk:
        return _ask(*self._given)

    def touch(self) -> str | None:
        """The touch that counts, or None for an org with no touches."""
        return self._touch if flags.touch_allowed(current_tenant()) else None


# ── The records ─────────────────────────────────────────────────────────────


class _AllOf(_Half):
    """Each record of one kind, in any pipeline. Each row of its log counts."""

    def holds(self, alias: str = "r") -> str:
        return "true"

    def counts(self, alias: str = "c") -> str:
        return "true"


class _DealsWithNoLead(_AllOf):
    """The deals that came from no lead (rule 6)."""

    def holds(self, alias: str = "r") -> str:
        return f"{alias}.lead_id IS NULL"


@dataclass(frozen=True)
class _Plan:
    """The checked question: its leads, its records and its zone."""

    ask: FunnelAsk
    lead: _Half
    funnel: _Funnel
    cohort: _Cohort
    zone: str

    @property
    def wire(self) -> FunnelPipeline | None:
        return None if isinstance(self.lead, _AllOf) else self.lead.wire()

    @property
    def days(self) -> dict[str, str | None]:
        since, until = self.ask.window()
        return {"date_from": since.isoformat() if since else None,
                "date_to": until.isoformat() if until else None}


async def _lead_half(db: Any, pipeline: str) -> _Half:
    if not pipeline:
        return _AllOf(_LEAD, None, "All leads", takes_unset=True)
    if pipeline.lower() == DEFAULT_LEADS:
        return _Half(_LEAD, None, DEFAULT_LEAD_LIST, takes_unset=True)
    row = await _pipeline(db, pipeline)
    if row.kind != "lead":
        raise HTTPException(status_code=422, detail=(
            "That is a deal pipeline, and this report counts leads. "
            "Pick a lead pipeline, or all the leads."
        ))
    return _Half(_LEAD, str(row.id), str(row.name), takes_unset=False)


async def _open(db: Any, ask: FunnelAsk, user: Any) -> _Plan:
    """The checks and the plan of each read."""
    await refuse_unread_moves(
        db, "mirror_mode_cohorts",
        "This report reads the stage moves that this CRM logs. Another system owns "
        "the stages here, so there is no move to read.",
    )
    lead = await _lead_half(db, ask.pipeline)
    deals = _AllOf(_DEAL, None, "All deals", takes_unset=True)
    funnel = await _built(db, (lead, deals))
    zone = await crm_zone(db, current_tenant())
    cohort = await _cohort(db, funnel, ask, user, zone)
    await db.execute(text(_NO_ROW_BY_ROW))
    return _Plan(ask, lead, funnel, cohort, zone)


async def _no_lead(db: Any, plan: _Plan, user: Any) -> _Cohort | None:
    """The deals with no lead (rule 6), or None for one lead pipeline."""
    if plan.wire is not None:
        return None
    half = _DealsWithNoLead(_DEAL, None, "Deals with no lead", takes_unset=True)
    return await _cohort(db, await _built(db, (half,)), plan.ask, user, plan.zone)


# ── The months ──────────────────────────────────────────────────────────────

_MONTH_SQL = f"to_char(p.entered_at AT TIME ZONE CAST(:{ZONE_PARAM} AS text), 'YYYY-MM')"

_MONTHS_SQL = f"""{{cohort}},
times AS ({{times}}),
spans AS (
  SELECT {_MONTH_SQL} AS month, b.step, EXTRACT(EPOCH FROM b.at - a.at) AS seconds
  FROM times a JOIN times b ON b.record = a.record
  JOIN cohort p ON p.id = b.record AND NOT p.estimated
  WHERE a.step = 0 AND b.step IN (CAST(:deal_step AS int), CAST(:won_step AS int))
    AND b.at >= a.at
)
SELECT 'month' AS what, {_MONTH_SQL} AS month, count(*) AS n,
  count(*) FILTER (WHERE p.furthest >= CAST(:deal_step AS int)) AS deals,
  count(*) FILTER (WHERE p.furthest >= CAST(:won_step AS int)) AS won,
  CAST(NULL AS int) AS step, CAST(NULL AS float8) AS seconds
FROM cohort p WHERE p.entered_at IS NOT NULL GROUP BY 2
UNION ALL
SELECT 'span', month, count(*), NULL, NULL, step,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY seconds) FROM spans GROUP BY month, step
UNION ALL
SELECT 'undated', NULL, count(*), NULL, NULL, NULL, NULL
FROM person p WHERE p.entered_at IS NULL
"""


def _month_span(first: str, last: str) -> list[str]:
    """Each month from *first* to *last*, the newest first."""
    at, end = (int(m[:4]) * 12 + int(m[5:]) - 1 for m in (first, last))
    return [f"{n // 12:04d}-{n % 12 + 1:02d}" for n in range(end, at - 1, -1)]


def _months_out(rows: list[Any], funnel: _Funnel) -> list[MonthRow]:
    counts = {r.month: r for r in rows if r.what == "month"}
    spans = {(r.month, int(r.step)): r for r in rows if r.what == "span"}

    def median(month: str, step: int) -> tuple[float | None, int]:
        found = spans.get((month, step))
        samples = int(found.n) if found is not None else 0
        if found is None or samples < MEDIAN_SAMPLES:
            return None, samples
        return round(float(found.seconds) / SECONDS_PER_DAY, 1), samples

    out = []
    for month in _month_span(min(counts), max(counts)) if counts else []:
        row = counts.get(month)
        to_deal, deal_samples = median(month, funnel.deal_step)
        to_won, won_samples = median(month, funnel.end)
        out.append(MonthRow(
            month=month, entered=int(row.n) if row else 0, deals=int(row.deals) if row else 0,
            won=int(row.won) if row else 0, days_to_deal=to_deal, deal_samples=deal_samples,
            days_to_won=to_won, won_samples=won_samples,
        ))
    return out


@router.get(
    "/reports/cohorts", response_model=CohortsReport,
    dependencies=[Depends(require_crm_cohorts)],
)
async def cohorts_report(
    asked: CohortAsk = Depends(),
    user: UserContext = Depends(get_current_user),
) -> CohortsReport:
    """The leads of each month, and what became of them. The module docstring
    holds the rules."""
    ask = asked.checked()
    async with _tenant_session() as db:
        plan = await _open(db, ask, user)
        rows = list((await db.execute(
            text(_MONTHS_SQL.format(cohort=plan.cohort.sql, times=_times_sql(plan.funnel))),
            {**plan.cohort.binds, ZONE_PARAM: plan.zone,
             "deal_step": plan.funnel.deal_step, "won_step": plan.funnel.end},
        )).fetchall())
    return CohortsReport(
        pipeline=plan.wire, **plan.days, zone=plan.zone, source_values=plan.cohort.sources,
        undated=next(int(r.n) for r in rows if r.what == "undated"),
        months=_months_out(rows, plan.funnel),
    )


# ── The sources ─────────────────────────────────────────────────────────────

_SOURCE_OF_DEAL = "NULLIF(trim(x.lead_source), '')"
#: The source of a deal of the lead ``s``: the lead decides (rule 4).
_SOURCE_OF_LED_DEAL = f"COALESCE(s.source, {_SOURCE_OF_DEAL})"


def _source_of_lead(touch: str | None) -> str:
    """The source of the lead ``l`` (rule 4)."""
    field = "NULLIF(trim(l.lead_source), '')"
    return f"COALESCE({latest_source_sql('l')}, {field})" if touch == LATEST else field


#: The source of each lead of the question.
_SRC_SQL = "src AS (SELECT c.*, {source} AS source FROM cohort c JOIN crm_leads l ON l.id = c.id)"

#: The numbers of one source and one currency. ``m`` says the type of a stage.
_DEAL_NUMBERS = (
    "'deal' AS what, {source} AS source, x.currency AS currency, count(*) AS n, "
    "count(*) FILTER (WHERE m.type = 'won') AS won, "
    "COALESCE(sum(x.amount) FILTER (WHERE m.type = 'won'), 0) AS amount"
)

_UNDATED_ROW = (
    "SELECT 'undated', NULL, NULL, count(*), 0, 0 FROM person p WHERE p.entered_at IS NULL")

_LEAD_SOURCES_SQL = (
    "{cohort}, " + _SRC_SQL + " SELECT " + _DEAL_NUMBERS.replace("{source}", _SOURCE_OF_LED_DEAL)
    + " FROM src s JOIN deal_now d ON d.lead_id = s.id JOIN crm_deals x ON x.id = d.id "
    "JOIN deal_map m ON m.id = x.status_id GROUP BY 2, 3 "
    "UNION ALL SELECT 'lead', s.source, NULL, count(*), 0, 0 FROM src s GROUP BY 2 "
    "UNION ALL " + _UNDATED_ROW
)

_DEAL_SOURCES_SQL = (
    "{cohort} SELECT " + _DEAL_NUMBERS.replace("{source}", _SOURCE_OF_DEAL)
    + " FROM cohort c JOIN crm_deals x ON x.id = c.id "
    "JOIN deal_map m ON m.id = x.status_id GROUP BY 2, 3 UNION ALL " + _UNDATED_ROW
)


async def _group_owners(db: Any) -> dict[str, vg.Group]:
    """The key of each value → its approved group (2b). Empty off the flag."""
    field = field_of("leads", "lead_source")
    if field is None:
        return {}
    return vg.owners(vg.approved(await read_groups(db, field)))


def _key_of(value: str | None, owners: dict[str, vg.Group]) -> str:
    """The key of the row that a stored source is in (rule 3)."""
    key = value_key(value) if value else ""
    if not key:
        return NO_SOURCE
    group = owners.get(key)
    return f"group:{group.id}" if group is not None else f"value:{key}"


def _money(rows: list[Any]) -> list[SourceMoney]:
    """The won money of *rows*, by the one rule of Win/loss (rule 5)."""
    won = [r for r in rows if int(r.won)]
    return [SourceMoney(currency=code, amount=reports._amount(won, code))
            for code in ordered_currencies(r.currency for r in won)]


def _numbers(rows: list[Any]) -> dict[str, Any]:
    deals = [r for r in rows if r.what == "deal"]
    return {
        "leads": sum(int(r.n) for r in rows if r.what == "lead"),
        "deals": sum(int(r.n) for r in deals),
        "won": sum(int(r.won) for r in deals), "won_amounts": _money(deals),
    }


def _source_rows(rows: list[Any], owners: dict[str, vg.Group]) -> list[SourceRow]:
    parts: dict[str, list[Any]] = {}
    for row in rows:
        parts.setdefault(_key_of(row.source, owners), []).append(row)
    labels = {f"group:{g.id}": g.label for g in owners.values()}
    out = []
    for key, mine in parts.items():
        spelled: Counter[str] = Counter()
        for row in mine:
            spelled[row.source or ""] += int(row.n)
        # The spelling of the most records, as a list of values shows it.
        name = min(spelled, key=lambda v: (-spelled[v], v))
        out.append(SourceRow(
            key=key, group=key in labels,
            name="No source" if key == NO_SOURCE else vg.shown(labels.get(key, name)),
            **_numbers(mine),
        ))
    codes = ordered_currencies(m.currency for r in out for m in r.won_amounts)
    out.sort(key=lambda r: (
        r.key == NO_SOURCE,
        [-sum(m.amount for m in r.won_amounts if m.currency == code) for code in codes],
        -r.won, -r.leads, -r.deals, r.name.lower(), r.key,
    ))
    return out


@router.get(
    "/reports/sources", response_model=SourcesReport,
    dependencies=[Depends(require_crm_cohorts)],
)
async def sources_report(
    asked: SourceAsk = Depends(),
    user: UserContext = Depends(get_current_user),
) -> SourcesReport:
    """Which source brought the leads, the deals and the won money. The module
    docstring holds the rules."""
    ask, touch = asked.checked(), asked.touch()
    async with _tenant_session() as db:
        plan = await _open(db, ask, user)
        rows = list((await db.execute(
            text(_LEAD_SOURCES_SQL.format(
                cohort=plan.cohort.sql, source=_source_of_lead(touch))),
            plan.cohort.binds,
        )).fetchall())
        alone = await _no_lead(db, plan, user)
        if alone is not None:
            rows += (await db.execute(
                text(_DEAL_SOURCES_SQL.format(cohort=alone.sql)), alone.binds)).fetchall()
        owners = await _group_owners(db)
    counted = [r for r in rows if r.what != "undated"]
    return SourcesReport(
        pipeline=plan.wire, **plan.days, zone=plan.zone, touch=touch,
        undated=sum(int(r.n) for r in rows if r.what == "undated"),
        total=SourceNumbers(**_numbers(counted)), rows=_source_rows(counted, owners),
    )


# ── The records behind one number ───────────────────────────────────────────

#: A page of ``picked``. ``total`` counts each row of it.
_PAGE_SQL = (
    ", picked AS ({picked}), "
    "numbered AS (SELECT p.*, row_number() OVER "
    "(ORDER BY p.entered_at DESC NULLS LAST, p.id) AS nth FROM picked p) "
    "SELECT t.total, n.* FROM (SELECT count(*) AS total FROM numbered) t "
    "LEFT JOIN numbered n ON n.nth > CAST(:skip AS bigint) "
    "AND n.nth <= CAST(:skip AS bigint) + CAST(:size AS bigint) ORDER BY n.nth NULLS LAST"
)

_PERSON_COLUMNS = (
    "'{kind}' AS kind, p.id, p.name, p.owner_email, p.stage, p.entered_at, "
    "CAST(NULL AS numeric) AS amount, CAST(NULL AS text) AS currency"
)
_DEAL_COLUMNS = (
    "'deal' AS kind, x.id, x.name, x.owner_email, m.name AS stage, p.entered_at, "
    "x.amount, x.currency"
)
_WON = {"deals": "true", "won": "m.type = 'won'"}


async def _page(db: Any, cohort: _Cohort, picked: str, skip: int, size: int,
                ctes: str = "", **more: Any) -> tuple[int, list[CohortRecord]]:
    found = (await db.execute(
        text(cohort.sql + ctes + _PAGE_SQL.replace("{picked}", picked)),
        {**cohort.binds, **more, "skip": skip, "size": size},
    )).fetchall()
    return int(found[0].total), [
        CohortRecord(
            id=str(r.id), kind=r.kind, name=r.name or "", owner_email=r.owner_email,
            stage=r.stage, entered_at=wire(r.entered_at),
            amount=float(r.amount) if r.amount is not None else None,
            currency=normalise_currency(r.currency) if r.kind == "deal" else None,
        )
        for r in found if r.id is not None
    ]


@router.get(
    "/reports/cohorts/records", response_model=CohortRecords,
    dependencies=[Depends(require_crm_cohorts)],
)
async def cohorts_records(
    asked: CohortAsk = Depends(),
    month: str = Query(description="YYYY-MM, or 'undated'."),
    what: str = Query("entered", pattern="^(entered|deals|won)$"),
    page: int = Query(1, ge=1, le=1_000_000),
    user: UserContext = Depends(get_current_user),
) -> CohortRecords:
    """The leads behind one number of a month, 50 a page."""
    ask = asked.checked()
    if month != UNDATED and not _MONTH.fullmatch(month):
        raise HTTPException(status_code=422, detail="A month is YYYY-MM, such as 2026-10.")
    async with _tenant_session() as db:
        plan = await _open(db, ask, user)
        step = {"entered": 0, "deals": plan.funnel.deal_step, "won": plan.funnel.end}[what]
        term = ("p.entered_at IS NULL" if month == UNDATED
                else f"{_MONTH_SQL} = CAST(:month AS text)")
        total, rows = await _page(
            db, plan.cohort,
            f"SELECT {_PERSON_COLUMNS.format(kind='lead')} "
            f"FROM {'person' if month == UNDATED else 'cohort'} p "
            f"WHERE {term} AND p.furthest >= CAST(:step AS int)",
            (page - 1) * PAGE_SIZE, PAGE_SIZE, step=step,
            **({} if month == UNDATED else {"month": month, ZONE_PARAM: plan.zone}),
        )
    return CohortRecords(total=total, page=page, rows=rows)


async def _values_of(db: Any, key: str, touch: str | None) -> list[str]:
    """The stored sources of the row *key*."""
    rows = (await db.execute(
        text(f"SELECT {_source_of_lead(touch)} AS source FROM crm_leads l "
             "WHERE l.organization_id = CAST(:org AS uuid) "
             f"UNION SELECT {_SOURCE_OF_DEAL} FROM crm_deals x "
             "WHERE x.organization_id = CAST(:org AS uuid)"),
        {"org": current_tenant()},
    )).fetchall()
    owners = await _group_owners(db)
    return [r.source for r in rows if r.source and _key_of(r.source, owners) == key]


@router.get(
    "/reports/sources/records", response_model=CohortRecords,
    dependencies=[Depends(require_crm_cohorts)],
)
async def sources_records(
    asked: SourceAsk = Depends(),
    source: str = Query(max_length=500, description="The key of a row of the report."),
    what: str = Query("leads", pattern="^(leads|deals|won)$"),
    page: int = Query(1, ge=1, le=1_000_000),
    user: UserContext = Depends(get_current_user),
) -> CohortRecords:
    """The leads or the deals behind one number of a source, 50 a page."""
    ask, touch = asked.checked(), asked.touch()
    skip = (page - 1) * PAGE_SIZE
    async with _tenant_session() as db:
        plan = await _open(db, ask, user)
        mine = {"values": await _values_of(db, source, touch), "blank": source == NO_SOURCE}
        held = "({0} = ANY(CAST(:values AS text[])) OR (CAST(:blank AS boolean) AND {0} IS NULL))"
        src = ", " + _SRC_SQL.format(source=_source_of_lead(touch))
        if what == "leads":
            total, rows = await _page(
                db, plan.cohort, f"SELECT {_PERSON_COLUMNS.format(kind='lead')} "
                f"FROM src p WHERE {held.format('p.source')}", skip, PAGE_SIZE, src, **mine)
            return CohortRecords(total=total, page=page, rows=rows)
        total, rows = await _page(
            db, plan.cohort,
            f"SELECT {_DEAL_COLUMNS.replace('p.', 's.')} FROM src s "
            "JOIN deal_now d ON d.lead_id = s.id "
            "JOIN crm_deals x ON x.id = d.id JOIN deal_map m ON m.id = x.status_id "
            f"WHERE {held.format(_SOURCE_OF_LED_DEAL)} AND {_WON[what]}",
            skip, PAGE_SIZE, src, **mine)
        alone = await _no_lead(db, plan, user)
        if alone is not None:
            # The deals with no lead come after the deals of the leads.
            more, last = await _page(
                db, alone,
                f"SELECT {_DEAL_COLUMNS} FROM cohort p JOIN crm_deals x ON x.id = p.id "
                "JOIN deal_map m ON m.id = x.status_id "
                f"WHERE {held.format(_SOURCE_OF_DEAL)} AND {_WON[what]}",
                max(0, skip - total), PAGE_SIZE - len(rows), **mine)
            total, rows = total + more, rows + last
    return CohortRecords(total=total, page=page, rows=rows)


__all__ = [
    "CohortsReport",
    "SourcesReport",
    "cohorts_records",
    "cohorts_report",
    "sources_records",
    "sources_report",
]
