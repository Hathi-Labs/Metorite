"""F13 (workflows as agent tools) + the write-without-approval publish gate.

The orchestrator's workflow tool trio runs against monkeypatched service
helpers (no Postgres); the gate tests exercise the validator context that
publish/validate/copilot all pass.

🔧 **RE-CUT 2026-08-25 (D52 repair round 1, board WS-39 S1).**
`test_destructive_registry_names_clickup_write` asserted
``"clickup.create_task" in destructive_action_names()``. D52 deleted that
`WorkflowToolSpec` — it was the registry's ONLY `destructive=True` entry — so
the case had been RED on this branch since the excision. It is replaced by a
test of the helper's DERIVATION (does it read `spec.destructive`?), which is
what actually needs fencing and which outlives any particular tool. The claim
about the registry's current CONTENTS lives in
`tests/unit/test_no_task_provider_connectors.py::
test_the_workflow_registry_has_no_destructive_tool` — a tripwire, expected to
go red when the next destructive tool lands.

⚠️ The three gate tests below were never affected: `validate_graph` takes
`destructive_actions` as an ARGUMENT, so their action name is an arbitrary
string the validator never resolves. It has been renamed off the retired tool
so the file stops implying that tool exists.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from gateway.routes.workflows.engine.graph import validate_graph
from gateway.routes.workflows.tools import destructive_action_names
from orchestrator import workflow_tools

# ── The publish gate ────────────────────────────────────────────────────────


def _node(nid: str, ntype: str, config: dict | None = None) -> dict:
    return {
        "id": nid,
        "type": ntype,
        "position": {"x": 0, "y": 0},
        "data": {"label": nid, "config": config or {}},
    }


def _edge(src: str, tgt: str) -> dict:
    return {"id": f"{src}->{tgt}", "source": src, "target": tgt}


def _write_graph(with_approval: bool) -> dict:
    nodes = [
        _node("start", "trigger"),
        _node("write", "tool", {"action": "demo.write", "args": {}}),
    ]
    edges = [_edge("start", "write")]
    if with_approval:
        nodes.insert(1, _node("gate", "approval", {}))
        edges = [_edge("start", "gate"), _edge("gate", "write")]
    return {"nodes": nodes, "edges": edges}


def test_destructive_names_are_derived_from_the_specs_own_flag() -> None:
    """`destructive_action_names()` reads `spec.destructive`, not a hand-kept
    list — proven by REGISTERING one of each and watching the answer follow.

    That derivation is what the publish gate's refusal set depends on. Asserting
    a particular tool's presence (as this case did for `clickup.create_task`
    until D52 deleted it) fences the catalog, not the helper — and goes red the
    day the catalog legitimately changes.
    """
    from gateway.routes.workflows import tools as wf_tools

    before = destructive_action_names()
    added = []
    for action, destructive in (("demo.write", True), ("demo.read", False)):
        wf_tools.register_tool(wf_tools.WorkflowToolSpec(
            action=action, label=action, description="", integration=None,
            read_only=not destructive, destructive=destructive,
            open_world=False,
        ))
        added.append(action)
    try:
        names = destructive_action_names()
        assert "demo.write" in names
        assert "demo.read" not in names
    finally:
        for action in added:
            wf_tools._TOOL_REGISTRY.pop(action, None)
    assert destructive_action_names() == before


def test_write_without_approval_blocks() -> None:
    issues = validate_graph(
        _write_graph(with_approval=False),
        destructive_actions={"demo.write"},
    )
    assert any(i.code == "write_without_approval" and i.node_id == "write" for i in issues)


def test_write_with_approval_upstream_passes() -> None:
    issues = validate_graph(
        _write_graph(with_approval=True),
        destructive_actions={"demo.write"},
    )
    assert not any(i.code == "write_without_approval" for i in issues)


def test_gate_is_context_gated_not_structural() -> None:
    """Without the context (editor badges pre-catalog), the gate stays quiet."""
    issues = validate_graph(_write_graph(with_approval=False))
    assert not any(i.code == "write_without_approval" for i in issues)


# ── Workflow tools (orchestrator side) ──────────────────────────────────────


#: The org these hermetic tests bind as the run's tenant. The real binding
#: and the real service under FORCE RLS: ``test_workflows_tool_rls_r8.py``.
_ORG = "00000000-0000-0000-0000-00000000f13a"
_MEMBER = "ana@acme.test"


@pytest.fixture
def bound_org():
    """Bind the run's tenant the way ``run_agent_stream`` binds it."""
    from acb_common import bind_run_context, clear_run_context
    from acb_common.db import bind_tenant, release_tenant

    token = bind_tenant(_ORG)
    bind_run_context(user=_MEMBER, member_verified=True)
    try:
        yield _ORG
    finally:
        clear_run_context()
        release_tenant(token)


@pytest.fixture
def approved(monkeypatch) -> list[dict]:
    """The member says yes to each card (task 6820). Each card is recorded.
    The real card: ``test_run_workflow_card.py``."""
    from acb_skills import ask_tools

    cards: list[dict] = []

    async def _yes(title, detail="", context="", **kw):
        cards.append({"title": title, "context": context, **kw})
        return True

    monkeypatch.setattr(ask_tools, "request_confirmation", _yes)
    return cards


def _patch_service(monkeypatch, **overrides) -> dict:
    """Monkeypatch the gateway service helpers workflow_tools calls."""
    import gateway.routes.workflows.service as svc

    calls: dict = {"run": [], "summary": [], "orgs": []}

    async def list_published_workflows(*, organization_id):
        calls["orgs"].append(organization_id)
        return [{"id": "w1", "name": "Lead intake", "description": "…", "version": 3}]

    async def check_published_workflow(ref, *, organization_id):
        calls["orgs"].append(organization_id)
        if ref == "ghost":
            return {"error": "no published workflow named or with id 'ghost'"}
        return {"workflow_id": "w1", "workflow_name": "Lead intake", "version": 3}

    async def run_published_workflow(
        ref, payload, *, started_by, organization_id, expected_version=None,
    ):
        calls["orgs"].append(organization_id)
        calls["run"].append((ref, payload, started_by, expected_version))
        return {"run_id": "r1", "workflow_id": "w1", "workflow_name": "Lead intake", "version": 3}

    summaries = overrides.get(
        "summaries",
        [
            {
                "run_id": "r1",
                "workflow_name": "Lead intake",
                "status": "succeeded",
                "error": None,
                "output": ["done"],
            }
        ],
    )

    async def run_summary(run_id, *, organization_id, reader):
        calls["orgs"].append(organization_id)
        calls["summary"].append(run_id)
        return summaries[min(len(calls["summary"]) - 1, len(summaries) - 1)]

    monkeypatch.setattr(svc, "list_published_workflows", list_published_workflows)
    monkeypatch.setattr(svc, "check_published_workflow", check_published_workflow)
    monkeypatch.setattr(svc, "run_published_workflow", run_published_workflow)
    monkeypatch.setattr(svc, "run_summary", run_summary)
    return calls


def test_list_workflows_tool(monkeypatch, bound_org) -> None:
    calls = _patch_service(monkeypatch)
    out = asyncio.run(workflow_tools.list_workflows())
    assert "Lead intake" in out and json.loads(out)[0]["id"] == "w1"
    assert calls["orgs"] == [bound_org]


def test_run_workflow_fire_and_forget(monkeypatch, bound_org, approved) -> None:
    calls = _patch_service(monkeypatch)
    out = asyncio.run(workflow_tools.run_workflow("Lead intake", '{"body": "x"}'))
    assert "run_id=r1" in out
    assert calls["run"] == [("w1", {"body": "x"}, "agent-tool", 3)]
    assert calls["summary"] == []  # no wait → no polling
    assert calls["orgs"] == [bound_org, bound_org]
    assert [c["responder"] for c in approved] == [_MEMBER]


def test_run_workflow_waits_and_reports_output(monkeypatch, bound_org, approved) -> None:
    calls = _patch_service(monkeypatch)
    out = asyncio.run(workflow_tools.run_workflow("Lead intake", "{}", wait_seconds=5))
    assert "succeeded" in out and "done" in out
    assert set(calls["orgs"]) == {bound_org}


def test_the_trio_refuses_with_no_bound_org(monkeypatch) -> None:
    """No run binding: each tool says so and calls no service at all."""
    calls = _patch_service(monkeypatch)
    assert asyncio.run(workflow_tools.list_workflows()) == workflow_tools.NO_ORG
    assert asyncio.run(workflow_tools.run_workflow("Lead intake")) == workflow_tools.NO_ORG
    assert asyncio.run(workflow_tools.get_workflow_run("r1")) == workflow_tools.NO_ORG
    assert calls == {"run": [], "summary": [], "orgs": []}


def test_run_workflow_reports_paused_as_waiting_for_inbox(monkeypatch, bound_org, approved) -> None:
    """The first read comes before the pause row, so it has no reason. The tool
    reads again and names the inbox (task 6756)."""
    paused = {
        "run_id": "r1",
        "workflow_name": "Lead intake",
        "status": "paused",
        "error": None,
        "output": None,
    }
    monkeypatch.setattr(workflow_tools, "_POLL_INTERVAL_SECONDS", 0.01)
    _patch_service(
        monkeypatch,
        summaries=[{**paused, "waits_for": None}, {**paused, "waits_for": "approval"}],
    )
    out = asyncio.run(workflow_tools.run_workflow("Lead intake", "{}", wait_seconds=5))
    assert "paused" in out and "approvals inbox" in out


def test_a_failed_safe_test_ends_the_wait_and_says_why_it_shows_no_error(
    monkeypatch, bound_org,
) -> None:
    """FO-61b: ``run_summary`` gives no error for a safe test, so the loop ends on the status."""
    from gateway.routes.workflows.service import SAFE_TEST_NOTE

    row = {"run_id": "r1", "workflow_name": "Lead intake", "error": None, "output": None,
           "note": SAFE_TEST_NOTE}
    monkeypatch.setattr(workflow_tools, "_POLL_INTERVAL_SECONDS", 0.01)
    calls = _patch_service(
        monkeypatch, summaries=[{**row, "status": "running"}, {**row, "status": "failed"}])
    out = asyncio.run(workflow_tools._wait_and_report("r1", 5, bound_org))
    assert len(calls["summary"]) == 2
    assert "failed" in out and SAFE_TEST_NOTE in out and "Error:" not in out


def test_run_workflow_bad_payload_and_unknown_ref(monkeypatch, bound_org, approved) -> None:
    calls = _patch_service(monkeypatch)
    assert "not valid JSON" in asyncio.run(workflow_tools.run_workflow("Lead intake", "{nope"))
    assert "Could not start" in asyncio.run(workflow_tools.run_workflow("ghost", "{}"))
    assert calls["run"] == [] and approved == []


def test_load_workflow_tools_returns_trio_with_annotations() -> None:
    from acb_skills.tool_annotations import TOOL_ANNOTATIONS

    tools = workflow_tools.load_workflow_tools("triage")
    names = {t.__name__ for t in tools}
    assert names == {"list_workflows", "run_workflow", "get_workflow_run"}
    assert TOOL_ANNOTATIONS["list_workflows"]["read_only"] is True
    assert TOOL_ANNOTATIONS["run_workflow"]["destructive"] is False


def test_a_fault_in_the_reader_names_nobody_and_logs_the_class_only(monkeypatch) -> None:
    """SHARE-1e: fail closed, with one line that holds no address."""
    from orchestrator import executor

    lines: list = []

    def dies():
        raise RuntimeError("member x@a.test")

    monkeypatch.setattr(executor, "run_is_solo", dies)
    monkeypatch.setattr(workflow_tools._log, "warning", lambda ev, **kw: lines.append((ev, kw)))
    assert workflow_tools._run_reader() == ""
    assert lines == [("workflow_tools.run_reader_failed", {"error": "RuntimeError"})]
