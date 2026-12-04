"""Task 4625: the console Test of an MCP server is a real MCP handshake.

The walk of 2026-11-30 found that the Test said "answered" for any web page
that gave a status under 500, and that an unreachable server read only
"The test failed." These cases drive the real SDK path of
``mcp_tools.handshake`` through the pinned client, on a ``MockTransport``.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import httpx
import pytest
from gateway import outbound_guard
from gateway.connections import mcp_probe, mcp_tools
from gateway.connections.mcp import StoredServer

URL = "https://mcp.example.com/mcp"
SECRET = "Bearer sentinel-header-9f3a"


def _server() -> StoredServer:
    return StoredServer(
        name="svc", label="Svc", description="", transport="http-sse", url=URL,
        agent_scope=("*",), enabled=True, header_names=("Authorization",),
        headers={"Authorization": SECRET},
    )


def _guard(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    monkeypatch.setattr(outbound_guard, "_resolve", lambda _h, _p: ["93.184.216.34"])
    monkeypatch.setattr(outbound_guard, "_is_local_address", lambda _a: False)
    monkeypatch.setattr(outbound_guard, "_mcp_inner_transport",
                        lambda: httpx.MockTransport(handler))


def _mcp(request: httpx.Request) -> httpx.Response:
    if request.method != "POST":
        return httpx.Response(405)
    msg = json.loads(request.content)
    if "id" not in msg:
        return httpx.Response(202)
    if msg["method"] == "initialize":
        result: dict[str, Any] = {
            "protocolVersion": msg["params"]["protocolVersion"],
            "capabilities": {"tools": {}}, "serverInfo": {"name": "f", "version": "1"}}
    else:
        result = {"tools": [{"name": n, "inputSchema": {"type": "object"}} for n in ("a", "b")]}
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": msg["id"], "result": result})


async def _code(monkeypatch: pytest.MonkeyPatch, handler: Any) -> str:
    _guard(monkeypatch, handler)
    with pytest.raises(BaseException) as caught:  # the SDK wraps in groups
        await mcp_tools.handshake(_server())
    return mcp_probe.failure_code(caught.value)


async def test_an_mcp_server_answers_with_its_tool_count(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _mcp(request)

    _guard(monkeypatch, handle)
    assert await mcp_tools.handshake(_server()) == 2
    assert all(r.headers["authorization"] == SECRET for r in seen if r.method == "POST")


@pytest.mark.parametrize("response", [
    httpx.Response(200, text="<html>hello</html>", headers={"content-type": "text/html"}),
    httpx.Response(200, json={"hello": "world"}),
    httpx.Response(404, text="not found"),
])
async def test_a_web_page_is_not_an_mcp_server(
        monkeypatch: pytest.MonkeyPatch, response: httpx.Response) -> None:
    assert await _code(monkeypatch, lambda _r: response) == "not_mcp"


@pytest.mark.parametrize(("status", "code"), [
    (401, "unauthorized"), (403, "unauthorized"), (500, "server_error"), (503, "server_error"),
])
async def test_a_status_names_its_fault(
        monkeypatch: pytest.MonkeyPatch, status: int, code: str) -> None:
    assert await _code(monkeypatch, lambda _r: httpx.Response(status)) == code


@pytest.mark.parametrize(("response", "code"), [
    (httpx.Response(400, json={"error": "invalid_token"}), "unauthorized"),
    (httpx.Response(400, text="bad request: invalid_token"), "unauthorized"),
    (httpx.Response(400, headers={"www-authenticate": 'Bearer error="invalid_token"'}),
     "unauthorized"),
    (httpx.Response(400, json={"error": "invalid_request"}), "not_mcp"),
])
async def test_a_400_for_a_bad_token_reads_unauthorized(
        monkeypatch: pytest.MonkeyPatch, response: httpx.Response, code: str) -> None:
    """Task 4721: GitHub answers a bad token with 400, and not with 401."""
    assert await _code(monkeypatch, lambda _r: response) == code


async def test_a_streamed_400_body_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """A real server streams its body, so the handshake must read it."""
    async def _body() -> Any:
        yield b'{"error":"invalid_'
        yield b'token"}'

    assert await _code(
        monkeypatch, lambda _r: httpx.Response(400, content=_body())) == "unauthorized"


@pytest.mark.parametrize(("fault", "code"), [
    (httpx.ConnectError("boom"), "connect_failed"),
    (httpx.ConnectTimeout("slow"), "timeout"),
    (httpx.ReadTimeout("slow"), "timeout"),
])
async def test_an_unreachable_server_says_why(
        monkeypatch: pytest.MonkeyPatch, fault: Exception, code: str) -> None:
    def handle(_r: httpx.Request) -> httpx.Response:
        raise fault

    assert await _code(monkeypatch, handle) == code


async def test_a_private_address_sends_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(200)

    _guard(monkeypatch, handle)
    monkeypatch.setattr(outbound_guard, "_resolve", lambda _h, _p: ["10.0.0.5"])
    with pytest.raises(BaseException) as caught:
        await mcp_tools.handshake(_server())
    assert mcp_probe.failure_code(caught.value) == "url_refused"
    assert sent == []


@pytest.mark.parametrize("reason", ["scheme", "port", "user name", "unresolvable", "not public"])
def test_each_refusal_gives_a_sentence_with_an_act(reason: str) -> None:
    advice = outbound_guard.refusal_advice(reason)
    assert advice.endswith(".") and len(advice.split()) >= 4
    assert advice != f"{reason}."


async def test_a_server_that_drips_cannot_hold_the_request(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """The review of task 4625: the deadline is hard, also in the cleanup."""
    monkeypatch.setattr(mcp_tools, "HANDSHAKE_TIMEOUT_S", 0.5)
    monkeypatch.setattr(mcp_tools, "HANDSHAKE_CLOSE_S", 0.5)

    async def _stuck(request: httpx.Request) -> httpx.Response:
        msg = json.loads(request.content) if request.content else {}
        if msg.get("method") == "initialize":
            return _mcp(request)
        if "id" not in msg and request.method == "POST":
            return httpx.Response(202)
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            await asyncio.sleep(60)  # a cleanup that does not stop
        return httpx.Response(200)

    _guard(monkeypatch, _stuck)
    started = time.monotonic()
    with pytest.raises(BaseException) as caught:  # the SDK wraps in groups
        await mcp_tools.handshake(_server())
    assert time.monotonic() - started < 5
    assert mcp_probe.failure_code(caught.value) == "timeout"


async def test_the_sdk_logs_no_server_text_during_a_test(
        monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setattr(mcp_tools, "HANDSHAKE_TIMEOUT_S", 0.5)
    echo = httpx.Response(200, text=f"not json {SECRET}",
                          headers={"content-type": "application/json"})
    with caplog.at_level("DEBUG"):
        assert await _code(monkeypatch, lambda _r: echo) == "not_mcp"
    assert "sentinel-header" not in caplog.text


@pytest.mark.parametrize(("status", "code"), [(429, "server_error"), (302, "redirect")])
async def test_a_busy_or_redirecting_server_says_so(
        monkeypatch: pytest.MonkeyPatch, status: int, code: str) -> None:
    response = httpx.Response(status, headers={"location": "https://other.example.com/"})
    assert await _code(monkeypatch, lambda _r: response) == code


def test_a_redirect_says_to_use_the_final_address() -> None:
    assert "redirects" in outbound_guard.refusal_advice("redirect 301")
