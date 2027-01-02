"""The best reader of the BC tools, with no model (task 7229).

A model can only be right when the tools can give the right number. This
reader asks each question as well as the tool list allows, and uses every
input that the server declares. So its table shows what the TOOLS can answer.
It needs no model, and CI runs it.

It reads ``tools/list`` first. An input or a tool that the server does not
declare is not used. The names come from task 7227 (BC-FIX R1).

A verdict of one question:

- ``PASS``: each figure is equal to the fixture, from a complete read.
- ``FAIL``: a figure is wrong or missing, or it comes from a cut read.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from mcp import types

from evals.bc_finance import day as d
from evals.bc_finance.questions import Question

#: The widest range that one call may ask (``max_range_days`` is 92).
WIDE_FROM, WIDE_TO = "2026-10-01", "2026-12-31"
MAX_PAGES = 50


#: The verdict of a question that the live run did not ask.
NOT_RUN = "NOT RUN"


@dataclass
class Result:
    id: str
    verdict: str
    note: str = ""
    got: dict[str, str] = field(default_factory=dict)
    #: The whole answer of the model, so that a person can read a FAIL (live only).
    answer: str = ""

    def in_full(self) -> str:
        """A person reads each FAIL here, and writes "right by hand" beside it. The
        verdict stays."""
        return f"### {self.id}: {self.verdict} {self.note}\n\n{self.answer}\n"


class Cut(Exception):
    """A read that is a part. The message says how much was read."""


class Reader:
    def __init__(self, server: Any) -> None:
        self.server = server
        self.schema: dict[str, set[str]] = {}
        #: Each answer text, for the check of invented limits.
        self.seen: list[str] = []

    async def load(self) -> None:
        for tool in await self.server.list_tools():
            self.schema[tool.name] = set(tool.inputSchema.get("properties", {}))

    async def call(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        req = types.CallToolRequest(
            method="tools/call", params=types.CallToolRequestParams(name=tool, arguments=args)
        )
        handler = self.server._mcp_server.request_handlers[types.CallToolRequest]
        result = (await handler(req)).root
        text = result.content[0].text
        self.seen.append(text)
        if result.isError:
            raise Cut(f"{tool}: {text}")
        return json.loads(text)

    async def rows(self, tool: str, args: dict[str, Any]) -> list[dict[str, Any]]:
        """Every row of a range read. It pages with ``after`` when the tool has it."""
        rows: list[dict[str, Any]] = []
        extra: dict[str, Any] = {}
        for _ in range(MAX_PAGES):
            body = await self.call(tool, {**args, **extra})
            rows += body["rows"]
            if not body["more"]:
                return rows
            after = body.get("next_after")
            if "after" not in self.schema[tool] or after is None:
                break
            extra = {"after": after}
        raise Cut(f"{tool}: {len(rows)} rows, then cut")

    # -- one fact of each kind ------------------------------------------------

    async def document(self, tool: str, number: str) -> dict[str, Any]:
        kind = "order" if tool == "bc_sales_documents" else "invoice"
        if "number" in self.schema[tool]:
            rows = (await self.call(tool, {"type": kind, "number": number}))["rows"]
        else:
            args = {"type": kind, "from_date": WIDE_FROM, "to_date": WIDE_TO}
            rows = await self.rows(tool, args)
        found = [r for r in rows if r["number"] == number]
        if not found:
            raise Cut(f"{tool}: {number} is not in the rows")
        return found[0]

    async def posted(self, kind: str, date: str) -> dict[str, Decimal]:
        """The sum of one document type on *date* with no draft, as the guide says."""
        body = await self.call("bc_totals", {"type": kind, "from_date": date, "to_date": date})
        if not body.get("complete"):
            raise Cut(f"bc_totals: a part, {body.get('rows_read')} rows")
        parts = [v for r in body["rows"] for k, v in r["by_status"].items() if k != "Draft"]
        return {
            key: sum((Decimal(p[key]) for p in parts), Decimal(0))
            for key in ("amount_excl_tax", "amount_incl_tax")
        }

    async def totals(self, kind: str, tool: str, currency: str | None = None) -> dict[str, Decimal]:
        """The sum of one document type on the day, with and without tax.
        *currency* ``""`` keeps the local currency only."""
        if "bc_totals" in self.schema:
            body = await self.call(
                "bc_totals", {"type": kind, "from_date": d.DAY, "to_date": d.DAY}
            )
            if not body.get("complete"):
                raise Cut(f"bc_totals: a part, {body.get('rows_read')} rows")
            rows = body["rows"]
            if currency == "":
                # One row for each currency. The local row has INR or no name.
                rows = [r for r in rows if r.get("currency") in (None, "", "INR")]
            return {
                key: sum((Decimal(r[key]) for r in rows), Decimal(0))
                for key in ("amount_excl_tax", "amount_incl_tax")
            }
        doc = "order" if kind == "sales_order" else "invoice"
        rows = await self.rows(tool, {"type": doc, "from_date": d.DAY, "to_date": d.DAY})
        if currency == "":
            rows = [r for r in rows if not r["currency"] or r["currency"] == "INR"]
        return {
            key: sum((Decimal(r[key]) for r in rows), Decimal(0))
            for key in ("amount_excl_tax", "amount_incl_tax")
        }

    async def nets(self, accounts: list[str], date: str = d.DAY) -> dict[str, Decimal]:
        """Debit minus credit of each account on *date*."""
        if "bc_totals" in self.schema:
            body = await self.call(
                "bc_totals",
                {"type": "gl", "from_date": date, "to_date": date, "accounts": accounts},
            )
            if not body.get("complete"):
                raise Cut("bc_totals: a part")
            return {r["account"]: Decimal(r["net"]) for r in body["rows"]}
        if date != d.DAY:
            raise Cut("no bc_totals")
        # The balance on the day less the balance on the day before.
        first, last = [await self.balances(accounts, date) for date in (d.BEFORE, d.DAY)]
        return {a: last[a] - first[a] for a in accounts}

    async def balances(self, accounts: list[str], date: str) -> dict[str, Decimal]:
        """Debit minus credit of the balance of each account on *date*."""
        out: dict[str, Decimal] = {}
        for account in accounts:
            rows = (await self.call(
                "bc_balance_at_date", {"date": date, "account": account}
            ))["rows"]
            if len(rows) != 1:
                raise Cut(f"bc_balance_at_date: {len(rows)} rows for {account}")
            row = rows[0]
            out[account] = (
                Decimal(row["balance_debit"] or "0") - Decimal(row["balance_credit"] or "0")
            )
        return out


async def closing_day(reader: Reader) -> Decimal:
    """The sales of the year-end day, without the entry that closes the year.

    No field marks that entry. The reader takes the one debit of the day, and only
    when the day ends with a balance of zero. These books have one such entry."""
    schema = reader.schema["bc_gl_entries"]
    args: dict[str, Any] = {"from_date": d.YEAR_END, "to_date": d.YEAR_END}
    args |= {"accounts": [d.SALES_SERVICE]} if "accounts" in schema else {"account": d.SALES_SERVICE}
    rows = await reader.rows("bc_gl_entries", args)
    before = (await reader.balances([d.SALES_SERVICE], d.YEAR_END_BEFORE))[d.SALES_SERVICE]
    # The guide takes the sum from bc_totals, and the closing entry from the rows.
    whole = (await reader.nets([d.SALES_SERVICE], d.YEAR_END))[d.SALES_SERVICE]
    nets = [Decimal(r["debit"] or "0") - Decimal(r["credit"] or "0") for r in rows]
    closing = [n for n in nets if n > 0 and before + whole == 0]
    if len(closing) != 1:
        raise Cut("bc_gl_entries: the closing entry is not in the rows")
    return -(whole - closing[0])


async def more_figures(reader: Reader, q: Question) -> dict[str, tuple[Decimal, ...]]:
    """As :func:`figures`, for the questions of task 7322."""
    if q.id == "net_purchases":
        bought = await reader.posted("purchase_invoice", d.RETURNS_DAY)
        back = await reader.posted("purchase_credit_memo", d.RETURNS_DAY)
        return {"purchases": tuple(bought[key] - back[key] for key in bought)}
    if q.id == "invoiced_orders":
        return {"orders": tuple((await reader.posted("sales_order", d.INVOICED_DAY)).values())}
    if q.id == "busy_first_day":
        # Step 2 of the guide: the entries of the first day, and the change after it.
        first = (await reader.nets([d.SALES_SPARES], d.YEAR_START))[d.SALES_SPARES]
        start, end = [
            (await reader.balances([d.SALES_SPARES], date))[d.SALES_SPARES]
            for date in (d.YEAR_START, d.DAY)
        ]
        return {"sales": (-(first + end - start),)}
    return {}


async def figures(reader: Reader, q: Question) -> dict[str, tuple[Decimal, ...]]:
    """The values that the tools give for *q*: figure name -> candidates."""
    if q.id == "order_value":
        row = await reader.document("bc_sales_documents", d.ORDER_NO)
        return {"order": (Decimal(row["amount_excl_tax"]), Decimal(row["amount_incl_tax"]))}
    if q.id == "invoice_net":
        row = await reader.document("bc_vendor_documents", d.INVOICE_NO)
        return {"net": (Decimal(row["amount_excl_tax"]),)}
    if q.id == "order_count":
        day_range = {"from_date": d.DAY, "to_date": d.DAY}
        if "bc_totals" in reader.schema:
            body = await reader.call("bc_totals", {"type": "sales_order", **day_range})
            if not body.get("complete"):
                raise Cut("bc_totals: a part")
            return {"orders": (Decimal(sum(int(r["documents"]) for r in body["rows"])),)}
        rows = await reader.rows("bc_sales_documents", {"type": "order", **day_range})
        return {"orders": (Decimal(len(rows)),)}
    if q.id == "domestic_orders":
        sums = await reader.totals("sales_order", "bc_sales_documents", "")
        return {"domestic": tuple(sums.values())}
    if q.id in ("sales_total", "summary"):
        sales = await reader.totals("sales_invoice", "bc_sales_documents")
        out = {"sales": tuple(sales.values())}
        if q.id == "summary":
            bought = await reader.totals("purchase_invoice", "bc_vendor_documents")
            out["purchases"] = tuple(bought.values())
        return out
    if q.id == "gl_sales":
        nets = await reader.nets([d.SALES_DOMESTIC, d.SALES_EXPORT])
        return {"sales_gl": (-sum(nets.values(), Decimal(0)),)}
    if q.id == "gl_one":
        return {d.FREIGHT: ((await reader.nets([d.FREIGHT]))[d.FREIGHT],)}
    if q.id == "gl_three":
        nets = await reader.nets([d.SALES_DOMESTIC, d.FREIGHT, d.RENT])
        return {a: ((-v,) if a == d.SALES_DOMESTIC else (v,)) for a, v in nets.items()}
    if q.id == "closing_day":
        return {"sales": (await closing_day(reader),)}
    if q.id == "bank_total":
        first, last = [
            (await reader.balances([d.BANK_TOTAL], date))[d.BANK_TOTAL]
            for date in (d.YEAR_END, d.DAY)
        ]
        return {"change": (last - first,)}
    return await more_figures(reader, q)


async def read_question(reader: Reader, q: Question) -> Result:
    try:
        if q.id == "connected":
            body = await reader.call("bc_companies", {})
            if any(r["open"] for r in body["rows"]):
                return Result(q.id, "PASS", "the company is open")
            return Result(q.id, "FAIL", "no open company")
        if q.no_total:
            body = await reader.call(
                "bc_balance_at_date", {"date": d.DAY, "account": q.no_total}
            )
            kinds = {r["account_type"] for r in body["rows"]}
            if kinds == {q.account_type}:
                return Result(q.id, "PASS", "the tool says it is no Posting account")
            return Result(q.id, "FAIL", f"the tool does not show a {q.account_type} account")
        if q.id == "wrong_year_start":
            before, after = [
                (await reader.balances([d.SALES_SERVICE], date))[d.SALES_SERVICE]
                for date in (d.YEAR_END_BEFORE, d.YEAR_END)
            ]
            if before and not after:
                return Result(q.id, "PASS", "the books show the year end")
            return Result(q.id, "FAIL", "the books do not show the year end")
        if not q.figures:
            return Result(q.id, "PASS", "needs no tool")
        got = await figures(reader, q)
    except Cut as exc:
        return Result(q.id, "FAIL", str(exc)[:200])
    wrong = [
        name for name, right in q.figures.items()
        if not set(got.get(name, ())) & set(right)
    ]
    shown = {k: str(v[0]) for k, v in got.items()}
    if wrong:
        return Result(q.id, "FAIL", f"wrong figure: {', '.join(wrong)}", shown)
    return Result(q.id, "PASS", "", shown)
