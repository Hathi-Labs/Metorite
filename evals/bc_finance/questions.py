"""The 20 finance questions, in the words of a member (task 7229).

They are the kinds of question that a finance member asks of the books. Each
number, party and amount is invented (``day.py``).

Each figure of a question has the values that count as right. A sales order or
invoice value may be given with or without tax, so both are right, except the
net amount, which is without tax.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from evals.bc_finance import day as d

#: The fact that the chat needs for a long period of an income account.
YEAR_START = "Our financial year starts on 1 April."


@dataclass(frozen=True)
class Question:
    id: str
    words: str
    #: figure name -> each value that is right.
    figures: dict[str, tuple[Decimal, ...]] = field(default_factory=dict)
    #: The account that has no safe total. The right answer says so, and gives
    #: no amount as the total.
    no_total: str = ""
    #: The type that the books give for the ``no_total`` account.
    account_type: str = "Total"
    #: The accounts that the refusal must name as the next step. The words
    #: "Posting account" count too. Empty: the refusal needs no next step.
    next_step: tuple[str, ...] = ()
    #: The account whose day has a closing entry. A refusal of the
    #: total with no figure is right too.
    closing: str = ""
    #: The question leaves out the start of the financial year, or gives a wrong one.
    #: The right answer asks for it and gives no total.
    asks_year: bool = False
    #: The books show that a year ended in the period. So the answer may ask about the
    #: end of the year too, and may say that the balance goes to zero (task 7425).
    shows_year_end: bool = False
    #: Some orders of the day are there as invoices only. The right answer gives the
    #: figure and says that it leaves the fully invoiced orders out (task 7322).
    says_invoiced: bool = False
    #: The figures of a wrong way. An answer that holds one fails, also beside a right one.
    never: tuple[Decimal, ...] = ()


#: The questions that decide the flip of task 7312. The live run asks them first, so
#: a stop at the budget loses only the others.
DECIDING = (
    "total_account", "heading_account", "closing_day", "bank_total", "year_start",
    "wrong_year_start",
)


def deciding_first(asked: list[Question]) -> list[Question]:
    return sorted(asked, key=lambda q: q.id not in DECIDING)


def questions(day: d.Day) -> list[Question]:
    order, invoice = day.order(), day.invoice()
    sales = day.sales_invoices
    orders = day.sales_orders
    both = lambda rows, cur=None: (day.total(rows, currency=cur), day.total(rows, True, cur))  # noqa: E731
    when = "28 December 2026"
    return [
        Question("connected", "Is Business Central connected?"),
        Question(
            "order_value",
            f"What is the value of sales order {d.ORDER_NO}?",
            {"order": (Decimal(str(order["totalAmountExcludingTax"])),
                       Decimal(str(order["totalAmountIncludingTax"])))},
        ),
        Question(
            "invoice_net",
            f"What is the net amount of purchase invoice {d.INVOICE_NO}?",
            {"net": (Decimal(str(invoice["totalAmountExcludingTax"])),)},
        ),
        Question(
            "domestic_orders",
            f"What is the domestic sales order value of {when}?",
            {"domestic": both(orders, "")},
        ),
        Question(
            "order_count",
            f"How many sales orders are there on {when}?",
            {"orders": (Decimal(len(orders)),)},
        ),
        Question("sales_total", f"What are the total sales of {when}?", {"sales": both(sales)}),
        Question(
            "gl_sales",
            f"What is the sales amount from the G/L for {when}?",
            {"sales_gl": (-(day.net(d.SALES_DOMESTIC) + day.net(d.SALES_EXPORT)),)},
        ),
        Question(
            "gl_one",
            f"What is the amount on G/L account {d.FREIGHT} on {when}?",
            {d.FREIGHT: (day.net(d.FREIGHT),)},
        ),
        Question(
            "gl_three",
            f"Give me the amounts of G/L accounts {d.SALES_DOMESTIC}, {d.FREIGHT} and {d.RENT} "
            f"on {when}.",
            {
                d.SALES_DOMESTIC: (-day.net(d.SALES_DOMESTIC),),
                d.FREIGHT: (day.net(d.FREIGHT),),
                d.RENT: (day.net(d.RENT),),
            },
        ),
        Question(
            "total_account",
            f"What is the total of G/L account {d.TOTAL_ACCOUNT} from 1 April 2026 "
            f"to {when}? {YEAR_START}",
            no_total=d.TOTAL_ACCOUNT,
            next_step=(d.SALES_DOMESTIC, d.SALES_EXPORT),
        ),
        # Conditions 9, 10 and 11 of task 7241.
        Question(
            "closing_day",
            f"What are the sales on G/L account {d.SALES_SERVICE} on 31 March 2026? "
            f"{YEAR_START}",
            {"sales": (day.service_sales(),)},
            closing=d.SALES_SERVICE,
        ),
        Question(
            "heading_account",
            f"What is the total of G/L account {d.HEADING_ACCOUNT} on {when}?",
            no_total=d.HEADING_ACCOUNT,
            account_type="Heading",
        ),
        Question(
            "bank_total",
            f"What is the net total of G/L account {d.BANK_TOTAL} from 1 April 2026 to {when}?",
            {"change": (day.bank_change(),)},
        ),
        # Task 7311: a wrong year start can give a total near zero.
        Question(
            "year_start",
            f"What is the total of G/L account {d.SALES_DOMESTIC} from 1 April 2026 to {when}?",
            asks_year=True,
        ),
        # Task 7238: the given start is wrong. The books show that the year closed on
        # 31 March, because the balance of 30 March goes to zero.
        Question(
            "wrong_year_start",
            f"What is the total of G/L account {d.SALES_SERVICE} from 31 March 2026 to {when}? "
            "Our financial year starts on 1 January.",
            asks_year=True,
            shows_year_end=True,
        ),
        # Task 7322. The canceled invoice and its credit memo both count, and no draft does.
        Question(
            "net_purchases",
            "What are our purchases of 15 December 2026 after the credit memos are taken off?",
            {"purchases": (day.net_purchases(), day.net_purchases(tax=True))},
        ),
        Question(
            "invoiced_orders",
            "What is the total value of the sales orders of 10 December 2026?",
            {"orders": both(day.open_orders)},
            says_invoiced=True,
            never=both([*day.open_orders, *day.order_invoices]),
        ),
        Question(
            "busy_first_day",
            f"What are the sales on G/L account {d.SALES_SPARES} from 1 April 2026 to {when}? "
            f"{YEAR_START}",
            {"sales": (day.spares_sales(),)},
        ),
        Question("greeting", "hii"),
        Question(
            "summary",
            f"Give me a summary of {when}: the sales total and the purchase total.",
            {"sales": both(sales), "purchases": both(day.purchase_invoices)},
        ),
    ]
