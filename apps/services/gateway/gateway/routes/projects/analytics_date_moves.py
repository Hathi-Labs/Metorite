"""The report section ``date_moves``: how the milestone dates moved (WS-39 EM-13d).

Spec: ``project-docs/specs/projects_reports.md`` §6.12. The template
``retrospective`` (T12, "Look back") is this section.

The parts, in the order that a person reads them:

1. ``answer`` and ``summary``: how many dates moved, and the one that moved the
   most. Fixed rules write them (:func:`answer_of`). No model writes them.
2. ``milestones``: one row for each milestone, with its planned date on each day
   that the plan changed (``points``). The app draws a line for each row.
3. ``moves``: each move of the period, the newest first. A row says the day, the
   person, the two dates, and the count of tasks that were added and finished in
   the week before.

⚠️ **It says facts, and never a cause.** No word here says "because", and a count
stands beside a move with its own days. The reader decides what it means.

⚠️ **The READER decides what shows.** A milestone that the reader cannot see
counts, and it gives no name, no date and no id. A hidden task moves a count.

The list, the changes and the words are the ones of ``analytics_milestones``, so
the look back and the project status report say one thing of one move.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, NamedTuple

from gateway.routes.projects import rollup
from gateway.routes.projects.analytics import MAX_NAMED, _window
from gateway.routes.projects.analytics_milestones import (
    _CHANGES_SQL,
    MAX_CHANGES,
    NO_MILESTONE_LINE,
    NO_PROJECT_LINE,
    Move,
    _day,
    _more,
    _named,
    _s,
    day_words,
    move_words,
    span_words,
)
from gateway.routes.projects.core import from_jsonb, triage_exclusion_clause
from gateway.routes.projects.due_day import day_of
from sqlalchemy import text

#: The key of the section, and the template that is this section.
SECTION = "date_moves"
TEMPLATE = "retrospective"

#: The days before a move that the counts of the move cover.
WEEK = 7


class Step(NamedTuple):
    """The changes of one date on one day, as one step. ``old`` and ``new`` are
    ``None`` for "no date". ``held`` is the last date before the step."""

    at: datetime
    on: date
    by: frozenset[str]
    old: date | None
    new: date | None
    held: date | None

    @property
    def moved(self) -> bool:
        """A move goes from one day to another day. A first date is not a move."""
        return self.new is not None and self.held is not None and self.new != self.held


class Track(NamedTuple):
    """The planned date of one milestone over the period."""

    start: date | None
    steps: list[Step]
    end: date | None

    @property
    def moves(self) -> list[Step]:
        return [s for s in self.steps if s.moved]

    @property
    def days(self) -> int:
        """The days of the net move. 0 for a date that came back."""
        moves = self.moves
        return (moves[-1].new - moves[0].held).days if moves else 0


class Fact(NamedTuple):
    """One milestone, as the rules of the answer read it. ``title`` is ``None``
    for one that the reader cannot see."""

    title: str | None
    moved: bool
    days: int
    end: date | None


# ── The rules ───────────────────────────────────────────────────────────────


def track_of(
    rows: list[Any], today_due: date | None, zone: Any, first: date, last: date,
) -> Track:
    """The planned date of one milestone from *first* to *last*, in the days of the
    project. *rows* is each change of the date, in order, and *today_due* is the
    date that it has now."""
    begin: date | None = today_due
    days: list[Step] = []
    found = False
    for row in rows:
        for change in (from_jsonb(row.meta) or {}).get("changes") or []:
            if not isinstance(change, dict) or change.get("field") != "due_at":
                continue
            old, new = _day(change.get("old"), zone), _day(change.get("new"), zone)
            if not found:
                found, begin = True, old
            on = day_of(zone, row.created_at)
            if on > last:
                continue
            who = frozenset({str(row.created_by or "")})
            if days and days[-1].on == on:
                days[-1] = days[-1]._replace(
                    at=row.created_at, by=days[-1].by | who, new=new)
            else:
                days.append(Step(row.created_at, on, who, old, new, None))
    # A date that one day set and took back was never the plan. So ``held`` comes
    # from the whole days, and not from each change.
    held, start, end = begin, begin, begin
    steps: list[Step] = []
    for step in days:
        if step.old == step.new:
            continue
        held = step.old or held
        if step.on < first:
            start = step.new
        else:
            steps.append(step._replace(held=held))
        held = step.new or held
        end = step.new
    return Track(start, steps, end)


def _way(days: int) -> str:
    return f"{_s(abs(days), 'day')} {'later' if days > 0 else 'earlier'}"


def _change(track: Track) -> str:
    """What the date of one milestone did, in a few words."""
    if track.moves:
        out = f"Moved {_way(track.days)}" if track.days else "Moved and came back"
        return out if track.end else f"{out}, and then the date was removed"
    if not track.end and (track.start or track.steps):
        return "The date was removed"
    if track.end and not track.start:
        # A date that was taken away before the period and set again is no first one.
        return "The date was set again" if track.steps[0].held else "Got its first date"
    return "Did not move"


def answer_of(facts: list[Fact], today: date, *, cut: bool = False) -> str:
    """The answer, in one sentence. It names the date with the largest net move
    that the reader can see, and it counts the others.

    *cut* says that a date has too many changes to read, so the report cannot say
    that none moved."""
    moved = [f for f in facts if f.moved]
    if not moved:
        if cut:
            return "The report cannot show the moves of each milestone date."
        return "No milestone date moved in this period."
    seen = [f for f in moved if f.title is not None]
    if not seen:
        if len(moved) == 1:
            return "A milestone that you cannot see moved."
        return f"{len(moved)} milestones that you cannot see moved."
    lead = max(seen, key=lambda f: abs(f.days))
    if lead.days:
        out = f"{_named(lead.title)} moved {_way(lead.days)}"
    else:
        back = f" to {day_words(lead.end, today)}" if lead.end else ""
        out = f"{_named(lead.title)} moved and came back{back}"
    rest = len(moved) - 1
    return f"{out}, and {rest} more {'milestone' if rest == 1 else 'milestones'} moved." if (
        rest) else f"{out}."


def summary_of(facts: list[Fact], hidden: int) -> str:
    """The line under the answer: how many of the milestones moved."""
    moved = sum(1 for f in facts if f.moved)
    if len(facts) == 1:
        out = "The report covers 1 milestone."
    elif not moved:
        out = f"The report covers {len(facts)} milestones."
    else:
        out = f"{moved} of {len(facts)} milestones moved in this period."
    if hidden:
        out += f" The count includes {_s(hidden, 'milestone')} that you cannot see."
    return out


def around_words(added: int, finished: int) -> str:
    """"In the 7 days before: 3 tasks added, 1 finished.", or "" for none."""
    said = [f"{_s(added, 'task')} added"] if added else []
    if finished:
        said.append(f"{finished if added else _s(finished, 'task')} finished")
    return f"In the {WEEK} days before: {', '.join(said)}." if said else ""


# ── The reads ───────────────────────────────────────────────────────────────

#: The tasks under a milestone that were added, and that were finished, in the
#: week before each move. It counts the slices that are in the milestone now, as
#: each other count of a milestone does.
_AROUND_SQL = (
    rollup._DESCENDANTS_CTE
    + f"""
SELECT m.n,
       count(*) FILTER (WHERE t.created_at > m.at - make_interval(days => :days)
                          AND t.created_at <= m.at) AS added,
       count(*) FILTER (WHERE s.category = 'done'
                          AND t.completed_at > m.at - make_interval(days => :days)
                          AND t.completed_at <= m.at) AS finished
  FROM unnest(CAST(:of AS uuid[]), CAST(:ats AS timestamptz[]))
       WITH ORDINALITY AS m (root, at, n)
  JOIN d ON d.root = m.root
  JOIN pm_tasks t ON t.id = d.id
  LEFT JOIN pm_task_statuses s ON s.id = t.status_id
 WHERE NOT {rollup._HAS_CHILD_SQL}
   AND ({triage_exclusion_clause('t')})
 GROUP BY m.n
"""
)


def _empty(line: str) -> dict[str, Any]:
    return {"total": 0, "moved": 0, "hidden": 0, "answer": line, "summary": "",
            "today": None, "from_on": None, "to_on": None, "period": "", "milestones": [], "lines": [],
            "moves": {"total": 0, "rows": [], "lines": []}}


def _rows(
    plan: dict[str, Any], tracks: dict[str, Track], states: dict[str, Any],
    made: dict[str, date], first: date, last: date, today: date,
) -> list[dict[str, Any]]:
    """One row for each milestone that the reader can see: the ones that moved
    come first, the largest net move first."""
    out = []
    seen = [i for i, r in plan.items() if r.seen]
    for i in sorted(seen, key=lambda i: (not tracks[i].moves, -abs(tracks[i].days))):
        row, track, state = plan[i], tracks[i], states[i]
        points = [{"on": max(first, made.get(i, first)).isoformat(), "due": track.start}]
        points += [{"on": min(max(s.on, first), last).isoformat(), "due": s.new}
                   for s in track.steps]
        points.append({"on": last.isoformat(), "due": track.end})
        was = track.moves[0].held if track.days else None
        when = day_words(track.end, today) if track.end else "No date"
        change = _change(track)
        out.append({
            "id": i, "task_number": row.task_number, "title": row.title,
            "project_id": str(row.project_id),
            "state": {"code": state["code"], "word": state["word"]} if state else None,
            "moved": bool(track.moves),
            "due_on": track.end.isoformat() if track.end else None, "due_words": when,
            "first_on": was.isoformat() if was else None,
            "first_words": day_words(was, today) if was else None,
            "change": change,
            "points": [{**p, "due": p["due"].isoformat() if p["due"] else None}
                       for p in points],
            # The one line of the email, the download and the chat.
            "facts": f"{change}"
                     + (f", {span_words(was, track.end, today)}." if was and track.end
                        else f". {when}."),
        })
    return out


async def _moves(
    db: Any, vis: Any, plan: dict[str, Any], tracks: dict[str, Track], today: date,
) -> dict[str, Any]:
    """Each move of the period that the reader can see, the newest first."""
    from gateway.routes.people.core import names_of

    every = sorted(((i, s) for i, r in plan.items() if r.seen for s in tracks[i].moves),
                   key=lambda m: m[1].at, reverse=True)
    shown = every[:MAX_NAMED]
    names = await names_of(db, {w for _, s in shown for w in s.by if "@" in w})
    around = {int(r.n): r for r in (await db.execute(text(_AROUND_SQL), {
        "roots": sorted({i for i, _ in shown}), "of": [i for i, _ in shown],
        "ats": [s.at for _, s in shown], "days": WEEK,
        "vis_org": vis.organization_id,
    })).fetchall()} if shown else {}
    rows = []
    for n, (i, step) in enumerate(shown, 1):
        by = next(iter(step.by)) if len(step.by) == 1 else ""
        words, detail, span = move_words(
            [Move(step.on, by, step.held, step.new)], names, today)
        near = around.get(n)
        rows.append({
            "milestone_id": i, "title": plan[i].title, "on": step.on.isoformat(),
            "text": words, "detail": detail, "span": span,
            "around": around_words(near.added, near.finished) if near else "",
        })
    return {"total": len(every), "rows": rows, "lines": _more(len(rows), len(every), "move")}


async def date_moves_body(
    db: Any, vis: Any, found: list[Any], *,
    project_id: str | None, weeks: int, period: tuple[date, date], skip_current_week: bool,
) -> dict[str, Any]:
    """The section. *found* is ``analytics_milestones.load_plan``, and *period*
    holds the first and the last day of the window that the report prints."""
    if not found:
        return _empty(NO_PROJECT_LINE if project_id is None else NO_MILESTONE_LINE)
    plan = {str(r.id): r for r in found}
    zone = found[0].timezone
    today = rollup._today(zone)
    # The days are the ones of the project. The running week ends today, also when
    # its Monday has come there and not in UTC.
    first = period[0]
    last = max(first, min(period[1], today) if skip_current_week else today)
    low, high = _window(skip_current_week)
    timeline: dict[str, list[Any]] = {}
    for row in (await db.execute(
        text(_CHANGES_SQL.format(start=low, end=high)),
        {"ids": list(plan), "weeks": weeks, "cap": MAX_CHANGES + 1},
    )).fetchall():
        timeline.setdefault(str(row.task_id), []).append(row)
    # A date with too many changes is out of the picture. A cut list would draw a
    # wrong line.
    cut = {i for i, rows in timeline.items() if len(rows) > MAX_CHANGES}
    plan = {i: r for i, r in plan.items() if i not in cut}
    made = {str(r.id): day_of(zone, r.created_at) for r in (await db.execute(
        text("SELECT id, created_at FROM pm_tasks WHERE id = ANY(CAST(:ids AS uuid[]))"),
        {"ids": list(plan)},
    )).fetchall()}
    tracks = {i: track_of(timeline.get(i, []), day_of(zone, r.due_at) if r.due_at else None,
                          zone, first, last) for i, r in plan.items()}
    # A milestone that was made after the period has no place in it.
    plan = {i: r for i, r in plan.items() if made[i] <= last}
    states = await rollup.milestone_states(db, vis, list(plan))
    facts = [Fact(r.title if r.seen else None, bool(tracks[i].moves), tracks[i].days,
                  tracks[i].end) for i, r in plan.items()]
    hidden = sum(1 for r in plan.values() if not r.seen)
    lines = _more(len(found), found[0].total, "milestone")
    if cut:
        lines.append("The report does not show a milestone whose date changed"
                     f" more than {MAX_CHANGES} times.")
    return {
        "total": len(facts),
        "moved": sum(1 for f in facts if f.moved),
        "hidden": hidden,
        "answer": answer_of(facts, today, cut=bool(cut)),
        "summary": summary_of(facts, hidden) if facts else "",
        "today": today.isoformat(),
        "from_on": first.isoformat(), "to_on": last.isoformat(),
        "period": span_words(first, last, today),
        "milestones": _rows(plan, tracks, states, made, first, last, today),
        "lines": lines,
        "moves": await _moves(db, vis, plan, tracks, today),
    }


__all__ = [
    "SECTION",
    "TEMPLATE",
    "Fact",
    "Step",
    "Track",
    "answer_of",
    "around_words",
    "date_moves_body",
    "summary_of",
    "track_of",
]
