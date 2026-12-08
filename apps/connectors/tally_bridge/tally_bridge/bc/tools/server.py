"""The read tools of Business Central (BC-OP-3, ``integrations_console.md``
§3.8.15.5).

Rules that bind each tool:

1. It sends the four hints of ``READ_ONLY``. No tool writes, and the reader
   sends GET only.
2. Each tool but ``bc_companies`` takes ``company``, a name from the
   allow-list. With one allowed company, the input is optional
   (``base.pick_company``). A company off the list never reaches BC.
3. A date is ``YYYY-MM-DD``, and a range is ``max_range_days`` (92) at most.
   The date inputs are ``from_date`` and ``to_date``, as in the Tally tools,
   because ``from`` is a reserved word in Python.
4. A text input is 100 characters at most. No input reaches a URL, a path or
   a ``$filter`` as raw text: the reader builds each filter from checked
   values (``bc/reader/query.py``).
5. Each answer is compact JSON with ``company``, ``rows``, ``count`` and
   ``more``. An amount is decimal text (``values.money``), never a float.
   A row with its own currency has ``currency``. The range tools and
   ``bc_balance_at_date`` give ``currency`` once, for the whole answer: the
   local currency of the company. Rows past 20,000 bytes drop from the end,
   and ``more`` is then true.
6. An error is one plain sentence (``guard.guarded``).

**To confirm with the recorder (BC-OP-5).** The API v2.0 field names, the
OData V4 field names of pages 25 and 29, the operator of
``trialBalances.dateFilter`` (``BALANCE_DATE_OPERATOR``) and the text form of
its amounts. The fixtures of this slice are SYNTHETIC.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult
from pydantic import Field

from tally_bridge import __version__
from tally_bridge.bc.reader import BcClient, BcError, Detected, Page
from tally_bridge.bc.reader import query as q
from tally_bridge.bc.tools.guard import guarded
from tally_bridge.bc.tools.values import flag, money, quantity, text
from tally_bridge.tools.base import (
    MAX_ANSWER_BYTES,
    READ_ONLY,
    Refusal,
    compact_schemas,
    day,
    day_range,
    iso,
    pick_company,
    read_server,
    short,
)

#: The most rows of a list tool, and its default.
LIST_LIMIT = 50
LIST_DEFAULT = 20
#: How long the tools keep the company list of the server, in seconds.
COMPANIES_TTL_S = 300
#: How long a failed read of the local currency is kept, in seconds.
CURRENCY_FAILED_TTL_S = 60
#: The deadline of the read of the local currency. It is under the 6 s
#: margin of the reader, so the read gets no retry.
CURRENCY_BUDGET_S = 3.0
#: The default OData V4 service names of pages 25 and 29 (§3.8.15.5).
CUSTOMER_LEDGER = "CustomerLedgerEntries"
VENDOR_LEDGER = "VendorLedgerEntries"
#: ``le`` or ``eq`` on ``trialBalances.dateFilter``. Both give the balance at
#: the end of the filter, if BC reads it as Microsoft documents. The recorder
#: of BC-OP-5 proves one, and this constant then follows it.
BALANCE_DATE_OPERATOR = "le"

NEEDS_API = "This tool needs Business Central 17 or later."

log = logging.getLogger("tally_bridge.bc.tools")

# The descriptions are short, so that tools/list stays at 5,000 bytes or less.
# ``company`` has none: ``bc_companies`` names the allowed companies for it.
Company = str | None
Day = Annotated[str, Field(description="YYYY-MM-DD.")]
Query = Annotated[str | None, Field(description="Name part or number start.")]
Limit = Annotated[int, Field(description="1 to 50.")]
DocType = Literal["order", "invoice", "credit_memo"]
Account = Annotated[str | None, Field(description="Account number.")]


class Companies:
    """The company list of the server, kept for ``COMPANIES_TTL_S``."""

    def __init__(self, client: BcClient, clock: Callable[[], float] = time.monotonic) -> None:
        self._client = client
        self._clock = clock
        self._held: tuple[float, Detected] | None = None
        #: The local currency code of each company, with the time it ends.
        self._currency: dict[str, tuple[float, str | None]] = {}

    async def read(self, fresh: bool = False) -> Detected:
        if not fresh and self._held and self._clock() - self._held[0] < COMPANIES_TTL_S:
            return self._held[1]
        found = await self._client.companies()
        self._held = (self._clock(), found)
        return found

    async def local_currency(self, name: str) -> str | None:
        """The local currency code of a company, or None when BC does not say.

        It reads ``currencyCode`` of the API v2.0 ``companyInformation``
        entity. It never fails a tool and never slows it much:

        - In ``odata`` mode it is None at once, with no request.
        - The read has ``CURRENCY_BUDGET_S`` and no retry.
        - Any BC error, a timeout too, gives None and a log line with the code only.
        - A code is kept for ``COMPANIES_TTL_S``, and a failed read for
          ``CURRENCY_FAILED_TTL_S``.

        Which entity holds the code on a real BC, and if it is blank for a
        company with no code, is to confirm with the recorder (BC-OP-5).
        """
        held = self._currency.get(name)
        if held is not None and self._clock() < held[0]:
            return held[1]
        if self._client.mode == "odata" or (self._held and self._held[1].mode == "odata"):
            return None
        code: str | None = None
        ttl = COMPANIES_TTL_S
        try:
            found = await self.read()
            cid = next((c["id"] for c in found.companies if c["name"] == name), None)
            if found.mode == "api" and cid:
                page = await self._client.api_rows(
                    cid,
                    "companyInformation",
                    select="currencyCode",
                    cap=1,
                    budget_s=CURRENCY_BUDGET_S,
                )
                code = text(page.rows[0].get("currencyCode")) if page.rows else None
            elif found.mode != "api":
                return None
        except BcError as exc:
            log.info("bc tools: no local currency, %s", exc.code)
            ttl = CURRENCY_FAILED_TTL_S
        self._currency[name] = (self._clock() + ttl, code)
        return code

    async def api_id(self, name: str) -> str:
        """The API v2.0 id of an allowed company. Raises Refusal."""
        for fresh in (False, True):
            found = await self.read(fresh)
            if found.mode != "api":
                raise Refusal(NEEDS_API)
            for c in found.companies:
                if c["name"] == name:
                    return c["id"]
        raise Refusal(
            f"Business Central has no company '{name}'. "
            "An admin checks the companies in the program setup."
        )


@dataclass(frozen=True)
class _Doc:
    entity: str
    date_field: str


SALES = {
    "order": _Doc("salesOrders", "orderDate"),
    "invoice": _Doc("salesInvoices", "invoiceDate"),
    "credit_memo": _Doc("salesCreditMemos", "creditMemoDate"),
}
PURCHASES = {
    "order": _Doc("purchaseOrders", "orderDate"),
    "invoice": _Doc("purchaseInvoices", "invoiceDate"),
    "credit_memo": _Doc("purchaseCreditMemos", "creditMemoDate"),
}


def _size(payload: dict[str, Any]) -> int:
    """The bytes of the answer, in the JSON form of ``base.answer``."""
    return len(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def _body(company: str | None, page: Page, rows: list[dict[str, Any]], **extra: Any) -> dict:
    """The answer. Rows that do not fit in ``MAX_ANSWER_BYTES`` drop from the
    end, and ``more`` is then true. So a range of 200 long rows answers its
    first rows, and never ``too_large``."""
    body = {"company": company, **extra, "rows": rows, "count": len(rows), "more": page.more}
    if _size(body) <= MAX_ANSWER_BYTES:
        return body
    empty = _size({**body, "rows": [], "count": 0, "more": True})
    # Each kept row adds its own JSON and one comma. Five bytes spare cover
    # the longer digits of ``count``.
    room = MAX_ANSWER_BYTES - empty - 5
    kept = 0
    for row in rows:
        room -= _size(row) + 1
        if room < 0:
            break
        kept += 1
    body.update(rows=rows[:kept], count=kept, more=True)
    while kept and _size(body) > MAX_ANSWER_BYTES:
        kept -= 1
        body.update(rows=rows[:kept], count=kept)
    return body


def _limit(limit: int) -> int:
    # The bounds are checked here, not in the schema, so that a bad value
    # gets one plain sentence (brief section 6.4 rule 5).
    if not 1 <= limit <= LIST_LIMIT:
        raise Refusal(f"The limit is {limit}. Ask for 1 to {LIST_LIMIT} rows.")
    return limit


def _search(query: str | None) -> str | None:
    short(query)
    if query is None or not query.strip():
        return None
    return q.any_of([q.contains("displayName", query), q.startswith("number", query)])


def build_bc_server(client: BcClient, settings: Any) -> FastMCP:
    """The MCP server with the BC read tools. The transport sets the HTTP options."""
    mcp = read_server(settings, "business-central")
    companies = Companies(client)
    _register_companies(mcp, settings, companies)
    _register_lists(mcp, client, settings, companies)
    _register_entries(mcp, client, settings, companies)
    _register_documents(mcp, client, settings, companies)
    compact_schemas(mcp)
    return mcp


def _register_companies(mcp: FastMCP, settings: Any, companies: Companies) -> None:
    @mcp.tool(
        name="bc_companies",
        description="The allowed companies for the company input, and the versions.",
        annotations=READ_ONLY,
    )
    async def bc_companies() -> CallToolResult:
        async def work() -> dict[str, Any]:
            found = await companies.read(fresh=True)
            on_server = {c["name"]: c for c in found.companies}
            # Only allowed companies are named. Another company of the server
            # stays unnamed.
            rows = [
                {
                    "name": n,
                    "display_name": on_server[n]["display_name"] if n in on_server else None,
                    "open": n in on_server,
                }
                for n in settings.allowed_companies
            ]
            return {
                "company": None,
                "mode": found.mode,
                "bc_version": found.version,
                "program_version": __version__,
                "rows": rows,
                "count": len(rows),
                "more": False,
            }

        return await guarded(settings, "bc_companies", work)


def _register_lists(mcp: FastMCP, client: BcClient, settings: Any, companies: Companies) -> None:
    async def listed(
        tool: str,
        entity: str,
        select: str,
        shape: Callable[[dict[str, Any]], dict[str, Any]],
        company: str | None,
        query: str | None,
        limit: int,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            cap = _limit(limit)
            search = _search(query)
            name = pick_company(settings, company)
            cid = await companies.api_id(name)
            page = await client.api_rows(cid, entity, filter=search, select=select, cap=cap)
            return _body(name, page, [shape(r) for r in page.rows])

        return await guarded(settings, tool, work)

    @mcp.tool(name="bc_customers", description="Finds customers.", annotations=READ_ONLY)
    async def bc_customers(
        company: Company = None, query: Query = None, limit: Limit = LIST_DEFAULT
    ) -> CallToolResult:
        return await listed(
            "bc_customers",
            "customers",
            "number,displayName,balanceDue,creditLimit,currencyCode,blocked",
            lambda r: {
                "number": text(r.get("number")),
                "name": text(r.get("displayName")),
                "balance_due": money(r.get("balanceDue"), "balanceDue"),
                "credit_limit": money(r.get("creditLimit"), "creditLimit"),
                "currency": text(r.get("currencyCode")),
                "blocked": text(r.get("blocked")),
            },
            company,
            query,
            limit,
        )

    @mcp.tool(name="bc_vendors", description="Finds vendors.", annotations=READ_ONLY)
    async def bc_vendors(
        company: Company = None, query: Query = None, limit: Limit = LIST_DEFAULT
    ) -> CallToolResult:
        return await listed(
            "bc_vendors",
            "vendors",
            "number,displayName,balance,currencyCode,blocked",
            lambda r: {
                "number": text(r.get("number")),
                "name": text(r.get("displayName")),
                "balance": money(r.get("balance"), "balance"),
                "currency": text(r.get("currencyCode")),
                "blocked": text(r.get("blocked")),
            },
            company,
            query,
            limit,
        )

    @mcp.tool(name="bc_items", description="Finds items, with stock and prices.", annotations=READ_ONLY)
    async def bc_items(
        company: Company = None, query: Query = None, limit: Limit = LIST_DEFAULT
    ) -> CallToolResult:
        return await listed(
            "bc_items",
            "items",
            "number,displayName,inventory,unitPrice,unitCost,baseUnitOfMeasureCode",
            lambda r: {
                "number": text(r.get("number")),
                "name": text(r.get("displayName")),
                "inventory": quantity(r.get("inventory"), "inventory"),
                "unit_price": money(r.get("unitPrice"), "unitPrice"),
                "unit_cost": money(r.get("unitCost"), "unitCost"),
                "base_unit": text(r.get("baseUnitOfMeasureCode")),
            },
            company,
            query,
            limit,
        )


def _entry(value: Any) -> int | str | None:
    """An entry number: a whole number as an int, anything else as text."""
    if isinstance(value, bool):
        return text(value)
    if isinstance(value, int):
        return value
    if isinstance(value, Decimal | float):
        whole = Decimal(repr(value)) if isinstance(value, float) else value
        if whole.is_finite() and whole == whole.to_integral_value():
            return int(whole)
    return text(value)


def _ledger_row(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "entry": _entry(r.get("Entry_No")),
        "date": text(r.get("Posting_Date")),
        "document_type": text(r.get("Document_Type")),
        "document_no": text(r.get("Document_No")),
        "description": text(r.get("Description")),
        "amount": money(r.get("Amount"), "Amount"),
        "remaining": money(r.get("Remaining_Amount"), "Remaining_Amount"),
        "due_date": text(r.get("Due_Date")),
        "open": flag(r.get("Open")),
    }


_LEDGER_SELECT = (
    "Entry_No,Posting_Date,Document_Type,Document_No,Description,"
    "Amount,Remaining_Amount,Due_Date,Open"
)


def _register_entries(mcp: FastMCP, client: BcClient, settings: Any, companies: Companies) -> None:
    @mcp.tool(
        name="bc_gl_entries",
        description="G/L entries in a date range.",
        annotations=READ_ONLY,
    )
    async def bc_gl_entries(
        from_date: Day,
        to_date: Day,
        account: Account = None,
        company: Company = None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            first, last = day_range(from_date, to_date, settings.max_range_days)
            short(account)
            name = pick_company(settings, company)
            cid = await companies.api_id(name)
            currency = await companies.local_currency(name)
            parts = [q.ge("postingDate", first), q.le("postingDate", last)]
            if account:
                parts.append(q.eq("accountNumber", account))
            page = await client.api_rows(
                cid,
                "generalLedgerEntries",
                filter=q.all_of(parts),
                select="entryNumber,postingDate,documentType,documentNumber,"
                "accountNumber,description,debitAmount,creditAmount",
            )
            rows = [
                {
                    "entry": _entry(r.get("entryNumber")),
                    "date": text(r.get("postingDate")),
                    "document_type": text(r.get("documentType")),
                    "document_no": text(r.get("documentNumber")),
                    "account": text(r.get("accountNumber")),
                    "description": text(r.get("description")),
                    "debit": money(r.get("debitAmount"), "debitAmount"),
                    "credit": money(r.get("creditAmount"), "creditAmount"),
                }
                for r in page.rows
            ]
            return _body(
                name, page, rows, currency=currency, from_date=iso(first), to_date=iso(last)
            )

        return await guarded(settings, "bc_gl_entries", work)

    async def ledger(
        tool: str,
        service: str,
        who_field: str,
        who: str,
        from_date: str,
        to_date: str,
        open_only: bool,
        company: str | None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            first, last = day_range(from_date, to_date, settings.max_range_days)
            short(who)
            if not who.strip():
                raise Refusal("Name the number of the customer or the vendor.")
            name = pick_company(settings, company)
            parts = [
                q.eq(who_field, who),
                q.ge("Posting_Date", first),
                q.le("Posting_Date", last),
            ]
            if open_only:
                parts.append(q.eq("Open", True))
            currency = await companies.local_currency(name)
            page = await client.odata_rows(
                name, service, filter=q.all_of(parts), select=_LEDGER_SELECT
            )
            rows = [_ledger_row(r) for r in page.rows]
            return _body(
                name, page, rows, currency=currency, from_date=iso(first), to_date=iso(last)
            )

        return await guarded(settings, tool, work)

    @mcp.tool(
        name="bc_customer_ledger",
        description="Ledger entries of one customer in a date range.",
        annotations=READ_ONLY,
    )
    async def bc_customer_ledger(
        customer: Annotated[str, Field(description="Customer number.")],
        from_date: Day,
        to_date: Day,
        open_only: bool = False,
        company: Company = None,
    ) -> CallToolResult:
        return await ledger(
            "bc_customer_ledger", CUSTOMER_LEDGER, "Customer_No", customer,
            from_date, to_date, open_only, company,
        )

    @mcp.tool(
        name="bc_vendor_ledger",
        description="Ledger entries of one vendor in a date range.",
        annotations=READ_ONLY,
    )
    async def bc_vendor_ledger(
        vendor: Annotated[str, Field(description="Vendor number.")],
        from_date: Day,
        to_date: Day,
        open_only: bool = False,
        company: Company = None,
    ) -> CallToolResult:
        return await ledger(
            "bc_vendor_ledger", VENDOR_LEDGER, "Vendor_No", vendor,
            from_date, to_date, open_only, company,
        )

    @mcp.tool(
        name="bc_balance_at_date",
        description="Account balances on one date, or the trial balance.",
        annotations=READ_ONLY,
    )
    async def bc_balance_at_date(
        date: Day,
        account: Account = None,
        company: Company = None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            on = day(date, "date")
            short(account)
            name = pick_company(settings, company)
            cid = await companies.api_id(name)
            currency = await companies.local_currency(name)
            op = q.le if BALANCE_DATE_OPERATOR == "le" else q.eq
            parts = [op("dateFilter", on)]
            if account:
                parts.append(q.eq("number", account))
            page = await client.api_rows(
                cid,
                "trialBalances",
                filter=q.all_of(parts),
                select="number,display,accountType,balanceAtDateDebit,balanceAtDateCredit",
            )
            rows = [
                {
                    "account": text(r.get("number")),
                    "name": text(r.get("display")),
                    "account_type": text(r.get("accountType")),
                    "balance_debit": money(r.get("balanceAtDateDebit"), "balanceAtDateDebit"),
                    "balance_credit": money(r.get("balanceAtDateCredit"), "balanceAtDateCredit"),
                }
                for r in page.rows
            ]
            return _body(name, page, rows, currency=currency, date=iso(on))

        return await guarded(settings, "bc_balance_at_date", work)


def _register_documents(
    mcp: FastMCP, client: BcClient, settings: Any, companies: Companies
) -> None:
    async def documents(
        tool: str,
        kinds: dict[str, _Doc],
        party: str,
        doc_type: str,
        from_date: str,
        to_date: str,
        who: str | None,
        company: str | None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            doc = kinds.get(doc_type)
            if doc is None:
                raise Refusal("The type is order, invoice or credit_memo.")
            first, last = day_range(from_date, to_date, settings.max_range_days)
            short(who)
            name = pick_company(settings, company)
            cid = await companies.api_id(name)
            parts = [q.ge(doc.date_field, first), q.le(doc.date_field, last)]
            if who:
                parts.append(q.eq(f"{party}Number", who))
            fields = [
                "number", doc.date_field, f"{party}Number", f"{party}Name", "status",
                "totalAmountExcludingTax", "totalAmountIncludingTax", "currencyCode",
            ]
            invoice = party == "customer" and doc_type == "invoice"
            if invoice:
                fields += ["dueDate", "remainingAmount"]
            page = await client.api_rows(
                cid, doc.entity, filter=q.all_of(parts), select=",".join(fields)
            )
            rows = []
            for r in page.rows:
                row = {
                    "number": text(r.get("number")),
                    "date": text(r.get(doc.date_field)),
                    f"{party}_number": text(r.get(f"{party}Number")),
                    f"{party}_name": text(r.get(f"{party}Name")),
                    "status": text(r.get("status")),
                    "amount_excl_tax": money(r.get("totalAmountExcludingTax"), "totalAmountExcludingTax"),
                    "amount_incl_tax": money(r.get("totalAmountIncludingTax"), "totalAmountIncludingTax"),
                    "currency": text(r.get("currencyCode")),
                }
                if invoice:
                    row["due_date"] = text(r.get("dueDate"))
                    row["remaining"] = money(r.get("remainingAmount"), "remainingAmount")
                rows.append(row)
            return _body(
                name, page, rows, type=doc_type, from_date=iso(first), to_date=iso(last)
            )

        return await guarded(settings, tool, work)

    @mcp.tool(
        name="bc_sales_documents",
        description="Sales orders, invoices or credit memos in a date range.",
        annotations=READ_ONLY,
    )
    async def bc_sales_documents(
        type: DocType,
        from_date: Day,
        to_date: Day,
        customer: Annotated[str | None, Field(description="Customer number.")] = None,
        company: Company = None,
    ) -> CallToolResult:
        return await documents(
            "bc_sales_documents", SALES, "customer", type, from_date, to_date, customer, company
        )

    @mcp.tool(
        name="bc_vendor_documents",
        description="Purchase orders, invoices or credit memos in a date range.",
        annotations=READ_ONLY,
    )
    async def bc_vendor_documents(
        type: DocType,
        from_date: Day,
        to_date: Day,
        vendor: Annotated[str | None, Field(description="Vendor number.")] = None,
        company: Company = None,
    ) -> CallToolResult:
        return await documents(
            "bc_vendor_documents", PURCHASES, "vendor", type, from_date, to_date, vendor, company
        )
