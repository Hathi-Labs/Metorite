"""FO-61a (task 4475): a safe test runs the data steps only and never pauses.

Spec: ``project-docs/specs/workflows_app.md`` §16.5. Code: ``engine/safe.py``,
``engine/runner.py`` and ``service._execute_run``. No database and no flag.
The door is in ``test_workflows_safe_test_r8.py``.

Mutations that these tests catch (R7): add a type that acts to
``SAFE_RUN_TYPES``. Move the stand-in below the pause check, or drop it. Leave
one seam of ``safe_services`` live. Hand a safe run the live services.
"""
from __future__ import annotations

import asyncio
import dataclasses
from typing import Any

import pytest
from gateway.routes.workflows import service
from gateway.routes.workflows.engine import safe
from gateway.routes.workflows.engine.graph import GATE_TYPES, NODE_TYPES
from gateway.routes.workflows.engine.handlers import NodeExecutionError, NodeServices
from gateway.routes.workflows.engine.runner import RunOutcome, execute_workflow

#: Typed by hand: a new type that runs in a safe test is a choice, never an accident.
DATA_STEPS = {"trigger", "condition", "set", "output"}
#: A type that no slice made yet. It must not run either.
LATER = "sends_a_fax"
SEAMS = ("run_agent", "run_tool", "update_task", "run_lifecycle_sweep", "studio_write",
         "channel_post", "get_module_code")
CONFIG: dict[str, dict[str, Any]] = {
    "agent": {"agent": "orchestrator", "message": "hi"},
    "tool": {"action": "http.request", "args": {"url": "https://example.com"}},
    "wait": {"seconds": 3600},
    "module": {"module_id": "m1"},
    "pm_task": {"task_id": "t1", "fields": {"title": "x"}},
}


def _blocks(ntype: str, config: dict[str, Any]) -> dict[str, Any]:
    return {
        "entry": "start",
        "blocks": [
            {"id": "start", "type": "trigger", "config": {}},
            {"id": "step", "type": ntype, "config": config},
            {"id": "after", "type": "output", "config": {"value": "{{trigger.name}}"}},
        ],
        "connections": [{"source": "start", "target": "step"},
                        {"source": "step", "target": "after"}],
    }


def _live(calls: list[str], **extra: Any) -> NodeServices:
    """Services whose seams are LIVE, so only the gate of the runner holds."""
    def seam(name: str) -> Any:
        async def call(*_: Any, **__: Any) -> dict[str, Any]:
            calls.append(name)
            return {}
        return call

    return NodeServices(safe=True, **{n: seam(n) for n in SEAMS}, **extra)


def _walk(graph: dict[str, Any], services: NodeServices) -> RunOutcome:
    return asyncio.run(execute_workflow(graph, {"name": "Asha"}, services))


def test_the_list_names_what_runs() -> None:
    assert safe.SAFE_RUN_TYPES == DATA_STEPS
    assert not safe.SAFE_RUN_TYPES & GATE_TYPES


@pytest.mark.parametrize("conversation", [False, True])
@pytest.mark.parametrize("ntype", [*sorted(NODE_TYPES - DATA_STEPS), LATER])
def test_a_step_that_acts_gives_a_stand_in_and_never_pauses(
    ntype: str, conversation: bool,
) -> None:
    calls: list[str] = []
    out = _walk(_blocks(ntype, CONFIG.get(ntype, {})), _live(calls, conversation=conversation))
    assert calls == []
    assert (out.status, out.paused_nodes, out.wait_until) == ("succeeded", [], {})
    want = {"approved": True, "test_stub": True} if ntype == "approval" else {"test_stub": True}
    assert out.node_results["step"]["output"] == want
    # Task 6794: the mark of the result, which no input of a run can write.
    assert out.node_results["step"]["stand_in"] is True
    assert [k for k, v in out.node_results.items() if "stand_in" in v] == ["step"]
    assert out.outputs == ["Asha"]  # the walk went on, with the real input


def test_the_data_steps_run_for_real() -> None:
    graph = {
        "entry": "start",
        "blocks": [
            {"id": "start", "type": "trigger", "config": {}},
            {"id": "keep", "type": "set", "config": {"assignments": {"who": "{{trigger.name}}"}}},
            {"id": "ask", "type": "condition",
             "config": {"left": "{{vars.who}}", "op": "equals", "right": "Asha"}},
            {"id": "yes", "type": "output", "config": {"value": "yes {{vars.who}}"}},
            {"id": "no", "type": "output", "config": {"value": "no"}},
        ],
        "connections": [
            {"source": "start", "target": "keep"}, {"source": "keep", "target": "ask"},
            {"source": "ask", "target": "yes", "handle": "true"},
            {"source": "ask", "target": "no", "handle": "false"}],
    }
    out = _walk(graph, _live([]))
    assert (out.status, out.outputs) == ("succeeded", ["yes Asha"])
    assert out.node_results["no"]["status"] == "skipped"


def _on_agent(op: str, right: Any, left: str = "{{step.result}}") -> dict[str, Any]:
    graph = _blocks("agent", CONFIG["agent"])
    graph["blocks"][2] = {"id": "after", "type": "condition",
                          "config": {"left": left, "op": op, "right": right}}
    return graph


def test_a_step_that_read_a_stand_in_says_so() -> None:
    """No data decided the branch, so a green run must not read as a proof."""
    out = _walk(_on_agent("not_empty", None), _live([]))
    assert out.status == "succeeded"
    assert out.node_results["after"]["no_data_from"] == ["step"]
    assert "no_data_from" not in out.node_results["step"]
    out = _walk(_on_agent("gt", 5), _live([]))
    assert (out.status, out.node_results["after"]["no_data_from"]) == ("failed", ["step"])


def test_a_read_of_a_whole_stand_in_is_no_data_too() -> None:
    out = _walk(_on_agent("not_empty", None, "{{step}}"), _live([]))
    assert out.node_results["after"]["no_data_from"] == ["step"]


def test_an_input_that_holds_the_mark_is_no_stand_in() -> None:
    graph = _blocks("set", {})
    graph["blocks"][2]["config"] = {"value": "{{trigger.gone}}"}
    out = asyncio.run(execute_workflow(graph, {"test_stub": True}, _live([])))
    assert "no_data_from" not in out.node_results["after"]
    assert [k for k, v in out.node_results.items() if "stand_in" in v] == []


def test_a_step_with_its_data_has_no_mark() -> None:
    out = _walk(_blocks("agent", CONFIG["agent"]), _live([]))  # it reads the trigger
    assert "no_data_from" not in out.node_results["after"]
    graph = _blocks("approval", {})
    graph["blocks"][2]["config"] = {"value": "{{step.approved}}"}
    out = _walk(graph, _live([]))
    assert out.outputs == [True]
    assert "no_data_from" not in out.node_results["after"]
    # A real run never gets the mark, also when a reference finds no value.
    real = _on_agent("not_empty", None)
    out = _walk(real, dataclasses.replace(_live([]), safe=False))
    assert "no_data_from" not in out.node_results["after"]


def test_a_real_run_still_acts() -> None:
    calls: list[str] = []
    services = dataclasses.replace(_live(calls), safe=False)
    assert _walk(_blocks("tool", CONFIG["tool"]), services).status == "succeeded"
    assert calls == ["run_tool"]


def test_each_seam_that_acts_is_closed() -> None:
    """A miss in the gate of the runner then fails the step and sends nothing."""
    services = safe.safe_services("workflow:x", "org-1")
    assert services.safe and services.organization_id == "org-1"
    seams = {f.name for f in dataclasses.fields(services)
             if callable(getattr(services, f.name))}
    assert seams == set(SEAMS)
    for name in sorted(seams):
        with pytest.raises(NodeExecutionError):
            asyncio.run(getattr(services, name)("a", "b", "c"))


@pytest.mark.parametrize("mode", [safe.RUN_MODE_SAFE, None])
def test_a_safe_run_never_gets_the_live_services(
    monkeypatch: pytest.MonkeyPatch, mode: str | None,
) -> None:
    """The wiring of ``service._execute_run``."""
    got: list[NodeServices] = []
    live = _live([])
    live.safe = False

    async def walk(_graph: Any, _payload: Any, services: NodeServices, **_: Any) -> RunOutcome:
        got.append(services)
        return RunOutcome(status="succeeded", state={}, node_results={}, outputs=[])

    async def nothing(*_: Any, **__: Any) -> None:
        return None

    monkeypatch.setattr(service, "execute_workflow", walk)
    monkeypatch.setattr(service, "build_node_services", lambda *_, **__: live)
    monkeypatch.setattr(service, "_finish_run", nothing)
    monkeypatch.setattr(service, "_workflow_billing_member", nothing)
    asyncio.run(service._execute_run(
        run_id="r1", workflow_id="w1", workflow_name="W", serialized=_blocks("set", {}),
        trigger_payload={}, variables={}, started_by="a@b.test", trigger_kind="manual",
        test_run=True, run_mode=mode))
    assert (got[0] is live) is (mode is None)
    assert got[0].safe is (mode is not None)
