"""What a file that the reader refuses gets (task 6040).

R7 fences named here:

* ``fonts-page`` (:class:`TestTooManyFonts`). A page with too many fonts never
  hides the other pages, its setup never passes the deadline, and OCR reads
  the PDF when no page gave text.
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
from acb_skills import attachment_text as at
from acb_skills import attachment_tools as tools
from gateway.routes.email.transport import attachments as route

from tests.unit import _xlsx_build as xb
from tests.unit.test_attachment_formats import _docx_of, _pptx
from tests.unit.test_read_attachment import _flate, _raw_pdf

#: A hang guard on a loaded runner, never a budget.
SLOW_S = 15.0


# ── 1. A PDF with too many fonts ────────────────────────────────────────────


def _pdf(
    *pages: tuple[int, str], cmap: bytes = b"", cid_w: bytes = b"",
    font: bytes = b"/Subtype /Type1 /BaseFont /Helvetica",
) -> bytes:
    """A PDF with a page for each ``(font entries, text)``. Each entry names
    one font, *font* with the CMap *cmap* and the CID widths *cid_w*."""
    font = b"<< /Type /Font " + font
    if cid_w:
        font = (b"<< /Type /Font /Subtype /Type0 /BaseFont /F /Encoding /Identity-H "
                b"/DescendantFonts [<< /Type /Font /Subtype /CIDFontType2 /W [" + cid_w + b"] >>]")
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
#: 40 bytes that map 65,536 characters.
RANGE = b"1 beginbfrange\n<0000> <FFFF> <0000>\nendbfrange"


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

    @pytest.mark.parametrize("cmap", [
        RANGE, RANGE.replace(b"<0000> <FFFF> <0000>", b"<00 00> <FF FF> <0000>"),
        RANGE.replace(b"\n", b"\r"), RANGE.replace(b"<0000> <FFFF> <0000>", b"0000 FFFF 0000"),
        b"1 beginbfrange<0000><FFFF><0000>endbfrange",
    ], ids=["plain", "spaces", "returns", "no-brackets", "one-line"])
    def test_a_short_cmap_that_maps_many_characters_costs_what_it_maps(self, cmap) -> None:
        """Before task 6040, 64 such fonts passed each cap, and one page then
        took 10 s of a thread that nothing can stop."""
        start = time.monotonic()
        with pytest.raises(at.FontsRefused):
            at.extract_text(_pdf((60, "x"), cmap=cmap), ".pdf", seconds=1.0)
        assert time.monotonic() - start < SLOW_S

    @pytest.mark.parametrize("cid_w", [b"0 65000 500", b"0 [" + b"500 " * 65_000 + b"]"],
                             ids=["range", "list"])
    def test_the_widths_of_a_font_count(self, cid_w: bytes) -> None:
        with pytest.raises(at.FontsRefused):
            at.extract_text(_pdf((60, "x"), cid_w=cid_w), ".pdf", seconds=5.0)

    @pytest.mark.parametrize("widths", [
        b"1 1 256 [" + b"1 " * 65_000 + b"]", b"/X 256 [" + b"1 " * 65_000 + b"]",
        b"null 256 [" + b"1 " * 65_000 + b"]", b"(a) 256 [" + b"1 " * 65_000 + b"]",
        b"0 (" + b"a" * 65_000 + b")", b"256 [" + b"1 " * 65_000 + b"] 7",
    ], ids=["four-numbers", "a-name", "null", "a-string-first", "a-string", "a-rest"])
    @pytest.mark.parametrize("fonts", [1, 256])
    def test_widths_that_cannot_be_counted_are_too_many(self, widths, fonts) -> None:
        """The reviewer's file of 180 KB: the count raised, the font cost 0, and
        pypdf built 65,000 widths for each of 256 fonts (1.5 GB)."""
        start = time.monotonic()
        with pytest.raises(at.FontsRefused):
            at.extract_text(_pdf((fonts, "x"), cid_w=widths), ".pdf", seconds=5.0)
        assert time.monotonic() - start < SLOW_S

    def test_normal_widths_read(self) -> None:
        widths = b"0 [500 600.5] 3 40 500 41 [" + b"500 " * 20 + b"]"
        got = at.extract_text(_pdf((40, "x"), cid_w=widths), ".pdf")
        assert at.PAGE_UNREADABLE not in got.text

    @pytest.mark.parametrize("form", [
        b"/Subtype /Form /Resources << /Font << %s >> >>",
        b"/Subtype /Other /Resources << /Font << %s >> >>",
        b"/Subtype /Form /Parent << /Resources << /Font << %s >> >> >>",
    ], ids=["a-form", "another-subtype", "the-resources-of-a-parent"])
    def test_the_fonts_of_each_object_that_pypdf_enters_count(self, form, monkeypatch) -> None:
        names = b" ".join(b"/F%d 4 0 R" % n for n in range(HEAVY))
        data = _raw_pdf([
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R /Resources "
            b"<< /XObject << /X0 6 0 R >> >> >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            _flate(b"/X0 Do"),
            _flate(b"BT /F0 12 Tf 10 10 Td (Hello) Tj ET",
                   b"/Type /XObject /BBox [0 0 612 792] " + form % names + b" "),
        ])
        with pytest.raises(at.FontsRefused):
            at.extract_text(data, ".pdf")

    def test_the_forms_of_one_page_share_a_budget(self) -> None:
        """A form inside a form keeps the fonts of both in memory."""
        forms = 12
        font = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 5 0 R >>"
        names = b" ".join(b"/F%d 4 0 R" % n for n in range(8))
        data = _raw_pdf([
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 6 0 R /Resources "
            b"<< /XObject << /X0 7 0 R >> >> >>",
            font, _flate(RANGE), _flate(b"/X0 Do"),
            *[_flate(b"BT /F0 12 Tf (Hello) Tj ET /X0 Do",
                     b"/Type /XObject /Subtype /Form /BBox [0 0 612 792] /Resources << /Font << "
                     + names + b" >> /XObject << /X0 %d 0 R >> >> " % (8 + n))
              for n in range(forms)],
            _flate(b" ", b"/Type /XObject /Subtype /Form /BBox [0 0 1 1] "),
        ])
        with pytest.raises(at.FontsRefused):
            at.extract_text(data, ".pdf")

    def test_the_read_stops_after_many_such_pages(self) -> None:
        """pypdf keeps what it decoded of each page, 3 MB, also of a page that
        the guard refused. 300 of them kept 1 GB."""
        pages = [(2, "the words"), *[(HEAVY, "x")] * 60]
        got = at.extract_text(_pdf(*pages), ".pdf")
        assert (got.read, got.total, got.stopped) == (at._MAX_FONT_PAGES_READ + 1, 61, True)
        assert "the words" in got.text

    def test_a_million_broken_lines_write_no_log(self, caplog) -> None:
        cmap = b"1 beginbfrange\n" + b"x\n" * 100_000 + b"endbfrange"
        with caplog.at_level("DEBUG"):
            at.extract_text(_pdf((2, "words"), cmap=cmap), ".pdf")
        assert not [r for r in caplog.records if r.name.startswith("pypdf")]

    @pytest.mark.parametrize("font", [
        b"/Subtype /Type0 /DescendantFonts [" + b"5 0 R " * 500 + b"]",
        b"/Subtype /Type3 /FontBBox [" + b"0 " * 60_000 + b"]",
    ], ids=["many-cid-fonts", "a-long-box"])
    def test_each_list_that_a_font_holds_counts(self, font: bytes) -> None:
        with pytest.raises(at.FontsRefused):
            at.extract_text(_pdf((60, "x"), font=font), ".pdf", seconds=5.0)

    def test_ten_fonts_with_an_identity_cmap_read(self) -> None:
        """A real file has them, and each maps 65,536 characters."""
        got = at.extract_text(_pdf((10, "x"), cmap=RANGE), ".pdf")
        assert at.PAGE_UNREADABLE not in got.text

    def test_a_long_pdf_that_shares_one_large_cmap_is_refused_at_once(
        self, monkeypatch,
    ) -> None:
        """The cost of a font is read once for the file. Read for each page, 300
        pages met the deadline first, and the answer lost its next step."""
        cmap = b"1 beginbfchar\n" + b"<0041> <0041>\n" * 30_000 + b"endbfchar"
        reads: list[int] = []
        real = at._range_mappings
        monkeypatch.setattr(at, "_range_mappings", lambda s: reads.append(1) or real(s))
        data = _pdf(*[(10, "x")] * 300, cmap=cmap)
        with pytest.raises(at.FontsRefused):
            at.extract_text(data, ".pdf", seconds=10.0)
        assert len(reads) == 1

    def test_a_few_such_pages_and_then_words_read(self) -> None:
        pages = [(HEAVY, "x")] * (at._MAX_FONT_PAGES - 1) + [(2, "the words")]
        assert "the words" in at.extract_text(_pdf(*pages), ".pdf").text

    def test_normal_fonts_are_under_the_cap(self) -> None:
        """256 fonts of a subset of 200 letters, each with its CMap."""
        cmap = b"".join(b"100 beginbfchar\n" + b"".join(
            b"<%02X> <%04X>\n" % (k, 0x20 + k) for k in range(first, first + 100))
            + b"endbfchar\n" for first in (0, 100))
        got = at.extract_text(_pdf((256, "normal words"), cmap=cmap), ".pdf")
        assert "[Page 1]" in got.text and at.PAGE_UNREADABLE not in got.text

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
    def test_a_binary_file_says_how_to_save_it(self, suffix, data) -> None:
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
    "size": at.too_large_sentence(40_000_000),
    "wrong content": at._wrong_content(".pdf"),
    **{f"{f.__name__} {fmt}": f(fmt) for fmt in (at._WORD, at._EXCEL)
       for f in (at._not_readable, at._not_utf8, at._too_complex, at._too_large)},
    **{f"kind {k}": at.unsupported_sentence(k) for k in (
        "", ".exe", ".zip", ".msg", ".doc", ".xls", ".ppt", ".heic")},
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

    @pytest.mark.parametrize("module", [at, am], ids=["attachment_text", "attachment_mail"])
    def test_no_refusal_of_the_reader_is_missing_here(self, module) -> None:
        """A refusal that a new reader adds must be in the table above, or it
        must hold its next step in the ``raise``."""
        known = {"unsupported_sentence", "too_large_sentence", "_wrong_content",
                 "_not_readable", "_not_utf8", "_too_complex", "_too_large"}
        names = {"_TOO_SLOW", "_NOT_HTML", "_NOT_PDF", "_TOO_MANY_FONTS", "_NOT_WORD",
                 "_NOT_MAIL", "_TOO_COMPLEX"}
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
