"""The report section ``client_update``: what a client may read (WS-39 EM-13e).

Spec: ``project-docs/specs/projects_reports.md`` §6.13. The template
``stakeholder_update`` (T9, "Client update") is this section.

⚠️ **This text can leave the company.** So the section is a list of what may go
out, and not a filter on what may not:

1. ``project``: the name of the project.
2. ``answer``: what is done, what is past its date and what comes next. Fixed
   rules write it (:func:`answer_of`). No model writes it.
3. ``done`` and ``next``: the title and the date of a milestone.
4. ``note`` and ``ask``: two texts that a person wrote for the client. They come
   from the config, and no model writes them.

It holds no name of a person, no task, no count of tasks, no state word of the
team and no id. A milestone that the reader cannot see is not in it at all.

⚠️ ``for_you`` is the one key that is NOT for the client. It tells the author what
the update leaves out, so that they can say it in the note. No copy, no download
and no email prints it. ``CLIENT_KEYS`` names the keys that may go out, and the
fences hold each printer to it.

⚠️ **The section stands alone** (``reports.normalise_report_config``). A part of
another kind names people, so one report never holds both. And the classic parts
never stand in for this section, with the flag off or with no milestone.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any, NamedTuple
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from gateway.routes.projects import rollup
from gateway.routes.projects.analytics import MAX_NAMED
from gateway.routes.projects.analytics_milestones import (
    NO_MILESTONE_LINE,
    NO_PROJECT_LINE,
    _and,
    _more,
    _named,
    _s,
    day_words,
    met_between,
    read_moves,
    span_words,
)
from gateway.routes.projects.core import load_visible_project
from gateway.routes.projects.due_day import day_of, zone_name
from gateway.routes.projects.flags import plan_view_allowed

#: The key of the section, and the template that is this section.
SECTION = "client_update"
TEMPLATE = "stakeholder_update"

#: The keys that the client may read. ``for_you`` is the author's.
CLIENT_KEYS: tuple[str, ...] = ("project", "period", "answer", "done", "next", "note", "ask")

#: The two texts of a person in the config, each with its name in a refusal.
TEXTS: dict[str, str] = {
    "client_note": "The note to the client",
    "client_ask": "What the client must do",
}
MAX_TEXT = 2000

ALONE_REASON = (
    "A client update stands alone, because the other parts name people and tasks."
    " Save a second report for them."
)
NO_SCHEDULE_REASON = (
    "A client update sends nothing. Copy it or download it, and send it yourself."
)
NOT_ON_LINE = "Milestones are not on in your organization, so the update has no plan."


class Item(NamedTuple):
    """One milestone that the reader can see. ``met_on`` is the day it was met in
    the period. ``met`` with no ``met_on`` is an earlier one, or an unknown day.
    ``after`` says that it was met after the last day of the period."""

    title: str
    due: date | None
    met: bool = False
    in_period: bool = False
    met_on: date | None = None
    after: bool = False


def config_texts(raw: dict[str, Any]) -> dict[str, str]:
    """The texts of a person in *raw*. An empty one adds no key. 422 for a text
    that is not a string or that is too long."""
    out: dict[str, str] = {}
    for key, name in TEXTS.items():
        value = raw.get(key)
        if value is None:
            continue
        if not isinstance(value, str):
            raise HTTPException(status_code=422, detail=f"config.{key} must be text.")
        value = value.strip()
        if len(value) > MAX_TEXT:
            raise HTTPException(
                status_code=422, detail=f"{name} is at most {MAX_TEXT} characters.")
        if value:
            out[key] = value
    return out


def _sorted(items: list[Item], today: date) -> tuple[list[Item], list[Item], list[Item]]:
    """``(done in the period, past their date, coming)``, each in the order that
    a person reads: the newest done one first, then by date."""
    done = sorted((i for i in items if i.met and i.in_period),
                  key=lambda i: i.met_on or date.min, reverse=True)
    dated = sorted((i for i in items if not i.met and i.due), key=lambda i: i.due or today)
    return done, [i for i in dated if i.due < today], [i for i in dated if i.due >= today]


def answer_of(items: list[Item], today: date, *, whole: bool = True) -> str:
    """The first line of the update. In order: what is done, what is past its
    date, what comes next. It hides no date that passed. ``""`` when there is
    nothing to say.

    ⚠️ *whole* is False when the project has a milestone that is not in *items*. Then
    it never says "All", because an open one can stand outside the list."""
    done, late, coming = _sorted(items, today)
    out: list[str] = []
    if whole and items and all(i.met for i in items):
        if len(items) == 1:
            return f"{_named(items[0].title)} is done."
        return f"All {len(items)} milestones are done."
    if len(done) == 1:
        out.append(f"{_named(done[0].title)} is done.")
    elif len(done) == 2:
        out.append(f"{_and([_named(i.title) for i in done])} are done.")
    elif done:
        out.append(f"{_named(done[0].title)} and {len(done) - 1} more milestones are done.")
    if late:
        lead = (f"{_named(late[0].title)} was planned for {day_words(late[0].due, today)}"
                " and is not done yet")
        rest = len(late) - 1
        out.append(f"{lead}." if not rest else (
            f"{lead}, and {_s(rest, 'more milestone')}"
            f" {'is' if rest == 1 else 'are'} past {'its' if rest == 1 else 'their'} date."))
    if coming:
        out.append(f"Next is {_named(coming[0].title)},"
                   f" planned for {day_words(coming[0].due, today)}.")
    return " ".join(out)


def lists_of(items: list[Item], today: date) -> tuple[dict[str, Any], dict[str, Any]]:
    """``done`` and ``next``: the rows that the client reads."""
    done, late, coming = _sorted(items, today)
    first = [{"title": i.title, "when": day_words(i.met_on, today) if i.met_on else ""}
             for i in done]
    then = [{"title": i.title,
             "when": f"Planned for {day_words(i.due, today)}, not done yet"} for i in late]
    then += [{"title": i.title, "when": day_words(i.due, today)} for i in coming]

    def part(rows: list[dict[str, Any]]) -> dict[str, Any]:
        return {"rows": rows[:MAX_NAMED], "lines": _more(MAX_NAMED, len(rows), "milestone")}

    return part(first), part(then)


def for_you_of(
    items: list[Item], today: date, *, hidden: int = 0, over: int = 0,
    risk: list[str] | None = None, moved: list[tuple[str, date, date]] | None = None,
) -> list[str]:
    """What the update leaves out, for its author only."""
    out: list[str] = []
    for title, old, new in (moved or [])[:MAX_NAMED]:
        out.append(f"The date of {_named(title)} moved, {span_words(old, new, today)}."
                   " The update shows only the new date.")
    for title in (risk or [])[:MAX_NAMED]:
        out.append(f"{_named(title)} is at risk. The update does not say so.")
    blank = [i for i in items if not i.met and not i.due]
    if len(blank) == 1:
        out.append(f"{_named(blank[0].title)} has no date, so it is not in the update.")
    elif blank:
        out.append(f"{len(blank)} milestones have no date, so they are not in the update.")
    if hidden:
        out.append(f"{_s(hidden, 'milestone')} that you cannot see"
                   f" {'is' if hidden == 1 else 'are'} not in the update.")
    if (hidden or over) and items and all(i.met for i in items):
        out.append("Each milestone that you can see is done. The update does not say that"
                   " all are done, because it does not hold each one.")
    later = [i for i in items if i.after]
    if len(later) == 1:
        out.append(f"{_named(later[0].title)} was done after this period, so it is not in the"
                   " update. Choose a period that ends later to show it.")
    elif later:
        out.append(f"{len(later)} milestones were done after this period, so they are not in the"
                   " update. Choose a period that ends later to show them.")
    if over:
        out.append(f"The project has {_s(over, 'more milestone')} than the update can read.")
    return out


async def client_update_body(
    db: Any, vis: Any, found: list[Any], *,
    project_id: str | None, weeks: int, period: tuple[date, date],
    skip_current_week: bool, note: str, ask: str,
) -> dict[str, Any]:
    """The section. *found* is ``analytics_milestones.load_plan``, and *period*
    holds the first and the last day of the window that the report prints."""
    project = await load_visible_project(db, vis, project_id) if project_id else None
    zone = found[0].timezone if found else getattr(project, "timezone", None)
    today = rollup._today(zone)
    said = {"project": project.name if project else "",
            "period": span_words(*period, today), "note": note, "ask": ask}
    if not found:
        why = (NO_PROJECT_LINE if project is None
               else NO_MILESTONE_LINE if plan_view_allowed(vis.organization_id)
               else NOT_ON_LINE)
        nothing = {"rows": [], "lines": []}
        return {**said, "answer": "", "done": nothing, "next": dict(nothing),
                "for_you": [why]}
    # Only what the reader can see goes in. The client gets no count of the rest.
    plan = {str(r.id): r for r in found if r.seen}
    days = {i: day_of(zone, r.due_at) if r.due_at else None for i, r in plan.items()}
    states = await rollup.milestone_states(db, vis, list(plan)) if plan else {}
    codes = {i: (states[i] or {}).get("code") for i in plan}
    # The days of the project, and not of UTC: the client reads the period and the
    # day of each milestone beside each other.
    tz = ZoneInfo(zone_name(zone))
    first = datetime.combine(period[0], time.min, tzinfo=tz)
    last = datetime.combine(period[1], time.max, tzinfo=tz)
    met = await met_between(db, vis, plan, states, first, last)
    after = {} if period[1] >= today else await met_between(
        db, vis, plan, states, last + timedelta(microseconds=1),
        datetime.combine(today, time.max, tzinfo=tz))
    items = [Item(r.title, days[i], codes[i] == "met" or i in met, i in met,
                  day_of(zone, met[i]) if met.get(i) else None, i in after)
             for i, r in plan.items()]
    moves, _ = await read_moves(db, list(plan), weeks, skip_current_week, zone)
    moved = []
    for i, r in plan.items():
        recent = moves[i][2]
        if codes[i] != "met" and days[i] and recent and recent[0].old != recent[-1].new:
            moved.append((r.title, recent[0].old, recent[-1].new))
    done, then = lists_of(items, today)
    hidden, over = len(found) - len(plan), found[0].total - len(found)
    return {
        **said,
        "answer": answer_of(items, today, whole=not hidden and over <= 0),
        "done": done, "next": then,
        "for_you": for_you_of(
            items, today, hidden=hidden, over=over,
            risk=[r.title for i, r in plan.items() if codes[i] == "at_risk"], moved=moved),
    }


__all__ = [
    "ALONE_REASON",
    "CLIENT_KEYS",
    "MAX_TEXT",
    "NO_SCHEDULE_REASON",
    "SECTION",
    "TEMPLATE",
    "TEXTS",
    "Item",
    "answer_of",
    "client_update_body",
    "config_texts",
    "for_you_of",
    "lists_of",
]
