"""The report section ``milestones``: the answer, then the plan (WS-39 EM-13a).

Spec: ``project-docs/specs/projects_reports.md`` §6.9 and
``project_management_app.md`` §13.10.11. The template ``project_status`` (T5)
opens with it.

The parts, in the order that a person reads them:

1. ``answer`` and ``summary``: what is late, what is at risk, how far the plan
   is. **Fixed rules write them** (:func:`answer_of`, :func:`summary_of`), from
   the states and the names. No model writes them.
2. ``milestones``: one row for each milestone, with its state, its date and the
   first place of a date that moved.
3. ``holds_up``: the open tasks behind the late and at-risk milestones.
4. ``changed``: the milestones that were reached or that moved in the period.
5. ``effort``: the finished tasks of the period, by milestone.

⚠️ **This module holds no second rule.** The state is
``rollup.milestone_states``, the open tasks are ``rollup.open_behind``, the list
is ``plan_apply.report_milestones``, the finished tasks are the set of
``analytics.cycle_cte_sql``, and the milestone of a task is
``milestone_rows.attach_milestone``.

⚠️ **Every word is made here**, and the app, the email, the download and the
chat print it. So one report says one thing everywhere. A title and a name are
text that a person wrote, so the chat fences each one, the answer too.

⚠️ **The READER decides what shows.** Hidden work moves a count and a state, and
it gives no name, no date and no id. ``test_projects_report_milestones_r8.py``
searches the whole reply of a reader with less access.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any, NamedTuple

from gateway.routes.projects import rollup
from gateway.routes.projects.analytics import MAX_NAMED, _window, cycle_cte_sql
from gateway.routes.projects.core import (
    from_jsonb,
    load_visible_project,
    require_organization,
    task_visibility_clause,
    triage_exclusion_clause,
)
from gateway.routes.projects.due_day import date_only, day_of
from gateway.routes.projects.flags import plan_view_allowed
from gateway.routes.projects.milestone_rows import attach_milestone
from gateway.routes.projects.plan_apply import _types, report_milestones
from sqlalchemy import text

#: The key of the section, and the template that opens with it.
SECTION = "milestones"
STATUS_TEMPLATE = "project_status"

NO_PROJECT_LINE = "Milestones belong to one project. Choose a project for this report."
NO_MILESTONE_LINE = "This project has no milestone yet."
NO_OWNER = "No owner yet"

#: The most changes of one date that the report reads. A milestone with more
#: shows no move, and a line says so. A cut list would give a wrong first date.
MAX_CHANGES = 100
#: The most finished tasks that the report sorts by milestone. With more, the
#: part gives the exact total and no row.
MAX_EFFORT = 5000


class Mark(NamedTuple):
    """One milestone, as the rules of the answer read it. ``title`` and ``due``
    are ``None`` for one that the reader cannot see."""

    title: str | None
    code: str | None
    due: date | None
    seen: bool = True


class Move(NamedTuple):
    """One change of a date to another day."""

    on: date
    by: str
    old: date
    new: date


# ── Words ───────────────────────────────────────────────────────────────────


def _s(count: int, noun: str) -> str:
    return f"{count} {noun}" + ("" if count == 1 else "s")


def _named(title: str | None) -> str:
    """The title in quotes, on one line."""
    return f"“{' '.join(str(title or '').split()) or 'Untitled'}”"


def day_words(day: date, today: date, *, full: bool = False) -> str:
    """"5 Feb", with the year when it is not this one (the rule of the Plan
    tab, ``planDay``)."""
    year = "" if day.year == today.year else f" {day.year}"
    return f"{day.day} {day.strftime('%B' if full else '%b')}{year}"


def span_words(old: date, new: date, today: date, *, full: bool = False) -> str:
    """"5 to 15 Jan", or "28 Dec to 3 Jan"."""
    end = day_words(new, today, full=full)
    if (old.year, old.month) == (new.year, new.month):
        return f"{old.day} to {end}"
    return f"{day_words(old, today, full=full)} to {end}"


def _and(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


# ── The rules of the answer ─────────────────────────────────────────────────


def _group(marks: list[Mark], lead: str | None, one: str, many: str) -> str:
    """One sentence for the milestones in one state. *lead* is what the named
    one does, and it is ``None`` when the reader can see none of them."""
    if lead is None:
        if len(marks) == 1:
            return f"A milestone that you cannot see is {one}."
        return f"{len(marks)} milestones that you cannot see are {many}."
    rest = len(marks) - 1
    if not rest:
        return f"{lead}."
    return (f"{lead}, and {rest} more {'milestone is' if rest == 1 else 'milestones are'}"
            f" {one if rest == 1 else many}.")


def answer_of(marks: list[Mark], today: date) -> str:
    """The answer of the report, in one or two sentences. Rules, in order:

    1. Late: name the one that is the most days late, and count the others.
    2. At risk: name the one with the next date, and count the others.
    3. Neither: say what is ready to check, then the next one on track.
    4. No open milestone: all are met.
    5. Else the open ones have no date or no task, and the answer says so.

    A milestone that the reader cannot see counts in each rule, with no name.
    """
    by: dict[str | None, list[Mark]] = {}
    for mark in marks:
        by.setdefault(mark.code, []).append(mark)

    def first(code: str) -> Mark | None:
        seen = [m for m in by.get(code, []) if m.seen]
        return min(seen, key=lambda m: m.due or date.max) if seen else None

    out: list[str] = []
    if late := by.get("late"):
        lead = first("late")
        days = max((today - lead.due).days, 1) if lead and lead.due else 1
        out.append(_group(
            late, lead and f"{_named(lead.title)} is {_s(days, 'day')} late", "late", "late"))
    if risk := by.get("at_risk"):
        lead = first("at_risk")
        out.append(_group(
            risk, lead and f"{_named(lead.title)} is at risk", "at risk", "at risk"))
    if out:
        return " ".join(out)

    if ready := by.get("ready_to_check"):
        lead = first("ready_to_check")
        out.append(_group(ready, lead and f"{_named(lead.title)} is ready to check",
                          "ready to check", "ready to check"))
    if track := by.get("on_track"):
        lead = first("on_track")
        if lead is None or lead.due is None:
            out.append(_group(track, None, "on track", "on track"))
        else:
            # A hidden one may come sooner, and its date is not for this reader.
            which = "The next milestone" if all(m.seen for m in track) else (
                "The next milestone that you can see")
            out.append(f"{which}, {_named(lead.title)}, is on track for"
                       f" {day_words(lead.due, today)}.")
    if out:
        return " ".join(out)

    open_codes = {m.code for m in marks if m.code != "met"}
    if not open_codes:
        if len(marks) > 1:
            return f"All {len(marks)} milestones are met."
        return f"{_named(marks[0].title)} is met." if marks[0].seen else "The milestone is met."
    if open_codes == {"no_tasks"}:
        return "No open milestone has a task yet."
    if open_codes == {None}:
        return "No open milestone has a date yet."
    return "Each open milestone needs a date or a task."


def summary_of(
    marks: list[Mark], today: date, last_move: tuple[date, date] | None = None,
) -> str:
    """The line under the answer: how many are met, and if the last one moved.
    *last_move* is the net move, in the period, of the last milestone by date
    that the reader can see."""
    total = len(marks)
    met = sum(1 for m in marks if m.code == "met")
    hidden = sum(1 for m in marks if not m.seen)
    if not met:
        out = "No milestone is met yet."
    else:
        out = f"{met} of {_s(total, 'milestone')} {'is' if met == 1 else 'are'} met."
    last = last_of(marks)
    if last_move and last is not None:
        which = "The last one that you can see" if hidden else "The last one"
        out += (f" {which}, {_named(last.title)}, moved from"
                f" {span_words(*last_move, today, full=True)}.")
    if hidden:
        out += f" The count includes {_s(hidden, 'milestone')} that you cannot see."
    return out


def last_of(marks: list[Mark]) -> Mark | None:
    """The last milestone by date that the reader can see, of two or more."""
    dated = [m for m in marks if m.seen and m.due is not None]
    return max(dated, key=lambda m: m.due) if len(dated) > 1 else None


# ── The moves of a date ─────────────────────────────────────────────────────

#: Each change of the date of a milestone, from the timeline. ``in_period`` is
#: the window of the report, the one of ``finished``. ``:cap`` bounds the rows of
#: each milestone.
_CHANGES_SQL = """
SELECT c.* FROM unnest(CAST(:ids AS uuid[])) AS i (id)
 CROSS JOIN LATERAL (
    SELECT a.id, a.task_id, a.created_at, a.created_by, a.meta,
           (a.created_at >= {start} AND a.created_at < {end}) AS in_period
      FROM pm_activities a
     WHERE a.task_id = i.id
       AND a.type = 'field_change' AND a.deleted_at IS NULL
       AND a.meta->'changes' @> CAST('[{{"field": "due_at"}}]' AS jsonb)
     ORDER BY a.created_at, a.id
     LIMIT :cap
 ) c
 ORDER BY c.task_id, c.created_at, c.id
"""


def _day(value: Any, zone: Any) -> date | None:
    """The day of a stored value in the zone of the project."""
    plain = date_only(value)
    if plain is not None or not value:
        return plain
    try:
        return day_of(zone, datetime.fromisoformat(str(value)))
    except ValueError:
        return None


def moves_of(rows: list[Any], zone: Any) -> tuple[date | None, list[Move], list[Move]]:
    """``(first day, all moves, moves of the period)`` of one milestone.

    A move is a change from one day to another day. A first date is not a move,
    and a new time on the same day is not one either. The first day is the first
    date that the milestone had."""
    first: date | None = None
    held: date | None = None
    every: list[Move] = []
    recent: list[Move] = []
    for row in rows:
        for change in (from_jsonb(row.meta) or {}).get("changes") or []:
            if not isinstance(change, dict) or change.get("field") != "due_at":
                continue
            old, new = _day(change.get("old"), zone), _day(change.get("new"), zone)
            first = first or old or new
            # A date that was taken off and set again moved from the old day.
            old = old or held
            held = new or old
            if old is None or new is None or old == new:
                continue
            move = Move(day_of(zone, row.created_at), str(row.created_by or ""), old, new)
            every.append(move)
            if row.in_period:
                recent.append(move)
    return first, every, recent


def _days_words(days: list[date], today: date) -> str:
    """"6 and 21 Dec", or "28 Nov and 6 Dec". *days* is in order."""
    if len({(d.year, d.month) for d in days}) == 1:
        return _and([*(str(d.day) for d in days[:-1]), day_words(days[-1], today)])
    return _and([day_words(d, today) for d in days])


def move_words(
    recent: list[Move], names: dict[str, str], today: date,
) -> tuple[str, str, str]:
    """``("moved 10 days later", "In 2 steps, on 6 and 21 Dec", "5 to 15 Jan")``
    for the net move of the period. The caller sends one whose days differ."""
    old, new = recent[0].old, recent[-1].new
    days = (new - old).days
    text_ = f"moved {_s(abs(days), 'day')} {'later' if days > 0 else 'earlier'}"
    who = {m.by for m in recent}
    name = names.get(next(iter(who)).lower()) if len(who) == 1 else None
    by = f", by {name}" if name else ""
    on = sorted({m.on for m in recent})
    if len(recent) == 1:
        how = f"{day_words(on[0], today)}{by}"
    elif len(on) == 1:
        how = f"In {len(recent)} steps on {day_words(on[0], today)}{by}"
    elif len(on) <= 3:
        how = f"In {len(recent)} steps, on {_days_words(on, today)}{by}"
    else:
        how = f"In {len(recent)} steps, the last on {day_words(on[-1], today)}{by}"
    return text_, how, span_words(old, new, today)


# ── The reads ───────────────────────────────────────────────────────────────


async def load_plan(
    db: Any, vis: Any, project_id: str | None, include_subtree: bool,
) -> list[Any]:
    """The milestones of the project, or ``[]`` with the flag off, with no
    project and for a project with none. The render reads it once, first,
    because it decides which sections draw."""
    if project_id is None or not plan_view_allowed(vis.organization_id):
        return []
    project = await load_visible_project(db, vis, project_id)
    return await report_milestones(db, vis, project, include_subtree=include_subtree)


async def _owners(db: Any, task_ids: list[str]) -> dict[str, str]:
    """Who has each task, in words. The caller sends only tasks that the reader
    can open, so the reader can see its assignees too."""
    from gateway.routes.people.core import names_of

    held: dict[str, list[str]] = {}
    for row in (await db.execute(
        text("SELECT task_id, lower(assignee) AS who FROM pm_task_assignees"
             " WHERE task_id = ANY(CAST(:ids AS uuid[])) ORDER BY 1, 2"),
        {"ids": task_ids},
    )).fetchall():
        held.setdefault(str(row.task_id), []).append(row.who)
    names = await names_of(db, {w for who in held.values() for w in who if ":" not in w})
    out: dict[str, str] = {}
    for tid, who in held.items():
        said = [names.get(w) or ("An agent" if w.startswith("agent:") else "Someone")
                for w in who]
        out[tid] = said[0] if len(said) == 1 else f"{said[0]} and {len(said) - 1} more"
    return out


def _more(shown: int, total: int, noun: str) -> list[str]:
    return [f"And {_s(total - shown, noun)} more."] if total > shown else []


class _Facts(NamedTuple):
    """What the parts of one section share."""

    plan: dict[str, Any]
    days: dict[str, date | None]
    moves: dict[str, tuple[date | None, list[Move], list[Move]]]
    states: dict[str, Any]
    today: date
    zone: Any
    #: True when a date has more than :data:`MAX_CHANGES` changes. The line says
    #: no count, because a milestone that the reader cannot see can be one.
    cut: bool = False

    def net(self, i: str) -> tuple[date, date] | None:
        """The first and the last day of the moves of the period, if they differ."""
        recent = self.moves[i][2]
        if self.days[i] is None or not recent or recent[0].old == recent[-1].new:
            return None
        return recent[0].old, recent[-1].new


async def _holds_up(db: Any, vis: Any, facts: _Facts) -> dict[str, Any]:
    """The open tasks behind each late and at-risk milestone."""
    plan, states, today, zone = facts.plan, facts.states, facts.today, facts.zone
    late, risk = ([i for i in plan if (states[i] or {}).get("code") == code]
                  for code in ("late", "at_risk"))
    found = await rollup.open_behind(db, vis, late, risk, MAX_NAMED)
    seen = [r for r in found if r.seen]
    total = found[0].seen_total if found else 0
    hidden = found[0].hidden_total if found else 0
    owners = await _owners(db, [str(r.id) for r in seen]) if seen else {}
    rows = []
    for r in seen:
        mine = plan[str(r.root)]
        due = day_of(zone, r.due_at) if r.due_at else None
        if due is None:
            note, tone = "No date", "none"
        elif due < today:
            note, tone = f"{_s((today - due).days, 'day')} late", "late"
        else:
            note, tone = f"Due {day_words(due, today)}, after the milestone", "after"
            if mine.due_at is None or due <= day_of(zone, mine.due_at):
                note, tone = f"Due {day_words(due, today)}", "none"
        rows.append({
            "id": str(r.id), "task_number": r.task_number, "title": r.title,
            "project_id": str(r.project_id),
            "milestone": mine.title if mine.seen else None,
            "milestone_words": mine.title if mine.seen else "A milestone that you cannot see",
            "owner": owners.get(str(r.id), NO_OWNER),
            "note": note, "tone": tone,
        })
    lines = _more(len(rows), total, "task")
    if hidden:
        lines.append(f"{_s(hidden, 'open task')} that you cannot see"
                     f" also {'holds' if hidden == 1 else 'hold'} it up.")
    if not rows and not hidden:
        lines.append("No open task holds up a milestone.")
    return {"total": total, "hidden": hidden, "rows": rows, "lines": lines}


async def _effort(
    db: Any, vis: Any, scope_sql: str, params: dict[str, Any], *, skip_current_week: bool,
) -> dict[str, Any]:
    """The finished tasks of the period, by milestone.

    The set is the one of ``finished``, for the same window. A milestone and a
    Goal are not tasks, so a closed one is out. A task that the reader cannot
    see is only counted. A task under a cancelled milestone has no milestone
    here, because the plan holds no cancelled one."""
    epics, goals = await _types(db, require_organization(vis))
    where = f"{scope_sql} AND ({triage_exclusion_clause('t')})"
    found = (await db.execute(text(
        cycle_cte_sql(where, skip_current_week=skip_current_week)
        + ", f AS (SELECT t.id, t.parent_task_id,"
          f" ({task_visibility_clause(vis, 't')}) AS seen"
          "  FROM cyc JOIN pm_tasks t ON t.id = cyc.task_id"
          " WHERE cyc.to_category = :done_cat"
          "   AND (t.type_id IS NULL OR NOT t.type_id = ANY(CAST(:not_tasks AS uuid[]))))"
          " SELECT f.*, count(*) OVER () AS every,"
          " count(*) FILTER (WHERE seen) OVER () AS seen_total"
          " FROM f ORDER BY seen DESC, id LIMIT :effort_cap"
    ), {**params, "not_tasks": sorted(epics | goals), "effort_cap": MAX_EFFORT})).fetchall()
    total = found[0].seen_total if found else 0
    hidden = found[0].every - total if found else 0
    more = [f"{_s(hidden, 'more finished task')} that you cannot see"
            f" {'is' if hidden == 1 else 'are'} not in these counts."] if hidden else []
    if total > MAX_EFFORT:
        return {"total": total, "hidden": hidden, "none": None, "rows": [], "lines": more,
                "line": f"{total} tasks{' that you can see' if hidden else ''} were finished."
                        " That is too many to sort by milestone here."
                        " Choose a shorter period."}
    tasks = [{"id": str(r.id), "parent_task_id": r.parent_task_id} for r in found if r.seen]
    await attach_milestone(db, vis, tasks, skip_cancelled=True)
    counts: dict[str, int] = {}
    titles: dict[str, str] = {}
    veiled = none = 0
    for task in tasks:
        mine = task["milestone"]
        if mine and mine.get("hidden"):
            veiled += 1
        elif mine and mine.get("id"):
            counts[mine["id"]] = counts.get(mine["id"], 0) + 1
            titles[mine["id"]] = mine["title"]
        else:
            none += 1
    rows: list[dict[str, Any]] = [
        {"kind": "milestone", "milestone_id": i, "title": titles[i], "count": n}
        for i, n in sorted(counts.items(), key=lambda kv: (-kv[1], titles[kv[0]], kv[0]))
    ]
    lines = []
    if len(rows) > MAX_NAMED:
        rest = rows[MAX_NAMED:]
        lines.append(f"And {_s(sum(r['count'] for r in rest), 'task')}"
                     f" in {_s(len(rest), 'more milestone')}.")
        rows = rows[:MAX_NAMED]
    if veiled:
        rows.append({"kind": "hidden", "milestone_id": None,
                     "title": "Milestones that you cannot see", "count": veiled})
    if none:
        rows.append({"kind": "none", "milestone_id": None, "title": "No milestone",
                     "count": none})
    lines += more
    if not total:
        lead = "No task that you can see was finished." if hidden else "No task was finished."
    elif none:
        lead = (f"{none} of the {_s(total, 'finished task')}"
                f" {'belongs' if none == 1 else 'belong'} to no milestone.")
    else:
        lead = ("The finished task belongs to a milestone." if total == 1
                else f"All {total} finished tasks belong to a milestone.")
    return {"total": total, "hidden": hidden, "none": none, "line": lead,
            "rows": rows, "lines": lines}


def _empty(line: str) -> dict[str, Any]:
    """The section of a report that has no plan to show."""
    return {
        "total": 0, "met": 0, "hidden": 0, "answer": line, "summary": "", "today": None,
        "period": "", "milestones": [], "lines": [],
        "holds_up": {"total": 0, "hidden": 0, "rows": [], "lines": []},
        "changed": {"rows": [], "hidden": 0, "lines": []},
        "effort": {"total": 0, "hidden": 0, "none": 0, "line": "", "rows": [], "lines": []},
    }


def _plan_rows(facts: _Facts, seen: list[str], progress: dict[str, Any]) -> list[dict[str, Any]]:
    """One row for each milestone that the reader can see."""
    rows = []
    for i in seen:
        row, day, first = facts.plan[i], facts.days[i], facts.moves[i][0]
        ghost = first if first and day and first != day else None
        done, total = progress[i]["slices"]["done"], progress[i]["slices"]["total"]
        work = "No tasks" if not total else f"{done} of {_s(total, 'task')} done"
        if progress[i]["hidden"]:
            work += f" and {progress[i]['hidden']} that you cannot see"
        when = "No date" if day is None else day_words(day, facts.today)
        was = day_words(ghost, facts.today) if ghost else None
        state = facts.states[i]
        rows.append({
            "id": i, "task_number": row.task_number, "title": row.title,
            "project_id": str(row.project_id),
            "state": {"code": state["code"], "word": state["word"]} if state else None,
            "due_on": day.isoformat() if day else None,
            "due_words": when,
            "first_on": ghost.isoformat() if ghost else None,
            "first_words": was,
            "done": done, "tasks": total, "progress": work,
            # The one line of the email, the download and the chat.
            "facts": f"{when}{f', first {was}' if was else ''}. {work}.",
        })
    return rows


def _met_words(on: date, due: date | None, today: date) -> str:
    """"3 Dec, 1 day early" for a milestone that was closed on *on*."""
    if due is None:
        return day_words(on, today)
    gap = (on - due).days
    how = "on the day" if not gap else (
        f"{_s(abs(gap), 'day')} {'late' if gap > 0 else 'early'}")
    return f"{day_words(on, today)}, {how}"


async def met_between(
    db: Any, vis: Any, plan: dict[str, Any], states: dict[str, Any],
    start: datetime, end: datetime,
) -> dict[str, datetime | None]:
    """The milestones that were met from *start* to *end*, each with its time.

    One that a person closed was met then. One that no person closed was met with
    its last closed task, and its time is ``None`` when the reader cannot see it."""
    out: dict[str, datetime | None] = {
        i: row.completed_at for i, row in plan.items()
        if row.category in rollup.CLOSED_CATEGORIES and row.completed_at is not None
        and start <= row.completed_at <= end}
    ends = await rollup.last_closed(db, vis, [
        i for i, row in plan.items()
        if (states[i] or {}).get("code") == "met"
        and row.category not in rollup.CLOSED_CATEGORIES], start, end)
    return out | {i: e.completed_at for i, e in ends.items() if e.in_period}


async def read_moves(
    db: Any, ids: list[str], weeks: int, skip_current_week: bool, zone: Any,
) -> tuple[dict[str, tuple[date | None, list[Move], list[Move]]], bool]:
    """:func:`moves_of` for each id, and True when a date has more than
    :data:`MAX_CHANGES` changes. Such a date has no move here."""
    start, end = _window(skip_current_week)
    timeline: dict[str, list[Any]] = {}
    for row in (await db.execute(
        text(_CHANGES_SQL.format(start=start, end=end)),
        {"ids": ids, "weeks": weeks, "cap": MAX_CHANGES + 1},
    )).fetchall():
        timeline.setdefault(str(row.task_id), []).append(row)
    many = {i for i, rows in timeline.items() if len(rows) > MAX_CHANGES}
    return {i: moves_of([] if i in many else timeline.get(i, []), zone) for i in ids}, bool(many)


async def _changed(
    db: Any, vis: Any, facts: _Facts, period: tuple[date, date],
) -> dict[str, Any]:
    """The milestones that were met, then the ones that moved, in the period.

    Met has one meaning in the report: the state. One that a person closed was
    met on that day. One that no person closed was met on the day of its last
    closed task. When the reader cannot see that task, the row has no date."""
    from gateway.routes.people.core import names_of

    names = await names_of(db, {
        m.by for i, row in facts.plan.items() if row.seen
        for m in facts.moves[i][2] if "@" in m.by})
    start = datetime.combine(period[0], datetime.min.time(), tzinfo=UTC)
    end = datetime.combine(period[1], datetime.max.time(), tzinfo=UTC)
    met: list[dict[str, Any]] = []
    moved: list[dict[str, Any]] = []
    hidden = 0
    ends = await met_between(db, vis, facts.plan, facts.states, start, end)
    for i, row in facts.plan.items():
        closed, at = i in ends, ends.get(i)
        recent = facts.moves[i][2]
        if not row.seen:
            hidden += bool(closed or (recent and recent[0].old != recent[-1].new))
            continue
        base = {"milestone_id": i, "title": row.title}
        if closed:
            met.append({**base, "kind": "met", "text": "was met", "span": None,
                        "detail": _met_words(day_of(facts.zone, at), facts.days[i],
                                             facts.today) if at else ""})
        if facts.net(i):
            words, detail, span = move_words(recent, names, facts.today)
            moved.append({**base, "kind": "moved", "text": words, "detail": detail,
                          "span": span})
    rows = met + moved
    lines = _more(MAX_NAMED, len(rows), "change")
    if hidden:
        lines.append(f"{_s(hidden, 'milestone')} that you cannot see also changed.")
    if facts.cut:
        lines.append("The report does not show the moves of a date that changed"
                     f" more than {MAX_CHANGES} times.")
    if not rows and not hidden and not facts.cut:
        lines.append("No milestone was met or moved in this period.")
    return {"rows": rows[:MAX_NAMED], "hidden": hidden, "lines": lines}


async def milestones_body(
    db: Any, vis: Any, found: list[Any], *,
    project_id: str | None, scope_sql: str, params: dict[str, Any],
    period: tuple[date, date], skip_current_week: bool,
) -> dict[str, Any]:
    """The section. *found* is :func:`load_plan`, and *period* holds the first
    and the last day of the window that the report prints."""
    if not found:
        return _empty(NO_PROJECT_LINE if project_id is None else NO_MILESTONE_LINE)
    plan = {str(r.id): r for r in found}
    seen = [i for i, r in plan.items() if r.seen]
    # The zone sits on the root project, so one project has one zone.
    zone = found[0].timezone
    today = rollup._today(zone)
    states = await rollup.milestone_states(db, vis, list(plan))
    progress = await rollup.epic_progress(db, vis, seen)
    moves, cut = await read_moves(
        db, list(plan), params["weeks"], skip_current_week, zone)
    facts = _Facts(
        plan=plan, states=states, today=today, zone=zone,
        days={i: day_of(zone, r.due_at) if r.due_at else None for i, r in plan.items()},
        moves=moves, cut=cut,
    )
    marks = {i: Mark(r.title, (states[i] or {}).get("code"), facts.days[i], bool(r.seen))
             for i, r in plan.items()}
    everyone = list(marks.values())
    last = last_of(everyone)
    last_id = next((i for i in seen if marks[i] is last), None)
    hidden = len(plan) - len(seen)
    lines = _more(len(plan), found[0].total, "milestone")
    if hidden:
        lines.append(f"{_s(hidden, 'milestone')} {'is' if hidden == 1 else 'are'} not shown,"
                     f" because you cannot see {'it' if hidden == 1 else 'them'}.")
    return {
        "total": len(everyone),
        "met": sum(1 for m in everyone if m.code == "met"),
        "hidden": hidden,
        "answer": answer_of(everyone, today),
        "summary": summary_of(everyone, today, facts.net(last_id) if last_id else None),
        "today": today.isoformat(),
        "period": span_words(*period, today),
        "milestones": _plan_rows(facts, seen, progress),
        "lines": lines,
        "holds_up": await _holds_up(db, vis, facts),
        "changed": await _changed(db, vis, facts, period),
        "effort": await _effort(
            db, vis, scope_sql, params, skip_current_week=skip_current_week),
    }


def stand_in(asked: list[str], template: str | None, found: list[Any],
             classic: list[str], order: tuple[str, ...], on: bool) -> list[str]:
    """The sections to draw, when *asked* holds this one.

    A project status report of a project with no milestone is the report of
    before EM-13a: the *classic* sections stand in. So it is with the flag off.
    Any other report keeps the section, which says that there is no milestone,
    and loses it only with the flag off. A report that then asks for nothing
    draws the *classic* sections too, so no saved report opens empty."""
    if SECTION not in asked or (on and (found or template != STATUS_TEMPLATE)):
        return asked
    rest = {s for s in asked if s != SECTION}
    if template == STATUS_TEMPLATE or not rest:
        rest |= set(classic)
    return [s for s in order if s in rest]


__all__ = [
    "SECTION",
    "Mark",
    "Move",
    "answer_of",
    "last_of",
    "load_plan",
    "met_between",
    "milestones_body",
    "move_words",
    "moves_of",
    "read_moves",
    "stand_in",
    "summary_of",
]
