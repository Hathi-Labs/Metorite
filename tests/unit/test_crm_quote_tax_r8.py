"""R8 — a quote keeps the state that sells and the place of supply (CRX 10g-6c, task 7509).

Spec: ``project-docs/specs/crm_complete.md`` §16 10g. Code: ``_tax_kept``, ``_seller_now`` and
``_tax_out`` of ``routes/crm/quotes.py``. The rule alone is ``test_crm_quote_tax.py``.

What this proves against a REAL Postgres, as the NON-privileged role of the phase-4
rehearsal, through the real ``/crm`` router, with two organizations:

1. Off ``CRM_QUOTE_TAX_ORGS`` each column is NULL, and no answer holds ``tax``.
2. A create, a save, a next version and a copy each work the two states out again.
3. A change of the settings does not change the tax of a quote, and its download is 409.
4. A save of old code, a failed read and a broken setting give no sum, and never a wrong one.
5. The list, the quote, the draft, the copy and the PDF have one total.

⚠️ Without ``TENANT_LADDER_DATABASE_URL`` every test here SKIPS, and the run reads green.
A skip is not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import subprocess
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings

from tests.unit.test_crm_product_r8 import _admin, _member
from tests.unit.test_crm_quote_next_r8 import _body, _change, _day, _look, _make_it
from tests.unit.test_crm_quote_pdf_r8 import _company, _pdf, _seen, _text, pq  # noqa: F401
from tests.unit.test_crm_quotes_r8 import (  # noqa: F401
    BLANK,
    BUYER,
    _details,
    _files,
    _item,
    _new,
    _no,
    _ok,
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

_ROOT = Path(__file__).resolve().parents[2]
MH, KA = "27AAPFU0939F1ZV", "29AAGCB7383J1Z4"
#: A buyer in Karnataka, for a quote between two states.
SOUTH = {**BLANK, "name": "Bina Works", "address": "4 Hill Road", "state_code": "KA",
         "pin": "560001"}


def _sells(p: Any, org: str, word: str, gstin: str, mode: str = "gst") -> None:
    doc = _company(word, gstin)
    doc["tax"].update(mode=mode, seller_gstin=gstin if mode == "gst" else "")
    _details(p, org, doc)


@pytest.fixture
def tx(pq, monkeypatch):
    """Org A sells from Maharashtra and org B from Karnataka, with the flag on for both."""
    _today(monkeypatch, _day())
    monkeypatch.setattr(get_settings(), "crm_quote_tax_orgs", "*", raising=False)
    _sells(pq, pq.org_a, "Kite", MH)
    _sells(pq, pq.org_b, "Heron", KA)
    return pq


def _kept(p: Any, quote: str) -> tuple[Any, ...]:
    return tuple(_run(p, "SELECT tax_seller_state, tax_place_state, tax_off, "
                         "tax_at = updated_at FROM crm_quotes WHERE id = CAST(:q AS uuid)",
                      q=quote)[0])


def _taxes(quote: Any) -> Any:
    """Each tax of an answer, or the reason of no sum."""
    tax = quote["tax"]
    if tax["reason"] is not None:
        assert (tax["rows"], tax["amount"], tax["total"]) == ([], None, None)
        return tax["reason"]
    return [(x["name"], x["rate"], x["value"], x["amount"]) for x in tax["rows"]], tax["total"]


IN_STATE = ([("CGST", "9", "100.00", "9.00"), ("SGST", "9", "100.00", "9.00")], "118.00")
BETWEEN = ([("IGST", "18", "100.00", "18.00")], "118.00")


async def _one(p: Any, org: str, buyer: Any = BUYER, **more: Any) -> dict[str, Any]:
    return await _quote(p, org, _make(p, org, "crm_deals"), _item(await _product(p, org)),
                        bill_to=buyer, **more)


# ── 1. The columns and the flag ─────────────────────────────────────────────


async def test_r8_the_columns_run_again_and_take_an_old_insert(tx, app_engine) -> None:
    """Old code meets the new columns: its INSERT names none, and its quote has no tax (R6)."""
    files = [f for f in (_ROOT / "infra" / "postgres").glob("*.sql")
             if "ADD COLUMN IF NOT EXISTS tax_seller_state" in f.read_text(encoding="utf-8")]
    assert len(files) == 1
    made = await _one(tx, tx.org_a)
    dsn = tx.admin_engine.url.set(drivername="postgresql").render_as_string(hide_password=False)
    for _ in range(2):
        done = subprocess.run(["psql", dsn, "-v", "ON_ERROR_STOP=1", "-q", "-f", str(files[0])],
                              capture_output=True, text=True, check=False)
        assert done.returncode == 0, done.stderr
    assert _kept(tx, made["id"]) == ("MH", "MH", False, True)
    old = str(uuid.uuid4())
    _run(tx, "INSERT INTO crm_quotes (organization_id, id, deal_id, idem_key, version, currency, "
             "quote_date, bill_to, ship_to, created_by, updated_by) SELECT organization_id, "
             "CAST(:n AS uuid), deal_id, gen_random_uuid(), 2, currency, quote_date, bill_to, "
             "ship_to, created_by, updated_by FROM crm_quotes WHERE id = CAST(:q AS uuid)",
         n=old, q=made["id"])
    assert _kept(tx, old) == (None, None, False, None)
    assert "tax" not in await _ok(tx, _member(tx.org_a), "GET", f"/crm/quotes/{old}")


async def test_r8_off_the_flag_nothing_is_kept_and_no_answer_has_a_tax(
        tx, app_engine, monkeypatch) -> None:
    """The flag names org B alone, so org A has the answers of before."""
    monkeypatch.setattr(get_settings(), "crm_quote_tax_orgs", tx.org_b, raising=False)
    member = _member(tx.org_a)
    deal, product = _make(tx, tx.org_a, "crm_deals"), await _product(tx, tx.org_a)
    look = await _ok(tx, member, "POST", f"/crm/deals/{deal}/quotes",
                     _new(_item(product), bill_to=BUYER, dry_run=True))
    made = await _quote(tx, tx.org_a, deal, _item(product), bill_to=BUYER)
    saved = await _ok(tx, member, "PUT", f"/crm/quotes/{made['id']}", _save(made))
    listed = await _ok(tx, member, "GET", f"/crm/deals/{deal}/quotes")
    after = await _make_it(tx, member, f"/crm/quotes/{made['id']}/next")
    for answer in (look["draft"], made, saved, listed["quotes"][0], after):
        assert "tax" not in answer
    for quote in (made, after):
        assert _kept(tx, quote["id"]) == (None, None, False, None)
    assert _kept(tx, (await _one(tx, tx.org_b))["id"]) == ("KA", "MH", False, True)
    # The page is as before: the place of today, and no sum.
    assert "Tax as applicable" in _text((await _pdf(tx, member, after)).content)


async def test_r8_a_flip_back_keeps_a_tax_until_the_next_save(tx, app_engine, monkeypatch) -> None:
    made = await _one(tx, tx.org_a)
    monkeypatch.setattr(get_settings(), "crm_quote_tax_orgs", "", raising=False)
    member, path = _member(tx.org_a), f"/crm/quotes/{made['id']}"
    assert _taxes(await _ok(tx, member, "GET", path)) == IN_STATE
    # The flag is the way to stop a wrong rule, so no first page prints the sum.
    await _no(tx, member, "POST", f"{path}/pdf", _seen(made), 409, "quote_tax_changed")
    assert (await _ok(tx, member, "GET", path))["issued_at"] is None
    saved = await _ok(tx, member, "PUT", path, _save(made))
    assert "tax" not in saved and _kept(tx, made["id"]) == (None, None, False, None)
    assert "Tax as applicable" in _text((await _pdf(tx, member, saved)).content)


async def test_r8_a_downloaded_quote_keeps_its_page_after_a_flip_back(
        tx, app_engine, monkeypatch) -> None:
    member, made = _member(tx.org_a), await _one(tx, tx.org_a)
    first = _text((await _pdf(tx, member, made)).content)
    monkeypatch.setattr(get_settings(), "crm_quote_tax_orgs", "", raising=False)
    assert "118.00" in first and _text((await _pdf(tx, member, made)).content) == first


# ── 2. Each write works it out ──────────────────────────────────────────────


async def test_r8_two_orgs_have_their_own_seller(tx, app_engine) -> None:
    """The same buyer and the same product: one state for A, and two states for B."""
    a, b = await _one(tx, tx.org_a), await _one(tx, tx.org_b)
    assert (_taxes(a), _taxes(b)) == (IN_STATE, BETWEEN)
    assert MH not in str(a["tax"]) and "Kite" not in str(a)
    await _no(tx, _member(tx.org_b), "GET", f"/crm/quotes/{a['id']}", None, 404)


async def test_r8_a_save_works_the_two_states_out_again(tx, app_engine) -> None:
    member = _member(tx.org_a)
    made = await _one(tx, tx.org_a)
    path = f"/crm/quotes/{made['id']}"
    south = await _ok(tx, member, "PUT", path, _save(made, bill_to=SOUTH))
    assert _taxes(south) == BETWEEN and _kept(tx, made["id"]) == ("MH", "KA", False, True)
    none = await _ok(tx, member, "PUT", path, _save(south, bill_to=BLANK))
    assert _taxes(none) == "no_place" and _kept(tx, made["id"]) == ("MH", None, False, True)
    _sells(tx, tx.org_a, "Kite", KA)
    moved = await _ok(tx, member, "PUT", path, _save(none, bill_to=SOUTH))
    assert _kept(tx, made["id"]) == ("KA", "KA", False, True) and _taxes(moved) == IN_STATE


async def test_r8_the_sum_goes_off_and_on(tx, app_engine) -> None:
    """A body of before has no ``tax_off``, and it keeps the answer of the member."""
    member = _member(tx.org_a)
    made = await _one(tx, tx.org_a)
    path = f"/crm/quotes/{made['id']}"
    off = await _ok(tx, member, "PUT", path, _save(made, tax_off=True))
    assert _taxes(off) == "off" and off["tax"]["off"] is True
    kept = await _ok(tx, member, "PUT", path, _save(off))
    assert _taxes(kept) == "off"
    for bad in ("yes", 1):
        await _no(tx, member, "PUT", path, _save(kept, tax_off=bad), 422)
    await _no(tx, member, "POST", f"/crm/deals/{made['deal_id']}/quotes", _new(tax_off=True), 422)
    assert _taxes(await _ok(tx, member, "PUT", path, _save(kept, tax_off=False))) == IN_STATE


async def test_r8_a_next_version_keeps_the_off_and_a_copy_does_not(tx, app_engine) -> None:
    """Both work the states out from the settings of now, and the old quote stays."""
    member = _member(tx.org_a)
    made = await _one(tx, tx.org_a)
    made = await _ok(tx, member, "PUT", f"/crm/quotes/{made['id']}", _save(made, tax_off=True))
    _sells(tx, tx.org_a, "Kite", KA)
    copy = await _make_it(tx, member, f"/crm/quotes/{made['id']}/copy",
                          deal_id=_make(tx, tx.org_a, "crm_deals"))
    # No address goes along, so the copy has no place yet.
    assert _taxes(copy) == "no_place" and _kept(tx, copy["id"]) == ("KA", None, False, True)
    after = await _make_it(tx, member, f"/crm/quotes/{made['id']}/next")
    assert _taxes(after) == "off" and _kept(tx, after["id"]) == ("KA", "MH", True, True)
    assert _kept(tx, made["id"]) == ("MH", "MH", True, True)


@pytest.mark.parametrize(("prices", "said"), [("old", IN_STATE), ("new", "no_place")])
async def test_r8_a_next_version_reads_the_codes_of_its_own_side(
        tx, app_engine, prices, said) -> None:
    """The product is a service now. The old side keeps its code of goods, and the new side
    names no place. Mutation: one place for both sides."""
    product = await _product(tx, tx.org_a)
    made = await _quote(tx, tx.org_a, _make(tx, tx.org_a, "crm_deals"), _item(product),
                        bill_to=BUYER)
    _change(tx, product, hsn_sac="998713")
    path = f"/crm/quotes/{made['id']}/next"
    draft = await _look(tx, _member(tx.org_a), path)
    assert (_taxes(draft["old"]), _taxes(draft["new"])) == (IN_STATE, "no_place")
    after = await _ok(tx, _member(tx.org_a), "POST", path,
                      _body(seen=draft["seen"], prices=prices), 201)
    assert _taxes(after) == said


async def test_r8_a_tax_that_changes_before_the_yes_saves_nothing(tx, app_engine) -> None:
    member, deal = _member(tx.org_a), _make(tx, tx.org_a, "crm_deals")
    path, body = f"/crm/deals/{deal}/quotes", _new(_item(await _product(tx, tx.org_a)),
                                                  bill_to=BUYER)
    draft = (await _ok(tx, member, "POST", path, {**body, "dry_run": True}))["draft"]
    assert _taxes(draft) == IN_STATE
    _sells(tx, tx.org_a, "Kite", KA)
    await _no(tx, member, "POST", path, {**body, "seen": draft["seen"]}, 409, "quote_not_as_shown")
    assert (await _ok(tx, member, "GET", path))["quotes"] == []


# ── 3. The settings change later ────────────────────────────────────────────


@pytest.mark.parametrize("issued", [False, True])
@pytest.mark.parametrize("change", ["another state", "GST off"])
async def test_r8_a_quote_keeps_its_tax_and_its_page_waits(
        tx, app_engine, issued, change) -> None:
    member = _member(tx.org_a)
    made = await _one(tx, tx.org_a)
    path = f"/crm/quotes/{made['id']}"
    if issued:
        await _pdf(tx, member, made)
    if change == "GST off":
        _sells(tx, tx.org_a, "Kite", MH, mode="none")
    else:
        _sells(tx, tx.org_a, "Kite", KA)
    assert _taxes(await _ok(tx, member, "GET", path)) == IN_STATE
    said = await _no(tx, member, "POST", f"{path}/pdf", _seen(made), 409, "quote_tax_changed")
    assert ("next version" in said["message"]) is issued
    assert ("Save the quote again" in said["message"]) is not issued
    now = await _ok(tx, member, "GET", path)
    assert (now["issued_at"] is not None) is issued
    if not issued:
        again = await _ok(tx, member, "PUT", path, _save(now))
        assert _taxes(again) == ("no_seller" if change == "GST off" else BETWEEN)
        await _pdf(tx, member, again)


async def test_r8_a_quote_with_no_sum_downloads_after_a_change(tx, app_engine) -> None:
    """Nothing on its page can contradict the seller of today. The same state with another
    GSTIN is no change either."""
    member = _member(tx.org_a)
    bare, taxed = await _one(tx, tx.org_a, BLANK), await _one(tx, tx.org_a)
    _sells(tx, tx.org_a, "Kite", "27AAGCB7383J1Z8")
    await _pdf(tx, member, taxed)
    _sells(tx, tx.org_a, "Kite", KA)
    await _pdf(tx, member, bare)


# ── 4. Never a wrong tax ────────────────────────────────────────────────────


async def test_r8_a_save_of_old_code_takes_the_sum_away(tx, app_engine) -> None:
    """Old code runs beside the new columns during a deploy. It saves a new address and
    leaves the old place. Mutation: an answer that reads the states and not ``tax_at``."""
    member = _member(tx.org_a)
    made = await _one(tx, tx.org_a)
    _run(tx, "UPDATE crm_quotes SET bill_to = jsonb_set(bill_to, '{state_code}', '\"KA\"'), "
             "updated_at = clock_timestamp() WHERE id = CAST(:q AS uuid)", q=made["id"])
    got = await _ok(tx, member, "GET", f"/crm/quotes/{made['id']}")
    assert "tax" not in got and _kept(tx, made["id"]) == ("MH", "MH", False, False)
    listed = await _ok(tx, member, "GET", f"/crm/deals/{made['deal_id']}/quotes")
    assert "tax" not in listed["quotes"][0]


async def test_r8_the_settings_never_block_a_quote(tx, app_engine, monkeypatch) -> None:
    """Each fault of the settings gives no sum, and the quote still saves."""
    from gateway import document_details as details

    gone = _company("Kite", MH)
    gone["tax"].update(mode="gst", seller_gstin=KA)
    for stored in (None, gone, {"company": "SECRET"}, "SECRET"):
        _details(tx, tx.org_a, stored)
        assert _taxes(await _one(tx, tx.org_a)) == "no_seller"
    _sells(tx, tx.org_a, "Kite", MH)
    with monkeypatch.context() as broken:
        broken.setattr(details, "_READ_SQL", "SELECT nothing FROM no_such_table WHERE :key = ''")
        made = await _one(tx, tx.org_a)
        assert _taxes(made) == "no_seller" and len(made["lines"]) == 1
        saved = await _ok(tx, _member(tx.org_a), "PUT", f"/crm/quotes/{made['id']}", _save(made))
        assert _taxes(saved) == "no_seller"
    with monkeypatch.context() as off:
        off.setattr(get_settings(), "org_document_details_orgs", "", raising=False)
        assert _taxes(await _one(tx, tx.org_a)) == "no_seller"
    assert _taxes(await _one(tx, tx.org_a)) == IN_STATE


# ── 5. One total ────────────────────────────────────────────────────────────


async def test_r8_each_answer_has_one_total(tx, app_engine) -> None:
    """The list and the copy read fewer columns of a line. A discount and two lines."""
    member, deal = _member(tx.org_a), _make(tx, tx.org_a, "crm_deals")
    product = await _product(tx, tx.org_a, "1250.50")
    body = _new(_item(product, "3", 750), _item(product), {"kind": "note", "text": "N"},
                bill_to=BUYER)
    path = f"/crm/deals/{deal}/quotes"
    draft = (await _ok(tx, member, "POST", path, {**body, "dry_run": True}))["draft"]
    made = await _ok(tx, member, "POST", path, {**body, "seen": draft["seen"]}, 201)
    bare = await _quote(tx, tx.org_a, deal, _item(product))
    listed = {q["id"]: q for q in (await _ok(tx, member, "GET", path))["quotes"]}
    # 3470.14 + 1250.50 = 4720.64, and 9% of it is 424.8576.
    assert made["subtotal"] == "4720.64"
    assert _taxes(made) == ([("CGST", "9", "4720.64", "424.86"),
                             ("SGST", "9", "4720.64", "424.86")], "5570.36")
    assert draft["tax"] == made["tax"] == listed[made["id"]]["tax"]
    assert listed[bare["id"]]["tax"]["reason"] == "no_place"
    rows = {q["id"]: q for q in (await _files(tx, _admin(tx.org_a)))["quotes.csv"]}
    assert (rows[made["id"]]["tax"], rows[made["id"]]["total"]) == ("849.72", "5570.36")
    assert (rows[bare["id"]]["tax"], rows[bare["id"]]["total"]) == ("", "")
    columns = [*rows[bare["id"]]]
    at = columns.index("tax")
    assert columns[at:at + 3] == ["tax", "total", "number"], "a new column comes last"
    page = _text((await _pdf(tx, member, made)).content)
    for word in ("CGST 9% on 4,720.64", "SGST 9% on 4,720.64", "424.86", "Total (INR)", "5,570.36",
                 "Place of supply", "Maharashtra"):
        assert word in page, word
    assert "Tax as applicable" not in page
    assert "Tax as applicable" in _text((await _pdf(tx, member, bare)).content)
