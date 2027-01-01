"""Projects · own apps in ``my_work`` and in an agent's claim (WS-MCP SW-45).

Spec: ``project-docs/specs/agent_coordination.md`` §3.10.1 and SW-45.

    GET /projects/my/own-app-free

**Own apps.** The projects where the member is a lead, of the project or of
an ancestor, by the rule of ``authority.py``. A role does not count. This
module asks ``authority.own_apps`` and ``authority.app_owner``, and it names
no lead column of its own (``tests/unit/test_app_ownership_seam.py``).

**The flag.** ``AGENT_CLAIM_SCOPE_MODES`` maps an organization to ``off``,
``warn`` or ``refuse``. The one reader is
``acb_auth.agent_oauth.claim_scope_mode``. It reads the settings at each call,
so a SIGHUP reload of the gateway applies a change. Off, the default, the
route answers no rows and the claim does not change. The policy key
``claim_scope_mode`` of the policy store does not read the flag yet
(``agent_policies.FLAGS_NOT_YET``), and the claim does not read that key.

**The route.** Up to :data:`OWN_APP_FREE_MAX` tasks of the own apps that the
member can see, that have no assignee, that no open run holds and that no
open task blocks. The status category is ``backlog``, ``todo`` or
``in_progress``, the categories of ``my_work``. A task in or below a done or
a stopped project is not free (``core.on_lists_clause``, task 7243). The best priority comes
first (``core.PRIORITY_RANK_SQL``), then the oldest. Each row is a task row
with ``app_project``: the id and the name of the nearest own app above it.
The MCP ``my_work`` lists them after the assigned rows, with the reason
``own_app_free``.

**The claim.** Only an agent claim (``UserContext.agent``) is checked. A
task that is assigned to the session member always passes, because someone
chose that member. A task that is assigned only to other people, to a
colleague with a grant or to an ``agent:<name>`` key, is checked as a free
task is (review P1 of 2026-11-17). Three more passes hold for the session
member only: a run that the member queued on the task for this connection,
a task in the member's own personal tree, and a task that the member
created (:func:`check_claim_scope`). Outside the own apps:

* ``warn``: the claim works. The answer has ``warning`` and
  ``outside_apps`` (``{"lead": <email or null>}``), and the timeline of the
  task gets ONE ``system`` row (:func:`record_outside_claim`).
* ``refuse``: 403, detail ``{"error": "outside_apps", "message": ...,
  "lead": ...}``, and nothing is written.

The tenant and the member come from the session, never from request input
(R5). Fence: ``tests/unit/test_agent_claim_scope_r8.py`` (R8).
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from acb_auth.agent_oauth import claim_scope_mode
from fastapi import Depends, HTTPException
from gateway.routes.projects.authority import (
    app_owner,
    in_own_personal_tree,
    made_by_member,
    own_apps,
)
from gateway.routes.projects.core import (
    PRIORITY_RANK_SQL,
    _tenant_session,
    actor,
    on_lists_clause,
    record_activity,
    resolve_visibility,
    router,
    task_rows,
    task_visibility_clause,
)
from gateway.routes.projects.filters import (
    BOUND_ORG_SQL,
    attach_relation_counts,
    unheld_clause,
)
from sqlalchemy import text

#: The most ``own_app_free`` rows of one ``my_work`` (§3.10.1).
OWN_APP_FREE_MAX = 5
#: The candidates that the route reads before it drops the blocked ones.
_CANDIDATES = 25
#: The status categories of a free task: the categories of ``my_work``.
FREE_CATEGORIES: tuple[str, ...] = ("backlog", "todo", "in_progress")

#: The code of the 403 in mode ``refuse``. The MCP edge maps it to a fixed
#: text of its own (``agent_edge.tools.outside_apps_refusal``), and its copy
#: ``agent_edge.tools.CLAIM_OUTSIDE_APPS`` has a pin test.
OUTSIDE_APPS = "outside_apps"
#: ``meta.kind`` of the timeline row of a claim outside the own apps.
OUTSIDE_APPS_KIND = "claim_outside_apps"


def _free_sql(vis: Any) -> str:
    """The candidate tasks of the own apps. ``:own`` is the list of the
    project ids, and the app of each row is read in Python."""
    categories = ", ".join(f"'{c}'" for c in FREE_CATEGORIES)
    return (
        "SELECT t.* FROM pm_tasks t"
        " JOIN pm_task_statuses s ON s.id = t.status_id"
        " WHERE t.project_id = ANY(CAST(:own AS uuid[]))"
        "   AND t.archived_at IS NULL"
        # Review P1: `archive_node` files the project and its subtree, and
        # stamps no task. So a task of a filed project leaves this list by
        # the project, as `filters.build_task_filters` does (WS-27bg).
        "   AND EXISTS (SELECT 1 FROM pm_projects p"
        "               WHERE p.id = t.project_id AND p.archived_at IS NULL)"
        # Task 7243: nor a task in or below a done or a stopped project.
        f"  AND {on_lists_clause('t')}"
        f"  AND s.category IN ({categories})"
        "   AND NOT EXISTS (SELECT 1 FROM pm_task_assignees a WHERE a.task_id = t.id)"
        f"  AND {unheld_clause()}"
        f"  AND {task_visibility_clause(vis)}"
        f" ORDER BY {PRIORITY_RANK_SQL} DESC, t.created_at ASC, t.id ASC"
        " LIMIT :n"
    )


def scope_mode(user: Any) -> str:
    """The claim scope of the caller's organization, from the session."""
    return claim_scope_mode(getattr(user, "organization_id", None))


async def free_rows(db: Any, user: Any, vis: Any, *,
                    limit: int = OWN_APP_FREE_MAX) -> list[dict[str, Any]]:
    """The free tasks of the member's own apps, best priority first."""
    apps = await own_apps(db, user)
    if not apps:
        return []
    found = (await db.execute(
        text(_free_sql(vis)),
        {"own": list(apps), "n": _CANDIDATES, **vis.params},
    )).fetchall()
    rows = await task_rows(db, vis, found)
    await attach_relation_counts(db, rows, vis)
    rows = [r for r in rows if not r.get("blocked_by_count")][:limit]
    names = await _app_names(db, vis, {apps[str(r["project_id"])] for r in rows})
    for row in rows:
        app_id = apps[str(row["project_id"])]
        # Review P2: an app that the caller cannot see, such as the parent of
        # a pinned project, gives no id and no name.
        row["app_project"] = (
            {"id": app_id, "name": names[app_id]} if app_id in names
            else {"id": None, "name": None})
    return rows


async def _app_names(db: Any, vis: Any, ids: set[str]) -> dict[str, str]:
    """The names of the apps *ids* that *vis* can see. An id that *vis*
    cannot see has no key (review P2)."""
    if not ids:
        return {}
    found = (await db.execute(
        text("SELECT id, name FROM pm_projects WHERE id = ANY(CAST(:ids AS uuid[]))"
             f" AND {vis.project_clause('id')}"),
        {"ids": sorted(ids), **vis.params},
    )).fetchall()
    return {str(r.id): str(r.name or "") for r in found}


@router.get("/my/own-app-free")
async def own_app_free(user: UserContext = Depends(get_current_user)) -> dict:
    """The free tasks of the caller's own apps (SW-45). See the module."""
    if scope_mode(user) == "off":
        return {"rows": []}
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        rows = await free_rows(db, user, vis)
    return {"rows": rows}


def warning_text(lead: str | None) -> str:
    """The ``warning`` of a claim outside the own apps. The lead is an email
    from ``pm_projects``, and the rest of the text is fixed."""
    if lead:
        return (f"This task is outside your apps. Its app lead is {lead}."
                " The task timeline records this claim.")
    return ("This task is outside your apps, and its app has no lead."
            " The task timeline records this claim.")


#: The message of the 403 in mode ``refuse``. The edge shows its own text.
REFUSED_TEXT = (
    "This task is outside your apps. Ask its app lead to assign it to you,"
    " or take a task from my_work.")


async def check_claim_scope(db: Any, user: Any, task: Any,
                            current: set[str], vis: Any) -> dict[str, Any] | None:
    """The scope check of an agent hold, before any write. (SW-45.)

    The ONE check of three routes, so that ``refuse`` has no second door
    (review P1): ``claim_task``, an agent's ``set_assignees`` that adds its
    own member, and an agent's ``start_agent_run``. *task* is the row that
    the route loaded, with ``id``, ``project_id`` and ``created_by``.

    A task passes when one of these holds for the session member:

    1. The task is assigned to the member. An assignee that is another
       member, a colleague with a grant or an ``agent:<name>`` key is not a
       pass (review P1 of 2026-11-17). Otherwise an agent assigns
       ``agent:x`` first, and then claims.
    2. The member created the task (:func:`authority.made_by_member`).
    3. The member queued an open run on the task for this connection
       (:func:`queued_by_member`).
    4. The task is in an own app (:func:`authority.app_owner`).
    5. The task is in the member's own personal tree
       (:func:`authority.in_own_personal_tree`).

    The checks with no query go first, then the one indexed read of the
    runs, then the two walks. A hold costs at most four reads, and no read
    for each row.

    ``None`` lets the hold go with no note. A dict is a hold in mode
    ``warn``: the hold goes, and the caller writes
    :func:`record_outside_claim` and adds :func:`apply_warning`. In mode
    ``refuse`` it raises the 403. *current* is the set of assignees that the
    route read before its write. *vis* is the caller's visibility: the lead
    of a project outside it is ``None`` (review P2).
    """
    if getattr(user, "agent", None) is None or holds_task(user, current):
        return None
    mode = scope_mode(user)
    if mode == "off":
        return None
    if made_by_member(task, user):
        return None
    if await queued_by_member(db, user, _field(task, "id")):
        return None
    project_id = _field(task, "project_id")
    lead, own = await app_owner(db, user, project_id, vis=vis)
    if own or await in_own_personal_tree(db, user, project_id):
        return None
    if mode == "refuse":
        raise HTTPException(status_code=403, detail={
            "error": OUTSIDE_APPS, "message": REFUSED_TEXT, "lead": lead})
    return {"lead": lead}


def _field(row: Any, name: str) -> Any:
    return row.get(name) if isinstance(row, dict) else getattr(row, name, None)


#: The statuses of a run that a person queued and that is still open for
#: its agent. ``stopping`` is out, because the member asked the run to stop.
#: A completed, stopped, failed, abandoned or released run is out too.
QUEUED_RUN_STATUSES: tuple[str, ...] = ("created", "in_progress", "awaiting")

#: A run that the member queued on the task for this connection. The member
#: start of ``agent_runs.start_agent_run`` (``via is None``) is the one
#: writer that sets ``started_by`` to the member's email. Each run that an
#: agent opens (a start, a claim, ``ask_on_task``, an archive request) has
#: ``started_by`` ``mcp:<slug>``, so it never matches. The org arm is
#: defence in depth beside FORCE RLS.
_QUEUED_RUN_SQL = (
    "SELECT 1 FROM pm_agent_runs r"
    f" WHERE r.organization_id = {BOUND_ORG_SQL}"
    "   AND r.task_id IS NOT NULL"
    "   AND r.task_id = CAST(:tid AS uuid)"
    "   AND lower(r.member_email) = :me"
    "   AND lower(btrim(r.started_by)) = :me"
    "   AND r.connection_id = CAST(:cid AS uuid)"
    "   AND r.status = ANY(:queued)"
    " LIMIT 1"
)


async def queued_by_member(db: Any, user: Any, task_id: Any) -> bool:
    """True when the session member queued an open run on *task_id* for the
    session's own connection. (SW-45.)

    The member, the connection and the tenant come from the session, never
    from request input (R5). A colleague's run, a run that an agent started
    and a run that has ended do not count.
    """
    agent = getattr(user, "agent", None)
    connection = getattr(agent, "connection_id", None) if agent is not None else None
    me = actor(user).strip().lower()
    if not task_id or not connection or me in ("", "anonymous"):
        return False
    found = (await db.execute(text(_QUEUED_RUN_SQL), {
        "tid": str(task_id), "me": me, "cid": str(connection),
        "queued": list(QUEUED_RUN_STATUSES),
    })).fetchone()
    return found is not None


def holds_task(user: Any, current: set[str]) -> bool:
    """True when the session member is in *current*, in lower case."""
    me = actor(user).strip().lower()
    return me in {str(c).strip().lower() for c in current}


async def record_outside_claim(db: Any, user: Any, task_id: str,
                               note: dict[str, Any]) -> None:
    """Write the ONE timeline row of a claim outside the own apps."""
    await record_activity(
        db, activity_type="system", created_by=actor(user), task_id=task_id,
        body=warning_text(note.get("lead")),
        meta={"kind": OUTSIDE_APPS_KIND, "lead": note.get("lead"), "mode": "warn"},
    )


def apply_warning(result: dict[str, Any], note: dict[str, Any]) -> None:
    """Add the warning of *note* to the claim *result*. A warning that the
    claim already holds (SW-63) stays first."""
    text_ = warning_text(note.get("lead"))
    prior = result.get("warning")
    result["warning"] = f"{prior} {text_}" if isinstance(prior, str) and prior else text_
    result["outside_apps"] = {"lead": note.get("lead")}
