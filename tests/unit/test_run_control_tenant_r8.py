"""Task 4831 — a member of org B cannot control a live run of org A (R8).

The room check answers "a thread with no ``chat_session`` row is the
caller's own" (``rooms._unsaved_thread``). Under FORCE RLS, migration 222's
``chat_session_exists`` tells a row of another org from no row, so a SAVED
thread of org A is refused. But a run can be live on a thread that has no
row anywhere: an automation run, a ``/copilot/chat`` run, a run before its
first fold. The run keys of ``stream_relay`` are keyed by thread id only. So
before this fix, a member of org B who knew the thread id reached
``cancel_run`` on org A's run, and could steer it or answer its question.

The rule (``projects_ai_chat.md`` §21.19): the fallback "no row is yours"
holds only for a thread with no live run, or for a live run whose run record
(``run_liveness``) names the caller's org. Else the control routes answer
404, the answer of a session of another tenant, and they act on nothing.

This suite runs the REAL room check as the NOSUPERUSER NOBYPASSRLS app role
on the H3 rehearsal catalog, and a REAL detached run on the fake Redis of
``test_chat_deploy_recovery``.

Run::

    ~/lanes/r8run timeout 540 uv run pytest tests/unit/test_run_control_tenant_r8.py -q
"""
from __future__ import annotations

import asyncio
import uuid

import pytest

pytest.importorskip("sqlalchemy")
stream_relay = pytest.importorskip("orchestrator.stream_relay")

from fastapi import HTTPException  # noqa: E402
from sqlalchemy import text  # noqa: E402

# Resolved by name as fixtures, so ruff sees them as unused (F401) and the
# test signatures as redefinitions (F811). The imports are load-bearing.
from tests.unit.test_chat_deploy_recovery import fake_redis  # noqa: E402, F401
from tests.unit.test_chat_write_under_rls import (  # noqa: E402, F401
    _ALICE,
    _BOB,
    _CAROL,
    _user,
    graph_as_app,
    members,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: E402, F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


def _tid() -> str:
    return f"rc4831-{uuid.uuid4().hex[:12]}"


async def _start_run(tid: str, org: str) -> asyncio.Task:
    """A real detached run of *org* that waits until it is cancelled."""

    async def _gen():
        yield 'data: {"type": "RUN_STARTED"}\n\n'
        await asyncio.Event().wait()
        yield 'data: {"type": "RUN_FINISHED"}\n\n'  # pragma: no cover

    return await stream_relay.start_detached(
        tid, _gen(), tee=True, actor=_ALICE, source="workflow",
        organization_id=org, record={"runId": f"run-{tid}"},
    )


def _assert_the_guards_404(exc: HTTPException) -> None:
    """The 404 of ``rooms.refuse_run_of_another_org``, and no other 404.

    A route can answer 404 later for its own reason (``supersede_rows``: "The
    message to edit is not in this conversation."). Only the guard's own
    answer proves that the guard refused before the route acted.
    """
    assert (exc.status_code, exc.detail) == (404, "Session not found"), (
        exc.status_code, exc.detail,
    )


@pytest.fixture
def cancel_calls(monkeypatch):
    """Each thread id that reached ``stream_relay.cancel_run``."""
    calls: list[str] = []
    real = stream_relay.cancel_run

    async def _spy(thread_id, *a, **kw):
        calls.append(thread_id)
        return await real(thread_id, *a, **kw)

    monkeypatch.setattr(stream_relay, "cancel_run", _spy)
    return calls


def _no_row(promoted, tid: str) -> None:  # noqa: F811
    with promoted.admin_engine.connect() as c:
        n = c.execute(text("SELECT count(*) FROM chat_session WHERE id = :s"),
                      {"s": tid}).scalar_one()
    assert n == 0, f"a chat_session row exists for {tid}"


def test_org_b_cannot_stop_a_live_run_of_org_a(graph_as_app, fake_redis, cancel_calls):  # noqa: F811
    """🔴 The defect. Carol (org B) stops Alice's run (org A): 404, and the
    run, its flag and its record stay as they were."""
    from gateway.routes.agent import cancel_agent_run
    from orchestrator.run_liveness import INSTANCE_ID, instance_runs_key

    a, b = graph_as_app.org_a, graph_as_app.org_b
    tid = _tid()

    async def _go():
        task = await _start_run(tid, a)
        record_before = await fake_redis.hget(instance_runs_key(INSTANCE_ID), tid)
        try:
            outcome: object = await cancel_agent_run(tid, user=_user(_CAROL, b))
        except HTTPException as exc:
            outcome = exc
        await asyncio.sleep(0)
        state = (
            task.done(),
            await stream_relay.is_active(tid),
            await fake_redis.hget(instance_runs_key(INSTANCE_ID), tid),
            record_before,
        )
        task.cancel()
        return outcome, state

    outcome, (done, active, record_after, record_before) = asyncio.run(_go())
    assert cancel_calls == [], f"org B reached cancel_run: {outcome!r}"
    assert isinstance(outcome, HTTPException), f"org B got {outcome!r}"
    _assert_the_guards_404(outcome)
    assert done is False
    assert active is True
    assert record_after == record_before and record_before is not None
    _no_row(graph_as_app, tid)


def test_a_member_of_the_runs_org_still_stops_it(graph_as_app, fake_redis, cancel_calls):  # noqa: F811
    from gateway.routes.agent import cancel_agent_run

    a = graph_as_app.org_a
    tid = _tid()

    async def _go():
        task = await _start_run(tid, a)
        answer = await cancel_agent_run(tid, user=_user(_BOB, a))
        return answer, task.done(), await stream_relay.is_active(tid)

    answer, done, active = asyncio.run(_go())
    assert answer == {"ok": True, "cancelled": True, "threadId": tid}
    assert cancel_calls == [tid]
    assert done is True
    assert active is False


def test_a_thread_with_no_run_and_no_row_answers_as_before(
    graph_as_app, fake_redis, cancel_calls,  # noqa: F811
):
    from gateway.routes.agent import cancel_agent_run

    tid = _tid()
    answer = asyncio.run(cancel_agent_run(tid, user=_user(_CAROL, graph_as_app.org_b)))
    assert answer == {"ok": True, "cancelled": False, "threadId": tid}
    assert cancel_calls == [tid]


def test_org_b_cannot_answer_a_question_of_org_a(graph_as_app, fake_redis):  # noqa: F811
    """``/respond-input`` acts on a live run too: 404 before any delivery."""
    from gateway.routes.agent import UserInputResponseRequest, respond_user_input

    a, b = graph_as_app.org_a, graph_as_app.org_b
    tid = _tid()

    async def _go():
        task = await _start_run(tid, a)
        req = UserInputResponseRequest(
            request_id="req-1", answer="yes", thread_id=tid,
        )
        with pytest.raises(HTTPException) as refused:
            await respond_user_input(req, user=_user(_CAROL, b))
        task.cancel()
        return refused.value

    refused = asyncio.run(_go())
    _assert_the_guards_404(refused)
    published = [c for c, _m in fake_redis.published]
    assert published == [], published


def test_org_b_cannot_start_a_run_on_a_live_thread_of_org_a(graph_as_app, fake_redis):  # noqa: F811
    """``/agent/run`` and ``/agent/run/async`` (``_guard_run_thread``): 404,
    no row minted for org B, and no 409 that names org A's member."""
    from gateway.routes.agent import _guard_run_thread

    a, b = graph_as_app.org_a, graph_as_app.org_b
    tid = _tid()

    async def _go():
        task = await _start_run(tid, a)
        with pytest.raises(HTTPException) as refused:
            await _guard_run_thread(_user(_CAROL, b), tid, "orchestrator")
        alive = not task.done()
        task.cancel()
        return refused.value, alive

    refused, alive = asyncio.run(_go())
    _assert_the_guards_404(refused)
    assert _ALICE not in str(refused.detail)
    assert alive is True
    _no_row(graph_as_app, tid)


@pytest.mark.parametrize("actor_key", ["expired", "present"])
def test_org_b_cannot_supersede_on_a_live_run_of_org_a(graph_as_app, fake_redis, actor_key):  # noqa: F811
    """``POST /chat/sessions/{id}/supersede``, the fifth door. An edit stops
    the run it replaces (``settle_active_run``).

    * ``expired``: ``cc:runactor`` lives one hour and nothing refreshes it.
      With no actor, the edit used to stop org A's run.
    * ``present``: the edit used to answer 409 with the name of A's member.
    """
    from gateway.routes.chat import SupersedeRequest, supersede_message

    a, b = graph_as_app.org_a, graph_as_app.org_b
    tid = _tid()

    async def _go():
        task = await _start_run(tid, a)
        if actor_key == "expired":
            await fake_redis.delete(stream_relay._run_actor_key(tid))
        try:
            outcome: object = await supersede_message(
                tid, SupersedeRequest(superseded_id="u-1"), user=_user(_CAROL, b),
            )
        except HTTPException as exc:
            outcome = exc
        await asyncio.sleep(0)
        alive = not task.done()
        task.cancel()
        return outcome, alive

    outcome, alive = asyncio.run(_go())
    assert alive, f"org B stopped org A's run: {outcome!r}"
    assert isinstance(outcome, HTTPException), f"org B got {outcome!r}"
    _assert_the_guards_404(outcome)
    assert _ALICE not in str(outcome.detail)
    _no_row(graph_as_app, tid)
