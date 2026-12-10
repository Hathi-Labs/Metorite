"""Task 5843: the step lines of a long chat turn.

Spec: ``project-docs/specs/projects_ai_chat.md`` §24.13 and
``project-docs/specs/agent_writing_voice.md`` §12. Module:
``acb_skills.step_narration``, glue in ``orchestrator.executor``
(``_step_narration_slot``, ``_step_narration_block``), the rule text
``acb_llm.voice.STEP_NARRATION_RULE``, and the label in
``gateway.chat_fold.LABEL_EVENTS``.

These tests hold each rule:

1. The flag is empty by default, its one reader fails closed, and it is named
   in each place of a flag.
2. The event is one fixed label with no text, and it is no answer event.
3. ONE decision per run: only the orchestrator, in the member's own web chat,
   not delegated, not a batch run, and the flag on the bound org.
4. The rule reaches the per-turn context only for a run that the decision
   bound, by its run id. With the flag off the context is byte for byte the
   same. CORE and the agent block do not change.
5. The real stream sends the label right after the first phase line, as a
   direct yield, and sends nothing with the flag off.
6. The fold keeps the label and every segment, so a reload folds the same
   step lines. A run of labels alone saves no row.

Mutations this file catches (R7), each red before the restore:

* the default of the flag is not empty -> ``test_the_flag_is_empty_by_default``;
* the reader opens on a fault -> ``test_the_reader_fails_closed``;
* the event carries text -> ``test_the_event_is_one_fixed_label``;
* ``_is_answer_event`` counts the label -> ``test_the_label_is_no_answer``;
* the decision opens for a WhatsApp, delegated or other-agent run ->
  ``test_the_decision_takes_the_web_chat_of_the_orchestrator_only``;
* the rule reaches a run with no binding, or another run id ->
  ``test_the_rule_needs_the_binding_of_this_run``;
* the flag off changes the context -> ``test_flag_off_keeps_the_context_bytes``;
* the rule moves into CORE or an overlay -> ``test_the_core_and_the_agent_block_do_not_change``;
* the spec drifts from the code -> ``test_the_spec_copies_the_rule``;
* the label goes through ``_nq`` or after the setup ->
  ``test_the_stream_yields_the_label_once_right_after_the_phase``;
* the fold drops the label or a step line ->
  ``test_the_fold_keeps_the_label_and_every_segment``;
* a row of labels alone is saved -> ``test_a_row_of_labels_alone_is_no_answer``.

Hermetic: no SQL runs here, so R8 binds nothing.
"""
from __future__ import annotations

import inspect
import json
from pathlib import Path
from typing import Any

import pytest
from acb_common.settings import get_settings
from acb_skills import step_narration as sn
from orchestrator import executor as ex

from tests.unit.test_profile_used_event import (
    MARK,
    _StubAgent,
    _text,
    stream,  # noqa: F401 — a fixture, used by name
)

ROOT = Path(__file__).resolve().parents[2]
FLAG = "CHAT_STEP_NARRATION_ORGS"
ORG = "org-5843"
STUB_ORG = "org-pz20b-probe"


@pytest.fixture(autouse=True)
def _fresh_settings():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _set_flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "chat_step_narration_orgs", value)


# ── 1. The flag ──────────────────────────────────────────────────────────────


def test_the_flag_is_empty_by_default(monkeypatch) -> None:
    from acb_common.settings import Settings

    assert Settings.model_fields["chat_step_narration_orgs"].default == ""
    _set_flag(monkeypatch, "")
    assert not sn.step_narration_on("org-a")
    _set_flag(monkeypatch, " x , ORG-A ")
    assert sn.step_narration_on("org-a")
    assert not sn.step_narration_on("org-b")
    _set_flag(monkeypatch, "*")
    assert sn.step_narration_on("org-b")


def test_the_reader_reads_the_bound_tenant(monkeypatch) -> None:
    from acb_common.db import bind_tenant, release_tenant

    _set_flag(monkeypatch, "org-a")
    assert not sn.step_narration_on(None), "no bound tenant: off"
    token = bind_tenant("org-a")
    try:
        assert sn.step_narration_on(None)
    finally:
        release_tenant(token)


def test_the_reader_fails_closed(monkeypatch) -> None:
    import acb_common

    def broken() -> Any:
        raise RuntimeError("settings unreadable")

    monkeypatch.setattr(acb_common, "get_settings", broken)
    assert sn.step_narration_on("org-a") is False


def test_the_flag_is_named_in_each_place_of_a_flag() -> None:
    from acb_common import env_guard
    from gateway import flag_reload

    env = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert f"\n{FLAG}=\n" in env
    # Only the operator writes it: no tenant route may set it.
    assert env_guard.is_platform_env(FLAG)
    assert flag_reload.reloadable(FLAG)
    assert f"`{FLAG}`" in (ROOT / "docs/flag_reload.md").read_text(encoding="utf-8")


# ── 2. The event ─────────────────────────────────────────────────────────────


def test_the_event_is_one_fixed_label() -> None:
    from acb_skills.progress_notice import EVENT as PROGRESS_EVENT
    from acb_skills.run_phase import EVENT as PHASE_EVENT

    assert sn.EVENT == "step_narration"
    assert sn.EVENT not in (PROGRESS_EVENT, PHASE_EVENT), "the BFF and the fold drop those"
    assert sn.narration_event() == {
        "type": "CUSTOM", "name": "step_narration", "value": {"on": True}}
    assert sn.narration_event() is not sn.narration_event(), "a fresh dict each time"


def test_the_label_is_no_answer() -> None:
    hold = ex._ProfileMarkHold(dict(MARK))
    assert ex._is_answer_event(sn.narration_event()) is False
    assert hold.after(sn.narration_event()) == ()


# ── 3. One decision per run ─────────────────────────────────────────────────


def _slot(agent: str = "orchestrator", *, org: str | None = ORG, delegated: bool = False,
          shows_cards: bool = True, batch_thread: bool = False) -> bool:
    return ex._step_narration_slot(
        agent, organization_id=org, delegated=delegated,
        shows_cards=shows_cards, batch_thread=batch_thread)


def test_the_decision_takes_the_web_chat_of_the_orchestrator_only(monkeypatch) -> None:
    from acb_common.db import bind_tenant, release_tenant

    _set_flag(monkeypatch, ORG)
    token = bind_tenant(ORG)
    try:
        assert _slot() is True
        assert _slot("email-assistant") is False, "another agent"
        assert _slot(delegated=True) is False, "a delegated run"
        assert _slot(batch_thread=True) is False, "a batch run (WhatsApp)"
        assert _slot(shows_cards=False) is False, "a client that draws no card"
        assert _slot(org="org-other") is False, "not the bound tenant"
        assert _slot(org=None) is False
        _set_flag(monkeypatch, "")
        assert _slot() is False, "flag off"
    finally:
        release_tenant(token)


def test_a_broken_reader_gives_no_decision(monkeypatch) -> None:
    from acb_common.db import bind_tenant, release_tenant

    def boom(*_a: Any) -> bool:
        raise RuntimeError("reader down")

    monkeypatch.setattr(sn, "step_narration_on", boom)
    token = bind_tenant(ORG)
    try:
        assert _slot() is False
    finally:
        release_tenant(token)


# ── 4. The rule in the per-turn context ─────────────────────────────────────


@pytest.fixture
def bound_run(monkeypatch):
    """A bound tenant and a run context, with a fixed date line."""
    from acb_common import today
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    monkeypatch.setattr(today, "today_line", lambda **_k: "Now: Wednesday 9 December 2026.")
    token = bind_tenant(ORG)
    try:
        with artifact_context_scope():
            def bind(**extra: Any) -> None:
                bind_artifact_context(session_id="s-1", run_id="r-1", **extra)
            yield bind
    finally:
        release_tenant(token)


def test_the_rule_needs_the_binding_of_this_run(monkeypatch, bound_run) -> None:
    from acb_llm.voice import STEP_NARRATION_RULE

    _set_flag(monkeypatch, ORG)
    bound_run()
    assert ex._step_narration_block("orchestrator") == "", "no binding: no rule"
    bound_run(step_narration="r-0")
    assert ex._step_narration_block("orchestrator") == "", "the binding of another run"
    bound_run(step_narration="r-1", batch_thread=True)
    assert ex._step_narration_block("orchestrator") == "", "a batch run"
    bound_run(step_narration="r-1")
    assert ex._step_narration_block("email-assistant") == "", "another agent"
    assert ex._step_narration_block("orchestrator") == STEP_NARRATION_RULE
    _set_flag(monkeypatch, "")
    assert ex._step_narration_block("orchestrator") == "", "a flag turned off drops it at once"


def test_flag_off_keeps_the_context_bytes(monkeypatch, bound_run) -> None:
    """The flag off: the same parts as a run with no binding. The flag on:
    the same parts with ONE rule right after the language rule."""
    from acb_common.assistant_profile import LANGUAGE_RULE_LINE
    from acb_llm.voice import STEP_NARRATION_RULE

    bound_run()
    _set_flag(monkeypatch, "")
    before = ex._context_preamble_parts({}, {}, "orchestrator")
    bound_run(step_narration="r-1")
    off = ex._context_preamble_parts({}, {}, "orchestrator")
    assert off == before
    assert STEP_NARRATION_RULE not in "\n".join(off)

    _set_flag(monkeypatch, ORG)
    on = ex._context_preamble_parts({}, {}, "orchestrator")
    at = on.index(LANGUAGE_RULE_LINE) + 1
    assert on[at] == STEP_NARRATION_RULE
    assert on[:at] + on[at + 1:] == off
    assert on.count(STEP_NARRATION_RULE) == 1


def test_the_core_and_the_agent_block_do_not_change() -> None:
    from acb_llm import voice

    assert voice.STEP_NARRATION_RULE not in voice.CORE
    assert voice.STEP_NARRATION_RULE not in "\n".join(voice.OVERLAYS.values())
    assert voice.STEP_NARRATION_RULE not in voice.voice_prompt(voice.AGENT, role="chief_of_staff")
    assert voice.STEP_NARRATION_RULE not in voice.core_prompt()


def test_the_rule_is_the_owners_rule() -> None:
    from acb_llm.voice import STEP_NARRATION_RULE, voice_lint
    from acb_skills.step_narration import STEP_LINE_PREFIX

    # Fix round 2: the rule names the mark, and keeps the answer unmarked.
    for words in ("three or more steps", f"starts with {STEP_LINE_PREFIX}",
                  "in the same response as your next tool call",
                  "Never put the answer, a list or a table in a step line",
                  "No tool names", "no step line before the first step", "no repeat",
                  "never quote mail or file text", "A one-step question gets no step line",
                  "The answer is your normal text at the end, with no mark"):
        assert words in STEP_NARRATION_RULE, words
    assert "—" not in STEP_NARRATION_RULE
    assert voice_lint(STEP_NARRATION_RULE) == []


def test_the_spec_copies_the_rule() -> None:
    from acb_llm.voice import STEP_NARRATION_RULE

    spec = (ROOT / "project-docs/specs/agent_writing_voice.md").read_text(encoding="utf-8")
    section = spec.split("## 12. The step lines of a long chat turn", 1)[1]
    fence = "`" * 3
    block = section.split(fence + "text\n", 1)[1].split("\n" + fence, 1)[0]
    assert block == STEP_NARRATION_RULE


# ── 5. The real stream ──────────────────────────────────────────────────────


def _labels(events: list[dict[str, Any]]) -> list[int]:
    return [i for i, e in enumerate(events)
            if e.get("type") == "CUSTOM" and e.get("name") == sn.EVENT]


def test_the_stream_yields_the_label_once_right_after_the_phase() -> None:
    """The source half: one decision, one direct yield right after the first
    phase line, and one bind right after the bind of the run context."""
    src = inspect.getsource(ex.run_agent_stream)
    assert src.count("_step_narration_slot(") == 1
    assert src.count("_step_narration.narration_event()") == 1
    gathering = src.index("_phases.line(_run_phase.GATHERING)")
    label = src.index("yield _sse(_step_narration.narration_event())")
    assert gathering < label < src.index("await _assert_may_run_agent(agent_name)")
    assert src.index("bind_artifact_context(") < src.index("_STEP_NARRATION_KEY: run_id")
    assert "_nq(_step_narration" not in src


def test_a_run_that_is_no_web_chat_of_the_orchestrator_sends_no_label(stream, monkeypatch) -> None:  # noqa: F811
    _set_flag(monkeypatch, "*")
    # The flag names every org, but the stub run is no web chat of the
    # orchestrator, so the decision is off. The flag off is
    # test_the_decision_takes_the_web_chat_of_the_orchestrator_only.
    events = stream(_StubAgent([_text("Hello.")]))
    assert _labels(events) == []
    assert events[-1]["type"] == "RUN_FINISHED"


def test_the_decision_sends_the_label_before_any_output(stream, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(ex, "_step_narration_slot", lambda *_a, **_k: True)
    events = stream(_StubAgent([_text("Hello "), _text("Ana.")]))
    (at,) = _labels(events)
    started = next(i for i, e in enumerate(events) if e.get("type") == "RUN_STARTED")
    first = next(i for i, e in enumerate(events) if e.get("type") == "TEXT_MESSAGE_CONTENT")
    assert started < at < first
    assert events[at]["value"] == {"on": True}
    # The profile mark still waits for the first answer event, not the label.
    (mark,) = [i for i, e in enumerate(events) if e.get("name") == MARK["name"]]
    assert mark == first + 1
    assert events[-1]["type"] == "RUN_FINISHED"


# ── 6. The save ─────────────────────────────────────────────────────────────


def _multi_step_run() -> list[dict[str, Any]]:
    """A flag-on run: step, line, step, line, step, answer."""
    def tool(tid: str, name: str) -> list[dict[str, Any]]:
        return [
            {"type": "TOOL_CALL_START", "toolCallId": tid, "toolCallName": name},
            {"type": "TOOL_CALL_ARGS", "toolCallId": tid, "delta": "{}"},
            {"type": "TOOL_CALL_RESULT", "toolCallId": tid, "content": "ok", "success": True},
        ]

    def text(mid: str, words: str) -> list[dict[str, Any]]:
        return [
            {"type": "TEXT_MESSAGE_START", "messageId": mid, "role": "assistant"},
            {"type": "TEXT_MESSAGE_CONTENT", "messageId": mid, "delta": words},
            {"type": "TEXT_MESSAGE_END", "messageId": mid},
        ]

    return [
        {"type": "RUN_STARTED"}, sn.narration_event(),
        *tool("t-1", "search_company"),
        *text("m-1", "[step] Found 4 purchase orders from Lutz. Now opening the newest one."),
        *tool("t-2", "read_email"),
        *text("m-2", "[step] The newest is PO-1182. Now checking the price list."),
        *tool("t-3", "search_company"),
        *text("m-3", "The price on PO-1182 is 4,250 for each unit."),
        {"type": "RUN_FINISHED"},
    ]


def test_the_fold_keeps_the_label_and_every_segment() -> None:
    from gateway.chat_fold import fold_run_events

    row = fold_run_events(_multi_step_run()) or {}
    texts = [s["text"] for s in row["agent_state"]["segments"]]
    assert texts == [
        "[step] Found 4 purchase orders from Lutz. Now opening the newest one.",
        "[step] The newest is PO-1182. Now checking the price list.",
        "The price on PO-1182 is 4,250 for each unit.",
    ]
    assert [e["name"] for e in row["custom_events"]] == ["step_narration"]
    assert row["custom_events"][0]["value"] == {"on": True}
    # The tools carry the count of segments at their start: the client's rule.
    assert [t.get("segmentCutoff") for t in row["tool_events"]] == [None, 1, 2]
    # Fix round 2: the flat mirror (Copy, the chat list, the memory text)
    # holds the answer. The marked step lines stay in the segments only.
    assert row["content"] == "The price on PO-1182 is 4,250 for each unit."


def test_the_fold_of_a_flag_off_run_is_unchanged() -> None:
    from gateway.chat_fold import fold_run_events

    with_label = fold_run_events(_multi_step_run()) or {}
    plain = fold_run_events([e for e in _multi_step_run() if e.get("name") != sn.EVENT]) or {}
    assert plain["custom_events"] == []

    def rest(row: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in row.items() if k not in ("custom_events", "content")}

    assert rest(with_label) == rest(plain)
    # With no label, the marks stay in the flat text, byte for byte as before.
    assert plain["content"].startswith("[step] Found 4 purchase orders")
    assert with_label["content"] == "The price on PO-1182 is 4,250 for each unit."


def test_a_row_of_labels_alone_is_no_answer() -> None:
    from gateway.chat_fold import LABEL_EVENTS, fold_run_events

    assert sn.EVENT in LABEL_EVENTS
    assert fold_run_events([
        {"type": "RUN_STARTED"}, sn.narration_event(), {"type": "RUN_ERROR"},
    ]) is None


def test_the_browser_twin_names_the_label() -> None:
    """``LABEL_EVENTS`` of ``lib/assistantCheckpoint.ts`` names it too, so the
    proxy's checkpoint of a failed turn saves no row either."""
    ts = (ROOT / "workbench/control_plane/src/lib/assistantCheckpoint.ts").read_text(encoding="utf-8")
    assert "STEP_NARRATION_EVENT" in ts.split("export const LABEL_EVENTS", 1)[1].split("\n", 1)[0]
    lib = (ROOT / "workbench/control_plane/src/lib/stepNarration.ts").read_text(encoding="utf-8")
    assert f'STEP_NARRATION_EVENT = {json.dumps(sn.EVENT)}' in lib


def test_the_strip_of_the_saved_text() -> None:
    """The twin of ``stripStepLines`` (``lib/stepNarration.ts``): the same cases."""
    from acb_skills.step_narration import STEP_LINE_PREFIX, strip_step_lines

    assert STEP_LINE_PREFIX == "[step] "
    assert strip_step_lines("[step] Found 4.\n\n[Step] Now 2.\n\nThe price is 4,250.") == "The price is 4,250."
    assert strip_step_lines("No mark here.\n") == "No mark here.\n"
    assert strip_step_lines("[step] The price is 4,250.") == "The price is 4,250."
    assert strip_step_lines("a [step] b") == "a [step] b"
    ts = (ROOT / "workbench/control_plane/src/lib/stepNarration.ts").read_text(encoding="utf-8")
    assert f'STEP_LINE_PREFIX = "{STEP_LINE_PREFIX}"' in ts


def test_the_shared_cases_of_the_mark() -> None:
    """Fix round 3: the cases of ``tests/fixtures/step_line_cases.json``, which
    ``stripStepLines`` in ``stepNarration.test.ts`` runs too. A mark counts
    only at the very start of a line, then a space, outside a code block. So
    a quoted line (E2), a line in a code block (E7) and a link (E8) stay."""
    from acb_skills.step_narration import strip_step_lines

    doc = json.loads((ROOT / "tests/fixtures/step_line_cases.json").read_text(encoding="utf-8"))
    names = [c["name"] for c in doc["cases"]]
    for tag in ("E2", "E4", "E7", "E8", "E9"):
        assert any(n.startswith(tag) for n in names), tag
    for case in doc["cases"]:
        assert strip_step_lines(case["text"]) == case["strip"], case["name"]


def test_the_fold_keeps_a_quoted_line_and_a_code_block_of_an_answer() -> None:
    """E2 and E7 through the real fold of a labelled run: the flat content
    keeps the answer whole."""
    from gateway.chat_fold import fold_run_events

    answer = "Write each line like this:\n> [step] Found 4 orders.\n```\n[step] Found 4.\n```"
    row = fold_run_events([
        {"type": "RUN_STARTED"}, sn.narration_event(),
        {"type": "TOOL_CALL_START", "toolCallId": "t-1", "toolCallName": "find_tasks"},
        {"type": "TOOL_CALL_RESULT", "toolCallId": "t-1", "content": "ok", "success": True},
        {"type": "TEXT_MESSAGE_START", "messageId": "m-1", "role": "assistant"},
        {"type": "TEXT_MESSAGE_CONTENT", "messageId": "m-1", "delta": answer},
        {"type": "TEXT_MESSAGE_END", "messageId": "m-1"},
        {"type": "RUN_FINISHED"},
    ]) or {}
    assert row["content"] == answer
