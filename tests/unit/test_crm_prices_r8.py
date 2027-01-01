"""R8 — the prices of the catalog products (CRX 10f-1, task 6199).

Spec: ``project-docs/specs/crm_complete.md`` 10f. Code:
``gateway/routes/crm/prices.py`` and the object ``price`` of
``acb_common.app_manifests.crm_objects``. The hermetic half is
``test_crm_product_owner.py`` (section 8).

What this proves against a REAL Postgres, as the NON-privileged role of the
phase-4 rehearsal (no superuser, no BYPASSRLS), through the real ``/crm`` router:

1. A price of the past never changes. A change of a started price is 409
   ``price_started``, and the stored row is the same, byte for byte. A new
   price from a later day takes its place, and the old one stays.
2. A price that has not started changes in place. A stale ``updated_at`` is
   409, and a new price on a past day is 422 with no row.
3. Company B reads no price of company A, and changes none.
4. With ``CRM_PRICES_ORGS`` off, each price route answers 404, makes no row,
   and ``GET /crm/mode`` and ``GET /crm/products`` answer as before the slice.
5. An Excel price list comes in, all or nothing.
6. A Mirror org gets 409 ``mirror_mode_create`` on each write, and reads.
7. The review of 10f-1: with ``CRM_PRICES_ORGS`` off, the products make no
   ``price`` object. An org with no room for the price keeps its products,
   and each price route answers 409 ``catalog_no_room``.

"Today" is a fixed day (``prices._today``), so no test reads the clock.

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

import io
import json
import uuid
from datetime import date, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

OWNER = "system:crm"
TAG = uuid.uuid4().hex[:8]
DAY = date(2027, 3, 10)


def _app_dsn(ns: Any) -> str:
    return ns.app_url.render_as_string(hide_password=False)


def _member(org: str, name: str = "rep") -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=f"{name}.{TAG}@crx10f-r8.test", role=UserRole.EMPLOYEE,
                       access=build_access(["feature:crm"]), organization_id=org)


async def _call(p: Any, user: Any, method: str, path: str, body: Any = None, *,
                content: bytes | None = None) -> Any:
    """One request through the real CRM router, as *user*."""
    import httpx
    from acb_auth import get_current_user
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    from tests.unit._crm_app import crm_app

    async def _caller() -> Any:
        bind_tenant(user.organization_id)
        return user

    app = crm_app()
    app.dependency_overrides[get_current_user] = _caller
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://crm.test") as client:
                if content is not None:
                    return await client.request(method, path, content=content)
                return await client.request(method, path, json=body)
    finally:
        release_tenant(scope)


def _rows(p: Any, sql: str, **params: Any) -> list[Any]:
    """A read as the superuser, so RLS hides nothing."""
    with p.admin_engine.connect() as c:
        return list(c.execute(text(sql), params).all())


def _prices(p: Any, org: str) -> list[tuple[str, str]]:
    """The id and the stored data text of each price of *org*, by id."""
    return [(str(i), str(d)) for i, d in _rows(
        p, "SELECT r.id::text, r.data::text FROM studio_records r "
           "JOIN studio_objects o ON o.id = r.object_id JOIN apps a ON a.id = o.package_id "
           "WHERE a.organization_id = CAST(:o AS uuid) AND a.owner_email = :w "
           "AND o.name = 'price' ORDER BY r.id", o=org, w=OWNER)]


def _anchor_rows(p: Any, org: str) -> int:
    return int(_rows(p, "SELECT count(*) FROM apps WHERE organization_id = CAST(:o AS uuid) "
                        "AND owner_email = :w", o=org, w=OWNER)[0][0])


def _set_mode(p: Any, org: str, mode: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_settings SET mode = :m WHERE organization_id = CAST(:o AS uuid)"),
                  {"m": mode, "o": org})


def _set_today(monkeypatch: pytest.MonkeyPatch, day: date) -> None:
    from gateway.routes.crm import prices

    monkeypatch.setattr(prices, "_today", lambda: day)


@pytest.fixture
def ns(promoted, monkeypatch):  # noqa: F811 — a fixture
    """The promoted catalog with the CRM, the products and the prices on, in
    Native mode, cleaned after each test."""
    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    settings = get_settings()
    monkeypatch.setattr(settings, "crm_products_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "crm_prices_orgs", "*", raising=False)
    _set_today(monkeypatch, DAY)
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            c.execute(text(
                "INSERT INTO crm_settings (organization_id, access, mode) "
                "VALUES (CAST(:o AS uuid), 'everyone', 'native') "
                "ON CONFLICT (organization_id) DO UPDATE SET access = 'everyone', mode = 'native'"),
                {"o": org})
    yield promoted
    with promoted.admin_engine.begin() as c:
        for org in (promoted.org_a, promoted.org_b):
            c.execute(text("DELETE FROM apps WHERE organization_id = CAST(:o AS uuid) "
                           "AND owner_email = :w"), {"o": org, "w": OWNER})
            c.execute(text("DELETE FROM crm_settings WHERE organization_id = CAST(:o AS uuid)"),
                      {"o": org})


async def _product(ns: Any, org: str, sku: str = "PRN") -> str:
    made = await _call(ns, _member(org), "POST", "/crm/products",
                       {"sku": f"{sku}-{TAG}", "name": "3D printer"})
    assert made.status_code == 201, made.text
    return str(made.json()["id"])


async def _price(ns: Any, org: str, product: str, amount: str = "1250.50",
                 **more: Any) -> Any:
    return await _call(ns, _member(org), "POST", "/crm/prices",
                       {"product_id": product, "amount": amount, "currency": "INR", **more})


# ── 1. A price of the past never changes ────────────────────────────────────


async def test_r8_a_started_price_is_never_written_and_a_new_one_takes_its_place(
        ns, app_engine, monkeypatch) -> None:  # noqa: F811
    product = await _product(ns, ns.org_a)
    first = await _price(ns, ns.org_a, product)
    assert first.status_code == 201, first.text
    body = first.json()
    assert (body["amount"], body["currency"], body["valid_from"]) == ("1250.50", "INR", "2027-03-10")
    assert body["started"] is True
    before = _prices(ns, ns.org_a)
    # A week later, the member edits the price of the past.
    _set_today(monkeypatch, DAY + timedelta(days=7))
    for change in ({"amount": "1.00"}, {"valid_to": "2027-03-20"}, {"currency": "USD"},
                   {"valid_from": "2027-04-01"}):
        r = await _call(ns, _member(ns.org_a), "PATCH", f"/crm/prices/{body['id']}",
                        {"updated_at": body["updated_at"], **change})
        assert r.status_code == 409, (change, r.text)
        assert r.json()["detail"]["code"] == "price_started"
    assert _prices(ns, ns.org_a) == before, "the stored price is the same, byte for byte"
    # A new price on a past day is refused too, and writes nothing.
    past = await _price(ns, ns.org_a, product, "900", valid_from="2027-03-15")
    assert past.status_code == 422 and past.json()["detail"]["code"] == "price_in_past"
    assert _prices(ns, ns.org_a) == before
    # The new price from today takes its place. The old one stays.
    new = await _price(ns, ns.org_a, product, "1300")
    assert new.status_code == 201, new.text
    listed = await _call(ns, _member(ns.org_a), "GET", f"/crm/prices?product={product}")
    assert listed.status_code == 200, listed.text
    got = {r["id"]: r for r in listed.json()["prices"]}
    assert got[body["id"]]["amount"] == "1250.50" and got[body["id"]]["current"] is False
    assert got[new.json()["id"]]["current"] is True
    assert [r["valid_from"] for r in listed.json()["prices"]] == ["2027-03-17", "2027-03-10"]
    assert dict(_prices(ns, ns.org_a))[body["id"]] == dict(before)[body["id"]]


async def test_r8_a_price_that_has_not_started_changes_in_place(ns, app_engine) -> None:  # noqa: F811
    product = await _product(ns, ns.org_a)
    made = await _price(ns, ns.org_a, product, valid_from="2027-04-01")
    assert made.status_code == 201, made.text
    body = made.json()
    assert body["started"] is False
    r = await _call(ns, _member(ns.org_a), "PATCH", f"/crm/prices/{body['id']}",
                    {"updated_at": body["updated_at"], "amount": "1199", "valid_to": "2027-12-31"})
    assert r.status_code == 200, r.text
    assert (r.json()["amount"], r.json()["valid_to"]) == ("1199.00", "2027-12-31")
    # The read before the change is stale now.
    stale = await _call(ns, _member(ns.org_a), "PATCH", f"/crm/prices/{body['id']}",
                        {"updated_at": body["updated_at"], "amount": "1"})
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "price_changed"
    # A move of the start day into the past is refused.
    back = await _call(ns, _member(ns.org_a), "PATCH", f"/crm/prices/{body['id']}",
                       {"updated_at": r.json()["updated_at"], "valid_from": "2027-03-01"})
    assert back.status_code == 422 and back.json()["detail"]["code"] == "price_in_past"
    stored = json.loads(dict(_prices(ns, ns.org_a))[body["id"]])
    assert stored["amount"] == {"minor": 119900, "currency": "INR"}
    assert stored["slot"] == f"{product}|INR|2027-04-01"


async def test_r8_one_price_of_a_product_a_currency_and_a_day(ns, app_engine) -> None:  # noqa: F811
    product = await _product(ns, ns.org_a)
    assert (await _price(ns, ns.org_a, product)).status_code == 201
    again = await _price(ns, ns.org_a, product, "10")
    assert again.status_code == 409 and again.json()["detail"]["code"] == "price_day_taken"
    usd = await _call(ns, _member(ns.org_a), "POST", "/crm/prices",
                      {"product_id": product, "amount": "15", "currency": "USD"})
    assert usd.status_code == 201, usd.text
    assert len(_prices(ns, ns.org_a)) == 2


# ── 3. Org isolation ────────────────────────────────────────────────────────


async def test_r8_company_b_reads_and_changes_no_price_of_company_a(ns, app_engine) -> None:  # noqa: F811
    product = await _product(ns, ns.org_a)
    made = await _price(ns, ns.org_a, product, valid_from="2027-04-01")
    assert made.status_code == 201, made.text
    b = _member(ns.org_b)
    read = await _call(ns, b, "GET", f"/crm/prices?product={product}")
    assert read.status_code == 404 and read.json()["detail"]["code"] == "product_not_found"
    change = await _call(ns, b, "PATCH", f"/crm/prices/{made.json()['id']}",
                         {"updated_at": made.json()["updated_at"], "amount": "1"})
    assert change.status_code == 404, change.text
    add = await _price(ns, ns.org_b, product)
    assert add.status_code == 404 and add.json()["detail"]["code"] == "product_not_found"
    assert _prices(ns, ns.org_b) == []
    assert json.loads(dict(_prices(ns, ns.org_a))[made.json()["id"]])["amount"]["minor"] == 125050

    async def count_in_b(db: Any) -> int:
        return int((await db.execute(text(
            "SELECT count(*) FROM studio_records WHERE id = CAST(:i AS uuid)"),
            {"i": made.json()["id"]})).scalar_one())

    from acb_common.db import bind_tenant, release_tenant, tenant_session

    async with tenant_engine_scope(_app_dsn(ns)):
        token = bind_tenant(ns.org_b)
        try:
            async with tenant_session() as db:
                assert await count_in_b(db) == 0
        finally:
            release_tenant(token)


# ── 4. Flag off: the answers of before the slice ────────────────────────────


async def test_r8_with_the_flag_off_each_route_is_404_and_the_answers_are_as_before(
        ns, app_engine, monkeypatch) -> None:  # noqa: F811
    product = await _product(ns, ns.org_a)
    member = _member(ns.org_a)
    on_mode = (await _call(ns, member, "GET", "/crm/mode")).json()
    on_products = (await _call(ns, member, "GET", "/crm/products")).content
    assert on_mode.get("prices") is True
    monkeypatch.setattr(get_settings(), "crm_prices_orgs", "", raising=False)
    off_mode = await _call(ns, member, "GET", "/crm/mode")
    assert "prices" not in off_mode.json()
    assert off_mode.json() == {k: v for k, v in on_mode.items() if k != "prices"}
    assert (await _call(ns, member, "GET", "/crm/products")).content == on_products
    assert (await _call(ns, member, "GET", f"/crm/prices?product={product}")).status_code == 404
    assert (await _price(ns, ns.org_a, product)).status_code == 404
    assert (await _call(ns, member, "PATCH", f"/crm/prices/{uuid.uuid4()}",
                        {"updated_at": "2027-01-01T00:00:00Z"})).status_code == 404
    assert (await _call(ns, member, "POST", "/crm/prices/import", content=b"SKU,Price\n")
            ).status_code == 404
    assert _prices(ns, ns.org_a) == []
    # An org off the products list gets 404 too, and no anchor row.
    monkeypatch.setattr(get_settings(), "crm_prices_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "crm_products_orgs", str(ns.org_a), raising=False)
    with ns.admin_engine.begin() as c:
        c.execute(text("DELETE FROM apps WHERE organization_id = CAST(:o AS uuid) "
                       "AND owner_email = :w"), {"o": ns.org_b, "w": OWNER})
    assert (await _price(ns, ns.org_b, product)).status_code == 404
    assert "prices" not in (await _call(ns, _member(ns.org_b), "GET", "/crm/mode")).json()
    assert _anchor_rows(ns, ns.org_b) == 0


def _object_names(p: Any, org: str) -> list[str]:
    """The names of the objects of the system package ``crm`` of *org*."""
    return [str(n) for (n,) in _rows(
        p, "SELECT o.name FROM studio_objects o JOIN apps a ON a.id = o.package_id "
           "WHERE a.organization_id = CAST(:o AS uuid) AND a.owner_email = :w "
           "ORDER BY o.name", o=org, w=OWNER)]


def _drop_anchor(p: Any, org: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM apps WHERE organization_id = CAST(:o AS uuid) "
                       "AND owner_email = :w"), {"o": org, "w": OWNER})


async def test_r8_with_the_flag_off_the_products_make_no_price_object(
        ns, app_engine, monkeypatch) -> None:  # noqa: F811
    """The review of 10f-1: a dark price is never made while CRM_PRICES_ORGS is off.

    Mutation: let ``ensure_system_package`` sync each object of the manifest
    (drop ``want``) -> the products read makes ``price`` -> red."""
    _drop_anchor(ns, ns.org_a)
    monkeypatch.setattr(get_settings(), "crm_prices_orgs", "", raising=False)
    product = await _product(ns, ns.org_a)
    assert (await _call(ns, _member(ns.org_a), "GET", "/crm/products")).status_code == 200
    assert _object_names(ns, ns.org_a) == ["product"], "no price object with the flag off"
    # The flag on: the first price route makes the object.
    monkeypatch.setattr(get_settings(), "crm_prices_orgs", "*", raising=False)
    listed = await _call(ns, _member(ns.org_a), "GET", f"/crm/prices?product={product}")
    assert listed.status_code == 200, listed.text
    assert _object_names(ns, ns.org_a) == ["price", "product"]
    assert (await _price(ns, ns.org_a, product)).status_code == 201
    # The flag off again: the products still answer, and the price stays as it is.
    before = _prices(ns, ns.org_a)
    monkeypatch.setattr(get_settings(), "crm_prices_orgs", "", raising=False)
    assert (await _call(ns, _member(ns.org_a), "GET", "/crm/products")).status_code == 200
    assert _object_names(ns, ns.org_a) == ["price", "product"] and _prices(ns, ns.org_a) == before


async def test_r8_an_org_with_no_room_keeps_its_products_and_the_prices_say_409(
        ns, app_engine, monkeypatch) -> None:  # noqa: F811
    """The review of 10f-1 (P2): the price takes 3 hot fields. An org with room
    for the product and not for the price keeps each product route, and each
    price route answers 409 ``catalog_no_room``. Room later lets the price in.

    Mutation: drop ``_fitting`` from ``_sync_system`` -> the products read
    answers 409 ``catalog_no_room`` -> red."""
    from acb_common.app_manifests import crm_objects
    from gateway.studio import objects_store

    _drop_anchor(ns, ns.org_a)
    held = int(_rows(ns, "SELECT count(*) FROM studio_object_fields WHERE "
                         "organization_id = CAST(:o AS uuid) AND hot", o=ns.org_a)[0][0])
    product_hot = sum(1 for f in crm_objects.PRODUCT_OBJECT["fields"] if f.get("hot"))
    price_hot = sum(1 for f in crm_objects.PRICE_OBJECT["fields"] if f.get("hot"))
    assert price_hot == 3, "non-vacuity: the cost that the spec names"
    monkeypatch.setattr(objects_store, "MAX_HOT_PER_ORG", held + product_hot + price_hot - 1)
    product = await _product(ns, ns.org_a)
    assert (await _call(ns, _member(ns.org_a), "GET", "/crm/products")).status_code == 200
    for r in (await _call(ns, _member(ns.org_a), "GET", f"/crm/prices?product={product}"),
              await _price(ns, ns.org_a, product)):
        assert r.status_code == 409, r.text
        body = r.json()["detail"]
        assert body["code"] == "catalog_no_room" and "takes 3 hot fields" in body["message"]
    assert _object_names(ns, ns.org_a) == ["product"] and _prices(ns, ns.org_a) == []
    # A second product still comes in: the dark price refuses nothing of before.
    assert (await _product(ns, ns.org_a, "SCN"))
    # With room, the next price route makes the object.
    monkeypatch.setattr(objects_store, "MAX_HOT_PER_ORG", held + product_hot + price_hot)
    assert (await _price(ns, ns.org_a, product)).status_code == 201
    assert _object_names(ns, ns.org_a) == ["price", "product"]


async def test_r8_the_chat_tools_send_the_routes_of_the_screen(
        ns, app_engine, monkeypatch) -> None:  # noqa: F811
    """The review of 10f-1 (chat parity): the price tools reach the real
    routes, with the same refusals. A started price stays as it is, a Mirror
    org writes nothing, and company B reads no price of company A.

    Mutation: let ``crm_change_price`` skip its read of ``started`` and the
    route its check -> the stored price changes -> red."""
    from tests.unit._crm_agent_fakes import approve, load_agent_module
    from tests.unit.test_crm_answer_first_r8 import _through_the_crm

    agent = load_agent_module("crm_assistant_price_tools_r8")
    member = _member(ns.org_a)

    async def tool(fn: Any, who: Any = member) -> Any:
        monkeypatch.setattr(agent, "_current_user_email", lambda: who.email)
        monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "t6199-test-internal-token-0123456789")
        return await _through_the_crm(ns, who, monkeypatch, fn)

    approve(monkeypatch)
    product = await _product(ns, ns.org_a)
    sku = f"PRN-{TAG}"
    listed = await tool(lambda: agent.crm_list_products(sku.lower()))
    assert sku in listed and product in listed
    added = await tool(lambda: agent.crm_add_price(sku, "1250.50"))
    assert "Added the price" in added, added
    later = await tool(lambda: agent.crm_add_price(sku, "1300", valid_from="2027-04-01"))
    assert "Added the price" in later, later
    rows = {json.loads(d)["valid_from"]: i for i, d in _prices(ns, ns.org_a)}
    started, waiting = rows["2027-03-10"], rows["2027-04-01"]
    before = _prices(ns, ns.org_a)
    refused = await tool(lambda: agent.crm_change_price(sku, started, amount="1"))
    assert "never changes" in refused and _prices(ns, ns.org_a) == before
    past = await tool(lambda: agent.crm_add_price(sku, "9", valid_from="2027-03-01"))
    assert "price_in_past" in past and _prices(ns, ns.org_a) == before
    changed = await tool(lambda: agent.crm_change_price(sku, waiting, amount="1350"))
    assert "Changed the price" in changed, changed
    assert json.loads(dict(_prices(ns, ns.org_a))[waiting])["amount"]["minor"] == 135000
    said = await tool(lambda: agent.crm_list_prices(sku))
    assert "the price of today" in said and "1350.00" in said
    # Company B reads no price of company A, by the SKU or by the id.
    other = _member(ns.org_b)
    assert "No product has the SKU" in await tool(lambda: agent.crm_list_prices(sku), other)
    assert "product_not_found" in await tool(
        lambda: agent.crm_change_price(product, waiting, amount="1"), other)
    assert "product_not_found" in await tool(lambda: agent.crm_list_prices(product), other)
    # Mirror mode: the route refuses the write, and the tool says so.
    _set_mode(ns, ns.org_a, "mirror")
    before = _prices(ns, ns.org_a)
    blocked = await tool(lambda: agent.crm_add_price(sku, "2000", valid_from="2027-05-01"))
    assert "Added" not in blocked and _prices(ns, ns.org_a) == before


async def test_r8_the_chat_sets_the_gst_rate_with_the_route_of_the_screen(
        ns, app_engine, monkeypatch) -> None:  # noqa: F811
    """Company B changes no product of company A, and a product that somebody changed
    while the card waits stays as it is. Mutation: the tool reads the product again just
    before the write -> the value of somebody else is lost -> red."""
    from acb_skills import ask_tools

    from tests.unit._crm_agent_fakes import approve, load_agent_module
    from tests.unit.test_crm_answer_first_r8 import _through_the_crm

    agent = load_agent_module("crm_assistant_product_tax_r8")
    monkeypatch.setattr(get_settings(), "crm_quotes_orgs", "*", raising=False)
    member, other = _member(ns.org_a), _member(ns.org_b)

    async def tool(fn: Any, who: Any = member) -> Any:
        monkeypatch.setattr(agent, "_current_user_email", lambda: who.email)
        monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "t7538-test-internal-token-0123456789")
        return await _through_the_crm(ns, who, monkeypatch, fn)

    def stored() -> dict[str, Any]:
        [(data,)] = _rows(ns, "SELECT data::text FROM studio_records "
                              "WHERE id = CAST(:i AS uuid)", i=product)
        return json.loads(data)

    cards = approve(monkeypatch)
    product = await _product(ns, ns.org_a)
    sku = f"PRN-{TAG}"
    out = await tool(lambda: agent.crm_set_product_tax(sku, "5", "8485"))
    assert out.startswith("Changed") and len(cards) == 1, out
    assert stored()["gst_rate"] == "5" and stored()["hsn_sac"]["code"] == "8485"
    listed = await tool(lambda: agent.crm_list_products(sku))
    assert "GST «5»%, HSN/SAC «8485»" in listed
    before = stored()
    assert "No product has this id" in await tool(lambda: agent.crm_set_product_tax(product, "12"), other)
    assert "No product has" in await tool(lambda: agent.crm_set_product_tax(sku, "12"), other)
    assert stored() == before and len(cards) == 1

    async def late(**_kw: Any) -> bool:
        with ns.admin_engine.begin() as c:
            c.execute(text("UPDATE studio_records SET updated_at = now() + interval '1 second', "
                           "data = jsonb_set(data, '{gst_rate}', '\"28\"') "
                           "WHERE id = CAST(:i AS uuid)"), {"i": product})
        return True

    monkeypatch.setattr(ask_tools, "request_confirmation", late)
    out = await tool(lambda: agent.crm_set_product_tax(product, "12"))
    assert "Somebody changed this product" in out and stored()["gst_rate"] == "28"


# ── 5. The Excel price list ─────────────────────────────────────────────────


def _xlsx(*rows: list[Any]) -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Prices"
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


async def test_r8_an_excel_price_list_comes_in_all_or_nothing(ns, app_engine) -> None:  # noqa: F811
    a = await _product(ns, ns.org_a, "A")
    b = await _product(ns, ns.org_a, "B")
    good = _xlsx(["Item code", "Rate", "Currency", "Effective from", "Valid until"],
                 [f"A-{TAG}", 1250.5, "INR", date(2027, 3, 12), None],
                 [f"B-{TAG}", 99, "usd", None, date(2027, 12, 31)])
    # One bad row refuses the whole file, and writes nothing.
    bad = _xlsx(["SKU", "Price"], [f"A-{TAG}", 10], ["NO-SUCH", 5])
    refused = await _call(ns, _member(ns.org_a), "POST", "/crm/prices/import", content=bad)
    assert refused.status_code == 422, refused.text
    detail = refused.json()["detail"]
    assert detail["code"] == "rows_refused" and [p["row"] for p in detail["problems"]] == [3]
    assert _prices(ns, ns.org_a) == []
    made = await _call(ns, _member(ns.org_a), "POST", "/crm/prices/import", content=good)
    assert made.status_code == 201, made.text
    assert made.json() == {"added": 2, "rows": 2}
    stored = sorted((json.loads(d)["product"]["id"], json.loads(d)["amount"]["minor"],
                     json.loads(d)["currency"], json.loads(d)["valid_from"],
                     json.loads(d).get("valid_to")) for _, d in _prices(ns, ns.org_a))
    assert stored == sorted([(a, 125050, "INR", "2027-03-12", None),
                             (b, 9900, "USD", "2027-03-10", "2027-12-31")])
    # The same file again clashes with its own prices, and adds none.
    again = await _call(ns, _member(ns.org_a), "POST", "/crm/prices/import", content=good)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "price_day_taken"
    assert len(_prices(ns, ns.org_a)) == 2
    # A file with no price column says so.
    none = await _call(ns, _member(ns.org_a), "POST", "/crm/prices/import",
                       content=_xlsx(["SKU", "Name"], [f"A-{TAG}", "x"]))
    assert none.status_code == 422 and none.json()["detail"]["code"] == "columns_missing"
    # Company B imports the same file: it has no such product.
    other = await _call(ns, _member(ns.org_b), "POST", "/crm/prices/import", content=good)
    assert other.status_code == 422 and other.json()["detail"]["code"] == "rows_refused"
    assert _prices(ns, ns.org_b) == []


# ── 6. Mirror mode ──────────────────────────────────────────────────────────


async def test_r8_a_mirror_org_gets_409_on_each_write_and_still_reads(ns, app_engine) -> None:  # noqa: F811
    product = await _product(ns, ns.org_a)
    made = await _price(ns, ns.org_a, product, valid_from="2027-04-01")
    assert made.status_code == 201, made.text
    before = _prices(ns, ns.org_a)
    _set_mode(ns, ns.org_a, "mirror")
    member = _member(ns.org_a)
    writes = [
        await _price(ns, ns.org_a, product, "1"),
        await _call(ns, member, "PATCH", f"/crm/prices/{made.json()['id']}",
                    {"updated_at": made.json()["updated_at"], "amount": "1"}),
        await _call(ns, member, "POST", "/crm/prices/import",
                    content=_xlsx(["SKU", "Price"], [f"PRN-{TAG}", 1])),
    ]
    for r in writes:
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["code"] == "mirror_mode_create"
    assert _prices(ns, ns.org_a) == before
    read = await _call(ns, member, "GET", f"/crm/prices?product={product}")
    assert read.status_code == 200 and len(read.json()["prices"]) == 1
    assert "prices" not in (await _call(ns, member, "GET", "/crm/mode")).json()
