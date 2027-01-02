"""The Business Central finance eval, with no model (task 7229).

It asks the 20 questions of ``evals/bc_finance`` against the real BC tool
server and a fake BC with an invented day of 500 sales orders. It runs for
each change of the BC tools.

**No gap is open.** Connector 0.2.0 has each input and tool that the questions need, so
each question must pass.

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
    assert len(questions(day)) == 20


def test_the_live_run_asks_the_deciding_questions_first(day: d.Day) -> None:
    asked = [q.id for q in deciding_first(questions(day))]
    assert set(asked[: len(DECIDING)]) == set(DECIDING) and len(asked) == len(set(asked)) == 20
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


async def test_each_question_passes(day: d.Day) -> None:
    with bc_server(day) as server:
        reader = Reader(server)
        await reader.load()
        results = {q.id: await read_question(reader, q) for q in questions(day)}
    assert {c: r.note for c, r in results.items() if r.verdict != "PASS"} == {}


def test_each_wrong_way_to_the_net_purchases_gives_another_figure(day: d.Day) -> None:
    """Task 7322: one canceled invoice, the credit memo that cancels it, and drafts."""
    bought, back = day.returns_invoices, day.credit_memos
    statuses = [r["status"] for r in bought]
    assert statuses.count("Canceled") == statuses.count("Draft") == 1
    for tax in (False, True):
        right = day.net_purchases(tax)
        # The canceled pair adds up to zero, so a sum with no part of it is the same.
        kept = [r for r in bought if r["status"] in ("Open", "Paid")]
        real = [r for r in back if r["status"] in ("Open", "Paid")]
        assert right == day.total(kept, tax) - day.total(real, tax)
        wrong = {
            "no credit memo": day.total([r for r in bought if r["status"] != "Draft"], tax),
            "each draft": day.total(bought, tax) - day.total(back, tax),
            "the canceled invoice only is left out": day.total(kept, tax) - day.total(
                [r for r in back if r["status"] != "Draft"], tax),
        }
        for way, value in wrong.items():
            assert abs(value - right) > 1, way


def test_the_invoiced_orders_are_there_as_invoices_only(day: d.Day) -> None:
    assert len(day.open_orders) == 6 and len(day.order_invoices) == 3
    assert not {r["number"] for r in day.order_invoices} & {r["number"] for r in day.open_orders}


async def test_the_busy_first_day_does_not_fit_in_one_answer(day: d.Day) -> None:
    """Task 7322: each short way gives another figure: the first page, the last balance
    alone, and the change after the first day."""
    right = day.spares_sales()
    args = {"accounts": [d.SALES_SPARES], "from_date": d.YEAR_START, "to_date": d.YEAR_START}
    with bc_server(day) as server:
        reader = Reader(server)
        await reader.load()
        page = await reader.call("bc_gl_entries", args)
        every = await reader.rows("bc_gl_entries", args)
        first, last = [(await reader.balances([d.SALES_SPARES], date))[d.SALES_SPARES]
                       for date in (d.YEAR_START, d.DAY)]
    assert page["more"] and len(page["rows"]) < len(every) == d.SPARES_ENTRIES
    later = first - last
    assert sum(Decimal(r["credit"]) for r in every) + later == right
    assert abs(sum(Decimal(r["credit"]) for r in page["rows"]) + later - right) > 1
    assert abs(later - right) > 1
    assert abs(-last - right) > 1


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
