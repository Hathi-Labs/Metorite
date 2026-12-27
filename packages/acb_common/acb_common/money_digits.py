"""The minor digits of each currency, and an amount of minor units as text.

The Studio store holds money in minor units (``studio_fields``). The CSV
import, the record PDF and the chat tools of Studio read this one table
(BRAIN-2, task 6534). ``gateway/studio/csv_import.py`` exports it again.
"""

from __future__ import annotations

import re
from decimal import Decimal

#: The minor digits of the currencies that do not have 2. It is the table of
#: ``minorDigits()`` in ``fieldCheck.ts`` (Intl, CLDR): the grid and the form read
#: that one, so an import must store the same minor units. ISO 4217 differs for
#: HUF, IDR, COP, IQD and a few more, so do NOT use ISO here. Fence:
#: ``test_the_minor_digits_table_equals_intl`` (runs where node is installed).
MINOR_DIGITS: dict[str, int] = {
    **dict.fromkeys(
        (
            "AFN",
            "ALL",
            "BIF",
            "CLP",
            "COP",
            "DJF",
            "GNF",
            "HUF",
            "IDR",
            "IQD",
            "IRR",
            "ISK",
            "JPY",
            "KMF",
            "KPW",
            "KRW",
            "LAK",
            "LBP",
            "MGA",
            "MMK",
            "PKR",
            "PYG",
            "RWF",
            "SLL",
            "SOS",
            "SYP",
            "UGX",
            "VND",
            "VUV",
            "XAF",
            "XOF",
            "XPF",
            "YER",
        ),
        0,
    ),
    **dict.fromkeys(("BHD", "JOD", "KWD", "LYD", "OMR", "TND"), 3),
}

_CODE = re.compile(r"^[A-Z]{3}$")


def money_text(minor: int, currency: str) -> str:
    """*minor* minor units of *currency* as text in major units:
    ``INR 12,500.00`` for 1250000. JPY has no decimals. A *currency* outside
    the grammar shows no code, so stored text never shows as one."""
    if not _CODE.match(currency):
        return f"{minor} minor units"
    digits = MINOR_DIGITS.get(currency, 2)
    return f"{currency} {Decimal(minor).scaleb(-digits):,.{digits}f}"
