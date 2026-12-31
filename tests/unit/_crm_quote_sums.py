"""Twenty quotes, counted BY HAND (CRX 10g-1, task 7089). Two tests read it:
``test_crm_quote_money.py`` (the pure rule) and ``test_crm_quotes_r8.py`` (the routes).

⚠️ **No code made a number of this file.** Each amount comes from the working beside
it, done on paper with long multiplication: price x quantity first, then the discount
is taken off, then ONE rounding to a paisa, half up. The subtotal is the sum of the
rounded amounts. When a test here is red, do the working again by hand. Never copy the
answer of the code into this file.

A line is ``(price, quantity, discount in basis points, amount, working)``. A discount
of 750 is 7.5%. "tie" marks an exact half paisa, which goes up.
"""

from __future__ import annotations

from typing import NamedTuple


class Line(NamedTuple):
    price: str
    qty: str
    discount_bp: int
    amount: str
    working: str


class Quote(NamedTuple):
    name: str
    currency: str
    lines: tuple[Line, ...]
    subtotal: str
    working: str


QUOTES: tuple[Quote, ...] = (
    Quote("the example of the spec", "INR", (
        Line("1250.50", "3", 750, "3470.14",
             "3 x 1250.50 = 3751.50. 7.5% of it = 281.3625. 3751.50 - 281.3625 = 3470.1375"),
        Line("99.99", "2.335", 0, "233.48",
             "2.335 x 100 = 233.5. Less 2.335 x 0.01 = 0.02335. 233.47665"),
    ), "3703.62", "3470.14 + 233.48"),
    Quote("the smallest tie", "INR", (
        Line("0.01", "0.5", 0, "0.01", "0.5 x 0.01 = 0.005, a tie"),
    ), "0.01", "one line"),
    Quote("a tie after an even digit, three times", "INR", (
        Line("0.05", "0.5", 0, "0.03", "0.5 x 0.05 = 0.025, a tie. Half even gives 0.02"),
        Line("0.05", "0.5", 0, "0.03", "the same"),
        Line("0.05", "0.5", 0, "0.03", "the same"),
    ), "0.09", "3 x 0.03. One late rounding of 0.075 gives 0.08"),
    Quote("one whole line", "INR", (
        Line("100.00", "1", 0, "100.00", "1 x 100"),
    ), "100.00", "one line"),
    Quote("a line that is free", "INR", (
        Line("500.00", "2", 10000, "0.00", "2 x 500 = 1000. 100% off = 0"),
        Line("0.01", "1", 0, "0.01", "1 x 0.01"),
    ), "0.01", "0.00 + 0.01"),
    Quote("a price of zero is a price", "INR", (
        Line("0.00", "5", 0, "0.00", "5 x 0"),
        Line("10.00", "1", 0, "10.00", "1 x 10"),
    ), "10.00", "0.00 + 10.00"),
    Quote("thirds", "INR", (
        Line("10.00", "0.333", 0, "3.33", "0.333 x 10 = 3.33"),
        Line("10.01", "0.333", 0, "3.33", "3.33 + 0.333 x 0.01 = 3.33 + 0.00333 = 3.33333"),
        Line("10.01", "0.334", 0, "3.34", "3.34 + 0.334 x 0.01 = 3.34 + 0.00334 = 3.34334"),
    ), "10.00", "3.33 + 3.33 + 3.34"),
    Quote("5% on two lines", "INR", (
        Line("8.33", "12", 500, "94.96",
             "12 x 8.33 = 99.96. 5% = 4.998. 99.96 - 4.998 = 94.962"),
        Line("14.29", "7", 500, "95.03",
             "7 x 14.29 = 100.03. 5% = 5.0015. 100.03 - 5.0015 = 95.0285"),
    ), "189.99", "94.96 + 95.03"),
    Quote("a large order", "INR", (
        Line("84999.00", "1250", 250, "103592531.25",
             "1250 x 85000 = 106250000. Less 1250 = 106248750. 2.5% = 2656218.75. "
             "106248750 - 2656218.75 = 103592531.25"),
    ), "103592531.25", "one line"),
    Quote("two ties with a half quantity", "INR", (
        Line("45.45", "2.5", 0, "113.63",
             "2 x 45.45 = 90.90. Half of 45.45 = 22.725. 113.625, a tie. Half even: 113.62"),
        Line("33.33", "1.5", 0, "50.00", "33.33 + 16.665 = 49.995, a tie"),
    ), "163.63", "113.63 + 50.00"),
    Quote("the smallest discount", "INR", (
        Line("999.99", "1", 1, "999.89",
             "0.01% of 999.99 = 0.099999. 999.99 - 0.099999 = 999.890001"),
    ), "999.89", "one line"),
    Quote("a third off", "INR", (
        Line("1000.00", "1", 3333, "666.70", "33.33% of 1000 = 333.30. 1000 - 333.30"),
        Line("99.99", "3", 1000, "269.97",
             "3 x 99.99 = 299.97. 10% = 29.997. 299.97 - 29.997 = 269.973"),
    ), "936.67", "666.70 + 269.97"),
    Quote("a gram", "INR", (
        Line("4.99", "0.001", 0, "0.00", "0.001 x 4.99 = 0.00499, below the half"),
        Line("5.00", "0.001", 0, "0.01", "0.001 x 5.00 = 0.005, a tie"),
    ), "0.01", "0.00 + 0.01"),
    Quote("ten half-price lines", "INR", tuple(
        Line("0.99", "1", 5000, "0.50", "half of 0.99 = 0.495, a tie") for _ in range(10)
    ), "5.00", "10 x 0.50. One late rounding gives 10 x 0.495 = 4.95"),
    Quote("the largest quantity", "INR", (
        Line("100.00", "999999999.999", 0, "99999999999.90",
             "999999999.999 x 100: the point moves two places"),
    ), "99999999999.90", "one line"),
    Quote("dollars", "USD", (
        Line("12.75", "48", 1250, "535.50",
             "48 x 12.75 = 612. 12.5% = one eighth = 76.50. 612 - 76.50"),
        Line("85.00", "1", 0, "85.00", "1 x 85"),
    ), "620.50", "535.50 + 85.00"),
    Quote("metal by weight", "INR", (
        Line("62.40", "17.275", 300, "1045.62",
             "17 x 62.40 = 1060.80. 0.275 x 62.40 = 17.16. Sum 1077.96. 3% = 32.3388. "
             "1077.96 - 32.3388 = 1045.6212"),
        Line("18.35", "4", 0, "73.40", "4 x 18.35"),
    ), "1119.02", "1045.62 + 73.40"),
    Quote("just below ten percent", "AED", (
        Line("123.45", "10", 999, "1111.17",
             "10 x 123.45 = 1234.50. 10% = 123.45, less 0.01% = 0.12345, so 9.99% = "
             "123.32655. 1234.50 - 123.32655 = 1111.17345"),
        Line("250.00", "1", 0, "250.00", "1 x 250"),
    ), "1361.17", "1111.17 + 250.00"),
    Quote("a service visit", "INR", (
        Line("1499.00", "6", 1500, "7644.90",
             "6 x 1499 = 8994. 15% = 1349.10. 8994 - 1349.10"),
        Line("349.50", "2", 0, "699.00", "2 x 349.50"),
        Line("1200.00", "0.75", 0, "900.00", "three quarters of 1200"),
    ), "9243.90", "7644.90 + 699.00 = 8343.90, and 900.00"),
    Quote("a machine with its parts", "INR", (
        Line("450000.00", "1", 425, "430875.00",
             "4% of 450000 = 18000. 0.25% = 1125. 450000 - 19125"),
        Line("18500.00", "1", 0, "18500.00", "1 x 18500"),
        Line("640.80", "12.5", 0, "8010.00", "12 x 640.80 = 7689.60. Half of 640.80 = 320.40"),
        Line("33.35", "3", 250, "97.55",
             "3 x 33.35 = 100.05. 2.5% = 2.50125. 100.05 - 2.50125 = 97.54875"),
    ), "457482.55", "430875 + 18500 = 449375. + 8010 = 457385. + 97.55"),
)
