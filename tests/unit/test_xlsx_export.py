"""The gateway's one XLSX writer (DOC-6, ``chat_parity.md`` §DOC).

``gateway.xlsx_export`` guards each cell and shapes each sheet. Two fences:

* **The cell rule has one answer.** The sandbox data engine
  (``orchestrator/sandbox/data_engine.py::_xlsx_value``) cannot be imported by
  the gateway, so the gateway holds a copy. :func:`test_the_two_cell_rules_agree`
  feeds the same values to both and fails when they differ (R7).
* **No cell is a formula.** A string that starts as a formula is a string cell
  with Excel's quote prefix, read back from the real file.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import io
import re
import sys
import threading
import time
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from gateway import xlsx_export as xe
from gateway.csv_export import FORMULA_LEADERS
from openpyxl import load_workbook

_ENGINE = (Path(__file__).resolve().parents[2] / "apps" / "services" / "orchestrator"
           / "sandbox" / "data_engine.py")


def _engine() -> Any:
    spec = importlib.util.spec_from_file_location("data_engine_for_xlsx", _ENGINE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


VALUES: tuple[Any, ...] = (
    None, "", "plain", "=1+1", "+91 98765 43210", "@x", "-30", "a\x00b\x07c\tz\n",
    "x" * 40_000, True, False, 0, -7, 1.5, float("nan"), float("inf"), -float("inf"),
    Decimal("12.30"), date(2026, 11, 28), datetime(2026, 11, 28, 9, 30),
    datetime(2026, 11, 28, 9, 30, tzinfo=UTC), b"\x01\x02", ["a", 1], {"k": "v"},
)


@pytest.mark.parametrize("value", VALUES, ids=range(len(VALUES)))
def test_the_two_cell_rules_agree(value: Any) -> None:
    engine = _engine()
    ours, theirs = xe.cell_value(value), engine._xlsx_value(value)
    assert type(ours) is type(theirs)
    assert ours == theirs
    assert xe.MAX_CELL_CHARS == engine.XLSX_MAX_CELL_CHARS


def _fields(*keys: str) -> list[xe.Field]:
    return [xe.Field(k, k.replace("_", " ").capitalize()) for k in keys]


def _make(spec: dict[str, Any], *tables: xe.Table) -> Any:
    built = xe.build(xe.parse_spec(spec), list(tables))
    return built, load_workbook(io.BytesIO(built.data))


def _sheet(**shape: Any) -> dict[str, Any]:
    return {"sheets": [{"source": {"type": "rows"}, **shape}]}


def _grid(sheet: Any) -> list[list[Any]]:
    return [[c.value for c in row] for row in sheet.iter_rows()]


CUSTOMERS = xe.Table(
    fields=_fields("name", "city", "revenue", "since", "phone"),
    rows=[
        {"name": "Acme", "city": "Pune", "revenue": 100.5, "since": "2024-01-05",
         "phone": "0091 1"},
        {"name": "Beta", "city": "Delhi", "revenue": 200, "since": "2023-03-01",
         "phone": "002"},
        {"name": "Core", "city": "Pune", "revenue": 50, "since": "2025-07-09", "phone": ""},
        {"name": "Dune", "city": None, "revenue": None, "since": None, "phone": None},
    ],
)


def test_a_group_gives_subtotals_and_a_total_row() -> None:
    built, book = _make(_sheet(
        name="Customers", group_by="city", totals=True,
        columns=["name", "city", "revenue"], sort=["name"]), CUSTOMERS)
    grid = _grid(book["Customers"])
    assert grid[0] == ["Name", "City", "Revenue"]
    assert [r[0] for r in grid[1:]] == [
        "Beta", "Delhi: 1 record", "Acme", "Core", "Pune: 2 records",
        "Dune", "(blank): 1 record", "Total: 4 records"]
    assert grid[5][2] == 150.5
    assert grid[-1][2] == 350.5
    assert built.rows == 4
    assert built.sheets[0]["groups"] == 3
    assert book["Customers"].freeze_panes == "A2"
    assert book["Customers"]["A9"].font.bold


def test_columns_renames_sorts_filters_and_types() -> None:
    _, book = _make(_sheet(
        columns=[{"field": "Name", "header": "Customer"},
                 {"field": "revenue", "type": "currency", "currency": "INR"}, "since", "phone"],
        where=[{"field": "city", "equals": "pune"}], sort=["-revenue"]), CUSTOMERS)
    sheet = book.worksheets[0]
    grid = _grid(sheet)
    assert grid[0] == ["Customer", "Revenue", "Since", "Phone"]
    assert [r[0] for r in grid[1:]] == ["Acme", "Core"]
    assert sheet["B2"].number_format == '"INR" #,##0.00'
    assert sheet["C2"].value.date() == date(2024, 1, 5)
    assert sheet["C2"].number_format == "yyyy-mm-dd"
    # A number stored as text stays text, so a leading zero survives.
    assert sheet["D2"].value == "0091 1"
    assert sheet.auto_filter.ref == "A1:D3"
    assert sheet.column_dimensions["A"].width >= len("Customer")


def test_with_no_columns_every_field_that_holds_a_value_shows() -> None:
    table = xe.Table(fields=_fields("name", "fax"), rows=[{"name": "A", "fax": None}])
    _, book = _make(_sheet(), table)
    assert _grid(book.worksheets[0])[0] == ["Name"]


def test_several_sheets_get_legal_distinct_names() -> None:
    spec = {"sheets": [{"name": "A/B: [x]", "source": {"type": "rows"}},
                       {"name": "A B x", "source": {"type": "rows"}},
                       {"name": "y" * 50, "source": {"type": "rows"}}]}
    table = xe.Table(fields=_fields("name"), rows=[{"name": "n"}])
    _, book = _make(spec, table, table, table)
    assert book.sheetnames == ["A B x", "A B x 2", "y" * 31]


@pytest.mark.parametrize("leader", FORMULA_LEADERS)
def test_a_formula_leader_is_a_string_with_a_quote_prefix(leader: str) -> None:
    attack = f"{leader}cmd|'/c calc'!A0"
    table = xe.Table(fields=[xe.Field("name", f"{leader}Header")], rows=[{"name": attack}])
    _, book = _make(_sheet(), table)
    sheet = book.worksheets[0]
    for cell in (sheet["A1"], sheet["A2"]):
        assert cell.data_type == "s", cell.value
        assert cell.quotePrefix is True, cell.value


def test_a_bare_number_is_not_guarded_and_numbers_stay_numbers() -> None:
    table = xe.Table(fields=_fields("n", "s"), rows=[{"n": -30, "s": "-30"}])
    _, book = _make(_sheet(), table)
    sheet = book.worksheets[0]
    assert sheet["A2"].value == -30 and sheet["A2"].data_type == "n"
    assert sheet["B2"].value == "-30" and not sheet["B2"].quotePrefix


def test_an_error_code_string_stays_a_string() -> None:
    table = xe.Table(fields=_fields("s"), rows=[{"s": "#N/A"}])
    _, book = _make(_sheet(), table)
    assert book.worksheets[0]["A2"].data_type == "s"


def test_currencies_that_differ_are_never_added() -> None:
    table = xe.Table(
        fields=_fields("name", "amount", "currency"),
        rows=[{"name": "a", "amount": 1, "currency": "INR"},
              {"name": "b", "amount": 2, "currency": "USD"}])
    _, book = _make(_sheet(columns=["name", {"field": "amount", "type": "currency"}],
                           totals=True), table)
    assert _grid(book.worksheets[0])[-1][1] == "mixed currencies"


def test_a_currency_named_as_currency_code_is_never_added_either() -> None:
    """The rows of a stored Zoho Books answer name the currency
    ``currency_code`` (``Total.currency``), not ``currency``. A total and a
    group subtotal over two of them write no sum, and a group within one
    currency keeps its sum (DATA-2e review P2). Mutation: read ``currency``
    only -> the total reads 8400 -> red."""
    table = xe.Table(
        fields=_fields("branch", "amount", "currency_code"),
        rows=[{"branch": "Pune", "amount": 100, "currency_code": "USD"},
              {"branch": "Pune", "amount": 8300, "currency_code": "INR"},
              {"branch": "Delhi", "amount": 50, "currency_code": "inr"}])
    assert xe.currency_key(table) == "currency_code"
    plan = xe.parse_spec({"sheets": [{"name": "S", "source": {"type": "stored"},
                                      "columns": ["branch", {"field": "amount",
                                                             "type": "currency"}],
                                      "group_by": "branch", "totals": True}]})[0]
    bold = [values for values, b in xe.shape(plan, table).lines if b]
    assert [line[1] for line in bold] == [50, xe.MIXED_CURRENCIES, xe.MIXED_CURRENCIES]
    # The key on the table wins over a guess, and "currency" still comes first.
    both = xe.Table(fields=_fields("amount", "currency", "currency_code"),
                    rows=[{"amount": 1, "currency": "INR", "currency_code": "USD"}])
    assert xe.currency_key(both) == "currency"
    assert xe.currency_key(xe.Table(fields=both.fields, rows=both.rows,
                                    currency_key="currency_code")) == "currency_code"
    assert xe.currency_key(xe.Table(fields=_fields("amount"), rows=[{"amount": 1}])) == ""


def test_the_cap_refuses_the_whole_file() -> None:
    table = xe.Table(fields=_fields("n"), rows=[{"n": i} for i in range(xe.MAX_EXPORT_ROWS + 1)])
    with pytest.raises(xe.SpreadsheetError, match="10001 rows match"):
        _make(_sheet(), table)


def test_the_bounds_of_one_file_are_pinned() -> None:
    """CAPS-4 (task 5431), R7. A build holds every row in memory, so each
    bound is what fits a budget of 512 MB (measured in the comment of the
    constant). A stored source gets 200,000 rows. A CRM or a Projects
    source keeps 10,000 until a measured streaming read raises it. Mutation:
    raise a value with no new measurement, and this test turns red."""
    assert xe.MAX_EXPORT_ROWS == 10_000
    assert xe.MAX_STORED_ROWS == 200_000
    assert xe.MAX_EXPORT_CELLS == 2_000_000
    assert xe.MAX_BUSY_EXPORTS == 2
    assert xe.LARGE_EXPORT_ROWS == 20_000
    assert xe.LARGE_EXPORT_CELLS == 200_000


def test_a_stored_build_takes_its_own_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(xe, "MAX_EXPORT_ROWS", 3)
    table = xe.Table(fields=_fields("n"), rows=[{"n": i} for i in range(5)])
    with pytest.raises(xe.SpreadsheetError, match="cap is 3 rows"):
        xe.build([xe.parse_spec(_sheet())[0]], [table])
    assert xe.build([xe.parse_spec(_sheet())[0]], [table], max_rows=5).rows == 5


@contextlib.contextmanager
def held_slots(n: int):
    """Hold *n* slots of a large build, as running builds do."""
    taken = [xe._BUSY.acquire(blocking=False) for _ in range(n)]
    assert all(taken)
    try:
        yield
    finally:
        for _ in taken:
            xe._BUSY.release()


def _free_slots() -> int:
    got = 0
    while xe._BUSY.acquire(blocking=False):
        got += 1
    for _ in range(got):
        xe._BUSY.release()
    return got


async def test_a_third_large_build_is_refused_at_once_and_slots_free_after_an_error() -> None:
    """Mutation: drop the release of a failed build, and the last check of
    the free slots turns red."""
    with held_slots(2), pytest.raises(xe.SpreadsheetError,
                                      match=f"^{re.escape(xe.BUSY_TEXT)}$"):
        await xe.run_in_slot(True, lambda: None)

    def fail() -> None:
        raise RuntimeError("the build failed")

    with pytest.raises(RuntimeError):
        await xe.run_in_slot(True, fail)
    assert _free_slots() == xe.MAX_BUSY_EXPORTS


async def test_a_small_build_takes_no_slot() -> None:
    """Mutation: take a slot for every build, and this turns red."""
    with held_slots(2):
        assert await xe.run_in_slot(False, lambda: 7) == 7


async def test_a_cancelled_await_keeps_the_slot_until_the_thread_ends() -> None:
    """A turn deadline or a stop cancels the await, but the thread still
    builds. Mutation: free the slot in a finally of the await (as the old
    ``export_slot`` did), and the busy checks turn red."""
    gate = threading.Event()
    tasks = [asyncio.create_task(xe.run_in_slot(True, gate.wait, 5)) for _ in range(2)]
    await asyncio.sleep(0.05)
    for task in tasks:
        task.cancel()
    for task in tasks:
        with pytest.raises(asyncio.CancelledError):
            await task
    for _ in range(2):
        with pytest.raises(xe.SpreadsheetError, match=re.escape(xe.BUSY_TEXT)):
            await xe.run_in_slot(True, lambda: None)
    gate.set()
    deadline = time.monotonic() + 2
    while _free_slots() < xe.MAX_BUSY_EXPORTS and time.monotonic() < deadline:
        await asyncio.sleep(0.01)
    assert _free_slots() == xe.MAX_BUSY_EXPORTS


def test_is_large_reads_rows_and_cells() -> None:
    def table(rows: int, cols: int) -> xe.Table:
        return xe.Table(fields=_fields(*[f"c{i}" for i in range(cols)]),
                        rows=[{}] * rows)

    assert not xe.is_large([table(50, 5)])
    assert xe.is_large([table(xe.LARGE_EXPORT_ROWS + 1, 1)])
    assert xe.is_large([table(10_001, 20)])  # 200,020 cells


def test_the_crm_route_and_the_writer_share_one_cap() -> None:
    """Two constants hold the CRM cap: the CRM read and the workbook route.
    Mutation: change one only, and this turns red."""
    from gateway.routes.crm import export as crm_export

    assert crm_export.MAX_EXPORT_ROWS == xe.MAX_EXPORT_ROWS


def test_the_cell_bound_refuses_a_wide_file(monkeypatch: pytest.MonkeyPatch) -> None:
    # Mutation: drop the cell check of build, and a wide file passes.
    monkeypatch.setattr(xe, "MAX_EXPORT_CELLS", 30)
    table = xe.Table(fields=_fields("a", "b", "c", "d"), rows=[{"a": i} for i in range(8)])
    with pytest.raises(xe.SpreadsheetError, match="32 cells, and the export cap is 30 cells"):
        _make(_sheet(), table)


def test_check_size_names_the_bound_that_binds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(xe, "MAX_EXPORT_CELLS", 100)
    xe.check_size(10, 10)
    with pytest.raises(xe.SpreadsheetError, match="110 cells"):
        xe.check_size(11, 10)
    with pytest.raises(xe.SpreadsheetError, match="10001 rows match"):
        xe.check_size(xe.MAX_EXPORT_ROWS + 1, 0)


def test_two_thousand_rows_work() -> None:
    table = xe.Table(fields=_fields("n"), rows=[{"n": i} for i in range(2000)])
    built, book = _make(_sheet(totals=True), table)
    assert built.rows == 2000
    assert book.worksheets[0].max_row == 2002


def test_no_rows_gives_a_header_and_a_zero_count() -> None:
    built, book = _make(_sheet(columns=["name"]), xe.Table(fields=_fields("name"), rows=[]))
    assert built.rows == 0 and _grid(book.worksheets[0]) == [["Name"]]


@pytest.mark.parametrize(("shape", "says"), [
    ({"columns": ["nope"]}, 'no field "nope". The fields of this source are: name, city'),
    ({"group_by": "nope"}, 'no field "nope"'),
    ({"totals": ["name"]}, "is not a number"),
    ({"pivot": True}, "unknown keys: pivot"),
    ({"columns": [{"field": "name", "type": "money"}]}, "type must be one of"),
    ({"where": [{"field": "name", "like": "a"}]}, "exactly one of"),
])
def test_a_bad_shape_says_what_to_fix(shape: dict[str, Any], says: str) -> None:
    with pytest.raises(xe.SpreadsheetError) as caught:
        _make(_sheet(**shape), CUSTOMERS)
    assert says in str(caught.value)


def test_a_route_refuses_a_source_of_another_type() -> None:
    with pytest.raises(xe.SpreadsheetError, match='type "crm" only'):
        xe.parse_query_spec('{"sheets":[{"source":{"type":"tasks"}}]}', "crm")


def test_a_filter_the_source_does_not_know_is_refused() -> None:
    (plan,) = xe.parse_spec({"sheets": [{"source": {"type": "crm", "city": "Pune"}}]})
    with pytest.raises(xe.SpreadsheetError, match="has no filter city"):
        xe.source_args(plan, frozenset({"q"}))


def test_the_summary_header_is_short_ascii() -> None:
    built = xe.Built(b"", [{"sheet": "क", "rows": 1, "columns": ["क" * 200] * 100,
                            "groups": 0}] * 10, 10)
    header = xe.summary_header(built)
    assert header.isascii() and len(header) <= 8000


def test_totals_never_add_a_task_number() -> None:
    table = xe.Table(fields=_fields("number", "estimate"),
                     rows=[{"number": 7, "estimate": 30}, {"number": 9, "estimate": 60}])
    _, book = _make(_sheet(totals=True), table)
    assert _grid(book.worksheets[0])[-1] == ["Total: 2 records", 90]


def test_a_huge_number_text_and_an_old_date_stay_text() -> None:
    table = xe.Table(fields=_fields("n", "d"),
                     rows=[{"n": "1e999999999", "d": "1850-01-02"}])
    _, book = _make(_sheet(columns=[{"field": "n", "type": "number"},
                                    {"field": "d", "type": "date"}]), table)
    assert _grid(book.worksheets[0])[1] == ["1e999999999", "1850-01-02"]


def test_the_group_and_total_rows_use_the_noun_of_the_source() -> None:
    """metorite-78, preview of 2026-11-28: "4 customers", not "4 records"."""
    table = xe.Table(fields=_fields("name", "city"), noun=("customer", "customers"),
                     rows=[{"name": "A", "city": "Pune"}, {"name": "B", "city": "Pune"},
                           {"name": "C", "city": "Goa"}])
    _, book = _make(_sheet(group_by="city", totals=True), table)
    labels = [r[0] for r in _grid(book.worksheets[0]) if r[0] and ":" in str(r[0])]
    assert labels == ["Goa: 1 customer", "Pune: 2 customers", "Total: 3 customers"]


# ── DATA-2e: a slot held over the read, the dataset types and the note ──────


async def test_a_held_slot_counts_the_read_and_the_build_as_one() -> None:
    """``held_slot`` takes the slot BEFORE a large read, and ``run_in_slot``
    takes it over, so the build takes no second slot. Mutation: let
    ``run_in_slot`` take a slot of its own -> BUSY with one held -> red."""
    async with xe.held_slot(True) as held:
        assert held is not None and _free_slots() == xe.MAX_BUSY_EXPORTS - 1
        with held_slots(1):
            # Both slots are taken, and the build of the held read still runs.
            assert await xe.run_in_slot(True, lambda: 5, held=held) == 5
    assert _free_slots() == xe.MAX_BUSY_EXPORTS


async def test_a_held_slot_frees_on_a_refusal_and_never_twice() -> None:
    """A read that is refused frees its slot at the end of the block, and a
    slot that the build thread freed is not freed again. Mutation: drop the
    ``handed`` check -> the semaphore is released twice -> ValueError."""
    with pytest.raises(ValueError, match="not found"):
        async with xe.held_slot(True):
            raise ValueError("Dataset not found.")
    assert _free_slots() == xe.MAX_BUSY_EXPORTS
    async with xe.held_slot(True) as held:
        await xe.run_in_slot(True, lambda: None, held=held)
    assert _free_slots() == xe.MAX_BUSY_EXPORTS
    with held_slots(2), pytest.raises(xe.SpreadsheetError, match=re.escape(xe.BUSY_TEXT)):
        async with xe.held_slot(True):
            pass
    async with xe.held_slot(False) as none:
        assert none is None and _free_slots() == xe.MAX_BUSY_EXPORTS


def test_a_type_of_the_source_is_the_default_and_a_column_type_wins() -> None:
    table = xe.Table(fields=_fields("a", "b"), rows=[{"a": "7", "b": "8"}],
                     types={"a": "number", "b": "number"})
    plan = xe.parse_spec({"sheets": [{"source": {"type": "dataset"},
                                      "columns": ["a", {"field": "b", "type": "text"}]}]})[0]
    part = xe.shape(plan, table)
    assert part.types == ["number", "text"] and part.lines[0][0] == [7, "8"]


def test_a_note_is_the_last_line_of_its_sheet_and_is_guarded() -> None:
    table = xe.Table(fields=_fields("n"), rows=[{"n": 1}], note="=cut at a bound")
    built = xe.build([xe.parse_spec(_sheet())[0]], [table])
    sheet = load_workbook(io.BytesIO(built.data)).worksheets[0]
    last = list(sheet.iter_rows())[-1][0]
    assert last.value == "=cut at a bound" and last.data_type == "s" and last.quotePrefix
    assert last.font.b and built.rows == 1


# ── Task 5523: the shared writer never adds two currencies ─────────────────

_MIXED = xe.Table(
    fields=_fields("name", "balance", "total", "qty", "currency_code"),
    rows=[{"name": "a", "balance": 100, "total": 100, "qty": 2, "currency_code": "USD"},
          {"name": "b", "balance": 8300, "total": 8300, "qty": 3, "currency_code": "INR"}])


def _shape(table: xe.Table, **sheet: Any) -> Any:
    plan = xe.parse_spec({"sheets": [{"name": "S", "source": {"type": "stored"},
                                      **sheet}]})[0]
    return xe.shape(plan, table)


def test_5523_a_column_that_names_its_currency_still_checks_the_rows() -> None:
    """A spec column ``currency: INR`` over USD and INR rows writes no sum and
    no INR format. Over INR rows only, it keeps both. Mutation: skip the check
    when the column names a code (the old ``not column.currency``) -> the
    total reads 8400 -> red."""
    named = ["name", {"field": "balance", "type": "currency", "currency": "INR"}]
    shaped = _shape(_MIXED, columns=named, totals=True)
    assert shaped.lines[-1][0][1] == xe.MIXED_CURRENCIES
    assert shaped.currencies[1] == "", shaped.currencies
    inr = xe.Table(fields=_MIXED.fields,
                   rows=[{**r, "currency_code": "INR"} for r in _MIXED.rows])
    shaped = _shape(inr, columns=named, totals=True)
    assert shaped.lines[-1][0][1] == 8400
    assert shaped.currencies[1] == "INR"
    # Rows of one other code: the sum is right, and it is not called INR.
    usd = xe.Table(fields=_MIXED.fields,
                   rows=[{**r, "currency_code": "USD"} for r in _MIXED.rows])
    shaped = _shape(usd, columns=named, totals=True)
    assert shaped.lines[-1][0][1] == 8400 and shaped.currencies[1] == ""


def test_5523_a_number_column_of_a_guessed_type_is_never_added_across_currencies() -> None:
    """A ``stored`` or ``rows`` money field has no column type, so it infers
    as a number. Its total over USD and INR rows writes no sum (verifier
    finding, MEDIUM). A column "type" of the spec keeps a sum of counts.
    Mutation: drop ``i in guessed`` -> the total reads 8400 -> red."""
    shaped = _shape(_MIXED, columns=["name", "total", "qty"], totals=True)
    assert shaped.types[1:] == ["integer", "integer"], shaped.types
    assert shaped.lines[-1][0][1:] == [xe.MIXED_CURRENCIES, xe.MIXED_CURRENCIES]
    typed = _shape(_MIXED, columns=["name", "total", {"field": "qty", "type": "integer"}],
                   totals=True)
    assert typed.lines[-1][0][1:] == [xe.MIXED_CURRENCIES, 5]
    # A group by the currency gives one sum for each currency.
    grouped = _shape(_MIXED, columns=["currency_code", "total"], group_by="currency_code",
                     totals=["total"])
    sums = [values[1] for values, bold in grouped.lines if bold]
    assert sums == [8300, 100, xe.MIXED_CURRENCIES], sums
    # One currency: the guessed column still sums.
    one = xe.Table(fields=_MIXED.fields,
                   rows=[{**r, "currency_code": "INR"} for r in _MIXED.rows])
    assert _shape(one, columns=["name", "total"], totals=True).lines[-1][0][1] == 8400
    # No currency key in the rows: no change for a plain table.
    plain = _shape(CUSTOMERS, columns=["name", "revenue"], totals=True)
    assert plain.lines[-1][0][1] == 350.5


def test_5523_a_blank_code_is_unknown_so_the_mix_is_not_called_by_the_other_code() -> None:
    """A row with no code beside INR rows keeps the sum, and the column gets
    no INR format, because the blank code is unknown. Mutation: take the code
    from ``_codes`` alone -> the format reads INR -> red."""
    rows = [{"name": "a", "balance": 100, "currency_code": None},
            {"name": "b", "balance": 8300, "currency_code": "INR"}]
    table = xe.Table(fields=_fields("name", "balance", "currency_code"), rows=rows)
    shaped = _shape(table, columns=["name", {"field": "balance", "type": "currency"}],
                    totals=True)
    assert shaped.lines[-1][0][1] == 8400
    assert shaped.currencies[1] == "", shaped.currencies
    full = xe.Table(fields=table.fields, rows=[{**r, "currency_code": "INR"} for r in rows])
    assert _shape(full, columns=["name", {"field": "balance", "type": "currency"}],
                  totals=True).currencies[1] == "INR"


def test_5523_every_template_currency_field_is_a_key_the_writer_reads() -> None:
    """The writer finds the currency of a row by :data:`xlsx_export.CURRENCY_KEYS`.
    A built-in template whose ``Total.currency`` or ``Summary.currency`` had
    another name would sum two currencies with no warning. Mutation: remove
    ``currency_code`` from the keys -> red."""
    from gateway.connections.api import TEMPLATES

    named: set[str] = set()
    for tpl in TEMPLATES.values():
        for op in tpl.operations:
            for part in (getattr(op, "total", None), getattr(op, "summary", None)):
                if part is not None and getattr(part, "currency", ""):
                    named.add(part.currency)
    assert named, "no template names a currency field, so the fence reads nothing"
    assert named <= set(xe.CURRENCY_KEYS), named - set(xe.CURRENCY_KEYS)
