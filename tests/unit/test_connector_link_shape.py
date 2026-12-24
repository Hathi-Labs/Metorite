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


def test_the_chat_filters_leave_out_a_link_row_with_no_grant_check() -> None:
    """LNK-3b: the chat filters take a ``link`` row with no URL, and only
    with a verified member and a grant check (rule c). A run with no grant
    check (``None``) keeps it out, and OAuth never refreshes it.
    ``test_connector_link_injection.py`` holds the member cases."""
    from orchestrator import _tool_injection as ti

    link = _stored()
    url_row = _stored(name="docs", transport="http-sse", url=URL_A)
    assert ti._row_may_attach(link, "probe", None) is False
    assert ti._oauth_wanted("probe", True, None)(link) is False
    assert ti._oauth_wanted("probe", True, lambda _s: True)(link) is False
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


async def test_the_studio_client_sends_a_link_row_to_the_link_only(monkeypatch) -> None:
    """LNK-3b: Studio takes its client from ``client_for``. A ``link`` row
    with no connection is refused, and a ``link`` row of an org on the flag
    gets the link transport at the link URL. Neither looks a host up."""
    from acb_common import get_settings
    from gateway import outbound_guard
    from gateway.connections import link_transport, mcp_tools

    looked: list[str] = []
    monkeypatch.setattr(outbound_guard, "_resolve", lambda h, _p: looked.append(h) or [])

    async def _never(_client: Any, _url: str) -> Any:
        raise AssertionError("a link row with no connection reached a session")

    with pytest.raises(outbound_guard.OutboundRefused):
        await mcp_tools._pinned(_stored(), _never, total=1024)

    org, conn = str(uuid.uuid4()), str(uuid.uuid4())
    monkeypatch.setattr(get_settings(), "link_connector_orgs", org, raising=False)
    seen: list[Any] = []

    async def _work(client: Any, url: str) -> Any:
        seen.append((link_transport.describe(client), url))
        return "ok"

    row = _stored(url=URL_A, connection_id=conn, organization_id=org)
    assert await mcp_tools._pinned(row, _work, total=1024) == "ok"
    assert seen == [((org, conn), link_transport.LINK_URL)]
    assert looked == []


@pytest.mark.parametrize("rel", [
    "apps/services/orchestrator/orchestrator/_maf_mcp.py",
    "apps/services/gateway/gateway/connections/mcp_tools.py",
])
def test_the_two_mcp_clients_build_no_client_of_their_own(rel: str) -> None:
    """The chat and Studio get each client from ``outbound_guard.client_for``,
    the one branch (§3.8.3, LNK-3b). It gives a URL row ``mcp_client``, so no
    third path can skip ``check_mcp_url``. Neither file calls ``mcp_client``
    itself, or builds an ``httpx`` client."""
    tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    built = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == "AsyncClient"]
    assert built == [], f"{rel} builds an httpx client at lines {built}"
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == "client_for"]
    assert len(calls) == 1, f"{rel} calls outbound_guard.client_for {len(calls)} times"
    direct = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call)
              and isinstance(n.func, ast.Attribute) and n.func.attr == "mcp_client"]
    assert direct == [], f"{rel} calls mcp_client itself at lines {direct}"


@pytest.mark.parametrize(("stored", "link"), [
    ("link", True), (" LINK ", True), ("Link\n", True),
    ("links", False), ("http-sse", False), ("", False), (None, False),
])
def test_is_link_ignores_case_and_spaces_only(stored: Any, link: bool) -> None:
    from gateway.connections import mcp, store

    conn = store.Connection(
        id=str(uuid.uuid4()), organization_id=str(uuid.uuid4()), provider="mcp:tally",
        owning_app="integrations", scope_kind="org", member_email=None, status="connected",
        provider_meta={"transport": stored}, scopes=(), connected_by=None,
        last_sync_at=None, last_error=None, created_at=None, updated_at=None)
    assert mcp._is_link(conn) is link


# ── Only the approval writes a ``link`` row (AST, no database) ──────────────

#: The production files that may call ``mcp.save_link``. LNK-2 (task 3659)
#: adds the approve route of the pairing, the one caller (§3.8.7 rule a).
SAVE_LINK_CALLERS: frozenset[str] = frozenset({
    "apps/services/gateway/gateway/routes/integrations_connectors.py",
})
#: The one file that may put the transport ``link`` into a row.
LINK_WRITER = "apps/services/gateway/gateway/connections/mcp.py"


def _production_files(word: str) -> list[tuple[str, str]]:
    """(path, source) of each production Python file that holds *word*."""
    out: list[tuple[str, str]] = []
    for top in ("apps", "packages", "scripts"):
        for path in sorted((ROOT / top).rglob("*.py")):
            rel = path.relative_to(ROOT).as_posix()
            if ("/tests/" in rel or path.name.startswith("test_") or "/node_modules/" in rel
                    or "/.venv/" in rel):
                continue
            src = path.read_text(encoding="utf-8", errors="replace")
            if word in src:
                out.append((rel, src))
    return out


def _save_link_calls(src: str) -> list[int]:
    """The lines of each call of ``save_link``, by name or as an attribute."""
    return [n.lineno for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call) and (
        (isinstance(n.func, ast.Attribute) and n.func.attr == "save_link")
        or (isinstance(n.func, ast.Name) and n.func.id == "save_link"))]


def _is_link_value(node: ast.AST | None) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value.strip().lower() == "link"
    name = node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")
    return name == "LINK_TRANSPORT"


def _link_writes(src: str) -> list[int]:
    """The lines that put the transport ``link`` into a mapping: a dict key, a
    ``transport=`` keyword, or ``meta["transport"] = ...``. A compare that reads
    a row, such as ``srv.transport == "link"``, is not a write."""
    found: list[int] = []
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Dict):
            found += [n.lineno for k, v in zip(n.keys, n.values, strict=True)
                      if isinstance(k, ast.Constant) and k.value == "transport"
                      and _is_link_value(v)]
        elif isinstance(n, ast.keyword) and n.arg == "transport" and _is_link_value(n.value):
            found.append(n.value.lineno)
        elif isinstance(n, ast.Assign) and _is_link_value(n.value):
            found += [n.lineno for t in n.targets if isinstance(t, ast.Subscript)
                      and isinstance(t.slice, ast.Constant) and t.slice.value == "transport"]
    return found


def _save_link_refs(src: str) -> list[int]:
    """The lines of each reference to ``save_link`` that could reach it: a
    call, a bare attribute (``f = mcp.save_link``), a name, an import of it
    under any alias, and the literal ``"save_link"`` (``getattr``). A text
    that only mentions it, such as a docstring, is not a reference.

    ⚠️ A heuristic of the common shapes (LNK-2). A name built at run time,
    such as ``"save" + "_link"``, passes it. The review reads each new caller.
    """
    found: list[int] = []
    for n in ast.walk(ast.parse(src)):
        attribute = isinstance(n, ast.Attribute) and n.attr == "save_link"
        name = isinstance(n, ast.Name) and n.id == "save_link"
        imported = isinstance(n, ast.ImportFrom) and any(a.name == "save_link" for a in n.names)
        literal = isinstance(n, ast.Constant) and n.value == "save_link"
        if attribute or name or imported or literal:
            found.append(n.lineno)
    return found


def test_only_the_allowed_files_call_save_link() -> None:
    calls = {rel: lines for rel, src in _production_files("save_link")
             if (lines := _save_link_refs(src)) and rel not in SAVE_LINK_CALLERS
             and rel != LINK_WRITER}
    assert calls == {}, f"save_link has a caller off the allow list: {calls}"


def test_the_writer_itself_never_hands_save_link_on() -> None:
    """The defining module names ``save_link`` only in its ``def``, so no
    alias of it leaves the module."""
    src = (ROOT / LINK_WRITER).read_text(encoding="utf-8")
    assert _save_link_refs(src) == []


def test_each_allowed_caller_still_calls_save_link() -> None:
    """A stale allow entry is a hole for the next file of that name."""
    for rel in SAVE_LINK_CALLERS:
        assert _save_link_calls((ROOT / rel).read_text(encoding="utf-8")), rel


@pytest.mark.parametrize("planted", [
    "from gateway.connections.mcp import save_link as write_link\nawait write_link(db, org)",
    "from gateway.connections import mcp as m\nwrite = m.save_link",
    "import gateway.connections.mcp\nwrite = gateway.connections.mcp.save_link",
    "write = getattr(mcp, 'save_link')",
    "write = vars(mcp)['save_link']",
])
def test_the_save_link_fence_sees_an_alias_or_a_bare_reference(planted: str) -> None:
    src = f"async def f():\n    {planted.replace(chr(10), chr(10) + '    ')}\n"
    assert _save_link_refs(src), planted


def test_the_save_link_fence_lets_a_docstring_mention_it() -> None:
    assert _save_link_refs('def f():\n    """Calls :func:`save_link` once."""\n') == []


def test_no_file_but_the_store_writer_puts_link_into_a_row() -> None:
    writes = {rel: lines for rel, src in _production_files("transport")
              if rel != LINK_WRITER and (lines := _link_writes(src))}
    assert writes == {}, f"a file outside {LINK_WRITER} writes the transport link: {writes}"


@pytest.mark.parametrize("planted", [
    "await mcp.save_link(db, org, name='t', connected_by='a', connector={})",
    "from gateway.connections.mcp import save_link\nawait save_link(db, org)",
])
def test_the_save_link_fence_sees_a_planted_call(planted: str) -> None:
    assert _save_link_calls(f"async def f():\n    {planted.replace(chr(10), chr(10) + '    ')}\n")


@pytest.mark.parametrize("planted", [
    "store.save_no_secret(db, org, p, a, provider_meta={'transport': 'link'}, connected_by=x)",
    "store.save_headers(db, org, p, a, {}, provider_meta={'transport': mcp.LINK_TRANSPORT})",
    "meta = dict(old, transport=' Link ')",
    "meta['transport'] = LINK_TRANSPORT",
])
def test_the_link_write_fence_sees_a_planted_write(planted: str) -> None:
    assert _link_writes(planted)


def test_the_link_write_fence_lets_a_reader_compare() -> None:
    assert _link_writes("ok = srv.transport == 'link' or meta.get('transport') == LINK_TRANSPORT") == []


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


def _set_meta(p: Any, org: str, name: str, extra: dict[str, Any]) -> None:
    """Merge *extra* into the row, as the admin. It stands for a key that a
    later writer or an old release left on the row."""
    import json

    with p.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE integration_connections SET provider_meta = provider_meta || "
            "CAST(:m AS jsonb) WHERE organization_id = CAST(:o AS uuid) AND provider = :p"),
            {"o": org, "p": f"mcp:{name}", "m": json.dumps(extra)})


@_DB_GATE
async def test_r8_a_re_pair_keeps_what_an_admin_set(ns) -> None:  # noqa: F811
    """The rule of ``save`` (MCP-NC1 review, F7): a re-pair never turns a stored
    "always confirm" off, and it keeps the description, the scope, the label
    and any other key. It drops a ``url`` and an ``auth`` key."""
    name = _name("repair")
    admin = _user(ADMIN_A, ns.org_a)
    await _approve(ns.org_a, name, label="Tally Pune")
    for body in ({"read_only_key": False}, {"always_confirm": True, "description": "Books"}):
        res = await _call(admin, "PATCH", f"/integrations/mcp/{name}", body)
        assert res.status_code == 200, res.text
    _set_meta(ns, ns.org_a, name, {"agent_scope": ["agent-x"], "csy_note": "kept",
                                   "url": URL_A, "auth": "oauth"})

    from acb_common.db import tenant_session
    from gateway.connections import mcp

    async with tenant_session(ns.org_a) as db:
        await mcp.save_link(db, ns.org_a, name=name, connected_by=ADMIN_A,
                            connector={**CONNECTOR, "machine": "NEW-PC"})
    meta = _registry(ns, ns.org_a)[name]["provider_meta"]
    assert meta["always_confirm"] is True and meta["read_only_key"] is False
    assert meta["description"] == "Books" and meta["agent_scope"] == ["agent-x"]
    assert meta["label"] == "Tally Pune" and meta["csy_note"] == "kept"
    assert "url" not in meta and "auth" not in meta
    assert meta["transport"] == "link" and meta["connector"]["machine"] == "NEW-PC"


@_DB_GATE
async def test_r8_a_re_pair_never_turns_both_switches_on(ns) -> None:  # noqa: F811
    """A damaged row holds both switches true. It reads as "always confirm",
    so the re-pair keeps that and turns the read-only key off."""
    name = _name("both")
    await _approve(ns.org_a, name)
    _set_meta(ns, ns.org_a, name, {"always_confirm": True, "read_only_key": True})
    await _approve(ns.org_a, name)
    meta = _registry(ns, ns.org_a)[name]["provider_meta"]
    assert (meta["always_confirm"], meta["read_only_key"]) == (True, False)


@_DB_GATE
async def test_r8_a_pairing_clears_no_ask_of_a_member(ns, monkeypatch) -> None:  # noqa: F811
    """The row ends ``needs_reconnect``, and the customer may still refuse the
    company name. So a new row and a re-pair delete no ask (WS-STU I8b-1a).
    A URL register in the same org still clears, so the spy is not blind."""
    from acb_common import get_settings
    from gateway.connections import attention, mcp

    cleared: list[str] = []

    async def _spy(_db: Any, _org: str, provider: str) -> int:
        cleared.append(provider)
        return 0

    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "*", raising=False)
    monkeypatch.setattr(attention, "clear_on_connect", _spy)
    name, url_name = _name("asks"), _name("asks-url")
    await _approve(ns.org_a, name)
    await _approve(ns.org_a, name)
    assert cleared == []
    await mcp.save(ns.org_a, name=url_name, url=URL_A, headers={}, connected_by="r8")
    assert cleared == [f"mcp:{url_name}"]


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
        # LNK-4b part (d): the Test of a link row reads the health key and
        # makes no call. This org is off LINK_CONNECTOR_ORGS, so the flag
        # check answers first, for both statuses.
        assert res.json() == {"ok": False, "tools": None, "error": "link_off"}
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
    # ``connected``, but no program polled (and the org is off the flag).
    # LNK-4b part b (§7.4): ``mcp_tools.refresh`` takes the "fresh" filter of
    # ``enabled_meta``, so the row is no connected server of the org. The
    # route answers as for no such server: 403 ``mcp_not_allowed`` (its
    # docstring, and the one answer of the I11a review). Before part b, the
    # 404 came from a later read, and it told a hidden row from no row.
    await _set_status(ns.org_a, name, "connected")
    code, detail = await _refresh()
    assert code == 403
    assert detail["code"] == "mcp_not_allowed"
    assert "http" not in str(detail)
    # The same answer as a server that the org does not hold.
    name = _name("nosuch")
    assert await _refresh() == (code, detail)
    assert no_request == []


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
    # LNK-3b: no program polled the link row (and its org is off the flag),
    # so the run read leaves it out. ``test_connector_link_transport_r8.py``
    # holds a link row that a program polls.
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

