"""FV-6: the chat's read of a cut sheet points to the data tools."""
from __future__ import annotations

from acb_skills.attachment_text import Extracted
from acb_skills.attachment_tools import _render


def _got(kind: str, stopped: bool) -> Extracted:
    return Extracted(text="A1\t1", kind=kind, unit="cell", read=1, total=9, stopped=stopped)


def test_a_cut_sheet_points_to_a_whole_file_tool() -> None:
    out = _render("big.xlsx", _got("xlsx", True), 0)
    assert "compute_run" in out
    assert "data_query" not in out
    assert "The read stopped" in out


def test_a_whole_sheet_has_no_data_note() -> None:
    assert "compute_run" not in _render("small.xlsx", _got("xlsx", False), 0)


def test_a_cut_document_has_no_data_note() -> None:
    assert "compute_run" not in _render("long.docx", _got("docx", True), 0)
