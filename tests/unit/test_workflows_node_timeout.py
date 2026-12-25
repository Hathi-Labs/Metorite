"""FO-60 (task 4474): a workflow node stops at its own timeout.

Spec: ``project-docs/specs/workflows_app.md`` §16.4 (FO-W3). Code:
``engine/handlers.node_timeout``, ``engine/graph._validate_timeout`` and
``engine/runner``. No database and no flag.

Mutations that these tests catch (R7): give the runner the ceiling again. Drop
the ceiling, the ``bool`` or the ``NO_OWN_TIMEOUT`` check. Trust a stored value
above the ceiling. Drop ``step_timeouts`` from the catalog. Change a ceiling and not the words of the Copilot.
"""
from __future__ import annotations

import asyncio
import contextlib
import time
from types import SimpleNamespace
from typing import Any

import pytest
from gateway.routes.workflows import catalog, copilot
from gateway.routes.workflows.engine import graph as g
from gateway.routes.workflows.engine.handlers import (
    NodeServices,
    node_ceiling,
    node_timeout,
)
from gateway.routes.workflows.engine.runner import execute_workflow


def _graph(ntype: str, config: dict[str, Any]) -> dict[str, Any]:
    return {
        "nodes": [
            {"id": "start", "type": "trigger", "data": {"label": "Start", "config": {}}},
            {"id": "step", "type": ntype, "data": {"label": "Step", "config": config}},
            {"id": "after", "type": "output", "data": {"label": "End", "config": {"value": "x"}}},
        ],
        "edges": [
            {"id": "e1", "source": "start", "target": "step"},
            {"id": "e2", "source": "step", "target": "after"},
        ],
    }


#: Typed by hand, so a changed ceiling is a choice and not an accident. A module
#: run stops itself at 10 s, before the 15 s of its node.
TOPS = {"agent": 600, "tool": 120, "module": 10}
BASE = {
    "agent": {"agent": "orchestrator", "message": "hi"},
    "tool": {"action": "x.read", "args": {}},
    "module": {"module_id": "m1"},
}


def _issues(ntype: str, config: dict[str, Any]) -> list[g.GraphIssue]:
    try:
        g.compile_graph(_graph(ntype, config))
    except g.GraphValidationError as exc:
        return exc.issues
    return []


def _run(config: dict[str, Any], secs: float) -> Any:
    async def tool(action: str, args: dict[str, Any], actor: str) -> dict[str, Any]:
        await asyncio.sleep(secs)
        return {"ok": True}

    async def other(*_: Any) -> Any:
        raise AssertionError("no such node")

    services = NodeServices(run_agent=other, run_tool=tool, get_module_code=other)
    return asyncio.run(execute_workflow(
        g.compile_graph(_graph("tool", {**BASE["tool"], **config})),
        trigger_payload={}, services=services))


def test_a_node_stops_at_its_own_timeout() -> None:
    began = time.monotonic()
    out = _run({"timeout_seconds": 1}, 30)
    assert time.monotonic() - began < 15
    assert out.status == "failed"
    assert out.node_results["step"] == {"status": "error", "error": "timed out after 1s"}
    assert out.node_results["after"]["status"] == "skipped"


def test_a_node_inside_its_timeout_ends_as_before() -> None:
    assert _run({"timeout_seconds": 20}, 0).status == "succeeded"
    assert _run({}, 0).status == "succeeded"


@pytest.mark.parametrize("ntype", sorted(BASE))
def test_publish_names_the_ceiling(ntype) -> None:
    top = TOPS[ntype]
    for good in (1, top, None):
        assert _issues(ntype, {**BASE[ntype], "timeout_seconds": good}) == [], good
    for bad in (0, -1, top + 1, 1.5, True, "30", "{{trigger.n}}", [1]):
        issues = _issues(ntype, {**BASE[ntype], "timeout_seconds": bad})
        assert [(i.code, i.node_id) for i in issues] == [("bad_timeout", "step")], bad
        assert f"from 1 to {top}" in issues[0].message


def test_a_type_with_no_row_uses_the_default_ceiling() -> None:
    assert node_ceiling("a_new_type") == 60
    assert node_timeout({"type": "a_new_type", "config": {"timeout_seconds": 59}}) == 59


@pytest.mark.parametrize("ntype", [
    "approval", "wait", "human_step", "wait_for_message", "studio_write", "channel_post"])
def test_a_gate_and_an_approved_step_take_no_timeout(ntype) -> None:
    words = [i.message for i in _issues(ntype, {"timeout_seconds": 5}) if i.code == "bad_timeout"]
    assert words == ["this step cannot have its own time limit"]


@pytest.mark.parametrize("bad", [0, 10_000, True, "5", None, [5]])
def test_a_stored_value_that_publish_refuses_reads_as_the_ceiling(bad) -> None:
    assert node_timeout({"type": "tool", "config": {"timeout_seconds": bad}}) == 120


@contextlib.asynccontextmanager
async def _no_rows(*_: Any):
    class _Db:
        async def execute(self, *_: Any) -> Any:
            return SimpleNamespace(fetchall=lambda: [])

    yield _Db()


def test_the_catalog_and_the_copilot_name_the_same_ceilings(monkeypatch) -> None:
    user = SimpleNamespace(organization_id=None)
    monkeypatch.setattr(catalog, "_tenant_session", _no_rows)
    assert asyncio.run(catalog.get_catalog(user=user))["step_timeouts"] == TOPS
    assert not set(catalog.TIMED_STEP_TYPES) & g.NO_OWN_TIMEOUT
    words = " ".join(copilot.__dict__[_prompt_name()].split())
    agent, tool, module = TOPS["agent"], TOPS["tool"], TOPS["module"]
    assert f"from 1 to {agent} (agent), {tool} (tool) or {module} (module)" in words


def _prompt_name() -> str:
    return next(k for k, v in vars(copilot).items()
                if isinstance(v, str) and "Graph rules" in v)
