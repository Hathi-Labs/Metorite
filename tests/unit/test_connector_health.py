"""Task 7239: the daily count of local connector answers. Counts only."""
from __future__ import annotations

import asyncio
import contextlib
import os
import uuid
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest
from acb_common import connector_health as ch
from acb_common.outside_failures import KINDS

from tests.unit.test_connector_link_injection import chat  # noqa: F401 - fixture
from tests.unit.test_connector_link_transport import ORG as LINK_ORG
from tests.unit.test_connector_link_transport import (  # noqa: F401 - fixtures
    TOOL,
    Program,
    _registry_answers,
    _server,
    lnk,
    redis,
    store,
)

ORG = "00000000-0000-0000-0000-0000000000a1"
OTHER = "00000000-0000-0000-0000-0000000000b2"


class Fake:
    def __init__(self) -> None:
        self.data: dict[str, int] = {}

    @staticmethod
    def _name(key) -> str:
        return repr(key)

    async def incr(self, key) -> None:
        self.data[self._name(key)] = self.data.get(self._name(key), 0) + 1

    async def expire(self, key, ttl) -> None:
        assert ttl == ch.TTL_SECONDS

    async def mget(self, keys):
        return [self.data.get(self._name(k)) for k in keys]


@pytest.fixture
def counter(monkeypatch):
    fake = Fake()
    monkeypatch.setattr(ch, "_client", lambda: fake)
    monkeypatch.setattr("acb_common.settings.get_settings",
                        lambda: SimpleNamespace(connector_health_orgs=ORG))
    return fake


def test_each_failure_kind_has_a_key():
    """A new kind of an outside failure needs a key here."""
    assert set(KINDS) <= set(ch.KEYS)


def test_classify_gives_one_key():
    assert ch.classify("ok", "", False) == "ok"
    assert ch.classify("card_approved", "", True) == "cut"
    assert ch.classify("error", "too_large", True) == "too_large"
    assert ch.classify("error", "a_new_kind", False) == "other_error"
    assert ch.classify("error", "", False) == "other_error"
    assert ch.classify("timeout", "", False) == "timed_out"
    for outcome in ("refused", "card_refused", "card_denied", "stopped"):
        assert ch.classify(outcome, "", False) is None


def test_cut_reads_more_but_not_a_limit_stop():
    assert ch.is_cut(['{"rows": [], "more": true}'])
    assert ch.is_cut(['{"more":true,"cut_by":"size"}'])
    assert not ch.is_cut(['{"more": true, "cut_by": "limit"}'])
    assert not ch.is_cut(['{"more": false}'])
    assert ch.is_cut(['{"row_count": 3, "truncated": true}'])


async def test_a_day_with_no_count_is_not_measured(counter):
    assert await ch.read_day(ORG, date(2026, 12, 28)) is None


async def test_the_day_is_the_india_day(counter):
    late = datetime(2026, 12, 28, 19, 0, tzinfo=UTC)  # 00:30 on the 29th in India
    assert await ch.count(ORG, "cut", now=late)
    assert await ch.read_day(ORG, date(2026, 12, 28)) is None
    day = await ch.read_day(ORG, date(2026, 12, 29))
    assert day is not None and day["cut"] == 1 and day["ok"] == 0
    assert set(day) == set(ch.KEYS)


async def test_off_counts_nothing_and_reads_not_measured(counter):
    assert not await ch.count(OTHER, "ok")
    assert await ch.read_day(OTHER, date(2026, 12, 29)) is None
    assert counter.data == {}


async def test_a_word_outside_the_list_is_refused(counter):
    assert not await ch.count(ORG, "Invoice 42 failed")
    assert counter.data == {}


async def test_the_gate_helper_counts_the_org_of_the_run(counter):
    """The hook of the MCP gate reads the outcome, and the answer for ``more``."""
    pytest.importorskip("agent_framework")
    from acb_common.tenant_redis import organization_scope
    from orchestrator import _maf_mcp

    with organization_scope(ORG):
        await _maf_mcp.count_connector_call(
            {"outcome": "ok", "answered": True},
            [SimpleNamespace(text='{"rows": [], "more": true}')])
        await _maf_mcp.count_connector_call({"outcome": "error", "health": "busy"}, "no")
        # No server call (a budget stop, a cancel): nothing is counted.
        await _maf_mcp.count_connector_call({"outcome": "ok"}, "stopped")
    day = await ch.read_day(ORG, ch.india_day())
    assert day is not None and day["cut"] == 1 and day["busy"] == 1 and day["ok"] == 0


async def test_a_connector_that_is_not_connected_counts_once_a_turn(counter):
    """Only a ``link`` row is a connector, and only a reason that says not connected."""
    pytest.importorskip("agent_framework")
    pytest.importorskip("gateway")
    from orchestrator import _tool_injection

    rows = [SimpleNamespace(name="books", transport="link"),
            SimpleNamespace(name="web", transport="http")]
    await _tool_injection._count_connectors_left_out(
        ORG, rows, {"books": "link_no_poll", "web": "unreachable"})
    await _tool_injection._count_connectors_left_out(ORG, rows, {"books": "mail"})
    day = await ch.read_day(ORG, ch.india_day())
    assert day is not None and day["not_connected"] == 1


async def test_left_out_connectors_are_counted_at_the_same_time(monkeypatch):
    """A slow Redis costs the turn one time limit, not one for each connector."""
    pytest.importorskip("agent_framework")
    pytest.importorskip("gateway")
    from orchestrator import _tool_injection

    inside, most = 0, 0

    async def _slow(org, key):
        nonlocal inside, most
        inside += 1
        most = max(most, inside)
        await asyncio.sleep(0)
        inside -= 1
        return True

    monkeypatch.setattr(ch, "enabled", lambda org: True)
    monkeypatch.setattr(ch, "count", _slow)
    names = ["books", "stock", "wages"]
    await _tool_injection._count_connectors_left_out(
        ORG, [SimpleNamespace(name=n, transport="link") for n in names],
        dict.fromkeys(names, "unreachable"))
    assert most == 3


# The wiring: the count through the real gate and the real attach.


def _count_on(monkeypatch) -> Fake:
    from acb_common.settings import get_settings

    fake = Fake()
    monkeypatch.setattr(ch, "_client", lambda: fake)
    monkeypatch.setattr(get_settings(), "connector_health_orgs", "*", raising=False)
    return fake


async def _day(org: str) -> dict[str, int]:
    got = await ch.read_day(org, ch.india_day())
    return {k: v for k, v in (got or {}).items() if v}


@pytest.mark.parametrize(("case", "want"), [
    ("answer", {"ok": 1}),
    ("timeout", {"timed_out": 1}),
    ("too_large", {"too_large": 1}),
    ("enqueue", {"our_fault": 1}),
    ("rate_limit", {"busy": 1}),
    ("unframed", {"our_fault": 1}),
    ("http_429", {"busy": 1}),
    ("maf_signal", {}),
    ("no_server_call", {}),
])
async def test_the_gate_counts_how_a_link_call_ended(chat, monkeypatch, case, want) -> None:  # noqa: F811
    import httpx
    from acb_common.tenant_redis import organization_scope
    from agent_framework.exceptions import MiddlewareException
    from gateway.outbound_guard import AnswerTooLarge
    from orchestrator import _maf_mcp

    from tests.unit import test_connector_link_injection as li
    from tests.unit.test_mcp_tool_error_text import _json_rpc_error

    _count_on(monkeypatch)
    fn = li._function()
    owner = li._owner(fn)
    faults: list[BaseException] = []
    owner.__dict__[_maf_mcp._LINK_FAULTS_KEY] = faults
    codes: list[int] = []
    owner.__dict__[_maf_mcp._CODES_KEY] = codes
    ctx = li._ctx(fn)
    raised = {"timeout": httpx.ReadTimeout("x"), "too_large": AnswerTooLarge("h", "too large"),
              "enqueue": httpx.ConnectError("x")}

    async def call_next() -> None:
        if case in raised:
            faults.append(raised[case])
            raise RuntimeError("what MAF raises")
        if case == "http_429":  # a 429 of this call, a fault of another call
            codes.append(429)
            faults.append(httpx.ReadTimeout("x"))
            raise RuntimeError("what MAF raises")
        if case == "rate_limit":
            raise _json_rpc_error(-32602, "Too many requests. Rate limit exceeded.")
        if case == "maf_signal":
            raise MiddlewareException("stop")
        if case != "no_server_call":
            await li._Answers(ctx, "fine")()
        else:
            ctx.result = "the turn budget is spent"

    if case == "unframed":
        monkeypatch.setattr(_maf_mcp, "_framed", lambda *_a, **_k: 1 / 0)
    with organization_scope(li.ORG), contextlib.suppress(Exception):
        await li._bounded(li._gate(owner).process(ctx, call_next))
    assert await _day(li.ORG) == want


async def test_a_busy_answer_of_the_pace_counts_as_busy(chat, monkeypatch) -> None:  # noqa: F811
    """Task 7193 answers a 429 with its own text (``_answer_busy``). The count
    reads "busy" there too, and not the fault of another call. A ``link`` row
    gets no pace today, so the test gives it one."""
    import httpx
    from acb_common.outside_failures import OutsideFailure
    from acb_common.tenant_redis import organization_scope
    from orchestrator import _maf_mcp, _mcp_busy

    from tests.unit import test_connector_link_injection as li

    _count_on(monkeypatch)
    fn = li._function()
    owner = li._owner(fn)
    faults: list[BaseException] = []
    owner.__dict__[_maf_mcp._LINK_FAULTS_KEY] = faults
    owner.__dict__[_maf_mcp._PACE_KEY] = _mcp_busy.Pace("books", "", lambda _tool: True)
    ctx = li._ctx(fn)

    async def call_next() -> None:
        faults.append(httpx.ReadTimeout("x"))
        raise _mcp_busy._NotSent(OutsideFailure("busy", tries=0, wait_s=5))

    with organization_scope(li.ORG):
        await li._bounded(li._gate(owner).process(ctx, call_next))
    assert await _day(li.ORG) == {"busy": 1}


@pytest.mark.parametrize(("fault", "want"), [("no_reply", "timed_out"), ("no_queue", "our_fault")])
async def test_a_real_link_call_counts_how_it_failed(lnk, monkeypatch, fault, want) -> None:  # noqa: F811
    """The real attach and the real gate. For no reply, the limit of the MCP
    session ends before the limit of the link, as in production. For a queue
    that refuses the call, only the watch of the client names the fault."""
    from acb_auth import connector_link as link
    from acb_common.db import bind_tenant, release_tenant
    from acb_common.tenant_redis import organization_scope
    from orchestrator import _maf_mcp
    from orchestrator import _tool_injection as ti
    from orchestrator import executor as ex

    from tests.unit._maf_mcp_fakes import native_agent, set_flag

    set_flag(monkeypatch, "*")
    _count_on(monkeypatch)
    monkeypatch.setattr(_maf_mcp, "REQUEST_TIMEOUT_S", 3)
    monkeypatch.setattr(link, "DEADLINE_S", 6)
    monkeypatch.setattr(ex, "_verified_run_member", lambda: "ana@example.test")
    _registry_answers(monkeypatch, [_server()])
    agent, opened = native_agent(), []
    token = bind_tenant(LINK_ORG)
    try:
        async with asyncio.timeout(60):
            async with Program().running():
                await ti._inject_mcp_servers(agent, "probe", organization_id=LINK_ORG,
                                             is_authorized=lambda _s: True, opened=opened,
                                             member_present=True,
                                             session_ctx={"session_id": "t7239-chat-0001"})
            [tool] = agent.mcp_tools
            fn = next(f for f in tool._functions if f.name.endswith(TOOL))
            ctx = SimpleNamespace(function=fn, arguments={"ledger": "Cash"}, result=None)

            if fault == "no_queue":
                lnk.fail_cmds.add("xadd")

            async def call_next() -> None:  # the program stopped: no reply comes
                ctx.result = await tool.call_tool(TOOL, ledger="Cash")

            with organization_scope(LINK_ORG), contextlib.suppress(Exception):
                await _maf_mcp.McpPermissionGate(tools=[tool], member_present=True).process(
                    ctx, call_next)
        assert await _day(LINK_ORG) == {want: 1}
    finally:
        await _maf_mcp.close_mcp_tools(opened)
        release_tenant(token)


async def test_the_attach_counts_a_connector_that_is_left_out(lnk, monkeypatch) -> None:  # noqa: F811
    from acb_common.db import bind_tenant, release_tenant
    from orchestrator import _maf_mcp
    from orchestrator import _tool_injection as ti
    from orchestrator import executor as ex

    from tests.unit._maf_mcp_fakes import native_agent, set_flag

    async def _reasons(*_a, **_k):
        return {"tally": "unreachable"}

    set_flag(monkeypatch, "*")
    _count_on(monkeypatch)
    monkeypatch.setattr(ti, "_mcp_reasons", _reasons)
    monkeypatch.setattr(ex, "_verified_run_member", lambda: "ana@example.test")
    _registry_answers(monkeypatch, [_server()])
    agent, opened = native_agent(), []
    token = bind_tenant(LINK_ORG)
    try:
        async with Program().running():
            async with asyncio.timeout(60):
                await ti._inject_mcp_servers(agent, "probe", organization_id=LINK_ORG,
                                             is_authorized=lambda _s: True, opened=opened,
                                             member_present=True,
                                             session_ctx={"session_id": "t7239-chat-0002"})
        assert (await _day(LINK_ORG)).get("not_connected") == 1
    finally:
        await _maf_mcp.close_mcp_tools(opened)
        release_tenant(token)


_REDIS_URL = os.environ.get("AGENT_WRITES_REDIS_URL", "").strip()


@pytest.mark.skipif(not _REDIS_URL, reason="AGENT_WRITES_REDIS_URL unset. A skip is not a pass.")
async def test_the_count_on_a_real_redis(monkeypatch) -> None:
    """R8: the write, the TTL, the tenant prefix and the read on a real server."""
    import redis.asyncio as aioredis
    from acb_common.tenant_redis import TenantRedis

    raw = aioredis.from_url(_REDIS_URL, decode_responses=True)
    org = str(uuid.uuid4())
    monkeypatch.setattr(ch, "_client", lambda: TenantRedis(raw))
    monkeypatch.setattr("acb_common.settings.get_settings",
                        lambda: SimpleNamespace(connector_health_orgs=org))
    try:
        assert await ch.read_day(org, ch.india_day()) is None
        assert await ch.count(org, "cut") and await ch.count(org, "cut")
        day = await ch.read_day(org, ch.india_day())
        assert day is not None and day["cut"] == 2 and day["ok"] == 0
        [name] = [k async for k in raw.scan_iter(match=f"*{org}*")]
        assert ch.NAMESPACE in name
        assert 0 < await raw.ttl(name) <= ch.TTL_SECONDS
        await raw.delete(name)
    finally:
        await raw.aclose()
