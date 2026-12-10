"""Regression tests: blocking HITL (ask_questions / request_confirmation) works
on BOTH the GitHub-Copilot SDK path and the native-MAF path.

Bug (2026-07-03, startup-guru): multi-question ``ask_questions`` on a Copilot
agent did not block — the card looped and never accepted input, while
single-question ``ask_user`` (SDK-native) worked. Root cause: the tool's
blocking paths keyed off ``_stream_relay_thread_id`` / ``_active_elicitation_request_id``
ContextVars, which the Copilot SDK RESETS when it dispatches a tool from its
JSON-RPC read thread (run_coroutine_threadsafe → fresh context). On native MAF
the ContextVar is visible so it blocked; on Copilot it wasn't so it fell through
to the non-blocking path. The SAME bug affected ``request_confirmation`` (the
send-email safety gate) — worse, it silently denied without showing the card.

Fix: ``executor.resolve_relay_thread_id()`` resolves the thread_id from a
thread-hop-surviving source with the ContextVar as the first choice — so the
Redis-relay blocking path (Path C) engages for BOTH runtimes. That source was a
process-global dict until H-201 (§21.16). It is now the run's own artifact
context, which ``carry_run_context`` carries into the Copilot SDK callbacks.
"""
from __future__ import annotations

import asyncio

import orchestrator.executor as ex
from acb_skills.write_artifact import (
    derive_artifact_context,
)


def _clear_relay_state() -> None:
    ex._stream_relay_thread_id.set(None)
    derive_artifact_context(session_id=None)
    ex._RUN_QUEUES.clear()


# ---------------------------------------------------------------------------
# resolve_relay_thread_id — the cross-runtime resolver
# ---------------------------------------------------------------------------

def test_maf_path_uses_contextvar() -> None:
    """Native-MAF: the ContextVar is visible → used directly (first choice)."""
    _clear_relay_state()
    ex._stream_relay_thread_id.set("thread-maf")
    try:
        assert ex.resolve_relay_thread_id() == "thread-maf"
    finally:
        _clear_relay_state()


def test_copilot_path_survives_thread_hop_via_run_context() -> None:
    """Copilot SDK: the ContextVar was RESET by the thread hop (None), but the
    run artifact context still carries session_id → the resolver finds the thread.

    This is the core of the fix — the case that used to return None and break
    blocking on Copilot agents."""
    _clear_relay_state()
    # Simulate the thread hop: ContextVar reset to None...
    ex._stream_relay_thread_id.set(None)
    # ...but carry_run_context gave the tool the run artifact context.
    derive_artifact_context(session_id="thread-copilot")
    try:
        assert ex.resolve_relay_thread_id() == "thread-copilot"
    finally:
        _clear_relay_state()


def test_contextvar_wins_over_run_context() -> None:
    """When both are set (native MAF with a stale dict), the live ContextVar wins."""
    _clear_relay_state()
    ex._stream_relay_thread_id.set("thread-live")
    derive_artifact_context(session_id="thread-stale")
    try:
        assert ex.resolve_relay_thread_id() == "thread-live"
    finally:
        _clear_relay_state()


def test_no_context_never_guesses_the_single_active_run() -> None:
    """No ContextVar and no run context, and one run live → ``None``.

    H-201 (§21.16): the old third step answered "the single live run" for a
    frame with no run. That frame's HITL card then parked in another run's
    thread. It fails closed now.
    """
    _clear_relay_state()
    ex._RUN_QUEUES["only-thread"] = asyncio.Queue()
    try:
        assert ex.resolve_relay_thread_id() is None
    finally:
        _clear_relay_state()


def test_returns_none_when_nothing_resolvable() -> None:
    _clear_relay_state()
    assert ex.resolve_relay_thread_id() is None


# ---------------------------------------------------------------------------
# ask_questions / request_confirmation actually BLOCK on the Copilot path
# ---------------------------------------------------------------------------

def test_ask_questions_blocks_on_copilot_thread_hop(monkeypatch) -> None:
    """With ONLY the module-dict thread_id set (Copilot thread-hop simulation),
    ask_questions parks on a Future and returns the user's answer — it does NOT
    fall through to the non-blocking 'Questions displayed… waiting' string."""
    import acb_skills.ask_tools as at

    _clear_relay_state()
    ex._stream_relay_thread_id.set(None)          # thread hop reset it
    derive_artifact_context(session_id="t-copilot-aq")

    pushed: list[str] = []

    async def _fake_push(tid: str, line: str) -> None:
        pushed.append(line)

    monkeypatch.setattr(ex, "_push_sse_to_stream", _fake_push)

    async def _run() -> str:
        task = asyncio.create_task(at.ask_questions(
            '{"questions":[{"header":"Region","question":"Which region?",'
            '"options":[{"label":"Delhi"},{"label":"Mumbai"}]}]}'
        ))
        # Let the tool reach the blocking wait + push the card.
        for _ in range(40):
            await asyncio.sleep(0.02)
            if pushed:
                break
        assert pushed, "ask_questions should have pushed an elicitation card"
        # Extract the request_id it parked on, then resolve it like the frontend.
        import json
        payload = json.loads(pushed[0].removeprefix("data: ").strip())
        rid = payload["value"]["request_id"]
        # H-201: the request is owned by the thread its card went to, even
        # across the Copilot thread hop, and only that thread may answer it.
        assert ex._pending_user_input.owner_of(rid) == "t-copilot-aq"
        assert ex.resolve_user_input(rid, "Delhi", was_freeform=False,
                                     thread_id="another-thread") is False
        assert ex.resolve_user_input(rid, "Delhi", was_freeform=False,
                                     thread_id="t-copilot-aq") is True
        return await asyncio.wait_for(task, timeout=5)

    result = asyncio.run(_run())
    _clear_relay_state()
    assert "Delhi" in result
    assert "waiting" not in result.lower(), "must block, not return the non-blocking string"


def test_request_confirmation_blocks_on_copilot_thread_hop(monkeypatch) -> None:
    """request_confirmation (the send-email safety gate) must show the card and
    block on the Copilot path — not silently fall through to the deny default."""
    import acb_skills.ask_tools as at

    _clear_relay_state()
    ex._stream_relay_thread_id.set(None)
    derive_artifact_context(session_id="t-copilot-rc")

    pushed: list[str] = []

    async def _fake_push(tid: str, line: str) -> None:
        pushed.append(line)

    monkeypatch.setattr(ex, "_push_sse_to_stream", _fake_push)

    async def _run() -> bool:
        task = asyncio.create_task(at.request_confirmation("Send this email?", "To a@b.com"))
        for _ in range(40):
            await asyncio.sleep(0.02)
            if pushed:
                break
        assert pushed, "request_confirmation should have pushed a card (not silently denied)"
        import json
        payload = json.loads(pushed[0].removeprefix("data: ").strip())
        rid = payload["value"]["request_id"]
        # H-201: the request is owned by the thread its card went to, even
        # across the Copilot thread hop, and only that thread may answer it.
        assert ex._pending_user_input.owner_of(rid) == "t-copilot-rc"
        assert ex.resolve_user_input(rid, "APPROVE", was_freeform=False,
                                     thread_id="another-thread") is False
        assert ex.resolve_user_input(rid, "APPROVE", was_freeform=False,
                                     thread_id="t-copilot-rc") is True
        return await asyncio.wait_for(task, timeout=5)

    approved = asyncio.run(_run())
    _clear_relay_state()
    assert approved is True, "user approved via the card → must return True, not the deny default"


# ---------------------------------------------------------------------------
# MT-1e slice 2b-2b (task 4923): the native ask_user card from an EMPTY context
# ---------------------------------------------------------------------------
#
# The Copilot SDK calls ``on_user_input_request`` from its JSON-RPC reader
# thread (``run_coroutine_threadsafe``), so the handler runs in an empty
# context. Since slice 2b-2b a relay write with no org writes nothing. The
# card then never reached the member, and the run waited an hour. These tests
# run the REAL handler and the REAL ``_push_sse_to_stream`` that way, with a
# recording ``push_sse_event`` and ``touch_active`` that assert the org.

_HITL_ORG = "0b2b2b2b-4923-4923-8923-00000000a5c0"


def _recording_relay(monkeypatch) -> list[tuple[str, str, str | None]]:
    from orchestrator import stream_relay

    calls: list[tuple[str, str, str | None]] = []

    async def _push(tid: str, line: str, *, organization_id: str | None) -> str:
        calls.append(("push", tid, organization_id))
        return "1-0"

    async def _touch(tid: str, *, organization_id: str | None) -> None:
        calls.append(("touch", tid, organization_id))

    monkeypatch.setattr(stream_relay, "push_sse_event", _push)
    monkeypatch.setattr(stream_relay, "touch_active", _touch)
    return calls


def test_the_native_ask_user_card_reaches_the_stream_from_an_empty_context(monkeypatch) -> None:
    """The handler is built on the run's frame, as ``run_agent_stream``
    builds it. The SDK then calls it from a plain thread with
    ``run_coroutine_threadsafe``. The card goes to the stream of the run's
    org, and the answer comes back. Red when the push reads the org from the
    empty context alone."""
    import contextvars
    import threading

    tid = "t-native-ask-4923"
    calls = _recording_relay(monkeypatch)
    monkeypatch.setitem(ex._RUN_ORG, tid, _HITL_ORG)

    async def _run() -> dict:
        ex._stream_relay_thread_id.set(tid)  # the run's own frame
        handler = ex._make_user_input_handler(tid)
        ex._stream_relay_thread_id.set(None)
        loop = asyncio.get_running_loop()
        box: dict = {}

        def _sdk_reader_thread() -> None:
            # A plain thread, like the SDK's JSON-RPC reader: empty context.
            assert contextvars.copy_context().get(ex._stream_relay_thread_id) is None
            box["fut"] = asyncio.run_coroutine_threadsafe(
                handler({"question": "Which project?", "choices": ["A", "B"]},
                        {"session_id": "s"}),
                loop,
            )

        threading.Thread(target=_sdk_reader_thread).start()
        for _ in range(200):
            await asyncio.sleep(0.01)
            if calls:
                break
        rid = next(iter(ex._pending_user_input))
        assert ex.resolve_user_input(rid, "A", was_freeform=False, thread_id=tid) is True
        return await asyncio.wrap_future(box["fut"])

    result = asyncio.run(_run())
    assert result == {"answer": "A", "wasFreeform": False}
    assert calls and calls[0] == ("push", tid, _HITL_ORG), calls
    assert ex._pending_user_input == {}


def test_the_wait_heartbeat_names_the_run_org_from_an_empty_context(monkeypatch) -> None:
    """``wait_user_future`` in an empty context, as the SDK handler runs it:
    each slice touches the flag of the run's org, read from the run's own
    record of the thread. Red when the heartbeat reads the empty context."""
    import contextvars

    tid = "t-native-wait-4923"
    calls = _recording_relay(monkeypatch)
    monkeypatch.setitem(ex._RUN_ORG, tid, _HITL_ORG)

    async def _wait() -> None:
        import contextlib

        fut = asyncio.get_running_loop().create_future()
        with contextlib.suppress(TimeoutError):
            await ex.wait_user_future(fut, 0.08, thread_id=tid, slice_seconds=0.02)

    async def _run() -> None:
        await asyncio.get_running_loop().create_task(_wait(), context=contextvars.Context())

    asyncio.run(_run())
    touches = [c for c in calls if c[0] == "touch"]
    assert touches, calls
    assert all(org == _HITL_ORG for _k, _t, org in touches), touches
