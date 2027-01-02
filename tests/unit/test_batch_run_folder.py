"""Task 6895: the folder that a personal agent gets from each batch caller.

Spec: ``project-docs/specs/projects_ai_chat.md`` §21.16. Each run here goes through the
real ``executor.run_agent``, with the model call and the store stubbed. Each case names,
in its docstring, the mutation that turns it red (R7). Hermetic: no database, no model.
"""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from structlog.testing import capture_logs

# Resolved by name as fixtures, so ruff sees them as unused and as redefinitions.
from tests.unit.test_h201_run_context import _bind, batch  # noqa: F401
from tests.unit.test_h201_tenant_workdirs import _P, _S, disk  # noqa: F401

ALICE, BOB, ORG = "alice@acme.test", "bob@acme.test", "org-6895"
EVENT = "executor.personal_agent_without_member"
REPO = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.usefixtures("disk")


def _dir(instance: str, agent: str = _P) -> str:
    from acb_skills.agent_paths import agent_state_dir

    return str(agent_state_dir(agent, instance))


def _run(make: Any) -> list[dict[str, Any]]:
    """Run ``await make()`` and return the warnings of a run with no member."""
    with capture_logs() as logs:
        asyncio.run(make())
    return [line for line in logs if line["event"] == EVENT]


def _worked_in(batch: list[dict], instance: str, agent: str = _P) -> None:  # noqa: F811
    assert len(batch) == 1, "the agent did not run once"
    ctx = batch[0]["ctx"]
    assert (ctx["workspace_root"], ctx["instance"]) == (_dir(instance, agent), instance)


# ── /agent/run and /agent/run/async: the folder of the signed-in member ─────


async def _route(monkeypatch: Any, route: str, email: str, agent: str = _P,
                 **claim: Any) -> None:
    from fastapi import BackgroundTasks
    from gateway.routes import agent as ga

    async def _none(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(ga, "_guard_run_thread", _none)
    monkeypatch.setattr(ga, "assert_can_run_agent_in_session", _none)
    user: Any = SimpleNamespace(email=email, organization_id=ORG)
    req = ga.AgentRunRequest(agent=agent, payload={"message": "hi", **claim})
    if route == "run":
        await ga.run_agent_sync(req, user=user)
        return
    tasks = BackgroundTasks()
    await ga.run_agent_async(req, tasks, user=user)
    await tasks()


@pytest.mark.parametrize("route", ["run", "async"])
@pytest.mark.parametrize("claim", [{}, {"user_email": ALICE}, {"user_email": BOB}, {"user_id": BOB}],
                         ids=["none", "own", "other", "other-id"])
def test_an_api_run_works_in_the_folder_of_the_signed_in_member(
    batch, monkeypatch, route, claim,  # noqa: F811
) -> None:
    """Mutation: drop ``folder_member`` from one route -> red for "none" and "other"."""
    assert _run(lambda: _route(monkeypatch, route, ALICE, **claim)) == []
    _worked_in(batch, f"u:{ALICE}")


@pytest.mark.parametrize("route", ["run", "async"])
def test_an_api_run_of_a_shared_agent_keeps_the_folder_of_the_organization(
    batch, monkeypatch, route,  # noqa: F811
) -> None:
    """Mutation: key each agent by the member, or warn for a shared agent -> red."""
    assert _run(lambda: _route(monkeypatch, route, ALICE, agent=_S)) == []
    _worked_in(batch, f"o:{ORG}", _S)


@pytest.mark.parametrize("route", ["run", "async"])
def test_an_api_run_of_a_service_writes_the_warning(batch, monkeypatch, route) -> None:  # noqa: F811
    """A service caller has no person. Mutation: pass the raw ``user.email`` -> no change
    here, and drop the warning -> red."""
    warned = _run(lambda: _route(monkeypatch, route, "system:internal"))
    assert [w["agent"] for w in warned] == [_P]
    _worked_in(batch, f"o:{ORG}")


def test_the_folder_member_opens_no_team_folder() -> None:
    """Mutation: use ``folder_member`` for each kind of agent -> red."""
    from orchestrator.executor import _own_instance

    team = {"name": "x", "sharing": {"instancing": "team", "team": "sales"}}
    assert _own_instance(team, _P, "", {}, ALICE) == ""
    assert _own_instance(team, _P, ALICE, {}) == "t:sales"


def test_the_folder_member_is_not_the_member_of_the_run(batch, monkeypatch) -> None:  # noqa: F811
    """The member of the run opens approvals and tools, so the folder must not set it.
    Mutation: write ``folder_member`` into ``_run_actor`` -> red."""
    _run(lambda: _route(monkeypatch, "run", ALICE))
    assert batch[0]["ctx"]["member"] == ""


# ── Workflow and webhook: the folder of the organization, and one warning ───


def test_a_workflow_step_keeps_the_folder_of_the_organization(batch, monkeypatch) -> None:  # noqa: F811
    """The member who pays is not the member who works. Mutation: key the folder by
    ``session_user`` -> red. Mutation: drop the warning -> red."""
    from gateway.routes.workflows import service

    async def _payer(_workflow_id: str) -> str:
        return ALICE

    monkeypatch.setattr(service, "_workflow_billing_member", _payer)
    monkeypatch.setattr(service, "_refuse_retired_agent", lambda _agent: None)
    warned = _run(lambda: service._agent_runner("wf-1", ORG)(_P, "hi", None))
    assert [(w["agent"], w["source"], w["log_level"]) for w in warned] == [
        (_P, "workflow", "warning")]
    _worked_in(batch, f"o:{ORG}")


@pytest.mark.parametrize("member", [BOB, ""])
def test_a_workflow_that_a_chat_started_is_a_delegation_of_the_chat(
    batch, monkeypatch, member,  # noqa: F811
) -> None:
    """Before the first pause, the run copies the context of the chat. So the step works for the
    member of the chat, and keeps ``no_egress``. Mutation: clear the context of the chat
    in the step, or key the folder by the payer -> red."""
    from acb_skills.egress import NO_EGRESS_KEY
    from acb_skills.write_artifact import derive_artifact_context
    from gateway.routes.workflows import service
    from gateway.routes.workflows.engine.handlers import NodeExecutionError

    async def _payer(_workflow_id: str) -> str:
        return ALICE

    monkeypatch.setattr(service, "_workflow_billing_member", _payer)
    monkeypatch.setattr(service, "_refuse_retired_agent", lambda _agent: None)

    async def _go() -> None:
        _bind("sid-c", "/ws/chat", f"o:{ORG}", member=member)
        derive_artifact_context(**{NO_EGRESS_KEY: True})
        await asyncio.get_running_loop().create_task(
            service._agent_runner("wf-1", ORG)(_P, "hi", None))

    if not member:
        with pytest.raises(NodeExecutionError, match="no member"):
            _run(_go)
        assert batch == []
        return
    assert _run(_go) == []
    _worked_in(batch, f"u:{BOB}")
    assert batch[0]["ctx"].get(NO_EGRESS_KEY) is True


def test_a_webhook_keeps_the_folder_of_the_organization(batch) -> None:  # noqa: F811
    """The sender proves no person, so its claim names no folder. Mutation: keep the
    claim of the body -> red. Mutation: drop the warning -> red."""
    from gateway.routes.agent import _webhook_run_payload
    from orchestrator import executor

    payload = _webhook_run_payload("s" * 90, "deal.won", {"user_email": ALICE, "user_id": BOB})
    warned = _run(lambda: executor.run_agent(_P, payload, run_id="r-h", organization_id=ORG))
    assert [w["source"] for w in warned] == ["s" * 40], "the source must be short"
    assert ALICE not in str(warned) and BOB not in str(warned)
    _worked_in(batch, f"o:{ORG}")


# ── Task dispatch and the delegated callers ─────────────────────────────────


@pytest.mark.parametrize(("member", "key", "warnings"), [(ALICE, f"u:{ALICE}", 0), ("", f"o:{ORG}", 1)])
def test_a_dispatched_task_works_for_the_assigner(batch, member, key, warnings) -> None:  # noqa: F811
    """Mutation: leave the member out of ``run_payload`` -> red."""
    from gateway.routes.projects.agent_dispatch import run_payload
    from orchestrator import executor

    warned = _run(lambda: executor.run_agent(
        _P, run_payload("do it", member), organization_id=ORG, session_user=member or None))
    assert len(warned) == warnings
    _worked_in(batch, key)


def test_a_mail_consult_works_for_the_member_who_drafts(batch) -> None:  # noqa: F811
    """Mutation: bind no member in ``_consult_no_egress`` -> the run is refused, red."""
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.email.automation import drafting

    async def _go() -> None:
        token = bind_tenant(ORG)
        try:
            await drafting._run_consult(_P, "who is this?", ALICE)
        finally:
            release_tenant(token)

    assert _run(_go) == []
    _worked_in(batch, f"u:{ALICE}")


@pytest.mark.parametrize("parent", ["", ALICE])
def test_a_delegated_run_reads_the_parent_and_not_the_folder_member(batch, parent) -> None:  # noqa: F811
    """``folder_member`` opens no folder for a delegation. Mutation: read it on the
    delegated branch too -> red."""
    from orchestrator import executor

    async def _go() -> None:
        _bind("sid-p", "/ws/parent", f"o:{ORG}", member=parent)
        await executor.run_agent(_P, {"message": "x"}, run_id="r-d", organization_id=ORG,
                                 folder_member=BOB)

    if parent:
        assert _run(_go) == []
        _worked_in(batch, f"u:{ALICE}")
        return
    with pytest.raises(executor.AgentRunError, match="no member"):
        _run(_go)
    assert batch == []


def test_a_stream_run_with_no_member_writes_the_warning(disk, batch) -> None:  # noqa: F811
    """Mutation: resolve the key on the stream path with no warning -> red."""
    from orchestrator import executor

    async def _go() -> None:
        async for _line in executor.run_agent_stream(
            _P, {"message": "hi"}, run_id="r-s", thread_id="t-6895", organization_id=ORG,
        ):
            pass

    assert [w["agent"] for w in _run(_go)] == [_P]


# ── The list of the callers ─────────────────────────────────────────────────

#: Each module that imports the batch runner, and the folder of a personal agent there.
#: A new caller decides its folder, gets a case above, and then joins this list.
CALLERS = {
    "apps/services/gateway/gateway/jobs/headless_turn.py": "delegated: `worker` is shared",
    "apps/services/gateway/gateway/routes/agent.py": "API: session member. Webhook: organization",
    "apps/services/gateway/gateway/routes/email/automation/drafting.py": "delegated: drafter",
    "apps/services/gateway/gateway/routes/projects/agent_dispatch.py": "the assigner",
    "apps/services/gateway/gateway/routes/team_chats/tag_run.py": "delegated: `worker` is shared",
    "apps/services/gateway/gateway/routes/whatsapp_channel/bot_run.py": "the linked member",
    "apps/services/gateway/gateway/routes/workflows/service.py": "organization, or the chat until a pause",
    "apps/services/orchestrator/orchestrator/agents.py": "delegated: member of the parent",
    "apps/services/orchestrator/orchestrator/consult.py": "delegated: the named member",
    "packages/acb_skills/acb_skills/agent_tools.py": "delegated: member of the parent",
}


def _executor_names(source: str) -> set[str]:
    """The names that *source* gives to the executor module."""
    names = {"executor"}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import | ast.ImportFrom):
            names |= {a.asname for a in node.names
                      if a.asname and a.name.split(".")[-1] == "executor"}
    return names


def test_each_batch_caller_is_on_the_list() -> None:
    """The list holds each module outside the executor that imports ``run_agent``, and
    each one that reads it from the module. Mutation: add either one -> red."""
    found = set()
    for root in ("apps", "packages"):
        for path in (REPO / root).rglob("*.py"):
            rel = path.relative_to(REPO).as_posix()
            if "/tests/" in rel or "node_modules" in rel or "/.venv/" in rel:
                continue
            source = path.read_text(encoding="utf-8-sig")
            if "run_agent" not in source or "executor" not in source:
                continue
            for node in ast.walk(ast.parse(source)):
                if (isinstance(node, ast.ImportFrom)
                        and str(node.module or "").endswith("executor")
                        and any(a.name == "run_agent" for a in node.names)):
                    found.add(rel)
                if (isinstance(node, ast.Attribute) and node.attr == "run_agent"
                        and isinstance(node.value, ast.Name | ast.Attribute)
                        and ast.unparse(node.value).split(".")[-1] in _executor_names(source)):
                    found.add(rel)
    assert found == set(CALLERS)
