"""R8 — the quotes of a deal (CRX 10g-1, task 7089).

Spec: ``project-docs/specs/crm_complete.md`` §16 10g. Code: ``routes/crm/quotes.py`` and
``quote_money.py``. The pure half is ``test_crm_quote_money.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the phase-4
rehearsal, through the real ``/crm`` router, with two organizations:

1. The migration runs again with no change, both tables hold FORCE RLS, and the CHECKs
   refuse a line that lies.
2. Dark: off one of the three flags each path is 404, also for a bad body.
3. The routes give the hand count of 20 quotes, to the paisa.
4. The server owns the price: it copies it, a save keeps it, and a missing one is null.
5. No quote crosses an org or a deal.
6. A deal in the bin, a restore, a delete for good, a merge of its company.
7. Two saves, two creates and one key twice.
8. The discount rule, a Mirror org, and the bounds.
9. "Download a copy" and the counts of the start over hold the quotes.

Without ``TENANT_LADDER_DATABASE_URL`` every test here SKIPS, and the run reads green.
A skip is not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import asyncio
import csv
import io
import json
import subprocess
import uuid
import zipfile
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit._crm_quote_sums import QUOTES
from tests.unit._tenant_ladder import HARNESS_POLICY, tenant_engine_scope
from tests.unit.test_crm_product_r8 import _admin, _app_dsn, _call, _in_org, _member, _scalar
from tests.unit.test_crm_recycle_r8 import _make, _run, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_ROOT = Path(__file__).resolve().parents[2]
DAY = date(2027, 3, 10)
BUYER = {"name": "Asha Traders", "address": "12 Mill Road\nPune", "state_code": "MH",
         "pin": "411001", "gstin": "27AAPFU0939F1ZV"}
BLANK = dict.fromkeys(BUYER, "")


def _today(monkeypatch: Any, day: date) -> None:
    from gateway.routes.crm import prices

    monkeypatch.setattr(prices, "_today", lambda: day)


@pytest.fixture
def qs(ns, monkeypatch):
    """Two Native orgs with stages, the products, the prices and the quotes on."""
    for flag in ("crm_products_orgs", "crm_prices_orgs", "crm_quotes_orgs", "crm_merge_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*", raising=False)
    _today(monkeypatch, DAY)

    def wipe() -> None:
        for org in (ns.org_a, ns.org_b):
            _run(ns, "DELETE FROM crm_quotes WHERE organization_id = CAST(:o AS uuid)", o=org)
            _run(ns, "DELETE FROM apps WHERE organization_id = CAST(:o AS uuid) "
                     "AND owner_email = 'system:crm'", o=org)

    wipe()
    yield ns
    wipe()


# ── The helpers ─────────────────────────────────────────────────────────────


async def _ok(p: Any, user: Any, method: str, path: str, body: Any = None,
              status: int = 200) -> Any:
    r = await _call(p, user, method, path, body)
    assert r.status_code == status, r.text
    return r.json() if r.content else None


async def _no(p: Any, user: Any, method: str, path: str, body: Any, status: int,
              code: str | None = None) -> Any:
    r = await _call(p, user, method, path, body)
    assert r.status_code == status, r.text
    detail = r.json()["detail"]
    if code is not None:
        assert detail["code"] == code, r.text
    return detail


async def _product(p: Any, org: str, price: str | None = "100.00", currency: str = "INR") -> str:
    made = await _ok(p, _member(org), "POST", "/crm/products", {
        "sku": f"S{uuid.uuid4().hex[:10]}", "name": "3D printer", "hsn_sac": "8485",
        "unit": "NOS", "gst_rate": "18"}, 201)
    if price is not None:
        await _price(p, org, made["id"], price, currency)
    return str(made["id"])


async def _price(p: Any, org: str, product: str, amount: str, currency: str = "INR") -> Any:
    return await _ok(p, _member(org), "POST", "/crm/prices", {
        "product_id": product, "amount": amount, "currency": currency}, 201)


def _item(product: str, qty: Any = "1", bp: int = 0) -> dict[str, Any]:
    return {"kind": "item", "product_id": product, "qty": qty, "discount_bp": bp}


def _new(*lines: Any, **more: Any) -> dict[str, Any]:
    return {"idem_key": str(uuid.uuid4()), "currency": "INR", "lines": list(lines), **more}


async def _quote(p: Any, org: str, deal: str, *lines: Any, user: Any = None,
                 **more: Any) -> dict[str, Any]:
    return await _ok(p, user or _member(org), "POST", f"/crm/deals/{deal}/quotes",
                     _new(*lines, **more), 201)


def _save(quote: Mapping[str, Any], *lines: Any, **more: Any) -> dict[str, Any]:
    """The body of a save of *quote*. With no *lines*, each line stays as it is."""
    kept = [{k: v for k, v in x.items()
             if k in ("id", "kind", "text", "qty", "discount_bp")} for x in quote["lines"]]
    return {"updated_at": quote["updated_at"], "quote_date": quote["quote_date"],
            "valid_until": quote["valid_until"], "bill_to": quote["bill_to"],
            "ship_to": quote["ship_to"], "lines": list(lines) or kept, **more}


async def test_r8_the_gst_fields_of_a_product_change_and_an_old_quote_keeps_its_own(
        qs, app_engine) -> None:
    """CRX 10f-3 (task 7511). Mutations: write the line too; skip the version check; write
    the field that the body does not name."""
    o = qs.org_a
    member, deal = _member(o), _make(qs, o, "crm_deals")
    product = await _product(qs, o)
    path = f"/crm/products/{product}"
    made = await _quote(qs, o, deal, _item(product))
    page = await _ok(qs, member, "GET", "/crm/products?limit=100")
    row = next(x for x in page["products"] if x["id"] == product)

    async def patch(body: Any, seen: Any = None, user: Any = None) -> Any:
        return await _call(qs, user or member, "PATCH", path, {
            "updated_at": (seen or row)["updated_at"], **body})

    # Each refusal leaves the product as it is.
    for body, status, code in (
            ({}, 422, "nothing_to_change"), ({"gst_rate": "19"}, 422, "gst_rate_invalid"),
            ({"gst_rate": ""}, 422, "gst_rate_invalid"),
            ({"hsn_sac": "84"}, 422, "hsn_sac_invalid"), ({"hsn_sac": ""}, 422, "hsn_sac_invalid"),
            ({"name": "X"}, 422, None), ({"gst_rate": 5}, 422, None)):
        r = await patch(body)
        assert r.status_code == status, r.text
        assert code is None or r.json()["detail"]["code"] == code
    # Another organization, and an id that is not there.
    r = await patch({"gst_rate": "5"}, user=_member(qs.org_b))
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "product_not_found")
    for bad in ("no-id", str(uuid.uuid4())):
        await _no(qs, member, "PATCH", f"/crm/products/{bad}",
                  {"updated_at": row["updated_at"], "gst_rate": "5"}, 404, "product_not_found")
    same = await _ok(qs, member, "GET", "/crm/products?limit=100")
    assert next(x for x in same["products"] if x["id"] == product) == row

    # One field changes, and the other field stays. Only the list names the picture.
    r = await patch({"gst_rate": "5"})
    assert r.status_code == 200, r.text
    new = r.json()
    assert {k: v for k, v in new.items() if k not in ("updated_at", "gst_rate")} == {
        k: v for k, v in row.items() if k not in ("updated_at", "gst_rate", "picture")}
    assert new["gst_rate"] == "5" and new["updated_at"] != row["updated_at"]
    # The old version is refused, and nothing changes.
    r = await patch({"hsn_sac": None})
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "product_changed")
    assert r.json()["detail"]["product"] == new, "the values of now"
    # The quote of before keeps its rate. A new quote, and today's price, take the new one.
    old = await _ok(qs, member, "GET", f"/crm/quotes/{made['id']}")
    assert old["lines"][0]["gst_bp"] == 1800 and old["updated_at"] == made["updated_at"]
    assert (await _quote(qs, o, deal, _item(product)))["lines"][0]["gst_bp"] == 500
    line = {k: old["lines"][0][k] for k in ("id", "kind", "qty", "discount_bp")}
    kept = await _ok(qs, member, "PUT", f"/crm/quotes/{old['id']}", _save(old, line))
    assert kept["lines"][0]["gst_bp"] == 1800
    took = await _ok(qs, member, "PUT", f"/crm/quotes/{old['id']}",
                     _save(kept, {**line, "use_today_price": True}))
    assert took["lines"][0]["gst_bp"] == 500
    # A null clears a field. No rate is not the rate 0.
    r = await patch({"gst_rate": None, "hsn_sac": None}, new)
    assert r.status_code == 200 and (r.json()["gst_rate"], r.json()["hsn_sac"]) == (None, None)
    r = await patch({"gst_rate": "0", "hsn_sac": "998713"}, r.json())
    assert (r.json()["gst_rate"], r.json()["hsn_sac"], r.json()["sku"]) == ("0", "998713", row["sku"])


async def test_r8_the_gst_fields_need_the_quotes_flag_and_a_native_org(
        qs, app_engine, monkeypatch) -> None:
    o = qs.org_a
    product = await _product(qs, o)
    member, path = _member(o), f"/crm/products/{product}"
    page = await _ok(qs, member, "GET", "/crm/products?limit=100")
    row = next(x for x in page["products"] if x["id"] == product)
    with monkeypatch.context() as off:
        off.setattr(get_settings(), "crm_quotes_orgs", qs.org_b, raising=False)
        for body in ({"updated_at": row["updated_at"], "gst_rate": "5"}, {"bad": 1}, None):
            assert (await _call(qs, member, "PATCH", path, body)).status_code == 404
    _run(qs, "UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = CAST(:o AS uuid)", o=o)
    await _no(qs, member, "PATCH", path, {"updated_at": row["updated_at"], "gst_rate": "5"},
              409, "mirror_mode_create")
    _run(qs, "UPDATE crm_settings SET mode = 'native' WHERE organization_id = CAST(:o AS uuid)", o=o)
    again = await _ok(qs, member, "GET", "/crm/products?limit=100")
    assert next(x for x in again["products"] if x["id"] == product) == row


def _stored(p: Any, org: str) -> list[Any]:
    """Each row of both tables of *org*, as text, as the superuser."""
    return [r[0] for t in ("crm_quotes", "crm_quote_lines") for r in _run(
        p, f"SELECT to_jsonb(t)::text FROM {t} t WHERE organization_id = CAST(:o AS uuid) "
           "ORDER BY id", o=org)]


def _issue(p: Any, quote: str) -> None:
    """What the first download writes (``test_crm_quote_pdf_r8.py`` proves the route)."""
    _run(p, "UPDATE crm_quotes SET issued_at = now() WHERE id = CAST(:q AS uuid)", q=quote)


def _calls(deal: str, quote: str, body: Any = None) -> tuple[tuple[str, str, Any], ...]:
    return (("GET", f"/crm/deals/{deal}/quotes", None),
            ("POST", f"/crm/deals/{deal}/quotes", _new() if body is None else body),
            ("GET", f"/crm/quotes/{quote}", None),
            ("PUT", f"/crm/quotes/{quote}", _put_any() if body is None else body),
            ("DELETE", f"/crm/quotes/{quote}", None),
            ("POST", f"/crm/quotes/{quote}/pdf", {"updated_at": "2027-01-01T00:00:00Z"}),
            ("POST", f"/crm/quotes/{quote}/next", _next_any() if body is None else body),
            ("POST", f"/crm/quotes/{quote}/copy",
             {**_next_any(), "deal_id": deal} if body is None else body))


def _next_any() -> dict[str, Any]:
    return {"idem_key": str(uuid.uuid4()), "today": "2027-03-10"}


def _put_any() -> dict[str, Any]:
    return {"updated_at": "2027-01-01T00:00:00+00:00", "quote_date": "2027-03-10",
            "valid_until": None, "bill_to": {}, "ship_to": {}, "lines": []}


# ── 1. The schema ───────────────────────────────────────────────────────────


def test_r8_the_migration_runs_again_and_forces_rls(qs) -> None:
    files = [f for f in (_ROOT / "infra" / "postgres").glob("*.sql")
             if "CREATE TABLE IF NOT EXISTS crm_quotes" in f.read_text(encoding="utf-8")]
    assert len(files) == 1
    dsn = qs.admin_engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
    for _ in range(2):
        done = subprocess.run(["psql", dsn, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(files[0])],
                              capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
    for table in ("crm_quotes", "crm_quote_lines"):
        assert tuple(_run(qs, "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                              "WHERE oid = to_regclass(:t)", t=table)[0]) == (True, True)
        found = {r[0] for r in _run(
            qs, "SELECT policyname FROM pg_policies WHERE tablename = :t", t=table)}
        assert found & {f"{table}_tenant_isolation", HARNESS_POLICY}
    targets = {r[0] for r in _run(
        qs, "SELECT DISTINCT confrelid::regclass::text FROM pg_constraint WHERE contype = 'f' "
            "AND conrelid IN ('crm_quotes'::regclass, 'crm_quote_lines'::regclass)")}
    assert targets == {"organization", "crm_quotes"}, "no key to a deal, a contact or a company"


def _migration(words: str) -> Path:
    files = [f for f in (_ROOT / "infra" / "postgres").glob("*.sql")
             if words in f.read_text(encoding="utf-8")]
    assert len(files) == 1
    return files[0]


async def test_r8_the_column_of_the_rate_runs_again_and_takes_an_old_insert(
        qs, app_engine) -> None:
    """Old code meets the new column: its INSERT names no rate, and its line has none (R6)."""
    dsn = qs.admin_engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
    path = _migration("ADD COLUMN IF NOT EXISTS gst_bp")
    made = await _quote(qs, qs.org_a, _make(qs, qs.org_a, "crm_deals"),
                        _item(await _product(qs, qs.org_a)))
    for _ in range(2):
        done = subprocess.run(["psql", dsn, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(path)],
                              capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
    _run(qs, "INSERT INTO crm_quote_lines (organization_id, quote_id, position, kind, product_id, "
             "name, qty) VALUES (CAST(:o AS uuid), CAST(:q AS uuid), 1, 'item', "
             "gen_random_uuid(), 'Old', 1)", o=qs.org_a, q=made["id"])
    got = await _ok(qs, _member(qs.org_a), "GET", f"/crm/quotes/{made['id']}")
    assert [x["gst_bp"] for x in got["lines"]] == [1800, None]


@pytest.mark.parametrize("bad", [
    {"kind": "item", "product_id": str(uuid.uuid4()), "name": "A", "qty": 0},
    {"kind": "item", "product_id": str(uuid.uuid4()), "name": "A", "qty": 1, "gst_bp": -1},
    {"kind": "item", "product_id": str(uuid.uuid4()), "name": "A", "qty": 1, "gst_bp": 10001},
    {"kind": "note", "text": "A", "gst_bp": 0},
    {"kind": "item", "product_id": str(uuid.uuid4()), "name": "A", "qty": 1, "price_minor": 5},
    {"kind": "item", "product_id": str(uuid.uuid4()), "name": "A", "qty": 1,
     "discount_bp": 10001},
    {"kind": "item", "name": "A", "qty": 1},
    {"kind": "section", "text": "A", "qty": 1},
    {"kind": "note"},
    {"kind": "total", "text": "A"},
])
async def test_r8_the_table_refuses_a_line_that_lies(qs, app_engine, bad) -> None:
    deal = _make(qs, qs.org_a, "crm_deals")
    quote = await _quote(qs, qs.org_a, deal)
    row = {"organization_id": qs.org_a, "quote_id": quote["id"], "position": 0, **bad}
    kinds = {"organization_id": "uuid", "quote_id": "uuid", "product_id": "uuid"}
    with pytest.raises(IntegrityError):
        _run(qs, f"INSERT INTO crm_quote_lines ({', '.join(row)}) VALUES ("
                 + ", ".join(f"CAST(:{k} AS {kinds[k]})" if k in kinds else f":{k}" for k in row)
                 + ")", **row)


async def test_r8_a_line_cannot_name_a_quote_of_another_org(qs, app_engine) -> None:
    """A foreign key check skips RLS, so the key itself holds the org."""
    quote = await _quote(qs, qs.org_a, _make(qs, qs.org_a, "crm_deals"))
    with pytest.raises(IntegrityError):
        _run(qs, "INSERT INTO crm_quote_lines (organization_id, quote_id, position, kind, text) "
                 "VALUES (CAST(:o AS uuid), CAST(:q AS uuid), 0, 'note', 'x')",
             o=qs.org_b, q=quote["id"])


# ── 2. Dark ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("off", ["crm_quotes_orgs", "crm_prices_orgs", "crm_products_orgs"])
async def test_r8_off_one_flag_each_path_is_404(qs, app_engine, monkeypatch, off) -> None:
    deal = _make(qs, qs.org_a, "crm_deals")
    quote = await _quote(qs, qs.org_a, deal)
    before = _stored(qs, qs.org_a)
    monkeypatch.setattr(get_settings(), off, qs.org_b, raising=False)
    for user in (_member(qs.org_a), _admin(qs.org_a)):
        for call in (*_calls(deal, quote["id"]), *_calls(deal, "no-id", {"bogus": 1})):
            r = await _call(qs, user, *call)
            assert (r.status_code, r.json()) == (404, {"detail": "Not Found"}), call
    assert "quotes" not in await _ok(qs, _member(qs.org_a), "GET", "/crm/mode")
    assert (await _ok(qs, _member(qs.org_b), "GET", "/crm/mode"))["quotes"] is True
    assert _stored(qs, qs.org_a) == before, "a flip back deletes no quote"


# ── 3. The hand count ───────────────────────────────────────────────────────


async def test_r8_twenty_quotes_equal_the_hand_count(qs, app_engine) -> None:
    """Each quote of the fixture through the routes: the create, the read and a save."""
    user, products = _admin(qs.org_a), {}
    deal = _make(qs, qs.org_a, "crm_deals")
    for sheet in QUOTES:
        lines = []
        for x in sheet.lines:
            key = (x.price, sheet.currency)
            if key not in products:
                products[key] = await _product(qs, qs.org_a, *key)
            lines.append(_item(products[key], x.qty, x.discount_bp))
        made = await _quote(qs, qs.org_a, deal, *lines, user=user, currency=sheet.currency)
        read = await _ok(qs, user, "GET", f"/crm/quotes/{made['id']}")
        saved = await _ok(qs, user, "PUT", f"/crm/quotes/{made['id']}", _save(read))
        for got in (made, read, saved):
            assert [x["amount"] for x in got["lines"]] == [x.amount for x in sheet.lines], sheet.name
            assert (got["subtotal"], got["state"]) == (sheet.subtotal, "priced"), sheet.name
    listed = (await _ok(qs, user, "GET", f"/crm/deals/{deal}/quotes"))["quotes"]
    assert [q["subtotal"] for q in reversed(listed)] == [q.subtotal for q in QUOTES]
    assert [q["version"] for q in listed] == list(range(20, 0, -1))
    assert not {"lines", "bill_to", "ship_to"} & set(listed[0]), "the list names no buyer"


# ── 4. The price ────────────────────────────────────────────────────────────


async def test_r8_a_quote_reads_back_as_it_was_written(qs, app_engine) -> None:
    deal = _make(qs, qs.org_a, "crm_deals")
    product = await _product(qs, qs.org_a, "1250.50")
    made = await _quote(
        qs, qs.org_a, deal, {"kind": "section", "text": " Machines "}, _item(product, "3", 750),
        {"kind": "note", "text": "Ships in two boxes.\nनमस्ते"},
        bill_to={**BUYER, "gstin": "27 aapfu0939f1zv"}, valid_until="2027-04-09")
    assert (made["version"], made["currency"], made["quote_date"], made["valid_until"]) == (
        1, "INR", "2027-03-10", "2027-04-09")
    assert made["bill_to"] == BUYER and made["ship_to"] == BLANK
    section, item, note = made["lines"]
    assert section == {"id": section["id"], "kind": "section", "text": "Machines"}
    assert note["text"] == "Ships in two boxes.\nनमस्ते"
    assert {k: item[k] for k in ("name", "hsn_sac", "unit", "qty", "price", "amount",
                                 "price_day", "needs_price")} == {
        "name": "3D printer", "hsn_sac": "8485", "unit": "NOS", "qty": "3", "price": "1250.50",
        "amount": "3470.14", "price_day": "2027-03-10", "needs_price": False}
    assert made["created_by"] == _member(qs.org_a).email
    assert await _ok(qs, _member(qs.org_a), "GET", f"/crm/quotes/{made['id']}") == made
    # A new order of the lines, one line gone, and the ids stay.
    body = _save(made)
    body["lines"] = [body["lines"][2], body["lines"][1]]
    saved = await _ok(qs, _member(qs.org_a), "PUT", f"/crm/quotes/{made['id']}", body)
    assert saved["lines"] == [note, item]
    assert saved["updated_at"] > made["updated_at"] and saved["created_at"] == made["created_at"]
    await _ok(qs, _member(qs.org_a), "DELETE", f"/crm/quotes/{made['id']}", status=204)
    assert _stored(qs, qs.org_a) == []


async def test_r8_a_save_keeps_the_price_and_only_a_press_changes_it(
        qs, app_engine, monkeypatch) -> None:
    """Mutations: a save that reads the price again; a price that a new line keeps old."""
    member, deal = _member(qs.org_a), _make(qs, qs.org_a, "crm_deals")
    product = await _product(qs, qs.org_a, "100.00")
    made = await _quote(qs, qs.org_a, deal, _item(product, "2"))
    _today(monkeypatch, DAY + timedelta(days=7))
    new_price = await _price(qs, qs.org_a, product, "130.00")
    path = f"/crm/quotes/{made['id']}"
    line = _save(made)["lines"][0]
    saved = await _ok(qs, member, "PUT", path, _save(made, {**line, "qty": "3"}))
    assert (saved["lines"][0]["price"], saved["subtotal"]) == ("100.00", "300.00")
    assert saved["lines"][0]["price_day"] == "2027-03-10"
    saved = await _ok(qs, member, "PUT", path, _save(saved, {**line, "qty": "3"}, _item(product)))
    assert [x["price"] for x in saved["lines"]] == ["100.00", "130.00"]
    saved = await _ok(qs, member, "PUT", path, _save(
        saved, {**line, "qty": "3", "use_today_price": True}))
    assert (saved["lines"][0]["id"], saved["lines"][0]["price"], saved["subtotal"]) == (
        line["id"], "130.00", "390.00")
    assert (saved["lines"][0]["price_id"], saved["lines"][0]["price_day"]) == (
        new_price["id"], "2027-03-17")


def _rate(p: Any, product: str, rate: str | None) -> None:
    """The GST rate of a product in the catalog. None takes the key away."""
    _run(p, "UPDATE studio_records SET data = (data - 'gst_rate') || CAST(:d AS jsonb) "
            "WHERE id = CAST(:i AS uuid)",
         d=json.dumps({} if rate is None else {"gst_rate": rate}), i=product)


async def test_r8_a_line_keeps_the_gst_rate_of_its_day(qs, app_engine) -> None:
    """In two organizations. Mutations: a save that reads the rate again; no rate that reads
    as 0; a rate of 0 that reads as none; a press that leaves the old rate."""
    rates = {qs.org_a: ("18", "0", None, "0.25"), qs.org_b: ("5", None, "40", "0.1")}
    want = {qs.org_a: [1800, 0, None, 25], qs.org_b: [500, None, 4000, 10]}
    made = {}
    for org, each in rates.items():
        products = [await _product(qs, org) for _ in each]
        for product, rate in zip(products, each, strict=True):
            _rate(qs, product, rate)
        made[org] = await _quote(qs, org, _make(qs, org, "crm_deals"), *map(_item, products))
        assert [x["gst_bp"] for x in made[org]["lines"]] == want[org]
        for product in products:
            _rate(qs, product, "3")
    for org, quote in made.items():
        member, path = _member(org), f"/crm/quotes/{quote['id']}"
        assert await _ok(qs, member, "GET", path) == quote
        lines = _save(quote)["lines"]
        saved = await _ok(qs, member, "PUT", path, _save(
            quote, *[{**x, "qty": "2"} for x in lines]))
        assert [x["gst_bp"] for x in saved["lines"]] == want[org]
        saved = await _ok(qs, member, "PUT", path, _save(
            saved, {**lines[0], "use_today_price": True}, *lines[1:]))
        assert [x["gst_bp"] for x in saved["lines"]] == [300, *want[org][1:]]


async def test_r8_a_missing_price_is_null_and_never_zero(qs, app_engine) -> None:
    member, deal = _member(qs.org_a), _make(qs, qs.org_a, "crm_deals")
    priced, bare = await _product(qs, qs.org_a), await _product(qs, qs.org_a, None)
    dollars = await _product(qs, qs.org_a, "9.00", "USD")
    made = await _quote(qs, qs.org_a, deal, _item(priced), _item(bare), _item(dollars))
    assert [(x["price"], x["amount"], x["needs_price"]) for x in made["lines"]] == [
        ("100.00", "100.00", False), (None, None, True), (None, None, True)]
    assert (made["subtotal"], made["state"]) == (None, "needs_price")
    listed = (await _ok(qs, member, "GET", f"/crm/deals/{deal}/quotes"))["quotes"][0]
    assert (listed["subtotal"], listed["state"], listed["item_count"]) == (None, "needs_price", 3)
    path, lines = f"/crm/quotes/{made['id']}", _save(made)["lines"]
    # A press with no price of today changes nothing.
    said = await _no(qs, member, "PUT", path, _save(
        made, {**lines[0]}, {**lines[1], "use_today_price": True}), 422, "no_price_today")
    assert said["field"] == "lines.1"
    await _price(qs, qs.org_a, bare, "50.00")
    saved = await _ok(qs, member, "PUT", path, _save(made))
    assert saved["lines"][1]["price"] is None, "a save reads no price"
    saved = await _ok(qs, member, "PUT", path, _save(
        saved, lines[0], {**lines[1], "use_today_price": True}))
    assert (saved["subtotal"], saved["state"]) == ("150.00", "priced")
    empty = await _quote(qs, qs.org_a, deal)
    assert (empty["subtotal"], empty["state"], empty["lines"]) == (None, "empty", [])


async def test_r8_the_batch_read_gives_the_price_of_the_one_rule(
        qs, app_engine, monkeypatch) -> None:
    """More than 100 prices, a price that ended, one of tomorrow and another currency.
    Mutations: stop at the first page; the first price of the product in any currency."""
    from gateway.routes.crm import prices

    member, deal = _member(qs.org_a), _make(qs, qs.org_a, "crm_deals")
    old, ended = await _product(qs, qs.org_a, None), await _product(qs, qs.org_a, None)
    _today(monkeypatch, DAY - timedelta(days=200))
    await _price(qs, qs.org_a, old, "11.00")
    await _price(qs, qs.org_a, ended, "20.00")
    for n in range(60):
        _today(monkeypatch, DAY - timedelta(days=150 - n))
        for product in (old, ended):
            await _price(qs, qs.org_a, product, f"{n}.07", "USD")
    _today(monkeypatch, DAY - timedelta(days=10))
    await _ok(qs, member, "POST", "/crm/prices", {
        "product_id": ended, "amount": "30.00", "currency": "INR",
        "valid_to": (DAY - timedelta(days=1)).isoformat()}, 201)
    _today(monkeypatch, DAY)
    await _ok(qs, member, "POST", "/crm/prices", {
        "product_id": old, "amount": "99.00", "currency": "INR",
        "valid_from": (DAY + timedelta(days=1)).isoformat()}, 201)
    made = await _quote(qs, qs.org_a, deal, _item(old), _item(ended), _item(old))
    assert [x["price"] for x in made["lines"]] == ["11.00", "20.00", "11.00"]
    for product, line in ((old, made["lines"][0]), (ended, made["lines"][1])):
        rows = (await _ok(qs, member, "GET", f"/crm/prices?product={product}"))["prices"]
        assert [r["id"] for r in rows if r["current"] and r["currency"] == "INR"] == [
            line["price_id"]], prices.current_ids.__name__


@pytest.mark.parametrize("extra", [
    {"price": "1.00"}, {"price_minor": 100}, {"amount": "1.00"}, {"tax": "18"},
    {"gst_rate": "18"}, {"gst_bp": 1800}, {"total": "1"}, {"price_id": str(uuid.uuid4())}])
async def test_r8_a_line_with_a_price_a_tax_or_a_sum_is_422(qs, app_engine, extra) -> None:
    member, deal = _member(qs.org_a), _make(qs, qs.org_a, "crm_deals")
    product = await _product(qs, qs.org_a)
    made = await _quote(qs, qs.org_a, deal, _item(product))
    before = _stored(qs, qs.org_a)
    await _no(qs, member, "POST", f"/crm/deals/{deal}/quotes",
              _new({**_item(product), **extra}), 422)
    await _no(qs, member, "PUT", f"/crm/quotes/{made['id']}",
              _save(made, {**_item(product), **extra}), 422)
    assert _stored(qs, qs.org_a) == before


async def test_r8_a_bad_body_is_422_and_writes_nothing(qs, app_engine) -> None:
    member, deal = _member(qs.org_a), _make(qs, qs.org_a, "crm_deals")
    product = await _product(qs, qs.org_a)
    made = await _quote(qs, qs.org_a, deal, _item(product), {"kind": "note", "text": "Hi"})
    item, note = _save(made)["lines"]
    before = _stored(qs, qs.org_a)
    post, put = f"/crm/deals/{deal}/quotes", f"/crm/quotes/{made['id']}"
    for body, code in (
            (_new(total="1"), None), (_new(organization_id=qs.org_b), None),
            (_new(created_by="x@x.test"), None), (_new(currency="JPY"), "currency_invalid"),
            (_new(_item(product, 1.5)), None), (_new(_item(product, "0")), "qty_invalid"),
            (_new(_item(product, "1.2345")), "qty_invalid"),
            (_new({"kind": "item", "product_id": product}), "qty_invalid"),
            (_new({"kind": "item", "qty": "1"}), "product_invalid"),
            (_new(_item(str(uuid.uuid4()))), "product_not_found"),
            (_new(_item(product, "1", -1)), None), (_new(_item(product, "1", 10001)), None),
            (_new({**_item(product), "text": "Hi"}), "line_item_text"),
            (_new({"kind": "section", "text": " \u200b"}), "line_text"),
            (_new({"kind": "section", "text": "x" * 201}), "line_text"),
            (_new({"kind": "note"}), "line_text"),
            (_new({"kind": "note", "text": "Hi", "qty": "1"}), "line_words_only"),
            (_new(valid_until="2027-03-09"), "quote_days"),
            (_new(bill_to={"gstin": "27AAPFU0939F1ZX"}), "address_invalid"),
            (_new(ship_to={"state_code": "ZZ"}), "address_invalid"),
            (_new(ship_to={"address": "x" * 501}), "address_invalid"),
            (_new(bill_to={"bank": "1"}), None),
            (_new(*[{"kind": "note", "text": "x"}] * 101), "too_many_lines")):
        await _no(qs, member, "POST", post, body, 422, code)
    for body, code in (
            ({**_save(made), "currency": "USD"}, None),
            ({k: v for k, v in _save(made).items() if k != "bill_to"}, None),
            ({k: v for k, v in _save(made).items() if k != "lines"}, None),
            (_save(made, updated_at="2027-03-10T00:00:00"), None),
            (_save(made, item, item), "line_unknown"),
            (_save(made, {**note, "id": item["id"]}), "line_fixed"),
            (_save(made, {**item, "product_id": str(uuid.uuid4())}), "line_fixed")):
        await _no(qs, member, "PUT", put, body, 422, code)
    assert _stored(qs, qs.org_a) == before
    # Half of a surrogate pair in a key is 422 and no fault. The answer leaves it out.
    r = await _raw(qs, member, "POST", post, json.dumps({**_new(), "\ud800": 1}))
    assert (r.status_code, r.json()["detail"][0]["loc"]) == (422, [])
    assert _stored(qs, qs.org_a) == before
    # A control character and a lone surrogate leave the text, and are no fault.
    r = await _raw(qs, member, "POST", post, json.dumps(_new(
        {"kind": "note", "text": "a\x00b\ud800c"}, bill_to={"name": "A\ud800"})))
    assert r.status_code == 201, r.text
    assert (r.json()["lines"][0]["text"], r.json()["bill_to"]["name"]) == ("a bc", "A")


@pytest.mark.parametrize("day", [1741564800, 0, 1.5, True, "1741564800", "20270310",
                                 "2027-03-10T00:00:00", "2027-02-30", ""])
async def test_r8_a_day_is_an_iso_text(qs, app_engine, day) -> None:
    """Mutation: the plain ``date`` of Pydantic reads a number as seconds since 1970."""
    member, deal = _member(qs.org_a), _make(qs, qs.org_a, "crm_deals")
    made = await _quote(qs, qs.org_a, deal, valid_until="2027-04-09")
    before = _stored(qs, qs.org_a)
    for key in ("quote_date", "valid_until"):
        for method, path, body in (("POST", f"/crm/deals/{deal}/quotes", _new()),
                                   ("PUT", f"/crm/quotes/{made['id']}", _save(made))):
            said = await _no(qs, member, method, path, {**body, key: day}, 422)
            assert said[0]["loc"] == [key]
    assert _stored(qs, qs.org_a) == before


async def test_r8_a_save_makes_each_check_of_a_create(qs, app_engine) -> None:
    """Mutations: ``save_quote`` with no `_check_size`; with no `_check_days`; with the two
    addresses in each other's place."""
    member, deal = _member(qs.org_a), _make(qs, qs.org_a, "crm_deals")
    dear = await _product(qs, qs.org_a, "999999999999.99")
    made = await _quote(qs, qs.org_a, deal, _item(dear))
    path, before = f"/crm/quotes/{made['id']}", _stored(qs, qs.org_a)
    for body, code, field in (
            (_save(made, _item(dear), _item(dear)), "amount_too_large", "lines"),
            (_save(made, {**_save(made)["lines"][0], "qty": "2"}), "amount_too_large", "lines.0"),
            (_save(made, valid_until="2027-03-09"), "quote_days", "valid_until"),
            (_save(made, bill_to={"gstin": "x"}), "address_invalid", "bill_to.gstin"),
            (_save(made, ship_to={"state_code": "ZZ"}), "address_invalid",
             "ship_to.state_code")):
        assert (await _no(qs, member, "PUT", path, body, 422, code))["field"] == field
    assert _stored(qs, qs.org_a) == before
    saved = await _ok(qs, member, "PUT", path, _save(
        made, bill_to={"name": "Bill"}, ship_to={"name": "Ship"}, quote_date="2027-05-01",
        valid_until="2027-05-02"))
    assert (saved["bill_to"]["name"], saved["ship_to"]["name"], saved["quote_date"],
            saved["valid_until"]) == ("Bill", "Ship", "2027-05-01", "2027-05-02")


async def test_r8_the_newest_price_wins_over_more_than_one_page(
        qs, app_engine, monkeypatch) -> None:
    """Mutation: the batch read sorts the oldest start first. It then finds the INR 5.00
    of the first page, and stops before the INR 7.00."""
    deal = _make(qs, qs.org_a, "crm_deals")
    two = [await _product(qs, qs.org_a, None) for _ in range(2)]
    days = [(300, "5.00", "INR"), *((200 - n, f"{n}.01", "USD") for n in range(65)),
            (1, "7.00", "INR")]
    for back, amount, currency in days:
        _today(monkeypatch, DAY - timedelta(days=back))
        for product in two:
            await _price(qs, qs.org_a, product, amount, currency)
    _today(monkeypatch, DAY)
    made = await _quote(qs, qs.org_a, deal, *(_item(p) for p in two))
    assert [x["price"] for x in made["lines"]] == ["7.00", "7.00"]


async def test_r8_a_very_wide_body_gives_a_small_answer(qs, app_engine) -> None:
    """The model makes one error for each bad item, so a wide body is refused before it.
    Mutations: no check of the shape; no cap of the errors; the whole key in an answer."""
    member, deal = _member(qs.org_a), _make(qs, qs.org_a, "crm_deals")
    made = await _quote(qs, qs.org_a, deal)
    wide = {f"k{n}": 1 for n in range(40_000)}
    line = {"kind": "note", "text": "x"}
    for method, path, body in (
            ("POST", f"/crm/deals/{deal}/quotes", _new()),
            ("PUT", f"/crm/quotes/{made['id']}", _save(made, lines=[]))):
        r = await _call(qs, member, method, path, {**body, "lines": [1] * 200_000})
        assert (r.status_code, r.json()["detail"]["code"]) == (422, "too_many_lines")
        assert len(r.content) < 1_000
        for more, at in (({**wide, **body}, []), ({**body, "bill_to": wide}, ["bill_to"]),
                         ({**body, "lines": [line, wide]}, ["lines", 1])):
            r = await _call(qs, member, method, path, more)
            assert r.status_code == 422 and len(r.content) < 1_000
            assert [(e["type"], e["loc"]) for e in r.json()["detail"]] == [("too_many_keys", at)]
        # Below both bounds: at most 100 errors, and no key comes back whole.
        r = await _call(qs, member, method, path, {
            **body, "lines": [{f"{n}{'k' * 100}": 1 for n in range(25)}] * 100})
        assert (r.status_code, len(r.json()["detail"])) == (422, 100)
        assert len(r.content) < 40_000
        r = await _call(qs, member, method, path, {**body, "k" * 400_000: 1})
        assert r.status_code == 422 and len(r.content) < 1_000
    # The price routes read a body with the same function.
    r = await _call(qs, member, "POST", "/crm/prices", {f"k{n}": 1 for n in range(1_000)})
    assert (r.status_code, len(r.json()["detail"])) == (422, 100)
    r = await _call(qs, member, "POST", "/crm/prices", {"bogus": 1})
    assert {(e["type"], tuple(e["loc"])) for e in r.json()["detail"]} >= {
        ("extra_forbidden", ("bogus",)), ("missing", ("product_id",))}
    assert len(_stored(qs, qs.org_a)) == 1


# ── 5. No quote crosses an org or a deal ────────────────────────────────────


async def test_r8_another_org_reads_and_changes_nothing(qs, app_engine) -> None:
    """Mutation: a read of the quote with no deal and no org."""
    deal = _make(qs, qs.org_a, "crm_deals")
    product = await _product(qs, qs.org_a)
    made = await _quote(qs, qs.org_a, deal, _item(product), bill_to=BUYER)
    before = _stored(qs, qs.org_a)
    theirs = _make(qs, qs.org_b, "crm_deals")
    other = await _quote(qs, qs.org_b, theirs, {"kind": "note", "text": "B"})
    for user in (_member(qs.org_b), _admin(qs.org_b)):
        for method, path, body in _calls(deal, made["id"]):
            r = await _call(qs, user, method, path, body)
            assert r.status_code == 404, (method, path, r.text)
            assert "Asha" not in r.text
        # A product of org A, a line of org A and the key of org A.
        await _no(qs, user, "POST", f"/crm/deals/{theirs}/quotes", _new(_item(product)), 422,
                  "product_not_found")
        await _no(qs, user, "PUT", f"/crm/quotes/{other['id']}", _save(
            other, _save(made)["lines"][0]), 422, "line_unknown")
    key = _scalar(qs, "SELECT idem_key::text FROM crm_quotes WHERE id = CAST(:i AS uuid)",
                  i=made["id"])
    fresh = await _quote(qs, qs.org_b, theirs, idem_key=key)
    assert fresh["id"] != made["id"] and fresh["lines"] == []
    assert _stored(qs, qs.org_a) == before

    async def count(db: Any) -> tuple[int, int]:
        return tuple((await db.execute(text(
            "SELECT (SELECT count(*) FROM crm_quotes WHERE id = CAST(:i AS uuid)), "
            "(SELECT count(*) FROM crm_quote_lines WHERE quote_id = CAST(:i AS uuid))"),
            {"i": made["id"]})).first())

    assert await _in_org(qs, qs.org_b, count) == (0, 0), "RLS alone hides both tables"
    assert await _in_org(qs, qs.org_a, count) == (1, 1)


async def test_r8_another_deal_shows_and_lends_nothing(qs, app_engine) -> None:
    """Mutation: the stored lines come from the whole org and not from this quote."""
    member = _member(qs.org_a)
    one, two = (_make(qs, qs.org_a, "crm_deals", name=n) for n in ("One", "Two"))
    first = await _quote(qs, qs.org_a, one, _item(await _product(qs, qs.org_a, "77.00")),
                         bill_to=BUYER)
    second = await _quote(qs, qs.org_a, two, {"kind": "note", "text": "Two"})
    assert (first["version"], second["version"]) == (1, 1)
    for deal, quote in ((one, first), (two, second)):
        listed = (await _ok(qs, member, "GET", f"/crm/deals/{deal}/quotes"))["quotes"]
        assert [q["id"] for q in listed] == [quote["id"]]
    before = _stored(qs, qs.org_a)
    said = await _no(qs, member, "PUT", f"/crm/quotes/{second['id']}",
                     _save(second, _save(first)["lines"][0]), 422, "line_unknown")
    assert "77" not in str(said)
    assert _stored(qs, qs.org_a) == before


# ── 6. A deal that goes ─────────────────────────────────────────────────────


async def _gone(p: Any, org: str, deal: str, quote: str) -> None:
    for call in _calls(deal, quote):
        assert (await _call(p, _admin(org), *call)).status_code == 404, call


async def test_r8_a_deal_in_the_bin_hides_its_quotes_and_a_restore_brings_them_back(
        qs, app_engine) -> None:
    """Mutations: a read of the quote that skips the deal; a forget at each delete."""
    deal = _make(qs, qs.org_a, "crm_deals")
    made = await _quote(qs, qs.org_a, deal, _item(await _product(qs, qs.org_a)), bill_to=BUYER)
    before = _stored(qs, qs.org_a)
    entry = (await _ok(qs, _admin(qs.org_a), "DELETE", f"/crm/deals/{deal}"))["recycle_id"]
    await _gone(qs, qs.org_a, deal, made["id"])
    assert _stored(qs, qs.org_a) == before
    await _ok(qs, _admin(qs.org_a), "POST", f"/crm/recycle/{entry}/restore")
    assert await _ok(qs, _member(qs.org_a), "GET", f"/crm/quotes/{made['id']}") == made
    listed = (await _ok(qs, _member(qs.org_a), "GET", f"/crm/deals/{deal}/quotes"))["quotes"]
    assert [q["id"] for q in listed] == [made["id"]]


async def test_r8_a_downloaded_quote_stays_as_it_is_and_keeps_its_number(
        qs, app_engine) -> None:
    """CRX 10g-3. Mutations: no check in the save; no check in the delete; a version that
    counts only the drafts."""
    member, deal = _member(qs.org_a), _make(qs, qs.org_a, "crm_deals")
    draft = await _quote(qs, qs.org_a, deal, {"kind": "note", "text": "One"})
    made = await _quote(qs, qs.org_a, deal, {"kind": "note", "text": "Two"})
    assert (made["version"], made["issued_at"]) == (2, None)
    _issue(qs, made["id"])
    before, path = _stored(qs, qs.org_a), f"/crm/quotes/{made['id']}"
    for user in (member, _admin(qs.org_a)):
        await _no(qs, user, "PUT", path, _save(made), 409, "quote_issued")
        # A stale save hears the same: a new read does not open the quote again.
        await _no(qs, user, "PUT", path, {**_save(made), "updated_at": "2020-01-01T00:00:00Z"},
                  409, "quote_issued")
        await _no(qs, user, "DELETE", path, None, 409, "quote_issued")
    assert _stored(qs, qs.org_a) == before
    assert (await _ok(qs, member, "GET", path))["issued_at"] is not None
    listed = (await _ok(qs, member, "GET", f"/crm/deals/{deal}/quotes"))["quotes"]
    assert [q["issued_at"] is not None for q in listed] == [True, False]
    assert (await _quote(qs, qs.org_a, deal))["version"] == 3
    # The number of a draft can come back. The number of a printed one cannot.
    await _ok(qs, member, "DELETE", f"/crm/quotes/{draft['id']}", status=204)
    last = await _quote(qs, qs.org_a, deal)
    assert last["version"] == 4
    await _ok(qs, member, "DELETE", f"/crm/quotes/{last['id']}", status=204)
    assert (await _quote(qs, qs.org_a, deal))["version"] == 4


@pytest.mark.parametrize("how", ["erase", "clean_up", "no_bin", "zoho"])
async def test_r8_a_deal_that_goes_for_good_takes_its_quotes(
        qs, app_engine, monkeypatch, how) -> None:
    """Each path that removes a deal for good. The other deal and the other org keep
    theirs. Mutation: drop the call of ``quotes.forget`` on one path."""
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.crm import recycle

    o, admin = qs.org_a, _admin(qs.org_a)
    deal, stays = _make(qs, o, "crm_deals"), _make(qs, o, "crm_deals")
    note = {"kind": "note", "text": "x"}
    made = await _quote(qs, o, deal, note)
    # A downloaded quote goes with its deal too: no later quote can have that deal.
    _issue(qs, (await _quote(qs, o, deal, note))["id"])
    other = await _quote(qs, o, stays, note)
    await _quote(qs, qs.org_b, _make(qs, qs.org_b, "crm_deals"), note)
    theirs = _stored(qs, qs.org_b)
    if how == "no_bin":
        monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", "", raising=False)
        await _ok(qs, admin, "DELETE", f"/crm/deals/{deal}")
    elif how == "zoho":
        await _zoho_deletes(qs, o, deal, monkeypatch)
    else:
        entry = (await _ok(qs, admin, "DELETE", f"/crm/deals/{deal}"))["recycle_id"]
        # Also after the flag went off: the erase is a request of a person.
        monkeypatch.setattr(get_settings(), "crm_quotes_orgs", "", raising=False)
        if how == "erase":
            await _ok(qs, admin, "DELETE", f"/crm/recycle/{entry}", status=204)
        else:
            _run(qs, "UPDATE crm_deleted_records SET deleted_at = now() - interval '31 days'")
            async with tenant_engine_scope(_app_dsn(qs)):
                token = bind_tenant(o)
                try:
                    await recycle.clean_up(o)
                finally:
                    release_tenant(token)
        monkeypatch.setattr(get_settings(), "crm_quotes_orgs", "*", raising=False)
    assert [str(r[0]) for r in _run(
        qs, "SELECT id FROM crm_quotes WHERE organization_id = CAST(:o AS uuid)", o=o)] == [
        other["id"]]
    assert int(_scalar(qs, "SELECT count(*) FROM crm_quote_lines WHERE organization_id = "
                           "CAST(:o AS uuid)", o=o)) == 1
    assert _stored(qs, qs.org_b) == theirs
    await _gone(qs, o, deal, made["id"])


async def _zoho_deletes(p: Any, org: str, deal: str, monkeypatch: Any) -> None:
    """The old two-way sync hears from Zoho that the deal is gone, with no bin."""
    from gateway.routes.crm import sync_zoho

    monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", "", raising=False)
    _run(p, "UPDATE crm_deals SET zoho_id = 'z-1' WHERE id = CAST(:d AS uuid)", d=deal)
    report = sync_zoho.SyncCycleReport(started_at="2027-03-10T00:00:00+00:00")

    class _Zoho:
        async def list_deleted(self, module: str, since: Any = None) -> list[dict[str, str]]:
            return [{"id": "z-1"}] if module == "Deals" else []

    await _in_org(p, org, lambda db: sync_zoho.apply_zoho_deletes(db, _Zoho(), report, {}))
    assert (report.zoho_deletes.applied, report.errors) == ({"Deals": 1}, [])


async def test_r8_a_delete_waits_for_a_create_and_takes_its_quote(
        qs, app_engine, monkeypatch) -> None:
    """The create holds the deal, and the delete with no bin waits for it. The quote is
    there only after the wait. Mutation: ``quotes.forget`` above the DELETE."""
    from gateway.routes.crm import quotes

    monkeypatch.setattr(get_settings(), "crm_recycle_bin_orgs", "", raising=False)
    deal, real = _make(qs, qs.org_a, "crm_deals"), quotes._put_lines
    holds, go = asyncio.Event(), asyncio.Event()

    async def slow(*args: Any) -> None:
        await real(*args)
        holds.set()
        await go.wait()

    monkeypatch.setattr(quotes, "_put_lines", slow)

    async def late() -> Any:
        """Let the create go on when the delete waits for a lock."""
        try:
            await asyncio.wait_for(holds.wait(), 30)
            for _ in range(100):
                if _scalar(qs, "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = "
                               "'Lock' AND datname = current_database() "
                               "AND query LIKE 'DELETE FROM crm_deals%'"):
                    return True
                await asyncio.sleep(0.1)
            return False
        finally:
            go.set()

    waited, (made, gone) = await asyncio.gather(late(), _together(qs, _admin(qs.org_a), [
        ("POST", f"/crm/deals/{deal}/quotes", _new({"kind": "note", "text": "x"})),
        ("DELETE", f"/crm/deals/{deal}", None)], after=holds))
    assert waited, "the delete never waited for the create"
    assert (made.status_code, gone.status_code) == (201, 200), (made.text, gone.text)
    assert _stored(qs, qs.org_a) == []


async def _files(p: Any, user: Any) -> dict[str, list[dict[str, str]]]:
    r = await _call(p, user, "GET", "/crm/export/all.zip")
    assert r.status_code == 200, r.text
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        return {n: list(csv.DictReader(io.StringIO(z.read(n).decode("utf-8-sig"))))
                for n in z.namelist()}


async def test_r8_the_download_and_the_counts_hold_the_quotes(
        qs, app_engine, monkeypatch) -> None:
    """The start over deletes the quotes, so the copy before it holds them. Mutations: a
    ZIP with no quote; a quote of a deal in the bin; a count that asks the flag."""
    from gateway.routes.crm import quotes

    admin, member = _admin(qs.org_a), _member(qs.org_a)
    base = await _files(qs, admin)
    assert not [n for n in base if "quote" in n]
    assert "quotes" not in (await _ok(qs, admin, "GET", "/crm/settings/counts"))["counts"]
    deal, binned = (_make(qs, qs.org_a, "crm_deals") for _ in range(2))
    product = await _product(qs, qs.org_a, "1250.50")
    bare = await _product(qs, qs.org_a, None)
    first = await _quote(
        qs, qs.org_a, deal, _item(product, "3", 750), {"kind": "note", "text": "=1+1"},
        bill_to={**BUYER, "name": "=HYPERLINK(1)"})
    waits = await _quote(qs, qs.org_a, deal, _item(product), _item(bare))
    hidden = await _quote(qs, qs.org_a, binned, {"kind": "note", "text": "In the bin"})
    await _quote(qs, qs.org_b, _make(qs, qs.org_b, "crm_deals"), {"kind": "note", "text": "B-org"})
    await _ok(qs, admin, "DELETE", f"/crm/deals/{binned}")
    monkeypatch.setattr(quotes, "COPY_PAGE", 1)
    for flag in ("*", ""):
        # Off the flag too: the rows are there, and the start over takes them.
        monkeypatch.setattr(get_settings(), "crm_quotes_orgs", flag, raising=False)
        got = await _files(qs, admin)
        assert set(got) == {*base, "quotes.csv", "quote_lines.csv"}
        assert "In the bin" not in str(got) and "B-org" not in str(got)
        assert hidden["id"] not in str(got) and "idem_key" not in got["quotes.csv"][0]
        heads = {q["id"]: q for q in got["quotes.csv"]}
        assert set(heads) == {first["id"], waits["id"]}
        assert (heads[first["id"]]["subtotal"], heads[first["id"]]["state"]) == (
            "3470.14", "priced")
        assert (heads[waits["id"]]["subtotal"], heads[waits["id"]]["state"]) == (
            "", "needs_price")
        assert heads[first["id"]]["bill_to_name"] == "'=HYPERLINK(1)"
        assert heads[first["id"]]["bill_to_state_code"] == "MH"
        lines = [x for x in got["quote_lines.csv"] if x["quote_id"] == first["id"]]
        assert [(x["position"], x["qty"], x["price"], x["discount_bp"], x["amount"], x["text"],
                 x["gst_bp"]) for x in lines] == [
                     ("0", "3", "1250.50", "750", "3470.14", "", "1800"),
                     ("1", "", "", "", "", "'=1+1", "")]
        assert len(got["quote_lines.csv"]) == 4
        assert [*lines[0]][-3:] == ["optional", "price_list", "price_from_qty"], "a new column comes last"
        counted = await _ok(qs, admin, "GET", "/crm/settings/counts")
        assert counted["counts"]["quotes"] == 2
        assert counted["total"] == sum(counted["counts"].values())
        for path in ("/crm/export/all.zip", "/crm/settings/counts"):
            assert (await _call(qs, member, "GET", path)).status_code == 403


def test_the_list_reads_no_text_and_no_address() -> None:
    from gateway.routes.crm import quotes

    for word in ("l.text", "l.name", "bill_to", "ship_to"):
        assert word not in quotes._LIST_SQL and word in quotes._READ_SQL


async def test_r8_a_merge_or_a_delete_of_the_company_and_the_person_keeps_the_quote(
        qs, app_engine) -> None:
    """A deal has no merge. Its company and its person do, and the quote belongs to the
    deal. So it stays, with the buyer that the member wrote."""
    o, admin = qs.org_a, _admin(qs.org_a)
    kept, gone = (_make(qs, o, "crm_companies", name=n) for n in ("Acme", "Acme Ltd"))
    a, b = (_make(qs, o, "crm_contacts", first_name=n) for n in ("Ravi", "Ravi K"))
    deal = _make(qs, o, "crm_deals", company_id=gone)
    _make(qs, o, "crm_deal_contacts", deal_id=deal, contact_id=b)
    made = await _quote(qs, o, deal, _item(await _product(qs, o)), bill_to=BUYER)
    for slug, keep, other in (("organizations", kept, gone), ("contacts", a, b)):
        seen = (await _ok(qs, admin, "GET", f"/crm/duplicates/{slug}/compare?keep={keep}"
                                            f"&other={other}"))["seen"]
        await _ok(qs, admin, "POST", f"/crm/{slug}/{keep}/merge",
                  {"other": other, "picks": [], "seen": seen})
        assert await _ok(qs, admin, "GET", f"/crm/quotes/{made['id']}") == made
    assert str(_scalar(qs, "SELECT company_id FROM crm_deals WHERE id = CAST(:d AS uuid)",
                       d=deal)) == kept
    assert (await _call(qs, admin, "POST", f"/crm/deals/{deal}/merge",
                        {"other": deal, "picks": [], "seen": ["1", "2"]})).status_code == 422
    for slug, record in (("organizations", kept), ("contacts", a)):
        entry = (await _ok(qs, admin, "DELETE", f"/crm/{slug}/{record}"))["recycle_id"]
        await _ok(qs, admin, "DELETE", f"/crm/recycle/{entry}", status=204)
        assert await _ok(qs, admin, "GET", f"/crm/quotes/{made['id']}") == made


async def test_r8_a_forget_of_another_kind_removes_no_quote(qs, app_engine) -> None:
    """The Undo of an import removes leads, people and companies, and calls the same
    function. An id of one of those never matches a deal. Mutation: no slug check."""
    from gateway.routes.crm import quotes

    deal = _make(qs, qs.org_a, "crm_deals")
    await _quote(qs, qs.org_a, deal)

    def go(slug: str) -> Any:
        return _in_org(qs, qs.org_a, lambda db: quotes.forget(db, slug, [deal]))

    for slug in ("leads", "contacts", "organizations"):
        await go(slug)
        assert len(_stored(qs, qs.org_a)) == 1
    await go("deals")
    assert _stored(qs, qs.org_a) == []


# ── 7. Two at the same time ─────────────────────────────────────────────────


async def _raw(p: Any, user: Any, method: str, path: str, body: str) -> Any:
    """One request with the JSON text *body*, which ``httpx`` cannot make of an object."""
    return (await _together(p, user, [(method, path, body)]))[0]


async def _together(p: Any, user: Any, calls: list[tuple[str, str, Any]], *,
                    after: asyncio.Event | None = None) -> list[Any]:
    """The *calls* of one user at the same time, through the real router. With *after*,
    each call but the first one waits for it."""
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
            async with httpx.AsyncClient(transport=transport, base_url="http://crm.test") as c:
                async def one(n: int, method: str, path: str, body: Any) -> Any:
                    if n and after is not None:
                        await asyncio.wait_for(after.wait(), 30)
                    if isinstance(body, str):
                        return await c.request(method, path, content=body)
                    return await c.request(method, path, json=body)

                return list(await asyncio.gather(*(one(n, *x) for n, x in enumerate(calls))))
    finally:
        release_tenant(scope)


async def test_r8_two_saves_at_once_give_one_409(qs, app_engine, monkeypatch) -> None:
    """Mutations: no row lock; the time is compared before the lock. The read of the
    price is slow here, so without the lock both saves pass the check."""
    from gateway.routes.crm import quotes

    deal, product = _make(qs, qs.org_a, "crm_deals"), await _product(qs, qs.org_a)
    made = await _quote(qs, qs.org_a, deal, _item(product))
    real = quotes._fill

    async def slow(*args: Any) -> Any:
        await asyncio.sleep(0.2)
        return await real(*args)

    monkeypatch.setattr(quotes, "_fill", slow)
    line, path = _save(made)["lines"][0], f"/crm/quotes/{made['id']}"
    got = await _together(qs, _member(qs.org_a), [
        ("PUT", path, _save(made, {**line, "qty": str(n)})) for n in (2, 3, 4)])
    assert sorted(r.status_code for r in got) == [200, 409, 409]
    assert {r.json()["detail"]["code"] for r in got if r.status_code == 409} == {"quote_changed"}
    won = next(r.json() for r in got if r.status_code == 200)
    assert await _ok(qs, _member(qs.org_a), "GET", path) == won
    # The read before the save is stale from now on.
    await _no(qs, _member(qs.org_a), "PUT", path, _save(made), 409, "quote_changed")


async def test_r8_one_key_twice_makes_one_quote(qs, app_engine) -> None:
    """Mutations: no lock of the deal; no read of the key; a key that crosses a deal."""
    member, deal = _member(qs.org_a), _make(qs, qs.org_a, "crm_deals")
    path, body = f"/crm/deals/{deal}/quotes", _new({"kind": "note", "text": "x"})
    got = await _together(qs, member, [("POST", path, body)] * 4)
    assert sorted(r.status_code for r in got) == [200, 200, 200, 201]
    assert len({r.json()["id"] for r in got}) == 1
    saved = await _ok(qs, member, "PUT", f"/crm/quotes/{got[0].json()['id']}", _save(
        got[0].json(), {"kind": "note", "text": "later"}))
    assert await _ok(qs, member, "POST", path, body) == saved, "the quote as it is now"
    before = _stored(qs, qs.org_a)
    two = _make(qs, qs.org_a, "crm_deals")
    said = await _no(qs, member, "POST", f"/crm/deals/{two}/quotes", body, 409, "idem_key_used")
    assert saved["id"] not in str(said)
    assert _stored(qs, qs.org_a) == before
    # Two deals with one key at the same moment: one quote.
    fresh = _new()
    got = await _together(qs, member, [
        ("POST", f"/crm/deals/{d}/quotes", fresh) for d in (deal, two)])
    assert sorted(r.status_code for r in got) == [201, 409]


async def test_r8_two_creates_at_once_get_their_own_version(qs, app_engine) -> None:
    member, deal = _member(qs.org_a), _make(qs, qs.org_a, "crm_deals")
    got = await _together(qs, member, [
        ("POST", f"/crm/deals/{deal}/quotes", _new()) for _ in range(5)])
    assert sorted(r.json()["version"] for r in got) == [1, 2, 3, 4, 5]


@pytest.mark.parametrize("write", ["create", "save"])
async def test_r8_a_write_waits_for_the_delete_of_its_deal(qs, app_engine, write) -> None:
    """Mutation: a read of the deal with no lock leaves a quote of a deal that is gone."""
    member, deal = _member(qs.org_a), _make(qs, qs.org_a, "crm_deals")
    made = await _quote(qs, qs.org_a, deal)
    call = (("POST", f"/crm/deals/{deal}/quotes", _new()) if write == "create"
            else ("PUT", f"/crm/quotes/{made['id']}", _save(made)))
    before = _stored(qs, qs.org_a)
    with qs.admin_engine.connect() as held:
        held.execute(text("DELETE FROM crm_deals WHERE id = CAST(:d AS uuid)"), {"d": deal})
        task = asyncio.ensure_future(_call(qs, member, *call))
        await asyncio.sleep(1.5)
        assert not task.done()
        held.commit()
        assert (await task).status_code == 404
    assert _stored(qs, qs.org_a) == before


# ── 8. The rules ────────────────────────────────────────────────────────────


async def test_r8_a_discount_above_ten_percent_needs_an_admin(qs, app_engine) -> None:
    """Mutation: the check reads only the new lines."""
    member, admin = _member(qs.org_a), _admin(qs.org_a)
    deal, product = _make(qs, qs.org_a, "crm_deals"), await _product(qs, qs.org_a)
    path = f"/crm/deals/{deal}/quotes"
    assert (await _quote(qs, qs.org_a, deal, _item(product, "1", 1000)))["subtotal"] == "90.00"
    said = await _no(qs, member, "POST", path, _new(_item(product), _item(product, "1", 1001)),
                     422, "discount_needs_approval")
    assert said["field"] == "lines.1.discount_bp"
    made = await _ok(qs, admin, "POST", path, _new(_item(product, "1", 1001)), 201)
    assert made["subtotal"] == "89.99"
    # Another member cannot save it, not even with no change of the line.
    await _no(qs, member, "PUT", f"/crm/quotes/{made['id']}", _save(made), 422,
              "discount_needs_approval")
    line = {**_save(made)["lines"][0], "discount_bp": 500}
    saved = await _ok(qs, member, "PUT", f"/crm/quotes/{made['id']}", _save(made, line))
    assert saved["subtotal"] == "95.00"


async def test_r8_a_mirror_org_reads_and_writes_no_quote(qs, app_engine) -> None:
    deal = _make(qs, qs.org_a, "crm_deals")
    made = await _quote(qs, qs.org_a, deal, {"kind": "note", "text": "x"})
    before = _stored(qs, qs.org_a)
    _run(qs, "UPDATE crm_settings SET mode = 'mirror' WHERE organization_id = "
             "CAST(:o AS uuid)", o=qs.org_a)
    for user in (_member(qs.org_a), _admin(qs.org_a)):
        await _no(qs, user, "POST", f"/crm/deals/{deal}/quotes", _new(), 409, "mirror_mode_quote")
        await _no(qs, user, "PUT", f"/crm/quotes/{made['id']}", _save(made), 409,
                  "mirror_mode_quote")
        await _no(qs, user, "DELETE", f"/crm/quotes/{made['id']}", None, 409, "mirror_mode_quote")
        await _no(qs, user, "POST", f"/crm/quotes/{made['id']}/pdf",
                  {"updated_at": made["updated_at"]}, 409,
                  "mirror_mode_quote")
        assert await _ok(qs, user, "GET", f"/crm/quotes/{made['id']}") == made
    assert "quotes" not in await _ok(qs, _member(qs.org_a), "GET", "/crm/mode")
    assert _stored(qs, qs.org_a) == before


async def test_r8_a_quote_has_its_bounds(qs, app_engine, monkeypatch) -> None:
    from gateway.routes.crm import quotes

    member, deal = _member(qs.org_a), _make(qs, qs.org_a, "crm_deals")
    dear = await _product(qs, qs.org_a, "999999999999.99")
    path = f"/crm/deals/{deal}/quotes"
    assert (await _quote(qs, qs.org_a, deal, _item(dear)))["subtotal"] == "999999999999.99"
    note = {"kind": "note", "text": "x"}
    for body, field in ((_new(note, _item(dear, "1.001")), "lines.1"),
                        (_new(_item(dear), _item(dear)), "lines")):
        assert (await _no(qs, member, "POST", path, body, 422, "amount_too_large"))[
            "field"] == field
    long = {"kind": "note", "text": "अ" * 1000}
    full = await _quote(qs, qs.org_a, deal, *[long] * 100)
    assert len(full["lines"]) == 100 and full["lines"][99]["text"] == "अ" * 1000
    assert (await _call(qs, member, "POST", path, _new(note, x="y" * 600_000))).status_code == 413
    monkeypatch.setattr(quotes, "MAX_QUOTES", 2)
    await _no(qs, member, "POST", path, _new(), 409, "too_many_quotes")
    # A downloaded quote does not use up the bound of the drafts, and it counts for the other.
    _issue(qs, full["id"])
    await _quote(qs, qs.org_a, deal)
    said = await _no(qs, member, "POST", path, _new(), 409, "too_many_quotes")
    assert "at most 2 quotes that nobody downloaded" in said["message"]
    monkeypatch.setattr(quotes, "MAX_QUOTES", 50)
    monkeypatch.setattr(quotes, "MAX_ALL_QUOTES", 3)
    said = await _no(qs, member, "POST", path, _new(), 409, "too_many_quotes")
    assert said["message"] == "A deal has at most 3 quotes. Delete a draft to make a new one."
    # With no draft left, a delete is no way out, so the words name the limit only.
    for x in (await _ok(qs, member, "GET", path))["quotes"]:
        if not x["issued_at"]:
            _issue(qs, x["id"])
    said = await _no(qs, member, "POST", path, _new(), 409, "too_many_quotes")
    assert said["message"] == "This deal has reached the limit of 3 quotes."
    for bad in ("no-id", str(uuid.uuid4())):
        await _no(qs, member, "GET", f"/crm/quotes/{bad}", None, 404, "quote_not_found")
        assert (await _call(qs, member, "GET", f"/crm/deals/{bad}/quotes")).status_code == 404


async def test_r8_a_member_off_the_crm_gets_403(qs, app_engine) -> None:
    from tests.unit.test_crm_product_r8 import _principal

    deal = _make(qs, qs.org_a, "crm_deals")
    made = await _quote(qs, qs.org_a, deal)
    for call in _calls(deal, made["id"]):
        r = await _call(qs, _principal("out@x.test", qs.org_a, "feature:chat"), *call)
        assert r.status_code == 403, call


# ── The day that a new quote ends (CRX 10g-2) ───────────────────────────────


def _details(p: Any, org: str, value: Any) -> None:
    """Store *value* as the company details of *org*, as the superuser."""
    _run(p, "DELETE FROM org_settings WHERE organization_id = CAST(:o AS uuid) "
            "AND key = 'document_details'", o=org)
    if value is not None:
        _run(p, "INSERT INTO org_settings (organization_id, key, value) "
                "VALUES (CAST(:o AS uuid), 'document_details', CAST(:v AS jsonb))",
             o=org, v=json.dumps(value))


@pytest.fixture
def usual(qs, monkeypatch):
    """Company details of org A with a validity of 30 days and a bank account."""
    from gateway import document_details as details

    monkeypatch.setattr(get_settings(), "org_document_details_orgs", "*", raising=False)
    doc = details.empty_doc()
    doc["company"]["legal_name"] = "Kite SECRET Limited"
    doc["defaults"]["validity_days"] = 30
    _details(qs, qs.org_a, doc)
    yield SimpleNamespace(p=qs, org=qs.org_a, doc=doc, deal=_make(qs, qs.org_a, "crm_deals"))
    _details(qs, qs.org_a, None)


async def test_r8_a_new_quote_ends_after_the_usual_days(usual, app_engine) -> None:
    """A member who is not an admin gets the day, and no other word of the details."""
    made = await _quote(usual.p, usual.org, usual.deal, quote_date="2027-03-01")
    assert made["valid_until"] == "2027-03-31"
    assert "SECRET" not in json.dumps(made) and "validity" not in json.dumps(made)
    assert (await _quote(usual.p, usual.org, usual.deal))["valid_until"] == "2027-04-09"
    # What the member sends wins, and an empty date stays empty.
    typed = await _quote(usual.p, usual.org, usual.deal, valid_until="2027-05-01")
    assert typed["valid_until"] == "2027-05-01"
    assert (await _quote(usual.p, usual.org, usual.deal, valid_until=None))["valid_until"] is None
    # A save never fills it again.
    saved = await _ok(usual.p, _member(usual.org), "PUT", f"/crm/quotes/{made['id']}",
                      _save(made, valid_until=None))
    assert saved["valid_until"] is None
    # The details are of one org.
    other = await _quote(usual.p, usual.p.org_b, _make(usual.p, usual.p.org_b, "crm_deals"))
    assert other["valid_until"] is None


async def test_r8_the_details_never_block_a_quote(usual, app_engine, monkeypatch) -> None:
    from gateway import document_details as details

    def with_days(days: Any) -> dict[str, Any]:
        return {**usual.doc, "defaults": {**usual.doc["defaults"], "validity_days": days}}

    for stored in (None, with_days(None), with_days(0), with_days(10**9), with_days("30"),
                   with_days(True), {"company": "SECRET"}, ["SECRET"], "SECRET"):
        _details(usual.p, usual.org, stored)
        made = await _quote(usual.p, usual.org, usual.deal, {"kind": "note", "text": "Kept"})
        assert made["valid_until"] is None and len(made["lines"]) == 1
    _details(usual.p, usual.org, usual.doc)
    last = await _quote(usual.p, usual.org, usual.deal, quote_date="9999-12-20")
    assert last["valid_until"] is None
    # A broken read keeps the transaction of the quote usable.
    with monkeypatch.context() as broken:
        broken.setattr(details, "_READ_SQL", "SELECT nothing FROM no_such_table WHERE :key = ''")
        made = await _quote(usual.p, usual.org, usual.deal, {"kind": "note", "text": "Kept"})
        assert made["valid_until"] is None and len(made["lines"]) == 1
    monkeypatch.setattr(get_settings(), "org_document_details_orgs", "", raising=False)
    assert (await _quote(usual.p, usual.org, usual.deal))["valid_until"] is None


async def test_r8_the_copy_holds_the_quotes_of_a_short_last_page(
        qs, app_engine, monkeypatch) -> None:
    """Three quotes and a page of two. A page of one never has a short last page."""
    from gateway.routes.crm import quotes

    deal = _make(qs, qs.org_a, "crm_deals")
    made = [await _quote(qs, qs.org_a, deal, {"kind": "note", "text": f"Note {n}"})
            for n in range(3)]
    monkeypatch.setattr(quotes, "COPY_PAGE", 2)
    got = await _files(qs, _admin(qs.org_a))
    assert sorted(q["id"] for q in got["quotes.csv"]) == sorted(q["id"] for q in made)
    assert sorted(x["text"] for x in got["quote_lines.csv"]) == ["Note 0", "Note 1", "Note 2"]


async def test_r8_the_copy_reads_one_snapshot(qs, app_engine, monkeypatch) -> None:
    """A save between the two files of the quotes. The ZIP holds the quote as it was in
    both. Mutation: the ZIP at READ COMMITTED."""
    from gateway.routes.crm import quotes

    deal = _make(qs, qs.org_a, "crm_deals")
    made = await _quote(qs, qs.org_a, deal, {"kind": "note", "text": "Before"})
    real = quotes.copy_pages

    async def then_a_save(db: Any, org: str, *, lines: bool) -> Any:
        if lines:
            _run(qs, "UPDATE crm_quote_lines SET text = 'After' WHERE quote_id = "
                     "CAST(:q AS uuid)", q=made["id"])
        async for page in real(db, org, lines=lines):
            yield page

    monkeypatch.setattr(quotes, "copy_pages", then_a_save)
    got = await _files(qs, _admin(qs.org_a))
    assert [x["text"] for x in got["quote_lines.csv"]] == ["Before"]
    assert got["quotes.csv"][0]["issued_at"] == ""
