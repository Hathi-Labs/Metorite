"""API-3: the limits of an API call, hermetic (task 3789, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.3 (steps 4 and 8, the
total) and §2.3a (decisions c, d and f). The routes are
``gateway/routes/api_connections.py``, and the pure steps are
``gateway/connections/api/call.py``.

Mutation table. Each row names a mutation and the test that it breaks.

| # | Mutation | Test that fails |
|---|---|---|
| L1 | ``_spend_limiter`` passes no namespace (the Studio counters) | ``test_the_api_counters_are_apart_from_the_studio_live_read`` |
| L2 | the 429 drops ``Retry-After`` | ``test_over_the_member_limit_is_429_with_retry_after`` |
| L3 | the budget check is ``>=`` one too late, or skipped | ``test_the_daily_budget_stops_a_loop`` |
| L4 | the budget uses INCR then EXPIRE, not one MULTI block | ``test_the_budget_is_one_multi_block_with_an_end`` |
| L5 | a Redis fault lets the call go | ``test_redis_down_fails_closed`` |
| L6 | ``_fetch`` ignores ``Answer.cut`` | ``test_a_cut_answer_is_refused_with_the_page_argument`` |
| L7 | ``_read_capped`` never sets ``cut`` | ``test_the_guard_marks_a_cut_answer`` |
| L8 | the total loop has no row bound (API-10c-P) | ``test_the_total_stops_at_the_row_bound_and_says_incomplete`` |
| L8b | a walk spends past its share of the budget | ``test_the_walk_share_of_the_daily_budget_stops_the_total`` |
| L9 | an incomplete total gives ``total`` | ``test_a_spent_budget_stops_the_total_and_gives_no_figure`` |
| L10 | ``plain_number`` drops the finite check or the exponent bound | ``test_the_total_adds_plain_numbers_only`` |
| L11 | ``Adder.add_page`` adds with ``+=`` in the default context | ``test_a_sum_that_cannot_stay_exact_is_refused`` |
| L12 | ``_total`` drops the answer cap of the total | ``test_the_total_answer_has_the_answer_cap`` |
| L13 | the read route drops ``except Exception`` (status 0 in the log) | ``test_an_unexpected_fault_logs_status_500_never_0`` |
| L14 | ``plain_number`` drops the exponent bound | ``test_a_huge_exponent_counts_as_not_a_number_and_never_raises`` |
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from urllib.parse import parse_qsl, urlsplit

import pytest

pytest.importorskip("gateway.routes.api_connections", reason="gateway not installed")

from gateway import outbound_guard
from gateway.connections import api as api_templates
from gateway.connections import api_egress, mcp_tools
from gateway.connections.api import call
from gateway.connections.api.template import WALK_MAX_ROWS, Limits
from gateway.connections.api.zoho_books import ZOHO_BOOKS
from gateway.routes import api_connections as routes

from tests.unit import _api_call_fakes as f

READ = "/connections/api/zoho_books/read"
SIZE = ZOHO_BOOKS.op("list_invoices").paging.size


def _ok(body: bytes) -> outbound_guard.Answer:
    return outbound_guard.Answer(status_code=200, body=body)


# ── The limiter ──────────────────────────────────────────────────────────────


async def test_over_the_member_limit_is_429_with_retry_after(monkeypatch) -> None:
    """API-10c-P (owner task 5428): the API namespace takes 60 calls of a
    member a minute. The Studio live read keeps 10."""
    _, wire, _ = f.hermetic(monkeypatch)
    assert api_egress.API_MEMBER_CALLS_PER_MINUTE == 60
    assert mcp_tools.MEMBER_CALLS_PER_WINDOW == 10
    for _ in range(api_egress.API_MEMBER_CALLS_PER_MINUTE):
        r = await f.call(f.user(), "POST", READ, body=f.read())
        assert r.status_code == 200, r.text
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert r.status_code == 429, r.text
    assert r.json()["detail"]["code"] == "rate_limit"
    assert int(r.headers["Retry-After"]) >= 1
    assert len(wire.sent) == api_egress.API_MEMBER_CALLS_PER_MINUTE


async def test_the_api_counters_are_apart_from_the_studio_live_read(monkeypatch) -> None:
    _, wire, raw = f.hermetic(monkeypatch)
    from acb_common import tenant_redis

    with tenant_redis.organization_scope(f.ORG_A):
        for _ in range(mcp_tools.MEMBER_CALLS_PER_WINDOW):
            await mcp_tools._spend(f.ORG_A, f.ADMIN)
        with pytest.raises(mcp_tools.LiveLimited):
            await mcp_tools._spend(f.ORG_A, f.ADMIN)
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert r.status_code == 200, r.text
    api_member = [k for k in raw.data if f":{routes.API_NAMESPACE}:rate:m:" in k]
    live_member = [k for k in raw.data if f":{mcp_tools.LIVE_NAMESPACE}:rate:m:" in k]
    assert len(api_member) == 1 and int(raw.data[api_member[0]]) == 1
    assert len(live_member) == 1 and int(raw.data[live_member[0]]) == 11
    assert len(wire.sent) == 1


async def test_find_and_describe_spend_one_limiter_call_and_no_budget(monkeypatch) -> None:
    _, wire, raw = f.hermetic(monkeypatch)
    for path in ("/connections/api/zoho_books/ops",
                 "/connections/api/zoho_books/ops/list_invoices"):
        r = await f.call(f.user(), "GET", path)
        assert r.status_code == 200, r.text
    member = [k for k in raw.data if f":{routes.API_NAMESPACE}:rate:m:" in k]
    assert len(member) == 1 and int(raw.data[member[0]]) == 2
    assert not [k for k in raw.data if routes.BUDGET_NAMESPACE in k]
    assert wire.sent == []


# ── The daily budget ─────────────────────────────────────────────────────────


def test_the_budget_is_half_the_daily_cap_or_the_default() -> None:
    # Zoho names a careful daily cap of 1000, so its budget is 500. The
    # default is half of the same guess (§2.3a c).
    assert ZOHO_BOOKS.limits.per_day == 1000
    assert call.daily_budget(ZOHO_BOOKS) == call.DEFAULT_DAILY_BUDGET == 500
    capped = replace(ZOHO_BOOKS, limits=Limits(per_minute=100, per_day=2000))
    assert call.daily_budget(capped) == 1000
    assert call.daily_budget(replace(ZOHO_BOOKS, limits=Limits(per_minute=100))) == 500
    assert call.daily_budget(replace(ZOHO_BOOKS, limits=Limits(per_minute=1, per_day=1))) == 1


async def test_the_daily_budget_stops_a_loop(monkeypatch) -> None:
    """API-10c-P (review P2): a budget of 4 a day gives a member 2 calls
    (``member_budget``), and the members 3 in all. The last call is the
    reserve of the nightly org read (``daily_budget``)."""
    _, wire, _ = f.hermetic(monkeypatch)
    small = replace(ZOHO_BOOKS, limits=Limits(per_minute=100, per_day=8))
    f.use_template(monkeypatch, small)
    assert (api_egress.member_budget(small), api_egress.members_budget(small)) == (2, 3)
    for _ in range(2):
        assert (await f.call(f.user(), "POST", READ, body=f.read())).status_code == 200
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert r.status_code == 429, r.text
    assert r.json()["detail"]["code"] == "member_budget"
    other = f.user(email="admin2@api3.test")
    assert (await f.call(other, "POST", READ, body=f.read())).status_code == 200
    r = await f.call(other, "POST", READ, body=f.read())
    assert r.status_code == 429, r.text
    assert r.json()["detail"]["code"] == "daily_budget"
    assert 1 <= int(r.headers["Retry-After"]) <= 86400
    assert len(wire.sent) == 3


async def test_the_budget_is_one_multi_block_with_an_end(monkeypatch) -> None:
    _, _, raw = f.hermetic(monkeypatch)
    now = datetime(2026, 11, 19, 23, 0, tzinfo=UTC)
    monkeypatch.setattr(routes, "_utcnow", lambda: now)
    assert (await f.call(f.user(), "POST", READ, body=f.read())).status_code == 200
    # API-10c-P: the member's share, then the connection, each one MULTI.
    assert raw.multi == [(True, ["incr", "expireat"]), (True, ["incr", "expireat"])]
    (key,) = [k for k in raw.data if f":{routes.BUDGET_NAMESPACE}:" in k]
    assert key.endswith(":2026-11-19")
    assert raw.ends[key] == int(datetime(2026, 11, 20, 1, 0, tzinfo=UTC).timestamp())
    day, _, left = call.utc_day(now)
    assert (day, left) == ("2026-11-19", 3600)


@pytest.mark.parametrize("where", ["limiter", "budget"])
async def test_redis_down_fails_closed(monkeypatch, where) -> None:
    _, wire, raw = f.hermetic(monkeypatch)
    if where == "limiter":
        raw.down = True
    else:
        from acb_common.tenant_redis import TenantRedis

        down = f.FakeRedis(down=True)
        monkeypatch.setattr(routes, "_redis", lambda: TenantRedis(down))
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert r.status_code == 503, r.text
    assert r.json()["detail"]["code"] == f"{where}_unavailable"
    assert wire.sent == []


# ── The cut answer and the cap ───────────────────────────────────────────────


async def test_the_guard_marks_a_cut_answer(monkeypatch) -> None:
    cap = outbound_guard.MAX_ANSWER_BYTES
    for size, cut in ((cap - 1, False), (cap, True), (cap + 1, True), (10, False)):
        f.mock_wire(monkeypatch, lambda req, n=size: f.streamed(b"x" * n))
        answer = await outbound_guard.request_https("GET", "https://www.zohoapis.in/x")
        assert (answer.cut, len(answer.body)) == (cut, min(size, cap)), size


async def test_a_cut_answer_is_refused_with_the_page_argument(monkeypatch) -> None:
    """API-10c-P: the guard reads up to the raw cap of the op, so the cut
    answer passes that cap (``api_egress.raw_read_cap``)."""
    f.hermetic(monkeypatch)
    cap = api_egress.raw_read_cap(ZOHO_BOOKS.op("list_invoices"))
    big = f.books_page(1, extra={"pad": "x" * (cap + 10)})
    f.mock_wire(monkeypatch, lambda req: f.streamed(big))
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == {"code": "answer_too_large", "page_argument": "per_page"}


async def test_an_answer_over_the_row_cap_is_refused(monkeypatch) -> None:
    f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(f.books_page(20))))
    small = replace(ZOHO_BOOKS, operations=tuple(
        replace(op, answer_cap=200) for op in ZOHO_BOOKS.operations))
    monkeypatch.setattr(api_templates, "template", lambda name: small if name == "zoho_books" else None)
    r = await f.call(f.user(), "POST", READ, body=f.read())
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == "answer_too_large"


# ── The gateway total ────────────────────────────────────────────────────────


async def test_the_total_adds_the_pages_and_stops_at_a_short_page(monkeypatch) -> None:
    pages = [_ok(f.books_page(SIZE, amount="10.10")), _ok(f.books_page(SIZE, amount=0.2)),
             _ok(f.books_page(3, amount=1))]
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=pages))
    r = await f.call(f.user(), "POST", READ, body=f.read(total=True, status="paid"))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["total"] == format(SIZE * Decimal("10.10") + SIZE * Decimal("0.2") + 3, "f")
    assert (out["pages_read"], out["records"], out["numbers"], out["not_numbers"]) == (3, 2 * SIZE + 3, 2 * SIZE + 3, 0)
    assert out["incomplete"] is False and out["stopped_by"] is None
    assert out["currency"] == "INR" and out["partial_total"] is None
    queries = [dict(parse_qsl(urlsplit(s.url).query)) for s in wire.sent]
    assert [q["page"] for q in queries] == ["1", "2", "3"]
    assert all(q["per_page"] == str(SIZE) and q["status"] == "paid" for q in queries)


def _with_total(monkeypatch, **changes) -> None:
    op = ZOHO_BOOKS.op("list_invoices")
    op = replace(op, total=replace(op.total, **changes))
    f.use_template(monkeypatch, replace(ZOHO_BOOKS, operations=tuple(
        op if o.name == "list_invoices" else o for o in ZOHO_BOOKS.operations)))


async def test_the_total_stops_at_the_row_bound_and_says_incomplete(monkeypatch) -> None:
    """API-10c-P: the walk has no page bound. It stops when the next full page
    would pass the row bound of the total."""
    _with_total(monkeypatch, max_rows=3 * SIZE + 5)
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=lambda sent: _ok(f.books_page(SIZE))))
    r = await f.call(f.user(), "POST", READ, body=f.read(total=True))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["pages_read"] == 3 == len(wire.sent) and out["records"] == 3 * SIZE
    assert out["incomplete"] is True and out["stopped_by"] == routes.ROW_LIMIT
    assert out["total"] is None and out["partial_total"] == str(3 * SIZE * 10)
    assert WALK_MAX_ROWS == 100_000


async def test_the_walk_share_of_the_daily_budget_stops_the_total(monkeypatch) -> None:
    """API-10c-P (review P2): one walk spends at most a quarter of the daily
    budget: 125 of the 500 Zoho calls."""
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=lambda sent: _ok(f.books_page(SIZE))))
    r = await f.call(f.user(), "POST", READ, body=f.read(total=True))
    out = r.json()
    assert api_egress.walk_budget(ZOHO_BOOKS) == 125
    assert out["pages_read"] == len(wire.sent) == 125
    assert out["incomplete"] is True and out["stopped_by"] == routes.WALK_BUDGET


async def test_a_spent_budget_stops_the_total_and_gives_no_figure(monkeypatch) -> None:
    """The member's own share of the day stops a walk too: a budget of 20
    gives a member 10 calls, and 8 are gone."""
    f.hermetic(monkeypatch, wire=f.Wire(answer=lambda sent: _ok(f.books_page(SIZE))))
    f.use_template(monkeypatch, replace(ZOHO_BOOKS, limits=Limits(per_minute=100, per_day=40)))
    for _ in range(8):
        assert (await f.call(f.user(), "POST", READ, body=f.read())).status_code == 200
    r = await f.call(f.user(), "POST", READ, body=f.read(total=True))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["incomplete"] is True and out["stopped_by"] == "member_budget"
    assert out["pages_read"] == 2 and out["total"] is None and out["partial_total"] == str(2 * SIZE * 10)


async def test_a_mixed_currency_total_gives_one_sum_for_each_currency(monkeypatch) -> None:
    """API-10c-P: no 422. Each currency has its own sum, and there is no one
    total."""
    pages = [_ok(f.books_page(SIZE, currency="INR")), _ok(f.books_page(2, currency="USD"))]
    f.hermetic(monkeypatch, wire=f.Wire(answer=pages))
    r = await f.call(f.user(), "POST", READ, body=f.read(total=True))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["total"] is None and out["currency"] is None and out["mixed_currency"] is True
    assert out["currencies"] == [{"currency": "INR", "sum": str(SIZE * 10), "records": SIZE},
                                 {"currency": "USD", "sum": "20", "records": 2}]


async def test_a_total_on_an_op_with_no_mark_is_refused(monkeypatch) -> None:
    _, wire, _ = f.hermetic(monkeypatch)
    r = await f.call(f.user(), "POST", READ, body=f.read("get_invoice", invoice_id="1", total=True))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_total"
    assert wire.sent == []


@pytest.mark.parametrize(("value", "number"), [
    (7, "7"), ("12.50", "12.50"), ("-3", "-3"), ("0", "0"), ("0.5", "0.5"),
    ("1,000", None), ("1e3", None), ("NaN", None), ("Infinity", None), (" 5", None),
    ("007", None), ("5 m", None), (True, None), (None, None), ([1], None), ("", None),
    (chr(0x661), None), ("+5", None),
    (Decimal("NaN"), None), (float("nan"), None), (Decimal("Infinity"), None),
    (float("inf"), None), (Decimal("-Infinity"), None), (Decimal("sNaN"), None),
    (Decimal("1E+999999999"), None), (1e300, None), (10 ** 41, None), (10 ** 40, str(10 ** 40)),
    (Decimal("1E-41"), None), (Decimal("1E-40"), "1E-40"), (Decimal(0), "0"),
])
def test_the_total_adds_plain_numbers_only(value, number) -> None:
    got = call.plain_number(value)
    assert (None if got is None else str(got)) == number


def test_the_parse_refuses_nan_and_keeps_decimals_exact() -> None:
    with pytest.raises(call.AnswerRefused):
        call.parse(b'{"total": NaN}')
    data = call.parse(b'{"invoices": [{"total": 0.1}, {"total": 0.2}]}', exact=True)
    adder = call.Adder(ZOHO_BOOKS.op("list_invoices").total)
    adder.add_page(data)
    assert adder.answer(incomplete=False, stopped_by=None)["total"] == "0.3"


# ── The arithmetic of the total (fix round 1) ────────────────────────────────


def _page(*totals: str) -> bytes:
    """A page whose ``total`` values are raw JSON number literals."""
    items = ",".join(f'{{"total":{t},"currency_code":"INR"}}' for t in totals)
    return f'{{"code":0,"invoices":[{items}]}}'.encode()


@pytest.mark.parametrize("huge", ["1e999999999", "1e999990", "-1e999999999", "1e-999999999"])
async def test_a_huge_exponent_counts_as_not_a_number_and_never_raises(monkeypatch, huge) -> None:
    f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(_page(huge, "2.5"))))
    r = await f.call(f.user(), "POST", READ, body=f.read(total=True))
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["total"], out["numbers"], out["not_numbers"]) == ("2.5", 1, 1)
    assert len(r.content) < 2000


async def test_a_sum_that_cannot_stay_exact_is_refused(monkeypatch) -> None:
    # 10^40 + 10^-40 needs 81 digits. The default context (28 digits) rounds
    # it in silence. The total's own context traps Inexact.
    f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(_page("1" + "0" * 40, "1e-40"))))
    r = await f.call(f.user(), "POST", READ, body=f.read(total=True))
    assert (r.status_code, r.json()["detail"]) == (422, {"code": "not_exact"})


def test_the_adder_never_rounds() -> None:
    adder = call.Adder(ZOHO_BOOKS.op("list_invoices").total)
    adder.add_page(call.parse(_page("123456789012345678901234567890.123456789012345678901234567891",
                                    "0.000000000000000000000000000009"), exact=True))
    assert adder.answer(incomplete=False, stopped_by=None)["total"] == (
        "123456789012345678901234567890.123456789012345678901234567900")
    with pytest.raises(call.AnswerRefused):
        adder.add_page(call.parse(_page("1" + "0" * 40, "1e-40"), exact=True))


async def test_the_total_answer_has_the_answer_cap(monkeypatch) -> None:
    f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(b'{"code":0,"invoices":[]}')))
    f.use_template(monkeypatch, replace(ZOHO_BOOKS, operations=tuple(
        replace(op, answer_cap=60) for op in ZOHO_BOOKS.operations)))
    r = await f.call(f.user(), "POST", READ, body=f.read(total=True))
    # API-10c-P: the walk sets the page size, so it names no page argument.
    assert (r.status_code, r.json()["detail"]["code"]) == (422, routes.WALK_TOO_LARGE)


async def test_an_unexpected_fault_logs_status_500_never_0(monkeypatch) -> None:
    import structlog

    f.hermetic(monkeypatch)

    def _boom(self, data):
        raise RuntimeError("boom")

    monkeypatch.setattr(call.Adder, "add_page", _boom)
    with structlog.testing.capture_logs() as events, pytest.raises(RuntimeError):
        await f.call(f.user(), "POST", READ, body=f.read(total=True))
    (line,) = [e for e in events if e.get("event") == "api.call"]
    assert line["status"] == 500
