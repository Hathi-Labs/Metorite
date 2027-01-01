"""Projects · tasks — task CRUD, the list contract, assignees and links.

Spec: ``project-docs/specs/project_management_app.md`` §4 (``tasks.py`` row).

    GET    /projects/tasks                       → {rows, total}
    POST   /projects/tasks
    GET    /projects/tasks/{id}
    PATCH  /projects/tasks/{id}
    DELETE /projects/tasks/{id}                  → what cascaded
    POST   /projects/tasks/{id}/move
    PUT    /projects/tasks/{id}/assignees        → replaces the set
    POST   /projects/tasks/{id}/claim            → add the caller, and start it
    POST   /projects/tasks/{id}/agent-delete     → an MCP agent deletes (EA-6h)
    POST   /projects/tasks/{id}/links
    DELETE /projects/tasks/{id}/links/{link_id}

Subtasks are tasks with a ``parent_task_id`` — there is no second endpoint and
no second table (§3.5). ``?parent_task_id=`` lists one task's children;
``?include_subtree=`` widens a project filter to its descendants.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Annotated, Any, Literal, NoReturn

from acb_auth import UserContext, get_current_user
from acb_auth.agent_oauth import (
    ACTOR_VIA_PATTERN,
    PROJECTS_WRITE,
    client_label,
    plan_order_allowed,
)
from acb_common import get_logger
from acb_common.brand import branded
from acb_common.priority import importance_for
from fastapi import Depends, Header, HTTPException, Query
from gateway.align.trigger import enqueue_check, enqueue_triage
from gateway.connections.github_app import github_app_org_allowed
from gateway.db import current_tenant
from gateway.github_writeback import on_claim as writeback_on_claim
from gateway.routes.projects.agent_dispatch import MEMBER_KEY, assigning_member
from gateway.routes.projects.agent_review import (
    attach_review_outcome,
    attach_review_wait,
    close_review_bells_many,
    end_waits_out_of_lane,
    restore_review_bell,
    review_target,
    settle_review,
)
from gateway.routes.projects.authority import (
    admit_assignees,
    assert_may_delete_task,
    assert_may_move_task,
    attach_can_delete,
)
from gateway.routes.projects.cascade import (
    archive_subtree,
    complete_subtree,
    emit_all,
    in_archived_project,
    load_subtree,
    movable_subtree,
    subtree_privacy_refusals,
)
from gateway.routes.projects.checks import (
    attach_check,
    check_patch_values,
    clean_check_text,
)
from gateway.routes.projects.claim_gate import check_claim_gate
from gateway.routes.projects.claim_scope import (
    apply_warning,
    check_claim_scope,
    holds_task,
    record_outside_claim,
)
from gateway.routes.projects.core import (
    AGENT_TASK_SOURCE,
    ARCHIVED_PROJECT_REFUSAL,
    CLIENT_TASK_SOURCES,
    CLOSING_CATEGORIES,
    COMPLETED_CATEGORY,
    DIRECTIONS,
    EPIC_TYPE_NAME,
    MAX_PAGE_SIZE,
    STARTED_CATEGORY,
    TASK_SORTS,
    TRIAGE_CATEGORY,
    ListResponse,
    Page,
    TaskIn,
    TaskPatchIn,
    _tenant_session,
    acting_task_source,
    actor,
    apply_status_transition,
    archive_note,
    assert_assignable_here,
    assert_epic_has_no_parent,
    assert_goal_keeps_type,
    assert_goal_link,
    assert_holds_tasks,
    assert_move_keeps_privacy,
    assert_no_task_cycle,
    assert_project_open_for_writes,
    assert_task_is_epic,
    assert_task_project_open,
    clean_payload,
    count_where,
    diff_changes,
    drop_lost_goal,
    emit,
    epic_words,
    finished_home,
    from_jsonb,
    goal_link_lost,
    insert_assignees,
    insert_row,
    lift_subtasks_to_grandparent,
    load_default_status,
    load_visible_project,
    load_visible_task,
    lock_task,
    next_task_number,
    now,
    parent_lane_status,
    parse_completed_at,
    parse_precondition,
    reader_day_start,
    record_activity,
    record_field_change,
    remap_one_status,
    remap_one_type,
    require_exact_version,
    require_goals,
    require_row,
    require_status_in_project,
    require_task_precondition,
    resolve_visibility,
    root_project_id,
    router,
    status_owner_id,
    task_row,
    task_rows,
    task_visibility_clause,
    touch_task,
    transient_as_409,
    triage_exclusion_clause,
    type_label,
    update_row,
    validate_choice,
    vocabulary_scope,
)
from gateway.routes.projects.custom_fields import (
    apply_values,
    load_definitions,
)
from gateway.routes.projects.cycles import detach_moved_tasks, sprints_allowed
from gateway.routes.projects.epic_contract import (
    EpicContractIn,
    clean_contract,
    epic_contract_of,
    refuse_when_off,
    save_contract,
)
from gateway.routes.projects.filters import (
    UPDATED_AGE_SQL,
    agent_filter_clauses,
    attach_agent_ready,
    attach_agent_state,
    attach_assignees,
    attach_parent_context,
    attach_relation_counts,
    build_task_filters,
    hide_run_parents,
    holder_sql,
    task_closed_sql,
    unheld_clause,
)
from gateway.routes.projects.flags import plan_view_allowed
from gateway.routes.projects.forge_checks import FIX_NEEDS_PINNED_CONNECTION
from gateway.routes.projects.landing import (
    completion_correction,
    land_custom_fields,
    lane_category,
    record_drops,
    resolve_field_map,
)
from gateway.routes.projects.milestone_rows import (
    attach_milestone,
    attach_milestone_for_agent,
    check_milestone_filter,
    milestone_filter,
    milestone_key_sql,
    milestone_status_counts,
    require_milestones,
)
from gateway.routes.projects.mine import attach_my_overlay, check_scope, keeps_finished, mine_scope
from gateway.routes.projects.notifications import (
    deliverable,
    excerpt_of,
    grant_holders,
    new_mentions,
    notify,
    task_audience,
)
from gateway.routes.projects.plan_order import skipped_slice
from gateway.routes.projects.relations import (
    DIRECTED_TYPES,
    LINK_TYPES,
    MAX_NOTE_CHARS,
    NOTE_TYPES,
    assert_no_block_cycle,
    canonical_task_id,
    delete_task_link,
    insert_task_link_row,
)
from gateway.routes.projects.tags import apply_task_tags
from gateway.routes.projects.task_vectors import enqueue_embed
from gateway.routes.projects.team_scope import TeamScope, TeamsReach, resolve_team_scope
from gateway.routes.projects.text_links import link_from_text, saved_texts
from gateway.routes.projects.watchers import ensure_watchers
from gateway.routes.projects.write_fence import (
    check_link,
    check_link_removal,
    check_parent,
    check_task,
)
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    SerializerFunctionWrapHandler,
    model_serializer,
)
from sqlalchemy import text

_log = get_logger("gateway.projects.tasks")

#: Fields whose change earns a timeline entry. `status_id` is absent on purpose:
#: a status move is a TRANSITION and gets its own richer activity, so listing it
#: here too would write the same fact twice under two types.
_TRACKED_TASK_FIELDS: tuple[str, ...] = (
    "title", "description", "importance", "leveraged", "due_at", "start_date",
    "estimate_mins", "type_id", "parent_task_id", "project_id",
    # SW-23: the Check decides when a pass may close the task, so each change
    # of it is on the timeline. It is not revertible (`activities._REVERTIBLE`).
    "check_text",
)

_LINK_TYPES: tuple[str, ...] = LINK_TYPES

#: WS-55 EA-6d (spec `external_agent_access.md` §9.2). The body keys that a
#: signed agent write may send, by route. The MCP edge sends no other key, and
#: the route refuses any other key with 422 when `UserContext.agent` is set.
#: So a holder of the signing key cannot skip the edge's rules with a body
#: that the edge would never build. A human request is not narrowed.
#: The create set is the input of `create_task`. MCP-G2 adds the four
#: planning fields and `assignees`.
AGENT_CREATE_FIELDS: frozenset[str] = frozenset({
    "project_id", "title", "description", "parent_task_id", "type_id",
    "status_id", "tags", "due_at",
    "importance", "leveraged", "estimate_mins", "start_date", "assignees",
    # SP-8a: the contract of a new epic, in the create's own transaction.
    "epic_contract",
    # SW-23: the `check` of `create_task`. 422 while the Check flag is off.
    "check_text",
})
#: The PATCH set is the union of `set_task_status` (`status_id`) and
#: `update_task` (the other fields). MCP-G2 adds the four planning fields.
AGENT_PATCH_FIELDS: frozenset[str] = frozenset({
    "status_id", "title", "description", "tags", "due_at", "custom_fields",
    "importance", "leveraged", "estimate_mins", "start_date",
    # SP-6: `update_task` sets the type, and null clears it.
    "type_id",
    # SW-23: the `check` of `update_task`, and null clears it.
    "check_text",
})
#: WS-55 MCP-G2. The one body key of a signed agent MOVE. A move to another
#: project stays a person's step in the app, so `project_id`,
#: `custom_fields`, `assignees` and `include_subtasks` are refused.
AGENT_MOVE_FIELDS: frozenset[str] = frozenset({"parent_task_id"})
#: WS-55 MCP-G2 (D78). The `importance` values that an agent may write: the
#: two that the app writes for Important and for not Important
#: (`acb_common.priority.importance_for`). A stored 1 or 3 is from before
#: D78, and no screen writes one now.
AGENT_IMPORTANCE_VALUES: frozenset[int] = frozenset(
    {importance_for(False), importance_for(True)})
#: The largest `estimate_mins` of an agent write: the INT limit of the
#: column, so a large number is a 422 and never the 500 of an overflow.
AGENT_MAX_ESTIMATE_MINS = 2_147_483_647
#: A `start_date` of an agent write: a calendar date, as the app's date
#: input sends it.
_START_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
#: The code of the 422 when an agent names a new assignee who cannot already
#: open the task through a project grant or the admin read right (MCP-G2,
#: fix round 1).
#: The detail names the refused entries of the caller's own list, and says
#: nothing more, so it does not tell a hidden member from a made-up address.
AGENT_ASSIGNEE_REFUSED = "assignee_refused"
#: The code of the 422 when an agent assigns another person to a task in a
#: personal project (``core.assert_assignable_here``). A member's request
#: keeps the plain text of that guard.
AGENT_ASSIGNEE_PERSONAL = "assignee_personal_project"
#: The most assignees in one agent write, the cap of the edge too
#: (``agent_edge.tools.MAX_ASSIGNEES``).
AGENT_MAX_ASSIGNEES = 50


def _refuse_agent_values(user: UserContext, values: dict[str, Any]) -> None:
    """The limits of the planning fields of a signed agent write (MCP-G2).

    The edge refuses first. This is the gateway's own copy, for a request
    that did not come through the edge's tools. A null passes: it clears
    the field, as it does for a member. A human request is not checked.
    """
    if getattr(user, "agent", None) is None:
        return
    importance = values.get("importance")
    if importance is not None and importance not in AGENT_IMPORTANCE_VALUES:
        raise HTTPException(
            status_code=422,
            detail="An agent sets importance to 2 (Important) or 0.",
        )
    estimate = values.get("estimate_mins")
    if estimate is not None and not 0 <= estimate <= AGENT_MAX_ESTIMATE_MINS:
        raise HTTPException(
            status_code=422,
            detail="estimate_mins is a whole number of minutes, 0 or more.",
        )
    start = values.get("start_date")
    if start is not None and not _is_calendar_date(start):
        raise HTTPException(
            status_code=422,
            detail="start_date is a calendar date, such as 2026-10-31.",
        )


def _is_calendar_date(value: Any) -> bool:
    """True for ``YYYY-MM-DD`` that names a real day."""
    if not isinstance(value, str) or not _START_DATE_RE.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _agent_via_note(user: UserContext) -> str | None:
    """The second line of an agent's assignment in the bell (MCP-G2).

    ``via Claude Code``: the label of the connection's stamp, which
    ``record_activity`` also writes as ``meta.via`` on the timeline row. The
    stamp comes from the connection row (``AgentScope.actor_via``), never
    from a body. ``None`` for a member, so a member's bell is unchanged.
    """
    agent = getattr(user, "agent", None)
    via = str(getattr(agent, "actor_via", "") or "") if agent is not None else ""
    return f"via {client_label(via)}" if via else None


async def _refuse_agent_assignees(db: Any, user: UserContext, task_id: str,
                                  added: set[str]) -> None:
    """An agent never widens who can open a task (MCP-G2, fix round 1).

    Each person that an agent ADDS must already open the task through the
    GRANT arm (``notifications.grant_holders``: a project grant of any
    subject, a grant on a parent project, or ``data:org:read``), and the
    check runs BEFORE the insert. The assignee arm does not count: an
    assignment opens the task to its assignee, so an agent that leaned on it
    could show the title and the task to anybody whom text in a task named.
    Assigning a person outside the task's audience stays a member's act in
    the app, where the member can still delegate outward.

    So the rule refuses a made-up address, a suspended member, a member of
    another organization and a member with no grant and no admin read
    right, all with one text. A
    person who stays on the task is not checked again, and a removal is not
    checked. ``agent:<name>`` is not checked, as in the app. A no-op for a
    member.
    """
    if getattr(user, "agent", None) is None:
        return
    people = sorted(a for a in added if not a.startswith("agent:"))
    if not people:
        return
    allowed = set(await grant_holders(db, people, task_id))
    refused = [who for who in people if who not in allowed]
    if refused:
        raise HTTPException(status_code=422, detail={
            "error": AGENT_ASSIGNEE_REFUSED,
            "assignees": refused,
            "message": "An agent can assign only a person who can already "
                       "open the task. Assign anybody else in the app.",
        })


async def _assert_agent_may_assign_here(db: Any, user: UserContext,
                                        project_id: str, added: set[str]) -> None:
    """``core.assert_assignable_here``, with a coded refusal for an agent.

    The guard and its rule are the app's. For a signed agent the 422 carries
    :data:`AGENT_ASSIGNEE_PERSONAL`, so the edge can give its fixed text. A
    member keeps the plain text of the guard.
    """
    try:
        await assert_assignable_here(db, project_id, added)
    except HTTPException as exc:
        if getattr(user, "agent", None) is None or exc.status_code != 422:
            raise
        raise HTTPException(status_code=422, detail={
            "error": AGENT_ASSIGNEE_PERSONAL,
            "message": "A task in a personal project takes only its owner.",
        }) from None


def _narrow_agent_body(user: UserContext, values: dict[str, Any],
                       allowed: frozenset[str], *,
                       include_subtasks: bool = False) -> None:
    """Refuse a key outside *allowed* in the body of a signed agent write,
    and the PATCH cascade ``include_subtasks``.

    A no-op for a human request (``user.agent`` is ``None``).
    """
    if getattr(user, "agent", None) is None:
        return
    extra = sorted(set(values) - allowed)
    if include_subtasks:
        extra.append("include_subtasks")
    if extra:
        raise HTTPException(
            status_code=422,
            detail=f"An agent write may not send {extra}.",
        )


def _refuse_agent_parent(user: UserContext, parent: Any, project_id: str) -> None:
    """An agent's subtask lives in its parent's project (§9.2, EA-6d).

    The route itself does not check it for a member. For an agent the edge
    refuses first, and this is the gateway's own copy of the rule.
    """
    if getattr(user, "agent", None) is None or parent is None:
        return
    if str(getattr(parent, "project_id", "")).lower() != project_id.lower():
        raise HTTPException(
            status_code=422,
            detail="The parent task is in another project.",
        )


async def _refuse_agent_type(db: Any, user: UserContext, type_id: Any,
                             root: str) -> None:
    """An agent's ``type_id`` is a type of the project's vocabulary (§9.2).

    The vocabulary is the one ``GET /nodes/{id}/types`` reads: the root's own
    types and the org-wide ones (``core.vocabulary_scope``). The route itself
    does not check it for a member, and a made-up id there hits the foreign
    key. For an agent the edge refuses first, and this is the gateway's own
    copy of the rule.
    """
    if getattr(user, "agent", None) is None or not type_id:
        return
    found = (await db.execute(
        text(
            "SELECT 1 FROM pm_task_types "
            f"WHERE id = CAST(:type_id AS uuid) AND {vocabulary_scope()}"
        ),
        {"type_id": str(type_id), "root": root},
    )).first()
    if found is None:
        raise HTTPException(
            status_code=422,
            detail="That task type does not belong to this project.",
        )


#: WS-55 EA-6f (EA3-32, spec `external_agent_access.md` §9.2). An agent may
#: move a task into ``done``. Cancel stays a human step, so a signed agent
#: MOVE refuses only the abandoned half of the closing categories. The shape
#: is `tree.ABANDONED_CATEGORIES`, and no new literal names a category.
AGENT_MOVE_REFUSED: frozenset[str] = CLOSING_CATEGORIES - {COMPLETED_CATEGORY}
#: A signed agent CREATE still refuses both closing categories: a new task
#: that starts closed is not work that an agent did.
AGENT_CREATE_REFUSED: frozenset[str] = CLOSING_CATEGORIES

#: The two texts of the refusal, one for each door.
AGENT_MOVE_REFUSAL = "Cancelling a task stays a human step."
AGENT_CREATE_REFUSAL = "A new task cannot start in a done or cancelled status."


def _refuse_agent_close(user: UserContext, category: str | None, *,
                        refused: frozenset[str], detail: str) -> None:
    """An agent never moves a task into a category of *refused* (§9.2).

    The create passes :data:`AGENT_CREATE_REFUSED` and the PATCH passes
    :data:`AGENT_MOVE_REFUSED` (EA-6f). The edge refuses first. This is the
    gateway's own copy of the rule, for a request that did not come through
    the edge's tools.
    """
    if getattr(user, "agent", None) is not None and category in refused:
        raise HTTPException(status_code=422, detail=detail)


class MoveTask(BaseModel):
    project_id: str | None = None
    parent_task_id: str | None = None
    #: WS-39. Values for the destination's REQUIRED custom fields, supplied in
    #: the same call that moves the task — the move dialog collects them, so the
    #: server should not need a second round trip to store them.
    custom_fields: dict | None = None
    #: WS-39, owner directive 2026-08-26. Promote-and-assign in ONE transaction.
    #: Two calls (move, then assign) can fail between them, and the wreckage is
    #: worse than either failure alone: a task promoted to a team project,
    #: visible to everyone, owned by nobody. `None` leaves assignees untouched.
    assignees: list[str] | None = None
    #: D-PM-38 decision 4 (S5). Carry every descendant to the new project too,
    #: each remapped into the destination's set by this same seam. FALSE by
    #: default, so an old caller and the organize door move one task. The
    #: move dialogs send true, because their box is ticked, and the Projects
    #: chat's `move_task` sends it for a member's "yes" (WS-46 P6). It
    #: means something only when ``project_id`` changes.
    include_subtasks: bool = False


class AssigneesIn(BaseModel):
    """The body of ``PUT /tasks/{task_id}/assignees``.

    LBB-2c (``engineering_practice.md`` §7b.10): an agent may send
    ``agent_label``, the display name of its session, as ``ClaimIn`` takes it.
    The claim gate of a self-add reads it. A person's body that names one is
    422 (``agent_runs.agent_label_of``). The model ignores other keys, as
    before."""

    assignees: list[str]
    agent_label: str | None = Field(default=None, max_length=200)


class TaskCreateIn(TaskIn):
    """The body of ``POST /tasks``: :class:`TaskIn`, and the first assignees.

    WS-55 MCP-G2. ``assignees`` lands in the create's own transaction,
    through the one writer of ``set_assignees`` (:func:`_write_assignees`),
    so a task never exists without the people the call named. It is a
    create field only: ``TaskIn`` is the PATCH body too, and a PATCH that
    took it would try to write a column that ``pm_tasks`` does not have.
    ``None`` writes no assignee, as before.
    """

    assignees: list[str] | None = None
    #: SP-8a (``project_management_app.md`` §13.3). The contract of a new
    #: task of an epic type, saved in the create's own transaction through
    #: the one writer (``epic_contract.save_contract``). A type that is not
    #: an epic answers 422 and no task is made. ``None`` saves no contract.
    epic_contract: EpicContractIn | None = None
    #: WS-MCP SW-23. The Check of the new task. A create field here and a
    #: PATCH field on ``TaskPatchIn``, never on ``TaskIn``, which other
    #: doors share. 422 while ``agent_task_checks_enabled`` is off.
    check_text: str | None = None
    #: WS-39 WM-5. The Goal of the new epic (``core.assert_goal_link``). A
    #: create field here and a PATCH field on ``TaskPatchIn``. 422 while
    #: ``PROJECTS_GOALS_ORGS`` does not hold the org.
    goal_task_id: str | None = None


class LinkIn(BaseModel):
    target_task_id: str
    link_type: str = "relates_to"
    #: SW-25. The short note of an `affects` or `relates_to` link.
    note: str | None = None


class DeleteResponse(BaseModel):
    deleted: str
    cascaded: dict[str, int]
    #: The ids of the subtasks that :func:`delete_task_in` deleted, for the
    #: caller's ``pm.task.deleted`` events (D-OP-10). Not in the response.
    _subtask_ids: list[str] = PrivateAttr(default_factory=list)

    @property
    def subtask_ids(self) -> list[str]:
        """The deleted subtasks, sorted. The task itself is not in the list."""
        return list(self._subtask_ids)


# ── List ────────────────────────────────────────────────────────────────────

#: The read half of H-64, named so a test can run the real fragment.
#:
#: ⚠️ **`pm_view_task_positions` was written for weeks and read by nothing.**
#: `GET /projects/tasks` selected `t.*` and joined no positions, so every row
#: arrived with `view_position` undefined, `board.sortForView` sent them all
#: down its `created_at` branch, and a drag inside a column was a silent
#: no-op — the card animated back to where it started (H-64, filed
#: 2026-08-26).
#:
#: LEFT, never inner: a task nobody has dragged has no row here, and an inner
#: join would drop every such card — on a fresh board, all of them.
VIEW_POSITION_JOIN = (
    " LEFT JOIN pm_view_task_positions vp"
    "   ON vp.task_id = t.id AND vp.view_id = CAST(:view_id AS uuid)"
)


async def _with_agent_state(db: Any, row: dict) -> dict:
    """*row* with its agent pill (WS-55 EA-12c, EA12-10). Every route that
    hands a task row back to the client fills it, because the client merges
    the row over its own copy."""
    await attach_agent_state(db, [row])
    return row


#: MCP-G5. The deepest level `include_descendants` reaches. A deeper task is
#: left out, and a corrupt cycle ends at this bound.
DESCENDANTS_MAX_DEPTH = 10

#: MCP-G5. The tasks under ``:parent``, each once, with its ``depth`` (1 = a
#: direct child). ⚠️ The walk PASSES ONLY THROUGH A TASK THE CALLER CAN SEE:
#: both arms carry the visibility clause, so a hidden child and everything
#: under it are absent, and the answer never shows that a hidden node exists.
#: (`cascade._SUBTREE_SQL` walks through hidden rows on purpose, for a move.)
#: `min(depth)` gives each task one row.
DESCENDANTS_CTE = """WITH RECURSIVE walk AS (
    SELECT c.id, 1 AS depth
      FROM pm_tasks c
     WHERE c.parent_task_id = CAST(:parent AS uuid)
       AND c.id <> CAST(:parent AS uuid)
       AND {visible}
    UNION ALL
    SELECT c.id, w.depth + 1
      FROM pm_tasks c JOIN walk w ON c.parent_task_id = w.id
     WHERE w.depth < :max_depth
       AND c.id <> CAST(:parent AS uuid)
       AND {visible}
), sub AS (SELECT id, min(depth) AS depth FROM walk GROUP BY id) """


#: MCP-G19a. The page cap of a compact read. A plain read keeps
#: ``MAX_PAGE_SIZE``.
COMPACT_MAX_PAGE_SIZE = 500
#: MCP-G19c. ``task_number`` is a BIGINT, so a larger number is a 422 and not
#: a cast error in SQL.
TASK_NUMBER_MAX = 9_223_372_036_854_775_807
#: MCP-G19c. The longest ``type_name`` filter. The edge holds the same cap.
MAX_TYPE_NAME = 100
#: A compact read still selects ``t.*``: ``row_to_model`` builds a full
#: ``TaskModel``, and a narrow SELECT leaves required fields (``source``) as
#: None, which is a 500. The edge trims the row to the compact keys.
#: A narrow read needs its own row model. hardening_backlog.md holds it.


class CompactPage(Page):
    """``Page`` with the larger ceiling that a compact read may use. The
    handler refuses a page over ``MAX_PAGE_SIZE`` unless ``compact`` is on."""

    def __init__(
        self,
        page: int = Query(1, ge=1),
        page_size: int = Query(50, ge=1, le=COMPACT_MAX_PAGE_SIZE),
    ) -> None:
        super().__init__(page=page, page_size=page_size)


class TaskListResponse(ListResponse):
    """``ListResponse`` plus the opt-in lane sizes (#918).

    A sibling for the task list only, because ``ListResponse`` is shared by
    every collection endpoint. Both fields are ``None`` unless the caller sent
    ``with_status_counts``.
    """

    #: status id -> tasks in the whole filtered set, not only this page.
    status_counts: dict[str, int] | None = None
    #: status id -> its stage, for the lanes in ``status_counts``.
    status_categories: dict[str, str | None] | None = None
    #: WS-39 EM-7: status id -> the milestones in ``status_counts``, which the
    #: Board draws no card for. Not on the wire while the plan view is off.
    milestone_status_counts: dict[str, int] | None = None

    @model_serializer(mode="wrap")
    def _without_absent_milestones(self, handler: SerializerFunctionWrapHandler):
        """With the flag off the body has the keys it had before (EM-7). Only
        this key goes: the other null keys stay."""
        body = handler(self)
        if body.get("milestone_status_counts") is None:
            body.pop("milestone_status_counts", None)
        return body


#: WS-39 SP-3a (`project_management_app.md` §13.6 row SP-3a). The values of
#: ``cycle`` on ``GET /projects/tasks``. ``none`` is the backlog of the
#: Backlog canvas: each task that sits in no open (planned or active) cycle.
CYCLE_FILTERS: tuple[str, ...] = ("none",)

#: A task that sits in no open cycle, over the task alias ``t``. The partial
#: unique index ``uq_pm_cycle_tasks_one_open`` (task_id WHERE cycle_open)
#: serves it. A closed cycle is history, so its rows do not count.
NO_OPEN_CYCLE_SQL = (
    "NOT EXISTS (SELECT 1 FROM pm_cycle_tasks ct"
    " WHERE ct.task_id = t.id AND ct.cycle_open)"
)


def cycle_filter_clauses(cycle: str | None, user: UserContext) -> list[str]:
    """The WHERE clauses of ``cycle``, or none when it is absent.

    The flag comes first: while ``PROJECTS_SPRINTS_ORGS`` does not hold the
    session's org, the filter answers 404 as each cycle route does, so a dark
    feature shows nothing (``cycles.sprints_allowed``, the one reader). Then an
    unknown value is a 422, never a silent fall back to every task. Like
    ``unheld``, it is NOT in ``build_task_filters``: who sits in a cycle
    changes by the hour, so a saved view cannot pin it.
    """
    if cycle is None:
        return []
    if not sprints_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")
    if cycle not in CYCLE_FILTERS:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown cycle filter. One of: {list(CYCLE_FILTERS)}.",
        )
    return [NO_OPEN_CYCLE_SQL]


def check_issue_filter(from_issues: bool, project_id: str | None, user: UserContext) -> bool:
    """True when the read takes the Issues filter (SF-7a, task 4380,
    ``software_factory.md`` §4.2.1). Only the value ``True`` asks for it,
    because other code calls ``list_tasks`` with its defaults.

    The flag comes first: while the GitHub App is off for the session's org, the
    filter answers 404 as each project link route does. Then the filter needs a
    project, because it reads the repo that links to that project. Like
    ``cycle``, it is NOT in ``build_task_filters``: a link can change, so a
    saved view cannot pin it.
    """
    if from_issues is not True:
        return False
    if not github_app_org_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")
    if not project_id:
        raise HTTPException(status_code=422, detail="from_issues needs project_id.")
    return True


async def _with_issue_filter(
    db: Any, vis: Any, project_id: str | None, wanted: bool,
    clauses: list[str], params: dict[str, Any],
) -> tuple[list[str], dict[str, Any]]:
    """*clauses* and *params*, with the Issues filter when *wanted*. The scope
    ANDs them beside the visibility clause, so the filter only narrows."""
    if not wanted:
        return clauses, params
    # The import is here because `github_issues` imports this package.
    from gateway.github_issues import issue_filter

    more, extra = await issue_filter(db, vis.organization_id, str(project_id))
    return [*clauses, *more], {**params, **extra}


async def _task_scope(
    db: Any, user: UserContext, vis: Any, *, project_id: str | None,
    include_subtree: bool, parent_task_id: str | None, include_descendants: bool,
    mine: bool, include_triage: bool, unheld: bool,
    agent_clauses: list[str], agent_params: dict[str, Any],
    filters: dict[str, Any],
    team: TeamScope | TeamsReach | None = None,
    milestone_id: str | None = None,
) -> tuple[str, str, str, dict[str, Any]]:
    """``(walk_cte, walk_join, where, params)`` of one task read.

    MCP-G19a. The ONE place that joins the visibility clause (private, Center,
    org, group grants, connection pins) to the project scope and the filters.
    ``GET /projects/tasks`` and ``GET /projects/tasks/stats`` both call it, so
    a count and a list read the same set. The fence is
    ``tests/unit/test_board_stats_r8.py``. ``GET /projects/teams`` counts the
    tasks of a team through it too (T-1).
    """
    clauses: list[str] = [task_visibility_clause(vis)]
    params: dict[str, Any] = dict(vis.params)
    if team is not None:
        # WS-39 T-1. ANDed beside the visibility clause, so a team scope
        # narrows the read and never widens it (§14.9 rule 5).
        clauses.append(team.project_clause("t.project_id"))
        params.update(team.params)
    if mine:
        # ANDed beside the visibility clause, so "mine" narrows the
        # board and never widens it (WS-64 OP-11).
        mine_sql, mine_params = await mine_scope(db, vis, finished=keeps_finished(
            project_id=project_id,
            include_archived=bool(filters.get("include_archived")),
            archived_only=bool(filters.get("archived_only")),
        ))
        clauses.append(mine_sql)
        params.update(mine_params)
    walk_cte = ""
    walk_join = ""
    if include_descendants:
        # MCP-G5. The walk needs a visible root. Without this check the
        # first arm would list the visible children of a hidden root. Direct
        # mode (`parent_task_id` alone) keeps its old answer: an unseen
        # parent gives an empty list, as a parent with no children does.
        await load_visible_task(db, vis, parent_task_id)
        walk_cte = DESCENDANTS_CTE.format(visible=task_visibility_clause(vis, "c"))
        walk_join = " JOIN sub ON sub.id = t.id"
        params["parent"] = parent_task_id
        params["max_depth"] = DESCENDANTS_MAX_DEPTH
        # The walk already holds the parent filter, so the builder gets none.
        parent_task_id = None

    if project_id:
        # Seeing the project is required to filter by it, so an unreadable
        # id answers 404 rather than an empty list — an empty list would
        # tell the caller the project exists and is simply empty.
        await load_visible_project(db, vis, project_id)
        if include_subtree:
            clauses.append(
                "t.project_id IN ("
                "  WITH RECURSIVE sub AS ("
                "    SELECT id FROM pm_projects WHERE id = CAST(:pid AS uuid)"
                "    UNION ALL"
                "    SELECT p.id FROM pm_projects p JOIN sub s"
                "      ON p.parent_project_id = s.id"
                "  ) SELECT id FROM sub)"
            )
        else:
            clauses.append("t.project_id = CAST(:pid AS uuid)")
        params["pid"] = project_id
    if milestone_id is not None:
        # WS-39 EM-14a. Here and not in `build_task_filters`: it asks the
        # database, and it is dark behind a flag, so a saved view cannot pin it.
        clause, more = await milestone_filter(db, vis, milestone_id)
        clauses.append(clause)
        params.update(more)
    # Every filter but the project scoping above comes from ONE pure
    # builder, shared with saved views — two implementations would let a
    # saved view show a different set of tasks than the same filters typed
    # by hand, which is the one thing a saved view may not do.
    watching = bool(filters.get("watching"))
    extra_clauses, extra_params = build_task_filters(
        parent_task_id=parent_task_id,
        day_start=(await reader_day_start(db, actor(user).lower())
                   if filters.get("overdue") else None),
        viewer=actor(user) if watching else None,
        organization_id=vis.organization_id,
        **filters,
    )
    clauses.extend(extra_clauses)
    params.update(extra_params)
    if not include_triage:
        clauses.append(triage_exclusion_clause())
    if unheld:
        clauses.append(unheld_clause())
    clauses.extend(agent_clauses)
    params.update(agent_params)

    where = " WHERE " + " AND ".join(clauses)
    return walk_cte, walk_join, where, params


@router.get("/tasks")
async def list_tasks(
    user: UserContext = Depends(get_current_user),
    project_id: str | None = None,
    include_subtree: bool = False,
    parent_task_id: str | None = None,
    status_id: str | None = None,
    assignee: str | None = None,
    q: str | None = None,
    sort: str | None = None,
    direction: str = "desc",
    page: CompactPage = Depends(),
    include_archived: bool = False,
    #: The archive AS A PLACE. `include_archived` shows everything; this shows
    #: only what somebody filed, which is the view you open to get one back.
    archived_only: bool = False,
    # WS-27k. CSV rather than repeated params so a saved view's stored config
    # round-trips through a query string unchanged.
    status_category: str | None = None,
    assignees: str | None = None,
    unassigned: bool = False,
    overdue: bool = False,
    due_before: str | None = None,
    importance_gte: int | None = None,
    # WS-27m. `tags` is ANY, `tags_all` is ALL — see `build_task_filters`.
    tags: str | None = None,
    tags_all: str | None = None,
    # WS-27u. Triage-parked tasks are invisible to every list surface unless
    # asked for — the ONE predicate lives in `core.triage_exclusion_clause`.
    include_triage: bool = False,
    # WS-27bk §9.12.2. A BOOLEAN, resolved here to the caller — never an
    # address from the query string. Letting a caller name whose watches to
    # read would turn a filter into a way of asking what a colleague follows,
    # which is not a question this endpoint should answer.
    watching: bool = False,
    # H-64. The saved view whose hand-arranged order to read back.
    #
    # ⚠️ **The board has WRITTEN `pm_view_task_positions` since WS-27 and
    # nothing ever read it.** This endpoint selected `t.*` and joined nothing,
    # so `view_position` arrived `undefined` on every row, `sortForView` sent
    # every task down its `created_at` branch, and a drag inside a column was
    # a silent no-op: the card animated back to where it started. `planDrop`
    # then saw no positioned neighbour and materialised the WHOLE group on
    # every drop — up to `MAX_POSITIONS` rows written, none of them read.
    view_id: str | None = None,
    # D-PM-38. A view whose `subtasks` mode is `hidden` sends this, so the
    # rows AND the total leave subtasks out. Applied in SQL for the reason
    # every filter is: paging happens there.
    top_level: bool = False,
    milestone_children: bool = False,
    # WS-55 EA-14a. Only tasks that no open agent run holds. A run whose lease
    # ended does not hold. It is NOT in `build_task_filters`, so a saved view
    # cannot pin it: who holds a task changes by the hour.
    unheld: bool = False,
    # MCP-G5. With `parent_task_id`: the whole subtree, not only the children.
    include_descendants: bool = False,
    # WS-64 OP-11. `mine` narrows the read to the caller's own tasks
    # (`core.mine_clause`). A WORD, never an address (R11): the member is the
    # session's. With no `project_id` it is org-wide. With one, it is mine
    # inside that node. Every other rule of this read still applies.
    scope: str | None = None,
    # WS-64 OP-11. The CALLER's overlay on each row: the effective
    # `disposition`, `context`, `energy` and `defer_until`
    # (`mine.attach_my_overlay`).
    with_overlay: bool = False,
    # #918. Opt in to the true size of each status lane across the WHOLE
    # filtered set, so a board column counts what the server holds and not
    # only the rows of one page.
    with_status_counts: bool = False,
    # Task #986. The agent strip's focus as a WHERE clause, so the rows, the
    # total and the lane sizes all count the matches and not only page 1.
    # `waiting` is the SESSION's member (`actor(user)`), never an address from
    # the request (R11). Like `unheld`, NOT in `build_task_filters`: who works
    # on a task changes by the hour, so a saved view cannot pin it.
    agent_focus: str | None = None,
    # Task #986. Only tasks that an agent has worked (`agent_worked.py`).
    agent_worked: bool = False,
    # MCP-G19a. The audit filters. All optional. `build_task_filters` holds
    # them, and `board_stats` reads the same builder.
    has_parent: bool | None = None,
    is_epic: bool | None = None,
    assigned: bool | None = None,
    updated_before: str | None = None,
    updated_after: str | None = None,
    created_after: str | None = None,
    title_prefix: str | None = None,
    # MCP-G19c. The type of a task, by id or by name, and its number. All
    # optional. `build_task_filters` holds them.
    # Plain defaults, not `Query(...)`: tests and other routes call this
    # function directly, and a `Query` default is not a value.
    type_id: str | None = None,
    type_name: str | None = None,
    task_number: int | None = None,
    # MCP-G19a. Small rows and a page of up to COMPACT_MAX_PAGE_SIZE: the row
    # query, the stage of each status, and nothing else. The agent door reads it.
    compact: bool = False,
    # WS-39 SP-3a. `none`: only the tasks that sit in no open cycle, the
    # backlog of the Backlog canvas (`cycle_filter_clauses`). Dark behind
    # `PROJECTS_SPRINTS_ORGS`, like the cycle routes.
    cycle: str | None = None,
    # WS-39 T-1. A team slug or `all` (`team_scope.py`). A slug narrows the
    # read to the projects of one team of the caller. Dark behind TEAMS_ORGS.
    team: str | None = None,
    # SF-7a (§4.2.1). With `project_id`: only the tasks that came from the
    # GitHub repository that links to that project (`check_issue_filter`).
    # Dark behind `GITHUB_APP_ENABLED` and `GITHUB_APP_ORGS`.
    from_issues: bool = False,
    # WS-39 EM-14a (§13.10.12). The tasks of one milestone at any depth, or
    # `none` for the tasks in no milestone (`milestone_rows.milestone_filter`).
    # Dark behind `PROJECTS_PLAN_VIEW_ORGS`.
    milestone_id: str | None = None,
) -> TaskListResponse:
    """The one task-list endpoint every surface reads through.

    Paca's lesson: list, board and any saved view are the same query with
    different filters, so growing a second endpoint per surface is how the
    filters start disagreeing about what a member may see.

    An unknown sort key is a **422**, deliberately not a silent fall back to the
    default — a client sorting by a column it believes exists and quietly
    getting ``created_at`` is a bug that survives review.
    """
    column = TASK_SORTS.get(sort or "created_at")
    if column is None:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown sort key '{sort}'. One of: {sorted(TASK_SORTS)}.",
        )
    order = DIRECTIONS.get((direction or "").lower())
    if order is None:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown sort direction '{direction}'. One of: asc, desc.",
        )

    milestone_id = check_milestone_filter(milestone_id, user)
    if include_descendants and not parent_task_id:
        raise HTTPException(
            status_code=422,
            detail="include_descendants needs parent_task_id.",
        )
    if parent_task_id:
        # A malformed id is a 422, not a uuid cast error in SQL (a 500).
        try:
            parent_task_id = str(uuid.UUID(parent_task_id))
        except ValueError:
            raise HTTPException(
                status_code=422, detail="parent_task_id is not a valid id.",
            ) from None

    # Task #986. Validated here too, so a bad value is a 422 before any read.
    from gateway.routes.projects.agent_runs import holds_stand_in_role

    agent_clauses, agent_params = agent_filter_clauses(
        agent_focus, agent_worked, actor(user),
        stand_in_role=agent_focus == "waiting" and holds_stand_in_role(user),
    )
    # WS-39 SP-3a. ANDed beside the visibility clause, so it only narrows.
    agent_clauses = [*agent_clauses, *cycle_filter_clauses(cycle, user)]
    # SF-7a. A dark org gets its 404 before any read.
    issues_only = check_issue_filter(from_issues, project_id, user)

    mine = check_scope(scope)
    if type_name is not None and len(type_name) > MAX_TYPE_NAME:
        raise HTTPException(
            status_code=422, detail=f"type_name is at most {MAX_TYPE_NAME} characters.",
        )
    if task_number is not None and not 1 <= task_number <= TASK_NUMBER_MAX:
        raise HTTPException(
            status_code=422, detail="task_number is not a valid task number.",
        )
    if compact and page.page_size > COMPACT_MAX_PAGE_SIZE:
        raise HTTPException(
            status_code=422,
            detail=f"page_size is at most {COMPACT_MAX_PAGE_SIZE} with compact.",
        )
    if not compact and page.page_size > MAX_PAGE_SIZE:
        raise HTTPException(
            status_code=422, detail=f"page_size is at most {MAX_PAGE_SIZE}.",
        )

    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        agent_clauses, agent_params = await _with_issue_filter(
            db, vis, project_id, issues_only, agent_clauses, agent_params,
        )
        walk_cte, walk_join, where, params = await _task_scope(
            db, user, vis,
            project_id=project_id, include_subtree=include_subtree,
            parent_task_id=parent_task_id, include_descendants=include_descendants,
            mine=mine, include_triage=include_triage, unheld=unheld,
            agent_clauses=agent_clauses, agent_params=agent_params,
            filters=dict(
                status_id=status_id, status_category=status_category,
                assignee=assignee, assignees=assignees, unassigned=unassigned,
                overdue=overdue, due_before=due_before,
                importance_gte=importance_gte, q=q, tags=tags, tags_all=tags_all,
                include_archived=include_archived, archived_only=archived_only,
                watching=watching, top_level=top_level, has_parent=has_parent,
                milestone_children=(
                    milestone_children and plan_view_allowed(vis.organization_id)),
                is_epic=is_epic, assigned=assigned, updated_before=updated_before,
                updated_after=updated_after, created_after=created_after,
                title_prefix=title_prefix, type_id=type_id, type_name=type_name,
                task_number=task_number,
            ),
            team=await resolve_team_scope(db, user, vis, team),
            milestone_id=milestone_id,
        )
        total = (await db.execute(
            text(f"{walk_cte}SELECT count(*) FROM pm_tasks t{walk_join}{where}"),
            params,
        )).scalar() or 0
        # `column` is an allowlisted template with `{dir}` slots; the direction
        # is one of OUR two words, never caller text. Every entry ends with the
        # `(created_at, id)` tiebreaker (core.SORT_TIEBREAK), so the order is
        # total and a tie cannot straddle a page boundary.
        # ⚠️ **LEFT JOIN, and the ORDER BY is untouched.** A task with no row
        # in this view is unordered, not missing — an inner join would drop
        # every card nobody has dragged yet, which on a fresh board is all of
        # them. And the server keeps its own total order (`SORT_TIEBREAK`)
        # because paging happens in SQL: ordering by a nullable position here
        # would make page boundaries depend on who dragged what. The client
        # sorts WITHIN a column, which is the only place the order means
        # anything — `board.sortForView` holds that rule and is tested.
        join = VIEW_POSITION_JOIN if view_id else ""
        if view_id:
            params["view_id"] = view_id
        rows = (await db.execute(
            text(
                f"{walk_cte}SELECT t.*"
                f"{', vp.position AS view_position' if view_id else ''}"
                f"{', sub.depth AS depth' if walk_join else ''}"
                f"  FROM pm_tasks t{walk_join}{join}{where} "
                f"ORDER BY {'sub.depth, ' if walk_join else ''}{column.format(dir=order)} "
                f"LIMIT :limit OFFSET :offset"
            ),
            {**params, "limit": page.limit, "offset": page.offset},
        )).fetchall()
        # Assignees, subtask progress and blocked-ness on the LIST, not only on
        # the single-task read. Without them a card cannot draw an owner, a
        # progress count or a blocked flag — and fetching any of the three per
        # card is N+1 across an imported workspace of hundreds.
        page_rows = await task_rows(db, vis, rows)
        if not compact:
            await attach_assignees(db, page_rows)
            # WS-55 EA-12a — the agent pill, in one query for the page.
            await attach_agent_state(db, page_rows)
            # FORGE-W8 — Ready for the viewer, in one query for the page.
            # Off (`AGENT_READY_ORGS`), no key and no query.
            await attach_agent_ready(db, page_rows, user)
            # SW-23 — the Check of each row, in one query. `my_work` reads
            # `check.due`. No key while the flag is off.
            await attach_check(db, page_rows)
            await attach_relation_counts(db, page_rows, vis)
            # D-PM-38 — "↳ Parent" on every flat row, under the reader's grants.
            await attach_parent_context(db, vis, page_rows)
            # WS-39 EM-7: the milestone of each row, only while the flag is on.
            await attach_milestone(db, vis, page_rows)
            # WS-64 OP-8 — the app hides Delete where this is false.
            await attach_can_delete(db, user, page_rows, kind="task")
        # #834 — the stage of each row's status. A subproject may keep its own
        # lanes (migration 196), and the parent board knows only its own, so
        # it files a task by this stage instead of losing it.
        await attach_status_category(db, vis, page_rows)
        if with_overlay:
            # WS-64 OP-11 — the caller's own overlay, one query for the page.
            await attach_my_overlay(db, vis, page_rows)
        if compact:
            # MCP-G19c. The name of the type of each row, in one read.
            await attach_type_name(db, vis, page_rows)
            # EM-14a: the full rows carry the key for each reader.
            await attach_milestone_for_agent(db, vis, page_rows)
        counts: dict[str, int] | None = None
        categories: dict[str, str | None] | None = None
        milestones: dict[str, int] | None = None
        if with_status_counts:
            # #918. The SAME `where` and params as the row query, so the
            # visibility clause and the tenant binding are the same.
            counts = {
                str(r[0]): int(r[1])
                for r in (await db.execute(
                    text(
                        f"{walk_cte}SELECT t.status_id, count(*)"
                        f" FROM pm_tasks t{walk_join}{where}"
                        f" GROUP BY t.status_id"
                    ),
                    params,
                )).fetchall()
                if r[0] is not None
            }
            categories = await status_categories_of(db, vis, list(counts))
            milestones = await milestone_status_counts(
                db, vis, walk_cte=walk_cte, walk_join=walk_join, where=where,
                params=params,
            )
        return TaskListResponse(
            rows=page_rows, total=int(total),
            status_counts=counts, status_categories=categories,
            milestone_status_counts=milestones,
        )


#: MCP-G19a. The group axes of ``GET /projects/tasks/stats``: the SQL
#: expression of each, over the task alias ``t``, plus the join it needs.
#: ``assignee`` is the one axis that repeats a task: a task with two
#: assignees counts once under each, and a task with none counts under null.
#: ``milestone`` (WS-39 EM-14a) is dark behind ``PROJECTS_PLAN_VIEW_ORGS``. Its
#: key is ``milestone_rows.milestone_key_sql``, the value that the filter
#: ``milestone_id`` compares.
STATS_GROUP_BY: tuple[str, ...] = (
    "project", "status_category", "is_epic", "assignee", "holder", "updated_age",
    "milestone",
)
STATS_MAX_GROUPS = 2000

_STATS_JOINS: dict[str, str] = {
    "status_category": " LEFT JOIN pm_task_statuses gs ON gs.id = t.status_id",
    "is_epic": " LEFT JOIN pm_task_types gty ON gty.id = t.type_id",
    "assignee": " LEFT JOIN pm_task_assignees ga ON ga.task_id = t.id",
}


def _stats_expr(axis: str, vis: Any) -> str:
    if axis == "project":
        return "CAST(t.project_id AS text)"
    if axis == "status_category":
        return "gs.category"
    if axis == "is_epic":
        return ("(coalesce(gty.is_epic, false)"
                " OR (coalesce(gty.is_system, false) AND gty.name = 'Epic'))")
    if axis == "assignee":
        return "lower(ga.assignee)"
    if axis == "holder":
        return holder_sql()
    if axis == "milestone":
        return milestone_key_sql(vis)
    return UPDATED_AGE_SQL


@router.get("/tasks/stats")
async def task_stats(
    user: UserContext = Depends(get_current_user),
    group_by: str | None = None,
    project_id: str | None = None,
    include_subtree: bool = False,
    parent_task_id: str | None = None,
    status_id: str | None = None,
    assignee: str | None = None,
    q: str | None = None,
    status_category: str | None = None,
    tags: str | None = None,
    include_archived: bool = False,
    unheld: bool = False,
    has_parent: bool | None = None,
    is_epic: bool | None = None,
    assigned: bool | None = None,
    due_before: str | None = None,
    updated_before: str | None = None,
    updated_after: str | None = None,
    created_after: str | None = None,
    title_prefix: str | None = None,
    # WS-39 T-1. The team scope of `GET /projects/tasks`, so a count and the
    # list read the same set under a team too.
    team: str | None = None,
    # WS-39 EM-14a. The filter of `GET /projects/tasks`, on the same scope.
    milestone_id: str | None = None,
) -> dict:
    """Counts of the tasks this caller can see (MCP-G19a).

    ``total`` is the number of tasks that ``GET /projects/tasks`` returns for
    the same caller and filters. Each group count is a count of tasks, except
    under ``assignee``, where a task counts once for each assignee. The scope
    comes from :func:`_task_scope`, the one path the list also reads.
    """
    axes = [a.strip() for a in (group_by or "").split(",") if a.strip()]
    if len(axes) > 2 or len(set(axes)) != len(axes) or any(
            a not in STATS_GROUP_BY for a in axes):
        raise HTTPException(
            status_code=422,
            detail=f"group_by takes one or two of: {list(STATS_GROUP_BY)}.",
        )
    if "milestone" in axes:
        require_milestones(user)
    milestone_id = check_milestone_filter(milestone_id, user)
    if parent_task_id:
        try:
            parent_task_id = str(uuid.UUID(parent_task_id))
        except ValueError:
            raise HTTPException(
                status_code=422, detail="parent_task_id is not a valid id.",
            ) from None
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        walk_cte, walk_join, where, params = await _task_scope(
            db, user, vis,
            project_id=project_id, include_subtree=include_subtree,
            parent_task_id=parent_task_id, include_descendants=False,
            mine=False, include_triage=False, unheld=unheld,
            agent_clauses=[], agent_params={},
            filters=dict(
                status_id=status_id, status_category=status_category,
                assignee=assignee, due_before=due_before, q=q, tags=tags,
                include_archived=include_archived, has_parent=has_parent,
                is_epic=is_epic, assigned=assigned, updated_before=updated_before,
                updated_after=updated_after, created_after=created_after,
                title_prefix=title_prefix,
            ),
            team=await resolve_team_scope(db, user, vis, team),
            milestone_id=milestone_id,
        )
        total = (await db.execute(
            text(f"{walk_cte}SELECT count(*) FROM pm_tasks t{walk_join}{where}"),
            params,
        )).scalar() or 0
        groups: list[dict[str, Any]] = []
        truncated = False
        if axes:
            joins = "".join(_STATS_JOINS[a] for a in axes if a in _STATS_JOINS)
            exprs = [_stats_expr(a, vis) for a in axes]
            if "milestone" in axes:
                params["milestone_type"] = EPIC_TYPE_NAME
            select = ", ".join(f"{e} AS g{i}" for i, e in enumerate(exprs))
            keys = ", ".join(f"g{i}" for i in range(len(exprs)))
            found = (await db.execute(
                text(
                    f"{walk_cte}SELECT {select}, count(*) AS n"
                    f" FROM pm_tasks t{walk_join}{joins}{where}"
                    f" GROUP BY {keys} ORDER BY n DESC, {keys}"
                    f" LIMIT {STATS_MAX_GROUPS + 1}"
                ),
                params,
            )).fetchall()
            truncated = len(found) > STATS_MAX_GROUPS
            for row in found[:STATS_MAX_GROUPS]:
                groups.append({
                    "keys": {a: (row[i] if row[i] is None or isinstance(row[i], bool)
                                 else str(row[i])) for i, a in enumerate(axes)},
                    "count": int(row[len(axes)]),
                })
        return {"total": int(total), "group_by": axes, "groups": groups,
                "truncated": truncated}


#: The stage of each status on one page, in one read. The tenant is on the
#: read beside RLS (R5).
_STATUS_CATEGORY_SQL = (
    "SELECT s.id, s.category FROM pm_task_statuses s"
    " WHERE s.id = ANY(CAST(:ids AS uuid[]))"
    "   AND s.organization_id = CAST(:vis_org AS uuid)"
)


async def attach_status_category(db: Any, vis: Any, rows: list[dict]) -> None:
    """Stamp ``status_category`` on each row: the stage of its status.

    A status the read cannot find leaves ``None``. The client then keeps the
    row in a fallback column, never drops it.
    """
    ids = sorted({str(r["status_id"]) for r in rows if r.get("status_id")})
    found = await status_categories_of(db, vis, ids)
    for row in rows:
        row["status_category"] = found.get(str(row.get("status_id") or ""))


#: MCP-G19c. The name of each type on one page, in one read. The tenant is
#: on the read beside RLS (R5).
_TYPE_NAME_SQL = (
    "SELECT ty.id, ty.name, ty.is_system FROM pm_task_types ty"
    " WHERE ty.id = ANY(CAST(:ids AS uuid[]))"
    "   AND ty.organization_id = CAST(:vis_org AS uuid)"
)


async def attach_type_name(db: Any, vis: Any, rows: list[dict]) -> None:
    """Stamp ``type_name`` on each row: the name of its type, or ``None``.
    ``type_label`` is the word that a person reads for it (EM-6,
    ``core.type_label``).

    The member can see the task, so the member can see the name of its type.
    A row with no type, or a type the read cannot find, keeps ``None``.
    """
    ids = sorted({str(r["type_id"]) for r in rows if r.get("type_id")})
    found: dict[str, tuple[str, str]] = {}
    if ids:
        found = {
            str(r.id): (r.name, type_label(r, vis.params.get("vis_org")))
            for r in (await db.execute(
                text(_TYPE_NAME_SQL),
                {"ids": ids, "vis_org": vis.params.get("vis_org")},
            )).fetchall()
        }
    for row in rows:
        name, label = found.get(str(row.get("type_id") or ""), (None, None))
        row["type_name"], row["type_label"] = name, label


async def status_categories_of(
    db: Any, vis: Any, ids: list[str],
) -> dict[str, str | None]:
    """The stage of each status id, in one read. Unknown ids are absent."""
    if not ids:
        return {}
    return {
        str(r.id): r.category
        for r in (await db.execute(
            text(_STATUS_CATEGORY_SQL),
            {"ids": sorted(ids), "vis_org": vis.params.get("vis_org")},
        )).fetchall()
    }


@router.get("/tasks/{task_id}")
async def get_task(
    task_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        row = await load_visible_task(db, vis, task_id)
        result = await task_row(db, vis, row)
        assignees = (await db.execute(
            text(
                "SELECT assignee FROM pm_task_assignees "
                "WHERE task_id = CAST(:tid AS uuid) ORDER BY assignee"
            ),
            {"tid": task_id},
        )).fetchall()
        result["assignees"] = [r.assignee for r in assignees]
        result["time_spent_mins"] = await time_spent_mins(db, task_id)
        # WS-55 EA-12a — the agent pill on the task detail (EA12-10).
        await attach_agent_state(db, [result])
        # SW-23 — the Check, with its last run. No key while the flag is off.
        await attach_check(db, [result])
        # WS-64 OP-8 — the chat refuses before its card where this is false.
        await attach_can_delete(db, user, [result], kind="task")
        # SW-18c (G1) — the wait for review, while the flag is on and a wait
        # holds. The chat refuses before its card where `can_decide` is false.
        await attach_review_wait(db, user, row, result)
        # SP-9 — an epic rolls up EVERY descendant the reader can see. The key
        # is absent for any other task. `subtasks` (direct children) is not
        # touched. The one home of the rule is `rollup.py`.
        from gateway.routes.projects.rollup import (
            epic_rollup,
            goal_rollup,
            milestone_states,
        )

        rollup = await epic_rollup(db, vis, row)
        if rollup is not None and plan_view_allowed(vis.organization_id):
            # EM-6 — the state of the milestone and its line, in the shape of
            # the plan read. No key while PROJECTS_PLAN_VIEW_ORGS is off.
            root = str(row.id)
            rollup["state"] = (await milestone_states(db, vis, [root]))[root]
        if rollup is None:
            # WM-5 — a Goal rolls up its linked epics, in any project. No key
            # while PROJECTS_GOALS_ORGS does not hold the org.
            rollup = await goal_rollup(db, vis, row)
        if rollup is not None:
            result["rollup"] = rollup
        # WS-39 SP-5a — the open cycle of the task, for the MCP `get_task`. The
        # key is there only while PROJECTS_SPRINTS_ORGS holds the org.
        from gateway.routes.projects import cycles

        if cycles.sprints_allowed(getattr(user, "organization_id", None)):
            result["cycle"] = await cycles.task_open_cycle(db, vis, row.id)
        # SP-8a — the contract of an epic, or null (§13.3).
        result["epic_contract"] = await epic_contract_of(db, row)
        # MCP task 1095 — the email thread of a task made from an email (ids
        # only), or null. Only the mailbox owner reads it (D-EM-4). The ids
        # come from the task row, and the reader from the session.
        from gateway.routes.tasks.email_link import linked_email_of

        result["linked_email"] = await linked_email_of(
            db, getattr(row, "origin", None), actor(user).lower())
        # SW-119 — where the work is: stage, stage_since and stage_link. Dark
        # behind AGENT_MAP_ORGS, the flag of the map read.
        from gateway.routes.projects.work_stage import attach_work_stage

        await attach_work_stage(db, [result],
                                organization_id=getattr(user, "organization_id", None))
        # WS-39 EM-14a — for the MCP `get_task`: the type with the word that a
        # member reads, and the mark of `attach_milestone_for_agent`. Only for
        # an outside agent, and no key while the plan flag is off.
        if vis.agent is not None and plan_view_allowed(vis.organization_id):
            await attach_type_name(db, vis, [result])
            await attach_milestone_for_agent(db, vis, [result])
        # H-444 gap 4: for a dispatched run, a parent out of reach shows no id.
        await hide_run_parents(db, vis, [result])
        return result


#: D77 — the work actually done on a task, summed over EVERY member's timed
#: block (`pm_task_personal.actual_start` → `actual_end`). One member's
#: actuals are theirs (the overlay), but the SUM is a fact about the work,
#: which is why Projects shows it beside the shared estimate. Bound to the
#: task the caller already loaded through `load_visible_task`: the overlay
#: rows hang off that task by foreign key, and the tenant clause is on the
#: read as well as on RLS (R5), the way `MY_TASKS_FROM` carries one.
_TIME_SPENT_SQL = (
    "SELECT COALESCE(round(sum(EXTRACT(EPOCH FROM (p.actual_end - p.actual_start)))"
    " / 60.0), 0) AS mins"
    "  FROM pm_task_personal p"
    "  JOIN pm_tasks t ON t.id = p.task_id"
    "   AND t.organization_id = p.organization_id"
    " WHERE p.task_id = CAST(:tid AS uuid)"
    "   AND p.actual_start IS NOT NULL AND p.actual_end IS NOT NULL"
    "   AND p.actual_end > p.actual_start"
)


async def time_spent_mins(db: Any, task_id: str) -> int:
    """Minutes every member has timed on one task. ``0`` when nobody has."""
    row = (await db.execute(text(_TIME_SPENT_SQL), {"tid": task_id})).first()
    return int(getattr(row, "mins", 0) or 0) if row is not None else 0


# ── Writes ──────────────────────────────────────────────────────────────────

async def _store_due(db: Any, user: UserContext, values: dict[str, Any]) -> None:
    """A date-only ``due_at`` becomes local noon of the member who writes
    (``personal.stored_due``, RX-5). ``personal`` imports this module."""
    if values.get("due_at"):
        from gateway.routes.projects.personal import stored_due

        values["due_at"] = await stored_due(db, actor(user).lower(), values["due_at"])


@router.post("/tasks", status_code=201)
async def create_task(
    payload: TaskCreateIn, user: UserContext = Depends(get_current_user),
) -> dict:
    values = clean_payload(payload)
    first_assignees = check_task_values(user, values)
    project_id = values["project_id"]
    title = values["title"]
    # SP-8a. Not a column: the contract lands after the insert, in the same
    # transaction. Its rules run here, before any read. Dark: while
    # EPIC_CONTRACT_ORGS lacks the org, a body with a contract makes no task.
    raw_contract = values.pop("epic_contract", None)
    if raw_contract is not None:
        refuse_when_off(getattr(user, "organization_id", None))
    contract = (
        clean_contract(EpicContractIn.model_validate(raw_contract),
                       getattr(user, "organization_id", None))
        if raw_contract is not None else None
    )

    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        made = await create_task_in(db, user, values, first_assignees, vis=vis)
        row, assigned = made.row, made.assigned
        task_id = str(row.id)
        if contract is not None:
            # A type that is not an epic is a 422, and the raise rolls the new
            # task back. After the create, so a hidden project stays a 404.
            await assert_task_is_epic(
                db, getattr(row, "type_id", None), getattr(user, "organization_id", None))
            await save_contract(db, user, row, contract)
        result = await task_row(db, vis, row)
        if assigned is not None and assigned.members_added:
            result["members_added"] = assigned.members_added
        # The client offers to reopen the project. Additive (R6).
        home = await finished_home(db, vis, [task_id])
        if home is not None:
            result["finished_project"] = home

    await emit("pm.task.created", {
        "task_id": task_id, "project_id": str(project_id), "title": title,
    })
    if assigned is not None and assigned.added:
        await emit("pm.task.assigned", {
            "task_id": task_id, "assignees": sorted(assigned.added),
            "organization_id": str(getattr(row, "organization_id", "") or ""),
            # H-240: the member a dispatched run acts for, from the session.
            MEMBER_KEY: assigning_member(user),
        })
    # WS-57 TR-5 — `#N` and GitHub or document URLs in the new text, after
    # the commit and in a transaction of its own (`text_links.py`).
    await link_from_text(user, [(task_id, [(title, False, None), (values.get("description"), True, None)])])
    return result


@dataclass(frozen=True)
class CreatedTask:
    """What :func:`create_task_in` made: the row, and the first assignees."""

    row: Any
    assigned: Any


def check_task_values(
    user: UserContext, values: dict[str, Any], *, narrow: bool = True,
) -> set[str]:
    """The checks of a new task that need no database. Returns the first
    assignees, which are not a column.

    It sets ``title`` (trimmed), ``created_by`` and, for a signed agent,
    ``source`` on *values*. ``POST /tasks`` and the apply of a template
    (WS-39 TPL-1a) both call it before :func:`create_task_in`.

    *narrow* False skips the two body rules of a signed agent (EA-6d,
    MCP-G2). Only the apply of a template passes it: the server builds those
    values from a stored template, and the agent sent none of them. The
    agent's stamp on ``source`` and each check of :func:`create_task_in`
    still apply.
    """
    if narrow:
        # WS-55 EA-6d. A signed agent write sends only the keys of `create_task`.
        _narrow_agent_body(user, values, AGENT_CREATE_FIELDS)
        _refuse_agent_values(user, values)
    # MCP-G2. Not a column: the assignees land after the insert, below.
    first_assignees = _clean_assignees(values.pop("assignees", None) or ())
    title = str(values.get("title") or "").strip()
    if not title:
        raise HTTPException(status_code=422, detail="A task needs a title.")
    project_id = values.get("project_id")
    if not project_id:
        raise HTTPException(status_code=422, detail="A task needs a project_id.")
    validate_choice(values.get("source"), CLIENT_TASK_SOURCES, "source")
    if "check_text" in values:
        # SW-23. 422 while the Check flag is off. A blank text is no Check.
        values["check_text"] = clean_check_text(values["check_text"])
        if values["check_text"] is None:
            values.pop("check_text")
    if "goal_task_id" in values:
        # WM-5. 422 while the Goal flag is off. A null is no Goal, so it
        # passes with the flag off too, as before the column.
        if values["goal_task_id"] is None:
            values.pop("goal_task_id")
        else:
            require_goals(getattr(user, "organization_id", None))
    if getattr(user, "agent", None) is not None:
        # The task source of an agent comes from branch 0's signed context,
        # never from the body (the narrowing above refuses a body `source`).
        values["source"] = AGENT_TASK_SOURCE
    # Task 6270. A dispatched run or a sandbox call stamps `agent`, so the
    # usage report does not count its task as the member's act by hand.
    elif (stamped := acting_task_source(user, values.get("source"))) is not None:
        values["source"] = stamped
    values["title"] = title
    values["created_by"] = actor(user)
    return first_assignees


async def create_task_in(
    db: Any, user: UserContext, values: dict[str, Any],
    first_assignees: set[str], *, vis: Any = None, align: bool = True,
    task_number: int | None = None, activity_meta: dict[str, Any] | None = None,
) -> CreatedTask:
    """THE one creator of a ``pm_tasks`` row on a member's request.

    It runs in the caller's transaction. It emits nothing and links no text:
    the caller does each after the commit, or stays quiet, as the apply of a
    template does (WS-39 TPL-1a, like the importer of §6.10). *values* passed
    :func:`check_task_values` first. *vis* saves the read of the caller's
    visibility when one transaction creates many tasks. *align* False skips
    the ALN-1 check job: the apply of a template is a bulk creator, and
    ``project_alignment.md`` §5 leaves the bulk creators out, as it leaves
    out the file import. *task_number* is a number that the caller reserved
    with ``core.reserve_task_numbers`` in a short transaction of its own, as
    the file import does. Then this transaction never takes the lock of the
    counter row, so a long apply of a template does not hold up each task
    create in the space (TPL-1a repair, P1-b). *activity_meta* goes in the
    ``meta`` of the "Task created" row: the plan door writes its plan id there
    (WS-39 EM-2).
    """
    project_id = values["project_id"]
    await _store_due(db, user, values)
    if vis is None:
        vis = await resolve_visibility(db, user)
    # FOR SHARE: a concurrent move of this project to the top (a space)
    # waits for this insert (`core.load_visible_project`).
    target = await load_visible_project(
        db, vis, str(project_id), lock_share=True,
    )
    # Migration 193 and the space rule — a folder groups and a space
    # summarises. Tasks live on projects. A task filed on either would
    # sit outside every board (`core.assert_holds_tasks`).
    assert_holds_tasks(target, then="Create the task in")
    assert_project_open_for_writes(target)
    root = await root_project_id(db, str(project_id))
    values["root_project_id"] = root
    # The values pass the gate a PATCH puts them through
    # (`custom_fields.apply_values`), against the definitions of the root
    # the task is created in, in this transaction and before any write.
    # Before this the create stored the body as it came: a wrong type, an
    # option nobody defined, or a key from another project landed in the
    # row and read back as a saved value. A stated null means "no value",
    # so it leaves the column default rather than writing NULL into a
    # NOT NULL column.
    if "custom_fields" in values:
        custom = values.pop("custom_fields")
        if custom is not None:
            shaped, _ = apply_values(
                {}, custom, await load_definitions(db, root),
            )
            if shaped:
                values["custom_fields"] = shaped
    # The ROOT scopes the counter, the types and the tenant. A STATUS scopes
    # to the nearest node that owns a set, which is the root until a
    # subproject overrides it (migration 196). Two names for two questions,
    # because the bug where they diverge is silent — everything works until
    # somebody uses the feature.
    status_home = await status_owner_id(db, str(project_id))

    parent_id = values.get("parent_task_id")
    parent = (
        await load_visible_task(db, vis, str(parent_id)) if parent_id else None
    )
    _refuse_agent_parent(user, parent, str(project_id))
    # SW-16b. A fenced agent session makes a subtask only under a task inside
    # its fence. A task with no parent is always allowed.
    if parent is not None:
        await check_parent(db, user, parent.id)
    await _refuse_agent_type(db, user, values.get("type_id"), str(root))
    await assert_epic_has_no_parent(db, values.get("type_id"), parent_id)
    # WM-5. Only an epic carries a Goal, and the writer sees the Goal.
    await assert_goal_link(
        db, vis, values.get("type_id"), values.get("goal_task_id"),
    )

    # A stated status always wins. A new step with no stated status takes
    # its parent's lane through the ONE seam (D-PM-38, D79), so the
    # Projects panel, the board, both chat tools and My Tasks agree.
    # MCP-G20: a signed agent create is not one of those doors. Its tool
    # `create_task` says "leave status_id out to use the default status",
    # so an agent's subtask with no stated status starts in the default
    # lane, and never inherits an In progress parent's lane.
    if values.get("status_id"):
        status = await require_status_in_project(
            db, status_home, str(values["status_id"]),
        )
        _refuse_agent_close(user, getattr(status, "category", None),
                            refused=AGENT_CREATE_REFUSED,
                            detail=AGENT_CREATE_REFUSAL)
    elif parent is not None and getattr(user, "agent", None) is None:
        status = await parent_lane_status(db, parent, status_home)
    else:
        status = await load_default_status(db, status_home)
    values["status_id"] = str(status.id)
    values["task_number"] = (
        task_number if task_number is not None else await next_task_number(db, root)
    )
    # WS-27m — through the registry, never straight into the array. Create
    # and patch both go this way, so there is no route by which a tag enters
    # the system unregistered; that is the only thing that keeps the
    # registry's "one spelling per tag" true rather than aspirational.
    if "tags" in values:
        values["tags"] = await apply_task_tags(
            db, root, values["tags"], by=actor(user),
        )

    row = await insert_row(db, "pm_tasks", values)
    task_id = str(row.id)
    await record_activity(
        db, activity_type="system", created_by=actor(user),
        task_id=task_id, body="Task created", meta=activity_meta,
    )
    # WS-27v — the creator watches their own task, which is what keeps the
    # WS-27j author-hears-about-comments behaviour once the audience is
    # watchers ∪ assignees (migration 165 seeds the same for older tasks).
    await ensure_watchers(db, task_id, [actor(user)], by=actor(user))
    # WS-55 MCP-G2. The first assignees, in THIS transaction and through
    # the writer of `set_assignees`, so a refused assignee leaves no task.
    assigned = (
        await _write_assignees(
            db, user, task_id=task_id, project_id=str(project_id),
            wanted=first_assignees, current=set(),
        ) if first_assignees else None
    )
    # WS-ALN ALN-1 (`project_alignment.md` §5). In THIS transaction, so a
    # crash can lose neither half alone. `target` is the row of the
    # project, so a personal task (§1.2) costs no read and gets no job.
    # Fence: `test_the_seam_*` in `test_align_trigger.py`.
    if align and not getattr(target, "personal_owner", None):
        await enqueue_check(db, task_id, current_tenant(), row=row, known_team=True)
    # WS-SF SF-1 (`software_factory.md` §3.1). The vector job, in THIS
    # transaction. A bulk creator (`align` False) leaves it to the reconcile.
    # Fence: `test_task_vectors.py`.
    if align:
        await enqueue_embed(db, task_id, current_tenant(), row=row)
    return CreatedTask(row=row, assigned=assigned)


async def _check_goal_patch(
    db: Any, vis: Any, before: Any, values: dict[str, Any],
) -> None:
    """WM-5. The Goal rules of a PATCH, before any write.

    A body that sends a Goal in ``goal_task_id`` gets 422 while the flag is
    off. A null clears the link with the flag on or off, because a clear is
    the way out of a stale link. Only an epic carries a Goal. A new link
    names a Goal that the writer sees, and it replaces the old one, because
    the link is one column. A new type that is not an epic clears the link in
    the same write (:func:`core.goal_link_lost`). A Goal that epics point at
    keeps a Goal type (:func:`core.assert_goal_keeps_type`, 409), the rule
    that a move to another root keeps too.
    """
    type_after = (
        values["type_id"] if "type_id" in values else getattr(before, "type_id", None)
    )
    if "goal_task_id" in values:
        if values["goal_task_id"] is not None:
            require_goals(vis.organization_id)
            await assert_goal_link(db, vis, type_after, values["goal_task_id"])
    elif "type_id" in values and await goal_link_lost(db, before, type_after):
        values["goal_task_id"] = None
    if "type_id" in values:
        await assert_goal_keeps_type(db, vis.organization_id, before, type_after)


async def _bump_closed_runs(user: UserContext, recipients: list[str]) -> None:
    """After the commit of a task close (H-409 item 1): move the My Day of
    each member whose question bells closed with the run that the close
    ended (AP-BUG-3). An empty list does nothing."""
    if not recipients:
        return
    # Imported here: `agent_runs` imports this module.
    from gateway.routes.projects.agent_runs import bump_closed_questions

    await bump_closed_questions(user, recipients)


@router.patch("/tasks/{task_id}")
@transient_as_409
async def patch_task(
    task_id: str, payload: TaskPatchIn,
    user: UserContext = Depends(get_current_user),
    if_match: str | None = Header(None, alias="If-Match"),
    include_subtasks: bool = False,
) -> dict:
    """Update a task. A body that moves ``status_id`` is a status TRANSITION.

    Which is why the status is split out and delegated to
    ``core.apply_status_transition`` rather than written with the other columns:
    the transition owes ``completed_at`` and a timeline entry, and a PATCH that
    writes only the column would look correct in the UI while emptying the
    timeline (the CRM's finding, restated here because the shape is identical).

    D-PM-38 decision 2 (S5). ``?include_subtasks=true`` on a move INTO a
    ``done`` lane also completes every open descendant, each in its own set
    (``cascade.complete_subtree``). The default is false, so an old caller
    closes this task only. A move into ``cancelled`` never cascades: nobody
    asked to cancel the children. The reply then carries
    ``subtasks_completed`` and ``subtask_changes``, the Undo record.

    H-409 item 1 (task 748). A move into ``done`` or ``cancelled`` ends the
    task's open agent run in the same transaction, unless the run is the
    caller's own agent run (``agent_runs.end_runs_of_closed_task``). A run
    that an agent write holds at that moment refuses the lock, and
    ``transient_as_409`` answers 409 with nothing written.
    """
    values = clean_payload(payload)
    # WS-55 EA-6d. A signed agent PATCH sends only the keys of
    # `set_task_status` and `update_task`, and never the cascade.
    _narrow_agent_body(user, values, AGENT_PATCH_FIELDS,
                       include_subtasks=include_subtasks)
    _refuse_agent_values(user, values)
    validate_choice(values.get("source"), CLIENT_TASK_SOURCES, "source")
    for guarded, endpoint in (
        ("project_id", "move"), ("parent_task_id", "move"),
    ):
        if guarded in values:
            raise HTTPException(
                status_code=422,
                detail=f"Use POST /projects/tasks/{{id}}/{endpoint} to change "
                       f"'{guarded}'.",
            )
    new_status = values.pop("status_id", None)
    custom = values.pop("custom_fields", None)
    # UNDO-1 round 2. Never a column write of its own: only the transition
    # below may stamp it, and only on the crossing into a closing category.
    done_at = parse_completed_at(values.pop("completed_at", None))

    async with _tenant_session() as db:
        await _store_due(db, user, values)
        vis = await resolve_visibility(db, user)
        before = await load_visible_task(db, vis, task_id)
        # SW-16b: the write fence of an agent session, after the visibility
        # load and before any other refusal.
        await check_task(db, user, before.id)
        # ARC-2b: a field edit into an archived project is refused (409).
        await assert_task_project_open(db, before)

        # WS-27bi / D-PM-20. Checked HERE — after the visibility load, before any
        # write — so a caller who cannot see the task still gets 404 and never
        # learns from a 412 that it exists (R5: 404, never 403).
        await require_task_precondition(db, vis, before, if_match)
        # SW-23. A new Check text clears its last result, in this same write.
        check_patch_values(before, values)
        # WM-5. The Goal of an epic, after the visibility load, before a write.
        await _check_goal_patch(db, vis, before, values)

        # WS-27l. Merged against the definitions on the task's OWN root, not the
        # caller's current project: a task opened from My work can belong to a
        # project the board is not showing, and validating against the wrong
        # project's fields would refuse a perfectly good value.
        if "tags" in values:
            values["tags"] = await apply_task_tags(
                db, str(before.root_project_id), values["tags"], by=actor(user),
            )

        custom_changes: dict[str, Any] = {}
        if custom is not None:
            definitions = await load_definitions(db, str(before.root_project_id))
            merged, custom_changes = apply_values(
                from_jsonb(before.custom_fields), custom, definitions,
            )
            if custom_changes:
                values["custom_fields"] = merged

        after = before
        changed_fields: list[str] = []
        if values:
            # SP-6: a signed agent sets only a type of this project.
            await _refuse_agent_type(
                db, user, values.get("type_id"), str(before.root_project_id))
            await assert_epic_has_no_parent(
                db, values.get("type_id"), getattr(before, "parent_task_id", None),
            )
            after = await update_row(db, "pm_tasks", task_id, values)
            changes = diff_changes(before, after, _TRACKED_TASK_FIELDS)
            changed_fields = [str(c["field"]) for c in changes]
            # Folded into the SAME `field_change` entry, under namespaced keys,
            # rather than given an activity type of its own. `record_activity`
            # refuses a type the migration's CHECK does not list — the trap that
            # made every attachment upload answer 422 — and a custom field
            # changing IS a field change, so a new vocabulary word would buy a
            # migration and a second timeline shape for nothing.
            changes.extend(
                {"field": f"custom.{key}", "old": moved["from"], "new": moved["to"]}
                for key, moved in sorted(custom_changes.items())
            )
            if changes:
                # Through the ONE field_change door (WS-27w): FK ids gain their
                # labels at write time, and a same-actor consecutive
                # description edit coalesces into the prior row.
                await record_field_change(
                    db, created_by=actor(user), task_id=task_id, changes=changes,
                )
        moved = None
        cascade = None
        # WS-MCP SW-18a. A signed agent's done in a project that needs review
        # lands in the review lane of the task's set. With no such lane the
        # move goes to done, and the answer says so. A person is never
        # redirected (`agent_review.redirect_for`).
        review, new_status = await review_target(db, user, before, new_status)
        if new_status is not None and str(new_status) != str(before.status_id):
            moved = await apply_status_transition(
                db, after, str(new_status), created_by=actor(user),
                completed_at=done_at, closer=user,
            )
            # WS-55 EA-6d. Inside the transaction, so the refusal rolls the
            # whole PATCH back, the field changes too. EA-6f: an agent may
            # move a task into done, and only a cancel is refused. The
            # narrowing above refuses `include_subtasks`, so an agent's done
            # never closes a subtask.
            _refuse_agent_close(user, getattr(moved["to"], "category", None),
                                refused=AGENT_MOVE_REFUSED,
                                detail=AGENT_MOVE_REFUSAL)
            after = moved["row"]
            # In the SAME transaction as the parent's own move, so a refused
            # cascade (a set with no Done status) leaves the parent open too.
            if include_subtasks and moved["to"].category == COMPLETED_CATEGORY:
                cascade = await complete_subtree(
                    db, vis, task_id, by=actor(user),
                )

        # SW-18a. The redirect starts the wait, and any other move ends one.
        # Inside this transaction, and the row is read again for its version.
        after = await settle_review(db, user, task_id, before, review, moved, after)

        if values or moved is not None:
            # WS-27v — editing a task subscribes the editor (idempotent). Only
            # when something actually changed: a no-op PATCH is not a touch.
            await ensure_watchers(db, task_id, [actor(user)], by=actor(user))
        if "description" in values:
            # WS-27v — mention DIFFING on the description, same rule as a
            # comment edit: only the addresses this edit ADDED are notified, so
            # rewording a description that already names two colleagues pings
            # neither, and the newly delivered mentions become watchers.
            # Watchers at large deliberately hear nothing about a description
            # edit — the diffed mentions are the whole fan-out.
            added = new_mentions(
                getattr(before, "description", None), values["description"],
            )
            mentioned = await notify(
                db, recipients=added, kind="mention", task_id=task_id,
                actor_id=actor(user), excerpt=excerpt_of(values["description"]),
            )
            await ensure_watchers(
                db, task_id, mentioned["notified"], by=actor(user),
            )

        # WS-ALN ALN-1 (`project_alignment.md` §5 item 2). In THIS transaction.
        # Given `before`, `enqueue_check` does nothing unless the checked text
        # changed, so an edit of a due date costs nothing. It also reads the
        # project, because no row here says whether the task is personal.
        # Fence: `test_align_trigger.py`.
        await enqueue_check(db, task_id, current_tenant(), row=after, before=before)
        # WS-SF SF-1. Given `before`, nothing happens unless the title, the
        # description, the status or the type changed. Fence: `test_task_vectors.py`.
        await enqueue_embed(db, task_id, current_tenant(), row=after, before=before)
        # WS-SF SF-3b. Given `before`, nothing happens unless the checked text
        # changed. The read of the pending intake row runs only after the gate.
        # Fence: `test_alignment_findings.py`.
        await enqueue_triage(db, task_id, current_tenant(), row=after, before=before)

        result = await task_row(db, vis, after)
        # WS-55 EA-12c — the pill survives an edit. The client merges this
        # row over its copy, so a null here would erase the pill (EA12-10).
        await attach_agent_state(db, [result])
        # SW-23 — the Check survives an edit too. No key while the flag is off.
        await attach_check(db, [result])
        # SW-18a — what the review rule did with an agent's done, only when it
        # ran: the review lane and its reviewer, or the note of no lane.
        attach_review_outcome(result, review)
        # H-444 gap 4: for a dispatched run, a parent out of reach shows no id.
        await hide_run_parents(db, vis, [result])
        if include_subtasks:
            result["subtasks_completed"] = len(cascade.ids) if cascade else 0
            result["subtask_changes"] = cascade.changes if cascade else []

    await _bump_closed_runs(user, list((moved or {}).get("runs_cleared") or ()))
    # WS-MCP EOS-4. A change of the title or the description tells the open
    # run of the task. AFTER the commit, so the edit never waits on a run and
    # a run that this PATCH ended gets nothing (`agent_notices`, the note on
    # the edit notice). It writes nothing for the holder's own session, and
    # nothing while `AGENT_NOTICES_ORGS` is off. Imported here because
    # `agent_runs` imports this module.
    from gateway.routes.projects import agent_notices

    await agent_notices.notify_task_changed(user, [(task_id, changed_fields)])
    await emit("pm.task.updated", {"task_id": task_id})
    if moved is not None:
        await emit("pm.task.status_changed", {
            "task_id": task_id,
            "from": moved["from"].name, "to": moved["to"].name,
            "to_category": moved["to"].category,
        })
    if cascade is not None:
        await emit_all(cascade.events)
    # WS-57 TR-5 — the numbers and URLs this PATCH ADDS to the title or the
    # description, against `before` (`text_links.py`, rule 4). A PATCH that
    # writes neither reads nothing.
    await link_from_text(user, [(task_id, saved_texts(values, before))])
    return result


async def _cross_root_values(
    db: Any, vis: Any, task: Any, new_root: str, answers: dict[str, Any] | None,
    field_map: dict[str, str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """What a task's row owes when its ROOT changes: ``(values, dropped)``.

    Only when the root changes: definitions, types and numbers are per-root,
    so a move between two projects of one tree cannot introduce a
    requirement the task has not already satisfied, and asking again would
    be a prompt with nothing behind it.

    The custom fields go through the ONE landing seam the bulk route uses
    (`landing.land_custom_fields`): the field map is resolved here by key
    and then by name, so the client need not send one, and the caller's
    answers are merged AFTER the map, under destination keys, so a required
    field renamed between roots is answerable. Before this the answers were
    merged onto the RAW values, and `po` → `customer_po` (same name) was
    refused on this path and accepted on the bulk one. Checked BEFORE any
    value is written, so a refusal leaves the task exactly where it was.
    """
    dest_defs = await load_definitions(db, new_root)
    if field_map is None:
        source_defs = await load_definitions(db, str(task.root_project_id))
        field_map, _orphans = resolve_field_map(source_defs, dest_defs)
    landed, dropped = await land_custom_fields(
        db, vis, task, dest_root=new_root, field_map=field_map,
        dest_defs=dest_defs, answers=answers,
    )
    values: dict[str, Any] = {
        "custom_fields": landed,
        "root_project_id": new_root,
    }
    # WS-27bl. Types are root-scoped too, and this path carried `type_id`
    # across untouched until 2026-09-19 — the task then pointed at a row in
    # the OLD root's registry and its type silently stopped resolving. Same
    # helper as `/tasks/move`, so the narrow path and the mapping-aware one
    # cannot disagree about what a move does to a type.
    if getattr(task, "type_id", None):
        values["type_id"] = await remap_one_type(
            db, type_id=str(task.type_id), root_id=new_root,
        )
    # WS-39 WM-5. Only an epic carries a Goal. A type that lands as no type or
    # as a type that is not an epic clears the link in this same write, and
    # the timeline keeps the old Goal.
    await drop_lost_goal(db, task, values, dropped)
    # The number belongs to the old root's sequence and would collide in the
    # new one, so it is reallocated rather than carried. The old number is
    # recorded on the timeline by the caller — a task's human id changing
    # with no trace is how a reference in a comment stops resolving.
    values["task_number"] = await next_task_number(db, new_root)
    return values, dropped


async def move_task_in(
    db: Any, vis: Any, task: Any, payload: MoveTask, *, by: str, user: Any,
    field_map: dict[str, str] | None = None,
    activity_meta: dict[str, Any] | None = None,
) -> dict:
    """The body of ``POST /tasks/{id}/move``, inside a caller's transaction.

    Split out of the route on 2026-09-23 (WS-39 S6a) so the personal
    ``organize`` decision can move and assign a task through THIS seam rather
    than growing a second reading of what a move does. Every guard the route
    applies — privacy (D62), required custom fields (192), the assign guard —
    runs here, because this IS the route minus the session and the event.

    ``task`` is the row ``load_visible_task`` returned. ``by`` is the actor.
    Returns ``row``, the ``pm_tasks`` row after the move with its REAL root,
    beside ``crosses_root``, ``notified`` and ``skipped``. The route makes the
    wire task of it (``core.task_row``). So a carried subtask costs no read for
    a mask (task 6656). ``crosses_root`` is true when the task, or a subtask
    that it carried, took another root.

    ``field_map`` is the map the bulk move's card showed for this task's root
    (D-PM-38, S5). Absent, the automatic map for the task's own root applies,
    as it always did.

    ``user`` is the member whose authority a move to another project needs
    (D-OP-14, :func:`authority.assert_may_move_task`). It has no default, so
    each caller says it. ``None`` means "a subtask that a checked move
    carries", and only this module and ``move.py`` pass it.

    ``activity_meta`` goes in the ``meta`` of the "Task moved" row, beside the
    keys that this seam writes. The plan door writes its plan id there (WS-39
    EM-2). A carried subtask never gets it.
    """
    task_id = str(task.id)
    # ARC-2b: a move OUT of an archived project is refused too (the dest check
    # below covers a move INTO one). Every caller of this seam lands here.
    await assert_task_project_open(db, task)
    values: dict[str, Any] = {}
    #: Values that had no field in the destination (D-PM-29). Written to
    #: the timeline after the move, with their values, by `record_drops`.
    dropped: dict[str, Any] = {}
    #: D-PM-38 decision 4 — the descendants this move takes along, read and
    #: checked BEFORE any write. `None` when the caller did not ask.
    subtree: list[Any] | None = None
    #: Task 6656 (B7). The client cannot compare two roots that it cannot see,
    #: so the answer says it.
    crosses_root = False
    #: WS-ALN ALN-1. True when this move takes the task out of a personal
    #: project into a team project.
    promoted = False

    if payload.parent_task_id is not None or "parent_task_id" in payload.model_fields_set:
        new_parent = payload.parent_task_id
        if new_parent:
            parent_row = await load_visible_task(db, vis, str(new_parent))
            # WS-55 MCP-G2. An agent moves a task inside its project only. A
            # no-op for a member and for a carried subtask (`user` None).
            _refuse_agent_parent(user, parent_row, str(task.project_id))
        await assert_no_task_cycle(db, task_id, new_parent)
        await assert_epic_has_no_parent(
            db, getattr(task, "type_id", None), new_parent,
        )
        values["parent_task_id"] = new_parent

    if payload.project_id and str(payload.project_id) != str(task.project_id):
        dest = await load_visible_project(
            db, vis, str(payload.project_id), lock_share=True,
        )
        # Migration 193 and the space rule — after the visibility load, same
        # as the privacy guard below: a caller who cannot see the folder or
        # the space still gets 404.
        assert_holds_tasks(dest, then="Move the task into")
        assert_project_open_for_writes(dest)
        # Before anything is computed: a task may only move INTO a personal
        # project it already lives in. Checked after the visibility load so
        # a caller who cannot see the destination still gets 404 and never
        # learns from a 422 that it exists (R5: 404, never 403).
        left_owner = await assert_move_keeps_privacy(db, task, str(payload.project_id))
        promoted = bool(left_owner) and not getattr(dest, "personal_owner", None)
        # WS-64 OP-8 (D-OP-14). A move to another project changes who sees
        # the task, so it needs the delete authority on the task as it is.
        # After the 404 and the shape refusals, before any write.
        if user is not None:
            await assert_may_move_task(db, user, task)
        if payload.include_subtasks:
            # A 409 when any descendant is hidden, before anything is written:
            # moving only the visible ones would split the tree unseen.
            subtree = movable_subtree(await load_subtree(db, vis, task_id))
            # D62 for each subtask, BEFORE any write, and naming the subtask:
            # the recursive call below would refuse it too, but its message
            # reads as if the parent were the problem (review of #493).
            refused = await subtree_privacy_refusals(
                db, subtree, str(payload.project_id),
            )
            if refused:
                raise HTTPException(status_code=422, detail=refused[0]["reason"])
        new_root = await root_project_id(db, str(payload.project_id))
        # ⚠️ Tracked SEPARATELY from the root, because since migration 196
        # the set can change while the root does not: moving a task from a
        # subproject that overrides into a sibling that inherits stays
        # inside one space and still crosses two status sets.
        old_status_home = await status_owner_id(db, str(task.project_id))
        new_status_home = await status_owner_id(db, str(payload.project_id))
        values["project_id"] = str(payload.project_id)
        if new_status_home != old_status_home:
            values["status_id"] = await remap_one_status(
                db, status_id=str(task.status_id), owner_id=new_status_home,
            )
            # The landing lane's CATEGORY decides `completed_at`, the same
            # rule the bulk path applies (`landing.completion_correction`).
            # Without it a DONE task promoted to a board with no closing
            # lane arrived in "Backlog" with a completion date.
            values.update(completion_correction(
                task, await lane_category(db, values["status_id"]),
            ))
        crosses_root = new_root != str(task.root_project_id)
        if crosses_root:
            crossed, dropped = await _cross_root_values(
                db, vis, task, new_root, payload.custom_fields, field_map,
            )
            values.update(crossed)

    if payload.assignees is not None:
        # Promote-and-assign, in ONE transaction. `assert_assignable_here`
        # is re-run against the DESTINATION rather than the task's current
        # project, which is the whole point of allowing it here: assigning a
        # colleague is refused in a personal project, and the fix offered is
        # this very call — so the check has to see where the task is GOING.
        await assert_assignable_here(
            db,
            str(values.get("project_id", task.project_id)),
            {a.strip().lower() for a in payload.assignees if (a or "").strip()},
        )

    if not values and payload.assignees is None:
        unchanged: dict[str, Any] = {"row": task, "crosses_root": False}
        if payload.include_subtasks:
            unchanged["subtasks_moved"] = 0
            unchanged["subtask_ids"] = []
        return unchanged

    row = await update_row(db, "pm_tasks", task_id, values) if values else task
    # WS-MCP SW-18e (task 5932). A move across two status sets writes
    # `status_id` with no `apply_status_transition`. A wait that the new set
    # leaves out of its review lane ends here, with its bells, and the row is
    # read again so the answer shows no wait.
    if "status_id" in values and await end_waits_out_of_lane(db, [task_id]):
        row = await require_row(db, "pm_tasks", task_id, "Task")
    # WS-27ae / P-27 — SUBTASK MEMBERSHIP is a satellite of the PARENT, and
    # it is the one satellite that lives on the child's own row. Re-parenting
    # changes what both parents contain (`attach_relation_counts` draws
    # `{done, total}` from exactly this), and neither parent row is touched
    # by the UPDATE above.
    if "parent_task_id" in values:
        await touch_task(
            db, getattr(task, "parent_task_id", None),
            values.get("parent_task_id"),
        )
    if values:
        await record_activity(
            db, activity_type="system", created_by=by, task_id=task_id,
            body="Task moved",
            meta={**(activity_meta or {}), "from_project": str(task.project_id),
                  "from_number": getattr(task, "task_number", None)},
        )
        await record_drops(db, task_id=task_id, dropped=dropped, by=by)
    if "project_id" in values:
        # WS-39 SP-1. A task that left the node of its open cycle leaves it.
        await detach_moved_tasks(db, [task_id], by=by)

    # ── Promote-and-assign, in the SAME transaction ─────────────────────
    #
    # The whole reason this lives here rather than in a follow-up call to
    # `set_assignees`: between two calls, the move can commit and the
    # assignment fail, leaving a task promoted onto a team board and owned
    # by nobody. That is a worse state than either failure alone, and it is
    # the state a client cannot repair without knowing what it was trying to
    # do. One transaction or neither.
    notified: dict[str, list[str]] = {"notified": [], "skipped": []}
    members_added: list[dict[str, str]] = []
    if payload.assignees is not None:
        wanted = {
            a.strip().lower() for a in payload.assignees if (a or "").strip()
        }
        current = {
            r.assignee for r in (await db.execute(
                text(
                    "SELECT assignee FROM pm_task_assignees "
                    "WHERE task_id = CAST(:tid AS uuid)"
                ),
                {"tid": task_id},
            )).fetchall()
        }
        added = wanted - current
        # PJM-4 (rule 10), on the project that the task is in after the move.
        members_added = await admit_assignees(
            db, user, getattr(row, "project_id", None), added)
        for who in sorted(current - wanted):
            await db.execute(
                text(
                    "DELETE FROM pm_task_assignees "
                    "WHERE task_id = CAST(:tid AS uuid) AND assignee = :who"
                ),
                {"tid": task_id, "who": who},
            )
        for who in sorted(added):
            await db.execute(
                text(
                    "INSERT INTO pm_task_assignees "
                    "(task_id, assignee, assigned_by) "
                    "VALUES (CAST(:tid AS uuid), :who, :by) "
                    "ON CONFLICT (task_id, assignee) DO NOTHING"
                ),
                {"tid": task_id, "who": who, "by": by},
            )
        if added or (current - wanted):
            await record_activity(
                db, activity_type="assignment", created_by=by,
                task_id=task_id,
                meta={"added": sorted(added),
                      "removed": sorted(current - wanted)},
            )
        if added:
            # Inside the transaction, for `notify`'s own stated reason: an
            # assignment that committed while its notification did not is
            # the silent assignment WS-27j exists to end.
            notified = await notify(
                db, recipients=sorted(added), kind="assigned",
                task_id=task_id, actor_id=by,
            )

    # ── The subtree, in the SAME transaction (D-PM-38 decision 4) ───────
    #
    # Each descendant goes through THIS seam, one at a time, so each one gets
    # the D62 refusal, its own status remap (its set may differ from the
    # parent's), the required-field check and the drop record. A refusal on
    # any of them rolls the whole move back, parent included: no split tree.
    # The member's answers for the destination's required fields apply to
    # each, because the dialog asked once for the move. Assignees do not:
    # "who owns it" was asked about the parent.
    moved_ids: list[str] = []
    if subtree is not None:
        for child in subtree:
            if str(child.project_id) == str(payload.project_id):
                continue
            carried = await move_task_in(
                db, vis, child,
                MoveTask(
                    project_id=str(payload.project_id),
                    custom_fields=payload.custom_fields,
                ),
                by=by,
                # Carried by the checked move above (D-OP-14).
                user=None,
            )
            crosses_root = crosses_root or carried["crosses_root"]
            moved_ids.append(str(child.id))

    # WS-ALN ALN-1 (`project_alignment.md` §5 item 3). A move out of a personal
    # project is the moment a personal note becomes project work. A move that
    # stays personal, or between two team projects, enqueues nothing. Each
    # descendant comes through this seam, so each one gets its own job. On the
    # caller's session, so the move and the job commit together. Fence:
    # `test_align_trigger.py`.
    if promoted:
        await enqueue_check(db, task_id, current_tenant(), row=row, known_team=True)
    # WS-SF SF-1. A move can remap the status and the type, so each move
    # enqueues the vector job. Fence: `test_task_vectors.py`.
    await enqueue_embed(db, task_id, current_tenant(), row=row)

    result: dict[str, Any] = {
        "row": row,
        "crosses_root": crosses_root,
        "notified": notified["notified"],
        "skipped": notified["skipped"],
    }
    if members_added:
        result["members_added"] = members_added
    if payload.include_subtasks:
        result["subtasks_moved"] = len(moved_ids)
        result["subtask_ids"] = moved_ids
    return result


@router.post("/tasks/{task_id}/move")
async def move_task(
    task_id: str, payload: MoveTask,
    user: UserContext = Depends(get_current_user),
    if_match: str | None = Header(None, alias="If-Match"),
) -> dict:
    """Re-parent a task, move it to another project, or both.

    Crossing into another project re-stamps ``root_project_id`` and re-points
    the status, because statuses are per-root: carrying the old status across
    would leave the task in a lane the destination board does not render.

    The work is :func:`move_task_in`. This route only opens the session,
    checks ``If-Match`` and emits the event.

    WS-55 MCP-G2. ``If-Match`` is the version rule of the PATCH
    (``core.require_precondition``, so ``precondition_holds``). An absent
    header passes (D-PM-20), so each app call, which sends none, is
    unchanged. A signed agent move sends ``parent_task_id`` only
    (:data:`AGENT_MOVE_FIELDS`), and its new parent is in the same project.
    """
    # MCP-G2. The keys the caller SENT, so a stated `include_subtasks: false`
    # is refused too. A no-op for a member.
    _narrow_agent_body(user, dict.fromkeys(payload.model_fields_set),
                       AGENT_MOVE_FIELDS)
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        task = await load_visible_task(db, vis, task_id)
        # SW-16b: the task and its new parent are inside the write fence. A
        # null parent counts as outside. A hidden parent stays a 404.
        await check_task(db, user, task.id)
        if "parent_task_id" in payload.model_fields_set:
            await check_parent(db, user, payload.parent_task_id, vis=vis)
        # After the visibility load, before any write: a caller who cannot
        # see the task gets 404 and never learns from a 412 that it exists.
        await require_task_precondition(db, vis, task, if_match)
        moved = await move_task_in(
            db, vis, task, payload, by=actor(user), user=user,
        )
        result = {**await task_row(db, vis, moved.pop("row")), **moved}
        await attach_agent_state(db, [result])
        if str(result.get("project_id")) != str(task.project_id):
            home = await finished_home(db, vis, [task_id])
            if home is not None:
                result["finished_project"] = home

    await emit("pm.task.moved", {"task_id": task_id})
    # D-PM-38 — one event per task the move took along, like the bulk move.
    for child_id in result.get("subtask_ids", []):
        await emit("pm.task.moved", {"task_id": child_id})
    return result


#: The most subtask ids that one delete names (D-OP-10). ``all`` has no such
#: cap, because the server finds that set itself.
MAX_DELETE_IDS = 1_000
#: The most ids ``DELETE /tasks/{id}`` takes in its query string. A longer
#: list overruns the header limit, so the caller sends ``delete_all_subtasks``.
MAX_QUERY_DELETE_IDS = 200
#: 422: an id of the set is not a descendant that the caller can see.
#: Nothing changes. A hidden id gets the same code as a wrong id, so the code
#: says nothing about a hidden task.
SUBTASK_NOT_BELOW = "subtask_not_below"


def clean_task_ids(ids: Any) -> frozenset[str]:
    """The ids as canonical UUID strings, or 422 for a value that is not one."""
    out: set[str] = set()
    for raw in ids:
        try:
            out.add(str(uuid.UUID(str(raw))))
        except ValueError:
            raise HTTPException(
                status_code=422, detail="A subtask id is not a task id.",
            ) from None
    if len(out) > MAX_DELETE_IDS:
        raise HTTPException(
            status_code=422, detail=f"At most {MAX_DELETE_IDS} subtask ids in one delete.",
        )
    return frozenset(out)


def kept_parents(
    tree: dict[str, str], task_id: str, grandparent: str | None, gone: frozenset[str],
) -> dict[str, str | None]:
    """The new parent of each KEPT descendant whose parent is deleted.

    It is the nearest ancestor that survives. When no ancestor below the
    task survives, it is the task's own parent, *grandparent* (D-PM-38,
    generalised by D-OP-10). A kept descendant whose parent survives does
    not move.
    """
    dead = gone | {task_id}
    moves: dict[str, str | None] = {}
    for kid, parent in tree.items():
        if kid in dead or parent not in dead:
            continue
        up = parent
        # Each step goes one level up inside the tree, so the walk ends after
        # at most `len(tree)` steps. The cap holds even on a bad row.
        for _ in range(len(tree) + 1):
            if up not in dead or up == task_id:
                break
            up = tree.get(up, task_id)
        moves[kid] = grandparent if up in dead else up
    return moves


async def delete_task_in(
    db: Any, doomed: Any, *, vis: Any = None,
    delete_ids: frozenset[str] = frozenset(), delete_all: bool = False,
) -> DeleteResponse:
    """The body of ``DELETE /tasks/{id}``, inside a caller's transaction.

    Split out on 2026-09-24 (WS-39 S6g) so My Tasks' purge
    (``DELETE /projects/my/tasks/{id}``) can refuse a task outside the
    member's personal tree and delete in the SAME transaction as that check.
    ``doomed`` is the row ``load_visible_task`` returned. The caller emits
    one ``pm.task.deleted`` for the task and one for each id of
    ``subtask_ids`` on the result.

    *delete_ids* and *delete_all* (D-OP-10, owner 2026-10-23). The
    descendants, at any depth, that go with the task. *delete_all* takes
    every descendant that *vis* can see. Each id of *delete_ids* must be a
    descendant that *vis* can see, or the call is 422 and nothing changes.
    A hidden descendant is never deleted. It is kept, as each descendant
    not in the set is. A kept one whose parent goes moves up to its nearest
    surviving ancestor, or to the task's own parent when none below the task
    survives (:func:`kept_parents`). ``subtasks_kept_hidden`` counts the
    hidden ones, with no title. A descendant in an archived project is never
    deleted either (ARC-2b): *delete_all* keeps it, and a list that names it
    is 409. Each row goes through a plain ``DELETE``, so
    the trigger of migration 168 writes one tombstone for each. With neither
    argument the rule is D-PM-38, the rule before D-OP-10.
    """
    task_id = str(doomed.id)
    removed: list[str] = []
    hidden = 0
    if delete_ids or delete_all:
        if vis is None:
            # A caller that names subtasks must say who can see them. Fail
            # closed, and never read "no visibility" as "sees everything".
            raise ValueError("delete_task_in needs vis to delete subtasks")
        # One seam (cascade.load_subtree): the whole subtree, each row with
        # `visible`, through the caller's visibility and the agent's pins.
        rows = await load_subtree(db, vis, task_id)
        tree = {str(r.id): str(r.parent_task_id) for r in rows}
        seen = frozenset(str(r.id) for r in rows if r.visible)
        hidden = len(tree) - len(seen)
        if delete_all:
            ids = seen
        else:
            ids = clean_task_ids(delete_ids)
            if ids - seen:
                raise HTTPException(status_code=422, detail=SUBTASK_NOT_BELOW)
        # ARC-2b (`one_projects_app.md` §9b.6 rule 2). A subtask in an
        # archived project is never deleted. `delete_all` keeps it, as it keeps
        # a hidden one, and it moves up with the other kept rows below. A
        # list that names it is refused before any write. `seen` stays as it
        # is, so `subtasks_kept_hidden` counts only the hidden ones.
        filed_projects: dict[str, bool] = {}
        filed: set[str] = set()
        for r in rows:
            if str(r.id) in ids and await in_archived_project(db, r, filed_projects):
                filed.add(str(r.id))
        if filed:
            if not delete_all:
                raise HTTPException(status_code=409, detail=ARCHIVED_PROJECT_REFUSAL)
            ids = ids - filed
        # The grandparent is read from the database, for the reason that
        # `lift_subtasks_to_grandparent` gives.
        row = (await db.execute(
            text("SELECT parent_task_id FROM pm_tasks WHERE id = CAST(:tid AS uuid)"),
            {"tid": task_id},
        )).fetchone()
        grand = getattr(row, "parent_task_id", None) if row is not None else None
        moves = kept_parents(tree, task_id, str(grand) if grand else None, ids)
        # The moves go BEFORE the deletes. The FK's SET NULL would otherwise
        # make each kept row top-level first.
        for kid, parent in moves.items():
            # WS-55 MCP-G7: stamped here, so the trigger sees the parent
            # change and moves `fields_at`. The touch below comes second.
            await db.execute(
                text("UPDATE pm_tasks SET parent_task_id = CAST(:p AS uuid),"
                     " updated_at = now() WHERE id = CAST(:k AS uuid)"),
                {"p": parent, "k": kid},
            )
        children = list(moves)
        removed = sorted(ids)
        if removed:
            await db.execute(
                text("DELETE FROM pm_tasks WHERE id = ANY(CAST(:ids AS uuid[]))"),
                {"ids": removed},
            )
    else:
        # D-PM-38 (B10) — the subtasks move UP ONE LEVEL, to this task's own
        # parent, before the row goes. The FK's SET NULL would make them
        # top-level, which is two levels for a subtask of a subtask. In the
        # same transaction as the delete, so a failure leaves both as they were.
        #
        # WS-27ae / P-27 — the moved ids come back from the UPDATE, because
        # their `parent_task_id` changed and `updated_at` did not. Without the
        # bump below, a promoted subtask is an edit no delta client can see.
        children = await lift_subtasks_to_grandparent(db, task_id)
    promoted = len(children)
    activities = await count_where(db, "pm_activities", "task_id", task_id)
    assignees = (await db.execute(
        text(
            "SELECT count(*) FROM pm_task_assignees "
            "WHERE task_id = CAST(:tid AS uuid)"
        ),
        {"tid": task_id},
    )).scalar() or 0
    links = (await db.execute(
        text(
            "SELECT count(*) FROM pm_task_links "
            "WHERE source_task_id = CAST(:tid AS uuid) "
            "   OR target_task_id = CAST(:tid AS uuid)"
        ),
        {"tid": task_id},
    )).scalar() or 0

    await db.execute(
        text("DELETE FROM pm_tasks WHERE id = CAST(:tid AS uuid)"),
        {"tid": task_id},
    )
    # The tombstone itself is written by migration 168's AFTER DELETE
    # trigger, NOT here — `pm_projects` CASCADEs to `pm_tasks`, so a
    # statement in this function would have recorded the one deletion path
    # that has an endpoint and silently missed the one that takes hundreds
    # of tasks at once. What this function still owes is the bump on the
    # rows the delete CHANGED but did not remove.
    await touch_task(db, getattr(doomed, "parent_task_id", None), *children)
    out = DeleteResponse(
        deleted=task_id,
        cascaded={
            "activities": int(activities),
            "assignees": int(assignees),
            "links": int(links),
            "subtasks_promoted": int(promoted),
            "subtasks_deleted": len(removed),
            "subtasks_kept_hidden": int(hidden),
        },
    )
    out._subtask_ids.extend(removed)
    return out


@router.get("/tasks/{task_id}/subtree")
async def task_subtree(
    task_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """The subtasks that the delete dialog and the chat card offer (D-OP-10).

    Every descendant the caller can see, at any depth, top down, archived
    ones included. ``hidden`` counts the ones the caller cannot see, with no
    title, because a delete keeps them (``delete_task_in``). One read through
    ``cascade.load_subtree``, so it shows the set that ``delete_all`` takes,
    with one exception (ARC-2b): ``delete_all`` keeps a subtask in an
    archived project, and a list that names one is 409. This read still
    shows such a subtask, with no mark (ARC-2c follow-up).
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await load_visible_task(db, vis, task_id)
        rows = await load_subtree(db, vis, task_id)
    shown = [r for r in rows if r.visible]
    return {
        "task_id": task_id,
        "subtasks": [
            {
                "id": str(r.id),
                "parent_task_id": str(r.parent_task_id) if r.parent_task_id else None,
                "title": r.title,
                "status_name": r.status_name,
                "status_category": r.status_category,
                "archived": getattr(r, "archived_at", None) is not None,
            }
            for r in shown
        ],
        "hidden": len(rows) - len(shown),
    }


@router.delete("/tasks/{task_id}")
@transient_as_409
async def delete_task(
    task_id: str, user: UserContext = Depends(get_current_user),
    delete_subtask_ids: list[str] = Query(default=[]),
    delete_all_subtasks: bool = Query(default=False),
) -> DeleteResponse:
    """Delete a task, and say what went with it.

    Subtasks are **promoted, not destroyed**. D-PM-38 moves them up ONE
    level, to this task's own parent, before the delete. The FK's SET NULL
    alone would make a subtask of a subtask top-level. So the reported
    ``subtasks_promoted`` count is not a cascade but its opposite, and is
    named accordingly. Reporting it as "deleted" would be
    the exact class of lie the N8 purge shipped: a count that reassures in the
    wrong direction.

    ``?delete_subtask_ids=<id>``, once for each id (D-OP-10), names the
    descendants that go with the task. A query and not a body, because a
    DELETE in this package takes no body. The default is none, so D-PM-38
    holds. ``subtasks_deleted`` counts the ids that went. Each id must be a
    descendant the member can see, or the call is 422 ``subtask_not_below``.
    ``?delete_all_subtasks=true`` takes every subtask the member can see,
    with no id list, because a long list overruns the URL. A list is at most
    ``MAX_QUERY_DELETE_IDS`` ids. One ``pm.task.deleted`` goes out for the
    task and one for each subtask.

    The work is :func:`delete_task_in`. This route opens the session, loads
    the task through the caller's visibility and emits the event.
    """
    # A direct call, as most tests of this package make, gets the `Query`
    # object itself, so only a list counts (the reason `require_precondition`
    # gives for `If-Match`).
    ids = clean_task_ids(delete_subtask_ids if isinstance(delete_subtask_ids, list) else [])
    if len(ids) > MAX_QUERY_DELETE_IDS:
        raise HTTPException(
            status_code=422,
            detail=f"Pick up to {MAX_QUERY_DELETE_IDS} subtasks, or choose Delete all.",
        )
    take_all = delete_all_subtasks is True
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        doomed = await load_visible_task(db, vis, task_id)
        await assert_task_project_open(db, doomed)
        # WS-64 OP-8 (D-OP-12). Checked on the task the member names. The
        # subtasks that go with it follow that one check.
        await assert_may_delete_task(db, user, doomed)
        result = await delete_task_in(
            db, doomed, vis=vis, delete_ids=frozenset() if take_all else ids,
            delete_all=take_all,
        )

    for gone in (task_id, *result.subtask_ids):
        await emit("pm.task.deleted", {"task_id": gone})
    return result


# ── The delete of an agent, with the member's yes (WS-55 EA-6h, EA3-51) ─────

#: The coded refusals of ``agent-delete``. The MCP edge maps each one to a
#: fixed text, and never shows the detail itself.
#: 403: the member's switch "Let my AI agents delete tasks" is off.
AGENT_DELETE_OFF = "agent_delete_off"
#: 409: the task changed after the agent read it.
AGENT_DELETE_STALE = "agent_delete_stale"
#: 409: ``confirm_title`` is not the exact current title.
AGENT_DELETE_TITLE = "agent_delete_title"

#: The longest ``confirm_title``. The edge takes the same cap.
AGENT_DELETE_TITLE_MAX = 2_000


class AgentDeleteIn(BaseModel):
    """``POST /projects/tasks/{id}/agent-delete`` (EA-6h). The agent sends
    the version and the title that it read, so it must read the task and
    name it (EA3-51 layer 3)."""

    model_config = ConfigDict(extra="forbid")

    expected_version: str = Field(min_length=1, max_length=64)
    confirm_title: str = Field(min_length=1, max_length=AGENT_DELETE_TITLE_MAX)
    #: The member's answer (D-OP-10). Required, with no default: the agent
    #: lists the subtasks to the person and passes what they chose. ``none``
    #: keeps every one, ``all`` deletes the whole subtree, and a list names
    #: the ids that go.
    subtasks_to_delete: Literal["none", "all"] | Annotated[
        list[str], Field(max_length=MAX_DELETE_IDS)]


def _agent_delete_via(user: UserContext) -> str:
    """The ``mcp:<slug>`` stamp of the signed agent caller, or 403.

    A member deletes with ``DELETE /projects/tasks/{id}``. This route is the
    agent's only, and it needs ``projects:write`` (branch 0 checks it too).
    """
    agent = getattr(user, "agent", None)
    if agent is None:
        raise HTTPException(
            status_code=403,
            detail=branded("Only an agent uses this route. A member deletes a task in Metorite."),
        )
    via = str(getattr(agent, "actor_via", "") or "")
    if not (via.startswith("mcp:") and ACTOR_VIA_PATTERN.fullmatch(via)):
        raise HTTPException(status_code=403, detail="This agent connection has no client stamp.")
    if PROJECTS_WRITE not in tuple(getattr(agent, "scopes", ()) or ()):
        raise HTTPException(status_code=403, detail="This connection may not write.")
    return via


@router.post("/tasks/{task_id}/agent-delete")
@transient_as_409
async def agent_delete_task(
    task_id: str, payload: AgentDeleteIn,
    user: UserContext = Depends(get_current_user),
) -> DeleteResponse:
    """An MCP agent deletes one task, after the member said yes (EA3-51).

    The four layers of EA3-51. (1) The member's switch, read here in the
    transaction of the delete: off answers 403 ``agent_delete_off``. (2) The
    tool's ``destructiveHint`` and its text, at the edge. (3) The task row,
    locked: a version other than ``updated_at`` or a title other than the
    exact current title answers 409, and nothing changes. (4) The delete goes
    through :func:`delete_task_in`, the one core, and the trigger of
    migration 168 writes each tombstone. ``subtasks_to_delete`` is the
    member's answer (D-OP-10). ``all`` takes each descendant that the member
    can see through the connection's pins, and keeps each hidden one. An id
    that is not such a descendant is 422 ``subtask_not_below``, and nothing
    changes.

    A task outside the member's visibility, or the connection's pins, is 404.
    One ``pm.task.deleted`` goes out for the task and one for each deleted
    subtask, after the commit. Each carries the client stamp as ``via``.
    """
    via = _agent_delete_via(user)
    try:
        task_id = str(uuid.UUID(task_id))
    except ValueError:
        raise HTTPException(status_code=404, detail="Task not found") from None
    expected = parse_precondition(payload.expected_version)
    from gateway.routes.admin.agent_access_switch import delete_enabled

    async with _tenant_session() as db:
        if not await delete_enabled(db, getattr(user, "email", None) or ""):
            raise HTTPException(status_code=403, detail=AGENT_DELETE_OFF)
        vis = await resolve_visibility(db, user)
        visible = await load_visible_task(db, vis, task_id)
        # SW-16b: the write fence, after the visibility load.
        await check_task(db, user, visible.id)
        await assert_task_project_open(db, visible)
        # The lock holds the row until the delete commits, so a member's edit
        # cannot land between the two checks and the delete.
        doomed = await lock_task(db, task_id)
        # WS-64 OP-8 (D-OP-12). The member's own authority, the rule of the
        # app route. The edge maps this 403 to the same sentence.
        await assert_may_delete_task(db, user, doomed)
        # MCP-G7: the ONE place that keeps strict equality, on purpose. A
        # delete is one-way, and `fields_at` does not see a subtask moved under
        # this task (`/move` bumps only the parent), a My Tasks step or a
        # merge into it. So with `subtasks_to_delete: all`, the fields rule
        # could delete a subtree the member never saw. Any change after the
        # read, a comment too, makes the member's yes stale.
        # Fence: H2b and H2c of `test_mcp_edge_delete.py` (mutation D30).
        if doomed.updated_at != expected:
            raise HTTPException(status_code=409, detail=AGENT_DELETE_STALE)
        if doomed.title != payload.confirm_title:
            raise HTTPException(status_code=409, detail=AGENT_DELETE_TITLE)
        # `vis` carries the agent's pins (`core._narrow_for_agent`), so a
        # descendant outside them reads as hidden and stays.
        choice = payload.subtasks_to_delete
        result = await delete_task_in(
            db, doomed, vis=vis, delete_all=choice == "all",
            delete_ids=frozenset() if isinstance(choice, str) else clean_task_ids(choice),
        )

    _log.info("projects.task.agent_deleted", task_id=task_id, via=via,
              subtasks_deleted=len(result.subtask_ids),
              subtasks_kept_hidden=result.cascaded.get("subtasks_kept_hidden", 0),
              connection_id=str(getattr(user.agent, "connection_id", "")))
    for gone in (task_id, *result.subtask_ids):
        await emit("pm.task.deleted", {"task_id": gone, "via": via})
    return result


# ── Archive (WS-27w item 1) ─────────────────────────────────────────────────


@dataclass(frozen=True)
class ArchiveOutcome:
    """What :func:`archive_task_in` did, for the reply and the events that
    the caller emits after its commit."""

    #: The task row, with its agent pill.
    row: dict
    #: True when the task was on the shelf before, so nothing was written.
    was_archived: bool
    #: The subtree that ``include_subtasks`` shelved, or ``None``.
    cascade: Any | None
    #: H-409 item 1: the members whose question bells closed with the run
    #: that the archive ended. The caller moves their My Day after its commit.
    runs_cleared: tuple[str, ...] = ()


async def archive_task_in(
    db: Any, vis: Any, task: Any, user: UserContext, *, include_subtasks: bool,
    end_runs: bool = False,
) -> ArchiveOutcome:
    """The ONE core of an archive, inside the caller's transaction.

    Two callers: :func:`archive_task`, and the archive approval of WS-55
    EA-6g (``agent_runs.approve_task_archive``, EA3-40), which writes the
    member's answer in the same transaction. *task* is a row that the caller
    loaded through ``load_visible_task``. ``include_subtasks`` has no
    default, so each caller says whether it shelves the subtree. The caller
    emits ``pm.task.archived`` after its commit when ``was_archived`` is
    false, and the events of ``cascade``.

    H-409 item 1 (task 748). With ``end_runs``, the archive ends each open
    agent run of the task in this transaction
    (``agent_runs.end_runs_of_closed_task``). :func:`archive_task` passes it.
    The approval does not, because it closes its own run itself
    (``close_archived_run``).
    """
    task_id = str(task.id)
    status = await require_row(
        db, "pm_task_statuses", str(task.status_id), "Status",
    )
    was_archived = getattr(task, "archived_at", None) is not None
    row = task
    # Already archived — idempotent, the double-click answer. The
    # subtasks are still asked about, so a second click with the box
    # ticked shelves children the first click left out.
    if not was_archived:
        row = await update_row(
            db, "pm_tasks", task_id, {"archived_at": now()},
        )
        # WS-SF SF-1. An archive closes the vector row (its 90 days start).
        # Fence: `test_task_vectors.py`.
        await enqueue_embed(db, task_id, current_tenant(), row=row)
        await record_activity(
            db, activity_type="system", created_by=actor(user),
            task_id=task_id,
            # Names the lane, because the status no longer implies the
            # outcome. See `archive_note`.
            body=archive_note(
                getattr(status, "name", None),
                str(getattr(status, "category", "") or ""),
            ),
        )
    runs_cleared: list[str] = []
    if end_runs and not was_archived:
        # Imported here: `agent_runs` imports this module.
        from gateway.routes.projects.agent_runs import end_runs_of_closed_task

        runs_cleared = await end_runs_of_closed_task(db, task_id, "archived", user)
    cascade = (
        await archive_subtree(db, vis, task_id, by=actor(user))
        if include_subtasks else None
    )
    # WS-MCP SW-18e (task 5932). No person decides the review of an archived
    # task (both decisions refuse it), so its bell asks no more. The wait
    # stays: a restore puts the task back, and `unarchive_task` sends the
    # bell again (SW-18f). SW-18f: ONE close for the task and the subtasks it
    # shelved, in one lock order. The recipients move their My Day after the
    # commit, with the members of the closed runs.
    shelved = ([] if was_archived else [task_id]) + (cascade.ids if cascade else [])
    closed = await close_review_bells_many(db, shelved)
    runs_cleared = sorted({*runs_cleared, *closed})
    result = await task_row(db, vis, row)
    await attach_agent_state(db, [result])
    return ArchiveOutcome(result, was_archived, cascade, tuple(runs_cleared))


@router.post("/tasks/{task_id}/archive")
@transient_as_409
async def archive_task(
    task_id: str, user: UserContext = Depends(get_current_user),
    include_subtasks: bool = False,
) -> dict:
    """Archive one task, from ANY status.

    Archive is a shelf: it hides a task from the boards, lists, calendars and
    searches where it is not relevant right now, and it is reversible by
    `unarchive_task`. It is not an outcome, and it does not claim one.

    ⚠️ **This refused an open task until 2026-09-21 (P-3).** Owner ruling
    removed the guard: parking and abandoning are different acts, many
    projects have no `cancelled` lane to satisfy it with, and "never again"
    is `DELETE` now. `core.archive_note` carries the full reasoning and,
    importantly, the thing the guard was right about.

    The activity row names the lane the task sat in, because the status no
    longer implies the outcome.

    D-PM-38 decision 4 (S5). ``?include_subtasks=true`` shelves every visible
    descendant too (``cascade.archive_subtree``), and the reply carries
    ``subtasks_archived`` and ``subtask_ids``. The default is false. Unarchive
    does NOT cascade: the client's Undo restores ``subtask_ids``, which are
    exactly the tasks this call shelved.

    The work is :func:`archive_task_in`, the one core that the archive
    approval of WS-55 EA-6g calls too.

    The reply carries ``was_archived`` (WT-6a). True means the task was on
    the shelf before this call, so this call wrote nothing, and the reply's
    ``updated_at`` is the version of the earlier archive.

    H-409 item 1: the archive ends the task's open agent run in the same
    transaction. A run that an agent write holds at that moment refuses the
    lock, and ``transient_as_409`` answers 409 with nothing written.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        task = await load_visible_task(db, vis, task_id)
        await assert_task_project_open(db, task)
        outcome = await archive_task_in(
            db, vis, task, user, include_subtasks=include_subtasks, end_runs=True,
        )
        result = outcome.row
        # WT-6a: true when the task was archived before this call, which then
        # wrote nothing. Its `updated_at` is the version of THAT archive, so
        # the chat tool offers no Undo for it (`guarded.archive_task`).
        result["was_archived"] = outcome.was_archived
        cascade = outcome.cascade
        if cascade is not None:
            result["subtasks_archived"] = len(cascade.ids)
            result["subtask_ids"] = cascade.ids

    await _bump_closed_runs(user, list(outcome.runs_cleared))
    if not outcome.was_archived:
        await emit("pm.task.archived", {"task_id": task_id})
    if cascade is not None:
        await emit_all(cascade.events)
    return result


async def _reopen_after_unarchive(db: Any, row: Any, user: UserContext) -> list[str]:
    """H-409 fix rounds 1 and 2: put back the run that the archive ended. The
    marker of the close decides, in any lane: an agent that moved its own
    task to done kept its run, so an archive and an Undo bring that run
    back. It returns the members whose question bells moved. Task 5019:
    *user* is the closer, so an agent of a dead connection gets the 401."""
    status = await require_row(db, "pm_task_statuses", str(row.status_id), "Status")
    # Imported here: `agent_runs` imports this module.
    from gateway.routes.projects.agent_runs import reopen_run_of_reopened_task

    return await reopen_run_of_reopened_task(
        db, str(row.id), status_id=None,
        task_open=str(getattr(status, "category", "") or "") not in CLOSING_CATEGORIES,
        closer=user,
    )


@router.post("/tasks/{task_id}/unarchive")
@transient_as_409
async def unarchive_task(
    task_id: str, user: UserContext = Depends(get_current_user),
    if_match: str | None = Header(None, alias="If-Match"),
) -> dict:
    """Bring an archived task back onto its board.

    No category guard in this direction — restoring puts work back where
    people can see it, which is never the trap the archive guard exists to
    prevent. Without this endpoint an archive would be one-way: nothing else
    writes ``archived_at``, and the PATCH surface deliberately does not accept
    it.

    ⚠️ **No subtask cascade in this direction** (D-PM-38, S5). A child can be
    on the shelf for its own reason, and nothing on the row says whether its
    parent took it there. The client restores the exact ids an archive
    cascade reported, and nothing else.

    ``If-Match`` (one_assistant_context.md §9.4 WT-6a) is
    :func:`core.require_task_precondition`. The Undo of a chat receipt sends the version that
    the archive answered, so a change since answers 412 and restores nothing.
    An absent header passes (D-PM-20), so each app call is unchanged.

    H-409 fix round 1 (task 748). The archive ended the task's open agent
    run, so the unarchive puts that run back inside the undo window, in any
    lane (the marker decides, fix round 2; ``agent_runs.reopen_run_of_reopened_task``).
    A run that an agent write holds refuses the lock, and
    ``transient_as_409`` answers 409 with nothing written.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        task = await load_visible_task(db, vis, task_id)
        # After the visibility load, so a hidden task stays a 404 (R5).
        await require_task_precondition(db, vis, task, if_match)
        await assert_task_project_open(db, task)
        if getattr(task, "archived_at", None) is None:
            return await _with_agent_state(db, await task_row(db, vis, task))
        # ⚠️ A MERGED task loses its pointer here, and it must: migration
        # 210's `pm_tasks_merged_is_archived` refuses a row that claims to be
        # merged while off the shelf, so clearing one without the other is a
        # 500 from the driver.
        #
        # It is also the honest reading. Restoring a merged task makes it a
        # task again, so it stops redirecting. What does NOT come back is its
        # content — the comments, history and attachments moved to the task
        # it went to, and they stay there. The two `merge` activities on
        # either side are what still say where.
        merged_away = getattr(task, "merged_into_task_id", None) is not None
        row = await update_row(db, "pm_tasks", task_id, {
            "archived_at": None,
            **({"merged_into_task_id": None} if merged_away else {}),
        })
        # WS-SF SF-1. An unarchive opens the vector row again. Fence:
        # `test_task_vectors.py`.
        await enqueue_embed(db, task_id, current_tenant(), row=row)
        line = await record_activity(
            db, activity_type="system", created_by=actor(user),
            task_id=task_id,
            body=(
                "Task restored from the archive and is no longer merged"
                if merged_away
                else "Task restored from the archive"
            ),
        )
        bells = await _reopen_after_unarchive(db, row, user)
        # SW-18f (task 5946). The archive closed the review bell and kept the
        # wait. The wait asks again now, so its bell goes out again, once.
        bells = sorted({*bells, *await restore_review_bell(
            db, task_id, user=user, line=line)})
        result = await _with_agent_state(db, await task_row(db, vis, row))

    await _bump_closed_runs(user, bells)
    await emit("pm.task.unarchived", {"task_id": task_id})
    return result


# ── Assignees ───────────────────────────────────────────────────────────────

def _clean_assignees(raw: Any) -> set[str]:
    """The assignee set a body names: each non-blank entry, in lower case."""
    return {a.strip().lower() for a in raw if (a or "").strip()}


@dataclass(frozen=True)
class _Assigned:
    """What :func:`_write_assignees` changed, and whom it told."""

    added: set[str]
    removed: set[str]
    notified: dict[str, list[str]]
    #: PJM-4: the grants that the assign wrote (``authority.admit_assignees``).
    members_added: list[dict[str, str]] = field(default_factory=list)


async def _write_assignees(
    db: Any, user: UserContext, *, task_id: str, project_id: str,
    wanted: set[str], current: set[str],
) -> _Assigned:
    """Make the assignee set *wanted*, inside the caller's transaction.

    The ONE writer of a replaced set: ``set_assignees`` and, since WS-55
    MCP-G2, the first assignees of ``create_task``. The order is the one the
    claim mirrors: the assignee keys, then the timeline row (whose
    ``touch_task`` bumps the task row), then the watcher keys.

    * The personal-project guard runs before the first write, so a refusal
      leaves the set as it was. Removals are not guarded.
    * A signed agent call names at most :data:`AGENT_MAX_ASSIGNEES` people,
      and it refuses a NEW person who cannot already open the task through
      a project grant or the admin read right (:func:`_refuse_agent_assignees`).
      Both checks come before the first write (fix round 1), so an agent
      never widens who can open a task.
    * Each NEW person gets one ``assigned`` notification. A signed agent
      call writes ``via <client>`` as its excerpt (:func:`_agent_via_note`).
    * *wanted* is lower case. A stored row may not be (a legacy row, or a
      copy that ``recurrence.py`` made as it found it), so the two sides
      compare in lower case. A person whose row differs only in case stays,
      keeps the row as it is, and is neither checked nor notified again.

    The caller emits ``pm.task.assigned`` after the commit.
    """
    stored: dict[str, list[str]] = {}
    for raw in current:
        stored.setdefault(str(raw).strip().lower(), []).append(raw)
    added = wanted - set(stored)
    removed = {raw for low, raws in stored.items() if low not in wanted for raw in raws}
    if getattr(user, "agent", None) is not None and len(wanted) > AGENT_MAX_ASSIGNEES:
        raise HTTPException(
            status_code=422,
            detail=f"An agent names at most {AGENT_MAX_ASSIGNEES} assignees.",
        )

    # Requirement 5 (owner, 2026-08-26). Checked before the first write, so
    # a refused assignment leaves the set exactly as it was rather than
    # half-applied. REMOVALS are deliberately not guarded: taking somebody
    # off a task can never be the thing that strands them.
    await _assert_agent_may_assign_here(db, user, project_id, added)
    # MCP-G2 fix round 1: BEFORE the insert, so the assignee arm cannot count.
    await _refuse_agent_assignees(db, user, task_id, added)
    # PJM-4 (rule 10): a new assignee is a member first, or the write is refused.
    members_added = await admit_assignees(db, user, project_id, added)

    for who in sorted(removed):
        await db.execute(
            text(
                "DELETE FROM pm_task_assignees "
                "WHERE task_id = CAST(:tid AS uuid) AND assignee = :who"
            ),
            {"tid": task_id, "who": who},
        )
    await insert_assignees(db, task_id, added, by=actor(user))
    if added or removed:
        await record_activity(
            db, activity_type="assignment", created_by=actor(user),
            task_id=task_id,
            meta={"added": sorted(added), "removed": sorted(removed)},
        )
    # WS-27j — the notification is written INSIDE this transaction, not
    # emitted on the bus afterwards. `emit` is best-effort by construction
    # so a broken workflow can never fail a task edit; that is right for
    # agent dispatch, where a missed run is recoverable, and wrong here.
    # An assignment that committed while its notification did not is
    # exactly the silent assignment §11.2 filed.
    #
    # Only `added`: a re-assert of somebody already on the task must not
    # ping them again, the same reason the event carries added rather than
    # the whole set.
    notified = await notify(
        db, recipients=sorted(added), kind="assigned",
        task_id=task_id, actor_id=actor(user),
        excerpt=_agent_via_note(user),
    )
    # WS-27v — a newly added assignee becomes a watcher. Idempotent, and
    # only `added` for the same reason the event carries added: a re-assert
    # is not a touch. Agents are dropped inside the helper (they are
    # dispatched, never subscribed), and the rows survive a later
    # unassignment — having held the work is a reason to keep hearing.
    await ensure_watchers(db, task_id, sorted(added), by=actor(user))
    return _Assigned(added=added, removed=removed, notified=notified,
                     members_added=members_added)


@router.put("/tasks/{task_id}/assignees")
async def set_assignees(
    task_id: str, payload: AssigneesIn,
    user: UserContext = Depends(get_current_user),
    if_match: str | None = Header(None, alias="If-Match"),
) -> dict:
    """Replace a task's assignee set.

    An assignee is an email or ``agent:<name>`` — one vocabulary for both
    species (D-PM-4), which is what makes handing work to an agent the *same*
    action as handing it to a colleague rather than a parallel feature.

    The emitted ``pm.task.assigned`` event is what WS-27f keys agent dispatch
    off, so it carries the added assignees rather than the whole set: a
    re-assert of an existing assignee must not re-dispatch a run. It also
    carries the task's ``organization_id`` (WS-27aa): the sink runs with no
    request behind it, so this is the one place its tenant can come from a
    stored fact instead of an ambient binding.

    WS-55 MCP-G2. For a member, ``If-Match`` is the version rule of the
    PATCH (``precondition_holds``). For a signed agent it is strict equality
    (``core.require_exact_version``, fix round 1), checked after the read of
    the current set. An absent header passes (D-PM-20), so the app's calls
    are unchanged. The writer is :func:`_write_assignees`.

    SW-45 (review P1). An agent that adds its own member gets the scope
    check of ``claim_task`` (``claim_scope.check_claim_scope``). Outside the
    member's own apps, mode ``warn`` writes one timeline line and the answer
    has ``warning`` and ``outside_apps``. Mode ``refuse`` answers 403
    ``outside_apps`` and writes nothing. Only a task that already holds the
    session member is not checked. Another assignee is not a pass.

    LBB-2c (``engineering_practice.md`` §7b.10). An agent may send
    ``agent_label``, and the claim gate of a self-add checks the PRs of that
    label. With no label, the gate checks the PRs bound to no label, as
    before. A person's body that names a label is 422, before any read.
    """
    from gateway.routes.projects import agent_runs

    agent_call = getattr(user, "agent", None) is not None
    # LBB-2c: the display label of the agent's session, as `claim_task` reads
    # it. A person's is 422.
    label = agent_runs.agent_label_of(user, payload.agent_label)
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        task = await load_visible_task(db, vis, task_id)
        # SW-16b: the write fence, after the visibility load.
        await check_task(db, user, task.id)
        await assert_task_project_open(db, task)
        # MCP-G2. After the visibility load, so a hidden task stays a 404.
        if not agent_call:
            await require_task_precondition(db, vis, task, if_match)
        # WS-27aa / H4 — the tenant the dispatch sink will bind, read HERE:
        # inside the request's already-bound session, off the task's own
        # `organization_id` (NOT NULL since migration 161). It is a stored
        # fact about the row, never anything the caller sent (R11), and it is
        # read here because this is the last place a tenant legitimately
        # exists: `agent_dispatch.on_event` fires with no request behind it,
        # and a sink that looked the tenant up itself would have to do so on
        # an unbound session — the exact thing H4 forbids.
        task_org = str(getattr(task, "organization_id", "") or "")

        wanted = _clean_assignees(payload.assignees)
        current = {
            r.assignee for r in (await db.execute(
                text(
                    "SELECT assignee FROM pm_task_assignees "
                    "WHERE task_id = CAST(:tid AS uuid)"
                ),
                {"tid": task_id},
            )).fetchall()
        }
        if agent_call:
            # After the read of `current`: an assignment that this read saw
            # moved `updated_at` in the same commit, so it stales the token.
            await require_exact_version(db, task_id, if_match)
        # SW-45 (review P1): an agent that adds its own member holds the task
        # as a claim does. So the claim's ONE check runs here too, before any
        # write, and `refuse` has no second door. Another assignee in
        # `current` is not a pass: only the session member is.
        me = actor(user).strip().lower()
        self_add = agent_call and me in wanted and not holds_task(user, current)
        scope_note = (
            await check_claim_scope(db, user, task, current, vis)
            if self_add
            else None
        )
        # LBB-2 (engineering_practice.md §7b.2): the claim gate, right after
        # the scope check and before any write. LBB-2c (§7b.10): the label of
        # the PUT picks the bucket. With none, the PRs bound to no label.
        if self_add:
            await check_claim_gate(db, user, task_id, vis, label)
            # FORGE-12 (metorite_forge.md §9 rule B4): a self-add holds the
            # task as a claim does, so a task with an open fix order takes it
            # only from the pinned box connection. Before any write.
            from gateway.routes.projects import agent_run_starts as forge_starts

            await forge_starts.check_fix_claim(
                db, task_id, connection=agent_runs._agent_connection(user),
                organization_id=getattr(user, "organization_id", None))
        assigned = await _write_assignees(
            db, user, task_id=task_id, project_id=str(task.project_id),
            wanted=wanted, current=current,
        )
        added, removed, notified = (
            assigned.added, assigned.removed, assigned.notified)
        if scope_note is not None and me in added:
            await record_outside_claim(db, user, task_id, scope_note)

    if added:
        await emit("pm.task.assigned", {
            "task_id": task_id, "assignees": sorted(added),
            # The sink's ONLY tenant source. `agent_dispatch.on_event` refuses
            # a payload without it rather than running unbound.
            "organization_id": task_org,
            # H-240: the member the dispatched run acts for. From the
            # verified session (`user`), NEVER from `payload` (R11). An
            # outside agent, a service caller or a suspended member is "".
            MEMBER_KEY: assigning_member(user),
        })
    elif removed:
        # WS-58 MD-5a — a removal alone emits no event, and the task leaves
        # the My Day of each member removed. So the org version moves, after
        # the commit, with no new `pm.*` event: workflow triggers stay as
        # they were (my_day_feed.md §8.4 item 5).
        from gateway.routes.shell import cache as feed_cache

        await feed_cache.bump_org(task_org)
    result: dict[str, Any] = {
        "task_id": task_id,
        "assignees": sorted(wanted),
        # Named rather than swallowed: assigning somebody outside the project's
        # grant closure is a real thing to do by accident, and it leaves them
        # holding work they cannot open. Saying so is what lets the assigner
        # fix it.
        "not_notified": notified["skipped"],
    }
    if assigned.members_added:
        result["members_added"] = assigned.members_added
    # SW-45: the warning of a self-add outside the own apps, in mode `warn`.
    if scope_note is not None:
        apply_warning(result, scope_note)
    return result


# ── Claim (WS-55 EA-6b) ─────────────────────────────────────────────────────

#: The codes of a refused claim (spec `external_agent_access.md` §9.2,
#: EA3-34). Each refusal is a 422 whose detail is ``{"error": <code>,
#: "message": <text>}``. The MCP edge maps each code to a fixed text of its
#: own (``agent_edge.tools.CLAIM_TEXTS``) and never shows the message. A test
#: pins the two sets equal. FORGE-5: :data:`CLAIM_START_ORDER_REFUSED` and
#: :data:`CLAIM_START_ORDER_STOPPED` are the codes of a 409, not a 422
#: (``agent_run_starts.claim_with_order``).
#: FORGE-12: :data:`CLAIM_FIX_NEEDS_PINNED` is the code of a 403
#: (``agent_run_starts.check_fix_claim``, rule B4 of ``metorite_forge.md`` §9).
CLAIM_CLOSED = "claim_closed"
CLAIM_TRIAGE = "claim_triage"
CLAIM_ARCHIVED = "claim_archived"
CLAIM_NO_STARTED_STATUS = "claim_no_started_status"
CLAIM_START_ORDER_REFUSED = "start_order_refused"
#: Task 7348. The other 409: the run of the order was ended, or another
#: agent took it over. The edge tells the agent to stop, not to claim again.
CLAIM_START_ORDER_STOPPED = "start_order_stopped"
CLAIM_FIX_NEEDS_PINNED = FIX_NEEDS_PINNED_CONNECTION
CLAIM_REFUSALS: frozenset[str] = frozenset({
    CLAIM_CLOSED, CLAIM_TRIAGE, CLAIM_ARCHIVED, CLAIM_NO_STARTED_STATUS,
    CLAIM_START_ORDER_REFUSED, CLAIM_START_ORDER_STOPPED, CLAIM_FIX_NEEDS_PINNED,
})


#: The claim's own insert of its assignee key. It is ``core.insert_assignees``
#: with ``RETURNING``, so the claim knows which rows it wrote. The PUT keeps
#: the shared helper, which returns nothing.
_CLAIM_INSERT_SQL = (
    "INSERT INTO pm_task_assignees (task_id, assignee, assigned_by) "
    "VALUES (CAST(:tid AS uuid), :who, :by) "
    "ON CONFLICT (task_id, assignee) DO NOTHING RETURNING assignee"
)


async def _insert_claim_assignees(db: Any, task_id: str, wanted: list[str], *,
                                  by: str) -> list[str]:
    """Insert each assignee of *wanted* (lower case), and return the ones that
    this insert wrote. A key that another transaction committed first is not
    in the answer."""
    written: list[str] = []
    for who in sorted({str(w).strip().lower() for w in wanted if str(w or "").strip()}):
        row = (await db.execute(
            text(_CLAIM_INSERT_SQL), {"tid": task_id, "who": who, "by": by},
        )).fetchone()
        if row is not None:
            written.append(str(row.assignee))
    return written


def _refuse_claim(code: str, message: str,
                  prs: list[dict[str, Any]] | None = None) -> NoReturn:
    """Raise the 422 of a refused claim. Inside the transaction, so a
    refusal after a write rolls that write back. LBB-2: the claim gate
    (``claim_gate.check_claim_gate``) adds *prs*, the PRs to land first."""
    detail: dict[str, Any] = {"error": code, "message": message}
    if prs is not None:
        detail["prs"] = prs
    raise HTTPException(status_code=422, detail=detail)


class ClaimIn(BaseModel):
    """``POST /projects/tasks/{id}/claim``. The body is optional (CIV-14a).
    An agent may send ``external_link``, an https link to its session.
    SW-7b: it may also send ``agent_label``, the display name of its session,
    and a person's body that names one is 422. SW-104: ``host``, ``model``
    and ``host_kind`` name the machine and the model of the session, by the
    same rule and the same bounds as ``StartIn``. SW-107: ``dispatched_by``
    names the run that dispatched the session, by the same rule. SW-59a:
    ``role`` is the role of the session, one of ``agent_runs.AGENT_RUN_ROLES``,
    by the same rule. Display data only. The tenant and the member never come
    from this body (R5)."""

    model_config = ConfigDict(extra="forbid")

    external_link: str | None = Field(default=None, max_length=2_048)
    agent_label: str | None = Field(default=None, max_length=200)
    host: str | None = Field(default=None, max_length=200,
                             pattern=r"^[^\x00-\x1f\x7f-\x9f]+$")
    model: str | None = Field(default=None, max_length=200,
                              pattern=r"^[^\x00-\x1f\x7f-\x9f]+$")
    host_kind: Literal["computer", "server", "cloud"] | None = None
    dispatched_by: str | None = Field(
        default=None,
        pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
    role: Literal["orchestrator", "builder", "verifier", "reviewer", "merger"] | None = None
    # EOS-7: why the agent skipped a higher ready slice. Free text, at most 300
    # characters, no control character. The timeline records it as text of the
    # agent, and the edge shows it as untrusted text.
    skip_reason: str | None = Field(default=None, max_length=300,
                                    pattern=r"^[^\x00-\x1f\x7f-\x9f]+$")
    # FORGE-5 (metorite_forge.md §4.6): the id of the start order that
    # started this session. Only an agent claim reads it, and only while
    # FORGE_ORGS holds the org. The server checks the order itself: its
    # member, its task and its state (``agent_run_starts.claim_with_order``).
    start_order: str | None = Field(
        default=None,
        pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


#: EOS-7. ``meta.kind`` of the timeline row that holds a ``skip_reason``.
SKIP_REASON_KIND = "claim_skip_reason"


def skip_warning_text(number: Any, organization_id: str | None) -> str:
    """EOS-7. The fixed ``warning`` of a claim that skips a higher slice. It
    names the slice by its number and holds no user text."""
    return epic_words(
        f"The plan has a higher ready slice in this epic: task {number}."
        " This claim skips it. Claim again with skip_reason to say why.",
        organization_id)


#: SW-63 (agent_coordination.md §5.10). The most subtask ids a claim lists.
CLAIM_OPEN_SUBTASKS_MAX = 5


async def _warn_open_subtasks(
    db: Any, vis: Any, task_id: str, result: dict,
) -> None:
    """Add ``warning`` and ``open_subtasks`` to *result* of a claim (SW-63).

    An open subtask is a child that ``task_closed_sql`` does not match. Only a
    child the caller can see counts (R5, D12), so a hidden child leaks neither
    in the number nor in the ids. The text is fixed: it holds no user text. A
    leaf task gets neither key.
    """
    rows = (await db.execute(
        text(
            "SELECT s.task_id FROM ("
            " SELECT t.id AS task_id, t.created_at FROM pm_tasks t"
            " WHERE t.parent_task_id = CAST(:tid AS uuid)"
            f" AND {task_visibility_clause(vis)}) s"
            f" WHERE NOT {task_closed_sql('s')}"
            " ORDER BY s.created_at, s.task_id"
        ),
        {"tid": task_id, **vis.params},
    )).fetchall()
    if not rows:
        return
    result["warning"] = epic_words(
        f"This task has {len(rows)} open subtasks."
        " Claim the slice, not the epic.", vis.organization_id)
    result["open_subtasks"] = [
        str(r[0]) for r in rows[:CLAIM_OPEN_SUBTASKS_MAX]]


async def _skip_of_claim(db: Any, user: Any, vis: Any, task_id: str,
                         me: str) -> dict[str, Any] | None:
    """EOS-7 (agent_coordination.md SW-68a): the higher ready slice that this
    claim skips. Dark behind ``MY_WORK_PLAN_ORDER_ORGS``. Never a refusal
    (§3.10 rule 3). A claim that changed nothing does not warn."""
    if not plan_order_allowed(getattr(user, "organization_id", None)):
        return None
    return await skipped_slice(db, vis, task_id, me)


#: EOS-7. A row of this member with this body is already on the task.
_SAME_REASON_SQL = (
    "SELECT 1 FROM pm_activities"
    " WHERE task_id = CAST(:tid AS uuid) AND type = 'system'"
    "   AND created_by = :by AND body = :body AND meta->>'kind' = :kind"
    " LIMIT 1")


async def _record_skip_reason(db: Any, user: Any, task_id: str, reason: str | None,
                              note: dict[str, Any] | None, *, changed: bool) -> None:
    """EOS-7: the timeline line of a skip reason, only while plan order is on.

    The warning asks the agent to claim again with ``skip_reason``, so a claim
    that changed nothing (*changed* False) records it too. Such a claim writes
    no line that the task already has. The row holds no id of the skipped
    slice: a reader of this task may not see it (R5, D12)."""
    said = (reason or "").strip()
    if not said or not plan_order_allowed(getattr(user, "organization_id", None)):
        return
    lead = "Claim out of plan order." if note else "A claim with a reason."
    body = f"{lead} Reason: {said}"
    if not changed and (await db.execute(text(_SAME_REASON_SQL), {
            "tid": task_id, "by": actor(user), "body": body,
            "kind": SKIP_REASON_KIND})).fetchone() is not None:
        return
    await record_activity(
        db, activity_type="system", created_by=actor(user), task_id=task_id,
        body=body, meta={"kind": SKIP_REASON_KIND},
    )


def _warn_skip(result: dict[str, Any], note: dict[str, Any] | None,
               organization_id: str | None) -> None:
    """EOS-7: the skipped slice, by number, after the warnings already there."""
    if note is None:
        return
    said = result.get("warning")
    text_ = skip_warning_text(note["number"], organization_id)
    result["warning"] = f"{said} {text_}" if isinstance(said, str) and said else text_
    result["skipped_slice"] = {"task_id": note["task_id"], "number": note["number"]}


@router.post("/tasks/{task_id}/claim")
async def claim_task(
    task_id: str, payload: ClaimIn = ClaimIn(),
    user: UserContext = Depends(get_current_user),
    if_match: str | None = Header(None, alias="If-Match"),
) -> dict:
    """The caller takes the task: add them as an assignee, and start it.

    WS-55 EA-6b (spec `external_agent_access.md` §9.2, EA3-34). ONE
    transaction, with ``If-Match`` and no body. The name says that the call
    can move the status, which ``assignees/self`` hid. A member may call it
    too. Only the SW-45 scope check (``claim_scope.check_claim_scope``) reads
    ``UserContext.agent``: an agent claim of a task that does not hold the
    session member, outside the member's own apps, warns or gets 403
    ``outside_apps`` by ``AGENT_CLAIM_SCOPE_MODES``.

    * ``backlog`` or ``todo``: add the caller, keep every other assignee, and
      move the task to the first ``in_progress`` lane of its OWN status set
      (``status_owner_id``, never the root: a subproject can own its set).
    * ``in_progress``: add the caller. The status does not move.
    * ``done``, ``cancelled``, ``triage``, or an archived task: 422, and
      nothing is written. ``load_visible_task`` does not filter these, so
      this route checks.
    * No ``in_progress`` lane: 422, and the assignee write rolls back.
    * Already assigned and already started: 200, and no activity row.

    The assignee half reuses the path of ``set_assignees``: the personal
    project guard, the key insert (``_insert_claim_assignees``, the SQL of
    ``insert_assignees`` with ``RETURNING``), an ``assignment`` activity,
    ``ensure_watchers``, ``notify(kind="assigned")`` and the
    ``pm.task.assigned`` event. ``notify`` drops the actor, so a self claim
    pings nobody. ``record_activity`` stamps ``meta.via`` on both rows.

    **The lock order (fix round 3, option A).** The visibility load, then
    the assignee key, then the task row lock (``core.lock_task``), then the
    version check and the refusals, then the row writes, then the watcher
    key. That is the order of ``set_assignees``: the key before the row,
    and the watcher key after it. So the claim adds no lock order that a
    member path does not already have, and it changes no member path.

    **EA-13c (EA3-42).** Before the row lock, an agent's claim opens its
    run through ``agent_runs.open_run_for_claim`` while the runs flag is on.
    The one proven rule is the run BEFORE the task row: a run writer (a
    member's start, the archive request) takes the run and then the row for
    its comment, and O-M9 of ``test_mcp_edge_claim.py`` deadlocks when the
    claim takes the row first. The run's place against the assignee key does
    not matter, because no run writer takes an assignee key, so no cycle can
    pass through the key. The answer carries ``agent_run_id``, which is None
    for a member and with the flag off.

    **FORGE-5 (metorite_forge.md §4.6).** An agent claim may send
    ``start_order``. While ``FORGE_ORGS`` holds the org, the order must be of
    the session member and of this task, and its derived state must be
    ``taken`` or ``running``. Else the claim is 409 ``start_order_refused``.
    When the run of the caller's own order was ended or taken over, it is 409
    ``start_order_stopped``, except when the agent gave the task back and its
    job finished.
    A run that still holds the stamp of its seat then takes the caller's
    connection and session. The lock order is the run, then the order, then
    the task row. The claim only reads the order.
    """
    me = actor(user).strip().lower()
    from gateway.routes.projects import agent_run_starts as forge_starts
    from gateway.routes.projects import agent_runs

    link = agent_runs.check_run_link(payload.external_link)
    # SW-7b: the display label of the agent's session. A person's is 422.
    label = agent_runs.agent_label_of(user, payload.agent_label)
    # SW-104: its machine, its kind and its model. SW-59a: and its role.
    # A person's is 422.
    place = agent_runs.agent_place_of(user, payload.host, payload.model, payload.host_kind,
                                      payload.role)
    # SW-107: the run that dispatched it. A person's is 422.
    dispatched_by = agent_runs.dispatched_by_of(user, payload.dispatched_by)
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        # 1. The visibility load answers 404 for a task the caller cannot see.
        seen = await load_visible_task(db, vis, task_id)
        await assert_task_project_open(db, seen)
        # The tenant of the dispatch sink, read as `set_assignees` reads it.
        task_org = str(getattr(seen, "organization_id", "") or "")

        # 2. The assignee key FIRST, through the helpers and in the order of
        # `set_assignees` (fix round 3, option A): the key, then the row,
        # then the watcher key. The PUT, the merge and the bulk add take the
        # key before the row too, so the claim adds no lock order that a
        # member path does not already have. A second claim of the same
        # member waits here on the first claim's key.
        current = {
            r.assignee for r in (await db.execute(
                text(
                    "SELECT assignee FROM pm_task_assignees "
                    "WHERE task_id = CAST(:tid AS uuid)"
                ),
                {"tid": task_id},
            )).fetchall()
        }
        # SW-45: an agent claim of a task that does not hold the member,
        # outside the member's own apps, warns or is refused
        # (AGENT_CLAIM_SCOPE_MODES).
        # Before any write, so a refusal writes nothing.
        scope_note = await check_claim_scope(db, user, seen, current, vis)
        # LBB-2 (engineering_practice.md §7b.2): the claim gate. An agent
        # with an old open PR that no merger queued lands it first. Before
        # any write, and before the run opens, so a refusal writes nothing.
        await check_claim_gate(db, user, task_id, vis, label)
        wanted = sorted({me} - current)
        skip_note = await _skip_of_claim(db, user, vis, task_id, me)
        await assert_assignable_here(db, str(seen.project_id), set(wanted))
        # Final fix (review P2): `added` is the set that THIS insert wrote,
        # not the set that the read above missed. Two claims of one member
        # with no If-Match both read an empty set, and the second insert
        # writes nothing. Without RETURNING the second claim also wrote an
        # `assignment` row, answered `assigned: true` and emitted
        # `pm.task.assigned` for a row it did not write.
        added = await _insert_claim_assignees(db, task_id, wanted, by=actor(user))

        # 2b. EA-13c (EA3-42): an agent's claim opens its run while the runs
        # flag is on, through the one run writer. BEFORE the row: a run writer
        # takes the run, then the task row (its comment bumps the row), and
        # the claim keeps that order (O-M9). Its place after the key does not
        # matter: no run writer takes an assignee key. A refusal below rolls
        # the run back with the claim. None for a member.
        # FORGE-5 (§4.6): a claim with a start order first takes the run from
        # the stamp of its seat. It locks the run, then reads the order, all
        # before the task row. A refused order is 409 `start_order_refused`,
        # and the keys of step 2 roll back. With FORGE_ORGS off it does nothing.
        # FORGE-12 (§9 rule B4): with FORGE_FIX_ORGS on, a claim of a task with
        # an open fix order from a connection that reaches more than its one
        # project is 403 `fix_needs_pinned_connection`, with or without an order.
        await forge_starts.claim_with_order(db, user, str(seen.id), payload.start_order)
        run_id = await agent_runs.open_run_for_claim(db, task_id, user, link, label,
                                                    place)
        # SW-107: the run's dispatcher, read in this tenant session, so RLS
        # hides a run of another organization. A bad value drops, and the
        # claim goes on with a warning. The chain read takes no lock. The
        # UPDATE writes only the claim's own run, and its foreign key check
        # takes a KEY SHARE lock on the dispatcher row. That lock waits on a
        # delete and on a run write that holds the dispatcher row FOR UPDATE
        # (`_lock_run`). A run write locks only its own run and its task.
        # SW-108b-2: a dispatch record of the task may give the dispatcher.
        # The lock order is the own run, then KEY SHARE NOWAIT on the
        # dispatcher run, then the record FOR UPDATE, then the task row (step
        # 3). The claim never waits on the dispatcher run: a run that another
        # transaction holds gives 55P03, and the claim takes no record. A
        # lock error in the pick rolls back to its savepoint.
        dropped = await agent_runs.resolve_run_dispatcher(db, user, vis, task_id, run_id,
                                                          dispatched_by)

        # 3. The row lock, and the row as the lock read it (fix round 1).
        # Two claims serialise here, and the second one sees the new
        # `updated_at`. A PATCH to done that holds the row makes the claim
        # wait, and the claim then reads the done.
        task = await lock_task(db, task_id)
        # 4. The version, on the locked row and before any row write.
        await require_task_precondition(db, vis, task, if_match)
        # 5. The refusals. Each one raises inside the transaction, so the
        # keys of step 2 roll back and a refused claim writes nothing.
        if getattr(task, "archived_at", None) is not None:
            _refuse_claim(CLAIM_ARCHIVED, "An archived task cannot be claimed.")
        status = await require_row(
            db, "pm_task_statuses", str(task.status_id), "Status",
        )
        category = str(getattr(status, "category", "") or "")
        if category in CLOSING_CATEGORIES:
            _refuse_claim(CLAIM_CLOSED,
                          "A done or cancelled task cannot be claimed.")
        if category == TRIAGE_CATEGORY:
            _refuse_claim(CLAIM_TRIAGE,
                          "A task in triage cannot be claimed. Accept it first.")
        lane = None
        if category != STARTED_CATEGORY:
            home = await status_owner_id(db, str(task.project_id))
            try:
                lane = await load_default_status(db, home, STARTED_CATEGORY)
            except HTTPException:
                _refuse_claim(
                    CLAIM_NO_STARTED_STATUS,
                    "This project has no in progress status. Add one first.",
                )

        # 6. The writes of the row: the activity (its `touch_task` bumps the
        # locked row), then the move from the locked row.
        if added:
            await record_activity(
                db, activity_type="assignment", created_by=actor(user),
                task_id=task_id, meta={"added": added, "removed": []},
            )
        moved = None
        if lane is not None:
            moved = await apply_status_transition(
                db, task, str(lane.id), created_by=actor(user),
            )
        # SF-8b: the In progress write-back, only for a claim that moved the
        # task. A person's and an agent's claim post the same (decision B).
        # The hook asks the gate first and enqueues in a savepoint.
        if moved is not None:
            await writeback_on_claim(db, current_tenant(), task_id)

        notified = await notify(
            db, recipients=added, kind="assigned",
            task_id=task_id, actor_id=actor(user),
        )
        # The watcher key after the row, as `set_assignees` writes it. Before
        # the row it crossed a member's PATCH, which writes the row and then
        # the editor's watcher key (fix round 3).
        await ensure_watchers(db, task_id, added, by=actor(user))
        # SW-45: the ONE timeline line of a claim outside the own apps. Only a
        # claim that wrote the key writes it, so a second claim adds none.
        if scope_note is not None and added:
            await record_outside_claim(db, user, task_id, scope_note)

        # EOS-7: a claim that took the key or started the task warns. A slice
        # that was already assigned counts. The reason is recorded either way.
        changed = bool(added) or moved is not None
        await _record_skip_reason(db, user, task_id, payload.skip_reason, skip_note,
                                  changed=changed)
        if not changed:
            skip_note = None

        row = await load_visible_task(db, vis, task_id)
        result = await task_row(db, vis, row)
        result["assignees"] = sorted(current | set(wanted))
        await attach_agent_state(db, [result])
        result["moved"] = moved is not None
        result["assigned"] = bool(added)
        result["not_notified"] = notified["skipped"]
        # EA-13c: the run that this claim opened or found, else None.
        result["agent_run_id"] = run_id
        # SW-64: the unread notices of the claim's own run. No key while the
        # flag is off, for a person, and for a claim that opened no run.
        if run_id is not None:
            from gateway.routes.projects import agent_notices

            notices = await agent_notices.notices_of_run_id(db, user, str(run_id))
            if notices is not None:
                result[agent_notices.NOTICES_KEY] = notices
        # SW-63: a task with open subtasks still claims. The result warns.
        await _warn_open_subtasks(db, vis, task_id, result)
        # SW-45: the warning of a claim outside the own apps, after SW-63's.
        if scope_note is not None:
            apply_warning(result, scope_note)
        _warn_skip(result, skip_note, vis.organization_id)
        # SW-107: a dropped dispatcher adds its fixed text after those warnings.
        agent_runs.warn_dispatch(result, dropped)

    if added:
        await emit("pm.task.assigned", {
            "task_id": task_id, "assignees": added,
            "organization_id": task_org,
            # H-240: the session's member, as `set_assignees` writes it.
            MEMBER_KEY: assigning_member(user),
        })
    if moved is not None:
        await emit("pm.task.updated", {"task_id": task_id})
        await emit("pm.task.status_changed", {
            "task_id": task_id,
            "from": moved["from"].name, "to": moved["to"].name,
            "to_category": moved["to"].category,
        })
    return result


# ── Links ───────────────────────────────────────────────────────────────────

def _link_note(payload: LinkIn) -> str | None:
    """The note of a link, trimmed, or None (SW-25). 422 for a note that the
    type does not take, one that is too long, and an `affects` with none."""
    note = (payload.note or "").strip() or None
    if note is not None and payload.link_type not in NOTE_TYPES:
        raise HTTPException(
            status_code=422,
            detail="Only an affects or relates_to link takes a note.")
    if note is not None and len(note) > MAX_NOTE_CHARS:
        raise HTTPException(
            status_code=422,
            detail=f"A link note holds at most {MAX_NOTE_CHARS} characters.")
    if note is None and payload.link_type == "affects":
        raise HTTPException(status_code=422, detail="An affects link needs a note.")
    return note


async def _bell_for_affects(
    db: Any, source_id: str, target_id: str, note: str | None, by: str,
) -> None:
    """The bell for a new affects note: the people of the target task (SW-25).

    The audience is the task's assignees and watchers, as a comment has it.
    ``notify`` drops the actor and every agent. A person who cannot see the
    SOURCE task too hears nothing, because the note comes from that task and
    the panel hides it from them in the same way.
    """
    audience = await task_audience(db, target_id)
    from_source = await deliverable(db, audience, source_id) if audience else []
    await notify(
        db, recipients=from_source, kind="comment", task_id=target_id,
        actor_id=by, excerpt=excerpt_of(f"Affects note: {note}"),
    )


@router.post("/tasks/{task_id}/links", status_code=201)
async def create_link(
    task_id: str, payload: LinkIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    if payload.link_type not in _LINK_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown link type '{payload.link_type}'. "
                   f"One of: {list(_LINK_TYPES)}.",
        )
    if canonical_task_id(payload.target_task_id) == canonical_task_id(task_id):
        raise HTTPException(
            status_code=422, detail="A task cannot be linked to itself.",
        )
    note = _link_note(payload)
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        source = await load_visible_task(db, vis, task_id)
        # Both ends must be visible: a link is readable from either side, so
        # accepting an unreadable target would disclose that it exists.
        target = await load_visible_task(db, vis, str(payload.target_task_id))
        # SW-16b: the owned end of the link is inside the write fence.
        await check_link(db, user, source.id, target.id, payload.link_type)
        # ARC-2b: a link writes on both ends, so both projects must be open.
        await assert_task_project_open(db, source)
        await assert_task_project_open(db, target)
        # WS-27p — the same guard `assert_no_task_cycle` has always put on
        # `parent_task_id`, finally on the edge that can actually deadlock:
        # A blocks B blocks C blocks A is a loop no human can resolve by
        # finishing something, and every walk over it runs forever.
        if payload.link_type in DIRECTED_TYPES:
            await assert_no_block_cycle(db, task_id, str(payload.target_task_id))
        # The ONE insert, shared with the links from text (TR-5): the row,
        # the `link` activity on the source and the bump of the target.
        link_id, news = await insert_task_link_row(
            db, task_id, str(payload.target_task_id), payload.link_type,
            by=actor(user), note=note,
        )
        if news and payload.link_type == "affects":
            await _bell_for_affects(
                db, task_id, str(payload.target_task_id), note, actor(user))
        return {
            "id": link_id, "source_task_id": task_id,
            "target_task_id": str(payload.target_task_id),
            "link_type": payload.link_type,
        }


@router.delete("/tasks/{task_id}/links/{link_id}")
async def delete_link(
    task_id: str, link_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        near = await load_visible_task(db, vis, task_id)
        # SW-16b: the owned end of the link is inside the write fence. The
        # read takes the far-end rule of the removal, so a hidden end is 404.
        await check_link_removal(db, user, vis, str(near.id), link_id)
        await assert_task_project_open(db, near)
        # SW-16a: a signed agent must see BOTH ends, as `create_link` requires.
        # A link that leaves its pin reads as a link that does not exist. A
        # person keeps the rule of this route: the end they see is enough.
        removed = await delete_task_link(
            db, task_id, link_id, by=actor(user),
            far_end_vis=vis if getattr(user, "agent", None) is not None else None,
        )
        if not removed:
            raise HTTPException(status_code=404, detail="Link not found")
        return {"deleted": link_id}
