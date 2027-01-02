"""WS-39 EM-13a: the rules of the report section ``milestones`` (task 7352).

Spec: ``project-docs/specs/projects_reports.md`` §6.9. The rules are pure
functions of ``analytics_milestones.py``, so each one has a test here. The SQL
is in ``test_projects_report_milestones_r8.py``.

``tests/fixtures/report_milestones.json`` is one reply of the render route.
This file prints it as the chat does, and
``src/lib/reportEmailMilestones.test.ts`` prints it as the email and the
download do. Both assert the same answer.

Run: ``uv run pytest tests/unit/test_projects_report_milestones.py -v``
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("skill_projects", reason="skill-projects not installed")

from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.projects import analytics_milestones as am
from gateway.routes.projects import reports as rep
from skill_projects import views, writes
from skill_projects.client import data
from skill_projects.milestone_report import plan_lines, plan_tables
from skill_projects.reads import _report_section

TODAY = date(2026, 12, 17)
M = am.Mark
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "report_milestones.json"
ORG = str(uuid.uuid4())
OLD_SECTIONS = ("finished, throughput, outlook, load, capacity, pulse, stuck, waiting,"
                " agent_runs, quality, hygiene, conflicts, rebalance")


def _d(month: int, day: int, year: int = 2026) -> date:
    return date(year, month, day)


# ── The answer ──────────────────────────────────────────────────────────────

LATE = M("Design", "late", _d(12, 5))
RISK = M("Fit out", "at_risk", _d(12, 28))
TRACK = M("Opening", "on_track", _d(12, 30))
MET = M("Lease", "met", _d(12, 1))
HID = {code: M(None, code, None, False)
       for code in ("late", "at_risk", "ready_to_check", "on_track", "met")}


@pytest.mark.parametrize(("marks", "said"), [
    # 1. Late. The one that is the most days late has the name.
    ([LATE], "“Design” is 12 days late."),
    ([M("Design", "late", _d(12, 16))], "“Design” is 1 day late."),
    ([M("B", "late", _d(12, 10)), LATE],
     "“Design” is 12 days late, and 1 more milestone is late."),
    ([LATE, HID["late"], M("B", "late", _d(12, 10))],
     "“Design” is 12 days late, and 2 more milestones are late."),
    # 2. At risk, after the late ones.
    ([RISK, LATE, TRACK, MET], "“Design” is 12 days late. “Fit out” is at risk."),
    ([M("Z", "at_risk", _d(12, 29)), RISK],
     "“Fit out” is at risk, and 1 more milestone is at risk."),
    # A milestone that the reader cannot see counts, with no name.
    ([HID["late"]], "A milestone that you cannot see is late."),
    ([HID["late"], HID["late"], RISK],
     "2 milestones that you cannot see are late. “Fit out” is at risk."),
    # 3. Neither. What to check, then the next one.
    ([TRACK, MET], "The next milestone, “Opening”, is on track for 30 Dec."),
    ([M("Later", "on_track", _d(2, 5, 2027)), TRACK],
     "The next milestone, “Opening”, is on track for 30 Dec."),
    ([M("Later", "on_track", _d(2, 5, 2027))],
     "The next milestone, “Later”, is on track for 5 Feb 2027."),
    ([M("Fit out", "ready_to_check", _d(12, 1)), TRACK],
     "“Fit out” is ready to check. The next milestone, “Opening”, is on track for 30 Dec."),
    ([HID["on_track"], TRACK],
     "The next milestone that you can see, “Opening”, is on track for 30 Dec."),
    ([HID["on_track"]], "A milestone that you cannot see is on track."),
    # 4. Nothing is open.
    ([MET], "“Lease” is met."),
    ([MET, HID["met"]], "All 2 milestones are met."),
    ([HID["met"]], "The milestone is met."),
    # 5. No date, or no task.
    ([MET, M("A", None, None)], "No open milestone has a date yet."),
    ([M("A", "no_tasks", _d(12, 1))], "No open milestone has a task yet."),
    ([M("A", "no_tasks", None), M("B", None, None)],
     "Each open milestone needs a date or a task."),
    # A title keeps to one line, and an empty one still reads as a name.
    ([M("  Two\nlines ", "at_risk", _d(12, 28))], "“Two lines” is at risk."),
    ([M("", "at_risk", _d(12, 28))], "“Untitled” is at risk."),
])
def test_each_rule_of_the_answer(marks: list[Any], said: str) -> None:
    assert am.answer_of(marks, TODAY) == said


@pytest.mark.parametrize(("marks", "move", "said"), [
    ([LATE, RISK], None, "No milestone is met yet."),
    ([MET, LATE, RISK], None, "1 of 3 milestones is met."),
    ([MET, MET, LATE], None, "2 of 3 milestones are met."),
    ([MET], None, "1 of 1 milestone is met."),
    ([MET, TRACK], (_d(12, 23), _d(12, 30)),
     "1 of 2 milestones is met. The last one, “Opening”, moved from 23 to 30 December."),
    ([MET, TRACK], (_d(11, 28), _d(12, 30)),
     "1 of 2 milestones is met. The last one, “Opening”, moved from 28 November to 30 December."),
    ([MET, TRACK, HID["late"]], (_d(12, 23), _d(12, 30)),
     "1 of 3 milestones is met. The last one that you can see, “Opening”, moved from 23 to 30"
     " December. The count includes 1 milestone that you cannot see."),
    # One dated milestone is not "the last one".
    ([TRACK], (_d(12, 23), _d(12, 30)), "No milestone is met yet."),
])
def test_the_line_under_the_answer(marks: list[Any], move: Any, said: str) -> None:
    assert am.summary_of(marks, TODAY, move) == said


# ── The moves of a date ─────────────────────────────────────────────────────


def _change(old: str | None, new: str | None, day: int = 16, by: str = "asha@x.test",
            recent: bool = True) -> SimpleNamespace:
    return SimpleNamespace(
        meta={"changes": [{"field": "title", "old": "a", "new": "b"},
                          {"field": "due_at", "old": old, "new": new}]},
        created_at=datetime(2026, 12, day, 12, tzinfo=UTC), created_by=by, in_period=recent)


def test_a_first_date_and_a_new_time_are_not_moves() -> None:
    rows = [_change(None, "2027-01-05T12:00:00+00:00"),
            _change("2027-01-05T12:00:00+00:00", "2027-01-05T15:00:00+00:00")]
    assert am.moves_of(rows, "UTC") == (_d(1, 5, 2027), [], [])


def test_the_day_of_a_move_is_the_day_of_the_project() -> None:
    # 20:00 UTC is the next day in India, so this is a new time and no move.
    rows = [_change("2027-01-05T20:00:00+00:00", "2027-01-06T06:30:00+00:00")]
    assert am.moves_of(rows, "Asia/Kolkata") == (_d(1, 6, 2027), [], [])
    assert len(am.moves_of(rows, "UTC")[1]) == 1


def test_a_date_that_was_taken_off_and_set_again_moved() -> None:
    rows = [_change("2027-01-05", None), _change(None, "2027-01-09")]
    first, every, _ = am.moves_of(rows, "UTC")
    assert (first, [(m.old, m.new) for m in every]) == (
        _d(1, 5, 2027), [(_d(1, 5, 2027), _d(1, 9, 2027))])


def test_an_old_move_is_not_a_move_of_the_period() -> None:
    first, every, recent = am.moves_of(
        [_change("2027-01-05", "2027-01-08", recent=False), _change("2027-01-08", "2027-01-15")],
        "UTC")
    assert (first, len(every), [(m.old, m.new) for m in recent]) == (
        _d(1, 5, 2027), 2, [(_d(1, 8, 2027), _d(1, 15, 2027))])


@pytest.mark.parametrize("bad", ["soon", "2027-13-40", 7, ["x"], {}])
def test_a_value_that_is_no_date_is_no_move(bad: Any) -> None:
    assert am.moves_of([_change(bad, "2027-01-08")], "UTC")[1] == []


def test_the_words_of_a_move() -> None:
    names = {"asha@x.test": "Asha Rao"}

    def said(*moves: tuple[int, int, int], by: str = "asha@x.test") -> tuple[str, str, str]:
        return am.move_words(
            [am.Move(_d(12, on), by, _d(1, old, 2027), _d(1, new, 2027))
             for on, old, new in moves], names, TODAY)

    assert said((16, 5, 15)) == (
        "moved 10 days later", "16 Dec, by Asha Rao", "5 to 15 Jan 2027")
    assert said((16, 5, 15), by="gone@x.test")[1] == "16 Dec"
    assert said((14, 15, 16), (16, 16, 14)) == (
        "moved 1 day earlier", "In 2 steps, on 14 and 16 Dec, by Asha Rao", "15 to 14 Jan 2027")
    assert said((16, 5, 6), (16, 6, 8))[1] == "In 2 steps on 16 Dec, by Asha Rao"
    assert said(*[(d, d, d + 1) for d in range(10, 15)])[1] == (
        "In 5 steps, the last on 14 Dec, by Asha Rao")
    assert am._days_words([_d(11, 28), _d(12, 6)], TODAY) == "28 Nov and 6 Dec"


# ── The flag and the fallback ───────────────────────────────────────────────


def _stand(asked: list[str], template: str | None, found: list[Any], on: bool) -> list[str]:
    return am.stand_in(asked, template, found, ["finished", "outlook", "stuck", "conflicts"],
                       rep.SECTIONS, on)


def test_a_project_with_no_milestone_keeps_the_status_report_of_before() -> None:
    classic = ["finished", "outlook", "stuck", "conflicts"]
    assert _stand(["milestones"], "project_status", [], True) == classic
    assert _stand(["milestones"], "project_status", ["m"], True) == ["milestones"]
    assert _stand(["milestones"], "project_status", ["m"], False) == classic
    assert _stand(["milestones", "load"], "project_status", [], True) == [
        "finished", "outlook", "load", "stuck", "conflicts"]
    # Another report says that there is no milestone. Off, the part is gone.
    assert _stand(["milestones", "load"], None, [], True) == ["milestones", "load"]
    assert _stand(["milestones", "load"], None, [], False) == ["load"]
    assert _stand(["load"], "project_status", [], True) == ["load"]
    # Off, a report that asks for this part alone does not open empty.
    assert _stand(["milestones"], None, [], False) == classic


def test_the_template_asks_for_the_plan_only_with_the_flag(monkeypatch) -> None:
    def of(org: str | None) -> dict[str, Any]:
        got = asyncio.run(rep.list_report_templates(user=SimpleNamespace(organization_id=org)))
        return {t["key"]: t for t in got["templates"]}

    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", "")
    off = of(ORG)
    # EM-13b, EM-13d, EM-13e. Off, these three wait. Their own tests read the cards.
    waits = ("portfolio_health", "retrospective", "stakeholder_update")
    assert {k: v for k, v in off.items() if k not in waits} == {
        k: v for k, v in rep.TEMPLATES.items() if k not in waits}
    for key in waits:
        off.pop(key)
    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", ORG)
    on = of(ORG)
    assert on.pop("project_status") == {**off.pop("project_status"), "sections": ["milestones"]}
    for key in waits:
        assert on.pop(key) == rep.TEMPLATES[key]
    assert on == off
    assert of(str(uuid.uuid4()))["project_status"]["sections"] == [
        "finished", "outlook", "stuck", "conflicts"]
    assert rep.TEMPLATES["project_status"]["sections"] == [
        "finished", "outlook", "stuck", "conflicts"]


def test_the_section_is_an_unknown_word_with_the_flag_off(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", "")
    known = rep.known_sections(ORG)
    with pytest.raises(HTTPException) as refused:
        rep.normalise_report_config({"sections": ["milestones"]}, known)
    assert refused.value.status_code == 422
    assert refused.value.detail == (
        f"Unknown report section(s): milestones. Known sections: {OLD_SECTIONS}.")
    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", ORG)
    assert rep.known_sections(ORG) == rep.SECTIONS
    # A stored row still opens after the flag went off.
    assert rep.normalise_report_config({"sections": ["milestones"]})["sections"] == ["milestones"]


def test_the_chat_refuses_the_section_with_the_flag_off(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", "")
    said = asyncio.run(writes.report_save(name="x", sections="milestones"))
    assert said == f"sections are from {OLD_SECTIONS}, not milestones."


def test_the_section_is_never_a_default() -> None:
    assert "milestones" not in rep.DEFAULT_SECTIONS
    # EM-13b puts `all_projects` before it.
    assert rep.SECTIONS[:2] == ("all_projects", "milestones")


# ── The chat twin ───────────────────────────────────────────────────────────


def _body() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_the_chat_prints_the_answer_of_the_server() -> None:
    section = _body()["sections"]["milestones"]
    lines = _report_section("milestones", section)
    assert lines[:3] == ["milestones:", f"  answer: {data(section['answer'])}",
                         f"  summary: {data(section['summary'])}"]
    said = "\n".join(lines)
    for heading in ("The plan", "What holds it up", "What changed", "Where the effort went"):
        assert f"  {heading}:" in said
    # A title is text that a person wrote, so it never stands outside a fence.
    assert "  - «Carpentry <complete>» · «At risk» · «15 Jan 2027, first 5 Jan 2027»" in said
    assert "«Approve the floor plan» · «Design signed off» · «Asha Rao» · «12 days late»" in said
    # "No date" stands one time, in the date column.
    assert "  - «Staff hired» · «No date» · «0 of 2 tasks done»" in said
    plan = next(t for t in plan_tables(section, 50) if t["title"] == "The plan")
    assert plan["rows"][3]["cells"] == ["Staff hired", "", "No date", "0 of 2 tasks done"]
    assert "  1 milestone is not shown, because you cannot see it." in said


async def test_the_card_and_the_kept_report_say_the_answer(monkeypatch) -> None:
    drawn: list[dict[str, Any]] = []

    async def emit(spec: dict[str, Any]) -> dict[str, Any]:
        drawn.append(spec)
        return {}

    monkeypatch.setattr(views, "_emit", emit)
    body = _body()
    section = body["sections"]["milestones"]
    text = await views._draw_report(body, None)
    assert data(section["answer"]) in text
    tables = drawn[0]["props"]["data"]["tables"]
    assert [t["title"] for t in tables] == [
        "Project status", "The plan", "What holds it up", "What changed", "Where the effort went"]
    assert tables[0]["rows"] == [{"cells": [section["answer"]]}, {"cells": [section["summary"]]}]
    assert all(len(r["cells"]) == len(t["columns"]) for t in tables for r in t["rows"])
    kept = views._report_spec(body)["sections"]
    assert kept[0]["visual"]["rows"] == [[section["answer"]], [section["summary"]]]
    # Text that a person wrote stays in a cell of the kept report.
    assert not any("Carpentry" in (s.get("text") or "") for s in kept)


def test_the_text_holds_each_row_and_the_card_says_what_it_cuts() -> None:
    section = _body()["sections"]["milestones"]
    row = section["milestones"][0]
    plan = {**section, "milestones": [{**row, "title": f"Step {i}"} for i in range(60)]}
    text = "\n".join(plan_lines(plan))
    assert all(f"Step {i}" in text for i in range(60))
    table = next(t for t in plan_tables(plan, 50) if t["title"] == "The plan")
    assert table["rows"][49]["cells"][0] == "Step 49"
    assert table["rows"][50]["cells"] == ["And 10 more rows.", "", "", ""]


def test_the_kept_report_keeps_the_lines_of_the_server_beside_twenty_rows() -> None:
    """A line of the server is no row, so the page of 20 neither cuts it nor
    counts it. Each row that the server sent is there."""
    body = _body()
    holds = body["sections"]["milestones"]["holds_up"]
    holds["rows"] = [{**holds["rows"][0], "title": f"Task {i}"} for i in range(20)]
    holds["lines"] = ["And 1 task more.", "1 open task that you cannot see also holds it up."]
    part = next(s for s in views._report_spec(body)["sections"]
                if s["heading"] == "What holds it up")
    assert [r[0] for r in part["visual"]["rows"]] == [f"Task {i}" for i in range(20)]
    assert part["text"] == "And 1 task more. 1 open task that you cannot see also holds it up."
    # With more rows than a page, the count is of tasks only, and the lines stay.
    holds["rows"] = [{**holds["rows"][0], "title": f"Task {i}"} for i in range(21)]
    part = next(s for s in views._report_spec(body)["sections"]
                if s["heading"] == "What holds it up")
    assert [r[0] for r in part["visual"]["rows"]] == [f"Task {i}" for i in range(20)]
    assert "20 of 21 rows" in part["text"]
    for line in holds["lines"]:
        assert line in part["text"]


def test_the_chat_says_one_line_for_a_project_with_no_milestone() -> None:
    lines = _report_section("milestones", am._empty(am.NO_MILESTONE_LINE))
    assert lines == ["milestones:", f"  answer: {data(am.NO_MILESTONE_LINE)}"]
