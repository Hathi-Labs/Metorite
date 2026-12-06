"""API-10c-P: the projection, the summary walk, the filters and the file
(task 5396, hermetic).

Spec: ``project-docs/specs/api_connections.md`` §2.15. The seam is
``gateway/connections/api/template.py`` (the grammar), ``call.py`` (the
pure steps), ``connections/api_egress.py`` (the one egress seam) and
``routes/api_connections.py`` (the walk). No real network and no real data:
each invoice is synthetic, sized as the rows of a large Zoho Books org, with
custom fields and addresses.

Mutation table. Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| P1 | ``fetch`` sizes the rows before the projection, or drops it | ``test_a_page_of_199_large_invoices_fits_the_cap`` |
| P2 | ``fetch`` reads the projected op with the 64 KiB guard cap | ``test_a_page_of_199_large_invoices_fits_the_cap`` |
| P3 | the projection keeps the fields of a get op | ``test_a_get_op_keeps_the_full_record`` |
| P4 | ``age_bucket`` drops a row with no date, or a bad date | ``test_a_row_with_no_date_or_a_bad_date_is_in_a_visible_bucket`` |
| P5 | the summary adds ``total`` and not the field asked | ``test_the_balance_by_age_bucket_is_right_across_3_pages`` |
| P6 | ``_walk`` has no time bound, or says complete at a bound | ``test_the_walk_stops_at_its_time_bound_with_partial`` |
| P7 | ``_walk`` ignores the row bound of the op | ``test_the_walk_stops_at_a_smaller_row_bound`` |
| P8 | the builder sends the choice word, not its value | ``test_the_filter_keys_reach_the_zoho_request`` |
| P9 | an unknown key or word goes to Zoho | ``test_an_unknown_key_or_choice_word_is_still_refused`` |
| P10 | the validator takes a projection of a secret field | ``test_the_grammar_refuses_a_bad_projection_summary_or_choice`` |
| P11 | an org template takes a projection | ``test_an_org_template_takes_no_projection_summary_or_choice`` |
| P12 | the summary answer holds rows | ``test_the_summary_answer_holds_no_row`` |
| P13 | the HTTP route gives the rows of a walk | ``test_the_rows_of_a_walk_go_only_to_rows_out`` |
| P14 | ``_walk`` keeps a page bound, or drops the row bound | ``test_the_walk_has_no_page_bound_and_stops_at_its_row_bound`` |
| P15 | ``_walk`` drops the byte bound | ``test_the_walk_stops_at_its_byte_bound_with_partial`` |
| P16 | a later page spends the member's limiter | ``test_a_walk_is_one_member_call_and_one_budget_call_a_page`` |
| P17 | a later page skips the daily budget | ``test_the_walk_stops_with_partial_before_the_budget_is_passed`` |
| P18 | a mixed currency walk is refused or summed together | ``test_a_mixed_currency_walk_gives_one_sum_for_each_currency`` |
| P19 | ``api_read`` leaves the risk registry | ``test_a_spawn_job_may_name_api_read_and_never_a_write_tool`` |
"""

from __future__ import annotations

import io
import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest

pytest.importorskip("gateway.routes.api_connections", reason="gateway not installed")

from gateway import outbound_guard
from gateway.connections.api import call, connect
from gateway.connections.api.template import (
    MAX_ANSWER_CAP,
    MAX_RAW_CAP,
    WALK_MAX_BYTES,
    WALK_MAX_ROWS,
    WALK_SECONDS,
    GroupBy,
    Operation,
    Paging,
    Projection,
    Summary,
    TemplateError,
    validate,
    validate_org,
)
from gateway.connections.api.zoho_books import ZOHO_BOOKS
from gateway.routes import api_connections as routes

from tests.unit import _api_call_fakes as f

READ = "/connections/api/zoho_books/read"
OP = ZOHO_BOOKS.op("list_invoices")
SIZE = OP.paging.size
AS_OF = date(2026, 12, 6)


def _ok(body: bytes) -> outbound_guard.Answer:
    return outbound_guard.Answer(status_code=200, body=body)


# ── A synthetic page of a large org ──────────────────────────────────────────


def _address(n: int) -> dict[str, Any]:
    return {"attention": f"Accounts Payable Desk {n}", "address": f"Plot {n}, Industrial Estate Phase 2",
            "street2": f"Near Water Tank Road, Sector {n % 40}", "city": "Coimbatore",
            "state": "Tamil Nadu", "zip": f"6410{n % 100:02d}", "country": "India",
            "phone": f"+91-422-555-{n:04d}", "fax": ""}


def invoice(n: int, *, balance: Any = "1250.50", due: Any = "2026-08-15",
            customer: int | None = None, currency: str = "INR") -> dict[str, Any]:
    """One synthetic list row of a large org: near 4 KiB of JSON."""
    cid = customer if customer is not None else n % 37
    return {
        "invoice_id": f"46000000{n:011d}", "ach_payment_initiated": False,
        "customer_name": f"Synthetic Precision Tooling Customer Number {cid:04d} Pvt Ltd",
        "customer_id": f"46000001{cid:011d}", "status": "overdue",
        "invoice_number": f"TT/2026-27/{n:06d}", "reference_number": f"PO-REF-{n:08d}",
        "date": "2026-06-01", "due_date": due, "due_days": "Overdue by 113 days",
        "currency_id": "460000000000099", "schedule_time": "", "currency_code": currency,
        "is_viewed_by_client": False, "has_attachment": True, "client_viewed_time": "",
        "total": "2500.00", "balance": balance, "created_time": "2026-06-01T10:15:00+0530",
        "last_modified_time": "2026-11-20T18:40:00+0530", "is_emailed": True,
        "reminders_sent": 3, "last_reminder_sent_date": "2026-11-01",
        "payment_expected_date": "", "last_payment_date": "2026-07-10",
        "custom_fields": [
            {"customfield_id": f"46000009{k:011d}", "label": f"Custom Field Label {k}",
             "value": f"Custom value text number {k} for row {n}", "data_type": "string",
             "show_on_pdf": True, "is_active": True, "placeholder": f"cf_custom_field_{k}"}
            for k in range(8)
        ],
        "custom_field_hash": {f"cf_custom_field_{k}": f"Custom value text number {k} for row {n}"
                              for k in range(8)},
        "billing_address": _address(n), "shipping_address": _address(n + 1),
        "documents": [{"file_name": f"signed-delivery-challan-{n}.pdf", "file_size": 204800}],
        "location_id": "460000000000777", "location_name": "Coimbatore Main Plant",
        "branch_name": "Coimbatore Main Plant",
        "salesperson_id": "460000000000555", "salesperson_name": "Regional Sales Lead South",
        "shipping_charge": "0.00", "adjustment": "0.00", "write_off_amount": "0.00",
        "exchange_rate": 1.0, "tags": [{"tag_id": "4600000000001", "tag_option_name": "Key account"}],
    }


def page(rows: list[dict[str, Any]], *, more: bool = True) -> bytes:
    return json.dumps({"code": 0, "message": "success", "invoices": rows,
                       "page_context": {"page": 1, "per_page": SIZE, "has_more_page": more}}).encode()


def _query(url: str) -> dict[str, str]:
    return dict(parse_qsl(urlsplit(url).query))


def _fixed_day(monkeypatch: Any) -> None:
    monkeypatch.setattr(routes, "_utcnow", lambda: datetime(2026, 12, 6, 9, 0, tzinfo=UTC))


# ── The projection and the page ──────────────────────────────────────────────


def test_the_raw_cap_is_under_the_guard_ceiling() -> None:
    from gateway import xlsx_export

    # The file of a walk holds each row that the walk read.
    assert WALK_MAX_ROWS == xlsx_export.MAX_EXPORT_ROWS
    assert MAX_ANSWER_CAP == outbound_guard.MAX_ANSWER_BYTES
    assert MAX_ANSWER_CAP < MAX_RAW_CAP <= outbound_guard.MAX_ANSWER_CEILING
    assert OP.projection is not None and OP.projection.raw_cap <= MAX_RAW_CAP


def test_200_projected_large_invoices_fit_the_cap() -> None:
    """Zoho's own largest page is 200. The full rows pass the cap many times
    over, and the projected rows fit it."""
    rows = [invoice(n) for n in range(200)]
    raw = page(rows)
    assert len(raw) > 10 * MAX_ANSWER_CAP, len(raw)
    projected = call.project(call.parse(raw), OP.projection)
    size = call.size_of(call.table(projected, OP.projection))
    assert size <= MAX_ANSWER_CAP, size


async def test_a_page_of_199_large_invoices_fits_the_cap(monkeypatch) -> None:
    rows = [invoice(n) for n in range(SIZE)]
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(page(rows))))
    r = await f.call(f.user(), "POST", READ, body=f.read(per_page=str(SIZE)))
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    table = data["invoices"]
    assert table["columns"] == list(OP.projection.fields)
    assert len(table["rows"]) == SIZE
    first = dict(zip(table["columns"], table["rows"][0], strict=True))
    assert first["invoice_number"] == "TT/2026-27/000000" and first["balance"] == "1250.50"
    assert "custom_fields" not in r.text and "billing_address" not in r.text
    assert data["page_context"]["has_more_page"] is True
    assert wire.caps == [MAX_RAW_CAP]


async def test_a_get_op_keeps_the_full_record(monkeypatch) -> None:
    record = {"code": 0, "invoice": invoice(7)}
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(json.dumps(record).encode())))
    r = await f.call(f.user(), "POST", READ, body=f.read("get_invoice", invoice_id="7"))
    assert r.status_code == 200, r.text
    got = r.json()["data"]["invoice"]
    assert set(got) == set(invoice(7))
    assert len(got["custom_fields"]) == 8 and got["billing_address"]["city"] == "Coimbatore"
    assert ZOHO_BOOKS.op("get_invoice").projection is None
    assert wire.caps == [None]


# ── The summary walk ─────────────────────────────────────────────────────────


def _three_pages() -> tuple[list[bytes], dict[str, Decimal], dict[str, int]]:
    """Pages of 199, 199 and 5 rows, with the expected balance and the row
    count of each bucket, worked out here and not by the code under test."""
    dues = [("2026-12-20", "not_due"), ("2026-11-20", "0_30"), ("2026-10-15", "31_60"),
            ("2026-09-20", "61_90"), ("2026-05-01", "over_90")]
    sums = {b: Decimal(0) for b in call.AGE_BUCKETS}
    counts = dict.fromkeys(call.AGE_BUCKETS, 0)
    pages, n = [], 0
    for count in (SIZE, SIZE, 5):
        rows = []
        for _ in range(count):
            due, bucket = dues[n % len(dues)]
            amount = Decimal(n % 13) + Decimal("0.25")
            rows.append(invoice(n, balance=str(amount), due=due))
            sums[bucket] += amount
            counts[bucket] += 1
            n += 1
        pages.append(page(rows, more=count == SIZE))
    return pages, sums, counts


async def test_the_balance_by_age_bucket_is_right_across_3_pages(monkeypatch) -> None:
    _fixed_day(monkeypatch)
    pages, sums, counts = _three_pages()
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=[_ok(p) for p in pages]))
    r = await f.call(f.user(), "POST", READ, body=f.read(
        status="overdue", summary={"field": "balance", "by": "customer"}))
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["pages_read"], out["rows"], out["partial"], out["stopped_by"]) == (
        3, 2 * SIZE + 5, False, None)
    assert out["as_of"] == AS_OF.isoformat() and out["age_from"] == "due_date"
    got = {b["bucket"]: (Decimal(b["sum"]), b["rows"]) for b in out["buckets"]}
    assert got == {b: (sums[b], counts[b]) for b in call.AGE_BUCKETS}
    assert Decimal(out["sum"]) == sum(sums.values())
    assert out["currency"] == "INR" and out["field"] == "balance"
    assert len(out["top"]) == 10 and out["groups"] == 37
    assert [Decimal(t["sum"]) for t in out["top"]] == sorted(
        (Decimal(t["sum"]) for t in out["top"]), reverse=True)
    queries = [_query(s.url) for s in wire.sent]
    assert [q["page"] for q in queries] == ["1", "2", "3"]
    assert all(q["per_page"] == str(SIZE) and q["status"] == "overdue" for q in queries)


async def test_the_summary_answer_holds_no_row(monkeypatch) -> None:
    _fixed_day(monkeypatch)
    pages, _, _ = _three_pages()
    f.hermetic(monkeypatch, wire=f.Wire(answer=[_ok(p) for p in pages]))
    r = await f.call(f.user(), "POST", READ, body=f.read(summary={"field": "balance", "by": "customer"}))
    assert r.status_code == 200, r.text
    assert "TT/2026-27/" not in r.text and "invoice_id" not in r.text
    assert len(r.content) < 8 * 1024


async def test_a_row_with_no_date_or_a_bad_date_is_in_a_visible_bucket(monkeypatch) -> None:
    _fixed_day(monkeypatch)
    rows = [invoice(1, balance="10", due=None), invoice(2, balance="20", due=""),
            invoice(3, balance="30", due="2026-02-30"), invoice(4, balance="40", due="06/12/2026"),
            invoice(5, balance="50", due=20261206), invoice(6, balance="not a number", due="2026-12-06")]
    del rows[0]["due_date"]
    f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(page(rows, more=False))))
    r = await f.call(f.user(), "POST", READ, body=f.read(summary={"field": "balance", "by": "branch"}))
    assert r.status_code == 200, r.text
    out = r.json()
    got = {b["bucket"]: (b["rows"], b["sum"]) for b in out["buckets"]}
    assert got["no_date"] == (2, "30")
    assert got["bad_date"] == (3, "120")
    assert got["0_30"] == (1, "0")
    assert out["rows"] == 6 and out["not_numbers"] == 1 and out["numbers"] == 5
    assert sum(b["rows"] for b in out["buckets"]) == out["rows"]
    assert out["top"][0]["name"] == "Coimbatore Main Plant"


def test_the_bucket_rule_holds_each_edge() -> None:
    cases = {AS_OF + timedelta(days=1): "not_due", AS_OF: "0_30",
             AS_OF - timedelta(days=30): "0_30", AS_OF - timedelta(days=31): "31_60",
             AS_OF - timedelta(days=60): "31_60", AS_OF - timedelta(days=61): "61_90",
             AS_OF - timedelta(days=90): "61_90", AS_OF - timedelta(days=91): "over_90"}
    for day, bucket in cases.items():
        assert call.age_bucket(day.isoformat(), AS_OF)[0] == bucket, day
    assert call.age_bucket(None, AS_OF) == ("no_date", None)
    assert call.age_bucket("2026-13-01", AS_OF) == ("bad_date", None)
    assert call.age_bucket(["2026-01-01"], AS_OF) == ("bad_date", None)


def _with_summary(monkeypatch: Any, **changes: Any) -> None:
    """Serve Zoho Books with the summary of ``list_invoices`` changed."""
    op = replace(OP, summary=replace(OP.summary, **changes))
    f.use_template(monkeypatch, replace(ZOHO_BOOKS, operations=tuple(
        op if o.name == "list_invoices" else o for o in ZOHO_BOOKS.operations)))


def _counts(raw: f.FakeRedis, namespace: str, part: str = "") -> list[int]:
    return [int(v) for k, v in raw.data.items() if namespace in k and part in k]


async def test_the_walk_has_no_page_bound_and_stops_at_its_row_bound(monkeypatch) -> None:
    """Addendum row 2: no page bound. With the default bound the walk reads
    ``WALK_MAX_ROWS // 199`` = 50 pages, far past the 10 pages of before."""
    _fixed_day(monkeypatch)
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=lambda sent: _ok(f.books_page(SIZE))))
    r = await f.call(f.user(), "POST", READ, body=f.read(summary={"field": "total", "by": "customer"}))
    assert r.status_code == 200, r.text
    out = r.json()
    assert OP.summary.max_rows == WALK_MAX_ROWS == 10_000
    assert out["pages_read"] == len(wire.sent) == WALK_MAX_ROWS // SIZE == 50
    assert out["rows"] <= WALK_MAX_ROWS
    assert out["partial"] is True and out["stopped_by"] == routes.ROW_LIMIT


async def test_the_walk_stops_at_a_smaller_row_bound(monkeypatch) -> None:
    _fixed_day(monkeypatch)
    _with_summary(monkeypatch, max_rows=3 * SIZE + 5)
    full = page([invoice(n) for n in range(SIZE)])
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=lambda sent: _ok(full)))
    r = await f.call(f.user(), "POST", READ, body=f.read(summary={"field": "balance", "by": "customer"}))
    out = r.json()
    assert out["pages_read"] == len(wire.sent) == 3 and out["rows"] == 3 * SIZE
    assert out["partial"] is True and out["stopped_by"] == routes.ROW_LIMIT


async def test_the_walk_stops_at_its_byte_bound_with_partial(monkeypatch) -> None:
    _fixed_day(monkeypatch)
    full = page([invoice(n) for n in range(SIZE)])
    # Room for page 1, then one more page at its raw cap, and no third.
    monkeypatch.setattr(routes, "WALK_MAX_BYTES", MAX_RAW_CAP + 2 * len(full) - 1)
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=lambda sent: _ok(full)))
    r = await f.call(f.user(), "POST", READ, body=f.read(summary={"field": "balance", "by": "customer"}))
    out = r.json()
    assert WALK_MAX_BYTES == 64 * 1024 * 1024
    assert out["pages_read"] == len(wire.sent) == 2
    assert out["partial"] is True and out["stopped_by"] == routes.BYTE_LIMIT


async def test_the_walk_stops_at_its_time_bound_with_partial(monkeypatch) -> None:
    _fixed_day(monkeypatch)
    clock = iter(range(0, 10_000, 61))
    monkeypatch.setattr(routes, "_monotonic", lambda: float(next(clock)))
    full = page([invoice(n) for n in range(SIZE)])
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=lambda sent: _ok(full)))
    r = await f.call(f.user(), "POST", READ, body=f.read(summary={"field": "total", "by": "salesperson"}))
    assert r.status_code == 200, r.text
    out = r.json()
    assert OP.summary.max_seconds == WALK_SECONDS == 60
    assert len(wire.sent) == 1 and out["pages_read"] == 1
    assert out["partial"] is True and out["stopped_by"] == routes.TIME_LIMIT
    assert out["sum"] == str(Decimal("2500.00") * SIZE)


async def test_a_walk_is_one_member_call_and_one_budget_call_a_page(monkeypatch) -> None:
    """Addendum row 5: twelve pages spend ONE slot of the member's limit of
    ten a minute, and twelve calls of the daily budget of the connection."""
    _fixed_day(monkeypatch)
    pages = [_ok(f.books_page(SIZE)) for _ in range(11)] + [_ok(f.books_page(3))]
    _, wire, raw = f.hermetic(monkeypatch, wire=f.Wire(answer=pages))
    r = await f.call(f.user(), "POST", READ, body=f.read(summary={"field": "total", "by": "customer"}))
    out = r.json()
    assert out["pages_read"] == len(wire.sent) == 12 and out["partial"] is False
    assert _counts(raw, "api-call", ":m:") == [1]
    assert _counts(raw, "api-budget") == [12]
    # The member still has nine calls of the minute.
    wire.answer = lambda sent: _ok(f.books_page(1))
    for _ in range(9):
        assert (await f.call(f.user(), "POST", READ, body=f.read())).status_code == 200
    assert (await f.call(f.user(), "POST", READ, body=f.read())).status_code == 429


async def test_the_walk_stops_with_partial_before_the_budget_is_passed(monkeypatch) -> None:
    from gateway.connections.api.template import Limits

    _fixed_day(monkeypatch)
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=lambda sent: _ok(f.books_page(SIZE))))
    f.use_template(monkeypatch, replace(ZOHO_BOOKS, limits=Limits(per_minute=100, per_day=8)))
    r = await f.call(f.user(), "POST", READ, body=f.read(summary={"field": "total", "by": "customer"}))
    out = r.json()
    assert call.daily_budget(replace(ZOHO_BOOKS, limits=Limits(per_minute=100, per_day=8))) == 4
    assert out["pages_read"] == len(wire.sent) == 4
    assert out["partial"] is True and out["stopped_by"] == "daily_budget"


async def test_a_429_of_zoho_on_a_later_page_stops_the_walk_with_partial(monkeypatch) -> None:
    _fixed_day(monkeypatch)
    pages = [_ok(f.books_page(SIZE)), outbound_guard.Answer(status_code=429, body=b"{}")]
    f.hermetic(monkeypatch, wire=f.Wire(answer=pages))
    r = await f.call(f.user(), "POST", READ, body=f.read(summary={"field": "total", "by": "customer"}))
    out = r.json()
    assert out["pages_read"] == 1 and out["partial"] is True
    assert out["stopped_by"] == routes.PROVIDER_LIMIT


async def test_a_mixed_currency_walk_gives_one_sum_for_each_currency(monkeypatch) -> None:
    """Addendum row 4: no 422. Each currency has its own sum, buckets and top
    list."""
    _fixed_day(monkeypatch)
    rows = [invoice(1, balance="10"), invoice(2, balance="5", currency="USD"),
            invoice(3, balance="7"), invoice(4, balance="1", currency="usd")]
    f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(page(rows, more=False))))
    r = await f.call(f.user(), "POST", READ, body=f.read(summary={"field": "balance", "by": "customer"}))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["sum"] is None and out["currency"] is None and out["buckets"] is None
    got = {c["currency"]: (c["sum"], c["rows"]) for c in out["currencies"]}
    assert got == {"INR": ("17", 2), "USD": ("5", 1), "unknown": ("1", 1)}
    inr = next(c for c in out["currencies"] if c["currency"] == "INR")
    assert {b["bucket"]: b["sum"] for b in inr["buckets"]}["over_90"] == "17"
    assert {t["currency"] for t in out["top"]} == {"INR", "USD", "unknown"}


@pytest.mark.parametrize(("body", "code"), [
    (f.read(summary={"field": "balance", "by": "customer"}, total=True), "total_or_summary"),
    (f.read(summary={"field": "customer_name", "by": "customer"}), "bad_summary"),
    (f.read(summary={"field": "balance", "by": "planet"}), "bad_summary"),
    (f.read("get_invoice", invoice_id="1", summary={"field": "balance", "by": "customer"}),
     "no_summary"),
    (f.read("list_contacts", summary={"field": "balance", "by": "customer"}), "no_summary"),
])
async def test_a_bad_summary_is_refused_before_any_request(monkeypatch, body, code) -> None:
    _, wire, _ = f.hermetic(monkeypatch)
    r = await f.call(f.user(), "POST", READ, body=body)
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == code
    assert wire.sent == []


# ── The rows of the walk and the file ────────────────────────────────────────


async def test_the_rows_of_a_walk_go_only_to_rows_out(monkeypatch) -> None:
    _fixed_day(monkeypatch)
    pages, _, counts = _three_pages()
    f.hermetic(monkeypatch, wire=f.Wire(answer=[_ok(p) for p in pages]))
    caller = routes.ChatCaller(organization_id=f.ORG_A, email=f.ADMIN,
                               has_permission=lambda _p: True)
    rows: list[dict[str, Any]] = []
    out = await routes.read_for(caller, "zoho_books", routes.chat_body(
        "list_invoices", {}, False, {"field": "balance", "by": "customer"}), rows_out=rows)
    assert len(rows) == out["rows"] == 2 * SIZE + 5
    assert set(rows[0]) == {*OP.projection.fields, *routes.FILE_AGE_COLUMNS}
    assert "TT/2026-27/" not in json.dumps(out)
    assert sum(1 for r in rows if r["age_bucket"] == "over_90") == counts["over_90"]
    built = routes.workbook(OP, rows)
    assert built.rows == len(rows)
    from openpyxl import load_workbook

    sheet = load_workbook(io.BytesIO(built.data), read_only=True).worksheets[0]
    lines = list(sheet.iter_rows(values_only=True))
    assert list(lines[0][:3]) == ["invoice_id", "invoice_number", "customer_id"]
    assert len(lines) == 1 + len(rows) + 1  # the header, the rows, the totals line


async def test_the_chat_tool_saves_the_file_through_the_doc6_store(monkeypatch) -> None:
    import importlib

    from acb_skills import documents as docs
    from orchestrator import api_tools

    write_artifact = importlib.import_module("acb_skills.write_artifact")

    rows = [{**{k: None for k in OP.projection.fields}, "balance": "5", "invoice_number": "X1",
             "days_past_due": 3, "age_bucket": "0_30"}]
    monkeypatch.setattr(write_artifact, "run_holds_tool", lambda name: False)
    refused = await api_tools._save_file("zoho_books", "list_invoices", "balance by customer",
                                         rows, {"partial": False})
    assert refused == {"made": False, "why": api_tools.FILE_NO_TOOL_TEXT}
    saved: dict[str, Any] = {}

    async def _save(stem: str, suffixes: tuple[str, ...], contents: Any, *, announce: bool) -> Any:
        saved.update(stem=stem, data=contents({})[".xlsx"], announce=announce)
        return {"files": {".xlsx": {"path": f"outputs/{stem}.xlsx", "download_url": None}}}

    monkeypatch.setattr(write_artifact, "run_holds_tool", lambda name: name == "make_document")
    monkeypatch.setattr(docs, "save_outputs", _save)
    made = await api_tools._save_file("zoho_books", "list_invoices", "balance by customer",
                                      rows, {"partial": True})
    assert made["made"] is True and made["rows"] == 1 and made["partial"] is True
    assert made["path"] == "outputs/Zoho Books list_invoices balance by customer.xlsx"
    assert saved["announce"] is True and saved["data"][:2] == b"PK"


# ── The filters ──────────────────────────────────────────────────────────────


async def test_the_filter_keys_reach_the_zoho_request(monkeypatch) -> None:
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(page([invoice(1)]))))
    args = {"due_date_before": "2026-09-07", "due_date_after": "2026-01-01",
            "due_date_start": "2026-01-02", "due_date_end": "2026-09-06",
            "status": "unpaid", "filter_by": "status_overdue"}
    r = await f.call(f.user(), "POST", READ, body=f.read(**args))
    assert r.status_code == 200, r.text
    query = _query(wire.sent[0].url)
    assert {k: query[k] for k in args} == {**args, "filter_by": "Status.OverDue"}
    assert query["organization_id"] == f.BOOKS_ORG
    for word, value in (("debit_notes", "Type.DebitNote"), ("status_unpaid", "Status.Unpaid"),
                        ("payment_expected_date", "Date.PaymentExpectedDate")):
        r = await f.call(f.user(), "POST", READ, body=f.read(filter_by=word))
        assert r.status_code == 200, r.text
        assert _query(wire.sent[-1].url)["filter_by"] == value


@pytest.mark.parametrize("args", [
    {"search_text": "acme"}, {"due_date": "2026-01-01"}, {"filter_by": "Status.OverDue"},
    {"filter_by": "status_everything"}, {"due_date_before": "2026/09/07"},
    {"response_option": "1"},
])
async def test_an_unknown_key_or_choice_word_is_still_refused(monkeypatch, args) -> None:
    _, wire, _ = f.hermetic(monkeypatch)
    r = await f.call(f.user(), "POST", READ, body=f.read(**args))
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == "bad_argument"
    assert wire.sent == []


def test_a_choice_is_part_of_the_approved_hash() -> None:
    moved = replace(ZOHO_BOOKS, operations=tuple(
        replace(op, choices=(("filter_by", (("status_overdue", "Status.Paid"),)),))
        if op.name == "list_invoices" else op for op in ZOHO_BOOKS.operations))
    assert connect.ops_hash(moved) != connect.ops_hash(ZOHO_BOOKS)
    plain = replace(OP, choices=())
    assert connect._ops_digest([plain]) == connect._ops_digest([replace(plain, title="Other.")])


async def test_describe_names_the_fields_the_summary_and_the_choices(monkeypatch) -> None:
    f.hermetic(monkeypatch)
    r = await f.call(f.user(), "GET", "/connections/api/zoho_books/ops/list_invoices")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["fields"] == list(OP.projection.fields)
    assert out["summary"] == {"fields": ["balance", "total"],
                              "by": ["customer", "branch", "location", "salesperson"],
                              "age_from": "due_date"}
    (arg,) = [a for a in out["arguments"] if a["name"] == "filter_by"]
    assert "debit_notes" in arg["choices"] and "Type.DebitNote" not in r.text
    got = await f.call(f.user(), "GET", "/connections/api/zoho_books/ops/get_invoice")
    assert "fields" not in got.json() and "summary" not in got.json()


# ── The grammar ──────────────────────────────────────────────────────────────


def _list_op(**changes: Any) -> Operation:
    base = Operation(
        name="list_rows", method="GET", path="/v1/rows", cls="A", title="List the rows.",
        query=(("page", r"[0-9]{1,4}"), ("per_page", r"[1-4]{0,1}[0-9]{1}"),
               ("kind", r"[a-z_]{1,24}")),
        paging=Paging("page", "per_page", 49),
        projection=Projection(items="rows", fields=("id", "amount", "due", "who")),
        summary=Summary(fields=("amount",), by=(GroupBy("who", "who", "who"),), age_from="due"),
        choices=(("kind", (("open", "Status.Open"),)),),
    )
    return replace(base, **changes)


def _rule(op: Operation) -> str | None:
    try:
        validate(replace(ZOHO_BOOKS, operations=(op,)), _clients())
    except TemplateError as exc:
        return exc.rule
    return None


def _clients() -> Any:
    from gateway.connections import api as api_templates

    return api_templates.CLIENT_HOSTS


@pytest.mark.parametrize(("changes", "rule"), [
    ({}, None),
    ({"secret_fields": ("who",)}, "projection"),
    ({"projection": Projection(items="rows", fields=("id", "id"))}, "projection"),
    ({"projection": Projection(items="rows", fields=())}, "projection"),
    ({"projection": Projection(items="rows.x", fields=("id",))}, "projection"),
    ({"projection": Projection(items="rows", fields=("id", "amount", "due", "who"),
                               raw_cap=MAX_RAW_CAP + 1)}, "over_cap"),
    ({"projection": None}, "summary"),
    ({"paging": None, "query": (("kind", r"[a-z_]{1,24}"),)}, "summary"),
    ({"summary": Summary(fields=("cost",), by=(GroupBy("who", "who", "who"),))}, "summary"),
    ({"summary": Summary(fields=("amount",), by=(GroupBy("who", "who", "who"),), age_from="x")},
     "summary"),
    ({"summary": Summary(fields=("amount",), by=(GroupBy("who", "who", "who"),), max_rows=WALK_MAX_ROWS + 1)},
     "over_cap"),
    ({"summary": Summary(fields=("amount",), by=(GroupBy("who", "who", "who"),), max_seconds=121)},
     "over_cap"),
    ({"choices": (("nope", (("open", "Status.Open"),)),)}, "query_choice"),
    ({"choices": (("kind", (("Open", "Status.Open"),)),)}, "query_choice"),
    ({"choices": (("kind", (("open", "Status..Open"),)),)}, "query_choice"),
    ({"choices": (("kind", (("open", "Status.Open&x=1"),)),)}, "query_choice"),
    ({"choices": (("kind", (("open", "a.b.c"),)),)}, "query_choice"),
    ({"choices": (("kind", ()),)}, "query_choice"),
])
def test_the_grammar_refuses_a_bad_projection_summary_or_choice(changes, rule) -> None:
    assert _rule(_list_op(**changes)) == rule


def test_the_projection_keeps_the_fields_of_the_total() -> None:
    from gateway.connections.api.template import Total

    assert _rule(_list_op(total=Total(items="rows", field="amount"))) is None
    assert _rule(_list_op(total=Total(items="rows", field="cost"))) == "projection"
    assert _rule(_list_op(total=Total(items="other", field="amount"))) == "projection"


def test_an_org_template_takes_no_projection_summary_or_choice() -> None:
    from gateway.connections.api.template import preset_operation

    base = f.org_template()
    plain = preset_operation("list_posts", "/posts", "List the posts.", {}, {"user_id": "number"})
    validate_org(replace(base, operations=(plain,)), _clients())
    for changes in ({"projection": Projection(items="posts", fields=("id",))},
                    {"choices": (("user_id", (("1", "Status.Open"),)),)}):
        with pytest.raises(TemplateError) as caught:
            validate_org(replace(base, operations=(replace(plain, **changes),)), _clients())
        assert caught.value.rule == "org_op"


def test_the_zoho_invoice_page_is_the_largest_that_a_closed_shape_bounds() -> None:
    """Zoho's largest page is 200, and no closed shape takes 1 to 200 only.
    199 is the largest page that a shape bounds."""
    assert SIZE == 199 and dict(OP.query)["per_page"] == r"[1]{0,1}[0-9]{1,2}"
    assert "filter_by" in dict(OP.choices)
    assert dict(dict(OP.choices)["filter_by"])["debit_notes"] == "Type.DebitNote"


# ── A sub-agent may name the API reads (addendum row 7) ─────────────────────


def test_the_api_tools_are_read_only_in_the_one_risk_registry() -> None:
    """``annotated_read_only`` reads only the registry, so a spawn job that
    named ``api_read`` was refused before. The tools take their hints from
    the same entries, so there is one source."""
    from acb_skills import subagent_contract as sc
    from acb_skills.tool_annotations import get_annotations, risk_summary_block
    from orchestrator import api_tools

    for name in api_tools.TOOL_NAMES:
        assert sc.annotated_read_only(name), name
    assert get_annotations("api_read") == {"read_only": True, "destructive": False,
                                           "idempotent": True, "open_world": True}
    world = api_tools.Binding(org="o", member="m", has=lambda _p: False)
    for tool in api_tools.build_tools(world):
        assert tool.func.__tool_risk__ == get_annotations(tool.name), tool.name
    # The risk block of each agent stays byte-identical.
    assert "api_read" not in risk_summary_block()


def test_a_spawn_job_may_name_api_read_and_never_a_write_tool() -> None:
    from acb_skills import subagent_contract as sc

    parent = {"api_read", "api_find_operations", "api_describe_operation", "api_write",
              "api_write_invoice"}
    plan = sc.parse_jobs([
        {"job": "Sum the unpaid invoices over 90 days.",
         "tools": ["api_find_operations", "api_describe_operation", "api_read"]},
        {"job": "Write an invoice.", "tools": ["api_write"]},
        {"job": "Write an invoice.", "tools": ["api_read", "api_write_invoice"]},
    ], parent_tools=parent)
    assert [j.number for j in plan.jobs] == [1]
    assert set(plan.jobs[0].tools) == {"api_read", "api_find_operations", "api_describe_operation"}
    assert len(plan.refused) == 2
    # Fail closed: a name with no entry in the registry is not read-only.
    assert not sc.annotated_read_only("api_write")


async def test_a_class_b_op_added_later_is_still_refused_by_api_read(monkeypatch) -> None:
    """``api_read`` is read-only because the read route runs class A only. A
    write op that a later slice adds is the one 404 of an unknown op, and
    nothing goes to Zoho."""
    rows, wire, _ = f.hermetic(monkeypatch)
    write = Operation(name="create_invoice", method="POST", path="/books/v3/invoices", cls="B",
                      title="Make an invoice.", always_confirm=True)
    later = f.with_op(ZOHO_BOOKS, write)
    f.use_template(monkeypatch, later)
    # A row of the first consent: a changed write asks the admin again.
    r = await f.call(f.user(), "POST", READ, body=f.read("create_invoice"))
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "operations_changed")
    # A row that approved the new template: the read route still runs class A only.
    rows.put(f.ORG_A, f.credential(template=later))
    r = await f.call(f.user(), "POST", READ, body=f.read("create_invoice"))
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "operation_not_found")
    assert wire.sent == []
