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
"""

from __future__ import annotations

from typing import Any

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

#: One statement for a whole page. ``up`` walks from each task to its parents
#: and stops at the first milestone, so the row kept is the nearest one.
_SQL = """
WITH RECURSIVE up AS (
    SELECT t.id AS start, t.parent_task_id AS node, 1 AS depth FROM pm_tasks t
     WHERE t.id = ANY(CAST(:ids AS uuid[]))
       AND t.organization_id = CAST(:vis_org AS uuid)
       AND t.parent_task_id IS NOT NULL
    UNION ALL
    SELECT up.start, p.parent_task_id, up.depth + 1 FROM up
      JOIN pm_tasks p ON p.id = up.node
       AND p.organization_id = CAST(:vis_org AS uuid)
     WHERE p.parent_task_id IS NOT NULL AND up.depth < :max_depth
       AND NOT {walk_is_milestone}
)
SELECT up.start, up.depth, ({visible}) AS seen,
       (t.archived_at IS NOT NULL) AS archived,
       CASE WHEN ({visible}) AND t.archived_at IS NULL THEN t.id END AS id,
       CASE WHEN ({visible}) AND t.archived_at IS NULL THEN t.title END AS title
  FROM up
  JOIN pm_tasks t ON t.id = up.node AND t.organization_id = CAST(:vis_org AS uuid)
 WHERE {is_milestone}
"""


_NOT_CANCELLED = (
    " AND NOT EXISTS (SELECT 1 FROM pm_task_statuses s"
    " WHERE s.id = t.status_id AND s.category = 'cancelled')"
)


async def attach_milestone(
    db: Any, vis: Any, rows: list[dict[str, Any]], *, skip_cancelled: bool = False,
) -> list[dict[str, Any]]:
    """Fill each row's ``milestone``, mutating and returning the list.
    *skip_cancelled* gives ``None`` for a task under a cancelled milestone. The
    status report asks for it, because its plan holds no such milestone."""
    if not plan_view_allowed(getattr(vis, "organization_id", None)):
        return rows
    for row in rows:
        row["milestone"] = None
    wanted = sorted({str(r["id"]) for r in rows if r.get("parent_task_id")})
    if not wanted:
        return rows
    sql = _SQL.format(
        walk_is_milestone=_IS_MILESTONE.format(a="p"),
        is_milestone=_IS_MILESTONE.format(a="t"),
        visible=task_visibility_clause(vis, "t"),
    )
    if skip_cancelled:
        sql += _NOT_CANCELLED
    found = {
        str(r.start): r for r in (await db.execute(
            text(sql),
            {"ids": wanted, "max_depth": _MAX_DEPTH,
             "milestone_type": EPIC_TYPE_NAME, **vis.params},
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


__all__ = ["TOP_OR_IN_MILESTONE", "attach_milestone", "milestone_status_counts"]
