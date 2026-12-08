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
  field for the gateway total (§2.3). The total gives one sum for each
  currency (API-10c-P). An op whose list answer has no currency field gets
  no total: the recurring invoices (no amount either) and the customer
  payments. API-10c-3 adds the vendor payments (no currency field) and the
  recurring bills (no amount). The recurring expenses have an amount of one
  cycle, and two profiles can have two cycles, so they have no total either.
* **The projection and the summary (API-10c-P, task 5396).**
  ``list_invoices`` keeps the 13 fields of ``_INVOICE_FIELDS`` of each row,
  reads up to 200 rows a page, and has a summary walk of ``balance`` or
  ``total`` by customer, branch, location or salesperson, with age buckets
  from ``due_date``. API-10c-2 gives each sales list a projection too, and a
  page of 200 (the sales receipts 145). The credit notes and the retainer
  invoices have a summary of ``balance`` or ``total`` by customer, with no
  age buckets, because their rows have no due date. Each get op keeps the
  full record. ``list_contacts`` and ``list_items`` keep each field, and
  ``tests/unit/test_api_zoho_books_projection.py`` names why.
* **The filters.** A list op takes the query keys of its OpenAPI entry that
  the chat needs, each with a closed shape. The closed grammar has no dot
  and no space, and ``QUERY_PROBES`` refuse both. So a name or a number
  filter takes one word. A ``filter_by`` value with a dot, such as
  ``Status.OverDue``, comes only from a closed list of ``choices``: the chat
  sends a word, and the builder puts in the value. The period ``filter_by``
  of the sales receipts, such as ``ThisMonth``, has no dot and needs no
  choice.
* **The debit notes.** Zoho keeps a customer debit note on the invoice paths
  (``customer-debit-notes.yml``). The list is ``list_invoices`` with the
  choice ``filter_by=debit_notes`` (``Type.DebitNote``), and the read of one
  is ``get_invoice`` by its id, with the scope of the invoices.
* **The purchase reads (API-10c-3, task 5391).** Each purchase module has a
  list op and a get op: the expenses, the recurring expenses, the purchase
  orders, the bills, the recurring bills, the vendor credits and the vendor
  payments. Each path, key and field comes from the same OpenAPI files, and
  the fixture holds each row. Each module maps to a scope of the 15. The
  bills have a summary of ``balance`` by vendor, branch or location, with
  age buckets from ``due_date``. The vendor credits have a summary of
  ``balance`` with no age buckets. The recurring bills read 130 rows a page,
  because each row holds its lines.
* **The ledger and settings reads (API-10c-4, task 5392).** A list op and a
  get op for each of the bank accounts, the bank transactions, the chart of
  accounts, the journals, the projects, the time entries, the users, the
  taxes and the currencies. Each module maps to a scope of the 15: banking,
  accountants, projects or settings. Each list has a projection and a page
  of 200, and no total and no summary (§2.10c names the reason of each). A
  ``filter_by`` value with a dot comes from a closed list of ``choices``.
  The gateway removes each bank number (:data:`_BANK_NUMBERS`) from each
  answer of the bank and account ops, so the chat never gets one.
* **The contact reports (API-10c-4).** ``get_contact_income_and_expense``
  and ``get_contact_profit_and_loss`` read a report of one contact. Each one
  is a get op with no projection and an answer cap of 64 KiB.
* **No delivery challans.** ``delivery-challans.yml`` names the scope
  ``ZohoBooks.deliverychallans.READ``. Zoho's OAuth page does not list it,
  and Zoho refuses a whole consent for one unknown scope. So no op reads a
  delivery challan, and the consent does not ask for the scope (task 5392,
  §2.10c). The owner decides after a consent test on a test org.

**No report of the organization yet.** The two contact reports read one
contact. Zoho's OpenAPI files name no profit and loss of the organization,
so this template has no such op.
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
#: provider. The contacts and the items have no projection, and a page of
#: 200 contacts with many custom fields can pass the 1 MiB cap. So they keep
#: 19. API-10c-2 leaves both out on purpose: the KG-20 graph read takes the
#: email, the website, the phones and ``gst_no`` of each contact as an
#: object, and pages the contacts by this size. The items are inventory, not
#: sales. ``test_api_zoho_books_projection.py`` names both with the reason.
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

#: The projections of the sales lists (API-10c-2 on the seam of API-10c-P).
#: Each list op keeps the ids, the number, the customer, the dates, the
#: status, the money fields, ``currency_code``, the branch or location and
#: the salesperson of each row. Each row drops its addresses, custom fields,
#: line items, notes, terms and tags. Each name is a field of the list row of
#: the OpenAPI file, or a field that ``test_api_zoho_books_projection.py``
#: names with its reason. A field that a row does not hold reads null. Each
#: get op keeps the full record.
#:
#: **The page.** Each projected list reads Zoho's largest page, 200
#: (invoices.yml names 200, and no other file names a smaller one), with one
#: exception. ``test_api_zoho_books_projection.py`` builds a large row of each
#: list: 8 custom fields, two addresses, notes and terms of 500 characters, and
#: a long text in each kept field. It holds two caps:
#:
#: * The answer. A large projected row is near 0.4 to 0.7 KiB, so 200 rows
#:   are near 86 to 134 KiB. That is under a quarter of the 1 MiB answer cap.
#: * The raw page, before the projection. The raw cap is :data:`MAX_RAW_CAP`
#:   (4 MiB). A large row with no lines is near 5 to 6 KiB, so 200 rows are
#:   near 1.2 MiB.
#:
#: The exception is the sales receipts. Each one holds its ``line_items``. A
#: large receipt has 30 lines of near 0.5 KiB each, so it is near 21 KiB raw.
#: 200 of them pass the raw cap. 145 are near 3 MiB, the largest page that
#: keeps a quarter of the raw cap free.
_RECEIPTS_PAGE_SIZE = 145
#:
#: Zoho's list row names ``location_name``. An older org sends
#: ``branch_name``, so each projection keeps both, as the invoices do.
_ESTIMATE_FIELDS: tuple[str, ...] = (
    "estimate_id", "estimate_number", "reference_number", "customer_id", "customer_name",
    "date", "expiry_date", "accepted_date", "declined_date", "status", "total",
    "currency_code", "branch_name", "location_name", "salesperson_name",
)
_SALES_ORDER_FIELDS: tuple[str, ...] = (
    "salesorder_id", "salesorder_number", "reference_number", "customer_id", "customer_name",
    "date", "shipment_date", "status", "sub_total", "total", "bcy_total", "currency_code",
    "branch_name", "location_name", "salesperson_name",
)
_SALES_RECEIPT_FIELDS: tuple[str, ...] = (
    "sales_receipt_id", "receipt_number", "customer_id", "customer_name", "date", "status",
    "payment_mode", "sub_total", "tax_total", "total", "currency_code", "branch_name",
    "location_name", "salesperson_name",
)
_RECURRING_INVOICE_FIELDS: tuple[str, ...] = (
    "recurring_invoice_id", "recurrence_name", "customer_id", "customer_name", "status",
    "start_date", "end_date", "last_sent_date", "next_invoice_date", "currency_code",
    "branch_name", "location_name", "salesperson_name",
)
_CREDIT_NOTE_FIELDS: tuple[str, ...] = (
    "creditnote_id", "creditnote_number", "reference_number", "customer_id", "customer_name",
    "date", "status", "total", "balance", "currency_code", "branch_name", "location_name",
    "salesperson_name",
)
_CUSTOMER_PAYMENT_FIELDS: tuple[str, ...] = (
    "payment_id", "payment_number", "invoice_number", "customer_id", "customer_name", "date",
    "payment_mode", "amount", "bcy_amount", "branch_name", "location_name",
)
_RETAINER_INVOICE_FIELDS: tuple[str, ...] = (
    "retainerinvoice_id", "retainerinvoice_number", "reference_number", "customer_id",
    "customer_name", "project_or_estimate_name", "date", "status", "total", "balance",
    "currency_code", "last_payment_date", "branch_name", "location_name", "salesperson_name",
)
_CONTACT_PERSON_FIELDS: tuple[str, ...] = (
    "contact_person_id", "first_name", "last_name", "email", "phone", "mobile",
    "designation", "department", "is_primary_contact",
)

#: The projections of the purchase lists (API-10c-3, task 5391). Each one
#: keeps the ids, the number, the vendor, the dates, the status, the money
#: fields, ``currency_code`` and the branch or location of each row, as the
#: sales lists do. Each row drops its addresses, custom fields, line items,
#: notes, terms and tags. The expense rows of Zoho's OpenAPI file name the
#: customer that an expense is billed to, and no vendor. The expense list
#: takes ``vendor_id`` and ``vendor_name`` as filters, so its projection keeps
#: them. A field that a row does not hold reads null.
_EXPENSE_FIELDS: tuple[str, ...] = (
    "expense_id", "date", "account_name", "description", "reference_number", "vendor_id",
    "vendor_name", "customer_id", "customer_name", "status", "is_billable", "total",
    "bcy_total", "currency_code", "branch_name", "location_name",
)
_RECURRING_EXPENSE_FIELDS: tuple[str, ...] = (
    "recurring_expense_id", "recurrence_name", "account_name", "description", "customer_id",
    "customer_name", "status", "recurrence_frequency", "repeat_every", "last_created_date",
    "next_expense_date", "is_billable", "total", "currency_code", "branch_name", "location_name",
)
_PURCHASE_ORDER_FIELDS: tuple[str, ...] = (
    "purchaseorder_id", "purchaseorder_number", "reference_number", "vendor_id", "vendor_name",
    "date", "delivery_date", "status", "total", "currency_code", "branch_name", "location_name",
)
_BILL_FIELDS: tuple[str, ...] = (
    "bill_id", "bill_number", "reference_number", "vendor_id", "vendor_name", "date",
    "due_date", "status", "total", "balance", "currency_code", "branch_name", "location_name",
)
_RECURRING_BILL_FIELDS: tuple[str, ...] = (
    "recurring_bill_id", "recurrence_name", "vendor_id", "vendor_name", "status", "start_date",
    "end_date", "payment_terms_label", "currency_code", "branch_name", "location_name",
)
_VENDOR_CREDIT_FIELDS: tuple[str, ...] = (
    "vendor_credit_id", "vendor_credit_number", "reference_number", "vendor_id", "vendor_name",
    "date", "status", "total", "balance", "currency_code", "branch_name", "location_name",
)
_VENDOR_PAYMENT_FIELDS: tuple[str, ...] = (
    "payment_id", "payment_number", "reference_number", "vendor_id", "vendor_name", "date",
    "payment_mode", "paid_through_account_name", "bill_numbers", "amount", "bcy_amount",
    "balance", "bcy_balance", "branch_name", "location_name",
)

#: The page of the recurring bills (API-10c-3). Zoho's list row of a
#: recurring bill holds its ``line_items``, its addresses and near 50 more
#: fields (``recurring-bills.yml``). ``test_api_zoho_books_projection.py``
#: builds a large row with 30 lines, near 23 KiB raw. 200 such rows pass the
#: raw cap. 130 are near 3 MiB, the largest round page that keeps a quarter
#: of the raw cap free, as on the sales receipts.
_RECURRING_BILLS_PAGE_SIZE = 130

#: A status word with a dash. The expense status ``non-billable`` holds one
#: (``expenses.yml``). A dash is in the closed grammar, and a dot is not.
_DASH_WORD = r"[a-z_\-]{1,24}"

#: The groupings of a purchase summary. An older org sends ``branch_name``
#: and no ``location_name``, as on the invoices.
_VENDOR_GROUPS: tuple[GroupBy, ...] = (
    GroupBy(word="vendor", key="vendor_id", label="vendor_name"),
    GroupBy(word="branch", key="branch_name", label="branch_name"),
    GroupBy(word="location", key="location_name", label="location_name"),
)

#: The top-level keys that each projected list keeps beside its rows.
_KEEP = ("page_context",)

# ── The ledger and settings reads (API-10c-4, task 5392) ─────────────────────

#: The bank numbers that the gateway removes from each answer of a ledger op
#: (``secret_fields``, §2.3 step 8). ``bank-accounts.yml`` names
#: ``account_number`` and ``routing_number`` on the list row and on the read
#: of one account, and ``chart-of-accounts.yml`` names
#: ``bank_account_number``. The other names are the forms that Zoho uses in
#: other regions and in other files. The chat needs no number to answer a
#: question about a balance or a transaction, so no op of this slice gives
#: one, also in the full record of a get op.
_BANK_NUMBERS: tuple[str, ...] = (
    "account_number", "routing_number", "bank_account_number", "iban", "swift_code",
    "bic", "ifsc_code", "sort_code",
)

#: The projections of the ledger and settings lists (API-10c-4). Each one
#: keeps the id first, the name, the dates, the status and the money fields
#: of each row. Each name is a field of the list row of Zoho's OpenAPI file,
#: or a field that ``test_api_zoho_books_projection.py`` names with its
#: reason. Each row drops its custom fields, notes, tags, documents and
#: rules. No projection keeps a bank number (:data:`_BANK_NUMBERS`).
_BANK_ACCOUNT_FIELDS: tuple[str, ...] = (
    "account_id", "account_name", "account_code", "account_type", "bank_name", "is_active",
    "is_primary_account", "balance", "bank_balance", "bcy_balance", "currency_code",
    "uncategorized_transactions",
)
_BANK_TRANSACTION_FIELDS: tuple[str, ...] = (
    "transaction_id", "date", "account_id", "account_name", "account_type",
    "transaction_type", "debit_or_credit", "amount", "currency_code", "status",
    "reference_number", "payee", "description", "offset_account_name", "customer_id", "source",
)
#: ``current_balance`` comes only when the call sends ``showbalance=true``.
_ACCOUNT_FIELDS: tuple[str, ...] = (
    "account_id", "account_name", "account_code", "account_type", "parent_account_id",
    "parent_account_name", "depth", "is_active", "is_system_account", "current_balance",
)
#: The list row of a journal names no ``status``. The status filter takes
#: it, so the projection keeps it, and it reads null where a row lacks it.
#: The row names ``currency_id`` and no ``currency_code``.
_JOURNAL_FIELDS: tuple[str, ...] = (
    "journal_id", "journal_date", "entry_number", "reference_number", "journal_type",
    "entity_type", "status", "total", "bcy_total", "currency_id",
)
_PROJECT_FIELDS: tuple[str, ...] = (
    "project_id", "project_name", "customer_id", "customer_name", "status", "billing_type",
    "rate", "total_hours", "billable_hours",
)
#: The cost rate and the cost amount of a time entry are the pay of a
#: person, so the list leaves them out. The read of one entry keeps them.
_TIME_ENTRY_FIELDS: tuple[str, ...] = (
    "time_entry_id", "log_date", "log_time", "begin_time", "end_time", "project_id",
    "project_name", "task_id", "task_name", "user_id", "user_name", "customer_id",
    "customer_name", "is_billable", "billed_status", "invoice_id",
)
_USER_FIELDS: tuple[str, ...] = (
    "user_id", "name", "email", "user_role", "user_type", "status", "is_current_user",
)
_TAX_FIELDS: tuple[str, ...] = (
    "tax_id", "tax_name", "tax_percentage", "tax_type", "tax_specific_type",
    "tax_authority_name", "is_default_tax", "is_value_added",
)
_CURRENCY_FIELDS: tuple[str, ...] = (
    "currency_id", "currency_code", "currency_name", "currency_symbol", "exchange_rate",
    "effective_date", "is_base_currency",
)


# ── The column types of each projection (DATA-3a, task 5415) ────────────────


def _typed(**names: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    """The ``Projection.types`` pairs: each keyword is a column type, and its
    value names the kept fields of that type (``datasets.md`` §6.1)."""
    return tuple((name, kind) for kind, fields in names.items() for name in fields)


#: The column types of each projection. Zoho sends a date as ``YYYY-MM-DD``
#: text, a money field and a count as a JSON number, and a flag as a JSON
#: boolean. A field with no type here reads as text, or by the summary rule.
#: An id, a number of a document, a status and a time of day (``log_time``,
#: ``total_hours``) stay text. A value that does not fit its type reads as
#: null in a query, and never fails it.
#:
#: A ``money`` column keeps a currency field of ``xlsx_export.CURRENCY_KEYS``
#: in its row, so a query can group by currency, and the file total refuses
#: a mix. A base-currency (``bcy_*``) field is money only where the row has
#: no currency field. Otherwise it is a number, because the file labels each
#: money column with the currency of the row, and a ``bcy_*`` value is not
#: in that currency. These fields stay text, as the totals of "The totals"
#: above refuse them: ``amount`` and ``balance`` of a payment (no currency field),
#: ``total`` of a journal (``currency_id`` only), ``total`` of a recurring
#: expense (one cycle each), ``amount`` of a bank transaction (debits and
#: credits together), ``current_balance`` of an account (no currency field)
#: and ``rate`` of a project. ``test_api_projection.py`` fences the rule.
_INVOICE_TYPES = _typed(date=("date", "due_date"), money=("total", "balance"))
_ESTIMATE_TYPES = _typed(date=("date", "expiry_date", "accepted_date", "declined_date"),
                         money=("total",))
_SALES_ORDER_TYPES = _typed(date=("date", "shipment_date"),
                            money=("sub_total", "total"), number=("bcy_total",))
_SALES_RECEIPT_TYPES = _typed(date=("date",), money=("sub_total", "tax_total", "total"))
_RECURRING_INVOICE_TYPES = _typed(
    date=("start_date", "end_date", "last_sent_date", "next_invoice_date"))
_CREDIT_NOTE_TYPES = _typed(date=("date",), money=("total", "balance"))
_CUSTOMER_PAYMENT_TYPES = _typed(date=("date",), money=("bcy_amount",))
_RETAINER_INVOICE_TYPES = _typed(date=("date", "last_payment_date"),
                                 money=("total", "balance"))
_CONTACT_PERSON_TYPES = _typed(email=("email",), checkbox=("is_primary_contact",))
_EXPENSE_TYPES = _typed(date=("date",), money=("total",), number=("bcy_total",),
                        checkbox=("is_billable",))
_RECURRING_EXPENSE_TYPES = _typed(date=("last_created_date", "next_expense_date"),
                                  checkbox=("is_billable",))
_PURCHASE_ORDER_TYPES = _typed(date=("date", "delivery_date"), money=("total",))
_BILL_TYPES = _typed(date=("date", "due_date"), money=("total", "balance"))
_RECURRING_BILL_TYPES = _typed(date=("start_date", "end_date"))
_VENDOR_CREDIT_TYPES = _typed(date=("date",), money=("total", "balance"))
_VENDOR_PAYMENT_TYPES = _typed(date=("date",), money=("bcy_amount", "bcy_balance"))
_BANK_ACCOUNT_TYPES = _typed(money=("balance", "bank_balance"),
                             number=("bcy_balance", "uncategorized_transactions"),
                             checkbox=("is_active", "is_primary_account"))
_BANK_TRANSACTION_TYPES = _typed(date=("date",))
_ACCOUNT_TYPES = _typed(checkbox=("is_active", "is_system_account"))
_JOURNAL_TYPES = _typed(date=("journal_date",), money=("bcy_total",))
_TIME_ENTRY_TYPES = _typed(date=("log_date",), checkbox=("is_billable",))
_USER_TYPES = _typed(email=("email",), checkbox=("is_current_user",))
_TAX_TYPES = _typed(number=("tax_percentage",), checkbox=("is_default_tax", "is_value_added"))
_CURRENCY_TYPES = _typed(date=("effective_date",), number=("exchange_rate",),
                         checkbox=("is_base_currency",))

#: The ``filter_by`` words of the ledger lists. Each Zoho value holds a dot,
#: so the chat sends the word and the builder puts in the value (§2.16 rule
#: 7). Each value is copied from the ``filter_by`` text of the OpenAPI file
#: of the op, and ``test_api_zoho_books_oas.py`` holds each one to it.
_STATUS_ACTIVE: tuple[tuple[str, str], ...] = (
    ("status_all", "Status.All"),
    ("status_active", "Status.Active"),
    ("status_inactive", "Status.Inactive"),
)
_BANK_TRANSACTION_FILTER: tuple[tuple[str, str], ...] = (
    ("status_all", "Status.All"),
    ("status_uncategorized", "Status.Uncategorized"),
    ("status_categorized", "Status.Categorized"),
    ("status_manually_added", "Status.ManuallyAdded"),
    ("status_excluded", "Status.Excluded"),
    ("status_matched", "Status.Matched"),
)
_ACCOUNT_FILTER: tuple[tuple[str, str], ...] = (
    ("all", "AccountType.All"),
    ("active", "AccountType.Active"),
    ("inactive", "AccountType.Inactive"),
    ("asset", "AccountType.Asset"),
    ("liability", "AccountType.Liability"),
    ("equity", "AccountType.Equity"),
    ("income", "AccountType.Income"),
    ("expense", "AccountType.Expense"),
)
_JOURNAL_FILTER: tuple[tuple[str, str], ...] = (
    ("all", "JournalDate.All"),
    ("today", "JournalDate.Today"),
    ("this_week", "JournalDate.ThisWeek"),
    ("this_month", "JournalDate.ThisMonth"),
    ("this_quarter", "JournalDate.ThisQuarter"),
    ("this_year", "JournalDate.ThisYear"),
)
_TIME_ENTRY_FILTER: tuple[tuple[str, str], ...] = (
    ("all", "Date.All"),
    ("today", "Date.Today"),
    ("this_week", "Date.ThisWeek"),
    ("this_month", "Date.ThisMonth"),
    ("this_quarter", "Date.ThisQuarter"),
    ("this_year", "Date.ThisYear"),
    ("previous_day", "Date.PreviousDay"),
    ("previous_week", "Date.PreviousWeek"),
    ("previous_month", "Date.PreviousMonth"),
    ("previous_quarter", "Date.PreviousQuarter"),
    ("previous_year", "Date.PreviousYear"),
    ("custom_date", "Date.CustomDate"),
    ("unbilled", "Status.Unbilled"),
    ("invoiced", "Status.Invoiced"),
)
_USER_FILTER: tuple[tuple[str, str], ...] = (
    *_STATUS_ACTIVE,
    ("status_invited", "Status.Invited"),
    ("status_deleted", "Status.Deleted"),
)
_CURRENCY_FILTER: tuple[tuple[str, str], ...] = (
    ("exclude_base_currency", "Currencies.ExcludeBaseCurrency"),
)
#: ``showbalance`` of the chart of accounts is a bool of the OpenAPI file.
#: The closed grammar has no alternation, so a choice pins the two words.
_BOOL = r"[a-z]{4,5}"
_BOOL_WORDS: tuple[tuple[str, str], ...] = (("true", "true"), ("false", "false"))

#: The answer cap of the two contact reports (API-10c-4). Zoho's OpenAPI
#: file names no body of either answer, only ``code`` and ``message``. A
#: report of one contact is a few sums for each period, so it is far below
#: 64 KiB, the answer that a chat with no spill takes (§2.16 rule 2). A
#: larger answer is refused with ``answer_too_large``, and nothing of it
#: goes on. ``test_api_zoho_books_projection.py`` holds the cap.
_REPORT_ANSWER_CAP = 64 * 1024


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
        "Zoho Books: invoices, orders, payments, contacts, expenses, bills, vendor credits,"
        " stock, bank accounts and transactions, chart of accounts, journals, projects, time,"
        " users, taxes and currencies."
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
                "List the invoices: main fields only. Filter by status, customer_id, a word of"
                " the customer name or number, the dates or search_text. For unpaid amounts by"
                " customer or age, ask a summary of balance."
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
                ("date", _DATE),
                ("date_before", _DATE),
                ("date_after", _DATE),
                ("due_date", _DATE),
                *_word_keys("invoice_number", *_NAME_VARIANTS),
                ("customer_name", _SEARCH_WORD),
                ("search_text", _SEARCH_WORD),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            total=Total(items="invoices", field="total", currency="currency_code"),
            shape_read=True,
            projection=Projection(items="invoices", fields=_INVOICE_FIELDS,
                                  raw_cap=_INVOICE_RAW_CAP, keep=("page_context",),
                                  types=_INVOICE_TYPES),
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
            projection=Projection(items="contact_persons", fields=_CONTACT_PERSON_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_CONTACT_PERSON_TYPES),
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
            projection=Projection(items="estimates", fields=_ESTIMATE_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_ESTIMATE_TYPES),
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
                "List the sales orders: the orders that customers placed with us. Filter by"
                " status, customer_id, one word of the customer name or the order number, the"
                " date or the shipment date, or search_text."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("status", _WORD),
                ("customer_id", _NUMBER_ID),
                *_word_keys("customer_name", *_NAME_VARIANTS),
                *_word_keys("salesorder_number", *_NAME_VARIANTS),
                *_date_keys("date", *_DATE_VARIANTS),
                *_date_keys("shipment_date", *_DATE_VARIANTS),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            total=Total(items="salesorders", field="total", currency="currency_code"),
            projection=Projection(items="salesorders", fields=_SALES_ORDER_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_SALES_ORDER_TYPES),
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
                ("per_page", _PER_PAGE),
                ("customer_id", _NUMBER_ID),
                *_word_keys("receipt_number", *_NAME_VARIANTS),
                *_date_keys("date", *_DATE_VARIANTS),
                ("filter_by", _PERIOD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_RECEIPTS_PAGE_SIZE),
            total=Total(items="salesreceipts", field="total", currency="currency_code"),
            projection=Projection(items="salesreceipts", fields=_SALES_RECEIPT_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_SALES_RECEIPT_TYPES),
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
                ("per_page", _PER_PAGE),
                ("status", _WORD),
                ("customer_id", _NUMBER_ID),
                ("recurrence_name", _SEARCH_WORD),
                ("customer_name", _SEARCH_WORD),
                ("start_date", _DATE),
                ("end_date", _DATE),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            projection=Projection(items="recurring_invoices", fields=_RECURRING_INVOICE_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_RECURRING_INVOICE_TYPES),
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
        # credit-notes.yml, GET /creditnotes. The file and Zoho's API page type
        # ``creditnotes`` as one object. The total and the projection take a
        # list only, so each refuses an object with ``not_a_list``. The first
        # live read checks it (§2.10a). The summary adds ``balance``, the
        # credit that is not used yet. A credit note has no due date, so it
        # has no age buckets.
        Operation(
            name="list_credit_notes",
            method="GET",
            path="/books/v3/creditnotes",
            cls="A",
            title=(
                "List the credit notes. Filter by status, customer_id, one word of the customer"
                " name or the credit note number, the date, or search_text. For unused credit by"
                " customer, ask a summary of balance."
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
            projection=Projection(items="creditnotes", fields=_CREDIT_NOTE_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_CREDIT_NOTE_TYPES),
            summary=Summary(
                fields=("balance", "total"),
                by=(
                    GroupBy(word="customer", key="customer_id", label="customer_name"),
                    # An older org sends ``branch_name`` and no
                    # ``location_name``, as on the invoices.
                    GroupBy(word="branch", key="branch_name", label="branch_name"),
                    GroupBy(word="location", key="location_name", label="location_name"),
                ),
                currency="currency_code",
            ),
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
        # ``amount`` but no currency field, so it has no total and no summary.
        # The file and Zoho's API page name the list ``customer_payments``. A
        # projection refuses an answer with another list key, and the first
        # live read checks it (§2.10a).
        Operation(
            name="list_customer_payments",
            method="GET",
            path="/books/v3/customerpayments",
            cls="A",
            title=(
                "List the payments that customers made, to see whether a customer paid. Filter"
                " by customer_id, one word of the customer name, the payment date, or"
                " search_text."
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
            projection=Projection(items="customer_payments", fields=_CUSTOMER_PAYMENT_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_CUSTOMER_PAYMENT_TYPES),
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
        # invoices scope. Each of its filter_by values holds a dot. The
        # summary adds ``balance``, the part not paid yet. The list row has no
        # due date, so it has no age buckets.
        Operation(
            name="list_retainer_invoices",
            method="GET",
            path="/books/v3/retainerinvoices",
            cls="A",
            title=(
                "List the retainer invoices (advance payments), one page at a time, sorted by"
                " sort_column. For unpaid retainers by customer, ask a summary of balance."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("sort_column", _COLUMN),
                ("sort_order", _SORT_ORDER),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            total=Total(items="retainerinvoices", field="total", currency="currency_code"),
            projection=Projection(items="retainerinvoices", fields=_RETAINER_INVOICE_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_RETAINER_INVOICE_TYPES),
            summary=Summary(
                fields=("balance", "total"),
                by=(GroupBy(word="customer", key="customer_id", label="customer_name"),),
                currency="currency_code",
            ),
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
        # ── The purchase reads (API-10c-3, task 5391) ──────────────────────
        # expenses.yml, GET /expenses. Each ``filter_by`` value holds a dot,
        # and ``status`` takes the same words, ``non-billable`` too. The row
        # has no balance and no due date, so it has no summary.
        Operation(
            name="list_expenses",
            method="GET",
            path="/books/v3/expenses",
            cls="A",
            title=(
                "List the expenses. Filter by status, vendor_id, customer_id, one word of the"
                " vendor, customer or account name or the reference, the date, or search_text."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("status", _DASH_WORD),
                ("vendor_id", _NUMBER_ID),
                *_word_keys("vendor_name", *_NAME_VARIANTS),
                ("customer_id", _NUMBER_ID),
                *_word_keys("customer_name", *_NAME_VARIANTS),
                *_word_keys("account_name", *_NAME_VARIANTS),
                *_word_keys("reference_number", *_NAME_VARIANTS),
                *_date_keys("date", *_DATE_VARIANTS),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            total=Total(items="expenses", field="total", currency="currency_code"),
            projection=Projection(items="expenses", fields=_EXPENSE_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_EXPENSE_TYPES),
        ),
        # expenses.yml, GET /expenses/{expense_id}.
        Operation(
            name="get_expense",
            method="GET",
            path="/books/v3/expenses/{expense_id}",
            cls="A",
            title="Read one expense, with its account, its tax and its customer.",
            path_shapes=(("expense_id", _NUMBER_ID),),
        ),
        # recurring-expenses.yml, GET /recurringexpenses. The scope is the
        # expenses scope. Its row has ``total``, the amount of ONE cycle, and
        # the cycles of two profiles differ (``recurrence_frequency``). A sum
        # would add a week to a year, so it has no total and no summary.
        Operation(
            name="list_recurring_expenses",
            method="GET",
            path="/books/v3/recurringexpenses",
            cls="A",
            title=(
                "List the recurring expense profiles. Filter by status, customer_id, one word of"
                " the profile, customer or account name, the next or last expense date, or"
                " search_text."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("status", _WORD),
                ("customer_id", _NUMBER_ID),
                *_word_keys("customer_name", *_NAME_VARIANTS),
                *_word_keys("recurrence_name", *_NAME_VARIANTS),
                *_word_keys("account_name", *_NAME_VARIANTS),
                *_date_keys("next_expense_date", *_DATE_VARIANTS),
                *_date_keys("last_created_date", *_DATE_VARIANTS),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            projection=Projection(items="recurring_expenses", fields=_RECURRING_EXPENSE_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_RECURRING_EXPENSE_TYPES),
        ),
        # recurring-expenses.yml, GET /recurringexpenses/{recurring_expense_id}.
        Operation(
            name="get_recurring_expense",
            method="GET",
            path="/books/v3/recurringexpenses/{recurring_expense_id}",
            cls="A",
            title="Read one recurring expense profile, with its schedule.",
            path_shapes=(("recurring_expense_id", _NUMBER_ID),),
        ),
        # purchase-order.yml, GET /purchaseorders. An open order is not money
        # that the company owes yet, and the delivery date is not a due date.
        # So it has a total and no summary.
        Operation(
            name="list_purchase_orders",
            method="GET",
            path="/books/v3/purchaseorders",
            cls="A",
            title=(
                "List the purchase orders: the orders that we placed with vendors. Filter by"
                " status, vendor_id, one word of the vendor name, the order number or the"
                " reference, the date, or search_text."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("status", _WORD),
                ("vendor_id", _NUMBER_ID),
                *_word_keys("vendor_name", *_NAME_VARIANTS),
                *_word_keys("purchaseorder_number", *_NAME_VARIANTS),
                *_word_keys("reference_number", *_NAME_VARIANTS),
                *_date_keys("date", *_DATE_VARIANTS),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            total=Total(items="purchaseorders", field="total", currency="currency_code"),
            projection=Projection(items="purchaseorders", fields=_PURCHASE_ORDER_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_PURCHASE_ORDER_TYPES),
        ),
        # purchase-order.yml, GET /purchaseorders/{purchaseorder_id}.
        Operation(
            name="get_purchase_order",
            method="GET",
            path="/books/v3/purchaseorders/{purchaseorder_id}",
            cls="A",
            title="Read one purchase order, with its lines.",
            path_shapes=(("purchaseorder_id", _NUMBER_ID),),
        ),
        # bills.yml, GET /bills. ``status`` takes ``overdue``, ``unpaid`` and
        # ``partially_paid``, so the chat needs no ``filter_by``. The summary
        # adds ``balance``, the part not paid yet, by vendor, with age buckets
        # from ``due_date``.
        Operation(
            name="list_bills",
            method="GET",
            path="/books/v3/bills",
            cls="A",
            title=(
                "List the vendor bills. Filter by status, vendor_id, a word of the vendor name,"
                " the bill number or reference, the dates or search_text. For unpaid amounts by"
                " vendor or age, ask a summary of balance."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("status", _WORD),
                ("vendor_id", _NUMBER_ID),
                *_word_keys("vendor_name", *_NAME_VARIANTS),
                *_word_keys("bill_number", *_NAME_VARIANTS),
                *_word_keys("reference_number", *_NAME_VARIANTS),
                ("purchaseorder_id", _NUMBER_ID),
                *_date_keys("date", *_DATE_VARIANTS),
                *_date_keys("due_date", *_DATE_VARIANTS),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
                ("sort_order", _SORT_ORDER),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            total=Total(items="bills", field="total", currency="currency_code"),
            projection=Projection(items="bills", fields=_BILL_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_BILL_TYPES),
            summary=Summary(
                fields=("balance", "total"),
                by=_VENDOR_GROUPS,
                age_from="due_date",
                currency="currency_code",
            ),
        ),
        # bills.yml, GET /bills/{bill_id}.
        Operation(
            name="get_bill",
            method="GET",
            path="/books/v3/bills/{bill_id}",
            cls="A",
            title="Read one bill, with its lines and its payments.",
            path_shapes=(("bill_id", _NUMBER_ID),),
        ),
        # recurring-bills.yml, GET /recurringbills. The scope is the bills
        # scope. Its list row names no amount, so it has no total and no
        # summary. The row holds ``line_items``, so its page is smaller.
        Operation(
            name="list_recurring_bills",
            method="GET",
            path="/books/v3/recurringbills",
            cls="A",
            title=(
                "List the recurring bill profiles. Filter by status, vendor_id, one word of the"
                " vendor name or the profile name, or the start or end date."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("status", _WORD),
                ("vendor_id", _NUMBER_ID),
                *_word_keys("vendor_name", *_NAME_VARIANTS),
                *_word_keys("recurrence_name", *_NAME_VARIANTS),
                *_date_keys("start_date", *_DATE_VARIANTS),
                ("end_date", _DATE),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_RECURRING_BILLS_PAGE_SIZE),
            projection=Projection(items="recurringbills", fields=_RECURRING_BILL_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_RECURRING_BILL_TYPES),
        ),
        # recurring-bills.yml names the read of one profile on
        # ``/recurring_bills/{recurring_bill_id}``, with an underscore. Its
        # update and its list use ``/recurringbills``. The op takes the path
        # of the file, and the first live read checks it (§2.10b).
        Operation(
            name="get_recurring_bill",
            method="GET",
            path="/books/v3/recurring_bills/{recurring_bill_id}",
            cls="A",
            title="Read one recurring bill profile, with its lines and its schedule.",
            path_shapes=(("recurring_bill_id", _NUMBER_ID),),
        ),
        # vendor-credits.yml, GET /vendorcredits. Zoho calls a vendor credit a
        # debit note in its scopes: the file names ZohoBooks.debitnotes.READ.
        # The file names no vendor filter, so the chat finds a vendor with
        # search_text. The summary adds ``balance``, the credit not used yet.
        # A vendor credit has no due date, so it has no age buckets.
        Operation(
            name="list_vendor_credits",
            method="GET",
            path="/books/v3/vendorcredits",
            cls="A",
            title=(
                "List the vendor credits. Filter by status, one word of the credit number, the"
                " reference, the date, or search_text. For unused credit by vendor, ask a"
                " summary of balance."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("status", _WORD),
                *_word_keys("vendor_credit_number", *_NAME_VARIANTS),
                ("reference_number", _SEARCH_WORD),
                *_date_keys("date", *_DATE_VARIANTS),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            total=Total(items="vendorcredits", field="total", currency="currency_code"),
            projection=Projection(items="vendorcredits", fields=_VENDOR_CREDIT_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_VENDOR_CREDIT_TYPES),
            summary=Summary(
                fields=("balance", "total"),
                by=_VENDOR_GROUPS,
                currency="currency_code",
            ),
        ),
        # vendor-credits.yml, GET /vendorcredits/{vendor_credit_id}.
        Operation(
            name="get_vendor_credit",
            method="GET",
            path="/books/v3/vendorcredits/{vendor_credit_id}",
            cls="A",
            title="Read one vendor credit, with its lines and the bills that it pays.",
            path_shapes=(("vendor_credit_id", _NUMBER_ID),),
        ),
        # vendor-payments.yml, GET /vendorpayments. Its row has ``amount``
        # but no currency field, as on the customer payments, so it has no
        # total and no summary.
        Operation(
            name="list_vendor_payments",
            method="GET",
            path="/books/v3/vendorpayments",
            cls="A",
            title=(
                "List the payments made to vendors. Filter by vendor_id, bill_id, one word of the"
                " vendor name, the payment number or the reference, the date, or search_text."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("vendor_id", _NUMBER_ID),
                *_word_keys("vendor_name", *_NAME_VARIANTS),
                ("bill_id", _NUMBER_ID),
                *_word_keys("payment_number", *_NAME_VARIANTS),
                *_word_keys("reference_number", *_NAME_VARIANTS),
                *_date_keys("date", *_DATE_VARIANTS),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            projection=Projection(items="vendorpayments", fields=_VENDOR_PAYMENT_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_VENDOR_PAYMENT_TYPES),
        ),
        # vendor-payments.yml, GET /vendorpayments/{payment_id}.
        Operation(
            name="get_vendor_payment",
            method="GET",
            path="/books/v3/vendorpayments/{payment_id}",
            cls="A",
            title="Read one vendor payment, with the bills that it pays.",
            path_shapes=(("payment_id", _NUMBER_ID),),
        ),
        # ── The ledger and settings reads (API-10c-4, task 5392) ───────────
        # bank-accounts.yml, GET /bankaccounts, under ZohoBooks.banking.READ.
        # No total and no summary: one page holds each account of an org,
        # each row has its own balance, and the balance of a credit card
        # account is a debt. A sum of all rows adds that debt to the cash.
        Operation(
            name="list_bank_accounts",
            method="GET",
            path="/books/v3/bankaccounts",
            cls="A",
            title=(
                "List the bank and credit card accounts with their balances. Filter by"
                " status_active or status_inactive in filter_by. No account numbers."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("filter_by", _WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            secret_fields=_BANK_NUMBERS,
            projection=Projection(items="bankaccounts", fields=_BANK_ACCOUNT_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_BANK_ACCOUNT_TYPES),
            choices=(("filter_by", _STATUS_ACTIVE),),
        ),
        # bank-accounts.yml, GET /bankaccounts/{account_id}. The full record
        # names the account number and the routing number. The gateway
        # removes both.
        Operation(
            name="get_bank_account",
            method="GET",
            path="/books/v3/bankaccounts/{account_id}",
            cls="A",
            title="Read one bank or credit card account, with its balances. No account numbers.",
            path_shapes=(("account_id", _NUMBER_ID),),
            secret_fields=_BANK_NUMBERS,
        ),
        # bank-transactions.yml, GET /banktransactions. ``amount`` has no
        # sign: ``debit_or_credit`` says the way. A sum adds money in to
        # money out, so the op has no total and no summary. An amount filter
        # holds a dot, so the op takes none.
        Operation(
            name="list_bank_transactions",
            method="GET",
            path="/books/v3/banktransactions",
            cls="A",
            title=(
                "List the bank transactions. Filter by account_id, transaction_type, status, the"
                " date range, one word of the reference or search_text, or a status in filter_by."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("account_id", _NUMBER_ID),
                ("transaction_type", _WORD),
                ("status", _WORD),
                ("date", _DATE),
                ("date_start", _DATE),
                ("date_end", _DATE),
                ("reference_number", _SEARCH_WORD),
                ("search_text", _SEARCH_WORD),
                ("filter_by", _WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            secret_fields=_BANK_NUMBERS,
            projection=Projection(items="banktransactions", fields=_BANK_TRANSACTION_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_BANK_TRANSACTION_TYPES),
            choices=(("filter_by", _BANK_TRANSACTION_FILTER),),
        ),
        # bank-transactions.yml, GET /banktransactions/{bank_transaction_id}.
        Operation(
            name="get_bank_transaction",
            method="GET",
            path="/books/v3/banktransactions/{bank_transaction_id}",
            cls="A",
            title="Read one bank transaction, with its accounts, its tax and its lines.",
            path_shapes=(("bank_transaction_id", _NUMBER_ID),),
            secret_fields=_BANK_NUMBERS,
        ),
        # chart-of-accounts.yml, GET /chartofaccounts, under
        # ZohoBooks.accountants.READ. No total and no summary: the row has no
        # currency field, and a sum of an asset and a liability means
        # nothing. ``current_balance`` comes with ``showbalance=true`` only.
        Operation(
            name="list_chart_of_accounts",
            method="GET",
            path="/books/v3/chartofaccounts",
            cls="A",
            title=(
                "List the chart of accounts. Send showbalance true for the current balance."
                " Filter by account type in filter_by, such as income or expense, or one word"
                " of the account name or code."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("showbalance", _BOOL),
                ("filter_by", _WORD),
                ("account_id", _NUMBER_ID),
                ("account_name", _SEARCH_WORD),
                ("account_name_contains", _SEARCH_WORD),
                ("account_name_starts_with", _SEARCH_WORD),
                ("account_name_ends_with", _SEARCH_WORD),
                ("account_code", _SEARCH_WORD),
                ("account_code_contains", _SEARCH_WORD),
                ("account_code_starts_with", _SEARCH_WORD),
                ("account_code_ends_with", _SEARCH_WORD),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            secret_fields=_BANK_NUMBERS,
            projection=Projection(items="chartofaccounts", fields=_ACCOUNT_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_ACCOUNT_TYPES),
            choices=(("showbalance", _BOOL_WORDS), ("filter_by", _ACCOUNT_FILTER)),
        ),
        # chart-of-accounts.yml, GET /chartofaccounts/{account_id}. The
        # schema names ``bank_account_number``, and the gateway removes it.
        Operation(
            name="get_chart_of_account",
            method="GET",
            path="/books/v3/chartofaccounts/{account_id}",
            cls="A",
            title="Read one account of the chart of accounts, with its closing balance.",
            path_shapes=(("account_id", _NUMBER_ID),),
            secret_fields=_BANK_NUMBERS,
        ),
        # journals.yml, GET /journals, under ZohoBooks.accountants.READ. The
        # row names ``currency_id`` and no ``currency_code``, and the debits
        # of a journal equal its credits. So it has no total and no summary.
        # A total filter holds a dot, and a list of ids holds a comma, so the
        # op takes neither.
        Operation(
            name="list_journals",
            method="GET",
            path="/books/v3/journals",
            cls="A",
            title=(
                "List the manual journals. Filter by status, the date range, a period in"
                " filter_by, customer_id, vendor_id, account_id, project_id, or one word of the"
                " entry number, the reference or the notes."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("status", _WORD),
                ("journal_type", _WORD),
                ("filter_by", _WORD),
                *_word_keys("entry_number", *_NAME_VARIANTS),
                *_word_keys("reference_number", *_NAME_VARIANTS),
                *_word_keys("notes", *_NAME_VARIANTS),
                *_date_keys("date", *_DATE_VARIANTS),
                ("customer_id", _NUMBER_ID),
                ("vendor_id", _NUMBER_ID),
                ("account_id", _NUMBER_ID),
                ("project_id", _NUMBER_ID),
                ("search_text", _SEARCH_WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            projection=Projection(items="journals", fields=_JOURNAL_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_JOURNAL_TYPES),
            choices=(("filter_by", _JOURNAL_FILTER),),
        ),
        # journals.yml, GET /journals/{journal_id}.
        Operation(
            name="get_journal",
            method="GET",
            path="/books/v3/journals/{journal_id}",
            cls="A",
            title="Read one manual journal, with its debit and credit lines.",
            path_shapes=(("journal_id", _NUMBER_ID),),
        ),
        # projects.yml, GET /projects, under ZohoBooks.projects.READ. The row
        # has a rate and hours, and no currency, so no total and no summary.
        # The file types ``page_context`` as an array. The walk reads
        # ``has_more_page`` from an object only, and this op has no walk.
        Operation(
            name="list_projects",
            method="GET",
            path="/books/v3/projects",
            cls="A",
            title=(
                "List the projects with their hours. Filter by customer_id, or by"
                " status_active or status_inactive in filter_by."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("filter_by", _WORD),
                ("customer_id", _NUMBER_ID),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            projection=Projection(items="projects", fields=_PROJECT_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP),
            choices=(("filter_by", _STATUS_ACTIVE),),
        ),
        # projects.yml, GET /projects/{project_id}.
        Operation(
            name="get_project",
            method="GET",
            path="/books/v3/projects/{project_id}",
            cls="A",
            title="Read one project, with its tasks, its budget and its billed and unbilled hours.",
            path_shapes=(("project_id", _NUMBER_ID),),
        ),
        # time-entries.yml, GET /projects/timeentries. The path is under
        # /projects, so the scope is ZohoBooks.projects.READ. The row has
        # no currency, so no total and no summary.
        Operation(
            name="list_time_entries",
            method="GET",
            path="/books/v3/projects/timeentries",
            cls="A",
            title=(
                "List the time entries (timesheets). Filter by project_id, user_id, from_date"
                " and to_date, or a period or a billing state in filter_by."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("from_date", _DATE),
                ("to_date", _DATE),
                ("filter_by", _WORD),
                ("project_id", _NUMBER_ID),
                ("user_id", _NUMBER_ID),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            projection=Projection(items="time_entries", fields=_TIME_ENTRY_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_TIME_ENTRY_TYPES),
            choices=(("filter_by", _TIME_ENTRY_FILTER),),
        ),
        # time-entries.yml, GET /projects/timeentries/{time_entry_id}.
        Operation(
            name="get_time_entry",
            method="GET",
            path="/books/v3/projects/timeentries/{time_entry_id}",
            cls="A",
            title="Read one time entry, with its project, its task and its notes.",
            path_shapes=(("time_entry_id", _NUMBER_ID),),
        ),
        # users.yml, GET /users, under ZohoBooks.settings.READ.
        Operation(
            name="list_users",
            method="GET",
            path="/books/v3/users",
            cls="A",
            title="List the users of the organization in Zoho Books, with their roles and status.",
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("filter_by", _WORD),
                ("sort_column", _COLUMN),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            projection=Projection(items="users", fields=_USER_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_USER_TYPES),
            choices=(("filter_by", _USER_FILTER),),
        ),
        # users.yml, GET /users/{user_id}.
        Operation(
            name="get_user",
            method="GET",
            path="/books/v3/users/{user_id}",
            cls="A",
            title="Read one user of the organization in Zoho Books.",
            path_shapes=(("user_id", _NUMBER_ID),),
        ),
        # taxes.yml, GET /settings/taxes, under ZohoBooks.settings.READ.
        Operation(
            name="list_taxes",
            method="GET",
            path="/books/v3/settings/taxes",
            cls="A",
            title="List the taxes and their rates.",
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            projection=Projection(items="taxes", fields=_TAX_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_TAX_TYPES),
        ),
        # taxes.yml, GET /settings/taxes/{tax_id}. The file types the answer
        # key ``tax`` as an array. A get op keeps the full record, so the
        # type changes nothing here.
        Operation(
            name="get_tax",
            method="GET",
            path="/books/v3/settings/taxes/{tax_id}",
            cls="A",
            title="Read one tax, with its rate and its tax authority.",
            path_shapes=(("tax_id", _NUMBER_ID),),
        ),
        # currency.yml, GET /settings/currencies, under
        # ZohoBooks.settings.READ.
        Operation(
            name="list_currencies",
            method="GET",
            path="/books/v3/settings/currencies",
            cls="A",
            title=(
                "List the currencies with their exchange rates. Send exclude_base_currency in"
                " filter_by to leave out the base currency."
            ),
            query=(
                ("page", _PAGE),
                ("per_page", _PER_PAGE),
                ("filter_by", _WORD),
            ),
            paging=Paging(page_key="page", size_key="per_page", size=_PAGE_SIZE),
            projection=Projection(items="currencies", fields=_CURRENCY_FIELDS,
                                  raw_cap=MAX_RAW_CAP, keep=_KEEP,
                                  types=_CURRENCY_TYPES),
            choices=(("filter_by", _CURRENCY_FILTER),),
        ),
        # currency.yml, GET /settings/currencies/{currency_id}.
        Operation(
            name="get_currency",
            method="GET",
            path="/books/v3/settings/currencies/{currency_id}",
            cls="A",
            title="Read one currency, with its symbol and its format.",
            path_shapes=(("currency_id", _NUMBER_ID),),
        ),
        # contacts.yml, GET /contacts/{contact_id}/incomeandexpense, under
        # ZohoBooks.contacts.READ. A report, not a list: no paging and no
        # projection. The file names no body, so the answer cap is small.
        Operation(
            name="get_contact_income_and_expense",
            method="GET",
            path="/books/v3/contacts/{contact_id}/incomeandexpense",
            cls="A",
            title="Read the income and expense summary of one contact.",
            path_shapes=(("contact_id", _NUMBER_ID),),
            answer_cap=_REPORT_ANSWER_CAP,
        ),
        # contacts.yml, GET /contacts/{contact_id}/profitandloss. The same.
        Operation(
            name="get_contact_profit_and_loss",
            method="GET",
            path="/books/v3/contacts/{contact_id}/profitandloss",
            cls="A",
            title="Read the profit and loss summary of one contact.",
            path_shapes=(("contact_id", _NUMBER_ID),),
            answer_cap=_REPORT_ANSWER_CAP,
        ),
    ),
    # Third-party guides give 100 calls a minute for each organization
    # (§2.10). The daily cap depends on the Zoho plan, and nobody has
    # confirmed it against Zoho's own page (an owner check, §2.3a c). 1000 is
    # a careful guess at the smallest plan, so the daily budget is 500.
    limits=Limits(per_minute=100, per_day=1000),
)

__all__ = ["ZOHO_BOOKS"]
