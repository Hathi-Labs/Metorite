"""The money rule of a quote (CRX 10g-1, task 7089). No database.

Spec: ``project-docs/specs/crm_complete.md`` §16 10g, "The money contract". Code:
``gateway/routes/crm/quote_money.py``. The database half is ``test_crm_quotes_r8.py``.

The 20 quotes of ``_crm_quote_sums.py`` were counted by hand. Mutations that turn this
file red: half even in the place of half up, one rounding at the end, a discount that
is left out, a missing price that reads as 0, and a float.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

pytest.importorskip("gateway.routes.crm", reason="gateway not installed")

from acb_common.app_manifests import crm_objects
from gateway.routes.crm import quote_money as qm
from gateway.routes.crm.prices import amount_text, to_minor

from tests.unit._crm_quote_sums import QUOTES

_CRM = Path(__file__).resolve().parents[2] / "apps/services/gateway/gateway/routes/crm"


def _item(price: str | None, qty: str, bp: int) -> qm.Item:
    parts = qm.qty_parts(qty)
    assert parts is not None
    return qm.Item(None if price is None else to_minor(price), parts, bp)


@pytest.mark.parametrize("quote", QUOTES, ids=lambda q: q.name)
def test_each_quote_equals_the_hand_count(quote) -> None:
    sums = qm.check_size([_item(x.price, x.qty, x.discount_bp) for x in quote.lines])
    assert [amount_text(n) for n in sums.lines] == [x.amount for x in quote.lines]
    assert (amount_text(sums.subtotal), sums.state) == (quote.subtotal, qm.PRICED)


def test_there_are_twenty_quotes_and_each_line_shows_its_working() -> None:
    assert len(QUOTES) == 20
    assert all(x.working for q in QUOTES for x in q.lines) and all(q.working for q in QUOTES)


def test_the_hand_count_tells_the_wrong_rules_apart() -> None:
    """Half even, one late rounding and no discount each differ from the fixture. So a
    code with one of them is red above."""
    whole = qm.QTY_PARTS * qm.DISCOUNT_WHOLE

    def exact(i: qm.Item) -> int:
        return i.price * i.qty * (qm.DISCOUNT_WHOLE - i.discount_bp)

    def half_even(n: int) -> int:
        full, rest = divmod(n, whole)
        return full + (rest * 2 > whole or (rest * 2 == whole and full % 2 == 1))

    items = [[_item(x.price, x.qty, x.discount_bp) for x in q.lines] for q in QUOTES]
    want = [to_minor(q.subtotal) for q in QUOTES]
    even = [sum(half_even(exact(i)) for i in q) for q in items]
    late = [(sum(exact(i) for i in q) + whole // 2) // whole for q in items]
    full = [sum((i.price * i.qty + 500) // 1000 for i in q) for q in items]
    for wrong in (even, late, full):
        assert sum(a != b for a, b in zip(wrong, want, strict=True)) >= 3


def test_a_missing_price_gives_no_subtotal_and_never_zero() -> None:
    sums = qm.add_up([_item("10.00", "1", 0), _item(None, "2", 0)])
    assert sums == ((1000, None), None, qm.NEEDS_PRICE)
    assert qm.add_up([_item("0.00", "1", 0)]) == ((0,), 0, qm.PRICED)
    assert qm.add_up([]) == ((), None, qm.EMPTY)


@pytest.mark.parametrize(("raw", "parts"), [
    ("1", 1000), (1, 1000), ("2.335", 2335), ("0.5", 500), ("0.001", 1), ("12.50", 12500),
    ("999999999.999", 999999999999), ("007", 7000)])
def test_a_quantity_reads_to_thousandths(raw: object, parts: int) -> None:
    assert qm.qty_parts(raw) == parts


@pytest.mark.parametrize("raw", [
    0, "0", "0.000", "-1", -1, "+1", "1e3", "1.2345", "1000000000", "", " 1", "1 ", "1,000",
    ".5", "5.", 1.5, 2.0, True, None, "NaN", "Infinity", "१", "1\n"])
def test_a_quantity_that_is_not_one_is_refused(raw: object) -> None:
    assert qm.qty_parts(raw) is None


def test_a_quantity_writes_back_with_no_zero_at_the_end() -> None:
    assert [qm.qty_text(n) for n in (1000, 2335, 500, 1, 12500, 10000)] == [
        "1", "2.335", "0.5", "0.001", "12.5", "10"]


def test_a_sum_of_a_million_million_units_is_refused() -> None:
    """The bound is 10^12 units. One paisa less is legal."""
    top = qm.TOO_MUCH - 1
    assert top == 10**14 - 1
    assert qm.check_size([qm.Item(top, 1000, 0)]).subtotal == top
    with pytest.raises(qm.TooMuch) as one:
        qm.check_size([qm.Item(1, 1000, 0), qm.Item(top, 1001, 0)])
    assert one.value.line == 1
    # Exactly the bound is refused too, for a line and for the subtotal.
    with pytest.raises(qm.TooMuch) as line:
        qm.check_size([qm.Item(qm.TOO_MUCH, 1000, 0)])
    assert line.value.line == 0
    with pytest.raises(qm.TooMuch) as total:
        qm.check_size([qm.Item(top, 1000, 0), qm.Item(1, 1000, 0)])
    assert total.value.line is None
    # A line that waits for its price does not hide a line that is too large.
    with pytest.raises(qm.TooMuch):
        qm.check_size([qm.Item(None, 1000, 0), qm.Item(top, 1001, 0)])


def test_each_currency_of_a_price_has_the_same_minor_units() -> None:
    assert qm.MINOR == 10**crm_objects.MINOR_DIGITS


def test_each_pinned_gst_rate_has_its_basis_points() -> None:
    """Mutations: one decimal read as hundredths; no rate that reads as 0."""
    assert {x: qm.rate_bp(x) for x in crm_objects.GST_RATES} == {
        "0": 0, "0.1": 10, "0.25": 25, "1.5": 150, "3": 300, "5": 500, "12": 1200, "18": 1800,
        "28": 2800, "40": 4000}
    assert qm.rate_bp("100") == 10_000
    for raw in (None, "", "18%", "-1", "+5", "1e1", "18.", ".5", "0.125", "100.01", "१८", " 18",
                "18\n", 18, 18.0, True):
        assert qm.rate_bp(raw) is None, raw


def test_no_float_is_in_the_money_code() -> None:
    """The fence of "no float": no float literal, no `float(`, no true division, and no
    `round(` in the money rule and in the routes of a quote. One division is legal: the
    `Decimal` of a quantity on its way to the table."""
    for name, divisions in (("quote_money.py", 0), ("quote_tax.py", 0), ("quotes.py", 1)):
        tree = ast.parse((_CRM / name).read_text(encoding="utf-8"))
        nodes = list(ast.walk(tree))
        assert not [n for n in nodes if isinstance(n, ast.Constant) and isinstance(n.value, float)]
        assert not [n for n in nodes if isinstance(n, ast.Name) and n.id in ("float", "round")]
        assert len([n for n in nodes if isinstance(n, ast.Div)]) == divisions, name


def test_each_path_that_forgets_the_tags_forgets_the_quotes_too() -> None:
    """A deal that goes for good takes its quotes with it. `crm_quotes.deal_id` has no
    foreign key, so a new delete path must call both. Mutation: drop one call."""
    calls = {"tags": {}, "quotes": {}}
    for path in sorted(_CRM.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        for name, found in calls.items():
            n = len(re.findall(rf"await {name}\.forget\(", source))
            if n:
                found[path.name] = n
    assert calls["tags"] == calls["quotes"] == {
        "imports.py": 1, "records.py": 1, "recycle.py": 1, "sync_zoho.py": 1}
