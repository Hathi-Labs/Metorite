"""R8: the grant read of the API chat attach against a real Postgres (API-4).

Spec: ``project-docs/specs/api_connections.md`` §2.4 and §2.8. The read is
``gateway/routes/api_connections.py::allowed_connections``. The rows sit in
``integration_connections`` under FORCE RLS, and the suite connects as the
NON-privileged role of the phase-4 rehearsal. The store and the tenant session
are real. The tokens are sentinels, and no request leaves the box.

What it proves:

- the attach of a run of org A lists org A's connection, and a run of org B
  lists nothing, on one database at one time;
- a member without ``integrations:manage`` lists nothing (the admin grant);
- the list holds public facts only: no token, no host and no URL;
- the attach step over the real read gives the tools to org A's admin only.
"""

from __future__ import annotations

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


def _has(perms: list[str]) -> Any:
    from acb_auth import build_access

    return build_access(perms).has


async def test_each_org_lists_only_its_own_connection(ns) -> None:  # noqa: F811
    from gateway.routes import api_connections as routes

    await _seed(ns, ns.org_a, f.credential())
    async with tenant_engine_scope(_app_dsn(ns)):
        a = await routes.allowed_connections(ns.org_a, _has(f.ADMIN_PERMS))
        b = await routes.allowed_connections(ns.org_b, _has(f.ADMIN_PERMS))
        member = await routes.allowed_connections(ns.org_a, _has(f.MEMBER_PERMS))
    assert [x.name for x in a] == ["zoho_books"] and b == [] and member == []
    assert a[0].tier == routes.TIER_T1 and "list_invoices" in a[0].ops
    shown = repr(a)
    for value in (*f.SENTINELS, "zohoapis", "https://"):
        assert value not in shown, value


async def test_the_attach_over_the_real_read_gives_org_a_s_admin_the_tools(ns) -> None:  # noqa: F811
    from acb_skills import api_tools, server_brief
    from orchestrator import _tool_injection as ti

    from tests.unit._maf_mcp_fakes import native_agent

    await _seed(ns, ns.org_a, f.credential())

    def _authorizer(perms: list[str]) -> Any:
        def _authorized(service: str) -> bool:
            return _has(perms)(f"integrations:use:{service}")

        _authorized.has_permission = _has(perms)  # type: ignore[attr-defined]
        return _authorized

    got: dict[str, list[str]] = {}
    try:
        async with tenant_engine_scope(_app_dsn(ns)):
            for label, org, perms in (("a-admin", ns.org_a, f.ADMIN_PERMS),
                                      ("a-member", ns.org_a, f.MEMBER_PERMS),
                                      ("b-admin", ns.org_b, f.ADMIN_PERMS)):
                agent = native_agent()
                got[label] = await ti._inject_api_tools(
                    agent, "orchestrator", organization_id=org,
                    is_authorized=_authorizer(perms), member_present=True, no_egress=False)
                names = {getattr(t, "name", "") for t in agent.default_options["tools"]}
                assert names == (set(api_tools.TOOL_NAMES) if got[label] else set()), label
    finally:
        server_brief.set_api_attached([])
    assert got == {"a-admin": ["zoho_books"], "a-member": [], "b-admin": []}
