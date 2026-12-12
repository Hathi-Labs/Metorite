"""CRM · the journey of one record (CRX rung 5a, task 6105).

Spec: ``project-docs/specs/crm_complete.md`` §7a, "5a. The journey strip".

    GET /crm/leads/{id}/journey    the stages of a lead, and of its deal
    GET /crm/deals/{id}/journey    the stages of a deal, after those of its lead

**Read only, and dark.** The CRM router runs the kill switch (404),
``feature:crm`` (403) and the access rule (403), as for the record itself. Then
``flags.require_journey_strip`` gives 404 to an org off
``CRM_JOURNEY_STRIP_ORGS``. A Mirror organization gets 409, unless it may read
its moves (CRX 7b, ``core.refuse_unread_moves``). Then a move that the sync saw
is an estimate (``pipeline.ESTIMATED_ORIGINS``). A record that this organization
does not hold is a 404.

``pipeline.stage_log`` reads the log, because ``pipeline.py`` owns
``crm_status_changes``. Nothing here writes.

The rules
=========

They follow ``funnel.py``. Each one has a test in
``tests/unit/test_crm_journey_strip_r8.py``.

1. **Two halves.** A deal shows the stages of its lead (``crm_deals.lead_id``),
   then "Became a deal", then its own stages. A lead shows its stages, and those
   of the deal that it became (``converted_deal_id``). So both records show one
   journey. The stages of a lead stop at the conversion. ``core.OPEN_LEAD_SQL``
   says when a converted lead is open again: the deal of a lead made here was
   deleted. Then "Became a deal" keeps its place, the lead goes on after it, and
   its last stage is ``now``. An imported lead with no deal stays converted.
2. **One item for each visit.** A record that goes back to a stage visits it
   twice. Each visit has its start and its ``seconds``.
3. **The name of a stage.** The id decides. The name decides for a row with no
   id, and for an id that names no stage. A stage that is deleted keeps the name
   of the log, and ``gone`` is true.
4. **How sure a time is.** ``basis`` has three values:

   * ``recorded``: the log, or the birth of a record made here, dates both ends.
     The times of the Zoho history (``origin = 'zoho_history'``) are recorded.
   * ``estimated``: the start is the day that the record came in, and no move was
     recorded since. A row of the backfill (``origin = 'backfill_current'``)
     gives a date and no history, so its time is an estimate too.
   * ``unknown``: no date gives it. An imported record with no entry row has no
     start, because the import day is never a date. Nor has a file import: its
     entry row holds that day. A change of stage with no row
     in the log has none either, and no start is known for a record with more rows
     than ``pipeline.STAGE_LOG_MOST``. ``seconds`` is then null.

   Each item that is not ``recorded`` has a ``note``, in words for a person. The
   screen and the chat show the same words.
5. **The end.** A deal in a Won stage is won. A lead or a deal in a Lost stage is
   lost, with its reason. Each other record is ``now``, and its time still runs.
   A lead in a Won stage that is no deal yet is ``now`` too.
6. **The usual time** (CRX 5b, task 6112). For an org on ``CRM_STAGE_TIME_ORGS``,
   the item that is ``now`` holds the median of the recorded stays in that stage
   and pipeline (``stage_time.py``), and the warning days that it passed. Only
   a ``recorded`` time passes a limit: an estimate cannot say it. Fence: ``test_crm_stage_time_r8.py``.

7. **The first touch** (rung 5d). ``first_touch`` says where the lead came from,
   or the deal that a form made, in the words of ``touch.py``. It shows for an
   org on ``CRM_TOUCH_ORGS`` only. It is no stage, so it has no time.

Fences: ``tests/unit/test_crm_journey_strip_r8.py`` (R8).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends
from gateway.routes.crm.core import (
    DEALS,
    EVENT_ENTERED,
    LEADS,
    Entity,
    _tenant_session,
    current_tenant,
    load_row,
    now,
    read_statuses,
    refuse_unread_moves,
    require_row,
    router,
    wire,
)
from gateway.routes.crm.flags import require_journey_strip, stage_time_allowed
from gateway.routes.crm.pipeline import (
    ENTITY_TYPES,
    ESTIMATED_ORIGINS,
    ORIGIN_BACKFILL,
    ORIGIN_LIVE,
    STAGE_LOG_MOST,
    stage_log,
)
from gateway.routes.crm.touch import first_of
from pydantic import BaseModel, Field

RECORDED, ESTIMATED, UNKNOWN = "recorded", "estimated", "unknown"

NOTE_ESTIMATE = (
    "An estimate. It counts from the day this record came in."
)
NOTE_IMPORT = (
    "Time not known. This record was imported, and the import does not say when "
    "it came to this stage."
)
NOTE_GAP = "Time not known. A change of stage was not recorded."
NOTE_SYNC = "An estimate. The sync with Zoho saw the change at about this time."
NOTE_CUT = f"Only the last {STAGE_LOG_MOST} changes of stage show."
NOTE_DEAL_GONE = "The deal was deleted, so this lead is open again."
NOTE_DEAL_ELSEWHERE = "The deal is not in this CRM."
NOTE_NO_DAY = "The day of the change to a deal is not known."

#: A convert writes the deal, the stamp and the stage of the lead one after the
#: other. Rows this close are one act.
_ONE_ACT = timedelta(seconds=60)


# ── The answer ──────────────────────────────────────────────────────────────


class JourneyRecord(BaseModel):
    """A lead or a deal of the journey."""

    id: str
    name: str


class JourneyUsual(BaseModel):
    """How long records stay in a stage, from the stays that ended (CRX 5b)."""

    median_days: float
    #: The recorded stays that the median is over. Show it with the median.
    samples: int


class JourneyItem(BaseModel):
    """One visit to a stage, or the moment that the lead became a deal."""

    #: ``stage`` or ``converted``.
    kind: str
    #: ``lead`` or ``deal``: which half it is in.
    half: str
    #: The name of the stage. On ``converted``: the Won stage of the lead, or null.
    stage: str | None
    #: The stage is no longer in the CRM.
    gone: bool = False
    #: When the visit started, or null when no date gives it.
    at: str | None
    #: How long it lasted. For ``now``: so far. Null: see ``note``, or the end.
    seconds: int | None = None
    #: ``recorded``, ``estimated`` or ``unknown`` (rule 4).
    basis: str = RECORDED
    #: Why ``basis`` is not ``recorded``, in words for a person. Else null.
    note: str | None = None
    #: The record is here, and the time still runs.
    now: bool = False
    #: ``won`` or ``lost`` on the last item, else null.
    outcome: str | None = None
    #: The reason of a lost record, or null.
    lost_reason: str | None = None
    #: The record was won or lost before this visit.
    reopened: bool = False
    #: CRX 5b: on the ``now`` item of an org on ``CRM_STAGE_TIME_ORGS``, when the
    #: stage has enough recorded stays. Else it is left out.
    usual: JourneyUsual | None = Field(default=None, exclude_if=lambda v: v is None)
    #: CRX 5b: the warning days of the stage, when this deal is past them. Else
    #: it is left out.
    past_limit_days: int | None = Field(default=None, exclude_if=lambda v: v is None)


class JourneyTouch(BaseModel):
    """The first touch of the journey (``touch.py``). It is outside text."""

    #: The touch in plain words, such as "Contact us form, google-ads".
    words: str
    #: When it was, or null.
    at: str | None


class Journey(BaseModel):
    """``GET /crm/leads/{id}/journey`` and ``GET /crm/deals/{id}/journey``."""

    #: The lead of the journey, or null for a deal that came from no lead.
    lead: JourneyRecord | None
    #: The deal of the journey, or null for a lead that is no deal.
    deal: JourneyRecord | None
    #: In order, the oldest first.
    items: list[JourneyItem]
    #: Where the lead, or the deal of a form, came from (rung 5d). An org off
    #: ``CRM_TOUCH_ORGS`` and a record with no touch leave it OUT.
    first_touch: JourneyTouch | None = Field(
        default=None, exclude_if=lambda value: value is None,
    )


# ── The stages that one record visited ──────────────────────────────────────


@dataclass(frozen=True)
class _Stage:
    #: The id of a stage of now, or None for one that is gone.
    id: str | None
    name: str
    kind: str


@dataclass
class _Visit:
    stage: _Stage
    at: datetime | None
    basis: str
    note: str | None = None
    reopened: bool = False


class _Stages:
    """The stages of one kind of record, by id and by name (rule 3)."""

    def __init__(self, rows: list[Any], half: str) -> None:
        found = [_Stage(str(r.id), str(r.name), str(r.type)) for r in rows]
        self.half = half
        self.by_id = {s.id: s for s in found}
        self.by_name = {s.name: s for s in found}

    def find(self, id_: Any, name: Any, kind: Any = None) -> _Stage | None:
        if not id_ and not name:
            return None
        known = self.by_id.get(str(id_)) if id_ else None
        known = known or self.by_name.get(str(name))
        if known is None:
            return _Stage(None, str(name or "A deleted stage"), str(kind or ""))
        # The type that the stage had when the record came in. It can change.
        return _Stage(known.id, known.name, str(kind)) if kind else known

    def outcome(self, kind: str) -> str | None:
        """``won`` or ``lost`` for a stage that ends this record (rule 5)."""
        return kind if kind == "lost" or (kind == "won" and self.half == "deal") else None


def _same(a: _Stage, b: _Stage) -> bool:
    return a.id == b.id if a.id and b.id else a.name == b.name


def _born(record: Any, entry: Any) -> datetime | None:
    """When the record came in, or None. The day of an import is no such day. The
    ``entered`` row of a file import holds that day. One from Zoho does not."""
    if getattr(record, "source", None) == "import" and (
            entry is None or entry.origin == ORIGIN_LIVE):
        return None
    if entry is not None:
        return entry.changed_at
    if getattr(record, "ext_source", None) or getattr(record, "zoho_id", None):
        return None
    return record.created_at


def _visits(record: Any, rows: list[Any], stages: _Stages,
            cut: bool = False) -> list[_Visit]:
    """Each stage that the record visited, the oldest first. *cut*: the log holds
    older rows than *rows*. Pure."""
    entry = next((r for r in rows if r.event == EVENT_ENTERED), None)
    moves = [r for r in rows if r.event != EVENT_ENTERED]
    filled = entry is not None and entry.origin == ORIGIN_BACKFILL
    born = None if cut else _born(record, entry)
    here = stages.find(record.status_id, None)
    # The stage of a backfill row is the one of the day of the backfill. So it
    # is not the first stage of a record that has moves.
    if entry is not None and not filled:
        first, basis = stages.find(entry.to_status_id, entry.to_status, entry.to_kind), RECORDED
    elif moves:
        first = stages.find(moves[0].from_status_id, moves[0].from_status)
        basis = ESTIMATED if filled else RECORDED
    else:
        first, basis = here, ESTIMATED
    out: list[_Visit] = []
    if first is not None:
        out.append(_Visit(first, born, basis, NOTE_ESTIMATE if basis == ESTIMATED else None)
                   if born is not None
                   else _Visit(first, None, UNKNOWN, NOTE_CUT if cut else NOTE_IMPORT))

    def come(stage: _Stage, at: datetime | None, basis: str = RECORDED) -> None:
        back = bool(out) and stages.outcome(out[-1].stage.kind) is not None
        out.append(_Visit(
            stage, at, basis if at else UNKNOWN,
            NOTE_GAP if not at else NOTE_SYNC if basis == ESTIMATED else None,
            reopened=back and stages.outcome(stage.kind) is None,
        ))

    for move in moves:
        left = stages.find(move.from_status_id, move.from_status)
        if left is not None and out and not _same(out[-1].stage, left):
            come(left, None)
        to = stages.find(move.to_status_id, move.to_status, move.to_kind)
        if to is not None:
            come(to, move.changed_at,
                 ESTIMATED if getattr(move, "origin", None) in ESTIMATED_ORIGINS else RECORDED)
    if here is not None:
        if not out or not _same(out[-1].stage, here):
            come(here, None)
        # What a stage means is its type of now, for the record that is in it.
        out[-1].stage = here
    return out


def _item(visit: _Visit, half: str, until: datetime | None) -> JourneyItem:
    """One visit that ended at *until*. None: no date gives the end."""
    item = JourneyItem(
        kind="stage", half=half, stage=visit.stage.name, gone=visit.stage.id is None,
        at=wire(visit.at), basis=visit.basis, note=visit.note, reopened=visit.reopened,
    )
    if visit.at is not None and until is not None and until >= visit.at:
        item.seconds = int((until - visit.at).total_seconds())
    elif visit.at is not None:
        item.basis, item.note = UNKNOWN, NOTE_GAP
    return item


def _half(visits: list[_Visit], stages: _Stages, *, until: datetime | None,
          passed: bool, reason: str | None) -> list[JourneyItem]:
    """The items of one half. *passed* is true when the record went on into the
    other half at *until*. Else its last item is now, or the end."""
    out = []
    for index, visit in enumerate(visits):
        if index + 1 < len(visits):
            out.append(_item(visit, stages.half, visits[index + 1].at))
            continue
        item = _item(visit, stages.half, until)
        outcome = None if passed else stages.outcome(visit.stage.kind)
        if outcome:
            # The end has no length, so only its day can be missing.
            item.seconds, item.outcome = None, outcome
            item.basis, item.note = visit.basis, visit.note
            item.lost_reason = reason if outcome == "lost" else None
        item.now = not passed and outcome is None
        out.append(item)
    return out


# ── The read ────────────────────────────────────────────────────────────────


async def _usual(db: Any, item: JourneyItem, entity: Entity, record: Any) -> None:
    """Rule 6: the usual time of the stage that *record* is in."""
    from gateway.routes.crm import stage_time

    found = await stage_time.here(db, entity, record)
    if found.time is not None and found.time.p50 is not None:
        item.usual = JourneyUsual(
            median_days=round(found.time.p50 / 86_400, 1), samples=found.time.samples)
    if found.limit_days and item.basis == RECORDED and item.seconds is not None \
            and item.seconds > found.limit_days * 86_400:
        item.past_limit_days = found.limit_days


async def _walked(db: Any, entity: Entity, record: Any) -> tuple[list[_Visit], _Stages]:
    stages = _Stages(await read_statuses(db, entity.status_table or ""),
                     ENTITY_TYPES[entity.slug])
    rows, cut = await stage_log(db, entity, str(record.id))
    return _visits(record, rows, stages, cut), stages


async def _reason(db: Any, record: Any) -> str | None:
    if not getattr(record, "lost_reason_id", None):
        return None
    row = await load_row(db, "crm_lost_reasons", str(record.lost_reason_id))
    return str(row.label) if row is not None else None


async def _deal_of(db: Any, lead: Any) -> Any:
    found = getattr(lead, "converted_deal_id", None)
    return await load_row(db, DEALS.table, str(found)) if found else None


def _open_again(lead: Any, deal: Any) -> bool:
    """A converted lead that is open now, by the rule of ``core.OPEN_LEAD_SQL``:
    it was made here, and the deal that it became was deleted."""
    return (deal is None and not getattr(lead, "converted_deal_id", None)
            and not getattr(lead, "ext_source", None))


def _turn(visits: list[_Visit], at: datetime | None) -> tuple[list[_Visit], list[_Visit]]:
    """The visits up to a conversion at *at*, and the ones after it."""
    if at is None:
        return visits, []
    for index, visit in enumerate(visits):
        if visit.at is not None and visit.at > at + _ONE_ACT:
            return visits[:index], visits[index:]
    return visits, []


async def journey_of(db: Any, entity: Entity, record_id: str) -> Journey:
    """The journey of one lead or one deal. 404 for a record that is not here."""
    record = await require_row(db, entity.table, record_id, entity.label)
    if entity.slug == LEADS.slug:
        lead, deal = record, await _deal_of(db, record)
    else:
        deal = record
        from_lead = getattr(record, "lead_id", None)
        lead = await load_row(db, LEADS.table, str(from_lead)) if from_lead else None
    moment = now()
    items: list[JourneyItem] = []

    deal_visits: list[_Visit] = []
    deal_stages: _Stages | None = None
    if deal is not None:
        deal_visits, deal_stages = await _walked(db, DEALS, deal)

    if lead is not None:
        visits, stages = await _walked(db, LEADS, lead)
        converted = deal is not None or getattr(lead, "converted_at", None) is not None
        if not converted:
            items += _half(visits, stages, until=moment, passed=False,
                           reason=await _reason(db, lead))
        else:
            at = lead.converted_at
            if deal is not None and str(lead.converted_deal_id or "") != str(deal.id):
                # The lead became another deal, or no convert made this one.
                at = deal_visits[0].at if deal_visits else None
            visits, after = _turn(visits, at)
            stays = visits[-1] if visits else None
            won = None
            if len(visits) > 1 and visits[-1].stage.kind == "won" and (
                    visits[-1].at is None or at is None or at - visits[-1].at <= _ONE_ACT):
                # The convert itself moves the lead there, so it is one act.
                won = visits.pop().stage.name
            items += _half(visits, stages, until=at, passed=True, reason=None)
            again = _open_again(lead, deal)
            note = NOTE_NO_DAY if at is None else None
            if deal is None:
                note = NOTE_DEAL_GONE if again else NOTE_DEAL_ELSEWHERE
            items.append(JourneyItem(
                kind="converted", half="deal", stage=won, at=wire(at), note=note,
                basis=RECORDED if at else UNKNOWN,
            ))
            if again:
                # The lead goes on, in the stage that the conversion found it in.
                if stays is not None:
                    after.insert(0, _Visit(stays.stage, at, RECORDED))
                items += _half(after, stages, until=moment, passed=False,
                               reason=await _reason(db, lead))
    if deal is not None and deal_stages is not None:
        items += _half(deal_visits, deal_stages, until=moment, passed=False,
                       reason=await _reason(db, deal))
    if items and items[-1].now and stage_time_allowed(current_tenant()):
        # Only the record of the last half can be in a stage now.
        await _usual(db, items[-1], *((DEALS, deal) if deal is not None else (LEADS, lead)))
    touched = await first_of(db, current_tenant(), lead if lead is not None else deal)
    return Journey(
        lead=JourneyRecord(id=str(lead.id), name=lead.lead_name or "") if lead else None,
        deal=JourneyRecord(id=str(deal.id), name=deal.name or "") if deal else None,
        items=items,
        first_touch=JourneyTouch(words=touched[0], at=touched[1]) if touched else None,
    )


async def _read(entity: Entity, record_id: str) -> Journey:
    async with _tenant_session() as db:
        await refuse_unread_moves(
            db, "mirror_mode_journey",
            "The journey reads the stage moves that this CRM logs. Another system owns "
            "the stages here, so there is no move to read.",
        )
        return await journey_of(db, entity, record_id)


@router.get(
    "/leads/{record_id}/journey", response_model=Journey,
    dependencies=[Depends(require_journey_strip)],
)
async def lead_journey(
    record_id: str, user: UserContext = Depends(get_current_user),
) -> Journey:
    """The stages of one lead, and of the deal that it became."""
    return await _read(LEADS, record_id)


@router.get(
    "/deals/{record_id}/journey", response_model=Journey,
    dependencies=[Depends(require_journey_strip)],
)
async def deal_journey(
    record_id: str, user: UserContext = Depends(get_current_user),
) -> Journey:
    """The stages of one deal, after those of the lead that it came from."""
    return await _read(DEALS, record_id)
