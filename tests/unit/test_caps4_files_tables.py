"""CAPS-4 (task 5431, the owner table of task 5428): report and document tables.

R7 fence of the values and their bounds:

* ``documents.TABLE_MAX_COLUMNS`` x ``TABLE_MAX_ROWS``: 6 x 20 to 15 x 500,
  and ``write_artifact.GENUI_REPORT_MAX_TABLE_*`` are the same numbers.
* The PDF draws every row and column of a typed table, over as many pages as
  it needs (task 7357). On the web, a table larger than one chat image
  (``whatsapp_render.MAX_COLUMNS`` x ``MAX_ROWS``, 6 x 20) also goes to ONE
  Excel file of the same name, through the one XLSX writer
  (``gateway.xlsx_export``).
* The card: ``GENUI_REPORT_MAX_CHARS`` (200,000) still bounds a report.

Mutations (each one fails a test here):

- ``_table_part`` keeps the first rows only:
  ``test_a_15_x_500_table_is_drawn_whole``.
- ``table_workbook`` keeps only the drawn rows:
  ``test_the_excel_file_holds_every_row_and_column``.
- ``_table_page`` drops the refusal past 15 x 500:
  ``test_a_table_past_15_x_500_is_refused_plainly``.
"""
from __future__ import annotations

import importlib
import io
import json

import pytest

pytest.importorskip("pymupdf", reason="the table image needs pymupdf")

from acb_skills import documents


def _table(cols: int = 15, rows: int = 500) -> dict:
    return {"kind": "table", "title": "Invoices", "columns": [f"Col {j}" for j in range(cols)],
            "rows": [[f"r{i}c{j}" if j else i for j in range(cols)] for i in range(rows)]}


def _spec(*visuals: dict) -> dict:
    return {"format": "report", "title": "Year",
            "sections": [{"heading": f"S{i}", "visual": v} for i, v in enumerate(visuals)]}


def test_the_values_are_pinned() -> None:
    from acb_skills import whatsapp_render as render
    wa = importlib.import_module("acb_skills.write_artifact")

    assert (documents.TABLE_MAX_COLUMNS, documents.TABLE_MAX_ROWS) == (15, 500)
    assert (wa.GENUI_REPORT_MAX_TABLE_COLUMNS, wa.GENUI_REPORT_MAX_TABLE_ROWS) == (15, 500)
    assert (render.MAX_COLUMNS, render.MAX_ROWS) == (6, 20)
    assert wa.GENUI_REPORT_MAX_CHARS == 200_000


def test_a_15_x_500_table_is_drawn_whole() -> None:
    page = documents._table_page(_table(), "sections[0]")
    assert page == _table(), "no row, no column and no note"
    part = documents.prepare(_spec(_table()))["sections"][0]["table"]
    assert len(part["columns"]) == 15 and len(part["rows"]) == 500
    assert part["typed"] is True and part["rows"][-1][-1] == "r499c14"


def test_a_table_past_15_x_500_is_refused_plainly() -> None:
    for cols, rows in ((16, 10), (5, 501)):
        with pytest.raises(documents.DocumentError, match="at most 15 columns and 500 rows"):
            documents.prepare(_spec(_table(cols, rows)))


def test_the_excel_file_holds_every_row_and_column() -> None:
    pytest.importorskip("gateway.xlsx_export", reason="gateway not installed")
    from openpyxl import load_workbook

    tables = documents.full_tables(_spec(_table(), _table(3, 5)))
    assert len(tables) == 1 and len(tables[0][2]) == 500
    book = load_workbook(io.BytesIO(documents.table_workbook(tables)), read_only=True)
    sheet = book[book.sheetnames[0]]
    rows = list(sheet.iter_rows(values_only=True))
    assert len(rows) == 501 and len(rows[0]) == 15
    assert rows[0][0] == "Col 0" and rows[-1][14] == "r499c14"


def test_more_tables_than_sheets_are_refused() -> None:
    xe = pytest.importorskip("gateway.xlsx_export", reason="gateway not installed")
    tables = [("T", ["a"], [[1]] * 21)] * (xe.MAX_SHEETS + 1)
    with pytest.raises(documents.DocumentError, match="at most 10 tables"):
        documents.table_workbook(tables)


def test_the_card_takes_a_15_x_500_table_under_its_char_bound() -> None:
    wa = importlib.import_module("acb_skills.write_artifact")

    report = {"title": "Year", "date": "2026-12-06",
              "sections": [{"heading": "Invoices", "visual": {
                  "kind": "table", "title": "Invoices",
                  "columns": [f"C{j}" for j in range(15)],
                  "rows": [[f"{i}-{j}" for j in range(15)] for i in range(500)]}}]}
    assert wa.genui_report_refusal(report) is None
    report["sections"][0]["visual"]["rows"].append(["x"] * 15)
    assert "at most 500 rows" in (wa.genui_report_refusal(report) or "")


def test_make_document_saves_the_pdf_and_the_excel_file_under_one_stem(monkeypatch) -> None:
    import asyncio

    pdf_render = pytest.importorskip("gateway.pdf_render", reason="gateway not installed")
    seen: dict = {}

    async def _render(kind: str, source: str, **_kw: object) -> bytes:
        seen["layout"] = json.loads(source)
        return b"%PDF-1.7 fake"

    async def _save(stem: str, suffixes: tuple, contents, *, announce: bool) -> dict:
        data = contents({s: f"outputs/t/{stem}{s}" for s in suffixes})
        seen.update(stem=stem, suffixes=suffixes, data=data, announce=announce)
        return {"files": {s: {"path": f"outputs/t/{stem}{s}", "download_url": None}
                          for s in suffixes}, "dest": {}}

    monkeypatch.setattr(pdf_render, "render_pdf", _render)
    monkeypatch.setattr(documents, "save_outputs", _save)
    out = asyncio.run(documents.make_document(_spec(_table())))
    assert out["ok"] is True and seen["suffixes"] == (".pdf", ".xlsx")
    assert out["table_file"] == "outputs/t/Year.xlsx" and seen["announce"] is True
    assert seen["data"][".xlsx"][:2] == b"PK" and "Excel file" in out["note"]
    # A table of one page makes the PDF alone, as before.
    seen.clear()
    out = asyncio.run(documents.make_document(_spec(_table(3, 5))))
    assert seen["suffixes"] == (".pdf",) and "table_file" not in out
    assert "past the header" not in out["note"]
    # Fix round 2: rows cut to the header are said in the answer and the file.
    wide = _table()
    for i in (0, 7):
        wide["rows"][i] = [*wide["rows"][i], "extra"]
    seen.clear()
    out = asyncio.run(documents.make_document(_spec(wide)))
    assert out["note"].endswith("2 rows had cells past the header. The PDF and the Excel "
                                "file hold the header columns only. Say so.")
    from openpyxl import load_workbook

    sheet = load_workbook(io.BytesIO(seen["data"][".xlsx"])).worksheets[0]
    last = [c.value for c in sheet[sheet.max_row]]
    assert last[0] == documents.SHEET_CUT_NOTE.format(n=2) and sheet.max_column == 15
    small = _table(3, 5)
    small["rows"][0] = [*small["rows"][0], "extra"]
    out = asyncio.run(documents.make_document(_spec(small)))
    assert "1 rows had cells past the header. The PDF holds the header" in out["note"]


@pytest.mark.parametrize("spec", [
    {"format": "report", "title": "x", "sections": 5},
    {"format": "deck", "title": "x", "slides": 7},
])
def test_a_spec_whose_list_is_not_a_list_is_refused_and_never_raises(spec: dict) -> None:
    """The scans of the raw spec run before ``prepare``.

    Mutation: iterate ``spec.get(key) or []`` again, and a number raises
    ``TypeError`` out of the tool."""
    import asyncio

    assert documents.full_tables(spec) == [] and documents.wide_rows(spec) == 0
    out = asyncio.run(documents.make_document(spec))
    assert out["ok"] is False and out["error"]


def test_a_row_wider_than_the_header_is_cut_and_said() -> None:
    """Fix round 1: a row with more cells than the header is cut to the
    header, on the page and in the Excel file, and the subtitle says so.

    Mutation: drop the cut in ``_table_page``, and the small table keeps 5
    cells in a row of a 3-column header."""
    small = {"kind": "table", "title": "T", "columns": ["A", "B", "C"],
             "rows": [[1, 2, 3, 4, 5], [6, 7, 8]]}
    page = documents._table_page(small, "s")
    assert page["rows"] == [[1, 2, 3], [6, 7, 8]]
    assert page["subtitle"] == "Extra cells are cut."
    big = _table(4, 30)
    big["rows"][0] = [*big["rows"][0], "extra"]
    page = documents._table_page(big, "s")
    assert all(len(r) == 4 for r in page["rows"])
    assert page["subtitle"].endswith("Extra cells are cut.")
    # A long subtitle plus the note keeps to 120 characters.
    widest = {**_table(), "subtitle": "s" * 110}
    widest["rows"][0] = [*widest["rows"][0], "extra"]
    assert len(documents._table_page(widest, "s")["subtitle"]) <= 120
    pytest.importorskip("gateway.xlsx_export", reason="gateway not installed")
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(documents.table_workbook([("T", ["A", "B"], [[1, 2, 3]])])))
    sheet = book.worksheets[0]
    assert sheet.max_column == 2 and [c.value for c in sheet[1]] == ["A", "B"]
