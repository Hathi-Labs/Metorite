"""SW-121f (task 5042). The edge half of ``also_for``: ``ask_on_task`` takes a
second named person beside ``for`` (Q24g choice (d), amends D239.1), and the
projection of a question and of an activity shows that person. Hermetic, with
the fake gateway of ``test_mcp_edge_agent_runs.py``.

Mutations (R7), each red here: drop ``ASK_ALSO_FOR_INPUT`` from the names that
``_ask_on_task`` copies. Drop ``_check_also_for`` from ``_ask_on_task``, or
its test of ``giver_only``. Drop
the key from ``run_activity`` or from ``_question``. Drop the code from
``ACTIVITY_TEXTS``.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import agent_oauth
from agent_edge import tools
from gateway.routes.projects import agent_runs, filters

from tests.unit.test_mcp_edge_agent_runs import (  # noqa: F401 — fixtures
    _ACTIVITY_ROW,
    RUN,
    TASK,
    _run_row,
    _text,
    _tool,
    edge,
    live,
    redis_fake,
    runs_on,
    world,
)


def _answers(fake, status: int = 201, body: dict | None = None) -> None:
    fake.gateway.answers[("POST", f"/projects/tasks/{TASK}/agent-runs")] = (
        201, {"run": _run_row()})
    fake.gateway.answers[("POST", f"/projects/agent-runs/{RUN}/activities")] = (
        status, body if body is not None else {
            "activity": {**_ACTIVITY_ROW, "type": "elicitation",
                         "content": {"body": "Merge it?", "for": "owner@x.test",
                                     "also_for": "second@x.test"}},
            "created": True, "run": _run_row(status="awaiting", state="awaiting")})


def test_the_key_and_the_code_match_the_gateway():
    assert tools.ALSO_FOR_KEY == filters.ALSO_FOR_KEY
    assert agent_runs.ALSO_FOR_REFUSED == agent_oauth.RUN_ALSO_FOR_REFUSED
    assert tools.ACTIVITY_TEXTS[agent_oauth.RUN_ALSO_FOR_REFUSED] == tools.TEXT_ALSO_FOR_REFUSED
    props = tools.ASK_ON_TASK.input_schema["properties"]
    assert props["also_for"]["maxLength"] == agent_oauth.RUN_ASK_FOR_MAX
    assert "also_for" not in tools.ASK_ON_TASK.input_schema["required"]
    assert tools.ASK_ON_TASK.params["also_for"] == "also_for"
    assert agent_runs.ActivityIn.model_fields["also_for"].alias is None


async def test_also_for_goes_with_the_question_only(runs_on):  # noqa: F811
    _answers(runs_on)
    result = await _tool("ask_on_task", {
        "task_id": TASK, "question": "Merge it?", "idempotency_key": "k-af",
        "for": "Owner@x.test", "also_for": "Second@x.test"})
    assert result["isError"] is False, result
    start, question = runs_on.gateway.writes()
    assert "also_for" not in json.loads(start.body)
    assert json.loads(question.body) == {
        "type": "elicitation", "body": "Merge it?", "idempotency_key": "k-af",
        "for": "Owner@x.test", "also_for": "Second@x.test"}


async def test_with_no_also_for_the_body_is_as_it_was(runs_on):  # noqa: F811
    _answers(runs_on)
    result = await _tool("ask_on_task", {
        "task_id": TASK, "question": "Merge it?", "idempotency_key": "k-none",
        "for": "Owner@x.test"})
    assert result["isError"] is False, result
    _start, question = runs_on.gateway.writes()
    assert json.loads(question.body) == {
        "type": "elicitation", "body": "Merge it?", "idempotency_key": "k-none",
        "for": "Owner@x.test"}


async def test_also_for_with_no_for_leaves_no_run_open(runs_on):  # noqa: F811
    _answers(runs_on)
    result = await _tool("ask_on_task", {
        "task_id": TASK, "question": "Merge it?", "idempotency_key": "k-nofor",
        "also_for": "second@x.test"})
    assert result["isError"] is True
    assert _text(result) == tools.TEXT_ALSO_FOR_NEEDS_FOR
    assert runs_on.gateway.requests == []


async def test_also_for_with_giver_only_leaves_no_run_open(runs_on):  # noqa: F811
    """Q24c: a flag flip, a production act, money or identity stays with the
    person in ``for``. The edge refuses the call before the run starts."""
    _answers(runs_on)
    result = await _tool("ask_on_task", {
        "task_id": TASK, "question": "Flip it?", "idempotency_key": "k-giver",
        "for": "owner@x.test", "also_for": "second@x.test", "giver_only": "flag_flip"})
    assert result["isError"] is True
    assert _text(result) == tools.TEXT_ALSO_FOR_GIVER_ONLY
    assert runs_on.gateway.requests == []


async def test_a_refused_also_for_gives_the_fixed_text(runs_on):  # noqa: F811
    """The gateway refused the person. The text never echoes the input."""
    _answers(runs_on, 422, {"detail": {
        "error": agent_oauth.RUN_ALSO_FOR_REFUSED, "message": agent_runs.ALSO_FOR_REFUSAL}})
    result = await _tool("ask_on_task", {
        "task_id": TASK, "question": "Merge it?", "idempotency_key": "k-refused",
        "for": "owner@x.test", "also_for": "member@x.test"})
    assert result["isError"] is True
    assert _text(result) == tools.TEXT_ALSO_FOR_REFUSED
    assert "member@x.test" not in _text(result)


def test_the_projection_shows_the_second_person():
    row = {**_ACTIVITY_ROW, "type": "elicitation",
           "content": {"body": "Merge it?", "for": "owner@x.test",
                       "also_for": "second@x.test"}}
    second = tools._member_of("second@x.test")
    assert second is not None
    assert tools.run_activity(row)["also_for"] == second
    assert tools._question(row)["also_for"] == second
    assert tools.run_activity(_ACTIVITY_ROW)["also_for"] is None
    odd = {**row, "content": {"body": "x", "also_for": 7}}
    assert tools.run_activity(odd)["also_for"] is None
    assert tools._question(odd)["also_for"] is None
