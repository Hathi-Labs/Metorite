"""A PDF cuts no text: a long cell wraps and its row grows (task 7357).

The owner saw "F5 ops, support, price test & value bas…" in a report table.
The table was one picture, and each cell was one line cut with "…". These
tests read the text back from the PDF.
"""

from __future__ import annotations

import json

import pytest

pymupdf = pytest.importorskip("pymupdf")

from acb_skills import documents  # noqa: E402
from gateway import pdf_render  # noqa: E402

_FOCUS = [
    "F5 ops, support, price test & value based pricing",
    "Gate 2: pilot customers sign off and the data move rehearsal passes",
    "Gate 3: retention, revenue and support load reviewed with the board",
]
_URL = "https://example.com/projects/" + "a1b2c3d4e5" * 17
_SIXHUNDRED = " ".join(f"w{i:03d}" for i in range(120))  # 599 characters


def _read(pdf: bytes) -> list[str]:
    with pymupdf.open(stream=pdf) as doc:
        return [page.get_text() for page in doc]


def _flat(text: str) -> str:
    """The text with no line end, no space and no break point."""
    return "".join(text.split()).replace("\u200a", "").replace("\u200b", "")


def _pdf(spec: dict) -> list[str]:
    return _read(pdf_render.document_to_pdf(json.dumps(documents.prepare(spec))))


def _assert_whole(pages: list[str], values: list[str]) -> None:
    text = "".join(pages)
    assert "…" not in text
    flat = _flat(text)
    for value in values:
        assert _flat(value) in flat or all(word in text for word in value.split()), value


def _table(rows: list[list[object]], columns: list[str]) -> dict:
    return {"kind": "table", "title": "Milestones M01-M11 Overview",
            "columns": columns, "rows": rows}


_COLUMNS = ["Milestone", "Due Date", "Actions", "Done %", "Gate / Key Focus"]


def _owner_rows() -> list[list[object]]:
    return [[f"M{i:02d}", f"{i} Mar 2027", 12 + i, f"{i * 7}%", _FOCUS[i % 3]]
            for i in range(1, 12)]


@pytest.mark.parametrize("fmt", ["report", "deck"])
def test_the_owners_table_holds_every_word(fmt: str) -> None:
    """Mutation: draw the table with ``whatsapp_render.table_svg`` again."""
    visual = _table(_owner_rows(), _COLUMNS)
    spec = ({"format": "report", "title": "Plan", "sections": [{"visual": visual}]}
            if fmt == "report" else
            {"format": "deck", "title": "Plan",
             "slides": [{"title": "Milestones", "visual": visual}]})
    pages = _pdf(spec)
    _assert_whole(pages, [str(cell) for row in _owner_rows() for cell in row])


@pytest.mark.parametrize("fmt", ["report", "deck"])
def test_a_long_table_goes_on_with_its_header_and_loses_no_row(fmt: str) -> None:
    rows = [[f"T{i:03d}", f"Task {i} " + "with a long description " * 4] for i in range(60)]
    visual = _table(rows, ["Id", "Task"])
    spec = ({"format": "report", "title": "Plan", "sections": [{"visual": visual}]}
            if fmt == "report" else
            {"format": "deck", "title": "Plan", "slides": [{"title": "All", "visual": visual}]})
    pages = _pdf(spec)
    assert len(pages) > 1
    for page in pages:
        assert "Id" in page and "Task" in page
    text = "".join(pages)
    assert all(row[0] in text for row in rows)


def test_a_cell_of_600_characters_and_a_long_web_address_stay_in_the_page() -> None:
    spec = {"format": "report", "title": "Plan", "sections": [
        {"heading": "Links", "text": f"See {_URL} today.", "bullets": [_URL],
         "visual": _table([["Spec", _URL], [_SIXHUNDRED, "Open"]], ["Note", "Address"])}]}
    pdf = pdf_render.document_to_pdf(json.dumps(documents.prepare(spec)))
    pages = _read(pdf)
    _assert_whole(pages, [_SIXHUNDRED])
    assert _flat("".join(pages)).count(_URL) == 3
    with pymupdf.open(stream=pdf) as doc:
        for page in doc:
            for x0, _y0, x1, *_ in page.get_text("words"):
                assert x0 >= 0 and x1 <= page.rect.width - 50


def test_a_markdown_file_breaks_a_long_word_inside_the_page() -> None:
    """A long word ran off the page of a Markdown or HTML PDF."""
    source = f"|k|Address|\n|-|-|\n|x|{_URL}|\n\n- {'q' * 300} end\n"
    pdf = pdf_render.markdown_to_pdf(source)
    flat = _flat("".join(_read(pdf)))
    assert _URL in flat and "q" * 300 in flat
    with pymupdf.open(stream=pdf) as doc:
        for page in doc:
            assert max(w[2] for w in page.get_text("words")) <= page.rect.width - 40


_LONG = "Rehearse the data move for the pilot customers before the launch week starts"


@pytest.mark.parametrize("visual", [
    {"kind": "board", "title": _LONG, "columns": [
        {"name": _LONG, "cards": [{"title": _LONG + " and " + _LONG, "meta": _LONG}]}]},
    {"kind": "stats", "title": "Figures",
     "tiles": [{"label": _LONG, "value": _LONG, "hint": _LONG}]},
    {"kind": "timeline", "title": "Road",
     "events": [{"date": "12 March 2027", "title": _LONG, "detail": _LONG + " " + _LONG}]},
    {"kind": "agenda", "title": "Day",
     "items": [{"start": "09:00", "end": "09:30", "title": _LONG, "detail": _LONG}]},
    {"kind": "gantt", "title": "Plan",
     "rows": [{"label": _LONG, "start": "2027-03-01", "end": "2027-03-09"}]},
    {"kind": "chart", "type": "bar", "title": _LONG, "labels": [_LONG], "values": [3]},
    {"kind": "chart", "type": "progress", "title": "P", "labels": [_LONG], "values": [30]},
    {"kind": "chart", "type": "donut", "title": "D", "labels": [_LONG], "values": [3]},
], ids=lambda v: v.get("type", v["kind"]))
def test_a_card_or_a_chart_wraps_its_text_in_print(visual: dict) -> None:
    """Mutation: drop ``render.whole_text()`` in ``whatsapp_ui.printing``."""
    spec = {"format": "report", "title": "Plan", "sections": [{"visual": visual}]}
    pages = _pdf(spec)
    text = "".join(pages)
    assert "…" not in text
    assert all(word in text for word in _LONG.split())


def test_a_chat_image_still_cuts_to_one_line() -> None:
    """Only a print wraps. The chat image keeps its size."""
    from acb_skills import whatsapp_render as render

    assert "…" in render.table_svg("T", ["A"], [[_LONG * 3]])


def test_a_cell_past_the_cap_is_cut_and_said() -> None:
    spec = {"format": "report", "title": "Plan", "sections": [
        {"visual": _table([["x " * 2000]], ["Note"])}]}
    text = "".join(_pdf(spec))
    assert pdf_render.CUT_TEXT in " ".join(text.split())


def test_a_table_past_the_page_cap_says_how_many_rows_it_shows() -> None:
    rows = [[f"R{i}", "long words " * 180] for i in range(500)]
    spec = {"format": "report", "title": "Plan",
            "sections": [{"visual": _table(rows, ["Id", "Note"])}]}
    pages = _pdf(spec)
    assert len(pages) <= pdf_render.MAX_DOCUMENT_PAGES
    assert "of 500 rows of this table" in " ".join("".join(pages).split())


def test_a_record_wraps_its_cells_and_says_a_cut() -> None:
    record = {"title": "Invoice " + "W" * 190, "logo": None,
              "fields": [{"label": "Note", "value": "n " * 999 + "n…"}],
              "columns": ["Item", "Description"],
              "rows": [["A1", "Long " * 80 + "lastword"]]}
    pages = _read(pdf_render.document_to_pdf(pdf_render.record_source(record)))
    flat = _flat("".join(pages))
    assert "lastword" in flat and "W" * 190 in flat
    assert _flat(pdf_render.CUT_TEXT) in flat


# ── The verifier's cases (PR #5486) ─────────────────────────────────────────


def _sized(rows: int, columns: int, cell: str) -> dict:
    return _table([[cell] * columns for _ in range(rows)], [f"c{j}" for j in range(columns)])


def test_many_full_tables_still_make_a_pdf_inside_the_page_cap() -> None:
    """Twelve full tables raised "runs past 60 pages"."""
    spec = {"format": "report", "title": "P",
            "sections": [{"visual": _sized(500, 2, "x")} for _ in range(12)]}
    assert len(_pdf(spec)) <= pdf_render.MAX_DOCUMENT_PAGES


def test_a_deck_keeps_the_page_cap_with_slides_after_its_tables() -> None:
    slides = [{"title": "t", "visual": _sized(500, 4, "ok")} for _ in range(2)]
    slides += [{"title": f"s{i}", "bullets": ["x"]} for i in range(18)]
    pages = _pdf({"format": "deck", "title": "P", "slides": slides})
    assert len(pages) <= pdf_render.MAX_DOCUMENT_PAGES


def test_a_very_large_table_stops_at_the_line_budget_and_says_so() -> None:
    """500 x 15 took 15 s, past the render timeout, so no PDF came out."""
    pages = _pdf({"format": "report", "title": "P",
                  "sections": [{"visual": _sized(500, 15, "Task number 100 item 10 ok")}]})
    assert "of 500 rows of this table" in " ".join("".join(pages).split())


def test_a_card_too_tall_to_read_prints_as_a_table() -> None:
    events = [{"date": f"{i} March", "title": f"E{i} " + _LONG * 2, "detail": _LONG * 3}
              for i in range(1, 9)]
    visual = {"kind": "timeline", "title": "Road", "events": events}
    layout = documents.prepare({"format": "deck", "title": "P",
                                "slides": [{"title": "Road", "visual": visual}]})
    assert "table" in layout["slides"][0] and "visual" not in layout["slides"][0]
    text = "".join(_read(pdf_render.document_to_pdf(json.dumps(layout))))
    assert all(f"E{i}" in text for i in range(1, 9)) and "…" not in text


@pytest.mark.parametrize("extra", [
    {"series": [{"name": "Twenty twenty six", "values": [1]}]},
    {"labels": [f"L{i}" for i in range(20)], "values": list(range(20))},
    {"labels": ["a"], "values": [1], "horizontal": True},
], ids=["series", "20-bars", "option"])
def test_a_chart_our_renderer_cannot_draw_stays_with_the_engine(monkeypatch, extra) -> None:
    from acb_skills import whatsapp_ui as wui

    drawn: list[dict] = []

    def _engine(spec: dict) -> bytes:
        drawn.append(spec)
        return b"\x89PNG"

    monkeypatch.setattr(wui, "_engine_png", _engine)
    with wui.printing():
        wui.build("chart", {"type": "bar", "title": _LONG, "labels": ["N"], **extra})
    assert drawn, "the engine draws it"


@pytest.mark.parametrize("count", [6, 10])
def test_a_deck_of_many_full_tables_is_not_refused(count: int) -> None:
    slides = [{"title": "t", "visual": _sized(500, 2, "x")} for _ in range(count)]
    pages = _pdf({"format": "deck", "title": "P", "slides": slides})
    assert len(pages) <= pdf_render.MAX_DOCUMENT_PAGES


def test_short_sections_after_a_large_table_cost_it_no_rows() -> None:
    """The page budget counts pages. It did not count one page a section."""
    table = _table([[f"R{i}", "long words " * 33] for i in range(500)], ["Id", "Note"])
    sections = [{"visual": table}] + [{"text": "one line"} for _ in range(29)]
    pages = _pdf({"format": "report", "title": "P", "sections": sections})
    assert "R499" in "".join(pages) and len(pages) <= pdf_render.MAX_DOCUMENT_PAGES


def test_long_text_after_a_large_table_still_makes_a_pdf() -> None:
    table = _table([[f"R{i}", "long words " * 180] for i in range(500)], ["Id", "Note"])
    more = {"text": "lorem ipsum dolor " * 130, "bullets": ["bullet text here " * 13] * 16}
    sections = [{"visual": table}] + [dict(more) for _ in range(8)]
    pages = _pdf({"format": "report", "title": "P", "sections": sections})
    assert len(pages) <= pdf_render.MAX_DOCUMENT_PAGES


@pytest.mark.parametrize(("visual", "shown"), [
    ({"kind": "chart", "type": "progress", "title": "T", "labels": [_LONG] * 12,
      "values": [30] * 12, "totals": [75] * 12}, ["30 / 75"]),
    ({"kind": "chart", "type": "bar", "title": "T", "unit": "₹", "labels": [_LONG * 3] * 12,
      "values": [1000] * 12}, ["₹1,000"]),
    ({"kind": "board", "title": "T", "columns": [
        {"name": "Waiting", "cards": []},
        {"name": "Doing", "total": 40, "cards": [{"title": _LONG * 3}] * 150}]},
     ["Waiting", "Empty", "+34 more"]),
], ids=["progress", "bar", "board"])
def test_a_card_that_prints_as_a_table_keeps_what_the_card_shows(visual, shown) -> None:
    layout = documents.prepare({"format": "deck", "title": "P",
                                "slides": [{"title": "s", "visual": visual}]})
    assert "table" in layout["slides"][0]
    text = " ".join("".join(_read(pdf_render.document_to_pdf(json.dumps(layout)))).split())
    assert all(value in text for value in shown), shown
