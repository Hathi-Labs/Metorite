"""EM-5: the form of the plan card, and the one parser of its answer (task 7177).

Spec: ``project-docs/specs/project_management_app.md`` §13.10.7, rules 4 and 5.
The R8 half is ``test_milestone_chat_r8.py``.

The rule: an answer holds the texts of the rows that the card showed, and rows
that the member added. It names no person, no id and no project. Any other
answer is NO answer, so nothing is written.

Mutations (R7) of ``plan_edit_card``, run on 2026-12-30. Each turned the
named test red:

* P1. ``_keeps_the_form``: ``return True``.
  ``test_an_answer_that_the_card_did_not_offer_is_no_answer``.
* P2. ``_task_ok``: allow an extra key. The same test.
* P3. ``_holds_work``: ``return True``. ``test_a_plan_with_no_work_is_no_answer``.
* P4. ``parse_plan_answer``: no member test.
  ``test_an_answer_with_no_member_is_no_answer``.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest
from acb_skills import plan_edit_card as pc
from acb_skills import task_card as tc

ANA = "ana@acme.test"
FORM = {
    "kind": "plan", "project": "Website", "contract": True,
    "milestones": [
        {"key": "m1", "name": "Online booking works", "date": "2027-03-01", "outcome": "Guests book.",
         "checks": ["A guest books a table"], "fixed": False,
         "tasks": [
             {"key": "a", "title": "Design the page", "fixed": False, "facts": "ana@acme.test",
              "owner": "ana@acme.test", "after": [], "description": "Two\nlines"},
             {"key": "old", "title": "Fix the form", "fixed": True, "facts": "already here",
              "owner": "", "after": [], "description": ""}]},
        {"key": "m2", "name": "Launch", "date": "", "outcome": "", "checks": [], "fixed": True,
         "tasks": [{"key": "b", "title": "Send the mail", "fixed": False, "facts": "",
                    "owner": "", "after": ["a"], "description": ""}]},
    ],
    "tasks": [{"key": "c", "title": "Tidy up", "fixed": False, "facts": "",
               "owner": "", "after": [], "description": ""}],
}


def _sent(form: dict[str, Any] = FORM) -> dict[str, Any]:
    """The answer of a client that changed nothing."""
    form = copy.deepcopy(form)
    for m in form["milestones"]:
        m.pop("fixed")
    for t in [*form["tasks"], *(t for m in form["milestones"] for t in m["tasks"])]:
        for shown in ("fixed", "facts", "owner", "after", "description"):
            t.pop(shown)
    return {"kind": "plan", "milestones": form["milestones"], "tasks": form["tasks"]}


def _read(edit: Any, who: Any = ANA) -> Any:
    return pc.parse_plan_answer("APPROVE " + json.dumps({"edit": edit}), who, pc.clean_plan_form(FORM))


def test_an_edit_arrives_as_the_member_left_it() -> None:
    edit = _sent()
    one = edit["milestones"][0]
    one.update(name="Booking works", date="", checks=["One", "Two"])
    one["tasks"] = [{"key": "a", "title": "Draw the page"}, {"key": "", "title": "Test it"}]
    edit["milestones"].pop()
    got = _read(edit)
    assert got.milestones[0].name == "Booking works" and got.milestones[0].date == ""
    assert got.milestones[0].checks == ("One", "Two")
    assert [(t.key, t.title) for t in got.milestones[0].tasks] == [
        ("a", "Draw the page"), ("", "Test it")]
    assert len(got.milestones) == 1 and got.responder == ANA
    assert _read(_sent()), "an answer with no change is an answer too"


@pytest.mark.parametrize("change", [
    lambda e: e["tasks"].append({"key": "ghost", "title": "x"}),
    lambda e: e["tasks"].append({"key": "a", "title": "moved out of its milestone"}),
    lambda e: e["tasks"].append(dict(e["tasks"][0])),
    lambda e: e["tasks"][0].update(owner="eve@evil.test"),
    lambda e: e["tasks"][0].update(task_id="0f8fad5b-d9cb-469f-a165-70867728950e"),
    lambda e: e["milestones"][0].update(milestone_id="x"),
    lambda e: e["milestones"][0].update(key="ghost"),
    lambda e: e["milestones"][0]["tasks"][1].update(title="A new name for old work"),
    lambda e: e["milestones"][1].update(name="A new name for old work"),
    lambda e: e["milestones"][1].update(checks=["a check on old work"]),
    lambda e: e["milestones"][0].update(name=" "),
    lambda e: e["milestones"][0].update(date="1 March"),
    lambda e: e["milestones"][0].update(date="1899-12-31"),
    lambda e: e["milestones"][0].update(date="3000-01-01"),
    lambda e: e["milestones"][0].update(checks=["One", "one"]),
    lambda e: e["milestones"][0].update(checks=[f"c{n}" for n in range(8)]),
    lambda e: e["tasks"][0].update(description="A text that the card did not show"),
    lambda e: e["milestones"][0].update(outcome="line\nline"),
    lambda e: e["tasks"][0].update(title="x" * 301),
    lambda e: e["tasks"].extend({"key": "", "title": "x"} for _ in range(98)),
    lambda e: e.update(project_id="p"),
    lambda e: e.update(kind="create_task"),
    lambda e: e.pop("tasks"),
])
def test_an_answer_that_the_card_did_not_offer_is_no_answer(change: Any) -> None:
    edit = _sent()
    change(edit)
    assert _read(edit) is None


def test_the_parser_refuses_each_pair_of_checks_that_the_card_refuses() -> None:
    """The list is in the test of the card, which says "same" for each pair
    before the press. Mutation: ``lower`` for ``casefold``."""
    src = (Path(__file__).parents[2]
           / "workbench/control_plane/src/lib/planEditCard.test.ts").read_text(encoding="utf-8")
    pairs = json.loads(re.search(r"const CASEFOLD_PAIRS = (.*);", src)[1])
    assert ["Straße", "STRASSE"] in pairs
    for pair in pairs:
        edit = _sent()
        edit["milestones"][0]["checks"] = pair
        assert _read(edit) is None, pair


def test_a_plan_with_no_work_is_no_answer() -> None:
    edit = _sent()
    edit["tasks"] = []
    edit["milestones"] = [{**edit["milestones"][1], "tasks": []}]
    assert _read(edit) is None
    assert _read({"kind": "plan", "milestones": [], "tasks": []}) is None


def test_an_answer_with_no_member_is_no_answer() -> None:
    for who in ("", None, "not an address"):
        assert _read(_sent(), who) is None


def test_other_shapes_are_no_answer() -> None:
    form = pc.clean_plan_form(FORM)
    good = json.dumps({"edit": _sent()})
    twice = '{"edit": ' + json.dumps(_sent()) + ', "edit": ' + json.dumps(_sent()) + "}"
    for raw in ("APPROVE", "REJECT", good, "yes " + good, f"APPROVE {good} tail", f"APPROVE {twice}",
                "APPROVE " + json.dumps({"edit": _sent(), "rows": []}),
                "APPROVE " + " " * pc.MAX_PLAN_ANSWER + good):
        assert pc.parse_plan_answer(raw, ANA, form) is None, raw[:40]


def test_a_late_answer_of_this_card_is_known_and_the_caps_are_those_of_the_door() -> None:
    """A late edit answer writes nothing. The late route knows it by its shape,
    so the longest answer of this card must be in the range of that test."""
    card = {"title": "Save this plan?", "request_id": "r", "edit": FORM}
    assert tc.is_late_edit_answer("confirmation", card, "APPROVE " + json.dumps({"edit": _sent()}))
    assert pc.MAX_PLAN_ANSWER <= tc.MAX_TASK_EDIT_ANSWER
    from gateway.routes.projects import epic_contract, plan_apply
    from skill_projects import milestones as ms

    assert (pc.MAX_MILESTONES, pc.MAX_TASKS, pc.MAX_CHECKS) == (
        plan_apply.MAX_MILESTONES, plan_apply.MAX_TASKS, epic_contract.MAX_CHECKS)
    assert (pc.MIN_YEAR, pc.MAX_YEAR) == (plan_apply.MIN_YEAR, plan_apply.MAX_YEAR)
    assert (ms.MAX_MILESTONES, ms.MAX_TASKS, ms.MAX_LINKS, ms.MAX_AFTER, ms.MAX_CHECKS) == (
        plan_apply.MAX_MILESTONES, plan_apply.MAX_TASKS, plan_apply.MAX_LINKS,
        plan_apply.MAX_AFTER, epic_contract.MAX_CHECKS)


@pytest.mark.parametrize("change", [
    lambda f: f.update(kind="x"), lambda f: f.update(extra=1), lambda f: f.update(project=""),
    lambda f: f["tasks"][0].update(key=""), lambda f: f["tasks"][0].update(fixed="no"),
    lambda f: f["tasks"][0].pop("facts"), lambda f: f["milestones"][0].pop("fixed"),
    lambda f: f["milestones"][0].update(checks=None), lambda f: f.update(tasks=None),
    # The card shows all that the press saves, and it cuts nothing.
    lambda f: f["tasks"][0].update(description="x" * (tc.DESCRIPTION_MAX + 1)),
    lambda f: f["tasks"][0].update(facts="x" * 501), lambda f: f["tasks"][0].pop("description"),
    lambda f: f["tasks"][0].update(after=["ghost"]), lambda f: f.pop("contract"),
    # No outcome and no check on a card of an org without them.
    lambda f: f.update(contract=False),
])
def test_a_bad_form_raises_before_a_card(change: Any) -> None:
    form = copy.deepcopy(FORM)
    change(form)
    with pytest.raises(ValueError):
        pc.clean_plan_form(form)
