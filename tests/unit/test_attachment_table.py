"""FV-1 (task 5763) — the shared reader gives a workbook, a CSV or a TSV as a grid.

``extract_table`` reads the same parse as ``extract_text``. R7 fences:

* ``table-shape`` (:class:`TestTheGrid`). The grid matches the cells, an empty
  sheet stays a sheet, a hidden sheet says so, and the cut is right.
* ``table-text-same`` (:class:`TestTheChatTextIsTheSame`). The text of the chat
  does not change when a grid is read from the same file.
* ``table-refusals`` (:class:`TestTheRefusals`). Each refusal keeps its sentence.

Run::

    uv run pytest tests/unit/test_attachment_table.py -v
"""
from __future__ import annotations

import pytest
from acb_skills import attachment_text as at

from tests.unit import _xlsx_build as xb
from tests.unit._xlsx_build import inline, num, row, shared_ref


def _book() -> bytes:
    shared = xb.strings(["Item", "Qty", "Nozzle"])
    first = xb.sheet(
        row(1, shared_ref("A1", 0) + shared_ref("B1", 1) + inline("C1", "Price"))
        + row(2, shared_ref("A2", 2) + num("B2", 4) + num("C2", 12.5))
        + row(4, '<c r="A4" s="3"><v>46301</v></c>')
    )
    second = xb.sheet(row(3, inline("B3", "Total") + num("D3", 50)))
    empty = xb.sheet("")
    return xb.workbook(
        [("Invoice", first), ("Summary", second), ("Blank", empty)], shared=shared,
        hidden=frozenset({"Summary"}),
    )


class TestTheGrid:
    def test_the_grid_matches_the_cells(self) -> None:
        got = at.extract_table(_book(), ".xlsx")
        first, second, blank = got.sheets
        assert first["name"] == "Invoice"
        assert first["rows"] == [
            ["Item", "Qty", "Price"], ["Nozzle", "4", "12.5"],
            ["", "", ""], ["46301", "", ""],
        ]
        assert (first["total_rows"], first["total_cols"], first["cut"]) == (4, 3, False)
        assert second["hidden"] is True
        assert second["rows"][2] == ["", "Total", "", "50"]
        assert blank["rows"] == [] and blank["cut"] is False
        assert got.stopped is False

    def test_a_macro_workbook_reads_as_a_workbook(self) -> None:
        assert len(at.extract_table(_book(), ".XLSM").sheets) == 3

    def test_the_cut_keeps_the_totals(self) -> None:
        rows = "".join(row(n, num(f"A{n}", n) + num(f"E{n}", n)) for n in range(1, 8))
        data = xb.workbook([("S", xb.sheet(rows))])
        got = at.extract_table(data, ".xlsx", max_rows=3, max_cols=2).sheets[0]
        assert got["rows"] == [["1", ""], ["2", ""], ["3", ""]]
        assert (got["total_rows"], got["total_cols"], got["cut"]) == (7, 5, True)

    def test_a_csv_is_one_sheet(self) -> None:
        got = at.extract_table(b'a,b\n1,"x,y"\n', ".csv")
        assert got.sheets[0]["rows"] == [["a", "b"], ["1", "x,y"]]
        assert got.sheets[0]["total_rows"] == 2

    def test_a_tsv_splits_on_tabs(self) -> None:
        got = at.extract_table(b"a\tb\n1\t2\n", ".tsv")
        assert got.sheets[0]["rows"] == [["a", "b"], ["1", "2"]]

    def test_a_csv_past_the_row_cap_says_stopped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(at, "MAX_XLSX_ROWS", 3)
        got = at.extract_table(b"1\n2\n3\n4\n5\n", ".csv")
        assert got.stopped is True and got.sheets[0]["total_rows"] == 3


class TestTheChatTextIsTheSame:
    def test_the_text_of_the_book_is_unchanged(self) -> None:
        assert at.extract_text(_book(), ".xlsx").text.splitlines() == [
            "## Sheet: Invoice",
            "A1\tItem\tQty\tPrice",
            "A2\tNozzle\t4\t12.5",
            "A4\t46301",
            "## Sheet: Summary (hidden)",
            "B3\tTotal\t\t50",
        ]


class TestTheRefusals:
    def test_a_file_with_a_password_keeps_its_sentence(self) -> None:
        with pytest.raises(at.AttachmentRefused, match="password"):
            at.extract_table(at._OLE_MAGIC + b"x" * 20, ".xlsx")

    def test_a_renamed_file_is_refused(self) -> None:
        with pytest.raises(at.AttachmentRefused):
            at.extract_table(b"not a zip", ".xlsx")

    def test_a_pdf_in_a_csv_is_refused(self) -> None:
        with pytest.raises(at.AttachmentRefused):
            at.extract_table(b"%PDF-1.4 ...", ".csv")

    def test_another_type_is_refused(self) -> None:
        with pytest.raises(at.AttachmentRefused):
            at.extract_table(b"x", ".docx")

    def test_a_file_over_the_size_cap_is_refused(self) -> None:
        with pytest.raises(at.AttachmentRefused, match="bytes"):
            at.extract_table(b"a" * (at.MAX_FILE_BYTES + 1), ".csv")
