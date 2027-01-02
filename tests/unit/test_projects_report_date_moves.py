"""WS-39 EM-13d: the rules of the report section ``date_moves`` (task 7355).

Spec: ``project-docs/specs/projects_reports.md`` §6.12. The rules are pure
functions of ``analytics_date_moves.py``. The SQL is in
``test_projects_report_date_moves_r8.py``. ``reportEmailDateMoves.test.ts``
prints the same fixture as the email and the download do.

Run: ``uv run pytest tests/unit/test_projects_report_date_moves.py -v``
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("skill_projects", reason="skill-projects not installed")

from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.projects import analytics_date_moves as dm
from gateway.routes.projects import reports as rep
from skill_projects import views, writes
from skill_projects.client import data
from skill_projects.milestone_report import plan_lines, plan_tables
from skill_projects.reads import _report_section

TODAY = date(2026, 12, 17)
FIRST, LAST = date(2026, 12, 1), date(2026, 12, 20)
ORG = str(uuid.uuid4())
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "report_date_moves.json"


def _c(day: str, old: str | None, new: str | None, by: str = "a@x.test", hour: int = 9) -> Any:
    at = datetime.fromisoformat(f"{day}T{hour:02}:00:00+00:00")
    return SimpleNamespace(created_at=at, created_by=by, meta={"changes": [
        {"field": "title", "old": "x", "new": "y"}, {"field": "due_at", "old": old, "new": new}]})


def _track(*rows: Any, due: str | None = None) -> dm.Track:
    return dm.track_of(list(rows), date.fromisoformat(due) if due else None, "UTC", FIRST, LAST)


def _d(text: str) -> date:
    return date.fromisoformat(text)


def test_a_date_with_no_change_stands_still() -> None:
    track = _track(due="2026-12-20")
    assert (track.start, track.steps, track.end, track.days) == (
        _d("2026-12-20"), [], _d("2026-12-20"), 0)


def test_the_period_has_its_own_start_and_end() -> None:
    """A change before the period gives the start, and one after it is not there."""
    track = _track(
        _c("2026-11-02", "2026-12-01", "2026-12-10"),
        _c("2026-12-05", "2026-12-10", "2026-12-15"),
        _c("2026-12-22", "2026-12-15", "2027-03-01"), due="2027-03-01")
    assert (track.start, track.end, track.days) == (_d("2026-12-10"), _d("2026-12-15"), 5)
    assert [s.on for s in track.moves] == [_d("2026-12-05")]
    only_later = _track(_c("2026-12-22", "2026-12-15", "2027-03-01"), due="2027-03-01")
    assert (only_later.start, only_later.steps, only_later.end) == (
        _d("2026-12-15"), [], _d("2026-12-15"))


def test_the_changes_of_one_day_are_one_step() -> None:
    track = _track(
        _c("2026-12-05", "2026-12-10", "2026-12-12", hour=8),
        _c("2026-12-05", "2026-12-12", "2026-12-20", by="b@x.test", hour=10),
        _c("2026-12-08", "2026-12-20", "2026-12-25", hour=8),
        _c("2026-12-08", "2026-12-25", "2026-12-20", hour=9), due="2026-12-20")
    (step,) = track.steps
    assert (step.old, step.new, step.by) == (
        _d("2026-12-10"), _d("2026-12-20"), {"a@x.test", "b@x.test"})
    assert track.days == 10


def test_a_first_date_is_no_move_and_a_gap_keeps_the_old_day() -> None:
    first = _track(_c("2026-12-05", None, "2026-12-20"), due="2026-12-20")
    assert (first.start, first.end, first.moves) == (None, _d("2026-12-20"), [])
    gap = _track(_c("2026-12-05", "2026-12-20", None), _c("2026-12-09", None, "2026-12-24"),
                 due="2026-12-24")
    assert [s.new for s in gap.steps] == [None, _d("2026-12-24")]
    assert [(s.held, s.new) for s in gap.moves] == [(_d("2026-12-20"), _d("2026-12-24"))]
    gone = _track(_c("2026-12-05", "2026-12-20", None))
    assert (gone.start, gone.end, gone.moves) == (_d("2026-12-20"), None, [])
    assert [dm._change(t) for t in (first, gap, gone, _track())] == [
        "Got its first date", "Moved 4 days later", "The date was removed", "Did not move"]
    # It had the same date before the period, so this one is not its first date.
    again = _track(_c("2026-11-20", "2027-01-01", None), _c("2026-12-05", None, "2027-01-01"),
                   due="2027-01-01")
    assert (again.start, again.moves, dm._change(again)) == (None, [], "The date was set again")
    lost = _track(_c("2026-12-05", "2026-12-20", "2026-12-22"), _c("2026-12-09", "2026-12-22", None))
    assert dm._change(lost) == "Moved 2 days later, and then the date was removed"
    short = _track(_c("2026-12-05", None, "2026-12-22"), _c("2026-12-09", "2026-12-22", None))
    assert dm._change(short) == "The date was removed"


def test_a_date_that_one_day_took_back_was_never_the_plan() -> None:
    """A typing error that the same day cleared gives no size to the next move."""
    typed = _track(
        _c("2026-12-05", "2027-01-01", "2027-03-09", hour=8),
        _c("2026-12-05", "2027-03-09", None, hour=9),
        _c("2026-12-08", None, "2027-01-01"), due="2027-01-01")
    assert [s.new for s in typed.steps] == [None, _d("2027-01-01")]
    assert (typed.moves, typed.days) == ([], 0)
    first = _track(
        _c("2026-12-05", None, "2026-12-20", hour=8), _c("2026-12-05", "2026-12-20", None, hour=9),
        _c("2026-12-08", None, "2027-01-20"), due="2027-01-20")
    assert (len(first.steps), first.moves) == (1, [])


def test_the_days_are_the_ones_of_the_project() -> None:
    """20:00 UTC on the last Sunday is Monday in Kolkata, so it is not in the week."""
    row = _c("2026-12-20", "2026-12-25", "2026-12-28", hour=20)
    there = dm.track_of([row], _d("2026-12-28"), "Asia/Kolkata", FIRST, LAST)
    assert (there.steps, there.end) == ([], _d("2026-12-25"))
    assert [s.on for s in _track(row, due="2026-12-28").moves] == [LAST]


def _f(title: str | None, days: int, moved: bool = True) -> dm.Fact:
    return dm.Fact(title, moved, days, _d("2026-12-20"))


@pytest.mark.parametrize(("facts", "said"), [
    ([_f("Design", 0, False)], "No milestone date moved in this period."),
    ([_f("Design", 1)], "“Design” moved 1 day later."),
    ([_f("Design", 4), _f("Fit out", -9), _f("B", 0, False)],
     "“Fit out” moved 9 days earlier, and 1 more milestone moved."),
    ([_f("Design", 4), _f(None, 90), _f(None, 2)],
     "“Design” moved 4 days later, and 2 more milestones moved."),
    ([_f("Design", 0)], "“Design” moved and came back to 20 Dec."),
    ([_f(None, 30)], "A milestone that you cannot see moved."),
    ([_f(None, 30), _f(None, 3)], "2 milestones that you cannot see moved."),
])
def test_each_rule_of_the_answer(facts: list[dm.Fact], said: str) -> None:
    assert dm.answer_of(facts, TODAY) == said


def test_an_unread_date_never_reads_as_no_move() -> None:
    assert dm.answer_of([_f("A", 0, False)], TODAY, cut=True) == (
        "The report cannot show the moves of each milestone date.")


def test_the_line_under_the_answer() -> None:
    assert dm.summary_of([_f("A", 1)], 0) == "The report covers 1 milestone."
    assert dm.summary_of([_f("A", 0, False), _f("B", 0, False)], 0) == (
        "The report covers 2 milestones.")
    assert dm.summary_of([_f("A", 1), _f(None, 0, False)], 1) == (
        "1 of 2 milestones moved in this period."
        " The count includes 1 milestone that you cannot see.")


@pytest.mark.parametrize(("added", "finished", "said"), [
    (0, 0, ""),
    (1, 0, "In the 7 days before: 1 task added."),
    (0, 2, "In the 7 days before: 2 tasks finished."),
    (3, 1, "In the 7 days before: 3 tasks added, 1 finished."),
])
def test_the_facts_beside_a_move(added: int, finished: int, said: str) -> None:
    assert dm.around_words(added, finished) == said


def _fixture() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_no_word_gives_a_cause() -> None:
    said = FIXTURE.read_text(encoding="utf-8").lower()
    for word in ("because", "caused", "due to", "reason"):
        assert word not in said


# ── The flag, the template and the config ───────────────────────────────────


def _card(monkeypatch: Any, orgs: str) -> dict[str, Any]:
    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", orgs)
    found = asyncio.run(rep.list_report_templates(
        user=SimpleNamespace(organization_id=ORG)))["templates"]
    return next(t for t in found if t["key"] == "retrospective")


def test_the_template_is_live_only_with_the_flag(monkeypatch) -> None:
    on, off = _card(monkeypatch, ORG), _card(monkeypatch, "")
    assert on["available"] and on["sections"] == ["date_moves"]
    assert (on["name"], on["weeks"], on["scope_kinds"]) == ("Look back", 12, ["project"])
    assert not off["available"] and off["waits_for"] and "sections" not in off


def test_the_section_is_never_a_default_and_takes_no_person() -> None:
    assert "date_moves" not in rep.DEFAULT_SECTIONS
    with pytest.raises(HTTPException) as refused:
        rep.normalise_report_config({
            "sections": ["date_moves"],
            "subject": {"kind": "person", "email": "a@example.test"}})
    assert refused.value.status_code == 422


def test_the_flag_off_refuses_a_new_report(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", "")
    with pytest.raises(HTTPException) as refused:
        rep.normalise_report_config({"sections": ["date_moves"]}, rep.known_sections(ORG))
    assert refused.value.status_code == 422


# ── The chat ────────────────────────────────────────────────────────────────


def test_the_chat_refuses_the_section_with_the_flag_off(monkeypatch) -> None:
    monkeypatch.setattr(writes, "plan_view_on", lambda: False)
    said = asyncio.run(writes.report_save("Back", sections="date_moves"))
    assert said.startswith("sections are from finished,")


def test_the_chat_prints_the_answer_and_each_move() -> None:
    section = _fixture()["sections"]["date_moves"]
    lines = _report_section("date_moves", section)
    assert lines[:2] == ["date_moves:", f"  answer: {data(section['answer'])}"]
    text = "\n".join(lines)
    for row in section["milestones"]:
        # A title is text that a person wrote, so each is fenced.
        assert data(row["title"]) in text and data(row["change"]) in text
    for move in section["moves"]["rows"]:
        assert data(f"{move['text']}, {move['span']}") in text
        assert data(move["detail"]) in text
    assert plan_lines(dm._empty(dm.NO_MILESTONE_LINE), "date_moves") == [
        "date_moves:", f"  answer: {data(dm.NO_MILESTONE_LINE)}"]


def test_the_card_and_the_kept_report_say_the_answer() -> None:
    payload = _fixture()
    section = payload["sections"]["date_moves"]
    first, each, moves = plan_tables(section, 2, "date_moves")
    assert (first["title"], first["rows"][0]["cells"]) == ("Look back", [section["answer"]])
    assert each["rows"][0]["cells"] == ["Opening", "At risk", "15 Feb 2027", "Moved 31 days later"]
    assert moves["rows"][-1]["cells"][0] == "And 3 more rows."
    spec = views._report_spec(payload)
    assert section["answer"] in json.dumps(spec, ensure_ascii=False)
    assert [s["heading"] for s in spec["sections"]] == ["Look back", "Each milestone", "Each move"]
