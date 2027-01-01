"""CRM · the sales stretch of the Company map (MAP-3, task 5812).

Spec: ``project-docs/specs/proactive_agent.md`` §13.10, "The Company map". The
screen is MAP-2 (task 5811), ``workbench/control_plane/src/app/company-map/``.

    GET /crm/reports/company-map           the stages, the leaks and one split
    GET /crm/reports/company-map/records   the records behind one leak, in pages

**Read only, and dark.** The CRM router runs the kill switch (404),
``feature:crm`` (403) and the access rule (403), as for each other report. Then
``flags.require_company_map`` gives 404 to an org off ``COMPANY_MAP_ORGS``,
before any input is checked. A Mirror organization gets 409, because the map
reads the stage moves of the CRM (``cohorts._open``).

**Who sees what.** CRM data is visible to each member that the access rule
admits, and ``owner_email`` is an assignment, not a grant (D-CRM-3). So the map
adds no owner rule of its own. ``owner=me`` is a filter, as in the funnel, and
the answer names its scope: ``all`` or ``owner``. Row level security keeps
each other organization out.

The rules
=========

Each rule has a test in ``tests/unit/test_crm_company_map_r8.py``. The rules of
the funnel (``funnel.py``) and of the cohorts (``cohorts.py``) are named by
their number there.

1. **The records are the ones of ``cohorts.py``.** Each lead of the CRM, with
   each of its deals in any pipeline, and each deal that came from no lead
   (rule 6 of the cohorts). Each lead, and each deal with no lead, is one
   ENQUIRY. A lead with two deals is one enquiry with two deals. The period is
   the last 12 months in the CRM zone, and both days are inside. An enquiry
   counts when its entry day (rule 1 of the funnel) is in the period, and its
   deals count with it. An imported record with no entry day is in no period,
   and ``undated`` counts it. A lead that converted (``core.OPEN_LEAD_SQL`` is
   false) while no deal names it in ``lead_id`` is left out: its deal, if the
   CRM holds it, counts as a deal with no lead. So no enquiry counts twice, and
   ``converted_apart`` counts those leads of the period.
2. **The three stages.** Enquiries count enquiries. Quotes and Orders won count
   DEALS, as the Sources report does ("one lead can have two" deals), so each
   deal of a lead counts and its money is never lost.
   * Enquiries: each enquiry of the period.
   * Quotes: each deal of those enquiries with a first quote. This map
     reads no quote record, and the CRM keeps no history of a deal amount. So
     the amount of a deal stands for its first quote (§13.10, "The source of a first quote"). A deal
     with an amount above zero has a quote. A deal in a Won stage has one too,
     with its amount or nothing. ``quote_source`` names the source.
   * Orders won: each of those quotes whose deal is in a Won stage now (rule 5
     of the cohorts: only that deal has won money).
   ``went_on`` of Enquiries counts the enquiries with one quote or more.
3. **Rupees a year.** The width of a stage is the sum of its deals over the
   period: the first quotes for Quotes, the won amounts for Orders won. An
   enquiry has no value of its own (MAP-Q3), so the value of Enquiries is the
   value of all the quotes of its enquiries. Two currencies never add up: each
   money figure is in ``currency``, the first of ``ordered_currencies``, and
   each other currency sits in ``other_currencies``. A count counts every
   currency.
4. **The period adds up on the wire.** ``waiting_records`` of Enquiries counts
   the enquiries of the period with no quote that are not lost and not "not
   answered". ``waiting_records`` and ``waiting_value`` of Quotes count the
   quotes of the period that are neither won nor lost. So, with no other term:
   ``Enquiries = went_on + not answered + lost before a quote + waiting``, and
   ``Quotes = Orders won + Quotes lost + waiting``, in records and in money.
   **Now** is another figure: what waits in a stage now, over each enquiry of
   any entry day (``now_records``, ``now_value``).
5. **Days.** The median days from the entry of a lead to its first quote (the
   entry of its first deal with a quote), and from the entry of a deal to Won
   (the first row of its log into a Won stage). A sample needs both times, and
   an estimate is never a sample (rule 6 of the funnel). With fewer than 5
   samples the median is null. A deal with no lead has no time to its quote.
6. **The leaks.** Each leak of the period, below the stage that it leaves.
   * Not answered, at Enquiries, a COUNT of enquiries and never a value
     (MAP-Q3). An enquiry is not answered when each of these holds: it is a
     lead with no deal, it is not lost, its stage now is of the type ``open``,
     the log holds no move of it (only its ``entered`` row), no person logged an
     activity on it, and it came in more than 3 days ago (:data:`ANSWER_DAYS`).
     An activity counts as an answer, whenever it came, unless it is a side
     effect of the creation of the record: a ``system`` row (the mail that made
     the lead), a ``status_change`` row (a move, which the log term holds), or
     a row that a web form wrote (``meta.source = 'form'``). A call logged 20
     minutes after the entry is an answer. It reads only the records of the
     CRM, never the mail of a member (D-EM-4). So two cases read wrong. A reply
     by mail, or a call, that nobody logged in the CRM reads as no answer: the
     import of Zoho brings its Notes and Tasks only (``import_zoho.py``), so a
     Zoho call that no Mirror sync brought is not here. And a task that an
     import or a workflow made at the creation, with no ``meta``, reads as an
     answer. It is a definition for the owner to confirm, with the question
     "does an open task count as an answer?" (§13.10).
   * Lost before a quote, at Enquiries, a count of enquiries by lost reason.
   * Quotes lost, at Quotes, each lost deal with a quote, by lost reason, in
     money.
   * Discounts are not in this stretch. The CRM keeps no history of an amount,
     so no figure says what a discount took (``discounts_known`` is false).
7. **One split.** ``segment`` is the ``industry`` of the account of the deal
   that counts for the enquiry (the one that went furthest), else the
   ``industry`` of the lead. ``channel`` is the lead source, with the value
   groups of 2b (``cohorts._key_of``): the source of the lead, else the source
   of that deal. ``team`` is the owner of the ENQUIRY: of the lead, or of a deal
   with no lead. A deal sits in the part of its enquiry. The 7 largest parts by
   quoted money keep their name, "Other" holds the rest, and a record with no
   value is the neutral part ``none``. Each stage and each leak has the same
   parts, and they add up to it.
8. **The records behind a leak** come from the same SQL as the map, with the
   period term, the leak, the part, the order and the page in SQL. A leak of
   enquiries lists enquiries. "Quotes lost" lists the lost deals, each with the
   owner of the deal.

Fences: ``tests/unit/test_crm_company_map_r8.py`` (R8).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Query
from gateway.crm_sync import value_groups as vg
from gateway.crm_sync.terms import value_key
from gateway.routes.crm.cohorts import (
    CohortRecord,
    CohortRecords,
    _ask,
    _DealsWithNoLead,
    _group_owners,
    _key_of,
    _open,
)
from gateway.routes.crm.core import (
    OPEN_LEAD_SQL,
    _tenant_session,
    current_tenant,
    now,
    router,
    wire,
)
from gateway.routes.crm.currency import normalise_currency, ordered_currencies
from gateway.routes.crm.field_sql import crm_zone
from gateway.routes.crm.flags import require_company_map
from gateway.routes.crm.funnel import (
    _DEAL,
    MEDIAN_SAMPLES,
    PAGE_SIZE,
    _built,
    _cohort,
)
from gateway.routes.crm.records import refuse_nul
from gateway.routes.crm.reports import SECONDS_PER_DAY, UNATTRIBUTED_LOST
from pydantic import BaseModel
from sqlalchemy import text

#: The one stretch of this slice, and the one period. Another value is a 422.
STRETCHES = ("sales",)
PERIODS = ("12m",)
SPLITS = ("segment", "channel", "team")

#: An enquiry that came in fewer days ago than this is not late yet (rule 6).
ANSWER_DAYS = 3
#: The parts of a split that keep their name (rule 7). "Other" holds the rest.
NAMED_PARTS = 7

#: The keys of the two parts that are no value of the split.
NONE, OTHER = "none", "other"
#: The stage keys, in the order of the stretch.
ENQUIRIES, QUOTES, WON = "enquiries", "quotes", "won"
#: The leak keys.
NOT_ANSWERED, LOST_EARLY, LOST = "not_answered", "lost_before_quote", "lost"
LEAKS = (NOT_ANSWERED, LOST_EARLY, LOST)

_STAGE_WORDS = {ENQUIRIES: "Enquiries", QUOTES: "Quotes", WON: "Orders won"}
_NONE_WORDS = {"segment": "No segment", "channel": "No source", "team": "No owner"}
_OTHER_WORDS = {"segment": "Other segments", "channel": "Other sources", "team": "Other owners"}

#: The stages after the CRM. The books bring them (MAP-1), so they carry no figure.
_LATER = (("invoiced", "Invoiced"), ("cash_in", "Cash in"), ("kept", "Kept"))


# ── The answer ──────────────────────────────────────────────────────────────


class MapPart(BaseModel):
    """One part of a split: a segment, a source or an owner."""

    #: ``segment:<key>``, ``group:<id>``, ``value:<key>``, ``owner:<email>``,
    #: ``other`` or ``none``. Send it as ``part`` to ``/records``.
    key: str
    label: str
    #: The records of this part.
    records: int
    #: The money of this part in ``currency``. 0 in a leak of a count.
    value: float


class MapStage(BaseModel):
    """One stage of the stretch (rule 2)."""

    #: ``enquiries``, ``quotes`` or ``won``.
    key: str
    label: str
    #: Enquiries: the enquiries of the period. Quotes and Orders won: their
    #: deals (rule 2).
    records: int
    #: Rupees a year: the money of the stage over the period, in ``currency``.
    value: float
    #: The parts of ``records`` and ``value``. They add up to them.
    parts: list[MapPart]
    #: The records of the stage that went on to the next stage: the enquiries
    #: with a quote, or the won deals. 0 for Orders won.
    went_on: int
    #: The records of the period that still wait in the stage (rule 4).
    waiting_records: int
    #: Their money. Null for Enquiries, which has no value, and Orders won.
    waiting_value: float | None
    #: What waits in the stage now, of any entry day (rule 4).
    now_records: int
    #: The money that waits now. Null for Enquiries, which has no value, and for
    #: Orders won, where nothing waits in the CRM.
    now_value: float | None
    #: The median days to the next stage (rule 5). Null under 5 samples.
    median_days: float | None
    median_samples: int


class LeakReason(BaseModel):
    """One lost reason of a leak."""

    label: str
    records: int
    #: Null in a leak of a count.
    value: float | None
    #: False for "Not recorded".
    attributed: bool


class MapWhy(BaseModel):
    """The largest part of a leak, for the one line that says why."""

    key: str
    label: str
    #: The share of the leak that this part holds, in percent.
    share: float
    #: The share of this part's own records (a count) or quotes (a value) that
    #: leaks here, in percent. Null when the part has none.
    rate: float | None


class MoneyLeak(BaseModel):
    """A leak with a value: the quotes that were lost (rule 6)."""

    key: str
    #: The stage that it leaves.
    at: str
    label: str
    records: int
    #: Rupees a year, in ``currency``.
    value: float
    parts: list[MapPart]
    reasons: list[LeakReason]
    why: MapWhy | None


class CountLeak(BaseModel):
    """A leak with a count and NO value (MAP-Q3). It has no money field, so no
    value can reach the wire."""

    key: str
    at: str
    label: str
    records: int
    parts: list[MapPart]
    reasons: list[LeakReason]
    why: MapWhy | None


class LaterStage(BaseModel):
    """A stage of the books. It has no figure until MAP-1."""

    key: str
    label: str


class OtherCurrency(BaseModel):
    """The money of one currency that is not ``currency``. It is drawn nowhere."""

    currency: str
    quotes: float
    won: float
    lost: float


class CompanyMapReport(BaseModel):
    """``GET /crm/reports/company-map``. The module docstring holds the rules."""

    stretch: str
    period: str
    split: str
    date_from: str
    date_to: str
    zone: str
    #: ``all``: every enquiry of the CRM. ``owner``: the enquiries of ``owner``.
    scope: str
    owner: str | None
    #: The currency of each money figure.
    currency: str
    other_currencies: list[OtherCurrency]
    #: ``deal_amount``: the amount of a deal stands for its first quote.
    quote_source: str
    #: False: the CRM keeps no history of an amount, so no discount shows.
    discounts_known: bool
    #: Enquiries, Quotes, Orders won.
    stages: list[MapStage]
    money_leaks: list[MoneyLeak]
    count_leaks: list[CountLeak]
    #: Invoiced, Cash in and Kept, with no figure.
    later: list[LaterStage]
    #: The records with no entry day. The period leaves them out.
    undated: int
    #: The leads of the period that converted to a deal that does not name them
    #: (an import). The deal counts as the enquiry, so the lead is left out.
    converted_apart: int
    #: The enquiries of the period whose way is an estimate (rule 5 of the funnel).
    estimated: int
    #: The rule of "not answered", for the words of the screen.
    answer_days: int


# ── The question ────────────────────────────────────────────────────────────


class MapAsk:
    """The inputs of both routes. A class, so the two can never differ."""

    def __init__(
        self,
        stretch: str = Query("sales", description="The stretch. Only 'sales' now."),
        period: str = Query("12m", description="The period. Only '12m' now."),
        split: str = Query("segment", description="segment, channel or team."),
        owner: str | None = Query(None, description="An email address, or 'me'."),
    ) -> None:
        self.stretch = (stretch or "").strip().lower()
        self.period = (period or "").strip().lower()
        self.split = (split or "").strip().lower()
        self.owner = (owner or "").strip() or None

    def check(self) -> None:
        refuse_nul([("stretch", self.stretch), ("period", self.period),
                    ("split", self.split), ("owner", self.owner or "")])
        if self.stretch not in STRETCHES:
            raise HTTPException(status_code=422, detail=(
                "The map has the sales stretch only, from an enquiry to an order. "
                "Ask for 'sales'."))
        if self.period not in PERIODS:
            raise HTTPException(status_code=422, detail=(
                "The map reads the last 12 months only. Ask for '12m'."))
        if self.split not in SPLITS:
            raise HTTPException(status_code=422, detail=(
                "Split the map by segment, channel or team."))


def _year_back(today: date) -> date:
    """The first day of the 12 months that end on *today*."""
    try:
        start = today.replace(year=today.year - 1)
    except ValueError:  # 29 February
        start = today.replace(year=today.year - 1, day=28)
    return start + timedelta(days=1)


def _today(zone: str) -> date:
    try:
        clock: Any = ZoneInfo(zone)
    except (KeyError, ValueError):
        clock = None
    moment = now()
    return (moment.astimezone(clock) if clock else moment).date()




# ── The rows ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Enq:
    """One enquiry, with each fact that a rule reads."""

    id: str
    kind: str
    name: str
    owner_email: str | None
    stage: str
    entered_at: datetime | None
    #: Its entry day is in the period.
    counted: bool
    estimated: bool
    #: Lost by the stage of now: of the deal that counts, or of the lead.
    lost: bool
    reason: str | None
    #: The value of the split of the question (rule 7).
    raw: str | None
    #: One of its deals has a quote.
    quoted: bool
    unanswered: bool
    #: The entry of its first deal with a quote, for the days to a quote.
    t_quote: datetime | None

    @property
    def enquiry(self) -> str:
        return self.id


@dataclass(frozen=True)
class _Deal:
    """One deal of an enquiry, with each fact that rules 2 and 3 read."""

    id: str
    enquiry: str
    name: str
    owner_email: str | None
    stage: str
    entered_at: datetime | None
    estimated: bool
    #: The enquiry is of the period.
    counted: bool
    quoted: bool
    #: The money of the deal: its first quote, or its won amount (rule 3).
    value: float
    amount: float | None
    currency: str
    #: ``won``, ``lost`` or ``open``, by the stage of now.
    state: str
    reason: str | None
    won_at: datetime | None


#: The deals of a cohort, one row each. ``{enquiry}`` names the enquiry of a deal.
_DEALS_CTE = """won_at AS (
  SELECT g.entity_id AS deal, min(g.changed_at) AS at FROM deal_log g
  WHERE g.here AND g.to_exact AND g.to_step = CAST(:won_step AS int)
    AND NOT g.filled AND NOT g.file_day
  GROUP BY 1
),
deals AS (
  SELECT d.id, {enquiry} AS enquiry, x.name, x.owner_email, d.stage, d.entered_at,
    d.estimated, x.amount, x.currency, m.type AS deal_type, lr.label AS reason,
    w.at AS won_at, (m.type = 'won' OR COALESCE(x.amount, 0) > 0) AS quoted
  FROM deal_now d
  JOIN crm_deals x ON x.id = d.id AND x.organization_id = CAST(:org AS uuid)
  JOIN deal_map m ON m.id = x.status_id
  LEFT JOIN crm_lost_reasons lr ON lr.id = x.lost_reason_id
    AND lr.organization_id = CAST(:org AS uuid) AND m.type = 'lost'
  LEFT JOIN won_at w ON w.deal = d.id
)"""

#: The answer of a lead: an activity that no creation wrote (rule 6).
_ANSWERED = (
    "EXISTS (SELECT 1 FROM crm_activities a WHERE a.organization_id = CAST(:org AS uuid) "
    "AND a.lead_id = p.id AND a.type NOT IN ('status_change', 'system') "
    "AND COALESCE(a.meta ->> 'source', '') <> 'form')"
)

#: Each lead of the chain as an enquiry (rules 1, 6 and 7). The deal that
#: counts for the lead (``p.deal_id``, the one that went furthest) gives the
#: account and the source of the split, and never the money.
_CHAIN_ENQ = """enq AS (
  SELECT p.id, 'lead' AS kind, p.name, p.owner_email, p.stage, p.entered_at, p.estimated,
    p.lost, (c.id IS NOT NULL) AS counted, lr.label AS reason, {raw} AS raw,
    EXISTS (SELECT 1 FROM deals q WHERE q.enquiry = p.id AND q.quoted) AS quoted,
    (p.deal_id IS NULL AND l.converted_deal_id IS NULL AND NOT p.lost AND lm.type = 'open'
      AND p.entered_at IS NOT NULL AND p.entered_at < CAST(:answer_by AS timestamptz)
      AND NOT EXISTS (
        SELECT 1 FROM crm_status_changes sc
        WHERE sc.organization_id = CAST(:org AS uuid) AND sc.entity_type = 'lead'
          AND sc.entity_id = p.id AND sc.event IS DISTINCT FROM 'entered')
      AND NOT {answered}
    ) AS unanswered,
    (p.deal_id IS NULL AND NOT EXISTS (
      SELECT 1 FROM crm_leads o
      WHERE o.id = p.id AND o.organization_id = CAST(:org AS uuid) AND {open_lead})
    ) AS apart,
    (SELECT min(q.entered_at) FROM deals q
     WHERE q.enquiry = p.id AND q.quoted AND NOT q.estimated) AS t_quote
  FROM person p
  LEFT JOIN cohort c ON c.id = p.id
  JOIN crm_leads l ON l.id = p.id AND l.organization_id = CAST(:org AS uuid)
  LEFT JOIN lead_map lm ON lm.id = l.status_id
  LEFT JOIN crm_deals x ON x.id = p.deal_id AND x.organization_id = CAST(:org AS uuid)
  LEFT JOIN crm_companies co ON co.id = x.company_id AND co.organization_id = CAST(:org AS uuid)
  LEFT JOIN crm_lost_reasons lr
    ON lr.id = p.lost_reason_id AND lr.organization_id = CAST(:org AS uuid) AND p.lost
)"""

#: Each deal with no lead as an enquiry of its own (rule 1).
_ALONE_ENQ = """enq AS (
  SELECT p.id, 'deal' AS kind, p.name, p.owner_email, p.stage, p.entered_at, p.estimated,
    p.lost, (c.id IS NOT NULL) AS counted, lr.label AS reason, {raw} AS raw,
    EXISTS (SELECT 1 FROM deals q WHERE q.enquiry = p.id AND q.quoted) AS quoted,
    false AS unanswered, false AS apart, CAST(NULL AS timestamptz) AS t_quote
  FROM person p
  LEFT JOIN cohort c ON c.id = p.id
  JOIN crm_deals x ON x.id = p.id AND x.organization_id = CAST(:org AS uuid)
  LEFT JOIN crm_companies co ON co.id = x.company_id AND co.organization_id = CAST(:org AS uuid)
  LEFT JOIN crm_lost_reasons lr
    ON lr.id = p.lost_reason_id AND lr.organization_id = CAST(:org AS uuid) AND p.lost
)"""

#: The value of each split, over the joins of the enquiry (rule 7).
_RAW = {
    True: {  # the chain: a lead, and the deal that counts for it
        "segment": "COALESCE(NULLIF(trim(co.industry), ''), NULLIF(trim(l.industry), ''))",
        "channel": "COALESCE(NULLIF(trim(l.lead_source), ''), NULLIF(trim(x.lead_source), ''))",
        "team": "NULLIF(trim(p.owner_email), '')",
    },
    False: {  # a deal with no lead
        "segment": "NULLIF(trim(co.industry), '')",
        "channel": "NULLIF(trim(x.lead_source), '')",
        "team": "NULLIF(trim(p.owner_email), '')",
    },
}

#: Every enquiry and every deal of a cohort, one statement, a tag on each row.
_ROWS_SQL = """{ctes}
SELECT 'enquiry' AS what, e.id, e.id AS enquiry, e.kind, e.name, e.owner_email, e.stage,
  e.entered_at, e.estimated, e.lost, e.counted, e.reason, e.raw, e.quoted, e.unanswered,
  e.apart, e.t_quote, CAST(NULL AS numeric) AS amount, CAST(NULL AS text) AS currency,
  CAST(NULL AS text) AS deal_type, CAST(NULL AS timestamptz) AS won_at
FROM enq e
UNION ALL
SELECT 'deal', q.id, q.enquiry, 'deal', q.name, q.owner_email, q.stage, q.entered_at,
  q.estimated, q.deal_type = 'lost', e.counted, q.reason, e.raw, q.quoted, false, e.apart,
  NULL, q.amount, q.currency, q.deal_type, q.won_at
FROM deals q JOIN enq e ON e.id = q.enquiry
"""


@dataclass(frozen=True)
class _Plan:
    """The two cohorts of one question, and the frame of the answer."""

    #: Each cohort: (its SQL, its binds, True for the chain of leads).
    cohorts: list[tuple[str, dict[str, Any], bool]]
    frame: dict[str, Any]


async def _plan(db: Any, ask: MapAsk, user: Any) -> _Plan:
    """The cohorts of rule 1 as SQL, for the map and for a list."""
    zone = await crm_zone(db, current_tenant())
    today = _today(zone)
    since = _year_back(today)
    asked = _ask(None, since.isoformat(), today.isoformat(), None, ask.owner)
    chain = await _open(db, asked, user)
    binds = {"answer_by": now() - timedelta(days=ANSWER_DAYS)}
    # Rule 6 of the cohorts: the deals that came from no lead.
    half = _DealsWithNoLead(_DEAL, None, "Deals with no lead", takes_unset=True)
    lone = await _built(db, (half,))
    alone = await _cohort(db, lone, asked, user, chain.zone)
    cohorts = []
    for cohort, funnel, is_chain in ((chain.cohort, chain.funnel, True), (alone, lone, False)):
        enq = (_CHAIN_ENQ if is_chain else _ALONE_ENQ).replace("{raw}", _RAW[is_chain][ask.split])
        enq = enq.replace("{answered}", _ANSWERED).replace("{open_lead}", OPEN_LEAD_SQL)
        deals = _DEALS_CTE.replace("{enquiry}", "d.lead_id" if is_chain else "d.id")
        cohorts.append((f"{cohort.sql}, {deals}, {enq}",
                        {**cohort.binds, **binds, "won_step": funnel.end}, is_chain))
    owner = alone.binds.get("owner")
    frame = {
        "date_from": since.isoformat(), "date_to": today.isoformat(), "zone": chain.zone,
        "scope": "owner" if owner else "all", "owner": owner,
    }
    return _Plan(cohorts, frame)


def _days(start: datetime | None, end: datetime | None, estimated: bool) -> float | None:
    """The days from *start* to *end*, or None when it is no sample (rule 5)."""
    if estimated or start is None or end is None or end < start:
        return None
    return (end - start).total_seconds() / SECONDS_PER_DAY


def _deal(r: Any) -> _Deal:
    amount = float(r.amount) if r.amount is not None else None
    state = "won" if r.deal_type == "won" else "lost" if r.deal_type == "lost" else "open"
    return _Deal(
        id=str(r.id), enquiry=str(r.enquiry), name=r.name or "", owner_email=r.owner_email,
        stage=r.stage or "", entered_at=r.entered_at, estimated=bool(r.estimated),
        counted=bool(r.counted), quoted=bool(r.quoted),
        value=(amount or 0.0) if r.quoted else 0.0, amount=amount,
        currency=normalise_currency(r.currency), state=state,
        reason=(r.reason or UNATTRIBUTED_LOST) if state == "lost" else None, won_at=r.won_at,
    )


def _enq(r: Any) -> _Enq:
    return _Enq(
        id=str(r.id), kind=r.kind, name=r.name or "", owner_email=r.owner_email,
        stage=r.stage or "", entered_at=r.entered_at, counted=bool(r.counted),
        estimated=bool(r.estimated), lost=bool(r.lost),
        reason=(r.reason or UNATTRIBUTED_LOST) if r.lost else None, raw=r.raw,
        quoted=bool(r.quoted), unanswered=bool(r.unanswered), t_quote=r.t_quote,
    )


async def _rows(db: Any, plan: _Plan) -> tuple[list[_Enq], list[_Deal], int]:
    """Every enquiry and every deal of the CRM (rule 1), and the leads apart."""
    enqs: list[_Enq] = []
    deals: list[_Deal] = []
    apart = 0
    for sql, binds, _chain in plan.cohorts:
        for r in (await db.execute(text(_ROWS_SQL.replace("{ctes}", sql)), binds)).fetchall():
            if r.apart:
                # Rule 1: a lead that converted with no deal that names it is its deal.
                apart += 1 if r.what == "enquiry" and r.counted else 0
            elif r.what == "enquiry":
                enqs.append(_enq(r))
            else:
                deals.append(_deal(r))
    return enqs, deals, apart


# ── The parts of a split (rule 7) ──────────────────────────────────────────


@dataclass(frozen=True)
class _Split:
    """Which part each value of the split is in, and the words of each part."""

    #: Each stored value of the split → its part. None is the value of no value.
    of: dict[str | None, str]
    labels: dict[str, str]
    #: The parts in the order of the answer: by quoted value, then "Other", then "none".
    order: list[str]

    def part_of(self, raw: str | None) -> str:
        return self.of.get(raw, NONE)


@dataclass
class _Stat:
    """What the split reads of one stored value (rule 7)."""

    #: The enquiries with this value, of any entry day, and of the period.
    seen: int = 0
    counted: int = 0
    #: The quoted money of the period, by currency.
    money: Counter[str] | None = None


def _key(how: str, raw: str | None, owners: dict[str, Any]) -> str:
    if not raw or not raw.strip():
        return NONE
    if how == "channel":
        return _key_of(raw, owners)
    if how == "segment":
        return f"segment:{value_key(raw)}" if value_key(raw) else NONE
    return f"owner:{raw.strip().lower()}"


async def _split(db: Any, stats: dict[str | None, _Stat], how: str, currency: str) -> _Split:
    """The parts of *how*, folded to :data:`NAMED_PARTS` and "Other"."""
    labels: dict[str, str] = {NONE: _NONE_WORDS[how], OTHER: _OTHER_WORDS[how]}
    owners: dict[str, Any] = {}
    if how == "channel":
        owners = await _group_owners(db)
        for g in owners.values():
            labels[f"group:{g.id}"] = vg.shown(g.label)
    keyed = {raw: _key(how, raw, owners) for raw in stats}
    # The label of a value part: the spelling of the most enquiries.
    spelled: dict[str, tuple[int, str]] = {}
    for raw, key in keyed.items():
        word = (raw or "").strip()
        best = spelled.get(key)
        if word and (best is None or (-stats[raw].seen, word) < (-best[0], best[1])):
            spelled[key] = (stats[raw].seen, word)
    for key, (_n, word) in spelled.items():
        labels.setdefault(key, vg.shown(word))
    # The weight of a part: its quoted money of the period, then its enquiries.
    weight: dict[str, tuple[float, int]] = {}
    for raw, key in keyed.items():
        stat = stats[raw]
        if key == NONE or not stat.counted:
            continue
        money, count = weight.get(key, (0.0, 0))
        weight[key] = (money + (stat.money or Counter())[currency], count + stat.counted)
    ranked = sorted(weight, key=lambda k: (-weight[k][0], -weight[k][1], labels[k].lower(), k))
    kept = set(ranked[:NAMED_PARTS])
    of = {raw: (key if key == NONE or key in kept else OTHER) for raw, key in keyed.items()}
    order = ranked[:NAMED_PARTS] + ([OTHER] if len(ranked) > NAMED_PARTS else []) + [NONE]
    return _Split(of, labels, order)


def _stats(enqs: list[_Enq], deals: list[_Deal]) -> dict[str | None, _Stat]:
    """The figures that the split reads, from the rows of the map."""
    out: dict[str | None, _Stat] = {}
    raw_of = {e.id: e.raw for e in enqs}
    for e in enqs:
        stat = out.setdefault(e.raw, _Stat(money=Counter()))
        stat.seen += 1
        stat.counted += 1 if e.counted else 0
    for d in deals:
        if d.counted and d.quoted:
            stat = out.setdefault(raw_of.get(d.enquiry), _Stat(money=Counter()))
            stat.money[d.currency] += d.value  # type: ignore[index]
    return out


def _parts(items: list[Any], split: _Split, raw_of: dict[str, str | None], currency: str,
           money: list[_Deal] | None = None) -> list[MapPart]:
    """The parts of *items*, in the order of the split, with no empty part. An
    item sits in the part of its enquiry. The value of a part is the money of
    *money* in it: the deals of *items* by default, and 0 for enquiries."""
    def part(x: Any) -> str:
        return split.part_of(raw_of.get(x.enquiry))

    counts: Counter[str] = Counter(part(x) for x in items)
    values: Counter[str] = Counter()
    for d in money if money is not None else [x for x in items if isinstance(x, _Deal)]:
        if d.currency == currency:
            values[part(d)] += d.value
    return [MapPart(key=k, label=split.labels[k], records=counts[k], value=round(values[k], 2))
            for k in split.order if counts[k]]


# ── The answer ──────────────────────────────────────────────────────────────


def _sum(deals: list[_Deal], currency: str) -> float:
    """The money of *deals* in one currency (rule 3)."""
    return round(sum(d.value for d in deals if d.currency == currency), 2)


def _median(samples: list[float]) -> tuple[float | None, int]:
    if len(samples) < MEDIAN_SAMPLES:
        return None, len(samples)
    return round(median(samples), 1), len(samples)


def _reasons(rows: list[Any], money: bool, currency: str) -> list[LeakReason]:
    by: dict[str, list[Any]] = {}
    for row in rows:
        by.setdefault(row.reason or UNATTRIBUTED_LOST, []).append(row)
    out = [LeakReason(label=label, records=len(mine),
                      value=_sum(mine, currency) if money else None,
                      attributed=label != UNATTRIBUTED_LOST)
           for label, mine in by.items()]
    out.sort(key=lambda r: (not r.attributed, -(r.value or 0), -r.records, r.label))
    return out


def _why(parts: list[MapPart], base: list[MapPart], money: bool) -> MapWhy | None:
    """The largest named part of a leak, with its share and its own rate."""
    named = [p for p in parts if p.key not in (NONE, OTHER)]
    if not named:
        return None
    size = (lambda p: p.value) if money else (lambda p: float(p.records))
    total = sum(size(p) for p in parts)
    top = max(named, key=lambda p: (size(p), p.records, p.label))
    if total <= 0 or size(top) <= 0:
        return None
    whole = next((size(b) for b in base if b.key == top.key), 0.0)
    return MapWhy(key=top.key, label=top.label, share=round(100.0 * size(top) / total, 1),
                  rate=round(100.0 * size(top) / whole, 1) if whole else None)


def _primary(deals: list[_Deal]) -> str:
    """The currency of each money figure: the first of the period's quotes."""
    quoted = [d for d in deals if d.counted and d.quoted]
    return (ordered_currencies(d.currency for d in quoted) or ["INR"])[0]


async def _report(db: Any, ask: MapAsk, user: Any) -> CompanyMapReport:
    plan = await _plan(db, ask, user)
    enqs, deals, apart = await _rows(db, plan)
    currency = _primary(deals)
    split = await _split(db, _stats(enqs, deals), ask.split, currency)
    raw_of = {e.id: e.raw for e in enqs}

    period = [e for e in enqs if e.counted]
    went_on = [e for e in period if e.quoted]
    early = [e for e in period if not e.quoted and e.lost]
    unanswered = [e for e in period if e.unanswered]
    waiting = [e for e in period if not e.quoted and not e.lost and not e.unanswered]
    quotes = [d for d in deals if d.counted and d.quoted]
    won = [d for d in quotes if d.state == "won"]
    lost = [d for d in quotes if d.state == "lost"]
    open_quotes = [d for d in quotes if d.state == "open"]
    waiting_now = [e for e in enqs if not e.quoted and not e.lost]
    quotes_now = [d for d in deals if d.quoted and d.state == "open"]

    def parts(items: list[Any], money: list[_Deal] | None = None) -> list[MapPart]:
        return _parts(items, split, raw_of, currency, money)

    quote_parts = parts(quotes)
    # An enquiry has no value of its own: a part of Enquiries carries the value
    # of the quotes of its enquiries (rule 3).
    enquiry_parts = parts(period, money=quotes)
    to_quote, quote_samples = _median([
        d for e in went_on if e.kind == "lead"
        if (d := _days(e.entered_at, e.t_quote, e.estimated)) is not None])
    to_won, won_samples = _median([
        x for d in won if (x := _days(d.entered_at, d.won_at, d.estimated)) is not None])
    stages = [
        MapStage(key=ENQUIRIES, label=_STAGE_WORDS[ENQUIRIES], records=len(period),
                 value=_sum(quotes, currency), parts=enquiry_parts, went_on=len(went_on),
                 waiting_records=len(waiting), waiting_value=None,
                 now_records=len(waiting_now), now_value=None,
                 median_days=to_quote, median_samples=quote_samples),
        MapStage(key=QUOTES, label=_STAGE_WORDS[QUOTES], records=len(quotes),
                 value=_sum(quotes, currency), parts=quote_parts, went_on=len(won),
                 waiting_records=len(open_quotes), waiting_value=_sum(open_quotes, currency),
                 now_records=len(quotes_now), now_value=_sum(quotes_now, currency),
                 median_days=to_won, median_samples=won_samples),
        MapStage(key=WON, label=_STAGE_WORDS[WON], records=len(won),
                 value=_sum(won, currency), parts=parts(won), went_on=0,
                 waiting_records=0, waiting_value=None,
                 now_records=0, now_value=None, median_days=None, median_samples=0),
    ]
    lost_parts = parts(lost)
    money_leaks = [MoneyLeak(
        key=LOST, at=QUOTES, label="Quotes lost", records=len(lost),
        value=_sum(lost, currency), parts=lost_parts,
        reasons=_reasons(lost, True, currency), why=_why(lost_parts, quote_parts, True),
    )]
    count_leaks = []
    for key, mine, label in ((NOT_ANSWERED, unanswered, "Enquiries not answered"),
                             (LOST_EARLY, early, "Lost before a quote")):
        leak_parts = [MapPart(key=p.key, label=p.label, records=p.records, value=0.0)
                      for p in parts(mine)]
        count_leaks.append(CountLeak(
            key=key, at=ENQUIRIES, label=label, records=len(mine), parts=leak_parts,
            reasons=_reasons(mine, False, currency) if key == LOST_EARLY else [],
            why=_why(leak_parts, enquiry_parts, False),
        ))
    others = [
        OtherCurrency(currency=code, quotes=_sum(quotes, code), won=_sum(won, code),
                      lost=_sum(lost, code))
        for code in ordered_currencies(d.currency for d in quotes) if code != currency
    ]
    return CompanyMapReport(
        stretch=ask.stretch, period=ask.period, split=ask.split, **plan.frame,
        currency=currency, other_currencies=others, quote_source="deal_amount",
        discounts_known=False, stages=stages, money_leaks=money_leaks,
        count_leaks=count_leaks,
        later=[LaterStage(key=k, label=w) for k, w in _LATER],
        undated=sum(1 for e in enqs if e.entered_at is None),
        converted_apart=apart,
        estimated=sum(1 for e in period if e.estimated),
        answer_days=ANSWER_DAYS,
    )


@router.get(
    "/reports/company-map", response_model=CompanyMapReport,
    dependencies=[Depends(require_company_map)],
)
async def company_map(
    ask: MapAsk = Depends(),
    user: UserContext = Depends(get_current_user),
) -> CompanyMapReport:
    """The sales stretch of the Company map. The module docstring holds the rules.

    404: the flag is off. 409: a Mirror CRM. 422: an input that does not fit."""
    ask.check()
    async with _tenant_session() as db:
        return await _report(db, ask, user)


# ── The records behind a leak (rule 8) ─────────────────────────────────────

#: The split figures of each stored value, in SQL, for a list of one part.
_STATS_SQL = """{ctes}
SELECT 'enquiry' AS what, e.raw, count(*) AS seen,
  count(*) FILTER (WHERE e.counted) AS counted, CAST(NULL AS text) AS currency,
  CAST(0 AS numeric) AS money
FROM enq e WHERE NOT e.apart GROUP BY e.raw
UNION ALL
SELECT 'deal', e.raw, 0, 0, q.currency, COALESCE(sum(q.amount), 0)
FROM deals q JOIN enq e ON e.id = q.enquiry
WHERE e.counted AND NOT e.apart AND q.quoted GROUP BY e.raw, q.currency
"""

#: The records of one leak: the period, the leak and the part in SQL, then the
#: order and the page.
_PICKS = {
    NOT_ANSWERED: "SELECT e.*, CAST(NULL AS numeric) AS amount, CAST(NULL AS text) AS currency "
                  "FROM enq e WHERE e.counted AND NOT e.apart AND e.unanswered",
    LOST_EARLY: "SELECT e.*, CAST(NULL AS numeric) AS amount, CAST(NULL AS text) AS currency "
                "FROM enq e WHERE e.counted AND NOT e.apart AND NOT e.quoted AND e.lost",
    LOST: "SELECT q.id, 'deal' AS kind, q.name, q.owner_email, q.stage, q.entered_at, e.raw, "
          "q.amount, q.currency FROM deals q JOIN enq e ON e.id = q.enquiry "
          "WHERE e.counted AND NOT e.apart AND q.quoted AND q.deal_type = 'lost'",
}

_PAGE_SQL = """{ctes},
picked AS ({pick}),
inpart AS (
  SELECT p.* FROM picked p
  WHERE CAST(:all_parts AS boolean) OR p.raw = ANY(CAST(:raws AS text[]))
    OR (CAST(:with_none AS boolean) AND p.raw IS NULL)
)
SELECT (SELECT count(*) FROM inpart) AS total, i.id, i.kind, i.name, i.owner_email, i.stage,
  i.entered_at, i.amount, i.currency
FROM inpart i ORDER BY i.entered_at ASC NULLS LAST, i.id LIMIT CAST(:size AS bigint)
"""


async def _part_raws(db: Any, plan: _Plan, ask: MapAsk, part: str) -> tuple[list[str], bool]:
    """The stored values of one part, and whether the values with none are in it."""
    stats: dict[str | None, _Stat] = {}
    codes: list[str] = []
    for sql, binds, _chain in plan.cohorts:
        for r in (await db.execute(text(_STATS_SQL.replace("{ctes}", sql)), binds)).fetchall():
            stat = stats.setdefault(r.raw, _Stat(money=Counter()))
            if r.what == "enquiry":
                stat.seen += int(r.seen)
                stat.counted += int(r.counted)
            else:
                code = normalise_currency(r.currency)
                codes.append(code)
                stat.money[code] += float(r.money)  # type: ignore[index]
    currency = (ordered_currencies(codes) or ["INR"])[0]
    split = await _split(db, stats, ask.split, currency)
    if part not in split.order:
        raise HTTPException(
            status_code=404, detail="That part is not on the map. Read the map again.")
    raws = [raw for raw in stats if raw is not None and split.part_of(raw) == part]
    return raws, part == NONE


@router.get(
    "/reports/company-map/records", response_model=CohortRecords,
    dependencies=[Depends(require_company_map)],
)
async def company_map_records(
    ask: MapAsk = Depends(),
    leak: str = Query(description="not_answered, lost_before_quote or lost."),
    part: str | None = Query(None, max_length=500, description="The key of one part."),
    page: int = Query(1, ge=1, le=1_000_000),
    user: UserContext = Depends(get_current_user),
) -> CohortRecords:
    """The records behind one leak, or one part of it, 50 a page. The ones that
    came in first come first. 404: no such leak or part."""
    ask.check()
    refuse_nul([("leak", leak), ("part", part or "")])
    if leak not in LEAKS:
        raise HTTPException(
            status_code=404, detail="That leak is not on the map. Read the map again.")
    skip = (page - 1) * PAGE_SIZE
    async with _tenant_session() as db:
        plan = await _plan(db, ask, user)
        raws, with_none = await _part_raws(db, plan, ask, part) if part else ([], False)
        total, found = 0, []
        for sql, binds, is_chain in plan.cohorts:
            if leak == NOT_ANSWERED and not is_chain:
                continue  # a deal with no lead is never "not answered"
            rows = (await db.execute(
                text(_PAGE_SQL.replace("{ctes}", sql).replace("{pick}", _PICKS[leak])),
                {**binds, "all_parts": not part, "raws": raws, "with_none": with_none,
                 # Each cohort gives the first rows up to the end of the page.
                 "size": skip + PAGE_SIZE},
            )).fetchall()
            total += int(rows[0].total) if rows else 0
            found += list(rows)
    found.sort(key=lambda r: (r.entered_at is None,
                              r.entered_at.timestamp() if r.entered_at else 0.0, str(r.id)))
    return CohortRecords(total=total, page=page, rows=[
        CohortRecord(
            id=str(r.id), kind=r.kind, name=r.name or "", owner_email=r.owner_email,
            stage=r.stage or "", entered_at=wire(r.entered_at),
            amount=float(r.amount) if r.amount is not None else None,
            currency=normalise_currency(r.currency) if r.kind == "deal" and leak == LOST else None,
        )
        for r in found[skip:skip + PAGE_SIZE]
    ])


__all__ = ["CompanyMapReport", "company_map", "company_map_records"]
