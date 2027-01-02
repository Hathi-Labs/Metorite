"""The quote templates of a company (CRX 10j-4, task 7564), on a real Postgres (R8).

Spec: ``project-docs/specs/crm_complete.md`` §16, "The slices of 10j". Each test calls the real
``/crm`` router as the non-privileged app role. Migration 943 is found by its content.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import json
import subprocess
import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from acb_common import get_settings
from sqlalchemy.exc import IntegrityError

from tests.unit.test_crm_product_r8 import _admin, _call, _member
from tests.unit.test_crm_quotes_r8 import (  # noqa: F401
    BUYER,
    _issue,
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
    _together,
    qs,
)
from tests.unit.test_crm_recycle_r8 import _make, _run, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

T = "/crm/quote-templates"
TERMS = {"payment_terms": "Half now.\nHalf later.", "delivery_terms": "", "warranty": "One year."}


@pytest.fixture
def qt(qs):
    def wipe() -> None:
        for org in (qs.org_a, qs.org_b):
            _run(qs, "DELETE FROM crm_quote_templates WHERE organization_id = CAST(:o AS uuid)",
                 o=org)

    wipe()
    yield qs
    wipe()


async def _full(p: Any, org: str) -> tuple[dict[str, Any], list[str]]:
    """A quote with each kind of line, 10 days and own words, and its two products."""
    one, two = await _product(p, org), await _product(p, org, "40.00")
    made = await _quote(
        p, org, _make(p, org, "crm_deals"), {"kind": "section", "text": "Machines"},
        _item(one, "2.5", 1000), {"kind": "note", "text": "With a stand."},
        {**_item(two, "3"), "optional": True}, bill_to=BUYER, valid_until="2027-03-20")
    made = await _ok(p, _admin(org), "PUT", f"/crm/quotes/{made['id']}",
                     {**_save(made), "terms": TERMS})
    return made, [one, two]


def _of(quote: dict[str, Any]) -> dict[str, Any]:
    return {"id": quote["id"], "updated_at": quote["updated_at"]}


async def _keep(p: Any, org: str, quote: dict[str, Any], name: str = "Usual") -> dict[str, Any]:
    return await _ok(p, _admin(org), "POST", T, {"name": name, "quote": _of(quote)}, 201)


async def _from(p: Any, org: str, template: dict[str, Any], status: int = 201,
                **more: Any) -> dict[str, Any]:
    return await _ok(p, _member(org), "POST", f"/crm/deals/{_make(p, org, 'crm_deals')}/quotes",
                     _new(template_id=template["id"], **more), status)


def _lose(p: Any, product: str) -> None:
    _run(p, "DELETE FROM studio_records WHERE id = CAST(:i AS uuid)", i=product)


async def test_r8_the_table_runs_again_and_holds_its_shapes(qt, app_engine) -> None:
    dsn = qt.admin_engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
    path = _migration("CREATE TABLE IF NOT EXISTS crm_quote_templates")
    for _ in range(2):
        done = subprocess.run(["psql", dsn, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(path)],
                              capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
    for name, days, terms, lines in (
            ("", 1, None, "[]"), ("A" * 81, 1, None, "[]"), ("A", -1, None, "[]"),
            ("A", 366, None, "[]"), ("A", 1, "[]", "[]"), ("A", 1, None, "{}"),
            ("A", 1, None, json.dumps(["A" * 530_000]))):
        with pytest.raises(IntegrityError):
            _run(qt, "INSERT INTO crm_quote_templates (organization_id, name, name_fold, "
                     "validity_days, terms, lines, created_by, updated_by) VALUES "
                     "(CAST(:o AS uuid), :n, 'a', :d, CAST(:t AS jsonb), CAST(:l AS jsonb), 'a', 'a')",
                 o=qt.org_a, n=name, d=days, t=terms, l=lines)


async def test_r8_a_template_holds_the_lines_and_no_money(qt, app_engine) -> None:
    """Mutation: a price, a rate, a unit or an address goes in."""
    o = qt.org_a
    quote, (one, two) = await _full(qt, o)
    made = await _keep(qt, o, quote, "  Usual   printer ")
    assert made == {"id": made["id"], "name": "Usual printer", "item_count": 2,
                    "optional_count": 1, "validity_days": 10, "updated_at": made["updated_at"]}
    full = await _ok(qt, _admin(o), "GET", f"{T}/{made['id']}")
    assert {k: full[k] for k in made} == made and full["terms"] == TERMS
    assert (await _call(qt, _member(o), "GET", f"{T}/{made['id']}")).status_code == 403
    for user, edits in ((_member(o), False), (_admin(o), True)):
        assert await _ok(qt, user, "GET", T) == {"templates": [made], "can_edit": edits}
    (held,), = _run(qt, "SELECT to_jsonb(t) FROM crm_quote_templates t "
                        "WHERE organization_id = CAST(:o AS uuid)", o=o)
    skus = [x.get("sku") for x in quote["lines"]]
    assert held["terms"] == TERMS and held["lines"] == full["lines"]
    assert held["lines"] == [
        {"kind": "section", "text": "Machines"},
        {"kind": "item", "product_id": one, "sku": skus[1], "name": "3D printer", "qty": "2.5",
         "discount_bp": 1000, "optional": False},
        {"kind": "note", "text": "With a stand."},
        {"kind": "item", "product_id": two, "sku": skus[3], "name": "3D printer", "qty": "3",
         "discount_bp": 0, "optional": True}]
    assert not {k for k in held if k not in (
        "organization_id", "id", "name", "name_fold", "validity_days", "terms", "lines",
        "created_by", "updated_by", "created_at", "updated_at")}


async def test_r8_a_quote_from_a_template_has_the_prices_of_that_day(
        qt, app_engine, monkeypatch) -> None:
    """Mutations: the old price comes along; the address comes along; the words or the days stay
    behind; the look and the write differ."""
    o = qt.org_a
    quote, (one, _) = await _full(qt, o)
    made = await _keep(qt, o, quote)
    later = date(2027, 4, 1)
    _today(monkeypatch, later)
    await _price(qt, o, one, "200.00")
    member, deal = _member(o), _make(qt, o, "crm_deals")
    path, body = f"/crm/deals/{deal}/quotes", _new(template_id=made["id"])
    draft = (await _ok(qt, member, "POST", path, {**body, "dry_run": True}))["draft"]
    new = await _ok(qt, member, "POST", path, {**body, "seen": draft["seen"]}, 201)
    for got in (draft, new):
        assert (got["quote_date"], got["valid_until"]) == ("2027-04-01", "2027-04-11")
        assert got["terms"] == TERMS and not any(got["bill_to"].values())
        # 2.5 x 200.00 less 10%. The optional line is in no sum.
        assert got["subtotal"] == "450.00"
        assert [(x["kind"], x.get("price"), x.get("optional")) for x in got["lines"]] == [
            ("section", None, None), ("item", "200.00", False), ("note", None, None),
            ("item", "40.00", True)]
    assert new["lines"][1]["price_day"] == "2027-04-01"
    # The same key gives the same quote, also after the template is gone.
    await _ok(qt, _admin(o), "DELETE", f"{T}/{made['id']}", None, 204)
    again = await _ok(qt, member, "POST", path, body)
    assert again["id"] == new["id"]
    # A day of the body wins, and a null is no last day.
    other = await _keep(qt, o, quote)
    assert (await _from(qt, o, other, valid_until=None))["valid_until"] is None
    assert (await _from(qt, o, other, valid_until="2027-04-02"))["valid_until"] == "2027-04-02"


@pytest.mark.parametrize(("until", "days", "ends"), [
    ("2027-03-10", 0, "2027-04-01"), ("2028-03-09", 365, "2028-03-31"),
    ("2028-03-10", None, "2027-05-01"), (None, None, "2027-05-01")])
# The usual end of the company is 30 days here.
async def test_r8_the_days_of_a_template(
        qt, app_engine, monkeypatch, until, days, ends) -> None:
    """Mutations: 0 days read as no days; the days of the company win; no limit of 365 days."""
    from gateway.routes.crm import quotes

    async def usual(_db: Any, day: date) -> date:
        return day + timedelta(days=30)

    o = qt.org_a
    quote = await _quote(qt, o, _make(qt, o, "crm_deals"), _item(await _product(qt, o)),
                         valid_until=until)
    made = await _keep(qt, o, quote)
    _today(monkeypatch, date(2027, 4, 1))
    monkeypatch.setattr(quotes, "_usual_end", usual)
    got = await _from(qt, o, made)
    assert (quote["valid_until"], made["validity_days"], got["valid_until"]) == (until, days, ends)


async def test_r8_a_long_name_fits_and_a_new_key_stops_the_quote(qt, app_engine) -> None:
    """Mutations: the whole name goes in; the new key is a 500, or goes with no word."""
    from gateway.routes.crm import quote_templates

    o = qt.org_a
    quote, _ = await _full(qt, o)
    _run(qt, "UPDATE crm_quote_lines SET name = repeat('\u0915', 2000) WHERE quote_id = "
             "CAST(:q AS uuid) AND kind = 'item'", q=quote["id"])
    made = await _keep(qt, o, quote)
    (held,), = _run(qt, "SELECT lines FROM crm_quote_templates WHERE id = CAST(:i AS uuid)",
                    i=made["id"])
    assert {len(x["name"]) for x in held if x["kind"] == "item"} == {quote_templates.LABEL_MAX}
    _run(qt, "UPDATE crm_quote_templates SET lines = jsonb_set(lines, '{1,variant}', '1') "
             "WHERE id = CAST(:i AS uuid)", i=made["id"])
    await _no(qt, _member(o), "POST", f"/crm/deals/{quote['deal_id']}/quotes",
              _new(template_id=made["id"]), 409, "template_unreadable")


async def test_r8_a_price_that_is_not_there_is_no_zero(qt, app_engine) -> None:
    o = qt.org_a
    quote, _ = await _full(qt, o)
    got = await _from(qt, o, await _keep(qt, o, quote), currency="USD")
    assert (got["currency"], got["state"], got["subtotal"]) == ("USD", "needs_price", None)
    assert [x["price"] for x in got["lines"] if x["kind"] == "item"] == [None, None]


async def test_r8_a_change_of_a_template_changes_no_quote(qt, app_engine) -> None:
    o = qt.org_a
    admin = _admin(o)
    quote, _ = await _full(qt, o)
    made = await _keep(qt, o, quote)
    new = await _from(qt, o, made)
    small = await _quote(qt, o, _make(qt, o, "crm_deals"), _item(await _product(qt, o)))
    path = f"{T}/{made['id']}"
    after = await _ok(qt, admin, "PATCH", path, {"updated_at": made["updated_at"],
                                                 "quote": _of(small)})
    assert (after["name"], after["item_count"], after["optional_count"], after["validity_days"]) == (
        "Usual", 1, 0, None), "the whole content is new"
    assert (await _from(qt, o, after))["terms"] == dict.fromkeys(TERMS, "")
    await _ok(qt, admin, "DELETE", path, None, 204)
    for one in (quote, new, small):
        assert await _ok(qt, _member(o), "GET", f"/crm/quotes/{one['id']}") == one
    await _no(qt, _member(o), "POST", f"/crm/deals/{quote['deal_id']}/quotes",
              _new(template_id=made["id"]), 404, "template_not_found")
    for act, body in (("PATCH", {"updated_at": after["updated_at"], "name": "A"}), ("DELETE", None)):
        await _no(qt, admin, act, path, body, 404, "template_not_found")
        await _no(qt, admin, act, f"{T}/no-id", body, 404, "template_not_found")


async def test_r8_a_product_that_is_gone_is_named_and_never_dropped(qt, app_engine) -> None:
    """Mutations: the line goes with no word; one accepted id lets each other one go too; an
    accepted id drops a product that is there."""
    o = qt.org_a
    member = _member(o)
    quote, (one, two) = await _full(qt, o)
    made = await _keep(qt, o, quote)
    path = f"/crm/deals/{_make(qt, o, 'crm_deals')}/quotes"
    body = _new(template_id=made["id"])
    _lose(qt, one)
    for dry in (True, False):
        said = await _no(qt, member, "POST", path, {**body, "dry_run": dry}, 409,
                         "template_product_gone")
        assert said["products"] == [
            {"product_id": one, "sku": quote["lines"][1]["sku"], "name": "3D printer"}]
        assert "3D printer" in said["message"]
    # An id of a product that is there drops nothing.
    await _no(qt, member, "POST", path, {**body, "without_gone": [two]}, 409,
              "template_product_gone")
    got = await _ok(qt, member, "POST", path, {**body, "without_gone": [one, two]}, 201)
    assert [(x["kind"], x.get("product_id")) for x in got["lines"]] == [
        ("section", None), ("note", None), ("item", two)]
    _lose(qt, two)
    said = await _no(qt, member, "POST", path, _new(template_id=made["id"], without_gone=[one]),
                     409, "template_product_gone")
    assert [x["product_id"] for x in said["products"]] == [two]


async def test_r8_only_an_admin_writes_and_each_refusal_writes_nothing(qt, app_engine) -> None:
    o = qt.org_a
    admin, member = _admin(o), _member(o)
    quote, _ = await _full(qt, o)
    made = await _keep(qt, o, quote)
    path, new = f"{T}/{made['id']}", {"name": "B", "quote": _of(quote)}
    for act, url, body in (("POST", T, new), ("DELETE", path, None),
                           ("PATCH", path, {"updated_at": made["updated_at"], "name": "B"})):
        assert (await _call(qt, member, act, url, body)).status_code == 403
    stale = {"id": quote["id"], "updated_at": "2020-01-01T00:00:00Z"}
    deal = _make(qt, o, "crm_deals")
    words = await _quote(qt, o, deal, {"kind": "note", "text": "Hello"})
    item = {**_item(await _product(qt, o)), "discount_bp": 1001}
    cheap = await _quote(qt, o, deal, item, user=admin)
    cheap_extra = await _quote(qt, o, deal, {**item, "optional": True}, user=admin)
    for body, status, code in (
            ({**new, "name": " "}, 422, "template_name"), ({**new, "name": "A" * 81}, 422, "template_name"),
            ({**new, "name": "--"}, 422, "template_name"), ({**new, "name": "uSUAL "}, 409, "template_name_taken"),
            ({**new, "quote": stale}, 409, "quote_changed"),
            ({**new, "quote": {**_of(quote), "id": str(uuid.uuid4())}}, 404, "quote_not_found"),
            ({**new, "quote": _of(words)}, 422, "template_empty"),
            ({**new, "quote": _of(cheap)}, 422, "template_discount"),
            ({**new, "quote": _of(cheap_extra)}, 422, "template_discount"),
            ({**new, "lines": []}, 422, None), ({**new, "price": "1"}, 422, None)):
        await _no(qt, admin, "POST", T, body, status, code)
    await _no(qt, member, "POST", f"/crm/deals/{deal}/quotes",
              _new(_item(await _product(qt, o)), template_id=made["id"]), 422, "template_and_lines")
    assert (await _ok(qt, admin, "GET", T))["templates"] == [made]
    # A downloaded quote is a source too.
    _issue(qt, quote["id"])
    await _keep(qt, o, quote, "B")
    await _no(qt, admin, "PATCH", path, {"updated_at": made["updated_at"], "name": "b"}, 409,
              "template_name_taken")


async def test_r8_two_admins_take_turns(qt, app_engine) -> None:
    """Mutations: no check of the version; no lock for the name; no lock for the limit."""
    from gateway.routes.crm import quote_templates

    o = qt.org_a
    admin = _admin(o)
    quote, _ = await _full(qt, o)
    new = {"name": "Usual", "quote": _of(quote)}
    both = await _together(qt, admin, [("POST", T, new)] * 2)
    assert sorted(r.status_code for r in both) == [201, 409]
    made = next(r.json() for r in both if r.status_code == 201)
    path = f"{T}/{made['id']}"
    both = await _together(qt, admin, [("PATCH", path, {
        "updated_at": made["updated_at"], "name": n}) for n in ("A", "B")])
    assert sorted(r.status_code for r in both) == [200, 409]
    lost = next(r for r in both if r.status_code == 409)
    assert lost.json()["detail"]["code"] == "template_changed"
    now = next(r.json() for r in both if r.status_code == 200)
    # The same name again writes nothing.
    assert await _ok(qt, admin, "PATCH", path, {"updated_at": now["updated_at"],
                                                "name": now["name"]}) == now
    _run(qt, "INSERT INTO crm_quote_templates (organization_id, name, name_fold, lines, created_by, "
             "updated_by) SELECT CAST(:o AS uuid), 'N' || n, 'n' || n, '[]'::jsonb, 'a', 'a' "
             "FROM generate_series(2, :m) n", o=o, m=quote_templates.MAX_TEMPLATES - 1)
    both = await _together(qt, admin, [("POST", T, {**new, "name": n}) for n in ("X", "Y")])
    assert sorted(r.status_code for r in both) == [201, 409]
    lost = next(r for r in both if r.status_code == 409)
    assert lost.json()["detail"]["code"] == "too_many_templates"


async def test_r8_two_organizations_never_meet(qt, app_engine) -> None:
    a, b = qt.org_a, qt.org_b
    quote, _ = await _full(qt, a)
    made = await _keep(qt, a, quote)
    theirs = _admin(b)
    assert (await _ok(qt, theirs, "GET", T))["templates"] == []
    path = f"{T}/{made['id']}"
    await _no(qt, theirs, "PATCH", path, {"updated_at": made["updated_at"], "name": "B"}, 404,
              "template_not_found")
    await _no(qt, theirs, "DELETE", path, None, 404, "template_not_found")
    await _no(qt, theirs, "GET", path, None, 404, "template_not_found")
    await _no(qt, theirs, "GET", f"{T}/no-id", None, 404, "template_not_found")
    await _no(qt, theirs, "POST", T, {"name": "B", "quote": _of(quote)}, 404, "quote_not_found")
    await _no(qt, theirs, "POST", f"/crm/deals/{_make(qt, b, 'crm_deals')}/quotes",
              _new(template_id=made["id"]), 404, "template_not_found")
    # The same name in the other company is free.
    mine = await _quote(qt, b, _make(qt, b, "crm_deals"), _item(await _product(qt, b)))
    await _keep(qt, b, mine)
    assert (await _ok(qt, _member(a), "GET", T))["templates"] == [made]


async def test_r8_the_gates_and_a_mirror_org(qt, app_engine, monkeypatch) -> None:
    from gateway.routes.crm import change_log

    o = qt.org_a
    admin = _admin(o)
    quote, _ = await _full(qt, o)
    made = await _keep(qt, o, quote)
    path, new = f"{T}/{made['id']}", {"name": "B", "quote": _of(quote)}
    rename = {"updated_at": made["updated_at"], "name": "B"}
    assert "quotes_kept" not in await _ok(qt, admin, "GET", "/crm/mode")
    acts = (("POST", T, new), ("PATCH", path, rename), ("DELETE", path, None))
    with monkeypatch.context() as off:
        off.setattr(get_settings(), "crm_quotes_orgs", qt.org_b, raising=False)
        assert not change_log.area_on("quote_template", o), "the history hides its rows too"
        for act, url, body in (*acts, ("GET", T, None), ("GET", path, None), ("POST", T, {"bad": 1})):
            assert (await _call(qt, admin, act, url, body)).status_code == 404
        assert (await _call(qt, _member(o), "POST", T, new)).status_code == 404, "404 before 403"
    _run(qt, "UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = CAST(:o AS uuid)", o=o)
    try:
        for act, url, body in acts[:2]:
            await _no(qt, admin, act, url, body, 409, "mirror_mode_quote")
        assert (await _ok(qt, admin, "GET", T))["templates"] == [made]
        said = await _ok(qt, admin, "GET", "/crm/mode")
        assert (said.get("quotes"), said["quotes_kept"]) == (None, True), "the screen asks for the list"
        # A template can hold the name of a person, so a delete works in each mode.
        assert (await _call(qt, _member(o), "DELETE", path, None)).status_code == 403
        await _ok(qt, admin, "DELETE", path, None, 204)
        assert (await _ok(qt, admin, "GET", T))["templates"] == []
    finally:
        _run(qt, "UPDATE crm_settings SET mode = 'native' WHERE organization_id = CAST(:o AS uuid)",
             o=o)


async def test_r8_the_history_names_the_write_and_no_text(qt, app_engine) -> None:
    o = qt.org_a
    admin = _admin(o)
    quote, _ = await _full(qt, o)
    made = await _keep(qt, o, quote)
    path = f"{T}/{made['id']}"
    now = await _ok(qt, admin, "PATCH", path, {"updated_at": made["updated_at"], "name": "B"})
    await _ok(qt, admin, "PATCH", path, {"updated_at": now["updated_at"], "quote": _of(quote)})
    await _ok(qt, admin, "DELETE", path, None, 204)
    rows = _run(qt, "SELECT action, summary, reversible, to_jsonb(l)::text AS whole FROM crm_change_log l "
                    "WHERE entity_id = :i ORDER BY id", i=made["id"])
    assert sorted(r.action for r in rows) == ["change", "change", "create", "delete"]
    for r in rows:
        assert r.reversible is False
        for word in ("Half now", "With a stand", "Machines", "Asha"):
            assert word not in r.whole
