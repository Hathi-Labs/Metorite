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
import contextlib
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
            await stream_relay.is_active(tid, organization_id=a),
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


def test_org_b_stop_leaves_the_holder_of_org_a(graph_as_app, fake_redis):  # noqa: F811
    """MT-1e slice 2b-2b (task 4923), row B3, with NO forced verdict. After
    the cutover org B reads none of A's run keys. A Stop of org B, at the
    route and at ``cancel_run`` itself, is refused by the holder of design
    G: it returns False, writes no Stop mark, and leaves A's holder, A's
    flag and A's task. Red when the holder stops deciding, because the Stop
    then reaches ``mark_inactive``, which deletes A's holder."""
    from gateway.routes.agent import cancel_agent_run
    from orchestrator.run_liveness import INSTANCE_ID, run_owner_key

    a, b = graph_as_app.org_a, graph_as_app.org_b
    tid = _tid()

    async def _go():
        task = await _start_run(tid, a)
        with contextlib.suppress(HTTPException):
            await cancel_agent_run(tid, user=_user(_CAROL, b))
        direct = await stream_relay.cancel_run(tid, organization_id=b)
        await asyncio.sleep(0)
        state = (
            direct, task.done(),
            await fake_redis.get(run_owner_key(tid)),
            await stream_relay.is_active(tid, organization_id=a),
            [k for k in fake_redis.store if "steer-stopped" in k],
        )
        task.cancel()
        return state

    direct, done, holder, active, marks = asyncio.run(_go())
    assert direct is False, "a Stop of org B stopped the run of org A"
    assert done is False
    assert holder == INSTANCE_ID, "a Stop of org B removed the holder of org A"
    assert active is True
    assert marks == [], "a refused Stop wrote a Stop mark"
    _no_row(graph_as_app, tid)


def test_a_member_of_the_runs_org_still_stops_it(graph_as_app, fake_redis, cancel_calls):  # noqa: F811
    from gateway.routes.agent import cancel_agent_run

    a = graph_as_app.org_a
    tid = _tid()

    async def _go():
        task = await _start_run(tid, a)
        answer = await cancel_agent_run(tid, user=_user(_BOB, a))
        return answer, task.done(), await stream_relay.is_active(tid, organization_id=a)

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
            # MT-1e slice 2b-2b: the actor key of the run's org.
            await fake_redis.delete(f"cc:{a}:runactor:{tid}")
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


# ---------------------------------------------------------------------------
# Task 4838: the reconnect route is a READ door on the same thread
# ---------------------------------------------------------------------------
#
# ``GET /agent/run/{thread_id}/reconnect`` replays the relay stream. Before
# MT-1e slice 2b-2b, ``cc:stream:<thread>`` carried no tenant, and it lived
# ``STREAM_TTL_SECONDS`` after the run ended, when no run record and no
# live-run entry was left. Before task 4838, a member of org B who knew the
# thread id read org A's transcript, during the run and for an hour after it.
# Since slice 2b-2b (task 4923) the stream is ``cc:<org>:stream:<thread>``:
# org B reads its own stream, and a live run of org A answers 404.

_SECRET = "the-plan-of-org-a"


async def _start_run_that_ends(tid: str, org: str) -> tuple[asyncio.Task, asyncio.Event]:
    """A real detached run of *org*. It writes two events, then waits until
    the caller sets the event that it returns, and then it ends."""
    done = asyncio.Event()

    async def _gen():
        yield f'data: {{"type": "RUN_STARTED", "runId": "run-{tid}"}}\n\n'
        yield (
            'data: {"type": "TEXT_MESSAGE_CONTENT", "messageId": "m1", '
            f'"delta": "{_SECRET}"}}\n\n'
        )
        await done.wait()
        yield f'data: {{"type": "RUN_FINISHED", "runId": "run-{tid}"}}\n\n'

    task = await stream_relay.start_detached(
        tid, _gen(), tee=True, actor=_ALICE, source="workflow",
        organization_id=org, record={"runId": f"run-{tid}"},
    )
    # Let the drain task push the two events.
    for _ in range(50):
        if len(await stream_relay.replay_events(tid, since_id="0-0", organization_id=org)) >= 2:
            break
        await asyncio.sleep(0.01)
    return task, done


async def _end(task: asyncio.Task, done: asyncio.Event) -> None:
    done.set()
    await asyncio.wait_for(task, timeout=5)


async def _reconnect(tid: str, user, *, read_for: float = 0.3) -> tuple[int, list[str]]:
    """The answer of the reconnect route: its status, and each SSE line that
    it sends within *read_for* seconds. A live run holds the stream open, so
    the read stops at the deadline."""
    from gateway.routes.agent import reconnect_agent_stream

    try:
        resp = await reconnect_agent_stream(tid, since="0-0", user=user)
    except HTTPException as exc:
        return exc.status_code, [str(exc.detail)]
    lines: list[str] = []
    it = resp.body_iterator.__aiter__()
    loop = asyncio.get_running_loop()
    deadline = loop.time() + read_for
    try:
        while True:
            left = deadline - loop.time()
            if left <= 0:
                break
            try:
                line = await asyncio.wait_for(it.__anext__(), timeout=left)
            except (TimeoutError, StopAsyncIteration):
                break
            lines.append(line if isinstance(line, str) else line.decode())
    finally:
        aclose = getattr(it, "aclose", None)
        if aclose is not None:
            with contextlib.suppress(BaseException):
                await aclose()
    return resp.status_code, lines


def _leaks(lines: list[str]) -> bool:
    return any(_SECRET in ln for ln in lines)


def test_org_b_cannot_read_a_live_run_of_org_a(graph_as_app, fake_redis):  # noqa: F811
    """🔴 The defect, during the run. Carol (org B) reconnects to the thread
    of Alice's live run (org A): 404 "Session not found", and no event."""
    a, b = graph_as_app.org_a, graph_as_app.org_b
    tid = _tid()

    async def _go():
        task, done = await _start_run_that_ends(tid, a)
        try:
            return await _reconnect(tid, _user(_CAROL, b))
        finally:
            await _end(task, done)

    status, lines = asyncio.run(_go())
    assert not _leaks(lines), f"org B read org A's live run: {status} {lines}"
    assert (status, lines) == (404, ["Session not found"]), (status, lines)
    _no_row(graph_as_app, tid)


def test_org_b_cannot_read_a_run_of_org_a_after_it_ends(graph_as_app, fake_redis):  # noqa: F811
    """🔴 The defect, after the run. The run record and the live-run entry
    are gone, and A's stream stays for an hour. Since slice 2b-2b (task 4923)
    org B reads its OWN stream of the thread, which no run of B wrote. So
    the read check answers ``idle``, and the route sends the end frame only:
    no event of A (rows B4 and B5). Red when the read reaches A's stream."""
    from orchestrator.run_liveness import INSTANCE_ID, instance_runs_key

    a, b = graph_as_app.org_a, graph_as_app.org_b
    tid = _tid()

    async def _go():
        task, done = await _start_run_that_ends(tid, a)
        await _end(task, done)
        gone = (
            not await stream_relay.is_active(tid, organization_id=a),
            await fake_redis.hget(instance_runs_key(INSTANCE_ID), tid) is None,
            await stream_relay.stream_exists(tid, organization_id=a),
        )
        return gone, await _reconnect(tid, _user(_CAROL, b))

    (idle, no_record, stream_left), (status, lines) = asyncio.run(_go())
    assert (idle, no_record, stream_left) == (True, True, True)
    assert not _leaks(lines), f"org B read org A's ended run: {status} {lines}"
    assert status == 200, (status, lines)
    assert len(lines) == 1 and '"RUN_FINISHED"' in lines[0], lines
    _no_row(graph_as_app, tid)


def test_a_member_of_the_runs_org_still_reads_it(graph_as_app, fake_redis):  # noqa: F811
    """Bob (org A) reconnects during the run and after it: 200 with the
    events of the run, as before."""
    a = graph_as_app.org_a
    tid = _tid()

    async def _go():
        task, done = await _start_run_that_ends(tid, a)
        during = await _reconnect(tid, _user(_BOB, a))
        await _end(task, done)
        after = await _reconnect(tid, _user(_BOB, a))
        return during, after

    (s1, during), (s2, after) = asyncio.run(_go())
    assert s1 == 200 and _leaks(during), (s1, during)
    assert s2 == 200 and _leaks(after), (s2, after)
    assert '"RUN_FINISHED"' in after[-1], after


def test_a_thread_with_no_stream_reconnects_as_before(graph_as_app, fake_redis):  # noqa: F811
    """No run and no stream: the end frame only, for any member."""
    tid = _tid()
    for user in (_user(_CAROL, graph_as_app.org_b), _user(_BOB, graph_as_app.org_a)):
        status, lines = asyncio.run(_reconnect(tid, user))
        assert status == 200, (status, lines)
        assert len(lines) == 1 and '"RUN_FINISHED"' in lines[0], lines
        assert '"withheld"' not in lines[0], lines


def test_a_stream_with_no_org_mark_is_read_by_its_own_org_only(graph_as_app, fake_redis):  # noqa: F811
    """MT-1e slice 2b-2b (task 4923): the read check reads no org mark. A
    stream of org A with no mark is read by org A (its own key), and org B
    reads nothing. A stream of the raw shape from before the cutover is read
    by no org (no dual read). Red when the mark read comes back, or when a
    reader falls back to the raw key."""
    import json as _json

    a, b = graph_as_app.org_a, graph_as_app.org_b
    tid, old = _tid(), _tid()

    async def _go():
        await stream_relay.push_event(tid, {"type": "RUN_STARTED", "runId": "old"}, organization_id=a)
        await stream_relay.push_event(tid, {"type": "TEXT_MESSAGE_CONTENT", "delta": _SECRET}, organization_id=a)
        await fake_redis.xadd(f"cc:stream:{old}", {"event": _json.dumps(
            {"type": "TEXT_MESSAGE_CONTENT", "delta": _SECRET})})
        return (
            await _reconnect(tid, _user(_BOB, a)),
            await _reconnect(tid, _user(_CAROL, b)),
            [await _reconnect(old, _user(u, o)) for u, o in ((_BOB, a), (_CAROL, b))],
        )

    (s_a, own), (s_b, other), olds = asyncio.run(_go())
    assert s_a == 200 and _leaks(own), (s_a, own)
    assert s_b == 200 and not _leaks(other), (s_b, other)
    assert len(other) == 1 and '"RUN_FINISHED"' in other[0], other
    for status, lines in olds:
        assert status == 200 and not _leaks(lines), (status, lines)


# ---------------------------------------------------------------------------
# Task 4838, review P1: the replay holds to the verdict of the check
# ---------------------------------------------------------------------------
#
# The guard checks the stream once, before the response. The replay reads
# later. A run that starts, or resets the stream, after the check must not
# reach the reader.

_SECRET_B = "the-plan-of-org-b"


async def _open(tid: str, user):
    """The reconnect route up to its response: the guard has run, and the
    replay has not read anything yet."""
    from gateway.routes.agent import reconnect_agent_stream

    return await reconnect_agent_stream(tid, since="0-0", user=user)


async def _read(resp, *, read_for: float = 0.3) -> list[str]:
    lines: list[str] = []
    it = resp.body_iterator.__aiter__()
    loop = asyncio.get_running_loop()
    deadline = loop.time() + read_for
    try:
        while (left := deadline - loop.time()) > 0:
            try:
                line = await asyncio.wait_for(it.__anext__(), timeout=left)
            except (TimeoutError, StopAsyncIteration):
                break
            lines.append(line if isinstance(line, str) else line.decode())
    finally:
        with contextlib.suppress(BaseException):
            await it.aclose()
    return lines


async def _start_run_of(tid: str, org: str, secret: str, *, actor=_ALICE):
    """A real detached run of *org* that writes *secret*, then waits."""
    done = asyncio.Event()

    async def _gen():
        yield f'data: {{"type": "RUN_STARTED", "runId": "run-{org[:4]}-{tid}"}}\n\n'
        yield f'data: {{"type": "TEXT_MESSAGE_CONTENT", "delta": "{secret}"}}\n\n'
        await done.wait()
        yield 'data: {"type": "RUN_FINISHED"}\n\n'

    task = await stream_relay.start_detached(
        tid, _gen(), tee=True, actor=actor, source="workflow",
        organization_id=org, record={"runId": f"run-{org[:4]}-{tid}"},
    )
    for _ in range(50):
        evs = await stream_relay.replay_events(tid, since_id="0-0", organization_id=org)
        if any(secret in str(e) for e in evs):
            break
        await asyncio.sleep(0.01)
    return task, done


def test_a_reconnect_that_passed_on_idle_reads_no_later_run(graph_as_app, fake_redis):  # noqa: F811
    """Carol (org B) opens a reconnect on a thread with no run and no
    stream: idle, it passes. Then Alice's run (org A) starts on the thread.
    Carol's open reconnect sends the end frame only, and no event of A."""
    a, b = graph_as_app.org_a, graph_as_app.org_b
    tid = _tid()

    async def _go():
        resp = await _open(tid, _user(_CAROL, b))
        task, done = await _start_run_of(tid, a, _SECRET)
        try:
            return await _read(resp)
        finally:
            done.set()
            await asyncio.wait_for(task, timeout=5)

    lines = asyncio.run(_go())
    assert not _leaks(lines), f"a reconnect that passed on idle read org A: {lines}"
    assert len(lines) == 1 and '"RUN_FINISHED"' in lines[0], lines
    _no_row(graph_as_app, tid)


def test_an_own_reconnect_stops_when_another_run_resets_the_stream(graph_as_app, fake_redis):  # noqa: F811
    """Org A's run ends. Bob (org A) opens a reconnect: own. Then a run of
    org B starts on the thread. Since slice 2b-2b it writes its own stream,
    ``cc:<B>:stream``, so Bob's open reconnect sends no event of org B."""
    a, b = graph_as_app.org_a, graph_as_app.org_b
    tid = _tid()

    async def _go():
        task, done = await _start_run_of(tid, a, _SECRET)
        done.set()
        await asyncio.wait_for(task, timeout=5)
        resp = await _open(tid, _user(_BOB, a))
        task_b, done_b = await _start_run_of(tid, b, _SECRET_B, actor=_CAROL)
        try:
            return await _read(resp)
        finally:
            done_b.set()
            await asyncio.wait_for(task_b, timeout=5)

    lines = asyncio.run(_go())
    assert not any(_SECRET_B in ln for ln in lines), f"org A read org B's run: {lines}"
    assert lines and '"RUN_FINISHED"' in lines[-1], lines


def test_an_own_live_tail_stops_when_another_run_resets_the_stream(
    graph_as_app, fake_redis, monkeypatch,  # noqa: F811
):
    """Bob (org A) follows Alice's live run. A run of org B with no actor
    starts on the thread (``start_detached`` fails open for no actor). Bob's
    reconnect sends no event of org B. Since MT-1e slice 2b-2b (task 4923)
    B's run writes ``cc:<B>:stream``, so its reset never touches A's stream,
    and Bob's tail reads A's stream only.

    Design G (task 4922, answer 70025e60) refuses that start in one process
    (``test_run_org_guard_design_g.py``). A start in a second process can
    still pass in the gap between its holder read and its holder write. The
    test turns the design G check off to stand for that start, so the read
    door is still fenced."""

    async def _second_process_in_the_gap(*_a, **_k):
        return None

    monkeypatch.setattr(
        stream_relay, "_refuse_start_over_another_org", _second_process_in_the_gap,
        raising=False,
    )
    a, b = graph_as_app.org_a, graph_as_app.org_b
    tid = _tid()

    async def _go():
        task, done = await _start_run_of(tid, a, _SECRET)
        resp = await _open(tid, _user(_BOB, a))
        reader = asyncio.ensure_future(_read(resp, read_for=1.0))
        for _ in range(50):  # Bob has read A's events and follows the tail
            await asyncio.sleep(0.01)
        task_b, done_b = await _start_run_of(tid, b, _SECRET_B, actor=None)
        lines = await reader
        done.set()
        done_b.set()
        with contextlib.suppress(BaseException):
            await asyncio.wait_for(task_b, timeout=5)
        return lines, task.done()

    lines, _a_done = asyncio.run(_go())
    assert _leaks(lines), f"Bob did not read his own run first: {lines}"
    assert not any(_SECRET_B in ln for ln in lines), f"org A read org B's run: {lines}"
