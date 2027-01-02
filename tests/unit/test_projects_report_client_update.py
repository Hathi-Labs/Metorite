"""WS-39 EM-13e: the pure rules of the report section ``client_update`` (task 7356).

Spec: ``project-docs/specs/projects_reports.md`` §6.13. The real database is in
``test_projects_report_client_update_r8.py``, and the app, the copy and the files
print ``tests/fixtures/report_client_update.json`` in ``clientUpdate.test.ts``.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.projects", reason="gateway not installed")
pytest.importorskip("skill_projects", reason="skill-projects not installed")

from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.projects import analytics_client_update as cu
from gateway.routes.projects import reports as rep
from skill_projects import views, writes
from skill_projects.client import data
from skill_projects.milestone_report import FOR_YOU, plan_tables
from skill_projects.reads import _report_section

ORG = "00000000-0000-0000-0000-000000000001"
TODAY = date(2026, 12, 20)
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "report_client_update.json"


def _done(title: str, day: int | None = 9, *, now: bool = True) -> cu.Item:
    return cu.Item(title, None, True, now, date(2026, 12, day) if day else None)


def _open(title: str, due: date | None) -> cu.Item:
    return cu.Item(title, due)


LATE = _open("Permit", date(2026, 12, 14))
NEXT = _open("Opening", date(2027, 2, 15))


@pytest.mark.parametrize(("items", "said"), [
    ([], ""),
    ([_open("Idea", None)], ""),
    ([_done("Design")], "“Design” is done."),
    ([_done("A"), _done("B", 3, now=False)], "All 2 milestones are done."),
    ([_done("A", 3), _done("B", 9), NEXT],
     "“B” and “A” are done. Next is “Opening”, planned for 15 Feb 2027."),
    ([_done("A", 3), _done("B", 9), _done("C", None), NEXT],
     "“B” and 2 more milestones are done. Next is “Opening”, planned for 15 Feb 2027."),
    # A date that passed is never left out.
    ([LATE], "“Permit” was planned for 14 Dec and is not done yet."),
    ([LATE, _open("Lease", date(2026, 12, 1)), NEXT],
     "“Lease” was planned for 1 Dec and is not done yet, and 1 more milestone is past"
     " its date. Next is “Opening”, planned for 15 Feb 2027."),
    ([LATE, LATE, LATE],
     "“Permit” was planned for 14 Dec and is not done yet, and 2 more milestones are past"
     " their date."),
    # Today is not past.
    ([_open("Now", TODAY)], "Next is “Now”, planned for 20 Dec."),
    # One that was done before the period is not news.
    ([_done("Old", now=False), NEXT], "Next is “Opening”, planned for 15 Feb 2027."),
])
def test_each_rule_of_the_answer(items: list[cu.Item], said: str) -> None:
    assert cu.answer_of(items, TODAY) == said


def test_it_says_all_only_when_it_holds_each_milestone() -> None:
    """An open milestone can stand outside the list, so "All" would be false."""
    both = [_done("A", 3), _done("B", 9)]
    assert cu.answer_of(both, TODAY) == "All 2 milestones are done."
    assert cu.answer_of(both, TODAY, whole=False) == "“B” and “A” are done."
    assert cu.answer_of([_done("A", now=False)] * 2, TODAY, whole=False) == ""
    for more in ({"hidden": 1}, {"over": 1}):
        assert "Each milestone that you can see is done." in " ".join(
            cu.for_you_of(both, TODAY, **more))
    assert "Each milestone" not in " ".join(cu.for_you_of([*both, NEXT], TODAY, hidden=1))


def test_the_two_lists(monkeypatch) -> None:
    done, then = cu.lists_of(
        [NEXT, _done("A", 3), _done("B", None), _done("Old", now=False), LATE,
         _open("Idea", None)], TODAY)
    assert done == {"rows": [{"title": "A", "when": "3 Dec"}, {"title": "B", "when": ""}],
                    "lines": []}
    assert then["rows"] == [
        {"title": "Permit", "when": "Planned for 14 Dec, not done yet"},
        {"title": "Opening", "when": "15 Feb 2027"}]
    monkeypatch.setattr(cu, "MAX_NAMED", 1)
    _, cut = cu.lists_of([NEXT, LATE], TODAY)
    assert (len(cut["rows"]), cut["lines"]) == (1, ["And 1 milestone more."])


def test_the_author_reads_what_the_update_leaves_out() -> None:
    lines = cu.for_you_of(
        [NEXT, _open("Idea", None)], TODAY, hidden=2, over=3, risk=["Opening"],
        moved=[("Opening", date(2027, 1, 29), date(2027, 2, 15))])
    assert lines == [
        "The date of “Opening” moved, 29 Jan 2027 to 15 Feb 2027."
        " The update shows only the new date.",
        "“Opening” is at risk. The update does not say so.",
        "“Idea” has no date, so it is not in the update.",
        "2 milestones that you cannot see are not in the update.",
        "The project has 3 more milestones than the update can read.",
    ]
    assert cu.for_you_of([_open("A", None), _open("B", None)], TODAY) == [
        "2 milestones have no date, so they are not in the update."]
    assert cu.for_you_of([NEXT], TODAY) == []
    later = cu.Item("Lease", None, True, False, None, True)
    assert cu.for_you_of([later, NEXT], TODAY) == [
        "“Lease” was done after this period, so it is not in the update."
        " Choose a period that ends later to show it."]
    assert cu.for_you_of([later, later], TODAY)[0].startswith(
        "2 milestones were done after this period, so they are not in")


# ── It stands alone ─────────────────────────────────────────────────────────


def _config(**more: Any) -> dict[str, Any]:
    return rep.normalise_report_config({"sections": ["client_update"], **more})


@pytest.mark.parametrize("other", [s for s in rep.SECTIONS if s != "client_update"])
def test_no_other_part_joins_it(other: str) -> None:
    """Each other part can name a person or a task."""
    with pytest.raises(HTTPException) as refused:
        rep.normalise_report_config({"sections": [other, "client_update"]})
    assert (refused.value.status_code, refused.value.detail) == (422, cu.ALONE_REASON)


def test_the_texts_of_a_person() -> None:
    both = _config(client_note="  Hello \n", client_ask="Sign")
    assert (both["client_note"], both["client_ask"]) == ("Hello", "Sign")
    assert not {"client_note", "client_ask"} & set(_config(client_note="  ", client_ask=None))
    for bad in ({"client_note": 3}, {"client_ask": ["x"]}, {"client_note": "x" * 2001}):
        with pytest.raises(HTTPException) as refused:
            _config(**bad)
        assert refused.value.status_code == 422
    assert len(_config(client_note="x" * 2000)["client_note"]) == 2000
    # A report of another kind keeps no text to a client.
    other = rep.normalise_report_config({"sections": ["finished"], "client_note": "Hello"})
    assert "client_note" not in other


def test_it_is_never_a_default_and_takes_no_person() -> None:
    assert "client_update" not in rep.DEFAULT_SECTIONS
    with pytest.raises(HTTPException) as refused:
        _config(subject={"kind": "person", "email": "a@example.test"})
    assert refused.value.status_code == 422


def _card(monkeypatch: Any, orgs: str) -> dict[str, Any]:
    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", orgs)
    found = asyncio.run(rep.list_report_templates(
        user=SimpleNamespace(organization_id=ORG)))["templates"]
    return next(t for t in found if t["key"] == "stakeholder_update")


def test_the_template_is_live_only_with_the_flag(monkeypatch) -> None:
    on, off = _card(monkeypatch, ORG), _card(monkeypatch, "")
    assert on["available"] and on["sections"] == ["client_update"]
    assert (on["name"], on["weeks"], on["skip_current_week"], on["scope_kinds"]) == (
        "Client update", 2, False, ["project"])
    assert not off["available"] and off["waits_for"] and "sections" not in off


# ── The chat ────────────────────────────────────────────────────────────────


def _fixture() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_the_fixture_holds_the_keys_of_the_section() -> None:
    assert set(_fixture()["sections"]["client_update"]) == {*cu.CLIENT_KEYS, "for_you"}


def test_the_chat_keeps_the_lines_of_the_author_apart() -> None:
    section = _fixture()["sections"]["client_update"]
    lines = _report_section("client_update", section)
    assert lines[:2] == ["client_update:", f"  answer: {data(section['answer'])}"]
    at = lines.index(f"  {FOR_YOU}:")
    for hint in section["for_you"]:
        # A hint holds a title that a person wrote, so it is fenced.
        assert lines.index(f"  - {data(hint)}") > at
    before = "\n".join(lines[:at])
    for word in ("Permit", "Opening", "The walls start on Monday.", "Confirm the paint"):
        assert word in before
    assert "at risk" not in before


def test_the_card_and_the_kept_report() -> None:
    payload = _fixture()
    tables = plan_tables(payload["sections"]["client_update"], 5, "client_update")
    assert [t["title"] for t in tables] == [
        "Client update", "Done", "Coming next", "A note from us",
        "What we need from you", FOR_YOU]
    spec = json.dumps(views._report_spec(payload), ensure_ascii=False)
    assert payload["sections"]["client_update"]["answer"] in spec
    # Somebody can send a kept report, so the lines of the author are not in it.
    for word in (FOR_YOU, "at risk", "moved", "Reports app computed"):
        assert word not in spec
    nothing = {"rows": [], "lines": []}
    payload["sections"]["client_update"] = {
        "answer": "", "done": nothing, "next": nothing, "note": "", "ask": "",
        "for_you": [cu.NO_MILESTONE_LINE]}
    assert cu.NO_MILESTONE_LINE not in json.dumps(views._report_spec(payload))


def test_an_empty_update_says_why() -> None:
    nothing = {"rows": [], "lines": []}
    section = {"project": "", "period": "", "answer": "", "done": nothing, "next": nothing,
               "note": "", "ask": "", "for_you": [cu.NO_MILESTONE_LINE]}
    assert _report_section("client_update", section) == [
        "client_update:", f"  {FOR_YOU}:", f"  - {data(cu.NO_MILESTONE_LINE)}"]
    assert [t["title"] for t in plan_tables(section, 5, "client_update")] == [FOR_YOU]


def test_the_chat_saves_it_for_one_project_and_up_to_today(monkeypatch) -> None:
    sent: list[dict[str, Any]] = []

    async def yes(**_: Any) -> bool:
        return True

    async def post(_path: str, body: dict[str, Any]) -> dict[str, Any]:
        sent.append(body)
        return {"name": body["name"], "id": "r"}

    async def get(_path: str) -> dict[str, Any]:
        return {"name": "Clinic"}

    monkeypatch.setattr(writes, "plan_view_on", lambda: True)
    monkeypatch.setattr(writes, "_confirm", yes)
    monkeypatch.setattr(writes, "post", post)
    monkeypatch.setattr(writes, "get", get)
    said = asyncio.run(writes.report_save("Client", sections="client_update"))
    assert said == "A client update is for one project. Pass project_id."
    assert sent == []
    asyncio.run(writes.report_save("Client", project_id=ORG, sections="client_update"))
    asyncio.run(writes.report_save("Client", project_id=ORG, sections="client_update", weeks=4))
    asyncio.run(writes.report_save("Other", project_id=ORG, sections="finished"))
    assert [r["config"] for r in sent] == [
        {"sections": ["client_update"], "weeks": 2, "skip_current_week": False},
        {"sections": ["client_update"], "weeks": 4, "skip_current_week": False},
        {"sections": ["finished"]}]


def test_the_chat_refuses_it_with_the_flag_off(monkeypatch) -> None:
    monkeypatch.setattr(writes, "plan_view_on", lambda: False)
    said = asyncio.run(writes.report_save("Client", sections="client_update"))
    assert said.startswith("sections are from finished,")
