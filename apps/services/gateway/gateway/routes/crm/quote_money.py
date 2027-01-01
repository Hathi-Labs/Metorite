"""CRM · the money rule of a quote (CRX 10g-1, task 7089). Pure: no session, no clock.

Spec: ``project-docs/specs/crm_complete.md`` §16 10g, "The money contract".

**Whole numbers only.** A price and a sum are minor units (paise, cents). A
quantity is thousandths, so 2.335 is 2335. A discount is basis points, so 7.5% is
750. No float and no ``Decimal`` takes part in a sum.

**One rounding for a line.** ``line = price x quantity x (10000 - discount) /
10000``, rounded once, half up, to one minor unit. The subtotal is the sum of the
rounded lines, so the page adds up by hand.

**A missing price is never 0.** One item with no price gives no subtotal, and the
state is :data:`NEEDS_PRICE`.

Fence: ``tests/unit/test_crm_quote_money.py``, with 20 quotes counted by hand.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import NamedTuple

#: The parts of one unit of a quantity, and of one whole discount.
QTY_PARTS = 1_000
DISCOUNT_WHOLE = 10_000
#: The minor units of one unit of money, for each currency of a price.
MINOR = 100
#: A line or a subtotal of this many minor units or more is refused: 10^12 units.
TOO_MUCH = 10**12 * MINOR
#: A quantity is NUMERIC(12, 3): at most nine digits before the point.
_QTY_RE = re.compile(r"([0-9]{1,9})(?:\.([0-9]{1,3}))?", re.ASCII)
#: A GST rate in percent, as ``0.25`` or ``18``.
_RATE_RE = re.compile(r"([0-9]{1,3})(?:\.([0-9]{1,2}))?", re.ASCII)
#: The basis points of 100%.
RATE_WHOLE = 10_000

#: The states of a quote.
EMPTY = "empty"
NEEDS_PRICE = "needs_price"
PRICED = "priced"


class TooMuch(ValueError):
    """A line or the subtotal is :data:`TOO_MUCH` or more. *line* is the index of
    the line, or None for the subtotal."""

    def __init__(self, line: int | None) -> None:
        super().__init__("the sum is too large")
        self.line = line


class Item(NamedTuple):
    """The three numbers of an item. ``price`` is None when it has no price."""

    price: int | None
    qty: int
    discount_bp: int


class Sums(NamedTuple):
    """The sum of each item, in order, the subtotal and the state."""

    lines: tuple[int | None, ...]
    subtotal: int | None
    state: str


def qty_parts(raw: object) -> int | None:
    """The thousandths of the quantity *raw*: a whole number, or a decimal text of
    at most three decimals, as ``2.335``. None for 0, a sign, an exponent, a float
    or any other text."""
    if isinstance(raw, bool) or not isinstance(raw, str | int):
        return None
    found = _QTY_RE.fullmatch(str(raw))
    if found is None:
        return None
    return int(found[1]) * QTY_PARTS + int((found[2] or "").ljust(3, "0")) or None


def qty_text(parts: int) -> str:
    """Thousandths as a decimal text with no zero at the end: ``2.335``, ``3``."""
    whole, rest = divmod(parts, QTY_PARTS)
    return f"{whole}.{rest:03d}".rstrip("0") if rest else str(whole)


def rate_bp(raw: object) -> int | None:
    """The basis points of the GST rate *raw*, a decimal text in percent: ``0.25`` is 25
    and ``18`` is 1800. None for no rate and for any other value, and never 0 for one."""
    found = _RATE_RE.fullmatch(raw) if isinstance(raw, str) else None
    if found is None:
        return None
    parts = int(found[1]) * 100 + int((found[2] or "").ljust(2, "0"))
    return parts if parts <= RATE_WHOLE else None


def line_minor(item: Item) -> int | None:
    """The sum of one item in minor units, rounded once, half up. None: no price."""
    if item.price is None:
        return None
    whole = QTY_PARTS * DISCOUNT_WHOLE
    exact = item.price * item.qty * (DISCOUNT_WHOLE - item.discount_bp)
    # No part is negative, so half up is: add one half, and drop the rest.
    return (exact + whole // 2) // whole


def add_up(items: Sequence[Item]) -> Sums:
    """The sums of a quote with these *items*. It raises nothing."""
    lines = tuple(line_minor(i) for i in items)
    if not lines:
        return Sums(lines, None, EMPTY)
    known = [n for n in lines if n is not None]
    if len(known) < len(lines):
        return Sums(lines, None, NEEDS_PRICE)
    return Sums(lines, sum(known), PRICED)


def check_size(items: Sequence[Item]) -> Sums:
    """:func:`add_up`, for a save. A sum that is too large raises :class:`TooMuch`.
    The lines that have a price count, also while another one has none."""
    sums = add_up(items)
    known = [n or 0 for n in sums.lines]
    for index, n in enumerate(known):
        if n >= TOO_MUCH:
            raise TooMuch(index)
    if sum(known) >= TOO_MUCH:
        raise TooMuch(None)
    return sums
