"""What a file that the reader refuses gets (task 6040).

R7 fences named here:

* ``fonts-page`` (:class:`TestTooManyFonts`). A page with too many fonts never
  hides the other pages, pypdf never parses it, and OCR reads the PDF when no
  page gave text.
* ``old-office`` (:class:`TestAnOlderOfficeName`). A file of another kind with
  an older Office name is read, and a real binary file is refused.
* ``next-step`` (:class:`TestEachRefusalSaysWhatToDo`). Each refusal sentence
  tells the member what to do next.

Run::

    uv run pytest tests/unit/test_attachment_refusals.py -v -rs
"""
from __future__ import annotations

import ast
import inspect
import re
import time
from dataclasses import replace
from typing import Any

import pytest
from acb_skills import attachment_mail as am
from acb_skills import attachment_ocr
from acb_skills import attachment_old_office as ao
from acb_skills import attachment_text as at
from acb_skills import attachment_tools as tools
from gateway.routes.email.transport import attachments as route

from tests.unit import _xlsx_build as xb
from tests.unit.test_attachment_formats import _docx_of, _pptx
from tests.unit.test_read_attachment import _flate, _raw_pdf

#: A hang guard on a loaded runner, never a budget.
SLOW_S = 15.0


# ── 1. A PDF with too many fonts ────────────────────────────────────────────


def _pdf(*pages: tuple[int, str], cmap: bytes = b"") -> bytes:
    """A PDF with a page for each ``(font entries, text)``. Each entry names
    one font, which has the CMap *cmap*."""
    font = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica"
    if cmap:
        font += b" /ToUnicode 4 0 R"
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", font + b" >>", _flate(cmap or b" ")]
    kids = []
    for entries, text in pages:
        names = b" ".join(b"/F%d 3 0 R" % n for n in range(entries))
        objs.append(_flate(b"BT /F0 12 Tf 10 10 Td (" + text.encode() + b") Tj ET"))
        objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources "
                    b"<< /Font << " + names + b" >> >> /Contents %d 0 R >>" % len(objs))
        kids.append(b"%d 0 R" % len(objs))
    objs[1] = b"<< /Type /Pages /Kids [" + b" ".join(kids) + b"] /Count %d >>" % len(kids)
    return _raw_pdf(objs)


HEAVY = at.PDF_MAX_FONTS + 1


@pytest.fixture
def ocr(monkeypatch) -> dict[str, Any]:
    """The OCR reader with a fake child. ``answer`` is what it gives."""
    state: dict[str, Any] = {"calls": [], "answer": at.Extracted(
        text=f"{attachment_ocr.OCR_MARKER}\n[Page 1]\nwords by OCR", kind="pdf", unit="page",
        read=1, total=1, stopped=False, ocr=True)}

    async def _ocr_bounded(data: bytes, suffix: str, **kw: Any) -> Any:
        state["calls"].append((suffix, kw))
        return state["answer"]

    monkeypatch.setattr(attachment_ocr, "ocr_enabled", lambda: True)
    monkeypatch.setattr(attachment_ocr, "ocr_bounded", _ocr_bounded)
    return state


class TestTooManyFonts:
    def test_the_other_pages_still_read(self) -> None:
        got = at.extract_text(_pdf((2, "first page"), (HEAVY, "lost"), (2, "third page")), ".pdf")
        assert got.text.splitlines() == [
            "[Page 1]", "first page", "[Page 2]", at.PAGE_UNREADABLE, "[Page 3]", "third page"]
        assert (got.read, got.total, at.text_state(got)) == (3, 3, "words")

    def test_a_pdf_of_such_pages_only_is_refused(self) -> None:
        with pytest.raises(at.FontsRefused, match="too many fonts"):
            at.extract_text(_pdf((HEAVY, "a"), (HEAVY, "b")), ".pdf")

    def test_pypdf_never_parses_a_page_past_the_guard(self, monkeypatch) -> None:
        """The guard stands in front of the parse of a page, and a page that it
        refused is never parsed later, also when the others read."""
        import pypdf
        from pypdf import _font

        pages: list[int] = []
        fonts: list[int] = []
        real_text, real_font = pypdf.PageObject.extract_text, _font.Font.from_font_resource
        monkeypatch.setattr(pypdf.PageObject, "extract_text", lambda self, *a, **k: (
            pages.append(len(self["/Resources"]["/Font"])), real_text(self, *a, **k))[1])
        monkeypatch.setattr(_font.Font, "from_font_resource", classmethod(
            lambda _cls, *a: (fonts.append(1), real_font(*a))[1]))
        got = at.extract_text(_pdf((2, "first"), (HEAVY, "x"), (3, "last")), ".pdf")
        assert "first" in got.text and "last" in got.text
        assert pages == [2, 3] and len(fonts) == 5

    def test_a_few_such_pages_and_then_words_read(self) -> None:
        pages = [(HEAVY, "x")] * (at._MAX_FONT_PAGES - 1) + [(2, "the words")]
        assert "the words" in at.extract_text(_pdf(*pages), ".pdf").text

    def test_a_long_pdf_of_such_pages_is_refused_at_once(self, monkeypatch) -> None:
        """The answer keeps its next step, and never ends at the deadline."""
        seen: list[int] = []
        real = at._check_fonts
        monkeypatch.setattr(at, "_check_fonts", lambda *a: (seen.append(1), real(*a))[1])
        with pytest.raises(at.FontsRefused):
            at.extract_text(_pdf(*[(HEAVY, "x")] * 300), ".pdf")
        assert len(seen) == at._MAX_FONT_PAGES

    def test_the_read_stops_after_many_such_pages(self) -> None:
        """pypdf keeps what the guard decoded of each page. 300 of them kept
        1 GB."""
        pages = [(2, "the words"), *[(HEAVY, "x")] * 60]
        got = at.extract_text(_pdf(*pages), ".pdf")
        assert (got.read, got.total, got.stopped) == (at._MAX_FONT_PAGES_READ + 1, 61, True)
        assert "the words" in got.text

    def test_a_refused_page_decodes_no_more_than_the_cap(self, monkeypatch) -> None:
        """The guard stops at its cap. 64 fonts of 1 MB for each page once came
        to 64 MB, and a page past the guard no longer ends the file."""
        sizes: list[int] = []
        real = at._font_bytes
        monkeypatch.setattr(at, "_font_bytes", lambda *a: (sizes.append(real(*a)), sizes[-1])[1])
        cmap = b"1 beginbfchar\n" + b" " * 1_000_000 + b"endbfchar"
        with pytest.raises(at.FontsRefused):
            at.extract_text(_pdf((60, "x"), cmap=cmap), ".pdf")
        assert len(sizes) == 3

    async def test_ocr_reads_the_pages_when_it_is_on(self, ocr) -> None:
        got = await tools.parse_bounded(_pdf((HEAVY, "x")), ".pdf", deadline=99.0)
        assert got is ocr["answer"]
        assert ocr["calls"] == [(".pdf", {"deadline": 99.0})]

    async def test_a_read_with_no_ocr_gets_the_sentence(self, ocr) -> None:
        got = await tools.parse_bounded(_pdf((HEAVY, "x")), ".pdf", ocr=False)
        assert str(got) == at._TOO_MANY_FONTS and ocr["calls"] == []

    async def test_with_ocr_off_the_sentence_says_what_to_do(self, ocr, monkeypatch) -> None:
        monkeypatch.setattr(attachment_ocr, "ocr_enabled", lambda: False)
        got = await tools.parse_bounded(_pdf((HEAVY, "x")), ".pdf")
        assert str(got) == at._TOO_MANY_FONTS and ocr["calls"] == []

    @pytest.mark.parametrize("answer", ["no words", "refused"])
    async def test_a_failed_ocr_keeps_the_sentence_of_the_fonts(self, ocr, answer) -> None:
        ocr["answer"] = (replace(ocr["answer"], text="[Page 1]")
                         if answer == "no words" else attachment_ocr._FAILED)
        assert await tools.parse_bounded(_pdf((HEAVY, "x")), ".pdf") == at._TOO_MANY_FONTS

    async def test_a_busy_ocr_says_busy(self, ocr) -> None:
        ocr["answer"] = at.ReaderBusy("busy")
        got = await tools.parse_bounded(_pdf((HEAVY, "x")), ".pdf")
        assert isinstance(got, at.ReaderBusy)

    async def test_a_refusal_of_another_kind_never_starts_ocr(self, ocr) -> None:
        assert isinstance(await tools.parse_bounded(b"no pdf", ".pdf"), str)
        assert ocr["calls"] == []


# ── 2. An older Office name ─────────────────────────────────────────────────


class TestAnOlderOfficeName:
    @pytest.mark.parametrize(("suffix", "data", "kind", "words"), [
        (".xls", b"<html><body><table><tr><td>Total</td></tr></table></body></html>", "html",
         "Total"),
        (".xls", b"\r\n <TABLE><tr><td>Total</td></tr></TABLE>", "html", "Total"),
        (".xls", b"Date\tTotal\r\n1\t50\r\n", "tsv", "Date\tTotal\n1\t50"),
        (".xls", "Date\tTotal".encode("utf-16"), "tsv", "Date\tTotal"),
        (".xls", b"<?xml version='1.0'?><Workbook>Total</Workbook>", "xml", "Total"),
        (".xls", xb.workbook([("S", xb.sheet(xb.row(1, xb.inline("A1", "Total"))))]), "xlsx",
         "Total"),
        (".doc", b"{\\rtf1\\ansi Total}", "rtf", "Total"),
        (".doc", _docx_of("Total"), "docx", "Total"),
        (".doc", b"Total due: 50", "txt", "Total due: 50"),
        (".ppt", _pptx("Total"), "pptx", "Total"),
    ], ids=["html", "a-table", "tsv", "utf-16", "xml", "xlsx", "rtf", "docx", "txt", "pptx"])
    def test_a_file_of_another_kind_reads(self, suffix, data, kind, words) -> None:
        got = at.extract_text(data, suffix)
        assert got.kind == kind and words in got.text

    @pytest.mark.parametrize("suffix", sorted(at.LEGACY_OFFICE))
    @pytest.mark.parametrize("data", [
        at._OLE_MAGIC + bytes(100), b"", b"MZ\x90\x00\x03", b"\x09\x08\x10\x00\x00\x06",
        b"words and then\x00a byte", b"\x89PNG\r\n\x1a\n" + bytes(50),
    ], ids=["ole", "empty", "exe", "biff", "nul", "png"])
    def test_a_file_that_is_no_office_file_says_how_to_save_it(self, suffix, data) -> None:
        with pytest.raises(at.AttachmentRefused) as err:
            at.extract_text(data, suffix)
        assert str(err.value) == at.unsupported_sentence(suffix)


# ── 3. The next step ────────────────────────────────────────────────────────

#: The words of a sentence that tells the member what to do.
NEXT = re.compile(r"\b([Aa]sk the member|Open|Save|Try|Attach|Unpack|Give)\b")

SENTENCES = {
    "too slow": at._TOO_SLOW,
    "html": at._NOT_HTML,
    "pdf": at._NOT_PDF,
    "fonts": at._TOO_MANY_FONTS,
    "mail": am._NOT_MAIL,
    "mail parts": am._TOO_COMPLEX,
    "size": at.too_large_sentence(),
    "chat size": at.chat_too_large_sentence(),
    "chat large scan": tools._LARGE_NO_TEXT,
    "chat hand on": tools._HAND_ON_TOO_LARGE,
    "wrong content": at._wrong_content(".pdf"),
    **{f"{f.__name__} {fmt}": f(fmt) for fmt in (at._WORD, at._EXCEL)
       for f in (at._not_readable, at._not_utf8, at._too_complex, at._too_large)},
    **{f"kind {k}": at.unsupported_sentence(k) for k in (
        "", ".exe", ".heic", *at._NEXT_STEPS, *at.LEGACY_OFFICE)},
    "password": at._password(".doc"),
    "damaged": ao._damaged(".docx"),
    "route image": route._IMAGE_REASON,
    "route empty": route._EMPTY_REASON,
    "route no text": route._NO_TEXT_REASON,
    "route no page": route._NO_PAGE_REASON,
    "route busy": route._BUSY_REASON,
    "route size": route._too_large(15 * 1024 * 1024),
    "route slow": route._SLOW_FETCH,
    "route failed": route._FAILED_FETCH,
    "download": route._NO_BYTES,
}


class TestEachRefusalSaysWhatToDo:
    @pytest.mark.parametrize("name", sorted(SENTENCES))
    def test_the_sentence_has_a_next_step(self, name: str) -> None:
        text = SENTENCES[name]
        assert NEXT.search(text), text
        assert ";" not in text and text.endswith(".")

    @pytest.mark.parametrize("module", [at, am, ao],
                             ids=["attachment_text", "attachment_mail", "attachment_old_office"])
    def test_no_refusal_of_the_reader_is_missing_here(self, module) -> None:
        """A refusal that a new reader adds must be in the table above, or it
        must hold its next step in the ``raise``."""
        known = {"unsupported_sentence", "too_large_sentence", "_wrong_content",
                 "_not_readable", "_not_utf8", "_too_complex", "_too_large", "_locked",
                 "_password", "_damaged", "_secret"}
        names = {"_TOO_SLOW", "_NOT_HTML", "_NOT_PDF", "_TOO_MANY_FONTS", "_NOT_WORD",
                 "_NOT_MAIL", "_TOO_COMPLEX", "_NOT_TABLE", "_BINARY_DATA", "_PDF_PASSWORD"}
        bad = []
        for node in ast.walk(ast.parse(inspect.getsource(module))):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id in ("AttachmentRefused", "FontsRefused")):
                continue
            said = node.args[0]
            if isinstance(said, ast.Name) and said.id in names:
                continue
            if (isinstance(said, ast.Call) and isinstance(said.func, ast.Name)
                    and said.func.id in known):
                continue
            words = "".join(str(p.value) for p in ast.walk(said) if isinstance(p, ast.Constant))
            if not NEXT.search(words):
                bad.append(f"line {node.lineno}: {words or ast.unparse(said)}")
        assert bad == []

    async def test_the_sentences_of_the_pool_have_one(self, monkeypatch) -> None:
        def _bug(*_a: Any) -> Any:
            raise RuntimeError("a bug")

        monkeypatch.setattr(tools, "extract_text", _bug)
        bug = await tools.parse_bounded(b"x", ".txt")
        monkeypatch.setattr(tools, "extract_text", lambda *_a: time.sleep(0.5))
        monkeypatch.setattr(at, "DEADLINE_SECONDS", -1.9)
        slow = await tools.parse_bounded(b"x", ".txt")
        while not tools._SLOTS.acquire(blocking=False):
            time.sleep(0.05)
        tools._SLOTS.release()
        for text in (bug, slow):
            assert isinstance(text, str) and NEXT.search(text), text
