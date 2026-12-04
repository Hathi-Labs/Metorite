"""R8 — the key in an MCP server URL never reaches a person or a log (task 5154).

INT-SEC-1a. A Zoho generated MCP URL holds its key in the path
(``https://<server>.zohomcp.<dc>/mcp/<key>/message``). Another server can hold
a key in the query, or a user and a password before the host. The registry
keeps the full URL in ``provider_meta.url``, because the run needs it. Each
reader that a person or a log sees shows the mask of
``acb_common.url_mask.mask_server_url``.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (the fixtures of ``test_mcp_registry_r8.py``):

- the sentinel key is not in the body of ``GET /integrations/mcp`` and not in
  ``GET /integrations/connections``, for a Zoho path key, a query key and a
  user-info URL;
- the sentinel is not in the error of ``POST /integrations/mcp/test``;
- the sentinel is not in an httpx INFO line, after the filter, for a real
  httpx request to the stored URL;
- the outbound path still gets the full URL: the MAF tool, the pinned client
  and the mock transport;
- a save that sends back the masked URL keeps the full stored URL, and a save
  of a new URL still replaces it.

Each key is made up. Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_mcp_url_masked_r8.py -v -rs
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

import httpx
import pytest
import structlog

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="agent_framework not installed")

from acb_common.db import bind_tenant, clear_tenant, release_tenant

from tests.unit._maf_mcp_fakes import install_offline, logged_text, native_agent, set_flag

# ``promoted``, ``app_engine``, ``graph_on_promoted`` and
# ``registry_on_promoted`` are fixtures, used by name.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mcp_servers_org_scope import (  # noqa: F401
    graph_on_promoted,
    registry_on_promoted,
    seed_registry,
)

# ⚠️ Without this gate the suite ERRORS where no ladder URL is set.
pytestmark = _DB_GATE

REAL_CLIENT = httpx.AsyncClient

#: Made-up keys. The Zoho one has letters only, so only the Zoho rule finds it.
ZOHO_KEY = "sentinelzohokeyint5154abcdefghij"
QUERY_KEY = "sentinel-query-key-5154-7e1d"
USER_PASS = "sentineluser:sentinelpass5154"
SENTINEL_WORD = "sentinel"
ZOHO_URL = f"https://zoho-crm-data-operations-60065097786.zohomcp.in/mcp/{ZOHO_KEY}/message"
ZOHO_MASKED = "https://zoho-crm-data-operations-60065097786.zohomcp.in/mcp/***/message"
QUERY_URL = f"https://mcp.example.com/mcp?api_key={QUERY_KEY}&region=eu"
QUERY_MASKED = "https://mcp.example.com/mcp?api_key=***&region=eu"
USER_URL = f"https://{USER_PASS}@mcp.example.com/mcp"
USER_MASKED = "https://mcp.example.com/mcp"
ADMIN_A = "admin-a@int5154-r8.test"
_AGENT = "apis-config"


def _user(email: str, org: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(
        email=email, role=UserRole.EMPLOYEE,
        access=build_access([
            "feature:integrations", "integrations:manage", "admin:members:read",
        ]),
        organization_id=org,
    )


def _name(tag: str) -> str:
    return f"s1a-{tag}-{uuid.uuid4().hex[:6]}"


@pytest.fixture
async def ns(registry_on_promoted, monkeypatch):  # noqa: F811 - a fixture
    """The two-org catalog on the app role, a public DNS answer, no tenant."""
    from gateway import outbound_guard

    monkeypatch.setattr(outbound_guard, "_resolve", lambda _h, _p: ["93.184.216.34"])
    monkeypatch.setattr(outbound_guard, "_is_local_address", lambda _a: False)
    clear_tenant()
    try:
        yield registry_on_promoted
    finally:
        clear_tenant()


async def _call(user: Any, method: str, path: str, body: dict | None = None) -> Any:
    """One request through the real routers, as *user*."""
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


async def _register(user: Any, name: str, url: str, *,
                    headers: dict[str, str] | None = None) -> Any:
    return await _call(user, "POST", "/integrations/mcp", {
        "name": name, "transport": "http-sse", "url": url,
        "headers": headers or {"Authorization": "Bearer t"}, "agent_scope": ["*"],
    })


async def _inject(org: str) -> Any:
    from orchestrator._tool_injection import _inject_mcp_servers

    agent = native_agent()
    token = bind_tenant(org)
    try:
        await _inject_mcp_servers(agent, _AGENT, organization_id=org, opened=[])
    finally:
        release_tenant(token)
    return agent


async def _stored_url(org: str, name: str) -> str:
    from gateway.connections import mcp

    srv = await mcp.get_one(org, name)
    assert srv is not None
    return srv.url


def _listed(body: list[dict[str, Any]], name: str) -> dict[str, Any]:
    return next(r for r in body if r["name"] == name)


# ── The list ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("url", "masked", "key"), [
    (ZOHO_URL, ZOHO_MASKED, ZOHO_KEY),
    (QUERY_URL, QUERY_MASKED, QUERY_KEY),
])
async def test_the_list_shows_no_key_and_the_run_gets_the_full_url(
    ns, monkeypatch, caplog, url: str, masked: str, key: str,
) -> None:
    set_flag(monkeypatch, "*")
    offline = install_offline(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    name = _name("list")
    with structlog.testing.capture_logs() as logs, caplog.at_level(logging.INFO):
        assert (await _register(user, name, url)).status_code == 201
        listed = await _call(user, "GET", "/integrations/mcp")
        read_model = await _call(user, "GET", "/integrations/connections")
        agent = await _inject(ns.org_a)

    assert listed.status_code == 200 and read_model.status_code == 200
    assert _listed(listed.json(), name)["url"] == masked
    assert key not in listed.text and key not in read_model.text
    assert key not in logged_text(logs, caplog)
    # The store and the run keep the full URL.
    assert await _stored_url(ns.org_a, name) == url
    tools = {t.name: t for t in agent.mcp_tools}
    assert tools[name].url == url
    assert [c.url for c in offline["clients"]] == [url]


async def test_a_user_info_url_shows_no_user_and_no_password(ns, monkeypatch) -> None:
    """The guard refuses a user-info URL on a register, so the real writer
    seeds it, as an old row could hold it."""
    set_flag(monkeypatch, "*")
    offline = install_offline(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    name = _name("user")
    await seed_registry(ns.org_a, name, url=USER_URL, headers={"Authorization": "Bearer t"})

    listed = await _call(user, "GET", "/integrations/mcp")
    read_model = await _call(user, "GET", "/integrations/connections")
    assert _listed(listed.json(), name)["url"] == USER_MASKED
    assert SENTINEL_WORD not in listed.text and SENTINEL_WORD not in read_model.text
    assert await _stored_url(ns.org_a, name) == USER_URL
    await _inject(ns.org_a)
    assert [c.url for c in offline["clients"]] == [USER_URL]


# ── The test route ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("url", [ZOHO_URL, QUERY_URL, USER_URL])
async def test_the_test_route_error_names_no_key(ns, monkeypatch, url: str) -> None:
    from gateway import outbound_guard

    sent: list[str] = []

    async def _refuse(method: str, target: str, **_: Any) -> Any:
        sent.append(target)
        raise httpx.ConnectError(f"cannot reach {target}")

    monkeypatch.setattr(outbound_guard, "request", _refuse)
    res = await _call(_user(ADMIN_A, ns.org_a), "POST", "/integrations/mcp/test", {
        "name": _name("t"), "transport": "http-sse", "url": url,
    })
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False and body["detail"].startswith("Could not connect to https://")
    assert SENTINEL_WORD not in res.text
    # The outbound call got the full URL.
    assert sent == [url]


# ── The httpx log line ──────────────────────────────────────────────────────


async def test_an_httpx_call_to_the_stored_url_logs_no_key(ns, caplog) -> None:
    """A real httpx request to the STORED URL, through a mock transport. The
    transport gets the full URL, and the INFO line holds the mask only."""
    from acb_common import url_mask
    from gateway import outbound_guard  # noqa: F401 - its import installs the filter

    user = _user(ADMIN_A, ns.org_a)
    name = _name("log")
    assert (await _register(user, name, ZOHO_URL)).status_code == 201
    stored = await _stored_url(ns.org_a, name)
    assert any(getattr(f, "server_url_mask", False)
               for f in logging.getLogger("httpx").filters)
    seen: list[str] = []

    def _handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(200, json={})

    with caplog.at_level(logging.INFO, logger="httpx"):
        async with REAL_CLIENT(transport=httpx.MockTransport(_handler)) as client:
            await client.post(stored, json={})
    assert seen == [ZOHO_URL]
    lines = [r for r in caplog.records if r.name == "httpx"]
    assert lines, "httpx logged no line, so this proves nothing"
    assert all(ZOHO_KEY not in r.getMessage() and ZOHO_KEY not in str(r.__dict__)
               for r in lines)
    assert any(url_mask.mask_server_url(ZOHO_URL) in r.getMessage() for r in lines)


# ── A save of the masked URL ────────────────────────────────────────────────


@pytest.mark.parametrize(("url", "masked"), [
    (ZOHO_URL, ZOHO_MASKED),
    (QUERY_URL, QUERY_MASKED),
])
async def test_a_save_of_the_masked_url_keeps_the_stored_url(
    ns, monkeypatch, url: str, masked: str,
) -> None:
    set_flag(monkeypatch, "*")
    offline = install_offline(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    name = _name("save")
    assert (await _register(user, name, url)).status_code == 201
    shown = _listed((await _call(user, "GET", "/integrations/mcp")).json(), name)["url"]
    assert shown == masked

    # The form sends back what the list showed.
    assert (await _register(user, name, shown)).status_code == 201
    assert await _stored_url(ns.org_a, name) == url
    agent = await _inject(ns.org_a)
    assert {t.name: t.url for t in agent.mcp_tools}[name] == url
    assert [c.url for c in offline["clients"]] == [url]

    # Not vacuous: a save of a new URL still replaces the stored one.
    assert (await _register(user, name, "https://new.example.com/mcp")).status_code == 201
    assert await _stored_url(ns.org_a, name) == "https://new.example.com/mcp"
