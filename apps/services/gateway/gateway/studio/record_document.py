"""One record of a Studio object as the source of one PDF (WS-STU D13c).

Spec: ``project-docs/specs/ai_studio_rows/D13c.md``, points 3, 8 and 9. The
door (``routes/studio/invoke.py::_run_render``) calls this module between its
two sessions, and then calls ``pdf_render.render_pdf``. The layout is the
record layout of D13a (``pdf_render.record_source``).

**It holds no write.** It runs no SQL and opens no session. The one read is
the logo of the organization, through ``acb_common.org_settings``, in a
thread. The door writes the file and the field (point 7).

**The mapping (point 3).** No template and no option: D13d owns the template.

**One PDF for every reader (round 2, P0).** The serve route gives one file to
each member who reads its field. So the door passes the fields and the values
of the live version as a viewer of it reads them, the keys that some reader
may not see (``objects_store.reader_hidden_keys``), and the relation titles
that a member with no role reads. :func:`record_layout` leaves out each such
key, and a hidden title field gives the record id as the title.

* The title is the object label, or the object name, then " — ", then the
  title of the record (``studio_fields.record_title``). With no title text,
  the record id stands in its place.
* The pairs are the fields of the record in their declared order. The label
  is the field label, or the key. A field with no value gives no pair, and so
  do a ``file`` field and a lines relation.
* **The lines (D13c-2, ``ai_studio_rows/D13c-2.md``).** The first lines field
  of the live version gives the one table (:func:`lines_field`). The columns
  are the fields of the line object in their declared order, less the back
  relation, each ``file`` field, each lines relation and each hidden key, cut
  at ``pdf_render.MAX_RECORD_COLUMNS`` (:func:`line_columns`). Each cell is
  :func:`value_text`, the one mapping. :func:`line_rows` refuses more than
  :data:`MAX_LINE_ROWS` lines with 413, and it counts the bytes of the cells
  as it goes, so it stops at :data:`MAX_RENDER_SOURCE_BYTES`.
* Each type prints one text, by :data:`TYPE_TEXT`. A ``many`` field joins its
  values with ", ". A new field type fails
  ``test_studio_document_render.py::test_each_field_type_has_one_text_rule``
  until it has a rule here.

**The caps (point 9).** :func:`render_source` raises :class:`RenderTooLarge`
(413) before any child process starts: the JSON of the record past
:data:`~acb_common.studio_fields.MAX_RECORD_BYTES`, more pairs than
``pdf_render.MAX_RECORD_FIELDS``, and a source past
:data:`MAX_RENDER_SOURCE_BYTES` with the logo as base64. A value longer than
the renderer keeps is cut at one character less, with "…". The title is cut
the same way.

**The logo (point 8).** :func:`org_logo` reads the setting ``branding``.
A GIF or a WebP logo raises :class:`LogoType` (422). A failed read, no logo
and a logo that it cannot decode each give None, so the PDF has no logo
(owner decision of 2026-12-01). It logs the reason code only, never a byte.

**Logs (point 11).** Nothing here logs a field value or a label. Fence:
``test_studio_document_render_logs.py``.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

from acb_common import get_logger
from acb_common.image_probe import sniff_image_mime
from acb_common.org_settings import load_org_setting
from acb_common.studio_fields import (
    MAX_RECORD_BYTES,
    FieldSpec,
    is_blank,
    record_title,
    title_key_of,
)

from gateway import pdf_render
from gateway.studio.csv_import import MINOR_DIGITS

__all__ = [
    "LINES_RESTRICTED",
    "LINES_RESTRICTED_TEXT",
    "LOGO_TYPE",
    "LOGO_TYPE_TEXT",
    "MAX_LINE_ROWS",
    "MAX_RENDER_SOURCE_BYTES",
    "RENDER_TOO_LARGE",
    "TOO_MANY_LINES_TEXT",
    "TYPE_TEXT",
    "LogoType",
    "RenderTooLarge",
    "column_heads",
    "file_name",
    "line_columns",
    "line_rows",
    "lines_field",
    "org_logo",
    "record_layout",
    "render_source",
    "value_text",
]

_log = get_logger("gateway.studio.record_document")

#: The most bytes of one render source, with the logo as base64 (point 9). A
#: legal record can pass it: 60 values of 2,000 characters of 4 bytes, and a
#: logo of 128 KiB (174,764 bytes of base64), make about 703,000 bytes.
MAX_RENDER_SOURCE_BYTES = 524_288

#: The code of each refusal of this module, and the sentence of a logo type.
RENDER_TOO_LARGE = "render_too_large"
LOGO_TYPE = "logo_type"
LOGO_TYPE_TEXT = ("The logo of the organization is a GIF or a WebP image. "
                  "Upload a PNG or a JPEG logo in Settings.")

_RECORD_TOO_LARGE = (f"This record holds more than {MAX_RECORD_BYTES} bytes of JSON, so no "
                     "PDF is made. Shorten a long value.")
_TOO_MANY_PAIRS = (f"A PDF holds at most {pdf_render.MAX_RECORD_FIELDS} fields, and this record "
                   "has more with a value. Clear the fields that the PDF does not need.")
_SOURCE_TOO_LARGE = (f"The text of this record, its lines and the logo hold more than "
                     f"{MAX_RENDER_SOURCE_BYTES} bytes, so no PDF is made. Shorten a long "
                     "value, or upload a smaller logo.")

#: D13c-2. The most lines of one PDF: the rows of the D13a table. The door
#: reads one more, so a read of this value plus 1 tells "too many".
MAX_LINE_ROWS = pdf_render.MAX_RECORD_ROWS
#: D13c-2, owner choice Q1 (default A). A line object with ``access`` rules.
LINES_RESTRICTED = "lines_restricted"
LINES_RESTRICTED_TEXT = (
    "The lines of this record are in an object with access rules, so one PDF cannot show them "
    "to every reader. Remove the access rules of `{name}`, then make the PDF again.")
TOO_MANY_LINES_TEXT = (f"A PDF holds at most {MAX_LINE_ROWS} lines, and this record has more. "
                       "Make the PDF from a record with fewer lines.")

#: The dash between the object and the record in a title.
_DASH = " — "
#: The mark of a cut text.
_CUT = "…"
#: The two logo types that the renderer does not take (``pdf_render._record_logo``).
_REFUSED_LOGOS = frozenset({"image/gif", "image/webp"})
_TAKEN_LOGOS = frozenset({"image/png", "image/jpeg"})


class RenderTooLarge(ValueError):
    """A cap of point 9. The door answers 413 with the sentence."""

    code = RENDER_TOO_LARGE
    status = 413


class LogoType(ValueError):
    """The logo of the organization is a GIF or a WebP image (point 8). The
    door answers 422 with :data:`LOGO_TYPE_TEXT`."""

    code = LOGO_TYPE
    status = 422

    def __init__(self) -> None:
        super().__init__(LOGO_TYPE_TEXT)


def _cut(text: str, limit: int) -> str:
    """*text*, or its first ``limit - 1`` characters and "…" when it is
    longer than *limit*. The renderer cuts at *limit* with no mark."""
    return text if len(text) <= limit else text[:limit - 1] + _CUT


def _number(v: Any) -> str:
    return str(v)


def _money(v: Mapping[str, Any]) -> str:
    """``{"minor": 1234550, "currency": "INR"}`` prints ``INR 12345.50``: the
    code, then the major amount with the minor digits of the currency, and no
    group marks."""
    currency = str(v["currency"])
    digits = MINOR_DIGITS.get(currency, 2)
    amount = Decimal(int(v["minor"])).scaleb(-digits)
    return f"{currency} {amount:.{digits}f}"


def _datetime(v: str) -> str:
    """A stored datetime (UTC, with a final ``Z``) as ``YYYY-MM-DD HH:MM UTC``."""
    text = v[:-1] + "+00:00" if v.endswith(("Z", "z")) else v
    return datetime.fromisoformat(text).strftime("%Y-%m-%d %H:%M UTC")


def _checkbox(v: Any) -> str:
    return "Yes" if v is True else "No"


def _percent(v: int) -> str:
    """Basis points as a percent: ``1250`` prints ``12.5%``."""
    return format(Decimal(int(v)).scaleb(-2).normalize(), "f") + "%"


def _duration(v: int) -> str:
    """Whole seconds as ``H:MM:SS``."""
    seconds = int(v)
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def _parts(*keys: str) -> Callable[[Mapping[str, Any]], str]:
    """The parts *keys* of a stored object, joined by a space. The order is
    fixed here, because ``jsonb`` keeps no order of the keys."""
    def text(v: Mapping[str, Any]) -> str:
        return " ".join(str(v[k]) for k in keys)
    return text


def _plain(v: Any) -> str:
    return str(v)


#: The text rule of each field type (point 3). A relation reads the titles of
#: the door, so :func:`value_text` takes them as *names* and does not use its
#: rule here. A ``file`` field gives no pair, so its rule is never used.
TYPE_TEXT: dict[str, Callable[[Any], str]] = {
    "text": _plain, "longText": _plain, "number": _number, "money": _money,
    "date": _plain, "datetime": _datetime, "checkbox": _checkbox, "select": _plain,
    "multiSelect": lambda v: ", ".join(str(x) for x in v), "person": _plain,
    "relation": _plain, "file": _plain, "url": _plain, "email": _plain, "phone": _plain,
    "geo": _parts("lat", "lng"), "richText": _plain, "rating": _number,
    "duration": _duration, "quantity": _parts("value", "unit"), "percent": _percent,
    "barcode": _plain, "autonumber": _plain, "coded": _parts("system", "code"),
}  # fmt: skip


def _one_text(field: FieldSpec, value: Any, names: Mapping[str, str | None]) -> str:
    """The text of one value of *field*. A stored value of another shape (a
    value that an older rule kept) prints as its JSON, and never fails."""
    if field.type == "relation":
        rid = value.get("id") if isinstance(value, Mapping) else None
        return str(names.get(rid) or rid) if isinstance(rid, str) else _json(value)
    try:
        return TYPE_TEXT[field.type](value)
    except (TypeError, ValueError, KeyError, ArithmeticError, AttributeError):
        return _json(value)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def value_text(field: FieldSpec, value: Any, names: Mapping[str, str | None]) -> str:
    """The text of the value of *field* in the PDF (point 3). A ``many``
    field joins its values with ", ", in the stored order. *names* maps a
    record id to its title, from ``invoke._relation_names``."""
    if field.many and isinstance(value, list):
        return ", ".join(_one_text(field, v, names) for v in value)
    return _one_text(field, value, names)


def _title(object_label: str | None, object_name: str, fields: Sequence[FieldSpec],
           record_id: str, data: Mapping[str, Any], hidden: Collection[str]) -> str:
    """The object label or name, the dash, and the record title. When some
    reader may not see the title field, the record id stands in its place."""
    head = object_label or object_name
    key = title_key_of(fields)
    words = None if key is None or key in hidden else record_title(fields, data)
    return _cut(f"{head}{_DASH}{words or record_id}", pdf_render.MAX_RECORD_LABEL_CHARS)


def hidden_title_name(*, object_label: str | None, object_name: str,
                      fields: Collection[Sequence[FieldSpec]], record_id: str,
                      hidden: Collection[str]) -> str | None:
    """BRAIN-F1. The name of the PDF of a record whose title some reader may not
    see (:func:`_title`), or None when each reader sees it. *fields* holds each
    declaration that can name the title, the stored one and the live one. *hidden* is
    the set of ``objects_store.reader_hidden_keys``, the one rule."""
    if not any(title_key_of(one) in hidden for one in fields):
        return None
    return file_name(_title(object_label, object_name, (), record_id, {}, hidden))


def lines_field(fields: Sequence[FieldSpec], hidden: Collection[str]) -> FieldSpec | None:
    """D13c-2. The lines field whose lines the PDF prints: the FIRST lines
    relation of *fields*, in the declared order. None when the object has
    none, or when that field is in *hidden* (the parent's hidden set). The
    PDF prints no other lines field, because the D13a layout has one table."""
    first = next((f for f in fields if f.type == "relation" and f.lines is not None
                  and isinstance(f.to, str)), None)
    return None if first is None or first.key in hidden else first


def line_columns(fields: Sequence[FieldSpec], via: str,
                 hidden: Collection[str]) -> tuple[FieldSpec, ...]:
    """D13c-2. The columns of the table: the fields of the line object in
    their declared order, with no back relation *via*, no ``file`` field, no
    lines relation and no key of *hidden* (the hidden set of the line
    object). Only the first ``pdf_render.MAX_RECORD_COLUMNS`` stay. A field
    after them gives no column and no refusal."""
    kept = [f for f in fields if f.key != via and f.type != "file" and f.lines is None
            and f.key not in hidden]
    return tuple(kept[:pdf_render.MAX_RECORD_COLUMNS])


def column_heads(columns: Sequence[FieldSpec]) -> list[str]:
    """D13c-2. The head of each column: the field label, or the key, cut at
    ``pdf_render.MAX_RECORD_LABEL_CHARS`` with "…"."""
    return [_cut(f.label or f.key, pdf_render.MAX_RECORD_LABEL_CHARS) for f in columns]


def line_rows(columns: Sequence[FieldSpec], lines: Sequence[Mapping[str, Any]],
              names: Mapping[str, str | None] | None) -> list[list[str]]:
    """D13c-2. The cells of the table: one row for each line in *lines* (the
    data of each line as a viewer of the live version reads it), with one cell
    for each column. Pure.

    Each cell is :func:`value_text`, cut at ``MAX_RECORD_CELL_CHARS`` with
    "…". A blank value gives an empty cell. *names* are the relation titles
    that every member may read. Raises :class:`RenderTooLarge` for more than
    :data:`MAX_LINE_ROWS` lines, and when the cells pass
    :data:`MAX_RENDER_SOURCE_BYTES`, so the door keeps no text past the cap."""
    if len(lines) > MAX_LINE_ROWS:
        raise RenderTooLarge(TOO_MANY_LINES_TEXT)
    seen = names or {}
    size = 0
    rows: list[list[str]] = []
    for data in lines:
        row: list[str] = []
        for f in columns:
            value = data.get(f.key)
            cell = "" if is_blank(value) else _cut(value_text(f, value, seen),
                                                   pdf_render.MAX_RECORD_CELL_CHARS)
            # The bytes of the cell, and its two quotes and its comma in the JSON.
            size += len(cell.encode("utf-8")) + 3
            row.append(cell)
        if size > MAX_RENDER_SOURCE_BYTES:
            raise RenderTooLarge(_SOURCE_TOO_LARGE)
        rows.append(row)
    return rows


def record_layout(*, object_label: str | None, object_name: str, fields: Sequence[FieldSpec],
                  record_id: str, data: Mapping[str, Any],
                  names: Mapping[str, str | None] | None,
                  hidden: Collection[str] = frozenset(),
                  table: tuple[Sequence[str], Sequence[Sequence[str]]] | None = None,
                  ) -> dict[str, Any]:
    """The D13a layout of one record: ``{title, fields}`` with no logo (point
    3). Pure: no I/O. Raises :class:`RenderTooLarge` for a record past a cap.

    The PDF is at most as wide as the narrowest reader (the P0 repair of
    round 2). *fields* and *data* are those of the live version as a viewer
    reads it (``InstalledApp.project``). *hidden* is each key that some reader
    may not see (``objects_store.reader_hidden_keys``): no pair holds one, and
    when it holds the title field the title is the record id. *names* are the
    relation titles that every member may read, else None for an id.

    D13c-2: *table* is ``(heads, rows)`` of the lines, from
    :func:`column_heads` and :func:`line_rows`. With no *table*, the layout
    has no ``columns`` key and no ``rows`` key."""
    encoded = json.dumps(dict(data), ensure_ascii=False, default=str).encode("utf-8")
    if len(encoded) > MAX_RECORD_BYTES:
        raise RenderTooLarge(_RECORD_TOO_LARGE)
    seen = names or {}
    pairs: list[dict[str, str]] = []
    for f in fields:
        if f.type == "file" or f.lines is not None or f.key not in data or f.key in hidden:
            continue
        value = data[f.key]
        if is_blank(value):
            continue
        pairs.append({
            "label": _cut(f.label or f.key, pdf_render.MAX_RECORD_LABEL_CHARS),
            "value": _cut(value_text(f, value, seen), pdf_render.MAX_RECORD_CELL_CHARS)})
    if len(pairs) > pdf_render.MAX_RECORD_FIELDS:
        raise RenderTooLarge(_TOO_MANY_PAIRS)
    layout: dict[str, Any] = {
        "title": _title(object_label, object_name, fields, record_id, data, hidden),
        "fields": pairs}
    if table is not None:
        layout["columns"] = list(table[0])
        layout["rows"] = [list(row) for row in table[1]]
    return layout


def render_source(layout: Mapping[str, Any], logo: bytes | None) -> str:
    """The JSON source of ``render_pdf("document", ...)`` (D13a), with the
    logo as base64. Raises :class:`RenderTooLarge` past
    :data:`MAX_RENDER_SOURCE_BYTES`, before any child process starts."""
    source = pdf_render.record_source({**layout, "logo": logo})
    if len(source.encode("utf-8")) > MAX_RENDER_SOURCE_BYTES:
        raise RenderTooLarge(_SOURCE_TOO_LARGE)
    return source


def file_name(title: str) -> str:
    """The name of the file: ``pdf_filename(f"{title}.pdf")``. The function
    cuts after the last dot, so the added ``.pdf`` keeps each dot of the title."""
    return pdf_render.pdf_filename(f"{title}.pdf")


def _logo_bytes(branding: Any) -> tuple[bytes | None, str]:
    """The bytes of the stored logo, and a reason code when there are none."""
    logo = branding.get("logo") if isinstance(branding, Mapping) else None
    uri = logo.get("dataUri") if isinstance(logo, Mapping) else None
    if not isinstance(uri, str) or not uri:
        return None, "no_logo"
    head, comma, body = uri.partition(",")
    if not comma or not head.startswith("data:") or ";base64" not in head:
        return None, "not_a_data_uri"
    try:
        return base64.b64decode(body, validate=True), ""
    except (binascii.Error, ValueError):
        return None, "not_base64"


async def org_logo() -> bytes | None:
    """The logo of the bound org for the PDF (point 8), or None.

    ``load_org_setting`` is synchronous psycopg, so it runs in a thread. It
    gives its default on a failed read and on no row, so the door cannot tell
    the two apart: each gives a PDF with no logo (owner decision). A GIF or a
    WebP logo raises :class:`LogoType`. A PNG or a JPEG logo passes as bytes,
    and the renderer checks it again (point 10)."""
    branding = await asyncio.to_thread(load_org_setting, "branding")
    data, reason = _logo_bytes(branding)
    if data is None:
        if reason != "no_logo":
            _log.warning("studio.render.logo_unread", reason=reason)
        return None
    mime = sniff_image_mime(data)
    if mime in _REFUSED_LOGOS:
        raise LogoType()
    if mime not in _TAKEN_LOGOS:
        _log.warning("studio.render.logo_unread", reason="not_an_image")
        return None
    return data
