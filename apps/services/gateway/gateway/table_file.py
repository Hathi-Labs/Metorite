"""The gateway's ONE reader of a table file: a CSV or an Excel workbook.

Spec: ``project-docs/specs/crm_complete.md`` §12 6a, and "Import and mapping" of
``building_blocks.md`` §2 (one mapping engine). The CRM import and the Studio
import both use it: :func:`delimiter` and :func:`match_headers` are the shared
parts. It opens no connection, calls no model and writes nothing.

``read_table(raw)`` gives a :class:`Table`. The kind comes from the bytes, never
from the name of the file. A cell is text, a number or a boolean. A date of an
Excel file is ISO text, so it never reads two ways.

**A file is outside data.** Each cap below is a refusal, as :class:`TableFileError`
with words for a person. The words never hold a cell.

* A workbook is a zip. The sizes that its directory names are added before a byte
  unpacks (:data:`MAX_UNPACKED`), and ``zipfile`` never gives more than the named
  size. So a zip bomb stops first.
* An XML part that declares a document type is refused, so no entity expands.
* A formula is never run. Excel stores the last result beside it, and that is the
  value. A formula with no stored result reads as :data:`NO_RESULT`.

Fence: ``tests/unit/test_table_file.py``.
"""

from __future__ import annotations

import codecs
import csv
import io
import re
import zipfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

MAX_BYTES = 20 * 1024 * 1024
MAX_UNPACKED = 60 * 1024 * 1024
MAX_PARTS = 1_000
MAX_ROWS = 10_000
MAX_COLUMNS = 200
MAX_CELL = 32_000
MAX_HEADER = 200
#: Excel rows that the reader walks, the empty ones too.
MAX_WALK = 100_000
#: A formula that the workbook holds no result of.
NO_RESULT = "#NO RESULT"
#: What Excel stores for a formula that failed.
ERRORS: frozenset[str] = frozenset({
    "#N/A", "#REF!", "#VALUE!", "#DIV/0!", "#NAME?", "#NULL!", "#NUM!", NO_RESULT,
})

Cell = str | int | float | bool


class TableFileError(ValueError):
    """A file that the reader refuses as a whole, in words for a person."""


@dataclass(frozen=True)
class Table:
    headers: tuple[str, ...]
    #: A row may hold more cells than :attr:`headers`: an unquoted comma does that.
    rows: tuple[tuple[Cell, ...], ...]
    #: The row of the file that each of :attr:`rows` is, as a spreadsheet counts
    #: it: the heading is usually 1, and an empty row counts too.
    numbers: tuple[int, ...] = ()
    #: How the text was read: ``utf-8``, ``utf-16`` or ``cp1252``. Excel: None.
    encoding: str | None = None
    #: The sheet that was read, and each sheet of the workbook. CSV: None and ().
    sheet: str | None = None
    sheets: tuple[str, ...] = ()


def read_table(raw: bytes, *, sheet: str | None = None) -> Table:
    """The table of a CSV or an Excel file."""
    if len(raw) > MAX_BYTES:
        raise TableFileError("This file is larger than 20 MB. Split it, and import each part.")
    if raw[:4] == b"PK\x03\x04":
        return _read_xlsx(raw, sheet)
    if raw[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        raise TableFileError(
            "This is an old Excel file, or one with a password. Open it in Excel, save it as "
            ".xlsx with no password, and pick it again.")
    return _read_csv(raw)


# ── CSV ─────────────────────────────────────────────────────────────────────


def decode(raw: bytes) -> tuple[str, str]:
    """The text of *raw* and how it was read: a mark at the start, then UTF-8,
    then the Windows code page that Excel saves."""
    if raw.startswith(codecs.BOM_UTF8):
        raw = raw[3:]
    elif raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        try:
            return raw.decode("utf-16"), "utf-16"
        except UnicodeDecodeError:
            raise TableFileError("This file is damaged. Save it again, and pick it again.") from None
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace"), "cp1252"


def delimiter(text: str) -> str:
    """The separator that gives the first record the most columns, read with
    the quotes. A quoted header that holds a ``;`` does not count."""
    best, width = ",", 0
    for d in (",", ";", "\t"):
        try:
            first = next(
                csv.reader(io.StringIO(text.lstrip("\r\n"), newline=""), delimiter=d, strict=True),
                [],
            )
        except csv.Error:
            continue
        if len(first) > width:
            best, width = d, len(first)
    return best


def _read_csv(raw: bytes) -> Table:
    text, encoding = decode(raw)
    if "\x00" in text:
        raise TableFileError("This is not a CSV or an Excel file.")
    if not text.strip():
        raise TableFileError("This file is empty.")
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter(text), strict=True)
    try:
        return _table(reader, encoding=encoding)
    except csv.Error:
        raise TableFileError(
            f"The quotes near line {reader.line_num:,} of this file do not match. "
            "Fix that line, and pick the file again.") from None


# ── Excel ───────────────────────────────────────────────────────────────────


def _check_zip(raw: bytes) -> None:
    damaged = TableFileError("This file is not an Excel workbook, or it is damaged.")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as book:
            parts = book.infolist()
            if len(parts) > MAX_PARTS or sum(p.file_size for p in parts) > MAX_UNPACKED:
                raise TableFileError(
                    "This workbook is too large when it is opened. Save the sheet as CSV, "
                    "and pick that file.")
            if "xl/workbook.xml" not in {p.filename for p in parts}:
                raise damaged
            for part in parts:
                if part.filename.endswith((".xml", ".rels")):
                    with book.open(part) as f:
                        if _has_doctype(f):
                            raise damaged
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, OSError, EOFError):
        raise damaged from None


def _has_doctype(part: Any) -> bool:
    """Whether an XML part holds a DOCTYPE, at any place, or is not UTF-8. A
    comment of any length can stand before a DOCTYPE, and UTF-16 hides its letters."""
    tail = b""
    while chunk := part.read(64 * 1024):
        data = tail + chunk
        if b"<!DOCTYPE" in data or b"\x00" in chunk:
            return True
        tail = data[-16:]
    return False


def _read_xlsx(raw: bytes, wanted: str | None) -> Table:
    from openpyxl import load_workbook

    _check_zip(raw)
    try:
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True, keep_links=False)
        sheets = [s for s in book.worksheets if s.sheet_state == "visible"] or book.worksheets
        names = tuple(s.title for s in sheets)
        if not sheets:
            raise TableFileError("This workbook has no sheet with rows.")
        found = next((s for s in sheets if s.title == wanted), sheets[0])
        values = _walk(found)
        if _has_formula(raw):
            formulas = load_workbook(io.BytesIO(raw), read_only=True, keep_links=False)
            values = _no_results(values, _walk(formulas[found.title]))
        return _table(values, sheet=found.title, sheets=names)
    except TableFileError:
        raise
    except Exception:  # openpyxl raises many kinds on a bad workbook
        raise TableFileError("This file is not an Excel workbook, or it is damaged.") from None


def _has_formula(raw: bytes) -> bool:
    with zipfile.ZipFile(io.BytesIO(raw)) as book:
        for part in book.infolist():
            if part.filename.startswith("xl/worksheets/") and part.filename.endswith(".xml"):
                data = book.read(part)
                if b"<f>" in data or b"<f " in data:
                    return True
    return False


def _no_results(values: Iterable[Sequence[Any]],
                formulas: Iterable[Sequence[Any]]) -> Iterable[list[Any]]:
    for row, source in zip(values, formulas, strict=False):
        yield [NO_RESULT if v is None and isinstance(f, str) and f.startswith("=") else v
               for v, f in zip(row, source, strict=False)]


def _walk(sheet: Any) -> Iterable[Sequence[Any]]:
    # The size that a sheet names can be wrong, so the reader does not trust it.
    sheet.reset_dimensions()
    for count, row in enumerate(sheet.iter_rows(values_only=True, max_col=MAX_COLUMNS + 1)):
        if count >= MAX_WALK:
            raise TableFileError("This sheet has rows very far down. Delete the empty rows, "
                                 "and pick it again.")
        yield row


# ── The table ───────────────────────────────────────────────────────────────


def _cell(value: Any) -> Cell:
    """One value as text, a number or a boolean. An empty cell is ``""``."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return value
    if isinstance(value, datetime):
        whole = value.hour == value.minute == value.second == 0
        return value.date().isoformat() if whole else value.isoformat(timespec="seconds")
    if isinstance(value, date | time):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, int | float):
        if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
            return int(value)
        return value if value == value and abs(value) != float("inf") else "#NUM!"
    text = str(value).replace("\x00", "").strip()
    if len(text) > MAX_CELL:
        raise TableFileError("One cell of this file holds more than 32,000 characters.")
    return text


def letter(index: int) -> str:
    """The Excel name of a column: 0 is A, 26 is AA."""
    out = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        out = chr(65 + rest) + out
    return out


def _headers(row: Sequence[Cell], width: int) -> tuple[str, ...]:
    """The names of the columns, each one different. A column with values and no
    heading takes its letter."""
    out: list[str] = []
    seen: dict[str, int] = {}
    for i in range(width):
        name = " ".join(str(row[i]).split())[:MAX_HEADER] if i < len(row) else ""
        name = name or f"Column {letter(i)}"
        n = seen[name.casefold()] = seen.get(name.casefold(), 0) + 1
        out.append(name if n == 1 else f"{name} ({n})")
    return tuple(out)


def _trim(cells: list[Cell]) -> tuple[Cell, ...]:
    while cells and cells[-1] == "":
        cells.pop()
    return tuple(cells)


def _table(grid: Iterable[Sequence[Any]], **about: Any) -> Table:
    head: tuple[Cell, ...] | None = None
    rows: list[tuple[Cell, ...]] = []
    numbers: list[int] = []
    for number, raw in enumerate(grid, start=1):
        cells = _trim([_cell(v) for v in raw])
        if not cells:
            continue
        if head is None:
            head = cells
            if len(head) > MAX_COLUMNS:
                raise TableFileError(f"This file has more than {MAX_COLUMNS} columns. Delete the "
                                     "ones that you do not need, and pick it again.")
            continue
        rows.append(cells)
        numbers.append(number)
        if len(rows) > MAX_ROWS:
            raise TableFileError(f"This file has more than {MAX_ROWS:,} rows. Split it, and "
                                 "import each part.")
    if head is None:
        raise TableFileError("This file is empty.")
    if not rows:
        raise TableFileError("This file has a heading row and no other row.")
    width = max(len(r) for r in rows)
    wide = sum(len(r) > len(head) for r in rows)
    # Most rows have more cells than headings: a column with no heading. A few
    # rows do: an unquoted comma, and the caller refuses those rows.
    if wide * 2 <= len(rows):
        width = len(head)
    if width > MAX_COLUMNS:
        raise TableFileError(f"This file has more than {MAX_COLUMNS} columns. Delete the "
                             "ones that you do not need, and pick it again.")
    return Table(headers=_headers(head, max(width, len(head))), rows=tuple(rows),
                 numbers=tuple(numbers), **about)


# ── The match of a heading to a field ───────────────────────────────────────


def norm(text: str) -> str:
    """A heading or a name with its case, spaces and marks folded away."""
    return re.sub(r"[\W_]+", "", text.casefold())


def match_headers(headers: Sequence[str],
                  names: Mapping[str, Sequence[str]]) -> dict[str, str]:
    """The first map: a heading that equals a name of a field goes to it. *names*
    maps each field key to its names. A field takes one heading at most, and the
    first field of *names* wins."""
    known: dict[str, list[str]] = {}
    for key, words in names.items():
        for word in (key, *words):
            if norm(word):
                known.setdefault(norm(word), []).append(key)
    out: dict[str, str] = {}
    taken: set[str] = set()
    for heading in headers:
        for key in known.get(norm(heading), ()):
            if key not in taken:
                out[heading] = key
                taken.add(key)
                break
    return out


__all__ = [
    "ERRORS",
    "MAX_BYTES",
    "MAX_COLUMNS",
    "MAX_ROWS",
    "NO_RESULT",
    "Cell",
    "Table",
    "TableFileError",
    "decode",
    "delimiter",
    "letter",
    "match_headers",
    "norm",
    "read_table",
]
