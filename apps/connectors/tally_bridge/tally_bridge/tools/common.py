"""What every read tool shares (brief section 6.4 rules 2, 3, 5 and 7, and
section 6.5 rule 4).

- ``answer`` and ``refuse``: compact JSON, or one plain sentence as an MCP
  tool error.
- ``pick_company``: the allow-list. A company that the setup screen did not
  allow is refused by name, and so is every other.
- ``guarded``: runs the work of one call inside the deadline, and turns each
  reader error into one plain sentence. The log keeps the detail.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from datetime import date
from decimal import Decimal
from typing import Any

from mcp.types import CallToolResult, TextContent, ToolAnnotations

from tally_bridge.reader import (
    TallyAnswerError,
    TallyDown,
    TallyNotFound,
    TallyRefused,
    TallyTimeout,
)
from tally_bridge.reader.values import Amount
from tally_bridge.settings import Settings

log = logging.getLogger("tally_bridge.tools")

READ_ONLY = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)

TALLY_DOWN = "TallyPrime is not running on the office machine."
UNREADABLE = "TallyPrime sent an answer that the bridge cannot read."
NONE_ALLOWED = "No company is allowed yet. Choose the companies in the bridge setup."


# Brief section 6.4 rule 4: one answer goes into the model context.
MAX_ANSWER_BYTES = 20_000
TOO_LARGE = "The answer is too large. Ask for a shorter range or a narrower filter."
TEXT_LIMIT = 100


class Refusal(Exception):
    """A plain sentence for the member. The call answers it as a tool error."""


def amount(a: Amount) -> dict[str, Any]:
    return {"amount": a.text, "side": a.side}


_ISO_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def day(text: str, field: str) -> date:
    """A date input. Raises Refusal unless it is exactly YYYY-MM-DD."""
    try:
        if not _ISO_DAY.fullmatch(text):
            raise ValueError
        return date.fromisoformat(text)
    except (ValueError, TypeError):
        raise Refusal(f"Write {field} as YYYY-MM-DD.") from None


def day_range(start: str, end: str, max_days: int) -> tuple[date, date]:
    """A date range of max_days or fewer, both ends included."""
    first, last = day(start, "from_date"), day(end, "to_date")
    if last < first:
        raise Refusal("The end date is before the start date.")
    days = (last - first).days + 1
    if days > max_days:
        raise Refusal(f"The range is {days} days. Ask for {max_days} days or less.")
    return first, last


def short(*texts: str | None) -> None:
    """Refuse a text input that is longer than TEXT_LIMIT."""
    if any(len(t or "") > TEXT_LIMIT for t in texts):
        raise Refusal(f"Keep each name and filter to {TEXT_LIMIT} characters.")


def fy_start(d: date) -> date:
    """The first day of the Indian financial year (1 April) that holds d."""
    return date(d.year if d.month >= 4 else d.year - 1, 4, 1)


def signed(a: Amount) -> Decimal:
    """Credit is plus and debit is minus, for a sum only. Never answered bare."""
    if a.side is None:
        return Decimal(0)
    return a.value if a.side == "Cr" else -a.value


def from_signed(total: Decimal) -> Amount:
    if total == 0:
        return Amount(Decimal(0), None)
    return Amount(abs(total), "Cr" if total > 0 else "Dr")


def iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def answer(payload: dict[str, Any]) -> CallToolResult:
    text = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    return CallToolResult(content=[TextContent(type="text", text=text)])


def fit_rows(body: dict[str, Any], key: str, rows: list[Any], cut: bool = False) -> dict[str, Any]:
    """CONN-7d. Put under *key* the most leading *rows* that keep the answer
    within MAX_ANSWER_BYTES, and set ``row_count`` and ``truncated``. *cut*
    is True when the caller already left rows out. The rest of *body* stays
    whole, so a total in it still covers every row."""

    def place(n: int) -> int:
        body["row_count"] = n
        body["truncated"] = cut or n < len(rows)
        body[key] = rows[:n]
        text = json.dumps(body, separators=(",", ":"), ensure_ascii=False)
        return len(text.encode("utf-8"))

    if place(len(rows)) <= MAX_ANSWER_BYTES:
        return body
    lo, hi = 0, len(rows)  # place(lo) fits or lo is 0, place(hi) does not
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if place(mid) <= MAX_ANSWER_BYTES:
            lo = mid
        else:
            hi = mid
    place(lo)
    return body


def refuse(sentence: str) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=sentence)], isError=True)


def timeout_sentence(deadline_s: float) -> str:
    return f"TallyPrime did not answer in {deadline_s:g} seconds. Try again in a minute."


def _allowed_list(settings: Settings) -> str:
    return ", ".join(settings.allowed_companies)


def pick_company(settings: Settings, company: str | None) -> str:
    """The company of this call, from the allow-list. Raises Refusal."""
    allowed = settings.allowed_companies
    if not allowed:
        raise Refusal(NONE_ALLOWED)
    if company is None or not company.strip():
        if len(allowed) == 1:
            return allowed[0]
        raise Refusal(f"Name the company. The allowed companies are: {_allowed_list(settings)}.")
    if company not in allowed:
        raise Refusal(
            f"The company '{company}' is not allowed. "
            f"The allowed companies are: {_allowed_list(settings)}."
        )
    return company


async def guarded(
    settings: Settings,
    tool: str,
    work: Callable[[], Awaitable[dict[str, Any]]],
    company: str | None = None,
) -> CallToolResult:
    """Run one call. Every failure becomes one plain sentence.

    It also sets ``CALL_CODE``, the result code of the call log (rule 6).
    """
    try:
        result = answer(await asyncio.wait_for(work(), settings.call_deadline_s))
        if len(result.content[0].text.encode("utf-8")) > MAX_ANSWER_BYTES:
            return _coded("too_large", refuse(TOO_LARGE))
        return _coded("ok", result)
    except Refusal as exc:
        return _coded("refused", refuse(str(exc)))
    except TallyDown:
        return _coded("tally_down", refuse(TALLY_DOWN))
    except (TallyTimeout, TimeoutError):
        return _coded("timeout", refuse(timeout_sentence(settings.call_deadline_s)))
    except TallyNotFound as exc:
        log.warning("tally found nothing for %s: %s", tool, exc.detail)
        return _coded("not_found", refuse("TallyPrime has no record that matches."))
    except TallyRefused as exc:
        log.warning("tally refused %s: %s", tool, exc.detail)
        where = f" Check that the company '{company}' is open in TallyPrime." if company else ""
        return _coded("tally_refused", refuse("TallyPrime refused the request." + where))
    except TallyAnswerError as exc:
        log.warning("unreadable answer for %s: %s", tool, exc)
        return _coded("unreadable", refuse(UNREADABLE))


# The result code of the call that runs now. ``guarded`` sets it, and the
# call log reads it after the call (``tools/server.py``).
CALL_CODE: ContextVar[str] = ContextVar("tally_bridge_call_code", default="error")


def _coded(code: str, result: CallToolResult) -> CallToolResult:
    CALL_CODE.set(code)
    return result
