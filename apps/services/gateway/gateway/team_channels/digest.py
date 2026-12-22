"""The body of a team digest: one line for each person (CH-TEAM-3a, task 6434).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-3,
and the answer to Q-CHT-5 (owner, 2026-11-08): a standup shows done, focus
and blocked work, with no label, and each member can leave their own line out.

:func:`team_digest_body` gives the body for one channel run. Each line holds
the tasks of one person that were done since the last working day, the focus
tasks of today and the blocked tasks. It has no caller yet. CH-TEAM-3b calls
it from the step ``channel.post``, which is dark through
``routes/workflows/channel_post.org_allowed``.

Rules that must stay true:

* **The scope cuts each row.** The read takes only the projects of
  ``ChannelReadScope.projects`` (CH-TEAM-1b), and each row then passes
  ``scope.task_row`` before it can show. The reader's own visibility is not
  used, so the assignee arm of ``task_visibility_clause`` admits nothing here.
* **A private task never shows.** A project in a private tree
  (``routes/projects/core.personal_tree_owner``, the ONE walk of such a tree)
  is out of the read and out of the rows.
* **Each count comes from the rows that pass**, in Python. No SQL count
  reaches the body (D-CHT-4).
* **No label and no score.** The body holds no ``pill``, ``status``,
  ``needs_help`` or ``help_reasons`` key (Q-CHT-5). :data:`LABEL_KEYS` names
  them, and a test holds the body against it.
* **The line-off setting fails closed.** ``team_digest_line_off`` comes from
  ``routes/shell/prefs.digest_lines_off``. A member who set it has no line.
  That read runs under a SAVEPOINT. When it fails, the body holds no line
  and says ``withheld``, and the caller's transaction stays usable.
* **Two rules come from the pulse, and neither is written again here.**
  "Focus" is ``analytics_pulse._FOCUS_WHEN``: in progress, or due today or
  tomorrow, on the UTC calendar. "Blocked" is ``analytics.blocked_clause``.
  The pulse also adds a task that the READER scheduled for today. That arm
  reads a private overlay (owner Q6), so the digest leaves it out.
* Each statement runs in the caller's tenant session and names the bound org
  beside RLS. The module opens no connection, and it takes no org from an
  argument (R5).

The days are UTC days, as in the pulse. The read compares ``completed_at``
on the UTC calendar, so CH-TEAM-3b must pass the org's local date as *day*,
from the ``default_timezone`` of the policy. The working days are the org's
own week and holidays (``work_schedule.works_on``), with no per-person
schedule.

Fences: ``tests/unit/test_team_digest.py`` (hermetic) and
``tests/unit/test_team_digest_r8.py`` (R8).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from sqlalchemy import text

from gateway.team_channels.read_scope import ChannelReadScope
from gateway.team_channels.store import _BOUND_ORG

logger = logging.getLogger(__name__)

#: The most people that one digest holds.
MAX_PEOPLE = 50
#: The most tasks that one section of a line names. The count names them all.
ITEMS_MAX = 5
#: The most rows that one read takes. A body that reaches it says ``partial``.
MAX_ROWS = 2000
#: How far back the walk looks for the last working day.
LOOKBACK_DAYS = 14

#: The keys that a digest never holds (Q-CHT-5). They are the labels and the
#: score of the team pulse.
LABEL_KEYS: tuple[str, ...] = (
    "pill", "pill_reason", "status", "needs_help", "help_reasons", "has_room", "score",
)

#: The keys of a task in a line. ``scope.task_row`` gets these and no more.
TASK_KEYS: tuple[str, ...] = ("id", "project_id", "task_number", "title", "due_at")

#: The active members of the bound org among some addresses.
_MEMBERS_SQL = f"""
SELECT lower(email) AS who, display_name
  FROM app_user
 WHERE organization_id = {_BOUND_ORG}
   AND status = 'active'
   AND lower(email) = ANY(CAST(:people AS text[]))
"""


def previous_working_day(policy: dict[str, Any], day: date) -> date:
    """The last working day before *day*, by the org's week and holidays.

    It walks back at most :data:`LOOKBACK_DAYS`. A policy with no working day
    in that span gives the day before *day*.
    """
    from gateway.work_schedule import works_on

    for back in range(1, LOOKBACK_DAYS + 1):
        candidate = day - timedelta(days=back)
        if works_on(policy, None, candidate):
            return candidate
    return day - timedelta(days=1)


def _rows_sql() -> str:
    """The done, focus and blocked tasks of the people, in the scope projects.

    The three flags are columns, so one row can be in two sections. "Done"
    is a task in the ``done`` category whose ``completed_at`` falls on a UTC
    day from ``:since`` up to the day before ``:today``. On a Monday that
    span holds the weekend too. The days are UTC days. The caller gives the
    org's local date as ``:today`` (CH-TEAM-3b).
    """
    from gateway.routes.projects.analytics import blocked_clause
    from gateway.routes.projects.analytics_pulse import _FOCUS_WHEN
    from gateway.routes.projects.core import (
        reportable_with_ancestors_clause,
        triage_exclusion_clause,
    )

    is_open = "s.category <> ALL(CAST(:closed AS text[]))"
    done = (
        "(s.category = :done_cat"
        " AND (t.completed_at AT TIME ZONE 'UTC')::date >= CAST(:since AS date)"
        " AND (t.completed_at AT TIME ZONE 'UTC')::date < CAST(:today AS date))"
    )
    focus = f"({is_open} AND {_FOCUS_WHEN})"
    blocked = f"({is_open} AND {blocked_clause()})"
    return (
        "SELECT lower(a.assignee) AS who, t.id::text AS id,"
        "       t.project_id::text AS project_id, t.task_number, t.title, t.due_at,"
        f"      {done} AS done, {focus} AS focus, {blocked} AS blocked"
        "  FROM pm_tasks t"
        "  JOIN pm_task_statuses s ON s.id = t.status_id"
        "  JOIN pm_task_assignees a ON a.task_id = t.id"
        f" WHERE t.organization_id = {_BOUND_ORG}"
        "   AND t.project_id = ANY(CAST(:projects AS uuid[]))"
        "   AND lower(a.assignee) = ANY(CAST(:people AS text[]))"
        "   AND t.archived_at IS NULL"
        f"  AND ({triage_exclusion_clause('t')})"
        f"  AND ({reportable_with_ancestors_clause('t')})"
        f"  AND ({done} OR {focus} OR {blocked})"
        " ORDER BY lower(a.assignee), t.due_at ASC NULLS LAST, t.created_at, t.id"
        " LIMIT :max_rows"
    )


def _people(people: Iterable[Any]) -> list[str]:
    """The addresses in lower case, each once, in the order given."""
    out: list[str] = []
    for raw in people or ():
        who = str(raw or "").strip().lower()
        if who and who not in out:
            out.append(who)
    return out[:MAX_PEOPLE]


def _section(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {"count": len(rows), "items": rows[:ITEMS_MAX]}


def _empty(day: date, since: date | None, *, withheld: bool = False) -> dict[str, Any]:
    return {"day": day.isoformat(), "since": since.isoformat() if since else None,
            "lines": [], "partial": False, "withheld": withheld}


async def _private_projects(db: Any, projects: Iterable[str]) -> set[str]:
    """The projects among *projects* that sit in a private tree."""
    from gateway.routes.projects.core import personal_tree_owner

    return {p for p in projects if await personal_tree_owner(db, p) is not None}


async def team_digest_body(
    db: Any, scope: ChannelReadScope, people: Iterable[Any], day: date,
) -> dict[str, Any]:
    """The digest of *day* for *people*, cut by *scope*.

    *scope* is the ``channel_read_scope`` of the run (CH-TEAM-1b). *people*
    are member addresses, from the audience of the channel. An address that
    is not an active member of the bound org gets no line. *day* is the date
    of the post. The read uses it as a UTC day, so CH-TEAM-3b gives the
    org's local date (the ``default_timezone`` of the policy).

    The body is ``{day, since, lines, partial, withheld}``. Each line is
    ``{person, name, done, focus, blocked}``, and each section is ``{count,
    items}``. A scope that reads no task gives no line. ``partial`` is True
    when the read reached :data:`MAX_ROWS`.

    ``withheld`` is True when the read of the line-off setting failed. The
    body then holds no line. ⚠️ CH-TEAM-3b must skip the post when
    ``withheld`` is True. An empty ``lines`` with ``withheld`` False means
    "nothing to say", and a withheld body does not.
    """
    from gateway.routes.projects.core import (
        CLOSING_CATEGORIES,
        COMPLETED_CATEGORY,
        REPORTABLE_STATUSES,
        STARTED_CATEGORY,
    )
    from gateway.routes.shell.prefs import digest_lines_off
    from gateway.work_schedule import load_policy

    if scope.reason is not None or not scope.projects:
        return _empty(day, None)
    wanted = _people(people)
    if not wanted:
        return _empty(day, None)
    try:
        # A SAVEPOINT: a failed read rolls back to it, so the caller's
        # transaction stays usable (the shape of ``brief/run._block``).
        async with db.begin_nested():
            off = await digest_lines_off(db, wanted)
    except Exception as exc:  # a fault hides each line, and says so
        logger.warning("team_digest.prefs_read_failed", extra={"error": type(exc).__name__})
        return _empty(day, None, withheld=True)
    wanted = [w for w in wanted if w not in off]
    if not wanted:
        return _empty(day, None)
    members = {
        str(r.who): r.display_name
        for r in (await db.execute(text(_MEMBERS_SQL), {"people": wanted})).fetchall()
    }
    wanted = [w for w in wanted if w in members]
    policy = await load_policy(db)
    since = previous_working_day(policy, day)
    if not wanted:
        return _empty(day, since)

    private = await _private_projects(db, sorted(scope.projects))
    projects = sorted(p for p in scope.projects if p not in private)
    rows: list[Any] = []
    if projects:
        rows = (await db.execute(text(_rows_sql()), {
            "projects": projects, "people": wanted, "since": since, "today": day,
            "closed": sorted(CLOSING_CATEGORIES), "done_cat": COMPLETED_CATEGORY,
            "started_cat": STARTED_CATEGORY, "max_rows": MAX_ROWS,
            "reportable_states": sorted(REPORTABLE_STATUSES),
        })).fetchall()

    sections: dict[str, dict[str, list[dict[str, Any]]]] = {
        w: {"done": [], "focus": [], "blocked": []} for w in wanted
    }
    for r in rows:
        who = str(r.who)
        if who not in sections or str(r.project_id) in private:
            continue
        task = scope.task_row({
            "id": r.id, "project_id": r.project_id, "task_number": r.task_number,
            "title": r.title, "due_at": r.due_at.isoformat() if r.due_at else None,
        })
        if task is None:
            continue
        task = {k: task.get(k) for k in TASK_KEYS}
        for name in ("done", "focus", "blocked"):
            if getattr(r, name, False):
                sections[who][name].append(task)
    lines = [
        {
            "person": w,
            "name": members.get(w) or w,
            **{name: _section(sections[w][name]) for name in ("done", "focus", "blocked")},
        }
        for w in wanted
    ]
    return {"day": day.isoformat(), "since": since.isoformat(), "lines": lines,
            "partial": len(rows) >= MAX_ROWS, "withheld": False}
