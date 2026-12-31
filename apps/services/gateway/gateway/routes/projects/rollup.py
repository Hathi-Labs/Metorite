"""Projects · the roll-up of an epic — SP-9 (Metorite task 2292).

Spec: ``project-docs/specs/project_management_app.md`` §13.3 "Roll-ups".

Two reads. ``epic_rollup``: ``GET /projects/tasks/{id}`` adds its answer under
``rollup`` for a task whose type is an epic type. ``goal_rollup`` (WS-39 WM-5,
task 984): the same key for a Goal, the sum of ``epic_rollup`` over the epics
that point at the Goal (``pm_tasks.goal_task_id``, migration 516). The web
app, the chat and the MCP ``get_task`` all read it from that one place. There
is no route of its own.

* **Goal.** The epics of a Goal may sit in many projects. An epic that the
  reader cannot see is counted in ``hidden`` and never named. ``hidden``
  also counts the hidden slices of each listed epic. The health of
  each visible epic is the health of the newest update of its project
  (``pm_project_updates``, migration 383), while ``PROJECTS_UPDATES_ORGS``
  holds the org and the reader sees that project. The health of the Goal is
  the worst of them. ``PROJECTS_GOALS_ORGS`` off, a Goal gets no key.

* **Progress.** A slice is a descendant with no child of its own. The read
  counts slices done and total, and ``estimate_mins`` done and total, over
  EVERY level below the epic. ``task.subtasks`` still counts the direct
  children only, and nothing here changes it.
* **Waits.** An agent run in ``awaiting`` on a descendant. The rule is the one
  of the Questions list (``agent_questions.questions_sql``), so the two agree.
* **Hidden.** A descendant that the reader cannot see
  (``core.task_visibility_clause``) is left out of every number and counted in
  ``hidden``. A project pin of a signed agent narrows it the same way.
* **Room.** ``spend``, ``forecast``, ``health`` and ``hill`` are ``None`` for
  now. See :data:`_NOT_YET`.

⚠️ **Tenancy (R5).** The caller's tenant session runs each query. The recursion
carries ``organization_id`` as well as RLS. No parameter names a person or an
organization: they come from ``vis.params``.
"""

from __future__ import annotations

from typing import Any

from gateway.routes.projects.core import (
    EPIC_TYPE_NAME,
    goals_allowed,
    is_epic_type,
    is_goal_type,
    load_row,
    task_visibility_clause,
)
from gateway.routes.projects.filters import (
    AGENT_RUN_STATE_SQL,
    CLOSED_CATEGORIES,
)
from sqlalchemy import text

#: The deepest level that the recursion follows. The hierarchy rule
#: (``core``, "deeper than the supported maximum") is far below this. The cap
#: only keeps a bad cycle in data from running for ever.
MAX_DEPTH = 50

#: The most waiting questions the read lists. ``waits.count`` stays exact.
MAX_WAITS = 50

#: Keys that the shape holds and that carry ``None`` until their source lands.
#:
#: * ``spend``: the appetite (the epic contract) arrives with SP-8 (task 2291).
#:   No per-task source of credits used or review hours used exists yet.
#:   Nothing here invents one.
#: * ``forecast``, ``health``, ``hill``: the engine of §13.4 fills them (PJP-6).
_NOT_YET = ("spend", "forecast", "health", "hill")

#: Every non-archived descendant of each task in ``:roots``, with its root and
#: its depth. ``UNION ALL`` plus the depth cap is the cycle guard. EM-2: the
#: plan of a project counts many epics in one statement.
_DESCENDANTS_CTE = f"""
WITH RECURSIVE d AS (
    SELECT c.parent_task_id AS root, c.id, 1 AS depth
      FROM pm_tasks c
     WHERE c.parent_task_id = ANY(CAST(:roots AS uuid[]))
       AND c.organization_id = CAST(:vis_org AS uuid)
       AND c.archived_at IS NULL
    UNION ALL
    SELECT d.root, c.id, d.depth + 1
      FROM pm_tasks c
      JOIN d ON c.parent_task_id = d.id
     WHERE c.organization_id = CAST(:vis_org AS uuid)
       AND c.archived_at IS NULL
       AND d.depth < {MAX_DEPTH}
)
"""

#: The numbers of each root, in one statement. A root with no descendant has
#: no row. A hidden task has ``seen`` false. A task
#: with a hidden child is not a slice either, because it has a child.
_PROGRESS_SQL = (
    _DESCENDANTS_CTE
    + """
SELECT x.root,
       count(*) FILTER (WHERE NOT x.seen) AS hidden,
       count(*) FILTER (WHERE x.seen AND NOT x.has_child) AS slices_total,
       count(*) FILTER (WHERE x.seen AND NOT x.has_child AND x.closed) AS slices_done,
       coalesce(sum(x.estimate_mins) FILTER (WHERE x.seen AND NOT x.has_child), 0)
           AS est_total,
       coalesce(sum(x.estimate_mins) FILTER (
           WHERE x.seen AND NOT x.has_child AND x.closed), 0) AS est_done
  FROM (
    SELECT d.root, t.estimate_mins,
           ({visible}) AS seen,
           coalesce(s.category = ANY(:closed), false) AS closed,
           EXISTS (SELECT 1 FROM pm_tasks k
                    WHERE k.parent_task_id = t.id AND k.archived_at IS NULL) AS has_child
      FROM d
      JOIN pm_tasks t ON t.id = d.id
      LEFT JOIN pm_task_statuses s ON s.id = t.status_id
  ) x
 GROUP BY x.root
"""
)


def _waits_sql(vis: Any) -> str:
    """The ``awaiting`` runs on visible descendants. ``listed_question_sql``
    leaves out a closed task, and it shows a typed archive request to the run's
    member only, as the Questions list does. Binds ``:vis_email`` (from
    ``vis.params``) for the reader."""
    from gateway.routes.projects.agent_runs import listed_question_sql

    return (
        _DESCENDANTS_CTE
        + f"""
SELECT r.id AS run_id, t.id AS task_id, t.task_number, t.title,
       t.created_by, r.member_email,
       (SELECT a.assignee FROM pm_task_assignees a
         WHERE a.task_id = t.id AND btrim(coalesce(a.assignee, '')) <> ''
         ORDER BY a.assigned_at ASC, a.assignee ASC LIMIT 1) AS assignee,
       r.last_activity_at
  FROM d
  JOIN pm_tasks t ON t.id = d.id
  JOIN pm_agent_runs r ON r.task_id = t.id
 WHERE r.task_id IS NOT NULL
   AND r.status = 'awaiting' AND ({AGENT_RUN_STATE_SQL}) = 'awaiting'
   AND {listed_question_sql('r', me='vis_email')}
   AND ({task_visibility_clause(vis, 't')})
"""
    )


def _wire(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


async def _waits(db: Any, vis: Any, root_id: str) -> dict[str, Any]:
    from gateway.routes.projects.agent_runs import _OPEN_ELICITATIONS_SQL

    runs = (await db.execute(
        text(_waits_sql(vis)), {"roots": [root_id], **vis.params},
    )).fetchall()
    if not runs:
        return {"count": 0, "items": []}
    heads = {
        str(q.run_id): q
        for q in (await db.execute(
            # AP-16: `asked` is the person that the open question names. The
            # newest open question is the one that `asked_you_sql` reads.
            # Task 5284: `addressee` is the one text (`filters.addressee_sql`),
            # so a person who took the question counts.
            text("SELECT q.run_id, q.created_at, q.addressee AS asked"
                 f" FROM ({_OPEN_ELICITATIONS_SQL}) q"),
            {"ids": [str(r.run_id) for r in runs]},
        )).fetchall()
    }
    items = []
    for r in runs:
        head = heads.get(str(r.run_id))
        # Who may answer, in the order of `agent_runs.answer_reason_sql`: the
        # person that the open question names (AP-16, `asked_you`), the
        # creator of the task, an assignee, then the member of the run.
        asked = getattr(head, "asked", None) if head is not None else None
        person = asked or r.created_by or r.assignee or r.member_email
        items.append({
            "run_id": str(r.run_id),
            "task_id": str(r.task_id),
            "task_number": r.task_number,
            "title": r.title,
            "person": person,
            "since": _wire(head.created_at if head is not None else r.last_activity_at),
        })
    items.sort(key=lambda i: (str(i["since"]), i["run_id"]))
    return {"count": len(items), "items": items[:MAX_WAITS]}


async def epic_progress(
    db: Any, vis: Any, roots: list[str],
) -> dict[str, dict[str, Any]]:
    """The counts below each epic of *roots*, in one statement: ``slices``,
    ``estimate_mins`` and ``hidden``. Each root has a key, with zeros when it
    has no task. The caller loaded each root through the visibility seam.
    :func:`epic_rollup` and the plan of a project (``plan_apply.py``, EM-2)
    both read it, so the two never count in two ways."""
    out: dict[str, dict[str, Any]] = {
        str(root): {"slices": {"done": 0, "total": 0},
                    "estimate_mins": {"done": 0, "total": 0}, "hidden": 0}
        for root in roots
    }
    if not out:
        return out
    rows = (await db.execute(
        text(_PROGRESS_SQL.format(visible=task_visibility_clause(vis, "t"))),
        {"roots": list(out), "closed": list(CLOSED_CATEGORIES), **vis.params},
    )).fetchall()
    for row in rows:
        out[str(row.root)] = {
            "slices": {"done": int(row.slices_done or 0),
                       "total": int(row.slices_total or 0)},
            "estimate_mins": {"done": int(row.est_done or 0),
                              "total": int(row.est_total or 0)},
            "hidden": int(row.hidden or 0),
        }
    return out


async def epic_rollup(db: Any, vis: Any, task: Any) -> dict[str, Any] | None:
    """The roll-up of *task*, or ``None`` when its type is not an epic type.

    *task* is a row that the caller already loaded through
    ``core.load_visible_task``.
    """
    type_id = getattr(task, "type_id", None)
    if type_id is None:
        return None
    type_row = await load_row(db, "pm_task_types", str(type_id))
    if type_row is None or not is_epic_type(type_row):
        return None
    root = str(task.id)
    counts = (await epic_progress(db, vis, [root]))[root]
    out: dict[str, Any] = {
        "slices": counts["slices"],
        "estimate_mins": counts["estimate_mins"],
        "waits": await _waits(db, vis, root),
        "hidden": counts["hidden"],
    }
    for key in _NOT_YET:
        out[key] = None
    return out


# ── WS-39 WM-5 — the roll-up of a Goal ──────────────────────────────────────

#: The most epics of one Goal that the read rolls up. ``epics_total`` and
#: ``hidden`` stay exact, and ``truncated`` says when the list stops short.
MAX_GOAL_EPICS = 200

#: The order of health from good to bad. The Goal takes the worst.
HEALTH_ORDER = ("on_track", "at_risk", "off_track")

#: Every live epic that points at ``:goal``, in this tenant, with ``seen`` for
#: the reader. The epic test is the SQL of ``core.is_epic_type``: the flag,
#: or the seeded system type by name.
_GOAL_EPICS_SQL = """
SELECT t.id, t.type_id, t.project_id, t.task_number, t.title,
       ({visible}) AS seen
  FROM pm_tasks t
  JOIN pm_task_types ty ON ty.id = t.type_id
 WHERE t.goal_task_id = CAST(:goal AS uuid)
   AND t.organization_id = CAST(:vis_org AS uuid)
   AND t.archived_at IS NULL
   AND (ty.is_epic OR (ty.is_system AND ty.name = :epic_name))
 ORDER BY t.created_at, t.id
"""

#: The health of the newest live update of each project in ``:pids`` that
#: the reader sees. The project clause keeps a project that the reader sees
#: only through an assigned epic out. AH-2 (task 5129) reads ``posted_at``
#: too, for the project rows of ``GET /projects/summary``. The statement
#: never reads the body or the author of an update.
_HEALTH_SQL = """
SELECT DISTINCT ON (u.project_id) u.project_id, u.health, u.posted_at
  FROM pm_project_updates u
 WHERE u.project_id = ANY(CAST(:pids AS uuid[]))
   AND u.organization_id = CAST(:vis_org AS uuid)
   AND u.deleted_at IS NULL
   AND ({projects})
 ORDER BY u.project_id, u.posted_at DESC, u.id DESC
"""


async def latest_update_heads(
    db: Any, vis: Any, project_ids: list[str],
) -> dict[str, dict[str, Any]]:
    """``{health, posted_at}`` of the newest live update of each project, or
    no key. ONE statement for every project. Empty while
    ``PROJECTS_UPDATES_ORGS`` does not hold the org (``vis.organization_id``
    comes from the session). No body and no author leave this read."""
    from gateway.routes.projects.updates import updates_allowed

    if not project_ids or not updates_allowed(vis.organization_id):
        return {}
    rows = (await db.execute(
        text(_HEALTH_SQL.format(projects=vis.project_clause("u.project_id"))),
        {"pids": sorted(set(project_ids)), **vis.params},
    )).fetchall()
    return {
        str(r.project_id): {"health": str(r.health), "posted_at": _wire(r.posted_at)}
        for r in rows
    }


async def _healths(db: Any, vis: Any, project_ids: list[str]) -> dict[str, str]:
    """The health of each project, or no key. Empty while
    ``PROJECTS_UPDATES_ORGS`` does not hold the org."""
    heads = await latest_update_heads(db, vis, project_ids)
    return {pid: head["health"] for pid, head in heads.items()}


def _worst(healths: list[str | None]) -> str | None:
    known = [h for h in healths if h in HEALTH_ORDER]
    return max(known, key=HEALTH_ORDER.index) if known else None


async def goal_rollup(db: Any, vis: Any, task: Any) -> dict[str, Any] | None:
    """The roll-up of the Goal *task*, or ``None`` when its type is not a Goal
    type or ``PROJECTS_GOALS_ORGS`` does not hold the org.

    *task* is a row that the caller already loaded through
    ``core.load_visible_task``. Each epic number is ``epic_rollup`` of that
    epic, so the two reads cannot disagree.
    """
    type_id = getattr(task, "type_id", None)
    if type_id is None or not goals_allowed(vis.organization_id):
        return None
    type_row = await load_row(db, "pm_task_types", str(type_id))
    if type_row is None or not is_goal_type(type_row):
        return None
    rows = (await db.execute(
        text(_GOAL_EPICS_SQL.format(visible=task_visibility_clause(vis, "t"))),
        {"goal": str(task.id), "epic_name": EPIC_TYPE_NAME, **vis.params},
    )).fetchall()
    seen = [r for r in rows if r.seen]
    listed = seen[:MAX_GOAL_EPICS]
    healths = await _healths(db, vis, [str(r.project_id) for r in listed])
    slices = {"done": 0, "total": 0}
    estimate = {"done": 0, "total": 0}
    waits = 0
    hidden_slices = 0
    epics: list[dict[str, Any]] = []
    for r in listed:
        one = await epic_rollup(db, vis, r)
        if one is None:
            continue
        for key in ("done", "total"):
            slices[key] += one["slices"][key]
            estimate[key] += one["estimate_mins"][key]
        waits += one["waits"]["count"]
        hidden_slices += one["hidden"]
        health = healths.get(str(r.project_id))
        epics.append({
            "id": str(r.id),
            "project_id": str(r.project_id),
            "task_number": r.task_number,
            "title": r.title,
            "slices": one["slices"],
            "estimate_mins": one["estimate_mins"],
            "waits": one["waits"]["count"],
            "hidden": one["hidden"],
            "health": health,
        })
    return {
        "kind": "goal",
        "epics": epics,
        "epics_total": len(seen),
        "truncated": len(seen) > len(listed),
        "slices": slices,
        "estimate_mins": estimate,
        "waits": {"count": waits, "items": []},
        # An epic that the reader cannot see, and a hidden slice of a listed
        # epic: counted here, never named. The epic reply counts its own
        # hidden slices the same way, so the two reads agree.
        "hidden": (len(rows) - len(seen)) + hidden_slices,
        "health": _worst([e["health"] for e in epics]),
    }
