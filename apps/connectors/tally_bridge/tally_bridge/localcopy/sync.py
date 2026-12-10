"""Copy one company from TallyPrime into the local copy (TLY-4).

**The first copy** reads the ledgers, then the vouchers of this financial year
and the last one, one month at a time. A long export freezes the Tally screen
of the person at the desk (brief section 5.5), so no request covers more than
one month. The reader's queue of one keeps the requests in line.

**Each later copy** reads the ledgers again, and only the vouchers whose
``AlterID`` is above the highest one the copy has read, over the same two
years. It asks one page of ``ALTER_PAGE`` AlterIDs at a time, never "every
voucher above N": run 5 got 65 MB in 56 s that way (TLR-11). It stops after
``EMPTY_PAGES`` empty pages in a row, or after ``MAX_PAGES`` pages. The next
copy goes on from there.

**The ledgers carry the opening balance, never the closing.** The ledger list
with balances (R03b) hung a real TallyPrime (run 5). The copy asks the names,
the groups and ``OpeningBalance``, a stored field, and no period. A read
works the closing out as the opening plus the copied entries of the ledger
(``tools/fromcopy.py``, TLY-4b). A ledger with no opening answers "not given".
Two guards keep a balance right (``fromcopy.balance_gap``). The opening is the
opening at BOOKSFROM, so the copy gives a balance only when the books start
inside the copy window. Every voucher must also sum to zero.

Every request here is heavy, so it waits for Tally first and has a timeout
(``reader/heavy.py``).

**A known gap.** A voucher that someone deletes in TallyPrime raises no
``AlterID``, so the copy keeps it until the next first copy. ``sync_company``
takes ``full=True`` to make a first copy again. The schedule runs one each day.

Writes never use the copy (writes are rung 3).
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

from tally_bridge.localcopy.store import CopyStore, Snapshot
from tally_bridge.reader import (
    TallyAnswerError,
    TallyReader,
    TallyRefused,
    envelope,
    heavy,
    records,
)

log = logging.getLogger(__name__)

# The copy of changes asks the AlterIDs in pages of this many. AlterIDs count
# the changes of masters and vouchers together, so a page can be empty.
ALTER_PAGE = 2000
EMPTY_PAGES = 3
MAX_PAGES = 25


async def _heavy(reader: TallyReader, request: bytes):
    return await heavy.heavy_post(
        reader, request, timeout_s=heavy.COPY_TIMEOUT_S, wait_s=heavy.COPY_WAIT_S
    )


async def _books_from(reader: TallyReader, company: str, old: date | None) -> date | None:
    """BOOKSFROM of *company* (R02, about 2 KB), for the balance guard (TLY-4b).
    A failed read keeps the old value, and None when there is none: the copy
    then gives no balance."""
    try:
        root = await reader.post(envelope.collection("BridgeCompanies", company=None))
    except (TallyAnswerError, TallyRefused):
        return old
    for c in records.companies(root):
        if c.name.casefold() == company.casefold():
            return c.books_from or old
    return old


def fy_start(d: date) -> date:
    """The first day of the Indian financial year (1 April) that holds d."""
    return date(d.year if d.month >= 4 else d.year - 1, 4, 1)


def copy_window(today: date) -> tuple[date, date]:
    """This financial year and the last one: from 1 April a year before the
    start of this one, to today."""
    start = fy_start(today)
    return date(start.year - 1, 4, 1), today


def months(first: date, last: date) -> list[tuple[date, date]]:
    """[first, last] cut into calendar months."""
    out = []
    cur = first
    while cur <= last:
        nxt = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
        out.append((cur, min(last, nxt - timedelta(days=1))))
        cur = nxt
    return out


async def sync_company(
    reader: TallyReader,
    store: CopyStore,
    company: str,
    *,
    today: date | None = None,
    now: datetime | None = None,
    full: bool = False,
) -> Snapshot:
    """Bring the copy of *company* up to date, save it and return it.

    A reader error (Tally down, a refusal, an unreadable answer) propagates,
    and the old copy stays as it was: a copy is saved only when every request
    of the run succeeded.
    """
    today = today or date.today()
    now = now or datetime.now(UTC)
    first, last = copy_window(today)
    old = None if full else store.load(company)
    if old is not None and old.window_start is None:
        # A copy from before TLY-4b. Its vouchers carry no cancelled or optional
        # flag, and a copy of changes never reads them again, because their
        # AlterID did not change. So a cancelled voucher would move a balance.
        # Every copy since TLY-4b writes window_start, so make a first copy now.
        old = None

    ledgers = records.ledgers(await _heavy(reader, envelope.ledger_names(company=company)))
    books_from = await _books_from(reader, company, old.books_from if old else None)

    vouchers = dict(old.vouchers) if old else {}
    after = old.max_alter_id if old else 0
    held = 0

    def keep(root) -> int:
        nonlocal held
        held = max(held, records.object_count(root, "VOUCHER") or 0)
        got = 0
        for v in records.vouchers(root):
            if v.guid:
                vouchers[v.guid] = v
                got += 1
        return got

    if old is None:
        # The first copy: one month at a time, each month bounded by its dates.
        for start, end in months(first, last):
            keep(await _heavy(reader, envelope.vouchers_since(0, start, end, company=company)))
    else:
        # The copy of changes: one page of AlterIDs at a time. The next copy
        # starts after the highest AlterID that the copy holds. A voucher past
        # a gap of more than EMPTY_PAGES empty pages waits for the daily first
        # copy (schedule.one_tick), which reads by month, not by AlterID.
        page_from, empty = after, 0
        for _ in range(MAX_PAGES):
            upto = page_from + ALTER_PAGE
            request = envelope.vouchers_since(
                page_from, first, last, company=company, upto_alter_id=upto
            )
            got = keep(await _heavy(reader, request))
            page_from = upto
            empty = 0 if got else empty + 1
            if empty >= EMPTY_PAGES:
                break
    if old is None and not vouchers and held > 0:
        # A first copy read no voucher, while CMPINFO counts some. R13 did
        # this on a real Tally (TLR-4). The count is for the whole company,
        # not the window: a company of an old financial year has vouchers,
        # all before the window. So this is a warning, not a failure. The
        # next run asks again from AlterID 0, so a repaired request heals it.
        log.warning(
            "The first copy read no vouchers, and Tally counts %d in the company. "
            "If the company has vouchers in the copy window, the request is wrong.",
            held,
        )
    # A new financial year moves the window: drop what fell out of it.
    vouchers = {g: v for g, v in vouchers.items() if v.on is None or v.on >= first}
    top = max((v.alter_id for v in vouchers.values()), default=0)

    snapshot = Snapshot(
        company=company,
        copied_at=now,
        max_alter_id=max(top, after),
        ledgers=ledgers,
        vouchers=vouchers,
        books_from=books_from,
        window_start=first,
    )
    store.save(snapshot)
    return snapshot
