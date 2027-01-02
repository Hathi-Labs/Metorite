"""Which price of a list a quantity gets (CRX 10k-1, task 7581). Hermetic.

Spec: ``project-docs/specs/crm_complete.md`` §16, "The slices of 10k". The answers stand in
``_crm_price_list_sums.py``, and a person counted each of them.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from itertools import permutations
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import Settings, get_settings
from acb_common.app_manifests import crm_objects
from fastapi import HTTPException
from gateway import table_file
from gateway.routes.crm import flags, price_lists, prices
from gateway.routes.crm.price_pick import Rule, pick
from gateway.routes.crm.quote_money import Item, line_minor

from tests.unit._crm_price_list_sums import LINES, RULES, STANDARD, Line

PID = "11111111-1111-1111-1111-111111111111"
LID = "22222222-2222-2222-2222-222222222222"
DAY = date(2027, 3, 10)


def _parts(raw: str) -> int:
    return int(Decimal(raw) * 1000)


def _minor(raw: str) -> int:
    return int(Decimal(raw) * 100)


def _rules(product: str) -> list[Rule]:
    return [Rule(name, _parts(qty), _minor(price), date.fromisoformat(start),
                 None if end is None else date.fromisoformat(end))
            for name, qty, price, start, end in RULES[product]]


@pytest.mark.parametrize("line", LINES, ids=lambda x: f"{x.product}-{x.qty}-{x.day}")
def test_each_line_has_the_price_that_a_person_counted(line: Line) -> None:
    """Mutations: ``>=`` for ``>`` at a step or at a last day; the newest rule of all
    quantities; the rule of the lowest price; a range with no end."""
    got = pick(_rules(line.product), _parts(line.qty), date.fromisoformat(line.day))
    assert (got.rule and got.rule.id) == line.rule, line.working
    assert got.from_qty == _parts(line.from_qty), line.working
    assert got.to_qty == (None if line.to_qty is None else _parts(line.to_qty)), line.working
    standard = STANDARD[line.product]
    price = got.rule.minor if got.rule else None if standard is None else _minor(standard)
    assert price == (None if line.price is None else _minor(line.price)), line.working
    amount = line_minor(Item(price, _parts(line.qty), int(Decimal(line.discount) * 100)))
    assert amount == (None if line.amount is None else _minor(line.amount)), line.working


def test_there_are_twenty_lines_or_more() -> None:
    assert len(LINES) >= 20


def test_the_order_of_the_rules_changes_nothing() -> None:
    rules = _rules("P")
    want = [pick(rules, _parts(q), DAY) for q in ("1", "100", "1000", "5000")]
    for some in permutations(rules):
        assert [pick(some, _parts(q), DAY) for q in ("1", "100", "1000", "5000")] == want


def test_the_range_holds_the_same_price_from_end_to_end() -> None:
    for product in RULES:
        rules = _rules(product)
        for qty in (1, 2499, 2500, 99_999, 100_000, 999_999, 1_000_000, 9_000_000):
            got = pick(rules, qty, DAY)
            assert got.from_qty <= qty and (got.to_qty is None or qty < got.to_qty)
            last = got.from_qty + 10**9 if got.to_qty is None else got.to_qty - 1
            for other in (max(got.from_qty, 1), last):
                assert pick(rules, other, DAY) == got


# ── The values of a rule ────────────────────────────────────────────────────


@pytest.mark.parametrize(("raw", "parts"), [
    (None, 0), (0, 0), ("0", 0), ("00", 0), ("0.000", 0), (100, 100_000), ("2.5", 2500), (" 2.335 ", 2335)])
def test_a_quantity_reads_to_thousandths(raw: Any, parts: int) -> None:
    assert price_lists._min_qty(raw) == parts


@pytest.mark.parametrize("raw", ["-1", "1e3", "2.3355", "1,000", "", "x", True, 2.5, -4])
def test_each_other_quantity_is_refused(raw: Any) -> None:
    with pytest.raises(HTTPException) as no:
        price_lists._min_qty(raw)
    assert (no.value.status_code, no.value.detail["code"]) == (422, "min_qty_invalid")


def test_the_slot_sorts_by_product_then_quantity_then_day() -> None:
    def slot(qty: int, day: str) -> str:
        return crm_objects.rule_slot(LID, PID, "INR", qty, day)

    want = [slot(0, "2027-01-01"), slot(2500, "2027-01-01"), slot(100_000, "2027-01-01"),
            slot(100_000, "2027-02-01"), slot(10**12 - 1, "2027-01-01")]
    assert sorted(want) == want and len(set(want)) == 5


def test_a_price_of_a_list_has_the_day_rules_of_a_price() -> None:
    data = price_lists.rule_data(LID, PID, 100, "INR", 2500, DAY, None, DAY)
    assert data == {
        "price_list": {"id": LID}, "product": {"id": PID}, "min_qty": 2500, "currency": "INR",
        "amount": {"minor": 100, "currency": "INR"}, "valid_from": "2027-03-10",
        "slot": f"{LID}|{PID}|INR|000000000002500|2027-03-10"}
    for start, end, code in ((date(2027, 3, 9), None, "price_in_past"),
                             (DAY, date(2027, 3, 9), "price_days")):
        with pytest.raises(HTTPException) as no:
            price_lists.rule_data(LID, PID, 100, "INR", 0, start, end, DAY)
        assert no.value.detail["code"] == code


# ── The file ────────────────────────────────────────────────────────────────


def _plan(*rows: list[Any]) -> Any:
    table = SimpleNamespace(headers=list(rows[0]), rows=[list(r) for r in rows[1:]], numbers=None)
    return prices.plan_rows(
        table, {"A": PID}, DAY, names=price_lists.IMPORT_NAMES,
        twin="product, currency, quantity and day",
        build=lambda pid, minor, currency, start, end, cell: price_lists.rule_data(
            LID, pid, minor, currency, price_lists._cell_qty(cell("min_qty")), start, end, DAY))


def test_a_file_gives_each_step_and_names_each_bad_row() -> None:
    rows, problems, missing = _plan(["SKU", "Price", "Qty"], ["A", "90", ""], ["A", "80", "100"],
                                    ["A", "70", "2.5"])
    assert [d["min_qty"] for _, d in rows] == [0, 100_000, 2500]
    assert (problems, missing) == ([], [])
    _, problems, _ = _plan(["SKU", "Price", "Min qty"], ["A", "90", "100"], ["A", "80", "100"],
                           ["A", "70", "1,000"], ["A", "70", "-5"], ["A", "70", "2.3355"],
                           ["Z", "1", "1"], ["A", "60", "10%"])
    assert [p.row for p in problems] == [3, 4, 5, 6, 7, 8]
    assert "Row 2 has a price of this product, currency, quantity and day" in problems[0].reason
    assert all("is not clear" in p.reason for p in (*problems[1:4], problems[5]))


@pytest.mark.parametrize("heads", [
    ["SKU", "Price", "Slab"], ["SKU", "Price", "Order qty"], ["SKU", "Price", "Break"],
    ["SKU", "Price", "Qty", "Min qty"], ["SKU", "Price", "Rate"], ["SKU", "Price", "Price (2)"]])
def test_a_heading_that_the_import_does_not_know_refuses_the_file(heads: list[str]) -> None:
    """⚠️ The bulk price of a dropped column would hold for one piece. Mutations: only the
    unknown ones; only the repeated ones."""
    with pytest.raises(HTTPException) as no:
        price_lists._check_headings(heads)
    assert no.value.detail["code"] == "columns_unknown"
    assert heads[-1] in no.value.detail["message"]


def test_the_usual_headings_of_a_price_file_pass() -> None:
    for qty in ("From qty", "Minimum order quantity", "Min. quantity", "MOQ", "Quantity (from)"):
        price_lists._check_headings(["SKU", "Product name", "Unit", "Price", qty, "Starts", "Ends"])
        assert "min_qty" in table_file.match_headers([qty], price_lists.IMPORT_NAMES).values()


def test_the_reader_of_the_standard_prices_ignores_a_quantity_column() -> None:
    """⚠️ It has no step. So two rows of one product are a repeat there, as before."""
    assert "min_qty" not in prices.IMPORT_NAMES
    assert set(table_file.match_headers(["SKU", "Price", "MOQ"], price_lists.IMPORT_NAMES).values()
               ) == {"sku", "amount", "min_qty"}


# ── The flag and the objects ────────────────────────────────────────────────


def test_the_flag_ships_empty_and_needs_the_quotes(monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.unit._crm_fakes import crm_switch_on

    assert Settings.model_fields["crm_price_lists_orgs"].default == ""
    crm_switch_on(monkeypatch, "*")
    needs = ("crm_products_orgs", "crm_prices_orgs", "crm_quotes_orgs", "crm_price_lists_orgs")
    for flag in needs:
        monkeypatch.setattr(get_settings(), flag, "acme", raising=False)
    assert flags.price_lists_allowed("acme") and not flags.price_lists_allowed("globex")
    for flag in needs:
        monkeypatch.setattr(get_settings(), flag, "", raising=False)
        assert not flags.price_lists_allowed("acme"), flag
        monkeypatch.setattr(get_settings(), flag, "acme", raising=False)


def test_the_price_lists_wait_for_room_and_leave_the_price_alone() -> None:
    """⚠️ A new field on ``price`` stops a gateway of the release before (503)."""
    assert crm_objects.WAIT_FOR_ROOM == ("price", "price_list", "price_rule")
    assert [f["key"] for f in crm_objects.PRICE_OBJECT["fields"]] == [
        "product", "amount", "currency", "valid_from", "valid_to", "slot"]
    assert price_lists._HOT == 5
