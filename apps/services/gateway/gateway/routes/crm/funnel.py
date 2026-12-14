"""CRM · the funnel: where do leads and deals drop off (CRX rung 4c, task 6059).

Spec: ``project-docs/specs/crm_complete.md`` §7, "4c. H3, funnel route v2".
The contract of the answer, with one worked example, is there too.

    GET /crm/reports/funnel/v2           the steps of one pipeline, and each drop
    GET /crm/reports/funnel/v2/dropped   the records behind one drop, in pages

**Read only, and dark.** The CRM router runs the kill switch (404),
``feature:crm`` (403) and the access rule (403), as for each other report. Then
``flags.require_crm_funnel`` gives 404 to an org off ``CRM_FUNNEL_ORGS``, before
any input is checked. A Mirror organization gets 409, unless it is on
``CRM_MIRROR_JOURNEY_ORGS`` and its log holds 10 moves of the sync or of the Zoho
history (CRX 7b, ``core.refuse_unread_moves``). Such an org reads its funnel by
these rules, and ``moves_from`` says the day of its first move. A Mirror org has
no lead pipeline, so its chain starts at the default lead list: the Zoho lead
statuses. ``GET /crm/reports/funnel`` and its numbers do not change.

The rules
=========

The owner decides from these numbers. Each rule has a test in
``tests/unit/test_crm_funnel_v2_r8.py``.

1. **The cohort.** A record counts when it ENTERED the funnel in the window.
   Its entry time is the ``changed_at`` of its ``entered`` row. With no such
   row, a record made in Metorite takes ``created_at``. An imported record
   (``ext_source``, ``zoho_id``, or the source ``import`` of a file) has no
   date, because the import day is never a date. The live ``entered`` row of a file
   import holds that day, so it gives none. It is UNDATED: out of every window, and in when no window is given.
   ``undated`` counts these records. Both dates of a window are inclusive, and
   a day is a day in the CRM zone (``field_sql.crm_zone``), as on each list.
2. **The steps.** First the entry. Then each open stage, type ``open`` or
   ``ongoing``, in the order of the board. Then Won. In a chain: the entry, the
   open lead stages, "Deal created", the open deal stages, then Won. **Lost is
   never a step.** A stage on hold is no step either: a move into it says nothing
   about how far a record came.
3. **Reached step k** means that the furthest step that the record EVER reached
   is k or later. So the funnel narrows by design. A skipped stage counts as
   passed, and a move back takes no step away. A record that was won and then
   opened again did reach Won.
4. **Dropped at step k** means that the furthest step is k. So the records of a
   drop are ``reached[k] - reached[k + 1]``, and ``entered`` is ``won`` plus
   every drop. A drop has two parts. ``lost``: the record is in a Lost stage
   now. ``open``: it is in any other stage now, which holds the records that
   still move. ``idle`` is the part of ``open`` with no life for more than
   14 days. The last sign of life is the newest of: the last row of the stage
   log (never the row of a backfill, which holds the date of the creation), ``last_activity_at`` (each note, call, meeting, mail and stage change
   writes it), and ``created_at`` of a record made in Metorite. An imported
   record with none of these is idle when its import is older than 14 days, and
   its ``idle_days`` is null: the import day bounds it, and no date gives it.
5. **An estimate** (decision Q8 A). A record with no stage history counts
   through each earlier open stage up to the stage it is in. A won one counts
   through all. A lost one counts in the entry only. One on hold counts through
   the open stages before its stage on the board. The only
   row of a record that the backfill dated (``origin = 'backfill_current'``) is
   no history: it holds the stage of the day of the backfill. A chain record is
   an estimate when its lead, or the deal that counts for it, has no history.
   ``recorded_only`` leaves the estimates out.
   A record is an estimate too when its log starts in the middle of this
   pipeline: the last bullet of "Which log rows count".
6. **Percent and days.** The percent of the step before, the percent from the
   start, and the median days from the step before. A sample of the median is a
   record whose log holds the time of BOTH steps, so a skipped stage gives no
   0-day sample. With fewer than 5 samples the median is null. An estimate is
   never a sample.

Which log rows count
====================

* **Ids first.** A row names a stage by id. The name counts only for a row with
  no id, and for an id that names no stage any more (build note B7 of 4a: a
  merge deletes a stage). So a renamed stage keeps its history.
* **A row counts for the pipeline that it names.** Two pipelines can share one
  stage, so the id of the stage is not enough. A row of another pipeline counts
  for nothing here: a deal that moved between pipelines starts this funnel with
  its moves in this one. A live row with no pipeline means the default lead
  list, or the default deal pipeline. A row that was written before 4a names no
  pipeline at all, and it counts by its stage.
* **``from`` counts for the first MOVE of the log only.** Every later ``from`` is
  the ``to`` of the row before, or a stage of another pipeline. The row of a
  backfill is not a move, and it has no place in the order: it holds the date of
  the creation and the stage of the day of the backfill. So it never takes the
  place of the first move. When it names another pipeline, the record was there
  at some time, and no ``from`` counts.
* **A record can come from another pipeline with no row for it.** A change of
  the pipeline alone writes no row until 3f (task 2043) ships. The next move
  then holds a ``from`` that is a step of this pipeline, and no row says that
  the record was at that step here. One change of the pipeline AND the stage
  writes the same row, so the log cannot tell the two apart. That step does not
  count, and the record is an estimate (rule 5). ⚠️ The limit: a record that
  left and came back, with no move in between, reads as recorded.
* **A name that is no stage of this funnel is ``unmatched``**: a deleted stage,
  or a stage of another pipeline. It is never "later than the end".

The order of the board
======================

In Native mode the board orders the deal stages by
``crm_deal_statuses.position`` (``orderLanes`` in ``lib/board.ts``), because the
Settings reorder writes only that. ``crm_pipeline_stages.position`` is NOT the
order: a new stage goes there after Closed Lost. The Leads board does the same
with ``crm_lead_statuses.position`` (``orderStageList``). It never reads
``crm_lead_pipeline_stages.position``, which only the create of a lead pipeline
writes. So both halves rank by the position of the ORGANIZATION, then by name.
One case differs (CRM-M3c): for an org on ``CRM_STAGE_EDIT_ORGS``, each deal
pipeline that is not the default ranks by its own ``crm_pipeline_stages``
position, as its board does. A stage that it does not list goes after those.
Each stage has its own step, so there are no ties.

A stage that the pipeline does not list is a step while it holds a record of the
pipeline, as it is a lane of the board. The whole pipeline decides that, never
the filters, so a filter changes no step. A hidden stage that holds no record is
no lane and no step, and a record that was in it reached the step before it.

The chain
=========

A lead pipeline feeds ``feeds_pipeline_id``. NULL there means the default deal
pipeline, which is where a convert puts the deal of such a lead, and of a lead on
the default list (``crm_conversational.md`` CRM-M4, "The feed rule"). A lead and
its deal join by ``crm_deals.lead_id``. A lead with two deals counts once, by the
deal that went furthest. A deal in ANOTHER deal pipeline reaches "Deal created"
and no deal stage, and ``deals_elsewhere`` counts those leads.

Fences: ``tests/unit/test_crm_funnel_v2_r8.py`` (R8).
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Query
from gateway.crm_sync.terms import MEANING_MARKS, value_index, value_matches
from gateway.routes.crm.core import (
    EFFECTIVE_STATUS_COLUMNS,
    WEIGHTED_TYPES,
    _tenant_session,
    current_tenant,
    default_pipeline_id,
    now,
    own_stage_order,
    parse_iso_date,
    refuse_unread_moves,
    resolve_owner,
    router,
    wire,
)
from gateway.routes.crm.field_sql import ZONE_PARAM, crm_zone, day_start
from gateway.routes.crm.flags import require_crm_funnel
from gateway.routes.crm.records import refuse_nul
from gateway.routes.crm.reports import DEFAULT_LEAD_LIST, SECONDS_PER_DAY, UNATTRIBUTED_LOST
from gateway.routes.crm.value_groups import counted_values, field_of, joined, short_forms
from pydantic import BaseModel, Field
from sqlalchemy import text

#: The word of ``?pipeline=`` for the leads with no pipeline.
DEFAULT_LEADS = "leads"
#: A record with no life for more days than this is idle (rule 4).
IDLE_DAYS = 14
#: The fewest samples that give a median (rule 6).
MEDIAN_SAMPLES = 5
#: The records on one page of a drop (rule 4).
PAGE_SIZE = 50
#: The longest page, as the page cap of the sandbox door.
PAGE_MAX = 100

#: The keys of the steps that are no stage. A stage step has the stage id.
ENTRY, DEAL_CREATED, WON = "entry", "deal_created", "won"

#: The step of a log name that is no stage of this funnel.
_STRAY = -1


# ── The answer ──────────────────────────────────────────────────────────────


class FunnelPipeline(BaseModel):
    """One pipeline of the funnel."""

    #: The pipeline id, or null for the default lead list.
    id: str | None
    #: Its name. "Default list" for the default lead list.
    name: str
    #: ``lead`` or ``deal``.
    kind: str


class FunnelReason(BaseModel):
    """One lost reason of a drop."""

    #: The words of the reason.
    label: str
    #: The lost records of the drop with this reason.
    records: int
    #: False for "Not recorded": the lost records with no reason.
    attributed: bool


class FunnelDrop(BaseModel):
    """The records that came as far as this step, and no further."""

    #: ``lost`` plus ``open``.
    records: int
    #: In a Lost stage now.
    lost: int
    #: In any other stage now. These records can still move on.
    open: int
    #: The part of ``open`` with no life for more than ``idle_after_days``.
    idle: int
    #: The part of ``records`` that is an estimate.
    estimated: int
    #: The reasons of ``lost``, the most records first. They add up to ``lost``.
    reasons: list[FunnelReason]


class FunnelStepOut(BaseModel):
    """One step of the funnel."""

    #: ``entry``, a stage id, ``deal_created`` or ``won``. Send it as ``step``
    #: to ``/crm/reports/funnel/v2/dropped``.
    key: str
    #: ``entry``, ``stage``, ``deal_created`` or ``won``.
    kind: str
    #: The words to show: the stage name, "Entered", "Deal created" or "Won".
    label: str
    #: ``lead`` or ``deal``: which half of a chain the step is in.
    half: str
    #: The stage id of a ``stage`` step, else null.
    stage_id: str | None
    #: The records whose furthest step is this one or a later one.
    reached: int
    #: The part of ``reached`` that is an estimate.
    estimated: int
    #: ``reached`` as a percent of the step before. Null on the first step, and
    #: when the step before holds no record.
    percent_of_previous: float | None
    #: ``reached`` as a percent of the first step. Null when it holds no record.
    percent_of_start: float | None
    #: The median days from the step before to this one. Null with fewer than 5
    #: samples.
    median_days: float | None
    #: The records that the median is over. Show it with the median.
    median_samples: int
    #: The records that stopped here. Null on the last step.
    drop: FunnelDrop | None


class FunnelStray(BaseModel):
    """A stage name of the log that is no stage of this funnel."""

    #: The name, as the log holds it.
    name: str
    #: The records whose log holds it.
    records: int


class FunnelUnmatched(BaseModel):
    """The stage names of the log that are no stage of this funnel."""

    #: The records with one such name or more. Each still counts in the steps.
    records: int
    #: Each such name, the most records first.
    stages: list[FunnelStray]


class FunnelReportV2(BaseModel):
    """``GET /crm/reports/funnel/v2``. ``entered`` is ``won`` plus the
    ``drop.records`` of each step."""

    #: The pipeline of the question.
    pipeline: FunnelPipeline
    #: The deal pipeline of a chain, else null.
    feeds: FunnelPipeline | None
    #: The first day of the window, ``YYYY-MM-DD``, inclusive. Null is open.
    date_from: str | None
    #: The last day of the window, ``YYYY-MM-DD``, inclusive. Null is open.
    date_to: str | None
    #: The zone of a day of the window. Show it beside the dates.
    zone: str
    #: The stored lead sources that ``source`` counted. Null with no ``source``.
    #: Empty: no lead of this CRM has that source, so each count is 0.
    source_values: list[str] | None
    #: True when the estimates are left out.
    recorded_only: bool
    #: The records that entered in the window.
    entered: int
    #: The records that reached Won, the last step.
    won: int
    #: The part of ``entered`` that is an estimate. 0 with ``recorded_only``.
    estimated: int
    #: The estimates that ``recorded_only`` left out. 0 without it.
    estimates_left_out: int
    #: The records with no entry date. A window leaves them out, and with no
    #: window they are part of ``entered``.
    undated: int
    #: A chain: the leads whose deal is in another deal pipeline. They count in
    #: "Deal created" and in no deal stage.
    deals_elsewhere: int
    #: The stage names of the log that this funnel does not have.
    unmatched: FunnelUnmatched
    #: The days behind ``idle``.
    idle_after_days: int = IDLE_DAYS
    #: In order. The first is the entry, and the last is Won.
    steps: list[FunnelStepOut]
    #: CRX 7b: a Mirror org only. The day of the first move that the sync saw
    #: (``core.mirror_moves_since``), ``YYYY-MM-DD`` in ``zone``. Before it, the steps of a record are estimates.
    #: A Native org gets no such key, so its answer is the one of before.
    moves_from: str | None = Field(default=None, exclude_if=lambda value: value is None)


class FunnelRecord(BaseModel):
    """One record that stopped at the step."""

    #: The record that entered the funnel. In a chain it is the lead.
    id: str
    #: ``lead`` or ``deal``.
    kind: str
    #: The name of the record.
    name: str
    #: The owner of the record, or null.
    owner_email: str | None
    #: The name of its stage now. In a chain, the stage of its deal.
    stage: str
    #: ``open`` or ``lost``.
    state: str
    #: Null for an open record. "Not recorded" for a lost one with no reason.
    lost_reason: str | None
    #: Whole days since the last sign of life. Null when no date gives it.
    idle_days: int | None
    #: True for an open record with no life for more than 14 days.
    idle: bool
    #: True for an estimate (rule 5).
    estimated: bool
    #: When it entered the funnel, or null for an undated record.
    entered_at: str | None
    #: A chain: the deal that counts for the lead, else null.
    deal_id: str | None
    #: A chain: the name of that deal, else null.
    deal_name: str | None


class FunnelDropped(BaseModel):
    """``GET /crm/reports/funnel/v2/dropped``. ``total`` is the
    ``drop.records`` of the step."""

    #: The key of the step.
    step: str
    #: The words of the step.
    label: str
    #: The records of the drop, on every page.
    total: int
    #: The page of this answer, from 1.
    page: int
    #: The records on a full page.
    page_size: int = PAGE_SIZE
    #: The open records first, the longest idle first. Then the lost ones.
    rows: list[FunnelRecord]


# ── The question ────────────────────────────────────────────────────────────


class FunnelAsk:
    """The inputs of both routes. A class, so the two can never differ."""

    def __init__(
        self,
        pipeline: str | None = Query(
            None, description="A lead pipeline id, a deal pipeline id, or 'leads'."),
        chain: bool = Query(
            False, description="Go on into the deal pipeline that the leads feed."),
        date_from: str | None = Query(None, alias="from", description="YYYY-MM-DD"),
        date_to: str | None = Query(None, alias="to", description="YYYY-MM-DD"),
        source: str | None = Query(None, description="A lead source."),
        owner: str | None = Query(None, description="An email address, or 'me'."),
        recorded_only: bool = Query(False, description="Leave the estimates out."),
    ) -> None:
        self.pipeline = (pipeline or "").strip()
        self.chain = chain
        self.date_from = date_from
        self.date_to = date_to
        self.source = (source or "").strip()
        self.owner = (owner or "").strip()
        self.recorded_only = recorded_only

    def window(self) -> tuple[date | None, date | None]:
        """The two dates, checked. A bad one is a 422 before any SQL."""
        since = parse_iso_date("from", self.date_from)
        until = parse_iso_date("to", self.date_to)
        if since and until and since > until:
            raise HTTPException(
                status_code=422, detail="The start date is after the end date.")
        return since, until

    def check(self) -> None:
        refuse_nul([("pipeline", self.pipeline), ("source", self.source),
                    ("owner", self.owner)])
        self.window()
        if not self.pipeline:
            raise HTTPException(
                status_code=422,
                detail="Pick a pipeline, or the default lead list ('leads').",
            )


# ── The steps of one pipeline ───────────────────────────────────────────────


@dataclass(frozen=True)
class _Kind:
    """The tables of one kind of record. Each text is a literal of this module,
    so SQL may hold it."""

    word: str
    records: str
    name: str
    statuses: str
    members: str


_LEAD = _Kind("lead", "crm_leads", "lead_name", "crm_lead_statuses",
              "crm_lead_pipeline_stages")
_DEAL = _Kind("deal", "crm_deals", "name", "crm_deal_statuses", "crm_pipeline_stages")


@dataclass(frozen=True)
class _Half:
    """One pipeline of the funnel: its leads, or its deals."""

    kind: _Kind
    #: None for the default lead list.
    pipeline_id: str | None
    name: str
    #: True for the default lead list, and for the default deal pipeline. A
    #: record with no pipeline belongs there.
    takes_unset: bool
    #: True when the board ranks the stages by the places of this pipeline
    #: (module docstring, "The order of the board").
    own_order: bool = False

    def _named(self, alias: str) -> str:
        return f"{alias}.pipeline_id = CAST(:{self.kind.word}_pipeline AS uuid)"

    def holds(self, alias: str = "r") -> str:
        """The WHERE of the records of this pipeline."""
        if self.pipeline_id is None:
            return f"{alias}.pipeline_id IS NULL"
        if self.takes_unset:
            return f"({self._named(alias)} OR {alias}.pipeline_id IS NULL)"
        return self._named(alias)

    def counts(self, alias: str = "c") -> str:
        """The term of a log row that counts for this pipeline (module
        docstring, "Which log rows count")."""
        if self.takes_unset:
            return self.holds(alias)
        # A row that the journey log wrote and that names no pipeline is of
        # the default one. Any other such row does not know its pipeline.
        return (
            f"({self._named(alias)} OR ({alias}.pipeline_id IS NULL "
            f"AND {alias}.origin IS DISTINCT FROM 'live' "
            f"AND {alias}.origin IS DISTINCT FROM 'backfill_current'))"
        )

    def binds(self) -> dict[str, Any]:
        if self.pipeline_id is None:
            return {}
        return {f"{self.kind.word}_pipeline": self.pipeline_id}

    def wire(self) -> FunnelPipeline:
        return FunnelPipeline(id=self.pipeline_id, name=self.name, kind=self.kind.word)


@dataclass(frozen=True)
class _Place:
    """What one stage of the organization means in this funnel."""

    id: str
    name: str
    type: str
    #: The step that a record in this stage reached. 0 is the entry, and
    #: :data:`_STRAY` is no stage of this funnel.
    step: int
    #: True when the stage IS the step, so its time is the time of the step.
    exact: bool
    #: The step of an estimate in this stage (rule 5). It differs from ``step``
    #: for a stage on hold only.
    guess: int


@dataclass(frozen=True)
class _Step:
    key: str
    kind: str
    label: str
    half: str
    stage_id: str | None = None


@dataclass(frozen=True)
class _Funnel:
    """One funnel: one pipeline, or a lead pipeline and the deal one it feeds."""

    halves: tuple[_Half, ...]
    #: Each half → what each stage of the organization means in it.
    places: tuple[tuple[_Place, ...], ...]
    steps: tuple[_Step, ...]

    @property
    def end(self) -> int:
        """The number of the last step, Won."""
        return len(self.steps) - 1

    @property
    def deal_step(self) -> int:
        """The number of "Deal created". Only a chain has it."""
        return next(i for i, s in enumerate(self.steps) if s.kind == DEAL_CREATED)


async def _stage_rows(db: Any, half: _Half) -> list[Any]:
    """Each stage of the organization, with ``listed`` (the pipeline lists it)
    and ``held`` (a record of the pipeline is in it now)."""
    kind = half.kind
    listed = "true" if half.pipeline_id is None else (
        f"EXISTS (SELECT 1 FROM {kind.members} ps WHERE ps.status_id = s.id "
        f"AND ps.pipeline_id = CAST(:{kind.word}_pipeline AS uuid))"
    )
    # CRM-M3c: the own order of a deal pipeline that is not the default.
    place = "NULL" if not half.own_order else (
        f"(SELECT ps.position FROM {kind.members} ps WHERE ps.status_id = s.id "
        f"AND ps.pipeline_id = CAST(:{kind.word}_pipeline AS uuid))"
    )
    return list((await db.execute(
        text(
            f"SELECT {EFFECTIVE_STATUS_COLUMNS[kind.statuses]}, {listed} AS listed, "
            f"{place} AS place, "
            f"EXISTS (SELECT 1 FROM {kind.records} r WHERE r.status_id = s.id "
            f"AND {half.holds()}) AS held "
            f"FROM {kind.statuses} s WHERE s.organization_id = CAST(:org AS uuid)"
        ),
        {"org": current_tenant(), **half.binds()},
    )).fetchall())


def _climb(
    rows: list[Any], half: str, *, base: int, ends: bool,
) -> tuple[list[_Place], list[_Step]]:
    """The places and the steps of one half, after step number *base*.

    The order is the one of the board (module docstring): the position of the
    organization, then the name. The own place of the pipeline goes first, when
    a row has one. *ends* is True for the half that Won closes.
    """
    order = sorted(rows, key=lambda r: (
        r.place is None, int(r.place or 0), int(r.position or 0), str(r.name).lower(), str(r.id),
    ))
    found: list[tuple[Any, int | None, bool, int | None]] = []
    steps: list[_Step] = []
    for row in order:
        at = base + len(steps)
        if not (row.listed or row.held):
            found.append((row, _STRAY, False, _STRAY))
        elif row.type == "won":
            found.append((row, None, ends, None))
        elif row.type not in WEIGHTED_TYPES:
            found.append((row, 0, False, at if row.type == "on_hold" else 0))
        elif (row.hidden or row.source_gone_at is not None) and not row.held:
            found.append((row, at, False, at))
        else:
            steps.append(_Step(str(row.id), "stage", str(row.name), half, str(row.id)))
            found.append((row, at + 1, True, at + 1))
    top = base + len(steps)
    if ends:
        steps.append(_Step(WON, WON, "Won", half))
        top += 1
    return [
        _Place(str(row.id), str(row.name), str(row.type), top if step is None else step,
               exact, top if guess is None else guess)
        for row, step, exact, guess in found
    ], steps


_PIPELINE_SQL = (
    "SELECT id, name, kind, feeds_pipeline_id FROM crm_pipelines "
    "WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid)"
)


async def _pipeline(db: Any, pipeline_id: str) -> Any:
    """The row of one pipeline of this organization, else 404. An id of another
    organization, an unknown one and a malformed one read the same."""
    row = None
    try:
        wanted = str(UUID(pipeline_id))
    except ValueError:
        wanted = ""
    if wanted:
        row = (await db.execute(
            text(_PIPELINE_SQL), {"org": current_tenant(), "id": wanted},
        )).first()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail="That pipeline does not exist in your CRM. Pick one from the list.",
        )
    return row


async def _deal_half(db: Any, row: Any) -> _Half:
    default = await default_pipeline_id(db)
    unset = str(row.id) == default
    return _Half(
        _DEAL, str(row.id), str(row.name), takes_unset=unset,
        own_order=await own_stage_order(db, str(row.id)),
    )


async def _halves(db: Any, ask: FunnelAsk) -> tuple[_Half, ...]:
    """The pipeline of the question, and the deal pipeline of a chain."""
    feeds = None
    if ask.pipeline.lower() == DEFAULT_LEADS:
        lead = _Half(_LEAD, None, DEFAULT_LEAD_LIST, takes_unset=True)
    else:
        row = await _pipeline(db, ask.pipeline)
        if row.kind != "lead":
            if ask.chain:
                raise HTTPException(status_code=422, detail=(
                    "That is a deal pipeline, and a deal does not go on into another "
                    "pipeline. Pick a lead pipeline, or switch off 'chain'."
                ))
            return (await _deal_half(db, row),)
        feeds = row.feeds_pipeline_id
        lead = _Half(_LEAD, str(row.id), str(row.name), takes_unset=False)
    if not ask.chain:
        return (lead,)
    # The feed rule: no feed means the default deal pipeline of now.
    target = str(feeds) if feeds else await default_pipeline_id(db)
    if not target:
        raise HTTPException(status_code=422, detail=(
            "Your CRM has no deal pipeline yet, so these leads go nowhere. "
            "Make a deal pipeline, or switch off 'chain'."
        ))
    return lead, await _deal_half(db, await _pipeline(db, target))


async def pipeline_refusal(db: Any, pipeline: str, chain: bool) -> str | None:
    """Why a saved funnel cannot read its pipeline now, in words, or None (5e).

    It asks :func:`_halves`, so a saved funnel and the funnel never disagree."""
    ask = FunnelAsk(pipeline, chain, None, None, None, None, False)
    try:
        await _halves(db, ask)
    except HTTPException as exc:
        if exc.status_code == 404:
            return "The pipeline of this funnel is gone. Pick another one."
        return str(exc.detail)
    return None


async def _funnel(db: Any, ask: FunnelAsk) -> _Funnel:
    return await _built(db, await _halves(db, ask))


async def _built(db: Any, halves: tuple[_Half, ...]) -> _Funnel:
    """The funnel over *halves*. ``cohorts.py`` builds one over all the leads."""
    first = halves[0].kind.word
    steps = [_Step(ENTRY, ENTRY, "Entered", first)]
    places: list[tuple[_Place, ...]] = []
    for index, half in enumerate(halves):
        if index:
            steps.append(_Step(DEAL_CREATED, DEAL_CREATED, "Deal created", half.kind.word))
        own, more = _climb(
            await _stage_rows(db, half), half.kind.word,
            base=len(steps) - 1, ends=half is halves[-1],
        )
        places.append(tuple(own))
        steps += more
    return _Funnel(halves, tuple(places), tuple(steps))


# ── The records ─────────────────────────────────────────────────────────────


def _bare(value: str) -> str:
    """A value without its case, its spaces and its marks. ``+`` and ``#`` stay,
    because they change a meaning."""
    return "".join(
        ch for ch in unicodedata.normalize("NFC", value).casefold()
        if ch.isalnum() or ch in MEANING_MARKS or unicodedata.category(ch) in ("Mn", "Mc")
    )


#: The stored lead sources of one table, with their counts.
_SOURCES_SQL = (
    "SELECT lead_source AS value, count(*) AS n FROM {table} "
    "WHERE organization_id = CAST(:org AS uuid) AND lead_source IS NOT NULL GROUP BY 1"
)


async def source_values(db: Any, asked: str, *, deals: bool = False) -> list[str]:
    """The stored lead sources that ``source`` counts (``crm_platform.md``
    §18.16.6): each spelling of it, in another case, with other spaces or with
    another mark. With none of those, the one longer value that it starts.

    For an org on ``CRM_VALUE_GROUPS_ORGS`` the value groups decide (2b, task
    6056): a group counts each value in it, and the answer is the one of a total
    with ``custom.lead_source`` (``value_groups.counted_values``). The funnel is
    a total, so it reads a short form too. The list of a drop holds the records
    that its count counted, so it uses the same values.

    *deals*: the values that the deals hold count too. A deal form writes one
    (2a), and then no lead may hold it.

    The ONE place of this rule in the funnel."""
    held = [(str(r.value), int(r.n)) for r in (await db.execute(
        text(_SOURCES_SQL.format(table="crm_deals")), {"org": current_tenant()},
    )).fetchall()] if deals else []
    field = field_of("leads", "lead_source")
    if field is not None:
        with short_forms():
            return await counted_values(db, field, [asked], more=held)
    rows = (await db.execute(
        text(_SOURCES_SQL.format(table="crm_leads")), {"org": current_tenant()},
    )).fetchall()
    stored = joined([(str(r.value), int(r.n)) for r in rows], held)
    known = {v for v, _n in stored}

    # `complete=False` counts the equal values only, and no short form.
    same = known & set(value_matches(asked, value_index(stored, complete=False)))
    if _bare(asked):
        same |= {v for v in known if _bare(v) == _bare(asked)}
    if not same:
        same = known & set(value_matches(asked, value_index(stored)))
    return sorted(same)


async def _filters(
    db: Any, funnel: _Funnel, ask: FunnelAsk, user: Any,
) -> tuple[str, dict[str, Any]]:
    """The WHERE of the records that enter the funnel, with its binds. The
    owner and the source are those of the lead in a chain."""
    half = funnel.halves[0]
    clauses = ["r.organization_id = CAST(:org AS uuid)", half.holds()]
    bound: dict[str, Any] = {}
    owner = resolve_owner(ask.owner or None, user)
    if owner:
        clauses.append("lower(trim(r.owner_email)) = :owner")
        bound["owner"] = owner.strip().lower()
    if ask.source:
        term = "lead_source = ANY(CAST(:sources AS text[]))"
        bound["sources"] = await source_values(db, ask.source, deals=half.kind is _DEAL)
        # A deal has the source of the lead that it came from. With no lead, or
        # a lead with no source, it has its own: the one that a deal form wrote
        # (2a, migration 714). Off ``CRM_TOUCH_ORGS`` no deal has one.
        of_lead = (
            "EXISTS (SELECT 1 FROM crm_leads sl WHERE sl.id = r.lead_id "
            "AND sl.organization_id = r.organization_id AND sl."
        )
        clauses.append(f"r.{term}" if half.kind is _LEAD else (
            f"({of_lead}{term}) OR (r.{term} AND NOT {of_lead}"
            "lead_source IS NOT NULL AND trim(sl.lead_source) <> '')))"
        ))
    return " AND ".join(clauses), bound


def _half_ctes(half: _Half, records: str, *, base: int, mine: str, extra: str = "") -> list[str]:
    """The CTEs of one half. The last one, ``<kind>_now``, is one row for each
    record: how far it came, and where it is now.

    *records* is the FROM and the WHERE of the records ``r``. *mine* says
    whether a record is of this pipeline, and *base* is the step of a record
    that has no stage of this funnel."""
    k, kind = half.kind.word, half.kind
    return [
        # What each stage of the organization means here.
        f"{k}_map AS (SELECT * FROM unnest(CAST(:{k}_ids AS uuid[]), "
        f"CAST(:{k}_names AS text[]), CAST(:{k}_types AS text[]), "
        f"CAST(:{k}_steps AS int[]), CAST(:{k}_exact AS boolean[]), "
        f"CAST(:{k}_guess AS int[])) AS m(id, name, type, step, exact, guess))",

        f"{k}_rec AS (SELECT r.id, r.status_id, r.{kind.name} AS name, r.owner_email, "
        f"r.lost_reason_id, r.created_at, r.last_activity_at, {mine} AS mine{extra}, "
        "(COALESCE(r.ext_source, '') <> '' OR COALESCE(r.zoho_id, '') <> '' "
        "OR r.source = 'import') AS imported, "
        "(r.source IS NOT DISTINCT FROM 'import') AS of_a_file "
        f"FROM {records})",

        # One row for each log row of these records. An id decides its stage,
        # and a name decides when the id names no stage.
        # `starts`: its `from` counts. `broken`: the first row here, with a
        # `from` that is a step here and that does not count (module docstring).
        f"{k}_log AS (SELECT g.*, g.here AND NOT g.starts AND NOT g.filled "
        "AND g.from_step > 0 AND row_number() OVER (PARTITION BY g.entity_id, "
        "g.here, g.filled ORDER BY g.nth) = 1 AS broken FROM ("
        "SELECT h.*, NOT h.filled AND h.nth = 1 AND NOT bool_or("
        "h.filled AND NOT h.here) OVER (PARTITION BY h.entity_id) AS starts FROM ("
        "SELECT c.entity_id, c.event, c.origin, c.changed_at, "
        "c.origin IS NOT DISTINCT FROM 'backfill_current' AS filled, "
        # The entry row that a file import writes here: it holds the import day.
        "r.of_a_file AND c.event = 'entered' AND c.origin IS NOT DISTINCT FROM 'live' "
        "AS file_day, "
        f"COALESCE(r.mine AND {half.counts()}, false) AS here, "
        f"COALESCE(ti.step, tn.step, {_STRAY}) AS to_step, "
        "COALESCE(ti.exact, tn.exact, false) AS to_exact, "
        "COALESCE(ti.name, tn.name, c.to_status) AS to_name, "
        "COALESCE(ti.id, tn.id) AS to_id, COALESCE(fi.id, fn.id) AS from_id, "
        "CASE WHEN c.from_status IS NOT NULL OR c.from_status_id IS NOT NULL "
        f"THEN COALESCE(fi.step, fn.step, {_STRAY}) END AS from_step, "
        "COALESCE(fi.name, fn.name, c.from_status) AS from_name, "
        "row_number() OVER (PARTITION BY c.entity_id, "
        "(c.origin IS NOT DISTINCT FROM 'backfill_current') "
        "ORDER BY c.changed_at, (c.event <> 'entered'), c.id) AS nth "
        f"FROM crm_status_changes c JOIN {k}_rec r ON r.id = c.entity_id "
        f"LEFT JOIN {k}_map ti ON ti.id = c.to_status_id "
        f"LEFT JOIN {k}_map tn ON ti.id IS NULL AND tn.name = c.to_status "
        f"LEFT JOIN {k}_map fi ON fi.id = c.from_status_id "
        f"LEFT JOIN {k}_map fn ON fi.id IS NULL AND fn.name = c.from_status "
        "WHERE c.organization_id = CAST(:org AS uuid) "
        f"AND c.entity_type = '{k}') h) g)",

        f"{k}_sum AS (SELECT g.entity_id, "
        "max(g.changed_at) FILTER (WHERE NOT g.filled) AS last_row, "
        "min(g.changed_at) FILTER (WHERE g.event = 'entered' AND NOT g.file_day) "
        "AS entered_row, "
        "COALESCE(bool_or(g.here AND NOT g.filled) AND NOT bool_or(g.broken), false) "
        "AS known, max(GREATEST(g.to_step, CASE WHEN g.starts THEN g.from_step END)) "
        f"FILTER (WHERE g.here) AS top FROM {k}_log g GROUP BY g.entity_id)",

        f"{k}_now AS (SELECT r.*, m.name AS stage, m.type = 'lost' AS lost, "
        "COALESCE(s.entered_row, CASE WHEN NOT r.imported THEN r.created_at END) "
        "AS entered_at, "
        f"GREATEST({base}, CASE WHEN r.mine THEN GREATEST(m.step, s.top, "
        "CASE WHEN NOT COALESCE(s.known, false) THEN m.guess END) END) AS furthest, "
        "(r.mine AND NOT COALESCE(s.known, false)) AS estimated, "
        "GREATEST(s.last_row, r.last_activity_at, "
        "CASE WHEN NOT r.imported THEN r.created_at END) AS life_at "
        f"FROM {k}_rec r JOIN {k}_map m ON m.id = r.status_id "
        f"LEFT JOIN {k}_sum s ON s.entity_id = r.id)",
    ]


#: One row for each record of a funnel over one pipeline.
_PERSON_SQL = (
    "person AS (SELECT n.id, n.name, n.owner_email, n.entered_at, n.furthest, "
    "n.estimated, n.lost, n.lost_reason_id, n.life_at, n.stage, "
    "COALESCE(n.life_at, n.created_at) AS idle_from, CAST(NULL AS uuid) AS deal_id, "
    "CAST(NULL AS text) AS deal_name, false AS elsewhere FROM {k}_now n)"
)

#: One row for each lead of a chain, with the deal that counts for it: the one
#: that went furthest. Of two equal ones: the one in this pipeline, then the
#: one that is not lost, then the recorded one, then the newest.
_CHAIN_SQL = (
    "best AS (SELECT DISTINCT ON (d.lead_id) d.* FROM deal_now d "
    "ORDER BY d.lead_id, d.furthest DESC, d.mine DESC, d.lost, d.estimated, "
    "d.created_at DESC, d.id)",
    "person AS (SELECT l.id, l.name, l.owner_email, l.entered_at, "
    "CASE WHEN d.id IS NULL THEN l.furthest ELSE d.furthest END AS furthest, "
    "(l.estimated OR COALESCE(d.estimated, false)) AS estimated, "
    "CASE WHEN d.id IS NULL THEN l.lost ELSE d.lost END AS lost, "
    "CASE WHEN d.id IS NULL THEN l.lost_reason_id ELSE d.lost_reason_id END "
    "AS lost_reason_id, GREATEST(l.life_at, d.life_at) AS life_at, "
    "CASE WHEN d.id IS NULL THEN l.stage ELSE d.stage END AS stage, "
    "COALESCE(GREATEST(l.life_at, d.life_at), GREATEST(l.created_at, d.created_at)) "
    "AS idle_from, d.id AS deal_id, d.name AS deal_name, "
    "COALESCE(NOT d.mine, false) AS elsewhere "
    "FROM lead_now l LEFT JOIN best d ON d.lead_id = l.id)",
)


@dataclass(frozen=True)
class _Cohort:
    """The records of one question. Both routes read ``sql`` with ``binds``, so
    a list holds the records that its count counted."""

    sql: str
    binds: dict[str, Any]
    #: The window, over ``person p``.
    window: str
    #: ``recorded_only``, over ``person p``.
    recorded: str
    #: The stored sources of the question, or None when it names none.
    sources: list[str] | None
    #: CRX 7b: the day of the first move of a Mirror org, else None.
    moves_from: str | None = None


async def _cohort(
    db: Any, funnel: _Funnel, ask: FunnelAsk, user: Any, zone: str,
) -> _Cohort:
    where, bound = await _filters(db, funnel, ask, user)
    first = funnel.halves[0]
    ctes = _half_ctes(
        first, f"{first.kind.records} r WHERE {where}", base=0, mine="true")
    if len(funnel.halves) == 1:
        ctes.append(_PERSON_SQL.format(k=first.kind.word))
    else:
        deal = funnel.halves[1]
        ctes += _half_ctes(
            deal,
            "crm_deals r JOIN lead_rec l ON l.id = r.lead_id "
            "WHERE r.organization_id = CAST(:org AS uuid)",
            base=funnel.deal_step, mine=f"COALESCE({deal.holds()}, false)",
            extra=", r.lead_id",
        )
        ctes += _CHAIN_SQL
    terms = []
    since, until = ask.window()
    if since:
        terms.append(f"p.entered_at >= {day_start('CAST(:date_from AS date)')}")
        bound["date_from"] = since
    if until:
        terms.append(f"p.entered_at < {day_start('CAST(:date_to AS date) + 1')}")
        bound["date_to"] = until
    if terms:
        bound[ZONE_PARAM] = zone
    window = " AND ".join(terms) or "true"
    recorded = "NOT p.estimated" if ask.recorded_only else "true"
    ctes.append(f"cohort AS (SELECT p.* FROM person p WHERE {window} AND {recorded})")
    bound["org"] = current_tenant()
    for half, places in zip(funnel.halves, funnel.places, strict=True):
        k = half.kind.word
        bound |= half.binds()
        bound |= {
            f"{k}_ids": [p.id for p in places], f"{k}_names": [p.name for p in places],
            f"{k}_types": [p.type for p in places], f"{k}_steps": [p.step for p in places],
            f"{k}_exact": [p.exact for p in places], f"{k}_guess": [p.guess for p in places],
        }
    return _Cohort("WITH " + ", ".join(ctes), bound, window, recorded,
                   bound.get("sources"))


# ── The one read of the answer ──────────────────────────────────────────────


def _times_sql(funnel: _Funnel) -> str:
    """When a record came to a step, for each step that its log dates (rule 6).
    A row of the backfill dates the entry, and never a stage. The day of a file
    import dates neither."""
    seen = (
        "SELECT {who} AS record, g.to_step AS step, min(g.changed_at) AS at "
        "FROM {log} g{join} WHERE g.here AND g.to_exact "
        "AND NOT g.filled AND NOT g.file_day GROUP BY 1, 2"
    )
    first = funnel.halves[0].kind.word
    parts = [
        "SELECT id AS record, 0 AS step, entered_at AS at FROM cohort "
        "WHERE entered_at IS NOT NULL",
        seen.format(who="g.entity_id", log=f"{first}_log", join=""),
    ]
    if len(funnel.halves) > 1:
        parts += [
            f"SELECT b.lead_id, {funnel.deal_step}, b.entered_at FROM best b "
            "WHERE b.entered_at IS NOT NULL",
            seen.format(who="b.lead_id", log="deal_log",
                        join=" JOIN best b ON b.id = g.entity_id"),
        ]
    return " UNION ALL ".join(parts)


def _strays_sql(funnel: _Funnel) -> str:
    """Each record with a log name that is no stage of this funnel."""
    parts = []
    for index, half in enumerate(funnel.halves):
        log = f"{half.kind.word}_log g"
        who = "g.entity_id"
        if index:
            log, who = f"{log} JOIN best b ON b.id = g.entity_id", "b.lead_id"
        parts += [
            f"SELECT {who} AS record, g.to_name AS stage FROM {log} "
            f"WHERE g.here AND g.to_step = {_STRAY}",
            f"SELECT {who}, g.from_name FROM {log} "
            f"WHERE g.here AND g.starts AND g.from_step = {_STRAY}",
        ]
    return " UNION ALL ".join(parts)


#: One statement for the whole answer, a tag on each row.
_ANSWER_SQL = """{cohort},
times AS ({times}),
passes AS (
  SELECT b.step, EXTRACT(EPOCH FROM b.at - a.at) AS seconds
  FROM times a JOIN times b ON b.record = a.record AND b.step = a.step + 1
  JOIN cohort c ON c.id = b.record AND NOT c.estimated
  WHERE b.at >= a.at
),
strays AS (SELECT s.record, s.stage FROM ({strays}) s JOIN cohort c ON c.id = s.record)
SELECT 'stop' AS what, c.furthest AS step, c.lost AS lost, lr.label AS label,
  count(*) AS n, count(*) FILTER (WHERE c.estimated) AS estimated,
  count(*) FILTER (WHERE NOT c.lost AND c.idle_from < CAST(:idle_before AS timestamptz))
    AS idle, CAST(NULL AS float8) AS seconds
FROM cohort c LEFT JOIN crm_lost_reasons lr
  ON lr.id = c.lost_reason_id AND lr.organization_id = CAST(:org AS uuid) AND c.lost
GROUP BY 1, 2, 3, 4
UNION ALL
SELECT 'pass', step, NULL, NULL, count(*), NULL, NULL,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY seconds) FROM passes GROUP BY step
UNION ALL
SELECT 'stray', NULL, NULL, stage, count(DISTINCT record), NULL, NULL, NULL
FROM strays GROUP BY stage
UNION ALL
SELECT 'strays', NULL, NULL, NULL, count(DISTINCT record), NULL, NULL, NULL FROM strays
UNION ALL
SELECT 'undated', NULL, NULL, NULL, count(*), NULL, NULL, NULL
FROM person p WHERE p.entered_at IS NULL AND {recorded}
UNION ALL
SELECT 'left_out', NULL, NULL, NULL, count(*), NULL, NULL, NULL
FROM person p WHERE {window} AND NOT ({recorded})
UNION ALL
SELECT 'elsewhere', NULL, NULL, NULL, count(*), NULL, NULL, NULL
FROM cohort c WHERE c.elsewhere
"""

#: The records of one drop. The open ones first, the longest idle first.
_DROPPED_SQL = """{cohort},
stopped AS (
  SELECT c.*, lr.label AS reason,
    row_number() OVER (ORDER BY c.lost, c.idle_from, c.id) AS nth
  FROM cohort c LEFT JOIN crm_lost_reasons lr
    ON lr.id = c.lost_reason_id AND lr.organization_id = CAST(:org AS uuid) AND c.lost
  WHERE c.furthest = CAST(:step AS int)
)
SELECT t.total, s.id, s.name, s.owner_email, s.stage, s.lost, s.reason, s.estimated,
  s.entered_at, s.deal_id, s.deal_name,
  NOT s.lost AND s.idle_from < CAST(:idle_before AS timestamptz) AS idle,
  CASE WHEN s.life_at IS NOT NULL THEN GREATEST(0, FLOOR(
    EXTRACT(EPOCH FROM CAST(:now AS timestamptz) - s.life_at) / 86400)) END AS idle_days
FROM (SELECT count(*) AS total FROM stopped) t
LEFT JOIN stopped s ON s.nth > CAST(:skip AS bigint)
  AND s.nth <= CAST(:skip AS bigint) + CAST(:size AS bigint)
ORDER BY s.nth
"""


#: For the statement of this transaction only. Postgres has no statistics for a
#: CTE. Soon after an import it has none for the tables too. Then it takes each
#: CTE for one row and it joins two of them row by row. A call over 100,000 rows
#: of the log then took 49 s, and not 0.4 s. A hash join has no such case.
#: And no JIT: where only such a join can do, its price is now a fine of 1e10,
#: and Postgres then compiles the whole statement for a few rows.
_NO_ROW_BY_ROW = (
    "SELECT set_config('enable_nestloop', 'off', true), set_config('jit', 'off', true)"
)


def _share(part: int, whole: int) -> float | None:
    """A percent, or None when there is nothing to take a part of."""
    return round(100.0 * part / whole, 1) if whole else None


def _drop(stops: list[Any]) -> FunnelDrop:
    """The drop of one step, from its ``stop`` rows."""
    lost = [r for r in stops if r.lost]
    reasons = [
        FunnelReason(label=r.label or UNATTRIBUTED_LOST, records=int(r.n),
                     attributed=r.label is not None)
        for r in lost
    ]
    reasons.sort(key=lambda r: (-r.records, not r.attributed, r.label))
    total, gone = sum(int(r.n) for r in stops), sum(r.records for r in reasons)
    return FunnelDrop(
        records=total, lost=gone, open=total - gone,
        idle=sum(int(r.idle) for r in stops),
        estimated=sum(int(r.estimated) for r in stops),
        reasons=reasons,
    )


def _steps_out(funnel: _Funnel, rows: list[Any]) -> list[FunnelStepOut]:
    stops = [r for r in rows if r.what == "stop"]
    passes = {int(r.step): r for r in rows if r.what == "pass"}
    reached = [sum(int(r.n) for r in stops if r.step >= k) for k in range(len(funnel.steps))]
    out = []
    for k, step in enumerate(funnel.steps):
        timed = passes.get(k)
        samples = int(timed.n) if timed is not None else 0
        out.append(FunnelStepOut(
            key=step.key, kind=step.kind, label=step.label, half=step.half,
            stage_id=step.stage_id,
            reached=reached[k],
            estimated=sum(int(r.estimated) for r in stops if r.step >= k),
            percent_of_previous=_share(reached[k], reached[k - 1]) if k else None,
            percent_of_start=_share(reached[k], reached[0]),
            median_days=(
                round(float(timed.seconds) / SECONDS_PER_DAY, 1)
                if timed is not None and samples >= MEDIAN_SAMPLES else None
            ),
            median_samples=samples,
            drop=_drop([r for r in stops if r.step == k]) if k < funnel.end else None,
        ))
    return out


async def _open(db: Any, ask: FunnelAsk, user: Any) -> tuple[_Funnel, _Cohort, str]:
    """The checks and the plan of both routes, and of ``flow.py``."""
    since = await refuse_unread_moves(
        db, "mirror_mode_funnel",
        "The funnel reads the stage moves that this CRM logs. Another system owns the "
        "stages here, so there is no move to read.",
    )
    funnel = await _funnel(db, ask)
    zone = await crm_zone(db, current_tenant())
    cohort = await _cohort(db, funnel, ask, user, zone)
    if since is not None:
        cohort = replace(cohort, moves_from=day_in(since, zone))
    await db.execute(text(_NO_ROW_BY_ROW))
    return funnel, cohort, zone


def day_in(at: datetime, zone: str) -> str:
    """The day of *at* in the CRM zone, ``YYYY-MM-DD`` (CRX 7b)."""
    try:
        clock: Any = ZoneInfo(zone)
    except (ValueError, ZoneInfoNotFoundError):
        clock = UTC
    return at.astimezone(clock).date().isoformat()


def _idle_before(at: datetime) -> datetime:
    return at - timedelta(days=IDLE_DAYS)


@router.get(
    "/reports/funnel/v2", response_model=FunnelReportV2,
    dependencies=[Depends(require_crm_funnel)],
)
async def funnel_v2(
    ask: FunnelAsk = Depends(),
    user: UserContext = Depends(get_current_user),
) -> FunnelReportV2:
    """How far the records of one pipeline came, and where they dropped off.

    The module docstring holds the rules. 404: the flag is off, or the pipeline
    is not one of this organization. 409: a Mirror CRM that may not read its
    moves (``core.refuse_unread_moves``). 422: an input that does not fit."""
    ask.check()
    async with _tenant_session() as db:
        funnel, cohort, zone = await _open(db, ask, user)
        rows = (await db.execute(
            text(_ANSWER_SQL.format(
                cohort=cohort.sql, times=_times_sql(funnel), strays=_strays_sql(funnel),
                window=cohort.window, recorded=cohort.recorded,
            )),
            {**cohort.binds, "idle_before": _idle_before(now())},
        )).fetchall()
    totals = {r.what: int(r.n) for r in rows if r.what not in ("stop", "pass", "stray")}
    steps = _steps_out(funnel, list(rows))
    since, until = ask.window()
    strays = [
        FunnelStray(name=r.label or "", records=int(r.n)) for r in rows if r.what == "stray"
    ]
    return FunnelReportV2(
        pipeline=funnel.halves[0].wire(),
        feeds=funnel.halves[1].wire() if len(funnel.halves) > 1 else None,
        date_from=since.isoformat() if since else None,
        date_to=until.isoformat() if until else None,
        zone=zone,
        source_values=cohort.sources,
        recorded_only=ask.recorded_only,
        entered=steps[0].reached,
        won=steps[-1].reached,
        estimated=steps[0].estimated,
        estimates_left_out=totals["left_out"],
        undated=totals["undated"],
        deals_elsewhere=totals["elsewhere"],
        unmatched=FunnelUnmatched(
            records=totals["strays"],
            stages=sorted(strays, key=lambda s: (-s.records, s.name)),
        ),
        steps=steps,
        moves_from=cohort.moves_from,
    )


@router.get(
    "/reports/funnel/v2/dropped", response_model=FunnelDropped,
    dependencies=[Depends(require_crm_funnel)],
)
async def funnel_v2_dropped(
    ask: FunnelAsk = Depends(),
    step: str = Query(description="The key of a step of the funnel."),
    page: int = Query(1, ge=1, le=1_000_000),
    page_size: int = Query(PAGE_SIZE, ge=1, le=PAGE_MAX),
    user: UserContext = Depends(get_current_user),
) -> FunnelDropped:
    """The records that stopped at one step, 50 a page, or *page_size*.

    It reads the cohort of :func:`funnel_v2` with the same inputs, so ``total``
    is the ``drop.records`` of the step. 404: no such step. 422: the last step,
    where nothing drops off."""
    ask.check()
    async with _tenant_session() as db:
        funnel, cohort, _zone = await _open(db, ask, user)
        at = next((i for i, s in enumerate(funnel.steps) if s.key == step.strip()), None)
        if at is None:
            raise HTTPException(
                status_code=404,
                detail="That step is not in this funnel. Pick one of its steps.",
            )
        if at == funnel.end:
            raise HTTPException(
                status_code=422, detail="Nothing drops off at the last step.")
        moment = now()
        found = (await db.execute(
            text(_DROPPED_SQL.format(cohort=cohort.sql)),
            {**cohort.binds, "step": at, "skip": (page - 1) * page_size, "size": page_size,
             "idle_before": _idle_before(moment), "now": moment},
        )).fetchall()
    kind = funnel.halves[0].kind.word
    return FunnelDropped(
        step=funnel.steps[at].key, label=funnel.steps[at].label,
        total=int(found[0].total) if found else 0, page=page, page_size=page_size,
        rows=[
            FunnelRecord(
                id=str(r.id), kind=kind, name=r.name or "", owner_email=r.owner_email,
                stage=r.stage, state="lost" if r.lost else "open",
                lost_reason=(r.reason or UNATTRIBUTED_LOST) if r.lost else None,
                idle_days=int(r.idle_days) if r.idle_days is not None else None,
                idle=bool(r.idle), estimated=bool(r.estimated),
                entered_at=wire(r.entered_at),
                deal_id=str(r.deal_id) if r.deal_id else None, deal_name=r.deal_name,
            )
            for r in found if r.id is not None
        ],
    )
