"""FV-6 (task 5766): the chat reads each office file end to end.

``read_attachment`` is the one read tool and ``attachment_text`` is the one
parser. Each fixture holds one fact that only this file can give. The test
attaches the file in a thread, calls the tool, and looks for the fact.

R7 fences named here:

* ``fv6-four-formats`` (:class:`TestFourFormats`). The tool returns the unique
  fact of a sheet on its third tab, a slide note, a Word table cell and a PDF
  page.
* ``fv6-big-sheet`` (:class:`TestBigSheet`). A cut sheet tells the model not to
  total the rows, and names the data query tool.

Run::

    uv run pytest tests/unit/test_fv6_chat_office.py -v
"""
from __future__ import annotations

import pytest
from acb_skills import attachment_text as at

from tests.unit import _xlsx_build as xb
from tests.unit.test_attachment_formats import _deck, _paras, _slide
from tests.unit.test_read_attachment import (  # noqa: F401  (ws is a fixture)
    SID_A,
    _attach,
    _docx,
    _pdf,
    _read,
    ws,
)


def _book() -> bytes:
    def tab(fact: str) -> bytes:
        return xb.sheet(xb.row(1, xb.inline("A1", "Region") + xb.inline("B1", "Value"))
                        + xb.row(2, xb.inline("A2", fact) + xb.num("B2", 7)))

    return xb.workbook([("Q1", tab("North")), ("Q2", tab("South")), ("Q3", tab("Zanzibar-77"))])


def _slides() -> bytes:
    note = _slide(_paras("Say the code word Kestrel-41 aloud."))
    slides = [_slide(_paras(f"Slide {n}")) for n in range(1, 6)]
    return _deck(slides, notes={3: note})


class TestFourFormats:
    @pytest.mark.parametrize(
        ("name", "data", "fact"),
        [
            ("plan.xlsx", _book(), "Zanzibar-77"),
            ("talk.pptx", _slides(), "Kestrel-41"),
            ("memo.docx", _docx(["Memo"], [["Item", "Amount"], ["Fee", "Lumen-9"]]), "Lumen-9"),
            ("scan.pdf", _pdf(["Page one", "Page two holds Orchid-23"]), "Orchid-23"),
        ],
    )
    def test_the_tool_gives_the_fact_that_only_the_file_holds(self, ws, name, data, fact) -> None:
        _attach(ws, SID_A, name, data)
        out = _read(ws, SID_A, name)
        assert fact in out
        assert out.startswith(f"Attachment: {name} (")


class TestBigSheet:
    def test_a_cut_sheet_says_not_to_total_and_names_the_data_tool(self, ws) -> None:
        rows = "".join(xb.row(n, xb.num(f"A{n}", n)) for n in range(1, at.MAX_XLSX_ROWS + 50))
        _attach(ws, SID_A, "big.xlsx", xb.workbook([("S", xb.sheet(rows))]))
        out = _read(ws, SID_A, "big.xlsx")
        assert "The read stopped at a limit" in out
        assert "data_query" in out
        assert "Do not total" in out

    def test_a_whole_sheet_has_no_such_note(self, ws) -> None:
        _attach(ws, SID_A, "small.xlsx", _book())
        assert "data_query" not in _read(ws, SID_A, "small.xlsx")
