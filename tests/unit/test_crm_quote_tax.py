"""CRX 10g-6b (task 7508): the tax rule of a quote. Pure, with no database.

Spec: ``project-docs/specs/crm_complete.md`` §16 10g, "The tax rule". Each amount to compare
with comes from ``_crm_quote_tax_sums.py``, counted by hand.

Mutations that must go red: half even, a rounding for each line, IGST split in two halves, a
rate of 0 that reads as none, and each reason of ``REASONS`` that is dropped.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("fastapi")

from acb_common.app_manifests import crm_objects
from gateway.places_data import GSTIN_STATES, STATE_NAME
from gateway.routes.crm import quote_tax as qt
from gateway.routes.crm.prices import amount_text, to_minor
from gateway.routes.crm.quote_money import rate_bp

from tests.unit._crm_quote_tax_sums import QUOTES

BLANK = dict.fromkeys(("name", "address", "state_code", "pin", "gstin"), "")
MH, KA = "27AAPFU0939F1ZV", "29AAGCB7383J1Z4"


def _lines(*pairs: tuple[str | None, str | None]) -> list[qt.Line]:
    return [qt.Line(None if a is None else to_minor(a), None if r is None else rate_bp(r))
            for a, r in pairs]


def _tax(lines: Any, **more: Any) -> qt.Tax | str:
    return qt.work_out(lines, **{"currency": "INR", "seller": "MH", "place": "MH", "off": False,
                                 **more})


@pytest.mark.parametrize("quote", QUOTES, ids=lambda q: q.name)
def test_each_quote_equals_the_hand_count(quote) -> None:
    got = _tax(_lines(*quote.lines), place="MH" if quote.one_state else "KA")
    assert isinstance(got, qt.Tax)
    names = ("CGST", "SGST") if quote.one_state else ("IGST",)
    assert [(r.name, r.rate, amount_text(r.value), amount_text(r.amount)) for r in got.rows] == [
        (name, x.rate, x.value, x.tax) for x in quote.taxes for name in names]
    assert amount_text(got.total) == quote.total


def test_there_are_twenty_quotes_and_each_tax_shows_its_working() -> None:
    assert len(QUOTES) == 20 and len({q.name for q in QUOTES}) == 20
    assert all(q.working for q in QUOTES) and all(x.working for q in QUOTES for x in q.taxes)
    used = {rate for q in QUOTES for _, rate in q.lines}
    assert used == set(crm_objects.GST_RATES) - {"12", "28"}


def test_the_hand_count_tells_the_wrong_rules_apart() -> None:
    """Half even, a rounding for each line, and two halves of one rounded tax each differ
    from the fixture. So a code with one of them is red above."""
    def half_up(n: int, whole: int) -> int:
        return (n + whole // 2) // whole

    def half_even(n: int, whole: int) -> int:
        full, rest = divmod(n, whole)
        return full + (rest * 2 > whole or (rest * 2 == whole and full % 2 == 1))

    def total(quote: Any, rule: str) -> int:
        lines = _lines(*quote.lines)
        parts, whole = (2, 20_000) if quote.one_state else (1, 10_000)
        groups: dict[int, int] = {}
        for x in lines:
            groups[x.gst_bp] = groups.get(x.gst_bp, 0) + x.amount
        if rule == "even":
            tax = parts * sum(half_even(t * bp, whole) for bp, t in groups.items())
        elif rule == "line":
            tax = parts * sum(half_up(x.amount * x.gst_bp, whole) for x in lines)
        else:
            tax = sum(half_up(t * bp, 10_000) for bp, t in groups.items())
        return sum(groups.values()) + tax

    for rule in ("even", "line", "split"):
        wrong = [q.name for q in QUOTES if total(q, rule) != to_minor(q.total)]
        assert len(wrong) >= 3, (rule, wrong)


GOOD = (("100.00", "18"), ("50.00", "5"))


@pytest.mark.parametrize(("lines", "more", "why"), [
    (GOOD, {"off": True}, qt.OFF),
    (GOOD, {"currency": "USD"}, qt.OTHER_CURRENCY),
    *[(GOOD, {"seller": x}, qt.NO_SELLER) for x in (None, "", "ka", "97")],
    ((*GOOD, (None, "18")), {}, qt.NEEDS_PRICE),
    ((), {}, qt.NEEDS_PRICE),
    *[(GOOD, {"place": x}, qt.NO_PLACE) for x in (None, "", "ka", "97")],
    *[(GOOD, {"seller": x, "place": x}, qt.UNION_TERRITORY) for x in ("AN", "CH", "DH", "LA", "LD")],
    ((*GOOD, ("1.00", None)), {}, qt.NO_RATE),
    ((*GOOD, ("0.00", None)), {}, qt.NO_RATE),
    ((*GOOD, ("1.00", "12")), {}, qt.OLD_RATE),
    ((*GOOD, ("1.00", "28")), {}, qt.OLD_RATE),
])
def test_a_doubt_gives_no_sum_and_its_reason(lines: Any, more: Any, why: str) -> None:
    assert isinstance(_tax(_lines(*GOOD)), qt.Tax), "the good case has a sum"
    assert _tax(_lines(*lines), **more) == why and why in qt.REASONS


def test_the_first_reason_wins_in_the_order_of_the_list() -> None:
    """A member reads one reason. Each case here drops the first one that was true."""
    lines = [qt.Line(None, None), qt.Line(1, None), qt.Line(1, 1200)]
    state: dict[str, Any] = {"off": True, "currency": "USD", "seller": None, "place": None}
    said = [_tax(lines, **state)]
    for fix in ({"off": False}, {"currency": "INR"}, {"seller": "LA"}):
        state |= fix
        said.append(_tax(lines, **state))
    lines[0] = qt.Line(1, None)
    said.append(_tax(lines, **state))
    state["place"] = "LA"
    said.append(_tax(lines, **state))
    state["place"] = "MH"
    said.append(_tax(lines, **state))
    said.append(_tax([x._replace(gst_bp=1200) for x in lines], **state))
    assert tuple(said) == qt.REASONS


@pytest.mark.parametrize(("seller", "place"), [("CH", "MH"), ("MH", "CH"), ("AN", "LD")])
def test_a_sale_into_or_out_of_a_union_territory_has_igst(seller: str, place: str) -> None:
    got = _tax(_lines(*GOOD), seller=seller, place=place)
    assert {r.name for r in got.rows} == {"IGST"}


def test_a_union_territory_with_a_legislature_has_sgst() -> None:
    for place in ("DL", "JK", "PY"):
        assert {r.name for r in _tax(_lines(*GOOD), seller=place, place=place).rows} == {
            "CGST", "SGST"}


def test_each_gstin_names_its_state_and_97_none() -> None:
    assert {qt.seller_state(code + MH[2:]) for code in GSTIN_STATES} == set(STATE_NAME)
    assert qt.seller_state("97" + MH[2:]) is None and qt.seller_state("") is None


@pytest.mark.parametrize(("bill", "ship", "codes", "place"), [
    # A state that its GSTIN does not name, on each side, and the code 97.
    ({"state_code": "MH", "gstin": KA}, {}, (), None),
    ({"state_code": "MH", "gstin": MH}, {"state_code": "MH", "gstin": KA}, ("8485",), None),
    ({"state_code": "MH", "gstin": "97" + MH[2:]}, {}, (), None),
    ({"state_code": "MH", "gstin": KA}, {"state_code": "GJ", "gstin": "24" + MH[2:]}, ("8485",), None),
    # An address with text and no state, on each side.
    ({"address": "1 Dock Road, Dubai"}, {"state_code": "MH"}, ("8485",), None),
    ({"pin": "411001"}, {"state_code": "MH"}, ("8485",), None),
    ({"state_code": "MH"}, {"address": "1 Dock Road, Dubai"}, ("8485",), None),
    ({"state_code": "MH"}, {"name": "Meena"}, ("8485",), None),
    # A name alone is no address, so the one address settles it.
    ({"name": "Asha"}, {"state_code": "KA"}, ("8485",), "KA"),
    # ⚠️ A name or a GSTIN on the delivery side alone can be another person.
    ({}, {"state_code": "KA"}, ("8485",), "KA"),
    ({}, {"state_code": "KA", "name": "Meena"}, ("8485",), None),
    ({}, {"state_code": "KA", "gstin": KA}, ("8485",), None),
    ({"state_code": "MH"}, {"state_code": "KA", "name": "Meena"}, ("8485",), None),
    ({"name": "Meena"}, {"state_code": "KA", "name": " meena "}, ("8485",), "KA"),
    # A service, or a line with no code, never settles it: 9954 is work on a building.
    ({"state_code": "KA"}, {}, ("995411",), None),
    ({}, {"state_code": "KA"}, ("995411",), None),
    ({"state_code": "MH"}, {"state_code": "KA"}, ("8485",), "KA"),
    ({"state_code": "MH"}, {"state_code": "KA"}, ("8485", "998713"), None),
    ({"state_code": "MH"}, {"state_code": "KA"}, ("8485", None), None),
    ({"state_code": "MH"}, {"state_code": "KA"}, ("",), None),
    ({"state_code": "MH"}, {"state_code": "MH"}, ("998713",), None),
    ({"state_code": "MH"}, {}, (None,), None),
    ({"state_code": "MH"}, {"state_code": "MH", "name": "Meena"}, ("8485",), "MH"),
    ({}, {}, ("8485",), None),
])
def test_the_place_of_supply(bill: Any, ship: Any, codes: Any, place: str | None) -> None:
    """The cases with two persons are in ``test_crm_quote_document.py``."""
    assert qt.place_of_supply({**BLANK, **bill}, {**BLANK, **ship}, codes) == place
