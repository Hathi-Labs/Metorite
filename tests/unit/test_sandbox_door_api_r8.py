"""R8: API-connection reads through the sandbox door (SBX-2d, task 3993, T6).

Spec: ``project-docs/specs/agent_sandbox.md`` §12.2, the slice SBX-2d, done
when T6.

A real database, as a NOBYPASSRLS role, on a phase-4-promoted catalog of its
own. The real ``mint`` and ``lookup`` of the capability, the real member
resolve, the real door (``get_current_user`` under the branch-0 tripwire,
``TenantScopeMiddleware``, ``SandboxDoorLimits``), the real router of
``gateway/routes/api_connections.py``, the real connection store under FORCE
RLS and the real ``shared_token.fresh_credential``. Only the wire and Redis
are fakes. The tokens are sentinels, and no request leaves the box.

* Org A and org B each hold the connection ``zoho_books``. A capability of
  org A reads the row of org A only. The credential of org B never loads.
* A capability of org B reads the row of org B only.
* A member of org A without ``integrations:use:api-zoho_books`` gets the
  one 404 of the route, with no upstream call.

Mutation table.

| # | Mutation | Test that fails |
|---|---|---|
| R1 | ``_resolve`` reads the row in a session of another org | ``test_a_capability_of_org_a_reads_only_the_row_of_org_a`` |
| R2 | ``_granted`` skips the use grant | ``test_a_member_without_the_grant_gets_the_404`` |

The gate is ``TENANT_LADDER_DATABASE_URL``. A skip is not a pass. Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_sandbox_door_api_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qsl, quote, urlsplit

import httpx
import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.api_connections", reason="gateway not installed")

from acb_auth import sandbox_capabilities

from tests.unit import _api_call_fakes as f
from tests.unit import _branch_zero_tripwire as tripwire
from tests.unit import _sandbox_door_kit as kit
from tests.unit.r8_roles import alter_role
from tests.unit.test_sandbox_capability import (
    _APP_PW,
    _APP_ROLE,
    _DB_GATE,
    _URL,
    _Seeder,
)

pytestmark = _DB_GATE

READ = "/connections/api/zoho_books/read"
M = "api-member@sbxdoor.test"
NO_GRANT = "api-nogrant@sbxdoor.test"
B_MEMBER = "api-b-member@sbxdoor.test"
GRANTS = ["integrations:use:api-zoho_books", "integrations:manage"]


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog, two tenants, three members, and a
    NOBYPASSRLS app role."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database

    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_sbxapi"
    _clone_promoted_database(admin_url, dedicated)
    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)
    with create_engine(ded_admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE "
            f"rolname='{_APP_ROLE}') THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
            f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {_APP_ROLE}"))

    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for oid, slug in ((org_a, "sbxapi-a"), (org_b, "sbxapi-b")):
            c.execute(text("INSERT INTO organization (id, slug, display_name) "
                           "VALUES (:id, :slug, :slug)"), {"id": oid, "slug": slug})
    a, b = _Seeder(eng, org_a), _Seeder(eng, org_b)
    a.member(M, GRANTS)
    a.member(NO_GRANT, ["feature:crm"])
    b.member(B_MEMBER, GRANTS)
    w = SimpleNamespace(
        admin=eng, org_a=org_a, org_b=org_b,
        app_dsn=admin_url.set(database=dedicated, username=_APP_ROLE, password=_APP_PW)
        .render_as_string(hide_password=False),
    )
    yield w
    eng.dispose()
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with maint.connect() as c:
        c.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                       "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": dedicated})
        c.execute(text(f'DROP DATABASE IF EXISTS "{dedicated}"'))
    maint.dispose()


async def _scoped(world: Any, work: Any) -> Any:
    from tests.unit._tenant_ladder import tenant_engine_scope

    async with tenant_engine_scope(world.app_dsn):
        return await asyncio.create_task(work())


async def _seed(world: Any, org: str, cred: Any) -> None:
    """One ``api:zoho_books`` row, written by the real store in the org's session."""
    from acb_common.db import tenant_session
    from gateway.connections import store

    async def go() -> None:
        async with tenant_session(org) as db:
            await store.save_credential(db, org, "api:zoho_books", "integrations", cred,
                                        connected_by=f.ADMIN, scopes=cred.scopes)

    await _scoped(world, go)


@pytest.fixture
def door(monkeypatch, world):
    """The real door and the real API router, both door flags on, the API
    flag on, a fake wire and fake Redis. The rows go after each test."""
    import acb_llm.key_store as key_store
    from acb_auth import access as access_module
    from acb_auth import deps
    from acb_auth.access import invalidate as invalidate_access
    from acb_common import get_settings, tenant_redis
    from gateway.connections import shared_token

    settings = get_settings()
    monkeypatch.setattr(settings, "sandbox_door_orgs", "*")
    monkeypatch.setattr(settings, "sandbox_door_api_orgs", "*")
    monkeypatch.setattr(settings, "self_serve_signup_enabled", "")
    monkeypatch.setattr(settings, "acb_master_key", "sbx2d-r8-master-key-for-the-blob",
                        raising=False)
    monkeypatch.setattr(key_store, "_store", None)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", "sbxdoor.test")
    monkeypatch.setattr(access_module, "_tables_missing", False)
    invalidate_access()
    f.flag(monkeypatch)
    f.use_redis(monkeypatch, f.FakeRedis())
    wire = f.use_wire(monkeypatch, f.Wire())
    store = kit.FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: store)
    loads: list[str] = []
    real_fresh = shared_token.fresh_credential

    async def fresh(org: str, *args: Any, **kwargs: Any) -> Any:
        loads.append(str(org))
        return await real_fresh(org, *args, **kwargs)

    monkeypatch.setattr(shared_token, "fresh_credential", fresh)
    armed = tripwire.arm(monkeypatch, deps)
    try:
        yield SimpleNamespace(world=world, wire=wire, loads=loads, armed=armed)
    finally:
        invalidate_access()
        from sqlalchemy import text

        with world.admin.begin() as c:
            for org in (world.org_a, world.org_b):
                c.execute(text("DELETE FROM integration_connections "
                               "WHERE organization_id = CAST(:o AS uuid)"), {"o": org})
    tripwire.assert_clean()


def _gateway(armed: Any) -> Any:
    from acb_auth import deps, require_authenticated
    from fastapi import FastAPI
    from gateway.main import TenantScopeMiddleware
    from gateway.routes import api_connections as routes
    from gateway.sandbox_door import SandboxDoorLimits

    app = FastAPI(dependencies=[require_authenticated(public=frozenset())])
    app.include_router(routes.router)
    app.add_middleware(SandboxDoorLimits)
    app.add_middleware(TenantScopeMiddleware)
    app.dependency_overrides[deps.get_current_user] = tripwire.current_user_override(armed)
    return app


async def _read(door: Any, token: str) -> httpx.Response:
    async def go() -> httpx.Response:
        transport = httpx.ASGITransport(app=_gateway(door.armed))
        async with httpx.AsyncClient(transport=transport, base_url="http://gw") as client:
            return await client.post(READ, headers={"X-Sandbox-Capability": token},
                                     json=f.read())

    return await _scoped(door.world, go)


async def _mint(world: Any, **over: Any) -> Any:
    args: dict[str, Any] = {
        "org": world.org_a, "member": M, "run_id": "run-api", "thread_id": "thread-api",
        "phase": "run", "read_scopes": ("connections:read",),
    }
    args.update(over)
    return await _scoped(world, lambda: sandbox_capabilities.mint(**args))


def _sent_org(sent: Any) -> list[str]:
    return [v for k, v in parse_qsl(urlsplit(sent.url).query) if k == "organization_id"]


def _no_sentinel(*texts: str) -> None:
    for blob in texts:
        for s in f.SENTINELS:
            assert s not in blob, s
            assert quote(s, safe="") not in blob


async def _seed_both(world: Any) -> None:
    await _seed(world, world.org_a, f.credential())
    await _seed(world, world.org_b, f.credential(f.S_ACCESS_B, f.S_REFRESH_B,
                                                 books_org=f.BOOKS_ORG_B))


def test_the_app_role_has_no_bypassrls(world):
    from sqlalchemy import create_engine, text

    eng = create_engine(world.app_dsn)
    try:
        with eng.connect() as c:
            row = c.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles "
                                 "WHERE rolname = current_user")).first()
    finally:
        eng.dispose()
    assert row is not None and not row[0] and not row[1]


async def test_a_capability_of_org_a_reads_only_the_row_of_org_a(door):
    w = door.world
    await _seed_both(w)
    minted = await _mint(w)
    answer = await _read(door, minted.token)
    assert answer.status_code == 200, answer.text
    assert answer.json()["connection"] == "zoho_books"
    (sent,) = door.wire.sent
    assert sent.method == "GET"
    assert _sent_org(sent) == [f.BOOKS_ORG]
    auth = " ".join(sent.headers.values())
    assert f.S_ACCESS in auth and f.S_ACCESS_B not in auth
    assert door.loads == [w.org_a], "the credential of org B never loads"
    _no_sentinel(answer.text)


async def test_a_capability_of_org_b_reads_only_the_row_of_org_b(door):
    w = door.world
    await _seed_both(w)
    minted = await _mint(w, org=w.org_b, member=B_MEMBER, run_id="run-api-b")
    answer = await _read(door, minted.token)
    assert answer.status_code == 200, answer.text
    (sent,) = door.wire.sent
    assert _sent_org(sent) == [f.BOOKS_ORG_B]
    auth = " ".join(sent.headers.values())
    assert f.S_ACCESS_B in auth and f.S_ACCESS not in auth
    assert door.loads == [w.org_b]


async def test_a_member_without_the_grant_gets_the_404(door):
    w = door.world
    await _seed_both(w)
    minted = await _mint(w, member=NO_GRANT, run_id="run-api-nogrant")
    answer = await _read(door, minted.token)
    assert (answer.status_code, answer.json()) == (404, {"detail": "Not Found"})
    assert door.wire.sent == [] and door.loads == []


async def test_a_capability_without_the_scope_reads_no_row(door):
    w = door.world
    await _seed_both(w)
    minted = await _mint(w, read_scopes=("crm:read",), run_id="run-api-noscope")
    answer = await _read(door, minted.token)
    assert (answer.status_code, answer.json()) == (403, {"detail": "sandbox_scope"})
    assert door.wire.sent == [] and door.loads == []
