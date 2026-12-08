"""Reads that fall back to the local copy when TallyPrime is closed (TLY-4).

One rule for ``find_ledgers``, ``list_vouchers`` and ``get_voucher``:

1. TallyPrime answers: the tool reads TallyPrime, as before.
2. TallyPrime is closed (``TallyDown``), and the company has a copy younger
   than ``COPY_MAX_AGE_DAYS``: the tool reads the copy, and the answer holds a
   ``source`` that names the copy's time and age, and one plain note. The chat
   repeats the age to the member (``integrations_console.md`` §3.8.13 item 3).
3. The copy is older than the maximum age: one plain sentence that names the
   age, and no data (§3.8.13 item 4).
4. No copy: the plain "TallyPrime is not running" sentence, as before.

``find_ledgers`` and ``ledger_statement`` give a balance from the copy (TLY-4b).
The closing on the copy time is the opening plus the entries of the ledger in
the copied vouchers. A ledger with no opening is "not given". A write never
reads the copy. The other report tools need TallyPrime.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from tally_bridge.localcopy.store import CopyStore, Snapshot
from tally_bridge.localcopy.sync import copy_window
from tally_bridge.reader import TallyDown
from tally_bridge.reader.records import Ledger
from tally_bridge.reader.values import Amount
from tally_bridge.tools.common import Refusal, amount, from_signed, iso, signed


def source_of(snap: Snapshot, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    at = snap.copied_at.astimezone(UTC)
    # The copy holds two financial years only. An empty answer for an older
    # date means "not in the copy", never "none exist", so the note says so.
    holds_from = copy_window(at.date())[0]
    return {
        "from": "local_copy",
        "copied_at": at.isoformat(timespec="minutes"),
        "age_minutes": snap.age_minutes(now),
        "holds_from": holds_from.isoformat(),
        "note": (
            f"From the local copy of {at:%Y-%m-%d %H:%M} UTC. TallyPrime is closed. "
            f"The copy holds vouchers from {holds_from.isoformat()} only."
        ),
    }


def fresh_copy(copy: CopyStore | None, company: str, max_age_days: int) -> Snapshot | None:
    """The copy of *company* that a read may use, or None when there is none.
    Raises Refusal when the copy is older than the maximum age."""
    if copy is None:
        return None
    snap = copy.load(company)
    if snap is None:
        return None
    age_days = snap.age_minutes() / (60 * 24)
    if age_days > max_age_days:
        raise Refusal(
            f"TallyPrime is not running, and the local copy of '{company}' is "
            f"{age_days:.1f} days old, past the limit of {max_age_days} days."
        )
    return snap


async def tally_or_copy(
    read: Callable[[], Awaitable[ET.Element]],
    copy: CopyStore | None,
    company: str,
    max_age_days: int,
) -> tuple[ET.Element | None, Snapshot | None]:
    """Read TallyPrime, or, when it is closed, the copy. Exactly one of the two
    results is set. Raises TallyDown when Tally is closed and no copy exists."""
    try:
        return await read(), None
    except TallyDown:
        snap = fresh_copy(copy, company, max_age_days)
        if snap is None:
            raise
        return None, snap


def copy_ages(copy: CopyStore | None, companies: tuple[str, ...] | list[str]) -> dict[str, Any]:
    """For the status tool: the age in minutes of each allowed company's copy,
    or None when it has no copy. Empty when the copy is off."""
    if copy is None:
        return {}
    out: dict[str, Any] = {}
    for name in companies:
        snap = copy.load(name)
        out[name] = None if snap is None else snap.age_minutes()
    return out


# ── Balances from the copy (TLY-4b) ────────────────────────────────────────


def _movement(snap: Snapshot, name: str, before: date | None = None) -> Decimal:
    """The signed sum of the entries of ledger *name* in the copied vouchers,
    dated before *before* (all of them when None).

    One Tally company is one financial year, and its opening is the opening at
    BOOKSFROM. The snapshot does not know BOOKSFROM, so this counts every
    copied voucher of the company that has a date. The copy window of two
    years adds nothing older than the books, because Tally keeps an earlier
    year in another company.
    """
    key = name.casefold()
    total = Decimal(0)
    for v in snap.vouchers.values():
        if v.on is None or (before is not None and v.on >= before):
            continue
        for e in v.entries:
            if e.ledger.casefold() == key:
                total += signed(e.amount)
    return total


def closing_on_copy(snap: Snapshot, led: Ledger) -> Amount | None:
    """The closing of *led* at the copy time, or None when the opening is not given."""
    if not led.opening_given:
        return None
    return from_signed(signed(led.opening) + _movement(snap, led.name))


def statement_from_copy(
    snap: Snapshot, ledger: str, first: date, last: date, cap: int
) -> dict[str, Any] | None:
    """The body of ``ledger_statement`` from the copy, or None when the copy has no such ledger."""
    led = next((x for x in snap.ledgers if x.name.casefold() == ledger.casefold()), None)
    if led is None:
        return None
    key = led.name.casefold()
    vouchers = sorted(
        (v for v in snap.vouchers.values() if v.on is not None and first <= v.on <= last),
        key=lambda v: (v.on, v.number),
    )
    lines = []
    moved = Decimal(0)
    for v in vouchers:
        own = [e for e in v.entries if e.ledger.casefold() == key]
        if not own:
            continue
        net = sum((signed(e.amount) for e in own), Decimal(0))
        moved += net
        other = [e.ledger for e in v.entries if e.ledger.casefold() != key]
        lines.append(
            {
                "date": iso(v.on),
                "voucher_type": v.voucher_type,
                "number": v.number,
                "ledger": other[0] if other else "",
                "narration": v.narration,
                **amount(from_signed(net)),
            }
        )
    opening: Any = None
    closing: Any = None
    if led.opening_given:
        start = signed(led.opening) + _movement(snap, led.name, before=first)
        opening = amount(from_signed(start))
        closing = amount(from_signed(start + moved))
    rows = lines[:cap]
    return {
        "company": snap.company,
        "ledger": led.name,
        "from": first.isoformat(),
        "to": last.isoformat(),
        "opening": opening,
        "closing": closing,
        "row_count": len(rows),
        "truncated": len(lines) > cap,
        "rows": rows,
        **({"note": "No entries in this range."} if not lines else {}),
        "source": source_of(snap),
    }
