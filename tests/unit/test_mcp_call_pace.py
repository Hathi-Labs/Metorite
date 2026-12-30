"""Fence of the pace of the calls to one MCP server (task 7193).

Spec: ``project-docs/specs/chat_connected_systems.md`` §3.5, "The pace of the
calls". The flag is ``MCP_CALL_PACE_ORGS``.

The tests run the real ``attach_mcp_tools``, the real gate, the real MAF tool
and the real MCP SDK. Only the socket and the clock are fake. The first test
shows the fault: with the flag off, one 429 costs the turn its other reads.
"""
from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from acb_common import get_settings
from acb_common.tool_refusals import is_refusal
from gateway import outbound_guard
from orchestrator import _maf_mcp, _mcp_busy

from tests.unit._maf_mcp_fakes import native_agent

ORG = "11111111-1111-1111-1111-111111111111"
OTHER = "22222222-2222-2222-2222-222222222222"


class _Clock:
    """A clock that a sleep moves. Each sleep gives the loop a turn, and the
    clock goes to the end of the sleep that ends first."""

    def __init__(self) -> None:
        self.now, self.slept = 1_000.0, []
        self._ends: list[float] = []

    def install(self, monkeypatch: pytest.MonkeyPatch) -> _Clock:
        monkeypatch.setattr(_mcp_busy, "_now", lambda: self.now)
        monkeypatch.setattr(_mcp_busy, "_sleep", self.sleep)
        return self

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        end = self.now + seconds
        self._ends.append(end)
        try:
            await asyncio.sleep(0.02)
            while self.now < end:
                if end == min(self._ends):
                    self.now = end
                else:
                    await asyncio.sleep(0.005)
        finally:
            self._ends.remove(end)


class _Server:
    """An MCP server that takes *room* calls at a time and answers 429 to the
    rest. *refuse* tells it to answer 429 to the next calls of a tool."""

    def __init__(self, clock: _Clock, *, room: int = 99, retry_after: str | None = None,
                 hold_s: float = 0.03) -> None:
        self.clock, self.room, self.retry_after, self.hold_s = clock, room, retry_after, hold_s
        self.refuse: dict[str, int] = {}
        self.calls: list[tuple[str, str, float]] = []
        self.done: list[str] = []
        self.active = self.most = self.sessions = 0

    async def handle(self, request: httpx.Request) -> httpx.Response:
        sid = {"mcp-session-id": "s-1"}
        if request.method != "POST":
            return httpx.Response(204 if request.method == "DELETE" else 405)
        body = json.loads(request.content or b"{}")
        rid, method = body.get("id"), body.get("method")

        def result(value: dict[str, Any]) -> httpx.Response:
            return httpx.Response(200, headers=sid, json={
                "jsonrpc": "2.0", "id": rid, "result": value})

        if method == "initialize":
            self.sessions += 1
            return result({"protocolVersion": body["params"]["protocolVersion"],
                           "capabilities": {"tools": {}},
                           "serverInfo": {"name": "probe", "version": "1"}})
        if rid is None:
            return httpx.Response(202, headers=sid)
        if method == "tools/list":
            schema = {"type": "object", "properties": {"q": {"type": "string"}}}
            return result({"tools": [
                {"name": "read", "inputSchema": schema, "annotations": {"readOnlyHint": True}},
                {"name": "write", "inputSchema": schema,
                 "annotations": {"readOnlyHint": False, "destructiveHint": False}}]})
        if method != "tools/call":
            return result({})
        name, q = body["params"]["name"], body["params"]["arguments"].get("q", "")
        self.calls.append((name, q, self.clock.now))
        if self.refuse.get(name, 0) > 0 or self.active >= self.room:
            self.refuse[name] = self.refuse.get(name, 0) - 1
            headers = {"retry-after": self.retry_after} if self.retry_after else {}
            return httpx.Response(429, headers=headers, text="Too Many Requests")
        self.active += 1
        self.most = max(self.most, self.active)
        try:
            await asyncio.sleep(self.hold_s)
        finally:
            self.active -= 1
        self.done.append(q)
        return result({"content": [{"type": "text", "text": f"row {q}"}]})


class _Run:
    """One run of the chat: the real attach, and calls through its gate."""

    def __init__(self, tool: Any, gate: Any) -> None:
        self.tool, self.gate = tool, gate

    async def call(self, name: str, q: str) -> str:
        fn = next(f for f in self.tool._functions if f.name == f"odoo_{name}")
        ctx = SimpleNamespace(function=fn, arguments={"q": q}, result=None)

        async def _next() -> None:
            ctx.result = await fn.invoke(arguments=dict(ctx.arguments))

        await self.gate.process(ctx, _next)
        return ctx.result if isinstance(ctx.result, str) else "".join(
            str(getattr(c, "text", c)) for c in ctx.result)


@pytest.fixture
def clock(monkeypatch) -> _Clock:
    monkeypatch.setattr(_mcp_busy, "_BUSY", {})
    monkeypatch.setattr(get_settings(), "mcp_call_pace_orgs", "*", raising=False)
    return _Clock().install(monkeypatch)


@pytest.fixture
def attach(monkeypatch):
    """``async with attach(server) as run``."""
    @contextlib.asynccontextmanager
    async def _attach(server: _Server, *, org: str = ORG, connection_id: str = "conn-1"):
        async def _check(url: str) -> outbound_guard.Target:
            parsed = httpx.URL(url)
            return outbound_guard.Target(url=parsed, host=parsed.host, ip="93.184.216.34")

        monkeypatch.setattr(outbound_guard, "check_url", _check)
        monkeypatch.setattr(outbound_guard, "_mcp_inner_transport",
                            lambda: httpx.MockTransport(server.handle))
        opened: list[Any] = []
        agent = native_agent()
        row = _maf_mcp.McpServer(name="odoo", url="https://odoo.example.com/mcp",
                                 connection_id=connection_id)
        assert await _maf_mcp.attach_mcp_tools(
            agent, [row], opened, organization_id=org, member_present=True) == ["odoo"]
        gate = next(m for m in agent.middleware if isinstance(m, _maf_mcp.McpPermissionGate))
        try:
            yield _Run(opened[0][0], gate)
        finally:
            await _maf_mcp.close_mcp_tools(opened)

    return _attach


async def _all(*calls: Any) -> list[Any]:
    return await asyncio.wait_for(asyncio.gather(*calls, return_exceptions=True), 20)


# ── The fault, and the flag ─────────────────────────────────────────────────


async def test_flag_off_one_429_loses_the_other_reads(monkeypatch, clock, attach):
    """The path of main. When this test fails, the SDK no longer ends the
    session on a 429, so read §3.5 again."""
    monkeypatch.setattr(get_settings(), "mcp_call_pace_orgs", "", raising=False)
    monkeypatch.setattr(_maf_mcp, "REQUEST_TIMEOUT_S", 1)
    server = _Server(clock, hold_s=0.2)
    server.refuse["read"] = 1
    async with attach(server) as run:
        assert _maf_mcp._pace_of(run.tool) is None
        answers = await _all(*(run.call("read", str(i)) for i in range(6)))
    # The server refused ONE read. The other five are lost too.
    assert [a for a in answers if "row " in str(a)] == []


def test_the_flag_is_empty_by_default_and_reads_the_org(monkeypatch):
    from acb_common.flag_registry import FlagRegistry

    assert FlagRegistry.model_fields["mcp_call_pace_orgs"].default == ""
    for value, on in (("", False), (f" {ORG.upper()} , x", True), (OTHER, False), ("*", True)):
        monkeypatch.setattr(get_settings(), "mcp_call_pace_orgs", value, raising=False)
        assert _mcp_busy.pace_org_allowed(ORG) is on
        assert not _mcp_busy.pace_org_allowed(None) and not _mcp_busy.pace_org_allowed("")


# ── The answer is complete ──────────────────────────────────────────────────


async def test_parallel_reads_of_a_busy_server_give_a_complete_answer(clock, attach):
    """Done when 4. Mutation: drop the new try, and a row is missing."""
    server = _Server(clock, room=2)
    async with attach(server) as run:
        answers = await _all(*(run.call("read", f"r{i}") for i in range(6)))
        assert server.sessions == 1
    assert all(f"row r{i}" in a for i, a in enumerate(answers)), answers
    assert sorted(server.done) == [f"r{i}" for i in range(6)]
    assert len(server.calls) > 6  # the server did answer 429


async def test_the_limit_of_calls_falls_to_one_after_a_429(monkeypatch, clock, attach):
    """Done when 1."""
    server = _Server(clock)
    async with attach(server) as run:
        await _all(*(run.call("read", f"a{i}") for i in range(9)))
        assert server.most == _mcp_busy.MAX_PARALLEL
        server.refuse["read"] = 1
        await run.call("read", "b")
        server.most, first = 0, len(server.calls)
        # A call that waits for its place has not started, so its 24 seconds
        # have not either. Mutation: keep the limit at 4, and this fails.
        pace, started = _maf_mcp._pace_of(run.tool), []
        real = pace.send

        async def _send(*args: Any, **kwargs: Any) -> Any:
            if _mcp_busy._tool_call(args[1]):  # not a ping of MAF
                started.append(pace._active)
            return await real(*args, **kwargs)

        monkeypatch.setattr(pace, "send", _send)
        await _all(*(run.call("read", f"c{i}") for i in range(4)))
    assert server.most == 1 and started == [1, 1, 1, 1]
    times = [t for _n, _q, t in server.calls[first:]]
    assert all(b - a >= _mcp_busy.SPACE_S for a, b in itertools.pairwise(times)), times


async def test_the_next_run_starts_slowly_and_another_connection_does_not(clock, attach):
    server = _Server(clock)
    async with attach(server) as run:
        server.refuse["read"] = 1
        await run.call("read", "a")
    for connection_id, most in (("conn-1", 1), ("conn-2", _mcp_busy.MAX_PARALLEL)):
        server.most = 0
        async with attach(server, connection_id=connection_id) as run:
            await _all(*(run.call("read", str(i)) for i in range(6)))
        assert server.most == most
    clock.now += _mcp_busy.KEEP_S + 100
    server.most = 0
    async with attach(server) as run:
        await _all(*(run.call("read", str(i)) for i in range(6)))
    assert server.most == _mcp_busy.MAX_PARALLEL


# ── The waits ───────────────────────────────────────────────────────────────


async def test_the_wait_obeys_retry_after(clock, attach):
    server = _Server(clock, retry_after="7")
    server.refuse["read"] = 1
    async with attach(server) as run:
        assert "row a" in await run.call("read", "a")
    assert server.calls[1][2] - server.calls[0][2] == pytest.approx(7)


async def test_with_no_header_each_wait_is_twice_as_long(clock, attach):
    server = _Server(clock)
    server.refuse["read"] = 3
    async with attach(server) as run:
        assert "row a" in await run.call("read", "a")
    times = [t for _n, _q, t in server.calls]
    assert [b - a for a, b in itertools.pairwise(times)] == pytest.approx([2, 4, 8])


async def test_a_long_retry_after_answers_at_once_and_names_the_part(clock, attach):
    """Done when 3. The next request would start after the cap of the call."""
    server = _Server(clock, retry_after="300")
    server.refuse["read"] = 1
    async with attach(server) as run:
        text = await run.call("read", "a")
        assert len(server.calls) == 1 and clock.slept == []
        assert is_refusal(text) and "odoo is busy" in text and "about 5 minutes" in text
        assert "name the part that is missing" in text
        assert server.sessions == 1


async def test_a_read_ends_after_the_tries_and_the_others_live(clock, attach):
    server = _Server(clock)
    server.refuse["read"] = 99
    async with attach(server) as run:
        text = await run.call("read", "a")
        assert len(server.calls) == _mcp_busy.READ_TRIES
        assert f"tried {_mcp_busy.READ_TRIES} times" in text
        assert _maf_mcp.REQUEST_TIMEOUT_S > _mcp_busy.CALL_S
        assert "row w" in await run.call("write", "w")
        assert server.sessions == 1


async def test_a_run_has_a_cap_of_waits(monkeypatch, clock, attach):
    """Mutation: drop the test of ``RUN_WAIT_S``, and this fails."""
    monkeypatch.setattr(_maf_mcp, "ERROR_RETRY_MAX", 99)
    server = _Server(clock)
    server.refuse["read"] = 999
    async with attach(server) as run:
        pace = _maf_mcp._pace_of(run.tool)
        for i in range(12):
            await run.call("read", str(i))
        assert _mcp_busy.RUN_WAIT_S / 2 < pace._waited <= _mcp_busy.RUN_WAIT_S
        sent, pace._waited = len(server.calls), _mcp_busy.RUN_WAIT_S
        pace._next_at = clock.now + 5
        text = await run.call("read", "early")
        assert len(server.calls) == sent and "sent no request" in text
        clock.now += 30  # the pause of the server is over
        await run.call("read", "late")
        assert [q for _n, q, _t in server.calls[sent:]] == ["late"]


# ── A write ─────────────────────────────────────────────────────────────────


async def test_a_write_is_never_sent_twice(clock, attach):
    """Done when 2. Mutation: read every tool as a read, and this fails."""
    server = _Server(clock, retry_after="1")
    server.refuse["write"] = 1
    async with attach(server) as run:
        text = await run.call("write", "w")
        assert [n for n, _q, _t in server.calls] == ["write"]
        assert "It may have been done" in text and "Do not call this tool again" in text
        assert "row a" in await run.call("read", "a")
        assert server.sessions == 1


async def test_a_write_beside_a_busy_read(clock, attach):
    """The write starts, and then the read gets a 429. A short wait: the write
    goes out one time. A long wait: it does not go out, and the text says so."""
    for retry_after, sent in (("1", 1), (None, 1), ("10", 0)):
        server = _Server(clock, retry_after=retry_after)
        server.refuse["read"] = 1
        async with attach(server, connection_id=f"conn-{retry_after}") as run:
            read, write = await _all(run.call("read", "a"), run.call("write", "w"))
        assert "row a" in read
        assert [n for n, _q, _t in server.calls].count("write") == sent
        assert ("row w" if sent else "sent no request") in write


# ── A generic tool (task 7321) ──────────────────────────────────────────────


def _request(name: str, op: Any) -> httpx.Request:
    return httpx.Request("POST", "https://x.example/mcp", content=json.dumps({
        "jsonrpc": "2.0", "id": 7, "method": "tools/call",
        "params": {"name": name, "arguments": {"operation_id": op}}}).encode())


async def test_a_generic_tool_goes_again_only_for_an_operation_that_reads(clock):
    """Mutation: note the tool and not the operation, and the write goes out
    more than one time."""
    pace = _mcp_busy.Pace("odoo", "c", lambda _n: False)
    pace.note_read("call_operation", {"operation_id": "listInvoices"})
    sent: list[bytes] = []

    async def _inner(request: Any, **_kw: Any) -> httpx.Response:
        sent.append(request.content)
        return httpx.Response(429, headers={"retry-after": "1"})

    for name, op, count in (("call_operation", "listInvoices", _mcp_busy.READ_TRIES),
                            ("call_operation", "createInvoice", 1), ("call_operation", None, 1),
                            ("other_tool", "listInvoices", 1)):
        sent.clear()
        await pace.send(_inner, _request(name, op))
        assert len(sent) == count, (name, op)


# ── The edges ───────────────────────────────────────────────────────────────


async def test_a_stop_frees_the_place_of_the_call(clock, attach):
    server = _Server(clock, hold_s=5)
    async with attach(server) as run:
        pace = _maf_mcp._pace_of(run.tool)
        tasks = [asyncio.ensure_future(run.call("read", str(i))) for i in range(6)]
        await asyncio.sleep(0.2)
        assert pace._active == _mcp_busy.MAX_PARALLEL and len(pace._waiters) == 2
        for t in tasks[:5]:
            t.cancel()
        await asyncio.gather(*tasks[:5], return_exceptions=True)
        await asyncio.sleep(0.05)
        assert pace._active == 1 and pace._waiters == []
        tasks[5].cancel()
        await asyncio.gather(tasks[5], return_exceptions=True)
        assert pace._active == 0


async def test_a_stop_in_the_wait_of_a_busy_server_frees_the_place(clock, monkeypatch):
    pace = _mcp_busy.Pace("odoo", "conn-1", lambda _n: True)
    pace._note_busy()
    pace._next_at = clock.now + 5

    async def _forever(_s: float) -> None:
        await asyncio.sleep(60)

    async def _enter() -> None:
        async with pace.slot():
            raise AssertionError("the wait did not end")

    monkeypatch.setattr(_mcp_busy, "_sleep", _forever)
    task = asyncio.ensure_future(_enter())
    await asyncio.sleep(0.01)
    assert pace._active == 1
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert pace._active == 0


# ── The real clock: the timer of the SDK runs too ───────────────────────────


@pytest.fixture
def real_clock(monkeypatch) -> Any:
    """The real clock, with each time of the module and the SDK at a tenth."""
    monkeypatch.setattr(_mcp_busy, "_BUSY", {})
    monkeypatch.setattr(get_settings(), "mcp_call_pace_orgs", "*", raising=False)
    monkeypatch.setattr(_maf_mcp, "REQUEST_TIMEOUT_S", 3)
    for name in ("CALL_S", "SPACE_S", "FIRST_WAIT_S", "WRITE_WAIT_S"):
        monkeypatch.setattr(_mcp_busy, name, getattr(_mcp_busy, name) / 10)

    class _Real:
        @property
        def now(self) -> float:
            return _mcp_busy._now()

    return _Real()


async def test_a_call_that_never_ends_does_not_stop_the_next_ones(real_clock, attach):
    """Review of PR 5461 (P1). Mutation: hold a lock while the request runs,
    and each later call answers "busy" with no request."""
    server = _Server(real_clock)
    async with attach(server) as run:
        server.refuse["read"] = 1
        assert "row a" in await run.call("read", "a")
        server.hold_s = 60
        await _all(run.call("read", "hangs"))
        server.hold_s = 0.01
        assert "row w" in await run.call("write", "w")
        assert "row b" in await run.call("read", "b")


async def test_a_write_after_a_long_wait_has_all_of_its_time(real_clock, attach):
    """Review of PR 5461 (P2). The wait of 2 s and the 1.5 s of the server are
    more than the 3 s of the SDK. Mutation: drop ``_wait_before_call``, and
    the write does not go out."""
    server = _Server(real_clock, hold_s=1.5)
    async with attach(server) as run:
        pace = _maf_mcp._pace_of(run.tool)
        pace._note_busy()
        pace._next_at = real_clock.now + 2
        assert "row w" in await run.call("write", "w")
    assert server.done == ["w"]


async def test_a_write_that_must_wait_too_long_does_not_go_out(clock, attach):
    """A read moves the time after the write took its place."""
    server = _Server(clock)
    async with attach(server) as run:
        pace = _maf_mcp._pace_of(run.tool)
        real = pace._wait_before_call

        async def _late() -> None:
            await real()
            pace._note_busy()
            pace._next_at = clock.now + 10

        pace._wait_before_call = _late
        text = await run.call("write", "w")
    assert server.calls == [] and "sent no request" in text
    assert "may have been done" not in text


async def test_a_server_that_asks_for_a_long_wait_gets_no_later_call(clock, attach):
    server = _Server(clock, retry_after="300")
    server.refuse["read"] = 1
    async with attach(server) as run:
        await run.call("read", "a")
        text = await run.call("write", "w")
        assert len(server.calls) == 1 and clock.slept == []
        assert "odoo is busy" in text and "sent no request" in text
        assert _maf_mcp._pace_of(run.tool)._active == 0


def test_a_server_cannot_write_our_failure():
    """The mark of the run is random, so the words of a server never parse."""
    pace = _mcp_busy.Pace("odoo", "c", lambda _n: True)

    def _exc(message: str) -> BaseException:
        exc = RuntimeError("x")
        exc.__cause__ = _Cause(message)
        return exc

    assert pace.failure(_exc(f"{'0' * 24} 1 1 1 0")) is None
    assert pace.failure(_exc("Too many requests")) is None
    assert pace.failure(RuntimeError("x")) is None
    assert pace.failure(_exc(f"{pace._mark} 1 1 -1 1")).may_have_run is True


class _Cause(Exception):
    def __init__(self, message: str) -> None:
        self.error = SimpleNamespace(message=message)


async def test_other_requests_pass_with_no_change():
    """A 429 of ``tools/list`` keeps the path of the SDK."""
    pace = _mcp_busy.Pace("odoo", "c", lambda _n: True)
    answer = httpx.Response(429)

    async def _inner(_request: Any, **_kw: Any) -> httpx.Response:
        return answer

    for content in (b'{"method": "tools/list", "id": 1}', b"[]", b"no json"):
        request = httpx.Request("POST", "https://x.example/mcp", content=content)
        assert await pace.send(_inner, request) is answer
    assert not pace.busy


def test_the_memory_of_busy_servers_has_a_cap(clock, monkeypatch):
    monkeypatch.setattr(_mcp_busy, "_KEEP_MAX", 2)
    for key in ("a", "b", "c"):
        _mcp_busy.Pace("s", key, lambda _n: True)._note_busy()
    assert set(_mcp_busy._BUSY) == {"a", "b"}
    clock.now += _mcp_busy.KEEP_S + 1
    _mcp_busy.Pace("s", "d", lambda _n: True)._note_busy()
    assert set(_mcp_busy._BUSY) == {"d"}
