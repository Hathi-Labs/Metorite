"""WS-39 EM-13b: the rules of the report section ``all_projects`` (task 7353).

Spec: ``project-docs/specs/projects_reports.md`` §6.10. The rules are pure
functions of ``analytics_all_projects.py``. The SQL is in
``test_projects_report_all_projects_r8.py``. ``reportEmailAllProjects.test.ts``
prints the same fixture as the email and the download do.

Run: ``uv run pytest tests/unit/test_projects_report_all_projects.py -v``
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("skill_projects", reason="skill-projects not installed")

from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.projects import analytics_all_projects as ap
from gateway.routes.projects import reports as rep
from gateway.routes.projects.analytics_milestones import Mark, answer_of
from skill_projects import views, writes
from skill_projects.client import data
from skill_projects.milestone_report import plan_lines, plan_tables
from skill_projects.reads import _report_section

TODAY = date(2026, 12, 17)
ORG = str(uuid.uuid4())
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "report_all_projects.json"


def _lane(name: str, *marks: Mark) -> ap.Lane:
    return ap.Lane(name.lower(), name, list(marks), TODAY)


def _m(code: str | None, day: date | None = None, title: str = "M", seen: bool = True) -> Mark:
    return Mark(title if seen else None, code, day if seen else None, seen)


LATE = _lane("Shop", _m("late", date(2026, 12, 5)), _m("at_risk", date(2026, 12, 18)))
LATER = _lane("Yard", _m("late", date(2026, 12, 16)), _m("met"))
RISK = _lane("Web", _m("at_risk", date(2027, 2, 1)))
RISK_SOON = _lane("App", _m("at_risk", date(2026, 12, 20)))
TRACK = _lane("Hiring", _m("on_track", date(2027, 1, 20), "Two engineers"))
READY = _lane("Audit", _m("ready_to_check"))
MET = _lane("Move", _m("met", date(2026, 11, 1)))
BARE = _lane("Ideas", _m("no_tasks"))
UNDATED = _lane("Plans", _m(None))
HIDDEN = _lane("Deal", _m("late", seen=False))


def test_the_worst_project_comes_first() -> None:
    mixed = [MET, UNDATED, TRACK, RISK, LATER, BARE, HIDDEN, READY, RISK_SOON, LATE]
    assert [x.name for x in ap.worst_first(mixed)] == [
        # The most days late, then one that the reader cannot date.
        "Shop", "Yard", "Deal", "App", "Web", "Audit", "Hiring", "Ideas", "Plans", "Move"]


@pytest.mark.parametrize(("lanes", "said"), [
    ([LATE], "“Shop” has a milestone that is 12 days late."),
    ([LATER], "“Yard” has a milestone that is 1 day late."),
    ([LATE, LATER],
     "“Shop” has a milestone that is 12 days late, and 1 more project has a late one."),
    ([LATE, LATER, HIDDEN, RISK_SOON, RISK],
     "“Shop” has a milestone that is 12 days late, and 2 more projects have a late one."
     " “App” has a milestone at risk, and 1 more project has one at risk."),
    # The day of a hidden milestone is not in the words.
    ([HIDDEN], "“Deal” has a late milestone."),
    ([READY, TRACK],
     "No milestone is late or at risk. “Audit” has a milestone that is ready to check."
     " The next milestone, “Two engineers” in “Hiring”, is on track for 20 Jan 2027."),
    ([TRACK, _lane("Dark", _m("on_track", seen=False))],
     "No milestone is late or at risk. The next milestone that you can see,"
     " “Two engineers” in “Hiring”, is on track for 20 Jan 2027."),
    ([_lane("Dark", _m("on_track", seen=False))],
     "No milestone is late or at risk. A milestone that you cannot see is on track."),
    ([MET, _lane("B", _m("met"), _m("met"))], "All 3 milestones are met."),
    ([BARE], "No open milestone has a task yet."),
    ([UNDATED], "No open milestone has a date yet."),
])
def test_each_rule_of_the_answer(lanes: list[ap.Lane], said: str) -> None:
    assert ap.answer_for(ap.worst_first(lanes)) == said


@pytest.mark.parametrize(("lanes", "bare", "said"), [
    ([LATE, LATER], 0, "2 projects have milestones, and 1 of 4 milestones is met."),
    ([MET], 1, "1 project has milestones, and 1 of 1 milestone is met."
               " 1 project has no milestone yet."),
    ([HIDDEN, TRACK], 3, "2 projects have milestones, and 0 of 2 milestones are met."
                         " The count includes 1 milestone that you cannot see."
                         " 3 projects have no milestone yet."),
])
def test_the_line_under_the_answer(lanes: list[ap.Lane], bare: int, said: str) -> None:
    assert ap.summary_for(lanes, bare) == said


def test_a_lane_says_the_answer_of_its_status_report() -> None:
    rows = [SimpleNamespace(id=uuid.uuid4()) for _ in LATE.marks]
    row = ap._lane_row(LATE, rows)
    assert row["answer"] == answer_of(LATE.marks, TODAY)
    assert row["state"] == {"code": "late", "word": "Late"}
    assert [m["due_on"] for m in row["milestones"]] == ["2026-12-05", "2026-12-18"]


def test_a_hidden_milestone_is_only_a_count_in_its_lane() -> None:
    row = ap._lane_row(HIDDEN, [SimpleNamespace(id="secret-id")])
    assert row["milestones"] == []
    assert row["progress"] == "0 of 1 milestone met, with 1 that you cannot see"
    assert "secret-id" not in json.dumps(row)


def test_each_state_of_a_milestone_has_a_place_in_the_order() -> None:
    from gateway.routes.projects import rollup

    assert set(ap.ORDER) == {*rollup.STATE_WORDS, None}


# ── The flag, the template and the config ───────────────────────────────────


def _card(monkeypatch: Any, orgs: str) -> dict[str, Any]:
    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", orgs)
    found = asyncio.run(rep.list_report_templates(
        user=SimpleNamespace(organization_id=ORG)))["templates"]
    return next(t for t in found if t["key"] == "portfolio_health")


def test_the_template_is_live_only_with_the_flag(monkeypatch) -> None:
    on, off = _card(monkeypatch, ORG), _card(monkeypatch, "")
    assert on["available"] and on["sections"] == ["all_projects"]
    assert not off["available"] and off["waits_for"] and "sections" not in off


def test_a_saved_report_still_opens_after_the_flag_goes_off(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", "")
    config = {"sections": ["all_projects"], "template": "portfolio_health"}
    assert rep.normalise_report_config(config)["sections"] == ["all_projects"]
    with pytest.raises(HTTPException) as refused:
        rep.normalise_report_config(config, rep.known_sections(ORG))
    assert refused.value.status_code == 422


def test_the_section_is_never_a_default_and_takes_no_person() -> None:
    assert "all_projects" not in rep.DEFAULT_SECTIONS
    with pytest.raises(HTTPException) as refused:
        rep.normalise_report_config({
            "sections": ["all_projects"],
            "subject": {"kind": "person", "email": "a@example.test"}})
    assert refused.value.status_code == 422


# ── The chat ────────────────────────────────────────────────────────────────


def _fixture() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_the_chat_refuses_the_section_with_the_flag_off(monkeypatch) -> None:
    monkeypatch.setattr(writes, "plan_view_on", lambda: False)
    said = asyncio.run(writes.report_save("All", sections="all_projects"))
    assert said.startswith("sections are from finished,")


def test_the_chat_prints_the_answer_and_each_project() -> None:
    section = _fixture()["sections"]["all_projects"]
    lines = _report_section("all_projects", section)
    assert lines[:2] == ["all_projects:", f"  answer: {data(section['answer'])}"]
    text = "\n".join(lines)
    for project in section["projects"]:
        # A name and a title are text that a person wrote, so each is fenced.
        assert data(project["name"]) in text and data(project["answer"]) in text
    empty = {"total": 0, "answer": ap.NONE_LINE, "summary": "", "projects": [], "lines": []}
    assert plan_lines(empty, "all_projects") == [
        "all_projects:", f"  answer: {data(ap.NONE_LINE)}"]


def test_too_many_milestones_shows_no_count() -> None:
    body = _fixture()
    body["sections"]["all_projects"] = {**ap._empty(ap.TOO_MANY_LINE, None)}
    spec = json.dumps(views._report_spec(body), ensure_ascii=False)
    assert ap.TOO_MANY_LINE in spec
    assert "Projects with milestones" not in spec


def test_the_card_and_the_kept_report_say_the_answer() -> None:
    payload = _fixture()
    section = payload["sections"]["all_projects"]
    first, lanes = plan_tables(section, 2, "all_projects")
    assert first["title"] == "All projects"
    assert first["rows"][0]["cells"] == [section["answer"]]
    assert lanes["columns"] == ["Project", "State", "Where it stands", "Milestones"]
    assert lanes["rows"][0]["cells"][0] == "Shop fit-out"
    assert lanes["rows"][-1]["cells"][0] == "And 2 more rows."
    spec = views._report_spec(payload)
    assert section["answer"] in json.dumps(spec, ensure_ascii=False)
    assert [s["heading"] for s in spec["sections"]] == ["All projects", "Each project"]
