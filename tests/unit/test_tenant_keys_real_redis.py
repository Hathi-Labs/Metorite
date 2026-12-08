"""Task 570 slice 1 and task 4348 slice 2a on a PRIVATE real Redis: the moved keys.

The hermetic suites (``test_room_stream_tenant.py``,
``test_session_memory_cache.py``) fake the server. A fake agrees with any
command it gets. This suite sends the real commands of the three moved key
families to a real server: the room stream (``XADD`` with an approximate
``MAXLEN``, ``XREAD``, ``XREAD BLOCK``), the presence hash, and the session
memory cache (``SETEX``, and the ``SCAN`` of ``invalidate_session_memory``
with glob characters in the thread id). Slice 2a adds the steer store and
the Stop mark of ``orchestrator.steer`` (task 4348).

ADVISORY (R7): no CI lane sets ``TENANT_KEYS_REDIS_URL`` yet, so this suite
fences nothing in CI. Run it by hand, as below, for a change to a moved key.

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


# ---------------------------------------------------------------------------
# Task 4348 slice 2a: the steer store and the Stop mark on a real server.
# ---------------------------------------------------------------------------
#
# ADVISORY (R7): no CI lane sets TENANT_KEYS_REDIS_URL yet, so these cases
# fence nothing in CI. They prove the real commands of ``orchestrator.steer``
# on the wire: RPUSH, LTRIM and EXPIRE, the RENAME of the take, LRANGE, LREM,
# and SET with EX. The hermetic fence is ``test_steer_tenant.py``.


@pytest.fixture
async def real_steer(monkeypatch) -> Any:
    """One real client behind the wrapper of ``orchestrator.steer``."""
    import redis.asyncio as aioredis
    from orchestrator import steer

    short = aioredis.from_url(URL, decode_responses=True)
    await short.flushdb()
    monkeypatch.setattr(steer, "get_tenant_redis", lambda **_k: TenantRedis(short))
    try:
        yield short, steer
    finally:
        await short.flushdb()
        await short.aclose()


async def test_org_a_takes_no_steer_that_org_b_stored_on_the_same_thread(real_steer) -> None:
    short, steer = real_steer
    sig = steer.make_signal(thread_id=THREAD, author="b@x.test", text="B's words")
    assert await steer.persist_signal(THREAD, sig, organization_id=ORG_B) is True
    assert await short.llen(f"cc:{ORG_B}:steer:{THREAD}") == 1
    assert await short.exists(f"cc:steer:{THREAD}") == 0
    assert 0 < await short.ttl(f"cc:{ORG_B}:steer:{THREAD}") <= steer.STEER_TTL_SECONDS

    assert await steer.has_pending_steers(THREAD, organization_id=ORG_A) is False
    assert await steer.take_pending_steers(THREAD, organization_id=ORG_A) == []
    taken = await steer.take_pending_steers(THREAD, organization_id=ORG_B)
    assert [s["text"] for s in taken] == ["B's words"]
    # The real RENAME went to a key of the same org, and the read deleted it.
    assert [k async for k in short.scan_iter(match="*")] == []


async def test_org_b_stop_leaves_org_a_not_stopped(real_steer) -> None:
    short, steer = real_steer
    await steer.mark_stopped(THREAD, organization_id=ORG_B)
    assert await steer.was_stopped(THREAD, organization_id=ORG_A) is False
    assert await steer.was_stopped(THREAD, organization_id=ORG_B) is True
    assert 0 < await short.ttl(f"cc:{ORG_B}:steer-stopped:{THREAD}") <= steer.STEER_TTL_SECONDS
    await steer.clear_stopped(THREAD, organization_id=ORG_A)
    assert await steer.was_stopped(THREAD, organization_id=ORG_B) is True


async def test_org_b_cannot_discard_org_a_steer(real_steer) -> None:
    short, steer = real_steer
    sig = steer.make_signal(thread_id=THREAD, author="a@x.test", text="A's words")
    await steer.persist_signal(THREAD, sig, organization_id=ORG_A)
    await steer.discard_signal(THREAD, sig["id"], organization_id=ORG_B)
    assert await short.llen(f"cc:{ORG_A}:steer:{THREAD}") == 1
    await steer.discard_signal(THREAD, sig["id"], organization_id=ORG_A)
    assert await short.llen(f"cc:{ORG_A}:steer:{THREAD}") == 0


async def test_a_steer_list_of_the_old_shape_is_not_read(real_steer) -> None:
    """The release reads no ``cc:steer:<thread>`` list (MT-1e: no dual read)."""
    short, steer = real_steer
    old = steer.make_signal(thread_id=THREAD, author="a@x.test", text="old")
    import json as _json

    await short.rpush(f"cc:steer:{THREAD}", _json.dumps(old))
    await short.set(f"cc:steer-stopped:{THREAD}", "1")
    assert await steer.take_pending_steers(THREAD, organization_id=ORG_A) == []
    assert await steer.was_stopped(THREAD, organization_id=ORG_A) is False


async def test_the_list_keeps_only_the_newest_steers(real_steer) -> None:
    """The real LTRIM keeps the last MAX_PENDING_STEERS items."""
    short, steer = real_steer
    for i in range(steer.MAX_PENDING_STEERS + 3):
        sig = steer.make_signal(thread_id=THREAD, author="a@x.test", text=f"n{i}")
        await steer.persist_signal(THREAD, sig, organization_id=ORG_A)
    taken = await steer.take_pending_steers(THREAD, organization_id=ORG_A)
    assert len(taken) == steer.MAX_PENDING_STEERS
    assert taken[0]["text"] == "n3" and taken[-1]["text"] == f"n{steer.MAX_PENDING_STEERS + 2}"


# ---------------------------------------------------------------------------
# Task 4348 slice 2b-1 (task 4922): the control bus and the holder, on the wire
# ---------------------------------------------------------------------------
#
# ADVISORY (R7), as above. Two processes share one pub/sub channel per thread.
# This process holds a real run of org A, with its real listener. The other
# "process" is the wire itself: ``publish_control`` with no local handler, as
# a sibling worker sends it, and ``wait_control_ack`` for the owner's answer.
# The verdict of task 4831 reads ``idle``, the state after slice 2b-2. The
# hermetic fence is ``test_run_org_guard.py``.

RELAY_THREAD = "thread-real-4922"


@pytest.fixture
async def real_relay(monkeypatch) -> Any:
    """The relay's raw pool on the private Redis, and empty process maps."""
    import redis.asyncio as aioredis
    from orchestrator import run_liveness, steer, stream_relay

    short = aioredis.from_url(URL, decode_responses=True)
    await short.flushdb()

    async def _client() -> Any:
        return short

    async def _idle(_tid: str, _org: Any) -> str:
        return run_liveness.RUN_IDLE

    monkeypatch.setattr(stream_relay, "_get_client", _client)
    monkeypatch.setattr(steer, "get_tenant_redis", lambda **_k: TenantRedis(short))
    for name in ("_DETACHED_TASKS", "_DETACHED_ORGS", "_RUN_TOKENS",
                 "_LOCAL_CONTROL_HANDLERS", "_CONTROL_LISTENERS"):
        monkeypatch.setattr(stream_relay, name, {})
    monkeypatch.setattr(run_liveness, "ensure_heartbeat", lambda: None)
    monkeypatch.setattr(run_liveness, "run_control_verdict", _idle)
    steer._PENDING_GUIDANCE.clear()
    try:
        yield short, stream_relay, steer
    finally:
        for task in list(stream_relay._CONTROL_LISTENERS.values()):
            task.cancel()
        steer._PENDING_GUIDANCE.clear()
        await short.flushdb()
        await short.aclose()


async def _subscribed(short: Any, channel: str) -> None:
    for _ in range(100):
        counts = dict(await short.pubsub_numsub(channel))
        if counts.get(channel):
            return
        await asyncio.sleep(0.02)
    raise AssertionError(f"no listener on {channel}")


async def test_relay_a_command_of_another_org_on_the_wire_never_reaches_the_run(real_relay) -> None:
    """Org B's cancel and steer reach the owner's real listener and get no
    ack. The run of org A goes on, and its buffer stays empty. Org A's own
    cancel on the same wire stops it. Red when the listener drops the org."""
    short, relay, steer = real_relay
    gate = asyncio.Event()

    async def _gen():
        yield 'data: {"type": "RUN_STARTED", "runId": "r-4922"}\n\n'
        await gate.wait()

    task = await relay.start_detached(
        RELAY_THREAD, _gen(), tee=True, actor="a@x.test", source="chat",
        organization_id=ORG_A, record={"runId": "r-4922"},
    )
    channel = relay._control_channel(RELAY_THREAD)
    await _subscribed(short, channel)

    heard = await relay.publish_control(
        RELAY_THREAD, {"cmd": "cancel", "ack_id": "ack-b"}, organization_id=ORG_B)
    assert heard == 1, "the owner's listener did not hear the command"
    assert await relay.wait_control_ack("ack-b", timeout=1.0) is False
    await relay.publish_control(
        RELAY_THREAD, {"cmd": "steer", "text": "B's words", "author": "b@x.test",
                       "ack_id": "ack-s"}, organization_id=ORG_B)
    assert await relay.wait_control_ack("ack-s", timeout=1.0) is False
    assert not task.done(), "a cancel of org B stopped the run of org A"
    assert steer.has_guidance(RELAY_THREAD) is False, "a steer of org B reached org A"
    assert await relay.cancel_run(RELAY_THREAD, organization_id=ORG_B) is False
    assert not task.done()

    await relay.publish_control(
        RELAY_THREAD, {"cmd": "cancel", "ack_id": "ack-a"}, organization_id=ORG_A)
    assert await relay.wait_control_ack("ack-a", timeout=2.0) is True
    for _ in range(250):
        if task.done():
            break
        await asyncio.sleep(0.02)
    assert task.done(), "org A's own cancel on the wire did not stop its run"


async def test_relay_the_holder_lives_as_long_as_the_active_flag(real_relay, monkeypatch) -> None:
    """The real EXPIRE of ``_keep_run_alive`` pushes the holder out with the
    flag, and makes no holder after the run ends. Since slice 2b-2a the
    holder EXPIRE goes out at most once a minute, so the test moves the
    throttle clock (``_holder_clock``)."""
    short, relay, _steer = real_relay
    from orchestrator import run_liveness

    clock = {"now": 1000.0}
    monkeypatch.setattr(relay, "_holder_clock", lambda: clock["now"])
    owner = run_liveness.run_owner_key(RELAY_THREAD)
    await relay.mark_active(RELAY_THREAD, reset=True, actor="a@x.test", organization_id=ORG_A)
    await short.expire(owner, 5)
    # Inside the minute after the claim, an event sends no holder EXPIRE.
    await relay.push_event(RELAY_THREAD, {"type": "TEXT_MESSAGE_CONTENT"}, organization_id=ORG_A)
    assert await short.ttl(owner) <= 5
    clock["now"] += relay.HOLDER_PUSH_EVERY_SECONDS + 1
    await relay.push_event(RELAY_THREAD, {"type": "TEXT_MESSAGE_CONTENT"}, organization_id=ORG_A)
    assert await short.ttl(owner) > relay.STREAM_TTL_SECONDS - 10
    await short.expire(owner, 5)
    clock["now"] += relay.HOLDER_PUSH_EVERY_SECONDS + 1
    await relay.touch_active(RELAY_THREAD, organization_id=ORG_A)
    assert await short.ttl(owner) > relay.STREAM_TTL_SECONDS - 10
    await relay.mark_inactive(RELAY_THREAD, organization_id=ORG_A)
    await relay.push_event(RELAY_THREAD, {"type": "RUN_FINISHED"}, organization_id=ORG_A)
    assert await short.exists(owner) == 0
    assert await short.exists(relay._active_key(RELAY_THREAD)) == 0
