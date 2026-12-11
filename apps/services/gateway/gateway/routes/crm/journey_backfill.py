"""CRM · the backfill of the journey log (CRX rung 4a-b, H1b, task 6058).

Spec: ``project-docs/specs/crm_complete.md`` §7, "4a-b. H1b, entry rows for the
records that exist". Runbook: ``docs/crm_journey_backfill.md``. The command is
``scripts/crm_journey_backfill.py``. No route calls this module, and no job
does: a run on a live organization is an owner act.

A lead or a deal that came in before ``CRM_JOURNEY_LOG_ORGS`` has no ``entered``
row, so no cohort of the funnel can hold it. This job gives it one, in its
current stage.

**Where the date comes from** (:func:`birth`). A record that a person or a form
made here takes its ``created_at``. An imported lead takes the Zoho
``Created_Time`` of its ``custom``. An imported deal takes its first Zoho
history move (task 5884). A record with no such date gets no row, and the
report counts it as undated. ⚠️ **The import day is never a date.**

**What it does not do.** It writes ``crm_status_changes`` and nothing else. It
changes no lead and no deal, and it adds no activity. It sends no CRM event, so
no workflow and no mail starts.

**Safe beside live use.** Each batch is one short transaction. It holds the
settings row of the CRM ``FOR SHARE``, as a write of a member does, so a start
over or a change of the mode waits for the batch. The unique key of the entry
row makes a second run, and two runs at one time, safe.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from gateway.crm_sources.zoho.mapping import instant
from gateway.routes.crm import pipeline
from gateway.routes.crm.core import (
    DEALS,
    EVENT_ENTERED,
    LEADS,
    Entity,
    _tenant_session,
    is_mirror_mode,
)
from gateway.routes.crm.field_sql import crm_zone
from gateway.routes.crm.flags import journey_log_allowed
from sqlalchemy import text

#: The default of one transaction, and of the pause after it.
BATCH = 200
PAUSE_S = 0.2
#: The batches between two lines of progress.
PROGRESS_EVERY = 10
#: How long a batch waits for a lock before it stops the run.
LOCK_TIMEOUT = "5s"
#: A source date before this is a bad value, and no record is that old.
EARLIEST = datetime(1990, 1, 1, tzinfo=UTC)

#: Keyset start: no record has this id.
_START = "00000000-0000-0000-0000-000000000000"

CREATED, ZOHO_CREATED, ZOHO_HISTORY = "created_at", "zoho_created_time", "zoho_history"
NO_LEAD_DATE, NO_DEAL_DATE, NO_SOURCE_ID = (
    "imported lead with no usable Zoho Created_Time",
    "imported deal with no Zoho stage history",
    "imported record with no id of its source",
)


class Refused(Exception):
    """The run cannot start, or cannot go on. The text is for the operator."""


@dataclass
class Report:
    """What one run found or wrote. It holds names of stages, and no record."""

    organization: str = ""
    #: ``(kind, pipeline, stage)`` to the number of entry rows.
    rows: Counter[tuple[str, str, str]] = field(default_factory=Counter)
    #: Where the dates come from.
    dates: Counter[str] = field(default_factory=Counter)
    #: The kind and the reason of each record that gets no row.
    undated: Counter[tuple[str, str]] = field(default_factory=Counter)
    #: Records that had their entry row before this run.
    already: int = 0
    #: Records that get a row and have no recorded move. The funnel estimates
    #: the stages that they passed (Q8 A), and it labels them.
    estimated: int = 0
    #: The zone of a day, which is the zone of the funnel.
    zone: str = "UTC"
    #: The entry rows of each day.
    days: Counter[str] = field(default_factory=Counter)
    #: Zoho history moves that get their origin and their ids.
    history: int = 0
    #: Entry rows that the undo found or removed.
    removed: int = 0

    @property
    def total(self) -> int:
        return sum(self.rows.values())


def birth(entity: Entity, row: Any, now: datetime) -> tuple[datetime | None, str]:
    """When the record came in, and where the date comes from. Or None, and
    why there is no date. The rules are the spec's, in its order."""
    if not (row.ext_source or row.zoho_id):
        # A file import: its ``created_at`` is the import day.
        if row.source == "import":
            return None, NO_SOURCE_ID
        return row.created_at, CREATED
    if entity is LEADS:
        at, told, missing = instant(row.created_time, zoned=True), ZOHO_CREATED, NO_LEAD_DATE
    else:
        at, told, missing = row.first_history, ZOHO_HISTORY, NO_DEAL_DATE
    if at is None or not EARLIEST <= at <= now:
        return None, missing
    return at, told


@asynccontextmanager
async def _batch(org: str, *, write: bool) -> AsyncIterator[Any]:
    """One short transaction in the tenant of *org*, after the two checks. A
    run that does not write is READ ONLY in Postgres."""
    if not journey_log_allowed(org):
        raise Refused("CRM_JOURNEY_LOG_ORGS does not list this organization, or its CRM "
                      "is off. Turn the flag on first (docs/flag_reload.md).")
    async with _tenant_session(org) as db:
        if not write:
            await db.execute(text("SET TRANSACTION READ ONLY"))
        await db.execute(text("SELECT set_config('lock_timeout', :t, true)"), {"t": LOCK_TIMEOUT})
        if await is_mirror_mode(db, org, lock=write):
            raise Refused("The CRM of this organization is a Zoho mirror. Zoho owns its "
                          "records, so this job does not run on it.")
        yield db


async def _name(db: Any, org: str) -> str:
    row = (await db.execute(
        text("SELECT display_name FROM organization WHERE id = CAST(:org AS uuid)"),
        {"org": org})).first()
    if row is None:
        raise Refused("No organization has this id.")
    return str(row.display_name)


async def _page(db: Any, entity: Entity, org: str, after: str, size: int) -> list[Any]:
    """The next records with no entry row, by id."""
    kind = pipeline.ENTITY_TYPES[entity.slug]
    return list((await db.execute(text(
        "SELECT r.id, r.created_at, r.source, r.ext_source, r.zoho_id, "
        "r.custom ->> 'Created_Time' AS created_time, r.pipeline_id, r.status_id, "
        "s.name AS stage, "
        "(SELECT min(h.changed_at) FROM crm_status_changes h "
        " WHERE h.entity_type = :kind AND h.entity_id = r.id AND h.event = 'move' "
        " AND h.changed_by = :history) AS first_history, "
        "EXISTS (SELECT 1 FROM crm_status_changes m WHERE m.entity_type = :kind "
        " AND m.entity_id = r.id AND m.event = 'move') AS moved "
        f"FROM {entity.table} r JOIN {entity.status_table} s ON s.id = r.status_id "
        "WHERE r.organization_id = CAST(:org AS uuid) AND r.id > CAST(:after AS uuid) "
        "AND NOT EXISTS (SELECT 1 FROM crm_status_changes e WHERE e.entity_type = :kind "
        " AND e.entity_id = r.id AND e.event = :entered) "
        "ORDER BY r.id LIMIT :size"
    ), {"kind": kind, "history": pipeline.ZOHO_HISTORY_ACTOR, "entered": EVENT_ENTERED,
        "org": org, "after": after, "size": size})).fetchall())


async def _history_page(db: Any, entity: Entity, org: str, after: str, size: int) -> list[str]:
    """The next Zoho history moves with no origin, by id."""
    return [str(r.id) for r in (await db.execute(text(
        "SELECT c.id FROM crm_status_changes c "
        f"JOIN {entity.table} r ON r.id = c.entity_id AND r.organization_id = c.organization_id "
        "WHERE c.organization_id = CAST(:org AS uuid) AND c.entity_type = :kind "
        "AND c.changed_by = :history AND c.event = 'move' AND c.origin IS NULL "
        "AND c.id > CAST(:after AS uuid) ORDER BY c.id LIMIT :size"
    ), {"org": org, "kind": pipeline.ENTITY_TYPES[entity.slug],
        "history": pipeline.ZOHO_HISTORY_ACTOR, "after": after, "size": size})).fetchall()]


async def run(
    org: str, *, apply: bool = False, batch: int = BATCH, pause_s: float = PAUSE_S,
    report: Report | None = None, progress: Callable[[str], None] | None = None,
) -> Report:
    """Count the entry rows that *org* needs, or with *apply* write them.

    Give it a *report* to keep the counts of the committed batches when a
    later batch fails. A run that stops is safe to start again. *progress*
    gets one line for each :data:`PROGRESS_EVERY` batches.
    """
    told = report if report is not None else Report()
    async with _batch(org, write=False) as db:
        told.organization, told.zone = await _name(db, org), await crm_zone(db, org)
        pipes = {str(r.id): str(r.name) for r in (await db.execute(text(
            "SELECT p.id, p.name FROM crm_pipelines p "
            "WHERE p.organization_id = CAST(:org AS uuid) AND p.kind = ANY(:kinds)"
        ), {"org": org, "kinds": list(pipeline.ENTITY_TYPES.values())})).fetchall()}
        for entity in (LEADS, DEALS):
            told.already += int((await db.execute(text(
                f"SELECT count(*) FROM {entity.table} r JOIN crm_status_changes e "
                "ON e.entity_type = :kind AND e.entity_id = r.id AND e.event = :entered "
                "WHERE r.organization_id = CAST(:org AS uuid)"
            ), {"kind": pipeline.ENTITY_TYPES[entity.slug], "entered": EVENT_ENTERED,
                "org": org})).scalar() or 0)
    for entity in (LEADS, DEALS):
        await _stamp_history(org, entity, told, apply=apply, size=batch, pause_s=pause_s)
        after, batches = _START, 0
        while True:
            async with _batch(org, write=apply) as db:
                page = await _page(db, entity, org, after, batch)
                done = Report(zone=told.zone)
                births = _births(entity, page, done)
                if apply and births:
                    written = await pipeline.write_backfill_entries(db, entity, org, births)
                else:
                    written = [r for r in page if str(r.id) in births] if not apply else []
                _count(entity, page, written, births, pipes, done, wrote=apply)
            # Here, the batch is committed.
            _add(told, done)
            batches += 1
            if progress is not None and batches % PROGRESS_EVERY == 0:
                progress(f"{entity.slug}: {batches} batches done, {told.total} entry rows so far")
            if len(page) < batch:
                break
            after = str(page[-1].id)
            await asyncio.sleep(pause_s if apply else 0)
    return told


def _births(entity: Entity, page: list[Any], done: Report) -> dict[str, datetime]:
    kind, now, out = pipeline.ENTITY_TYPES[entity.slug], datetime.now(UTC), {}
    for row in page:
        at, _why = birth(entity, row, now)
        if at is None:
            done.undated[kind, _why] += 1
        else:
            out[str(row.id)] = at
    return out


def _count(
    entity: Entity, page: list[Any], written: list[Any], births: dict[str, datetime],
    pipes: dict[str, str], done: Report, *, wrote: bool,
) -> None:
    """Count the rows of one batch. *written* holds the rows of the INSERT, or
    the rows of the page when the run only counts."""
    kind, now = pipeline.ENTITY_TYPES[entity.slug], datetime.now(UTC)
    by_id = {str(r.id): r for r in page}
    for row in written:
        record = by_id[str(row.entity_id if wrote else row.id)]
        pipe = pipes.get(str(row.pipeline_id)) if row.pipeline_id else None
        stage = row.to_status if wrote else row.stage
        done.rows[kind, pipe or "no pipeline", str(stage)] += 1
        done.dates[birth(entity, record, now)[1]] += 1
        at = births[str(record.id)].astimezone(ZoneInfo(done.zone))
        done.days[at.date().isoformat()] += 1
        if not record.moved:
            done.estimated += 1


def _add(told: Report, done: Report) -> None:
    told.rows.update(done.rows)
    told.dates.update(done.dates)
    told.undated.update(done.undated)
    told.days.update(done.days)
    told.estimated += done.estimated


async def _stamp_history(
    org: str, entity: Entity, told: Report, *, apply: bool, size: int, pause_s: float,
) -> None:
    after = _START
    while True:
        async with _batch(org, write=apply) as db:
            ids = await _history_page(db, entity, org, after, size)
            found = len(ids)
            if apply and ids:
                found = await pipeline.stamp_zoho_history(db, entity, org, ids)
        told.history += found
        if len(ids) < size:
            return
        after = ids[-1]
        await asyncio.sleep(pause_s if apply else 0)


async def organizations() -> list[Any]:
    """The id, the name and the slug of each organization, for the operator
    who must pick one. The list is no tenant's table, so no tenant is bound."""
    async with _tenant_session(_START) as db:
        await db.execute(text("SET TRANSACTION READ ONLY"))
        return list((await db.execute(text(
            "SELECT id, display_name, slug FROM organization ORDER BY lower(display_name), id"
        ))).fetchall())


async def undo(org: str, *, apply: bool = False) -> Report:
    """Count the entry rows that the backfill wrote, or with *apply* delete
    them. It needs no flag and no mode, so a bad run can always go back."""
    told = Report()
    async with _tenant_session(org) as db:
        if not apply:
            await db.execute(text("SET TRANSACTION READ ONLY"))
        await db.execute(text("SELECT set_config('lock_timeout', :t, true)"), {"t": LOCK_TIMEOUT})
        told.organization = await _name(db, org)
        if apply:
            told.removed = await pipeline.delete_backfill_entries(db, org)
        else:
            told.removed = int((await db.execute(text(
                "SELECT count(*) FROM crm_status_changes "
                "WHERE organization_id = CAST(:org AS uuid) AND event = :entered "
                "AND origin = :origin AND changed_by = :actor"
            ), {"org": org, "entered": EVENT_ENTERED, "origin": pipeline.ORIGIN_BACKFILL,
                "actor": pipeline.BACKFILL_ACTOR})).scalar() or 0)
    return told


def lines(report: Report, *, apply: bool) -> list[str]:
    """The report of a run, for a terminal. Counts and stage names only."""
    verb = "written" if apply else "to write"
    out = [f"Organization: {report.organization}", f"Entry rows {verb}: {report.total}"]
    out += [f"  {kind} | {pipe} | {stage}: {n}"
            for (kind, pipe, stage), n in sorted(report.rows.items())]
    out += [f"Records that had an entry row before this run: {report.already}",
            f"Records with no date, and so with no row: {sum(report.undated.values())}"]
    out += [f"  {kind}, {why}: {n}" for (kind, why), n in sorted(report.undated.items())]
    out += [f"Date from {where}: {n}" for where, n in sorted(report.dates.items())]
    if report.days:
        day, n = max(report.days.items(), key=lambda item: (item[1], item[0]))
        out.append(f"Dates from {min(report.days)} to {max(report.days)}. "
                   f"The busiest day is {day}, with {n} rows. Days are in {report.zone}.")
    out += [f"Records with no recorded move, which the funnel estimates: {report.estimated}",
            f"Zoho history moves {'marked' if apply else 'to mark'}: {report.history}"]
    return out
