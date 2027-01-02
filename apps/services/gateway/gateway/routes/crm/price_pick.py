"""CRM · which price of a price list a quantity gets (CRX 10k-1, task 7581).

Spec: ``project-docs/specs/crm_complete.md`` §16, "The slices of 10k". Pure: no clock, no
statement and no import of the gateway.

⚠️ This is the ONE place of the rule. Do not pick a price at another place, and do not
change the rule without the sums that a person counted
(``tests/unit/_crm_price_list_sums.py``).

**The rule.** The caller gives the rules of one list, one product and one currency.

1. A rule is live on a day from its start day to its last day, both included.
2. Two live rules can have the same quantity. The one with the newest start day counts.
3. From the quantities that are left, the highest one that is at most the quantity of the
   line gives the price.
4. With no such quantity, no rule answers, and the standard price of the product counts.

**The range.** The answer says from which quantity to which quantity it holds, also when no
rule answers. So a line knows when a new quantity needs a new price.

A quantity is a whole number of thousandths, as in ``quote_money.py``.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from typing import NamedTuple


class Rule(NamedTuple):
    """One price of a list. ``min_qty`` is in thousandths, and 0 is each quantity."""

    id: str
    min_qty: int
    minor: int
    valid_from: date
    valid_to: date | None


class Pick(NamedTuple):
    """The rule that answers, or None for the standard price. It holds from ``from_qty``,
    and up to a quantity below ``to_qty``. None there is no limit."""

    rule: Rule | None
    from_qty: int
    to_qty: int | None


def live(rules: Iterable[Rule], day: date) -> list[Rule]:
    """The rule that counts on *day* for each quantity, the smallest quantity first."""
    best: dict[int, Rule] = {}
    for rule in rules:
        if rule.valid_from > day or (rule.valid_to is not None and rule.valid_to < day):
            continue
        old = best.get(rule.min_qty)
        if old is None or rule.valid_from > old.valid_from:
            best[rule.min_qty] = rule
    return [best[q] for q in sorted(best)]


def pick(rules: Iterable[Rule], qty: int, day: date) -> Pick:
    """The price of the quantity *qty* on *day*."""
    found: Rule | None = None
    for rule in live(rules, day):
        if rule.min_qty > qty:
            return Pick(found, found.min_qty if found else 0, rule.min_qty)
        found = rule
    return Pick(found, found.min_qty if found else 0, None)


__all__ = ["Pick", "Rule", "live", "pick"]
