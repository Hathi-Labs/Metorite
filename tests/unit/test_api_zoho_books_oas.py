"""API-10c-2 (task 5219), API-10c-3 (task 5391) and API-10c-4 (task 5392):
the Zoho Books sales, purchase, ledger and settings ops match Zoho's OpenAPI
files.

Spec: ``project-docs/specs/api_connections.md`` §2.10a, §2.10b and §2.10c. The fixture
``tests/unit/fixtures/zoho_books_oas_sales.json`` is a trimmed copy of Zoho's
own OpenAPI files (``openapi-all.zip`` of the Books v3 API, read on
2026-12-06). It holds, for each op, the OAS file, the path, the scope of the
GET, the documented query keys (each parameter and each variant that its
description names), the list key of the answer and the fields of one list
item. A script made it. API-10c-3 added the 14 purchase rows with the same
script, and the script gave each of the 22 older rows back with no change.
This test reads no file outside the repository.

The rules:

* Each sales op of the template has a fixture row, with the same path, a
  scope that the row names, and query keys that the row documents.
* Each money list op marks the list key, the amount field and the currency
  field of its row. A list op whose row has no currency field has no total.
* A filter takes a good value, refuses a bad value, and refuses
  ``organization_id``.
* The total adds one currency, and gives one sum for each currency of a
  mixed list (API-10c-P), on answers in the shape of the OAS example
  answers.

Mutation table. Each row was made by hand on 2026-12-06, and the named test
failed.

| # | Mutation | Test that fails |
|---|---|---|
| Z1 | ``list_estimates`` reads ``/books/v3/estimate`` | ``test_each_sales_op_has_the_path_and_the_scope_of_its_oas_row`` |
| Z2 | ``list_credit_notes`` takes ``tax_ids``, a key no OAS row names | ``test_each_query_key_is_documented_in_the_oas_row`` |
| Z3 | ``ZOHO_BOOKS_SCOPE_OF_MODULE`` maps ``salesreceipts`` to the settings scope | ``test_each_sales_op_has_the_path_and_the_scope_of_its_oas_row`` |
| Z4 | ``list_customer_payments`` marks ``amount`` with ``currency_code`` | ``test_a_list_op_with_no_currency_field_has_no_total`` |
| Z5 | ``list_sales_orders`` drops its total | ``test_each_money_list_op_marks_the_fields_of_its_oas_row`` |
| Z6 | ``_SEARCH_WORD`` takes one letter (``{1,64}``) | ``test_a_filter_refuses_a_value_that_leaves_one_word`` |
| Z7 | ``ZOHO_BOOKS_SCOPE_OF_MODULE`` maps ``vendorcredits`` to the bills scope | ``test_each_sales_op_has_the_path_and_the_scope_of_its_oas_row`` |
| Z8 | ``list_bills`` drops its total | ``test_each_money_list_op_marks_the_fields_of_its_oas_row`` |
| Z9 | ``list_recurring_expenses`` marks ``total`` with ``currency_code`` | ``test_a_list_op_with_no_currency_field_has_no_total`` |
| Z10 | ``get_recurring_bill`` reads ``/recurringbills/{recurring_bill_id}`` | ``test_each_sales_op_has_the_path_and_the_scope_of_its_oas_row`` |
| Z11 | ``list_expenses`` takes ``status`` as ``_WORD`` | ``test_the_expense_status_takes_a_dash_and_no_dot`` |

| Z12 | ``ZOHO_BOOKS_SCOPE_OF_MODULE`` maps ``journals`` to the settings scope | ``test_each_sales_op_has_the_path_and_the_scope_of_its_oas_row`` |
| Z13 | ``_ACCOUNT_FILTER`` maps ``income`` to ``AccountType.Revenue`` | ``test_each_choice_of_a_ledger_list_is_a_filter_by_value_of_its_oas_row`` |
| Z14 | ``list_bank_accounts`` marks ``balance`` with ``currency_code`` as a total | ``test_the_ledger_lists_have_no_total_and_no_summary`` |
| Z15 | ``get_bank_account`` drops ``secret_fields`` | ``test_the_bank_numbers_never_leave_the_gateway`` |
| Z16 | ``list_time_entries`` reads ``/books/v3/timeentries`` | ``test_each_sales_op_has_the_path_and_the_scope_of_its_oas_row`` |

Z7 to Z11 are of API-10c-3. Each one was made by hand on 2026-12-06, and the
named test failed. Z12 to Z16 are of API-10c-4 (task 5392), each made by
hand on 2026-12-06. API-10c-4 adds 20 rows (the ledger and settings reads
and the two contact reports) with the same method. Its script gave each of
the 36 older rows back with no change. Each new list row with a
``filter_by`` also holds ``filter_by_values``, the values that the text of
the key names.

A ``_SEARCH_WORD`` that takes a space or a dot fails earlier: the validator
refuses the template at import (``query_open_shape``).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest

pytest.importorskip("gateway.connections.api.zoho_books", reason="gateway not installed")

from acb_common.app_manifests.base import BadCall
from gateway import outbound_guard
from gateway.connections.api import connect
from gateway.connections.api.template import build, query_shape_is_closed
from gateway.connections.api.zoho_books import ZOHO_BOOKS

FIXTURE = Path(__file__).parent / "fixtures" / "zoho_books_oas_sales.json"
OAS = json.loads(FIXTURE.read_text(encoding="utf-8"))["ops"]
ROOT = "/books/v3"
OPS = {op.name: op for op in ZOHO_BOOKS.operations}

#: The ops that the OAS fixture covers: each op of the template but the
#: inventory reads of API-10c-a, whose source is Zoho's items page. The name
#: stays from API-10c-2, and the set holds the purchase ops of API-10c-3 too.
SALES_OPS = sorted(set(OPS) - {"list_items", "get_item", "list_locations"})

#: The keys that the template takes and no OAS row names, with the reason.
#: API-1 shipped ``sort_order`` on the invoice list, and the ``page_context``
#: of each Zoho answer names it.
UNDOCUMENTED = {("list_invoices", "sort_order")}


def _ok(body: bytes) -> outbound_guard.Answer:
    return outbound_guard.Answer(status_code=200, body=body)


def test_the_fixture_covers_each_sales_op_and_nothing_else() -> None:
    rows = {name for name in OAS if not name.startswith("debit_notes_")}
    assert sorted(rows) == SALES_OPS


def test_each_sales_op_has_the_path_and_the_scope_of_its_oas_row() -> None:
    for name in SALES_OPS:
        op, row = OPS[name], OAS[name]
        assert op.path == ROOT + row["path"], name
        assert op.method == "GET" and op.cls == "A", name
        assert connect.op_scope(ZOHO_BOOKS, op) in row["scope"], name
        assert connect.op_scope(ZOHO_BOOKS, op) in connect.ZOHO_BOOKS_SCOPES, name


def test_each_query_key_is_documented_in_the_oas_row() -> None:
    for name in SALES_OPS:
        documented = set(OAS[name]["query_keys"])
        for key, shape in OPS[name].query:
            assert key in documented or (name, key) in UNDOCUMENTED, (name, key)
            assert query_shape_is_closed(shape), (name, key)
    for name, key in UNDOCUMENTED:
        assert key in dict(OPS[name].query), (name, key)


def test_each_money_list_op_marks_the_fields_of_its_oas_row() -> None:
    marked = {name for name in SALES_OPS if OPS[name].total is not None}
    # API-10c-3 adds the four purchase lists whose row has ``total`` and
    # ``currency_code`` (a change on purpose: the set had the six sales lists).
    # API-10c-4 adds no total: ``test_the_ledger_lists_have_no_total_and_no_summary``.
    assert marked == {"list_invoices", "list_estimates", "list_sales_orders",
                      "list_sales_receipts", "list_credit_notes", "list_retainer_invoices",
                      "list_expenses", "list_purchase_orders", "list_bills",
                      "list_vendor_credits"}
    for name in marked:
        total, row = OPS[name].total, OAS[name]
        assert total.items == row["list_key"], name
        assert total.field == "total" and total.field in row["item_fields"], name
        assert total.currency == "currency_code" and total.currency in row["item_fields"], name


#: The amount fields of a list row.
_AMOUNTS = frozenset({"total", "amount", "sub_total", "balance"})


def test_a_list_op_with_no_currency_field_has_no_total() -> None:
    """The recurring invoices and the recurring bills have no amount, and the
    customer payments and the vendor payments no currency (API-10c-3 adds
    the two purchase lists)."""
    for name in ("list_recurring_invoices", "list_recurring_bills"):
        assert not set(OAS[name]["item_fields"]) & _AMOUNTS, name
    for name in ("list_customer_payments", "list_vendor_payments"):
        payments = set(OAS[name]["item_fields"])
        assert "amount" in payments and not {f for f in payments if "currency" in f}, name
    for name in ("list_recurring_invoices", "list_customer_payments", "list_recurring_bills",
                 "list_vendor_payments", "list_recurring_expenses"):
        assert OPS[name].total is None, name


def test_the_recurring_expenses_have_an_amount_of_one_cycle_and_no_total() -> None:
    """API-10c-3: the row has ``total`` and ``currency_code``, but each
    ``total`` is the amount of one cycle, and ``recurrence_frequency`` can
    differ from row to row. A sum would add a week to a year."""
    row = set(OAS["list_recurring_expenses"]["item_fields"])
    assert {"total", "currency_code", "recurrence_frequency"} <= row
    op = OPS["list_recurring_expenses"]
    assert op.total is None and op.summary is None
    assert "recurrence_frequency" in op.projection.fields


def test_the_debit_notes_share_the_invoice_paths_and_list_by_a_choice() -> None:
    """customer-debit-notes.yml: the list needs filter_by=Type.DebitNote, and
    no closed shape can pin a dot. API-10c-P made ``filter_by`` of
    ``list_invoices`` a choice key: the chat sends ``debit_notes``, and the
    builder puts in ``Type.DebitNote`` (a change on purpose: before the merge
    no op listed the debit notes). ``get_invoice`` reads one debit note."""
    lst, one = OAS["debit_notes_list"], OAS["debit_notes_get"]
    assert lst["path"] == OAS["list_invoices"]["path"] and lst["scope"] == OAS["list_invoices"]["scope"]
    assert one["path"].replace("{debit_note_id}", "{invoice_id}") == OAS["get_invoice"]["path"]
    assert one["scope"] == OAS["get_invoice"]["scope"]
    assert "currency_code" not in lst["item_fields"]
    call = build(ZOHO_BOOKS, "list_invoices", {"filter_by": "debit_notes"})
    assert dict(call.query)["filter_by"] == "Type.DebitNote"
    for op in ZOHO_BOOKS.operations:
        for key, _ in op.query:
            with pytest.raises(BadCall):
                build(ZOHO_BOOKS, op.name, {key: "Type.DebitNote", **_path_args(op)})


def test_no_op_reads_the_delivery_challans() -> None:
    """Zoho's OAuth page does not list the delivery challan scope (task 5392)."""
    assert not any("deliverychallans" in op.path for op in ZOHO_BOOKS.operations)
    assert not any("deliverychallans" in s for s in connect.ZOHO_BOOKS_SCOPES)


def test_the_read_of_one_recurring_bill_takes_the_path_of_its_file() -> None:
    """recurring-bills.yml reads one profile on ``/recurring_bills/{id}``,
    with an underscore, and lists them on ``/recurringbills``. The op takes
    the path of the file, under the bills scope (§2.10b)."""
    assert OAS["get_recurring_bill"]["path"] == "/recurring_bills/{recurring_bill_id}"
    assert OAS["list_recurring_bills"]["path"] == "/recurringbills"
    for name in ("get_recurring_bill", "list_recurring_bills"):
        assert connect.op_scope(ZOHO_BOOKS, OPS[name]) == "ZohoBooks.bills.READ", name


def test_the_vendor_credits_take_the_debit_note_scope() -> None:
    """Zoho names the scope of a vendor credit ``debitnotes`` (vendor-credits.yml)."""
    for name in ("list_vendor_credits", "get_vendor_credit"):
        assert OAS[name]["scope"] == ["ZohoBooks.debitnotes.READ"], name
        assert connect.op_scope(ZOHO_BOOKS, OPS[name]) == "ZohoBooks.debitnotes.READ", name


def test_the_ops_have_distinct_paths() -> None:
    paths = [op.path for op in ZOHO_BOOKS.operations]
    assert len(paths) == len(set(paths))


# ── The ledger and settings reads (API-10c-4, task 5392) ────────────────────

#: The list ops of API-10c-4, and the scope that the OAS row of each names.
LEDGER_LISTS: dict[str, str] = {
    "list_bank_accounts": "ZohoBooks.banking.READ",
    "list_bank_transactions": "ZohoBooks.banking.READ",
    "list_chart_of_accounts": "ZohoBooks.accountants.READ",
    "list_journals": "ZohoBooks.accountants.READ",
    "list_projects": "ZohoBooks.projects.READ",
    "list_time_entries": "ZohoBooks.projects.READ",
    "list_users": "ZohoBooks.settings.READ",
    "list_taxes": "ZohoBooks.settings.READ",
    "list_currencies": "ZohoBooks.settings.READ",
}

#: The get op of each ledger list, and the two contact reports.
LEDGER_GETS: dict[str, str] = {
    "get_bank_account": "ZohoBooks.banking.READ",
    "get_bank_transaction": "ZohoBooks.banking.READ",
    "get_chart_of_account": "ZohoBooks.accountants.READ",
    "get_journal": "ZohoBooks.accountants.READ",
    "get_project": "ZohoBooks.projects.READ",
    "get_time_entry": "ZohoBooks.projects.READ",
    "get_user": "ZohoBooks.settings.READ",
    "get_tax": "ZohoBooks.settings.READ",
    "get_currency": "ZohoBooks.settings.READ",
    "get_contact_income_and_expense": "ZohoBooks.contacts.READ",
    "get_contact_profit_and_loss": "ZohoBooks.contacts.READ",
}


def test_each_ledger_module_has_a_list_and_a_get_of_a_scope_of_the_15() -> None:
    """Each of the nine modules has a list op and a get op in the zip, and
    each OAS row names a scope of the 15. So no org connects again."""
    for name, scope in {**LEDGER_LISTS, **LEDGER_GETS}.items():
        assert OAS[name]["scope"] == [scope], name
        assert connect.op_scope(ZOHO_BOOKS, OPS[name]) == scope, name
        assert scope in connect.ZOHO_BOOKS_SCOPES, name
    assert len(LEDGER_LISTS) == 9 and len(LEDGER_GETS) == 11


def test_each_ledger_list_key_is_an_array_in_its_oas_row() -> None:
    """A projection fails closed with ``not_a_list`` on an object, as the
    credit notes can. Each list key of the nine files is an array."""
    for name in LEDGER_LISTS:
        assert OAS[name]["list_type"] == "array", name
        assert OPS[name].projection.items == OAS[name]["list_key"], name


def test_each_choice_of_a_ledger_list_is_a_filter_by_value_of_its_oas_row() -> None:
    """Each Zoho value of a ``filter_by`` holds a dot, so the op takes it as
    a choice (§2.16 rule 7). The values of the choices are the values that
    the OAS text names, each one once, no more and no less."""
    with_filter = {name for name in LEDGER_LISTS if "filter_by" in OAS[name]["query_keys"]}
    assert with_filter == set(LEDGER_LISTS) - {"list_taxes"}
    for name in with_filter:
        choices = dict(OPS[name].choices)["filter_by"]
        assert sorted(value for _, value in choices) == OAS[name]["filter_by_values"], name


def test_a_ledger_choice_sends_the_value_and_refuses_another_word() -> None:
    call = build(ZOHO_BOOKS, "list_chart_of_accounts",
                 {"showbalance": "true", "filter_by": "income", "account_name_contains": "Rent"})
    assert dict(call.query) == {"showbalance": "true", "filter_by": "AccountType.Income",
                                "account_name_contains": "Rent"}
    call = build(ZOHO_BOOKS, "list_time_entries", {"filter_by": "previous_month"})
    assert dict(call.query)["filter_by"] == "Date.PreviousMonth"
    call = build(ZOHO_BOOKS, "list_currencies", {"filter_by": "exclude_base_currency"})
    assert dict(call.query)["filter_by"] == "Currencies.ExcludeBaseCurrency"
    for op, args, why in (
        ("list_chart_of_accounts", {"showbalance": "maybe"}, "choice"),
        ("list_chart_of_accounts", {"showbalance": "True"}, "shape"),
        ("list_chart_of_accounts", {"filter_by": "revenue"}, "choice"),
        ("list_bank_accounts", {"filter_by": "Status.Active"}, "shape"),
        ("list_journals", {"filter_by": "this_decade"}, "choice"),
    ):
        with pytest.raises(BadCall) as caught:
            build(ZOHO_BOOKS, op, args)
        assert caught.value.why == why, (op, args)


def test_the_ledger_lists_have_no_total_and_no_summary() -> None:
    """§2.10c names why. The bank accounts and the bank transactions have an
    amount and ``currency_code``, but a sum would add the debt of a card to
    the cash, or money out to money in. The other rows name no
    ``currency_code``."""
    for name in LEDGER_LISTS:
        assert OPS[name].total is None and OPS[name].summary is None, name
    accounts = set(OAS["list_bank_accounts"]["item_fields"])
    assert {"balance", "currency_code", "account_type"} <= accounts
    moves = set(OAS["list_bank_transactions"]["item_fields"])
    assert {"amount", "currency_code", "debit_or_credit"} <= moves
    for name in set(LEDGER_LISTS) - {"list_bank_accounts", "list_bank_transactions"}:
        assert "currency_code" not in OAS[name]["item_fields"] or not (
            set(OAS[name]["item_fields"]) & _AMOUNTS), name
    assert "currency_code" not in OAS["list_journals"]["item_fields"]
    assert "currency_id" in OAS["list_journals"]["item_fields"]


@pytest.mark.parametrize("name", sorted(LEDGER_LISTS))
async def test_a_total_on_a_ledger_list_is_refused(monkeypatch, name: str) -> None:
    from tests.unit import _api_call_fakes as f

    _, wire, _ = f.hermetic(monkeypatch)
    r = await f.call(f.user(), "POST", "/connections/api/zoho_books/read",
                     body=f.read(name, total=True))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_total"
    assert wire.sent == []


#: The three bank numbers that a Zoho file names, and one that it may name
#: later in another region.
_BANK_NUMBER_FIELDS = ("account_number", "routing_number", "bank_account_number", "iban")


def test_the_bank_numbers_never_leave_the_gateway() -> None:
    """``bank-accounts.yml`` names ``account_number`` and ``routing_number``
    on the list row and on the read of one. ``chart-of-accounts.yml`` names
    ``bank_account_number``. No projection keeps one, and each bank and
    account op removes each one from its answer (``secret_fields``)."""
    assert {"account_number", "routing_number"} <= set(OAS["list_bank_accounts"]["item_fields"])
    for op in ZOHO_BOOKS.operations:
        if op.projection is not None:
            assert not set(op.projection.fields) & set(_BANK_NUMBER_FIELDS), op.name
    for name in ("list_bank_accounts", "get_bank_account", "list_bank_transactions",
                 "get_bank_transaction", "list_chart_of_accounts", "get_chart_of_account"):
        assert set(_BANK_NUMBER_FIELDS) <= set(OPS[name].secret_fields), name


async def test_a_bank_account_read_gives_no_bank_number(monkeypatch) -> None:
    """The full record of one bank account goes to the chat without its
    numbers, also where a number sits in a nested object."""
    from tests.unit import _api_call_fakes as f

    body = {"code": 0, "message": "success", "bankaccount": {
        "account_id": "460000000048001", "account_name": "Current Account",
        "account_number": "50200012345678", "routing_number": "HDFC0000123",
        "balance": 125000.5, "currency_code": "INR",
        "feeds": {"iban": "GB33BUKB20201555555555", "bank_name": "Bank"}}}
    f.hermetic(monkeypatch, wire=f.Wire(answer=_ok(json.dumps(body).encode())))
    r = await f.call(f.user(), "POST", "/connections/api/zoho_books/read",
                     body=f.read("get_bank_account", account_id="460000000048001"))
    assert r.status_code == 200, r.text
    account = r.json()["data"]["bankaccount"]
    assert account["account_name"] == "Current Account" and account["balance"] == 125000.5
    for secret in ("50200012345678", "HDFC0000123", "GB33BUKB20201555555555",
                   "account_number", "routing_number", "iban"):
        assert secret not in r.text, secret


# ── The filters ─────────────────────────────────────────────────────────────


def _path_args(op) -> dict[str, str]:
    return {key: "460000000012345" for key, _ in op.path_shapes}


@pytest.mark.parametrize(("op", "args"), [
    ("list_invoices", {"customer_name": "Acme", "due_date_before": "2026-12-31",
                       "invoice_number_startswith": "INV-00", "search_text": "Acme"}),
    ("list_contacts", {"contact_type": "customer", "company_name_contains": "Acme",
                       "sort_column": "outstanding_receivable_amount"}),
    ("list_estimates", {"status": "accepted", "expiry_date_after": "2026-01-01",
                        "estimate_number_contains": "EST-0001"}),
    ("list_sales_orders", {"customer_name_contains": "O-Brien", "shipment_date_end": "2026-02-28"}),
    ("list_sales_receipts", {"filter_by": "ThisMonth", "receipt_number_contains": "SR-1"}),
    ("list_recurring_invoices", {"status": "active", "start_date": "2026-01-01"}),
    ("list_credit_notes", {"status": "open", "creditnote_number": "CN-00001"}),
    ("list_customer_payments", {"customer_name_startswith": "Acme", "date": "2026-03-01"}),
    ("list_retainer_invoices", {"sort_column": "date", "sort_order": "D"}),
    ("list_expenses", {"status": "unbilled", "vendor_name_contains": "Acme",
                       "account_name_startswith": "Travel", "date_after": "2026-04-01"}),
    ("list_recurring_expenses", {"status": "active", "next_expense_date_before": "2026-12-31",
                                 "recurrence_name_contains": "Rent"}),
    ("list_purchase_orders", {"status": "partially_billed", "vendor_id": "460000000038029",
                              "purchaseorder_number_startswith": "PO-00"}),
    ("list_bills", {"status": "overdue", "vendor_name_contains": "Steel",
                    "due_date_before": "2026-11-06", "sort_column": "due_date",
                    "sort_order": "A"}),
    ("list_recurring_bills", {"status": "active", "vendor_name_startswith": "Acme",
                              "start_date_after": "2026-01-01"}),
    ("list_vendor_credits", {"status": "open", "vendor_credit_number_contains": "DN-00",
                             "date_end": "2026-12-31"}),
    ("list_vendor_payments", {"bill_id": "460000000068231", "payment_number_contains": "VP-7",
                              "date_start": "2026-04-01"}),
    # API-10c-4 (task 5392): the ledger and settings lists.
    ("list_bank_accounts", {"sort_column": "account_name"}),
    ("list_bank_transactions", {"account_id": "460000000048001", "transaction_type": "expense",
                                "status": "uncategorized", "date_start": "2026-04-01",
                                "date_end": "2026-04-30", "reference_number": "UTR-0042"}),
    ("list_chart_of_accounts", {"account_code_starts_with": "40", "search_text": "Rent"}),
    ("list_journals", {"status": "published", "entry_number_contains": "JE-00",
                       "notes_contains": "accrual", "date_before": "2026-03-31",
                       "vendor_id": "460000000038029", "sort_column": "journal_date"}),
    ("list_projects", {"customer_id": "460000000012345", "sort_column": "project_name"}),
    ("list_time_entries", {"from_date": "2026-11-01", "to_date": "2026-11-30",
                           "user_id": "460000000099001", "project_id": "460000000098001"}),
    ("list_users", {"sort_column": "user_role"}),
    ("list_taxes", {"per_page": "50"}),
    ("list_currencies", {"per_page": "200"}),
])
def test_a_documented_filter_passes(op: str, args: dict[str, str]) -> None:
    call = build(ZOHO_BOOKS, op, {**args, "page": 1})
    assert call.path == OPS[op].path
    assert dict(call.query) == {**args, "page": "1"}


@pytest.mark.parametrize("value", [
    "Acme Corp", "A&B", "a=b", "x.y", "Status.Active", "O'Brien", "", "x", "a#b", "%26", "a\nb",
])
def test_a_filter_refuses_a_value_that_leaves_one_word(value: str) -> None:
    for op, key in (("list_invoices", "customer_name"), ("list_contacts", "contact_name_contains"),
                    ("list_estimates", "search_text"), ("list_sales_orders", "salesorder_number"),
                    ("list_bills", "vendor_name_contains"), ("list_expenses", "account_name"),
                    ("list_vendor_credits", "reference_number"),
                    ("list_vendor_payments", "payment_number_startswith"),
                    # API-10c-4 adds the keys of the ledger lists.
                    ("list_bank_transactions", "search_text"),
                    ("list_chart_of_accounts", "account_name_contains"),
                    ("list_journals", "notes_startswith")):
        with pytest.raises(BadCall) as caught:
            build(ZOHO_BOOKS, op, {key: value})
        assert caught.value.why == "shape", (op, key, value)


def test_a_date_and_a_period_keep_their_shapes() -> None:
    for value in ("2026-1-1", "2026/01/01", "26-01-01", "2026-01-01T00"):
        with pytest.raises(BadCall):
            build(ZOHO_BOOKS, "list_estimates", {"date_start": value})
    for value in ("Status.All", "This Month", "Thi"):
        with pytest.raises(BadCall):
            build(ZOHO_BOOKS, "list_sales_receipts", {"filter_by": value})


def test_filter_by_is_unknown_where_each_value_holds_a_dot() -> None:
    """``list_invoices`` takes ``filter_by`` as a choice key (API-10c-P), so
    it is out of this list on purpose. It still refuses a word that is not a
    choice. Each purchase list of API-10c-3 has ``filter_by`` values with a
    dot only, such as ``Status.Open`` or ``PaymentMode.Cash``, so each one is
    in the list. ``status`` takes the same words with no dot."""
    for op in ("list_contacts", "list_estimates", "list_sales_orders",
               "list_recurring_invoices", "list_credit_notes", "list_customer_payments",
               "list_retainer_invoices", "list_expenses", "list_recurring_expenses",
               "list_purchase_orders", "list_bills", "list_recurring_bills",
               "list_vendor_credits", "list_vendor_payments"):
        with pytest.raises(BadCall) as caught:
            build(ZOHO_BOOKS, op, {"filter_by": "Active"})
        assert (caught.value.name, caught.value.why) == ("filter_by", "unknown"), op
    with pytest.raises(BadCall) as caught:
        build(ZOHO_BOOKS, "list_invoices", {"filter_by": "Active"})
    assert caught.value.name == "filter_by"


def test_the_expense_status_takes_a_dash_and_no_dot() -> None:
    """expenses.yml names the status ``non-billable``. The shape of the
    expense status takes a dash, and still refuses a dot and a space."""
    call = build(ZOHO_BOOKS, "list_expenses", {"status": "non-billable"})
    assert dict(call.query)["status"] == "non-billable"
    for value in ("Status.Nonbillable", "non billable", "a&b", ""):
        with pytest.raises(BadCall):
            build(ZOHO_BOOKS, "list_expenses", {"status": value})


def test_organization_id_is_refused_on_each_op() -> None:
    for op in ZOHO_BOOKS.operations:
        with pytest.raises(BadCall) as caught:
            build(ZOHO_BOOKS, op.name, {**_path_args(op), "organization_id": "60001"})
        assert caught.value.why == "context", op.name


def test_each_page_size_refuses_zero_and_one_above() -> None:
    for op in ZOHO_BOOKS.operations:
        if op.paging is None:
            continue
        build(ZOHO_BOOKS, op.name, {**_path_args(op), "per_page": op.paging.size})
        for value in (0, op.paging.size + 1):
            with pytest.raises(BadCall) as caught:
                build(ZOHO_BOOKS, op.name, {**_path_args(op), "per_page": value})
            assert caught.value.why in ("shape", "size"), (op.name, value)


def test_a_path_op_needs_its_ids() -> None:
    call = build(ZOHO_BOOKS, "get_contact_person",
                 {"contact_id": "460000000012345", "contact_person_id": "460000000067890"})
    assert call.path == "/books/v3/contacts/460000000012345/contactpersons/460000000067890"
    for bad in ("1/2", "..", "12a", ""):
        with pytest.raises(BadCall):
            build(ZOHO_BOOKS, "list_contact_persons", {"contact_id": bad})


# ── The totals, on answers in the shape of the OAS example answers ─────────


def _page(name: str, count: int, currency: str = "INR", amount: str = "125.50") -> bytes:
    """One answer page of *name* in the shape of the OAS example answer. A
    purchase row names the vendor in place of the customer (API-10c-3)."""
    row = OAS[name]
    party = "customer_name" if "customer_name" in row["item_fields"] else "vendor_name"
    items = [{"total": amount, "currency_code": currency, party: "Acme",
              "date": "2026-11-01", "status": "open"} for _ in range(count)]
    for item in items:
        assert set(item) <= set(row["item_fields"]), name
    return json.dumps({"code": 0, "message": "success", row["list_key"]: items}).encode()


@pytest.mark.parametrize("name", ["list_estimates", "list_sales_orders", "list_sales_receipts",
                                  "list_credit_notes", "list_retainer_invoices",
                                  "list_expenses", "list_purchase_orders", "list_bills",
                                  "list_vendor_credits"])
async def test_the_total_of_a_sales_list_adds_one_currency(monkeypatch, name: str) -> None:
    from tests.unit import _api_call_fakes as f

    size = OPS[name].paging.size
    pages = [_ok(_page(name, size)), _ok(_page(name, 2))]
    _, wire, _ = f.hermetic(monkeypatch, wire=f.Wire(answer=pages))
    r = await f.call(f.user(), "POST", "/connections/api/zoho_books/read",
                     body=f.read(name, total=True, sort_column="date"))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["total"] == format((size + 2) * Decimal("125.50"), "f")
    assert out["currency"] == "INR" and out["records"] == size + 2 and out["incomplete"] is False
    queries = [dict(parse_qsl(urlsplit(s.url).query)) for s in wire.sent]
    assert [q["page"] for q in queries] == ["1", "2"]
    assert all(q["per_page"] == str(size) and q["sort_column"] == "date" for q in queries)
    assert all(urlsplit(s.url).path == OPS[name].path for s in wire.sent)


@pytest.mark.parametrize("name", ["list_estimates", "list_sales_receipts", "list_credit_notes",
                                  "list_bills", "list_expenses"])
async def test_the_total_of_a_sales_list_gives_one_sum_for_each_currency(
    monkeypatch, name: str,
) -> None:
    """API-10c-P: a list of two currencies is no longer refused. It has no
    one ``total``, and each currency has its own sum (a change on purpose:
    lane API-10c-2 tested the old refusal)."""
    from tests.unit import _api_call_fakes as f

    size = OPS[name].paging.size
    pages = [_ok(_page(name, size, currency="INR")), _ok(_page(name, 1, currency="USD"))]
    f.hermetic(monkeypatch, wire=f.Wire(answer=pages))
    r = await f.call(f.user(), "POST", "/connections/api/zoho_books/read",
                     body=f.read(name, total=True))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["total"] is None and out["mixed_currency"] is True
    assert out["currencies"] == [
        {"currency": "INR", "sum": format(size * Decimal("125.50"), "f"), "records": size},
        {"currency": "USD", "sum": "125.50", "records": 1}]


@pytest.mark.parametrize("name", ["list_customer_payments", "list_vendor_payments",
                                  "list_recurring_bills", "list_recurring_expenses"])
async def test_a_total_on_the_payments_is_refused(monkeypatch, name: str) -> None:
    """API-10c-3 adds the vendor payments, the recurring bills and the
    recurring expenses (a change on purpose: the test read the customer
    payments only)."""
    from tests.unit import _api_call_fakes as f

    _, wire, _ = f.hermetic(monkeypatch)
    r = await f.call(f.user(), "POST", "/connections/api/zoho_books/read",
                     body=f.read(name, total=True))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_total"
    assert wire.sent == []
