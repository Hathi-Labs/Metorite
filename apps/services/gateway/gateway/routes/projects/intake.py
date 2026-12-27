"""Projects · intake — the front door (WS-27u).

Spec: ``ai-company-brain/specs/project_management_app.md`` §9.1 (WS-27u);
rationale in ``plane_pm_research_2026-08.md`` §3 (P-1), behind the AGPL wall —
the shape here is this package's own idiom, never a translation.

    POST /projects/intake                       → capture: task + wrapper, one transaction
    GET  /projects/intake                       → the queue (pending, and snoozes past due)
    GET  /projects/intake/verdicts              → SF-4d: the stored triage verdicts of
                                                  that queue (dark, TRIAGE_VERDICT_ORGS)
    POST /projects/intake/{task_id}/accept      → flip the task's status IN PLACE
    POST /projects/intake/{task_id}/decline     → archive; the wrapper stays as provenance
    POST /projects/intake/{task_id}/duplicate   → point at the original; archive
                                                  (`attach: true`, SF-4: also the
                                                  `duplicates` link and the report count)
    POST /projects/intake/{task_id}/snooze      → hide from the queue until an instant
    POST /projects/intake/{task_id}/undo-duplicate → SF-4: undo a duplicate ruling,
                                                  remove its link, back to the queue

**A captured task is real from birth.** Capture writes an ordinary ``pm_tasks``
row — commentable, assignable, linkable from the first second — parked in a
status whose category is ``triage``, which is what keeps it out of every
board/list/calendar/timeline/search read (``core.triage_exclusion_clause``,
the ONE copy of that predicate) until somebody rules on it.

**Accept flips the status in place, never copies.** The task keeps its id, its
number, its timeline and anything anyone attached while it was parked. A
copy-on-accept design forks the history at exactly the moment it starts to
matter.

**The wrapper is permanent provenance.** All four rulings UPDATE the
``pm_intake`` row; nothing here deletes it — "where did this come from and who
ruled on it" must stay a point read forever. Decline and duplicate archive the
TASK (the standing soft-delete this app already has) and leave the wrapper
naming why.

**Snooze needs no scheduler.** The queue read is
``snoozed_until <= now()`` — the row reappears by being read, not by being
woken, so the feature costs no worker and no cron (§5's non-goals: /workflows
is the only engine).

**Visibility is the tasks' own** (R5): the queue and every action go through
``task_visibility_clause`` / ``load_visible_task``, so an item outside the
caller's grants is a 404, never a 403, and the queue can never show a capture
its reader could not open.

**One capture core** (WS-SF SF-7, ``software_factory.md`` §4.2).
:func:`capture_task_in` writes the task, the wrapper and the timeline line in
the caller's session. ``POST /projects/intake`` calls it as the member, and
``gateway/github_issues.py`` calls it as ``system:github`` with the wrapper
source ``github``. The route refuses that source with 422.

**Not in scope** (per the ticket): routing rules — auto-accept, agent
screening. Those are ``/workflows`` nodes (D6), added when email capture
(§6.5) lands.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common.brand import product_name
from fastapi import Depends, HTTPException
from gateway.align.trigger import enqueue_check, enqueue_triage
from gateway.db import current_tenant
from gateway.github_writeback import on_triaged as writeback_on_triaged
from gateway.routes.projects.core import (
    CLIENT_TASK_SOURCES,
    TRIAGE_CATEGORY,
    Page,
    _tenant_session,
    acting_task_source,
    actor,
    apply_status_transition,
    assert_holds_tasks,
    assert_project_open_for_writes,
    assert_task_project_open,
    emit,
    insert_row,
    load_default_status,
    load_visible_project,
    load_visible_task,
    next_task_number,
    now,
    record_activity,
    require_status_in_project,
    resolve_visibility,
    root_project_id,
    router,
    row_to_dict,
    status_owner_id,
    task_row,
    task_rows,
    task_visibility_clause,
    update_row,
    wire,
)
from gateway.routes.projects.filters import parse_when
from gateway.routes.projects.personal import stored_due
from gateway.routes.projects.relations import (
    delete_task_link,
    insert_task_link,
    report_count,
)
from gateway.routes.projects.task_vectors import enqueue_embed
from pydantic import BaseModel
from sqlalchemy import text


class IntakeIn(BaseModel):
    """The capture payload. Title and project only — the front door asks the
    question a capture can answer, not the six a create form would."""

    project_id: str | None = None
    title: str | None = None
    description: str | None = None
    importance: int | None = None
    #: D78, H-196. The matrix's shared Leveraged input, as on `TaskIn`. Omitted
    #: or null, the column default (false) holds, which is what create does.
    leveraged: bool | None = None
    due_at: str | None = None
    #: Where this came from — free text ('email', 'slack', 'api', …) stored on
    #: the WRAPPER. When it happens to be a legal `pm_tasks.source` value it is
    #: stamped on the task too, so "captured from email" reads the same as an
    #: email-created task everywhere else.
    source: str | None = None
    source_ref: str | None = None


#: The wrapper sources that only the server writes. ``github`` marks an issue
#: that ``gateway/github_issues.py`` captured (§4.2), and ``whatsapp`` marks a
#: WhatsApp hand-over (``whatsapp_bots.md`` §14.3 WB-5). The daily cap of WB-5
#: counts the rows of ``whatsapp``, so a request cannot claim either source.
#: ``mail_health`` marks a finding of ``gateway/mail_health.py`` (D254). Its
#: dedupe reads that source, so a member's capture must not hide a finding.
SERVER_INTAKE_SOURCES: frozenset[str] = frozenset({"github", "mail_health", "whatsapp"})


class AcceptIn(BaseModel):
    #: The destination lane. Omitted, the project's default status is used —
    #: the same answer `POST /tasks` gives a task created with no status.
    status_id: str | None = None


class DuplicateIn(BaseModel):
    duplicate_of_task_id: str
    #: WS-SF SF-4 (`software_factory.md` §3.4). Opt-in, so each old caller is
    #: unchanged. True also writes the `duplicates` link to the known bug, one
    #: report activity on that bug, and answers its report count.
    attach: bool = False


class SnoozeIn(BaseModel):
    until: str


class IntakeModel(BaseModel):
    """The wrapper, 1:1 with `pm_intake`'s columns so `row_to_dict` maps it."""

    id: str
    task_id: str
    status: str
    snoozed_until: str | None = None
    duplicate_of_task_id: str | None = None
    source: str | None = None
    source_ref: str | None = None
    created_by: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


#: The queue states — the two from which a ruling is legal. The other three
#: are terminal: ruling twice would write two contradictory provenance trails.
QUEUE_STATES: frozenset[str] = frozenset({"pending", "snoozed"})

#: The queue read: everything visible, unarchived, and either pending or
#: snoozed past its `snoozed_until`. The reappearance is the comparison —
#: nothing flips the row back, so a snooze needs no worker.
_QUEUE_SQL = """
SELECT t.*,
       i.id AS intake_id,
       i.status AS intake_status,
       i.snoozed_until AS intake_snoozed_until,
       i.source AS intake_source,
       i.source_ref AS intake_source_ref,
       i.duplicate_of_task_id AS intake_duplicate_of_task_id,
       i.created_at AS intake_created_at
  FROM pm_tasks t
  JOIN pm_intake i ON i.task_id = t.id
 WHERE {visible}
   AND t.archived_at IS NULL
   AND (i.status = 'pending'
        OR (i.status = 'snoozed' AND i.snoozed_until <= now()))
   {project_scope}
 ORDER BY i.created_at, t.id
 LIMIT :limit OFFSET :offset
"""

_QUEUE_COUNT_SQL = """
SELECT count(*)
  FROM pm_tasks t
  JOIN pm_intake i ON i.task_id = t.id
 WHERE {visible}
   AND t.archived_at IS NULL
   AND (i.status = 'pending'
        OR (i.status = 'snoozed' AND i.snoozed_until <= now()))
   {project_scope}
"""

#: The queue's project filter covers the SUBTREE — a project's front door
#: receives captures aimed at any of its subprojects, the same closure the
#: task list's `include_subtree` walks.
#:
#: ⚠️ **The recursive step repeats the tenant predicate**, matching
#: `core._VISIBLE_PROJECTS_SQL`. It is redundant today three times over — the
#: seed `:pid` is validated by `load_visible_project`, migration 161's
#: `pm_organization_from_parent` trigger refuses a child whose org disagrees
#: with its parent, and phase-4 RLS will filter the table anyway. It is here
#: for the reason `core.py` states about its own copy: a closure must not be
#: the thing that would leak if the trigger were ever dropped. A descent that
#: only checks its seed trusts every edge it walks.
_SUBTREE_SCOPE = (
    "AND t.project_id IN ("
    "  WITH RECURSIVE sub AS ("
    "    SELECT id FROM pm_projects WHERE id = CAST(:pid AS uuid)"
    "      AND organization_id = CAST(:vis_org AS uuid)"
    "    UNION ALL"
    "    SELECT p.id FROM pm_projects p JOIN sub s"
    "      ON p.parent_project_id = s.id"
    "     WHERE p.organization_id = CAST(:vis_org AS uuid)"
    "  ) SELECT id FROM sub)"
)


async def load_triage_status(db: Any, root_id: str) -> Any:
    """The root's triage-category status, provisioned on first use.

    Provisioned HERE rather than seeded on every root (`tree._seed_root`):
    most projects never use intake, and a "Triage" lane on every fresh board
    would advertise a feature nobody asked that project to have. The insert
    follows the seed's own shape. Position 5 puts it above Backlog (10) on the
    admin list without ever being the `load_default_status` fallback winner in
    a seeded project — and it is never `is_default`, so a normally-created
    task can never land in it by omission.
    """
    row = (await db.execute(
        text(
            "SELECT * FROM pm_task_statuses "
            "WHERE project_id = CAST(:root AS uuid) "
            f"AND category = '{TRIAGE_CATEGORY}' "
            "ORDER BY position, name LIMIT 1"
        ),
        {"root": root_id},
    )).fetchone()
    if row is not None:
        return row
    return await insert_row(db, "pm_task_statuses", {
        "project_id": root_id, "name": "Triage", "color": "gray",
        "position": 5, "category": TRIAGE_CATEGORY, "is_default": False,
    })


async def _load_wrapper(db: Any, task_id: str, *, lock: bool = False) -> Any:
    """The task's wrapper, or 404.

    Reached only AFTER `load_visible_task` has said yes, so this 404 means
    "that task never came through the front door" — R5 already collapsed
    "not yours" into the task load above it.

    SF-4 review (P2-4): each ruling passes ``lock=True``. The row lock holds
    to the end of the transaction, so two rulings on one item run one after
    the other. The second one then reads the state that the first one wrote.
    """
    row = (await db.execute(
        text(
            "SELECT * FROM pm_intake WHERE task_id = CAST(:tid AS uuid)"
            + (" FOR UPDATE" if lock else "")
        ),
        {"tid": task_id},
    )).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Intake item not found")
    return row


def _require_queue_state(wrapper: Any) -> None:
    """A ruling is legal only from the queue states — a second ruling on a
    terminal wrapper would overwrite the provenance the first one wrote."""
    state = getattr(wrapper, "status", None)
    if state not in QUEUE_STATES:
        raise HTTPException(
            status_code=422,
            detail=f"This intake item was already resolved ('{state}').",
        )


async def _shape(db: Any, vis: Any, task: Any, wrapper_row: Any) -> dict[str, Any]:
    return {
        "task": await task_row(db, vis, task),
        "intake": row_to_dict(wrapper_row, IntakeModel),
    }


# ── SF-4: the attach of a report to a known bug ────────────────────────────
#
# WS-SF SF-4 (`software_factory.md` §3.4). THE DIRECTION, set once here: a
# report link is a `duplicates` row of `pm_task_links` whose
# `source_task_id` is the intake item (the repeat) and whose
# `target_task_id` is the known bug. It reads "source duplicates target".
# The report count is DERIVED: no column, no table, no migration.
# SF-4b: `relations.report_counts` is the one count. It counts the reports
# that the reader can open, through a merge, a ruling or a report link. SF-2
# search, the relations read and the attach all read it, so they agree.

#: The one link that an attach wrote, found by its two ends and its type.
_ATTACH_LINK_SQL = (
    "SELECT id FROM pm_task_links "
    "WHERE link_type = 'duplicates' "
    "AND source_task_id = CAST(:src AS uuid) "
    "AND target_task_id = CAST(:tgt AS uuid)"
)

#: The timeline line on the known bug. It names no task text: a member who
#: sees the bug may not see the intake item. Its meta holds a short label only
#: (`reporter_label`), never an id or a `source_ref`. SF-4b: and no number,
#: because each reader counts only the reports that they can open.
REPORTED_AGAIN_BODY = "Reported again"

#: The longest reporter label that the bug's timeline keeps.
MAX_REPORTER_LABEL = 80


def reporter_label(wrapper: Any) -> str | None:
    """The one short label of who reported the intake item.

    SF-4 review (P2-1). The label goes on the timeline of the known bug, and a
    reader of the bug may not see the intake item. So an outside capture
    gives its `source` word alone, such as "email", and never its
    `source_ref`. A capture with no source gives the member who captured it.
    The label is cut to :data:`MAX_REPORTER_LABEL` characters.
    """
    source = (getattr(wrapper, "source", None) or "").strip()
    who = (getattr(wrapper, "created_by", None) or "").strip()
    label = source or who
    return label[:MAX_REPORTER_LABEL] or None


def _meta_of(row: Any) -> dict[str, Any]:
    """An activity's meta as a dict. A driver may hand back the JSON text."""
    meta = getattr(row, "meta", None)
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except ValueError:
            return {}
    return meta if isinstance(meta, dict) else {}


def _newest_duplicate_ruling(rows: list[Any]) -> dict[str, Any]:
    """The meta of the newest 'duplicate' ruling of an item, or {}."""
    rulings = [r for r in rows if _meta_of(r).get("intake") == "duplicate"]
    if not rulings:
        return {}
    return _meta_of(max(rulings, key=lambda r: (str(r.created_at), str(r.id))))


def _as_instant(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


#: The system activities of one item. The undo picks the newest ruling in
#: Python: the meta is JSON, and the item has few such rows.
_ITEM_RULINGS_SQL = (
    "SELECT id, meta, created_at FROM pm_activities "
    "WHERE task_id = CAST(:tid AS uuid) AND type = 'system'"
)

#: Does the link that the ruling names still exist?
_LINK_BY_ID_SQL = "SELECT id FROM pm_task_links WHERE id = CAST(:lid AS uuid)"


# ── Capture ─────────────────────────────────────────────────────────────────

async def capture_task_in(
    db: Any, *, target: Any, org: str | None, title: str, description: str | None,
    created_by: str, source: str | None, source_ref: str | None,
    importance: int | None = None, leveraged: bool | None = None,
    due_at: Any = None, type_id: str | None = None, task_source: str | None = None,
) -> tuple[Any, Any]:
    """THE capture: a task in triage, its wrapper and its timeline line.

    It writes in the caller's session *db*, which is bound to *org*, and it
    commits nothing. So one transaction holds all of it. The caller has proved
    that *target* may take a task: the route through the visibility load and the
    two guards, and ``github_issues`` through ``intake_refusal``. The caller
    emits ``pm.intake.captured`` after its commit. Returns ``(task, wrapper)``.

    Task 6270. *task_source*, when given, is the ``pm_tasks.source`` of the
    task. The route passes :func:`acting_task_source` of its user. With none,
    a *source* of :data:`SERVER_INTAKE_SOURCES` stamps ``automation``, because
    no person made the task by hand. The usage report counts only ``manual``.
    """
    if task_source is None:
        if source in CLIENT_TASK_SOURCES:
            task_source = source
        elif source in SERVER_INTAKE_SOURCES:
            task_source = "automation"
    project_id = str(target.id)
    root = await root_project_id(db, project_id)
    # The triage lane belongs to the set this project USES, which is
    # the nearest owner and not necessarily the root (migration 196).
    # `root` still stamps `root_project_id`, which is a different job.
    status = await load_triage_status(db, await status_owner_id(db, project_id))

    task = await insert_row(db, "pm_tasks", {
        "project_id": project_id,
        "root_project_id": root,
        "status_id": str(status.id),
        "title": title,
        "description": description,
        "importance": importance,
        # The create rule (`clean_payload`): a stated value is written,
        # and an unstated one leaves the column default.
        **({"leveraged": leveraged} if leveraged is not None else {}),
        **({"type_id": type_id} if type_id is not None else {}),
        "due_at": due_at,
        "task_number": await next_task_number(db, root),
        "created_by": created_by,
        # The task's own source speaks the CHECK'd vocabulary; the
        # wrapper's is free text. When they coincide, both say it. Only a
        # source that a request may name (EA-6d), or the stamp of task 6270.
        **({"source": task_source} if task_source is not None else {}),
    })
    # WS-ALN ALN-1 (`project_alignment.md` §5). A capture is a create, so it
    # enqueues in THIS transaction, as `create_task` does. A personal
    # project (§1.2) gets no job. Fence: `test_align_trigger.py`.
    if not getattr(target, "personal_owner", None):
        await enqueue_check(db, str(task.id), org, row=task, known_team=True)
    # WS-SF SF-1 (`software_factory.md` §3.1). The vector job of a Bug or
    # Ticket task, in THIS transaction, beside ALN-1. Off, no SQL. Fence:
    # `test_task_vectors.py`.
    await enqueue_embed(db, str(task.id), org, row=task)
    wrapper = await insert_row(db, "pm_intake", {
        "task_id": str(task.id),
        "status": "pending",
        "source": source,
        "source_ref": source_ref,
        "created_by": created_by,
    })
    # WS-SF SF-3b (`software_factory.md` §3.3b). The triage job of the item,
    # in THIS transaction, after the wrapper exists. A savepoint holds it, so
    # it never fails the capture. Off, no SQL. Fence: `test_alignment_findings.py`.
    await enqueue_triage(db, str(task.id), org, row=task, known_intake=True)
    await record_activity(
        db, activity_type="system", created_by=created_by,
        task_id=str(task.id), body="Captured to intake",
        meta={"intake": "captured", "source": source,
              "source_ref": getattr(wrapper, "source_ref", None)},
    )
    return task, wrapper


@router.post("/intake", status_code=201)
async def capture_intake(
    payload: IntakeIn, user: UserContext = Depends(get_current_user),
) -> dict:
    """Create the task and its wrapper in ONE transaction.

    One transaction is the contract, not an optimisation: a task without a
    wrapper is a capture with no provenance, and a wrapper without a task
    points at nothing — neither half may ever exist alone, so there is exactly
    one commit and it covers both writes plus the timeline entry.
    :func:`capture_task_in` makes the writes.
    """
    title = (payload.title or "").strip()
    if not title:
        raise HTTPException(status_code=422, detail="A capture needs a title.")
    if not payload.project_id:
        raise HTTPException(status_code=422, detail="A capture needs a project_id.")

    source = (payload.source or "").strip() or None
    if source and source.lower() in SERVER_INTAKE_SOURCES:
        raise HTTPException(
            status_code=422,
            detail=f"The source '{source}' is set by {product_name()}. Use another source.",
        )
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        # R5 — capturing INTO a project requires seeing it; an unreadable id
        # answers 404, never 403.
        target = await load_visible_project(db, vis, str(payload.project_id))
        # A capture is a task, so it lands where a task may: in a project,
        # never on a space or a folder (`core.assert_holds_tasks`).
        assert_holds_tasks(target, then="Capture into")
        assert_project_open_for_writes(target)
        task, wrapper = await capture_task_in(
            db, target=target, org=current_tenant(), title=title,
            description=payload.description, created_by=actor(user),
            source=source, source_ref=(payload.source_ref or "").strip() or None,
            # Task 6270: a dispatched run or a sandbox call stamps `agent`.
            task_source=acting_task_source(
                user, source if source in CLIENT_TASK_SOURCES else None),
            importance=payload.importance, leveraged=payload.leveraged,
            # A chat date has no time, so it takes the one date seam (RX-5).
            due_at=await stored_due(db, actor(user).lower(), payload.due_at),
        )
        result = await _shape(db, vis, task, wrapper)

    await emit("pm.intake.captured", {
        "task_id": result["task"]["id"],
        "project_id": str(payload.project_id),
        "title": title,
        "source": source,
    })
    return result


# ── The queue ───────────────────────────────────────────────────────────────

@router.get("/intake")
async def list_intake(
    user: UserContext = Depends(get_current_user),
    project_id: str | None = None,
    page: Page = Depends(),
) -> dict:
    """The front-door queue: pending items, plus snoozes whose time has come.

    Scoped by the SAME grants as the tasks it wraps — `task_visibility_clause`
    is the whole gate, so the queue can never show a capture its reader could
    not open, and a `project_id` the caller cannot see is a 404 (R5) rather
    than an empty queue that confirms the project exists.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        params: dict[str, Any] = dict(vis.params)
        scope = ""
        if project_id:
            await load_visible_project(db, vis, project_id)
            scope = _SUBTREE_SCOPE
            params["pid"] = project_id

        visible = task_visibility_clause(vis)
        total = (await db.execute(
            text(_QUEUE_COUNT_SQL.format(visible=visible, project_scope=scope)),
            params,
        )).scalar() or 0
        rows = (await db.execute(
            text(_QUEUE_SQL.format(visible=visible, project_scope=scope)),
            {**params, "limit": page.limit, "offset": page.offset},
        )).fetchall()

        out = []
        for row, item in zip(rows, await task_rows(db, vis, rows), strict=True):
            item["intake"] = {
                "id": str(row.intake_id),
                "task_id": item["id"],
                "status": row.intake_status,
                "snoozed_until": wire(row.intake_snoozed_until),
                "source": row.intake_source,
                "source_ref": row.intake_source_ref,
                "duplicate_of_task_id": (
                    str(row.intake_duplicate_of_task_id)
                    if row.intake_duplicate_of_task_id is not None else None
                ),
                "created_at": wire(row.intake_created_at),
            }
            out.append(item)
        return {"rows": out, "total": int(total)}


# ── SF-4d: the stored verdicts of the queue ─────────────────────────────────


def _verdict_wire(found: Any) -> dict[str, Any]:
    """One verdict on the wire. Ids, a closed word and a short reason only.
    The ``visibility`` and the ``score`` of the row stay on the server."""
    parts = {"project_id": found.suggested_project_id,
             "epic_id": found.suggested_epic_id,
             "rung": found.suggested_rung}
    return {
        "task_id": found.task_id,
        "verdict": found.verdict,
        "target_task_id": found.target_task_id,
        "reason": found.reason,
        "suggested": parts if any(v is not None for v in parts.values()) else None,
    }


#: SF-5b (task 4385): the one-item filter. It only narrows the queue read, so
#: each rule of the queue and of the verdict read still holds.
_ONE_ITEM_SCOPE = "AND t.id = CAST(:one_tid AS uuid)"


def _uuid_text(value: str) -> str | None:
    """*value* as the canonical text of a UUID, or None when it is not one."""
    try:
        return str(uuid.UUID(str(value).strip()))
    except (TypeError, ValueError, AttributeError):
        return None


@router.get("/intake/verdicts")
async def list_intake_verdicts(
    user: UserContext = Depends(get_current_user),
    project_id: str | None = None,
    page: Page = Depends(),
    task_id: str | None = None,
) -> dict:
    """The stored triage verdicts of the queue (WS-SF SF-4d, task 4649).

    Spec: ``software_factory.md`` §3.4.1. Dark: with ``TRIAGE_VERDICT_ORGS``
    off for the bound org, the answer is ``{"rows": []}``, with no session
    and no SQL. The guard is the guard of :func:`list_intake`, so a hidden
    ``project_id`` is a 404. The items are the page of the queue that
    :func:`list_intake` serves, from the same SQL. The verdicts come from
    ``align.triage.read_triage_findings``, so each read rule of §3.3b holds.
    A request never asks for a ``shadow`` row, and a GET writes nothing.

    SF-5b (task 4385): ``task_id`` narrows the queue read to one item, for the
    chat tool ``check_known_bug``. The flag, the guard and the read rules do
    not change. An id that is not a UUID, is not in the queue or is hidden
    gives ``{"rows": []}``, the same answer as no verdict.

    With ``task_id``, the answer also carries ``waiting``: True only when no
    row came back and the item is in the pending queue that this read sees.
    The flag, a bad id, a hidden, absent, ruled or foreign item all give
    False, so the chat tool stops its wait at once. ``waiting`` comes from the
    same queue SQL, so it adds no second visibility rule.
    """
    from gateway.align.triage import read_triage_findings
    from gateway.routes.projects.flags import triage_verdict_allowed

    one_item = task_id is not None
    if not triage_verdict_allowed(current_tenant()):
        return {"rows": [], "waiting": False} if one_item else {"rows": []}
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        params: dict[str, Any] = dict(vis.params)
        scope = ""
        if project_id:
            await load_visible_project(db, vis, project_id)
            scope = _SUBTREE_SCOPE
            params["pid"] = project_id
        if task_id is not None:
            one = _uuid_text(task_id)
            if one is None:
                return {"rows": [], "waiting": False}
            scope = f"{scope} {_ONE_ITEM_SCOPE}".strip()
            params["one_tid"] = one
        queue_sql = _QUEUE_SQL.format(visible=task_visibility_clause(vis),
                                      project_scope=scope)
        ids = [str(r[0]) for r in (await db.execute(
            text(f"SELECT q.id::text FROM ({queue_sql}) q"),
            {**params, "limit": page.limit, "offset": page.offset},
        )).fetchall()]
        found = await read_triage_findings(db, vis, ids)
    rows = [_verdict_wire(f) for f in found]
    if not one_item:
        return {"rows": rows}
    # The queue read was narrowed to the one item, so ``ids`` is that item
    # when it is pending and visible, and empty for every other cause.
    return {"rows": rows, "waiting": not rows and bool(ids)}


# ── The four rulings ────────────────────────────────────────────────────────

@router.post("/intake/{task_id}/accept")
async def accept_intake(
    task_id: str, payload: AcceptIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Accept: flip the task's status IN PLACE — never copy.

    The move goes through `apply_status_transition`, the same three-effect
    helper every other status write uses, so accepting writes the same
    `status_change` activity a board drag would. The wrapper flips to
    `accepted` and stays forever.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        task = await load_visible_task(db, vis, task_id)
        await assert_task_project_open(db, task)
        wrapper = await _load_wrapper(db, task_id, lock=True)
        _require_queue_state(wrapper)

        # The lane it is accepted INTO comes from the set the task's own
        # project uses — the root only agrees until something overrides.
        root = await status_owner_id(db, str(task.project_id))
        destination = (
            await require_status_in_project(db, root, str(payload.status_id))
            if payload.status_id
            else await load_default_status(db, root)
        )
        # Accepting INTO triage is a ruling that rules nothing — refused
        # BEFORE anything is written, so the guard also catches a project
        # whose fallback default happens to be the triage lane itself.
        if getattr(destination, "category", None) == TRIAGE_CATEGORY:
            raise HTTPException(
                status_code=422,
                detail="Accepting must move the task out of triage; "
                       "pick a non-triage status.",
            )
        moved = await apply_status_transition(
            db, task, str(destination.id), created_by=actor(user),
        )
        wrapper = await update_row(db, "pm_intake", str(wrapper.id), {
            "status": "accepted", "snoozed_until": None,
        })
        await record_activity(
            db, activity_type="system", created_by=actor(user),
            task_id=task_id, body="Accepted from intake",
            meta={"intake": "accepted", "status_id": str(destination.id)},
        )
        # SF-8b: the Triaged write-back. Only a person's accept posts
        # (§4.3.1 item 2). The words are "planned".
        if user.agent is None:
            await writeback_on_triaged(db, current_tenant(), task_id)
        result = await _shape(db, vis, moved["row"], wrapper)

    await emit("pm.intake.accepted", {"task_id": task_id})
    return result


async def _close_review_bells(db: Any, task_id: str) -> list[str]:
    """Close the review bells of a task that a ruling archived (SW-18f).
    Imported here: `agent_review` imports the projects package."""
    from gateway.routes.projects.agent_review import close_review_bells

    return await close_review_bells(db, task_id)


async def _restore_review_bell(db: Any, user: UserContext, task_id: str,
                               line: Any) -> list[str]:
    """Send the review bell again for a task that a ruling's undo restored."""
    from gateway.routes.projects.agent_review import restore_review_bell

    return await restore_review_bell(db, task_id, user=user, line=line)


async def _bump_review_cleared(user: UserContext, recipients: list[str]) -> None:
    """After the commit, move the My Day of each member whose review bell
    changed. An empty list does nothing."""
    if not recipients:
        return
    from gateway.routes.projects.agent_runs import bump_cleared

    await bump_cleared(user, recipients)


@router.post("/intake/{task_id}/decline")
async def decline_intake(
    task_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """Decline: archive the task; the wrapper stays as the reason it exists.

    Archived, not deleted — the standing soft-delete, so a decline is
    revertible the way any archive is, and the capture's timeline survives.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await assert_task_project_open(db, await load_visible_task(db, vis, task_id))
        wrapper = await _load_wrapper(db, task_id, lock=True)
        _require_queue_state(wrapper)

        task = await update_row(db, "pm_tasks", task_id, {"archived_at": now()})
        # SW-18f (task 5946). An archived task asks for no review.
        cleared = await _close_review_bells(db, task_id)
        wrapper = await update_row(db, "pm_intake", str(wrapper.id), {
            "status": "declined", "snoozed_until": None,
        })
        await record_activity(
            db, activity_type="system", created_by=actor(user),
            task_id=task_id, body="Declined at intake",
            meta={"intake": "declined"},
        )
        result = await _shape(db, vis, task, wrapper)

    await _bump_review_cleared(user, cleared)
    await emit("pm.intake.declined", {"task_id": task_id})
    return result


@router.post("/intake/{task_id}/duplicate")
async def duplicate_intake(
    task_id: str, payload: DuplicateIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Duplicate: record WHICH task this repeats, then archive it.

    The original must be visible to the caller — an unreadable target is a
    404 (R5), which is also what keeps a wrapper from pointing across a grant
    boundary the caller cannot see over.

    WS-SF SF-4: ``attach: true`` does more in the SAME transaction. It writes
    the `duplicates` link (intake item to known bug) through the one link
    writer, and one `system` activity on the known bug with a short reporter
    label (no id, no `source_ref`, no number). The ruling on the item records
    the link for the undo. It answers the report count as the caller sees it
    (`relations.report_counts`). It writes no watcher, no assignee and no
    mail: the verdict suggests, a member acts (D-PC-13, D237.3).
    """
    original = str(payload.duplicate_of_task_id)
    if original == str(task_id):
        raise HTTPException(
            status_code=422, detail="A task cannot be a duplicate of itself.",
        )
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await assert_task_project_open(db, await load_visible_task(db, vis, task_id))
        known = await load_visible_task(db, vis, original)
        wrapper = await _load_wrapper(db, task_id, lock=True)
        _require_queue_state(wrapper)
        if payload.attach:
            # The attach writes on the known bug too, so its project must
            # take writes, as `create_link` asks of both ends.
            await assert_task_project_open(db, known)

        task = await update_row(db, "pm_tasks", task_id, {"archived_at": now()})
        # SW-18f (task 5946). An archived task asks for no review.
        cleared = await _close_review_bells(db, task_id)
        wrapper = await update_row(db, "pm_intake", str(wrapper.id), {
            "status": "duplicate", "duplicate_of_task_id": original,
            "snoozed_until": None,
        })
        # The ruling's own record. `archived_at` lets the undo see an
        # archive that came later for another reason (SF-4 review, P3).
        ruling: dict[str, Any] = {
            "intake": "duplicate", "duplicate_of_task_id": original,
            "archived_at": wire(getattr(task, "archived_at", None)),
        }
        link_id: str | None = None
        if payload.attach:
            # SF-4 review (P2-3). A member may have made this link by hand.
            # The attach then reuses it, and the undo must keep it.
            preexisting = (await db.execute(
                text(_ATTACH_LINK_SQL), {"src": task_id, "tgt": original},
            )).fetchone() is not None
            # The direction of the section comment above: source = the
            # intake item, target = the known bug.
            link_id = await insert_task_link(
                db, task_id, original, "duplicates", by=actor(user),
            )
            # Only readers of the ITEM see this row, so the link id is safe here.
            ruling.update({
                "attached": True, "link_id": link_id,
                "attached_link_preexisting": preexisting,
            })
        await record_activity(
            db, activity_type="system", created_by=actor(user),
            task_id=task_id, body="Marked duplicate at intake", meta=ruling,
        )
        # SF-8b (decision C): a person's duplicate ruling posts Triaged with
        # the duplicate words.
        if user.agent is None:
            await writeback_on_triaged(db, current_tenant(), task_id,
                                       duplicate_of_task_id=original)
        result = await _shape(db, vis, task, wrapper)
        if payload.attach:
            count = await report_count(db, vis, original)
            # SF-4 review (P2-1). The bug's row holds a short label only: no
            # id and no `source_ref` of the intake item. SF-4b: no number
            # either, because each reader of the bug has their own count.
            await record_activity(
                db, activity_type="system", created_by=actor(user),
                task_id=original, body=REPORTED_AGAIN_BODY,
                meta={"reporter_label": reporter_label(wrapper)},
            )
            result["link_id"] = link_id
            result["report_count"] = count

    await _bump_review_cleared(user, cleared)
    await emit("pm.intake.duplicate", {
        "task_id": task_id, "duplicate_of_task_id": original,
        **({"attached": True} if payload.attach else {}),
    })
    return result


@router.post("/intake/{task_id}/undo-duplicate")
async def undo_duplicate_intake(
    task_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """Undo a duplicate ruling: remove its link, and put the item back in the queue.

    WS-SF SF-4 (`software_factory.md` §3.4). No other route restores a
    duplicate-archived item: `unarchive_task` clears `archived_at` and leaves
    the wrapper at `duplicate`, so the queue never shows it again. Legal only
    from `duplicate`.

    SF-4 review. Only the `link_id` that the newest ruling recorded goes,
    through the one link remover (a `link` activity on each end). A plain
    ruling names no link, and a link that existed before the attach stays
    (`link_kept`). A found link that the caller cannot remove is a 404 before
    any write: a signed agent must see the far end, as `delete_link` asks. An
    archive after the ruling is a 422, so the undo never takes it away.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        task = await load_visible_task(db, vis, task_id)
        await assert_task_project_open(db, task)
        wrapper = await _load_wrapper(db, task_id, lock=True)
        state = getattr(wrapper, "status", None)
        if state != "duplicate":
            raise HTTPException(
                status_code=422,
                detail=f"Only a duplicate can be undone. This item is '{state}'.",
            )
        if getattr(task, "merged_into_task_id", None) is not None:
            # Migration 210 refuses a merged task that is off the shelf.
            raise HTTPException(
                status_code=422,
                detail="This item was merged into another task. "
                       "Restore it from that task first.",
            )
        before = getattr(wrapper, "duplicate_of_task_id", None)
        original = str(before) if before is not None else None
        meta = _newest_duplicate_ruling(list((await db.execute(
            text(_ITEM_RULINGS_SQL), {"tid": task_id},
        )).fetchall()))
        # SF-4 review (P3). An archive after the ruling has another reason,
        # and the undo must not take it away.
        ruled_at = _as_instant(meta.get("archived_at"))
        archived_at = _as_instant(getattr(task, "archived_at", None))
        if ruled_at is not None and archived_at is not None and archived_at != ruled_at:
            raise HTTPException(
                status_code=422,
                detail="This item was archived again after the duplicate ruling. "
                       "Restore it from the archive first.",
            )
        # SF-4 review (P2-3). Only the link that the attach wrote goes. A
        # plain ruling names no link, and a reused hand-made link stays.
        link_id = meta.get("link_id") if meta.get("attached") else None
        kept = bool(link_id) and bool(meta.get("attached_link_preexisting"))
        removed = False
        if link_id and not kept:
            found = (await db.execute(
                text(_LINK_BY_ID_SQL), {"lid": str(link_id)},
            )).fetchone()
            if found is not None:
                removed = await delete_task_link(
                    db, task_id, str(link_id), by=actor(user),
                    far_end_vis=vis if getattr(user, "agent", None) is not None else None,
                )
                if not removed:
                    # SF-4 review (P2-2). A signed agent whose pin hides the
                    # far end. The DELETE matched nothing, so nothing is
                    # written yet. Answer as `delete_link` does.
                    raise HTTPException(status_code=404, detail="Link not found")

        restored = await update_row(db, "pm_tasks", task_id, {"archived_at": None})
        # WS-SF SF-1. An unarchive opens the vector row again, as in
        # `tasks.unarchive_task`. Off, no SQL.
        await enqueue_embed(db, task_id, current_tenant(), row=restored)
        wrapper = await update_row(db, "pm_intake", str(wrapper.id), {
            "status": "pending", "duplicate_of_task_id": None,
            "snoozed_until": None,
        })
        line = await record_activity(
            db, activity_type="system", created_by=actor(user),
            task_id=task_id, body="Returned to intake",
            meta={"intake": "restored", "duplicate_of_task_id": original,
                  "link_removed": removed, "link_kept": kept},
        )
        # SW-18f (task 5946). A task that still waits asks again.
        woken = await _restore_review_bell(db, user, task_id, line)
        result = await _shape(db, vis, restored, wrapper)
        result["link_removed"] = removed
        result["link_kept"] = kept

    await _bump_review_cleared(user, woken)
    await emit("pm.intake.restored", {
        "task_id": task_id, "duplicate_of_task_id": original,
    })
    return result


@router.post("/intake/{task_id}/snooze")
async def snooze_intake(
    task_id: str, payload: SnoozeIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Snooze: hide from the queue until `until`, then reappear on its own.

    Reappearance is the queue's `snoozed_until <= now()` comparison — no
    worker, no cron, nothing to wake. An instant in the past is refused: it
    would be a snooze that never hid anything, which is a no-op wearing a
    ruling's clothes.
    """
    until = parse_when(payload.until, field="until")
    if until <= now():
        raise HTTPException(
            status_code=422, detail="'until' must be in the future.",
        )
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        task = await load_visible_task(db, vis, task_id)
        await assert_task_project_open(db, task)
        wrapper = await _load_wrapper(db, task_id, lock=True)
        _require_queue_state(wrapper)

        wrapper = await update_row(db, "pm_intake", str(wrapper.id), {
            "status": "snoozed", "snoozed_until": until,
        })
        await record_activity(
            db, activity_type="system", created_by=actor(user),
            task_id=task_id, body="Snoozed at intake",
            meta={"intake": "snoozed", "until": until.isoformat()},
        )
        result = await _shape(db, vis, task, wrapper)

    await emit("pm.intake.snoozed", {
        "task_id": task_id, "until": until.isoformat(),
    })
    return result
