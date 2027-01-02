"""Twenty quotes with tax, counted BY HAND (CRX 10g-6b, task 7508).

⚠️ **No code made a number of this file.** Each tax comes from the working beside it, done
on paper: the amounts of one rate are added, then the rate is taken of that sum, then ONE
rounding to a paisa, half up. In one state, CGST and SGST are each half of the rate. When a
test here is red, do the working again by hand. Never copy the answer of the code.

A line is ``(amount, rate of GST in percent)``. A tax is ``(rate of the row, value, tax,
working)``, and a quote in one state has it two times, as CGST and as SGST. "tie" marks an
exact half paisa, which goes up.
"""

from __future__ import annotations

from typing import NamedTuple


class Of(NamedTuple):
    rate: str
    value: str
    tax: str
    working: str


class Quote(NamedTuple):
    name: str
    one_state: bool
    lines: tuple[tuple[str, str], ...]
    taxes: tuple[Of, ...]
    total: str
    working: str


QUOTES: tuple[Quote, ...] = (
    Quote("18% in one state", True, (("1000.00", "18"),),
          (Of("9", "1000.00", "90.00", "9% of 1000"),), "1180.00", "1000 + 90 + 90"),
    Quote("18% between states", False, (("1000.00", "18"),),
          (Of("18", "1000.00", "180.00", "18% of 1000"),), "1180.00", "1000 + 180"),
    Quote("the example of the spec, in one state", True, (("3470.14", "18"), ("233.48", "18")),
          (Of("9", "3703.62", "333.33", "9 x 37.0362 = 333.3258"),), "4370.28",
          "3703.62 + 333.33 + 333.33 = 3703.62 + 666.66"),
    Quote("the example of the spec, between states", False, (("3470.14", "18"), ("233.48", "18")),
          (Of("18", "3703.62", "666.65", "18 x 37.0362 = 666.6516"),), "4370.27",
          "3703.62 + 666.65. One paisa less than in one state, and that is correct"),
    Quote("three very small lines", False, (("0.03", "18"),) * 3,
          (Of("18", "0.09", "0.02", "18 x 0.0009 = 0.0162. Each line alone: 0.0054, so 0.01"),),
          "0.11", "0.09 + 0.02"),
    Quote("a tie between states", False, (("0.25", "18"),),
          (Of("18", "0.25", "0.05", "18 x 0.0025 = 0.045, a tie. Half even gives 0.04"),),
          "0.30", "0.25 + 0.05"),
    Quote("a tie in one state", True, (("0.50", "18"),),
          (Of("9", "0.50", "0.05", "9 x 0.005 = 0.045, a tie. Half even gives 0.04"),),
          "0.60", "0.50 + 0.05 + 0.05"),
    Quote("the smallest tie", True, (("0.20", "5"),),
          (Of("2.5", "0.20", "0.01", "2.5 x 0.002 = 0.005, a tie. Half even gives 0.00"),),
          "0.22", "0.20 + 0.01 + 0.01"),
    Quote("5% on two lines", False, (("617.28", "5"), ("617.28", "5")),
          (Of("5", "1234.56", "61.73",
              "5 x 12.3456 = 61.728. Each line alone: 30.864, so 30.86 and 61.72"),),
          "1296.29", "1234.56 + 61.73"),
    Quote("40% in one state", True, (("99.99", "40"),),
          (Of("20", "99.99", "20.00", "20 x 0.9999 = 19.998"),), "139.99", "99.99 + 20 + 20"),
    Quote("half of a quarter percent", True, (("10000.00", "0.25"),),
          (Of("0.125", "10000.00", "12.50", "0.125 x 100 = 12.5"),), "10025.00",
          "10000 + 12.50 + 12.50"),
    Quote("a quarter percent between states", False, (("4321.00", "0.25"),),
          (Of("0.25", "4321.00", "10.80", "43.21 / 4 = 10.8025"),), "4331.80", "4321 + 10.80"),
    Quote("a rate of zero is a rate", True, (("750.00", "0"),),
          (Of("0", "750.00", "0.00", "0% of 750"),), "750.00", "750 + 0 + 0"),
    Quote("two rates in one state", True, (("200.00", "18"), ("333.33", "5"), ("100.01", "18")),
          (Of("2.5", "333.33", "8.33", "2.5 x 3.3333 = 8.33325"),
           Of("9", "300.01", "27.00", "9 x 3.0001 = 27.0009")), "704.00",
          "633.34 + 2 x 8.33 + 2 x 27 = 633.34 + 16.66 + 54"),
    Quote("three rates between states", False, (("500.00", "0"), ("12.34", "40"), ("1999.99", "3")),
          (Of("0", "500.00", "0.00", "0% of 500"),
           Of("3", "1999.99", "60.00", "3 x 19.9999 = 59.9997"),
           Of("40", "12.34", "4.94", "40 x 0.1234 = 4.936")), "2577.27",
          "2512.33 + 60 + 4.94"),
    Quote("a line that is free", True, (("0.00", "18"), ("45.50", "18")),
          (Of("9", "45.50", "4.10", "9 x 0.455 = 4.095, a tie"),), "53.70", "45.50 + 4.10 + 4.10"),
    Quote("a large order in one state", True, (("103592531.25", "18"),),
          (Of("9", "103592531.25", "9323327.81", "9 x 1035925.3125 = 9323327.8125"),),
          "122239186.87", "103592531.25 + 18646655.62"),
    Quote("a large order between states", False, (("103592531.25", "18"),),
          (Of("18", "103592531.25", "18646655.63",
              "18 x 1035925.3125 = 18646655.625, a tie. Half even gives 18646655.62"),),
          "122239186.88", "103592531.25 + 18646655.63"),
    Quote("1.5% on three lines", True, (("44.47", "1.5"), ("44.47", "1.5"), ("44.46", "1.5")),
          (Of("0.75", "133.40", "1.00",
              "0.75 x 1.334 = 1.0005. Each line alone: 0.33, so 0.99"),),
          "135.40", "133.40 + 1 + 1"),
    Quote("a tenth of a percent", False, (("15000.49", "0.1"),),
          (Of("0.1", "15000.49", "15.00", "15000.49 / 1000 = 15.00049"),), "15015.49",
          "15000.49 + 15"),
)
