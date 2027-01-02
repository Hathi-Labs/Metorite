"""The report section ``all_projects``: one lane for each project (WS-39 EM-13b).

Spec: ``project-docs/specs/projects_reports.md`` §6.10. The Overview opens with
it, and the template ``portfolio_health`` ("All projects", T10) is it as a
report. Each lane holds the milestones of one project on one date axis, and the
worst project comes first.

⚠️ **This module holds no second rule.** The milestones are
``plan_apply.lane_milestones``, the state of each one is
``rollup.milestone_states``, and the sentence of a lane is
``analytics_milestones.answer_of``. So a lane says what the Project status
report of that project says. §6.10 names the two cases where they differ.

⚠️ **Every word is made here**, and the app, the email, the download and the
chat print it. A name and a title are text that a person wrote.

**The reader decides.** A project that the reader cannot see is not here, and no
count names it. In a project that they can see, a milestone that they cannot see
moves a count and a state, and it gives no name, no date and no id.
"""

from __future__ import annotations

from datetime import date
from typing import Any, NamedTuple

from gateway.routes.projects import rollup
from gateway.routes.projects.analytics_milestones import (
    Mark,
    _group,
    _more,
    _named,
    _s,
    answer_of,
    day_words,
)
from gateway.routes.projects.core import (
    MAX_DEPTH,
    REPORTABLE_STATUSES,
    reportable_project_clause,
)
from gateway.routes.projects.due_day import day_of
from gateway.routes.projects.flags import plan_view_allowed
from gateway.routes.projects.plan_apply import lane_milestones
from sqlalchemy import text

#: The key of the section, and the template that is this section alone.
SECTION = "all_projects"
TEMPLATE = "portfolio_health"

#: The most lanes of the picture. The worst ones stay, and a line counts the rest.
MAX_LANES = 50
#: The most milestones that one read sorts. With more, the section gives no lane
#: and asks for a smaller scope, because a cut list would give a wrong state.
MAX_MILESTONES = 5000

NONE_LINE = "No open project here has a milestone."
TOO_MANY_LINE = (f"There are more than {MAX_MILESTONES} milestones here."
                 " Choose one space or one project.")

#: The states from the worst to the best. A lane takes the first one that one of
#: its milestones has. ``None`` is an open milestone with tasks and no date.
ORDER: tuple[str | None, ...] = (
    "late", "at_risk", "ready_to_check", "on_track", "no_tasks", None, "met")


class Lane(NamedTuple):
    """One project, as the rules below read it."""

    id: str
    name: str
    marks: list[Mark]
    #: Today in the zone of the project, the day that its states read.
    today: date

    @property
    def code(self) -> str | None:
        codes = {m.code for m in self.marks}
        return next(c for c in ORDER if c in codes)

    def lead(self, code: str) -> Mark | None:
        """The milestone in *code* with the first date, of the ones that the
        reader can see."""
        seen = [m for m in self.marks if m.seen and m.code == code]
        return min(seen, key=lambda m: m.due or date.max) if seen else None

    @property
    def days_late(self) -> int:
        """The most days late. 0 when the reader can see no late one, so the
        place of a lane never tells the date of a hidden milestone."""
        mark = self.lead("late")
        return max((self.today - mark.due).days, 1) if mark and mark.due else 0


def worst_first(lanes: list[Lane]) -> list[Lane]:
    """The order of the picture: the state, then the days late, then the next
    date, then the name."""
    def key(lane: Lane) -> tuple[Any, ...]:
        code = lane.code
        mark = lane.lead(code) if code else None
        due = mark.due if mark and mark.due else date.max
        return ORDER.index(code), -lane.days_late, due, lane.name.casefold(), lane.id
    return sorted(lanes, key=key)


def _others(rest: int, what: str) -> str:
    if not rest:
        return "."
    return f", and {_s(rest, 'more project')} {'has' if rest == 1 else 'have'} {what}."


def answer_for(lanes: list[Lane]) -> str:
    """The answer of the section, in fixed rules. *lanes* is worst first.

    1. Late: name the project that is the most behind, and count the others.
    2. At risk: name the project with the next date, and count the others. A
       project that is in rule 1 is not in rule 2.
    3. Neither: say so, then what is ready to check, then the next date.
    4. Else the words of :func:`answer_of` over each milestone."""
    out: list[str] = []
    if late := [x for x in lanes if x.code == "late"]:
        days = late[0].days_late
        what = f"a milestone that is {_s(days, 'day')} late" if days else "a late milestone"
        out.append(f"{_named(late[0].name)} has {what}"
                   + _others(len(late) - 1, "a late one"))
    if risk := [x for x in lanes if x.code == "at_risk"]:
        out.append(f"{_named(risk[0].name)} has a milestone at risk"
                   + _others(len(risk) - 1, "one at risk"))
    if out:
        return " ".join(out)

    every = [(lane, m) for lane in lanes for m in lane.marks]
    if ready := [x for x in lanes if x.code == "ready_to_check"]:
        out.append(f"{_named(ready[0].name)} has a milestone that is ready to check"
                   + _others(len(ready) - 1, "one that is ready"))
    track = [(lane, m) for lane, m in every if m.code == "on_track"]
    dated = [(lane, m) for lane, m in track if m.seen and m.due is not None]
    if dated:
        lane, mark = min(dated, key=lambda x: (x[1].due, x[0].name.casefold(), x[0].id))
        which = "The next milestone" if all(m.seen for _, m in track) else (
            "The next milestone that you can see")
        out.append(f"{which}, {_named(mark.title)} in {_named(lane.name)}, is on track for"
                   f" {day_words(mark.due, lane.today)}.")
    elif track:
        out.append(_group([m for _, m in track], None, "on track", "on track"))
    if out:
        return " ".join(["No milestone is late or at risk.", *out])
    return answer_of([m for _, m in every], lanes[0].today)


def summary_for(lanes: list[Lane], bare: int) -> str:
    """The line under the answer. *bare* is the count of the projects with no
    milestone that the reader can see."""
    marks = [m for lane in lanes for m in lane.marks]
    met = sum(1 for m in marks if m.code == "met")
    hidden = sum(1 for m in marks if not m.seen)
    out = (f"{_s(len(lanes), 'project')} {'has' if len(lanes) == 1 else 'have'} milestones,"
           f" and {met} of {_s(len(marks), 'milestone')}"
           f" {'is' if met == 1 else 'are'} met.")
    if hidden:
        out += f" The count includes {_s(hidden, 'milestone')} that you cannot see."
    if bare:
        out += (f" {_s(bare, 'project')} {'has' if bare == 1 else 'have'}"
                " no milestone yet.")
    return out


#: The lane of each live project. A lane starts at a project in a space or in a
#: folder of a space, and its subprojects and their folders join it. So a lane is
#: the project that a member opens. Below a project that the reader cannot see, the
#: next project that they can see starts a lane. ``off`` is true when the lane, or
#: a node above it, is finished, stopped or archived (D-PM-32).
#:
#: ``:scope`` is the project of the report, or NULL. The walk starts at the spaces
#: in each case, so the scope changes no state and no lane above it. Inside a
#: project, the chosen node is the one lane. A personal tree holds no milestones.
_LANES_SQL = """
WITH RECURSIVE nodes AS MATERIALIZED (
    SELECT p.id, p.parent_project_id, p.personal_owner, p.archived_at,
           coalesce(p.kind, 'project') = 'project' AS works,
           ({seen}) AS seen, ({reportable}) AS counts
      FROM pm_projects p
     WHERE p.organization_id = CAST(:vis_org AS uuid)
), walk AS (
    SELECT n.id, n.id AS lane, true AS loose, NOT n.counts AS off,
           n.id = CAST(:scope AS uuid) AS inside,
           n.id = CAST(:scope AS uuid) AS lane_inside, 0 AS depth
      FROM nodes n
     WHERE n.parent_project_id IS NULL AND n.personal_owner IS NULL
       AND n.archived_at IS NULL
    UNION ALL
    SELECT n.id,
           CASE WHEN w.loose AND n.works THEN n.id ELSE w.lane END,
           w.loose AND NOT (n.works AND n.seen),
           w.off OR (w.loose AND NOT n.counts),
           coalesce(w.inside, false) OR coalesce(n.id = CAST(:scope AS uuid), false),
           CASE WHEN w.loose AND n.works
                THEN coalesce(w.inside, false) OR coalesce(n.id = CAST(:scope AS uuid), false)
                ELSE w.lane_inside END,
           w.depth + 1
      FROM walk w JOIN nodes n ON n.parent_project_id = w.id
     WHERE n.archived_at IS NULL AND w.depth < :max_depth
), placed AS (
    SELECT w.id, w.off,
           CASE WHEN CAST(:scope AS uuid) IS NULL OR w.lane_inside THEN w.lane
                ELSE CAST(:scope AS uuid) END AS lane
      FROM walk w
     WHERE CAST(:scope AS uuid) IS NULL
        OR (w.inside AND (:subtree OR w.id = CAST(:scope AS uuid)))
)
SELECT w.id, w.lane, p.name,
       n.works AND p.parent_project_id IS NOT NULL AS project
  FROM placed w
  JOIN nodes n ON n.id = w.lane
  JOIN pm_projects p ON p.id = w.lane
 WHERE n.seen AND NOT w.off
"""


async def _lanes(
    db: Any, vis: Any, project_id: str | None, include_subtree: bool,
) -> list[Any]:
    return list((await db.execute(
        text(_LANES_SQL.format(seen=vis.project_clause("p.id"),
                               reportable=reportable_project_clause("p"))),
        {"scope": project_id, "subtree": include_subtree, "max_depth": MAX_DEPTH,
         "reportable_states": sorted(REPORTABLE_STATUSES), **vis.params},
    )).fetchall())


def _empty(answer: str, total: int | None = 0) -> dict[str, Any]:
    return {"total": total, "answer": answer, "summary": "", "today": None,
            "projects": [], "lines": []}


def _lane_row(lane: Lane, rows: list[Any]) -> dict[str, Any]:
    """One lane. *rows* and ``lane.marks`` have one order."""
    code = lane.code
    met = sum(1 for m in lane.marks if m.code == "met")
    hidden = sum(1 for m in lane.marks if not m.seen)
    count = f"{met} of {_s(len(lane.marks), 'milestone')} met"
    if hidden:
        count += f", with {hidden} that you cannot see"
    return {
        "id": lane.id, "name": lane.name,
        "state": {"code": code, "word": rollup.STATE_WORDS[code]} if code else None,
        # The answer of the Project status report of this project.
        "answer": answer_of(lane.marks, lane.today),
        "met": met, "total": len(lane.marks), "progress": count,
        "milestones": [
            {"id": str(row.id), "title": mark.title,
             "state": ({"code": mark.code, "word": rollup.STATE_WORDS[mark.code]}
                       if mark.code else None),
             "due_on": mark.due.isoformat(), "due_words": day_words(mark.due, lane.today)}
            for row, mark in zip(rows, lane.marks, strict=True)
            if mark.seen and mark.due is not None
        ],
    }


async def all_projects_body(
    db: Any, vis: Any, *, project_id: str | None, include_subtree: bool,
) -> dict[str, Any]:
    """The section for the whole organization, or for the part below *project_id*,
    which the caller loaded through the visibility seam."""
    if not plan_view_allowed(vis.organization_id):
        return _empty(NONE_LINE)
    nodes = await _lanes(db, vis, project_id, include_subtree)
    found = await lane_milestones(
        db, vis, {str(n.id): str(n.lane) for n in nodes}, MAX_MILESTONES)
    if not found:
        return _empty(NONE_LINE)
    if found[0].total > MAX_MILESTONES:
        # Nobody counts the projects here, and 0 would say that there is none.
        return _empty(TOO_MANY_LINE, None)
    states = await rollup.milestone_states(db, vis, [str(r.id) for r in found])
    rows: dict[str, list[Any]] = {}
    for row in found:
        rows.setdefault(str(row.lane), []).append(row)
    names = {str(n.lane): n.name for n in nodes}
    lanes = worst_first([
        Lane(i, names[i], [
            Mark(r.title, (states[str(r.id)] or {}).get("code"),
                 day_of(r.timezone, r.due_at) if r.due_at else None, bool(r.seen))
            for r in mine], rollup._today(mine[0].timezone))
        for i, mine in rows.items()])
    bare = len({str(n.lane) for n in nodes if n.project} - set(rows))

    from gateway.routes.projects.personal import stored_zone

    return {
        "total": len(lanes),
        "answer": answer_for(lanes),
        "summary": summary_for(lanes, bare),
        # One line marks today for all lanes, so it is the day of the reader.
        "today": rollup._today(await stored_zone(db, vis.email)).isoformat(),
        "projects": [_lane_row(x, rows[x.id]) for x in lanes[:MAX_LANES]],
        "lines": _more(MAX_LANES, len(lanes), "project"),
    }


__all__ = [
    "SECTION",
    "TEMPLATE",
    "Lane",
    "all_projects_body",
    "answer_for",
    "summary_for",
    "worst_first",
]
