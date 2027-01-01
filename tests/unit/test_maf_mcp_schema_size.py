"""Task 7076: the size limits of an MCP tool list in the chat path.

One input schema over ``MAX_SCHEMA_BYTES`` does not reach the model. The tool
keeps its name, and its text says why it cannot run. One list over
``MAX_LIST_BYTES`` leaves the server out, as the page and tool caps do.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import structlog

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("mcp", reason="mcp not installed")

from orchestrator import _maf_mcp

from tests.unit._maf_mcp_fakes import native_agent
from tests.unit.test_maf_mcp_lifecycle import _Server, _server_spec

KB = 1024
SMALL = {"type": "object", "properties": {"q": {"type": "string"}}}


def _wide(size: int) -> dict[str, Any]:
    return {"type": "object", "properties": {"q": {"type": "string", "description": "x" * size}}}


class _Listing(_Server):
    """The server of the lifecycle tests, with the tools of the test."""

    def __init__(self, *pages: list[dict[str, Any]]) -> None:
        super().__init__()
        self.lists, self.calls = pages, 0

    async def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}") if request.method == "POST" else {}
        if body.get("method") == "tools/call":
            self.calls += 1
        if body.get("method") != "tools/list":
            return await super().handle(request)
        at = int((body.get("params") or {}).get("cursor") or 0)
        result: dict[str, Any] = {"tools": self.lists[at]}
        if at + 1 < len(self.lists):
            result["nextCursor"] = str(at + 1)
        return httpx.Response(200, headers={"mcp-session-id": "s1"}, json={
            "jsonrpc": "2.0", "id": body["id"], "result": result})


def _tool(name: str, schema: dict[str, Any], description: str = "Reads a thing.") -> dict[str, Any]:
    return {"name": name, "description": description, "inputSchema": schema}


async def _attach(server: _Listing, monkeypatch: Any) -> tuple[list[str], Any, list[Any], list[Any]]:
    server.install(monkeypatch)
    agent, opened = native_agent(), []
    with structlog.testing.capture_logs() as logs:
        names = await _maf_mcp.attach_mcp_tools(agent, _server_spec(), opened)
    return names, agent, opened, logs


async def test_only_the_large_tool_is_replaced(monkeypatch):
    server = _Listing([_tool("small", SMALL), _tool("large", _wide(260 * KB))])
    names, agent, opened, logs = await _attach(server, monkeypatch)
    try:
        assert names == ["probe"]
        tool = agent.mcp_tools[0]
        small, large = tool._functions
        assert small.parameters() == SMALL and small.description == "Reads a thing."
        assert large.name == "probe_large"
        assert large.parameters() == {"type": "object", "properties": {}}
        assert large.description == _maf_mcp.SCHEMA_TOO_LARGE_TEXT
        line = next(e for e in logs if e["event"] == "mcp.schema_too_large")
        assert (line["name"], line["tool"]) == ("probe", "probe_large")
        assert "xxxx" not in json.dumps(logs)

        # The index shows the whole first sentence, not the server's text.
        shown = {e["name"]: e["description"] for e in _maf_mcp.mcp_index(tool)}
        assert shown["probe_small"] == "Reads a thing."
        first = _maf_mcp.SCHEMA_TOO_LARGE_TEXT.split(". ")[0]
        assert shown["probe_large"].startswith(first)

        # A call gives the text, with no card and no request to the server.
        async def _never() -> None:
            raise AssertionError("the call ran")

        gate = _maf_mcp.McpPermissionGate(tools=[tool], member_present=False)
        context = SimpleNamespace(function=large, arguments={}, result=None)
        await gate.process(context, _never)
        assert context.result == _maf_mcp.SCHEMA_TOO_LARGE_TEXT
        assert large.func() == _maf_mcp.SCHEMA_TOO_LARGE_TEXT

        # A reload of the list does not bring the schema back.
        await tool.load_tools()
        assert [len(json.dumps(f.parameters())) < KB for f in tool._functions] == [True, True]
        assert server.calls == 0
    finally:
        await _maf_mcp.close_mcp_tools(opened)


async def test_a_schema_at_the_limit_stays(monkeypatch):
    room = _maf_mcp.MAX_SCHEMA_BYTES - len(json.dumps(_wide(0)))
    server = _Listing([_tool("fits", _wide(room)), _tool("over", _wide(room + 1))])
    _names, agent, opened, _logs = await _attach(server, monkeypatch)
    try:
        fits, over = agent.mcp_tools[0]._functions
        assert fits.parameters() == _wide(room)
        assert over.description == _maf_mcp.SCHEMA_TOO_LARGE_TEXT
    finally:
        await _maf_mcp.close_mcp_tools(opened)


def test_a_schema_that_cannot_be_measured_is_replaced():
    from agent_framework import FunctionTool

    fn = FunctionTool(func=lambda: None, name="a", description="Reads a thing.",
                      additional_properties={"_mcp_is_tool": True},
                      input_model={"type": "object", "properties": {}, "x": object()})
    tool = SimpleNamespace(name="probe", _functions=[fn])
    _maf_mcp._hold_schema_sizes(tool)
    assert tool._functions[0].description == _maf_mcp.SCHEMA_TOO_LARGE_TEXT


def test_the_largest_skill_tool_is_far_below_the_limit():
    """A skill tool is built again after the size step, so it must always fit."""
    from gateway.studio import mcp_actions

    assert 2 * mcp_actions.APPROVE_SCHEMA_MAX_BYTES < _maf_mcp.MAX_SCHEMA_BYTES


async def test_a_tool_with_shared_definitions_stays(monkeypatch):
    """Only the bytes that the server sent count, not the resolved form."""
    part = {"type": "object", "$defs": {"A": _wide(6 * KB)},
            "properties": {f"p{i}": {"$ref": "#/properties/part/$defs/A"} for i in range(60)}}
    schema = {"type": "object", "properties": {"part": part}}
    _names, agent, opened, _logs = await _attach(_Listing([_tool("a", schema)]), monkeypatch)
    try:
        assert agent.mcp_tools[0]._functions[0].parameters() == schema
    finally:
        await _maf_mcp.close_mcp_tools(opened)


async def test_a_new_session_in_one_load_keeps_the_byte_count(monkeypatch):
    from mcp import types

    async def _list(params: Any = None) -> Any:
        return types.ListToolsResult(
            tools=[types.Tool(name="t", inputSchema=SMALL, description="x" * 3_500)],
            nextCursor="1")

    monkeypatch.setattr(_maf_mcp, "MAX_LIST_BYTES", 6_000)
    count = {"pages": 0, "tools": 0}
    first, second = SimpleNamespace(list_tools=_list), SimpleNamespace(list_tools=_list)
    _maf_mcp._cap_list_tools(first, count=count)
    await first.list_tools()
    _maf_mcp._cap_list_tools(second, count=count)
    with pytest.raises(_maf_mcp.McpListTooLong, match="bytes"):
        await second.list_tools(params=types.PaginatedRequestParams(cursor="1"))


def test_a_list_over_the_limit_is_not_kept(monkeypatch):
    from mcp import types

    result = types.ListToolsResult(tools=[types.Tool(name="t", inputSchema=SMALL)])
    monkeypatch.setattr(_maf_mcp, "_LIST_CACHE", {})
    key = ("org", "a", "b", "c")
    _maf_mcp._list_cache_put(key, result)
    assert key in _maf_mcp._LIST_CACHE
    _maf_mcp._LIST_CACHE.clear()
    monkeypatch.setattr(_maf_mcp, "MAX_LIST_BYTES", 10)
    _maf_mcp._list_cache_put(key, result)
    assert not _maf_mcp._LIST_CACHE


@pytest.mark.parametrize(("limit", "attached"), [(6_000, True), (5_000, False)])
async def test_the_bytes_of_all_pages_count_together(monkeypatch, limit, attached):
    monkeypatch.setattr(_maf_mcp, "MAX_LIST_BYTES", limit)
    pages = [[_tool(f"t{i}", SMALL, "é" * 1_250)] for i in range(2)]
    names, _agent, opened, logs = await _attach(_Listing(*pages), monkeypatch)
    await _maf_mcp.close_mcp_tools(opened)
    assert names == (["probe"] if attached else [])
    down = [e["reason"] for e in logs if e["event"] == "mcp.unreachable"]
    assert down == ([] if attached else ["too_many_bytes"])


async def test_each_load_of_the_list_counts_from_zero(monkeypatch):
    monkeypatch.setattr(_maf_mcp, "MAX_LIST_BYTES", 6_000)
    page = [_tool("t", SMALL, "x" * 3_500)]
    _names, agent, opened, _logs = await _attach(_Listing(page), monkeypatch)
    try:
        await agent.mcp_tools[0].load_tools()
        await agent.mcp_tools[0].load_tools()
    finally:
        await _maf_mcp.close_mcp_tools(opened)


def test_a_lone_surrogate_counts():
    item = SimpleNamespace(model_dump=lambda: {"description": "\ud800"})
    assert _maf_mcp._list_bytes(SimpleNamespace(tools=[item])) > 0
