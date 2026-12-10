"""Task 4348 slice 2b-1, acceptance row 2: design G (decided, task 4348, answer 70025e60).

One live run per thread id across the deployment. While a run of org A
lives, a start of org B on the same thread raises ``SupersedeRefused``. It
never cancels the run of org A. That holds even when
``run_liveness.run_control_verdict`` reads ``idle`` (the ``relay`` fixture
forces it). Slice 2b-2b (task 4923) moved the run keys under the org, so org
B reads ``idle`` on A's run keys. The tests with the ``unforced`` fixture
hold design G with the REAL verdicts (row B3). After the run of org A ends, org B
can start. The same org still supersedes its own run.

The fence of ``stream_relay._refuse_start_over_another_org``. This file and
that function are ONE commit ("DESIGN G ONLY"), so one revert drops both.
Owning spec: ``project-docs/specs/saas_multitenancy.md`` MT-1e, slice 2b.

Hermetic: no SQL changes, so no database (R8 does not apply).
"""
from __future__ import annotations

import asyncio
import contextlib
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


def _k(namespace: str, org: str, tid: str = _TID) -> str:
    """The wire key of a run key of *org* since slice 2b-2b (task 4923)."""
    return f"cc:{org}:{namespace}:{tid}"


@pytest.fixture
def relay(fake_redis, monkeypatch):  # noqa: F811
    """The verdict reads ``idle``: the state after the cutover."""

    async def _idle(_tid: str, _org: Any) -> str:
        return run_liveness.RUN_IDLE

    monkeypatch.setattr(run_liveness, "ensure_heartbeat", lambda: None)
    monkeypatch.setattr(run_liveness, "run_control_verdict", _idle)
    monkeypatch.setattr(stream_relay, "_STARTING_ORGS", {})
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
        before = list(relay.store.get(_k("stream", _ORG_A)) or [])
        with pytest.raises(stream_relay.SupersedeRefused):
            await _start(_ORG_B, asyncio.Event(), seen, "b", _BOTH)
        await asyncio.sleep(0)
        out = {
            "a_alive": not task_a.done(),
            "stream_kept": relay.store.get(_k("stream", _ORG_A)) == before,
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
    and a record with no org refuses every org (slice 2b-2b dropped the
    live-run index fallback). Red when the check reads only the local
    task."""

    async def _hold(org: str | None) -> None:
        await relay.set(_k("active", org or _ORG_A), "1")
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


def test_a_redis_fault_on_the_holder_read_refuses_the_start(relay, monkeypatch):
    """Slice 2b-2a, acceptance row 3 (2b-1 pointer 5). The holder read is
    the one guard across processes after the cutover, so it fails CLOSED,
    as ``run_control_verdict`` does with ``unknown``. A fault refuses the
    start with ``RunHolderFault`` (a ``SupersedeRefused``): it writes no
    key, sets no task, and never runs the generator. A local run of org A
    lives on. Red when the read fails open."""
    seen: list[str] = []

    async def _boom(*_a: Any, **_k: Any):
        raise ConnectionError("redis down")

    async def _go():
        gate = asyncio.Event()
        task_a = await _start(_ORG_A, gate, [], "a", _BOTH)
        await asyncio.sleep(0.05)
        before = dict(relay.store)
        with monkeypatch.context() as m:
            m.setattr(run_liveness, "_dead_run_snapshot", _boom)
            for org in (_ORG_B, _ORG_A):
                with pytest.raises(stream_relay.RunHolderFault) as caught:
                    await _start(org, asyncio.Event(), seen, org[:4], _BOTH)
                assert isinstance(caught.value, stream_relay.SupersedeRefused)
        out = (
            dict(relay.store) == before,
            stream_relay._DETACHED_TASKS.get(_TID) is task_a,
            stream_relay._DETACHED_ORGS.get(_TID),
            dict(stream_relay._STARTING_ORGS),
            not task_a.done(),
        )
        gate.set()
        await asyncio.wait_for(task_a, timeout=5)
        return out

    same_store, same_task, org, reserved, alive = asyncio.run(_go())
    assert seen == [], "a refused start ran its generator"
    assert same_store, "a refused start wrote a key"
    assert same_task and org == _ORG_A, "a refused start set a task"
    assert reserved == {}, "a refused start kept a reservation"
    assert alive, "a refused start touched the run of org A"


def test_a_failed_holder_write_fails_the_start(relay, monkeypatch):
    """Slice 2b-2a, acceptance row 5 (the 2b-2 audit §3c item 3). A run
    with no holder is invisible to the design G check of another process.
    So a failed holder SET in ``run_liveness.claim_run`` refuses the start
    with ``RunHolderFault``. The generator never runs, no task is set, and
    the flags that ``mark_active`` wrote go again. Red when ``claim_run``
    swallows the fault."""
    seen: list[str] = []
    holder = run_liveness.run_owner_key(_TID)
    real_set = relay.set

    async def _set(key, *a: Any, **k: Any):
        if key == holder:
            raise ConnectionError("redis down")
        return await real_set(key, *a, **k)

    monkeypatch.setattr(relay, "set", _set)

    async def _go():
        with pytest.raises(stream_relay.RunHolderFault) as caught:
            await _start(_ORG_A, asyncio.Event(), seen, "a", _BOTH)
        assert isinstance(caught.value, stream_relay.SupersedeRefused)
        await asyncio.sleep(0.05)

    asyncio.run(_go())
    assert seen == [], "the generator ran with no holder"
    assert _TID not in stream_relay._DETACHED_TASKS
    assert _TID not in stream_relay._DETACHED_ORGS
    assert stream_relay._STARTING_ORGS == {}
    assert _TID not in run_liveness._LOCAL_RUNS
    assert holder not in relay.store
    assert _k("active", _ORG_A) not in relay.store, "the thread reads busy"


def test_a_failed_holder_write_on_the_executor_re_claim_keeps_the_run_live(relay, monkeypatch):
    """Review F1 of slice 2b-2a. The executor marks the SAME run again with
    ``keep_run_facts=True``, inside ``contextlib.suppress(Exception)``. A
    failed holder SET there must not drop the thread from ``_LOCAL_RUNS``.
    Otherwise ``run_liveness()`` answers ``dead`` while the run lives, and
    the next request folds the live run (``recover_dead_run``). Main kept
    the run live. Red when ``claim_run`` discards the thread on a fault."""
    holder = run_liveness.run_owner_key(_TID)
    active = _k("active", _ORG_A)

    async def _go():
        await stream_relay.mark_active(
            _TID, reset=True, actor=_BOTH, organization_id=_ORG_A,
        )
        before = (relay.store.get(holder), relay.store.get(active))
        real_set = relay.set

        async def _set(key, *a: Any, **k: Any):
            if key == holder:
                raise ConnectionError("redis blip")
            return await real_set(key, *a, **k)

        monkeypatch.setattr(relay, "set", _set)
        with contextlib.suppress(Exception):  # as the executor does
            await stream_relay.mark_active(
                _TID, keep_run_facts=True, organization_id=_ORG_A,
            )
        monkeypatch.setattr(relay, "set", real_set)
        after = (relay.store.get(holder), relay.store.get(active))
        live = await run_liveness.run_liveness(_TID, organization_id=_ORG_A)
        return before, after, live, _TID in run_liveness._LOCAL_RUNS

    try:
        before, after, live, local = asyncio.run(_go())
    finally:
        run_liveness._LOCAL_RUNS.discard(_TID)
    assert before[0] == run_liveness.INSTANCE_ID and before[1] == "1"
    assert after == before, "the failed re-claim touched the holder or the flag"
    assert local, "the failed re-claim dropped the thread from _LOCAL_RUNS"
    assert live == "live", "the live run reads dead after a holder blip"


def test_a_failed_holder_write_strands_no_local_run_when_redis_is_down(relay, monkeypatch):
    """Review P2-1 of slice 2b-2a. ``claim_run`` keeps the thread in
    ``_LOCAL_RUNS`` on a fault, so the cleanup of ``start_detached`` removes
    it. Redis is down, so each DELETE of ``mark_inactive`` raises before it
    reaches ``release_run``. The cleanup still removes the thread, the run
    token and the reservation. Red when the cleanup relies on
    ``mark_inactive`` alone."""
    holder = run_liveness.run_owner_key(_TID)
    real_set = relay.set
    real_delete = relay.delete
    down: list[bool] = []

    async def _set(key, *a: Any, **k: Any):
        if key == holder:
            down.append(True)  # Redis goes down at the holder SET
            raise ConnectionError("redis down")
        return await real_set(key, *a, **k)

    async def _delete(*a: Any, **k: Any):
        if down:
            raise ConnectionError("redis down")
        return await real_delete(*a, **k)

    monkeypatch.setattr(relay, "set", _set)
    monkeypatch.setattr(relay, "delete", _delete)

    async def _go():
        with pytest.raises(stream_relay.RunHolderFault):
            await _start(_ORG_A, asyncio.Event(), [], "a", _BOTH)

    asyncio.run(_go())
    assert _TID not in run_liveness._LOCAL_RUNS, "the refused start stranded a local run"
    assert _TID not in stream_relay._RUN_TOKENS
    assert _TID not in stream_relay._DETACHED_TASKS
    assert stream_relay._STARTING_ORGS == {}


def test_a_holder_write_that_applies_then_fails_keeps_a_run_with_no_start_live(relay, monkeypatch):
    """Review P2-1 of slice 2b-2a. A run through ``run_agent_stream`` with no
    ``start_detached`` (the Studio skill test) has ONE claim: the executor's
    ``mark_active(keep_run_facts=True)``, under ``suppress``. The holder SET
    applies in Redis, and then the client gets an error. The thread must stay
    in ``_LOCAL_RUNS``, and the heartbeat must start, as on main. Else
    ``run_liveness()`` answers ``dead``, and the next message folds the live
    run. Red when ``claim_run`` discards the thread on a fault."""
    holder = run_liveness.run_owner_key(_TID)
    beats: list[str] = []
    monkeypatch.setattr(run_liveness, "ensure_heartbeat", lambda: beats.append("beat"))
    monkeypatch.setattr(run_liveness, "_LOCAL_RUNS", set())
    real_set = relay.set

    async def _applied_then_failed(key, *a: Any, **k: Any):
        out = await real_set(key, *a, **k)
        if key == holder:
            raise TimeoutError("the reply was lost after the write")
        return out

    monkeypatch.setattr(relay, "set", _applied_then_failed)

    async def _go():
        with contextlib.suppress(Exception):  # as the executor does
            await stream_relay.mark_active(
                _TID, keep_run_facts=True, organization_id=_ORG_A,
            )
        monkeypatch.setattr(relay, "set", real_set)
        return await run_liveness.run_liveness(_TID, organization_id=_ORG_A)

    live = asyncio.run(_go())
    assert relay.store.get(holder) == run_liveness.INSTANCE_ID
    assert _TID in run_liveness._LOCAL_RUNS, "the fault dropped the thread"
    assert live == "live", "a live run with no start reads dead after a lost reply"
    assert beats, "the failure path skipped ensure_heartbeat"


def test_the_drain_tee_and_its_end_name_the_run_org(relay, monkeypatch):
    """Review F4 of slice 2b-2a. The drain of ``start_detached`` tees each
    line of the run under the run's org, and its ``finally`` marks the run
    inactive under that org. The terminal event gives the run's unread
    steers back under the org it gets (``cc:<org>:steer``), so a wrong org
    there moves another org's notes. Red when the tee or the end passes
    another org."""
    teed: list[Any] = []
    ended: list[Any] = []
    real_inactive = stream_relay.mark_inactive

    async def _tee(_tid: str, _line: str, *, organization_id: Any) -> None:
        teed.append(organization_id)

    async def _inactive(tid: str, *, organization_id: Any) -> None:
        ended.append(organization_id)
        await real_inactive(tid, organization_id=organization_id)

    monkeypatch.setattr(stream_relay, "push_sse_event", _tee)
    monkeypatch.setattr(stream_relay, "mark_inactive", _inactive)

    async def _go():
        gate = asyncio.Event()
        gate.set()
        task = await _start(_ORG_A, gate, [], "a", _BOTH)
        await asyncio.wait_for(task, timeout=5)

    asyncio.run(_go())
    assert teed and set(teed) == {_ORG_A}, teed
    assert ended and set(ended) == {_ORG_A}, ended


@pytest.mark.parametrize("first", [_ORG_A, _ORG_B])
def test_two_starts_of_two_orgs_at_once_in_one_process_never_both_run(relay, first):
    """The verifier's probe (review of 74cb94243b, F1). Two starts of two
    orgs on one thread, at the same moment, in ONE process, with each Redis
    call yielding to the loop. Exactly one raises ``SupersedeRefused``, only
    one generator runs, the org map names the winner, and no reservation is
    left. Both orders. Red when the check does not reserve the thread with
    no await between its read and its write."""
    relay.yield_io = True
    second = _ORG_B if first == _ORG_A else _ORG_A
    seen: list[str] = []

    async def _go():
        gates = {first: asyncio.Event(), second: asyncio.Event()}
        results = await asyncio.gather(
            _start(first, gates[first], seen, first[:4], _BOTH),
            _start(second, gates[second], seen, second[:4], _BOTH),
            return_exceptions=True,
        )
        await asyncio.sleep(0.05)
        refused = [r for r in results if isinstance(r, stream_relay.SupersedeRefused)]
        tasks = [r for r in results if isinstance(r, asyncio.Task)]
        out = {
            "refused": len(refused), "tasks": len(tasks),
            "org": stream_relay._DETACHED_ORGS.get(_TID),
            "live": sum(1 for t in tasks if not t.done()),
            "starting": dict(stream_relay._STARTING_ORGS),
        }
        for gate in gates.values():
            gate.set()
        for task in tasks:
            await asyncio.wait_for(task, timeout=5)
        return out

    out = asyncio.run(_go())
    assert out["refused"] == 1 and out["tasks"] == 1, out
    assert out["live"] == 1, out
    assert len(seen) == 1, f"two generators ran: {seen}"
    assert out["org"] == (_ORG_A if seen == [_ORG_A[:4]] else _ORG_B), out
    assert out["starting"] == {}, "a start left its reservation"


def test_a_start_that_fails_after_the_check_strands_no_reservation(relay, monkeypatch):
    """A start that passed the check and then failed (here ``mark_active``
    raises, as with Redis down) leaves no reservation. Org B then starts."""

    async def _down(*_a: Any, **_k: Any) -> None:
        assert _k.get("organization_id") == _ORG_A, _k  # B9 (slice 2b-2b)
        raise ConnectionError("redis down")

    async def _go():
        with monkeypatch.context() as m:
            m.setattr(stream_relay, "mark_active", _down)
            with pytest.raises(ConnectionError):
                await _start(_ORG_A, asyncio.Event(), [], "a", _BOTH)
        left = dict(stream_relay._STARTING_ORGS)
        gate = asyncio.Event()
        task_b = await _start(_ORG_B, gate, [], "b", _BOTH)
        gate.set()
        await asyncio.wait_for(task_b, timeout=5)
        return left

    assert asyncio.run(_go()) == {}


def test_a_holder_of_this_process_with_no_record_yet_lets_its_own_org_start(relay):
    """F3. The holder names THIS process, and its record has no org yet (the
    gap before ``record_instance_run``). A start of the org that holds the
    local reservation passes. A start of another org refuses. A holder of
    ANOTHER LIVE process (it beats) with no record still refuses every org
    (fail closed). A holder of another DEAD process with no record is stale
    (C6, slice 2b-2b), so it reads as no holder."""

    async def _go(holder: str, caller: str, *, beats: bool = True) -> bool:
        relay.store.clear()
        await relay.set(_k("active", _ORG_A), "1")
        await relay.set(run_liveness.run_owner_key(_TID), holder)
        if beats and holder != run_liveness.INSTANCE_ID:
            await relay.set(run_liveness.instance_key(holder), "1")
        stream_relay._STARTING_ORGS[_TID] = (_ORG_A, {object()})
        try:
            await stream_relay.start_detached(
                _TID, _gen(asyncio.Event(), [], "x"), actor=_BOTH,
                organization_id=caller,
            )
        except stream_relay.SupersedeRefused:
            return False
        finally:
            stream_relay._STARTING_ORGS.pop(_TID, None)
        task = stream_relay._DETACHED_TASKS.get(_TID)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return True

    assert asyncio.run(_go(run_liveness.INSTANCE_ID, _ORG_A)) is True
    assert asyncio.run(_go(run_liveness.INSTANCE_ID, _ORG_B)) is False
    assert asyncio.run(_go(_SIBLING, _ORG_A)) is False
    assert asyncio.run(_go(_SIBLING, _ORG_B)) is False
    assert asyncio.run(_go(_SIBLING, _ORG_A, beats=False)) is True, "C6"


def test_a_continuation_reads_the_task_again_after_the_design_g_check(relay, monkeypatch):
    """Review P2 of d23606ef75. An exclusive start (a continuation) passes
    ``is_active`` and its first read of the task. During the Redis reads of
    the design G check, a send of the SAME org in another tab of this
    process sets its task. The continuation must refuse (409 at the route),
    and never cancel that task. No reservation is left. Red when the
    exclusive case does not read the task again after the check."""
    other_holder: list[asyncio.Task] = []

    async def _idle_flag(_tid: str, *, organization_id) -> bool:
        return False

    real_snapshot = run_liveness._dead_run_snapshot

    async def _a_send_lands_during_the_check(thread_id: str, **kw: Any):
        other = asyncio.get_running_loop().create_task(asyncio.sleep(30))
        stream_relay._DETACHED_TASKS[thread_id] = other
        stream_relay._DETACHED_ORGS[thread_id] = _ORG_A
        other_holder.append(other)
        return await real_snapshot(thread_id, **kw)

    monkeypatch.setattr(stream_relay, "is_active", _idle_flag)
    monkeypatch.setattr(run_liveness, "_dead_run_snapshot", _a_send_lands_during_the_check)
    ran: list[str] = []

    async def _go():
        try:
            with pytest.raises(stream_relay.SupersedeRefused):
                await stream_relay.start_detached(
                    _TID, _gen(asyncio.Event(), ran, "continuation"), actor=_BOTH,
                    organization_id=_ORG_A, exclusive=True,
                )
            other = other_holder[0]
            return (not other.done(), stream_relay._DETACHED_TASKS.get(_TID) is other,
                    dict(stream_relay._STARTING_ORGS))
        finally:
            for t in other_holder:
                t.cancel()
            await asyncio.gather(*other_holder, return_exceptions=True)

    alive, kept, starting = asyncio.run(_go())
    assert alive is True, "the continuation cancelled the other tab's run"
    assert kept is True
    assert starting == {}
    assert ran == []


def test_a_continuation_refuses_while_another_start_of_this_process_holds_a_reservation(
    relay, monkeypatch,
):
    """Review N1 of 0fabe326b3: the fence of the ``_others`` rule. During the
    continuation's design G check, a same-org send passes its own check and
    holds ONLY a reservation: it waits in ``mark_active`` and has no task
    yet. The continuation must refuse. The send then runs, and no
    reservation is left. A lone continuation, with only its own key, still
    starts. Red when the rule ``or _others`` is gone."""
    real_snapshot = run_liveness._dead_run_snapshot
    real_mark_active = stream_relay.mark_active
    gate = asyncio.Event()
    held: dict[str, Any] = {}

    async def _gated_mark_active(*a: Any, **kw: Any) -> None:
        # Only the send's call waits. Without the rule, the continuation's
        # call goes on at once, so the test fails fast and never hangs.
        if "send_waits" not in held:
            held["send_waits"] = True
            await gate.wait()
        await real_mark_active(*a, **kw)

    async def _send_starts_during_the_check(thread_id: str, **kw: Any):
        if "send" not in held:
            held["send"] = asyncio.get_running_loop().create_task(
                _start(_ORG_A, asyncio.Event(), held.setdefault("ran", []), "send", _BOTH))
            while "send_waits" not in held:
                await asyncio.sleep(0)
        return await real_snapshot(thread_id, **kw)

    async def _go():
        monkeypatch.setattr(stream_relay, "mark_active", _gated_mark_active)
        monkeypatch.setattr(run_liveness, "_dead_run_snapshot", _send_starts_during_the_check)
        with pytest.raises(stream_relay.SupersedeRefused):
            await stream_relay.start_detached(
                _TID, _gen(asyncio.Event(), [], "continuation"), actor=_BOTH,
                organization_id=_ORG_A, exclusive=True,
            )
        refused_with = {k: (v[0], len(v[1])) for k, v in stream_relay._STARTING_ORGS.items()}
        gate.set()
        send_task = await held["send"]
        await asyncio.sleep(0.05)
        send_alive = not send_task.done()
        send_task.cancel()
        await asyncio.gather(send_task, return_exceptions=True)
        await asyncio.sleep(0)
        after_send = dict(stream_relay._STARTING_ORGS)
        # A lone continuation: only its own key, so it starts.
        monkeypatch.setattr(stream_relay, "mark_active", real_mark_active)
        monkeypatch.setattr(run_liveness, "_dead_run_snapshot", real_snapshot)
        lone = await stream_relay.start_detached(
            _TID, _gen(asyncio.Event(), [], "lone"), actor=_BOTH,
            organization_id=_ORG_A, exclusive=True,
        )
        lone.cancel()
        await asyncio.gather(lone, return_exceptions=True)
        return refused_with, send_alive, after_send, held["ran"], dict(stream_relay._STARTING_ORGS)

    refused_with, send_alive, after_send, ran, at_end = asyncio.run(_go())
    assert refused_with == {_TID: (_ORG_A, 1)}, "the send held a reservation when the continuation refused"
    assert send_alive is True and ran == ["send"], "the send did not run after the refusal"
    assert after_send == {} and at_end == {}, "a reservation was left"


# ---------------------------------------------------------------------------
# Slice 2b-2b (task 4923), row B3: design G with NO forced verdict
# ---------------------------------------------------------------------------

@pytest.fixture
def unforced(fake_redis, monkeypatch):  # noqa: F811
    """The REAL verdicts over the keys of slice 2b-2b. Nothing reads idle by
    force: org B reads its own keys, and the holder of design G decides."""
    monkeypatch.setattr(run_liveness, "ensure_heartbeat", lambda: None)
    monkeypatch.setattr(run_liveness, "_LOCAL_RUNS", set())
    monkeypatch.setattr(stream_relay, "_STARTING_ORGS", {})
    return fake_redis


def test_after_the_cutover_org_b_neither_starts_nor_stops_a_local_run_of_org_a(unforced):
    """Row B3, one process. Org B reads none of A's keys (``is_active`` is
    False for B), but the holder names this process, and its record names
    org A. So the verdict of B is ``foreign``, a start of B refuses, and a
    Stop of B returns False. The Stop writes no Stop mark, pushes no terminal
    event, and leaves A's holder and A's task. Red when the holder or its
    record org stops deciding."""
    holder = run_liveness.run_owner_key(_TID)

    async def _go():
        gate = asyncio.Event()
        task_a = await _start(_ORG_A, gate, [], "a", _BOTH)
        await asyncio.sleep(0.05)
        out = {
            "b_active": await stream_relay.is_active(_TID, organization_id=_ORG_B),
            "a_active": await stream_relay.is_active(_TID, organization_id=_ORG_A),
            "verdict_b": await run_liveness.run_control_verdict(_TID, _ORG_B),
            "verdict_a": await run_liveness.run_control_verdict(_TID, _ORG_A),
            "read_b": await run_liveness.stream_read_check(_TID, _ORG_B),
        }
        stream_a = list(unforced.store.get(_k("stream", _ORG_A)) or [])
        with pytest.raises(stream_relay.SupersedeRefused):
            await _start(_ORG_B, asyncio.Event(), [], "b", _BOTH)
        out["stop_b"] = await stream_relay.cancel_run(_TID, organization_id=_ORG_B)
        await asyncio.sleep(0)
        out["a_alive"] = not task_a.done()
        out["holder"] = unforced.store.get(holder)
        out["stream_kept"] = unforced.store.get(_k("stream", _ORG_A)) == stream_a
        out["marks"] = sorted(k for k in unforced.store if "steer-stopped" in k)
        out["b_keys"] = sorted(k for k in unforced.store if f":{_ORG_B}:" in k)
        gate.set()
        await asyncio.wait_for(task_a, timeout=5)
        return out

    out = asyncio.run(_go())
    assert (out["b_active"], out["a_active"]) == (False, True)
    assert out["verdict_b"] == run_liveness.RUN_FOREIGN
    assert out["verdict_a"] == run_liveness.RUN_OWN
    assert out["read_b"] == (run_liveness.RUN_FOREIGN, None)
    assert out["stop_b"] is False, "org B stopped the run of org A"
    assert out["a_alive"], "org B cancelled the task of org A"
    assert out["holder"] == run_liveness.INSTANCE_ID, "org B's Stop removed A's holder"
    assert out["stream_kept"], "org B wrote to the stream of org A"
    assert out["marks"] == [], "a refused Stop wrote a Stop mark"
    assert out["b_keys"] == [], f"org B wrote keys: {out['b_keys']}"


def test_after_the_cutover_org_b_neither_starts_nor_stops_a_run_of_another_process(unforced):
    """Row B3, two processes. A sibling that beats holds a run of org A: the
    holder names it, and its record names org A. A start of B here refuses,
    a Stop of B returns False and leaves A's holder and A's flag, and B's
    read check is ``foreign``. Red when the holder stops deciding."""
    holder = run_liveness.run_owner_key(_TID)

    async def _go():
        r = unforced
        await r.set(_k("active", _ORG_A), "1")
        await r.set(holder, _SIBLING)
        await r.set(run_liveness.instance_key(_SIBLING), "1")
        await r.hset(run_liveness.instance_runs_key(_SIBLING), _TID,
                     json.dumps({"org": _ORG_A, "runId": "r-sib"}))
        with pytest.raises(stream_relay.SupersedeRefused):
            await _start(_ORG_B, asyncio.Event(), [], "b", _BOTH)
        stop_b = await stream_relay.cancel_run(_TID, organization_id=_ORG_B)
        read_b = await run_liveness.stream_read_check(_TID, _ORG_B)
        return stop_b, read_b, r.store.get(holder), r.store.get(_k("active", _ORG_A))

    stop_b, read_b, held, active = asyncio.run(_go())
    assert stop_b is False
    assert read_b == (run_liveness.RUN_FOREIGN, None)
    assert held == _SIBLING, "org B's Stop removed the holder of org A"
    assert active == "1", "org B's Stop removed the flag of org A"
    assert stream_relay._DETACHED_TASKS.get(_TID) is None
