"""WS-55 EA-2a — the authorization server core, both halves, in process.

Spec: ``project-docs/specs/external_agent_access.md`` §5.3, §5.5, §7, §8, §10
and §15 EA-2a · decision D97.

The two halves under test:

* the PUBLIC half, the edge app ``agent_edge.app.create_app()``: the RFC 8414
  and RFC 9728 documents, ``POST /oauth/token`` and ``POST /oauth/revoke``;
* the AUTHENTICATED half, the gateway router ``gateway.routes.agent_access``:
  ``/agent-access/authorize/check`` and ``/agent-access/authorize/approve``,
  with the client's metadata document fetched through ``gateway.outbound_guard``.

The done-when of EA-2a, each one a test below:

* the two documents carry the issuer, the endpoints, ``["S256"]``,
  ``client_id_metadata_document_supported``,
  ``authorization_response_iss_parameter_supported``, ``resource``,
  ``authorization_servers`` and ``scopes_supported``;
* the server refuses an authorize request with no PKCE or with ``plain``;
* it refuses a token request with a wrong verifier, resource, redirect URI or
  client, a code used twice, and a code in a query string;
* the redirect carries ``iss``;
* a CIMD URL that resolves to a private address, a body over the cap and a
  slow host are refused;
* ``revoke`` answers 200 for an unknown token;
* with the flag OFF every new route answers 404;
* a member can never get a connection for another organization or another
  member by sending those values in the body;
* a structural fence: no ``agent_edge`` or ``agent_access`` module reads a
  tenant or a member from request input, and ``agent_edge`` imports neither
  the gateway nor ``outbound_guard``;
* the fence edit of EA-3b-2 (EA3-9, spec §9.4 and §15.2 D20): ``tools.py``,
  the one response-mapping module, may hold an identity literal only as a
  ``.get()`` argument, a subscript index or a dict-display key. It reads no
  request header, query, form, cookie or path parameter, and it imports
  nothing from ``fastapi`` or ``starlette``. Every other edge module keeps
  the old refusal.

The classes marked R8 run the store on a real database, as a NON-privileged
role, on a phase-4-promoted catalog of their own (the shape of
``test_agent_connection_tokens.py``). The gate is
``TENANT_LADDER_DATABASE_URL``. A skip is not a pass.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_oauth_server.py -v -rs
"""
from __future__ import annotations

import ast
import asyncio
import hashlib
import json
import os
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import agent_oauth, agent_tokens, get_current_user, require_authenticated
from acb_auth.permissions import EffectiveAccess
from acb_auth.roles import UserContext, UserRole
from acb_common import get_settings
from acb_common.db import bind_tenant
from acb_common.tenant_redis import TenantRedis, organization_scope
from agent_edge import app as edge_app_module
from agent_edge import metadata as edge_metadata
from fastapi import FastAPI
from gateway import outbound_guard
from gateway.routes import agent_access
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database  # noqa: E402
from tests.unit._tenant_ladder import apply_ladder, tenant_engine_scope
from tests.unit.r8_roles import alter_role

_ROOT = Path(__file__).resolve().parents[2]
_LADDER = _ROOT / "infra" / "postgres"
_GENERATED = _LADDER / "generated"
_EDGE_DIR = _ROOT / "apps" / "services" / "agent_edge" / "agent_edge"
_ACCESS_FILE = (
    _ROOT / "apps" / "services" / "gateway" / "gateway" / "routes" / "agent_access.py")

_SNAPSHOT = os.environ.get("_ACB_TENANT_LADDER_URL_AT_LAUNCH")
_URL = (
    _SNAPSHOT
    if _SNAPSHOT is not None
    else os.environ.get("TENANT_LADDER_DATABASE_URL", "")
).strip()

_DB_GATE = pytest.mark.skipif(
    not _URL,
    reason=(
        "TENANT_LADDER_DATABASE_URL unset — R8 requires a REAL Postgres with "
        "pgvector. A skip here is not a pass; CI must set it. ⚠️ Do NOT export "
        "it as DATABASE_URL — see test_org_provisioning.py's docstring."
    ),
)

#: Suite-private role and database suffix, so this suite never shares a
#: catalog with the EA-1 suite.
_APP_ROLE = "acb_app_agentoauth"
_APP_PW = "agentoauth_scratch_pw"

ISSUER = "https://mcp.metorite.com"
RESOURCE = "https://mcp.metorite.com/mcp"
AUTHORIZE = "https://app.metorite.com/connect/authorize"

CLIENT = "https://client.example/oauth/metadata.json"
OTHER_CLIENT = "https://other.example/oauth/metadata.json"
REDIRECT = "http://127.0.0.1:33418/callback"
VERIFIER = "v1-" + "a" * 50
CHALLENGE = agent_oauth.s256(VERIFIER)
MEMBER = "dev@agentoauth.test"

#: An address the fake resolver gives every public host. It is not an address
#: of this machine, so the guard's local check passes it.
_PUBLIC_IP = "93.184.216.34"

#: Look-alike letters of another script, built from code points so the
#: source holds no ambiguous character (A2).
_CYR_A = chr(0x0430)
_CYR_IE = chr(0x0435)

#: EA-2c (spec §10.4): the Claude Code metadata document, byte for byte as
#: the orchestrator fetched it on 2026-10-13 from its own ``client_id`` URL.
#: Its ``redirect_uris`` are loopback URIs with NO port, and the client sends
#: a random port. Do not reformat this string.
_CLAUDE_CODE_DOCUMENT = (
    '{"client_id":"https://claude.ai/oauth/claude-code-client-metadata",'
    '"client_name":"Claude Code","client_uri":"https://claude.ai",'
    '"redirect_uris":["http://localhost/callback","http://127.0.0.1/callback"],'
    '"grant_types":["authorization_code","refresh_token"],'
    '"response_types":["code"],"token_endpoint_auth_method":"none"}'
)
CLAUDE_CODE = "https://claude.ai/oauth/claude-code-client-metadata"
CLAUDE_REDIRECT = "http://localhost:53122/callback"
#: An Arabic-Indic digit five. ``int()`` reads it, and ``\d`` matches it.
_ARABIC_FIVE = chr(0x0665)
_CLAUDE_REQUEST = {"client_id": CLAUDE_CODE, "redirect_uri": CLAUDE_REDIRECT}


@pytest.fixture(autouse=True)
def _flag_on(monkeypatch):
    """The flag is ON for every test, unless a test turns it off itself. The
    allowlist (EA-10p) allows each organization, unless a test narrows it."""
    monkeypatch.setattr(get_settings(), "agent_access_enabled", True)
    monkeypatch.setattr(get_settings(), "agent_access_orgs", "*")


def _document(client_id: str = CLIENT, **over) -> dict:
    doc = {
        "client_id": client_id,
        "client_name": "Test Agent",
        "redirect_uris": [REDIRECT],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }
    doc.update(over)
    return doc


class _FakeWeb:
    """A fake internet behind the REAL ``outbound_guard.check_url``.

    The test replaces only the resolver and the socket half (``send``). The
    guard's address check runs for real, so a private address is refused by
    the guard itself, before ``send`` is ever called.
    """

    def __init__(self) -> None:
        self.docs: dict[str, tuple[int, bytes]] = {}
        self.private: set[str] = set()
        self.delay = 0.0
        self.sent: list[str] = []

    def resolve(self, host: str, port: int) -> list[str]:
        return ["10.9.8.7"] if host in self.private else [_PUBLIC_IP]

    async def send(self, target, method, *, headers=None, content=None, json=None):
        self.sent.append(str(target.url))
        if self.delay:
            await asyncio.sleep(self.delay)
        status, body = self.docs.get(str(target.url), (404, b""))
        return outbound_guard.Answer(status_code=status, body=body)


@pytest.fixture
def web(monkeypatch) -> _FakeWeb:
    fake = _FakeWeb()
    monkeypatch.setattr(outbound_guard, "_resolve", fake.resolve)
    monkeypatch.setattr(outbound_guard, "send", fake.send)
    fake.docs[CLIENT] = (200, json.dumps(_document()).encode())
    fake.docs[OTHER_CLIENT] = (200, json.dumps(_document(OTHER_CLIENT)).encode())
    fake.docs[CLAUDE_CODE] = (200, _CLAUDE_CODE_DOCUMENT.encode())
    return fake


class _FakeRedis:
    """The raw client under the REAL ``TenantRedis`` wrapper (EA-4a).

    It keeps the wire keys that the wrapper sends, so a test sees the tenant
    prefix. A key has a life, and ``now`` moves the clock. ``fail`` makes
    each command raise, as an outage does.
    """

    def __init__(self) -> None:
        self.store: dict[str, tuple[str, float]] = {}
        self.now = 1_000_000.0
        self.fail: BaseException | None = None
        self.calls: list[str] = []

    def _live(self, name: str) -> str | None:
        found = self.store.get(name)
        if found is None or found[1] <= self.now:
            self.store.pop(name, None)
            return None
        return found[0]

    async def setex(self, name: str, seconds: int, value: str) -> bool:
        self.calls.append("setex")
        if self.fail is not None:
            raise self.fail
        self.store[name] = (value, self.now + seconds)
        return True

    async def getdel(self, name: str) -> str | None:
        self.calls.append("getdel")
        if self.fail is not None:
            raise self.fail
        value = self._live(name)
        self.store.pop(name, None)
        return value

    async def get(self, name: str) -> str | None:
        self.calls.append("get")
        if self.fail is not None:
            raise self.fail
        return self._live(name)


@pytest.fixture(autouse=True)
def redis(monkeypatch) -> _FakeRedis:
    """Every test runs the consent ticket on the fake, through the real wrapper."""
    fake = _FakeRedis()
    monkeypatch.setattr(agent_access, "get_tenant_redis", lambda **_: TenantRedis(fake))
    monkeypatch.setattr(_ACTIVE, "redis", fake)
    return fake


class _Active:
    """The fake of the running test, for the helpers that plant a ticket."""

    redis: _FakeRedis | None = None


_ACTIVE = _Active()


def _plant_ticket(fake: _FakeRedis, body: dict, org: str, email: str = MEMBER) -> str:
    """A ticket for *body*, written as ``check`` writes one, without the checks.

    The approve-side tests send requests that ``check`` would refuse, such as
    one with no PKCE. So the helper plants the ticket that a screen would
    hold, with the module's own binding and key, and the approval then runs
    its own checks.
    """
    fields = set(agent_access.AuthorizeRequest.model_fields)
    req = agent_access.AuthorizeRequest(**{k: v for k, v in body.items() if k in fields})
    ticket = f"planted-{uuid.uuid4().hex}"
    with organization_scope(org):
        name = agent_access._ticket_key(ticket).value
    fake.store[name] = (json.dumps(list(agent_access._binding(req, email, org))), fake.now + 300)
    return ticket


def _edge_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=edge_app_module.create_app()),
        base_url=ISSUER,
    )


def _member_ctx(org: str | None, email: str = MEMBER) -> UserContext:
    return UserContext(
        email=email, role=UserRole.EMPLOYEE, organization_id=org,
        access=EffectiveAccess(is_active=True),
    )


def _gateway_app(org: str | None, email: str = MEMBER) -> FastAPI:
    """The agent_access router behind the same default-deny guard as main.py.

    The user override binds the tenant, as ``get_current_user`` does on the
    request path. Each request runs in its own task (:func:`_gw`), so the
    binding ends with the request.
    """
    app = FastAPI(dependencies=[require_authenticated(public=frozenset())])
    app.include_router(agent_access.router)

    async def _user() -> UserContext:
        if org is not None:
            bind_tenant(org)
        return _member_ctx(org, email)

    app.dependency_overrides[get_current_user] = _user
    return app


async def _gw(app: FastAPI, path: str, body: dict) -> httpx.Response:
    async def _go() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway"
        ) as client:
            return await client.post(path, json=body)

    return await asyncio.create_task(_go())


def _authorize(**over) -> dict:
    params = {
        "client_id": CLIENT,
        "redirect_uri": REDIRECT,
        "response_type": "code",
        "code_challenge": CHALLENGE,
        "code_challenge_method": "S256",
        "resource": RESOURCE,
        "scope": "projects:read offline_access",
        "state": "st-123",
    }
    params.update(over)
    return {k: v for k, v in params.items() if v is not None}


def _query(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


# ═══════════════════════════════════════════════════════════════════════════
# DB-free: the documents, the flag, malformed input, the CIMD fetch, fences
# ═══════════════════════════════════════════════════════════════════════════


class TestTheMetadataDocuments:
    async def test_the_authorization_server_document(self):
        async with _edge_client() as edge:
            r = await edge.get("/.well-known/oauth-authorization-server")
        assert r.status_code == 200
        doc = r.json()
        assert doc["issuer"] == ISSUER
        assert doc["authorization_endpoint"] == AUTHORIZE
        assert doc["token_endpoint"] == f"{ISSUER}/oauth/token"
        assert doc["revocation_endpoint"] == f"{ISSUER}/oauth/revoke"
        assert doc["code_challenge_methods_supported"] == ["S256"]
        assert doc["client_id_metadata_document_supported"] is True
        assert doc["authorization_response_iss_parameter_supported"] is True
        # STU-ONE-5: studio:write shows only while STUDIO_FOLDER_ORGS names an
        # org, and the test settings leave it empty.
        assert doc["scopes_supported"] == [
            "projects:read", "projects:write", "context:read", "offline_access"]
        assert doc["grant_types_supported"] == ["authorization_code", "refresh_token"]
        assert doc["response_types_supported"] == ["code"]
        assert doc["token_endpoint_auth_methods_supported"] == ["none"]
        assert "registration_endpoint" not in doc, "dynamic registration is EA-2b"

    @pytest.mark.parametrize(
        "path",
        ["/.well-known/oauth-protected-resource",
         "/.well-known/oauth-protected-resource/mcp"],
    )
    async def test_the_protected_resource_document(self, path):
        async with _edge_client() as edge:
            r = await edge.get(path)
        assert r.status_code == 200
        doc = r.json()
        assert doc["resource"] == RESOURCE
        assert doc["authorization_servers"] == [ISSUER]
        assert doc["scopes_supported"] == [
            "projects:read", "projects:write", "context:read"]
        assert "offline_access" not in doc["scopes_supported"]

    def test_the_addresses_are_settings_with_the_spec_defaults(self):
        from acb_common.settings import Settings

        fields = Settings.model_fields
        assert fields["agent_issuer"].default == ISSUER
        assert fields["agent_resource"].default == RESOURCE
        assert fields["agent_authorize_url"].default == AUTHORIZE

    def test_the_documents_follow_the_settings(self, monkeypatch):
        settings = get_settings()
        monkeypatch.setattr(settings, "agent_issuer", "https://edge.test")
        monkeypatch.setattr(settings, "agent_resource", "https://edge.test/mcp")
        assert edge_metadata.authorization_server_metadata()["issuer"] == "https://edge.test"
        assert edge_metadata.protected_resource_metadata()["authorization_servers"] == [
            "https://edge.test"]


class TestTheFlag:
    """With the flag OFF every new route answers 404 and does nothing else."""

    @pytest.mark.parametrize(
        ("method", "path"),
        [("GET", "/.well-known/oauth-authorization-server"),
         ("GET", "/.well-known/oauth-protected-resource"),
         ("GET", "/.well-known/oauth-protected-resource/mcp"),
         ("POST", "/oauth/token"),
         ("POST", "/oauth/revoke"),
         ("POST", "/foreman/sync"),
         ("POST", "/foreman/log"),
         ("POST", "/foreman/enroll"),
         # Fix round 1: a wrong method, OPTIONS and HEAD must not leak a 405
         # with an Allow header, and an unknown path is 404 too.
         ("GET", "/oauth/token"),
         ("PUT", "/oauth/revoke"),
         ("DELETE", "/oauth/token"),
         ("OPTIONS", "/oauth/token"),
         ("HEAD", "/oauth/token"),
         ("POST", "/.well-known/oauth-authorization-server"),
         ("GET", "/mcp"),
         ("GET", "/oauth/token?access_token=x")],
    )
    async def test_every_edge_route_is_404(self, monkeypatch, method, path):
        monkeypatch.setattr(get_settings(), "agent_access_enabled", False)
        touched = []

        async def _spy(*a, **k):
            touched.append(a)

        for name in ("get_client", "consume_code", "rotate_refresh", "lookup_token"):
            monkeypatch.setattr(agent_tokens, name, _spy)
        async with _edge_client() as edge:
            r = await edge.request(
                method, path, data={"grant_type": "authorization_code",
                                    "client_id": CLIENT, "token": "x"}
                if method in ("POST", "PUT") else None)
        assert r.status_code == 404
        assert "allow" not in r.headers, "a 405 Allow header leaked the routes"
        if method != "HEAD":
            assert r.json() == {"detail": "Not Found"}
        assert not touched, "a route did work with the flag OFF"

    async def test_the_gateway_router_answers_405_for_a_wrong_method(self, monkeypatch):
        """Recorded, not a fence of EA-2a: the gateway router keeps its 405,
        because it sits behind default-deny and the gateway serves many apps."""
        monkeypatch.setattr(get_settings(), "agent_access_enabled", False)

        async def _go() -> httpx.Response:
            app = _gateway_app(str(uuid.uuid4()))
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://gateway"
            ) as client:
                return await client.get("/agent-access/authorize/check")

        r = await asyncio.create_task(_go())
        assert r.status_code == 405

    @pytest.mark.parametrize("path", ["/agent-access/authorize/check",
                                      "/agent-access/authorize/approve"])
    async def test_every_gateway_route_is_404(self, monkeypatch, path):
        monkeypatch.setattr(get_settings(), "agent_access_enabled", False)
        touched = []

        async def _spy(*a, **k):
            touched.append(a)

        for name in ("get_client", "create_connection", "mint_code"):
            monkeypatch.setattr(agent_tokens, name, _spy)
        r = await _gw(_gateway_app(str(uuid.uuid4())), path, _authorize())
        assert r.status_code == 404
        assert not touched, "a route did work with the flag OFF"

    def test_the_flag_defaults_off(self):
        from acb_common.settings import Settings

        assert Settings.model_fields["agent_access_enabled"].default is False


_ORG_X = "1a1a1a1a-0000-4000-8000-00000000001a"
_ORG_Y = "2b2b2b2b-0000-4000-8000-00000000002b"
_ORG_Z = "3c3c3c3c-0000-4000-8000-00000000003c"

_ORG_NOT_ENABLED = {
    "error": "org_not_enabled",
    "error_description": "Your organization has not turned on agent connections yet.",
    "redirect_to": None,
}


def _orgs(monkeypatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "agent_access_orgs", value)


class TestTheOrgAllowlist:
    """EA-10p (spec §10.6, EA3-27): the parser and ``org_allowed``."""

    def test_the_setting_defaults_to_no_organization(self):
        from acb_common.settings import Settings

        assert Settings.model_fields["agent_access_orgs"].default == ""

    @pytest.mark.parametrize("raw", ["", " ", ",", " , ,"])
    def test_an_empty_value_allows_no_organization(self, monkeypatch, raw):
        _orgs(monkeypatch, raw)
        assert agent_oauth.allowed_orgs() == frozenset()
        assert not agent_oauth.org_allowed(_ORG_X)

    def test_a_star_allows_each_organization(self, monkeypatch):
        _orgs(monkeypatch, "*")
        assert agent_oauth.org_allowed(_ORG_X)
        assert agent_oauth.org_allowed(uuid.UUID(_ORG_Y))
        assert agent_oauth.org_allowed(str(uuid.uuid4()))

    @pytest.mark.parametrize("value", [None, "", "not-a-uuid", _ORG_X + "x", "*"])
    def test_a_value_that_is_not_an_org_id_is_refused_even_with_a_star(
            self, monkeypatch, value):
        _orgs(monkeypatch, "*")
        assert not agent_oauth.org_allowed(value)

    def test_a_list_allows_its_ids_only(self, monkeypatch):
        _orgs(monkeypatch, f"{_ORG_X},{_ORG_Y}")
        assert agent_oauth.org_allowed(_ORG_X)
        assert agent_oauth.org_allowed(_ORG_Y)
        assert not agent_oauth.org_allowed(_ORG_Z)

    def test_the_spaces_go_and_the_case_does_not_count(self, monkeypatch):
        _orgs(monkeypatch, f"  {_ORG_X.upper()} ,\t{_ORG_Y}  ")
        assert agent_oauth.allowed_orgs() == frozenset({_ORG_X, _ORG_Y})
        assert agent_oauth.org_allowed(_ORG_X.upper())

    @pytest.mark.parametrize("bad", [
        "fracktal", "123", "**", "{" + _ORG_Z + "}", "urn:uuid:" + _ORG_Z,
        _ORG_Z.replace("-", ""), _ORG_Z + ";" + _ORG_Y, "' OR 1=1 --",
    ])
    def test_a_bad_entry_allows_nothing(self, monkeypatch, bad):
        """A bad entry is dropped. A good entry beside it still counts, and a
        bad entry alone leaves the list empty, which allows no organization."""
        _orgs(monkeypatch, f"{bad}, {_ORG_X}")
        assert agent_oauth.allowed_orgs() == frozenset({_ORG_X})
        assert not agent_oauth.org_allowed(_ORG_Z)
        _orgs(monkeypatch, bad)
        assert agent_oauth.allowed_orgs() == frozenset()
        assert not agent_oauth.org_allowed(_ORG_Z)


class TestTheRefreshReuseGrace:
    """MCP-G17f (task 4032): the one reader of the grace window and its cap.

    The R8 cases of the window are ``TestTheGraceWindow`` in
    ``test_agent_connection_tokens.py``.
    """

    def test_the_setting_defaults_to_off(self):
        from acb_common.settings import Settings

        assert Settings.model_fields["agent_refresh_reuse_grace_s"].default == 0
        assert agent_oauth.REFRESH_REUSE_GRACE_MAX_S == 60

    @pytest.mark.parametrize(("raw", "want"), [
        (0, 0), (-5, 0), (1, 1), (30, 30), (60, 60), (61, 60),
        (300, 60), (10_000, 60), (True, 0), ("30", 0), (None, 0), (2.5, 0),
    ])
    def test_the_reader_clamps_to_the_cap(self, monkeypatch, raw, want):
        monkeypatch.setattr(get_settings(), "agent_refresh_reuse_grace_s", raw)
        assert agent_oauth.refresh_reuse_grace_s() == want

    def test_the_env_key_sets_it(self, monkeypatch):
        from acb_common.settings import Settings

        monkeypatch.setenv("AGENT_REFRESH_REUSE_GRACE_S", "45")
        assert Settings().agent_refresh_reuse_grace_s == 45

    @pytest.mark.parametrize("raw", [0, -1, True, None])
    async def test_a_window_of_zero_runs_no_sql(self, monkeypatch, raw):
        """F1 (R7). With the window off, ``_in_grace`` must not ask the
        database. ``used_at > now() - 0`` can be true for a rotation that
        started before the winner spent the token, so a query at 0 would
        give a pair where rule 5 says revoke. A fake session fails on any
        ``execute``. Mutation: delete the ``grace_s <= 0`` guard, and this
        goes red."""
        monkeypatch.setattr(get_settings(), "agent_refresh_reuse_grace_s", raw)

        class _NoSql:
            async def execute(self, *_a, **_k):
                raise AssertionError("_in_grace ran SQL with the window off")

        found = await agent_tokens._in_grace(_NoSql(), "h" * 64, CLIENT, None)
        assert found is None

    async def test_a_window_above_zero_asks_with_the_capped_value(
            self, monkeypatch):
        """The twin: the fake sees one query, with the capped window."""
        monkeypatch.setattr(get_settings(), "agent_refresh_reuse_grace_s", 999)
        seen: list[dict] = []

        class _Result:
            def one_or_none(self):
                return None

        class _Recorder:
            async def execute(self, _stmt, params):
                seen.append(params)
                return _Result()

        assert await agent_tokens._in_grace(_Recorder(), "h" * 64, CLIENT, None) \
            is None
        assert [p["grace_s"] for p in seen] == [60.0]


class TestTheConsentRoutesCheckTheList:
    """EA-10p door 1, database-free. A refused organization gets the 403 of
    rule 11 before the client fetch, the ticket and the code."""

    @pytest.mark.parametrize("path", ["/agent-access/authorize/check",
                                      "/agent-access/authorize/approve"])
    @pytest.mark.parametrize("listed", ["", _ORG_Y, f"{_ORG_Y},{_ORG_Z}"])
    async def test_an_organization_off_the_list_is_refused_first(
            self, monkeypatch, redis, path, listed):
        _orgs(monkeypatch, listed)
        touched = []

        async def _spy(*a, **k):
            touched.append(a)

        for name in ("get_client", "cache_cimd_client", "create_connection",
                     "mint_code"):
            monkeypatch.setattr(agent_tokens, name, _spy)
        body = _authorize()
        ticket = _plant_ticket(redis, body, _ORG_X)
        if path.endswith("approve"):
            body["consent_ticket"] = ticket
        planted = dict(redis.store)
        r = await _gw(_gateway_app(_ORG_X), path, body)
        assert r.status_code == 403, r.text
        assert r.json() == {"detail": _ORG_NOT_ENABLED}
        assert r.headers["cache-control"] == "no-store"
        assert not touched, "a refused organization reached the store"
        assert redis.calls == [], "a refused organization reached Redis"
        assert redis.store == planted, "the refusal spent or wrote a ticket"

    async def test_the_member_check_still_comes_first(self, monkeypatch):
        """No bound tenant is the 403 of rule 1, not the allowlist 403."""
        _orgs(monkeypatch, "")
        r = await _gw(_gateway_app(None), "/agent-access/authorize/check", _authorize())
        assert r.status_code == 403
        assert r.json()["detail"] == (
            "An active member of an organization must approve an agent.")

    async def test_the_flag_off_is_404_even_for_a_listed_organization(self, monkeypatch):
        _orgs(monkeypatch, _ORG_X)
        monkeypatch.setattr(get_settings(), "agent_access_enabled", False)
        for path in ("/agent-access/authorize/check", "/agent-access/authorize/approve"):
            r = await _gw(_gateway_app(_ORG_X), path, _authorize())
            assert r.status_code == 404


class TestTheEdgeRefusesMalformedInput:
    """Every refusal here happens before the store is touched."""

    @pytest.fixture(autouse=True)
    def _no_store(self, monkeypatch):
        async def _boom(*a, **k):
            raise AssertionError("the store was reached")

        for name in ("get_client", "consume_code", "rotate_refresh", "lookup_token",
                     "issue_tokens", "revoke_connection"):
            monkeypatch.setattr(agent_tokens, name, _boom)

    @pytest.mark.parametrize("path", ["/oauth/token", "/oauth/revoke"])
    async def test_a_parameter_in_the_query_string_is_refused(self, path):
        async with _edge_client() as edge:
            r = await edge.post(
                f"{path}?code=abc", data={"grant_type": "authorization_code",
                                          "client_id": CLIENT, "token": "t"})
        assert r.status_code == 400
        assert r.json()["error"] == "invalid_request"
        assert r.headers["cache-control"] == "no-store"

    async def test_an_access_token_in_the_url_is_refused_on_any_route(self):
        async with _edge_client() as edge:
            r = await edge.get("/.well-known/oauth-authorization-server?access_token=x")
        assert r.status_code == 400
        assert r.json()["error"] == "invalid_request"

    async def test_json_is_refused(self):
        async with _edge_client() as edge:
            r = await edge.post("/oauth/token", json={"grant_type": "authorization_code"})
        assert r.status_code == 400
        assert r.json()["error"] == "invalid_request"

    async def test_a_body_over_the_cap_is_413(self):
        async with _edge_client() as edge:
            r = await edge.post(
                "/oauth/token", content=b"grant_type=" + b"x" * 9000,
                headers={"content-type": "application/x-www-form-urlencoded"})
        assert r.status_code == 413

    async def test_a_parameter_sent_twice_is_refused(self):
        async with _edge_client() as edge:
            r = await edge.post(
                "/oauth/token",
                content=b"grant_type=refresh_token&grant_type=authorization_code",
                headers={"content-type": "application/x-www-form-urlencoded"})
        assert r.status_code == 400
        assert r.json()["error"] == "invalid_request"

    async def test_an_unknown_grant_type(self):
        async with _edge_client() as edge:
            r = await edge.post(
                "/oauth/token", data={"grant_type": "password", "client_id": CLIENT})
        assert r.status_code == 400
        assert r.json()["error"] == "unsupported_grant_type"

    async def test_no_client_id_is_invalid_client(self):
        async with _edge_client() as edge:
            r = await edge.post("/oauth/token", data={"grant_type": "authorization_code"})
            rv = await edge.post("/oauth/revoke", data={"token": "x"})
        assert r.status_code == 401 and r.json()["error"] == "invalid_client"
        assert rv.status_code == 401 and rv.json()["error"] == "invalid_client"

    async def test_client_authentication_is_refused(self):
        async with _edge_client() as edge:
            r = await edge.post(
                "/oauth/token", data={"grant_type": "authorization_code", "client_id": CLIENT},
                headers={"authorization": "Basic eDp5"})
        assert r.status_code == 401
        assert r.json()["error"] == "invalid_client"

    @pytest.mark.parametrize("path", ["/oauth/token", "/oauth/revoke"])
    @pytest.mark.parametrize("field", ["client_id", "code", "token", "x\x00y"])
    @pytest.mark.parametrize("char", ["\x00", "\x01", "\x1f", "\x7f", "\n"])
    async def test_a_control_character_is_invalid_request_never_a_500(
        self, path, field, char
    ):
        """Fix round 1: Postgres refuses a NUL in text. One byte was a 500."""
        form = {"grant_type": "authorization_code", "client_id": CLIENT,
                "code": "c", "token": "t"}
        form[field] = f"a{char}b"
        async with _edge_client() as edge:
            r = await edge.post(path, data=form)
        assert r.status_code == 400, r.text
        assert r.json()["error"] == "invalid_request"


class TestTheGatewayRefusesControlCharacters:
    """A6: a control character in any field is a 422, before the store."""

    @pytest.mark.parametrize("over", [
        {"client_id": "https://client.example/m\x00.json"},
        {"redirect_uri": "http://127.0.0.1:33418/cb\x00"},
        {"state": "s\x01t"},
        {"scope": "projects:read\x7f"},
        {"scopes": ["projects:read\x00"]},
    ], ids=["client_id", "redirect_uri", "state", "scope", "scopes"])
    async def test_a_control_character_is_422(self, monkeypatch, over):
        touched = []

        async def _spy(*a, **k):
            touched.append(a)

        for name in ("get_client", "create_connection", "mint_code", "cache_cimd_client"):
            monkeypatch.setattr(agent_tokens, name, _spy)
        for path in ("/agent-access/authorize/check", "/agent-access/authorize/approve"):
            body = _authorize(**over)
            if path.endswith("check"):
                body.pop("scopes", None)
                if "scopes" in over:
                    body["state"] = "s\x00"
            r = await _gw(_gateway_app(str(uuid.uuid4())), path, body)
            assert r.status_code == 422, (path, r.text)
        assert not touched, "the store was reached"


class TestTheSharedRules:
    def test_pkce_is_s256(self):
        assert agent_oauth.pkce_matches(VERIFIER, CHALLENGE)
        assert not agent_oauth.pkce_matches(VERIFIER + "x", CHALLENGE)
        # A plain challenge (the verifier itself) never matches.
        assert not agent_oauth.pkce_matches(VERIFIER, VERIFIER)
        assert not agent_oauth.pkce_matches("short", agent_oauth.s256("short"))

    @pytest.mark.parametrize("client_id", [
        "http://client.example/m.json",
        "https://client.example",
        "https://client.example/",
        "https://client.example/a/../m.json",
        "https://user:pw@client.example/m.json",
        "https://client.example/m.json?x=1",
        "https://client.example/m.json#f",
        "https://client.example\\@evil.example/m.json",
        "client.example/m.json",
    ])
    def test_a_bad_cimd_client_id(self, client_id):
        assert not agent_oauth.is_cimd_client_id(client_id)

    def test_a_good_cimd_client_id(self):
        assert agent_oauth.is_cimd_client_id(CLIENT)

    @pytest.mark.parametrize("uri", [
        "javascript:alert(1)", "data:text/html,x", "http://evil.example/cb",
        "https://client.example/cb#frag", "https://u:p@client.example/cb",
        "file:///etc/passwd", "vbscript:x",
    ])
    def test_a_redirect_that_is_refused(self, uri):
        assert not agent_oauth.is_allowed_redirect_uri(uri)

    @pytest.mark.parametrize("uri", [
        REDIRECT, "http://localhost:9/cb", "http://[::1]:9/cb",
        "https://claude.ai/api/mcp/auth_callback",
        "com.example.app:/oauth/callback",
    ])
    def test_a_redirect_that_is_allowed(self, uri):
        assert agent_oauth.is_allowed_redirect_uri(uri)

    def test_scopes_are_filtered_to_the_supported_ones(self):
        assert agent_oauth.parse_scope("offline_access email projects:read") == (
            "projects:read", "offline_access")
        with pytest.raises(ValueError):
            agent_oauth.parse_scope('projects:read "x"')

    # Fix round 1, A2: a Cyrillic letter (U+0430) looks like the Latin "a".
    _HOMOGRAPH = f"https://cl{_CYR_A}ude.ai/oauth/metadata.json"

    def test_a_homograph_client_id_is_refused(self):
        assert not agent_oauth.is_cimd_client_id(self._HOMOGRAPH)

    @pytest.mark.parametrize("uri", [
        f"https://cl{_CYR_A}ude.ai/api/mcp/auth_callback",
        f"http://127.0.0.1:9/c{_CYR_A}llback",
        f"com.cursor-retri{_CYR_IE}val.app:/oauth/callback",
    ])
    def test_a_non_ascii_redirect_is_refused(self, uri):
        assert not agent_oauth.is_allowed_redirect_uri(uri)

    def test_a_punycode_client_shows_as_punycode(self):
        client = "https://xn--claude-2of.ai/oauth/metadata.json"
        assert agent_oauth.is_cimd_client_id(client)
        assert agent_oauth.client_origin(client) == "https://xn--claude-2of.ai"
        assert agent_oauth.redirect_host("https://xn--claude-2of.ai/cb") == "xn--claude-2of.ai"
        assert agent_oauth.is_allowed_redirect_uri("https://xn--claude-2of.ai/cb")

    def test_the_shown_host_is_always_ascii(self):
        """The second line, should a Unicode URL ever reach the display."""
        origin = agent_oauth.client_origin(self._HOMOGRAPH)
        host = agent_oauth.redirect_host(f"https://cl{_CYR_A}ude.ai/cb")
        assert origin.isascii() and "xn--" in origin
        assert host.isascii() and host.startswith("xn--")

    def test_the_redirect_keeps_the_client_query(self):
        url = agent_oauth.authorization_redirect(
            "https://c.example/cb?a=1", {"code": "C", "state": None, "iss": ISSUER})
        assert _query(url) == {"a": "1", "code": "C", "iss": ISSUER}


_LH = "http://localhost/callback"
_V4 = "http://127.0.0.1/callback"
_V6 = "http://[::1]/callback"


class TestTheLoopbackRedirectMatch:
    """EA-2c (spec §10.4, EA3-23): a loopback registration with no port
    accepts any port. ``agent_oauth.redirect_uri_matches`` is the one rule.

    The match compares RAW strings, so a host keeps its case and its form,
    and a port has one spelling. Each case below went red under a named
    mutation of the rule before it was trusted.
    """

    @pytest.mark.parametrize(("requested", "registered"), [
        ("http://localhost:53122/callback", _LH),
        ("http://127.0.0.1:53122/callback", _V4),
        ("http://[::1]:53122/callback", _V6),
        ("http://localhost:1/callback", _LH),
        ("http://localhost:65535/callback", _LH),
        ("http://localhost:5555/callback?a=1", "http://localhost/callback?a=1"),
        ("http://localhost:5555", "http://localhost"),
    ], ids=["localhost", "127.0.0.1", "[::1]", "port-1", "port-65535",
            "same-query", "no-path"])
    def test_a_port_on_a_portless_loopback_registration_passes(
        self, requested, registered
    ):
        assert agent_oauth.redirect_uri_matches(requested, [registered])

    @pytest.mark.parametrize("uri", [_LH, _V4, _V6, REDIRECT,
                                     "https://claude.ai/api/mcp/auth_callback"])
    def test_the_exact_string_still_passes(self, uri):
        """The exact match runs first: no port against no port passes."""
        assert agent_oauth.redirect_uri_matches(uri, [uri])

    @pytest.mark.parametrize(("requested", "registered"), [
        # Another host, path or scheme.
        ("http://127.0.0.1:5555/callback", _LH),
        ("http://localhost:5555/callback", _V4),
        ("http://evil.example:5555/callback", _LH),
        ("http://localhost:5555/other", _LH),
        ("http://localhost:5555/callback/", _LH),
        ("http://localhost:5555/", _LH),
        ("https://localhost:5555/callback", _LH),
        ("HTTP://localhost:5555/callback", _LH),
        # A host that only starts like a loopback host.
        ("http://localhost.evil.com/callback", _LH),
        ("http://localhost.evil.com:5555/callback", _LH),
        # A user name or a password.
        ("http://localhost@evil.com/callback", _LH),
        ("http://localhost:5555@evil.com/callback", _LH),
        ("http://user@localhost:5555/callback", _LH),
        ("http://user:pw@localhost:5555/callback", _LH),
        # Another query, and a fragment.
        ("http://localhost:5555/callback?x=1", _LH),
        ("http://localhost:5555/callback?", _LH),
        ("http://localhost:5555/callback?a=2", "http://localhost/callback?a=1"),
        ("http://localhost:5555/callback#f", _LH),
        ("http://localhost:5555/callback#", _LH),
        # Another spelling of a loopback host.
        ("http://LOCALHOST:5555/callback", _LH),
        ("http://localhost.:5555/callback", _LH),
        ("http://0.0.0.0:5555/callback", _V4),
        ("http://127.0.0.2:5555/callback", _V4),
        ("http://[0:0:0:0:0:0:0:1]:5555/callback", _V6),
        ("http://[::ffff:127.0.0.1]:5555/callback", _V4),
        ("http://[::ffff:127.0.0.1]:5555/callback", _V6),
        ("http://local%68ost:5555/callback", _LH),
        ("http://127.0.0.%31:5555/callback", _V4),
        # A port in a bad form.
        ("http://localhost:0/callback", _LH),
        ("http://localhost:65536/callback", _LH),
        ("http://localhost:99999/callback", _LH),
        ("http://localhost:05555/callback", _LH),
        ("http://localhost:/callback", _LH),
        ("http://localhost:+5555/callback", _LH),
        (f"http://localhost:5{_ARABIC_FIVE * 3}/callback", _LH),
        ("http://localhost:5555:5555/callback", _LH),
    ], ids=[
        "other-host", "other-host-v4", "evil-host", "other-path", "slash-path",
        "root-path", "https-against-http", "upper-scheme",
        "localhost.evil.com", "localhost.evil.com-port",
        "userinfo-host", "port-then-userinfo", "user", "user-password",
        "query-added", "bare-question-mark", "query-differs", "fragment",
        "bare-hash",
        "LOCALHOST", "localhost.", "0.0.0.0", "127.0.0.2", "[0:0:0:0:0:0:0:1]",
        "[::ffff:127.0.0.1]-v4", "[::ffff:127.0.0.1]-v6", "percent-escape",
        "percent-escape-v4",
        "port-0", "port-65536", "port-99999", "port-05555", "port-empty",
        "port-plus", "port-arabic-digits", "two-ports",
    ])
    def test_a_request_that_is_refused(self, requested, registered):
        assert not agent_oauth.redirect_uri_matches(requested, [registered])

    @pytest.mark.parametrize(("requested", "registered"), [
        ("https://localhost:5555/callback", "https://localhost/callback"),
        ("http://127.0.0.1:33419/callback", REDIRECT),
        ("http://127.0.0.1:33418:5555/callback", REDIRECT),
        ("http://evil.example:5555/callback", "http://evil.example/callback"),
        ("https://claude.ai:443/api/mcp/auth_callback",
         "https://claude.ai/api/mcp/auth_callback"),
        ("http://LOCALHOST:5555/callback", "http://LOCALHOST/callback"),
        ("http://localhost.:5555/callback", "http://localhost./callback"),
        ("http://u@localhost:5555/callback", "http://u@localhost/callback"),
        ("http://localhost:5555/callback#x", "http://localhost/callback#x"),
        ("cursor://x:5555/cb", "cursor://x/cb"),
    ], ids=["https-loopback", "registered-port", "registered-port-plus-port",
            "not-loopback", "https-default-port", "registered-LOCALHOST",
            "registered-trailing-dot", "registered-user", "registered-fragment",
            "private-use-scheme"])
    def test_any_other_registration_needs_the_exact_string(self, requested, registered):
        assert not agent_oauth.redirect_uri_matches(requested, [registered])

    def test_an_empty_or_odd_input_matches_nothing(self):
        assert not agent_oauth.redirect_uri_matches(None, [_LH])
        assert not agent_oauth.redirect_uri_matches("", [""])
        assert not agent_oauth.redirect_uri_matches("http://localhost:5555/callback", [])
        assert agent_oauth.redirect_uri_matches(
            "http://localhost:5555/callback", [None, 7, _LH])

    def test_the_claude_code_document_matches_a_random_port(self):
        document = json.loads(_CLAUDE_CODE_DOCUMENT)
        assert document["client_id"] == CLAUDE_CODE
        registered = document["redirect_uris"]
        assert registered == [_LH, _V4]
        assert agent_oauth.redirect_uri_matches(CLAUDE_REDIRECT, registered)
        assert agent_oauth.redirect_uri_matches("http://127.0.0.1:53122/callback", registered)
        assert not agent_oauth.redirect_uri_matches("http://[::1]:53122/callback", registered)


class TestTheLoopbackRedirectThroughTheRoute:
    """EA-2c: ``_validate`` asks ``redirect_uri_matches``, not ``in``.

    The store is replaced here, so this class runs with no database. The
    full round trip on a real database is ``TestClaudeCodeEndToEnd``.
    """

    @pytest.fixture(autouse=True)
    def _no_db(self, monkeypatch):
        async def _no_client(client_id):
            return None

        async def _cached(client_id, metadata):
            return True

        monkeypatch.setattr(agent_tokens, "get_client", _no_client)
        monkeypatch.setattr(agent_tokens, "cache_cimd_client", _cached)

    async def _check(self, redirect_uri: str) -> httpx.Response:
        return await _gw(
            _gateway_app(str(uuid.uuid4())), "/agent-access/authorize/check",
            _authorize(client_id=CLAUDE_CODE, redirect_uri=redirect_uri))

    @pytest.mark.parametrize("uri", [CLAUDE_REDIRECT, "http://127.0.0.1:61001/callback",
                                     "http://localhost/callback"])
    async def test_the_claude_code_client_passes_the_check(self, web, uri):
        r = await self._check(uri)
        assert r.status_code == 200, r.text
        view = r.json()
        assert view["client"] == {"client_id": CLAUDE_CODE, "host": "claude.ai",
                                  "name": "Claude Code", "origin": "https://claude.ai"}
        assert view["redirect_uri"] == uri
        assert view["deny_redirect_to"].startswith(uri + "?")

    async def test_a_dark_opt_in_scope_is_dropped_from_a_request(self, web, monkeypatch):
        """STU-MCP S1 (``ai_studio.md`` §6.9). A client may name a scope that no
        metadata shows. While the flag names no org, no grant holds it, so a
        flip never opens a publish to an older connection."""
        from acb_common import get_settings

        async def scopes() -> list[str]:
            r = await _gw(
                _gateway_app(str(uuid.uuid4())), "/agent-access/authorize/check",
                _authorize(client_id=CLAUDE_CODE, redirect_uri=CLAUDE_REDIRECT,
                           scope="projects:read studio:write studio:release"))
            assert r.status_code == 200, r.text
            return r.json()["scopes"]

        monkeypatch.setattr(get_settings(), "studio_folder_orgs", "")
        monkeypatch.setattr(get_settings(), "studio_mcp_publish_orgs", "")
        assert await scopes() == ["projects:read"]
        monkeypatch.setattr(get_settings(), "studio_folder_orgs", "*")
        assert await scopes() == ["projects:read", "studio:write"]
        monkeypatch.setattr(get_settings(), "studio_mcp_publish_orgs", "*")
        assert await scopes() == ["projects:read", "studio:write", "studio:release"]

    @pytest.mark.parametrize("uri", [
        "http://localhost:05555/callback",
        "http://LOCALHOST:5555/callback", "http://localhost:5555/callback?x=1",
        "http://[::1]:5555/callback", "http://localhost:5555/other",
    ])
    async def test_a_bad_loopback_request_is_refused_with_no_redirect(self, web, uri):
        """Each of these passes ``is_allowed_redirect_uri``. Only the match refuses."""
        assert agent_oauth.is_allowed_redirect_uri(uri)
        r = await self._check(uri)
        assert r.status_code == 400, r.text
        detail = r.json()["detail"]
        assert detail["error"] == "invalid_request"
        assert detail["redirect_to"] is None, "an unverified redirect was offered"


class _DocServer:
    """A local HTTP server for the REAL ``outbound_guard.send`` (fix round 1, A1).

    It compresses when the request accepts gzip, as most web servers do, or
    always, when ``encoding`` says so. It records the Accept-Encoding it saw.
    """

    def __init__(self, document: dict, encoding: str | None = None) -> None:
        import gzip
        import threading
        import zlib
        from http.server import BaseHTTPRequestHandler, HTTPServer

        body = json.dumps(document).encode()
        seen: dict[str, str | None] = {}
        self.seen = seen

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                accepted = self.headers.get("Accept-Encoding")
                seen["accept_encoding"] = accepted
                payload, sent_encoding = body, None
                if encoding == "deflate":
                    payload, sent_encoding = zlib.compress(body), "deflate"
                elif encoding == "gzip" or "gzip" in (accepted or ""):
                    payload, sent_encoding = gzip.compress(body), "gzip"
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                if sent_encoding:
                    self.send_header("Content-Encoding", sent_encoding)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args) -> None:
                pass

        self._server = HTTPServer(("127.0.0.1", 0), _Handler)
        self.port = self._server.server_address[1]
        self.url = f"http://c.example:{self.port}/client.json"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


class TestTheFetchReadsPlainBytes:
    """A1: the guard reads RAW bytes, so the fetch must ask for ``identity``.

    The REAL ``outbound_guard.send`` runs against a local server. Only
    ``check_url`` is replaced, to pin the URL to 127.0.0.1, because the real
    check refuses a local address (as it must).
    """

    @pytest.fixture
    def pin_local(self, monkeypatch):
        async def _pinned(url: str) -> outbound_guard.Target:
            return outbound_guard.Target(url=httpx.URL(url), host="c.example", ip="127.0.0.1")

        monkeypatch.setattr(outbound_guard, "check_url", _pinned)

    async def test_a_server_that_gzips_when_asked_sends_plain_json(self, pin_local):
        server = _DocServer(_document())
        try:
            doc = await agent_access._fetch_document(server.url)
        finally:
            server.close()
        assert server.seen["accept_encoding"] == "identity"
        assert doc["client_id"] == CLIENT

    @pytest.mark.parametrize("encoding", ["gzip", "deflate"])
    async def test_a_compressed_answer_is_refused_cleanly(self, pin_local, encoding):
        server = _DocServer(_document(), encoding=encoding)
        try:
            with pytest.raises(agent_access.ClientRefused) as caught:
                await agent_access._fetch_document(server.url)
        finally:
            server.close()
        assert caught.value.reason == "compressed"


class TestTheCimdFetchGoesThroughTheGuard:
    """A private address, a body over the cap and a slow host are refused."""

    @pytest.mark.parametrize("ip", ["10.9.8.7", "127.0.0.1", "169.254.169.254", "::1"])
    async def test_a_private_address_is_refused_before_any_request(self, web, monkeypatch, ip):
        monkeypatch.setattr(outbound_guard, "_resolve", lambda host, port: [ip])
        with pytest.raises(agent_access.ClientRefused) as caught:
            await agent_access._fetch_document(CLIENT)
        assert caught.value.reason in ("not public", "local")
        assert web.sent == [], "a request left for a private address"

    async def test_a_body_over_the_cap_is_refused(self, web):
        web.docs[CLIENT] = (200, json.dumps(_document(client_name="x" * 6000)).encode())
        with pytest.raises(agent_access.ClientRefused) as caught:
            await agent_access._fetch_document(CLIENT)
        assert caught.value.reason == "too large"

    async def test_the_cap_stays_under_the_guards_own_cap(self, monkeypatch):
        """The guard cuts a body at its cap and says nothing. A cut body must
        still read as too large, so our cap is always smaller."""
        monkeypatch.setattr(get_settings(), "agent_cimd_max_bytes", 10**9)
        assert agent_access._cap() < outbound_guard.MAX_ANSWER_BYTES

    async def test_a_slow_host_is_refused(self, web, monkeypatch):
        monkeypatch.setattr(get_settings(), "agent_cimd_timeout_s", 0.2)
        web.delay = 5.0
        with pytest.raises(agent_access.ClientRefused) as caught:
            await asyncio.wait_for(agent_access._fetch_document(CLIENT), 3)
        assert caught.value.reason == "timeout"

    async def test_a_status_other_than_200_is_refused(self, web):
        web.docs[CLIENT] = (500, b"{}")
        with pytest.raises(agent_access.ClientRefused):
            await agent_access._fetch_document(CLIENT)

    async def test_a_good_document_is_fetched(self, web):
        doc = await agent_access._fetch_document(CLIENT)
        assert doc["client_id"] == CLIENT
        assert web.sent == [CLIENT]

    @pytest.mark.parametrize(("over", "reason"), [
        ({"client_id": "https://evil.example/m.json"}, "client_id does not match the URL"),
        ({"client_secret": "s"}, "a metadata document holds no secret"),
        ({"token_endpoint_auth_method": "client_secret_basic"},
         "token_endpoint_auth_method must be none"),
        ({"redirect_uris": []}, "redirect_uris must list 1 to 20 URIs"),
        ({"redirect_uris": ["javascript:alert(1)"]}, "no redirect URI is allowed"),
        ({"response_types": ["token"]}, "response_types must include code"),
    ])
    def test_the_document_checks(self, over, reason):
        with pytest.raises(agent_access.ClientRefused) as caught:
            agent_access._validated_metadata(CLIENT, _document(**over))
        assert caught.value.reason == reason


def _module_tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _docstring_ids(tree: ast.Module) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                ids.add(id(body[0].value))
    return ids


#: Input names that would carry a tenant or a member. No module of either
#: half may read one: not as a form key, a header, a query key or a field.
_IDENTITY_INPUTS = frozenset({
    "organization_id", "org_id", "organization", "org", "tenant", "tenant_id",
    "member", "member_email", "user_email", "email", "user", "user_id",
    "x-user-email", "x-user-role", "x-organization-id", "x-tenant-id", "x-org-id",
})


def _edge_files() -> list[Path]:
    files = sorted(_EDGE_DIR.glob("*.py"))
    assert files, "the edge package moved"
    return files


#: The ONE response-mapping module of the edge (EA3-9). It reads gateway
#: RESPONSES, so ``whoami`` must name ``"email"``. It is the only edge file
#: the old refusal exempts, and the AST tests below hold it instead.
_MAPPING_FILE = _EDGE_DIR / "tools.py"

#: The module of the MCP prompt (EA-6e). Its message carries the MCP role
#: ``"user"``, which is a protocol value and not an identity input.
_PROMPTS_FILE = _EDGE_DIR / "prompts.py"


def _prompt_role_ids(tree: ast.Module) -> set[int]:
    """The ids of each ``"user"`` that is the value of a ``"role"`` key in a
    dict display (EA-6e). No other position is exempt."""
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if (isinstance(key, ast.Constant) and key.value == "role"
                        and isinstance(value, ast.Constant) and value.value == "user"):
                    found.add(id(value))
    return found

#: The attributes that read a request input in Starlette and FastAPI.
_REQUEST_READ_ATTRIBUTES = frozenset({
    "headers", "query_params", "form", "cookies", "path_params", "scope", "url"})

#: The methods that read a request body (fix round 1).
_REQUEST_READ_METHODS = frozenset({"body", "json", "form"})

#: The FastAPI parameter markers that read a request input.
_REQUEST_READ_CALLS = frozenset({"Header", "Query", "Form", "Cookie"})


def _identity_literal_positions(tree: ast.Module) -> set[int]:
    """The ids of the string constants in the three allowed positions: the
    first argument of a ``.get()`` call, a subscript index, a dict key."""
    allowed: set[int] = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get" and node.args):
            allowed.add(id(node.args[0]))
        elif isinstance(node, ast.Subscript):
            allowed.add(id(node.slice))
        elif isinstance(node, ast.Dict):
            allowed.update(id(k) for k in node.keys if k is not None)
    return allowed


def _identity_literal_findings(tree: ast.Module) -> list[str]:
    docs = _docstring_ids(tree)
    allowed = _identity_literal_positions(tree)
    return [
        f"line {node.lineno} names {node.value!r} outside a response-key position"
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
        and id(node) not in docs and id(node) not in allowed
        and node.value.strip().lower() in _IDENTITY_INPUTS
    ]


def _request_read_findings(tree: ast.Module) -> list[str]:
    """A HEURISTIC that catches the common shapes of a request read (§9.4).

    It does not catch a literal that reaches a read through a variable, or an
    attribute name that the code computes without ``getattr``. The real guards
    are that ``tools.py`` receives no ``Request`` object
    (:meth:`TestTheStructuralFences.test_the_mapping_module_receives_no_request`)
    and coverage rule 4.
    """
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            modules = ([a.name for a in node.names] if isinstance(node, ast.Import)
                       else [node.module or ""])
            for module in modules:
                if module.split(".")[0] in {"fastapi", "starlette"}:
                    found.append(f"line {node.lineno} imports {module}")
            for alias in node.names:
                if "Request" in {alias.name, alias.asname}:
                    found.append(f"line {node.lineno} imports a Request")
        elif isinstance(node, ast.Attribute):
            if node.attr in _REQUEST_READ_ATTRIBUTES:
                found.append(f"line {node.lineno} reads .{node.attr}")
            if node.attr == "Request":
                found.append(f"line {node.lineno} names Request")
        elif isinstance(node, ast.Name) and node.id == "Request":
            found.append(f"line {node.lineno} names Request")
        if isinstance(node, ast.Call):
            func = node.func
            name = (func.id if isinstance(func, ast.Name)
                    else func.attr if isinstance(func, ast.Attribute) else "")
            if name in _REQUEST_READ_CALLS:
                found.append(f"line {node.lineno} calls {name}")
            if isinstance(func, ast.Attribute) and func.attr in _REQUEST_READ_METHODS:
                found.append(f"line {node.lineno} calls .{func.attr}()")
            if name == "getattr" and len(node.args) >= 2:
                # Any second argument: a computed name reaches any attribute.
                found.append(f"line {node.lineno} calls getattr")
    return found


class TestTheStructuralFences:
    """R7: the rules of the two halves, read from the source."""

    def test_the_edge_imports_neither_the_gateway_nor_the_guard(self):
        for path in _edge_files():
            for node in ast.walk(_module_tree(path)):
                names: list[str] = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""] + [a.name for a in node.names]
                for name in names:
                    assert not name.startswith("gateway"), f"{path.name} imports {name}"
                    assert "outbound_guard" not in name, f"{path.name} imports {name}"

    @pytest.mark.parametrize("path", [
        *(p for p in sorted(_EDGE_DIR.glob("*.py")) if p != _MAPPING_FILE),
        _ACCESS_FILE,
    ], ids=lambda p: p.name)
    def test_no_module_reads_a_tenant_or_a_member_from_input(self, path):
        """A string that names an identity input appears nowhere but a docstring.

        Every edge module but ``tools.py`` (EA3-9). The three tests below hold
        that one module.
        """
        tree = _module_tree(path)
        docs = _docstring_ids(tree)
        roles = _prompt_role_ids(tree) if path == _PROMPTS_FILE else set()
        for node in ast.walk(tree):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and id(node) not in docs and id(node) not in roles):
                assert node.value.strip().lower() not in _IDENTITY_INPUTS, (
                    f"{path.name}:{node.lineno} names {node.value!r}")

    def test_the_prompt_role_is_the_one_exempt_position(self):
        """EA-6e. ``prompts.py`` may name ``"user"`` only as the value of
        ``"role"`` in a dict display: the role of an MCP prompt message. The
        same word anywhere else in the file still fails."""
        assert _PROMPTS_FILE.is_file(), "prompts.py moved: update the fence"
        allowed = ast.parse('m = {"role": "user", "content": {}}')
        assert len(_prompt_role_ids(allowed)) == 1
        for source in ('m = {"role": "member"}', 'm = {"who": "user"}',
                       'm = {"user": "role"}', 'm = ("role", "user")',
                       'h.get("user")'):
            assert not _prompt_role_ids(ast.parse(source)), source

    def test_the_exemption_is_the_one_mapping_module(self):
        """EA3-9. Exactly one edge file leaves the old refusal, and it exists."""
        assert _MAPPING_FILE.is_file(), "tools.py moved: update the fence and §9.4"
        assert _MAPPING_FILE.parent == _EDGE_DIR
        assert _MAPPING_FILE.name == "tools.py"

    def test_the_mapping_module_names_an_identity_only_as_a_response_key(self):
        """EA3-9, §9.4 rule 1. ``"email"`` may be a ``.get()`` argument, a
        subscript index or a dict-display key, and nothing else."""
        findings = _identity_literal_findings(_module_tree(_MAPPING_FILE))
        assert not findings, "tools.py:\n  " + "\n  ".join(findings)

    def test_the_mapping_module_receives_no_request(self):
        """The real guard behind the heuristic scan: a tool call gets the
        parsed arguments and a :class:`Context` of the caller and the key, and
        never the request object. SW-7 adds the session key, a string that
        ``mcp.py`` verified from ``Mcp-Session-Id``, still no request.
        MCP-G28a adds the batch key, a string that only the edge can mint
        (``gateway_client.new_batch_key``). MCP-G28b leaves no tool that
        mints it. No request and no tool input sets it. EA-3c-5 adds ``handles``, a bool
        that ``mcp.py`` sets from the revision and two flags, still no
        request. Task 2474 adds ``tools_changed``, a bool that ``mcp.py``
        sets from the fingerprint of a verified ``Mcp-Session-Id`` and a
        flag, still no request."""
        import dataclasses
        import inspect

        from agent_edge import tools

        fields = {f.name: f.type for f in dataclasses.fields(tools.Context)}
        assert list(fields) == ["caller", "key", "session", "batch", "handles",
                                "tools_changed"]
        assert fields["session"] in ("str | None", str | None)
        assert fields["batch"] in ("str | None", str | None)
        assert fields["handles"] in ("bool", bool)
        assert tools.Context.__dataclass_fields__["batch"].default is None
        assert tools.Context.__dataclass_fields__["handles"].default is False
        assert fields["tools_changed"] in ("bool", bool)
        assert tools.Context.__dataclass_fields__["tools_changed"].default is False
        assert list(inspect.signature(tools.call).parameters) == [
            "tool", "ctx", "arguments"]
        assert list(inspect.signature(tools.Tool).parameters).count("request") == 0

    def test_the_mapping_module_reads_no_request_input(self):
        """EA3-9, §9.4 rules 2 and 3. No header, query, form, cookie or path
        parameter, no ``Request`` and no ``fastapi`` or ``starlette``."""
        findings = _request_read_findings(_module_tree(_MAPPING_FILE))
        assert not findings, "tools.py:\n  " + "\n  ".join(findings)

    @pytest.mark.parametrize("source,rule", [
        ("x = ('email',)", "literal"),
        ("x = ['member']", "literal"),
        ("f('org_id')", "literal"),
        ("x = d.get('a', 'email')", "literal"),
        ("x = request.headers.get('x-user-email')", "read"),
        ("x = request.query_params['org']", "read"),
        ("x = await request.form()", "read"),
        ("x = request.cookies", "read"),
        ("x = request.path_params", "read"),
        ("from fastapi import Header", "read"),
        ("import starlette.requests", "read"),
        ("from x import Request", "read"),
        ("def f(r: Request): pass", "read"),
        ("def f(e = Header(None)): pass", "read"),
        ("x = getattr(request, 'head' + 'ers')", "read"),
        ("x = getattr(row, name)", "read"),
        ("x = request.scope['headers']", "read"),
        ("x = request.url.query", "read"),
        ("x = await request.body()", "read"),
        ("x = await request.json()", "read"),
        ("x = await thing.form()", "read"),
    ])
    def test_the_two_scans_see_each_shape(self, source, rule):
        """The scans themselves, on small sources, so a scan that goes blind
        fails here and not only under a mutation."""
        tree = ast.parse(source)
        findings = (_identity_literal_findings(tree) if rule == "literal"
                    else _request_read_findings(tree))
        assert findings, source

    @pytest.mark.parametrize("source", [
        "x = body.get('email')",
        "x = row['organization_id']",
        "x = {'email': 1, 'organization_id': 2}",
        "x = lookup.organization_id",
    ])
    def test_the_response_key_positions_pass(self, source):
        tree = ast.parse(source)
        assert not _identity_literal_findings(tree)
        assert not _request_read_findings(tree)

    @pytest.mark.parametrize("path", [*sorted(_EDGE_DIR.glob("*.py")), _ACCESS_FILE],
                             ids=lambda p: p.name)
    def test_no_module_binds_a_tenant_itself(self, path):
        for node in ast.walk(_module_tree(path)):
            if isinstance(node, ast.Call):
                name = ast.unparse(node.func)
                assert not name.endswith(("bind_tenant", "tenant_session")), (
                    f"{path.name}:{node.lineno} calls {name}")

    def test_the_edge_never_creates_a_connection(self):
        for path in _edge_files():
            for node in ast.walk(_module_tree(path)):
                if isinstance(node, ast.Call):
                    name = ast.unparse(node.func)
                    assert not name.endswith(("create_connection", "mint_code")), (
                        f"{path.name}:{node.lineno} calls {name}")

    def test_the_connection_takes_the_member_from_the_session(self):
        calls = [
            node for node in ast.walk(_module_tree(_ACCESS_FILE))
            if isinstance(node, ast.Call)
            and ast.unparse(node.func).endswith("create_connection")
        ]
        assert len(calls) == 1
        assert ast.unparse(calls[0].args[0]) == "user.email"
        assert not {k.arg for k in calls[0].keywords} & {"organization_id", "org", "member_email"}

    def test_the_request_models_carry_no_identity_and_forbid_extras(self):
        for model in (agent_access.AuthorizeRequest, agent_access.ApproveRequest):
            assert model.model_config.get("extra") == "forbid", model.__name__
            assert not set(model.model_fields) & _IDENTITY_INPUTS, model.__name__

    def test_the_gateway_mounts_the_router_behind_default_deny(self):
        import gateway.main as main

        from tests.unit._routes import served_routes
        from tests.unit.test_default_deny_auth import _is_guarded

        routes = {
            r.path: r for r in served_routes(main.app.routes)
            if getattr(r, "path", "").startswith("/agent-access/")
        }
        # EA-4b added the member's own list and revoke (spec §15 EA-4b).
        # MCP-P1a added the two list routes of the app door (spec §19.4).
        # MCP-P1b-1 added the four routes of an app request (spec §19.5).
        # EA-19c added the four box-token routes (spec §10.9).
        # CLD-3a added the two cloud-place routes (metorite_forge.md §19.5).
        assert set(routes) == {"/agent-access/authorize/check",
                               "/agent-access/authorize/approve",
                               "/agent-access/connections",
                               "/agent-access/connections/{connection_id}",
                               "/agent-access/apps",
                               "/agent-access/apps/{app}",
                               "/agent-access/apps/{app}/requests",
                               "/agent-access/requests",
                               "/agent-access/requests/{request_id}",
                               "/agent-access/requests/{request_id}/decision",
                               "/agent-access/box-tokens/check",
                               "/agent-access/box-tokens",
                               "/agent-access/box-tokens/{connection_id}/rotate",
                               "/agent-access/box-tokens/revoke-all",
                               # SRV-2a: the one-time code of a machine.
                               "/agent-access/enroll-codes/check",
                               "/agent-access/enroll-codes",
                               "/agent-access/enroll-codes/{code_id}",
                               "/agent-access/cloud-places",
                               "/agent-access/cloud-places/{place_id}"}, (
            "the router did not mount — main.py swallows an import error")
        for path, route in routes.items():
            assert _is_guarded(route), path
            assert path not in main.PUBLIC_ROUTES


# ═══════════════════════════════════════════════════════════════════════════
# R8: the store on a phase-4-promoted catalog, as a non-privileged role
# ═══════════════════════════════════════════════════════════════════════════


def _exec_sql_file(conn, sql: str) -> None:
    with conn.connection.dbapi_connection.cursor() as cur:
        cur.execute(sql)


def _drop_database(admin_url, name: str) -> None:
    maint = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with maint.connect() as c:
        c.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = :d AND pid <> pg_backend_pid()"), {"d": name})
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
    maint.dispose()


@pytest.fixture(scope="module")
def promoted():
    """A dedicated, fully phase-4-promoted catalog and a non-privileged role."""
    admin_url = make_url(_URL)
    dedicated = f"{admin_url.database}_agentoauth"
    _clone_promoted_database(admin_url, dedicated)

    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)

    with create_engine(ded_admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE "
            f"rolname='{_APP_ROLE}') THEN CREATE ROLE {_APP_ROLE} LOGIN; "
            f"END IF; END $$;"))
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
            f"NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                       f"IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public "
                       f"TO {_APP_ROLE}"))

    org_a = str(uuid.uuid4())
    org_b = str(uuid.uuid4())
    with eng.begin() as conn:
        for oid, slug in ((org_a, "agentoauth-a"), (org_b, "agentoauth-b")):
            conn.execute(text(
                "INSERT INTO organization (id, slug, display_name) "
                "VALUES (:id, :slug, :name)"),
                {"id": oid, "slug": slug, "name": slug})

    class _NS:
        pass

    ns = _NS()
    ns.admin_engine = eng
    ns.app_dsn = admin_url.set(
        database=dedicated, username=_APP_ROLE, password=_APP_PW,
    ).render_as_string(hide_password=False)
    ns.org_a = org_a
    ns.org_b = org_b
    yield ns

    eng.dispose()
    _drop_database(admin_url, dedicated)


def _admin_one(promoted, sql: str, **params):
    with promoted.admin_engine.connect() as c:
        return c.execute(text(sql), params).one()


def _connection(promoted, connection_id: str):
    return _admin_one(
        promoted,
        "SELECT organization_id::text AS org, member_email, scopes, "
        "       pinned_projects::text[] AS pins, include_personal, "
        "       revoked_at IS NOT NULL AS revoked, client_origin, client_name "
        "  FROM agent_connection WHERE id = :i", i=connection_id)


def _connection_count(promoted) -> int:
    return _admin_one(promoted, "SELECT count(*) FROM agent_connection")[0]


async def _approve(promoted, session_org: str | None = None, *, session_email: str = MEMBER,
                   **over) -> httpx.Response:
    """Approve as the SESSION's member and org. ``over`` is the request body.

    EA-4a: the body carries a planted consent ticket for this member and
    org, so the approval reaches its own checks (:func:`_plant_ticket`).
    """
    org = session_org or promoted.org_a
    body = _authorize(**over)
    body["consent_ticket"] = _plant_ticket(_ACTIVE.redis, body, org, session_email)
    app = _gateway_app(org, session_email)
    return await _gw(app, "/agent-access/authorize/approve", body)


async def _code(promoted, **over) -> str:
    r = await _approve(promoted, **over)
    assert r.status_code == 200, r.text
    return _query(r.json()["redirect_to"])["code"]


def _exchange(code: str, **over) -> dict:
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": REDIRECT,
        "code_verifier": VERIFIER,
        "client_id": CLIENT,
        "resource": RESOURCE,
    }
    form.update(over)
    return {k: v for k, v in form.items() if v is not None}


async def _token(form: dict) -> httpx.Response:
    async with _edge_client() as edge:
        return await edge.post("/oauth/token", data=form)


async def _connection_of(access_token: str) -> str | None:
    found = await agent_tokens.lookup_token(access_token)
    return found.connection_id if found else None


def _connection_id_of_code(promoted, code: str) -> str:
    return str(_admin_one(
        promoted, "SELECT connection_id FROM agent_token WHERE token_hash = :h",
        h=agent_tokens.hash_token(code))[0])


_INVALID_GRANT = {"error": "invalid_grant", "error_description": "the grant is not valid"}


@_DB_GATE
class TestTheConsentHalf:
    """``/agent-access`` — validate, approve, and the R11 rule."""

    async def test_check_returns_what_the_consent_screen_needs(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            r = await _gw(_gateway_app(promoted.org_a),
                          "/agent-access/authorize/check", _authorize())
        assert r.status_code == 200, r.text
        view = r.json()
        assert view["client"] == {
            "client_id": CLIENT, "host": "client.example", "name": "Test Agent",
            "origin": "https://client.example"}
        assert view["redirect_display"] == "http://127.0.0.1:33418"
        assert view["redirect_app"] is False
        assert len(view["consent_ticket"]) == 43
        assert "redirect_host" not in view
        assert view["scopes"] == ["projects:read", "offline_access"]
        assert view["resource"] == RESOURCE
        assert view["issuer"] == ISSUER
        deny = _query(view["deny_redirect_to"])
        assert deny == {"error": "access_denied", "state": "st-123", "iss": ISSUER}

    @pytest.mark.parametrize("over", [
        {"code_challenge": None, "code_challenge_method": None},
        {"code_challenge_method": None},
        {"code_challenge_method": "plain"},
        {"code_challenge": VERIFIER, "code_challenge_method": "plain"},
        {"code_challenge": "short"},
    ], ids=["no-pkce", "no-method", "plain", "plain-verifier", "bad-challenge"])
    async def test_an_authorize_request_without_s256_is_refused(self, promoted, web, over):
        async with tenant_engine_scope(promoted.app_dsn):
            before = _connection_count(promoted)
            check = await _gw(_gateway_app(promoted.org_a),
                              "/agent-access/authorize/check", _authorize(**over))
            approve = await _approve(promoted, **over)
        for r in (check, approve):
            assert r.status_code == 400, r.text
            detail = r.json()["detail"]
            assert detail["error"] == "invalid_request"
            assert _query(detail["redirect_to"])["error"] == "invalid_request"
            assert _query(detail["redirect_to"])["iss"] == ISSUER
        assert _connection_count(promoted) == before, "a refused request made a connection"

    @pytest.mark.parametrize("uri", [
        REDIRECT + "/", REDIRECT + "?x=1", "http://127.0.0.1:33419/callback",
        "HTTP://127.0.0.1:33418/callback",
    ])
    async def test_the_redirect_uri_must_match_exactly(self, promoted, web, uri):
        async with tenant_engine_scope(promoted.app_dsn):
            r = await _approve(promoted, redirect_uri=uri)
        assert r.status_code == 400
        detail = r.json()["detail"]
        assert detail["error"] == "invalid_request"
        assert detail["redirect_to"] is None, "an unverified redirect was offered"

    @pytest.mark.parametrize("resource", [None, "https://other.example/mcp", RESOURCE + "/"])
    async def test_a_wrong_resource_is_refused(self, promoted, web, resource):
        async with tenant_engine_scope(promoted.app_dsn):
            r = await _approve(promoted, resource=resource)
        assert r.status_code == 400
        assert r.json()["detail"]["error"] == "invalid_target"

    async def test_an_unknown_scope_alone_is_refused(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            r = await _approve(promoted, scope="email admin:*")
        assert r.status_code == 400
        assert r.json()["detail"]["error"] == "invalid_scope"

    async def test_approve_redirects_with_code_state_and_iss(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            r = await _approve(promoted)
        assert r.status_code == 200, r.text
        assert r.headers["cache-control"] == "no-store"
        redirect = r.json()["redirect_to"]
        assert redirect.startswith(REDIRECT + "?")
        params = _query(redirect)
        assert set(params) == {"code", "state", "iss"}
        assert params["state"] == "st-123"
        assert params["iss"] == ISSUER
        row = _connection(promoted, _connection_id_of_code(promoted, params["code"]))
        assert row.org == promoted.org_a
        assert row.member_email == MEMBER
        assert row.scopes == ["projects:read", "offline_access"]
        assert row.include_personal is False
        assert row.client_origin == "https://client.example"

    async def test_the_member_can_narrow_but_never_widen(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            narrow = await _approve(promoted, scopes=["projects:read"])
            widen = await _approve(promoted, scope="projects:read",
                                   scopes=["projects:read", "projects:write"])
        assert narrow.status_code == 200, narrow.text
        code = _query(narrow.json()["redirect_to"])["code"]
        assert _connection(promoted, _connection_id_of_code(promoted, code)).scopes == [
            "projects:read"]
        assert widen.status_code == 400
        assert widen.json()["detail"]["error"] == "invalid_scope"

    async def test_pins_and_the_personal_opt_in_are_stored(self, promoted, web):
        pin = str(uuid.uuid4())
        async with tenant_engine_scope(promoted.app_dsn):
            r = await _approve(promoted, pinned_projects=[pin], include_personal=True)
        code = _query(r.json()["redirect_to"])["code"]
        row = _connection(promoted, _connection_id_of_code(promoted, code))
        assert row.pins == [pin]
        assert row.include_personal is True

    @pytest.mark.parametrize("smuggled", [
        {"organization_id": "ORG_B"},
        {"member_email": "victim@agentoauth.test"},
        {"org": "ORG_B"},
        {"tenant_id": "ORG_B"},
        {"email": "victim@agentoauth.test"},
    ])
    async def test_the_body_cannot_name_another_org_or_member(self, promoted, web, smuggled):
        """R11: the member is the session's and the org is the bound tenant."""
        body = {k: (promoted.org_b if v == "ORG_B" else v) for k, v in smuggled.items()}
        async with tenant_engine_scope(promoted.app_dsn):
            before = _connection_count(promoted)
            r = await _approve(promoted, **body)
        assert r.status_code == 422, r.text
        assert _connection_count(promoted) == before, "a smuggled body made a connection"

    async def test_the_connection_belongs_to_the_session_not_the_caller(self, promoted, web):
        """A member of org B gets a connection in org B, for themself only."""
        async with tenant_engine_scope(promoted.app_dsn):
            r = await _approve(promoted, promoted.org_b, session_email="b@agentoauth.test")
        code = _query(r.json()["redirect_to"])["code"]
        row = _connection(promoted, _connection_id_of_code(promoted, code))
        assert (row.org, row.member_email) == (promoted.org_b, "b@agentoauth.test")

    @pytest.mark.parametrize("email", ["system:internal", None])
    async def test_a_caller_who_is_not_a_member_is_refused(self, promoted, web, email):
        async with tenant_engine_scope(promoted.app_dsn):
            app = _gateway_app(promoted.org_a, email)
            if email is None:
                # An anonymous caller is stopped by the default-deny guard.
                r = await _gw(app, "/agent-access/authorize/approve", _authorize())
                assert r.status_code == 401
                return
            r = await _gw(app, "/agent-access/authorize/approve", _authorize())
        assert r.status_code == 403

    async def test_no_bound_tenant_is_refused(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            before = _connection_count(promoted)
            r = await _gw(_gateway_app(None), "/agent-access/authorize/approve", _authorize())
        assert r.status_code == 403
        assert _connection_count(promoted) == before

    async def test_the_document_is_cached(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            await _gw(_gateway_app(promoted.org_a), "/agent-access/authorize/check",
                      _authorize(client_id=OTHER_CLIENT))
            await _gw(_gateway_app(promoted.org_a), "/agent-access/authorize/check",
                      _authorize(client_id=OTHER_CLIENT))
        assert web.sent.count(OTHER_CLIENT) <= 1, "the cache did not hold"
        via, live = _admin_one(
            promoted, "SELECT registered_via, expires_at > now() FROM agent_client "
                      "WHERE client_id = :c", c=OTHER_CLIENT)
        assert (via, live) == ("cimd", True)

    async def test_a_private_client_host_is_refused_through_the_route(self, promoted, web):
        client = "https://intranet.example/m.json"
        web.private.add("intranet.example")
        web.docs[client] = (200, json.dumps(_document(client)).encode())
        async with tenant_engine_scope(promoted.app_dsn):
            r = await _approve(promoted, client_id=client)
        assert r.status_code == 400
        detail = r.json()["detail"]
        assert detail["error"] == "invalid_client"
        assert detail["redirect_to"] is None
        assert client not in web.sent


@_DB_GATE
class TestTheTokenEndpoint:
    """``POST /oauth/token`` with the code and the refresh grant."""

    async def test_a_code_exchange_issues_tokens(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted)
            r = await _token(_exchange(code))
            assert r.status_code == 200, r.text
            body = r.json()
            assert await _connection_of(body["access_token"]) == _connection_id_of_code(
                promoted, code)
        assert r.headers["cache-control"] == "no-store"
        assert r.headers["pragma"] == "no-cache"
        assert body["token_type"] == "Bearer"
        assert body["expires_in"] == 3600
        assert body["scope"] == "projects:read offline_access"
        assert body["refresh_token"]

    async def test_no_offline_access_means_no_refresh_token(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted, scope="projects:read")
            r = await _token(_exchange(code))
        assert r.status_code == 200, r.text
        assert "refresh_token" not in r.json()

    @pytest.mark.parametrize("over", [
        {"code_verifier": "w1-" + "b" * 50},
        {"resource": "https://other.example/mcp"},
        {"redirect_uri": REDIRECT + "/"},
        {"client_id": OTHER_CLIENT},
    ], ids=["wrong-verifier", "wrong-resource", "wrong-redirect", "wrong-client"])
    async def test_a_mismatch_is_invalid_grant_and_spends_nothing(
        self, promoted, web, over
    ):
        """Fix round 1, A5: the checks are part of the spend. A thief with the
        code but not the verifier cannot burn it, and the real client wins."""
        async with tenant_engine_scope(promoted.app_dsn):
            # Make OTHER_CLIENT a known client, so the refusal is about the
            # grant and not about an unknown client.
            await _gw(_gateway_app(promoted.org_a), "/agent-access/authorize/check",
                      _authorize(client_id=OTHER_CLIENT))
            code = await _code(promoted)
            bad = await _token(_exchange(code, **over))
            again = await _token(_exchange(code, **over))
            good = await _token(_exchange(code))
        assert bad.status_code == 400
        assert bad.json() == _INVALID_GRANT
        assert again.json() == _INVALID_GRANT
        assert good.status_code == 200, "a wrong presentation spent the code"
        assert not _connection(promoted, _connection_id_of_code(promoted, code)).revoked

    @pytest.mark.parametrize("over", [
        {"code_verifier": "w1-" + "b" * 50},
        {"redirect_uri": REDIRECT + "/"},
        {"client_id": OTHER_CLIENT},
    ], ids=["wrong-verifier", "wrong-redirect", "wrong-client"])
    async def test_a_replay_without_the_proof_revokes_nothing(self, promoted, web, over):
        async with tenant_engine_scope(promoted.app_dsn):
            await _gw(_gateway_app(promoted.org_a), "/agent-access/authorize/check",
                      _authorize(client_id=OTHER_CLIENT))
            code = await _code(promoted)
            first = await _token(_exchange(code))
            assert first.status_code == 200, first.text
            replay = await _token(_exchange(code, **over))
            access_after = await agent_tokens.lookup_token(first.json()["access_token"])
        assert replay.json() == _INVALID_GRANT
        assert access_after is not None, "a replay without the verifier ended the connection"

    async def test_a_code_used_twice_is_refused_and_revokes_its_tokens(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted)
            first = await _token(_exchange(code))
            assert first.status_code == 200, first.text
            second = await _token(_exchange(code))
            access_after = await agent_tokens.lookup_token(first.json()["access_token"])
            refresh_after = await agent_tokens.lookup_token(
                first.json()["refresh_token"], kind="refresh")
        assert second.status_code == 400
        assert second.json() == _INVALID_GRANT
        assert access_after is None, "a replayed code left its access token live"
        assert refresh_after is None, "a replayed code left its refresh token live"
        assert _connection(promoted, _connection_id_of_code(promoted, code)).revoked

    async def test_a_code_in_the_query_string_is_refused_and_not_spent(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted)
            async with _edge_client() as edge:
                r = await edge.post(f"/oauth/token?code={code}", data=_exchange(code))
            after = await _token(_exchange(code))
        assert r.status_code == 400
        assert r.json()["error"] == "invalid_request"
        assert after.status_code == 200, "the refused request spent the code"

    async def test_an_unknown_client_is_invalid_client(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted)
            r = await _token(_exchange(code, client_id="https://never.example/m.json"))
            after = await _token(_exchange(code))
        assert r.status_code == 401
        assert r.json()["error"] == "invalid_client"
        assert after.status_code == 200, "an unknown client spent the code"

    async def test_an_unknown_code_is_invalid_grant(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            await _code(promoted)  # makes CLIENT known
            r = await _token(_exchange(agent_tokens.new_token()))
        assert r.json() == _INVALID_GRANT

    async def test_issue_tokens_runs_once_per_spent_code(self, promoted, web, monkeypatch):
        calls: list[str] = []
        real = agent_tokens.issue_tokens

        async def _counting(grant, **kw):
            calls.append(grant.connection_id)
            return await real(grant, **kw)

        monkeypatch.setattr(agent_tokens, "issue_tokens", _counting)
        async with tenant_engine_scope(promoted.app_dsn):
            good = await _code(promoted)
            await _token(_exchange(good))
            await _token(_exchange(good))  # a replay
            bad = await _code(promoted)
            await _token(_exchange(bad, code_verifier="w1-" + "c" * 50))
        assert len(calls) == 1

    async def test_a_refresh_rotates_and_may_omit_resource(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted)
            issued = (await _token(_exchange(code))).json()
            r = await _token({"grant_type": "refresh_token", "client_id": CLIENT,
                              "refresh_token": issued["refresh_token"]})
            assert r.status_code == 200, r.text
            rotated = r.json()
            again = await _token({"grant_type": "refresh_token", "client_id": CLIENT,
                                  "refresh_token": rotated["refresh_token"],
                                  "resource": RESOURCE})
        assert rotated["refresh_token"] != issued["refresh_token"]
        assert again.status_code == 200, again.text

    async def test_a_reused_refresh_token_is_invalid_grant(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted)
            issued = (await _token(_exchange(code))).json()
            form = {"grant_type": "refresh_token", "client_id": CLIENT,
                    "refresh_token": issued["refresh_token"]}
            assert (await _token(form)).status_code == 200
            reused = await _token(form)
        assert reused.json() == _INVALID_GRANT
        assert _connection(promoted, _connection_id_of_code(promoted, code)).revoked

    async def test_a_refresh_for_a_wider_scope_spends_nothing(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted)
            issued = (await _token(_exchange(code))).json()
            wide = await _token({"grant_type": "refresh_token", "client_id": CLIENT,
                                 "refresh_token": issued["refresh_token"],
                                 "scope": "projects:write"})
            after = await _token({"grant_type": "refresh_token", "client_id": CLIENT,
                                  "refresh_token": issued["refresh_token"]})
        assert wide.status_code == 400
        assert wide.json()["error"] == "invalid_scope"
        assert after.status_code == 200, "a refused refresh spent the token"


@_DB_GATE
class TestTheRevocationEndpoint:
    async def test_an_unknown_token_is_200(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn), _edge_client() as edge:
            r = await edge.post("/oauth/revoke", data={
                "token": agent_tokens.new_token(), "client_id": CLIENT})
        assert r.status_code == 200

    async def test_a_revoke_by_its_client_ends_the_connection(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted)
            issued = (await _token(_exchange(code))).json()
            async with _edge_client() as edge:
                r = await edge.post("/oauth/revoke", data={
                    "token": issued["refresh_token"], "client_id": CLIENT,
                    "token_type_hint": "refresh_token"})
            access = await agent_tokens.lookup_token(issued["access_token"])
        assert r.status_code == 200
        assert access is None
        assert _connection(promoted, _connection_id_of_code(promoted, code)).revoked

    async def test_another_client_cannot_revoke(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted)
            issued = (await _token(_exchange(code))).json()
            async with _edge_client() as edge:
                r = await edge.post("/oauth/revoke", data={
                    "token": issued["access_token"], "client_id": OTHER_CLIENT})
            access = await agent_tokens.lookup_token(issued["access_token"])
        assert r.status_code == 200
        assert access is not None, "another client revoked the connection"


def _refresh_form(refresh_token: str) -> dict:
    return {"grant_type": "refresh_token", "client_id": CLIENT,
            "refresh_token": refresh_token}


@_DB_GATE
class TestTheOrgAllowlistOnARealDatabase:
    """EA-10p doors 1 and 2 (spec §10.6), as the non-privileged role."""

    async def test_a_listed_organization_approves(self, promoted, web, monkeypatch):
        _orgs(monkeypatch, promoted.org_a)
        async with tenant_engine_scope(promoted.app_dsn):
            check = await _gw(_gateway_app(promoted.org_a),
                              "/agent-access/authorize/check", _authorize())
            approve = await _approve(promoted)
        assert check.status_code == 200, check.text
        assert approve.status_code == 200, approve.text

    async def test_an_organization_off_the_list_makes_no_connection(
            self, promoted, web, monkeypatch):
        _orgs(monkeypatch, promoted.org_b)
        async with tenant_engine_scope(promoted.app_dsn):
            before = _connection_count(promoted)
            check = await _gw(_gateway_app(promoted.org_a),
                              "/agent-access/authorize/check", _authorize())
            approve = await _approve(promoted)
        for r in (check, approve):
            assert r.status_code == 403, r.text
            assert r.json() == {"detail": _ORG_NOT_ENABLED}
        assert _connection_count(promoted) == before, "a refused org made a connection"

    async def test_a_star_approves_any_organization(self, promoted, web, monkeypatch):
        _orgs(monkeypatch, "*")
        async with tenant_engine_scope(promoted.app_dsn):
            a = await _approve(promoted)
            b = await _approve(promoted, promoted.org_b, session_email="b@agentoauth.test")
        assert (a.status_code, b.status_code) == (200, 200)

    async def test_a_code_of_an_organization_that_left_is_invalid_grant(
            self, promoted, web, monkeypatch):
        _orgs(monkeypatch, promoted.org_a)
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted)
            _orgs(monkeypatch, promoted.org_b)
            r = await _token(_exchange(code))
        assert r.status_code == 400
        assert r.json() == _INVALID_GRANT
        tokens = _admin_one(
            promoted, "SELECT count(*) FROM agent_token WHERE connection_id = CAST(:c AS uuid)"
                      " AND kind <> 'code'", c=_connection_id_of_code(promoted, code))[0]
        assert tokens == 0, "a refused organization got a token"

    async def test_a_refresh_after_the_organization_left_is_invalid_grant(
            self, promoted, web, monkeypatch):
        """The refusal spends nothing: when the organization comes back on
        the list, the same refresh token works."""
        _orgs(monkeypatch, promoted.org_a)
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted)
            issued = (await _token(_exchange(code))).json()
            for listed in ("", promoted.org_b):
                _orgs(monkeypatch, listed)
                refused = await _token(_refresh_form(issued["refresh_token"]))
                assert refused.status_code == 400, listed
                assert refused.json() == _INVALID_GRANT
            _orgs(monkeypatch, promoted.org_a)
            back = await _token(_refresh_form(issued["refresh_token"]))
        assert back.status_code == 200, back.text
        assert not _connection(promoted, _connection_id_of_code(promoted, code)).revoked

    async def _rotated_then_off_the_list(self, promoted, monkeypatch):
        """r1 rotated to r2 while org A is listed. Then org A leaves the list,
        and r1 comes again. Returns ``(code, r2, the replay's result)``."""
        _orgs(monkeypatch, promoted.org_a)
        code = await _code(promoted)
        r1 = (await _token(_exchange(code))).json()["refresh_token"]
        rotated = await _token(_refresh_form(r1))
        assert rotated.status_code == 200, rotated.text
        _orgs(monkeypatch, promoted.org_b)
        replay = await agent_tokens.rotate_refresh(r1, client_id=CLIENT)
        return code, rotated.json()["refresh_token"], replay

    async def test_a_replay_off_the_list_is_reused_and_revokes(
            self, promoted, web, monkeypatch):
        """Fix round 1. The reuse check comes before the list check, so a
        replay of a spent refresh token is a reuse, list or no list."""
        async with tenant_engine_scope(promoted.app_dsn):
            code, _, replay = await self._rotated_then_off_the_list(promoted, monkeypatch)
        assert isinstance(replay, agent_tokens.Refused)
        assert replay.reason == agent_tokens.REUSED
        assert _connection(promoted, _connection_id_of_code(promoted, code)).revoked

    async def test_the_thiefs_chain_is_dead_when_the_org_comes_back(
            self, promoted, web, monkeypatch):
        """Fix round 1. After the replay off the list, r2 must not work when
        the organization comes back on the list."""
        async with tenant_engine_scope(promoted.app_dsn):
            _, r2, _ = await self._rotated_then_off_the_list(promoted, monkeypatch)
            _orgs(monkeypatch, promoted.org_a)
            after = await agent_tokens.rotate_refresh(r2, client_id=CLIENT)
        assert isinstance(after, agent_tokens.Refused), "the rotated chain survived"
        assert after.reason == agent_tokens.CONNECTION_DEAD

    async def test_another_client_off_the_list_revokes_nothing(
            self, promoted, web, monkeypatch):
        """A spent refresh token that ANOTHER client presents is not a reuse,
        on the off-list path too."""
        _orgs(monkeypatch, promoted.org_a)
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted)
            r1 = (await _token(_exchange(code))).json()["refresh_token"]
            assert (await _token(_refresh_form(r1))).status_code == 200
            _orgs(monkeypatch, "")
            other = await agent_tokens.rotate_refresh(r1, client_id=OTHER_CLIENT)
        assert isinstance(other, agent_tokens.Refused)
        assert other.reason == agent_tokens.ORG_NOT_ALLOWED
        assert not _connection(promoted, _connection_id_of_code(promoted, code)).revoked

    async def test_a_star_refreshes_any_organization(self, promoted, web, monkeypatch):
        _orgs(monkeypatch, promoted.org_b)
        async with tenant_engine_scope(promoted.app_dsn):
            approved = await _approve(promoted, promoted.org_b,
                                      session_email="b@agentoauth.test")
            assert approved.status_code == 200, approved.text
            code = _query(approved.json()["redirect_to"])["code"]
            issued = await _token(_exchange(code))
            assert issued.status_code == 200, issued.text
            _orgs(monkeypatch, "*")
            r = await _token(_refresh_form(issued.json()["refresh_token"]))
        assert r.status_code == 200, r.text

    async def test_revoke_still_works_for_an_organization_off_the_list(
            self, promoted, web, monkeypatch):
        """A revoke only removes access, so the list does not stop it."""
        _orgs(monkeypatch, promoted.org_a)
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted)
            issued = (await _token(_exchange(code))).json()
            _orgs(monkeypatch, "")
            async with _edge_client() as edge:
                r = await edge.post("/oauth/revoke", data={
                    "token": issued["refresh_token"], "client_id": CLIENT})
        assert r.status_code == 200
        assert _connection(promoted, _connection_id_of_code(promoted, code)).revoked


@_DB_GATE
class TestClaudeCodeEndToEnd:
    """EA-2c: the Claude Code client, on a random loopback port, end to end.

    Its document lists ``http://localhost/callback`` with no port. The check
    and the approval accept port 53122. The code keeps that exact URI, so the
    token request must name the same port (spec §10.4).
    """

    async def test_check_approve_and_token(self, promoted, web):
        async with tenant_engine_scope(promoted.app_dsn):
            check = await _gw(_gateway_app(promoted.org_a),
                              "/agent-access/authorize/check", _authorize(**_CLAUDE_REQUEST))
            approve = await _approve(promoted, **_CLAUDE_REQUEST)
            assert approve.status_code == 200, approve.text
            redirect = approve.json()["redirect_to"]
            code = _query(redirect)["code"]
            stored = _admin_one(
                promoted, "SELECT redirect_uri FROM agent_token WHERE token_hash = :h",
                h=agent_tokens.hash_token(code))[0]
            token = await _token(_exchange(code, **_CLAUDE_REQUEST))
            assert token.status_code == 200, token.text
            access = token.json()["access_token"]
            assert await _connection_of(access) == _connection_id_of_code(promoted, code)
        assert check.status_code == 200, check.text
        assert check.json()["client"]["name"] == "Claude Code"
        assert check.json()["redirect_uri"] == CLAUDE_REDIRECT
        assert redirect.startswith(CLAUDE_REDIRECT + "?")
        assert stored == CLAUDE_REDIRECT, "the code must keep the port it was sent to"
        row = _connection(promoted, _connection_id_of_code(promoted, code))
        assert row.client_origin == "https://claude.ai"
        assert not row.revoked

    @pytest.mark.parametrize("uri", [
        "http://localhost:53123/callback",
        "http://localhost/callback",
        "http://127.0.0.1:53122/callback",
    ], ids=["other-port", "no-port", "other-host"])
    async def test_a_token_request_on_another_uri_spends_nothing(self, promoted, web, uri):
        """The token step keeps its exact bind. A port that differs from the
        authorize step is ``invalid_grant``, and the real client still wins."""
        async with tenant_engine_scope(promoted.app_dsn):
            code = await _code(promoted, **_CLAUDE_REQUEST)
            bad = await _token(_exchange(code, client_id=CLAUDE_CODE, redirect_uri=uri))
            good = await _token(_exchange(code, **_CLAUDE_REQUEST))
        assert bad.status_code == 400
        assert bad.json() == _INVALID_GRANT
        assert good.status_code == 200, "a wrong port spent the code"
        assert not _connection(promoted, _connection_id_of_code(promoted, code)).revoked


# ═══════════════════════════════════════════════════════════════════════════
# EA-4a (spec §10.5): the redirect forms, the display and the consent ticket.
# DB-free: the store is replaced, and Redis is the fake under the real wrapper.
# ═══════════════════════════════════════════════════════════════════════════


class TestTheRedirectForms:
    """``is_allowed_redirect_uri`` is an ALLOW list of the RFC 8252 forms."""

    @pytest.mark.parametrize("uri", [
        "https://claude.ai/api/mcp/auth_callback",
        "https://client.example:8443/cb?a=1",
        "http://localhost/callback", "http://127.0.0.1:5555/cb", "http://[::1]:9/cb",
        "com.example.app:/oauth/callback",
        "com.example.app:/cb?a=1",
        "io.github.my-tool.cli:/callback",
    ])
    def test_the_three_forms_pass(self, uri):
        assert agent_oauth.is_allowed_redirect_uri(uri)

    @pytest.mark.parametrize("uri", [
        # A private-use scheme with no dot.
        "cursor://anysphere.cursor-retrieval/oauth/callback",
        "myapp:/callback", "x-evil://claude.ai/cb",
        # A dotted scheme with an authority, or with no slash, or an empty path.
        "com.example.app://claude.ai/cb", "com.example.app:callback",
        "com.example.app:/", "com.example.app:",
        # A malformed dotted scheme.
        "Com.Example.App:/cb", ".com.example:/cb", "com..example:/cb",
        "com.example.:/cb", "1com.example:/cb",
        # The schemes the old deny list named, and others it did not.
        "javascript:alert(1)", "data:text/html,x", "vbscript:x", "file:///etc/passwd",
        "ftp://files.example/cb", "wss://x.example/cb", "blob:https://x.example/1",
        "gopher://x.example/cb", "ms-settings:/cb",
        # http that is not loopback, and an upper-case scheme.
        "http://evil.example/cb", "HTTPS://claude.ai/cb", "HTTP://localhost/cb",
        # A fragment, and a dotted scheme with a fragment.
        "https://client.example/cb#frag", "com.example.app:/cb#f",
    ])
    def test_every_other_form_is_refused(self, uri):
        assert not agent_oauth.is_allowed_redirect_uri(uri)

    def test_a_private_use_document_redirect_passes_the_route(self, web):
        """A client document that lists only a dotted-scheme URI is accepted."""
        doc = _document(redirect_uris=["com.example.app:/oauth/callback"])
        metadata = agent_access._validated_metadata(CLIENT, doc)
        assert metadata["redirect_uris"] == ["com.example.app:/oauth/callback"]

    def test_a_document_with_only_refused_forms_is_refused(self):
        doc = _document(redirect_uris=["cursor://anysphere/cb", "myapp:/cb"])
        with pytest.raises(agent_access.ClientRefused) as caught:
            agent_access._validated_metadata(CLIENT, doc)
        assert caught.value.reason == "no redirect URI is allowed"


class TestTheRedirectDisplay:
    """``redirect_display`` is what the screen shows (spec §10.5)."""

    @pytest.mark.parametrize(("uri", "shown", "is_app"), [
        ("http://127.0.0.1:33418/callback", "http://127.0.0.1:33418", False),
        ("http://localhost:53122/callback", "http://localhost:53122", False),
        ("http://[::1]:5555/callback", "http://[::1]:5555", False),
        ("http://localhost/callback", "http://localhost", False),
        ("https://claude.ai/api/mcp/auth_callback", "https://claude.ai", False),
        ("https://claude.ai:8443/cb", "https://claude.ai:8443", False),
        ("https://xn--claude-2of.ai/cb", "https://xn--claude-2of.ai", False),
        ("x-evil://claude.ai/cb", "x-evil://claude.ai", True),
        ("cursor://anysphere.cursor-retrieval/oauth/callback",
         "cursor://anysphere.cursor-retrieval", True),
        ("com.example.app:/oauth/callback", "com.example.app:", True),
    ], ids=["v4-port", "localhost-port", "v6-port", "no-port", "https", "https-port",
            "punycode", "x-evil", "cursor", "private-use"])
    def test_the_display(self, uri, shown, is_app):
        assert agent_oauth.redirect_display(uri) == (shown, is_app)

    def test_a_private_use_authority_never_shows_as_a_web_host(self):
        shown, is_app = agent_oauth.redirect_display("x-evil://claude.ai/cb")
        assert shown != "claude.ai"
        assert shown.startswith("x-evil://")
        assert is_app is True


class TestTheDisplayThroughTheRoute:
    """The port of the screen comes from the REQUEST, not the registration.

    Claude Code registers ``http://localhost/callback`` with no port and
    sends a random port. The screen shows that port.
    """

    @pytest.fixture(autouse=True)
    def _no_db(self, monkeypatch):
        async def _no_client(client_id):
            return None

        async def _cached(client_id, metadata):
            return True

        monkeypatch.setattr(agent_tokens, "get_client", _no_client)
        monkeypatch.setattr(agent_tokens, "cache_cimd_client", _cached)

    async def test_the_claude_code_check_shows_the_requested_port(self, web):
        r = await _gw(_gateway_app(str(uuid.uuid4())), "/agent-access/authorize/check",
                      _authorize(**_CLAUDE_REQUEST))
        assert r.status_code == 200, r.text
        view = r.json()
        assert view["redirect_display"] == "http://localhost:53122"
        assert view["redirect_app"] is False


_TICKET_REFUSED = "The consent ticket is missing or not valid."
_OTHER_CHALLENGE = agent_oauth.s256("w2-" + "c" * 50)


class TestTheConsentTicket:
    """Rule 10 of ``agent_access``: ``check`` gives a one-time ticket, and
    ``approve`` spends it with one ``GETDEL`` before any other check.

    The store is replaced, so this class needs no database. Redis is the fake
    under the REAL ``TenantRedis`` wrapper, so the keys carry the tenant.
    """

    @pytest.fixture(autouse=True)
    def store(self, monkeypatch) -> list[tuple[str, tuple, dict]]:
        calls: list[tuple[str, tuple, dict]] = []

        async def _no_client(client_id):
            return None

        async def _cached(client_id, metadata):
            return True

        async def _create(*a, **k):
            calls.append(("create_connection", a, k))
            return str(uuid.uuid4())

        async def _mint(*a, **k):
            calls.append(("mint_code", a, k))
            return "code-" + uuid.uuid4().hex

        monkeypatch.setattr(agent_tokens, "get_client", _no_client)
        monkeypatch.setattr(agent_tokens, "cache_cimd_client", _cached)
        monkeypatch.setattr(agent_tokens, "create_connection", _create)
        monkeypatch.setattr(agent_tokens, "mint_code", _mint)
        return calls

    @staticmethod
    async def _check(org: str, email: str = MEMBER, **over) -> httpx.Response:
        return await _gw(_gateway_app(org, email), "/agent-access/authorize/check",
                         _authorize(**over))

    @staticmethod
    async def _approve(org: str, ticket: str | None, email: str = MEMBER,
                       **over) -> httpx.Response:
        body = _authorize(**over)
        if ticket is not None:
            body["consent_ticket"] = ticket
        return await _gw(_gateway_app(org, email), "/agent-access/authorize/approve", body)

    async def _ticket(self, org: str, email: str = MEMBER, **over) -> str:
        r = await self._check(org, email, **over)
        assert r.status_code == 200, r.text
        return r.json()["consent_ticket"]

    @staticmethod
    def _assert_refused(r: httpx.Response) -> None:
        assert r.status_code == 400, r.text
        assert r.json()["detail"] == {
            "error": "invalid_request", "error_description": _TICKET_REFUSED,
            "redirect_to": None}

    async def test_check_gives_a_ticket_and_keeps_only_its_hash(self, web, redis):
        org = str(uuid.uuid4())
        ticket = await self._ticket(org)
        assert len(ticket) == 43  # 32 bytes in base64url
        ((name, (value, expires)),) = redis.store.items()
        digest = hashlib.sha256(ticket.encode()).hexdigest()
        assert name == f"cc:{org}:agent-consent:{digest}"
        assert ticket not in name
        assert ticket not in value
        assert expires - redis.now == 300
        assert json.loads(value) == [
            MEMBER, org, CLIENT, REDIRECT, CHALLENGE, "st-123", RESOURCE,
            "projects:read offline_access"]

    async def test_each_check_gives_a_new_ticket(self, web):
        org = str(uuid.uuid4())
        assert await self._ticket(org) != await self._ticket(org)

    async def test_approve_with_the_ticket_works_once(self, web, store):
        org = str(uuid.uuid4())
        ticket = await self._ticket(org)
        first = await self._approve(org, ticket)
        assert first.status_code == 200, first.text
        assert "code" in _query(first.json()["redirect_to"])
        again = await self._approve(org, ticket)
        self._assert_refused(again)
        assert [c[0] for c in store] == ["create_connection", "mint_code"]

    @pytest.mark.parametrize("ticket", [None, "", "x" * 43, "é" * 10],
                             ids=["absent", "empty", "unknown", "non-ascii"])
    async def test_approve_with_no_valid_ticket_is_400_and_writes_nothing(
        self, web, store, ticket
    ):
        org = str(uuid.uuid4())
        await self._ticket(org)
        r = await self._approve(org, ticket)
        self._assert_refused(r)
        assert store == []

    async def test_a_tampered_ticket_is_400(self, web, store):
        org = str(uuid.uuid4())
        ticket = await self._ticket(org)
        last = "A" if ticket[-1] != "A" else "B"
        self._assert_refused(await self._approve(org, ticket[:-1] + last))
        self._assert_refused(await self._approve(org, ticket + "x"))
        assert store == []

    async def test_an_expired_ticket_is_400(self, web, redis, store):
        org = str(uuid.uuid4())
        ticket = await self._ticket(org)
        redis.now += 301
        self._assert_refused(await self._approve(org, ticket))
        assert store == []

    async def test_a_ticket_one_second_before_expiry_still_works(self, web, redis):
        org = str(uuid.uuid4())
        ticket = await self._ticket(org)
        redis.now += 299
        assert (await self._approve(org, ticket)).status_code == 200

    @pytest.mark.parametrize("over", [
        {"client_id": OTHER_CLIENT},
        {"redirect_uri": "http://127.0.0.1:33419/callback"},
        {"code_challenge": _OTHER_CHALLENGE},
        {"state": "st-other"},
        {"state": None},
        {"resource": RESOURCE + "/other"},
        {"scope": "projects:read"},
        {"scope": None},
    ], ids=["client_id", "redirect_uri", "code_challenge", "state", "no-state",
            "resource", "scope", "no-scope"])
    async def test_each_request_field_is_bound(self, web, store, over):
        """A ticket for one request never approves another. The refusal is
        the ticket's, before the client fetch, and it spends the ticket."""
        org = str(uuid.uuid4())
        ticket = await self._ticket(org)
        sent_before = list(web.sent)
        self._assert_refused(await self._approve(org, ticket, **over))
        assert web.sent == sent_before, "a refused ticket still fetched the client"
        # The mismatch spent it: the right request cannot use it now.
        self._assert_refused(await self._approve(org, ticket))
        assert store == []

    async def test_the_member_is_bound(self, web, store):
        org = str(uuid.uuid4())
        ticket = await self._ticket(org)
        self._assert_refused(await self._approve(org, ticket, email="b@agentoauth.test"))
        assert store == []

    async def test_the_organization_is_bound_by_the_key(self, web, store):
        """The key carries the tenant, so another org's session finds nothing."""
        org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
        ticket = await self._ticket(org_a)
        self._assert_refused(await self._approve(org_b, ticket))
        assert store == []

    async def test_the_organization_is_bound_by_the_value(self, web, redis, store):
        """The second lock: a value that names another org is refused, even
        under the key of this org."""
        org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
        ticket = _plant_ticket(redis, _authorize(), org_a)
        ((name, entry),) = redis.store.items()
        redis.store.clear()
        redis.store[name.replace(f"cc:{org_a}:", f"cc:{org_b}:")] = entry
        self._assert_refused(await self._approve(org_b, ticket))
        assert store == []

    async def test_the_ticket_comes_before_every_other_check(self, web, store):
        """No ticket and a bad request: the answer is the ticket's 400, and the
        client document is never fetched."""
        org = str(uuid.uuid4())
        r = await self._approve(org, None, code_challenge_method="plain",
                                client_id="https://never.example/m.json")
        self._assert_refused(r)
        assert web.sent == []

    @pytest.mark.parametrize("error", [
        RedisConnectionError("down"),
        RedisTimeoutError("slow"),
        ConnectionRefusedError("refused"),
        TimeoutError(),
    ], ids=["redis-connection", "redis-timeout", "refused", "timeout"])
    async def test_a_redis_outage_is_503_never_400(self, web, redis, store, error):
        org = str(uuid.uuid4())
        ticket = await self._ticket(org)
        redis.fail = error
        approve = await self._approve(org, ticket)
        check = await self._check(org)
        for r in (approve, check):
            assert r.status_code == 503, r.text
            assert r.headers["retry-after"] == "2"
            assert r.headers["cache-control"] == "no-store"
        assert store == []

    async def test_a_hung_redis_is_503(self, web, redis, store, monkeypatch):
        org = str(uuid.uuid4())
        ticket = await self._ticket(org)

        async def _hang(name):
            await asyncio.sleep(5)

        monkeypatch.setattr(agent_access, "_REDIS_TIMEOUT_S", 0.05)
        monkeypatch.setattr(redis, "getdel", _hang)
        r = await self._approve(org, ticket)
        assert r.status_code == 503, r.text
        assert store == []

    async def test_a_refused_check_gives_no_ticket(self, web, redis):
        org = str(uuid.uuid4())
        r = await self._check(org, code_challenge_method="plain")
        assert r.status_code == 400
        assert redis.store == {}

    def test_the_approve_model_takes_the_ticket_and_no_identity(self):
        fields = agent_access.ApproveRequest.model_fields
        assert "consent_ticket" in fields
        assert not set(fields) & _IDENTITY_INPUTS


class TestTheHeadlineIsTheVerifiedHost:
    """EA-4a fix round 1 (P2): the screen's headline is the verified host.

    The ``client_name`` of the document is only a claim. The view carries it
    as ``name``, or ``None`` when it shows nothing, and the screen shows it
    second. A name of invisible characters is no name.
    """

    @pytest.fixture(autouse=True)
    def _no_db(self, monkeypatch):
        async def _no_client(client_id):
            return None

        async def _cached(client_id, metadata):
            return True

        monkeypatch.setattr(agent_tokens, "get_client", _no_client)
        monkeypatch.setattr(agent_tokens, "cache_cimd_client", _cached)

    async def _client(self, web, name) -> dict:
        doc = _document()
        if name is None:
            doc.pop("client_name")
        else:
            doc["client_name"] = name
        web.docs[CLIENT] = (200, json.dumps(doc).encode())
        r = await _gw(_gateway_app(str(uuid.uuid4())), "/agent-access/authorize/check",
                      _authorize())
        assert r.status_code == 200, r.text
        return r.json()["client"]

    async def test_a_normal_name_is_a_claim_beside_the_verified_host(self, web):
        client = await self._client(web, "Test Agent")
        assert client["host"] == "client.example"
        assert client["origin"] == "https://client.example"
        assert client["name"] == "Test Agent"

    async def test_a_name_that_claims_metorite_never_becomes_the_host(self, web):
        client = await self._client(web, "Metorite")
        assert client["host"] == "client.example"
        assert client["name"] == "Metorite"

    @pytest.mark.parametrize("name", [
        "ㅤ", "ㅤㅤㅤ", "ᅟ", "ᅠﾠ", " ㅤ ",
        "​​", "   ", "́́", "!!!", None, 7,
    ], ids=["hangul-filler", "three-fillers", "choseong-filler", "other-fillers",
            "filler-in-spaces", "zero-width", "spaces", "marks-only", "symbols-only",
            "absent", "not-a-string"])
    async def test_a_name_that_shows_nothing_is_no_name(self, web, name):
        client = await self._client(web, name)
        assert client["name"] is None
        assert client["host"] == "client.example"

    @pytest.mark.parametrize(("raw", "clean"), [
        ("Claude Code", "Claude Code"),
        ("ㅤClaude", "ㅤClaude"),
        ("R2-D2", "R2-D2"),
        ("クロード", "クロード"),
        ("7", "7"),
    ], ids=["plain", "filler-and-letters", "letters-and-digits", "katakana", "digit"])
    def test_a_name_with_a_visible_letter_or_digit_is_kept(self, raw, clean):
        assert agent_access._clean_name(raw) == clean


class TestAnExplicitPortMustBeInRange:
    """EA-4a fix round 1: ``https://claude.ai:0/cb`` passed, because a later
    ``if port`` read the port 0 as no port."""

    @pytest.mark.parametrize("uri", [
        "https://claude.ai:0/cb", "http://localhost:0/callback", "http://127.0.0.1:0/cb",
        "https://claude.ai:65536/cb", "https://claude.ai:99999/cb",
    ])
    def test_a_port_out_of_range_is_refused(self, uri):
        assert not agent_oauth.is_allowed_redirect_uri(uri)

    @pytest.mark.parametrize("uri", [
        "https://claude.ai:1/cb", "https://claude.ai:65535/cb", "http://localhost:53122/callback",
        "https://claude.ai/cb",
    ])
    def test_a_port_in_range_or_no_port_passes(self, uri):
        assert agent_oauth.is_allowed_redirect_uri(uri)

    async def test_port_zero_is_refused_through_the_route_with_no_redirect(self, web, monkeypatch):
        """Fix round 1 moved this case out of the EA-2c list: the allow list
        now refuses port 0 too, so the match is no longer the only refusal."""
        async def _no_client(client_id):
            return None

        async def _cached(client_id, metadata):
            return True

        monkeypatch.setattr(agent_tokens, "get_client", _no_client)
        monkeypatch.setattr(agent_tokens, "cache_cimd_client", _cached)
        r = await _gw(_gateway_app(str(uuid.uuid4())), "/agent-access/authorize/check",
                      _authorize(client_id=CLAUDE_CODE, redirect_uri="http://localhost:0/callback"))
        assert r.status_code == 400, r.text
        assert r.json()["detail"]["error"] == "invalid_request"
        assert r.json()["detail"]["redirect_to"] is None

    def test_the_loopback_match_of_ea_2c_is_unchanged(self):
        assert agent_oauth.redirect_uri_matches("http://localhost:53122/callback", [_LH])
        assert not agent_oauth.redirect_uri_matches("http://localhost:0/callback", [_LH])
        assert agent_oauth.redirect_uri_matches(_LH, [_LH])

    def test_the_display_keeps_a_port_and_never_reads_zero_as_none(self):
        assert agent_oauth.redirect_display("https://claude.ai:443/cb") == (
            "https://claude.ai:443", False)
        assert agent_oauth.redirect_display("https://claude.ai:0/cb") == (
            "https://claude.ai:0", False)
