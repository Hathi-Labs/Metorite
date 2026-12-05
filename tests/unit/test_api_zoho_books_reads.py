"""API-10c (task 5219): every Zoho Books read, one list op and one get op a module.

Spec: ``project-docs/specs/api_connections.md`` §2.10 and the API-10c rows of
§4.0. The paths, the query keys and the scopes come from Zoho's OpenAPI
documents (``openapi-all.zip``, its sha256 is in §2.10). :data:`DOCUMENTED`
is a copy of the scope that those documents name for each GET path. A new op
needs a row here, so a reviewer checks its scope against the documents.

No op of this file has had a live read. Each test is hermetic.

Mutation table. Each row was made by hand on 2026-12-05, and the named test
failed.

| # | Mutation | Test that fails |
|---|---|---|
| R1 | ``ZOHO_BOOKS_SCOPE_OF_MODULE["items"]`` is ``contacts`` | ``test_each_op_has_the_scope_that_zoho_documents`` |
| R2 | ``list_bills`` takes the key ``accept`` | ``test_no_op_reads_a_file_and_none_takes_accept_or_print`` |
| R3 | ``list_bills`` loses its total mark | ``test_the_money_lists_carry_a_one_currency_total`` |
| R4 | ``find_for`` sorts ties by name again | ``test_find_keeps_the_most_used_ops_first`` |
"""

from __future__ import annotations

import re
from typing import Any

import pytest

pytest.importorskip("gateway.connections.api", reason="gateway not installed")

from acb_skills import server_brief
from gateway.connections import api as api_templates
from gateway.connections.api import connect
from gateway.connections.api.template import build
from gateway.connections.api.zoho_books import ZOHO_BOOKS

from tests.unit import _api_call_fakes as f

S = "ZohoBooks.{}.READ".format

#: The scope that Zoho's OpenAPI documents name for each GET path of the
#: template, copied by hand on 2026-12-05.
DOCUMENTED: dict[str, str] = {
    "/invoices": S("invoices"), "/invoices/{invoice_id}": S("invoices"),
    "/contacts": S("contacts"), "/contacts/{contact_id}": S("contacts"),
    "/bills": S("bills"), "/bills/{bill_id}": S("bills"),
    "/expenses": S("expenses"), "/expenses/{expense_id}": S("expenses"),
    "/customerpayments": S("customerpayments"),
    "/customerpayments/{payment_id}": S("customerpayments"),
    "/vendorpayments": S("vendorpayments"), "/vendorpayments/{payment_id}": S("vendorpayments"),
    "/estimates": S("estimates"), "/estimates/{estimate_id}": S("estimates"),
    "/salesorders": S("salesorders"), "/salesorders/{salesorder_id}": S("salesorders"),
    "/purchaseorders": S("purchaseorders"),
    "/purchaseorders/{purchaseorder_id}": S("purchaseorders"),
    "/items": S("settings"), "/items/{item_id}": S("settings"),
    "/creditnotes": S("creditnotes"), "/creditnotes/{creditnote_id}": S("creditnotes"),
    "/vendorcredits": S("debitnotes"), "/vendorcredits/{vendor_credit_id}": S("debitnotes"),
    "/bankaccounts": S("banking"), "/bankaccounts/{account_id}": S("banking"),
    "/banktransactions": S("banking"), "/banktransactions/{bank_transaction_id}": S("banking"),
    "/chartofaccounts": S("accountants"), "/chartofaccounts/{account_id}": S("accountants"),
    "/journals": S("accountants"), "/journals/{journal_id}": S("accountants"),
    "/projects": S("projects"), "/projects/{project_id}": S("projects"),
    "/projects/timeentries": S("projects"),
    "/projects/timeentries/{time_entry_id}": S("projects"),
    "/contacts/{contact_id}/incomeandexpense": S("contacts"),
    "/contacts/{contact_id}/profitandloss": S("contacts"),
    "/contacts/{contact_id}/contactpersons": S("contacts"),
    "/contacts/{contact_id}/contactpersons/{contact_person_id}": S("contacts"),
    "/recurringinvoices": S("invoices"),
    "/recurringinvoices/{recurring_invoice_id}": S("invoices"),
    "/recurringexpenses": S("expenses"),
    "/recurringexpenses/{recurring_expense_id}": S("expenses"),
    "/recurringbills": S("bills"), "/recurring_bills/{recurring_bill_id}": S("bills"),
    "/retainerinvoices": S("invoices"), "/retainerinvoices/{retainerinvoice_id}": S("invoices"),
    "/salesreceipts": S("invoices"), "/salesreceipts/{sales_receipt_id}": S("invoices"),
    "/users": S("settings"), "/users/{user_id}": S("settings"),
    "/settings/taxes": S("settings"), "/settings/taxes/{tax_id}": S("settings"),
    "/settings/currencies": S("settings"), "/settings/currencies/{currency_id}": S("settings"),
}

#: The list ops with a total mark: the list key, and the documented amount
#: field. Each documented item also holds ``currency_code``.
TOTALS: dict[str, tuple[str, str]] = {
    "list_invoices": ("invoices", "total"),
    "list_bills": ("bills", "total"),
    "list_expenses": ("expenses", "total"),
    "list_estimates": ("estimates", "total"),
    "list_sales_orders": ("salesorders", "total"),
    "list_purchase_orders": ("purchaseorders", "total"),
    "list_vendor_credits": ("vendorcredits", "total"),
    "list_recurring_expenses": ("recurring_expenses", "total"),
    "list_retainer_invoices": ("retainerinvoices", "total"),
    "list_sales_receipts": ("salesreceipts", "total"),
}

_FILE_WORDS = re.compile(r"attachment|pdf|print|email|document", re.IGNORECASE)


def _rel(path: str) -> str:
    return path.removeprefix("/books/v3")


def test_each_op_is_a_documented_read() -> None:
    ops = ZOHO_BOOKS.operations
    assert len(ops) == 56
    assert {_rel(op.path) for op in ops} == set(DOCUMENTED)
    assert all(op.cls == "A" and op.method == "GET" for op in ops)


def test_each_module_has_one_list_and_one_get() -> None:
    """Each list op has a get op under its path. Zoho documents the get of a
    recurring bill under ``/recurring_bills``, and the two contact reports
    have no list."""
    lists = [op for op in ZOHO_BOOKS.operations if op.name.startswith("list_")]
    gets = [op for op in ZOHO_BOOKS.operations if op.name.startswith("get_")]
    assert (len(lists), len(gets)) == (27, 29)
    for op in lists:
        under = "/books/v3/recurring_bills" if op.name == "list_recurring_bills" else op.path
        assert any(g.path.startswith(under + "/{") and g.path.count("{") == op.path.count("{") + 1
                   for g in gets), op.name


def test_each_op_has_the_scope_that_zoho_documents() -> None:
    for op in ZOHO_BOOKS.operations:
        documented = DOCUMENTED[_rel(op.path)]
        assert connect.op_scope(ZOHO_BOOKS, op) == documented, op.name
        assert documented in connect.ZOHO_BOOKS_SCOPES, op.name
    assert connect.scoped(ZOHO_BOOKS)


@pytest.mark.parametrize("template", list(api_templates.TEMPLATES.values()), ids=lambda t: t.id)
def test_no_op_reads_a_file_and_none_takes_accept_or_print(template: Any) -> None:
    """No op reads an attachment, a PDF, a print, an email or a document, and
    no op takes ``accept`` (a PDF answer) or ``print``."""
    for op in template.operations:
        assert not _FILE_WORDS.search(op.path), op.name
        keys = {k for k, _ in op.query}
        assert not keys & {"accept", "print"}, op.name


def test_each_list_pages_and_fits_the_answer_cap() -> None:
    for op in ZOHO_BOOKS.operations:
        if not op.name.startswith("list_"):
            assert op.paging is None and op.query == (), op.name
            continue
        assert op.paging is not None, op.name
        assert (op.paging.page_key, op.paging.size_key) == ("page", "per_page")
        assert op.paging.size == (49 if op.name == "list_invoices" else 19), op.name
        with pytest.raises(Exception):  # noqa: B017 - BadCall of the size
            build(ZOHO_BOOKS, op.name, {"per_page": op.paging.size + 1,
                                        **{k: "1" for k, _ in op.path_shapes}})


def test_the_money_lists_carry_a_one_currency_total() -> None:
    found = {op.name: (op.total.items, op.total.field) for op in ZOHO_BOOKS.operations
             if op.total is not None}
    assert found == TOTALS
    for name in TOTALS:
        op = ZOHO_BOOKS.op(name)
        assert op is not None and op.total is not None and op.total.currency == "currency_code"


def test_the_organization_id_stays_a_context_key() -> None:
    for op in ZOHO_BOOKS.operations:
        args = {k: "1" for k, _ in op.path_shapes}
        args["organization_id"] = "60001"
        with pytest.raises(Exception) as caught:  # noqa: B017
            build(ZOHO_BOOKS, op.name, args)
        assert getattr(caught.value, "why", "") == "context", op.name


def test_the_brief_names_every_op_and_the_most_used_first() -> None:
    names = [op.name for op in ZOHO_BOOKS.operations]
    assert names[:8] == ["list_invoices", "get_invoice", "list_contacts", "get_contact",
                         "list_bills", "get_bill", "list_expenses", "get_expense"]
    brief = server_brief.api_brief(ZOHO_BOOKS.label, ZOHO_BOOKS.id, ZOHO_BOOKS.summary,
                                   names, first_party=True)
    assert "more (api_find_operations" not in brief
    assert all(name in brief for name in names)


async def test_find_keeps_the_most_used_ops_first(monkeypatch: pytest.MonkeyPatch) -> None:
    f.hermetic(monkeypatch)
    found = await f.call(f.user(), "GET", "/connections/api/zoho_books/ops")
    assert found.status_code == 200, found.text
    names = [o["op"] for o in found.json()["operations"]]
    assert names == [op.name for op in ZOHO_BOOKS.operations][:20]
    unpaid = await f.call(f.user(), "GET", "/connections/api/zoho_books/ops",
                          params={"q": "unpaid bills"})
    assert [o["op"] for o in unpaid.json()["operations"]][0] == "list_bills"
    named = await f.call(f.user(), "GET", "/connections/api/zoho_books/ops",
                         params={"q": "find customer by name"})
    assert [o["op"] for o in named.json()["operations"]][0] == "list_contacts"


async def test_a_row_of_the_first_consent_reads_invoices_and_not_bills(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A row with two scopes runs ``list_invoices``. ``list_bills`` answers
    409 ``needs_reconnect`` and sends nothing (D-API-10)."""
    import dataclasses

    rows, wire, _ = f.hermetic(monkeypatch)
    rows.put(f.ORG_A, dataclasses.replace(
        f.credential(), scopes=("ZohoBooks.settings.READ", "ZohoBooks.invoices.READ")))
    r = await f.call(f.user(), "POST", "/connections/api/zoho_books/read",
                     body=f.read("list_bills"))
    assert (r.status_code, r.json()["detail"]) == (409, {"code": "needs_reconnect"})
    assert wire.sent == []
    r = await f.call(f.user(), "POST", "/connections/api/zoho_books/read",
                     body=f.read("list_invoices"))
    assert r.status_code == 200, r.text
    assert len(wire.sent) == 1
