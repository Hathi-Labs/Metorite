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
TOOLS_SENTENCE = "On a server with OCR, it also reads the text of a scanned PDF"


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


def _consolidated_doc(src: str) -> str:
    """The docstring of the consolidated read_email tool, from the source."""
    start = src.index("save_file")
    chunk = src[start:]
    marker = chunk.index("It reads no older .doc")
    return _flat(chunk[marker : marker + 600])


def _texts() -> dict[str, str]:
    from acb_skills import attachment_tools

    src = (EMAIL_DIR / "agents.py").read_text(encoding="utf-8")
    email_doc = _flat(_email_agents().read_email_attachment.__doc__ or "")
    return {
        "read_email_attachment": email_doc,
        "read_email": _consolidated_doc(src),
        "instructions.md": _flat(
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
    for name in ("read_email_attachment", "read_email"):
        assert OCR_SENTENCE in texts[name], name
        assert "If it cannot read a file, its answer says why." in texts[name], name


def test_the_two_email_docs_hold_the_same_sentence() -> None:
    texts = _texts()
    sentence = "It reads no older .doc, .xls or .ppt file and no attached mail."
    assert sentence in texts["read_email_attachment"]
    assert sentence in texts["read_email"]
    ocr = re.search(r"It reads the text of a scanned PDF.*?says why\.", texts["read_email"])
    assert ocr and ocr.group(0) in texts["read_email_attachment"]


def test_instructions_tell_the_member_in_chat_for_any_unread_file() -> None:
    text = _texts()["instructions.md"]
    assert (
        "When the tool cannot read a file, tell the member in the chat, "
        "never in the reply." in text
    )


def test_read_attachment_names_ocr_as_a_condition() -> None:
    assert TOOLS_SENTENCE in _texts()["read_attachment"]


def test_no_text_promises_ocr_without_a_condition() -> None:
    texts = _texts()
    for name in ("read_email_attachment", "read_email"):
        for m in re.finditer(r"OCR", texts[name]):
            assert OCR_SENTENCE in texts[name][max(0, m.start() - 30) :], name
    assert texts["read_attachment"].count("OCR") == 1
    assert "On a server with OCR" in texts["read_attachment"]
    assert "OCR" not in texts["instructions.md"]
