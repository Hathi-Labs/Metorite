"""The read tools (brief section 6.4): ``status`` and ``find_ledgers`` here,
and the seven report tools in ``tools/reports.py``.

Rules of section 6.4 that bind each tool:

1. It sends the four hints of ``READ_ONLY``.
2. It answers compact JSON. An amount is a string with two decimals and a
   ``side`` of ``Dr`` or ``Cr`` (null for zero).
3. It answers ``company``, ``row_count`` and ``truncated``.
5. An error is an MCP tool error in one plain sentence (``common.guarded``).
6. ``tools/list`` never calls Tally. FastMCP answers it from the fixed list.
7. Each call ends inside ``call_deadline_s``.

Each tool takes the optional ``company`` input (the owner's answer of
2026-11-21 on task 3656). Section 6.5 rule 4: only an allowed company passes.

A tool returns a ``CallToolResult`` itself, so it has no output schema to
grow the ``tools/list`` answer.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import date
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import CallToolResult
from pydantic import Field, ValidationError

from tally_bridge import __version__, calllog
from tally_bridge.calllog import CallLimiter
from tally_bridge.localcopy.store import CopyStore
from tally_bridge.reader import (
    TallyAnswerError,
    TallyDown,
    TallyReader,
    TallyRefused,
    TallyTimeout,
    envelope,
    records,
)
from tally_bridge.reader.heavy import heavy_post
from tally_bridge.reader.values import Amount
from tally_bridge.settings import Settings
from tally_bridge.tools.common import (
    CALL_CODE,
    READ_ONLY,
    TEXT_LIMIT,
    Refusal,
    fy_start,
    guarded,
    pick_company,
    refuse,
)
from tally_bridge.tools.fromcopy import (
    balance_gap,
    closing_on_copy,
    copy_ages,
    source_of,
    tally_or_copy,
)
from tally_bridge.tools.reports import register_report_tools

FIND_LIMIT = 50

log = logging.getLogger("tally_bridge.tools")

Company = Annotated[str | None, Field(description="Company name. Optional with one company.")]


# How long find_ledgers keeps one company's ledger list, in seconds. A new
# ledger or a new balance shows after this time at the latest.
LEDGER_CACHE_S = 300
# find_ledgers asks the balance of this many rows, one small request each.
BALANCE_LOOKUPS = 10
BALANCES_SLOW = (
    "TallyPrime did not give every balance in time, so some rows have no closing balance."
)


def _amount(a: Amount) -> dict[str, Any]:
    return {"amount": a.text, "side": a.side}


async def _closing_balances(
    reader: TallyReader,
    settings: Settings,
    ledgers: list[records.Ledger],
    company: str,
    today: date,
    end: float,
) -> tuple[dict[str, Any], str | None]:
    """The closing balance of each ledger on *today*, one small request each.

    Each request is one ledger by its exact name (R06d, a real CLOSINGBALANCE
    in run 5). The lookups stop at *end*, a monotonic time that the caller
    sets from the start of the call, so the names come back inside the call
    deadline. A closed or slow Tally stops the lookups, and the rows left say
    "not given". A ledger that Tally refuses keeps "not given" too (TLR-11,
    verifier findings)."""
    closing: dict[str, Any] = {}
    start = fy_start(today)
    for led in ledgers:
        left = min(settings.tally_timeout_s, end - time.monotonic())
        if left <= 0:
            return closing, BALANCES_SLOW
        try:
            root = await heavy_post(
                reader,
                envelope.one_ledger(led.name, start, today, company=company),
                timeout_s=left,
            )
        except (TallyDown, TallyTimeout):
            return closing, BALANCES_SLOW
        except (TallyRefused, TallyAnswerError):
            continue
        same = [x for x in records.ledgers(root) if x.name.casefold() == led.name.casefold()]
        if same and same[0].closing_given:
            closing[led.name] = _amount(same[0].closing)
    return closing, None


def build_read_server(
    reader: TallyReader, settings: Settings, copy: CopyStore | None = None
) -> FastMCP:
    """The MCP server with the read tools. The transport sets the HTTP options."""
    mcp = _BridgeMCP(CallLimiter(settings.calls_per_minute), name="tally")
    # The ledger list of each company, with the time it was read (TLR-6).
    ledger_cache: dict[str, tuple[float, list[records.Ledger]]] = {}

    @mcp.tool(
        name="status",
        description="Says if TallyPrime is up, which allowed companies are open, and the version.",
        annotations=READ_ONLY,
    )
    async def status() -> CallToolResult:
        async def work() -> dict[str, Any]:
            ages = copy_ages(copy, settings.allowed_companies)
            if not await reader.is_up():
                if not ages:
                    raise TallyDown
                # TallyPrime is closed, and the copy is on: name each copy's age.
                return {
                    "tally": "down",
                    "bridge_version": __version__,
                    "companies": [
                        {"name": n, "open": False, "copy_age_minutes": a} for n, a in ages.items()
                    ],
                }
            try:
                root = await reader.post(envelope.collection("BridgeCompanies", company=None))
                open_now: set[str] | None = set(records.company_names(root))
            except (TallyRefused, TallyAnswerError):
                open_now = None
            companies = [
                {
                    "name": n,
                    "open": None if open_now is None else n in open_now,
                    **({"copy_age_minutes": ages[n]} if ages else {}),
                }
                for n in settings.allowed_companies
            ]
            # Only allowed companies are named. A company that the setup screen
            # did not allow stays unnamed, even when it is open.
            return {"tally": "up", "bridge_version": __version__, "companies": companies}

        return await guarded(settings, "status", work)

    @mcp.tool(
        name="find_ledgers",
        description="Finds ledgers by name, with their group and closing balance.",
        annotations=READ_ONLY,
    )
    async def find_ledgers(
        query: Annotated[str, Field(description="Part of the ledger name.")],
        group: Annotated[str | None, Field(description="Exact group name.")] = None,
        limit: Annotated[int, Field(description="Most rows, 50 or fewer.")] = 20,
        company: Company = None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            # The bounds are checked here, not in the schema, so that a bad
            # value gets one plain sentence (brief section 6.4 rule 5).
            if not 1 <= limit <= FIND_LIMIT:
                raise Refusal(f"The limit is {limit}. Ask for 1 to {FIND_LIMIT} rows.")
            if len(query) > TEXT_LIMIT or len(group or "") > TEXT_LIMIT:
                raise Refusal(f"Keep the query and the group to {TEXT_LIMIT} characters.")
            name = pick_company(settings, company)
            # The query never goes to Tally. The bridge filters here, so no
            # text of the member reaches an envelope. With TallyPrime closed,
            # the local copy answers and names its age (TLY-4).
            today = date.today()
            # The balance lookups must end before the call deadline: they
            # stop at 80 % of it, counted from here, the start of the call.
            balances_end = time.monotonic() + settings.call_deadline_s * 0.8
            held = ledger_cache.get(name)
            snap = None
            if held is not None and time.monotonic() - held[0] < LEDGER_CACHE_S:
                ledgers = held[1]
            else:
                # The names, groups and openings only (TLR-11, TLY-4b). The list with balances
                # (R03b) hung a real TallyPrime for 300 s in run 5, and R03
                # sent 1.79 MB with most balances empty. The bridge keeps the
                # names for LEDGER_CACHE_S, and asks each balance below.
                root, snap = await tally_or_copy(
                    lambda: heavy_post(
                        reader,
                        envelope.ledger_names(company=name),
                        timeout_s=settings.tally_timeout_s,
                    ),
                    copy,
                    name,
                    settings.copy_max_age_days,
                )
                if root is not None:
                    ledgers = records.ledgers(root)
                    ledger_cache[name] = (time.monotonic(), ledgers)
                else:
                    ledgers = snap.ledgers
            needle = query.casefold()
            hits = [
                led
                for led in ledgers
                if needle in led.name.casefold()
                and (group is None or led.group.casefold() == group.casefold())
            ]
            shown = hits[:limit]
            closing: dict[str, Any] = {}
            balances_note = None
            if snap is None:
                closing, balances_note = await _closing_balances(
                    reader, settings, shown[:BALANCE_LOOKUPS], name, today, balances_end
                )
            else:
                # Opening plus the copied entries (TLY-4b). No opening: not given.
                balances_note = balance_gap(snap)
                for led in shown if balances_note is None else []:
                    got = closing_on_copy(snap, led, guarded=True)
                    if got is not None:
                        closing[led.name] = _amount(got)
            rows = [
                {
                    "name": led.name,
                    "group": led.group,
                    # A balance that Tally did not give is "not given", never a zero.
                    "closing": closing.get(led.name),
                }
                for led in shown
            ]
            return {
                "company": name,
                **({"balance_on": today.isoformat()} if snap is None else {}),
                **(
                    {"balances_for_first": BALANCE_LOOKUPS}
                    if snap is None and len(shown) > BALANCE_LOOKUPS
                    else {}
                ),
                "row_count": len(rows),
                "truncated": len(hits) > limit,
                "ledgers": rows,
                **({"balances_note": balances_note} if balances_note else {}),
                **({"source": source_of(snap)} if snap is not None else {}),
            }

        return await guarded(settings, "find_ledgers", work, company=company)

    register_report_tools(mcp, reader, settings, copy)
    _compact_schemas(mcp)
    return mcp


class _BridgeMCP(FastMCP):
    """FastMCP, with three changes that hold for every tool call.

    1. The call limit (brief section 6.5 rule 5): past the limit, the call
       answers one plain sentence and never reaches the tool or Tally.
    2. The call log (rule 6): one line for each call, with no token.
    3. A missing or wrong input answers one plain sentence that names the
       inputs (section 6.4 rule 5), not the raw validation text of pydantic.
    """

    def __init__(self, limiter: CallLimiter, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._limiter = limiter

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        start = time.monotonic()
        code, rows = "error", None
        CALL_CODE.set("error")
        try:
            wait = self._limiter.take()
            if wait:
                code = "rate_limited"
                limit = self._limiter.limit
                return refuse(
                    f"The bridge takes {limit} calls a minute. Try again in {wait} seconds."
                )
            result = await self._checked_call(name, arguments)
            code = CALL_CODE.get()
            rows = _row_count(result)
            return result
        except _InputError:
            code = "bad_input"
            raise
        except ToolError as exc:
            if str(exc).startswith("Unknown tool"):
                code = "unknown_tool"
                raise
            # A crash inside a tool. The member gets one plain sentence, and the
            # log keeps the detail.
            log.exception("tool %s failed", name)
            raise ToolError("The bridge failed on this call. Try again.") from None
        finally:
            calllog.record(name, arguments, code, (time.monotonic() - start) * 1000, rows)

    async def _checked_call(self, name: str, arguments: dict[str, Any]) -> Any:
        try:
            return await super().call_tool(name, arguments)
        except ToolError as exc:
            cause = exc.__cause__
            if not isinstance(cause, ValidationError):
                raise
            fields = sorted({str(e["loc"][0]) for e in cause.errors() if e.get("loc")})
            if not fields:
                raise _InputError("Check the inputs of this call.") from None
            raise _InputError(f"Check these inputs: {', '.join(fields)}.") from None


class _InputError(ToolError):
    """A missing or wrong input, as one plain sentence."""


def _row_count(result: Any) -> int | None:
    if not isinstance(result, CallToolResult) or result.isError or not result.content:
        return None
    try:
        value = json.loads(result.content[0].text).get("row_count")
    except (ValueError, AttributeError):
        return None
    return value if isinstance(value, int) else None


def _compact_schemas(mcp: FastMCP) -> None:
    """Keep the tools/list answer small (brief section 6.4 rule 8).

    Pydantic adds a ``title`` to each input and wraps an optional input in
    ``anyOf`` with null. Neither tells the agent anything. An optional input
    keeps its default of null and stays out of ``required``.
    """
    for tool in mcp._tool_manager.list_tools():
        schema = tool.parameters
        schema.pop("title", None)
        for prop in schema.get("properties", {}).values():
            prop.pop("title", None)
            kinds = prop.pop("anyOf", None)
            if kinds:
                prop["type"] = next(k["type"] for k in kinds if k.get("type") != "null")
