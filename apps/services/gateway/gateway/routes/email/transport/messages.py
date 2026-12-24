"""Transport · messages — list/read/update/delete a message, lazy full-body
hydration, and the full-body endpoint."""

from __future__ import annotations

import functools
import json
import time
import uuid
from datetime import datetime
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from acb_common import db_busy, member_actions
from acb_common.tenant_redis import get_tenant_redis, key, organization_scope
from acb_common.tool_refusals import strip_id_label
from email_ingestion import html_tier
from email_ingestion import storage as ingest_storage
from email_ingestion.body_backfill import _html_to_text, still_the_mail
from email_ingestion.persist import (
    ATTACHMENT_UPSERT_BY_ID,
    attachment_params,
    strip_nul,
)
from email_ingestion.providers.base import (
    ProviderFileRefused,
    StoredMail,
    canonical_folder,
    local_folder_after_move,
    read_stored_mail,
    reads_check_stored_mail,
    trash_checked,
    trash_checks_message_id,
)
from fastapi import Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from gateway.routes.email import act_features
from gateway.routes.email.account_ref import resolve_account_filter
from gateway.routes.email.core import (
    ATTACHMENT_CACHE_TTL_SECS,
    HUMAN_SENDER_CATEGORIES_LOWER,
    IN_ALL_INBOXES_SQL,
    KNOWN_LABELS_LOWER,
    MAX_BODY_HTML_BYTES,
    MAX_BODY_TEXT_BYTES,
    RESERVED_INDICATORS,
    UNCATEGORIZED_SQL,
    AttachmentModel,
    EmailMessageModel,
    _assert_account_owner,
    _decrypt_credentials,
    _fetch_attachments,
    _fetch_attachments_batch,
    _html_remote,
    _instantiate_provider,
    _log,
    _persist_rotated_creds,
    _provider_for_message,
    _row_to_message,
    _savepoint,
    _stored_mail,
    _stored_message_id_before_trash,
    _tenant_session,
    _truncate_body,
    folder_scope,
    router,
)
from gateway.routes.email.draft_body import (
    draft_live_body_on,
    draft_stale_body_on,
    is_draft,
    live_html_text,
)
from gateway.routes.email.mailbox_access import mailbox_ids_sql, mailbox_predicate
from gateway.routes.email.provider_errors import (
    RETRY_AFTER_MAX_SECS,
    provider_http_error,
    sign_in_unchecked,
)

# The names that ``transport/inline_images.py`` and the HTML route read.
from gateway.routes.email.provider_errors import (
    is_provider_429 as _is_provider_429,
)
from gateway.routes.email.provider_errors import (
    provider_retry_after as _provider_retry_after,
)
from gateway.routes.email.quoting import strip_for_reading
from gateway.routes.email.transport.attachments import _canonical_uuid
from gateway.routes.email.transport.fts_index import narrow_to_index
from gateway.routes.email.transport.recipient_filters import (
    attachment_name_clause,
    recipient_clause,
)
from gateway.routes.email.transport.windows import read_windowed, windows_allowed
from pydantic import BaseModel, Field
from sqlalchemy import text

#: The tsquery of the keyword match of :func:`list_messages` (FS-5b gives it
#: to ``email_search_ids``). The page SQL writes the same call.
_LIST_TSQUERY = "websearch_to_tsquery('english', :query)"


class MessageUpdateModel(BaseModel):
    is_read: bool | None = None
    is_starred: bool | None = None
    is_flagged: bool | None = None
    folder: str | None = None
    add_labels: list[str] | None = None
    remove_labels: list[str] | None = None


class ListMessagesParams(BaseModel):
    account_id: str | None = None
    folder: str = "INBOX"
    query: str | None = None
    page: int = 1
    page_size: int = Field(default=50, ge=1, le=200)


def _parse_dt(value: str | None) -> Any:
    """Parse an ISO date/datetime (tolerating a trailing 'Z') for a filter bound;
    None when absent or unparseable (so a bad value never errors the query)."""
    if not value:
        return None
    try:
        from datetime import datetime  # noqa: PLC0415
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except Exception:  # noqa: BLE001
        return None


async def _also_in_by_message(
    db: Any, message_ids: list[str], owner: str,
) -> dict[str, list[str]]:
    """``identity.also_in_by_message`` for the list and search (EM-T8g-3).

    The import is lazy, as each import of ``automation`` from ``transport``
    is: the automation layer imports ``transport.send`` at load time, so a
    load-time import here would be a cycle."""
    from gateway.routes.email.automation.identity import also_in_by_message
    return await also_in_by_message(db, message_ids, owner)


def _mailbox_clause(
    account_id: str | None, thread_id: str | None, params: dict[str, Any],
) -> str | None:
    """The mailbox clause of the list and the facets, over ``em`` and ``ea``.

    A named mailbox gives its own rows, and binds ``:account_id``. A thread
    load with no ``account_id`` keeps the owner scope only, because the chat
    reads a thread by its mail and sends no ``account_id``. Any other read is
    a read of All inboxes, so it leaves out a separate mailbox (EM-T8g-1,
    D-EM-30). The caller still writes the owner predicate ``ea.user_id``.
    """
    if account_id:
        params["account_id"] = account_id
        return "em.account_id = :account_id"
    if thread_id:
        return None
    return f"ea.{IN_ALL_INBOXES_SQL}"


@router.get("/messages/facets")
async def message_facets(
    account_id: str | None = Query(None),
    folder: str = Query("INBOX"),
    user: UserContext = Depends(get_current_user),
):
    """Which quick filters actually have mail behind them, in THIS folder.

    The inbox's chip row used to be a fixed list, so it offered "Cold Email" in
    Sent and "Needs reply" in Drafts — filters guaranteed to return nothing.
    Worse, a chip that comes back empty is ambiguous: the user can't tell "no
    such mail here" from "the filter is broken".

    Returns a count per known label plus ``uncategorized`` and ``unread``, so
    the UI can hide the dead chips and show the live ones with their size.
    Counts, not booleans, because the same query yields them and "Newsletter
    1,204" is the number that tells you where to start.
    """
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous")
        params: dict[str, Any] = {"user_id": user.email or "anonymous"}
        where = [mailbox_predicate("ea", uid="user_id", level="read")]
        # The counts of All inboxes leave out a separate mailbox (EM-T8g-1).
        mailbox_sql = _mailbox_clause(account_id, None, params)
        if mailbox_sql:
            where.append(mailbox_sql)
        folder_sql = folder_scope(folder, params)
        if folder_sql:
            where.append(folder_sql)
        where_sql = " AND ".join(where)
        params["known_labels"] = KNOWN_LABELS_LOWER

        # One pass over the folder: per-label tallies via LATERAL unnest, and
        # the two scalar buckets that aren't labels at all. EVERY label the
        # rules wrote is tallied — not just the built-in vocabulary — so a rule
        # with a custom label still gets its chip in the inbox (the old
        # ANY(:known_labels) restriction made custom-labelled mail filterable
        # but its chip invisible). Capped by count so a runaway AI-resolved
        # {{...}} label can't flood the row.
        rows = (await db.execute(text(
            f"""SELECT LOWER(TRIM(c)) AS label, COUNT(*) AS n
                  FROM email_messages em
                  JOIN email_accounts ea ON em.account_id = ea.id
                  CROSS JOIN LATERAL unnest(COALESCE(em.categories, '{{}}')) AS c
                 WHERE {where_sql}
                   AND TRIM(c) <> ''
                 GROUP BY 1
                 ORDER BY n DESC
                 LIMIT 40"""
        ), params)).fetchall()

        totals = (await db.execute(text(
            f"""SELECT COUNT(*) AS total,
                       COUNT(*) FILTER (WHERE em.is_read = false) AS unread,
                       COUNT(*) FILTER (WHERE {UNCATEGORIZED_SQL}) AS uncategorized
                  FROM email_messages em
                  JOIN email_accounts ea ON em.account_id = ea.id
                 WHERE {where_sql}"""
        ), params)).fetchone()

        out: dict[str, Any] = {
            "folder": folder,
            "total": int(getattr(totals, "total", 0) or 0),
            "unread": int(getattr(totals, "unread", 0) or 0),
            "uncategorized": int(getattr(totals, "uncategorized", 0) or 0),
            # Keyed by the LOWERCASED label; the UI matches its chips
            # case-insensitively so a hand-edited rule writing "newsletter"
            # still lights up the Newsletter chip.
            "labels": {r.label: int(r.n or 0) for r in rows},
        }
        # APR-4 (§26.4 item 5): the mail of the marked Needs Reply threads of
        # the view, only while EMAIL_APPROVAL_ASK_ORGS lists the org. For any
        # other org no statement runs and the key is absent, so the answer is
        # main's, and the Approval chip stays hidden.
        from gateway.routes.email.automation import approval_ask

        if approval_ask.approval_ask_on():
            out[approval_ask.FACET_KEY] = int((await db.execute(
                text(approval_ask.facet_sql(where_sql)), params)).scalar() or 0)
        return out


#: EMR-1 (task 4678): the member sent a message in the thread of ``em`` after
#: ``em``. It reads the index ``idx_email_messages_thread``.
_ANSWERED_LATER_SQL = (
    "EXISTS (SELECT 1 FROM email_messages sm"
    " WHERE sm.account_id = em.account_id AND sm.thread_id = em.thread_id"
    " AND LOWER(sm.folder) = 'sent' AND sm.received_at > em.received_at)")


async def _reply_states(
    db: Any, convs: list[tuple[str, str]],
) -> dict[tuple[str, str], str]:
    """The stored Reply Zero status of each ``(account_id, thread_id)``.

    The pairs come from rows that the mailbox predicate already let through,
    so the read names no mailbox that the member cannot read."""
    if not convs:
        return {}
    rows = (await db.execute(text(
        "SELECT ts.account_id, ts.thread_id, ts.status"
        " FROM email_thread_status ts"
        " JOIN unnest(CAST(:aids AS uuid[]), CAST(:tids AS text[]))"
        "   AS p(aid, tid) ON ts.account_id = p.aid AND ts.thread_id = p.tid"
    ), {"aids": [a for a, _ in convs], "tids": [t for _, t in convs]})).fetchall()
    return {(str(r.account_id), r.thread_id): r.status for r in rows}


def _answered_after(last_sent: Any, m: Any) -> bool:
    """True when the member sent a message in the thread after ``m``. A sent
    message is never answered by itself."""
    if last_sent is None or (m.folder or "").lower() == "sent":
        return False
    received = getattr(m, "received_at", None)
    if not received:
        return False
    try:
        return last_sent > datetime.fromisoformat(received)
    except (TypeError, ValueError):
        return False


@router.get("/messages")
async def list_messages(
    account_id: str | None = Query(None),
    folder: str = Query("INBOX"),
    label: str | None = Query(None),
    # Mail carrying none of the rule-engine labels (same definition the Email
    # Cleaner's Uncategorized tab uses — see core.UNCATEGORIZED_SQL).
    uncategorized: bool = Query(False),
    query: str | None = Query(None),
    thread_id: str | None = Query(None),
    # ── Rich filters (used by the assistant's inbox-query tools; all optional and
    # additive, so existing callers/UI are unaffected) ──────────────────────────
    received_after: str | None = Query(None),   # ISO; received_at >= this
    received_before: str | None = Query(None),  # ISO; received_at <= this
    is_read: bool | None = Query(None),         # filter by read state
    is_starred: bool | None = Query(None),
    has_attachments: bool | None = Query(None),
    importance: str | None = Query(None),       # high | normal | low
    from_email: str | None = Query(None),       # substring match on sender address
    to_addr: str | None = Query(None),          # substring on any To/Cc recipient (LOOP-19)
    attachment_name: str | None = Query(None),  # substring on a file name (LOOP-19)
    sender_category: str | None = Query(None),  # email_senders category
    sort: str = Query("newest"),                # newest | oldest | importance
    collapse: bool = Query(False),              # one row per conversation
    # EMR-1 (task 4678): leave out a mail that the member answered later in
    # its thread. Only the chat's "urgent" list sends it.
    unanswered: bool = Query(False),
    # Task 6176: leave out mail of bulk senders (newsletter, marketing, cold
    # email, notification), the same set as /priority. The urgent list sends it.
    exclude_bulk: bool = Query(False),
    # APR-4 (task 6427): only the mail of marked Needs Reply threads. For an
    # org that EMAIL_APPROVAL_ASK_ORGS does not list, the read is empty. A
    # plain default, so a direct call that leaves it out gets False.
    approval: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: UserContext = Depends(get_current_user),
    # HRD-18b. A plain default, so a direct call that leaves it out gets False.
    # Only the chat's `query_inbox` sends it. The Mail UI never does, so its
    # list keeps the exact sender filter.
    near_sender: bool = False,
    # FS-2 (task 5829). A plain default again. Only the chat's `query_inbox`
    # sends it, and only an org of MAIL_SEARCH_WINDOWS_ORGS takes the path.
    newest_first_budget_ms: int = 0,
):
    """List/search emails across accounts.

    When ``thread_id`` is given the result is the whole conversation (across
    folders), oldest-first — used by the reading pane's conversation view.

    The optional filters (date range, read/starred/attachment state, importance,
    sender address, sender category) + ``sort`` let the assistant answer inbox-wide
    questions ("sales emails in the last month", "important unread mail") without
    pulling the whole inbox. ``query`` is a full-text match over subject/body/from.

    ``collapse`` returns one row per conversation — the newest message in the
    current view represents its thread, and ``total`` counts conversations, not
    messages. This is the mailbox browse's default (the human list reads at thread
    level, matching the one-classification-per-conversation invariant); the
    assistant's inbox-query tools leave it off so their counts stay per-message.
    Ignored when ``thread_id`` is set (the conversation view wants every message).

    ``near_sender`` (HRD-18b) opts in to the near spelling of a sender filter
    that finds no mail. It acts only when ``FIND_ORGS`` holds the org too.

    ``newest_first_budget_ms`` (FS-2, task 5829) reads a full-text query in
    windows of ``received_at``, newest first, within that time budget
    (``transport/windows.py``). It acts only for a chat read (the parameter is
    set), a ``query``, ``sort=newest``, no collapse and no thread, and only
    when ``MAIL_SEARCH_WINDOWS_ORGS`` holds the org. The answer then carries
    ``total_exact`` and ``searched_back_to``. Any other read is unchanged.
    """
    # Chat speed (2026-10-25): the assistant's `query_inbox` waited a median
    # 7.5 s on this route, and the page itself reads in about 0.1 s. One log
    # line splits the time, so the next fix aims at the slow part.
    _started = time.monotonic()
    async with _tenant_session() as db:
        # "all", an address or garbage never reach the SQL as a UUID.
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous")
        where_clauses = [
            mailbox_predicate("ea", uid="user_id", level="read")
        ]
        params: dict[str, Any] = {
            "user_id": user.email or "anonymous",
            "limit": page_size,
            "offset": (page - 1) * page_size,
        }

        # All inboxes leaves out a separate mailbox, and a thread load keeps
        # the owner scope only (EM-T8g-1, D-EM-30).
        mailbox_sql = _mailbox_clause(account_id, thread_id, params)
        if mailbox_sql:
            where_clauses.append(mailbox_sql)
        # HRD-18b: the mailboxes of the read and nothing else. The near retry
        # of a sender asks them whether the sender has any mail at all.
        scope = list(where_clauses)
        if thread_id:
            # Conversation view: every message in the thread, ignore the folder
            # filter (a thread spans inbox/sent/etc.).
            where_clauses.append("em.thread_id = :thread_id")
            params["thread_id"] = thread_id
        elif folder:
            # Real folders match case-insensitively against the canonical key the
            # providers persist (inbox/sent/drafts/trash/archive/junk + user
            # folders); "starred" is a flag and "all" spans every folder but
            # junk/trash. folder_scope() owns all three so the All *view* here and
            # the All search *scope* can never disagree about what "all" means.
            folder_sql = folder_scope(folder, params)
            if folder_sql:
                where_clauses.append(folder_sql)
        # Snooze: hide currently-sleeping conversations from every browse EXCEPT
        # the Snoozed view itself and a thread load (opening a snoozed thread
        # still shows all of it). The wake is at query time — once now() passes
        # snoozed_until the conversation reappears with no scheduler involved.
        if not thread_id and (folder or "").strip().lower() != "snoozed":
            where_clauses.append(
                "(em.snoozed_until IS NULL OR em.snoozed_until <= now())")
        if label:
            # Match either a user label or an assigned category (both TEXT[]).
            where_clauses.append(
                "(:label = ANY(COALESCE(em.labels, '{}'))"
                " OR :label = ANY(em.categories))"
            )
            params["label"] = label
        if uncategorized:
            # The inverse of every rule label — the mail the rules never reached.
            # Shares its definition with the Email Cleaner via core, so the two
            # Uncategorized views of one mailbox can't disagree.
            where_clauses.append(UNCATEGORIZED_SQL)
            params["known_labels"] = KNOWN_LABELS_LOWER
        if query:
            # websearch_to_tsquery, matching transport/search.py: bare words are
            # AND-ed, but "OR" and quoted phrases are honoured. plainto_tsquery
            # (the old call here) AND-s EVERYTHING, so the agent's find_urgent
            # ("urgent OR deadline OR ASAP OR action required") could only match
            # a message containing every one of those words — i.e. never.
            # The match is search._FTS_MATCH, the stored vector of migration
            # 314 first (WS-KG KG-3a), so the list and the search cannot drift.
            # Imported here: search.py imports this module.
            from gateway.routes.email.transport.search import _FTS_MATCH

            where_clauses.append(
                f"{_FTS_MATCH} @@ websearch_to_tsquery('english', :query)")
            params["query"] = query
        # Date range (received_at).
        dt_after, dt_before = _parse_dt(received_after), _parse_dt(received_before)
        if dt_after is not None:
            where_clauses.append("em.received_at >= :received_after")
            params["received_after"] = dt_after
        if dt_before is not None:
            where_clauses.append("em.received_at <= :received_before")
            params["received_before"] = dt_before
        # Boolean state filters.
        if is_read is not None:
            where_clauses.append("em.is_read = :is_read")
            params["is_read"] = is_read
        if is_starred is not None:
            where_clauses.append("em.is_starred = :is_starred")
            params["is_starred"] = is_starred
        if has_attachments is not None:
            where_clauses.append("em.has_attachments = :has_attachments")
            params["has_attachments"] = has_attachments
        for clause in (recipient_clause(params, to_addr),
                       attachment_name_clause(params, attachment_name)):
            if clause:
                where_clauses.append(clause)
        if importance:
            where_clauses.append("LOWER(em.importance) = LOWER(:importance)")
            params["importance"] = importance
        from_at: int | None = None
        if from_email:
            from_at = len(where_clauses)
            where_clauses.append(
                "LOWER(em.from_address->>'email') LIKE :from_email")
            params["from_email"] = f"%{from_email.strip().lower()}%"
        if sender_category:
            # Filter by the sender's assigned category (email_senders), e.g.
            # "Marketing"/"Newsletter" — distinct from per-message categories[].
            where_clauses.append(
                "EXISTS (SELECT 1 FROM email_senders se "
                "WHERE se.account_id = em.account_id "
                "AND LOWER(se.email) = LOWER(em.from_address->>'email') "
                "AND LOWER(se.category) = LOWER(:sender_category))")
            params["sender_category"] = sender_category
        if exclude_bulk and not thread_id:
            where_clauses.append(
                "NOT EXISTS (SELECT 1 FROM email_senders xb "
                "WHERE xb.account_id = em.account_id "
                "AND LOWER(xb.email) = LOWER(em.from_address->>'email') "
                "AND LOWER(xb.category) = ANY(:bulk_categories))")
            params["bulk_categories"] = list(_PRIORITY_EXCLUDE_CATEGORIES)
        if unanswered and not thread_id:
            # EMR-1: a later message of the member in the same thread is a
            # FACT. The stored thread status is a classification, and it can
            # read AWAITING before any reply, so the filter does not use it.
            where_clauses.append(f"NOT {_ANSWERED_LATER_SQL}")
        if approval and not thread_id:
            # APR-4 (§26.4 item 5): the mail of marked Needs Reply threads,
            # or no mail for an org that the flag does not list. A thread
            # load keeps every message, as for the other thread filters.
            from gateway.routes.email.automation.approval_ask import filter_clause

            where_clauses.append(filter_clause())
        # FS-5b (task 5873, D264): with MAIL_SEARCH_INDEX_ORGS, a keyword read
        # takes its candidates from the GIN index of migration 671, through
        # the one SECURITY DEFINER function of 670. The page SQL below stays
        # as it is, with one more clause, so RLS and the mailbox predicate
        # check each row again. A cut or failed list keeps the old read. The
        # clause goes LAST: the near retry rewrites the clause at `from_at`.
        # The scope is the one of `_mailbox_clause`: a thread load with no
        # mailbox keeps the owner scope only.
        indexed = await narrow_to_index(
            db, where_clauses, params,
            organization_id=getattr(user, "organization_id", None),
            uid=user.email or "anonymous", account_id=account_id,
            pooled_only=not thread_id,
            tsquery_sql=_LIST_TSQUERY if query else None,
            received_after=dt_after, received_before=dt_before)

        where_sql = " AND ".join(where_clauses)
        # Collapse to one row per conversation for the mailbox browse, but never
        # inside a thread load (that view wants every message). A NULL thread_id
        # is its own conversation — key on the message id so those aren't merged.
        # The key names the mailbox too: a conversation never spans two
        # mailboxes, even when two of them report the same thread id (EM-T8d,
        # MB-12, §11.6 case 13).
        do_collapse = collapse and not thread_id
        conv_key = "(em.account_id::text || ':' || COALESCE(em.thread_id, em.id::text))"

        # Ordering: conversation view is chronological; otherwise honour ``sort``.
        # The collapsed path orders the OUTER query over the per-thread picks, so
        # its expression uses the bare column names the subquery exposes.
        # Every order ends on the id, so two mails at one instant keep one
        # order across pages. Without it OFFSET may repeat or skip one
        # (review of #1014: the chat pages this route).
        # DIG-3 (task 5254): a DESC order says NULLS LAST. Postgres puts NULL
        # first in a plain DESC, so a mail with no date took the top of each
        # folder (incident 5248). Migration 635 holds the matching index.
        # tests/unit/test_order_nulls_last.py is the fence.
        if thread_id or sort == "oldest":
            order_sql, order_plain = "em.received_at ASC, em.id ASC", "received_at ASC, id ASC"
        elif sort == "importance":
            # Most-important first: high → normal → low, then unread, then recent.
            imp = ("CASE LOWER(COALESCE({p}importance, 'normal')) "
                   "WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, "
                   "{p}is_read ASC, {p}received_at DESC NULLS LAST, {p}id DESC")
            order_sql = imp.format(p="em.")
            order_plain = imp.format(p="")
        else:
            order_sql = "em.received_at DESC NULLS LAST, em.id DESC"
            order_plain = "received_at DESC NULLS LAST, id DESC"

        # Count total — conversations when collapsing, else messages.
        count_sql = functools.partial(_count_sql, conv_key=conv_key, collapse=do_collapse)
        # Task 5808: a full-text read tests every row of the mailbox, because
        # FORCE RLS gives the app role no index for `@@`. On a mailbox of 56k
        # mails the COUNT and the page took about 20 s each, and the chat's
        # query_inbox timed out at 30 s. So a full-text read pages first, and
        # it counts only when the page cannot give the total. The near retry
        # of a sender needs the count first, so it keeps the old order.
        listing = near_sender is True and not thread_id
        page_first = bool(query) and not (listing and from_email)
        # FS-2: the windows serve a chat read that is a plain newest-first
        # full-text query. The near retry of a sender keeps the count first.
        # FS-5b: a read with the full list of index ids needs no windows.
        windowed = (
            page_first and newest_first_budget_ms > 0 and not thread_id
            and not do_collapse and sort not in ("oldest", "importance")
            and not indexed
            and windows_allowed(getattr(user, "organization_id", None)))
        total: int | None = None
        near: dict[str, Any] = {}
        if not page_first:
            count_result = await db.execute(text(count_sql(where_sql)), params)
            total = count_result.scalar() or 0
            # HRD-18b: a sender filter that found no mail tries the near
            # spelling of the sender, when the caller asks (`near_sender`) and
            # FIND_ORGS is on. The answer names the spelling.
            where_sql, total, near = await _near_sender_retry(
                db, user, from_email, account_id, clauses=where_clauses, at=from_at,
                params=params, where_sql=where_sql, total=total, count_sql=count_sql,
                listing=listing, scope=scope,
            )
        _counted = time.monotonic()

        _COLS = """em.id, em.provider_message_id, em.thread_id,
                   em.account_id, em.folder, em.labels,
                   em.from_address, em.to_addresses,
                   em.cc_addresses, em.bcc_addresses,
                   em.subject, em.body_text, em.body_html,
                   em.snippet, em.has_attachments,
                   em.is_read, em.is_starred, em.is_flagged,
                   em.importance, em.categories,
                   em.received_at, em.synced_at, em.snoozed_until"""
        window_meta: dict[str, Any] = {}
        if windowed:
            # FS-2 (task 5829): the full-text read goes in windows of
            # received_at, newest first, so each window uses the index.
            rows, total, window_meta = await _read_windowed(
                db, cols=_COLS, where_sql=where_sql, order_sql=order_sql,
                params=params, offset=params["offset"], page_size=page_size,
                budget_ms=newest_first_budget_ms)
        else:
            if do_collapse:
                # DISTINCT ON keeps the newest message per conversation IN THIS VIEW
                # (so a thread appears represented by its latest matching message);
                # the outer query then paginates/orders those representatives.
                page_sql = (
                    f"""SELECT * FROM (
                            SELECT DISTINCT ON ({conv_key}) {_COLS}
                            FROM email_messages em
                            JOIN email_accounts ea ON em.account_id = ea.id
                            WHERE {where_sql}
                            ORDER BY {conv_key}, em.received_at DESC NULLS LAST
                        ) conv
                        ORDER BY {order_plain}
                        LIMIT :limit OFFSET :offset""")
            else:
                page_sql = (
                    f"""SELECT {_COLS}
                        FROM email_messages em
                        JOIN email_accounts ea ON em.account_id = ea.id
                        WHERE {where_sql}
                        ORDER BY {order_sql}
                        LIMIT :limit OFFSET :offset""")
            result = await db.execute(text(page_sql), params)
            rows = result.fetchall()
            if total is None:
                total = total_from_page(params["offset"], page_size, len(rows))
            if total is None:
                total = (await db.execute(text(count_sql(where_sql)), params)).scalar() or 0
        _paged = time.monotonic()

        messages = [_row_to_message(row) for row in rows]

        # Conversation load (thread_id given): populate EACH message's
        # attachments so earlier messages' files are viewable too — not just the
        # one open in the reader. One batched query; the folder list stays lean
        # (it keeps only the has_attachments flag).
        if thread_id:
            with_atts = [str(m.id) for m in messages if m.has_attachments]
            if with_atts:
                atts_by_msg = await _fetch_attachments_batch(db, with_atts)
                for m in messages:
                    m.attachments = atts_by_msg.get(str(m.id), [])

        # Thread sizes — one extra grouped query so the list can flag which rows
        # are conversations (badge with the message count). Counted for each
        # mailbox and thread, under the owner predicate, so a thread id that two
        # mailboxes share never adds their counts together (EM-T8d, MB-12).
        thread_ids = list({m.thread_id for m in messages if m.thread_id})
        thread_counts: dict[tuple[str, str], int] = {}
        last_sent: dict[tuple[str, str], Any] = {}
        reply_states: dict[tuple[str, str], str] = {}
        if thread_ids:
            cnt_params: dict[str, Any] = {
                "tids": thread_ids, "user_id": user.email or "anonymous"}
            # EMR-1: the same read gives the newest sent message of each
            # thread, so a row can say that the member answered after it.
            cnt_sql = (
                "SELECT em.account_id, em.thread_id, COUNT(*) AS c, "
                "MAX(CASE WHEN LOWER(em.folder) = 'sent' "
                "THEN em.received_at END) AS last_sent "
                "FROM email_messages em "
                "JOIN email_accounts ea ON em.account_id = ea.id "
                "WHERE " + mailbox_predicate("ea", uid="user_id", level="read")
                + " AND em.thread_id = ANY(:tids)"
            )
            if account_id:
                cnt_sql += " AND em.account_id = :account_id"
                cnt_params["account_id"] = account_id
            cnt_sql += " GROUP BY em.account_id, em.thread_id"
            cnt_res = await db.execute(text(cnt_sql), cnt_params)
            for r in cnt_res.fetchall():
                thread_counts[(str(r.account_id), r.thread_id)] = r.c
                last_sent[(str(r.account_id), r.thread_id)] = r.last_sent
            reply_states = await _reply_states(
                db, [(str(m.account_id), m.thread_id)
                     for m in messages if m.thread_id])

        # "Also in" (EM-T8g-3 item 1, D-EM-22): the paired mailboxes that hold
        # a copy of each row. One read serves the page, never one per row.
        also_in = await _also_in_by_message(
            db, [m.id for m in messages], user.email or "anonymous")

        emails_out = []
        for m in messages:
            d = m.model_dump()
            d["thread_count"] = thread_counts.get(
                (str(m.account_id), m.thread_id), 1)
            d["also_in"] = also_in.get(str(m.id), [])
            # EMR-1: the Reply Zero status of the thread (NEEDS_REPLY,
            # AWAITING, DONE, FYI or None), and whether the member sent a
            # message in the thread after this one.
            conv = (str(m.account_id), m.thread_id)
            d["reply_status"] = reply_states.get(conv)
            d["answered_later"] = _answered_after(last_sent.get(conv), m)
            emails_out.append(d)

        _done = time.monotonic()
        _log.info(
            "email.list_messages_ms", rows=len(emails_out),
            # The session, the account filter and the COUNT.
            count_ms=round((_counted - _started) * 1000),
            page_ms=round((_paged - _counted) * 1000),
            # Thread counts, "also in" and the row models.
            rest_ms=round((_done - _paged) * 1000),
            total_ms=round((_done - _started) * 1000),
            windows=window_meta.pop("windows_run", None),
        )
        return {
            "emails": emails_out,
            "total": total,
            "page": page,
            "page_size": page_size,
            **near,
            **window_meta,
        }


async def _read_windowed(
    db: Any, *, cols: str, where_sql: str, order_sql: str, params: dict[str, Any],
    offset: int, page_size: int, budget_ms: int,
) -> tuple[list[Any], int, dict[str, Any]]:
    """The page of a full-text read, read in windows of ``received_at`` (FS-2).

    The loop, the time limit and the meta of the answer live in
    :func:`windows.read_windowed`. This builds the SQL of one window.
    """
    def sql_for(extra: str) -> str:
        return (f"SELECT {cols} FROM email_messages em "
                f"JOIN email_accounts ea ON em.account_id = ea.id "
                f"WHERE {where_sql} AND {extra} "
                f"ORDER BY {order_sql} LIMIT :limit OFFSET :offset")

    return await read_windowed(
        db, sql_for=sql_for, params=params, offset=offset,
        page_size=page_size, budget_ms=budget_ms)


def total_from_page(offset: int, limit: int, rows: int) -> int | None:
    """The total of a list read that its page alone gives, else None (task 5808).

    A page that holds fewer rows than *limit* is the last page, so the total
    is *offset* plus its rows. An empty first page is a total of 0. A full
    page, or an empty page after the first, cannot say the total, so the
    caller runs the COUNT.
    """
    if 0 < rows < limit or (rows == 0 and offset == 0):
        return offset + rows
    return None


def _count_sql(where_sql: str, *, conv_key: str, collapse: bool) -> str:
    """The COUNT of :func:`list_messages`: conversations when it collapses,
    else messages."""
    if collapse:
        return f"""SELECT COUNT(DISTINCT {conv_key})
                FROM email_messages em
                JOIN email_accounts ea ON em.account_id = ea.id
                WHERE {where_sql}"""
    return f"""SELECT COUNT(*)
                FROM email_messages em
                JOIN email_accounts ea ON em.account_id = ea.id
                WHERE {where_sql}"""


#: The names that the near retry of ``from_email`` weighs, and the most
#: sender addresses that it reads (HRD-18b).
NEAR_FROM_NAMES = 5
NEAR_FROM_MAX = 20


async def _near_sender_retry(
    db: Any, user: UserContext, from_email: str | None, account_id: str | None, *,
    clauses: list[str], at: int | None, params: dict[str, Any], where_sql: str,
    total: int, count_sql: Any, listing: bool, scope: list[str],
) -> tuple[str, int, dict[str, Any]]:
    """The list's WHERE and total after the near retry of a sender filter.

    It runs only when *listing* is true: the caller sent ``near_sender`` and
    the read is no thread load. The whole read must have found no mail, and
    then the sender ALONE must have no mail either (:func:`_sender_has_mail`,
    review of 2026-11-16). So "unread mail from Vijay" with Vijay's mail all
    read tries no near spelling, and a sender whose name holds the word is
    never replaced by another. An exact total of 0 is 0 on each page, so each
    page retries, and the pages agree. With a near spelling
    (:func:`_near_from`), the filter's clause becomes the addresses of the
    near senders, and the count runs again. The third value is
    ``{"near": ...}`` for the answer, else ``{}``: a closed shape of the
    filter as the member gave it and one token of a sender that the member
    may read.
    """
    if total or at is None or not listing or not _near_wanted(user, from_email or ""):
        return where_sql, total, {}
    if await _sender_has_mail(db, scope, params, from_email or ""):
        return where_sql, total, {}
    found = await _near_from(db, user, from_email or "", account_id)
    if found is None:
        return where_sql, total, {}
    clauses[at] = "LOWER(em.from_address->>'email') = ANY(:from_near)"
    params.pop("from_email", None)
    params["from_near"] = found[1]
    where_sql = " AND ".join(clauses)
    total = (await db.execute(text(count_sql(where_sql)), params)).scalar() or 0
    return where_sql, total, {"near": {"word": (from_email or "").strip()[:80], "as": found[0]}}


def _near_wanted(user: UserContext, wanted: str) -> bool:
    """True when ``FIND_ORGS`` holds the member's org and the sender filter
    is one word of 4 letters or more, so a near spelling may be tried."""
    from acb_common import name_match
    from gateway.retrieval.find import find_allowed

    if not find_allowed(getattr(user, "organization_id", None)):
        return False
    asked = name_match.words(wanted)
    return len(asked) == 1 and name_match.near_eligible(asked[0])


#: A sender whose address or name holds the filter (HRD-18b review, P1-a).
_HELD_SENDER = (
    "(LOWER(em.from_address->>'email') LIKE :held_sender"
    " OR LOWER(em.from_address->>'name') LIKE :held_sender)"
)


async def _sender_has_mail(db: Any, scope: list[str], params: dict[str, Any],
                           wanted: str) -> bool:
    """True when a mail of the read's mailboxes (*scope*) comes from a sender
    whose address or name holds *wanted*, in any folder and with no other
    filter: no folder, no read state, no date and no words. Then the word has
    mail of its own, and no near spelling stands in for it."""
    sql = (
        "SELECT 1 FROM email_messages em JOIN email_accounts ea ON em.account_id = ea.id "
        "WHERE " + " AND ".join([*scope, _HELD_SENDER]) + " LIMIT 1"
    )
    held = {**params, "held_sender": f"%{wanted.strip().lower()}%"}
    return (await db.execute(text(sql), held)).first() is not None


async def _near_from(
    db: Any, user: UserContext, wanted: str, account_id: str | None,
) -> tuple[str, list[str]] | None:
    """The near spelling of a sender filter that found no mail, and the
    addresses of the senders that hold it (HRD-18b, ``find_engine.md`` §5.3).

    ``None`` unless ``FIND_ORGS`` holds the member's org, the filter is one
    word of 4 letters or more, and a sender of the mailboxes of the read is
    near it. The senders come from ``contacts.sender_rows``, the reader of
    the company search, and ``acb_common.name_match`` judges them. So a
    sender of another member's mailbox never gives a spelling.
    """
    import asyncio

    from acb_common import name_match
    from gateway.routes.email.transport.contacts import sender_names, sender_rows

    if not _near_wanted(user, wanted):
        return None
    asked = name_match.words(wanted)
    rows = await sender_rows(db, user.email or "anonymous", account_id)
    found = await asyncio.to_thread(
        name_match.near_names, asked[0], sender_names(rows), NEAR_FROM_NAMES,
        deadline=name_match.scoring_deadline())
    best = name_match.best_spelling(asked[0], found)
    if best is None:
        return None
    spelt = name_match.words(best.spelling)[0]
    addresses = [
        address for name, address in rows
        if spelt in name_match.words(name) or spelt in name_match.words(address)
    ][:NEAR_FROM_MAX]
    return (best.spelling, addresses) if addresses else None


# Sender categories that are bulk/automated and never "important to check".
_PRIORITY_EXCLUDE_CATEGORIES = ("newsletter", "marketing", "cold email",
                                "notification")


#: CAPS-3 (task 5430): the most rows of one /priority page. It was 100.
PRIORITY_MAX_LIMIT = 1000


@router.get("/priority")
async def priority_inbox(
    account_id: str = Query(...),
    days: int = Query(30, ge=1, le=365),
    limit: int = Query(20, ge=1, le=PRIORITY_MAX_LIMIT),
    # CAPS-3: the page starts here. Zero keeps the old answer.
    offset: int = Query(0, ge=0),
    user: UserContext = Depends(get_current_user),
):
    """The emails that most need the user's attention — answers "what are the most
    important emails I need to check?".

    Ranks recent INBOX threads (latest message each) by a blend of signals:
    Reply Zero NEEDS_REPLY, unread, provider importance=high, starred, and a
    human sender (Conversation / Support — HUMAN_SENDER_CATEGORIES_LOWER).
    Bulk/automated senders (Newsletter / Marketing / Cold Email / Notification)
    are excluded so the list stays high-signal. Returns one row per thread with
    the reason it ranked, newest-first within score."""
    # A direct call that leaves offset out holds the Query default (an object).
    offset = offset if isinstance(offset, int) else 0
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous", level="read")
        rows = (await db.execute(text(
            """WITH latest AS (
                 SELECT DISTINCT ON (em.thread_id)
                        em.id, em.thread_id, em.subject, em.from_address,
                        em.received_at, em.is_read, em.importance, em.is_starred,
                        ts.status AS reply_status, se.category AS sender_category
                 FROM email_messages em
                 LEFT JOIN email_thread_status ts
                   ON ts.account_id = em.account_id
                   AND ts.thread_id = em.thread_id
                 LEFT JOIN email_senders se
                   ON se.account_id = em.account_id
                   AND LOWER(se.email) = LOWER(em.from_address->>'email')
                 WHERE em.account_id = :aid
                   AND LOWER(em.folder) = 'inbox'
                   AND em.received_at > now() - make_interval(days => :days)
                   AND COALESCE(LOWER(se.category), '') NOT IN
                       ('newsletter', 'marketing', 'cold email', 'notification')
                 -- The id chooses one message when two share the instant.
                 ORDER BY em.thread_id, em.received_at DESC NULLS LAST, em.id DESC
               )
               SELECT *, (
                   (CASE WHEN reply_status = 'NEEDS_REPLY' THEN 100 ELSE 0 END)
                 + (CASE WHEN is_read THEN 0 ELSE 40 END)
                 + (CASE LOWER(COALESCE(importance, 'normal'))
                        WHEN 'high' THEN 30 ELSE 0 END)
                 + (CASE WHEN is_starred THEN 20 ELSE 0 END)
                 -- Bound, not inlined: the value is produced in senders.py and
                 -- consumed here, so a rename that reached only one side would
                 -- silently drop the boost instead of failing.
                 + (CASE WHEN LOWER(COALESCE(sender_category, ''))
                         = ANY(:human_cats) THEN 15 ELSE 0 END)
               ) AS score
               FROM latest
               -- The id breaks a tie, so a bigger LIMIT begins with the
               -- smaller one (the chat pages by a bigger LIMIT).
               ORDER BY score DESC, received_at DESC NULLS LAST, id DESC
               LIMIT :limit OFFSET :offset"""
        ), {"aid": account_id, "days": days, "limit": limit, "offset": offset,
            "human_cats": HUMAN_SENDER_CATEGORIES_LOWER})).fetchall()

        out = []
        for r in rows:
            frm = r.from_address if isinstance(r.from_address, dict) \
                else json.loads(r.from_address or "{}")
            reasons = []
            if r.reply_status == "NEEDS_REPLY":
                reasons.append("needs reply")
            if not r.is_read:
                reasons.append("unread")
            if (r.importance or "").lower() == "high":
                reasons.append("high importance")
            if r.is_starred:
                reasons.append("starred")
            if (r.sender_category or "").lower() in HUMAN_SENDER_CATEGORIES_LOWER:
                reasons.append(f"{r.sender_category.lower()} sender")
            out.append({
                "message_id": str(r.id), "thread_id": r.thread_id,
                "subject": r.subject or "(no subject)",
                "from": frm.get("name") or frm.get("email", ""),
                "from_email": frm.get("email", ""),
                "received_at": r.received_at.isoformat() if r.received_at else None,
                "is_read": r.is_read,
                "reply_status": r.reply_status,
                "sender_category": r.sender_category,
                "score": int(r.score or 0),
                "reason": ", ".join(reasons) or "recent",
            })
        return {"emails": out, "count": len(out), "days": days}


async def _insert_attachments(db: Any, message_id: str, attachments: Any) -> None:
    """Store the attachment metadata of one fetched message. A repeat is a no-op.

    Task 5779: the one upsert of ``email_ingestion.persist`` keys on the part
    of the mail, so a Gmail re-fetch with a new ``attachmentId`` keeps ONE row
    and refreshes its download handle."""
    for att in attachments:
        await db.execute(
            text(ATTACHMENT_UPSERT_BY_ID),
            {"message_id": message_id, **attachment_params(att)},
        )


async def _rekey(db: Any, message_id: str, old: str, new: str) -> None:
    """Store the new provider id of a re-keyed mail (Outlook /move).

    The push runs after the local write committed (2026-10-28), so another
    writer can change the row first. The write runs only while the row still
    holds ``old``. It runs in a savepoint: a sweep that stored ``new`` first
    makes the unique key refuse it, and the rest of the block, a rotated
    token too, still commits.
    """
    try:
        async with _savepoint(db):
            res = await db.execute(
                text(
                    """UPDATE email_messages
                       SET provider_message_id = :pid, updated_at = now()
                       WHERE id = :id AND provider_message_id = :old"""
                ),
                {"pid": new, "id": message_id, "old": old},
            )
    except Exception as exc:  # noqa: BLE001
        _log.warning("email.rekey_skipped", message_id=message_id,
                     reason=type(exc).__name__)
        return
    if getattr(res, "rowcount", 1) == 0:
        _log.warning("email.rekey_skipped", message_id=message_id,
                     reason="row_changed")


async def _hydrate_attachments(
    message_id: str, user_email: str
) -> tuple[list[AttachmentModel], bool]:
    """Fetch a message from its provider and persist its attachment metadata,
    then return it.

    Attachment rows are only ever created on demand. The body-hydration path
    below stores them too, but it runs only when the body is missing — so a
    message whose body arrived via sync (or was hydrated before attachment
    support shipped) would never get its attachments stored. This closes that
    gap: when a message advertises attachments but none are stored, fetch and
    store them regardless of the body state.

    Returns ``(files, ok)``. ``ok`` is False only when the provider call
    failed (an expired token, a rate limit), so the reader can say so. An
    empty list with ``ok`` True is a mail whose parts are all inline pictures.

    ⚠️ No session is open across the provider call (2026-10-28). Block A
    builds the provider and closes. Block B writes the rows after the fetch.
    """
    try:
        async with _tenant_session() as db:
            provider, provider_msg_id, account_id, store = await _provider_for_message(
                db, message_id, user_email
            )
            stored = await _stored_mail(db, provider, message_id)
        if not await provider.authenticate():
            return [], False
        full = await read_stored_mail(provider, provider_msg_id, stored)
        async with _tenant_session() as db:
            if await still_the_mail(db, message_id, stored):
                await _insert_attachments(db, message_id, full.attachments)
            await _persist_rotated_creds(db, store, account_id, provider)
            return await _fetch_attachments(db, message_id), True
    except Exception as exc:  # noqa: BLE001
        _log.warning(
            "get_message.attach_hydrate_failed",
            message_id=message_id, error=str(exc)[:200],
        )
        return [], False


class MessageSummariesRequest(BaseModel):
    ids: list[str]


def summary_ids(raw: list[str] | None) -> list[str]:
    """The valid message ids of a summaries request, canonical, in order.

    A client may send ``id=<uuid>``, the label that the list tools print, so
    the label drops first. An id that is not a UUID drops out. One bad id
    must never fail the batch: asyncpg raised ``DataError`` for it, and the
    route answered 500 for every row (task 3863).
    """
    out: list[str] = []
    for item in raw or []:
        try:
            out.append(str(uuid.UUID(strip_id_label(item))))
        except ValueError:
            continue
    return out


def _summary_extra(row: Any) -> dict[str, Any]:
    """The mailbox, the folder, the To addresses and the snippet of one
    summaries row (task 3977). A row without a column gives an empty value."""
    to = getattr(row, "to_addresses", None)
    if isinstance(to, str):
        try:
            to = json.loads(to or "[]")
        except ValueError:
            to = []
    account = getattr(row, "account_id", None)
    return {
        "account_id": str(account) if account else None,
        "folder": getattr(row, "folder", None),
        "to_addresses": to if isinstance(to, list) else [],
        "snippet": getattr(row, "snippet", None) or "",
    }


@router.post("/messages/summaries")
async def message_summaries(
    req: MessageSummariesRequest,
    user: UserContext = Depends(get_current_user),
):
    """Resolve a batch of message ids to lightweight row metadata (sender,
    subject, date, thread) in ONE query — no bodies, no read-state mutation.

    Powers the assistant's categorized email board (``present_email_groups``):
    the agent supplies the ids it grouped and we hydrate each row's label
    server-side, so the card is self-contained regardless of which list tool
    (or none) surfaced the id. Owner-scoped; unknown/foreign ids are omitted.
    Order follows the input ``ids`` so the agent's grouping is preserved."""
    ids = summary_ids(req.ids)
    if not ids:
        return {"summaries": []}
    async with _tenant_session() as db:
        rows = (await db.execute(
            text(
                """SELECT em.id, em.thread_id, em.subject, em.from_address,
                          em.received_at, em.is_read, em.has_attachments,
                          em.account_id, em.folder, em.to_addresses, em.snippet
                   FROM email_messages em
                   JOIN email_accounts ea ON em.account_id = ea.id
                   WHERE """
                + mailbox_predicate("ea", uid="user_id", level="read")
                + " AND em.id = ANY(:ids)"
            ),
            {"user_id": user.email or "anonymous", "ids": ids},
        )).fetchall()
        by_id: dict[str, dict[str, Any]] = {}
        for r in rows:
            frm = r.from_address if isinstance(r.from_address, dict) \
                else json.loads(r.from_address or "{}")
            by_id[str(r.id)] = {
                "id": str(r.id),
                "thread_id": r.thread_id,
                "subject": r.subject or "(no subject)",
                "from": frm.get("name") or frm.get("email") or "(unknown sender)",
                "from_email": frm.get("email", ""),
                "received_at": r.received_at.isoformat() if r.received_at else None,
                "is_read": r.is_read,
                "has_attachments": r.has_attachments,
                # Task 3977 (§18.13): the chat trash tells a draft from a
                # mail, and matches drafts, with no read of each message.
                **_summary_extra(r),
            }
        # Preserve caller order (and drop ids the user doesn't own).
        summaries = [by_id[i] for i in ids if i in by_id]
        return {"summaries": summaries}


async def _hydrate_opened_body(
    msg: EmailMessageModel, row: Any, built: tuple[Any, str, str, Any],
    message_id: str, store_body: bool, org_id: Any,
    stored: StoredMail | None = None, *, live_draft: bool = False,
    text_from_html: bool = False,
) -> None:
    """Fetch the body of an opened mail that synced headers only, and store it.

    ⚠️ No session is open across the provider call (2026-10-28). Block B
    opens after the fetch. It writes the body, the attachment rows and a
    token that the provider rotated. A failure is logged, and the open
    answers with what it has.

    🔴 Task 6066: an IMAP UID can name another mail. With no proof the open
    stores nothing, and ``body_notice`` tells the member what happened.

    Task 6224 PR 2 (``draft_body.py``). ``live_draft`` is the read of a draft
    that may hold a stored body. It reads the body alone, and it writes no
    ``has_attachments`` and no file row, because ``get_message_body`` reads no
    files. ``text_from_html`` makes the text from the HTML for a hot row too.
    """
    provider, provider_msg_id, account_id, store = built
    try:
        if not await provider.authenticate():
            return
        full = await read_stored_mail(provider, provider_msg_id, stored,
                                      body_only=live_draft)
    except HTTPException:
        raise
    except ProviderFileRefused as exc:
        _log.warning("get_message.hydrate_refused", message_id=message_id, reason=exc.code)
        msg.body_notice, msg.body_retry = exc.reason, exc.status == 503
        return
    except Exception as exc:  # noqa: BLE001
        _log.warning("get_message.hydrate_failed", message_id=message_id, error=str(exc)[:200])
        return
    body_text = _truncate_body(full.body_text or "", MAX_BODY_TEXT_BYTES)
    body_html = (
        _truncate_body(full.body_html, MAX_BODY_HTML_BYTES)
        if full.body_html else None
    )
    # 🔴 No cold HTML (WS-17 EM-S3, §14.4.3 item 3). With
    # `html_tier.hot_only()` true, a cold row stores its text
    # only. The answer below still carries the HTML, and the
    # cache of the HTML route keeps it for the next open.
    # An HTML-only mail gets a text made from its HTML first,
    # as the upsert does. Else the row stays empty, and each
    # open fetches it again (fix round 1).
    cold = html_tier.drops_html(row.received_at)
    if (cold or text_from_html) and full.body_html and not body_text.strip():
        # Task 6457: the text of a draft goes on a card and into a send, so it
        # holds no CSS of Outlook and no spacing that a card refuses. Dark
        # behind EMAIL_DRAFT_STALE_BODY_ORGS too: only a send with that flag
        # finds a signature in this spacing.
        if live_draft and draft_stale_body_on(org_id):
            body_text = live_html_text(full.body_html)
        else:
            body_text = _html_to_text(full.body_html)
        body_text = _truncate_body(body_text, MAX_BODY_TEXT_BYTES)
    try:
        async with _tenant_session() as db:
            same = await still_the_mail(db, message_id, stored)
            if store_body and same and live_draft:
                # The body alone: the files and the flag stay as they are.
                # Only over the body that the open read (review round 1): a
                # save of the draft meanwhile wrote a newer body, and this
                # read of the provider is older than that save.
                await db.execute(
                    text(
                        f"""UPDATE email_messages
                           SET body_text = :bt, {html_tier.COLD_SAFE_HTML_SET},
                               updated_at = now()
                           WHERE id = :id
                             AND COALESCE(body_text, '') = :seen"""
                    ),
                    {
                        "id": message_id,
                        "bt": strip_nul(body_text),
                        "bh": strip_nul(body_html),
                        "html_cold_before": html_tier.cold_before(),
                        "seen": getattr(row, "body_text", None) or "",
                    },
                )
            elif store_body and same:
                await db.execute(
                    text(
                        f"""UPDATE email_messages
                           SET body_text = :bt, {html_tier.COLD_SAFE_HTML_SET},
                               has_attachments = :ha, updated_at = now()
                           WHERE id = :id"""
                    ),
                    {
                        "id": message_id,
                        "bt": strip_nul(body_text),
                        "bh": strip_nul(body_html),
                        "html_cold_before": html_tier.cold_before(),
                        "ha": full.has_attachments,
                    },
                )
            elif same:
                _log.info("get_message.body_not_stored_at_limit",
                          message_id=message_id)
            # Persist attachment metadata fetched with the full message.
            if same and not live_draft:
                await _insert_attachments(db, message_id, full.attachments)
            await _persist_rotated_creds(db, store, account_id, provider)
        if cold and same:
            await _remember_html(org_id, row.id, body_html)
    except Exception as exc:  # noqa: BLE001
        _log.warning("get_message.hydrate_failed", message_id=message_id, error=str(exc)[:200])
    msg.body_text = body_text
    msg.body_html = body_html
    if not live_draft:
        msg.has_attachments = full.has_attachments
    # The answer now holds the HTML, so it is not remote
    # (EM-S1 fix round 1). `_row_to_message` read the row
    # before the fetch. Under EM-S3 a cold row stores no HTML,
    # and this answer still carries the HTML that it fetched.
    msg.html_remote = _html_remote(msg.body_html, row.received_at)


class _SkipDraftRead(Exception):
    """A draft with a stored body in a mailbox whose reads are checked (IMAP).
    The open keeps the stored body (task 6224 PR 2)."""


async def _open_provider(
    db: Any, message_id: str, owner: str, *, empty: bool, draft_read: bool,
) -> tuple[tuple[Any, str, str, Any] | None, StoredMail | None, bool]:
    """The provider of an open that reads the body: ``(built, stored,
    live_draft)``, or ``(None, None, False)`` when the open keeps the stored
    body. The build makes no network call.

    *empty* is a row with no body. *draft_read* is a draft that the open reads
    live (task 6224 PR 2). A lookup refusal re-raises only for an empty row
    (review round 1): the lookup checks the ``manage`` level, and a member with
    a ``read`` grant on a shared mailbox must still open a draft with a body.
    """
    try:
        found = await _provider_for_message(db, message_id, owner)
        if not empty and reads_check_stored_mail(found[0]):
            raise _SkipDraftRead
        stored = await _stored_mail(db, found[0], message_id)
        return found, stored, draft_read
    except HTTPException:
        if empty:
            raise
    except _SkipDraftRead:
        pass
    except Exception as exc:  # noqa: BLE001
        _log.warning("get_message.hydrate_failed", message_id=message_id, error=str(exc)[:200])
    return None, None, False


@router.get("/messages/{message_id}", response_model=EmailMessageModel)
async def get_message(
    message_id: str,
    user: UserContext = Depends(get_current_user),
    mark_read: bool = Query(
        True,
        description="False reads the mail with no change to its read state. "
                    "A background read (WS-48 N2, narrow_and_read) is not the "
                    "member opening the mail."),
    trim: bool = Query(
        False,
        description="True cuts the quoted thread, the signature and a legal "
                    "footer from body_text, for a model to read "
                    "(quoting.strip_for_reading). The store keeps the whole "
                    "body."),
):
    """Get full email detail.

    An open marks the mail read. ``mark_read=false`` leaves ``is_read`` as it
    is (WS-48 N2). It changes nothing else: the owner scope, the body
    hydration and the response are the same. The default keeps the app's
    behaviour. ``is not False`` holds that default for a direct Python call,
    where the ``Query`` default does not resolve.
    """
    owner = user.email or "anonymous"
    built: tuple[Any, str, str, Any] | None = None
    stored: StoredMail | None = None
    # Task 6224 PR 2: dark behind EMAIL_DRAFT_LIVE_BODY_ORGS (draft_body.py).
    draft_fix = draft_live_body_on(user.organization_id)
    live_draft = False
    # Block A: the owner read and the mark-read. It commits BEFORE any
    # provider call (2026-10-28). Held across a Graph fetch, its row lock
    # made each other write of this mail wait, up to the statement timeout,
    # and the fetch held one pooled connection of the gateway.
    async with _tenant_session() as db:
        result = await db.execute(
            text(
                """SELECT em.id, em.provider_message_id, em.thread_id,
                          em.account_id, em.folder, em.labels,
                          em.from_address, em.to_addresses,
                          em.cc_addresses, em.bcc_addresses,
                          em.subject, em.body_text, em.body_html,
                          em.snippet, em.has_attachments,
                          em.is_read, em.is_starred, em.is_flagged,
                          em.importance, em.categories,
                          em.received_at, em.synced_at, em.snoozed_until,
                          ea.stored_bytes
                   FROM email_messages em
                   JOIN email_accounts ea ON em.account_id = ea.id
                   WHERE em.id = :message_id AND """
                + mailbox_predicate("ea", uid="user_id", level="read")
            ),
            {"message_id": message_id, "user_id": owner},
        )
        row = result.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Message not found")
        # At the storage limit, an open shows the body and stores nothing
        # (WS-17 EM-T6c, owner answer Q4). A reopen loads it live again.
        store_body = not ingest_storage.at_limit(getattr(row, "stored_bytes", None))

        # Mark as read, unless the caller asked for a read with no effect.
        if mark_read is not False:
            await db.execute(
                text(
                    """UPDATE email_messages SET is_read = true, updated_at = now()
                       WHERE id = :id AND is_read = false"""
                ),
                {"id": message_id},
            )

        msg = _row_to_message(row)

        # ── Lazy body hydration ──
        # Some providers (notably Outlook/Graph) sync message *headers* only, so
        # the stored body is empty.  When the user opens such a message, fetch the
        # full body from the provider once and persist it so subsequent opens are
        # instant. The build reads the credentials and makes no network call.
        empty = not msg.body_text and not msg.body_html
        # A draft is read live at each open: a stored draft body goes stale
        # (draft_body.py). Not for IMAP, whose read of a UID is checked.
        draft_read = draft_fix and is_draft(row.folder)
        if empty or draft_read:
            built, stored, live_draft = await _open_provider(
                db, message_id, owner, empty=empty, draft_read=draft_read)

    if built is not None:
        await _hydrate_opened_body(msg, row, built, message_id, store_body,
                                   user.organization_id, stored,
                                   live_draft=live_draft, text_from_html=draft_fix)

    if msg.has_attachments:
        async with _tenant_session() as db:
            msg.attachments = await _fetch_attachments(db, message_id)
        # Body came from sync (so the hydration block above didn't run) but
        # the attachments were never stored — fetch + store them now.
        # A refused mail was searched for already (task 6066).
        if msg.body_notice and not msg.attachments:
            msg.attachments_status = "failed"
        elif not msg.attachments:
            msg.attachments, ok = await _hydrate_attachments(message_id, owner)
            if not ok:
                msg.attachments_status = "failed"
    # After the hydration and its write, so the store keeps the whole
    # body (WS-17, 2026-10-09). `is True`, as `mark_read` above, holds the
    # default for a direct Python call.
    if trim is True and msg.body_text:
        trimmed = strip_for_reading(msg.body_text)
        if trimmed != msg.body_text:
            msg.body_text = trimmed
            msg.body_trimmed = True
    return msg


def _move_target(name: str | None) -> str | None:
    """The name of a PATCH move, stripped ONCE (EM-G3b review round 1).

    The route gives this one string to ``_folder_for_move`` and to the
    provider, so the row and the push read the same name. A name that is
    empty after the strip answers 400 before any read or write, for every
    provider. Without it, ``canonical_folder`` read ``""`` as ``inbox``, and
    Gmail stored ``archive`` for ``"   "`` while its push went to the Inbox.
    ``None`` means that the update holds no move.
    """
    if name is None:
        return None
    target = name.strip()
    if not target:
        raise HTTPException(status_code=400, detail="A move needs a folder name")
    return target


async def _folder_for_move(
    db: Any, message_id: str, owner: str, name: str | None,
) -> tuple[str | None, tuple[Any, str, str, Any] | None]:
    """The folder that a PATCH move stores, and the provider that decides it.

    WS-17 EM-G3b item 8 (``email_app_master_plan.md`` §12.3.4, E-M8). The
    route builds the provider BEFORE it writes the folder, and
    ``_provider_for_message`` makes no network call. Gmail files a user
    label as ``archive``. A provider that refuses the move (Gmail: sent,
    drafts or a system label) gets a 400, and the route writes nothing.
    With no folder in the update, there is no move, and the answer is
    ``(None, None)``. ``name`` is the stripped name of ``_move_target``.

    A provider that fails to build keeps the push best-effort. The row then
    stores ``canonical_folder(name)``, and the push builds it again and logs
    the failure.
    """
    if name is None:
        return None, None
    built: tuple[Any, str, str, Any] | None = None
    try:
        built = await _provider_for_message(db, message_id, owner)
    except Exception:  # the push of the route builds it again and logs it
        built = None
    folder = local_folder_after_move(built[0] if built else None, name)
    if folder is None:
        raise HTTPException(
            status_code=400,
            detail=f"This mailbox cannot move a message to {name!r}",
        )
    return folder, built


@router.patch("/messages/{message_id}", response_model=EmailMessageModel)
async def update_message(
    message_id: str,
    updates: MessageUpdateModel,
    user: UserContext = Depends(get_current_user),
):
    """Update email properties (read, starred, flagged, folder, labels)."""
    # "Uncategorized" is a state (no known label), never a label — drop it here
    # so neither the local mirror below nor the provider set_labels can create
    # it as a real category (see core.RESERVED_INDICATORS).
    if updates.add_labels:
        updates.add_labels = [
            name for name in updates.add_labels
            if name.strip().lower() not in RESERVED_INDICATORS
        ]
    # One stripped name for the row and the push. A blank name is a 400
    # before any read or write (EM-G3b review round 1).
    target = _move_target(updates.folder)
    async with _tenant_session() as db:
        # Verify ownership
        result = await db.execute(
            text(
                """SELECT em.id, em.account_id FROM email_messages em
                   JOIN email_accounts ea ON em.account_id = ea.id
                   WHERE em.id = :id AND """
                + mailbox_predicate("ea", uid="user_id", level="send")
            ),
            {"id": message_id, "user_id": user.email or "anonymous"},
        )
        owned = result.fetchone()
        if not owned:
            raise HTTPException(status_code=404, detail="Message not found")
        acted_mailbox = str(getattr(owned, "account_id", "") or "") or None

        # A move asks the provider for its folder BEFORE any write, so a
        # refused move answers 400 and writes nothing (EM-G3b item 8).
        folder, built = await _folder_for_move(
            db, message_id, user.email or "anonymous", target)

        set_clauses = ["updated_at = now()"]
        params: dict[str, Any] = {"id": message_id}

        if updates.is_read is not None:
            set_clauses.append("is_read = :is_read")
            params["is_read"] = updates.is_read
        if updates.is_starred is not None:
            set_clauses.append("is_starred = :is_starred")
            params["is_starred"] = updates.is_starred
        if updates.is_flagged is not None:
            set_clauses.append("is_flagged = :is_flagged")
            params["is_flagged"] = updates.is_flagged
        if target is not None:
            set_clauses.append("folder = :folder")
            params["folder"] = folder

        await db.execute(
            text(
                f"""UPDATE email_messages
                    SET {', '.join(set_clauses)}
                    WHERE id = :id"""
            ),
            params,
        )

        # Apply label add/remove locally — the categories column drives the
        # label chips shown in the UI.
        if updates.add_labels or updates.remove_labels:
            cat_res = await db.execute(
                text("SELECT categories FROM email_messages WHERE id = :id"),
                {"id": message_id},
            )
            crow = cat_res.fetchone()
            cats = list(crow.categories or []) if crow else []
            for name in updates.add_labels or []:
                if name not in cats:
                    cats.append(name)
            for name in updates.remove_labels or []:
                if name in cats:
                    cats.remove(name)
            await db.execute(
                text(
                    """UPDATE email_messages SET categories = :cats,
                       updated_at = now() WHERE id = :id"""
                ),
                {"id": message_id, "cats": cats},
            )

        # WS-PZ MM-1: the member's own moves, in the act record. An archive and
        # each added label are acts. A label name is a short word, never mail
        # text. Dark behind MEMBER_ACTIONS_ORGS, and never a failure of the
        # update (acb_common.member_actions.record_act).
        # The test reads the NAME the member sent. The stored folder of a Gmail
        # move to a user label is also "archive" (O-GM-1), so it cannot tell.
        acted_features: dict[str, Any] | None = None
        if (target is not None and canonical_folder(target) == "archive") or updates.add_labels:
            acted_features = await act_features.of_message(db, member_actions.org_of(user), message_id)
        if target is not None and canonical_folder(target) == "archive":
            await member_actions.record_act(
                db, org=member_actions.org_of(user), member=user.email or "",
                app="email", act="archive", via="app", item_kind="email",
                item_id=message_id, mailbox_id=acted_mailbox, features=acted_features)
        for name in (updates.add_labels or [])[:5]:
            await member_actions.record_act(
                db, org=member_actions.org_of(user), member=user.email or "",
                app="email", act="label", via="app", item_kind="email",
                item_id=message_id, mailbox_id=acted_mailbox,
                features={**(acted_features or {}), "triage_label": name})

        # The provider for the push. The build makes no network call. A failed
        # build keeps the push best-effort, as a failed push does.
        push_error: Exception | None = None
        if built is None:
            try:
                built = await _provider_for_message(
                    db, message_id, user.email or "anonymous"
                )
            except Exception as exc:  # noqa: BLE001
                push_error = exc

    # ── Two-way sync: push the change to the provider (best-effort) ──
    # The local change committed with the block above, BEFORE the push
    # (2026-10-28). No session is open across the provider calls. If the
    # provider write fails we keep the local state and log, rather than
    # failing the user's action.
    if built is not None:
        provider, provider_msg_id, account_id, store = built
        new_pid: str | None = None
        try:
            if await provider.authenticate():
                if (
                    updates.is_read is not None
                    or updates.is_starred is not None
                    or updates.is_flagged is not None
                ):
                    await provider.apply_flags(
                        provider_msg_id,
                        is_read=updates.is_read,
                        is_starred=updates.is_starred,
                        is_flagged=updates.is_flagged,
                    )
                if target is not None:
                    # The name keeps its case, so a new label or Outlook
                    # folder reads as the member wrote it (EM-G3b item 9).
                    # It is the string that the helper read (review round 1).
                    moved = await provider.move_to_folder(
                        provider_msg_id, target
                    )
                    # Outlook /move re-keys the message — persist the new id so
                    # later actions don't hit a stale (404) provider id, and use
                    # it for the set_labels call below.
                    if moved and moved != provider_msg_id:
                        new_pid = provider_msg_id = moved
                if updates.add_labels or updates.remove_labels:
                    await provider.set_labels(
                        provider_msg_id,
                        add=updates.add_labels or [],
                        remove=updates.remove_labels or [],
                    )
        except Exception as exc:  # noqa: BLE001
            push_error = exc
        # The second block: the new id of a re-keyed mail, and a rotated token.
        if new_pid or provider.credentials_dirty():
            try:
                async with _tenant_session() as db:
                    if new_pid:
                        await _rekey(db, message_id, built[1], new_pid)
                    await _persist_rotated_creds(db, store, account_id, provider)
            except Exception as exc:  # noqa: BLE001
                push_error = push_error or exc
    if push_error is not None:
        # Best-effort: the local change committed above, so a provider
        # failure (incl. an HTTPException from the provider lookup/write) must
        # NOT fail the user's action — just log it.
        _log.warning(
            "update_message.provider_sync_failed",
            message_id=message_id, error=str(push_error)[:200],
        )

    # Return updated message. It runs after the local write committed. Inside
    # that block its mark-read waited on the block's own row lock, until the
    # statement timeout (production, 2026-10-28). It reads with no mark-read:
    # after the commit, a mark-read would undo a "Mark as unread", and a star
    # or a move of an unread mail would mark it read with no push.
    return await get_message(message_id, user, mark_read=False)


class SnoozeRequest(BaseModel):
    # ISO timestamp to sleep until; null clears the snooze (bring it back now).
    until: str | None = None


@router.post("/messages/{message_id}/snooze")
async def snooze_message(
    message_id: str,
    req: SnoozeRequest,
    user: UserContext = Depends(get_current_user),
):
    """Snooze (or, with until=null, un-snooze) a conversation.

    Snooze is inbox triage, applied to the whole conversation: every message in
    the thread is stamped so it leaves and returns together (a lone message with
    no thread is stamped on its own). It's app-local — there is no provider
    concept of snooze — so nothing is pushed upstream. The conversation reappears
    on its own once the time passes (query-time wake; no scheduler)."""
    async with _tenant_session() as db:
        row = (await db.execute(text(
            """SELECT em.account_id, em.thread_id
               FROM email_messages em
               JOIN email_accounts ea ON em.account_id = ea.id
               WHERE em.id = :id AND """
            + mailbox_predicate("ea", uid="uid", level="send")
        ), {"id": message_id, "uid": user.email or "anonymous"})).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Message not found")

        until = _parse_dt(req.until) if req.until else None
        params: dict[str, Any] = {"until": until, "acc": str(row.account_id)}
        if row.thread_id:
            scope = "thread_id = :tid"
            params["tid"] = row.thread_id
        else:
            scope = "id = :mid"
            params["mid"] = message_id
        res = await db.execute(text(
            f"""UPDATE email_messages SET snoozed_until = :until, updated_at = now()
                WHERE account_id = :acc AND {scope}"""
        ), params)
        if until is not None:  # WS-PZ MM-1: a snooze is an act, an un-snooze is not
            await member_actions.record_act(
                db, org=member_actions.org_of(user), member=user.email or "",
                app="email", act="snooze", via="app", item_kind="email",
                item_id=message_id, mailbox_id=str(row.account_id),
                features=await act_features.of_message(db, member_actions.org_of(user), message_id))
        return {
            "ok": True,
            "message_id": message_id,
            "thread_id": row.thread_id,
            "snoozed_until": until.isoformat() if until else None,
            "affected": res.rowcount,
        }


#: The values of ``provider`` in the answer of ``DELETE ...?report=true``
#: (task 3977, ``email_app_master_plan.md`` §18.13).
TRASH_CONFIRMED = "confirmed"
TRASH_NOT_CONFIRMED = "not_confirmed"


@router.delete("/messages/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_message(
    message_id: str,
    user: UserContext = Depends(get_current_user),
    report: bool = False,
):
    """Move email to trash (locally and on the provider).

    The answer is 204 with no body, as before. Task 3977 (§18.13): with
    ``?report=true`` the answer is 200 and says what the provider did.
    ``provider`` is ``confirmed`` only when the provider accepted the trash.
    It is ``not_confirmed`` when no provider loads, when it does not
    authenticate, or when its trash raises. The local row then reads Trash,
    and the next sync can bring the message back. ``reason`` is one fixed
    word, and never the text of an error."""
    async with _tenant_session() as db:
        # Task 4100 (review P2): read the stored Message-ID BEFORE the UPDATE
        # below writes ``trash``, so the folder gate of the read still sees a
        # Drafts or Sent row. It is used only for an IMAP trash.
        pre_mid = await _stored_message_id_before_trash(db, message_id)
        result = await db.execute(
            text(
                """UPDATE email_messages SET folder = 'trash', updated_at = now()
                   WHERE id = :id
                   AND account_id IN (
                       """
                + mailbox_ids_sql(uid="user_id", level="send")
                + """
                   )"""
            ),
            {"id": message_id, "user_id": user.email or "anonymous"},
        )
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Message not found")

        # The provider for the push. The build makes no network call.
        built: tuple[Any, str, str, Any] | None = None
        push_error: Exception | None = None
        stored_mid: str | None = None  # task 4095: the IMAP trash checks it
        try:
            built = await _provider_for_message(
                db, message_id, user.email or "anonymous"
            )
            stored_mid = pre_mid if trash_checks_message_id(built[0]) else None
        except Exception as exc:  # noqa: BLE001
            push_error = exc

    # ── Two-way sync: trash on the provider too (best-effort) ──
    # The local trash committed with the block above, BEFORE the push
    # (2026-10-28). No session is open across the provider call.
    confirmed = False
    reason = "no_provider" if built is None else "not_authenticated"
    discarded = False
    if built is not None:
        provider, provider_msg_id, account_id, store = built
        new_pid = None
        try:
            if await provider.authenticate():
                new_pid = await trash_checked(provider, provider_msg_id, stored_mid)
                confirmed = True
                discarded = provider_msg_id in getattr(provider, "discarded_drafts", ())
        except Exception as exc:  # noqa: BLE001
            push_error = exc
            reason = "provider_error"
        rekeyed = bool(new_pid) and new_pid != provider_msg_id
        if discarded or rekeyed or provider.credentials_dirty():
            try:
                async with _tenant_session() as db:
                    if discarded:
                        # Gmail discards a draft for good (``drafts.delete``), so
                        # no copy stays in Trash here either (WS-17 EM-G3a, E-A5).
                        await db.execute(
                            text("DELETE FROM email_messages WHERE id = :id"),
                            {"id": message_id},
                        )
                    # Outlook trash = /move to Deleted Items, which re-keys the
                    # message; persist the new id so it stays addressable.
                    elif rekeyed:
                        await _rekey(db, message_id, provider_msg_id, new_pid)
                    await _persist_rotated_creds(db, store, account_id, provider)
            except Exception as exc:  # noqa: BLE001
                push_error = push_error or exc
    if push_error is not None:
        # Best-effort: local trash already committed; never fail the user's
        # action on a provider error (incl. provider-raised HTTPException).
        _log.warning(
            "delete_message.provider_sync_failed",
            message_id=message_id, error=str(push_error)[:200],
        )
    if not report:
        return None
    # A failure AFTER the provider accepted (the local re-key or the saved
    # tokens) does not undo the trash, so it stays confirmed.
    return JSONResponse({
        "id": message_id,
        "provider": TRASH_CONFIRMED if confirmed else TRASH_NOT_CONFIRMED,
        "reason": "" if confirmed else reason,
        "discarded": discarded,
    })


@router.get("/messages/{message_id}/full-body")
async def get_full_body(
    message_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Fetch the full, untruncated email body from the provider.

    Use this when body_truncated is true on a message — the stored body
    was capped to stay within storage limits.  This endpoint reaches out
    to Gmail/Microsoft/IMAP live to retrieve the complete message body.

    No session is open across the provider call, as in the HTML route
    below. Block A reads the row and closes. The fetch runs with no
    connection held, so a throttled fetch that waits holds no slot of the
    pool. Block B opens only when the provider rotated its tokens.

    A provider failure maps through ``provider_errors``: a rate limit is 429
    with ``Retry-After``, a gone message is 404, a refused sign-in is 409.
    """
    mid = _canonical_uuid(message_id)
    if mid is None:
        raise HTTPException(status_code=404, detail="Message not found")
    # Block A: the owner read. The session opens OUTSIDE any try, so
    # `TenantUnbound` and a refused connect reach the handlers of main.py.
    async with _tenant_session() as db:
        row = (await db.execute(
            text(
                """SELECT em.provider_message_id, em.account_id,
                          p.provider, p.credentials_encrypted
                   FROM email_messages em
                   JOIN email_accounts p ON em.account_id = p.id
                   WHERE em.id = :mid AND """
                + mailbox_predicate("p", uid="user_id", level="read")
            ),
            {"mid": mid, "user_id": user.email or "anonymous"},
        )).fetchone()
        stored = await _stored_mail(db, row.provider, mid) if row else None
    if not row:
        raise HTTPException(status_code=404, detail="Message not found")

    creds, store = _decrypt_credentials(row.credentials_encrypted)
    provider = _instantiate_provider(row.provider, creds)
    account_id = str(row.account_id)
    fetch_error: Exception | None = None
    msg: Any = None
    try:
        if not await provider.authenticate():
            raise sign_in_unchecked()
        # No session is open here, so a short 429 may wait and retry once
        # (Outlook ``_graph_read``). A caller that holds a session never
        # sets this (H-352).
        if hasattr(provider, "read_retry_429"):
            provider.read_retry_429 = True
        msg = await read_stored_mail(provider, row.provider_message_id, stored)
    except HTTPException:
        raise
    except Exception as exc:  # mapped below, after the token write
        fetch_error = exc
    finally:
        # Block B: keep a token that the provider rotated, also after a
        # failed fetch (EM-T4c). A 401 on the fetch refreshes the token.
        if provider.credentials_dirty():
            try:
                async with _tenant_session() as db:
                    await _persist_rotated_creds(db, store, account_id, provider)
            except Exception as exc:  # never fail the read on it
                _log.warning("full_body.creds_persist_failed",
                             message_id=mid, error=type(exc).__name__)
    if fetch_error is not None:
        raise provider_http_error(
            fetch_error, route="get_full_body", message_id=mid,
            account_id=account_id)
    return {
        "message_id": message_id,
        "body_text": msg.body_text,
        "body_html": msg.body_html,
        "subject": msg.subject,
        "from": (
            f"{msg.from_address.name} <{msg.from_address.email}>"
            if msg.from_address else ""
        ),
    }


# ── The HTML of a message, from the provider (WS-17 EM-S1) ──────────────────

#: The namespace of the HTML cache in tenant Redis. The key holds the id of
#: the ROW, never the path text, so two spellings of one id share one entry.
HTML_CACHE_NAMESPACE = "email-html"
#: How long a cached answer lives: the TTL of the file cache (1 hour), because
#: the route keeps the order of the owned file fetch (§14.4.2).
HTML_CACHE_TTL_SECS = ATTACHMENT_CACHE_TTL_SECS
#: The wait that a refused prefetch asks for (§14.4.2 item 2).
PREFETCH_RETRY_AFTER_SECS = 30
#: The longest ``Retry-After`` of a provider 429 that the route passes on.
#: A longer or unreadable value gives the default of ``provider_errors``.
PROVIDER_RETRY_AFTER_MAX_SECS = RETRY_AFTER_MAX_SECS


class MessageHtmlModel(BaseModel):
    """The answer of ``GET /email/messages/{id}/html``.

    ``source`` says where the HTML came from: ``stored`` (the row holds it),
    ``cache`` (tenant Redis), ``provider`` (a live fetch) or ``none`` (the
    message has no HTML, and ``body_html`` is null).
    """

    message_id: str
    body_html: str | None = None
    source: Literal["stored", "cache", "provider", "none"]


def _html_key(row_id: Any) -> Any:
    """The cache key of one row. Call it inside ``organization_scope``."""
    return key(HTML_CACHE_NAMESPACE, str(row_id))


async def _cached_html(org_id: str | None, row_id: Any) -> tuple[bool, str | None]:
    """``(hit, body_html)`` from tenant Redis. A miss is ``(False, None)``.

    Only with an organization in the session, and only after the owner
    check. A cached ``none`` is a hit with ``None``. A Redis failure or a bad
    entry is a miss, so the route then asks the provider.
    """
    if not org_id:
        return False, None
    try:
        with organization_scope(org_id):
            raw = await get_tenant_redis().get(_html_key(row_id))
        if not raw:
            return False, None
        data = json.loads(raw)
        html = data.get("body_html")
        return True, (html if isinstance(html, str) and html else None)
    except Exception:  # the cache is best effort
        return False, None


async def _remember_html(org_id: str | None, row_id: Any, html: str | None) -> None:
    """Cache *html* for the row, ``None`` too. Best effort."""
    if not org_id:
        return
    try:
        # `ensure_ascii=False` keeps each non-ASCII letter as itself. The
        # default escape grows Cyrillic and CJK HTML 2 to 3 times.
        payload = json.dumps({"body_html": html}, ensure_ascii=False)
        with organization_scope(org_id):
            await get_tenant_redis().setex(
                _html_key(row_id), HTML_CACHE_TTL_SECS, payload,
            )
    except Exception:  # the cache is best effort
        pass


@router.get("/messages/{message_id}/html", response_model=MessageHtmlModel)
async def get_message_html(
    message_id: str,
    prefetch: bool = Query(False),
    user: UserContext = Depends(get_current_user),
) -> MessageHtmlModel:
    """The HTML of one message of the caller's own mail (WS-17 EM-S1).

    Spec: ``email_app_master_plan.md`` §14.4.2 items 1 and 2, and §14.6.1.
    The provider holds the HTML of a message older than the hot window, and
    the reading pane gets it here. The route keeps the order of the owned
    file fetch (``transport/attachments.py``):

    1. With the flag of ``html_tier.from_provider`` off, the answer is 404.
    2. With ``prefetch``, a database that refused a connect in the last
       15 seconds gives 503 with ``Retry-After``. An open is never refused.
    3. The owner read runs first. A message of another member is 404, before
       any cache read.
    4. A row that holds HTML answers it as ``stored``.
    5. Tenant Redis, keyed by the id of the ROW, inside
       ``organization_scope``.
    6. On a miss, the provider, with the member's own token. The HTML is cut
       at ``MAX_BODY_HTML_BYTES``, and the answer goes into the cache for one
       hour. A message with no HTML answers ``none``, and the cache keeps it.
    7. A provider 429 answers 503 with ``Retry-After``, and logs one
       ``email.html.provider_429`` line with the mailbox id and no mail text.

    ⚠️ **No session is open across the provider call.** Block A reads the
    row and the credentials, and closes. The provider authenticates and
    fetches with no session open. Block B opens only when the provider
    rotated its tokens, and writes them to ``email_accounts``.
    ⚠️ **No path writes ``email_messages``.** EM-S3 owns the writers.
    """
    if not html_tier.from_provider():
        raise HTTPException(status_code=404, detail="Not found")
    if prefetch and db_busy.recently_busy():
        raise HTTPException(
            status_code=503,
            detail="The database is busy. Try the prefetch again later.",
            headers={"Retry-After": str(PREFETCH_RETRY_AFTER_SECS)},
        )
    mid = _canonical_uuid(message_id)
    if mid is None:
        raise HTTPException(status_code=404, detail="Message not found")

    # Block A: the owner read. The session opens OUTSIDE any try, so
    # `TenantUnbound` and a refused connect reach the handlers of main.py.
    async with _tenant_session() as db:
        row = (await db.execute(
            text(
                """SELECT em.id, em.provider_message_id, em.account_id,
                          em.body_html, ea.provider, ea.credentials_encrypted
                   FROM email_messages em
                   JOIN email_accounts ea ON em.account_id = ea.id
                   WHERE em.id = :mid AND """
                + mailbox_predicate("ea", uid="user_id", level="read")
            ),
            {"mid": mid, "user_id": user.email or "anonymous"},
        )).fetchone()
        stored = (await _stored_mail(db, row.provider, mid)
                  if row is not None and not row.body_html else None)
    if row is None:
        raise HTTPException(status_code=404, detail="Message not found")
    row_id = str(row.id)
    if row.body_html:
        return MessageHtmlModel(message_id=row_id, body_html=row.body_html, source="stored")

    # Ownership confirmed. Only NOW is the cache safe to read.
    org_id = user.organization_id
    hit, cached = await _cached_html(org_id, row_id)
    if hit:
        return MessageHtmlModel(
            message_id=row_id, body_html=cached, source="cache" if cached else "none",
        )

    # The provider, with no session open, and the member's own token.
    creds, store = _decrypt_credentials(row.credentials_encrypted)
    provider = _instantiate_provider(row.provider, creds)
    account_id = str(row.account_id)
    fetch_error: Exception | None = None
    html: str | None = None
    try:
        if not await provider.authenticate():
            # The same answer as the full-body route: a False probe may be
            # a throttle or an outage, not a refused token.
            raise sign_in_unchecked()
        # The body only. `get_message` of Outlook expands each attachment,
        # and Graph then sends the bytes of each file (EM-S1 fix round 1).
        full = await read_stored_mail(
            provider, row.provider_message_id, stored, body_only=True)
        raw_html = getattr(full, "body_html", None) or ""
        html = _truncate_body(raw_html, MAX_BODY_HTML_BYTES) if raw_html.strip() else None
    except HTTPException:
        raise
    except Exception as exc:  # answered as 502 below
        fetch_error = exc
    finally:
        # Block B: keep a token that the provider rotated, also after a
        # failed fetch. It writes `email_accounts`, never `email_messages`.
        if provider.credentials_dirty():
            try:
                async with _tenant_session() as db:
                    await _persist_rotated_creds(db, store, account_id, provider)
            except Exception as exc:  # never fail the read on it
                _log.warning("email.html.creds_persist_failed",
                             message_id=row_id, error=type(exc).__name__)
    if fetch_error is not None and _is_provider_429(fetch_error):
        # The provider refused for a rate limit. The prefetch of the pane
        # stops on a 503, as it stops on a busy database (§14.6.1, EM-S2).
        # The line holds the mailbox id and the wait, and no mail text.
        wait = _provider_retry_after(fetch_error)
        _log.warning("email.html.provider_429", account_id=account_id, retry_after=wait)
        raise HTTPException(
            status_code=503,
            detail="The mail provider asked for a pause. Try again later.",
            headers={"Retry-After": str(wait)},
        )
    if fetch_error is not None:
        _log.warning("email.html.fetch_failed",
                     message_id=row_id, error=type(fetch_error).__name__)
        raise HTTPException(
            status_code=502, detail="The mail provider did not give the message.",
        )

    await _remember_html(org_id, row_id, html)
    return MessageHtmlModel(
        message_id=row_id, body_html=html, source="provider" if html else "none",
    )
