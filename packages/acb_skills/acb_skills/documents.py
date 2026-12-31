"""A deck or a report from a short spec: check it, and draw its visuals (WS-47 WAC-12).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §15.

The model sends ONE spec: the format (``deck`` or ``report``), a title, and
the slides or the sections. :func:`prepare` checks it and returns the LAYOUT
that ``gateway.pdf_render`` lays out in its child process (source kind
``document``). Two rules make that safe:

* **The model gives text and numbers, never markup or bytes.** A spec key
  that would carry an image, an SVG, HTML or a URL is refused by name
  (:data:`_REFUSED_KEYS`). Text stays text: ``pdf_render`` escapes each value
  before it builds HTML.
* **Only code draws a visual.** Each visual goes through the SAME builder as
  the chat image of its kind (``whatsapp_ui.build``), inside
  ``whatsapp_ui.printing``. So a card keeps its SVG (vector in the PDF) and a
  chart comes from the chart engine in its light mode. A deck has the look of
  a chart on WhatsApp.

**A table of a dataset (DATA-2g, ``datasets.md`` §7a).** A section of a
report can hold ``{"kind": "table", "dataset", "query", "columns"}``.
:func:`make_document` checks the shape of each one, then runs the whole of
:func:`prepare` with a pending table in its place, so a spec error spends no
count. Then it runs each query ONCE, as the run's Binding, and fills the
pending table with the clean rows. No spec value can stand in for them. The paged text writer of ``pdf_render``
draws the rows, and no cell reaches the tool answer or a log line. A deck,
the WhatsApp path and ``make_report`` refuse such a visual with a fixed text.

Fences: ``tests/unit/test_wac_documents.py``,
``tests/unit/test_document_dataset_tables.py`` and
``tests/unit/test_document_dataset_tables_r8.py`` (R8).
"""

from __future__ import annotations

import base64
import re
from datetime import date
from typing import Any

from acb_common.brand import product_name

#: The formats. A deck is 16:9 slides, a report is A4 pages.
FORMATS = ("deck", "report")
#: DOC-6: the format of ``make_document`` that makes an Excel file
#: (``acb_skills.spreadsheets``). It never reaches :func:`prepare`.
SPREADSHEET = "spreadsheet"
#: DATA-2e: the format that makes a CSV file of one dataset
#: (``spreadsheets.make_csv``). It never reaches :func:`prepare`.
CSV = "csv"
#: The slide types of a deck.
SLIDE_TYPES = ("cover", "section", "content", "quote", "closing")
#: The visuals a slide or a section may hold: the image kinds of ``whatsapp_ui``.
VISUAL_KINDS = ("chart", "stats", "table", "board", "timeline", "gantt", "agenda")

MAX_SLIDES = 20
MAX_SECTIONS = 30
MAX_VISUALS = 12
#: CAPS-4 (task 5431, the owner table of task 5428): the most columns and rows
#: of a table visual. It was 6 x 20, the size of one table image. The PDF
#: draws every one of them as text, over as many pages as it needs (task
#: 7357). On the web, a table larger than one image also goes to an Excel file
#: of the same name (:func:`table_workbook`). Fences:
#: ``tests/unit/test_caps4_files_tables.py``, ``test_pdf_text_not_cut.py``.
TABLE_MAX_COLUMNS = 15
TABLE_MAX_ROWS = 500
MAX_BULLETS = 8
TITLE_MAX = 120
SUBTITLE_MAX = 200
TEXT_MAX = 1200
BULLET_MAX = 240
QUOTE_MAX = 400
CAPTION_MAX = 1024
FILENAME_MAX = 80

#: Keys that would carry markup, bytes or a resource. The model never gives
#: one: only code draws a visual, and a PDF loads nothing.
_REFUSED_KEYS = frozenset({
    "svg", "png", "jpg", "jpeg", "image", "images", "img", "html", "css",
    "style", "url", "src", "href", "link", "data_url", "base64", "b64", "pdf",
})
#: The deepest nesting a spec may have. A visual's data is three levels deep.
_MAX_DEPTH = 8
_FILENAME_UNSAFE = re.compile(r"[^\w .,()&+-]+", re.UNICODE)

# ── A table of a dataset (DATA-2g, ``datasets.md`` §7a) ─────────────────────

#: The keys of a visual that binds a dataset query.
BOUND_KEYS = ("kind", "dataset", "query", "columns", "title")
#: The refusal of a bound table on a slide.
DECK_TABLE_TEXT = ("a slide cannot hold a table of a dataset, because a slide is one "
                   'page. Use "format": "report" for the table. Nothing was made.')
#: The refusal of a bound table that no make_document of the web chat ran:
#: the WhatsApp path and ``make_report`` (through ``reports.layout_of``).
UNBOUND_TABLE_TEXT = ('only make_document with "format": "report" in the web chat draws '
                      "a table of a dataset. Nothing was made.")
#: The refusal of a visual with typed rows and a dataset together.
ROWS_AND_DATASET_TEXT = 'a table takes "rows" or "dataset", never both.'
#: The refusal of a list over the rows of a table, with no limit.
TOO_MANY_ROWS_TEXT = (
    "the query matched {matched:,} rows, and a table shows at most {cap}. Nothing "
    'was made. Give the query a "limit" to show the top rows, or make the whole '
    'list as a file: "format": "spreadsheet" or "csv" with the source '
    '{{"type": "dataset", "dataset": "dset_..."}}.')
#: The line under a table that shows the top rows of a limit.
SHOWN_OF_TEXT = "{shown:,} of {matched:,} rows"
#: The line under a table of a partial set.
PARTIAL_TABLE_TEXT = ('Partial: the fetch of this dataset stopped at its bound "{bound}", '
                      "so the table holds only the rows read before it.")
#: The line under a table that holds a cell past the cap.
CUT_CELLS_TEXT = "Some cells are longer than {cap:,} characters, so this PDF cuts them."
#: The line under a table that no row matched.
NO_ROWS_TEXT = "No row matched the query."
#: The group cell of the row that folds the groups past the cap of an
#: aggregate. Fixed text, so a real group named "other" stays distinct.
OTHER_GROUPS_TEXT = "All other groups"
#: The group cell of the rows with no value in the group column.
NO_GROUP_TEXT = "(none)"


class DocumentError(ValueError):
    """The spec cannot make a document. The message says what to fix."""


def _scan(value: Any, path: str, depth: int = 0) -> None:
    """Refuse a key of :data:`_REFUSED_KEYS` anywhere, and a deep nest."""
    if depth > _MAX_DEPTH:
        raise DocumentError(f"{path} nests too deep")
    if isinstance(value, dict):
        for key, inner in value.items():
            if str(key).strip().lower() in _REFUSED_KEYS:
                raise DocumentError(
                    f'{path}.{key}: a document takes text and numbers only. '
                    f"{product_name()} draws every visual itself, from a \"visual\" spec")
            _scan(inner, f"{path}.{key}", depth + 1)
    elif isinstance(value, list):
        for i, inner in enumerate(value):
            _scan(inner, f"{path}[{i}]", depth + 1)


def _text(data: dict[str, Any], key: str, limit: int, where: str, *,
          required: bool = False) -> str:
    raw = data.get(key)
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if required:
            raise DocumentError(f'{where}: "{key}" is required')
        return ""
    if not isinstance(raw, (str, int, float)):
        raise DocumentError(f'{where}: "{key}" must be text')
    value = str(raw).replace("\r", "").strip()
    if len(value) > limit:
        raise DocumentError(f'{where}: "{key}" is longer than {limit} characters. Shorten it')
    return value


def _bullets(data: dict[str, Any], where: str, most: int) -> list[str]:
    raw = data.get("bullets")
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise DocumentError(f'{where}: "bullets" must be a list of text')
    if len(raw) > most:
        raise DocumentError(f'{where}: at most {most} bullets. Split it across slides or sections')
    out = []
    for i, item in enumerate(raw):
        out.append(_text({"b": item}, "b", BULLET_MAX, f"{where}.bullets[{i}]", required=True))
    return out


def filename_of(title: str, given: str = "") -> str:
    """A safe ``.pdf`` file name from *given*, else from *title*."""
    stem = (given or title or "Document").strip()
    if stem.lower().endswith(".pdf"):
        stem = stem[:-4]
    stem = _FILENAME_UNSAFE.sub(" ", stem)
    stem = " ".join(stem.split())[:FILENAME_MAX].strip(" .") or "Document"
    return f"{stem}.pdf"


def _over_page(data: dict[str, Any]) -> bool:
    """True for table data with more columns or rows than one table image.
    Such a table also goes to an Excel file."""
    from acb_skills import whatsapp_render as render

    columns, rows = data.get("columns"), data.get("rows")
    return (isinstance(columns, list) and isinstance(rows, list)
            and (len(columns) > render.MAX_COLUMNS or len(rows) > render.MAX_ROWS))


def _table_page(data: dict[str, Any], where: str) -> dict[str, Any]:
    """CAPS-4: the typed table that the PDF draws.

    A table holds at most :data:`TABLE_MAX_COLUMNS` columns and
    :data:`TABLE_MAX_ROWS` rows. The PDF draws every one of them (task 7357):
    a long table goes on to the next page."""
    columns, rows = data.get("columns"), data.get("rows")
    if not isinstance(columns, list) or not isinstance(rows, list):
        return data  # ``_table_part`` refuses the shape with its own words
    if len(columns) > TABLE_MAX_COLUMNS or len(rows) > TABLE_MAX_ROWS:
        raise DocumentError(
            f"{where}.visual: a table holds at most {TABLE_MAX_COLUMNS} columns and "
            f"{TABLE_MAX_ROWS} rows. For more, make a spreadsheet with format "
            '"spreadsheet"')
    # Fix round 1: a row with more cells than the header is cut to the
    # header, here and in the Excel file, and the subtitle says so.
    heads = len(columns)
    if not any(isinstance(r, list) and len(r) > heads for r in rows):
        return data
    rows = [r[:heads] if isinstance(r, list) else r for r in rows]
    return {**data, "rows": rows, "subtitle": _with_note(data, "Extra cells are cut.")}


def _table_part(raw: dict[str, Any], where: str) -> dict[str, Any]:
    """A typed table as the ``table`` part of the layout. ``pdf_render`` draws
    it as real text that wraps, never as one picture (task 7357)."""
    from acb_skills import whatsapp_render as render

    at = f"{where}.visual"
    data = _table_page(raw, where)
    title = _text(data, "title", 80, at, required=True)
    subtitle = _text(data, "subtitle", 120, at)
    caption = _text(data, "caption", CAPTION_MAX, at)
    columns, rows = data.get("columns"), data.get("rows")
    if not isinstance(columns, list) or not columns:
        raise DocumentError(f'{at}: "columns" must be a list of column names')
    if not isinstance(rows, list) or not rows:
        raise DocumentError(f"{at}: a table needs at least one row")
    try:
        cells = render.table_cells(columns, rows, render.WHOLE_TEXT_MAX + 1)
    except ValueError as exc:
        raise DocumentError(f"{at}: {exc}") from exc
    return {"typed": True, "title": title, "subtitle": subtitle,
            "columns": [str(c) for c in columns], "rows": cells,
            "notes": [caption] if caption else []}


def _with_note(data: dict[str, Any], note: str) -> str:
    """The subtitle of a cut table: the given subtitle and *note*, or *note*
    alone when both pass 120 characters."""
    given = str(data.get("subtitle") or "").strip()
    return f"{given} · {note}" if given and len(given) + len(note) + 3 <= 120 else note


def _over_header(columns: list[Any], rows: list[Any]) -> int:
    """The count of *rows* with more cells than the header *columns*."""
    return sum(1 for r in rows if isinstance(r, list) and len(r) > len(columns))


def _items(spec: dict[str, Any], key: str) -> list[Any]:
    """The list at *key*, or none. :func:`prepare` refuses another shape, so
    a scan of the raw spec must not raise on it first."""
    items = spec.get(key)
    return items if isinstance(items, list) else []


def wide_rows(spec: Any) -> int:
    """Fix round 2: the count of rows, over every table visual of *spec*,
    that hold cells past the header. The page and the file cut them."""
    n = 0
    if not isinstance(spec, dict):
        return n
    for key in ("slides", "sections"):
        for item in _items(spec, key):
            visual = item.get("visual") if isinstance(item, dict) else None
            if (isinstance(visual, dict)
                    and str(visual.get("kind") or "").strip().lower() == "table"
                    and isinstance(visual.get("columns"), list)
                    and isinstance(visual.get("rows"), list)):
                n += _over_header(visual["columns"], visual["rows"])
    return n


#: Fix round 2: the last row of a sheet whose rows were cut to the header.
SHEET_CUT_NOTE = ("Note: {n} rows had cells past the header. This sheet holds the header "
                  "columns only.")


def full_tables(spec: Any) -> list[tuple[str, list[Any], list[Any]]]:
    """CAPS-4: ``(title, columns, rows)`` of each table visual of *spec* that
    one page does not hold, in the order of the document."""
    out: list[tuple[str, list[Any], list[Any]]] = []
    if not isinstance(spec, dict):
        return out
    for key in ("slides", "sections"):
        for item in _items(spec, key):
            visual = item.get("visual") if isinstance(item, dict) else None
            if (isinstance(visual, dict)
                    and str(visual.get("kind") or "").strip().lower() == "table"
                    and _over_page(visual)):
                out.append((str(visual.get("title") or ""), list(visual["columns"]),
                            list(visual["rows"])))
    return out


def table_workbook(tables: list[tuple[str, list[Any], list[Any]]]) -> bytes:
    """CAPS-4: ONE ``.xlsx`` with a sheet for each table of *tables*, every
    row and column, through the one XLSX writer (``gateway.xlsx_export``).
    Raises ``ValueError`` (``SpreadsheetError``) past its caps."""
    from gateway import xlsx_export as xe

    if len(tables) > xe.MAX_SHEETS:
        raise DocumentError(
            f"a document holds at most {xe.MAX_SHEETS} tables of more than one page")
    names = xe.sheet_names([title or f"Table {i + 1}" for i, (title, _c, _r) in enumerate(tables)])
    plans, data = [], []
    for name, (_title, columns, rows) in zip(names, tables, strict=True):
        # Fix round 1: a row is cut to the header, as on the page.
        keys = [f"c{j + 1}" for j in range(len(columns))]
        heads = [str(c) for c in columns]
        plans.append(xe.SheetPlan(name=name, source={"type": "rows"},
                                  columns=tuple(xe.Column(field=k, header=h)
                                                for k, h in zip(keys, heads, strict=True))))
        sheet_rows = [dict(zip(keys, r if isinstance(r, list) else [r], strict=False))
                      for r in rows]
        cut = _over_header(columns, rows)
        if cut and keys:
            sheet_rows.append({keys[0]: SHEET_CUT_NOTE.format(n=cut)})
        data.append(xe.Table(
            fields=[xe.Field(k, h) for k, h in zip(keys, heads, strict=True)],
            rows=sheet_rows))
    return xe.build(plans, data).data


def _visual(raw: Any, where: str) -> dict[str, Any]:
    """One visual, drawn by the chat image builder in print mode."""
    from acb_skills import whatsapp_ui as wui

    if not isinstance(raw, dict):
        raise DocumentError(f'{where}: "visual" must be an object with "kind" and its data')
    kind = str(raw.get("kind") or "").strip().lower()
    if kind not in VISUAL_KINDS:
        raise DocumentError(f'{where}: "visual.kind" must be one of: {", ".join(VISUAL_KINDS)}')
    data = {k: v for k, v in raw.items() if k != "kind"}
    try:
        with wui.printing():
            msg = wui.build(kind, data)
    except (ValueError, TypeError, OverflowError) as exc:
        raise DocumentError(f"{where}.visual: {exc}") from exc
    if msg.svg:
        return {"svg": msg.svg, "rendition": msg.rendition}
    if msg.png:
        return {"png": base64.b64encode(msg.png).decode("ascii"), "rendition": msg.rendition}
    raise DocumentError(f"{where}.visual: it could not be drawn")


#: A card (SVG, 640 units wide) taller than this would print too small to
#: read in one box. Its content then prints as a table, over several pages.
CARD_MAX_HEIGHT = {"report": 1300, "deck": 900}
_SVG_HEIGHT = re.compile(r'^<svg[^>]*? height="(\d+)"')


def _rows_of_card(kind: str, data: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    """The columns and the rows of a card that :func:`_visual` drew. They hold
    what the card shows: each value with its unit, total or count."""
    from acb_skills import whatsapp_cards as cards
    from acb_skills import whatsapp_render as render

    def of(key: str) -> list[Any]:
        value = data.get(key)
        return value if isinstance(value, list) else []

    def text(value: Any, unit: str = "") -> str:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return render.fmt(float(value), unit)
        return "" if value is None else str(value)

    def pick(item: dict[str, Any], *keys: str) -> list[str]:
        return [text(item.get(k)) for k in keys]

    if kind == "board":
        rows = []
        for col in of("columns"):
            name, held = str(col.get("name") or ""), col.get("cards") or []
            shown = held[:cards.MAX_CARDS]
            rows += [[name, *pick(card, "title", "meta", "tone")] for card in shown]
            total = col.get("total")
            count = int(total) if isinstance(total, (int, float)) else len(held)
            if count > len(shown):
                rows.append([name, f"+{count - len(shown)} more", "", ""])
            elif not count:
                rows.append([name, "Empty", "", ""])
        return ["Column", "Card", "Detail", "Status"], rows
    if kind == "timeline":
        return ["Date", "Event", "Detail", "State"], [
            pick(e, "date", "title", "detail", "state") for e in of("events")]
    if kind == "agenda":
        return ["Start", "End", "Title", "Detail"], [
            pick(i, "start", "end", "title", "detail") for i in of("items")] + [
            ["All day", "", str(x), ""] for x in of("all_day")]
    if kind == "gantt" or (kind == "chart" and data.get("type") == "gantt"):
        rows = [[*pick(r, "label", "start", "end", "status"),
                 "" if r.get("progress") is None else f"{text(r['progress'])}%"]
                for r in of("rows")]
        if data.get("today"):
            rows.append(["Today", str(data["today"]), "", "", ""])
        return ["Item", "Start", "End", "Status", "Progress"], rows
    if kind == "stats":
        return ["Figure", "Value", "Change", "Note"], [
            pick(t, "label", "value", "delta", "hint") for t in of("tiles")]
    labels, values = of("labels"), of("values")
    if kind == "chart" and labels and len(labels) == len(values):
        unit = data.get("unit") if isinstance(data.get("unit"), str) else ""
        totals = of("totals")
        shown = ([f"{text(v)} / {text(t)}" for v, t in zip(values, totals, strict=True)]
                 if len(totals) == len(values) else
                 [f"{text(v)}%" if data.get("type") == "progress" else text(v, unit[:8])
                  for v in values])
        return ["Item", "Value"], [[str(a), b] for a, b in zip(labels, shown, strict=True)]
    return [], []


def _fitted(raw: dict[str, Any], drawn: dict[str, Any], fmt: str,
            where: str) -> tuple[str, dict[str, Any]]:
    """``("visual", drawn)``, or ``("table", part)`` for a card too tall."""
    height = _SVG_HEIGHT.match(str(drawn.get("svg") or ""))
    if not height or int(height[1]) <= CARD_MAX_HEIGHT[fmt]:
        return "visual", drawn
    columns, rows = _rows_of_card(str(raw.get("kind") or "").strip().lower(), raw)
    if not rows:
        return "visual", drawn
    table = {k: raw[k] for k in ("title", "subtitle", "caption") if raw.get(k)}
    return "table", _table_part({**table, "columns": columns, "rows": rows}, where)


def _bound(raw: Any, where: str) -> bool:
    """True when *raw* is a visual that binds a dataset (DATA-2g). A visual
    with typed ``rows`` and a ``dataset`` together is refused."""
    if not isinstance(raw, dict) or "dataset" not in raw:
        return False
    if "rows" in raw:
        raise DocumentError(f"{where}.visual: {ROWS_AND_DATASET_TEXT}")
    return True


def _slide(raw: Any, i: int) -> dict[str, Any]:
    where = f"slides[{i}]"
    if not isinstance(raw, dict):
        raise DocumentError(f"{where} must be an object")
    kind = str(raw.get("type") or "content").strip().lower()
    if kind not in SLIDE_TYPES:
        raise DocumentError(f'{where}: "type" must be one of: {", ".join(SLIDE_TYPES)}')
    slide: dict[str, Any] = {
        "type": kind,
        "title": _text(raw, "title", TITLE_MAX, where, required=kind != "quote"),
        "subtitle": _text(raw, "subtitle", SUBTITLE_MAX, where),
        "text": _text(raw, "text", TEXT_MAX, where),
        "bullets": _bullets(raw, where, MAX_BULLETS),
    }
    if kind == "quote":
        slide["quote"] = _text(raw, "quote", QUOTE_MAX, where, required=True)
        slide["by"] = _text(raw, "by", SUBTITLE_MAX, where)
    if raw.get("visual") is not None:
        if kind != "content":
            raise DocumentError(f'{where}: only a "content" slide holds a visual')
        slide["visual"] = raw["visual"]
    return slide


def _section(raw: Any, i: int) -> dict[str, Any]:
    where = f"sections[{i}]"
    if not isinstance(raw, dict):
        raise DocumentError(f"{where} must be an object")
    section: dict[str, Any] = {
        "heading": _text(raw, "heading", TITLE_MAX, where),
        "text": _text(raw, "text", TEXT_MAX * 2, where),
        "bullets": _bullets(raw, where, MAX_BULLETS * 2),
    }
    if raw.get("visual") is not None:
        section["visual"] = raw["visual"]
    if not (section["heading"] or section["text"] or section["bullets"] or "visual" in section):
        raise DocumentError(f"{where} is empty")
    return section


def prepare(data: Any, *, today: date | None = None,
            tables: dict[int, dict[str, Any]] | None = None) -> dict[str, Any]:
    """The checked spec as a layout for ``pdf_render``, or :class:`DocumentError`.

    Every visual is drawn here, once, by code. The layout holds text, the
    SVG of our own renderers, the PNG of our own chart engine, and each table
    as its rows.

    *tables* holds the table of each section whose visual binds a dataset,
    by the index of the section (DATA-2g). Only :func:`make_document` gives
    it, with a pending table that it fills after the reads. A bound visual
    with no table here is refused, and so is a bound visual on a slide.
    """
    if not isinstance(data, dict):
        raise DocumentError('"data" must be an object')
    _scan(data, "data")
    fmt = str(data.get("format") or "").strip().lower()
    if fmt in (SPREADSHEET, CSV):
        # Only the web chat's make_document makes one. A WhatsApp document is
        # a PDF, so the answer says so and sends nothing (DOC-6, DATA-2e).
        what = "an Excel spreadsheet" if fmt == SPREADSHEET else "a CSV file"
        raise DocumentError(
            f"{what} cannot be sent on WhatsApp yet. Nothing was "
            "exported. Say so, and offer it in the web chat")
    if fmt not in FORMATS:
        raise DocumentError(f'"format" must be one of: {", ".join(FORMATS)}')
    title = _text(data, "title", TITLE_MAX, "data", required=True)
    layout: dict[str, Any] = {
        "format": fmt,
        "title": title,
        "subtitle": _text(data, "subtitle", SUBTITLE_MAX, "data"),
        "for": _text(data, "for", SUBTITLE_MAX, "data"),
        "date": _text(data, "date", 40, "data") or (today or date.today()).strftime("%d %b %Y"),
    }
    key, most, one = (("slides", MAX_SLIDES, _slide) if fmt == "deck"
                      else ("sections", MAX_SECTIONS, _section))
    raw_items = data.get(key)
    if not isinstance(raw_items, list) or not raw_items:
        raise DocumentError(f'a {fmt} needs "{key}": a list of at least one')
    if len(raw_items) > most:
        raise DocumentError(f"a {fmt} holds at most {most} {key}. Merge or cut some")
    items = [one(raw, i) for i, raw in enumerate(raw_items)]
    if sum(1 for it in items if "visual" in it) > MAX_VISUALS:
        raise DocumentError(f"a document holds at most {MAX_VISUALS} visuals")
    for i, item in enumerate(items):
        if "visual" not in item:
            continue
        where = f"{key}[{i}]"
        if not _bound(item["visual"], where):
            raw = item["visual"]
            if isinstance(raw, dict) and str(raw.get("kind") or "").strip().lower() == "table":
                del item["visual"]
                item["table"] = _table_part(raw, where)
            else:
                part, value = _fitted(raw, _visual(raw, where), fmt, where)
                del item["visual"]
                item[part] = value
            continue
        if fmt == "deck":
            raise DocumentError(f"{where}.visual: {DECK_TABLE_TEXT}")
        part = (tables or {}).get(i)
        if part is None:
            raise DocumentError(f"{where}.visual: {UNBOUND_TABLE_TEXT}")
        del item["visual"]
        item["table"] = part
    layout[key] = items
    return layout


def rendition(layout: dict[str, Any], filename: str) -> str:
    """What the thread keeps of a sent document: its name and its outline."""
    if layout["format"] == "deck":
        heads = [s.get("title") or s.get("quote", "")[:40] for s in layout["slides"]]
        what = f"deck, {len(heads)} slides"
    else:
        heads = [s.get("heading") for s in layout["sections"] if s.get("heading")]
        what = f"report, {len(layout['sections'])} sections"
    return f"[Document: {filename} · {what}] " + " · ".join(h for h in heads if h)


__all__ = [
    "BOUND_KEYS",
    "CSV",
    "DECK_TABLE_TEXT",
    "FORMATS",
    "MAX_SECTIONS",
    "MAX_SLIDES",
    "MAX_VISUALS",
    "ROWS_AND_DATASET_TEXT",
    "SLIDE_TYPES",
    "SPREADSHEET",
    "TOO_MANY_ROWS_TEXT",
    "UNBOUND_TABLE_TEXT",
    "VISUAL_KINDS",
    "DocumentError",
    "announce_saved",
    "filename_of",
    "make_document",
    "prepare",
    "rendition",
    "save_outputs",
]


# ── The web chat: the same document, as a file in the chat (H-315) ─────────


async def make_document(spec: dict[str, Any]) -> dict[str, Any]:
    """Make a FILE from Metorite's data: a PDF deck, a PDF report, or an Excel
    spreadsheet. A deck or a report is slides or pages with charts, tiles and
    tables. The member gets a card with a preview and a download. Collect the
    facts first (CRM, email, projects). Never invent a number.

    An export, Excel or spreadsheet ask is {"format": "spreadsheet", "title",
    "sheets": [1-10 of {"name", "source", "columns", "where", "sort",
    "group_by", "totals"}]}. The server reads the records as the member and
    writes ALL matching rows, so do not read them first and never type them
    in. source: {"type": "crm", "module": leads|deals|
    contacts|organizations|a module name, filters "q", "owner" ("me"),
    "status_id", "created_from", "created_to", "updated_from", "updated_to",
    "custom": {key: value}} or {"type": "tasks", filters "project_id",
    "status_category", "assignees", "overdue", "due_before", "tags", "q",
    "scope": "mine"} or {"type": "dataset", "dataset": "dset_..."} (every
    row of a data_fetch dataset) or {"type": "stored", "ref": "tr_...",
    "path"} (the JSON rows of a stored tool result, such as an api_read
    answer. "path" picks a list, as "data.invoices") or {"type": "rows",
    "rows": [{key: value}]} (5,000 rows you hold). One file takes crm, or
    tasks, or dataset, or rows and stored sources. A file holds at most
    200,000 rows from a stored result, 100,000 from a dataset, 10,000 CRM
    rows, 5,000 task rows. "format": "csv" with one dataset sheet holds a
    whole dataset.
    If "cut" or "partial" comes back, say it. columns:
    field names or {"field",
    "header", "type": text|number|integer|currency|date|datetime}. where:
    [{"field", "equals"|"contains"|"in"|"empty": value}]. sort: ["-amount"].
    group_by: a field, with a subtotal for each group. totals: true. A wrong
    field answers with the fields that exist. Say the row count and filters.

    spec: {"format": "deck"|"report", "title", "subtitle", "for" (who it is
    for), "filename",
    deck: "slides": [{"type": "cover"|"section"|"content"|"quote"|"closing",
    "title", "subtitle", "text", "bullets" (8), "quote", "by", "visual"}]
    x 1-20;
    report: "sections": [{"heading", "text", "bullets", "visual"}] x 1-30}.
    A "visual" is {"kind": chart|stats|table|board|timeline|gantt|agenda,
    "title", ...}, at most 12, and only on a "content" slide:
    - chart: {"type": bar|line|area|donut|funnel|progress|waterfall|...,
      "labels", "values" (or "series": [{"name", "values"}]), "unit"}
    - stats: {"tiles": [{"label", "value", "delta", "good": "up"|"down"}]}
    - table: {"columns" (15), "rows": [[cell]] (500)}, or in a report
      {"dataset": "dset_...", "query" (as data_query), "columns"}: the
      server draws up to 200 rows of the dataset. Never type its rows.
    - board: {"columns": [{"name", "cards": [{"title", "meta"}]}]}
    - timeline: {"events": [{"date", "title", "state"}]}
    - gantt: {"rows": [{"label", "start", "end"}]}
    - agenda: {"items": [{"start": "09:30", "end", "title", "detail"}]}
    Text and numbers only: **bold** works, and no HTML, image or URL. One
    idea a slide: a title that says the point, 3 to 5 short bullets or one
    visual with a lead line.

    Returns {"ok": true, "path"}: a card shows the file, so name it in words
    and paste no link. Or {"ok": false, "error"}: fix the spec, call again.
    """
    import asyncio
    import json

    from acb_skills.whatsapp_ui import current_run

    fmt = str(spec.get("format") or "").strip().lower() if isinstance(spec, dict) else ""
    if fmt == SPREADSHEET:
        # DOC-6: one tool for a PDF and an Excel file (option D, task 4144), so
        # the request carries no extra tool. The one XLSX writer builds it.
        from acb_skills.spreadsheets import make_file

        return await make_file({k: v for k, v in spec.items() if k != "format"})
    if fmt == CSV:
        # DATA-2e: a whole dataset as CSV, through the one CSV writer.
        from acb_skills.spreadsheets import make_csv

        return await make_csv({k: v for k, v in spec.items() if k != "format"})
    if current_run() is not None:
        return {"ok": False, "error": 'on WhatsApp, call whatsapp_ui kind "document"'}
    full = full_tables(spec)
    counts: list[dict[str, Any]] = []
    try:
        # DATA-2g: every check that needs no read runs first, the whole of
        # prepare included. A pending table stands in for each bound visual,
        # and the reads fill it after. So a bad spec spends no count.
        shapes = _bound_shapes(spec) if fmt == "report" else []
        layout = await asyncio.to_thread(
            lambda: prepare(spec,
                            tables={shape.index: {} for shape in shapes}))
        # CAPS-4: every row of a typed table that one page does not hold. It
        # needs no read, so it also runs before the reads.
        sheet = await asyncio.to_thread(table_workbook, full) if full else b""
        if shapes:
            counts = await _bind_tables(shapes, layout["sections"])
    except (ValueError, TypeError, OverflowError) as exc:
        return {"ok": False, "error": str(exc)}
    given = spec.get("filename") if isinstance(spec, dict) else None
    name = filename_of(layout["title"], given if isinstance(given, str) else "")
    try:
        from gateway.pdf_render import render_pdf  # the ONE PDF seam
    except ImportError:  # pragma: no cover - the skill runs in the gateway
        return {"ok": False, "error": "this server cannot make a PDF"}
    try:
        pdf = await render_pdf("document", json.dumps(layout, ensure_ascii=False),
                               member=_member(), org=_org())
    except ValueError as exc:  # pdf_render.PdfRenderError says what to fix
        return {"ok": False, "error": f"the PDF could not be made: {exc}"}
    suffixes = (".pdf", ".xlsx") if full else (".pdf",)
    saved = await save_outputs(name[: -len(".pdf")], suffixes,
                               lambda _rels: {".pdf": pdf, ".xlsx": sheet}, announce=True)
    if "error" in saved:
        # A quota, no thread folder, no workspace, a link: nothing was
        # written, so no "ok" (review of H-315).
        return {"ok": False, "error": f"the PDF was made but not saved: {saved['error']}"}
    written = saved["files"][".pdf"]
    out: dict[str, Any] = {
        "ok": True, "path": written["path"], "download_url": written.get("download_url"),
        "note": "A card in the chat shows the file. Name it in words, say in "
                "one line what it holds, and paste no link."}
    if full:
        out["table_file"] = saved["files"][".xlsx"]["path"]
        out["note"] = ("Two cards in the chat show the PDF and an Excel file of its long "
                       "tables. Say so in words, and paste no link.")
    cut = wide_rows(spec)
    if cut:
        held = "The PDF and the Excel file hold" if full else "The PDF holds"
        out["note"] += (f" {cut} rows had cells past the header. {held} the header columns "
                        "only. Say so.")
    if counts:
        # DATA-2g: the counts of each table, never a cell.
        out["tables"] = counts
        out["note"] += " Say how many rows each table shows."
        if full:
            out["note"] += " The Excel file does not hold a table of a dataset."
        if any(c["partial"] for c in counts):
            out["note"] += " A table comes from a partial dataset: say that its data is partial."
    return out


# ── A table of a dataset (DATA-2g, ``datasets.md`` §7a) ─────────────────────


class _Bound:
    """The checked shape of one bound visual, before its query runs."""

    def __init__(self, index: int, handle: Any, query: Any, columns: list[str] | None,
                 title: str) -> None:
        self.index, self.where = index, f"sections[{index}]"
        self.handle, self.query = handle, query
        self.columns, self.title = columns, title


def _bound_shapes(spec: Any) -> list[_Bound]:
    """The checked shape of each bound visual of a report, by its section.

    These checks need no read. :func:`make_document` runs them, then the
    whole of :func:`prepare`, before the first query. So a spec error spends
    no count of the limiter and reads no row."""
    sections = spec.get("sections") if isinstance(spec, dict) else None
    if not isinstance(sections, list):
        return []
    return [_bound_shape(s["visual"], i) for i, s in enumerate(sections)
            if isinstance(s, dict) and _bound(s.get("visual"), f"sections[{i}]")]


def _aggregate_query(query: Any) -> bool:
    """True for a query of the grammar with ``group_by`` or ``measures``."""
    return isinstance(query, dict) and (
        query.get("group_by") is not None or query.get("measures") is not None)


def _bound_shape(raw: dict[str, Any], index: int) -> _Bound:
    """The checks of one bound visual that need no read (see :func:`_bound_shapes`)."""
    from gateway.datasets.bounds import MAX_TABLE_COLUMNS

    at = f"sections[{index}].visual"
    if str(raw.get("kind") or "").strip().lower() != "table":
        raise DocumentError(f'{at}: a visual with "dataset" is a table: "kind": "table"')
    unknown = sorted(str(k) for k in raw if k not in BOUND_KEYS)
    if unknown:
        raise DocumentError(f"{at}: a table of a dataset takes {', '.join(BOUND_KEYS)}, "
                            f"not {', '.join(k[:40] for k in unknown[:5])}")
    query = raw.get("query")
    if query is not None and not isinstance(query, dict):
        raise DocumentError(f'{at}: "query" is an object, as data_query takes it')
    columns = raw.get("columns")
    if columns is not None:
        if (not isinstance(columns, list) or not 1 <= len(columns) <= MAX_TABLE_COLUMNS
                or not all(isinstance(c, str) and c.strip() for c in columns)):
            raise DocumentError(
                f'{at}: "columns" is a list of 1 to {MAX_TABLE_COLUMNS} column names')
        columns = [c.strip() for c in columns]
    elif not _aggregate_query(query):
        raise DocumentError(f'{at}: a table of rows needs "columns": 1 to '
                            f"{MAX_TABLE_COLUMNS} column names of the dataset")
    return _Bound(index, raw.get("dataset"), query, columns,
                  _text(raw, "title", TITLE_MAX, at))


def _cell(value: Any) -> str:
    """One value of a row as text, cut at ``bounds.MAX_TABLE_CELL_CHARS``.
    A cut cell ends in "…", and the table says so (:data:`CUT_CELLS_TEXT`)."""
    import json
    from decimal import Decimal

    from gateway.datasets.bounds import MAX_TABLE_CELL_CHARS

    if value is None:
        text = ""
    elif isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, float) and value.is_integer():
        text = str(int(value))
    elif isinstance(value, (str, int, float, Decimal)):
        text = str(value)
    else:
        text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text) > MAX_TABLE_CELL_CHARS:
        text = text[:MAX_TABLE_CELL_CHARS - 1] + "…"
    return text


def _aggregate_part(body: dict[str, Any], shape: _Bound,
                    labels: dict[str, str]) -> tuple[list[str], list[list[str]]]:
    """The headers and the rows of an aggregate: the group, then each measure."""
    measures = [k for k in body.get("totals", {}) if k != "rows"] or ["rows"]
    group = body.get("group_by")
    names = ([group] if group else []) + measures
    columns = shape.columns or names
    unknown = [c for c in columns if c not in names]
    if unknown:
        raise DocumentError(f'{shape.where}.visual: "{unknown[0][:64]}" is not a column of '
                            f"this query. Use: {', '.join(names)}")

    def line(key: Any, values: dict[str, Any]) -> list[str]:
        cells = {**values, **({group: NO_GROUP_TEXT if key is None else key} if group else {})}
        return [_cell(cells.get(c)) for c in columns]

    if not group:
        return [labels.get(c, c) for c in columns], [line(None, body.get("totals", {}))]
    rows = [line(g.get("key"), g) for g in body.get("groups", [])]
    if body.get("other"):
        rows.append([OTHER_GROUPS_TEXT if c == group else _cell(body["other"].get(c))
                     for c in columns])
    return [labels.get(c, c) for c in columns], rows


async def _bind_tables(shapes: list[_Bound], sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Run the query of each bound table of a report ONCE (DATA-2g, §7a), and
    put its table into the pending ``table`` of its section of the layout.

    The caller runs :func:`_bound_shapes` and :func:`prepare` first. Two
    checks need the read, so they run after it and spend the count by
    design: a column that the set or the query does not have, and a list
    that matches more rows than the table shows, with no ``limit``.

    Returns the counts of each table for the answer. The caller is the run's
    Binding (``spreadsheets._dataset_caller``), never a value of the spec.
    Each table spends one count of the ``data_query`` limiter, in
    ``run_query``. A refusal raises :class:`DocumentError` with a fixed
    text, and no cell."""

    from acb_common import get_logger
    from gateway.datasets import bounds
    from gateway.datasets import query as dq

    from acb_skills.spreadsheets import _dataset_caller

    log = get_logger("acb_skills.documents")
    try:
        caller = _dataset_caller()
    except ValueError as exc:
        log.info("document.dataset_table", handle=None, rows=None, matched=None,
                 code="refused")
        raise DocumentError(f"{shapes[0].where}.visual: {exc} Nothing was made.") from None
    counts: list[dict[str, Any]] = []
    for shape in shapes:
        outcome = await dq.run_query(caller, shape.handle, shape.query,
                                     list_cap=bounds.MAX_TABLE_ROWS)
        if outcome.body is None:
            log.info("document.dataset_table", handle=None, rows=None, matched=None,
                     code=outcome.code)
            raise DocumentError(f"{shape.where}.visual: {outcome.refusal} Nothing was made.")
        body = outcome.body
        labels = {key: label for key, label in outcome.fields}
        matched = int(body.get("matched") or 0)
        notes: list[str] = []
        if "totals" in body:
            columns, rows = _aggregate_part(body, shape, labels)
        else:
            wanted = shape.columns or []  # _bound_shape asks a list for its columns
            missing = [c for c in wanted if c not in labels]
            if missing:
                raise DocumentError(f'{shape.where}.visual: "{missing[0][:64]}" is not a '
                                    "column of the dataset")
            listed = body.get("rows") or []
            limited = isinstance(shape.query, dict) and shape.query.get("limit") is not None
            if matched > len(listed) and not limited:
                raise DocumentError(f"{shape.where}.visual: " + TOO_MANY_ROWS_TEXT.format(
                    matched=matched, cap=bounds.MAX_TABLE_ROWS))
            columns = [labels.get(c, c) for c in wanted]
            rows = [[_cell(r.get(c)) for c in wanted] for r in listed]
            if matched > len(listed):
                notes.append(SHOWN_OF_TEXT.format(shown=len(listed), matched=matched))
        if not rows:
            notes.append(NO_ROWS_TEXT)
        partial = bool(body.get("partial"))
        if partial:
            stop = body.get("stopped_by")
            notes.append(PARTIAL_TABLE_TEXT.format(
                bound=stop if isinstance(stop, str) and stop.isidentifier() else "a bound"))
        if any(len(x) == bounds.MAX_TABLE_CELL_CHARS and x.endswith("\u2026")
               for r in rows for x in r):
            notes.append(CUT_CELLS_TEXT.format(cap=bounds.MAX_TABLE_CELL_CHARS))
        sections[shape.index]["table"] = {
            "title": shape.title, "columns": [_cell(c) for c in columns],
            "rows": rows, "notes": notes}
        counts.append({"section": shape.index, "rows": len(rows), "matched": matched,
                       "partial": partial})
        log.info("document.dataset_table", handle=body.get("dataset"), rows=len(rows),
                 matched=matched, code=outcome.code)
    return counts


def _member() -> str:
    """The run's member: the run's own ContextVar, never the spec."""
    try:
        from acb_skills.memory_tools import _get_memory_user_id

        return _get_memory_user_id() or "unknown"
    except Exception:
        return "unknown"


def _org() -> str | None:
    """The tenant the run bound, never the spec."""
    try:
        from acb_common.db import current_tenant

        return current_tenant()
    except Exception:
        return None


# ── The safe write of a chat document (H-236) ──────────────────────────────
#
# A sandbox container mounts the chat's outputs folder read-write, and a
# command in it can plant a link there. ``write_artifact`` resolves its path
# with plain path calls, so a write through a planted link could change a
# host file outside the tenant dir. So a document goes through the safe
# opener, under the broker's dir lock, as ``package_artifacts`` does: each
# file is a NEW file (``safe_open.publish_bytes``), a link at any depth fails
# the write, and a name that is taken, also by a link, is never replaced.

#: The most stems tried before the write gives up.
_MAX_NAMES = 1000


def _publish_all(root: Any, rels: dict[str, str], data: dict[str, bytes]) -> bool:
    """Publish every file of one stem, or none. False when a name is taken."""
    from acb_skills import safe_open

    made: list[str] = []
    for suffix, rel in rels.items():
        try:
            safe_open.publish_bytes(root, rel, data[suffix])
        except FileExistsError:
            for done in made:
                safe_open.unlink(root, done)
            return False
        made.append(rel)
    return True


async def save_outputs(
    stem: str, suffixes: tuple[str, ...],
    contents: Any, *, announce: bool,
) -> dict[str, Any]:
    """Write the files ``<stem><suffix>`` of one document into this chat's
    outputs, with ONE free stem for all of them.

    *contents* takes ``{suffix: path}`` and returns ``{suffix: bytes}``, so a
    file can name the path of its sibling. A taken stem becomes
    ``<stem> (1)``, and every file of the set takes the same one. With
    *announce* off, each file registers the workspace and gets no card.

    Returns ``{"files": {suffix: {"path", "size", "sha256", "mime_type",
    "download_url"}}, "dest": ...}``, or ``{"error"}``. The working dir, the
    thread and the member come from the run's artifact context, never from
    the model (R5). Fence: ``tests/unit/test_chat_reports.py``.
    """
    import asyncio
    import hashlib
    import importlib
    import mimetypes
    from pathlib import Path

    from acb_skills import safe_open
    from acb_skills.agent_paths import refused_write

    wa = importlib.import_module("acb_skills.write_artifact")
    ctx = wa.artifact_context()
    if not ctx.get("workspace_root"):
        return {"error": "No workspace is configured for this run, so nothing was written."}
    # A delegated run delivers to the chat that called it (``_destination``).
    dest, delegated = wa._destination(ctx)
    batch = not delegated and wa._is_batch_run(ctx)
    root = Path(str(dest["workspace_root"])).resolve()
    folder = "outputs"
    if not batch:
        probe = f"outputs/{stem}{suffixes[0]}"
        scoped = wa._chat_document_path(probe, probe, dest)
        if isinstance(scoped, dict):
            return scoped
        folder = scoped.rsplit("/", 1)[0]
    session_id = str(dest.get("session_id") or "")
    # TC-3a: a chat that read a team chat writes no file that others read.
    reason = await wa.team_chat_write_refusal(f"{folder}/{stem}{suffixes[0]}", dest)
    if reason:
        return {"error": f"The file was refused: {reason}."}
    try:
        async with wa._chat_dir_guard(root) as over_quota:
            if over_quota:
                return {"error": "The working dir of the chat is over its quota, "
                                 "so nothing was written."}
            for n in range(_MAX_NAMES):
                name = stem if n == 0 else f"{stem} ({n})"
                rels = {sfx: f"{folder}/{name}{sfx}" for sfx in suffixes}
                for rel in rels.values():
                    reason = refused_write(root, rel, member=ctx.get("member"),
                                           thread_id=dest.get("session_id"))
                    if reason:
                        return {"error": f"The file was refused: {reason}."}
                # A batch name is free only when the history holds no write
                # there either (H-227, ``write_artifact._take_batch_name``).
                if batch and any([await wa._path_has_history(r, ctx) for r in rels.values()]):
                    continue
                data = contents(rels)
                if await asyncio.to_thread(_publish_all, root, rels, data):
                    break
            else:
                return {"error": "No free name for the file, so nothing was written."}
    except safe_open.UnsafePath:
        return {"error": "The file was refused: its folder goes through a link."}
    except OSError as exc:
        return {"error": f"The file could not be written: {exc.strerror or exc}."}
    import importlib
    wa = importlib.import_module("acb_skills.write_artifact")
    files: dict[str, dict[str, Any]] = {}
    for sfx, rel in rels.items():
        body = data[sfx]
        mime = mimetypes.guess_type(rel)[0] or "application/octet-stream"
        files[sfx] = {
            "path": rel, "size": len(body), "sha256": hashlib.sha256(body).hexdigest(),
            "mime_type": mime,
            "download_url": wa.workspace_file_url(session_id, rel)
                            if session_id else None,
        }
        mirror = asyncio.ensure_future(wa.mirror_to_blob_store(
            rel, body, mime_type=mime, action="create",
            actor=wa.BATCH_ACTOR if batch else "agent",
            target=dest if delegated else None,
        ))
        _announce(ctx, dest, files[sfx], mirror_task=mirror, announce=announce)
    return {"files": files, "dest": dest}


def _announce(ctx: Any, dest: Any, file: dict[str, Any], *, mirror_task: Any = None,
              announce: bool = True) -> None:
    """``write_artifact._notify`` for one saved file, in the chat that the
    file went to. With *announce* off, it only registers the workspace."""
    import asyncio
    import importlib
    from datetime import UTC, datetime

    wa = importlib.import_module("acb_skills.write_artifact")
    if not dest.get("session_id"):
        return
    asyncio.ensure_future(wa._notify(
        session_id=str(dest["session_id"]),
        workspace_root=str(dest["workspace_root"]),
        artifact={"path": file["path"], "name": file["path"].rsplit("/", 1)[-1],
                  "size": file["size"], "sha256": file["sha256"],
                  "mime_type": file["mime_type"],
                  "modified_at": datetime.now(tz=UTC).isoformat(), "is_dir": False},
        gateway_url=ctx.get("gateway_url", "http://127.0.0.1:8000"),
        gateway_token=ctx.get("gateway_token") or "",
        mirror_task=mirror_task,
        announce=announce,
    ))


def announce_saved(saved: dict[str, Any], suffix: str) -> None:
    """Show one file of :func:`save_outputs` as a file card, after the fact.

    ``make_report`` calls it for the PDF when the chat could not draw the
    report card, so the member still sees the file.
    """
    import importlib

    wa = importlib.import_module("acb_skills.write_artifact")
    _announce(wa.artifact_context(), saved["dest"], saved["files"][suffix])
