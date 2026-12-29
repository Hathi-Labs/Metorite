"""Automation · Insights — the read route of the fact table.

WS-17 EM-T14c. Spec: ``project-docs/specs/email_app_master_plan.md`` §13.8 and
§13.9.3. Decisions D-EM-4, D-EM-23, D-EM-28 and D-EM-46.

``GET /email/insights`` lists the facts of ``email_insights`` for the mailboxes
of the caller, with one total for each currency and direction. The assistant
tool ``query_insights`` reads it, so a question about invoices reads the facts
and not the inbox. ``insights_store.write_facts`` is the one writer of the
table. This module only reads it.

**The owner scope (D-EM-4, D-EM-46).** Each read goes through
``_account_scope(account_id, params, pooled_only=True)``, with the table
aliased as ``em``. So a fact of another member of the same organization never
reads, and a mailbox that the member keeps separate stays out of All inboxes
(D-EM-28). The member comes from ``get_current_user`` and the organization
from the bound tenant, never from the request (R5, R11).

**The rules of the answer.**

* ``available`` is the flag (``insights_enabled()``). While it is false the
  route opens no session and answers no rows. It ships dark.
* ``enabled`` is the opt-in of the mailbox (D-EM-76, which amends D-EM-39).
  In All inboxes it is true when one mailbox in the scope is ON. A missing
  settings row reads ON. Only a member who chose OFF reads false
  (``insights_store.opt_in_sql``).
* In All inboxes, two rows with one ``dedupe_key`` in two mailboxes of the
  member fold into one row, and each total counts it once.
* The totals come from ONE SQL query, grouped by currency and direction. A
  row with a NULL currency or a NULL amount adds to no total, and nothing adds
  two currencies (§13.0 rule 3). A dismissed fact adds to no total, also when
  ``state=all`` lists it (review round 1).
* Each amount is a decimal string, so no float rounds it on the way out.
* A scan in doubt (WS-MIQ MIQ-9k, ``mail_intelligence.md`` §5.1) adds to no
  total. ``doubtful`` then holds the count of them and at most
  :data:`MAX_DOUBTFUL` of them, the newest first, for the filters of the request.
  So a scan outside the page is still named. A total with a fact that needs a
  check gets the count of them as ``check``. With none, the answer has neither key.
* A mail with more files than the job reads at one time (WS-MIQ MIQ-9q,
  ``mail_intelligence.md`` §6.2) is named in ``more_files``: the count of such mails
  and at most five of them, the newest first, each with its id and the number of its
  files. An order in another file can be missing, so a total can be too low. It reads
  the fold of the facts, so it holds the owner scope and each filter. It changes no
  row and no sum. With no such mail the key is absent. The read gets
  :data:`UNREAD_BUDGET_MS` too. Past it, ``count`` is None and the totals still come.
  Each other fault raises.
* The window uses UTC dates. The period uses the days of the member.

**The period (WS-MIQ MIQ-9c, ``mail_intelligence.md`` §6.2).** ``since`` and
``until`` filter by the date of the mail that holds the fact, and never by the
due date or the time of the import. Both days count.

* The zone is the one of the "Now" line of the chat
  (``acb_common.today.resolve_zone``). A failed read of it raises, because a
  default zone moves the end of the year with no word.
* ⚠️ Fold first, then filter. The dates never go into the WHERE of the fold,
  and :func:`_customers_named` never gets them. Else the twin of a fact in
  another mailbox can come up, and the fact counts in two periods.
* ``undated`` counts the facts whose mail has no date. No period holds them.
  It follows the rule of the ROWS and of ``total_count``, not the one of the
  totals. So a dismissed fact, or one with no amount, counts in it.
  ``total_count`` of each period plus ``undated`` is the ``total_count`` with
  no dates.
* The keys ``period``, ``undated``, ``unread`` and ``import_start`` come only
  with a date. With no date the route runs none of their statements.

**The start of the imported mail (WS-MIQ MIQ-9s, D-EM-82,
``mail_intelligence.md`` §6.2).** ``import_start`` lists each mailbox whose
import starts later than the period: ``{account_id, address, complete_from,
state}``. ``unread`` cannot show that mail, because nobody imported it.

* The rule of the start is ``import_window.held_from``. ⚠️ ``import_since`` alone
  hides the missing months while an import runs.
* ``complete_from`` is the first day of the member that the import holds from its
  first minute, or None when no start is known.
* ⚠️ It reads the mailboxes through the same fragment as the facts. Any other
  mailbox in the list is a leak. A mailbox with Insights off is not in it.
* It holds the address and never the label, which another member can choose.
* With no such mailbox the key is absent. After :data:`UNREAD_BUDGET_MS` it is
  None. Each other fault raises.
* It runs BEFORE ``unread`` and the totals. So an import that ends between the
  reads gives a warning too much, and never one too few.

**The mail that waits (WS-MIQ MIQ-9d, ``mail_intelligence.md`` §6.2).**
``unread`` is ``{waiting, more, gave_up, off}``, for the days of the period.

* ⚠️ It covers the mailboxes of the owner scope only, and it reads them through
  the same fragment as the facts. A count of any other mailbox is a leak.
* ``waiting`` is the mail that the job has not finished and that can hold a
  fact (``insights_job.count_unread``). ``more`` is true above 1,000.
  It holds the mail that waits for its text (MIQ-9h) and the mail with a late
  file (MIQ-9i). ``gave_up`` is the mail that failed for good, also when it is
  in the trash or from a newsletter now, and the mail with nothing to read after
  14 days. A file above the third one of a mail is in no number of ``unread``
  (``more_files`` names the mail when it gave a fact).
  ``off`` is the number of the mailboxes with Insights off, and their mail is
  in no other number.
* No filter of the request changes the numbers. A mail that nobody read has no
  type, no amount and no customer yet.
* ⚠️ The count runs BEFORE the totals, so a mail that the job finishes between
  the two still counts. All the facts of a mail and its mark come in one
  commit (MIQ-9l), so a mail that lost a part to a failed write is in
  ``gave_up``.
* ⚠️ ``waiting: 0`` does not say that each mail was read in full. §6.2 lists
  the mail that no number holds.
* The count of all the mailboxes together gets :data:`UNREAD_BUDGET_MS`. Past
  it, ``unread`` is None, and the facts still come. Each other fault raises. A
  count that is not known never reads as 0.

**The customer of a fact (WS-MIQ MIQ-9b, ``mail_intelligence.md`` §6.2).** With
``EMAIL_THREAD_COUNTERPARTS_ORGS`` on for the org, each row gains ``customer``:
the CRM company of its mail thread as ``{id, name}``, or None. The filter
``counterpart`` then also matches the name of that company.

* ⚠️ Row level security on ``email_thread_counterparts`` binds the org only.
  So each read here binds the mailbox too: ``_account_scope``, or the
  ``account_id`` of a fact that the scope already let in.
* ⚠️ A company counts only when ``visibility.open_refs`` opens it for the
  member. Without that, a member gets no name AND no match by the name,
  because a match alone shows that the link exists.
* A check that failed is not a refusal. The filter then raises, and the
  gateway answers 503 for a busy database, never a total that is too low.
  Only the ``customer`` of a row reads None after a fault.
* A name that matches more than ``_MAX_CUSTOMERS`` companies is a 422.
* None covers each case with no name to show, so it does not say which one.
* With the org off, the route runs the statements of before and no other one,
  and no row holds the key ``customer``.

Fence: ``tests/unit/test_email_insights_route.py`` (R8, as the role
``acb_app_h3rls``), ``tests/unit/test_mail_counterpart_link_r8.py`` (R8) and
``tests/unit/test_email_owner_scope_fence.py``.
"""
from __future__ import annotations

import re
import time
from collections.abc import Awaitable, Callable, Iterable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from acb_auth import UserContext, get_current_user
from acb_common.db import statement_ms
from acb_common.email_thread_counterparts_flag import email_thread_counterparts_on
from acb_common.today import resolve_zone
from email_ingestion.import_window import HeldFrom, held_from
from fastapi import Depends, HTTPException, Query
from gateway.db import current_tenant
from gateway.kb_entities import visibility
from gateway.routes.email.account_ref import resolve_account_filter
from gateway.routes.email.automation.insights_job import UNREAD_CAP, count_unread, more_files
from gateway.routes.email.automation.insights_store import (
    CHECK_BELOW,
    DOMAINS,
    DOUBT_BELOW,
    FACT_FIELDS,
    insights_enabled,
    opt_in_sql,
)
from gateway.routes.email.core import _account_scope, _log, _tenant_session, router
from sqlalchemy import text

__all__ = ["MAX_LIMIT", "STATES", "WINDOWS", "list_insights"]

#: The values of ``window`` (§13.8). ``open`` and ``all`` put no bound on the
#: due date. The tool sends ``state=all`` with ``window=all``.
WINDOWS: tuple[str, ...] = ("overdue", "next_7_days", "next_30_days", "open", "all")
#: The values of ``state``. ``all`` lists each mark of the member.
STATES: tuple[str, ...] = ("open", "done", "dismissed", "all")
#: The most rows of one page (§13.8). CAPS-3 (task 5430) raised it from 50.
MAX_LIMIT = 500
#: The most scans in doubt that one answer names (MIQ-9k).
MAX_DOUBTFUL = 5
#: The cap of the ``counterpart`` filter, the cap of the column.
_COUNTERPART_CAP = 120

_COLUMNS = (
    "em.id, em.account_id, em.message_id, em.attachment_id, em.domain, "
    "em.fact_type, em.direction, em.title, em.counterpart, "
    "em.counterpart_email, em.ref, em.amount, em.currency, em.due_on, "
    "em.quote, em.confidence, em.state, em.created_at")

# ── The customer of a fact (MIQ-9b) ─────────────────────────────────────────

#: The most companies of one ``open_refs`` call. The CRM opens one page of 100
#: records for each call, and it drops the rest with no word.
_OPEN_STEP = 100

#: The mail of a fact ``em`` and the thread row of that mail, in the mailbox
#: of the fact. ⚠️ Two mailboxes can hold one thread key, so keep the
#: ``account_id``. The key is the one of ``THREAD_COUNTERPARTS_SQL``.
_THREAD_ROW_SQL = (
    "email_messages cm JOIN email_thread_counterparts tc "
    "ON tc.thread_key = COALESCE(cm.thread_id, cm.id::text) "
    "WHERE cm.id = em.message_id AND tc.account_id = em.account_id")

#: The fact is of one of the companies ``:customers``.
_OF_CUSTOMERS_SQL = (
    f"EXISTS (SELECT 1 FROM {_THREAD_ROW_SQL} "
    "AND tc.counterpart_company_id = ANY(CAST(:customers AS uuid[])))")

#: Each fact with the CRM company of its mail thread, as ``c``. Each reader
#: adds a WHERE that holds the owner scope, or ids that passed it.
_FACT_CUSTOMER_SQL = (
    "FROM email_insights em "
    "JOIN LATERAL (SELECT tc.counterpart_company_id AS cid "
    f"FROM {_THREAD_ROW_SQL}) link ON true "
    "JOIN crm_companies c ON c.id = link.cid WHERE ")

#: The most companies that one ``counterpart`` can match: five calls of
#: ``open_refs``. ⚠️ Never cut the list at it. A cut gives a total that is too
#: low, so a wider name is refused.
_MAX_CUSTOMERS = 5 * _OPEN_STEP

_TOO_WIDE = ("The counterpart matches too many names, so no total is given. "
             "Give a longer part of the name.")


async def _opened(user: UserContext, companies: Iterable[Any]) -> set[str]:
    """The ids of *companies* that *user* can open in the CRM. It is the one
    check of a customer here. Call it with no session open, because the CRM
    opens its own.

    ⚠️ Strict: a check that failed raises. Read as "may not open", it would
    drop companies from a total of money with no word."""
    ids = sorted({str(c) for c in companies})
    out: set[str] = set()
    for i in range(0, len(ids), _OPEN_STEP):
        out |= await visibility.open_refs(
            user, [f"company:{c}" for c in ids[i:i + _OPEN_STEP]], strict=True)
    return {ref.partition(":")[2] for ref in out}


async def _customers_named(
    user: UserContext, where: list[str], params: dict[str, Any],
) -> set[str]:
    """The companies with a name like ``:who`` that a fact in *where* names and
    that *user* can open. *where* holds the owner scope and each other filter
    of the request, so a company with no such fact costs no check."""
    async with _tenant_session() as db:
        found = (await db.execute(text(
            f"SELECT DISTINCT c.id {_FACT_CUSTOMER_SQL}{' AND '.join(where)} "
            f"AND c.name ILIKE :who ESCAPE '\\' LIMIT {_MAX_CUSTOMERS + 1}"),
            params)).scalars().all()
    if len(found) <= _MAX_CUSTOMERS:
        return await _opened(user, found)
    # Too wide. Say so only to a member who can open one of them: the refusal
    # shows that companies exist. For any other member no company counts.
    for i in range(0, len(found), _OPEN_STEP):
        if await _opened(user, found[i:i + _OPEN_STEP]):
            raise _bad(_TOO_WIDE)
    return set()


async def _customers_of(
    user: UserContext, facts: Iterable[Any], known: set[str],
) -> dict[Any, dict[str, str]]:
    """``fact id -> {id, name}`` for the page. *facts* are rows of
    :data:`_FACT_CUSTOMER_SQL`, and *known* the companies that *user* opened
    already. A check that failed names only those: the totals do not read it."""
    linked, opened = list(facts), set(known)
    try:
        opened |= await _opened(user, {str(f.company) for f in linked} - known)
    except Exception as exc:  # a label only. The error can hold an id.
        _log.warning("email.insights.customer_check_failed", error=type(exc).__name__)
    return {f.id: {"id": str(f.company), "name": f.name}
            for f in linked if str(f.company) in opened}


def _today() -> date:
    """Today as a UTC date (§13.8)."""
    return datetime.now(UTC).date()


def _bad(detail: str) -> HTTPException:
    return HTTPException(status_code=422, detail=detail)


def _window_sql(window: str, params: dict[str, Any]) -> str | None:
    """The predicate of ``window`` on ``em.due_on``, or None for no bound."""
    if window in ("open", "all"):
        return None
    today = _today()
    params["today"] = today
    if window == "overdue":
        return "em.due_on < :today"
    params["until"] = today + timedelta(days=7 if window == "next_7_days" else 30)
    return "em.due_on BETWEEN :today AND :until"


# ── The period (MIQ-9c) ─────────────────────────────────────────────────────

#: ``date.fromisoformat`` also takes ``20260101`` and ``2026-W01-1``.
_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

#: The mail of a row ``f0`` of the fold.
_DATED_SQL = ("email_messages dm ON dm.id = f0.message_id "
              "AND dm.account_id = f0.account_id")


def _mail_days(since: str | None, until: str | None) -> tuple[date | None, date | None]:
    """The two days of the period, or a 422. A range that ends before it
    starts is refused, because an empty total would read as "no orders"."""
    out: list[date | None] = []
    for name, value in (("since", since), ("until", until)):
        day = None
        if value is not None:
            try:
                day = date.fromisoformat(value) if _DAY.fullmatch(value) else None
            except ValueError:
                day = None
            # The first and the last day of the calendar have no bounds.
            if day is None or not date.min < day < date.max:
                raise _bad(f"{name} must be a date as YYYY-MM-DD, for example 2026-01-31")
        out.append(day)
    first, last = out
    if first and last and last < first:
        raise _bad("until must not be before since")
    return first, last


async def _member_zone(email: str) -> str:
    """The zone of the "Now" line of the chat for this member. ⚠️ Not
    ``chat_brief._member_zone``: that one hides a failed read behind the
    default zone, and a total of money must not.

    For a member with an ``app_user`` row, the two read the same columns by
    the same rule: ``user_settings.timezone``, then ``people.timezone``. The
    "Now" line finds ``people`` through ``app_user``
    (``assistant_profile.ADDRESS_SQL``). So without that row it skips
    ``people.timezone``, and this read still takes it."""
    from gateway.routes.chat_brief import _ZONES_SQL

    async with _tenant_session() as db:
        row = (await db.execute(
            text(_ZONES_SQL), {"org": current_tenant(), "m": email})).one()
    return resolve_zone(*row)


def _of_period(
    folded: str, first: date | None, last: date | None, zone: str, params: dict[str, Any],
) -> str:
    """The rows of *folded* whose OWN mail is of the days *first* to *last* in
    *zone*. It wraps the finished fold, so it never picks another survivor."""
    from gateway.routes.projects.focus_sessions import day_bounds

    parts = []
    if first:
        params["mail_start"] = day_bounds(first, zone)[0]
        parts.append("dm.received_at >= :mail_start")
    if last:
        params["mail_end"] = day_bounds(last, zone)[1]
        parts.append("dm.received_at < :mail_end")
    return (f"SELECT f0.* FROM ({folded}) f0 JOIN {_DATED_SQL} "
            f"WHERE {' AND '.join(parts)}")


#: The time of ONE side read, in ms: the count of the mail that waits, for all the
#: mailboxes together, the read of the mails with more files (MIQ-9q), and the read of the
#: start of the import (MIQ-9s). So the three take 6 seconds at most. The chat tool
#: waits 30 seconds for the whole answer. With old statistics, such as right after a
#: large import, each of them can be slow.
UNREAD_BUDGET_MS = 2000

#: LOCAL, so the limit ends with the transaction. ``set_config`` takes a bind.
_LIMIT_SQL = "SELECT set_config('statement_timeout', :ms, true)"


_Limit = Callable[[], Awaitable[None]]


def _undated_sql(folded: str) -> str:
    """The count of the rows of *folded* whose mail has no date."""
    return (f"SELECT count(*) FROM ({folded}) f0 LEFT JOIN {_DATED_SQL} "
            "WHERE dm.received_at IS NULL")


async def _in_budget[T](
    db: Any, event: str, read: Callable[[_Limit], Awaitable[T]],
) -> T | None:
    """*read* in a savepoint, inside :data:`UNREAD_BUDGET_MS`. None when the time ran
    out, with *event* in the log. Each other fault raises. *read* awaits its argument
    before each statement: that gives the statement the time that is left.

    The one time limit of the three side reads: ``import_start``, ``unread`` and
    ``more_files``. The time limit of the session comes back, so the reads of the facts
    keep their own.

    ⚠️ It comes back INSIDE the savepoint. That statement runs in the time
    that the read left, so it can time out too. Then the savepoint rolls
    back, and Postgres puts the old limit back by itself."""
    from gateway.retrieval.names import _cancelled

    ends = time.monotonic() + UNREAD_BUDGET_MS / 1000

    async def limit() -> None:
        left = ends - time.monotonic()
        if left <= 0:
            raise _OutOfTime
        await db.execute(text(_LIMIT_SQL), {"ms": statement_ms(left)})

    # The cost that the planner gives the skip filter starts JIT where it is on.
    # JIT then takes 500 ms of a count of 50 ms (56,000 mails). Production has
    # it off (``transport/search.py``).
    saved = str((await db.execute(text(
        "SELECT current_setting('statement_timeout'), set_config('jit', 'off', true)"),
        {})).scalar())
    try:
        async with db.begin_nested():
            got = await read(limit)
            await db.execute(text(_LIMIT_SQL), {"ms": saved})
    except Exception as exc:
        if not (isinstance(exc, _OutOfTime) or _cancelled(exc)):
            raise
        _log.warning(event, budget_ms=UNREAD_BUDGET_MS)
        return None
    return got


class _OutOfTime(Exception):
    """The budget of a side read ended between two statements."""


#: The mailboxes of the facts that have Insights on, with the columns of
#: ``import_window.held_from``. ``{boxes}`` holds the owner scope, and each other
#: read hangs on its ``account_id``. ⚠️ Row level security binds the organization
#: only, so nothing here may read a mailbox that ``{boxes}`` did not let in.
#: The oldest mail counts for a mailbox from before ``import_since`` only. A mail
#: from before 1990 has a wrong date, and it would hide each gap after it.
_START_SQL = (
    "SELECT ea.id AS account_id, ea.email_address, ea.initial_sync_done, "
    "ea.import_phase, ea.import_since, ea.import_reached_at, "
    "CASE WHEN ea.import_since IS NULL AND ea.initial_sync_done THEN "
    "(SELECT min(om.received_at) FROM email_messages om "
    "WHERE om.account_id = ea.id AND LOWER(om.folder) IN ('inbox', 'archive') "
    "AND om.received_at >= '1990-01-01T00:00:00Z') END AS oldest_mail "
    "FROM (SELECT em.account_id, {is_on} AS is_on {boxes}) b "
    "JOIN email_accounts ea ON ea.id = b.account_id WHERE b.is_on "
    "ORDER BY LOWER(ea.email_address), ea.id")


def _complete_from(held: HeldFrom, zone: str) -> date | None:
    """The first day in *zone* that the import holds from its first minute.

    An import often starts in the middle of a day, and that day is then not
    complete. The day of the oldest mail stands as it is, because nobody knows
    where in that day the import began."""
    from gateway.routes.projects.focus_sessions import day_bounds

    if held.start is None:
        return None
    day = held.start.astimezone(ZoneInfo(zone)).date()
    whole = held.by_mail or held.start <= day_bounds(day, zone)[0]
    return day if whole else day + timedelta(days=1)


async def _import_start(
    db: Any, boxes: str, params: dict[str, Any], first: date | None, zone: str,
    limit: _Limit,
) -> list[dict[str, Any]]:
    """The key ``import_start`` (MIQ-9s): the mailboxes of *boxes* whose imported
    mail starts later than *first*. *boxes* is the FROM and the owner scope, as
    ``enabled`` reads it. With no *first* the period has no start, so each mailbox
    starts later."""
    await limit()
    out = []
    for r in (await db.execute(text(
            _START_SQL.format(is_on=opt_in_sql("s"), boxes=boxes)), params)).fetchall():
        held = held_from(
            initial_sync_done=r.initial_sync_done, import_phase=r.import_phase,
            import_since=r.import_since, import_reached_at=r.import_reached_at,
            oldest_mail=r.oldest_mail)
        day = _complete_from(held, zone)
        if first and day and first >= day:
            continue
        out.append({"account_id": str(r.account_id), "address": r.email_address,
                    "complete_from": day.isoformat() if day else None,
                    "state": held.state})
    return out


async def _count_boxes(
    db: Any, boxes: str, params: dict[str, Any], limit: _Limit,
) -> dict[str, Any]:
    """The key ``unread``. *boxes* is the FROM and the owner scope of the
    mailboxes, as ``enabled`` reads them, and *params* hold the two bounds that
    :func:`_of_period` made for the facts."""
    waiting = gave_up = off = 0
    await limit()
    for box in (await db.execute(text(
            f"SELECT em.account_id, {opt_in_sql('s')} AS is_on {boxes}"), params)).fetchall():
        if not box.is_on:
            off += 1
            continue
        await limit()
        got = await count_unread(db, str(box.account_id),
                                 params.get("mail_start"), params.get("mail_end"))
        waiting += got.waiting
        gave_up += got.gave_up
    return {"waiting": min(waiting, UNREAD_CAP), "more": waiting > UNREAD_CAP,
            "gave_up": gave_up, "off": off}


async def _more_files(db: Any, folded: str, params: dict[str, Any]) -> dict[str, Any]:
    """The key ``more_files`` (MIQ-9q). ⚠️ A count of None says that the time ran out.
    It is not a count of 0, so it never reads as "no such mail"."""
    async def read(limit: _Limit) -> dict[str, Any]:
        await limit()
        return await more_files(db, folded, params)

    return await _in_budget(db, "email.insights.more_files_timeout", read) or {
        "count": None, "rows": []}


def _like(value: str) -> str:
    """``value`` as an ILIKE pattern that matches it as plain text."""
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _money(value: Decimal | None) -> str | None:
    return None if value is None else f"{value:.2f}"


def _row(r: Any) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "account_id": str(r.account_id),
        "message_id": str(r.message_id),
        "attachment_id": str(r.attachment_id) if r.attachment_id else None,
        "domain": r.domain,
        "fact_type": r.fact_type,
        "direction": r.direction,
        "title": r.title,
        "counterpart": r.counterpart,
        "counterpart_email": r.counterpart_email,
        "ref": r.ref,
        "amount": _money(r.amount),
        "currency": r.currency.strip() if r.currency else None,
        "due_on": r.due_on.isoformat() if r.due_on else None,
        "quote": r.quote,
        "confidence": round(float(r.confidence), 2),
        "state": r.state,
    }


#: What the totals leave out, before the test of the confidence: a fact with no
#: amount or no currency, and a fact that the member dismissed.
_COUNTS_SQL = ("f.currency IS NOT NULL AND f.amount IS NOT NULL "
               "AND f.state <> 'dismissed'")


def _doubtful(count: int, rows: Iterable[Any]) -> dict[str, Any]:
    """The key ``doubtful``: the scans that no total holds."""
    return {"count": count, "rows": [
        {"id": str(r.id), "message_id": str(r.message_id),
         "attachment_id": str(r.attachment_id) if r.attachment_id else None,
         "ref": r.ref, "currency": r.currency.strip(), "amount": _money(r.amount)} for r in rows]}


def _dark(*, available: bool, enabled: bool) -> dict[str, Any]:
    return {"available": available, "enabled": enabled, "rows": [],
            "total_count": 0, "truncated": False, "totals": []}


@router.get("/insights")
async def list_insights(
    account_id: str | None = Query(None),
    domain: str | None = Query(None),
    fact_type: str | None = Query(None),
    window: str = Query("open"),
    counterpart: str | None = Query(None),
    state: str = Query("open"),
    limit: int = Query(20, ge=1, le=MAX_LIMIT),
    offset: int = Query(0, ge=0),
    since: str | None = Query(None),
    until: str | None = Query(None),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The facts of the caller's mailboxes, and the totals from SQL (§13.8).

    ``account_id`` names one mailbox. With none, the read covers All inboxes:
    each mailbox of the member that is not kept separate. The answer is
    ``{available, enabled, rows, total_count, truncated, totals}``. A row holds
    ``customer`` only while the org has MIQ-9b on (module docstring). ``doubtful``
    comes only with a scan that no total holds (MIQ-9k), and ``more_files`` only
    with a mail that has more files than the job reads at one time (MIQ-9q).

    ``since`` and ``until`` are days as ``YYYY-MM-DD``, and both count. One
    alone leaves the other end open. With one of them the answer also holds
    ``period: {since, until, zone}``, ``undated`` and
    ``unread: {waiting, more, gave_up, off}``, or None for a slow count. A
    mailbox whose import starts later than the period is in ``import_start``
    (MIQ-9s).
    """
    if domain is not None and domain not in DOMAINS:
        raise _bad(f"domain must be one of {', '.join(DOMAINS)}")
    if fact_type is not None and fact_type not in FACT_FIELDS:
        raise _bad("fact_type is not a known type")
    if window not in WINDOWS:
        raise _bad(f"window must be one of {', '.join(WINDOWS)}")
    if state not in STATES:
        raise _bad(f"state must be one of {', '.join(STATES)}")
    first, last = _mail_days(since, until)
    # The shared reader (account_ref). Only an address opens a session.
    account_id = await resolve_account_filter(
        None, account_id, user.email or "anonymous")
    limit = max(1, min(int(limit), MAX_LIMIT))
    offset = max(0, int(offset))

    # Dark: the flag of the bound organization. No session, no rows.
    if not insights_enabled():
        return _dark(available=False, enabled=False)

    params: dict[str, Any] = {"uid": user.email or "anonymous"}
    # The owner scope of the member (D-EM-4). ``pooled_only`` keeps a
    # separate mailbox out of All inboxes (D-EM-28). It reads ``em``.
    scope = _account_scope(account_id or None, params, pooled_only=True, level="read")

    where = [scope]
    if domain is not None:
        where.append("em.domain = :domain")
        params["domain"] = domain
    if fact_type is not None:
        where.append("em.fact_type = :fact_type")
        params["fact_type"] = fact_type
    if state != "all":
        where.append("em.state = :state")
        params["state"] = state
    due = _window_sql(window, params)
    if due is not None:
        where.append(due)
    linked = email_thread_counterparts_on(current_tenant())
    customers: set[str] = set()
    who = (counterpart or "").strip()[:_COUNTERPART_CAP]
    if who:
        by_customer = ""
        params["who"] = _like(who)
        if linked:
            customers = await _customers_named(user, where, params)
            params["customers"] = sorted(customers)
            by_customer = f" OR {_OF_CUSTOMERS_SQL}"
        where.append("(em.counterpart ILIKE :who ESCAPE '\\' "
                     "OR em.counterpart_email ILIKE :who ESCAPE '\\'"
                     f"{by_customer})")

    # The fold of All inboxes: one row for each dedupe key, the oldest. With
    # one mailbox the unique index already holds one row for each key.
    folded = (
        f"SELECT DISTINCT ON (em.dedupe_key) {_COLUMNS} "
        f"FROM email_insights em WHERE {' AND '.join(where)} "
        "ORDER BY em.dedupe_key, em.created_at, em.id")
    # MIQ-9c: only now, on the finished fold, and after the read of the
    # customers. The zone session closes before the next one opens.
    undated_sql, zone = "", ""
    if first or last:
        undated_sql = _undated_sql(folded)
        zone = await _member_zone(params["uid"])
        folded = _of_period(folded, first, last, zone, params)

    # Each mailbox of the scope, with or without a settings row.
    boxes = ("FROM (SELECT ea.id AS account_id FROM email_accounts ea) em "
             "LEFT JOIN email_assistant_settings s ON s.account_id = em.account_id "
             f"WHERE {scope}")
    async with _tenant_session() as db:
        # D-EM-76: through the ONE opt-in text. A missing row reads ON.
        enabled = (await db.execute(text(
            f"SELECT COALESCE(bool_or({opt_in_sql('s')}), false) {boxes}"),
            params)).scalar()
        # MIQ-9s and MIQ-9d: before the totals (module docstring).
        starts = await _in_budget(
            db, "email.insights.import_start_timeout",
            lambda limit: _import_start(db, boxes, params, first, zone, limit)) if zone else []
        unread = await _in_budget(
            db, "email.insights.unread_timeout",
            lambda limit: _count_boxes(db, boxes, params, limit)) if zone else None
        total = (await db.execute(text(
            f"WITH folded AS ({folded}) SELECT count(*) FROM folded"),
            params)).scalar() or 0
        rows = (await db.execute(text(
            f"WITH folded AS ({folded}) SELECT * FROM folded f "
            "ORDER BY f.due_on ASC NULLS LAST, f.created_at DESC, f.id "
            "LIMIT :limit OFFSET :offset"),
            {**params, "limit": limit, "offset": offset})).fetchall()
        # The totals: ONE query, by currency and direction. A row with no
        # currency or no amount adds to no total, and no sum spans two
        # currencies (§13.0 rule 3). A dismissed fact adds to no total, also
        # with ``state=all``: the member said that it is not real (review
        # round 1). The rows still list it.
        totals = (await db.execute(text(
            f"WITH folded AS ({folded}) "
            "SELECT f.currency, f.direction, sum(f.amount) AS amount, "
            f"count(*) AS count, f.confidence < {DOUBT_BELOW} AS doubt, "
            f"count(*) FILTER (WHERE f.confidence < {CHECK_BELOW}) AS to_check "
            f"FROM folded f WHERE {_COUNTS_SQL} "
            f"GROUP BY f.currency, f.direction, f.confidence < {DOUBT_BELOW} "
            "ORDER BY f.currency, f.direction NULLS LAST"), params)).fetchall()
        # MIQ-9k: a scan in doubt is in its own groups, never in a total.
        in_doubt = sum(int(t.count) for t in totals if t.doubt)
        totals = [t for t in totals if not t.doubt]
        doubts = [] if not in_doubt else (await db.execute(text(
            f"WITH folded AS ({folded}) SELECT * FROM folded f "
            f"WHERE {_COUNTS_SQL} AND f.confidence < {DOUBT_BELOW} "
            f"ORDER BY f.created_at DESC, f.id LIMIT {MAX_DOUBTFUL}"),
            params)).fetchall()
        # MIQ-9q: after the totals. So a mail that the job finishes between the two
        # is named with no fact in them, and never the other way round.
        more = await _more_files(db, folded, params) if total else None
        of_facts = [] if not linked else (await db.execute(text(
            f"SELECT em.id, c.id AS company, c.name {_FACT_CUSTOMER_SQL}"
            "em.id = ANY(CAST(:facts AS uuid[]))"),
            {"facts": [str(r.id) for r in rows]})).fetchall()
        undated = (await db.execute(text(undated_sql), params)).scalar() if zone else 0

    listed = [_row(r) for r in rows]
    if linked:
        named = await _customers_of(user, of_facts, customers)
        for r, row in zip(rows, listed, strict=True):
            row["customer"] = named.get(r.id)

    period = {} if not zone else {
        "period": {"since": first.isoformat() if first else None,
                   "until": last.isoformat() if last else None, "zone": zone},
        "undated": int(undated or 0),
        "unread": unread,
        # None is a read that ran out of time. It is not "no such mailbox".
        **({"import_start": starts} if starts != [] else {}),
    }
    return {
        "available": True,
        "enabled": bool(enabled),
        "rows": listed,
        "total_count": int(total),
        "truncated": offset + len(rows) < int(total),
        "totals": [
            {"currency": t.currency.strip() if t.currency else None,
             "direction": t.direction,
             "amount": _money(t.amount), "count": int(t.count),
             **({"check": int(t.to_check)} if t.to_check else {})}
            for t in totals
        ],
        **({"doubtful": _doubtful(in_doubt, doubts)} if in_doubt else {}),
        **({"more_files": more} if more and more["count"] != 0 else {}),
        **period,
    }
