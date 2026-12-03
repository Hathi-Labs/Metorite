"""R8 — MCP OAuth for an org connection, two orgs (WS-54 IN-8a, row O9).

Spec: ``project-docs/specs/integrations_console.md`` §3.6.4, §3.6.6 and
§3.6.11 (O9, and the column half of O6). D98: the connection acts as the
admin who connected it.

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (the owner role bypasses RLS, so it would prove nothing),
through the real routers, the real store and the real guard, with a local
fake auth server (``_mcp_oauth_fakes.py``):

- orgs A and B connect ONE server name. A run in A sends the token of A, and
  a run in B sends the token of B;
- org B can never complete org A's consent: B's admin with A's state is 400,
  and A's row stays as it was;
- the admin of A cannot see or disconnect a server of B;
- the consent keeps the row: its url, its label and its H-300 switch stay,
  ``connected_by`` is the admin, and a reconnect by another admin changes it;
- no sentinel token or secret is plain text in any column of the row;
- the store predicate holds on a session that bypasses RLS.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_mcp_oauth_org_scope_r8.py -v -rs
"""
from __future__ import annotations

import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="agent_framework not installed")

from sqlalchemy import text

from tests.unit import _mcp_oauth_fakes as f
from tests.unit._maf_mcp_fakes import install_offline, set_flag
from tests.unit._tenant_ladder import tenant_engine_scope

# ``promoted``, ``app_engine``, ``graph_on_promoted``, ``registry_on_promoted``
# and ``ns`` are fixtures, used by name. The imports are load-bearing.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_mcp_registry_r8 import (  # noqa: F401
    _assert_non_priv,
    _call,
    _inject,
    _registry,
    ns,
)
from tests.unit.test_mcp_servers_org_scope import (  # noqa: F401
    graph_on_promoted,
    registry_on_promoted,
)

# ⚠️ Without this gate the suite ERRORS where no ladder URL is set (the deploy
# run), and the deploy stops.
pytestmark = _DB_GATE

ADMIN_A = "admin-a@in8a-r8.test"
ADMIN_A2 = "second-admin-a@in8a-r8.test"
ADMIN_B = "admin-b@in8a-r8.test"
TOKEN_A = "SENTINEL-in8a-r8-token-org-a"
TOKEN_B = "SENTINEL-in8a-r8-token-org-b"


def _name(tag: str) -> str:
    return f"in8a-{tag}-{uuid.uuid4().hex[:6]}"


@pytest.fixture
def world(ns, monkeypatch) -> f.World:  # noqa: F811 - a fixture
    f.configure(monkeypatch, keep_key=True)
    return f.install(monkeypatch, f.World())


async def _seed(org: str, name: str, *, always_confirm: bool = True) -> None:
    from gateway.connections import mcp

    await mcp.save(org, name=name, url=f.MCP_URL, headers={}, connected_by="r8-seed",
                   label=f"Label {name}", always_confirm=always_confirm)


async def _connect(world: f.World, who: Any, name: str, token: str) -> Any:
    world.access_token = token
    world.refresh_token = f"refresh-{token}"
    _, code, state = await f.start_and_consent(who, world, name)
    return await f.finish(who, code, state, iss=f.ISSUER)


async def test_two_orgs_connect_one_name_and_each_run_sends_its_own_token(
        ns, world, app_engine, monkeypatch) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    set_flag(monkeypatch, "*")
    install_offline(monkeypatch)
    name = _name("both")
    await _seed(ns.org_a, name)
    await _seed(ns.org_b, name)
    res_a = await _connect(world, f.user(ADMIN_A, ns.org_a), name, TOKEN_A)
    res_b = await _connect(world, f.user(ADMIN_B, ns.org_b), name, TOKEN_B)
    assert res_a.status_code == 302 and res_a.headers["location"].endswith(name)
    assert res_b.status_code == 302 and res_b.headers["location"].endswith(name)

    agent_a = await _inject(ns.org_a)
    agent_b = await _inject(ns.org_b)
    tools_a = {t.name: t for t in agent_a.mcp_tools}
    tools_b = {t.name: t for t in agent_b.mcp_tools}
    assert tools_a[name]._static_headers == {"Authorization": f"Bearer {TOKEN_A}"}
    assert tools_b[name]._static_headers == {"Authorization": f"Bearer {TOKEN_B}"}

    # The flag off: a run in either org leaves the OAuth row out (O12, R8).
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "mcp_oauth_enabled", False, raising=False)
    assert name not in {t.name for t in (await _inject(ns.org_a)).mcp_tools}


async def test_org_b_can_never_complete_org_a_consent(ns, world) -> None:  # noqa: F811
    name = _name("steal")
    await _seed(ns.org_a, name)
    await _seed(ns.org_b, name)
    admin_a = f.user(ADMIN_A, ns.org_a)
    _, code, state = await f.start_and_consent(admin_a, world, name)
    stolen = await f.finish(f.user(ADMIN_B, ns.org_b), code, state, iss=f.ISSUER)
    assert stolen.status_code == 400 and stolen.json()["detail"] == "invalid_state"
    assert [r for r in world.requests if r.url.path == "/token"] == []
    for org in (ns.org_a, ns.org_b):
        row = _registry(ns, org)[name]
        assert row["provider_meta"].get("auth") is None, "a refused consent wrote a row"
    # A's own callback still finishes, and writes A's row only.
    done = await f.finish(admin_a, code, state, iss=f.ISSUER)
    assert done.status_code == 302
    assert _registry(ns, ns.org_a)[name]["provider_meta"]["auth"] == "oauth"
    assert _registry(ns, ns.org_b)[name]["provider_meta"].get("auth") is None


async def test_the_admin_of_a_cannot_see_or_disconnect_a_server_of_b(
        ns, world) -> None:  # noqa: F811
    only_b = _name("bonly")
    await _seed(ns.org_b, only_b)
    assert (await _connect(world, f.user(ADMIN_B, ns.org_b), only_b, TOKEN_B)).status_code == 302
    admin_a = f.user(ADMIN_A, ns.org_a)
    listed = await _call(admin_a, "GET", "/integrations/connections")
    assert listed.status_code == 200
    assert only_b not in listed.text and TOKEN_B not in listed.text
    start = await f.call(admin_a, "POST", f"/integrations/mcp/{only_b}/oauth/start")
    assert start.status_code == 404
    gone = await _call(admin_a, "POST", f"/integrations/connections/mcp:{only_b}/disconnect")
    assert gone.status_code == 404
    deleted = await _call(admin_a, "DELETE", f"/integrations/mcp/{only_b}")
    assert deleted.status_code == 404
    row = _registry(ns, ns.org_b)[only_b]
    assert row["status"] == "connected" and row["provider_meta"]["auth"] == "oauth"


async def test_the_consent_keeps_the_row_and_names_the_admin(ns, world) -> None:  # noqa: F811
    name = _name("keep")
    await _seed(ns.org_a, name, always_confirm=True)
    before = _registry(ns, ns.org_a)[name]
    assert (await _connect(world, f.user(ADMIN_A, ns.org_a), name, TOKEN_A)).status_code == 302
    row = _registry(ns, ns.org_a)[name]
    meta = row["provider_meta"]
    assert meta["url"] == f.MCP_URL and meta["label"] == f"Label {name}"
    assert meta["always_confirm"] is True and meta["auth"] == "oauth"
    assert meta["registration"] == "dcr" and meta["issuer"] == f.ISSUER
    assert row["connected_by"] == ADMIN_A  # D98
    assert row["credentials_encrypted"] != before["credentials_encrypted"]
    # Every column of the row, as one JSON text: no plain token or secret.
    for sentinel in (TOKEN_A, f"refresh-{TOKEN_A}", f.SENTINEL_SECRET):
        assert sentinel not in row["whole"], f"{sentinel} is plain text in the row"
    # A reconnect by another admin changes connected_by, and revokes the old
    # refresh token after the commit.
    res = await _connect(world, f.user(ADMIN_A2, ns.org_a), name, TOKEN_B)
    assert res.status_code == 302
    assert _registry(ns, ns.org_a)[name]["connected_by"] == ADMIN_A2
    assert world.revoked == [f"refresh-{TOKEN_A}"]
    # The console lists the server once, with no header, as OAuth.
    from gateway.connections import mcp

    listed = {s.name: s for s in await mcp.list_servers(ns.org_a)}
    assert listed[name].oauth is True and listed[name].connected_by == ADMIN_A2


async def test_the_store_predicate_holds_on_a_session_that_bypasses_rls(
        ns, world) -> None:  # noqa: F811
    """The store names the org in each statement, so a session with RLS off
    still writes one org. The admin is a superuser: RLS does not filter it."""
    from datetime import UTC, datetime

    from acb_common.db import tenant_session
    from gateway.connections import mcp, store
    from gateway.crm_sources.base import SourceCredential

    name = _name("pred")
    await _seed(ns.org_a, name)
    await _seed(ns.org_b, name)
    cred = SourceCredential(access_token=TOKEN_B, refresh_token="r",
                            expires_at=datetime(2030, 1, 1, tzinfo=UTC),
                            provider_meta={"issuer": f.ISSUER})
    admin_dsn = ns.admin_engine.url.render_as_string(hide_password=False)
    async with tenant_engine_scope(admin_dsn), tenant_session(ns.org_b) as db:
        seen = (await db.execute(text(
            "SELECT count(*) FROM integration_connections WHERE provider = :p"),
            {"p": mcp.provider_for(name)})).scalar_one()
        done = await store.attach_oauth_credential(
            db, ns.org_b, mcp.provider_for(name), mcp.OWNING_APP, cred,
            connected_by=ADMIN_B)
    assert seen == 2, "the admin session must see both orgs, or this proves nothing"
    assert done is not None and done.after.organization_id == ns.org_b
    assert _registry(ns, ns.org_a)[name]["provider_meta"].get("auth") is None
    assert _registry(ns, ns.org_b)[name]["provider_meta"]["auth"] == "oauth"


# ── Review of #931: a register, a delete and a test of an OAuth row ─────────


@pytest.fixture
def audit(monkeypatch) -> list[Any]:
    import acb_audit

    events: list[Any] = []
    monkeypatch.setattr(acb_audit, "record", events.append)
    return events


async def _post(who: Any, name: str, **extra: Any) -> Any:
    body = {"name": name, "transport": "http-sse", "url": f.MCP_URL,
            "agent_scope": ["*"], "headers": {}, **extra}
    return await _call(who, "POST", "/integrations/mcp", body)


async def test_a_register_keeps_an_oauth_row_and_merges_its_public_keys(
        ns, world, audit, monkeypatch) -> None:  # noqa: F811
    """P2 1, option (a): the tokens, ``auth`` and ``connected_by`` stay."""
    set_flag(monkeypatch, "*")
    install_offline(monkeypatch)
    name = _name("rereg")
    await _seed(ns.org_a, name, always_confirm=True)
    assert (await _connect(world, f.user(ADMIN_A, ns.org_a), name, TOKEN_A)).status_code == 302
    before = _registry(ns, ns.org_a)[name]
    audit.clear()

    res = await _post(f.user(ADMIN_A2, ns.org_a), name, label="New label",
                      description="d", agent_scope=["apis-config"], always_confirm=False,
                      headers={"X-Ignored": "header-sentinel"})
    assert res.status_code == 201, res.text
    row = _registry(ns, ns.org_a)[name]
    meta = row["provider_meta"]
    assert meta["auth"] == "oauth" and meta["registration"] == "dcr"
    assert meta["label"] == "New label" and meta["always_confirm"] is False
    assert meta["agent_scope"] == ["apis-config"]
    assert row["credentials_encrypted"] == before["credentials_encrypted"]
    assert row["connected_by"] == ADMIN_A, "a register must not change who it acts as"
    assert "header-sentinel" not in row["whole"]
    assert [e.action for e in audit] == ["integration.mcp.registered"]
    # The run still sends the token of the consent.
    tools = {t.name: t for t in (await _inject(ns.org_a)).mcp_tools}
    assert tools[name]._static_headers == {"Authorization": f"Bearer {TOKEN_A}"}

    # Disabled keeps the blob, and enabled again sends the token again.
    assert (await _post(f.user(ADMIN_A, ns.org_a), name, enabled=False)).status_code == 201
    row = _registry(ns, ns.org_a)[name]
    assert row["status"] == "disconnected"
    assert row["credentials_encrypted"] == before["credentials_encrypted"]
    assert name not in {t.name for t in (await _inject(ns.org_a)).mcp_tools}
    assert (await _post(f.user(ADMIN_A, ns.org_a), name, enabled=True)).status_code == 201
    assert _registry(ns, ns.org_a)[name]["status"] == "connected"


async def test_a_register_with_a_new_url_is_409_and_changes_nothing(
        ns, world, audit) -> None:  # noqa: F811
    name = _name("newurl")
    await _seed(ns.org_a, name)
    assert (await _connect(world, f.user(ADMIN_A, ns.org_a), name, TOKEN_A)).status_code == 302
    before = _registry(ns, ns.org_a)[name]
    audit.clear()
    res = await _post(f.user(ADMIN_A, ns.org_a), name, url="https://mcp.fake.test/other")
    assert res.status_code == 409, res.text
    assert "Disconnect it first" in res.json()["detail"]
    after = _registry(ns, ns.org_a)[name]
    assert after["whole"] == before["whole"]
    assert audit == []


async def test_a_delete_revokes_the_refresh_token_after_the_commit(
        ns, world, caplog) -> None:  # noqa: F811
    """P2 2: best effort, logged by outcome only."""
    import structlog

    one, two = _name("del"), _name("disc")
    for name in (one, two):
        await _seed(ns.org_a, name)
    assert (await _connect(world, f.user(ADMIN_A, ns.org_a), one, TOKEN_A)).status_code == 302
    assert (await _connect(world, f.user(ADMIN_A, ns.org_a), two, TOKEN_B)).status_code == 302
    admin = f.user(ADMIN_A, ns.org_a)
    with structlog.testing.capture_logs() as logs:
        res = await _call(admin, "DELETE", f"/integrations/mcp/{one}")
        assert res.status_code == 200, res.text
        res = await _call(admin, "POST", f"/integrations/connections/mcp:{two}/disconnect")
        assert res.status_code == 200, res.text
    assert world.revoked == [f"refresh-{TOKEN_A}", f"refresh-{TOKEN_B}"]
    assert one not in _registry(ns, ns.org_a) and two not in _registry(ns, ns.org_a)
    revokes = [e for e in logs if e.get("event") == "mcp.oauth_revoke"]
    assert [e["outcome"] for e in revokes] == ["confirmed", "confirmed"]
    text_of = f.text_of(logs, caplog)
    for secret in (TOKEN_A, TOKEN_B, f"refresh-{TOKEN_A}", f.SENTINEL_SECRET):
        assert secret not in text_of


async def test_a_failed_revoke_never_fails_the_delete(ns, world) -> None:  # noqa: F811
    import httpx

    name = _name("revfail")
    await _seed(ns.org_a, name)
    assert (await _connect(world, f.user(ADMIN_A, ns.org_a), name, TOKEN_A)).status_code == 302
    world.fixed[(f.AUTH_HOST, "/revoke")] = httpx.Response(500)
    res = await _call(f.user(ADMIN_A, ns.org_a), "DELETE", f"/integrations/mcp/{name}")
    assert res.status_code == 200, res.text
    assert name not in _registry(ns, ns.org_a)


async def test_the_test_button_sends_the_stored_bearer(ns, world, monkeypatch) -> None:  # noqa: F811
    """P2 3: the Test of an OAuth server sends the header that a run sends."""
    from acb_common import get_settings

    world.speaks_mcp = True  # task 4625: the Test is an MCP handshake
    name = _name("test")
    await _seed(ns.org_a, name)
    assert (await _connect(world, f.user(ADMIN_A, ns.org_a), name, TOKEN_A)).status_code == 302
    admin = f.user(ADMIN_A, ns.org_a)
    res = await _call(admin, "POST", f"/integrations/mcp/{name}/test")
    assert res.status_code == 200 and res.json()["ok"] is True, res.text
    sent = [r for r in world.requests if r.url.path == "/mcp" and r.method == "POST"][-1]
    assert sent.headers["authorization"] == f"Bearer {TOKEN_A}"
    assert TOKEN_A not in res.text
    # The flag off: no bearer, as before this slice.
    monkeypatch.setattr(get_settings(), "mcp_oauth_enabled", False, raising=False)
    res = await _call(admin, "POST", f"/integrations/mcp/{name}/test")
    assert res.json() == {"ok": False, "tools": None, "error": "unauthorized"}


async def test_the_test_button_names_a_token_that_the_refresh_cannot_renew(
        ns, world) -> None:  # noqa: F811
    """IN-8c: the Test follows the rule of a run. A token inside the margin
    gets ONE refresh. The new token also ends within 60 s here, so the Test
    sends nothing to the server and says that the sign-in ended."""
    name = _name("expired")
    await _seed(ns.org_a, name)
    world.expires_in = 30  # inside the 60 s margin of a run, also after a refresh
    assert (await _connect(world, f.user(ADMIN_A, ns.org_a), name, TOKEN_A)).status_code == 302
    before = len(world.requests)
    res = await _call(f.user(ADMIN_A, ns.org_a), "POST", f"/integrations/mcp/{name}/test")
    assert res.json() == {"ok": False, "tools": None, "error": "token_expired"}
    sent = [r.url.path for r in world.requests[before:]]
    assert sent == ["/token"], f"one refresh and no MCP request, got {sent}"
    assert len(world.refreshes) == 1


async def test_the_test_button_refreshes_a_token_that_is_due(ns, world) -> None:  # noqa: F811
    """IN-8c: a Test after a 401 that ended the stored token (or near its end)
    refreshes it under the row lock, sends the new bearer, and stores it, so
    the next run sends the same token."""
    world.speaks_mcp = True  # task 4625: the Test is an MCP handshake
    name = _name("due")
    await _seed(ns.org_a, name)
    world.expires_in = 30
    assert (await _connect(world, f.user(ADMIN_A, ns.org_a), name, TOKEN_A)).status_code == 302
    world.expires_in = 3600  # the refresh gives a token that lives an hour
    before = _registry(ns, ns.org_a)[name]
    res = await _call(f.user(ADMIN_A, ns.org_a), "POST", f"/integrations/mcp/{name}/test")
    assert res.status_code == 200 and res.json()["ok"] is True, res.text
    fresh = f"{f.SENTINEL_ACCESS}-refreshed-1"
    sent = [r for r in world.requests if r.url.path == "/mcp" and r.method == "POST"][-1]
    assert sent.headers["authorization"] == f"Bearer {fresh}"
    assert fresh not in res.text
    after = _registry(ns, ns.org_a)[name]
    assert after["credentials_encrypted"] != before["credentials_encrypted"]
    assert after["status"] == "connected"
    # A second Test finds a live token, and sends no refresh.
    res = await _call(f.user(ADMIN_A, ns.org_a), "POST", f"/integrations/mcp/{name}/test")
    assert res.json()["ok"] is True and len(world.refreshes) == 1


async def test_a_test_of_a_token_that_cannot_refresh_marks_needs_reconnect(
        ns, world) -> None:  # noqa: F811
    """IN-8c: no refresh token, and the token is inside the margin. The Test
    sends nothing, the row turns ``needs_reconnect`` as a run would turn it,
    and the console offers the admin a new consent."""
    name = _name("norefresh")
    await _seed(ns.org_a, name)
    world.expires_in = 30
    world.access_token = TOKEN_A
    world.refresh_token = ""
    admin = f.user(ADMIN_A, ns.org_a)
    _, code, state = await f.start_and_consent(admin, world, name)
    assert (await f.finish(admin, code, state, iss=f.ISSUER)).status_code == 302
    before = len(world.requests)
    res = await _call(admin, "POST", f"/integrations/mcp/{name}/test")
    assert res.json() == {"ok": False, "tools": None, "error": "token_expired"}
    assert world.requests[before:] == [], "a token with no refresh token sent a request"
    assert _registry(ns, ns.org_a)[name]["status"] == "needs_reconnect"
    listed = await _call(admin, "GET", "/integrations/connections")
    row = next(r for r in listed.json()["connections"] if r["id"] == f"mcp:{name}")
    assert row["status"] == "needs_reconnect" and row["last_error"] == "no_refresh_token"
    assert row["acts_as"] == ADMIN_A and row["can_connect"] is True
    # A row in needs_reconnect sends nothing on the next Test either.
    res = await _call(admin, "POST", f"/integrations/mcp/{name}/test")
    assert res.json()["error"] == "token_expired"
    assert world.requests[before:] == []


async def test_the_console_row_names_the_admin_it_acts_as(
        ns, world, monkeypatch) -> None:  # noqa: F811
    """O10, the read half, against the real store. With the flag off the row
    carries neither the label nor the Connect offer."""
    from acb_common import get_settings

    name = _name("label")
    await _seed(ns.org_a, name)
    assert (await _connect(world, f.user(ADMIN_A, ns.org_a), name, TOKEN_A)).status_code == 302

    async def _row(who: Any) -> dict[str, Any]:
        listed = await _call(who, "GET", "/integrations/connections")
        assert listed.status_code == 200, listed.text
        return next(r for r in listed.json()["connections"] if r["id"] == f"mcp:{name}")

    row = await _row(f.user(ADMIN_A, ns.org_a))
    assert row["acts_as"] == ADMIN_A and row["can_connect"] is True
    assert TOKEN_A not in str(row)
    monkeypatch.setattr(get_settings(), "mcp_oauth_enabled", False, raising=False)
    row = await _row(f.user(ADMIN_A, ns.org_a))
    assert row["acts_as"] is None and row["can_connect"] is False


# ── IN-8e: the admin's own client, two orgs (§3.6.12, rows O18 and O25) ─────

OWN_ID_A = "own-client-of-org-a"
OWN_SECRET_A = "SENTINEL-in8e-r8-secret-org-a"


def _own_body(client_id: str, secret: str) -> bytes:
    import json

    return json.dumps({"client_id": client_id, "client_secret": secret,
                       "token_host": f.AUTH_HOST}).encode()


async def _connect_own(world: f.World, who: Any, name: str) -> Any:
    from acb_common import get_settings

    assert get_settings().mcp_oauth_own_client_orgs == "*"
    world.registration = {"client_id": OWN_ID_A, "client_secret": OWN_SECRET_A,
                          "token_endpoint_auth_method": "client_secret_post"}
    world.access_token = TOKEN_A
    start = await f.call(who, "POST", f"/integrations/mcp/{name}/oauth/start",
                         content=_own_body(OWN_ID_A, OWN_SECRET_A))
    assert start.status_code == 200, start.text
    code, state = world.consent(start.json()["url"])
    return await f.finish(who, code, state, iss=f.ISSUER)


async def test_org_b_cannot_read_or_use_the_own_client_of_org_a(
        ns, world, monkeypatch) -> None:  # noqa: F811
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "mcp_oauth_own_client_orgs", "*", raising=False)
    name = _name("own")
    await _seed(ns.org_a, name)
    await _seed(ns.org_b, name)
    admin_a, admin_b = f.user(ADMIN_A, ns.org_a), f.user(ADMIN_B, ns.org_b)
    assert (await _connect_own(world, admin_a, name)).status_code == 302
    row_a = _registry(ns, ns.org_a)[name]
    assert row_a["provider_meta"]["registration"] == "customer"
    assert row_a["provider_meta"]["client_id"] == OWN_ID_A
    assert OWN_SECRET_A not in row_a["whole"], "the secret is plain text in the row"
    # The form: A sees its own client, and B sees none.
    form_a = await f.call(admin_a, "GET", f"/integrations/mcp/{name}/oauth/client")
    form_b = await f.call(admin_b, "GET", f"/integrations/mcp/{name}/oauth/client")
    assert form_a.json()["client_id"] == OWN_ID_A and form_a.json()["has_secret"] is True
    assert form_b.json()["client_id"] == "" and form_b.json()["has_secret"] is False
    assert OWN_SECRET_A not in form_a.text + form_b.text
    # B starts with no body: the order of IN-8a, never the client of A.
    world.registration = f.World().registration
    start_b = await f.call(admin_b, "POST", f"/integrations/mcp/{name}/oauth/start")
    assert start_b.status_code == 200, start_b.text
    assert f.query_of(start_b.json()["url"])["client_id"] == "dcr-client-1"
    # B names the client id of A with no secret. B stores no client, so the
    # start makes a client with no secret, and the secret of A goes nowhere.
    world.requests.clear()
    start_b = await f.call(admin_b, "POST", f"/integrations/mcp/{name}/oauth/start",
                           content=_own_body(OWN_ID_A, ""))
    assert start_b.status_code == 200, start_b.text
    code, state = world.consent(start_b.json()["url"])
    await f.finish(admin_b, code, state, iss=f.ISSUER)
    for request in world.requests:
        assert OWN_SECRET_A not in request.content.decode("latin-1")
        assert OWN_SECRET_A not in str(request.headers)
    assert _registry(ns, ns.org_b)[name]["provider_meta"].get("registration") != "customer"
    assert _registry(ns, ns.org_a)[name]["whole"] == row_a["whole"]


async def test_a_failed_consent_keeps_the_stored_own_client_of_the_row(
        ns, world, monkeypatch) -> None:  # noqa: F811
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "mcp_oauth_own_client_orgs", "*", raising=False)
    name = _name("ownkeep")
    await _seed(ns.org_a, name)
    admin = f.user(ADMIN_A, ns.org_a)
    assert (await _connect_own(world, admin, name)).status_code == 302
    before = _registry(ns, ns.org_a)[name]
    path = f"/integrations/mcp/{name}/oauth/start"
    other = _own_body("another-app", "SENTINEL-in8e-r8-other")
    # Abandoned, then refused at the provider.
    assert (await f.call(admin, "POST", path, content=other)).status_code == 200
    start = await f.call(admin, "POST", path, content=other)
    _, state = world.consent(start.json()["url"])
    refused = await f.finish(admin, None, state, iss=f.ISSUER, error="access_denied")
    assert refused.headers["location"].endswith("access_denied")
    assert _registry(ns, ns.org_a)[name]["whole"] == before["whole"]
    form = await f.call(admin, "GET", f"/integrations/mcp/{name}/oauth/client")
    assert form.json()["client_id"] == OWN_ID_A
