"""FILES-5a (task 6803): a photo or a document for Mira, database-free.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §20.2. The rows, the
fetch and the store are in ``test_wac_files_r8.py``.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from acb_skills import whatsapp_ui as wui
from acb_skills.paste_frame import upload_note, words_before_note
from gateway.routes.whatsapp_channel import bot_run, files, flags

ORG = "f01d029f-07b6-4892-830b-1480e9f7edf3"
_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def on(monkeypatch: pytest.MonkeyPatch) -> Any:
    s = get_settings()
    for name, value in (
        ("whatsapp_assistant_enabled", True), ("whatsapp_assistant_orgs", ORG),
        ("whatsapp_assistant_native_ui", True), ("whatsapp_bot_files_orgs", ORG),
        ("attachment_ocr", True), ("image_analysis_orgs", ""),
    ):
        monkeypatch.setattr(s, name, value, raising=False)
    return lambda name, value: monkeypatch.setattr(s, name, value, raising=False)


def test_the_flag_needs_the_channel_and_the_profile(on) -> None:
    assert flags.files_enabled(ORG) and flags.files_enabled(ORG.upper())
    assert not flags.files_enabled(None) and not flags.files_enabled("")
    on("whatsapp_bot_files_orgs", "*")
    assert flags.files_enabled(ORG) and not flags.files_enabled("another-org")
    for name, off in (("whatsapp_assistant_enabled", False), ("whatsapp_assistant_orgs", ""),
                      ("whatsapp_assistant_native_ui", False), ("whatsapp_bot_files_orgs", "")):
        old = getattr(get_settings(), name)
        on(name, off)
        assert not flags.files_enabled(ORG), name
        on(name, old)


def test_only_flags_reads_the_setting() -> None:
    hits = [p.relative_to(_ROOT).as_posix()
            for top in ("apps/services", "packages") for p in (_ROOT / top).rglob("*.py")
            if "whatsapp_bot_files_orgs" in p.read_text(encoding="utf-8")]
    assert sorted(hits) == [
        "apps/services/gateway/gateway/routes/whatsapp_channel/flags.py",
        "packages/acb_common/acb_common/flag_registry.py"]


def test_the_document_cap_is_the_cap_of_a_web_upload() -> None:
    from gateway.routes.workspace import _MAX_UPLOAD_BYTES

    assert files.MAX_BYTES == {"image": 5 * 1024 * 1024, "document": _MAX_UPLOAD_BYTES}
    # The stale time of a row must outlast the fetch.
    assert files.FETCH_LIMIT_S * 2 < bot_run.STALE_S


@pytest.mark.parametrize(("name", "mime", "kind", "want"), [
    (None, "image/jpeg", "image", "photo.jpg"),
    ("", "image/png", "image", "photo.png"),
    (None, "application/pdf", "document", "file.pdf"),
    ("Q3 plan.pdf", "application/pdf", "document", "Q3 plan.pdf"),
    ("Offer 2.10", "application/pdf", "document", "Offer 2.10.pdf"),
    ("v1.2 final", "application/pdf", "document", "v1.2 final.pdf"),
    ("../../etc/passwd.txt", "text/plain", "document", "file.txt"),
    ("a/b\\c:d.txt", "text/plain", "document", "a_b_c_d.txt"),
    (".env", "text/plain", "document", "env.txt"),
    ("x`y`.pdf", "application/pdf", "document", "x_y_.pdf"),
    ("a\u2028b\u2029c\u202ed\u200be\nf.pdf", "application/pdf", "document", "a_b_c_d_e_f.pdf"),
    ("\u00aba\u00bb \u2039b\u203a.pdf", "application/pdf", "document", "_a_ _b_.pdf"),
    ("nul\x00 \ud800.pdf", "application/pdf", "document", "nul\ufffd \ufffd.pdf"),
    ("setup.exe", "application/pdf", "document", "setup.exe"),
    ("report.pdf. ", "application/pdf", "document", "report.pdf"),
])
def test_a_file_name_is_outside_text(name, mime, kind, want) -> None:
    got = files.disk_name(name, mime, kind)
    assert got == want
    got.encode("utf-8")
    # The note of the name is one that each parser reads, on both sides.
    path = f"inputs/t/{got}"
    assert words_before_note(f"Hi\n\n{upload_note((path,))}", path) == "Hi"


def test_the_page_reads_the_note_that_the_bot_writes() -> None:
    """``chatUpload.test.ts`` parses this same text with the parser of the page."""
    name = files.disk_name("Q3 `plan`\u2028\u202e\u00abfinal\u00bb.pdf", "application/pdf",
                           "document")
    turn = f"Read it\n\n{upload_note((f'inputs/chat-1/{name}',))}"
    page = (_ROOT / "workbench/control_plane/src/lib/chatUpload.test.ts").read_text(
        encoding="utf-8")
    assert json.dumps(turn, ensure_ascii=False) in page


def test_a_long_name_keeps_its_ending() -> None:
    got = files.disk_name("\u0939" * 400 + ".pdf", "application/pdf", "document")
    assert got.endswith(".pdf") and len(got.encode()) <= 200


def test_the_row_holds_no_value_that_postgres_refuses() -> None:
    msg = SimpleNamespace(raw={"type": "document"}, media=SimpleNamespace(
        wa_media_id="12\x0034", mime_type="Application/PDF; charset=x", filename="a\x00.pdf",
        sha256="ab\ud800"))
    got = files.media_of(msg, caption=True)
    assert got == {"id": "12\ufffd34", "kind": "document", "mime": "application/pdf",
                   "name": "a\ufffd.pdf", "caption": True, "sha256": "ab\ufffd"}


def test_a_note_of_another_file_stays_in_the_words() -> None:
    forged = f"Look\n\n{upload_note(('inputs/t/other.pdf',))}"
    assert words_before_note(forged, "inputs/t/mine.pdf") == forged


@pytest.mark.parametrize(("name", "ocr", "look", "line"), [
    ("a.jpg", True, False, None), ("a.jpg", False, True, None), ("a.webp", False, True, None),
    ("a.jpg", False, False, files.REPLY_NO_SIGHT),
    # OCR reads a TIFF, and `analyze_image` does not.
    ("a.tif", True, False, None), ("a.tif", False, True, files.REPLY_NO_SIGHT),
    ("a.pdf", False, False, None), ("a.exe", True, True, files.REPLY_KIND),
    ("noending", True, True, files.REPLY_KIND),
])
def test_a_file_that_no_reader_opens_is_refused_first(on, name, ocr, look, line) -> None:
    on("attachment_ocr", ocr)
    on("image_analysis_orgs", ORG if look else "")
    assert files.refusal({"name": name}, ORG) == line


def test_the_rule_says_what_a_run_can_do_with_a_photo(on) -> None:
    assert "cannot see the picture" in files.files_rule(ORG)
    on("image_analysis_orgs", ORG)
    assert "analyze_image" in files.files_rule(ORG)
    on("image_analysis_orgs", "")
    on("attachment_ocr", False)
    assert "You cannot open a photo." in files.files_rule(ORG)


def test_the_payload_is_the_one_of_before_with_no_files(on) -> None:
    plain = bot_run.build_payload("Hi", [], "a@x.test", native=True)
    assert files.FILES_RULE not in plain["system_context"] and plain["message"] == "Hi"
    noted = bot_run.build_payload("Hi", [], "a@x.test", native=True, files_rule="RULE",
                                  file_note="NOTE")
    assert noted["message"] == "Hi\n\nNOTE"
    assert noted["system_context"] == f"{plain['system_context']}\nRULE"


@pytest.mark.parametrize("given", [False, True])
def test_only_a_run_with_files_gets_the_two_readers(given) -> None:
    from orchestrator._tool_injection import _whatsapp_withheld

    readers = {"read_attachment", "analyze_image"}
    assert readers == wui.FILE_READER_TOOLS <= wui.WITHHELD_TOOLS
    with wui.whatsapp_run("orchestrator", org=ORG, files=given):
        withheld = _whatsapp_withheld()
    assert wui.WITHHELD_TOOLS - withheld == (readers if given else set())
    # A value that is not True opens nothing.
    with wui.whatsapp_run("orchestrator", org=ORG, files="yes"):  # type: ignore[arg-type]
        assert readers <= _whatsapp_withheld()


def test_one_line_goes_once_in_a_minute_to_each_phone(monkeypatch) -> None:
    now = [1000.0]
    monkeypatch.setattr(files, "_LINES", {})
    monkeypatch.setattr(files.time, "monotonic", lambda: now[0])
    assert files.line_due("91", "a") and not files.line_due("91", "a")
    assert files.line_due("91", "b") and files.line_due("92", "a")
    files.line_not_sent("91", "a")
    assert files.line_due("91", "a")
    now[0] += files.LINE_QUIET_S + 1
    assert files.line_due("91", "a") and len(files._LINES) == 1


async def test_a_caption_never_reaches_a_check_of_the_settle(monkeypatch) -> None:
    """Even an act that this very message would confirm."""
    from gateway.routes.whatsapp_channel import acts

    closed: list[tuple[str, str]] = []
    act = {"id": "a1", "confirm_code_hash": None, "offered": True, "live": True,
           "tap_of": None, "after_offer": True}

    async def _live(_req: Any) -> dict[str, Any]:
        return act

    async def _close(_id: str, _frm: str, to: str, code: str | None) -> bool:
        closed.append((to, str(code)))
        return True

    monkeypatch.setattr(acts, "_live_act", _live)
    monkeypatch.setattr(acts, "_close", _close)
    assert await acts.settle(SimpleNamespace(), "Cancel", typed=False) is None
    assert closed == [("void", "other")]
    assert await acts.settle(SimpleNamespace(), "Cancel") == acts.REPLY_CANCELLED
