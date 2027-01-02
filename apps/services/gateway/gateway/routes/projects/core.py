"""Projects routes — the shared kernel.

The leaf module: it imports nothing from its siblings. It owns the shared
``router``, the Pydantic models, the row→model mapper, the SQL helpers, the
**visibility read model**, the status-transition helper and the event seam.
Spec: ``project-docs/specs/project_management_app.md`` §3 and §4 (WS-27a).

Four things here are load-bearing and worth stating once:

**The engine.** This package makes **zero** ``create_async_engine`` calls. It
consumes ``gateway.db`` — the shared seam BO-10 asked for, which WS-26a built
and proved by converting ``routes/tasks/core.py`` onto it. Adding engine
thirteen is the failure mode this seam exists to prevent.

**Visibility is grant-based, and it is a DATA boundary, not a nav one.** Unlike
``routes/crm`` — where D-CRM-3 deliberately made records org-visible to feature
holders — a project is visible only when a grant on it *or on one of its
ancestors* matches the caller (D-PM-3). Center slices are the whole point of
this app, so the scoping could not be deferred. A caller who cannot see a
project gets **404, never 403** (R5), which is why every loader in this package
takes the visibility clause rather than checking after the fetch.

**Sort keys are an allowlist, never interpolation.** Every identifier reaching
an f-string here is one of ours — a table name, a key of :data:`TASK_SORTS`, a
field name declared on a Pydantic model. Every caller value is a bound
parameter. An unknown sort key is a 422, not a slower query.

**One status transition, three effects.** ``apply_status_transition`` writes the
new ``status_id``, stamps or clears ``completed_at`` on the done boundary, and
records a ``status_change`` activity. A PATCH that writes only the column looks
correct in the UI and silently empties the timeline — the CRM learned this in
``pipeline.apply_status_transition`` and the rule is the same here.
"""

from __future__ import annotations

import functools
import json
import re
import unicodedata
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any
from uuid import UUID

from acb_auth import AgentScope, UserContext, get_current_user, require_feature_router
from acb_auth.actor_via import (
    DISPATCH_VIA_PATTERN,  # noqa: F401 - a re-export
    DISPATCH_VIA_PREFIX,
    actor_stamp,
)
from acb_auth.agent_oauth import ACTOR_VIA_PATTERN  # noqa: F401 - a re-export
from acb_auth.permissions import normalize_grant_subject
from acb_common import get_logger, get_settings
from acb_common.tool_refusals import ARCHIVED_PROJECT_REFUSAL as _ARCHIVED_PROJECT_REFUSAL
from acb_common.tool_refusals import ARCHIVED_TASK_REFUSAL
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from gateway.db import ACTOR_VIA
from gateway.db import tenant_session as _tenant_session  # noqa: F401
from gateway.routes.projects.flags import plan_view_allowed, project_members_allowed

# The shared seam (BO-10 → MT-1c/H2). `_tenant_session` IS
# `acb_common.db.tenant_session`, aliased per-package for the same reason
# `_get_db` was: every submodule imports it from here BY NAME, which is the
# seam `tests/unit/_projects_fakes.bind_db` patches per module. The tenant
# comes from the request context — bound once in `_with_resolved_access` —
# so no call site passes one (H2). A call outside a bound request raises
# `TenantUnbound` rather than defaulting: fail closed, never "the usual org".
# ⚠️ It reads as UNUSED inside this module — it is a re-export. `ruff --fix`
# deletes it and takes 25 test modules with it; do not let a linter "tidy" it.
from pydantic import BaseModel, field_validator
from skill_projects.hues import hue_of
from sqlalchemy import text

_log = get_logger("gateway.projects")

# D-PM-36 (`specs/projects_ai_chat.md` §6) — THROUGH WHAT the member acted.
#
# A chat write is the member's own write: `created_by` stays their address,
# so authorship rules (comment edit, revert) keep working. What the timeline
# could not say was that the assistant prepared it. The skill sends
# ``X-Actor-Via: chat:projects-assistant`` on every call, the dependency
# below binds it for the request, and :func:`record_activity` copies it into
# ``meta.via``. One header, one field, no new column and no new actor shape.
#
# The value is bounded by :data:`ACTOR_VIA_PATTERN` so a header cannot put a
# sentence into a JSONB column the timeline renders. An absent or malformed
# header binds ``""``, which stamps nothing — the human path is unchanged.
# The pattern lives in ``acb_auth.agent_oauth`` (WS-55 EA-3a), because branch
# 0 of the auth dependency checks the ``mcp:`` stamp with it. One copy.
#
# LOG-2 (§3.8a.4): the variable lives in ``acb_common.db`` now, so each session
# can send it, and the rule of the value is ``acb_auth.actor_via``. The auth
# dependency binds it for every route. This module re-exports the names.


async def capture_actor_via(
    x_actor_via: str | None = Header(None, alias="X-Actor-Via"),
    user: UserContext = Depends(get_current_user),
) -> None:
    """Bind the request's ``X-Actor-Via`` for :func:`record_activity`.

    A router-level dependency, so no route has to remember it. It NEVER
    refuses: a bad value is dropped, because provenance is a courtesy on the
    row, not a gate on the act.

    The rule is :func:`acb_auth.actor_via.actor_stamp`: a sandbox call and a
    dispatched run ignore the header. ``get_current_user`` already bound the
    same value (LOG-2). It is the cached dependency of the request, so the
    identity step runs once. This dependency stays, because a test that
    replaces ``get_current_user`` still needs the stamp.

    ⚠️ ``async``, and that is load-bearing. Starlette runs a SYNC dependency
    in a threadpool with a COPY of the request context, so a ContextVar set
    there never reaches the async handler. Measured 2026-09-22 by the fence
    in ``test_projects_actor_via.py``: the sync form bound nothing.
    """
    ACTOR_VIA.set(actor_stamp(user, x_actor_via))


router = APIRouter(
    prefix="/projects", tags=["projects"],
    dependencies=[require_feature_router("projects"), Depends(capture_actor_via)],
)

#: `pm_projects.status` — the RUN STATE axis (D-PM-25), mirrored from the CHECK
#: in migration 146 as widened by 171. Kept here so a bad value is a 422 at the
#: boundary rather than an IntegrityError 500.
#:
#: ⚠️ The comment here used to say "migration 145". It was 146. Corrected while
#: widening the tuple, because a mirror that names the wrong source is a mirror
#: nobody can check.
#:
#: `archived` is RETAINED and is not a run state. It is the expand half of R6:
#: the deploy applies migrations before restarting services, so the old gateway
#: runs against the new schema for a window and must keep validating the value
#: it still knows. Nothing writes it after 171's backfill, and it leaves both
#: this tuple and the CHECK in a later release — see 171's header for the
#: trigger. Use :data:`RUN_STATES` for anything that means "the lifecycle axis".
PROJECT_STATUSES: tuple[str, ...] = (
    "queued", "active", "on_hold", "stopped", "done", "archived",
)

#: The run-state axis proper, in lifecycle order, WITHOUT the retained
#: `archived`. This is what a picker offers and what a hue map keys off; the
#: UI labels `active` "Ongoing" and `on_hold` "Paused" (D-PM-25 — the stored
#: values are not renamed, because R6 forbids renaming in place and `active` is
#: the DEFAULT on every existing row).
RUN_STATES: tuple[str, ...] = ("queued", "active", "on_hold", "stopped", "done")

#: The run states of a finished project (§9.8.5). Its open tasks leave each
#: member's lists: :func:`on_lists_clause`.
FINISHED_STATES: tuple[str, ...] = ("done", "stopped")
_FINISHED_LITERAL = ", ".join(f"'{s}'" for s in FINISHED_STATES)

#: The ONE run state in which a project's automation may act on its own.
#:
#: 🔴 This is deliberately a single shared constant rather than three guards.
#: Before it, three automation paths would each have corrupted data the moment
#: `on_hold` started meaning anything (§9.8.2):
#:
#:   1. :func:`automation.run_lifecycle_sweep` walks every root with a policy and
#:      moves stale OPEN tasks into the closing lane with **no project-status
#:      predicate at all** — so a project paused for a quarter under a 3-month
#:      policy has its backlog auto-cancelled as `system:workflow:<id>`, through
#:      the ordinary transition, indistinguishable from a person doing it.
#:   2. Recurrence advances a series when a task closes, minting new work into a
#:      project nobody is working.
#:   3. `pm.task.assigned` → agent dispatch puts an agent to work in one.
#:
#: Three copies of this rule is the CLAUDE.md §5 defect ("do not invent a second
#: way to do an existing thing") authored three times in one ticket.
#:
#: `queued` is excluded on purpose: work that has not started is not work an
#: automation should advance. `done`/`stopped` are excluded because closing the
#: leftovers of a finished or abandoned project is exactly what D-PM-26's
#: explicit **offer** covers — a user's act, audited, not a sweeper's.
RUNNABLE_STATUSES: frozenset[str] = frozenset({"active"})

#: SQL for :data:`RUNNABLE_STATUSES`, applied to a `pm_projects` alias.
#:
#: Both halves are required and they are different axes (D-PM-25): a project is
#: runnable when it is `active` **and** not filed. An archived project is out of
#: every default surface, so advancing its work would be automation acting on
#: rows the product has stopped showing.
def runnable_project_clause(alias: str = "p") -> str:
    """A predicate restricting ``alias`` (a ``pm_projects`` row) to runnable.

    ⚠️ **"Runnable" is about ACTING, not about counting.** A paused project is
    not runnable — nothing may spawn or dispatch into it — and its work still
    belongs in a report. :func:`reportable_project_clause` is that other
    question, and D-PM-32 records why the two cannot be one predicate.
    """
    return f"{alias}.status = 'active' AND {alias}.archived_at IS NULL"


#: The states whose work still COUNTS, even though it is not moving (D-PM-32).
#:
#: Queued is planned and paused is stalled. Neither is abandoned.
REPORTABLE_STATUSES: frozenset[str] = frozenset({"active", "queued", "on_hold"})


def reportable_project_clause(alias: str = "p") -> str:
    """A predicate restricting ``alias`` to work that still counts in a report.

    🔴 **NOT :func:`runnable_project_clause`, and the difference is the whole
    decision.** That one answers *"may automation ACT here"* and says no for a
    paused project: no recurrence spawn, no agent dispatch. This one answers
    *"does this work COUNT"* and says yes for the same project.

    One predicate cannot say both. Collapsing them would either dispatch
    agents into paused work, or hide paused work from the only surface where
    anybody would notice it had stopped moving — and **a report that silently
    omits a paused project is how a quarter of its work goes missing.**

    ``stopped`` is the one run state excluded, because it means the work is
    not happening: counting it as overload or as stuck is noise in every
    metric. ``done`` goes with it — a finished project's stragglers are not
    open work. Archived is excluded by ``archived_at`` as everywhere else.
    """
    return (
        f"{alias}.status = ANY(CAST(:reportable_states AS text[])) "
        f"AND {alias}.archived_at IS NULL"
    )


def reportable_with_ancestors_clause(alias: str = "t") -> str:
    """Exclude a task whose project OR ANY ANCESTOR is not reportable.

    D-PM-32(b), and the ancestor walk is not optional. A project's state
    governs its whole subtree — "the most restrictive ancestor wins" is how
    the tree already draws an inherited pause, and `is_runnable_with_ancestors`
    exists because the slice-1 guards each read only the task's immediate
    project and disagreed with the UI. **A task in an active subproject of a
    STOPPED root is stopped work**, and a report that counts it has the same
    defect with a different name.

    Correlated, because the callers filter `pm_tasks` and have no project join
    to hang this on. It is written as NOT EXISTS over the chain rather than
    `bool_and` over it, so the walk can stop at the first bad ancestor.

    ⚠️ **The row test is :func:`reportable_project_clause`, called on the CTE
    rather than spelled out again.** It used to be inlined here, which left
    the named predicate with no caller and two copies of one rule — so a
    later edit to "reportable" could change the single-project answer and not
    the subtree answer, and only one of them has a surface. `chain` carries
    the same two columns, so the alias form fits with no change.

    ⚠️ **The plan is UNMEASURED at realistic row counts.** R8 binds this: a
    recursive CTE correlated per row is exactly the shape that looks fine on a
    seeded database and is unusable at 60k tasks. WS-27be is the precedent —
    an index that looked like it covered the case was dead for twenty-four
    migrations. Measure before claiming this is cheap.
    """
    return (
        f"NOT EXISTS ("
        f"  WITH RECURSIVE chain AS ("
        f"    SELECT id, parent_project_id, status, archived_at"
        f"      FROM pm_projects WHERE id = {alias}.project_id"
        f"    UNION ALL"
        f"    SELECT p.id, p.parent_project_id, p.status, p.archived_at"
        f"      FROM pm_projects p JOIN chain c ON p.id = c.parent_project_id"
        f"  )"
        f"  SELECT 1 FROM chain"
        f"   WHERE NOT ({reportable_project_clause('chain')})"
        f")"
    )


def is_reportable(project: Any) -> bool:
    """The Python half of :func:`reportable_project_clause`, same two axes."""
    if project is None:
        return False
    get = project.get if isinstance(project, dict) else lambda k: getattr(project, k, None)
    return get("status") in REPORTABLE_STATUSES and get("archived_at") is None


def is_runnable(project: Any) -> bool:
    """The Python half of :func:`runnable_project_clause`, same two axes.

    Takes a row or a mapping so it serves both a fetched record and a payload.

    ⚠️ **This judges ONE row and knows nothing about its ancestors.** For any
    decision about whether a task's work is live, use
    :func:`is_runnable_with_ancestors` — see the defect note there.
    """
    if project is None:
        return False
    get = project.get if isinstance(project, dict) else lambda k: getattr(project, k, None)
    return get("status") in RUNNABLE_STATUSES and get("archived_at") is None


def _ancestor_chain_sql(seed: str) -> str:
    """The CTE ``chain``: each project that *seed* selects, and every project
    above it. The verdict of :data:`_ANCESTOR_RUNNABLE_SQL` and the paths of
    :func:`visible_project_paths` read this one text (§12.8 of
    ``external_agent_access.md``, "it adds no third walk").
    """
    return f"""
WITH RECURSIVE chain AS (
    SELECT id, parent_project_id, status, archived_at
      FROM pm_projects WHERE {seed}
    UNION ALL
    SELECT p.id, p.parent_project_id, p.status, p.archived_at
      FROM pm_projects p JOIN chain c ON p.id = c.parent_project_id
)
"""


#: One project's ancestor chain, itself included, reduced to a single verdict.
#:
#: `bool_and` over the chain: the whole chain must be runnable for the answer to
#: be true, which is "the most restrictive ancestor wins" expressed as SQL.
#: NULL-safe — `bool_and` of an empty chain is NULL, which :func:`
#: is_runnable_with_ancestors` reads as False, so a project id that resolves to
#: nothing fails closed rather than running work in a project nobody can find.
_ANCESTOR_RUNNABLE_SQL = _ancestor_chain_sql("id = CAST(:pid AS uuid)") + """\
SELECT bool_and(status = 'active' AND archived_at IS NULL) FROM chain
"""


async def is_runnable_with_ancestors(db: Any, project_id: Any) -> bool:
    """Is this project runnable, **and every project above it**?

    🔴 **This exists because the WS-27bg slice-1 guards were inconsistent with
    each other, and with the UI.** Measured 2026-08-13 on a real database: the
    lifecycle sweep reads the ROOT project's state, while the recurrence spawn
    and the agent dispatch each read the task's IMMEDIATE project. So a task in
    an *active* subproject beneath a *paused* root was skipped by the sweep and
    **still spawned successors and still dispatched agents** — while
    `ProjectTree` drew that very subproject as "Paused — inherited from a parent
    project". The product said paused and the automation ran.

    A project's state governs its whole subtree, exactly as a
    `pm_project_grants` row on a root does (§3.2), and
    `app/projects/lib/tree.ts::effectiveState` is the same rule on the client.
    Three places computing "is this work live" from three different rows is the
    CLAUDE.md §5 defect; this is the one answer.

    ⚠️ Still derives, still writes nothing (D-PM-26). The walk is bounded by the
    tree's real depth, which the cycle check keeps finite.
    """
    if not project_id:
        return False
    row = (await db.execute(
        text(_ANCESTOR_RUNNABLE_SQL), {"pid": str(project_id)},
    )).scalar()
    return bool(row)

#: `pm_task_statuses.category` — the machine-readable half of a status. Name and
#: colour are the owner's; this is what completion, the personal mirror (§6.1)
#: and automation gates (§6.3) key off. `triage` (WS-27u, migration 164) is the
#: parked-at-the-front-door value that :func:`triage_exclusion_clause` keys off.
#: Triage sits LAST here, which is what the list sort by Status shows
#: (``_CATEGORY_RANK_ARRAY``).
#:
#: This is the ONE written list of stages (task 1792). ``_LIFECYCLE`` and
#: ``STATUS_STAGE_ORDER`` derive from it. Keep it a literal:
#: ``projectToolRows.test.ts`` reads this line and compares it with
#: ``STATUS_CATEGORIES`` in ``statusCategory.ts``.
STATUS_CATEGORIES: tuple[str, ...] = (
    "backlog", "todo", "in_progress", "done", "cancelled", "triage",
)

#: The five stages in lifecycle order: every category but triage.
_LIFECYCLE: tuple[str, ...] = tuple(c for c in STATUS_CATEGORIES if c != "triage")

#: The order a BOARD draws its lanes (task 1792): triage first, then the
#: lifecycle. ONE rule orders status lanes everywhere: stage rank, then
#: ``position``, then ``name``. Position orders lanes INSIDE a stage and never
#: moves a lane into another stage, so a Done row with the lowest position
#: still draws after In progress. Mirrors ``STATUS_CATEGORIES`` in
#: ``workbench/control_plane/src/lib/statusCategory.ts``. An unknown stage
#: sorts last.
STATUS_STAGE_ORDER: tuple[str, ...] = ("triage", *_LIFECYCLE)


def status_order_sql(alias: str = "") -> str:
    """The ONE SQL ``ORDER BY`` body for status lanes: stage, position, name.

    ``alias`` is the table alias with no dot (``"n"`` gives ``n.category``).
    The stage names are constants, never request input.
    """
    a = f"{alias}." if alias else ""
    whens = " ".join(
        f"WHEN '{c}' THEN {i}" for i, c in enumerate(STATUS_STAGE_ORDER)
    )
    return (
        f"CASE {a}category {whens} ELSE {len(STATUS_STAGE_ORDER)} END, "
        f"{a}position, {a}name"
    )


#: The one category the default list reads exclude (WS-27u). A constant rather
#: than a literal in the clause below so the vocabulary word and the predicate
#: cannot drift apart silently.
TRIAGE_CATEGORY = "triage"

#: Categories that close a task: crossing INTO one stamps ``completed_at``,
#: crossing out clears it. ``cancelled`` counts as closed — a cancelled task is
#: not outstanding work, and leaving it open would keep it in every "what is
#: still due" read forever.
CLOSING_CATEGORIES: frozenset[str] = frozenset({"done", "cancelled"})

#: Which closing category means FINISHED, as opposed to abandoned.
#:
#: ⚠️ The two halves of `CLOSING_CATEGORIES` are interchangeable for every read
#: about OPEN work — a cancelled task is not outstanding, and that is all those
#: reads need to know. They stop being interchangeable the moment anything asks
#: what was DELIVERED. A team that cancelled forty tasks did not finish forty
#: tasks, and a metric that adds them makes cancellation the cheapest way to
#: improve itself (§9.12.7(c)).
#:
#: It lives here rather than in the one endpoint that needs it, because which
#: word means "finished" is a fact about the status vocabulary. A literal in a
#: route module is the second vocabulary that `test_projects_analytics`'s
#: shape fence exists to refuse.
COMPLETED_CATEGORY = "done"

#: The category a task carries while somebody is working on it — where a cycle
#: time starts counting (§9.12.7(c)).
STARTED_CATEGORY = "in_progress"

#: `pm_activities.type` — mirrored from the migrations, and the mirror is
#: CHECKED (`test_projects_activity_vocabulary`).
#:
#: It went out of step once and the consequence was total: migration 150 added
#: `attachment` to the database's CHECK, this tuple was not updated, and
#: ``record_activity`` refuses an unknown type BEFORE the insert — so every
#: file upload to a project task answered 422 "Unknown activity type
#: 'attachment'" and rolled back. The 25 attachment tests all passed, because
#: they monkeypatch ``record_activity`` and so never exercised the vocabulary
#: it guards. A tuple that mirrors a migration by hand needs a test that reads
#: the migration; anything else is a comment claiming to be an invariant.
#:
#: `cycle_transfer` (WS-39 SP-1, the cycle migration): the logged move of one
#: unfinished task at the close of a cycle (`cycles.close_cycle`).
ACTIVITY_TYPES: tuple[str, ...] = (
    "comment", "status_change", "field_change", "link", "assignment",
    "agent_run", "sync", "system", "attachment", "mention", "merge",
    "cycle_transfer",
)

#: `pm_projects.source` / `pm_tasks.source`. Tasks carry two extra origins.
PROJECT_SOURCES: tuple[str, ...] = ("manual", "import", "agent")
#: The values that the CHECK on `pm_tasks.source` accepts (migration 146,
#: widened by the EA-6d migration with `mcp`). `test_projects_migration.py`
#: reads the migrations and holds this tuple equal to the last CHECK.
TASK_SOURCES: tuple[str, ...] = (
    "manual", "import", "email", "agent", "automation", "mcp",
)
#: WS-55 EA-6d. The sources that only the server stamps. `mcp` marks a task
#: that an outside agent made through the MCP edge, and `tasks.create_task`
#: sets it from `UserContext.agent`, never from a request body.
#: The one spelling of the agent stamp (``pm_tasks.source``, migration 265).
AGENT_TASK_SOURCE = "mcp"
SERVER_TASK_SOURCES: tuple[str, ...] = (AGENT_TASK_SOURCE,)
#: The sources that a request body may name. A body that names `mcp` gets 422.
#: Each route that reads a source from a request checks it against THIS tuple.
CLIENT_TASK_SOURCES: tuple[str, ...] = tuple(
    s for s in TASK_SOURCES if s not in SERVER_TASK_SOURCES
)
#: Task 6270. The source of a task that a dispatched run (``run_agent``) or a
#: sandbox call (``sandbox``) writes. The usage report counts only `manual`
#: as an act by hand (``routes/admin/usage.py``), so these must not say it.
RUN_TASK_SOURCE = "agent"


def acting_task_source(user: UserContext, stated: str | None) -> str | None:
    """The ``pm_tasks.source`` that a task write of *user* stamps.

    A signed agent gets ``mcp``. A dispatched run or a sandbox call gets
    ``agent`` when *stated* is missing or ``manual``. A run keeps a source
    that names where the task came from, such as ``email``. A member's own
    request keeps *stated*. Fence: ``tests/unit/test_task_source_writers.py``.
    """
    if user.agent is not None:
        return AGENT_TASK_SOURCE
    if (user.run_agent or user.sandbox is not None) and stated in (None, "manual"):
        return RUN_TASK_SOURCE
    return stated


#: Node kinds in the projects tree (migration 193). Mirrors the CHECK the
#: migration adds — test_projects_node_kind.py reads the SQL file, because a
#: hand-mirrored constraint without that test is a comment claiming to be an
#: invariant (the migration-150 lesson).
NODE_KINDS: tuple[str, ...] = ("project", "folder")

#: WS-39 SP-3a (`project_management_app.md` §13.1, D195). The five work styles
#: of the catalogue, in the order of the picker. `pm_projects.work_style` holds
#: one of them. The migration CHECK holds only the length, so this tuple is the
#: list. `workbench/.../app/projects/lib/workStyle.ts` keeps the same keys in
#: the same order, and `tests/unit/test_project_work_style.py` holds the two
#: equal.
WORK_STYLES: tuple[str, ...] = ("flow", "sprints", "shape_up", "plan", "personal")
#: The styles that a member can pick today. The other three show in the picker,
#: disabled. A style becomes live when its blocks ship (the slices of WM).
LIVE_WORK_STYLES: tuple[str, ...] = ("flow", "sprints")
#: The style of a node that nobody set: the column DEFAULT of the migration.
DEFAULT_WORK_STYLE = "flow"


def validate_work_style(values: dict[str, Any]) -> None:
    """422 on a work style that the picker cannot set, before any SQL runs.

    A no-op when ``work_style`` is not in ``values``. ``null`` is refused: the
    column is NOT NULL, and a node always has a style. An unknown value and a
    style that is not live yet are refused with words that name the choices.
    The message never echoes a long value back.
    """
    if "work_style" not in values:
        return
    style = values["work_style"]
    if style is None:
        raise HTTPException(
            status_code=422,
            detail="A node always has a work style. Pick Flow or Sprints.",
        )
    if not isinstance(style, str) or style not in WORK_STYLES:
        shown = str(style)[:40]
        raise HTTPException(
            status_code=422,
            detail=(
                f"Unknown work style '{shown}'. One of: {list(WORK_STYLES)}."
            ),
        )
    if style not in LIVE_WORK_STYLES:
        raise HTTPException(
            status_code=422,
            detail=(
                f"The work style '{style}' is not available yet. Pick one of: "
                f"{list(LIVE_WORK_STYLES)}."
            ),
        )


#: The depth cap on PROJECT generations: space=1, project=2, subproject=3.
#: Folders are transparent to this count and never extend it.
MAX_PROJECT_GENERATIONS = 3


def node_kind(value: object) -> str:
    """Resolve a row's kind. NULL reads as 'project' (R6 expand)."""
    return str(value or "project")


#: The four LEVELS a node can occupy. A level is derived from kind plus
#: position — it is never stored, because storing it would let the row and
#: the tree disagree, and the tree is the fact.
NODE_LEVELS: tuple[str, ...] = ("space", "folder", "project", "subproject")

#: The levels that own a run state (owner directive 2026-08-31). A space
#: summarises and a folder groups; neither DOES work, so neither starts,
#: pauses or stops. `RUN_STATES` still describes the axis itself.
RUN_STATE_LEVELS: frozenset[str] = frozenset({"project", "subproject"})


def node_level(kind: str, generation: int) -> str:
    """Which of the four levels this node occupies.

    ``generation`` counts PROJECT ancestors including the node itself — the
    number ``assert_node_grammar`` caps. So generation 1 is a space, 2 a
    project and 3 a subproject; a folder is a folder wherever it sits.
    """
    if node_kind(kind) == "folder":
        return "folder"
    if generation <= 1:
        return "space"
    return "project" if generation == 2 else "subproject"


#: Slots on the categorical ramp (`src/lib/categorical.ts`), 1-based on the
#: wire. Mirrors migration 195's CHECK (194 widened by 195) —
#: test_projects_space_identity.py reads the range out of the SQL.
ICON_SLOT_RANGE: tuple[int, int] = (1, 12)


def validate_icon_slot(value: object) -> None:
    """Refuse a ramp slot the theme has no hue for.

    ⚠️ **Checked HERE and not left to the CHECK constraint.** A value the
    database rejects arrives as an IntegrityError, which this app answers
    with a 500 — an input error reported as a server fault, and unactionable
    to the caller. Measured 2026-08-31: `icon_slot: 9` did exactly that.
    The constraint stays as the backstop; this is the door.
    """
    if value is None:
        return
    low, high = ICON_SLOT_RANGE
    if not isinstance(value, int) or isinstance(value, bool) or not (
        low <= value <= high
    ):
        raise HTTPException(
            status_code=422,
            detail=(
                f"icon_slot must be a whole number from {low} to {high} — "
                f"a slot on the theme's categorical ramp, not a colour."
            ),
        )


def assert_run_state_allowed(level: str) -> None:
    """Only a project or a subproject carries a run state.

    Refused rather than ignored: a PATCH that silently dropped `status`
    would report 200 and change nothing, which is the shape of bug that
    takes a week to notice. The menu does not offer the states on these
    levels either — this is the fence behind that courtesy.
    """
    if level in RUN_STATE_LEVELS:
        return
    does = "summarises the work below it" if level == "space" else (
        "groups the projects below it"
    )
    raise HTTPException(
        status_code=422,
        detail=(
            f"A {level} has no run state. It {does}, and only a project or "
            f"a subproject can be started or paused."
        ),
    )


def is_team_space(node: Any) -> bool:
    """True when ``node`` is a team SPACE: a team root of kind project.

    A personal root is a root too, and it is NOT a space here. It is the
    member's own tree, and it holds the Inbox by design
    (``personal.create_personal_task``). A folder is never a root.
    """
    if getattr(node, "parent_project_id", None) is not None:
        return False
    if getattr(node, "personal_owner", None):
        return False
    return node_kind(getattr(node, "kind", None)) == "project"


def assert_not_archived(node: Any, *, then: str) -> None:
    """Refuse a NEW placement under an archived project (WS-64).

    A child filed under an archived parent kept ``archived_at`` NULL, so it
    showed in the lists the archive hides. ``then`` finishes the advice, for
    example ``"Create the task in"``. It must read before
    ``" an active project, or unarchive this one first."``.

    Call it AFTER the visibility load, as :func:`assert_holds_tasks` is, so a
    caller who cannot see the node gets 404 (R5). It judges a NEW placement
    only. Reads, edits, and moves OUT of an archived project still work.
    """
    if getattr(node, "archived_at", None) is not None:
        name = str(getattr(node, "name", "") or "").strip() or "This project"
        raise HTTPException(
            status_code=422,
            detail=f"{name} is archived. {then} an active project, or "
                   f"unarchive this one first.",
        )


#: ARC-2b (spec ``one_projects_app.md`` §9b.6 rule 2). The one sentence that a
#: task write into an archived project answers, over HTTP 409. Chat and MCP
#: reach the same routes and so show the same words.
ARCHIVED_PROJECT_REFUSAL = _ARCHIVED_PROJECT_REFUSAL


def assert_project_open_for_writes(project: Any) -> None:
    """Refuse a task write into a project with ``archived_at`` (ARC-2b).

    ``archive_node`` stamps ``archived_at`` on every project of the subtree,
    so the project row alone decides. No ancestor walk. Call it AFTER the
    visibility load, so a caller who cannot see the project gets 404 (R5).
    It does not live inside ``load_visible_task`` or ``load_visible_project``,
    because those also serve reads. A member's own overlay
    (``pm_task_personal``) and the agent-run routes are not project work and
    never call it. The one exception is the reopen of a closed task
    (``personal.reopen_if_closed``), because it changes the status. The
    subtree acts skip or refuse a subtask in an archived project
    (``cascade.in_archived_project``).
    """
    if getattr(project, "archived_at", None) is not None:
        raise HTTPException(status_code=409, detail=ARCHIVED_PROJECT_REFUSAL)


async def project_is_archived(db: Any, project_id: str) -> bool:
    """True when the project row carries ``archived_at`` (ARC-2b)."""
    row = (await db.execute(
        text(
            "SELECT archived_at FROM pm_projects "
            "WHERE id = CAST(:project_id AS uuid)"
        ),
        {"project_id": str(project_id)},
    )).fetchone()
    return row is not None and row.archived_at is not None


async def assert_task_id_project_open(db: Any, task_id: str) -> None:
    """:func:`assert_project_open_for_writes` for the project of a task id.

    For a route that holds a task id and no task row, such as the edit of a
    comment. The caller has already proved that they may see the task.
    """
    row = (await db.execute(
        text(
            "SELECT p.archived_at FROM pm_tasks t "
            "JOIN pm_projects p ON p.id = t.project_id "
            "WHERE t.id = CAST(:task_id AS uuid)"
        ),
        {"task_id": str(task_id)},
    )).fetchone()
    if row is not None:
        assert_project_open_for_writes(row)


async def assert_task_project_open(db: Any, task: Any) -> None:
    """:func:`assert_project_open_for_writes` for the project of *task*.

    *task* is a row that ``load_visible_task`` returned. One extra read of
    ``archived_at`` on the task's own project, with no visibility clause: the
    caller already proved they may see the task.
    """
    if await project_is_archived(db, str(task.project_id)):
        raise HTTPException(status_code=409, detail=ARCHIVED_PROJECT_REFUSAL)


def assert_task_takes_new_work(task: Any) -> None:
    """Refuse a NEW assignee or a NEW link on an archived task (task 7325).

    ``one_projects_app.md`` §9b.6 rule 5. An archived task is on no list, so
    the person who gets it never sees it. A claim and the add to a cycle
    refuse it with the same words. Call it AFTER the visibility load (R5).
    A removal never calls it, and a comment does not: a note is a record.
    """
    if getattr(task, "archived_at", None) is not None:
        raise HTTPException(status_code=409, detail=ARCHIVED_TASK_REFUSAL)


def assert_holds_tasks(node: Any, *, then: str) -> None:
    """Refuse a task placed on a node that holds no tasks (one rule, D-PM).

    ``project_management_app.md`` §"What each level does": a space and a
    folder hold no tasks. A space shows a dashboard of its subtree and no
    board, so a task filed on one sits where no project view draws it.
    Measured 2026-10-26: the chat filed six tasks on a space, and the member
    found none of them.

    ``then`` finishes the advice, for example ``"Create the task in"``. It
    must read before ``" a project inside it."``.

    Call it AFTER the visibility load, so a caller who cannot see the node
    gets 404 and never learns from a 422 that it exists (R5). It judges a
    NEW placement only. A task that already sits on a space still reads,
    edits and moves out, because none of those place it.
    """
    if node_kind(getattr(node, "kind", None)) == "folder":
        raise HTTPException(
            status_code=422,
            detail=f"A folder holds projects, not tasks. {then} a project "
                   f"inside it.",
        )
    if is_team_space(node):
        name = str(getattr(node, "name", "") or "").strip() or "This node"
        raise HTTPException(
            status_code=422,
            detail=f"{name} is a space. A space holds projects, not tasks. "
                   f"{then} a project inside it.",
        )


def assert_node_grammar(
    *,
    kind: str,
    parent_kind: str | None,
    parent_generation: int,
    subtree_depth: int = 1,
) -> None:
    """The tree grammar, as one pure function (owner directive 2026-08-31).

    space (root) → [folder] → project → [folder] → subproject — and stop.

    ``parent_kind`` is None at a root. ``parent_generation`` counts the
    parent's PROJECT ancestors, itself included (a folder reports its
    nearest project ancestor's count). ``subtree_depth`` is the longest
    project chain inside the node being placed, itself included — 1 for a
    new project, 0 for a new folder, larger when a move carries a subtree.

    Pure on purpose: create and move both call it, and the hermetic suite
    can exercise every refusal without a database (R8 stays honest — the
    SQL that FEEDS these numbers is proven against a real ladder).
    """
    if kind == "folder":
        if parent_kind is None:
            raise HTTPException(
                status_code=422,
                detail="A folder cannot be a space. Create it inside a "
                       "space or a project.",
            )
        if parent_kind == "folder":
            raise HTTPException(
                status_code=422, detail="A folder cannot hold another folder.",
            )
        # max(_, 1): an EMPTY folder still reserves one generation for the
        # children it exists to hold — a folder under a subproject could
        # legally contain nothing, which is a refusal, not a placement.
        if parent_generation + max(subtree_depth, 1) > MAX_PROJECT_GENERATIONS:
            raise HTTPException(
                status_code=422,
                detail="Too deep: a folder here could only hold nodes below "
                       "the subproject level, and subprojects are the floor.",
            )
        return
    if parent_generation + subtree_depth > MAX_PROJECT_GENERATIONS:
        raise HTTPException(
            status_code=422,
            detail="A subproject is the lowest level — it cannot contain "
                   "projects. Break the work down with tasks and subtasks.",
        )


def assert_folder_converts(
    *,
    parent_kind: str | None,
    parent_generation: int,
    children: list[tuple[str, int]],
    kept: frozenset[str] = frozenset(),
) -> None:
    """May a folder become a project where it sits? (WS-64 OP-10, D-OP-16.)

    ``children`` holds each project directly inside the folder, as
    ``(name, depth)``. ``depth`` is the longest project chain in that
    child's subtree, the child included. A folder cannot hold a folder, so
    each direct child is a project.

    :func:`assert_node_grammar` decides, as for a create and a move: the
    converted node is a project whose ``subtree_depth`` is 1 plus the
    deepest child. This function adds only the words. When the grammar
    refuses, the 422 names each child project that is too deep, so the
    member knows what to move. Pure, so the hermetic suite tests each case.

    ``kept`` holds the names of the children that are team nodes, which
    migration 297 kept under a personal tree. The owner of the tree cannot
    move one, so the 422 says who can (OP-10 fix round 1).
    """
    depth = 1 + max((d for _, d in children), default=0)
    try:
        assert_node_grammar(
            kind="project",
            parent_kind=parent_kind,
            parent_generation=parent_generation,
            subtree_depth=depth,
        )
    except HTTPException as refused:
        # The project chain that may sit below the new project.
        room = MAX_PROJECT_GENERATIONS - parent_generation - 1
        blockers = sorted(name for name, d in children if d > room)
        if not blockers:
            raise
        names = ", ".join(f"'{n}'" for n in blockers)
        team = [n for n in blockers if n in kept]
        if team:
            mine = ", ".join(f"'{n}'" for n in blockers if n not in kept)
            head = (
                "This folder is inside a project, so as a project it would "
                "be a subproject, and a subproject cannot hold projects."
                if room <= 0 else
                f"{names} have sub-projects of their own, and those would go "
                f"below the lowest level."
            )
            parts = [head]
            if mine:
                parts.append(f"Move {mine} out of the folder first.")
            parts.extend(
                f"'{n}' is team work. A lead of '{n}' or a Projects admin "
                f"can move it." for n in team
            )
            raise HTTPException(
                status_code=422, detail=" ".join(parts),
            ) from refused
        if room <= 0:
            detail = (
                f"This folder is inside a project, so as a project it would "
                f"be a subproject, and a subproject cannot hold projects. "
                f"Move {names} out of the folder first."
            )
        else:
            detail = (
                f"{names} have sub-projects of their own, and those would go "
                f"below the lowest level. Move their sub-projects out first, "
                f"or move the project out of the folder."
            )
        raise HTTPException(status_code=422, detail=detail) from refused


#: The one system task type. Its only rule — an Epic cannot have a parent —
#: makes it structurally the root level (§3.4). There is deliberately no
#: 'Subtask' type: a subtask is a task with a parent.
EPIC_TYPE_NAME = "Epic"

#: How far up a parent chain a cycle check walks before refusing. Paca's bound,
#: for Paca's reason: a real hierarchy never approaches it, and an unbounded
#: walk over corrupted data is an unbounded query.
MAX_DEPTH = 50

MAX_PAGE_SIZE = 100

#: The permission that opens the whole portfolio — every project, granted or
#: not. D14 measured `data:org:read` at **zero** consumers, so "manager has
#: org-wide visibility" was a name; this is deliberately its first, which is why
#: granting it is registered as an owner gate.
ORG_READ = "data:org:read"

#: Who may reshape a project rather than work inside it — migration 196.
#:
#: Owner directive 2026-09-06: *"you need to have the appropriate permissions
#: set in the organization by an admin to be able to make these high-level
#: changes to the projects and the settings of the project (so that it is not
#: mismanaged by the team)"*. Granted to `admin` and `manager` by that
#: migration; `owner` already holds `*`.
#:
#: The boundary is not seniority, it is blast radius. Creating and moving TASKS
#: stays open to anyone who has the project, because that is the work. Choosing
#: which status set a project uses, or editing the lanes in it, changes
#: everybody's board at once and can stamp `completed_at` across a whole
#: category — an administrative act wearing an editor's clothes.
SETTINGS_WRITE = "projects:settings:write"

#: The words of the 403 a settings write answers. ``describe_status_set``
#: returns the same words as ``edit_refusal``, so a chat tool that checks
#: before its card quotes the server and never writes its own (owner
#: directive 2026-10-07, ``projects_agent_parity.md`` §16).
SETTINGS_REFUSAL = (
    "Changing a project's settings needs the "
    f"'{SETTINGS_WRITE}' permission. Ask an organization admin to "
    "grant it to your role."
)


def can_manage_settings(user: UserContext | None) -> bool:
    """May *user* change a project's settings? THE one predicate.

    :func:`assert_can_manage_settings` (the write) and ``may_edit`` on
    ``GET /nodes/{id}/status-set`` (the read a tool asks before its card)
    both call this, so the answer before the card is the answer of the write.
    Fence: ``tests/unit/test_projects_agent_grants.py`` (R8, both ways).
    """
    return user is not None and user.has_permission(SETTINGS_WRITE)


def assert_can_manage_settings(user: UserContext) -> None:
    """Refuse a settings write to a caller without :data:`SETTINGS_WRITE`.

    403 rather than 404: the caller can already SEE this project (every route
    that calls this has loaded it through the visibility check first), so
    hiding the endpoint would only tell them the same thing less clearly.
    Naming the permission is what lets them ask their admin for it by name.
    """
    if can_manage_settings(user):
        return
    raise HTTPException(status_code=403, detail=SETTINGS_REFUSAL)


#: What a caller whose email the directory does not know is told when they try
#: to CREATE something. Reads never say this — they simply see nothing (§D-MT-1).
NO_ORGANIZATION = "Your account is not attached to an organization."


# ── Models ──────────────────────────────────────────────────────────────────
#
# Output model field names are the table's column names, 1:1, so `row_to_model`
# maps any row generically — a column added to a table and its model needs no
# mapper edit, and a column added to only one shows up as a missing field rather
# than a silently dropped value. Input models are all-optional: the same model
# serves POST and PATCH, with create-time requirements checked at the call site.

class ProjectModel(BaseModel):
    id: str
    name: str
    description: str | None = None
    parent_project_id: str | None = None
    #: 'project' or 'folder' (migration 193). NULL rows read as 'project' —
    #: resolve through `node_kind`, never `row.kind` directly.
    kind: str | None = None
    #: Migration 196 — this node keeps its own status set, rather than reading
    #: the nearest owner's above it. Sent so a "Copy statuses from" picker can
    #: refuse a node that only borrows lanes (owner ask, 2026-10-10). Already in
    #: every row: the reads are `SELECT *`. None from a row that predates it.
    owns_statuses: bool | None = None
    #: Migration 194 — a themed icon NAME and a categorical ramp SLOT (1..8),
    #: never a colour. Meaningful on a space; NULL = the level's default.
    icon: str | None = None
    icon_slot: int | None = None
    task_prefix: str | None = None
    status: str = "active"
    lead: str | None = None
    position: float | None = None
    source: str = "manual"
    clickup_id: str | None = None
    clickup_kind: str | None = None
    # WS-27z — the lifecycle policy (migration 166). ROOT rows only carry a
    # meaningful value; the sweep reads the root's and the subtree inherits.
    archive_after_months: int | None = None
    close_after_months: int | None = None
    timezone: str = "UTC"
    #: WS-39 SP-3a (migration 505). How the team of this node works: one of
    #: :data:`WORK_STYLES`. A row from before the column reads the default.
    work_style: str = DEFAULT_WORK_STYLE
    created_by: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    archived_at: str | None = None
    #: WS-27bg (migration 171) — which project's archive filed this row. Itself
    #: when archived directly, an ancestor when swept in with its subtree. It is
    #: what makes unarchive reversible; see the migration header.
    archived_root_id: str | None = None

    @field_validator("work_style", mode="before")
    @classmethod
    def _null_style_is_the_default(cls, value: Any) -> str:
        # `row_to_model` reads a column a row lacks as NULL: a fake row, or a
        # read that named its columns. The column itself is NOT NULL.
        return value if value else DEFAULT_WORK_STYLE


class ProjectIn(BaseModel):
    name: str | None = None
    description: str | None = None
    parent_project_id: str | None = None
    # Create-time only: the write path refuses a kind change on PATCH — a
    # folder full of subprojects becoming a project would dodge the grammar.
    kind: str | None = None
    # Migration 194 — Space Settings writes these two. Root nodes only.
    icon: str | None = None
    icon_slot: int | None = None
    task_prefix: str | None = None
    status: str | None = None
    lead: str | None = None
    position: float | None = None
    source: str | None = None
    # WS-27z — settable on ROOT projects only (the write path refuses a child).
    archive_after_months: int | None = None
    close_after_months: int | None = None
    timezone: str | None = None
    # WS-39 SP-3a — any node, set by hand, no inheritance. The write path
    # checks it with `validate_work_style` before any SQL runs.
    work_style: str | None = None


class TaskModel(BaseModel):
    id: str
    project_id: str
    #: ``None`` when the caller cannot see the root (task 6656, row HP-3b), and
    #: then ``root_hidden`` is true. :func:`mask_task_roots` writes the two.
    #: Code that acts on the root reads the ROW, never this field.
    root_project_id: str | None = None
    root_hidden: bool = False
    task_number: int | None = None
    parent_task_id: str | None = None
    type_id: str | None = None
    status_id: str
    title: str
    description: str | None = None
    #: The shared priority, 0-3. D78: the matrix reads Important as
    #: ``importance >= 2`` (`tasks/priority.py::IMPORTANT_AT`).
    importance: int | None = None
    #: D78 (migration 218). The matrix's shared Leveraged input. The column is
    #: nullable, and this model reads NULL as ``False``.
    leveraged: bool = False
    estimate_mins: int | None = None
    start_date: str | None = None
    due_at: str | None = None
    completed_at: str | None = None
    tags: list[str] = []
    #: WS-27l — values keyed by `pm_custom_fields.field_key`. Always present,
    #: never null: "no custom values" and "they have not loaded" must not be the
    #: same thing to a client.
    custom_fields: dict = {}
    created_by: str | None = None
    source: str = "manual"
    clickup_id: str | None = None
    clickup_synced_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    archived_at: str | None = None
    #: Migration 210. The task this one was folded into, or ``None``.
    #:
    #: ⚠️ Always accompanied by `archived_at`, and the database enforces it
    #: (`pm_tasks_merged_is_archived`). A client may treat this as "and it is
    #: on the Archived shelf" without checking, which is what lets the
    #: archive surface list merged tasks with no second query.
    merged_into_task_id: str | None = None
    merged_at: str | None = None
    merged_by: str | None = None
    #: This task's place in ONE saved view's hand-arranged order, joined from
    #: `pm_view_task_positions` when the caller names a `view_id`.
    #:
    #: ⚠️ **Read-only, and on `TaskModel` rather than `TaskIn` for that
    #: reason.** It is a JOIN PRODUCT, not a `pm_tasks` column — putting it on
    #: the input model would let a caller write a field the table does not
    #: have. (It landed there for one commit. Caught by the test below, which
    #: asks `TaskModel.model_fields`.) A drag writes order through
    #: `PUT /views/{id}/positions`, and only through that.
    #:
    #: ⚠️ **Nothing read this table for weeks.** `GET /projects/tasks`
    #: selected `t.*` and joined nothing, so every row arrived with
    #: `view_position` undefined, `board.sortForView` sent them all down its
    #: `created_at` branch, and a drag inside a column was a silent no-op —
    #: the card animated back to where it started (H-64).
    #:
    #: ⚠️ `row_to_dict` FILTERS through this model, so a column added to the
    #: SELECT and not to the model is dropped without a word.
    view_position: float | None = None
    #: MCP-G5. The depth of the row under the parent that `GET /projects/tasks`
    #: was asked about with `include_descendants` (1 = a direct child). A JOIN
    #: PRODUCT, like `view_position`: `None` on every other read.
    depth: int | None = None
    #: WS-55 EA-12a (external_agent_access.md §12.1, EA12-10). The derived
    #: state of the task's newest open agent run: ``queued``, ``working``,
    #: ``awaiting``, ``answered``, ``stopping``, ``stale`` or ``failed``.
    #: ``None`` with no open run. A JOIN PRODUCT, like ``view_position``:
    #: ``filters.attach_agent_state`` fills it on the list rows and on
    #: ``GET /projects/tasks/{id}``. Every other read leaves it ``None``.
    agent_state: str | None = None
    #: The same run's client stamp (``mcp:<slug>``) and member, for the pill
    #: text ("Waiting for <member>", "<client> working"). ``None`` with no run.
    agent_client_via: str | None = None
    agent_member_email: str | None = None
    #: WS-55 EA-13d (EA3-41). The first line of the newest `thought`,
    #: `response` or `elicitation` of that run, at most 140 characters, for the
    #: hover of the pill. Filled by ``attach_agent_state``, as the three above.
    agent_note: str | None = None
    #: WS-MCP SW-7b. The display label that the agent gave its session, at
    #: most 40 characters, for "Claude Code (backend-worker-3)" on the card.
    #: Display data only. Filled by ``attach_agent_state``, as the four above.
    agent_label: str | None = None
    #: WS-55 EA-13d (EA3-48). The ONE pull request chip of the task:
    #: ``{repo, number, state, checks_state, checks_summary, url, title,
    #: merged_at, more}``, or ``None``. ``filters.attach_pr_chip`` fills it in
    #: the same call as the agent state, one batched query for the list.
    pr: dict | None = None
    #: WS-55 EA-13e (EA3-49). True when the agent-worked rule of
    #: ``agent_worked.py`` holds now. ``filters.attach_agent_worked`` fills it.
    agent_worked: bool | None = None
    #: WS-39 WM-5 (migration 516). The Goal of this epic, across projects, or
    #: ``None``. Only an epic carries it (:func:`assert_goal_link`).
    goal_task_id: str | None = None

    @field_validator("leveraged", mode="before")
    @classmethod
    def _null_leveraged_is_false(cls, value: Any) -> bool:
        # Rows from before migration 218, and a fake row that has no such
        # column, both carry NULL. The matrix reads that as not leveraged.
        return bool(value) if value is not None else False

    @field_validator("root_hidden", mode="before")
    @classmethod
    def _unmasked_until_the_mask(cls, value: Any) -> bool:
        # No column holds the flag, so each row reads NULL here.
        return value is True


class TaskIn(BaseModel):
    project_id: str | None = None
    parent_task_id: str | None = None
    type_id: str | None = None
    status_id: str | None = None
    title: str | None = None
    description: str | None = None
    importance: int | None = None
    #: D78. The shared Leveraged input of the priority matrix.
    leveraged: bool | None = None
    estimate_mins: int | None = None
    start_date: str | None = None
    due_at: str | None = None
    tags: list[str] | None = None
    custom_fields: dict | None = None
    source: str | None = None


class TaskPatchIn(TaskIn):
    """The body of ``PATCH /tasks/{id}``: :class:`TaskIn`, and a done date.

    ``completed_at`` is a PATCH-only key (UNDO-1 round 2). Undo of a Reopen
    sends the task back to its done lane with the date it held. The server
    honours it ONLY when the same write moves the task INTO a closing
    category (``apply_status_transition``). ``POST /tasks`` does not take it.
    """

    completed_at: str | None = None
    #: WS-MCP SW-23. The Check of the task, a read-only command. A PATCH that
    #: changes it clears the last result (``checks.check_patch_values``). A
    #: write that sends it while ``agent_task_checks_enabled`` is off gets
    #: 422. Not on ``TaskIn``, so only this PATCH and ``POST /tasks`` take it.
    check_text: str | None = None
    #: WS-39 WM-5 (migration 516). The Goal of this epic. ``None`` clears the
    #: link, also while the flag is off. :func:`assert_goal_link` holds the
    #: rules, and a write that sends a Goal while ``PROJECTS_GOALS_ORGS`` does
    #: not hold the org gets 422.
    goal_task_id: str | None = None


class StatusModel(BaseModel):
    id: str
    project_id: str
    name: str
    color: str = "gray"
    position: int = 0
    category: str = "todo"
    is_default: bool = False


class TypeModel(BaseModel):
    id: str
    #: ``None`` is ORG-WIDE (WS-27bj, migration 175) — and it is on the wire
    #: because a client cannot otherwise tell a row it may edit from one that
    #: belongs to the whole organization, which is exactly the difference
    #: between an enabled pencil and a 409.
    project_id: str | None = None
    name: str
    icon: str | None = None
    color: str | None = None
    is_default: bool = False
    is_system: bool = False
    #: WS-27ae / P-28 (migration 168). Carries §3.4's root-level rule. Read by
    #: `core.is_epic_type`, written through `admin.create_type`/`patch_type`,
    #: and on the wire so a picker can tell a member WHY a type refuses a
    #: parent instead of surfacing it as an unexplained 422.
    is_epic: bool = False
    #: WS-39 WM-5 (migration 516). A task of this type is a Goal. Read by
    #: :func:`is_goal_type`, written through ``admin.create_type``/``patch_type``.
    is_goal: bool = False


class ActivityModel(BaseModel):
    id: str
    task_id: str | None = None
    project_id: str | None = None
    #: Migration 208. The comment this comment answers, or ``None``.
    #:
    #: ONE level deep, and the cap is enforced in ``add_comment`` because a
    #: CHECK cannot read the row it points at. Present on EVERY activity shape
    #: rather than on a comment-only model: the timeline is one stream of one
    #: type, and a second row shape for replies is the split that makes a
    #: client guess which one it is holding.
    parent_id: str | None = None
    type: str
    body: str | None = None
    meta: dict | None = None
    created_by: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class GrantModel(BaseModel):
    id: str
    project_id: str
    subject: str
    created_by: str | None = None
    created_at: str | None = None
    #: WS-64 PJM-1 (D-OP-18). ``member``, ``admin`` or ``None`` (a member).
    role: str | None = None


class ViewModel(BaseModel):
    id: str
    project_id: str
    name: str
    view_type: str = "list"
    config: dict | None = None
    position: float | None = None
    created_by: str | None = None


class ListResponse(BaseModel):
    """The one list shape every collection endpoint returns."""

    rows: list[dict]
    total: int


#: A uuid in the one form that both Python and Postgres read the same way
#: (task 4513). ASCII hex only, so no full-width digit and no newline passes.
_PLAIN_UUID = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)

#: The largest row offset that a paged read sends (task 4513). Far past any
#: real table, and inside a Postgres bigint.
MAX_OFFSET = 2**62


class Page:
    """Pagination, declared once and bound by every paginated route.

    A FastAPI class dependency rather than two repeated parameters per handler,
    for the CRM's reason (``routes/crm/records.py::ListParams``): the contract
    is supposed to be the same everywhere, and the way that stops being true is
    one endpoint quietly growing a different cap. ``le=`` enforces the ceiling
    here, so a caller asking for 10 000 rows gets a 422 rather than a slow
    answer.

    It also keeps the routes **callable directly** — a bare ``page: int =
    Query(1)`` default is a ``Query`` object, not an ``int``, so the hermetic
    tests could not call the handler without FastAPI resolving it first.
    """

    def __init__(
        self,
        page: int = Query(1, ge=1),
        page_size: int = Query(50, ge=1, le=MAX_PAGE_SIZE),
    ) -> None:
        self.page = page
        self.page_size = page_size

    @property
    def limit(self) -> int:
        return self.page_size

    @property
    def offset(self) -> int:
        """A page past the last one is empty. The cap keeps the offset in a
        Postgres bigint, so a huge ``page`` is an empty page and not a 500
        (task 4513)."""
        return min((self.page - 1) * self.page_size, MAX_OFFSET)


#: The deterministic tail EVERY sort ends with (WS-27w item 4, P-6). Without
#: it two tasks that tie on the sort key have no total order, and a tie
#: straddling a page boundary appears on both pages — or neither — depending
#: on the plan. ``{dir}`` is the direction slot the endpoint formats in.
SORT_TIEBREAK = "t.created_at {dir}, t.id {dir}"

#: :data:`STATUS_CATEGORIES` in lifecycle order, as a SQL array literal for the
#: semantic status sort. Built from the tuple rather than written twice, so the
#: rank can never drift from the vocabulary the CHECK mirrors.
_CATEGORY_RANK_ARRAY = "ARRAY[" + ", ".join(f"'{c}'" for c in STATUS_CATEGORIES) + "]"

#: The priority matrix as ONE sortable number (D78, 2026-09-24).
#:
#: The expression is ``8 - rank``, where rank is the matrix cell order 1..7
#: (`tasks/priority.py::CELL_META`). So a DESC sort puts the most pressing
#: cell first, which is what "desc" meant for the old 0-3 `importance` sort.
#: The sort KEY stays ``importance``, because clients and saved views name it.
#:
#: * Important is ``importance >= 2`` (`IMPORTANT_AT`). NULL reads as 0.
#: * Leveraged is ``pm_tasks.leveraged``. NULL reads as false.
#: * Urgent is a due date that is past or within 48 hours
#:   (`DEFAULT_URGENT_WINDOW_HOURS`). No due date is never urgent.
#:
#: ⚠️ This SQL is a mirror of `cell_for_inputs`. `test_priority_shared.py`
#: evaluates it for all eight input combinations against the Python rank.
_IMP = "(COALESCE(t.importance, 0) >= 2)"
_LEV = "COALESCE(t.leveraged, false)"
_URG = "(t.due_at IS NOT NULL AND t.due_at <= now() + interval '48 hours')"
PRIORITY_RANK_SQL = (
    "(8 - CASE"
    f" WHEN {_LEV} AND {_IMP} AND {_URG} THEN 1"
    f" WHEN {_IMP} AND {_URG} THEN 2"
    f" WHEN {_LEV} AND {_IMP} THEN 3"
    f" WHEN {_IMP} THEN 4"
    f" WHEN {_LEV} AND {_URG} THEN 5"
    f" WHEN {_LEV} THEN 6"
    " ELSE 7 END)"
)

#: Wire sort key → the ORDER BY fragment it may use, with ``{dir}`` as the
#: direction slot. This dict IS the allowlist: anything not a key here is a
#: 422, never a silent fall back to the default.
#:
#: Two rules, both pinned structurally (``test_projects_hardening``):
#:
#: * ``status`` is SEMANTIC — category rank in lifecycle order, then the lane's
#:   own board position, never the status NAME (P-6). Alphabetical status sort
#:   puts "Backlog" before "Done" only by accident of language, and every lane
#:   rename reshuffles the list.
#: * every entry ends with :data:`SORT_TIEBREAK`, so the order is total and
#:   pagination never straddles a tie.
TASK_SORTS: dict[str, str] = {
    "created_at": SORT_TIEBREAK,
    "updated_at": f"t.updated_at {{dir}} NULLS LAST, {SORT_TIEBREAK}",
    "due_at": f"t.due_at {{dir}} NULLS LAST, {SORT_TIEBREAK}",
    "importance": f"{PRIORITY_RANK_SQL} {{dir}} NULLS LAST, {SORT_TIEBREAK}",
    "title": f"t.title {{dir}}, {SORT_TIEBREAK}",
    "task_number": f"t.task_number {{dir}} NULLS LAST, {SORT_TIEBREAK}",
    "completed_at": f"t.completed_at {{dir}} NULLS LAST, {SORT_TIEBREAK}",
    "status": (
        f"(SELECT array_position({_CATEGORY_RANK_ARRAY}, s.category)"
        f" FROM pm_task_statuses s WHERE s.id = t.status_id) {{dir}} NULLS LAST, "
        f"(SELECT s.position FROM pm_task_statuses s WHERE s.id = t.status_id)"
        f" {{dir}} NULLS LAST, {SORT_TIEBREAK}"
    ),
}

DIRECTIONS: dict[str, str] = {"asc": "ASC", "desc": "DESC"}

#: Columns declared ``JSONB`` in migration 145. asyncpg has no codec for a bare
#: Python dict, so these are serialized here and cast in the statement.
JSONB_COLUMNS: frozenset[str] = frozenset({
    "meta", "config", "clickup_snapshot",
    # WS-27l. Same rule, same reason — a bare dict has no asyncpg codec,
    # so it is serialized here and cast in the statement.
    "custom_fields",
    # The personal overlay's Waiting-For subject, {name, email} (188, WS-39
    # S3a-server-2). Genuinely nullable — "I am not waiting on anyone" is the
    # normal state — so it stays OUT of JSONB_OBJECT_COLUMNS below, where an
    # absent value would read as `{}` and put every task on the Waiting list.
    "waiting_on",
    # The task's provenance (211, WS-39 S6d). Email and WhatsApp capture write
    # it through `insert_row`, so it needs the cast and the dump like the
    # rest. Nullable: "captured by hand" is the normal state.
    "origin",
})

#: JSONB columns declared ``NOT NULL DEFAULT '{}'``, where absent means an
#: EMPTY object rather than null. Kept apart from the rest because the
#: distinction is real: ``meta`` genuinely has a "no meta" state, whereas
#: "this task has no custom values" and "they have not loaded" must not read
#: the same to a client (migration 155).
JSONB_OBJECT_COLUMNS: frozenset[str] = frozenset({"custom_fields"})

#: ``TEXT[]``. asyncpg binds a Python list natively, so these must NOT go
#: through the jsonb path — serializing one would store the literal string
#: '["a"]' in a text array column.
ARRAY_COLUMNS: frozenset[str] = frozenset({"tags"})

TIMESTAMP_COLUMNS: frozenset[str] = frozenset({
    "due_at", "completed_at", "archived_at", "clickup_synced_at",
    # The personal overlay's instants (147). Same rule, same reason: bare
    # `text()` declares no column type, so an ISO string would arrive at a
    # timestamptz as text.
    "defer_until", "clarified_at",
    # The intake wrapper's reappearance instant (164, WS-27u).
    "snoozed_until",
    # The personal overlay's SCHEDULED BLOCK (187, WS-39 S3a). Four more
    # instants, same rule. ⚠️ Omitting them is not a cosmetic slip: the block
    # would be bound as TEXT to a timestamptz, which is the precise failure this
    # function's docstring describes — and the hermetic fake would keep agreeing,
    # because a fake stores whatever it is handed (R8).
    "scheduled_start", "scheduled_end", "actual_start", "actual_end",
    # The personal overlay's WAITING-FOR instants (188, WS-39 S3a-server-2).
    # Three more, and the same trap one slice later: `expected_by` is the date
    # somebody PROMISED the work by, so it is the one the overdue badge and the
    # nudge scheduler both compare against `now()`. Bound as TEXT it would
    # neither store nor compare.
    "delegated_at", "expected_by", "last_nudged_at",
})
DATE_COLUMNS: frozenset[str] = frozenset({"start_date"})


# ── Wire conversion ─────────────────────────────────────────────────────────

def wire(value: Any) -> Any:
    """One DB value → its JSON-safe form. UUIDs and instants become strings."""
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def from_jsonb(value: Any) -> Any:
    """A ``JSONB`` column as the driver hands it back.

    Raw ``text()`` over asyncpg returns jsonb as a **string** — there is no
    declared column type to decode against — so a model field typed ``dict``
    would reject it. Same rule, same reason, as ``routes/crm/core.py``.
    """
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def row_to_model(row: Any, model: type[BaseModel]) -> Any:
    data: dict[str, Any] = {}
    for name in model.model_fields:
        raw = getattr(row, name, None)
        if name in JSONB_COLUMNS:
            parsed = from_jsonb(raw)
            if parsed is None and name in JSONB_OBJECT_COLUMNS:
                parsed = {}
            data[name] = parsed
        elif name in ARRAY_COLUMNS:
            data[name] = list(raw) if raw is not None else []
        else:
            data[name] = wire(raw)
    return model(**data)


def row_to_dict(row: Any, model: type[BaseModel]) -> dict[str, Any]:
    return row_to_model(row, model).model_dump()


def actor(user: Any) -> str:
    """The acting identity, from the authenticated context only (R3/R4).

    Never from a query parameter or a body field: ``created_by`` is what the
    timeline attributes an action to, and a client-supplied one would let a
    caller write history in somebody else's name.
    """
    email = (getattr(user, "email", None) or "").strip()
    return email or "anonymous"


def notice_actor(user: Any) -> str:
    """The actor of a notification that *user*'s request causes (H-444 gap 5).

    ``agent:<name>`` for a call of a dispatched run (``UserContext.run_agent``,
    set only by branch 1a after the bearer checked), else :func:`actor`. The
    bell already labels an ``agent:`` actor by the agent's name.
    """
    agent = getattr(user, "run_agent", None)
    if isinstance(agent, str) and agent:
        return f"agent:{agent}"
    return actor(user)


async def reader_day_start(db: Any, email: str) -> datetime:
    """The instant that *email*'s own today started: the value of
    ``:day_start`` in ``due_day.overdue_sql`` (RX-5). *email* is the reader, so
    a card and the count of a shared board agree for the one who reads them.
    ``personal`` imports this module, so the import waits for the call."""
    from gateway.routes.projects.personal import member_day_start

    return await member_day_start(db, email)


def now() -> datetime:
    """The one clock this package reads, so tests can freeze it in one place."""
    return datetime.now(UTC)


def hue_values(values: dict[str, Any]) -> dict[str, Any]:
    """Map a colour in a status, type or tag body to one of the six hues (PJP-1).

    The map is ``skill_projects.hues``, the one the chat tools use, so the app
    and the chat store the same value. An empty or null colour stays as it is:
    null clears the field, and the create route keeps its default.
    """
    if values.get("color"):
        values["color"] = hue_of(values["color"])
    return values


def clean_payload(payload: BaseModel) -> dict[str, Any]:
    """A PATCH body → only the fields the caller actually sent.

    ``exclude_unset`` and not ``exclude_none``: sending ``null`` is how a client
    clears a field, and collapsing the two would make "unset" and "clear" the
    same request.
    """
    return payload.model_dump(exclude_unset=True)


# ── Visibility — the grant read model (D-PM-3) ──────────────────────────────

#: The caller's `group:<slug>` subjects. Joined through `app_user` because the
#: grant subject names a group and the session carries an email — and matched
#: case-insensitively on both sides (R10).
#:
#: The last line holds the group to the org of the member (task 6061b). Row
#: level security on `org_group` holds it too, and this line keeps the answer
#: the same on a role that bypasses it. Five modules reuse the statement: they
#: replace the ONE `:email` and append `AND ...` after the last line, so the
#: WHERE clause stays last and `:email` stays single.
_MY_GROUPS_SQL = """
SELECT 'group:' || g.slug AS subject
FROM org_group g
JOIN org_group_member m ON m.group_id = g.id
JOIN app_user au ON au.id = m.user_id
WHERE lower(au.email) = :email AND au.status = 'active'
  AND g.organization_id = au.organization_id
"""

#: The caller's TENANT (WS-29a/b, D-MT-1 (a)). One person belongs to exactly one
#: organization, so `X-User-Email` alone resolves it and no request carries a
#: tenant discriminator. `app_user.email` is globally UNIQUE, which is what makes
#: this a single-row answer rather than a choice the caller could influence.
#:
#: A person with no `app_user` row resolves to NULL, and every clause below then
#: matches nothing — see :attr:`Visibility.organization_id`.
_MY_ORGANIZATION_SQL = """
SELECT au.organization_id AS organization_id
FROM app_user au
WHERE lower(au.email) = :email AND au.status = 'active'
"""

#: Every project in the caller's organization, ignoring grants. This is what
#: ``data:org:read`` means AFTER WS-29b: unrestricted **within a tenant**.
#:
#: ⚠️ **`sealed_at IS NULL` binds the ADMIN too, and that is the whole point of
#: D63.** A sealed tree is a departed member's private workspace. The decision
#: says an admin reading it "must never be an invisible act", and the door it
#: allows is owner-only and LOGGED. An unrestricted clause that skipped this
#: filter would be exactly the invisible act — `data:org:read` is the widest
#: grant in the product, and the People Center holds it.
#:
#: ⚠️ **A member's personal space binds the reader too** (WS-64 OP-9,
#: D-OP-15). A task in a personal tree is shown to its owner only. The
#: ``personal_owner`` line keeps every other member's personal node out of
#: this set, so ``data:org:read`` reads no personal task of somebody else.
#: Migration 297 and ``tree.create_node`` stamp ``personal_owner`` on every
#: node of a personal tree, and leave a TEAM node under it unstamped, so the
#: node's own column is the whole test and a team node stays in. The owner's
#: own nodes stay in, so the owner's reads do not change. Every read that
#: ``project_clause`` or ``task_visibility_clause`` builds takes this line.
#: Fence: ``tests/unit/test_personal_privacy_r8.py``.
_TENANT_PROJECTS_SQL = """
SELECT id FROM pm_projects
WHERE organization_id = CAST(:vis_org AS uuid)
  AND sealed_at IS NULL
  AND (personal_owner IS NULL OR lower(personal_owner) = :vis_email)
"""

#: Projects the caller may see: those carrying a matching grant, plus everything
#: beneath them. The recursion descends from the granted seeds rather than
#: walking each project's ancestry upward — same answer, and it visits a subtree
#: once instead of once per descendant.
#:
#: ⚠️ **`g.organization_id = :vis_org` IS THE SINGLE MOST DANGEROUS LINE IN THIS
#: PACKAGE** (multi_tenancy.md §6). `subject = 'org'` means "everybody", and
#: until a second organization exists that is correct. The moment one is
#: onboarded, an un-tenanted `subject = 'org'` grant hands every project in the
#: deployment to every caller in it. The predicate is on the GRANT row rather
#: than joined through `pm_projects` because D-MT-3 put the key on every table
#: precisely so this needs no join.
#:
#: ⚠️ The parentheses around the three subject arms are load-bearing. Without
#: them `AND` binds tighter than `OR` and the tenant filter would apply to the
#: `subject = 'org'` arm alone — leaving the email and group arms unscoped,
#: which is the same leak wearing a subtler hat.
#:
#: The recursive step repeats the tenant filter. The trigger in migration 161
#: already makes a cross-tenant parent impossible, so this is defence in depth:
#: the closure must not be the thing that would leak if that trigger were ever
#: dropped.
#: ⚠️ **The seal is filtered on BOTH arms, and the seed arm needs a JOIN for
#: it** (D63, migration 215). The grant row carries no `sealed_at`, so the seed
#: has to reach `pm_projects` to read it. Filtering only the recursive step
#: would leave a sealed ROOT visible while hiding its children, which is the
#: worst of the three outcomes: the departed member's workspace still appears,
#: and it appears empty.
#:
#: Filtering the recursive step as well is not redundant. It stops the closure
#: descending THROUGH a sealed Area into anything beneath it, and it means a
#: subtree can be sealed without sealing its parent.
#:
#: ⚠️ **A personal node is its owner's only, on BOTH arms too** (WS-64 OP-9,
#: D-OP-15). A stray ``org``, ``group:`` or email grant on a personal tree,
#: written before OP-6b, shows the tree to nobody but its owner. The seed
#: drops such a grant, and the recursive step stops at any personal node of
#: somebody else. A team node under a personal root carries no
#: ``personal_owner``, so its own grant still seeds it. The seed's line sits
#: AFTER the subject bracket, so nothing but ``AND`` stands between the
#: tenant and that bracket (``test_projects_tenancy.py``).
#: Fence: ``tests/unit/test_personal_privacy_r8.py``.
_VISIBLE_PROJECTS_SQL = """
WITH RECURSIVE granted AS (
    SELECT DISTINCT g.project_id AS id
    FROM pm_project_grants g
    JOIN pm_projects gp ON gp.id = g.project_id
    WHERE g.organization_id = CAST(:vis_org AS uuid)
      AND gp.sealed_at IS NULL
      AND (g.subject = 'org'
           OR lower(g.subject) = :vis_email
           OR g.subject = ANY(:vis_groups))
      AND (gp.personal_owner IS NULL OR lower(gp.personal_owner) = :vis_email)
    UNION
    SELECT p.id
    FROM pm_projects p
    JOIN granted a ON p.parent_project_id = a.id
    WHERE p.organization_id = CAST(:vis_org AS uuid)
      AND p.sealed_at IS NULL
      AND (p.personal_owner IS NULL OR lower(p.personal_owner) = :vis_email)
)
SELECT id FROM granted
"""

#: The projects an outside agent may reach (WS-55 EA-3a, external_agent_access
#: §7.3). :func:`_narrow_for_agent` ANDs a project column into this set, over
#: BOTH arms of :func:`task_visibility_clause`, so a task that the member sees
#: only as its assignee is narrowed too. A sealed tree is always out, so a D63
#: hand-over task stays hidden from an agent even when its member holds it.
#: ``personal_owner`` and ``sealed_at`` are stamped on every node of a tree
#: (personal.py, seal.py), so the task's own project is enough to check.
_AGENT_PROJECTS_SQL = """
SELECT id FROM pm_projects
WHERE organization_id = CAST(:vis_org AS uuid)
  AND sealed_at IS NULL"""

#: Added when the connection's ``include_personal`` is false (D-EA-4).
_AGENT_NOT_PERSONAL_SQL = """
  AND personal_owner IS NULL"""

#: Added when the connection has pins or a left-out list (WS-55 EA-17a,
#: D-EA-12, external_agent_access §10.8). The reach follows the nearest mark.
#:
#: * It starts at each pin. With no pin, it starts at each root of the
#:   organization (:data:`_AGENT_REACH_FROM_ROOTS`), so the reach is every
#:   project less each left-out subtree.
#: * It walks down ``parent_project_id`` and stops at a left-out project, so
#:   that project and every project beneath it stay out.
#: * A pin beneath a left-out project is a start of its own, so the nearest
#:   mark wins. A project that is a pin and left out stays out.
#: * Each step filters by ``:vis_org``. So a pin or a left-out id of another
#:   organization changes nothing, and so does a left-out id that no start
#:   reaches. ``UNION`` ends the walk on a cycle.
#:
#: The walk can only narrow. The seal and the personal switch of
#: :data:`_AGENT_PROJECTS_SQL` still apply to each project it reaches, so a
#: mark on a sealed project, or on a personal one with the switch off,
#: changes nothing. A POSITIVE ``IN``, never ``NOT IN``, because one NULL
#: makes ``NOT IN`` match nothing. The left-out test is a ``NOT (= ANY)`` on
#: one row: a NULL there stops the walk, so it fails closed. ``:vis_pins``
#: and ``:vis_left_out`` bind as ``uuid[]``.
_AGENT_REACH_SQL = """
  AND id IN (
    WITH RECURSIVE reach AS (
        SELECT pp.id FROM pm_projects pp
        WHERE pp.organization_id = CAST(:vis_org AS uuid)
          AND {start}
          AND NOT (pp.id = ANY(CAST(:vis_left_out AS uuid[])))
        UNION
        SELECT c.id FROM pm_projects c
        JOIN reach q ON c.parent_project_id = q.id
        WHERE c.organization_id = CAST(:vis_org AS uuid)
          AND NOT (c.id = ANY(CAST(:vis_left_out AS uuid[])))
    )
    SELECT id FROM reach
  )"""

#: The starts of :data:`_AGENT_REACH_SQL`: the pins, or with no pin, the
#: roots of the organization.
_AGENT_REACH_FROM_PINS = "pp.id = ANY(CAST(:vis_pins AS uuid[]))"
_AGENT_REACH_FROM_ROOTS = "pp.parent_project_id IS NULL"


#: H-444 gap 4 (§6.4, owner answer 88bdf55e). Added when the scope of a
#: dispatched run sets ``email_grants`` false: a project stays in only when
#: an ``org`` grant or a ``group:`` grant of the member reaches it. A grant to
#: the member's own address does not count, so a task that such a grant alone
#: shows stays out of the run. Each step filters by ``:vis_org``. The seal
#: and the personal line of :data:`_VISIBLE_PROJECTS_SQL` still apply,
#: because the clause it narrows keeps them. ``:vis_run_groups`` is a bind of
#: its own, so a statement that drops ``:vis_groups`` still binds it.
_AGENT_SHARED_ONLY_SQL = """
  AND id IN (
    WITH RECURSIVE shared AS (
        SELECT g.project_id AS id FROM pm_project_grants g
        WHERE g.organization_id = CAST(:vis_org AS uuid)
          AND (g.subject = 'org' OR g.subject = ANY(:vis_run_groups))
        UNION
        SELECT c.id FROM pm_projects c
        JOIN shared q ON c.parent_project_id = q.id
        WHERE c.organization_id = CAST(:vis_org AS uuid)
    )
    SELECT id FROM shared
  )"""

#: H-444 gap 4. The pin of a run scope that has no task in reach. No project
#: has this id, so the reach is empty and the run sees nothing.
NO_RUN_REACH = "00000000-0000-0000-0000-000000000000"


def _agent_has_marks(agent: AgentScope) -> bool:
    """True when the connection has pins or a left-out list (D-EA-12 rule 8).

    The ONE test of when :data:`_AGENT_REACH_SQL` runs and its two binds go
    in. ``_refuse_pinned_space`` (``tree.py``) and the pinned branch of the
    edge test the pins alone, on purpose: a connection with only a left-out
    list reaches wide.
    """
    return bool(agent.pinned_projects or agent.left_out_projects)


def _narrow_for_agent(
    clause: str, column: str, agent: AgentScope | None, row_id: str | None = None,
) -> str:
    """*clause*, ANDed with the agent's project set when *agent* is set.

    ⚠️ With ``agent`` None this returns *clause* itself, so every string is
    byte-identical to the human path (fence: ``test_mcp_edge_authority.py``).

    H-444 gap 4: the scope of a dispatched run is an :class:`AgentScope` too
    (:func:`run_scope`). ``email_grants`` false adds
    :data:`_AGENT_SHARED_ONLY_SQL`. *row_id* is the id column of a task row.
    With ``agent.run_task`` set, that one task stays in reach beside the
    project set, and *clause* still applies to it.
    """
    if agent is None:
        return clause
    projects = _AGENT_PROJECTS_SQL
    if not agent.include_personal:
        projects += _AGENT_NOT_PERSONAL_SQL
    if _agent_has_marks(agent):
        start = (
            _AGENT_REACH_FROM_PINS if agent.pinned_projects
            else _AGENT_REACH_FROM_ROOTS
        )
        projects += _AGENT_REACH_SQL.replace("{start}", start)
    if not agent.email_grants:
        projects += _AGENT_SHARED_ONLY_SQL
    if row_id is not None and agent.run_task:
        return (
            f"({clause} AND ({column} IN ({projects}\n)"
            f" OR {row_id} = CAST(:vis_run_task AS uuid)))"
        )
    return f"({clause} AND {column} IN ({projects}\n))"


@dataclass(frozen=True)
class Visibility:
    """What one caller may see, rendered as a reusable SQL fragment.

    ``unrestricted`` is the ``data:org:read`` holder — the People Center's
    full-portfolio view. For everyone else, :attr:`clause` is a subquery over
    the grant closure and callers ``AND`` it into their own WHERE.

    ⚠️ **`unrestricted` means unrestricted WITHIN A TENANT, never across them.**
    Before WS-29b both clause helpers answered the literal ``TRUE`` for this
    caller, which was correct while the deployment had one organization and is a
    whole-database leak the moment it has two. Every arm of every clause below
    now carries the tenant, including this one.
    """

    unrestricted: bool
    email: str
    groups: tuple[str, ...]
    #: The caller's tenant, or ``None`` for somebody with no ``app_user`` row.
    #:
    #: ``None`` FAILS CLOSED and does so by construction rather than by a check:
    #: every clause compares a column to ``CAST(:vis_org AS uuid)``, and SQL's
    #: ``column = NULL`` is NULL, never true. A caller the directory does not
    #: know sees nothing — which is the right answer for a mention recipient or
    #: a service identity that was never onboarded, and the wrong answer to give
    #: by accident, so it is stated here.
    organization_id: str | None = None
    #: An outside agent's narrowing (WS-55 EA-3a). ``resolve_visibility``
    #: copies ``user.agent``. ``None`` leaves every clause as it was.
    agent: AgentScope | None = None

    @property
    def params(self) -> dict[str, Any]:
        # `vis_org` is bound even when unrestricted, because the unrestricted
        # clause is no longer `TRUE` — it is the tenant. `vis_email` is bound
        # too, because the unrestricted task clause has the assignee arm
        # (H-304): the D63 hand-over reaches an admin who is the assignee.
        if self.unrestricted:
            params: dict[str, Any] = {
                "vis_email": self.email,
                "vis_org": self.organization_id,
            }
        else:
            params = {
                "vis_email": self.email,
                "vis_groups": list(self.groups),
                "vis_org": self.organization_id,
            }
        if self.agent is not None and _agent_has_marks(self.agent):
            params["vis_pins"] = [str(p) for p in self.agent.pinned_projects]
            params["vis_left_out"] = [
                str(p) for p in self.agent.left_out_projects]
        # H-444 gap 4: the binds of the scope of a dispatched run.
        if self.agent is not None and self.agent.run_task:
            params["vis_run_task"] = self.agent.run_task
        if self.agent is not None and not self.agent.email_grants:
            params["vis_run_groups"] = list(self.groups)
        return params

    def project_clause(self, column: str = "id") -> str:
        """A predicate restricting ``column`` (a project id) to the visible set."""
        if self.unrestricted:
            clause = f"{column} IN ({_TENANT_PROJECTS_SQL})"
        else:
            clause = f"{column} IN ({_VISIBLE_PROJECTS_SQL})"
        # Strict `.agent` on purpose: a Visibility-like object without the
        # field raises rather than read as "no narrowing" (fails closed).
        return _narrow_for_agent(clause, column, self.agent)


async def resolve_organization_id(db: Any, email: str) -> str | None:
    """The tenant one email belongs to, or ``None`` if the directory has no row.

    One lookup per request, on the seam every app already reads. D-MT-1 (a) is
    what makes it a lookup rather than a negotiation: the answer cannot depend on
    anything the caller sends.
    """
    clean = (email or "").strip().lower()
    if not clean:
        return None
    row = (await db.execute(
        text(_MY_ORGANIZATION_SQL), {"email": clean},
    )).fetchone()
    organization_id = getattr(row, "organization_id", None) if row else None
    return str(organization_id) if organization_id is not None else None


async def resolve_visibility(db: Any, user: UserContext) -> Visibility:
    """Read the caller's authority once per request.

    ``data:org:read`` short-circuits the group lookup: an unrestricted caller's
    groups cannot change the answer, and asking anyway would put a join on every
    portfolio read.

    ⚠️ It no longer short-circuits the TENANT lookup, and the order here is the
    whole point: the organization is resolved BEFORE the permission is consulted,
    because ``data:org:read`` widens a caller inside their organization and must
    not be able to widen them out of it.
    """
    email = actor(user).lower()
    organization_id = await resolve_organization_id(db, email)
    # WS-55 EA-3a: an outside agent's narrowing rides on the caller. Only
    # THIS resolver copies it; `resolve_visibility_for` resolves another
    # person and never does.
    agent = getattr(user, "agent", None)
    if user is not None and user.has_permission(ORG_READ):
        # The email rides along for the task clause's assignee arm (H-304).
        vis = Visibility(
            unrestricted=True, email=email, groups=(),
            organization_id=organization_id, agent=agent,
        )
    else:
        rows = (await db.execute(text(_MY_GROUPS_SQL), {"email": email})).fetchall()
        vis = Visibility(
            unrestricted=False,
            email=email,
            groups=tuple(r.subject for r in rows if getattr(r, "subject", None)),
            organization_id=organization_id,
            agent=agent,
        )
    # H-444 gap 4: a call of a dispatched run reads through the run's scope.
    # Branch 0 never sets `run_agent`, so `agent` is None here for a run.
    scope = await run_scope(db, user, vis)
    return vis if scope is None else replace(vis, agent=scope)


async def run_scope(db: Any, user: Any, vis: Visibility) -> AgentScope | None:
    """The read scope of a call of a dispatched run, or ``None`` for any other.

    H-444 gap 4 (§6.4, owner answer 88bdf55e). A dispatched run reads only
    its task and the project tree of that task. The scope is the
    :class:`AgentScope` shape of an outside agent, so
    :func:`_narrow_for_agent` is the one place that narrows both:

    * the pin is the root of the task's tree, so the reach is that tree;
    * ``include_personal`` is false, so no personal project is in reach;
    * ``email_grants`` is false for a member without ``data:org:read``, so a
      project that a grant to the member's address alone shows is out. With
      ``PROJECT_MEMBERS_ORGS`` on for the org it is true (Q-PJM-1, WS-64 PJM-5);
    * ``run_task`` keeps the task itself in reach.

    *vis* is the member's own visibility. The task must be in it, or the
    scope pins :data:`NO_RUN_REACH` and the run sees nothing. A run with no
    ``run_task`` sees nothing too. Only branch 1a sets ``run_agent`` and
    ``run_task``, after the internal bearer checked.
    """
    agent = getattr(user, "run_agent", None)
    if not (isinstance(agent, str) and agent):
        return None
    task_id = getattr(user, "run_task", None) or ""
    root = None
    if task_id:
        row = (await db.execute(
            text(
                "SELECT t.root_project_id FROM pm_tasks t "
                "WHERE t.id = CAST(:run_task AS uuid) "
                f"AND {task_visibility_clause(vis)}"
            ),
            {"run_task": task_id, **vis.params},
        )).fetchone()
        root = getattr(row, "root_project_id", None) if row is not None else None
    if root is None:
        _log.warning("projects.run_reach_empty", agent=agent, task_id=task_id)
        return AgentScope(
            connection_id=f"{DISPATCH_VIA_PREFIX}{agent}",
            pinned_projects=(NO_RUN_REACH,), include_personal=False,
        )
    return AgentScope(
        connection_id=f"{DISPATCH_VIA_PREFIX}{agent}",
        pinned_projects=(str(root),), include_personal=False,
        run_task=task_id,
        # Q-PJM-1: with project members on, most grants name a person. So a
        # grant to the member counts, and the personal space stays out.
        email_grants=vis.unrestricted or project_members_allowed(vis.organization_id),
    )


async def run_reach(
    db: Any, user: Any, alias: str = "t",
) -> tuple[str, dict[str, Any]]:
    """For a call of a dispatched run: ``" AND <clause>"`` and its binds.

    H-444 gap 4. The personal lens (``/projects/my/...``) reads through
    ``personal.MY_TASKS_FROM``, not through :class:`Visibility`. A read of
    that lens ANDs this clause, so a run sees the same rows there as on the
    board: :func:`task_visibility_clause` of the run's scope. Any other caller
    gets ``("", {})``, and the read does not change. The binds that this
    shares with ``mine_binds`` (``vis_email``, ``vis_org``, ``vis_groups``)
    hold the same values.
    """
    return vis_reach(await run_visibility(db, user), alias)


def vis_reach(vis: Visibility | None, alias: str = "t") -> tuple[str, dict[str, Any]]:
    """``(" AND <task clause of vis>", binds)``, or ``("", {})`` for ``None``.

    H-444 gap 4. The one rendering of a run's reach for a read outside
    :class:`Visibility`. *vis* is :func:`run_visibility`.
    """
    if vis is None:
        return "", {}
    return f" AND {task_visibility_clause(vis, alias)}", vis.params


async def run_visibility(db: Any, user: Any) -> Visibility | None:
    """The :class:`Visibility` of a call of a dispatched run, or ``None``.

    H-444 gap 4. A read outside the seam that must narrow a run uses this:
    ``task_visibility_clause`` for a task row, ``project_clause`` for a
    project row. Any other caller gets ``None``, and the read does not
    change. It is :func:`resolve_visibility`, so the run's scope is
    :func:`run_scope` and nothing else.
    """
    if not getattr(user, "run_agent", None):
        return None
    return await resolve_visibility(db, user)


#: One member's effective permissions, assembled the way `/auth/me` assembles
#: them: role grants plus per-user overrides carrying their effect.
_EFFECTIVE_PERMISSIONS_SQL = """
SELECT rp.permission AS permission, 'allow' AS effect, TRUE AS from_role
  FROM app_user au
  JOIN user_role ur           ON ur.user_id = au.id
  JOIN org_role_permission rp ON rp.role_id = ur.role_id
 WHERE lower(au.email) = :email AND au.status = 'active'
UNION ALL
SELECT o.permission AS permission, o.effect AS effect, FALSE AS from_role
  FROM app_user au
  JOIN user_permission_override o ON o.user_id = au.id
 WHERE lower(au.email) = :email AND au.status = 'active'
"""


async def resolve_visibility_for(db: Any, email: str) -> Visibility:
    """What SOMEBODY ELSE may see — the same answer, for a person who is not
    the caller.

    Needed because notifications are addressed to third parties (WS-27j): before
    telling someone they were mentioned on a task, we have to know they can open
    it, since the notification carries the task's title.

    ``resolve_visibility`` cannot serve this: it reads ``UserContext``, and the
    recipient of a mention has no request in flight. So the recipient's grants
    are read from the tables ``/auth/me`` reads, and then handed to the REAL
    ``build_access`` — the matcher stays one implementation, which is what keeps
    a wildcard like ``*`` or ``data:*`` resolving the same way here as it does
    on the request path. Re-deriving that in SQL is how two answers to "may they
    see this" start disagreeing.

    A person with no ``app_user`` row is not unrestricted and is in no groups:
    a directory-only colleague (§2's two-store split) can be assigned work and
    can be mentioned, and simply has nothing to open it with.
    """
    from acb_auth import build_access

    clean = (email or "").strip().lower()
    if not clean:
        return Visibility(unrestricted=False, email="", groups=())
    # Same order as `resolve_visibility`, for the same reason: the tenant is
    # resolved before the permission, so `data:org:read` cannot widen a
    # recipient out of their own organization. A directory-only colleague with
    # no `app_user` row resolves to None and sees nothing.
    organization_id = await resolve_organization_id(db, clean)
    rows = (await db.execute(
        text(_EFFECTIVE_PERMISSIONS_SQL), {"email": clean},
    )).fetchall()
    access = build_access(
        [r.permission for r in rows if getattr(r, "from_role", False)],
        [(r.permission, r.effect) for r in rows
         if not getattr(r, "from_role", False)],
    )
    # `.has()` is EffectiveAccess's own decision method — the one `UserContext.
    # has_permission` delegates to. Same allow/deny precedence, same wildcard
    # matching, one implementation.
    if access.has(ORG_READ):
        return Visibility(
            unrestricted=True, email=clean, groups=(),
            organization_id=organization_id,
        )
    group_rows = (await db.execute(
        text(_MY_GROUPS_SQL), {"email": clean},
    )).fetchall()
    return Visibility(
        unrestricted=False,
        email=clean,
        groups=tuple(r.subject for r in group_rows
                     if getattr(r, "subject", None)),
        organization_id=organization_id,
    )


def require_organization(vis: Visibility) -> str:
    """The caller's tenant, or 403 — for the writes that must DECIDE one.

    Only the creation of a ROOT ``pm_projects`` row reaches this. Everything
    else beneath a project inherits the tenant from its parent in the database
    (migration 161's ``pm_organization_from_parent`` trigger), which is what
    keeps the tenant a single decision instead of a thing 43 INSERT sites each
    have to remember — D-MT-2 (b)'s named failure mode, and the one this system
    demonstrably has.

    403 and not 404 (the R5 rule for *records*): this says nothing about what
    exists. It is the caller's own account that is not set up, and a 404 here
    would send somebody hunting for a project that was never created.
    """
    if not vis.organization_id:
        raise HTTPException(status_code=403, detail=NO_ORGANIZATION)
    return vis.organization_id


async def require_organization_of(db: Any, email: str) -> str:
    """:func:`require_organization` for a caller who has no ``Visibility``.

    The personal-project seam and the file importer's writer (D80, WS-41)
    create root projects without ever building one — they are helpers reached from a route that has already
    authorized the caller, and growing them a ``Visibility`` parameter would
    push the tenant decision back out to each of their call sites, which is the
    opposite of the point.
    """
    organization_id = await resolve_organization_id(db, email)
    if not organization_id:
        raise HTTPException(status_code=403, detail=NO_ORGANIZATION)
    return organization_id


#: Task 3852 (``project_management_app.md`` §14.9 rule 4). The parents in
#: ``:parent_ids`` that the caller may see, by the ONE predicate
#: ``Visibility.project_clause``. Not a second visibility rule.
_VISIBLE_PARENTS_SQL = (
    "SELECT id FROM pm_projects"
    " WHERE id = ANY(CAST(:parent_ids AS uuid[])) AND {clause}"
)


async def visible_parent_ids(
    db: Any, vis: Any, parent_ids: Iterable[Any],
) -> set[str]:
    """The ids in *parent_ids* that the caller may see. One read, or none."""
    wanted = sorted({str(p) for p in parent_ids if p})
    if not wanted:
        return set()
    rows = (await db.execute(
        text(_VISIBLE_PARENTS_SQL.format(clause=vis.project_clause())),
        {"parent_ids": wanted, **vis.params},
    )).fetchall()
    return {str(r.id) for r in rows}


async def hidden_project_ids(
    db: Any, vis: Any, project_id: str, *ids: str | None,
) -> set[str]:
    """The ids in *ids* that the member may not see (task 3885). The node
    itself was loaded as visible, so it needs no read. One read, or none."""
    asked = {str(i) for i in ids if i and str(i) != str(project_id)}
    if not asked:
        return set()
    return asked - await visible_parent_ids(db, vis, asked)


async def attach_owner_hidden(
    db: Any, vis: Any, project_id: str, rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Stamp ``owner_hidden`` on each type, tag or field row of *project_id*,
    and null the id of a hidden owner (task 6484, row HP-3a, acceptance A6).

    A root-local row carries the id of the root of the tree. When the caller
    may not see that root, ``project_id`` goes null and the flag is true. A
    null id alone means ORG-WIDE (migration 175), so each reader checks the
    flag first. An org-wide row has the flag false.

    ⚠️ Only a route calls this, on the rows that go out. ``load_definitions``
    and the registry reads keep the real id, because the clash check of a
    create reads "``project_id`` is not null" as root-local.
    """
    hidden = await hidden_project_ids(
        db, vis, project_id, *{row.get("project_id") for row in rows},
    )
    for row in rows:
        row["owner_hidden"] = row.get("project_id") in hidden
        if row["owner_hidden"]:
            row["project_id"] = None
    return rows


async def mask_task_roots(
    db: Any, vis: Any, rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Null ``root_project_id`` of each task whose root the caller may not see,
    and stamp ``root_hidden`` (task 6656, row HP-3b, B1 to B3).

    ``project_management_app.md`` §14.9 rule 4: a hidden space is never named.
    One read for a page of rows, and none for no rows. It asks about EACH root,
    also one that is the task's own project: a task can be visible by its
    assignee while its project is hidden.

    ⚠️ Only a route calls this, on the dicts that go out. A move, an
    automation, an event and each other server-side reader take the root from
    the row. A row that the mask passed before keeps its answer.
    Fences: ``test_hidden_task_root_r8.py``, ``test_task_root_mask_coverage.py``.
    """
    roots = {str(r["root_project_id"]) for r in rows if r.get("root_project_id")}
    hidden = roots - await visible_parent_ids(db, vis, roots)
    for row in rows:
        if str(row.get("root_project_id")) in hidden:
            row["root_project_id"] = None
            row["root_hidden"] = True
    return rows


async def task_rows(db: Any, vis: Any, rows: Iterable[Any]) -> list[dict[str, Any]]:
    """The wire form of a page of ``pm_tasks`` rows, with each hidden root
    masked (:func:`mask_task_roots`). Each route that returns a task uses it."""
    return await mask_task_roots(db, vis, [row_to_dict(r, TaskModel) for r in rows])


async def task_row(db: Any, vis: Any, row: Any) -> dict[str, Any]:
    """:func:`task_rows` of one row."""
    return (await task_rows(db, vis, [row]))[0]


def drop_task_roots(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Take the root and its flag off the rows of a feed that needs no root.

    The feeds of My Day read four lists in one load, and no reader uses the
    root. So this costs no visibility read, and the id goes nowhere.
    """
    for row in rows:
        row.pop("root_project_id", None)
        row.pop("root_hidden", None)
    return rows


async def require_task_precondition(
    db: Any, vis: Any, row: Any, if_match: str | None,
) -> None:
    """:func:`require_precondition` for a task (task 6656, B3).

    The 412 body holds the task as it is now, and that row passes
    :func:`mask_task_roots` as each task read does. The body and the
    visibility read exist on the 412 path only, so a write that passes, or a
    call with no header, costs nothing more.
    """
    try:
        require_precondition(row, if_match, {})
    except HTTPException as exc:
        if exc.status_code == 412 and isinstance(exc.detail, dict):
            exc.detail["current"] = await task_row(db, vis, row)
        raise


async def load_visible_project(
    db: Any, vis: Visibility, project_id: str, *, lock_share: bool = False,
) -> Any:
    """One project the caller may see, or 404.

    ``lock_share`` reads the row ``FOR SHARE``, the lock idiom of
    ``tree._lock_ancestor_chain``. A write that places a task on this
    project passes it (review of 2026-10-26). ``move_node`` takes the moved
    row ``FOR UPDATE`` and then counts its tasks before it makes the project
    a space. Without the share lock, a task insert could pass the
    ``assert_holds_tasks`` guard on the old shape and land on the new space.
    With it, the move waits for the insert to commit and then sees the task.
    The lock lasts to the end of the caller's transaction, so call it inside
    the transaction that inserts. Postgres re-reads the row after a wait,
    so the guard sees the row the move left.

    404 and not 403 (R5): "no such project" and "not yours" must be the same
    answer, or the error code becomes an oracle for what exists in another
    department.

    An id that is not a uuid names no project, so it is 404 too (task 4513).
    Without this check the database refuses the cast, and the answer is 500.
    The check is stricter than ``UUID()``, which also takes "urn:uuid:", a
    trailing newline, full-width digits and "0x". Postgres refuses those, so
    only the plain ASCII 8-4-4-4-12 form passes here.
    """
    if isinstance(project_id, UUID):
        project_id = str(project_id)
    if not isinstance(project_id, str) or not _PLAIN_UUID.fullmatch(project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    row = (await db.execute(
        text(
            f"SELECT * FROM pm_projects "
            f"WHERE id = CAST(:project_id AS uuid) AND {vis.project_clause()}"
            + (" FOR SHARE" if lock_share else "")
        ),
        {"project_id": project_id, **vis.params},
    )).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return row


async def visible_project_paths(
    db: Any, vis: Visibility, project_ids: Iterable[Any],
) -> dict[str, list[dict[str, str]]]:
    """For each project, ``[{id, name}, ...]`` from the root down to it, in
    the projects the reader can see (WS-55 EA-18a, spec §12.8).

    The walk is :func:`_ancestor_chain_sql`. The name of a project comes back
    only when ``Visibility.project_clause`` keeps it. The climb then stops at
    the first parent that is not there, so a hidden name never shows, and a
    visible grandparent above a hidden parent does not show either. A project
    that the reader cannot see itself, such as the project of a task they only
    hold as its assignee, has an empty path.
    """
    wanted = sorted({str(p) for p in project_ids if p})
    if not wanted:
        return {}
    rows = (await db.execute(
        text(
            _ancestor_chain_sql("id = ANY(CAST(:path_leaves AS uuid[]))")
            + "SELECT DISTINCT c.id, c.parent_project_id, p.name"
            "  FROM chain c JOIN pm_projects p ON p.id = c.id"
            f" WHERE {vis.project_clause('c.id')}"
        ),
        {"path_leaves": wanted, **vis.params},
    )).fetchall()
    seen = {str(row.id): row for row in rows}
    paths: dict[str, list[dict[str, str]]] = {}
    for leaf in wanted:
        path: list[dict[str, str]] = []
        current: str | None = leaf
        # MAX_DEPTH bounds the climb, as `root_project_id` bounds its own.
        while current in seen and len(path) < MAX_DEPTH:
            row = seen[current]
            path.append({"id": current, "name": row.name})
            current = str(row.parent_project_id) if row.parent_project_id else None
        path.reverse()
        paths[leaf] = path
    return paths


async def load_visible_task(db: Any, vis: Visibility, task_id: str) -> Any:
    """One task the caller may see, or 404.

    Two ways in, and the second is not a convenience: a task **assigned to the
    caller** is always visible even when its project is not granted to them.
    Delegation across a Center boundary is normal — somebody in Operations is
    asked to do one thing for Finance — and without this rule that task would
    404 for the very person expected to do it.
    """
    row = (await db.execute(
        text(
            "SELECT t.* FROM pm_tasks t "
            f"WHERE t.id = CAST(:task_id AS uuid) AND {task_visibility_clause(vis)}"
        ),
        {"task_id": task_id, **vis.params},
    )).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return row


async def assert_assignable_here(
    db: Any, project_id: str, added: set[str],
) -> None:
    """Assigning somebody else requires the task to be in a REAL project.

    Owner directive 2026-08-26: *"when assigning a task to another team member,
    it must be placed under a specific project in the Projects app to ensure
    proper visibility."*

    ⚠️ What this is NOT. It is not a visibility fix. Assignment already grants
    task-level visibility on purpose — ``task_visibility_clause`` has a second
    arm matching ``pm_task_assignees``, added by WS-27j precisely so that
    delegating outward stops being a silent no-op. The assignee CAN open a task
    assigned to them in a project they hold no grant on, and that stays true.
    Assigning across a ``group:`` boundary in a TEAM project is therefore left
    alone: it works, and it was made to work deliberately.

    What it fixes is ownership, not access. A task owned by somebody else,
    sitting inside YOUR personal tree:

      * is incoherent — your Areas organise your work, and this is not your work
      * rides your lifecycle — archiving a project archives its whole subtree
        (``tree.py``), so filing away "Kitchen reno" would file away work that
        belongs to a colleague
      * gives them a project breadcrumb they cannot open, forever

    So the refusal is narrow by design: only when the task lives in a personal
    project, and only for people who are not its owner. The fix offered is
    always the same and always available — move it to a real project first,
    which ``POST /projects/tasks/{id}/move`` already does properly.
    """
    if not added:
        return
    # Takes a PROJECT id, not a task. `move_task` has to ask about the
    # DESTINATION — which is the whole point of letting promote-and-assign be
    # one call — and a signature taking a task row would have forced a fake one
    # at that call site. A helper whose parameter has to be faked is a helper
    # asking for the wrong thing.
    row = (await db.execute(
        text("SELECT personal_owner FROM pm_projects WHERE id = CAST(:pid AS uuid)"),
        {"pid": str(project_id)},
    )).fetchone()
    owner = (getattr(row, "personal_owner", None) or "").lower() or None
    if owner is None:
        return  # an ordinary project — assign whoever you like
    outsiders = sorted(who for who in added if who.lower() != owner)
    if not outsiders:
        return  # the owner assigning themselves is how capture already works
    raise HTTPException(
        status_code=422,
        detail=(
            f"This task is in a personal project, so it cannot be assigned to "
            f"{', '.join(outsiders)}. Move it to a project first — a task "
            f"somebody else owns should not live in your private space, where "
            f"they cannot see its project and where archiving your own work "
            f"would file theirs away with it."
        ),
    )


async def assert_project_move_keeps_privacy(
    db: Any, project_id: str, new_parent_id: str | None,
) -> None:
    """A node may not cross the line between the company tree and a private one.

    The sibling of :func:`assert_move_keeps_privacy`, which says the same thing
    about a TASK. This one is about a NODE, and it was missing: `move_node`
    checked cycles and the grammar and nothing else.

    Four combinations, and two of them are refusals:

        team -> team                    allowed
        personal(mine) -> personal(mine) allowed  — re-filing my own Areas
        personal -> team                REFUSED
        team -> personal                REFUSED

    **Why each refusal, because neither is obvious.**

    *Personal into team* would put a row carrying `personal_owner` under a
    company space. `tree.py` filters `personal_owner IS NULL`, so the node and
    its tasks would be invisible on the board they now sit in — work that
    exists, in a place nobody can see it. Worse, it reads as a move that
    "worked" from the mover's side, because their own lens still shows it.

    *Team into personal* is the taking act `assert_move_keeps_privacy` already
    describes, one level up. The node keeps `personal_owner IS NULL`, so it
    stays on the board — but its ancestor is now somebody's private root, and
    every ancestor walk in the package (archive, lifecycle sweep, status
    inheritance) would climb into a tree its caller cannot see.

    ⚠️ **Latent until WS-39 S6b, and that is why it lands with it.** Before the
    Areas routes there was no way to create a personal child, so a personal
    tree was one node deep and neither refusal could be reached. Shipping the
    routes is what makes the hole reachable, so the guard ships in the same
    slice rather than in a follow-up nobody writes.

    Deliberately does NOT consult the caller, for the same reason its sibling
    gives: the act is incoherent whoever performs it, and phrasing it on the
    two NODES lets an admin tidy somebody's tree without a special case.
    """
    ids = [project_id] + ([str(new_parent_id)] if new_parent_id else [])
    rows = (await db.execute(
        text(
            "SELECT id, personal_owner FROM pm_projects "
            " WHERE id = ANY(CAST(:ids AS uuid[]))"
        ),
        {"ids": ids},
    )).fetchall()
    owners = {str(r.id): (r.personal_owner or "").lower() or None for r in rows}
    moved = owners.get(str(project_id))
    # A move to the top level is a move OUT of whatever held it. For a personal
    # node that is promotion into the open, which is the same refusal.
    destination = owners.get(str(new_parent_id)) if new_parent_id else None
    # WS-64, task #304, fix round 1. The two sides read differently, and on
    # purpose.
    #
    # The MOVED side reads the node's OWN column (above). Migration 297 leaves
    # a team node (one with a grant to someone other than the tree owner)
    # unstamped under a personal node, so that the team keeps it. The owner or
    # a lead must be able to move that node OUT to a team space, so it is not
    # "personal" here even though its ancestor is.
    #
    # The DESTINATION side walks up (`personal_tree_owner`, the one walk). A
    # parent that is any node of a private tree, stamped or not, is a
    # personal destination. The walk stops at a team node as 297 does, so a
    # node of the team subtree that 297 kept is a team destination. The
    # direct column alone let a team root sit under an unstamped legacy
    # child, which is the shape that 297 must then skip.
    #
    # ⚠️ Added lines only: `test_github_merge_r8.py::test_d11_core_py_has_no_diff`
    # refuses a removed line in this file, so the walk overrides the read above.
    if new_parent_id:
        destination = await personal_tree_owner(db, str(new_parent_id))

    if moved == destination:
        return  # team to team, or one of my Areas to another place of mine
    if moved is not None:
        raise HTTPException(
            status_code=422,
            detail=(
                "That is a personal area, so it cannot be moved out of your "
                "own space. The company board hides private rows, so the work "
                "inside it would still be invisible there — move the TASKS to "
                "a project instead, which is what promotion is for."
            ),
        )
    raise HTTPException(
        status_code=422,
        detail=(
            "That destination is somebody's personal space, so a project "
            "cannot be moved into it. Personal areas are private, and a "
            "project filed inside one would leave everyone whose access came "
            "from a grant unable to reach its parent."
        ),
    )


async def grant_personal_owner(db: Any, project_id: str, email: str) -> None:
    """The grant every personal node carries — root and child alike.

    The grant is what the visibility model reads; `personal_owner` is only the
    fast path to finding it. Both, so neither is load-bearing alone.
    """
    await db.execute(
        text(
            "INSERT INTO pm_project_grants (project_id, subject, created_by) "
            "VALUES (CAST(:pid AS uuid), :who, :who) "
            "ON CONFLICT (project_id, subject) DO NOTHING"
        ),
        {"pid": project_id, "who": email},
    )


#: THE walk of a private tree (WS-64, task #304, fix round 2). The node and
#: each ancestor, nearest first, up to and with the nearest stamped node. The
#: climb stops there, because that node names the tree owner. The owner counts
#: ONLY when no UNSTAMPED node below it on the path carries a grant to a
#: subject other than that owner. Such a node is a team node, which
#: migration 297 leaves unstamped on purpose, so it and its subtree are team
#: work. `depth < 64` ends a cycle.
PERSONAL_TREE_OWNER_SQL = (
    "WITH RECURSIVE anc AS ("
    "  SELECT id, parent_project_id, personal_owner, 0 AS depth"
    "    FROM pm_projects WHERE id = CAST(:pid AS uuid)"
    "  UNION ALL"
    "  SELECT p.id, p.parent_project_id, p.personal_owner, a.depth + 1"
    "    FROM pm_projects p JOIN anc a ON p.id = a.parent_project_id"
    "   WHERE a.depth < 64 AND a.personal_owner IS NULL"
    "), top AS ("
    "  SELECT personal_owner, depth FROM anc"
    "   WHERE personal_owner IS NOT NULL ORDER BY depth LIMIT 1"
    ") SELECT top.personal_owner FROM top"
    " WHERE NOT EXISTS ("
    "   SELECT 1 FROM anc a JOIN pm_project_grants g ON g.project_id = a.id"
    "    WHERE a.depth < top.depth"
    "      AND lower(g.subject) <> lower(top.personal_owner))"
)


async def personal_tree_owner(db: Any, node_id: str) -> str | None:
    """The lower-case owner of the private tree that holds *node_id*, or None.

    WS-64, task #304. THE one walk of a private tree, with the stop rule of
    migration 297 (:data:`PERSONAL_TREE_OWNER_SQL`). A node that carries
    ``personal_owner`` answers with it. Else the nearest stamped ancestor
    names the owner, unless a team node (an unstamped node with a grant to
    another subject) sits between them. Then the answer is None: team work.

    Every door that asks "is this node in a private tree" calls this, and no
    door has a copy: ``tree.create_node`` (the stamp on a new child), the
    destination side of :func:`assert_project_move_keeps_privacy`, and
    ``authority.in_personal_tree`` and ``authority.personal_tree_owner``
    (the grant writes and the revoke). It lives here and not in
    ``authority.py`` because ``authority`` imports this module.
    """
    row = (await db.execute(
        text(PERSONAL_TREE_OWNER_SQL), {"pid": str(node_id)},
    )).fetchone()
    owner = getattr(row, "personal_owner", None) if row is not None else None
    return (owner or "").strip().lower() or None


async def assert_move_keeps_privacy(
    db: Any, task: Any, new_project_id: str,
) -> str | None:
    """A task may only move INTO a personal project it already lives in.

    The rule in one sentence, covering all five combinations:

        team    -> team              allowed
        personal(mine) -> team       allowed  — this is PROMOTION (D53.4)
        team    -> personal          REFUSED
        personal(mine) -> personal(mine, other Area)   allowed
        personal(mine) -> personal(somebody else's)    REFUSED

    Why refuse, when the same person could see both projects anyway. Because
    moving a task into a personal tree is not an organising act, it is a
    TAKING act: `tree.py`'s project list filters `personal_owner IS NULL`, so
    the task leaves the company board, and everyone whose access came from a
    grant on the old project loses it. Every other way to get a task off a
    board — archive, delete, move to another team project — leaves a timeline
    entry and can be undone. This one would leave nothing at all.

    ⚠️ And the organising need it *looks* like it serves is already served.
    Somebody who wants to hold a team task their own way has the whole
    per-member overlay for it (D53.7/D53.8): their own disposition, context,
    energy and scheduled block, none of which the rest of the team sees. So
    refusing costs a member nothing they cannot already do, which is what
    makes this a cheap rule rather than a trade-off.

    Deliberately does NOT consult the caller. An unrestricted (`data:org:read`)
    admin can see every project, and this is not an access question — the act is
    incoherent whoever performs it. Phrasing it on the two PROJECTS rather than
    on the actor is also what lets an admin tidy somebody's own tree without a
    special case.

    Answers the lower-case owner of the project that the task leaves, or None
    for a team project. The read is here anyway, so ``tasks.move_task_in``
    takes it to see a promotion (WS-ALN ALN-1) and adds no statement. A caller
    that only guards ignores the answer. Fence: ``test_align_trigger.py``.
    """
    rows = (await db.execute(
        text(
            "SELECT id, personal_owner FROM pm_projects "
            "WHERE id IN (CAST(:old AS uuid), CAST(:new AS uuid))"
        ),
        {"old": str(task.project_id), "new": str(new_project_id)},
    )).fetchall()
    owners = {str(r.id): (r.personal_owner or "").lower() or None for r in rows}
    source = owners.get(str(task.project_id))
    destination = owners.get(str(new_project_id))
    if destination is None:
        return source  # moving into team work is always fine
    if source == destination:
        return source  # already inside that same person's private tree
    raise HTTPException(
        status_code=422,
        detail=(
            "That project is personal, so a task cannot be moved into it from "
            "outside. Personal projects are private — moving this task there "
            "would remove it from everyone who can currently see it, with no "
            "record. To take it off the board, archive it instead; to organise "
            "it your own way, use your own disposition, context and schedule, "
            "which nobody else sees."
        ),
    )


def task_visibility_clause(vis: Visibility, alias: str = "t") -> str:
    """The task-list counterpart of :meth:`Visibility.project_clause`.

    Same two ways in as :func:`load_visible_task`, so a task cannot be listable
    and unreadable (or the reverse) — the two would drift the moment one is
    edited alone. ``load_visible_task`` no longer writes its own copy of this
    for exactly that reason: it had one, and one copy of a two-armed predicate
    is how the arms stop matching.

    ⚠️ **The tenant is composed ABOVE the grant closure, never inside it**
    (multi_tenancy.md §6: "with the tenant predicate composed above the grant
    closure rather than tangled into it"). The outer ``AND`` is not redundant
    with the closure's own tenant filter — it is what scopes the SECOND arm:

    ``pm_task_assignees.assignee`` is a bare email (D-PM-4) matched by string,
    and nothing stops a member of organization B typing a member of A's address
    into it. Without this outer AND that row would make A's member see B's task,
    through the escape hatch rather than through a grant. That is a third leak,
    beside the two §6 names, and it is only visible if you read the arms
    separately.
    """
    tenant = f"{alias}.organization_id = CAST(:vis_org AS uuid)"
    # `data:org:read` is the whole portfolio OF ONE ORGANIZATION (WS-29b), and
    # it has the SAME two arms as everybody else (H-304, D63). The grant arm is
    # `_TENANT_PROJECTS_SQL`, the set `project_clause` already gives this
    # caller, so it leaves out a departed member's closed tree. The assignee
    # arm is the hand-over: a task in that tree that was assigned to the
    # reader stays visible to the reader. Until H-304 this branch was the
    # tenant alone, so an admin read the whole closed tree.
    projects = _TENANT_PROJECTS_SQL if vis.unrestricted else _VISIBLE_PROJECTS_SQL
    clause = (
        f"({tenant}"
        f" AND ({alias}.project_id IN ({projects})"
        f"      OR EXISTS (SELECT 1 FROM pm_task_assignees a"
        f"                 WHERE a.task_id = {alias}.id"
        f"                   AND lower(a.assignee) = :vis_email)))"
    )
    # WS-55 EA-3a: ONE `AND` over both arms, so the assignee arm is narrowed
    # by the agent's pins, its personal opt-out and the seal too (§7.3).
    # Strict `vis.agent` on purpose: a Visibility-like stand-in without the
    # field raises AttributeError, so a future duck-typed scope cannot drop
    # the agent narrowing by leaving the field out (fails closed).
    # H-444 gap 4: `row_id` keeps the task of a dispatched run in reach.
    return _narrow_for_agent(
        clause, f"{alias}.project_id", vis.agent, row_id=f"{alias}.id",
    )


def triage_exclusion_clause(alias: str = "t") -> str:
    """The default-list exclusion (WS-27u): triage-parked tasks are invisible.

    A captured task is real from birth — an ordinary ``pm_tasks`` row — but it
    is PARKED: its status carries the ``triage`` category, and until a human
    rules on it it must appear on **no** board, list, calendar, timeline or
    search read unless the caller passed ``include_triage=true``.

    **This is the one copy of the predicate.** Every list surface appends this
    helper's answer when ``include_triage`` is false, rather than writing the
    clause itself — the §11.16 lesson restated for a WHERE fragment: two
    hand-written copies are how one surface quietly starts leaking the queue.
    The parameter-coverage test in ``test_projects_intake.py`` holds the other
    half (no surface may silently drop the flag).

    Joined through the status row rather than denormalised onto tasks, for
    ``build_task_filters``' reason: the category is the status's property, and
    a copy on the task would need re-stamping whenever a lane is recategorised.
    ``NOT EXISTS`` rather than ``NOT IN`` so a task whose status row somehow
    vanished stays visible — fail open into sight, never into a task nobody
    can find.
    """
    return (
        f"NOT EXISTS (SELECT 1 FROM pm_task_statuses s_triage"
        f" WHERE s_triage.id = {alias}.status_id"
        f" AND s_triage.category = '{TRIAGE_CATEGORY}')"
    )


# ── The projects that take a new task (WS-64 PF-2) ──────────────────────────

#: The company projects of the organization that hold tasks and are open. The
#: walk goes DOWN from each live root, so an archived project hides each
#: project below it, also a child whose own ``archived_at`` is NULL.
#: ``UNION`` ends the walk on a cycle. The last lines are the rule of
#: :func:`assert_holds_tasks` in SQL: a team root is a space, and a folder
#: holds projects. ``personal_owner`` is on each node of a personal tree, so a
#: personal project and an Area are out (``one_projects_app.md`` §9f.5 item 2).
_COMPANY_HOMES_SQL = """
WITH RECURSIVE live AS (
    SELECT id, parent_project_id, kind, personal_owner FROM pm_projects
    WHERE organization_id = CAST(:vis_org AS uuid)
      AND parent_project_id IS NULL
      AND archived_at IS NULL
    UNION
    SELECT c.id, c.parent_project_id, c.kind, c.personal_owner
    FROM pm_projects c
    JOIN live l ON c.parent_project_id = l.id
    WHERE c.organization_id = CAST(:vis_org AS uuid)
      AND c.archived_at IS NULL
)
SELECT id FROM live
WHERE parent_project_id IS NOT NULL
  AND personal_owner IS NULL
  AND coalesce(kind, 'project') <> 'folder'
"""


#: The projects that are finished: the run state is done or stopped, on the
#: project or on a parent (D-PM-25). They still take a task.
_VIS_ORG = "CAST(:vis_org AS uuid)"

#: The tenant of the session, for a reader that binds no ``:vis_org``. An
#: unbound session reads NULL, and then the read of the tasks is empty too.
SESSION_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"


def _finished_sql(org: str) -> str:
    """*org* is one of the two constants above, never a value of a request."""
    return f"""
WITH RECURSIVE finished AS (
    SELECT id FROM pm_projects
    WHERE organization_id = {org} AND status IN ({_FINISHED_LITERAL})
    UNION
    SELECT c.id FROM pm_projects c
    JOIN finished f ON c.parent_project_id = f.id
    WHERE c.organization_id = {org}
)
SELECT id FROM finished
"""


_FINISHED_SQL = _finished_sql(_VIS_ORG)

_CLOSING_LITERAL = ", ".join(f"'{c}'" for c in sorted(CLOSING_CATEGORIES))


def on_lists_clause(alias: str = "t", *, org: str = _VIS_ORG) -> str:
    """The task ``alias`` belongs on a member's list, as far as its project goes.

    THE one clause of ``project_management_app.md`` §9.8.5 (owner ruling,
    2026-12-29). When the project of a task, or a project above it, is done or
    stopped, the OPEN task leaves each member's lists. A finished task stays,
    so the Done view keeps its history. Nothing is written on the task
    (D-PM-26, D-PM-32), so a reopened project gives each task back.

    A reader of "my work" composes it. These readers do not:

    * the board, the list and the reports of a project;
    * the read of one task, which must answer for a link;
    * the archive view.

    The set form of :data:`_FINISHED_SQL`, and not a walk for each task: the
    set is read one time for the query. ``pm_projects.id`` is never NULL, so
    ``NOT IN`` is safe. The clause needs no join, and it binds ``:vis_org``.
    A reader with no such bind passes ``org=SESSION_ORG``.
    An unknown category reads as open.

    Fence: ``tests/unit/test_finished_project_lists_r8.py``.
    """
    return (
        f"({alias}.project_id NOT IN ({_finished_sql(org)})"
        f" OR EXISTS (SELECT 1 FROM pm_task_statuses fs"
        f" WHERE fs.id = {alias}.status_id AND fs.category IN ({_CLOSING_LITERAL})))"
    )


async def open_tasks_leaving(db: Any, vis: Visibility, project_id: str) -> int:
    """How many open tasks leave the lists when *project_id* is finished.

    Read BEFORE the write of the run state. It counts the subtree, and only
    the tasks that this member can see. It says nothing of a hidden task. A
    task that is off the lists already does not count: it is archived, or its
    project is archived or finished, or it is parked in triage.
    """
    row = (await db.execute(
        text(
            "WITH RECURSIVE sub AS ("
            " SELECT id, archived_at FROM pm_projects"
            "  WHERE id = CAST(:finish_id AS uuid)"
            "    AND organization_id = CAST(:vis_org AS uuid)"
            " UNION"
            " SELECT c.id, c.archived_at FROM pm_projects c"
            "  JOIN sub ON c.parent_project_id = sub.id"
            "  WHERE c.organization_id = CAST(:vis_org AS uuid))"
            " SELECT count(*) AS n FROM pm_tasks t"
            "  JOIN sub ON sub.id = t.project_id AND sub.archived_at IS NULL"
            "  JOIN pm_task_statuses s ON s.id = t.status_id"
            f" WHERE t.archived_at IS NULL AND s.category NOT IN ({_CLOSING_LITERAL})"
            f"   AND t.project_id NOT IN ({_FINISHED_SQL})"
            f"   AND {task_visibility_clause(vis)}"
            f"   AND {triage_exclusion_clause()}"
        ),
        {**vis.params, "finish_id": str(project_id)},
    )).fetchone()
    return int(getattr(row, "n", 0) or 0) if row is not None else 0


async def finished_home(
    db: Any, vis: Visibility, task_ids: Iterable[str],
) -> dict[str, Any] | None:
    """The finished project that keeps a new or a moved task off the lists.

    ``None`` when no project on the path is done or stopped, or when each of
    *task_ids* is itself finished. All of them are in one project. Else
    ``{name, state, reopen}``. ``name`` is the nearest finished project, and
    ``reopen`` holds the id of each finished project on the path.

    ⚠️ **A hidden project is never named.** A member can hold a grant on a
    project and none on its parent. When one finished project of the path is
    hidden, ``reopen`` is empty, because this member cannot bring the task
    back. When the NEAREST one is hidden, ``state`` is None, and ``name`` is
    the task's own project (None when that one is hidden too). That project is
    not finished itself, so the answer must not say that it is. This tells one
    bit, as ``company_task_homes`` does.
    """
    ids = [str(i) for i in task_ids]
    if not ids:
        return None
    rows = (await db.execute(
        text(
            "WITH RECURSIVE up AS ("
            " SELECT p.id, p.name, p.status, p.parent_project_id, 0 AS depth"
            "   FROM pm_projects p"
            "  WHERE p.organization_id = CAST(:vis_org AS uuid)"
            "    AND p.id = (SELECT t.project_id FROM pm_tasks t"
            "      JOIN pm_task_statuses s ON s.id = t.status_id"
            "     WHERE t.id = ANY(CAST(:home_tasks AS uuid[]))"
            "       AND t.organization_id = CAST(:vis_org AS uuid)"
            f"       AND s.category NOT IN ({_CLOSING_LITERAL}) LIMIT 1)"
            " UNION ALL"
            " SELECT q.id, q.name, q.status, q.parent_project_id, up.depth + 1"
            "   FROM pm_projects q JOIN up ON q.id = up.parent_project_id"
            "  WHERE q.organization_id = CAST(:vis_org AS uuid)"
            f"    AND up.depth < {MAX_DEPTH})"
            " SELECT id::text AS id, name, depth, status,"
            f"  status IN ({_FINISHED_LITERAL}) AS finished,"
            f"  {vis.project_clause('up.id')} AS seen"
            " FROM up ORDER BY depth"
        ),
        {**vis.params, "home_tasks": ids},
    )).fetchall()
    closed = [r for r in rows if getattr(r, "finished", False)]
    if not closed:
        return None
    near, own = closed[0], rows[0]
    if near.seen:
        return {"name": near.name, "state": near.status,
                "reopen": [r.id for r in closed] if all(r.seen for r in closed) else []}
    return {"name": own.name if own.seen else None, "state": None, "reopen": []}


def company_home_clause(vis: Visibility, column: str = "id") -> str:
    """True when *column* names a company project that the member may add a
    task to.

    A grant has no level: a member who can see a project can add a task to it.
    So the rule has three parts. ``Visibility.project_clause`` shows the
    project. No project of its line is archived. And it holds tasks, so it is
    no space and no folder.

    ⚠️ **A visible TASK does not prove a visible PROJECT.** The assignee arm of
    :func:`task_visibility_clause` shows a member a task in a project that is
    closed to them. A read that goes from a task to its project must AND this
    clause too, on ``t.project_id``. Fence:
    ``tests/unit/test_projects_guess_r8.py``.
    """
    return f"({vis.project_clause(column)} AND {column} IN ({_COMPANY_HOMES_SQL}))"


async def company_task_homes(db: Any, vis: Visibility) -> list[Any]:
    """``(id, name, finished)`` of each company project that the member may add
    a task to. ``finished`` is true when it, or a parent, is done or stopped. The
    parent may be hidden from the member, so ``finished`` tells one bit about it.

    THE one read of that list (WS-64 PF-2). The guess ranks it, and the
    clarifier takes it in CL-2 (task 1610). It holds no personal project and
    no Area: ``item_lens.projects_for`` reads those.
    """
    return list((await db.execute(
        text(
            # A join, and not `IN` in the SELECT list: that one walks the
            # list again for each project (357 ms against 6 ms at 3,000).
            "SELECT p.id::text AS id, p.name, f.id IS NOT NULL AS finished "
            f"FROM pm_projects p LEFT JOIN ({_FINISHED_SQL}) f ON f.id = p.id "
            f"WHERE {company_home_clause(vis, 'p.id')} ORDER BY p.id"
        ),
        vis.params,
    )).fetchall())


# ── "Mine" — one definition (WS-64 OP-11) ───────────────────────────────────

#: The arms of :func:`mine_clause`. ``"assigned"`` alone is the read of
#: ``/projects/assigned-to-me``, whose contract is "assigned to me" only.
MINE_ARMS: tuple[str, ...] = ("assigned", "personal", "waiting")


def mine_clause(alias: str = "t", *, arm: str | None = None) -> str:
    """The task ``alias`` is the member's own. The ONE definition of "mine".

    A task is mine when one of three arms is true (`one_projects_app.md`
    §9 OP-11, item 3):

    * ``assigned`` — I am an assignee of the task;
    * ``personal`` — the task sits in my personal tree;
    * ``waiting`` — my overlay on the task says WAITING, and the task's
      root is inside MY grant closure. The overlay narrows and never widens
      (`personal.MY_TASKS_FROM` carries the reason).

    ``arm`` names one arm. ``None`` is all three, joined by ``OR``.

    ⚠️ **The tenant is NOT in this fragment, on purpose.** Each caller ANDs
    it in once: ``MY_TASKS_FROM`` composes ``t.organization_id = :vis_org``
    above the arms, and the board reads AND ``task_visibility_clause``,
    which carries the tenant. The fragment never runs alone.

    ⚠️ **Identity comes from the session.** It binds ``:who``, and the
    WAITING arm binds the closure's ``:vis_org``, ``:vis_email`` and
    ``:vis_groups``. :func:`mine_binds` assembles all four from the member,
    never from request input (R5, R11).

    Each arm is a self-contained subquery, so a reader that has no overlay
    join or project join can use it. The aliases ``a``, ``proj`` and ``p``
    shadow any outer alias of the same name, which is legal SQL and keeps
    the text the hermetic fakes read.
    """
    arms = {
        "assigned": (
            f"EXISTS (SELECT 1 FROM pm_task_assignees a"
            f" WHERE a.task_id = {alias}.id AND lower(a.assignee) = :who)"
        ),
        "personal": (
            f"EXISTS (SELECT 1 FROM pm_projects proj"
            f" WHERE proj.id = {alias}.project_id"
            f" AND lower(proj.personal_owner) = :who)"
        ),
        "waiting": (
            f"(EXISTS (SELECT 1 FROM pm_task_personal p"
            f" WHERE p.task_id = {alias}.id AND lower(p.member_email) = :who"
            f" AND p.disposition = 'WAITING')"
            f" AND {alias}.root_project_id IN ({_VISIBLE_PROJECTS_SQL}))"
        ),
    }
    if arm is not None:
        if arm not in arms:
            raise ValueError(f"Unknown arm '{arm}'. One of: {list(MINE_ARMS)}.")
        return arms[arm]
    return "(" + "\n     OR ".join(arms[name] for name in MINE_ARMS) + ")"


async def mine_binds(db: Any, email: str) -> dict[str, Any]:
    """Every bind :func:`mine_clause` needs, for one member, assembled once.

    ``email`` is the member of the session. The tenant and the groups come
    from the directory. The groups are the member's OWN, also for a holder
    of ``data:org:read``: that permission widens the board, and it does not
    widen the WAITING arm (`personal.MY_TASKS_FROM`).
    """
    who = (email or "").strip().lower()
    groups = (await db.execute(text(_MY_GROUPS_SQL), {"email": who})).fetchall()
    return {
        "who": who,
        "vis_org": await resolve_organization_id(db, who),
        "vis_email": who,
        "vis_groups": [r.subject for r in groups if getattr(r, "subject", None)],
    }


# ── SQL helpers ─────────────────────────────────────────────────────────────
#
# Every identifier reaching an f-string below is one of ours: a literal table
# name, or a key of a dict built from a Pydantic model's declared fields. Caller
# values are always bound parameters.

def _parse(parser: Any, value: str, column: str, what: str) -> Any:
    try:
        return parser(value)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"'{column}' is not a valid ISO-8601 {what}: {value!r}.",
        ) from exc


def coerce_write_values(values: dict[str, Any]) -> dict[str, Any]:
    """Request-shaped values → driver-shaped values. ONE choke point.

    Every write in this package goes through :func:`insert_row` or
    :func:`update_row`, so this runs on all of them and a new endpoint inherits
    it. Bare ``text()`` declares no column types to asyncpg, so without this an
    ISO string arrives at a ``timestamptz`` and a dict at a ``jsonb``. A
    malformed instant answers **422 naming the column** rather than surfacing as
    a driver error the caller cannot act on.
    """
    out = dict(values)
    for column, value in values.items():
        if value is None or not isinstance(value, str):
            continue
        if column in TIMESTAMP_COLUMNS:
            out[column] = _parse(datetime.fromisoformat, value, column, "instant")
        elif column in DATE_COLUMNS:
            out[column] = _parse(date.fromisoformat, value, column, "date")
    return out


def _placeholder(column: str) -> str:
    """The bind expression for one column — jsonb needs the cast, nothing else."""
    return f"CAST(:{column} AS jsonb)" if column in JSONB_COLUMNS else f":{column}"


def _bindable(values: dict[str, Any]) -> dict[str, Any]:
    out = coerce_write_values(values)
    for column in JSONB_COLUMNS & out.keys():
        if out[column] is not None and not isinstance(out[column], str):
            out[column] = json.dumps(out[column])
    return out


async def insert_row(
    db: Any, table: str, values: dict[str, Any], *, unless: str | None = None,
) -> Any:
    """Insert one row and return it.

    *unless* names one unique index as an ``ON CONFLICT`` target: its columns
    and its predicate. It is SQL from a constant, never from a request. When a
    row already holds that key, the insert does nothing and the answer is None.
    Each other violation still raises.
    """
    columns = list(values)
    placeholders = ", ".join(_placeholder(c) for c in columns)
    conflict = f"ON CONFLICT {unless} DO NOTHING " if unless else ""
    return (await db.execute(
        text(
            f"INSERT INTO {table} ({', '.join(columns)}) "
            f"VALUES ({placeholders}) {conflict}RETURNING *"
        ),
        _bindable(values),
    )).fetchone()


async def seed_order_board(db: Any, project_id: str, created_by: str) -> None:
    """Give a new node its Board view (task 6725, spec section 3.9).

    The Projects page keeps the hand order of the cards on the board view of
    the OPEN project, and each member's Subtasks mode too. A node with no such
    view loses both. So each path that inserts a ``pm_projects`` row calls this
    once, for a folder too, because a folder can become a project later.

    Position 200 is below the position of a saved view (300), so this view
    stays the order board when a member saves a board of their own.
    """
    await insert_row(db, "pm_views", {
        "project_id": project_id, "name": "Board", "view_type": "board",
        "config": {
            "column_by": "status", "sort_by": "manual",
            "filters": {"include_subtree": True},
        },
        "position": 200.0, "created_by": created_by,
    })


async def update_row(
    db: Any, table: str, record_id: str, values: dict[str, Any],
    *, touch: bool = True,
) -> Any:
    assignments = [f"{c} = {_placeholder(c)}" for c in values]
    if touch:
        assignments.append("updated_at = now()")
    return (await db.execute(
        text(
            f"UPDATE {table} SET {', '.join(assignments)} "
            f"WHERE id = CAST(:record_id AS uuid) RETURNING *"
        ),
        {**_bindable(values), "record_id": record_id},
    )).fetchone()


async def load_row(db: Any, table: str, record_id: str) -> Any | None:
    return (await db.execute(
        text(f"SELECT * FROM {table} WHERE id = CAST(:id AS uuid)"),
        {"id": record_id},
    )).fetchone()


async def require_row(db: Any, table: str, record_id: str, what: str) -> Any:
    row = await load_row(db, table, record_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{what} not found")
    return row


# ── The write precondition — D-PM-20 / WS-27bi ───────────────────────────────
#
# ``If-Match: <updated_at>``. No ``version`` column: ``update_row`` already moves
# ``updated_at`` on every write that matters, and a second monotonic fact about
# one row is the CLAUDE.md §5 defect.
#
# ``updated_at`` stays the ONE token and the ONE feed stamp: a client reads it,
# sends it back, and the delta cursor pages on it.
#
# WS-55 MCP-G7 (spec §9.10.3, migration ``*_pm_tasks_fields_at.sql``).
# ``touch_task`` moves ``updated_at`` for every comment, link, attachment and
# assignee, because the feed must see them. So equality alone gave 412 to an
# agent whose task somebody had only commented on or mentioned. The trigger of
# that migration keeps ``pm_tasks.fields_at``: the ``updated_at`` of the last
# write that changed a FIELD of the row. It is not a second version. Nobody
# sends it, no reply carries it, and it never refuses a token that equality
# passes. It only narrows what a mismatch means: a token from ``fields_at`` up
# to ``updated_at`` names a snapshot whose fields are still current, so the
# write goes ahead. The trigger makes the ``now()`` stamp monotonic, so a
# writer that waited on the row lock cannot stamp a field change OLDER than a
# token a client already holds. A NULL ``fields_at`` narrows nothing.
#
# The trigger fires on every UPDATE. A field write that did not move
# ``updated_at`` (a tag rename, a status remap, an FK ``SET NULL``) sets
# ``fields_at`` ABOVE ``updated_at``. The range below is then empty, so only
# equality passes: the token that was current still works, and after the next
# bump it gets 412, as on main. The promote paths
# (``lift_subtasks_to_grandparent``, ``merge._reparent_children``, the kept
# subtasks of ``tasks.delete_task_in``) also stamp ``updated_at`` in the same
# statement, as defence in depth. Each one has its own R8 case in
# ``test_task_precondition_fields_at.py`` (M5 to M8).
#
# ``tasks.agent_delete_task`` keeps STRICT equality and does not call
# :func:`precondition_holds`. A delete is one-way, and ``fields_at`` does not
# see a subtask moved under the task, so any change after the read stales it.
#
# ⚠️ The two rules below are not stylistic — both were MEASURED against a real
# database (spec §9.10.1), and both are cases where the obvious implementation
# reports a safety it does not have:
#
#   1. A NAIVE (offset-stripped) token must be REFUSED, not accepted. asyncpg
#      reinterprets a tz-less datetime in the session zone, so on a UTC box a
#      stripped offset silently compares EQUAL. It would pass every test and
#      begin mis-comparing the moment the session TZ moved.
#   2. The token is never rendered by pg's ``::text`` and never string-compared.
#      Postgres trims trailing zeros (``.1``) where the JSON encoder does not
#      (``.100000``): equal as instants, different as strings. Comparing the
#      parsed ``datetime`` objects is exact, and comparing the strings passes
#      every test written against ordinary microseconds.


def parse_precondition(token: str) -> datetime:
    """Parse an ``If-Match`` token, refusing anything that cannot compare safely."""
    raw = token.strip()
    if raw.startswith('"') and raw.endswith('"') and len(raw) > 1:
        raw = raw[1:-1]          # tolerate the quoted ETag spelling
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="If-Match must be an ISO-8601 timestamp with a UTC offset, "
                   "as returned in the row's 'updated_at'.",
        ) from None
    if parsed.tzinfo is None:
        # Rule 1. This is the whole point of the header being measured.
        raise HTTPException(
            status_code=400,
            detail="If-Match must carry a UTC offset. A timestamp without one "
                   "is ambiguous and would compare against the wrong instant.",
        )
    return parsed


def precondition_holds(row: Any, expected: datetime) -> bool:
    """True when a write with the token *expected* may go ahead on *row*.

    Two arms (see the block above). The token equals ``updated_at``: the rule
    of WS-27bi, unchanged. Or the token lies from ``fields_at`` up to
    ``updated_at``: only a satellite bump moved the stamp since the client read
    the row. The upper bound refuses a made-up future token, which no read ever
    gave. A ``fields_at`` above ``updated_at`` (a field write with no stamp)
    leaves the range empty, so only equality passes. Rule 2 holds in both arms:
    parsed instants, never strings.
    """
    stamp = row.updated_at
    if stamp == expected:
        return True
    fields_at = getattr(row, "fields_at", None)
    return fields_at is not None and fields_at <= expected <= stamp


def require_precondition(row: Any, if_match: str | None, current: dict) -> None:
    """Enforce ``If-Match`` against ``row.updated_at``.

    Since WS-55 MCP-G7 the rule is :func:`precondition_holds`, which also reads
    ``row.fields_at``.

    An ABSENT header still succeeds (D-PM-20): advisory now, mandatory in a later
    release. Made compulsory on day one it would break every existing caller at
    once, which is the failure this decision exists to prevent — R6's
    expand-then-tighten discipline applied to an API rather than a schema.
    """
    # Absent means absent. ⚠️ Not merely ``is None``: FastAPI only resolves a
    # ``Header(...)`` default through the HTTP layer, so an endpoint called
    # DIRECTLY -- which most of this package's tests do -- receives the sentinel
    # object itself. Treating that as a supplied token turned 18 existing tests
    # into 400s the first time this was wired.
    if not isinstance(if_match, str):
        return
    expected = parse_precondition(if_match)
    # MCP-G7: the one rule. A token that it passes goes ahead, and each other
    # token is a mismatch. Rule 2 holds inside it: instants, never strings.
    if precondition_holds(row, expected):
        return
    raise HTTPException(
        status_code=412,
        detail={
            "error": "precondition_failed",
            "message": "This row changed since you loaded it.",
            "current": current,
        },
    )


async def require_exact_version(db: Any, task_id: str, if_match: str | None) -> None:
    """Strict ``If-Match`` for an agent that REPLACES a satellite of a task.

    WS-55 MCP-G2, fix round 1. An assignment moves ``updated_at`` and not
    ``fields_at``, so ``precondition_holds`` passes a token from before
    somebody else's assignment. A replaced set would then drop that person
    in silence. So an agent's PUT keeps strict equality, as
    ``agent_delete_task`` does: any change after the read, a comment too,
    stales the token. The caller reads what it replaces first, so the stamp
    read here is at least as new as the state it replaces. A member's PUT
    keeps :func:`require_precondition`. An absent header passes (D-PM-20).

    The ONE strict check of a replace. Two routes call it: the PUT of the
    assignees (``tasks.set_assignees``) and the PUT of an epic contract
    (``epic_contract.put_epic_contract``, SP-8a), whose save is a satellite
    bump too. It moved here from ``tasks.py`` so that both share it. Do not
    write another copy.
    """
    if not isinstance(if_match, str):
        return
    expected = parse_precondition(if_match)
    stamp = (await db.execute(
        text("SELECT updated_at FROM pm_tasks WHERE id = CAST(:tid AS uuid)"),
        {"tid": task_id},
    )).scalar()
    if stamp != expected:
        raise HTTPException(status_code=412, detail={
            "error": "precondition_failed",
            "message": "This row changed since you loaded it.",
        })


async def count_where(db: Any, table: str, column: str, value: str) -> int:
    total = (await db.execute(
        text(f"SELECT count(*) FROM {table} WHERE {column} = CAST(:value AS uuid)"),
        {"value": value},
    )).scalar()
    return int(total or 0)


# ── Org-wide vocabularies — WS-27bj / D-PM-16 ───────────────────────────────
#
# Migration 175 made ``project_id`` nullable on ``pm_task_types``,
# ``pm_custom_fields`` and ``pm_tags``. **NULL means org-wide**; a value keeps
# meaning the root project it always meant. A project's EFFECTIVE vocabulary is
# ``org-wide ∪ root-local``, and root-local **shadows** org-wide on the same
# identity.
#
# ⚠️ For tags the shadowing is a CORRECTNESS rule, not a preference.
# ``pm_tasks.tags`` stores display TEXT, not a foreign key (migration 156), so an
# org-wide "bug" and a root-local "bug" are the *same tag on every task* while
# being two registry rows with two colours. A union that returned both would make
# "what colour is this tag" unanswerable — and whichever row a renderer happened
# to hit first would be the answer, which is the bug that looks like a flicker.
#
# One seam, three tables, deliberately: this package already carries one status
# vocabulary, one visibility clause and one task store, and a second way to scope
# a vocabulary is the CLAUDE.md §5 defect.

#: Each vocabulary table → how a row's identity WITHIN one scope is written, over
#: the **column** and over the **bound value**. Each mirrors the rule that table
#: already had before 175 (`lower(name)` for tags, `name` for types, `field_key`
#: for fields) rather than inventing a new normalisation, and each is one half of
#: migration 175's index pair.
#:
#: ⚠️ The two halves are ONE entry so they cannot drift. Lowering the column but
#: not the parameter matches nothing and reports "no such tag" — a silent wrong
#: answer rather than an error, which is the shape that survives review.
VOCABULARY_IDENTITY: dict[str, tuple[str, str]] = {
    "pm_task_types": ("name", ":value"),
    "pm_custom_fields": ("field_key", ":value"),
    "pm_tags": ("lower(name)", "lower(:value)"),
}


def vocabulary_scope(alias: str = "") -> str:
    """The WHERE arm selecting one project's effective vocabulary.

    Binds ``:root`` and nothing else, on purpose — see below.

    ⚠️ **The tenant is composed onto the org-wide arm explicitly**, exactly as
    :func:`task_visibility_clause` composes it above the grant closure. The
    root-local arm is anchored by ``project_id`` — a project the caller was
    already shown — but ``project_id IS NULL`` is anchored by *nothing* on its
    own. Leaving it to RLS alone would make one forgotten ``FORCE ROW LEVEL
    SECURITY`` on one table the difference between a tenant's private vocabulary
    and every tenant's, and that is not a failure a test of this endpoint would
    show. Two independent fences, on purpose.

    The tenant is read from ``:root``'s own project row rather than taken as a
    second parameter, and that is the safer of the two: it makes the clause a
    pure function of the root, so no caller can compose it correctly-but-without
    the tenant. Every one of them has already put ``:root`` through
    :func:`load_visible_project`, so the anchor is a row the caller was
    demonstrably allowed to see — a stronger fact than an org id passed
    alongside. The cost is a primary-key point read on an already-planned query.
    """
    project = f"{alias}.project_id" if alias else "project_id"
    org = f"{alias}.organization_id" if alias else "organization_id"
    return (
        f"({project} = CAST(:root AS uuid)"
        f" OR ({project} IS NULL AND {org} = ("
        f"      SELECT p.organization_id FROM pm_projects p"
        f"       WHERE p.id = CAST(:root AS uuid))))"
    )


async def org_wide_exists(db: Any, table: str, root: str, value: Any) -> bool:
    """Does the tenant already hold an ORG-WIDE row with this identity?

    Needed because :func:`shadowed` deliberately hides the org-wide row when a
    root-local one covers it, so a create path that checked the effective list
    would not see the row its INSERT is about to collide with — and migration
    175's ``uq_*_org_*`` index would answer that with an IntegrityError, i.e. a
    500 where a 409 naming the clash belongs.

    ``table`` indexes :data:`VOCABULARY_IDENTITY`, so the interpolated fragments
    come from that literal map and never from caller input.
    """
    column, bind = VOCABULARY_IDENTITY[table]
    row = (await db.execute(
        text(
            f"SELECT 1 FROM {table} "
            f" WHERE project_id IS NULL AND {column} = {bind} "
            f"   AND organization_id = (SELECT p.organization_id FROM pm_projects p"
            f"                           WHERE p.id = CAST(:root AS uuid))"
        ),
        {"root": root, "value": value},
    )).fetchone()
    return row is not None


def archive_note(status_name: str | None, category: str) -> str:
    """What the activity row says when a task is filed.

    ## The guard that used to live here, and why it is gone

    Until 2026-09-21 this function REFUSED to archive anything whose status
    category was not `done` or `cancelled` (P-3, lifted from Plane). Owner
    ruling that day removed it, and the reasoning is worth keeping because
    the guard was not silly — it was answering the right question in the
    wrong place.

    **What archive means here.** The owner's words: "archive is primarily
    just to hide the task from the project reviews and views where it might
    not be relevant at the moment but might become relevant later." A SHELF.
    Not a graveyard, and not a synonym for an outcome.

    Three consequences followed:

    * **Parking and abandoning are different acts.** Requiring `cancelled`
      to express "not now" records an outcome that did not happen, and
      permanently, in the history.
    * **Many projects have no cancelled lane at all.** A lane set is
      per-root and hand-editable, so the guard could refuse an act with no
      legal way to satisfy it.
    * **"Never again" already has a verb.** `DELETE /tasks/{id}` shipped
      2026-09-20. Archive no longer has to carry both meanings.

    It was also inconsistent: `tree.archive_node` files a whole PROJECT from
    any state, open tasks and all, and never had a guard. The bigger act was
    the unguarded one.

    ⚠️ **What the guard was PROTECTING is real and did not go away.**
    Archived tasks are excluded from the current-state analytics — open
    counts, overdue, "who is overloaded", the forecast — while the
    historical reads deliberately keep them (`analytics.py`: "an archive
    sweep in September must not empty July"). So parking ten open tasks
    improves the forecast because work vanished, not because it finished.
    Under a shelf reading that exclusion is CORRECT — parked work is not
    active work — but it must be **visible rather than silent**. The
    `Archived` filter is half of that. Showing the count beside the open
    one, so a reader sees "6 open · 3 archived", is the other half and is
    not built yet.

    ⚠️ **This is why the note names the lane.** The status no longer implies
    the outcome, so the history has to carry it: a task filed from `To do`
    and a task filed from `Done` are different events, and six months later
    the lane it sat in is the only thing that says which.
    """
    lane = (status_name or "").strip()
    if not lane:
        return "Task archived"
    if category in CLOSING_CATEGORIES:
        return f"Task archived from {lane}"
    # Said plainly, because this is the case the old guard forbade and the
    # one a reader of the history is most likely to be surprised by.
    return f"Task archived from {lane} — still open"


def is_org_wide(row: Any) -> bool:
    """Is this vocabulary row the tenant's rather than one project's?"""
    return getattr(row, "project_id", None) is None


def shadowed(rows: list[Any], identity: Callable[[Any], Any]) -> list[Any]:
    """``org-wide ∪ root-local`` collapsed so each identity appears **once**.

    Root-local wins. Pure, and separate from the SQL, because the interesting
    case is the one a query would hide: the same identity arriving twice. A
    ``DISTINCT ON`` would do it in the database and would be perfectly correct —
    it is written here instead so the tie-break can be asserted directly rather
    than inferred from an ``ORDER BY`` somebody may later "tidy" into the wrong
    order. The row counts are bounded (40 fields, 500 tags), so this costs
    nothing.

    Incoming order is preserved, and a shadowed row keeps the POSITION its
    org-wide twin held rather than jumping to where the local row sorted: the
    list is alphabetical by name and the two share a name, so the position is the
    same either way — but stating it means a later reorder cannot quietly become
    a reshuffle.
    """
    winners: dict[Any, Any] = {}
    order: list[Any] = []
    for row in rows:
        key = identity(row)
        if key not in winners:
            winners[key] = row
            order.append(key)
        elif is_org_wide(winners[key]) and not is_org_wide(row):
            winners[key] = row
    return [winners[key] for key in order]


def refuse_org_wide_write(row: Any, what: str) -> None:
    """Refuse a per-project mutation aimed at an org-wide row.

    ⚠️ **This is a guard, not a policy choice.** Every rename/merge/delete path
    in this package reads ``str(existing.project_id)`` and hands it to a
    ``CAST(:root AS uuid)``. For an org-wide row that is ``str(None)`` — the
    literal string ``"None"`` — which Postgres answers with an unhandled cast
    error, i.e. a 500 on a route that should have said no. Refusing by name is
    what turns that into an answer.

    Managing org-wide vocabularies is explicitly out of scope for WS-27bj
    (§9.11): the seam lands first, the admin surface follows. Until it does, an
    org-wide row is created deliberately and edited nowhere, which is the
    conservative half of "ship dark".
    """
    if is_org_wide(row):
        raise HTTPException(
            status_code=409,
            detail=(
                f"'{getattr(row, 'name', what)}' is an organization-wide {what} "
                "and cannot be changed from inside one project. Org-wide "
                "vocabularies are managed for the whole organization."
            ),
        )


def refuse_org_wide_rescope(
    values: dict, allowed: frozenset[str], what: str,
) -> None:
    """Refuse the keys of an org-wide edit whose meaning is per-PROJECT.

    D-PM-16 lets a row be the organization's or one project's. It does not say
    what a *per-project* attribute means on an organization's row, and three of
    them have no answer yet:

    * ``is_default`` — the default type of WHICH project? ``_clear_other_defaults``
      is scoped to one root, so an org-wide default would silently un-default
      one tree and leave every other tree's alone.
    * ``field_type`` and ``options`` — both are guarded by "is this in use",
      and in use across an organization is a different question with a
      different answer.

    Refusing them by name is the conservative half. The owner's decision of
    2026-09-20 was about the RENAME, and a rename is what this allows.
    """
    blocked = sorted(k for k in values if k not in allowed)
    if blocked:
        raise HTTPException(
            status_code=409,
            detail=(
                f"An organization-wide {what} can be renamed and described, "
                f"not re-scoped. {', '.join(blocked)} "
                f"{'is' if len(blocked) == 1 else 'are'} decided per project."
            ),
        )


def require_org_vocabulary_edit(user: Any, what: str) -> None:
    """Permission to change a row that ALREADY applies to every project.

    ⚠️ **The create flag does not gate this, and that is deliberate.**
    ``org_vocabularies_enabled`` gates the act that is hard to walk back —
    minting a row that appears everywhere at once. Turning creates off later
    must not strand the rows already minted as uneditable, which would be a
    worse state than either setting.

    ⚠️ **This permission is the WHOLE authorization, because there is no
    project to check.** Every per-project path here anchors on
    :func:`load_visible_project` — a row the caller was demonstrably allowed to
    see. An org-wide row has no project, so the two fences are the tenant
    session (RLS) and :data:`ORG_VOCABULARY_WRITE`, which is owner/admin only.
    """
    if not (user is not None and user.has_permission(ORG_VOCABULARY_WRITE)):
        raise HTTPException(
            status_code=403,
            detail=(
                f"'{what}' applies to every project in the organization, so "
                "changing it needs organization settings permission."
            ),
        )


def governed_tasks_scope(row: Any, table: str | None = None) -> tuple[str, dict]:
    """The WHERE arm selecting the tasks a vocabulary row governs, and its params.

    🔴 **This replaces the bug ``refuse_org_wide_write`` was built to hide.**
    Every write path here read ``str(row.project_id)`` and handed it to a
    ``CAST(:root AS uuid)``. For an org-wide row that is ``str(None)`` — the
    literal string ``"None"`` — and Postgres answers an unhandled cast error,
    so a route that should have said something said 500. Refusing by name
    turned the crash into an answer. Scoping correctly removes the crash.

    The organization is read from the ROW, not from the caller. The row came
    out of a tenant session, so its ``organization_id`` is already this
    tenant's — and taking it from the row means the scope cannot disagree with
    the thing being renamed.
    """
    if is_org_wide(row):
        where = "organization_id = CAST(:scope AS uuid)"
        params: dict[str, Any] = {"scope": str(row.organization_id)}
        if table in SHADOW_VALUE:
            # ⚠️ H-205 — a space that holds its OWN row of this identity
            # shadows the shared one (D-PM-16), and its tasks wear the space's
            # tag or file under the space's field. Tags are TEXT and values
            # are keyed by field_key, so an organization-wide rewrite would
            # rename, strip or clear the space's own data. Those roots are
            # left out. Task types need no exclusion: `type_id` is a key.
            match, attr = SHADOW_VALUE[table]
            where += (
                " AND root_project_id NOT IN ("
                f"  SELECT s.project_id FROM {table} s"
                "   WHERE s.project_id IS NOT NULL"
                "     AND s.organization_id = CAST(:scope AS uuid)"
                f"    AND {match})"
            )
            params["shadow"] = getattr(row, attr)
        return where, params
    return (
        "root_project_id = CAST(:scope AS uuid)",
        {"scope": str(row.project_id)},
    )


#: The vocabularies whose task data is keyed by the row's identity, and the
#: row attribute that identity reads (H-205). See `governed_tasks_scope`.
#: Each mirrors that table's identity rule in `VOCABULARY_IDENTITY`.
SHADOW_VALUE: dict[str, tuple[str, str]] = {
    "pm_tags": ("lower(s.name) = lower(:shadow)", "name"),
    "pm_custom_fields": ("s.field_key = :shadow", "field_key"),
}


#: The permission that may write the tenant's shared vocabulary.
#:
#: An org-wide row lands in **every project in the organization**, including ones
#: the writer cannot see. That crosses the visibility boundary the rest of this
#: package is built to respect, so it is not enough to hold a grant on the
#: project the request came through. ``admin:settings:manage`` is owner/admin
#: only (migration 130 line 201) — a manager holds ``data:org:read`` and does not
#: get this.
ORG_VOCABULARY_WRITE = "admin:settings:manage"

#: The env switch spelling this package inherits from ``ACTION_BROKER_ENFORCE``.
_ORG_VOCABULARY_FLAG = "PROJECTS_ORG_VOCABULARIES"

_TRUTHY = frozenset({"1", "on", "true", "yes"})


def org_vocabularies_enabled() -> bool:
    """Is the affordance that CREATES an org-wide row released? Default **OFF**.

    Ship dark (§9.11, `engineering_practice.md` §2): the flag gates the create,
    never the read union. Creating an org-wide row is the half that is hard to
    walk back — it appears in every project at once, and un-creating it means
    deciding what happens to the tasks that started using it — whereas reading a
    union that is empty until something creates a row is a no-op by construction.

    Read at CALL time, not import time, so the flip is a restart rather than a
    release and a test can set it around one call. Same idiom as
    ``routes/tasks/providers.py``'s ``ACTION_BROKER_ENFORCE``.
    """
    import os

    return (os.environ.get(_ORG_VOCABULARY_FLAG) or "").strip().lower() in _TRUTHY


def require_known_tenant(vis: Visibility, what: str) -> None:
    """Refuse to mint an org-wide row for a caller with no resolved tenant.

    ``Visibility.organization_id`` is ``None`` for somebody the directory has no
    ``app_user`` row for — a mention recipient, a service identity nobody
    onboarded. For READS that fails closed by construction (``column = NULL`` is
    never true, so they see nothing). A WRITE has no such luck: the insert would
    reach ``organization_id NOT NULL`` and surface as a 500 on a request that was
    simply not answerable.
    """
    if vis.organization_id is None:
        raise HTTPException(
            status_code=403,
            detail=f"An organization-wide {what} needs a caller the directory "
                   f"knows; this account has no organization.",
        )


def require_same_tenant(vis: Visibility, row: Any) -> None:
    """Refuse a shared row of ANOTHER organization, as 404 (R5).

    🔴 **The PS-3b review's P0.** A shared row has no project, so no
    ``load_visible_project`` fences it. ``require_row`` loads by id alone, and
    the permission check asks only what the caller may do in THEIR
    organization. FORCE RLS is the other fence, and it is not live on
    production (work_plan.md H3). Without this, an admin of one organization
    who knew the id of another's shared tag could rename it, strip it from
    every task there, or read the count of that organization's tasks.
    """
    if vis.organization_id is None or str(getattr(row, "organization_id", "")) != str(
        vis.organization_id
    ):
        raise HTTPException(status_code=404, detail="Not found.")


def require_org_vocabulary_write(user: Any) -> None:
    """Both gates for minting an org-wide row: the flag, then the permission."""
    if not org_vocabularies_enabled():
        # 403 rather than R5's 404, and the distinction is worth stating: R5
        # makes 404 the answer so an error code cannot become an oracle for what
        # exists in another department. A dark FEATURE is not a resource and
        # leaks nothing about anybody — answering 404 here would only send a
        # caller hunting for a project that is sitting right in front of them.
        raise HTTPException(
            status_code=403,
            detail="Organization-wide vocabularies are not enabled here.",
        )
    if not (user is not None and user.has_permission(ORG_VOCABULARY_WRITE)):
        raise HTTPException(
            status_code=403,
            detail=(
                "An organization-wide entry applies to every project in the "
                "organization, so it needs organization settings permission."
            ),
        )


# ── Hierarchy — the two self-FKs, and their only rules ──────────────────────

async def root_project_id(db: Any, project_id: str) -> str:
    """Walk to the root of ``project_id``'s tree.

    Bounded by :data:`MAX_DEPTH` for the same reason the cycle checks are: this
    runs on the write path, and a corrupted parent chain must fail loudly rather
    than spin.
    """
    current = project_id
    for _ in range(MAX_DEPTH):
        row = (await db.execute(
            text(
                "SELECT parent_project_id FROM pm_projects "
                "WHERE id = CAST(:id AS uuid)"
            ),
            {"id": current},
        )).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Project not found")
        parent = getattr(row, "parent_project_id", None)
        if parent is None:
            return str(current)
        current = str(parent)
    raise HTTPException(
        status_code=422,
        detail="Project hierarchy is deeper than the supported maximum.",
    )


#: Every project that resolves its statuses to ``:pid`` — the node itself, plus
#: descendants, stopping at any descendant that owns a set of its own.
#:
#: ⚠️ The ``NOT p.owns_statuses`` sits in the RECURSIVE arm, so the walk does not
#: descend THROUGH an owner. That is the whole scoping rule: a subproject with
#: its own lanes is outside its parent's blast radius, and so is everything
#: under it. Putting the test in a WHERE at the end would collect the owner's
#: children anyway, which is the bug this shape prevents.
_STATUS_SCOPE_SQL = """
WITH RECURSIVE scope AS (
    SELECT id FROM pm_projects WHERE id = CAST(:pid AS uuid)
    UNION ALL
    SELECT p.id FROM pm_projects p
      JOIN scope s ON p.parent_project_id = s.id
     WHERE NOT p.owns_statuses
)
"""


async def status_owner_id(db: Any, project_id: str) -> str:
    """The node whose status set ``project_id`` uses.

    The nearest node at or above it carrying ``owns_statuses`` — migration 196.
    A root always carries it (that migration's CHECK), so the walk always ends.

    ⚠️ **This REPLACES walking to the root** for anything status-shaped. Before
    2026-09-06 the two were the same question and ``root_project_id`` answered
    both; they are now different questions, and the task counter and the tenant
    still want the root. Reaching for the wrong one is silent: it works
    perfectly until somebody overrides a subproject.

    One recursive query rather than a loop of round-trips, because this is on
    the read path of every board. Bounded by :data:`MAX_DEPTH` inside the CTE
    for the reason the cycle checks are bounded — a corrupted parent chain must
    fail loudly rather than spin.
    """
    row = (await db.execute(
        text(
            # ⚠️ Named `status_chain`, NOT `chain`. `core.is_runnable_with_
            # ancestors` already owns a CTE called `chain`, and the two are told
            # apart by name in more than one place — the test fakes dispatch on
            # it, and a shared name makes one query silently answer as the
            # other. A distinct name is the cheapest fence available here.
            "WITH RECURSIVE status_chain AS ("
            "  SELECT id, parent_project_id, owns_statuses, 0 AS depth"
            "    FROM pm_projects WHERE id = CAST(:id AS uuid)"
            "  UNION ALL"
            "  SELECT p.id, p.parent_project_id, p.owns_statuses, c.depth + 1"
            "    FROM pm_projects p JOIN status_chain c"
            "      ON p.id = c.parent_project_id"
            "   WHERE c.depth < :max_depth"
            ") SELECT id FROM status_chain WHERE owns_statuses"
            " ORDER BY depth LIMIT 1"
        ),
        {"id": project_id, "max_depth": MAX_DEPTH},
    )).fetchone()
    if row is None:
        # Either the node does not exist, or its whole chain owns nothing —
        # which migration 196's CHECK makes impossible for an intact tree.
        raise HTTPException(
            status_code=404, detail="Project not found, or its tree has no statuses.",
        )
    return str(row.id)


async def status_scope_ids(db: Any, project_id: str) -> list[str]:
    """The projects whose tasks move when ``project_id`` changes its set."""
    rows = (await db.execute(
        text(_STATUS_SCOPE_SQL + "SELECT id FROM scope"), {"pid": project_id},
    )).fetchall()
    return [str(r.id) for r in rows]


#: How many projects use each set in ``:owners``, with the owner left out. It
#: is ``used_by`` of ``GET /nodes/{id}/status-set`` (projects_settings.md §9.4,
#: PST-1).
#:
#: The walk of :data:`_STATUS_SCOPE_SQL`, from many owners at once, with one
#: count for each owner. So a list of N owners costs one query, not N.
#:
#: ⚠️ The ``NOT p.owns_statuses`` sits in the RECURSIVE arm, as it does in
#: :data:`_STATUS_SCOPE_SQL`. A nested owner and every node under it use
#: another set, so the walk must not go through it. A test at the end would
#: count the children of a nested owner. Fence:
#: ``tests/unit/test_projects_status_set_read_r8.py``.
#:
#: ⚠️ The walk goes THROUGH a folder, so a project under a folder counts. The
#: count leaves the folder out, because a folder holds no lanes (the rule of
#: :func:`node_kind`, and of ``hasStatusSet`` in the frontend ``tree.ts``). A
#: NULL kind reads as a project (R6 expand).
#:
#: It counts every row that the tenant session reads, and Postgres RLS binds
#: that session to one organization. A project that the caller cannot see
#: still counts, because an edit changes its lanes too.
_STATUS_USERS_SQL = """
WITH RECURSIVE status_users AS (
    SELECT id AS owner_id, id, kind FROM pm_projects
     WHERE id = ANY(CAST(:owners AS uuid[]))
    UNION ALL
    SELECT u.owner_id, p.id, p.kind FROM pm_projects p
      JOIN status_users u ON p.parent_project_id = u.id
     WHERE NOT p.owns_statuses
)
SELECT owner_id,
       count(*) FILTER (
           WHERE id <> owner_id AND COALESCE(kind, 'project') <> 'folder'
       ) AS used_by
  FROM status_users GROUP BY owner_id
"""


def holds_lanes(node: Any) -> bool:
    """True when ``node``'s own board shows lanes, so a status edit reaches it.

    A folder holds no lanes (:func:`node_kind`). A team space holds no task and
    shows no board (:func:`is_team_space`, owner directive 2026-08-31). A
    personal root holds the Inbox, so it counts. The reach of a status edit
    (PST-1, §9.5) adds the owner only when this is true.
    """
    return (
        node_kind(getattr(node, "kind", None)) != "folder"
        and not is_team_space(node)
    )


async def status_users(db: Any, owner_ids: list[str]) -> dict[str, int]:
    """``{owner id: projects that use its set, the owner left out}``.

    One grouped query for every owner in ``owner_ids``. An id that has no row
    in the tenant is not in the answer.
    """
    if not owner_ids:
        return {}
    rows = (await db.execute(
        text(_STATUS_USERS_SQL), {"owners": list(owner_ids)},
    )).fetchall()
    return {str(r.owner_id): int(r.used_by) for r in rows}


#: The projects below one root that hold tasks: the N of a root-local tag,
#: custom field or task type (HRD-9a, ``chat_failure_modes.md`` §6, C5).
#:
#: ⚠️ NOT :data:`_STATUS_USERS_SQL`. A status set stops at a node that owns
#: its own set, and a vocabulary row does not. A root-local row is the root's
#: (D-PM-16), so it reaches every task of the tree, a subproject that owns
#: its statuses too. So the walk has no ``owns_statuses`` test.
#:
#: The walk goes THROUGH a folder, and the count leaves the folder out,
#: because a folder holds no tasks (:func:`node_kind`). A NULL kind reads as
#: a project (R6 expand). The root is not counted here, because a team space
#: holds no tasks. :func:`vocabulary_reach` adds a root that holds tasks.
#:
#: ``depth`` bounds the walk at :data:`MAX_DEPTH`, as the climbs are bounded.
#: Each row of the recursive arm names the root's organization, beside RLS:
#: two independent fences, as :func:`vocabulary_scope` composes them. A
#: project that the caller cannot see still counts, because a change of the
#: row changes its tasks too. Fence: ``tests/unit/test_shared_vocab_reach_r8.py``.
_TREE_PROJECTS_SQL = """
WITH RECURSIVE tree_projects AS (
    SELECT p.id, p.kind, p.organization_id, 0 AS depth
      FROM pm_projects p WHERE p.id = CAST(:root AS uuid)
    UNION ALL
    SELECT c.id, c.kind, c.organization_id, t.depth + 1
      FROM pm_projects c
      JOIN tree_projects t ON c.parent_project_id = t.id
     WHERE c.organization_id = t.organization_id AND t.depth < :max_depth
)
SELECT count(*) FILTER (
           WHERE depth > 0 AND COALESCE(kind, 'project') <> 'folder'
       ) AS below
  FROM tree_projects
"""


async def vocabulary_reach(db: Any, vis: Visibility, project_id: str) -> dict:
    """The root of ``project_id``'s tree, and N (HRD-9a).

    ``projects`` is N: each project in the root's tree that holds tasks. A
    folder and a team space do not count, and a personal root does
    (:func:`holds_lanes`). A hidden project counts.

    The node anchors the read, so a node that the caller cannot see, or a
    node of another organization, is 404 (R5). The root comes from
    :func:`root_project_id`, as ``tags._root_for`` finds it. ``root_name``
    is ``None`` when the caller cannot see the root, so the answer never
    names a hidden space (``chat_failure_modes.md`` §8, Q5). ``root_id`` is
    ``None`` then too, and ``root_hidden`` is true (task 6484). Nothing here
    takes a tenant or an identity from the request.
    """
    await load_visible_project(db, vis, project_id)
    root_id = await root_project_id(db, project_id)
    root = (await db.execute(
        text(
            "SELECT id, name, kind, parent_project_id, personal_owner "
            "  FROM pm_projects WHERE id = CAST(:root AS uuid)"
        ),
        {"root": root_id},
    )).fetchone()
    if root is None:
        raise HTTPException(status_code=404, detail="Project not found")
    seen = (await db.execute(
        text(
            "SELECT 1 FROM pm_projects "
            f" WHERE id = CAST(:root AS uuid) AND {vis.project_clause()}"
        ),
        {"root": root_id, **vis.params},
    )).fetchone()
    below = (await db.execute(
        text(_TREE_PROJECTS_SQL), {"root": root_id, "max_depth": MAX_DEPTH},
    )).scalar()
    return {
        "root_id": root_id if seen is not None else None,
        "root_hidden": seen is None,
        "root_name": root.name if seen is not None else None,
        "root_kind": "personal" if getattr(root, "personal_owner", None) else "space",
        "projects": int(below or 0) + (1 if holds_lanes(root) else 0),
    }


#: Where a task lands when its lane is not in the set it now resolves to.
#:
#: Name first, then the same category, then the first lane that is not triage.
#: The name arm is what keeps a "Blocked" task blocked across a move — the old
#: behaviour dumped every moved task into the destination's default and lost
#: that, which read as the board forgetting where things were.
_REMAP_TARGET_SQL = """
COALESCE(
  (SELECT n.id FROM pm_task_statuses n
    WHERE n.project_id = CAST(:owner AS uuid)
      AND lower(btrim(n.name)) = lower(btrim(old.name))
    ORDER BY n.position, n.name LIMIT 1),
  (SELECT n.id FROM pm_task_statuses n
    WHERE n.project_id = CAST(:owner AS uuid)
      AND n.category = old.category
    ORDER BY n.position, n.name LIMIT 1),
  (SELECT n.id FROM pm_task_statuses n
    WHERE n.project_id = CAST(:owner AS uuid)
      AND n.category <> :triage
    ORDER BY __ORDER__ LIMIT 1)
)
""".replace("__ORDER__", status_order_sql("n"))


async def remap_task_statuses(
    db: Any,
    *,
    project_id: str,
    owner_id: str,
    mapping: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Move every task in scope that points outside ``owner_id``'s set.

    Runs after anything that changes which set a project resolves to: the
    inherit/override switch, a copy, and the two moves (a node between spaces,
    a task between projects). One helper, so the four cannot disagree about
    where a homeless task goes.

    ``mapping`` is the answer a human gave in the mapping card — old status id →
    new status id. It is applied FIRST, and the automatic rule then sweeps
    whatever it did not cover. That ordering is deliberate: the card can only
    ever improve on the automatic answer, and a card built from stale counts
    cannot leave a task behind.

    ⚠️ **Completion is corrected afterwards, and only for tasks that moved.**
    Crossing into ``done``/``cancelled`` stamps ``completed_at``; crossing out
    clears it. Doing it for every task in scope would re-stamp rows nothing
    touched and rewrite their completion dates.

    The caller owns the transaction. Every statement here must commit with the
    ownership flag that made them necessary, or a failure leaves tasks in a set
    the project no longer uses.
    """
    scope = await status_scope_ids(db, project_id)
    if not scope:
        return {"moved": 0, "completed": 0, "reopened": 0}

    moved: set[str] = set()

    if mapping:
        rows = (await db.execute(
            text(
                "UPDATE pm_tasks t SET status_id = m.new_id "
                # The two-argument unnest, which pairs the arrays positionally.
                # Two separate unnests in a SELECT list is the older spelling
                # and it cross-joins on unequal lengths instead of failing.
                "  FROM unnest(CAST(:olds AS uuid[]), CAST(:news AS uuid[])) "
                "       AS m(old_id, new_id) "
                " WHERE t.status_id = m.old_id "
                "   AND t.project_id = ANY(CAST(:scope AS uuid[])) "
                "RETURNING t.id"
            ),
            {
                "olds": list(mapping.keys()),
                "news": list(mapping.values()),
                "scope": scope,
            },
        )).fetchall()
        moved.update(str(r.id) for r in rows)

    rows = (await db.execute(
        text(
            "UPDATE pm_tasks t SET status_id = " + _REMAP_TARGET_SQL
            + "  FROM pm_task_statuses old "
            " WHERE old.id = t.status_id "
            "   AND t.project_id = ANY(CAST(:scope AS uuid[])) "
            "   AND old.project_id <> CAST(:owner AS uuid) "
            "RETURNING t.id"
        ),
        {"owner": owner_id, "scope": scope, "triage": TRIAGE_CATEGORY},
    )).fetchall()
    moved.update(str(r.id) for r in rows)

    if not moved:
        return {"moved": 0, "completed": 0, "reopened": 0}

    counts = (await db.execute(
        text(
            "UPDATE pm_tasks t SET completed_at = CASE "
            "         WHEN s.category = ANY(:closing) "
            "         THEN COALESCE(t.completed_at, now()) ELSE NULL END "
            "  FROM pm_task_statuses s "
            " WHERE s.id = t.status_id AND t.id = ANY(CAST(:ids AS uuid[])) "
            # Only where the lane and the row disagree about being closed, so
            # a task that was already complete keeps the date it completed on.
            "   AND (s.category = ANY(:closing)) <> (t.completed_at IS NOT NULL) "
            "RETURNING s.category = ANY(:closing) AS closed"
        ),
        {"ids": sorted(moved), "closing": sorted(CLOSING_CATEGORIES)},
    )).fetchall()
    # WS-MCP SW-18e (task 5932). This write skips `apply_status_transition`,
    # so it ends here each wait for review that it left out of the review
    # lane, and closes its bells. A wait that stays in the lane holds.
    # Imported here: `agent_review` imports this module.
    from gateway.routes.projects.agent_review import end_waits_out_of_lane

    await end_waits_out_of_lane(db, moved)
    return {
        "moved": len(moved),
        "completed": sum(1 for r in counts if r.closed),
        "reopened": sum(1 for r in counts if not r.closed),
    }


async def remap_one_status(db: Any, *, status_id: str, owner_id: str) -> str:
    """Where ONE task's lane lands in another set.

    The same three-step rule :func:`remap_task_statuses` applies in bulk, for
    the single-task case: moving a task between two projects that do not share
    a set. It used to land in the destination's default, which lost the lane —
    a "Blocked" task arrived as "To do" and the board looked like it had
    forgotten. Name first keeps it blocked.
    """
    row = (await db.execute(
        text(
            "SELECT " + _REMAP_TARGET_SQL + " AS target "
            "  FROM pm_task_statuses old WHERE old.id = CAST(:sid AS uuid)"
        ),
        {"sid": status_id, "owner": owner_id, "triage": TRIAGE_CATEGORY},
    )).fetchone()
    if row is None or row.target is None:
        raise HTTPException(
            status_code=422,
            detail=(
                "The destination has no statuses, so there is nowhere for this "
                "task to land."
            ),
        )
    return str(row.target)


async def remap_one_type(db: Any, *, type_id: str, root_id: str) -> str | None:
    """Where ONE task's TYPE lands in another root's registry (WS-27bl).

    🔴 **The defect this exists to close.** Task types are root-scoped
    (:func:`vocabulary_scope`), and every cross-root move before 2026-09-19
    carried ``type_id`` untouched. The task then pointed at a row in the SOURCE
    root's registry. Nothing raised, nothing logged; the type simply stopped
    resolving, and the board drew a task with no type while the column still
    held an id.

    By NAME, which is the only thing two registries can share — ids cannot be,
    and a position would match "the first one" to "the first one".

    **``None`` when the destination has no such type, and that is the answer,
    not a failure.** A cleared type is honest and a member can set a new one. A
    dangling id is neither. This deliberately differs from
    :func:`remap_one_status`, which raises instead: a task must be in SOME lane
    to appear on a board at all, while a task with no type is an ordinary row.
    """
    row = (await db.execute(
        text(
            "SELECT n.id FROM pm_task_types n "
            " WHERE n.project_id = CAST(:root AS uuid) "
            "   AND lower(btrim(n.name)) = ("
            "       SELECT lower(btrim(o.name)) FROM pm_task_types o "
            "        WHERE o.id = CAST(:tid AS uuid))"
            " ORDER BY n.name LIMIT 1"
        ),
        {"tid": type_id, "root": root_id},
    )).fetchone()
    return str(row.id) if row else None


async def assert_no_project_cycle(
    db: Any, project_id: str, new_parent_id: str | None,
) -> None:
    """Refuse a re-parent that would make a project its own ancestor."""
    if new_parent_id is None:
        return
    if str(new_parent_id) == str(project_id):
        raise HTTPException(
            status_code=422, detail="A project cannot be its own parent.",
        )
    current: str | None = str(new_parent_id)
    for _ in range(MAX_DEPTH):
        if current is None:
            return
        if str(current) == str(project_id):
            raise HTTPException(
                status_code=422,
                detail="That move would put the project inside its own subtree.",
            )
        row = (await db.execute(
            text(
                "SELECT parent_project_id FROM pm_projects "
                "WHERE id = CAST(:id AS uuid)"
            ),
            {"id": current},
        )).fetchone()
        if row is None:
            return
        parent = getattr(row, "parent_project_id", None)
        current = str(parent) if parent is not None else None
    raise HTTPException(
        status_code=422,
        detail="Project hierarchy is deeper than the supported maximum.",
    )


async def assert_no_task_cycle(
    db: Any, task_id: str, new_parent_id: str | None,
) -> None:
    """Refuse a re-parent that would make a task its own ancestor."""
    if new_parent_id is None:
        return
    if str(new_parent_id) == str(task_id):
        raise HTTPException(
            status_code=422, detail="A task cannot be its own parent.",
        )
    current: str | None = str(new_parent_id)
    for _ in range(MAX_DEPTH):
        if current is None:
            return
        if str(current) == str(task_id):
            raise HTTPException(
                status_code=422,
                detail="That move would put the task inside its own subtree.",
            )
        row = (await db.execute(
            text("SELECT parent_task_id FROM pm_tasks WHERE id = CAST(:id AS uuid)"),
            {"id": current},
        )).fetchone()
        if row is None:
            return
        parent = getattr(row, "parent_task_id", None)
        current = str(parent) if parent is not None else None
    raise HTTPException(
        status_code=422,
        detail="Task hierarchy is deeper than the supported maximum.",
    )


def is_epic_type(row: Any) -> bool:
    """Does this ``pm_task_types`` row carry §3.4's root-level rule?

    **The flag first** (WS-27ae / P-28, migration 168): ``is_epic`` is what the
    rule keys off, so a project can name its top level "Initiative" and still
    get the rule. The seed-name arm behind it is kept deliberately and is not
    dead code — it is what an old row looks like in the window between the
    migration applying and the write path stamping the flag, and it is the
    predicate migration 168's backfill copies, so the two cannot disagree about
    a type that existed before the column.

    A user-created type merely *called* "Epic" still does not inherit the rule:
    the second arm keeps its ``is_system`` guard.
    """
    if bool(getattr(row, "is_epic", False)):
        return True
    return (
        bool(getattr(row, "is_system", False))
        and getattr(row, "name", "") == EPIC_TYPE_NAME
    )


#: WS-39 EM-6 (``project_management_app.md`` §13.10.4). The word that a person
#: reads for the system type "Epic" where ``PROJECTS_PLAN_VIEW_ORGS`` is on.
MILESTONE_LABEL = "Milestone"


def type_label(row: Any, organization_id: str | None) -> str:
    """The word that a person reads for this ``pm_task_types`` row. THE one
    place that decides it (EM-6, rule 3).

    "Milestone" for the system type "Epic" while the plan flag holds the org.
    The stored name in each other case, so a team's own top-level type keeps
    its name, and the flag off changes nothing. The stored name never changes:
    :func:`is_epic_type` and the SQL of the filters read it.
    """
    name = str(getattr(row, "name", "") or "")
    if (
        bool(getattr(row, "is_system", False))
        and name == EPIC_TYPE_NAME
        and plan_view_allowed(organization_id)
    ):
        return MILESTONE_LABEL
    return name


def type_wire(row: Any, organization_id: str | None) -> dict[str, Any]:
    """One type row as a route sends it, with ``label`` beside ``name``."""
    return {**row_to_dict(row, TypeModel), "label": type_label(row, organization_id)}


#: The seeded system type, for the word of a text that names no row.
_SYSTEM_EPIC = SimpleNamespace(name=EPIC_TYPE_NAME, is_system=True)
_EPIC_WORD = re.compile(r"\b(?:(an) )?(epic)(s?)\b", re.IGNORECASE)


#: Marks that draw nothing and that are not format characters (category Cf):
#: the joiner and the blank letters, the variation selectors, the blank braille.
_BLANK_MARKS = re.compile(
    "[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180d\u180f\u2065\u2800\ufe00-\ufe0f"
    "\ufff0-\ufff8\U000e0000-\U000e0fff]")


def as_read(name: str) -> str:
    """*name* as an eye reads it, to compare two names (EM-6b). NFKC makes a
    fullwidth letter a plain one. A format or control character and a blank mark go away.
    The case and the spaces do not count. It never goes to a store or a screen.
    """
    plain = "".join(c for c in unicodedata.normalize("NFKC", name)
                    if unicodedata.category(c) not in ("Cf", "Cc") or c.isspace())
    return " ".join(_BLANK_MARKS.sub("", plain).split()).casefold()


def is_system_label(name: str, organization_id: str | None) -> bool:
    """True when *name* reads as the word of the system type "Epic" in this
    org, and not as its stored name: "Milestone" while the flag is on. The
    filter by type name and the check of a new type name both ask it (EM-6),
    and :func:`as_read` compares, so a look-alike name counts too (EM-6b)."""
    word = type_label(_SYSTEM_EPIC, organization_id)
    return word != EPIC_TYPE_NAME and as_read(name) == as_read(word)


def takes_system_type(name: str, organization_id: str | None) -> bool:
    """True when a type *name* of an import or a template means the system type
    (EM-6b): its word, or its stored name, in a form that an eye reads the
    same. False while the flag is off. A type that the space holds under the
    name itself comes first, so ask it only for a name that the space lacks."""
    return type_label(_SYSTEM_EPIC, organization_id) != EPIC_TYPE_NAME and (
        is_system_label(name, organization_id) or as_read(name) == as_read(EPIC_TYPE_NAME))


def epic_words(sentence: str, organization_id: str | None) -> str:
    """*sentence*, a fixed text that says "epic", in the word of
    :func:`type_label` (EM-6, rule 5). The flag off returns it as it is.

    Give it a text of the code only, never a text that a person wrote.
    ``agent_edge.tools.milestone_words`` is the pinned copy of the edge, which
    maps both forms.
    """
    word = type_label(_SYSTEM_EPIC, organization_id)
    if word == EPIC_TYPE_NAME:
        return sentence

    def said(match: re.Match[str]) -> str:
        article, noun, plural = match.groups()
        lead = f"{article[0]} " if article else ""
        return lead + (word if noun[0].isupper() else word.lower()) + plural

    return _EPIC_WORD.sub(said, sentence)


#: The 422 of the parent rule. ``agent_edge.tools.EPIC_PARENT_DETAIL`` is the
#: edge's pinned copy.
EPIC_PARENT_DETAIL = "An Epic cannot have a parent task; it is the top level."


async def assert_epic_has_no_parent(
    db: Any, type_id: str | None, parent_task_id: str | None,
) -> None:
    """§3.4's one structural rule: an Epic-typed task cannot have a parent.

    This is what makes Epic the root level without a ``level`` column. Which
    types carry the rule is :func:`is_epic_type`'s answer, in one place.
    """
    if parent_task_id is None or type_id is None:
        return
    row = await load_row(db, "pm_task_types", str(type_id))
    if row is None:
        return
    if is_epic_type(row):
        raise HTTPException(
            status_code=422,
            detail=epic_words(
                EPIC_PARENT_DETAIL, getattr(row, "organization_id", None)),
        )


# ── WS-39 WM-5 — the Goal type and the Goal of an epic (migration 516) ──────
#
# Spec: ``project_management_app.md`` §13.6a row WM-5, D204.4, D199.6. A Goal
# is a task whose type carries ``is_goal``. An epic points at its Goal with
# ``pm_tasks.goal_task_id``. The link works across projects, because
# ``parent_task_id`` stays the tree inside one project. One column gives one
# Goal for each epic, so a second link replaces the first.

#: The detail of the 422 when a write sends a Goal field while
#: ``PROJECTS_GOALS_ORGS`` does not hold the org.
GOALS_OFF = "goals_off"


def goals_allowed(organization_id: str | None) -> bool:
    """True when ``PROJECTS_GOALS_ORGS`` holds the org, or holds ``*``.

    Default OFF. The org comes from the session, never from request input
    (R5). It reads ``get_settings()`` on each call, so a flag reload needs no
    restart (``docs/flag_reload.md``). THE one reader of the flag.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "projects_goals_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def require_goals(organization_id: str | None) -> None:
    """422 :data:`GOALS_OFF` while the flag does not hold the org."""
    if not goals_allowed(organization_id):
        raise HTTPException(status_code=422, detail=GOALS_OFF)


def is_goal_type(row: Any) -> bool:
    """Does this ``pm_task_types`` row make a task a Goal? The one reader of
    ``is_goal``. A Goal has no seed name, so the flag is the only arm."""
    return bool(getattr(row, "is_goal", False))


async def assert_goal_link(
    db: Any, vis: Any, type_id: str | None, goal_task_id: str | None,
) -> None:
    """The rules of ``goal_task_id`` on a task write. ``None`` clears the link.

    1. Only an epic carries a Goal (:func:`is_epic_type` on *type_id*, the
       type the task has after the write).
    2. The Goal is a task that the writer can see. The visibility seam loads
       it, with the tenant clause and RLS, so a task of another organization
       is a 404, the same answer as a task that does not exist (R5).
    3. The Goal's type is a Goal type (:func:`is_goal_type`).

    A PATCH that changes the type of a task that keeps its Goal does not
    call it. :func:`goal_link_lost` decides that case, and a type that is not
    an epic clears the link.

    The caller checks the flag first (:func:`require_goals`). An epic still
    has no parent (:func:`assert_epic_has_no_parent`), and nothing here
    changes that.
    """
    if goal_task_id is None:
        return
    type_row = await load_row(db, "pm_task_types", str(type_id)) if type_id else None
    if type_row is None or not is_epic_type(type_row):
        raise HTTPException(
            status_code=422,
            detail=epic_words("Only an Epic can have a Goal.", vis.organization_id),
        )
    goal = await load_visible_task(db, vis, str(goal_task_id))
    goal_type = (
        await load_row(db, "pm_task_types", str(goal.type_id))
        if getattr(goal, "type_id", None) else None
    )
    if goal_type is None or not is_goal_type(goal_type):
        raise HTTPException(
            status_code=422, detail="The task you linked is not a Goal.",
        )


async def goal_link_lost(db: Any, task: Any, type_id_after: str | None) -> bool:
    """WM-5. True when *task* carries a Goal and *type_id_after* is not an
    epic type. A move to another root remaps the type by name, and a PATCH
    can set a new type. Then the caller clears ``goal_task_id`` in the same
    write, because only an epic carries a Goal. No flag check: a clear only
    removes a link, and a stale link would block each later type change.
    """
    if not getattr(task, "goal_task_id", None):
        return False
    row = (
        await load_row(db, "pm_task_types", str(type_id_after))
        if type_id_after else None
    )
    return row is None or not is_epic_type(row)


async def drop_lost_goal(
    db: Any, task: Any, values: dict[str, Any], dropped: dict[str, Any],
) -> None:
    """WM-5. A move to another root calls it after the type remap. When
    :func:`goal_link_lost` says so, it sets ``goal_task_id`` to NULL in
    *values* and records the old Goal in *dropped*, so the timeline keeps it.
    An epic that stays an epic keeps its Goal, because the link works across
    projects. A Goal that epics point at must land as a Goal type, or the
    move gets 409 (:func:`assert_goal_keeps_type`), the rule of a PATCH.
    ``tasks._cross_root_values`` and ``move.move_tasks`` both call it, so the
    two move paths cannot disagree."""
    if "type_id" in values:
        await assert_goal_keeps_type(
            db, getattr(task, "organization_id", None), task, values["type_id"],
        )
    if await goal_link_lost(db, task, values.get("type_id")):
        values["goal_task_id"] = None
        dropped["goal_task_id"] = str(task.goal_task_id)


#: WM-5. The epics that point at one Goal, in this tenant. An archived epic
#: and an epic that the writer cannot see count too, because each keeps the
#: link.
_GOAL_LINKS_SQL = """
SELECT count(*) AS n
  FROM pm_tasks
 WHERE goal_task_id = CAST(:goal AS uuid)
   AND organization_id = CAST(:org AS uuid)
"""

#: WM-5. The epics that point at a Goal task of one type, in this tenant.
_TYPE_GOAL_LINKS_SQL = """
SELECT count(*) AS n
  FROM pm_tasks e
  JOIN pm_tasks g ON g.id = e.goal_task_id
 WHERE g.type_id = CAST(:type_id AS uuid)
   AND g.organization_id = CAST(:org AS uuid)
   AND e.organization_id = CAST(:org AS uuid)
"""


async def _refuse_goal_links(
    db: Any, sql: str, params: dict[str, Any], organization_id: str | None,
) -> None:
    """409 when *sql* counts one or more linked epics. No org, no rows."""
    if not organization_id:
        return
    row = (await db.execute(
        text(sql), {**params, "org": str(organization_id)},
    )).fetchone()
    count = int(getattr(row, "n", 0) or 0) if row is not None else 0
    if count:
        noun = "epic links" if count == 1 else "epics link"
        raise HTTPException(
            status_code=409,
            detail=epic_words(
                f"{count} {noun} to this Goal, so unlink them first.", organization_id),
        )


async def assert_goal_has_no_links(
    db: Any, organization_id: str | None, goal_task_id: str,
) -> None:
    """WM-5. 409 when an epic points at the task *goal_task_id*. A retype of
    a Goal to a type that is not a Goal type calls it, so no epic keeps a
    link to a task that is not a Goal."""
    await _refuse_goal_links(
        db, _GOAL_LINKS_SQL, {"goal": str(goal_task_id)}, organization_id,
    )


async def assert_goal_type_has_no_links(
    db: Any, organization_id: str | None, type_id: str,
) -> None:
    """WM-5. 409 when an epic points at a task of the type *type_id*. A type
    write that sets ``is_goal`` false calls it, and so does the delete of a
    Goal type, because the delete leaves each of its tasks with no type."""
    await _refuse_goal_links(
        db, _TYPE_GOAL_LINKS_SQL, {"type_id": str(type_id)}, organization_id,
    )


async def assert_goal_keeps_type(
    db: Any, organization_id: str | None, task: Any, type_id_after: str | None,
) -> None:
    """WM-5. 409 when *task* is a Goal that epics point at, and its type
    after the write, *type_id_after*, is not a Goal type. So no epic keeps a
    link to a task that is not a Goal.

    A PATCH that sets a new type calls it (``tasks._check_goal_patch``). A
    move to another root calls it through :func:`drop_lost_goal`, because the
    move remaps the type by name and can land it as no type. A task with no
    type before the write is no Goal, so it reads nothing.
    """
    type_before = getattr(task, "type_id", None)
    if not type_before or str(type_id_after or "") == str(type_before):
        return
    old = await load_row(db, "pm_task_types", str(type_before))
    if not is_goal_type(old):
        return
    new = (
        await load_row(db, "pm_task_types", str(type_id_after))
        if type_id_after else None
    )
    if not is_goal_type(new):
        await assert_goal_has_no_links(db, organization_id, str(task.id))


#: WM-5. The links of the tasks of one type, cleared when the type stops
#: being an epic type. Only a row that holds a link changes.
_CLEAR_TYPE_GOALS_SQL = """
UPDATE pm_tasks
   SET goal_task_id = NULL
 WHERE type_id = CAST(:type_id AS uuid)
   AND organization_id = CAST(:org AS uuid)
   AND goal_task_id IS NOT NULL
"""


async def clear_goals_of_type(
    db: Any, organization_id: str | None, type_id: str,
) -> None:
    """WM-5. Only an epic carries a Goal. A type that stops being an epic
    type (``is_epic`` false on a PATCH, or the delete of the type) clears the
    Goal of each of its tasks in the same transaction. No flag check: a clear
    only removes a link, as :func:`goal_link_lost` says. No org, no rows."""
    if not organization_id:
        return
    await db.execute(
        text(_CLEAR_TYPE_GOALS_SQL),
        {"type_id": str(type_id), "org": str(organization_id)},
    )

#: SP-8a (``project_management_app.md`` §13.3). The 422 of an epic contract
#: on a task that is not an epic. It says what happened and the next step.
#: ``agent_edge.tools.NOT_EPIC_DETAIL`` is the edge's pinned copy.
NOT_EPIC_DETAIL = (
    "This task is not an epic, so it takes no epic contract. Nothing changed. "
    "Make it an epic first: set its type to Epic, then save the contract."
)


async def task_is_epic(db: Any, type_id: Any) -> bool:
    """Does a task of type *type_id* carry an epic contract (SP-8a)?

    The same predicate as the Epic-root rule (:func:`is_epic_type`), so the
    two rules never disagree about a type. No type is not an epic.
    """
    if not type_id:
        return False
    row = await load_row(db, "pm_task_types", str(type_id))
    return row is not None and is_epic_type(row)


async def assert_task_is_epic(
    db: Any, type_id: Any, organization_id: str | None = None,
) -> None:
    """Refuse an epic contract on a task that is not an epic, with 422.

    The twin of :func:`assert_epic_has_no_parent`. A READ of a task that is
    not an epic gives ``epic_contract: null`` and never this refusal. A task
    whose type stops being an epic keeps its row, and the reads ignore it.
    *organization_id* is the bound tenant, for the word (:func:`epic_words`).
    """
    if not await task_is_epic(db, type_id):
        raise HTTPException(
            status_code=422, detail=epic_words(NOT_EPIC_DETAIL, organization_id))


async def next_task_number(db: Any, root_id: str) -> int:
    """Allocate the next human-readable number for a root project.

    One statement, so two concurrent creates cannot be handed the same number:
    the ``ON CONFLICT DO UPDATE`` re-reads and increments the committed row
    under the same lock that would have rejected the insert. That statement is
    :func:`reserve_task_numbers`: one allocator owns the counter.
    """
    return await reserve_task_numbers(db, root_id, 1)


async def reserve_task_numbers(db: Any, root_id: str, count: int) -> int:
    """:func:`next_task_number` for ``count`` tasks at once. Returns the FIRST
    number of the block; the caller hands out ``first … first + count - 1``.

    The same one statement, so a reservation and a single create can never be
    given one number. The file importer (WS-41) calls it in a short
    transaction of its own before each batch, so the counter row's lock is
    not held for the whole batch while members create tasks in the space.
    """
    if count < 1:
        raise ValueError("reserve at least one number")
    row = (await db.execute(
        text(
            "INSERT INTO pm_task_counters (project_id, last_value) "
            "VALUES (CAST(:root AS uuid), :n) "
            "ON CONFLICT (project_id) DO UPDATE "
            "SET last_value = pm_task_counters.last_value + :n "
            "RETURNING last_value"
        ),
        {"root": root_id, "n": count},
    )).fetchone()
    return int(getattr(row, "last_value", count) or count) - count + 1


# ── Statuses ────────────────────────────────────────────────────────────────

async def load_default_status(
    db: Any, root_id: str, category: str | None = None,
) -> Any:
    """The status a task lands in: the first OPEN lane in stage order.

    ⚠️ **There is no "default status" setting any more** (owner directive
    2026-09-06). ``is_default`` used to be consulted first and the position was
    only its fallback. Two answers to one question is one too many, and the
    flag was the answer nobody could see — a column on a row, set from a button
    that looked like a label.

    It was also the answer that was wrong in practice. Measured on the dev
    database 2026-09-03 and recorded in ``admin._clear_other_defaults``: five
    roots, and all five carried their only default on ``backlog``. Three of the
    four category columns therefore had no flagged answer at all and fell
    through to the position anyway. The fallback was doing the work.

    So the lane order IS the rule: stage, then position, then name
    (:func:`status_order_sql`, task 1792). Position is a thing people already
    see and already drag, and it orders lanes inside a stage. The column stays on the table under R6 and goes in a later
    release; nothing reads it for a status any more. Task TYPES keep their own
    ``is_default`` — a type list has no order to read the answer out of.

    ``category`` narrows the question from "where does a new task start" to
    "which lane of this STAGE", which is what a caller moving a task ACROSS
    stages is asking. Without the argument a caller writes the SQL again, and
    the copy that already existed got it wrong.

    ⚠️ **Triage is excluded when no category is named**, and that guard is new.
    A triage lane used to be kept out of this answer by never carrying the flag
    (``intake.load_triage_status`` says so), so removing the flag removed the
    guard with it. A triage lane is the intake holding pen: a normally created
    task must never land there, whatever position it happens to sit at.
    """
    clauses = ["project_id = CAST(:root AS uuid)"]
    params: dict[str, Any] = {"root": root_id}
    if category is not None:
        clauses.append("category = :category")
        params["category"] = category
    else:
        # Task 1792. A new task never starts in a closed lane. Stage rank
        # orders the rest, so a Done row at position 1 cannot win.
        closed = ", ".join(f"'{c}'" for c in sorted(CLOSING_CATEGORIES))
        clauses.append(f"category <> :triage AND category NOT IN ({closed})")
        params["triage"] = TRIAGE_CATEGORY
    row = (await db.execute(
        text(
            "SELECT * FROM pm_task_statuses WHERE "
            + " AND ".join(clauses)
            + f" ORDER BY {status_order_sql()} LIMIT 1"
        ),
        params,
    )).fetchone()
    if row is not None:
        return row
    if category is None:
        raise HTTPException(
            status_code=422,
            detail=(
                "This project has no open status for a new task. Add a "
                "Backlog, To do or In progress status first."
            ),
        )
    raise HTTPException(
        status_code=422,
        detail=(
            f"This project has no {category.replace('_', ' ')} status; "
            "add one first."
        ),
    )


async def parent_lane_status(db: Any, parent: Any, status_home: str) -> Any:
    """The status a new child of ``parent`` lands in (D-PM-38, D79).

    ONE rule for every door that creates a step: the Projects panel and board
    (``POST /tasks``), both chat tools, and My Tasks (``personal.step_status``).
    A step of work that is in progress is in progress too, so the child takes
    the parent's lane when ALL of these are true:

    * the lane is open, so not ``done`` and not ``cancelled``;
    * the lane is not triage, the intake holding pen;
    * the lane is in the child's own status set, ``status_home``. A parent in a
      subproject with its own set, or in another project, has a lane the child
      cannot hold. The SQL checks the owner, so that lane is never returned.

    Otherwise the answer is :func:`load_default_status`, the one resolver.
    A caller that states a ``status_id`` does not come here: an explicit
    status always wins.

    Before this seam the rule lived in ``personal.step_status`` only. A step
    added from the Projects panel or the chat took the FIRST lane, so a step
    under an "In review" parent sat in "Backlog" (S4 build record §11.40).
    """
    sid = getattr(parent, "status_id", None)
    lane = (await db.execute(
        text(
            "SELECT * FROM pm_task_statuses "
            "WHERE id = CAST(:sid AS uuid) AND project_id = CAST(:home AS uuid)"
        ),
        {"sid": str(sid), "home": str(status_home)},
    )).fetchone() if sid else None
    category = getattr(lane, "category", None) if lane is not None else None
    if lane is not None and category not in CLOSING_CATEGORIES \
            and category != TRIAGE_CATEGORY:
        return lane
    return await load_default_status(db, status_home)


#: What a member reads when a write would leave a status set with no Done
#: status (D79). One sentence for every door, so the settings screen, the
#: status-set switch and a tree move all say the same thing.
LAST_DONE_REFUSAL = (
    "Every status set keeps at least one Done status, because Mark done needs "
    "one to move a task into. Add another Done status first."
)


async def require_done_status(db: Any, owner_id: str) -> None:
    """Refuse (409) when the set ``owner_id`` owns holds no Done status (D79).

    For a write that makes a node OWN a set: the status-set switch and a
    promotion to a space. The check runs AFTER the write, inside the same
    transaction, so a refusal rolls the write back. It asks the question Mark
    done asks, through :func:`load_default_status`, so the guard and
    completion cannot disagree about what counts as a Done status.

    A delete and a category change are refused BEFORE the write instead
    (``admin.py``), because there the refusal can name the status.
    """
    try:
        await load_default_status(db, owner_id, COMPLETED_CATEGORY)
    except HTTPException:
        raise HTTPException(status_code=409, detail=LAST_DONE_REFUSAL) from None


async def require_status_in_project(db: Any, root_id: str, status_id: str) -> Any:
    """A status, checked to belong to this project's tree.

    Without the project check a caller could move a task into another
    department's status — which would then render under a lane that project's
    board does not have, and would make the status undeletable there for a
    reason nobody could see.
    """
    row = (await db.execute(
        text(
            "SELECT * FROM pm_task_statuses "
            "WHERE id = CAST(:status_id AS uuid) AND project_id = CAST(:root AS uuid)"
        ),
        {"status_id": status_id, "root": root_id},
    )).fetchone()
    if row is None:
        raise HTTPException(
            status_code=422, detail="That status does not belong to this project.",
        )
    return row


def parse_completed_at(raw: str | None) -> datetime | None:
    """A ``completed_at`` the client sent → an aware datetime, or 422.

    A bad stamp is refused whatever the status does, so a typo never hides
    behind a write that happens not to close the task.
    """
    if raw is None:
        return None
    try:
        parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="The done date is not a valid date and time. "
                   "Send it as an ISO 8601 stamp, or leave it out.",
        ) from None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _checked_completed_at(task: Any, when: datetime) -> datetime:
    """Refuse a done date in the future or before the task existed."""
    if when > now():
        raise HTTPException(
            status_code=422,
            detail="The done date is in the future. Leave it out to use the "
                   "current time, or send a date that has passed.",
        )
    created = getattr(task, "created_at", None)
    if isinstance(created, datetime):
        created = created if created.tzinfo else created.replace(tzinfo=UTC)
        if when < created:
            raise HTTPException(
                status_code=422,
                detail="The done date is before the task was created. Leave "
                       "it out to use the current time, or send a later date.",
            )
    return when


async def apply_status_transition(
    db: Any, task: Any, new_status_id: str, *, created_by: str,
    automation: bool = False, completed_at: datetime | None = None,
    closer: Any | None = None,
) -> dict[str, Any]:
    """Move a task to a new status. **Three effects, one helper.**

    1. the new ``status_id``;
    2. ``completed_at`` — stamped when the task crosses INTO a closing category,
       cleared when it crosses back out. Cleared, not left: a reopened task that
       keeps its completion stamp is done according to every report and open
       according to the board;
    3. a ``status_change`` activity naming both ends.

    Every mutator that can move a status calls this — the PATCH route today, the
    sync and the automation action later — because a write that sets only the
    column looks right in the UI and silently empties the timeline.

    ``completed_at`` (UNDO-1 round 2) is honoured ONLY on the crossing INTO a
    closing category: Undo of a Reopen passes the date the task held. It may
    not be in the future or before ``task.created_at`` (422). Every other
    caller leaves it ``None`` and gets the stamp ``now()``.

    ``closer`` (H-409 item 1, task 748) is the caller of a member door, the
    PATCH today. On the crossing INTO a closing category it ends each open
    agent run of the task in this transaction
    (``agent_runs.end_runs_of_closed_task``), and the result carries
    ``runs_cleared``. A caller that passes no closer ends no run: the sweep
    closes such a run after its lease (spec §12.6). Fix round 1: on the
    crossing OUT of a closing category (an Undo, a reopen) on a task that
    is not archived, the same caller puts back the run that the close
    ended, inside the undo window
    (``agent_runs.reopen_run_of_reopened_task``).
    """
    old_status = await require_row(
        db, "pm_task_statuses", str(task.status_id), "Status",
    )
    # ⚠️ The owner of the task's OWN project, not its root. Until 2026-09-06 the
    # two were the same node; a subproject that overrides its statuses makes
    # them different, and reading the root here would refuse every lane the
    # subproject actually has.
    new_status = await require_status_in_project(
        db, await status_owner_id(db, str(task.project_id)), str(new_status_id),
    )

    values: dict[str, Any] = {"status_id": str(new_status.id)}
    was_closed = old_status.category in CLOSING_CATEGORIES
    is_closed = new_status.category in CLOSING_CATEGORIES
    if is_closed and not was_closed:
        values["completed_at"] = (
            _checked_completed_at(task, completed_at)
            if completed_at is not None else now()
        )
    elif was_closed and not is_closed:
        values["completed_at"] = None

    row = await update_row(db, "pm_tasks", str(task.id), values)
    # WS-MCP SW-18a. Any status move through THIS seam ends a wait for
    # review: a person who moves the task by hand decides, through every door
    # that calls it (the PATCH, Mark done, the bulk edit, a workflow). A
    # direct write of `status_id` (a remap, a move across status sets, the
    # delete of a status) ends only a wait that it leaves out of the review
    # lane (`agent_review.end_waits_out_of_lane`, SW-18e). The redirect of an agent's done
    # starts a new wait AFTER this (`agent_review.record_request`). The test
    # reads the row that the UPDATE returned, so a caller's partial row
    # cannot hide a wait.
    if getattr(row, "agent_review_requested_at", None) is not None:
        row = await update_row(db, "pm_tasks", str(task.id), {
            "agent_reviewer": None, "agent_review_requested_at": None,
        })
        # SW-18d (task 5833). The wait ended, so its bell closes in this
        # transaction, for every recipient. One SELECT, only when a wait
        # ends. Imported here: `agent_review` imports this module. The list
        # of recipients is dropped, so no caller changes: My Day reads the
        # unread rows, so the card goes at its next read.
        from gateway.routes.projects.agent_review import close_review_bells

        await close_review_bells(db, str(task.id))
    await record_activity(
        db,
        activity_type="status_change",
        created_by=created_by,
        task_id=str(task.id),
        body=f"{old_status.name} → {new_status.name}",
        meta={
            "from": old_status.name,
            "to": new_status.name,
            "from_category": old_status.category,
            "to_category": new_status.category,
        },
        automation=automation,
    )

    # WS-27o — a task crossing INTO a closing category is what advances a
    # recurring series. Done here rather than in each caller because this is the
    # one place that knows the crossing happened: the board, My work, an
    # automation and a bulk edit all arrive through this helper, and a second
    # call site would be a fifth way to finish a task that forgets to recur.
    #
    # Imported inside the function so `core` — the leaf every feature module
    # imports — gains no dependency on one of them.
    successor: str | None = None
    if is_closed and not was_closed:
        from gateway.routes.projects.recurrence import spawn_successor

        successor = await spawn_successor(db, row, actor_id=created_by)

    runs_cleared = (
        await _runs_follow_the_task(db, row, old_status, new_status, closer)
        if closer is not None and was_closed != is_closed else []
    )

    return {
        "row": row, "from": old_status, "to": new_status,
        "recurred_to": successor, "runs_cleared": runs_cleared,
    }


# ── The lane of a stage (task 3648) ─────────────────────────────────────────

#: The owner's four stages, as the categories a lane holds. ``lane_for_stage``
#: picks ONE lane of the project for a stage, by the category first and then
#: by the NAME of the lane. A board may hold several lanes in one category
#: (task 3648): "To do" and "Ready" are both ``todo``. This is the one helper
#: for it. ``claim_task`` picks the started lane by position with
#: :func:`load_default_status`, and the release of an agent run picks the
#: others here.
LANE_STAGE_TODO = "todo"
LANE_STAGE_REVIEW = "review"

#: A ``todo`` lane named "To do", "Todo", "To-do", "Ready" or "Next".
_TODO_LANE_NAME = re.compile(r"^\s*(?:to[\s_-]?do|ready|next)(?:\W|$)", re.IGNORECASE)
#: An in-progress lane named "Review", "In review" or "Code review". The
#: board has no review CATEGORY, so a review lane is a started lane by name.
_REVIEW_LANE_NAME = re.compile(r"\breview", re.IGNORECASE)


def pick_lane(lanes: Sequence[Any], stage: str) -> Any | None:
    """The lane of *stage* among *lanes*, or ``None``. Pure.

    *lanes* are rows of ``pm_task_statuses`` of ONE board, in lane order
    (:func:`status_order_sql`). For ``todo``: a ``todo`` lane named like "To
    do", "Ready" or "Next", else the first ``todo`` lane. A board with no
    ``todo`` lane gives ``None``: the caller keeps the task where it is, and
    never falls back to backlog. For ``review``: an in-progress lane named
    like "Review", else ``None`` (a board with no review lane has none)."""
    if stage == LANE_STAGE_TODO:
        pool = [lane for lane in lanes if lane.category == "todo"]
        named = [lane for lane in pool if _TODO_LANE_NAME.match(str(lane.name or ""))]
        return (named or pool or [None])[0]
    if stage == LANE_STAGE_REVIEW:
        for lane in lanes:
            if lane.category == STARTED_CATEGORY and _REVIEW_LANE_NAME.search(
                str(lane.name or ""),
            ):
                return lane
        return None
    raise ValueError(f"unknown stage: {stage!r}")


async def board_lanes(db: Any, project_id: str) -> list[Any]:
    """The lanes of the board of *project_id* (the owner of its statuses), in
    lane order."""
    home = await status_owner_id(db, str(project_id))
    return list((await db.execute(
        text(
            "SELECT * FROM pm_task_statuses WHERE project_id = CAST(:root AS uuid)"
            f" ORDER BY {status_order_sql()}"
        ),
        {"root": home},
    )).fetchall())


async def lane_for_stage(db: Any, project_id: str, stage: str) -> Any | None:
    """The lane of *stage* on the board of *project_id*, or ``None``."""
    return pick_lane(await board_lanes(db, project_id), stage)


def lane_like(lanes: Sequence[Any], name: str | None, category: str | None) -> Any | None:
    """The lane that a task LEFT, found again: the lane of that name in that
    category, else :func:`pick_lane` for a ``todo`` category, else the first
    lane of the category. ``None`` when the category holds no lane or is
    unknown. Never a closing or triage lane."""
    if not category or category in CLOSING_CATEGORIES or category == TRIAGE_CATEGORY:
        return None
    pool = [lane for lane in lanes if lane.category == category]
    wanted = str(name or "").strip().lower()
    for lane in pool:
        if wanted and str(lane.name or "").strip().lower() == wanted:
            return lane
    if category == "todo":
        return pick_lane(lanes, LANE_STAGE_TODO)
    return pool[0] if pool else None


async def _runs_follow_the_task(
    db: Any, row: Any, old_status: Any, new_status: Any, closer: Any,
) -> list[str]:
    """H-409 item 1 and fix round 1 (task 748). The agent run follows a
    member door's crossing, in the caller's transaction. INTO a closing
    category: the task's open run ends (``end_runs_of_closed_task``). OUT of
    one: the run that the close ended comes back inside the undo window
    (``reopen_run_of_reopened_task``). Imported here for the reason of
    ``spawn_successor`` above. It returns the members whose question bells
    moved, so the caller moves their My Day after its commit."""
    from gateway.routes.projects.agent_runs import (
        end_runs_of_closed_task,
        reopen_run_of_reopened_task,
    )

    if new_status.category in CLOSING_CATEGORIES:
        return await end_runs_of_closed_task(
            db, str(row.id), str(new_status.category), closer,
            status_id=str(new_status.id),
        )
    # Fix round 2: the marker decides. A task that stays archived is not
    # open, so a matching close waits for its unarchive.
    return await reopen_run_of_reopened_task(
        db, str(row.id), status_id=str(old_status.id),
        task_open=getattr(row, "archived_at", None) is None,
        closer=closer,  # task 5019: an agent closer of a dead connection is 401
    )


# ── The task row lock of a claim (WS-55 EA-6b) ──────────────────────────────

#: The row lock of ``tasks.claim_task``, and of nothing else. ⚠️ **Do not call
#: it from a member path.** Fix round 2 locked `set_assignees`, `move_task_in`
#: and the bulk edit with it too, and each of those locks moved a deadlock to
#: another member writer (the merge, the bulk move). The member writers of
#: assignee rows take the row and the key in different orders today. That is
#: an open follow-up of its own (`external_agent_access.md` §17).
#:
#: The claim takes this lock AFTER its assignee key and before its watcher
#: key, in the order of `set_assignees` (fix round 3, option A). So the claim adds no lock
#: order that a member path does not already have.
#:
#: NO KEY, as `admin._LOCK_STATUS_SET_SQL` explains: it does not conflict with
#: the FOR KEY SHARE of a foreign key check, and it still queues a second
#: claim. Fence: `tests/unit/test_mcp_edge_claim.py`, `TestTheClaimRace`.
_LOCK_TASK_SQL = (
    "SELECT * FROM pm_tasks WHERE id = CAST(:tid AS uuid) FOR NO KEY UPDATE"
)


async def lock_task(db: Any, task_id: str) -> Any:
    """Lock one task row until the transaction ends, and return the row as
    the lock read it. Task 3648: ``agent_runs._settle_task_lane`` is a fifth
    caller, in the release of a run (a member's "Close the run" too), after
    the run lock. Four more callers, each after its own visibility load, so
    the lock reads by id only: ``claim_task``; ``tasks.agent_delete_task``
    (WS-55 EA-6h, so the version and title checks hold until the delete);
    ``activities._load_agent_comment`` (WS-55 MCP-G9 fix round 3, so no new
    comment on the task commits during the last-word check); and
    ``epic_contract.put_epic_contract`` (SP-8a, so the version check and the
    save hold together). 404 when a delete crossed that load."""
    row = (await db.execute(text(_LOCK_TASK_SQL), {"tid": str(task_id)})).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return row


# ── The satellite bump (WS-27ae / P-27) ─────────────────────────────────────

async def touch_task(db: Any, *task_ids: Any) -> None:
    """Bump ``pm_tasks.updated_at`` for tasks whose SATELLITE rows changed.

    P-27's prerequisite, and the reason the delta feed is not a lie: a task's
    assignees, links, comments and attachments live in their own tables, so a
    feed ordered by ``pm_tasks.updated_at`` misses every edit a user plainly
    considers "the task changed". Plane hit this and bumps the parent from its
    activity task; we bump from the same spine (:func:`record_activity`) plus
    the handful of satellite writes that legitimately record no activity.

    Bounded and idempotent: ids are de-duplicated, blanks dropped, and an empty
    call issues no statement at all — so a caller does not have to guard it.

    ⚠️ ``now()`` is TRANSACTION start time, which is exactly what is wanted: a
    satellite write and this bump land on the same instant inside one request,
    so a client cannot receive the parent row stamped before the child change
    that caused it.

    A row that this transaction already stamped is skipped (LOG-4, task 7216). It
    holds ``now()``, so a second write changes nothing. In a bulk edit of 500
    tasks, those writes took a fifth of the request.
    """
    ids = sorted({str(t) for t in task_ids if t})
    if not ids:
        return
    await db.execute(
        text(
            "UPDATE pm_tasks SET updated_at = now() "
            "WHERE id = ANY(CAST(:touch_ids AS uuid[])) "
            "AND updated_at IS DISTINCT FROM now()"
        ),
        {"touch_ids": ids},
    )


async def lift_subtasks_to_grandparent(db: Any, task_id: str) -> list[str]:
    """Before ``task_id`` is deleted, give its subtasks to ITS parent (B10).

    Returns the ids that moved. The caller bumps them with :func:`touch_task`,
    because ``parent_task_id`` changes and ``updated_at`` does not.
    (Since WS-55 MCP-G7 the UPDATE stamps ``updated_at`` itself, so the
    trigger of migration 304 moves ``fields_at``. The caller's bump stays,
    and it is a no-op at the same ``now()``.)

    ⚠️ **Why this exists.** The FK is ``ON DELETE SET NULL``, so until
    2026-09-26 deleting a subtask that had subtasks of its own made them
    TOP-LEVEL tasks, while the dialog said "moved up a level". Moving up one
    level means to the grandparent. For a top-level task the grandparent is
    NULL, so the old result stays the right one there. D-PM-38.

    ⚠️ **The grandparent is READ HERE, from the database, never from a row the
    caller loaded.** A bulk delete takes a whole selection in one transaction.
    If it deletes the grandparent first, the FK has already set this task's
    parent to NULL. A row loaded before that delete would still name the
    deleted grandparent, and writing that id would violate the FK and roll
    back the whole selection. `bulk_edit` loads each row just before it acts,
    so it is safe today. This read keeps it safe for the next caller, whatever
    order it loads in. `merge._reparent_children` reads the same way.

    Moving UP cannot close a cycle, so `assert_no_task_cycle` has nothing to
    check here.
    """
    row = (await db.execute(
        text("SELECT parent_task_id FROM pm_tasks WHERE id = CAST(:tid AS uuid)"),
        {"tid": str(task_id)},
    )).fetchone()
    grandparent = getattr(row, "parent_task_id", None) if row is not None else None
    moved = (await db.execute(
        text(
            "UPDATE pm_tasks SET parent_task_id = CAST(:grandparent AS uuid) "
            # WS-55 MCP-G7: the stamp makes the trigger see the parent change,
            # so `fields_at` moves and an old token of a promoted task is 412.
            # Without it the caller's touch came second, saw no field change,
            # and the old token passed the `fields_at` arm.
            "    , updated_at = now() "
            "WHERE parent_task_id = CAST(:tid AS uuid) RETURNING id"
        ),
        {
            "tid": str(task_id),
            "grandparent": str(grandparent) if grandparent else None,
        },
    )).fetchall()
    return [str(r.id) for r in moved]


# ── The activity spine ──────────────────────────────────────────────────────

def activity_stamp(
    created_by: str, meta: dict[str, Any] | None, *, automation: bool = False,
) -> tuple[str, dict[str, Any] | None]:
    """The actor and the meta of one timeline row, as the row stores them.

    :func:`record_activity` and :func:`record_field_changes` (MCP-G28b) both
    call it, so the one row and the set of rows get the same stamp.
    """
    if automation:
        meta = {**(meta or {}), "automation": True}
    # D-PM-36 — through what the member acted, when a caller said so. The
    # caller's word wins if it set `meta.via` itself; the header fills the gap.
    via = ACTOR_VIA.get("")
    if via and not (meta or {}).get("via"):
        meta = {**(meta or {}), "via": via}
    # H-444 gap 5 (D-PM-9) — a write of a dispatched run is the agent's write,
    # for the member who assigned the task. Only a member's address moves: an
    # ``agent:`` or ``system:`` actor that a caller names stays as it is.
    if via.startswith(DISPATCH_VIA_PREFIX) and "@" in created_by:
        agent = via[len(DISPATCH_VIA_PREFIX):]
        if agent:
            meta = {**(meta or {}), "on_behalf_of": created_by}
            created_by = f"agent:{agent}"
    return created_by, meta


async def record_activity(
    db: Any,
    *,
    activity_type: str,
    created_by: str,
    task_id: str | None = None,
    project_id: str | None = None,
    body: str | None = None,
    meta: dict[str, Any] | None = None,
    automation: bool = False,
    parent_id: str | None = None,
    created_at: datetime | None = None,
) -> Any:
    """Write one timeline row.

    ``created_at`` is for the file importer only (D80, WS-41): a comment
    imported from another tool keeps the date it was written there. Every
    other caller omits it, and the column default stamps ``now()``.

    The migration's CHECK requires a target, and this refuses first so the
    failure names the caller's mistake instead of surfacing as an
    IntegrityError 500 from the driver.

    ``automation=True`` (WS-27z) stamps ``meta.automation``, the one flag the
    timeline renders automated entries distinctly by. A FLAG, not a new
    activity type or a fourth actor shape: the actor stays
    ``system:workflow:<id>`` inside the one vocabulary (D-PM-4), and the row
    stays whatever type the change earns — a status move by a sweep is still a
    ``status_change``. Human writes never pass it, so their meta is unchanged.
    """
    if task_id is None and project_id is None:
        raise HTTPException(
            status_code=422,
            detail="An activity must name a task or a project.",
        )
    if activity_type not in ACTIVITY_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown activity type '{activity_type}'.",
        )
    created_by, meta = activity_stamp(created_by, meta, automation=automation)
    # WS-27ae / P-27 — the satellite bump, at the ONE choke point rather than at
    # thirty call sites. An activity naming a task IS the statement "this task
    # changed", so anything that earns a timeline entry earns a bump: comments,
    # assignment, links, attachments, status moves, automation. The three
    # satellite writes that record no activity call `touch_task` themselves and
    # `test_projects_delta.py` fences the list.
    #
    # A project-level activity bumps nothing — there is no task to bump, and
    # `pm_projects.updated_at` is not what any feed reads.
    await touch_task(db, task_id)
    values: dict[str, Any] = {
        "type": activity_type,
        "task_id": task_id,
        "project_id": project_id,
        "body": body,
        "meta": meta,
        "created_by": created_by,
        # Migration 208. Whether this row MAY carry one is the caller's
        # business — `add_comment` is the only caller that passes it, and it
        # checks the parent first. This function stays the one writer.
        "parent_id": parent_id,
    }
    if created_at is not None:
        values["created_at"] = created_at
    return await insert_row(db, "pm_activities", values)


async def insert_assignees(
    db: Any, task_id: str, assignees: Any, *, by: str,
) -> None:
    """Add people to a task's assignee set. Idempotent per (task, assignee).

    The ONE insert into ``pm_task_assignees``: ``tasks.set_assignees`` and the
    file importer (WS-41) both call it. It writes the rows and nothing else.
    The notification, the watcher and the event are the caller's to decide,
    because an import of two thousand tasks must not ping anybody
    (``project_import.md`` §6.10).
    """
    for who in sorted({str(a).strip().lower() for a in assignees if str(a or "").strip()}):
        await db.execute(
            text(
                "INSERT INTO pm_task_assignees "
                "(task_id, assignee, assigned_by) "
                "VALUES (CAST(:tid AS uuid), :who, :by) "
                "ON CONFLICT (task_id, assignee) DO NOTHING"
            ),
            {"tid": task_id, "who": who, "by": by},
        )


def diff_changes(before: Any, after: Any, fields: tuple[str, ...]) -> list[dict]:
    """The ``field_change`` payload: what actually moved, old and new.

    Paca's shape, and the reason a change is revertible from the timeline
    without a second audit store. Fields whose value did not change are omitted
    — a diff that lists every column makes the one edit that mattered
    unfindable.
    """
    changes: list[dict] = []
    for name in fields:
        old, new = wire(getattr(before, name, None)), wire(getattr(after, name, None))
        if old != new:
            changes.append({"field": name, "old": old, "new": new})
    return changes


#: FK-valued fields a ``field_change`` may record, and where each one's human
#: label lives: field → (table, label column). WS-27w item 2 (P-5): a change
#: entry that stores only the UUID renders as a UUID the moment the row it
#: points at is renamed or deleted, so labels are resolved AT WRITE TIME and
#: stored beside the ids — history survives a lane rename without a join.
#: EM-6b: the label of a ``type_id`` is the word of :func:`type_label`, so a new
#: row holds what the person read at that time. An older row keeps its "Epic".
#:
#: ``status_id`` is here even though a status move is a TRANSITION with its own
#: activity type: a future call site that diffs it anyway must still resolve
#: labels rather than store bare ids.
FK_LABEL_FIELDS: dict[str, tuple[str, str]] = {
    "status_id": ("pm_task_statuses", "name"),
    "type_id": ("pm_task_types", "name"),
    "parent_task_id": ("pm_tasks", "title"),
    "project_id": ("pm_projects", "name"),
    "parent_project_id": ("pm_projects", "name"),
}

#: Fields whose consecutive same-actor edits COALESCE into the prior activity
#: row instead of appending (WS-27w item 3, P-5): an autosaving editor
#: otherwise writes dozens of rows for one editing session, and a timeline
#: that is 40 lines of "edited description" buries the one change that
#: mattered.
COALESCED_FIELDS: frozenset[str] = frozenset({"description"})


async def _label_of(db: Any, table: str, column: str, row_id: Any) -> Any:
    """One FK target's display label — ``None`` for a cleared or deleted end."""
    if row_id is None:
        return None
    row = await load_row(db, table, str(row_id))
    if row is not None and table == "pm_task_types":
        return type_label(row, str(getattr(row, "organization_id", None) or ""))
    return None if row is None else wire(getattr(row, column, None))


async def resolve_fk_labels(db: Any, changes: list[dict]) -> list[dict]:
    """Rewrite FK-valued diff entries to the five-key shape the timeline owes.

    ``{field, old, new}`` stays for plain values; an entry whose field is in
    :data:`FK_LABEL_FIELDS` becomes ``{field, old_id, new_id, old_label,
    new_label}`` with the labels read NOW, while the referenced rows still
    exist. Every ``field_change`` write goes through
    :func:`record_field_change` and therefore through here — the structural
    test in ``test_projects_hardening`` is what keeps that sentence true.
    """
    out: list[dict] = []
    for change in changes:
        source = FK_LABEL_FIELDS.get(str(change.get("field") or ""))
        if source is None:
            out.append(change)
            continue
        table, column = source
        old_id, new_id = change.get("old"), change.get("new")
        out.append({
            "field": change.get("field"),
            "old_id": old_id,
            "new_id": new_id,
            "old_label": await _label_of(db, table, column, old_id),
            "new_label": await _label_of(db, table, column, new_id),
        })
    return out


async def word_type_changes(
    db: Any, activities: list[dict], organization_id: str | None,
) -> None:
    """EM-6. The labels of a type change in *activities*, in the word of
    :func:`type_label`. It changes the answer, in place, and never the row.

    A row holds the word of its own time (EM-6b). So this read turns an older
    "Epic" into "Milestone" while the flag is on, and a "Milestone" back into
    "Epic" after the flag goes off, and nobody reads both words. The id decides
    and not the text, so a team's own type with either name keeps its name.
    """
    word = type_label(_SYSTEM_EPIC, organization_id)
    other = MILESTONE_LABEL if word == EPIC_TYPE_NAME else EPIC_TYPE_NAME
    ends = [
        (change, change[f"{end}_id"], f"{end}_label")
        for activity in activities
        for change in ((activity.get("meta") or {}).get("changes") or [])
        if isinstance(change, dict) and change.get("field") == "type_id"
        for end in ("old", "new")
        if change.get(f"{end}_id") and change.get(f"{end}_label") == other
    ]
    if not ends:
        return
    rows = (await db.execute(
        text("SELECT id FROM pm_task_types"
             " WHERE id = ANY(CAST(:ids AS uuid[])) AND is_system AND name = :name"),
        {"ids": sorted({str(type_id) for _, type_id, _ in ends}), "name": EPIC_TYPE_NAME},
    )).fetchall()
    system = {str(r.id) for r in rows}
    for change, type_id, key in ends:
        if str(type_id) in system:
            change[key] = word


async def _coalescible_prior(
    db: Any, *, created_by: str, changes: list[dict],
    task_id: str | None, project_id: str | None,
    automation: bool = False,
) -> Any | None:
    """The activity row this edit folds into, or ``None`` to append normally.

    Consecutive means exactly what WS-27w says: the IMMEDIATELY previous
    activity row for this task (or project) is the same actor editing the same
    lone field. Anything in between — a comment, an assignment, another
    field's change, somebody else's edit — breaks the run, because the
    timeline must still show that those happened in that order.

    A prior row whose meta carries anything beside ``changes`` (a revert's
    ``reverted_activity_id``) is a statement of its own and is never coalesced
    into or over. The one exception is WS-27z's ``automation`` flag, which
    rides beside ``changes`` on every automated write: an automation that
    rewrites a description every run must keep coalescing (the WS-27f rule),
    so an automation-flagged prior folds an automation-flagged edit — and only
    that. A human edit never folds into an automated row or vice versa, even
    under the same actor string, because the flag is part of what the row
    asserts.
    """
    if len(changes) != 1 or str(changes[0].get("field") or "") not in COALESCED_FIELDS:
        return None
    if task_id is not None:
        clause, target = "task_id = CAST(:target AS uuid)", task_id
    elif project_id is not None:
        clause, target = "project_id = CAST(:target AS uuid)", project_id
    else:
        return None
    row = (await db.execute(
        text(
            f"SELECT * FROM pm_activities WHERE {clause} "
            "AND deleted_at IS NULL "
            # `seq`, not `id`. Every row written in one transaction shares
            # `created_at` (now() is the TRANSACTION timestamp), and `id`
            # is a random UUID — so "the latest row" was a coin toss, and
            # half the time the intervening event that should BREAK the run
            # was the row that lost. Migration 213 carries the argument.
            "ORDER BY created_at DESC, seq DESC LIMIT 1"
        ),
        {"target": str(target)},
    )).fetchone()
    if row is None or not _folds_into(
        row, created_by=created_by, field=str(changes[0]["field"]), automation=automation,
    ):
        return None
    return row


def _folds_into(row: Any, *, created_by: str, field: str, automation: bool) -> bool:
    """True when a lone change of *field* by *created_by* folds into *row*,
    the newest activity row of its task (WS-27w item 3).

    The one rule of :func:`_coalescible_prior` and of the set form
    :func:`record_field_changes` (MCP-G28b). It reads no database.
    """
    if getattr(row, "type", None) != "field_change":
        return False
    prior_actor = str(getattr(row, "created_by", "") or "").strip().lower()
    if prior_actor != (created_by or "").strip().lower():
        return False
    meta = from_jsonb(getattr(row, "meta", None))
    if not isinstance(meta, dict) or set(meta) - {"automation"} != {"changes"}:
        return False
    if bool(meta.get("automation")) != automation:
        return False
    prior = [c for c in (meta.get("changes") or []) if isinstance(c, dict)]
    return len(prior) == 1 and str(prior[0].get("field") or "") == field


async def record_field_change(
    db: Any,
    *,
    created_by: str,
    changes: list[dict],
    task_id: str | None = None,
    project_id: str | None = None,
    extra_meta: dict[str, Any] | None = None,
    automation: bool = False,
) -> Any:
    """Write one ``field_change`` activity — THE one door (WS-27w items 2+3).

    Every caller that records a field change comes through here, and the
    structural test walks the package's ``record_activity`` call sites to
    refuse any that do not. That single-door shape is what the two rules hang
    off:

    1. **labels at write time** — :func:`resolve_fk_labels` runs on every
       write, so an FK-valued change can never reach the table as a bare pair
       of UUIDs;
    2. **description coalescing** — a same-actor consecutive edit of a
       :data:`COALESCED_FIELDS` field UPDATES the prior row (its span of
       ``old`` → latest ``new``, and its timestamp) instead of appending.

    ``extra_meta`` rides beside ``changes`` in the meta object; a write that
    carries any (a revert naming ``reverted_activity_id``) is always appended,
    never coalesced — it is an assertion about history, not an edit in a run.
    """
    resolved = await resolve_fk_labels(db, changes)
    # H-444 gap 5: a write of a dispatched run always appends. Folded into
    # the member's own prior row, it would lose `agent:<name>`.
    if extra_meta is None and not ACTOR_VIA.get("").startswith(DISPATCH_VIA_PREFIX):
        prior = await _coalescible_prior(
            db, created_by=created_by, changes=resolved,
            task_id=task_id, project_id=project_id, automation=automation,
        )
        if prior is not None:
            prior_meta = from_jsonb(getattr(prior, "meta", None)) or {}
            first = (prior_meta.get("changes") or [{}])[0]
            merged = {**resolved[0], "old": first.get("old")}
            coalesced: dict[str, Any] = {"changes": [merged]}
            if automation:
                # The flag survives the fold — a coalesced automated edit must
                # not quietly turn back into a human-looking row.
                coalesced["automation"] = True
            # WS-27ae — the coalescing arm returns without reaching
            # `record_activity`, so it carries its own satellite bump. Every
            # caller today has already written the task row itself, which makes
            # this belt-and-braces; it is here so the invariant "a field change
            # bumps the task" holds on the FUNCTION rather than on the habits of
            # its callers.
            await touch_task(db, task_id)
            # `created_at` is bumped too, not only `updated_at`: the coalesced
            # row now records the LATEST edit, the timeline orders on
            # `created_at`, and the row is already the task's newest — so the
            # bump keeps it truthful without reordering anything.
            return await update_row(db, "pm_activities", str(prior.id), {
                "meta": coalesced,
                "created_at": now(),
            })
    meta: dict[str, Any] = {"changes": resolved}
    if extra_meta:
        meta.update(extra_meta)
    return await record_activity(
        db, activity_type="field_change", created_by=created_by,
        task_id=task_id, project_id=project_id, meta=meta,
        automation=automation,
    )


#: MCP-G28b. The newest activity row of each task of a set, for the fold of
#: :func:`record_field_changes`. The order is the order of
#: :func:`_coalescible_prior`.
_NEWEST_ACTIVITY_SQL = (
    "SELECT DISTINCT ON (task_id) id, task_id, type, created_by, meta"
    "  FROM pm_activities"
    " WHERE task_id = ANY(CAST(:fold_ids AS uuid[])) AND deleted_at IS NULL"
    " ORDER BY task_id, created_at DESC, seq DESC"
)
_FOLD_SQL = (
    "UPDATE pm_activities a SET meta = v.meta, created_at = now(), updated_at = now()"
    "  FROM jsonb_to_recordset(CAST(:fold_rows AS jsonb)) AS v(id uuid, meta jsonb)"
    " WHERE a.id = v.id"
)
_APPEND_SQL = (
    "INSERT INTO pm_activities (type, task_id, meta, created_by)"
    " SELECT 'field_change', v.task_id, v.meta, :append_by"
    "   FROM jsonb_to_recordset(CAST(:append_rows AS jsonb)) AS v(task_id uuid, meta jsonb)"
)


async def record_field_changes(
    db: Any, *, created_by: str, items: list[tuple[str, list[dict]]],
) -> None:
    """The set form of :func:`record_field_change`, for many tasks of one
    actor in one transaction (MCP-G28b, task 2541).

    *items* holds ``(task_id, changes)``, and an empty ``changes`` writes
    nothing. The rules of the one door hold:

    * Labels. The set form takes plain fields only. A field of
      :data:`FK_LABEL_FIELDS` raises ``ValueError``, so it must go through
      :func:`record_field_change`, which reads its labels.
    * The fold. A lone change of a :data:`COALESCED_FIELDS` field folds into
      the newest row of its task by :func:`_folds_into`, and a write of a
      dispatched run never folds.
    * The stamp. Each row gets the stamp of :func:`activity_stamp`, and the
      set bumps each task once (:func:`touch_task`).

    The statements do not grow with the set: one read of the newest rows, one
    UPDATE of the folded rows and ONE ``INSERT`` of the appended rows.
    """
    work = [(str(task_id), list(changes)) for task_id, changes in items if changes]
    if not work:
        return
    for _, changes in work:
        for change in changes:
            if str(change.get("field") or "") in FK_LABEL_FIELDS:
                raise ValueError(
                    "record_field_changes takes plain fields only. A field with a"
                    " label goes through record_field_change.")
    folds: dict[str, Any] = {}
    lone = [
        task_id for task_id, changes in work
        if len(changes) == 1 and str(changes[0].get("field") or "") in COALESCED_FIELDS
    ]
    if lone and not ACTOR_VIA.get("").startswith(DISPATCH_VIA_PREFIX):
        newest = (await db.execute(
            text(_NEWEST_ACTIVITY_SQL), {"fold_ids": sorted(set(lone))},
        )).fetchall()
        lone_field = {task_id: str(changes[0]["field"]) for task_id, changes in work}
        folds = {
            str(row.task_id): row for row in newest
            if _folds_into(row, created_by=created_by,
                           field=lone_field[str(row.task_id)], automation=False)
        }
    folded: list[dict[str, Any]] = []
    appended: list[dict[str, Any]] = []
    stamped_by = created_by
    for task_id, changes in work:
        prior = folds.get(task_id)
        if prior is not None:
            first = ((from_jsonb(prior.meta) or {}).get("changes") or [{}])[0]
            folded.append({"id": str(prior.id),
                           "meta": {"changes": [{**changes[0], "old": first.get("old")}]}})
            continue
        stamped_by, meta = activity_stamp(created_by, {"changes": changes})
        appended.append({"task_id": task_id, "meta": meta})
    if folded:
        await db.execute(text(_FOLD_SQL), {"fold_rows": json.dumps(folded)})
    if appended:
        await db.execute(text(_APPEND_SQL), {
            "append_rows": json.dumps(appended), "append_by": stamped_by,
        })
    await touch_task(db, *(task_id for task_id, _ in work))


# ── Events (§6.3) ───────────────────────────────────────────────────────────

async def emit(event_type: str, payload: dict[str, Any]) -> None:
    """Publish one ``pm.*`` event on the platform's existing event seam.

    Deliberately the SAME path the ClickUp webhook already uses
    (``ingestion.event_hooks.emit_event`` → ``workflows.triggers.dispatch_event``),
    so binding this app to the automation engine is one seam rather than a new
    bus — WS-27f adds node types, not transport.

    Best-effort by construction: the import is inside the function so the
    gateway's import graph does not gain a dependency, and a failure is logged
    rather than raised. **A workflow that cannot run must never fail the write
    that triggered it** — the user's task edit already succeeded, and the
    alternative is a 500 on a successful mutation.
    """
    try:
        from ingestion.event_hooks import emit_event

        await emit_event("projects", event_type, payload)
    except Exception as exc:  # pragma: no cover — defensive, per the docstring
        # `event=` is structlog's own reserved key for the message; passing it
        # raises TypeError inside the logger and turns a swallowed bus failure
        # into the 500 this whole function exists to prevent.
        _log.warning("projects.event_emit_failed", topic=event_type, error=str(exc))


def validate_grant_subject(subject: str) -> str:
    """The grant subject vocabulary, and nothing else, as an HTTP 422.

    ``org`` | ``group:<slug>`` | an email address — exactly what
    ``tenancy_and_visibility.md`` §3.2 already shipped for rooms, and §3.2 is
    binding: a second vocabulary would mean two answers to "who can see this".

    The grammar lives in ``acb_auth.permissions.normalize_grant_subject``
    (pure, no FastAPI), moved there by WS-61 KB-1 as WS-14 C1's done-when 5
    asked. This wrapper only turns its ``ValueError`` into the 422 that
    Projects, the CRM access rule and Knowledge answer with.
    """
    try:
        return normalize_grant_subject(subject)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


#: The groups of one organization, for the grant routes (WS-64 OP-6b, fix
#: round 1). ``org_group`` has row security since migration 776. A role that bypasses
#: RLS reads every company, so the statement names the organization, as ``report_scope`` does.
_ORG_GROUPS_SQL = (
    "SELECT slug, display_name FROM org_group "
    " WHERE organization_id = CAST(:org AS uuid) ORDER BY slug"
)


async def org_groups(db: Any, organization_id: Any) -> list[dict[str, str]]:
    """Each group of the organization as ``{"slug", "display_name"}``.

    ``GET /nodes/{id}/grants`` gives the list, so the chat can refuse an
    unknown group before its card. ``POST /nodes/{id}/grants`` reads it to
    refuse one at the route.
    """
    if not organization_id:
        return []
    rows = (await db.execute(text(_ORG_GROUPS_SQL), {"org": str(organization_id)})).fetchall()
    return [{"slug": str(r.slug), "display_name": str(r.display_name or r.slug)} for r in rows]


def unknown_group_sentence(slug: str, groups: list[dict[str, str]]) -> str:
    """The 422 words for a ``group:<slug>`` that names no group."""
    if not groups:
        return f"There is no group called {slug}. This organization has no groups."
    listed = ", ".join(f"{g['display_name']} (group:{g['slug']})" for g in groups)
    return f"There is no group called {slug}. The groups are: {listed}."


async def assert_grant_group_exists(db: Any, organization_id: Any, subject: str) -> None:
    """422 when *subject* is ``group:<slug>`` and the organization has no such group.

    *subject* is already in the stored form of ``validate_grant_subject``.
    ``org`` and an email address pass. A grant to a group that does not
    exist lets nobody in, and reads as if it worked. The importer refuses the
    same thing (``imports.GROUP_EXISTS_SQL``).
    """
    if not subject.startswith("group:"):
        return
    slug = subject.split(":", 1)[1]
    groups = await org_groups(db, organization_id)
    # PJM-6: the delete of a group holds its row, and it drops the grants of the
    # slug. The lock waits for that delete, so no grant outlives its group.
    if any(g["slug"].lower() == slug.lower() for g in groups) and (await db.execute(
        text("SELECT id FROM org_group WHERE organization_id = CAST(:org AS uuid)"
             " AND lower(slug) = lower(:slug) FOR KEY SHARE"),
        {"org": str(organization_id), "slug": slug},
    )).fetchone():
        return
    raise HTTPException(status_code=422, detail=unknown_group_sentence(slug, groups))


def validate_choice(value: str | None, allowed: tuple[str, ...], what: str) -> None:
    if value is not None and value not in allowed:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown {what} '{value}'. One of: {list(allowed)}.",
        )


#: WS-27z — the three lifecycle-policy columns (migration 166). Named once so
#: the write path's root-only guard and the tests read the same list.
LIFECYCLE_FIELDS: tuple[str, ...] = (
    "archive_after_months", "close_after_months", "timezone",
)


def validate_lifecycle_settings(values: dict[str, Any]) -> None:
    """422 on a malformed lifecycle policy, before anything is written.

    Months are whole numbers greater than zero, or ``null`` to switch the
    policy off — the migration's CHECK says the same, and refusing here names
    the field instead of surfacing an IntegrityError 500. The timezone is
    validated against the IANA database exactly the way the workflows app
    validates a schedule trigger's (``crud._timezone_is_valid``): a bad zone
    discovered by the sweep is a policy that silently measures against the
    wrong midnight; discovered at save time it is a 422 the owner can act on.
    """
    for column in ("archive_after_months", "close_after_months"):
        if column not in values or values[column] is None:
            continue
        months = values[column]
        if isinstance(months, bool) or not isinstance(months, int) or months <= 0:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"'{column}' must be a whole number of months greater "
                    f"than zero, or null to switch the policy off."
                ),
            )
    if "timezone" in values:
        name = values["timezone"]
        if name is None:
            raise HTTPException(
                status_code=422,
                detail="'timezone' cannot be null — it defaults to 'UTC'.",
            )
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(str(name))
        except (ZoneInfoNotFoundError, ValueError, KeyError, OSError):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Unknown timezone '{name}' — use an IANA name like "
                    f"Asia/Kolkata"
                ),
            ) from None


#: SQLSTATEs that mean "try this transaction again": a deadlock (40P01), a
#: serialization failure (40001), a lock that timed out (55P03). The import
#: writer retries on them, and the tree routes answer them with a 409 (WS-64
#: OP-10, fix round 2). One set, so the two cannot disagree.
TRANSIENT_SQLSTATES = frozenset({"40P01", "40001", "55P03"})


def is_transient(err: BaseException) -> bool:
    """True when ``err``, or the driver error under it, carries a transient
    SQLSTATE. SQLAlchemy wraps asyncpg twice, so walk the chain."""
    seen: BaseException | None = err
    for _ in range(5):
        if seen is None:
            return False
        code = getattr(seen, "sqlstate", None) or getattr(seen, "pgcode", None)
        if code in TRANSIENT_SQLSTATES:
            return True
        seen = getattr(seen, "orig", None) or seen.__cause__
    return False


#: The words of the 409 when the database refuses a task write for a race.
TASK_RACE_DETAIL = (
    "Someone else changed these tasks at the same moment. Try again."
)


def transient_as_409(
    route: Callable[..., Awaitable[Any]],
) -> Callable[..., Awaitable[Any]]:
    """Answer a deadlock or lock timeout in a task-write *route* with a 409.

    Postgres rolled the transaction back, so nothing was written and the
    caller may send the same request again. The SQLSTATE set is
    ``TRANSIENT_SQLSTATES``, the one ``tree._tree_race_as_409`` reads.
    Put it under ``@router.<verb>``: ``functools.wraps`` keeps the
    signature that FastAPI reads.
    """

    @functools.wraps(route)
    async def guarded(*args: Any, **kwargs: Any) -> Any:
        try:
            return await route(*args, **kwargs)
        except HTTPException:
            raise
        except Exception as err:
            if is_transient(err):
                raise HTTPException(status_code=409, detail=TASK_RACE_DETAIL) from err
            raise

    return guarded
