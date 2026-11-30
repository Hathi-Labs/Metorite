"""LNK-1a — a local connector row never takes a URL (§3.8.7 rule a).

Spec: ``project-docs/specs/integrations_console.md`` §3.8.3, §3.8.6, §3.8.7
rule a, §7.4 (LNK-1) and §9. A local connector is an ``mcp:<name>`` row of
the registry with ``provider_meta.transport = "link"``. It has no URL and no
header blob. ``gateway.connections.mcp.save_link`` is its one writer, and no
route calls it yet.

What this file pins:

- ``mcp.save`` and ``POST /integrations/mcp`` refuse the transport ``link``;
- a URL register over a ``link`` row answers 409, and the row stays as it was.
  Org B's row of the same name is a separate row (R8, two orgs, the app role);
- ``save_link`` writes the row of §3.8.3 in org A only. Over a URL row it
  raises ``LinkNameTaken``, and the URL row stays. A replace keeps the id and
  drops any blob;
- a URL register and a pairing approval of one new name give one row of one
  kind, in both orders (the name lock);
- a ``link`` row is never handed to a URL client: the chat injection, the
  console, the PATCH, the Test button, the Studio refresh, the OAuth start and
  callback and the 401 marks each fail closed, and no request leaves;
- a URL row still goes through ``outbound_guard.check_mcp_url``.

Run::

    export METORITE_SCRATCH_SLOT=7
    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_connector_link_shape.py -v -rs
"""
from __future__ import annotations

import ast
import asyncio
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("agent_framework", reason="agent_framework not installed")

from acb_common.db import bind_tenant, release_tenant
from sqlalchemy import text

from tests.unit import _mcp_oauth_fakes as f
from tests.unit._maf_mcp_fakes import set_flag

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
    _seed_legacy,
    _user,
    ns,
)
from tests.unit.test_mcp_servers_org_scope import (  # noqa: F401
    graph_on_promoted,
    registry_on_promoted,
)
from tests.unit.test_studio_mcp_tools import RawRedis

ROOT = Path(__file__).resolve().parents[2]
ADMIN_A = "admin-a@lnk1a-r8.test"
ADMIN_B = "admin-b@lnk1a-r8.test"
URL_A = "https://mcp-a.example.com/mcp"
URL_B = "https://mcp-b.example.com/mcp"
SENTINEL = "Bearer sentinel-lnk1a-header-5c7d"
CONNECTOR = {
    "kind": "tally", "machine": "OFFICE-PC", "version": "0.1.0",
    "domain": "example.com", "notice_version": "1", "notice_accepted_at": "2026-11-30T00:00:00Z",
}


def _name(tag: str) -> str:
    return f"lnk-{tag}-{uuid.uuid4().hex[:6]}"


def _stored(**over: Any) -> Any:
    from gateway.connections import mcp

    base: dict[str, Any] = {
        "name": "tally", "label": "tally", "description": "", "transport": "link",
        "url": "", "agent_scope": ("*",), "enabled": True, "header_names": (),
    }
    base.update(over)
    return mcp.StoredServer(**base)


# ── The writer and the route refuse ``link`` (no database) ──────────────────


@pytest.mark.parametrize("url", ["", URL_A])
async def test_save_refuses_the_link_transport(url: str) -> None:
    from gateway.connections import mcp

    with pytest.raises(ValueError, match="http-sse with a url"):
        await mcp.save(str(uuid.uuid4()), name="tally", url=url, headers={},
                       connected_by="t", transport=mcp.LINK_TRANSPORT)


def test_link_is_not_a_transport_that_save_accepts() -> None:
    from gateway.connections import mcp

    assert mcp.LINK_TRANSPORT == "link"
    assert mcp.LINK_TRANSPORT not in mcp._HTTP_TRANSPORTS


async def test_the_register_route_refuses_the_link_transport() -> None:
    """The transport check comes before the tenant and before any write."""
    user = _user(ADMIN_A, str(uuid.uuid4()))
    for body in ({"name": "tally", "transport": "link"},
                 {"name": "tally", "transport": "link", "url": URL_A}):
        res = await _call(user, "POST", "/integrations/mcp", body)
        assert res.status_code == 422, res.text


async def test_save_link_refuses_a_bad_name_and_an_unknown_connector_key() -> None:
    from gateway.connections import mcp

    org = str(uuid.uuid4())
    with pytest.raises(ValueError, match="name rule"):
        await mcp.save_link(object(), org, name="Bad Name", connected_by="t",
                            connector=CONNECTOR)
    with pytest.raises(ValueError, match=r"3\.8\.3"):
        await mcp.save_link(object(), org, name="tally", connected_by="t",
                            connector={**CONNECTOR, "url": URL_A})


# ── No URL client for a ``link`` row (no database) ──────────────────────────


def test_the_chat_filters_leave_out_a_link_row() -> None:
    from orchestrator import _tool_injection as ti

    link = _stored()
    url_row = _stored(name="docs", transport="http-sse", url=URL_A)
    assert ti._row_may_attach(link, "probe", None) is False
    assert ti._oauth_wanted("probe", True, None)(link) is False
    assert [s.name for s in ti._maf_servers([link, url_row], None)] == ["docs"]
    # A ``link`` row that some day carried a URL is still not a URL server.
    assert ti._row_may_attach(_stored(url=URL_A), "probe", None) is False


async def test_the_guard_refuses_an_empty_url_before_any_lookup(monkeypatch) -> None:
    from gateway import outbound_guard

    looked: list[str] = []
    monkeypatch.setattr(outbound_guard, "_resolve", lambda h, _p: looked.append(h) or [])
    with pytest.raises(outbound_guard.OutboundRefused):
        await outbound_guard.check_mcp_url("")
    with pytest.raises(outbound_guard.OutboundRefused):
        await outbound_guard.mcp_client("")
    assert looked == []


async def test_a_url_client_always_goes_through_check_mcp_url(monkeypatch) -> None:
    from gateway import outbound_guard

    seen: list[str] = []
    real = outbound_guard.check_mcp_url

    async def _spy(url: str) -> Any:
        seen.append(url)
        return await real(url)

    monkeypatch.setattr(outbound_guard, "check_mcp_url", _spy)
    monkeypatch.setattr(outbound_guard, "_resolve", lambda _h, _p: ["93.184.216.34"])
    monkeypatch.setattr(outbound_guard, "_is_local_address", lambda _a: False)
    client = await outbound_guard.mcp_client(URL_A)
    await client.aclose()
    assert seen == [URL_A]


async def test_the_studio_client_refuses_a_link_row_with_no_request(monkeypatch) -> None:
    from gateway import outbound_guard
    from gateway.connections import mcp_tools

    looked: list[str] = []
    monkeypatch.setattr(outbound_guard, "_resolve", lambda h, _p: looked.append(h) or [])

    async def _never(_client: Any, _url: str) -> Any:
        raise AssertionError("a link row reached a session")

    with pytest.raises(outbound_guard.OutboundRefused):
        await mcp_tools._pinned(_stored(), _never, total=1024)
    assert looked == []


@pytest.mark.parametrize("rel", [
    "apps/services/orchestrator/orchestrator/_maf_mcp.py",
    "apps/services/gateway/gateway/connections/mcp_tools.py",
])
def test_the_two_mcp_clients_build_no_client_of_their_own(rel: str) -> None:
    """The chat and Studio get each client from ``outbound_guard.mcp_client``,
    so no third path can skip ``check_mcp_url`` (§3.8.3, "the one branch")."""
    tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    built = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == "AsyncClient"]
    assert built == [], f"{rel} builds an httpx client at lines {built}"
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == "mcp_client"]
    assert calls, f"{rel} no longer calls outbound_guard.mcp_client"


# ── R8: the store writer, two orgs, the app role ────────────────────────────


async def _approve(org: str, name: str, *, label: str = "") -> Any:
    from acb_common.db import tenant_session
    from gateway.connections import mcp

    async with tenant_session(org) as db:
        return await mcp.save_link(db, org, name=name, connected_by=ADMIN_A,
                                   connector=CONNECTOR, label=label)


async def _set_status(org: str, name: str, status: str) -> None:
    from acb_common.db import tenant_session
    from gateway.connections import mcp, store

    async with tenant_session(org) as db:
        conn = await store.get(db, org, mcp.provider_for(name), mcp.OWNING_APP)
        assert conn is not None
        await store.set_status(db, org, conn.id, status, None)


def _whole(p: Any, org: str, name: str) -> str:
    return str(_registry(p, org)[name]["whole"])


@_DB_GATE
async def test_r8_save_link_writes_the_row_of_3_8_3_in_org_a_only(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    name = _name("shape")
    conn = await _approve(ns.org_a, name, label="Tally Pune")

    row = _registry(ns, ns.org_a)[name]
    meta = dict(row["provider_meta"])
    assert meta["transport"] == "link"
    assert "url" not in meta
    assert meta["connector"] == CONNECTOR
    assert meta["read_only_key"] is True and meta["always_confirm"] is False
    assert meta["agent_scope"] == ["*"] and meta["label"] == "Tally Pune"
    assert row["credentials_encrypted"] is None
    assert row["status"] == "needs_reconnect"
    assert (row["owning_app"], row["scope_kind"], row["member_email"]) == (
        "integrations", "org", None)
    assert row["connected_by"] == ADMIN_A
    assert str(conn.id) in row["whole"]
    assert name not in _registry(ns, ns.org_b)


@_DB_GATE
async def test_r8_save_link_refuses_a_url_row_and_leaves_it(ns) -> None:  # noqa: F811
    from gateway.connections import mcp

    name = _name("taken")
    await mcp.save(ns.org_a, name=name, url=URL_A, headers={"Authorization": SENTINEL},
                   connected_by="r8")
    before = _whole(ns, ns.org_a, name)
    with pytest.raises(mcp.LinkNameTaken):
        await _approve(ns.org_a, name)
    assert _whole(ns, ns.org_a, name) == before


@_DB_GATE
async def test_r8_save_link_refuses_a_name_that_only_an_old_row_holds(ns) -> None:  # noqa: F811
    """The writer moves an old ``mcp_servers`` row first, so the old URL server
    is a URL row of the name, and the approval cannot take it."""
    from gateway.connections import mcp

    name = _name("old")
    _seed_legacy(ns, ns.org_a, name)
    with pytest.raises(mcp.LinkNameTaken):
        await _approve(ns.org_a, name)
    assert name not in _registry(ns, ns.org_a), "the refusal rolled back the move"


@_DB_GATE
async def test_r8_a_replace_keeps_the_id_and_drops_a_blob(ns) -> None:  # noqa: F811
    name = _name("again")
    first = await _approve(ns.org_a, name)
    with ns.admin_engine.begin() as c:  # a blob that no writer of a link row puts
        c.execute(text(
            "UPDATE integration_connections SET credentials_encrypted = 'stale' "
            "WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
            {"o": ns.org_a, "p": f"mcp:{name}"})
    second = await _approve(ns.org_a, name, label="renamed")
    assert str(second.id) == str(first.id)
    row = _registry(ns, ns.org_a)[name]
    assert row["credentials_encrypted"] is None
    assert row["provider_meta"]["label"] == "renamed"


@_DB_GATE
async def test_r8_a_url_register_over_a_link_row_answers_409(ns, app_engine) -> None:  # noqa: F811
    from gateway.connections import mcp

    _assert_non_priv(app_engine)
    name = _name("clash")
    await _approve(ns.org_a, name)
    before = _whole(ns, ns.org_a, name)

    res = await _call(_user(ADMIN_A, ns.org_a), "POST", "/integrations/mcp", {
        "name": name, "transport": "http-sse", "url": URL_A,
        "headers": {"Authorization": SENTINEL}})
    assert res.status_code == 409, res.text
    assert "local connector" in res.json()["detail"]
    assert SENTINEL not in res.text
    with pytest.raises(mcp.LinkRowConflict):
        await mcp.save(ns.org_a, name=name, url=URL_A, headers={}, connected_by="r8")
    assert _whole(ns, ns.org_a, name) == before

    # Org B holds its own row of the same name, and A's link row is not touched.
    res_b = await _call(_user(ADMIN_B, ns.org_b), "POST", "/integrations/mcp", {
        "name": name, "transport": "http-sse", "url": URL_B, "headers": {}})
    assert res_b.status_code == 201, res_b.text
    assert _registry(ns, ns.org_b)[name]["provider_meta"]["url"] == URL_B
    assert _whole(ns, ns.org_a, name) == before


@_DB_GATE
async def test_r8_a_register_waits_for_an_approval_of_a_new_name(ns) -> None:  # noqa: F811
    """No row yet. The approval holds its transaction, and the register waits on
    the name lock. Without the lock the register sees no row, and its upsert
    turns the link row into a URL row after the approval commits."""
    from acb_common.db import tenant_session
    from gateway.connections import mcp

    name = _name("race1")
    async with tenant_session(ns.org_a) as db:
        await mcp.save_link(db, ns.org_a, name=name, connected_by=ADMIN_A, connector=CONNECTOR)
        register = asyncio.create_task(
            mcp.save(ns.org_a, name=name, url=URL_A, headers={}, connected_by="r8"))
        await asyncio.sleep(0.5)
        assert not register.done(), "the register did not wait for the approval"
    with pytest.raises(mcp.LinkRowConflict):
        await register
    meta = _registry(ns, ns.org_a)[name]["provider_meta"]
    assert meta["transport"] == "link" and "url" not in meta


@_DB_GATE
async def test_r8_an_approval_waits_for_a_register_of_a_new_name(ns, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp, store

    name = _name("race2")
    inserted, go_on = asyncio.Event(), asyncio.Event()
    real = store.save_headers

    async def _held(*args: Any, **kwargs: Any) -> Any:
        conn = await real(*args, **kwargs)
        inserted.set()
        await go_on.wait()
        return conn

    monkeypatch.setattr(store, "save_headers", _held)
    register = asyncio.create_task(
        mcp.save(ns.org_a, name=name, url=URL_A, headers={}, connected_by="r8"))
    await asyncio.wait_for(inserted.wait(), 10)
    approve = asyncio.create_task(_approve(ns.org_a, name))
    await asyncio.sleep(0.5)
    assert not approve.done(), "the approval did not wait for the register"
    go_on.set()
    await register
    with pytest.raises(mcp.LinkNameTaken):
        await approve
    assert _registry(ns, ns.org_a)[name]["provider_meta"]["url"] == URL_A


@_DB_GATE
async def test_r8_a_register_and_an_approval_at_one_time_give_one_row_of_one_kind(ns) -> None:  # noqa: F811
    from gateway.connections import mcp

    for _ in range(4):
        name = _name("race3")
        got = await asyncio.gather(
            mcp.save(ns.org_a, name=name, url=URL_A, headers={}, connected_by="r8"),
            _approve(ns.org_a, name), return_exceptions=True)
        refused = [g for g in got if isinstance(g, mcp.LinkRowConflict | mcp.LinkNameTaken)]
        assert len(refused) == 1, got
        rows = [n for n in _registry(ns, ns.org_a) if n == name]
        assert rows == [name]
        meta = _registry(ns, ns.org_a)[name]["provider_meta"]
        if isinstance(refused[0], mcp.LinkRowConflict):
            assert meta["transport"] == "link" and "url" not in meta
        else:
            assert meta["url"] == URL_A and meta["transport"] == "http-sse"


# ── R8: each reader of a ``link`` row fails closed ──────────────────────────


@pytest.fixture
def no_request(monkeypatch) -> list[str]:
    """Each URL that reaches the guard, and each host that it looks up."""
    from gateway import outbound_guard

    seen: list[str] = []
    real = outbound_guard.check_mcp_url

    async def _spy(url: str) -> Any:
        seen.append(f"check:{url}")
        return await real(url)

    monkeypatch.setattr(outbound_guard, "check_mcp_url", _spy)
    monkeypatch.setattr(outbound_guard, "_resolve",
                        lambda h, _p: seen.append(f"resolve:{h}") or ["93.184.216.34"])
    return seen


@_DB_GATE
async def test_r8_the_console_lists_a_link_row_with_no_url(ns) -> None:  # noqa: F811
    name = _name("list")
    await _approve(ns.org_a, name)
    admin = _user(ADMIN_A, ns.org_a)

    res = await _call(admin, "GET", "/integrations/mcp")
    assert res.status_code == 200, res.text
    row = next(r for r in res.json() if r["name"] == name)
    assert (row["transport"], row["url"], row["header_names"]) == ("link", "", [])

    res = await _call(admin, "GET", "/integrations/connections")
    assert res.status_code == 200, res.text
    found = [r for r in res.json()["connections"] if r["id"] == f"mcp:{name}"]
    assert len(found) == 1
    assert "host" not in found[0]["detail"] and found[0]["can_connect"] is False


@_DB_GATE
async def test_r8_the_patch_keeps_a_link_row_a_link_row(ns) -> None:  # noqa: F811
    name = _name("patch")
    await _approve(ns.org_a, name)
    admin = _user(ADMIN_A, ns.org_a)

    res = await _call(admin, "PATCH", f"/integrations/mcp/{name}", {"description": "Books"})
    assert res.status_code == 200, res.text
    before = _whole(ns, ns.org_a, name)
    # The read-only key is on, so "always confirm" on too is the 422 of item 32.
    res = await _call(admin, "PATCH", f"/integrations/mcp/{name}", {"always_confirm": True})
    assert res.status_code == 422, res.text
    assert _whole(ns, ns.org_a, name) == before
    meta = _registry(ns, ns.org_a)[name]["provider_meta"]
    assert meta["transport"] == "link" and "url" not in meta
    assert meta["description"] == "Books"


@_DB_GATE
async def test_r8_the_test_button_sends_nothing_for_a_link_row(ns, no_request) -> None:  # noqa: F811
    name = _name("test")
    await _approve(ns.org_a, name)
    for status in ("needs_reconnect", "connected"):
        await _set_status(ns.org_a, name, status)
        res = await _call(_user(ADMIN_A, ns.org_a), "POST", f"/integrations/mcp/{name}/test")
        assert res.status_code == 200, res.text
        assert res.json() == {"ok": False, "tools": None, "error": "no_url"}
    assert no_request == []


@_DB_GATE
async def test_r8_the_studio_refresh_sends_nothing_for_a_link_row(ns, monkeypatch, no_request) -> None:  # noqa: F811
    from acb_auth import UserContext, UserRole, build_access
    from acb_common import get_settings
    from acb_common.tenant_redis import TenantRedis
    from fastapi import HTTPException
    from gateway.connections import mcp_tools
    from gateway.routes.studio import actions

    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(mcp_tools, "_redis", lambda: TenantRedis(RawRedis()))
    name = _name("studio")
    await _approve(ns.org_a, name)
    member = UserContext(email="m@lnk1a-r8.test", role=UserRole.EMPLOYEE,
                         access=build_access(["feature:studio", "integrations:use:*"]),
                         organization_id=ns.org_a)

    async def _refresh() -> Any:
        token = bind_tenant(ns.org_a)
        try:
            return await actions.refresh_mcp_tools(name, member)
        except HTTPException as exc:
            return exc.status_code, exc.detail
        finally:
            release_tenant(token)

    # As written: ``needs_reconnect``, so the row is not a connected server.
    assert (await _refresh())[0] == 403
    # After a poll (LNK-2) it is ``connected``. The guard refuses the empty
    # URL before a lookup, and the answer names no URL.
    await _set_status(ns.org_a, name, "connected")
    code, detail = await _refresh()
    assert code == 502 and detail["code"] == "mcp_refused"
    assert "http" not in str(detail)
    assert no_request == ["check:"]


@_DB_GATE
async def test_r8_a_run_gets_the_url_row_and_never_the_link_row(ns, monkeypatch, no_request) -> None:  # noqa: F811
    from agent_framework import MCPStreamableHTTPTool
    from gateway.connections import mcp

    set_flag(monkeypatch, "*")

    async def _connect(self: Any, *, reset: bool = False) -> None:
        return None

    async def _close(self: Any) -> None:
        return None

    monkeypatch.setattr(MCPStreamableHTTPTool, "connect", _connect)
    monkeypatch.setattr(MCPStreamableHTTPTool, "close", _close)
    link, url_name = _name("run-link"), _name("run-url")
    await _approve(ns.org_a, link)
    await _set_status(ns.org_a, link, "connected")
    await mcp.save(ns.org_a, name=url_name, url=URL_A, headers={}, connected_by="r8")

    agent = await _inject(ns.org_a)
    assert [t.name for t in agent.mcp_tools] == [url_name]
    # The URL row went through the guard. The link row never reached it.
    assert [s for s in no_request if s.startswith("check:")] == [f"check:{URL_A}"]


@_DB_GATE
async def test_r8_the_401_marks_leave_a_link_row(ns) -> None:  # noqa: F811
    from gateway.connections import mcp

    name = _name("mark")
    await _approve(ns.org_a, name)
    await _set_status(ns.org_a, name, "connected")
    before = _whole(ns, ns.org_a, name)
    assert await mcp.mark_unauthorized(
        ns.org_a, name, {"Authorization": "Bearer x"}, refreshed=True) == mcp.MARK_UNCHANGED
    assert await mcp.mark_needs_signin(ns.org_a, name, "") == mcp.MARK_UNCHANGED
    assert _whole(ns, ns.org_a, name) == before


@_DB_GATE
async def test_r8_an_old_row_of_the_same_name_never_moves_over_a_link_row(ns) -> None:  # noqa: F811
    from gateway.connections import mcp

    name = _name("move")
    await _approve(ns.org_a, name)
    _seed_legacy(ns, ns.org_a, name)
    before = _whole(ns, ns.org_a, name)
    await mcp.list_servers(ns.org_a)
    assert _whole(ns, ns.org_a, name) == before


@_DB_GATE
async def test_r8_disconnect_removes_a_link_row_and_writes_no_url_row(ns) -> None:  # noqa: F811
    """Today Disconnect of an MCP row deletes it (``mcp.remove``). §3.8.6 asks
    for ``disconnected`` and a revoke of the credential: LNK-2 owns that."""
    name = _name("gone")
    await _approve(ns.org_a, name)
    res = await _call(_user(ADMIN_A, ns.org_a), "POST",
                      f"/integrations/connections/mcp:{name}/disconnect")
    assert res.status_code == 200, res.text
    assert name not in _registry(ns, ns.org_a)


@_DB_GATE
async def test_r8_oauth_cannot_start_or_finish_on_a_link_row(ns, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import mcp
    from gateway.routes import integrations_mcp_oauth as routes

    f.configure(monkeypatch, keep_key=True)
    world = f.install(monkeypatch, f.World())
    admin = f.user(ADMIN_A, ns.org_a)

    name = _name("oauth")
    await _approve(ns.org_a, name)
    res = await f.call(admin, "POST", f"/integrations/mcp/{name}/oauth/start")
    assert (res.status_code, res.json()["detail"]) == (404, "no_server")

    # A consent that began on a URL row, which became a link row in the wait.
    other = _name("oauth-swap")
    await mcp.save(ns.org_a, name=other, url=f.MCP_URL, headers={}, connected_by="r8")
    _, code, state = await f.start_and_consent(admin, world, other)
    assert await mcp.remove(ns.org_a, other)
    await _approve(ns.org_a, other)
    before = _whole(ns, ns.org_a, other)
    done = await f.finish(admin, code, state, iss=f.ISSUER)
    assert done.status_code == 302
    assert done.headers["location"] == f"{routes.RETURN_FAILED}server_gone"
    assert _whole(ns, ns.org_a, other) == before
    assert "auth" not in _registry(ns, ns.org_a)[other]["provider_meta"]

