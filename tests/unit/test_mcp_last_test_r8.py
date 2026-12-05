"""R8 — the MCP Test writes its result on ONE org's row (INT-WALK-2, task 5187).

``POST /integrations/mcp/{name}/test`` writes ``provider_meta.last_test``
through ``mcp.record_test``, inside ``tenant_session(org)``. These fences run
the REAL route and the REAL store against a REAL Postgres with two orgs, as
the non-privileged role (``registry_on_promoted``), so row level security is
on.

* Orgs A and B hold a server of the same name. A's Test writes A's row, and
  B's row stays as it was.
* A failed Test writes ``ok = false`` and its code, and no header value.
* A save with a new URL clears the result. The list returns the result.
* A write as org A with the server of org B finds no row in A, and writes
  nothing in B.
* A new consent id on an OAuth row during the Test drops the old result.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_mcp_last_test_r8.py -v -rs
"""
from __future__ import annotations

import json
import uuid
from dataclasses import replace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import bind_tenant, clear_tenant, release_tenant
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

# ``promoted``, ``graph_on_promoted`` and ``registry_on_promoted`` are
# fixtures, used by name.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_mcp_servers_org_scope import (  # noqa: F401
    graph_on_promoted,
    registry_on_promoted,
    seed_registry,
)

pytestmark = _DB_GATE

REAL_CLIENT = httpx.AsyncClient
SENTINEL_A = "Bearer sentinel-int-walk-2-org-a"
SENTINEL_B = "Bearer sentinel-int-walk-2-org-b"
ADMIN_A = "admin-a@int-walk-2.test"


def _user(email: str, org: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=build_access([
            "feature:integrations", "integrations:manage", "admin:members:read",
        ]),
        organization_id=org,
    )


async def _call(user: Any, method: str, path: str, body: dict | None = None) -> Any:
    """One request through the real routers, as *user*. The tenant comes from
    the user, never from the request."""
    from acb_auth import get_current_user
    from fastapi import FastAPI
    from gateway.routes import integrations, integrations_connections

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(integrations.router)
    app.include_router(integrations_connections.router)
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with REAL_CLIENT(
            transport=httpx.ASGITransport(app=app), base_url="http://integrations.test",
        ) as client:
            return await client.request(method, path, json=body)
    finally:
        release_tenant(scope)


def _last_test(p: Any, org: str, name: str) -> Any:
    """The stored ``last_test`` of one row, read as the admin (no RLS)."""
    with p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT provider_meta -> 'last_test' FROM integration_connections "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
            {"o": org, "p": f"mcp:{name}"}).one()
    return row[0]


def _whole(p: Any, org: str, name: str) -> str:
    with p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT row_to_json(t)::text FROM integration_connections t "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
            {"o": org, "p": f"mcp:{name}"}).scalar_one()


@pytest.fixture
async def ns(registry_on_promoted, monkeypatch):  # noqa: F811 - a fixture
    """The two-org catalog on the app role, and a fake MCP server behind the
    pinned client. ``ns.status`` sets the answer of the server."""
    from gateway import outbound_guard

    p = registry_on_promoted
    app_eng = create_engine(p.app_url.render_as_string(hide_password=False),
                            future=True, poolclass=NullPool)
    try:
        with app_eng.connect() as c:
            row = c.execute(text(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user",
            )).one()
    finally:
        app_eng.dispose()
    assert tuple(row) == (False, False), "the app role must not bypass RLS"

    p.status = 200

    def _speaks_mcp(request: httpx.Request) -> httpx.Response:
        if p.status != 200:
            return httpx.Response(p.status)
        msg = json.loads(request.content)
        if "id" not in msg:
            return httpx.Response(202)
        result: dict[str, Any] = {"tools": []}
        if msg["method"] == "initialize":
            result = {"protocolVersion": msg["params"]["protocolVersion"],
                      "capabilities": {"tools": {}}, "serverInfo": {"name": "f", "version": "1"}}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": result})

    monkeypatch.setattr(outbound_guard, "_resolve", lambda _h, _p: ["93.184.216.34"])
    monkeypatch.setattr(outbound_guard, "_is_local_address", lambda _a: False)
    monkeypatch.setattr(outbound_guard, "_mcp_inner_transport",
                        lambda: httpx.MockTransport(_speaks_mcp))
    clear_tenant()
    try:
        yield p
    finally:
        clear_tenant()


def _name() -> str:
    return f"iw2-{uuid.uuid4().hex[:8]}"


async def test_the_test_writes_its_own_org_row_only(ns) -> None:
    name = _name()
    await seed_registry(ns.org_a, name, url="https://a.example.com/mcp",
                        headers={"Authorization": SENTINEL_A})
    await seed_registry(ns.org_b, name, url="https://b.example.com/mcp",
                        headers={"Authorization": SENTINEL_B})
    b_before = _whole(ns, ns.org_b, name)

    res = await _call(_user(ADMIN_A, ns.org_a), "POST", f"/integrations/mcp/{name}/test")
    assert res.status_code == 200 and res.json()["ok"] is True, res.text

    stored = _last_test(ns, ns.org_a, name)
    assert stored["ok"] is True and stored["code"] is None and stored["at"]
    assert _last_test(ns, ns.org_b, name) is None
    assert _whole(ns, ns.org_b, name) == b_before, "the Test changed another org's row"

    listed = await _call(_user(ADMIN_A, ns.org_a), "GET", "/integrations/connections")
    assert listed.status_code == 200, listed.text
    row = next(r for r in listed.json()["connections"] if r["id"] == f"mcp:{name}")
    assert row["last_test"] == stored
    assert row["test_state"] is False  # the flag is off by default
    assert "sentinel" not in listed.text


async def test_a_failed_test_writes_its_code_and_no_secret(ns) -> None:
    name = _name()
    await seed_registry(ns.org_a, name, headers={"Authorization": SENTINEL_A})
    ns.status = 401
    res = await _call(_user(ADMIN_A, ns.org_a), "POST", f"/integrations/mcp/{name}/test")
    assert res.json() == {"ok": False, "tools": None, "error": "unauthorized"}
    stored = _last_test(ns, ns.org_a, name)
    assert stored["ok"] is False and stored["code"] == "unauthorized"
    assert "sentinel" not in json.dumps(stored)


async def test_a_save_with_a_new_url_clears_the_result(ns) -> None:
    name = _name()
    await seed_registry(ns.org_a, name)
    await _call(_user(ADMIN_A, ns.org_a), "POST", f"/integrations/mcp/{name}/test")
    assert _last_test(ns, ns.org_a, name)["ok"] is True
    await seed_registry(ns.org_a, name, url="https://other.example.com/mcp")
    assert _last_test(ns, ns.org_a, name) is None


async def test_a_new_consent_during_the_test_drops_the_result(ns) -> None:
    """The guard reads ``consent_id`` under the row lock on a real row. The
    row is made an OAuth row by the admin, as a consent leaves it."""
    from gateway.connections import mcp

    name = _name()
    await seed_registry(ns.org_a, name)
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE integration_connections SET provider_meta = provider_meta "
            "|| '{\"auth\": \"oauth\", \"consent_id\": \"c1\"}'::jsonb "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
            {"o": ns.org_a, "p": f"mcp:{name}"})
    token = bind_tenant(ns.org_a)
    try:
        tested = await mcp.get_one(ns.org_a, name)
    finally:
        release_tenant(token)
    assert tested is not None and tested.oauth and tested.consent == "c1"
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE integration_connections SET provider_meta = provider_meta "
            "|| '{\"consent_id\": \"c2\"}'::jsonb "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
            {"o": ns.org_a, "p": f"mcp:{name}"})
    clear_tenant()
    assert await mcp.record_test(ns.org_a, tested, ok=True) is False
    assert _last_test(ns, ns.org_a, name) is None
    assert await mcp.record_test(ns.org_a, replace(tested, consent="c2"), ok=True) is True
    assert _last_test(ns, ns.org_a, name)["ok"] is True


async def test_a_write_as_org_a_never_reaches_the_row_of_org_b(ns) -> None:
    from gateway.connections import mcp

    name = _name()
    await seed_registry(ns.org_b, name, headers={"Authorization": SENTINEL_B})
    b_before = _whole(ns, ns.org_b, name)
    token = bind_tenant(ns.org_b)
    try:
        server_b = await mcp.get_one(ns.org_b, name)
    finally:
        release_tenant(token)
    assert server_b is not None
    clear_tenant()
    # The org of the write is A, and A holds no row of that name.
    assert await mcp.record_test(ns.org_a, server_b, ok=True) is False
    assert _whole(ns, ns.org_b, name) == b_before
