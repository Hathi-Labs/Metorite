"""CSY-14 (task 5297): a cancel from inside a run ends it with Retry, and only its own stream.

Spec: ``project-docs/specs/chat_connected_systems.md`` §3.6 and §8.2 row CSY-14.

Run e9f5c7c1 (2026-12-04) ended in a ``CancelledError`` that no Stop sent,
with no terminal event. The chat waited 30 s, then dropped.

* **The executor ends the run** (``run_agent_stream``). A cancel with no
  cancel request on the run task is a fault. The run yields a ``RUN_ERROR``
  of code ``unknown``, which offers Retry. It lands in Redis BEFORE the
  executor clears the active flag, as ``RUN_FINISHED`` does.
* **The drain adds nothing** (``stream_relay.start_detached``). Fix round 1
  of the review removed a guard there. It pushed after the active flag
  cleared, and it could push into the stream of a NEW run of the thread.
  A Stop, a new run and a park each keep their own end.

Hermetic: no SQL changes, so no database (R8 does not apply).
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
import structlog

stream_relay = pytest.importorskip("orchestrator.stream_relay")
run_liveness = pytest.importorskip("orchestrator.run_liveness")
steer = pytest.importorskip("orchestrator.steer")

from tests.unit._native_maf_harness import (  # noqa: E402
    ScriptedModel,
    _a_tenant,  # noqa: F401 — a fixture, used by name
    drive_native,
    text_turn,
)
from tests.unit.test_chat_deploy_recovery import (  # noqa: E402
    fake_redis,  # noqa: F401 — a fixture, used by name
)

_ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaa05297"
_TID = "t-csy14-5297"
_ACTOR = "alice@a.test"
_ENDS = ("RUN_FINISHED", "RUN_ERROR")


@pytest.fixture
def relay(fake_redis, monkeypatch):  # noqa: F811
    """The shared fake Redis, no heartbeat loop, and a verdict that reads
    ``idle``."""

    async def _idle(_tid: str, _org: Any) -> str:
        return run_liveness.RUN_IDLE

    monkeypatch.setattr(run_liveness, "ensure_heartbeat", lambda: None)
    monkeypatch.setattr(run_liveness, "run_control_verdict", _idle)
    steer._PENDING_GUIDANCE.clear()
    steer._SEEN_STEER_IDS.clear()
    steer._CLOSED.clear()
    yield fake_redis
    steer._PENDING_GUIDANCE.clear()
    steer._SEEN_STEER_IDS.clear()
    steer._CLOSED.clear()


def _events(relay: Any) -> list[dict[str, Any]]:
    entries = relay.store.get(f"cc:{_ORG}:stream:{_TID}") or []  # MT-1e slice 2b-2b
    return [json.loads(fields["event"]) for _eid, fields in entries]


def _ends(relay: Any) -> list[dict[str, Any]]:
    return [e for e in _events(relay) if e.get("type") in _ENDS]


def _started(run_id: str) -> str:
    return f'data: {{"type": "RUN_STARTED", "runId": "{run_id}"}}\n\n'


async def _start(gen: Any, run_id: str = "run-a") -> asyncio.Task:
    return await stream_relay.start_detached(
        _TID, gen, tee=True, actor=_ACTOR, source="chat",
        organization_id=_ORG, record={"runId": run_id},
    )


async def _end_of(task: asyncio.Task) -> None:
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 30)


# ── The drain: each end belongs to its own run ──────────────────────────────


async def test_a_new_run_gets_no_error_of_the_run_before(relay) -> None:
    """P2-a. Run A clears its active flag. A start on another process then
    resets the stream for run B. Then a cancel from inside ends A. B's
    stream gets no ``RUN_ERROR`` of A, because a subscriber stops at the
    first ``RUN_ERROR`` of the stream, and B's chat would show A's error."""

    async def _gen():
        yield _started("run-a")
        # The executor's finally clears the flag of A. Another process
        # starts B on the same thread: reset, and B's own start.
        await stream_relay.mark_inactive(_TID, organization_id=_ORG)
        await stream_relay.mark_active(_TID, reset=True, actor=_ACTOR, source="chat",
                                       organization_id=_ORG)
        await stream_relay.push_event(_TID, {"type": "RUN_STARTED", "runId": "run-b"},
                                      organization_id=_ORG)
        raise asyncio.CancelledError  # from inside A, not a caller

    await _end_of(await _start(_gen()))
    assert [e.get("runId") for e in _events(relay)] == ["run-b"], _events(relay)
    assert _ends(relay) == []


async def test_a_park_keeps_its_own_end(relay) -> None:
    """A park pushes ``RUN_FINISHED`` with ``parked``, then cancels the run
    task, as ``pending_ask.park`` does (``run.cancel()``). The drain adds
    nothing after the park."""

    async def _gen():
        yield _started("run-a")
        await stream_relay.push_event(_TID, {
            "type": "RUN_FINISHED", "threadId": _TID, "parked": True,
        }, organization_id=_ORG)
        stream_relay.get_detached_task(_TID).cancel()  # pending_ask.park
        await asyncio.sleep(0)

    await _end_of(await _start(_gen()))
    assert [(e["type"], e.get("parked")) for e in _ends(relay)] == [("RUN_FINISHED", True)]


async def test_a_stop_adds_no_error(relay) -> None:
    """A Stop cancels the task of the run. The drain sends no ``RUN_ERROR``.
    The Stop path (``cancel_run``) sends its own end."""
    started = asyncio.Event()

    async def _gen():
        yield _started("run-a")
        started.set()
        await asyncio.Event().wait()

    task = await _start(_gen())
    await asyncio.wait_for(started.wait(), 30)
    task.cancel()
    await _end_of(task)
    assert _ends(relay) == []


async def test_a_new_run_of_the_same_member_takes_the_thread_with_no_error(relay) -> None:
    """A new run (a steer, a retry) cancels the run before it, and then
    resets the stream. The new run's stream holds no end of the old run."""
    started = asyncio.Event()
    hold = asyncio.Event()

    async def _old():
        yield _started("run-a")
        started.set()
        await asyncio.Event().wait()

    async def _new():
        yield _started("run-b")
        await hold.wait()

    old = await _start(_old())
    await asyncio.wait_for(started.wait(), 30)
    new = await _start(_new(), "run-b")
    await _end_of(old)
    await asyncio.sleep(0.05)
    assert [e.get("runId") for e in _events(relay)] == ["run-b"], _events(relay)
    assert _ends(relay) == []
    new.cancel()
    await _end_of(new)


# ── The executor: the RUN_ERROR, before the active flag clears ──────────────


def _inner_cancel_run(monkeypatch: pytest.MonkeyPatch, *, stop: bool = False,
                      order: list[str] | None = None) -> tuple[list[dict[str, Any]],
                                                             list[str], list[Any]]:
    """Drive the REAL run with a cancel from inside it, at the MCP attach.

    With *stop*, the attach cancels the run task first, as a Stop does, so
    the task has a cancel request. Returns the events of the run, the order
    of the stream writes and the clear of the active flag, and the log."""
    from orchestrator import _maf_mcp

    from tests.unit._maf_mcp_fakes import RegistrySpy, row, set_flag

    order = [] if order is None else order

    async def _push(_tid: str, line: str, *, organization_id: str | None) -> str:
        frame = json.loads(line.split("data:", 1)[1])
        order.append(f"push:{frame.get('type')}")
        return "1-0"

    async def _inactive(_tid: str, *, organization_id: str | None) -> None:
        order.append("inactive")

    async def _quiet(*_a: Any, **_k: Any) -> None:
        return None

    async def _inner(*_a: Any, **_k: Any) -> list[str]:
        if stop:
            asyncio.current_task().cancel()  # a Stop: a cancel request
            await asyncio.sleep(0)
        raise asyncio.CancelledError  # an SDK task group, not a caller

    monkeypatch.setattr(stream_relay, "push_sse_event", _push)
    monkeypatch.setattr(stream_relay, "mark_inactive", _inactive)
    monkeypatch.setattr(stream_relay, "mark_active", _quiet)
    monkeypatch.setattr(stream_relay, "register_live_run", _quiet)
    monkeypatch.setattr(stream_relay, "unregister_live_run", _quiet)
    monkeypatch.setattr(_maf_mcp, "attach_mcp_tools", _inner)
    set_flag(monkeypatch, "*")
    RegistrySpy([row("probe-srv", org="org-native-maf-probe",
                     url="https://mcp.example.com/mcp")]).install(monkeypatch)
    with structlog.testing.capture_logs() as logs:
        events, _built = drive_native(
            "apis-config", "apps/agents/agent-apis-config", monkeypatch,
            ScriptedModel([text_turn("done")]), thread_id="thread-csy14-executor",
        )
    return events, order, logs


@pytest.mark.usefixtures("_a_tenant")
def test_a_cancel_from_inside_the_run_ends_it_with_a_retry(monkeypatch) -> None:
    """The run task has no cancel request, so the cancel is a fault. The run
    ends with ONE final event: a ``RUN_ERROR`` of code ``unknown``."""
    events, _order, logs = _inner_cancel_run(monkeypatch)
    final = [e for e in events if e.get("type") in _ENDS]
    assert [(e["type"], e.get("code")) for e in final] == [("RUN_ERROR", "unknown")], events
    assert [e for e in logs if e["event"] == "executor.inner_cancel"], logs


@pytest.mark.usefixtures("_a_tenant")
def test_the_run_error_lands_before_the_active_flag_clears(monkeypatch) -> None:
    """P2-b. A subscriber that reads the flag as inactive drains once and
    stops. So the ``RUN_ERROR`` is in the stream before the executor clears
    the active flag, as ``RUN_FINISHED`` is."""
    _run_events, order, _logs = _inner_cancel_run(monkeypatch)
    assert "push:RUN_ERROR" in order and "inactive" in order, order
    assert order.index("push:RUN_ERROR") < order.index("inactive"), order


@pytest.mark.usefixtures("_a_tenant")
def test_a_stop_of_the_run_task_still_goes_up(monkeypatch) -> None:
    """A Stop, a new run and a park each cancel the run task, so the task has
    a cancel request. The executor lets that cancel go up, and it yields no
    ``RUN_ERROR``. The Stop path sends its own end."""
    order: list[str] = []
    with pytest.raises(asyncio.CancelledError):
        _inner_cancel_run(monkeypatch, stop=True, order=order)
    assert "push:RUN_ERROR" not in order, order
