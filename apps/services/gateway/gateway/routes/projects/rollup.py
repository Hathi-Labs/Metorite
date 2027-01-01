"""Projects · the roll-up of an epic — SP-9 (Metorite task 2292).

Spec: ``project-docs/specs/project_management_app.md`` §13.3 "Roll-ups".

Two reads. ``epic_rollup``: ``GET /projects/tasks/{id}`` adds its answer under
``rollup`` for a task whose type is an epic type. ``goal_rollup`` (WS-39 WM-5,
task 984): the same key for a Goal, the sum of ``epic_rollup`` over the epics
that point at the Goal (``pm_tasks.goal_task_id``, migration 516). The web
app, the chat and the MCP ``get_task`` all read it from that one place. There
is no route of its own.

A third read, ``milestone_states`` (EM-6, task 7179, §13.10.8), gives the state
of a milestone and its line. A milestone is the epic of this module, in the word
of a person. The state reads the hidden tasks too, so two readers see one state.
It takes no name, no date and no id of a hidden task out of the database.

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

from datetime import UTC, date, datetime, timedelta
from typing import Any

from gateway.routes.projects.core import (
    EPIC_TYPE_NAME,
    goals_allowed,
    is_epic_type,
    is_goal_type,
    load_row,
    task_visibility_clause,
)
from gateway.routes.projects.due_day import day_start, local_date, noon_of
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

#: Has the task ``t`` a subtask that is not archived? A task with one is not a
#: slice. The counts and the state of a milestone share the rule.
_HAS_CHILD_SQL = """EXISTS (SELECT 1 FROM pm_tasks k
                    WHERE k.parent_task_id = t.id AND k.archived_at IS NULL)"""

#: The numbers of each root, in one statement. A root with no descendant has
#: no row. A hidden task has ``seen`` false. A task
#: with a hidden child is not a slice either, because it has a child.
_PROGRESS_SQL = (
    _DESCENDANTS_CTE
    + f"""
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
           ({{visible}}) AS seen,
           coalesce(s.category = ANY(:closed), false) AS closed,
           {_HAS_CHILD_SQL} AS has_child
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


# ── WS-39 EM-6 — the state of a milestone ───────────────────────────────────

#: The machine code of each state, and the word that a person reads. A client
#: tests the code and shows the word (§13.10.8).
STATE_WORDS: dict[str, str] = {
    "met": "Met",
    "no_tasks": "No tasks yet",
    "ready_to_check": "Ready to check",
    "late": "Late",
    "at_risk": "At risk",
    "on_track": "On track",
}

HIDDEN_AFTER_LINE = "Work that you cannot see is due after the milestone date."

#: Each milestone of ``:roots``: its date, its stage, the zone of its project
#: and its checks. The zone sits on the ROOT project, and a sub-project takes
#: it from there (``tree._refuse_lifecycle_on_child``).
_MILESTONES_SQL = """
SELECT t.id, t.due_at, s.category, r.timezone, c.acceptance
  FROM pm_tasks t
  JOIN pm_projects r ON r.id = t.root_project_id
  LEFT JOIN pm_task_statuses s ON s.id = t.status_id
  LEFT JOIN pm_epic_contracts c
    ON c.task_id = t.id AND c.organization_id = t.organization_id
 WHERE t.id = ANY(CAST(:roots AS uuid[]))
   AND t.organization_id = CAST(:vis_org AS uuid)
"""

#: The tasks of each milestone, in one statement. It reads EVERY task, seen or
#: hidden, and only counts leave for a hidden one. ``live`` and ``open`` count
#: the tasks with no subtask. ``after`` counts a task WITH subtasks too, because
#: its own date can pass the milestone (task 7426). ``title`` and ``due_at`` are
#: of the visible open task with the last date after the milestone. ``:afters``
#: holds, for each root, the start of the day after its date, or NULL.
_STATE_ROWS_CTE = (
    _DESCENDANTS_CTE
    + f"""
, m AS (
    SELECT * FROM unnest(CAST(:roots AS uuid[]), CAST(:afters AS timestamptz[]))
        AS u (root, day_after)
), x AS (
    SELECT d.root, t.id, t.task_number, t.title, t.due_at, t.project_id, t.completed_at,
           ({{visible}}) AS seen,
           coalesce(s.category = ANY(:closed), false) AS closed,
           coalesce(s.category = 'cancelled', false) AS cancelled,
           coalesce(t.due_at >= m.day_after, false) AS is_after,
           NOT {_HAS_CHILD_SQL} AS leaf
      FROM d
      JOIN m ON m.root = d.root
      JOIN pm_tasks t ON t.id = d.id
      LEFT JOIN pm_task_statuses s ON s.id = t.status_id
)
"""
)
_STATE_TASKS_SQL = (
    _STATE_ROWS_CTE
    + """
SELECT root,
       count(*) FILTER (WHERE leaf AND NOT cancelled) AS live,
       count(*) FILTER (WHERE leaf AND NOT closed) AS open,
       count(*) FILTER (WHERE NOT closed AND is_after) AS after,
       (array_agg(title ORDER BY due_at DESC NULLS LAST, task_number, id)
           FILTER (WHERE seen AND NOT closed AND is_after))[1] AS title,
       (array_agg(due_at ORDER BY due_at DESC NULLS LAST, task_number, id)
           FILTER (WHERE seen AND NOT closed AND is_after))[1] AS due_at
  FROM x
 GROUP BY root
"""
)


#: The open tasks behind the late and at-risk milestones (EM-13a). They are the
#: rows that :data:`_STATE_TASKS_SQL` counts, so the list and the state cannot
#: disagree. A late one: ``open``, the open tasks with no subtask. One at risk:
#: ``after``, the open tasks after its date, also one WITH subtasks (task 7426).
#: A hidden task gives only its count.
#:
#: ⚠️ ``cut`` keeps ``place = 1`` of each milestone first, in the order of
#: ``:roots``, so no milestone falls out while the limit has room. The place 1 of
#: one at risk is the task that its state line names, by the order of
#: :data:`_STATE_TASKS_SQL`. The rows then stand in the order of the display.
_OPEN_BEHIND_SQL = (
    _STATE_ROWS_CTE
    + """
, b AS (
SELECT root, seen, root = ANY(CAST(:late AS uuid[])) AS is_late,
       row_number() OVER (PARTITION BY root, seen ORDER BY
           CASE WHEN NOT root = ANY(CAST(:late AS uuid[])) THEN due_at END DESC NULLS LAST,
           due_at ASC NULLS LAST, task_number, id) AS place,
       CASE WHEN seen THEN id END AS id,
       CASE WHEN seen THEN task_number END AS task_number,
       CASE WHEN seen THEN title END AS title,
       CASE WHEN seen THEN project_id END AS project_id,
       CASE WHEN seen THEN due_at END AS due_at,
       count(*) FILTER (WHERE seen) OVER () AS seen_total,
       count(*) FILTER (WHERE NOT seen) OVER () AS hidden_total
  FROM x
 WHERE NOT closed
   AND CASE WHEN root = ANY(CAST(:late AS uuid[])) THEN leaf ELSE is_after END
), cut AS (
SELECT * FROM b
 ORDER BY seen DESC, place > 1,
          CASE WHEN place = 1 THEN array_position(CAST(:roots AS uuid[]), root) END,
          is_late DESC, due_at ASC NULLS LAST, task_number, id
 LIMIT :n
)
SELECT * FROM cut
 ORDER BY seen DESC, is_late DESC, due_at ASC NULLS LAST, task_number, id
"""
)

#: The last closed task with no subtask of each milestone (EM-13a). It gives the
#: day of a milestone that is met and that no person closed. The instant leaves
#: the database only for a task that the reader can see.
_LAST_CLOSED_SQL = (
    _STATE_ROWS_CTE
    + """
SELECT DISTINCT ON (root) root,
       completed_at >= CAST(:start AS timestamptz)
           AND completed_at <= CAST(:end AS timestamptz) AS in_period,
       CASE WHEN seen THEN completed_at END AS completed_at
  FROM x
 WHERE leaf AND closed AND completed_at IS NOT NULL
 ORDER BY root, x.completed_at DESC NULLS LAST, seen DESC, id
"""
)


#: The dates that the state reads. ``due_at`` can hold any instant of the years
#: 1 to 9999, and a zone or a next day then leaves the calendar of Python, a
#: 500 for each reader. An instant outside these two counts as the nearer one.
#: The years are not the 1900 to 2999 of the plan door, because the line must
#: say the true day of an old row. The driver gives ``-infinity`` and
#: ``infinity`` as the first and the last instant of Python, with no zone.
FIRST_INSTANT = datetime(2, 1, 1, 12, tzinfo=UTC)
LAST_INSTANT = datetime(9998, 12, 31, 12, tzinfo=UTC)


def _inside(at: datetime) -> datetime:
    """*at*, or the nearer of the two instants above."""
    known = at if at.tzinfo else at.replace(tzinfo=UTC)
    return min(max(known, FIRST_INSTANT), LAST_INSTANT)


def _day_of(zone: Any, at: datetime) -> date:
    """The day of *at* in *zone*, inside the two instants above."""
    return local_date(zone, _inside(at))


def _day_after(zone: Any, at: datetime | None) -> datetime | None:
    """The instant when the day after *at* starts in *zone*. ``None`` for no
    date, and for the last instant, because no work comes after it."""
    if at is None or _inside(at) == LAST_INSTANT:
        return None
    return day_start(zone, noon_of(_day_of(zone, at) + timedelta(days=1), zone))


def _today(zone: Any) -> date:
    """Today in the zone of a project. One seam, so a test can set the clock."""
    return local_date(zone, datetime.now(UTC))


def _said(day: date) -> str:
    return f"{day.day} {day.strftime('%b')}"


def _many(count: int, noun: str) -> str:
    return f"{count} {noun}" + ("" if count == 1 else "s")


def _state(code: str, line: str | None = None) -> dict[str, Any]:
    return {"code": code, "word": STATE_WORDS[code], "line": line}


def _state_of(milestone: Any, checks_open: int, tasks: Any) -> dict[str, Any] | None:
    """The table of §13.10.8, in its order: the first row that fits wins."""
    live, still, after = (
        (int(tasks.live), int(tasks.open), int(tasks.after)) if tasks is not None
        else (0, 0, 0)
    )
    if milestone.category == "cancelled":
        return None
    if milestone.category in CLOSED_CATEGORIES:
        return _state("met", f"Marked done with {_many(still, 'task')} open." if still else None)
    if not live:
        return _state("no_tasks")
    if not still and checks_open:
        verb = "is" if checks_open == 1 else "are"
        return _state("ready_to_check", "All tasks are done."
                      f" {_many(checks_open, 'check')} {verb} still open.")
    if not still:
        return _state("met")
    if milestone.due_at is None:
        return None
    due = _day_of(milestone.timezone, milestone.due_at)
    if due < _today(milestone.timezone):
        verb = "is" if still == 1 else "are"
        return _state("late", f"The date was {_said(due)}, and"
                      f" {_many(still, 'task')} {verb} still open.")
    if not after:
        return _state("on_track")
    if tasks.title is None:
        return _state("at_risk", HIDDEN_AFTER_LINE)
    more = f" {after - 1} more like it." if after > 1 else ""
    named = _said(_day_of(milestone.timezone, tasks.due_at))
    return _state("at_risk", f"{tasks.title} is due on {named},"
                  f" after the milestone date.{more}")


async def milestone_states(
    db: Any, vis: Any, roots: list[str],
) -> dict[str, dict[str, Any] | None]:
    """The state of each milestone of *roots*: ``{code, word, line}``, or
    ``None`` for one with no state (a cancelled one, and one with open tasks
    and no date). Two statements for any number of milestones.

    THE one place that decides a state (EM-6, §13.10.8). The plan read, the
    task read, the chat, the MCP and the job of EM-9 call it, and no client
    computes it again. The caller knows that each root is a milestone of this
    tenant, and checked ``flags.plan_view_allowed``. It loaded each root through
    the visibility seam. One caller also sends milestones that the reader cannot
    see: the status report (EM-13a) counts them. It takes only the ``code`` of
    such a one, and never its ``line``, name, date or id.

    ⚠️ ``line`` can hold the title of a task, so it is text that a person
    wrote. A model or an outside agent gets it as untrusted text.

    The tasks are the slices of :func:`epic_progress`, plus the hidden ones. So
    a live task below an ARCHIVED parent counts in neither. At risk also reads
    the date of an open task with subtasks (task 7426). The checks count
    only while ``EPIC_CONTRACT_ORGS`` holds the org, as in each other read.
    """
    from gateway.routes.projects.epic_contract import contract_out, epic_contracts_allowed

    out: dict[str, dict[str, Any] | None] = {str(root): None for root in roots}
    if not out:
        return out
    found = (await db.execute(
        text(_MILESTONES_SQL), {"roots": list(out), **vis.params},
    )).fetchall()
    if not found:
        return out
    afters = [_day_after(m.timezone, m.due_at) for m in found]
    tasks = {str(r.root): r for r in (await db.execute(
        text(_STATE_TASKS_SQL.format(visible=task_visibility_clause(vis, "t"))),
        {"roots": [str(m.id) for m in found], "afters": afters,
         "closed": list(CLOSED_CATEGORIES), **vis.params},
    )).fetchall()}
    with_checks = epic_contracts_allowed(vis.organization_id)
    for m in found:
        checks = contract_out(m)["acceptance"] if with_checks else []
        out[str(m.id)] = _state_of(
            m, sum(1 for c in checks if not c["done"]), tasks.get(str(m.id)))
    return out


async def open_behind(
    db: Any, vis: Any, late: list[str], at_risk: list[str], limit: int,
) -> list[Any]:
    """The open tasks that make each milestone of *late* late, and each one of
    *at_risk* at risk (EM-13a, the report part "What holds it up"). At most
    *limit* rows, with ``seen_total`` and ``hidden_total`` on each. A hidden row
    holds no name, no id and no date. *late* and *at_risk* are the answer of
    :func:`milestone_states`, in the order of the plan, and both functions read
    one set of tasks. Each milestone keeps a row while *limit* has room, and one
    at risk keeps the task that its state names."""
    roots = [*late, *at_risk]
    if not roots:
        return []
    found = sorted((await db.execute(
        text(_MILESTONES_SQL), {"roots": roots, **vis.params},
    )).fetchall(), key=lambda m: roots.index(str(m.id)))
    return list((await db.execute(
        text(_OPEN_BEHIND_SQL.format(visible=task_visibility_clause(vis, "t"))),
        {"roots": [str(m.id) for m in found],
         "afters": [_day_after(m.timezone, m.due_at) for m in found],
         "late": list(late), "n": limit, "closed": list(CLOSED_CATEGORIES),
         **vis.params},
    )).fetchall())


async def last_closed(
    db: Any, vis: Any, roots: list[str], start: datetime, end: datetime,
) -> dict[str, Any]:
    """The last closed task of each milestone of *roots*: ``in_period``, and
    ``completed_at`` or ``None`` for a task that the reader cannot see (EM-13a).
    A milestone whose tasks hold no finish time is not in the answer."""
    if not roots:
        return {}
    return {str(r.root): r for r in (await db.execute(
        text(_LAST_CLOSED_SQL.format(visible=task_visibility_clause(vis, "t"))),
        {"roots": roots, "afters": [None] * len(roots), "start": start, "end": end,
         "closed": list(CLOSED_CATEGORIES), **vis.params},
    )).fetchall()}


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
