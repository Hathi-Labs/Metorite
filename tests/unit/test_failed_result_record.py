"""Task 6157: the stored record of a failed tool call keeps the words that say
why it failed.

The stream event ``TOOL_CALL_RESULT`` carries a tool result cut to
``event_translator.RESULT_CAP`` (2,000 characters). The gateway stores that
event as ``chat_message.tool_events[].result`` (``chat_fold.fold_run_events``).
The error text of an MCP server (``_maf_mcp.server_error_text``) puts a long
note first and the server's words last. A cut that keeps only the head loses
the words once the text is longer than the cap.

``event_translator.capped_result`` keeps the head and the tail of a FAILED
result. A result that succeeded keeps its head, byte for byte as before. The
model reads ``content.result``, which the cut never changes.

Mutations, each red:

* cut a failed result to its head (``text[:RESULT_CAP]``)
  -> test_the_stored_record_keeps_the_server_words_past_a_long_note
* cut a successful result to its head and its tail
  -> test_a_successful_result_keeps_its_head_as_before
* make the head and the tail longer than the cap
  -> test_the_cut_never_passes_the_cap
* keep the old cut in ``executor._sub_call_events``
  -> test_a_batch_sub_run_keeps_the_tail_of_a_failed_result

Run: ``uv run pytest tests/unit/test_failed_result_record.py -q``.
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="agent_framework not installed")

from acb_common.tool_refusals import is_refusal
from gateway.chat_fold import fold_run_events
from orchestrator import _maf_mcp
from orchestrator.event_translator import (
    FAILED_CUT_MARK,
    FAILED_HEAD,
    RESULT_CAP,
    TranslationState,
    capped_result,
    translate_update,
)

#: The words of a made-up server. They must reach the stored record.
WORDS = "Field ledger_name is required. The company code QX-17 is not open."
#: A long note, as a future frame or a longer note of 6024 can make it.
LONG_NOTE = ("The error below comes from the MCP server {server}, for its tool {tool}. "
             + "This note is long on purpose. " * 50)


def _error_text(monkeypatch) -> str:
    monkeypatch.setattr(_maf_mcp, "_ERROR_WHAT", LONG_NOTE)
    error = _maf_mcp.ServerToolError(message=WORDS, code=-32602, kind="json_rpc_error",
                                     error="McpError")
    text = _maf_mcp.server_error_text("ledger-books", "ledger-books_get_ledger", error)
    # Non-vacuity: the words stand past the cap, so a cut of the head loses them.
    assert is_refusal(text)
    assert text.index(WORDS) > RESULT_CAP, text.index(WORDS)
    return text


def _result_event(text: str, exception: Any = None) -> dict[str, Any]:
    content = SimpleNamespace(type="function_result", call_id="c1", result=text,
                              exception=exception)
    events = translate_update(SimpleNamespace(role="tool", contents=[content]),
                              TranslationState(run_id="r-6157"))
    (event,) = [e for e in events if e["type"] == "TOOL_CALL_RESULT"]
    assert content.result == text, "the model's own text never changes"
    return event


def test_the_stored_record_keeps_the_server_words_past_a_long_note(monkeypatch) -> None:
    text = _error_text(monkeypatch)
    event = _result_event(text)
    assert event["success"] is False
    assert len(event["content"]) <= RESULT_CAP
    assert event["content"].startswith("Refused: The MCP tool ")
    assert event["content"].index("returned an error") < FAILED_HEAD
    assert FAILED_CUT_MARK in event["content"]
    # The block of the words, its END line and the Next line survive the cut.
    assert WORDS in event["content"]
    assert "<<<END MCP ERROR" in event["content"]
    assert event["content"].rstrip().endswith("Do not try a third time.")

    folded = fold_run_events([
        {"type": "RUN_STARTED", "runId": "r-6157"},
        {"type": "TOOL_CALL_START", "toolCallId": "c1",
         "toolCallName": "ledger-books_get_ledger"},
        event,
        {"type": "RUN_FINISHED", "runId": "r-6157"},
    ])
    assert folded is not None
    (stored,) = folded["tool_events"]
    assert stored["status"] == "error"
    assert WORDS in stored["result"], "chat_message.tool_events[].result keeps the words"


def test_today_s_error_text_fits_whole(monkeypatch) -> None:
    """With the note of today, the longest error text (600 characters of
    words) fits the cap. The stored record holds it whole, as production
    showed on 2026-12-12 (1,164 to 1,613 characters)."""
    error = _maf_mcp.ServerToolError(message="word " * 200, code=None, kind="tool_error",
                                     error="ToolExecutionException")
    text = _maf_mcp.server_error_text("ledger-books", "ledger-books_get_ledger", error)
    assert len(text) < RESULT_CAP
    assert _result_event(text)["content"] == text


def test_a_successful_result_keeps_its_head_as_before() -> None:
    text = "row " * 2000
    event = _result_event(text)
    assert event["success"] is True
    assert event["content"] == text[:RESULT_CAP]


def test_a_short_failed_result_is_whole() -> None:
    text = "Refused: The tool is not allowed in this chat."
    event = _result_event(text)
    assert event["success"] is False
    assert event["content"] == text


def test_a_failed_call_with_an_exception_keeps_its_last_line() -> None:
    """A fault's text: its last line names the fault."""
    text = "Traceback line\n" * 300 + "ValueError: the ledger is closed"
    event = _result_event("", exception=RuntimeError(text))
    assert event["success"] is False
    assert event["content"].endswith("ValueError: the ledger is closed")
    assert event["content"].startswith("Traceback line")


@pytest.mark.parametrize("size", [0, 1, RESULT_CAP - 1, RESULT_CAP, RESULT_CAP + 1, 50_000])
@pytest.mark.parametrize("success", [True, False])
def test_the_cut_never_passes_the_cap(size: int, success: bool) -> None:
    text = "".join(chr(97 + i % 26) for i in range(size))
    out = capped_result(text, success)
    assert len(out) <= RESULT_CAP
    if size <= RESULT_CAP:
        assert out == text
    elif not success:
        assert out.startswith(text[:FAILED_HEAD]) and out.endswith(text[-100:])


def test_a_batch_sub_run_keeps_the_tail_of_a_failed_result(monkeypatch) -> None:
    from orchestrator.executor import _sub_call_events

    text = _error_text(monkeypatch)
    events = _sub_call_events([
        {"id": "s1", "name": "ledger-books_get_ledger", "args": {}, "result": text,
         "success": False},
        {"id": "s2", "name": "read_rows", "args": {}, "result": "ok " * 2000,
         "success": True},
    ], agent_name="worker", run_id="r1")
    failed, ok = [e for e in events if e["type"] == "SUB_AGENT_TOOL_CALL_RESULT"]
    assert WORDS in failed["content"] and len(failed["content"]) <= RESULT_CAP
    assert ok["content"] == ("ok " * 2000)[:RESULT_CAP]
