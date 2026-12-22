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
* The window uses UTC dates. A time zone of the member is a later change.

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

from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common.email_thread_counterparts_flag import email_thread_counterparts_on
from fastapi import Depends, HTTPException, Query
from gateway.db import current_tenant
from gateway.kb_entities import visibility
from gateway.routes.email.account_ref import resolve_account_filter
from gateway.routes.email.automation.insights_store import (
    DOMAINS,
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
    already. A check that failed gives no name: the totals do not read it."""
    linked = list(facts)
    try:
        opened = known | await _opened(
            user, {str(f.company) for f in linked} - known)
    except Exception as exc:  # a label only. The error can hold an id.
        _log.warning("email.insights.customer_check_failed", error=type(exc).__name__)
        return {}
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
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The facts of the caller's mailboxes, and the totals from SQL (§13.8).

    ``account_id`` names one mailbox. With none, the read covers All inboxes:
    each mailbox of the member that is not kept separate. The answer is
    ``{available, enabled, rows, total_count, truncated, totals}``. A row holds
    ``customer`` only while the org has MIQ-9b on (module docstring).
    """
    if domain is not None and domain not in DOMAINS:
        raise _bad(f"domain must be one of {', '.join(DOMAINS)}")
    if fact_type is not None and fact_type not in FACT_FIELDS:
        raise _bad("fact_type is not a known type")
    if window not in WINDOWS:
        raise _bad(f"window must be one of {', '.join(WINDOWS)}")
    if state not in STATES:
        raise _bad(f"state must be one of {', '.join(STATES)}")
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

    async with _tenant_session() as db:
        # D-EM-76: each mailbox of the scope, with or without a settings
        # row, through the ONE opt-in text. A missing row reads ON.
        enabled = (await db.execute(text(
            f"SELECT COALESCE(bool_or({opt_in_sql('s')}), false) "
            "FROM (SELECT ea.id AS account_id FROM email_accounts ea) em "
            "LEFT JOIN email_assistant_settings s ON s.account_id = em.account_id "
            f"WHERE {scope}"), params)).scalar()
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
            "count(*) AS count FROM folded f "
            "WHERE f.currency IS NOT NULL AND f.amount IS NOT NULL "
            "AND f.state <> 'dismissed' "
            "GROUP BY f.currency, f.direction "
            "ORDER BY f.currency, f.direction NULLS LAST"), params)).fetchall()
        of_facts = [] if not linked else (await db.execute(text(
            f"SELECT em.id, c.id AS company, c.name {_FACT_CUSTOMER_SQL}"
            "em.id = ANY(CAST(:facts AS uuid[]))"),
            {"facts": [str(r.id) for r in rows]})).fetchall()

    listed = [_row(r) for r in rows]
    if linked:
        named = await _customers_of(user, of_facts, customers)
        for r, row in zip(rows, listed, strict=True):
            row["customer"] = named.get(r.id)

    return {
        "available": True,
        "enabled": bool(enabled),
        "rows": listed,
        "total_count": int(total),
        "truncated": offset + len(rows) < int(total),
        "totals": [
            {"currency": t.currency.strip() if t.currency else None,
             "direction": t.direction,
             "amount": _money(t.amount), "count": int(t.count)}
            for t in totals
        ],
    }
