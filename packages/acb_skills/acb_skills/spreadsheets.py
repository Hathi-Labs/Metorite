"""The Excel file of ``make_document`` (format ``spreadsheet``), in the shape asked.

Spec: ``project-docs/specs/chat_parity.md`` §DOC row DOC-6.

The model sends ONE spec: a **query** and a **shape**. It never sends the rows
of a record. For a CRM or a Projects query, this tool asks the gateway to build
the file as the member, through the access rules of that app
(``GET /crm/export/workbook.xlsx`` and ``GET /projects/export/workbook.xlsx``),
and gets back the file. For ``rows`` the model gives a small table that it
already holds, and the same writer builds it here.

The file becomes a card in the chat through the safe writer of
``documents.save_outputs``. There is one XLSX writer, ``gateway.xlsx_export``.

Fence: ``tests/unit/test_make_spreadsheet.py``.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

#: The most rows that a ``rows`` source holds. A larger set comes from a query.
MAX_INLINE_ROWS = 500
#: The most keys of one inline row.
MAX_INLINE_KEYS = 40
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
        if kind not in ("crm", "tasks", "rows"):
            raise ValueError(
                f'sheets[{i}].source needs "type": "crm", "tasks" or "rows"')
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
            "so the server reads them")
    keys: dict[str, None] = {}
    for row in rows:
        keys.update(dict.fromkeys(map(str, row)))
    if len(keys) > MAX_INLINE_KEYS:
        raise xe.SpreadsheetError(f'"rows" holds at most {MAX_INLINE_KEYS} different keys')
    clean = [{str(k): v if v is None or isinstance(v, (str, int, float, bool)) else json.dumps(v)
              for k, v in row.items()} for row in rows]
    return xe.Table(fields=[xe.Field(k, k) for k in keys], rows=clean)


def _build_inline(spec: dict[str, Any]) -> tuple[bytes, int, list[dict[str, Any]]]:
    from gateway import xlsx_export as xe

    plans = xe.parse_spec(spec)
    built = xe.build(plans, [_inline(p) for p in plans])
    return built.data, built.rows, built.sheets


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
        if len(set(kinds)) > 1:
            return _error("one file takes crm sources, or tasks sources, or rows. "
                          "Make one file for each.")
        kind = kinds[0]
        checked = _normalised(spec)
        if kind == "rows":
            data, rows, sheets = await asyncio.to_thread(_build_inline, checked)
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
    return {"ok": True, "path": written["path"],
            "download_url": written.get("download_url"),
            "rows": rows, "sheets": sheets, "filters": _filters(checked),
            "row_cap": 10_000,
            "note": "A card in the chat shows the file. Name it, say how many rows each "
                    "sheet holds and which filters picked them, and paste no link."}


__all__ = ["MAX_INLINE_ROWS", "SOURCE_READS", "filename_of", "make_file"]
