"""A native run that did tool work and wrote no text never ends on an empty reply.

Task 5808 (production, 2026-12-09): two native MAF runs of a member did their
tool work, and the model billed a final answer, but the run held no text. The
chat saved an empty assistant row, and the member saw nothing. The Copilot path
already had a closing line for this case (``_copilot_no_text_end``). The native
finish had none. ``_native_no_text_end`` gives it the same line, and the
executor logs ``executor.native_no_text`` with the shape of the last updates,
so the next case shows where the text went.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import orchestrator.executor as ex

EXECUTOR = Path(ex.__file__)


def _end(**kw):
    base = dict(run_id="r1", ended_on_text=False, any_text=False, tool_calls=3,
                last_tool="query_inbox", hitl_pending=False)
    base.update(kw)
    return ex._native_no_text_end(**base)


def test_tool_work_and_no_text_shows_the_closing_line() -> None:
    events, log = _end()
    assert log is True
    assert [e["type"] for e in events] == [
        "TEXT_MESSAGE_START", "TEXT_MESSAGE_CONTENT", "TEXT_MESSAGE_END",
    ]
    assert events[1]["delta"] == ex._NO_TEXT_TRUNCATED_MSG
    assert not any(e["type"] == "RUN_ERROR" for e in events)


def test_a_run_that_answered_before_its_last_tool_keeps_its_answer() -> None:
    # Text earlier in the run, then a tool, then the end: log it, add nothing.
    events, log = _end(any_text=True)
    assert events == []
    assert log is True


def test_a_run_that_ends_on_text_is_left_alone() -> None:
    assert _end(ended_on_text=True, any_text=True) == ([], False)


def test_a_run_with_no_tool_call_is_left_alone() -> None:
    assert _end(tool_calls=0) == ([], False)


def test_a_run_parked_on_a_question_shows_nothing_more() -> None:
    assert _end(last_tool="ask_questions") == ([], False)
    assert _end(hitl_pending=True) == ([], False)


def test_the_update_shape_never_holds_text() -> None:
    update = SimpleNamespace(
        contents=[SimpleNamespace(type="text", text="the secret answer"),
                  SimpleNamespace(type="function_call", arguments='{"q": "x"}')],
        finish_reason="stop",
    )
    shape = ex._update_shape(update)
    assert shape == "text,function_call|stop"
    assert "secret" not in shape and "{" not in shape


def test_the_update_shape_never_raises() -> None:
    assert ex._update_shape(object()) == "none"
    assert ex._update_shape(None) == "none"


def test_keep_shape_counts_a_run_and_keeps_the_newest() -> None:
    shapes: list[list] = []
    for s in ["text", "text", "text", "function_call"]:
        ex._keep_shape(shapes, s)
    assert shapes == [["text", 3], ["function_call", 1]]
    for i in range(20):
        ex._keep_shape(shapes, f"s{i}")
    assert len(shapes) == ex._NATIVE_SHAPES_KEPT
    assert shapes[-1] == ["s19", 1]


def test_the_native_finish_calls_the_decision() -> None:
    # Fence (R7): the native finish uses the decision and logs the line.
    src = EXECUTOR.read_text(encoding="utf-8")
    finish = src.index('"executor.native_maf_stream_idle_timeout"')
    after = src[finish:finish + 6000]
    assert "_native_no_text_end(" in after
    assert '"executor.native_no_text"' in after
    assert "_keep_shape(_n_shapes, _update_shape(_u))" in src
