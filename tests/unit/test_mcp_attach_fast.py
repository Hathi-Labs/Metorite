"""Task 6410 (Aroh chat speed): the ``tools/list`` cache of the MCP attach.

On aroh.si the ``mcp`` lap of ``executor.setup_steps_ms`` took 2.0 to 4.1 s in
8 of 17 chat runs. Each run built a new client and sent four MCP requests, one
after another: ``initialize``, ``notifications/initialized``, a ``ping`` and
``tools/list``. With ``MCP_LIST_CACHE_ORGS`` on, a later run of the same org
and the same server config takes the cached list. It sends the first two only,
and the SDK does not wait for the answer of the notification. So the connect
waits for ``initialize`` alone.

Each server is an in-process ``httpx.MockTransport`` under the REAL pinned
client and the REAL ``MCPStreamableHTTPTool``, as in
``test_maf_mcp_connect_retry.py``. No fence reads a wall clock: each request
adds its scripted delay to a sum, and the sum is the time of the lap.

| Row | Acceptance | Fence |
|---|---|---|
| F1 | Flag off: the path of main, four requests each run, no cache read | ``test_flag_off_keeps_the_path_of_main`` |
| F2 | Flag on: a second run sends two requests and costs half the delay | ``test_flag_on_a_second_run_takes_the_cached_list`` |
| F3 | The key holds the org: org B never gets the list of org A | ``test_org_b_never_gets_the_list_of_org_a`` |
| F4 | The Metorite default is empty | ``test_the_metorite_default_is_empty`` |
| F5 | A skill pin, a new header and a stale entry read the live list | ``test_a_skill_pin_reads_the_live_list``, ``test_a_new_header_is_a_new_entry``, ``test_a_stale_entry_reads_the_live_list`` |
"""
from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
import structlog

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("mcp", reason="mcp not installed")

from acb_common import get_settings
from gateway import outbound_guard
from orchestrator import _maf_mcp

from tests.unit._maf_mcp_fakes import native_agent

ORG_A = "aaaaaaaa-0000-0000-0000-00000000a410"
ORG_B = "bbbbbbbb-0000-0000-0000-00000000b410"
#: The scripted delay of each MCP request, in seconds. Nothing sleeps.
DELAY_S = 0.5
#: The four requests of a connect with no cache, in order.
LIVE = ["initialize", "notifications/initialized", "ping", "tools/list"]
#: The two requests of a connect that takes the cached list.
CACHED = ["initialize", "notifications/initialized"]


class _Server:
    """One MCP server behind a mock transport. ``tools`` is what it lists now."""

    def __init__(self, tools: list[str]) -> None:
        self.tools = tools
        self.posts: list[str] = []
        self.delay_s = 0.0

    def take(self) -> tuple[list[str], float]:
        """The POST methods and the summed delay since the last take."""
        posts, delay = self.posts, self.delay_s
        self.posts, self.delay_s = [], 0.0
        return posts, delay

    async def handle(self, request: httpx.Request) -> httpx.Response:
        sid = {"mcp-session-id": "s-1"}
        if request.method == "DELETE":
            return httpx.Response(204)
        if request.method == "GET":
            return httpx.Response(405)
        body = json.loads(request.content or b"{}")
        rid, method = body.get("id"), body.get("method")
        self.posts.append(str(method))
        self.delay_s += DELAY_S
        if method == "initialize":
            return httpx.Response(200, headers=sid, json={"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": body["params"]["protocolVersion"],
                "capabilities": {"tools": {}}, "serverInfo": {"name": "probe", "version": "1"}}})
        if rid is None:
            return httpx.Response(202, headers=sid)
        if method == "tools/list":
            tools = [{"name": n, "inputSchema": {"type": "object"}} for n in self.tools]
            return httpx.Response(200, headers=sid, json={
                "jsonrpc": "2.0", "id": rid, "result": {"tools": tools}})
        return httpx.Response(200, headers=sid, json={"jsonrpc": "2.0", "id": rid, "result": {}})

    def install(self, monkeypatch: pytest.MonkeyPatch) -> _Server:
        async def _check(url: str) -> outbound_guard.Target:
            parsed = httpx.URL(url)
            return outbound_guard.Target(url=parsed, host=parsed.host, ip="93.184.216.34")

        monkeypatch.setattr(outbound_guard, "check_url", _check)
        monkeypatch.setattr(outbound_guard, "_mcp_inner_transport",
                            lambda: httpx.MockTransport(self.handle))
        return self


def _cache_on(monkeypatch: pytest.MonkeyPatch, value: str = "*") -> None:
    monkeypatch.setattr(get_settings(), "mcp_list_cache_orgs", value, raising=False)


def _server(**kw: Any) -> _maf_mcp.McpServer:
    return _maf_mcp.McpServer(name="zoho", url="https://zoho.example.com/mcp",
                              connection_id="conn-1", **kw)


async def _attach(org: str, server: _maf_mcp.McpServer | None = None,
                  **kw: Any) -> tuple[list[str], list[str]]:
    """One run: the names that attached and the local functions of the server."""
    opened: list[Any] = []
    names = await _maf_mcp.attach_mcp_tools(native_agent(), [server or _server()], opened,
                                            organization_id=org, **kw)
    try:
        functions = sorted(f.name for tool, _c in opened for f in tool._functions)
    finally:
        await _maf_mcp.close_mcp_tools(opened)
    return names, functions


@pytest.fixture(autouse=True)
def _empty_cache(monkeypatch):
    monkeypatch.setattr(_maf_mcp, "_LIST_CACHE", {})


# ── F4: the default ─────────────────────────────────────────────────────────


def test_the_metorite_default_is_empty(monkeypatch):
    from acb_common.flag_registry import FlagRegistry

    assert FlagRegistry.model_fields["mcp_list_cache_orgs"].default == ""
    _cache_on(monkeypatch, "")
    assert _maf_mcp.list_cache_orgs() == frozenset()
    assert not _maf_mcp.list_cache_org_allowed(ORG_A)
    _cache_on(monkeypatch, f" {ORG_A.upper()} , other")
    assert _maf_mcp.list_cache_org_allowed(ORG_A)
    assert not _maf_mcp.list_cache_org_allowed(ORG_B)
    _cache_on(monkeypatch, "*")
    assert _maf_mcp.list_cache_org_allowed(ORG_B)
    assert not _maf_mcp.list_cache_org_allowed(None)
    assert not _maf_mcp.list_cache_org_allowed("")


# ── F1: flag off ────────────────────────────────────────────────────────────


async def test_flag_off_keeps_the_path_of_main(monkeypatch):
    _cache_on(monkeypatch, "")
    srv = _Server(["search"]).install(monkeypatch)
    calls: list[dict[str, Any]] = []
    real = _maf_mcp._connect_server

    async def _spy(*args: Any, **kwargs: Any) -> Any:
        calls.append(dict(kwargs))
        return await real(*args, **kwargs)

    def _no_read(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the flag is off: nothing reads the cache")

    monkeypatch.setattr(_maf_mcp, "_connect_server", _spy)
    monkeypatch.setattr(_maf_mcp, "_list_cache_get", _no_read)
    monkeypatch.setattr(_maf_mcp, "_list_cache_key", _no_read)
    with structlog.testing.capture_logs() as logs:
        for _ in range(2):
            assert await _attach(ORG_A) == (["zoho"], ["zoho_search"])
            posts, delay = srv.take()
            assert posts == LIVE
            assert delay == pytest.approx(4 * DELAY_S)
    # The call of main: no cache argument, no cache entry, no cache line.
    assert all("list_cache_org" not in c for c in calls) and len(calls) == 2
    assert _maf_mcp._LIST_CACHE == {}
    assert not [e for e in logs if e["event"] == "mcp.list_cache"]


# ── F2: flag on ─────────────────────────────────────────────────────────────


async def test_flag_on_a_second_run_takes_the_cached_list(monkeypatch):
    _cache_on(monkeypatch)
    srv = _Server(["search", "create"]).install(monkeypatch)
    with structlog.testing.capture_logs() as logs:
        first = await _attach(ORG_A)
        posts_1, delay_1 = srv.take()
        second = await _attach(ORG_A)
        posts_2, delay_2 = srv.take()
    assert first == second == (["zoho"], ["zoho_create", "zoho_search"])
    assert posts_1 == LIVE and posts_2 == CACHED
    # Two requests of four reach the server. The real client does not wait for
    # the notification, so the lap waits for ``initialize`` alone.
    assert delay_2 == pytest.approx(delay_1 / 2)
    lines = [e for e in logs if e["event"] == "mcp.list_cache"]
    assert [(e["name"], e["hit"], e["connected"]) for e in lines] == [
        ("zoho", False, True), ("zoho", True, True)]


async def test_a_reload_after_the_hit_reads_the_live_list(monkeypatch):
    """Only the first load of a tool takes the cache. A later list, such as a
    reload for ``tools/list_changed``, goes to the server."""
    _cache_on(monkeypatch)
    srv = _Server(["search"]).install(monkeypatch)
    await _attach(ORG_A)
    srv.take()
    srv.tools = ["search", "export"]
    opened: list[Any] = []
    await _maf_mcp.attach_mcp_tools(native_agent(), [_server()], opened, organization_id=ORG_A)
    try:
        tool = opened[0][0]
        assert srv.take()[0] == CACHED
        await tool.load_tools()
        assert srv.take()[0] == ["ping", "tools/list"]
        assert sorted(f.name for f in tool._functions) == ["zoho_export", "zoho_search"]
    finally:
        await _maf_mcp.close_mcp_tools(opened)


# ── F3: the org ─────────────────────────────────────────────────────────────


async def test_org_b_never_gets_the_list_of_org_a(monkeypatch):
    """The same URL, the same headers and the same name: org B still reads
    its own live list, and org A keeps its own entry."""
    _cache_on(monkeypatch)
    srv = _Server(["a_only"]).install(monkeypatch)
    assert await _attach(ORG_A) == (["zoho"], ["zoho_a_only"])
    srv.take()
    srv.tools = ["b_only"]
    assert await _attach(ORG_B) == (["zoho"], ["zoho_b_only"])
    assert srv.take()[0] == LIVE
    assert await _attach(ORG_A) == (["zoho"], ["zoho_a_only"])
    assert srv.take()[0] == CACHED
    assert {key[0] for key in _maf_mcp._LIST_CACHE} == {ORG_A, ORG_B}


def test_the_key_always_holds_the_org():
    server = _server(headers={"Authorization": "Bearer one"})
    key = _maf_mcp._list_cache_key(ORG_A.upper(), server)
    assert key is not None and key[0] == ORG_A and key[1:3] == ("conn-1", "zoho")
    assert _maf_mcp._list_cache_key(ORG_B, server) != key
    assert _maf_mcp._list_cache_key(None, server) is None
    assert _maf_mcp._list_cache_key(" ", server) is None
    # The digest is a hash: no header value is in the key.
    assert "one" not in repr(key)


# ── F5: the live list ───────────────────────────────────────────────────────


async def test_a_skill_pin_reads_the_live_list(monkeypatch):
    _cache_on(monkeypatch)
    srv = _Server(["search"]).install(monkeypatch)
    pins = {"zoho": {"zoho_search": _maf_mcp.SkillPin(
        server="zoho", local="zoho_search", tool="search", approved=None)}}
    for _ in range(2):
        await _attach(ORG_A, skill_pins=pins)
        assert srv.take()[0] == LIVE
    assert _maf_mcp._LIST_CACHE == {}


async def test_a_new_header_is_a_new_entry(monkeypatch):
    _cache_on(monkeypatch)
    srv = _Server(["search"]).install(monkeypatch)
    await _attach(ORG_A, _server(headers={"Authorization": "Bearer one"}))
    srv.take()
    await _attach(ORG_A, _server(headers={"Authorization": "Bearer two"}))
    assert srv.take()[0] == LIVE


async def test_a_stale_entry_reads_the_live_list(monkeypatch):
    _cache_on(monkeypatch)
    srv = _Server(["search"]).install(monkeypatch)
    await _attach(ORG_A)
    srv.take()
    monkeypatch.setattr(_maf_mcp, "LIST_CACHE_TTL_S", 0.0)
    await _attach(ORG_A)
    assert srv.take()[0] == LIVE
