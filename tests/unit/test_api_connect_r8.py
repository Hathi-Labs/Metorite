"""R8: the Zoho Books connect flow against a real Postgres (API-2, AC8).

Spec: ``project-docs/specs/api_connections.md`` §2.2 and §2.11. The hermetic
twin is ``test_api_connect_zoho_books.py``. This file runs the real store SQL,
under FORCE ROW LEVEL SECURITY, as the NON-privileged role of the phase-4
rehearsal (no superuser, no BYPASSRLS), through the real routers.

What it proves, with the database:

- a connect writes ONE ``api:zoho_books`` row: owning app ``integrations``,
  scope ``org``, status ``connected``, public facts only in ``provider_meta``,
  and ``grant = admin``. The blob is ciphertext;
- a member of org B cannot see org A's row, through the route or the store,
  and cannot pick org A's pending consent;
- a reconnect updates the one row and revokes the old token;
- a failed test read leaves the older row exactly as it was;
- the console disconnect of the ``api:zoho_books:<uuid>`` row revokes at Zoho
  and drops the blob, and org B gets 404 for that id.

Mutation: change ``_KEY_WHERE`` of ``store.get`` to drop the org predicate and
run the RLS off, or replace ``tenant_session(org)`` in the routes with a
session of no org. ``test_org_b_cannot_see_or_pick_org_a`` fails.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.integrations_api_connect", reason="gateway not installed")

from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_api_connect_zoho_books import (
    S_ACCESS,
    S_CODE,
    S_REFRESH,
    S_SECRET,
    Books,
)
from tests.unit.test_crm_connection import FakeZoho
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_MIGRATIONS = Path(__file__).resolve().parents[2] / "infra" / "postgres"

ADMIN_A = "admin-a@api2-r8.test"
ADMIN_B = "admin-b@api2-r8.test"
S_REFRESH_2 = "SENTINEL-API2-R8-REFRESH-2-77aa"


def _app_dsn(ns: Any) -> str:
    return ns.app_url.render_as_string(hide_password=False)


def _assert_non_priv(app_eng: Any) -> None:
    with app_eng.connect() as c:
        role = c.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")).first()
    assert role is not None and not role[0] and not role[1], (
        "this suite connects as a SUPERUSER/BYPASSRLS role, so RLS is bypassed")


def _admin(email: str, org: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=build_access(["feature:integrations", "integrations:manage",
                             "admin:members:read"]),
        organization_id=org,
    )


@pytest.fixture
def ns(promoted, monkeypatch):  # noqa: F811 - a fixture
    """The promoted catalog, the switch on, the fakes in, cleaned after."""
    import acb_llm.key_store as key_store
    from acb_common import get_settings
    from acb_common.tenant_redis import TenantRedis
    from gateway.crm_sources.zoho import ZohoSource
    from gateway.routes import integrations_api_connect as routes
    from gateway.routes.crm import connection as crm_connection

    from tests.unit._mcp_oauth_fakes import FakeRawRedis

    settings = get_settings()
    for name, value in {
        "api_connections_orgs": "*",
        "crm_zoho_client_id": "1000.API2R8CLIENT",
        "crm_zoho_client_secret": S_SECRET,
        "gateway_session_secret": "api2-r8-session-secret-not-a-default-0123456789",
        "acb_master_key": "api2-r8-master-key-for-the-blob",
    }.items():
        monkeypatch.setattr(settings, name, value, raising=False)
    monkeypatch.setenv("WORKBENCH_PUBLIC_URL", "https://app.metorite.com")
    monkeypatch.setattr(key_store, "_store", None)
    zoho = FakeZoho()
    monkeypatch.setattr(
        crm_connection, "_source",
        lambda credential=None, transport=None: ZohoSource(
            crm_connection.zoho_oauth_config(), credential, transport=zoho.transport),
    )
    books = Books()
    monkeypatch.setattr(routes, "_https", books.https)
    raw = FakeRawRedis()
    monkeypatch.setattr(routes, "_redis", lambda: TenantRedis(raw))
    promoted.zoho, promoted.books, promoted.redis = zoho, books, raw
    yield promoted
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            c.execute(text(
                "DELETE FROM integration_connections WHERE organization_id = CAST(:o AS uuid) "
                "AND provider = 'api:zoho_books'"), {"o": org})


async def _call(p: Any, user: Any, method: str, path: str, *,
                params: dict | None = None, body: dict | None = None) -> Any:
    """One request through the real routers, as *user*. The tenant comes from
    the user, never from the request."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes import integrations_api_connect as routes
    from gateway.routes import integrations_connections

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    app.include_router(routes.router)
    app.include_router(integrations_connections.router)
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway.test",
        ) as client:
            return await client.request(method, path, params=params, json=body)
    finally:
        release_tenant(scope)


async def _connect(p: Any, org: str, email: str) -> Any:
    user = _admin(email, org)
    started = await _call(p, user, "POST", "/integrations/api/zoho_books/start")
    assert started.status_code == 200, started.text
    state = parse_qs(urlsplit(started.json()["url"]).query)["state"][0]
    return await _call(p, user, "GET", "/integrations/api/zoho/callback", params={
        "code": S_CODE, "state": state, "location": "in",
        "accounts-server": "https://accounts.zoho.in"})


def _rows(p: Any, org: str) -> list[Any]:
    with p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT id::text, provider, owning_app, scope_kind, member_email, status, "
            "provider_meta, scopes, connected_by, credentials_encrypted, updated_at "
            "FROM integration_connections WHERE organization_id = CAST(:o AS uuid) "
            "AND provider = 'api:zoho_books'"), {"o": org}).all()


def _revoked(p: Any) -> list[str]:
    return [parse_qs(r.content.decode()).get("token", [""])[0]
            for r in p.zoho.requests if r.url.path.endswith("/token/revoke")]


async def test_a_connect_writes_one_admin_row_with_public_facts_only(ns, app_engine) -> None:  # noqa: F811
    from gateway.connections.api import connect

    _assert_non_priv(app_engine)
    res = await _connect(ns, ns.org_a, ADMIN_A)
    assert res.status_code == 302 and res.headers["location"] == "/integrations?api_connected=zoho_books", res.text
    (row,) = _rows(ns, ns.org_a)
    assert (row.provider, row.owning_app, row.scope_kind, row.member_email, row.status) == (
        "api:zoho_books", "integrations", "org", None, "connected")
    assert row.connected_by == ADMIN_A
    assert tuple(row.scopes) == connect.ZOHO_BOOKS_SCOPES
    # API-11: client_id is a public key of a client credentials row only.
    assert set(row.provider_meta) == set(connect.PUBLIC_META_KEYS) - {
        connect.META_CLIENT_ID, connect.META_SOURCE_ORG_ID}
    assert row.provider_meta["grant"] == "admin"
    assert row.provider_meta["organization_id"] == "60001"
    assert row.credentials_encrypted
    for plain in (S_ACCESS, S_REFRESH, S_CODE, S_SECRET):
        assert plain not in str(row.provider_meta)
        assert plain not in row.credentials_encrypted
    status = await _call(ns, _admin(ADMIN_A, ns.org_a), "GET", "/integrations/api/zoho_books")
    assert status.json()["connected"] is True and status.json()["organization_id"] == "60001"


async def test_org_b_cannot_see_or_pick_org_a(ns, app_engine) -> None:  # noqa: F811
    from acb_common.db import tenant_session
    from gateway.connections import store

    _assert_non_priv(app_engine)
    assert (await _connect(ns, ns.org_a, ADMIN_A)).status_code == 302
    seen_b = await _call(ns, _admin(ADMIN_B, ns.org_b), "GET", "/integrations/api/zoho_books")
    assert seen_b.status_code == 200 and seen_b.json()["connected"] is False
    async with tenant_engine_scope(_app_dsn(ns)):
        async with tenant_session(ns.org_b) as db:
            foreign = await store.get(db, ns.org_a, "api:zoho_books", "integrations")
            blob = await store.load_credential(db, ns.org_a, "api:zoho_books", "integrations")
        async with tenant_session(ns.org_a) as db:
            own = await store.load_credential(db, ns.org_a, "api:zoho_books", "integrations")
    assert foreign is None and blob is None
    assert own is not None and own.refresh_token == S_REFRESH

    # A pending pick of org A: org B gets nothing, and org A's entry stays.
    ns.books.organizations = [{"organization_id": "60001", "name": "A1"},
                              {"organization_id": "60002", "name": "A2"}]
    pending = await _connect(ns, ns.org_a, ADMIN_A)
    pick = pending.headers["location"].split("api_pick=", 1)[1]
    peek_b = await _call(ns, _admin(ADMIN_A, ns.org_b), "GET", "/integrations/api/zoho_books",
                         params={"pick": pick})
    assert peek_b.json()["choices"] == []
    taken_b = await _call(ns, _admin(ADMIN_A, ns.org_b), "POST",
                          "/integrations/api/zoho_books/pick",
                          body={"pick": pick, "zoho_organization_id": "60002"})
    assert taken_b.status_code == 400 and taken_b.json()["detail"] == "invalid_pick"
    # API-5 review, P2: org B cannot cancel org A's pending pick either.
    cancel_b = await _call(ns, _admin(ADMIN_A, ns.org_b), "POST",
                           "/integrations/api/zoho_books/cancel", body={"pick": pick})
    assert cancel_b.status_code == 200 and cancel_b.json() == {"cancelled": False}
    assert _rows(ns, ns.org_b) == []
    done = await _call(ns, _admin(ADMIN_A, ns.org_a), "POST", "/integrations/api/zoho_books/pick",
                       body={"pick": pick, "zoho_organization_id": "60002"})
    assert done.status_code == 200, done.text
    (row,) = _rows(ns, ns.org_a)
    assert row.provider_meta["organization_id"] == "60002"


async def test_a_reconnect_updates_the_one_row_and_revokes_the_old_token(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    assert (await _connect(ns, ns.org_a, ADMIN_A)).status_code == 302
    (first,) = _rows(ns, ns.org_a)
    ns.zoho.requests.clear()
    ns.zoho.token_body = {"access_token": S_ACCESS, "refresh_token": S_REFRESH_2,
                          "expires_in": 3600, "api_domain": "https://www.zohoapis.in"}
    assert (await _connect(ns, ns.org_a, ADMIN_A)).status_code == 302
    (second,) = _rows(ns, ns.org_a)
    assert second.id == first.id, "a reconnect must update the row and add none"
    assert second.credentials_encrypted != first.credentials_encrypted
    assert _revoked(ns) == [S_REFRESH]


async def test_a_failed_test_read_leaves_the_older_row_unchanged(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    assert (await _connect(ns, ns.org_a, ADMIN_A)).status_code == 302
    (before,) = _rows(ns, ns.org_a)
    ns.zoho.requests.clear()
    ns.zoho.token_body = {"access_token": S_ACCESS, "refresh_token": S_REFRESH_2,
                          "expires_in": 3600, "api_domain": "https://www.zohoapis.in"}
    ns.books.invoice_status = 403
    res = await _connect(ns, ns.org_a, ADMIN_A)
    assert res.headers["location"] == "/integrations?api_connect_error=test_read_failed"
    (after,) = _rows(ns, ns.org_a)
    assert after == before, "a failed test read must not touch the older row"
    assert _revoked(ns) == [S_REFRESH_2]


async def test_the_console_disconnects_the_row_and_revokes(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    assert (await _connect(ns, ns.org_a, ADMIN_A)).status_code == 302
    (row,) = _rows(ns, ns.org_a)
    row_id = f"api:zoho_books:{row.id}"
    ns.zoho.requests.clear()
    foreign = await _call(ns, _admin(ADMIN_B, ns.org_b), "POST",
                          f"/integrations/connections/{row_id}/disconnect")
    assert foreign.status_code == 404, foreign.text
    assert _revoked(ns) == []
    listed = await _call(ns, _admin(ADMIN_A, ns.org_a), "GET", "/integrations/connections")
    assert row_id in {c["id"] for c in listed.json()["connections"]}
    gone = await _call(ns, _admin(ADMIN_A, ns.org_a), "POST",
                       f"/integrations/connections/{row_id}/disconnect")
    assert gone.status_code == 200, gone.text
    assert gone.json()["status"] == "disconnected"
    (after,) = _rows(ns, ns.org_a)
    assert after.status == "disconnected" and after.credentials_encrypted is None
    assert _revoked(ns) == [S_REFRESH]
    again = await _call(ns, _admin(ADMIN_A, ns.org_a), "POST",
                        f"/integrations/connections/{row_id}/disconnect")
    assert again.status_code == 200 and _revoked(ns) == [S_REFRESH]


# ── FLOW-4 (§2.11, AC9 to AC11): a reconnect keeps the organization ───────


_TWO = [{"organization_id": "60001", "name": "A1"}, {"organization_id": "60002", "name": "A2"}]


@pytest.fixture
def flow4(ns, monkeypatch):
    """The switch on for org A and org B, and a second token for a reconnect."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "api_reconnect_orgs", "*", raising=False)
    return ns


def _second_token(p: Any) -> None:
    p.zoho.requests.clear()
    p.zoho.token_body = {"access_token": S_ACCESS, "refresh_token": S_REFRESH_2,
                         "expires_in": 3600, "api_domain": "https://www.zohoapis.in"}


def _set_meta(p: Any, org: str, **meta: str) -> None:
    import json

    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE integration_connections SET provider_meta = provider_meta || "
            "CAST(:m AS jsonb) WHERE organization_id = CAST(:o AS uuid) "
            "AND provider = 'api:zoho_books'"), {"m": json.dumps(meta), "o": org})


async def _off(p: Any, org: str, email: str) -> None:
    (row,) = _rows(p, org)
    res = await _call(p, _admin(email, org), "POST",
                      f"/integrations/connections/api:zoho_books:{row.id}/disconnect")
    assert res.json()["status"] == "disconnected", res.text


async def test_flow4_disconnect_then_reconnect_keeps_the_organization_and_the_grant(
        flow4, app_engine) -> None:  # noqa: F811
    from acb_common.db import tenant_session
    from gateway.connections import store

    _assert_non_priv(app_engine)
    flow4.books.organizations = [_TWO[1]]
    assert (await _connect(flow4, flow4.org_a, ADMIN_A)).status_code == 302
    _set_meta(flow4, flow4.org_a, grant="member")
    (first,) = _rows(flow4, flow4.org_a)
    await _off(flow4, flow4.org_a, ADMIN_A)
    _second_token(flow4)
    flow4.books.organizations = _TWO
    res = await _connect(flow4, flow4.org_a, ADMIN_A)
    assert res.headers["location"] == "/integrations?api_connected=zoho_books"
    (row,) = _rows(flow4, flow4.org_a)
    assert (row.id, row.status) == (first.id, "connected")
    assert row.provider_meta["organization_id"] == "60002"
    assert row.provider_meta["grant"] == "member"
    assert _revoked(flow4) == [], "the disconnect revoked the old token before"
    # The sealed blob holds the same grant, so a refresh does not undo it.
    async with tenant_engine_scope(_app_dsn(flow4)), tenant_session(flow4.org_a) as db:
        blob = await store.load_credential(db, flow4.org_a, "api:zoho_books", "integrations")
        assert blob is not None and blob.refresh_token == S_REFRESH_2
        assert blob.provider_meta["grant"] == "member"
        await store.update_tokens(db, flow4.org_a, row.id, blob)
    (after,) = _rows(flow4, flow4.org_a)
    assert after.provider_meta == row.provider_meta


async def test_flow4_a_save_of_another_admin_under_the_lock_is_not_overwritten(
        flow4, app_engine) -> None:  # noqa: F811
    """Two real sessions. The other one holds the connect lock while the
    callback waits for it, and it commits another organization."""
    import asyncio

    _assert_non_priv(app_engine)
    assert (await _connect(flow4, flow4.org_a, ADMIN_A)).status_code == 302
    await _off(flow4, flow4.org_a, ADMIN_A)
    _second_token(flow4)
    flow4.books.organizations = _TWO
    waits = text("SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted "
                 "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())")
    other = flow4.admin_engine.connect()
    try:
        other.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                      {"k": f"api.connect:{flow4.org_a}:api:zoho_books"})
        running = asyncio.create_task(_connect(flow4, flow4.org_a, ADMIN_A))
        for _ in range(200):
            with flow4.admin_engine.connect() as c:
                if c.execute(waits).scalar():
                    break
            assert not running.done(), "the callback did not wait for the lock"
            await asyncio.sleep(0.05)
        else:
            raise AssertionError("the callback never reached the lock")
        other.execute(text(
            "UPDATE integration_connections SET status = 'connected', provider_meta = "
            "provider_meta || '{\"organization_id\": \"60002\"}'::jsonb "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = 'api:zoho_books'"),
            {"o": flow4.org_a})
        other.commit()
        res = await asyncio.wait_for(running, 30)
    finally:
        other.close()
    assert "api_pick=" in res.headers["location"], "no person chose 60001, so the admin picks"
    (row,) = _rows(flow4, flow4.org_a)
    assert row.provider_meta["organization_id"] == "60002"
    assert _revoked(flow4) == [], "the sheet needs the new token"


async def test_flow4_the_row_of_org_a_never_decides_for_org_b(flow4, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    flow4.books.organizations = [_TWO[1]]
    assert (await _connect(flow4, flow4.org_a, ADMIN_A)).status_code == 302
    await _off(flow4, flow4.org_a, ADMIN_A)
    flow4.books.organizations = _TWO
    res = await _connect(flow4, flow4.org_b, ADMIN_B)
    pick = res.headers["location"].split("api_pick=", 1)[1]
    seen = await _call(flow4, _admin(ADMIN_B, flow4.org_b), "GET",
                       "/integrations/api/zoho_books", params={"pick": pick})
    assert len(seen.json()["choices"]) == 2
    assert seen.json()["previous_organization_id"] is None
    assert _rows(flow4, flow4.org_b) == []


async def _bell(p: Any, org: str, email: str, *, manage: bool = True) -> list[dict[str, Any]]:
    """The ``connection_attention`` items of the `integrations` needs source."""
    from acb_auth import UserContext, UserRole, build_access
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.shell import needs as shell

    user = UserContext(
        email=email, role=UserRole.EMPLOYEE, organization_id=org,
        access=build_access(["feature:integrations"]
                            + (["integrations:manage"] if manage else [])))
    token = bind_tenant(org)
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            found = await shell.run_providers(user, [shell.REGISTRY["integrations"]],
                                              budget_s=10.0, timeout_s=10.0, event="shell.needs")
    finally:
        release_tenant(token)
    return [i for i in shell.needs_answer(found, shell.DEFAULT_LIMIT)["items"]
            if i["kind"] == "connection_attention"]


async def test_flow6_one_bell_item_until_the_state_changes(flow4, app_engine) -> None:  # noqa: F811
    """FLOW-6 (task 5245): two moves into one state give one item. A leave
    takes it away, and a return gives it again. Org B and a member without
    the right get none."""
    from acb_common.db import tenant_session
    from gateway.connections import store

    _assert_non_priv(app_engine)
    org = flow4.org_a
    assert (await _connect(flow4, org, ADMIN_A)).status_code == 302
    (row,) = _rows(flow4, org)
    assert await _bell(flow4, org, ADMIN_A) == [], "a connection that works gives no item"

    async def _refused() -> None:
        async with tenant_engine_scope(_app_dsn(flow4)), tenant_session(org) as db:
            await store.mark_needs_reconnect(db, org, row.id, "invalid_grant")

    await _refused()
    [first] = await _bell(flow4, org, ADMIN_A)
    assert first["id"] == "integrations:api:zoho_books:reconnect"
    assert first["href"] == "/integrations?view=apis&connect=zoho_books"
    (before,) = _rows(flow4, org)
    await _refused()
    (after,) = _rows(flow4, org)
    assert after.updated_at > before.updated_at, "the second failure wrote the row"
    assert await _bell(flow4, org, ADMIN_A) == [first]
    assert await _bell(flow4, org, ADMIN_A, manage=False) == []
    assert await _bell(flow4, flow4.org_b, ADMIN_B) == []

    _second_token(flow4)
    assert (await _connect(flow4, org, ADMIN_A)).status_code == 302
    assert await _bell(flow4, org, ADMIN_A) == [], "a new sign-in removes the item"
    await _refused()
    assert await _bell(flow4, org, ADMIN_A) == [first]
    await _off(flow4, org, ADMIN_A)
    assert await _bell(flow4, org, ADMIN_A) == [], "a disconnect removes the item"


async def test_flow6_a_missing_scope_asks_for_more_access(flow4, app_engine) -> None:  # noqa: F811
    from acb_common.db import tenant_session
    from gateway.connections import store

    org = flow4.org_a
    assert (await _connect(flow4, org, ADMIN_A)).status_code == 302
    (row,) = _rows(flow4, org)
    with flow4.admin_engine.begin() as c:
        c.execute(text("UPDATE integration_connections SET scopes = scopes[2:] "
                       "WHERE id = CAST(:id AS uuid)"), {"id": row.id})
    [first] = await _bell(flow4, org, ADMIN_A)
    assert first["id"] == "integrations:api:zoho_books:more_access"
    # The connection still works, so a token refresh writes the row each hour.
    async with tenant_engine_scope(_app_dsn(flow4)), tenant_session(org) as db:
        blob = await store.load_credential(db, org, "api:zoho_books", "integrations")
        await store.update_tokens(db, org, row.id, blob)
    assert await _bell(flow4, org, ADMIN_A) == [first]


def test_the_row_needs_no_new_migration() -> None:
    """The row fits migration 245: no CHECK names a provider or an app."""
    found = [p for p in sorted(_MIGRATIONS.glob("*.sql"))
             if p.name != "schema.generated.sql"
             and "CREATE TABLE IF NOT EXISTS integration_connections" in p.read_text(encoding="utf-8")]
    assert len(found) == 1
    sql = found[0].read_text(encoding="utf-8")
    assert "provider IN" not in sql and "owning_app IN" not in sql


# ── API-11: Salesforce, against the real database (§2.13, SF3 and SF7) ──────


@pytest.fixture
def sf(promoted, monkeypatch):  # noqa: F811 - a fixture
    """The promoted catalog, the flag on, a fake Salesforce on the wire and a
    fake Redis for the limiter. The ``api:salesforce`` rows go after."""
    import acb_llm.key_store as key_store
    from acb_common import get_settings
    from gateway import outbound_guard
    from gateway.routes import integrations_api_connect as routes

    from tests.unit import _api_call_fakes as f
    from tests.unit.test_api_connect_salesforce import SalesforceWire

    settings = get_settings()
    monkeypatch.setattr(settings, "api_connections_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "acb_master_key", "api11-r8-master-key-for-the-blob",
                        raising=False)
    monkeypatch.setattr(key_store, "_store", None)
    monkeypatch.setattr(routes, "audit_integration_api", lambda *a, **k: None)
    wire = SalesforceWire(tokens=[f"SENTINEL-API11-R8-ACCESS-{n}-0a1b2c" for n in range(8)])
    monkeypatch.setattr(outbound_guard, "_resolve", wire.resolve)
    monkeypatch.setattr(outbound_guard, "send", wire.send)
    f.use_redis(monkeypatch, f.FakeRedis())
    promoted.sf = wire
    yield promoted
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            c.execute(text(
                "DELETE FROM integration_connections WHERE organization_id = CAST(:o AS uuid) "
                "AND provider = 'api:salesforce'"), {"o": org})


async def _sf_call(p: Any, user: Any, method: str, path: str, *, body: dict | None = None) -> Any:
    """One request through the three real routers, as *user*."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from fastapi import FastAPI
    from gateway.routes import api_connections, integrations_connections
    from gateway.routes import integrations_api_connect as routes

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = FastAPI()
    for router in (routes.router, integrations_connections.router, api_connections.router):
        app.include_router(router)
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway.test",
        ) as client:
            return await client.request(method, path, json=body)
    finally:
        release_tenant(scope)


def _sf_admin(email: str, org: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=build_access(["feature:integrations", "integrations:manage",
                             "integrations:use:*", "admin:members:read"]),
        organization_id=org,
    )


async def _sf_connect(p: Any, org: str, email: str) -> Any:
    from tests.unit.test_api_connect_salesforce import CLIENT_ID, HOST, S_SECRET

    return await _sf_call(p, _sf_admin(email, org), "POST", "/integrations/api/salesforce/connect",
                          body={"domain": HOST, "client_id": CLIENT_ID, "client_secret": S_SECRET})


def _sf_rows(p: Any, org: str) -> list[Any]:
    with p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT id::text, provider, owning_app, scope_kind, status, provider_meta, scopes, "
            "last_error, credentials_encrypted FROM integration_connections "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = 'api:salesforce'"),
            {"o": org}).all()


async def test_sf3_connect_read_and_refresh_on_the_real_store(sf, app_engine, monkeypatch) -> None:  # noqa: F811
    from datetime import timedelta

    from gateway.crm_sources.zoho import auth

    from tests.unit.test_api_connect_salesforce import CLIENT_ID, HOST, ORIGIN, S_SECRET

    _assert_non_priv(app_engine)
    res = await _sf_connect(sf, sf.org_a, ADMIN_A)
    assert res.status_code == 200 and res.json()["connected"] is True, res.text
    (row,) = _sf_rows(sf, sf.org_a)
    assert (row.provider, row.owning_app, row.scope_kind, row.status) == (
        "api:salesforce", "integrations", "org", "connected")
    assert set(row.provider_meta) == {"api_domain", "client_id", "template_version",
                                      "ops_hash", "grant"}
    assert row.provider_meta["api_domain"] == ORIGIN and row.provider_meta["client_id"] == CLIENT_ID
    first_token = "SENTINEL-API11-R8-ACCESS-0-0a1b2c"
    for plain in (S_SECRET, first_token):
        assert plain not in str(row.provider_meta) and plain not in row.credentials_encrypted

    # A call through the read route goes to the sealed host with the token.
    sf.sf.sent.clear()
    read = await _sf_call(sf, _sf_admin(ADMIN_A, sf.org_a), "POST",
                          "/connections/api/salesforce/read",
                          body={"op": "list_recent", "args": {"limit": "5"}})
    assert read.status_code == 200, read.text
    assert read.json()["data"][0]["Name"] == "Acme"
    (call,) = sf.sf.sent
    assert call.host == HOST and call.headers["Authorization"] == f"Bearer {first_token}"

    # After the expiry, the gateway asks the sealed host for a new token,
    # stores it, and calls with it.
    later = auth.utcnow() + timedelta(minutes=15)
    monkeypatch.setattr(auth, "utcnow", lambda: later)
    sf.sf.sent.clear()
    again = await _sf_call(sf, _sf_admin(ADMIN_A, sf.org_a), "POST",
                           "/connections/api/salesforce/read",
                           body={"op": "list_recent", "args": {"limit": "5"}})
    assert again.status_code == 200, again.text
    post, call = sf.sf.sent
    assert (post.host, post.method) == (HOST, "POST") and post.url.endswith("/services/oauth2/token")
    assert call.headers["Authorization"] == "Bearer SENTINEL-API11-R8-ACCESS-1-0a1b2c"
    (refreshed,) = _sf_rows(sf, sf.org_a)
    assert refreshed.credentials_encrypted != row.credentials_encrypted
    assert refreshed.status == "connected"

    # invalid_client_id at the next refresh: the row needs a reconnect, and
    # nothing retries.
    even_later = later + timedelta(minutes=15)
    monkeypatch.setattr(auth, "utcnow", lambda: even_later)
    sf.sf.token_error = "invalid_client_id"
    dead = await _sf_call(sf, _sf_admin(ADMIN_A, sf.org_a), "POST",
                          "/connections/api/salesforce/read",
                          body={"op": "list_recent", "args": {"limit": "5"}})
    assert dead.status_code == 409 and dead.json()["detail"]["code"] == "needs_reconnect"
    (marked,) = _sf_rows(sf, sf.org_a)
    assert (marked.status, marked.last_error) == ("needs_reconnect", "invalid_client_id")
    sf.sf.sent.clear()
    stays = await _sf_call(sf, _sf_admin(ADMIN_A, sf.org_a), "POST",
                           "/connections/api/salesforce/read",
                           body={"op": "list_recent", "args": {"limit": "5"}})
    assert stays.status_code == 409 and sf.sf.token_posts() == [], "a dead client is never retried"


async def test_sf7_org_b_cannot_see_call_or_disconnect_org_a(sf, app_engine) -> None:  # noqa: F811
    from acb_common.db import tenant_session
    from gateway.connections import store

    from tests.unit.test_api_connect_salesforce import HOST

    _assert_non_priv(app_engine)
    assert (await _sf_connect(sf, sf.org_a, ADMIN_A)).status_code == 200
    (row,) = _sf_rows(sf, sf.org_a)
    admin_b = _sf_admin(ADMIN_B, sf.org_b)
    seen = await _sf_call(sf, admin_b, "GET", "/integrations/api/salesforce")
    assert seen.status_code == 200 and seen.json()["connected"] is False
    assert seen.json()["domain"] is None
    sf.sf.sent.clear()
    called = await _sf_call(sf, admin_b, "POST", "/connections/api/salesforce/read",
                            body={"op": "list_recent", "args": {"limit": "1"}})
    assert called.status_code == 404 and sf.sf.sent == []
    gone = await _sf_call(sf, admin_b, "POST",
                          f"/integrations/connections/api:salesforce:{row.id}/disconnect")
    assert gone.status_code == 404 and sf.sf.revoked() == []
    async with tenant_engine_scope(_app_dsn(sf)), tenant_session(sf.org_b) as db:
        assert await store.get(db, sf.org_a, "api:salesforce", "integrations") is None
        assert await store.load_credential(db, sf.org_a, "api:salesforce", "integrations") is None
    (still,) = _sf_rows(sf, sf.org_a)
    assert still.status == "connected"
    # Org A's own disconnect revokes at the sealed host and drops the blob (SF9).
    own = await _sf_call(sf, _sf_admin(ADMIN_A, sf.org_a), "POST",
                         f"/integrations/connections/api:salesforce:{row.id}/disconnect")
    assert own.status_code == 200 and own.json()["status"] == "disconnected", own.text
    (after,) = _sf_rows(sf, sf.org_a)
    assert after.credentials_encrypted is None
    assert sf.sf.revoked() == [(HOST, "SENTINEL-API11-R8-ACCESS-0-0a1b2c")]
