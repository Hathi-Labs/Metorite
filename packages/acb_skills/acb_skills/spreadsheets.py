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

The file becomes a card in the chat through the safe writer of
``documents.save_outputs``. There is one XLSX writer, ``gateway.xlsx_export``.

Fence: ``tests/unit/test_make_spreadsheet.py``.
"""

from __future__ import annotations

import asyncio
import json
import re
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


def filename_of(title: str, given: str = "") -> str:
    """A safe ``.xlsx`` file name from *given*, else from *title*."""
    from acb_skills.documents import _FILENAME_UNSAFE

    stem = (given or title or "Export").strip()
    if stem.lower().endswith(".xlsx"):
        stem = stem[:-5]
    stem = _FILENAME_UNSAFE.sub(" ", stem)
    stem = " ".join(stem.split())[:FILENAME_MAX].strip(" .") or "Export"
    return f"{stem}.xlsx"


#: The source types that this module builds itself, with no gateway route.
LOCAL_KINDS = frozenset({"rows", "stored"})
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
                f'sheets[{i}].source needs "type": "crm", "tasks", "rows" or "stored"')
        kinds.append(kind)
    return kinds


def _normalised(spec: dict[str, Any]) -> dict[str, Any]:
    """The sheets of *spec*, with the common names of a CRM entity resolved."""
    from acb_skills.crm_tools import _ENTITY_ALIASES, ENTITY_LABELS

    sheets = []
    for sheet in spec["sheets"]:
        source = dict(sheet["source"])
        source["type"] = str(source["type"]).strip().lower()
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


def _row_cap(kinds: list[str]) -> int:
    """The row cap of the source of a file, read from its owner (CAPS-4)."""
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
        if len(set(kinds)) > 1 and not set(kinds) <= LOCAL_KINDS:
            return _error("one file takes crm sources, or tasks sources, or rows and "
                          "stored sources. Make one file for each.")
        kind = kinds[0]
        checked = _normalised(spec)
        cuts: list[dict[str, Any]] = []
        if kind in LOCAL_KINDS:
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
    return out


__all__ = ["LOCAL_KINDS", "MAX_INLINE_ROWS", "MAX_STORED_KEYS", "SOURCE_READS", "filename_of",
           "make_file", "stored_rows"]
