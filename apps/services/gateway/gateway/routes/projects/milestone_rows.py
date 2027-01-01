"""The milestone of each task row (WS-39 EM-7, ``project_management_app.md``
§13.10.6).

A list view groups work by milestone and draws it on a card. A row carries only
its direct parent, so a subtask two levels down cannot find its milestone in
the browser: the middle task can be on another page, or outside the filter.

``attach_milestone`` adds one key, ``milestone``, to each row:

* ``None``: the task is below no milestone.
* ``{"archived": True, "direct"}``: the nearest milestone is archived. The
  task keeps its place under it, and the screens draw it under no milestone.
* ``{"id", "title", "direct"}``: the nearest milestone above it, which the
  reader can see. ``direct`` says that the milestone is its parent.
* ``{"hidden": True, "direct"}``: the nearest milestone is one that the reader
  cannot see. No id and no title leave the database for it.

Only while ``PROJECTS_PLAN_VIEW_ORGS`` holds the org. Off, no key and no query,
so the wire is as it was. The organization comes from the visibility of the
session, never from request input (R5).

EM-14a (§13.10.12). ``milestone_key_sql`` says the same thing inside a WHERE and
a GROUP BY: the filter ``milestone_id`` and the axis ``milestone`` of
``GET /projects/tasks/stats``. All of them share the one walk, ``_walk``. A
milestone below an archived one does not exist for the group: its tasks are in
no milestone, as the screens draw them. A parent between a task and its
milestone that is hidden or archived does not stop the walk.
"""

from __future__ import annotations

import uuid
from typing import Any

from acb_auth import agent_oauth
from fastapi import HTTPException
from gateway.routes.projects.core import EPIC_TYPE_NAME, task_visibility_clause
from gateway.routes.projects.flags import plan_view_allowed
from sqlalchemy import text

#: A walk up the parents stops here. It is the depth cap of the plan read.
_MAX_DEPTH = 50

#: The one SQL test of a milestone. It is the SQL of ``core.is_epic_type``: the
#: flag of the type, and the seed name for a row that the flag did not reach.
_IS_MILESTONE = (
    "EXISTS (SELECT 1 FROM pm_task_types ty WHERE ty.id = {a}.type_id"
    " AND (ty.is_epic OR (ty.is_system AND ty.name = :milestone_type)))"
)

#: ``top_level`` plus the direct tasks of a milestone (EM-7). With Subtasks =
#: Hidden, work that somebody put in a milestone must not disappear.
TOP_OR_IN_MILESTONE = (
    "(t.parent_task_id IS NULL OR EXISTS (SELECT 1 FROM pm_tasks mp"
    "   WHERE mp.id = t.parent_task_id AND mp.organization_id = t.organization_id"
    f"     AND {_IS_MILESTONE.format(a='mp')}))"
)



def _walk(first: str) -> str:
    """THE one walk from a task to its milestone. *first* gives the start rows:
    ``start``, ``node`` (the direct parent) and ``depth`` 1. The walk stops at
    the first milestone, so the row kept is the nearest one."""
    return f"""
WITH RECURSIVE up AS (
    {first}
    UNION ALL
    SELECT up.start, p.parent_task_id, up.depth + 1 FROM up
      JOIN pm_tasks p ON p.id = up.node
       AND p.organization_id = CAST(:vis_org AS uuid)
     WHERE p.parent_task_id IS NOT NULL AND up.depth < {_MAX_DEPTH}
       AND NOT {_IS_MILESTONE.format(a="p")}
)"""


#: One statement for a whole page.
_SQL = _walk("""SELECT t.id AS start, t.parent_task_id AS node, 1 AS depth FROM pm_tasks t
     WHERE t.id = ANY(CAST(:ids AS uuid[]))
       AND t.organization_id = CAST(:vis_org AS uuid)
       AND t.parent_task_id IS NOT NULL""") + """
SELECT up.start, up.depth, ({visible}) AS seen,
       (t.archived_at IS NOT NULL) AS archived,
       CASE WHEN ({visible}) AND t.archived_at IS NULL THEN t.id END AS id,
       CASE WHEN ({visible}) AND t.archived_at IS NULL THEN t.title END AS title
  FROM up
  JOIN pm_tasks t ON t.id = up.node AND t.organization_id = CAST(:vis_org AS uuid)
 WHERE {is_milestone}
"""


async def attach_milestone(
    db: Any, vis: Any, rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Fill each row's ``milestone``, mutating and returning the list."""
    if not plan_view_allowed(getattr(vis, "organization_id", None)):
        return rows
    for row in rows:
        row["milestone"] = None
    wanted = sorted({str(r["id"]) for r in rows if r.get("parent_task_id")})
    if not wanted:
        return rows
    sql = _SQL.format(
        is_milestone=_IS_MILESTONE.format(a="t"),
        visible=task_visibility_clause(vis, "t"),
    )
    found = {
        str(r.start): r for r in (await db.execute(
            text(sql),
            {"ids": wanted, "milestone_type": EPIC_TYPE_NAME, **vis.params},
        )).fetchall()
    }
    for row in rows:
        hit = found.get(str(row["id"]))
        if hit is None:
            continue
        direct = hit.depth == 1
        if not hit.seen:
            row["milestone"] = {"hidden": True, "direct": direct}
        elif hit.archived:
            row["milestone"] = {"archived": True, "direct": direct}
        else:
            row["milestone"] = {"id": str(hit.id), "title": hit.title, "direct": direct}
    return rows


async def attach_milestone_for_agent(
    db: Any, vis: Any, rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """:func:`attach_milestone` for an outside agent, and nothing for a person.

    EM-14a (§13.10.12 rule 3). A task carries the id of its parent, and that
    parent can be a milestone that the reader cannot see. The edge reads
    ``{"hidden", "direct"}`` here and sends no id of the parent
    (``agent_edge.tools._shown_parent``)."""
    return rows if vis.agent is None else await attach_milestone(db, vis, rows)


# ── EM-14a: the filter and the axis ─────────────────────────────────────────

#: The value of ``milestone_id`` for the tasks in no milestone.
NO_MILESTONE = "none"


def milestone_key_sql(vis: Any) -> str:
    """The key of the milestone of the task ``t``, as one SQL value:

    * NULL: the task is in no milestone, or its milestone is archived.
    * the id of the milestone, when the reader can see it.
    * ``MILESTONE_HIDDEN_KEY``: a milestone that the reader cannot see. The
      database makes the word, so no id of a hidden milestone reaches a group,
      a sort or a log. All hidden milestones are one group.
    * ``MILESTONE_ITSELF_KEY``: the task is a milestone.

    The filter compares this value and the axis groups by it, so a group and
    the list of the same milestone read one set. Binds ``:milestone_type`` and
    the params of *vis*."""
    first = ("SELECT t.id AS start, t.parent_task_id AS node, 1 AS depth"
             " WHERE t.parent_task_id IS NOT NULL")
    return (
        f"(CASE WHEN {_IS_MILESTONE.format(a='t')}"
        f" THEN '{agent_oauth.MILESTONE_ITSELF_KEY}' ELSE ({_walk(first)}"
        f" SELECT CASE WHEN NOT ({task_visibility_clause(vis, 'ms')})"
        f" THEN '{agent_oauth.MILESTONE_HIDDEN_KEY}'"
        " WHEN ms.archived_at IS NULL THEN CAST(ms.id AS text) END"
        " FROM up JOIN pm_tasks ms ON ms.id = up.node"
        " AND ms.organization_id = CAST(:vis_org AS uuid)"
        f" WHERE {_IS_MILESTONE.format(a='ms')} LIMIT 1) END)"
    )


def require_milestones(user: Any) -> None:
    """404 while the plan flag does not hold the org of the session."""
    if not plan_view_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail=agent_oauth.MILESTONES_OFF)


def check_milestone_filter(milestone_id: str | None, user: Any) -> str | None:
    """The ``milestone_id`` of a request: ``None``, :data:`NO_MILESTONE` or an
    id in its one spelling. The flag comes first, then the form of the id."""
    if milestone_id is None:
        return None
    require_milestones(user)
    if milestone_id == NO_MILESTONE:
        return milestone_id
    try:
        return str(uuid.UUID(milestone_id))
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail=f"milestone_id is an id, or {NO_MILESTONE}.",
        ) from None


#: A live milestone that the reader can see. A hidden one, an archived one, a
#: task that is not a milestone and an unknown id all give no row.
_LIVE_MILESTONE_SQL = (
    "SELECT 1 FROM pm_tasks ms WHERE ms.id = CAST(:milestone_id AS uuid)"
    " AND ms.archived_at IS NULL AND {is_milestone} AND {visible}"
)


async def milestone_filter(
    db: Any, vis: Any, milestone_id: str,
) -> tuple[str, dict[str, Any]]:
    """The WHERE clause of a checked ``milestone_id`` and its params. It only
    narrows, beside the visibility clause of the read. An id that names no live
    milestone of the reader is a 404, the same one in each case."""
    key = milestone_key_sql(vis)
    params: dict[str, Any] = {"milestone_type": EPIC_TYPE_NAME}
    if milestone_id == NO_MILESTONE:
        return f"{key} IS NULL", params
    params["milestone_id"] = milestone_id
    found = (await db.execute(
        text(_LIVE_MILESTONE_SQL.format(
            is_milestone=_IS_MILESTONE.format(a="ms"),
            visible=task_visibility_clause(vis, "ms"))),
        {**params, **vis.params},
    )).first()
    if found is None:
        raise HTTPException(status_code=404, detail=agent_oauth.MILESTONE_NOT_FOUND)
    return f"{key} = :milestone_id", params


async def milestone_status_counts(
    db: Any, vis: Any, *, walk_cte: str, walk_join: str, where: str,
    params: dict[str, Any],
) -> dict[str, int] | None:
    """The milestones in each status of the filtered set (EM-7).

    The Board draws no card for a milestone, so it takes these out of the lane
    sizes. The caller passes the SQL of its own count, so the visibility and
    the filters are the same. ``None`` while the flag is off, with no query.
    """
    if not plan_view_allowed(getattr(vis, "organization_id", None)):
        return None
    rows = (await db.execute(
        text(
            f"{walk_cte}SELECT t.status_id, count(*)"
            f" FROM pm_tasks t{walk_join}{where}"
            f" AND {_IS_MILESTONE.format(a='t')} GROUP BY t.status_id"
        ),
        {**params, "milestone_type": EPIC_TYPE_NAME},
    )).fetchall()
    return {str(r[0]): int(r[1]) for r in rows if r[0] is not None}


__all__ = [
    "NO_MILESTONE",
    "TOP_OR_IN_MILESTONE",
    "attach_milestone",
    "attach_milestone_for_agent",
    "check_milestone_filter",
    "milestone_filter",
    "milestone_key_sql",
    "milestone_status_counts",
    "require_milestones",
]
