"""A report table that binds a dataset query (WS-DATA DATA-2g, task 5414).

Spec: ``project-docs/specs/datasets.md`` §7a. Modules:
``acb_skills/documents.py`` (the bind step and ``prepare``),
``gateway/datasets/query.py`` (``list_cap``), ``gateway/pdf_render.py`` (the
paged text writer of a table part), ``acb_skills/reports.py`` and
``acb_skills/write_artifact.py`` (the fixed refusals).

The store is a fake here. ``test_document_dataset_tables_r8.py`` holds the
read check of §5.3 against a real Postgres. These cases hold the tool's side:

- a bound table of 200 rows gives a PDF that holds each row;
- no cell reaches the tool answer, a log line or a stored file;
- a hostile cell and header print as literal text, with no hidden character;
- 201 matched rows with no limit are refused, and the text offers a file;
- a limit of 200 over 201 rows gives the line "200 of 201 rows";
- a deck, ``make_report``, the WhatsApp path and the cards refuse a bound table;
- a visual with ``rows`` and ``dataset`` together is refused;
- the chat tool ``data_query`` still refuses a list limit of 21;
- a run with no Binding gets "not found", and each table spends one count.

Mutations, each red here (run on 2026-12-07):

1. ``build`` with the default ``list_cap=bounds.MAX_TABLE_ROWS`` ->
   ``test_the_chat_tool_still_refuses_a_list_limit_of_21`` red.
2. ``counts`` carries the rows of the table -> the marker test red.
2b. The log line carries the first row -> the marker test red.
3. ``run_caller`` builds a caller with no Binding -> the no-Binding test red.
4. No refusal of a list over the cap with no limit -> the 201-row test red.
5. No deck check in ``prepare``, no check in ``make_report``, no card check in
   ``write_artifact``, or no refusal of an unbound table in ``prepare`` -> the
   out-of-scope test red.
6. No ``_spend`` in ``run_query`` -> the limiter count test red.
7. The reads before the whole ``prepare``, or the check of the columns of a
   list after the read -> the no-count test red (review P2-1).
8. A search at any depth of the props of a card -> the legal card is refused,
   and the out-of-scope test is red (review P2-2).
9. The group keys in the refusal of an unknown column -> red (verifier P3-a).
10. "other" or a bare null as the label of the folded row or of an empty
    group -> the label test red.
"""

from __future__ import annotations

import importlib
import inspect
import json
from typing import Any

import pytest

pymupdf = pytest.importorskip("pymupdf")
pytest.importorskip("orchestrator")

import structlog  # noqa: E402
from acb_skills import documents  # noqa: E402

wa = importlib.import_module("acb_skills.write_artifact")

_ORG = "0d2a0000-0000-4000-8000-0000000000bb"
_ALICE = "alice@data2g.test"
_RUN = "run-data2g"
_MARK = "zqmark"

_COLUMNS = [
    {"name": "invoice", "type": "text", "label": "Invoice"},
    {"name": "customer", "type": "text"},
    {"name": "branch", "type": "select"},
    {"name": "balance", "type": "money"},
]


def _rows(count: int) -> list[dict[str, Any]]:
    return [{"invoice": f"INV-{i:05d}", "customer": f"{_MARK}-cust-{i}",
             "branch": ("Pune", "Delhi")[i % 2], "balance": round(i * 1.5, 2)}
            for i in range(count)]


class _Store:
    """A fake of ``store.query_set`` over in-memory sets: one owner, the real
    compile of the query, and a list or a count by group."""

    def __init__(self) -> None:
        self.sets: dict[str, tuple[Any, list[dict[str, Any]]]] = {}
        self.calls: list[str] = []

    def add(self, rows: list[dict[str, Any]], *, columns: list[dict[str, Any]] | None = None,
            state: str = "ready", stopped_by: str | None = None) -> str:
        from gateway.datasets import store

        handle = "dset_" + f"{len(self.sets) + 1:032x}"
        found = store.DataSet(
            handle=handle, source_kind="api", connection_id=None, op="list_invoices",
            args={}, columns=columns or _COLUMNS, row_count=len(rows), bytes=0, state=state,
            stopped_by=stopped_by, created_at=None, expires_at=None)
        self.sets[handle] = (found, rows)
        return handle

    async def query_set(self, caller: Any, handle: str, build: Any, *,
                        timeout_ms: int) -> Any:
        self.calls.append(handle)
        got = self.sets.get(handle)
        if got is None or caller.email != _ALICE or caller.organization_id != _ORG:
            return None
        found, rows = got
        compiled = build(found)
        if compiled.kind == "list":
            shown = rows[:compiled.limit]
            return found, compiled, [{"ord": i, "row": r, "matched": len(rows)}
                                     for i, r in enumerate(shown)]
        counts: dict[Any, int] = {}
        for row in rows:
            key = row.get(compiled.group) if compiled.group else None
            counts[key] = counts.get(key, 0) + 1
        out: list[dict[str, Any]] = [{"total": 1, "g": None, "n": len(rows)}]
        if compiled.group:
            ranked = sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0])))
            out += [{"total": 0, "g": k, "n": n} for k, n in ranked[:compiled.limit + 1]]
        return found, compiled, out


@pytest.fixture
def tbl(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """A run of Alice whose dataset tools attached, with a fake store, a
    counted limiter and a spy on the layout of the PDF."""
    from acb_common import bind_run_context, get_settings
    from acb_common._log import run_context_scope
    from gateway import pdf_render
    from gateway.connections import mcp_tools
    from gateway.datasets import store
    from orchestrator import api_tools, data_tools

    from tests.unit._maf_mcp_fakes import native_agent

    async def _quiet(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(wa, "_notify", _quiet)
    monkeypatch.setattr(wa, "mirror_to_blob_store", _quiet)
    monkeypatch.setattr(get_settings(), "datasets_orgs", _ORG, raising=False)
    monkeypatch.setattr(api_tools, "_bound_org", lambda: _ORG)
    monkeypatch.setattr(api_tools, "_bound_member", lambda: _ALICE)
    fake = _Store()
    monkeypatch.setattr(store, "query_set", fake.query_set)
    fake.spent = []

    async def _spend(org: str, member: str, **kw: Any) -> None:
        fake.spent.append((org, member, kw.get("namespace")))

    monkeypatch.setattr(mcp_tools, "_spend", _spend)
    fake.layouts = []
    real = pdf_render.render_pdf

    async def _spy(kind: str, source: str, **kw: Any) -> bytes:
        fake.layouts.append(source)
        return await real(kind, source, **kw)

    monkeypatch.setattr(pdf_render, "render_pdf", _spy)
    fake.root = tmp_path
    fake.data_tools = data_tools
    with run_context_scope(), wa.artifact_context_scope():
        bind_run_context(run_id=_RUN)
        token = data_tools._RUN_BINDINGS.set(data_tools._RUN_BINDINGS.get())
        try:
            fake.agent = native_agent()
            wa.bind_artifact_context(workspace_root=str(tmp_path), session_id="s",
                                     agent_name="orchestrator", run_id=_RUN)
            yield fake
        finally:
            data_tools._RUN_BINDINGS.reset(token)


async def _attach(fake: Any) -> None:
    names = await fake.data_tools.attach(fake.agent, org=_ORG, member=_ALICE,
                                         has=lambda _p: True)
    assert names == ["data_query"]


def _report(*visuals: dict[str, Any]) -> dict[str, Any]:
    return {"format": "report", "title": "Open invoices",
            "sections": [{"heading": f"Part {i}", "visual": v} for i, v in enumerate(visuals)]}


def _bound(handle: str, **kw: Any) -> dict[str, Any]:
    return {"kind": "table", "dataset": handle, "title": "Invoices",
            "columns": ["invoice", "customer", "balance"], **kw}


def _pdf_text(fake: Any) -> str:
    (path,) = sorted(fake.root.rglob("*.pdf"))
    doc = pymupdf.open(stream=path.read_bytes(), filetype="pdf")
    return "\n".join(page.get_text() for page in doc)


# ── The draw ───────────────────────────────────────────────────────────────


async def test_a_bound_table_of_200_rows_gives_a_pdf_that_holds_each_row(tbl) -> None:
    await _attach(tbl)
    handle = tbl.add(_rows(200))
    out = await documents.make_document(_report(_bound(handle)))
    assert out["ok"] is True, out
    assert out["tables"] == [{"section": 0, "rows": 200, "matched": 200, "partial": False}]
    text = _pdf_text(tbl)
    for i in range(200):
        assert f"INV-{i:05d}" in text, i
    assert "Invoice" in text, "the header takes the label of the set"
    assert "of 200 rows" not in text, "a whole list has no N of M line"


async def test_a_typed_table_goes_to_the_excel_file_and_the_bound_one_does_not(tbl) -> None:
    """CAPS-4 beside DATA-2g: one report with both kinds of table.

    Mutations: put the bound rows into ``table_workbook``, or drop the
    sentence of the note."""
    from openpyxl import load_workbook

    await _attach(tbl)
    handle = tbl.add(_rows(30))
    typed = {"kind": "table", "title": "Typed", "columns": ["Name", "Value"],
             "rows": [[f"typed-{i}", i] for i in range(25)]}
    out = await documents.make_document(_report(typed, _bound(handle)))
    assert out["ok"] is True, out
    assert out["tables"] == [{"section": 1, "rows": 30, "matched": 30, "partial": False}]
    assert "The Excel file does not hold a table of a dataset." in out["note"]
    (path,) = sorted(tbl.root.rglob("*.xlsx"))
    assert out["table_file"].endswith(path.name)
    book = load_workbook(path, read_only=True)
    assert book.sheetnames == ["Typed"]
    cells = [list(row) for row in book["Typed"].iter_rows(values_only=True)]
    assert cells == [["Name", "Value"], *typed["rows"]]
    assert "INV-00000" in _pdf_text(tbl), "the bound table is in the PDF"


async def test_no_cell_reaches_the_answer_a_log_line_or_a_stored_file(tbl) -> None:
    await _attach(tbl)
    handle = tbl.add(_rows(200), columns=[*_COLUMNS, {"name": "note", "type": "text",
                                                      "label": f"{_MARK} head"}])
    with structlog.testing.capture_logs() as logs:
        out = await documents.make_document(_report(_bound(
            handle, columns=["invoice", "customer", "note"])))
    assert out["ok"] is True, out
    assert _MARK not in json.dumps(out, ensure_ascii=False), out
    assert _MARK not in json.dumps(logs, default=str), logs
    lines = [e for e in logs if e.get("event") == "document.dataset_table"]
    assert lines and set(lines[0]) <= {"event", "log_level", "handle", "rows", "matched", "code"}
    # The only stored file is the PDF. The layout went to the child and to no file.
    stored = sorted(p.name for p in tbl.root.rglob("*") if p.is_file())
    assert stored == ["Open invoices.pdf"], stored
    (layout,) = tbl.layouts
    assert _MARK in layout, "the control: the rows went into the PDF layout"
    assert _MARK not in documents.rendition(json.loads(layout), "Open invoices.pdf")
    assert f"{_MARK}-cust-7" in _pdf_text(tbl)


async def test_a_hostile_cell_and_header_print_as_literal_text(tbl) -> None:
    await _attach(tbl)
    hostile = "<script>x</script> **b** =1+1 a‮b c​d"
    columns = [{"name": "invoice", "type": "text", "label": "<b>head</b> =2+2​"},
               {"name": "customer", "type": "text"}]
    handle = tbl.add([{"invoice": hostile, "customer": "plain"}], columns=columns)
    out = await documents.make_document(_report(_bound(handle, columns=["invoice", "customer"])))
    assert out["ok"] is True, out
    text = _pdf_text(tbl)
    assert "<script>x</script>" in text and "**b**" in text and "=1+1" in text
    assert "<b>head</b>" in text and "=2+2" in text
    assert "‮" not in text and "​" not in text
    assert "ab" in text and "cd" in text


async def test_201_rows_with_no_limit_are_refused_and_offer_a_file(tbl) -> None:
    await _attach(tbl)
    handle = tbl.add(_rows(201))
    out = await documents.make_document(_report(_bound(handle)))
    assert out["ok"] is False
    assert "matched 201 rows" in out["error"] and "at most 200" in out["error"]
    assert '"format": "spreadsheet" or "csv"' in out["error"]
    assert _MARK not in out["error"]
    assert list(tbl.root.rglob("*.pdf")) == []


async def test_a_limit_of_200_over_201_rows_says_200_of_201(tbl) -> None:
    await _attach(tbl)
    handle = tbl.add(_rows(201))
    out = await documents.make_document(_report(_bound(handle, query={"limit": 200})))
    assert out["ok"] is True, out
    assert out["tables"] == [{"section": 0, "rows": 200, "matched": 201, "partial": False}]
    text = _pdf_text(tbl)
    assert "200 of 201 rows" in text
    assert "INV-00199" in text and "INV-00200" not in text


async def test_a_partial_set_says_partial_under_the_table(tbl) -> None:
    await _attach(tbl)
    handle = tbl.add(_rows(5), state="partial", stopped_by="time")
    out = await documents.make_document(_report(_bound(handle)))
    assert out["ok"] is True and out["tables"][0]["partial"] is True, out
    assert "say that its data is partial" in out["note"]
    assert 'Partial: the fetch of this dataset stopped at its bound "time"' in _pdf_text(tbl)


async def test_an_aggregate_table_shows_the_group_and_each_measure(tbl) -> None:
    await _attach(tbl)
    handle = tbl.add(_rows(10))
    out = await documents.make_document(_report({
        "kind": "table", "dataset": handle,
        "query": {"group_by": {"field": "branch"}, "measures": [{"op": "count"}]}}))
    assert out["ok"] is True, out
    assert out["tables"] == [{"section": 0, "rows": 2, "matched": 10, "partial": False}]
    text = _pdf_text(tbl)
    assert "Pune" in text and "Delhi" in text and "count" in text


async def test_a_list_table_needs_columns_of_the_set(tbl) -> None:
    await _attach(tbl)
    handle = tbl.add(_rows(3))
    out = await documents.make_document(_report({"kind": "table", "dataset": handle}))
    assert out["ok"] is False and '"columns"' in out["error"], out
    assert tbl.spent == [] and tbl.calls == [], "a list with no columns is refused before the read"
    out = await documents.make_document(_report(_bound(handle, columns=["nope"])))
    assert out == {"ok": False, "error": 'sections[0].visual: "nope" is not a column of '
                                         "the dataset"}
    out = await documents.make_document(_report(_bound(handle, columns=["a"] * 7)))
    assert out["ok"] is False and "1 to 6 column names" in out["error"], out


# ── The refusals ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("case", ["no title", "a bad chart beside it", "a list with no columns"])
async def test_a_spec_error_that_needs_no_read_spends_no_count_and_reads_nothing(
        tbl, case: str) -> None:
    """Review P2-1: ``prepare`` runs whole before the first query. Mutation:
    the reads before ``prepare`` -> red."""
    await _attach(tbl)
    handle = tbl.add(_rows(3))
    spec = _report(_bound(handle))
    if case == "no title":
        del spec["title"]
    elif case == "a bad chart beside it":
        spec["sections"].append({"heading": "Chart", "visual": {
            "kind": "chart", "type": "bar", "labels": ["a"], "values": ["not a number"]}})
    else:
        spec["sections"][0]["visual"] = {"kind": "table", "dataset": handle,
                                         "query": {"limit": 5}}
    out = await documents.make_document(spec)
    assert out["ok"] is False, out
    assert tbl.spent == [] and tbl.calls == [], (case, out)
    assert list(tbl.root.rglob("*.pdf")) == []


async def test_a_wrong_aggregate_column_names_no_group_value(tbl) -> None:
    """Verifier P3-a: the refusal of an unknown column names the columns of
    the query, never a value of a group. Mutation: the group keys in the
    refusal -> red."""
    await _attach(tbl)
    handle = tbl.add(_rows(6))
    out = await documents.make_document(_report({
        "kind": "table", "dataset": handle, "columns": ["nope"],
        "query": {"group_by": {"field": "customer"}, "measures": [{"op": "count"}]}}))
    assert out["ok"] is False and '"nope" is not a column of this query' in out["error"], out
    assert _MARK not in out["error"], out


async def test_the_folded_row_and_an_empty_group_have_their_own_fixed_labels(tbl) -> None:
    """Review P3: a real group named "other" stays apart from the folded row."""
    await _attach(tbl)
    branches = ["other"] * 5 + [None] * 4 + ["Pune"] * 3 + ["Delhi"] * 2 + ["Agra"]
    rows = [{"invoice": f"INV-{i:05d}", "customer": "c", "branch": b, "balance": 1}
            for i, b in enumerate(branches)]
    handle = tbl.add(rows)
    out = await documents.make_document(_report({
        "kind": "table", "dataset": handle,
        "query": {"group_by": {"field": "branch"}, "measures": [{"op": "count"}],
                  "limit": 2}}))
    assert out["ok"] is True and out["tables"][0]["rows"] == 3, out
    (layout,) = tbl.layouts
    table = json.loads(layout)["sections"][0]["table"]
    assert [r[0] for r in table["rows"]] == ["other", documents.NO_GROUP_TEXT,
                                             documents.OTHER_GROUPS_TEXT]
    assert [r[1] for r in table["rows"]] == ["5", "4", "6"]
    text = _pdf_text(tbl)
    assert "All other groups" in text and "(none)" in text


async def test_a_run_with_no_binding_gets_not_found_and_reads_nothing(tbl) -> None:
    handle = tbl.add(_rows(3))  # no attach: the run holds no Binding
    out = await documents.make_document(_report(_bound(handle)))
    assert out == {"ok": False, "error": "sections[0].visual: Dataset not found. Nothing was made."}
    assert tbl.calls == [] and tbl.spent == []
    assert list(tbl.root.rglob("*.pdf")) == []


async def test_with_the_flag_off_the_table_gives_the_off_text(tbl, monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.datasets import store

    await _attach(tbl)
    handle = tbl.add(_rows(3))
    monkeypatch.setattr(get_settings(), "datasets_orgs", "", raising=False)
    out = await documents.make_document(_report(_bound(handle)))
    assert out == {"ok": False, "error": f"sections[0].visual: {store.OFF_TEXT} Nothing was made."}
    assert tbl.calls == []


async def test_each_bound_table_spends_one_count_of_the_query_limiter(tbl) -> None:
    from gateway.datasets import bounds

    await _attach(tbl)
    handle = tbl.add(_rows(3))
    out = await documents.make_document(_report(_bound(handle)))
    assert out["ok"] is True, out
    assert tbl.spent == [(_ORG, _ALICE, bounds.QUERY_NAMESPACE)]
    out = await documents.make_document(_report(_bound(handle), _bound(handle)))
    assert out["ok"] is True, out
    assert len(tbl.spent) == 3


async def test_a_bad_shape_spends_no_count(tbl) -> None:
    await _attach(tbl)
    handle = tbl.add(_rows(3))
    out = await documents.make_document(_report(_bound(handle), _bound(handle, src="x")))
    assert out["ok"] is False and tbl.spent == [] and tbl.calls == [], out


async def test_a_deck_make_report_whatsapp_and_the_cards_refuse_a_bound_table(tbl) -> None:
    from acb_skills import reports

    await _attach(tbl)
    handle = tbl.add(_rows(3))
    deck = {"format": "deck", "title": "D", "slides": [
        {"type": "content", "title": "T", "visual": _bound(handle)}]}
    out = await documents.make_document(deck)
    assert out == {"ok": False, "error": f"slides[0].visual: {documents.DECK_TABLE_TEXT}"}

    out = await reports.make_report({"title": "R", "sections": [
        {"heading": "H", "visual": _bound(handle)}]})
    assert out == {"ok": False, "error": reports.BOUND_TABLE_TEXT}

    # The WhatsApp document kind calls ``prepare`` with no tables.
    with pytest.raises(documents.DocumentError) as err:
        documents.prepare(_report(_bound(handle)))
    assert str(err.value) == f"sections[0].visual: {documents.UNBOUND_TABLE_TEXT}"

    assert wa.genui_report_refusal({"title": "R", "sections": [
        {"heading": "H", "visual": _bound(handle)}]}) == (
        f"data.sections[0].visual: {wa.GENUI_DATASET_TEXT}")
    for node in ({"type": "template", "props": {"name": "dataGrid", "dataset": handle}},
                 {"type": "template", "props": {"name": "dataGrid", "data": {
                     "dataset": handle}}},
                 {"type": "template", "props": {"name": "reportCard", "data": {
                     "tables": [{"dataset": handle}]}}},
                 {"type": "table", "props": {"dataset": handle}}):
        assert wa.genui_refusal({"root": node}) == f"ui: {wa.GENUI_DATASET_TEXT}", node
    # Review P2-2: a column named "dataset" in the rows of a card is data, not
    # a binding, so the card passes. Mutation: a search at any depth -> red.
    legal = ({"type": "table", "props": {
                 "columns": [{"key": "dataset", "label": "Dataset"}],
                 "rows": [{"dataset": "dset_ab12", "rows": 340}]}},
             {"type": "template", "props": {"name": "dataGrid", "data": {
                 "columns": ["dataset"], "rows": [{"cells": [{"dataset": "x"}]}]}}},
             {"type": "template", "props": {"name": "reportCard", "data": {
                 "title": "T", "tables": [{"title": "t", "columns": ["dataset"],
                                           "rows": [{"cells": ["dset_ab12"]},
                                                    {"dataset": "x"}]}]}}})
    for node in legal:
        assert wa.genui_refusal({"root": node}) is None, node
    # A template name that is an object is no table name, and it does not raise.
    odd = wa.genui_refusal({"root": {"type": "template", "props": {"name": {"x": 1}}}})
    assert odd is not None and "no {'x': 1} template" in odd
    assert tbl.calls == [] and tbl.spent == []
    assert list(tbl.root.rglob("*.pdf")) == []


def test_prepare_refuses_a_visual_with_rows_and_dataset() -> None:
    spec = _report({"kind": "table", "dataset": "dset_" + "0" * 32,
                    "columns": ["a"], "rows": [["1"]]})
    with pytest.raises(documents.DocumentError) as err:
        documents.prepare(spec, tables={0: {"columns": ["a"], "rows": [["1"]]}})
    assert str(err.value) == f"sections[0].visual: {documents.ROWS_AND_DATASET_TEXT}"


def test_the_renderer_checks_the_caps_of_a_table_part() -> None:
    from gateway import pdf_render
    from gateway.datasets import bounds

    with pytest.raises(pdf_render.PdfRenderError):
        pdf_render._table_clean({"columns": ["c"] * (bounds.MAX_TABLE_COLUMNS + 1), "rows": []})
    with pytest.raises(pdf_render.PdfRenderError):
        pdf_render._table_clean({"columns": ["c"],
                                 "rows": [["x"]] * (bounds.MAX_TABLE_ROWS + 1)})
    with pytest.raises(pdf_render.PdfRenderError):
        pdf_render._table_clean({"columns": ["c"], "rows": [], "svg": "<svg/>"})
    clean = pdf_render._table_clean({"columns": ["c"], "rows": [["x" * (bounds.MAX_TABLE_CELL_CHARS + 1)]]})
    assert len(clean["rows"][0][0]) == bounds.MAX_TABLE_CELL_CHARS
    assert pdf_render.CUT_TEXT in clean["notes"], "a cut is said, never silent"


# ── The chat tool keeps its cap ────────────────────────────────────────────


def test_the_chat_tool_still_refuses_a_list_limit_of_21() -> None:
    from acb_common.studio_query import QueryError
    from gateway.datasets import bounds
    from gateway.datasets import query as dq

    assert inspect.signature(dq.build).parameters["list_cap"].default == bounds.MAX_LIST_ROWS
    assert inspect.signature(dq.run_query).parameters["list_cap"].default == bounds.MAX_LIST_ROWS
    with pytest.raises(QueryError):
        dq.compile_query(_COLUMNS, {"limit": 21})
    assert dq.compile_query(_COLUMNS, {"limit": 20}).limit == 20
    assert dq.compile_query(_COLUMNS, {}).limit == 20
    assert dq.compile_query(_COLUMNS, {}, list_cap=bounds.MAX_TABLE_ROWS).limit == 200
    with pytest.raises(QueryError):
        dq.compile_query(_COLUMNS, {"limit": 201}, list_cap=bounds.MAX_TABLE_ROWS)


async def test_the_data_query_tool_answers_20_rows_at_most(tbl) -> None:
    from orchestrator import data_tools

    handle = tbl.add(_rows(50))
    (tool,) = data_tools.build_tools(data_tools.Binding(
        org=_ORG, member=_ALICE, has=lambda _p: True))
    said = await tool.func(dataset=handle, query={"limit": 21})
    assert "from 1 to 20" in said
    said = await tool.func(dataset=handle, query={})
    assert '"matched": 50' in said and "INV-00019" in said and "INV-00020" not in said
