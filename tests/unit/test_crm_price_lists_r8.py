"""The price lists of a company (CRX 10k-1, task 7581), on a real Postgres (R8).

Spec: ``project-docs/specs/crm_complete.md`` §16, "The slices of 10k". Each test calls the real
``/crm`` router as the non-privileged app role. "Today" is a fixed day.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

import pytest
from acb_common import get_settings

from tests.unit.test_crm_product_r8 import _admin, _call, _member
from tests.unit.test_crm_quotes_r8 import _no, _ok, _price, _product, _today, qs  # noqa: F401
from tests.unit.test_crm_recycle_r8 import _run, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

L = "/crm/price-lists"
ANY = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def pl(qs, monkeypatch):
    monkeypatch.setattr(get_settings(), "crm_price_lists_orgs", "*", raising=False)
    _today(monkeypatch, date(2027, 3, 10))
    return qs


async def _list(p: Any, org: str, name: str = "Dealers") -> dict[str, Any]:
    return await _ok(p, _admin(org), "POST", L, {"name": name}, 201)


async def _rule(p: Any, org: str, list_id: str, product: str, amount: str = "90",
                status: int = 201, **more: Any) -> Any:
    return await _ok(p, _admin(org), "POST", f"{L}/{list_id}/rules",
                     {"product_id": product, "amount": amount, "currency": "INR", **more}, status)


def _objects(p: Any, org: str) -> set[str]:
    return {r[0] for r in _run(
        p, "SELECT o.name FROM studio_objects o JOIN apps a ON a.id = o.package_id "
           "WHERE a.organization_id = CAST(:o AS uuid) AND a.owner_email = 'system:crm'", o=org)}


def _records(p: Any, org: str) -> list[tuple[str, str]]:
    """Each record of the two objects, as text, as the superuser."""
    return [(str(r[0]), str(r[1])) for r in _run(
        p, "SELECT r.id::text, to_jsonb(r)::text FROM studio_records r "
           "JOIN studio_objects o ON o.id = r.object_id JOIN apps a ON a.id = o.package_id "
           "WHERE a.organization_id = CAST(:o AS uuid) AND a.owner_email = 'system:crm' "
           "AND o.name IN ('price_list', 'price_rule') ORDER BY r.id", o=org)]


async def _paths(list_id: str, rule_id: str, product: str) -> tuple[tuple[str, str, Any], ...]:
    """Each write, with a body that is right."""
    at = "2027-03-10T00:00:00+00:00"
    return (("POST", L, {"name": "Other"}),
            ("PATCH", f"{L}/{list_id}", {"updated_at": at, "name": "Other"}),
            ("POST", f"{L}/{list_id}/rules",
             {"product_id": product, "amount": "1", "currency": "INR"}),
            ("POST", f"{L}/{list_id}/import", None),
            ("PATCH", f"/crm/price-rules/{rule_id}", {"updated_at": at, "amount": "1"}),
            ("DELETE", f"/crm/price-rules/{rule_id}", None))


# ── 1. Who writes ───────────────────────────────────────────────────────────


async def test_r8_an_admin_makes_a_list_and_a_member_only_reads_it(pl, app_engine) -> None:
    """Mutations: a write route with no admin gate; a read that needs an admin."""
    o = pl.org_a
    product = await _product(pl, o)
    made = await _list(pl, o)
    base = await _rule(pl, o, made["id"], product, "90.00")
    step = await _rule(pl, o, made["id"], product, "80", min_qty="100", valid_to="2027-12-31")
    later = await _rule(pl, o, made["id"], product, "70", min_qty="100", valid_from="2027-04-01")
    assert (base["min_qty"], base["valid_from"], base["valid_to"], base["state"]) == (
        None, "2027-03-10", None, "started")
    assert (step["min_qty"], step["amount"], later["state"]) == ("100", "80.00", "later")
    said = await _ok(pl, _member(o), "GET", f"{L}/{made['id']}/rules")
    assert [r["id"] for r in said["rules"]] == [base["id"], step["id"], later["id"]]
    assert said["products"][product]["name"] == "3D printer" and said["next_offset"] is None
    assert said["can_edit"] is False
    listed = await _ok(pl, _member(o), "GET", L)
    assert [(x["name"], listed["can_edit"]) for x in listed["price_lists"]] == [("Dealers", False)]
    assert (await _ok(pl, _admin(o), "GET", L))["can_edit"] is True
    before = _records(pl, o)
    for method, path, body in await _paths(made["id"], later["id"], product):
        assert (await _call(pl, _member(o), method, path, body)).status_code == 403, path
    assert _records(pl, o) == before


async def test_r8_a_mirror_crm_reads_and_writes_nothing(pl, app_engine) -> None:
    """Mutation: a write with no guard."""
    o = pl.org_a
    product = await _product(pl, o)
    made = await _list(pl, o)
    rule = await _rule(pl, o, made["id"], product, valid_from="2027-04-01")
    assert (await _ok(pl, _admin(o), "GET", "/crm/mode"))["price_lists"] is True
    before = _records(pl, o)
    _run(pl, "UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = CAST(:o AS uuid)",
         o=o)
    try:
        for method, path, body in await _paths(made["id"], rule["id"], product):
            if path.endswith("/import"):
                r = await _file(pl, o, made["id"], b"SKU,Price\nx,1\n")
                assert (r.status_code, r.json()["detail"]["code"]) == (409, "mirror_mode_create")
                continue
            await _no(pl, _admin(o), method, path, body, 409, "mirror_mode_create")
        assert _records(pl, o) == before
        assert len((await _ok(pl, _member(o), "GET", f"{L}/{made['id']}/rules"))["rules"]) == 1
        assert "price_lists" not in await _ok(pl, _admin(o), "GET", "/crm/mode")
    finally:
        _run(pl, "UPDATE crm_settings SET mode = 'native' "
                 "WHERE organization_id = CAST(:o AS uuid)", o=o)


# ── 2. The names ────────────────────────────────────────────────────────────


async def test_r8_two_lists_never_have_one_name(pl, app_engine) -> None:
    """Mutations: a name that the store compares by case; a rename with no version check."""
    o = pl.org_a
    one, two = await _list(pl, o, "  Dealers   India "), await _list(pl, o, "Export")
    assert one["name"] == "Dealers India"
    await _no(pl, _admin(o), "POST", L, {"name": "dealers india"}, 409, "price_list_name_taken")
    path = f"{L}/{two['id']}"
    await _no(pl, _admin(o), "PATCH", path,
              {"updated_at": two["updated_at"], "name": "DEALERS INDIA"}, 409,
              "price_list_name_taken")
    now = await _ok(pl, _admin(o), "PATCH", path,
                    {"updated_at": two["updated_at"], "name": "Abroad"})
    await _no(pl, _admin(o), "PATCH", path, {"updated_at": two["updated_at"], "name": "X1"}, 409,
              "price_list_changed")
    same = await _ok(pl, _admin(o), "PATCH", path, {"updated_at": now["updated_at"],
                                                    "name": "Abroad"})
    assert same == now
    listed = (await _ok(pl, _admin(o), "GET", L))["price_lists"]
    assert [x["name"] for x in listed] == ["Abroad", "Dealers India"]
    for bad in ("", "  ", "--", "x" * 81, "a\u200bb"):
        await _no(pl, _admin(o), "POST", L, {"name": bad}, 422, "price_list_name")
    # Another company takes the same name.
    await _list(pl, pl.org_b, "Abroad")


async def test_r8_a_company_has_a_limit_of_lists(pl, app_engine, monkeypatch) -> None:
    """Two admins at the last place: one gets it. Mutation: a count with no lock."""
    from gateway.routes.crm import price_lists

    monkeypatch.setattr(price_lists, "MAX_LISTS", 2)
    await _list(pl, pl.org_a, "One")
    got = await asyncio.gather(*(
        _call(pl, _admin(pl.org_a), "POST", L, {"name": n}) for n in ("Two", "Three")))
    assert sorted(r.status_code for r in got) == [201, 409]
    await _no(pl, _admin(pl.org_a), "POST", L, {"name": "Four"}, 409, "too_many_price_lists")


# ── 3. The past never changes ───────────────────────────────────────────────


async def _picks(p: Any, org: str, list_id: str, days: list[date]) -> list[Any]:
    """The price of each day for three quantities, from the stored records."""
    from gateway.routes.crm.price_pick import Rule, pick

    rules = []
    for r in (await _ok(p, _admin(org), "GET", f"{L}/{list_id}/rules"))["rules"]:
        rules.append(Rule(r["id"], int(float(r["min_qty"] or 0) * 1000),
                          int(r["amount"].replace(".", "")), date.fromisoformat(r["valid_from"]),
                          r["valid_to"] and date.fromisoformat(r["valid_to"])))
    return [(got.rule and got.rule.minor, got.from_qty, got.to_qty)
            for d in days for q in (1_000, 100_000, 1_000_000) for got in (pick(rules, q, d),)]


async def test_r8_a_started_price_changes_only_its_last_day(pl, app_engine, monkeypatch) -> None:
    """Mutations: no check of the start; a last day in the past; a delete of a price of before
    today; an ended price that lives again."""
    o = pl.org_a
    product = await _product(pl, o)
    made = (await _list(pl, o))["id"]
    base = await _rule(pl, o, made, product, "90")
    step = await _rule(pl, o, made, product, "80", min_qty=100)
    # Ten days later.
    _today(monkeypatch, date(2027, 3, 20))
    days = [date(2027, 3, d) for d in range(9, 20)]
    before, stored = await _picks(pl, o, made, days), dict(_records(pl, o))
    assert before[3:6] == [(9000, 0, 100_000), (8000, 100_000, None), (8000, 100_000, None)]
    path = f"/crm/price-rules/{step['id']}"
    at = {"updated_at": step["updated_at"]}
    for change in ({"amount": "1"}, {"currency": "USD"}, {"min_qty": 50}, {"min_qty": None},
                   {"valid_from": "2027-04-01"}, {"amount": "80", "valid_to": "2027-03-31"}):
        await _no(pl, _admin(o), "PATCH", path, {**at, **change}, 409, "rule_started")
    await _no(pl, _admin(o), "PATCH", path, {**at, "valid_to": "2027-03-19"}, 422, "price_in_past")
    await _no(pl, _admin(o), "DELETE", path, None, 409, "rule_started")
    for start in ("2027-03-19", "2027-03-10"):
        await _no(pl, _admin(o), "POST", f"{L}/{made}/rules",
                  {"product_id": product, "amount": "1", "currency": "INR", "min_qty": 7,
                   "valid_from": start}, 422, "price_in_past")
    assert dict(_records(pl, o)) == stored
    # The last day moves, and goes away again. Then it is today, and a new price takes over.
    for last in ("2027-03-25", None, "2027-03-20"):
        now = await _ok(pl, _admin(o), "PATCH", path, {**at, "valid_to": last})
        assert now["valid_to"] == last
        at = {"updated_at": now["updated_at"]}
    await _rule(pl, o, made, product, "75", min_qty=100, valid_from="2027-03-21")
    await _rule(pl, o, made, product, "60", min_qty=1000)
    assert await _picks(pl, o, made, days) == before, "each past day has its price"
    _today(monkeypatch, date(2027, 3, 21))
    for change in ({"valid_to": "2027-04-30"}, {"valid_to": None}, {"amount": "1"}):
        await _no(pl, _admin(o), "PATCH", path, {**at, **change}, 409, "rule_ended")
    await _no(pl, _admin(o), "DELETE", path, None, 409, "rule_started")
    assert (await _picks(pl, o, made, [date(2027, 3, 21)]))[1][0] == 7500
    assert dict(_records(pl, o))[base["id"]] == stored[base["id"]]


async def test_r8_a_wrong_price_of_today_changes_or_goes(pl, app_engine, monkeypatch) -> None:
    """Else a typing mistake sells until midnight. Mutation: a start of today that is fixed."""
    o = pl.org_a
    product = await _product(pl, o)
    made = (await _list(pl, o))["id"]
    rule = await _rule(pl, o, made, product, "9.00", min_qty=100)
    path = f"/crm/price-rules/{rule['id']}"
    now = await _ok(pl, _admin(o), "PATCH", path,
                    {"updated_at": rule["updated_at"], "amount": "900", "min_qty": "10"})
    assert (now["amount"], now["min_qty"], now["valid_from"]) == ("900.00", "10", "2027-03-10")
    await _ok(pl, _admin(o), "DELETE", path, None, 204)
    assert len(_records(pl, o)) == 1, "only the list"


async def test_r8_a_write_that_waits_over_midnight_changes_no_past_day(
        pl, app_engine, monkeypatch) -> None:
    """The day turns while the write waits for the lock. Mutation: a day that the route reads
    before the lock."""
    from gateway.studio import objects_store

    o, after = pl.org_a, date(2027, 3, 11)
    product = await _product(pl, o)
    made = (await _list(pl, o))["id"]
    rule = await _rule(pl, o, made, product)
    before = _records(pl, o)
    row, package = objects_store.lock_record, objects_store.lock_package

    async def late_row(*a: Any, **k: Any) -> Any:
        got = await row(*a, **k)
        _today(monkeypatch, after)
        return got

    async def late_package(*a: Any, **k: Any) -> Any:
        got = await package(*a, **k)
        _today(monkeypatch, after)
        return got

    monkeypatch.setattr(objects_store, "lock_record", late_row)
    monkeypatch.setattr(objects_store, "lock_package", late_package)
    path = f"/crm/price-rules/{rule['id']}"
    for method, body in (("PATCH", {"updated_at": rule["updated_at"], "amount": "1"}),
                         ("DELETE", None)):
        _today(monkeypatch, date(2027, 3, 10))
        await _no(pl, _admin(o), method, path, body, 409, "rule_started")
    assert _records(pl, o) == before
    # A new price with no start day starts on the new day, and one of yesterday is refused.
    _today(monkeypatch, date(2027, 3, 10))
    assert (await _rule(pl, o, made, product, min_qty=5))["valid_from"] == "2027-03-11"
    _today(monkeypatch, date(2027, 3, 10))
    await _no(pl, _admin(o), "POST", f"{L}/{made}/rules", {
        "product_id": product, "amount": "1", "currency": "INR", "min_qty": 6,
        "valid_from": "2027-03-10"}, 422, "price_in_past")
    sku = (await _ok(pl, _admin(o), "GET", "/crm/products"))["products"][0]["sku"]
    _today(monkeypatch, date(2027, 3, 10))
    r = await _file(pl, o, made, f"SKU,Price,Starts\n{sku},1,2027-03-10\n".encode())
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "rows_refused")


async def test_r8_a_price_that_has_not_started_changes_and_goes(pl, app_engine) -> None:
    """Mutations: a slot that stays as it was; a stale change that passes."""
    o = pl.org_a
    product = await _product(pl, o)
    made = (await _list(pl, o))["id"]
    rule = await _rule(pl, o, made, product, valid_from="2027-04-01", valid_to="2027-06-30")
    path = f"/crm/price-rules/{rule['id']}"
    now = await _ok(pl, _admin(o), "PATCH", path, {
        "updated_at": rule["updated_at"], "amount": "85.50", "min_qty": "2.5", "valid_to": None,
        "currency": "USD", "valid_from": "2027-04-02"})
    assert (now["amount"], now["min_qty"], now["valid_to"], now["currency"], now["valid_from"]
            ) == ("85.50", "2.5", None, "USD", "2027-04-02")
    await _no(pl, _admin(o), "PATCH", path, {"updated_at": rule["updated_at"], "amount": "1"},
              409, "rule_changed")
    await _no(pl, _admin(o), "PATCH", path,
              {"updated_at": now["updated_at"], "valid_from": "2027-03-01"}, 422, "price_in_past")
    # The slot moved too, so the old step is free and the new one is taken.
    await _rule(pl, o, made, product, valid_from="2027-04-01")
    await _no(pl, _admin(o), "POST", f"{L}/{made}/rules", {
        "product_id": product, "amount": "1", "currency": "USD", "min_qty": "2.5",
        "valid_from": "2027-04-02"}, 409, "rule_taken")
    await _ok(pl, _admin(o), "DELETE", path, None, 204)
    await _no(pl, _admin(o), "DELETE", path, None, 404, "rule_not_found")
    assert len(_records(pl, o)) == 2


# ── 4. The file ─────────────────────────────────────────────────────────────


async def _file(p: Any, org: str, list_id: str, content: bytes, user: Any = None) -> Any:
    from tests.unit.test_crm_prices_r8 import _call as send

    return await send(p, user or _admin(org), "POST", f"{L}/{list_id}/import", content=content)


async def test_r8_a_file_comes_in_all_or_nothing(pl, app_engine) -> None:
    """Mutations: a bad row that only drops; a file that writes the standard price."""
    o = pl.org_a
    product = await _product(pl, o)
    sku = (await _ok(pl, _admin(o), "GET", "/crm/products"))["products"][0]["sku"]
    made = (await _list(pl, o))["id"]
    good = f"SKU,Price,Min qty,Ends\n{sku},90,,\n{sku},80,100,2027-12-31\n{sku},72.50,1000,\n"
    refused = await _file(pl, o, made, (good + f"{sku},1,1000,\n").encode())
    assert refused.status_code == 422 and refused.json()["detail"]["problems"][0]["row"] == 5
    assert len(_records(pl, o)) == 1, "only the list"
    standard = await _ok(pl, _admin(o), "GET", f"/crm/prices?product={product}")
    done = await _file(pl, o, made, good.encode())
    assert (done.status_code, done.json()) == (201, {"added": 3, "rows": 3})
    rules = (await _ok(pl, _admin(o), "GET", f"{L}/{made}/rules"))["rules"]
    assert [(r["min_qty"], r["amount"], r["valid_to"]) for r in rules] == [
        (None, "90.00", None), ("100", "80.00", "2027-12-31"), ("1000", "72.50", None)]
    said = _run(pl, "SELECT summary FROM crm_change_log WHERE entity_id = :i "
                    "AND summary LIKE '%3 prices%'", i=made)
    assert len(said) == 1, "one row of the Change history for the file"
    again = await _file(pl, o, made, good.encode())
    assert (again.status_code, again.json()["detail"]["code"]) == (409, "rule_taken")
    assert len(_records(pl, o)) == 4
    assert await _ok(pl, _admin(o), "GET", f"/crm/prices?product={product}") == standard
    assert (await _file(pl, o, made, good.encode(), _member(o))).status_code == 403
    odd = await _file(pl, o, made, f"SKU,Price,Slab\n{sku},80,100\n".encode())
    assert (odd.status_code, odd.json()["detail"]["code"]) == (422, "columns_unknown")
    none = await _file(pl, o, made, b"SKU,Name\nA,x\n")
    assert none.json()["detail"]["code"] == "columns_missing"


async def test_r8_a_list_reads_in_pages_by_product(pl, app_engine, monkeypatch) -> None:
    from gateway.routes.crm import price_lists

    o = pl.org_a
    one, two = await _product(pl, o), await _product(pl, o)
    made, other = (await _list(pl, o))["id"], (await _list(pl, o, "Export"))["id"]
    for product in (one, two):
        for qty in (1000, 10, 200):
            await _rule(pl, o, made, product, min_qty=qty)
    await _rule(pl, o, other, one)
    monkeypatch.setattr(price_lists, "PAGE", 4)
    first = await _ok(pl, _member(o), "GET", f"{L}/{made}/rules")
    rest = await _ok(pl, _member(o), "GET", f"{L}/{made}/rules?offset={first['next_offset']}")
    both = first["rules"] + rest["rules"]
    assert rest["next_offset"] is None and len(both) == 6
    assert [(r["product_id"], r["min_qty"]) for r in both] == [
        (p, q) for p in sorted((one, two)) for q in ("10", "200", "1000")]
    assert (first["more"], rest["more"]) == (True, False)
    monkeypatch.setattr(price_lists, "MAX_OFFSET", 3)
    long = await _ok(pl, _member(o), "GET", f"{L}/{made}/rules")
    assert (long["more"], long["next_offset"]) == (True, None)
    only = await _ok(pl, _member(o), "GET", f"{L}/{made}/rules?product={two}")
    assert {r["product_id"] for r in only["rules"]} == {two} and len(only["rules"]) == 3


# ── 5. Two organizations ────────────────────────────────────────────────────


async def test_r8_company_b_never_meets_a_list_of_company_a(pl, app_engine) -> None:
    """Mutation: a read of the store with no package of the bound org."""
    a, b = pl.org_a, pl.org_b
    product, foreign = await _product(pl, a), await _product(pl, b)
    made = (await _list(pl, a))["id"]
    rule = (await _rule(pl, a, made, product, valid_from="2027-04-01"))["id"]
    own = (await _list(pl, b, "Theirs"))["id"]
    await _rule(pl, b, own, foreign, "55")
    before = _records(pl, a)
    assert [x["id"] for x in (await _ok(pl, _admin(b), "GET", L))["price_lists"]] == [own]
    assert [r["amount"] for r in (await _ok(
        pl, _admin(b), "GET", f"{L}/{own}/rules"))["rules"]] == ["55.00"]
    await _no(pl, _admin(b), "GET", f"{L}/{made}/rules", None, 404, "price_list_not_found")
    for method, path, body in (await _paths(made, rule, foreign))[1:]:
        if path.endswith("/import"):
            assert (await _file(pl, b, made, b"SKU,Price\nx,1\n")).status_code == 404
            continue
        assert (await _call(pl, _admin(b), method, path, body)).status_code == 404, path
    # A product of company A in a list of company B.
    await _no(pl, _admin(b), "POST", f"{L}/{own}/rules",
              {"product_id": product, "amount": "1", "currency": "INR"}, 404, "product_not_found")
    assert _records(pl, a) == before


# ── 6. Dark, and no room ────────────────────────────────────────────────────


async def test_r8_with_the_flag_off_nothing_is_there(pl, app_engine, monkeypatch) -> None:
    """Mutation: a price route that asks for the price lists."""
    o = pl.org_a
    monkeypatch.setattr(get_settings(), "crm_price_lists_orgs", "", raising=False)
    product = await _product(pl, o)
    await _price(pl, o, product, "5", "USD")
    assert _objects(pl, o) == {"product", "price"}
    assert "price_lists" not in await _ok(pl, _admin(o), "GET", "/crm/mode")
    for method, path, body in (("GET", L, None), ("GET", f"{L}/{ANY}/rules", None),
                               *await _paths(ANY, ANY, product)):
        assert (await _call(pl, _admin(o), method, path, body)).status_code == 404, path
    assert _objects(pl, o) == {"product", "price"}
    off = [await _ok(pl, _admin(o), "GET", p) for p in ("/crm/products",
                                                        f"/crm/prices?product={product}")]
    # On, and the answers of before stay.
    monkeypatch.setattr(get_settings(), "crm_price_lists_orgs", "*", raising=False)
    made = (await _list(pl, o))["id"]
    rule = (await _rule(pl, o, made, product, "1"))["id"]
    assert _objects(pl, o) == {"product", "price", "price_list", "price_rule"}
    assert off == [await _ok(pl, _admin(o), "GET", p) for p in (
        "/crm/products", f"/crm/prices?product={product}")]
    # Off again: the lists stay, and each other route works.
    monkeypatch.setattr(get_settings(), "crm_price_lists_orgs", "", raising=False)
    kept = _records(pl, o)
    # ⚠️ With a list and a price that exist, so each 404 is the one of the flag.
    for method, path, body in (("GET", f"{L}/{made}/rules", None),
                               *await _paths(made, rule, product)):
        r = await _call(pl, _admin(o), method, path, body)
        assert (r.status_code, r.json()["detail"]) == (404, "Not Found"), path
    await _product(pl, o)
    assert _records(pl, o) == kept and len(kept) == 2


async def test_r8_an_org_with_no_room_keeps_its_prices(pl, app_engine, monkeypatch) -> None:
    from gateway.studio import objects_store

    o = pl.org_a
    product = await _product(pl, o)
    held = int(_run(pl, "SELECT count(*) FROM studio_object_fields WHERE hot "
                        "AND organization_id = CAST(:o AS uuid)", o=o)[0][0])
    # Room for the list, and not for its prices.
    monkeypatch.setattr(objects_store, "MAX_HOT_PER_ORG", held + 4)
    said = await _no(pl, _admin(o), "POST", L, {"name": "Dealers"}, 409, "catalog_no_room")
    assert "5 hot fields" in said["message"]
    await _no(pl, _admin(o), "GET", L, None, 409, "catalog_no_room")
    await _price(pl, o, product, "5", "USD")
    monkeypatch.setattr(objects_store, "MAX_HOT_PER_ORG", held + 5)
    await _list(pl, o)


# ── 7. The Change history ───────────────────────────────────────────────────


async def test_r8_the_history_names_each_write(pl, app_engine) -> None:
    o = pl.org_a
    product = await _product(pl, o)
    made = await _list(pl, o)
    rule = await _rule(pl, o, made["id"], product, min_qty="2.5", valid_from="2027-04-01")
    path = f"/crm/price-rules/{rule['id']}"
    await _ok(pl, _admin(o), "PATCH", path, {"updated_at": rule["updated_at"], "amount": "85"})
    await _ok(pl, _admin(o), "DELETE", path, None, 204)
    await _ok(pl, _admin(o), "PATCH", f"{L}/{made['id']}",
              {"updated_at": made["updated_at"], "name": "Trade"})
    rows = _run(pl, "SELECT action, summary, reversible, area FROM crm_change_log "
                    "WHERE entity_id = :i ORDER BY id", i=made["id"])
    assert sorted(r.summary for r in rows) == sorted([
        'Made the price list "Dealers"',
        'Added a price to "Dealers". "3D printer": INR 90.00 from 2.5',
        'Changed a price of "Dealers". "3D printer": INR 85.00 from 2.5',
        'Deleted a price of "Dealers". "3D printer": INR 85.00 from 2.5',
        'Renamed the price list "Dealers" to "Trade"'])
    assert {(r.reversible, r.area) for r in rows} == {(False, "price_list")}
