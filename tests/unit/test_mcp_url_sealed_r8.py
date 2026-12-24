"""R8 — the full MCP server URL is sealed in the blob (INT-SEC-1 release 1, task 4722).

Design A-prime (owner answer a2e97403). A generated Zoho MCP URL holds its whole
credential in the path. Release 1 seals the WHOLE URL inside the existing
``credentials_encrypted`` blob, for each org on ``MCP_URL_SEALED_ORGS``, and
still writes it to ``provider_meta.url``. Each reader that sends to the server
prefers the sealed URL, with the flag on or off. Each display reader keeps
the mask of ``acb_common.url_mask``.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (the fixtures of ``test_mcp_registry_r8.py``):

a. Flag on: a register seals the full URL beside the headers, and
   ``provider_meta.url`` still holds the full URL.
b. Flag off: the blob holds the headers only, and the meta keys are the keys
   of main. A row that the flag sealed loses its sealed URL at the next save
   with the flag off, so no sealed URL goes stale.
c. A row of the old shape (no sealed URL) still reaches the run.
d. A row whose sealed URL and meta URL differ sends to the SEALED one: the
   run, the console Test, a save of the mask and the OAuth discovery.
e. Each writer keeps the sealed URL and the meta URL equal: the register, a
   save of the mask, the move of an old row, the switches, the Test result,
   the OAuth consent, the OAuth register again, the run-time refresh and the
   401 path.
f. The run gets the full URL, and the list and the logs show only the mask.
g. Org A's sealed URL never reaches org B.

Each key is made up. Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_mcp_url_sealed_r8.py -v -rs
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import structlog

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="agent_framework not installed")

from acb_common.db import bind_tenant, clear_tenant, release_tenant
from sqlalchemy import text

from tests.unit import _mcp_oauth_fakes as f
from tests.unit._maf_mcp_fakes import install_offline, logged_text, set_flag

# ``promoted``, ``app_engine``, ``graph_on_promoted``, ``registry_on_promoted``
# and ``ns`` are fixtures, used by name. The imports are load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mcp_registry_r8 import (  # noqa: F401
    _call,
    _inject,
    _seed_legacy,
    ns,
)
from tests.unit.test_mcp_servers_org_scope import (  # noqa: F401
    graph_on_promoted,
    registry_on_promoted,
)

# ⚠️ Without this gate the suite ERRORS where no ladder URL is set.
pytestmark = _DB_GATE

#: Made-up keys, Zoho-shaped. ``key_like`` finds each one.
KEY_A = "SENTINELkeyA4722int0sec1abcdef0123"
KEY_B = "SENTINELkeyB4722int0sec1fedcba3210"
ZOHO_A = f"https://zoho-crm-4722a.zohomcp.test/mcp/{KEY_A}/message"
ZOHO_A_MASKED = "https://zoho-crm-4722a.zohomcp.test/mcp/***/message"
ZOHO_B = f"https://zoho-crm-4722b.zohomcp.test/mcp/{KEY_B}/message"
OTHER_URL = "https://other-4722.example.test/mcp"
HEADER = {"Authorization": "Bearer SENTINEL-4722-header-value"}
ADMIN_A = "admin-a@int-sec-1.test"
ADMIN_B = "admin-b@int-sec-1.test"
#: The keys of ``provider_meta`` that ``mcp._meta`` writes on main.
MAIN_META_KEYS = {"name", "label", "description", "transport", "url", "agent_scope",
                  "always_confirm", "read_only_key"}
#: The keys of a sealed OAuth blob on main (``store._seal``), with a DCR secret.
MAIN_TOKEN_KEYS = {"access_token", "refresh_token", "expires_at", "scopes",
                   "provider_meta", "client_secret", "issued_at"}


def _user(email: str, org: str) -> Any:
    return f.user(email, org)


def _name(tag: str) -> str:
    return f"sec1-{tag}-{uuid.uuid4().hex[:6]}"


def _seal_on(monkeypatch: Any, value: str = "*") -> None:
    """Set ``MCP_URL_SEALED_ORGS`` on the cached settings object."""
    from acb_common import get_settings

    settings = get_settings()
    if "mcp_url_sealed_orgs" not in type(settings).model_fields:
        pytest.fail("Settings has no field mcp_url_sealed_orgs (INT-SEC-1 release 1)")
    monkeypatch.setattr(settings, "mcp_url_sealed_orgs", value)


def _row(p: Any, org: str, name: str) -> dict[str, Any]:
    """The registry row of *name* in *org*, read as the admin (no RLS)."""
    with p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT provider_meta, credentials_encrypted, status, "
            "row_to_json(t)::text AS whole FROM integration_connections t "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
            {"o": org, "p": f"mcp:{name}"}).mappings().one()
    return dict(row)


def _opened(blob: str | None) -> dict[str, Any]:
    """The plain JSON of a sealed blob, with the key of the suite."""
    from acb_llm.key_store import get_key_store

    assert blob, "the row holds no blob"
    return json.loads(get_key_store().decrypt(blob))


def _sealed_url(p: Any, org: str, name: str) -> str | None:
    return _opened(_row(p, org, name)["credentials_encrypted"]).get("url")


def _meta_url(p: Any, org: str, name: str) -> str | None:
    return _row(p, org, name)["provider_meta"].get("url")


def _agree(p: Any, org: str, name: str, url: str) -> None:
    """The sealed URL and the meta URL are both *url* (release 1)."""
    assert _sealed_url(p, org, name) == url, "the sealed URL is not the URL"
    assert _meta_url(p, org, name) == url, "the meta URL is not the URL"


def _seal_by_hand(p: Any, org: str, name: str, *, sealed: str, meta: str) -> None:
    """Make the row disagree: *sealed* in the header blob, *meta* in the meta.
    No writer leaves a row so. It stands for a row that a later release, or
    a fault, could leave."""
    from acb_llm.key_store import get_key_store

    blob = get_key_store().encrypt(json.dumps({"headers": HEADER, "url": sealed},
                                              separators=(",", ":")))
    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE integration_connections SET credentials_encrypted = :b, "
            "provider_meta = provider_meta || CAST(:m AS jsonb) "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
            {"b": blob, "m": json.dumps({"url": meta}), "o": org, "p": f"mcp:{name}"})


async def _register(user: Any, name: str, url: str, *,
                    headers: dict[str, str] | None = None) -> httpx.Response:
    return await _call(user, "POST", "/integrations/mcp", {
        "name": name, "transport": "http-sse", "url": url,
        "headers": HEADER if headers is None else headers, "agent_scope": ["*"],
    })


async def _as_org(org: str, fn: Any, *args: Any, **kwargs: Any) -> Any:
    token = bind_tenant(org)
    try:
        return await fn(*args, **kwargs)
    finally:
        release_tenant(token)


def _speaks_mcp(seen: list[str]) -> Any:
    """A fake MCP server behind the pin. It records each URL it gets. The pin
    sends to the address, so the host comes from the ``Host`` header."""

    def _answer(request: httpx.Request) -> httpx.Response:
        seen.append(f"https://{request.headers['host']}{request.url.raw_path.decode()}")
        msg = json.loads(request.content)
        if "id" not in msg:
            return httpx.Response(202)
        result: dict[str, Any] = {"tools": []}
        if msg["method"] == "initialize":
            result = {"protocolVersion": msg["params"]["protocolVersion"],
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "f", "version": "1"}}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": result})

    return _answer


@pytest.fixture
def world(ns, monkeypatch) -> f.World:  # noqa: F811 - a fixture
    """The fake OAuth providers of IN-8a, with the master key of the suite."""
    from gateway.connections import mcp

    f.configure(monkeypatch, keep_key=True)
    monkeypatch.setattr(mcp, "_BACKOFF", {}, raising=False)
    return f.install(monkeypatch, f.World())


async def _consent(world: f.World, org: str, admin: str, name: str) -> None:
    """Connect the row *name* by an OAuth consent, through the real routes."""
    _, code, state = await f.start_and_consent(f.user(admin, org), world, name)
    res = await f.finish(f.user(admin, org), code, state, iss=f.ISSUER)
    assert res.status_code == 302 and res.headers["location"].endswith(name), res.text


async def _make_due(org: str, name: str) -> None:
    """Age the stored token, so the next run refreshes it."""
    from dataclasses import replace

    from acb_common.db import tenant_session
    from gateway.connections import mcp, store

    now = datetime.now(UTC)
    async with tenant_session(org) as db:
        conn = await store.get(db, org, mcp.provider_for(name), mcp.OWNING_APP)
        cred = await store.load_credential(db, org, mcp.provider_for(name), mcp.OWNING_APP)
        assert conn is not None and cred is not None
        await store.update_tokens(db, org, conn.id, replace(
            cred, issued_at=now - timedelta(seconds=3000),
            expires_at=now + timedelta(seconds=600)))


# ── a. flag on: the register seals the full URL ─────────────────────────────


async def test_flag_on_a_register_seals_the_full_url_beside_the_headers(ns, monkeypatch) -> None:  # noqa: F811
    _seal_on(monkeypatch)
    name = _name("on")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    opened = _opened(_row(ns, ns.org_a, name)["credentials_encrypted"])
    assert opened == {"headers": HEADER, "url": ZOHO_A}
    # Release 1: the meta still holds the full URL.
    assert _meta_url(ns, ns.org_a, name) == ZOHO_A
    # The plain columns hold no header value.
    assert "SENTINEL-4722-header-value" not in _row(ns, ns.org_a, name)["whole"]


async def test_flag_on_for_one_org_only_seals_that_org(ns, monkeypatch) -> None:  # noqa: F811
    _seal_on(monkeypatch, f" {ns.org_a.upper()} ")
    name = _name("one")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    assert (await _register(_user(ADMIN_B, ns.org_b), name, ZOHO_B)).status_code == 201
    assert _sealed_url(ns, ns.org_a, name) == ZOHO_A
    assert _opened(_row(ns, ns.org_b, name)["credentials_encrypted"]) == {"headers": HEADER}


# ── b. flag off: the shape of main ──────────────────────────────────────────


async def test_flag_off_the_row_has_the_shape_of_main(ns) -> None:  # noqa: F811
    name = _name("off")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    row = _row(ns, ns.org_a, name)
    assert _opened(row["credentials_encrypted"]) == {"headers": HEADER}
    assert set(row["provider_meta"]) == MAIN_META_KEYS
    assert row["provider_meta"]["url"] == ZOHO_A


async def test_a_save_with_the_flag_off_drops_a_sealed_url(ns, monkeypatch) -> None:  # noqa: F811
    """A row that the flag sealed, saved again after the flag went off, holds
    no sealed URL. So no reader can find a sealed URL that is older than the
    meta URL."""
    from acb_common import get_settings

    user = _user(ADMIN_A, ns.org_a)
    name = _name("drop")
    _seal_on(monkeypatch)
    assert (await _register(user, name, ZOHO_A)).status_code == 201
    assert _sealed_url(ns, ns.org_a, name) == ZOHO_A
    monkeypatch.setattr(get_settings(), "mcp_url_sealed_orgs", "")
    assert (await _register(user, name, OTHER_URL)).status_code == 201
    assert _opened(_row(ns, ns.org_a, name)["credentials_encrypted"]) == {"headers": HEADER}
    assert _meta_url(ns, ns.org_a, name) == OTHER_URL
    server = await _as_org(ns.org_a, _get_one, ns.org_a, name)
    assert server.url == OTHER_URL


async def _get_one(org: str, name: str) -> Any:
    from gateway.connections import mcp

    server = await mcp.get_one(org, name)
    assert server is not None
    return server


# ── c. an old row still reaches the run ─────────────────────────────────────


async def test_an_old_row_with_no_sealed_url_reaches_the_run(ns, monkeypatch) -> None:  # noqa: F811
    set_flag(monkeypatch, "*")
    offline = install_offline(monkeypatch)
    name = _name("old")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    assert "url" not in _opened(_row(ns, ns.org_a, name)["credentials_encrypted"])
    agent = await _inject(ns.org_a)
    assert {t.name: t.url for t in agent.mcp_tools}[name] == ZOHO_A
    assert [c.url for c in offline["clients"]] == [ZOHO_A]


# ── d. the sealed URL wins over the meta URL ────────────────────────────────


async def test_the_run_sends_to_the_sealed_url_when_the_two_differ(ns, monkeypatch) -> None:  # noqa: F811
    set_flag(monkeypatch, "*")
    offline = install_offline(monkeypatch)
    name = _name("run")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, OTHER_URL)).status_code == 201
    _seal_by_hand(ns, ns.org_a, name, sealed=ZOHO_A, meta=OTHER_URL)
    agent = await _inject(ns.org_a)
    assert {t.name: t.url for t in agent.mcp_tools}[name] == ZOHO_A
    assert [c.url for c in offline["clients"]] == [ZOHO_A]
    # The headers still come from the same blob.
    server = await _as_org(ns.org_a, _get_one, ns.org_a, name)
    assert server.url == ZOHO_A and server.headers == HEADER


async def test_the_console_test_sends_to_the_sealed_url_and_records_it(ns, monkeypatch) -> None:  # noqa: F811
    from gateway import outbound_guard

    seen: list[str] = []
    monkeypatch.setattr(outbound_guard, "_mcp_inner_transport",
                        lambda: httpx.MockTransport(_speaks_mcp(seen)))
    user = _user(ADMIN_A, ns.org_a)
    name = _name("test")
    assert (await _register(user, name, OTHER_URL)).status_code == 201
    _seal_by_hand(ns, ns.org_a, name, sealed=ZOHO_A, meta=OTHER_URL)
    res = await _call(user, "POST", f"/integrations/mcp/{name}/test")
    assert res.status_code == 200 and res.json()["ok"] is True, res.text
    assert seen and set(seen) == {ZOHO_A}, "the Test did not send to the sealed URL"
    # The result lands, because the row still holds the URL that the Test reached.
    assert _row(ns, ns.org_a, name)["provider_meta"]["last_test"]["ok"] is True
    assert KEY_A not in res.text


async def test_a_save_of_the_mask_of_the_sealed_url_keeps_it(ns, monkeypatch) -> None:  # noqa: F811
    _seal_on(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    name = _name("mask")
    assert (await _register(user, name, OTHER_URL)).status_code == 201
    _seal_by_hand(ns, ns.org_a, name, sealed=ZOHO_A, meta=OTHER_URL)
    listed = await _call(user, "GET", "/integrations/mcp")
    shown = next(r for r in listed.json() if r["name"] == name)["url"]
    assert shown == ZOHO_A_MASKED and KEY_A not in listed.text
    # The form sends back what the list showed. The save keeps the sealed URL.
    assert (await _register(user, name, shown)).status_code == 201
    _agree(ns, ns.org_a, name, ZOHO_A)


async def test_the_oauth_start_discovers_at_the_sealed_url(ns, world, monkeypatch) -> None:  # noqa: F811
    """The consent of a row whose sealed URL is the fake server. Its meta URL
    names a host that the fake world does not serve."""
    name = _name("disc")
    from gateway.connections import mcp

    await mcp.save(ns.org_a, name=name, url=OTHER_URL, headers={}, connected_by="r8-seed")
    _seal_by_hand(ns, ns.org_a, name, sealed=f.MCP_URL, meta=OTHER_URL)
    res = await f.call(f.user(ADMIN_A, ns.org_a), "POST",
                       f"/integrations/mcp/{name}/oauth/start")
    assert res.status_code == 200, res.text
    # The pin sends to the address, so the host comes from the ``Host`` header.
    hosts = {r.headers.get("host") for r in world.requests}
    assert f.MCP_HOST in hosts and "other-4722.example.test" not in hosts


# ── e. each writer keeps the two equal ──────────────────────────────────────


async def test_a_new_url_replaces_both(ns, monkeypatch) -> None:  # noqa: F811
    _seal_on(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    name = _name("new")
    assert (await _register(user, name, ZOHO_A)).status_code == 201
    _agree(ns, ns.org_a, name, ZOHO_A)
    assert (await _register(user, name, ZOHO_B)).status_code == 201
    _agree(ns, ns.org_a, name, ZOHO_B)


async def test_a_save_of_the_mask_keeps_both(ns, monkeypatch) -> None:  # noqa: F811
    _seal_on(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    name = _name("same")
    assert (await _register(user, name, ZOHO_A)).status_code == 201
    assert (await _register(user, name, ZOHO_A_MASKED)).status_code == 201
    _agree(ns, ns.org_a, name, ZOHO_A)


async def test_the_move_of_an_old_row_seals_its_url(ns, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    _seal_on(monkeypatch)
    name = _name("legacy")
    _seed_legacy(ns, ns.org_a, name, url=ZOHO_A)
    await _as_org(ns.org_a, mcp.list_servers, ns.org_a)
    _agree(ns, ns.org_a, name, ZOHO_A)


async def test_the_switches_keep_both(ns, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    _seal_on(monkeypatch)
    name = _name("switch")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    assert await _as_org(ns.org_a, mcp.set_switches, ns.org_a, name,
                         always_confirm=True, description="d") is not None
    _agree(ns, ns.org_a, name, ZOHO_A)
    assert _opened(_row(ns, ns.org_a, name)["credentials_encrypted"])["headers"] == HEADER


async def test_the_test_result_keeps_both(ns, monkeypatch) -> None:  # noqa: F811
    from gateway import outbound_guard

    _seal_on(monkeypatch)
    seen: list[str] = []
    monkeypatch.setattr(outbound_guard, "_mcp_inner_transport",
                        lambda: httpx.MockTransport(_speaks_mcp(seen)))
    user = _user(ADMIN_A, ns.org_a)
    name = _name("result")
    assert (await _register(user, name, ZOHO_A)).status_code == 201
    res = await _call(user, "POST", f"/integrations/mcp/{name}/test")
    assert res.status_code == 200 and res.json()["ok"] is True, res.text
    assert set(seen) == {ZOHO_A}
    _agree(ns, ns.org_a, name, ZOHO_A)
    assert _row(ns, ns.org_a, name)["provider_meta"]["last_test"]["ok"] is True


async def test_the_oauth_consent_seals_the_url_in_the_token_blob(ns, world, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    _seal_on(monkeypatch)
    name = _name("consent")
    await mcp.save(ns.org_a, name=name, url=f.MCP_URL, headers={}, connected_by="r8-seed")
    _agree(ns, ns.org_a, name, f.MCP_URL)
    await _consent(world, ns.org_a, ADMIN_A, name)
    opened = _opened(_row(ns, ns.org_a, name)["credentials_encrypted"])
    assert opened["access_token"] == f.SENTINEL_ACCESS
    assert opened["url"] == f.MCP_URL
    assert _meta_url(ns, ns.org_a, name) == f.MCP_URL
    assert _row(ns, ns.org_a, name)["provider_meta"]["auth"] == "oauth"


async def test_flag_off_the_oauth_consent_writes_the_token_shape_of_main(
        ns, world) -> None:  # noqa: F811
    from gateway.connections import mcp

    name = _name("consent-off")
    await mcp.save(ns.org_a, name=name, url=f.MCP_URL, headers={}, connected_by="r8-seed")
    await _consent(world, ns.org_a, ADMIN_A, name)
    assert set(_opened(_row(ns, ns.org_a, name)["credentials_encrypted"])) == MAIN_TOKEN_KEYS


async def test_an_oauth_register_again_seals_the_url_and_keeps_the_tokens(
        ns, world, monkeypatch) -> None:  # noqa: F811
    """The consent ran with the flag off. A register again with the flag on
    seals the URL, and the tokens and the consent stay."""
    from gateway.connections import mcp

    name = _name("again")
    await mcp.save(ns.org_a, name=name, url=f.MCP_URL, headers={}, connected_by="r8-seed")
    await _consent(world, ns.org_a, ADMIN_A, name)
    before = _row(ns, ns.org_a, name)
    assert "url" not in _opened(before["credentials_encrypted"])
    _seal_on(monkeypatch)
    await mcp.save(ns.org_a, name=name, url=f.MCP_URL, headers={}, connected_by="r8-seed",
                   label="New label")
    after = _row(ns, ns.org_a, name)
    opened = _opened(after["credentials_encrypted"])
    assert opened["url"] == f.MCP_URL
    old = _opened(before["credentials_encrypted"])
    assert {k: v for k, v in opened.items() if k != "url"} == old, "a secret changed"
    assert after["provider_meta"]["consent_id"] == before["provider_meta"]["consent_id"]
    assert after["provider_meta"]["label"] == "New label"
    _agree(ns, ns.org_a, name, f.MCP_URL)


async def test_the_run_time_refresh_keeps_the_sealed_url(ns, world, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    _seal_on(monkeypatch)
    name = _name("refresh")
    await mcp.save(ns.org_a, name=name, url=f.MCP_URL, headers={}, connected_by="r8-seed")
    await _consent(world, ns.org_a, ADMIN_A, name)
    await _make_due(ns.org_a, name)
    servers = {s.name: s for s in await mcp.servers_for_org(ns.org_a)}
    assert len(world.refreshes) == 1, "the run did not refresh the token"
    assert servers[name].refreshed is True and servers[name].url == f.MCP_URL
    opened = _opened(_row(ns, ns.org_a, name)["credentials_encrypted"])
    assert opened["access_token"].endswith("-refreshed-1")
    _agree(ns, ns.org_a, name, f.MCP_URL)


async def test_a_401_that_ends_the_token_keeps_the_sealed_url(ns, world, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    _seal_on(monkeypatch)
    name = _name("ended")
    await mcp.save(ns.org_a, name=name, url=f.MCP_URL, headers={}, connected_by="r8-seed")
    await _consent(world, ns.org_a, ADMIN_A, name)
    sent = {"Authorization": f"Bearer {f.SENTINEL_ACCESS}"}
    assert await mcp.mark_unauthorized(ns.org_a, name, sent, refreshed=False) == mcp.MARK_EXPIRED
    _agree(ns, ns.org_a, name, f.MCP_URL)


# ── f. the run gets the full URL, a person sees the mask ────────────────────


async def test_the_run_gets_the_full_url_and_the_list_and_logs_show_the_mask(
        ns, monkeypatch, caplog) -> None:  # noqa: F811
    _seal_on(monkeypatch)
    set_flag(monkeypatch, "*")
    offline = install_offline(monkeypatch)
    user = _user(ADMIN_A, ns.org_a)
    name = _name("show")
    with structlog.testing.capture_logs() as logs, caplog.at_level(logging.INFO):
        assert (await _register(user, name, ZOHO_A)).status_code == 201
        listed = await _call(user, "GET", "/integrations/mcp")
        read_model = await _call(user, "GET", "/integrations/connections")
        agent = await _inject(ns.org_a)
    assert next(r for r in listed.json() if r["name"] == name)["url"] == ZOHO_A_MASKED
    assert KEY_A not in listed.text and KEY_A not in read_model.text
    assert KEY_A not in logged_text(logs, caplog)
    assert {t.name: t.url for t in agent.mcp_tools}[name] == ZOHO_A
    assert [c.url for c in offline["clients"]] == [ZOHO_A]


# ── g. tenancy ──────────────────────────────────────────────────────────────


async def test_org_a_sealed_url_never_reaches_org_b(ns, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp

    _seal_on(monkeypatch)
    set_flag(monkeypatch, "*")
    offline = install_offline(monkeypatch)
    name = _name("tenant")
    assert (await _register(_user(ADMIN_A, ns.org_a), name, ZOHO_A)).status_code == 201
    assert (await _register(_user(ADMIN_B, ns.org_b), name, ZOHO_B)).status_code == 201
    agent = await _inject(ns.org_b)
    assert {t.name: t.url for t in agent.mcp_tools}[name] == ZOHO_B
    assert [c.url for c in offline["clients"]] == [ZOHO_B]
    server_b = await _as_org(ns.org_b, _get_one, ns.org_b, name)
    assert server_b.url == ZOHO_B
    listed_b = await _as_org(ns.org_b, mcp.list_servers, ns.org_b)
    assert KEY_A not in repr([(s.name, s.url) for s in listed_b])
    assert _sealed_url(ns, ns.org_b, name) == ZOHO_B
    assert KEY_A not in _row(ns, ns.org_b, name)["whole"]
    # A read as org B with org A's name of the row finds B's row only.
    clear_tenant()
    assert all(s.url != ZOHO_A for s in await mcp.servers_for_org(ns.org_b))
