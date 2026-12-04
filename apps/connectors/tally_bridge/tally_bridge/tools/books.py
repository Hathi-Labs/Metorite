"""One Tally company holds one financial year (TLR-7).

Recorded on 2026-12-02: the open company had BOOKSFROM 20260401, and its
name carried the year. A range before BOOKSFROM reads nothing from that
company, and Tally says no word about it. So each dated tool asks this
module first:

1. A range that ends before the books start is refused in one plain
   sentence. It names the date and the open companies that the bridge may
   read. The earlier year is in another company.
2. A range that starts before the books start is clamped to BOOKSFROM, and
   the answer carries a note that says so.
3. When Tally answers the company list with an error, the range stays as it
   is. When Tally is down or slow, ``TallyDown`` or ``TallyTimeout`` goes up
   at once: the tool must not wait twice. On Windows a closed port waits for
   the whole timeout, and a second wait would pass the call deadline before
   the local copy can answer.

The company list (``BridgeCompanies``, about 2 KB) is kept for ``TTL_S``.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date

from tally_bridge.reader import TallyAnswerError, TallyReader, envelope, records
from tally_bridge.settings import Settings
from tally_bridge.tools.common import Refusal

TTL_S = 300


@dataclass(frozen=True)
class Window:
    first: date
    last: date
    note: str | None = None


class Books:
    def __init__(self, reader: TallyReader, settings: Settings) -> None:
        self._reader = reader
        self._settings = settings
        self._held: tuple[float, dict[str, date | None]] | None = None

    async def _starts(self) -> dict[str, date | None] | None:
        if self._held is not None and time.monotonic() - self._held[0] < TTL_S:
            return self._held[1]
        try:
            root = await self._reader.post(envelope.collection("BridgeCompanies", company=None))
        except TallyAnswerError:
            return None
        starts = {c.name: c.books_from for c in records.companies(root)}
        self._held = (time.monotonic(), starts)
        return starts

    def _open_allowed(self, starts: dict[str, date | None]) -> list[str]:
        allowed = {c.casefold() for c in self._settings.allowed_companies}
        return sorted(n for n in starts if n.casefold() in allowed)

    async def window(self, company: str, first: date, last: date) -> Window:
        """[first, last] inside the books of *company*, or a Refusal."""
        starts = await self._starts()
        if starts is None:
            return Window(first, last)
        start = next((d for n, d in starts.items() if n.casefold() == company.casefold()), None)
        if start is None or first >= start:
            return Window(first, last)
        if last < start:
            names = ", ".join(f"'{n}'" for n in self._open_allowed(starts))
            raise Refusal(
                f"The books of '{company}' start on {start.isoformat()}. TallyPrime keeps "
                f"each financial year in its own company, so an earlier date is in "
                f"another company. Open companies: {names or 'none that the bridge may read'}."
            )
        return Window(
            start,
            last,
            f"The range starts on {start.isoformat()}, the first day of the books of "
            f"'{company}'. Earlier dates are in another company.",
        )
