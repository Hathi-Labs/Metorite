"""OCR3 (task 6040, condition C2): the tool texts about reading an image.

One wording must be true with ATTACHMENT_OCR on and off. A text must never
say a tool "reads no image". A text must name OCR as a condition, never as a
promise. These tests fail when a text goes back to the old claim.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EMAIL_DIR = ROOT / "apps" / "agents" / "agent-email-assistant"
OCR_SENTENCE = "only when this server has OCR"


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
        assert "If it cannot read a file, its answer says why." in texts[name], name


def test_the_two_email_docs_hold_the_same_sentence() -> None:
    texts = _texts()
    sentence = "It reads no older .doc, .xls or .ppt file and no attached mail."
    assert sentence in texts["read_email_attachment"]
    assert sentence in texts["save_file_form"]
    ocr = re.search(r"It reads the text of a scanned PDF.*?says why\.", texts["save_file_form"])
    assert ocr and ocr.group(0) in texts["read_email_attachment"]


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
