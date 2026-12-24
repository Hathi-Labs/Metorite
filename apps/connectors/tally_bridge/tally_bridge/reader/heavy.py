"""A heavy request: wait for TallyPrime first, then send it with a timeout (TLR-11).

Run 5 (2026-12-04) showed two dangers on a real TallyPrime 7.1:

- One request (R03b, every ledger with its balance on a date) ran for 300 s.
  After it, port 9000 stayed silent until a person restarted Tally.
- Every voucher above AlterID 0 came back as 65 MB in 56 s.

A heavy request is a voucher collection, the ledger list or one ledger's
vouchers. ``heavy_post`` sends one in two steps:

1. **Wait for Tally.** It sends the plain GET of R01 and goes on only when
   Tally says "Server is Running". A Tally that is busy or stuck gets more
   tries, up to *wait_s*. Then the request fails as ``TallyDown``, and no
   heavy request goes to a Tally that does not answer.
2. **A total timeout.** The HTTP timeout of the client counts each read, so a
   slow answer that sends a little at a time never ends. ``heavy_post``
   limits the whole request to *timeout_s*, and then fails as
   ``TallyTimeout``.
"""

from __future__ import annotations

import asyncio
import time
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable

from tally_bridge.reader.client import TallyDown, TallyReader, TallyTimeout

# The local copy runs in the background, so it may wait longer than a chat call.
COPY_TIMEOUT_S = 120.0
COPY_WAIT_S = 60.0
POLL_S = 5.0


async def wait_for_tally(
    reader: TallyReader,
    wait_s: float,
    *,
    poll_s: float = POLL_S,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Return when Tally answers R01. Raise TallyDown after *wait_s*.

    With *wait_s* 0 it asks once: a chat call has no time to wait."""
    end = clock() + max(0.0, wait_s)
    while True:
        if await reader.is_up():
            return
        left = end - clock()
        if left <= 0:
            raise TallyDown
        await sleep(min(poll_s, left))


async def heavy_post(
    reader: TallyReader,
    envelope: bytes,
    *,
    timeout_s: float,
    wait_s: float = 0.0,
    poll_s: float = POLL_S,
) -> ET.Element:
    """Wait for Tally, then send *envelope* with a total timeout of *timeout_s*."""
    if timeout_s <= 0:
        raise ValueError("timeout_s must be above 0.")
    await wait_for_tally(reader, wait_s, poll_s=poll_s)
    try:
        return await asyncio.wait_for(reader.post(envelope), timeout_s)
    except TimeoutError as exc:
        raise TallyTimeout from exc
