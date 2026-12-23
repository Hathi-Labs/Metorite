"""LNK-3b — the client branch of a local connector, with no database.

Spec: ``project-docs/specs/integrations_console.md`` §3.8.3 ("the one
branch"), §3.8.5 (decisions D3, D5 to D9 and D12 of the LNK-3 audit),
§3.8.6, §3.8.7 rule c and §7.4 (LNK-3). The R8 half is
``test_connector_link_transport_r8.py``.

A small fake of the redis-py commands sits under the REAL tenant wrapper, so
each key still needs a bound org. The credential store of the door is a dict.
The door is the real edge app, in process through ``httpx.ASGITransport``. A
fake program polls it, answers each MCP request as a stateless JSON server,
and posts the reply. The client is the real ``outbound_guard.client_for``
over the real ``LinkTransport``.

What this file pins:

- the one branch: ``client_for`` gives a ``link`` row the link transport with
  the org and the connection of the row, and a URL row ``mcp_client``. A
  ``link`` row with no connection, or of an org off ``LINK_CONNECTOR_ORGS``,
  is refused before any request;
- the round trip: the MCP SDK client (initialize, ``tools/list``,
  ``tools/call``), the Studio client (``mcp_tools._sdk_list``) and the chat
  (``_inject_mcp_servers`` to a MAF tool) each reach the program and back
  inside 30 seconds. The link takes at most 8 connections of the main pool;
- D8: another origin and a reply from 300 to 399 are refused, and a GET and a
  DELETE get 405 with nothing in the queue;
- D7: a reply body over 1 MiB is refused, and a request body over 1 MiB never
  reaches Redis. A Studio budget counts each reply;
- D6: with no reply in the deadline the call raises ``httpx.ReadTimeout``,
  and a late reply gets 404 at the door;
- rule b on the gateway side: a reply of org B or of another connection never
  reaches a request of org A;
- the 30 s round trip of a member's chat run. Rule c (no member, no link
  tool) is in ``test_connector_link_injection.py``;
- D9: the 60 s filter and the cases of the row write;
- D12: ``connector_link.forget`` deletes the queue, the health, the markers
  and the replies of one connection, and no key of another.

Run::

    uv run pytest tests/unit/test_connector_link_transport.py -v
"""
from __future__ import annotations

import asyncio
import contextlib
import fnmatch
import json
import time
import uuid
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from acb_auth import connector_link as link
from acb_auth import connector_pairing as pairing
from acb_common import get_settings, tenant_redis
from acb_common.tenant_redis import TenantRedis

from tests.unit.test_connector_link_door import (
    CONN,
    CRED,
    FOREIGN_CONN,
    FOREIGN_CRED,
    ORG,
    OTHER_CONN,
    OTHER_CRED,
    OTHER_ORG,
    FakeRedis,
    Store,
)

pytest.importorskip("agent_framework", reason="agent_framework not installed")
import acb_common.mcp_health  # noqa: F401 (before any patch, tests/_kept_fakes.py)

REPO = Path(__file__).resolve().parents[2]
REAL_CLIENT = httpx.AsyncClient
POLL = {"tally": "up", "version": "0.1.0", "copy_at": None}
TOOL = "ledger_balance"
ANSWER_TEXT = "Cash 42,000.00 Dr"


# ── The fakes ───────────────────────────────────────────────────────────────


class LinkRedis(FakeRedis):
    """The door fake, with a whole-key delete and ``scan_iter`` (D12)."""

    async def delete(self, *keys: str) -> int:
        self._check("delete")
        gone = 0
        for key in keys:
            found = self._live(key) or key in self.streams or key in self.hashes
            gone += int(found)
            self.strings.pop(key, None)
            self.expiry.pop(key, None)
            self.streams.pop(key, None)
            self.hashes.pop(key, None)
        return gone

    async def exists(self, *keys: str) -> int:
        self._check("exists")
        return sum(int(self._live(k) or k in self.streams or k in self.hashes) for k in keys)

    async def ttl(self, key: str) -> int:
        self._check("ttl")
        if not self._live(key):
            return -2
        at = self.expiry.get(key)
        return -1 if at is None else max(0, int(at - time.time() + 0.999))

    async def scan_iter(self, match: str, count: int = 200) -> AsyncIterator[str]:
        self._check("scan")
        names = [k for k in (*self.strings, *self.streams, *self.hashes)
                 if fnmatch.fnmatchcase(k, match)]
        for name in names:
            yield name


def mcp_answer(item: dict[str, Any]) -> tuple[int, dict[str, str], str]:
    """A stateless MCP server with JSON answers, as the program serves (§3.8.3)."""
    message = json.loads(item["body"])
    method = message.get("method", "")
    if "id" not in message:  # a notification
        return 202, {}, ""
    if method == "initialize":
        result: dict[str, Any] = {
            "protocolVersion": message["params"]["protocolVersion"],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "tally-bridge", "version": "0.1.0"},
        }
    elif method == "tools/list":
        result = {"tools": [{
            "name": TOOL, "description": "The balance of one ledger.",
            "inputSchema": {"type": "object", "properties": {"ledger": {"type": "string"}}},
            "annotations": {"readOnlyHint": True, "destructiveHint": False},
        }]}
    elif method == "tools/call":
        result = {"content": [{"type": "text", "text": ANSWER_TEXT}], "isError": False}
    else:
        return 200, {"content-type": "application/json"}, json.dumps(
            {"jsonrpc": "2.0", "id": message["id"],
             "error": {"code": -32601, "message": "no such method"}})
    return 200, {"content-type": "application/json"}, json.dumps(
        {"jsonrpc": "2.0", "id": message["id"], "result": result})


class Program:
    """A fake program on the customer's machine: one loop of polls (D4)."""

    def __init__(self, cred: str = CRED, *,
                 answer: Callable[[dict[str, Any]], tuple[int, dict[str, str], str]] = mcp_answer,
                 delay_s: float = 0.0) -> None:
        self.cred = cred
        self.answer = answer
        self.delay_s = delay_s
        self.seen: list[dict[str, Any]] = []
        self.replies: list[int] = []
        self._stop = asyncio.Event()

    async def _loop(self) -> None:
        from agent_edge.app import create_app

        auth = {"authorization": f"Bearer {self.cred}"}
        async with REAL_CLIENT(transport=httpx.ASGITransport(app=create_app()),
                               base_url="http://edge.test") as client:
            while not self._stop.is_set():
                res = await client.post("/connectors/link/poll", json=POLL, headers=auth)
                if res.status_code != 200:
                    await asyncio.sleep(0.05)
                    continue
                for item in res.json()["requests"]:
                    self.seen.append(item)
                    status, headers, body = self.answer(item)
                    if self.delay_s:
                        await asyncio.sleep(self.delay_s)
                    sent = await client.post("/connectors/link/reply", headers=auth, json={
                        "id": item["id"], "status": status, "headers": headers, "body": body})
                    self.replies.append(sent.status_code)

    @contextlib.asynccontextmanager
    async def running(self) -> AsyncIterator[Program]:
        task = asyncio.create_task(self._loop())
        try:
            yield self
        finally:
            self._stop.set()
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task


@pytest.fixture
def redis(monkeypatch) -> LinkRedis:
    fake = LinkRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(fake))
    return fake


@pytest.fixture
def store(monkeypatch) -> Store:
    s = Store()
    monkeypatch.setattr(pairing, "lookup_link_credential", s.lookup)
    monkeypatch.setattr(pairing, "touch_link_credential", s.touch)
    monkeypatch.setattr(pairing, "revoke_link", s.revoke)
    return s


@pytest.fixture
def lnk(monkeypatch, redis, store) -> LinkRedis:
    """The edge on, ``LINK_CONNECTOR_ORGS`` holds both orgs, a short hold,
    a quick reply read, and a short deadline for the timeout cases."""
    from gateway.connections import link_transport

    settings = get_settings()
    monkeypatch.setattr(settings, "agent_access_enabled", True, raising=False)
    monkeypatch.setattr(settings, "link_connector_orgs", f"{ORG},{OTHER_ORG}", raising=False)
    monkeypatch.setattr(link, "HOLD_S", 0.3)
    monkeypatch.setattr(link, "READ_STEP_S", 0.02)
    monkeypatch.setattr(link_transport, "REPLY_STEP_S", 0.02)
    return redis


def _server(conn: str = CONN, org: str = ORG, **over: Any) -> Any:
    from gateway.connections import mcp

    base: dict[str, Any] = {
        "name": "tally", "label": "Tally", "description": "", "transport": "link",
        "url": "", "agent_scope": ("*",), "enabled": True, "header_names": (),
        "connection_id": conn, "organization_id": org,
    }
    base.update(over)
    return mcp.StoredServer(**base)


async def _client(conn: str = CONN, org: str = ORG, **kw: Any) -> httpx.AsyncClient:
    from gateway import outbound_guard

    return await outbound_guard.client_for(_server(conn, org), **kw)


def _rpc(method: str, rid: int = 1, **params: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params}


def _queue(redis: LinkRedis, conn: str = CONN, org: str = ORG) -> list[dict[str, Any]]:
    return [json.loads(r[1]["item"]) for r in redis.streams.get(f"cc:{org}:lnk:q:{conn}", [])]


async def _health(org: str, conn: str, *, at: float | None = None, tally: str = "up") -> None:
    fields = link.PollFields(tally=tally, version="0.1.0", copy_at=None)
    await link.note_health(org, conn, fields, now=time.time() if at is None else at)


# ── The one branch ──────────────────────────────────────────────────────────


async def test_a_link_row_gets_the_link_transport_with_the_ids_of_its_row(lnk) -> None:
    from gateway.connections import link_transport

    client = await _client()
    try:
        assert link_transport.describe(client) == (ORG, CONN)
        assert client.follow_redirects is False
    finally:
        await client.aclose()


async def test_a_url_row_gets_mcp_client_and_its_url_check(monkeypatch) -> None:
    from gateway import outbound_guard

    checked: list[str] = []
    real = outbound_guard.check_mcp_url

    async def _spy(url: str) -> Any:
        checked.append(url)
        return await real(url)

    monkeypatch.setattr(outbound_guard, "check_mcp_url", _spy)
    monkeypatch.setattr(outbound_guard, "_resolve", lambda _h, _p: ["93.184.216.34"])
    monkeypatch.setattr(outbound_guard, "_is_local_address", lambda _a: False)
    url = "https://mcp.example.com/mcp"
    client = await outbound_guard.client_for(
        _server(transport="http-sse", url=url, connection_id="", organization_id=""))
    await client.aclose()
    assert checked == [url]


@pytest.mark.parametrize("over", [{"connection_id": ""}, {"organization_id": ""}])
async def test_a_link_row_with_no_connection_is_refused(lnk, over: dict[str, str]) -> None:
    from gateway import outbound_guard

    with pytest.raises(outbound_guard.OutboundRefused) as caught:
        await outbound_guard.client_for(_server(**over))
    assert caught.value.reason == "no connection"


async def test_a_link_row_of_an_org_off_the_flag_is_refused(lnk, monkeypatch) -> None:
    from gateway import outbound_guard

    monkeypatch.setattr(get_settings(), "link_connector_orgs", OTHER_ORG, raising=False)
    with pytest.raises(outbound_guard.OutboundRefused) as caught:
        await outbound_guard.client_for(_server())
    assert caught.value.reason == "flag off"
    assert lnk.streams == {}


@pytest.mark.parametrize("stored", ["link", " LINK ", "Link\n"])
def test_the_link_test_ignores_case_and_spaces(stored: str) -> None:
    from gateway import outbound_guard
    from gateway.connections import link_transport

    row = _server(transport=stored)
    assert outbound_guard.is_link_server(row)
    assert outbound_guard.url_for(row) == link_transport.LINK_URL
    assert outbound_guard.url_for(_server(transport="http", url="https://a.example/mcp")) \
        == "https://a.example/mcp"


def test_the_stored_row_reads_link_whatever_its_case() -> None:
    from gateway.connections import mcp, store

    conn = store.Connection(
        id=CONN, organization_id=ORG, provider="mcp:tally", owning_app="integrations",
        scope_kind="org", member_email=None, status="connected",
        provider_meta={"transport": " LINK "}, scopes=(), connected_by=None,
        last_sync_at=None, last_error=None, created_at=None, updated_at=None)
    server = mcp._server(conn, {}, with_headers=False)
    assert (server.transport, server.connection_id, server.organization_id) == ("link", CONN, ORG)


def test_the_link_module_names_no_key_root_and_no_redis_client() -> None:
    source = (REPO / "apps/services/gateway/gateway/connections/link_transport.py").read_text(
        encoding="utf-8")
    assert '"cc:' not in source and "'cc:" not in source
    assert "import redis" not in source and "from redis" not in source
    assert "get_tenant_redis" not in source  # every Redis act sits in acb_auth


def test_the_link_url_is_the_fixed_placeholder() -> None:
    from gateway.connections import link_transport

    assert link_transport.LINK_URL == "https://link.invalid/mcp"
    assert link_transport.LINK_HOST == "link.invalid"


# ── D8: the origin, a 3xx, GET and DELETE ───────────────────────────────────


@pytest.mark.parametrize("url", [
    "https://evil.example/mcp", "http://link.invalid/mcp", "https://link.invalid:8443/mcp",
])
async def test_another_origin_is_refused_with_nothing_queued(lnk, url: str) -> None:
    from gateway import outbound_guard

    client = await _client()
    try:
        with pytest.raises(outbound_guard.OutboundRefused) as caught:
            await client.post(url, json=_rpc("tools/list"))
        assert caught.value.reason == "other origin"
    finally:
        await client.aclose()
    assert lnk.streams == {}


@pytest.mark.parametrize("method", ["GET", "DELETE", "PUT"])
async def test_get_and_delete_get_405_from_the_transport_itself(lnk, method: str) -> None:
    from gateway.connections import link_transport

    client = await _client()
    try:
        res = await client.request(method, link_transport.LINK_URL)
    finally:
        await client.aclose()
    assert res.status_code == 405 and res.headers["allow"] == "POST"
    assert lnk.streams == {} and lnk.strings == {}


@pytest.mark.parametrize("status", [301, 302, 307, 308, 399])
async def test_a_3xx_reply_is_refused(lnk, status: int) -> None:
    from gateway import outbound_guard
    from gateway.connections import link_transport

    def _redirect(_item: dict[str, Any]) -> tuple[int, dict[str, str], str]:
        return status, {"content-type": "application/json"}, "{}"

    client = await _client()
    try:
        async with Program(answer=_redirect).running():
            with pytest.raises(outbound_guard.OutboundRefused) as caught:
                await client.post(link_transport.LINK_URL, json=_rpc("tools/list"))
    finally:
        await client.aclose()
    assert caught.value.reason == f"redirect {status}"


# ── The round trip ──────────────────────────────────────────────────────────


async def test_one_post_goes_down_the_link_and_back(lnk) -> None:
    from gateway.connections import link_transport

    client = await _client()
    try:
        async with Program().running() as program:
            async with asyncio.timeout(30):  # a hang guard, the 30 s of D6
                res = await client.post(
                    link_transport.LINK_URL, json=_rpc("tools/call", name=TOOL, arguments={}),
                    headers={"accept": "application/json, text/event-stream",
                             "authorization": "Bearer never-forwarded", "x-other": "dropped"})
    finally:
        await client.aclose()
    assert res.status_code == 200
    assert res.json()["result"]["content"][0]["text"] == ANSWER_TEXT
    [item] = program.seen
    # Only the headers of the allow list went down the link.
    assert set(item["headers"]) <= link.LINK_HEADERS
    assert "authorization" not in item["headers"] and "x-other" not in item["headers"]
    assert program.replies == [200]
    # The reply key was taken, so nothing of the request stays.
    assert not [k for k in lnk.strings if ":lnk:r:" in k or ":lnk:p:" in k]


async def test_the_mcp_sdk_connects_lists_and_calls_through_the_link(lnk) -> None:
    from gateway.connections import link_transport
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    client = await _client()
    try:
        async with Program().running() as program, asyncio.timeout(30), \
                    streamable_http_client(link_transport.LINK_URL, http_client=client) as s, \
                    ClientSession(s[0], s[1]) as session:
            await session.initialize()
            listed = await session.list_tools()
            called = await session.call_tool(TOOL, {"ledger": "Cash"})
    finally:
        await client.aclose()
    assert [t.name for t in listed.tools] == [TOOL]
    assert called.content[0].text == ANSWER_TEXT
    methods = [json.loads(i["body"]).get("method") for i in program.seen]
    assert methods[:4] == ["initialize", "notifications/initialized", "tools/list", "tools/call"]


async def test_the_studio_client_lists_the_tools_through_the_link(lnk) -> None:
    from gateway.connections import mcp_tools

    async with Program().running():
        items = await mcp_tools._sdk_list(_server())
    assert [getattr(t, "name", None) for t in items] == [TOOL]


async def test_a_member_run_gets_the_link_tool_and_calls_it_inside_30_seconds(
        lnk, monkeypatch) -> None:
    """The chat end to end: the registry read, rule c, the attach over the
    link, and one tool call to the program and back. The run names its
    tenant and its chat session, because the attach of a link row marks that
    session (LNK-OPEN-k). ``test_connector_link_injection.py`` tests the mark."""
    from acb_common.db import bind_tenant, release_tenant
    from orchestrator import _maf_mcp
    from orchestrator import _tool_injection as ti
    from orchestrator import executor as ex

    from tests.unit._maf_mcp_fakes import native_agent, set_flag

    set_flag(monkeypatch, "*")
    monkeypatch.setattr(ex, "_verified_run_member", lambda: "ana@example.test")
    _registry_answers(monkeypatch, [_server()])
    agent, opened = native_agent(), []
    token = bind_tenant(ORG)
    try:
        async with Program().running() as program:
            async with asyncio.timeout(30):  # a hang guard, the 30 s of D6
                await ti._inject_mcp_servers(agent, "probe", organization_id=ORG,
                                             is_authorized=lambda _s: True, opened=opened,
                                             member_present=True,
                                             session_ctx={"session_id": "lnk3b-chat-0001"})
                [tool] = agent.mcp_tools
                answer = await tool.call_tool(TOOL, ledger="Cash")
    finally:
        await _maf_mcp.close_mcp_tools(opened)
        release_tenant(token)
    assert tool.name == "tally"
    texts = [answer] if isinstance(answer, str) else [getattr(c, "text", "") for c in answer]
    assert ANSWER_TEXT in texts
    assert "tools/call" in [json.loads(i["body"]).get("method") for i in program.seen]


def _registry_answers(monkeypatch, rows: list[Any]) -> list[str]:
    from gateway.connections import mcp

    calls: list[str] = []

    async def _read(org: str, **_kw: Any) -> list[Any]:
        calls.append(org)
        return [r for r in rows if r.organization_id == org]

    async def _none(_org: str) -> list[Any]:
        return []

    monkeypatch.setattr(mcp, "servers_for_org", _read)
    monkeypatch.setattr(mcp, "needs_reconnect_meta", _none)
    return calls


# ── D6: the deadline and a late reply ───────────────────────────────────────


async def test_no_reply_in_the_deadline_raises_read_timeout(lnk, monkeypatch) -> None:
    from gateway.connections import link_transport

    monkeypatch.setattr(link, "DEADLINE_S", 1)
    client = await _client()
    try:
        started = time.monotonic()
        async with asyncio.timeout(30):  # a hang guard only
            with pytest.raises(httpx.ReadTimeout):
                await client.post(link_transport.LINK_URL, json=_rpc("tools/list"))
        took = time.monotonic() - started
    finally:
        await client.aclose()
    assert took >= 0.9  # it waited for the deadline, and did not fail at once
    # The item and its marker were written, and no program took them.
    assert len(_queue(lnk)) == 1


async def test_a_late_reply_gets_404_and_never_reaches_the_client(lnk, monkeypatch) -> None:
    from gateway.connections import link_transport

    monkeypatch.setattr(link, "DEADLINE_S", 1)
    client = await _client()
    try:
        async with Program(delay_s=1.4).running() as program:
            with pytest.raises(httpx.ReadTimeout):
                await client.post(link_transport.LINK_URL, json=_rpc("tools/list"))
            for _ in range(100):
                if program.replies:
                    break
                await asyncio.sleep(0.02)
    finally:
        await client.aclose()
    assert program.replies == [404]
    assert not [k for k in lnk.strings if ":lnk:r:" in k]


async def test_a_redis_fault_at_the_enqueue_is_a_connect_error(lnk) -> None:
    from gateway.connections import link_transport

    lnk.fail_cmds.add("xadd")
    client = await _client()
    try:
        with pytest.raises(httpx.ConnectError):
            await client.post(link_transport.LINK_URL, json=_rpc("tools/list"))
    finally:
        await client.aclose()


def test_the_three_names_of_a_link_row_are_one_value() -> None:
    """Three modules name the transport of a ``link`` row: the gateway guard,
    the registry and the chat injection. They must agree, or a row passes one
    filter and misses the next (repair P3)."""
    from gateway import outbound_guard
    from gateway.connections import mcp
    from orchestrator import _tool_injection as ti

    assert outbound_guard.LINK_TRANSPORT == mcp.LINK_TRANSPORT == ti._LINK == "link"
    assert ti._LINK in ti._MAF_HTTP_TRANSPORTS
    assert ti._LINK not in mcp._HTTP_TRANSPORTS  # save and register still refuse it


async def test_a_fault_of_the_marker_is_tried_again_once(lnk) -> None:
    """A full main pool refuses the first act at once. No item went out, so
    one pause and one more try clear it, and the program runs the call once."""
    from gateway.connections import link_transport

    lnk.fail_once["set"] = 1
    client = await _client()
    try:
        async with Program().running() as program:
            res = await client.post(link_transport.LINK_URL, json=_rpc("tools/list"))
    finally:
        await client.aclose()
    assert res.status_code == 200
    assert lnk.calls["xadd"] == 1
    assert len(program.seen) == 1


async def test_a_fault_of_the_add_is_not_tried_again(lnk) -> None:
    """Redis may hold an item whose ``xadd`` failed. So the transport never
    adds it a second time: the call fails, and no second item exists."""
    from gateway.connections import link_transport

    lnk.fail_once["xadd"] = 1
    client = await _client()
    try:
        with pytest.raises(httpx.ConnectError):
            await client.post(link_transport.LINK_URL, json=_rpc("tools/list"))
    finally:
        await client.aclose()
    assert lnk.calls["xadd"] == 1
    assert _queue(lnk) == []


async def test_a_fault_after_redis_took_the_add_leaves_one_item(lnk, monkeypatch) -> None:
    """A timeout after Redis took the ``xadd`` (repair P1): the item is in the
    queue. The transport does not add it again, so the program can run the
    call at most once."""
    from gateway.connections import link_transport

    real_xadd = lnk.xadd

    async def _took_then_failed(*a: Any, **k: Any) -> Any:
        await real_xadd(*a, **k)
        raise TimeoutError("the answer of redis was lost")

    monkeypatch.setattr(lnk, "xadd", _took_then_failed)
    client = await _client()
    try:
        with pytest.raises(httpx.ConnectError):
            await client.post(link_transport.LINK_URL, json=_rpc("tools/call", name=TOOL))
    finally:
        await client.aclose()
    assert len(_queue(lnk)) == 1


async def test_a_fault_of_the_expire_only_logs(lnk, monkeypatch) -> None:
    """The item is in the queue and ``maxlen`` bounds the stream. So a failed
    ``expire`` neither fails the call nor adds the item again."""
    from gateway.connections import link_transport

    real_expire = lnk.expire
    failed: list[str] = []

    async def _queue_expire_fails(key: str, *a: Any, **k: Any) -> Any:
        if ":lnk:q:" in key and not failed:
            failed.append(key)
            raise ConnectionError("Too many connections")
        return await real_expire(key, *a, **k)

    monkeypatch.setattr(lnk, "expire", _queue_expire_fails)
    client = await _client()
    try:
        async with Program().running() as program:
            res = await client.post(link_transport.LINK_URL, json=_rpc("tools/list"))
    finally:
        await client.aclose()
    assert res.status_code == 200
    assert failed == [f"cc:{ORG}:lnk:q:{CONN}"]
    assert lnk.calls["xadd"] == 1
    assert len(program.seen) == 1


async def test_the_link_takes_at_most_its_slots_of_the_main_pool(lnk, monkeypatch) -> None:
    """The main pool holds 16 connections and refuses a 17th. However many
    calls wait at once, the link runs at most ``LINK_REDIS_SLOTS`` Redis acts
    at once (the LNK-3b measurement, spec §3.8.5)."""
    from gateway.connections import link_transport

    assert link_transport.LINK_REDIS_SLOTS == 8
    monkeypatch.setattr(link, "DEADLINE_S", 1)
    now = [0]
    most = [0]
    real_take = link.take_reply

    async def _counted(*args: Any) -> Any:
        now[0] += 1
        most[0] = max(most[0], now[0])
        try:
            await asyncio.sleep(0.005)  # an act that holds its connection a while
            return await real_take(*args)
        finally:
            now[0] -= 1

    monkeypatch.setattr(link, "take_reply", _counted)
    clients = [await _client() for _ in range(30)]
    try:
        results = await asyncio.gather(
            *(c.post(link_transport.LINK_URL, json=_rpc("tools/list")) for c in clients),
            return_exceptions=True)
    finally:
        for c in clients:
            await c.aclose()
    assert all(isinstance(r, httpx.ReadTimeout) for r in results)
    assert 1 <= most[0] <= link_transport.LINK_REDIS_SLOTS


async def _waits_for_a_slot(monkeypatch, name: str, start: Callable[[], Any]) -> None:
    """Hold every link slot, start *start*, and prove that it does not call
    ``connector_link.<name>`` until one slot is free."""
    from gateway.connections import link_transport

    called: list[str] = []
    real = getattr(link, name)

    async def _seen(*a: Any, **k: Any) -> Any:
        called.append(name)
        return await real(*a, **k)

    monkeypatch.setattr(link, name, _seen)
    slots = link_transport.redis_slots()
    for _ in range(link_transport.LINK_REDIS_SLOTS):
        await slots.acquire()
    task = asyncio.create_task(start())
    try:
        for _ in range(20):  # many turns of the loop: the act must still wait
            await asyncio.sleep(0)
        assert called == [] and not task.done()
        slots.release()
        async with asyncio.timeout(30):  # a hang guard only
            await task
        assert called == [name]
    finally:
        task.cancel()
        for _ in range(link_transport.LINK_REDIS_SLOTS - 1):
            slots.release()


async def test_the_health_read_of_the_run_waits_for_a_link_slot(lnk, monkeypatch) -> None:
    """R7: ``mcp._link_pass`` reads the health under ``redis_slots``."""
    from gateway.connections import mcp

    await _health(ORG, CONN)
    await _waits_for_a_slot(monkeypatch, "read_health",
                            lambda: mcp._link_pass(ORG, [_conn()]))


async def test_the_delete_of_the_link_keys_waits_for_a_link_slot(lnk, monkeypatch) -> None:
    """R7: ``mcp._forget_link`` deletes the keys under ``redis_slots``."""
    from gateway.connections import mcp

    await _health(ORG, CONN)
    await _waits_for_a_slot(monkeypatch, "forget",
                            lambda: mcp._forget_link(ORG, "tally", CONN))


# ── Rule b on the gateway side ──────────────────────────────────────────────


async def test_no_request_input_names_the_org_or_the_connection(lnk, monkeypatch) -> None:
    """R5 (repair P3): an org or a connection in a header or in the body
    changes nothing. The queue and the marker use the org and the connection
    of the registry row only."""
    from gateway.connections import link_transport

    monkeypatch.setattr(link, "DEADLINE_S", 1)
    client = await _client()
    try:
        with contextlib.suppress(httpx.ReadTimeout):
            await client.post(
                link_transport.LINK_URL,
                json={**_rpc("tools/list"), "organization_id": OTHER_ORG,
                      "connection_id": FOREIGN_CONN, "org": OTHER_ORG},
                headers={"x-org": OTHER_ORG, "x-organization-id": OTHER_ORG,
                         "x-connection-id": FOREIGN_CONN})
    finally:
        await client.aclose()
    keys = {*lnk.strings, *lnk.streams}
    assert f"cc:{ORG}:lnk:q:{CONN}" in keys
    assert [k for k in keys if ":lnk:p:" in k] and all(
        k.startswith(f"cc:{ORG}:lnk:p:{CONN}:") for k in keys if ":lnk:p:" in k)
    assert not [k for k in keys if OTHER_ORG in k or FOREIGN_CONN in k]
    [item] = _queue(lnk)
    # The headers of the allow list only went down the link.
    assert not {"x-org", "x-organization-id", "x-connection-id"} & set(item["headers"])


@pytest.mark.parametrize(("cred", "conn", "org"), [
    (OTHER_CRED, OTHER_CONN, ORG), (FOREIGN_CRED, FOREIGN_CONN, OTHER_ORG),
], ids=["another-connection", "another-org"])
async def test_another_connection_or_org_never_answers_a_request(
        lnk, monkeypatch, cred: str, conn: str, org: str) -> None:
    """A program of another connection of org A, or of org B, polls its own
    queue only. A reply with the id of org A's request gets 404, and org A's
    call times out with nothing."""
    from gateway.connections import link_transport

    monkeypatch.setattr(link, "DEADLINE_S", 1)
    client = await _client()
    stolen: list[int] = []
    try:
        async with Program(cred=cred).running() as other:
            task = asyncio.create_task(
                client.post(link_transport.LINK_URL, json=_rpc("tools/list")))
            for _ in range(100):
                if _queue(lnk):
                    break
                await asyncio.sleep(0.01)
            [item] = _queue(lnk)
            from agent_edge.app import create_app

            async with REAL_CLIENT(transport=httpx.ASGITransport(app=create_app()),
                                   base_url="http://edge.test") as edge:
                res = await edge.post("/connectors/link/reply", headers={
                    "authorization": f"Bearer {cred}"}, json={
                    "id": item["id"], "status": 200,
                    "headers": {"content-type": "application/json"}, "body": "{}"})
                stolen.append(res.status_code)
            with pytest.raises(httpx.ReadTimeout):
                await task
    finally:
        await client.aclose()
    assert stolen == [404]
    assert other.seen == []
    assert _queue(lnk, conn, org) == []


# ── D7: the caps ────────────────────────────────────────────────────────────


async def test_a_reply_body_over_1_mib_is_refused(lnk, monkeypatch) -> None:
    from gateway import outbound_guard
    from gateway.connections import link_transport

    async def _big(_org: str, _conn: str, _rid: str) -> link.Reply:
        return link.Reply(status=200, headers={"content-type": "application/json"},
                          body="x" * (link.MAX_BODY_BYTES + 1))

    monkeypatch.setattr(link, "take_reply", _big)
    client = await _client()
    try:
        with pytest.raises(outbound_guard.AnswerTooLarge):
            await client.post(link_transport.LINK_URL, json=_rpc("tools/list"))
    finally:
        await client.aclose()


async def test_a_reply_body_of_exactly_1_mib_passes(lnk, monkeypatch) -> None:
    from gateway.connections import link_transport

    async def _full(_org: str, _conn: str, _rid: str) -> link.Reply:
        return link.Reply(status=200, headers={}, body="x" * link.MAX_BODY_BYTES)

    monkeypatch.setattr(link, "take_reply", _full)
    client = await _client()
    try:
        res = await client.post(link_transport.LINK_URL, json=_rpc("tools/list"))
    finally:
        await client.aclose()
    assert len(res.content) == link.MAX_BODY_BYTES


async def test_a_request_body_over_1_mib_never_reaches_redis(lnk) -> None:
    from gateway import outbound_guard
    from gateway.connections import link_transport

    client = await _client()
    try:
        with pytest.raises(outbound_guard.OutboundRefused) as caught:
            await client.post(link_transport.LINK_URL,
                              content=b"x" * (link.MAX_BODY_BYTES + 1),
                              headers={"content-type": "application/json"})
        with pytest.raises(outbound_guard.OutboundRefused) as not_text:
            await client.post(link_transport.LINK_URL, content=b"\xff\xfe",
                              headers={"content-type": "application/json"})
    finally:
        await client.aclose()
    assert caught.value.reason == "request too large"
    assert not_text.value.reason == "not text"
    assert lnk.streams == {} and lnk.strings == {}


async def test_a_studio_budget_counts_each_reply(lnk) -> None:
    from gateway import outbound_guard
    from gateway.connections import link_transport

    budget = outbound_guard.AnswerBudget(per_answer=64, total=10_000)
    client = await _client(budget=budget)
    try:
        async with Program().running():
            with pytest.raises(outbound_guard.AnswerTooLarge):
                await client.post(link_transport.LINK_URL, json=_rpc("tools/list"))
    finally:
        await client.aclose()
    assert budget.tripped.is_set()


# ── D9: the 60 s filter and the row write ───────────────────────────────────


def _conn(status: str = "connected", last_error: str | None = None, conn: str = CONN) -> Any:
    from gateway.connections import store

    return store.Connection(
        id=conn, organization_id=ORG, provider="mcp:tally", owning_app="integrations",
        scope_kind="org", member_email=None, status=status,
        provider_meta={"transport": "link"}, scopes=(), connected_by=None,
        last_sync_at=None, last_error=last_error, created_at=None, updated_at=None)


def _url_conn() -> Any:
    from gateway.connections import store

    return store.Connection(
        id=str(uuid.uuid4()), organization_id=ORG, provider="mcp:docs",
        owning_app="integrations", scope_kind="org", member_email=None, status="connected",
        provider_meta={"transport": "http-sse", "url": "https://docs.example/mcp"}, scopes=(),
        connected_by=None, last_sync_at=None, last_error=None, created_at=None, updated_at=None)


def test_the_health_reads_fresh_for_60_seconds() -> None:
    now = 1_000_000.0
    health = link.Health(at=now - 60, tally="up", version="0.1.0", copy_at=None)
    assert health.fresh(now) and not health.fresh(now + 0.5)
    assert not link.Health(at=now + 61, tally="up", version="", copy_at=None).fresh(now)
    assert link.HEALTH_FRESH_S == 60
    assert link.decode_health({}) is None
    assert link.decode_health({"at": "nan", "tally": "up"}) is None
    assert link.decode_health({"at": "1.5", "tally": "sideways"}) is None
    assert link.decode_health({"at": "1.5", "tally": "down"}).tally == "down"


@pytest.mark.parametrize(("status", "stored", "age", "tally", "wanted"), [
    ("needs_reconnect", None, 5, "up", True),           # the first poll after the approval
    ("needs_reconnect", None, 90, "up", False),         # an old poll: wait
    ("needs_reconnect", None, None, "up", False),       # no poll yet
    ("connected", None, 5, "up", False),                # no change
    ("connected", None, 5, "down", True),               # Tally closed
    ("connected", "link_source_down", 5, "down", False),
    ("connected", "link_source_down", 5, "up", True),   # Tally open again
    ("connected", None, 90, "up", True),                # the program stopped
    ("connected", None, None, "up", True),              # the key is gone
    ("connected", "link_no_poll", 90, "up", True),      # recorded: re-read the credential
    ("connected", "link_no_poll", None, "up", True),    # recorded, the key is gone
    ("connected", "link_no_poll", 5, "up", True),       # the program polls again
    ("disconnected", None, 5, "up", False),
])
def test_the_row_write_is_wanted_on_a_change_of_state_only(
        status: str, stored: str | None, age: float | None, tally: str, wanted: bool) -> None:
    from gateway.connections import mcp

    now = 1_000_000.0
    health = None if age is None else link.Health(
        at=now - age, tally=tally, version="0.1.0", copy_at=None)
    assert mcp._link_write_wanted(_conn(status, stored), health, now) is wanted


async def test_the_read_keeps_a_fresh_connected_link_row_and_drops_a_stale_one(
        lnk, monkeypatch) -> None:
    from gateway.connections import mcp

    writes: list[str] = []

    async def _write(_org: str, conn: Any, _h: Any, _now: float) -> Any:
        writes.append(conn.id)
        return None

    monkeypatch.setattr(mcp, "_write_link_state", _write)
    fresh, stale, missing = _conn(), _conn(conn=OTHER_CONN), _conn(conn=str(uuid.uuid4()))
    url_row = _url_conn()
    await _health(ORG, fresh.id)
    await _health(ORG, stale.id, at=time.time() - 120)
    kept = await mcp._link_pass(ORG, [url_row, fresh, stale, missing])
    assert [c.id for c in kept] == [url_row.id, fresh.id]
    # The stale and the missing row changed state, so each asked for a write.
    assert sorted(writes) == sorted([stale.id, missing.id])


async def test_the_read_keeps_no_link_row_of_an_org_off_the_flag(lnk, monkeypatch) -> None:
    from gateway.connections import mcp

    monkeypatch.setattr(get_settings(), "link_connector_orgs", OTHER_ORG, raising=False)
    url_row = _url_conn()
    await _health(ORG, CONN)
    assert [c.id for c in await mcp._link_pass(ORG, [url_row, _conn()])] == [url_row.id]
    assert lnk.calls.get("hgetall", 0) == 0


async def test_a_redis_fault_drops_every_link_row_and_writes_none(lnk, monkeypatch) -> None:
    from gateway.connections import mcp

    async def _never(*_a: Any) -> Any:
        raise AssertionError("no write on a Redis fault")

    monkeypatch.setattr(mcp, "_write_link_state", _never)
    lnk.fail_cmds.add("hgetall")
    url_row = _url_conn()
    assert [c.id for c in await mcp._link_pass(ORG, [url_row, _conn()])] == [url_row.id]


async def test_a_waiting_row_that_the_write_moves_is_kept_in_the_same_read(
        lnk, monkeypatch) -> None:
    from dataclasses import replace

    from gateway.connections import mcp

    async def _write(_org: str, conn: Any, _h: Any, _now: float) -> Any:
        return replace(conn, status="connected", last_error=None)

    monkeypatch.setattr(mcp, "_write_link_state", _write)
    await _health(ORG, CONN)
    [kept] = await mcp._link_pass(ORG, [_conn("needs_reconnect")])
    assert kept.status == "connected"


async def test_a_stale_no_poll_row_reads_its_credential_once_in_60_seconds(
        lnk, monkeypatch) -> None:
    """LNK-4b part c: a ``connected`` row with ``link_no_poll`` and a stale or
    missing health asks for the credential read. One ``SET NX EX 60`` marker
    for each connection bounds it, so a second read within 60 s reads nothing.
    Another connection has its own marker."""
    from gateway.connections import mcp

    writes: list[str] = []

    async def _write(_org: str, conn: Any, _h: Any, _now: float) -> Any:
        writes.append(conn.id)
        return None

    monkeypatch.setattr(mcp, "_write_link_state", _write)
    stale, missing = _conn(last_error="link_no_poll"), _conn(
        last_error="link_no_poll", conn=OTHER_CONN)
    await _health(ORG, stale.id, at=time.time() - 120)
    assert await mcp._link_pass(ORG, [stale, missing]) == []
    assert sorted(writes) == sorted([stale.id, missing.id])
    assert await mcp._link_pass(ORG, [stale, missing]) == []
    assert sorted(writes) == sorted([stale.id, missing.id])
    marker = f"cc:{ORG}:lnk:c:{stale.id}"
    assert lnk._live(marker) and lnk.ttl_s[marker] == mcp.LINK_RECHECK_S == 60
    # The marker ends: the next read reads the credential again.
    lnk.expiry[marker] = time.time() - 1
    assert await mcp._link_pass(ORG, [stale]) == []
    assert writes.count(stale.id) == 2


async def test_a_redis_fault_of_the_marker_reads_no_credential_and_never_raises(
        lnk, monkeypatch) -> None:
    from gateway.connections import mcp

    async def _never(*_a: Any) -> Any:
        raise AssertionError("no credential read without the marker")

    monkeypatch.setattr(mcp, "_write_link_state", _never)
    lnk.fail_cmds.add("set")
    url_row = _url_conn()
    await _health(ORG, CONN, at=time.time() - 120)
    stale = _conn(last_error="link_no_poll")
    assert [c.id for c in await mcp._link_pass(ORG, [url_row, stale])] == [url_row.id]
    assert lnk.calls.get("set", 0) == 1


async def test_the_marker_takes_a_link_slot(lnk, monkeypatch) -> None:
    """R7: ``mcp._link_recheck_due`` sets the marker under ``redis_slots``."""
    from gateway.connections import link_transport, mcp

    slots = link_transport.redis_slots()
    for _ in range(link_transport.LINK_REDIS_SLOTS):
        await slots.acquire()
    task = asyncio.create_task(mcp._link_recheck_due(ORG, CONN))
    try:
        await asyncio.sleep(0.05)
        assert not task.done() and lnk.calls.get("set", 0) == 0
        slots.release()
        assert await asyncio.wait_for(task, 2) is True
        assert await mcp._link_recheck_due(ORG, CONN) is False
    finally:
        task.cancel()
        for _ in range(link_transport.LINK_REDIS_SLOTS - 1):
            slots.release()


class _Session:
    """A stand-in session: ``tenant_session`` yields it, and nothing reads it."""


def _fake_db(monkeypatch, since: Any) -> list[str]:
    """``tenant_session``, the credential read and the row lock of
    :func:`mcp._write_link_state`, as fakes. The list names each act."""
    from gateway.connections import mcp, store

    acts: list[str] = []

    @contextlib.asynccontextmanager
    async def _session(_org: str) -> AsyncIterator[_Session]:
        yield _Session()

    async def _since(_db: Any, _org: str, _conn_id: str) -> Any:
        acts.append("credential")
        return since

    async def _lock(_db: Any, _org: str, _conn_id: str) -> Any:
        acts.append("lock")
        return _conn("connected", "link_no_poll")

    async def _set(_db: Any, _org: str, conn_id: str, status: str, code: Any) -> Any:
        acts.append(f"write:{status}:{code}")
        return _conn(status, code)

    async def _synced(*_a: Any) -> None:
        acts.append("synced")

    monkeypatch.setattr(mcp, "tenant_session", _session)
    monkeypatch.setattr(pairing, "live_credential_at", _since)
    monkeypatch.setattr(store, "lock_by_id", _lock)
    monkeypatch.setattr(store, "set_status", _set)
    monkeypatch.setattr(store, "mark_synced_at", _synced)
    return acts


async def test_a_live_credential_writes_nothing_and_takes_no_row_lock(monkeypatch) -> None:
    """LNK-4b part c: the read of a stale ``link_no_poll`` row takes the row
    lock only when it writes."""
    from datetime import UTC, datetime

    from gateway.connections import mcp

    now = time.time()
    acts = _fake_db(monkeypatch, datetime.fromtimestamp(now - 3600, tz=UTC))
    health = link.Health(at=now - 120, tally="up", version="0.1.0", copy_at=None)
    assert await mcp._write_link_state(ORG, _conn(last_error="link_no_poll"), health, now) is None
    assert acts == ["credential"]


async def test_an_ended_credential_moves_the_stale_row_to_link_revoked(monkeypatch) -> None:
    from gateway.connections import mcp

    now = time.time()
    acts = _fake_db(monkeypatch, None)
    health = link.Health(at=now - 120, tally="up", version="0.1.0", copy_at=None)
    written = await mcp._write_link_state(ORG, _conn(last_error="link_no_poll"), health, now)
    assert (written.status, written.last_error) == ("needs_reconnect", "link_revoked")
    assert acts == ["credential", "lock", "credential",
                    "write:needs_reconnect:link_revoked", "synced"]


async def test_a_url_only_read_touches_no_redis(lnk) -> None:
    from gateway.connections import mcp

    url_row = _url_conn()
    assert await mcp._link_pass(ORG, [url_row]) == [url_row]
    assert lnk.calls == {}


async def _door(path: str, cred: str, body: Any = None) -> httpx.Response:
    from agent_edge.app import create_app

    async with REAL_CLIENT(transport=httpx.ASGITransport(app=create_app()),
                           base_url="http://edge.test") as client:
        return await client.post(path, json=body if body is not None else {},
                                 headers={"authorization": f"Bearer {cred}"})


async def test_a_program_revoke_drops_the_row_from_the_run_at_once(lnk, monkeypatch) -> None:
    """LNK-4b part a (§3.8.12 row (j)): after a program revoke, the next run
    read leaves the row out at once. It does not wait 60 s for the health to
    age. Another connection of the org stays in the run."""
    from gateway.connections import mcp

    async def _write(_org: str, _conn: Any, _h: Any, _now: float) -> Any:
        return None

    monkeypatch.setattr(mcp, "_write_link_state", _write)
    for cred in (CRED, OTHER_CRED):
        assert (await _door("/connectors/link/poll", cred, POLL)).status_code == 200
    mine, other = _conn(), _conn(conn=OTHER_CONN)
    assert [c.id for c in await mcp._link_pass(ORG, [mine, other])] == [CONN, OTHER_CONN]
    assert (await _door("/connectors/link/revoke", CRED)).status_code == 200
    assert [c.id for c in await mcp._link_pass(ORG, [mine, other])] == [OTHER_CONN]


# ── D12: Disconnect deletes the link keys ───────────────────────────────────


async def test_forget_deletes_the_keys_of_one_connection_only(lnk) -> None:
    mine = await link.enqueue(ORG, CONN, method="POST", headers={}, body="{}")
    other = await link.enqueue(ORG, OTHER_CONN, method="POST", headers={}, body="{}")
    foreign = await link.enqueue(OTHER_ORG, CONN, method="POST", headers={}, body="{}")
    await _health(ORG, CONN)
    await _health(ORG, OTHER_CONN)
    await _health(OTHER_ORG, CONN)
    with tenant_redis.organization_scope(ORG):
        await tenant_redis.get_tenant_redis().set(link.reply_key(CONN, mine), "{}", ex=30)
    count = await link.forget(ORG, CONN)
    assert count == 4  # the queue, the health, one marker and one reply
    left = {*lnk.strings, *lnk.streams, *lnk.hashes}
    assert not [k for k in left if k.startswith(f"cc:{ORG}:lnk:") and f":{CONN}" in k]
    assert f"cc:{ORG}:lnk:p:{OTHER_CONN}:{other}" in left
    assert f"cc:{ORG}:lnk:h:{OTHER_CONN}" in left
    assert f"cc:{OTHER_ORG}:lnk:p:{CONN}:{foreign}" in left
    assert f"cc:{OTHER_ORG}:lnk:h:{CONN}" in left


async def test_remove_of_a_link_row_calls_forget_after_the_delete(monkeypatch) -> None:
    """``mcp.remove`` forgets the keys of a ``link`` row only, after its
    session ends, and a fault of the forget never fails the delete."""
    from gateway.connections import mcp, store

    order: list[str] = []

    class _Db:
        @contextlib.asynccontextmanager
        async def begin_nested(self) -> AsyncIterator[None]:
            yield

        async def execute(self, *_a: Any, **_k: Any) -> Any:
            class _R:
                rowcount = 0
            return _R()

    @contextlib.asynccontextmanager
    async def _session(_org: str) -> AsyncIterator[Any]:
        order.append("open")
        yield _Db()
        order.append("commit")

    async def _lock_org(_db: Any, _org: str) -> None:
        return None

    rows = {"tally": _conn(), "docs": _url_conn()}

    async def _lock_row(_db: Any, _org: str, provider: str, _app: str) -> Any:
        return rows[provider[len("mcp:"):]], None

    async def _delete(*_a: Any) -> bool:
        order.append("delete")
        return True

    forgot: list[tuple[str, str]] = []

    async def _forget(org: str, conn: str) -> int:
        order.append("forget")
        forgot.append((org, conn))
        raise ConnectionError("redis down")

    from acb_auth import connector_pairing

    monkeypatch.setattr(mcp, "tenant_session", _session)
    monkeypatch.setattr(connector_pairing, "lock_org", _lock_org)
    monkeypatch.setattr(store, "lock_row", _lock_row)
    monkeypatch.setattr(store, "delete", _delete)
    monkeypatch.setattr(link, "forget", _forget)
    assert await mcp.remove(ORG, "tally") is True
    assert order == ["open", "delete", "commit", "forget"]
    assert forgot == [(ORG, CONN)]
    order.clear()
    assert await mcp.remove(ORG, "docs") is True
    assert "forget" not in order


# ── No secret and no body in a log ──────────────────────────────────────────


async def test_no_log_line_holds_a_body_or_a_header_value(lnk, monkeypatch) -> None:
    import structlog
    from gateway.connections import link_transport

    monkeypatch.setattr(link, "DEADLINE_S", 1)
    client = await _client()
    secret = "secret-body-text-77"
    with structlog.testing.capture_logs() as logs:
        try:
            with pytest.raises(httpx.ReadTimeout):
                await client.post(link_transport.LINK_URL,
                                  json=_rpc("tools/call", name=secret),
                                  headers={"mcp-session-id": "sess-secret-123"})
        finally:
            await client.aclose()
    text = json.dumps(logs, default=str)
    assert secret not in text and "sess-secret-123" not in text
    assert any(e["event"] == "connector_link.call_timeout" for e in logs)


# ── The Business Central kind (BC-OP-4a, §3.8.15.7) ─────────────────────────

BC = {"kind": "business-central", "machine": "BC-PC"}


def _kind_conn(kind: str, conn: str = CONN) -> Any:
    from dataclasses import replace

    row = _conn(conn=conn)
    return replace(row, provider_meta={"transport": "link", "connector": {"kind": kind}})


def test_the_kind_of_a_row_reads_from_either_shape() -> None:
    from gateway import outbound_guard
    from orchestrator._maf_mcp import McpServer

    assert outbound_guard.connector_kind_of(_server(connector=dict(BC))) == "business-central"
    assert outbound_guard.connector_kind_of(
        McpServer(name="bc", url="", connector_kind="business-central")) == "business-central"
    assert outbound_guard.connector_kind_of(_server()) == ""
    assert outbound_guard.connector_kind_of(McpServer(name="t", url="")) == ""


async def test_a_bc_row_of_an_org_off_the_bc_flag_is_refused(lnk, monkeypatch) -> None:
    from gateway import outbound_guard

    monkeypatch.setattr(get_settings(), "bc_connector_orgs", OTHER_ORG, raising=False)
    with pytest.raises(outbound_guard.OutboundRefused) as caught:
        await outbound_guard.client_for(_server(connector=dict(BC)))
    assert caught.value.reason == "flag off"
    assert lnk.streams == {}


async def test_a_bc_row_of_an_org_on_the_bc_flag_gets_the_link(lnk, monkeypatch) -> None:
    from gateway import outbound_guard
    from gateway.connections import link_transport

    monkeypatch.setattr(get_settings(), "bc_connector_orgs", ORG, raising=False)
    client = await outbound_guard.client_for(_server(connector=dict(BC)))
    try:
        assert link_transport.describe(client) == (ORG, CONN)
    finally:
        await client.aclose()


async def test_a_tally_row_off_the_bc_flag_still_gets_the_link(lnk, monkeypatch) -> None:
    from gateway import outbound_guard
    from gateway.connections import link_transport

    monkeypatch.setattr(get_settings(), "bc_connector_orgs", "", raising=False)
    client = await outbound_guard.client_for(_server(connector={"kind": "tally"}))
    try:
        assert link_transport.describe(client) == (ORG, CONN)
    finally:
        await client.aclose()


async def test_the_run_read_drops_a_bc_row_of_an_org_off_the_bc_flag(lnk, monkeypatch) -> None:
    from gateway.connections import mcp

    async def _write(*_a: Any) -> Any:
        return None

    monkeypatch.setattr(mcp, "_write_link_state", _write)
    monkeypatch.setattr(get_settings(), "bc_connector_orgs", "", raising=False)
    tally, bc, url_row = _kind_conn("tally"), _kind_conn("business-central", OTHER_CONN), _url_conn()
    await _health(ORG, tally.id)
    await _health(ORG, bc.id)
    kept = await mcp._link_pass(ORG, [url_row, tally, bc])
    assert [c.id for c in kept] == [url_row.id, tally.id]
    # The BC row left before its health read: one read, for the Tally row.
    assert lnk.calls.get("hgetall", 0) == 1
    monkeypatch.setattr(get_settings(), "bc_connector_orgs", ORG, raising=False)
    kept = await mcp._link_pass(ORG, [url_row, tally, bc])
    assert [c.id for c in kept] == [url_row.id, tally.id, bc.id]


@pytest.mark.parametrize("link_filter", ["fresh", "flag"])
async def test_the_meta_read_drops_a_bc_row_of_an_org_off_the_bc_flag(
        lnk, monkeypatch, link_filter: str) -> None:
    from gateway.connections import mcp

    monkeypatch.setattr(get_settings(), "bc_connector_orgs", "", raising=False)
    tally, bc, url_row = _kind_conn("tally"), _kind_conn("business-central", OTHER_CONN), _url_conn()
    await _health(ORG, tally.id)
    await _health(ORG, bc.id)
    kept = await mcp._link_meta_pass(ORG, [url_row, tally, bc], link_filter)
    assert [c.id for c in kept] == [url_row.id, tally.id]
    monkeypatch.setattr(get_settings(), "bc_connector_orgs", "*", raising=False)
    kept = await mcp._link_meta_pass(ORG, [url_row, tally, bc], link_filter)
    assert [c.id for c in kept] == [url_row.id, tally.id, bc.id]


@pytest.mark.parametrize(("link_orgs", "bc_orgs", "named"), [
    ("", "", ["url"]),                                   # both flags off
    ("", ORG, ["url"]),                                  # LINK off: no link row of any kind
    (ORG, "", ["url", "tally"]),                         # BC off: the Tally row stays
    (ORG, ORG, ["url", "tally", "bc"]),                  # both on: each row is named
    (OTHER_ORG, OTHER_ORG, ["url"]),                     # the flags of another org
], ids=["both-off", "link-off", "bc-off", "both-on", "another-org"])
async def test_the_reconnect_read_names_no_link_row_that_a_flag_holds_dark(
        lnk, monkeypatch, link_orgs: str, bc_orgs: str, named: list[str]) -> None:
    """Task 5622: the chat's reconnect note reads this. It uses the gate of
    :func:`_link_meta_pass` with the ``"flag"`` filter."""
    from contextlib import asynccontextmanager
    from dataclasses import replace

    from gateway.connections import mcp

    rows = {"url": _url_conn(), "tally": _kind_conn("tally"),
            "bc": _kind_conn("business-central", OTHER_CONN)}
    parked = [replace(r, status=mcp.store.STATUS_NEEDS_RECONNECT) for r in rows.values()]
    connected = _kind_conn("tally", str(uuid.uuid4()))

    @asynccontextmanager
    async def _session(_org: str) -> AsyncIterator[None]:
        yield None

    async def _list(*_a: Any) -> list[Any]:
        return [*parked, connected]

    monkeypatch.setattr(mcp, "tenant_session", _session)
    monkeypatch.setattr(mcp.store, "list_by_prefix", _list)
    monkeypatch.setattr(get_settings(), "link_connector_orgs", link_orgs, raising=False)
    monkeypatch.setattr(get_settings(), "bc_connector_orgs", bc_orgs, raising=False)

    got = await mcp.needs_reconnect_meta(ORG)

    assert [s.connection_id for s in got] == [rows[n].id for n in named]
    # A parked row has no live program, so this read asks for no health.
    assert lnk.calls.get("hgetall", 0) == 0
