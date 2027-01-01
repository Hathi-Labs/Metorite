"""Projects · tree — the project hierarchy and the grants that scope it.

Spec: ``project-docs/specs/project_management_app.md`` §4 (``tree.py`` row).

    GET    /projects/tree                        → the granted forest, nested
    GET    /projects/nodes                       → the same, flat
    POST   /projects/nodes
    GET    /projects/nodes/{id}
    PATCH  /projects/nodes/{id}
    DELETE /projects/nodes/{id}                  → what cascaded
    POST   /projects/nodes/{id}/move
    POST   /projects/nodes/{id}/convert          → a folder becomes a project
    GET    /projects/nodes/{id}/grants
    POST   /projects/nodes/{id}/grants
    DELETE /projects/nodes/{id}/grants/{grant_id}

Departments, projects and subprojects are all rows in ``pm_projects`` — a
department is simply a root project whose grant names a Center's group. The
paths say "nodes" rather than "projects" for the plain reason that
``/projects/projects/{id}`` reads like a typo; the resource is a node in one
tree.
"""

from __future__ import annotations

import dataclasses
import functools
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, Header, HTTPException, Query
from gateway.routes.projects.agent_review import close_review_bells_many, restore_review_bell
from gateway.routes.projects.authority import (
    ASSIGN_ADD_REFUSED,
    GRANT_IN_USE,
    REMOVED_REFUSED,
    assert_admin_remains,
    assert_may_add_grant,
    assert_may_archive_project,
    assert_may_change_lead,
    assert_may_convert_node,
    assert_may_delete_project,
    assert_may_move_project,
    assert_may_name_lead,
    assert_may_revoke_grant,
    assign_scope,
    attach_can_convert,
    attach_can_delete,
    attach_can_write_grants,
    got_tasks,
    grant_creator,
    grant_lead,
    grant_role,
    lock_grants,
    members_on,
    project_admins,
    project_reach,
    refuse_removed,
    removed_among,
)
from gateway.routes.projects.change_log import lookup_allowed
from gateway.routes.projects.core import (
    CLOSING_CATEGORIES,
    COMPLETED_CATEGORY,
    FINISHED_STATES,
    LIFECYCLE_FIELDS,
    NODE_KINDS,
    PROJECT_SOURCES,
    RUN_STATES,
    GrantModel,
    ProjectIn,
    ProjectModel,
    _narrow_for_agent,
    _tenant_session,
    actor,
    assert_folder_converts,
    assert_grant_group_exists,
    assert_no_project_cycle,
    assert_node_grammar,
    assert_not_archived,
    assert_project_move_keeps_privacy,
    assert_run_state_allowed,
    clean_payload,
    count_where,
    diff_changes,
    emit,
    grant_personal_owner,
    insert_row,
    is_transient,
    load_visible_project,
    node_kind,
    node_level,
    on_lists_clause,
    open_tasks_leaving,
    org_groups,
    personal_tree_owner,
    reader_day_start,
    record_activity,
    record_field_change,
    remap_task_statuses,
    require_done_status,
    require_organization,
    require_precondition,
    resolve_visibility,
    root_project_id,
    router,
    row_to_dict,
    seed_order_board,
    status_owner_id,
    task_visibility_clause,
    update_row,
    validate_choice,
    validate_grant_subject,
    validate_icon_slot,
    validate_lifecycle_settings,
    validate_work_style,
    visible_parent_ids,
    wire,
)
from gateway.routes.projects.cycles import detach_moved_tasks
from gateway.routes.projects.due_day import not_overdue_sql, overdue_sql
from gateway.routes.projects.filters import BOUND_ORG_SQL
from gateway.routes.projects.notifications import project_audience
from gateway.routes.projects.project_history import history_allowed
from gateway.routes.projects.scope import tree_facts
from gateway.routes.projects.tasks import _narrow_agent_body
from gateway.routes.projects.team_scope import TeamScope, TeamsReach, resolve_team_scope
from gateway.routes.projects.updates import latest_update, updates_allowed
from pydantic import BaseModel
from sqlalchemy import text

#: WS-55 MCP-G1 (spec ``external_agent_access.md`` §9.2). The body keys that
#: a signed agent write of a node may send, by route. The MCP edge sends no
#: other key (``create_project`` and ``update_project``), and the route
#: refuses any other key with 422 when ``UserContext.agent`` is set. So an
#: agent names no ``lead``, which is a grant write (D-OP-11), no kind, no
#: setting of a space and no source. A member's request is not narrowed.
AGENT_NODE_CREATE_FIELDS: frozenset[str] = frozenset({
    "name", "description", "parent_project_id",
})
AGENT_NODE_PATCH_FIELDS: frozenset[str] = frozenset({"name", "description", "status"})

#: WS-55 MCP-G1. The 403 of a new space from a connection with pins. A pinned
#: connection reaches its pinned projects and the nodes below them only, and
#: a new space is below none of them. The edge holds a copy, and
#: ``test_mcp_edge_projects.py`` pins the two equal.
AGENT_SPACE_PINNED = "A connection with pinned projects cannot make a new space."


def _refuse_pinned_space(user: UserContext, parent_id: object) -> None:
    """403 when a signed agent with pins makes a node with no parent (MCP-G1).

    A node under a parent passes here: the parent must be visible, and the
    visibility seam narrows it to the pins (``core._narrow_for_agent``). A
    no-op for a member and for a connection with no pins. The test reads the
    pins alone on purpose (D-EA-12, spec §10.8): a connection with only a
    left-out list reaches wide, and a new space is under no left-out mark.
    """
    agent = getattr(user, "agent", None)
    if agent is None or parent_id or not agent.pinned_projects:
        return
    raise HTTPException(status_code=403, detail=AGENT_SPACE_PINNED)


#: Fields whose change is worth a timeline entry. Deliberately not every column:
#: `updated_at` moves on every write, and a diff that always has an entry is a
#: diff nobody reads.
_TRACKED_PROJECT_FIELDS: tuple[str, ...] = (
    "name", "description", "status", "lead", "parent_project_id",
    # WS-27z — a lifecycle-policy change is exactly the edit somebody asks
    # "who turned this on, and when" about, six months later.
    "archive_after_months", "close_after_months", "timezone",
    # Migration 194 — Space Settings. A space that changed colour overnight
    # is the same "who did that" question, and the icon is how people find
    # the space in a long sidebar.
    "icon", "icon_slot",
    # WS-39 SP-3a. "Who turned on sprints here" is the same question.
    "work_style",
)


#: Migration 194 — the two Space Settings fields. Grouped because they are
#: written together by one dialog and refused together everywhere else.
IDENTITY_FIELDS: tuple[str, ...] = ("icon", "icon_slot")


def _refuse_identity_off_a_space(values: dict, level: str) -> None:
    """The icon and its hue belong to a SPACE (owner directive 2026-08-31).

    A project draws its run state in that slot and a folder draws a folder,
    so a value here would be stored and never rendered. Refused rather than
    ignored, for `assert_run_state_allowed`'s reason: a silently dropped
    field answers 200 and changes nothing.
    """
    if level == "space":
        return
    offered = [f for f in IDENTITY_FIELDS if f in values]
    if offered:
        raise HTTPException(
            status_code=422,
            detail=(
                f"{offered} belong to a space. A {level} draws its own "
                f"marker, so an icon set here would never be shown."
            ),
        )


def _refuse_lifecycle_on_child(values: dict, parent_project_id: object) -> None:
    """WS-27z — the policy is a ROOT-project setting; the subtree inherits.

    Statuses, types, custom fields and tags already work this way (root-keyed,
    subtree-wide), and the sweep acts on ``pm_tasks.root_project_id`` — so a
    value on a child row would be inert. Refusing the write keeps the inert
    case unreachable rather than merely documented.
    """
    if parent_project_id is None:
        return
    offered = [f for f in LIFECYCLE_FIELDS if f in values]
    if offered:
        raise HTTPException(
            status_code=422,
            detail=(
                f"{offered} are root-project settings — the root's lifecycle "
                f"policy governs its whole subtree. Set them on the root."
            ),
        )

async def _project_generation(db, node_id: str) -> int:
    """How many PROJECT generations sit at *node_id*, itself included.

    Folders are transparent: a folder reports its nearest project
    ancestor's count. A space is 1, a project 2, a subproject 3 — the
    numbers `assert_node_grammar` caps (migration 193).
    """
    return int((await db.execute(
        text(
            "WITH RECURSIVE anc AS ("
            "  SELECT id, parent_project_id, kind FROM pm_projects"
            "    WHERE id = CAST(:pid AS uuid)"
            "  UNION ALL"
            "  SELECT p.id, p.parent_project_id, p.kind FROM pm_projects p"
            "    JOIN anc a ON p.id = a.parent_project_id"
            ") SELECT count(*) FROM anc"
            "   WHERE coalesce(kind, 'project') = 'project'"
        ),
        {"pid": node_id},
    )).scalar() or 0)


#: WS-64 OP-11 (audit P1-4). The PROJECT generations of many nodes in one
#: read: the batch form of :func:`_project_generation`, with the same count.
#: The walk goes UP each node's ancestry over ``pm_projects``, because the
#: generation is a structural fact. A node whose parent the caller cannot
#: see is still a project or a subproject, not a space.
#:
#: AH-2 (task 5129) adds ``archived_line``: true when the node or any node
#: above it is archived. ``attach_levels`` does not read it.
_GENERATIONS_SQL = (
    "WITH RECURSIVE lineage AS ("
    "  SELECT id AS node_id, id, parent_project_id, kind, archived_at"
    "    FROM pm_projects"
    "    WHERE id = ANY(CAST(:ids AS uuid[]))"
    "  UNION ALL"
    "  SELECT l.node_id, p.id, p.parent_project_id, p.kind, p.archived_at"
    "    FROM pm_projects p"
    "    JOIN lineage l ON p.id = l.parent_project_id"
    ") SELECT node_id, count(*) FILTER ("
    "    WHERE coalesce(kind, 'project') = 'project') AS generation,"
    "  bool_or(archived_at IS NOT NULL) AS archived_line"
    "  FROM lineage GROUP BY node_id"
)


async def attach_levels(db: Any, nodes: list[dict[str, Any]]) -> None:
    """Stamp ``level`` on each node, by the one rule ``core.node_level``.

    One read for every node. A node the read does not answer keeps
    ``level`` null: the client then falls back to the kind, as before.
    """
    ids = [str(n["id"]) for n in nodes if n.get("id")]
    gens: dict[str, int] = {}
    if ids:
        rows = (await db.execute(text(_GENERATIONS_SQL), {"ids": ids})).fetchall()
        gens = {str(r.node_id): int(r.generation or 0) for r in rows}
    for node in nodes:
        gen = gens.get(str(node.get("id")))
        node["level"] = (
            None if gen is None else node_level(node_kind(node.get("kind")), gen)
        )


async def attach_parent_hidden(
    db: Any, vis: Any, nodes: list[dict[str, Any]],
    *, known: Iterable[str] = (),
) -> None:
    """Stamp the hidden flags of each node, and null the id of a hidden node.

    True when the node has a parent that the caller may not see. A node that
    draws at the top because its parent is hidden is not a root, and the
    clients read this flag to know it (task 3852, slice 1). Such a node then
    gets ``parent_project_id: null`` (task 3885, slice 2): a hidden space is
    never named, also by its id (``project_management_app.md`` §14.9 rule 4).
    The flag is the one fact left. Each route that returns a node row passes
    it here. Two reads build their own rows and hide the id the same way:
    the tops of ``teams.py`` and the project rows of
    :func:`portfolio_project_rows`.

    ``archived_root_id`` follows the same rule (task 6484, row HP-3a). It names
    the node whose archive filed this one. When the caller may not see that
    node, the id goes null and ``archived_root_hidden`` is true. A null id
    alone says nothing, because the foreign key is ``SET NULL``. The two flags
    are independent: a visible parent can sit under a hidden archive root. A
    node that was archived by itself names itself, so it is never hidden.

    ⚠️ "Not in the drawn set" is NOT "hidden". ``_visible_projects`` leaves
    out the personal rows, so a team node under the member's OWN personal
    root draws at the top with a parent that the member sees (migration
    297). Only ``Visibility.project_clause`` decides. *known* holds ids that
    that clause already returned in this request, so their children need no
    read. One read for the rest of both ids, and none when nothing is left.
    """
    seen = {str(k) for k in known}
    above = {
        str(n["parent_project_id"]) for n in nodes
        if n.get("parent_project_id")
    } | {
        str(n["archived_root_id"]) for n in nodes
        if n.get("archived_root_id")
        and str(n["archived_root_id"]) != str(n.get("id"))
    }
    seen |= await visible_parent_ids(db, vis, above - seen)
    for node in nodes:
        parent = node.get("parent_project_id")
        node["parent_hidden"] = bool(parent) and str(parent) not in seen
        if node["parent_hidden"]:
            node["parent_project_id"] = None
        filed_by = node.get("archived_root_id")
        node["archived_root_hidden"] = (
            bool(filed_by) and str(filed_by) != str(node.get("id"))
            and str(filed_by) not in seen
        )
        if node["archived_root_hidden"]:
            node["archived_root_id"] = None


async def require_node_precondition(
    db: Any, vis: Any, row: Any, if_match: str | None,
) -> None:
    """``core.require_precondition`` for a node (task 3885).

    The 412 body carries the node as it is now, in ``current``. That row then
    has the hidden flags and no id of a hidden parent or archive root, as each
    node read has.
    The visibility read runs on the 412 path only, so a write that passes
    costs nothing more.
    """
    try:
        require_precondition(row, if_match, row_to_dict(row, ProjectModel))
    except HTTPException as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        current = detail.get("current")
        if exc.status_code == 412 and isinstance(current, dict):
            await attach_parent_hidden(db, vis, [current])
        raise


#: Task 3852. The words of the 403 when a member moves a node to the top
#: level, and the node has a parent that the member cannot see. They never
#: name the parent (§14.9 rule 4).
HIDDEN_PARENT_MOVE_REFUSED = (
    "You cannot see the space above this project, so it cannot move to the "
    "top level from here. Move it into a team space you can see first, then "
    "move it to the top level."
)


#: Task 6484 (row HP-3a, acceptance A3). The words of the 422 when a member
#: restores a node that a hidden node's archive filed. They hold no id and no
#: name (§14.9 rule 4). The chat holds a copy
#: (``skill_projects.guarded.HIDDEN_ARCHIVE_REFUSAL``), and
#: ``test_hidden_parent_flag.py`` pins the two equal.
HIDDEN_ARCHIVE_ROOT_REFUSED = (
    "This was archived together with a space or project that you cannot open. "
    "Ask a person who can open it to restore it."
)


#: WS-64 OP-10, fix round 1. A share lock on each node of the ancestor
#: chain of ``:pid``, itself included. The CTE finds the ids, and the outer
#: select locks them, because Postgres refuses ``FOR SHARE`` in a recursive
#: term.
_LOCK_ANCESTORS_SQL = (
    "WITH RECURSIVE anc AS ("
    "  SELECT id, parent_project_id FROM pm_projects"
    "    WHERE id = CAST(:pid AS uuid)"
    "  UNION ALL"
    "  SELECT p.id, p.parent_project_id FROM pm_projects p"
    "    JOIN anc a ON p.id = a.parent_project_id"
    ") SELECT id FROM pm_projects WHERE id IN (SELECT id FROM anc) FOR SHARE"
)


async def _lock_ancestor_chain(db, node_id: str) -> None:
    """Hold a share lock on *node_id* and every node above it.

    ``convert_node`` locks its folder ``FOR UPDATE`` and then reads the
    depth of the children. A create or a move that reads the generation of
    its destination takes this lock first. So each waits for the other,
    and the second one reads the first one's result. Without it, a new
    subproject under a child project and a convert of the folder above it
    both pass, and the tree holds four project generations.

    ⚠️ **The one lock order of the tree writes** (OP-10, fix round 2).
    Each route locks its OWN row exclusive first, then the other rows
    shared, and it reads the grammar inputs only after both.

    * ``move_node``: the moved row ``FOR UPDATE``, then this chain above
      the destination.
    * ``convert_node``: the folder ``FOR UPDATE``, then this chain above
      the folder's parent, read from the locked row.
    * ``create_node``: it has no own row yet, so only this chain.

    A route holds at most one exclusive lock and takes it first, so two of
    these routes cannot wait on each other in a cycle. A deadlock is still
    possible against some other writer, and ``_tree_race_as_409`` answers it.
    """
    await db.execute(text(_LOCK_ANCESTORS_SQL), {"pid": node_id})


async def hold_ancestor_chain(db: Any, node_id: str) -> None:
    """Hold a share lock on *node_id* and every node above it, LATE.

    The lock of :func:`_lock_ancestor_chain`, for a long writer that must not
    hold it for its whole transaction. The apply of a template (task 2454)
    takes it at the END of its fill, after its last task insert. Then it reads
    the root and the status owner again.

    * A move, a status-set switch or a rename above the new project that
      committed during the fill shows in that read. The apply answers 409.
    * A write of a node of the chain that starts after the lock waits for
      the commit. Then it sees the new tasks: a status-set switch remaps them.

    Before the lock, the fill holds no lock on the chain. Its inserts hold
    only a key share lock on the space, through their foreign keys. So a
    rename of the parent waits only for the end of the fill, never for the
    whole fill.
    """
    await db.execute(text(_LOCK_ANCESTORS_SQL), {"pid": node_id})


async def check_new_child(db: Any, parent_row: Any, kind: str) -> None:
    """The archived check and the grammar check of :func:`create_node_in`,
    with no lock.

    A caller that spends something before the create calls it first, so a
    refused create spends nothing. The apply of a template reserves its task
    numbers first (task 2454). ``create_node_in`` runs both checks again
    after its lock, so a pass here only means "not refused yet".
    """
    assert_not_archived(parent_row, then="Create it in")
    assert_node_grammar(
        kind=kind,
        parent_kind=node_kind(getattr(parent_row, "kind", None)),
        parent_generation=await _project_generation(db, str(parent_row.id)),
        subtree_depth=1 if kind == "project" else 0,
    )


#: The words of the 409 when the database refuses a tree write for a race.
TREE_RACE_DETAIL = (
    "Someone else changed this part of the tree at the same moment. Try again."
)


def _tree_race_as_409(
    route: Callable[..., Awaitable[Any]],
) -> Callable[..., Awaitable[Any]]:
    """Answer a deadlock or a lock timeout in *route* with a 409, not a 500.

    Postgres rolled the transaction back, so nothing was written and the
    caller may send the same request again. The SQLSTATE set is
    ``core.TRANSIENT_SQLSTATES``, which the import writer retries on.
    ``functools.wraps`` keeps the signature that FastAPI reads.
    """

    @functools.wraps(route)
    async def guarded(*args: Any, **kwargs: Any) -> Any:
        try:
            return await route(*args, **kwargs)
        except HTTPException:
            raise
        except Exception as err:
            if is_transient(err):
                raise HTTPException(status_code=409, detail=TREE_RACE_DETAIL) from err
            raise

    return guarded


async def _subtree_project_depth(db, node_id: str) -> int:
    """The longest PROJECT chain inside *node_id*'s subtree, itself included.

    Folders contribute nothing to any chain. A lone project is 1, a lone
    folder 0, a project with subprojects 2. A move re-checks the grammar
    with this number, because a subtree keeps its internal shape wherever
    it lands.
    """
    return int((await db.execute(
        text(
            "WITH RECURSIVE sub AS ("
            "  SELECT id, CASE WHEN coalesce(kind, 'project') = 'project'"
            "    THEN 1 ELSE 0 END AS d"
            "  FROM pm_projects WHERE id = CAST(:pid AS uuid)"
            "  UNION ALL"
            "  SELECT p.id, s.d + CASE WHEN coalesce(p.kind, 'project')"
            "    = 'project' THEN 1 ELSE 0 END"
            "  FROM pm_projects p JOIN sub s ON p.parent_project_id = s.id"
            ") SELECT coalesce(max(d), 0) FROM sub"
        ),
        {"pid": node_id},
    )).scalar() or 0)


async def _locked_kind(db, node_id: str, *, exclusive: bool = False) -> Any:
    """The kind of *node_id*, read after its lock.

    With ``exclusive`` the read takes the row ``FOR UPDATE``. That is the
    own-row lock of a move. Without it, the caller already holds a share
    lock through ``_lock_ancestor_chain``, so a plain read is current.
    """
    lock = " FOR UPDATE" if exclusive else ""
    return (await db.execute(
        text(f"SELECT kind FROM pm_projects WHERE id = CAST(:pid AS uuid){lock}"),
        {"pid": node_id},
    )).scalar()


#: Seeded on every ROOT project. The owner reshapes these in the app; they exist
#: so a new project has a working board on its first render rather than an empty
#: status picker.
#:
#: ⚠️ **The colours here must equal what `CATEGORY_HUES` derives from the
#: category** (`workbench/control_plane/src/lib/statusAccent.ts`), because a
#: stored colour OUTRANKS the category — that is what lets an owner choose. So a
#: seed that disagrees is a seed that silently overrides the shared vocabulary on
#: every project nobody has customised, and /projects goes back to looking
#: different from /tasks. It did: this tuple used to seed `To do` blue and
#: `In progress` amber against a category map of gray and blue, and two of the
#: four default lanes rendered differently in the two apps.
#:
#: These are defaults, not decisions. If the shared vocabulary changes, change
#: them here too; `test_seed_status_colours_match_the_shared_vocabulary` fails
#: until you do.
_SEED_STATUSES: tuple[tuple[str, str, int, str, bool], ...] = (
    ("Backlog",     "gray",   10, "backlog",     True),
    ("To do",       "gray",   20, "todo",        False),
    ("In progress", "blue",   30, "in_progress", False),
    ("Done",        "green",  40, "done",        False),
)

#: 'Epic' is the one system type (§3.4) and carries the only structural rule in
#: the task hierarchy. There is deliberately no 'Subtask' type.
_SEED_TYPES: tuple[tuple[str, str | None, bool, bool], ...] = (
    ("Task", "circle-check", True, False),
    ("Bug",  "bug",          False, False),
    ("Epic", "layers",       False, True),
)


class MoveProject(BaseModel):
    parent_project_id: str | None = None
    position: float | None = None


class GrantIn(BaseModel):
    subject: str
    #: WS-64 PJM-1 (D-OP-18). ``member`` or ``admin``. Read only while
    #: ``PROJECT_MEMBERS_ORGS`` holds the org. Absent keeps the stored role.
    role: str | None = None


class ConvertNode(BaseModel):
    """WS-64 OP-10. The one direction a node converts today."""

    to: str


class DeleteResponse(BaseModel):
    """R7/R8 — a destructive route says what it destroyed, per table."""

    deleted: str
    cascaded: dict[str, int]


# ── Reads ───────────────────────────────────────────────────────────────────

async def _visible_projects(
    db: Any, user: UserContext, vis: Any = None, *,
    team: TeamScope | TeamsReach | None = None,
) -> list[Any]:
    # ⚠️ `vis` is passed in by a caller that already resolved it. Resolving it
    # a second time costs two more round trips for a caller without
    # `data:org:read`, on the read every Projects page opens with.
    if vis is None:
        vis = await resolve_visibility(db, user)
    # WS-39 T-1. A team scope is ANDed beside the visibility clause, so it
    # narrows the list to the projects of one team and opens nothing (§14.9
    # rule 5). With no team the statement does not change.
    team_sql = f"AND {team.project_clause('id')} " if team is not None else ""
    params = {**vis.params, **team.params} if team is not None else vis.params
    # Personal projects are excluded from every TEAM read (147/§3.11). They are
    # ordinary projects the grant model already scopes to one person, so this is
    # not a security filter — it is that "My tasks" does not belong in a
    # department tree beside Sales and Operations. The personal surface reads
    # them through `/projects/my/*`.
    return (await db.execute(
        text(
            f"SELECT * FROM pm_projects "
            f"WHERE {vis.project_clause()} AND personal_owner IS NULL "
            f"{team_sql}"
            # The id breaks a tie of the name: the chat pages this list.
            f"ORDER BY position NULLS LAST, name, id"
        ),
        params,
    )).fetchall()


#: WS-64 OP-3 (D-OP-2, D-OP-15). The caller's OWN personal tree, at every
#: depth. Migration 297 and ``create_node`` stamp ``personal_owner`` on each
#: node of the tree, so the node's own column is the whole test.
#:
#: ⚠️ **This is NOT ``vis.project_clause``, on purpose.** That clause is
#: everything the caller may read. The personal space is what the caller
#: OWNS. A ``data:org:read`` holder, a Projects admin and a stray grantee
#: get nothing here, because the owner line names the caller alone. The
#: tenant and the seal still bind, as in ``_TENANT_PROJECTS_SQL``.
#: Fence: ``tests/unit/test_personal_privacy_r8.py`` (TestThePersonalSpace).
_OWN_PERSONAL_CLAUSE = (
    "organization_id = CAST(:vis_org AS uuid)"
    " AND sealed_at IS NULL"
    " AND lower(personal_owner) = :vis_email"
)


async def _own_personal_projects(db: Any, vis: Any) -> list[Any]:
    """The rows of the caller's own personal tree, flat.

    An outside agent is narrowed by the one seam (``_narrow_for_agent``). A
    connection without ``include_personal`` (D-EA-4) gets no row, and a
    pinned connection gets its pins only.
    """
    clause = _narrow_for_agent(_OWN_PERSONAL_CLAUSE, "id", vis.agent)
    # `vis_groups` has no place in this statement. The other binds do.
    params = {k: v for k, v in vis.params.items() if k != "vis_groups"}
    return (await db.execute(
        text(
            f"SELECT * FROM pm_projects WHERE {clause} "
            f"ORDER BY position NULLS LAST, name, id"
        ),
        params,
    )).fetchall()


def _nest(nodes: dict[str, dict]) -> list[dict]:
    """The roots of *nodes*, each with its children. A node whose parent is
    not in *nodes* is a root."""
    roots: list[dict] = []
    for node in nodes.values():
        parent = nodes.get(str(node.get("parent_project_id") or ""))
        (parent["children"] if parent else roots).append(node)
    return roots


async def grantable_project_ids(user: UserContext) -> frozenset[str]:
    """The project ids that the member of the session may mark on one of
    their own agent connections (WS-55 EA-17c-1, D-EA-13,
    ``external_agent_access.md`` §10.8).

    Each team project that :func:`_visible_projects` returns, and each root
    of the member's own personal tree, as ``GET /projects/tree`` nests it in
    ``personal``. Change access refuses any other id with 422.

    ⚠️ It is the MEMBER's sight. The visibility drops ``user.agent``, so the
    narrowing of an agent never decides what its member may grant. The
    session is the request's own tenant (``_tenant_session``).
    """
    async with _tenant_session() as db:
        vis = dataclasses.replace(await resolve_visibility(db, user), agent=None)
        team = await _visible_projects(db, user, vis)
        own = await _own_personal_projects(db, vis)
    own_ids = {str(r.id) for r in own}
    personal_roots = {
        str(r.id) for r in own
        if str(r.parent_project_id or "") not in own_ids
    }
    return frozenset({str(r.id) for r in team} | personal_roots)


@router.get("/tree")
async def get_tree(
    user: UserContext = Depends(get_current_user),
    # WS-39 T-1. A team slug or `all` (`team_scope.py`). Dark behind TEAMS_ORGS.
    team: str | None = None,
) -> dict:
    """The caller's forest, nested.

    Built in Python from the flat visible set rather than by a recursive read:
    the visibility subquery already walks the grant closure once, and nesting
    what came back costs nothing. A node whose parent is *not* visible surfaces
    as a root here — that is not a bug to fix by hiding it, it is the shape of a
    subtree granted to a Center without its parent department.

    WS-64 OP-3. ``personal`` holds the caller's own personal tree, nested,
    with the same counts. ``rows`` does not change (R6), so an old client
    sees no change. Each personal node carries ``personal: true``, and
    ``can_write_grants`` false with the words of the 403 (OP-6b).

    WS-39 T-1. ``team`` narrows ``rows`` to the projects of one team of the
    caller. A node whose parent is outside the team is a root, as above.
    ``personal`` does not change, because the member's own tree is no team.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        scope = await resolve_team_scope(db, user, vis, team)
        rows = await _visible_projects(db, user, vis, team=scope)
        counts = await _open_and_done(db, vis)
        nodes = {str(r.id): {**row_to_dict(r, ProjectModel), "children": []} for r in rows}
        own = await _own_personal_projects(db, vis)
        personal = {
            str(r.id): {
                **row_to_dict(r, ProjectModel),
                "children": [],
                "personal": True,
                # The caller's own address. The grant flag below reads it,
                # so it answers without a walk.
                "personal_owner": r.personal_owner,
            }
            for r in own
        }
        # WS-64 OP-8 — the app hides Delete on a node where this is false.
        await attach_can_delete(
            db, user, [*nodes.values(), *personal.values()], kind="project",
        )
        # WS-64 OP-10 — the app offers "Convert to project" where this is true.
        # Every node here carries its own `personal_owner` answer (a team row
        # is NULL by the read, a personal row says the caller), so no walk.
        await attach_can_convert(
            db, user, [*nodes.values(), *personal.values()], walk=False,
        )
        # WS-64 OP-6b — a personal space is not shared (D-OP-2).
        for node in personal.values():
            await attach_can_write_grants(db, user, node)
        # WS-64 OP-11 (audit P1-4) — the level of each node, additive (R6).
        await attach_levels(db, [*nodes.values(), *personal.values()])
        # Task 3852 — `parent_hidden`, additive (R6). The team rows came from
        # `vis.project_clause`, so a child of one of them needs no read.
        await attach_parent_hidden(
            db, vis, [*nodes.values(), *personal.values()], known=nodes,
        )
        # WS-64 PJM-3 (D-OP-18) — which of these projects the caller is in.
        facts = (
            await tree_facts(db, user, await project_reach(db, user), nodes)
            if members_on(user) else {}
        )

    roots = _nest(nodes)
    _attach_progress(roots, counts)
    personal_roots = _nest(personal)
    _attach_progress(personal_roots, counts)
    # LOG-1 (§3.8a.10): the key opens the history line and its menu entry. A
    # dark org gets no key, and so the answer that it got before.
    if history_allowed(getattr(user, "organization_id", None)):
        facts = {**facts, "history": True}
    # LOG-7 (§3.8a.10): the key opens the section "Deleted work". Each member gets
    # it, and the route says who may read.
    if lookup_allowed(getattr(user, "organization_id", None)):
        facts = {**facts, "deleted_lookup": True}
    # WS-64 PJM-2 and PJM-3: `members_on`, and `scope` for a person who can see
    # each project. Empty with the flag off.
    return {"rows": roots, "total": len(nodes), "personal": personal_roots, **facts}


#: The categories that close a task WITHOUT delivering it.
#:
#: Derived from the two constants in `core.py` rather than spelled out, so a
#: category added to `CLOSING_CATEGORIES` later lands here by itself. Writing
#: `{"cancelled"}` here would be the second status vocabulary that
#: `test_projects_analytics`'s shape fence exists to refuse.
ABANDONED_CATEGORIES: frozenset[str] = CLOSING_CATEGORIES - {COMPLETED_CATEGORY}


#: One row per project that holds tasks: how many, how many were DELIVERED,
#: and how many were abandoned.
#:
#: The SAME shape the summary reads — tasks joined to their status, archived
#: rows excluded, the caller's own visibility clause applied — because a tree
#: that counted differently from the dashboard beside it would be two answers
#: to one question.
#:
#: ⚠️ **THREE counts, not two, and the third one is the point.** A first
#: version counted all of `CLOSING_CATEGORIES` as "done", which folded
#: `cancelled` into the finished half. `core.py` names that error before it
#: happens: *"a metric that adds them makes cancellation the cheapest way to
#: improve itself"*. It also disagreed with the screen. `NodeDashboard` prints
#: `done / (tasks - cancelled)` and sits BESIDE this tree, so a project with
#: four done, four cancelled and two open drew a ring at 80% next to a figure
#: reading 67% — and a project whose every open task was cancelled drew a FULL
#: ring beside a dashboard reading 0%. The client owns the arithmetic. This
#: hands it the three numbers that one rule needs.
def progress_statement(vis: Any) -> tuple[str, dict[str, Any]]:
    """The roll-up's SQL and its binds, for this caller.

    ⚠️ **Split out so the R8 fence can run the REAL statement.**
    `test_projects_tree_progress.py` used to hand asyncpg a hand-copied
    version, which had quietly dropped `AND (<visibility clause>)` and every
    `vis_*` bind. It proved that a simplified query runs, while the query
    production sends reached no database in any suite — and the visibility
    clause is the half most likely to refuse on asyncpg (H-114), because it is
    the half with the subquery and the array binds.
    """
    return (
        f"SELECT t.project_id,"
        f"       count(*) AS total,"
        f"       count(*) FILTER ("
        f"         WHERE s.category = ANY(CAST(:done AS text[]))"
        f"       ) AS done,"
        f"       count(*) FILTER ("
        f"         WHERE s.category = ANY(CAST(:abandoned AS text[]))"
        f"       ) AS cancelled"
        f"  FROM pm_tasks t"
        f"  JOIN pm_task_statuses s ON s.id = t.status_id"
        f" WHERE t.archived_at IS NULL"
        f"   AND ({task_visibility_clause(vis, 't')})"
        f" GROUP BY t.project_id",
        {
            **vis.params,
            "done": [COMPLETED_CATEGORY],
            "abandoned": sorted(ABANDONED_CATEGORIES),
        },
    )


async def _open_and_done(db: Any, vis: Any) -> dict[str, tuple[int, int, int]]:
    sql, params = progress_statement(vis)
    rows = (await db.execute(text(sql), params)).fetchall()
    return {
        str(r.project_id): (
            int(r.total), int(r.done or 0), int(r.cancelled or 0),
        )
        for r in rows
    }


def _attach_progress(
    nodes: list[dict], counts: dict[str, tuple[int, int, int]],
    parent_archived: bool = False,
) -> tuple[int, int, int]:
    """Stamp `tasks`, `done` and `cancelled` on every node, for its subtree.

    ⚠️ **The SUBTREE, not the node's own rows.** A project's wheel has to mean
    "how much of this project is finished", and for a project with subprojects
    the work lives in the children. A wheel reading its own row only would sit
    at 0% on a parent whose every child is complete — which is the one reading
    nobody would expect. `nodes/{id}/summary` rolls up the same way, and this
    returns the pair so a parent adds its children in one pass rather than
    walking the tree once per node.

    A node with no tasks anywhere under it gets `0`, `0` and `0`. A live
    project still draws a ring in that case — an empty one. Owner call,
    2026-09-23.

    ⚠️ `cancelled` rides along because the client subtracts it from the
    DENOMINATOR. It is not a third slice of the ring.
    """
    subtotal = 0
    subdone = 0
    subcancelled = 0
    for node in nodes:
        own_total, own_done, own_cancelled = counts.get(
            str(node["id"]), (0, 0, 0),
        )
        archived = node.get("archived_at") is not None
        kid_total, kid_done, kid_cancelled = _attach_progress(
            node.get("children") or [], counts, parent_archived or archived,
        )
        node["tasks"] = own_total + kid_total
        node["done"] = own_done + kid_done
        node["cancelled"] = own_cancelled + kid_cancelled
        # OP-12b. An archived child of a LIVE parent stamps its OWN subtree
        # (the Archived fold draws it), but its tasks leave the parent's count.
        # The summary walk (`NODE_DESCENDANTS_SQL`) skips it, so the sidebar
        # number and the Overview "Open" must agree. Under an ARCHIVED parent
        # the walk keeps archived children (`NODE_DESCENDANTS_ARCHIVED_SQL`),
        # because an archive stamps the whole subtree, so they count there.
        if archived and not parent_archived:
            continue
        subtotal += node["tasks"]
        subdone += node["done"]
        subcancelled += node["cancelled"]
    return subtotal, subdone, subcancelled


@router.get("/nodes")
async def list_nodes(
    user: UserContext = Depends(get_current_user),
    # WS-39 T-1. The team scope of `GET /projects/tree`, on the flat list.
    team: str | None = None,
) -> dict:
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        scope = (
            None if team is None
            else await resolve_team_scope(db, user, vis, team)
        )
        rows = await _visible_projects(db, user, vis, team=scope)
        result = [row_to_dict(r, ProjectModel) for r in rows]
        # Task 3852 — `parent_hidden`, additive (R6). A team scope only
        # narrows the rows, so each id here is still one the member sees.
        await attach_parent_hidden(
            db, vis, result, known=(str(r.id) for r in rows),
        )
    return {"rows": result, "total": len(rows)}


@router.get("/nodes/{project_id}")
async def get_node(
    project_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        row = await load_visible_project(db, vis, project_id)
        result = row_to_dict(row, ProjectModel)
        # The chat tells a team space from a personal root with this flag. A
        # team space holds no tasks (`core.assert_holds_tasks`), and the
        # member's own root holds the Inbox. Additive (R6).
        result["personal"] = bool(getattr(row, "personal_owner", None))
        # WS-64 OP-11 (audit P1-4) — the level, by `core.node_level`. Additive.
        result["level"] = node_level(
            node_kind(getattr(row, "kind", None)),
            await _project_generation(db, project_id),
        )
        # WS-64 OP-8 — the chat refuses before its card where this is false.
        await attach_can_delete(db, user, [result], kind="project")
        # WS-64 OP-6b — the chat refuses before its grant card where this is false.
        await attach_can_write_grants(db, user, result)
        # WS-64 OP-10 — the chat refuses before its convert card where this is false.
        await attach_can_convert(db, user, [result])
        # Task 3852 — the chat and the edge tell a root from a node under a
        # hidden parent with this flag. Additive (R6).
        await attach_parent_hidden(db, vis, [result])
        return result


def portfolio_counts_sql(visibility_clause: str) -> str:
    """The grouped read of :func:`get_portfolio_summary`: project by category.

    Named so a test runs the REAL statement on a real database (R8).
    ``overdue`` is the rule of ``due_day.overdue_sql``. AH-2 (task 5129) adds
    ``due_next_7d``: open work due from the reader's today to six days later.
    It is the rule of ``analytics.load_sql``, with the same ``:day_start``.
    The new column changes no other number.
    The Home reads ``overdue_live`` and ``due_next_7d``. They leave out the work
    of a finished project (task 7122, §9.8.5a). ``overdue`` is the report of a
    space, equal to :func:`get_node_summary`, so it keeps that work.
    Binds ``:vis_org``.
    """
    return (
        "SELECT t.project_id, s.category, count(*) AS n,"
        "       count(*) FILTER ("
        "         WHERE t.due_at IS NOT NULL"
        f"           AND {overdue_sql()}"
        "           AND s.category <> ALL(CAST(:closed AS text[]))"
        "       ) AS overdue,"
        "       count(*) FILTER ("
        "         WHERE t.due_at IS NOT NULL"
        f"           AND {overdue_sql()}"
        "           AND s.category <> ALL(CAST(:closed AS text[]))"
        f"           AND {on_lists_clause('t')}"
        "       ) AS overdue_live,"
        "       count(*) FILTER ("
        f"         WHERE {not_overdue_sql()}"
        "           AND t.due_at < CAST(:day_start AS timestamptz)"
        "                          + interval '7 days'"
        "           AND s.category <> ALL(CAST(:closed AS text[]))"
        f"           AND {on_lists_clause('t')}"
        "       ) AS due_next_7d"
        "  FROM pm_tasks t"
        "  JOIN pm_task_statuses s ON s.id = t.status_id"
        " WHERE t.archived_at IS NULL"
        f"   AND ({visibility_clause})"
        " GROUP BY t.project_id, s.category"
    )


def portfolio_projects(
    roots: list[Any], by_parent: dict[str, list],
    orphans: list[tuple[Any, int]] = (),
) -> tuple[list[Any], dict[str, str]]:
    """The PROJECTS of the forest (level ``project``, generation 2), and the
    project that each node of the forest rolls up to.

    Pure. It walks the rows that :func:`get_portfolio_summary` already read,
    down from the roots. A folder adds no generation (``core.node_level``).
    A node above the project level maps to nothing.

    *orphans* are the visible rows whose parent the caller cannot see, each
    with the count of PROJECT generations above it (``_GENERATIONS_SQL``).
    The walk starts there too, so a project that the caller sees only
    through its own grant gets a row (review of PR 3668). A subproject whose
    parent is hidden is below the project level, and gets none. The caller
    leaves out an orphan under an archived node.
    """
    tops: list[Any] = []
    project_of: dict[str, str] = {}

    def _walk(node: Any, above: int, top: str | None) -> None:
        kind = node_kind(getattr(node, "kind", None))
        generation = above + (0 if kind == "folder" else 1)
        if top is None and node_level(kind, generation) == "project":
            top = str(node.id)
            tops.append(node)
        if top is not None:
            project_of[str(node.id)] = top
        for child in by_parent.get(str(node.id), []):
            _walk(child, generation, top)

    for root in roots:
        _walk(root, 0, None)
    for node, above in orphans:
        _walk(node, above, None)
    return tops, project_of


def fold_project_rows(
    tops: list[Any],
    project_of: dict[str, str],
    space_of: dict[str, str],
    counts: Any,
    heads: dict[str, dict[str, Any]],
    *,
    with_updates: bool,
) -> list[dict[str, Any]]:
    """One row for each project, rolled up over its subtree. Pure.

    A count row of a project outside the forest maps to no project and adds
    to nothing, as it adds to no space. ``latest_update`` is there only when
    ``with_updates`` holds and the project has a live update. It carries the
    health and the time, never the body or the author.
    """
    per: dict[str, dict[str, Any]] = {}
    for row in counts:
        top = project_of.get(str(row.project_id))
        if top is None:
            continue
        entry = per.setdefault(top, {
            "tasks": 0, "overdue": 0, "due_next_7d": 0, "by_category": {},
        })
        category = str(row.category or "todo")
        entry["tasks"] += int(row.n)
        entry["overdue"] += int(getattr(row, "overdue_live", row.overdue) or 0)
        entry["due_next_7d"] += int(getattr(row, "due_next_7d", 0) or 0)
        entry["by_category"][category] = (
            entry["by_category"].get(category, 0) + int(row.n)
        )

    out: list[dict[str, Any]] = []
    for node in tops:
        pid = str(node.id)
        stats = per.get(pid, {})
        item: dict[str, Any] = {
            "id": pid,
            "name": node.name,
            "space_id": space_of.get(pid),
            "parent_id": str(node.parent_project_id)
            if node.parent_project_id is not None else None,
            "status": node.status,
            "lead": getattr(node, "lead", None),
            "tasks": stats.get("tasks", 0),
            "overdue": stats.get("overdue", 0),
            "due_next_7d": stats.get("due_next_7d", 0),
            "by_category": stats.get("by_category", {}),
        }
        head = heads.get(pid)
        if with_updates and head is not None:
            item["latest_update"] = {
                "health": head["health"], "posted_at": head["posted_at"],
            }
        out.append(item)
    return out


async def _portfolio_orphans(
    db: Any, rows: list[Any],
) -> list[tuple[Any, int]]:
    """The visible rows whose parent is not among *rows*, each with the count
    of PROJECT generations above it. ONE read for all of them, or none.

    An orphan with an archived node in its line is left out: an archived
    project is out of the portfolio, and so is everything under it.
    """
    ids = {str(r.id) for r in rows}
    orphans = [
        r for r in rows
        if r.parent_project_id is not None
        and str(r.parent_project_id) not in ids
    ]
    if not orphans:
        return []
    lines = {
        str(r.node_id): r
        for r in (await db.execute(
            text(_GENERATIONS_SQL), {"ids": [str(o.id) for o in orphans]},
        )).fetchall()
    }
    out: list[tuple[Any, int]] = []
    for node in orphans:
        line = lines.get(str(node.id))
        if line is None or line.archived_line:
            continue
        own = 0 if node_kind(getattr(node, "kind", None)) == "folder" else 1
        out.append((node, int(line.generation or 0) - own))
    return out


async def portfolio_project_rows(
    db: Any,
    vis: Any,
    rows: list[Any],
    roots: list[Any],
    by_parent: dict[str, list],
    space_of: dict[str, str],
    counts: Any,
    project_of_out: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """AH-2 (task 5129, ``navigation_shell.md`` §4.6.7): the project rows of
    ``GET /projects/summary``.

    AH-3 (task 5130): *project_of_out*, when given, takes the map from each
    node that rolls up to a row to that row's project, so the route can
    count :func:`home_totals` over the same set with no second read.

    The counts come from the grouped read that the route already ran. A
    project under a hidden parent gets a row with ``space_id`` null
    (:func:`_portfolio_orphans`, one read). The health comes from ONE
    ``DISTINCT ON`` read
    (``rollup.latest_update_heads``), only while ``PROJECTS_UPDATES_ORGS``
    holds the org of the session. No statement runs for each project.
    """
    from gateway.routes.projects.rollup import latest_update_heads

    orphans = await _portfolio_orphans(db, rows)
    tops, project_of = portfolio_projects(roots, by_parent, orphans)
    if project_of_out is not None:
        project_of_out.update(project_of)
    with_updates = updates_allowed(vis.organization_id)
    heads = (
        await latest_update_heads(db, vis, [str(t.id) for t in tops])
        if with_updates and tops else {}
    )
    out = fold_project_rows(
        tops, project_of, space_of, counts, heads, with_updates=with_updates,
    )
    # Task 3885 (review P1 of PR 4794, §14.9 rule 4). A project under a
    # hidden parent names no parent, as on the tree. ``rows`` came from the
    # visibility clause, so only a parent outside it needs the read.
    drawn = {str(r.id) for r in rows}
    asked = {
        item["parent_id"] for item in out
        if item.get("parent_id") and item["parent_id"] not in drawn
    }
    seen = await visible_parent_ids(db, vis, asked)
    for item in out:
        if item.get("parent_id") in asked - seen:
            item["parent_id"] = None
    return out


def home_totals(
    counts: Any,
    space_of: dict[str, str],
    project_of: dict[str, str],
    project_rows: list[dict[str, Any]],
) -> dict[str, int]:
    """AH-3 (task 5130, ``navigation_shell.md`` §4.6.7): the figures of the
    Projects Home, over ONE set. Pure.

    The set is every task that the old totals count (a node of the visible
    forest, ``space_of``) plus every task under a project row whose parent
    the member cannot see (``project_of``). So each project row is part of
    these totals, and a row never shows an overdue task that the totals
    leave out. ``projects_active`` counts the rows with the status
    ``active``. A task counts once, because a node maps to one id.
    """
    overdue = due = 0
    for row in counts:
        pid = str(row.project_id)
        if pid not in space_of and pid not in project_of:
            continue
        overdue += int(getattr(row, "overdue_live", row.overdue) or 0)
        due += int(getattr(row, "due_next_7d", 0) or 0)
    active = sum(1 for r in project_rows if r.get("status") == "active")
    return {"projects_active": active, "overdue": overdue, "due_next_7d": due}


@router.get("/summary")
async def get_portfolio_summary(
    user: UserContext = Depends(get_current_user),
) -> dict:
    """The same roll-up, one level up: every space the caller can see.

    Analytics inside the Projects app (owner directive 2026-08-31). It is
    deliberately the SAME shape as a node's summary, so one dashboard
    component draws both — a second response shape would be a second
    component, and then two places for a counting rule to be wrong.

    The scope here is the visible forest rather than one subtree, so
    `children` are the SPACES and `projects` counts every project under
    them.

    AH-2 (task 5129) adds ``project_rows``: one row for each project of the
    same forest, for the Projects Home (``navigation_shell.md`` §4.6.7).
    ``projects`` stays the count. :func:`portfolio_project_rows` builds it.

    AH-3 (task 5130) adds ``home_totals`` (:func:`home_totals`): the Home's
    overdue, due-in-7-days and active counts over the old set plus the rows
    under a hidden parent. The old ``overdue`` key does not change.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        # WS-64: an archived project is out of the portfolio — its row, its
        # count and its tasks. The sidebar tree still returns archived rows
        # on purpose (it splits them out), so the filter lives here.
        rows = [
            r for r in await _visible_projects(db, user, vis)
            if getattr(r, "archived_at", None) is None
        ]

        by_parent: dict[str, list] = {}
        for row in rows:
            by_parent.setdefault(str(row.parent_project_id or ""), []).append(row)
        roots = by_parent.get("", [])

        # Which space each node belongs to, so a task counts toward exactly
        # one line. Walked down from the roots rather than up from each
        # node: one pass over rows already in memory, no query per task.
        space_of: dict[str, str] = {}

        def _claim(node_id: str, space_id: str) -> None:
            space_of[node_id] = space_id
            for child in by_parent.get(node_id, []):
                _claim(str(child.id), space_id)

        for root in roots:
            _claim(str(root.id), str(root.id))

        counts = (await db.execute(
            text(portfolio_counts_sql(task_visibility_clause(vis, "t"))),
            {**vis.params, "closed": sorted(CLOSING_CATEGORIES),
             "day_start": await reader_day_start(db, vis.email)},
        )).fetchall()
        # AH-2 (task 5129): one row per project, on the SAME forest.
        project_of: dict[str, str] = {}
        project_rows = await portfolio_project_rows(
            db, vis, rows, roots, by_parent, space_of, counts,
            project_of_out=project_of,
        )

    totals: dict[str, int] = {}
    overdue_total = 0
    per_space: dict[str, dict] = {}
    for row in counts:
        space_id = space_of.get(str(row.project_id))
        # A task in a project the forest read did not return (a personal
        # project, say) belongs to no space here and is not counted — the
        # alternative is a total no line adds up to.
        if space_id is None:
            continue
        category = str(row.category or "todo")
        totals[category] = totals.get(category, 0) + int(row.n)
        overdue_total += int(row.overdue or 0)
        entry = per_space.setdefault(
            space_id, {"tasks": 0, "overdue": 0, "overdue_live": 0, "by_category": {}},
        )
        entry["tasks"] += int(row.n)
        entry["overdue"] += int(row.overdue or 0)
        # The tile of the Home (task 7122). ``overdue`` is the report.
        entry["overdue_live"] += int(getattr(row, "overdue_live", row.overdue) or 0)
        entry["by_category"][category] = (
            entry["by_category"].get(category, 0) + int(row.n)
        )

    return {
        "id": "portfolio",
        "name": "All spaces",
        "level": "portfolio",
        "tasks": sum(totals.values()),
        "overdue": overdue_total,
        "by_category": totals,
        "projects": sum(
            1 for r in rows
            if node_kind(getattr(r, "kind", None)) == "project"
            and r.parent_project_id is not None
        ),
        "children": [
            {
                "id": str(root.id),
                "name": root.name,
                "kind": node_kind(getattr(root, "kind", None)),
                "status": root.status,
                "archived": root.archived_at is not None,
                # The space's chosen marker (migration 194), so Analytics
                # draws the same identity the sidebar does. NULL falls back
                # client-side to the level glyph and a name-hashed slot.
                "icon": getattr(root, "icon", None),
                "icon_slot": getattr(root, "icon_slot", None),
                **{
                    k: per_space.get(str(root.id), {}).get(k, v)
                    for k, v in (
                        ("tasks", 0), ("overdue", 0), ("overdue_live", 0),
                        ("by_category", {}),
                    )
                },
            }
            for root in roots
        ],
        "project_rows": project_rows,
        # AH-3 (task 5130): the Home's figures, over the rows' set too.
        "home_totals": home_totals(counts, space_of, project_of, project_rows),
    }


#: Every PROJECT below a node, each carrying the id of the DIRECT child of
#: that node it sits under. ``branch_id`` rides down the recursion so the
#: dashboard can group a grandchild's tasks onto the row a user clicks.
#:
#: ⚠️ An ARCHIVED project, and everything below it, is not walked (WS-64): the
#: dashboard neither lists nor counts it.
#:
#: ⚠️ The walk starts BELOW ``:pid`` — the node is never among its own
#: descendants. :func:`fold_node_summary` carries the consequence.
NODE_DESCENDANTS_SQL = (
    "WITH RECURSIVE sub AS ("
    "  SELECT id, parent_project_id, name, kind, status,"
    "         archived_at, id AS branch_id"
    "    FROM pm_projects WHERE parent_project_id ="
    "         CAST(:pid AS uuid)"
    "     AND archived_at IS NULL"
    "  UNION ALL"
    "  SELECT p.id, p.parent_project_id, p.name, p.kind,"
    "         p.status, p.archived_at, s.branch_id"
    "    FROM pm_projects p JOIN sub s"
    "      ON p.parent_project_id = s.id"
    "   WHERE p.archived_at IS NULL"
    ") SELECT * FROM sub"
)

#: The same walk for a node that is ITSELF archived. Archiving stamps the whole
#: subtree, so the filter above would hide every child of a node opened from
#: the sidebar's Archived section. Here the filter is dropped.
NODE_DESCENDANTS_ARCHIVED_SQL = NODE_DESCENDANTS_SQL.replace(
    "     AND archived_at IS NULL", "",
).replace("   WHERE p.archived_at IS NULL", "")


def node_counts_sql(visibility_clause: str) -> str:
    """One grouped read over the whole subtree — project by category.

    Named rather than inlined so a test can run the REAL query against a real
    database (R8). The counts and the fold beside it had no test at all until
    2026-09-17, on either side of the wire.
    """
    return (
        "SELECT t.project_id, s.category, count(*) AS n,"
        # CLOSING_CATEGORIES, not a second literal list: a category added to
        # the closed set must not leave this one counting finished work late.
        "       count(*) FILTER ("
        "         WHERE t.due_at IS NOT NULL"
        f"           AND {overdue_sql()}"
        "           AND s.category <> ALL(CAST(:closed AS text[]))"
        "       ) AS overdue"
        "  FROM pm_tasks t"
        "  JOIN pm_task_statuses s ON s.id = t.status_id"
        " WHERE t.project_id = ANY(CAST(:ids AS uuid[]))"
        "   AND t.archived_at IS NULL"
        f"   AND ({visibility_clause})"
        " GROUP BY t.project_id, s.category"
    )


def fold_node_summary(
    project_id: str,
    rows: Any,
    descendants: Any,
) -> dict[str, Any]:
    """Fold the grouped counts into totals, the node's OWN work, and children.

    Pure, and separated from the route for one reason: nothing tested the
    roll-up. ``/nodes/{id}/summary`` had no test on either side of the wire,
    and that is how the hole below survived from 2026-08-31 to 2026-09-17.

    ⚠️ **A parent project's OWN tasks are not in any child row, and they are
    in the totals.** That is the case the owner asked about — *"the project
    itself has tasks in addition to subprojects"*. The walk starts BELOW
    ``project_id``, so the node never appears among its own descendants, and
    the child loop reads only descendants. The node's own line was computed
    into ``per_branch[project_id]`` and then dropped on the floor.

    What the reader saw: a KPI strip counting 25 tasks over child rows adding
    to 13, with no row anywhere carrying the other 12. The arithmetic fails
    silently — every individual number is correct, and the page as a whole
    lies. So ``own`` is returned as its own block, and the invariant this
    function now guarantees is::

        own["tasks"] + sum(child["tasks"] for child in children) == tasks

    ⚠️ ``own`` is ALWAYS present, including when it is zero and when the node
    has no children. An absent key means "the server did not say", and a
    client cannot tell that from "the node owns no work" — the same confusion
    `NodeDashboard`'s Stat tile already had to grow a dash for. The client
    decides whether to DRAW it. The server does not decide by omitting it.
    """
    by_id = {str(r.id): r for r in descendants}

    totals: dict[str, int] = {}
    overdue_total = 0
    # Keyed by the DIRECT child the work sits under — `branch_id` rode down
    # the recursive walk for exactly this. The node's own tasks key on
    # `project_id`, which is no child's id, so they cannot collide.
    per_branch: dict[str, dict] = {}
    for row in rows:
        category = str(row.category or "todo")
        totals[category] = totals.get(category, 0) + int(row.n)
        overdue_total += int(row.overdue or 0)
        pid = str(row.project_id)
        branch = pid if pid == project_id else str(
            getattr(by_id.get(pid), "branch_id", pid),
        )
        entry = per_branch.setdefault(
            branch, {"tasks": 0, "overdue": 0, "by_category": {}},
        )
        entry["tasks"] += int(row.n)
        entry["overdue"] += int(row.overdue or 0)
        entry["by_category"][category] = (
            entry["by_category"].get(category, 0) + int(row.n)
        )

    children = []
    for row in descendants:
        if str(row.parent_project_id) != project_id:
            continue
        stats = per_branch.get(str(row.id), {})
        children.append({
            "id": str(row.id),
            "name": row.name,
            "kind": node_kind(getattr(row, "kind", None)),
            "status": row.status,
            "archived": row.archived_at is not None,
            "tasks": stats.get("tasks", 0),
            "overdue": stats.get("overdue", 0),
            "by_category": stats.get("by_category", {}),
        })

    return {
        "tasks": sum(totals.values()),
        "overdue": overdue_total,
        "by_category": totals,
        "own": per_branch.get(
            project_id, {"tasks": 0, "overdue": 0, "by_category": {}},
        ),
        "children": children,
    }


@router.get("/nodes/{project_id}/summary")
async def get_node_summary(
    project_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """The roll-up a space, a folder or a parent project shows instead of a board.

    Owner directive 2026-08-31: *a space is not a project*. It shows a
    dashboard of everything beneath it, and it has none of the views a
    project has. A folder does the same, and a project with subprojects
    aggregates them into its own view.

    ⚠️ **The whole subtree, counted ONCE, in two queries.** A dashboard that
    fetched each descendant's tasks separately would be N+1 across a real
    workspace, and the numbers would drift while it walked. So the totals
    and the per-child breakdown are each one grouped read over the same
    subtree.

    ⚠️ **Visibility is the caller's, not the node's.** The subtree walk runs
    over `pm_projects` unrestricted — a subtree is a structural fact — but
    every task count goes through `vis.task_clause()`. A member who can see
    a space but only one project inside it therefore gets a dashboard whose
    totals match what they could reach by clicking, which is the property
    that keeps a roll-up from becoming a disclosure channel.

    WS-39 LP-1a (``project_management_app.md`` §14.2a). A project and a
    subproject also carry ``latest_update``: their newest live update, or
    null. The key is there only while ``PROJECTS_UPDATES_ORGS`` holds the
    org, so the Overview draws the line with the roll-up, and a dark org gets
    the answer it got before.
    """
    latest: dict[str, Any] | None = None
    with_latest = False
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        node = await load_visible_project(db, vis, project_id)
        level = node_level(
            node_kind(getattr(node, "kind", None)),
            await _project_generation(db, project_id),
        )
        if level in ("project", "subproject") and updates_allowed(
                getattr(user, "organization_id", None)):
            with_latest = True
            latest = await latest_update(db, user, str(node.id))

        # Every visible PROJECT under this node (folders excluded — they
        # hold no work), each with the id of the child of `project_id` it
        # sits under, so the dashboard can group by the row a user clicks.
        descendants = (await db.execute(
            text(
                NODE_DESCENDANTS_ARCHIVED_SQL
                if getattr(node, "archived_at", None) is not None
                else NODE_DESCENDANTS_SQL
            ),
            {"pid": project_id},
        )).fetchall()

        # The node itself counts too: a project that carries subprojects
        # aggregates ITS OWN tasks with theirs, which is what "selecting the
        # project aggregates the subproject data" means.
        scope_ids = [project_id] + [str(r.id) for r in descendants]

        rows = (await db.execute(
            text(node_counts_sql(task_visibility_clause(vis, "t"))),
            {
                **vis.params,
                "ids": scope_ids,
                "closed": sorted(CLOSING_CATEGORIES),
                "day_start": await reader_day_start(db, vis.email),
            },
        )).fetchall()

    folded = fold_node_summary(project_id, rows, descendants)
    return {
        "id": project_id,
        "name": node.name,
        "level": level,
        # Projects only — a folder holds no work of its own, so counting it
        # as one would inflate every space's project count.
        "projects": sum(
            1 for r in descendants
            if node_kind(getattr(r, "kind", None)) == "project"
        ),
        **folded,
        **({"latest_update": latest} if with_latest else {}),
    }


# ── Writes ──────────────────────────────────────────────────────────────────

async def _seed_root(db: Any, project_id: str, created_by: str) -> None:
    """Give a new root project a working board.

    Statuses, types, one list view and the Board view. The counter row is NOT seeded here — it
    is created by ``next_task_number``'s upsert on the first task, so there is
    one place that can allocate a number and no way to have a counter without
    having gone through it.
    """
    for name, color, position, category, is_default in _SEED_STATUSES:
        await insert_row(db, "pm_task_statuses", {
            "project_id": project_id, "name": name, "color": color,
            "position": position, "category": category, "is_default": is_default,
        })
    for name, icon, is_default, is_system in _SEED_TYPES:
        await insert_row(db, "pm_task_types", {
            "project_id": project_id, "name": name, "icon": icon,
            "is_default": is_default, "is_system": is_system,
            # WS-27ae / P-28 — the seed stamps the FLAG rather than relying on
            # a later reader recognising the name. Migration 168 backfilled the
            # roots that already existed; this is what keeps new ones true.
            # Derived from `is_system`, not written as a fourth tuple field:
            # `Epic` is the only system type §3.4 has, so a second source of
            # truth in the same literal is a way for them to disagree.
            "is_epic": is_system,
        })
    await insert_row(db, "pm_views", {
        "project_id": project_id, "name": "All tasks", "view_type": "list",
        "config": {"sort_by": "created_at", "filters": {"include_subtree": True}},
        "position": 100.0, "created_by": created_by,
    })
    await seed_order_board(db, project_id, created_by)


@router.post("/nodes", status_code=201)
@_tree_race_as_409
async def create_node(
    payload: ProjectIn, user: UserContext = Depends(get_current_user),
) -> dict:
    values = clean_payload(payload)
    kind = check_node_values(user, values)
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        row = await create_node_in(db, user, vis, values, kind)
        project_id = str(row.id)
        result = row_to_dict(row, ProjectModel)
        # Task 3852 — every node echo carries the flag. Additive (R6).
        await attach_parent_hidden(db, vis, [result])

    await emit("pm.project.created", {"project_id": project_id, "name": values["name"]})
    return result


def check_node_values(user: UserContext, values: dict[str, Any]) -> str:
    """The checks of a new node that need no database. Returns its kind.

    It sets ``name`` (trimmed) and ``created_by`` on *values*. The route and
    ``templates.apply_template`` (WS-39 TPL-1a) both call it before
    :func:`create_node_in`, so a node has one set of rules on every door.
    """
    # WS-55 MCP-G1. A signed agent sends only the keys of `create_project`,
    # and a connection with pins makes no space.
    _narrow_agent_body(user, values, AGENT_NODE_CREATE_FIELDS)
    _refuse_pinned_space(user, values.get("parent_project_id"))
    name = str(values.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="A project needs a name.")
    # RUN_STATES, not PROJECT_STATUSES: the latter still carries the retained
    # `archived` so the pre-restart gateway keeps validating through the deploy
    # window (R6), but accepting it HERE would let a caller set the run state to
    # 'archived' without stamping `archived_at` — reintroducing the two-facts-one-
    # column defect D-PM-25 exists to remove. Filing a project is
    # POST /nodes/{id}/archive.
    validate_choice(values.get("status"), RUN_STATES, "project status")
    validate_choice(values.get("source"), PROJECT_SOURCES, "source")
    validate_choice(values.get("kind"), NODE_KINDS, "node kind")
    validate_icon_slot(values.get("icon_slot"))
    validate_lifecycle_settings(values)
    # WS-39 SP-3a. A new node may name its style. With none, the column
    # DEFAULT gives `flow`.
    validate_work_style(values)
    _refuse_lifecycle_on_child(values, values.get("parent_project_id"))
    values["name"] = name
    values["created_by"] = actor(user)
    return node_kind(values.get("kind"))


async def create_node_in(
    db: Any, user: UserContext, vis: Any, values: dict[str, Any], kind: str,
) -> Any:
    """THE one creator of a ``pm_projects`` row on a member's request.

    It runs in the caller's transaction and returns the new row. It emits
    nothing: the caller emits ``pm.project.created`` after the commit.
    *values* passed :func:`check_node_values` first. ``POST /nodes`` and the
    apply of a template (WS-39 TPL-1a) both create through it.
    """
    name = values["name"]
    parent_id = values.get("parent_project_id")
    parent_row = None
    # PJM-7: the accounts of the lead and of the creator, who both get a role,
    # come before the project, as in a removal.
    gone = await removed_among(db, user.organization_id, [
        values.get("lead"), actor(user) if members_on(user) else None])
    if parent_id:
        # Creating INSIDE a project requires seeing it — otherwise a caller
        # could graft a subtree onto another department by guessing an id,
        # and inherit that department's grants for it.
        parent_row = await load_visible_project(db, vis, str(parent_id))
        # WS-64: nothing is filed under an archived project.
        assert_not_archived(parent_row, then="Create it in")

    # WS-64, task #304. A child of a private tree is private too, so it
    # takes the tree owner's `personal_owner`. Every read tests the node's
    # OWN column (`_visible_projects`, `_AGENT_NOT_PERSONAL_SQL`, the move
    # checks), so an unstamped child read as a team node: an orphan root
    # in each `data:org:read` tree, open to an agent with
    # `include_personal=false`, and free to move into a team space.
    #
    # Only the tree owner may add a node here. `/projects/my/areas` is
    # the personal seam, but the Projects app's Personal space (OP-3)
    # files through this route, so the owner is allowed. Anyone else,
    # an org reader too, gets the same 404 as an unseen parent: a node
    # filed in another member's private tree is a taking act, and a
    # different answer would confirm that the tree exists.
    #
    # Fix round 2. `personal_tree_owner` is the one walk, with the stop
    # rule of migration 297. A team node that 297 kept under a private
    # tree answers None, so its team files nodes under it as team work.
    tree_owner = (
        await personal_tree_owner(db, str(parent_id)) if parent_id else None
    )
    if tree_owner is not None:
        if tree_owner != actor(user).lower():
            raise HTTPException(status_code=404, detail="Project not found")
        values["personal_owner"] = tree_owner

    # The tree grammar (migration 193): space → [folder] → project →
    # [folder] → subproject, and stop. Checked before the org resolve so
    # a bad shape is refused as a shape, not as a permission.
    parent_kind = None
    if parent_id:
        # OP-10 fix round 1: serialize with a convert above the parent.
        await _lock_ancestor_chain(db, str(parent_id))
        # Fix round 2: the parent's kind from after the lock. A convert
        # of the parent that committed while this waited changed it.
        parent_kind = node_kind(await _locked_kind(db, str(parent_id)))
    parent_gen = (
        await _project_generation(db, str(parent_id)) if parent_id else 0
    )
    assert_node_grammar(
        kind=kind,
        parent_kind=parent_kind,
        parent_generation=parent_gen,
        subtree_depth=1 if kind == "project" else 0,
    )

    # Level-gated fields, checked once the level is knowable.
    level = node_level(
        kind, parent_gen + (1 if kind == "project" else 0),
    )
    if values.get("status") is not None:
        assert_run_state_allowed(level)
    _refuse_identity_off_a_space(values, level)
    # WS-64 OP-8 (D-OP-11). The lead IS delete and grant authority, so
    # naming one is a grant write. After the parent's 404.
    await assert_may_name_lead(db, user, parent_row, values.get("lead"))
    refuse_removed(gone)

    # WS-29a. This is the ONE place in the package that decides a tenant:
    # `pm_projects` is the root of every other `pm_*` row, and migration
    # 158's trigger derives the key for all of them from here. Written for
    # a child project too, not just a root — the trigger then REFUSES it if
    # it disagrees with the parent's, which turns "the caller's org and the
    # parent's org differ" into a refused write rather than a silent graft.
    #
    # AFTER the parent check, deliberately: a caller with no organization
    # asking to create inside a project they cannot see must still get R5's
    # 404. Answering 403 first would confirm the project exists.
    values["organization_id"] = require_organization(vis)

    # A SPACE owns its statuses; everything below it inherits until somebody
    # says otherwise (migration 196). Written here rather than defaulted in
    # the table because the default has to be false — the common row is a
    # child — and a root that owns nothing resolves to no statuses at all,
    # which that migration's CHECK refuses outright.
    values["owns_statuses"] = parent_id is None

    row = await insert_row(db, "pm_projects", values)
    project_id = str(row.id)
    if tree_owner is not None:
        # The grant every personal node carries (`mint_personal_child`).
        await grant_personal_owner(db, project_id, tree_owner)

    if parent_id is None:
        await _seed_root(db, project_id, actor(user))
        # A root project starts org-visible so a solo org is not immediately
        # locked out of the thing it just created. It is an ordinary grant
        # row: the importer writes `group:<slug>` instead (§7.1), and
        # removing this one is how scoping starts.
        # PJM-5 (D-OP-18 rule 11): with members on, it starts members-only.
        if not members_on(user):
            await insert_row(db, "pm_project_grants", {
                "project_id": project_id, "subject": "org",
                "created_by": actor(user),
            })
    else:
        # A root gets its board from `_seed_root`.
        await seed_order_board(db, project_id, actor(user))
    if kind == "project" and tree_owner is None:
        # Rule 11: the maker of a space, a project or a sub-project runs it.
        await grant_creator(db, values["organization_id"], project_id, actor(user))
    # PJM-1 (D-OP-18 rule 3). A lead named at the create can open it.
    await grant_lead(db, user, row)

    await record_activity(
        db, activity_type="system", created_by=actor(user),
        project_id=project_id, body=f"Project '{name}' created",
    )
    return row


@router.patch("/nodes/{project_id}")
# WS-39 SP-3a: the style picker writes here. A deadlock or a lock timeout of
# the UPDATE answers 409 and writes nothing, as the other tree writes do.
@_tree_race_as_409
async def patch_node(
    project_id: str, payload: ProjectIn,
    user: UserContext = Depends(get_current_user),
    if_match: str | None = Header(None, alias="If-Match"),
) -> dict:
    """Change the fields of one node.

    WS-55 MCP-G1. ``If-Match`` is the version rule of the task PATCH
    (``core.require_precondition``). A node has no ``fields_at``, so the
    version is ``updated_at`` with strict equality. An absent header passes
    (D-PM-20), so each app call, which sends none, is unchanged. A signed
    agent sends only the keys of ``update_project``.
    """
    values = clean_payload(payload)
    _narrow_agent_body(user, values, AGENT_NODE_PATCH_FIELDS)
    # RUN_STATES, not PROJECT_STATUSES: the latter still carries the retained
    # `archived` so the pre-restart gateway keeps validating through the deploy
    # window (R6), but accepting it HERE would let a caller set the run state to
    # 'archived' without stamping `archived_at` — reintroducing the two-facts-one-
    # column defect D-PM-25 exists to remove. Filing a project is
    # POST /nodes/{id}/archive.
    validate_choice(values.get("status"), RUN_STATES, "project status")
    validate_choice(values.get("source"), PROJECT_SOURCES, "source")
    validate_icon_slot(values.get("icon_slot"))
    validate_lifecycle_settings(values)
    # WS-39 SP-3a. The work style of this node only: no inheritance, and a
    # change deletes nothing (§13.1 rule 2). It writes the one column.
    validate_work_style(values)
    # Re-parenting is a MOVE, with its own cycle check and root re-stamping.
    # Accepting it here as an ordinary field would skip both.
    if "parent_project_id" in values:
        raise HTTPException(
            status_code=422,
            detail="Use POST /projects/nodes/{id}/move to re-parent a project.",
        )
    # A kind is set at creation and never changes: a folder becoming a
    # project (or back) would re-shape the tree without passing the grammar,
    # and every rule in `assert_node_grammar` could be dodged that way.
    if "kind" in values:
        raise HTTPException(
            status_code=422,
            detail="A node's kind is set at creation and cannot change.",
        )

    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        before = await load_visible_project(db, vis, project_id)
        # MCP-G1. After the visibility load, before any write: a caller who
        # cannot see the node gets 404 and never learns from a 412 that it
        # exists (R5). Task 3885: the 412 body names no hidden parent.
        await require_node_precondition(db, vis, before, if_match)
        # WS-64 OP-8 (D-OP-11). A change of lead is a grant write.
        await assert_may_change_lead(db, user, before, values)
        _refuse_lifecycle_on_child(
            values, getattr(before, "parent_project_id", None),
        )
        # Level-gated fields (migrations 193/194): a run state belongs to a
        # project or a subproject, an icon to a space. The generation walk
        # is skipped unless one of those fields is actually offered — a
        # rename must not pay for a recursive query.
        if values.get("status") is not None or any(
            f in values for f in IDENTITY_FIELDS
        ):
            level = node_level(
                node_kind(getattr(before, "kind", None)),
                await _project_generation(db, project_id),
            )
            if values.get("status") is not None:
                assert_run_state_allowed(level)
            _refuse_identity_off_a_space(values, level)
        if not values:
            unchanged = row_to_dict(before, ProjectModel)
            # Task 3852 — every node echo carries the flag. Additive (R6).
            await attach_parent_hidden(db, vis, [unchanged])
            return unchanged
        # §9.8.5: the count is read before the write, because the write takes
        # these tasks off the lists.
        leaving = (
            await open_tasks_leaving(db, vis, project_id)
            if values.get("status") in FINISHED_STATES
            and values["status"] != before.status else None
        )
        after = await update_row(db, "pm_projects", project_id, values)
        if "lead" in values and after.lead != before.lead:
            await grant_lead(db, user, after)
        changes = diff_changes(before, after, _TRACKED_PROJECT_FIELDS)
        if changes:
            # The ONE field_change door (WS-27w) — none of the tracked project
            # fields is FK-valued today, but the door is what keeps that claim
            # checked rather than remembered, and a project-description edit
            # session coalesces like a task's.
            await record_field_change(
                db, created_by=actor(user), project_id=project_id,
                changes=changes,
            )
        result = row_to_dict(after, ProjectModel)
        # Task 3852 — every node echo carries the flag. Additive (R6).
        await attach_parent_hidden(db, vis, [result])
        if leaving is not None:
            # Additive (R6). The client says the count, and Undo sends the
            # previous state back.
            result["finished"] = {
                "open_tasks": leaving, "previous_status": before.status,
            }

    await emit("pm.project.updated", {"project_id": project_id})
    return result


#: The live tasks that sit on one node itself, not on its subtree. An archived
#: task is out of every view, so it does not hold a move back.
_OWN_LIVE_TASKS_SQL = (
    "SELECT count(*) AS own_live_tasks FROM pm_tasks"
    " WHERE project_id = CAST(:pid AS uuid) AND archived_at IS NULL"
)


async def _refuse_space_with_tasks(db: Any, project_id: str, moved: Any) -> None:
    """422 when a move to the top would make a space that holds tasks."""
    row = (await db.execute(
        text(_OWN_LIVE_TASKS_SQL), {"pid": project_id},
    )).first()
    held = int(getattr(row, "own_live_tasks", 0) or 0) if row is not None else 0
    if held:
        name = str(getattr(moved, "name", "") or "").strip() or "This project"
        raise HTTPException(
            status_code=422,
            detail=(
                f"{name} holds {held} task{'s' if held != 1 else ''} of its "
                f"own. At the top it would be a space, and a space holds "
                f"projects, not tasks. Move its tasks into a project first."
            ),
        )


@router.post("/nodes/{project_id}/move")
@_tree_race_as_409
async def move_node(
    project_id: str, payload: MoveProject,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Re-parent or reorder a project.

    Moving a subtree re-stamps ``root_project_id`` on **every task beneath it**,
    because that column is what scopes the types and the task counter.

    ⚠️ **The re-stamp never moved a task between status LANES, and this
    docstring used to claim it did.** ``root_project_id`` and ``status_id`` are
    two columns: rewriting the first left every task pointing at the old space's
    status rows — "lanes that do not exist on the board", the exact failure the
    old text promised this prevented. Measured on the dev database 2026-09-06:
    zero such tasks, because nobody had yet moved a project between two spaces.
    A latent bug, not a theoretical one.

    Fixed below by remapping through :func:`core.remap_task_statuses`, the same
    helper the inherit/override switch uses, so the two cannot disagree about
    where a homeless task goes. The counts come back in the response: a drag
    must not open a modal mid-gesture, so it reports afterwards.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        moved = await load_visible_project(db, vis, project_id)
        new_parent = payload.parent_project_id
        # Task 3852 (§14.9 rule 4). A node whose parent the member cannot see
        # draws at the top, but it is not a root. A move to the top level
        # would pull it out of that parent, a change that the member cannot
        # see the effect of. So it is refused, before the authority check, so
        # a member who is not the lead gets these words too. A move into a
        # project that the member CAN see, and a top-level move of a node
        # whose parent the member sees, go on.
        current_parent = getattr(moved, "parent_project_id", None)
        if not new_parent and current_parent is not None and (
            str(current_parent)
            not in await visible_parent_ids(db, vis, [current_parent])
        ):
            raise HTTPException(
                status_code=403, detail=HIDDEN_PARENT_MOVE_REFUSED,
            )
        if new_parent:
            # The 404 for a destination the caller cannot see. Its kind is
            # read after the lock, below.
            destination = await load_visible_project(db, vis, str(new_parent))
            # WS-64: nothing is moved under an archived project. Moving
            # OUT of one, and a reorder under the same parent, still work.
            if str(new_parent) != str(getattr(moved, "parent_project_id", None) or ""):
                assert_not_archived(destination, then="Move it into")
        await assert_no_project_cycle(db, project_id, new_parent)
        # WS-39 S6b. The line between the company tree and a private one is
        # not crossable in either direction, and nothing checked it before the
        # Areas routes made a personal tree more than one node deep.
        await assert_project_move_keeps_privacy(db, project_id, new_parent)
        # WS-64 OP-8 (D-OP-14). A re-parent changes who sees the subtree, so
        # it needs the lead's authority. A reorder under the same parent
        # does not. After the 404s and the shape refusals, before any write.
        if str(new_parent or "") != str(getattr(moved, "parent_project_id", None) or ""):
            await assert_may_move_project(db, user, moved)

        # The grammar holds through a move, with the subtree's own shape in
        # the sum: a project that carries subprojects cannot land under a
        # project, and a folder cannot land under a folder (migration 193).
        #
        # OP-10 fix round 2. The moved row first, exclusive, and its kind
        # read from the locked row. A convert of this node that committed
        # while the move waited made it a project, and the grammar must see
        # that. Then the chain above the destination, shared. The lock order
        # is the one at ``_lock_ancestor_chain``.
        moved_kind = node_kind(await _locked_kind(db, project_id, exclusive=True))
        parent_kind = None
        if new_parent:
            # OP-10 fix round 1: serialize with a convert above the parent.
            await _lock_ancestor_chain(db, str(new_parent))
            parent_kind = node_kind(await _locked_kind(db, str(new_parent)))
        assert_node_grammar(
            kind=moved_kind,
            parent_kind=parent_kind,
            parent_generation=(
                await _project_generation(db, str(new_parent))
                if new_parent else 0
            ),
            subtree_depth=await _subtree_project_depth(db, project_id),
        )
        # A team project moved to the top becomes a SPACE, and a space holds
        # no tasks (`core.assert_holds_tasks`). So a project that still holds
        # live tasks of its own stays where it is. Its subprojects' tasks are
        # fine: they stay on projects. A personal node is not a team space.
        if (
            new_parent is None
            and getattr(moved, "parent_project_id", None) is not None
            and not getattr(moved, "personal_owner", None)
        ):
            await _refuse_space_with_tasks(db, project_id, moved)

        # ⚠️ Read BEFORE the re-parent — afterwards the walk gives the new
        # answer, and the promotion below needs the lanes this node had.
        old_owner = await status_owner_id(db, project_id)

        # A node promoted to a SPACE has nothing above it to inherit from, so it
        # must own a set. Migration 196's CHECK enforces that, and the constraint
        # fires on the very UPDATE that clears the parent — so the lanes are
        # copied and the flag set FIRST. Copying rather than starting empty is
        # the only answer that keeps the subtree's tasks where they were.
        if new_parent is None and not getattr(moved, "owns_statuses", False):
            await db.execute(
                text(
                    "INSERT INTO pm_task_statuses "
                    "  (project_id, name, color, position, category) "
                    "SELECT CAST(:me AS uuid), s.name, s.color, s.position, "
                    "       s.category FROM pm_task_statuses s "
                    " WHERE s.project_id = CAST(:src AS uuid) "
                    "ON CONFLICT (project_id, name) DO NOTHING"
                ),
                {"me": project_id, "src": old_owner},
            )
            await db.execute(
                text(
                    "UPDATE pm_projects SET owns_statuses = true "
                    " WHERE id = CAST(:id AS uuid)"
                ),
                {"id": project_id},
            )
            # D79 — the node now owns a set, and every set keeps a Done
            # status. `ON CONFLICT DO NOTHING` can keep an old row by name,
            # so the copy alone does not promise one.
            await require_done_status(db, project_id)

        values: dict[str, Any] = {"parent_project_id": new_parent}
        if payload.position is not None:
            values["position"] = payload.position
        row = await update_row(db, "pm_projects", project_id, values)

        new_root = await root_project_id(db, project_id)
        await db.execute(
            text(
                "UPDATE pm_tasks SET root_project_id = CAST(:root AS uuid) "
                "WHERE project_id IN ("
                "  WITH RECURSIVE sub AS ("
                "    SELECT id FROM pm_projects WHERE id = CAST(:pid AS uuid)"
                "    UNION ALL"
                "    SELECT p.id FROM pm_projects p JOIN sub s"
                "      ON p.parent_project_id = s.id"
                "  ) SELECT id FROM sub)"
            ),
            {"root": new_root, "pid": project_id},
        )

        # The lanes, which `root_project_id` above does NOT touch. A no-op when
        # the node carries its own set, because then nothing it holds points
        # outside that set — which is exactly why owning one makes a move safe.
        remapped = await remap_task_statuses(
            db,
            project_id=project_id,
            owner_id=await status_owner_id(db, project_id),
        )
        # WS-39 SP-1. After the re-stamp above, which locks each task of the
        # subtree: a task that left the node of its open cycle leaves it.
        await detach_moved_tasks(db, node_id=project_id, by=actor(user))

        await record_activity(
            db, activity_type="system", created_by=actor(user),
            project_id=project_id,
            body=(
                "Project moved"
                if not remapped["moved"]
                else f"Project moved; {remapped['moved']} task(s) changed status"
            ),
        )
        result = row_to_dict(row, ProjectModel)
        result["statuses_remapped"] = remapped
        # Task 3852 — every node echo carries the flag. Additive (R6).
        await attach_parent_hidden(db, vis, [result])

    await emit("pm.project.moved", {"project_id": project_id})
    return result


#: WS-64 OP-10. Each project directly inside a node, with the longest project
#: chain in its subtree, the child included. One read for every child, so the
#: refusal can name each child that is too deep.
_CHILD_DEPTHS_SQL = (
    "WITH RECURSIVE sub AS ("
    "  SELECT id, id AS branch, name AS branch_name,"
    "         personal_owner IS NULL AS branch_team,"
    "         CASE WHEN coalesce(kind, 'project') = 'project'"
    "           THEN 1 ELSE 0 END AS d"
    "    FROM pm_projects WHERE parent_project_id = CAST(:pid AS uuid)"
    "  UNION ALL"
    "  SELECT p.id, s.branch, s.branch_name, s.branch_team,"
    "         s.d + CASE WHEN coalesce(p.kind, 'project') = 'project'"
    "           THEN 1 ELSE 0 END"
    "    FROM pm_projects p JOIN sub s ON p.parent_project_id = s.id"
    ") SELECT branch, branch_name, bool_and(branch_team) AS branch_team,"
    "   max(d) AS depth FROM sub"
    "   GROUP BY branch, branch_name"
)

#: The timeline words of a conversion.
CONVERTED_BODY = "Converted from a folder to a project"


@router.post("/nodes/{project_id}/convert")
@_tree_race_as_409
async def convert_node(
    project_id: str, payload: ConvertNode,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Turn a folder into a project (WS-64 OP-10, D-OP-16).

    One transaction, and only the kind changes. The projects inside the
    folder become subprojects, because a level is derived from the kind and
    the place (``node_level``), and nothing stored moves.

    ⚠️ **A project below a space needs nothing that a folder lacks.** A
    space owns the status set, the types and the task counter, and every
    node below it reads them from there (migration 196). ``create_node``
    seeds a set only for a new root, and a folder is never a root. So the
    children keep their statuses and their tasks with no write, and the
    new project reads the same set. The run state is the column default
    ``active``. A value outside ``RUN_STATES`` becomes ``active``.

    The grammar decides through :func:`core.assert_folder_converts`, which
    calls ``assert_node_grammar``. The authority is the grant rule
    (``authority.may_convert_node``). The kind is locked first, so two
    calls cannot both convert.
    """
    if payload.to != "project":
        raise HTTPException(
            status_code=422,
            detail="A folder converts only to a project. Send {\"to\": \"project\"}.",
        )
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        node = await load_visible_project(db, vis, project_id)
        await assert_may_convert_node(db, user, node)
        locked = (await db.execute(
            text(
                "SELECT kind, status, parent_project_id FROM pm_projects"
                " WHERE id = CAST(:pid AS uuid) FOR UPDATE"
            ),
            {"pid": project_id},
        )).fetchone()
        if locked is None or node_kind(locked.kind) != "folder":
            raise HTTPException(
                status_code=422,
                detail=f"'{node.name}' is already a project. Only a folder "
                       f"converts to a project.",
            )
        parent_id = locked.parent_project_id
        parent = None
        if parent_id is not None:
            # Fix round 2. The chain above the folder, shared, after the
            # folder's own lock (the order at `_lock_ancestor_chain`). A move
            # of an ancestor holds that ancestor exclusive, so this waits for
            # it and reads the generation it left.
            await _lock_ancestor_chain(db, str(parent_id))
            # The parent's kind, read without the caller's visibility: the
            # shape is a structural fact, as in `_project_generation`.
            parent = (await db.execute(
                text("SELECT kind FROM pm_projects WHERE id = CAST(:pid AS uuid)"),
                {"pid": str(parent_id)},
            )).fetchone()
        children = (await db.execute(
            text(_CHILD_DEPTHS_SQL), {"pid": project_id},
        )).fetchall()
        assert_folder_converts(
            parent_kind=(
                node_kind(getattr(parent, "kind", None))
                if parent_id is not None else None
            ),
            parent_generation=(
                await _project_generation(db, str(parent_id))
                if parent_id is not None else 0
            ),
            children=[(str(c.branch_name), int(c.depth or 0)) for c in children],
            # A team child that migration 297 kept under a personal tree.
            # The owner cannot move it, so the 422 says who can.
            kept=frozenset(
                str(c.branch_name) for c in children
                if getattr(node, "personal_owner", None) and c.branch_team
            ),
        )

        values: dict[str, Any] = {"kind": "project"}
        if locked.status not in RUN_STATES:
            values["status"] = "active"
        after = await update_row(db, "pm_projects", project_id, values)
        await record_activity(
            db, activity_type="system", created_by=actor(user),
            project_id=project_id, body=CONVERTED_BODY,
        )
        result = row_to_dict(after, ProjectModel)
        await attach_can_delete(db, user, [result], kind="project")
        await attach_can_convert(db, user, [result])
        # Task 3852 — every node echo carries the flag. Additive (R6).
        await attach_parent_hidden(db, vis, [result])

    await emit("pm.project.updated", {"project_id": project_id})
    return result


@router.delete("/nodes/{project_id}")
async def delete_node(
    project_id: str, user: UserContext = Depends(get_current_user),
) -> DeleteResponse:
    """Delete a project and everything under it, and say what that was.

    R7/R8. The counts are read BEFORE the delete: afterwards the rows are gone
    and the honest number is unobtainable, which is how a destructive route ends
    up reporting zero.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        node = await load_visible_project(db, vis, project_id)
        # WS-64 OP-8 (D-OP-12). Checked on the project the member names. The
        # sub-projects and the tasks inside it, other members' too, follow.
        await assert_may_delete_project(db, user, node)

        subtree = (await db.execute(
            text(
                "WITH RECURSIVE sub AS ("
                "  SELECT id FROM pm_projects WHERE id = CAST(:pid AS uuid)"
                "  UNION ALL"
                "  SELECT p.id FROM pm_projects p JOIN sub s"
                "    ON p.parent_project_id = s.id"
                ") SELECT count(*) FROM sub"
            ),
            {"pid": project_id},
        )).scalar() or 0
        tasks = (await db.execute(
            text(
                "SELECT count(*) FROM pm_tasks WHERE project_id IN ("
                "  WITH RECURSIVE sub AS ("
                "    SELECT id FROM pm_projects WHERE id = CAST(:pid AS uuid)"
                "    UNION ALL"
                "    SELECT p.id FROM pm_projects p JOIN sub s"
                "      ON p.parent_project_id = s.id"
                "  ) SELECT id FROM sub)"
            ),
            {"pid": project_id},
        )).scalar() or 0
        grants = await count_where(db, "pm_project_grants", "project_id", project_id)

        await db.execute(
            text("DELETE FROM pm_projects WHERE id = CAST(:pid AS uuid)"),
            {"pid": project_id},
        )

    await emit("pm.project.deleted", {"project_id": project_id})
    return DeleteResponse(
        deleted=project_id,
        cascaded={
            # Subprojects include this project itself, so the caller sees the
            # true number of rows that disappeared rather than a count that
            # excludes the one they named.
            "projects": int(subtree),
            "tasks": int(tasks),
            "grants": int(grants),
        },
    )


# ── Archive (WS-27bg) ───────────────────────────────────────────────────────
#
# The other axis (D-PM-25). `status` says whether work is flowing; this says
# whether you want to see it. A project may be archived in any run state, and
# archiving does not change the run state — a paused project that gets filed is
# still paused when it comes back.

#: One project's subtree, itself included. A named constant because this file
#: had two inline copies of it inside `delete_node` and a third would be the
#: point at which they start disagreeing. (Those two are left alone: they are
#: existing code and CLAUDE.md §5 binds new work, not a conformance refactor.)
_SUBTREE_SQL = """
WITH RECURSIVE sub AS (
    SELECT id FROM pm_projects WHERE id = CAST(:pid AS uuid)
    UNION ALL
    SELECT p.id FROM pm_projects p JOIN sub s ON p.parent_project_id = s.id
) SELECT id FROM sub
"""


#: SW-18f (task 5946). The tasks of a subtree that hold a wait for review, in
#: id order. ``{open_nodes}`` keeps the tasks of a node with no ``archived_at``.
#: The org arm is defence in depth beside FORCE RLS (R5).
_WAITING_IN_SUBTREE_SQL = (
    "SELECT t.id FROM pm_tasks t JOIN pm_projects p ON p.id = t.project_id"
    " WHERE t.project_id IN ({sub}) AND t.agent_review_requested_at IS NOT NULL"
    "   AND t.archived_at IS NULL {open_nodes}"
    f"  AND t.organization_id = {BOUND_ORG_SQL}"
    " ORDER BY t.id"
)


async def _bump_review(user: UserContext, recipients: list[str]) -> None:
    """After the commit, move the My Day of each member whose review bell
    changed. Imported here: `agent_runs` imports the projects package."""
    if recipients:
        from gateway.routes.projects.agent_runs import bump_cleared

        await bump_cleared(user, recipients)


async def _waiting_tasks(db: Any, project_id: str, *, open_nodes: bool = False) -> list[str]:
    """The ids of the tasks that wait for review in the subtree of *project_id*."""
    sql = _WAITING_IN_SUBTREE_SQL.format(
        sub=_SUBTREE_SQL, open_nodes="AND p.archived_at IS NULL" if open_nodes else "",
    )
    rows = (await db.execute(text(sql), {"pid": project_id})).fetchall()
    return [str(r.id) for r in rows]


class ArchiveResponse(BaseModel):
    """What the archive touched, per table — the same honesty `DeleteResponse`
    owes, for the same reason: a route that changes what a caller can see says
    how much.

    ``open_tasks`` is a WARNING, never a refusal. Archiving is a filing
    decision, not a claim that the work finished, so unfinished work is
    something the caller should be told about and then allowed to do.
    """

    project_id: str
    archived: bool
    #: Projects whose `archived_at` this call actually stamped or cleared —
    #: excludes any already in the target state, so a double-click reports 0.
    projects: int
    #: Open tasks in the subtree at the moment of archiving. Reported, not acted
    #: on: **no `pm_tasks` row is written by this endpoint** (D-PM-26).
    open_tasks: int
    #: The new ``updated_at`` of the ROOT row, when this call stamped the root.
    #: None when the root was already in the target state. WT-6a: the chat
    #: receipt sends it as ``If-Match`` on its Undo, so the Undo matches this
    #: archive and no later one.
    updated_at: str | None = None


async def _subtree_open_tasks(db: Any, project_id: str) -> int:
    """Open (not closed-category) tasks anywhere under one project."""
    return (await db.execute(
        text(
            f"SELECT count(*) FROM pm_tasks t "
            f"WHERE t.project_id IN ({_SUBTREE_SQL}) "
            f"  AND t.archived_at IS NULL "
            f"  AND NOT EXISTS ("
            f"    SELECT 1 FROM pm_task_statuses s "
            f"    WHERE s.id = t.status_id AND s.category = ANY(:closed))"
        ),
        {"pid": project_id, "closed": list(CLOSING_CATEGORIES)},
    )).scalar() or 0


@router.post("/nodes/{project_id}/archive")
async def archive_node(
    project_id: str, user: UserContext = Depends(get_current_user),
) -> ArchiveResponse:
    """File a project and its subtree out of the default surfaces.

    **The subtree is stamped at write time, and no task row is touched.** Both
    halves are deliberate (migration 171's header carries the full argument):
    stamping tens of project rows keeps every task read a plain indexed join
    instead of a recursive ancestor walk, and D-PM-26 forbids the cascade onto
    `pm_tasks` — thousands of rows, a timeline entry and a delta-sync bump each,
    and a restore problem afterwards.

    Idempotent. A project already archived reports ``projects: 0`` rather than
    422, because a double-clicked Archive button is not an error to teach the
    user about.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        row = await load_visible_project(db, vis, project_id)
        if getattr(row, "personal_owner", None) and not getattr(row, "parent_project_id", None):
            raise HTTPException(
                status_code=422, detail="Your own task root cannot be archived.",
            )
        # PJM-1 (D-OP-18). With members on, a view is not enough.
        await assert_may_archive_project(db, user, row)

        # Counted BEFORE the write, for `delete_node`'s reason: afterwards the
        # honest number is unobtainable and a destructive-ish route ends up
        # reporting zero.
        open_tasks = await _subtree_open_tasks(db, project_id)

        # WT-6a: the ROOT row's `updated_at` moves, as each other node write
        # moves it (`update_row`, `personal.py`'s rename). The If-Match of an
        # Undo is then this archive's own version, and a later archive by
        # another member gets a new one. The descendants keep their stamp.
        touched = (await db.execute(
            text(
                f"UPDATE pm_projects SET archived_at = now(), "
                f"    archived_root_id = CAST(:pid AS uuid), "
                f"    updated_at = CASE WHEN id = CAST(:pid AS uuid) "
                f"        THEN now() ELSE updated_at END "
                f"WHERE id IN ({_SUBTREE_SQL}) AND archived_at IS NULL "
                f"RETURNING id, updated_at"
            ),
            {"pid": project_id},
        )).fetchall()
        stamped = len(touched)
        # SW-18f (task 5946). A task that waits for review stays as it is
        # (D-PM-26), but both decisions refuse it in an archived project. So
        # its bell asks no more. The restore below sends the bell again.
        bells = await close_review_bells_many(db, await _waiting_tasks(db, project_id)) \
            if stamped else []
        root_stamp = next(
            (wire(r.updated_at) for r in touched if str(r.id) == project_id), None,
        )

        if stamped:
            await record_activity(
                db, activity_type="system", created_by=actor(user),
                project_id=project_id,
                body=f"Project '{row.name}' archived",
            )
        result = ArchiveResponse(
            project_id=project_id, archived=True,
            projects=int(stamped), open_tasks=int(open_tasks),
            updated_at=root_stamp,
        )

    if stamped:
        await _bump_review(user, bells)
        await emit("pm.project.archived", {"project_id": project_id})
    return result


@router.post("/nodes/{project_id}/unarchive")
async def unarchive_node(
    project_id: str, user: UserContext = Depends(get_current_user),
    if_match: str | None = Header(None, alias="If-Match"),
) -> ArchiveResponse:
    """Bring a project and everything its archive filed back.

    Clears exactly the rows this project's archive stamped
    (``archived_root_id = :pid``), which is what the column exists for: a
    subproject somebody had ALREADY archived on its own carries its own id
    there and survives, instead of being silently un-filed by an ancestor's
    restore.

    🔴 **A project swept in by an ancestor's archive is REFUSED, not
    half-restored.** Lifting one child out of its parent's archive leaves a
    visible subtree inside a filed one — an incoherent state that would then
    need explaining forever. Refusing it and naming the ancestor is the same
    move ``_refuse_lifecycle_on_child`` makes: keep the incoherent case
    unreachable rather than merely documented.

    ``If-Match`` (one_assistant_context.md §9.4 WT-6a) is the rule of
    :func:`patch_node`. A node has no ``fields_at``, so the version is
    ``updated_at`` with strict equality. :func:`archive_node` and this route
    both stamp ``updated_at`` on the root row. The Undo of a chat receipt
    sends the stamp that its archive answered. So a later restore, a later
    archive or a field change answers 412 and restores nothing. An absent
    header passes (D-PM-20).
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        row = await load_visible_project(db, vis, project_id)
        # After the visibility load: a caller who cannot see the node gets
        # 404 and never learns from a 412 that it exists (R5). Task 3885: the
        # 412 body names no hidden parent.
        await require_node_precondition(db, vis, row, if_match)
        await assert_may_archive_project(db, user, row)

        if getattr(row, "archived_at", None) is None:
            return ArchiveResponse(
                project_id=project_id, archived=False, projects=0,
                open_tasks=await _subtree_open_tasks(db, project_id),
            )

        origin = getattr(row, "archived_root_id", None)
        if origin is not None and str(origin) != project_id:
            # Task 6484: a hidden origin is never named, also by its id.
            if str(origin) not in await visible_parent_ids(db, vis, [origin]):
                raise HTTPException(
                    status_code=422, detail=HIDDEN_ARCHIVE_ROOT_REFUSED,
                )
            raise HTTPException(
                status_code=422,
                detail=(
                    f"This project was filed as part of project {origin}'s "
                    f"archive. Unarchive that project instead — restoring this "
                    f"one alone would leave it visible inside an archived tree."
                ),
            )

        # WT-6a: as in `archive_node`, the root row's `updated_at` moves, so
        # an Undo token of the archive before this restore answers 412.
        cleared = (await db.execute(
            text(
                "UPDATE pm_projects SET archived_at = NULL, "
                "    archived_root_id = NULL, "
                "    updated_at = CASE WHEN id = CAST(:pid AS uuid) "
                "        THEN now() ELSE updated_at END "
                "WHERE archived_root_id = CAST(:pid AS uuid)"
            ),
            {"pid": project_id},
        )).rowcount or 0

        woken: list[str] = []
        if cleared:
            await record_activity(
                db, activity_type="system", created_by=actor(user),
                project_id=project_id,
                body=f"Project '{row.name}' unarchived",
            )
            # SW-18f (task 5946). The archive closed the review bells and kept
            # the waits. Each task of a node that is open again, and not on
            # the shelf, asks again, with one new bell (never a second one).
            for task_id in await _waiting_tasks(db, project_id, open_nodes=True):
                woken.extend(await restore_review_bell(db, task_id, user=user))
        result = ArchiveResponse(
            project_id=project_id, archived=False, projects=int(cleared),
            open_tasks=await _subtree_open_tasks(db, project_id),
        )

    if cleared:
        await _bump_review(user, sorted(set(woken)))
        await emit("pm.project.unarchived", {"project_id": project_id})
    return result


# ── Grants ──────────────────────────────────────────────────────────────────

@router.get("/nodes/{project_id}/grants")
async def list_grants(
    project_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """The grants on one project, and what the chat needs before a grant card.

    WS-64 OP-6b, fix round 1. Each row carries ``yours``: the grant names the
    caller, ``org``, or a group of the caller. ``you_see_all`` is true for a
    caller who sees every project (``data:org:read``). ``groups`` lists the
    groups of the organization, so the chat refuses an unknown group before
    its card. The routes decide, and these fields only describe.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        node = await load_visible_project(db, vis, project_id)
        rows = (await db.execute(
            text(
                "SELECT * FROM pm_project_grants "
                "WHERE project_id = CAST(:pid AS uuid) ORDER BY subject"
            ),
            {"pid": project_id},
        )).fetchall()
        mine = {"org", (vis.email or "").lower(), *(g.lower() for g in vis.groups)}
        out = []
        for r in rows:
            item = _grant_echo(user, r)
            item["yours"] = str(item.get("subject") or "").lower() in mine
            out.append(item)
        answer = {
            "rows": out, "total": len(rows),
            "you_see_all": bool(vis.unrestricted),
            "groups": await org_groups(db, getattr(node, "organization_id", None)),
        }
        if members_on(user):
            # PJM-1 (D-OP-18 rule 6). Who to ask, by name.
            from gateway.routes.people.core import names_of

            admins = await project_admins(db, vis.organization_id, project_id)
            names = await names_of(db, admins)
            answer["admins"] = [{"address": a, "name": names.get(a)} for a in admins]
        return answer


@router.get("/nodes/{project_id}/audience")
async def read_project_audience(
    project_id: str,
    people: str = Query(default="", max_length=4000),
    beyond: str = Query(default="", max_length=64),
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Who can open a project, and who a change would open it to (WS-67 RX-1).

    The chat reads it before a card in a chat that read outside mail, because a
    grant row does not answer this: a grant on a parent counts, and so does a
    group. *people* is a comma list of addresses. *beyond* is the project that a
    move leaves. The caller must see each project, and the 404 is the same for
    each (R5). It writes nothing.
    """
    asked = list(dict.fromkeys(p.strip().lower() for p in people.split(",") if p.strip()))
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        node = await load_visible_project(db, vis, project_id)
        if beyond:
            await load_visible_project(db, vis, beyond)
        answer = await project_audience(
            db, str(node.id), vis.organization_id, people=asked,
            beyond=str(beyond).strip().lower(),
        )
        scope = await assign_scope(db, user, node.id) if asked else None
        if scope is not None:
            # PJM-4 (rule 10): the card of an assign names who becomes a member.
            answer["joins"] = scope.joiners(user, asked)
            answer["may_add"] = scope.may_add
            # The chat quotes the reason, and it never writes its own.
            answer["refused"] = "" if scope.may_add else ASSIGN_ADD_REFUSED
            if scope.may_add and (gone := await removed_among(
                    db, user.organization_id, answer["joins"], hold=False)):
                # PJM-7: a Confirm could only fail.
                answer["may_add"] = False
                answer["refused"] = REMOVED_REFUSED.format(who=", ".join(gone))
        return answer


def _grant_echo(user: UserContext, row: Any) -> dict:
    """One grant for an answer. The role shows only while it has an effect."""
    item = row_to_dict(row, GrantModel)
    if not members_on(user):
        item.pop("role", None)
    return item


async def _grant_with_role(
    db: Any, user: UserContext, project_id: str, subject: str, role: str,
) -> Any:
    """Write one grant with its role, and keep one project admin (rule 8).

    The caller holds :func:`authority.lock_grants`, so the role that this reads
    is the committed one.
    """
    held = (await db.execute(
        text(
            "SELECT role FROM pm_project_grants "
            "WHERE project_id = CAST(:pid AS uuid) AND subject = :subject"
        ),
        {"pid": project_id, "subject": subject},
    )).fetchone()
    row = (await db.execute(
        text(
            "INSERT INTO pm_project_grants (project_id, subject, created_by, role) "
            "VALUES (CAST(:pid AS uuid), :subject, :who, :role) "
            "ON CONFLICT (project_id, subject) DO UPDATE SET role = "
            "EXCLUDED.role RETURNING *"
        ),
        {"pid": project_id, "subject": subject, "who": actor(user), "role": role},
    )).fetchone()
    if held is not None and role != "admin":
        await assert_admin_remains(db, user, project_id, held.role)
    return row


@router.post("/nodes/{project_id}/grants", status_code=201)
async def create_grant(
    project_id: str, payload: GrantIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Grant a subject access to this project's subtree.

    A caller-reachable creation path is deliberate, not implied: WS-14 C1's
    review found an acceptance that could go green with no way to create a
    grant at all, and the same hole here would make every scoping test a
    fixture INSERT proving nothing about the API.
    """
    subject = validate_grant_subject(payload.subject)
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        node = await load_visible_project(db, vis, project_id)
        # PJM-1. The lock comes before the right is read. A person whose role a
        # second writer takes away at this moment must not write it back.
        # PJM-7: the account comes before the project, as in a removal.
        gone = await removed_among(db, getattr(node, "organization_id", None), [subject])
        await lock_grants(db, user, project_id)
        # WS-64 OP-8 (D-OP-11). A lead or a Projects admin, nobody else.
        # OP-6b fix round 1: never on a personal tree, for anyone.
        # PJM-3: or a person who joins an open project.
        await assert_may_add_grant(db, user, node, subject, payload.role)
        refuse_removed(gone)
        # OP-6b fix round 1: a group that does not exist lets nobody in.
        await assert_grant_group_exists(
            db, getattr(node, "organization_id", None), subject,
        )
        # PJM-1 (D-OP-18). No role keeps the stored one, and None is always
        # the answer with the flag off.
        role = grant_role(user, subject, payload.role)
        if role is None:
            row = (await db.execute(
                text(
                    "INSERT INTO pm_project_grants (project_id, subject, created_by) "
                    "VALUES (CAST(:pid AS uuid), :subject, :who) "
                    "ON CONFLICT (project_id, subject) DO UPDATE SET subject = "
                    "EXCLUDED.subject RETURNING *"
                ),
                {"pid": project_id, "subject": subject, "who": actor(user)},
            )).fetchone()
        else:
            row = await _grant_with_role(db, user, project_id, subject, role)
        await record_activity(
            db, activity_type="system", created_by=actor(user),
            project_id=project_id,
            body=f"Granted to {subject}" + (
                " as a project admin" if role == "admin" else ""
            ),
            # The undo of a plan keeps an access that somebody gave by hand
            # (``plan_apply._HELD_SQL``). The upsert above keeps the row id.
            meta={"granted": subject},
        )
        return _grant_echo(user, row)


async def revoke_grant_in(
    db: Any, user: UserContext, node: Any, grant_id: str, *,
    only_if_unused: bool = False,
) -> str:
    """The ONE core of a revoke, inside the caller's transaction. It returns
    the subject.

    Two callers: :func:`delete_grant`, and the undo of a plan
    (``plan_apply.py``, WS-39 EM-2). *node* is a row that the caller loaded
    through ``load_visible_project``. Each refusal comes before the delete,
    except the last-admin rule, whose raise rolls the delete back.
    """
    project_id = str(node.id)
    # WS-64 OP-8 (D-OP-11) and OP-6b. The owner's own grant on a
    # personal tree never goes; a stray grant there may be removed,
    # because a revoke only makes the tree more private.
    await lock_grants(db, user, project_id)
    found = (await db.execute(
        text(
            "SELECT subject, role, created_at FROM pm_project_grants "
            "WHERE id = CAST(:gid AS uuid) AND project_id = CAST(:pid AS uuid)"
        ),
        {"gid": grant_id, "pid": project_id},
    )).fetchone()
    if found is None:
        raise HTTPException(status_code=404, detail="Grant not found")
    await assert_may_revoke_grant(db, user, node, found.subject)
    if only_if_unused and (
        found.role == "admin"
        or await got_tasks(db, user, project_id, found.subject, found.created_at)
    ):
        raise HTTPException(status_code=409, detail=GRANT_IN_USE)
    row = (await db.execute(
        text(
            "DELETE FROM pm_project_grants "
            "WHERE id = CAST(:gid AS uuid) AND project_id = CAST(:pid AS uuid) "
            "RETURNING subject"
        ),
        {"gid": grant_id, "pid": project_id},
    )).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Grant not found")
    await assert_admin_remains(db, user, project_id, getattr(found, "role", None))
    await record_activity(
        db, activity_type="system", created_by=actor(user),
        project_id=project_id, body=f"Revoked {row.subject}",
    )
    return str(row.subject)


@router.delete("/nodes/{project_id}/grants/{grant_id}")
async def delete_grant(
    project_id: str, grant_id: str,
    user: UserContext = Depends(get_current_user),
    only_if_unused: bool = False,
) -> dict:
    """Take back one grant.

    *only_if_unused* is for the Undo of an assign (PJM-4). It answers 409 when
    the person got the role ``admin`` since, or got another task of the project.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        node = await load_visible_project(db, vis, project_id)
        subject = await revoke_grant_in(
            db, user, node, grant_id, only_if_unused=only_if_unused)
        return {"deleted": grant_id, "subject": subject}
