"""One invented day of a Business Central company (task 7229).

All numbers, parties and amounts are invented. No row comes from a customer.
The day is built with a fixed seed, so each run has the same books:

- 500 sales orders, most in local currency and some export orders in USD,
- 230 posted sales invoices and 120 purchase invoices,
- more than 400 G/L entries that match the sales invoices and some costs,
- a trial balance on the day before and on the day,
- the last day of the financial year for one sales account, with its closing entry.

``install(fake)`` puts the rows into the fake BC server (``bc_fake_server``).
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

SEED = 7229
DAY = "2026-12-28"
BEFORE = "2026-12-27"
COMPANY = "SYNTHETIC Trading Ltd"

ORDERS = 500
EXPORT_ORDERS = 40
SALES_INVOICES = 230
PURCHASE_INVOICES = 120

SALES_DOMESTIC, SALES_EXPORT = "40100", "40200"
RECEIVABLES, BANK, RENT, FREIGHT, REPAIRS = "13100", "20100", "61100", "62300", "64100"
#: The order and the invoice that the questions name. Each sits near the end of
#: its list, past the row cap of one tool answer.
ORDER_NO = "SO-104377"
INVOICE_NO = "PI-55210"

#: A Total account: the books add it up, and no entry is on it. A question about
#: it over the first day of a financial year has no safe total (task 7241).
TOTAL_ACCOUNT, TOTAL_NAME = "49999", "SYNTHETIC Total Sales"
#: Conditions 9 to 11 of task 7241. A sales account with a closing entry whose
#: text does not say "closing", on the last day of a financial year. A Heading
#: account, for which the books send 0.00. A Total account of the bank, which
#: the end of a year does not reset, so its total is safe.
SALES_SERVICE, SERVICE_NAME = "40300", "SYNTHETIC Sales Service"
HEADING_ACCOUNT, HEADING_NAME = "40000", "SYNTHETIC Sales"
BANK_TOTAL, BANK_TOTAL_NAME = "29999", "SYNTHETIC Total Bank Balances"
YEAR_END_BEFORE, YEAR_END = "2026-03-30", "2026-03-31"
#: Each account of these books. An answer may name them, and they are no amounts.
ALL_ACCOUNTS = (
    SALES_DOMESTIC, SALES_EXPORT, SALES_SERVICE, HEADING_ACCOUNT, TOTAL_ACCOUNT,
    RECEIVABLES, BANK, BANK_TOTAL, RENT, FREIGHT, REPAIRS,
)
CENT = Decimal("0.01")
ACCOUNT_NAMES = {
    SALES_DOMESTIC: "SYNTHETIC Sales Domestic",
    SALES_EXPORT: "SYNTHETIC Sales Export",
    RECEIVABLES: "SYNTHETIC Receivables",
    BANK: "SYNTHETIC Bank",
    RENT: "SYNTHETIC Rent",
    FREIGHT: "SYNTHETIC Freight",
    REPAIRS: "SYNTHETIC Repairs",
}


def _amount(rng: random.Random, low: int, high: int) -> Decimal:
    return (Decimal(rng.randint(low * 100, high * 100)) / 100).quantize(CENT)


def _tax(net: Decimal) -> Decimal:
    return (net * Decimal("1.18")).quantize(CENT)


def _num(value: Decimal) -> float:
    return float(value)


@dataclass
class Day:
    """The rows of the day, and the exact totals that the questions ask."""

    sales_orders: list[dict[str, Any]] = field(default_factory=list)
    sales_invoices: list[dict[str, Any]] = field(default_factory=list)
    purchase_invoices: list[dict[str, Any]] = field(default_factory=list)
    gl_entries: list[dict[str, Any]] = field(default_factory=list)
    #: account -> (balance before the day, balance on the day), debit positive.
    balances: dict[str, tuple[Decimal, Decimal]] = field(default_factory=dict)
    #: The entries of SALES_SERVICE on YEAR_END. The last one closes the year.
    year_end: list[dict[str, Any]] = field(default_factory=list)
    #: The balance of SALES_SERVICE before YEAR_END. On YEAR_END it is zero.
    service_before: Decimal = Decimal(0)
    #: The balance of BANK_TOTAL on YEAR_END.
    bank_before: Decimal = Decimal(0)

    def service_sales(self) -> Decimal:
        """The sales of SALES_SERVICE on YEAR_END, without the closing entry."""
        return sum((Decimal(str(e["creditAmount"])) for e in self.year_end), Decimal(0))

    def bank_change(self) -> Decimal:
        """The net total of BANK_TOTAL from 1 April 2026 to DAY."""
        return self.balances[BANK][1] - self.bank_before

    def total_balance(self, when: int) -> Decimal:
        """The balance of the Total account. *when*: 0 is the day before, 1 is the day."""
        return self.balances[SALES_DOMESTIC][when] + self.balances[SALES_EXPORT][when]

    # -- the totals ----------------------------------------------------------

    def order(self) -> dict[str, Any]:
        return next(r for r in self.sales_orders if r["number"] == ORDER_NO)

    def invoice(self) -> dict[str, Any]:
        return next(r for r in self.purchase_invoices if r["number"] == INVOICE_NO)

    def total(self, rows: list[dict[str, Any]], tax: bool = False, currency: str | None = None) -> Decimal:
        key = "totalAmountIncludingTax" if tax else "totalAmountExcludingTax"
        return sum(
            (Decimal(str(r[key])) for r in rows if currency is None or r["currencyCode"] == currency),
            Decimal(0),
        ).quantize(CENT)

    def net(self, account: str) -> Decimal:
        """Debit minus credit of one account on the day."""
        rows = [e for e in self.gl_entries if e["accountNumber"] == account]
        debit = sum((Decimal(str(e["debitAmount"])) for e in rows), Decimal(0))
        credit = sum((Decimal(str(e["creditAmount"])) for e in rows), Decimal(0))
        return (debit - credit).quantize(CENT)


def build() -> Day:
    rng = random.Random(SEED)
    customers = [(f"C9{n:04d}", f"SYNTHETIC Customer {n:02d}") for n in range(1, 41)]
    exporters = [(f"X9{n:04d}", f"SYNTHETIC Overseas Buyer {n:02d}") for n in range(1, 9)]
    vendors = [(f"V9{n:04d}", f"SYNTHETIC Vendor {n:02d}") for n in range(1, 16)]
    day = Day()

    export_at = set(rng.sample(range(ORDERS - 20), EXPORT_ORDERS))
    for n in range(ORDERS):
        export = n in export_at
        who = rng.choice(exporters if export else customers)
        net = _amount(rng, 200, 4000 if export else 90000)
        number = ORDER_NO if n == ORDERS - 7 else f"SO-{101000 + n}"
        day.sales_orders.append(
            {
                "number": number, "orderDate": DAY, "customerNumber": who[0],
                "customerName": who[1], "status": rng.choice(["Open", "Released"]),
                "totalAmountExcludingTax": _num(net),
                "totalAmountIncludingTax": _num(net if export else _tax(net)),
                "currencyCode": "USD" if export else "",
            }
        )

    for n in range(SALES_INVOICES):
        export = n % 9 == 0
        who = rng.choice(exporters if export else customers)
        net = _amount(rng, 500, 60000)
        number = f"SI-{70000 + n}"
        day.sales_invoices.append(
            {
                "number": number, "invoiceDate": DAY, "customerNumber": who[0],
                "customerName": who[1], "status": "Open",
                "totalAmountExcludingTax": _num(net),
                "totalAmountIncludingTax": _num(net if export else _tax(net)),
                "currencyCode": "", "dueDate": "2027-01-27",
                "remainingAmount": _num(net if export else _tax(net)),
            }
        )

    for n in range(PURCHASE_INVOICES):
        who = rng.choice(vendors)
        net = _amount(rng, 300, 40000)
        number = INVOICE_NO if n == PURCHASE_INVOICES - 4 else f"PI-{54000 + n}"
        day.purchase_invoices.append(
            {
                "number": number, "invoiceDate": DAY, "vendorNumber": who[0],
                "vendorName": who[1], "status": "Open",
                "totalAmountExcludingTax": _num(net),
                "totalAmountIncludingTax": _num(_tax(net)),
                "currencyCode": "",
            }
        )

    def entry(document: str, account: str, debit: Decimal, credit: Decimal, kind: str) -> None:
        day.gl_entries.append(
            {
                "entryNumber": 900000 + len(day.gl_entries), "postingDate": DAY,
                "documentType": kind, "documentNumber": document, "accountNumber": account,
                "description": "SYNTHETIC posting", "debitAmount": _num(debit),
                "creditAmount": _num(credit),
            }
        )

    zero = Decimal(0)
    for n, inv in enumerate(day.sales_invoices):
        net = Decimal(str(inv["totalAmountExcludingTax"]))
        account = SALES_EXPORT if n % 9 == 0 else SALES_DOMESTIC
        entry(inv["number"], account, zero, net, "Invoice")
        entry(inv["number"], RECEIVABLES, net, zero, "Invoice")
    for n in range(14):
        value = _amount(rng, 100, 5000)
        entry(f"GJ-{8000 + n}", FREIGHT, value, zero, " ")
        entry(f"GJ-{8000 + n}", BANK, zero, value, " ")
    for n in range(3):
        value = _amount(rng, 10000, 30000)
        entry(f"GJ-{8100 + n}", RENT, value, zero, " ")
        entry(f"GJ-{8100 + n}", BANK, zero, value, " ")
    for n in range(12):
        value = _amount(rng, 100, 2000)
        entry(f"GJ-{8200 + n}", REPAIRS, value, zero, " ")
        entry(f"GJ-{8200 + n}", BANK, zero, value, " ")

    # The year end has its own random row, so the rows above stay the same.
    late = random.Random(SEED + 1)
    day.service_before = -_amount(late, 200000, 400000)
    day.bank_before = _amount(late, 100000, 900000)
    sold = [_amount(late, 500, 20000) for _ in range(5)]
    closing = sum(sold, Decimal(0)) - day.service_before
    for n, (debit, credit) in enumerate([*((zero, v) for v in sold), (closing, zero)]):
        last = n == len(sold)
        day.year_end.append(
            {
                "entryNumber": 800000 + n, "postingDate": YEAR_END,
                "documentType": " " if last else "Invoice",
                "documentNumber": "GJ-7900" if last else f"SI-{60000 + n}",
                "accountNumber": SALES_SERVICE,
                "description": "SYNTHETIC transfer 7900" if last else "SYNTHETIC posting",
                "debitAmount": _num(debit), "creditAmount": _num(credit),
            }
        )

    # Business Central gives each row an ``id``, and a tool may select it.
    every = [*day.sales_orders, *day.sales_invoices, *day.purchase_invoices, *day.gl_entries,
             *day.year_end]
    for n, row in enumerate(every):
        row["id"] = f"00000000-0000-4000-9000-{n:012d}"

    for account in ACCOUNT_NAMES:
        sign = -1 if account.startswith("4") else 1
        before = (_amount(rng, 100000, 900000) * sign).quantize(CENT)
        day.balances[account] = (before, before + day.net(account))
    return day


def _balance_row(account: str, value: Decimal, name: str = "", kind: str = "Posting") -> dict[str, str]:
    text = f"{abs(value):,.2f}"
    return {
        "number": account, "display": name or ACCOUNT_NAMES[account], "accountType": kind,
        "balanceAtDateDebit": text if value >= 0 else "",
        "balanceAtDateCredit": text if value < 0 else "",
    }


def install(fake: Any, day: Day) -> None:
    """Put the day into the fake server, over its SYNTHETIC fixtures."""
    for entity, rows in (
        ("salesOrders", day.sales_orders),
        ("salesInvoices", day.sales_invoices),
        ("purchaseInvoices", day.purchase_invoices),
        ("generalLedgerEntries", [*day.year_end, *day.gl_entries]),
    ):
        fake.api_rows[entity] = {**fake.api_rows[entity], "value": rows}
    zero = Decimal(0)
    heading = {
        **_balance_row(HEADING_ACCOUNT, zero, HEADING_NAME, "Heading"), "balanceAtDateCredit": "0.00",
    }
    fake.api_rows["trialBalances"] = {
        **fake.api_rows["trialBalances"],
        "by_date": {
            YEAR_END_BEFORE: [_balance_row(SALES_SERVICE, day.service_before, SERVICE_NAME)],
            YEAR_END: [
                _balance_row(SALES_SERVICE, zero, SERVICE_NAME),
                _balance_row(BANK_TOTAL, day.bank_before, BANK_TOTAL_NAME, "Total"),
            ],
            **{
                date: [
                    *(_balance_row(a, v[when]) for a, v in day.balances.items()),
                    _balance_row(SALES_SERVICE, zero, SERVICE_NAME),
                    _balance_row(TOTAL_ACCOUNT, day.total_balance(when), TOTAL_NAME, "Total"),
                    _balance_row(BANK_TOTAL, day.balances[BANK][when], BANK_TOTAL_NAME, "Total"),
                    heading,
                ]
                for when, date in enumerate((BEFORE, DAY))
            },
        },
    }
