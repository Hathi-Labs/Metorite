"""CRM · the tax rule of a quote (CRX 10g-6b, task 7508). Pure: no session, no clock.

Spec: ``project-docs/specs/crm_complete.md`` §16 10g, "The tax rule".

⚠️ **A missing tax is fine, and a wrong one is not.** :func:`work_out` gives a
:class:`Tax`, or the one reason why it gives none. The quote then says "Tax as
applicable". So add a doubt as a reason, and never as a guess.

**Whole numbers only.** An amount is paise and a rate is basis points, as in
``quote_money.py``. No float and no ``Decimal`` takes part.

**One rounding for each rate.** Lines with the same rate make one group, and its value is
the sum of the rounded amounts of its lines. In one state, CGST and SGST are each half of
the rate on that value, rounded half up, so the two are always equal. Between two states,
IGST is the whole rate on it. The two ways can differ by one paisa, and that is correct.
No sum is rounded to a rupee, so the page adds up by hand.

Fence: ``tests/unit/test_crm_quote_tax.py``, with 20 quotes counted by hand.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import NamedTuple

from gateway.places_data import GSTIN_STATES

#: The one currency of a GST sum.
CURRENCY = "INR"
#: The union territories with UTGST in place of SGST. The owner did not confirm its words.
UTGST = frozenset({"AN", "CH", "DH", "LA", "LD"})
#: The GST Council removed most uses of 12% and 28% on 2025-09-22. A product can still
#: have one of them, so the quote names no sum until an accountant confirms the rate.
OLD_RATES = frozenset({1200, 2800})
#: An SAC code, of a service, starts so. An HSN code of goods never does.
_SERVICE = "99"

#: Why a quote has no tax sum. Each one is a stable code, and :func:`work_out` names the
#: first one that is true, in this order.
OFF = "off"
OTHER_CURRENCY = "other_currency"
NO_SELLER = "no_seller"
NEEDS_PRICE = "needs_price"
NO_PLACE = "no_place"
UNION_TERRITORY = "union_territory"
NO_RATE = "no_rate"
OLD_RATE = "old_rate"
REASONS = (OFF, OTHER_CURRENCY, NO_SELLER, NEEDS_PRICE, NO_PLACE, UNION_TERRITORY, NO_RATE, OLD_RATE)


class Line(NamedTuple):
    """An item: its rounded amount in paise, and its rate. None: not on record."""

    amount: int | None
    gst_bp: int | None


class Row(NamedTuple):
    """One tax of one rate. ``rate`` is a percent as a text, because half of 0.25% is
    0.125%. ``value`` is the sum that the tax is on."""

    name: str
    rate: str
    value: int
    amount: int


class Tax(NamedTuple):
    """Each tax, the lowest rate first, and the subtotal with all of them."""

    rows: tuple[Row, ...]
    total: int


def seller_state(gstin: str) -> str | None:
    """The state of the GSTIN that sells. None for 97, which names no state."""
    return GSTIN_STATES.get(gstin[:2])


def _clear(party: Mapping[str, str]) -> bool:
    """False for an address with no state, and for a state that its GSTIN does not name."""
    state, gstin = party["state_code"], party["gstin"]
    if gstin and GSTIN_STATES.get(gstin[:2]) != state:
        return False
    return bool(state) or not (party["address"] or party["pin"])


def place_of_supply(bill: Mapping[str, str], ship: Mapping[str, str],
                    codes: Iterable[str | None]) -> str | None:
    """The code of the state of supply, or None when the quote does not settle it. *codes*
    are the HSN or SAC codes of its items.

    Goods that go to the buyer are supplied where they arrive (IGST Act, section
    10(1)(a)). Goods that go to another person for the buyer are supplied at the place of
    the buyer (section 10(1)(b)). Two GSTINs show two persons. ⚠️ Two names alone can be
    two offices of one buyer, so then there is no place. A service follows section 12 and
    not the delivery. So with two states, a service or a line with no code gives none."""
    if not (_clear(bill) and _clear(ship)):
        return None
    of_bill, of_ship = bill["state_code"], ship["state_code"]
    if not of_ship or of_ship == of_bill or not any(bill.values()):
        # ⚠️ A name alone on the delivery side can be another person in another state.
        return (of_ship or (None if any(ship.values()) else of_bill)) or None
    if any(not code or code.startswith(_SERVICE) for code in codes):
        return None
    if ship["gstin"] and bill["gstin"] and ship["gstin"] != bill["gstin"]:
        return of_bill
    names = {" ".join(x["name"].split()).casefold() for x in (bill, ship)} - {""}
    return of_ship if len(names) < 2 and ship["gstin"] in ("", bill["gstin"]) else None


def _percent(bp: int, parts: int) -> str:
    """*bp* divided by *parts*, 1 or 2, as a percent: 1800 by 2 is ``9``, 25 by 2 is
    ``0.125``."""
    whole, rest = divmod(bp * 10 // parts, 1000)
    return f"{whole}.{rest:03d}".rstrip("0") if rest else str(whole)


def work_out(lines: Sequence[Line], *, currency: str, seller: str | None, place: str | None,
             off: bool) -> Tax | str:
    """The tax of a quote with these items, or one of :data:`REASONS`. *seller* is the
    state that sells, or None while GST is off. *off*: a member turned the sum off."""
    if off:
        return OFF
    if currency != CURRENCY:
        return OTHER_CURRENCY
    if seller is None:
        return NO_SELLER
    groups: dict[int | None, int] = {}
    for line in lines:
        if line.amount is None:
            return NEEDS_PRICE
        groups[line.gst_bp] = groups.get(line.gst_bp, 0) + line.amount
    if not groups:
        return NEEDS_PRICE
    if place is None:
        return NO_PLACE
    if seller == place and place in UTGST:
        return UNION_TERRITORY
    rates = sorted(bp for bp in groups if bp is not None)
    if len(rates) < len(groups):
        return NO_RATE
    if not OLD_RATES.isdisjoint(rates):
        return OLD_RATE
    names = ("CGST", "SGST") if seller == place else ("IGST",)
    # No part is negative, so half up is: add one half, and drop the rest.
    whole = 10_000 * len(names)
    rows = tuple(
        Row(name, _percent(bp, len(names)), groups[bp], (groups[bp] * bp + whole // 2) // whole)
        for bp in rates for name in names)
    return Tax(rows, sum(groups.values()) + sum(row.amount for row in rows))
