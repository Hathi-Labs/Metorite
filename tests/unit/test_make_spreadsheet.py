"""``make_document`` format ``spreadsheet``: the chat's Excel file (DOC-6).

Spec: ``chat_parity.md`` §DOC. The owner's pick of 2026-11-28 (option D) folds
the Excel file into ``make_document``, so a request carries no extra tool. The
rows of a record never pass through the model, so this suite holds the tool's
side: a query goes to the gateway as the member, a run without a read of the
app reads nothing, a refusal writes no file, WhatsApp says it is not there
yet, and ``rows`` the model holds becomes one safe ``.xlsx`` card. The access
rules against a real database are in ``test_make_spreadsheet_r8.py``.
"""

from __future__ import annotations

import importlib
import io
import json
from typing import Any

import httpx
import pytest
from acb_skills import documents, spreadsheets
from acb_skills import whatsapp_ui as wui
from acb_skills.memory_tools import _bind_memory_user_id, _unbind_memory_user_id
from openpyxl import load_workbook

wa = importlib.import_module("acb_skills.write_artifact")


async def _make(spec: dict[str, Any]) -> dict[str, Any]:
    """The tool as the model calls it: ``make_document`` with the format."""
    return await documents.make_document({"format": "spreadsheet", **spec})

ROWS = {"title": "Team numbers", "sheets": [{"source": {"type": "rows", "rows": [
    {"city": "Pune", "visits": 3}, {"city": "Delhi", "visits": 4},
    {"city": "=HYPERLINK(1)", "visits": 1}]}, "totals": True}]}


@pytest.fixture
def chat(tmp_path, monkeypatch: pytest.MonkeyPatch):
    async def _quiet(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(wa, "_notify", _quiet)
    monkeypatch.setattr(wa, "mirror_to_blob_store", _quiet)
    identity = _bind_memory_user_id("a@fracktal.in")
    with wa.artifact_context_scope():
        wa.bind_artifact_context(workspace_root=str(tmp_path), session_id="s",
                                 agent_name="orchestrator",
                                 run_tools=frozenset({"crm_list_records", "list_tasks"}))
        yield lambda: sorted(tmp_path.rglob("*.xlsx"))
    _unbind_memory_user_id(identity)


def _gateway(monkeypatch: pytest.MonkeyPatch, answer: httpx.Response) -> list[httpx.Request]:
    seen: list[httpx.Request] = []
    real = httpx.AsyncClient

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer

    monkeypatch.setattr(spreadsheets.httpx, "AsyncClient",
                        lambda **_k: real(transport=httpx.MockTransport(handle)))
    return seen


def _crm(**source: Any) -> dict[str, Any]:
    return {"title": "Customers", "sheets": [
        {"source": {"type": "crm", "module": "contacts", **source}}]}


async def test_rows_become_one_safe_workbook_card(chat) -> None:
    out = await _make(ROWS)
    assert out["ok"] is True, out
    assert out["path"] == "outputs/Team numbers.xlsx" and out["rows"] == 3
    (file,) = chat()
    sheet = load_workbook(io.BytesIO(file.read_bytes())).worksheets[0]
    assert sheet["B5"].value == 8
    assert sheet["A4"].data_type == "s" and sheet["A4"].quotePrefix


async def test_a_query_goes_to_the_gateway_as_the_member(
    chat, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from openpyxl import Workbook

    book = io.BytesIO()
    Workbook().save(book)
    seen = _gateway(monkeypatch, httpx.Response(
        200, content=book.getvalue(),
        headers={"X-Export-Rows": "2000", "X-Export-Summary": json.dumps(
            [{"sheet": "Sheet1", "rows": 2000, "columns": ["Name"], "groups": 0}])}))
    spec = {**_crm(q="acme"), "member": "b@evil.test"}
    spec["sheets"][0]["source"]["module"] = "People"
    out = await _make(spec)
    assert out["ok"] is True and out["rows"] == 2000, out
    assert out["filters"] == ["contacts: contacts, q=acme"]
    (request,) = seen
    assert request.method == "GET" and request.url.path == "/crm/export/workbook.xlsx"
    assert request.headers["X-User-Email"] == "a@fracktal.in"
    sent = json.loads(request.url.params["spec"])
    assert sent == {"sheets": [{"source": {"type": "crm", "module": "contacts", "q": "acme"}}]}
    assert len(chat()) == 1


async def test_tasks_go_to_the_projects_route(chat, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _gateway(monkeypatch, httpx.Response(422, json={"detail": "10001 rows match"}))
    out = await _make({"sheets": [{"source": {"type": "tasks"}}]})
    assert seen[0].url.path == "/projects/export/workbook.xlsx"
    assert out == {"ok": False, "error": "10001 rows match Nothing was exported."}
    assert chat() == []


@pytest.mark.parametrize(("status", "says"), [
    (403, "CRM is not open to you"), (404, "CRM is off"), (500, "Nothing was exported"),
])
async def test_a_refusal_of_the_gateway_writes_nothing(
    chat, monkeypatch: pytest.MonkeyPatch, status: int, says: str,
) -> None:
    _gateway(monkeypatch, httpx.Response(status, json={"detail": "Not Found"}))
    out = await _make(_crm())
    assert out["ok"] is False and says in out["error"], out
    assert chat() == []


async def test_a_shared_room_reads_nothing(chat, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = _gateway(monkeypatch, httpx.Response(200))
    room = _bind_memory_user_id("room:abc")
    try:
        out = await _make(_crm())
    finally:
        _unbind_memory_user_id(room)
    assert out["ok"] is False and "no one member" in out["error"]
    assert seen == [] and chat() == []


@pytest.mark.parametrize(("spec", "says"), [
    ({}, 'needs "sheets"'),
    ({"sheets": [{"source": {"type": "sql"}}]}, 'needs "type"'),
    ({"sheets": [_crm()["sheets"][0], ROWS["sheets"][0]]}, "Make one file for each"),
    ({"sheets": [{"source": {"type": "rows", "rows": [{}] * 5001}}]}, "at most 5000 rows"),
    ({"sheets": [{"source": {"type": "rows", "rows": []}, "chart": 1}]}, "unknown keys"),
])
async def test_a_bad_spec_writes_nothing(
    chat, monkeypatch: pytest.MonkeyPatch, spec: dict, says: str,
) -> None:
    seen = _gateway(monkeypatch, httpx.Response(200))
    out = await _make(spec)
    assert out["ok"] is False and says in out["error"], out
    assert seen == [] and chat() == []


async def test_on_whatsapp_it_says_not_yet_and_writes_nothing(chat) -> None:
    with wui.whatsapp_run("orchestrator"):
        out = await _make(ROWS)
    assert out["ok"] is False and "cannot be sent on WhatsApp yet" in out["error"]
    assert chat() == []
    with pytest.raises(documents.DocumentError, match="WhatsApp yet"):
        documents.prepare({"format": "spreadsheet", "title": "T"})


def test_it_is_a_format_of_make_document_and_no_tool_of_its_own() -> None:
    """Option D: the request carries no extra tool, so the tool count and the
    orchestrator's base stay where the pack cap measured them."""
    from acb_skills.skill_families import SKILL_FAMILIES, tool_json_schema
    from acb_skills.tool_annotations import TOOL_ANNOTATIONS
    from orchestrator import _tool_injection as ti

    names = [t.__name__ for t in ti._collect_injectable_platform_tools()]
    assert "make_document" in names and "make_spreadsheet" not in names
    assert "make_spreadsheet" not in TOOL_ANNOTATIONS
    assert all("make_spreadsheet" not in f.get("tools", ()) for f in SKILL_FAMILIES.values())
    desc = tool_json_schema(documents.make_document)["function"]["description"]
    assert "a PDF deck, a PDF report, or an Excel" in " ".join(desc.split())
    assert '"format": "spreadsheet"' in desc


@pytest.mark.parametrize(("kind", "app"), [("crm", "CRM"), ("tasks", "Projects")])
async def test_a_run_without_a_read_of_the_app_reads_nothing(
    tmp_path, monkeypatch: pytest.MonkeyPatch, kind: str, app: str,
) -> None:
    """Opus review: the floor gives every agent the tool, and access stays an
    intersection. A run whose scope or skill toggles hold no read of the app
    cannot export it, and it sends no request."""
    seen = _gateway(monkeypatch, httpx.Response(200))
    identity = _bind_memory_user_id("a@fracktal.in")
    try:
        with wa.artifact_context_scope():
            wa.bind_artifact_context(workspace_root=str(tmp_path), session_id="s",
                                     agent_name="worker", run_tools=frozenset({"web_search"}))
            out = await _make(
                {"sheets": [{"source": {"type": kind, "module": "contacts"}
                             if kind == "crm" else {"type": kind}}]})
    finally:
        _unbind_memory_user_id(identity)
    assert out["ok"] is False and f"cannot read {app}" in out["error"], out
    assert seen == []


def test_an_agents_own_read_tool_opens_its_app() -> None:
    """The injector adds the held reads of ``SOURCE_READS`` to the run's names,
    an own tool of the agent too, and only those."""
    from types import SimpleNamespace

    from orchestrator import _tool_injection as ti

    def list_tasks() -> None: ...
    def other_tool() -> None: ...

    agent = SimpleNamespace(tools=[list_tasks, other_tool], _default_options={})
    names = ti._with_source_reads(frozenset({"web_search"}), [agent])
    assert names == {"web_search", "list_tasks"}
    assert ti._with_source_reads(frozenset(), []) == frozenset()


# ── DATA-2e: the dataset source and the csv format (``datasets.md`` §7) ─────
#
# The store is a fake here. ``test_make_spreadsheet_r8.py`` holds the read
# check of §5.3 against a real Postgres. These cases hold the tool's side:
# the caller is the run's Binding, the size check reads no row, the answer
# holds no cell, a cut set says so, and the CSV guards each header.

_ORG = "0d2e0000-0000-4000-8000-0000000000aa"
_ALICE = "alice@data2e.test"
_RUN = "run-data2e"
_SECRET = "cell-value-that-must-not-reach-the-model"


def _dset(handle: str, rows: list[dict[str, Any]], *, columns: list[dict[str, Any]],
          state: str = "ready", stopped_by: str | None = None, size: int = 0) -> Any:
    from gateway.datasets import store

    return store.DataSet(
        handle=handle, source_kind="api", connection_id=None, op="list_invoices", args={},
        columns=columns, row_count=len(rows), bytes=size, state=state, stopped_by=stopped_by,
        created_at=None, expires_at=None)


_COLUMNS = [
    {"name": "invoice", "type": "text"}, {"name": "branch", "type": "select"},
    {"name": "balance", "type": "money"}, {"name": "due", "type": "date"},
]


def _invoices(count: int) -> list[dict[str, Any]]:
    return [{"invoice": f"INV-{i:05d}", "branch": ("Pune", "Delhi")[i % 2],
             "balance": round(i * 1.5, 2), "due": f"2026-01-{1 + i % 28:02d}",
             "secret_extra": _SECRET} for i in range(count)]


class _Store:
    """A fake of ``read_set`` and ``read_rows``: one owner, page counts kept."""

    def __init__(self) -> None:
        self.sets: dict[str, tuple[Any, list[dict[str, Any]]]] = {}
        self.pages: list[tuple[str, int, int]] = []
        self.callers: list[Any] = []

    def add(self, rows: list[dict[str, Any]], **kw: Any) -> str:
        handle = "dset_" + f"{len(self.sets):032x}"
        self.sets[handle] = (_dset(handle, rows, columns=kw.pop("columns", _COLUMNS), **kw),
                             rows)
        return handle

    async def read_set(self, caller: Any, handle: str) -> Any:
        self.callers.append(caller)
        got = self.sets.get(handle)
        return got[0] if got and caller.email == _ALICE else None

    async def read_rows(self, caller: Any, handle: str, *, offset: int = 0,
                        limit: int = 5000) -> Any:
        self.pages.append((handle, offset, limit))
        got = self.sets.get(handle)
        return list(got[1][offset:offset + limit]) if got and caller.email == _ALICE else None


@pytest.fixture
def dset(tmp_path, monkeypatch: pytest.MonkeyPatch):
    """A run of Alice whose dataset tools attached, with a fake store."""
    from acb_common import bind_run_context, get_settings
    from acb_common._log import run_context_scope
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
    monkeypatch.setattr(store, "read_set", fake.read_set)
    monkeypatch.setattr(store, "read_rows", fake.read_rows)
    fake.root = tmp_path
    fake.data_tools = data_tools

    def folded(_perm: str) -> bool:
        return True

    fake.folded = folded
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
    names = await fake.data_tools.attach(fake.agent, org=_ORG, member=_ALICE, has=fake.folded)
    assert names == ["data_query"]


def _files(fake: Any, suffix: str) -> list[Any]:
    return sorted(fake.root.rglob(f"*{suffix}"))


def _sheet(path: Any) -> list[list[Any]]:
    book = load_workbook(io.BytesIO(path.read_bytes()))
    return [[c.value for c in row] for row in book.worksheets[0].iter_rows()]


def _ds(handle: Any, **shape: Any) -> dict[str, Any]:
    return {"title": "Invoices", "sheets": [
        {"name": "Invoices", "source": {"type": "dataset", "dataset": handle}, **shape}]}


async def test_data2e_a_dataset_file_holds_every_row_and_the_answer_holds_no_cell(dset) -> None:
    await _attach(dset)
    handle = dset.add(_invoices(12_001))
    out = await _make(_ds(handle, where=[{"field": "branch", "equals": "Pune"}],
                          sort=["-balance"]))
    assert out["ok"] is True, out
    assert out["rows"] == 6001 and out["row_cap"] == 100_000
    (path,) = _files(dset, ".xlsx")
    lines = _sheet(path)
    assert lines[0] == ["invoice", "branch", "balance", "due"]
    assert len(lines) == 1 + 6001 and lines[1][0] == "INV-12000"
    # The rows went from the store to the file in pages of the store's bound.
    assert [p[1] for p in dset.pages] == [0, 5000, 10_000]
    # The caller is the run's own Binding: its org, its member, its folded check.
    caller = dset.callers[0]
    assert (caller.organization_id, caller.email, caller.has_permission) == (
        _ORG, _ALICE, dset.folded)
    said = json.dumps(out)
    assert "INV-" not in said and _SECRET not in said and "Pune," not in said
    assert "secret_extra" not in said, "a key that is no column reaches nothing"


async def test_data2e_the_column_types_of_a_dataset_map_to_the_writer(dset) -> None:
    """``money`` is currency, ``select`` and ``email`` are text, ``number``,
    ``date`` and ``datetime`` keep their type, and any other type is text. A
    money column of mixed currency writes no currency code. Mutation: map
    ``money`` to ``text`` -> the balance cells stay text -> red."""
    from acb_skills.spreadsheets import DATASET_TYPES
    from gateway import xlsx_export as xe

    assert DATASET_TYPES == {"money": "currency", "number": "number", "date": "date",
                             "datetime": "datetime", "text": "text", "select": "text",
                             "email": "text"}
    columns = [{"name": "a", "type": "money"}, {"name": "b", "type": "select"},
               {"name": "c", "type": "email"}, {"name": "d", "type": "number"},
               {"name": "e", "type": "date"}, {"name": "f", "type": "datetime"},
               {"name": "g", "type": "checkbox"}, {"name": "h"}]
    rows = [{"a": "12.50", "b": "007", "c": "x@y.z", "d": "3", "e": "2026-01-02",
             "f": "2026-01-02T10:00:00Z", "g": True, "h": "1", "currency": "INR"},
            {"a": 4, "b": "1", "c": "", "d": 2.5, "e": "2026-01-03",
             "f": "2026-01-03T10:00:00Z", "g": False, "h": "2", "currency": "USD"}]
    await _attach(dset)
    handle = dset.add(rows, columns=columns)
    from acb_skills import spreadsheets as sp

    one = await sp._dataset_meta(sp._dataset_caller(), xe.parse_spec(_ds(handle))[0])
    table = await sp._dataset_table(sp._dataset_caller(), one)
    part = xe.shape(xe.parse_spec(_ds(handle))[0], table)
    assert part.types == ["currency", "text", "text", "number", "date", "datetime",
                          "text", "text"]
    assert part.currencies[0] == "", "a money column of mixed currency names no code"
    assert part.lines[0][0][0] == 12.5 and part.lines[0][0][1] == "007"


async def test_data2e_a_malformed_or_unknown_handle_is_not_found(dset) -> None:
    await _attach(dset)
    for bad in ("dset_x", "ds_" + "ab" * 16, "", 7, "dset_" + "f" * 32):
        out = await _make(_ds(bad))
        assert out == {"ok": False, "error": "Dataset not found. Nothing was exported."}, out
    assert dset.pages == [] and _files(dset, ".xlsx") == []


async def test_data2e_a_set_over_the_cap_is_refused_whole_and_offers_csv(dset) -> None:
    """The size check reads the count of ``read_set`` and no row. Mutation:
    check the size after the read -> pages were read -> red."""
    from gateway import xlsx_export as xe

    await _attach(dset)
    handle = dset.add([{}] * (xe.MAX_DATASET_ROWS + 1))
    out = await _make(_ds(handle))
    assert out["ok"] is False and '"format": "csv"' in out["error"], out
    assert "100,001 rows" in out["error"] and "Nothing was exported" in out["error"]
    assert dset.pages == [] and _files(dset, ".xlsx") == []
    wide = dset.add([{}] * (xe.MAX_DATASET_CELLS // 12 + 1),
                    columns=[{"name": f"c{i}"} for i in range(12)])
    out = await _make(_ds(wide))
    assert out["ok"] is False and '"format": "csv"' in out["error"], out
    assert dset.pages == []


_MONEY = [{"name": "invoice", "type": "text"}, {"name": "branch", "type": "select"},
          {"name": "balance", "type": "money"}, {"name": "currency_code", "type": "text"}]


def _money(*rows: tuple[str, int, str]) -> list[dict[str, Any]]:
    return [{"invoice": f"INV-{i}", "branch": b, "balance": v, "currency_code": c}
            for i, (b, v, c) in enumerate(rows)]


async def test_data2e_a_total_over_two_currencies_writes_no_sum(dset) -> None:
    """A USD row of 100 and an INR row of 8300 give no total of 8400 (review
    P2, the rule of ``template.Total``). Within one currency the total is
    written. Mutation: read the currency of a row from ``currency`` only ->
    "Total: 2 records | 8400" -> red."""
    from gateway import xlsx_export as xe

    await _attach(dset)
    mixed = dset.add(_money(("Pune", 100, "USD"), ("Pune", 8300, "INR")), columns=_MONEY)
    out = await _make(_ds(mixed, totals=True))
    assert out["ok"] is True, out
    last = _sheet(_files(dset, ".xlsx")[-1])[-1]
    assert last[2] == xe.MIXED_CURRENCIES and 8400 not in last, last
    one = dset.add(_money(("Pune", 100, "INR"), ("Pune", 8300, "INR")), columns=_MONEY)
    out = await _make({**_ds(one, totals=True), "filename": "one"})
    assert out["ok"] is True, out
    (path,) = [f for f in _files(dset, ".xlsx") if f.name == "one.xlsx"]
    assert _sheet(path)[-1][2] == 8400


async def test_data2e_a_group_total_over_two_currencies_writes_no_sum(dset) -> None:
    """A group subtotal follows the same rule. A group by the currency column
    gives one total for each currency. Mutation: drop the check in the group
    line -> the Pune subtotal sums 8400 -> red."""
    from acb_skills import spreadsheets as sp
    from gateway import xlsx_export as xe

    await _attach(dset)
    handle = dset.add(_money(("Pune", 100, "USD"), ("Pune", 8300, "INR"),
                             ("Delhi", 50, "INR"), ("Delhi", 25, "INR")), columns=_MONEY)
    caller = sp._dataset_caller()

    async def lines(**shape: Any) -> list[list[Any]]:
        plan = xe.parse_spec(_ds(handle, **shape))[0]
        table = await sp._dataset_table(caller, await sp._dataset_meta(caller, plan))
        assert table.currency_key == "currency_code"
        return [values for values, bold in xe.shape(plan, table).lines if bold]

    by_branch = await lines(group_by="branch", totals=True)
    # Delhi (INR only), Pune (USD and INR), then the total of the sheet.
    assert [line[2] for line in by_branch] == [75, xe.MIXED_CURRENCIES, xe.MIXED_CURRENCIES], \
        by_branch
    by_code = await lines(group_by="currency_code", totals=["balance"])
    sums = {line[0].split(":")[0]: line[2] for line in by_code[:-1]}
    assert sums == {"INR": 8375, "USD": 100}, by_code
    assert by_code[-1][2] == xe.MIXED_CURRENCIES


async def test_data2e_the_bytes_of_every_sheet_count_before_any_read(dset) -> None:
    """Ten sheets of one set of 10 MB pass the row and cell bounds, and read
    100 MB more than one file may. Each sheet counts, also a repeated set.
    Mutation: count each set once -> the file is built -> red."""
    from gateway import xlsx_export as xe

    await _attach(dset)
    big = xe.MAX_DATASET_BYTES // 10 + 1
    handle = dset.add(_invoices(10), size=big)
    spec = {"title": "Ten", "sheets": [
        {"name": f"S{i}", "source": {"type": "dataset", "dataset": handle}}
        for i in range(10)]}
    out = await _make(spec)
    assert out["ok"] is False and '"format": "csv"' in out["error"], out
    assert f"{big * 10:,} bytes" in out["error"] and "Nothing was exported" in out["error"]
    assert dset.pages == [] and _files(dset, ".xlsx") == []
    spec["sheets"] = spec["sheets"][:9]
    out = await _make(spec)
    assert out["ok"] is True, out


async def test_data2e_a_set_with_no_columns_counts_the_widest_sheet_before_the_read(dset) -> None:
    """A set that names no columns takes the columns of its rows, and a sheet
    shows at most MAX_COLUMNS. The size check counts that many, so a wide
    set is refused before any read. Mutation: a width of 1 -> pages read ->
    red."""
    from gateway import xlsx_export as xe

    await _attach(dset)
    rows = xe.MAX_DATASET_CELLS // xe.MAX_COLUMNS + 1
    handle = dset.add([{}] * rows, columns=[])
    out = await _make(_ds(handle))
    assert out["ok"] is False and '"format": "csv"' in out["error"], out
    assert dset.pages == []
    small = dset.add(_invoices(3), columns=[])
    out = await _make(_ds(small))
    assert out["ok"] is True and out["rows"] == 3, out


def test_data2e_a_csv_checks_the_rows_of_a_set_only() -> None:
    """A CSV streams one page at a time, so it has no cell or byte bound of a
    whole file. The rows of a set stay bound."""
    from types import SimpleNamespace

    from acb_skills import spreadsheets as sp
    from gateway.datasets import bounds

    wide = sp._Dataset("dset_x", SimpleNamespace(row_count=bounds.MAX_ROWS_PER_SET,
                                                 bytes=10**12), 10_000)
    assert sp._dataset_size([wide], bounds.MAX_ROWS_PER_SET)[0] == bounds.MAX_ROWS_PER_SET
    over = sp._Dataset("dset_x", SimpleNamespace(row_count=bounds.MAX_ROWS_PER_SET + 1,
                                                 bytes=0), 1)
    with pytest.raises(ValueError):
        sp._dataset_size([over], bounds.MAX_ROWS_PER_SET)


def test_data2e_a_csv_name_drops_a_known_suffix() -> None:
    from acb_skills.spreadsheets import filename_of

    assert filename_of("t", "x.xlsx", ".csv") == "x.csv"
    assert filename_of("t", "x.csv", ".xlsx") == "x.xlsx"
    assert filename_of("t", "x.CSV", ".csv") == "x.csv"
    assert filename_of("Q3 report", "", ".csv") == "Q3 report.csv"


def test_data2e_the_dataset_cap_is_below_the_stored_cap_and_measured() -> None:
    """The cap of a dataset file is the measured one (§11.2), and the comment
    records the measure. Mutation: reuse the stored cap -> red."""
    from pathlib import Path

    from gateway import xlsx_export as xe

    assert xe.MAX_DATASET_ROWS == 100_000 < xe.MAX_STORED_ROWS
    assert xe.MAX_DATASET_CELLS == 1_200_000 < xe.MAX_EXPORT_CELLS
    from gateway.datasets import bounds

    assert xe.MAX_DATASET_BYTES == bounds.MAX_BYTES_PER_SET == 100_000_000
    source = Path(xe.__file__).read_text(encoding="utf-8")
    assert "Measured on 2026-12-07" in source and "441 MB" in source


async def test_data2e_a_partial_set_says_partial_in_the_file_and_the_answer(dset) -> None:
    await _attach(dset)
    handle = dset.add(_invoices(30), state="partial", stopped_by="rows")
    out = await _make(_ds(handle, totals=True))
    assert out["ok"] is True and out["rows"] == 30, out
    assert out["partial"] == [{"sheet": "Invoices", "stopped_by": "rows"}]
    assert "partial" in out["note"] and '"rows"' in out["note"]
    lines = _sheet(_files(dset, ".xlsx")[0])
    assert lines[-1][0].startswith('Partial: the fetch of this dataset stopped at its bound "rows"')
    assert lines[-2][0].startswith("Total: 30"), "the note comes after the totals row"


async def test_data2e_a_run_with_no_binding_or_another_run_id_is_not_found(dset) -> None:
    """The Binding is the run's own. A frame whose run context or artifact
    context names another run (a delegated run mints its own run id) gets
    "not found", and so does a run that the attach did not serve."""
    handle = dset.add(_invoices(3))
    out = await _make(_ds(handle))
    assert out["error"].startswith("Dataset not found."), "no attach, no Binding"
    await _attach(dset)
    wa.derive_artifact_context(run_id="run-child")
    out = await _make(_ds(handle))
    assert out["error"].startswith("Dataset not found."), out
    wa.derive_artifact_context(run_id=_RUN)
    assert (await _make(_ds(handle)))["ok"] is True, "the positive control"
    assert dset.callers and all(c.email == _ALICE for c in dset.callers)


async def test_data2e_a_spec_value_never_names_the_member_or_the_org(dset) -> None:
    await _attach(dset)
    handle = dset.add(_invoices(3))
    spec = _ds(handle)
    spec["member"] = "bob@evil.test"
    spec["organization_id"] = "other"
    spec["sheets"][0]["source"]["member"] = "bob@evil.test"
    out = await _make(spec)
    assert out["ok"] is False and 'takes "dataset" only' in out["error"], out
    del spec["sheets"][0]["source"]["member"]
    assert (await _make(spec))["ok"] is True
    assert {c.email for c in dset.callers} == {_ALICE}


async def test_data2e_with_the_flag_off_it_refuses_off(dset, monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.datasets import store

    await _attach(dset)
    handle = dset.add(_invoices(3))
    monkeypatch.setattr(get_settings(), "datasets_orgs", "", raising=False)
    out = await _make(_ds(handle))
    assert out["error"] == f"{store.OFF_TEXT} Nothing was exported."
    assert dset.pages == []


@pytest.mark.parametrize(("sheets", "says"), [
    ([{"source": {"type": "dataset", "dataset": "dset_" + "0" * 32}}, ROWS["sheets"][0]],
     "Make one file for each"),
])
async def test_data2e_a_dataset_takes_no_other_source_in_one_file(dset, sheets, says) -> None:
    await _attach(dset)
    out = await _make({"sheets": sheets})
    assert out["ok"] is False and says in out["error"], out


async def test_data2e_a_store_fault_gives_a_fixed_text_with_no_value(dset, monkeypatch) -> None:
    from gateway.datasets import store

    await _attach(dset)
    handle = dset.add(_invoices(3))

    async def _boom(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("password=hunter2 INV-00001")

    monkeypatch.setattr(store, "read_rows", _boom)
    out = await _make(_ds(handle))
    assert out["ok"] is False and "could not be read" in out["error"], out
    assert "hunter2" not in out["error"] and "INV-" not in out["error"]


# ── The csv format ──────────────────────────────────────────────────────────


async def _csv(spec: dict[str, Any]) -> dict[str, Any]:
    return await documents.make_document({"format": "csv", **spec})


async def test_data2e_a_csv_holds_every_row_and_guards_each_header(dset) -> None:
    """Each header goes through ``csv_cell``, because a dataset names its own
    columns. Mutation: write the headers with no guard -> red."""
    from acb_skills import spreadsheets as sp
    from gateway.csv_export import BOM

    await _attach(dset)
    rows = [{"=cmd": f"=HYPERLINK({i})", "n": i} for i in range(12_345)]
    handle = dset.add(rows, columns=[{"name": "=cmd"}, {"name": "n", "type": "number"}])
    out = await _csv({"title": "All", "sheets": [
        {"source": {"type": "dataset", "dataset": handle}}]})
    assert out["ok"] is True and out["rows"] == 12_345, out
    assert out["path"].endswith("All.csv") and out["row_cap"] == 200_000
    (path,) = _files(dset, ".csv")
    text = path.read_bytes().decode("utf-8")
    lines = text.split("\r\n")
    assert lines[0] == f"{BOM}'=cmd,n"
    assert lines[1] == "'=HYPERLINK(0),0" and lines[12_345] == "'=HYPERLINK(12344),12344"
    assert lines[12_346] == "" and len(lines) == 12_347
    assert [p[1] for p in dset.pages] == [0, 5000, 10_000]
    said = json.dumps(out)
    assert "HYPERLINK" not in said
    assert sp._csv_page.__doc__ and "csv_cell" in sp._csv_page.__doc__


async def test_data2e_a_csv_takes_columns_and_where_and_refuses_a_sort(dset) -> None:
    await _attach(dset)
    handle = dset.add(_invoices(40), state="partial", stopped_by="time")
    out = await _csv(_ds(handle, columns=["invoice", {"field": "balance", "header": "Due"}],
                         where=[{"field": "branch", "equals": "Delhi"}]))
    assert out["ok"] is True and out["rows"] == 20, out
    assert out["partial"] == [{"sheet": "Invoices", "stopped_by": "time"}]
    text = _files(dset, ".csv")[0].read_bytes().decode("utf-8-sig")
    lines = [line for line in text.split("\r\n") if line]
    assert lines[0] == "invoice,Due" and len(lines) == 1 + 20 + 1
    assert lines[-1].startswith('"Partial: the fetch of this dataset stopped at its bound ""time""')
    for shape in ({"sort": ["-balance"]}, {"group_by": "branch"}, {"totals": True}):
        out = await _csv(_ds(handle, **shape))
        assert out["ok"] is False and '"format": "spreadsheet"' in out["error"], out


@pytest.mark.parametrize("sheets", [
    [{"source": {"type": "rows", "rows": [{"a": 1}]}}],
    [{"source": {"type": "dataset", "dataset": "dset_" + "0" * 32}}] * 2,
])
async def test_data2e_a_csv_takes_one_dataset_sheet_only(dset, sheets) -> None:
    await _attach(dset)
    out = await _csv({"sheets": sheets})
    assert out["ok"] is False and "one sheet" in out["error"], out
    assert _files(dset, ".csv") == []


async def test_data2e_a_csv_on_whatsapp_says_not_yet(dset) -> None:
    with wui.whatsapp_run("orchestrator"):
        out = await _csv(_ds("dset_" + "0" * 32))
    assert out["ok"] is False and "WhatsApp yet" in out["error"]
    with pytest.raises(documents.DocumentError, match="CSV file cannot be sent on WhatsApp"):
        documents.prepare({"format": "csv", "title": "T"})


def test_data2e_the_tool_words_name_the_dataset_source_and_csv() -> None:
    from acb_skills.skill_families import tool_json_schema

    desc = " ".join(tool_json_schema(documents.make_document)["function"]["description"].split())
    assert '{"type": "dataset", "dataset": "dset_..."}' in desc
    assert '"format": "csv"' in desc and '"partial"' in desc
    # The words say the measured cap, never the stored one.
    assert "100,000 from a dataset" in desc
