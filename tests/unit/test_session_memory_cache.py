"""Unit tests for session-scoped memory caching (Phase 4).

The memory block must be fetched ONCE per session (thread) and reused across
turns, so ``[stable prefix + memory]`` stays byte-stable and cache-eligible.
"""
from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common.tenant_redis import TenantRedis
from acb_memory import session_cache, tenant_guard
from acb_memory._read_faults import collect_read_faults, note_read_fault
from acb_memory.session_cache import (
    get_session_memory,
    invalidate_session_memory,
)

#: Task 570: the block is keyed by the org, through the tenant wrapper. Each
#: fake below is the RAW client behind ``TenantRedis``, so a test sees the
#: wire keys that production writes.
ORG = "org-aaaaaaaa"
ORG_B = "org-bbbbbbbb"


class _FakeRedis:
    """Minimal async Redis double: get / setex / delete over an in-mem dict."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.get_calls = 0
        self.setex_calls = 0

    async def get(self, key: str):
        self.get_calls += 1
        return self.store.get(key)

    async def setex(self, key: str, ttl: int, value: str) -> None:
        self.setex_calls += 1
        self.store[key] = value

    async def delete(self, *keys: str) -> None:
        # Variadic, like redis-py's own `delete(*names)`. A single-key double
        # made the production call look broken when it was the double that was.
        for key in keys:
            self.store.pop(key, None)


@pytest.fixture(autouse=True)
def _enable(monkeypatch):
    monkeypatch.setenv("SESSION_MEMORY_CACHE", "1")
    monkeypatch.setenv("SESSION_MEMORY_CACHE_TTL", "600")


async def test_builds_once_then_reuses_across_turns():
    redis = _FakeRedis()
    calls = {"n": 0}

    async def build() -> str:
        calls["n"] += 1
        return f"MEM v{calls['n']}"

    # Turn 1 — miss → build + store.
    b1 = await get_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id="t1", build=build)
    # Turns 2 & 3 — hits → reuse, no rebuild.
    b2 = await get_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id="t1", build=build)
    b3 = await get_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id="t1", build=build)

    assert b1 == b2 == b3 == "MEM v1"  # byte-stable across the session
    assert calls["n"] == 1             # built exactly once
    assert redis.setex_calls == 1


async def test_empty_block_is_cached_too():
    # A session with no memory should not re-run the semantic search each turn.
    redis = _FakeRedis()
    calls = {"n": 0}

    async def build() -> str:
        calls["n"] += 1
        return ""

    await get_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id="t2", build=build)
    await get_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id="t2", build=build)
    assert calls["n"] == 1
    assert redis.setex_calls == 1


async def test_no_thread_id_skips_cache_builds_every_time():
    redis = _FakeRedis()
    calls = {"n": 0}

    async def build() -> str:
        calls["n"] += 1
        return "X"

    await get_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id=None, build=build)
    await get_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id=None, build=build)
    assert calls["n"] == 2
    assert redis.get_calls == 0  # never touched the cache


async def test_disabled_flag_bypasses_cache(monkeypatch):
    monkeypatch.setenv("SESSION_MEMORY_CACHE", "0")
    redis = _FakeRedis()
    calls = {"n": 0}

    async def build() -> str:
        calls["n"] += 1
        return "X"

    await get_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id="t3", build=build)
    await get_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id="t3", build=build)
    assert calls["n"] == 2
    assert redis.get_calls == 0


async def test_no_redis_degrades_to_fresh_fetch():
    calls = {"n": 0}

    async def build() -> str:
        calls["n"] += 1
        return "X"

    out = await get_session_memory(redis=None, organization_id=ORG, thread_id="t4", build=build)
    assert out == "X"
    assert calls["n"] == 1


async def test_redis_error_falls_back_to_build():
    class _Broken:
        async def get(self, key):
            raise RuntimeError("redis down")

        async def setex(self, *a):
            raise RuntimeError("redis down")

    calls = {"n": 0}

    async def build() -> str:
        calls["n"] += 1
        return "FRESH"

    out = await get_session_memory(redis=TenantRedis(_Broken()), organization_id=ORG, thread_id="t5", build=build)
    assert out == "FRESH"  # never raised; degraded to a fresh build
    assert calls["n"] == 1


async def test_invalidate_drops_the_session_block():
    redis = _FakeRedis()

    async def build() -> str:
        return "A"

    await get_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id="t6", build=build)
    assert redis.store  # something cached
    await invalidate_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id="t6")
    assert f"cc:{ORG}:session-mem:t6" not in redis.store
    assert redis.store == {}


@pytest.mark.asyncio
async def test_invalidate_clears_every_clearance_variant():
    """A thread has one cache entry per clearance since the key gained that
    suffix, so invalidation must clear them all — otherwise a written fact
    takes up to the TTL to show up in a shared room."""
    redis = _FakeRedis()

    async def build() -> str:
        return "A"

    await get_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id="t7", build=build, clearance="solo")
    await get_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id="t7", build=build, clearance="room")
    assert len(redis.store) == 2

    async def _scan_iter(match="", count=64):
        prefix = match.rstrip("*")
        for k in list(redis.store):
            if k.startswith(prefix):
                yield k

    redis.scan_iter = _scan_iter
    await invalidate_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id="t7")
    assert redis.store == {}


@pytest.mark.asyncio
async def test_invalidate_still_drops_the_base_key_without_scan():
    """A client with no SCAN must not lose invalidation entirely.

    Both deletes used to share one try block, so a missing `scan` skipped the
    base delete too — silently doing nothing, which is worse than the
    single-key behaviour it replaced.
    """
    redis = _FakeRedis()

    async def build() -> str:
        return "A"

    await get_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id="t8", build=build)
    assert redis.store
    await invalidate_session_memory(redis=TenantRedis(redis), organization_id=ORG, thread_id="t8")   # no .scan_iter
    assert redis.store == {}


# ---------------------------------------------------------------------------
# Task 570 (H5, R5): the key carries the org.
# ---------------------------------------------------------------------------


async def test_the_key_is_prefixed_by_the_org_with_the_same_ttl():
    redis = _FakeRedis()
    ttls: list[int] = []
    setex = redis.setex

    async def _setex(key: str, ttl: int, value: str) -> None:
        ttls.append(ttl)
        await setex(key, ttl, value)

    redis.setex = _setex

    async def build() -> str:
        return "A"

    await get_session_memory(
        redis=TenantRedis(redis), organization_id=ORG, thread_id="t9",
        build=build, clearance="fp1",
    )
    assert list(redis.store) == [f"cc:{ORG}:session-mem:t9:fp1"]
    assert ttls == [600]


async def test_two_orgs_with_the_same_thread_do_not_share_a_block():
    """The same thread id in two orgs is two keys. Org B never reads the
    private block that org A cached."""
    redis = _FakeRedis()

    async def build_a() -> str:
        return "ORG A PRIVATE FACTS"

    async def build_b() -> str:
        return "org b facts"

    first = await get_session_memory(
        redis=TenantRedis(redis), organization_id=ORG, thread_id="same", build=build_a,
    )
    second = await get_session_memory(
        redis=TenantRedis(redis), organization_id=ORG_B, thread_id="same", build=build_b,
    )
    assert first == "ORG A PRIVATE FACTS"
    assert second == "org b facts"
    assert sorted(redis.store) == [
        f"cc:{ORG}:session-mem:same", f"cc:{ORG_B}:session-mem:same",
    ]
    await invalidate_session_memory(
        redis=TenantRedis(redis), organization_id=ORG_B, thread_id="same",
    )
    assert list(redis.store) == [f"cc:{ORG}:session-mem:same"]


async def test_no_org_caches_nothing_and_builds_each_turn():
    redis = _FakeRedis()
    calls = {"n": 0}

    async def build() -> str:
        calls["n"] += 1
        return "X"

    for _ in range(2):
        out = await get_session_memory(
            redis=TenantRedis(redis), organization_id=None, thread_id="t10", build=build,
        )
        assert out == "X"
    assert calls["n"] == 2
    assert redis.get_calls == 0 and redis.store == {}


async def test_an_org_id_that_the_wrapper_refuses_builds_and_never_raises():
    redis = _FakeRedis()

    async def build() -> str:
        return "Y"

    out = await get_session_memory(
        redis=TenantRedis(redis), organization_id="bad:org*", thread_id="t11", build=build,
    )
    assert out == "Y"
    assert redis.store == {}


async def test_a_raw_string_client_path_is_gone():
    """The old raw shape ``session_mem:<thread>`` is never read or written."""
    redis = _FakeRedis()
    redis.store["session_mem:t12"] = "STALE RAW BLOCK"

    async def build() -> str:
        return "fresh"

    out = await get_session_memory(
        redis=TenantRedis(redis), organization_id=ORG, thread_id="t12", build=build,
    )
    assert out == "fresh"
    assert redis.store["session_mem:t12"] == "STALE RAW BLOCK"


# ---------------------------------------------------------------------------
# Task 6865: a read that failed is not "no memory" for ten minutes.
# ---------------------------------------------------------------------------


class _TtlRedis(_FakeRedis):
    """Keeps the TTL of each write too."""

    def __init__(self) -> None:
        super().__init__()
        self.ttls: list[int] = []

    async def setex(self, key: str, ttl: int, value: str) -> None:
        self.ttls.append(ttl)
        await super().setex(key, ttl, value)


class _Mem0:
    """The mem0 client. ``answer`` maps a scope to its rows or its fault."""

    def __init__(self, answer: dict[str, Any]) -> None:
        self.answer = answer

    def search(self, *, query: str, top_k: int, filters: dict) -> dict:
        got = self.answer.get(filters["user_id"], [])
        if isinstance(got, BaseException):
            raise got
        return {"results": got}


@pytest.fixture
def turn(monkeypatch):
    """One chat turn through the real pre-read, the real clients and the cache."""
    from acb_common.db import bind_tenant, release_tenant
    from acb_memory import graphiti_client, mem0_client
    from gateway import memory_preread

    redis, logs = _TtlRedis(), []

    async def ok() -> bool:
        return True

    class _Log:
        def warning(self, event: str, **kw: Any) -> None:
            logs.append((event, kw))

        def debug(self, *_: Any, **__: Any) -> None: ...

        info = debug

    async def run(answer: dict[str, Any], graph: Any = None) -> str:
        client = mem0_client.MemoryClient()
        client._client = _Mem0(answer)
        monkeypatch.setattr(mem0_client, "get_memory_client", lambda: client)
        kg = graphiti_client.GraphitiClient()
        kg._init_attempted, kg._graphiti = True, graph
        monkeypatch.setattr(graphiti_client, "get_graphiti_client", lambda: kg)
        token = bind_tenant(ORG)
        try:
            return await memory_preread.memory_preread(
                user_id="a@example.com", agent_name="orchestrator", thread_id="t6865", message="the plan")
        finally:
            release_tenant(token)

    monkeypatch.setattr(mem0_client, "memory_tenancy_ok", ok)
    monkeypatch.setattr(graphiti_client, "memory_tenancy_ok", ok)
    monkeypatch.setattr(memory_preread, "_redis_client", lambda: TenantRedis(redis))
    monkeypatch.setattr(session_cache, "_log", _Log())
    return SimpleNamespace(run=run, redis=redis, logs=logs)


async def test_a_read_that_found_nothing_stays_for_the_full_time(turn):
    assert await turn.run({}) == ""
    assert turn.redis.ttls == [600] and turn.logs == []


async def test_a_read_that_failed_stays_for_a_short_time_and_the_log_says_why(turn):
    assert await turn.run({"a@example.com": TimeoutError("the plan of a@example.com")}) == ""
    assert turn.redis.ttls == [session_cache.FAULT_TTL_S] and session_cache.FAULT_TTL_S <= 60
    assert turn.logs == [("session_mem.not_read", {
        "thread": "t6865", "faults": ["mem0.search: TimeoutError"], "ttl": session_cache.FAULT_TTL_S})]
    # The time is over, and the store answers again: the next turn has memory.
    turn.redis.store.clear()
    assert "- likes tea" in await turn.run({"a@example.com": [{"memory": "likes tea"}]})
    assert turn.redis.ttls[-1] == 600 and len(turn.logs) == 1


async def test_a_block_with_one_failed_read_is_a_short_block_too(turn):
    """The facts that did arrive reach the turn, and the rest gets its chance soon."""
    got = await turn.run({"a@example.com": [{"memory": "likes tea"}], f"org:{ORG}": RuntimeError("x")})
    assert "- likes tea" in got
    assert turn.redis.ttls == [session_cache.FAULT_TTL_S]


async def test_a_graph_search_that_failed_counts_too(turn):
    class _Graph:
        async def search(self, **_: Any) -> list:
            raise ConnectionError("down")

    await turn.run({}, graph=_Graph())
    assert turn.logs[0][1]["faults"] == ["graphiti.search: ConnectionError"]


async def test_a_fault_never_makes_a_block_stay_longer(turn, monkeypatch):
    monkeypatch.setenv("SESSION_MEMORY_CACHE_TTL", "5")
    await turn.run({"a@example.com": TimeoutError()})
    assert turn.redis.ttls == [5]


async def test_the_fault_of_one_turn_does_not_reach_the_next(turn):
    """The list is of one build, also when two builds run at the same time."""
    async def bad() -> str:
        await asyncio.sleep(0)
        note_read_fault("x", TimeoutError())
        return "bad"

    async def good() -> str:
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        return "good"

    redis = TenantRedis(turn.redis)
    await asyncio.gather(*(
        get_session_memory(redis=redis, organization_id=ORG, thread_id=build.__name__, build=build)
        for build in (bad, good)))
    assert sorted(turn.redis.ttls) == [session_cache.FAULT_TTL_S, 600]
    note_read_fault("outside", TimeoutError())  # no build listens, and nothing breaks


async def test_the_guard_notes_a_fault_and_not_a_refusal(monkeypatch):
    """Two organizations are the state of the box. A database that does not
    answer is a fault."""
    monkeypatch.setattr(tenant_guard, "memory_flags_on", lambda: ("mem0",))

    async def two() -> tuple[str, ...]:
        return ("a", "b")

    async def down() -> tuple[str, ...]:
        raise ConnectionError("down")

    try:
        for probe, want in ((down, ["tenant_guard: ConnectionError"]), (two, [])):
            tenant_guard.reset_memory_tenancy()
            monkeypatch.setattr(tenant_guard, "_probe_organizations", probe)
            with collect_read_faults() as faults:
                assert await tenant_guard.memory_tenancy_ok() is False
            assert faults == want
    finally:
        tenant_guard.reset_memory_tenancy()


async def test_a_store_that_does_not_start_is_a_fault(monkeypatch):
    """The client of a store can fail while the first read of the process builds it."""
    from acb_memory import graphiti_client, mem0_client

    async def ok() -> bool:
        return True

    def down(*_: Any, **__: Any) -> Any:
        raise ConnectionError("down")

    settings = SimpleNamespace(
        mem0_enabled=True, graphiti_enabled=True, neo4j_password="x", litellm_base_url="http://x",
        litellm_master_key="x", database_url="postgresql://u:p@h:1/d")
    for module in (mem0_client, graphiti_client):
        monkeypatch.setattr(module, "get_settings", lambda: settings)
        monkeypatch.setattr(module, "memory_tenancy_ok", ok)
        monkeypatch.setattr(module, "gateway_only_env", down)
    with collect_read_faults() as faults:
        assert await mem0_client.MemoryClient().search("a@example.com", "q") == []
        assert await graphiti_client.GraphitiClient().search("q", organization_id=ORG) == []
    assert faults == ["mem0.start: ConnectionError", "graphiti.start: ConnectionError"]


async def test_a_graph_that_hangs_does_not_hold_the_turn(turn, monkeypatch):
    """While Neo4j is down, its driver tries again for about 30 s."""
    from acb_memory import graphiti_client

    class _Graph:
        async def search(self, **_: Any) -> list:
            await asyncio.sleep(30)
            return []

    assert graphiti_client.SEARCH_TIMEOUT_S <= 5
    monkeypatch.setattr(graphiti_client, "SEARCH_TIMEOUT_S", 0.05)
    at = time.monotonic()
    got = await turn.run({"a@example.com": [{"memory": "likes tea"}]}, graph=_Graph())
    assert time.monotonic() - at < 10 and "- likes tea" in got
    assert turn.logs[0][1]["faults"] == ["graphiti.search: TimeoutError"]


async def test_the_warning_of_a_failed_search_holds_no_private_text(turn, monkeypatch):
    from acb_memory import graphiti_client, mem0_client

    said: list[Any] = []
    log = SimpleNamespace(warning=lambda *a, **kw: said.append((a, kw)), debug=lambda *_, **__: None)
    for module in (mem0_client, graphiti_client):
        monkeypatch.setattr(module, "_log", log)

    class _Graph:
        async def search(self, **_: Any) -> list:
            raise ValueError("the plan of a@example.com")

    await turn.run({"a@example.com": ValueError("the plan of a@example.com")}, graph=_Graph())
    assert len(said) == 2 and "example.com" not in str(said) and "plan" not in str(said)
