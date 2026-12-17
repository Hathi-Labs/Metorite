"""The closing call of a native run that did tool work and wrote no text (task 6369).

Task 6364, a live eval: a small model ended turns after one or two tool calls
with 0 output tokens. The member got only the "Say continue" line of
``_native_no_text_end``. With ``CHAT_EMPTY_CLOSE_ORGS`` on, the executor asks
the model ONE more time, with tools off, and the member gets that answer.

The rules that this file holds:

1. Flag on: the closing answer streams as normal text, the session keeps it,
   and the "Say continue" line does not go out. The call sends
   ``tool_choice="none"`` and keeps the tool list.
2. The closing call is empty or fails: the "Say continue" line goes out once.
3. At most one closing call for each turn.
4. Flag off: no extra call, and the same events as before.
5. The log line holds no text.

Fence (R7)::

    uv run pytest tests/unit/test_native_no_text_close.py -q
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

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
cec = pytest.importorskip("orchestrator.chat_empty_close")

_ORG = "org-empty-close"
_OWNER = "alice@f20.test"
_TID = "thread-empty-close"
_ANSWER = "You have 2 tasks tagged urgent: Fix the gate and Ship the form."


def tags_read() -> str:
    """Read the tags of the open tasks."""
    return json.dumps({"tasks": [{"title": "Fix the gate", "tags": ["urgent"]}]})


def _empty_turn() -> list[dict[str, Any]]:
    return [{"role": "assistant", "content": ""}, {"finish_reason": "stop"}]


class _RefusingModel(ScriptedModel):
    """The scripted model, which refuses each request after its turns with a 400."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if len(self.bodies) >= len(self.turns):
            self.bodies.append(json.loads(request.content or b"{}"))
            return httpx.Response(400, json={"error": {"message": "bad request"}})
        return super().__call__(request)


class _Spy:
    """Records the log lines of the executor, and forwards nothing."""

    def __init__(self) -> None:
        self.lines: list[tuple[str, dict[str, Any]]] = []

    def __getattr__(self, _level: str) -> Any:
        def _record(event: str = "", *_a: Any, **fields: Any) -> None:
            self.lines.append((event, fields))

        return _record

    def named(self, event: str) -> list[dict[str, Any]]:
        return [f for name, f in self.lines if name == event]


@pytest.fixture
def spy(monkeypatch) -> _Spy:
    s = _Spy()
    monkeypatch.setattr(executor, "_log", s)
    return s


def _set_flag(monkeypatch, value: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "chat_empty_close_orgs", value)


def _run(
    monkeypatch, model: ScriptedModel, *, message: str = "Which tasks are tagged urgent?",
    messages: list[dict[str, str]] | None = None, run_id: str = "run-empty-1",
) -> list[dict[str, Any]]:
    events, _built = _drive_probe(
        monkeypatch, model,
        {"mode": "chat", "message": message, "messages": messages or []},
        thread_id=_TID, organization_id=_ORG, run_id=run_id,
        session_user=_OWNER, tools=[tags_read],
    )
    return events


def _texts(events: list[dict[str, Any]]) -> list[str]:
    return [str(e.get("delta") or "") for e in events if e.get("type") == "TEXT_MESSAGE_CONTENT"]


def _shape(events: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """The events with no id, for a compare of two runs."""
    return [(str(e.get("type")), str(e.get("delta") or "")) for e in events]


# ── 1. Flag on: the member gets the closing answer ──────────────────────────


@pytest.mark.usefixtures("_a_tenant", "_flag_on")
def test_flag_on_the_member_gets_the_closing_answer(monkeypatch, fake_db, spy) -> None:  # noqa: F811
    _set_flag(monkeypatch, "*")
    fake_db.chat(_TID)
    model = ScriptedModel([tool_turn("tags_read"), _empty_turn(), text_turn(_ANSWER)])
    events = _run(monkeypatch, model)

    assert len(model.bodies) == 3, "one closing call, and only one"
    closing = model.bodies[2]
    assert closing["tool_choice"] == "none"
    assert closing.get("tools"), "the tool list stays in the request"
    assert closing["messages"][-1] == {"role": "user", "content": cec.NUDGE}
    assert any(m.get("role") == "tool" for m in closing["messages"]), "the tool result"

    texts = _texts(events)
    assert _ANSWER in "".join(texts)
    assert executor._NO_TEXT_TRUNCATED_MSG not in texts
    assert [e["type"] for e in events][-1] == "RUN_FINISHED"
    assert not any(e["type"] == "RUN_ERROR" for e in events)

    # The session keeps the answer, as it keeps a normal answer.
    assert fake_db.writes and _ANSWER in fake_db.writes[-1]["body"]

    (line,) = spy.named("executor.native_no_text_closed")
    assert line["ok"] is True and line["chars"] == len(_ANSWER)
    assert line["reason"] is None
    assert _ANSWER not in json.dumps(spy.lines, default=str), "no text in a log"


@pytest.mark.usefixtures("_a_tenant")
def test_flag_on_with_no_session_the_closing_call_holds_the_turn(monkeypatch, spy) -> None:
    _set_flag(monkeypatch, _ORG)
    model = ScriptedModel([tool_turn("tags_read"), _empty_turn(), text_turn(_ANSWER)])
    events = _run(monkeypatch, model)

    assert len(model.bodies) == 3
    users = [m for m in model.bodies[2]["messages"] if m.get("role") == "user"]
    assert "Which tasks are tagged urgent?" in json.dumps(users)
    assert _ANSWER in "".join(_texts(events))
    assert executor._NO_TEXT_TRUNCATED_MSG not in _texts(events)


# ── 2 and 3. A failed closing call: the line goes out once ──────────────────


@pytest.mark.usefixtures("_a_tenant", "_flag_on")
def test_an_empty_closing_call_sends_the_line_once(monkeypatch, fake_db, spy) -> None:  # noqa: F811
    _set_flag(monkeypatch, "*")
    fake_db.chat(_TID)
    model = ScriptedModel([tool_turn("tags_read"), _empty_turn(), _empty_turn()])
    events = _run(monkeypatch, model)

    assert len(model.bodies) == 3, "one closing call, and only one"
    assert _texts(events).count(executor._NO_TEXT_TRUNCATED_MSG) == 1
    (line,) = spy.named("executor.native_no_text_closed")
    assert line == {"agent": line["agent"], "run_id": "run-empty-1",
                    "ok": False, "chars": 0, "reason": "empty"}


@pytest.mark.usefixtures("_a_tenant")
def test_a_failed_closing_call_sends_the_line_once(monkeypatch, spy) -> None:
    _set_flag(monkeypatch, "*")
    model = _RefusingModel([tool_turn("tags_read"), _empty_turn()])
    events = _run(monkeypatch, model)

    assert len(model.bodies) == 3, "one closing call, with no retry"
    assert _texts(events).count(executor._NO_TEXT_TRUNCATED_MSG) == 1
    assert [e["type"] for e in events][-1] == "RUN_FINISHED"
    (line,) = spy.named("executor.native_no_text_closed")
    assert line["ok"] is False and line["chars"] == 0
    assert line["reason"] and " " not in line["reason"], "the type of the fault only"


# ── 4. Flag off: no extra call, the same events ─────────────────────────────


@pytest.mark.usefixtures("_a_tenant")
def test_flag_off_makes_no_extra_call_and_sends_the_same_events(monkeypatch, spy) -> None:
    _set_flag(monkeypatch, "")
    model = ScriptedModel([tool_turn("tags_read"), _empty_turn(), text_turn(_ANSWER)])
    off = _run(monkeypatch, model)

    assert len(model.bodies) == 2, "no closing call"
    assert _texts(off).count(executor._NO_TEXT_TRUNCATED_MSG) == 1
    assert _ANSWER not in "".join(_texts(off))
    assert spy.named("executor.native_no_text_closed") == []

    # The same run with the closing step cut out of the executor.
    monkeypatch.setattr(executor, "_chat_empty_close_on", lambda: False)
    again = ScriptedModel([tool_turn("tags_read"), _empty_turn(), text_turn(_ANSWER)])
    assert _shape(_run(monkeypatch, again)) == _shape(off)


@pytest.mark.usefixtures("_a_tenant")
def test_a_run_that_wrote_text_makes_no_closing_call(monkeypatch, spy) -> None:
    _set_flag(monkeypatch, "*")
    model = ScriptedModel([tool_turn("tags_read"), text_turn(_ANSWER), text_turn("again")])
    events = _run(monkeypatch, model)

    assert len(model.bodies) == 2
    assert spy.named("executor.native_no_text_closed") == []
    assert executor._NO_TEXT_TRUNCATED_MSG not in _texts(events)


@pytest.mark.usefixtures("_a_tenant", "_flag_on")
def test_a_loaded_session_gives_the_closing_call_the_earlier_turns(
    monkeypatch, fake_db, store_log,  # noqa: F811
) -> None:
    """Turn 1 answers. Turn 2 loads the session, reads, and writes no text.
    The closing call of turn 2 holds turn 1, its own tool work and the nudge,
    each once. The stored session keeps no nudge."""
    _set_flag(monkeypatch, "*")
    first_q, first_a = "Who owns the gate task?", "TURN-ONE-ANSWER: Asha owns it."
    second_q = "Which tasks are tagged urgent?"
    fake_db.chat(_TID)
    model = ScriptedModel([text_turn(first_a)])
    _run(monkeypatch, model, message=first_q, run_id="run-empty-a")
    assert len(model.bodies) == 1

    fake_db.chats[_TID]["rows"] = [
        ("user", first_q), ("assistant", first_a), ("user", second_q),
    ]
    model.turns = [*model.turns, tool_turn("tags_read"), _empty_turn(), text_turn(_ANSWER)]
    events = _run(
        monkeypatch, model, message=second_q, run_id="run-empty-b",
        messages=[{"role": "user", "content": first_q},
                  {"role": "assistant", "content": first_a}],
    )

    assert store_log.outcomes() == ["no_row", "hit"]
    assert len(model.bodies) == 4, "one closing call in turn 2"
    sent = model.bodies[3]["messages"]
    wire = json.dumps(sent)
    assert wire.count("TURN-ONE-ANSWER") == 1, "turn 1 is in the closing call, once"
    assert wire.count(first_q) == 1 and wire.count(second_q) == 1
    assert len([m for m in sent if m.get("role") == "tool"]) == 1
    assert sent[-1] == {"role": "user", "content": cec.NUDGE}
    assert model.bodies[3]["tool_choice"] == "none"
    assert _ANSWER in "".join(_texts(events))
    saved = fake_db.writes[-1]["body"]
    assert _ANSWER in saved and cec.NUDGE not in saved


# ── The reader and the helper ───────────────────────────────────────────────


def test_the_reader_is_off_by_default_and_reads_the_list(monkeypatch) -> None:
    from acb_common import get_settings

    assert type(get_settings()).model_fields["chat_empty_close_orgs"].default == ""
    _set_flag(monkeypatch, "")
    assert cec.chat_empty_close_on("org-a") is False
    _set_flag(monkeypatch, "org-a, org-b")
    assert cec.chat_empty_close_on("org-a") is True
    assert cec.chat_empty_close_on("org-c") is False
    _set_flag(monkeypatch, "*")
    assert cec.chat_empty_close_on("org-c") is True


def test_the_reader_reads_the_bound_tenant(monkeypatch) -> None:
    from acb_common.db import bind_tenant, release_tenant

    _set_flag(monkeypatch, "org-a")
    token = bind_tenant("org-a")
    try:
        assert cec.chat_empty_close_on() is True
    finally:
        release_tenant(token)
    token = bind_tenant("org-b")
    try:
        assert cec.chat_empty_close_on() is False
    finally:
        release_tenant(token)


class _HangingView:
    def run(self, _messages: Any, *, stream: bool, options: dict[str, Any]) -> Any:
        async def _gen() -> Any:
            await asyncio.sleep(10)
            yield None

        return _gen()


class _SpacesView:
    """A view that answers with spaces and new lines only."""

    def run(self, _messages: Any, *, stream: bool, options: dict[str, Any]) -> Any:
        from agent_framework import AgentResponseUpdate, Content

        async def _gen() -> Any:
            for chunk in ("  ", "\n", " "):
                yield AgentResponseUpdate(role="assistant", contents=[Content.from_text(chunk)])

        return _gen()


def test_an_answer_of_spaces_sends_no_bubble() -> None:
    result: dict[str, Any] = {}

    async def _drain() -> list[dict[str, Any]]:
        return [ev async for ev in cec.closing_answer_events(_SpacesView(), [], "r1", result)]

    assert asyncio.run(_drain()) == []
    assert result["ok"] is False and result["reason"] == "empty"


def test_the_closing_call_is_bounded() -> None:
    result: dict[str, Any] = {}

    async def _drain() -> list[dict[str, Any]]:
        return [ev async for ev in cec.closing_answer_events(
            _HangingView(), [], "r1", result, timeout_s=0.05,
        )]

    assert asyncio.run(_drain()) == []
    assert result["ok"] is False and result["reason"] == "timeout"


# ── The executor source fence ───────────────────────────────────────────────


def test_the_executor_asks_the_flag_only_when_the_line_is_due() -> None:
    src = Path(executor.__file__).read_text(encoding="utf-8")
    finish = src.index('"executor.native_no_text"')
    after = src[finish:finish + 4000]
    gate = after.index("if _nt_events and _chat_empty_close_on():")
    assert gate < after.index("for _ev in _nt_events:")
    assert '"executor.native_no_text_closed"' in after
    assert src.count("and _chat_empty_close_on()") == 1
