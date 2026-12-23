"""WS-WB WB-46b-1 (task 6518) — the pure parts of a conversation run.

Spec: ``project-docs/specs/whatsapp_bots.md`` §14.3, "WB-46b. The second
design pass". The R8 half is in ``test_channel_events_r8.py``.

R7 fences named here:

* ``wb46b-parallel``: publish refuses ``wait_for_message`` beside another gate,
  and permits it on the two arms of one condition, and in a line. Mutation:
  drop the call of ``_validate_message_waits``.
* ``wb46b-outside``: the step fails with plain words in a run that is no
  conversation. Mutation: return ``{}`` without the check.
* ``wb46b-vars``: a replayed ``set`` node writes ``vars`` again. Mutation: drop
  the ``update`` of ``_replay_into``.
* ``wb46b-offer``: only an org on ``WHATSAPP_CHANNEL_EVENTS_ORGS`` gets the
  step in the palette, and the search never offers it.
* ``wb46b-idle``: a save refuses a bad idle time.
"""
from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest

pytest.importorskip("gateway.routes.workflows", reason="gateway not installed")

import itertools

from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.workflows import catalog, conversation, crud
from gateway.routes.workflows.engine.graph import (
    NODE_TYPES,
    GraphValidationError,
    compile_graph,
)
from gateway.routes.workflows.engine.handlers import NodeServices
from gateway.routes.workflows.engine.runner import execute_workflow

_CHAT = str(uuid.uuid4())
_IDS = {k: str(uuid.uuid4()) for k in conversation.MESSAGE_KEYS}


def _node(nid: str, ntype: str, config: dict | None = None) -> dict:
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
            "data": {"label": nid, "config": config or {}}}


def _compile(nodes: list[dict], *edges: tuple[str, str, str | None]) -> dict:
    return compile_graph({"nodes": nodes, "edges": [
        {"id": f"{s}-{t}", "source": s, "target": t, **({"sourceHandle": h} if h else {})}
        for s, t, h in edges]})


_START = _node("start", "trigger", {"kind": "manual"})
_MSG = _node("ask", "wait_for_message")
_COND = _node("if", "condition", {"left": "1", "op": "equals", "right": "1"})


def _line(*middle: dict) -> dict:
    nodes = [_START, *middle, _node("done", "output", {"value": "end"})]
    ids = [n["id"] for n in nodes]
    return _compile(nodes, *[(a, b, None) for a, b in itertools.pairwise(ids)])


def _services(conv: bool) -> NodeServices:
    async def _none(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("no seam runs here")

    return NodeServices(run_agent=_none, run_tool=_none, get_module_code=_none,
                        conversation=conv)


# ── wb46b-parallel ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("gate", [
    _node("other", "approval", {"message": "ok?"}),
    _node("other", "wait", {"amount": 2, "unit": "days"}),
    _node("other", "human_step", {"assignee": "a@b.test", "title": "Look"}),
    _node("other", "wait_for_message"),
])
def test_publish_refuses_the_step_beside_another_gate(gate: dict) -> None:
    with pytest.raises(GraphValidationError) as err:
        _compile([_START, _MSG, gate], ("start", "ask", None), ("start", "other", None))
    assert "parallel_message_wait" in {i.code for i in err.value.issues}


def test_publish_refuses_two_gates_below_one_arm() -> None:
    fork = _node("set", "set", {"assignments": {"a": "1"}})
    other = _node("other", "approval", {"message": "ok?"})
    with pytest.raises(GraphValidationError) as err:
        _compile([_START, _COND, fork, _MSG, other], ("start", "if", None),
                 ("if", "set", "true"), ("set", "ask", None), ("set", "other", None))
    assert "parallel_message_wait" in {i.code for i in err.value.issues}


def test_two_arms_of_one_condition_and_a_line_publish() -> None:
    other = _node("other", "approval", {"message": "ok?"})
    assert _compile([_START, _COND, _MSG, other], ("start", "if", None),
                    ("if", "ask", "true"), ("if", "other", "false"))
    assert _line(_MSG, other, _node("ask2", "wait_for_message"))


# ── wb46b-outside, the pause and wb46b-vars ─────────────────────────────────


def test_outside_a_conversation_the_step_fails_in_plain_words() -> None:
    out = asyncio.run(execute_workflow(_line(_MSG), {}, _services(False)))
    assert out.status == "failed" and out.paused_nodes == []
    assert "This step works only in a WhatsApp conversation." in str(out.error)


def test_a_conversation_pauses_and_a_message_clears_only_its_step() -> None:
    graph = _line(_MSG, _node("ask2", "wait_for_message"))
    first = asyncio.run(execute_workflow(graph, {}, _services(True)))
    assert first.status == "paused" and first.paused_nodes == ["ask"]
    second = asyncio.run(execute_workflow(
        graph, {}, _services(True), precomputed={"start": {}},
        received_messages={"ask": _IDS}))
    assert second.status == "paused" and second.paused_nodes == ["ask2"]
    assert second.node_results["ask"]["output"] == _IDS


def test_a_replayed_set_node_writes_its_variables_again() -> None:
    graph = _line(_node("keep", "set", {"assignments": {"step": "two"}}), _MSG,
                  _node("show", "set", {"assignments": {"seen": "{{vars.step}}"}}))
    out = asyncio.run(execute_workflow(
        graph, {}, _services(True), precomputed={"start": {}, "keep": {"step": "two"}},
        received_messages={"ask": _IDS}))
    assert out.status == "succeeded", out.error
    assert out.state["vars"] == {"step": "two", "seen": "two"}


# ── The key and the ids ─────────────────────────────────────────────────────


def test_the_key_is_made_only_for_a_version_with_the_step() -> None:
    with_step, plain = _line(_MSG), _line()
    made = conversation.for_start(with_step, "w1", {"chat_id": _CHAT}, {})
    assert made == conversation.Conversation(f"wa:w1:{_CHAT}", 30)
    assert conversation.for_start(plain, "w1", {"chat_id": _CHAT}, {}) is None
    for bad in (None, "", "not-an-id", {"a": 1}):
        assert conversation.for_start(with_step, "w1", {"chat_id": bad}, {}) is None


@pytest.mark.parametrize(("value", "minutes"), [
    (1, 1), (1440, 1440), (0, 30), (1441, 30), ("5", 30), (True, 30), (None, 30), (2.5, 30)])
def test_a_stored_idle_time_out_of_its_limits_reads_as_the_default(value, minutes) -> None:
    assert conversation.idle_minutes_of(value) == minutes


def test_the_ids_of_a_message_drop_each_other_key() -> None:
    assert conversation.message_ids({**_IDS, "text": "hello", "phone": "123"}) == _IDS
    assert conversation.message_ids({**_IDS, "chat_id": "hello"}) is None
    assert conversation.message_ids({"chat_id": _CHAT}) is None
    assert conversation.message_ids("x") is None


# ── wb46b-idle and wb46b-offer ──────────────────────────────────────────────


def _spec(**config: Any) -> Any:
    return crud.TriggerSpec(kind="event", config={"source": "whatsapp", **config})


@pytest.mark.parametrize("value", [0, 1441, "30", 2.5, True, None])
def test_a_save_refuses_a_bad_idle_time(value) -> None:
    with pytest.raises(HTTPException) as err:
        crud._validate_trigger_specs([_spec(idle_timeout_minutes=value)])
    assert err.value.status_code == 422


def test_a_save_takes_a_good_idle_time_and_only_on_whatsapp() -> None:
    crud._validate_trigger_specs([_spec(), _spec(idle_timeout_minutes=1),
                                  _spec(idle_timeout_minutes=1440)])
    with pytest.raises(HTTPException):
        crud._validate_trigger_specs([crud.TriggerSpec(
            kind="event", config={"source": "zoho", "idle_timeout_minutes": 5})])


def test_only_an_org_on_the_flag_gets_the_step(monkeypatch) -> None:
    org, other = str(uuid.uuid4()), str(uuid.uuid4())
    monkeypatch.setattr(get_settings(), "whatsapp_channel_events_orgs", org, raising=False)
    assert catalog.WAIT_FOR_MESSAGE_META in catalog.node_types_for(org)
    for off in (other, None):
        assert "wait_for_message" not in {m["type"] for m in catalog.node_types_for(off)}
    assert "wait_for_message" in catalog.UNOFFERED_NODE_TYPES & NODE_TYPES
    assert "wait_for_message" not in {m["type"] for m in catalog.NODE_TYPE_META}
