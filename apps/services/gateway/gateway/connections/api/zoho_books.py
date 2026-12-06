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
* **The total.** The gateway total adds the ``total`` field of each invoice
  of ``list_invoices`` (§2.3). It gives one sum for each ``currency_code``.
* **The projection, the summary and the filters (API-10c-P, task 5396).**
  ``list_invoices`` keeps the 13 fields of ``_INVOICE_FIELDS`` of each row,
  reads up to 200 rows a page, and has a summary walk of ``balance`` or
  ``total`` by customer, branch, location or salesperson, with age buckets
  from ``due_date``. It takes the due-date keys of Zoho's reference and a
  closed list of ``filter_by`` words. ``get_invoice`` keeps the full record.
* **The contacts (API-10a).** ``list_contacts`` reads the customers and the
  vendors, one page at a time. Its query takes the page keys only, so the
  chat cannot send a name, a search text or a filter. Its page is smaller
  than the invoice page, because a contact carries more fields. A new op
  changes ``connect.ops_hash``, so each connected org answers
  ``operations_changed`` until an admin connects again (§2.2).

**No report op yet.** §2.10 asks whether Zoho Books has a report op, such as
profit and loss. The spec and the code name no path of such an op. So API-1
adds none, and the next slice that reads Zoho's own API page adds it as one
more class A read.

**The paths.** The spec names the invoice list op and the Books v3 API, but
no path. The paths below follow the Zoho Books v3 API. API-2 checks each path
with a test read before a connection shows "connected" (§2.1).
"""

from __future__ import annotations

from gateway.connections.api.template import (
    MAX_RAW_CAP,
    GroupBy,
    Limits,
    Operation,
    Paging,
    Projection,
    SignIn,
    Summary,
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

#: The invoice page (API-10c-P, task 5396, owner task 5428): the largest
#: ``per_page`` of ``GET /invoices`` in Zoho's reference (openapi-all.zip,
#: invoices.yml, read on 2026-12-06). The closed shape grammar has no
#: alternation, so the shape takes 1 to 999 with no leading zero, and the
#: one builder refuses each value above 200 at each call
#: (``template._size_digits_held``). The projection keeps 13 fields of each
#: invoice, so a page of 200 fits the answer cap (``test_api_projection.py``).
_PAGE_SIZE = 200
_PER_PAGE = r"[1-9]{1}[0-9]{0,2}"

#: The fields of each invoice that the gateway keeps (API-10c-P). A list row
#: of Zoho also holds the custom fields, the documents, the tags and more,
#: and a page of 49 such rows passed the cap. Zoho's reference names
#: ``location_name`` for the list row, and older orgs send ``branch_name``, so
#: the projection keeps both. A field that a row does not hold reads null.
#: ``get_invoice`` keeps the full record.
_INVOICE_FIELDS: tuple[str, ...] = (
    "invoice_id", "invoice_number", "customer_id", "customer_name", "date", "due_date",
    "status", "total", "balance", "currency_code", "branch_name", "location_name",
    "salesperson_name",
)

#: The raw page that the gateway reads before the projection. A list row with
#: many custom fields and addresses can be near 5 KiB, so 200 rows can be near
#: 1 MiB. The answer after the projection is a tenth of that, and it has the
#: answer cap of the op (1 MiB).
_INVOICE_RAW_CAP = MAX_RAW_CAP

#: The filter ``filter_by`` takes one word of this closed list. Zoho's
#: reference names ``Status.*`` and ``Date.PaymentExpectedDate`` for
#: ``GET /invoices`` (invoices.yml), and ``Type.DebitNote`` for the customer
#: debit notes (customer-debit-notes.yml, ``GET /invoices``). The gateway
#: sends the value, so a dot never comes from the chat.
_FILTER_BY: tuple[tuple[str, str], ...] = (
    ("status_all", "Status.All"),
    ("status_draft", "Status.Draft"),
    ("status_sent", "Status.Sent"),
    ("status_viewed", "Status.Viewed"),
    ("status_overdue", "Status.OverDue"),
    ("status_unpaid", "Status.Unpaid"),
    ("status_partially_paid", "Status.PartiallyPaid"),
    ("status_paid", "Status.Paid"),
    ("status_void", "Status.Void"),
    ("payment_expected_date", "Date.PaymentExpectedDate"),
    ("debit_notes", "Type.DebitNote"),
)

#: The page of ``list_contacts``. A plain contact of the list read is near
#: 1.3 KiB. Each filled custom field comes twice (``custom_fields`` and
#: ``custom_field_hash``), so a contact with five of them is near 2.8 KiB. A
#: page of 19 such contacts stays inside the answer cap of 64 KiB, and a cut
#: answer is refused, so the page must fit (review of API-10a). The size shape
#: takes 0 to 19 (the closed grammar has no number bound), and ``build``
#: refuses ``0``.
#: API-10c-P (owner task 5428) gives each page the largest page of the
#: provider. The contacts and the items have no projection yet, and a page of
#: 200 contacts with many custom fields can pass the 1 MiB cap. So they keep
#: 19 until the slice of task 5219 gives them a projection. The KG-20 graph
#: read pages the contacts by this size.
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
#: One search word: a name, a SKU part or a description word. No space, so a
#: value stays one word of one key.
_SEARCH_WORD = r"[A-Za-z0-9_\-]{2,64}"

ZOHO_BOOKS = Template(
    id="zoho_books",
    label="Zoho Books",
    summary=(
        "The invoices, the contacts and the inventory (stock levels of items and"
        " locations) of the company in Zoho Books: amounts, dates, status, customers and stock."
    ),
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
            title=(
                "List the invoices: main fields only. Filter by status, invoice date, due"
                " date or customer. For unpaid amounts by customer or by age, ask for a"
                " summary of balance."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("status", _WORD),
                ("filter_by", _WORD),
                ("date_start", _DATE),
                ("date_end", _DATE),
                ("due_date_start", _DATE),
                ("due_date_end", _DATE),
                ("due_date_before", _DATE),
                ("due_date_after", _DATE),
                ("customer_id", _NUMBER_ID),
                ("sort_column", _WORD),
                ("sort_order", _SORT_ORDER),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            total=Total(items="invoices", field="total", currency="currency_code"),
            shape_read=True,
            projection=Projection(items="invoices", fields=_INVOICE_FIELDS,
                                  raw_cap=_INVOICE_RAW_CAP, keep=("page_context",)),
            summary=Summary(
                fields=("balance", "total"),
                by=(
                    GroupBy(word="customer", key="customer_id", label="customer_name"),
                    GroupBy(word="branch", key="branch_name", label="branch_name"),
                    GroupBy(word="location", key="location_name", label="location_name"),
                    GroupBy(word="salesperson", key="salesperson_name",
                            label="salesperson_name"),
                ),
                age_from="due_date",
                currency="currency_code",
            ),
            choices=(("filter_by", _FILTER_BY),),
        ),
        Operation(
            name="get_invoice",
            method="GET",
            path="/books/v3/invoices/{invoice_id}",
            cls="A",
            title="Read one invoice, with its lines.",
            path_shapes=(("invoice_id", _NUMBER_ID),),
        ),
        Operation(
            name="list_contacts",
            method="GET",
            path="/books/v3/contacts",
            cls="A",
            title="List the contacts: the customers and the vendors, one page at a time.",
            query=(
                ("page", _PAGE),
                ("per_page", _CONTACTS_PER_PAGE),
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
    ),
    # Third-party guides give 100 calls a minute for each organization
    # (§2.10). The daily cap depends on the Zoho plan, and nobody has
    # confirmed it against Zoho's own page (an owner check, §2.3a c). 1000 is
    # a careful guess at the smallest plan, so the daily budget is 500.
    limits=Limits(per_minute=100, per_day=1000),
)

__all__ = ["ZOHO_BOOKS"]
