"""CRM · the time in a stage, from recorded stays only (CRX rung 5b, task 6112).

Spec: ``project-docs/specs/crm_complete.md`` §7a, "5b. Time in stage".

It has no route. Two reads use it, so they give one number:

* ``GET /crm/aggregate/stage-dwell`` with ``entity`` or ``pipeline_id``
  (``aggregate.py``), for the Reports card and the chat.
* the journey of a record (``journey.py``), for the stage that it is in now.

Both are dark behind ``CRM_STAGE_TIME_ORGS`` (``flags.stage_time_allowed``).

A stay
======

A stay is one visit to a stage that **ended** with a move in the log.

1. **Both days are recorded.** A stay starts at the row before the move, or at
   the birth of a record that was made here. A move from the Zoho history, and
   the first day that it gives, count: Zoho recorded them (1b). An import day is
   never a start, so no ``entered`` row of a file import is one. Nor is a row of
   the backfill. The row before has to name the stage that the move leaves. If
   not, a change was not recorded.
2. **The stage.** The id decides. The name decides for a row with no id, or
   with an id that names no stage now.
3. **The pipeline.** It is the one that the row before names, else the one of the
   record now. A deal with none is in the default deal pipeline. A lead with
   none is in the default lead list, which ``pipeline_id=none`` names.
4. **Few stays give no median.** Under :data:`FEWEST` the median is null.

A record that is still in the stage gives no stay yet. So the median is of the
stays that ended. ⚠️ It is not the median of the funnel, which counts the days
from the step before.

Fence: ``tests/unit/test_crm_stage_time_r8.py`` (R8).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from acb_common.db import current_tenant
from gateway.routes.crm.core import (
    DEALS,
    EVENT_ENTERED,
    Entity,
    default_deal_pipeline_sql,
    default_pipeline_id,
    load_row,
)
from gateway.routes.crm.flags import stage_edit_allowed
from gateway.routes.crm.pipeline import ENTITY_TYPES, ORIGIN_LIVE, ORIGIN_ZOHO
from sqlalchemy import text

#: The ``detail.code`` of the 404 of an org off ``CRM_STAGE_TIME_ORGS``.
OFF = "stage_time_off"

#: The fewest stays that give a median. The funnel has the same number.
FEWEST = 5

#: ``pipeline_id=none``: the leads that are in no pipeline.
NO_PIPELINE = "none"

_MEMBERS = {"deals": "crm_pipeline_stages", "leads": "crm_lead_pipeline_stages"}


@dataclass(frozen=True)
class StageTime:
    """The stays in one stage that ended."""

    samples: int
    #: Seconds. None under :data:`FEWEST` stays.
    p50: float | None
    p90: float | None


def _pipeline_of(entity: Entity, record: str, row: str | None = None) -> str:
    """SQL of the pipeline of a record, or of a stay in it (rule 3)."""
    parts = [f"{row}.pipeline_id"] if row else []
    parts.append(f"{record}.pipeline_id")
    if entity.slug == DEALS.slug:
        parts.append(default_deal_pipeline_sql(f"{record}.organization_id"))
    return f"COALESCE({', '.join(parts)})" if len(parts) > 1 else parts[0]


def _stays_sql(entity: Entity, pipeline: str | None, one_stage: bool) -> str:
    where = ""
    if pipeline == NO_PIPELINE:
        where += f"AND {_pipeline_of(entity, 'r', 'p')} IS NULL "
    elif pipeline is not None:
        where += f"AND {_pipeline_of(entity, 'r', 'p')} = CAST(:pipeline AS uuid) "
    if one_stage:
        where += "AND s.id = CAST(:stage AS uuid) "
    return (
        "WITH stays AS (SELECT s.id AS stage_id, "
        "EXTRACT(EPOCH FROM m.changed_at - COALESCE(p.changed_at, r.created_at)) AS seconds "
        "FROM crm_status_changes m "
        f"JOIN {entity.table} r ON r.id = m.entity_id "
        "AND r.organization_id = m.organization_id "
        f"JOIN {entity.status_table} s ON s.organization_id = m.organization_id "
        "AND (s.id = m.from_status_id OR (s.name = m.from_status AND NOT EXISTS "
        f"(SELECT 1 FROM {entity.status_table} k WHERE k.id = m.from_status_id "
        "AND k.organization_id = m.organization_id))) "
        "LEFT JOIN LATERAL (SELECT q.id, q.event, q.origin, q.changed_at, q.pipeline_id, "
        "q.to_status, q.to_status_id FROM crm_status_changes q "
        "WHERE q.organization_id = m.organization_id AND q.entity_type = m.entity_type "
        "AND q.entity_id = m.entity_id "
        "AND (q.changed_at, q.event <> :entered, q.id) < (m.changed_at, true, m.id) "
        "ORDER BY q.changed_at DESC, (q.event <> :entered) DESC, q.id DESC LIMIT 1) p ON true "
        "WHERE m.organization_id = CAST(:org AS uuid) AND m.entity_type = :kind "
        "AND m.event = 'move' "
        "AND CASE WHEN p.id IS NULL THEN COALESCE(r.ext_source, '') = '' "
        "AND r.zoho_id IS NULL AND r.source IS DISTINCT FROM 'import' "
        "WHEN p.event = :entered AND p.origin IS DISTINCT FROM :zoho "
        "AND (p.origin IS DISTINCT FROM :live OR r.source = 'import') "
        "THEN false "
        "WHEN p.to_status_id IS NOT NULL AND m.from_status_id IS NOT NULL "
        "THEN p.to_status_id = m.from_status_id "
        "ELSE COALESCE(p.to_status = m.from_status, false) END "
        f"{where}) "
        "SELECT stage_id, count(*) AS samples, "
        "percentile_cont(0.5) WITHIN GROUP (ORDER BY seconds) AS p50, "
        "percentile_cont(0.9) WITHIN GROUP (ORDER BY seconds) AS p90 "
        "FROM stays WHERE seconds >= 0 GROUP BY stage_id"
    )


async def stage_times(
    db: Any, entity: Entity, pipeline: str | None = None, stage_id: str | None = None,
) -> dict[str, StageTime]:
    """The stays of each stage, by stage id. *pipeline*: a pipeline id,
    :data:`NO_PIPELINE`, or None for all of them."""
    bound = {
        "org": current_tenant(), "kind": ENTITY_TYPES[entity.slug],
        "entered": EVENT_ENTERED, "live": ORIGIN_LIVE, "zoho": ORIGIN_ZOHO,
    }
    if pipeline not in (None, NO_PIPELINE):
        bound["pipeline"] = pipeline
    if stage_id is not None:
        bound["stage"] = stage_id
    rows = (await db.execute(
        text(_stays_sql(entity, pipeline, stage_id is not None)), bound)).fetchall()
    out = {}
    for r in rows:
        enough = int(r.samples) >= FEWEST
        out[str(r.stage_id)] = StageTime(
            int(r.samples), float(r.p50) if enough else None,
            float(r.p90) if enough else None)
    return out


async def known_pipeline(db: Any, entity: Entity, pipeline: str) -> bool:
    """True for a pipeline of this kind, and for "none" of a lead."""
    if pipeline == NO_PIPELINE:
        return entity.slug != DEALS.slug
    row = await load_row(db, "crm_pipelines", pipeline)
    return row is not None and str(row.kind) == ENTITY_TYPES[entity.slug]


async def lanes(db: Any, entity: Entity, pipeline: str | None) -> list[Any]:
    """The stages to list, in the order of the board (``funnel.py``), with the
    warning days of a deal stage (CRM-M3b). With a pipeline: its own stages."""
    deal = entity.slug == DEALS.slug
    named = pipeline not in (None, NO_PIPELINE)
    members = _MEMBERS[entity.slug]
    # With no pipeline, a deal stage has the warning days of the default one.
    at = "CAST(:pipeline AS uuid)" if named else default_deal_pipeline_sql("s.organization_id")
    limit = "COALESCE(ps.max_dwell_days, s.max_dwell_days)" if deal else "CAST(NULL AS int)"
    join = (
        f"{'JOIN' if named else 'LEFT JOIN'} {members} ps ON ps.status_id = s.id "
        f"AND ps.organization_id = s.organization_id AND ps.pipeline_id = {at} "
    ) if named or deal else ""
    # CRM-M3c: the own order of a deal pipeline that is not the default.
    own = named and deal and stage_edit_allowed(current_tenant()) \
        and pipeline != await default_pipeline_id(db)
    order = "ps.position, " if own else ""
    return list((await db.execute(
        text(
            f"SELECT s.id, s.name, s.type, s.hidden, {limit} AS max_dwell_days "
            f"FROM {entity.status_table} s {join}"
            f"WHERE s.organization_id = CAST(:org AS uuid) ORDER BY {order}s.position, s.name"),
        {"org": current_tenant(), **({"pipeline": pipeline} if named else {})},
    )).fetchall())


@dataclass(frozen=True)
class Here:
    """The stage that one record is in now."""

    time: StageTime | None
    #: The warning days of the stage in the pipeline of the deal. None for a lead.
    limit_days: int | None


async def here(db: Any, entity: Entity, record: Any) -> Here:
    """The stays of others in the stage and the pipeline of *record*, and the
    warning days of that stage."""
    if not getattr(record, "status_id", None):
        return Here(None, None)
    stage = str(record.status_id)
    found = (await db.execute(
        text(f"SELECT {_pipeline_of(entity, 'r')} AS pipeline FROM {entity.table} r "
             "WHERE r.id = CAST(:id AS uuid) AND r.organization_id = CAST(:org AS uuid)"),
        {"id": str(record.id), "org": current_tenant()},
    )).scalar()
    pipeline = str(found) if found else (
        None if entity.slug == DEALS.slug else NO_PIPELINE)
    times = await stage_times(db, entity, pipeline, stage)
    limit = None
    if entity.slug == DEALS.slug:
        limit = (await db.execute(
            text("SELECT COALESCE(ps.max_dwell_days, s.max_dwell_days) "
                 "FROM crm_deal_statuses s LEFT JOIN crm_pipeline_stages ps "
                 "ON ps.status_id = s.id AND ps.organization_id = s.organization_id "
                 "AND ps.pipeline_id = CAST(:pipeline AS uuid) "
                 "WHERE s.id = CAST(:stage AS uuid) "
                 "AND s.organization_id = CAST(:org AS uuid)"),
            {"pipeline": pipeline, "stage": stage, "org": current_tenant()},
        )).scalar()
    return Here(times.get(stage), int(limit) if limit else None)
