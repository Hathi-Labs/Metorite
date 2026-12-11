"""OCR3 (task 6040, condition C2): the tool texts about reading an image.

With ATTACHMENT_OCR off, a text must never say a tool "reads no image", and it
names OCR as a condition, never as a promise. With the flag on, the same tools
say that they read a scan and an image, because "needs OCR" reads as "I cannot"
and the model then makes no call. These tests fail when a text goes back to the
old claim, or when the flag changes nothing for the model.
"""

from __future__ import annotations

import asyncio
import importlib.util
import inspect
import re
from pathlib import Path
from typing import Any

import pytest
from acb_common import get_settings

ROOT = Path(__file__).resolve().parents[2]
EMAIL_DIR = ROOT / "apps" / "agents" / "agent-email-assistant"
OCR_SENTENCE = "A scan or image needs OCR."


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _email_agents() -> object:
    spec = importlib.util.spec_from_file_location(
        "ocr_texts_email_agents", EMAIL_DIR / "agents.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _save_file_form_doc() -> str:
    """The docstring of the save_file form, as the model sees it."""
    mod = _email_agents()
    return _flat(mod._read_or_save_email_attachment.__doc__ or "")


def _files_paragraph(text: str) -> str:
    """The paragraph of instructions.md about the files of an email."""
    start = text.index("**Files of the email.**")
    end = text.find("\n\n", start)
    return _flat(text[start:end])


def _texts() -> dict[str, str]:
    from acb_skills import attachment_tools

    email_doc = _flat(_email_agents().read_email_attachment.__doc__ or "")
    return {
        "read_email_attachment": email_doc,
        "save_file_form": _save_file_form_doc(),
        "instructions.md": _files_paragraph(
            (EMAIL_DIR / "instructions.md").read_text(encoding="utf-8")
        ),
        "read_attachment": _flat(attachment_tools.read_attachment.__doc__ or ""),
    }


def test_no_text_says_it_reads_no_image() -> None:
    for name, text in _texts().items():
        assert "reads no image" not in text, name
        assert "no image" not in text, name
        assert "such as an image" not in text, name


def test_the_email_docs_say_ocr_is_a_condition() -> None:
    texts = _texts()
    for name in ("read_email_attachment", "save_file_form"):
        assert OCR_SENTENCE in texts[name], name


def test_the_two_email_docs_hold_the_same_sentence() -> None:
    texts = _texts()
    # Task 6040: it reads an attached mail now.
    sentence = "It reads no older .doc, .xls or .ppt file."
    assert sentence in texts["read_email_attachment"]
    assert sentence in texts["save_file_form"]
    assert OCR_SENTENCE in texts["read_email_attachment"]
    assert OCR_SENTENCE in texts["save_file_form"]
    for name, text in texts.items():
        assert "no attached mail" not in text, name


def test_instructions_tell_the_member_in_chat_for_any_unread_file() -> None:
    text = _texts()["instructions.md"]
    assert (
        "When the tool cannot read a file, tell the member in the chat, "
        "never in the reply." in text
    )


def test_read_attachment_keeps_its_original_text() -> None:
    # Left as it is on purpose. With OCR off and image analysis on, an OCR
    # sentence would send the model to the free tool before analyze_image.
    text = _texts()["read_attachment"]
    assert "OCR" not in text
    assert "no image" not in text


def test_no_text_promises_ocr_without_a_condition() -> None:
    texts = _texts()
    for name in ("read_email_attachment", "save_file_form"):
        for m in re.finditer(r"OCR", texts[name]):
            assert OCR_SENTENCE in texts[name][max(0, m.start() - 30) :], name
    assert "OCR" not in texts["instructions.md"]


# ── With ATTACHMENT_OCR on ──────────────────────────────────────────────────
#
# What the MODEL reads: the description of each tool as MAF builds it, the
# addendum of a Copilot agent and the instructions of the email assistant.

IT_READS = "a scan and a .png, .jpg or .jpeg image by OCR"


@pytest.fixture
def ocr(monkeypatch: pytest.MonkeyPatch):
    """Turn the flag on or off, as a restart does, with no cached prompt left."""
    from orchestrator import _tool_injection as ti

    def _set(on: bool) -> None:
        monkeypatch.setattr(get_settings(), "attachment_ocr", on, raising=False)
        ti._build_injected_tools_addendum.cache_clear()

    yield _set
    ti._build_injected_tools_addendum.cache_clear()


def _described(tools: list[Any]) -> dict[str, str]:
    """The description of each tool in the request, by name."""
    from orchestrator._tool_injection import _as_agent_tools

    return {t.name: _flat(t.description) for t in _as_agent_tools(tools)}


def _email_tool(monkeypatch: pytest.MonkeyPatch, save: bool) -> dict[str, Any]:
    from acb_skills import chat_inputs

    monkeypatch.setattr(chat_inputs, "save_attachment_on", lambda *_a: save)
    mod = _email_agents()
    found = [fn for fn in mod._agent_tools() if fn.__name__ == "read_email_attachment"]
    assert len(found) == 1
    return {"fn": found[0], "text": _described(found)["read_email_attachment"]}


@pytest.mark.parametrize("save", [False, True], ids=["read", "read-or-save"])
def test_the_mail_tool_says_what_it_reads_with_ocr_on(monkeypatch, ocr, save: bool) -> None:
    ocr(False)
    off = _email_tool(monkeypatch, save)
    assert OCR_SENTENCE in off["text"] and IT_READS not in off["text"]
    ocr(True)
    on = _email_tool(monkeypatch, save)
    assert IT_READS in on["text"] and OCR_SENTENCE not in on["text"]
    # One sentence differs, and nothing else of the tool.
    assert on["text"].replace(f"It reads {IT_READS}.", OCR_SENTENCE) == off["text"]
    assert inspect.signature(on["fn"]) == inspect.signature(off["fn"])
    assert on["fn"].__tool_risk__ == off["fn"].__tool_risk__
    assert inspect.iscoroutinefunction(on["fn"])


def test_the_chat_tools_send_a_scan_to_the_free_reader_with_ocr_on(ocr) -> None:
    from acb_skills import attachment_tools as tools

    ocr(False)
    assert tools.chat_file_tools() == [tools.read_attachment, tools.analyze_image]
    off = _described(tools.chat_file_tools())
    ocr(True)
    made = tools.chat_file_tools()
    on = _described(made)
    assert [fn.__name__ for fn in made] == ["read_attachment", "analyze_image"]
    assert on["read_attachment"].replace(f" It reads {IT_READS}.", "") == off["read_attachment"]
    assert IT_READS in on["read_attachment"]
    look = on["analyze_image"]
    assert "call read_attachment first, because it costs no credits" in look
    assert "only when read_attachment gives none" in look
    assert "to read its text" not in look and "to read its text" in off["analyze_image"]
    for word in ("describe", "error in a screenshot", "task description", "attach, file, forward"):
        assert word in look, word


def test_a_run_holds_the_form_that_the_flag_gives(ocr) -> None:
    """The list that the injection gives to every agent, and not the helper."""
    from orchestrator import _tool_injection as ti

    for on in (False, True):
        ocr(on)
        held = {getattr(fn, "__name__", ""): fn for fn in ti._collect_injectable_platform_tools()}
        assert (IT_READS in _flat(held["read_attachment"].__doc__)) is on
        assert ("call read_attachment first" in _flat(held["analyze_image"].__doc__)) is on


def test_the_form_of_a_tool_is_the_tool(ocr) -> None:
    """The model sees the same parameters, and the call runs the same body."""
    from acb_skills import attachment_tools as tools
    from orchestrator._tool_injection import _as_agent_tools

    ocr(False)
    off = {t.name: t.parameters() for t in _as_agent_tools(tools.chat_file_tools())}
    ocr(True)
    assert {t.name: t.parameters() for t in _as_agent_tools(tools.chat_file_tools())} == off
    got = asyncio.run(tools.chat_file_tools()[0]("note.png"))
    assert got == asyncio.run(tools.read_attachment("note.png"))


def test_a_tool_list_is_the_same_on_each_turn(ocr) -> None:
    """The prompt cache needs it: the same objects, and so the same text."""
    from acb_skills import attachment_tools as tools

    ocr(True)
    first, second = tools.chat_file_tools(), tools.chat_file_tools()
    assert [id(fn) for fn in first] == [id(fn) for fn in second]


@pytest.mark.parametrize("sub_agent", [False, True], ids=["full", "compact"])
def test_the_addendum_follows_the_flag(ocr, sub_agent: bool) -> None:
    from acb_skills import addendum
    from orchestrator import _tool_injection as ti

    scope = frozenset({"read_attachment", "analyze_image"})

    def _text() -> str:
        return ti._build_injected_tools_addendum(
            is_sub_agent=sub_agent, effective_scope=scope, image_org_on=True)

    ocr(False)
    off = _text()
    # With no cache_clear: the flag is in the key of the cache.
    get_settings().attachment_ocr = True
    on = _text()
    assert addendum.IMAGE_CALL_RULE in off and addendum.IMAGE_CALL_RULE not in on
    assert addendum.IMAGE_CALL_RULE_OCR in on and addendum.IMAGE_CALL_RULE_OCR not in off
    assert ".png, .jpg or .jpeg image" in on.split("analyze_image(")[0]
    assert "OCR" not in off
    get_settings().attachment_ocr = False
    assert _text() == off


def test_the_instructions_of_the_mail_assistant_follow_the_flag(ocr) -> None:
    ocr(False)
    off = _email_agents()._instructions(False)
    assert "OCR" not in _flat(off).split("## Reading an attachment")[1][:700]
    ocr(True)
    on = _email_agents()._instructions(False)
    assert IT_READS in _flat(on).split("## Reading an attachment")[1][:700]
    assert len(on) - len(off) < 100


def test_no_text_for_the_model_says_that_it_cannot_with_ocr_on(monkeypatch, ocr) -> None:
    from acb_skills import attachment_tools as tools

    ocr(True)
    texts = {
        **_described(tools.chat_file_tools()),
        "mail": _email_tool(monkeypatch, False)["text"],
        "mail, save": _email_tool(monkeypatch, True)["text"],
        "mail rules": _flat(_email_agents()._instructions(False)),
    }
    for name, text in texts.items():
        for wrong in ("needs OCR", "reads no image", "no OCR", "cannot read the text of an image"):
            assert wrong not in text, (name, wrong)
