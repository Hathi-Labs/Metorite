"""BC-FIX R1 (task 7227): the BC tools answer real finance questions.

``integrations_console.md`` §3.8.15.5, "The cursor", "The cut" and "The
totals". Each case runs over HTTP against the fake BC server, which applies
the filter, the order and the paging, and refuses an ``or`` over two fields
as BC does. The rows are SYNTHETIC.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from tests.unit import bc_busy_day as day
from tests.unit.bc_fake_server import FakeBc, two_field_or
from tests.unit.bc_fake_server import _Parser as FilterParser
from tests.unit.test_bc_tools import KAYS, TRADING, _call, _err, _ok, _server

from tally_bridge.bc.reader import client as bc_client  # isort: skip
from tally_bridge.bc.tools import server as bc_server  # isort: skip
from tally_bridge.tools.base import MAX_ANSWER_BYTES  # isort: skip

ON_DAY = {"company": TRADING, "from_date": day.DAY, "to_date": day.DAY}
SPRING = {"company": TRADING, "from_date": "2026-04-01", "to_date": "2026-06-30"}


@pytest.fixture
def fake():
    bc = FakeBc(strict_or=True)
    bc.services.add("VendorLedgerEntries")
    bc.start()
    yield bc
    bc.stop()
    # Every read of these tests is a GET, and no filter is one that BC refuses.
    assert {s.method for s in bc.seen} <= {"GET"}
    for s in bc.seen:
        if "$filter" in s.query:
            assert not two_field_or(FilterParser(s.query["$filter"]).parse()), s.query


@pytest.fixture
def busy(fake):
    day.fill(fake)
    return fake


async def _read_on(server, tool: str, args: dict, key: str) -> tuple[list, list[dict]]:
    """Follow ``next_after`` to the end. Gives each key and each answer."""
    keys, answers, after = [], [], None
    for _ in range(60):
        result = await _call(server, tool, args if after is None else {**args, "after": after})
        body = _ok(result)
        assert len(result.content[0].text.encode("utf-8")) <= MAX_ANSWER_BYTES
        answers.append(body)
        keys += [r[key] for r in body["rows"]]
        if not body["more"]:
            assert not {"cut_by", "kept", "next_after", "hint"} & set(body)
            return keys, answers
        assert body["kept"] == body["count"] == len(body["rows"]) > 0
        assert body["next_after"] == body["rows"][-1][key] and body["hint"] == bc_server.GO_ON
        after = body["next_after"]
    raise AssertionError("the list did not end")


# -- one document by its number ------------------------------------------------------


@pytest.mark.parametrize(
    "tool,number,entity",
    [("bc_sales_documents", "SO-0003", "salesOrders"),
     ("bc_vendor_documents", None, "purchaseOrders")],
)
async def test_a_number_gives_one_document_with_no_dates(fake, tool, number, entity):
    number = number or fake.api_rows[entity]["value"][-1]["number"]
    args = {"company": TRADING, "type": "order", "number": f" {number} "}
    body = _ok(await _call(_server(fake.url), tool, args))
    assert [r["number"] for r in body["rows"]] == [number]
    assert body["number"] == number and body["more"] is False and "from_date" not in body
    assert fake.seen[-1].query["$filter"] == f"(number eq '{number}')"


async def test_one_order_of_500_is_one_row(busy):
    args = {"company": TRADING, "type": "order", "number": "SO-00321"}
    body = _ok(await _call(_server(busy.url), "bc_sales_documents", args))
    assert [r["number"] for r in body["rows"]] == ["SO-00321"] and body["count"] == 1


@pytest.mark.parametrize("tool,extra", [
    ("bc_sales_documents", {"type": "order"}),
    ("bc_vendor_documents", {"type": "order"}),
    ("bc_gl_entries", {}),
])
@pytest.mark.parametrize("dates", [{}, {"from_date": "2026-04-01"}, {"to_date": "2026-04-01"}])
async def test_no_number_and_no_whole_range_is_refused_before_any_read(fake, tool, extra, dates):
    text = _err(await _call(_server(fake.url), tool, {"company": TRADING, **extra, **dates}))
    assert text == "Give from_date and to_date, or the number of one document."
    assert fake.seen == []


async def test_a_quote_in_a_number_stays_in_its_literal(fake):
    args = {"company": TRADING, "type": "order", "number": "X' or number ne '"}
    assert _ok(await _call(_server(fake.url), "bc_sales_documents", args))["rows"] == []
    assert fake.seen[-1].query["$filter"] == "(number eq 'X'' or number ne ''')"


# -- the G/L entries -------------------------------------------------------------------


async def test_a_document_number_gives_all_its_gl_entries(fake):
    args = {"company": TRADING, "document_no": "SI-1001"}
    body = _ok(await _call(_server(fake.url), "bc_gl_entries", args))
    assert [r["entry"] for r in body["rows"]] == [1, 2] and body["document_no"] == "SI-1001"


async def test_gl_entries_take_a_list_of_accounts(fake):
    server = _server(fake.url)
    args = {**SPRING, "accounts": ["13100", "20100", "13100"]}
    body = _ok(await _call(server, "bc_gl_entries", args))
    assert [r["entry"] for r in body["rows"]] == [2, 3, 4]
    assert fake.seen[-1].query["$filter"].endswith(
        "((accountNumber eq '13100') or (accountNumber eq '20100'))"
    )


async def test_more_than_20_accounts_are_refused(fake):
    args = {**SPRING, "accounts": [str(n) for n in range(21)]}
    assert _err(await _call(_server(fake.url), "bc_gl_entries", args)) == (
        "That is 21 accounts. Ask for 20 or fewer."
    )
    assert fake.seen == []


@pytest.mark.parametrize("tool,args", [
    ("bc_gl_entries", {"accounts": [" "]}),
    ("bc_gl_entries", {"accounts": [""]}),
    ("bc_gl_entries", {"accounts": []}),
    ("bc_gl_entries", {"document_no": "SI-1", "from_date": "", "to_date": ""}),
    ("bc_sales_documents", {"type": "order", "number": "SO-1", "from_date": " "}),
    ("bc_balance_at_date", {"date": "2026-06-30", "account": ""}),
    ("bc_totals", {"type": "sales_order", "party": ""}),
    ("bc_totals", {"type": "sales_order", "party": " "}),
    ("bc_sales_documents", {"type": "order", "customer": " "}),
    ("bc_sales_documents", {"type": "order", "number": " "}),
    ("bc_sales_documents", {"type": "order", "after": " "}),
])
async def test_a_blank_input_never_means_all(fake, tool, args):
    held = {"company": TRADING} if tool == "bc_balance_at_date" else SPRING
    assert _err(await _call(_server(fake.url), tool, {**held, **args})) == bc_server.BLANK
    assert fake.seen == []


# -- the cut and the cursor --------------------------------------------------------------


async def test_a_cut_list_of_orders_reads_each_order_once(busy):
    keys, answers = await _read_on(
        _server(busy.url), "bc_sales_documents", {**ON_DAY, "type": "order"}, "number"
    )
    assert keys == [f"SO-{n:05d}" for n in range(1, day.ORDERS + 1)]
    assert answers[0]["cut_by"] == "size" and len(answers) > 2


async def test_a_cut_list_of_gl_entries_reads_each_entry_once(busy):
    keys, answers = await _read_on(_server(busy.url), "bc_gl_entries", ON_DAY, "entry")
    assert keys == list(range(9_001, 9_001 + day.ENTRIES))
    assert answers[0]["more"] is True


@pytest.mark.parametrize(
    "tool,who,service",
    [("bc_customer_ledger", "customer", "CustomerLedgerEntries"),
     ("bc_vendor_ledger", "vendor", "VendorLedgerEntries")],
)
async def test_a_cut_ledger_reads_each_entry_once(fake, tool, who, service):
    party = "Customer_No" if who == "customer" else "Vendor_No"
    rows = [
        {"Entry_No": n, party: "P1", "Posting_Date": "2026-05-01", "Document_Type": "Invoice",
         "Document_No": f"D-{n}", "Description": "SYNTHETIC", "Amount": 1, "Remaining_Amount": 1,
         "Due_Date": "2026-06-01", "Open": True}
        for n in range(450, 0, -1)
    ]
    if who == "customer":
        fake._ledger["by_company"][KAYS] = rows
    else:
        fake.odata_rows[service][KAYS] = rows
    args = {**SPRING, "company": KAYS, who: "P1"}
    keys, _ = await _read_on(_server(fake.url), tool, args, "entry")
    assert keys == list(range(1, 451))


async def test_the_row_cap_says_pages(busy):
    """50 rows fit in one answer, so the cap of the reader makes the cut."""
    body = _ok(await _call(_server(busy.url, max_rows=50), "bc_gl_entries", ON_DAY))
    assert (body["cut_by"], body["kept"], body["next_after"]) == ("pages", 50, 9_050)


@pytest.mark.parametrize("cap", [3, 4, 5])
async def test_a_cut_never_parts_two_documents_with_one_number(fake, cap):
    """A draft and a posted invoice can have one number. ``gt`` on the number
    after the first one would lose the second one."""
    row = fake.api_rows["salesOrders"]["value"][0]
    numbers = ["A", "B", "C", "C", "D", "E"]
    fake.api_rows["salesOrders"]["value"] = [
        {**row, "id": f"00000000-0000-4000-8000-{i:012d}", "number": n}
        for i, n in enumerate(numbers)
    ]
    server = _server(fake.url, max_rows=cap)
    keys, _ = await _read_on(server, "bc_sales_documents", {**SPRING, "type": "order"}, "number")
    assert keys == numbers


async def test_the_page_limit_with_no_next_row_still_parts_no_number(fake, monkeypatch):
    """At the page limit the reader does not see the next row."""
    row = fake.api_rows["salesOrders"]["value"][0]
    numbers = ["A", "B", "B", "C", "D"]
    fake.api_rows["salesOrders"]["value"] = [
        {**row, "id": f"00000000-0000-4000-8000-{i:012d}", "number": n}
        for i, n in enumerate(numbers)
    ]
    monkeypatch.setattr(bc_client, "MAX_PAGES", 1)
    monkeypatch.setattr(bc_client, "PAGE_SIZE", 2)
    fake.max_page = 2
    body = _ok(await _call(_server(fake.url), "bc_sales_documents", {**SPRING, "type": "order"}))
    assert [r["number"] for r in body["rows"]] == ["A"] and body["next_after"] == "A"


async def test_a_server_that_does_not_apply_the_cursor_is_an_error(fake, monkeypatch):
    monkeypatch.setattr(bc_server.q, "gt", lambda field, value: f"{field} ge {value}")
    args = {**SPRING, "after": 1}
    text = _err(await _call(_server(fake.url), "bc_gl_entries", args))
    assert text == "Business Central sent an answer that the program cannot read."


@pytest.mark.parametrize("tool,args", [
    ("bc_gl_entries", {}), ("bc_sales_documents", {"type": "order"}),
])
async def test_a_server_that_does_not_sort_is_an_error_and_loses_no_row(busy, tool, args):
    """With no sort, ``gt`` after a cut would skip rows, and the last answer
    would say ``more: false``."""
    real = busy._list
    busy._list = lambda request, rows, query, *more: real(
        request, rows, {k: v for k, v in query.items() if k != "$orderby"}, *more
    )
    text = _err(await _call(_server(busy.url), tool, {**ON_DAY, **args}))
    assert text == "Business Central sent an answer that the program cannot read."


@pytest.mark.parametrize("keys,good", [
    ([10, 9], False), ([9, 10], True), ([9, 9], True), ([None, 9, None], True),
    (["SO-0010", "SO-0009"], False), (["SO-0009", "so-0010"], True), (["A-1", "A-1"], True),
    # A number of another series between the two hides nothing.
    (["SO-0010", "PO-0001", "SO-0009"], False),
    # The collation of the database decides these, so they are never an error.
    (["SO-9", "SO-10"], True), (["SO-10", "SO-9"], True), (["B-1", "A-1"], True), ([5, "A"], True),
])
def test_only_an_order_that_no_server_can_have_is_wrong(keys, good):
    assert bc_server._in_order(keys) is good


async def test_the_first_row_past_the_cap_is_in_the_order_check(fake):
    row = fake.api_rows["salesOrders"]["value"][0]
    fake.api_rows["salesOrders"]["value"] = [
        {**row, "id": f"00000000-0000-4000-8000-{i:012d}", "number": n}
        for i, n in enumerate(["A-2", "A-3", "A-1"])
    ]
    real = fake._list
    fake._list = lambda request, rows, query, *more: real(
        request, rows, {k: v for k, v in query.items() if k != "$orderby"}, *more
    )
    args = {**SPRING, "type": "order"}
    text = _err(await _call(_server(fake.url, max_rows=2), "bc_sales_documents", args))
    assert text == "Business Central sent an answer that the program cannot read."


async def test_one_number_that_fills_the_answer_says_what_to_do(busy):
    held = busy.api_rows["salesOrders"]["value"]
    held[:] = [{**r, "number": "SAME"} for r in held]
    args = {**ON_DAY, "type": "order"}
    body = _ok(await _call(_server(busy.url), "bc_sales_documents", args))
    assert body["more"] is True and body["next_after"] is None
    assert "shorter range" in body["hint"]


async def test_a_list_tool_past_its_limit_says_limit_and_a_hint(fake):
    body = _ok(await _call(_server(fake.url), "bc_customers", {"company": TRADING, "limit": 2}))
    assert body["cut_by"] == "limit" and body["kept"] == 2
    assert "next_after" not in body and "narrower query" in body["hint"]


async def test_a_party_number_with_spaces_finds_its_entries(fake):
    server = _server(fake.url)
    args = {**SPRING, "company": KAYS}
    plain = _ok(await _call(server, "bc_customer_ledger", {**args, "customer": "C00010"}))
    spaced = _ok(await _call(server, "bc_customer_ledger", {**args, "customer": " C00010 "}))
    assert plain["rows"] and spaced["rows"] == plain["rows"]


async def test_the_lists_say_that_their_figures_are_of_now(fake):
    """These answers hold no date, so the description must say it."""
    tools = {t.name: t.description for t in await _server(fake.url).list_tools()}
    assert all(" now" in tools[n] for n in ("bc_customers", "bc_vendors", "bc_items"))


async def test_a_blank_query_is_refused(fake):
    args = {"company": TRADING, "query": " "}
    assert _err(await _call(_server(fake.url), "bc_customers", args)) == bc_server.BLANK


async def test_the_trial_balance_cut_names_the_next_step(fake):
    server = _server(fake.url, max_rows=1)
    args = {"company": TRADING, "date": "2026-06-30"}
    body = _ok(await _call(server, "bc_balance_at_date", args))
    assert body["more"] is True and body["hint"] == "Name one account."


# -- the totals ----------------------------------------------------------------------------


async def test_the_total_of_500_orders_is_exact(busy):
    args = {**ON_DAY, "type": "sales_order"}
    result = await _call(_server(busy.url), "bc_totals", args)
    body = _ok(result)
    count, excl, incl = day.order_total()
    assert body["complete"] is True and body["more"] is False and body["rows_read"] == 500
    assert body["date_field"] == "orderDate" and "note" not in body
    (row,) = body["rows"]  # a blank currency code and INR are one currency
    assert (row["currency"], row["documents"]) == ("INR", count)
    assert (row["amount_excl_tax"], row["amount_incl_tax"]) == (excl, incl)
    for status, only in (("Draft", lambda n: n % 10 == 0), ("Open", lambda n: n % 10)):
        held = row["by_status"][status]
        got = (held["documents"], held["amount_excl_tax"], held["amount_incl_tax"])
        assert got == day.order_total(only)
    assert len(result.content[0].text) < 1_000


async def test_the_total_of_one_customer(busy):
    args = {**ON_DAY, "type": "sales_order", "party": "C00003"}
    body = _ok(await _call(_server(busy.url), "bc_totals", args))
    row = body["rows"][0]
    assert body["party"] == "C00003"
    assert (row["documents"], row["amount_excl_tax"], row["amount_incl_tax"]) == day.order_total(
        lambda n: n % 7 == 3
    )


async def test_two_currencies_are_two_rows(busy):
    for r in busy.api_rows["salesOrders"]["value"][:5]:
        r["currencyCode"] = "USD"
    body = _ok(await _call(_server(busy.url), "bc_totals", {**ON_DAY, "type": "sales_order"}))
    assert [(r["currency"], r["documents"]) for r in body["rows"]] == [("INR", 495), ("USD", 5)]


async def test_an_unknown_local_currency_says_that_two_rows_can_be_one(busy):
    busy.api_rows["companyInformation"]["value"] = []
    body = _ok(await _call(_server(busy.url), "bc_totals", {**ON_DAY, "type": "sales_order"}))
    assert [(r["currency"], r["documents"]) for r in body["rows"]] == [(None, 250), ("INR", 250)]
    assert "did not give the local currency" in body["note"]


@pytest.mark.parametrize("given,asked", [("ab1", "AB1"), ("AB1", "ab1")])
def test_an_account_sum_is_decimal_and_its_code_has_no_case(given, asked):
    big = Decimal("99999999999.99")
    rows = [
        {"id": n, "accountNumber": given, "debitAmount": big, "creditAmount": big}
        for n in range(1, 2_001)
    ]
    running = 0.0
    for _ in rows:
        running += float(big)
    assert f"{running:.2f}" != f"{big * 2_000:.2f}"  # a float sum is wrong here
    sums = bc_server._AccountTotals([asked])
    sums.add(rows)
    want = f"{big * 2_000:.2f}"
    assert sums.rows() == [
        {"account": asked, "entries": 2_000, "debit": want, "credit": want, "net": "0.00"}
    ]


@pytest.mark.parametrize("page,complete,read", [(5, True, 500), (4, False, 400)])
async def test_a_scan_asks_for_500_rows_and_stops_after_100_pages(busy, page, complete, read):
    busy.max_page = page
    body = _ok(await _call(_server(busy.url), "bc_totals", {**ON_DAY, "type": "sales_order"}))
    assert (body["complete"], body["rows_read"]) == (complete, read)
    scans = [s for s in busy.seen if s.path.endswith("/salesOrders")]
    assert len(scans) == 100
    assert {s.headers["prefer"] for s in scans} == {"odata.maxpagesize=500"}


async def test_the_totals_of_gl_accounts(busy):
    args = {**ON_DAY, "type": "gl", "accounts": ["40100", "13100", "99999"]}
    body = _ok(await _call(_server(busy.url), "bc_totals", args))
    assert body["currency"] == "INR" and body["complete"] is True and body["rows_read"] == 200
    got = {
        r["account"]: (r["entries"], r["debit"], r["credit"], r["net"]) for r in body["rows"]
    }
    assert got == {
        "40100": day.account_total("40100"),
        "13100": day.account_total("13100"),
        "99999": (0, "0.00", "0.00", "0.00"),
    }
    # A heading account or a wrong number must not read as an exact zero.
    assert "No entry was posted to: 99999." in body["note"]
    assert body["date_field"] == "postingDate"


async def test_a_party_with_no_document_says_that_it_is_a_number(busy):
    args = {**ON_DAY, "type": "sales_order", "party": "SYNTHETIC Customer 3"}
    body = _ok(await _call(_server(busy.url), "bc_totals", args))
    assert body["rows"] == [] and "not a name" in body["note"]


async def test_no_document_in_the_range_is_a_complete_answer_with_no_row(fake):
    args = {"company": TRADING, "type": "sales_order", "from_date": "2020-01-01",
            "to_date": "2020-01-31"}
    body = _ok(await _call(_server(fake.url), "bc_totals", args))
    assert body["complete"] is True and body["rows"] == [] and body["rows_read"] == 0


def _no_sum(body: dict, cut_by: str) -> None:
    assert body["complete"] is False and body["more"] is True and body["cut_by"] == cut_by
    assert body["rows"] == [] and body["count"] == 0 and "not a total" in body["hint"]
    assert "amount" not in json.dumps(body)


async def test_a_scan_past_the_page_limit_never_gives_a_part_as_a_total(busy, monkeypatch):
    monkeypatch.setattr(bc_client, "SCAN_MAX_PAGES", 3)
    busy.max_page = 100
    body = _ok(await _call(_server(busy.url), "bc_totals", {**ON_DAY, "type": "sales_order"}))
    _no_sum(body, "pages")
    assert body["rows_read"] == 300


async def test_a_scan_past_the_deadline_never_gives_a_part_as_a_total(busy):
    busy.max_page = 50
    busy.delay_paths = {"/salesOrders": 0.7}
    server = _server(busy.url, call_deadline_s=3.0, tally_timeout_s=3.0)
    body = _ok(await _call(server, "bc_totals", {**ON_DAY, "type": "sales_order"}))
    _no_sum(body, "time")
    assert 0 < body["rows_read"] < 500


async def test_a_deadline_before_the_first_page_is_bc_timeout(busy):
    busy.delay_paths = {"/salesOrders": 3.0}
    server = _server(busy.url, call_deadline_s=1.5, tally_timeout_s=1.5)
    text = _err(await _call(server, "bc_totals", {**ON_DAY, "type": "sales_order"}))
    assert text.startswith("Business Central did not answer in 1.5 seconds")


async def test_an_error_in_a_later_page_gives_no_total(busy):
    busy.max_page = 100
    server = _server(busy.url)
    _ok(await _call(server, "bc_totals", {**ON_DAY, "type": "gl", "accounts": ["40100"]}))
    real, pages = busy._list, []

    def fail_on_page_3(request, rows, query, *more):
        pages.append(1)
        if len(pages) == 3:
            busy.forced.append((500, {}))
        return real(request, rows, query, *more)

    busy._list = fail_on_page_3
    text = _err(await _call(server, "bc_totals", {**ON_DAY, "type": "sales_order"}))
    assert text == "Business Central sent an answer that the program cannot read."


@pytest.mark.parametrize("change", [
    {"totalAmountExcludingTax": None},
    {"id": "00000000-0a01-4000-8000-000000000001"},
    {"id": None},
])
async def test_a_missing_amount_or_a_row_twice_gives_no_total(busy, change):
    held = busy.api_rows["salesOrders"]["value"]
    at = next(i for i, r in enumerate(held) if r["number"] == "SO-00077")
    held[at] = {**held[at], **change}
    text = _err(await _call(_server(busy.url), "bc_totals", {**ON_DAY, "type": "sales_order"}))
    assert text == "Business Central sent an answer that the program cannot read."


@pytest.mark.parametrize("args,sentence", [
    ({"type": "gl"}, "With type gl, give accounts and no party."),
    ({"type": "gl", "accounts": ["1"], "party": "C1"}, "With type gl, give accounts and no party."),
    ({"type": "sales_order", "accounts": ["1"]}, "The accounts input needs type gl."),
])
async def test_inputs_that_do_not_fit_are_refused_before_any_read(fake, args, sentence):
    assert _err(await _call(_server(fake.url), "bc_totals", {**ON_DAY, **args})) == sentence
    assert fake.seen == []


# -- the lines of a document -----------------------------------------------------------------


@pytest.mark.parametrize("kind,entity,price", [
    ("sales_order", "salesOrders", "unitPrice"),
    ("sales_invoice", "salesInvoices", "unitPrice"),
    ("sales_credit_memo", "salesCreditMemos", "unitPrice"),
    ("purchase_order", "purchaseOrders", "directUnitCost"),
    ("purchase_invoice", "purchaseInvoices", "unitCost"),
    ("purchase_credit_memo", "purchaseCreditMemos", "unitCost"),
])
async def test_the_lines_of_each_document_type(fake, kind, entity, price):
    header = fake.api_rows[entity]["value"][0]
    args = {"company": TRADING, "type": kind, "number": header["number"]}
    body = _ok(await _call(_server(fake.url), "bc_document_lines", args))
    assert [r["line"] for r in body["rows"]] == [10000, 20000]
    assert body["currency"] == "INR" and body["status"] == header["status"]
    first = body["rows"][0]
    assert (first["number"], first["unit"], first["unit_price"]) == ("1000", "PCS", "40.00")
    assert (first["tax_code"], first["tax_percent"]) == ("GST18", "18")
    assert price in fake.seen[-1].query["$select"]
    assert fake.seen[-1].path.endswith(f"/{entity}({header['id']})/{entity[:-1]}Lines")


async def test_a_document_that_is_not_there_says_so(fake):
    args = {"company": TRADING, "type": "sales_order", "number": "NOPE"}
    text = _err(await _call(_server(fake.url), "bc_document_lines", args))
    assert text.startswith("Business Central has no sales order with the number 'NOPE'.")


async def test_a_draft_and_a_posted_invoice_with_one_number_give_the_posted_lines(fake):
    held = fake.api_rows["salesInvoices"]["value"]
    held.insert(0, {**held[0], "id": "00000000-0000-4000-8000-0000000000aa", "status": "Draft"})
    args = {"company": TRADING, "type": "sales_invoice", "number": held[0]["number"]}
    body = _ok(await _call(_server(fake.url), "bc_document_lines", args))
    assert body["status"] == held[1]["status"] and body["count"] == 2
    held[0]["status"] = "Paid"
    text = _err(await _call(_server(fake.url), "bc_document_lines", args))
    assert text.startswith("More than one sales invoice has the number")


async def test_a_line_that_comes_twice_is_an_error(fake):
    held = fake.api_rows["salesOrderLines"]["value"]
    held.append(dict(held[0]))
    args = {"company": TRADING, "type": "sales_order", "number": "SO-0001"}
    text = _err(await _call(_server(fake.url), "bc_document_lines", args))
    assert text == "Business Central sent an answer that the program cannot read."


async def test_the_net_amounts_of_the_lines_are_after_the_invoice_discount(fake):
    held = fake.api_rows["salesOrderLines"]["value"]
    held[0] = {**held[0], "invoiceDiscountAllocation": 4, "netAmount": 36,
               "netAmountIncludingTax": 42.48}
    args = {"company": TRADING, "type": "sales_order", "number": "SO-0001"}
    row = _ok(await _call(_server(fake.url), "bc_document_lines", args))["rows"][1]
    assert (row["amount_excl_tax"], row["invoice_discount"]) == ("40.00", "4.00")
    assert (row["net_excl_tax"], row["net_incl_tax"]) == ("36.00", "42.48")


async def test_the_lines_of_a_long_document_go_on(fake):
    held = fake.api_rows["salesOrderLines"]["value"]
    held[:] = [
        {**held[0], "id": f"00000000-0000-4000-8000-{n:012d}", "sequence": n}
        for n in range(700, 0, -1)
    ]
    args = {"company": TRADING, "type": "sales_order", "number": "SO-0001"}
    keys, _ = await _read_on(_server(fake.url), "bc_document_lines", args, "line")
    assert keys == list(range(1, 701))


# -- the list of tools ------------------------------------------------------------------------


async def test_the_descriptions_name_the_question_and_the_schemas_keep_the_lists(fake):
    tools = {t.name: t for t in await _server(fake.url).list_tools()}
    assert "sold" in tools["bc_totals"].description
    for name in ("bc_gl_entries", "bc_sales_documents", "bc_vendor_documents"):
        assert "bc_totals" in tools[name].description
    for name in ("bc_gl_entries", "bc_totals"):
        accounts = tools[name].inputSchema["properties"]["accounts"]
        assert accounts["type"] == "array" and accounts["items"] == {"type": "string"}
    assert fake.seen == []
