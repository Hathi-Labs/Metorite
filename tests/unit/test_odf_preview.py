"""FV-4 (task 5767) — OpenDocument files and the old Office kinds in the viewer.

``.ods`` gives a grid, ``.odp`` gives slides, ``.odt`` gives text, and an old
``.doc``, ``.xls`` or ``.ppt`` gives one sentence. R7 fences:

* ``odf-grid`` and ``odf-slides`` (:class:`TestTheReaders`). Each reads the SAME
  parse as the chat text.
* ``legacy-sentence`` (:class:`TestTheTextRoute`). The route answers 422 with
  ``unsupported_sentence``, never bytes.

Run::

    uv run pytest tests/unit/test_odf_preview.py -v
"""
from __future__ import annotations

import asyncio
import json

import pytest
from acb_skills import attachment_text as at
from gateway.table_preview import preview_response

from tests.unit.test_attachment_formats import _cell, _odf, _odp_page, _ods, _row, _table


def _book() -> bytes:
    return _ods(
        _table("Sales", _row(_cell("Name"), _cell("Qty")), _row(_cell("Bolt"), _cell("12"))),
        _table("Gap", _row(_cell("x"), _cell(None, 2), _cell("y"))),
    )


class TestTheReaders:
    def test_ods_rows_match_the_cells(self) -> None:
        got = at.extract_table(_book(), ".ods")
        sales, gap = got.sheets
        assert sales["name"] == "Sales"
        assert sales["rows"] == [["Name", "Qty"], ["Bolt", "12"]]
        assert gap["rows"] == [["x", "", "", "y"]]

    def test_odp_gives_slides_with_notes(self) -> None:
        data = _odf(".odp", _odp_page("Title", "Point one", notes="Say hi") + _odp_page("Second"))
        got = at.extract_slides(data, ".odp")
        assert got.total == 2
        one, two = got.slides
        assert one["title"] == "Title"
        assert [p["text"] for p in one["paragraphs"]] == ["Point one"]
        assert one["notes"] == ["Say hi"]
        assert two["title"] == "Second"

    def test_an_ods_with_the_wrong_magic_is_refused(self) -> None:
        with pytest.raises(at.AttachmentRefused):
            at.extract_table(b"not a zip", ".ods")


def _call(data: bytes, suffix: str, fmt: str):
    return asyncio.run(preview_response(fmt, data, suffix))


class TestTheTextRoute:
    def test_odt_gives_its_text(self) -> None:
        data = _odf(".odt", "<text:p>Hello world</text:p>")
        res = _call(data, ".odt", "text")
        assert res.status_code == 200
        body = json.loads(res.body)
        assert "Hello world" in body["text"] and body["stopped"] is False

    @pytest.mark.parametrize("suffix", [".doc", ".xls", ".ppt"])
    def test_a_broken_legacy_file_gets_the_sentence_and_no_bytes(self, suffix: str) -> None:
        res = _call(b"\xd0\xcf\x11\xe0" + b"\x00" * 64, suffix, "text")
        assert res.status_code == 422
        assert json.loads(res.body)["detail"] == at.unsupported_sentence(suffix)

    def test_an_unknown_kind_is_a_sentence_too(self) -> None:
        res = _call(b"abc", ".bin", "text")
        assert res.status_code == 422

    def test_ods_and_odp_use_the_table_and_slides_formats(self) -> None:
        assert _call(_book(), ".ods", "table").status_code == 200
        odp = _odf(".odp", _odp_page("A"))
        assert _call(odp, ".odp", "slides").status_code == 200
