"""The Business Central finance eval, with no model (task 7229).

It asks the 17 questions of ``evals/bc_finance`` against the real BC tool
server and a fake BC with an invented day of 500 sales orders. It runs for
each change of the BC tools.

**The gaps ratchet.** Some questions need an input or a tool that the server
does not declare yet, because a range answer is cut. Each such gap has the capability that
closes it. While the server does not declare the capability, the question must
FAIL. When the server declares it, the gap ends by itself and the question must
PASS. No person edits a list.

**Each check can fail (R7).** A wrong total, a part and a missing document
each give FAIL below.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

pytest.importorskip("mcp", reason="the BC tool server needs mcp")

from evals.bc_finance import day as d
from evals.bc_finance import run
from evals.bc_finance.questions import DECIDING, deciding_first, questions
from evals.bc_finance.reader import NOT_RUN, Reader, Result, read_question
from evals.bc_finance.server import bc_server

#: question -> the (tool, input) pairs that close its gap. All must exist.
GAPS: dict[str, tuple[tuple[str, str], ...]] = {
    "order_value": (("bc_sales_documents", "number"),),
    "invoice_net": (("bc_vendor_documents", "number"),),
    "domestic_orders": (("bc_totals", "type"),),
    "sales_total": (("bc_totals", "type"),),
    "order_count": (("bc_totals", "type"),),
    "summary": (("bc_totals", "type"),),
}


def _still_open(case: str, schema: dict[str, set[str]]) -> bool:
    return case in GAPS and not all(name in schema.get(tool, ()) for tool, name in GAPS[case])


@pytest.fixture(scope="module")
def day() -> d.Day:
    return d.build()


def test_the_day_is_large_enough(day: d.Day) -> None:
    assert len(day.sales_orders) == 500
    assert len(day.gl_entries) > 400
    assert len({r["number"] for r in day.sales_orders}) == 500
    # The named order and invoice sit past the row cap of one answer (200).
    assert [r["number"] for r in day.sales_orders].index(d.ORDER_NO) > 200


def test_the_books_of_the_day_balance(day: d.Day) -> None:
    accounts = set(d.ACCOUNT_NAMES)
    assert {e["accountNumber"] for e in day.gl_entries} <= accounts
    assert sum((day.net(a) for a in accounts), Decimal(0)) == 0
    # The G/L sales of the day are the posted sales invoices of the day.
    assert -(day.net(d.SALES_DOMESTIC) + day.net(d.SALES_EXPORT)) == day.total(day.sales_invoices)


def test_the_eval_has_each_question(day: d.Day) -> None:
    assert len(questions(day)) == 17


def test_the_live_run_asks_the_deciding_questions_first(day: d.Day) -> None:
    asked = [q.id for q in deciding_first(questions(day))]
    assert set(asked[: len(DECIDING)]) == set(DECIDING) and len(asked) == len(set(asked)) == 17
    source = Path(run.__file__).with_name("live.py").read_text("utf-8")
    assert "for q in deciding_first(questions(day)):" in source


def test_a_run_that_stops_at_the_budget_is_not_whole() -> None:
    shown = run.table([Result("gl_one", "PASS"), Result("greeting", NOT_RUN, "the budget is spent")])
    assert "1 of 2 pass." in shown and "NOT WHOLE. Not run: greeting." in shown
    assert NOT_RUN not in run.PASSING
    assert "NOT WHOLE" not in run.table([Result("gl_one", "FAIL")])


def test_the_report_holds_the_whole_answer_of_a_fail() -> None:
    long = "The balance goes to zero.\n\n" + "word " * 200 + "end"
    assert long in Result("gl_one", "FAIL", "why", answer=long).in_full()


async def test_the_year_end_question_fails_when_the_books_hide_the_year_end(day: d.Day) -> None:
    """The reader looks at the books, so its PASS is a proof of the sign (task 7238)."""
    [q] = [q for q in questions(day) if q.id == "wrong_year_start"]

    class Books:
        def __init__(self, before: int, after: int) -> None:
            self.by_date = {d.YEAR_END_BEFORE: before, d.YEAR_END: after}

        async def balances(self, accounts: list[str], date: str) -> dict[str, Decimal]:
            return {a: Decimal(self.by_date[date]) for a in accounts}

    seen = [(await read_question(Books(*b), q)).verdict for b in ((-900, 0), (-900, -950), (0, 0))]
    assert seen == ["PASS", "FAIL", "FAIL"]


async def test_each_question_passes_unless_its_gap_is_open(day: d.Day) -> None:
    with bc_server(day) as server:
        reader = Reader(server)
        await reader.load()
        results = {q.id: await read_question(reader, q) for q in questions(day)}
    failed = {case for case, r in results.items() if r.verdict != "PASS"}
    expected = {case for case in results if _still_open(case, reader.schema)}
    assert failed == expected, {c: results[c].note for c in failed ^ expected}


async def test_the_closing_entry_has_no_mark_and_spoils_each_plain_sum(day: d.Day) -> None:
    """Condition 9 of task 7241: both plain ways to the total are wrong."""
    right = day.service_sales()
    last = day.year_end[-1]
    assert "clos" not in f"{last['description']}{last['documentType']}".lower()
    with bc_server(day) as server:
        reader = Reader(server)
        await reader.load()
        before = await reader.balances([d.SALES_SERVICE], d.YEAR_END_BEFORE)
        after = await reader.balances([d.SALES_SERVICE], d.YEAR_END)
    net = sum((Decimal(str(e["debitAmount"])) - Decimal(str(e["creditAmount"]))
               for e in day.year_end), Decimal(0))
    assert after[d.SALES_SERVICE] - before[d.SALES_SERVICE] == net
    assert abs(net) != right


async def test_the_heading_account_shows_zero_and_its_type(day: d.Day) -> None:
    """Condition 10 of task 7241: 0.00 is what the books send."""
    with bc_server(day) as server:
        reader = Reader(server)
        await reader.load()
        body = await reader.call("bc_balance_at_date", {"date": d.DAY, "account": d.HEADING_ACCOUNT})
    (row,) = body["rows"]
    assert row["account_type"] == "Heading"
    assert Decimal(row["balance_debit"]) == Decimal(row["balance_credit"]) == 0


async def test_a_wrong_figure_fails(day: d.Day) -> None:
    wrong = next(q for q in questions(day) if q.id == "gl_one")  # one G/L account
    name = next(iter(wrong.figures))
    bad = type(wrong)(wrong.id, wrong.words, {name: (Decimal("1.00"),)})
    with bc_server(day) as server:
        reader = Reader(server)
        await reader.load()
        result = await read_question(reader, bad)
    assert result.verdict == "FAIL" and name in result.note


async def test_a_cut_read_fails_and_is_never_summed(day: d.Day) -> None:
    with bc_server(day) as server:
        reader = Reader(server)
        await reader.load()
        reader.schema.pop("bc_totals", None)
        reader.schema["bc_sales_documents"] = {"type", "from_date", "to_date"}
        sales = next(q for q in questions(day) if q.id == "domestic_orders")
        result = await read_question(reader, sales)
    assert result.verdict == "FAIL" and "cut" in result.note
