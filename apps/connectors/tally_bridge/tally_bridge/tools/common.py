"""What every Tally read tool shares (brief section 6.4 rules 2, 3, 5 and 7,
and section 6.5 rule 4).

The helpers of every connector kind live in ``tools/base.py`` (BC-D8). This
module re-exports each of them, so each Tally import still works. It keeps:

- ``guarded``: ``base.guarded`` with the Tally map, which turns each Tally
  reader error into one plain sentence. The log keeps the detail.
- ``amount``, ``fy_start`` and ``timeout_sentence``: Tally words and values.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from datetime import date
from decimal import Decimal
from typing import Any

from mcp.types import CallToolResult

from tally_bridge.reader import (
    TallyAnswerError,
    TallyDown,
    TallyNotFound,
    TallyRefused,
    TallyTimeout,
)
from tally_bridge.reader.values import Amount
from tally_bridge.settings import Settings
from tally_bridge.tools import base
from tally_bridge.tools.base import (
    CALL_CODE,
    MAX_ANSWER_BYTES,
    NONE_ALLOWED,
    READ_ONLY,
    TEXT_LIMIT,
    TOO_LARGE,
    Refusal,
    answer,
    day,
    day_range,
    iso,
    pick_company,
    refuse,
    short,
)

__all__ = [
    "CALL_CODE",
    "MAX_ANSWER_BYTES",
    "NONE_ALLOWED",
    "READ_ONLY",
    "TALLY_DOWN",
    "TEXT_LIMIT",
    "TOO_LARGE",
    "UNREADABLE",
    "Refusal",
    "amount",
    "answer",
    "day",
    "day_range",
    "fit_rows",
    "from_signed",
    "fy_start",
    "guarded",
    "iso",
    "pick_company",
    "refuse",
    "short",
    "signed",
    "timeout_sentence",
]

log = logging.getLogger("tally_bridge.tools")

TALLY_DOWN = "TallyPrime is not running on the office machine."
UNREADABLE = "TallyPrime sent an answer that the bridge cannot read."


def amount(a: Amount) -> dict[str, Any]:
    return {"amount": a.text, "side": a.side}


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


def timeout_sentence(deadline_s: float) -> str:
    return f"TallyPrime did not answer in {deadline_s:g} seconds. Try again in a minute."


def tally_errors(settings: Settings, tool: str, company: str | None) -> base.ErrorMap:
    """The Tally map of ``base.guarded``. A subclass comes before its base class."""

    def not_found(exc: BaseException) -> tuple[str, str]:
        log.warning("tally found nothing for %s: %s", tool, getattr(exc, "detail", exc))
        return "not_found", "TallyPrime has no record that matches."

    def refused(exc: BaseException) -> tuple[str, str]:
        log.warning("tally refused %s: %s", tool, getattr(exc, "detail", exc))
        where = f" Check that the company '{company}' is open in TallyPrime." if company else ""
        return "tally_refused", "TallyPrime refused the request." + where

    def unreadable(exc: BaseException) -> tuple[str, str]:
        log.warning("unreadable answer for %s: %s", tool, exc)
        return "unreadable", UNREADABLE

    return {
        TallyDown: lambda exc: ("tally_down", TALLY_DOWN),
        (TallyTimeout, TimeoutError): lambda exc: (
            "timeout",
            timeout_sentence(settings.call_deadline_s),
        ),
        TallyNotFound: not_found,
        TallyRefused: refused,
        TallyAnswerError: unreadable,
    }


async def guarded(
    settings: Settings,
    tool: str,
    work: Callable[[], Awaitable[dict[str, Any]]],
    company: str | None = None,
) -> CallToolResult:
    """Run one call. Every failure becomes one plain sentence.

    It also sets ``CALL_CODE``, the result code of the call log (rule 6).
    The size limit is read here, at call time, so a test can change it.
    """
    return await base.guarded(
        settings, tool, work, tally_errors(settings, tool, company), max_bytes=MAX_ANSWER_BYTES
    )
