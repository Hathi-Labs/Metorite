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
* **The source of each op (API-10c-2, task 5219).** Each path, query key,
  list key and amount field comes from Zoho's own OpenAPI files
  (``openapi-all.zip`` of the Books v3 API, read on 2026-12-06). The comment
  of each op names its file. ``tests/unit/fixtures/zoho_books_oas_sales.json``
  holds a trimmed copy, and ``tests/unit/test_api_zoho_books_oas.py`` holds
  the template to it.
* **The scopes.** Each op maps to a scope of ``connect.ZOHO_BOOKS_SCOPES``
  through ``connect.ZOHO_BOOKS_SCOPE_OF_MODULE``. A new class A op of a
  granted scope needs no reconnect (API-10c, D-API-10).
* **The totals.** A money list op marks its amount field and its currency
  field for the gateway total (§2.3). The total refuses a list of more than
  one currency. An op whose list answer has no currency field gets no total:
  the recurring invoices (no amount either) and the customer payments.
* **The filters.** A list op takes the query keys of its OpenAPI entry that
  the chat needs, each with a closed shape. The closed grammar has no dot
  and no space, and ``QUERY_PROBES`` refuse both. So no op takes a
  ``filter_by`` value such as ``Status.Active``, and a name or a number
  filter takes one word. The one exception is the period ``filter_by`` of
  the sales receipts, such as ``ThisMonth``, which has no dot.
* **The debit notes.** Zoho keeps a customer debit note on the invoice paths
  (``customer-debit-notes.yml``). The list is ``GET /invoices`` with
  ``filter_by=Type.DebitNote``, and the read of one is ``GET /invoices/{id}``,
  with the scope of the invoices. A shape cannot pin ``Type.DebitNote``,
  because the grammar has no dot. So this file adds no debit note list.
  ``get_invoice`` reads one debit note by its id.
* **No delivery challans.** ``delivery-challans.yml`` names the scope
  ``ZohoBooks.deliverychallans.READ``. Zoho's OAuth page does not list it,
  and Zoho refuses a whole consent for one unknown scope. Task 5392 holds
  that decision.

**No report op yet.** §2.10 asks whether Zoho Books has a report op, such as
profit and loss. The spec and the code name no path of such an op. So API-1
adds none, and a later slice that reads Zoho's own API page adds it as one
more class A read.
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
#: it has no alternation. A status is a short word of lower case letters and
#: ``_``, such as ``partially_paid``. Zoho refuses a word that it does not
#: know.
_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_NUMBER_ID = r"[0-9]{1,20}"
_PAGE = r"[0-9]{1,4}"
_WORD = r"[a-z_]{1,24}"
_SORT_ORDER = r"[AD]{1}"
#: A sort column. The longest column of the OpenAPI files is
#: ``outstanding_receivable_amount`` (29 letters) of the contacts.
_COLUMN = r"[a-z_]{1,32}"
#: A period of the sales receipt ``filter_by``, such as ``ThisMonth`` or
#: ``PreviousQuarter`` (``sales-receipt.yml``). Letters only, so the values
#: with a dot (``Status.All``) stay out.
_PERIOD = r"[A-Za-z]{4,16}"

#: 49 invoices fit well inside the answer cap of 64 KiB. The page size is
#: the largest value that the size shape takes, so the gateway total (API-3)
#: can send it on each page.
_PAGE_SIZE = 49

#: The size shape takes 0 to 49. The closed grammar cannot say "1 to 49", and
#: the validator refuses a size shape that allows a number above the page
#: size. ``build`` refuses a size outside 1 to the page size at each call, so
#: it refuses ``0``.
_PER_PAGE = r"[1-4]{0,1}[0-9]{1}"

#: The page of ``list_contacts``. A plain contact of the list read is near
#: 1.3 KiB. Each filled custom field comes twice (``custom_fields`` and
#: ``custom_field_hash``), so a contact with five of them is near 2.8 KiB. A
#: page of 19 such contacts stays inside the answer cap of 64 KiB, and a cut
#: answer is refused, so the page must fit (review of API-10a). The size shape
#: takes 0 to 19 (the closed grammar has no number bound), and ``build``
#: refuses ``0``.
_CONTACTS_PAGE_SIZE = 19
_CONTACTS_PER_PAGE = r"[1]{0,1}[0-9]{1}"


#: The inventory reads (API-10c-a, task 5219, owner 2026-12-05: "read my
#: inventory levels"). Zoho's items page names ``ZohoBooks.settings.READ`` for
#: the item list and the item read (https://www.zoho.com/books/api/v3/items/,
#: read on 2026-12-05). An item of the list holds ``stock_on_hand`` and
#: ``available_stock``, and the read of one item adds ``locations`` with the
#: stock of each location. An item with custom fields is near the size of a
#: contact, so the item page is the contact page.
_ITEMS_PAGE_SIZE = _CONTACTS_PAGE_SIZE
_ITEMS_PER_PAGE = _CONTACTS_PER_PAGE
#: One search word: a name, a number such as ``INV-000123``, a SKU part or a
#: description word. No space and no dot, so a value stays one word of one
#: key. A company name with a space, ``&`` or ``'`` cannot pass, so the chat
#: sends one word of it to a ``_contains`` key.
_SEARCH_WORD = r"[A-Za-z0-9_\-]{2,64}"

#: The page sizes of the sales lists (API-10c-2). Each comes from the size of
#: one item of the example answer of the OpenAPI file, then room for custom
#: fields and long names. The answer cap is 64 KiB, and a cut answer is
#: refused, so the page must fit.
#:
#: * Estimates: 601 bytes. 49 of them are near 29 KiB.
#: * Sales orders: 688 bytes, with ``custom_fields``. A filled custom field
#:   is near 300 bytes (it comes twice, as for a contact, review of API-10a),
#:   so the page is the contact page of 19 (review of API-10c-2).
#: * Credit notes: 466 bytes. 49 are near 23 KiB.
#: * Customer payments: 381 bytes. 49 are near 19 KiB.
#: * Retainer invoices: 638 bytes. 49 are near 31 KiB.
#: * Contact persons: 411 bytes. 49 are near 20 KiB.
#: * Recurring invoices: 832 bytes, with two addresses and ``custom_fields``.
#:   A page of 39 reached the cap when the item doubled, so the page is the
#:   contact page of 19 (review of API-10c-2).
#: * Sales receipts: each item holds its ``line_items``. The receipt with no
#:   lines is near 656 bytes, and one line of the example is near 397 bytes
#:   (a description, a tax and ``tags``). A receipt of 16 lines is near
#:   7 KiB, so a page of 9 is near 63 KiB. A page of 19 broke the cap at 8
#:   lines (review of API-10c-2), and the total always sends the full page.
_RECEIPTS_PAGE_SIZE = 9
_RECEIPTS_PER_PAGE = r"[0-9]{1}"


def _word_keys(key: str, *variants: str) -> tuple[tuple[str, str], ...]:
    """*key* and each of its documented variants, each one search word."""
    return ((key, _SEARCH_WORD), *((f"{key}_{v}", _SEARCH_WORD) for v in variants))


def _date_keys(key: str, *variants: str) -> tuple[tuple[str, str], ...]:
    """*key* and each of its documented variants, each one date."""
    return ((key, _DATE), *((f"{key}_{v}", _DATE) for v in variants))


#: The name variants of a key, as the OpenAPI files name them.
_NAME_VARIANTS = ("startswith", "contains")
#: The date variants of a key, as the OpenAPI files name them.
_DATE_VARIANTS = ("start", "end", "before", "after")

ZOHO_BOOKS = Template(
    id="zoho_books",
    label="Zoho Books",
    summary=(
        "The sales and the inventory of the company in Zoho Books: invoices, estimates, sales"
        " orders, receipts, credit notes, payments, contacts and stock levels."
    ),
    hosts=tuple((region, f"https://{dc.api_host}") for region, dc in ZOHO_DATA_CENTRES.items()),
    sign_in=SignIn(kind="oauth_code", header="Authorization", scheme="Zoho-oauthtoken",
                   client="zoho"),
    context=("organization_id",),
    operations=(
        # invoices.yml, GET /invoices. ``sort_order`` is not in the file. API-1
        # shipped it, and the page_context of each answer names it.
        Operation(
            name="list_invoices",
            method="GET",
            path="/books/v3/invoices",
            cls="A",
            title=(
                "List the invoices. Filter by status, customer_id, one word of the customer name"
                " or the invoice number, the invoice date or the due date, or search_text."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("status", _WORD),
                ("date_start", _DATE),
                ("date_end", _DATE),
                ("customer_id", _NUMBER_ID),
                ("sort_column", _WORD),
                ("sort_order", _SORT_ORDER),
                ("date", _DATE),
                ("date_before", _DATE),
                ("date_after", _DATE),
                *_date_keys("due_date", *_DATE_VARIANTS),
                *_word_keys("invoice_number", *_NAME_VARIANTS),
                ("customer_name", _SEARCH_WORD),
                ("search_text", _SEARCH_WORD),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            total=Total(items="invoices", field="total", currency="currency_code"),
            shape_read=True,
        ),
        # invoices.yml, GET /invoices/{invoice_id}. customer-debit-notes.yml
        # reads a debit note on the same path, with the same scope.
        Operation(
            name="get_invoice",
            method="GET",
            path="/books/v3/invoices/{invoice_id}",
            cls="A",
            title="Read one invoice, with its lines. A customer debit note is read here too, by its id.",
            path_shapes=(("invoice_id", _NUMBER_ID),),
        ),
        # contacts.yml, GET /contacts.
        Operation(
            name="list_contacts",
            method="GET",
            path="/books/v3/contacts",
            cls="A",
            title=(
                "List the contacts: each customer and each vendor. Filter by contact_type,"
                " one word of the contact name or the company name, or search_text."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _CONTACTS_PER_PAGE),
                ("contact_type", _WORD),
                *_word_keys("contact_name", *_NAME_VARIANTS),
                *_word_keys("company_name", *_NAME_VARIANTS),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_CONTACTS_PAGE_SIZE),
        ),
        Operation(
            name="list_items",
            method="GET",
            path="/books/v3/items",
            cls="A",
            title=(
                "List the inventory items with their stock levels: stock on hand and available stock,"
                " one page at a time. Filter by one search word of the name or"
                " the description, and sort by name, rate or tax_name."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _ITEMS_PER_PAGE),
                ("search_text", _SEARCH_WORD),
                ("name_contains", _SEARCH_WORD),
                ("sort_column", _WORD),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_ITEMS_PAGE_SIZE),
        ),
        Operation(
            name="get_item",
            method="GET",
            path="/books/v3/items/{item_id}",
            cls="A",
            title="Read one inventory item, with its stock levels at each location.",
            path_shapes=(("item_id", _NUMBER_ID),),
        ),
        Operation(
            name="list_locations",
            method="GET",
            path="/books/v3/locations",
            cls="A",
            title="List the inventory locations (warehouses) of the organization.",
        ),
        # contacts.yml, GET /contacts/{contact_id}.
        Operation(
            name="get_contact",
            method="GET",
            path="/books/v3/contacts/{contact_id}",
            cls="A",
            title="Read one contact, with its addresses, its balances and its contact persons.",
            path_shapes=(("contact_id", _NUMBER_ID),),
        ),
        # contact-persons.yml, GET /contacts/{contact_id}/contactpersons.
        Operation(
            name="list_contact_persons",
            method="GET",
            path="/books/v3/contacts/{contact_id}/contactpersons",
            cls="A",
            title="List the contact persons of one contact, one page at a time.",
            path_shapes=(("contact_id", _NUMBER_ID),),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
        ),
        # contact-persons.yml,
        # GET /contacts/{contact_id}/contactpersons/{contact_person_id}.
        Operation(
            name="get_contact_person",
            method="GET",
            path="/books/v3/contacts/{contact_id}/contactpersons/{contact_person_id}",
            cls="A",
            title="Read one contact person of one contact.",
            path_shapes=(("contact_id", _NUMBER_ID), ("contact_person_id", _NUMBER_ID)),
        ),
        # estimates.yml, GET /estimates.
        Operation(
            name="list_estimates",
            method="GET",
            path="/books/v3/estimates",
            cls="A",
            title=(
                "List the estimates (quotes). Filter by status, customer_id, one word of the"
                " customer name or the estimate number, the date or the expiry date, or search_text."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("status", _WORD),
                ("customer_id", _NUMBER_ID),
                ("customer_name", _SEARCH_WORD),
                *_word_keys("estimate_number", *_NAME_VARIANTS),
                *_date_keys("date", *_DATE_VARIANTS),
                *_date_keys("expiry_date", *_DATE_VARIANTS),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            total=Total(items="estimates", field="total", currency="currency_code"),
        ),
        # estimates.yml, GET /estimates/{estimate_id}.
        Operation(
            name="get_estimate",
            method="GET",
            path="/books/v3/estimates/{estimate_id}",
            cls="A",
            title="Read one estimate, with its lines.",
            path_shapes=(("estimate_id", _NUMBER_ID),),
        ),
        # sales-order.yml, GET /salesorders.
        Operation(
            name="list_sales_orders",
            method="GET",
            path="/books/v3/salesorders",
            cls="A",
            title=(
                "List the sales orders. Filter by status, customer_id, one word of the customer"
                " name or the order number, the date or the shipment date, or search_text."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _CONTACTS_PER_PAGE),
                ("status", _WORD),
                ("customer_id", _NUMBER_ID),
                *_word_keys("customer_name", *_NAME_VARIANTS),
                *_word_keys("salesorder_number", *_NAME_VARIANTS),
                *_date_keys("date", *_DATE_VARIANTS),
                *_date_keys("shipment_date", *_DATE_VARIANTS),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_CONTACTS_PAGE_SIZE),
            total=Total(items="salesorders", field="total", currency="currency_code"),
        ),
        # sales-order.yml, GET /salesorders/{salesorder_id}.
        Operation(
            name="get_sales_order",
            method="GET",
            path="/books/v3/salesorders/{salesorder_id}",
            cls="A",
            title="Read one sales order, with its lines.",
            path_shapes=(("salesorder_id", _NUMBER_ID),),
        ),
        # sales-receipt.yml, GET /salesreceipts. The scope is the invoices scope.
        Operation(
            name="list_sales_receipts",
            method="GET",
            path="/books/v3/salesreceipts",
            cls="A",
            title=(
                "List the sales receipts. Filter by customer_id, one word of the receipt number,"
                " the date, or a period in filter_by such as ThisMonth or PreviousYear."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _RECEIPTS_PER_PAGE),
                ("customer_id", _NUMBER_ID),
                *_word_keys("receipt_number", *_NAME_VARIANTS),
                *_date_keys("date", *_DATE_VARIANTS),
                ("filter_by", _PERIOD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_RECEIPTS_PAGE_SIZE),
            total=Total(items="salesreceipts", field="total", currency="currency_code"),
        ),
        # sales-receipt.yml, GET /salesreceipts/{sales_receipt_id}.
        Operation(
            name="get_sales_receipt",
            method="GET",
            path="/books/v3/salesreceipts/{sales_receipt_id}",
            cls="A",
            title="Read one sales receipt, with its lines.",
            path_shapes=(("sales_receipt_id", _NUMBER_ID),),
        ),
        # recurring-invoices.yml, GET /recurringinvoices. Its list item has no
        # amount field, so it has no total.
        Operation(
            name="list_recurring_invoices",
            method="GET",
            path="/books/v3/recurringinvoices",
            cls="A",
            title=(
                "List the recurring invoice profiles. Filter by status, customer_id, one word of"
                " the profile name or the customer name, the start or end date, or search_text."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _CONTACTS_PER_PAGE),
                ("status", _WORD),
                ("customer_id", _NUMBER_ID),
                ("recurrence_name", _SEARCH_WORD),
                ("customer_name", _SEARCH_WORD),
                ("start_date", _DATE),
                ("end_date", _DATE),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_CONTACTS_PAGE_SIZE),
        ),
        # recurring-invoices.yml, GET /recurringinvoices/{recurring_invoice_id}.
        Operation(
            name="get_recurring_invoice",
            method="GET",
            path="/books/v3/recurringinvoices/{recurring_invoice_id}",
            cls="A",
            title="Read one recurring invoice profile, with its lines and its schedule.",
            path_shapes=(("recurring_invoice_id", _NUMBER_ID),),
        ),
        # credit-notes.yml, GET /creditnotes. The file types ``creditnotes`` as
        # one object. The total takes a list only, so it refuses each other
        # answer with ``not_a_list`` and adds nothing.
        Operation(
            name="list_credit_notes",
            method="GET",
            path="/books/v3/creditnotes",
            cls="A",
            title=(
                "List the credit notes. Filter by status, customer_id, one word of the customer"
                " name or the credit note number, the date, or search_text."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("status", _WORD),
                ("customer_id", _NUMBER_ID),
                ("customer_name", _SEARCH_WORD),
                ("creditnote_number", _SEARCH_WORD),
                *_date_keys("date", *_DATE_VARIANTS),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            total=Total(items="creditnotes", field="total", currency="currency_code"),
        ),
        # credit-notes.yml, GET /creditnotes/{creditnote_id}.
        Operation(
            name="get_credit_note",
            method="GET",
            path="/books/v3/creditnotes/{creditnote_id}",
            cls="A",
            title="Read one credit note, with its lines.",
            path_shapes=(("creditnote_id", _NUMBER_ID),),
        ),
        # customer-payments.yml, GET /customerpayments. Its list item has
        # ``amount`` but no currency field, so it has no total.
        Operation(
            name="list_customer_payments",
            method="GET",
            path="/books/v3/customerpayments",
            cls="A",
            title=(
                "List the payments that customers made. Filter by customer_id, one word of the"
                " customer name, the payment date, or search_text."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("customer_id", _NUMBER_ID),
                *_word_keys("customer_name", *_NAME_VARIANTS),
                ("date", _DATE),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
        ),
        # customer-payments.yml, GET /customerpayments/{payment_id}.
        Operation(
            name="get_customer_payment",
            method="GET",
            path="/books/v3/customerpayments/{payment_id}",
            cls="A",
            title="Read one customer payment, with the invoices that it pays.",
            path_shapes=(("payment_id", _NUMBER_ID),),
        ),
        # retainer-invoices.yml, GET /retainerinvoices. The scope is the
        # invoices scope. Each of its filter_by values holds a dot.
        Operation(
            name="list_retainer_invoices",
            method="GET",
            path="/books/v3/retainerinvoices",
            cls="A",
            title="List the retainer invoices (advance payments), one page at a time, sorted by sort_column.",
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("sort_column", _COLUMN),
                ("sort_order", _SORT_ORDER),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            total=Total(items="retainerinvoices", field="total", currency="currency_code"),
        ),
        # retainer-invoices.yml, GET /retainerinvoices/{retainerinvoice_id}.
        Operation(
            name="get_retainer_invoice",
            method="GET",
            path="/books/v3/retainerinvoices/{retainerinvoice_id}",
            cls="A",
            title="Read one retainer invoice, with its lines.",
            path_shapes=(("retainerinvoice_id", _NUMBER_ID),),
        ),
    ),
    # Third-party guides give 100 calls a minute for each organization
    # (§2.10). The daily cap depends on the Zoho plan, and nobody has
    # confirmed it against Zoho's own page (an owner check, §2.3a c). 1000 is
    # a careful guess at the smallest plan, so the daily budget is 500.
    limits=Limits(per_minute=100, per_day=1000),
)

__all__ = ["ZOHO_BOOKS"]
