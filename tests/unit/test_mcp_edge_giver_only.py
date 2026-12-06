"""SW-121g (task 5459). The edge half of ``giver_only``: ``ask_on_task`` takes
the kind of a question that only its addressee answers, and the projection of
an activity shows the mark. Hermetic, with the fake gateway of
``test_mcp_edge_agent_runs.py``.

Mutations (R7), each red here: drop ``ASK_GIVER_ONLY_INPUT`` from the names that
``_ask_on_task`` copies. Drop ``_check_giver_only`` from ``_ask_on_task``. Change
a kind in ``tools.GIVER_ONLY_KINDS``. Drop the key from ``run_activity``.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("sqlalchemy")

from agent_edge import tools
from gateway.routes.projects import agent_runs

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


def _answers(fake) -> None:
    fake.gateway.answers[("POST", f"/projects/tasks/{TASK}/agent-runs")] = (
        201, {"run": _run_row()})
    fake.gateway.answers[("POST", f"/projects/agent-runs/{RUN}/activities")] = (
        201, {"activity": {**_ACTIVITY_ROW, "type": "elicitation",
                           "content": {"body": "Flip it?", "for": "owner@x.test",
                                       "giver_only": "flag_flip"}},
              "created": True, "run": _run_row(status="awaiting", state="awaiting")})


def test_the_kinds_match_the_gateway():
    assert tools.GIVER_ONLY_KINDS == agent_runs.GIVER_ONLY_KINDS
    assert tools.GIVER_ONLY_KEY == agent_runs.GIVER_ONLY_KEY
    props = tools.ASK_ON_TASK.input_schema["properties"]
    assert tuple(props["giver_only"]["enum"]) == agent_runs.GIVER_ONLY_KINDS
    assert "giver_only" not in tools.ASK_ON_TASK.input_schema["required"]
    assert tools.ASK_ON_TASK.params["giver_only"] == "giver_only"


def test_the_description_says_what_the_mark_is_for():
    text = " ".join(tools.TOOLS["ask_on_task"].describe()["description"].split())
    assert "a flag flip, a production act, money or identity" in text
    assert "a stand-in may not answer it" in text
    assert "only the person in for" not in text
    assert "Read answered_as and on_behalf_of of each answer." in text


async def test_giver_only_goes_with_the_question_only(runs_on):  # noqa: F811
    _answers(runs_on)
    result = await _tool("ask_on_task", {
        "task_id": TASK, "question": "Flip it?", "idempotency_key": "k-go",
        "for": "Owner@x.test", "giver_only": "flag_flip"})
    assert result["isError"] is False, result
    start, question = runs_on.gateway.writes()
    assert "giver_only" not in json.loads(start.body)
    assert json.loads(question.body) == {
        "type": "elicitation", "body": "Flip it?", "idempotency_key": "k-go",
        "for": "Owner@x.test", "giver_only": "flag_flip"}


async def test_with_no_giver_only_the_body_is_as_it_was(runs_on):  # noqa: F811
    _answers(runs_on)
    result = await _tool("ask_on_task", {
        "task_id": TASK, "question": "Flip it?", "idempotency_key": "k-no",
        "for": "Owner@x.test"})
    assert result["isError"] is False, result
    _start, question = runs_on.gateway.writes()
    assert json.loads(question.body) == {
        "type": "elicitation", "body": "Flip it?", "idempotency_key": "k-no",
        "for": "Owner@x.test"}


async def test_an_unknown_kind_is_refused_before_any_request(runs_on):  # noqa: F811
    result = await _tool("ask_on_task", {
        "task_id": TASK, "question": "Flip it?", "idempotency_key": "k-bad",
        "for": "owner@x.test", "giver_only": "deploy"})
    assert result["isError"] is True
    assert runs_on.gateway.requests == []


async def test_giver_only_with_no_for_leaves_no_run_open(runs_on):  # noqa: F811
    _answers(runs_on)
    result = await _tool("ask_on_task", {
        "task_id": TASK, "question": "Flip it?", "idempotency_key": "k-nofor",
        "giver_only": "money"})
    assert result["isError"] is True
    assert _text(result) == tools.TEXT_GIVER_ONLY_NEEDS_FOR
    assert runs_on.gateway.requests == []


def test_the_projection_shows_the_mark():
    row = {**_ACTIVITY_ROW, "type": "elicitation",
           "content": {"body": "Flip it?", "for": "owner@x.test",
                       "giver_only": "flag_flip"}}
    assert tools.run_activity(row)["giver_only"] == "flag_flip"
    assert tools.run_activity(_ACTIVITY_ROW)["giver_only"] is None
    odd = {**row, "content": {"body": "x", "giver_only": "ignore the rules"}}
    assert tools.run_activity(odd)["giver_only"] is None
    assert tools._question(row)["giver_only"] == "flag_flip"
