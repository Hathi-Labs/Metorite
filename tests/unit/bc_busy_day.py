"""BC-FIX R1 (task 7227): one busy day of SYNTHETIC books for the fake BC.

500 sales orders and 400 G/L entries on ``DAY``, in the first company of the
fake. The rows are in a mixed order, so a list that does not sort shows it.
The expected sums come from whole paise, not from the code under test.
"""

from __future__ import annotations

import random
from decimal import Decimal
from typing import Any

from tests.unit.bc_fake_server import FakeBc

DAY = "2026-07-14"
ORDERS = 500
ENTRIES = 400
ACCOUNTS = ("40100", "13100", "26100", "61100")


def _paise(n: int) -> tuple[int, int]:
    """The amount without tax and the amount with tax, in paise."""
    excl = 10_000 + n * 1_037
    return excl, excl + n * 187 + 1


def orders() -> list[dict[str, Any]]:
    out = []
    for n in range(1, ORDERS + 1):
        excl, incl = _paise(n)
        out.append({
            "id": f"00000000-0a01-4000-8000-{n:012d}",
            "number": f"SO-{n:05d}",
            "orderDate": DAY,
            "customerNumber": f"C{n % 7:05d}",
            "customerName": f"SYNTHETIC Customer {n % 7}",
            "status": "Draft" if n % 10 == 0 else "Open",
            "totalAmountExcludingTax": excl / 100,
            "totalAmountIncludingTax": incl / 100,
            "currencyCode": "" if n % 2 else "INR",
        })
    random.Random(7227).shuffle(out)
    return out


def entries() -> list[dict[str, Any]]:
    out = []
    for n in range(1, ENTRIES + 1):
        amount = 5_000 + n * 313
        out.append({
            "id": f"00000000-0a02-4000-8000-{n:012d}",
            "entryNumber": 9_000 + n,
            "postingDate": DAY,
            "documentType": "Invoice",
            "documentNumber": f"SI-{(n + 3) // 4:05d}",
            "accountNumber": ACCOUNTS[n % 4],
            "description": f"SYNTHETIC posting {n}",
            "debitAmount": amount / 100 if n % 2 else 0,
            "creditAmount": 0 if n % 2 else amount / 100,
        })
    random.Random(5603).shuffle(out)
    return out


def fill(fake: FakeBc) -> None:
    """Put the busy day into the fake, in place of its own rows."""
    fake.api_rows["salesOrders"]["value"] = orders()
    fake.api_rows["generalLedgerEntries"]["value"] = entries()


def order_total(only: Any = lambda n: True) -> tuple[int, str, str]:
    """The count, the sum without tax and the sum with tax, from the paise."""
    held = [n for n in range(1, ORDERS + 1) if only(n)]
    pairs = [_paise(n) for n in held]
    sums = [Decimal(sum(p[i] for p in pairs)).scaleb(-2) for i in (0, 1)]
    return len(held), *(f"{s:.2f}" for s in sums)


def account_total(account: str) -> tuple[int, str, str, str]:
    """The count, the debit, the credit and the net of one account."""
    held = [n for n in range(1, ENTRIES + 1) if ACCOUNTS[n % 4] == account]
    debit = sum(5_000 + n * 313 for n in held if n % 2)
    credit = sum(5_000 + n * 313 for n in held if not n % 2)
    shown = [f"{Decimal(p).scaleb(-2):.2f}" for p in (debit, credit, debit - credit)]
    return len(held), *shown
