"""R8: a spawn worker of org A never reaches a connection of org B (API-10c-S).

Task 5435. Spec: ``project-docs/specs/api_connections.md`` §2.4 and the
API-10c-S row of §5. The worker step is ``_tool_injection._inject_job_api_tools``.
It asks the one gate of the API tools, and ``api_tools.attach`` reads the
connections in the real tenant session under FORCE RLS, as the
NON-privileged role of the phase-4 rehearsal. The store and the tenant
session are real. Only the wire and Redis are fakes (``_api_call_fakes``).

What it proves:

- a worker of a member of org A, whose job names ``api_read``, attaches no
  API tool when only org B holds the connection, and its ``api_read`` gives
  the one "not found" text with no request sent;
- the control: the worker of a member of org B attaches ``api_read`` and
  reads org B's row with org B's token.

Mutation table.

| # | Mutation | Test that fails |
|---|---|---|
| W1 | ``chat_connections`` or ``_resolve`` reads the row in a session of another org | ``test_a_worker_of_org_a_never_reaches_a_connection_of_org_b`` |
| W2 | ``_inject_job_api_tools`` takes the org of the job and not of the run | ``test_a_worker_of_org_a_never_reaches_a_connection_of_org_b`` |
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("gateway.routes.api_connections", reason="gateway not installed")

from tests.unit import _api_call_fakes as f
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_api_connections_r8 import _app_dsn, _seed, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


async def test_a_worker_of_org_a_never_reaches_a_connection_of_org_b(ns, monkeypatch) -> None:  # noqa: F811
    from acb_auth import build_access
    from acb_common import bind_run_context, clear_run_context, get_settings
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills import subagent_contract as sc
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
    from orchestrator import _maf_mcp, api_tools
    from orchestrator._tool_injection import _inject_job_api_tools

    from tests.unit._maf_mcp_fakes import native_agent

    monkeypatch.setattr(get_settings(), "api_chat_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "connected_systems_orgs", "*", raising=False)
    await _seed(ns, ns.org_b, f.credential(f.S_ACCESS_B, f.S_REFRESH_B, books_org=f.BOOKS_ORG_B))
    has = build_access(f.ADMIN_PERMS).has

    def _authz(service: str) -> bool:
        return has(f"integrations:use:{service}")

    _authz.has_permission = has  # type: ignore[attr-defined]

    async def _as(org: str, member: str) -> SimpleNamespace:
        token = bind_tenant(org)
        bind_run_context(user=member, member_verified=True)
        try:
            async with tenant_engine_scope(_app_dsn(ns)):
                with artifact_context_scope():
                    bind_artifact_context(run_id=f"run-{org}", agent_name=sc.WORKER_NAME)
                    sc.bind_job(sc.Job(number=1, job="Count the invoices.",
                                       tools=(api_tools.READ_TOOL,), tier="fast"))
                    agent = native_agent()
                    held = await _inject_job_api_tools(
                        [agent], sc.WORKER_NAME, frozenset(), organization_id=org,
                        is_authorized=_authz, batch_thread=False, no_egress=False)
                # The read of a worker of this org, through the gate.
                read = api_tools.build_tools(
                    api_tools.Binding(org=org, member=member, has=has))[2]
                gate = _maf_mcp.McpPermissionGate(tools=[], member_present=True, api_tools=[
                    _maf_mcp.ApiTool(function=read, hints=dict(api_tools.READ_HINTS),
                                     ops={"zoho_books": frozenset({"list_invoices"})})])
                ctx = SimpleNamespace(function=read, result=None, arguments={
                    "connection": "zoho_books", "op": "list_invoices", "args": {}})

                async def _run() -> None:
                    ctx.result = await read.func(**ctx.arguments)

                await gate.process(ctx, _run)
                names = {getattr(t, "name", "") for t in agent.default_options.get("tools") or []}
                return SimpleNamespace(held=held, names=names, answer=str(ctx.result))
        finally:
            clear_run_context()
            release_tenant(token)

    a: Any = await _as(ns.org_a, f.ADMIN)
    assert a.held == frozenset() and not set(api_tools.TOOL_NAMES) & a.names
    assert a.answer == api_tools.NOT_FOUND_TEXT
    assert ns.wire.sent == []
    # The control: a worker of a member of org B reads org B's row.
    b: Any = await _as(ns.org_b, "admin-b@api3.test")
    assert b.held == {api_tools.READ_TOOL} and api_tools.READ_TOOL in b.names
    assert "invoice_id" in b.answer
    (sent,) = ns.wire.sent
    assert sent.headers["Authorization"].endswith(f.S_ACCESS_B)
