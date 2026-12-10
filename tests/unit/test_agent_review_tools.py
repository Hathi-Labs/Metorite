"""SW-18c: a person approves agent work, or sends it back, from the chat.

Spec: ``project-docs/specs/agent_coordination.md`` SW-18c.
Code: ``skill_projects/guarded.py`` ``approve_agent_work`` (class C, ONE card
for each decision) on ``POST /projects/tasks/{id}/agent-review``, the route of
SW-18a and SW-18b. The gateway is a fake. The R8 fence of the route is
``test_pm_agent_review_r8.py``. The R8 fence of the tool against the real
gateway is ``test_agent_review_chat_r8.py``.

What this file holds:

* the tool refuses a run with no person present BEFORE any read, any card and
  any POST (AUTO-7a). This is the named exemption of
  ``test_no_person_present.py::_NAMED_TOOL_EXEMPTIONS``;
* each other refusal before the card makes no POST: many tasks, a missing
  comment, a comment on approve, a bad decision, no wait, and a caller who
  may not decide (G1);
* the card shows the task, the decision and the comment;
* an approve while the open run still works says "Are you sure?" (G5);
* the tool sends ``If-Match`` with the version that it read (G6);
* each 409 code and each 403 of the route gives one sentence, and a 404
  "Not Found" says that review is off.

**Mutations (R7).** Commit first, restore with ``git checkout -- <file>``.

* M1. ``guarded.approve_agent_work``: drop the ``no_person_present()`` check.
  ``test_the_tool_refuses_a_run_with_no_person_before_any_call``.
* M2. ``guarded.approve_agent_work``: drop the ``can_decide`` test.
  ``test_a_caller_who_may_not_decide_gets_no_card``.
* M3. ``guarded._live_review_run``: return False always.
  ``test_an_approve_of_a_live_run_asks_are_you_sure``.
* M6 (SW-18g). ``guarded.approve_agent_work``: show the old fixed impact lines.
  ``test_an_approve_with_no_live_run_claims_no_run`` and
  ``test_a_request_with_no_live_run_says_the_comment_goes_on_the_task``.
* M4. ``guarded._review_refusal``: drop the ``_REVIEW_CODES`` read.
  ``test_a_refusal_of_the_route_is_one_sentence``.
* M5. ``guarded.approve_agent_work``: send no ``If-Match``.
  ``test_the_post_carries_the_version_it_read``.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

import pytest
from acb_skills.ask_tools import CARD_DECLINED, card_outcome_text

pytest.importorskip("skill_projects", reason="skill-projects not installed")

import skill_projects
from acb_common.no_person import NO_PERSON_TEXT, no_person_scope
from skill_projects import guarded
from skill_projects import manifest as m

from tests.unit._projects_agent_fakes import (
    REPO_ROOT,
    FakeResponse,
    approve,
    deny,
    fake_gateway,
    writes,
)

TASK = str(uuid.uuid4())
ME = "pm@fracktal.in"
VERSION = "2026-12-09T08:00:00+00:00"
#: The two decisions of the one tool.
ACTS = ({"decision": "approve"}, {"decision": "request_changes", "comment": "Add the tests"})
ACT_IDS = ("approve", "request_changes")


def _wait(*, can_decide: bool = True, reviewer: str | None = ME) -> dict[str, Any]:
    return {"waiting_since": VERSION, "reviewer": reviewer, "can_decide": can_decide}


def _gateway(monkeypatch, *, wait: dict | bool | None = True, runs: list[dict] | None = None,
             runs_off: bool = False, refuse: FakeResponse | None = None,
             woken: bool = True) -> list[dict]:
    review = _wait() if wait is True else wait

    def reply(call: dict) -> Any:
        path, method = call["path"], call["method"]
        if path == f"/projects/tasks/{TASK}" and method == "GET":
            row: dict[str, Any] = {"id": TASK, "title": "Fix the extruder", "task_number": 7,
                                   "updated_at": VERSION}
            if review:
                row["agent_review"] = review
            return row
        if path == f"/projects/tasks/{TASK}/agent-runs" and method == "GET":
            if runs_off:
                return FakeResponse({"detail": "Not Found"}, 404)
            return {"rows": runs or []}
        if path == f"/projects/tasks/{TASK}/agent-review" and method == "POST":
            if refuse is not None:
                return refuse
            if (call["json"] or {}).get("decision") == "request_changes":
                return {"task_id": TASK, "changes_requested": True, "status_id": None,
                        "version": VERSION, "run_id": None, "woken": woken,
                        "wake_skipped": None if woken else "no_run"}
            return {"task_id": TASK, "approved": True, "status_id": None,
                    "closed_run_id": None, "version": VERSION}
        return {"rows": [], "total": 0}

    return fake_gateway(monkeypatch, reply, user=ME)


def _posts(calls: list[dict]) -> list[tuple[str, str]]:
    return [(c["method"], c["path"]) for c in writes(calls)]


async def _review(**kwargs: Any) -> str:
    return await skill_projects.approve_agent_work(TASK, **kwargs)


# ── The manifest and the copies ─────────────────────────────────────────────


def test_the_route_is_class_c_built_and_off_mcp() -> None:
    rows = {(r.method, r.path): (r.tool, r.cls) for r in m.MANIFEST}
    assert rows[("POST", "/projects/tasks/{task_id}/agent-review")] == (
        "approve_agent_work", "C")
    assert "approve_agent_work" in skill_projects.__all__
    assert "approve_agent_work" not in m.PLANNED
    from acb_auth.agent_oauth import MCP_ROUTES

    assert not any("agent-review" in path for _method, path in MCP_ROUTES)


def test_the_copies_of_the_route_words_are_the_route_words() -> None:
    """Three values that the skill copies. Mutation: change one -> red."""
    from gateway.routes.projects import agent_review, authority

    assert guarded.REVIEW_REFUSED == authority.AGENT_REVIEW_REFUSED
    assert guarded.REVIEW_COMMENT_MAX == agent_review.MAX_CHANGES_COMMENT
    assert set(guarded._REVIEW_CODES) == {agent_review.NOT_WAITING, agent_review.NO_DONE_STATUS}
    assert (guarded.REVIEW_APPROVE, guarded.REVIEW_REQUEST_CHANGES) == (
        agent_review.DECISION_APPROVE, agent_review.DECISION_REQUEST_CHANGES)
    source = (REPO_ROOT / "workbench/control_plane/src/app/projects/lib/agentRuns.ts"
              ).read_text(encoding="utf-8")
    found = re.search(r'export const ARE_YOU_SURE = "([^"]+)";', source)
    assert found is not None and found.group(1) == guarded.ARE_YOU_SURE


# ── Refusals before the card ────────────────────────────────────────────────


@pytest.mark.parametrize("act", ACTS, ids=ACT_IDS)
async def test_the_tool_refuses_a_run_with_no_person_before_any_call(act: dict,
                                                                    monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)
    with no_person_scope():
        said = await _review(**act)
    assert NO_PERSON_TEXT in said
    assert calls == [] and asked == []


@pytest.mark.parametrize(("kwargs", "words"), [
    ({"decision": "approve", "comment": "Looks fine"}, "An approve takes no comment"),
    ({"decision": "request_changes"}, "needs a comment"),
    ({"decision": "request_changes", "comment": "   "}, "needs a comment"),
    ({"decision": "request_changes", "comment": "x" * 4001}, "at most 4000"),
    ({"decision": "reject"}, "approve or request_changes"),
], ids=["comment-on-approve", "no-comment", "blank-comment", "long-comment", "bad-decision"])
async def test_a_bad_argument_is_refused_before_any_call(kwargs: dict, words: str,
                                                         monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)
    said = await _review(**kwargs)
    assert words in said and "Nothing was changed" in said
    assert calls == [] and asked == []


async def test_a_list_of_tasks_is_refused_before_any_call(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    said = await skill_projects.approve_agent_work(f"{TASK},{uuid.uuid4()}", "approve")
    assert "takes ONE task_id" in said
    assert calls == []


@pytest.mark.parametrize("act", ACTS, ids=ACT_IDS)
async def test_a_task_with_no_wait_gets_no_card(act: dict, monkeypatch) -> None:
    """No ``agent_review`` on the read: the task does not wait, or the flag is
    off. The tool says so and makes no POST."""
    calls = _gateway(monkeypatch, wait=None)
    asked = approve(monkeypatch)
    said = await _review(**act)
    assert "does not wait" in said and "review is not on" in said
    assert asked == [] and writes(calls) == []


@pytest.mark.parametrize("act", ACTS, ids=ACT_IDS)
async def test_a_caller_who_may_not_decide_gets_no_card(act: dict, monkeypatch) -> None:
    calls = _gateway(monkeypatch, wait=_wait(can_decide=False))
    asked = approve(monkeypatch)
    said = await _review(**act)
    assert guarded.REVIEW_REFUSED in said
    assert asked == [] and writes(calls) == []


# ── The card ────────────────────────────────────────────────────────────────


async def test_an_approve_posts_only_after_a_confirmed_card(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)
    said = await _review(decision="approve")
    assert len(asked) == 1
    card = asked[0]
    assert card["title"] == "Approve the agent's work?"
    for words in ("#7", "Fix the extruder", "decision: «approve»", ME):
        assert words in card["context"], words
    assert card["context"].split("\n")[1].startswith("impact: 1 task moves to done")
    assert guarded.ARE_YOU_SURE not in card["title"] + card["context"]
    assert _posts(calls) == [("POST", f"/projects/tasks/{TASK}/agent-review")]
    assert writes(calls)[0]["json"] == {"decision": "approve"}
    assert "Approved" in said and f"full_id: {TASK}" in said


async def test_a_request_for_changes_shows_the_comment(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    asked = approve(monkeypatch)
    said = await _review(decision="request_changes", comment="  Add the unit tests  ")
    card = asked[0]
    assert card["title"] == "Send the work back to the agent?"
    assert "comment: «Add the unit tests»" in card["context"]
    assert "decision: «request changes»" in card["context"]
    assert guarded.ARE_YOU_SURE not in card["title"] + card["context"]
    assert writes(calls)[0]["json"] == {"decision": "request_changes",
                                        "comment": "Add the unit tests"}
    assert "agent reads your comment" in said


async def test_a_request_with_no_run_to_wake_says_where_the_comment_is(monkeypatch) -> None:
    _gateway(monkeypatch, woken=False)
    approve(monkeypatch)
    said = await _review(decision="request_changes", comment="Add the tests")
    assert "comment is on the task" in said


@pytest.mark.parametrize("status", ["in_progress", "awaiting"])
async def test_an_approve_of_a_live_run_asks_are_you_sure(status: str, monkeypatch) -> None:
    """G5: an approve closes the open run. While the agent still works, the card
    says so with the words of the run card."""
    _gateway(monkeypatch, runs=[{"id": str(uuid.uuid4()), "status": status}])
    asked = approve(monkeypatch)
    await _review(decision="approve")
    card = asked[0]
    assert card["title"].startswith(guarded.ARE_YOU_SURE)
    assert f"note: «{guarded.ARE_YOU_SURE}" in card["context"] or (
        f"note: {guarded.ARE_YOU_SURE}" in card["context"])


@pytest.mark.parametrize("runs", [
    [{"id": "x", "status": "completed"}], [{"id": "x", "status": "released"}], []])
async def test_an_approve_of_no_live_run_does_not_ask_twice(runs: list, monkeypatch) -> None:
    _gateway(monkeypatch, runs=runs)
    asked = approve(monkeypatch)
    await _review(decision="approve")
    assert guarded.ARE_YOU_SURE not in asked[0]["title"]


async def test_runs_off_reads_as_no_run_line(monkeypatch) -> None:
    calls = _gateway(monkeypatch, runs_off=True)
    asked = approve(monkeypatch)
    await _review(decision="approve")
    assert guarded.ARE_YOU_SURE not in asked[0]["title"]
    assert len(writes(calls)) == 1


async def test_a_request_for_changes_reads_the_run_once(monkeypatch) -> None:
    """SW-18g: request changes reads the run once, for the words of its impact
    line. It still has no "Are you sure?"."""
    calls = _gateway(monkeypatch, runs=[{"id": "x", "status": "in_progress"}])
    asked = approve(monkeypatch)
    await _review(decision="request_changes", comment="Add the tests")
    assert guarded.ARE_YOU_SURE not in asked[0]["title"]
    assert len([c for c in calls if c["path"].endswith("/agent-runs")]) == 1


def _impact(card: dict) -> str:
    return card["context"].split("\n")[1]


@pytest.mark.parametrize("runs,runs_off", [
    ([{"id": "x", "status": "completed"}], False), ([], False), ([], True)],
    ids=["ended", "none", "runs_off"])
async def test_an_approve_with_no_live_run_claims_no_run(runs: list, runs_off: bool,
                                                         monkeypatch) -> None:
    """SW-18g: with no live run, or with runs off, the impact line says no run closes."""
    _gateway(monkeypatch, runs=runs, runs_off=runs_off)
    asked = approve(monkeypatch)
    await _review(decision="approve")
    impact = _impact(asked[0])
    assert impact == "impact: 1 task moves to done. The chat cannot undo it"
    assert "run" not in impact


@pytest.mark.parametrize("status", ["in_progress", "awaiting"])
async def test_an_approve_with_a_live_run_says_the_run_closes(status: str, monkeypatch) -> None:
    _gateway(monkeypatch, runs=[{"id": "x", "status": status}])
    asked = approve(monkeypatch)
    await _review(decision="approve")
    assert "the open agent run of the task closes" in _impact(asked[0])


@pytest.mark.parametrize("status", ["in_progress", "awaiting"])
async def test_a_request_with_a_live_run_says_the_agent_reads_it(status: str,
                                                                 monkeypatch) -> None:
    _gateway(monkeypatch, runs=[{"id": "x", "status": status}])
    asked = approve(monkeypatch)
    await _review(decision="request_changes", comment="Add the tests")
    impact = _impact(asked[0])
    assert "The agent reads the comment on its run when the run can take it" in impact
    assert "the comment goes on the task" in impact


@pytest.mark.parametrize("runs,runs_off", [
    ([{"id": "x", "status": "completed"}], False), ([], False), ([], True)],
    ids=["ended", "none", "runs_off"])
async def test_a_request_with_no_live_run_says_the_comment_goes_on_the_task(
        runs: list, runs_off: bool, monkeypatch) -> None:
    _gateway(monkeypatch, runs=runs, runs_off=runs_off)
    asked = approve(monkeypatch)
    await _review(decision="request_changes", comment="Add the tests")
    impact = _impact(asked[0])
    assert "the comment goes on the task" in impact
    assert "agent reads" not in impact


async def test_the_post_carries_the_version_it_read(monkeypatch) -> None:
    """G6: ``If-Match`` is the version of the read that the card shows."""
    calls = _gateway(monkeypatch)
    approve(monkeypatch)
    await _review(decision="approve")
    headers = {k.lower(): v for k, v in (writes(calls)[0]["headers"] or {}).items()}
    assert headers["if-match"] == VERSION


@pytest.mark.parametrize("act", ACTS, ids=ACT_IDS)
async def test_a_declined_card_writes_nothing(act: dict, monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    asked = deny(monkeypatch)
    said = await _review(**act)
    assert said == card_outcome_text(CARD_DECLINED) and len(asked) == 1
    assert writes(calls) == []


# ── After the card: each refusal is one sentence ────────────────────────────


@pytest.mark.parametrize(("status", "detail", "words"), [
    (404, "Not Found", guarded.REVIEW_OFF),
    (404, "Task not found", "found no such task"),
    (409, "not_waiting", "no longer waits for review"),
    (409, "no_done_status", "no done status"),
    (409, {"error": "question_open", "message": "The agent waits for an answer to its "
           "question. Answer the question on the agent run first, then ask again."},
     "Answer the question on the agent run first"),
    (409, {"error": "task_closed", "message": "This task is done, cancelled or archived, "
           "so it cannot go back to work."}, "cannot go back to work"),
    (403, "Only the reviewer of this task or the project lead can approve the agent's work.",
     "Only the reviewer of this task or the project lead"),
    (412, {"error": "precondition_failed", "message": "This row changed since you loaded it.",
           "current": {"id": TASK}}, "The task changed after the card. Read it again."),
], ids=["off", "hidden", "not_waiting", "no_done_status", "question_open", "task_closed",
        "not_reviewer", "stale"])
async def test_a_refusal_of_the_route_is_one_sentence(status: int, detail: Any, words: str,
                                                      monkeypatch) -> None:
    _gateway(monkeypatch, refuse=FakeResponse({"detail": detail}, status))
    approve(monkeypatch)
    said = await _review(decision="approve")
    assert words in said, said
    assert "\n" not in said


def test_each_409_of_request_changes_is_quoted_from_the_route() -> None:
    """A 409 of SW-18b carries its ``message``, and ``safe_detail`` gives it as
    the detail. So each code reaches the member as the route's own words."""
    from acb_common.tool_refusals import GatewayRefusal
    from gateway.routes.projects.agent_review import CHANGES_REFUSALS

    for code, message in CHANGES_REFUSALS.items():
        said = guarded._review_refusal(GatewayRefusal("x", status=409, detail=message))
        assert message in said, code
