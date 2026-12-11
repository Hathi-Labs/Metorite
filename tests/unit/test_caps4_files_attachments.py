"""CAPS-4 (task 5431, the owner table of task 5428): the attachment raises.

R7 fence of each value and its bound in ``acb_skills.attachment_text`` and
``acb_skills.attachment_ocr``:

* ``MAX_PDF_PAGES`` 100 to 1,000. The read still stops at
  ``MAX_EXTRACT_CHARS`` (2,000,000) and at ``DEADLINE_SECONDS`` (20 s).
  Measured 2026-12-06: a generated PDF of 1,000 text pages read 911 pages in
  5.5 s, stopped at 2,000,000 characters, peak RSS 107 MB (55 MB over start).
* ``MAX_XLSX_ROWS`` 5,000 to 200,000.
* ``MAX_XLSX_CELLS`` 100,000 to 250,000, NOT the 5,000,000 of the table. A
  part of 160,000 rows of two one-letter cells holds 1.1 million elements,
  so ``_Guard`` refuses it whole at a cell cap of 300,000 or more. At
  250,000 the same file stops with ``stopped``. A sheet of numbers stops at
  2,000,000 characters at about 200,000 to 275,000 cells first. Peak RSS
  was 92 MB (40 MB over start), far under a 512 MB budget.
* ``MAX_OCR_PAGES`` stays 15: OCR is a local library with no meter, and its
  20 s soft stop and 28 s kill end a read after about 4 dense pages.

Mutations (each one fails a test here):

- ``MAX_XLSX_CELLS = 5_000_000``: ``test_the_cell_cap_stops_before_the_guard``.
- ``_render`` drops the stopped note: ``test_a_stopped_read_says_so_plainly``.
- ``MAX_PDF_PAGES = 100``: ``test_the_values_are_pinned``.
"""
from __future__ import annotations

import io
import zipfile

import pytest
from acb_skills import attachment_text as at


def test_the_values_are_pinned() -> None:
    from acb_skills import attachment_ocr as ocr

    assert (at.MAX_PDF_PAGES, at.MAX_XLSX_ROWS, at.MAX_XLSX_CELLS) == (1_000, 200_000, 250_000)
    assert ocr.MAX_OCR_PAGES == 15
    # The bounds that stop a read before the raised caps do.
    assert (at.MAX_EXTRACT_CHARS, at.DEADLINE_SECONDS) == (2_000_000, 20.0)
    assert (at.MAX_FILE_BYTES, at.MAX_DOCX_XML_BYTES) == (25 * 1024 * 1024, 20 * 1024 * 1024)


def test_the_cell_cap_stops_before_the_guard() -> None:
    """A cell is ``c``, ``is`` and ``t`` at most for plain text, and each row
    is one more element. So the cell cap must stop a part before the guard
    of ``MAX_DOCX_ELEMENTS`` refuses it."""
    assert 3 * at.MAX_XLSX_CELLS + at.MAX_XLSX_ROWS < at.MAX_DOCX_ELEMENTS


def _sheet_xlsx(rows: int) -> bytes:
    """A workbook of one sheet: *rows* rows of two one-letter inline cells."""
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    body = "".join(
        f'<row r="{n}"><c r="A{n}" t="inlineStr"><is><t>a</t></is></c>'
        f'<c r="B{n}" t="inlineStr"><is><t>b</t></is></c></row>' for n in range(1, rows + 1))
    parts = {
        "[Content_Types].xml": (
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
            'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.'
            'openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/></Types>'),
        "_rels/.rels": (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="r1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>'),
        "xl/workbook.xml": (
            f'<workbook xmlns="{ns}" xmlns:r="{rel}"><sheets>'
            '<sheet name="Data" sheetId="1" r:id="rId1"/></sheets></workbook>'),
        "xl/_rels/workbook.xml.rels": (
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/>'
            '</Relationships>'),
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{ns}"><sheetData>{body}</sheetData></worksheet>',
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in parts.items():
            zf.writestr(name, text)
    return out.getvalue()


@pytest.mark.slow
def test_a_part_past_the_cell_cap_stops_and_is_never_refused() -> None:
    """The measured file: 160,000 rows of two one-letter cells. With the cell
    cap the read stops. A cap of 5,000,000 refuses it (the mutation)."""
    got = at.extract_text(_sheet_xlsx(160_000), ".xlsx", seconds=60.0)
    assert got.stopped is True and got.read == at.MAX_XLSX_CELLS


def test_a_stopped_read_says_so_plainly() -> None:
    from acb_skills import attachment_tools

    got = at.Extracted(text="A1\t1", kind="xlsx", unit="cell", read=250_000, total=None,
                       stopped=True)
    out = attachment_tools._render("book.xlsx", got, 0)
    assert "[The read stopped at a limit after 250000 cells. Say so to the member" in out


def test_a_pdf_stopped_by_the_text_limit_names_it() -> None:
    """Fix round 1: the stop line names the text limit when
    ``MAX_EXTRACT_CHARS`` stopped the read."""
    from acb_skills import attachment_tools

    got = at.Extracted(text="x", kind="pdf", unit="page", read=911, total=1_000,
                       stopped=True, limit="text")
    out = attachment_tools._render("big.pdf", got, 0)
    assert "[The read stopped at the text limit after 911 pages of 1000." in out
    other = at.Extracted(text="x", kind="pdf", unit="page", read=3, total=9, stopped=True)
    assert "stopped at a limit after 3 pages" in attachment_tools._render("a.pdf", other, 0)


def test_the_pdf_reader_sets_the_text_limit(monkeypatch) -> None:
    pytest.importorskip("pypdf")
    import pypdf

    writer = pypdf.PdfWriter()
    for _ in range(3):
        writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    monkeypatch.setattr(at, "_page_text", lambda _p, i, *_a: (f"[Page {i + 1}]\n" + "w " * 400, 400))
    monkeypatch.setattr(at, "MAX_EXTRACT_CHARS", 1_000)
    got = at._pdf_text(buf.getvalue(), at._Deadline(5))
    assert got.stopped and got.limit == "text" and got.read == 2
