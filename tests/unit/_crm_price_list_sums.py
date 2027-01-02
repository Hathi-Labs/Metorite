"""Twenty-one lines with a price of a list, counted BY HAND (CRX 10k-1, task 7581).

⚠️ **No code made a number of this file.** Each answer comes from the working beside it, done
on paper. When a test here is red, do the working again by hand. Never copy the answer of the
code.

A rule is ``(name, from quantity, price, start day, last day)``, in the order in which an admin
could add them. A line is a product, a day, a quantity and a discount in percent. Its answer is
the rule that counts (None: the standard price), the price, the range and the amount. "tie"
marks an exact half paisa, which goes up.
"""

from __future__ import annotations

from typing import NamedTuple

#: The standard price of each product. The last one has none.
STANDARD: dict[str, str | None] = {"P": "100.00", "Q": "40.00", "S": "12.34", "N": None}

RULES: dict[str, tuple[tuple[str, str, str, str, str | None], ...]] = {
    "P": (
        ("R7", "500", "10.00", "2026-01-01", "2027-03-09"),
        ("R6", "0", "95.00", "2026-12-01", None),
        ("R1", "0", "90.00", "2027-01-01", None),
        ("R2", "100", "80.00", "2027-01-01", "2027-03-10"),
        ("R3", "1000", "72.50", "2027-01-01", None),
        ("R4", "1000", "70.25", "2027-03-10", None),
        ("R5", "5000", "60.00", "2027-03-11", None),
    ),
    "Q": (("Q1", "2.5", "33.33", "2027-01-01", None),),
    "S": (),
    "N": (("N1", "10", "5.05", "2027-01-01", None),),
}


class Line(NamedTuple):
    product: str
    day: str
    qty: str
    discount: str
    rule: str | None
    price: str | None
    from_qty: str
    to_qty: str | None
    amount: str | None
    working: str


LINES: tuple[Line, ...] = (
    # Today is 10 March. R2 ends today, R4 starts today, R7 ended yesterday.
    Line("P", "2027-03-10", "1", "0", "R1", "90.00", "0", "100", "90.00",
         "R1 is newer than R6. 1 x 90"),
    Line("P", "2027-03-10", "99.999", "0", "R1", "90.00", "0", "100", "8999.91",
         "below 100. 9000 - 0.09"),
    Line("P", "2027-03-10", "100", "0", "R2", "80.00", "100", "1000", "8000.00",
         "the last day of R2 counts"),
    Line("P", "2027-03-10", "500", "0", "R2", "80.00", "100", "1000", "40000.00",
         "R7 ended yesterday, so 500 is no step"),
    Line("P", "2027-03-10", "999.999", "0", "R2", "80.00", "100", "1000", "79999.92",
         "80000 - 0.08"),
    Line("P", "2027-03-10", "1000", "0", "R4", "70.25", "1000", None, "70250.00",
         "R4 starts today and replaces R3"),
    Line("P", "2027-03-10", "5000", "0", "R4", "70.25", "1000", None, "351250.00",
         "R5 starts tomorrow. 5 x 70250"),
    Line("P", "2027-03-10", "1000", "10", "R4", "70.25", "1000", None, "63225.00",
         "70250 - 7025"),
    # Yesterday.
    Line("P", "2027-03-09", "1000", "0", "R3", "72.50", "1000", None, "72500.00",
         "R4 has not started"),
    Line("P", "2027-03-09", "500", "0", "R7", "10.00", "500", "1000", "5000.00",
         "the last day of R7"),
    Line("P", "2027-03-09", "499", "0", "R2", "80.00", "100", "500", "39920.00",
         "40000 - 80"),
    # Tomorrow.
    Line("P", "2027-03-11", "100", "0", "R1", "90.00", "0", "1000", "9000.00",
         "R2 has ended, so the base price counts again"),
    Line("P", "2027-03-11", "5000", "0", "R5", "60.00", "5000", None, "300000.00",
         "R5 starts"),
    Line("P", "2027-03-11", "4999.5", "0", "R4", "70.25", "1000", "5000", "351214.88",
         "351250 - 35.125 = 351214.875, tie"),
    # Before R1.
    Line("P", "2026-12-15", "1", "0", "R6", "95.00", "0", "500", "95.00",
         "R1 and R2 start in January, and R7 is a step"),
    # A product with one step, and a standard price below it.
    Line("Q", "2027-03-10", "2.499", "0", None, "40.00", "0", "2.5", "99.96",
         "2.499 x 40. The standard price"),
    Line("Q", "2027-03-10", "2.5", "0", "Q1", "33.33", "2.5", None, "83.33",
         "66.66 + 16.665 = 83.325, tie"),
    Line("Q", "2027-03-10", "3", "5", "Q1", "33.33", "2.5", None, "94.99",
         "99.99 - 4.9995 = 94.9905"),
    # A product with no price in the list.
    Line("S", "2027-03-10", "7", "0", None, "12.34", "0", None, "86.38",
         "7 x 12.34"),
    # A product with no standard price.
    Line("N", "2027-03-10", "9.999", "0", None, None, "0", "10", None,
         "no rule and no standard price, so it needs a price"),
    Line("N", "2027-03-10", "10", "12.5", "N1", "5.05", "10", None, "44.19",
         "50.50 - 6.3125 = 44.1875"),
)
