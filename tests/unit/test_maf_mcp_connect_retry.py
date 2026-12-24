"""CSY-11 (task 5298): the MCP servers of a turn connect at the same time, with one retry.

Spec: ``project-docs/specs/chat_connected_systems.md`` §3.6 and §8.2 row CSY-11.

Run 66afa476 (2026-12-05) lost Shaurrya's server: its handshake took 12.4 s, and
``attach_mcp_tools`` gave each server 10 s, one after another, with no retry.
With ``MCP_CONNECT_RETRY_ORGS`` on, every server connects at the same time
within ``MCP_STEP_BUDGET_S``. A timeout or a transport fault gets ONE more try
in the time that is left. A 401, a 403, a guard refusal and a Stop get none.

Each server is an in-process ``httpx.MockTransport`` under the REAL pinned
client and the REAL ``MCPStreamableHTTPTool``, as in
``test_maf_mcp_lifecycle.py``. No fence reads a wall clock against a budget
(the lesson of #921). A held budget fires at an event (:class:`_Clock`), the
clock of the step is scripted (``_maf_mcp._now``), and the overlap of two
connects is proved by the order of the events.

| Row | Acceptance | Fence |
|---|---|---|
| R1 | A server that takes 12 s on the first connect and 1 s on the second attaches | ``test_a_slow_first_connect_attaches_on_the_retry`` |
| R2 | Two servers that each take 6 s cost about 6 s, not 12 | ``test_two_servers_connect_at_the_same_time`` |
| R3 | A 401 marks ``reconnect`` and makes no retry | ``test_a_401_marks_reconnect_and_makes_no_retry`` |
| R4 | A refused URL makes no retry | ``test_a_refused_url_makes_no_retry`` |
| R5 | A Stop closes every client, also of a connect that ended | ``test_a_stop_during_the_connects_closes_every_client`` |
| R6 | With the flag off, the path of main: one after another, 10 s each, no retry | ``test_flag_off_connects_in_turn_and_never_retries`` |
| R7 | A server past the cap of 8 is never contacted while 8 servers before it can still attach | ``test_a_server_past_the_cap_is_never_contacted``, ``test_a_hanging_server_past_the_cap_holds_nothing``, ``test_one_of_the_first_eight_fails_and_the_ninth_attaches``, ``test_a_clash_frees_its_slot_for_the_next_server`` |
| R8 | The step is a wall: the URL check and the client of a try are inside it | ``test_the_wall_of_the_step_bounds_a_slow_client_on_the_retry`` |
| R9 | A Stop in the close between the tries still closes the first try | ``test_a_stop_in_the_close_between_tries_still_closes_the_first_try`` |
| R10 | A server that the step never contacts gets no failure reason and no record | ``test_a_server_that_the_step_never_contacts_is_not_blamed`` |
| R11 | CSY-14: the wall of the step during a handshake is a timeout, not a fault from inside the server | ``test_the_wall_during_a_handshake_is_a_timeout`` |
"""
from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
import structlog

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("mcp", reason="mcp not installed")

from acb_common import get_settings
from gateway import outbound_guard
from orchestrator import _maf_mcp

from tests.unit._maf_mcp_fakes import RegistrySpy, native_agent, row, set_flag

ORG = "aaaaaaaa-0000-0000-0000-0000000000c1"
#: A budget that only :meth:`_Clock.fire` spends. It stands for the 10 s of
#: ``CONNECT_BUDGET_S``. No real budget is this long.
HELD_S = 1001.0
#: A guard against a hang only. A fence passes on the order of its events.
LONG_S = 30.0


def _init_result(body: dict[str, Any]) -> dict[str, Any]:
    return {
        "protocolVersion": body["params"]["protocolVersion"],
        "capabilities": {"tools": {}}, "serverInfo": {"name": "probe", "version": "1"},
    }


class _Fleet:
    """MCP servers behind ONE mock transport, one for each host.

    ``plans[host]`` names what each ``initialize`` of that host does, in turn.
    The last step repeats. ``ok`` answers, ``hang`` holds until the request is
    cancelled, ``401`` refuses the sign-in, ``drop`` raises a transport fault,
    ``redirect`` answers 302, which the guard refuses, and ``meet`` waits until each ``meet`` host has started its own."""

    def __init__(self, plans: dict[str, list[str]], *,
                 on_hang: Callable[[str], None] | None = None,
                 on_drop: Callable[[str], None] | None = None,
                 refuse: frozenset[str] = frozenset()) -> None:
        self.plans = plans
        self.on_hang = on_hang
        self.on_drop = on_drop
        self.refuse = refuse
        self.inits: dict[str, int] = dict.fromkeys(plans, 0)
        self.checks: dict[str, int] = {}
        self.events: list[str] = []
        self.met: set[str] = set()
        self.all_met = asyncio.Event()

    async def handle(self, request: httpx.Request) -> httpx.Response:
        # The pinned client sends to the IP, and the Host header keeps the name.
        host = request.headers.get("host", "").split(".")[0]
        sid = {"mcp-session-id": f"s-{host}"}
        if request.method == "DELETE":
            return httpx.Response(204)
        if request.method == "GET":
            return httpx.Response(405)
        body = json.loads(request.content or b"{}")
        rid, method = body.get("id"), body.get("method")
        if method == "initialize":
            n = self.inits[host]
            self.inits[host] = n + 1
            plan = self.plans[host]
            step = plan[min(n, len(plan) - 1)]
            self.events.append(f"{host}.start")
            if step == "hang":
                if self.on_hang is not None:
                    self.on_hang(host)
                try:
                    await asyncio.Event().wait()  # no answer, ever
                except asyncio.CancelledError:
                    self.events.append(f"{host}.cancelled")
                    raise
            if step == "401":
                return httpx.Response(401, json={"error": "unauthorized"})
            if step == "drop":
                if self.on_drop is not None:
                    self.on_drop(host)
                raise httpx.ConnectError("the server dropped the connection")
            if step == "redirect":
                return httpx.Response(302, headers={"location": "https://x.example.com/"})
            if step == "meet":
                self.met.add(host)
                if self.met >= {h for h, p in self.plans.items() if "meet" in p}:
                    self.all_met.set()
                await asyncio.wait_for(self.all_met.wait(), LONG_S)
            self.events.append(f"{host}.end")
            return httpx.Response(200, headers=sid, json={
                "jsonrpc": "2.0", "id": rid, "result": _init_result(body)})
        if rid is None:
            return httpx.Response(202, headers=sid)
        if method == "tools/list":
            tools = [{"name": "t", "inputSchema": {"type": "object"}}]
            return httpx.Response(200, headers=sid, json={
                "jsonrpc": "2.0", "id": rid, "result": {"tools": tools}})
        return httpx.Response(200, headers=sid, json={"jsonrpc": "2.0", "id": rid, "result": {}})

    def install(self, monkeypatch: pytest.MonkeyPatch) -> _Fleet:
        async def _check(url: str) -> outbound_guard.Target:
            parsed = httpx.URL(url)
            host = parsed.host.split(".")[0]
            self.checks[host] = self.checks.get(host, 0) + 1
            if host in self.refuse:
                raise outbound_guard.OutboundRefused(parsed.host, "private address")
            return outbound_guard.Target(url=parsed, host=parsed.host, ip="93.184.216.34")

        monkeypatch.setattr(outbound_guard, "check_url", _check)
        monkeypatch.setattr(outbound_guard, "_mcp_inner_transport",
                            lambda: httpx.MockTransport(self.handle))
        return self


class _Clock:
    """``asyncio`` as ``_maf_mcp`` reads it, with two changes.

    Each timeout records its delay in ``made``. A timeout of a HELD delay
    never fires by the clock: the fence fires it at an event with :meth:`fire`."""

    def __init__(self, *held: float) -> None:
        self.held = set(held)
        self.made: list[float] = []
        self._cms: list[tuple[float, Any]] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(asyncio, name)

    def timeout(self, delay: float | None) -> Any:
        if delay is not None:
            self.made.append(delay)
        if delay not in self.held:
            return asyncio.timeout(delay)
        cm = asyncio.timeout(None)
        self._cms.append((delay, cm))
        return cm

    def fire(self, delay: float) -> None:
        now = asyncio.get_running_loop().time()
        for held, cm in self._cms:
            if held == delay and not cm.expired():
                with contextlib.suppress(RuntimeError):  # not entered, or done
                    cm.reschedule(now)

    def install(self, monkeypatch: pytest.MonkeyPatch) -> _Clock:
        monkeypatch.setattr(_maf_mcp, "asyncio", self)
        return self


def _servers(*names: str, **kw: Any) -> list[_maf_mcp.McpServer]:
    return [_maf_mcp.McpServer(name=n, url=f"https://{n}.example.com/mcp", **kw) for n in names]


def _retry_on(monkeypatch: pytest.MonkeyPatch, value: str = "*") -> None:
    monkeypatch.setattr(get_settings(), "mcp_connect_retry_orgs", value, raising=False)


def _scripted_now(monkeypatch: pytest.MonkeyPatch, *times: float) -> None:
    """``_maf_mcp._now`` gives *times* in turn: the start of the step, the
    first try of the server, then its retry."""
    it = iter(times)
    monkeypatch.setattr(_maf_mcp, "_now", lambda: next(it))


def _connect_budgets(clock: _Clock) -> list[float]:
    """The budget of each connect. A close budget is :data:`LONG_S` here."""
    return [d for d in clock.made if d != LONG_S]


def _retries(logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in logs if e["event"] == "mcp.connect_retry"]


def _live(prefix: str) -> list[str]:
    return [t.get_name() for t in asyncio.all_tasks()
            if t.get_name().startswith(prefix) and not t.done()]


@pytest.fixture
def long_closes(monkeypatch):
    monkeypatch.setattr(_maf_mcp, "CLOSE_BUDGET_S", LONG_S)
    monkeypatch.setattr(_maf_mcp, "STOP_WAIT_S", LONG_S)


# ── The flag ────────────────────────────────────────────────────────────────


def test_the_flag_reads_the_org_list(monkeypatch):
    _retry_on(monkeypatch, "")
    assert not _maf_mcp.connect_retry_org_allowed(ORG)
    _retry_on(monkeypatch, f" {ORG.upper()} , other")
    assert _maf_mcp.connect_retry_org_allowed(ORG)
    assert not _maf_mcp.connect_retry_org_allowed("globex")
    _retry_on(monkeypatch, "*")
    assert _maf_mcp.connect_retry_org_allowed("globex")
    assert not _maf_mcp.connect_retry_org_allowed(None)
    assert not _maf_mcp.connect_retry_org_allowed("")


async def test_the_run_passes_its_own_org_to_the_attach(monkeypatch):
    """The org that reads the flag is the run's org, never request input."""
    set_flag(monkeypatch, "*")
    RegistrySpy([row("srv-a", org=ORG)]).install(monkeypatch)
    seen: list[Any] = []

    async def _attach(_agent: Any, _servers: Any, _opened: Any, **kw: Any) -> list[str]:
        seen.append(kw.get("organization_id"))
        return []

    monkeypatch.setattr(_maf_mcp, "attach_mcp_tools", _attach)
    from orchestrator._tool_injection import _inject_mcp_servers

    await _inject_mcp_servers(native_agent(), "apis-config", organization_id=ORG, opened=[])
    assert seen == [ORG]


# ── R1: the retry ───────────────────────────────────────────────────────────


@pytest.mark.usefixtures("long_closes")
async def test_a_slow_first_connect_attaches_on_the_retry(monkeypatch):
    """The first connect runs past its 10 s (fired at the event). The retry
    gets the 5 s that are left of the 15 s step, and attaches."""
    clock = _Clock(HELD_S).install(monkeypatch)
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", HELD_S)
    _scripted_now(monkeypatch, 0.0, 0.0, 10.0)
    _retry_on(monkeypatch)
    fleet = _Fleet({"slow": ["hang", "ok"]},
                   on_hang=lambda _h: clock.fire(HELD_S)).install(monkeypatch)
    agent, opened, failures = native_agent(), [], {}
    with structlog.testing.capture_logs() as logs:
        names = await _maf_mcp.attach_mcp_tools(agent, _servers("slow"), opened,
                                                failures=failures, organization_id=ORG)
    try:
        assert names == ["slow"] and failures == {}
        assert fleet.inits == {"slow": 2}
        # Each try runs inside the wall of the step: 15 s, then the 5 s left.
        # The first connect had its whole budget. The retry had the time left.
        assert _connect_budgets(clock) == [15.0, HELD_S, 5.0, 5.0], clock.made
        assert [(e["name"], e["reason"], e["outcome"]) for e in _retries(logs)] == [
            ("slow", "TimeoutError", "connected")]
        assert not [e for e in logs if e["event"] == "mcp.unreachable"]
    finally:
        await _maf_mcp.close_mcp_tools(opened)
    assert _live("mcp-lifecycle") == []


@pytest.mark.usefixtures("long_closes")
async def test_a_transport_fault_gets_one_retry(monkeypatch):
    _retry_on(monkeypatch)
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", LONG_S)
    fleet = _Fleet({"flaky": ["drop", "ok"]}).install(monkeypatch)
    agent, opened = native_agent(), []
    with structlog.testing.capture_logs() as logs:
        names = await _maf_mcp.attach_mcp_tools(agent, _servers("flaky"), opened,
                                                organization_id=ORG)
    try:
        assert names == ["flaky"]
        assert fleet.inits == {"flaky": 2}
        assert [e["outcome"] for e in _retries(logs)] == ["connected"]
        # The fault watch ends with the connect, so no call of the run is watched.
        assert "send" not in vars(opened[0][1])
    finally:
        await _maf_mcp.close_mcp_tools(opened)


@pytest.mark.usefixtures("long_closes")
async def test_a_retry_that_fails_too_leaves_the_server_out(monkeypatch):
    # The retry gets the 5 s that are left. Its budget fires at the event too.
    clock = _Clock(HELD_S, 5.0).install(monkeypatch)
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", HELD_S)
    _scripted_now(monkeypatch, 0.0, 0.0, 10.0)
    _retry_on(monkeypatch)
    fleet = _Fleet({"down": ["hang"]},
                   on_hang=lambda _h: (clock.fire(HELD_S), clock.fire(5.0))).install(monkeypatch)
    agent, opened, failures = native_agent(), [], {}
    with structlog.testing.capture_logs() as logs:
        names = await _maf_mcp.attach_mcp_tools(agent, _servers("down"), opened,
                                                failures=failures, organization_id=ORG)
    assert names == [] and opened == [] and failures == {"down": "unreachable"}
    assert fleet.inits == {"down": 2}
    assert [e["outcome"] for e in _retries(logs)] == ["failed"]
    assert len([e for e in logs if e["event"] == "mcp.unreachable"]) == 1
    assert _live("mcp-lifecycle") == []


@pytest.mark.usefixtures("long_closes")
async def test_no_retry_starts_without_time_left(monkeypatch):
    """14.5 s of the 15 s step are gone, so the retry would have 0.5 s."""
    clock = _Clock(HELD_S).install(monkeypatch)
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", HELD_S)
    _scripted_now(monkeypatch, 0.0, 0.0, 14.5)
    _retry_on(monkeypatch)
    fleet = _Fleet({"late": ["hang", "ok"]},
                   on_hang=lambda _h: clock.fire(HELD_S)).install(monkeypatch)
    agent, opened, failures = native_agent(), [], {}
    with structlog.testing.capture_logs() as logs:
        names = await _maf_mcp.attach_mcp_tools(agent, _servers("late"), opened,
                                                failures=failures, organization_id=ORG)
    assert names == [] and failures == {"late": "unreachable"}
    assert fleet.inits == {"late": 1}
    assert [e["outcome"] for e in _retries(logs)] == ["no_time"]
    assert _live("mcp-lifecycle") == []


# ── R2: at the same time ────────────────────────────────────────────────────


@pytest.mark.usefixtures("long_closes")
async def test_two_servers_connect_at_the_same_time(monkeypatch):
    """Each ``initialize`` answers only when BOTH have started. So the setup
    costs the slower handshake, not the sum: one after another, the first
    would wait for ever. The cap and the clash check keep the name order."""
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", LONG_S)
    _retry_on(monkeypatch)
    fleet = _Fleet({"zeta": ["meet"], "alpha": ["meet"]}).install(monkeypatch)
    agent, opened = native_agent(), []
    names = await _maf_mcp.attach_mcp_tools(agent, _servers("zeta", "alpha"), opened,
                                            organization_id=ORG)
    try:
        assert names == ["alpha", "zeta"]
        assert [t.name for t, _c in opened] == ["alpha", "zeta"]
        starts = [i for i, e in enumerate(fleet.events) if e.endswith(".start")]
        ends = [i for i, e in enumerate(fleet.events) if e.endswith(".end")]
        assert max(starts) < min(ends), fleet.events
    finally:
        await _maf_mcp.close_mcp_tools(opened)


def _names_of(count: int) -> list[str]:
    return [f"s{i}" for i in range(1, count + 1)]


@pytest.mark.usefixtures("long_closes")
async def test_a_server_past_the_cap_is_never_contacted(monkeypatch):
    """Nine healthy servers: the first eight attach, and the ninth gets no
    URL check and no ``initialize``."""
    # A cap of 8 (CAPS-2 raised the real one to 20). The case is the connect
    # order at the cap, not the value of the cap.
    monkeypatch.setattr(_maf_mcp, "MAX_SERVERS", 8)
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", LONG_S)
    _retry_on(monkeypatch)
    names = _names_of(9)
    fleet = _Fleet({n: ["ok"] for n in names}).install(monkeypatch)
    agent, opened = native_agent(), []
    with structlog.testing.capture_logs() as logs:
        got = await _maf_mcp.attach_mcp_tools(agent, _servers(*names), opened,
                                              organization_id=ORG)
    try:
        assert got == names[:8]
        assert fleet.inits["s9"] == 0 and "s9" not in fleet.checks
        cap = [e for e in logs if e["event"] == "mcp.server_cap"]
        assert cap and cap[0]["left_out"] == ["s9"]
    finally:
        await _maf_mcp.close_mcp_tools(opened)


@pytest.mark.usefixtures("long_closes")
async def test_a_hanging_server_past_the_cap_holds_nothing(monkeypatch):
    """Eight healthy servers come first in name order, and ``s9`` would hang.
    The attach never contacts it, so it never waits on it."""
    # A cap of 8 (CAPS-2 raised the real one to 20). The case is the connect
    # order at the cap, not the value of the cap.
    monkeypatch.setattr(_maf_mcp, "MAX_SERVERS", 8)
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", LONG_S)
    _retry_on(monkeypatch)
    names = _names_of(9)
    fleet = _Fleet({**{n: ["ok"] for n in names[:8]}, "s9": ["hang"]}).install(monkeypatch)
    agent, opened = native_agent(), []
    got = await _maf_mcp.attach_mcp_tools(agent, _servers(*names), opened,
                                          organization_id=ORG)
    try:
        assert got == names[:8]
        assert fleet.inits["s9"] == 0
        assert "s9.start" not in fleet.events
    finally:
        await _maf_mcp.close_mcp_tools(opened)


@pytest.mark.usefixtures("long_closes")
@pytest.mark.parametrize("fault", ["refused", "401"])
async def test_one_of_the_first_eight_fails_and_the_ninth_attaches(monkeypatch, fault):
    # A cap of 8 (CAPS-2 raised the real one to 20). The case is the connect
    # order at the cap, not the value of the cap.
    monkeypatch.setattr(_maf_mcp, "MAX_SERVERS", 8)
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", LONG_S)
    _retry_on(monkeypatch)
    names = _names_of(9)
    plans = {n: ["ok"] for n in names}
    if fault == "401":
        plans["s1"] = ["401"]
    fleet = _Fleet(plans, refuse=frozenset({"s1"} if fault == "refused" else ())
                   ).install(monkeypatch)
    agent, opened = native_agent(), []
    with structlog.testing.capture_logs() as logs:
        got = await _maf_mcp.attach_mcp_tools(agent, _servers(*names), opened,
                                              organization_id=ORG)
    try:
        assert got == names[1:]
        assert fleet.inits["s9"] == 1
        assert not [e for e in logs if e["event"] == "mcp.server_cap"]
    finally:
        await _maf_mcp.close_mcp_tools(opened)


@pytest.mark.usefixtures("long_closes")
async def test_a_server_that_the_step_never_contacts_is_not_blamed(monkeypatch):
    """``s0`` fails at 14.5 s of the step (a scripted clock), and its retry
    finds no time left. Then ``s8`` and ``s9`` get their turn with 0.5 s left,
    so nothing contacts them. They get no failure reason and no failure
    record: only ``s0`` failed."""
    # A cap of 8 (CAPS-2 raised the real one to 20). The case is the connect
    # order at the cap, not the value of the cap.
    monkeypatch.setattr(_maf_mcp, "MAX_SERVERS", 8)
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", LONG_S)
    now = {"t": 0.0}
    monkeypatch.setattr(_maf_mcp, "_now", lambda: now["t"])
    _retry_on(monkeypatch)
    names = [f"s{i}" for i in range(10)]
    fleet = _Fleet({**{n: ["ok"] for n in names}, "s0": ["drop"]},
                   on_drop=lambda _h: now.update(t=14.5)).install(monkeypatch)
    recorded: list[str] = []
    monkeypatch.setattr(_maf_mcp, "_record_mcp_failure",
                        lambda _exc, name: recorded.append(name))
    agent, opened, failures = native_agent(), [], {}
    with structlog.testing.capture_logs() as logs:
        got = await _maf_mcp.attach_mcp_tools(agent, _servers(*names), opened,
                                              failures=failures, organization_id=ORG)
    try:
        assert got == names[1:8]
        assert failures == {"s0": "unreachable"} and recorded == ["s0"]
        assert fleet.inits["s8"] == 0 and fleet.inits["s9"] == 0
        assert [e["name"] for e in logs if e["event"] == "mcp.server_no_time"] == ["s8", "s9"]
        assert [e["name"] for e in logs if e["event"] == "mcp.unreachable"] == ["s0"]
    finally:
        await _maf_mcp.close_mcp_tools(opened)


@pytest.mark.usefixtures("long_closes")
async def test_a_clash_frees_its_slot_for_the_next_server(monkeypatch):
    """With a cap of 2, ``bravo`` clashes with a name that the agent holds.
    Only then does ``charlie`` start, and it takes the free slot."""
    monkeypatch.setattr(_maf_mcp, "MAX_SERVERS", 2)
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", LONG_S)
    monkeypatch.setattr(_maf_mcp, "_names_held", lambda _agent: {"bravo_t"})
    _retry_on(monkeypatch)
    fleet = _Fleet({"alpha": ["ok"], "bravo": ["ok"], "charlie": ["ok"]}).install(monkeypatch)
    agent, opened = native_agent(), []
    with structlog.testing.capture_logs() as logs:
        got = await _maf_mcp.attach_mcp_tools(
            agent, _servers("charlie", "bravo", "alpha"), opened, organization_id=ORG)
    try:
        assert got == ["alpha", "charlie"]
        assert [e["name"] for e in logs if e["event"] == "mcp.name_collision"] == ["bravo"]
        assert fleet.events.index("charlie.start") > fleet.events.index("bravo.end")
    finally:
        await _maf_mcp.close_mcp_tools(opened)


async def test_a_cancel_inside_one_connect_leaves_the_others_and_the_turn(monkeypatch):
    """A cancel that ends ONE connect task (the SDK task group of that server,
    CSY-14) is not a Stop. The other server attaches, and the turn goes on."""
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", LONG_S)
    _retry_on(monkeypatch)
    _Fleet({"good": ["ok"], "bad": ["ok"]}).install(monkeypatch)
    real_connect = _maf_mcp._connect_server

    async def _connect(server: Any, budget: float, **kw: Any) -> Any:
        if server.name == "bad":
            raise asyncio.CancelledError
        return await real_connect(server, budget, **kw)

    monkeypatch.setattr(_maf_mcp, "_connect_server", _connect)
    recorded: list[tuple[str, str]] = []
    monkeypatch.setattr(_maf_mcp, "_record_mcp_failure",
                        lambda exc, name: recorded.append((type(exc).__name__, name)))
    agent, opened, failures = native_agent(), [], {}
    with structlog.testing.capture_logs() as logs:
        names = await _maf_mcp.attach_mcp_tools(agent, _servers("good", "bad"), opened,
                                                failures=failures, organization_id=ORG)
    try:
        assert names == ["good"] and failures == {"bad": "unreachable"}
        # TOF-2d, C6: the failure log gets it, as each other failure path does.
        assert recorded == [("CancelledError", "bad")]
        down = [e for e in logs if e["event"] == "mcp.unreachable"]
        assert [(e["name"], e["reason"]) for e in down] == [("bad", "CancelledError")]
        assert asyncio.current_task().cancelling() == 0
    finally:
        await _maf_mcp.close_mcp_tools(opened)


# ── R3 and R4: no retry ─────────────────────────────────────────────────────


@pytest.mark.usefixtures("long_closes")
@pytest.mark.parametrize("oauth", [False, True])
async def test_a_401_marks_reconnect_and_makes_no_retry(monkeypatch, oauth):
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", LONG_S)
    _retry_on(monkeypatch)
    fleet = _Fleet({"books": ["401", "ok"]}).install(monkeypatch)
    marked: list[str] = []

    async def _mark(server: Any) -> None:
        marked.append(server.name)

    agent, opened, failures = native_agent(), [], {}
    with structlog.testing.capture_logs() as logs:
        names = await _maf_mcp.attach_mcp_tools(
            agent, _servers("books", headers={"Authorization": "Bearer k"}, oauth=oauth),
            opened, failures=failures, on_unauthorized=_mark, organization_id=ORG)
    assert names == [] and failures == {"books": "reconnect"}
    assert fleet.inits == {"books": 1}
    assert _retries(logs) == []
    assert marked == (["books"] if oauth else [])
    assert _live("mcp-lifecycle") == []


async def test_a_refused_url_makes_no_retry(monkeypatch):
    _retry_on(monkeypatch)
    fleet = _Fleet({"inner": ["ok"]}, refuse=frozenset({"inner"})).install(monkeypatch)
    agent, opened, failures = native_agent(), [], {}
    with structlog.testing.capture_logs() as logs:
        names = await _maf_mcp.attach_mcp_tools(agent, _servers("inner"), opened,
                                                failures=failures, organization_id=ORG)
    assert names == [] and failures == {"inner": "unreachable"}
    assert fleet.checks == {"inner": 1} and fleet.inits == {"inner": 0}
    assert _retries(logs) == []
    assert [e["reason"] for e in logs if e["event"] == "mcp.refused"] == ["private address"]


@pytest.mark.usefixtures("long_closes")
async def test_a_refused_redirect_makes_no_retry(monkeypatch):
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", LONG_S)
    _retry_on(monkeypatch)
    fleet = _Fleet({"moved": ["redirect", "ok"]}).install(monkeypatch)
    agent, opened, failures = native_agent(), [], {}
    with structlog.testing.capture_logs() as logs:
        names = await _maf_mcp.attach_mcp_tools(agent, _servers("moved"), opened,
                                                failures=failures, organization_id=ORG)
    assert names == [] and failures == {"moved": "unreachable"}
    assert fleet.inits == {"moved": 1}
    assert _retries(logs) == []


def test_a_refusal_and_an_error_status_are_never_retryable():
    from gateway.outbound_guard import OutboundRefused

    assert _maf_mcp._connect_retryable(TimeoutError(), [])
    assert _maf_mcp._connect_retryable(httpx.ConnectError("x"), [405])
    assert not _maf_mcp._connect_retryable(TimeoutError(), [401])
    assert not _maf_mcp._connect_retryable(TimeoutError(), [403])
    refused = OutboundRefused("h", "redirect")
    refused.__context__ = httpx.ConnectError("x")
    assert not _maf_mcp._connect_retryable(refused, [])
    assert not _maf_mcp._connect_retryable(_maf_mcp.McpListTooLong("pages"), [])
    assert not _maf_mcp._connect_retryable(ValueError("bad answer"), [])
    # MAF drops the transport fault from the chain, so the client keeps it.
    wrapped = RuntimeError("MCP server failed to initialize")
    wrapped.__context__ = asyncio.CancelledError()
    assert not _maf_mcp._connect_retryable(wrapped, [])
    assert _maf_mcp._connect_retryable(wrapped, [], [httpx.ConnectError("x")])
    assert not _maf_mcp._connect_retryable(
        wrapped, [], [httpx.ConnectError("x"), OutboundRefused("h", "redirect")])


# ── R5: a Stop ──────────────────────────────────────────────────────────────


def _count_clients(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """``open`` for each pinned client made, and ``closed`` for each close."""
    clients: list[str] = []
    real_client = outbound_guard.mcp_client

    async def _client(url: str, **kw: Any) -> Any:
        client = await real_client(url, **kw)
        clients.append("open")
        real_aclose = client.aclose

        async def _aclose() -> None:
            await real_aclose()
            clients.append("closed")

        client.aclose = _aclose
        return client

    monkeypatch.setattr(outbound_guard, "mcp_client", _client)
    return clients


@pytest.mark.usefixtures("long_closes")
async def test_a_stop_during_the_connects_closes_every_client(monkeypatch):
    """Server ``bravo`` connected. Server ``alpha`` comes first in name order,
    and still holds its ``initialize``, so the loop has not taken ``bravo``.
    The Stop reaches the run, and BOTH clients close: the one of the connect
    that ended too. No MAF task and no connect task outlives the attach."""
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", LONG_S)
    _retry_on(monkeypatch)
    ended = asyncio.Event()
    holding = asyncio.Event()
    _Fleet({"bravo": ["ok"], "alpha": ["hang"]},
           on_hang=lambda _h: holding.set()).install(monkeypatch)
    real_connect = _maf_mcp._connect_server

    async def _connect(server: Any, budget: float, **kw: Any) -> Any:
        out = await real_connect(server, budget, **kw)
        if server.name == "bravo":
            ended.set()
        return out

    monkeypatch.setattr(_maf_mcp, "_connect_server", _connect)
    clients = _count_clients(monkeypatch)
    agent, opened = native_agent(), []
    task = asyncio.create_task(_maf_mcp.attach_mcp_tools(
        agent, _servers("bravo", "alpha"), opened, organization_id=ORG))
    await asyncio.wait_for(asyncio.gather(ended.wait(), holding.wait()), LONG_S)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert clients.count("open") == 2
    assert clients.count("closed") >= 2, clients
    assert opened == [] and agent.mcp_tools == []
    assert _live("mcp-lifecycle") == [] and _live("mcp-connect") == []


@pytest.mark.usefixtures("long_closes")
async def test_a_stop_in_the_close_between_tries_still_closes_the_first_try(monkeypatch):
    """The first try fails with a transport fault. The Stop arrives while its
    close runs. The close still ends, so its client closes."""
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", LONG_S)
    _retry_on(monkeypatch)
    _Fleet({"flaky": ["drop", "ok"]}).install(monkeypatch)
    clients = _count_clients(monkeypatch)
    closing, gate = asyncio.Event(), asyncio.Event()
    real_close = _maf_mcp._close_one

    async def _close_one(tool: Any, client: Any, *, client_first: bool = False) -> None:
        if not closing.is_set():  # the close between the tries
            closing.set()
            await gate.wait()
        await real_close(tool, client, client_first=client_first)

    monkeypatch.setattr(_maf_mcp, "_close_one", _close_one)
    task = asyncio.create_task(_maf_mcp.attach_mcp_tools(
        native_agent(), _servers("flaky"), [], organization_id=ORG))
    await asyncio.wait_for(closing.wait(), LONG_S)
    task.cancel()
    await asyncio.sleep(0)
    gate.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert clients == ["open", "closed"], clients
    assert _live("mcp-lifecycle") == []


@pytest.mark.usefixtures("long_closes")
async def test_the_wall_of_the_step_bounds_a_slow_client_on_the_retry(monkeypatch):
    """The retry's URL check and client hang. The wall of the step (the 5 s
    left) ends the try, though the connect itself never started."""
    clock = _Clock(HELD_S, 5.0).install(monkeypatch)
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", HELD_S)
    _scripted_now(monkeypatch, 0.0, 0.0, 10.0)
    _retry_on(monkeypatch)
    fleet = _Fleet({"slow": ["hang"]}, on_hang=lambda _h: clock.fire(HELD_S)).install(monkeypatch)
    calls: list[str] = []
    real_client_for = outbound_guard.client_for

    async def _client_for(server: Any, **kw: Any) -> Any:
        calls.append("call")
        if len(calls) == 2:
            clock.fire(5.0)
            await asyncio.Event().wait()  # the URL check never answers
        return await real_client_for(server, **kw)

    monkeypatch.setattr(outbound_guard, "client_for", _client_for)
    agent, opened, failures = native_agent(), [], {}
    with structlog.testing.capture_logs() as logs:
        # A guard against a hang only: with no wall, the URL check never ends.
        names = await asyncio.wait_for(_maf_mcp.attach_mcp_tools(
            agent, _servers("slow"), opened, failures=failures, organization_id=ORG), LONG_S)
    assert names == [] and failures == {"slow": "unreachable"}
    assert len(calls) == 2 and fleet.inits == {"slow": 1}
    assert _connect_budgets(clock) == [15.0, HELD_S, 5.0], clock.made
    assert [e["outcome"] for e in _retries(logs)] == ["failed"]
    assert _live("mcp-lifecycle") == []


@pytest.mark.usefixtures("long_closes")
async def test_the_wall_during_a_handshake_is_a_timeout(monkeypatch):
    """CSY-14 (task 5297). The wall of the step fires while the handshake
    hangs. The wall cancels the connect task, so ``_connect_server`` sees a
    Stop of that task, closes, and raises. The wall makes it a timeout, and
    no time is left for the retry. A cancel from inside a server would give
    ``CancelledError`` and no retry line."""
    clock = _Clock(HELD_S, 15.0).install(monkeypatch)
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", HELD_S)
    _scripted_now(monkeypatch, 0.0, 0.0, 15.0)
    _retry_on(monkeypatch)
    fleet = _Fleet({"slow": ["hang"]}, on_hang=lambda _h: clock.fire(15.0)).install(monkeypatch)
    agent, opened, failures = native_agent(), [], {}
    with structlog.testing.capture_logs() as logs:
        # A guard against a hang only: with no wall, the handshake never ends.
        names = await asyncio.wait_for(_maf_mcp.attach_mcp_tools(
            agent, _servers("slow"), opened, failures=failures, organization_id=ORG), LONG_S)
    assert names == [] and failures == {"slow": "unreachable"}
    assert fleet.inits == {"slow": 1} and fleet.events == ["slow.start", "slow.cancelled"]
    assert [(e["reason"], e["outcome"]) for e in _retries(logs)] == [
        ("TimeoutError", "no_time")], logs
    down = [e for e in logs if e["event"] == "mcp.unreachable"]
    assert [(e["name"], e["reason"]) for e in down] == [("slow", "TimeoutError")], logs
    assert asyncio.current_task().cancelling() == 0
    assert _live("mcp-lifecycle") == [] and _live("mcp-connect") == []


# ── R6: the flag off is main ────────────────────────────────────────────────


@pytest.mark.usefixtures("long_closes")
async def test_flag_off_connects_in_turn_and_never_retries(monkeypatch):
    """One server after another, ``CONNECT_BUDGET_S`` each, and no retry: the
    first server's spent budget leaves it out, and the second starts after."""
    clock = _Clock(HELD_S).install(monkeypatch)
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", HELD_S)
    _retry_on(monkeypatch, "")
    fleet = _Fleet({"alpha": ["hang", "ok"], "bravo": ["ok"]},
                   on_hang=lambda _h: clock.fire(HELD_S)).install(monkeypatch)
    agent, opened, failures = native_agent(), [], {}
    with structlog.testing.capture_logs() as logs:
        names = await _maf_mcp.attach_mcp_tools(agent, _servers("bravo", "alpha"), opened,
                                                failures=failures, organization_id=ORG)
    try:
        assert names == ["bravo"] and failures == {"alpha": "unreachable"}
        assert fleet.inits == {"alpha": 1, "bravo": 1}
        assert fleet.events == ["alpha.start", "alpha.cancelled", "bravo.start", "bravo.end"]
        assert _connect_budgets(clock) == [HELD_S, HELD_S], clock.made
        assert _retries(logs) == []
    finally:
        await _maf_mcp.close_mcp_tools(opened)


@pytest.mark.usefixtures("long_closes")
async def test_no_org_is_the_flag_off(monkeypatch):
    """An attach with no org (the default) keeps the path of main, also with ``*``."""
    clock = _Clock(HELD_S).install(monkeypatch)
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", HELD_S)
    _retry_on(monkeypatch, "*")
    fleet = _Fleet({"alpha": ["hang", "ok"]},
                   on_hang=lambda _h: clock.fire(HELD_S)).install(monkeypatch)
    names = await _maf_mcp.attach_mcp_tools(native_agent(), _servers("alpha"), [])
    assert names == [] and fleet.inits == {"alpha": 1}


@pytest.mark.usefixtures("long_closes")
async def test_a_stop_after_the_connects_closes_each_server_not_yet_taken(monkeypatch):
    """The connects ended. The Stop arrives while the loop in name order waits
    on the 401 mark of ``alpha``. Server ``bravo`` connected, and the loop has
    not taken it yet, so the attach closes it before the Stop reaches the run."""
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", LONG_S)
    _retry_on(monkeypatch)
    _Fleet({"alpha": ["401"], "bravo": ["ok"]}).install(monkeypatch)
    clients = _count_clients(monkeypatch)
    marking = asyncio.Event()

    async def _mark(_server: Any) -> None:
        marking.set()
        await asyncio.Event().wait()  # the mark never ends

    agent, opened = native_agent(), []
    task = asyncio.create_task(_maf_mcp.attach_mcp_tools(
        agent, [*_servers("alpha", oauth=True, headers={"Authorization": "Bearer k"}),
                *_servers("bravo")], opened,
        on_unauthorized=_mark, organization_id=ORG))
    # alpha is an OAuth row, so its 401 calls the mark.
    await asyncio.wait_for(marking.wait(), LONG_S)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert clients.count("open") == 2
    assert clients.count("closed") >= 2, clients
    assert opened == [] and agent.mcp_tools == []
    assert _live("mcp-lifecycle") == []
