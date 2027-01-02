"""R8 — an optional line of a quote is in no sum (CRX 10j-1, task 7561).

Spec: ``project-docs/specs/crm_complete.md`` §16 10j. Code: ``_sums`` of
``routes/crm/quotes.py``. The page alone is ``test_crm_quote_document.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the phase-4
rehearsal, through the real ``/crm`` router:

1. The migration runs again, an old INSERT takes false, and a section is never optional.
2. The quote, the list, the draft, the copy and the PDF leave the line out of each sum and
   out of the place of supply. The line still has its own amount.
3. A save with no mark keeps it on a line that keeps its id, so an older screen changes no total.
4. The next version and a copy keep it.
5. The 10% rule, the price for a download and the size of a sum hold for it.

⚠️ Without ``TENANT_LADDER_DATABASE_URL`` every test here SKIPS, and the run reads green.
A skip is not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import subprocess
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import pymupdf
from sqlalchemy.exc import IntegrityError

from tests.unit.test_crm_product_r8 import _admin, _member
from tests.unit.test_crm_quote_next_r8 import _look, _make_it
from tests.unit.test_crm_quote_pdf_r8 import _pdf, _seen, _text, pq  # noqa: F401
from tests.unit.test_crm_quote_tax_r8 import IN_STATE, _taxes, tx  # noqa: F401
from tests.unit.test_crm_quotes_r8 import (  # noqa: F401
    BUYER,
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
    qs,
)
from tests.unit.test_crm_recycle_r8 import _make, _run, ns  # noqa: F401
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE


def _extra(product: str, qty: Any = "1", bp: int = 0) -> dict[str, Any]:
    return {**_item(product, qty, bp), "optional": True}


async def _service(p: Any, org: str, price: str = "40.00") -> str:
    """An installation. Its code is a service, so beside goods it settles no place."""
    made = await _ok(p, _member(org), "POST", "/crm/products", {
        "sku": f"INST{price}", "name": "Installation", "hsn_sac": "998713", "unit": "NOS",
        "gst_rate": "5"}, 201)
    await _price(p, org, made["id"], price)
    return str(made["id"])


async def _one(p: Any, org: str, **more: Any) -> dict[str, Any]:
    """A printer at 100.00 and an optional installation at 2 x 40.00."""
    return await _quote(p, org, _make(p, org, "crm_deals"), _extra(await _service(p, org), "2"),
                        _item(await _product(p, org)), bill_to=BUYER, **more)


async def test_r8_the_column_runs_again_and_takes_an_old_insert(tx, app_engine) -> None:
    dsn = tx.admin_engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
    path = _migration("ADD COLUMN IF NOT EXISTS optional BOOLEAN")
    made = await _one(tx, tx.org_a)
    for _ in range(2):
        done = subprocess.run(["psql", dsn, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(path)],
                              capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
    _run(tx, "INSERT INTO crm_quote_lines (organization_id, quote_id, position, kind, product_id, "
             "name, qty) VALUES (CAST(:o AS uuid), CAST(:q AS uuid), 2, 'item', "
             "gen_random_uuid(), 'Old', 1)", o=tx.org_a, q=made["id"])
    got = await _ok(tx, _member(tx.org_a), "GET", f"/crm/quotes/{made['id']}")
    assert [x["optional"] for x in got["lines"]] == [True, False, False]
    with pytest.raises(IntegrityError):
        _run(tx, "INSERT INTO crm_quote_lines (organization_id, quote_id, position, kind, text, "
                 "optional) VALUES (CAST(:o AS uuid), CAST(:q AS uuid), 3, 'note', 'A', true)",
             o=tx.org_a, q=made["id"])


async def test_r8_each_answer_leaves_the_line_out(tx, app_engine) -> None:
    """Mutations: the list, which reads fewer columns, does not know the mark; the tax takes
    the line; the place of supply reads its code."""
    o = tx.org_a
    member, deal = _member(o), _make(tx, o, "crm_deals")
    service, printer = await _service(tx, o), await _product(tx, o)
    path = f"/crm/deals/{deal}/quotes"
    body = _new(_extra(service, "2", 500), _item(printer), {"kind": "note", "text": "N"},
                bill_to=BUYER)
    draft = (await _ok(tx, member, "POST", path, {**body, "dry_run": True}))["draft"]
    made = await _ok(tx, member, "POST", path, {**body, "seen": draft["seen"]}, 201)
    listed = (await _ok(tx, member, "GET", path))["quotes"][0]
    row = next(q for q in (await _files(tx, _admin(o)))["quotes.csv"] if q["id"] == made["id"])
    for one in (draft, made, listed):
        assert (one["state"], one["subtotal"]) == ("priced", "100.00")
        assert _taxes(one) == IN_STATE, "goods from Maharashtra to Maharashtra"
    assert (row["subtotal"], row["tax"], row["total"]) == ("100.00", "18.00", "118.00")
    for one in (made, listed):
        assert (one["item_count"], one["optional_count"]) == (2, 1)
    # 2 x 40.00 = 80.00. 5% of it is 4.00.
    assert [(x["optional"], x["amount"]) for x in made["lines"][:2]] == [
        (True, "76.00"), (False, "100.00")]
    assert "optional" not in made["lines"][2]
    lines = [x for x in (await _files(tx, _admin(o)))["quote_lines.csv"]
             if x["quote_id"] == made["id"]]
    assert [x["optional"].lower() for x in lines] == ["true", "false", ""]
    assert [*lines[0]][-3:] == [
        "optional", "price_list", "price_from_qty"], "a new column comes last"

    pdf = (await _pdf(tx, member, made)).content
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        places = [doc[0].search_for(x)[0].y0 for x in (
            "3D printer", "118.00", "Optional items", "Installation")]
    assert places == sorted(places), "the line comes after the total"
    assert "76.00" in _text(pdf) and "Maharashtra" in _text(pdf)


async def test_r8_a_member_takes_the_line_in_and_out(tx, app_engine) -> None:
    """A save with no mark keeps it. Mutation: no mark is false."""
    member, made = _member(tx.org_a), await _one(tx, tx.org_a)
    path = f"/crm/quotes/{made['id']}"
    same = await _ok(tx, member, "PUT", path, _save(made))
    assert same["lines"][0]["optional"] is True and same["subtotal"] == "100.00"
    body = _save(same)
    body["lines"][0]["optional"] = False
    taken = await _ok(tx, member, "PUT", path, body)
    assert (taken["optional_count"], taken["subtotal"]) == (0, "180.00")
    # A service beside goods settles no place, so the sum of the tax waits for a person.
    assert _taxes(taken) == "no_place"
    assert taken["lines"][0]["price_day"] == made["lines"][0]["price_day"]
    # The price of today keeps the mark of the save.
    body = _save(taken)
    body["lines"][0].update(optional=True, use_today_price=True)
    assert _taxes(await _ok(tx, member, "PUT", path, body)) == IN_STATE


async def test_r8_a_new_version_and_a_copy_keep_the_mark(tx, app_engine) -> None:
    member, made = _member(tx.org_a), await _one(tx, tx.org_a)
    path = f"/crm/quotes/{made['id']}"
    draft = await _look(tx, member, f"{path}/next")
    assert (draft["old"]["subtotal"], draft["new"]["subtotal"]) == ("100.00", "100.00")
    after = await _make_it(tx, member, f"{path}/next")
    other = _make(tx, tx.org_a, "crm_deals")
    copied = await _make_it(tx, member, f"{path}/copy", deal_id=other)
    for one in (after, copied):
        assert [x["optional"] for x in one["lines"]] == [True, False]
        assert one["subtotal"] == "100.00"


async def test_r8_the_rules_of_a_line_hold_for_an_optional_one(tx, app_engine) -> None:
    """Mutations: a member gives any discount with the mark; the page prints no price; the
    sum is too large on the day that somebody takes the line in."""
    o = tx.org_a
    member, deal = _member(o), _make(tx, o, "crm_deals")
    printer, bare = await _product(tx, o), await _product(tx, o, None)
    path = f"/crm/deals/{deal}/quotes"
    await _no(tx, member, "POST", path, _new(_extra(printer, "1", 1001)), 422,
              "discount_needs_approval")
    await _no(tx, member, "POST", path, _new({"kind": "note", "text": "N", "optional": True}),
              422, "line_words_only")
    await _no(tx, member, "POST", path, _new({**_item(printer), "optional": "yes"}), 422)
    great = await _product(tx, o, "99999999999.00")
    await _no(tx, member, "POST", path, _new(_item(printer), _extra(great, "99999")), 422,
              "amount_too_large")

    waits = await _quote(tx, o, deal, _item(printer), _extra(bare))
    assert (waits["state"], waits["subtotal"]) == ("priced", "100.00")
    await _no(tx, member, "POST", f"/crm/quotes/{waits['id']}/pdf", _seen(waits), 409,
              "quote_needs_price")
    alone = await _quote(tx, o, deal, _extra(printer))
    assert (alone["state"], alone["subtotal"]) == ("empty", None)
    said = await _no(tx, member, "POST", f"/crm/quotes/{alone['id']}/pdf", _seen(alone), 409,
                     "quote_empty")
    assert "optional" in said["message"]
