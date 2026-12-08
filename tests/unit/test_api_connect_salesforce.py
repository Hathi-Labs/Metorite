"""API-11: Salesforce, a host for each customer, hermetic (task 4596, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.13 (SF2 to SF6, SF9). The
routes are ``gateway/routes/integrations_api_connect.py``. The token request,
the refresh and the revoke are in ``gateway/connections/api_egress.py``. The
pure host rule is ``template.suffix_host``.

Salesforce is :class:`SalesforceWire`, a fake of ``outbound_guard.send`` and
``outbound_guard._resolve``. So ``request_https`` and ``check_mcp_url`` run for
real, and no socket opens. The store is an in-memory fake.
``test_api_connect_r8.py`` runs the real SQL (SF3, SF7).

Mutation table. Each mutation was made on 2026-11-30, and the named test
failed: 7 of 7 killed.

| # | Mutation | Test that fails |
|---|---|---|
| M1 | the connect route reads ``domain`` with no host rule | ``test_sf2_a_host_off_the_rule_is_refused_at_connect_with_no_request`` |
| M2 | ``ready`` takes the plain column when the sealed host is absent or differs | ``test_sf2_a_tampered_plain_column_host_gets_no_request`` |
| M3 | the refresher reads the host from the row | ``test_sf2_the_refresh_checks_the_sealed_host_before_the_secret_goes`` |
| M4 | ``client_token`` skips the ``instance_url`` check | ``test_sf4_an_instance_url_of_another_host_writes_no_row`` |
| M5 | a failed test read still saves | ``test_sf4_a_failed_test_read_writes_no_row_and_revokes`` |
| M6 | the router loses its flag dependency | ``test_sf6_the_flag_off_is_404_before_the_permission_for_any_body`` |
| M7 | the disconnect revokes at the plain-column host | ``test_sf9_the_disconnect_revokes_at_the_sealed_host_and_drops_the_blob`` |
"""

from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

pytest.importorskip("gateway.routes.integrations_api_connect", reason="gateway not installed")

import structlog
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from fastapi import FastAPI
from gateway import outbound_guard
from gateway.connections import api_egress, store
from gateway.connections.api import CLIENT_HOSTS, call, connect
from gateway.connections.api.salesforce import SALESFORCE
from gateway.crm_sources.base import NeedsReconnect, SourceCredential, UntrustedHost
from gateway.crm_sources.zoho import auth
from gateway.routes import integrations_api_connect as routes

ORG_A = "0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de5f01"
ADMIN = "admin@api11.test"
HOST = "acme-dev-ed.develop.my.salesforce.com"
ORIGIN = f"https://{HOST}"
OTHER = "https://other.my.salesforce.com"
CLIENT_ID = "3MVG9-API11-CLIENT-ID-0001"
S_SECRET = "SENTINEL-API11-SECRET-5b1d77c2"
S_ACCESS = "SENTINEL-API11-ACCESS-0e94a1f3"
S_ACCESS_2 = "SENTINEL-API11-ACCESS-2-77b0c5"
S_ACCESS_3 = "SENTINEL-API11-ACCESS-3-1c2d3e"
SENTINELS = (S_SECRET, S_ACCESS, S_ACCESS_2, S_ACCESS_3)
PUBLIC_IP = "136.146.0.10"


def _user(perms: list[str] | None = None, org: str = ORG_A) -> UserContext:
    return UserContext(
        email=ADMIN, role=UserRole.EMPLOYEE,
        access=build_access(perms if perms is not None else [
            "feature:integrations", "integrations:manage"]),
        organization_id=org,
    )


# ── Fakes ────────────────────────────────────────────────────────────────────


@dataclass
class Sent:
    host: str
    method: str
    url: str
    headers: dict[str, str]
    body: bytes


@dataclass
class SalesforceWire:
    """Salesforce behind ``outbound_guard.send``. It answers by path."""

    tokens: list[str] = field(default_factory=lambda: [S_ACCESS, S_ACCESS_2])
    token_status: int = 200
    token_error: str = ""
    instance_url: str | None = None
    recent_status: int = 200
    recent_body: bytes = b'[{"attributes":{"type":"Account"},"Id":"001000000000001AAA","Name":"Acme"}]'
    sent: list[Sent] = field(default_factory=list)
    resolved: list[str] = field(default_factory=list)

    def resolve(self, host: str, port: int) -> list[str]:
        self.resolved.append(host)
        return [PUBLIC_IP]

    async def send(self, target: outbound_guard.Target, method: str, *,
                   headers: dict[str, str] | None = None, content: Any = None,
                   json: Any = None, max_bytes: int | None = None) -> outbound_guard.Answer:
        # API-10c-P: an API read passes the 1 MiB answer cap of its op.
        url = str(target.url)
        self.sent.append(Sent(host=target.host, method=method, url=url,
                              headers=dict(headers or {}), body=content or b""))
        path = urlsplit(url).path
        if path == "/services/oauth2/token":
            if self.token_error:
                body = {"error": self.token_error, "error_description": f"bad {S_SECRET}"}
                return outbound_guard.Answer(status_code=400, body=_json(body))
            token = self.tokens.pop(0)
            body = {"access_token": token, "token_type": "Bearer",
                    "instance_url": self.instance_url or f"https://{target.host}",
                    "issued_at": "1764500000000", "signature": "x"}
            return outbound_guard.Answer(status_code=self.token_status, body=_json(body))
        if path == "/services/oauth2/revoke":
            return outbound_guard.Answer(status_code=200, body=b"")
        if path.endswith("/recent"):
            return outbound_guard.Answer(status_code=self.recent_status, body=self.recent_body)
        return outbound_guard.Answer(status_code=404, body=b"[]")

    def token_posts(self) -> list[Sent]:
        return [s for s in self.sent if urlsplit(s.url).path == "/services/oauth2/token"]

    def revoked(self) -> list[tuple[str, str]]:
        return [(s.host, parse_qs(s.body.decode())["token"][0])
                for s in self.sent if urlsplit(s.url).path == "/services/oauth2/revoke"]


def _json(value: Any) -> bytes:
    return json.dumps(value).encode()


@dataclass
class Registry:
    """The in-memory twin of the ``api:salesforce`` row of each org."""

    rows: dict[str, dict[str, Any]] = field(default_factory=dict)
    saves: list[dict[str, Any]] = field(default_factory=list)
    disconnects: list[str] = field(default_factory=list)

    def view(self, org: str) -> store.Connection | None:
        row = self.rows.get(org)
        if row is None:
            return None
        return store.Connection(
            id="0b0e8c1e-0000-4000-8000-00000000a11a", organization_id=org,
            provider=routes.SALESFORCE_PROVIDER, owning_app=routes.OWNING_APP, scope_kind="org",
            member_email=None, status=row["status"], provider_meta=dict(row["plain"]),
            scopes=(), connected_by=ADMIN, last_sync_at=None, last_error=None,
            created_at=None, updated_at=None,
        )

    @asynccontextmanager
    async def session(self, org: str) -> Any:
        yield _Db()

    async def get(self, db: Any, org: str, provider: str, owning_app: str, **kw: Any) -> Any:
        assert (provider, owning_app) == (routes.SALESFORCE_PROVIDER, routes.OWNING_APP)
        return self.view(org)

    async def load_credential_locked(self, db: Any, org: str, row_id: str) -> Any:
        row = self.rows.get(org)
        return row["credential"] if row and row["status"] != "disconnected" else None

    async def load_credential(self, db: Any, org: str, provider: str, owning_app: str,
                              **kw: Any) -> Any:
        return await self.load_credential_locked(db, org, "")

    async def save_credential(self, db: Any, org: str, provider: str, owning_app: str,
                              credential: SourceCredential, **kw: Any) -> Any:
        self.saves.append({"provider": provider, "owning_app": owning_app,
                           "credential": credential, **kw})
        self.rows[org] = {"status": "connected", "credential": credential,
                          "plain": dict(credential.provider_meta)}
        return self.view(org)

    async def disconnect(self, db: Any, org: str, row_id: str) -> Any:
        self.disconnects.append(org)
        self.rows[org].update(status="disconnected", credential=None)
        return self.view(org)


class _Db:
    async def execute(self, statement: Any, params: Any = None) -> Any:
        return None


@dataclass
class World:
    wire: SalesforceWire
    registry: Registry


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    import acb_llm.key_store as key_store

    settings = get_settings()
    monkeypatch.setattr(settings, "api_connections_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "acb_master_key", "api11-master-key-for-the-tests", raising=False)
    monkeypatch.setattr(key_store, "_store", None)
    wire = SalesforceWire()
    monkeypatch.setattr(outbound_guard, "_resolve", wire.resolve)
    monkeypatch.setattr(outbound_guard, "send", wire.send)
    registry = Registry()
    monkeypatch.setattr(routes, "tenant_session", registry.session)
    for name in ("get", "load_credential_locked", "load_credential", "save_credential",
                 "disconnect"):
        monkeypatch.setattr(store, name, getattr(registry, name))
    monkeypatch.setattr(routes, "audit_integration_api", lambda *a, **k: None)
    return World(wire=wire, registry=registry)


async def _call(who: UserContext, method: str, path: str, *, body: Any = None,
                content: bytes | None = None) -> httpx.Response:
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    async def _caller() -> Any:
        bind_tenant(who.organization_id)
        return who

    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway.test",
        ) as client:
            return await client.request(method, path, json=body, content=content)
    finally:
        release_tenant(scope)


def _body(**over: Any) -> dict[str, Any]:
    return {"domain": HOST, "client_id": CLIENT_ID, "client_secret": S_SECRET, **over}


async def _connect(**over: Any) -> httpx.Response:
    return await _call(_user(), "POST", "/integrations/api/salesforce/connect", body=_body(**over))


def _credential(origin: str = ORIGIN, access: str = S_ACCESS, *,
                expires_at: datetime | None = None) -> SourceCredential:
    return SourceCredential(
        access_token=access, refresh_token="",
        expires_at=expires_at or datetime.now(UTC) + timedelta(minutes=10),
        provider_meta={**connect.client_meta(SALESFORCE, ORIGIN, CLIENT_ID),
                       auth.META_API_DOMAIN: origin},
        client_secret=S_SECRET,
    )


# ── SF6: the flag and the permission ────────────────────────────────────────


@pytest.mark.parametrize("content", [b"not json", b"", b'{"domain": 1}', _json(_body())])
async def test_sf6_the_flag_off_is_404_before_the_permission_for_any_body(
    world: World, monkeypatch: pytest.MonkeyPatch, content: bytes,
) -> None:
    monkeypatch.setattr(get_settings(), "api_connections_orgs", "", raising=False)
    nobody = _user(perms=[])
    for who in (_user(), nobody):
        res = await _call(who, "POST", "/integrations/api/salesforce/connect", content=content)
        assert res.status_code == 404, res.text
        status = await _call(who, "GET", "/integrations/api/salesforce")
        assert status.status_code == 404
    assert world.wire.sent == [] and world.registry.saves == []


async def test_sf6_no_manage_permission_is_403(world: World) -> None:
    member = _user(perms=["feature:integrations", "integrations:use:*"])
    assert (await _call(member, "POST", "/integrations/api/salesforce/connect",
                        body=_body())).status_code == 403
    assert (await _call(member, "GET", "/integrations/api/salesforce")).status_code == 403
    assert world.wire.sent == []


# ── SF2: the host rule ──────────────────────────────────────────────────────

BAD_HOSTS = [
    "acme.salesforce.com",
    "evil.com",
    "my.salesforce.com",
    "my.salesforce.com.evil.com",
    "acme.my.salesforce.com.evil.com",
    "ACME.my.salesforce.com",
    "acme.My.Salesforce.com",
    "acme.my.salesforce.com.",
    "admin@acme.my.salesforce.com",
    "https://user:pw@acme.my.salesforce.com",
    "acme.my.salesforce.com@evil.com",
    "evil.com\\acme.my.salesforce.com",
    "acme.my.salesforce.com\\@evil.com",
    "acme%2emy.salesforce.com",
    "acme.my%2esalesforce.com",
    "acme\uff0emy.salesforce.com",
    "acme\u3002my.salesforce.com",
    "ac me.my.salesforce.com",
    "acme .my.salesforce.com",
    "136.146.0.10",
    "acme.my.salesforce.com:443",
    "acme.my.salesforce.com:8443",
    "acme.my.salesforce.com/services",
    "acme.my.salesforce.com/",
    "acme.my.salesforce.com?x=1",
    "acme.my.salesforce.com#x",
    "xn--acme.my.salesforce.com",
    "acme.unknown.my.salesforce.com",
    "acme.develop.sandbox.my.salesforce.com",
    "http://acme.my.salesforce.com",
    "https://https://acme.my.salesforce.com",
    "-acme.my.salesforce.com",
    "a" * 64 + ".my.salesforce.com",
    "",
]


@pytest.mark.parametrize("domain", BAD_HOSTS)
async def test_sf2_a_host_off_the_rule_is_refused_at_connect_with_no_request(
    world: World, domain: str,
) -> None:
    if domain == "acme.my.salesforce.com/":
        # One trailing slash is trimmed (§2.13). Two are not.
        domain = "acme.my.salesforce.com//"
    res = await _connect(domain=domain)
    assert res.status_code == 422 and res.json() == {"detail": "bad_domain"}, res.text
    assert world.wire.sent == [] and world.wire.resolved == [], "no socket and no lookup"
    assert world.registry.saves == []


@pytest.mark.parametrize("domain", BAD_HOSTS)
def test_sf2_a_host_off_the_rule_is_refused_at_call(domain: str) -> None:
    for origin in (domain, f"https://{domain}"):
        with pytest.raises(UntrustedHost):
            call.check_host(SALESFORCE, origin, CLIENT_HOSTS)
        with pytest.raises(UntrustedHost):
            connect.template_host(SALESFORCE, origin)


@pytest.mark.parametrize("domain", [
    HOST, f"https://{HOST}", f"  https://{HOST}/ ", "acme.my.salesforce.com",
    "acme--uat.sandbox.my.salesforce.com", "a1.scratch.my.salesforce.com",
])
def test_sf2_a_host_of_the_rule_passes(domain: str) -> None:
    origin = connect.admin_host(SALESFORCE, domain)
    assert origin is not None and origin.startswith("https://")
    assert call.check_host(SALESFORCE, origin, CLIENT_HOSTS) == origin


@pytest.mark.parametrize("origin", [f"https://{h}" for h in BAD_HOSTS] + [HOST])
async def test_sf2_the_refresh_checks_the_sealed_host_before_the_secret_goes(
    world: World, origin: str,
) -> None:
    expired = _credential(origin, expires_at=datetime.now(UTC) - timedelta(minutes=1))
    with pytest.raises(UntrustedHost):
        await api_egress.refresher(SALESFORCE)(expired)
    assert world.wire.sent == [] and world.wire.resolved == []


async def test_sf2_a_tampered_plain_column_host_gets_no_request(
    world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gateway.connections import shared_token

    from tests.unit import _api_call_fakes as f

    sealed = _credential()
    tampered = {**sealed.provider_meta, auth.META_API_DOMAIN: OTHER}
    row = _row(tampered)

    async def _get(db: Any, org: str, provider: str, owning_app: str, **kw: Any) -> Any:
        return row

    async def _fresh(org: str, **kw: Any) -> Any:
        return sealed

    f.flag(monkeypatch)
    f.use_redis(monkeypatch, f.FakeRedis())
    from gateway.routes import api_connections

    monkeypatch.setattr(api_connections, "tenant_session", world.registry.session)
    monkeypatch.setattr(store, "get", _get)
    monkeypatch.setattr(shared_token, "fresh_credential", _fresh)
    res = await f.call(f.user(org=ORG_A), "POST", "/connections/api/salesforce/read",
                       body={"op": "list_recent", "args": {"limit": "1"}})
    assert res.status_code == 502 and res.json()["detail"]["code"] == "untrusted_host", res.text
    assert world.wire.sent == []


def _row(meta: dict[str, str]) -> store.Connection:
    return store.Connection(
        id="0b0e8c1e-0000-4000-8000-00000000a11b", organization_id=ORG_A,
        provider="api:salesforce", owning_app="integrations", scope_kind="org",
        member_email=None, status="connected", provider_meta=meta, scopes=(),
        connected_by=ADMIN, last_sync_at=None, last_error=None, created_at=None, updated_at=None)


# ── SF3: connect, test read, one row, and the refresh ───────────────────────


async def test_sf3_a_connect_gets_a_token_reads_once_and_saves_one_admin_row(world: World) -> None:
    res = await _connect(domain=f" https://{HOST}/ ")
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["connected"] is True and out["domain"] == HOST and out["grant"] == "admin"
    assert out["card"] is not None
    (save,) = world.registry.saves
    assert (save["provider"], save["owning_app"], tuple(save["scopes"])) == (
        "api:salesforce", "integrations", ())
    cred = save["credential"]
    assert cred.access_token == S_ACCESS and cred.client_secret == S_SECRET
    assert cred.refresh_token == ""
    assert cred.provider_meta == connect.client_meta(SALESFORCE, ORIGIN, CLIENT_ID)
    assert set(cred.provider_meta) == {"api_domain", "client_id", "template_version",
                                       "ops_hash", "grant"}
    assert cred.provider_meta["api_domain"] == ORIGIN
    life = cred.expires_at - datetime.now(UTC)
    assert timedelta(seconds=590) < life <= timedelta(seconds=600)
    token, read = world.wire.sent
    assert (token.method, token.url, token.host) == ("POST", f"{ORIGIN}/services/oauth2/token", HOST)
    assert parse_qs(token.body.decode()) == {
        "grant_type": ["client_credentials"], "client_id": [CLIENT_ID],
        "client_secret": [S_SECRET]}
    assert (read.method, read.url) == ("GET", f"{ORIGIN}/services/data/v62.0/recent?limit=1")
    assert read.headers["Authorization"] == f"Bearer {S_ACCESS}"
    status = await _call(_user(), "GET", "/integrations/api/salesforce")
    assert status.json()["connected"] is True and status.json()["domain"] == HOST


async def test_sf3_the_refresh_asks_the_sealed_host_for_a_new_token(world: World) -> None:
    expired = _credential(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    assert auth.needs_refresh(expired, datetime.now(UTC))
    assert auth.needs_refresh(_credential(expires_at=datetime.now(UTC) + timedelta(minutes=4)),
                              datetime.now(UTC))
    fresh = await api_egress.refresher(SALESFORCE)(expired)
    assert fresh.access_token == S_ACCESS and fresh.client_secret == S_SECRET
    assert fresh.provider_meta == expired.provider_meta
    (post,) = world.wire.sent
    assert post.host == HOST and parse_qs(post.body.decode())["client_id"] == [CLIENT_ID]


@pytest.mark.parametrize("code", ["invalid_client_id", "invalid_client", "invalid_grant"])
async def test_sf3_a_dead_client_at_a_refresh_needs_a_reconnect(world: World, code: str) -> None:
    world.wire.token_error = code
    with pytest.raises(NeedsReconnect) as caught:
        await api_egress.refresher(SALESFORCE)(_credential())
    assert caught.value.code == code
    assert S_SECRET not in str(caught.value)


# ── SF4: no row on a failure ────────────────────────────────────────────────


async def test_sf4_a_bad_key_writes_no_row(world: World) -> None:
    world.wire.token_error = "invalid_client"
    res = await _connect()
    assert res.status_code == 400 and res.json() == {"detail": "sign_in_refused"}
    assert world.registry.saves == []


async def test_sf4_a_failed_test_read_writes_no_row_and_revokes(world: World) -> None:
    world.wire.recent_status = 403
    res = await _connect()
    assert res.status_code == 502 and res.json() == {"detail": "test_read_failed"}
    assert world.registry.saves == []
    assert world.wire.revoked() == [(HOST, S_ACCESS)]


async def test_sf4_a_test_read_that_is_not_json_writes_no_row(world: World) -> None:
    world.wire.recent_body = b"<html>"
    assert (await _connect()).status_code == 502
    assert world.registry.saves == []


async def test_sf4_a_failed_test_read_keeps_the_older_row(world: World) -> None:
    assert (await _connect()).status_code == 200
    before = dict(world.registry.rows[ORG_A])
    world.wire.recent_status = 500
    assert (await _connect()).status_code == 502
    assert world.registry.rows[ORG_A] == before and len(world.registry.saves) == 1


@pytest.mark.parametrize("content", [
    b"not json", b"[]", b"null", _json({"domain": HOST, "client_id": CLIENT_ID}),
    _json({**_body(), "organization_id": "x"}), _json(_body(client_secret="short")),
    _json(_body(client_secret="has a space in it")), _json(_body(client_id=12345678)),
    _json(_body(client_secret="x" * 513)), _json(_body(client_secret="caf\u00e9-secret-1")),
    b"{" + b" " * 5000 + b"}",
])
async def test_sf4_a_bad_body_writes_no_row_and_echoes_nothing(world: World, content: bytes) -> None:
    res = await _call(_user(), "POST", "/integrations/api/salesforce/connect", content=content)
    assert res.status_code == 422 and res.json() == {"detail": "bad_body"}, res.text
    assert world.wire.sent == [] and world.registry.saves == []


@pytest.mark.parametrize("instance", [OTHER, f"{ORIGIN}/", "http://" + HOST, None])
async def test_sf4_an_instance_url_of_another_host_writes_no_row(
    world: World, instance: str | None,
) -> None:
    world.wire.instance_url = instance if instance is not None else "x"
    res = await _connect()
    assert res.status_code == 400 and res.json() == {"detail": "untrusted_host"}
    assert world.registry.saves == []
    # The new token goes back to the host that the request went to, and to no other.
    assert world.wire.revoked() == [(HOST, S_ACCESS)]
    assert {s.host for s in world.wire.sent} == {HOST}


# ── SF5: no secret and no token out ─────────────────────────────────────────


async def test_sf5_no_answer_log_or_public_fact_holds_the_secret_or_a_token(
    world: World, caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    world.wire.tokens = [S_ACCESS, S_ACCESS_2, S_ACCESS_3]
    texts: list[str] = []
    with structlog.testing.capture_logs() as events:
        texts.append((await _connect()).text)
        texts.append((await _connect()).text)  # a reconnect revokes the first token
        world.wire.recent_status = 403
        texts.append((await _connect()).text)
        world.wire.recent_status = 200
        world.wire.token_error = "invalid_client_id"
        texts.append((await _connect()).text)
        texts.append((await _call(_user(), "GET", "/integrations/api/salesforce")).text)
        world.wire.token_error = ""
        await routes.disconnect_salesforce(ORG_A)
    logged = json.dumps(events, default=str) + "\n".join(r.getMessage() for r in caplog.records)
    public = json.dumps([s["credential"].provider_meta for s in world.registry.saves])
    for sentinel in SENTINELS:
        assert sentinel not in logged
        assert sentinel not in public
        assert all(sentinel not in t for t in texts)
        assert all(sentinel not in repr(s["credential"]) for s in world.registry.saves)


# ── SF9: the disconnect and the reconnect ───────────────────────────────────


async def test_sf9_the_disconnect_revokes_at_the_sealed_host_and_drops_the_blob(world: World) -> None:
    assert (await _connect()).status_code == 200
    # Someone writes another host into the plain column. The revoke ignores it.
    world.registry.rows[ORG_A]["plain"][auth.META_API_DOMAIN] = OTHER
    world.wire.sent.clear()
    after = await routes.disconnect_salesforce(ORG_A)
    assert after is not None and after.status == "disconnected"
    assert world.wire.revoked() == [(HOST, S_ACCESS)]
    assert world.registry.rows[ORG_A]["credential"] is None
    assert await routes.disconnect_salesforce(ORG_A) is not None
    assert world.wire.revoked() == [(HOST, S_ACCESS)], "a second call revokes nothing"


async def test_sf9_a_reconnect_revokes_the_older_token(world: World) -> None:
    assert (await _connect()).status_code == 200
    world.wire.sent.clear()
    assert (await _connect()).status_code == 200
    assert world.registry.rows[ORG_A]["credential"].access_token == S_ACCESS_2
    assert world.wire.revoked() == [(HOST, S_ACCESS)]


async def test_sf9_the_console_disconnect_has_the_salesforce_branch(
    world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from gateway.routes import integrations_connections as ic

    assert (await _connect()).status_code == 200
    world.wire.sent.clear()
    view = world.registry.view(ORG_A)

    async def _by_id(db: Any, org: str, key: str) -> Any:
        return view if key == view.id else None

    monkeypatch.setattr(ic, "tenant_session", world.registry.session)
    monkeypatch.setattr(store, "get_by_id", _by_id)
    row = await ic._disconnect_registry(ORG_A, "api:salesforce", view.id, _user())
    assert row.status == "disconnected"
    assert world.wire.revoked() == [(HOST, S_ACCESS)]


# ── The review of API-11 (P2-1, P2-2, P2-3, P3) ─────────────────────────────


async def test_p2_1_the_disconnect_reads_the_credential_under_the_row_lock(
    world: World, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A refresh that commits a new token between the read and the revoke must
    not leave that token live: the disconnect reads the blob FOR UPDATE."""
    assert (await _connect()).status_code == 200

    async def _unlocked(*a: Any, **k: Any) -> Any:
        pytest.fail("the disconnect read the blob with no row lock")

    monkeypatch.setattr(store, "load_credential", _unlocked)
    world.wire.sent.clear()
    await routes.disconnect_salesforce(ORG_A)
    assert world.wire.revoked() == [(HOST, S_ACCESS)]


@pytest.mark.parametrize("fault", ["test_read", "instance"])
async def test_p2_2_a_failed_connect_never_revokes_the_token_of_the_stored_row(
    world: World, fault: str,
) -> None:
    """Salesforce can give the same access token again. A failed reconnect then
    holds the live token of the row, and must not revoke it."""
    world.wire.tokens = [S_ACCESS, S_ACCESS]
    assert (await _connect()).status_code == 200
    world.wire.sent.clear()
    if fault == "test_read":
        world.wire.recent_status = 500
    else:
        world.wire.instance_url = OTHER
    assert (await _connect()).status_code in (400, 502)
    assert world.wire.revoked() == []
    assert world.registry.rows[ORG_A]["credential"].access_token == S_ACCESS


async def test_p2_2_a_failed_connect_still_revokes_a_new_token(world: World) -> None:
    assert (await _connect()).status_code == 200
    world.wire.sent.clear()
    world.wire.recent_status = 500
    assert (await _connect()).status_code == 502
    assert world.wire.revoked() == [(HOST, S_ACCESS_2)]


class _Request:
    def __init__(self, body: dict[str, Any]) -> None:
        self._body = json.dumps(body).encode()

    async def body(self) -> bytes:
        return self._body


@pytest.mark.parametrize("where", ["test_read", "save"])
async def test_p2_3_a_cancel_between_the_token_and_the_save_still_revokes(
    world: World, monkeypatch: pytest.MonkeyPatch, where: str,
) -> None:
    import asyncio

    async def _cancelled(*a: Any, **k: Any) -> Any:
        raise asyncio.CancelledError()

    if where == "test_read":
        monkeypatch.setattr(routes, "_salesforce_test_read", _cancelled)
    else:
        monkeypatch.setattr(store, "save_credential", _cancelled)
    with pytest.raises(asyncio.CancelledError):
        await routes.connect_salesforce(_Request(_body()), _user())
    assert world.wire.revoked() == [(HOST, S_ACCESS)]
    assert world.registry.saves == []


def test_p3_the_shared_stop_codes_are_the_ones_of_main() -> None:
    """``client_token`` raises ``NeedsReconnect`` itself, so the shared helper of
    the CRM and the MCP refresh keeps its own list (review P3)."""
    from gateway.connections import shared_token

    assert frozenset({"invalid_code", "invalid_grant", "invalid_client"}) == shared_token._STOP_CODES


# ── FLOW-1 (task 5240): the three keys of the status ────────────────────────


async def test_flow1_the_status_has_the_three_keys_and_never_finishing(world: World) -> None:
    """Never ``None``: ``none`` with no row. A strict hash change reads
    ``reconnect``, and a disconnect reads ``disconnected``. Salesforce has no
    pick, so it never reads ``finishing``."""
    empty = (await _call(_user(), "GET", "/integrations/api/salesforce")).json()
    assert (empty["attention"], empty["reasons"]) == ("none", [])
    assert empty["missing"] == {"scopes": [], "operations": []}
    made = await _connect()
    assert made.status_code == 200 and made.json()["attention"] == "none"
    world.registry.rows[ORG_A]["plain"][connect.META_OPS_HASH] = "sha256:old"
    changed = (await _call(_user(), "GET", "/integrations/api/salesforce")).json()
    assert (changed["attention"], changed["reasons"]) == ("reconnect", ["operations_changed"])
    assert changed["status"] == "connected", "status stays as it was (R6)"
    await routes.disconnect_salesforce(ORG_A)
    gone = (await _call(_user(), "GET", "/integrations/api/salesforce")).json()
    assert (gone["attention"], gone["reasons"]) == ("disconnected", ["disconnected"])
