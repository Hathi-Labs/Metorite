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
   the deal that counts for it in any pipeline (the chain rule of the funnel:
   the deal that went furthest), and each deal that came from no lead (rule 6
   of the cohorts). Each one is one ENQUIRY. A lead with two deals is one
   enquiry. The period is the last 12 months in the CRM zone, and both days
   are inside. An enquiry counts when its entry day (rule 1 of the funnel) is
   in the period. An imported record with no entry day is in no period, and
   ``undated`` counts it. A lead that converted (``core.OPEN_LEAD_SQL`` is
   false) while no deal names it in ``lead_id`` is left out: its deal, if the
   CRM holds it, counts as a deal with no lead. So no enquiry counts twice, and
   ``converted_apart`` counts those leads of the period.
2. **The three stages.**
   * Enquiries: each enquiry of the period.
   * Quotes: an enquiry whose deal has a first quote. The CRM keeps no quote
     record and no history of a deal amount, so the amount of the deal stands
     for its first quote (§13.10, "The source of a first quote"). A deal with
     an amount above zero has a quote. A deal in a Won stage has one too, with
     its amount or nothing. ``quote_source`` names the source.
   * Orders won: a quote whose deal is in a Won stage now (rule 5 of the
     cohorts: only that deal has won money).
3. **Rupees a year.** The width of a stage is the sum of the first quotes of
   its enquiries over the period. An enquiry has no value of its own (MAP-Q3),
   so the value of Enquiries is the value that went on to Quotes. The value of
   Orders won is the amount of each won deal. Two currencies never add up: each
   money figure is in ``currency``, the first of ``ordered_currencies``, and
   each other currency sits in ``other_currencies``. A count counts every
   currency.
4. **Now.** A stage also says what waits in it now, over each enquiry of any
   entry day: an enquiry with no quote that is not lost (a count, with no
   value), and a quote whose deal is open (the sum of its quotes).
5. **Days.** The median days from the entry to the quote (the entry of the
   deal), and from the quote to Won (the first row of the log into a Won
   stage). A sample needs both times in the log, and an estimate is never a
   sample (rule 6 of the funnel). With fewer than 5 samples the median is null.
   A deal with no lead has no time to its quote.
6. **The leaks.** Each leak of the period, below the stage that it leaves.
   * Not answered, at Enquiries, a COUNT and never a value (MAP-Q3). An enquiry
     is not answered when each of these holds: it is a lead with no deal, it
     is not lost, its stage now is of the type ``open``, the log holds no move
     of it (only its ``entered`` row), no activity touched it later than one
     hour after its entry (:data:`ANSWER_GRACE`), and it came in more than 3
     days ago (:data:`ANSWER_DAYS`). It reads only the records of the CRM,
     and never the mail of a member (D-EM-4). The hour keeps the touch of the
     record's own create, such as a web form, out. Any later touch counts as
     an answer, also a second form of the same person, so the count errs low.
     It is a definition for the owner to confirm.
   * Lost before a quote, at Enquiries, a count by lost reason.
   * Lost, at Quotes, the sum of the first quotes by lost reason.
   * Discounts are not in this stretch. The CRM keeps no history of an amount,
     so no figure says what a discount took (``discounts_known`` is false).
   So the enquiries add up: ``Enquiries = Quotes + not answered + lost before a
   quote + waiting``. And the quotes: ``Quotes = Orders won + lost + open``.
7. **One split.** ``segment`` is the ``industry`` of the account of the deal,
   else the ``industry`` of the lead. ``channel`` is the lead source, with the
   value groups of 2b (``cohorts._key_of``): the source of the lead, else the
   source of the deal. ``team`` is the owner of the enquiry. The 7 largest
   parts by quoted value keep their name, "Other" holds the rest, and a record
   with no value is the neutral part ``none``. Each stage and each leak has the
   same parts, and they add up to it.
8. **The records behind a leak** come from the same rows, so a list holds the
   records that its count counted, part by part.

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
    _times_sql,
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
#: A touch within this time of the entry is the record's own create (rule 6).
ANSWER_GRACE = timedelta(hours=1)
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
    #: The enquiries of the period that reached the stage.
    records: int
    #: Rupees a year: the money of the stage over the period, in ``currency``.
    value: float
    #: The parts of ``records`` and ``value``. They add up to them.
    parts: list[MapPart]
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
    answer_grace_hours: int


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
class _Row:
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
    quoted: bool
    value: float
    currency: str
    #: ``won``, ``lost`` or ``open``, by the stage of now.
    state: str
    reason: str | None
    unanswered: bool
    segment: str | None
    source: str | None
    to_quote: float | None
    to_won: float | None
    amount: float | None
    #: The deal that counts for the enquiry, and its name. A quote opens it.
    deal_id: str | None
    deal_name: str | None


#: The facts of each lead of the chain (rules 2, 6 and 7).
_CHAIN_ROWS = """{cohort},
times AS ({times}),
at_step AS (
  SELECT record, min(at) FILTER (WHERE step = 0) AS t_entry,
    min(at) FILTER (WHERE step = CAST(:deal_step AS int)) AS t_quote,
    min(at) FILTER (WHERE step = CAST(:won_step AS int)) AS t_won
  FROM times GROUP BY record
)
SELECT p.id, 'lead' AS kind, p.name, p.owner_email, p.stage, p.entered_at, p.estimated,
  p.lost, (c.id IS NOT NULL) AS counted, x.id AS deal, x.name AS deal_name, x.amount,
  x.currency, dm.type AS deal_type, lr.label AS reason,
  COALESCE(NULLIF(trim(co.industry), ''), NULLIF(trim(l.industry), '')) AS segment,
  COALESCE(NULLIF(trim(l.lead_source), ''), NULLIF(trim(x.lead_source), '')) AS source,
  (x.id IS NULL AND l.converted_deal_id IS NULL AND NOT p.lost AND lm.type = 'open'
    AND p.entered_at IS NOT NULL AND p.entered_at < CAST(:answer_by AS timestamptz)
    AND (l.last_activity_at IS NULL
         OR l.last_activity_at <= p.entered_at + CAST(:grace AS interval))
    AND NOT EXISTS (
      SELECT 1 FROM crm_status_changes sc
      WHERE sc.organization_id = CAST(:org AS uuid) AND sc.entity_type = 'lead'
        AND sc.entity_id = p.id AND sc.event IS DISTINCT FROM 'entered')
  ) AS unanswered,
  (x.id IS NULL AND NOT EXISTS (
    SELECT 1 FROM crm_leads o
    WHERE o.id = p.id AND o.organization_id = CAST(:org AS uuid) AND {open_lead})
  ) AS apart,
  t.t_entry, t.t_quote, t.t_won
FROM person p
LEFT JOIN cohort c ON c.id = p.id
JOIN crm_leads l ON l.id = p.id AND l.organization_id = CAST(:org AS uuid)
LEFT JOIN lead_map lm ON lm.id = l.status_id
LEFT JOIN crm_deals x ON x.id = p.deal_id AND x.organization_id = CAST(:org AS uuid)
LEFT JOIN deal_map dm ON dm.id = x.status_id
LEFT JOIN crm_companies co ON co.id = x.company_id AND co.organization_id = CAST(:org AS uuid)
LEFT JOIN crm_lost_reasons lr
  ON lr.id = p.lost_reason_id AND lr.organization_id = CAST(:org AS uuid) AND p.lost
LEFT JOIN at_step t ON t.record = p.id
"""

#: The facts of each deal that came from no lead (rule 1).
_ALONE_ROWS = """{cohort},
times AS ({times}),
at_step AS (
  SELECT record, min(at) FILTER (WHERE step = 0) AS t_entry,
    min(at) FILTER (WHERE step = CAST(:won_step AS int)) AS t_won
  FROM times GROUP BY record
)
SELECT p.id, 'deal' AS kind, p.name, p.owner_email, p.stage, p.entered_at, p.estimated,
  p.lost, (c.id IS NOT NULL) AS counted, x.id AS deal, x.name AS deal_name, x.amount,
  x.currency, dm.type AS deal_type, lr.label AS reason,
  NULLIF(trim(co.industry), '') AS segment, NULLIF(trim(x.lead_source), '') AS source,
  false AS unanswered, false AS apart, t.t_entry, t.t_entry AS t_quote, t.t_won
FROM person p
LEFT JOIN cohort c ON c.id = p.id
JOIN crm_deals x ON x.id = p.id AND x.organization_id = CAST(:org AS uuid)
LEFT JOIN deal_map dm ON dm.id = x.status_id
LEFT JOIN crm_companies co ON co.id = x.company_id AND co.organization_id = CAST(:org AS uuid)
LEFT JOIN crm_lost_reasons lr
  ON lr.id = p.lost_reason_id AND lr.organization_id = CAST(:org AS uuid) AND p.lost
LEFT JOIN at_step t ON t.record = p.id
"""


def _days(start: datetime | None, end: datetime | None, estimated: bool) -> float | None:
    """The days from *start* to *end*, or None when it is no sample (rule 5)."""
    if estimated or start is None or end is None or end < start:
        return None
    return (end - start).total_seconds() / SECONDS_PER_DAY


def _row(r: Any, alone: bool) -> _Row:
    amount = float(r.amount) if r.amount is not None else None
    deal_type = r.deal_type if r.deal is not None else None
    won = deal_type == "won"
    quoted = r.deal is not None and (won or (amount or 0) > 0)
    state = "won" if won else "lost" if r.lost else "open"
    return _Row(
        id=str(r.id), kind=r.kind, name=r.name or "", owner_email=r.owner_email,
        stage=r.stage or "", entered_at=r.entered_at, counted=bool(r.counted),
        estimated=bool(r.estimated), quoted=quoted,
        value=(amount or 0.0) if quoted else 0.0,
        currency=normalise_currency(r.currency if r.deal is not None else None),
        state=state,
        reason=(r.reason or UNATTRIBUTED_LOST) if state == "lost" else None,
        unanswered=bool(r.unanswered), segment=r.segment, source=r.source,
        to_quote=None if alone else _days(r.t_entry, r.t_quote, bool(r.estimated)),
        to_won=_days(r.t_quote, r.t_won, bool(r.estimated)) if won else None,
        amount=amount,
        deal_id=str(r.deal) if r.deal is not None else None, deal_name=r.deal_name,
    )


async def _rows(db: Any, ask: MapAsk, user: Any) -> tuple[list[_Row], dict[str, Any]]:
    """Each enquiry of the CRM (rule 1), and the frame of the answer."""
    zone = await crm_zone(db, current_tenant())
    today = _today(zone)
    since = _year_back(today)
    asked = _ask(None, since.isoformat(), today.isoformat(), None, ask.owner)
    plan = await _open(db, asked, user)
    moment = now()
    binds = {
        "deal_step": plan.funnel.deal_step, "won_step": plan.funnel.end,
        "answer_by": moment - timedelta(days=ANSWER_DAYS), "grace": ANSWER_GRACE,
    }
    found = (await db.execute(
        text(_CHAIN_ROWS.format(cohort=plan.cohort.sql, times=_times_sql(plan.funnel),
                                open_lead=OPEN_LEAD_SQL)),
        {**plan.cohort.binds, **binds},
    )).fetchall()
    # Rule 1: a lead that converted with no deal that names it is its deal.
    apart = sum(1 for r in found if r.apart and r.counted)
    rows = [_row(r, alone=False) for r in found if not r.apart]
    # Rule 6 of the cohorts: the deals that came from no lead.
    half = _DealsWithNoLead(_DEAL, None, "Deals with no lead", takes_unset=True)
    lone = await _built(db, (half,))
    alone = await _cohort(db, lone, asked, user, plan.zone)
    found = (await db.execute(
        text(_ALONE_ROWS.format(cohort=alone.sql, times=_times_sql(lone))),
        {**alone.binds, "won_step": lone.end},
    )).fetchall()
    rows += [_row(r, alone=True) for r in found]
    owner = alone.binds.get("owner")
    frame = {
        "date_from": since.isoformat(), "date_to": today.isoformat(), "zone": plan.zone,
        "scope": "owner" if owner else "all", "owner": owner, "converted_apart": apart,
    }
    return rows, frame


# ── The parts of a split (rule 7) ──────────────────────────────────────────


@dataclass(frozen=True)
class _Split:
    """Which part each row is in, and the words of each part."""

    of: dict[str, str]
    labels: dict[str, str]
    #: The parts in the order of the answer: by quoted value, then "Other", then "none".
    order: list[str]

    def part(self, row: _Row) -> str:
        return self.of[row.id]


def _spelled(rows: list[tuple[str, str]]) -> dict[str, str]:
    """The key of each part → the spelling of the most records."""
    seen: dict[str, Counter[str]] = {}
    for key, raw in rows:
        seen.setdefault(key, Counter())[raw] += 1
    return {k: min(c, key=lambda v: (-c[v], v)) for k, c in seen.items()}


async def _split(db: Any, rows: list[_Row], how: str, currency: str) -> _Split:
    """The parts of *how*, folded to :data:`NAMED_PARTS` and "Other"."""
    raw: dict[str, str] = {}
    labels: dict[str, str] = {NONE: _NONE_WORDS[how], OTHER: _OTHER_WORDS[how]}
    if how == "channel":
        owners = await _group_owners(db)
        for g in owners.values():
            labels[f"group:{g.id}"] = vg.shown(g.label)
        keyed = [(r, _key_of(r.source, owners)) for r in rows]
    elif how == "segment":
        keyed = [(r, f"segment:{value_key(r.segment)}" if r.segment and value_key(r.segment)
                  else NONE) for r in rows]
    else:
        keyed = [(r, f"owner:{r.owner_email.strip().lower()}"
                  if r.owner_email and r.owner_email.strip() else NONE) for r in rows]
    for row, key in keyed:
        raw[row.id] = key
    text_of = {"segment": lambda r: r.segment, "channel": lambda r: r.source,
               "team": lambda r: (r.owner_email or "").strip()}[how]
    for key, word in _spelled([(k, text_of(r) or "") for r, k in keyed]).items():
        labels.setdefault(key, vg.shown(word) if word else key)
    # The weight of a part: its quoted money of the period, then its enquiries.
    weight: dict[str, tuple[float, int]] = {}
    for row, key in keyed:
        if not row.counted or key == NONE:
            continue
        money, count = weight.get(key, (0.0, 0))
        add = row.value if row.quoted and row.currency == currency else 0.0
        weight[key] = (money + add, count + 1)
    ranked = sorted(weight, key=lambda k: (-weight[k][0], -weight[k][1], labels[k].lower(), k))
    kept = set(ranked[:NAMED_PARTS])
    of = {rid: (key if key == NONE or key in kept else OTHER) for rid, key in raw.items()}
    order = ranked[:NAMED_PARTS] + ([OTHER] if len(ranked) > NAMED_PARTS else []) + [NONE]
    return _Split(of, labels, order)


def _parts(
    rows: list[_Row], split: _Split, currency: str, money: list[_Row] | None = None,
) -> list[MapPart]:
    """The parts of *rows*, in the order of the split, with no empty part. The
    value of a part is the money of *money* in it: *rows* itself by default."""
    counts: Counter[str] = Counter(split.part(r) for r in rows)
    values: Counter[str] = Counter()
    for row in rows if money is None else money:
        if row.currency == currency:
            values[split.part(row)] += row.value
    return [MapPart(key=k, label=split.labels[k], records=counts[k],
                    value=round(values[k], 2))
            for k in split.order if counts[k]]


def _counts(rows: list[_Row], split: _Split) -> list[MapPart]:
    """The parts of a leak of a count: each value is 0 (MAP-Q3)."""
    counts: Counter[str] = Counter(split.part(r) for r in rows)
    return [MapPart(key=k, label=split.labels[k], records=counts[k], value=0.0)
            for k in split.order if counts[k]]


# ── The answer ──────────────────────────────────────────────────────────────


def _sum(rows: list[_Row], currency: str) -> float:
    """The money of *rows* in one currency. A quote is worth its first quote, and
    a won order its amount: the deal amount stands for both (rule 3)."""
    return round(sum(r.value for r in rows if r.currency == currency), 2)


def _median(samples: list[float]) -> tuple[float | None, int]:
    if len(samples) < MEDIAN_SAMPLES:
        return None, len(samples)
    return round(median(samples), 1), len(samples)


def _reasons(rows: list[_Row], money: bool, currency: str) -> list[LeakReason]:
    by: dict[str, list[_Row]] = {}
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


async def _report(db: Any, ask: MapAsk, user: Any) -> CompanyMapReport:
    rows, frame = await _rows(db, ask, user)
    period = [r for r in rows if r.counted]
    quoted = [r for r in period if r.quoted]
    currency = (ordered_currencies(r.currency for r in quoted) or ["INR"])[0]
    split = await _split(db, rows, ask.split, currency)
    won = [r for r in quoted if r.state == "won"]
    lost = [r for r in quoted if r.state == "lost"]
    early = [r for r in period if not r.quoted and r.state == "lost"]
    unanswered = [r for r in period if r.unanswered]
    waiting_now = [r for r in rows if not r.quoted and r.state == "open"]
    quoted_now = [r for r in rows if r.quoted and r.state == "open"]

    quote_parts = _parts(quoted, split, currency)
    # An enquiry has no value of its own: a part of Enquiries carries the value
    # of its quotes (rule 3).
    enquiry_parts = _parts(period, split, currency, money=quoted)
    to_quote, quote_samples = _median([d for r in quoted if (d := r.to_quote) is not None])
    to_won, won_samples = _median([d for r in won if (d := r.to_won) is not None])
    stages = [
        MapStage(key=ENQUIRIES, label=_STAGE_WORDS[ENQUIRIES], records=len(period),
                 value=_sum(quoted, currency), parts=enquiry_parts,
                 now_records=len(waiting_now), now_value=None,
                 median_days=to_quote, median_samples=quote_samples),
        MapStage(key=QUOTES, label=_STAGE_WORDS[QUOTES], records=len(quoted),
                 value=_sum(quoted, currency), parts=quote_parts,
                 now_records=len(quoted_now), now_value=_sum(quoted_now, currency),
                 median_days=to_won, median_samples=won_samples),
        MapStage(key=WON, label=_STAGE_WORDS[WON], records=len(won),
                 value=_sum(won, currency), parts=_parts(won, split, currency),
                 now_records=0, now_value=None, median_days=None, median_samples=0),
    ]
    lost_parts = _parts(lost, split, currency)
    money_leaks = [MoneyLeak(
        key=LOST, at=QUOTES, label="Quotes lost", records=len(lost),
        value=_sum(lost, currency), parts=lost_parts,
        reasons=_reasons(lost, True, currency), why=_why(lost_parts, quote_parts, True),
    )]
    count_leaks = []
    for key, mine, label in ((NOT_ANSWERED, unanswered, "Enquiries not answered"),
                             (LOST_EARLY, early, "Lost before a quote")):
        parts = _counts(mine, split)
        count_leaks.append(CountLeak(
            key=key, at=ENQUIRIES, label=label, records=len(mine), parts=parts,
            reasons=_reasons(mine, False, currency) if key == LOST_EARLY else [],
            why=_why(parts, enquiry_parts, False),
        ))
    others = [
        OtherCurrency(currency=code, quotes=_sum(quoted, code), won=_sum(won, code),
                      lost=_sum(lost, code))
        for code in ordered_currencies(r.currency for r in quoted) if code != currency
    ]
    return CompanyMapReport(
        stretch=ask.stretch, period=ask.period, split=ask.split, **frame,
        currency=currency, other_currencies=others, quote_source="deal_amount",
        discounts_known=False, stages=stages, money_leaks=money_leaks,
        count_leaks=count_leaks,
        later=[LaterStage(key=k, label=w) for k, w in _LATER],
        undated=sum(1 for r in rows if r.entered_at is None),
        estimated=sum(1 for r in period if r.estimated),
        answer_days=ANSWER_DAYS, answer_grace_hours=int(ANSWER_GRACE.total_seconds() // 3600),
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


def _leak_rows(rows: list[_Row], leak: str) -> list[_Row]:
    """The rows of one leak (rule 8): the same picks as :func:`_report`."""
    period = [r for r in rows if r.counted]
    if leak == NOT_ANSWERED:
        return [r for r in period if r.unanswered]
    if leak == LOST_EARLY:
        return [r for r in period if not r.quoted and r.state == "lost"]
    return [r for r in period if r.quoted and r.state == "lost"]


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
    waited longest come first. 404: no such leak or part."""
    ask.check()
    refuse_nul([("leak", leak), ("part", part or "")])
    if leak not in LEAKS:
        raise HTTPException(
            status_code=404, detail="That leak is not on the map. Read the map again.")
    async with _tenant_session() as db:
        rows, _frame = await _rows(db, ask, user)
        mine = _leak_rows(rows, leak)
        if part:
            quoted = [r for r in rows if r.counted and r.quoted]
            currency = (ordered_currencies(r.currency for r in quoted) or ["INR"])[0]
            split = await _split(db, rows, ask.split, currency)
            if part not in split.order:
                raise HTTPException(
                    status_code=404, detail="That part is not on the map. Read the map again.")
            mine = [r for r in mine if split.part(r) == part]
    # The enquiry that came in first waited longest.
    mine.sort(key=lambda r: (r.entered_at is None, r.entered_at.timestamp() if r.entered_at else 0.0, r.id))
    skip = (page - 1) * PAGE_SIZE
    return CohortRecords(
        total=len(mine), page=page, rows=[_record(r) for r in mine[skip:skip + PAGE_SIZE]])


def _record(row: _Row) -> CohortRecord:
    """One record of a list. A quote opens its deal, and an enquiry with no
    quote opens itself."""
    if row.quoted and row.deal_id:
        return CohortRecord(
            id=row.deal_id, kind="deal", name=row.deal_name or row.name,
            owner_email=row.owner_email, stage=row.stage, entered_at=wire(row.entered_at),
            amount=row.amount, currency=row.currency,
        )
    return CohortRecord(
        id=row.id, kind=row.kind, name=row.name, owner_email=row.owner_email, stage=row.stage,
        entered_at=wire(row.entered_at), amount=None, currency=None,
    )


__all__ = ["CompanyMapReport", "company_map", "company_map_records"]
