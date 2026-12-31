"""The values of a BC answer, as the tools give them (§3.8.15.5).

An amount is a decimal as text, never a float. The reader parses each JSON
number with a fraction as a ``Decimal`` (``parse_float=Decimal``), so all the
digits that BC sent stay. A text amount, such as ``"72,893.84"`` of
``trialBalances``, parses only in a form that cannot give a wrong number:

- digits, with ``,`` between groups of three and a ``.`` with two decimals,
- the Indian form (lakh and crore): one or two digits, groups of two, a last
  group of three, and a ``.`` with two decimals, such as ``12,34,567.89``,
- or digits, with an optional ``.`` and two decimals.

Each form ends with a ``.`` and two decimals, or has no separator at all. So
a German form (``72.893,84``) or a French form (``72 893,84``) never
matches. Any other text is ``bc_unreadable``. The format for
each region of the BC user is still to confirm (BC-Q1).
"""

from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from tally_bridge.bc.reader import BcUnreadable

_GROUPED = re.compile(r"-?[0-9]{1,3}(?:,[0-9]{3})+\.[0-9]{2}")
_LAKH = re.compile(r"-?[0-9]{1,2}(?:,[0-9]{2})*,[0-9]{3}\.[0-9]{2}")
_PLAIN = re.compile(r"-?[0-9]+(?:\.[0-9]{2})?")
_CENT = Decimal("0.01")


def _decimal(value: Any, field: str) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise BcUnreadable(f"a true or false value in {field}")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise BcUnreadable(f"a number that is not finite in {field}")
        return Decimal(repr(value))
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise BcUnreadable(f"a number that is not finite in {field}")
        return value
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            if _GROUPED.fullmatch(text) or _LAKH.fullmatch(text):
                return Decimal(text.replace(",", ""))
            if _PLAIN.fullmatch(text):
                return Decimal(text)
        except InvalidOperation:
            pass
        raise BcUnreadable(f"an amount text that does not parse in {field}")
    raise BcUnreadable(f"an amount that is not a number in {field}")


def money(value: Any, field: str = "an amount") -> str | None:
    """An amount as decimal text, with two decimals or more. None stays None."""
    d = _decimal(value, field)
    if d is None:
        return None
    exponent = d.as_tuple().exponent
    if isinstance(exponent, int) and exponent > -2:
        d = d.quantize(_CENT)
    return format(d, "f")


def total(value: Any, field: str) -> Decimal:
    """An amount for a sum. A missing amount is ``bc_unreadable``, because a
    sum that leaves it out is a wrong total."""
    d = _decimal(value, field)
    if d is None:
        raise BcUnreadable(f"no amount in {field}")
    return d


def quantity(value: Any, field: str = "a quantity") -> str | None:
    """A quantity as decimal text, as BC gave it. None stays None."""
    d = _decimal(value, field)
    return None if d is None else format(d, "f")


def text(value: Any) -> str | None:
    """A text field. A blank text is None, so ``blocked: " "`` reads as not blocked."""
    if value is None or isinstance(value, bool):
        return None
    out = str(value).strip()
    return out or None


def flag(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None
