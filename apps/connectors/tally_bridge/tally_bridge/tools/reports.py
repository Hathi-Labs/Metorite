"""The report tools of brief section 6.4: tools 3 to 9.

Each tool follows the rules in ``tools/server.py``. In short: it takes the
optional ``company``, the dates are ``YYYY-MM-DD``, an amount is a string with
two decimals and a side, and every failure is one plain sentence.

The date inputs are ``from_date`` and ``to_date``, because ``from`` is a
reserved word in Python. A filter (party, item, voucher type) runs inside the
bridge, so the text of the member never reaches Tally.

**Not proven yet.** The shapes of the answers are SYNTHETIC until the README's
recordings land. ``ledger_statement`` reads the closing balance of the ledger
on the to-date, and the opening of the range is the closing less the movement.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from mcp.types import CallToolResult
from pydantic import Field

from tally_bridge.localcopy.store import CopyStore
from tally_bridge.reader import (
    TallyAnswerError,
    TallyDown,
    TallyReader,
    TallyTimeout,
    envelope,
    records,
)
from tally_bridge.reader.heavy import heavy_post
from tally_bridge.settings import Settings
from tally_bridge.tools.books import Books, Window
from tally_bridge.tools.common import (
    READ_ONLY,
    Refusal,
    amount,
    day,
    day_range,
    fit_rows,
    from_signed,
    fy_start,
    guarded,
    iso,
    pick_company,
    short,
    signed,
)
from tally_bridge.tools.fromcopy import fresh_copy, source_of, statement_from_copy, tally_or_copy

VOUCHER_DAYS = 31
PL_DAYS = 366
PAGE = 50

Company = Annotated[str | None, Field(description="Company name. Optional with one company.")]
Day = Annotated[str, Field(description="YYYY-MM-DD.")]


# The one sign rule lives in tools/common.py, for the local copy too (TLY-4b).
log = logging.getLogger("tally_bridge.tools")
_signed = signed
_from_signed = from_signed


#: CONN-7d. The parties that ``outstanding`` lists with their totals.
TOP_PARTIES = 25


def _party_totals(bills: list[Any]) -> tuple[int, list[dict[str, Any]]]:
    """The count of parties, and the TOP_PARTIES largest by amount, each
    with its net total and its count of bills."""
    sums: dict[str, Decimal] = {}
    counts: dict[str, int] = {}
    for b in bills:
        sums[b.party] = sums.get(b.party, Decimal(0)) + _signed(b.amount)
        counts[b.party] = counts.get(b.party, 0) + 1
    top = sorted(sums, key=lambda p: (-abs(sums[p]), p))[:TOP_PARTIES]
    return len(sums), [
        {"party": p, "bill_count": counts[p], **amount(_from_signed(sums[p]))} for p in top
    ]


def _rows(items: list[Any], cap: int) -> tuple[list[Any], bool]:
    return items[:cap], len(items) > cap


def register_report_tools(
    mcp: FastMCP,
    reader: TallyReader,
    settings: Settings,
    copy: CopyStore | None = None,
    books: Books | None = None,
) -> None:
    books = books or Books(reader, settings)
    _balances(mcp, reader, settings, books)
    _ledgers(mcp, reader, settings, books, copy)
    _vouchers(mcp, reader, settings, books, copy)
    _stock(mcp, reader, settings, books)


async def _window_or_down(
    books: Books, company: str, first: date, last: date
) -> tuple[Window, bool]:
    """The window, and True when Tally was found closed while reading it.

    A tool with a local copy goes to the copy at once then. On Windows a
    closed port waits for the whole timeout, so a second request would pass
    the call deadline before the copy answers (TLR-7).
    """
    try:
        return await books.window(company, first, last), False
    except TallyDown:
        return Window(first, last), True


def _read_unless_down(
    down: bool, read: Callable[[], Awaitable[Any]]
) -> Callable[[], Awaitable[Any]]:
    async def run() -> Any:
        if down:
            raise TallyDown
        return await read()

    return run


def _noted(body: dict[str, Any], w: Window) -> dict[str, Any]:
    """Adds the note of a range that was clamped to the start of the books."""
    if w.note:
        body["range_note"] = w.note
    return body


def _balances(mcp: FastMCP, reader: TallyReader, settings: Settings, books: Books) -> None:
    cap = settings.max_rows

    @mcp.tool(
        name="trial_balance",
        description="Each group's debit and credit totals on one date.",
        annotations=READ_ONLY,
    )
    async def trial_balance(as_of: Day, company: Company = None) -> CallToolResult:
        async def work() -> dict[str, Any]:
            # TLY-4b: no copy fallback. A group total needs every ledger's
            # closing and the group tree, and the copy keeps no tree.
            on = day(as_of, "as_of")
            name = pick_company(settings, company)
            w = await books.window(name, fy_start(on), on)
            root = await reader.post(
                envelope.report("Trial Balance", company=name, from_date=w.first, to_date=w.last)
            )
            groups, cut = _rows(records.trial_balance(root), cap)
            return _noted(
                {
                    "company": name,
                    "as_of": on.isoformat(),
                    "row_count": len(groups),
                    "truncated": cut,
                    "groups": [
                        {"name": g.name, "debit": g.debit.text, "credit": g.credit.text}
                        for g in groups
                    ],
                },
                w,
            )

        return await guarded(settings, "trial_balance", work, company=company)

    @mcp.tool(
        name="profit_and_loss",
        description="Income and expense groups over a range, and the net result.",
        annotations=READ_ONLY,
    )
    async def profit_and_loss(
        from_date: Day, to_date: Day, company: Company = None
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            first, last = day_range(from_date, to_date, PL_DAYS)
            name = pick_company(settings, company)
            w = await books.window(name, first, last)
            first, last = w.first, w.last
            root = await reader.post(
                envelope.report("Profit and Loss", company=name, from_date=first, to_date=last)
            )
            lines = records.profit_and_loss(root)
            # Group rows only: a detail row is already inside its group row.
            net = _from_signed(sum((_signed(x.amount) for x in lines if not x.detail), Decimal(0)))
            shown, cut = _rows(lines, cap)
            return _noted(
                {
                    "company": name,
                    "from": first.isoformat(),
                    "to": last.isoformat(),
                    "row_count": len(shown),
                    "truncated": cut,
                    "groups": [
                        {
                            "name": x.name,
                            "level": "detail" if x.detail else "group",
                            **amount(x.amount),
                        }
                        for x in shown
                    ],
                    # Credit over debit is a profit. The sign rule is not proven yet.
                    "net": {
                        **amount(net),
                        "result": {"Cr": "profit", "Dr": "loss"}.get(net.side or ""),
                    },
                },
                w,
            )

        return await guarded(settings, "profit_and_loss", work, company=company)


def _ledgers(
    mcp: FastMCP, reader: TallyReader, settings: Settings, books: Books, copy: CopyStore | None
) -> None:
    cap = settings.max_rows

    @mcp.tool(
        name="ledger_statement",
        description="One ledger's entries over a range of 92 days or less.",
        annotations=READ_ONLY,
    )
    async def ledger_statement(
        ledger: Annotated[str, Field(description="Exact ledger name.")],
        from_date: Day,
        to_date: Day,
        company: Company = None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            short(ledger)
            first, last = day_range(from_date, to_date, settings.max_range_days)
            name = pick_company(settings, company)
            w, down = await _window_or_down(books, name, first, last)
            if down:
                # TallyPrime is closed: the copy answers, or the sentence of
                # fromcopy.fresh_copy refuses (too old), or TallyDown goes up.
                snap = fresh_copy(copy, name, settings.copy_max_age_days)
                if snap is None:
                    raise TallyDown
                body = statement_from_copy(snap, ledger, first, last, cap)
                if body is None:
                    raise Refusal(f"The company '{name}' has no ledger named '{ledger}'.")
                return body
            first, last = w.first, w.last
            # R06, the Ledger Vouchers report, answered <ENVELOPE></ENVELOPE>
            # (2026-12-02). That answer is the same for an empty month and
            # for a ledger name that Tally did not match, so the report
            # cannot tell them apart. Two collections replace it (TLR-5):
            # the ledger itself, with its balance on the to-date, and the
            # vouchers of the range that touch it.
            found = records.ledgers(
                await reader.post(envelope.one_ledger(ledger, first, last, company=name))
            )
            match = [x for x in found if x.name.casefold() == ledger.casefold()]
            if not match:
                raise Refusal(f"The company '{name}' has no ledger named '{ledger}'.")
            led = match[0]
            vouchers = [
                v
                for v in records.vouchers(
                    await heavy_post(
                        reader,
                        envelope.ledger_vouchers(led.name, first, last, company=name),
                        timeout_s=settings.tally_timeout_s,
                    )
                )
                if v.on is not None and first <= v.on <= last
            ]
            vouchers.sort(key=lambda v: (v.on, v.number))
            lines = []
            moved = Decimal(0)
            for v in vouchers:
                own = [e for e in v.entries if e.ledger.casefold() == led.name.casefold()]
                if not own:
                    continue
                net = sum((_signed(e.amount) for e in own), Decimal(0))
                moved += net
                other = [e.ledger for e in v.entries if e.ledger.casefold() != led.name.casefold()]
                lines.append(
                    {
                        "date": iso(v.on),
                        "voucher_type": v.voucher_type,
                        "number": v.number,
                        "ledger": other[0] if other else "",
                        "narration": v.narration,
                        **amount(_from_signed(net)),
                    }
                )
            rows, cut = _rows(lines, cap)
            if led.closing_given:
                closing = _from_signed(_signed(led.closing))
                opening: Any = amount(_from_signed(_signed(closing) - moved))
                closing_out: Any = amount(closing)
            else:
                opening = closing_out = None
            return _noted(
                {
                    "company": name,
                    "ledger": led.name,
                    "from": first.isoformat(),
                    "to": last.isoformat(),
                    "opening": opening,
                    "closing": closing_out,
                    "row_count": len(rows),
                    "truncated": cut,
                    "rows": rows,
                    **({"note": "No entries in this range."} if not lines else {}),
                },
                w,
            )

        return await guarded(settings, "ledger_statement", work, company=company)

    @mcp.tool(
        name="outstanding",
        description="Open bills to receive or pay on one date, with age in days.",
        annotations=READ_ONLY,
    )
    async def outstanding(
        side: Annotated[str, Field(description="receivable or payable.")],
        as_of: Day,
        party: Annotated[str | None, Field(description="Exact party name.")] = None,
        company: Company = None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            if side not in ("receivable", "payable"):
                raise Refusal("Set side to receivable or payable.")
            short(party)
            on = day(as_of, "as_of")
            name = pick_company(settings, company)
            await books.window(name, on, on)
            report = "Bills Receivable" if side == "receivable" else "Bills Payable"
            root = await reader.post(envelope.report(report, company=name, to_date=on))
            found = [
                b
                for b in records.bills(root)
                if party is None or b.party.casefold() == party.casefold()
            ]
            total = _from_signed(sum((_signed(b.amount) for b in found), Decimal(0)))
            bills, cut = _rows(found, cap)
            body: dict[str, Any] = {
                "company": name,
                "side": side,
                "as_of": on.isoformat(),
                "row_count": len(bills),
                "truncated": cut,
                # Every bill, also the ones that the answer leaves out.
                "total": amount(total),
            }
            if party is None:
                # CONN-7d: all parties. The largest parties first, so the
                # answer is useful when the bills do not fit.
                body["party_count"], body["parties"] = _party_totals(found)
            rows = [
                {
                    "date": iso(b.on),
                    "ref": b.ref,
                    "party": b.party,
                    "due": iso(b.due),
                    "age_days": _age(b.due or b.on, on),
                    "overdue_days": b.overdue_days,
                    **amount(b.amount),
                }
                for b in bills
            ]
            return fit_rows(body, "bills", rows, cut)

        return await guarded(settings, "outstanding", work, company=company)


def _vouchers(
    mcp: FastMCP, reader: TallyReader, settings: Settings, books: Books, copy: CopyStore | None
) -> None:
    @mcp.tool(
        name="list_vouchers",
        description="Vouchers over 31 days or less, one page at a time.",
        annotations=READ_ONLY,
    )
    async def list_vouchers(
        from_date: Day,
        to_date: Day,
        voucher_type: Annotated[str | None, Field(description="Such as Sales.")] = None,
        party: Annotated[str | None, Field(description="Exact party name.")] = None,
        cursor: Annotated[str | None, Field(description="next_cursor of the last page.")] = None,
        company: Company = None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            short(voucher_type, party)
            start = _cursor(cursor)
            first, last = day_range(from_date, to_date, VOUCHER_DAYS)
            name = pick_company(settings, company)
            w, down = await _window_or_down(books, name, first, last)
            first, last = w.first, w.last
            # CONN-7e: the small type list first, with its own short limit, so
            # it never costs the rows of the heavy read below.
            kinds, type_note, lost = await _kinds(reader, voucher_type, name, live=not down)
            # A type read that found Tally closed or stuck means the heavy read
            # would wait again and pass the call deadline before the local
            # copy answers (books.py, TLR-7). So the copy answers at once. With
            # no copy, a stuck or busy Tally is a timeout, never "not running".
            if lost == "timeout" and not _usable_copy(copy, name, settings.copy_max_age_days):
                raise TallyTimeout
            down = down or bool(lost)
            root, snap = await tally_or_copy(
                _read_unless_down(
                    down,
                    lambda: heavy_post(
                        reader,
                        envelope.vouchers_in_range(first, last, company=name),
                        timeout_s=settings.tally_timeout_s,
                    ),
                ),
                copy,
                name,
                settings.copy_max_age_days,
            )
            listed = _listed(root, snap, first, last)
            found = [
                v
                for v in listed
                if (kinds is None or v.voucher_type.casefold() in kinds)
                and (party is None or v.party.casefold() == party.casefold())
            ]
            page = found[start : start + PAGE]
            more = start + PAGE < len(found)
            body: dict[str, Any] = {
                "company": name,
                "from": first.isoformat(),
                "to": last.isoformat(),
                "row_count": len(page),
                "truncated": more,
                "vouchers": [
                    {
                        "number": v.number,
                        "date": iso(v.on),
                        "type": v.voucher_type,
                        "party": v.party,
                        **amount(v.amount),
                        "guid": v.guid,
                    }
                    for v in page
                ],
            }
            _type_fields(body, kinds, found, type_note, from_copy=root is None)
            if more:
                body["next_cursor"] = str(start + PAGE)
            if snap is not None:
                body["source"] = source_of(snap)
            return _noted(body, w)

        return await guarded(settings, "list_vouchers", work, company=company)

    @mcp.tool(
        name="get_voucher",
        description="One voucher by guid, or by voucher_type and number.",
        annotations=READ_ONLY,
    )
    async def get_voucher(
        guid: Annotated[str | None, Field(description="GUID from list_vouchers.")] = None,
        voucher_type: Annotated[
            str | None, Field(description="With number, such as Sales.")
        ] = None,
        number: Annotated[str | None, Field(description="With voucher_type.")] = None,
        company: Company = None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            name, request = _voucher_request(guid, voucher_type, number, company)
            root, snap = await tally_or_copy(
                lambda: reader.post(request), copy, name, settings.copy_max_age_days
            )
            found = _found(root, snap, guid, voucher_type, number)
            if not found:
                raise Refusal("No voucher matches in this company.")
            if len(found) > 1:
                raise Refusal(
                    f"{len(found)} vouchers have that type and number. "
                    "Ask with the GUID from list_vouchers."
                )
            v = found[0]
            return {
                "company": name,
                "guid": v.guid or guid,
                "number": v.number,
                "date": iso(v.on),
                "type": v.voucher_type,
                "party": v.party,
                "narration": v.narration,
                "row_count": len(v.entries) + len(v.stock),
                "truncated": False,
                "ledger_entries": [{"ledger": e.ledger, **amount(e.amount)} for e in v.entries],
                "stock_entries": [
                    {"item": s.item, "quantity": s.quantity, "rate": s.rate, **amount(s.amount)}
                    for s in v.stock
                ],
                **({"source": source_of(snap)} if snap is not None else {}),
            }

        def _voucher_request(guid, voucher_type, number, company) -> tuple[str, bytes]:
            by_number = voucher_type is not None or number is not None
            if (guid is None) == (not by_number):
                raise Refusal("Give the guid, or the voucher_type and the number.")
            if guid is not None:
                if not envelope.is_guid(guid):
                    raise Refusal("That is not a Tally voucher GUID. Find it with list_vouchers.")
                name = pick_company(settings, company)
                return name, envelope.voucher(guid, company=name)
            if not voucher_type or not number:
                raise Refusal("Give both the voucher_type and the number.")
            short(voucher_type, number)
            name = pick_company(settings, company)
            return name, envelope.voucher_by_number(voucher_type, number, company=name)

        return await guarded(settings, "get_voucher", work, company=company)


def _stock(mcp: FastMCP, reader: TallyReader, settings: Settings, books: Books) -> None:
    cap = settings.max_rows

    @mcp.tool(
        name="stock_summary",
        description="Stock items on one date: quantity, unit, rate and value.",
        annotations=READ_ONLY,
    )
    async def stock_summary(
        as_of: Day,
        item: Annotated[str | None, Field(description="Part of the item name.")] = None,
        company: Company = None,
    ) -> CallToolResult:
        async def work() -> dict[str, Any]:
            short(item)
            on = day(as_of, "as_of")
            name = pick_company(settings, company)
            await books.window(name, on, on)
            root = await reader.post(envelope.report("Stock Summary", company=name, to_date=on))
            found = [
                s
                for s in records.stock_summary(root)
                if item is None or item.casefold() in s.item.casefold()
            ]
            lines, cut = _rows(found, cap)
            return {
                "company": name,
                "as_of": on.isoformat(),
                "row_count": len(lines),
                "truncated": cut,
                "items": [
                    {
                        "item": s.item,
                        "quantity": s.quantity,
                        "unit": s.unit,
                        "rate": s.rate,
                        "value": amount(s.value),
                    }
                    for s in lines
                ],
            }

        return await guarded(settings, "stock_summary", work, company=company)


#: CONN-7e. The limit of the type list read, in seconds. The list is small.
TYPES_TIMEOUT_S = 5.0
TYPES_NOTE = (
    "TallyPrime did not send its voucher types, so only the exact type name "
    "matched. A child type, such as Sales GST under Sales, may be missing."
)
COPY_TYPES_NOTE = (
    "This answer comes from the local copy, so only the exact type name matched. "
    "A child type, such as Sales GST under Sales, may be missing."
)


def _usable_copy(copy: CopyStore | None, company: str, max_age_days: int) -> bool:
    """CONN-7e. True when the local copy may answer. A copy that is too old
    counts as none: its refusal says TallyPrime is not running, and after a
    timeout Tally may run and only be busy."""
    try:
        return fresh_copy(copy, company, max_age_days) is not None
    except Refusal:
        return False


def _type_fields(
    body: dict[str, Any], kinds: set[str] | None, found: list[Any], note: str, from_copy: bool
) -> None:
    """CONN-7e. With a type: the matched types, and a note when only the
    exact name could match (the type list failed, or the local copy)."""
    if kinds is None:
        return
    body["types"] = sorted({v.voucher_type for v in found})
    # The copy note only when the exact name alone matched: a type list that
    # was read before Tally closed still covers the child types.
    note = note or (COPY_TYPES_NOTE if from_copy and len(kinds) == 1 else "")
    if note:
        body["types_note"] = note


async def _kinds(
    reader: TallyReader, voucher_type: str | None, company: str, live: bool
) -> tuple[set[str] | None, str, str]:
    """CONN-7e. The casefolded voucher types that *voucher_type* covers: the
    type and every child type, so "Sales" also finds "Sales GST". None with
    no type. Returns (types, note, lost).

    lost is "down" when Tally is closed, and "timeout" when it sent nothing
    in TYPES_TIMEOUT_S (stuck, or busy with another call). Then the types are
    the exact name, and the caller goes to the local copy at once. A refusal
    or an unreadable list: the exact name, with a note, and Tally stays live
    (lost is "")."""
    if voucher_type is None:
        return None, "", ""
    exact = {voucher_type.casefold()}
    if not live:
        return exact, "", ""
    request = envelope.collection("BridgeVoucherTypes", company=company)
    try:
        masters = await asyncio.wait_for(reader.post(request), TYPES_TIMEOUT_S)
    except TallyDown:
        log.warning("the voucher types did not read: TallyDown")
        return exact, "", "down"
    except (TimeoutError, TallyTimeout) as exc:
        log.warning("the voucher types did not read: %s", type(exc).__name__)
        return exact, "", "timeout"
    except TallyAnswerError as exc:
        log.warning("the voucher types did not read: %s", type(exc).__name__)
        return exact, TYPES_NOTE, ""
    return records.types_under(records.voucher_types(masters), voucher_type), "", ""


def _listed(root: Any, snap: Any, first: date, last: date) -> list[Any]:
    """The vouchers of [first, last], from TallyPrime or from the local copy."""
    if root is not None:
        # The period of the request bounds the answer. A voucher outside it
        # never reaches the member, whatever a Tally sends.
        return sorted(
            (v for v in records.vouchers(root) if v.on is None or first <= v.on <= last),
            key=lambda v: (v.on or first, v.number),
        )
    return sorted(
        (v for v in snap.vouchers.values() if v.on and first <= v.on <= last),
        key=lambda v: (v.on, v.number),
    )


def _found(
    root: Any, snap: Any, guid: str | None, voucher_type: str | None, number: str | None
) -> list[Any]:
    """The vouchers that match, from TallyPrime or from the local copy."""
    if root is not None:
        found = records.vouchers(root)
        # The filter runs in Tally. If a Tally ever ignores it, the bridge
        # still answers the one voucher asked for, never the whole book.
        if guid is not None:
            return [v for v in found if v.guid.lower() == guid.lower()]
        return found
    if guid is not None:
        return [snap.vouchers[guid]] if guid in snap.vouchers else []
    return [
        v for v in snap.vouchers.values() if v.voucher_type == voucher_type and v.number == number
    ]


def _age(since: date | None, on: date) -> int | None:
    return (on - since).days if since else None


def _cursor(cursor: str | None) -> int:
    if cursor is None or cursor == "":
        return 0
    if not cursor.isdigit() or len(cursor) > 6:
        raise Refusal("That cursor is not valid. Ask for the first page again.")
    return int(cursor)
