"""CSY-12 (task 5300): the health of each MCP server, its breaker and its one bell row.

Spec: ``project-docs/specs/chat_connected_systems.md`` §3.6, §3.7 and §8.2 row
CSY-12. The module is ``acb_common.mcp_health``. A fake raw client sits under
the REAL ``TenantRedis`` wrapper, so each key that a test reads is the wire key.
The attach fences drive the REAL ``attach_mcp_tools`` over the in-process fleet
of ``test_maf_mcp_connect_retry.py``.

| Row | Acceptance | Fence |
|---|---|---|
| H1 | 3 failed turns in a row within 15 minutes open the breaker | ``test_three_failed_turns_open_the_breaker``, ``test_two_failed_turns_keep_it_closed``, ``test_an_old_row_of_failures_starts_again`` |
| H2 | An open breaker skips the connect, and the §3.6 line says since when | ``test_the_attach_skips_a_server_whose_breaker_is_open``, ``test_the_line_says_not_answering_since`` |
| H3 | After 2 minutes ONE turn probes. A good probe closes the breaker | ``test_after_two_minutes_one_turn_probes``, ``test_a_good_probe_closes_the_breaker``, ``test_a_failed_probe_opens_it_again`` |
| H4 | One bell note per outage, also with two processes, re-armed by an answer | ``test_one_note_for_each_outage``, ``test_two_processes_claim_one_note``, ``test_an_answer_rearms_the_note`` |
| H5 | Every key goes through ``tenant_redis`` and holds the org | ``test_each_key_holds_the_tenant_prefix``, ``test_the_new_code_holds_no_raw_redis`` |
| H6 | Flag off: no read and no write | ``test_flag_off_reads_and_writes_nothing``, ``test_the_attach_with_the_flag_off_writes_nothing`` |
| H7 | Not a failed turn: a 401, a refusal, a guard refusal, the tool cap, a server with no time, a Stop | ``test_what_is_not_a_failed_turn``, ``test_a_guard_refusal_and_the_tool_cap_are_not_counted``, ``test_a_401_is_not_counted``, ``test_a_stop_writes_nothing`` |
| H8 | The bell row goes to the admin who connected the server, or to each holder of the right when that admin left or lost it | ``TestTheServerDownSource`` |
| H9 | The Integrations row carries the health, a Test that passes closes the breaker, and a good call is an answer | ``test_the_mcp_row_carries_the_health``, ``test_a_test_that_passes_closes_the_breaker``, ``test_the_gate_notes_an_answer_after_an_ok_call`` |
| H10 | A Redis fault never fails a turn | ``test_a_fault_never_raises`` |
| H11 | A read of a stale open breaker starts ONE background probe, and never waits on it. A disabled server gets none | ``TestTheProbeOnRead``, ``test_a_disabled_row_gets_no_probe_from_the_list``, ``TestTheServerDownSource.test_a_disabled_server_gets_no_probe`` |
"""
from __future__ import annotations

import ast
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import structlog
from acb_auth.permissions import EffectiveAccess
from acb_auth.roles import UserContext, UserRole
from acb_common import get_settings, mcp_health
from acb_common.db import clear_tenant
from acb_common.tenant_redis import TenantRedis

ORG = "aaaaaaaa-0000-0000-0000-0000000000c1"
OTHER = "bbbbbbbb-0000-0000-0000-0000000000c2"
T0 = 1_764_900_000  # 2025-12-05 01:20:00 UTC


class FakeRedis:
    """The raw client under the wrapper: wire keys, hashes, NX and a clock for
    each TTL. Each command yields once, so two coroutines interleave."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.ends: dict[str, int] = {}
        self.now = T0
        self.fail = False
        self.log: list[tuple[str, str]] = []

    async def _go(self, op: str, key: str) -> None:
        self.log.append((op, key))
        await asyncio.sleep(0)
        if self.fail:
            raise ConnectionError("redis is down")
        end = self.ends.get(key)
        if end is not None and end <= self.now:
            self.data.pop(key, None)
            self.ends.pop(key, None)

    async def hgetall(self, key: str) -> dict[str, str]:
        await self._go("hgetall", key)
        return dict(self.data.get(key) or {})

    async def hincrby(self, key: str, field: str, amount: int = 1) -> int:
        await self._go("hincrby", key)
        h = self.data.setdefault(key, {})
        h[field] = str(int(h.get(field, 0)) + amount)
        return int(h[field])

    async def hset(self, key: str, field: str | None = None, value: Any = None,
                   mapping: dict[str, Any] | None = None) -> int:
        await self._go("hset", key)
        h = self.data.setdefault(key, {})
        if field is not None:
            h[field] = str(value)
        for k, v in (mapping or {}).items():
            h[k] = str(v)
        return 1

    async def hdel(self, key: str, *fields: str) -> int:
        await self._go("hdel", key)
        h = self.data.get(key) or {}
        return sum(1 for f in fields if h.pop(f, None) is not None)

    async def expire(self, key: str, seconds: int) -> int:
        await self._go("expire", key)
        self.ends[key] = self.now + seconds
        return 1

    async def set(self, key: str, value: Any, nx: bool = False, ex: int | None = None) -> bool:
        await self._go("set", key)
        if nx and key in self.data:
            return False
        self.data[key] = str(value)
        if ex:
            self.ends[key] = self.now + ex
        return True

    async def delete(self, *keys: str) -> int:
        for key in keys:
            await self._go("delete", key)
        return sum(1 for k in keys if self.data.pop(k, None) is not None)

    def pipeline(self, transaction: bool = False) -> _Pipe:
        return _Pipe(self)


class _Pipe:
    def __init__(self, redis: FakeRedis) -> None:
        self.redis = redis
        self.ops: list[Any] = []

    def __getattr__(self, name: str) -> Any:
        def queue(*args: Any, **kwargs: Any) -> _Pipe:
            self.ops.append((name, args, kwargs))
            return self
        return queue

    async def execute(self) -> list[Any]:
        return [await getattr(self.redis, name)(*a, **kw) for name, a, kw in self.ops]


def _health_on(monkeypatch: pytest.MonkeyPatch, value: str = "*") -> None:
    monkeypatch.setattr(get_settings(), "mcp_server_health_orgs", value, raising=False)


@pytest.fixture
def redis(monkeypatch: pytest.MonkeyPatch) -> FakeRedis:
    fake = FakeRedis()
    monkeypatch.setattr(mcp_health, "_client", lambda: TenantRedis(fake))
    monkeypatch.setattr(mcp_health, "_now", lambda: fake.now)
    _health_on(monkeypatch)
    clear_tenant()
    yield fake
    clear_tenant()


def _hash(fake: FakeRedis, server: str, org: str = ORG) -> dict[str, str]:
    return fake.data.get(f"cc:{org}:mcp-health:{server}") or {}


def _writes(fake: FakeRedis) -> list[tuple[str, str]]:
    """Each command of *fake* that writes. The gate of a turn reads only."""
    return [op for op in fake.log if op[0] != "hgetall"]


def _notes(fake: FakeRedis, org: str = ORG) -> dict[str, str]:
    return fake.data.get(f"cc:{org}:mcp-health-notes") or {}


async def _fail(fake: FakeRedis, server: str = "shop", n: int = 1, step: int = 60,
                code: str = "timeout") -> list[str]:
    noted: list[str] = []
    for _ in range(n):
        noted += await mcp_health.record(ORG, {server: code})
        fake.now += step
    return noted


# ── H1: the breaker opens after 3 failed turns ──────────────────────────────


def test_the_flag_reads_the_org_list(monkeypatch):
    _health_on(monkeypatch, "")
    assert not mcp_health.health_org_allowed(ORG)
    _health_on(monkeypatch, f" {ORG.upper()} , other")
    assert mcp_health.health_org_allowed(ORG)
    assert not mcp_health.health_org_allowed(OTHER)
    _health_on(monkeypatch, "*")
    assert mcp_health.health_org_allowed(OTHER)
    assert not mcp_health.health_org_allowed(None)
    assert not mcp_health.health_org_allowed("")


def test_the_flag_is_in_each_place_a_flag_must_be():
    """The registry, the platform names, the env example (empty) and the
    reload doc each name ``MCP_SERVER_HEALTH_ORGS``."""
    from acb_common.env_guard import PLATFORM_ENV_NAMES
    from acb_common.flag_registry import FlagRegistry

    root = Path(__file__).resolve().parents[2]
    assert FlagRegistry.model_fields["mcp_server_health_orgs"].default == ""
    assert "MCP_SERVER_HEALTH_ORGS" in PLATFORM_ENV_NAMES
    example = (root / ".env.example").read_text(encoding="utf-8").splitlines()
    assert "MCP_SERVER_HEALTH_ORGS=" in example
    assert "`MCP_SERVER_HEALTH_ORGS`" in (root / "docs" / "flag_reload.md").read_text(encoding="utf-8")


async def test_three_failed_turns_open_the_breaker(redis):
    """Mutation: set FAILS_TO_OPEN to 4, or drop ``open_at`` at the third
    failure, and the gate stays closed."""
    first = redis.now
    await _fail(redis, n=3)
    h = _hash(redis, "shop")
    assert h["fails"] == "3" and h["reason"] == "timeout" and h["down_at"] == str(first)
    gate = await mcp_health.gate(ORG, ["shop", "other"])
    assert gate["shop"] == mcp_health.Gate("open", first)
    assert gate["other"] == mcp_health.CLOSED


async def test_two_failed_turns_keep_it_closed(redis):
    await _fail(redis, n=2)
    assert (await mcp_health.gate(ORG, ["shop"]))["shop"] == mcp_health.CLOSED
    assert _notes(redis) == {}


async def test_an_old_row_of_failures_starts_again(redis):
    """Rule 1: the row counts only within 15 minutes of its first turn."""
    await _fail(redis, n=2, step=mcp_health.STREAK_WINDOW_S)
    redis.now += 1
    await _fail(redis, n=1)
    assert _hash(redis, "shop")["fails"] == "1"
    assert (await mcp_health.gate(ORG, ["shop"]))["shop"] == mcp_health.CLOSED


# ── H3: the probe ───────────────────────────────────────────────────────────


async def test_after_two_minutes_one_turn_probes(redis):
    await _fail(redis, n=3, step=0)
    redis.now += mcp_health.OPEN_S - 1
    assert (await mcp_health.gate(ORG, ["shop"]))["shop"].state == "open"
    redis.now += 1
    first, second = await asyncio.gather(mcp_health.gate(ORG, ["shop"]),
                                         mcp_health.gate(ORG, ["shop"]))
    # The lock lets ONE turn of all the processes try the server.
    assert sorted([first["shop"].state, second["shop"].state]) == ["open", "probe"]
    assert f"cc:{ORG}:mcp-health-probe:shop" in redis.data


async def test_a_good_probe_closes_the_breaker(redis):
    await _fail(redis, n=3, step=0)
    redis.now += mcp_health.OPEN_S
    assert (await mcp_health.gate(ORG, ["shop"]))["shop"].state == "probe"
    assert await mcp_health.record(ORG, {"shop": None}) == []
    h = _hash(redis, "shop")
    assert h["fails"] == "0" and h["ok_at"] == str(redis.now)
    assert "open_at" not in h and "noted" not in h and "down_at" not in h
    assert f"cc:{ORG}:mcp-health-probe:shop" not in redis.data
    assert _notes(redis) == {}
    assert (await mcp_health.gate(ORG, ["shop"]))["shop"] == mcp_health.CLOSED


async def test_a_failed_probe_opens_it_again(redis):
    first = redis.now
    await _fail(redis, n=3, step=0)
    redis.now += mcp_health.OPEN_S
    assert (await mcp_health.gate(ORG, ["shop"]))["shop"].state == "probe"
    assert await _fail(redis, n=1, step=0) == []  # the outage already has its note
    redis.now += mcp_health.OPEN_S - 1
    gate = (await mcp_health.gate(ORG, ["shop"]))["shop"]
    # Open again from the failed probe, and the outage keeps its first turn.
    assert gate == mcp_health.Gate("open", first)
    # 20 minutes later, the row is still open: rule 1 does not close it.
    redis.now += 20 * 60
    assert (await mcp_health.gate(ORG, ["shop"]))["shop"].state == "probe"


# ── H4: one note for each outage ────────────────────────────────────────────


async def test_one_note_for_each_outage(redis):
    """Mutation: drop the ``noted`` claim, and each failed probe writes a note."""
    noted = await _fail(redis, n=6, step=mcp_health.OPEN_S)
    assert noted == ["shop"]
    note = json.loads(_notes(redis)["shop"])
    assert note["reason"] == "timeout" and note["since"] == T0
    [open_note] = await mcp_health.open_notes(ORG)
    assert open_note.server == "shop" and open_note.reason == "timeout"


async def test_two_processes_claim_one_note(redis, monkeypatch):
    """Two processes write the third failed turn at the same time. Each one
    has its own wrapper over the one Redis. Only one writes the note."""
    await _fail(redis, n=2, step=0)
    clients = iter([TenantRedis(redis) for _ in range(40)])
    monkeypatch.setattr(mcp_health, "_client", lambda: next(clients))
    with structlog.testing.capture_logs() as logs:
        a, b = await asyncio.gather(mcp_health.record(ORG, {"shop": "timeout"}),
                                    mcp_health.record(ORG, {"shop": "timeout"}))
    assert sorted(a + b) == ["shop"]
    assert len([e for e in logs if e["event"] == "mcp.server_down_noted"]) == 1
    assert list(_notes(redis)) == ["shop"]


async def test_an_answer_rearms_the_note(redis):
    assert await _fail(redis, n=3) == ["shop"]
    assert await mcp_health.answered(ORG, "shop") is True
    assert _notes(redis) == {}
    assert await mcp_health.open_notes(ORG) == []
    assert await _fail(redis, n=3) == ["shop"]


# ── H5 and H6: the keys, and the flag off ───────────────────────────────────


async def test_each_key_holds_the_tenant_prefix(redis):
    await _fail(redis, n=3, step=mcp_health.OPEN_S)
    await mcp_health.gate(ORG, ["shop"])
    await mcp_health.answered(ORG, "shop")
    await mcp_health.read_health(ORG, ["shop"])
    keys = {k for _op, k in redis.log}
    assert keys and all(k.startswith(f"cc:{ORG}:mcp-health") for k in keys), keys


async def test_org_b_reads_none_of_org_a(redis):
    await _fail(redis, n=3)
    assert (await mcp_health.gate(OTHER, ["shop"]))["shop"] == mcp_health.CLOSED
    assert await mcp_health.read_health(OTHER, ["shop"]) == {}
    assert await mcp_health.open_notes(OTHER) == []


async def test_flag_off_reads_and_writes_nothing(redis, monkeypatch):
    _health_on(monkeypatch, "")
    assert await mcp_health.record(ORG, {"shop": "timeout"}) == []
    assert (await mcp_health.gate(ORG, ["shop"]))["shop"] == mcp_health.CLOSED
    assert await mcp_health.answered(ORG, "shop") is False
    assert await mcp_health.read_health(ORG, ["shop"]) == {}
    assert await mcp_health.open_notes(ORG) == []
    assert redis.log == []


def test_the_new_code_holds_no_raw_redis():
    """R5: the module reaches Redis only through ``tenant_redis``. The probe
    on read reaches it only through ``mcp_health``."""
    from gateway.connections import mcp_health_probe

    for path in (Path(mcp_health.__file__), Path(mcp_health_probe.__file__)):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        assert not any(m == "redis" or m.startswith("redis.") or m.endswith("tenant_redis")
                       for m in imported if path.name != "mcp_health.py"), path
        assert not any(m == "redis" or m.startswith("redis.") for m in imported), path
        assert "cc:" not in path.read_text(encoding="utf-8").replace("``cc:<org>:``", ""), path


async def test_a_fault_never_raises(redis):
    await _fail(redis, n=3, step=0)
    redis.fail = True
    with structlog.testing.capture_logs() as logs:
        assert (await mcp_health.gate(ORG, ["shop"]))["shop"] == mcp_health.CLOSED
        assert await mcp_health.record(ORG, {"shop": "timeout"}) == []
        assert await mcp_health.answered(ORG, "shop") is False
        assert await mcp_health.read_health(ORG, ["shop"]) == {}
    assert {e["op"] for e in logs if e["event"] == "mcp_health.fault"} == {
        "gate", "record", "answered", "read_health"}
    assert all("redis is down" not in json.dumps(e, default=str) for e in logs)
    with pytest.raises(ConnectionError):  # the bell source reads `failed`
        await mcp_health.open_notes(ORG)


async def test_the_console_view(redis):
    assert await mcp_health.read_health(ORG, ["shop"]) == {}
    await mcp_health.answered(ORG, "shop")
    ok = redis.now
    assert (await mcp_health.read_health(ORG, ["shop"]))["shop"] == {
        "state": "up", "since": None, "reason": None, "last_ok_at": ok,
        "fails_in_row": 0, "breaker_open": False}
    redis.now += 60
    down = redis.now
    await _fail(redis, n=3, code="connect_failed")
    assert (await mcp_health.read_health(ORG, ["shop"]))["shop"] == {
        "state": "down", "since": down, "reason": "connect_failed", "last_ok_at": ok,
        "fails_in_row": 3, "breaker_open": True}


def test_the_reason_codes():
    code = mcp_health.reason_code
    assert code("TimeoutError") == code("ReadTimeout") == code("timeout") == "timeout"
    assert code("http_502") == "server_error"
    assert code("ConnectError") == "connect_failed"
    assert code("http_404") == code("CancelledError") == code("") == "no_answer"
    assert set(mcp_health.REASONS) == {"timeout", "connect_failed", "server_error", "no_answer"}


# ── H2, H6 and H7: the attach ───────────────────────────────────────────────

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("mcp", reason="mcp not installed")

from orchestrator import _maf_mcp  # noqa: E402

from tests.unit._maf_mcp_fakes import native_agent  # noqa: E402
from tests.unit.test_maf_mcp_connect_retry import LONG_S, _Fleet, _servers  # noqa: E402


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(_maf_mcp, "CONNECT_BUDGET_S", LONG_S)
    monkeypatch.setattr(_maf_mcp, "CLOSE_BUDGET_S", LONG_S)
    monkeypatch.setattr(_maf_mcp, "STOP_WAIT_S", LONG_S)
    monkeypatch.setattr(get_settings(), "mcp_connect_retry_orgs", "", raising=False)


async def _attach(name: str = "shop") -> tuple[list[str], dict[str, str], dict[str, int], list]:
    agent, opened, failures, breaker = native_agent(), [], {}, {}
    names = await _maf_mcp.attach_mcp_tools(agent, _servers(name), opened, failures=failures,
                                            organization_id=ORG, breaker=breaker)
    await _maf_mcp.close_mcp_tools(opened)
    return names, failures, breaker, opened


@pytest.mark.usefixtures("quick")
async def test_the_attach_skips_a_server_whose_breaker_is_open(redis, monkeypatch):
    """Three turns fail, so the fourth contacts nothing, and names the outage."""
    fleet = _Fleet({"shop": ["drop"]}).install(monkeypatch)
    for _ in range(3):
        names, failures, breaker, _ = await _attach()
        assert names == [] and failures == {"shop": "unreachable"} and breaker == {}
    assert _hash(redis, "shop")["reason"] == "connect_failed"
    with structlog.testing.capture_logs() as logs:
        names, failures, breaker, _ = await _attach()
    assert names == [] and failures == {"shop": "unreachable"} and breaker == {"shop": T0}
    assert fleet.inits == {"shop": 3}
    assert [e["name"] for e in logs if e["event"] == "mcp.breaker_open"] == ["shop"]


@pytest.mark.usefixtures("quick")
async def test_the_retry_path_counts_too(redis, monkeypatch):
    monkeypatch.setattr(get_settings(), "mcp_connect_retry_orgs", "*", raising=False)
    _Fleet({"shop": ["drop"]}).install(monkeypatch)
    for _ in range(3):
        await _attach()
    assert (await mcp_health.gate(ORG, ["shop"]))["shop"].state == "open"


@pytest.mark.usefixtures("quick")
async def test_a_good_probe_attaches_and_closes(redis, monkeypatch):
    fleet = _Fleet({"shop": ["drop", "drop", "drop", "ok"]}).install(monkeypatch)
    for _ in range(3):
        await _attach()
    redis.now += mcp_health.OPEN_S
    with structlog.testing.capture_logs() as logs:
        names, failures, breaker, _ = await _attach()
    assert names == ["shop"] and failures == {} and breaker == {}
    assert [e["name"] for e in logs if e["event"] == "mcp.breaker_probe"] == ["shop"]
    assert fleet.inits == {"shop": 4}
    assert _hash(redis, "shop")["fails"] == "0" and _notes(redis) == {}


@pytest.mark.usefixtures("quick")
async def test_the_attach_with_the_flag_off_writes_nothing(redis, monkeypatch):
    _health_on(monkeypatch, "")
    fleet = _Fleet({"shop": ["drop"]}).install(monkeypatch)
    for _ in range(4):
        names, failures, breaker, _ = await _attach()
        assert names == [] and failures == {"shop": "unreachable"} and breaker == {}
    assert fleet.inits == {"shop": 4}
    assert redis.log == []


@pytest.mark.usefixtures("quick")
async def test_a_401_is_not_counted(redis, monkeypatch):
    _Fleet({"shop": ["401"]}).install(monkeypatch)
    for _ in range(3):
        names, failures, _b, _ = await _attach()
        assert names == [] and failures == {"shop": "reconnect"}
    assert _writes(redis) == []


@pytest.mark.usefixtures("quick")
async def test_a_refusal_is_not_counted(redis, monkeypatch):
    _Fleet({"shop": ["ok"]}, refuse=frozenset({"shop"})).install(monkeypatch)
    await _attach()
    assert _writes(redis) == []


@pytest.mark.usefixtures("quick")
async def test_a_stop_writes_nothing(redis, monkeypatch):
    """A member's Stop during the connect is not a failed turn."""
    task: asyncio.Task | None = None
    _Fleet({"shop": ["hang"]}, on_hang=lambda _h: task.cancel()).install(monkeypatch)
    task = asyncio.ensure_future(_attach())
    with pytest.raises(asyncio.CancelledError):
        await task
    assert _writes(redis) == []


def test_what_is_not_a_failed_turn():
    server = _servers("shop")[0]
    c = _maf_mcp._Connect
    outcome = _maf_mcp._health_outcome
    assert outcome(c(server=server, host="h"), True) is None
    assert outcome(c(server=server, host="h"), False) is None  # a clash: it answered
    assert outcome(c(server=server, host="h", skipped=True), False) == _maf_mcp._NOT_COUNTED
    assert outcome(c(server=server, host="h", refused=True, error=ValueError()),
                   False) == _maf_mcp._NOT_COUNTED
    assert outcome(c(server=server, host="h", error=RuntimeError(), codes=[403]),
                   False) == _maf_mcp._NOT_COUNTED
    assert outcome(c(server=server, host="h", error=TimeoutError()), False) == "timeout"
    assert outcome(c(server=server, host="h", error=httpx.ConnectError("x")),
                   False) == "connect_failed"


def test_a_guard_refusal_and_the_tool_cap_are_not_counted():
    """Fix round 1: the two classes that ``_connect_retryable`` never retries
    are not a failed turn either, in the error chain or in the faults."""
    from gateway.outbound_guard import OutboundRefused

    server = _servers("shop")[0]
    c = _maf_mcp._Connect
    outcome = _maf_mcp._health_outcome
    not_counted = _maf_mcp._NOT_COUNTED
    refused = OutboundRefused("shop.example.com", "private address")
    capped = _maf_mcp.McpListTooLong("too many tools")
    wrapped = RuntimeError("tool")
    wrapped.__cause__ = capped
    group = BaseExceptionGroup("g", [ValueError("x"), refused])
    for error in (refused, capped, wrapped, group):
        assert outcome(c(server=server, host="h", error=error), False) == not_counted
    # In the faults of the client only, under a wrapper that drops the chain.
    assert outcome(c(server=server, host="h", error=RuntimeError("tool"), faults=[refused]),
                   False) == not_counted
    assert outcome(c(server=server, host="h", error=RuntimeError("tool"), faults=[capped]),
                   False) == not_counted
    # A guard timeout is a refusal of the guard too, as in the retry check.
    assert outcome(c(server=server, host="h", error=OutboundRefused("h", "timeout")),
                   False) == not_counted
    # Any other fault still counts.
    assert outcome(c(server=server, host="h", error=RuntimeError("tool"),
                     faults=[httpx.ConnectError("x")]), False) == "connect_failed"


async def test_the_gate_notes_an_answer_after_an_ok_call(redis, monkeypatch):
    """Fix round 1: ``McpPermissionGate.process`` calls ``note_server_answer``
    after a call that ran ``ok``, and never after a call that failed."""
    from acb_common.tenant_redis import organization_scope

    from tests.unit.test_mcp_call_log import _ctx, _function, _gate, _Ran

    fn = _function()
    await _fail(redis, "srv", n=2)
    with organization_scope(ORG):
        with pytest.raises(RuntimeError):
            await _gate(fn, {"readOnlyHint": True}).process(_ctx(fn), _Ran(RuntimeError("boom")))
        assert _hash(redis, "srv")["fails"] == "2"
        await _gate(fn, {"readOnlyHint": True}).process(_ctx(fn), _Ran())
    assert _hash(redis, "srv")["fails"] == "0"
    seen: list[str] = []

    async def _note(server: str) -> None:
        seen.append(server)

    monkeypatch.setattr(_maf_mcp, "note_server_answer", _note)
    await _gate(fn, {"readOnlyHint": True}).process(_ctx(fn), _Ran())
    with pytest.raises(RuntimeError):
        await _gate(fn, {"readOnlyHint": True}).process(_ctx(fn), _Ran(RuntimeError("boom")))
    assert seen == ["srv"]


async def test_a_good_call_clears_the_row(redis):
    from acb_common.tenant_redis import organization_scope

    await _fail(redis, n=2)
    with organization_scope(ORG):
        await _maf_mcp.note_server_answer("shop")
    assert _hash(redis, "shop")["fails"] == "0"


# ── H2: the §3.6 line ───────────────────────────────────────────────────────


def test_the_line_says_not_answering_since():
    from acb_skills import server_brief

    at = int(datetime(2026, 12, 5, 9, 30, tzinfo=UTC).timestamp())
    line = server_brief.reason_line("Shop App", "shop", "unreachable", since=at)
    assert line == ("- Shop App (shop): This system has not answered since 09:30 UTC, so this "
                    "message did not try it. Say so, and do not guess its data. Do not give it "
                    "as the cause of a message before 09:30 UTC unless a tool result here "
                    "shows that.")
    # CSY-13: the breaker line wins over the detail of this message, because
    # this message made no try. The detail alone gives the CSY-13 line.
    detail = server_brief.Unanswered(failed_at=datetime(2026, 12, 5, 11, 0, tzinfo=UTC))
    assert server_brief.reason_line("Shop App", "shop", "unreachable", detail, since=at) == line
    assert server_brief.reason_line("Shop App", "shop", "unreachable", detail) == (
        "- Shop App (shop): " + server_brief.unanswered_text(detail))
    assert "could not reach this system at 11:00 UTC" in server_brief.unanswered_text(detail)
    # With no breaker, the line of CSY-5 stays byte-equal.
    assert server_brief.reason_line("Shop App", "shop", "unreachable") == (
        "- Shop App (shop): " + server_brief.REASON_TEXT["unreachable"])
    assert server_brief.reason_line("Shop App", "shop", "mail", since=at) == (
        "- Shop App (shop): " + server_brief.REASON_TEXT["mail"])


def test_the_briefs_carry_the_breaker_time():
    from acb_skills import server_brief
    from orchestrator import _tool_injection

    at = int(datetime(2026, 12, 5, 9, 30, tzinfo=UTC).timestamp())
    rows = [SimpleNamespace(name="shop", label="Shop App", description="")]
    _tool_injection._note_mcp_briefs(rows, [], None, {"shop": "unreachable"}, since={"shop": at})
    try:
        assert "has not answered since 09:30 UTC" in server_brief.attached_block()
        # CSY-13 merged: with its detail of this run as well, the breaker line
        # still wins. With no breaker, the CSY-13 line shows.
        detail = server_brief.Unanswered(failed_at=datetime(2026, 12, 5, 11, 0, tzinfo=UTC))
        token = _tool_injection._UNANSWERED.set({"shop": detail})
        try:
            _tool_injection._note_mcp_briefs(rows, [], None, {"shop": "unreachable"},
                                             since={"shop": at})
            block = server_brief.attached_block()
            assert "has not answered since 09:30 UTC" in block
            assert "could not reach this system" not in block
            _tool_injection._note_mcp_briefs(rows, [], None, {"shop": "unreachable"}, since={})
            assert "could not reach this system at 11:00 UTC" in server_brief.attached_block()
        finally:
            _tool_injection._UNANSWERED.reset(token)
    finally:
        _tool_injection._note_mcp_briefs([], [], None)


# ── H8: the bell row ────────────────────────────────────────────────────────


class TestTheServerDownSource:
    """CSY-12: an open note is ONE row of the needs source ``mcp_health``,
    kind ``server_down``, for the admin in ``connected_by``. A row that names
    no member goes to each holder of ``integrations:manage``. Mutations, each
    killed here: drop the flag gate, give the row to each member, keep a row
    of a server that left the registry."""

    ME = "admin@customer.example"

    @pytest.fixture(autouse=True)
    def _access(self, monkeypatch):
        """The one access read, faked: each email in ``self.holders`` is an
        active member with ``integrations:manage``. Any other email is not.
        The probe on read is faked too, so no handshake runs here."""
        from acb_auth import access as acb_access
        from gateway.connections import mcp_health_probe

        self.holders = {"someone@customer.example"}
        #: Still holds the right, but the membership is not active.
        self.inactive: set[str] = set()
        #: The access read raises the pool timeout for these.
        self.unreadable: set[str] = set()
        self.asked: list[tuple[str, str]] = []
        self.probed: list[list[str]] = []

        async def _resolve(email: str, org: str, *, strict: bool = False) -> EffectiveAccess:
            self.asked.append((email, org))
            if email in self.unreadable:
                raise acb_access.IdentityUnavailable("pool timeout")
            right = frozenset({"integrations:manage"})
            if email in self.inactive:
                # ``EffectiveAccess.has`` already says no for an inactive
                # member. This stub says yes, so the fence pins the source's
                # OWN ``is_active`` check, and does not lean on ``has``.
                return SimpleNamespace(is_active=False, has=lambda p: p in right)
            if email not in self.holders:
                return EffectiveAccess(is_active=False)
            return EffectiveAccess(role_granted=right)

        monkeypatch.setattr(acb_access, "resolve_access_in_org", _resolve)
        monkeypatch.setattr(mcp_health_probe, "schedule",
                            lambda _org, names: self.probed.append(list(names)) or 0)

    def _user(self, email: str = ME) -> UserContext:
        return UserContext(
            email=email, role=UserRole.EMPLOYEE, organization_id=ORG,
            access=EffectiveAccess(role_granted=frozenset({
                "feature:integrations", "integrations:manage"})))

    def _rows(self, monkeypatch, *rows: tuple[str, str | None],
              disabled: frozenset[str] = frozenset()) -> list[str]:
        from gateway.connections import mcp as mcp_registry

        reads: list[str] = []

        async def _meta(org: str) -> list[Any]:
            reads.append(org)
            return [SimpleNamespace(name=n, label=n.title() + " App", connected_by=by,
                                    enabled=n not in disabled,
                                    status="disconnected" if n in disabled else "connected")
                    for n, by in rows]

        monkeypatch.setattr(mcp_registry, "enabled_meta", _meta)
        return reads

    async def test_flag_off_is_absent_and_reads_nothing(self, redis, monkeypatch):
        from gateway.routes.shell import needs

        _health_on(monkeypatch, "")
        reads = self._rows(monkeypatch, ("shop", self.ME))
        with pytest.raises(needs.SourceAbsent):
            await needs._servers_down(self._user())
        assert reads == [] and redis.log == []

    async def test_no_note_reads_no_row(self, redis, monkeypatch):
        from gateway.routes.shell import needs

        reads = self._rows(monkeypatch, ("shop", self.ME))
        found = await needs._servers_down(self._user())
        assert found.rows == [] and reads == []

    async def test_the_admin_who_connected_it_gets_one_row(self, redis, monkeypatch):
        from gateway.routes.shell import needs

        await _fail(redis, n=5, step=mcp_health.OPEN_S)
        reads = self._rows(monkeypatch, ("shop", self.ME.upper()))
        found = await needs._servers_down(self._user())
        assert reads == [ORG]
        assert found.rows == [{
            "id": "mcp_health:shop", "app": "integrations", "kind": "server_down",
            "title": "Shop App is not answering the chat",
            "detail": ("The chat skips it for now, because it timed out in 3 turns in a row. "
                       "Open it and run Test."),
            "href": "/integrations?view=connections&server=shop",
            "at": datetime.fromtimestamp(T0 + 2 * mcp_health.OPEN_S, UTC).isoformat(),
            "act": None, "act_ref": None}]

    async def test_another_admin_gets_no_row(self, redis, monkeypatch):
        from gateway.routes.shell import needs

        await _fail(redis, n=3)
        self._rows(monkeypatch, ("shop", "someone@customer.example"))
        assert (await needs._servers_down(self._user())).rows == []
        assert self.asked == [("someone@customer.example", ORG)]

    @pytest.mark.parametrize("holds", [False, True])
    async def test_an_admin_who_left_or_lost_the_right_passes_the_row_on(
            self, redis, monkeypatch, holds):
        """Fix round 1: ``connected_by`` names someone who is no longer an
        active member with ``integrations:manage``. Then each holder of the
        right gets the row. One access read for each owner, not each note."""
        from gateway.routes.shell import needs

        self.holders = {"someone@customer.example"} if holds else set()
        await _fail(redis, "shop", n=3)
        await _fail(redis, "books", n=3)
        self._rows(monkeypatch, ("shop", "someone@customer.example"),
                   ("books", "Someone@customer.example"))
        rows = (await needs._servers_down(self._user())).rows
        assert sorted(r["id"] for r in rows) == ([] if holds else
                                                 ["mcp_health:books", "mcp_health:shop"])
        assert self.asked == [("someone@customer.example", ORG)]

    async def test_an_inactive_admin_who_still_holds_the_right_passes_the_row_on(
            self, redis, monkeypatch):
        """Fix round 2: the right alone is not enough. A member whose
        membership is not active is not the owner, so the row comes to me.
        A gate that drops ``access.is_active`` fails here."""
        from gateway.routes.shell import needs

        self.inactive = {"someone@customer.example"}
        await _fail(redis, n=3)
        self._rows(monkeypatch, ("shop", "someone@customer.example"))
        [row] = (await needs._servers_down(self._user())).rows
        assert row["id"] == "mcp_health:shop"
        # The real access type agrees: an inactive member holds no right.
        inactive = EffectiveAccess(is_active=False,
                                   role_granted=frozenset({"integrations:manage"}))
        assert not inactive.has("integrations:manage")

    async def test_an_owner_whose_access_read_fails_passes_the_row_on(self, redis, monkeypatch):
        """Fix round 2: ``IdentityUnavailable`` (a pool timeout) reads as no
        for that owner. The source does not fail, and each holder of the right
        gets the row, so a fault never hides an outage."""
        from gateway.routes.shell import needs

        self.unreadable = {"someone@customer.example"}
        await _fail(redis, n=3)
        self._rows(monkeypatch, ("shop", "someone@customer.example"))
        [row] = (await needs._servers_down(self._user())).rows
        assert row["id"] == "mcp_health:shop"

    async def test_a_disabled_server_gets_no_probe(self, redis, monkeypatch):
        """Fix round 2: the source hands only an enabled, connected server to
        the probe, so no stored header goes to a disabled one."""
        from gateway.routes.shell import needs

        await _fail(redis, "shop", n=3)
        await _fail(redis, "books", n=3)
        self._rows(monkeypatch, ("shop", self.ME), ("books", self.ME),
                   disabled=frozenset({"books"}))
        await needs._servers_down(self._user())
        assert self.probed == [["shop"]]

    async def test_each_open_note_starts_a_probe(self, redis, monkeypatch):
        """§3.6 rule 5: the read hands each open note of a server in the
        registry to the probe on read, and does not wait on it."""
        from gateway.routes.shell import needs

        await _fail(redis, "shop", n=3)
        await _fail(redis, "gone", n=3)
        self._rows(monkeypatch, ("shop", self.ME))
        await needs._servers_down(self._user())
        assert self.probed == [["shop"]]

    @pytest.mark.parametrize("by", [None, "", "migrated-from-mcp-servers"])
    async def test_a_row_with_no_member_goes_to_each_admin(self, redis, monkeypatch, by):
        from gateway.routes.shell import needs

        await _fail(redis, n=3)
        self._rows(monkeypatch, ("shop", by))
        [row] = (await needs._servers_down(self._user())).rows
        assert row["id"] == "mcp_health:shop"

    async def test_a_server_that_left_the_registry_gets_no_row(self, redis, monkeypatch):
        from gateway.routes.shell import needs

        await _fail(redis, n=3)
        self._rows(monkeypatch, ("books", self.ME))
        assert (await needs._servers_down(self._user())).rows == []

    def test_the_source_is_registered_with_the_right_of_the_test(self):
        from gateway.reach import classes
        from gateway.routes.shell import needs

        provider = needs.REGISTRY["mcp_health"]
        assert provider.kinds == {"server_down"}
        assert provider.permission == "integrations:manage"
        assert provider.features == ("integrations",) and provider.needs
        order = list(needs.KIND_ORDER)
        assert order.index("server_down") == order.index("connection_attention") + 1
        assert "server_down" not in needs.YIELDING_KINDS
        assert classes.REACH_CLASS["server_down"] == "none"


# ── H9: the Integrations row and the Test ───────────────────────────────────


async def test_the_mcp_row_carries_the_health(redis, monkeypatch):
    from gateway.connections import mcp as mcp_registry
    from gateway.routes import integrations_connections as ic

    srv = SimpleNamespace(
        name="shop", transport="http-sse", agent_scope=("*",), always_confirm=False,
        read_only_key=False, description="", url="https://shop.example.com/mcp",
        connector={}, label="Shop App", status="connected", last_error=None,
        connected_by="admin@customer.example", oauth=False, last_test=None,
        connection_id="", consent_id="", header_names=(), enabled=True)

    async def _list(org: str) -> list[Any]:
        return [srv]

    monkeypatch.setattr(mcp_registry, "list_servers", _list)
    from gateway.connections import mcp_health_probe

    probed: list[list[str]] = []
    monkeypatch.setattr(mcp_health_probe, "schedule",
                        lambda _org, names: probed.append(list(names)) or 0)
    user = SimpleNamespace(organization_id=ORG, email="admin@customer.example",
                           has_permission=lambda _p: True)
    await _fail(redis, n=3, code="timeout")
    [row] = await ic._mcp_rows(ORG, user)
    assert row.health is not None and row.health.state == "down"
    assert row.health.since == T0 and row.health.reason == "timeout"
    assert probed == [["shop"]]  # §3.6 rule 5: an open breaker starts the probe
    _health_on(monkeypatch, "")
    redis.log.clear()
    [row] = await ic._mcp_rows(ORG, user)
    assert row.health is None and redis.log == []


async def test_a_disabled_row_gets_no_probe_from_the_list(redis, monkeypatch):
    """Fix round 2: ``list_servers`` gives disabled rows too. The list shows
    their health, but only an enabled, connected row gets the probe."""
    from gateway.connections import mcp as mcp_registry
    from gateway.connections import mcp_health_probe
    from gateway.routes import integrations_connections as ic

    def _srv(name: str, enabled: bool) -> Any:
        return SimpleNamespace(
            name=name, transport="http-sse", agent_scope=("*",), always_confirm=False,
            read_only_key=False, description="", url=f"https://{name}.example.com/mcp",
            connector={}, label=name.title(), status="connected" if enabled else "disconnected",
            last_error=None, connected_by="admin@customer.example", oauth=False, last_test=None,
            connection_id="", consent_id="", header_names=(), enabled=enabled)

    async def _list(org: str) -> list[Any]:
        return [_srv("shop", True), _srv("books", False)]

    probed: list[list[str]] = []
    monkeypatch.setattr(mcp_registry, "list_servers", _list)
    monkeypatch.setattr(mcp_health_probe, "schedule",
                        lambda _org, names: probed.append(list(names)) or 0)
    await _fail(redis, "shop", n=3)
    await _fail(redis, "books", n=3)
    user = SimpleNamespace(organization_id=ORG, email="admin@customer.example",
                           has_permission=lambda _p: True)
    rows = {row.id: row for row in await ic._mcp_rows(ORG, user)}
    assert rows["mcp:books"].health is not None and rows["mcp:books"].health.breaker_open
    assert probed == [["shop"]]


async def test_a_test_that_passes_closes_the_breaker(redis, monkeypatch):
    from gateway.connections import mcp as mcp_registry
    from gateway.connections import mcp_tools
    from gateway.routes import integrations_connections as ic

    srv = SimpleNamespace(name="shop", transport="http-sse", url="https://shop.example.com/mcp",
                          headers={}, oauth=False)

    async def _get(org: str, name: str) -> Any:
        return srv

    async def _handshake(_srv: Any) -> int:
        return 1

    async def _record(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(mcp_registry, "get_one", _get)
    monkeypatch.setattr(mcp_tools, "handshake", _handshake)
    monkeypatch.setattr(ic, "_record_test", _record)
    monkeypatch.setattr(ic, "replace", lambda s, **_kw: s)
    monkeypatch.setattr(ic, "_org", lambda _u: ORG)
    await _fail(redis, n=3)
    out = await ic.run_stored_mcp_test("shop", SimpleNamespace(email="admin@customer.example"))
    assert out.ok is True
    assert _notes(redis) == {} and _hash(redis, "shop")["fails"] == "0"
    assert (await mcp_health.gate(ORG, ["shop"]))["shop"] == mcp_health.CLOSED


async def test_a_link_row_gets_no_read_probe(redis, monkeypatch):
    """A ``link`` row has no URL. A read probe would claim the 120 s lock,
    send nothing, and keep a turn from trying the program again."""
    from gateway.connections import mcp as mcp_registry
    from gateway.connections import mcp_health_probe
    from gateway.routes import integrations_connections as ic

    srv = SimpleNamespace(
        name="tally", transport="link", agent_scope=("*",), always_confirm=False,
        read_only_key=False, description="", url="", connector={}, label="Tally",
        status="connected", last_error=None, connected_by="admin@customer.example",
        oauth=False, last_test=None, connection_id="", consent_id="", header_names=(),
        enabled=True)

    async def _list(org: str) -> list[Any]:
        return [srv]

    probed: list[list[str]] = []
    monkeypatch.setattr(mcp_registry, "list_servers", _list)
    monkeypatch.setattr(mcp_health_probe, "schedule",
                        lambda _org, names: probed.append(list(names)) or 0)
    await _fail(redis, "tally", n=3)
    redis.now += mcp_health.OPEN_S
    user = SimpleNamespace(organization_id=ORG, email="admin@customer.example",
                           has_permission=lambda _p: True)
    await ic._mcp_rows(ORG, user)
    assert probed == [[]] and mcp_health_probe.live(srv) is False
    assert (await mcp_health.gate(ORG, ["tally"]))["tally"].state == "probe"


@pytest.mark.parametrize("ok", [True, False])
async def test_a_link_test_closes_the_breaker_only_when_it_passes(redis, monkeypatch, ok):
    from gateway.connections import mcp as mcp_registry
    from gateway.routes import integrations_connections as ic

    srv = SimpleNamespace(name="tally", transport=mcp_registry.LINK_TRANSPORT)

    async def _get(org: str, name: str) -> Any:
        return srv

    async def _test(org: str, row: Any) -> Any:
        return ic.McpTestOut(ok=ok, error=None if ok else "link_no_poll")

    monkeypatch.setattr(mcp_registry, "get_one", _get)
    monkeypatch.setattr(ic, "_link_test", _test)
    monkeypatch.setattr(ic, "_org", lambda _u: ORG)
    await _fail(redis, "tally", n=3)
    out = await ic.run_stored_mcp_test("tally", SimpleNamespace(email="admin@customer.example"))
    assert out.ok is ok
    assert _hash(redis, "tally")["fails"] == ("0" if ok else "3")
    assert (_notes(redis) == {}) is ok


# ── H11: the probe on read (§3.6 rule 5) ────────────────────────────────────


class TestTheProbeOnRead:
    """Fix round 1: a read of an open breaker older than 2 minutes starts ONE
    background probe. It claims the lock of the turn's probe, runs the Test
    handshake, and records the answer. The read never waits on it.
    Mutations, each killed here: drop the lock claim (two probes), await the
    task in the read (the read hangs), probe a breaker younger than 2 minutes."""

    @pytest.fixture(autouse=True)
    def _probe(self, redis, monkeypatch):
        from gateway.connections import mcp_health_probe

        self.mod = mcp_health_probe
        self.real = mcp_health_probe._handshake
        self.calls: list[str] = []
        self.answer: str | None = None
        self.gate = asyncio.Event()
        self.gate.set()

        async def _handshake(org: str, name: str) -> str | None:
            assert org == ORG
            self.calls.append(name)
            await self.gate.wait()
            return self.answer

        monkeypatch.setattr(mcp_health_probe, "_handshake", _handshake)
        yield
        for task in list(mcp_health_probe._TASKS):
            task.cancel()
        mcp_health_probe._INFLIGHT.clear()

    async def _drain(self) -> None:
        while self.mod._TASKS:
            await asyncio.gather(*list(self.mod._TASKS), return_exceptions=True)

    async def _read(self) -> dict[str, Any]:
        from gateway.routes import integrations_connections as ic

        return await ic._mcp_health(ORG, ["shop"], live={"shop"})

    async def test_a_stale_breaker_gets_one_probe_and_closes(self, redis):
        await _fail(redis, n=3)
        redis.now += mcp_health.OPEN_S
        health = await self._read()
        assert health["shop"]["breaker_open"] is True  # the read did not wait
        await self._drain()
        assert self.calls == ["shop"]
        assert _notes(redis) == {} and _hash(redis, "shop")["fails"] == "0"
        assert (await mcp_health.gate(ORG, ["shop"]))["shop"] == mcp_health.CLOSED

    async def test_two_reads_give_one_probe(self, redis):
        await _fail(redis, n=3)
        redis.now += mcp_health.OPEN_S
        self.gate.clear()
        await self._read()
        await asyncio.sleep(0.05)
        await self._read()  # the same process: the first task is in flight
        self.mod._INFLIGHT.clear()  # another process: only the lock stops it
        await self._read()
        await asyncio.sleep(0.05)
        self.gate.set()
        await self._drain()
        assert self.calls == ["shop"]

    async def test_the_read_never_waits_on_the_probe(self, redis):
        await _fail(redis, n=3)
        redis.now += mcp_health.OPEN_S
        self.gate.clear()  # the handshake hangs
        health = await asyncio.wait_for(self._read(), 1.0)
        assert health["shop"]["state"] == "down" and len(self.mod._TASKS) == 1
        self.gate.set()
        await self._drain()

    async def test_a_young_breaker_gets_no_probe(self, redis):
        await _fail(redis, n=3)
        await self._read()
        await self._drain()
        assert self.calls == []

    async def test_a_failed_probe_opens_it_for_two_more_minutes(self, redis):
        await _fail(redis, n=3)
        redis.now += mcp_health.OPEN_S
        self.answer = "timeout"
        await self._read()
        await self._drain()
        assert self.calls == ["shop"]
        assert _hash(redis, "shop")["open_at"] == str(redis.now)
        assert len(_notes(redis)) == 1  # still one note for the outage
        assert (await mcp_health.gate(ORG, ["shop"]))["shop"].state == "open"

    @pytest.mark.parametrize("code", ["unauthorized", "url_refused", "too_large", "skipped"])
    async def test_a_code_that_is_not_a_failed_turn_writes_no_row(self, redis, code):
        await _fail(redis, n=3)
        redis.now += mcp_health.OPEN_S
        before = dict(_hash(redis, "shop"))
        self.answer = code
        await self._read()
        await self._drain()
        assert self.calls == ["shop"] and _hash(redis, "shop") == before

    async def test_flag_off_starts_nothing(self, redis, monkeypatch):
        _health_on(monkeypatch, "")
        assert self.mod.schedule(ORG, ["shop"]) == 0 and not self.mod._TASKS

    async def test_the_handshake_is_the_handshake_of_the_test(self, monkeypatch):
        """The real ``_handshake``: the stored server, its headers, and the
        code of ``mcp_probe.failure_code``."""
        from gateway.connections import mcp as mcp_registry
        from gateway.connections import mcp_tools

        srv = SimpleNamespace(name="shop", transport="http-sse", enabled=True, status="connected",
                              url="https://shop.example.com/mcp", headers={"x": "1"}, oauth=False)
        off = SimpleNamespace(**{**vars(srv), "name": "off", "enabled": False,
                                 "status": "disconnected"})
        sent: list[Any] = []

        async def _get(org: str, name: str) -> Any:
            return {"shop": srv, "off": off}.get(name)

        async def _handshake(server: Any) -> int:
            sent.append(server)
            raise httpx.ConnectTimeout("slow")

        monkeypatch.setattr(mcp_registry, "get_one", _get)
        monkeypatch.setattr(mcp_tools, "handshake", _handshake)
        monkeypatch.setattr(self.mod, "replace", lambda s, **kw: SimpleNamespace(**{**vars(s), **kw}))
        assert await self.real(ORG, "shop") == "timeout"
        assert sent[0].headers == {"x": "1"}
        assert await self.real(ORG, "gone") == "skipped"
        # Fix round 2: a disabled row sends nothing, also when a caller asks.
        assert await self.real(ORG, "off") == "skipped" and len(sent) == 1

    async def test_two_schedules_in_one_process_give_one_task(self, redis, monkeypatch):
        """Fix round 2: the in-process de-dupe alone. The lock is faked to
        grant every time, so only ``_INFLIGHT`` stops the second task."""
        async def _always(org: str, servers: Any, *, now: int | None = None) -> Any:
            return {s: mcp_health.Gate("probe", T0) for s in servers}

        monkeypatch.setattr(mcp_health, "gate", _always)
        self.gate.clear()
        assert self.mod.schedule(ORG, ["shop"]) == 1
        await asyncio.sleep(0.05)
        assert self.mod.schedule(ORG, ["shop"]) == 0
        assert len(self.mod._TASKS) == 1
        self.gate.set()
        await self._drain()
        assert self.calls == ["shop"]
        # The task ended, so the next read may start one again.
        assert self.mod.schedule(ORG, ["shop"]) == 1
        await self._drain()
        assert self.calls == ["shop", "shop"]
