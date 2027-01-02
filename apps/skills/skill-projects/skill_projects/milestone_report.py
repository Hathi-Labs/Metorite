"""How the chat says the report sections ``milestones`` (WS-39 EM-13a,
``projects_reports.md`` §6.9), ``all_projects`` (EM-13b, §6.10),
``date_moves`` (EM-13d, §6.12) and ``client_update`` (EM-13e, §6.13).

The gateway makes every word (``analytics_milestones.py``,
``analytics_all_projects.py``, ``analytics_date_moves.py`` and
``analytics_client_update.py``), so the chat, the
app, the email and the download say one thing. This module only prints it.

⚠️ A title and a name are text that a person wrote, and the answer, the summary
and the details hold them. So the text for the model fences each whole string
with ``data``. The card draws the same strings as cells.

Fence: ``tests/unit/test_projects_report_milestones.py``.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from acb_common.paging import first_names

from skill_projects.client import data

SECTION = "milestones"
#: The sections of the plan, each with the title of its first table.
PLAN_SECTIONS = {SECTION: "Project status", "all_projects": "All projects",
                 "date_moves": "Look back", "client_update": "Client update"}

#: EM-13e. The heading of the lines that the client must not get.
FOR_YOU = "For you only, never for the client"


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _rows(part: dict[str, Any], key: str = "rows") -> list[dict[str, Any]]:
    return [r for r in part.get(key) or [] if isinstance(r, dict)]


def _plain(value: Any) -> str:
    return " ".join(str(value or "").split())


def _state(row: dict[str, Any]) -> str:
    # No state: the date column says "No date", so this one stays empty.
    return _plain(_dict(row.get("state")).get("word"))


def _client_parts(
    section: dict[str, Any],
) -> Iterable[tuple[str, list[str], list[list[str]], list[str]]]:
    """EM-13e. The update to a client. An empty part is not there."""
    for key, title in (("done", "Done"), ("next", "Coming next")):
        part = _dict(section.get(key))
        if _rows(part):
            yield (title, ["Milestone", "When"], [
                [_plain(r.get("title")), _plain(r.get("when"))] for r in _rows(part)],
                [_plain(x) for x in part.get("lines") or []])
    for key, title in (("note", "A note from us"), ("ask", "What we need from you")):
        said = [_plain(x) for x in str(section.get(key) or "").splitlines() if x.strip()]
        if said:
            yield (title, ["Text"], [[x] for x in said], [])
    hints = [_plain(x) for x in section.get("for_you") or []]
    if hints:
        # A hint holds the title of a milestone, so it is a fenced row.
        yield (FOR_YOU, ["Hint"], [[x] for x in hints], [])


def _parts(section: dict[str, Any]) -> Iterable[tuple[str, list[str], list[list[str]], list[str]]]:
    """``(heading, columns, cells, lines of the server)`` for each part. Only
    ``all_projects`` has a list of projects, and only ``date_moves`` has moves."""
    if "for_you" in section:
        yield from _client_parts(section)
        return
    if "projects" in section:
        yield ("Each project", ["Project", "State", "Where it stands", "Milestones"], [
            [_plain(r.get("name")), _state(r), _plain(r.get("answer")), _plain(r.get("progress"))]
            for r in _rows(section, "projects")], [_plain(x) for x in section.get("lines") or []])
        return
    if "moves" in section:
        moves = _dict(section["moves"])
        yield ("Each milestone", ["Milestone", "State now", "Date", "Change"], [
            [_plain(r.get("title")), _state(r), _plain(r.get("due_words")),
             _plain(r.get("change"))]
            for r in _rows(section, "milestones")], [_plain(x) for x in section.get("lines") or []])
        yield ("Each move", ["Milestone", "Move", "Detail", "Tasks"], [
            [_plain(r.get("title")), f"{_plain(r.get('text'))}, {_plain(r.get('span'))}",
             _plain(r.get("detail")), _plain(r.get("around"))]
            for r in _rows(moves)], [_plain(x) for x in moves.get("lines") or []])
        return
    holds, changed, effort = (
        _dict(section.get(k)) for k in ("holds_up", "changed", "effort"))
    yield ("The plan", ["Milestone", "State", "Date", "Progress"], [
        [_plain(r.get("title")), _state(r),
         _plain(r.get("due_words"))
         + (f", first {_plain(r['first_words'])}" if r.get("first_words") else ""),
         _plain(r.get("progress"))]
        for r in _rows(section, "milestones")], [_plain(x) for x in section.get("lines") or []])
    yield ("What holds it up", ["Task", "Milestone", "Who", "When"], [
        [_plain(r.get("title")), _plain(r.get("milestone_words")), _plain(r.get("owner")),
         _plain(r.get("note"))]
        for r in _rows(holds)], [_plain(x) for x in holds.get("lines") or []])
    yield ("What changed", ["Milestone", "Change", "Detail"], [
        [_plain(r.get("title")), _plain(r.get("text")),
         ". ".join(_plain(r[k]) for k in ("span", "detail") if r.get(k))]
        for r in _rows(changed)], [_plain(x) for x in changed.get("lines") or []])
    said = [effort["line"]] if effort.get("line") else []
    yield ("Where the effort went", ["Milestone", "Finished tasks"], [
        [_plain(r.get("title")), str(r.get("count") or 0)] for r in _rows(effort)],
        [_plain(x) for x in [*said, *(effort.get("lines") or [])]])


def _bare(section: dict[str, Any]) -> bool:
    """True when the server sent only its answer."""
    return "for_you" not in section and not (_rows(section, "milestones") or _rows(section, "projects")
                                             or section.get("hidden"))


def plan_lines(section: dict[str, Any], name: str = SECTION) -> list[str]:
    """The section for the model: the answer first, then each part. It prints
    each row. The gateway caps the parts and says what it left out."""
    out = [f"{name}:"]
    if section.get("answer") or "for_you" not in section:
        out.append(f"  answer: {data(section.get('answer'))}")
    if section.get("summary"):
        out.append(f"  summary: {data(section['summary'])}")
    if _bare(section):
        return out
    for heading, _, cells, lines in _parts(section):
        out.append(f"  {heading}:")
        out.extend("  - " + " · ".join(data(c) for c in row if c) for row in cells)
        # The server's own words and counts. They hold no name.
        out.extend(f"  {line}" for line in lines)
    return out


def table_lines(section: dict[str, Any]) -> list[str]:
    """The server's own lines of each part. In a table they are notes, and not
    rows, so a page of the rows never cuts or counts them."""
    return [line for _, _, _, lines in _parts(section) for line in lines]


def plan_tables(
    section: dict[str, Any], rows_max: int, name: str = SECTION,
) -> list[dict[str, Any]]:
    """The section as the tables of the card: the answer, then each part."""
    said = [_plain(section.get(k)) for k in ("answer", "summary") if section.get(k)]
    out = [{"title": PLAN_SECTIONS[name], "columns": ["Answer"],
            "rows": [{"cells": [line]} for line in said]}]
    if _bare(section):
        return out
    for heading, columns, cells, lines in _parts(section):
        blank = [""] * (len(columns) - 1)
        shown, rest = first_names(cells, rows_max)
        if rest:
            lines = [f"And {rest} more {'row' if rest == 1 else 'rows'}.", *lines]
        out.append({"title": heading, "columns": columns, "rows": [
            *({"cells": row} for row in shown),
            *({"cells": [line, *blank]} for line in lines),
        ]})
    return [t for t in out if t["rows"]]


__all__ = ["FOR_YOU", "PLAN_SECTIONS", "SECTION", "plan_lines", "plan_tables", "table_lines"]
