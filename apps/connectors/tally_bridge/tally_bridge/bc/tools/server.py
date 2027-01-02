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
7. A cut answer says why and what to do next (``_body``): ``cut_by``,
   ``kept``, and ``next_after`` or ``hint``. A range tool sorts by one key and
   takes ``after``, so a cut list goes on and reads each row once. The cursor
   is ONE field with ``gt``: BC refuses an ``or`` over two fields.
8. ``bc_totals`` never gives a part as a total. When it could not read each
   row, ``complete`` is false and there is no sum at all.

**To confirm with the recorder (BC-OP-5).** The API v2.0 field names, the
OData V4 field names of pages 25 and 29, the operator of
``trialBalances.dateFilter`` (``BALANCE_DATE_OPERATOR``) and the text form of
its amounts. The fixtures of this slice are SYNTHETIC.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult
from pydantic import Field

from tally_bridge import __version__
from tally_bridge.bc.reader import (
    BcClient,
    BcError,
    BcTimeout,
    BcUnreadable,
    Detected,
    Page,
    Scan,
)
from tally_bridge.bc.reader import query as q
from tally_bridge.bc.tools.guard import guarded
from tally_bridge.bc.tools.values import flag, money, quantity, text, total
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

#: The most characters of a customer, vendor or item number in BC. BC can
#: refuse a longer text in a filter on that field.
NUMBER_LENGTH = 20
#: The most G/L accounts of one call.
MAX_ACCOUNTS = 20
#: The refusal of an input with no text in it.
BLANK = "An input is blank. Write its value, or leave the input out."
#: The hint of a cut list with a cursor.
GO_ON = "Not all rows. For the next ones, send next_after as after, with the same other inputs."
#: The hint of a cut inside one group of equal numbers.
SAME_KEY = "Too many rows have one number, so no after goes on. Ask for a shorter range."
#: The part of the time left that a full scan may use. The rest is for the
#: answer, so a scan that is too long says ``complete: false`` in time.
SCAN_SHARE = 0.95

NEEDS_API = "This tool needs Business Central 17 or later."

log = logging.getLogger("tally_bridge.bc.tools")

# The descriptions say which question each tool answers, in the first 80
# characters. All schemas together cost 1,500 tokens or less, or Metorite
# hides the tools behind loaders (§3.8.15.5, "The budget of tools/list").
# An input with a clear name has no description: a wrong date or limit gets a
# sentence that says what is right, and a cut answer says how to go on.
# ``bc_companies`` names the allowed companies for ``company``.
Company = str | None
Day = str
MaybeDay = str | None
Query = str | None
Limit = int
DocType = Literal["order", "invoice", "credit_memo"]
Accounts = list[str] | None
AfterEntry = int | None
AfterNumber = str | None
DocNumber = str | None
AnyDocType = Literal[
    "sales_order", "sales_invoice", "sales_credit_memo",
    "purchase_order", "purchase_invoice", "purchase_credit_memo",
]
TotalType = Literal[
    "sales_order", "sales_invoice", "sales_credit_memo",
    "purchase_order", "purchase_invoice", "purchase_credit_memo", "gl",
]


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
    #: The entity of its lines, and the price field of a line.
    lines: str
    price: str


SALES = {
    "order": _Doc("salesOrders", "orderDate", "salesOrderLines", "unitPrice"),
    "invoice": _Doc("salesInvoices", "invoiceDate", "salesInvoiceLines", "unitPrice"),
    "credit_memo": _Doc("salesCreditMemos", "creditMemoDate", "salesCreditMemoLines", "unitPrice"),
}
PURCHASES = {
    "order": _Doc("purchaseOrders", "orderDate", "purchaseOrderLines", "directUnitCost"),
    "invoice": _Doc("purchaseInvoices", "invoiceDate", "purchaseInvoiceLines", "unitCost"),
    "credit_memo": _Doc("purchaseCreditMemos", "creditMemoDate", "purchaseCreditMemoLines", "unitCost"),
}


def _size(payload: dict[str, Any]) -> int:
    """The bytes of the answer, in the JSON form of ``base.answer``."""
    return len(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def _whole(kept: int, keys: list[Any], next_key: Any) -> int:
    """The cut, moved back to the end of a group of equal keys.

    ``after`` asks for keys above the last kept one. So two rows with one key,
    such as a draft and a posted invoice with one number, must not stand on
    the two sides of a cut. *next_key* is the key past the last row, or None
    when the reader did not see it: then the last group may go on."""
    following = keys[kept] if kept < len(keys) else next_key
    if following is None:
        following = keys[kept - 1]
    whole = kept
    while whole and keys[whole - 1] == following:
        whole -= 1
    return whole


def _body(
    company: str | None,
    page: Page,
    rows: list[dict[str, Any]],
    *,
    keys: list[Any] | None = None,
    next_key: Any = None,
    page_cut: str = "pages",
    hint: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """The answer. Rows that do not fit in ``MAX_ANSWER_BYTES`` drop from the
    end. So a range of 200 long rows answers its first rows, and never
    ``too_large``.

    A cut answer has ``more: true``, ``cut_by`` (``size``, or *page_cut* when
    the reader stopped first) and ``kept``. With *keys*, the sort key of each
    row, it has ``next_after``, the ``after`` of the next call, and a hint
    that says so. Else it has *hint*."""
    body = {"company": company, **extra, "rows": rows, "count": len(rows), "more": page.more}
    if not page.more and _size(body) <= MAX_ANSWER_BYTES:
        return body

    def cut(kept: int, cut_by: str) -> dict[str, Any]:
        out = {
            **body, "rows": rows[:kept], "count": kept, "more": True,
            "cut_by": cut_by, "kept": kept,
        }
        if keys is not None:
            out["next_after"] = keys[kept - 1] if kept else None
            out["hint"] = GO_ON if kept else "Ask for a shorter range."
        elif hint:
            out["hint"] = hint
        return out

    # Each kept row adds its own JSON and one comma. 60 bytes spare cover the
    # longer digits of the counts and the longest cursor.
    room = MAX_ANSWER_BYTES - _size(cut(0, page_cut)) - len(GO_ON) - 60
    fits = 0
    for row in rows:
        room -= _size(row) + 1
        if room < 0:
            break
        fits += 1
    cut_by = "size" if fits < len(rows) else page_cut
    if keys is not None and fits:
        whole = _whole(fits, keys, next_key)
        if not whole:
            # One key fills the whole answer, so no cursor can go on.
            return {**cut(fits, cut_by), "next_after": None, "hint": SAME_KEY}
        fits = whole
    return cut(fits, cut_by)


def _named(value: str | None) -> str | None:
    """A text input, or None when it is not given. A text with nothing in it
    is refused: it must not widen a read of one customer to all."""
    short(value)
    if value is None:
        return None
    if not value.strip():
        raise Refusal(BLANK)
    return value.strip()


def _dates(
    start: str | None, end: str | None, settings: Any, document: str | None
) -> tuple[date, date] | None:
    """The range, or None for a call that names one document and no dates."""
    start, end = _named(start), _named(end)
    if document and not start and not end:
        return None
    if not start or not end:
        raise Refusal("Give from_date and to_date, or the number of one document.")
    return day_range(start, end, settings.max_range_days)


def _account_list(accounts: list[str] | None) -> list[str]:
    """The account numbers of a call, each one once."""
    # BC compares a code with no regard to case, so "ab1" and "AB1" are one.
    if accounts is not None and not accounts:
        # An empty list from an earlier step must not mean "all accounts".
        raise Refusal(BLANK)
    held: dict[str, str] = {}
    for given in accounts or []:
        number = _named(given)
        if number:
            held.setdefault(number.casefold(), number)
    out = list(held.values())
    if len(out) > MAX_ACCOUNTS:
        raise Refusal(f"That is {len(out)} accounts. Ask for {MAX_ACCOUNTS} or fewer.")
    return out


def _in_accounts(numbers: list[str]) -> str:
    """``or`` on ONE field, which BC accepts."""
    parts = [q.eq("accountNumber", n) for n in numbers]
    return parts[0] if len(parts) == 1 else q.any_of(parts)


def _in_order(keys: list[Any]) -> bool:
    """False when no BC server can sort *keys* in this order.

    Entry numbers compare as numbers. Document numbers compare inside one
    series: the numbers that differ in digits alone, such as SO-0009 and
    SO-0010. The order of two series depends on the collation of the
    database, which the program does not know."""
    last: dict[str, Any] = {}
    for key in keys:
        if isinstance(key, str):
            key = key.casefold()
            series = re.sub("[0-9]", "0", key)
        elif isinstance(key, int):
            series = ""
        else:
            continue
        if series in last and key < last[series]:
            return False
        last[series] = key
    return True


def _went_on(after: Any, keys: list[Any], next_key: Any) -> None:
    """The keys must rise, from the cursor to the first row past the cut. A
    key at or below the cursor means that BC did not apply it, and the list
    would repeat. Keys out of order mean that BC did not sort, and a cut
    would lose rows in silence."""
    if after is not None and after in keys:
        raise BcUnreadable("a row at the cursor came back")
    if not _in_order([after, *keys, next_key]):
        raise BcUnreadable("the rows are not in the order of the cursor")


def _range_text(dates: tuple[date, date] | None) -> dict[str, Any]:
    return {"from_date": iso(dates[0]), "to_date": iso(dates[1])} if dates else {}


def _limit(limit: int) -> int:
    # The bounds are checked here, not in the schema, so that a bad value
    # gets one plain sentence (brief section 6.4 rule 5).
    if not 1 <= limit <= LIST_LIMIT:
        raise Refusal(f"The limit is {limit}. Ask for 1 to {LIST_LIMIT} rows.")
    return limit


def _searches(query: str | None) -> list[str | None]:
    """One filter for each read of a list tool. A query looks at two fields,
    and BC refuses an ``or`` over two fields, so it is two reads. The number
    comes first, because a member who writes a number means that one row. A
    text longer than a number can only be a name, so it is one read."""
    wanted = _named(query or None)
    if wanted is None:
        return [None]
    by_name = q.contains("displayName", wanted)
    return [by_name] if len(wanted) > NUMBER_LENGTH else [q.startswith("number", wanted), by_name]


def _joined(pages: list[Page], cap: int) -> Page:
    """The rows of all *pages*, each number one time, and *cap* rows at most.
    ``more`` is true when one read was cut, or the sum is."""
    if len(pages) == 1:
        return pages[0]
    rows: list[dict[str, Any]] = []
    held: set[Any] = set()
    for row in (r for page in pages for r in page.rows):
        number = text(row.get("number"))
        if number is None or number not in held:
            held.add(number)
            rows.append(row)
    return Page(rows[:cap], more=len(rows) > cap or any(page.more for page in pages))


def build_bc_server(client: BcClient, settings: Any) -> FastMCP:
    """The MCP server with the BC read tools. The transport sets the HTTP options."""
    mcp = read_server(settings, "business-central")
    companies = Companies(client)
    _register_companies(mcp, settings, companies)
    _register_lists(mcp, client, settings, companies)
    _register_entries(mcp, client, settings, companies)
    _register_ledgers(mcp, client, settings, companies)
    _register_documents(mcp, client, settings, companies)
    _register_lines(mcp, client, settings, companies)
    _register_totals(mcp, client, settings, companies)
    compact_schemas(mcp, strict=True)
    # Version 0.1 named one account. The schema shows `accounts` alone, and the
    # old input still filters for a saved call.
    mcp.old_inputs["bc_gl_entries"] = {"account"}
    mcp._tool_manager.get_tool("bc_gl_entries").parameters["properties"].pop("account")
    return mcp


def _register_companies(mcp: FastMCP, settings: Any, companies: Companies) -> None:
    @mcp.tool(
        name="bc_companies",
        description="The allowed companies, and the versions.",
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
            searches = _searches(query)
            name = pick_company(settings, company)
            cid = await companies.api_id(name)
            page = _joined(
                [
                    await client.api_rows(cid, entity, filter=f, select=select, cap=cap)
                    for f in searches
                ],
                cap,
            )
            return _body(
                name, page, [shape(r) for r in page.rows], page_cut="limit",
                hint="Ask for a higher limit, or a narrower query.",
            )

        return await guarded(settings, tool, work)

    @mcp.tool(name="bc_customers", description="Customers: balance due now, credit limit.", annotations=READ_ONLY)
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

    @mcp.tool(name="bc_vendors", description="Vendors: what we owe now.", annotations=READ_ONLY)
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

    @mcp.tool(name="bc_items", description="Items: stock now, price, cost.", annotations=READ_ONLY)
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


def _entries_body(
    company: str,
    page: Page,
    rows: list[dict[str, Any]],
    key: str,
    after: int | None,
    **extra: Any,
) -> dict[str, Any]:
    """The answer of a list of entries, with the entry number as its cursor."""
    keys = [r["entry"] for r in rows]
    next_key = _entry(page.next_row.get(key)) if page.next_row else None
    _went_on(after, keys, next_key)
    if not all(isinstance(k, int) for k in keys):
        # ``after`` is a whole number, so there is no cursor.
        return _body(company, page, rows, hint="Ask for a shorter range.", **extra)
    return _body(company, page, rows, keys=keys, next_key=next_key, **extra)


def _register_entries(mcp: FastMCP, client: BcClient, settings: Any, companies: Companies) -> None:
    @mcp.tool(
        name="bc_gl_entries",
        description="G/L entries by date, or of one document_no (its GST, TDS). For a sum: "
        "bc_totals.",
        annotations=READ_ONLY,
    )
    async def bc_gl_entries(
        from_date: MaybeDay = None,
        to_date: MaybeDay = None,
        accounts: Accounts = None,
        document_no: DocNumber = None,
        after: AfterEntry = None,
        company: Company = None,
        account: str | None = None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            document = _named(document_no)
            dates = _dates(from_date, to_date, settings, document)
            if account is not None:
                numbers = _account_list([account, *(accounts or [])])
            else:
                numbers = _account_list(accounts)
            name = pick_company(settings, company)
            cid = await companies.api_id(name)
            currency = await companies.local_currency(name)
            parts = []
            if dates:
                parts += [q.ge("postingDate", dates[0]), q.le("postingDate", dates[1])]
            if document:
                parts.append(q.eq("documentNumber", document))
            if numbers:
                parts.append(_in_accounts(numbers))
            if after is not None:
                parts.append(q.gt("entryNumber", after))
            page = await client.api_rows(
                cid,
                "generalLedgerEntries",
                filter=q.all_of(parts),
                select="entryNumber,postingDate,documentType,documentNumber,"
                "accountNumber,description,debitAmount,creditAmount",
                orderby="entryNumber",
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
            return _entries_body(
                name, page, rows, "entryNumber", after, currency=currency,
                **({"document_no": document} if document else {}), **_range_text(dates),
            )

        return await guarded(settings, "bc_gl_entries", work)


def _register_ledgers(mcp: FastMCP, client: BcClient, settings: Any, companies: Companies) -> None:
    async def ledger(
        tool: str,
        service: str,
        who_field: str,
        who: str,
        from_date: str,
        to_date: str,
        open_only: bool,
        after: int | None,
        company: str | None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            first, last = day_range(from_date, to_date, settings.max_range_days)
            short(who)
            if not who.strip():
                raise Refusal("Name the number of the customer or the vendor.")
            name = pick_company(settings, company)
            parts = [
                q.eq(who_field, who.strip()),
                q.ge("Posting_Date", first),
                q.le("Posting_Date", last),
            ]
            if open_only:
                parts.append(q.eq("Open", True))
            if after is not None:
                parts.append(q.gt("Entry_No", after))
            currency = await companies.local_currency(name)
            page = await client.odata_rows(
                name, service, filter=q.all_of(parts), select=_LEDGER_SELECT, orderby="Entry_No"
            )
            rows = [_ledger_row(r) for r in page.rows]
            return _entries_body(
                name, page, rows, "Entry_No", after, currency=currency,
                from_date=iso(first), to_date=iso(last),
            )

        return await guarded(settings, tool, work)

    @mcp.tool(
        name="bc_customer_ledger",
        description="Invoices and payments of one customer number: open amounts, due dates.",
        annotations=READ_ONLY,
    )
    async def bc_customer_ledger(
        customer: str,
        from_date: Day,
        to_date: Day,
        open_only: bool = False,
        after: AfterEntry = None,
        company: Company = None,
    ) -> CallToolResult:
        return await ledger(
            "bc_customer_ledger", CUSTOMER_LEDGER, "Customer_No", customer,
            from_date, to_date, open_only, after, company,
        )

    @mcp.tool(
        name="bc_vendor_ledger",
        description="Invoices and payments of one vendor number: open amounts, due dates.",
        annotations=READ_ONLY,
    )
    async def bc_vendor_ledger(
        vendor: str,
        from_date: Day,
        to_date: Day,
        open_only: bool = False,
        after: AfterEntry = None,
        company: Company = None,
    ) -> CallToolResult:
        return await ledger(
            "bc_vendor_ledger", VENDOR_LEDGER, "Vendor_No", vendor,
            from_date, to_date, open_only, after, company,
        )

    @mcp.tool(
        name="bc_balance_at_date",
        description="Balance of one account on a date, or the trial balance.",
        annotations=READ_ONLY,
    )
    async def bc_balance_at_date(
        date: Day,
        account: str | None = None,
        company: Company = None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            on = day(date, "date")
            number = _named(account)
            name = pick_company(settings, company)
            cid = await companies.api_id(name)
            currency = await companies.local_currency(name)
            op = q.le if BALANCE_DATE_OPERATOR == "le" else q.eq
            parts = [op("dateFilter", on)]
            if number:
                parts.append(q.eq("number", number))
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
            return _body(
                name, page, rows, hint="Name one account.", currency=currency, date=iso(on)
            )

        return await guarded(settings, "bc_balance_at_date", work)


def _register_documents(
    mcp: FastMCP, client: BcClient, settings: Any, companies: Companies
) -> None:
    async def documents(
        tool: str,
        kinds: dict[str, _Doc],
        party: str,
        doc_type: str,
        from_date: str | None,
        to_date: str | None,
        who: str | None,
        number: str | None,
        after: str | None,
        company: str | None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            doc = kinds.get(doc_type)
            if doc is None:
                raise Refusal("The type is order, invoice or credit_memo.")
            one, start, party_no = _named(number), _named(after), _named(who)
            dates = _dates(from_date, to_date, settings, one)
            name = pick_company(settings, company)
            cid = await companies.api_id(name)
            parts = []
            if dates:
                parts += [q.ge(doc.date_field, dates[0]), q.le(doc.date_field, dates[1])]
            if one:
                parts.append(q.eq("number", one))
            if party_no:
                parts.append(q.eq(f"{party}Number", party_no))
            if start:
                parts.append(q.gt("number", start))
            fields = [
                "number", doc.date_field, f"{party}Number", f"{party}Name", "status",
                "totalAmountExcludingTax", "totalAmountIncludingTax", "currencyCode",
            ]
            invoice = party == "customer" and doc_type == "invoice"
            if invoice:
                fields += ["dueDate", "remainingAmount"]
            page = await client.api_rows(
                cid, doc.entity, filter=q.all_of(parts), select=",".join(fields),
                orderby="number",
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
            keys = [r["number"] for r in rows]
            next_key = text(page.next_row.get("number")) if page.next_row else None
            _went_on(start, keys, next_key)
            return _body(
                name, page, rows, keys=keys, next_key=next_key,
                type=doc_type, **({"number": one} if one else {}), **_range_text(dates),
            )

        return await guarded(settings, tool, work)

    @mcp.tool(
        name="bc_sales_documents",
        description="Sales documents by date, customer number or own number. Totals: bc_totals.",
        annotations=READ_ONLY,
    )
    async def bc_sales_documents(
        type: DocType,
        from_date: MaybeDay = None,
        to_date: MaybeDay = None,
        number: DocNumber = None,
        customer: str | None = None,
        after: AfterNumber = None,
        company: Company = None,
    ) -> CallToolResult:
        return await documents(
            "bc_sales_documents", SALES, "customer", type, from_date, to_date, customer,
            number, after, company,
        )

    @mcp.tool(
        name="bc_vendor_documents",
        description="Purchase documents by date, vendor number or own number. Totals: bc_totals.",
        annotations=READ_ONLY,
    )
    async def bc_vendor_documents(
        type: DocType,
        from_date: MaybeDay = None,
        to_date: MaybeDay = None,
        number: DocNumber = None,
        vendor: str | None = None,
        after: AfterNumber = None,
        company: Company = None,
    ) -> CallToolResult:
        return await documents(
            "bc_vendor_documents", PURCHASES, "vendor", type, from_date, to_date, vendor,
            number, after, company,
        )


#: The document types of ``bc_totals`` and ``bc_document_lines``, with the
#: party of each one.
DOCUMENTS: dict[str, tuple[_Doc, str]] = {
    **{f"sales_{kind}": (doc, "customer") for kind, doc in SALES.items()},
    **{f"purchase_{kind}": (doc, "vendor") for kind, doc in PURCHASES.items()},
}


class _Once:
    """Refuses a row that BC gives twice in one scan. A sum would be wrong."""

    def __init__(self) -> None:
        self._seen: set[Any] = set()

    def check(self, row: dict[str, Any]) -> None:
        key = row.get("id")
        if not key or key in self._seen:
            raise BcUnreadable("a row with no id, or a row that came twice")
        self._seen.add(key)


def _register_lines(mcp: FastMCP, client: BcClient, settings: Any, companies: Companies) -> None:
    async def one_document(cid: str, doc: _Doc, kind: str, number: str) -> dict[str, Any]:
        """The header of the document. A draft and a posted document can have
        one number, and then the posted one is meant."""
        page = await client.api_rows(
            cid, doc.entity, filter=q.eq("number", number),
            select="id,number,status,currencyCode", cap=5,
        )
        words = kind.replace("_", " ")
        if not page.rows:
            raise Refusal(
                f"Business Central has no {words} with the number '{number}'. "
                "An order that is fully invoiced is there as an invoice only."
            )
        if len(page.rows) == 1:
            return page.rows[0]
        posted = [r for r in page.rows if text(r.get("status")) != "Draft"]
        if len(posted) != 1:
            raise Refusal(f"More than one {words} has the number '{number}'.")
        return posted[0]

    @mcp.tool(
        name="bc_document_lines",
        description="Lines of one document: items, quantities, prices, tax. GST, TDS: "
        "bc_gl_entries.",
        annotations=READ_ONLY,
    )
    async def bc_document_lines(
        type: AnyDocType,
        number: str,
        after: AfterEntry = None,
        company: Company = None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            start = time.monotonic()
            doc, _ = DOCUMENTS[type]
            one = _named(number)
            if not one:
                raise Refusal("Give the number of the document.")
            name = pick_company(settings, company)
            cid = await companies.api_id(name)
            header = await one_document(cid, doc, type, one)
            currency = text(header.get("currencyCode")) or await companies.local_currency(name)
            found: list[dict[str, Any]] = []
            once = _Once()

            def each(lines: list[dict[str, Any]]) -> None:
                for line in lines:
                    once.check(line)
                found.extend(lines)

            scan = await client.api_scan(
                cid, doc.lines, each,
                child_of=(doc.entity, str(header.get("id") or "")),
                select=f"id,sequence,lineType,lineObjectNumber,description,quantity,"
                f"unitOfMeasureCode,{doc.price},discountAmount,invoiceDiscountAllocation,"
                f"amountExcludingTax,taxCode,taxPercent,totalTaxAmount,amountIncludingTax,"
                "netAmount,netAmountIncludingTax",
                budget_s=_scan_budget(settings, start),
            )
            if not scan.complete:
                raise BcTimeout(f"the lines stopped after {scan.rows_read} rows")
            rows = [_line_row(r, doc.price) for r in found]
            if not all(isinstance(r["line"], int) for r in rows):
                raise BcUnreadable("a line with no whole number in sequence")
            # The program read every line, so it sorts and it applies the cursor.
            rows.sort(key=lambda r: r["line"])
            if after is not None:
                rows = [r for r in rows if r["line"] > after]
            return _body(
                name, Page(rows, False), rows, keys=[r["line"] for r in rows],
                type=type, number=one, status=text(header.get("status")), currency=currency,
            )

        return await guarded(settings, "bc_document_lines", work)


def _line_row(r: dict[str, Any], price: str) -> dict[str, Any]:
    return {
        "line": _entry(r.get("sequence")),
        "line_type": text(r.get("lineType")),
        "number": text(r.get("lineObjectNumber")),
        "description": text(r.get("description")),
        "quantity": quantity(r.get("quantity"), "quantity"),
        "unit": text(r.get("unitOfMeasureCode")),
        "unit_price": money(r.get(price), price),
        "discount": money(r.get("discountAmount"), "discountAmount"),
        "invoice_discount": money(r.get("invoiceDiscountAllocation"), "invoiceDiscountAllocation"),
        "amount_excl_tax": money(r.get("amountExcludingTax"), "amountExcludingTax"),
        "tax_code": text(r.get("taxCode")),
        "tax_percent": quantity(r.get("taxPercent"), "taxPercent"),
        "tax_amount": money(r.get("totalTaxAmount"), "totalTaxAmount"),
        "amount_incl_tax": money(r.get("amountIncludingTax"), "amountIncludingTax"),
        # After the invoice discount. These add up to the total of the document.
        "net_excl_tax": money(r.get("netAmount"), "netAmount"),
        "net_incl_tax": money(r.get("netAmountIncludingTax"), "netAmountIncludingTax"),
    }


def _scan_budget(settings: Any, start: float) -> float:
    """The seconds that a scan may use, for a call that began at *start*."""
    left = settings.call_deadline_s - (time.monotonic() - start)
    return max(0.01, left * SCAN_SHARE)


@dataclass
class _DocSum:
    documents: int = 0
    excl: Decimal = Decimal(0)
    incl: Decimal = Decimal(0)

    def add(self, excl: Decimal, incl: Decimal) -> None:
        self.documents += 1
        self.excl += excl
        self.incl += incl

    def shown(self) -> dict[str, Any]:
        return {
            "documents": self.documents,
            "amount_excl_tax": money(self.excl),
            "amount_incl_tax": money(self.incl),
        }


#: The note of a total with an unknown local currency beside other currencies.
LOCAL_UNKNOWN = (
    "Business Central did not give the local currency. The row with no currency is in it, "
    "and another row can be in the same currency."
)


#: The note of a total for a party with no document.
NO_PARTY = (
    "No document of this party in the range. The party input is a customer or vendor "
    "number, not a name."
)
#: The note of a G/L total with an account that has no entry.
NO_ENTRY = (
    "No entry was posted to: {}. Each one can be a heading or total account, a wrong "
    "number, or an account with no posting in the range."
)


class _DocTotals:
    """One sum for each currency, and in it one sum for each status. Amounts
    in two currencies never go into one sum."""

    select = "id,status,currencyCode,totalAmountExcludingTax,totalAmountIncludingTax"

    def __init__(self, local: str | None, party: str | None = None) -> None:
        self._local, self._party = local, party
        self._once = _Once()
        self._all: dict[str | None, _DocSum] = {}
        self._by_status: dict[str | None, dict[str, _DocSum]] = {}

    def add(self, rows: list[dict[str, Any]]) -> None:
        for r in rows:
            self._once.check(r)
            # A blank code is the local currency.
            code = text(r.get("currencyCode")) or self._local
            excl = total(r.get("totalAmountExcludingTax"), "totalAmountExcludingTax")
            incl = total(r.get("totalAmountIncludingTax"), "totalAmountIncludingTax")
            self._all.setdefault(code, _DocSum()).add(excl, incl)
            status = text(r.get("status")) or "none"
            self._by_status.setdefault(code, {}).setdefault(status, _DocSum()).add(excl, incl)

    def note(self) -> str | None:
        """What a reader of the rows must know before the number goes on."""
        if self._party and not self._all:
            return NO_PARTY
        # Two rows can be one currency when BC did not give the local code.
        return LOCAL_UNKNOWN if None in self._all and len(self._all) > 1 else None

    def rows(self) -> list[dict[str, Any]]:
        return [
            {
                "currency": code,
                **self._all[code].shown(),
                "by_status": {k: v.shown() for k, v in sorted(self._by_status[code].items())},
            }
            for code in sorted(self._all, key=lambda c: c or "")
        ]


class _AccountTotals:
    """The debit, the credit and the net of each asked G/L account."""

    select = "id,accountNumber,debitAmount,creditAmount"

    def __init__(self, accounts: list[str]) -> None:
        self._once = _Once()
        self._sums = {a: [0, Decimal(0), Decimal(0)] for a in accounts}
        # BC compares a code with no regard to case.
        self._name = {a.casefold(): a for a in accounts}

    def add(self, rows: list[dict[str, Any]]) -> None:
        for r in rows:
            self._once.check(r)
            account = self._name.get((text(r.get("accountNumber")) or "").casefold())
            if account is None:
                raise BcUnreadable("an entry of an account that the filter did not name")
            held = self._sums[account]
            held[0] += 1
            held[1] += total(r.get("debitAmount"), "debitAmount")
            held[2] += total(r.get("creditAmount"), "creditAmount")

    def note(self) -> str | None:
        """Zero is not an answer for a heading account or a wrong number."""
        empty = [account for account, held in self._sums.items() if not held[0]]
        return NO_ENTRY.format(", ".join(empty)) if empty else None

    def rows(self) -> list[dict[str, Any]]:
        return [
            {
                "account": account,
                "entries": entries,
                "debit": money(debit),
                "credit": money(credit),
                "net": money(debit - credit),
            }
            for account, (entries, debit, credit) in self._sums.items()
        ]


def _totals_body(
    company: str, scan: Scan, sums: _DocTotals | _AccountTotals, **extra: Any
) -> dict[str, Any]:
    """The answer of ``bc_totals``. A scan that did not end gives NO sum."""
    rows = sums.rows() if scan.complete else []
    body = {
        "company": company, **extra, "complete": scan.complete, "rows_read": scan.rows_read,
        "rows": rows, "count": len(rows), "more": not scan.complete,
    }
    if scan.complete and sums.note():
        body["note"] = sums.note()
    if not scan.complete:
        body["cut_by"] = scan.cut_by
        body["hint"] = (
            "This is not a total. Ask for a shorter range, and add the parts only when "
            "each one is complete."
        )
    return body


def _register_totals(mcp: FastMCP, client: BcClient, settings: Any, companies: Companies) -> None:
    @mcp.tool(
        name="bc_totals",
        description="How much we sold or bought, how many documents, or sums of G/L accounts. "
        "Drafts count. Credit memos are not subtracted.",
        annotations=READ_ONLY,
    )
    async def bc_totals(
        type: TotalType,
        from_date: Day,
        to_date: Day,
        party: Annotated[
            str | None, Field(description="Customer or vendor number.")
        ] = None,
        accounts: Accounts = None,
        company: Company = None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            start = time.monotonic()
            first, last = day_range(from_date, to_date, settings.max_range_days)
            who, numbers = _named(party), _account_list(accounts)
            if type == "gl" and (who or not numbers):
                raise Refusal("With type gl, give accounts and no party.")
            if type != "gl" and numbers:
                raise Refusal("The accounts input needs type gl.")
            name = pick_company(settings, company)
            cid = await companies.api_id(name)
            local = await companies.local_currency(name)
            extra: dict[str, Any] = {"type": type}
            sums: _DocTotals | _AccountTotals
            if type == "gl":
                entity, date_field = "generalLedgerEntries", "postingDate"
                more_parts = [_in_accounts(numbers)]
                sums = _AccountTotals(numbers)
                extra["currency"] = local
            else:
                doc, side = DOCUMENTS[type]
                entity, date_field = doc.entity, doc.date_field
                more_parts = [q.eq(f"{side}Number", who)] if who else []
                sums = _DocTotals(local, who)
                if who:
                    extra["party"] = who
            extra["date_field"] = date_field
            scan = await client.api_scan(
                cid, entity, sums.add,
                filter=q.all_of([q.ge(date_field, first), q.le(date_field, last), *more_parts]),
                select=sums.select,
                budget_s=_scan_budget(settings, start),
            )
            return _totals_body(
                name, scan, sums, **extra, from_date=iso(first), to_date=iso(last)
            )

        return await guarded(settings, "bc_totals", work)
