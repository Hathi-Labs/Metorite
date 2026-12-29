"""The estimate of an answer that the caller stopped (tasks 7069 and 7139).

A provider sends its token counts in the LAST part of a stream. A caller who
stops an answer ends the stream before that part, so no count exists. The call
billed zero, and we paid the vendor for it.

With ``CUSTOMER_CONSOLE_BILL_CUT_ANSWERS`` on, the row takes an estimate:

* **Prompt:** the request that we sent, by :mod:`customer_console.prompt_size`.
* **Cached part of the prompt:** the share that this organization had on this
  tier in its last 200 counted calls, 7 days at most. Without it, a long chat would
  pay the full price for text that costs a tenth from the cache.
* **Answer:** the text, the reasoning and the tool calls that we already
  relayed, at 4 bytes for one token, as the prompt. Nothing for text that never came.

⚠️ An answer with no text at all stays free. A provider that hangs also ends as
"the caller left", and nobody should pay for silence. An answer that stood still
for :data:`STALL_SECONDS` before the end is free too.

⚠️ A release of the app also cuts an open answer, and it looks the same from
here. The customer then pays for the text that arrived.

⚠️ The row keeps ``metering_fault = 'client_left'``. With a charge above zero,
that word says "this number is an estimate". No other row has the two together.

⚠️ Off by default. `credit_pricing.md` §3.2a says zero, and that stays the rule
of a deployment that does not name the setting.
"""
from __future__ import annotations

import json
import os
import time
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from customer_console.prompt_size import CHARS_PER_TOKEN, _bytes

BILL_CUT_ANSWERS_ENV = "CUSTOMER_CONSOLE_BILL_CUT_ANSWERS"

#: A provider that sends nothing for this long hangs. A normal gap is under 10 s.
STALL_SECONDS = 30.0

#: The parts of a delta that the vendor bills as output.
_TEXT_FIELDS = ("content", "reasoning_content", "refusal")


def bill_cut_answers() -> bool:
    """Read for each call, as the spend gate is."""
    return os.environ.get(BILL_CUT_ANSWERS_ENV, "").strip().lower() in (
        "1", "true", "yes", "on")


def _get(obj: Any, key: str) -> Any:
    return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)


def _frames(chunk: Any) -> list[Any]:
    """The chunk as objects. A raw SSE frame is read from its ``data:`` lines."""
    if not isinstance(chunk, (bytes, bytearray)):
        return [chunk]
    found = []
    for line in bytes(chunk).split(b"\n"):
        if line.startswith(b"data:") and b"[DONE]" not in line:
            found.append(json.loads(line[5:]))
    return found


class AnswerTally:
    """Counts the bytes of an answer while it is relayed."""

    def __init__(self) -> None:
        self.chars = 0
        self._last = time.monotonic()

    def add(self, chunk: Any) -> None:
        """Never raises: a count must not break an answer."""
        self._last = time.monotonic()
        try:
            for frame in _frames(chunk):
                for choice in _get(frame, "choices") or []:
                    self._delta(_get(choice, "delta"))
        except Exception:
            return

    def _delta(self, delta: Any) -> None:
        for name in _TEXT_FIELDS:
            value = _get(delta, name)
            if isinstance(value, str):
                self.chars += _bytes(value)
        for call in _get(delta, "tool_calls") or []:
            function = _get(call, "function")
            for name in ("name", "arguments"):
                value = _get(function, name)
                if isinstance(value, str):
                    self.chars += _bytes(value)

    @property
    def stalled(self) -> bool:
        return time.monotonic() - self._last > STALL_SECONDS

    @property
    def tokens(self) -> int:
        return -(-self.chars // CHARS_PER_TOKEN)


def cached_share(conn: Connection, *, org_id: str, tier: str) -> Decimal:
    """How much of the prompt came from the cache lately, from 0 to 1."""
    row = conn.execute(
        text(
            "SELECT COALESCE(SUM(cached_tokens), 0) AS cached, "
            "       COALESCE(SUM(prompt_tokens), 0) AS prompt "
            "FROM (SELECT cached_tokens, prompt_tokens FROM usage_event "
            "WHERE organization_id = CAST(:org AS uuid) AND tier = :tier "
            "  AND created_at > now() - interval '7 days' "
            "  AND refusal_reason IS NULL AND metering_fault IS NULL "
            # The last calls are enough, and this read runs on the serving loop.
            "ORDER BY created_at DESC LIMIT 200) recent"
        ),
        {"org": org_id, "tier": tier},
    ).one()
    if not row.prompt:
        return Decimal(0)
    return min(Decimal(1), Decimal(row.cached) / Decimal(row.prompt))
