"""API-10c-P: the projection, the summary walk, the filters and the file
(task 5396, hermetic).

Spec: ``project-docs/specs/api_connections.md`` §2.16. The seam is
``gateway/connections/api/template.py`` (the grammar), ``call.py`` (the
pure steps), ``connections/api_egress.py`` (the one egress seam) and
``routes/api_connections.py`` (the walk). No real network and no real data:
each invoice is synthetic, sized as the rows of a large Zoho Books org, with
custom fields and addresses.

Mutation table. Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| P1 | ``fetch`` sizes the rows before the projection, or drops it | ``test_a_page_of_200_large_invoices_fits_the_cap`` |
| P2 | ``fetch`` reads the projected op with the 64 KiB guard cap | ``test_a_page_of_200_large_invoices_fits_the_cap`` |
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
| P14 | ``_walk`` keeps a page bound, or drops the row bound | ``test_the_walk_has_no_page_bound_and_stops_at_its_budget_share`` |
| P15 | ``_walk`` drops the byte bound | ``test_the_walk_stops_at_its_byte_bound_with_partial`` |
| P16 | a later page spends the member's limiter | ``test_a_walk_is_one_member_call_and_one_budget_call_a_page`` |
| P17 | a later page skips the daily budget | ``test_the_walk_stops_with_partial_before_the_budget_is_passed`` |
| P18 | a mixed currency walk is refused or summed together | ``test_a_mixed_currency_walk_gives_one_sum_for_each_currency`` |
| P19 | ``api_read`` takes hints that are not the registry's | ``test_the_api_tools_are_read_only_in_the_one_risk_registry`` |
| P20 | ``project`` keeps an unnamed top-level key or a nested value | ``test_the_projection_drops_each_top_level_key_and_nested_value_it_does_not_name`` |
| P21 | the file adds two currencies, or reads ``1e5`` as a number | ``test_the_file_has_one_total_line_for_each_currency_and_no_mixed_sum`` |
| P22 | a reason of a file not made calls partial sums complete | ``test_a_file_not_made_never_calls_partial_sums_complete`` |
| P23 | the page shape takes 201, or the builder drops the size check | ``test_the_invoice_page_takes_200_and_refuses_201`` |
| P24 | the API namespace keeps the Studio limits, or the Studio takes 60 | ``test_the_api_limits_are_60_and_300_and_the_studio_keeps_10_and_60`` |
| P25 | the walk passes the reserve of the org read | ``test_the_walk_stops_with_partial_before_the_budget_is_passed`` |
| P26 | an answer past 64 KiB goes whole with the spill off | ``test_an_answer_past_64_kib_needs_the_spill`` |
| P27 | the validator takes an unknown column type, or a type on a field it does not keep | ``test_the_grammar_refuses_a_bad_projection_summary_or_choice`` |
| P28 | ``_ops_digest`` hashes the projection or its types | ``test_the_column_types_leave_the_approved_hash_as_it_was`` |
| P29 | ``COLUMN_TYPES`` and ``GRAMMAR_TYPES`` drift apart | ``test_the_column_types_are_the_types_of_the_query_grammar`` |
| P30 | ``money`` goes back on ``amount`` of the customer payments | ``test_a_money_column_keeps_a_currency_field_or_is_base_currency`` |
| P31 | ``money`` goes back on ``bcy_total`` of the sales orders | ``test_a_money_column_keeps_a_currency_field_or_is_base_currency`` |
| P32 | ``money`` goes on ``amount`` of the bank transactions | ``test_a_money_column_keeps_a_currency_field_or_is_base_currency`` |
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

from acb_common.app_manifests.base import BadCall
from gateway import outbound_guard
from gateway.connections import api_egress
from gateway.connections.api import call, connect
from gateway.connections.api.template import (
    COLUMN_TYPES,
    MAX_ANSWER_CAP,
    MAX_RAW_CAP,
    MAX_WALK_SECONDS,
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


def test_the_caps_agree_with_the_guard_the_spill_and_the_file() -> None:
    """Owner limits (task 5428): the answer cap is 1 MiB raw. The raw cap of
    a projected op is at least that, under the guard's ceiling. A chat
    answer at the cap fits ONE entry of the spill store whole, so the model
    gets a preview and a handle. The file keeps the rows that the DOC-6
    writer takes, and a page ends by the guard's deadline."""
    from acb_skills import tool_result_spill as spill
    from gateway import xlsx_export
    from orchestrator import api_tools

    assert MAX_ANSWER_CAP == 1024 * 1024
    assert MAX_ANSWER_CAP <= OP.projection.raw_cap <= MAX_RAW_CAP <= outbound_guard.MAX_ANSWER_CEILING
    # A JSON answer has no more characters than bytes. The frame and the
    # keys of the tool add less than a page of the spill.
    assert MAX_ANSWER_CAP + spill.PAGE_CHARS <= spill.MAX_STORED_CHARS <= spill.MAX_OWNER_CHARS
    assert api_tools.NO_SPILL_ANSWER_CHARS == outbound_guard.MAX_ANSWER_BYTES
    assert routes.FILE_MAX_ROWS == xlsx_export.MAX_EXPORT_ROWS
    assert routes.PAGE_SECONDS_MOST == outbound_guard.TOTAL_TIMEOUT_S


def test_200_projected_large_invoices_fit_even_the_chat_cap_with_no_spill() -> None:
    """Zoho's largest page is 200. The projected rows are a tenth of the raw
    page, and they fit the 64 KiB that a chat with no spill takes."""
    from orchestrator import api_tools

    rows = [invoice(n) for n in range(200)]
    raw = page(rows)
    projected = call.project(call.parse(raw), OP.projection)
    size = call.size_of(call.table(projected, OP.projection))
    assert len(raw) > 10 * size, (len(raw), size)
    assert size <= api_tools.NO_SPILL_ANSWER_CHARS, size


async def test_a_page_of_200_large_invoices_fits_the_cap(monkeypatch) -> None:
    rows = [invoice(n) for n in range(SIZE)]
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(page(rows))))
    r = await f.call(f.user(), "POST", READ, body=f.read(per_page=str(SIZE)))
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    table = data["invoices"]
    assert table["columns"] == list(OP.projection.fields)
    assert len(table["rows"]) == SIZE == 200
    first = dict(zip(table["columns"], table["rows"][0], strict=True))
    assert first["invoice_number"] == "TT/2026-27/000000" and first["balance"] == "1250.50"
    assert "custom_fields" not in r.text and "billing_address" not in r.text
    assert set(data) == {"invoices", "page_context"}
    assert data["page_context"]["has_more_page"] is True
    assert wire.caps == [MAX_RAW_CAP]


def test_the_projection_drops_each_top_level_key_and_nested_value_it_does_not_name() -> None:
    """Review: a key that a later API version adds, and an object on a kept
    field, never ride through the projection."""
    data = {"code": 0, "message": "ok", "secret_blob": {"token": "x" * 40}, "debug": [1, 2],
            "page_context": {"page": 2, "has_more_page": False},
            "invoices": [{**invoice(1), "customer_name": {"name": "A", "token": "y" * 40},
                          "balance": [1, 2]}, "not a row"]}
    out = call.project(data, OP.projection)
    assert set(out) == {"invoices", "page_context"}
    assert out["invoices"][0]["customer_name"] is None and out["invoices"][0]["balance"] is None
    assert out["invoices"][1] == dict.fromkeys(OP.projection.fields)
    assert "token" not in json.dumps(call.table(out, OP.projection))
    bare = replace(OP.projection, keep=())
    assert set(call.project(data, bare)) == {"invoices"}


async def test_a_get_op_keeps_the_full_record(monkeypatch) -> None:
    record = {"code": 0, "invoice": invoice(7)}
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(json.dumps(record).encode())))
    r = await f.call(f.user(), "POST", READ, body=f.read("get_invoice", invoice_id="7"))
    assert r.status_code == 200, r.text
    got = r.json()["data"]["invoice"]
    assert set(got) == set(invoice(7))
    assert len(got["custom_fields"]) == 8 and got["billing_address"]["city"] == "Coimbatore"
    assert ZOHO_BOOKS.op("get_invoice").projection is None
    # Owner limits: each op reads up to its 1 MiB answer cap.
    assert wire.caps == [MAX_ANSWER_CAP]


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


def test_the_owner_bounds_of_a_walk() -> None:
    """Owner limits (task 5428): 100,000 rows or 5 minutes. The byte bound
    is sized for 100,000 raw rows of 5 KiB."""
    assert WALK_MAX_ROWS == 100_000 and OP.summary.max_rows == WALK_MAX_ROWS
    assert WALK_SECONDS == MAX_WALK_SECONDS == 300 and OP.summary.max_seconds == 300
    assert WALK_MAX_BYTES == 100_000 * 5 * 1024


async def test_the_walk_has_no_page_bound_and_stops_at_its_budget_share(monkeypatch) -> None:
    """Addendum row 2 and review P2: no page bound, and one walk spends at
    most a quarter of the daily budget (125 of 500 Zoho calls), 25,000 rows
    of 200."""
    _fixed_day(monkeypatch)
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=lambda sent: _ok(f.books_page(SIZE))))
    r = await f.call(f.user(), "POST", READ, body=f.read(summary={"field": "total", "by": "customer"}))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["pages_read"] == len(wire.sent) == api_egress.walk_budget(ZOHO_BOOKS) == 125
    assert out["rows"] == 125 * SIZE
    assert out["partial"] is True and out["stopped_by"] == routes.WALK_BUDGET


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
    assert out["pages_read"] == len(wire.sent) == 2
    assert out["partial"] is True and out["stopped_by"] == routes.BYTE_LIMIT


async def test_the_walk_stops_at_its_time_bound_with_partial(monkeypatch) -> None:
    """The walk starts no page that could end past its 300 s: 291 s gone and
    a page of up to 10 s do not fit."""
    _fixed_day(monkeypatch)
    clock = iter(range(0, 100_000, 291))
    monkeypatch.setattr(routes, "_monotonic", lambda: float(next(clock)))
    full = page([invoice(n) for n in range(SIZE)])
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=lambda sent: _ok(full)))
    r = await f.call(f.user(), "POST", READ, body=f.read(summary={"field": "total", "by": "salesperson"}))
    assert r.status_code == 200, r.text
    out = r.json()
    assert len(wire.sent) == 1 and out["pages_read"] == 1
    assert out["partial"] is True and out["stopped_by"] == routes.TIME_LIMIT
    assert out["sum"] == str(Decimal("2500.00") * SIZE)


async def test_the_chat_tool_walk_ends_before_the_tool_limit(monkeypatch) -> None:
    """The chat tool passes the tool limit of the watchdog less 40 s, so the
    watchdog never cuts a walk that is in time. ``walk_seconds`` can only
    shorten the walk."""
    from orchestrator import api_tools

    monkeypatch.setenv("COPILOT_TOOL_TIMEOUT_SECONDS", "300")
    assert api_tools.walk_seconds() == 260.0
    _fixed_day(monkeypatch)
    clock = iter(range(0, 100_000, 251))
    monkeypatch.setattr(routes, "_monotonic", lambda: float(next(clock)))
    _, _, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=lambda sent: _ok(f.books_page(SIZE))))
    caller = routes.ChatCaller(organization_id=f.ORG_A, email=f.ADMIN, has_permission=lambda _p: True)
    out = await routes.read_for(caller, "zoho_books", routes.chat_body(
        "list_invoices", {}, False, {"field": "total", "by": "customer"}),
        walk_seconds=api_tools.walk_seconds())
    assert out["pages_read"] == 1 and out["stopped_by"] == routes.TIME_LIMIT
    longer = await routes.read_for(caller, "zoho_books", routes.chat_body(
        "list_invoices", {}, False, {"field": "total", "by": "customer"}), walk_seconds=10_000)
    assert longer["stopped_by"] == routes.TIME_LIMIT  # capped at WALK_SECONDS, not 10,000


async def test_a_walk_is_one_member_call_and_one_budget_call_a_page(monkeypatch) -> None:
    """Addendum row 5: twelve pages spend ONE slot of the member's limit of
    ten a minute, and twelve calls of the daily budget of the connection."""
    _fixed_day(monkeypatch)
    pages = [_ok(f.books_page(SIZE)) for _ in range(11)] + [_ok(f.books_page(3))]
    _, wire, raw = f.hermetic(monkeypatch, wire=f.Wire(answer=pages))
    r = await f.call(f.user(), "POST", READ, body=f.read(summary={"field": "total", "by": "customer"}))
    out = r.json()
    assert out["pages_read"] == len(wire.sent) == 12 and out["partial"] is False
    assert _counts(raw, ":api-call:", ":m:") == [1]
    assert _counts(raw, ":api-budget:") == [12]
    assert _counts(raw, ":api-budget-member:") == [12]
    # The member still has 59 calls of the minute (owner limit: 60).
    wire.answer = lambda sent: _ok(f.books_page(1))
    for _ in range(api_egress.API_MEMBER_CALLS_PER_MINUTE - 1):
        assert (await f.call(f.user(), "POST", READ, body=f.read())).status_code == 200
    assert (await f.call(f.user(), "POST", READ, body=f.read())).status_code == 429


async def test_the_walk_stops_with_partial_before_the_budget_is_passed(monkeypatch) -> None:
    """A budget of 20 a day: the members spend at most 15, and two other
    members spent 14. The walk reads one page and stops on ``daily_budget``,
    so the reserve of the nightly org read stays."""
    from gateway.connections.api.template import Limits

    _fixed_day(monkeypatch)
    _, wire, raw = f.hermetic(monkeypatch, wire=f.Wire(answer=lambda sent: _ok(f.books_page(SIZE))))
    small = replace(ZOHO_BOOKS, limits=Limits(per_minute=100, per_day=40))
    f.use_template(monkeypatch, small)
    assert (api_egress.members_budget(small), api_egress.member_budget(small),
            api_egress.walk_budget(small)) == (15, 10, 5)
    for other in ("two@api3.test", "three@api3.test"):
        for _ in range(7):
            r = await f.call(f.user(email=other), "POST", READ, body=f.read())
            assert r.status_code == 200, r.text
    wire.sent.clear()
    r = await f.call(f.user(), "POST", READ, body=f.read(summary={"field": "total", "by": "customer"}))
    out = r.json()
    assert out["pages_read"] == len(wire.sent) == 1
    assert out["partial"] is True and out["stopped_by"] == "daily_budget"
    # Fix round 2: the refused page gave its count back, so the counter of
    # the connection stays at the cap of the members (15), and the reserve
    # of the org read is whole.
    (key,) = [k for k in raw.data if ":api-budget:" in k]
    assert int(raw.data[key]) == api_egress.members_budget(small) == 15


async def test_the_api_limits_are_60_and_300_and_the_studio_keeps_10_and_60(monkeypatch) -> None:
    """Owner limits (task 5428): only the API namespace takes 60 and 300."""
    from gateway.connections import mcp_tools

    seen: list[dict[str, Any]] = []
    real = mcp_tools._spend

    async def _spy(org: str, member: str, **kw: Any) -> None:
        seen.append(kw)
        await real(org, member, **kw)

    f.hermetic(monkeypatch)
    monkeypatch.setattr(mcp_tools, "_spend", _spy)
    assert (await f.call(f.user(), "POST", READ, body=f.read())).status_code == 200
    assert seen == [{"namespace": "api-call", "member_cap": 60, "org_cap": 300}]
    assert (api_egress.API_MEMBER_CALLS_PER_MINUTE, api_egress.API_ORG_CALLS_PER_MINUTE) == (60, 300)
    assert (mcp_tools.MEMBER_CALLS_PER_WINDOW, mcp_tools.ORG_CALLS_PER_WINDOW) == (10, 60)


async def test_the_org_window_of_the_api_takes_300(monkeypatch) -> None:
    from acb_common import tenant_redis
    from gateway.connections import mcp_tools

    f.hermetic(monkeypatch)
    with tenant_redis.organization_scope(f.ORG_A):
        for n in range(300):
            await mcp_tools._spend(f.ORG_A, f"m{n % 6}@api3.test", namespace="api-call",
                                   member_cap=60, org_cap=300)
        with pytest.raises(mcp_tools.LiveLimited):
            await mcp_tools._spend(f.ORG_A, "m9@api3.test", namespace="api-call",
                                   member_cap=60, org_cap=300)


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
    assert refused == {"made": False,
                       "why": api_tools.FILE_NO_TOOL_TEXT + api_tools.SUMS_COMPLETE}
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


# API-10c-2 takes ``search_text`` and ``due_date`` on the invoices, so the
# unknown keys are ``item_name`` and ``created_date``: keys of invoices.yml
# that the template does not take (a change on purpose).
@pytest.mark.parametrize("args", [
    {"item_name": "acme"}, {"created_date": "2026-01-01"}, {"filter_by": "Status.OverDue"},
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
    ({"summary": Summary(fields=("amount",), by=(GroupBy("who", "who", "who"),), max_seconds=301)},
     "over_cap"),
    ({"choices": (("nope", (("open", "Status.Open"),)),)}, "query_choice"),
    ({"choices": (("kind", (("Open", "Status.Open"),)),)}, "query_choice"),
    ({"choices": (("kind", (("open", "Status..Open"),)),)}, "query_choice"),
    ({"choices": (("kind", (("open", "Status.Open&x=1"),)),)}, "query_choice"),
    ({"choices": (("kind", (("open", "a.b.c"),)),)}, "query_choice"),
    ({"choices": (("kind", ()),)}, "query_choice"),
    # DATA-3a: the column types of a projection.
    ({"projection": Projection(items="rows", fields=("id", "amount", "due", "who"),
                               types=(("amount", "money"), ("due", "date")))}, None),
    ({"projection": Projection(items="rows", fields=("id", "amount", "due", "who"),
                               types=(("amount", "currency"),))}, "projection"),
    ({"projection": Projection(items="rows", fields=("id", "amount", "due", "who"),
                               types=(("cost", "money"),))}, "projection"),
    ({"projection": Projection(items="rows", fields=("id", "amount", "due", "who"),
                               types=(("due", "date"), ("due", "text")))}, "projection"),
    ({"projection": Projection(items="rows", fields=("id", "amount", "due", "who"),
                               types=(("due",),))}, "projection"),
])
def test_the_grammar_refuses_a_bad_projection_summary_or_choice(changes, rule) -> None:
    assert _rule(_list_op(**changes)) == rule


def test_the_column_types_are_the_types_of_the_query_grammar() -> None:
    """The closed list of ``Projection.types`` (DATA-3a) is the key list of
    the dataset grammar. The template module is pure and holds its own copy,
    so this test keeps the two lists equal."""
    from gateway.datasets.query import GRAMMAR_TYPES

    assert len(COLUMN_TYPES) == len(set(COLUMN_TYPES))
    assert set(COLUMN_TYPES) == set(GRAMMAR_TYPES)


def test_the_column_types_leave_the_approved_hash_as_it_was() -> None:
    """The types of DATA-3a are not part of ``connect.ops_hash``: the hash of
    the template equals the hash of a copy with no type. So a connected org
    needs no new approval for a type."""
    assert any(op.projection is not None and op.projection.types
               for op in ZOHO_BOOKS.operations)
    untyped = replace(ZOHO_BOOKS, operations=tuple(
        replace(op, projection=replace(op.projection, types=()))
        if op.projection is not None else op for op in ZOHO_BOOKS.operations))
    assert connect.ops_hash(ZOHO_BOOKS) == connect.ops_hash(untyped)


#: Fields that stay untyped on purpose, though their row keeps
#: ``currency_code``. A sum of them misleads: a bank transaction amount adds
#: debits and credits, and a recurring expense total adds cycles.
UNTYPED_MONEY = (("list_bank_transactions", "amount"), ("list_recurring_expenses", "total"))


def test_a_money_column_keeps_a_currency_field_or_is_base_currency() -> None:
    """A ``money`` column that is not ``bcy_*`` needs a currency field of
    ``xlsx_export.CURRENCY_KEYS`` in its row, so a query can group by
    currency and the file total refuses a mix. A ``bcy_*`` money column is
    allowed only where the row keeps no currency field, because the file
    labels a money column with the currency of the row (DATA-3a review).
    The test reads the columns that the fetch writes, so the summary rule is
    in it too."""
    from gateway import xlsx_export
    from gateway.datasets.fetch import columns_of

    bad = []
    for op in ZOHO_BOOKS.operations:
        if op.projection is None:
            continue
        has_currency = bool(set(xlsx_export.CURRENCY_KEYS) & set(op.projection.fields))
        for column in columns_of(op):
            if column["type"] != "money":
                continue
            base = column["name"].startswith("bcy_")
            if base == has_currency:
                bad.append(f"{op.name}.{column['name']}")
    assert bad == []
    for name, field in UNTYPED_MONEY:
        op = ZOHO_BOOKS.op(name)
        assert field in op.projection.fields
        assert field not in dict(op.projection.types), f"{name}.{field}"
        assert {c["name"]: c["type"] for c in columns_of(op)}[field] == "text"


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


def test_the_invoice_page_takes_200_and_refuses_201() -> None:
    """Owner limits (task 5428): the page is Zoho's largest, 200. The shape
    bounds the digits (no leading zero, 3 digits), and the one builder
    refuses each value above 200 before any request."""
    from gateway.connections.api.template import _size_digits_held, build, shape_most_chars

    assert SIZE == 200 and dict(OP.query)["per_page"] == r"[1-9]{1}[0-9]{0,2}"
    assert build(ZOHO_BOOKS, "list_invoices", {"per_page": 200}).query == (("per_page", "200"),)
    for value in (201, "201", "999", 0, "0"):
        with pytest.raises(BadCall) as caught:
            build(ZOHO_BOOKS, "list_invoices", {"per_page": value})
        assert caught.value.why in ("size", "shape"), value
    for value in ("0200", "1000", "20a"):
        with pytest.raises(BadCall):
            build(ZOHO_BOOKS, "list_invoices", {"per_page": value})
    assert shape_most_chars(r"[1-9]{1}[0-9]{0,2}") == 3
    assert _size_digits_held(r"[1-9]{1}[0-9]{0,2}", 200)
    # A shape with more digits, or a leading zero, is still refused.
    assert not _size_digits_held(r"[1-9]{1}[0-9]{0,3}", 200)
    assert not _size_digits_held(r"[0-9]{1,3}", 200)
    assert _rule(_list_op(query=(("page", r"[0-9]{1,4}"), ("per_page", r"[1-9]{1}[0-9]{0,3}"),
                                 ("kind", r"[a-z_]{1,24}")),
                          paging=Paging("page", "per_page", 200))) == "page"
    assert "filter_by" in dict(OP.choices)
    assert dict(dict(OP.choices)["filter_by"])["debit_notes"] == "Type.DebitNote"


# ── The risk hints and the class rule (addendum row 7, delivered by API-10c-S) ───────


def test_the_api_tools_are_read_only_in_the_one_risk_registry() -> None:
    """The tools take their hints from the one registry. Row 7 (a sub-agent
    holds the API reads) is delivered by API-10c-S (task 5435, §2.16 and
    §4.0): a spawn job may name them, and the worker run attaches them."""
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


# ── Fix round 1: the file, the texts and the currency (task 5396) ──────────


def _sheet_lines(built: Any) -> list[tuple[Any, ...]]:
    from openpyxl import load_workbook

    sheet = load_workbook(io.BytesIO(built.data), read_only=True).worksheets[0]
    return list(sheet.iter_rows(values_only=True))


def test_the_file_has_one_total_line_for_each_currency_and_no_mixed_sum() -> None:
    """Review P1: no line of the file adds two currencies. ``1e5`` is no
    number in the file, as in the summary (``plain_number``)."""
    rows = [{**invoice(1, balance="10"), "days_past_due": 5, "age_bucket": "0_30"},
            {**invoice(2, balance="5", currency="USD"), "days_past_due": 5, "age_bucket": "0_30"},
            {**invoice(3, balance="1e5"), "days_past_due": 5, "age_bucket": "0_30"},
            {**invoice(4, balance="7"), "days_past_due": 5, "age_bucket": "0_30"}]
    projected = [{**{k: r.get(k) for k in OP.projection.fields},
                  "days_past_due": r["days_past_due"], "age_bucket": r["age_bucket"]} for r in rows]
    lines = _sheet_lines(routes.workbook(OP, projected))
    head = list(lines[0])
    balance, code = head.index("balance"), head.index("currency_code")
    totals = [line for line in lines[1:] if line[0] and str(line[0]).endswith(("row", "rows"))]
    got = {str(line[0]).split(":")[0]: line[balance] for line in totals}
    assert got == {"INR": 17, "USD": 5}
    assert not any(line[balance] == 22 or line[balance] == 100022 for line in lines[1:])
    cells = [line[balance] for line in lines[1:] if line[code] == "INR"]
    assert "1e5" + routes.NOT_A_NUMBER in cells
    days = head.index("days_past_due")
    assert all(line[days] in (5, None) for line in lines[1:])  # no line adds days


def test_the_file_of_one_currency_still_has_its_total_line() -> None:
    rows = [{**{k: invoice(n, balance=str(n)).get(k) for k in OP.projection.fields},
             "days_past_due": 1, "age_bucket": "0_30"} for n in (1, 2, 3)]
    lines = _sheet_lines(routes.workbook(OP, rows))
    balance = list(lines[0]).index("balance")
    assert lines[-1][balance] == 6


async def test_the_file_keeps_at_most_its_row_cap_and_says_so(monkeypatch) -> None:
    _fixed_day(monkeypatch)
    monkeypatch.setattr(routes, "FILE_MAX_ROWS", 250)
    pages, _, _ = _three_pages()
    f.hermetic(monkeypatch, wire=f.Wire(answer=[_ok(p) for p in pages]))
    caller = routes.ChatCaller(organization_id=f.ORG_A, email=f.ADMIN,
                               has_permission=lambda _p: True)
    rows: list[dict[str, Any]] = []
    out = await routes.read_for(caller, "zoho_books", routes.chat_body(
        "list_invoices", {}, False, {"field": "balance", "by": "customer"}), rows_out=rows)
    assert len(rows) == out["file_rows"] == 250 and out["rows"] == 2 * SIZE + 5
    assert out["file_complete"] is False and out["partial"] is False


@pytest.mark.parametrize("case", ["no_tool", "whatsapp", "no_op", "raises", "save_error"])
@pytest.mark.parametrize("partial", [False, True])
async def test_a_file_not_made_never_calls_partial_sums_complete(monkeypatch, case,
                                                                 partial) -> None:
    """Review P1: each reason of a file that was not made reads ``partial``."""
    import importlib

    from acb_skills import documents as docs
    from orchestrator import api_tools

    write_artifact = importlib.import_module("acb_skills.write_artifact")
    whatsapp = importlib.import_module("acb_skills.whatsapp_ui")
    monkeypatch.setattr(write_artifact, "run_holds_tool", lambda name: case != "no_tool")
    monkeypatch.setattr(whatsapp, "current_run", lambda: object() if case == "whatsapp" else None)
    if case == "raises":
        def _boom(op: Any, rows: Any) -> Any:
            raise RuntimeError("boom")

        monkeypatch.setattr(routes, "workbook", _boom)
    if case == "save_error":
        async def _save(*a: Any, **k: Any) -> Any:
            return {"error": "quota"}

        monkeypatch.setattr(docs, "save_outputs", _save)
    op_name = "get_invoice" if case == "no_op" else "list_invoices"
    out = {"partial": partial, "stopped_by": "walk_budget" if partial else None}
    made = await api_tools._save_file("zoho_books", op_name, "balance by customer", [], out)
    assert made["made"] is False
    if partial:
        assert "complete" not in made["why"] and "partial" in made["why"]
        assert "walk_budget" in made["why"]
    else:
        assert made["why"].endswith(api_tools.SUMS_COMPLETE)


async def test_a_file_of_the_first_rows_says_so(monkeypatch) -> None:
    import importlib

    from acb_skills import documents as docs
    from orchestrator import api_tools

    write_artifact = importlib.import_module("acb_skills.write_artifact")
    monkeypatch.setattr(write_artifact, "run_holds_tool", lambda name: True)

    async def _save(stem: str, suffixes: Any, contents: Any, *, announce: bool) -> Any:
        return {"files": {".xlsx": {"path": f"outputs/{stem}.xlsx"}}}

    monkeypatch.setattr(docs, "save_outputs", _save)
    rows = [{**dict.fromkeys(OP.projection.fields), "balance": "1", "days_past_due": 1,
             "age_bucket": "0_30"}]
    made = await api_tools._save_file("zoho_books", "list_invoices", "x", rows,
                                      {"partial": False, "file_complete": False})
    assert made["note"].startswith(api_tools.FILE_FIRST_ROWS.format(rows=1))


def test_the_texts_of_the_walk_and_the_currency_agree() -> None:
    """Review: a walk names no page argument, and ``unknown`` is null at the
    top of both the total and the summary."""
    from fastapi import HTTPException
    from gateway.connections.api.template import Total
    from orchestrator import api_tools

    text = api_tools.refusal_text(HTTPException(422, {"code": routes.WALK_TOO_LARGE}))
    assert "narrower filter" in text and "page" not in text.split(".")[1]
    assert not hasattr(api_tools, "MIXED_TEXT")
    adder = call.Adder(Total(items="invoices", field="total", currency="currency_code"))
    adder.add_page({"invoices": [{"total": 1, "currency_code": "??"}]})
    summ = call.Summarizer(summary=OP.summary, items="invoices", amount="balance",
                           group=OP.summary.by[0], as_of=AS_OF)
    summ.add_page({"invoices": [{"balance": 1, "currency_code": "??", "due_date": None}]})
    total_out = adder.answer(incomplete=False, stopped_by=None)
    summary_out = summ.answer(partial=False, stopped_by=None)
    assert total_out["currency"] is None and summary_out["currency"] is None
    assert total_out["currencies"][0]["currency"] == summary_out["currencies"][0]["currency"] == "unknown"


def test_an_answer_past_64_kib_needs_the_spill(monkeypatch) -> None:
    """With ``TOOL_RESULT_SPILL`` on, a 1 MiB answer reaches the model as a
    preview and a handle. With it off, the tool keeps the older 64 KiB cap."""
    from orchestrator import api_tools

    big = "x" * (api_tools.NO_SPILL_ANSWER_CHARS + 1)
    assert api_tools.fit_answer(big, spill=True) == big
    assert api_tools.fit_answer(big, spill=False) == api_tools.NO_SPILL_TOO_LARGE_TEXT
    assert api_tools.fit_answer("small", spill=False) == "small"
