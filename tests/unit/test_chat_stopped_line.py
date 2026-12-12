"""Tasks 6228 and 6226: a reply with no answer text never saves empty.

Production, 2026-12-12 (run 275f221a): the model read mail, searched the web
and opened a page. The member pressed Stop, and the run end saved the reply
with ``chat_fold.persisted chars=0``. The chat showed an empty bubble, and the
member asked "Why did you stop?". A run whose card waited too long parked,
and its reply saved empty too (task 6226).

The rules, each with a test here (R7):

* A Stop of a run with no answer text ends the stream with ``Stopped.``, or
  ``Stopped after N steps.`` (``orchestrator.run_end_line``). The line only
  counts the steps, and names no kind. The line goes before the cancel's
  ``RUN_FINISHED`` and before the save.
* A run that lost the thread, or a push past the 2 s cap, sends no more events.
* A run with answer text, and a run that no Stop ended, get no line.
* A park with no answer text sends ``Waiting for your OK on the card
  above.`` where no late Approve goes on in the same reply. Where one can
  (RESUME-2b, case A), the park sends no line. The save adds it to the row
  only, and a resumed same-reply fold does not keep it.
* The cancel route logs ``source=`` from a closed list, else ``other``.

Mutations, each red, then restored:

* M1. ``stream_relay.start_detached`` drops the ``push_stopped_line`` call:
  ``test_a_stop_of_a_run_with_tool_steps_saves_the_stopped_line`` goes red.
* M2. ``run_end_line.has_answer_text`` always answers False:
  ``test_a_stopped_run_with_answer_text_is_unchanged`` goes red.
* M3. ``pending_ask.park`` drops the flag check:
  ``test_a_park_where_case_a_can_go_on_sends_no_line`` goes red.
* M4. ``chat_fold`` drops ``with_waiting_line``:
  ``test_the_save_of_a_case_a_park_adds_the_waiting_line`` goes red.

* M5. ``run_end_line._push_line`` drops the ``may_push`` check:
  ``test_a_run_that_lost_the_thread_during_the_push_sends_nothing_more``
  goes red.

Run::

    uv run pytest tests/unit/test_chat_stopped_line.py -q
"""
# The fixtures imported by name below are redefined as test arguments (F811).
# ruff: noqa: F811
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

stream_relay = pytest.importorskip("orchestrator.stream_relay")

from gateway.chat_fold import fold_run_events  # noqa: E402
from orchestrator import run_end_line, run_liveness, steer  # noqa: E402
from orchestrator.run_end_line import (  # noqa: E402
    STOPPED,
    WAITING_LINE,
    stopped_line,
    with_waiting_line,
)

from tests.unit.test_chat_deploy_recovery import fake_redis, liveness  # noqa: E402, F401
from tests.unit.test_pending_ask_flow import ask_db, flag_on  # noqa: E402, F401

_ORG = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
_ALICE = "alice@a.test"
_ROOT = Path(__file__).resolve().parents[2]


def _tool(tc_id: str, name: str) -> list[dict[str, Any]]:
    return [
        {"type": "TOOL_CALL_START", "toolCallId": tc_id, "toolCallName": name},
        {"type": "TOOL_CALL_RESULT", "toolCallId": tc_id, "content": "ok"},
    ]


#: The tool steps of run 275f221a, in its order.
_INCIDENT_TOOLS = [
    *_tool("c1", "search_mail"), *_tool("c2", "read_email"),
    *_tool("c3", "web_search"), *_tool("c4", "fetch_page"),
]
_INCIDENT_LINE = "Stopped after 4 steps."


# ── The words ────────────────────────────────────────────────────────────────


def test_the_line_counts_the_steps_of_the_fold():
    folded = fold_run_events([{"type": "RUN_STARTED", "runId": "r"}, *_INCIDENT_TOOLS])
    assert folded is not None
    assert stopped_line(folded["tool_events"]) == _INCIDENT_LINE


def test_a_run_with_no_tool_step_says_only_stopped():
    assert stopped_line([]) == STOPPED == "Stopped."
    assert stopped_line(None) == "Stopped."


#: The shared parity cases. ``chatStopLine.test.ts`` holds the same ones.
@pytest.mark.parametrize(("count", "line"), [
    (0, "Stopped."), (1, "Stopped after 1 step."), (4, "Stopped after 4 steps."),
])
def test_the_line_only_counts(count, line):
    events = [{"id": f"c{i}", "name": f"tool_{i}"} for i in range(count)]
    assert stopped_line(events) == line


def test_a_step_counts_once_by_its_id():
    assert stopped_line([{"id": "c1", "name": "web_search"}] * 2) == "Stopped after 1 step."


def test_the_line_names_no_kind_of_step():
    """The step header (``lib/toolSteps.ts``) says what each step did. The
    line has no second step vocabulary."""
    assert not hasattr(run_end_line, "tool_kind")
    src = (_ROOT / "apps/services/orchestrator/orchestrator/run_end_line.py").read_text(
        encoding="utf-8")
    assert "web_search" not in src and "fetch_page" not in src


# ── A Stop of a live detached run ────────────────────────────────────────────


@pytest.fixture
def relay(fake_redis, monkeypatch):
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


def _stream(r, tid: str) -> list[dict[str, Any]]:
    return [json.loads(f["event"]) for _eid, f in r.store.get(f"cc:{_ORG}:stream:{tid}", [])]


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event)}\n\n"


async def _run_then_end(
    tid: str, events: list[dict[str, Any]], *, stop: bool,
) -> dict[str, Any] | None:
    """A detached run that sends *events* and then waits. A Stop (*stop*)
    or a plain cancel ends it. Returns the fold that the run's
    ``on_complete`` (the save) read."""
    hold = asyncio.Event()
    sent = asyncio.Event()
    saved: list[dict[str, Any] | None] = []

    async def _gen():
        for ev in events:
            yield _sse(ev)
        sent.set()
        await hold.wait()

    async def _save() -> None:
        saved.append(fold_run_events(await stream_relay.replay_events(
            tid, drain=True, organization_id=_ORG)))

    task = await stream_relay.start_detached(
        tid, _gen(), tee=True, actor=_ALICE, source="chat",
        organization_id=_ORG, record={"runId": "r1"}, on_complete=_save,
    )
    await asyncio.wait_for(sent.wait(), timeout=5)
    if stop:
        await stream_relay.cancel_run(tid, organization_id=_ORG)
    else:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    return saved[0] if saved else None


def test_a_stop_of_a_run_with_tool_steps_saves_the_stopped_line(relay):
    tid = "t-6228-tools"
    saved = asyncio.run(_run_then_end(
        tid, [{"type": "RUN_STARTED", "runId": "r1"}, *_INCIDENT_TOOLS], stop=True))
    assert saved is not None and saved["content"] == _INCIDENT_LINE
    stream = _stream(relay, tid)
    texts = [e for e in stream if e["type"] == "TEXT_MESSAGE_CONTENT"]
    assert [e["delta"] for e in texts] == [_INCIDENT_LINE]
    # Ordinary text events, before the cancel's terminal event.
    i_text = stream.index(texts[0])
    i_end = next(i for i, e in enumerate(stream) if e["type"] == "RUN_FINISHED")
    assert i_text < i_end and stream[i_end].get("cancelled") is True
    assert stream[i_text - 1]["type"] == "TEXT_MESSAGE_START"
    assert stream[i_text + 1]["type"] == "TEXT_MESSAGE_END"


def test_a_stop_of_a_run_with_no_step_saves_stopped(relay):
    saved = asyncio.run(_run_then_end(
        "t-6228-bare", [{"type": "RUN_STARTED", "runId": "r1"}], stop=True))
    assert saved is not None and saved["content"] == "Stopped."


def test_a_stopped_run_with_answer_text_is_unchanged(relay):
    tid = "t-6228-text"
    saved = asyncio.run(_run_then_end(tid, [
        {"type": "RUN_STARTED", "runId": "r1"}, *_tool("c1", "web_search"),
        {"type": "TEXT_MESSAGE_START", "messageId": "m1", "role": "assistant"},
        {"type": "TEXT_MESSAGE_CONTENT", "messageId": "m1", "delta": "Here is half"},
    ], stop=True))
    assert saved is not None and saved["content"] == "Here is half"
    assert not any("Stopped" in str(e.get("delta") or "") for e in _stream(relay, tid))


def test_a_cancel_with_no_stop_mark_sends_no_line(relay):
    """A supersede or a park cancels the task too. Only a member's Stop
    writes the mark, so only a Stop gets the line."""
    tid = "t-6228-nostop"
    saved = asyncio.run(_run_then_end(
        tid, [{"type": "RUN_STARTED", "runId": "r1"}, *_tool("c1", "web_search")],
        stop=False))
    assert saved is not None and saved["content"] == ""
    assert not [e for e in _stream(relay, tid) if e["type"] == "TEXT_MESSAGE_CONTENT"]


def test_a_redis_fault_leaves_the_reply_as_it_was(monkeypatch):
    async def _boom(*_a, **_k):
        raise RuntimeError("redis down")

    monkeypatch.setattr(steer, "was_stopped", _boom)
    assert asyncio.run(run_end_line.push_stopped_line("t", organization_id=_ORG)) is False
    assert asyncio.run(run_end_line.push_stopped_line("t", organization_id=None)) is False


def test_the_line_goes_before_the_run_reads_inactive_and_before_the_save():
    src = (_ROOT / "apps/services/orchestrator/orchestrator/stream_relay.py").read_text(
        encoding="utf-8")
    body = src[src.index("async def _drain() -> None:"):]
    push = body.index("push_stopped_line(")
    assert push < body.index("await mark_inactive(thread_id")
    assert push < body.index("await asyncio.shield(on_complete())")
    # Only while this run holds the thread.
    assert "if _RUN_TOKENS.get(thread_id) is _run_token:" in body[push - 400:push]
    # And again before each event (the shielded push outlives a cancel).
    assert "holds_thread=lambda: _RUN_TOKENS.get(thread_id) is _run_token" in body[push:push + 300]


def test_a_run_that_lost_the_thread_during_the_push_sends_nothing_more(monkeypatch):
    """A new run takes the thread (a new token) while the line goes out. The
    check before each event stops the push, so the new run's stream gets no
    ``Stopped.`` events. A push past the 2 s cap sends nothing either."""
    pushed: list[dict[str, Any]] = []
    holds = {"yes": True}

    async def _stopped(*_a, **_k):
        return True

    async def _replay(*_a, **_k):
        return [{"type": "RUN_STARTED", "runId": "r1"}]

    async def _push(_tid, event, *, organization_id):
        pushed.append(event)
        holds["yes"] = False  # a new start set its own token here

    monkeypatch.setattr(steer, "was_stopped", _stopped)
    monkeypatch.setattr(stream_relay, "replay_events", _replay)
    monkeypatch.setattr(stream_relay, "push_event", _push)
    sent = asyncio.run(run_end_line.push_stopped_line(
        "t-6228-lost", organization_id=_ORG, holds_thread=lambda: holds["yes"]))
    assert sent is False
    assert [e["type"] for e in pushed] == ["TEXT_MESSAGE_START"], "no text after the loss"
    assert not any(e.get("delta") for e in pushed)

    # Past the cap: nothing goes.
    pushed.clear()
    holds["yes"] = True
    monkeypatch.setattr(run_end_line, "PUSH_TIMEOUT_S", 0.0)
    asyncio.run(run_end_line.push_stopped_line(
        "t-6228-late", organization_id=_ORG, holds_thread=lambda: True))
    assert pushed == []


def test_a_new_run_token_during_the_push_keeps_the_new_stream_clean(relay, monkeypatch):
    """The real drain: the Stop mark is set, and a new start takes the
    thread token while the line goes out. No ``Stopped.`` lands."""
    tid = "t-6228-token"
    real_push = stream_relay.push_event

    async def _push(t, event, *, organization_id):
        if event.get("type") == "TEXT_MESSAGE_START" and str(
                event.get("messageId", "")).startswith(run_end_line.LINE_ID_PREFIX):
            stream_relay._RUN_TOKENS[t] = object()  # a new run's token
        return await real_push(t, event, organization_id=organization_id)

    monkeypatch.setattr(stream_relay, "push_event", _push)
    asyncio.run(_run_then_end(
        tid, [{"type": "RUN_STARTED", "runId": "r1"}, *_tool("c1", "web_search")], stop=True))
    assert not any("Stopped" in str(e.get("delta") or "") for e in _stream(relay, tid))


# ── A park ───────────────────────────────────────────────────────────────────


def _park_events(*, text: str = "") -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = [{"type": "RUN_STARTED", "runId": "r1"},
                                 *_tool("c1", "read_email")]
    if text:
        out += [{"type": "TEXT_MESSAGE_START", "messageId": "m1", "role": "assistant"},
                {"type": "TEXT_MESSAGE_CONTENT", "messageId": "m1", "delta": text}]
    return [*out, {"type": "CUSTOM", "name": "confirmation_requested",
                   "value": {"request_id": "q1"}},
            {"type": "RUN_FINISHED", "parked": True}]


def test_the_save_of_a_park_with_no_text_says_it_waits():
    events = _park_events()
    assert with_waiting_line(fold_run_events(events), events)["content"] == WAITING_LINE


def test_the_save_of_a_park_with_text_is_unchanged():
    events = _park_events(text="I read it.")
    assert with_waiting_line(fold_run_events(events), events)["content"] == "I read it."


def test_a_run_that_did_not_park_gets_no_waiting_line():
    events = [*_park_events()[:-1], {"type": "RUN_FINISHED"}]
    assert with_waiting_line(fold_run_events(events), events)["content"] == ""
    assert with_waiting_line(None, events) is None


def test_a_resumed_same_reply_does_not_keep_the_waiting_line():
    """RESUME-2b, case A: the start of the continuation deleted the parked
    end, and the run goes on in the same reply. The fold of the whole replay
    holds the answer, and no waiting line."""
    from gateway.chat_fold import same_reply_events

    events = [dict(e, _stream_id=f"{i + 1}-0") for i, e in enumerate(_park_events())]
    parked_end = events.pop()["_stream_id"]
    events += [
        {"type": "RUN_STARTED", "runId": "r1", "resumed": True, "_stream_id": "20-0"},
        {"type": "TEXT_MESSAGE_START", "messageId": "m2", "role": "assistant",
         "_stream_id": "21-0"},
        {"type": "TEXT_MESSAGE_CONTENT", "messageId": "m2", "delta": "Done: moved it.",
         "_stream_id": "22-0"},
        {"type": "RUN_FINISHED", "_stream_id": "23-0"},
    ]
    replay, target = same_reply_events(events, "r1", "msg-1", "msg-fb", parked_end)
    assert target == "msg-1"
    folded = with_waiting_line(fold_run_events(replay), replay)
    assert folded is not None and folded["content"] == "Done: moved it."
    assert WAITING_LINE not in json.dumps(folded)


def test_the_save_of_a_case_a_park_adds_the_waiting_line(monkeypatch):
    """The save itself (``persist_final_assistant_message``) adds the line
    to the row of a park with no answer text."""
    from gateway import chat_deleted, chat_fold
    from gateway.routes import chat as chat_routes

    events = _park_events()
    written: list[Any] = []

    async def _replay(*_a, **_k):
        return events

    async def _gone(*_a, **_k):
        return False

    async def _authority(*_a, **_k):
        return None

    monkeypatch.setattr(stream_relay, "replay_events", _replay)
    monkeypatch.setattr(chat_deleted, "run_chat_is_gone", _gone)
    monkeypatch.setattr(chat_fold, "_run_authority", _authority)
    monkeypatch.setattr(chat_routes, "_ensure_session", lambda *a, **k: None)
    monkeypatch.setattr(chat_routes, "_upsert_messages",
                        lambda _t, records, **_k: written.extend(records) or False)
    out = asyncio.run(chat_fold.persist_final_assistant_message(
        "t-6226", "msg-1", user_id=_ALICE, run_id="r1", organization_id=_ORG,
        holds_mail=True))
    assert out is not None and out["content"] == WAITING_LINE
    assert [r.content for r in written] == [WAITING_LINE]


# ── The park, on the real path ───────────────────────────────────────────────


def _real_park(tid: str, request, monkeypatch) -> list[dict[str, Any]]:
    from acb_skills import ask_tools
    from orchestrator import _tool_injection

    from tests.unit.test_park_made_line import _park_the_next_card, _parked_run

    monkeypatch.setattr(_tool_injection, "_permission_gate",
                        lambda *a, **k: (True, "allowed"))
    monkeypatch.setattr(_tool_injection, "_is_egress", lambda _fn: False)

    async def watch(subject: str = "") -> Any:
        return await ask_tools.request_confirmation("Watch this project?", f"«{subject}»")

    watch.__name__ = watch.__qualname__ = "watch_project"
    gated = _tool_injection._gate_injected_tool(watch)
    ask_db = request.getfixturevalue("ask_db")
    liveness = request.getfixturevalue("liveness")

    async def body(t: str) -> None:
        parked = asyncio.ensure_future(gated(subject="Fair"))
        await _park_the_next_card(t, ask_db)
        await parked

    return _parked_run(tid, ask_db, liveness, monkeypatch, body)


def test_a_park_with_no_text_sends_the_waiting_line(request, monkeypatch):
    request.getfixturevalue("flag_on")
    events = _real_park("t-6226-park", request, monkeypatch)
    texts = [e["delta"] for e in events if e.get("type") == "TEXT_MESSAGE_CONTENT"]
    assert texts == [WAITING_LINE]
    ends = [i for i, e in enumerate(events) if e.get("type") == "RUN_FINISHED"]
    line = next(i for i, e in enumerate(events) if e.get("delta") == WAITING_LINE)
    assert ends and line < ends[0] and events[ends[0]].get("parked") is True


def test_a_park_where_case_a_can_go_on_sends_no_line(request, monkeypatch):
    """With both resume flags on, a late Approve goes on in this same reply.
    A line in the stream would stay in the middle of the resumed answer, so
    the park sends none (the save adds it to the row only)."""
    from acb_skills import late_approve, stored_call

    request.getfixturevalue("flag_on")
    monkeypatch.setattr(stored_call, "chat_resume_on", lambda _org: True)
    monkeypatch.setattr(late_approve, "late_approve_on", lambda _org: True)
    events = _real_park("t-6226-case-a", request, monkeypatch)
    assert not [e for e in events if e.get("type") == "TEXT_MESSAGE_CONTENT"]
    assert any(e.get("type") == "RUN_FINISHED" and e.get("parked") for e in events)


# ── The source of a cancel ───────────────────────────────────────────────────


@pytest.mark.parametrize(("value", "logged"), [
    ("stop_button", "stop_button"), ("esc", "esc"), ("edit", "edit"),
    ("", "other"), ("Stop_Button", "other"), ("<script>", "other"), (None, "other"),
    (["esc"], "other"),
])
def test_the_cancel_source_is_from_a_closed_list(value, logged):
    from gateway.routes.agent import cancel_source

    assert cancel_source(value) == logged


def test_the_cancel_route_logs_the_source_and_acts_the_same(monkeypatch):
    from gateway import rooms
    from gateway.routes import agent as agent_routes

    lines: list[tuple[str, dict[str, Any]]] = []
    calls: list[tuple[str, Any]] = []

    class _Log:
        def info(self, event: str, **kw: Any) -> None:
            lines.append((event, kw))

        warning = info

    async def _cancel(tid: str, *, organization_id: Any) -> bool:
        calls.append((tid, organization_id))
        return True

    async def _ok(*_a, **_k) -> None:
        return None

    monkeypatch.setattr(agent_routes, "_log", _Log())
    monkeypatch.setattr(agent_routes, "_thread_room", lambda *_a, **_k: None)
    monkeypatch.setattr(rooms, "refuse_run_of_another_org", _ok)
    monkeypatch.setattr(stream_relay, "cancel_run", _cancel)
    user = SimpleNamespace(email=_ALICE, organization_id=_ORG)
    outs = [asyncio.run(agent_routes.cancel_agent_run("t-src", user=user, source=s))
            for s in ("esc", "nonsense")]
    assert outs[0] == outs[1] == {"ok": True, "cancelled": True, "threadId": "t-src"}
    assert calls == [("t-src", _ORG), ("t-src", _ORG)]
    sources = [kw["source"] for ev, kw in lines if ev == "agent.cancel_request"]
    assert sources == ["esc", "other"]
