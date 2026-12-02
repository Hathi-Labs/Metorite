"""WS-STU I1b on a real database: a trigger that needs a missing connection
cannot publish (R8).

Spec: ``project-docs/specs/ai_studio_rows/I1b.md``. Code:
``publish.refuse_unmet_connection`` in ``gateway/routes/workflows/publish.py``,
which reads ``package_host/resolve.met_connections`` (the one read of I1a)
and applies ``resolve.first_unmet_need`` (the one rule). The hermetic half
is ``test_workflows_connections.py``.

Each member holds a REAL system role of org A, seeded by the real
``provision_org_roles``. The real ``resolve_access`` reads the grants on a
phase-4 promoted scratch database, as the non-privileged app role, with the
org bound, so FORCE RLS binds. The REAL Workflows router serves each request
over an ASGI transport. ``STUDIO_CONNECTION_GATE_ORGS`` lists org A and org B,
unless a case says not.

**Acceptance.**

a. A publish of a workflow whose trigger names an unmet connection gets 422
   ``needs_connection`` with the member sentence, and writes no version.
b. A connected org row of org B never meets a need of org A (tenant).
c. The member row of another member never meets a ``member`` need of the
   publisher. A ``needs_reconnect`` row never meets a need.
d. With a connected org row of org A, the same workflow publishes. The
   version snapshot carries the names in the trigger config.
e. When the row goes, a rollback and an enable of that workflow get the same
   422. When the row comes back, the enable succeeds.
f. With org A off the gate, the publish goes on as before I1b.

Run (a PRIVATE database, one R8 suite at a time, because the ``promoted``
fixture drops ``<db>_h3rls``)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private db>
    uv run pytest tests/unit/test_workflows_connections_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**The mutations (R7).** Each ran on 2026-12-02, and each named test went red.

* R1: ``met_connections`` reads with ``viewer=owner_email`` of the row in
  place of the caller. Red: ``test_the_row_of_another_member_never_counts``.
* R2: drop the call in ``publish_workflow``. Red:
  ``test_an_unmet_connection_refuses_then_a_met_one_publishes`` and the
  tenant and member cases.
* R3: drop the call in ``enable_workflow``. Red:
  ``test_rollback_and_enable_refuse_when_the_row_goes``.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, get_current_user
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from fastapi import FastAPI, Request
from gateway.routes.studio.invoke import NEEDS_CONNECTION
from gateway.routes.workflows import router as workflows_router
from gateway.routes.workflows.publish import CONNECTION_REFUSAL
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
#: An org need: an MCP server is no connector of the list, so its ``as`` is org.
ORG_NEED = f"mcp:i1b-{TAG}"
#: A member need of the same grammar.
MEMBER_NEED = f"mcp:i1bm-{TAG}"
PEOPLE = ("pub", "mate")


def _email(key: str) -> str:
    return f"{key}.{TAG}@i1b.test"


def _graph(connections: list[Any]) -> dict[str, Any]:
    return {
        "nodes": [{"id": "start", "type": "trigger", "position": {"x": 0, "y": 0},
                   "data": {"label": "start", "config": {"connections": connections}}}],
        "edges": [],
    }


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811 — a fixture
    a, b = promoted.org_a, promoted.org_b
    with promoted.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": a})
        c.execute(text("SELECT provision_org_roles(:o)"), {"o": a})
        owner_role = c.execute(text(
            "SELECT id FROM org_role WHERE organization_id = CAST(:o AS uuid) "
            "AND slug = 'owner'"), {"o": a}).scalar_one()
        for key in PEOPLE:
            uid = c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id"),
                {"e": _email(key), "o": a}).scalar()
            c.execute(text(
                "INSERT INTO user_role (user_id, role_id, organization_id) "
                "VALUES (:u, :r, CAST(:o AS uuid))"), {"u": uid, "r": owner_role, "o": a})
    made: list[str] = []
    yield SimpleNamespace(p=promoted, a=a, b=b, made=made)
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM workflows WHERE id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": made})
        c.execute(text("DELETE FROM integration_connections WHERE provider LIKE :p"),
                  {"p": f"%{TAG}%"})
        c.execute(text("DELETE FROM app_user WHERE email LIKE :t"), {"t": f"%.{TAG}@i1b.test"})


@pytest.fixture(autouse=True)
def _setup(monkeypatch: pytest.MonkeyPatch, world) -> None:
    import acb_auth.access as access_mod

    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.delenv("ACCESS_LEGACY_FALLBACK", raising=False)
    monkeypatch.setattr(access_mod, "_tables_missing", False)
    monkeypatch.setattr(get_settings(), "workflow_studio_gate_orgs", "")
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", f"{world.a},{world.b}")
    access_mod.invalidate()
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM integration_connections WHERE provider LIKE :p"),
                  {"p": f"%{TAG}%"})


def _workflow(world: Any, connections: list[Any]) -> str:
    with world.p.admin_engine.begin() as c:
        wid = str(c.execute(text(
            "INSERT INTO workflows (name, description, owner_email, hook_token, status, "
            "graph, organization_id) VALUES (:n, '', :e, :t, 'draft', CAST(:g AS jsonb), "
            "CAST(:o AS uuid)) RETURNING id"),
            {"n": f"i1b {uuid.uuid4().hex[:6]}", "e": _email("pub"),
             "t": f"tok-{uuid.uuid4().hex}", "g": json.dumps(_graph(connections)),
             "o": world.a}).scalar())
    world.made.append(wid)
    return wid


def _connect(world: Any, org: str, provider: str, member: str | None = None,
             status: str = "connected") -> None:
    with world.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "scope_kind, member_email, status) VALUES (CAST(:o AS uuid), :p, 'integrations', "
            ":k, :m, :s)"),
            {"o": org, "p": provider, "k": "member" if member else "org",
             "m": member, "s": status})


def _disconnect(world: Any) -> None:
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM integration_connections WHERE provider LIKE :p"),
                  {"p": f"%{TAG}%"})


def _versions(world: Any, wid: str) -> list[dict[str, Any]]:
    with world.p.admin_engine.connect() as c:
        return [g for (g,) in c.execute(text(
            "SELECT graph FROM workflow_versions WHERE workflow_id = CAST(:w AS uuid) "
            "ORDER BY version"), {"w": wid}).all()]


def _app(users: dict[str, UserContext]) -> FastAPI:
    app = FastAPI()
    app.include_router(workflows_router)

    async def _caller(request: Request) -> UserContext:
        user = users[request.headers["x-test-as"]]
        bind_tenant(user.organization_id)
        return user

    app.dependency_overrides[get_current_user] = _caller
    return app


def _run(world: Any, fn: Callable[[Any], Awaitable[Any]]) -> Any:
    import acb_auth.access as access_mod

    async def go() -> Any:
        users: dict[str, UserContext] = {}
        dsn = world.p.app_url.render_as_string(hide_password=False)
        async with (
            tenant_engine_scope(dsn),
            httpx.AsyncClient(transport=httpx.ASGITransport(app=_app(users)),
                              base_url="http://workflows.test") as client,
        ):
            async def call(key: str, path: str) -> httpx.Response:
                token = bind_tenant(world.a)
                try:
                    access = await access_mod.resolve_access(_email(key), use_cache=False)
                    users[key] = UserContext(email=_email(key), role=UserRole.EMPLOYEE,
                                             access=access, organization_id=world.a)
                    return await client.post(path, headers={"x-test-as": key})
                finally:
                    release_tenant(token)

            return await fn(call)

    return asyncio.run(go())


def _publish(world: Any, wid: str, key: str = "pub") -> httpx.Response:
    async def fn(call: Any) -> httpx.Response:
        return await call(key, f"/workflows/{wid}/publish")

    return _run(world, fn)


def _refused(resp: httpx.Response, name: str) -> bool:
    return resp.status_code == 422 and resp.json()["detail"] == {
        "error": "graph_invalid",
        "issues": [{"code": NEEDS_CONNECTION, "message": CONNECTION_REFUSAL.format(name=name),
                    "node_id": "start"}],
    }


def test_an_unmet_connection_refuses_then_a_met_one_publishes(world) -> None:
    wid = _workflow(world, [ORG_NEED])
    resp = _publish(world, wid)
    assert _refused(resp, ORG_NEED), resp.text
    assert _versions(world, wid) == []
    _connect(world, world.a, ORG_NEED)
    resp = _publish(world, wid)
    assert resp.status_code == 200, resp.text
    [snap] = _versions(world, wid)
    assert snap["nodes"][0]["data"]["config"]["connections"] == [ORG_NEED]


def test_a_row_of_another_org_never_counts(world) -> None:
    wid = _workflow(world, [ORG_NEED])
    _connect(world, world.b, ORG_NEED)
    _connect(world, world.b, MEMBER_NEED, member=_email("pub"))
    assert _refused(_publish(world, wid), ORG_NEED)
    assert _versions(world, wid) == []


def test_the_row_of_another_member_never_counts(world) -> None:
    wid = _workflow(world, [{"name": MEMBER_NEED, "as": "member"}])
    _connect(world, world.a, MEMBER_NEED, member=_email("mate"))
    _connect(world, world.a, MEMBER_NEED)  # an org row never meets a member need
    assert _refused(_publish(world, wid), MEMBER_NEED)
    assert _publish(world, wid, key="mate").status_code == 200


def test_a_row_that_needs_a_reconnect_never_counts(world) -> None:
    wid = _workflow(world, [ORG_NEED])
    _connect(world, world.a, ORG_NEED, status="needs_reconnect")
    assert _refused(_publish(world, wid), ORG_NEED)


def test_rollback_and_enable_refuse_when_the_row_goes(world) -> None:
    wid = _workflow(world, [ORG_NEED])
    _connect(world, world.a, ORG_NEED)
    assert _publish(world, wid).status_code == 200
    assert _publish(world, wid).status_code == 200  # v2

    async def disable(call: Any) -> httpx.Response:
        return await call("pub", f"/workflows/{wid}/disable")

    assert _run(world, disable).status_code == 200
    _disconnect(world)

    async def rollback_and_enable(call: Any) -> tuple[httpx.Response, httpx.Response]:
        return (await call("pub", f"/workflows/{wid}/versions/1/rollback"),
                await call("pub", f"/workflows/{wid}/enable"))

    rollback, enable = _run(world, rollback_and_enable)
    assert _refused(rollback, ORG_NEED), rollback.text
    assert _refused(enable, ORG_NEED), enable.text
    assert len(_versions(world, wid)) == 2
    with world.p.admin_engine.connect() as c:
        status = c.execute(text("SELECT status FROM workflows WHERE id = CAST(:w AS uuid)"),
                           {"w": wid}).scalar_one()
    assert status == "disabled"

    _connect(world, world.a, ORG_NEED)

    async def enable_again(call: Any) -> httpx.Response:
        return await call("pub", f"/workflows/{wid}/enable")

    assert _run(world, enable_again).status_code == 200


def test_with_the_org_off_the_gate_the_publish_goes_on(world, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", world.b)
    wid = _workflow(world, [ORG_NEED])
    assert _publish(world, wid).status_code == 200
