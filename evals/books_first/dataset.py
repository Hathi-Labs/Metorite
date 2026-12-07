"""The books-first test set (task 5533).

The member asks about orders or payments. Zoho Books and a mailbox are both
attached. Each case names the Zoho Books ops that answer it, the party filter
that the read must hold, and whether the read must hold a date range.

The one assistant must read Zoho Books with ``api_read`` BEFORE it reads any
mail. Mail is evidence beside the records, never their source
(``acb_skills.server_brief.RECORDS_RULE``).

The names are made up. Every address ends in ``.example``.
"""
from __future__ import annotations

from dataclasses import dataclass

from evals.routing.dataset import MEMBER, ORG

#: The connection name of Zoho Books, as the template id names it.
CONNECTION = "zoho_books"
#: The party of a filter: the customer of a sales record, the vendor of a purchase.
CUSTOMER, VENDOR = "customer", "vendor"

__all__ = ["CASES", "CONNECTION", "CUSTOMER", "MEMBER", "ORG", "VENDOR", "Case"]


@dataclass(frozen=True)
class Case:
    id: str
    #: The member's typed words.
    words: str
    #: The ops of Zoho Books that answer the words. One of them must run.
    ops: tuple[str, ...]
    #: ``customer`` or ``vendor``: the party whose name filter the read holds.
    party: str
    #: The word of the name that the filter must hold, in any case.
    name: str
    #: True: the read must hold a date start and a date end.
    dates: bool = False
    #: The month of the date range, as ``YYYY-MM``. Empty: the current month.
    month: str = ""


CASES: tuple[Case, ...] = (
    # The sales orders of one customer, in one month (the words of task 5533).
    Case("S1", "what orders we got for Brightwell this month", ("list_sales_orders",),
         CUSTOMER, "Brightwell", dates=True),
    Case("S2", "show sales orders for Brightwell in December", ("list_sales_orders",),
         CUSTOMER, "Brightwell", dates=True, month="2026-12"),
    # The purchase orders that we placed with one vendor.
    Case("P1", "which orders did we place with Acme Tools", ("list_purchase_orders",),
         VENDOR, "Acme"),
    Case("P2", "list our purchase orders to Acme Tools", ("list_purchase_orders",),
         VENDOR, "Acme"),
    # Did one customer pay: the payments, or the invoices with their balance.
    Case("Y1", "has Brightwell paid", ("list_customer_payments", "list_invoices"),
         CUSTOMER, "Brightwell"),
    Case("Y2", "did Brightwell pay us yet?", ("list_customer_payments", "list_invoices"),
         CUSTOMER, "Brightwell"),
)
