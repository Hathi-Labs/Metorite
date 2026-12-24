"""CRM · pipeline — status transitions, the kanban board, and lead conversion.

Spec: ``project-docs/specs/crm_app.md`` §3.6, §3.7, §3.9, §4.

    GET  /crm/pipeline               deals grouped by status: per-lane rows,
                                     count and ₹ total
    POST /crm/leads/{id}/convert     §3.7 — contact + organization + deal, with
                                     the one dedup rule and 409 on re-convert.
                                     WS-53 CRM-C6a: the lead-conversion mapping
                                     (``convert_mapping.py``) copies the custom
                                     lead values, and ``skipped`` lists what it
                                     could not copy

:func:`apply_status_transition` lives here rather than in ``records.py`` because
a status change is the pipeline's semantics, not a field write: it produces
**three** effects and a set of column updates, and ``records.py``'s ``PATCH``
calls it whenever a body moves ``status_id``. The three effects are
non-negotiable — a transition that writes only the new ``status_id`` silently
empties the funnel report the whole model exists to make free.

:func:`record_entry` writes the birth of a lead or a deal in the same log (CRX
4a). The backfill statements below it write the births that the log did not see
(CRX 4a-b). :func:`remove_moves` deletes the rows of
a record that an Undo takes out. This module is the only writer of ``crm_status_changes``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends, HTTPException, Query, Request
from gateway.routes.crm import touch
from gateway.routes.crm.convert_mapping import (
    ConversionPlan,
    conversion_plan,
    fill_existing,
)
from gateway.routes.crm.core import (
    CLOSING_TYPES,
    CONTACTS,
    DEALS,
    EFFECTIVE_STATUS_COLUMNS,
    EVENT_ENTERED,
    LEADS,
    MAX_PAGE_SIZE,
    NEXT_ACTIVITY_SQL,
    NEXT_AT_SQL,
    ORGANIZATIONS,
    PIPELINE_STAGE_COLUMNS,
    REQUIREABLE_FIELD_WORDS,
    REQUIRED_CUSTOM_PREFIX,
    WEIGHTED_SQL,
    WEIGHTED_TYPES,
    CustomMerge,
    DealModel,
    Entity,
    ExtraFilterInput,
    StatusModel,
    _tenant_session,
    actor,
    assert_writable,
    attach_ext_urls,
    attach_next_activity,
    checked_uuid,
    current_tenant,
    custom_pairs,
    default_pipeline_id,
    entry_probability,
    extra_filters,
    fed_pipeline_id,
    from_jsonb,
    has_column,
    insert_row,
    is_mirror_mode,
    lead_closing_status,
    link_deal_contact,
    load_pipeline_start_status,
    load_row,
    now,
    pipeline_scope_sql,
    pipeline_takes_unset,
    place_pairs,
    project_joined,
    read_deal_stages,
    record_activity,
    related_hits,
    require_deal_pipeline,
    require_row,
    resolve_owner,
    router,
    row_to_dict,
    savepoint,
    search_where,
    status_wire,
    update_row,
)
from gateway.routes.crm.currency import (
    CURRENCY_SQL,
    DEFAULT_CURRENCY,
    normalise_currency,
    ordered_currencies,
)
from gateway.routes.crm.field_studio import custom_for_create, is_empty, load_custom_fields
from gateway.routes.crm.flags import journey_log_allowed, stage_rules_allowed
from gateway.routes.crm.record_events import Staged
from gateway.routes.crm.reports import MoneyTotals
from pydantic import BaseModel
from sqlalchemy import text

_log = get_logger("gateway.crm.pipeline")

#: Entity slug → the ``crm_status_changes.entity_type`` vocabulary. Two rows,
#: written out, because the CHECK constraint only accepts these two.
ENTITY_TYPES: dict[str, str] = {"leads": "lead", "deals": "deal"}


# ── The journey log (CRX rung 4a, task 6058) ────────────────────────────────
#
# Spec: ``project-docs/specs/crm_complete.md`` §7, "4a. H1, the journey log".
# Its migration gave ``crm_status_changes`` its ids. This module stays the one
# writer of that table. Dark behind ``CRM_JOURNEY_LOG_ORGS``: off, a move
# writes the seven columns of before, and a create writes no row.

#: ``crm_status_changes.origin``: a person, a form or the mail step did it now.
ORIGIN_LIVE = "live"
#: The entry row of a record that the log did not see come in (H1b).
ORIGIN_BACKFILL = "backfill_current"
#: A move that Zoho recorded before the import (task 5884).
ORIGIN_ZOHO = "zoho_history"
#: A move that the sync of a Mirror org saw (CRX 7a, task 6145).
ORIGIN_MIRROR = "mirror"
ORIGINS: frozenset[str] = frozenset({
    ORIGIN_LIVE, ORIGIN_BACKFILL, ORIGIN_ZOHO, ORIGIN_MIRROR})
#: The origins whose time is near the move, and not the time of it. The sync
#: looks from time to time, so it knows that a stage changed, and about when.
#: The basis of such a row is ``estimated``, and of each other one ``recorded``.
ESTIMATED_ORIGINS: frozenset[str] = frozenset({ORIGIN_BACKFILL, ORIGIN_MIRROR})

#: ``changed_by`` of an entry row with no member behind it. The column is NOT
#: NULL, and a visitor of a form is nobody's account.
SYSTEM_ACTOR = "system"

#: The one entry row of a record. The conflict arm names no target, so a
#: second entry of one record does nothing, whatever key refuses it.
_ENTRY_SQL = (
    "INSERT INTO crm_status_changes (entity_type, entity_id, from_status, "
    "to_status, changed_by, changed_at, dwell_seconds, event, pipeline_id, "
    "from_status_id, to_status_id, to_kind, origin) "
    "VALUES (:entity_type, :entity_id, :from_status, :to_status, :changed_by, "
    ":changed_at, :dwell_seconds, :event, :pipeline_id, :from_status_id, "
    ":to_status_id, :to_kind, :origin) ON CONFLICT DO NOTHING RETURNING id"
)


def _id_or_none(value: Any) -> str | None:
    return str(value) if value else None


async def remove_moves(db: Any, entity: Entity, ids: list[str]) -> None:
    """Delete the log rows of leads or deals that go away with them. The Undo of
    an import calls it, so a report never counts a record that came in by
    mistake. An entity with no log does nothing."""
    if entity.slug not in ENTITY_TYPES or not ids:
        return
    # An import is for a Native CRM. In Mirror mode this answers 409.
    await assert_writable(db, current_tenant(), entity, creating=True)
    await db.execute(text(
        "DELETE FROM crm_status_changes WHERE organization_id = CAST(:org AS uuid) "
        "AND entity_type = :kind AND entity_id = ANY(CAST(:ids AS uuid[]))"),
        {"org": current_tenant(), "kind": ENTITY_TYPES[entity.slug], "ids": ids})


async def record_entry(
    db: Any, entity: Entity, row: Any, *, actor: str | None, at: Any = None,
    origin: str,
) -> bool:
    """Write the ``entered`` row of a new lead or deal. True when it wrote one.

    Call it right after the INSERT of the record, with the row that the INSERT
    returned, in the same session. So a record that rolls back takes its entry
    with it. Every path that makes a lead or a deal calls it. Fence:
    ``tests/unit/test_crm_entry_row_fence.py``.

    ⚠️ **An entry that fails never loses the record.** It runs in a savepoint
    of its own. A failure logs ``crm.journey.entry_failed`` with the kind and
    the id of the record, and the answer is False. The log never holds the
    text of the error, because a SQL error can hold a bound value. The
    backfill (H1b) finds the record with no entry row and adds one.

    An entry row is the birth of the record in its first stage: no
    ``from_status``, no dwell, and the ids of the pipeline and of the stage.
    It is never a move, so no reader of moves shows it. A second call for the
    same record does nothing.

    It writes nothing, and sends no SQL, for an org off
    ``CRM_JOURNEY_LOG_ORGS``. It writes nothing for a Mirror org, because Zoho
    owns those records. The Zoho import and the mirror sync never call it.

    ``at`` is when the record came in. None takes the ``created_at`` of the
    row, so the first dwell of a lead reads the same clock as before
    (:func:`_dwell_since`).
    """
    if origin not in ORIGINS:
        raise ValueError(f"record_entry: {origin!r} is not an origin")
    if not journey_log_allowed(current_tenant()):
        return False
    try:
        async with savepoint(db):
            return await _write_entry(db, entity, row, actor=actor, at=at, origin=origin)
    except Exception as exc:  # the record matters more than its entry
        _log.warning("crm.journey.entry_failed", entity_type=ENTITY_TYPES[entity.slug],
                     record_id=str(getattr(row, "id", "")), error_class=type(exc).__name__)
        return False


async def _write_entry(
    db: Any, entity: Entity, row: Any, *, actor: str | None, at: Any, origin: str,
) -> bool:
    """The body of :func:`record_entry`, inside its savepoint."""
    status_id = getattr(row, "status_id", None)
    if not status_id or not entity.status_table or await is_mirror_mode(db, current_tenant()):
        return False
    status = await load_row(db, entity.status_table, str(status_id))
    if status is None:
        return False
    written = (await db.execute(text(_ENTRY_SQL), {
        "entity_type": ENTITY_TYPES[entity.slug],
        "entity_id": str(row.id),
        "from_status": None,
        "to_status": status.name,
        "changed_by": (actor or "").strip() or SYSTEM_ACTOR,
        "changed_at": at or getattr(row, "created_at", None) or now(),
        "dwell_seconds": None,
        "event": EVENT_ENTERED,
        # The raw column of the INSERT: the models of a lead name no pipeline.
        # NULL is the default list of the leads.
        "pipeline_id": _id_or_none(getattr(row, "pipeline_id", None)),
        "from_status_id": None,
        "to_status_id": str(status.id),
        "to_kind": getattr(status, "type", None),
        "origin": origin,
    })).fetchone()
    return written is not None


def _move_ids(
    record: Any, patch: dict[str, Any], previous_id: Any, status: Any,
) -> dict[str, Any]:
    """The journey columns of a move, or ``{}`` for an org off the flag. Then
    the INSERT of the move holds the seven columns of before.

    The pipeline is the one that the record goes to. One PATCH may change the
    pipeline and the stage, and the row then names the new pipeline.
    """
    if not journey_log_allowed(current_tenant()):
        return {}
    return {
        "pipeline_id": _id_or_none(
            patch.get("pipeline_id", getattr(record, "pipeline_id", None)),
        ),
        "from_status_id": _id_or_none(previous_id),
        "to_status_id": str(status.id),
        "to_kind": getattr(status, "type", None),
        "origin": ORIGIN_LIVE,
    }


# ── The backfill of the journey log (CRX rung 4a-b, task 6058) ──────────────
#
# Spec: ``project-docs/specs/crm_complete.md`` §7, "4a-b. H1b". The job is
# ``journey_backfill.py``, and these are its statements, because this module
# is the one writer of the log. The job holds the rules: the flag, the mode of
# the org and the dates. Each statement names the organization too, so a
# session with row level security off still writes one organization.

#: ``changed_by`` of a row that the backfill wrote. The undo matches it.
BACKFILL_ACTOR = "system:backfill"
#: ``changed_by`` of a move that task 5884 read from Zoho.
ZOHO_HISTORY_ACTOR = "zoho-history"


async def write_backfill_entries(
    db: Any, entity: Entity, organization_id: str, births: dict[str, Any],
) -> list[Any]:
    """Write the ``entered`` row of each record of *births* (id to instant).

    One statement, so the stage of each record is the stage at the moment of
    the write, also when a member moves the record during the run. A record
    that has an entry keeps it, and a record that went gets none. Returns the
    rows that it wrote.
    """
    return list((await db.execute(text(
        "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, "
        "from_status, to_status, changed_by, changed_at, dwell_seconds, event, "
        "pipeline_id, from_status_id, to_status_id, to_kind, origin) "
        "SELECT r.organization_id, :entity_type, r.id, NULL, s.name, :actor, b.at, NULL, "
        ":event, r.pipeline_id, NULL, s.id, s.type, :origin "
        "FROM unnest(CAST(:ids AS uuid[]), CAST(:ats AS timestamptz[])) AS b(id, at) "
        f"JOIN {entity.table} r ON r.id = b.id "
        f"JOIN {entity.status_table} s ON s.id = r.status_id "
        "WHERE r.organization_id = CAST(:org AS uuid) "
        "ON CONFLICT DO NOTHING "
        "RETURNING entity_id, pipeline_id, to_status_id, to_status, changed_at"
    ), {
        "entity_type": ENTITY_TYPES[entity.slug],
        "actor": BACKFILL_ACTOR,
        "event": EVENT_ENTERED,
        "origin": ORIGIN_BACKFILL,
        "ids": list(births),
        "ats": list(births.values()),
        "org": organization_id,
    })).fetchall())


async def stamp_zoho_history(
    db: Any, entity: Entity, organization_id: str, row_ids: list[str],
) -> int:
    """Give the Zoho history moves of *row_ids* their origin and their ids.

    A stage name that the org does not have keeps its id NULL, and a reader
    falls back to the name. A row that has its origin does not change.
    """
    stage = (f"SELECT s.id FROM {entity.status_table} s "
             "WHERE s.organization_id = c.organization_id AND s.name = ")
    return len((await db.execute(text(
        "UPDATE crm_status_changes c SET origin = :origin, "
        "pipeline_id = COALESCE(c.pipeline_id, r.pipeline_id), "
        f"from_status_id = COALESCE(c.from_status_id, ({stage}c.from_status)), "
        f"to_status_id = COALESCE(c.to_status_id, ({stage}c.to_status)), "
        "to_kind = COALESCE(c.to_kind, "
        f"({stage.replace('s.id', 's.type', 1)}c.to_status)) "
        f"FROM {entity.table} r "
        "WHERE r.id = c.entity_id AND r.organization_id = c.organization_id "
        "AND c.organization_id = CAST(:org AS uuid) AND c.entity_type = :entity_type "
        "AND c.changed_by = :actor AND c.event = 'move' AND c.origin IS NULL "
        "AND c.id = ANY(CAST(:ids AS uuid[])) RETURNING c.id"
    ), {
        "origin": ORIGIN_ZOHO,
        "org": organization_id,
        "entity_type": ENTITY_TYPES[entity.slug],
        "actor": ZOHO_HISTORY_ACTOR,
        "ids": row_ids,
    })).fetchall())


async def delete_backfill_entries(db: Any, organization_id: str) -> int:
    """Delete each entry row that the backfill wrote for the org. A move, and
    an entry that a person or a form made, stay."""
    await assert_writable(db, organization_id, "crm_status_changes")
    return len((await db.execute(text(
        "DELETE FROM crm_status_changes WHERE organization_id = CAST(:org AS uuid) "
        "AND event = :event AND origin = :origin AND changed_by = :actor RETURNING id"
    ), {
        "org": organization_id,
        "event": EVENT_ENTERED,
        "origin": ORIGIN_BACKFILL,
        "actor": BACKFILL_ACTOR,
    })).fetchall())


# ── The Zoho stage history (CRX rung 1b, task 5884) ─────────────────────────
#
# The job is ``zoho_history.py``, and it holds the rules. These are its
# statements on the log.

#: One Zoho move: the deal here, the two stage names, when, and the dwell.
ZohoMove = tuple[str, str, str, datetime, int]


async def zoho_moves_state(
    db: Any, organization_id: str, moves: list[ZohoMove], *, mirror: bool = False,
) -> list[str]:
    """For each of *moves*: ``new``, ``already`` or ``late``.

    ``already``: the log holds it. ``late``: a move in this CRM is as old or
    older, so from there the log of this CRM is the truth. Two logs of one
    time would count a stage twice. *mirror*: a move that the sync saw makes
    none late, because the history takes its place (:func:`drop_mirror_moves`).
    """
    if not moves:
        return []
    ids, olds, news, ats, _dwells = zip(*moves, strict=True)
    rows = (await db.execute(text(
        "SELECT EXISTS (SELECT 1 FROM crm_status_changes c "
        " WHERE c.organization_id = CAST(:org AS uuid) AND c.entity_type = 'deal' "
        " AND c.entity_id = m.id AND c.event = 'move' AND c.changed_at = m.at "
        " AND (c.changed_by = :actor OR (c.from_status = m.old AND c.to_status = m.new))"
        ") AS already, EXISTS (SELECT 1 FROM crm_status_changes c "
        " WHERE c.organization_id = CAST(:org AS uuid) AND c.entity_type = 'deal' "
        " AND c.entity_id = m.id AND c.event = 'move' AND c.changed_at <= m.at "
        " AND c.changed_by <> ALL(CAST(:source AS text[]))) AS late "
        "FROM unnest(CAST(:ids AS uuid[]), CAST(:olds AS text[]), CAST(:news AS text[]), "
        "CAST(:ats AS timestamptz[])) WITH ORDINALITY AS m(id, old, new, at, n) ORDER BY m.n"
    ), {"org": organization_id, "actor": ZOHO_HISTORY_ACTOR,
        "source": [ZOHO_HISTORY_ACTOR, *([MIRROR_ACTOR] if mirror else [])],
        "ids": list(ids),
        "olds": list(olds), "news": list(news), "ats": list(ats)})).fetchall()
    return ["already" if r.already else "late" if r.late else "new" for r in rows]


async def write_zoho_moves(db: Any, organization_id: str, moves: list[ZohoMove]) -> int:
    """Write *moves*, each with its origin and its ids. The number of rows.

    A deal that went gets no row. The caller holds the lock of the job, and
    gives only the moves that :func:`zoho_moves_state` calls ``new``.
    """
    if not moves:
        return 0
    await assert_writable(db, organization_id, "crm_status_changes")
    ids, olds, news, ats, dwells = zip(*moves, strict=True)
    rows = (await db.execute(text(
        "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, "
        "from_status, to_status, changed_by, changed_at, dwell_seconds, event) "
        "SELECT r.organization_id, 'deal', r.id, m.old, m.new, :actor, m.at, m.dwell, 'move' "
        "FROM unnest(CAST(:ids AS uuid[]), CAST(:olds AS text[]), CAST(:news AS text[]), "
        "CAST(:ats AS timestamptz[]), CAST(:dwells AS bigint[])) AS m(id, old, new, at, dwell) "
        "JOIN crm_deals r ON r.id = m.id AND r.organization_id = CAST(:org AS uuid) "
        "RETURNING id"
    ), {"org": organization_id, "actor": ZOHO_HISTORY_ACTOR, "ids": list(ids),
        "olds": list(olds), "news": list(news), "ats": list(ats),
        "dwells": list(dwells)})).fetchall()
    await stamp_zoho_history(db, DEALS, organization_id, [str(r.id) for r in rows])
    return len(rows)


#: The entry of one deal: its id here, its first stage in Zoho, and when.
ZohoEntry = tuple[str, str, datetime]


async def write_zoho_entries(
    db: Any, organization_id: str, entries: list[ZohoEntry], *, apply: bool,
) -> int:
    """Write the ``entered`` row of each deal, in its FIRST stage. Or without
    *apply* count the rows that it writes. A deal that has an entry keeps it.

    Not :func:`record_entry`: that one writes the stage of now.
    """
    if not entries:
        return 0
    ids, stages, ats = zip(*entries, strict=True)
    source = (
        "FROM unnest(CAST(:ids AS uuid[]), CAST(:stages AS text[]), "
        "CAST(:ats AS timestamptz[])) AS e(id, stage, at) "
        "JOIN crm_deals r ON r.id = e.id AND r.organization_id = CAST(:org AS uuid) "
        "LEFT JOIN crm_deal_statuses s ON s.organization_id = r.organization_id "
        "AND s.name = e.stage "
        "WHERE NOT EXISTS (SELECT 1 FROM crm_status_changes c WHERE c.entity_type = 'deal' "
        "AND c.entity_id = r.id AND c.event = :event)"
    )
    bound = {"org": organization_id, "event": EVENT_ENTERED, "ids": list(ids),
             "stages": list(stages), "ats": list(ats)}
    if not apply:
        return int((await db.execute(text(f"SELECT count(*) {source}"), bound)).scalar() or 0)
    await assert_writable(db, organization_id, "crm_status_changes")
    return len((await db.execute(text(
        "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, "
        "from_status, to_status, changed_by, changed_at, dwell_seconds, event, "
        "pipeline_id, from_status_id, to_status_id, to_kind, origin) "
        "SELECT r.organization_id, 'deal', r.id, NULL, e.stage, :actor, e.at, NULL, :event, "
        f"r.pipeline_id, NULL, s.id, s.type, :origin {source} "
        "ON CONFLICT DO NOTHING RETURNING id"
    ), {**bound, "actor": ZOHO_HISTORY_ACTOR, "origin": ORIGIN_ZOHO})).fetchall())


async def delete_zoho_history(db: Any, organization_id: str) -> int:
    """Delete each move and each entry of the org from the Zoho history."""
    await assert_writable(db, organization_id, "crm_status_changes")
    return len((await db.execute(text(
        "DELETE FROM crm_status_changes WHERE organization_id = CAST(:org AS uuid) "
        "AND changed_by = :actor RETURNING id"
    ), {"org": organization_id, "actor": ZOHO_HISTORY_ACTOR})).fetchall())


# ── The moves of a Mirror org (CRX rung 7a, task 6145) ──────────────────────
#
# Spec: ``project-docs/specs/crm_complete.md`` §13, "7a". The sync
# (``crm_sync/engine.py``) calls the first two, and the job of the history
# (``zoho_history.py``) the others. Dark behind ``CRM_MIRROR_JOURNEY_ORGS``.

#: ``changed_by`` of a move that the sync saw.
MIRROR_ACTOR = "zoho-mirror"


async def record_mirror_move(
    db: Any, entity: Entity, organization_id: str, *, record_id: str,
    pipeline_id: str | None, old_status_id: str, new_status_id: str, at: Any,
    no_stage: str,
) -> bool:
    """Write the move that the sync saw, in the transaction of the record. True
    when it wrote one.

    *no_stage* is the name of the stage of a record with none. Into it or out
    of it is no move. A row of the same record, time and stage is the same
    move, so it stays alone. The dwell is the time since the row before.

    ⚠️ **A log that fails never stops the sync of the record.** It runs in a
    savepoint of its own, and it logs the kind, the id and the class of the
    error. The history job finds the move later.
    """
    try:
        async with savepoint(db):
            row = (await db.execute(text(
                "INSERT INTO crm_status_changes (organization_id, entity_type, entity_id, "
                "from_status, to_status, changed_by, changed_at, dwell_seconds, event, "
                "pipeline_id, from_status_id, to_status_id, to_kind, origin) "
                "SELECT n.organization_id, :kind, CAST(:id AS uuid), o.name, n.name, :actor, "
                "CAST(:at AS timestamptz), "
                # GREATEST ignores a NULL, so a record with no row before needs the CASE.
                "(SELECT CASE WHEN max(c.changed_at) IS NOT NULL THEN GREATEST(0, "
                " EXTRACT(EPOCH FROM CAST(:at AS timestamptz) - max(c.changed_at))::bigint) "
                " END FROM crm_status_changes c "
                " WHERE c.organization_id = n.organization_id AND c.entity_type = :kind "
                " AND c.entity_id = CAST(:id AS uuid)), "
                "'move', CAST(:pipeline AS uuid), o.id, n.id, n.type, :origin "
                f"FROM {entity.status_table} o JOIN {entity.status_table} n "
                "ON n.organization_id = o.organization_id AND n.id = CAST(:new AS uuid) "
                "WHERE o.organization_id = CAST(:org AS uuid) AND o.id = CAST(:old AS uuid) "
                "AND o.id <> n.id AND o.name <> :none AND n.name <> :none "
                "AND NOT EXISTS (SELECT 1 FROM crm_status_changes c "
                " WHERE c.organization_id = n.organization_id AND c.entity_type = :kind "
                " AND c.entity_id = CAST(:id AS uuid) AND c.event = 'move' "
                " AND c.changed_at = CAST(:at AS timestamptz) AND c.to_status_id = n.id) "
                "RETURNING id"
            ), {
                "org": organization_id, "kind": ENTITY_TYPES[entity.slug], "id": record_id,
                "actor": MIRROR_ACTOR, "at": at, "pipeline": pipeline_id,
                "old": old_status_id, "new": new_status_id, "origin": ORIGIN_MIRROR,
                "none": no_stage,
            })).fetchone()
            return row is not None
    except Exception as exc:  # the record matters more than its log
        _log.warning("crm.journey.mirror_move_failed", entity_type=ENTITY_TYPES[entity.slug],
                     record_id=record_id, error_class=type(exc).__name__)
        return False


async def fold_mirror_stage(
    db: Any, entity: Entity, organization_id: str, keep_id: str, drop_id: str,
) -> None:
    """Take back the moves that the rename of a stage made.

    A record can carry the new name of a stage before the sync reads the new
    list. The record then goes to a stage of its own, and the sync saw a move.
    The list later folds that stage into the old one
    (``core.merge_status_from_source``), and this does the same to the log. A
    move of a stage to itself goes. Only the rows of the sync change.
    """
    await assert_writable(db, organization_id, "crm_status_changes")
    bound = {"org": organization_id, "kind": ENTITY_TYPES[entity.slug],
             "origin": ORIGIN_MIRROR, "keep": keep_id, "drop": drop_id}
    mine = ("organization_id = CAST(:org AS uuid) AND entity_type = :kind "
            "AND origin = :origin")
    await db.execute(text(
        "UPDATE crm_status_changes SET from_status_id = CASE WHEN from_status_id = "
        "CAST(:drop AS uuid) THEN CAST(:keep AS uuid) ELSE from_status_id END, "
        "to_status_id = CASE WHEN to_status_id = CAST(:drop AS uuid) "
        "THEN CAST(:keep AS uuid) ELSE to_status_id END "
        f"WHERE {mine} AND CAST(:drop AS uuid) IN (from_status_id, to_status_id)"
    ), bound)
    await db.execute(text(
        f"DELETE FROM crm_status_changes WHERE {mine} "
        "AND from_status_id = CAST(:keep AS uuid) AND to_status_id = CAST(:keep AS uuid)"
    ), bound)


async def mirror_moves_of(db: Any, organization_id: str, deal_ids: list[str]) -> dict[str, list[str]]:
    """The ids of the moves that the sync saw, for each deal that has one."""
    out: dict[str, list[str]] = {}
    for row in (await db.execute(text(
        "SELECT id, entity_id FROM crm_status_changes "
        "WHERE organization_id = CAST(:org AS uuid) AND entity_type = 'deal' "
        "AND origin = :origin AND entity_id = ANY(CAST(:ids AS uuid[])) ORDER BY id"
    ), {"org": organization_id, "origin": ORIGIN_MIRROR, "ids": deal_ids})).fetchall():
        out.setdefault(str(row.entity_id), []).append(str(row.id))
    return out


async def lock_mirror_deals(
    db: Any, organization_id: str, seen: dict[str, tuple[str, list[str]]],
) -> set[str]:
    """Of the deals of *seen* (id to its stage and its moves of the sync, before
    the call to Zoho): the ones that are the same now. It locks them until the
    commit, so the sync writes no move of them in between. It waits for no lock,
    so a deal that the sync holds is not in the answer.
    """
    rows = (await db.execute(text(
        "SELECT r.id, s.name AS stage FROM crm_deals r "
        "JOIN crm_deal_statuses s ON s.id = r.status_id "
        "WHERE r.organization_id = CAST(:org AS uuid) AND r.id = ANY(CAST(:ids AS uuid[])) "
        "FOR UPDATE OF r SKIP LOCKED"
    ), {"org": organization_id, "ids": list(seen)})).fetchall()
    # Not in the statement above: its snapshot is older than its lock.
    moves = await mirror_moves_of(db, organization_id, [str(r.id) for r in rows])
    return {str(r.id) for r in rows
            if (r.stage, moves.get(str(r.id), [])) == seen[str(r.id)]}


async def drop_mirror_moves(db: Any, organization_id: str, deal_ids: list[str]) -> int:
    """Delete the moves that the sync saw, of deals whose whole Zoho history
    takes their place in this transaction. One real move is one row."""
    if not deal_ids:
        return 0
    await assert_writable(db, organization_id, "crm_status_changes")
    return len((await db.execute(text(
        "DELETE FROM crm_status_changes WHERE organization_id = CAST(:org AS uuid) "
        "AND entity_type = 'deal' AND origin = :origin "
        "AND entity_id = ANY(CAST(:ids AS uuid[])) RETURNING id"
    ), {"org": organization_id, "origin": ORIGIN_MIRROR, "ids": deal_ids})).fetchall())


#: The most rows of the stage log that :func:`stage_log` reads for one record.
STAGE_LOG_MOST = 500


async def stage_log(db: Any, entity: Entity, record_id: str) -> tuple[list[Any], bool]:
    """The newest :data:`STAGE_LOG_MOST` rows of the stage log of one record, the
    oldest first (CRX 5a), and whether an older row exists. Of two rows at one
    instant, the entry row comes first, as in ``funnel.py``."""
    rows = list((await db.execute(
        text(
            "SELECT event, origin, changed_at, from_status, to_status, "
            "from_status_id, to_status_id, to_kind FROM crm_status_changes "
            "WHERE organization_id = CAST(:org AS uuid) "
            "AND entity_type = :entity_type AND entity_id = CAST(:id AS uuid) "
            f"ORDER BY changed_at DESC, (event <> '{EVENT_ENTERED}') DESC, id DESC "
            "LIMIT :most"
        ),
        {"org": current_tenant(), "entity_type": ENTITY_TYPES[entity.slug],
         "id": record_id, "most": STAGE_LOG_MOST + 1},
    )).fetchall())
    return rows[:STAGE_LOG_MOST][::-1], len(rows) > STAGE_LOG_MOST


# ── Status transitions ──────────────────────────────────────────────────────

async def _dwell_since(db: Any, entity: Entity, record: Any) -> Any:
    """When the record entered the status it is leaving.

    Deals carry ``status_changed_at`` (§3.4's stage-age clock) and answer this
    without a query. Leads have no such column by design, so the answer comes
    from the change log itself, falling back to ``created_at`` for the very
    first transition. Both paths mean the same thing: dwell is time-in-status,
    not time-since-creation.

    The entry row of a lead counts here, on purpose (CRX 4a): it is the newest
    row until the first move, and it holds the time the lead came in. The entry
    row of the backfill does not (CRX 4a-b): it holds a date of another system,
    so the backfill changes no dwell.
    """
    stamped = getattr(record, "status_changed_at", None)
    if stamped is not None:
        return stamped
    last = (await db.execute(
        text(
            "SELECT max(changed_at) FROM crm_status_changes "
            "WHERE entity_type = :entity_type "
            "AND entity_id = CAST(:entity_id AS uuid) "
            "AND origin IS DISTINCT FROM :backfill"
        ),
        {"entity_type": ENTITY_TYPES[entity.slug], "entity_id": str(record.id),
         "backfill": ORIGIN_BACKFILL},
    )).scalar()
    return last or getattr(record, "created_at", None)


async def apply_status_transition(
    db: Any,
    entity: Entity,
    record: Any,
    *,
    new_status_id: str,
    patch: dict[str, Any],
    actor_email: str,
    moved: list[dict[str, Any]] | None = None,
    custom: CustomMerge | None = None,
    chosen: bool = True,
) -> dict[str, Any]:
    """Move a lead or deal into a new status. Returns the column updates to apply.

    Three effects, always, in this order:

    1. a ``crm_status_changes`` row carrying ``from``/``to``/``changed_by`` and
       the ``dwell_seconds`` the record spent in the status it is leaving. An
       org on ``CRM_JOURNEY_LOG_ORGS`` also gets the pipeline, both stage ids
       and the kind of the new stage (:func:`_move_ids`);
    2. a ``status_change`` activity, so the move shows up in the timeline
       alongside the notes and calls that explain it;
    3. the record's own ``status_changed_at`` re-stamped (deals only — leads
       have no stage-age clock).

    Refuses (422) a move into a ``lost``-type status with no lost reason: "why
    did we lose it" is the whole reason the lost vocabulary exists, and a
    nullable column with no gate collects blanks. Entering ``won``/``lost``
    stamps ``closed_at``; a deal with a NULL probability inherits the new
    status's default.

    The caller merges the returned dict into its own single UPDATE, so a PATCH
    that changes status *and* other fields stays one statement.

    **CRX 4b (task 6060).** *moved* is a list that the caller owns. For a DEAL,
    the move adds one entry of ids (``pipeline_id``, ``from_stage_id``,
    ``to_stage_id``, ``to_kind``), whatever the journey-log flag says. The
    caller gives it to ``record_events.Staged.moves`` and sends after the
    commit. This function sends nothing. A lead move adds nothing.

    **CRX 9d (task 6150).** *custom* is the change of ``custom`` that the same
    PATCH makes. The entry rules read it, so a value of a field that the
    company made, sent with the move, meets the rule of the stage.

    *chosen* is False for a move that the server makes and no member chose:
    the conversion of a lead moves it to its won status (:func:`_stamp_converted`).
    D-CRM-13 gates the stage a caller CHOSE, so that move meets no entry rule.
    Before CRX 9d a lead status had no rule, so that conversion is the
    conversion of before. A rule on the won status would otherwise refuse every
    conversion of a lead that lacks the field.
    """
    if not entity.status_table:
        raise HTTPException(
            status_code=422, detail=f"{entity.slug} has no status pipeline.",
        )
    status = await require_row(db, entity.status_table, new_status_id, "Status")

    lost_reason = patch.get("lost_reason_id", getattr(record, "lost_reason_id", None))
    if status.type == "lost" and not lost_reason:
        raise HTTPException(
            status_code=422,
            detail=(
                f"'{status.name}' is a lost-type status: a lost_reason_id is "
                "required to move a record into it."
            ),
        )
    if chosen:
        _require_entry_fields(
            status, record, patch,
            rules=await entry_rules(db, entity, status), custom=custom,
        )

    previous_id = getattr(record, "status_id", None)
    previous = (
        await load_row(db, entity.status_table, str(previous_id))
        if previous_id else None
    )
    changed_at = now()
    since = await _dwell_since(db, entity, record)
    await insert_row(db, "crm_status_changes", {
        "entity_type": ENTITY_TYPES[entity.slug],
        "entity_id": str(record.id),
        "from_status": getattr(previous, "name", None),
        "to_status": status.name,
        "changed_by": actor_email,
        "changed_at": changed_at,
        "dwell_seconds": _dwell_seconds(since, changed_at),
        **_move_ids(record, patch, previous_id, status),
    })
    await record_activity(
        db,
        activity_type="status_change",
        created_by=actor_email,
        target_column=entity.activity_column,
        target_id=str(record.id),
        subject=f"{getattr(previous, 'name', None) or '—'} → {status.name}",
    )

    if moved is not None and entity.slug == "deals":
        moved.append({
            "pipeline_id": _id_or_none(
                patch.get("pipeline_id", getattr(record, "pipeline_id", None))),
            "from_stage_id": _id_or_none(previous_id),
            "to_stage_id": str(status.id),
            "to_kind": getattr(status, "type", None),
        })
    updates: dict[str, Any] = {"status_id": new_status_id}
    if has_column(entity, "status_changed_at"):
        updates["status_changed_at"] = changed_at
    if status.type in CLOSING_TYPES and has_column(entity, "closed_at"):
        updates["closed_at"] = changed_at
    if has_column(entity, "probability"):
        # Not `chosen`: that name is the parameter of a server move (CRX 9d).
        stated_probability = patch.get("probability", getattr(record, "probability", None))
        if stated_probability is None:
            # CRM-M3b: the win chance of the stage in the deal's pipeline.
            inherited = await entry_probability(
                db, status, patch.get("pipeline_id", getattr(record, "pipeline_id", None)),
            )
            if inherited is not None:
                updates["probability"] = inherited
    return updates


class _NoExistingRecord:
    """The "there is no stored row" shape :func:`_require_entry_fields` accepts.

    A distinct object rather than ``None``, because ``getattr(None, field,
    None)`` also answers ``None``: handing the gate ``None`` would make the
    CREATE path work by coincidence and read, forever after, as somebody having
    forgotten to pass the record. A caller that has no row has to SAY so.

    ``__slots__`` is empty on purpose — the sentinel is a module-level
    singleton, and one that could be given an attribute would be a global
    somebody could make answer a requirement.
    """

    __slots__ = ()

    def __repr__(self) -> str:  # pragma: no cover — a debugging aid
        return "NO_EXISTING_RECORD"


#: Pass as ``record`` when the write CREATES the row rather than moving one —
#: ``records._resolve_status`` is the only caller (WS-26h2 / D-CRM-13).
NO_EXISTING_RECORD = _NoExistingRecord()


@dataclass(frozen=True)
class EntryRule:
    """One field that a stage needs before a record may enter it (CRX 9d).

    *name* is what ``required_fields`` holds: a column, or ``custom.<key>``.
    *label* and *type* are the words and the input of a person. *default* is
    the default value of a field that the company made: a create fills an
    absent key with it, as ``field_studio.custom_for_create`` does.
    """

    name: str
    label: str
    type: str = "text"
    default: Any = None

    @property
    def custom_key(self) -> str | None:
        """The key in ``custom``, or None for a column."""
        if self.name.startswith(REQUIRED_CUSTOM_PREFIX):
            return self.name[len(REQUIRED_CUSTOM_PREFIX):]
        return None


@dataclass(frozen=True)
class EntryRules:
    """What one stage needs, as :func:`_require_entry_fields` reads it (CRX 9d).

    *words* is True for an org on ``CRM_STAGE_RULES_ORGS``: the refusal is then
    an object that names each field in plain words. Off the list, it is the
    sentence of before. *noun* is ``deal`` or ``lead``.
    """

    rules: tuple[EntryRule, ...]
    words: bool = False
    noun: str = "deal"


def _rules_of_before(status: Any) -> EntryRules:
    """The rule of before CRX 9d: the names of the stage row, with no
    ``custom.<key>``. Such a name is stored only on the flag, and off it the
    name stops acting, so a flip back gives each answer of before."""
    names = getattr(status, "required_fields", None) or []
    return EntryRules(tuple(
        EntryRule(name, name) for name in names
        if not str(name).startswith(REQUIRED_CUSTOM_PREFIX)
    ))


async def entry_rules(db: Any, entity: Entity, status: Any) -> EntryRules:
    """The fields that *status* needs before a record of *entity* enters it.

    The one reader of the rules for both call sites of the gate (CRX 9d). Off
    ``CRM_STAGE_RULES_ORGS`` it runs no SQL. A deal stage then needs its plain
    columns, as before, and a lead status needs nothing, as before.

    On the list, each name gets its words. A ``custom.<key>`` reads the fields
    of this org, once, and only when the stage names one. ⚠️ A field that is
    gone or retired is no rule: no write can fill it (``custom_for_patch``
    refuses a retired key), so a rule on it would close the lane for ever. The
    admin write refuses such a name, and this keeps an older rule from
    blocking a lane after its field was retired.
    """
    lead = entity.status_table == "crm_lead_statuses"
    if not stage_rules_allowed(current_tenant()):
        return EntryRules(()) if lead else _rules_of_before(status)
    names = [str(n) for n in (getattr(status, "required_fields", None) or [])]
    if not names:
        return EntryRules((), words=True, noun="lead" if lead else "deal")
    words = REQUIREABLE_FIELD_WORDS.get(entity.status_table or "", {})
    fields = (
        await load_custom_fields(db, entity.slug)
        if any(n.startswith(REQUIRED_CUSTOM_PREFIX) for n in names) else {}
    )
    rules: list[EntryRule] = []
    for name in names:
        if name.startswith(REQUIRED_CUSTOM_PREFIX):
            field = fields.get(name[len(REQUIRED_CUSTOM_PREFIX):])
            if field is None or field.retired:
                continue
            rules.append(EntryRule(name, field.label, field.type, field.default_value))
        else:
            label, kind = words.get(name, (name, "text"))
            rules.append(EntryRule(name, label, kind))
    return EntryRules(tuple(rules), words=True, noun="lead" if lead else "deal")


def _custom_after(record: Any, custom: Any) -> dict[str, Any]:
    """The ``custom`` object that the write LEAVES (CRX 9d): the stored object,
    then the change of the same request. A :class:`CustomMerge` is a PATCH
    (``put`` and ``drop``). A plain dict is the body of a create, which has no
    stored object."""
    stored = (
        {} if record is NO_EXISTING_RECORD
        else from_jsonb(getattr(record, "custom", None))
    )
    after = dict(stored) if isinstance(stored, dict) else {}
    if isinstance(custom, CustomMerge):
        after.update(custom.put)
        for key in custom.drop:
            after.pop(key, None)
    elif isinstance(custom, dict):
        after.update(custom)
    return after


def _joined(words: list[str]) -> str:
    """``A``, ``A and B``, ``A, B and C``."""
    if len(words) < 2:
        return "".join(words)
    return f"{', '.join(words[:-1])} and {words[-1]}"


def _require_entry_fields(
    status: Any, record: Any | _NoExistingRecord, patch: dict[str, Any],
    *, rules: EntryRules | None = None, custom: Any = None,
) -> None:
    """WS-26h — 422 unless the deal carries everything the TARGET stage demands.

    The generalisation of the lost-reason rule directly above, and deliberately
    shaped the same way: refused **before** any of the transition's three
    effects, naming what is missing, and satisfied by the SAME PATCH that moves
    the record. "Move it and fill this in" would be two requests, and the half
    that lands is the one that moved the deal.

    Three properties worth stating, because each is a decision:

    **Entry-only.** This is reached from :func:`apply_status_transition`, which
    ``records.py`` calls only when a body actually moves ``status_id``. A deal
    already sitting in a stage it no longer satisfies is never blocked from
    being edited — including from being edited towards satisfying it. A rule
    that made a lane un-editable would be a lock, and §5.1 chose visibility
    over locks.

    **The patch counts.** ``patch`` is the caller's own body, so
    ``{"status_id": …, "amount": 400000}`` satisfies an ``amount`` requirement
    in one statement. Read through the same "payload, else row" idiom
    ``admin._effective`` uses, for the same reason: what matters is the state
    the write LEAVES, not what was stored a moment ago. On a CREATE there is no
    row to fall back to, which is a case the caller STATES by passing
    :data:`NO_EXISTING_RECORD` rather than one this function infers.

    **Empty is not missing-but-fine.** ``""`` and ``0`` are treated
    differently on purpose: a blank string is an unfilled text box, while a
    genuine zero ``amount`` is a number somebody typed. Only ``None`` and
    blank/whitespace text count as absent.

    Stages with no requirements — every stage until somebody sets one —
    return immediately.

    **CRX 9d (task 6150).** *rules* comes from :func:`entry_rules`, the one
    reader of what a stage needs. None is the rule of before, read off the
    stage row (a direct call, as the tests make). On ``CRM_STAGE_RULES_ORGS`` a
    lead status needs fields too, a name may be ``custom.<key>``, and the
    refusal is ``{"code": "stage_needs_fields", "message", "fields"}``: the
    message names each field in plain words, and each row of ``fields`` holds
    ``name`` (the words), ``key`` and ``type``. A chat reads the message and
    the names (``acb_common.tool_refusals.safe_detail``), and the move dialog
    reads the rows. *custom* is the change of ``custom`` of the same request
    (a :class:`CustomMerge` on a PATCH, the body dict on a create), so a value
    sent with the move counts. On a create, a key that the body leaves out
    takes the default of its field. Off the list, each refusal is the
    sentence of before.

    ⚠️ **CREATE reaches this gate from ONE of its THREE paths, and the other
    two must stay open** (WS-26h2, and the rule is **D-CRM-13**: entry
    requirements gate the stage a caller CHOSE, never the stage the server
    DEFAULTED to — a deal in the default lane has claimed nothing yet, so
    demanding proof of progress to enter it is a category error).

    1. ``POST /crm/<entity>`` **with an explicit ``status_id``** →
       ``records._resolve_status`` calls this with :data:`NO_EXISTING_RECORD`.
       **Gated.** Creating straight into a late stage by API *is* a claim.
    2. ``POST /crm/<entity>`` with **no** ``status_id`` (the server defaults the
       lane), and the convert path's :func:`_create_deal`, which always calls
       ``load_default_status`` and has no ``status_id`` field at all →
       **ungated, deliberately.** ``QuickCreateModal`` sends no stage and
       ``ConvertModal`` offers no organization picker, so gating the defaulted
       lane would 422 quick-create and *every* lead conversion the moment an
       owner put a requirement on it — which ``admin.py`` permits unrestricted.
    3. ``import_zoho.apply_record`` → ``core.upsert_by_zoho_id``, reached by the
       backfill route **and by ``sync_zoho.pull_phase`` — the ENABLED 600s
       production loop** → **ungated, and it must stay that way.** It builds its
       own ``INSERT … ON CONFLICT (organization_id, zoho_id)`` and calls neither
       ``core.insert_row`` nor ``records.create_record``. A pulled deal carries
       whatever stage Zoho has it in and owes nothing to a requirement set here
       afterwards; a gate on that path would start refusing rows from the live
       upstream tenant on the next cycle after any settings-grid save, which is
       an OWNER-GATE change to a running loop (``work_plan.md`` §6 WS-26 (a)).
       ``test_crm_pipeline.py`` fences this **twice**, both over the AST of
       ``routes/crm/*.py``: the gate's call sites are exactly ``pipeline.py`` +
       ``records.py`` (aliases and module-attribute forms resolved; a comment
       naming it is not a call), and no static call path from
       ``sync_zoho.pull_phase`` / ``import_zoho.apply_module`` reaches it. The
       second fence is the load-bearing one — routing ``apply_record`` through
       ``records._resolve_status`` adds no call site at all, and this function
       is reached with ``chosen`` truthy because ``apply_record`` already sets
       ``values["status_id"]`` itself.

    ⚠️ This paragraph previously said CREATE was not gated **at all** and
    counted the ungated create paths as **two**. Both were wrong — path 3 was
    missing. Corrected under WS-26h2; the same undercount in ``crm_app.md`` was
    struck in the commit that recorded D-CRM-13.
    """
    if record is None:
        # Not defensive noise: `getattr(None, field, None)` answers None for
        # every field, so a miswired caller would silently refuse a move it
        # should have allowed. "No row" has a name; None means somebody lost
        # the record on the way here.
        raise TypeError(
            "_require_entry_fields takes a record or NO_EXISTING_RECORD, "
            "never None."
        )

    def stated(field: str) -> Any:
        """"Payload, else row" — with "there is no row" as a stated case."""
        if field in patch:
            return patch[field]
        if record is NO_EXISTING_RECORD:
            return None
        return getattr(record, field, None)

    checked = rules if rules is not None else _rules_of_before(status)
    if not checked.rules:
        return
    after: dict[str, Any] | None = None

    def blank(rule: EntryRule) -> bool:
        nonlocal after
        key = rule.custom_key
        if key is None:
            return _is_blank(stated(rule.name))
        if after is None:
            after = _custom_after(record, custom)
        if key in after:
            return is_empty(after[key])
        # A create fills an absent key with the default of its field.
        return record is not NO_EXISTING_RECORD or is_empty(rule.default)

    missing = [rule for rule in checked.rules if blank(rule)]
    if not missing:
        return
    if not checked.words:
        raise HTTPException(
            status_code=422,
            detail=(
                f"'{status.name}' requires {[rule.name for rule in missing]} "
                "before a deal can enter it. Send the missing field(s) in the "
                "same request."
            ),
        )
    noun = checked.noun
    raise HTTPException(status_code=422, detail={
        "code": STAGE_NEEDS_FIELDS,
        "message": (
            f"{status.name} needs {_joined([rule.label for rule in missing])} "
            f"before a {noun} can enter it. Fill them in, then move the {noun} "
            "again."
        ),
        "fields": [
            {"name": rule.label, "key": rule.name, "type": rule.type}
            for rule in missing
        ],
    })


#: The code of a refused move whose stage needs a field (CRX 9d). The move
#: dialog of the board opens on it.
STAGE_NEEDS_FIELDS = "stage_needs_fields"


def _is_blank(value: Any) -> bool:
    """Absent for the purposes of an entry requirement.

    ``0`` and ``False`` are values; ``None`` and whitespace-only text are not.
    A plain falsiness test here would let a stage requiring ``amount`` refuse a
    genuine ₹0 deal, which is a real thing a pipeline holds.
    """
    if value is None:
        return True
    return isinstance(value, str) and not value.strip()


def _dwell_seconds(since: Any, changed_at: Any) -> int | None:
    """Seconds between two instants, or None when we cannot honestly say.

    Returns None rather than 0 for the first transition: zero is a measurement
    and "we have no earlier timestamp" is not one.
    """
    if since is None:
        return None
    try:
        return max(0, int((changed_at - since).total_seconds()))
    except TypeError:
        # A naive/aware mismatch means the stored value cannot be compared to
        # our clock. An unusable dwell is better recorded as absent than as 0.
        return None


# ── The board ───────────────────────────────────────────────────────────────
#
# ⚠️ ``WEIGHTED_SQL`` used to be defined here. It moved to ``core.py`` beside
# ``WEIGHTED_TYPES`` when WS-26g's reports became its second consumer: the
# formula is read out of the statement text by ``_crm_fakes._WEIGHTED_SUM_RE``
# precisely so a drifted copy changes the tests' answer, and a second copy is
# exactly what defeats that. It is still importable from this module (it is in
# this namespace), so no existing caller had to move.


#: The lane predicate of every deal read on the board. The held-stage read
#: rebinds it to each stage row, so it keeps every other filter.
_LANE_SQL = "status_id = CAST(:status_id AS uuid)"


class PipelineLane(BaseModel):
    status: StatusModel
    rows: list[dict]
    #: Deals of every currency. A count is not an amount.
    count: int
    #: ``amount`` and ``weighted`` are in :attr:`currency` ONLY (the primary
    #: one: INR first, then code order). The other currencies of the lane sit
    #: in :attr:`others`, empty for a lane of one currency (task 887).
    currency: str = DEFAULT_CURRENCY
    amount: float
    #: Sum of amount * probability/100 over this lane — 0 on a lane whose type is
    #: not in ``WEIGHTED_TYPES``, because won revenue is closed and a lost or
    #: on-hold deal forecasts nothing (D-CRM-10).
    weighted: float = 0.0
    #: The stage's place in the chosen pipeline. ``None`` with no
    #: ``?pipeline_id=``, and for a stage the pipeline does not list that still
    #: holds its deals. The board orders its columns with it (``lib/board.ts``).
    pipeline_position: int | None = None
    others: list[MoneyTotals] = []


class PipelineResponse(BaseModel):
    lanes: list[PipelineLane]


#: ``?card_sort=`` → the order of the cards inside a lane (WS-53 CRM-X3). The
#: ``Literal`` on the route is the allowlist, so any other value is a 422.
#: Each value names the inner order and the outer one that
#: :func:`core.project_joined` re-applies over ``base``.
CardSort = Literal[
    "stage_age", "recently_changed", "close_date", "amount", "next_activity",
]
_CARD_ORDERS: dict[str, tuple[str, str]] = {
    "stage_age": (
        "status_changed_at DESC NULLS LAST, id DESC",
        "base.status_changed_at DESC NULLS LAST, base.id DESC",
    ),
    # CRM-U14: "Recently changed" is the provider's edit time, else our own.
    "recently_changed": (
        "COALESCE(ext_modified_at, updated_at) DESC NULLS LAST, id DESC",
        "COALESCE(base.ext_modified_at, base.updated_at) DESC NULLS LAST, base.id DESC",
    ),
    "close_date": (
        "expected_close_date ASC NULLS LAST, id DESC",
        "base.expected_close_date ASC NULLS LAST, base.id DESC",
    ),
    "amount": (
        "amount DESC NULLS LAST, id DESC",
        "base.amount DESC NULLS LAST, base.id DESC",
    ),
    "next_activity": (
        "next_at ASC NULLS LAST, crm_deals.id DESC",
        "base.next_at ASC NULLS LAST, base.id DESC",
    ),
}

#: The lane read's ``next_at``: the smallest instant of the next-activity
#: rule for this deal (``core.NEXT_ACTIVITY_SQL``). One rule, so the order of
#: a lane and the chip on each card cannot disagree.
_NEXT_AT_COLUMN = (
    f"(SELECT min({NEXT_AT_SQL}) FROM crm_activities a "
    f"WHERE a.deal_id = crm_deals.id AND {NEXT_ACTIVITY_SQL}) AS next_at"
)


#: The lane rows carry the effective and the source values (CRM-C3, §20.6
#: item 6). So ``stage_probability`` below binds the effective probability.
#: A held stage, which the pipeline does not list, reads its stage row.
_STAGE_COLUMNS = EFFECTIVE_STATUS_COLUMNS["crm_deal_statuses"]


def _lane_select(card_sort: str) -> str:
    """The SELECT list of a lane read. Only ``next_activity`` adds ``next_at``."""
    if card_sort == "next_activity":
        return f"crm_deals.*, {_NEXT_AT_COLUMN}"
    return "*"


async def _board_lanes(
    db: Any, pipeline_id: str | None, where: str, params: dict[str, Any],
) -> list[Any]:
    """The stage rows of the board.

    With a pipeline: its listed stages (each with ``pipeline_position``), then
    each stage it does not list that holds a deal under ``where``. ``where``
    must already hold EVERY filter, because the held read rebinds its lane
    predicate to the stage row and keeps the rest with the same binds.
    Without a pipeline: every stage.

    CRM-M3b: a listed stage carries the win chance and the warning days of
    its membership of the pipeline. Without a pipeline, each stage carries
    those of the default deal pipeline (``core.read_deal_stages``).
    """
    if not pipeline_id:
        return await read_deal_stages(db)
    listed = (await db.execute(
        text(
            f"SELECT {PIPELINE_STAGE_COLUMNS}, ps.position AS pipeline_position "
            "FROM crm_deal_statuses s "
            "JOIN crm_pipeline_stages ps ON ps.status_id = s.id "
            "WHERE ps.pipeline_id = CAST(:pipeline_id AS uuid) "
            "ORDER BY ps.position, s.name"
        ),
        {"pipeline_id": pipeline_id},
    )).fetchall()
    held = where.replace(_LANE_SQL, "status_id = s.id", 1)
    extra = (await db.execute(
        text(
            f"SELECT {_STAGE_COLUMNS} FROM crm_deal_statuses s "
            "WHERE NOT EXISTS (SELECT 1 FROM crm_pipeline_stages ps "
            "WHERE ps.pipeline_id = CAST(:pipeline_id AS uuid) "
            "AND ps.status_id = s.id) "
            f"AND EXISTS (SELECT 1 FROM crm_deals WHERE {held}) "
            "ORDER BY s.position, s.name"
        ),
        params,
    )).fetchall()
    return [*listed, *extra]


@router.get("/pipeline", response_model=PipelineResponse)
async def get_pipeline(
    owner: str | None = None,
    per_lane: int = Query(50, ge=1, le=MAX_PAGE_SIZE),
    pipeline_id: str | None = None,
    source: str | None = None,
    created_from: str | None = None,
    created_to: str | None = None,
    updated_from: str | None = None,
    updated_to: str | None = None,
    close_from: str | None = None,
    close_to: str | None = None,
    card_sort: CardSort = "stage_age",
    q: str | None = None,
    lane_status_id: str | None = None,
    # Annotated keeps the default a real 0 when a test calls the route directly.
    lane_offset: Annotated[int, Query(ge=0)] = 0,
    user: UserContext = Depends(get_current_user),
    request: Request = None,  # type: ignore[assignment]
) -> PipelineResponse:
    """Deals grouped by status — the kanban read.

    Lanes are ``crm_deal_statuses`` ordered by ``position``, so an empty lane
    still renders (a kanban that hides its empty columns is a list). Count, ₹
    total and ₹ weighted are aggregated over the WHOLE lane, not over the page
    of rows returned, or the header would lie about a lane with more than
    ``per_lane`` deals in it.

    **``?pipeline_id=``** (WS-53 CRM-Q2) shows one pipeline. The lanes are its
    stages in its own order, and the deals are the ones that name it. With no
    ``pipeline_id`` the board is the whole organization, as it always was.

    **The filters of a list** (WS-53 CRM-Q8) narrow the board too: ``owner``
    (``me`` is the caller), ``source``, the date ranges, and
    ``custom.<key>=<value>``. They are the same code as the list route's
    (``core.extra_filters``), so a view that filters a list filters the board.

    **``?q=``** (CRM-X1) is the search of the lists. It is the same predicate
    (``core.search_where``), so it narrows every lane, its count and its
    totals, as the other filters do.

    **``?lane_status_id=`` + ``?lane_offset=``** read the next page of ONE
    lane ("Show more"). The answer holds that lane only, with the same
    filters, order and totals as the full board. Totals never change with the
    offset. The card sorts end in ``id DESC``, so pages have no gap and no
    repeat.

    **No deal disappears.** A deal of the pipeline can sit in a stage that the
    pipeline does not list (a mirrored Zoho stage that left the pipeline). That
    stage is a lane too while it holds a deal under ALL the filters above
    (:func:`_board_lanes`). So the lane counts add up to the deals of the
    pipeline. The board places each lane by its own order rule
    (``lib/board.ts`` ``orderLanes``), so a held lane can sit between listed
    ones. This payload order is not that order.

    **The next activity** (WS-53 CRM-X3). Each card carries
    ``next_activity``, read in ONE statement after the lane loop
    (``core.attach_next_activity``), whatever the count of lanes and cards.
    ``?card_sort=next_activity`` orders each lane soonest first, then the
    cards with none. The sort changes the order of ``rows`` and nothing else:
    the lane aggregates do not read it.

    **A NUL is a 422** (CRM-Q25c fix round). ``owner``, ``source`` and
    ``custom.<key>`` reach SQL as bound text, and Postgres text holds no NUL.
    The one guard, ``records.refuse_nul``, runs before any SQL. It is
    imported here, because ``records`` imports this module.
    """
    from gateway.routes.crm.records import refuse_nul

    if request is not None:
        refuse_nul(request.query_params.multi_items())
    async with _tenant_session() as db:
        params: dict[str, Any] = {}
        where = _LANE_SQL
        wanted: str | None = None
        if pipeline_id:
            wanted = checked_uuid(pipeline_id, "pipeline_id")
            # CRM-M4a: the board of a deal pipeline only.
            await require_deal_pipeline(db, wanted)
            where += " AND " + pipeline_scope_sql(
                await pipeline_takes_unset(db, wanted),
            )
            params["pipeline_id"] = wanted
        owner = resolve_owner(owner, user)
        if owner:
            where += " AND lower(owner_email) = :owner"
            params["owner"] = owner.strip().lower()
        if source:
            where += " AND source = :source"
            params["source"] = source
        # HRD-18a: the related names, read once for every lane.
        search_clause, search_params = search_where(
            DEALS, q, related=await related_hits(db, DEALS, q),
        )
        if search_clause:
            where += f" AND {search_clause}"
            params.update(search_params)
        more_where, more_params = await extra_filters(
            db, DEALS, ExtraFilterInput(
                created_from=created_from, created_to=created_to,
                updated_from=updated_from, updated_to=updated_to,
                close_from=close_from, close_to=close_to,
                custom=tuple(custom_pairs(request.query_params if request else None)),
                # CRX 11a: the place filters of the list narrow the board too.
                place=tuple(place_pairs(request.query_params if request else None)),
            ),
        )
        for clause in more_where:
            where += f" AND {clause}"
        params.update(more_params)
        # ⚠️ After the LAST filter: the held-lane read reuses `where` whole.
        lanes = await _board_lanes(db, wanted, where, params)
        if lane_status_id:
            only = checked_uuid(lane_status_id, "lane_status_id")
            lanes = [lane for lane in lanes if str(lane.id) == only]

        inner_order, outer_order = _CARD_ORDERS[card_sort]
        read: list[tuple[Any, Any, list[dict[str, Any]]]] = []
        for lane in lanes:
            scope = {
                **params,
                "status_id": str(lane.id),
                # The lane's own default is the inheritance fallback, bound
                # rather than interpolated like every other caller value here.
                "stage_probability": int(getattr(lane, "probability", 0) or 0),
            }
            # ONE grouped read of the WHOLE lane: a row for each currency
            # (HANDOFF H-333, task 887). The app holds no exchange rate, so no
            # figure adds two currencies. The count adds the counts of every
            # currency. Two statements for each lane at any number of codes.
            found = (await db.execute(
                text(
                    f"SELECT {CURRENCY_SQL} AS currency, count(*) AS count, "
                    f"COALESCE(SUM(amount), 0) AS amount, {WEIGHTED_SQL} "
                    f"FROM crm_deals WHERE {where} GROUP BY {CURRENCY_SQL}"
                ),
                scope,
            )).fetchall()
            by_code = {normalise_currency(getattr(r, "currency", None)): r for r in found}
            sums: list[tuple[str, Any]] = [
                (code, by_code[code])
                for code in ordered_currencies(by_code) or [DEFAULT_CURRENCY]
                if code in by_code
            ] or [(DEFAULT_CURRENCY, None)]
            agg = (sum(int(getattr(row, "count", 0) or 0) for _, row in sums), sums)
            inner = (
                f"SELECT {_lane_select(card_sort)} FROM crm_deals WHERE {where} "
                f"ORDER BY {inner_order} LIMIT :limit OFFSET :offset"
            )
            rows = (await db.execute(
                # Cards print the account name; the board must not make the
                # browser join a paged organization list to render them
                # (WS-26c dw 2).
                text(project_joined(DEALS, inner, outer_order)),
                {**scope, "limit": per_lane, "offset": lane_offset},
            )).fetchall()
            wired = [row_to_dict(r, DealModel) for r in rows]
            await attach_ext_urls(db, DEALS.table, wired)
            read.append((lane, agg, wired))

        # ONE read of the next activities for every card of every lane, after
        # the loop (CRM-X3). Inside the loop it would be one for each lane.
        await attach_next_activity(
            db, DEALS, [row for _, _, wired in read for row in wired],
        )
        out: list[PipelineLane] = []
        for lane, (total, sums), wired in read:
            # The open/ongoing restriction is applied per LANE rather than
            # inside the SUM: a lane IS one status, so the filter is a
            # property of the lane and expressing it in the predicate would
            # be a WHERE clause that is either always true or always false.
            weighted_lane = getattr(lane, "type", "open") in WEIGHTED_TYPES
            money = [
                MoneyTotals(
                    currency=code,
                    amount=float(getattr(row, "amount", 0) or 0),
                    weighted=(
                        float(getattr(row, "weighted", 0) or 0)
                        if weighted_lane else 0.0
                    ),
                )
                for code, row in sums
            ]
            out.append(PipelineLane(
                status=status_wire(lane),
                rows=wired,
                count=total,
                currency=money[0].currency,
                amount=money[0].amount,
                weighted=money[0].weighted,
                others=money[1:],
                pipeline_position=getattr(lane, "pipeline_position", None),
            ))
        return PipelineResponse(lanes=out)


# ── Lead → deal conversion ──────────────────────────────────────────────────

class ConvertDeal(BaseModel):
    """The optional deal overrides a caller may supply to ``/convert``."""

    name: str | None = None
    amount: float | None = None
    currency: str | None = None
    expected_close_date: str | None = None
    owner_email: str | None = None
    next_step: str | None = None
    description: str | None = None


class ConvertRequest(BaseModel):
    #: Caller-chosen matches, resolved by the convert modal (§5 surface 4).
    #: Absent means "work it out": email for the contact, exact name for the org.
    contact_id: str | None = None
    company_id: str | None = None
    deal: ConvertDeal | None = None
    #: The pipeline of the board the convert started from (CRM-M3). None: the
    #: deal pipeline that the lead's pipeline feeds (CRM-M4b), else the default.
    pipeline_id: str | None = None


class SkippedValue(BaseModel):
    """A lead value that the conversion mapping did not copy (CRM-C6a)."""

    #: ``contact``, ``company`` or ``deal``.
    entity: str
    source_key: str
    target_key: str | None = None
    #: ``option_inactive``, ``target_retired``, ``target_missing``,
    #: ``type_mismatch``, ``invalid_value`` or ``record_has_value``.
    reason: str
    message: str


class ConvertResponse(BaseModel):
    lead: dict
    contact: dict | None = None
    organization: dict | None = None
    deal: dict
    #: The lead values that the conversion mapping did not copy (CRM-C6a).
    skipped: list[SkippedValue] = []


@router.post("/leads/{lead_id}/convert", response_model=ConvertResponse)
async def convert_lead(
    lead_id: str,
    body: ConvertRequest | None = None,
    user: UserContext = Depends(get_current_user),
) -> ConvertResponse:
    """Turn a lead into contact + organization + deal (§3.7).

    Converting a lead whose deal still exists is a **409**, not a second deal:
    the conversion stamps are provenance, and a lead that produced two deals
    cannot say which one it became. The guard keys on ``converted_deal_id``,
    not ``converted_at`` (B6): deleting the deal SET-NULLs the link, and the
    lead becomes convertible again instead of being stranded forever.
    """
    body = body or ConvertRequest()
    who = actor(user)
    staged = Staged()
    async with _tenant_session() as db:
        lead = await require_row(db, LEADS.table, lead_id, "Lead")
        await assert_writable(db, current_tenant(), LEADS, None, row=lead)
        if getattr(lead, "converted_deal_id", None) or (
            getattr(lead, "ext_source", None) and getattr(lead, "converted_at", None)
        ):
            raise HTTPException(
                status_code=409,
                detail="This lead has already been converted.",
            )

        # CRM-C6a: the mapped custom values. An empty plan when the flag does
        # not allow the org, so the conversion is the conversion of before.
        plan = await conversion_plan(db, lead, user.organization_id)
        skipped: list[dict[str, Any]] = []
        contact = await _resolve_contact(db, lead, body, plan, skipped)
        organization = await _resolve_organization(db, lead, body, plan, skipped)
        deal = await _create_deal(db, lead, body, contact, organization, who, plan)
        await staged.deal(db, deal)  # CRX 4b: sent after the commit
        # CRX 11a: the place of the lead goes to the contact and the company that
        # have none, so the deal reads it through its company. Off the flag, nothing.
        from gateway.routes.crm import places

        contact, organization = await places.carry(
            db, lead, [(CONTACTS, contact), (ORGANIZATIONS, organization)])
        # A value is skipped only for a record that the conversion has. A
        # lead with no company makes no company, and its company mapping does
        # nothing.
        for entity, record in (
            ("contact", contact), ("company", organization), ("deal", deal),
        ):
            if record is not None:
                skipped.extend(plan.skipped.get(entity, []))
        lead = await _stamp_converted(db, lead, contact, organization, deal, who)

        out = ConvertResponse(
            lead=row_to_dict(lead, LEADS.model),
            contact=(
                row_to_dict(contact, CONTACTS.model)
                if contact is not None else None
            ),
            organization=(
                row_to_dict(organization, ORGANIZATIONS.model)
                if organization is not None else None
            ),
            deal=row_to_dict(deal, DealModel),
            skipped=[SkippedValue(**s) for s in skipped],
        )
    await staged.send()  # after the commit, never before
    return out


async def _reuse(
    db: Any, plan: ConversionPlan, entity: str, table: str, row: Any,
    skipped: list[dict[str, Any]],
) -> Any:
    """A record that the conversion reuses: the map fills only its empty values
    (CRM-C6a). It never replaces a value that the record holds."""
    written, kept = await fill_existing(db, plan, entity, table, row)
    skipped.extend(kept)
    return written


async def _resolve_contact(
    db: Any, lead: Any, body: ConvertRequest, plan: ConversionPlan,
    skipped: list[dict[str, Any]],
) -> Any | None:
    """Caller's choice → email match → create. The one dedup rule is email.

    Matching is on ``lower(email)`` because an address is the same person in
    any casing, and the import will bring in both spellings of it.
    """
    if body.contact_id:
        chosen = await require_row(db, CONTACTS.table, body.contact_id, "Contact")
        return await _reuse(db, plan, "contact", CONTACTS.table, chosen, skipped)

    email = (getattr(lead, "email", None) or "").strip()
    if email:
        existing = (await db.execute(
            text(
                "SELECT * FROM crm_contacts WHERE lower(email) = :email "
                "ORDER BY created_at LIMIT 1"
            ),
            {"email": email.lower()},
        )).fetchone()
        if existing is not None:
            return await _reuse(db, plan, "contact", CONTACTS.table, existing, skipped)

    first = (getattr(lead, "first_name", None) or "").strip()
    return await insert_row(db, CONTACTS.table, await _with_defaults(db, CONTACTS, plan, {
        # `first_name` is NOT NULL; a lead with no person name still has a
        # display name, and using it beats inventing 'Unknown'.
        "first_name": first or lead.lead_name,
        "last_name": getattr(lead, "last_name", None) if first else None,
        "email": getattr(lead, "email", None),
        "phone": getattr(lead, "phone", None),
        "mobile": getattr(lead, "mobile", None),
        "owner_email": getattr(lead, "owner_email", None),
        "source": getattr(lead, "source", "manual"),
    }))


async def _resolve_organization(
    db: Any, lead: Any, body: ConvertRequest, plan: ConversionPlan,
    skipped: list[dict[str, Any]],
) -> Any | None:
    """Caller's choice → exact-name match → create. Skipped when the lead has
    no ``organization_name``: an individual buyer is not a company, and minting
    an organization row named after a person is how a CRM fills with noise."""
    if body.company_id:
        chosen = await require_row(
            db, ORGANIZATIONS.table, body.company_id, "Organization",
        )
        return await _reuse(db, plan, "company", ORGANIZATIONS.table, chosen, skipped)

    name = (getattr(lead, "organization_name", None) or "").strip()
    if not name:
        return None

    existing = (await db.execute(
        text(
            "SELECT * FROM crm_companies WHERE name = :name "
            "ORDER BY created_at LIMIT 1"
        ),
        {"name": name},
    )).fetchone()
    if existing is not None:
        return await _reuse(db, plan, "company", ORGANIZATIONS.table, existing, skipped)

    return await insert_row(db, ORGANIZATIONS.table, await _with_defaults(db, ORGANIZATIONS, plan, {
        "name": name,
        "website": getattr(lead, "website", None),
        "industry": getattr(lead, "industry", None),
        "no_of_employees": getattr(lead, "no_of_employees", None),
        "annual_revenue": getattr(lead, "annual_revenue", None),
        "owner_email": getattr(lead, "owner_email", None),
        "source": getattr(lead, "source", "manual"),
    }))


#: The target entity of the conversion mapping for each record slug (CRM-C6a).
_MAP_ENTITY = {"contacts": "contact", "organizations": "company", "deals": "deal"}


async def _with_defaults(
    db: Any, entity: Any, plan: ConversionPlan, values: dict[str, Any],
) -> dict[str, Any]:
    """*values* with the custom defaults and the mapped values of *entity*.

    A conversion is a platform write: the defaults apply and "required" does
    not stop it (WS-53 CRM-C4a, owner decision, review round 1). A mapped
    value wins over a default (CRM-C6a). The plan holds no empty value, so the
    default applies only where the lead had no value to map.
    """
    custom = await custom_for_create(db, entity.slug, None, system=True)
    custom.update(plan.new_custom(_MAP_ENTITY[entity.slug]))
    if custom:
        values["custom"] = custom
    return values


async def _create_deal(
    db: Any, lead: Any, body: ConvertRequest, contact: Any, organization: Any,
    who: str, plan: ConversionPlan,
) -> Any:
    """The deal the lead became — carrying its provenance and its primary contact."""
    wanted = body.deal or ConvertDeal()
    stated = (body.pipeline_id or "").strip()
    if stated:
        # CRM-M4a: the deal of a convert joins a deal pipeline only.
        await require_deal_pipeline(db, checked_uuid(stated, "pipeline_id"))
    # CRM-M4b: with no pipeline named, the deal opens where the lead's own lead
    # pipeline feeds, else in the default.
    pipeline_id = (
        stated or await fed_pipeline_id(db, getattr(lead, "pipeline_id", None))
        or await default_pipeline_id(db)
    )
    status = await load_pipeline_start_status(
        db, DEALS.status_table or "crm_deal_statuses", pipeline_id,
    )
    name = (
        (wanted.name or "").strip()
        or (getattr(lead, "organization_name", None) or "").strip()
        or lead.lead_name
    )
    deal = await insert_row(db, DEALS.table, await _with_defaults(db, DEALS, plan, {
        "name": name,
        "company_id": str(organization.id) if organization is not None else None,
        "pipeline_id": pipeline_id,
        "status_id": str(status.id),
        "amount": wanted.amount,
        "currency": wanted.currency or "INR",
        # CRM-M3b: the win chance of the start stage in this pipeline.
        "probability": await entry_probability(db, status, pipeline_id),
        "expected_close_date": wanted.expected_close_date,
        "next_step": wanted.next_step,
        # Task 2490: the lead's own description goes to the deal when the
        # caller passes none, so a 300-character equipment note is not lost.
        "description": (
            wanted.description if wanted.description is not None
            else getattr(lead, "description", None)
        ),
        # Provenance (§3.4) — this is what lets the deal's timeline union the
        # lead's history instead of losing everything said before conversion.
        "lead_id": str(lead.id),
        "owner_email": (
            wanted.owner_email or getattr(lead, "owner_email", None) or who
        ),
        "source": getattr(lead, "source", "manual"),
        # CRX 2a: where the lead came from. No key for an org off the flag.
        **touch.copied_to_deal(current_tenant(), lead),
    }))
    await record_entry(db, DEALS, deal, actor=who, origin=ORIGIN_LIVE)
    if contact is not None:
        # Through the shared seam, not a bare INSERT: "at most one primary per
        # deal" (§3.5) is enforced in code, and code with two writers is a
        # convention (WS-26c dw 2).
        await link_deal_contact(
            db, str(deal.id), str(contact.id), is_primary=True,
        )
    return deal


async def _stamp_converted(
    db: Any, lead: Any, contact: Any, organization: Any, deal: Any, who: str,
) -> Any:
    """Write the conversion provenance and move the lead to its won status.

    The status move goes through :func:`apply_status_transition` rather than a
    bare column write, so a conversion appears in the funnel log and on the
    lead's timeline like any other move. A conversion that leaves no trace is
    the one funnel event you most want to count.
    """
    updates: dict[str, Any] = {
        "converted_at": now(),
        "converted_contact_id": str(contact.id) if contact is not None else None,
        "converted_organization_id": (
            str(organization.id) if organization is not None else None
        ),
        "converted_deal_id": str(deal.id),
    }
    won = await lead_closing_status(
        db, "won", pipeline_id=getattr(lead, "pipeline_id", None),
    )
    if won is not None and str(getattr(lead, "status_id", "")) != str(won.id):
        updates.update(await apply_status_transition(
            db, LEADS, lead,
            new_status_id=str(won.id), patch={}, actor_email=who,
            # CRX 9d: the server picks this status, so its rules do not apply.
            chosen=False,
        ))
    return await update_row(db, LEADS.table, str(lead.id), updates)
