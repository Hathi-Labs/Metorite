"""Transport · newest-first windows for a full-text mail read (FS-2, task 5829).

A full-text read (``@@``) under FORCE RLS gets no index, so one read tests every
row of the mailbox (about 19 s cold on 56k mails). The index
``idx_email_messages_received_nl (account_id, received_at DESC NULLS LAST, id
DESC)`` serves a ``received_at`` range, and a timestamptz comparison is
leakproof, so it can be an index condition. So the read goes in windows of
``received_at``, newest first: one month, three months, one year, then the rest (older
mail, and mail with no date). Each window is one query. The windows do not
overlap, so their rows join in order with no sort.

The loop stops when the page is full, or when the time budget is spent. It
never starts a window after the budget. A partial read says how far back it
went (``searched_back_to``) and its total is "at least N", never a false exact
count.

**Paging.** The loop collects ``offset + page_size`` rows (and one more, to
know whether more mail matches) and the caller slices the page, so a later
page works. Each later page reads more windows, within the same budget. A page
that starts past the rows that the budget let it collect says so
(``page_unreached``). It never reads as "no match".

**Documented limits** (not fixed on purpose): page N holds ``offset +
page_size`` rows in memory. On ``/email/search`` the rank order inside a
window, and the clock of ``now``, can shift a row across a window edge between
two page calls.

Behind ``MAIL_SEARCH_WINDOWS_ORGS`` (default OFF) and the explicit parameter
``newest_first_budget_ms`` of ``GET /email/messages``, which only the chat's
``query_inbox`` sends. The Mail UI list never takes this path.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_common import get_settings
from sqlalchemy import text

#: The windows, in days back from now. The last window is everything older,
#: with the mail that has no date.
WINDOW_DAYS: tuple[int, ...] = (30, 90, 365)

#: The least and the most that a caller may ask for. The route clamps to it.
BUDGET_MIN_MS = 1000
BUDGET_MAX_MS = 20000


def windows_allowed(organization_id: str | None) -> bool:
    """True when ``MAIL_SEARCH_WINDOWS_ORGS`` holds the org, or holds ``*``.

    Default OFF. The ONE reader of the flag. The org comes from the session,
    never from request input (R5). A SIGHUP reload applies a change
    (``docs/flag_reload.md``).
    """
    if not organization_id:
        return False
    raw = str(getattr(get_settings(), "mail_search_windows_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or str(organization_id).strip().lower() in listed


def clamp_budget_ms(value: int) -> int:
    """The budget in ms, held between :data:`BUDGET_MIN_MS` and :data:`BUDGET_MAX_MS`."""
    return max(BUDGET_MIN_MS, min(int(value), BUDGET_MAX_MS))


@dataclass(frozen=True)
class Window:
    """One range of ``received_at``: ``lower <= received_at < upper``.

    ``lower`` None means no lower bound, and the window then also holds the
    mail with no date (``final``). ``upper`` None means no upper bound.
    """

    lower: datetime | None
    upper: datetime | None
    final: bool = False


def make_windows(now: datetime) -> list[Window]:
    """The windows of a read that starts at *now*, newest first."""
    out: list[Window] = []
    upper: datetime | None = None
    for days in WINDOW_DAYS:
        lower = now - timedelta(days=days)
        out.append(Window(lower=lower, upper=upper))
        upper = lower
    out.append(Window(lower=None, upper=upper, final=True))
    return out


def _now_s() -> float:
    """The clock of the budget. A test swaps it, so no test patches ``time``."""
    return time.monotonic()


class WindowCancelled(Exception):
    """A window ran out of time inside the database. The loop treats it as the
    end of the budget, so the read is partial."""


#: ``run(window, n)`` reads at most *n* rows of one window, newest first.
RunWindow = Callable[[Window, int], Awaitable[list[Any]]]


@dataclass
class WindowRead:
    """What the loop read."""

    rows: list[Any] = field(default_factory=list)
    #: The date of the oldest window that was read in full. None when the
    #: read covers the whole mailbox, or when it stopped on a full page.
    searched_back_to: datetime | None = None
    #: True when the rows are every match (the last window ran dry).
    exhausted: bool = False
    #: The windows that ran.
    windows_run: int = 0
    #: True when the loop saw a row past *target*, so more mail matches than
    #: the rows that it keeps. False with ``exhausted`` False means unknown.
    more: bool = False
    #: The window in which the rows passed the target, else None.
    filled_in: Window | None = None


async def read_windows(
    run: RunWindow, *, target: int, budget_s: float, now: datetime | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> WindowRead:
    """Collect up to *target* rows, newest first, window by window.

    It asks for one row more than *target*, so a full page says whether more
    mail matches (``more``), and a page that holds exactly the matches is
    exact. Stops when the rows pass *target*, when the last window has run dry,
    or when the budget is spent. A window never starts after the budget. A
    window that the database cancels ends the read as partial. It keeps only
    *target* rows.
    """
    now = now or datetime.now(UTC)
    started = clock()
    result = WindowRead()
    for window in make_windows(now):
        if clock() - started >= budget_s:
            return result
        want = target + 1 - len(result.rows)
        try:
            chunk = await run(window, want)
        except WindowCancelled:
            return result
        result.windows_run += 1
        result.rows.extend(chunk)
        if len(chunk) >= want:
            # One row past the page: older mail matches.
            result.searched_back_to = None
            result.more = True
            result.filled_in = window
            del result.rows[target:]
            return result
        if window.final:
            result.exhausted = True
            result.searched_back_to = None
            return result
        result.searched_back_to = window.lower
    return result


#: ``SET LOCAL`` of the time limit of one window. ``set_config`` takes a bind.
_WINDOW_LIMIT_SQL = "SELECT set_config('statement_timeout', :ms, true)"
#: What a window may run past the budget, in ms, before the database cancels it.
_WINDOW_GRACE_MS = 2000


async def read_windowed(
    db: Any, *, sql_for: Callable[[str], str], params: dict[str, Any],
    offset: int, page_size: int, budget_ms: int,
    clock: Callable[[], float] | None = None, ranked: bool = False,
) -> tuple[list[Any], int, dict[str, Any]]:
    """The page of a full-text read, read in windows of ``received_at``.

    *sql_for* takes the window clause (on ``em.received_at``, with the binds
    ``:w_lo`` and ``:w_hi``) and returns the SQL of one window, which ends in
    ``LIMIT :limit OFFSET :offset``. Returns ``(rows, total, meta)``. *rows* is
    the page. *meta* is ``total_exact`` (False when the read stopped before the
    end of the mailbox, so *total* means "at least"), ``searched_back_to`` (the
    date of the oldest window that was read in full when the read stopped
    short, else None; on a full page of a date-ordered read, the date of its
    oldest row; on a full page of a *ranked* read, the lower bound of the
    window that filled it, because the last row of a ranked page is the lowest
    rank and not the oldest; ``searched_up_to`` is that window's upper bound,
    None for the first window), ``more_exists`` (True when a row past the page
    was seen), ``ranked``, ``page_unreached`` (True when the page starts past
    the rows that were collected and the read did not reach the end: the page
    was never read, and the total is the rows that were read), and ``windows_run``
    (for the log line only). The loop
    collects ``offset + page_size`` rows, so a later page works too. Each window
    runs in a savepoint with a time limit of the time left plus a grace. A
    cancelled window ends the read as partial.
    """
    from gateway.retrieval.names import _cancelled

    clock = clock or _now_s
    budget_s = clamp_budget_ms(budget_ms) / 1000
    began = clock()
    saved = str((await db.execute(text("SELECT current_setting('statement_timeout')"))).scalar())

    async def run(window: Window, n: int) -> list[Any]:
        if window.final:
            # The rest: older mail, then mail with no date (NULLS LAST).
            extra = "(em.received_at < :w_hi OR em.received_at IS NULL)"
        else:
            extra = "em.received_at >= :w_lo"
            if window.upper is not None:
                extra += " AND em.received_at < :w_hi"
        p = dict(params)
        if window.lower is not None:
            p["w_lo"] = window.lower
        if window.upper is not None:
            p["w_hi"] = window.upper
        p["limit"], p["offset"] = n, 0
        left = max(0.0, budget_s - (clock() - began))
        ms = int(left * 1000) + _WINDOW_GRACE_MS
        try:
            async with db.begin_nested():
                await db.execute(text(_WINDOW_LIMIT_SQL), {"ms": str(ms)})
                return list((await db.execute(text(sql_for(extra)), p)).fetchall())
        except Exception as exc:
            if _cancelled(exc):
                raise WindowCancelled from exc
            raise

    read = await read_windows(
        run, target=offset + page_size, budget_s=budget_s, clock=clock)
    await db.execute(text(_WINDOW_LIMIT_SQL), {"ms": saved})
    back = read.searched_back_to
    up_to: datetime | None = None
    if read.more and read.filled_in is not None:
        if ranked:
            # Ranked order: the last row is the lowest rank, not the oldest.
            # The page holds EVERY match of the newer windows, then only the
            # best rows of this one, so a window after the first needs its
            # upper bound too (``searched_up_to``).
            back = read.filled_in.lower
            up_to = read.filled_in.upper
        else:
            # Date order: the last row is the oldest of the page.
            back = getattr(read.rows[-1], "received_at", None) if read.rows else None
    unreached = (not read.exhausted and not read.more and offset > 0
                 and len(read.rows) <= offset)
    meta: dict[str, Any] = {
        "total_exact": read.exhausted,
        "searched_back_to": back.date().isoformat() if back else None,
        "more_exists": read.more,
        "ranked": ranked,
        "searched_up_to": up_to.date().isoformat() if up_to else None,
        "page_unreached": unreached,
        "windows_run": read.windows_run,
    }
    # The total is the rows that were read. For an unread page it says where
    # the time limit ended, and "at least" stays true.
    return read.rows[offset:offset + page_size], len(read.rows), meta
