"""API-10c-2 (task 5219), API-10c-3 (task 5391) and API-10c-4 (task 5392):
the sales, purchase, ledger and settings lists of Zoho Books on the
projection seam of API-10c-P (hermetic).

Spec: ``project-docs/specs/api_connections.md`` §2.10a, §2.10b, §2.10c and §2.16. The seam
is ``connections/api/template.py`` (``Projection``, ``Summary``),
``connections/api/call.py`` (``project``, ``table``, ``Summarizer``) and
``connections/api_egress.fetch``. No real network and no real data: each row
is synthetic, sized as a row of a large Zoho Books org.

The rules (R7):

* Each list op of the template has a projection, or :data:`UNPROJECTED`
  names it with the reason. A get op keeps the full record.
* Each projected field is a field of the list row of Zoho's OpenAPI file
  (``fixtures/zoho_books_oas_sales.json``), or :data:`EXTRA_FIELDS` names it
  with the reason. No projection keeps a large part of a row.
* A page of large rows fits two caps: the raw cap before the projection, and
  a quarter of the answer cap after it. The sales receipt page and the
  recurring bill page are the two pages below 200, and the raw cap sets
  each one.
* The bill summary adds ``balance`` by vendor, with age buckets as of the
  UTC date of the walk. The vendor credit summary has no age buckets.
* A find with no words lists each op of each template (``MAX_FIND``).
* Each op maps to a scope of the 15 read scopes that the connect asks for.
  So an org that connected before this slice runs each new op with no
  reconnect.
* API-10c-4: no projection keeps a bank number. Each contact report is a get
  op with an answer cap of 64 KiB, and a larger answer is refused.

Mutation table. Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| Q1 | ``list_estimates`` drops its projection | ``test_each_list_op_has_a_projection_or_a_named_reason`` |
| Q2 | ``_SALES_RECEIPT_FIELDS`` keeps ``line_items`` | ``test_no_projection_keeps_a_large_part_of_a_row`` |
| Q3 | ``_RECEIPTS_PAGE_SIZE`` is 200 | ``test_a_page_of_large_rows_fits_the_raw_cap_and_a_quarter_of_the_answer_cap`` |
| Q4 | the projection of the payments names ``customerpayments`` | ``test_a_page_of_each_projected_list_reads_as_columns_and_rows`` |
| Q5 | ``MAX_FIND`` is 20 | ``test_a_find_with_no_words_lists_each_op_of_each_template`` |
| Q6 | the summary of the credit notes adds ``total`` for ``balance`` | ``test_the_balance_by_customer_adds_across_two_pages`` |
| Q7 | an op maps to ``ZohoBooks.deliverychallans.READ`` | ``test_each_op_maps_to_one_of_the_15_read_scopes_and_needs_no_reconnect`` |
| Q8 | ``_walk`` ends at a short page and ignores ``has_more_page`` | ``test_a_short_page_with_more_pages_goes_on_and_adds_both_pages`` |
| Q9 | ``_walk`` drops the empty-page stop | ``test_an_empty_page_with_more_pages_stops_with_partial`` |
| Q10 | ``_walk`` reads on after a short page with no ``page_context`` | ``test_a_short_page_with_no_page_context_ends_the_list_as_before`` |
| Q11 | a summary adds ``customer_id`` (review M12) | ``test_each_summary_adds_money_fields_of_its_oas_row`` |
| Q12 | the credit note summary has no branch grouping | ``test_the_credit_note_summary_groups_an_older_org_by_branch`` |
| Q13 | ``_RECURRING_BILLS_PAGE_SIZE`` is 200 | ``test_a_page_of_large_rows_fits_the_raw_cap_and_a_quarter_of_the_answer_cap`` |
| Q14 | the bill summary has no ``age_from`` | ``test_the_unpaid_bills_by_vendor_fall_in_age_buckets_as_of_utc`` |
| Q15 | ``_PURCHASE_ORDER_FIELDS`` keeps ``customer_name`` and no ``vendor_name`` | ``test_no_projection_keeps_a_large_part_of_a_row`` |
| Q16 | ``list_vendor_payments`` drops its projection | ``test_each_list_op_has_a_projection_or_a_named_reason`` |

| Q17 | ``MAX_FIND`` is 60 | ``test_a_find_with_no_words_lists_each_op_of_each_template`` |
| Q18 | ``_JOURNAL_FIELDS`` keeps ``routing_number`` | ``test_no_projection_keeps_a_large_part_of_a_row`` |
| Q19 | ``_REPORT_ANSWER_CAP`` is 1 MiB | ``test_each_contact_report_is_a_get_with_the_report_cap`` |
| Q20 | ``list_users`` drops its projection | ``test_each_list_op_has_a_projection_or_a_named_reason`` |

The fix round of the review (2026-12-06) added Q8 to Q12. API-10c-3 added
Q13 to Q16, each made by hand on 2026-12-06. API-10c-4 (task 5392) added Q17
to Q20, each made by hand on 2026-12-06. A bank account projection that
keeps ``account_number`` fails earlier: the field is in the op's
``secret_fields``, so the validator refuses the template at import
(``projection``). Only
``invoices.yml`` names 200 as the largest page. Zoho may give fewer rows on
another list, so ``page_context.has_more_page`` decides the end of a walk.
"""

from __future__ import annotations

import dataclasses
import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest

pytest.importorskip("gateway.routes.api_connections", reason="gateway not installed")

from gateway import outbound_guard
from gateway.connections import api as api_templates
from gateway.connections.api import call, connect
from gateway.connections.api.template import MAX_ORG_OPS, MAX_RAW_CAP, Operation
from gateway.connections.api.zoho_books import ZOHO_BOOKS
from gateway.routes import api_connections as routes

from tests.unit import _api_call_fakes as f

FIXTURE = Path(__file__).parent / "fixtures" / "zoho_books_oas_sales.json"
OAS = json.loads(FIXTURE.read_text(encoding="utf-8"))["ops"]
OPS = {op.name: op for op in ZOHO_BOOKS.operations}
READ = "/connections/api/zoho_books/read"

#: The list ops that keep each field, with the reason. A new list op needs a
#: projection or a line here.
UNPROJECTED: dict[str, str] = {
    "list_contacts": (
        "KG-20: the graph read (kb_entities/graph_connections.py) takes the email, the"
        " website, the phones and gst_no of each contact as an object. A projection of"
        " the contacts is a slice with KG-20 in view. The page stays 19."),
    "list_items": "Inventory, not sales (API-10c-a). The page stays 19.",
    "list_locations": "No paging: the short list of the warehouses of the org.",
}

#: The projected fields that the list row of the OpenAPI file does not name,
#: with the reason. A field that a row does not hold reads null.
EXTRA_FIELDS: dict[str, str] = {
    "branch_name": "an older org sends the branch in place of the location (API-10c-P)",
    "location_name": ("Zoho names it on the invoice, estimate, credit note, payment, bill,"
                      " expense and recurring bill rows"),
    "salesperson_name": "Zoho names it on the invoice row, and the sales rows carry it",
    "customer_id": ("the payment and recurring expense filters take it, and the read of one"
                    " names it"),
    "customer_name": "the payment filter takes it, and the payment read names it",
    "status": "the recurring invoice filter and the journal filter (API-10c-4) take it",
    "currency_code": "the recurring invoice read names it",
    "vendor_id": "the expense filter takes it (API-10c-3). It reads null where a row lacks it",
    "vendor_name": "the expense filter takes it (API-10c-3). It reads null where a row lacks it",
}

#: The party of each projected list: the customer of a sales row, the
#: vendor of a purchase row (API-10c-3). An expense row of Zoho's file names
#: the customer that it bills, and the expense list keeps the vendor too.
VENDOR_LISTS = frozenset({"list_purchase_orders", "list_bills", "list_recurring_bills",
                          "list_vendor_credits", "list_vendor_payments", "list_expenses"})

#: The ledger and settings lists of API-10c-4 (task 5392). A row of these
#: names no party, or names a customer that is not the subject of the row
#: (a project, a time entry, a bank transaction).
LEDGER_LISTS = frozenset({"list_bank_accounts", "list_bank_transactions",
                          "list_chart_of_accounts", "list_journals", "list_projects",
                          "list_time_entries", "list_users", "list_taxes", "list_currencies"})

#: The pages below 200, each set by the raw cap: the rows hold their lines.
LINED_PAGES = frozenset({"list_sales_receipts", "list_recurring_bills"})

#: The large parts of a row. No projection keeps one.
LARGE_PARTS = frozenset({
    "custom_fields", "custom_field_hash", "line_items", "billing_address", "shipping_address",
    "documents", "notes", "terms", "tags", "contact_persons",
})

#: The lines of a large sales receipt.
LARGE_RECEIPT_LINES = 30

PROJECTED = sorted(op.name for op in ZOHO_BOOKS.operations if op.projection is not None)


def _ok(body: bytes) -> outbound_guard.Answer:
    return outbound_guard.Answer(status_code=200, body=body)


def _path_args(op: Operation) -> dict[str, str]:
    return {key: "460000000012345" for key, _ in op.path_shapes}


# ── A large row of each list ────────────────────────────────────────────────


def _address(n: int) -> dict[str, Any]:
    return {"attention": f"Accounts Payable Desk {n}", "address": f"Plot {n}, Industrial Estate Phase 2",
            "street2": f"Near Water Tank Road, Sector {n % 40}", "city": "Coimbatore",
            "state": "Tamil Nadu", "zip": "641001", "country": "India",
            "phone": f"+91-422-555-{n:04d}", "fax": ""}


def _value(name: str, n: int, *, balance: str = "1234567.89") -> Any:
    """A long value of a field of a list row, by the form of its name."""
    if name.endswith("_id"):
        return f"46000000{n:011d}"
    if name.endswith("_number") or name == "reference_number":
        return f"TT/2026-27/REF/{n:010d}"
    if name.endswith("_time"):
        return "2026-06-01T10:15:00+0530"
    if "date" in name:
        return "2026-06-01"
    if name in ("balance", "unused_amount"):
        return balance
    if name in ("total", "sub_total", "bcy_total", "tax_total", "amount", "bcy_amount",
                "outstanding_receivable_amount"):
        return "1234567.89"
    if name.startswith(("is_", "has_")):
        return False
    return f"Synthetic long text value for {name} number {n:06d} of a large org"


def _line(k: int) -> dict[str, Any]:
    return {"line_item_id": f"46000002{k:011d}", "item_id": f"46000003{k:011d}",
            "name": f"Precision bearing assembly type {k}",
            "description": ("Long description of the item sold with its grade, size, batch"
                            " and the warranty terms of the sale"),
            "item_order": k, "rate": 1250.5, "quantity": 4, "unit": "pcs", "discount": 0,
            "tax_id": "460000000001234", "tax_name": "GST18", "tax_type": "tax_group",
            "tax_percentage": 18, "item_total": 5002.0, "hsn_or_sac": "84821010",
            "tags": [{"tag_id": "4600000000001", "tag_option_name": "Key account"}]}


def large_row(op: Operation, n: int, **values: Any) -> dict[str, Any]:
    """One synthetic list row of a large org: each field of the OAS row and
    of the projection with a long value, 8 custom fields, two addresses,
    notes and terms of 500 characters, and the lines of a receipt."""
    assert op.projection is not None
    fields = set(OAS.get(op.name, {}).get("item_fields", ())) | set(op.projection.fields)
    row: dict[str, Any] = {name: _value(name, n) for name in sorted(fields)}
    row.update({
        "custom_fields": [
            {"customfield_id": f"46000009{k:011d}", "label": f"Custom Field Label {k}",
             "value": f"Custom value text number {k} for row {n}", "data_type": "string",
             "show_on_pdf": True, "is_active": True, "placeholder": f"cf_custom_field_{k}"}
            for k in range(8)],
        "custom_field_hash": {f"cf_custom_field_{k}": f"Custom value text number {k} for row {n}"
                              for k in range(8)},
        "billing_address": _address(n), "shipping_address": _address(n + 1),
        "documents": [{"file_name": f"signed-delivery-challan-{n}.pdf", "file_size": 204800}],
        "tags": [{"tag_id": "4600000000001", "tag_option_name": "Key account"}],
        "notes": "N" * 500, "terms": "T" * 500,
    })
    if "line_items" in OAS.get(op.name, {}).get("item_fields", ()):
        row["line_items"] = [_line(k) for k in range(LARGE_RECEIPT_LINES)]
    row.update(values)
    return row


def large_page(op: Operation, rows: list[dict[str, Any]], *, more: bool = True) -> bytes:
    assert op.projection is not None and op.paging is not None
    return json.dumps({"code": 0, "message": "success", op.projection.items: rows,
                       "page_context": {"page": 1, "per_page": op.paging.size,
                                        "has_more_page": more}}).encode()


# ── The rules of the template ───────────────────────────────────────────────


def test_each_list_op_has_a_projection_or_a_named_reason() -> None:
    lists = [op for op in ZOHO_BOOKS.operations if op.name.startswith("list_") or op.paging]
    # API-10c-3 adds 7 purchase lists, each with a projection (was 12).
    # API-10c-4 adds 9 ledger and settings lists (was 19, a change on purpose).
    assert len(lists) == 28
    for op in lists:
        assert (op.projection is None) == (op.name in UNPROJECTED), op.name
    assert set(UNPROJECTED) <= {op.name for op in lists}, "a stale line in UNPROJECTED"
    for name, reason in UNPROJECTED.items():
        assert len(reason) > 20, name


def test_each_get_op_keeps_the_full_record() -> None:
    gets = [op for op in ZOHO_BOOKS.operations if op.name.startswith("get_")]
    # API-10c-3 adds 7 purchase gets (was 11). API-10c-4 adds 9 ledger and
    # settings gets and the 2 contact reports (was 18, a change on purpose).
    assert len(gets) == 29
    for op in gets:
        assert (op.projection, op.summary, op.paging) == (None, None, None), op.name


def test_each_projected_field_is_in_the_oas_row_or_named() -> None:
    for name in PROJECTED:
        documented = set(OAS[name]["item_fields"])
        assert OPS[name].projection.items == OAS[name]["list_key"], name
        for field in OPS[name].projection.fields:
            assert field in documented or field in EXTRA_FIELDS, (name, field)


def test_no_projection_keeps_a_large_part_of_a_row() -> None:
    for name in PROJECTED:
        proj = OPS[name].projection
        assert not set(proj.fields) & LARGE_PARTS, name
        assert proj.fields[0].endswith("_id"), name
        assert proj.keep == ("page_context",), name
        # API-10c-3: a purchase list keeps the vendor (a change on purpose:
        # each list kept the customer before).
        if name in VENDOR_LISTS:
            assert {"vendor_id", "vendor_name"} <= set(proj.fields), name
        # API-10c-4: a ledger list has no party rule (a change on purpose).
        if (name != "list_contact_persons" and name not in VENDOR_LISTS - {"list_expenses"}
                and name not in LEDGER_LISTS):
            assert {"customer_id", "customer_name"} <= set(proj.fields), name
        assert not {f for f in proj.fields if "account_number" in f or "routing" in f}, name
        total = OPS[name].total
        if total is not None:
            assert {total.field, total.currency} <= set(proj.fields), name


@pytest.mark.parametrize("name", PROJECTED)
def test_a_page_of_large_rows_fits_the_raw_cap_and_a_quarter_of_the_answer_cap(name: str) -> None:
    op = OPS[name]
    raw = large_page(op, [large_row(op, n) for n in range(op.paging.size)])
    projected = call.project(call.parse(raw), op.projection)
    answer = call.size_of(call.table(projected, op.projection))
    assert len(raw) <= op.projection.raw_cap == MAX_RAW_CAP, (name, len(raw))
    assert answer <= op.answer_cap // 4, (name, answer)
    assert len(raw) > 5 * answer, (name, len(raw), answer)


@pytest.mark.parametrize("lined", sorted(LINED_PAGES))
def test_each_page_is_200_and_the_receipt_page_is_set_by_the_raw_cap(lined: str) -> None:
    """Zoho's largest page is 200. A page of 200 large receipts passes the raw
    cap, so the receipt page is the largest page with a quarter of room.
    API-10c-3 adds the recurring bills, whose rows hold their lines too (a
    change on purpose: the receipts were the one such page)."""
    for name in PROJECTED:
        if name not in LINED_PAGES:
            assert OPS[name].paging.size == 200, name
    op = OPS[lined]
    one = len(large_page(op, [large_row(op, 0)]))
    assert 200 * one > MAX_RAW_CAP
    assert op.paging.size * one <= MAX_RAW_CAP * 3 // 4
    assert (op.paging.size + 5) * one > MAX_RAW_CAP * 3 // 4


# ── The route ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name", PROJECTED)
async def test_a_page_of_each_projected_list_reads_as_columns_and_rows(monkeypatch, name: str) -> None:
    op = OPS[name]
    rows = [large_row(op, n) for n in range(op.paging.size)]
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(large_page(op, rows))))
    r = await f.call(f.user(), "POST", READ,
                     body=f.read(name, per_page=str(op.paging.size), **_path_args(op)))
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert set(data) == {op.projection.items, "page_context"}
    table = data[op.projection.items]
    assert table["columns"] == list(op.projection.fields)
    assert len(table["rows"]) == op.paging.size
    for part in ("custom_fields", "billing_address", "line_items", "NNNNNNNN"):
        assert part not in r.text, (name, part)
    assert wire.caps == [MAX_RAW_CAP]


@pytest.mark.parametrize("name", ["list_credit_notes", "list_retainer_invoices"])
async def test_the_balance_by_customer_adds_across_two_pages(monkeypatch, name: str) -> None:
    op = OPS[name]
    size = op.paging.size
    first = [large_row(op, n, customer_id=f"cust{n % 3}", customer_name=f"Customer {n % 3}",
                       balance="10.25", total="99") for n in range(size)]
    last = [large_row(op, n, customer_id="cust0", customer_name="Customer 0",
                      balance="1.50", total="99") for n in range(4)]
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=[
        _ok(large_page(op, first)), _ok(large_page(op, last, more=False))]))
    r = await f.call(f.user(), "POST", READ,
                     body=f.read(name, summary={"field": "balance", "by": "customer"}))
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["pages_read"], out["rows"], out["partial"]) == (2, size + 4, False)
    assert out["field"] == "balance" and out["by"] == "customer"
    assert Decimal(out["sum"]) == size * Decimal("10.25") + 4 * Decimal("1.50")
    assert "age_from" not in out and "buckets" not in out
    top = {t["key"]: Decimal(t["sum"]) for t in out["top"]}
    per = [sum(1 for n in range(size) if n % 3 == k) for k in range(3)]
    assert top == {"cust0": per[0] * Decimal("10.25") + 4 * Decimal("1.50"),
                   "cust1": per[1] * Decimal("10.25"), "cust2": per[2] * Decimal("10.25")}
    assert "Synthetic long text" not in r.text
    pages = [dict(parse_qsl(urlsplit(s.url).query)) for s in wire.sent]
    assert [(q["page"], q["per_page"]) for q in pages] == [("1", str(size)), ("2", str(size))]


async def test_the_balance_by_vendor_adds_across_two_pages(monkeypatch) -> None:
    """API-10c-3: the vendor credits add ``balance``, the credit not used
    yet, by vendor. A vendor credit has no due date, so no age buckets."""
    op = OPS["list_vendor_credits"]
    size = op.paging.size
    first = [large_row(op, n, vendor_id=f"ven{n % 2}", vendor_name=f"Vendor {n % 2}",
                       balance="3.50", total="99") for n in range(size)]
    last = [large_row(op, n, vendor_id="ven1", vendor_name="Vendor 1", balance="0.25",
                      total="99") for n in range(3)]
    f.hermetic(monkeypatch, wire=f.Wire(answer=[
        _ok(large_page(op, first)), _ok(large_page(op, last, more=False))]))
    r = await f.call(f.user(), "POST", READ, body=f.read(
        "list_vendor_credits", summary={"field": "balance", "by": "vendor"}))
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["pages_read"], out["rows"], out["partial"], out["by"]) == (
        2, size + 3, False, "vendor")
    assert "age_from" not in out and "buckets" not in out
    top = {t["key"]: (t["name"], Decimal(t["sum"])) for t in out["top"]}
    assert top == {"ven0": ("Vendor 0", (size // 2) * Decimal("3.50")),
                   "ven1": ("Vendor 1", (size // 2) * Decimal("3.50") + 3 * Decimal("0.25"))}


#: The day of the walk in the bill test: the UTC date of the gateway clock.
AS_OF = date(2026, 12, 6)


async def test_the_unpaid_bills_by_vendor_fall_in_age_buckets_as_of_utc(monkeypatch) -> None:
    """API-10c-3, the question of task 5391: the unpaid bills over 30 days,
    by vendor. The walk reads two pages, and each bill falls in the bucket of
    its due date as of the UTC date of the walk. The gateway clock reads
    2026-12-06 at 23:30 UTC, which is 2026-12-07 in India: the bucket counts
    from the UTC day. The sums here are worked out by hand, not by the code."""
    from gateway.connections.api import call as api_call

    monkeypatch.setattr(routes, "_utcnow", lambda: datetime(2026, 12, 6, 23, 30, tzinfo=UTC))
    op = OPS["list_bills"]
    size = op.paging.size
    # (due date, bucket as of 2026-12-06). 2026-11-06 is 30 days past due,
    # so it is in 0_30, and 2026-11-05 (31 days) is in 31_60.
    dues = [("2026-12-07", "not_due"), ("2026-11-06", "0_30"), ("2026-11-05", "31_60"),
            ("2026-09-07", "61_90"), ("2026-09-06", "over_90")]
    sums = dict.fromkeys(api_call.AGE_BUCKETS, Decimal(0))
    counts = dict.fromkeys(api_call.AGE_BUCKETS, 0)
    pages, n = [], 0
    for count, more in ((size, True), (7, False)):
        rows = []
        for _ in range(count):
            due, bucket = dues[n % len(dues)]
            rows.append(large_row(op, n, vendor_id=f"ven{n % 4}", vendor_name=f"Vendor {n % 4}",
                                  balance="12.40", total="50", due_date=due, currency_code="INR"))
            sums[bucket] += Decimal("12.40")
            counts[bucket] += 1
            n += 1
        pages.append(_ok(large_page(op, rows, more=more)))
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=pages))
    r = await f.call(f.user(), "POST", READ, body=f.read(
        "list_bills", status="unpaid", summary={"field": "balance", "by": "vendor"}))
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["pages_read"], out["rows"], out["partial"]) == (2, size + 7, False)
    assert out["as_of"] == AS_OF.isoformat() and out["age_from"] == "due_date"
    assert out["currency"] == "INR" and out["by"] == "vendor"
    got = {b["bucket"]: (Decimal(b["sum"]), b["rows"]) for b in out["buckets"]}
    assert got == {b: (sums[b], counts[b]) for b in api_call.AGE_BUCKETS}
    over_30 = sum(sums[b] for b in ("31_60", "61_90", "over_90"))
    assert over_30 == Decimal("12.40") * sum(counts[b] for b in ("31_60", "61_90", "over_90"))
    assert Decimal(out["sum"]) == (size + 7) * Decimal("12.40")
    assert {t["key"] for t in out["top"]} == {"ven0", "ven1", "ven2", "ven3"}
    assert "Synthetic long text" not in r.text
    asked = [dict(parse_qsl(urlsplit(s.url).query)) for s in wire.sent]
    assert [(q["page"], q["status"]) for q in asked] == [("1", "unpaid"), ("2", "unpaid")]


#: The largest answer of a find with no words of the Zoho Books template
#: (API-10c-4). The 57 ops are 8,693 bytes (2026-12-06), near 2,200 tokens
#: of the model at 4 bytes a token. 80 ops would be near 12 KiB.
FIND_ANSWER_MOST = 16 * 1024


async def test_a_find_with_no_words_lists_each_op_of_each_template(monkeypatch) -> None:
    for template in api_templates.TEMPLATES.values():
        assert len(template.operations) <= routes.MAX_FIND, template.id
    assert MAX_ORG_OPS <= routes.MAX_FIND
    f.hermetic(monkeypatch)
    r = await f.call(f.user(), "GET", "/connections/api/zoho_books/ops")
    assert r.status_code == 200, r.text
    found = [o["op"] for o in r.json()["operations"]]
    assert found == sorted(op.name for op in ZOHO_BOOKS.operations if op.cls == "A")
    # API-10c-3 adds 14 purchase ops (was 23). API-10c-4 adds 20 ledger,
    # settings and report ops (was 37), and raises MAX_FIND from 60 to 80 so
    # that a later slice has room (a change on purpose).
    assert len(found) == 57 <= routes.MAX_FIND == 80
    assert len(r.content) <= FIND_ANSWER_MOST, len(r.content)


# ── The scopes ──────────────────────────────────────────────────────────────


def test_each_op_maps_to_one_of_the_15_read_scopes_and_needs_no_reconnect() -> None:
    """The connect asks the same 15 read scopes as before this slice. So a
    row of an org that connected before it holds each scope, and the new ops
    are a soft change (D-API-10): no org must connect again."""
    assert len(connect.ZOHO_BOOKS_SCOPES) == 15
    assert all(s.startswith("ZohoBooks.") and s.endswith(".READ") for s in connect.ZOHO_BOOKS_SCOPES)
    for op in ZOHO_BOOKS.operations:
        assert connect.op_scope(ZOHO_BOOKS, op) in connect.ZOHO_BOOKS_SCOPES, op.name
    assert connect.scoped(ZOHO_BOOKS)
    assert connect.missing_scopes(ZOHO_BOOKS, connect.ZOHO_BOOKS_SCOPES) == ()
    before = dataclasses.replace(ZOHO_BOOKS, operations=tuple(
        op for op in ZOHO_BOOKS.operations
        if op.name in {"list_invoices", "get_invoice", "list_contacts", "list_items", "get_item",
                       "list_locations"}))
    meta = {connect.META_OPS_HASH: connect.ops_hash(before),
            connect.META_WRITE_OPS_HASH: connect.write_ops_hash(before)}
    assert connect.ops_verdict(ZOHO_BOOKS, meta) == connect.OPS_SOFT
    assert connect.ops_approved(ZOHO_BOOKS, meta)


def test_after_the_ledger_reads_each_of_the_15_scopes_has_an_op() -> None:
    """API-10c-4 (task 5392): the banking, accountants and projects scopes get
    their first ops. Each of the 15 scopes now has an op, and the consent
    still asks the same 15. A row of the 15-scope consent misses none."""
    used = {connect.op_scope(ZOHO_BOOKS, op) for op in ZOHO_BOOKS.operations}
    assert used == set(connect.ZOHO_BOOKS_SCOPES)
    before = dataclasses.replace(ZOHO_BOOKS, operations=tuple(
        op for op in ZOHO_BOOKS.operations
        if connect.op_scope(ZOHO_BOOKS, op) not in {
            "ZohoBooks.banking.READ", "ZohoBooks.accountants.READ", "ZohoBooks.projects.READ"}))
    meta = {connect.META_OPS_HASH: connect.ops_hash(before),
            connect.META_WRITE_OPS_HASH: connect.write_ops_hash(before)}
    assert connect.ops_verdict(ZOHO_BOOKS, meta) == connect.OPS_SOFT
    assert connect.missing_scopes(ZOHO_BOOKS, connect.ZOHO_BOOKS_SCOPES) == ()


# ── The contact reports (API-10c-4): a get op with a small answer cap ───────

REPORTS = ("get_contact_income_and_expense", "get_contact_profit_and_loss")


def test_each_contact_report_is_a_get_with_the_report_cap() -> None:
    """A report is nested objects, not a list. So it has no paging, no
    projection and no total. Its answer cap is 64 KiB, the answer of a chat
    with no spill, so the guard reads no more than that."""
    from gateway import outbound_guard as guard
    from gateway.connections import api_egress

    for name in REPORTS:
        op = OPS[name]
        assert (op.paging, op.projection, op.total, op.summary) == (None, None, None, None), name
        assert op.answer_cap == 64 * 1024 == guard.MAX_ANSWER_BYTES, name
        assert api_egress.raw_read_cap(op) == op.answer_cap, name
        assert connect.op_scope(ZOHO_BOOKS, op) == "ZohoBooks.contacts.READ", name


def _report(pad: int) -> bytes:
    return json.dumps({"code": 0, "message": "success", "income_and_expense": {
        "contact_id": "460000000026049", "currency_code": "INR",
        "periods": [{"month": f"2026-{m:02d}", "income": 1250.5 * m, "expense": 310.25 * m}
                    for m in range(1, 13)],
        "pad": "p" * pad}}).encode()


@pytest.mark.parametrize("name", REPORTS)
async def test_a_contact_report_under_the_cap_reads_whole(monkeypatch, name: str) -> None:
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(_report(10))))
    r = await f.call(f.user(), "POST", READ, body=f.read(name, contact_id="460000000026049"))
    assert r.status_code == 200, r.text
    periods = r.json()["data"]["income_and_expense"]["periods"]
    assert len(periods) == 12 and periods[11]["income"] == 1250.5 * 12
    (sent,) = wire.sent
    assert urlsplit(sent.url).path == OPS[name].path.replace("{contact_id}", "460000000026049")
    assert wire.caps == [None], "the guard reads its own 64 KiB"


@pytest.mark.parametrize("name", REPORTS)
async def test_a_contact_report_over_the_cap_is_refused(monkeypatch, name: str) -> None:
    """The real guard reads 64 KiB and marks the answer cut. The gateway
    refuses it, and no part of the answer goes on."""
    f.hermetic(monkeypatch)
    big = _report(OPS[name].answer_cap + 10)
    f.mock_wire(monkeypatch, lambda req: f.streamed(big))
    r = await f.call(f.user(), "POST", READ, body=f.read(name, contact_id="460000000026049"))
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == {"code": "answer_too_large", "page_argument": None}
    assert "ppppp" not in r.text and "periods" not in r.text


# ── The summaries (fix round, review M12 and the branch grouping) ───────────

#: The money fields of a Zoho Books list row, as
#: ``test_api_zoho_books_oas.test_each_money_list_op_marks_the_fields_of_its_oas_row``
#: reads them.
MONEY_FIELDS = frozenset({"total", "balance", "sub_total", "bcy_total", "tax_total",
                          "amount", "bcy_amount"})


def test_each_summary_adds_money_fields_of_its_oas_row() -> None:
    summed = [op for op in ZOHO_BOOKS.operations if op.summary is not None]
    # API-10c-3 adds the bills and the vendor credits (a change on purpose).
    assert {op.name for op in summed} == {"list_invoices", "list_credit_notes",
                                          "list_retainer_invoices", "list_bills",
                                          "list_vendor_credits"}
    for op in summed:
        row = set(OAS[op.name]["item_fields"])
        for field in op.summary.fields:
            assert field in MONEY_FIELDS and field in row, (op.name, field)
        assert op.summary.currency == "currency_code" and "currency_code" in row, op.name


async def test_the_credit_note_summary_groups_an_older_org_by_branch(monkeypatch) -> None:
    """An older org sends ``branch_name`` and no ``location_name``. The
    branch grouping names each branch, and no row falls in ``(none)``."""
    op = OPS["list_credit_notes"]
    rows = []
    for n in range(6):
        row = large_row(op, n, balance="5", branch_name=f"Branch {n % 2}")
        del row["location_name"]
        rows.append(row)
    f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(large_page(op, rows, more=False))))
    r = await f.call(f.user(), "POST", READ,
                     body=f.read("list_credit_notes", summary={"field": "balance", "by": "branch"}))
    assert r.status_code == 200, r.text
    out = r.json()
    assert {t["name"]: Decimal(t["sum"]) for t in out["top"]} == {
        "Branch 0": Decimal(15), "Branch 1": Decimal(15)}
    assert out["groups"] == 2


# ── The end of a walk (fix round: ``page_context.has_more_page``) ───────────


def _estimates(count: int, *, more: bool | None, total: str = "10") -> outbound_guard.Answer:
    """A page of ``list_estimates`` with *count* rows. *more* None leaves
    ``page_context`` out."""
    op = OPS["list_estimates"]
    rows = [large_row(op, n, total=total, currency_code="INR") for n in range(count)]
    body: dict[str, Any] = {"code": 0, "message": "success", "estimates": rows}
    if more is not None:
        body["page_context"] = {"page": 1, "per_page": op.paging.size, "has_more_page": more}
    return _ok(json.dumps(body).encode())


def _pages_asked(wire: f.Wire) -> list[tuple[str, str]]:
    asked = [dict(parse_qsl(urlsplit(s.url).query)) for s in wire.sent]
    return [(q["page"], q["per_page"]) for q in asked]


async def test_a_short_page_with_more_pages_goes_on_and_adds_both_pages(monkeypatch) -> None:
    """Zoho gives 100 of the 200 rows asked and says that more pages come.
    The walk reads page 2, and the total adds both pages."""
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=[
        _estimates(100, more=True), _estimates(30, more=False)]))
    r = await f.call(f.user(), "POST", READ, body=f.read("list_estimates", total=True))
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["total"], out["records"], out["pages_read"]) == ("1300", 130, 2)
    assert (out["incomplete"], out["stopped_by"]) == (False, None)
    assert _pages_asked(wire) == [("1", "200"), ("2", "200")]


async def test_a_short_page_with_more_pages_goes_on_in_the_summary_walk(monkeypatch) -> None:
    op = OPS["list_retainer_invoices"]
    first = [large_row(op, n, balance="2") for n in range(50)]
    last = [large_row(op, n, balance="2") for n in range(10)]
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=[
        _ok(large_page(op, first, more=True)), _ok(large_page(op, last, more=False))]))
    r = await f.call(f.user(), "POST", READ, body=f.read(
        "list_retainer_invoices", summary={"field": "balance", "by": "customer"}))
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["rows"], out["pages_read"], out["partial"]) == (60, 2, False)
    assert Decimal(out["sum"]) == 120
    assert len(wire.sent) == 2


async def test_more_pages_forever_stop_at_a_bound_with_partial(monkeypatch) -> None:
    """Each page is short and says that more pages come. The row bound of
    the walk stops it, and the answer says so."""
    monkeypatch.setattr(routes, "WALK_MAX_ROWS", 500)
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=lambda sent: _estimates(100, more=True)))
    r = await f.call(f.user(), "POST", READ, body=f.read("list_estimates", total=True))
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["incomplete"], out["stopped_by"], out["total"]) == (True, "row_limit", None)
    # The bound needs room for one full page (200) before each later page:
    # 300 + 200 fits 500, and 400 + 200 does not.
    assert (out["pages_read"], out["records"], out["partial_total"]) == (4, 400, "4000")
    assert len(wire.sent) == 4


async def test_an_empty_page_with_more_pages_stops_with_partial(monkeypatch) -> None:
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=lambda sent: (
        _estimates(100, more=True) if len(wire.sent) == 1 else _estimates(0, more=True))))
    r = await f.call(f.user(), "POST", READ, body=f.read("list_estimates", total=True))
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["incomplete"], out["stopped_by"]) == (True, routes.EMPTY_PAGE)
    assert (out["pages_read"], out["records"], out["partial_total"]) == (2, 100, "1000")
    assert len(wire.sent) == 2


async def test_a_short_page_with_no_page_context_ends_the_list_as_before(monkeypatch) -> None:
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=[_estimates(100, more=None)]))
    r = await f.call(f.user(), "POST", READ, body=f.read("list_estimates", total=True))
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["total"], out["pages_read"], out["incomplete"]) == ("1000", 1, False)
    assert len(wire.sent) == 1


async def test_a_full_page_that_says_no_more_pages_ends_the_list(monkeypatch) -> None:
    """``has_more_page: false`` on a full page ends the walk, so the walk
    spends no call on an empty page 2."""
    size = OPS["list_estimates"].paging.size
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=[_estimates(size, more=False)]))
    r = await f.call(f.user(), "POST", READ, body=f.read("list_estimates", total=True))
    assert r.status_code == 200, r.text
    assert (r.json()["records"], r.json()["incomplete"]) == (size, False)
    assert len(wire.sent) == 1
