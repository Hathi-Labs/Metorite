"""Task 7239: the daily count of local connector answers. Counts only."""
from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest
from acb_common import connector_health as ch
from acb_common.outside_failures import KINDS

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
def redis(monkeypatch):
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
    for outcome in ("refused", "card_refused", "card_denied"):
        assert ch.classify(outcome, "", False) is None


def test_cut_reads_more_but_not_a_limit_stop():
    assert ch.is_cut(['{"rows": [], "more": true}'])
    assert ch.is_cut(['{"more":true,"cut_by":"size"}'])
    assert not ch.is_cut(['{"more": true, "cut_by": "limit"}'])
    assert not ch.is_cut(['{"more": false}'])
    assert ch.is_cut(['{"row_count": 3, "truncated": true}'])


async def test_a_day_with_no_count_is_not_measured(redis):
    assert await ch.read_day(ORG, date(2026, 12, 28)) is None


async def test_the_day_is_the_india_day(redis):
    late = datetime(2026, 12, 28, 19, 0, tzinfo=UTC)  # 00:30 on the 29th in India
    assert await ch.count(ORG, "cut", now=late)
    assert await ch.read_day(ORG, date(2026, 12, 28)) is None
    day = await ch.read_day(ORG, date(2026, 12, 29))
    assert day is not None and day["cut"] == 1 and day["ok"] == 0
    assert set(day) == set(ch.KEYS)


async def test_off_counts_nothing_and_reads_not_measured(redis):
    assert not await ch.count(OTHER, "ok")
    assert await ch.read_day(OTHER, date(2026, 12, 29)) is None
    assert redis.data == {}


async def test_a_word_outside_the_list_is_refused(redis):
    assert not await ch.count(ORG, "Invoice 42 failed")
    assert redis.data == {}


async def test_the_gate_helper_counts_the_org_of_the_run(redis):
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


async def test_a_connector_that_is_not_connected_counts_once_a_turn(redis):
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
