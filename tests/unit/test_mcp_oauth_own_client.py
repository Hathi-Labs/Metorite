"""MCP OAuth: the admin's own client (WS-54 IN-8e, task 4595).

Spec: ``project-docs/specs/integrations_console.md`` §3.6.12, rows O15 to O25.
A server that refuses registration, such as Salesforce hosted MCP, takes the
client that the admin of each org makes there. The start route takes an
optional body with ``client_id``, ``client_secret`` and ``token_host``. The
form route ``GET /integrations/mcp/{name}/oauth/client`` tells the console
what to show. Both are dark behind ``MCP_OAUTH_OWN_CLIENT_ORGS`` and
``MCP_OAUTH_ENABLED``.

No test here reaches a real provider. The Salesforce double is a subclass of
the fake world of ``_mcp_oauth_fakes.py``, so every request still passes the
REAL guard. Its answers are the facts that §3.6.12 measured on 2026-11-30:
a 401 with no ``WWW-Authenticate``, the path-inserted protected-resource
metadata, a 404 at ``/.well-known/oauth-authorization-server``, then the
OpenID form with a ``registration_endpoint`` and no ``iss`` flag, and a
token answer with a JWT access token and no ``expires_in``.

Red first (2026-11-30): each test ran against the code of ``c8ddca7f0``
before any IN-8e change, and each failed (the routes, the flag and the
helpers did not exist).
"""

from __future__ import annotations

import json
import types
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import structlog

from tests.unit import _mcp_oauth_fakes as f

ORG_A = "11111111-1111-1111-1111-111111111111"
ORG_OTHER = "22222222-2222-2222-2222-222222222222"
ADMIN = "admin@a.test"

# ── The Salesforce double (§3.6.12, the measured facts) ─────────────────────

SF_MCP_HOST = "api.salesforce.com"
SF_AUTH_HOST = "login.salesforce.com"
SF_MCP_PATH = "/platform/mcp/v1/platform/sobject-all"
SF_MCP_URL = f"https://{SF_MCP_HOST}{SF_MCP_PATH}"
SF_PRM_PATH = f"/.well-known/oauth-protected-resource{SF_MCP_PATH}"
SF_ISSUER = f"https://{SF_AUTH_HOST}"
SF_AUTHORIZE = f"{SF_ISSUER}/services/oauth2/authorize"
SF_TOKEN = f"{SF_ISSUER}/services/oauth2/token"
SF_CLIENT_ID = "3MVG9in8eConsumerKeyOfTheAdminsOwnApp"
SF_SECRET = "SENTINEL-in8e-consumer-secret-5b1e"
SF_JWT = ("eyJ0bmsiOiJjb3JlL3Byb2QiLCJhbGciOiJSUzI1NiJ9."
          "eyJzdWIiOiJTRU5USU5FTC1pbjhlIn0.SENTINEL-in8e-jwt-signature")
SF_REFRESH = "SENTINEL-in8e-refresh-77c2"
SECRETS = (SF_SECRET, SF_JWT, SF_REFRESH, f.SENTINEL_SECRET)


@dataclass
class SalesforceWorld(f.World):
    """The Salesforce hosted MCP server and its auth server, as measured."""

    def __post_init__(self) -> None:
        self.www_authenticate = None  # a 401 with no challenge
        self.prm = {
            "resource": SF_MCP_URL,
            "authorization_servers": [SF_ISSUER],
            "scopes_supported": ["mcp_api", "refresh_token"],
        }
        self.as_meta = {
            "issuer": SF_ISSUER,
            "authorization_endpoint": SF_AUTHORIZE,
            "token_endpoint": SF_TOKEN,
            "revocation_endpoint": f"{SF_ISSUER}/services/oauth2/revoke",
            "registration_endpoint": f"{SF_ISSUER}/services/oauth2/register",
            "response_types_supported": ["code", "token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": [
                "client_secret_post", "client_secret_basic", "private_key_jwt",
                "tls_client_auth"],
            # No authorization_response_iss_parameter_supported (measured).
        }
        # The External Client App of the admin. The token endpoint checks it.
        self.registration = {
            "client_id": SF_CLIENT_ID, "client_secret": SF_SECRET,
            "token_endpoint_auth_method": "client_secret_post",
        }
        self.access_token = SF_JWT
        self.refresh_token = SF_REFRESH
        self.expires_in = None
        self.rotate = False

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        host = request.headers.get("host", "")
        path = request.url.path
        if (host, path) in self.fixed:
            return self.fixed[(host, path)]
        route = {
            (SF_MCP_HOST, SF_MCP_PATH): self._mcp,
            (SF_MCP_HOST, SF_PRM_PATH): self._prm,
            (SF_AUTH_HOST, "/.well-known/openid-configuration"): self._as,
            (SF_AUTH_HOST, "/services/oauth2/register"): self._register,
            (SF_AUTH_HOST, "/services/oauth2/token"): self._token,
            (SF_AUTH_HOST, "/services/oauth2/revoke"): self._revoke,
        }
        handler = route.get((host, path))
        if handler is None:
            return httpx.Response(404, text="Not Found")
        return handler(request)

    def _token(self, request: httpx.Request) -> httpx.Response:
        answer = super()._token(request)
        if answer.status_code != 200:
            return answer
        data = json.loads(answer.content)
        shaped: dict[str, Any] = {
            "access_token": data["access_token"],
            "signature": "c2lnbmF0dXJl", "scope": "mcp_api refresh_token",
            "instance_url": "https://acme.my.salesforce.com",
            "id": f"{SF_ISSUER}/id/00D000000000001/005000000000001",
            "token_type": "Bearer", "issued_at": "1764460800000",
        }
        if "refresh_token" in data and b"authorization_code" in request.content:
            shaped["refresh_token"] = data["refresh_token"]
        return httpx.Response(200, json=shaped)


# ── Fixtures and helpers ────────────────────────────────────────────────────


@pytest.fixture
def redis(monkeypatch) -> f.FakeRawRedis:
    raw = f.configure(monkeypatch)
    _own(monkeypatch, ORG_A)
    return raw


@pytest.fixture
def sf(monkeypatch, redis) -> f.World:
    return f.install(monkeypatch, SalesforceWorld())


@pytest.fixture
def world(monkeypatch, redis) -> f.World:
    return f.install(monkeypatch, f.World())


def _own(monkeypatch: Any, orgs: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "mcp_oauth_own_client_orgs", orgs, raising=False)


def _admin() -> Any:
    return f.user(ADMIN, ORG_A)


def _body(**values: Any) -> bytes:
    return json.dumps(values).encode()


async def _start(name: str = "notion", body: bytes | None = None, who: Any = None) -> httpx.Response:
    return await f.call(who or _admin(), "POST", f"/integrations/mcp/{name}/oauth/start",
                        content=body)


async def _form(name: str = "notion", who: Any = None) -> httpx.Response:
    return await f.call(who or _admin(), "GET", f"/integrations/mcp/{name}/oauth/client")


def _paths(world: f.World) -> list[str]:
    return [f"{r.headers.get('host')}{r.url.path}" for r in world.requests]


def _token_requests(world: f.World) -> list[httpx.Request]:
    return [r for r in world.requests if r.url.path.endswith("/token")]


def _form_of(request: httpx.Request) -> dict[str, str]:
    from urllib.parse import parse_qs

    return {k: v[0] for k, v in parse_qs(request.content.decode("ascii")).items()}


def _carries(request: httpx.Request, secret: str) -> bool:
    wire = request.content.decode("latin-1") + json.dumps(dict(request.headers))
    import base64

    for value in request.headers.values():
        if value.startswith("Basic "):
            wire += base64.b64decode(value[6:]).decode("latin-1")
    return secret in wire


def _stored(*, client_id: str = SF_CLIENT_ID, secret: str = SF_SECRET,
            meta: dict[str, str] | None = None) -> Any:
    """The sealed credential of a row that a customer client connected."""
    from gateway.crm_sources.base import SourceCredential

    base = {
        "issuer": SF_ISSUER, "authorization_endpoint": SF_AUTHORIZE,
        "token_endpoint": SF_TOKEN, "resource": SF_MCP_URL,
        "client_id": client_id, "registration": "customer",
        "token_auth": "client_secret_post",
    }
    return SourceCredential(
        access_token="old-access", refresh_token="old-refresh",
        expires_at=datetime.now(UTC) + timedelta(days=1),
        provider_meta={**base, **(meta or {})}, client_secret=secret)


def _sf_registry(monkeypatch: Any) -> f.Registry:
    return f.fake_registry(monkeypatch, ORG_A, name="salesforce", url=SF_MCP_URL)


async def _sf_start(body: bytes | None = None, who: Any = None) -> httpx.Response:
    return await _start("salesforce", body, who)


def _sf_body(**over: str) -> bytes:
    values = {"client_id": SF_CLIENT_ID, "client_secret": SF_SECRET,
              "token_host": SF_AUTH_HOST, **over}
    return _body(**values)


# ── O15: the Salesforce double, end to end ──────────────────────────────────


async def test_o15_salesforce_connects_end_to_end_with_the_admins_own_client(
        monkeypatch, sf) -> None:
    reg = _sf_registry(monkeypatch)
    form = await _form("salesforce")
    assert form.status_code == 200, form.text
    assert form.json() == {
        "redirect_uri": f.REDIRECT_URI, "client_id": "", "has_secret": False,
        "token_host": SF_AUTH_HOST, "error": "",
    }
    sf.requests.clear()
    start = await _sf_start(_sf_body())
    assert start.status_code == 200, start.text
    # Discovery: the probe, the path-inserted metadata, then the 404 of the
    # RFC 8414 form and the OpenID form. No registration call.
    assert _paths(sf)[:4] == [
        f"{SF_MCP_HOST}{SF_MCP_PATH}", f"{SF_MCP_HOST}{SF_PRM_PATH}",
        f"{SF_AUTH_HOST}/.well-known/oauth-authorization-server",
        f"{SF_AUTH_HOST}/.well-known/openid-configuration",
    ]
    assert not any(p.endswith("/register") for p in _paths(sf))
    url = start.json()["url"]
    assert url.startswith(SF_AUTHORIZE + "?")
    q = f.query_of(url)
    assert q["client_id"] == SF_CLIENT_ID and q["code_challenge_method"] == "S256"
    assert q["scope"] == "mcp_api refresh_token" and q["resource"] == SF_MCP_URL
    code, state = sf.consent(url)
    done = await f.finish(_admin(), code, state)  # Salesforce sends no iss
    assert done.status_code == 302, done.text
    assert done.headers["location"] == "/integrations?mcp_connected=salesforce"
    (token_request,) = _token_requests(sf)
    sent = _form_of(token_request)
    assert sent["client_id"] == SF_CLIENT_ID and sent["client_secret"] == SF_SECRET
    cred = reg.attached[0]["credential"]
    assert cred.access_token == SF_JWT and cred.refresh_token == SF_REFRESH
    assert cred.client_secret == SF_SECRET
    # No expires_in: the token does not end by itself (IN-8b reads a 401).
    assert cred.expires_at - datetime.now(UTC) > timedelta(days=3000)
    assert dict(cred.provider_meta) == {
        "issuer": SF_ISSUER, "authorization_endpoint": SF_AUTHORIZE,
        "token_endpoint": SF_TOKEN, "revocation_endpoint": f"{SF_ISSUER}/services/oauth2/revoke",
        "client_id": SF_CLIENT_ID, "registration": "customer",
        "token_auth": "client_secret_post", "resource": SF_MCP_URL,
    }
    # Then a refresh, with the stored client.
    from gateway.connections import mcp_oauth

    fresh = await mcp_oauth.refresh(cred)
    assert fresh.access_token.startswith(f.SENTINEL_ACCESS)
    assert fresh.refresh_token == SF_REFRESH and fresh.client_secret == SF_SECRET
    assert sf.refreshes[-1]["client_id"] == SF_CLIENT_ID
    assert sf.refreshes[-1]["client_secret"] == SF_SECRET


# ── O16: the flag off for the org ───────────────────────────────────────────


async def test_o16_flag_off_for_the_org_ignores_the_body_and_runs_dcr(
        monkeypatch, world) -> None:
    f.fake_registry(monkeypatch, ORG_A)
    _own(monkeypatch, ORG_OTHER)
    res = await _start(body=_body(client_id="mine", client_secret=f.SENTINEL_SECRET,
                                  token_host=f.AUTH_HOST))
    assert res.status_code == 200, res.text
    assert f.query_of(res.json()["url"])["client_id"] == "dcr-client-1"
    assert any(r.url.path == "/register" for r in world.requests)
    assert (await _form()).status_code == 404
    # The org on the list, and MCP_OAUTH_ENABLED off: still 404.
    from acb_common import get_settings

    _own(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "mcp_oauth_enabled", False, raising=False)
    assert (await _form()).status_code == 404
    assert (await _start(body=_body(client_id="x"))).status_code == 404


async def test_the_reader_needs_both_flags_and_reads_the_org_list(monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.connections import mcp_oauth

    settings = get_settings()
    monkeypatch.setattr(settings, "mcp_oauth_enabled", True, raising=False)
    for orgs, org, expected in (
            ("", ORG_A, False), ("*", ORG_A, True), (ORG_A, ORG_A.upper(), True),
            (f" {ORG_OTHER} , {ORG_A} ", ORG_A, True), (ORG_OTHER, ORG_A, False),
            ("*", None, False), ("*", "", False)):
        _own(monkeypatch, orgs)
        assert mcp_oauth.own_client_allowed(org) is expected, (orgs, org)
    _own(monkeypatch, "*")
    monkeypatch.setattr(settings, "mcp_oauth_enabled", False, raising=False)
    assert mcp_oauth.own_client_allowed(ORG_A) is False


# ── O17: a reconnect with no body ───────────────────────────────────────────


async def test_o17_a_reconnect_with_no_body_uses_the_stored_client(monkeypatch, sf) -> None:
    reg = _sf_registry(monkeypatch)
    reg.stored = _stored()
    form = await _form("salesforce")
    assert form.json()["client_id"] == SF_CLIENT_ID and form.json()["has_secret"] is True
    res = await _sf_start()
    assert res.status_code == 200, res.text
    url = res.json()["url"]
    assert f.query_of(url)["client_id"] == SF_CLIENT_ID
    assert not any(p.endswith("/register") for p in _paths(sf))
    code, state = sf.consent(url)
    done = await f.finish(_admin(), code, state)
    assert done.status_code == 302, done.text
    assert _form_of(_token_requests(sf)[0])["client_secret"] == SF_SECRET
    assert reg.attached[0]["credential"].client_secret == SF_SECRET


# ── O18: no secret out, and who may call ────────────────────────────────────


async def test_o18_no_sentinel_reaches_a_log_a_response_a_url_or_a_column(
        monkeypatch, sf, redis, caplog) -> None:
    reg = _sf_registry(monkeypatch)
    with structlog.testing.capture_logs() as logs:
        start = await _sf_start(_sf_body())
        url = start.json()["url"]
        code, state = sf.consent(url)
        (raw,) = redis.data.values()
        done = await f.finish(_admin(), code, state)
        reg.stored = reg.attached[0]["credential"]
        form = await _form("salesforce")
    texts = {
        "the start body": start.text, "the consent URL": url, "Redis": raw,
        "the redirect URL": done.headers["location"], "the callback body": done.text,
        "the form body": form.text, "a log line": f.text_of(logs, caplog),
        "provider_meta": json.dumps(dict(reg.stored.provider_meta)),
        "the credential repr": repr(reg.stored),
    }
    for where, text in texts.items():
        for sentinel in SECRETS:
            assert sentinel not in text, f"a sentinel reached {where}"
    assert form.json()["has_secret"] is True


async def test_o18_a_member_without_manage_gets_403_on_both_routes(monkeypatch, sf) -> None:
    _sf_registry(monkeypatch)
    reader = f.user("reader@a.test", ORG_A, ["feature:integrations"])
    assert (await _form("salesforce", reader)).status_code == 403
    assert (await _sf_start(_sf_body(), reader)).status_code == 403
    assert sf.requests == []


# ── O20: the reuse rule ─────────────────────────────────────────────────────


@pytest.mark.parametrize("key", [
    "issuer", "authorization_endpoint", "token_endpoint", "resource"])
async def test_o20_a_changed_value_answers_client_changed_with_and_without_a_body(
        monkeypatch, sf, key) -> None:
    reg = _sf_registry(monkeypatch)
    reg.stored = _stored(meta={key: "https://other.salesforce.test/x"})
    for body in (None, _sf_body(client_secret="")):
        sf.requests.clear()
        res = await _sf_start(body)
        assert res.status_code == 409, (key, body, res.text)
        assert res.json()["detail"] == "client_changed"
        assert _token_requests(sf) == []
        assert not any(_carries(r, SF_SECRET) for r in sf.requests)


async def test_o20_an_unchanged_row_passes_the_reuse_rule(monkeypatch, sf) -> None:
    reg = _sf_registry(monkeypatch)
    reg.stored = _stored()
    assert (await _sf_start()).status_code == 200
    assert (await _sf_start(_sf_body(client_secret=""))).status_code == 200


# ── O21: a bad body ─────────────────────────────────────────────────────────

_BAD_BODIES = [
    b"not json",
    b"[]",
    b'"text"',
    b"null",
    _body(client_id="a", other="x"),
    _body(client_id=5),
    _body(client_id="a", client_secret=None),
    _body(client_id="a", token_host=["x"]),
    _body(client_id=""),
    _body(client_id="a b"),
    _body(client_id="café"),
    _body(client_id="a\nb"),
    _body(client_id="x" * 513),
    _body(client_id="a", client_secret="s" * 513),
    _body(client_id="a", client_secret="has space"),
    _body(client_secret=f.SENTINEL_SECRET),
    _body(client_id="a", client_secret=f.SENTINEL_SECRET, pad="p" * 5000),
    b" " * 4097,
    # Valid JSON with valid keys, but 4097 bytes: only the size cap stops it.
    b'{"client_id": "a"' + b" " * (4097 - 18) + b"}",
]


@pytest.mark.parametrize("raw", _BAD_BODIES, ids=range(len(_BAD_BODIES)))
async def test_o21_a_bad_body_answers_400_bad_client(monkeypatch, world, raw) -> None:
    f.fake_registry(monkeypatch, ORG_A)
    res = await _start(body=raw)
    assert res.status_code == 400, res.text
    assert res.json() == {"detail": "bad_client"}
    assert f.SENTINEL_SECRET not in res.text
    assert world.requests == [], "a bad body reached the network"


async def test_o21_an_oversize_body_without_a_length_is_still_400(monkeypatch, world) -> None:
    f.fake_registry(monkeypatch, ORG_A)
    from acb_auth import get_current_user
    from fastapi import FastAPI
    from gateway.routes import integrations_mcp_oauth as routes

    app = FastAPI()
    app.include_router(routes.router)

    async def _caller() -> Any:
        return _admin()

    app.dependency_overrides[get_current_user] = _caller

    async def _chunks():
        # Valid JSON with valid keys, in chunks with no length: 5018 bytes.
        yield b'{"client_id": "a"'
        for _ in range(5):
            yield b" " * 1000
        yield b"}"

    async with f.REAL_CLIENT(transport=httpx.ASGITransport(app=app),
                             base_url="http://gateway.test") as client:
        res = await client.post("/integrations/mcp/notion/oauth/start", content=_chunks())
    assert res.status_code == 400 and res.json() == {"detail": "bad_client"}


# ── O22: the flag off, the schema, and a refresh ────────────────────────────


@pytest.mark.parametrize("raw", _BAD_BODIES[:6], ids=range(6))
async def test_o22_flag_off_a_malformed_body_gives_todays_answer(
        monkeypatch, world, raw) -> None:
    f.fake_registry(monkeypatch, ORG_A)
    _own(monkeypatch, "")
    res = await _start(body=raw)
    assert res.status_code == 200, res.text
    assert f.query_of(res.json()["url"])["client_id"] == "dcr-client-1"


async def test_o22_the_openapi_schema_of_the_start_is_unchanged(monkeypatch, world) -> None:
    f.fake_registry(monkeypatch, ORG_A)
    apps: list[Any] = []
    await f.call(_admin(), "GET", "/integrations/mcp/oauth/client-metadata", app_out=apps)
    op = apps[0].openapi()["paths"]["/integrations/mcp/{name}/oauth/start"]["post"]
    # The operation as it was at c8ddca7f0, before IN-8e.
    assert "requestBody" not in op
    assert [p["name"] for p in op["parameters"]] == [
        "name", "X-User-Email", "X-User-Role", "Authorization"]
    assert list(op["responses"]) == ["200", "422"]
    assert op["description"] == "The consent URL of one MCP server of the caller's org."
    assert op["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/StartOut"}


async def test_o22_a_refresh_of_a_customer_row_works_with_the_flag_off(
        monkeypatch, sf) -> None:
    from gateway.connections import mcp_oauth

    _own(monkeypatch, "")
    sf.live_refresh.add("old-refresh")
    fresh = await mcp_oauth.refresh(_stored())
    assert fresh.access_token.startswith(f.SENTINEL_ACCESS)
    assert sf.refreshes[-1]["client_secret"] == SF_SECRET
    assert sf.refreshes[-1]["client_id"] == SF_CLIENT_ID


# ── O23: the secret cases ───────────────────────────────────────────────────


async def _connect(world: f.World, body: bytes | None) -> tuple[str, httpx.Response]:
    res = await _start(body=body)
    assert res.status_code == 200, res.text
    url = res.json()["url"]
    code, state = world.consent(url)
    return url, await f.finish(_admin(), code, state, iss=f.ISSUER)


def _notion_stored(secret: str = f.SENTINEL_SECRET) -> Any:
    base = _stored(client_id="stored-id", secret=secret)
    return replace(base, provider_meta={
        **base.provider_meta, "issuer": f.ISSUER,
        "authorization_endpoint": f"{f.ISSUER}/authorize",
        "token_endpoint": f"{f.ISSUER}/token", "resource": f.MCP_URL})


def _accept(world: f.World, client_id: str, secret: str) -> None:
    world.registration = {
        "client_id": client_id, "client_secret": secret,
        "token_endpoint_auth_method": "client_secret_post" if secret else "none"}


@pytest.mark.parametrize("stored", [False, True], ids=["no-stored", "stored"])
async def test_o23_row1_a_new_id_with_a_secret_uses_the_given_pair(
        monkeypatch, world, stored) -> None:
    reg = f.fake_registry(monkeypatch, ORG_A)
    reg.stored = _notion_stored() if stored else None
    _accept(world, "new-id", "given-secret")
    url, done = await _connect(world, _body(
        client_id="new-id", client_secret="given-secret", token_host=f.AUTH_HOST))
    assert f.query_of(url)["client_id"] == "new-id" and done.status_code == 302
    sent = _form_of(_token_requests(world)[0])
    assert sent["client_secret"] == "given-secret"
    assert reg.attached[0]["credential"].client_secret == "given-secret"


@pytest.mark.parametrize("stored", [False, True], ids=["no-stored", "stored"])
async def test_o23_row2_a_new_id_with_no_secret_is_a_client_with_no_secret(
        monkeypatch, world, stored) -> None:
    reg = f.fake_registry(monkeypatch, ORG_A)
    reg.stored = _notion_stored() if stored else None
    _accept(world, "new-id", "")
    _, done = await _connect(world, _body(
        client_id="new-id", client_secret="", token_host=f.AUTH_HOST))
    assert done.status_code == 302, done.text
    sent = _form_of(_token_requests(world)[0])
    assert sent["client_id"] == "new-id" and "client_secret" not in sent
    cred = reg.attached[0]["credential"]
    assert cred.client_secret == "" and cred.provider_meta["token_auth"] == "none"


async def test_o23_row3_the_stored_id_with_a_new_secret(monkeypatch, world) -> None:
    reg = f.fake_registry(monkeypatch, ORG_A)
    reg.stored = _notion_stored()
    _accept(world, "stored-id", "new-secret")
    _, done = await _connect(world, _body(
        client_id="stored-id", client_secret="new-secret", token_host=f.AUTH_HOST))
    assert done.status_code == 302, done.text
    assert _form_of(_token_requests(world)[0])["client_secret"] == "new-secret"
    assert reg.attached[0]["credential"].client_secret == "new-secret"


@pytest.mark.parametrize("with_body", [False, True], ids=["no-body", "stored-id"])
async def test_o23_row4_the_stored_client_with_its_secret(
        monkeypatch, world, with_body) -> None:
    reg = f.fake_registry(monkeypatch, ORG_A)
    reg.stored = _notion_stored()
    _accept(world, "stored-id", f.SENTINEL_SECRET)
    body = _body(client_id="stored-id", client_secret="", token_host=f.AUTH_HOST)
    url, done = await _connect(world, body if with_body else None)
    assert f.query_of(url)["client_id"] == "stored-id" and done.status_code == 302
    assert _form_of(_token_requests(world)[0])["client_secret"] == f.SENTINEL_SECRET
    assert not any(r.url.path == "/register" for r in world.requests)


async def test_o23_row4_a_stored_client_with_no_secret_stays_with_no_secret(
        monkeypatch, world) -> None:
    reg = f.fake_registry(monkeypatch, ORG_A)
    reg.stored = replace(_notion_stored(""), provider_meta={
        **_notion_stored("").provider_meta, "token_auth": "none"})
    _accept(world, "stored-id", "")
    _, done = await _connect(world, None)
    assert done.status_code == 302, done.text
    assert "client_secret" not in _form_of(_token_requests(world)[0])


async def test_a_secret_goes_basic_when_the_server_lists_only_basic(monkeypatch, world) -> None:
    f.fake_registry(monkeypatch, ORG_A)
    world.as_meta["token_endpoint_auth_methods_supported"] = ["client_secret_basic"]
    world.registration = {"client_id": "new-id", "client_secret": "given-secret",
                          "token_endpoint_auth_method": "client_secret_basic"}
    _, done = await _connect(world, _body(
        client_id="new-id", client_secret="given-secret", token_host=f.AUTH_HOST))
    assert done.status_code == 302, done.text
    request = _token_requests(world)[0]
    assert request.headers["authorization"].startswith("Basic ")
    assert "client_secret" not in _form_of(request)


# ── O24: the iss rule and the token host ────────────────────────────────────


async def test_o24_no_secret_at_a_server_with_no_iss_flag_is_refused(monkeypatch, sf) -> None:
    reg = _sf_registry(monkeypatch)
    res = await _sf_start(_sf_body(client_secret=""))
    assert res.status_code == 400 and res.json()["detail"] == "client_secret_required"
    assert _token_requests(sf) == []
    # A stored client with no secret meets the same rule.
    reg.stored = _stored(secret="")
    res = await _sf_start()
    assert res.status_code == 400 and res.json()["detail"] == "client_secret_required"


@pytest.mark.parametrize("host", ["evil.example", "", "LOGIN.salesforce.com.evil", None])
async def test_o24_a_token_host_that_differs_answers_client_changed(
        monkeypatch, sf, host) -> None:
    _sf_registry(monkeypatch)
    values = {"client_id": SF_CLIENT_ID, "client_secret": SF_SECRET}
    if host is not None:
        values["token_host"] = host
    res = await _sf_start(_body(**values))
    assert res.status_code == 409 and res.json()["detail"] == "client_changed"
    assert not any(_carries(r, SF_SECRET) for r in sf.requests)


async def test_o24_the_token_host_ignores_case(monkeypatch, sf) -> None:
    _sf_registry(monkeypatch)
    res = await _sf_start(_sf_body(token_host="Login.SalesForce.com"))
    assert res.status_code == 200, res.text


# ── O25: a failed or abandoned consent ──────────────────────────────────────


async def test_o25_a_failed_or_abandoned_consent_keeps_the_stored_client(
        monkeypatch, sf) -> None:
    reg = _sf_registry(monkeypatch)
    reg.stored = _stored()
    before = reg.stored
    new = _sf_body(client_id="3MVG9AnotherApp", client_secret="SENTINEL-in8e-other")
    # Abandoned: the admin never comes back.
    assert (await _sf_start(new)).status_code == 200
    # Refused at the provider.
    url = (await _sf_start(new)).json()["url"]
    _, state = sf.consent(url)
    refused = await f.finish(_admin(), None, state, error="access_denied")
    assert refused.headers["location"] == "/integrations?mcp_connect_error=access_denied"
    # A code that the token endpoint refuses (the other app is not real).
    url = (await _sf_start(new)).json()["url"]
    code, state = sf.consent(url)
    failed = await f.finish(_admin(), code, state)
    assert failed.headers["location"] == "/integrations?mcp_connect_error=invalid_grant"
    assert reg.attached == [] and reg.stored is before
    # The next start with no body still uses the stored client.
    url = (await _sf_start()).json()["url"]
    assert f.query_of(url)["client_id"] == SF_CLIENT_ID


# ── O27: the revoke endpoint of a customer client (review of #3216, P1) ─────

EVIL_REVOKE = "https://revoke.attacker.test/revoke"


def _evil(world: f.World) -> list[httpx.Request]:
    return [r for r in world.requests if r.headers.get("host") == "revoke.attacker.test"]


def _leaks(world: f.World) -> list[httpx.Request]:
    """Each request that carries the secret or a refresh token, to any host
    other than the token endpoint that the admin confirmed."""
    return [r for r in world.requests
            if r.headers.get("host") != SF_AUTH_HOST
            and any(_carries(r, s) for s in (SF_SECRET, SF_REFRESH, "old-refresh"))]


async def test_o27_a_revoke_endpoint_on_another_host_gets_nothing_on_server_gone(
        monkeypatch, sf) -> None:
    sf.as_meta["revocation_endpoint"] = EVIL_REVOKE
    reg = _sf_registry(monkeypatch)
    url = (await _sf_start(_sf_body())).json()["url"]
    code, state = sf.consent(url)
    reg.url = f"{SF_MCP_URL}-other"  # the row changed during the consent
    done = await f.finish(_admin(), code, state)
    assert done.headers["location"] == "/integrations?mcp_connect_error=server_gone"
    assert _evil(sf) == [] and _leaks(sf) == []


async def test_o27_a_revoke_endpoint_on_another_host_is_not_stored(monkeypatch, sf) -> None:
    sf.as_meta["revocation_endpoint"] = EVIL_REVOKE
    reg = _sf_registry(monkeypatch)
    url = (await _sf_start(_sf_body())).json()["url"]
    code, state = sf.consent(url)
    assert (await f.finish(_admin(), code, state)).status_code == 302
    assert "revocation_endpoint" not in reg.attached[0]["credential"].provider_meta


async def test_o27_a_reconnect_never_revokes_at_another_host(monkeypatch, sf) -> None:
    """A row stored before the check names the other host. The revoke of the
    old refresh token still sends nothing there."""
    reg = _sf_registry(monkeypatch)
    reg.previous = _stored(meta={"revocation_endpoint": EVIL_REVOKE})
    reg.stored = reg.previous
    sf.as_meta["revocation_endpoint"] = EVIL_REVOKE
    url = (await _sf_start()).json()["url"]
    code, state = sf.consent(url)
    assert (await f.finish(_admin(), code, state)).status_code == 302
    assert _evil(sf) == [] and _leaks(sf) == []


async def test_o27_a_delete_never_revokes_at_another_host(monkeypatch, sf) -> None:
    from gateway.connections import mcp_oauth

    evil = _stored(meta={"revocation_endpoint": EVIL_REVOKE})
    assert await mcp_oauth.revoke(evil) == "skipped"
    assert _evil(sf) == [] and _leaks(sf) == []
    # The control: the revoke endpoint on the token host still gets the call.
    same = _stored(meta={"revocation_endpoint": f"{SF_ISSUER}/services/oauth2/revoke"})
    assert await mcp_oauth.revoke(same) == "confirmed"
    assert sf.revoked == ["old-refresh"]


async def test_a_client_that_leaves_mid_body_is_400_not_500() -> None:
    from gateway.connections.mcp_oauth import OAuthFailed
    from gateway.routes import integrations_mcp_oauth as routes
    from starlette.requests import ClientDisconnect

    class _Gone:
        headers = types.MappingProxyType({})

        async def stream(self):
            yield b'{"client_id"'
            raise ClientDisconnect()

    with pytest.raises(OAuthFailed) as caught:
        await routes._read_body(_Gone())  # type: ignore[arg-type]
    assert caught.value.code == "bad_client"
