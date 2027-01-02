"""The price list of a company in a quote (CRX 10k-2, task 7582), on a real Postgres (R8).

Spec: ``project-docs/specs/crm_complete.md`` §16, "The company and the quote (10k-2)". Each test
calls the real ``/crm`` router as the non-privileged app role. "Today" is a fixed day.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import date
from typing import Any

import pytest
from acb_common import get_settings

from tests.unit._crm_price_list_sums import LINES, RULES, STANDARD
from tests.unit.test_crm_merge_r8 import _compare, _merge
from tests.unit.test_crm_price_lists_r8 import _list, _rule, pl  # noqa: F401
from tests.unit.test_crm_product_r8 import _admin, _call, _member
from tests.unit.test_crm_quote_document import _details
from tests.unit.test_crm_quotes_r8 import (  # noqa: F401
    _files,
    _item,
    _migration,
    _new,
    _no,
    _ok,
    _price,
    _product,
    _quote,
    _save,
    _today,
    qs,
)
from tests.unit.test_crm_recycle_r8 import _make, _run, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

L = "/crm/price-lists"
DAY = date(2027, 3, 10)
ANY = "11111111-1111-1111-1111-111111111111"
KEYS = ("price_list_id", "price_list", "price_from_qty", "price_to_qty")


def _path(company: str) -> str:
    return f"/crm/organizations/{company}/price-list"


async def _give(p: Any, org: str, company: str, new: str | None, was: str | None = None) -> Any:
    return await _ok(p, _admin(org), "PUT", _path(company), {"price_list_id": new, "was": was})


def _deal(p: Any, org: str, company: str | None, name: str = "Pump") -> str:
    more = {} if company is None else {"company_id": company}
    return str(_make(p, org, "crm_deals", name=name, **more))


async def _dealer(p: Any, org: str) -> dict[str, str]:
    """A dealer with a list: 100.00 is the standard price, 90 the one of the list, and 72.50
    the one from 1,000."""
    product = await _product(p, org)
    made = (await _list(p, org))["id"]
    base = (await _rule(p, org, made, product, "90"))["id"]
    step = (await _rule(p, org, made, product, "72.50", min_qty="1000"))["id"]
    company = str(_make(p, org, "crm_companies", name="Dealer Ltd"))
    await _give(p, org, company, made)
    return {"product": product, "list": made, "company": company, "base": base, "step": step,
            "deal": _deal(p, org, company)}


def _said(line: dict[str, Any]) -> tuple[Any, ...]:
    return (line["price"], *(line.get(k) for k in KEYS[1:]))


def _again(quote: dict[str, Any], **more: Any) -> dict[str, Any]:
    """A save of the one line of *quote*, with *more* on the line."""
    line = quote["lines"][0]
    return _save(quote, {"id": line["id"], "kind": "item", "qty": line["qty"],
                         "discount_bp": line["discount_bp"], **more})


def _next(**more: Any) -> dict[str, Any]:
    return {"idem_key": str(uuid.uuid4()), "today": DAY.isoformat(), **more}


# ── 1. The schema ───────────────────────────────────────────────────────────


async def test_r8_the_migration_runs_again_and_an_old_insert_still_works(pl, app_engine) -> None:
    sql = _migration("crm_quote_lines_price_list CHECK").read_text(encoding="utf-8")
    for _ in range(2):
        _run(pl, sql.replace(":", r"\:"))
    o = pl.org_a
    made = await _quote(pl, o, _deal(pl, o, None), _item(await _product(pl, o)),
                        {"kind": "note", "text": "A line of words"})
    for bad in ("price_list = 'X'", f"price_list_id = '{ANY}'", "price_to_qty = 5",
                f"price_list = 'X', price_list_id = '{ANY}'",
                "price_from_qty = 5, price_to_qty = 5", "price_from_qty = -1"):
        with pytest.raises(Exception, match="violates check"):
            _run(pl, f"UPDATE crm_quote_lines SET {bad} WHERE quote_id = CAST(:q AS uuid)",
                 q=made["id"])


# ── 2. The numbers ──────────────────────────────────────────────────────────


async def test_r8_each_hand_counted_line_comes_out_of_a_quote(pl, app_engine, monkeypatch) -> None:
    """Mutations: no list in the read; a range that loses its end; a quantity of 1 for each."""
    o = pl.org_a
    _today(monkeypatch, date(2026, 1, 1))
    products = {k: await _product(pl, o, v) for k, v in STANDARD.items()}
    made = (await _list(pl, o))["id"]
    ids: dict[str, str] = {}
    for key, rules in RULES.items():
        for name, qty, amount, start, end in rules:
            _today(monkeypatch, date.fromisoformat(start))
            ids[name] = (await _rule(pl, o, made, products[key], amount, min_qty=qty,
                                     valid_to=end))["id"]
    company = str(_make(pl, o, "crm_companies"))
    await _give(pl, o, company, made)
    for day in sorted({x.day for x in LINES}):
        _today(monkeypatch, date.fromisoformat(day))
        asked = [x for x in LINES if x.day == day]
        # A deal with one quote for each day, and the same product on more than one line.
        quote = await _quote(pl, o, _deal(pl, o, company), *(
            _item(products[x.product], x.qty, int(float(x.discount) * 100)) for x in asked),
            user=_admin(o))
        again = await _ok(pl, _member(o), "GET", f"/crm/quotes/{quote['id']}")
        for x, got in zip(asked, again["lines"], strict=True):
            assert (got["price"], got["amount"], got["price_from_qty"], got["price_to_qty"],
                    got["price_list"], got["price_list_id"]) == (
                x.price, x.amount, x.from_qty, x.to_qty,
                "Dealers" if x.rule else None, made if x.rule else None), x
            if x.rule:
                assert got["price_id"] == ids[x.rule], x


async def test_r8_a_quote_takes_the_prices_of_its_own_currency_from_each_page(
        pl, app_engine, monkeypatch) -> None:
    """Mutations: a rule of another currency that counts; only the first page of the rules."""
    from gateway.routes.crm import price_lists

    o = pl.org_a
    monkeypatch.setattr(price_lists, "PAGE", 2)
    d = await _dealer(pl, o)
    await _price(pl, o, d["product"], "9", "USD")
    await _ok(pl, _admin(o), "POST", f"{L}/{d['list']}/rules", {
        "product_id": d["product"], "amount": "7", "currency": "USD", "min_qty": "10"}, 201)
    rupees = await _quote(pl, o, d["deal"], *(_item(d["product"], q) for q in ("1", "10", "1000")))
    assert [x["price"] for x in rupees["lines"]] == ["90.00", "90.00", "72.50"]
    dollars = await _quote(pl, o, d["deal"], *(_item(d["product"], q) for q in ("1", "1000")),
                           currency="USD")
    assert [_said(x) for x in dollars["lines"]] == [
        ("9.00", None, "0", "10"), ("7.00", "Dealers", "10", None)]


async def test_r8_a_price_that_goes_between_two_pages_hides_no_other_price(
        pl, app_engine, monkeypatch) -> None:
    """Mutations: pages that share no row; a row that moved and is not seen."""
    from gateway.routes.crm import price_lists
    from gateway.studio import objects_store

    o = pl.org_a
    monkeypatch.setattr(price_lists, "PAGE", 2)
    d = await _dealer(pl, o)
    low = (await _rule(pl, o, d["list"], d["product"], "88", min_qty="10"))["id"]
    real, rows = objects_store.query_records, []

    async def read(*a: Any, **k: Any) -> Any:
        got = await real(*a, **k)
        if k.get("sort") == {"field": "slot", "dir": "asc"}:
            rows.append(k["offset"])
            if len(rows) == 1:
                _run(pl, "DELETE FROM studio_records WHERE id = CAST(:i AS uuid)", i=low)
        return got

    monkeypatch.setattr(objects_store, "query_records", read)
    quote = await _quote(pl, o, d["deal"], _item(d["product"], "1000"))
    assert quote["lines"][0]["price"] == "72.50"
    assert rows.count(0) == 2, "the read started again"


# ── 3. A quantity that changes ──────────────────────────────────────────────


async def test_r8_a_quantity_outside_the_range_asks_for_the_price_again(
        pl, app_engine, monkeypatch) -> None:
    """Mutations: no check of the range; a check that leaves out the end of the range; a
    change inside the range that takes the price of today."""
    o = pl.org_a
    d = await _dealer(pl, o)
    quote = await _quote(pl, o, d["deal"], _item(d["product"], "1000"))
    path = f"/crm/quotes/{quote['id']}"
    assert _said(quote["lines"][0]) == ("72.50", "Dealers", "1000", None)
    # Tomorrow both prices change. The quote keeps its price inside the range.
    _today(monkeypatch, date(2027, 3, 11))
    await _rule(pl, o, d["list"], d["product"], "95")
    await _rule(pl, o, d["list"], d["product"], "70", min_qty="1000")
    more = await _ok(pl, _member(o), "PUT", path, _again(quote, qty="5000"))
    assert (_said(more["lines"][0]), more["lines"][0]["price_day"]) == (
        ("72.50", "Dealers", "1000", None), "2027-03-10")
    one = await _ok(pl, _member(o), "PUT", path, _again(more, qty="1"))
    assert _said(one["lines"][0]) == ("95.00", "Dealers", "0", "1000")
    edge = await _ok(pl, _member(o), "PUT", path, _again(one, qty="999.999"))
    assert edge["lines"][0]["price"] == "95.00"
    up = await _ok(pl, _member(o), "PUT", path, _again(edge, qty="1000"))
    assert _said(up["lines"][0]) == ("70.00", "Dealers", "1000", None)
    pressed = await _ok(pl, _member(o), "PUT", path, _again(up, use_today_price=True))
    assert _said(pressed["lines"][0]) == _said(up["lines"][0])


async def test_r8_a_quantity_with_no_price_is_refused_and_keeps_the_line(
        pl, app_engine, monkeypatch) -> None:
    """Mutation: a line that loses its price with no word."""
    o = pl.org_a
    product = await _product(pl, o, None)
    made = (await _list(pl, o))["id"]
    await _rule(pl, o, made, product, "5", min_qty="10")
    company = str(_make(pl, o, "crm_companies"))
    await _give(pl, o, company, made)
    quote = await _quote(pl, o, _deal(pl, o, company), _item(product, "10"))
    path = f"/crm/quotes/{quote['id']}"
    await _no(pl, _member(o), "PUT", path, _again(quote, qty="9"), 422, "no_price_today")
    assert await _ok(pl, _member(o), "GET", path) == quote
    # A line that never had a price gets one when its quantity reaches the step.
    bare = await _quote(pl, o, _deal(pl, o, company), _item(product, "9"))
    assert (bare["lines"][0]["needs_price"], bare["lines"][0]["price_to_qty"]) == (True, "10")
    now = await _ok(pl, _member(o), "PUT", f"/crm/quotes/{bare['id']}", _again(bare, qty="10"))
    assert _said(now["lines"][0]) == ("5.00", "Dealers", "10", None)


async def test_r8_a_price_of_today_that_changes_after_the_quote_leaves_it_alone(
        pl, app_engine) -> None:
    """A price can change on its start day, and a quote keeps its own copy."""
    o = pl.org_a
    d = await _dealer(pl, o)
    quote = await _quote(pl, o, d["deal"], _item(d["product"], "1000"))
    rules = {r["id"]: r for r in (await _ok(
        pl, _admin(o), "GET", f"{L}/{d['list']}/rules"))["rules"]}
    await _ok(pl, _admin(o), "DELETE", f"/crm/price-rules/{d['step']}", None, 204)
    await _ok(pl, _admin(o), "PATCH", f"/crm/price-rules/{d['base']}",
              {"updated_at": rules[d["base"]]["updated_at"], "amount": "1"})
    path = f"/crm/quotes/{quote['id']}"
    kept = await _ok(pl, _member(o), "PUT", path, _again(quote, qty="2000"))
    assert _said(kept["lines"][0]) == ("72.50", "Dealers", "1000", None)
    low = await _ok(pl, _member(o), "PUT", path, _again(kept, qty="999"))
    assert _said(low["lines"][0]) == ("1.00", "Dealers", "0", None)


async def test_r8_the_limit_of_a_discount_counts_from_the_price_of_the_list(
        pl, app_engine) -> None:
    o = pl.org_a
    d = await _dealer(pl, o)
    path = f"/crm/deals/{d['deal']}/quotes"
    made = await _ok(pl, _member(o), "POST", path, _new(_item(d["product"], "1", 1000)), 201)
    assert made["lines"][0]["amount"] == "81.00"
    r = await _call(pl, _member(o), "POST", path, _new(_item(d["product"], "1", 1001)))
    assert r.status_code in (403, 422), r.text


# ── 4. The company ──────────────────────────────────────────────────────────


async def test_r8_only_an_admin_gives_a_company_a_list(pl, app_engine) -> None:
    """Mutations: no admin gate; a field of the company form that takes it; a write with no
    check of the list that the admin saw."""
    o = pl.org_a
    made, other = (await _list(pl, o))["id"], (await _list(pl, o, "Export"))["id"]
    company = str(_make(pl, o, "crm_companies", name="Only Traders"))
    path = _path(company)
    assert await _ok(pl, _member(o), "GET", path) == {"price_list": None, "can_edit": False}
    body = {"price_list_id": made, "was": None}
    assert (await _call(pl, _member(o), "PUT", path, body)).status_code == 403
    got = await _give(pl, o, company, made)
    assert (got["price_list"]["name"], got["can_edit"]) == ("Dealers", True)
    seen = await _ok(pl, _member(o), "GET", path)
    assert seen["price_list"]["id"] == made
    await _no(pl, _admin(o), "PUT", path, {"price_list_id": other, "was": None}, 409,
              "company_list_changed")
    await _no(pl, _admin(o), "PUT", path, {"price_list_id": ANY, "was": made}, 404,
              "price_list_not_found")
    assert (await _call(pl, _admin(o), "PUT", path, {"price_list_id": None})).status_code == 422
    assert (await _call(pl, _admin(o), "PUT", _path(ANY), body)).status_code == 404
    # The form of a company neither shows it nor changes it.
    card = await _ok(pl, _admin(o), "GET", f"/crm/organizations/{company}")
    assert made not in json.dumps(card) and "price_list" not in json.dumps(card)
    await _call(pl, _admin(o), "PATCH", f"/crm/organizations/{company}",
                {"name": "Only Traders", "price_list_id": other})
    assert (await _ok(pl, _member(o), "GET", path))["price_list"]["id"] == made
    await _give(pl, o, company, None, made)
    words = [r[0] for r in _run(
        pl, "SELECT summary FROM crm_change_log WHERE organization_id = CAST(:o AS uuid) "
            "AND summary LIKE '%the price list%' AND summary LIKE '%Only Traders%' ORDER BY at", o=o)]
    assert [w.split(" ")[0] for w in words] == ["Gave", "Took"]
    assert "Dealers" in words[0] and "Dealers" in words[1]


async def test_r8_another_org_reads_and_gives_nothing(pl, app_engine) -> None:
    o, b = pl.org_a, pl.org_b
    d = await _dealer(pl, o)
    theirs = str(_make(pl, b, "crm_companies"))
    await _list(pl, b, "Mine")
    assert (await _call(pl, _admin(b), "GET", _path(d["company"]))).status_code == 404
    body = {"price_list_id": None, "was": d["list"]}
    assert (await _call(pl, _admin(b), "PUT", _path(d["company"]), body)).status_code == 404
    await _no(pl, _admin(b), "PUT", _path(theirs), {"price_list_id": d["list"], "was": None},
              404, "price_list_not_found")
    # A stored id of another org gives no price of it.
    product = await _product(pl, b, "100")
    _run(pl, "UPDATE crm_companies SET price_list_id = CAST(:l AS uuid) "
             "WHERE id = CAST(:c AS uuid)", l=d["list"], c=theirs)
    quote = await _quote(pl, b, _deal(pl, b, theirs), _item(product))
    assert (quote["lines"][0]["price"], "price_list" in quote["lines"][0]) == ("100.00", False)
    assert (await _ok(pl, _admin(o), "GET", _path(d["company"])))["price_list"]["id"] == d["list"]


@pytest.mark.parametrize("off", ["crm_price_lists_orgs", "crm_quotes_orgs"])
async def test_r8_off_the_flag_the_company_has_no_list_and_a_quote_is_as_before(
        pl, app_engine, monkeypatch, off) -> None:
    """Mutations: a route with no flag; a quote that reads the list off the flag."""
    o = pl.org_a
    d = await _dealer(pl, o)
    dear = await _quote(pl, o, d["deal"], _item(d["product"], "1000"))
    monkeypatch.setattr(get_settings(), off, "", raising=False)
    for method, body in (("GET", None), ("PUT", {"price_list_id": None, "was": d["list"]})):
        assert (await _call(pl, _admin(o), method, _path(d["company"]), body)).status_code == 404
    if off == "crm_quotes_orgs":
        return
    assert "price_list_id" not in (await _files(pl, _admin(o)))["companies.csv"][0]
    plain = await _quote(pl, o, d["deal"], _item(d["product"], "1000"))
    assert plain["lines"][0]["price"] == "100.00"
    assert not set(KEYS) & set(plain["lines"][0])
    # ⚠️ One piece never keeps the price of a thousand, also after the flag went off.
    low = await _ok(pl, _member(o), "PUT", f"/crm/quotes/{dear['id']}", _again(dear, qty="1"))
    assert low["lines"][0]["price"] == "100.00"


async def test_r8_a_mirror_crm_gives_no_list(pl, app_engine) -> None:
    o = pl.org_a
    d = await _dealer(pl, o)
    _run(pl, "UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = CAST(:o AS uuid)",
         o=o)
    try:
        await _no(pl, _admin(o), "PUT", _path(d["company"]),
                  {"price_list_id": None, "was": d["list"]}, 409, "mirror_mode_create")
        assert (await _ok(pl, _member(o), "GET", _path(d["company"])))["price_list"]
    finally:
        _run(pl, "UPDATE crm_settings SET mode = 'native' "
                 "WHERE organization_id = CAST(:o AS uuid)", o=o)


async def test_r8_a_list_in_use_is_not_archived(pl, app_engine) -> None:
    """Mutations: no count of the companies; an archived list that goes to a company; an
    archived list that gives a price."""
    o = pl.org_a
    d = await _dealer(pl, o)
    row = (await _ok(pl, _admin(o), "GET", L))["price_lists"][0]
    path = f"{L}/{d['list']}"
    said = await _no(pl, _admin(o), "PATCH", path,
                     {"updated_at": row["updated_at"], "archived": True}, 409, "list_in_use")
    assert "1 company has" in said["message"]
    await _give(pl, o, d["company"], None, d["list"])
    gone = await _ok(pl, _admin(o), "PATCH", path,
                     {"updated_at": row["updated_at"], "archived": True})
    assert (gone["archived"], gone["name"]) == (True, "Dealers")
    await _no(pl, _admin(o), "PUT", _path(d["company"]),
              {"price_list_id": d["list"], "was": None}, 409, "list_archived")
    # A company that came back from the bin can still name it. Its quotes are standard.
    _run(pl, "UPDATE crm_companies SET price_list_id = CAST(:l AS uuid) "
             "WHERE id = CAST(:c AS uuid)", l=d["list"], c=d["company"])
    quote = await _quote(pl, o, d["deal"], _item(d["product"], "1000"))
    assert quote["lines"][0]["price"] == "100.00"
    back = await _ok(pl, _admin(o), "PATCH", path,
                     {"updated_at": gone["updated_at"], "archived": False, "name": "Trade"})
    assert (back["archived"], back["name"]) == (False, "Trade")
    quote = await _quote(pl, o, d["deal"], _item(d["product"], "1000"))
    assert _said(quote["lines"][0])[:2] == ("72.50", "Trade")


async def test_r8_an_archive_and_a_company_at_once_never_both_win(pl, app_engine) -> None:
    """Mutation: a company that takes the list with no lock."""
    o = pl.org_a
    for _ in range(4):
        made = await _list(pl, o, f"List {uuid.uuid4().hex[:6]}")
        company = str(_make(pl, o, "crm_companies"))
        one, two = await asyncio.gather(
            _call(pl, _admin(o), "PATCH", f"{L}/{made['id']}",
                  {"updated_at": made["updated_at"], "archived": True}),
            _call(pl, _admin(o), "PUT", _path(company),
                  {"price_list_id": made["id"], "was": None}))
        assert sorted((one.status_code, two.status_code)) == [200, 409], (one.text, two.text)


# ── 5. A company that goes ──────────────────────────────────────────────────


async def test_r8_a_merge_keeps_the_list_of_the_kept_company_and_says_so(pl, app_engine) -> None:
    """Mutations: a merge that moves the list; a compare that does not name it."""
    o = pl.org_a
    d = await _dealer(pl, o)
    kept = str(_make(pl, o, "crm_companies", name="Kept"))
    said = await _compare(pl, o, "organizations", kept, d["company"])
    assert [n for n in said["notes"] if "Dealers" in n and "standard prices" in n]
    # The other way round nothing is lost.
    other = await _compare(pl, o, "organizations", d["company"], kept)
    assert not [n for n in other["notes"] if "price list" in n]
    await _merge(pl, o, "organizations", kept, d["company"])
    assert (await _ok(pl, _member(o), "GET", _path(kept)))["price_list"] is None
    quote = await _quote(pl, o, d["deal"], _item(d["product"], "1000"))
    assert quote["lines"][0]["price"] == "100.00"


async def test_r8_a_list_that_changes_after_the_compare_stops_the_merge(pl, app_engine) -> None:
    """Else the list goes with no word. Mutation: ``seen`` with no list."""
    o = pl.org_a
    d = await _dealer(pl, o)
    other = (await _list(pl, o, "Export"))["id"]
    kept, gone = (str(_make(pl, o, "crm_companies", name=n)) for n in ("Kept", "Gone"))
    for company in (gone, kept):
        seen = (await _compare(pl, o, "organizations", kept, gone))["seen"]
        await _give(pl, o, company, other)
        r = await _call(pl, _admin(o), "POST", f"/crm/organizations/{kept}/merge",
                        {"other": gone, "picks": [], "seen": seen})
        assert (r.status_code, r.json()["detail"]["code"]) == (409, "changed_since"), r.text
    assert (await _ok(pl, _member(o), "GET", _path(d["company"])))["price_list"]


async def test_r8_a_busy_catalog_never_stops_the_compare_screen(
        pl, app_engine, monkeypatch) -> None:
    from gateway.routes.crm import price_lists
    from gateway.studio import objects_store

    o = pl.org_a
    d = await _dealer(pl, o)
    kept = str(_make(pl, o, "crm_companies", name="Kept"))

    async def busy(*_a: Any, **_k: Any) -> Any:
        raise objects_store.StoreBusy("busy")

    monkeypatch.setattr(price_lists, "_store", busy)
    said = await _compare(pl, o, "organizations", kept, d["company"])
    assert [n for n in said["notes"] if "does not come along" in n]


async def test_r8_a_deleted_company_keeps_the_line_and_a_new_line_is_standard(
        pl, app_engine) -> None:
    o = pl.org_a
    d = await _dealer(pl, o)
    quote = await _quote(pl, o, d["deal"], _item(d["product"], "1000"))
    await _ok(pl, _admin(o), "DELETE", f"/crm/organizations/{d['company']}")
    path = f"/crm/quotes/{quote['id']}"
    old = {k: quote["lines"][0][k] for k in ("id", "kind", "qty", "discount_bp")}
    now = await _ok(pl, _member(o), "PUT", path, _save(quote, old, _item(d["product"], "1000")))
    assert [x["price"] for x in now["lines"]] == ["72.50", "100.00"]
    low = await _ok(pl, _member(o), "PUT", path, _save(now, {**old, "qty": "1"}))
    assert (low["lines"][0]["price"], low["lines"][0].get("price_list")) == ("100.00", None)


# ── 6. The next version, and a copy ─────────────────────────────────────────


async def test_r8_a_next_version_of_the_same_company_offers_both_prices(
        pl, app_engine, monkeypatch) -> None:
    o = pl.org_a
    d = await _dealer(pl, o)
    quote = await _quote(pl, o, d["deal"], _item(d["product"], "1000"))
    _today(monkeypatch, date(2027, 3, 11))
    await _rule(pl, o, d["list"], d["product"], "70", min_qty="1000")
    got = await _ok(pl, _member(o), "POST", f"/crm/quotes/{quote['id']}/next",
                    {**_next(today="2027-03-11"), "dry_run": True})
    text = json.dumps(got)
    assert '"72.50"' in text and '"70.00"' in text and "lost_list" not in text
    made = await _ok(pl, _member(o), "POST", f"/crm/quotes/{quote['id']}/next", _next(
        today="2027-03-11", seen=got["draft"]["seen"], prices="old"), 201)
    assert _said(made["lines"][0]) == ("72.50", "Dealers", "1000", None)


async def test_r8_a_next_version_after_the_deal_moved_names_the_list_of_the_old_price(
        pl, app_engine) -> None:
    """Mutation: a price of the dealer beside the one of today, with no word."""
    o = pl.org_a
    d = await _dealer(pl, o)
    quote = await _quote(pl, o, d["deal"], _item(d["product"], "1000"))
    company = str(_make(pl, o, "crm_companies", name="Direct"))
    _run(pl, "UPDATE crm_deals SET company_id = CAST(:c AS uuid) WHERE id = CAST(:d AS uuid)",
         c=company, d=d["deal"])
    got = await _ok(pl, _member(o), "POST", f"/crm/quotes/{quote['id']}/next",
                    _next(dry_run=True))
    text = json.dumps(got)
    assert '"other_list": "Dealers"' in text and '"100.00"' in text and '"72.50"' in text
    made = await _ok(pl, _member(o), "POST", f"/crm/quotes/{quote['id']}/next", _next(
        seen=got["draft"]["seen"], prices="new"), 201)
    assert (made["lines"][0]["price"], made["lines"][0].get("price_list")) == ("100.00", None)


@pytest.mark.parametrize("other", ["none", "list"])
@pytest.mark.parametrize("answer", ["old", "new"])
async def test_r8_a_copy_to_another_company_carries_no_dealer_price(
        pl, app_engine, other, answer) -> None:
    """⚠️ Mutations: a copy that keeps the old price; a list name that goes along."""
    o = pl.org_a
    d = await _dealer(pl, o)
    company = str(_make(pl, o, "crm_companies", name="Direct"))
    price, name = "100.00", None
    if other == "list":
        export = (await _list(pl, o, "Export"))["id"]
        await _rule(pl, o, export, d["product"], "130")
        await _give(pl, o, company, export)
        price, name = "130.00", "Export"
    target = _deal(pl, o, company, "Direct deal")
    quote = await _quote(pl, o, d["deal"], _item(d["product"], "1000"))
    path = f"/crm/quotes/{quote['id']}/copy"
    got = await _ok(pl, _member(o), "POST", path, _next(deal_id=target, dry_run=True))
    assert "72.5" not in json.dumps(got), "no draft holds the price of the dealer"
    assert '"lost_list": "Dealers"' in json.dumps(got)
    made = await _ok(pl, _member(o), "POST", path, _next(
        deal_id=target, seen=got["draft"]["seen"], prices=answer), 201)
    assert (made["lines"][0]["price"], made["lines"][0].get("price_list")) == (price, name)
    assert "Dealers" not in json.dumps(made) and d["list"] not in json.dumps(made)


async def test_r8_a_copy_to_a_company_with_the_same_list_keeps_its_price(pl, app_engine) -> None:
    o = pl.org_a
    d = await _dealer(pl, o)
    sister = str(_make(pl, o, "crm_companies", name="Sister"))
    await _give(pl, o, sister, d["list"])
    target = _deal(pl, o, sister, "Sister deal")
    quote = await _quote(pl, o, d["deal"], _item(d["product"], "1000"))
    path = f"/crm/quotes/{quote['id']}/copy"
    got = await _ok(pl, _member(o), "POST", path, _next(deal_id=target, dry_run=True))
    assert "lost_list" not in json.dumps(got)
    made = await _ok(pl, _member(o), "POST", path, _next(
        deal_id=target, seen=got["draft"]["seen"]), 201)
    assert _said(made["lines"][0]) == ("72.50", "Dealers", "1000", None)


async def test_r8_a_list_that_changes_between_the_card_and_the_yes_is_409(pl, app_engine) -> None:
    """The prices are equal, and only the list differs. Mutation: no list in ``seen``."""
    o = pl.org_a
    d = await _dealer(pl, o)
    twin = (await _list(pl, o, "Twin"))["id"]
    await _rule(pl, o, twin, d["product"], "90")
    path = f"/crm/deals/{d['deal']}/quotes"
    body = _new(_item(d["product"], "1"))
    look = (await _ok(pl, _member(o), "POST", path, {**body, "dry_run": True}))["draft"]
    await _give(pl, o, d["company"], twin, d["list"])
    await _no(pl, _member(o), "POST", path, {**body, "seen": look["seen"]}, 409,
              "quote_not_as_shown")
    look = (await _ok(pl, _member(o), "POST", path, {**body, "dry_run": True}))["draft"]
    made = await _ok(pl, _member(o), "POST", path, {**body, "seen": look["seen"]}, 201)
    assert _said(made["lines"][0])[:2] == ("90.00", "Twin")


# ── 7. What a body, a page and a file say ───────────────────────────────────


@pytest.mark.parametrize("more", [{"price": "1"}, {"price_list": "Dealers"},
                                  {"price_list_id": ANY}, {"price_from_qty": "0"}])
async def test_r8_a_line_with_a_price_or_a_list_is_422(pl, app_engine, more) -> None:
    o = pl.org_a
    d = await _dealer(pl, o)
    path = f"/crm/deals/{d['deal']}/quotes"
    bad = _new({**_item(d["product"]), **more})
    assert (await _call(pl, _member(o), "POST", path, bad)).status_code == 422
    quote = await _quote(pl, o, d["deal"], _item(d["product"]))
    assert (await _call(pl, _member(o), "PUT", f"/crm/quotes/{quote['id']}",
                        _again(quote, **more))).status_code == 422


async def test_r8_the_page_never_names_the_list_and_the_download_does(pl, app_engine) -> None:
    """Mutations: a page with the list; a download with no list."""
    from gateway.routes.crm import quote_document

    o = pl.org_a
    d = await _dealer(pl, o)
    quote = await _quote(pl, o, d["deal"], _item(d["product"], "1000"))
    assert "Dealers" in json.dumps(quote)
    page = json.dumps(quote_document.quote_layout(quote, _details(), None), default=str)
    assert "3D printer" in page and "Dealers" not in page and d["list"] not in page
    assert "Dealers" not in quote_document.file_name(quote, "Pump")
    files = await _files(pl, _admin(o))
    assert d["list"] in {r.get("price_list_id") for r in files["companies.csv"]}
    line = files["quote_lines.csv"][0]
    assert [*line][-3:] == ["optional", "price_list", "price_from_qty"]
    assert (line["price_list"], line["price_from_qty"]) == ("Dealers", "1000")
