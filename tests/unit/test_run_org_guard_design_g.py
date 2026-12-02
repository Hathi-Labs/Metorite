"""Task 4348 slice 2b-1, acceptance row 2: design G (decided, task 4348, answer 70025e60).

One live run per thread id across the deployment. While a run of org A
lives, a start of org B on the same thread raises ``SupersedeRefused``. It
never cancels the run of org A. That holds even when
``run_liveness.run_control_verdict`` reads ``idle``, the state after slice
2b-2 moves the run keys under the org. After the run of org A ends, org B
can start. The same org still supersedes its own run.

The fence of ``stream_relay._refuse_start_over_another_org``. This file and
that function are ONE commit ("DESIGN G ONLY"), so one revert drops both.
Owning spec: ``project-docs/specs/saas_multitenancy.md`` MT-1e, slice 2b.

Hermetic: no SQL changes, so no database (R8 does not apply).
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

stream_relay = pytest.importorskip("orchestrator.stream_relay")
run_liveness = pytest.importorskip("orchestrator.run_liveness")

# A fixture, resolved by name (F401 and F811 otherwise).
from tests.unit.test_chat_deploy_recovery import fake_redis  # noqa: E402, F401

_ORG_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaa000g"
_ORG_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbb000g"
_TID = "t-design-g"
_SIBLING = "sibling-host:4242:feedbeef"
#: One member of BOTH orgs. The actor guard of §5.2 then passes, as it does
#: after the cutover, when org B reads no ``cc:runactor`` of org A. So only
#: design G refuses.
_BOTH = "pat@both.test"


@pytest.fixture
def relay(fake_redis, monkeypatch):  # noqa: F811
    """The verdict reads ``idle``: the state after the cutover."""

    async def _idle(_tid: str, _org: Any) -> str:
        return run_liveness.RUN_IDLE

    monkeypatch.setattr(run_liveness, "ensure_heartbeat", lambda: None)
    monkeypatch.setattr(run_liveness, "run_control_verdict", _idle)
    return fake_redis


def _gen(gate: asyncio.Event, seen: list[str], name: str):
    async def _lines():
        seen.append(name)
        yield 'data: {"type": "RUN_STARTED"}\n\n'
        await gate.wait()

    return _lines()


async def _start(org: str, gate: asyncio.Event, seen: list[str], name: str, actor: str):
    return await stream_relay.start_detached(
        _TID, _gen(gate, seen, name), tee=True, actor=actor, source="chat",
        organization_id=org, record={"runId": f"run-{name}"},
    )


def test_a_start_of_another_org_refuses_while_the_local_run_lives(relay):
    """Same process. Org B's start raises before any state changes: the
    run of org A goes on, its stream is not reset, and B's generator never
    runs. After A ends, B starts. Red when ``start_detached`` does not call
    the design G check (B then cancels A's task and resets its stream)."""
    seen: list[str] = []

    async def _go():
        gate_a = asyncio.Event()
        task_a = await _start(_ORG_A, gate_a, seen, "a", _BOTH)
        await asyncio.sleep(0.05)
        before = list(relay.store.get(stream_relay._stream_key(_TID)) or [])
        with pytest.raises(stream_relay.SupersedeRefused):
            await _start(_ORG_B, asyncio.Event(), seen, "b", _BOTH)
        await asyncio.sleep(0)
        out = {
            "a_alive": not task_a.done(),
            "stream_kept": relay.store.get(stream_relay._stream_key(_TID)) == before,
            "org": stream_relay._DETACHED_ORGS.get(_TID),
        }
        gate_a.set()
        await asyncio.wait_for(task_a, timeout=5)
        await asyncio.sleep(0)
        gate_b = asyncio.Event()
        task_b = await _start(_ORG_B, gate_b, seen, "b2", _BOTH)
        await asyncio.sleep(0.05)
        out["b_after_a"] = (not task_b.done(), stream_relay._DETACHED_ORGS.get(_TID))
        gate_b.set()
        await asyncio.wait_for(task_b, timeout=5)
        return out

    out = asyncio.run(_go())
    assert out["a_alive"] is True, "org B's start cancelled the run of org A"
    assert out["stream_kept"] is True, "org B's start reset the stream of org A"
    assert out["org"] == _ORG_A
    assert out["b_after_a"] == (True, _ORG_B), "org B cannot start after A ended"
    assert seen == ["a", "b2"], "org B's refused generator ran"


def test_a_start_of_another_org_refuses_while_a_sibling_process_holds_the_run(relay):
    """Another process holds the run: the holder ``cc:runowner`` names it,
    and its record names org A. No local task exists here. Org B refuses,
    and a record with no org refuses too unless the caller's index lists
    the thread. Red when the check reads only the local task."""

    async def _hold(org: str | None) -> None:
        await relay.set(stream_relay._active_key(_TID), "1")
        await relay.set(run_liveness.run_owner_key(_TID), _SIBLING)
        await relay.set(run_liveness.instance_key(_SIBLING), "1")
        await relay.hset(
            run_liveness.instance_runs_key(_SIBLING), _TID,
            json.dumps({"org": org, "runId": "r-sib"}),
        )

    async def _go(org: str | None, caller: str) -> bool:
        relay.store.clear()
        await _hold(org)
        try:
            await stream_relay.start_detached(
                _TID, _gen(asyncio.Event(), [], "x"), actor="carol@b.test",
                organization_id=caller,
            )
        except stream_relay.SupersedeRefused:
            return False
        task = stream_relay._DETACHED_TASKS.get(_TID)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return True

    assert asyncio.run(_go(_ORG_A, _ORG_B)) is False
    assert asyncio.run(_go(None, _ORG_B)) is False
    assert asyncio.run(_go(_ORG_A, _ORG_A)) is True, "the same org supersedes"


def test_the_same_org_still_supersedes_its_own_run(relay):
    """Row 4 under design G: a second start of org A cancels the first."""
    seen: list[str] = []

    async def _go():
        first = await _start(_ORG_A, asyncio.Event(), seen, "a1", "alice@a.test")
        await asyncio.sleep(0.05)
        gate = asyncio.Event()
        second = await _start(_ORG_A, gate, seen, "a2", "alice@a.test")
        await asyncio.sleep(0.05)
        out = (first.done(), second.done())
        gate.set()
        await asyncio.wait_for(second, timeout=5)
        return out

    assert asyncio.run(_go()) == (True, False)


def test_a_redis_fault_on_the_holder_read_still_runs_the_local_check(relay, monkeypatch):
    """The holder read fails open on a Redis fault. The local read does
    not: a local run of org A still refuses org B."""

    async def _go():
        gate = asyncio.Event()
        task_a = await _start(_ORG_A, gate, [], "a", _BOTH)
        await asyncio.sleep(0.05)

        async def _boom(*_a: Any, **_k: Any):
            raise ConnectionError("redis down")

        monkeypatch.setattr(run_liveness, "_dead_run_snapshot", _boom)
        with pytest.raises(stream_relay.SupersedeRefused):
            await _start(_ORG_B, asyncio.Event(), [], "b", _BOTH)
        alive = not task_a.done()
        gate.set()
        await asyncio.wait_for(task_a, timeout=5)
        return alive

    assert asyncio.run(_go()) is True
