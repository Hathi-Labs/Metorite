"""Task 570 slice 1 on a PRIVATE real Redis: the moved keys on the wire.

The hermetic suites (``test_room_stream_tenant.py``,
``test_session_memory_cache.py``) fake the server. A fake agrees with any
command it gets. This suite sends the real commands of the three moved key
families to a real server: the room stream (``XADD`` with an approximate
``MAXLEN``, ``XREAD``, ``XREAD BLOCK``), the presence hash, and the session
memory cache (``SETEX``, and the ``SCAN`` of ``invalidate_session_memory``
with glob characters in the thread id).

Mutations that this suite catches: drop the glob escape in
``ScanPattern.value``, and the real ``SCAN`` in ``test_invalidate_*`` finds a
block of another thread. Key ``room_key`` on a fixed part in place of the
thread, and ``test_two_orgs_*`` fails.

``TENANT_KEYS_REDIS_URL`` names a PRIVATE Redis, because the suite runs
FLUSHDB. Never point it at a shared server. With it unset, the suite skips,
and a skip is not a pass. Run, with no network for the server::

    mkdir -p /tmp/tk-sock && chmod 777 /tmp/tk-sock
    docker run -d --rm --network none --name tk-redis -v /tmp/tk-sock:/sock \\
        redis:7-alpine redis-server --port 0 --unixsocket /sock/redis.sock \\
        --unixsocketperm 777
    TENANT_KEYS_REDIS_URL=unix:///tmp/tk-sock/redis.sock \\
        uv run pytest tests/unit/test_tenant_keys_real_redis.py -v -rs
    docker rm -f tk-redis
"""
from __future__ import annotations

import asyncio
import contextvars
import os
from typing import Any

import pytest
from acb_common.tenant_redis import TenantRedis, match, organization_bound, organization_scope
from gateway import room_stream

URL_ENV = "TENANT_KEYS_REDIS_URL"
URL = os.environ.get(URL_ENV, "").strip()

pytestmark = pytest.mark.skipif(
    not URL, reason=f"{URL_ENV} unset: this suite needs a PRIVATE real Redis. "
    "A skip is not a pass.")

ORG_A = "aaaaaaaa-1111-4111-8111-111111111111"
ORG_B = "bbbbbbbb-2222-4222-8222-222222222222"
THREAD = "thread-real-570"

#: The longest that one live event may take to arrive.
ARRIVE_WITHIN_S = 5.0


@pytest.fixture
async def real(monkeypatch) -> Any:
    """Two real clients: one for short commands, one for the blocking tail."""
    import redis.asyncio as aioredis

    short = aioredis.from_url(URL, decode_responses=True)
    blocking = aioredis.from_url(URL, decode_responses=True)
    await short.flushdb()
    pools: list[dict[str, Any]] = []

    def _get_tenant_redis(**kwargs: Any) -> TenantRedis:
        pools.append(kwargs)
        return TenantRedis(blocking if kwargs.get("blocking") else short)

    monkeypatch.setattr(room_stream, "get_tenant_redis", _get_tenant_redis)
    try:
        yield short, pools
    finally:
        await short.flushdb()
        await short.aclose()
        await blocking.aclose()


async def test_two_orgs_with_the_same_thread_do_not_share_the_room(real) -> None:
    short, _pools = real
    eid = await room_stream.publish_room_event(
        THREAD, {"type": "PARTICIPANT_JOINED", "subject": "a@x.test"}, organization_id=ORG_A,
    )
    assert eid
    assert await short.exists(f"cc:{ORG_A}:room:{THREAD}") == 1
    assert await short.exists(f"cc:room:{THREAD}") == 0
    ttl = await short.ttl(f"cc:{ORG_A}:room:{THREAD}")
    assert 0 < ttl <= room_stream.ROOM_STREAM_TTL_SECONDS

    mine = await room_stream.replay_room_events(THREAD, organization_id=ORG_A)
    assert [e["type"] for e in mine] == ["PARTICIPANT_JOINED"]
    assert await room_stream.replay_room_events(THREAD, organization_id=ORG_B) == []


async def test_a_stream_of_the_old_shape_is_not_read(real) -> None:
    """The release reads no ``cc:room:<thread>`` stream (MT-1e: no dual read)."""
    short, _pools = real
    await short.xadd(f"cc:room:{THREAD}", {"event": '{"type": "OLD"}'})
    assert await room_stream.replay_room_events(THREAD, organization_id=ORG_A) == []


async def test_the_live_tail_blocks_on_the_server_and_stays_in_its_org(real) -> None:
    """A real ``XREAD BLOCK``: an event of org B on the same thread never
    reaches a tail of org A, and the event of org A does."""
    _short, pools = real

    async def _consume() -> tuple[list[str], list[bool]]:
        types: list[str] = []
        bound: list[bool] = []
        async for evt in room_stream.subscribe_room_events(
            THREAD, since_id="$", block_ms=2_000, organization_id=ORG_A,
        ):
            bound.append(organization_bound())
            if evt["type"] == "ROOM_PING":
                continue
            types.append(evt["type"])
            break
        return types, bound

    task = asyncio.get_running_loop().create_task(_consume(), context=contextvars.Context())
    await asyncio.sleep(0.3)
    await room_stream.publish_room_event(THREAD, {"type": "OTHER_ORG"}, organization_id=ORG_B)
    await room_stream.publish_room_event(THREAD, {"type": "MINE"}, organization_id=ORG_A)
    types, bound = await asyncio.wait_for(task, timeout=ARRIVE_WITHIN_S)
    assert types == ["MINE"]
    assert not any(bound)
    assert {"blocking": True} in pools


async def test_presence_is_kept_per_org(real) -> None:
    short, _pools = real
    await room_stream.touch_presence(THREAD, "a@x.test", organization_id=ORG_A)
    assert await short.hexists(f"cc:{ORG_A}:presence:{THREAD}", "a@x.test")
    here = await room_stream.read_presence(THREAD, organization_id=ORG_A)
    assert [p["email"] for p in here] == ["a@x.test"]
    assert await room_stream.read_presence(THREAD, organization_id=ORG_B) == []

    await room_stream.clear_presence(THREAD, "a@x.test", organization_id=ORG_A)
    assert await room_stream.read_presence(THREAD, organization_id=ORG_A) == []


async def test_the_session_block_is_cached_under_the_org(real) -> None:
    from acb_memory.session_cache import get_session_memory

    short, _pools = real
    calls = 0

    async def _build() -> str:
        nonlocal calls
        calls += 1
        return "BLOCK"

    for _ in range(2):
        got = await get_session_memory(
            redis=TenantRedis(short), organization_id=ORG_A,
            thread_id=THREAD, build=_build, clearance="fp1",
        )
        assert got == "BLOCK"
    assert calls == 1
    assert await short.get(f"cc:{ORG_A}:session-mem:{THREAD}:fp1") == "BLOCK"
    assert 0 < await short.ttl(f"cc:{ORG_A}:session-mem:{THREAD}:fp1") <= 600


async def test_invalidate_with_glob_characters_drops_only_its_own_thread(real) -> None:
    """The real ``SCAN`` sees the escaped pattern. A thread id with ``*`` and
    ``[`` drops its own variants, and never a block of another thread or
    another org."""
    from acb_memory.session_cache import invalidate_session_memory

    short, _pools = real
    tid = "t*[1]"
    mine = [f"cc:{ORG_A}:session-mem:{tid}", f"cc:{ORG_A}:session-mem:{tid}:fp1",
            f"cc:{ORG_A}:session-mem:{tid}:fp2"]
    # ``tZZ1:fp1`` matches the pattern ``t*[1]:*`` when nothing escapes it.
    others = [f"cc:{ORG_A}:session-mem:tZZ1:fp1", f"cc:{ORG_A}:session-mem:t9:fp1",
              f"cc:{ORG_B}:session-mem:{tid}:fp1"]
    for k in [*mine, *others]:
        await short.setex(k, 600, "v")

    wrapper = TenantRedis(short)
    with organization_scope(ORG_A):
        found = sorted([n async for n in wrapper.scan_iter(match("session-mem", tid))])
    assert found == sorted(mine[1:])

    await invalidate_session_memory(redis=TenantRedis(short), organization_id=ORG_A, thread_id=tid)

    assert [k for k in mine if await short.exists(k)] == []
    assert [k for k in others if await short.exists(k)] == others
