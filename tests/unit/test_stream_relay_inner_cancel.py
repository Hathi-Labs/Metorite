"""CSY-14 (task 5297): a run that a cancel from inside ends still ends its stream.

Spec: ``project-docs/specs/chat_connected_systems.md`` §3.6 and §8.2 row CSY-14.

Run e9f5c7c1 (2026-12-04) ended in a ``CancelledError`` that no Stop sent.
The detached drain of ``stream_relay`` took every cancel for a Stop or a new
run, and sent no terminal event. The chat waited 30 s, then dropped. Now the
drain ends such a run with a ``RUN_ERROR`` of code ``unknown``, which offers
Retry. A Stop, a new run and a park keep their own end, and the drain adds
nothing to them.

Hermetic: no SQL changes, so no database (R8 does not apply).
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

stream_relay = pytest.importorskip("orchestrator.stream_relay")
run_liveness = pytest.importorskip("orchestrator.run_liveness")
steer = pytest.importorskip("orchestrator.steer")

from tests.unit.test_chat_deploy_recovery import (  # noqa: E402
    fake_redis,  # noqa: F401 — a fixture, used by name
)

_ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaa05297"
_TID = "t-csy14-5297"


@pytest.fixture
def relay(fake_redis, monkeypatch):  # noqa: F811
    """The shared fake Redis, with ``XREVRANGE``, no heartbeat loop, and a
    verdict that reads ``idle``."""

    async def _xrevrange(key: str, max: str = "+", min: str = "-",
                         count: int | None = None) -> list[Any]:
        entries = list(reversed(fake_redis.store.get(key) or []))
        return entries[:count] if count else entries

    async def _idle(_tid: str, _org: Any) -> str:
        return run_liveness.RUN_IDLE

    fake_redis.xrevrange = _xrevrange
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
    entries = relay.store.get(stream_relay._stream_key(_TID)) or []
    return [json.loads(fields["event"]) for _eid, fields in entries]


def _ends(relay: Any) -> list[dict[str, Any]]:
    return [e for e in _events(relay) if e.get("type") in ("RUN_FINISHED", "RUN_ERROR")]


async def _start(gen: Any) -> asyncio.Task:
    return await stream_relay.start_detached(
        _TID, gen, tee=True, actor="alice@a.test", source="chat",
        organization_id=_ORG, record={"runId": "run-csy14"},
    )


async def _end_of(task: asyncio.Task) -> None:
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 30)


async def test_a_cancel_from_inside_the_run_ends_it_with_a_retry(relay) -> None:
    """No Stop and no new run: the run ends with ONE ``RUN_ERROR`` of code
    ``unknown``, which the chat shows with Retry."""

    async def _gen():
        yield 'data: {"type": "RUN_STARTED", "runId": "run-csy14"}\n\n'
        raise asyncio.CancelledError  # an SDK task group, not a caller

    await _end_of(await _start(_gen()))
    ends = _ends(relay)
    assert [(e["type"], e.get("code")) for e in ends] == [("RUN_ERROR", "unknown")], ends
    assert ends[0]["runId"] == "run-csy14"


async def test_a_park_keeps_its_own_end(relay) -> None:
    """A park pushes ``RUN_FINISHED`` with ``parked`` and then raises a cancel
    that no caller sent. The drain adds nothing after the park."""

    async def _gen():
        yield 'data: {"type": "RUN_STARTED", "runId": "run-csy14"}\n\n'
        await stream_relay.push_event(_TID, {
            "type": "RUN_FINISHED", "threadId": _TID, "parked": True,
        }, organization_id=_ORG)
        raise asyncio.CancelledError

    await _end_of(await _start(_gen()))
    assert [(e["type"], e.get("parked")) for e in _ends(relay)] == [("RUN_FINISHED", True)]


async def test_a_stop_adds_no_error(relay) -> None:
    """A Stop cancels the task of the run. That is a cancel request, so the
    drain sends no ``RUN_ERROR``. The Stop path sends its own end."""
    started = asyncio.Event()

    async def _gen():
        yield 'data: {"type": "RUN_STARTED", "runId": "run-csy14"}\n\n'
        started.set()
        await asyncio.Event().wait()

    task = await _start(_gen())
    await asyncio.wait_for(started.wait(), 30)
    task.cancel()
    await _end_of(task)
    assert _ends(relay) == []
