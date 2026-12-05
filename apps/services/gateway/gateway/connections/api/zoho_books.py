"""The Zoho Books template, the first T1 template (API-1, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.10. Task 3749 owns the
books connectors. This file only names what the mechanism carries.

* **Hosts.** Each host comes from ``ZOHO_DATA_CENTRES``, the one list of Zoho
  hosts. This file names no Zoho host of its own.
* **Sign-in.** The CRM's Zoho client, with the scheme ``Zoho-oauthtoken``.
  API-2 checks that the client may ask for the Books read scopes.
* **Context.** The gateway sets ``organization_id`` on each call. An argument
  that names it is refused.
* **Reads only.** Each op is class A. Writes wait for D-API-4.
* **Every read (API-10c, task 5219).** One list op and one get op for each
  Books v3 read module that Zoho's own OpenAPI documents name, and that a
  scope of ``connect.ZOHO_BOOKS_SCOPES`` covers. Each path and each query key
  is copied from those documents (the source and its sha256 are in §2.10).
  No op reads an attachment, a PDF, a print, an email or a document, and no
  op takes the ``accept`` or the ``print`` key (``test_api_templates.py``).
* **The order.** The most used ops come first, because the chat brief names
  the ops in this order up to ``server_brief.API_OPS_CHARS``, and the find
  route lists ties in this order.
* **The query.** Each list op takes a closed list of the documented keys,
  each with a shape. A search text is one word: the closed shape grammar has
  no space. ``organization_id`` stays a context key that the gateway sets.
* **The pages.** ``list_invoices`` keeps 49 and ``list_contacts`` keeps 19
  (review of API-10a). Each other list takes 19, because a cut answer of 64
  KiB fails closed and nobody measured those pages.
* **The totals.** A list op whose documented item has an amount field AND
  ``currency_code`` carries a total mark. The gateway total refuses a list of
  more than one currency. The bank transactions mix deposits and
  withdrawals, so their list carries no mark.

A new op changes ``connect.ops_hash``. For this scoped template, a class A op
asks no new approval (D-API-10, ``connect.ops_approved``). No op of API-10c
has had a live read.
"""

from __future__ import annotations

from gateway.connections.api.template import (
    Limits,
    Operation,
    Paging,
    SignIn,
    Template,
    Total,
)
from gateway.crm_sources.zoho.auth import ZOHO_DATA_CENTRES

#: The shapes of the query values. Each one fits the closed shape grammar, so
#: it has no alternation. A status or a sort column is a short word of lower
#: case letters and ``_``, such as ``partially_paid`` or ``due_date``. Zoho
#: refuses a word that it does not know.
_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_NUMBER_ID = r"[0-9]{1,20}"
_PAGE = r"[0-9]{1,4}"
_WORD = r"[a-z_]{1,24}"
_SORT_ORDER = r"[AD]{1}"
#: A status that can hold a hyphen, such as ``non-billable`` of an expense.
_STATUS = r"[a-z_\-]{1,24}"
#: One search word. Zoho takes at most 100 characters. The closed grammar
#: has no space, so a search of two words is refused before any call.
_SEARCH = r"[A-Za-z0-9_\-]{1,100}"

#: 49 invoices fit well inside the answer cap of 64 KiB. The page size is
#: the largest value that the size shape takes, so the gateway total (API-3)
#: can send it on each page.
_PAGE_SIZE = 49

#: The size shape takes 0 to 49. The closed grammar cannot say "1 to 49", and
#: the validator refuses a size shape that allows a number above the page
#: size. ``build`` refuses a size outside 1 to the page size at each call, so
#: it refuses ``0``.
_PER_PAGE = r"[1-4]{0,1}[0-9]{1}"

#: The page of each other list. A plain contact of the list read is near 1.3
#: KiB. Each filled custom field comes twice (``custom_fields`` and
#: ``custom_field_hash``), so a contact with five of them is near 2.8 KiB. A
#: page of 19 such rows stays inside the answer cap of 64 KiB, and a cut
#: answer is refused, so the page must fit (review of API-10a). The size
#: shape takes 0 to 19 (the closed grammar has no number bound), and
#: ``build`` refuses ``0``.
_SMALL_PAGE_SIZE = 19
_SMALL_PER_PAGE = r"[1]{0,1}[0-9]{1}"

_ROOT = "/books/v3"


def _list(name: str, path: str, title: str, *keys: tuple[str, str],
          items: str = "", field: str = "total") -> Operation:
    """A paged list op of 19 rows. *items* names the list key of a total."""
    return Operation(
        name=name, method="GET", path=f"{_ROOT}{path}", cls="A", title=title,
        path_shapes=tuple((k, _NUMBER_ID) for k in _placeholders(path)),
        query=(("page", _PAGE), ("per_page", _SMALL_PER_PAGE), *keys),
        paging=Paging(page_key="page", size_key="per_page", size=_SMALL_PAGE_SIZE),
        total=Total(items=items, field=field, currency="currency_code") if items else None,
    )


def _get(name: str, path: str, title: str) -> Operation:
    """A read of one record. Each placeholder is a Zoho id of digits."""
    return Operation(
        name=name, method="GET", path=f"{_ROOT}{path}", cls="A", title=title,
        path_shapes=tuple((k, _NUMBER_ID) for k in _placeholders(path)),
    )


def _placeholders(path: str) -> list[str]:
    return [s[1:-1] for s in path.split("/") if s.startswith("{")]


_STATUS_KEY = ("status", _WORD)
_SEARCH_KEY = ("search_text", _SEARCH)
_SORT_KEY = ("sort_column", _WORD)
_FROM = ("date_start", _DATE)
_TO = ("date_end", _DATE)
_CUSTOMER = ("customer_id", _NUMBER_ID)
_VENDOR = ("vendor_id", _NUMBER_ID)

ZOHO_BOOKS = Template(
    id="zoho_books",
    label="Zoho Books",
    summary=("The books of the company in Zoho Books: invoices, bills, expenses, payments, "
             "customers, vendors, orders, items, bank, accounts, journals, projects and time."),
    hosts=tuple((region, f"https://{dc.api_host}") for region, dc in ZOHO_DATA_CENTRES.items()),
    sign_in=SignIn(kind="oauth_code", header="Authorization", scheme="Zoho-oauthtoken",
                   client="zoho"),
    context=("organization_id",),
    operations=(
        Operation(
            name="list_invoices",
            method="GET",
            path="/books/v3/invoices",
            cls="A",
            title=("List the invoices of the customers: unpaid, overdue or paid invoices, "
                   "by date, due date, status or customer."),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                _STATUS_KEY,
                _FROM,
                _TO,
                ("due_date_start", _DATE),
                ("due_date_end", _DATE),
                _CUSTOMER,
                _SEARCH_KEY,
                _SORT_KEY,
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            total=Total(items="invoices", field="total", currency="currency_code"),
            shape_read=True,
        ),
        _get("get_invoice", "/invoices/{invoice_id}", "Read one invoice, with its lines."),
        _list("list_contacts", "/contacts",
              "Find a customer or a vendor by name, or list the contacts: customers and vendors.",
              ("contact_type", _WORD), _SEARCH_KEY, _SORT_KEY),
        _get("get_contact", "/contacts/{contact_id}",
             "Read one customer or vendor, with the amounts that they owe or that are owed."),
        _list("list_bills", "/bills",
              "List the bills of the vendors: unpaid, overdue or paid bills, by date, due date or vendor.",
              _STATUS_KEY, _FROM, _TO, ("due_date_start", _DATE), ("due_date_end", _DATE),
              _VENDOR, _SEARCH_KEY, _SORT_KEY, ("sort_order", _SORT_ORDER), items="bills"),
        _get("get_bill", "/bills/{bill_id}", "Read one vendor bill, with its lines."),
        _list("list_expenses", "/expenses",
              "List the expenses: spend by date, status, customer, vendor or project.",
              ("status", _STATUS), _FROM, _TO, _CUSTOMER, _VENDOR, ("project_id", _NUMBER_ID),
              _SEARCH_KEY, _SORT_KEY, items="expenses"),
        _get("get_expense", "/expenses/{expense_id}", "Read one expense."),
        _list("list_customer_payments", "/customerpayments",
              "List the payments that customers made: money received, by date or customer.",
              ("date", _DATE), _CUSTOMER, _SEARCH_KEY, _SORT_KEY),
        _get("get_customer_payment", "/customerpayments/{payment_id}",
             "Read one payment that a customer made."),
        _list("list_vendor_payments", "/vendorpayments",
              "List the payments made to vendors: money paid out, by date or vendor.",
              _FROM, _TO, _VENDOR, _SEARCH_KEY, _SORT_KEY),
        _get("get_vendor_payment", "/vendorpayments/{payment_id}",
             "Read one payment made to a vendor."),
        _list("list_estimates", "/estimates",
              "List the estimates and quotes sent to customers, by status, date or customer.",
              _STATUS_KEY, _FROM, _TO, _CUSTOMER, _SEARCH_KEY, _SORT_KEY, items="estimates"),
        _get("get_estimate", "/estimates/{estimate_id}", "Read one estimate or quote, with its lines."),
        _list("list_sales_orders", "/salesorders",
              "List the sales orders of the customers, by status, date or customer.",
              _STATUS_KEY, _FROM, _TO, _CUSTOMER, _SEARCH_KEY, _SORT_KEY, items="salesorders"),
        _get("get_sales_order", "/salesorders/{salesorder_id}", "Read one sales order, with its lines."),
        _list("list_purchase_orders", "/purchaseorders",
              "List the purchase orders sent to vendors, by status, date or vendor.",
              _STATUS_KEY, _FROM, _TO, _VENDOR, _SEARCH_KEY, _SORT_KEY, items="purchaseorders"),
        _get("get_purchase_order", "/purchaseorders/{purchaseorder_id}",
             "Read one purchase order, with its lines."),
        _list("list_items", "/items",
              "List the items: the products and the services that the company sells or buys, with prices.",
              _SEARCH_KEY, _SORT_KEY),
        _get("get_item", "/items/{item_id}", "Read one product or service item."),
        _list("list_credit_notes", "/creditnotes",
              "List the credit notes given to customers, by status, date or customer.",
              _STATUS_KEY, _FROM, _TO, _CUSTOMER, _SEARCH_KEY, _SORT_KEY),
        _get("get_credit_note", "/creditnotes/{creditnote_id}", "Read one customer credit note."),
        _list("list_vendor_credits", "/vendorcredits",
              "List the vendor credits: the credits that vendors gave, by status or date.",
              _STATUS_KEY, _FROM, _TO, _SEARCH_KEY, _SORT_KEY, items="vendorcredits"),
        _get("get_vendor_credit", "/vendorcredits/{vendor_credit_id}", "Read one vendor credit."),
        _list("list_bank_accounts", "/bankaccounts",
              "List the bank and card accounts, with their balances.", _SORT_KEY),
        _get("get_bank_account", "/bankaccounts/{account_id}", "Read one bank or card account."),
        _list("list_bank_transactions", "/banktransactions",
              "List the bank transactions: deposits and withdrawals, by account, date, type or status.",
              ("account_id", _NUMBER_ID), ("transaction_type", _WORD), _FROM, _TO, _STATUS_KEY,
              _SEARCH_KEY, _SORT_KEY),
        _get("get_bank_transaction", "/banktransactions/{bank_transaction_id}",
             "Read one bank transaction."),
        _list("list_chart_of_accounts", "/chartofaccounts",
              "List the chart of accounts: the ledger accounts of the books.", _SEARCH_KEY, _SORT_KEY),
        _get("get_chart_of_account", "/chartofaccounts/{account_id}", "Read one ledger account."),
        _list("list_journals", "/journals",
              "List the manual journals, by date, status, account, customer, vendor or project.",
              _FROM, _TO, _STATUS_KEY, _CUSTOMER, _VENDOR, ("account_id", _NUMBER_ID),
              ("project_id", _NUMBER_ID), _SEARCH_KEY, _SORT_KEY),
        _get("get_journal", "/journals/{journal_id}", "Read one manual journal, with its lines."),
        _list("list_projects", "/projects", "List the projects, by customer.", _CUSTOMER, _SORT_KEY),
        _get("get_project", "/projects/{project_id}", "Read one project."),
        _list("list_time_entries", "/projects/timeentries",
              "List the time entries: the hours logged, by date, project or user.",
              ("from_date", _DATE), ("to_date", _DATE), ("project_id", _NUMBER_ID),
              ("user_id", _NUMBER_ID), _SORT_KEY),
        _get("get_time_entry", "/projects/timeentries/{time_entry_id}", "Read one time entry."),
        _get("get_contact_income_and_expense", "/contacts/{contact_id}/incomeandexpense",
             "Read the income and the expense of one customer or vendor."),
        _get("get_contact_profit_and_loss", "/contacts/{contact_id}/profitandloss",
             "Read the profit and loss of one customer or vendor."),
        _list("list_contact_persons", "/contacts/{contact_id}/contactpersons",
              "List the contact persons of one customer or vendor."),
        _get("get_contact_person", "/contacts/{contact_id}/contactpersons/{contact_person_id}",
             "Read one contact person of a customer or vendor."),
        _list("list_recurring_invoices", "/recurringinvoices",
              "List the recurring invoices, by status or customer.",
              _STATUS_KEY, _CUSTOMER, _SEARCH_KEY, _SORT_KEY),
        _get("get_recurring_invoice", "/recurringinvoices/{recurring_invoice_id}",
             "Read one recurring invoice."),
        _list("list_recurring_expenses", "/recurringexpenses",
              "List the recurring expenses, by status or customer.",
              _STATUS_KEY, _CUSTOMER, _SEARCH_KEY, _SORT_KEY, items="recurring_expenses"),
        _get("get_recurring_expense", "/recurringexpenses/{recurring_expense_id}",
             "Read one recurring expense."),
        _list("list_recurring_bills", "/recurringbills",
              "List the recurring bills of the vendors, by status or vendor.", _STATUS_KEY, _VENDOR),
        _get("get_recurring_bill", "/recurring_bills/{recurring_bill_id}",
             "Read one recurring bill."),
        _list("list_retainer_invoices", "/retainerinvoices",
              "List the retainer invoices: the advance invoices of the customers.",
              _SORT_KEY, ("sort_order", _SORT_ORDER), items="retainerinvoices"),
        _get("get_retainer_invoice", "/retainerinvoices/{retainerinvoice_id}",
             "Read one retainer invoice."),
        _list("list_sales_receipts", "/salesreceipts",
              "List the sales receipts: the sales paid at once, by date or customer.",
              _CUSTOMER, _FROM, _TO, _SORT_KEY, items="salesreceipts"),
        _get("get_sales_receipt", "/salesreceipts/{sales_receipt_id}", "Read one sales receipt."),
        _list("list_users", "/users", "List the users of the books.", _SORT_KEY),
        _get("get_user", "/users/{user_id}", "Read one user of the books."),
        _list("list_taxes", "/settings/taxes", "List the taxes and their rates."),
        _get("get_tax", "/settings/taxes/{tax_id}", "Read one tax."),
        _list("list_currencies", "/settings/currencies",
              "List the currencies of the books, with their exchange rates."),
        _get("get_currency", "/settings/currencies/{currency_id}", "Read one currency."),
    ),
    # Third-party guides give 100 calls a minute for each organization
    # (§2.10). The daily cap depends on the Zoho plan, and nobody has
    # confirmed it against Zoho's own page (an owner check, §2.3a c). 1000 is
    # a careful guess at the smallest plan, so the daily budget is 500.
    limits=Limits(per_minute=100, per_day=1000),
)

__all__ = ["ZOHO_BOOKS"]
