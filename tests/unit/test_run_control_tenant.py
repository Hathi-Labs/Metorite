"""Task 4831 — the org of a live run decides who may control it (hermetic).

``run_liveness.run_control_verdict`` reads the org of a live run from the
holder of design G and its run record, and else from the caller's OWN
``cc:<org>:active`` (MT-1e slice 2b-2b, task 4923: the audit §5a rows, one
test for each). ``run_liveness.stream_read_check`` reads the caller's own
stream and no org mark (the audit §5b). ``stream_relay.cancel_run``
refuses a run of another org when the caller names its org. The ONE gateway
guard, ``gateway.rooms.refuse_run_of_another_org``, answers 404 for a thread
with no row whose live run is not the caller's org's. The R8 half is
``test_run_control_tenant_r8.py``.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

stream_relay = pytest.importorskip("orchestrator.stream_relay")
run_liveness = pytest.importorskip("orchestrator.run_liveness")

from fastapi import HTTPException  # noqa: E402

# A fixture, resolved by name (F401 and F811 otherwise).
from tests.unit.test_chat_deploy_recovery import fake_redis  # noqa: E402, F401

_ORG_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
_ORG_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
_TID = "t-4831"


def _k(namespace: str, org: str, tid: str = _TID) -> str:
    """The wire key of a run key of *org* since slice 2b-2b (task 4923)."""
    return f"cc:{org}:{namespace}:{tid}"


async def _live(
    r, *, record: dict | None, owner: str | None = None, org: str | None = None,
) -> None:
    """A live run on ``_TID``: the flag of the run's org, the holder and the
    run record. The org of the flag is *org*, else the record's, else A."""
    owner = owner or run_liveness.INSTANCE_ID
    flag_org = org or (record or {}).get("org") or _ORG_A
    await r.set(_k("active", flag_org), "1")
    await r.set(run_liveness.run_owner_key(_TID), owner)
    if record is not None:
        await r.hset(run_liveness.instance_runs_key(owner), _TID, json.dumps(record))


def _verdict(org):
    return asyncio.run(run_liveness.run_control_verdict(_TID, org))


# ---------------------------------------------------------------------------
# run_control_verdict
# ---------------------------------------------------------------------------

def test_no_live_run_is_idle(fake_redis):  # noqa: F811
    """Row 8 with no flag: ``idle``. A caller with no org is row 1."""
    assert _verdict(_ORG_A) == run_liveness.RUN_IDLE
    assert _verdict(None) == run_liveness.RUN_FOREIGN


def test_row1_a_caller_with_no_legal_org_is_foreign_with_no_read(monkeypatch):
    """Row 1 (slice 2b-2b): no org, an empty org, or an org that is not a
    legal org id of the wrapper answers ``foreign`` before any read. So it
    never reads ``unknown`` on a Redis fault. Red when the verdict reads
    Redis first."""
    asked: list[str] = []

    async def _boom():
        asked.append("client")
        raise ConnectionError("redis down")

    monkeypatch.setattr(stream_relay, "_get_client", _boom)
    for org in (None, "", "org:with-colon", "*"):
        assert _verdict(org) == run_liveness.RUN_FOREIGN, org
    assert asked == [], "the verdict read Redis for a caller with no org"


def test_row3_a_run_of_the_callers_org_with_no_flag_is_idle(fake_redis):  # noqa: F811
    """Row 3: the holder's record names the caller's org, and the caller's
    flag is gone (the run ended, the holder delete is late). ``idle``."""
    asyncio.run(_live(fake_redis, record={"org": _ORG_A, "runId": "r1"}))
    fake_redis.store.pop(_k("active", _ORG_A))
    assert _verdict(_ORG_A) == run_liveness.RUN_IDLE
    assert _verdict(_ORG_B) == run_liveness.RUN_FOREIGN


def test_a_run_of_the_callers_org_is_own(fake_redis):  # noqa: F811
    asyncio.run(_live(fake_redis, record={"org": _ORG_A, "runId": "r1"}))
    assert _verdict(_ORG_A) == run_liveness.RUN_OWN


def test_a_run_of_another_org_is_foreign(fake_redis):  # noqa: F811
    asyncio.run(_live(fake_redis, record={"org": _ORG_A, "runId": "r1"}))
    assert _verdict(_ORG_B) == run_liveness.RUN_FOREIGN


def test_a_record_with_no_org_is_foreign_for_a_caller_with_an_org(fake_redis):  # noqa: F811
    asyncio.run(_live(fake_redis, record={"org": None, "runId": "r1"}))
    assert _verdict(_ORG_A) == run_liveness.RUN_FOREIGN


def test_no_record_and_no_index_entry_is_foreign(fake_redis):  # noqa: F811
    """Row 7: a holder of THIS process with no record and no local run of
    the caller's org refuses every org (fail closed). The live-run index
    of the org places nothing since slice 2b-2b."""

    async def _go():
        await _live(fake_redis, record=None)
        await stream_relay.register_live_run(
            _TID, organization_id=_ORG_A, actor="alice@a.test", token="tok",
        )

    asyncio.run(_go())
    assert _verdict(_ORG_A) == run_liveness.RUN_FOREIGN
    assert _verdict(_ORG_B) == run_liveness.RUN_FOREIGN


def test_row5_a_holder_of_this_process_with_no_record_is_its_local_runs_org(
    fake_redis,  # noqa: F811
):
    """Row 5: the holder names THIS process, its record has no org yet, and
    the local task of this process has the caller's org. ``own`` for that
    org, ``foreign`` for each other org."""
    held: list = []

    async def _go():
        await _live(fake_redis, record=None)
        task = _local_task(held, _ORG_A)
        out = (await run_liveness.run_control_verdict(_TID, _ORG_A),
               await run_liveness.run_control_verdict(_TID, _ORG_B))
        task.cancel()
        return out

    try:
        assert asyncio.run(_go()) == (run_liveness.RUN_OWN, run_liveness.RUN_FOREIGN)
    finally:
        stream_relay._DETACHED_TASKS.pop(_TID, None)
        stream_relay._DETACHED_ORGS.pop(_TID, None)


def test_row6_a_holder_of_a_dead_process_with_no_record_reads_as_no_holder(
    fake_redis,  # noqa: F811
):
    """Row 6, the stale-holder rule C6: the holder names ANOTHER process that
    has no heartbeat key, and its record is gone. It reads as no holder, so
    row 8 answers from the caller's own flag. A holder of another process
    that BEATS, with no record, is row 7. Red when C6 is gone."""
    sibling = "sibling-box:99:c6c6c6c6"

    async def _go(beats: bool):
        fake_redis.store.clear()
        await _live(fake_redis, record=None, owner=sibling)
        if beats:
            await fake_redis.set(run_liveness.instance_key(sibling), "1")
        return (await run_liveness.run_control_verdict(_TID, _ORG_A),
                await run_liveness.run_control_verdict(_TID, _ORG_B))

    assert asyncio.run(_go(False)) == (run_liveness.RUN_OWN, run_liveness.RUN_IDLE)
    assert asyncio.run(_go(True)) == (run_liveness.RUN_FOREIGN, run_liveness.RUN_FOREIGN)


def test_a_caller_with_no_org_never_controls_a_live_run(fake_redis):  # noqa: F811
    asyncio.run(_live(fake_redis, record={"org": _ORG_A}))
    assert _verdict(None) == run_liveness.RUN_FOREIGN
    assert _verdict("") == run_liveness.RUN_FOREIGN


def test_a_long_run_that_lost_its_owner_key_stays_its_orgs(fake_redis):  # noqa: F811
    """Row 8 (slice 2b-2b): a run with no holder reads the caller's OWN
    flag. Org A's flag makes it A's run. Org B reads its own flag, which no
    run of B wrote, so B reads ``idle``: a Stop of B then touches only B's
    keys. The live-run index of B places nothing. The raw flag of the old
    shape is read by no org. Red when the index fallback comes back, or when
    a reader falls back to the raw key."""

    async def _go():
        await fake_redis.set(_k("active", _ORG_A), "1")
        await stream_relay.register_live_run(
            _TID, organization_id=_ORG_B, actor="carol@b.test", token="tok",
        )

    asyncio.run(_go())
    assert _verdict(_ORG_A) == run_liveness.RUN_OWN
    assert _verdict(_ORG_B) == run_liveness.RUN_IDLE
    fake_redis.store.clear()
    fake_redis.store[f"cc:active:{_TID}"] = "1"
    assert _verdict(_ORG_A) == run_liveness.RUN_IDLE
    assert _verdict(_ORG_B) == run_liveness.RUN_IDLE


def test_an_unreadable_redis_is_unknown(monkeypatch):
    async def _boom():
        raise ConnectionError("redis down")

    monkeypatch.setattr(stream_relay, "_get_client", _boom)
    assert _verdict(_ORG_A) == run_liveness.RUN_UNKNOWN


# ---------------------------------------------------------------------------
# stream_relay.cancel_run(organization_id=...)
# ---------------------------------------------------------------------------

def _local_task(loop_holder: list, org: str = _ORG_A) -> asyncio.Task:
    """A local run task of *org*, set with its org as ``start_detached``
    sets them (task 4348 slice 2b-1)."""
    async def _forever():
        await asyncio.Event().wait()

    task = asyncio.get_running_loop().create_task(_forever())
    stream_relay._DETACHED_TASKS[_TID] = task
    stream_relay._DETACHED_ORGS[_TID] = org
    loop_holder.append(task)
    return task


def test_cancel_run_refuses_a_run_of_another_org(fake_redis):  # noqa: F811
    held: list = []

    async def _go():
        await _live(fake_redis, record={"org": _ORG_A})
        task = _local_task(held)
        stopped = await stream_relay.cancel_run(_TID, organization_id=_ORG_B)
        await asyncio.sleep(0)
        out = (stopped, task.done(), await stream_relay.is_active(_TID, organization_id=_ORG_A),
               fake_redis.store.get(_k("stream", _ORG_A))
               or fake_redis.store.get(_k("stream", _ORG_B)))
        task.cancel()
        return out

    stopped, done, active, stream = asyncio.run(_go())
    assert stopped is False
    assert done is False
    assert active is True
    assert not stream, "a refused cancel pushed a terminal event"
    assert not any(k.startswith("cc:steer") for k in fake_redis.store), \
        "a refused cancel marked the thread stopped"
    # Task 4348: the Stop mark is ``cc:<org>:steer-stopped:<thread>`` now.
    assert not any("steer-stopped" in k for k in fake_redis.store), \
        "a refused cancel marked the thread stopped under an org"


def test_cancel_run_stops_a_run_of_the_callers_org(fake_redis):  # noqa: F811
    held: list = []

    async def _go():
        await _live(fake_redis, record={"org": _ORG_A})
        task = _local_task(held)
        stopped = await stream_relay.cancel_run(_TID, organization_id=_ORG_A)
        return stopped, task.done(), await stream_relay.is_active(_TID, organization_id=_ORG_A)

    assert asyncio.run(_go()) == (True, True, False)


def test_the_holder_decides_before_the_active_flag(fake_redis, monkeypatch):  # noqa: F811
    """Task 4348 slice 2b-2a, acceptance row 4 (the 2b-2 audit, §5a rows 2
    to 7). With a holder present, ``run_control_verdict`` answers from the
    org of the holder's record BEFORE any other read. After the cutover a
    caller reads only its OWN ``cc:<org>:active``, so org B reads ``idle``
    on a live run of org A. Then a Stop of org B would go on to
    ``mark_inactive``, which deletes A's holder. So the holder must decide
    first. The test makes the active flag read ``idle``, as it reads for
    org B after the cutover. Red when the verdict reads the active flag
    first."""
    flag_reads: list[str | None] = []

    async def _idle_for_b(thread_id, *, organization_id):
        flag_reads.append(organization_id)
        return False

    asyncio.run(_live(fake_redis, record={"org": _ORG_A, "runId": "r1"}))
    monkeypatch.setattr(stream_relay, "is_active", _idle_for_b)
    assert _verdict(_ORG_B) == run_liveness.RUN_FOREIGN
    assert flag_reads == [], "the verdict read the active flag before the holder"
    # The caller's own org reads its flag after the holder, with its org.
    assert _verdict(_ORG_A) == run_liveness.RUN_IDLE
    assert flag_reads == [_ORG_A]


def test_a_holder_read_fault_is_unknown_before_the_active_flag(monkeypatch):
    """Row 2 of the 2b-2 audit §5a: a fault on the holder read answers
    ``unknown``, and the active flag is never read."""
    flag_reads: list[str | None] = []

    async def _flag(thread_id, *, organization_id):
        flag_reads.append(organization_id)
        return True

    async def _boom(*_a, **_k):
        raise ConnectionError("redis down")

    monkeypatch.setattr(stream_relay, "is_active", _flag)
    monkeypatch.setattr(run_liveness, "_dead_run_snapshot", _boom)
    assert _verdict(_ORG_A) == run_liveness.RUN_UNKNOWN
    assert flag_reads == []


def test_cancel_run_has_no_default_org():
    """Task 4348 slice 2b-2a, acceptance row 2: ``cancel_run`` takes the org
    as a required keyword. The unchecked default of slice 2b-1 is gone, so
    each Stop runs the run check. Red when a default comes back."""
    import inspect

    param = inspect.signature(stream_relay.cancel_run).parameters["organization_id"]
    assert param.kind is inspect.Parameter.KEYWORD_ONLY
    assert param.default is inspect.Parameter.empty
    with pytest.raises(TypeError):
        asyncio.run(stream_relay.cancel_run(_TID))  # type: ignore[call-arg]


def _stop_mark_key(org: str) -> str:
    return f"cc:{org}:steer-stopped:{_TID}"


def _spy_verdicts(monkeypatch) -> list[str]:
    """Each answer of the REAL ``run_control_verdict``, in call order.

    ``fake_redis`` (``test_chat_deploy_recovery``) holds ``hget`` and the
    hashes, so the run record and the org's live-run index are both read.
    A case that asserts ``own`` here proves the check passed on ``own``, not
    on ``unknown``, which ``cancel_run`` lets through.
    """
    seen: list[str] = []
    real = run_liveness.run_control_verdict

    async def _spy(thread_id, organization_id):
        verdict = await real(thread_id, organization_id)
        seen.append(verdict)
        return verdict

    monkeypatch.setattr(run_liveness, "run_control_verdict", _spy)
    return seen


def _bare_stop(org):
    """The REAL bare-stop branch (ABORT) of ``_apply_turn_decision``."""
    from gateway.routes import agent
    from orchestrator.steer import Route, TurnDecision

    return agent._apply_turn_decision(
        TurnDecision(Route.ABORT, "bare_stop"),
        SimpleNamespace(thread_id=_TID, payload={}),
        "orchestrator", "alice@a.test", None,
        organization_id=org,
    )


def test_cancel_run_union_a_stop_of_the_callers_org_marks_it_under_that_org(
    fake_redis, monkeypatch,  # noqa: F811
):
    """Task 4348 on task 4831, through the cancel route. ONE org argument
    passes the run check AND keys the Stop mark. Red when the mark drops the
    org (no key), and red when the route sends no org (no key)."""
    from acb_auth import UserContext
    from acb_auth.roles import UserRole
    from gateway.routes import agent

    # A thread with no row, so the gateway guard runs too and passes it.
    monkeypatch.setattr(agent, "_thread_room", lambda *_a: _room(unknown_session=True))
    user = UserContext(email="alice@a.test", role=UserRole.EMPLOYEE, organization_id=_ORG_A)
    held: list = []
    verdicts = _spy_verdicts(monkeypatch)

    async def _go():
        await _live(fake_redis, record={"org": _ORG_A})
        task = _local_task(held)
        answer = await agent.cancel_agent_run(_TID, user=user)
        return answer, task.done()

    answer, done = asyncio.run(_go())
    assert answer == {"ok": True, "cancelled": True, "threadId": _TID}
    assert done is True
    assert fake_redis.store.get(_stop_mark_key(_ORG_A)) == "1"
    assert [k for k in fake_redis.store if "steer-stopped" in k] == [_stop_mark_key(_ORG_A)]
    # The gateway guard and ``cancel_run`` each read ``own``.
    assert verdicts == [run_liveness.RUN_OWN, run_liveness.RUN_OWN]


def test_cancel_run_union_a_stop_of_another_orgs_run_is_refused_with_no_mark(
    fake_redis, monkeypatch,  # noqa: F811
):
    """A saved room passes the gateway guard, so ``cancel_run``'s own run
    check is the fence here. A run of org A, a Stop from org B: False, the
    task runs on, and no Stop mark exists under either org. Red when the
    run check of ``cancel_run`` is dropped."""
    from acb_auth import UserContext
    from acb_auth.roles import UserRole
    from gateway.routes import agent

    monkeypatch.setattr(agent, "_thread_room", lambda *_a: _room(unknown_session=False))
    user = UserContext(email="carol@b.test", role=UserRole.EMPLOYEE, organization_id=_ORG_B)
    held: list = []

    async def _go():
        await _live(fake_redis, record={"org": _ORG_A})
        task = _local_task(held)
        answer = await agent.cancel_agent_run(_TID, user=user)
        direct = await stream_relay.cancel_run(_TID, organization_id=_ORG_B)
        out = (answer, direct, task.done(), await stream_relay.is_active(_TID, organization_id=_ORG_A))
        task.cancel()
        return out

    answer, direct, done, active = asyncio.run(_go())
    assert answer == {"ok": True, "cancelled": False, "threadId": _TID}
    assert direct is False
    assert done is False
    assert active is True
    assert not any("steer-stopped" in k for k in fake_redis.store), \
        "a refused Stop wrote a Stop mark"
    assert not fake_redis.store.get(_k("stream", _ORG_A)), \
        "a refused Stop pushed a terminal event"
    assert not fake_redis.store.get(_k("stream", _ORG_B)), \
        "a refused Stop pushed a terminal event under its own org"


def test_cancel_run_union_none_is_checked_and_refuses_a_live_run(
    fake_redis, monkeypatch,  # noqa: F811
):
    """(a) An explicit ``None`` is not the default. It runs the check, and a
    live run of org A reads ``foreign``: False, nothing cancelled, no Stop
    mark, no terminal event. Red when ``None`` is read as the default."""
    held: list = []
    verdicts = _spy_verdicts(monkeypatch)

    async def _go():
        await _live(fake_redis, record={"org": _ORG_A})
        task = _local_task(held)
        stopped = await stream_relay.cancel_run(_TID, organization_id=None)
        await asyncio.sleep(0)
        out = (stopped, task.done(), await stream_relay.is_active(_TID, organization_id=_ORG_A))
        task.cancel()
        return out

    assert asyncio.run(_go()) == (False, False, True)
    assert verdicts == [run_liveness.RUN_FOREIGN]
    assert not any("steer-stopped" in k for k in fake_redis.store)
    assert not any(":stream:" in k for k in fake_redis.store)


def test_cancel_run_union_a_bare_stop_of_the_callers_org_marks_it_under_that_org(
    fake_redis, monkeypatch,  # noqa: F811
):
    """(b) The bare stop (ABORT) of org A on a run of org A. The run has no
    record that names an org, and the holder is this process, so the local
    task of org A places it (row 5): the verdict reads ``own``. The run
    stops, and the Stop mark is under org A. Red when the ABORT call drops
    the org."""
    held: list = []
    verdicts = _spy_verdicts(monkeypatch)

    async def _go():
        await _live(fake_redis, record=None)
        await stream_relay.register_live_run(
            _TID, organization_id=_ORG_A, actor="alice@a.test", token="tok",
        )
        task = _local_task(held)
        answer = await _bare_stop(_ORG_A)
        return answer, task.done(), await stream_relay.is_active(_TID, organization_id=_ORG_A)

    answer, done, active = asyncio.run(_go())
    body = json.loads(answer.body)
    assert answer.status_code == 202
    assert (body["aborted"], body["confirmed"]) == (True, True)
    assert verdicts == [run_liveness.RUN_OWN]
    assert (done, active) == (True, False)
    assert [k for k in fake_redis.store if "steer-stopped" in k] == [_stop_mark_key(_ORG_A)]


def test_cancel_run_union_a_bare_stop_of_another_org_is_refused_with_no_mark(
    fake_redis, monkeypatch,  # noqa: F811
):
    """(c) The bare stop of org B on a run of org A, in a saved room. The
    stream door's guard passes a saved room, so the check of ``cancel_run``
    is the fence: ``confirmed`` False, the run goes on, no Stop mark and no
    terminal event. Red when the run check of ``cancel_run`` is dropped."""
    held: list = []
    verdicts = _spy_verdicts(monkeypatch)

    async def _go():
        await _live(fake_redis, record={"org": _ORG_A})
        task = _local_task(held)
        answer = await _bare_stop(_ORG_B)
        await asyncio.sleep(0)
        out = (answer, task.done(), await stream_relay.is_active(_TID, organization_id=_ORG_A))
        task.cancel()
        return out

    answer, done, active = asyncio.run(_go())
    body = json.loads(answer.body)
    assert answer.status_code == 202
    assert (body["aborted"], body["confirmed"]) == (True, False)
    assert verdicts == [run_liveness.RUN_FOREIGN]
    assert (done, active) == (False, True)
    assert not any("steer-stopped" in k for k in fake_redis.store)
    assert not any(":stream:" in k for k in fake_redis.store)


# ---------------------------------------------------------------------------
# The gateway guard
# ---------------------------------------------------------------------------

def _room(**kw):
    base = {"unknown_session": False, "resolve_failed": False, "can_cancel": True}
    base.update(kw)
    return SimpleNamespace(**base)


def _guard(room, org, monkeypatch, verdict):
    from gateway.rooms import refuse_run_of_another_org

    async def _v(_tid, _org):
        assert _org == org, (_org, org)  # B9 (slice 2b-2b): the session's org
        return verdict

    monkeypatch.setattr(run_liveness, "run_control_verdict", _v)
    return asyncio.run(refuse_run_of_another_org(room, _TID, org))


@pytest.mark.parametrize("verdict", ["idle", "own"])
def test_the_guard_passes_an_idle_or_own_run(monkeypatch, verdict):
    assert _guard(_room(unknown_session=True), _ORG_B, monkeypatch, verdict) is None


def test_the_guard_refuses_a_foreign_run_as_not_found(monkeypatch):
    with pytest.raises(HTTPException) as refused:
        _guard(_room(unknown_session=True), _ORG_B, monkeypatch, "foreign")
    assert refused.value.status_code == 404
    assert refused.value.detail == "Session not found"


def test_the_guard_fails_closed_on_an_unknown_run(monkeypatch):
    with pytest.raises(HTTPException) as refused:
        _guard(_room(unknown_session=True), _ORG_B, monkeypatch, "unknown")
    assert refused.value.status_code == 503


def test_one_guard_serves_every_door():
    """The agent routes and the chat routes import the ONE copy."""
    import inspect

    from gateway import rooms
    from gateway.routes import agent, chat

    assert not hasattr(agent, "_refuse_run_of_another_org")
    assert chat.refuse_run_of_another_org is rooms.refuse_run_of_another_org
    src = inspect.getsource(agent)
    assert src.count("await refuse_run_of_another_org(") == 4
    assert "async def refuse_run_of_another_org" not in src


def test_cancel_run_with_no_redis_still_stops_a_local_task(monkeypatch):
    """P2a: an unreadable Redis is ``unknown``, not ``foreign``. A Stop on a
    saved room passes the room check, and its local task still ends."""
    async def _boom():
        raise ConnectionError("redis down")

    monkeypatch.setattr(stream_relay, "_get_client", _boom)
    monkeypatch.setattr(stream_relay, "_DETACHED_TASKS", {})
    monkeypatch.setattr(stream_relay, "_BACKGROUND_CHILDREN", {})
    held: list = []

    async def _go():
        task = _local_task(held)
        stopped = await stream_relay.cancel_run(_TID, organization_id=_ORG_A)
        return stopped, task.done()

    assert asyncio.run(_go()) == (True, True)


def test_the_stop_route_on_a_saved_room_with_no_redis_stops_its_run(monkeypatch):
    """P2a, through the route: a member's own saved chat, Redis down."""
    from acb_auth import UserContext
    from acb_auth.roles import UserRole
    from gateway.routes import agent

    async def _boom():
        raise ConnectionError("redis down")

    monkeypatch.setattr(stream_relay, "_get_client", _boom)
    monkeypatch.setattr(stream_relay, "_DETACHED_TASKS", {})
    monkeypatch.setattr(stream_relay, "_BACKGROUND_CHILDREN", {})
    monkeypatch.setattr(agent, "_thread_room", lambda *_a: _room(can_cancel=True))
    user = UserContext(email="alice@a.test", role=UserRole.EMPLOYEE, organization_id=_ORG_A)
    held: list = []

    async def _go():
        task = _local_task(held)
        answer = await agent.cancel_agent_run(_TID, user=user)
        return answer, task.done()

    answer, done = asyncio.run(_go())
    assert answer == {"ok": True, "cancelled": True, "threadId": _TID}
    assert done is True


@pytest.mark.parametrize("room", [
    None,
    _room(unknown_session=False),
    _room(unknown_session=True, resolve_failed=True),
])
def test_the_guard_leaves_a_saved_room_to_the_room_check(monkeypatch, room):
    """A saved room, a failed lookup and no rooms layer: the room decides."""
    assert _guard(room, _ORG_B, monkeypatch, "foreign") is None


def test_thread_control_ok_keeps_its_answer(monkeypatch):
    from gateway.routes import agent

    monkeypatch.setattr(agent, "_thread_room", lambda *_a: _room(can_cancel=False))
    assert agent._thread_control_ok(_TID, "x@a.test", _ORG_A) is False
    monkeypatch.setattr(agent, "_thread_room", lambda *_a: _room(can_cancel=True))
    assert agent._thread_control_ok(_TID, "x@a.test", _ORG_A) is True
    monkeypatch.setattr(agent, "_thread_room", lambda *_a: None)
    assert agent._thread_control_ok(_TID, "x@a.test", _ORG_A) is True


def test_the_stream_door_refuses_before_it_routes_or_mints(monkeypatch):
    """``POST /agent/run/stream``: a steer, a bare stop and an ENGAGE all
    start at the turn route. A foreign run answers 404 before it, and before
    the mint makes a row of org B under org A's thread id."""
    from acb_auth import UserContext, get_current_user
    from acb_auth.roles import UserRole
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes import agent

    reached: list[str] = []

    async def _verdict(_tid, org):
        reached.append(f"verdict:{org}")
        return run_liveness.RUN_FOREIGN

    async def _mark(*_a, **_k):
        reached.append("acted")

    monkeypatch.setattr(agent, "_resolve_room", lambda *_a, **_k: _room(
        unknown_session=True, can_send=True, is_shared=False))
    monkeypatch.setattr(agent, "_refuse_forward_thread", _mark)
    monkeypatch.setattr(agent, "_address_agent", lambda *_a, **_k: "orchestrator")
    monkeypatch.setattr(run_liveness, "run_control_verdict", _verdict)
    monkeypatch.setattr(agent, "_prepare_if_new_thread", _mark)
    monkeypatch.setattr(agent, "_route_incoming_turn", _mark)
    monkeypatch.setattr(agent, "assert_can_run_agent_in_session", _mark)

    user = UserContext(email="carol@b.test", role=UserRole.EMPLOYEE,
                       organization_id=_ORG_B)
    app = FastAPI()
    app.post("/agent/run/stream")(agent.run_agent_stream_endpoint)
    app.dependency_overrides[get_current_user] = lambda: user
    r = TestClient(app).post("/agent/run/stream", json={
        "agent": "orchestrator", "thread_id": _TID,
        "payload": {"mode": "chat", "message": "stop", "messages": []},
    })
    assert r.status_code == 404, r.text
    assert reached == [f"verdict:{_ORG_B}"]


def test_an_edit_on_a_foreign_run_refuses_at_once_and_names_nobody(
    fake_redis, monkeypatch,  # noqa: F811
):
    """``settle_active_run``: no cancel, no 6 s wait, no "cancelled" line,
    and a 409 that names no member of the other org."""
    from gateway import chat_supersede

    calls: list[str] = []

    async def _spy(thread_id, **_kw):
        assert _kw.get("organization_id") == _ORG_B, _kw  # B9 (slice 2b-2b)
        calls.append(thread_id)
        return False

    monkeypatch.setattr(stream_relay, "cancel_run", _spy)
    # This process holds the run, so the liveness check reads it as live.
    monkeypatch.setattr(run_liveness, "_LOCAL_RUNS", {_TID})
    monkeypatch.setattr(chat_supersede, "_SETTLE_TIMEOUT_S", 3.0)
    logged: list[str] = []
    monkeypatch.setattr(chat_supersede._log, "info",
                        lambda event, **_k: logged.append(event))

    async def _go():
        await _live(fake_redis, record={"org": _ORG_A})
        await fake_redis.set(_k("runactor", _ORG_A), "alice@a.test")
        loop = asyncio.get_running_loop()
        started = loop.time()
        with pytest.raises(chat_supersede.SupersedeRefused) as refused:
            await chat_supersede.settle_active_run(
                _TID, "carol@b.test", organization_id=_ORG_B,
            )
        return refused.value, loop.time() - started

    refused, took = asyncio.run(_go())
    assert (refused.code, refused.status) == ("run_in_progress", 409)
    assert "alice" not in refused.message
    assert calls == []
    assert "chat.supersede_run_cancelled" not in logged
    assert took < 1.0


# ---------------------------------------------------------------------------
# Task 4838: the read door. stream_read_verdict and its guard
# ---------------------------------------------------------------------------

def _read_verdict(org):
    return asyncio.run(run_liveness.stream_read_verdict(_TID, org))


async def _ended_stream(r, org: str = _ORG_A) -> None:
    """A stream of *org* on ``_TID`` with no live run. Since slice 2b-2b
    (task 4923) the stream is ``cc:<org>:stream:<thread>``, and no mark is
    needed to read it."""
    await stream_relay.push_event(_TID, {"type": "RUN_STARTED", "runId": "r1"}, organization_id=org)
    await stream_relay.push_event(_TID, {"type": "TEXT_MESSAGE_CONTENT", "delta": "x"}, organization_id=org)


def _read_check(org):
    return asyncio.run(run_liveness.stream_read_check(_TID, org))


def test_read_no_run_and_no_stream_is_idle(fake_redis):  # noqa: F811
    """Row 4 of the audit §5b: no stream of the caller's org and no run is
    ``idle``. Row 1: a caller with no org is ``foreign``."""
    assert _read_check(_ORG_A) == (run_liveness.RUN_IDLE, None)
    assert _read_verdict(None) == run_liveness.RUN_FOREIGN


def test_read_an_ended_stream_of_the_callers_org_is_own(fake_redis):  # noqa: F811
    """Row 6: the caller's own stream, with its head."""
    asyncio.run(_ended_stream(fake_redis))
    head = asyncio.run(stream_relay.stream_head_ms(_TID, organization_id=_ORG_A))
    assert head is not None
    assert _read_check(_ORG_A) == (run_liveness.RUN_OWN, head)


def test_read_an_ended_stream_of_another_org_reads_nothing(fake_redis):  # noqa: F811
    """Org B reads its OWN stream of the thread, which no run of B wrote:
    ``idle`` with no head, so the reconnect reads nothing. Red when the read
    reaches the stream of org A."""
    asyncio.run(_ended_stream(fake_redis))
    assert _read_check(_ORG_B) == (run_liveness.RUN_IDLE, None)
    assert asyncio.run(stream_relay.replay_events(_TID, organization_id=_ORG_B)) == []
    assert asyncio.run(stream_relay.stream_exists(_TID, organization_id=_ORG_B)) is False


def test_read_a_stream_of_the_old_raw_shape_is_read_by_no_org(fake_redis):  # noqa: F811
    """A stream of a run that ended before the cutover has the raw key
    ``cc:stream:<thread>``. No org reads it (no dual read): it is the
    accepted loss of "old reconnects" (answer 70025e60). Red when a reader
    falls back to the raw key."""
    fake_redis.store[f"cc:stream:{_TID}"] = [
        ("1700000000001-0", {"event": json.dumps({"type": "RUN_STARTED"})})]
    assert _read_check(_ORG_A) == (run_liveness.RUN_IDLE, None)
    assert _read_check(_ORG_B) == (run_liveness.RUN_IDLE, None)
    assert asyncio.run(stream_relay.replay_events(_TID, organization_id=_ORG_A)) == []


def test_read_the_streams_of_two_orgs_never_mix(fake_redis):  # noqa: F811
    """Two orgs that use one thread id (design G lets them, one after the
    other) each read their own stream and their own head, never the
    other's. The mark of task 4838 is not needed for it."""

    async def _go():
        await _ended_stream(fake_redis, _ORG_A)
        await stream_relay.mark_active(_TID, reset=True, organization_id=_ORG_B)
        await stream_relay.push_event(_TID, {"type": "RUN_STARTED", "runId": "r2"}, organization_id=_ORG_B)
        await stream_relay.mark_inactive(_TID, organization_id=_ORG_B)
        return (
            [e.get("runId") for e in await stream_relay.replay_events(_TID, organization_id=_ORG_A)],
            [e.get("runId") for e in await stream_relay.replay_events(_TID, organization_id=_ORG_B)],
        )

    runs_a, runs_b = asyncio.run(_go())
    assert runs_a == ["r1", None] and runs_b == ["r2"]
    assert _read_verdict(_ORG_A) == run_liveness.RUN_OWN
    assert _read_verdict(_ORG_B) == run_liveness.RUN_OWN


def test_read_a_live_run_decides_as_the_control_verdict(fake_redis):  # noqa: F811
    asyncio.run(_live(fake_redis, record={"org": _ORG_A, "runId": "r1"}))
    assert _read_verdict(_ORG_A) == run_liveness.RUN_OWN
    assert _read_verdict(_ORG_B) == run_liveness.RUN_FOREIGN


def test_read_an_unreadable_redis_is_unknown(monkeypatch):
    async def _boom():
        raise ConnectionError("redis down")

    monkeypatch.setattr(stream_relay, "_get_client", _boom)
    assert _read_verdict(_ORG_A) == run_liveness.RUN_UNKNOWN


def test_read_reads_no_mark(fake_redis, monkeypatch):  # noqa: F811
    """Row B4 (slice 2b-2b): the read check reads no org mark. A mark read
    that would fail changes nothing. Red when the mark read comes back."""
    asyncio.run(_ended_stream(fake_redis))
    marks: list[str] = []

    async def _boom(*_a, **_kw):
        marks.append("read")
        raise ConnectionError("redis down")

    monkeypatch.setattr(stream_relay, "stream_marked_by", _boom)
    assert _read_verdict(_ORG_A) == run_liveness.RUN_OWN
    assert _read_verdict(_ORG_B) == run_liveness.RUN_IDLE
    assert marks == []


def test_a_stream_head_fault_is_unknown(fake_redis, monkeypatch):  # noqa: F811
    """Row 3 of the audit §5b: a fault on the head read answers
    ``unknown``."""
    async def _boom(*_a, **_kw):
        raise ConnectionError("redis down")

    monkeypatch.setattr(stream_relay, "stream_head_ms", _boom)
    assert _read_check(_ORG_A) == (run_liveness.RUN_UNKNOWN, None)


def test_a_live_run_with_no_entry_yet_is_own_with_no_head(fake_redis):  # noqa: F811
    """Row 5 of the audit §5b: the caller's live run, no stream entry yet."""
    asyncio.run(_live(fake_redis, record={"org": _ORG_A, "runId": "r1"}))
    assert _read_check(_ORG_A) == (run_liveness.RUN_OWN, None)


def test_the_mark_key_carries_the_tenant(fake_redis):  # noqa: F811
    """The mark writes stay until slice 2b-3 (task 4924)."""
    asyncio.run(_ended_stream(fake_redis))
    assert asyncio.run(stream_relay.mark_stream_org(_TID, _ORG_A)) is not None
    marks = [k for k in fake_redis.store if ":runstream:" in k]
    assert marks == [f"cc:{_ORG_A}:runstream:{_TID}"], marks


def test_an_ended_run_marks_its_stream_with_its_org(fake_redis):  # noqa: F811
    """The drain task of ``start_detached`` still writes the mark (slice
    2b-3 deletes it). Its org reads the stream after the run, and org B
    reads nothing."""

    async def _gen():
        yield 'data: {"type": "RUN_STARTED", "runId": "r1"}\n\n'
        yield 'data: {"type": "RUN_FINISHED", "runId": "r1"}\n\n'

    async def _go():
        task = await stream_relay.start_detached(
            _TID, _gen(), tee=True, actor="alice@a.test", source="workflow",
            organization_id=_ORG_A, record={"runId": "r1"},
        )
        await asyncio.wait_for(task, timeout=5)

    asyncio.run(_go())
    assert _read_verdict(_ORG_A) == run_liveness.RUN_OWN
    assert _read_verdict(_ORG_B) == run_liveness.RUN_IDLE
    assert _mark_of(fake_redis, _ORG_A) is not None


def _read_guard(room, org, monkeypatch, verdict, head=None):
    from gateway.rooms import refuse_stream_of_another_org

    async def _v(_tid, _org):
        assert _org == org, (_org, org)  # B9 (slice 2b-2b): the session's org
        return verdict, head

    monkeypatch.setattr(run_liveness, "stream_read_check", _v)
    return asyncio.run(refuse_stream_of_another_org(room, _TID, org))


@pytest.mark.parametrize("verdict", ["idle", "own"])
def test_the_read_guard_passes_an_idle_or_own_stream(monkeypatch, verdict):
    """It passes, and hands the verdict and the head to the route."""
    got = _read_guard(_room(unknown_session=True), _ORG_B, monkeypatch, verdict, head=7)
    assert got == (verdict, 7, _ORG_B)


def test_the_read_guard_refuses_a_foreign_stream_as_not_found(monkeypatch):
    with pytest.raises(HTTPException) as refused:
        _read_guard(_room(unknown_session=True), _ORG_B, monkeypatch, "foreign")
    assert (refused.value.status_code, refused.value.detail) == (404, "Session not found")


def test_the_read_guard_fails_closed_on_an_unknown_stream(monkeypatch):
    with pytest.raises(HTTPException) as refused:
        _read_guard(_room(unknown_session=True), _ORG_B, monkeypatch, "unknown")
    assert refused.value.status_code == 503


@pytest.mark.parametrize("room", [
    None,
    _room(unknown_session=False),
    _room(unknown_session=True, resolve_failed=True),
])
def test_the_read_guard_leaves_a_saved_room_to_the_room_check(monkeypatch, room):
    assert _read_guard(room, _ORG_B, monkeypatch, "foreign") is None


def test_the_reconnect_route_calls_the_read_guard():
    """The reconnect route asks the ONE read guard of ``gateway.rooms``."""
    import inspect

    from gateway.routes import agent

    src = inspect.getsource(agent.reconnect_agent_stream)
    assert "await refuse_stream_of_another_org(" in src
    assert src.index("_room_readable(room)") < src.index("refuse_stream_of_another_org(")
    assert src.index("refuse_stream_of_another_org(") < src.index("StreamingResponse(")
    assert "async def refuse_stream_of_another_org" not in inspect.getsource(agent)


# ---------------------------------------------------------------------------
# Task 4838, review P2: a late drain never marks the next run's stream
# ---------------------------------------------------------------------------

def _mark_of(r, org: str):
    return r.store.get(f"cc:{org}:runstream:{_TID}")


def test_a_mark_names_only_the_head_it_was_given(fake_redis):  # noqa: F811
    async def _go():
        await stream_relay.push_event(_TID, {"type": "RUN_STARTED"}, organization_id=_ORG_A)
        head = await stream_relay.stream_head_ms(_TID, organization_id=_ORG_A)
        missed = await stream_relay.mark_stream_org(_TID, _ORG_A, only_head=head + 1)
        hit = await stream_relay.mark_stream_org(_TID, _ORG_A, only_head=head)
        return head, missed, hit

    head, missed, hit = asyncio.run(_go())
    assert missed is None
    assert hit == head
    assert _mark_of(fake_redis, _ORG_A) == str(head)


async def _reset_by_another_run(r) -> int:
    """Another run resets the stream of ``_TID`` and writes its first event.
    Returns the new head."""
    await r.delete(_k("stream", _ORG_A))
    await stream_relay.push_event(_TID, {"type": "RUN_STARTED", "runId": "next"}, organization_id=_ORG_A)
    return await stream_relay.stream_head_ms(_TID, organization_id=_ORG_A)


def test_a_drain_that_outlives_a_reset_keeps_its_first_head(fake_redis):  # noqa: F811
    """Another process resets the stream while this drain runs (the drain is
    still the task of the thread here). Its end mark must not name the new
    head. Since slice 2b-2b the reset is a run of the SAME org (only org A
    writes ``cc:<A>:stream``), so org A reads the stream with no mark."""
    seen: dict = {}

    async def _gen():
        yield 'data: {"type": "RUN_STARTED", "runId": "r1"}\n\n'
        seen["first"] = await stream_relay.stream_head_ms(_TID, organization_id=_ORG_A)
        seen["next"] = await _reset_by_another_run(fake_redis)

    async def _go():
        task = await stream_relay.start_detached(
            _TID, _gen(), tee=True, actor="alice@a.test", source="workflow",
            organization_id=_ORG_A, record={"runId": "r1"},
        )
        await asyncio.wait_for(task, timeout=5)

    asyncio.run(_go())
    assert seen["first"] != seen["next"]
    assert _mark_of(fake_redis, _ORG_A) == str(seen["first"])
    assert _read_verdict(_ORG_A) == run_liveness.RUN_OWN


def test_a_drain_that_lost_its_thread_writes_no_end_mark(fake_redis):  # noqa: F811
    """A new run of this process took the thread (the canceller's 2 s wait
    ran out). The old drain's finally writes no mark at all."""

    async def _gen():
        yield 'data: {"type": "RUN_STARTED", "runId": "r1"}\n\n'
        # The drain marked the head at its first line. Drop that mark, so
        # only a finally mark could write one.
        fake_redis.store.pop(f"cc:{_ORG_A}:runstream:{_TID}", None)
        await _reset_by_another_run(fake_redis)
        stream_relay._DETACHED_TASKS[_TID] = object()

    async def _go():
        task = await stream_relay.start_detached(
            _TID, _gen(), tee=True, actor="alice@a.test", source="workflow",
            organization_id=_ORG_A, record={"runId": "r1"},
        )
        await asyncio.wait_for(task, timeout=5)

    asyncio.run(_go())
    assert _mark_of(fake_redis, _ORG_A) is None
    assert _read_verdict(_ORG_A) == run_liveness.RUN_OWN, "a mark is not needed"


def test_a_recovered_dead_run_marks_its_stream(fake_redis, monkeypatch):  # noqa: F811
    """``interrupt_run`` closes a run whose process died before its drain
    could mark the end. It marks the stream with the org of the record."""
    monkeypatch.setattr(run_liveness, "_LOCAL_RUNS", set())

    async def _go():
        await _live(fake_redis, record={"org": _ORG_A, "runId": "r1"})
        await stream_relay.push_event(_TID, {"type": "RUN_STARTED", "runId": "r1"}, organization_id=_ORG_A)
        await run_liveness.interrupt_run(_TID, reason="restart", organization_id=_ORG_A)

    asyncio.run(_go())
    assert _read_verdict(_ORG_A) == run_liveness.RUN_OWN
    assert _read_verdict(_ORG_B) == run_liveness.RUN_IDLE
    assert _mark_of(fake_redis, _ORG_A) is not None


def test_the_replay_binding_tells_a_trim_from_a_reset(fake_redis):  # noqa: F811
    """``_StreamBinding``: the checked head holds. A head that moved to an
    entry the reader has read is a trim. A head newer than every entry read
    is a reset. A missing head fails closed."""
    from gateway.routes.agent import _StreamBinding

    async def _go():
        for i in range(4):
            await stream_relay.push_event(_TID, {"type": "X", "i": i}, organization_id=_ORG_A)
        ids = [eid for eid, _f in fake_redis.store[_k("stream", _ORG_A)]]
        head = await stream_relay.stream_head_ms(_TID, organization_id=_ORG_A)
        out = {}
        b = _StreamBinding(_TID, head, organization_id=_ORG_A)
        out["same"] = await b.holds()
        # A trim behind the reader: it has read ids[0..2], and the head moves to ids[1].
        b.seen(ids[2])
        fake_redis.store[_k("stream", _ORG_A)].pop(0)
        out["trim"] = await b.holds()
        # A reset: the new head is newer than every entry read.
        await _reset_by_another_run(fake_redis)
        out["reset"] = await b.holds()
        # A head of None at the check binds to the first head seen, when the
        # live run is the binding's org's.
        await _live(fake_redis, record={"org": _ORG_A, "runId": "next"})
        b2 = _StreamBinding(_TID, None, organization_id=_ORG_A)
        out["bind"] = (await b2.holds(), b2.head == await stream_relay.stream_head_ms(_TID, organization_id=_ORG_A))
        await fake_redis.delete(_k("stream", _ORG_A))
        out["gone"] = await _StreamBinding(_TID, head, organization_id=_ORG_A).holds()
        return out

    out = asyncio.run(_go())
    assert out == {"same": True, "trim": True, "reset": False,
                   "bind": (True, True), "gone": False}, out


# ---------------------------------------------------------------------------
# Task 4838, review round 2
# ---------------------------------------------------------------------------

def test_an_own_check_reads_the_callers_stream_after_a_takeover(fake_redis, monkeypatch):  # noqa: F811
    """The live run of org A ends, and a run of org B takes the thread,
    between the verdict and the head read. Since slice 2b-2b the head read
    is of A's OWN stream, which B's run never writes. So the check answers
    own with A's head, and B's events are not in it. The second verdict of
    round 2 is gone. Red when the head read reaches another org's stream."""

    async def _go():
        await _live(fake_redis, record={"org": _ORG_A, "runId": "r1"})
        await stream_relay.push_event(_TID, {"type": "RUN_STARTED", "runId": "r1"}, organization_id=_ORG_A)
        head_a = await stream_relay.stream_head_ms(_TID, organization_id=_ORG_A)
        real = stream_relay.stream_head_ms

        async def _head_after_a_takeover(tid, *, organization_id):
            assert organization_id == _ORG_A, organization_id  # B9
            await _live(fake_redis, record={"org": _ORG_B, "runId": "r2"})
            await stream_relay.mark_active(tid, reset=True, organization_id=_ORG_B)
            await stream_relay.push_event(
                tid, {"type": "RUN_STARTED", "runId": "r2"}, organization_id=_ORG_B)
            return await real(tid, organization_id=organization_id)

        monkeypatch.setattr(stream_relay, "stream_head_ms", _head_after_a_takeover)
        got = await run_liveness.stream_read_check(_TID, _ORG_A)
        monkeypatch.setattr(stream_relay, "stream_head_ms", real)
        runs = [e.get("runId") for e in await stream_relay.replay_events(
            _TID, organization_id=_ORG_A)]
        return got, head_a, runs

    (verdict, head), head_a, runs = asyncio.run(_go())
    assert (verdict, head) == (run_liveness.RUN_OWN, head_a)
    assert runs == ["r1"], "org A's read holds an event of org B"


def test_an_own_check_of_a_run_that_ended_needs_no_mark(fake_redis, monkeypatch):  # noqa: F811
    """The run of org A ends between the verdict and the head read. The
    stream is A's own, so the check still answers own with its head, with
    no mark."""

    async def _go():
        await _live(fake_redis, record={"org": _ORG_A, "runId": "r1"})
        await stream_relay.push_event(_TID, {"type": "RUN_STARTED", "runId": "r1"}, organization_id=_ORG_A)
        real = stream_relay.stream_head_ms

        async def _head_after_the_end(tid, *, organization_id):
            assert organization_id == _ORG_A, organization_id  # B9
            await fake_redis.delete(_k("active", _ORG_A))
            return await real(tid, organization_id=organization_id)

        monkeypatch.setattr(stream_relay, "stream_head_ms", _head_after_the_end)
        got = await run_liveness.stream_read_check(_TID, _ORG_A)
        monkeypatch.setattr(stream_relay, "stream_head_ms", real)
        return got, await real(_TID, organization_id=_ORG_A)

    (verdict, head), real_head = asyncio.run(_go())
    assert (verdict, head) == (run_liveness.RUN_OWN, real_head)


def test_a_binding_never_takes_a_first_head_of_another_org(fake_redis):  # noqa: F811
    """The check said own for a live run of org A with no entry yet. When
    the first read sees a head, the live run is org B's. The binding refuses
    it, and the replay stops."""
    from gateway.routes.agent import _StreamBinding

    async def _go():
        await _live(fake_redis, record={"org": _ORG_B, "runId": "r2"})
        await stream_relay.push_event(_TID, {"type": "RUN_STARTED", "runId": "r2"}, organization_id=_ORG_A)
        b = _StreamBinding(_TID, None, organization_id=_ORG_A)
        return await b.holds(), b.stopped

    assert asyncio.run(_go()) == (False, True)


def test_a_drain_with_no_head_that_lost_its_thread_writes_no_mark(fake_redis):  # noqa: F811
    """The run token check of ``_StreamOrgMark``. The drain had no entry at
    its first tick, so it holds no head, and ``only_head`` cannot refuse.
    Then a new start takes the thread, and the next run writes its head. The
    old drain must write no mark at all."""

    async def _gen():
        # tee=False and no push: the first tick finds no head.
        yield 'data: {"type": "RUN_STARTED", "runId": "r1"}\n\n'
        # A new start holds the thread (it sets its token before it cancels
        # this run), and its run writes the first entry of the new stream.
        stream_relay._RUN_TOKENS[_TID] = object()
        await stream_relay.push_event(_TID, {"type": "RUN_STARTED", "runId": "next"}, organization_id=_ORG_A)
        yield 'data: {"type": "TEXT_MESSAGE_CONTENT", "delta": "x"}\n\n'

    async def _go():
        task = await stream_relay.start_detached(
            _TID, _gen(), tee=False, actor="alice@a.test", source="workflow",
            organization_id=_ORG_A, record={"runId": "r1"},
        )
        await asyncio.wait_for(task, timeout=5)

    asyncio.run(_go())
    assert _mark_of(fake_redis, _ORG_A) is None
    assert _read_verdict(_ORG_A) == run_liveness.RUN_OWN, "a mark is not needed"


def test_a_start_takes_the_thread_before_it_cancels_the_run_before_it(fake_redis):  # noqa: F811
    """The token of a new start is set before the cancel and its wait, so an
    old drain in that window no longer holds the thread."""
    import inspect

    src = inspect.getsource(stream_relay.start_detached)
    assert src.index("_RUN_TOKENS[thread_id] = _run_token") < src.index("prev.cancel()")


# ---------------------------------------------------------------------------
# Slice 2b-2b (task 4923), row B7: no org binding across a yield
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("caller", [None, _ORG_B])
def test_subscribe_events_leaves_the_callers_binding(fake_redis, caller):  # noqa: F811
    """``subscribe_events`` is an async generator. It runs in the caller's
    context, so an ``organization_scope`` that stays open across a ``yield``
    would bind org A in the CALLER while the loop body runs, and its token
    would cross contexts at a close (``release_organization`` then falls
    back to ``set(None)``). So at each event and after the loop, the
    caller's own binding (none, or org B) holds. A second reader that the
    caller closes early leaves it too. Red when a scope wraps a ``yield``."""
    from contextlib import ExitStack

    from acb_common.tenant_redis import _ORGANIZATION_ID, organization_scope

    async def _go():
        for i in range(3):
            await stream_relay.push_event(_TID, {"type": "X", "i": i}, organization_id=_ORG_A)
        await stream_relay.push_event(_TID, {"type": "RUN_FINISHED"}, organization_id=_ORG_A)
        await fake_redis.set(_k("active", _ORG_A), "1")
        during: list[str | None] = []
        with ExitStack() as stack:
            if caller:
                stack.enter_context(organization_scope(caller))
            types = []
            async for evt in stream_relay.subscribe_events(
                _TID, since_id="0", organization_id=_ORG_A, block_ms=10,
            ):
                during.append(_ORGANIZATION_ID.get())
                types.append(evt["type"])
            after = _ORGANIZATION_ID.get()
            early = stream_relay.subscribe_events(
                _TID, since_id="0", organization_id=_ORG_A, block_ms=10,
            )
            await early.__anext__()
            during.append(_ORGANIZATION_ID.get())
            await early.aclose()
            closed = _ORGANIZATION_ID.get()
        return types, during, after, closed, _ORGANIZATION_ID.get()

    types, during, after, closed, outside = asyncio.run(_go())
    assert types == ["X", "X", "X", "RUN_FINISHED"]
    assert during == [caller] * 5, during
    assert (after, closed, outside) == (caller, caller, None)
