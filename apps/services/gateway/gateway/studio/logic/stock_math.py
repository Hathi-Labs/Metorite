"""The arithmetic of a stock posting (WS-OPS OPM-1c, ``operations_apps.md`` §8.2).

**Pure.** No I/O, no clock, no session and no gateway import. The module
:mod:`gateway.studio.logic.ops_post_stock` reads the rows, calls :func:`post`
or :func:`reverse`, and turns the :class:`Result` into proposed writes. A test
calls these functions with plain values (``tests/unit/test_ops_stock_post.py``).

**Money is in paise.** Each value is a whole number of paise. The math runs in
:class:`~decimal.Decimal`, and :func:`rhu` rounds half-up to one paisa. Each
quantity is a ``Decimal`` in the base unit.

**The moving average is per item, over all own locations.**

* An inward line (opening, receipt, production receipt, an adjustment in)
  adds ``rhu(qty x rate)`` to the value of the item and of its balance row.
* An outward line (issue, consumption, an adjustment out) takes
  ``rhu(qty x stock_value / on_hand)``. When the qty equals the on-hand of the
  item, it takes the whole stock value.
* A transfer moves the value of an outward line from one balance row to
  another. The totals of the item do not change.
* After each change, ``avg_rate = rhu(stock_value / on_hand)`` while the
  on-hand is above 0. Else the rate keeps its last value.
* At the end of a posting, an item at an on-hand of exactly 0 gets one
  ``rounding`` entry at each of its balance rows that holds a value. The entry
  has qty 0 and the negative of that value.

**The writes.** Each entry is one ledger create. Each changed balance row and
each changed item total is one create or update. :attr:`Result.writes` counts
them, so the module refuses a posting past the cap before any write.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

__all__ = [
    "IN_KINDS",
    "KINDS",
    "OUT_KINDS",
    "Balance",
    "Entry",
    "Line",
    "OldEntry",
    "Result",
    "Totals",
    "post",
    "reverse",
    "rhu",
    "unsound_items",
]

#: The kinds of a posting that put stock in. Each line needs a rate.
IN_KINDS = frozenset({"opening", "receipt", "production_receipt"})
#: The kinds of a posting that take stock out.
OUT_KINDS = frozenset({"issue", "consumption"})
#: Each kind of a posting. ``reversal`` takes a posting id and no lines.
KINDS = IN_KINDS | OUT_KINDS | {"adjustment", "transfer", "reversal"}

_ONE = Decimal(1)
_ZERO = Decimal(0)


def rhu(x: Decimal) -> int:
    """*x* rounded half-up to a whole number of paise."""
    return int(x.quantize(_ONE, rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class Totals:
    """The totals of one item over all own locations (``item_valuation``)."""

    on_hand: Decimal = _ZERO
    value: int = 0
    avg_rate: int | None = None


@dataclass(frozen=True)
class Balance:
    """One item at one location (``stock_balance``)."""

    qty: Decimal = _ZERO
    value: int = 0


@dataclass(frozen=True)
class Line:
    """One line of a posting. *direction* is ``in`` or ``out`` for an
    adjustment, and None for each other kind."""

    item: str
    location: str
    qty: Decimal
    rate: int | None = None
    to_location: str | None = None
    direction: str | None = None
    batch: str | None = None
    serial: str | None = None


@dataclass(frozen=True)
class OldEntry:
    """One ledger entry that a reversal undoes."""

    id: str
    item: str
    location: str
    qty: Decimal
    value: int
    rate: int | None = None
    kind: str = ""


@dataclass(frozen=True)
class Entry:
    """One new ledger entry. *qty* and *value* carry their sign."""

    item: str
    location: str
    qty: Decimal
    value: int
    kind: str
    rate: int | None = None
    batch: str | None = None
    serial: str | None = None
    reverses: str | None = None


@dataclass
class Result:
    """What a posting changes. *balances* and *totals* hold only the rows that
    changed, with their new values."""

    entries: list[Entry] = field(default_factory=list)
    balances: dict[tuple[str, str], Balance] = field(default_factory=dict)
    totals: dict[str, Totals] = field(default_factory=dict)

    @property
    def writes(self) -> int:
        """The writes of the batch: one for each entry, changed balance row and
        changed item total."""
        return len(self.entries) + len(self.balances) + len(self.totals)


class _Book:
    """The working copy of one posting. It starts from the stored rows and
    records each row that changes."""

    def __init__(self, totals: Mapping[str, Totals],
                 balances: Mapping[tuple[str, str], Balance]) -> None:
        self.totals = dict(totals)
        self.balances = dict(balances)
        self.result = Result()

    def total(self, item: str) -> Totals:
        return self.totals.get(item, Totals())

    def balance(self, item: str, location: str) -> Balance:
        return self.balances.get((item, location), Balance())

    def move(self, item: str, location: str, qty: Decimal, value: int, kind: str, *,
             rate: int | None, line: Line | None = None, reverses: str | None = None,
             item_total: bool = True) -> None:
        """Book one entry: the ledger, the balance row and, with *item_total*,
        the totals of the item."""
        self.result.entries.append(Entry(
            item=item, location=location, qty=qty, value=value, kind=kind, rate=rate,
            batch=None if line is None else line.batch,
            serial=None if line is None else line.serial, reverses=reverses))
        b = self.balance(item, location)
        nb = Balance(qty=b.qty + qty, value=b.value + value)
        self.balances[(item, location)] = nb
        self.result.balances[(item, location)] = nb
        if item_total and (qty != 0 or value != 0):
            t = self.total(item)
            on_hand, stock = t.on_hand + qty, t.value + value
            avg = rhu(Decimal(stock) / on_hand) if on_hand > 0 else t.avg_rate
            nt = Totals(on_hand=on_hand, value=stock, avg_rate=avg)
            self.totals[item] = nt
            self.result.totals[item] = nt

    def out_value(self, item: str, qty: Decimal) -> int:
        """The value of *qty* of *item* at its moving average. The whole stock
        value when *qty* reaches the on-hand, and 0 when the item holds none."""
        t = self.total(item)
        if t.on_hand <= 0:
            return 0
        if qty >= t.on_hand:
            return t.value
        return rhu(qty * Decimal(t.value) / t.on_hand)

    def round_off(self, items: Iterable[str]) -> None:
        """Post a ``rounding`` entry at each balance row with a value, for each
        item of *items* whose on-hand is exactly 0."""
        for item in dict.fromkeys(items):
            if self.total(item).on_hand != 0:
                continue
            for (it, loc), b in sorted(self.balances.items()):
                if it == item and b.value != 0:
                    self.move(item, loc, _ZERO, -b.value, "rounding", rate=None)


def _rate_of(value: int, qty: Decimal) -> int | None:
    return None if qty == 0 else rhu(abs(Decimal(value) / qty))


def post(kind: str, lines: Iterable[Line], totals: Mapping[str, Totals],
         balances: Mapping[tuple[str, str], Balance]) -> Result:
    """The entries and the new rows of a posting of *kind* (not ``reversal``).

    *totals* holds the stored totals of each item of the lines, and *balances*
    each stored balance row of those items, at each location. A missing row is
    zero. The caller checks the input: a qty above 0, a rate for each inward
    line, a direction for an adjustment and a ``to_location`` for a transfer.
    This function raises :class:`ValueError` when the input breaks that."""
    if kind not in KINDS or kind == "reversal":
        raise ValueError("kind")
    book = _Book(totals, balances)
    touched: list[str] = []
    for line in lines:
        if line.qty <= 0:
            raise ValueError("qty")
        touched.append(line.item)
        inward = kind in IN_KINDS or (kind == "adjustment" and line.direction == "in")
        outward = kind in OUT_KINDS or (kind == "adjustment" and line.direction == "out")
        if inward:
            if line.rate is None:
                raise ValueError("rate")
            value = rhu(line.qty * Decimal(line.rate))
            book.move(line.item, line.location, line.qty, value, kind, rate=line.rate, line=line)
        elif outward:
            value = book.out_value(line.item, line.qty)
            book.move(line.item, line.location, -line.qty, -value, kind,
                      rate=_rate_of(value, line.qty), line=line)
        elif kind == "transfer":
            if line.to_location is None or line.to_location == line.location:
                raise ValueError("to_location")
            value = book.out_value(line.item, line.qty)
            rate = _rate_of(value, line.qty)
            book.move(line.item, line.location, -line.qty, -value, "transfer_out", rate=rate,
                      line=line, item_total=False)
            book.move(line.item, line.to_location, line.qty, value, "transfer_in", rate=rate,
                      line=line, item_total=False)
        else:
            raise ValueError("direction")
    book.round_off(touched)
    return book.result


def reverse(old: Iterable[OldEntry], totals: Mapping[str, Totals],
            balances: Mapping[tuple[str, str], Balance]) -> Result:
    """The entries that undo each entry of *old*: the negative qty and value,
    with ``reverses`` set to its id. The totals of each item move by the sum
    of its entries, and an item that reaches an on-hand of 0 gets its rounding
    entries. *old* must hold no ``reversal`` entry: the caller refuses that."""
    book = _Book(totals, balances)
    touched: list[str] = []
    for e in old:
        if e.kind == "reversal":
            raise ValueError("reversal")
        touched.append(e.item)
        book.move(e.item, e.location, -e.qty, -e.value, "reversal", rate=e.rate,
                  reverses=e.id)
    book.round_off(touched)
    # A transfer pair moves no item total. Drop a total that ended where it began.
    for item, t in list(book.result.totals.items()):
        start = totals.get(item, Totals())
        if (t.on_hand, t.value) == (start.on_hand, start.value):
            del book.result.totals[item]
            book.totals[item] = start
    return book.result


def unsound_items(result: Result) -> list[str]:
    """The items whose new totals hold a value that no stock carries: a value
    below 0 with stock on hand, or a value other than 0 with none. A reversal
    of a receipt after an issue can leave that, and the rule of the ledger
    checks the qty only. The module refuses such a posting in v1 (§8.2)."""
    return [item for item, t in result.totals.items()
            if (t.on_hand > 0 and t.value < 0) or (t.on_hand == 0 and t.value != 0)]
