"""Task 7327: the daily connector count of a connector that attached from memory.

A chat can attach a connector from kept answers (``MCP_LINK_LAZY_ORGS``, task
7228). Its first call makes the live connect. The count of task 7239 must read
the same as with a live attach. The tests run the real attach, the real wake and
the real gate, over the fake Redis and the fake program of the link tests.
"""
from __future__ import annotations

import asyncio
import contextlib

import pytest

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("mcp", reason="mcp not installed")

from acb_common import connector_health as ch
from acb_common import get_settings
from acb_common.tenant_redis import organization_scope
from orchestrator import _mcp_link_lazy as lazy

from tests.unit.test_connector_health import _count_on, _day
from tests.unit.test_connector_link_transport import (  # noqa: F401 - fixtures
    ANSWER_TEXT,
    ORG,
    TOOL,
    Program,
    lnk,
    redis,
    store,
)
from tests.unit.test_mcp_link_lazy import Shop, Turn, _quiet, _warm  # noqa: F401 - fixture

SAID = lazy.NOT_REACHED_TEXT.format(server="tally", tool=TOOL)


async def _down(calls: int = 2) -> list[str]:
    """Attach from memory, stop the program, then call."""
    shop = Shop()
    async with Program(answer=shop).running() as program:
        await _warm(program)
        shop.down = True
        async with Turn() as turn:
            assert lazy.wake_of(turn.tool) is not None
            with organization_scope(ORG):
                return list(await asyncio.gather(*(turn.call() for _ in range(calls))))


async def test_a_connector_that_is_down_counts_once_for_the_turn(monkeypatch):
    _count_on(monkeypatch)
    assert await _down() == [SAID, SAID]
    assert await _day(ORG) == {"not_connected": 1}


async def test_the_flag_off_counts_nothing(monkeypatch):
    fake = _count_on(monkeypatch)
    monkeypatch.setattr(get_settings(), "connector_health_orgs", "", raising=False)
    assert await _down() == [SAID, SAID]
    assert fake.data == {}


async def test_a_redis_fault_does_not_change_the_answer(monkeypatch):
    _count_on(monkeypatch)

    def _broken():
        raise ConnectionError("no redis")

    monkeypatch.setattr(ch, "_client", _broken)
    assert await _down(1) == [SAID]


@pytest.mark.parametrize("flag", ["", "*"], ids=["live", "from-memory"])
async def test_a_failed_call_counts_the_same_reason(lnk, monkeypatch, flag):  # noqa: F811
    """The queue refuses the call. Only the watch of the live client names it."""
    _count_on(monkeypatch)
    monkeypatch.setattr(get_settings(), "mcp_link_lazy_orgs", flag, raising=False)
    async with Program().running() as program:
        await _warm(program)
        async with Turn() as turn:
            wake = lazy.wake_of(turn.tool)
            assert (wake is not None) is bool(flag)
            if wake is not None:
                assert await wake.refusal(TOOL) is None  # live now, then the queue fails
            lnk.fail_cmds.add("xadd")
            with organization_scope(ORG), contextlib.suppress(Exception):
                async with asyncio.timeout(60):
                    await turn.call()
            lnk.fail_cmds.discard("xadd")
    assert await _day(ORG) == {"our_fault": 1}


async def test_a_good_call_counts_once(monkeypatch):
    _count_on(monkeypatch)
    async with Program().running() as program:
        await _warm(program)
        async with Turn() as turn:
            with organization_scope(ORG):
                assert ANSWER_TEXT in await turn.call()
    assert await _day(ORG) == {"ok": 1}


async def test_a_tool_that_changed_counts_nothing(monkeypatch):
    """The program answered, and the call never went to it."""
    _count_on(monkeypatch)
    shop = Shop()
    async with Program(answer=shop).running() as program:
        await _warm(program)
        shop.tools = []
        async with Turn() as turn:
            with organization_scope(ORG):
                assert await turn.call() == lazy.CHANGED_TEXT.format(server="tally", tool=TOOL)
    assert await _day(ORG) == {}
