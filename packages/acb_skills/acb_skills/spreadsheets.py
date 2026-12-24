"""The Excel file of ``make_document`` (format ``spreadsheet``), in the shape asked.

Spec: ``project-docs/specs/chat_parity.md`` §DOC row DOC-6.

The model sends ONE spec: a **query** and a **shape**. It never sends the rows
of a record. For a CRM or a Projects query, this tool asks the gateway to build
the file as the member, through the access rules of that app
(``GET /crm/export/workbook.xlsx`` and ``GET /projects/export/workbook.xlsx``),
and gets back the file. For ``rows`` the model gives a small table that it
already holds, and the same writer builds it here.

CAPS-4 (task 5431): a ``stored`` source names the handle (``tr_…``) of a
tool result that the spill store holds (``tool_result_spill``). The rows of an
API answer, an MCP answer or a ``compute_run`` output then reach the file with
no copy in the prompt. The read takes the spill's own owner key (org, member
and thread of the run binding, R5), so another member's handle is "not found".

DATA-2e (task 5412, ``datasets.md`` §7): a ``dataset`` source names the
handle (``dset_…``) of a dataset that ``data_fetch`` made. The rows go from the
dataset store to the file, and no row reaches the model. The caller of the
read is the run's own ``ChatCaller`` with the folded room check
(``orchestrator.data_tools.run_caller``), never a value of the spec. The read
is ``store.read_set``, then the size check, then ``store.read_rows`` page by
page, inside one slot of the writer. A dataset source is complete or refused,
and a ``partial`` set says so in the file. The format ``csv`` takes one
dataset sheet, through the one CSV writer, ``gateway.csv_export``.

The file becomes a card in the chat through the safe writer of
``documents.save_outputs``. There is one XLSX writer, ``gateway.xlsx_export``.

Fences: ``tests/unit/test_make_spreadsheet.py`` and
``tests/unit/test_make_spreadsheet_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx

#: The most rows that a ``rows`` source holds. A larger set comes from a query
#: or a ``stored`` source. CAPS-4 raised it from 500 (task 5431). The bound
#: stays: the model types these rows, so each one costs prompt tokens.
MAX_INLINE_ROWS = 5_000
#: The most keys of one inline row.
MAX_INLINE_KEYS = 40
#: The most different keys of the rows of a ``stored`` source. The writer
#: shows at most ``xlsx_export.MAX_COLUMNS`` of them, so a wider table names
#: its columns.
MAX_STORED_KEYS = 500
#: How deep the search for the list of rows goes in a stored JSON object.
MAX_STORED_DEPTH = 4
#: The longest wait for the gateway to read the rows and build the file.
TIMEOUT_SECONDS = 240.0
FILENAME_MAX = 80
#: The characters of a refusal of the gateway that the model reads.
_DETAIL_MAX = 2000

_ROUTES = {
    "crm": "/crm/export/workbook.xlsx",
    "tasks": "/projects/export/workbook.xlsx",
}
_APPS = {"crm": "CRM", "tasks": "Projects"}

#: The read tools that open a source to a run (Opus review of DOC-6). The
#: holder of ``make_document`` may ask for a spreadsheet, but access stays an
#: intersection: a run reads the CRM or the tasks in bulk only when it already
#: holds a read tool of that app, after its scope, the admin's skill toggles
#: and every other narrowing. ``_tool_injection`` adds the held names of this
#: set to ``run_tools``, and :func:`_source_open` reads them. It fails closed.
#: Fence: ``tests/unit/test_make_spreadsheet.py``.
SOURCE_READS: dict[str, frozenset[str]] = {
    "crm": frozenset({
        "crm_list_records", "crm_get_record", "crm_list_modules",
        "crm_list_module_records", "crm_get_module_record", "crm_aggregate",
        "crm_report", "search_crm", "get_record", "get_pipeline",
    }),
    "tasks": frozenset({
        "list_tasks", "find_tasks", "export_tasks", "my_work", "task_detail",
        "render_tasks",
    }),
}


def _source_open(kind: str) -> bool:
    """True when this run holds a read tool of the app of *kind*."""
    from acb_skills.write_artifact import run_holds_tool

    return any(run_holds_tool(name) for name in SOURCE_READS[kind])


#: The suffixes of a file that this module writes. :func:`filename_of` drops one.
_FILE_SUFFIXES = (".xlsx", ".csv")


def filename_of(title: str, given: str = "", suffix: str = ".xlsx") -> str:
    """A safe file name with *suffix* from *given*, else from *title*."""
    from acb_skills.documents import _FILENAME_UNSAFE

    stem = (given or title or "Export").strip()
    # "x.xlsx" asked as CSV gives "x.csv", never "x.xlsx.csv".
    for known in (suffix, *_FILE_SUFFIXES):
        if stem.lower().endswith(known):
            stem = stem[:-len(known)]
            break
    stem = _FILENAME_UNSAFE.sub(" ", stem)
    stem = " ".join(stem.split())[:FILENAME_MAX].strip(" .") or "Export"
    return f"{stem}{suffix}"


#: The source types that this module builds itself, with no gateway route.
LOCAL_KINDS = frozenset({"rows", "stored", "dataset"})
#: The source of a dataset (DATA-2e). A file with one takes no other kind.
DATASET = "dataset"
#: The writer type of each column type of a dataset (``datasets.md`` §6.1 and
#: §7). A type that is not here writes as text. ``money`` is a plain number of
#: the source, so its cells get no currency code unless the rows name one.
DATASET_TYPES: dict[str, str] = {
    "money": "currency", "number": "number", "date": "date", "datetime": "datetime",
    "text": "text", "select": "text", "email": "text",
}
#: The refusal of a dataset over the bounds of one Excel file (§11.2).
DATASET_TOO_BIG = (
    "the datasets of this file hold {rows:,} rows of {columns} columns in all, and an "
    "Excel file from a dataset holds at most {cap:,} rows and {cells:,} cells. "
    'Make it with "format": "csv", which holds every row of one dataset.')
#: The refusal of dataset sheets over the bytes of one Excel file (§11.2).
DATASET_BYTES_TOO_BIG = (
    "the datasets of this file hold {size:,} bytes in all, and an Excel file from "
    "datasets reads at most {cap:,} bytes. Make each dataset its own file with "
    '"format": "csv", which holds every row of one dataset.')
#: The line that a file of a cut set shows after its rows (§7).
PARTIAL_FILE_NOTE = (
    "Partial: the fetch of this dataset stopped at its bound \"{bound}\", so the "
    "dataset holds only the rows read before it.")
#: The text of a read that failed for a reason that is not the caller's.
DATASET_FAILED = "the dataset could not be read. Say so, and do not guess its data."
#: The refusal of a CSV spec with a sort, a group or a total (§7).
CSV_SHAPE = (
    'a "csv" file takes "columns" and "where" only, and it keeps the order of the '
    'dataset. For "sort", "group_by" or "totals", use "format": "spreadsheet".')
#: The refusal of a CSV of a set that names no columns.
CSV_NO_COLUMNS = ('this dataset names no columns, so it cannot be a CSV file. Use '
                  '"format": "spreadsheet".')
_REF = re.compile(r"^tr_[0-9a-f]{8}$")

#: One text for a handle that is gone, malformed or of another owner (R5):
#: it gives no hint that the handle exists for someone else.
STORED_NOT_FOUND = (
    "the stored result was not found. It is gone, or it never existed in this "
    "chat. Call the tool again, then pass its new ref.")
STORED_PARTIAL = (
    "the stored result is too big for one file. It holds {total:,} characters, and "
    "a stored result keeps at most {stored:,} characters, so it is not whole JSON. "
    "Ask the tool for a smaller page, or add a filter.")
STORED_SHAPE = (
    "a \"stored\" source needs a tool result in JSON: a list of objects, one for "
    "each row, or an object that holds such a list (for example "
    '{{"data": {{"invoices": [...]}}}}). {why}')


def _error(message: str) -> dict[str, Any]:
    return {"ok": False, "error": message}


def _source_types(spec: Any) -> list[str]:
    sheets = spec.get("sheets") if isinstance(spec, dict) else None
    if not isinstance(sheets, list) or not sheets:
        raise ValueError('the spec needs "sheets": a list of at least one')
    kinds = []
    for i, sheet in enumerate(sheets):
        source = sheet.get("source") if isinstance(sheet, dict) else None
        kind = str((source or {}).get("type") or "").strip().lower() \
            if isinstance(source, dict) else ""
        if kind not in ("crm", "tasks", *sorted(LOCAL_KINDS)):
            raise ValueError(
                f'sheets[{i}].source needs "type": "crm", "tasks", "dataset", "rows" '
                'or "stored"')
        kinds.append(kind)
    return kinds


#: Task 6390: the key of a nested filter object that Gemini sends in a query
#: source, and the source types that read it (:func:`_lift_filters`).
NESTED_FILTERS = "filters"
_QUERY_KINDS = frozenset(_ROUTES)


def nested_filters_on(org: object) -> bool:
    """True when ``SPREADSHEET_NESTED_FILTERS_ORGS`` holds *org*, or ``*``.

    THE one reader of the flag (task 6390). It reads the setting on each call,
    so a SIGHUP reload applies a change. It fails closed: an empty org, an
    empty list, an org that the list does not name and a fault in the settings
    read each give False. The caller passes the bound tenant of the run, never
    a value of the spec (R5). Fence:
    ``tests/unit/test_spreadsheet_nested_filters.py``."""
    org_id = str(org or "").strip().lower()
    if not org_id:
        return False
    try:
        from acb_common import get_settings

        raw = getattr(get_settings(), "spreadsheet_nested_filters_orgs", "")
    except Exception:  # never change a spec after a fault
        return False
    orgs = {p.strip().lower() for p in str(raw or "").split(",") if p.strip()}
    return "*" in orgs or org_id in orgs


def _lift_filters(source: dict[str, Any]) -> dict[str, Any]:
    """*source* with the keys of its ``"filters"`` object put in the source.

    Only a ``crm`` or ``tasks`` source whose ``"filters"`` is an object
    changes. A key that the source already names wins, so the lift never
    widens or narrows what the caller wrote at the top. Any other source
    stays as it is, and the export then refuses a wrong key by name."""
    nested = source.get(NESTED_FILTERS)
    if source.get("type") not in _QUERY_KINDS or not isinstance(nested, dict):
        return source
    lifted = {k: v for k, v in source.items() if k != NESTED_FILTERS}
    for key, value in nested.items():
        # A blank top-level value is no filter (``xlsx_export.source_args``
        # drops it), so the nested value fills it. Else the file would hold
        # every record and not the ones asked for.
        if lifted.get(str(key)) in (None, ""):
            lifted[str(key)] = value
    return lifted


def _run_org() -> str | None:
    """The tenant of this run, from the run boundary, never from the spec."""
    from acb_skills.crm_tools import _run_org as run_org

    return run_org()


def _normalised(spec: dict[str, Any]) -> dict[str, Any]:
    """The sheets of *spec*, with the common names of a CRM entity resolved.

    Task 6390: with ``SPREADSHEET_NESTED_FILTERS_ORGS`` on for the run's org,
    a ``"filters"`` object of a query source joins the source first
    (:func:`_lift_filters`). Off, nothing else changes."""
    from acb_skills.crm_tools import _ENTITY_ALIASES, ENTITY_LABELS

    lift = None
    sheets = []
    for sheet in spec["sheets"]:
        source = dict(sheet["source"])
        source["type"] = str(source["type"]).strip().lower()
        if NESTED_FILTERS in source:
            if lift is None:
                lift = nested_filters_on(_run_org())
            if lift:
                source = _lift_filters(source)
        if source["type"] == "crm":
            name = str(source.get("module") or "").strip()
            low = name.lower()
            source["module"] = low if low in ENTITY_LABELS else _ENTITY_ALIASES.get(low, name)
        sheets.append({**sheet, "source": source})
    return {"sheets": sheets}


def _filters(spec: dict[str, Any]) -> list[str]:
    """One line for each sheet: what the file was filtered by."""
    out = []
    for sheet in spec["sheets"]:
        source = sheet["source"]
        parts = [f"{k}={v}" for k, v in source.items()
                 if k not in ("type", "rows", "module") and v not in (None, "")]
        parts += [" ".join(f"{k}={v}" for k, v in c.items())
                  for c in sheet.get("where") or [] if isinstance(c, dict)]
        what = source.get("module") or source["type"]
        name = sheet.get("name") or what
        out.append(f"{name}: {what}, {'; '.join(parts) if parts else 'no filter'}")
    return out


def _inline(plan: Any) -> Any:
    """The table of a ``rows`` source."""
    from gateway import xlsx_export as xe

    unknown = sorted(set(plan.source) - {"type", "rows"})
    if unknown:
        raise xe.SpreadsheetError(f'a "rows" source takes "rows" only, not {", ".join(unknown)}')
    rows = plan.source.get("rows")
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise xe.SpreadsheetError('"rows" is a list of objects, one for each row')
    if len(rows) > MAX_INLINE_ROWS:
        raise xe.SpreadsheetError(
            f'"rows" holds at most {MAX_INLINE_ROWS} rows. Use a "crm" or "tasks" source, '
            'or a "stored" source with the ref of a tool result, so the server reads them')
    keys: dict[str, None] = {}
    for row in rows:
        keys.update(dict.fromkeys(map(str, row)))
    if len(keys) > MAX_INLINE_KEYS:
        raise xe.SpreadsheetError(f'"rows" holds at most {MAX_INLINE_KEYS} different keys')
    clean = [{str(k): v if v is None or isinstance(v, (str, int, float, bool)) else json.dumps(v)
              for k, v in row.items()} for row in rows]
    return xe.Table(fields=[xe.Field(k, k) for k in keys], rows=clean)


@dataclass
class _Budget:
    """What is left of the bounds of one file, and each cut that was made."""

    rows: int
    cells: int
    cuts: list[dict[str, Any]] = field(default_factory=list)


def _unframed(text: str) -> str:
    """The body of ONE untrusted frame around the whole of *text*, or *text*."""
    from acb_skills.untrusted import MARKER_LINE_RE

    lines = text.strip().splitlines()
    opens = [i for i, line in enumerate(lines) if (m := MARKER_LINE_RE.match(line.strip()))
             and not m.group(1)]
    if len(opens) != 1:
        return text
    start = MARKER_LINE_RE.match(lines[opens[0]].strip())
    for j in range(len(lines) - 1, opens[0], -1):
        end = MARKER_LINE_RE.match(lines[j].strip())
        if end and end.group(1) and end.group(2, 3) == start.group(2, 3):
            return "\n".join(lines[opens[0] + 1:j])
    return text


def _row_lists(value: Any, path: str, depth: int, out: list[tuple[str, list[Any]]]) -> None:
    """Each list of objects in *value*, by its dotted path. A list of rows is
    not searched further, so a list inside a row is never a candidate."""
    if isinstance(value, list):
        if all(isinstance(v, dict) for v in value):
            out.append((path, value))
        return
    if isinstance(value, dict) and depth < MAX_STORED_DEPTH:
        for key, inner in value.items():
            _row_lists(inner, f"{path}.{key}" if path else str(key), depth + 1, out)


def stored_rows(text: str, path: str = "") -> list[dict[str, Any]]:
    """The rows of a stored tool result: a JSON list of objects, or the list
    of objects in a JSON object. *path* ("data.invoices") picks one list
    when the object holds more than one. The message of an error names the
    shape that a source needs."""
    from gateway import xlsx_export as xe

    try:
        data = json.loads(_unframed(text))
    except (ValueError, RecursionError):  # RecursionError: JSON nested too deep
        raise xe.SpreadsheetError(STORED_SHAPE.format(why="This result is not JSON.")) from None
    if path:
        for part in path.split("."):
            if not isinstance(data, dict) or part not in data:
                raise xe.SpreadsheetError(STORED_SHAPE.format(
                    why=f'The result has no "{path}".'))
            data = data[part]
        if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
            raise xe.SpreadsheetError(STORED_SHAPE.format(
                why=f'"{path}" is not a list of objects.'))
        return data
    found: list[tuple[str, list[Any]]] = []
    _row_lists(data, "", 0, found)
    full = [(p, rows) for p, rows in found if rows] or found
    if not full:
        raise xe.SpreadsheetError(STORED_SHAPE.format(why="This result holds no such list."))
    if len(full) > 1:
        named = ", ".join(f'"{p}" ({len(r)} rows)' for p, r in full[:10])
        raise xe.SpreadsheetError(
            f'the stored result holds more than one list of rows: {named}. Add "path" '
            "to the source to pick one.")
    return full[0][1]


def _stored(plan: Any, texts: dict[str, str], budget: _Budget) -> Any:
    """The table of a ``stored`` source, cut to what is left of the bounds."""
    from gateway import xlsx_export as xe

    unknown = sorted(set(plan.source) - {"type", "ref", "path"})
    if unknown:
        raise xe.SpreadsheetError(
            f'a "stored" source takes "ref" and "path" only, not {", ".join(unknown)}')
    path = plan.source.get("path") or ""
    if not isinstance(path, str):
        raise xe.SpreadsheetError('"path" is text, such as "data.invoices"')
    rows = stored_rows(texts[str(plan.source.get("ref") or "").strip()], path.strip())
    keys: dict[str, None] = {}
    for row in rows:
        keys.update(dict.fromkeys(map(str, row)))
        if len(keys) > MAX_STORED_KEYS:
            raise xe.SpreadsheetError(
                f"the rows hold more than {MAX_STORED_KEYS} different keys. Name the "
                '"columns" that the file needs.')
    if len(keys) > xe.MAX_COLUMNS and not plan.columns:
        raise xe.SpreadsheetError(
            f"the rows hold {len(keys)} different keys, and a sheet shows at most "
            f'{xe.MAX_COLUMNS}. Name the "columns" that the file needs.')
    width = max(1, len(keys))
    keep = max(0, min(budget.rows, budget.cells // width))
    if keep < len(rows):
        budget.cuts.append({"sheet": plan.name, "rows": keep, "of": len(rows)})
        rows = rows[:keep]
    budget.rows -= len(rows)
    budget.cells -= len(rows) * width
    clean = [{str(k): v if v is None or isinstance(v, (str, int, float, bool)) else json.dumps(v)
              for k, v in row.items()} for row in rows]
    return xe.Table(fields=[xe.Field(k, k) for k in keys], rows=clean)


def _prepare_local(
    spec: dict[str, Any], texts: dict[str, str],
) -> tuple[list[Any], list[Any], list[dict[str, Any]]]:
    """The plans, the tables and the cuts of the ``rows`` and ``stored``
    sources. No slot: a stored entry is at most ``MAX_STORED_CHARS``."""
    from gateway import xlsx_export as xe

    plans = xe.parse_spec(spec)
    budget = _Budget(xe.MAX_STORED_ROWS, xe.MAX_EXPORT_CELLS)
    # The inline rows are held back from the budget FIRST, so a cut of a
    # stored sheet leaves room for them, and the file is built with the note.
    inline = {i: _inline(p) for i, p in enumerate(plans)
              if p.source.get("type") != "stored"}
    typed = sum(len(t.rows) for t in inline.values())
    if typed > xe.MAX_EXPORT_ROWS:
        # The rows the model types keep the file cap of main, over all sheets.
        raise xe.SpreadsheetError(
            f'the "rows" sources hold {typed} rows in all, and a file holds at most '
            f'{xe.MAX_EXPORT_ROWS} typed rows. Use a "stored" source with the ref '
            "of a tool result")
    for table in inline.values():
        budget.rows -= len(table.rows)
        budget.cells -= len(table.rows) * max(1, len(table.fields))
    tables = [inline[i] if i in inline else _stored(p, texts, budget)
              for i, p in enumerate(plans)]
    return plans, tables, budget.cuts


async def _build_local(
    spec: dict[str, Any], texts: dict[str, str],
) -> tuple[bytes, int, list[dict[str, Any]], list[dict[str, Any]]]:
    """The file of the ``rows`` and ``stored`` sources, built here. A large
    build holds a slot until its thread ends (``xlsx_export.run_in_slot``)."""
    from gateway import xlsx_export as xe

    plans, tables, cuts = await asyncio.to_thread(_prepare_local, spec, texts)
    built = await xe.run_in_slot(xe.is_large(tables), xe.build, plans, tables,
                                 max_rows=xe.MAX_STORED_ROWS)
    return built.data, built.rows, built.sheets, cuts


async def _stored_texts(spec: dict[str, Any]) -> dict[str, str]:
    """The text of each ``stored`` ref of *spec*, read with the spill's own
    owner key (R5). A ref of another org, member or thread, a gone ref and a
    malformed ref give ONE "not found". An untrusted entry marks the chat
    first, as ``compute_run`` does, because its keys come back as headers."""
    from acb_skills import tool_result_spill as spill
    from acb_skills.egress import mark_untrusted_answer

    texts: dict[str, str] = {}
    untrusted = False
    for sheet in spec["sheets"]:
        source = sheet["source"]
        if source["type"] != "stored":
            continue
        ref = str(source.get("ref") or "").strip()
        entry = spill.peek_entry(ref) if _REF.match(ref) else None
        if entry is None:
            raise ValueError(STORED_NOT_FOUND)
        if entry.total != len(entry.text):
            raise ValueError(STORED_PARTIAL.format(stored=spill.MAX_STORED_CHARS,
                                                   total=entry.total))
        texts[ref] = entry.text
        untrusted = untrusted or entry.untrusted
    if untrusted:
        await mark_untrusted_answer()
    return texts


# ── The dataset source (DATA-2e) ────────────────────────────────────────────


@dataclass
class _Dataset:
    """One dataset sheet: its handle, its metadata and its width."""

    handle: str
    found: Any
    width: int


def _dataset_caller() -> Any:
    """The run's ``ChatCaller`` with the folded check, or ValueError with the
    fixed text (``data_tools.run_caller``). No value of the spec reaches it."""
    try:
        from orchestrator.data_tools import run_caller
    except ImportError:  # pragma: no cover - the skill runs in the gateway
        from gateway.datasets.store import NOT_FOUND

        raise ValueError(NOT_FOUND) from None
    caller, refused = run_caller()
    if caller is None:
        raise ValueError(str(refused))
    return caller


async def _dataset_meta(caller: Any, plan: Any) -> _Dataset:
    """The metadata of the set of one sheet: ``store.read_set``, no row."""
    from gateway import xlsx_export as xe
    from gateway.datasets import store

    unknown = sorted(set(plan.source) - {"type", "dataset"})
    if unknown:
        raise xe.SpreadsheetError(
            f'a "dataset" source takes "dataset" only, not {", ".join(unknown)}')
    handle = plan.source.get("dataset")
    found = await store.read_set(caller, handle) if store.is_handle(handle) else None
    if found is None:
        raise ValueError(store.NOT_FOUND)
    names = [c.get("name") for c in found.columns if isinstance(c, dict)]
    # A set with no columns takes the columns of its rows, and a sheet shows
    # at most MAX_COLUMNS of them. So the size check counts that many, before
    # the read, and never a width of 1.
    return _Dataset(handle=str(handle), found=found, width=len(names) or xe.MAX_COLUMNS)


def _dataset_size(sets: list[_Dataset], cap: int, cells: int | None = None,
                  size: int | None = None) -> tuple[int, int]:
    """The rows and the cells of *sets*, or ValueError over *cap*, *cells* or
    *size* (the bytes of every sheet, a repeated set counted again). None
    checks nothing. The check runs before any row is read, so a refused file
    reads nothing."""
    rows = sum(s.found.row_count for s in sets)
    used = sum(s.found.row_count * s.width for s in sets)
    if rows > cap or (cells is not None and used > cells):
        raise ValueError(DATASET_TOO_BIG.format(
            rows=rows, columns=max(s.width for s in sets), cap=cap, cells=cells or used))
    held = sum(max(0, int(s.found.bytes or 0)) for s in sets)
    if size is not None and held > size:
        raise ValueError(DATASET_BYTES_TOO_BIG.format(size=held, cap=size))
    return rows, used


def _dataset_fields(found: Any) -> tuple[list[Any], dict[str, str]]:
    """The fields of the writer and their types, from the columns of a set."""
    from gateway import xlsx_export as xe

    fields: list[Any] = []
    types: dict[str, str] = {}
    for column in found.columns:
        name = column.get("name") if isinstance(column, dict) else None
        if not isinstance(name, str) or not name or name in types:
            continue
        label = column.get("label")
        fields.append(xe.Field(name, label if isinstance(label, str) and label else name))
        kind = column.get("type")
        types[name] = DATASET_TYPES.get(kind, "text") if isinstance(kind, str) else "text"
    return fields, types


def _dataset_rows(rows: list[dict[str, Any]], keep: set[str]) -> list[dict[str, Any]]:
    """The rows of a page, with the fields of the set only, as writer values."""
    return [{k: v if v is None or isinstance(v, (str, int, float, bool)) else json.dumps(v)
             for k, v in row.items() if k in keep} for row in rows]


def _note(found: Any) -> str:
    """The line of a cut set, or ``""`` (§7)."""
    if found.state != "partial":
        return ""
    bound = found.stopped_by if isinstance(found.stopped_by, str) else "a bound"
    return PARTIAL_FILE_NOTE.format(bound=bound)


async def _page(caller: Any, one: _Dataset, offset: int) -> list[dict[str, Any]]:
    """One page of ``store.read_rows``. Each page runs the read check of §5.3
    again, and a page that it refuses gives "not found"."""
    from gateway.datasets import bounds, store

    page = await store.read_rows(caller, one.handle, offset=offset,
                                 limit=bounds.MAX_ROWS_PER_READ)
    if page is None:
        raise ValueError(store.NOT_FOUND)
    return page


async def _dataset_table(caller: Any, one: _Dataset) -> Any:
    """Every row of one set, as a table of the writer, or ValueError. A set
    that gives fewer rows than its count is refused, so a file is never short."""
    from gateway import xlsx_export as xe

    found = one.found
    rows: list[dict[str, Any]] = []
    while len(rows) < found.row_count:
        page = await _page(caller, one, len(rows))
        if not page:
            break
        rows.extend(page)
    if len(rows) != found.row_count:
        raise ValueError(DATASET_FAILED)
    fields, types = _dataset_fields(found)
    if not fields:
        keys: dict[str, None] = {}
        for row in rows:
            keys.update(dict.fromkeys(map(str, row)))
        fields = [xe.Field(k, k) for k in keys]
    return xe.Table(fields=fields, rows=_dataset_rows(rows, {f.key for f in fields}),
                    types=types, note=_note(found),
                    currency_key=_dataset_currency(fields))


def _dataset_currency(fields: list[Any]) -> str:
    """The column of a set that names the currency of each row, or ``""``.

    A fetch keeps the projected fields of the op, and each Zoho Books op names
    ``currency_code`` as the currency of its total (``Total.currency``). So
    the first of ``xlsx_export.CURRENCY_KEYS`` that the set holds is it."""
    from gateway import xlsx_export as xe

    keys = {f.key for f in fields}
    return next((k for k in xe.CURRENCY_KEYS if k in keys), "")


def _partial(plans: list[Any], sets: list[_Dataset]) -> list[dict[str, Any]]:
    """One entry for each sheet of a cut set: its name and its bound."""
    return [{"sheet": p.name, "stopped_by": s.found.stopped_by}
            for p, s in zip(plans, sets, strict=True) if s.found.state == "partial"]


@contextlib.contextmanager
def _read_faults() -> Iterator[None]:
    """A fault of the store becomes :data:`DATASET_FAILED`. The log keeps the
    class only, because a database message can echo a value. A refusal of
    this module (a ValueError) passes as it is."""
    try:
        yield
    except (ValueError, TypeError, OverflowError):
        raise
    except Exception as exc:
        from acb_common import get_logger

        get_logger("acb_skills.spreadsheets").warning(
            "spreadsheet.dataset_failed", error=type(exc).__name__)
        raise ValueError(DATASET_FAILED) from None


async def _build_dataset(spec: dict[str, Any]) -> tuple[
        bytes, int, list[dict[str, Any]], list[dict[str, Any]]]:
    """The Excel file of dataset sheets: ``read_set``, the size check, then
    ``read_rows`` page by page. The slot is taken before the read, so the
    read and the build of one file are one build of the memory budget."""
    from gateway import xlsx_export as xe

    plans = xe.parse_spec(spec)
    caller = _dataset_caller()
    with _read_faults():
        sets = [await _dataset_meta(caller, p) for p in plans]
        rows, cells = _dataset_size(sets, xe.MAX_DATASET_ROWS, xe.MAX_DATASET_CELLS,
                                    xe.MAX_DATASET_BYTES)
        large = xe.large_size(rows, cells)
        async with xe.held_slot(large) as held:
            tables = [await _dataset_table(caller, one) for one in sets]
            built = await xe.run_in_slot(large, xe.build, plans, tables,
                                         max_rows=xe.MAX_DATASET_ROWS, held=held)
    return built.data, built.rows, built.sheets, _partial(plans, sets)


def _csv_page(plan: Any, table: Any, first: bool) -> tuple[bytes, int, list[str]]:
    """The CSV lines of one page, in the DOC-6 shape, through the one CSV
    writer. The first page writes the header, and each header goes through
    ``csv_cell`` too, because the names of a dataset come from outside."""
    from gateway import xlsx_export as xe
    from gateway.csv_export import csv_cell, csv_lines

    part = xe.shape(plan, table)
    header = [csv_cell(h) for h in part.headers] if first else None
    text = "".join(csv_lines(header, [values for values, _ in part.lines]))
    return text.encode("utf-8"), part.count, part.headers


async def _build_csv(spec: dict[str, Any]) -> tuple[
        bytes, int, list[dict[str, Any]], list[dict[str, Any]]]:
    """The CSV file of ONE dataset sheet, every matched row of the set, to the
    bound of a set (§11.2). It writes the set page by page, so one page of
    rows is in memory at a time, and it is never cut. So it takes ``columns``
    and ``where`` only: a sort, a group or a total needs every row at once."""
    import dataclasses

    from gateway import xlsx_export as xe
    from gateway.csv_export import csv_lines
    from gateway.datasets import bounds

    (plan,) = xe.parse_spec(spec)
    if plan.sort or plan.group_by or plan.totals:
        raise xe.SpreadsheetError(CSV_SHAPE)
    caller = _dataset_caller()
    with _read_faults():
        one = await _dataset_meta(caller, plan)
    # The bound of a set only. The file streams one page at a time, so no
    # cell or byte bound of a whole file holds here (§11.2).
    rows, cells = _dataset_size([one], bounds.MAX_ROWS_PER_SET)
    found = one.found
    fields, types = _dataset_fields(found)
    if not fields:
        raise xe.SpreadsheetError(CSV_NO_COLUMNS)
    if not plan.columns:
        if len(fields) > xe.MAX_COLUMNS:
            raise xe.SpreadsheetError(
                f"the dataset has {len(fields)} columns, and a file shows at most "
                f'{xe.MAX_COLUMNS}. Name the "columns" that the file needs.')
        # Every page writes the same columns, also a column that is blank on it.
        plan = dataclasses.replace(plan, columns=tuple(xe.Column(field=f.key) for f in fields))
    keep = {f.key for f in fields}
    chunks: list[bytes] = []
    count = read = 0
    headers: list[str] = []
    with _read_faults():
        async with xe.held_slot(xe.large_size(rows, cells)):
            while True:
                page = await _page(caller, one, read) if read < found.row_count else []
                table = xe.Table(fields=fields, rows=_dataset_rows(page, keep), types=types)
                data, matched, headers = await asyncio.to_thread(
                    _csv_page, plan, table, not chunks)
                chunks.append(data)
                count += matched
                read += len(page)
                if not page or read >= found.row_count:
                    break
    if read != found.row_count:
        raise ValueError(DATASET_FAILED)
    note = _note(found)
    if note:
        chunks.append("".join(csv_lines(None, [[note]])).encode("utf-8"))
    summary = {"sheet": plan.name, "rows": count, "columns": headers, "groups": 0}
    return b"".join(chunks), count, [summary], _partial([plan], [one])


def _row_cap(kinds: list[str]) -> int:
    """The row cap of the source of a file, read from its owner (CAPS-4)."""
    if DATASET in kinds:
        from gateway.xlsx_export import MAX_DATASET_ROWS

        return MAX_DATASET_ROWS
    if "stored" in kinds:
        from gateway.xlsx_export import MAX_STORED_ROWS

        return MAX_STORED_ROWS
    if kinds[0] == "rows":
        # The file total of typed rows (each sheet holds MAX_INLINE_ROWS).
        from gateway.xlsx_export import MAX_EXPORT_ROWS

        return MAX_EXPORT_ROWS
    if kinds[0] == "crm":
        from gateway.routes.crm.export import MAX_EXPORT_ROWS as crm_cap

        return crm_cap
    from gateway.routes.projects.export import MAX_EXPORT_ROWS as tasks_cap

    return tasks_cap


def _partial_note(partial: list[dict[str, Any]]) -> str:
    """The plain words of each cut set, for the model to say to the member."""
    return " ".join(
        f'Sheet "{p["sheet"]}" is partial: the fetch of its dataset stopped at the bound '
        f'"{p["stopped_by"]}", and the file says so.' for p in partial)


def _cut_note(cuts: list[dict[str, Any]]) -> str:
    """The plain words of each cut, for the model to say to the member."""
    return " ".join(
        f'Sheet "{c["sheet"]}" holds the first {c["rows"]:,} of {c["of"]:,} stored rows: '
        f"it was cut at the bound of one file." for c in cuts)


async def _fetch(kind: str, spec: dict[str, Any]) -> tuple[bytes, int, list[dict[str, Any]]]:
    """The file of a query, built by the gateway as the member."""
    from acb_common.tool_refusals import response_body, safe_detail

    from acb_skills.crm_tools import _current_user_email, _gateway_url, _headers

    query = json.dumps(spec, ensure_ascii=False, separators=(",", ":"))
    async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
        resp = await client.request(
            "GET", f"{_gateway_url()}{_ROUTES[kind]}", headers=_headers(),
            params={"spec": query},
        )
    status = int(resp.status_code)
    if status >= 400:
        safe, _ = safe_detail(status, response_body(resp),
                              member=_current_user_email(), limit=_DETAIL_MAX)
        if status == 403:
            raise ValueError(f"{_APPS[kind]} is not open to you. {safe}".strip())
        if status == 404 and safe in ("", "Not Found"):
            raise ValueError(f"{_APPS[kind]} is off for this organization.")
        raise ValueError(safe or f"the export failed ({status})")
    rows = int(resp.headers.get("X-Export-Rows") or 0)
    sheets = json.loads(resp.headers.get("X-Export-Summary") or "[]")
    return bytes(resp.content), rows, sheets


async def make_file(spec: dict[str, Any]) -> dict[str, Any]:
    """The ``spreadsheet`` format of ``documents.make_document`` (DOC-6).

    It is no tool of its own: the owner's pick of 2026-11-28 (option D on task
    4144) keeps the tool count of a request. The spec is the spec of
    ``make_document``, with ``"format": "spreadsheet"`` and ``"sheets"``.
    Returns ``{"ok": true, "path", "rows", "sheets", "filters"}`` or
    ``{"ok": false, "error"}``.
    """
    from acb_skills.whatsapp_ui import current_run

    if current_run() is not None:
        return _error("A spreadsheet cannot be sent on WhatsApp yet. Nothing was "
                      "exported. Ask for it in the web chat.")
    try:
        kinds = _source_types(spec)
        if len(set(kinds)) > 1 and (DATASET in kinds or not set(kinds) <= LOCAL_KINDS):
            return _error("one file takes crm sources, or tasks sources, or dataset "
                          "sources, or rows and stored sources. Make one file for each.")
        kind = kinds[0]
        checked = _normalised(spec)
        cuts: list[dict[str, Any]] = []
        partial: list[dict[str, Any]] = []
        if kind == DATASET:
            data, rows, sheets, partial = await _build_dataset(checked)
        elif kind in LOCAL_KINDS:
            texts = await _stored_texts(checked)
            data, rows, sheets, cuts = await _build_local(checked, texts)
        else:
            from acb_skills.memory_tools import run_member_address

            if not _source_open(kind):
                return _error(
                    f"This assistant cannot read {_APPS[kind]}, so it cannot export it. "
                    f"Ask the {_APPS[kind]} assistant, or an admin can turn on its "
                    f"{_APPS[kind]} skill.")
            if run_member_address() is None:
                # A shared room runs as the room (memory id ``room:<thread>``),
                # which is no member. The one test is run_member_address (task
                # 4017, fence test_run_member_address.py): a bare "@" test reads
                # ``room:team@x`` as a member.
                return _error(f"This chat has no one member to act as, so it cannot read "
                              f"{_APPS[kind]}. Ask in your own chat.")
            data, rows, sheets = await _fetch(kind, checked)
    except ImportError:  # pragma: no cover - the skill runs in the gateway
        return _error("this server cannot make a spreadsheet")
    except httpx.HTTPError as exc:
        return _error(f"the export did not finish ({type(exc).__name__}). Nothing was exported.")
    except (ValueError, TypeError, OverflowError) as exc:
        return _error(f"{exc} Nothing was exported.")

    from acb_skills import documents as docs

    title = spec.get("title") if isinstance(spec.get("title"), str) else ""
    given = spec.get("filename") if isinstance(spec.get("filename"), str) else ""
    name = filename_of(title or "", given or "")
    saved = await docs.save_outputs(name[: -len(".xlsx")], (".xlsx",),
                                    lambda _rels: {".xlsx": data}, announce=True)
    if "error" in saved:
        return _error(f"the spreadsheet was made but not saved: {saved['error']}")
    written = saved["files"][".xlsx"]
    out = {"ok": True, "path": written["path"],
           "download_url": written.get("download_url"),
           "rows": rows, "sheets": sheets, "filters": _filters(checked),
           "row_cap": _row_cap(kinds),
           "note": "A card in the chat shows the file. Name it, say how many rows each "
                   "sheet holds and which filters picked them, and paste no link."}
    if cuts:
        # CAPS-4: a bound that is hit is said plainly, never silent.
        out["cut"] = cuts
        out["note"] += " Say this to the member in plain words: " + _cut_note(cuts)
    return _with_partial(out, partial)


def _with_partial(out: dict[str, Any], partial: list[dict[str, Any]]) -> dict[str, Any]:
    """*out* with the cut sets of a dataset file, said plainly (§7)."""
    if partial:
        out["partial"] = partial
        out["note"] += " Say this to the member in plain words: " + _partial_note(partial)
    return out


async def make_csv(spec: dict[str, Any]) -> dict[str, Any]:
    """The ``csv`` format of ``documents.make_document`` (DATA-2e, §7).

    It takes ONE sheet whose source is a dataset, in the DOC-6 shape. The file
    holds every matched row of the set, to the bound of a set (§11.2), so it
    is never cut. Returns the answer of :func:`make_file`."""
    from acb_skills.whatsapp_ui import current_run

    if current_run() is not None:
        return _error("A CSV file cannot be sent on WhatsApp yet. Nothing was "
                      "exported. Ask for it in the web chat.")
    try:
        kinds = _source_types(spec)
        if kinds != [DATASET]:
            return _error('a "csv" file takes one sheet, and its source is a dataset: '
                          '{"type": "dataset", "dataset": "dset_..."}. Use "format": '
                          '"spreadsheet" for other sources.')
        checked = _normalised(spec)
        data, rows, sheets, partial = await _build_csv(checked)
    except ImportError:  # pragma: no cover - the skill runs in the gateway
        return _error("this server cannot make a CSV file")
    except (ValueError, TypeError, OverflowError) as exc:
        return _error(f"{exc} Nothing was exported.")

    from gateway.datasets.bounds import MAX_ROWS_PER_SET

    from acb_skills import documents as docs

    title = spec.get("title") if isinstance(spec.get("title"), str) else ""
    given = spec.get("filename") if isinstance(spec.get("filename"), str) else ""
    name = filename_of(title or "", given or "", ".csv")
    saved = await docs.save_outputs(name[: -len(".csv")], (".csv",),
                                    lambda _rels: {".csv": data}, announce=True)
    if "error" in saved:
        return _error(f"the CSV file was made but not saved: {saved['error']}")
    written = saved["files"][".csv"]
    out = {"ok": True, "path": written["path"],
           "download_url": written.get("download_url"),
           "rows": rows, "sheets": sheets, "filters": _filters(checked),
           "row_cap": MAX_ROWS_PER_SET,
           "note": "A card in the chat shows the file. Name it, say how many rows it "
                   "holds and which filters picked them, and paste no link."}
    return _with_partial(out, partial)


__all__ = ["DATASET", "DATASET_TYPES", "LOCAL_KINDS", "MAX_INLINE_ROWS", "MAX_STORED_KEYS",
           "SOURCE_READS", "filename_of", "make_csv", "make_file", "stored_rows"]
