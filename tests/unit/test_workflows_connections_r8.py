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

a. A publish of a workflow whose trigger names an unmet ``member``
   connection gets 422 ``needs_connection`` with the member sentence, and
   writes no version. With a connected row of the publisher, it publishes.
b. A row of org B never meets a need of org A (tenant).
c. The member row of another member, an org row and a ``needs_reconnect``
   row never meet a ``member`` need of the publisher.
d. An ``org`` need fails closed, even with a connected org row: the owner
   and a manager (``workflows:publish`` without ``studio:publish``) both get
   the I9b-1 sentence (owner decision of 2026-11-14, ``I9.md``).
e. When the row goes, a rollback and an enable get the same 422. When the
   row comes back, the enable succeeds.
f. Enable checks the LATEST version for its ``published_by``, never the
   draft, never an older version and never the caller. Rollback checks the
   snapshot, never the draft.
g. With org A off the gate, the publish goes on as before I1b.
h. A member that the org removed cannot have their version enabled, even
   when their connection row stays connected (``is_active_member``).

Run (a PRIVATE database, one R8 suite at a time, because the ``promoted``
fixture drops ``<db>_h3rls``)::

    export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1:<port>/<private db>
    uv run pytest tests/unit/test_workflows_connections_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**The mutations (R7).** Each ran on 2026-12-02, and each named test went red.

* R1: ``met_connections`` reads with a fixed member in place of the
  publisher. Red: ``test_the_row_of_another_member_never_counts``.
* R2: drop the call in ``publish_workflow``. Red: the refuse cases of
  publish.
* R3: drop the call in ``enable_workflow``. Red:
  ``test_rollback_and_enable_refuse_when_the_row_goes`` and the version case.
* R4: ``WORKFLOW_ORG_APPROVED = True``. Red:
  ``test_an_org_need_fails_closed_for_the_owner_and_a_manager``.
* V7, V8, V10: enable reads ``latest_version - 1``, the draft, or the
  caller. Red: ``test_enable_checks_the_latest_version_for_its_publisher``.
* V9: rollback checks the draft. Red:
  ``test_rollback_checks_the_snapshot_not_the_draft``.
* A1: drop the active-member check of an enable. Red:
  ``test_a_removed_member_cannot_have_a_version_enabled``.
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
from gateway.routes.studio.invoke import NEEDS_CONNECTION, ORG_APPROVAL_TEXT
from gateway.routes.workflows import router as workflows_router
from gateway.routes.workflows.publish import (
    CONNECTION_REFUSAL,
    ENABLE_INACTIVE,
    ENABLE_REFUSAL,
    ROLLBACK_REFUSAL,
)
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
#: The people of org A and their system role. ``boss`` holds
#: ``workflows:publish`` and not ``studio:publish``.
PEOPLE = {"pub": "owner", "mate": "owner", "boss": "manager", "gone": "owner"}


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
        roles = {str(slug): str(rid) for slug, rid in c.execute(text(
            "SELECT slug, id FROM org_role WHERE organization_id = CAST(:o AS uuid)"),
            {"o": a}).all()}
        for key, role in PEOPLE.items():
            uid = c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid)) RETURNING id"),
                {"e": _email(key), "o": a}).scalar()
            c.execute(text(
                "INSERT INTO user_role (user_id, role_id, organization_id) "
                "VALUES (:u, CAST(:r AS uuid), CAST(:o AS uuid))"),
                {"u": uid, "r": roles[role], "o": a})
            # The membership that ``is_active_member`` reads with the
            # identity cutover on.
            ident = c.execute(text(
                "INSERT INTO user_identity (email, display_name) VALUES (:e, :e) "
                "ON CONFLICT DO NOTHING RETURNING id"), {"e": _email(key)}).scalar()
            if ident is None:
                ident = c.execute(text("SELECT id FROM user_identity WHERE email = :e"),
                                  {"e": _email(key)}).scalar_one()
            c.execute(text(
                "INSERT INTO org_membership (organization_id, user_id, status) "
                "VALUES (CAST(:o AS uuid), :u, 'active')"), {"o": a, "u": ident})
    made: list[str] = []
    yield SimpleNamespace(p=promoted, a=a, b=b, made=made)
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM workflows WHERE id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": made})
        c.execute(text("DELETE FROM integration_connections WHERE provider LIKE :p"),
                  {"p": f"%{TAG}%"})
        c.execute(text(
            "DELETE FROM org_membership WHERE user_id IN (SELECT id FROM user_identity "
            "WHERE email LIKE :t)"), {"t": f"%.{TAG}@i1b.test"})
        c.execute(text("DELETE FROM user_identity WHERE email LIKE :t"),
                  {"t": f"%.{TAG}@i1b.test"})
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


_TEXT = {"publish": CONNECTION_REFUSAL, "rollback": ROLLBACK_REFUSAL,
         "enable": ENABLE_REFUSAL}


def _said(resp: httpx.Response, message: str) -> bool:
    return resp.status_code == 422 and resp.json()["detail"] == {
        "error": "graph_invalid",
        "issues": [{"code": NEEDS_CONNECTION, "message": message, "node_id": "start"}],
    }


def _refused(resp: httpx.Response, name: str, route: str = "publish") -> bool:
    return _said(resp, _TEXT[route].format(name=name))


TALLY = {"name": MEMBER_NEED, "as": "member"}


def _org_refused(resp: httpx.Response) -> bool:
    return resp.status_code == 422 and resp.json()["detail"] == {
        "error": "graph_invalid",
        "issues": [{"code": NEEDS_CONNECTION, "message": ORG_APPROVAL_TEXT,
                    "node_id": "start"}],
    }


def _version(world: Any, wid: str, version: int, connections: list[Any], by: str) -> None:
    with world.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO workflow_versions (workflow_id, version, serialized, graph, "
            "published_by, organization_id) VALUES (CAST(:w AS uuid), :v, '{}'::jsonb, "
            "CAST(:g AS jsonb), :by, CAST(:o AS uuid))"),
            {"w": wid, "v": version, "g": json.dumps(_graph(connections) if connections
                                                     else {"nodes": [], "edges": []}),
             "by": by, "o": world.a})


def _set(world: Any, wid: str, **cols: Any) -> None:
    with world.p.admin_engine.begin() as c:
        for col, value in cols.items():
            c.execute(text(f"UPDATE workflows SET {col} = :x WHERE id = CAST(:w AS uuid)"),
                      {"x": value, "w": wid})


def _call(world: Any, key: str, path: str) -> httpx.Response:
    async def fn(call: Any) -> httpx.Response:
        return await call(key, path)

    return _run(world, fn)


def test_the_manager_holds_publish_and_not_studio_publish(world) -> None:
    import acb_auth.access as access_mod

    async def go() -> tuple[bool, bool]:
        dsn = world.p.app_url.render_as_string(hide_password=False)
        async with tenant_engine_scope(dsn):
            token = bind_tenant(world.a)
            try:
                access = await access_mod.resolve_access(_email("boss"), use_cache=False)
            finally:
                release_tenant(token)
        user = UserContext(email=_email("boss"), role=UserRole.EMPLOYEE, access=access,
                           organization_id=world.a)
        return user.has_permission("workflows:publish"), user.has_permission("studio:publish")

    assert asyncio.run(go()) == (True, False)


def test_an_unmet_connection_refuses_then_a_met_one_publishes(world) -> None:
    wid = _workflow(world, [TALLY])
    resp = _publish(world, wid)
    assert _refused(resp, MEMBER_NEED), resp.text
    assert _versions(world, wid) == []
    _connect(world, world.a, MEMBER_NEED, member=_email("pub"))
    resp = _publish(world, wid)
    assert resp.status_code == 200, resp.text
    [snap] = _versions(world, wid)
    assert snap["nodes"][0]["data"]["config"]["connections"] == [TALLY]


def test_a_row_of_another_org_never_counts(world) -> None:
    wid = _workflow(world, [TALLY])
    _connect(world, world.b, MEMBER_NEED, member=_email("pub"))
    _connect(world, world.b, MEMBER_NEED)
    assert _refused(_publish(world, wid), MEMBER_NEED)
    assert _versions(world, wid) == []


def test_the_row_of_another_member_never_counts(world) -> None:
    wid = _workflow(world, [TALLY])
    _connect(world, world.a, MEMBER_NEED, member=_email("mate"))
    _connect(world, world.a, MEMBER_NEED)  # an org row never meets a member need
    assert _refused(_publish(world, wid), MEMBER_NEED)
    assert _publish(world, wid, key="mate").status_code == 200


def test_a_row_that_needs_a_reconnect_never_counts(world) -> None:
    wid = _workflow(world, [TALLY])
    _connect(world, world.a, MEMBER_NEED, member=_email("pub"), status="needs_reconnect")
    assert _refused(_publish(world, wid), MEMBER_NEED)


def test_an_org_need_fails_closed_for_the_owner_and_a_manager(world) -> None:
    wid = _workflow(world, [ORG_NEED])
    _connect(world, world.a, ORG_NEED)
    for key in ("pub", "boss"):
        resp = _publish(world, wid, key=key)
        assert _org_refused(resp), (key, resp.text)
    assert _versions(world, wid) == []
    _version(world, wid, 1, [ORG_NEED], _email("pub"))
    _set(world, wid, status="disabled", latest_version=2)
    _version(world, wid, 2, [], _email("pub"))
    for key in ("pub", "boss"):
        assert _org_refused(_call(world, key, f"/workflows/{wid}/versions/1/rollback")), key
    _set(world, wid, latest_version=1)
    for key in ("pub", "boss"):
        assert _org_refused(_call(world, key, f"/workflows/{wid}/enable")), key


def test_rollback_and_enable_refuse_when_the_row_goes(world) -> None:
    wid = _workflow(world, [TALLY])
    _connect(world, world.a, MEMBER_NEED, member=_email("pub"))
    assert _publish(world, wid).status_code == 200
    assert _publish(world, wid).status_code == 200  # v2
    assert _call(world, "pub", f"/workflows/{wid}/disable").status_code == 200
    _disconnect(world)

    async def rollback_and_enable(call: Any) -> tuple[httpx.Response, httpx.Response]:
        return (await call("pub", f"/workflows/{wid}/versions/1/rollback"),
                await call("pub", f"/workflows/{wid}/enable"))

    rollback, enable = _run(world, rollback_and_enable)
    assert _refused(rollback, MEMBER_NEED, "rollback"), rollback.text
    assert _refused(enable, MEMBER_NEED, "enable"), enable.text
    assert len(_versions(world, wid)) == 2
    with world.p.admin_engine.connect() as c:
        status = c.execute(text("SELECT status FROM workflows WHERE id = CAST(:w AS uuid)"),
                           {"w": wid}).scalar_one()
    assert status == "disabled"
    _connect(world, world.a, MEMBER_NEED, member=_email("pub"))
    assert _call(world, "pub", f"/workflows/{wid}/enable").status_code == 200


def test_enable_checks_the_latest_version_for_its_publisher(world) -> None:
    """The draft and v1 name nothing. v2, the latest, names a member need and
    was published by ``mate``. The caller ``pub`` has the row, ``mate`` has
    none, so the enable refuses. Then ``mate`` connects, and it succeeds."""
    wid = _workflow(world, [])
    _version(world, wid, 1, [], _email("mate"))
    _version(world, wid, 2, [TALLY], _email("mate"))
    _set(world, wid, status="disabled", latest_version=2)
    _connect(world, world.a, MEMBER_NEED, member=_email("pub"))
    resp = _call(world, "pub", f"/workflows/{wid}/enable")
    assert _refused(resp, MEMBER_NEED, "enable"), resp.text
    _connect(world, world.a, MEMBER_NEED, member=_email("mate"))
    assert _call(world, "pub", f"/workflows/{wid}/enable").status_code == 200


def test_rollback_checks_the_snapshot_not_the_draft(world) -> None:
    wid = _workflow(world, [])
    _version(world, wid, 1, [TALLY], _email("pub"))
    _version(world, wid, 2, [], _email("pub"))
    _set(world, wid, status="published", latest_version=2)
    resp = _call(world, "pub", f"/workflows/{wid}/versions/1/rollback")
    assert _refused(resp, MEMBER_NEED, "rollback"), resp.text
    wid2 = _workflow(world, [TALLY])
    _version(world, wid2, 1, [], _email("pub"))
    _version(world, wid2, 2, [TALLY], _email("pub"))
    _set(world, wid2, status="published", latest_version=2)
    assert _call(world, "pub", f"/workflows/{wid2}/versions/1/rollback").status_code == 200


def test_a_removed_member_cannot_have_a_version_enabled(world) -> None:
    """``gone`` published v1 and keeps a connected member row. Then the org
    removes ``gone``, and the row stays. The enable refuses with the sentence
    of a publisher who left, and the workflow stays disabled."""
    wid = _workflow(world, [])
    _version(world, wid, 1, [TALLY], _email("gone"))
    _set(world, wid, status="disabled", latest_version=1)
    _connect(world, world.a, MEMBER_NEED, member=_email("gone"))
    assert _call(world, "pub", f"/workflows/{wid}/enable").status_code == 200
    _set(world, wid, status="disabled")
    with world.p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE org_membership SET status = 'removed' WHERE organization_id = "
            "CAST(:o AS uuid) AND user_id = (SELECT id FROM user_identity WHERE email = :e)"),
            {"o": world.a, "e": _email("gone")})
    try:
        resp = _call(world, "pub", f"/workflows/{wid}/enable")
        assert _said(resp, ENABLE_INACTIVE), resp.text
        with world.p.admin_engine.connect() as c:
            assert c.execute(text("SELECT status FROM workflows WHERE id = CAST(:w AS uuid)"),
                             {"w": wid}).scalar_one() == "disabled"
    finally:
        with world.p.admin_engine.begin() as c:
            c.execute(text(
                "UPDATE org_membership SET status = 'active' WHERE organization_id = "
                "CAST(:o AS uuid) AND user_id = (SELECT id FROM user_identity WHERE "
                "email = :e)"), {"o": world.a, "e": _email("gone")})


def test_with_the_org_off_the_gate_the_publish_goes_on(world, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", world.b)
    wid = _workflow(world, [ORG_NEED, TALLY])
    assert _publish(world, wid).status_code == 200
