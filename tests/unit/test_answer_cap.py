"""RUN-CEIL-1 (task 4718): an answer that uses its credits keeps its work.

Production, 2026-12-01 to 2026-12-08: a customer lost four long reports. Each
one read for minutes, and then the Console refused the next model call with a
403 ``run_ceiling_exceeded``. The saved reply was empty, the notice spoke of a
build and a draft, and it gave no next step.

The four rules that this file holds:

1. The run ends with its own code, ``answer_cap``. The Studio build cap keeps
   ``credit_cap``, and a plain 403 stays ``permission``.
2. The saved reply is never empty. The server adds one line that names the
   steps and the systems, with no model call.
3. The next turn reads the tool results. The stopped run saves its native
   session in the form of a normal answer.
4. A tool call with no result never goes into that session, because the model
   API refuses it.

Fence (R7)::

    uv run pytest tests/unit/test_answer_cap.py -q -p no:cacheprovider
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import httpx
import openai
import pytest
from gateway.chat_fold import fold_run_events

from tests.unit._native_maf_harness import (
    ScriptedModel,
    _a_tenant,  # noqa: F401 — a fixture, used by name
    text_turn,
    tool_turn,
)
from tests.unit.test_native_session_persistence import (  # noqa: F401 — fixtures by name
    _drive_probe,
    _flag_on,
    _no_date_line,
    _no_fit_stats_leak,
    fake_db,
    store_log,
)

executor = pytest.importorskip("orchestrator.executor", reason="orchestrator not installed")
store = pytest.importorskip("orchestrator.native_session_store")

_ORG = "org-answer-cap"
_OWNER = "alice@f20.test"
_ASK = "Write the report of each open invoice."
_LOST = "This chat does not keep what I read, so a new try starts again."
_STEPS = 10
_REQ = httpx.Request("POST", "http://127.0.0.1:9/v1/chat/completions")

#: The answer of the Console at the ceiling, as ``/v1`` relays it.
_CEILING_BODY = {"detail": {
    "reason": "run_ceiling_exceeded", "run_id": "r",
    "spent_credits": "500.2000", "ceiling_credits": "500",
}}


def books_page(page: int) -> str:
    """Read one page of the invoices."""
    return json.dumps({"page": page, "invoice": f"INV-{page}"})


class _CappedModel(ScriptedModel):
    """The scripted model, which the Console refuses after its turns."""

    def __init__(self, turns: list[list[dict[str, Any]]], body: Any = _CEILING_BODY) -> None:
        super().__init__(turns)
        self.refusal = body
        self.open = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if not self.open and len(self.bodies) >= len(self.turns):
            self.bodies.append(json.loads(request.content or b"{}"))
            return httpx.Response(403, json=self.refusal)
        return super().__call__(request)


def _pages(count: int = _STEPS) -> list[list[dict[str, Any]]]:
    return [
        tool_turn("books_page", json.dumps({"page": n}), call_id=f"call_{n}")
        for n in range(1, count + 1)
    ]


def _run(monkeypatch, model: ScriptedModel, *, message: str = _ASK, run_id: str = "run-cap-1",
         tid: str | None = "thread-cap", messages: list[dict[str, str]] | None = None,
         ) -> list[dict[str, Any]]:
    events, _built = _drive_probe(
        monkeypatch, model,
        {"mode": "chat", "message": message, "messages": messages or []},
        thread_id=tid, organization_id=_ORG, run_id=run_id,
        session_user=_OWNER, tools=[books_page],
    )
    return events


def _error(events: list[dict[str, Any]]) -> dict[str, Any]:
    return next(e for e in events if e.get("type") == "RUN_ERROR")


# ── 1 and 2. The code and the saved reply ───────────────────────────────────


@pytest.mark.usefixtures("_a_tenant", "_flag_on")
def test_a_run_that_reads_and_hits_the_ceiling_saves_a_reply(monkeypatch, fake_db) -> None:  # noqa: F811
    """Ten tool calls, no text, then the 403. The stored row is the fold of
    the events, so the row holds the line and the ten tool events."""
    fake_db.chat("thread-cap")
    events = _run(monkeypatch, _CappedModel(_pages()))

    assert _error(events)["code"] == "answer_cap"
    assert events[-1]["type"] == "RUN_ERROR", "the line comes before the end"
    assert not any(e["type"] == "RUN_FINISHED" for e in events)
    folded = fold_run_events(events)
    assert folded is not None
    assert len(folded["tool_events"]) == _STEPS
    assert folded["content"].strip(), "an empty bubble"
    assert "10 steps" in folded["content"]
    assert "500" not in folded["content"], "no number of credits"


@pytest.mark.usefixtures("_a_tenant", "_flag_on")
def test_the_text_so_far_stays_above_the_line(monkeypatch, fake_db) -> None:  # noqa: F811
    fake_db.chat("thread-cap")
    said = tool_turn("books_page", '{"page": 1}')
    said[0]["content"] = "I found the first invoice."
    events = _run(monkeypatch, _CappedModel([said, *_pages(3)[1:]]))

    content = fold_run_events(events)["content"]
    assert content.startswith("I found the first invoice.")
    assert "3 steps" in content


@pytest.mark.usefixtures("_a_tenant", "_flag_on")
@pytest.mark.parametrize(("body", "code"), [
    ({"detail": {"reason": "build_cap_exceeded"}}, "credit_cap"),
    ({"detail": "no access"}, "permission"),
])
def test_another_403_gets_no_line_and_no_session(body, code, monkeypatch, fake_db) -> None:  # noqa: F811
    fake_db.chat("thread-cap")
    events = _run(monkeypatch, _CappedModel(_pages(3), body))
    assert _error(events)["code"] == code
    assert fold_run_events(events)["content"] == ""
    assert fake_db.writes == []


# ── 3. What the next turn reads ─────────────────────────────────────────────


@pytest.mark.usefixtures("_a_tenant", "_flag_on")
def test_continue_reads_the_tool_results_of_the_stopped_run(
    monkeypatch, fake_db, store_log,  # noqa: F811
) -> None:
    """The Continue button sends the member's word "Continue". The model then
    gets the question, the ten calls, the ten results and the line, as it does
    after a normal answer."""
    tid = "thread-cap"
    fake_db.chat(tid)
    model = _CappedModel(_pages())
    stopped = fold_run_events(_run(monkeypatch, model))["content"]
    asked = len(model.bodies)

    # What the server keeps: the two turns, and the turn of Continue.
    fake_db.chats[tid]["rows"] = [
        ("user", _ASK), ("assistant", stopped), ("user", "Continue"),
    ]
    model.open = True
    model.turns = [*model.turns, text_turn("Here is the report.")]
    events = _run(
        monkeypatch, model, message="Continue", run_id="run-cap-2",
        messages=[{"role": "user", "content": _ASK},
                  {"role": "assistant", "content": stopped}],
    )

    assert [e["type"] for e in events][-1] == "RUN_FINISHED", events
    assert store_log.outcomes() == ["no_row", "hit"]
    sent = model.bodies[asked]["messages"]
    calls = [c["id"] for m in sent for c in (m.get("tool_calls") or [])]
    results = {m["tool_call_id"]: m["content"] for m in sent if m.get("role") == "tool"}
    assert calls == [f"call_{n}" for n in range(1, _STEPS + 1)]
    assert set(results) == set(calls)
    assert "INV-1" in results["call_1"] and "INV-10" in results["call_10"]
    assert [m["content"] for m in sent if m.get("role") == "user"] == [_ASK, "Continue"]
    last = [m for m in sent if m.get("role") == "assistant"][-1]
    assert "10 steps" in json.dumps(last["content"])


@pytest.mark.usefixtures("_a_tenant")
def test_with_no_native_session_the_stop_saves_nothing_and_still_says_the_line(
    monkeypatch, fake_db,  # noqa: F811
) -> None:
    """``MAF_NATIVE_SESSIONS`` off: the next turn reads the text history, as it
    does after a normal answer."""
    fake_db.chat("thread-cap")
    events = _run(monkeypatch, _CappedModel(_pages(3)))
    content = fold_run_events(events)["content"]
    assert "3 steps" in content and _LOST in content
    assert fake_db.writes == []


@pytest.mark.usefixtures("_a_tenant", "_flag_on")
@pytest.mark.parametrize("case", ["saved", "shared", "too_large", "chat_gone", "failed"])
def test_the_line_says_whether_the_chat_keeps_what_was_read(
    case, monkeypatch, fake_db,  # noqa: F811
) -> None:
    """A chat that keeps nothing never invites a Continue: the new run starts
    from zero, and it can use the credits of a whole answer again. Mutation:
    read the line before the save, and the four cases go red."""
    fake_db.chat("thread-cap", participants=[_OWNER, "bob@f20.test"] if case == "shared" else None)
    if case == "too_large":
        monkeypatch.setattr(store, "_max_bytes", lambda: 10)
    elif case == "chat_gone":
        monkeypatch.setattr(store, "write_row", lambda *_a, **_k: False)
    elif case == "failed":
        def _down(*_a: Any, **_k: Any) -> bool:
            raise RuntimeError("the database is down")
        monkeypatch.setattr(store, "write_row", _down)
    events = _run(monkeypatch, _CappedModel(_pages(3)))

    assert _error(events)["code"] == "answer_cap"
    content = fold_run_events(events)["content"]
    assert "3 steps" in content
    assert (_LOST in content) is (case != "saved"), content
    assert ("Ask me to continue" in content) is (case == "saved"), content


# ── 4. The stored session is one that the model API takes ───────────────────


def _update(*contents: Any, role: str = "assistant") -> Any:
    from agent_framework import AgentResponseUpdate

    return AgentResponseUpdate(contents=list(contents), role=role, message_id=None)


def test_a_call_with_no_result_never_goes_into_the_session() -> None:
    from agent_framework import AgentSession, Content, Message

    history = store.SessionHistoryProvider()
    session = AgentSession()
    turn = store.SessionTurn(
        organization_id=_ORG, thread_id="t", agent_name="a", outcome=store.NO_ROW,
        session=session, history=history, fingerprint="f", save_digest="d",
    )
    history.run_context = SimpleNamespace(
        input_messages=[Message("user", [_ASK])], metadata={}, context_messages={},
    )
    updates = [
        _update(Content.from_function_call("c1", "books_page", arguments='{"page": 1}')),
        _update(Content.from_function_result("c1", result="INV-1"), role="tool"),
        _update(Content.from_function_call("c2", "books_page", arguments='{"page": 2}')),
    ]
    assert store.keep_stopped_run(turn, updates, "I stopped here.") is True

    kept = session.state[store.HISTORY_SOURCE_ID]["messages"]
    ids = [(c.type, c.call_id) for m in kept for c in m.contents
           if c.type in ("function_call", "function_result")]
    assert ids == [("function_call", "c1"), ("function_result", "c1")]
    assert kept[0].text == _ASK
    assert "I stopped here." in kept[-1].text


def test_a_run_whose_input_is_not_known_keeps_nothing() -> None:
    """The harness agent holds its own provider of history (WS-43h)."""
    from agent_framework import AgentSession

    session = AgentSession()
    turn = store.SessionTurn(
        organization_id=_ORG, thread_id="t", agent_name="a", outcome=store.NO_ROW,
        session=session, history=store.SessionHistoryProvider(), fingerprint="f",
        save_digest="d",
    )
    assert store.keep_stopped_run(turn, [], "I stopped here.") is False
    assert session.state.get(store.HISTORY_SOURCE_ID) is None


# ── The line ────────────────────────────────────────────────────────────────


def _ceiling() -> openai.APIStatusError:
    return openai.APIStatusError(
        "Error code: 403", response=httpx.Response(403, request=_REQ), body=_CEILING_BODY,
    )


def test_the_line_names_the_steps_and_the_systems() -> None:
    from orchestrator.answer_cap import RunSteps, stop_line

    steps = RunSteps()
    for n in range(12):
        steps.started({"toolCallId": f"b{n}", "toolCallName": "books_list",
                       "mcp": {"server": "books", "label": "Zoho Books"}})
        steps.ended({"toolCallId": f"b{n}"})
    steps.started({"toolCallId": "p", "toolCallName": "search_tasks"})
    steps.ended({"toolCallId": "p"})
    line = stop_line(steps, kept=True)
    assert "13 steps" in line
    assert "Zoho Books" in line
    assert "books_list" not in line and "search_tasks" not in line


def test_a_failed_step_and_an_open_step_do_not_count() -> None:
    from orchestrator.answer_cap import RunSteps, stop_line

    steps = RunSteps()
    steps.started({"toolCallId": "a", "toolCallName": "x"})
    steps.ended({"toolCallId": "a", "success": False})
    steps.started({"toolCallId": "b", "toolCallName": "x"})
    steps.started({"toolCallId": "c", "toolCallName": "x"})
    steps.ended({"toolCallId": "c", "success": True})
    assert "1 step." in stop_line(steps, kept=True)


def test_the_line_of_a_run_with_no_step_is_still_a_sentence() -> None:
    from orchestrator.answer_cap import RunSteps, stop_line

    line = stop_line(RunSteps(), kept=True)
    assert line.strip() and "0 steps" not in line


def test_the_stop_never_raises_and_only_the_ceiling_gets_a_line(monkeypatch) -> None:
    from orchestrator.answer_cap import RunSteps

    events = asyncio.run(executor._answer_cap_end(_ceiling(), RunSteps()))
    assert [e["type"] for e in events] == [
        "TEXT_MESSAGE_START", "TEXT_MESSAGE_CONTENT", "TEXT_MESSAGE_END",
    ]
    assert asyncio.run(executor._answer_cap_end(RuntimeError("x"), RunSteps())) == []

    # A fault of the session save never costs the member the line.
    def _broken(*_a: Any, **_k: Any) -> bool:
        raise RuntimeError("the store is down")

    monkeypatch.setattr(store, "keep_stopped_run", _broken)
    turn = SimpleNamespace(usable=True)
    assert len(asyncio.run(executor._answer_cap_end(_ceiling(), RunSteps(), turn, []))) == 3
