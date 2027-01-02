"""Inbox digest endpoints + scheduler hook (split out of the big email router).

Routes attach to the shared ``router`` defined in ``gateway.routes.email``; this
module is imported at the bottom of that module so its routes register. The
scheduler imports ``_maybe_send_digest`` via ``gateway.routes.email`` (re-exported
there), so it stays importable from the original location.
"""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_llm.voice import voice_prompt
from email_ingestion.providers.base import ProviderSignInUnchecked
from fastapi import Depends, HTTPException, Query
from gateway.routes.email.account_ref import resolve_account_filter
from gateway.routes.email.automation.identity import (
    SELF_ADDRESSES_SQL,
    resolve_self_addresses,
)
from gateway.routes.email.automation.label_settle import Mailbox, once_more
from gateway.routes.email.automation.senders import canonical_cleanup_category
from gateway.routes.email.core import (
    SignInRefused,
    _assert_account_owner,
    _bound_org,
    _llm_json,
    _log,
    _provider_for_account,
    _provider_for_account_any,
    _savepoint,
    _tenant_session,
    router,
    signed_in_provider,
)
from pydantic import BaseModel
from sqlalchemy import text

# The digest is a PROJECTION of the same windowed inbox aggregates the Analytics
# screen reports — never a parallel re-derivation with its own (drifting) rules.
# Each section below is one small aggregate helper so _digest_facts just
# composes them, and each can be pinned by a test. The window is inbound inbox
# mail only, and the account's OWN address is excluded everywhere: self-notes,
# BCC-to-self, automation — and the digest email itself, which lands in the inbox
# from the account and would otherwise inflate the NEXT digest's counts.
#
# ``_INBOUND`` is the shared predicate: inbox folder, not from self. ``em`` is the
# table alias; ``:aid``/``:days`` come from the shared params.
#
# "Self" is EACH mailbox of the member (D-EM-27, EM-T8e-1), not only this one:
# mail from another mailbox of the member is not new inbound mail. The set is
# ``identity.SELF_ADDRESSES_SQL`` over ``:aid``. A NULL sender stays out, as it
# did beside one address, and an empty set (no visible row) leaves every row in.
_NOT_FROM_SELF_EM = f"LOWER(em.from_address->>'email') NOT IN ({SELF_ADDRESSES_SQL})"
_DIGEST_WIN = ("em.account_id = :aid AND em.received_at >= "
               "now() - make_interval(days => :days)")
_DIGEST_INBOUND = f"LOWER(em.folder) = 'inbox' AND {_NOT_FROM_SELF_EM}"


async def _digest_totals(db: Any, params: dict[str, Any]) -> dict[str, int]:
    """New inbound inbox mail in the window: count, unread, with-attachments."""
    row = (await db.execute(text(
        f"""SELECT COUNT(*) AS inbox,
                   COUNT(*) FILTER (WHERE is_read = false) AS unread,
                   COUNT(*) FILTER (WHERE has_attachments) AS attachments
            FROM email_messages em
            WHERE {_DIGEST_WIN} AND {_DIGEST_INBOUND}"""
    ), params)).fetchone()
    return {
        "inbox": (row.inbox if row else 0) or 0,
        "unread": (row.unread if row else 0) or 0,
        "attachments": (row.attachments if row else 0) or 0,
    }


# The digest's scope, in the ANALYTICS helpers' ``m`` alias: this account,
# inbox only, never an address of the member's own mailboxes (self-notes,
# BCC-to-self, mail between two mailboxes of the member, and the digest email
# itself, which would inflate the NEXT digest's counts).
_PROJ_SCOPE = ("m.account_id = :aid AND LOWER(COALESCE(m.folder, '')) = 'inbox' "
               f"AND LOWER(m.from_address->>'email') NOT IN ({SELF_ADDRESSES_SQL})")
_PROJ_WIN = "m.received_at >= now() - make_interval(days => :days)"
_PROJ_PREV_WIN = ("m.received_at >= now() - make_interval(days => :days * 2) "
                  "AND m.received_at < now() - make_interval(days => :days)")


async def _digest_categories(
    db: Any, params: dict[str, Any],
) -> list[dict[str, Any]]:
    """Category breakdown = the ANALYTICS category aggregate, projected onto the
    digest's window and scope.

    This used to run its own SQL over the ``email_senders`` rollup, which
    disagreed with the Analytics chart (message categories with the per-thread
    status fallback — see ``analytics._categories`` for why an empty categories
    array does NOT mean unclassified). One computation, two projections: the
    digest passes its scope (this account, inbox-only, self-excluded) and its
    window; the aggregate itself lives in analytics.
    """
    from gateway.routes.email.automation.analytics import (  # noqa: PLC0415
        _categories,
    )
    return await _categories(db, _PROJ_SCOPE, params, _PROJ_WIN, _PROJ_PREV_WIN)


async def _digest_top_senders(
    db: Any, params: dict[str, Any],
) -> list[dict[str, Any]]:
    """The senders worth telling the user about = the ANALYTICS noisy-senders
    aggregate (mail you neither read nor ever replied to), projected onto the
    digest's window and scope.

    The old version ranked by raw volume, which on a founder's mailbox just
    lists colleagues — the exact panel Analytics already replaced with "senders
    you pay attention costs for and have never once answered". Same projection
    discipline as the category breakdown: digest scope, analytics computation.
    ``count`` mirrors ``messages`` for the renderers.
    """
    from gateway.routes.email.automation.analytics import (  # noqa: PLC0415
        _noisy_senders,
    )
    rows = await _noisy_senders(db, _PROJ_SCOPE, params, _PROJ_WIN)
    return [{**r, "name": r["name"] or r["email"], "count": r["messages"]}
            for r in rows[:8]]


# A thread whose LAST message sits in trash/junk is not an open loop — the user
# disposed of it. Counting it as "awaiting your reply" was a live lie (a trashed
# sick-leave thread sat in the backlog). NULL folder (unmirrored) stays counted.
# A currently-SNOOZED conversation is excluded the same way: the inbox hides it
# until it wakes, and the dashboard's own Snooze action dropped the row only for
# the quiet re-sync to bring it straight back (and the needs-reply count never
# moved). It reappears — here and in the inbox — the moment snoozed_until
# passes, with no scheduler involved.
# An ARCHIVED last message is out too: archive is the member saying "dealt
# with", and Reply Zero (`replyzero.reply_zero`) also hides an archived thread
# from its active buckets. So the digest and the shell's needs feed
# (`needs_reply_threads`) agree on every rule here. Reply Zero's active
# buckets read this predicate too (HANDOFF H-286), so the Reply list, the
# digest count and My Day agree. Every user of this predicate reads an ACTIVE
# bucket (NEEDS_REPLY, AWAITING). A read of DONE, where an archived thread
# belongs, must not reuse it.
_LIVE_THREAD = ("NOT EXISTS (SELECT 1 FROM email_messages tem "
                "WHERE tem.id = ts.last_message_id "
                "AND (LOWER(COALESCE(tem.folder, '')) IN ('trash', 'junk', 'archive') "
                "OR tem.snoozed_until > now()))")


async def _digest_status_count(db: Any, account_id: str, status: str) -> int:
    """Count live threads in one Reply Zero status — the SAME classification
    (email_thread_status) analytics._backlog reads. Never the old heuristic
    that counted every inbox-tailed thread all-time."""
    return (await db.execute(text(
        f"""SELECT COUNT(*) FROM email_thread_status ts
            WHERE ts.account_id = :aid AND ts.status = '{status}'
              AND {_LIVE_THREAD}"""
    ), {"aid": account_id})).scalar() or 0


async def _digest_needs_reply(db: Any, account_id: str) -> int:
    """Threads the user actually owes a reply on."""
    return await _digest_status_count(db, account_id, "NEEDS_REPLY")


# Priority ordering for the needs-reply queue. Oldest-first is right for a
# brief ("what's going stale"), but on the live dashboard it buries a
# high-importance thread from this morning under a two-month-old dead loop —
# the exact "surfaces dead loops" complaint. This deterministic score (no
# per-load LLM cost) lifts important + unanswered mail: high importance and
# unread each weigh more than age, but age still climbs (capped) so genuinely
# old threads keep surfacing. Returned `importance`/`unread` let the UI show WHY
# a row ranks where it does.
_PRIORITY_SCORE = (
    "(CASE WHEN LOWER(COALESCE(em.importance, '')) = 'high' THEN 100 ELSE 0 END"
    " + CASE WHEN em.is_read = false THEN 25 ELSE 0 END"
    " + LEAST(GREATEST(0, EXTRACT(DAY FROM now() - ts.last_message_at)), 30))"
)


async def _digest_thread_list(
    db: Any, account_id: str, status: str, limit: int,
    *, prioritized: bool = False, with_time: bool = False,
    before: datetime | None = None, after: datetime | None = None,
    this_tenant: bool = False, drafts: bool = False, approval: bool = False,
) -> list[dict[str, Any]]:
    """Live threads in one status, with enough identity for the dashboard to
    open the thread: thread_id, the last message id, and the counterparty
    (sender of the last message, or its first recipient when the last message is
    the user's own — the person being waited on).

    ``prioritized`` (the dashboard's needs-reply queue) orders by an urgency
    score — importance + unread + capped age — instead of pure age, so the row
    you should act on first is on top. Everything else stays OLDEST first
    (aging is the point of a brief / of "who's kept me waiting longest").

    ``with_time`` adds ``last_message_at``, the ISO time of the last message,
    for a caller that shows when the thread went quiet (the shell's needs
    feed, through :func:`needs_reply_threads`). Off, the rows do not change.

    ``before`` and ``after`` bound ``last_message_at`` IN SQL, each one
    strict (WS-58 MD-3d, ``my_day_feed.md`` §5.9 item 12). They must be in
    SQL, because the list is the oldest first and stops at ``limit``: a
    filter after the read would lose a thread inside the window behind the
    old ones outside it. ``this_tenant`` names the session's bound tenant,
    as defence in depth beside RLS (R5). With none of the three, the
    statement does not change, so
    the digest does not change (fence: ``test_email_digest.py``).

    ``drafts`` adds the draft of each thread, for the ``no_answer`` card of
    My Day (PW-1, ``proactive_agent.md`` §13.6). The rule is the rule of the
    Reply Zero list (``replyzero``, "View draft"): the newest row of the
    thread in the mailbox's Drafts folder. Each row then holds ``draft_id``
    and ``draft_text``, the new text of the draft with no quoted chain, or
    None for both. It reads the draft and writes nothing. Off, the statement
    does not change.

    ``approval`` reads a thread with the approval mark first, so the LIMIT
    never cuts a marked thread for an older one with no mark (APR-3,
    ``email_app_master_plan.md`` §26.4 item 1). The mark counts only on a
    ``NEEDS_REPLY`` row with ``approval_ask IS TRUE`` (:data:`_APPROVAL_MARK`).
    Each row then holds ``approval_ask``, True or False. Only
    :func:`needs_reply_threads` sets it, and only with the flag on. Off, the
    statement does not change."""
    order = (f"{_PRIORITY_SCORE} DESC, ts.last_message_at ASC"
             if prioritized else "ts.last_message_at ASC")
    params: dict[str, Any] = {"aid": account_id, "lim": limit}
    bounds = ""
    if before is not None:
        bounds += " AND ts.last_message_at < :before"
        params["before"] = before
    if after is not None:
        bounds += " AND ts.last_message_at > :after"
        params["after"] = after
    if this_tenant:
        bounds += f" AND ts.organization_id = {_bound_org()}"
    draft_cols = draft_join = ""
    if drafts:
        # PW-1: a thread with a draft reads first, so the LIMIT never cuts a
        # drafted thread for an older one with no draft.
        order = f"(dm.id IS NULL) ASC, {order}"
        draft_cols = (",\n                   dm.id AS draft_id, dm.body_text AS draft_body,"
                      "\n                   dm.snippet AS draft_snippet")
        draft_join = _THREAD_DRAFT_JOIN.format(
            tenant=f" AND d.organization_id = {_bound_org()}" if this_tenant else "")
    mark_col = ""
    if approval:
        # APR-3: a marked thread reads first, then the order of before.
        order = f"{_APPROVAL_MARK} DESC, {order}"
        mark_col = f",\n                   {_APPROVAL_MARK} AS approval_ask"
    rows = (await db.execute(text(
        f"""SELECT ts.thread_id, ts.last_message_id, em.subject,
                   em.from_address->>'name'  AS from_name,
                   em.from_address->>'email' AS from_email,
                   em.to_addresses->0->>'name'  AS to_name,
                   em.to_addresses->0->>'email' AS to_email,
                   LOWER(COALESCE(em.importance, '')) = 'high' AS high,
                   em.is_read AS is_read,
                   GREATEST(0, EXTRACT(DAY FROM now() - ts.last_message_at))::int
                     AS age_days,
                   ts.last_message_at AS last_at{draft_cols}{mark_col}
            FROM email_thread_status ts
            LEFT JOIN email_messages em ON ts.last_message_id = em.id{draft_join}
            WHERE ts.account_id = :aid AND ts.status = '{status}'
              AND ts.last_message_at IS NOT NULL
              AND {_LIVE_THREAD}{bounds}
            ORDER BY {order}
            LIMIT :lim"""
    ), params)).fetchall()
    # A last message from ANY mailbox of the member is ours (D-EM-27), so the
    # counterparty is then its first recipient, not the member.
    selves = await resolve_self_addresses(db, account_id)

    out: list[dict[str, Any]] = []
    for r in rows:
        ours = (r.from_email or "").lower() in selves
        who = ((r.to_name or r.to_email) if ours
               else (r.from_name or r.from_email)) or ""
        item = {
            "subject": (r.subject or "(no subject)"),
            "age_days": r.age_days,
            "thread_id": r.thread_id,
            "message_id": (str(r.last_message_id)
                           if r.last_message_id else None),
            "who": who,
            "important": bool(r.high),
            "unread": (r.is_read is False),
        }
        if with_time:
            item["last_message_at"] = (
                r.last_at.isoformat() if r.last_at is not None else None)
        if drafts:
            item.update(_draft_of(r))
        if approval:
            item["approval_ask"] = r.approval_ask is True
        out.append(item)
    return out


#: The newest draft of the thread in the mailbox (PW-1). It is the rule of the
#: Reply Zero list's "View draft" (``replyzero``), with one more test: the
#: draft is not older than the last mail of the thread. A draft from before my
#: last sent mail is no follow-up of it, so the card shows no draft. A draft's
#: ``received_at`` is its own time: Outlook's ``lastModifiedDateTime`` and
#: Gmail's ``internalDate`` (``providers/outlook.py``). A draft with no time
#: does not count. Only the same mailbox counts, because a thread id is
#: unique only in its mailbox. ``{tenant}`` names the bound tenant beside RLS,
#: or is empty. Fence: ``test_feed_mail_kinds_r8.py``
#: (``TestTheDraftOnARealDatabase``).
_THREAD_DRAFT_JOIN = """
            LEFT JOIN LATERAL (
              SELECT d.id, d.body_text, d.snippet FROM email_messages d
              WHERE d.account_id = ts.account_id
                AND d.thread_id = ts.thread_id
                AND LOWER(COALESCE(d.folder, '')) IN ('drafts', 'draft')
                AND d.received_at >= ts.last_message_at{tenant}
              ORDER BY d.updated_at DESC NULLS LAST, d.received_at DESC NULLS LAST
              LIMIT 1
            ) dm ON true"""

#: The approval mark of a thread (APR-3, ``email_app_master_plan.md`` §26.4).
#: It counts only on a ``NEEDS_REPLY`` row, so an old mark on a closed thread
#: counts nowhere (§26.3 item 5). Fence: ``test_email_approval_ask_r8.py``.
_APPROVAL_MARK = "(ts.status = 'NEEDS_REPLY' AND ts.approval_ask IS TRUE)"

#: The most characters of a draft that the My Day card shows (PW-1). The card
#: shows the start of the draft, read only, and the email app shows the rest.
DRAFT_PREVIEW_CHARS = 280


def _draft_of(row: Any) -> dict[str, Any]:
    """``draft_id`` and ``draft_text`` of one row of the draft join. The text
    is the new text of the draft, with no quoted chain, on one line, and
    :data:`DRAFT_PREVIEW_CHARS` at most, cut at a word. A thread with no
    draft, or a draft with no text, gives None for both."""
    from gateway.routes.email.quoting import split_quoted_text

    draft_id = getattr(row, "draft_id", None)
    raw = (getattr(row, "draft_body", None) or "").strip() or (
        getattr(row, "draft_snippet", None) or "")
    words = " ".join(split_quoted_text(raw)[0].split())
    if draft_id is None or not words:
        return {"draft_id": None, "draft_text": None}
    if len(words) > DRAFT_PREVIEW_CHARS:
        cut = words[:DRAFT_PREVIEW_CHARS].rsplit(" ", 1)[0] or words[:DRAFT_PREVIEW_CHARS]
        words = cut.rstrip(" ,.;:") + "…"
    return {"draft_id": str(draft_id), "draft_text": words}


async def needs_reply_threads(
    user: UserContext, account_id: str, limit: int,
) -> list[dict[str, Any]]:
    """The live needs-reply threads of ONE mailbox the member owns, the one
    who has waited longest first, at most ``limit`` (navigation_shell.md
    §7.2, the shell's needs feed).

    The same rows the digest's Needs-reply count counts: ``_LIVE_THREAD``
    leaves out a thread whose last message is in trash, junk or the archive,
    or is snoozed. The owner check runs first, so a mailbox of another member is
    404 before any read. It writes nothing and starts no backfill. Not a
    route: the shell calls it after its own ``feature:email`` check.

    APR-3 (``email_app_master_plan.md`` §26.4 item 1): while
    ``EMAIL_APPROVAL_ASK_ORGS`` lists the bound org, a thread with the
    approval mark reads first, and each row holds ``approval_ask``. Off, the
    statement and the rows are the ones of before (fence:
    ``test_email_digest.py::TestTheApprovalReadIsDark``)."""
    from gateway.routes.email.automation.approval_ask import approval_ask_on

    mark = {"approval": True} if approval_ask_on() else {}
    async with _tenant_session() as db:
        await _assert_account_owner(db, account_id, user.email or "anonymous", level="read")
        return await _digest_thread_list(
            db, account_id, "NEEDS_REPLY", limit, with_time=True, **mark)


async def needs_reply_count(user: UserContext, account_id: str) -> int:
    """How many live threads of ONE mailbox the member owns need a reply.

    The digest's own Needs-reply count (:func:`_digest_needs_reply`): one
    ``COUNT`` on ``idx_thread_status_account_status``, with the
    ``_LIVE_THREAD`` rule of :func:`needs_reply_threads`. The owner check
    runs first, so a mailbox of another member is 404 before the count. The
    shell's needs feed calls it only for a mailbox whose list reached the
    cap, so its row can say the real number. Not a route.
    """
    async with _tenant_session() as db:
        await _assert_account_owner(db, account_id, user.email or "anonymous", level="read")
        return int(await _digest_needs_reply(db, account_id))


#: The wait of a mailbox with no ``follow_up_awaiting_days`` of its own, in
#: business days (``my_day_feed.md`` §5.9 item 12).
NO_ANSWER_DEFAULT_DAYS = 3


async def _awaiting_cutoff(db: Any, account_id: str) -> datetime:
    """The instant before which an AWAITING thread has no answer for too
    long: ``replyzero._business_days_cutoff(n)``, the one rule of the
    follow-up job (``followups.py``). ``n`` is the mailbox's own
    ``follow_up_awaiting_days`` when it is more than 0, and else
    :data:`NO_ANSWER_DEFAULT_DAYS`. The read names the bound tenant."""
    from gateway.routes.email.automation.replyzero import (
        _business_days_cutoff,
    )

    row = (await db.execute(text(
        "SELECT follow_up_awaiting_days FROM email_assistant_settings "
        f"WHERE account_id = :aid AND organization_id = {_bound_org()}"
    ), {"aid": account_id})).fetchone()
    days = float(getattr(row, "follow_up_awaiting_days", 0) or 0) if row else 0.0
    return _business_days_cutoff(days if days > 0 else NO_ANSWER_DEFAULT_DAYS)


async def awaiting_threads(
    user: UserContext, account_id: str, limit: int, *,
    after: datetime, before: datetime | None = None,
) -> list[dict[str, Any]]:
    """The live AWAITING threads of ONE mailbox the member owns, whose last
    message is older than ``before`` and newer than ``after``, the longest
    wait first, at most ``limit`` (WS-58 MD-3d, ``my_day_feed.md`` §5.9 item
    12, the ``no_answer`` kind of My Day).

    ``before`` None is the mailbox's own cutoff (:func:`_awaiting_cutoff`),
    read in the same session. The owner check runs first and names the bound
    tenant, so a mailbox of another member, or of another organization, is
    404 before any read. Each statement names the bound tenant, as defence
    in depth beside RLS (R5). It raises on any error: the
    caller must tell a failed read from an empty one. It writes nothing.
    Not a route: the shell calls it after its own ``feature:email`` check."""
    async with _tenant_session() as db:
        await _assert_account_owner(
            db, account_id, user.email or "anonymous", this_tenant=True, level="read")
        if before is None:
            before = await _awaiting_cutoff(db, account_id)
        return await _digest_thread_list(
            db, account_id, "AWAITING", limit, with_time=True,
            before=before, after=after, this_tenant=True)


#: The wait that "Draft follow-ups for me" sets for a mailbox with no wait of
#: its own (PW-1, ``proactive_agent.md`` §13.6). It is the wait that the
#: ``no_answer`` card already uses, so the job starts where the card starts.
FOLLOW_UP_OFFER_DAYS = NO_ANSWER_DEFAULT_DAYS


async def followup_threads(
    user: UserContext, account_id: str, limit: int, *, after: datetime,
) -> dict[str, Any]:
    """The ``no_answer`` read of ONE mailbox, for My Day (PW-1,
    ``proactive_agent.md`` §13.6). One tenant session, as
    :func:`awaiting_threads`, so the feed opens no more sessions.

    The answer has three keys:

    * ``threads``: the rows of :func:`awaiting_threads`, each with the draft
      of the thread (``_digest_thread_list`` with ``drafts``).
    * ``auto_draft``: ``follow_up_auto_draft`` of the mailbox. No settings
      row reads False, as the column default of migration 81 does.
    * ``offer``: None, or ``{"waiting", "wait_days"}`` when the card may
      offer "Draft follow-ups for me". The offer needs three things. Drafts
      are off, a thread waits, and the member OWNS the mailbox: the account
      is private (``shared_since`` is NULL) and its ``user_id`` is the member,
      inside the tenant. A grant never counts, not even ``manage``. So a
      shared mailbox, and a mailbox that the member only manages by grant,
      never gets the offer, because its settings are not the member's
      (D-EM-4). The settings route that the tap calls keeps its ``manage``
      check for managers on purpose. ``waiting`` counts the threads that
      wait now, with the window of the rows. ``wait_days`` is the wait that
      the offer keeps: the mailbox's own, or :data:`FOLLOW_UP_OFFER_DAYS`.

    The owner check runs first and names the tenant, so a mailbox of
    another member is 404 before any read. Each statement names the bound
    tenant beside RLS (R5). It raises on any error and writes nothing.
    Not a route: the shell calls it after its own ``feature:email`` check.
    """
    from gateway.routes.email.automation.replyzero import _business_days_cutoff
    member = user.email or "anonymous"
    async with _tenant_session() as db:
        await _assert_account_owner(db, account_id, member, this_tenant=True, level="read")
        row = (await db.execute(text(
            "SELECT follow_up_awaiting_days, follow_up_auto_draft "
            "FROM email_assistant_settings "
            f"WHERE account_id = :aid AND organization_id = {_bound_org()}"
        ), {"aid": account_id})).fetchone()
        stored = int(getattr(row, "follow_up_awaiting_days", 0) or 0) if row else 0
        auto_draft = bool(getattr(row, "follow_up_auto_draft", False)) if row else False
        before = _business_days_cutoff(float(stored if stored > 0 else NO_ANSWER_DEFAULT_DAYS))
        threads = await _digest_thread_list(
            db, account_id, "AWAITING", limit, with_time=True,
            before=before, after=after, this_tenant=True, drafts=True)
        offer: dict[str, int] | None = None
        if not auto_draft and threads and await _owns_private_mailbox(
                db, account_id, member):
            waiting = (await db.execute(text(
                f"""SELECT COUNT(*) FROM email_thread_status ts
                    WHERE ts.account_id = :aid AND ts.status = 'AWAITING'
                      AND ts.last_message_at IS NOT NULL AND {_LIVE_THREAD}
                      AND ts.last_message_at < :before AND ts.last_message_at > :after
                      AND ts.organization_id = {_bound_org()}"""
            ), {"aid": account_id, "before": before, "after": after})).scalar() or 0
            offer = {"waiting": int(waiting),
                     "wait_days": stored if stored > 0 else FOLLOW_UP_OFFER_DAYS}
        return {"threads": threads, "auto_draft": auto_draft, "offer": offer}


async def _owns_private_mailbox(db: Any, account_id: str, member: str) -> bool:
    """True when ``member`` OWNS the private mailbox ``account_id`` (PW-1).
    Owner means ``user_id`` is the member and ``shared_since`` is NULL. A
    grant never counts. The statement names the bound tenant beside RLS
    (R5). R8: ``tests/unit/test_feed_mail_kinds_r8.py``."""
    from gateway.routes.email.mailbox_access import private_predicate

    res = await db.execute(text(
        f"SELECT 1 FROM email_accounts WHERE id = :id AND {private_predicate()} "
        f"AND organization_id = {_bound_org()}"
    ), {"id": account_id, "uid": member})
    return res.fetchone() is not None


async def _digest_backlog_aging(
    db: Any, account_id: str, limit: int = 5, *, prioritized: bool = False,
) -> list[dict[str, Any]]:
    """The threads still awaiting the user's reply — the Reply Zero backlog.
    A brief wants them aged (``prioritized=False`` → oldest first, "what's going
    stale"); the live dashboard wants them ranked by urgency
    (``prioritized=True``). Reads the SAME email_thread_status the classifier
    owns."""
    return await _digest_thread_list(
        db, account_id, "NEEDS_REPLY", limit, prioritized=prioritized)


async def _digest_awaiting(
    db: Any, account_id: str, limit: int = 5,
) -> list[dict[str, Any]]:
    """Who the user is WAITING ON — AWAITING threads (the user replied, the
    other side owes the next move), longest-waiting first. The other half of
    the ledger; the digest used to show only the user's debts, never their
    receivables."""
    return await _digest_thread_list(db, account_id, "AWAITING", limit)


async def _digest_commitments(
    db: Any, account_id: str, horizon_days: int = 3, limit: int = 8,
    *, include_undated: bool = False,
) -> list[dict[str, Any]]:
    """Open commitments (tasks captured from a sent reply on this account)
    that are due within the horizon or already overdue — the "loops I promised
    to close" half of the brief. Linked via the task's ``origin.account_id``
    (see tasks/email_link.py). ``include_undated`` (dashboard) adds the open
    promises with NO due date — 3 of the 4 live commitments had none and were
    invisible to the horizon filter. Best-effort: the tasks feature may be
    absent, and a digest must never fail because of it.

    The tasks come from the ONE task seam, ``item_source()`` (WS-39 S8c), for
    the account's owner. Which tasks are the owner's, and whether one is still
    open, is the seam's rule and is not restated here.

    Each row carries ``message_id`` — the latest message of the linked thread —
    so the dashboard can open the email the commitment came from (context on
    what was promised, not just the captured title).

    The reads are :func:`_commitments_core`, which raises. This wrapper keeps
    the digest best-effort (WS-58 MD-3d), and its output does not change."""
    try:
        zone, at, picked, latest = await _commitments_core(
            db, account_id, horizon_days=horizon_days, limit=limit,
            include_undated=include_undated)
    except Exception as exc:  # noqa: BLE001
        # Best-effort must leave the SESSION usable, not just return []: a
        # failed query aborts the transaction, and without a rollback every
        # later query in the same request dies with InFailedSQLTransaction —
        # exactly how /digest/send 500'd while the digest preview looked fine.
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
        _log.warning("email.digest_commitments_failed", error=str(exc))
        return []
    out: list[dict[str, Any]] = []
    for it, due in picked:
        thread_id = _origin_of(it).get("thread_id") or None
        out.append({
            "title": (it.title or "(untitled)"),
            # 'Mon DD', as Postgres `to_char(due_at, 'Mon DD')` wrote it, in
            # the owner's zone, so the date is the one that My Day shows.
            "due": _due_day(due, zone).strftime("%b %d") if due else None,
            "overdue": _overdue(due, zone, at),
            "task_id": str(it.id),
            "thread_id": thread_id,
            "message_id": latest.get(str(thread_id)) if thread_id else None,
        })
    return out


def _due_day(due: datetime, zone: Any) -> Any:
    """The local date of *due*, in the mailbox owner's zone."""
    from gateway.routes.projects.due_day import day_of

    return day_of(zone, due)


def _overdue(due: datetime | None, zone: Any, at: datetime) -> bool:
    """The one rule of late work (RX-5, ``routes/projects/due_day.py``). A
    commitment is a ``pm_tasks`` row, so it reads as My Day reads it: late from
    the day after its date, in the owner's zone."""
    from gateway.routes.projects.due_day import is_overdue, local_date

    return due is not None and is_overdue(due, zone, local_date(zone, at))


async def _commitments_core(
    db: Any, account_id: str, *, horizon_days: int, limit: int,
    include_undated: bool = False, commitment: bool = False,
    this_tenant: bool = False, now: datetime | None = None,
    owner: str | None = None,
) -> tuple[Any, datetime, list[tuple[Any, datetime | None]], dict[str, str]]:
    """The reads of :func:`_digest_commitments`, with no ``try``: the stored
    zone of the mailbox owner, the instant of the horizon, the picked ``(task,
    due)`` pairs (soonest first, undated last, at most ``limit``), and the
    latest message of each linked thread. It RAISES on any error (WS-58 MD-3d).
    The zone costs one read, and only when a picked row has a date (RX-5).

    ``commitment`` keeps only a promise, a task with ``origin.commitment =
    true`` (``capture_email.py``, ``item_lens.items_by_origin``). The digest
    passes no flag, so its call of the seam stays the same: the digest reads
    every task captured from the mailbox. ``this_tenant`` names the bound
    tenant in the latest-message statement, as the seam's own read
    already does (``MY_TASKS_FROM``). ``now`` is the caller's clock, and
    None reads the wall clock, as the digest always did. ``owner`` is the
    mailbox owner that the caller's own owner check proved, so the core
    reads no owner row again. None reads it, as the digest always did."""
    from gateway.routes.projects.personal import stored_zone
    from gateway.routes.tasks.item_source import item_source

    uid = owner
    if uid is None:
        row = (await db.execute(text(
            "SELECT user_id FROM email_accounts WHERE id = :aid"
        ), {"aid": account_id})).fetchone()
        uid = str(getattr(row, "user_id", "") or "") if row else ""
    at = now if now is not None else datetime.now(UTC)
    if not uid:
        return None, at, [], {}
    # Only a promise read passes the flag, so the digest's call keeps its
    # exact arguments.
    flags = {"commitment": True} if commitment else {}
    items = await item_source().items_by_origin(
        db, uid, "account_id", str(account_id), **flags)
    until = at + timedelta(days=horizon_days)
    picked: list[tuple[Any, datetime | None]] = []
    for it in items:
        due = _as_utc(getattr(it, "due_at", None))
        if (due is not None and due <= until) or (
                include_undated and due is None):
            picked.append((it, due))
    # Soonest first, undated last: the order the SQL gave with NULLS LAST.
    picked.sort(key=lambda p: (p[1] is None, p[1] or at))
    picked = picked[:limit]
    zone = await stored_zone(db, uid) if any(d is not None for _, d in picked) else None
    threads = sorted({
        str(_origin_of(it).get("thread_id"))
        for it, _due in picked if _origin_of(it).get("thread_id")
    })
    latest: dict[str, str] = {}
    if threads:
        rows = (await db.execute(text(_latest_message_sql(this_tenant)), {
            "aid": account_id, "tids": threads})).fetchall()
        latest = {str(r.thread_id): str(r.message_id) for r in rows}
    return zone, at, picked, latest


#: The left pad of the statement below, as the digest always sent it.
_SQL_PAD = " " * 19


def _latest_message_sql(this_tenant: bool = False) -> str:
    """The latest message of each linked thread. ⚠️ With ``this_tenant`` off,
    the text is the digest's own, byte for byte, from before MD-3d moved it
    out of ``_digest_commitments`` (fence: ``test_email_digest.py``). On, one
    more line names the bound tenant."""
    tenant = (f"{_SQL_PAD}  AND em.organization_id = {_bound_org()}\n"
              if this_tenant else "")
    return ("SELECT DISTINCT ON (em.thread_id)\n"
            f"{_SQL_PAD}       em.thread_id, em.id AS message_id\n"
            f"{_SQL_PAD}FROM email_messages em\n"
            f"{_SQL_PAD}WHERE em.account_id = :aid\n"
            f"{_SQL_PAD}  AND em.thread_id = ANY(:tids)\n"
            f"{tenant}"
            f"{_SQL_PAD}ORDER BY em.thread_id, em.received_at DESC NULLS LAST")


async def promise_tasks(
    user: UserContext, account_id: str, *, horizon_days: int, limit: int,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """The open PROMISES of ONE mailbox the member owns, due within
    ``horizon_days`` or already past, soonest first, at most ``limit``
    (WS-58 MD-3d, ``my_day_feed.md`` §5.9 items 10.1 and 12, the
    ``promise_due`` kind of My Day).

    A promise is a commitment task (``commitment=True``), never every task
    captured from the mailbox. A promise with no due date is left out. The
    task comes through the one task seam, so it is in the member's lens. The
    owner check runs first and names the bound tenant, so a mailbox of
    another member is 404 before any read. It RAISES on any error, unlike
    the digest's best-effort read. Not a route: the shell calls it after its
    own ``feature:email`` and ``feature:projects`` checks."""
    from acb_common.priority import task_cell

    async with _tenant_session() as db:
        await _assert_account_owner(
            db, account_id, user.email or "anonymous", this_tenant=True, level="read")
        zone, at, picked, latest = await _commitments_core(
            db, account_id, horizon_days=horizon_days, limit=limit,
            commitment=True, this_tenant=True, now=now,
            owner=user.email or "anonymous")
    out: list[dict[str, Any]] = []
    for it, due in picked:
        if due is None:
            continue  # the core leaves out an undated promise already
        thread_id = _origin_of(it).get("thread_id") or None
        out.append({
            "task_id": str(it.id),
            "title": it.title or "(untitled)",
            "due_at": due.isoformat(),
            "overdue": _overdue(due, zone, at),
            "thread_id": thread_id,
            "message_id": latest.get(str(thread_id)) if thread_id else None,
            # The D78 level, which the feed's old-path weight reads.
            "priority": task_cell({
                "importance": getattr(it, "importance", None),
                "leveraged": getattr(it, "leveraged", False),
                "due_at": due}),
        })
    return out


def _origin_of(item: Any) -> dict[str, Any]:
    """A task's origin as a dict. The pm arm decodes it, and a raw JSONB text
    value is decoded here, so either arm's row reads the same."""
    origin = getattr(item, "origin", None)
    if isinstance(origin, str):
        try:
            origin = json.loads(origin)
        except ValueError:
            return {}
    return origin if isinstance(origin, dict) else {}


def _as_utc(value: Any) -> datetime | None:
    """A timestamp as an aware UTC datetime, or None. A naive value is UTC."""
    if value is None:
        return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _digest_is_empty(digest: dict) -> bool:
    """A digest with no new mail, nothing awaiting a reply, no aging backlog AND
    no commitments due is noise — the scheduler suppresses it rather than mailing
    an empty summary every morning."""
    t = digest["totals"]
    return (t["inbox"] == 0 and t["needs_reply"] == 0
            and not digest["by_category"] and not digest["top_senders"]
            and not digest.get("backlog") and not digest.get("commitments"))


def _age_phrase(days: int) -> str:
    """"today" / "yesterday" / "N days" — a brief reads better than a bare int."""
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    return f"{days} days"


def _due_phrase(c: dict) -> str:
    """"overdue Jul 20" / "due Jul 25" / "no due date" — undated commitments
    (most of them, live) must still render instead of being dropped."""
    if not c.get("due"):
        return "no due date"
    return f"{'overdue' if c.get('overdue') else 'due'} {c['due']}"


def _render_digest_markdown(
    period: str, totals: dict, needs: int,
    by_category: list[dict], top_senders: list[dict],
    backlog: list[dict] | None = None, commitments: list[dict] | None = None,
    awaiting: list[dict] | None = None, brief: str = "",
) -> str:
    lines = [
        f"# Inbox digest — last {period}",
        "",
    ]
    if brief:
        lines += [f"_{brief}_", ""]
    lines += [
        f"**{totals['inbox']}** new in inbox · **{totals['unread']}** unread · "
        f"**{needs}** threads awaiting your reply · "
        f"**{totals['attachments']}** with attachments",
    ]
    if commitments:
        lines += ["", "## Commitments due"]
        lines += [f"- {c['title']} — {_due_phrase(c)}" for c in commitments]
    if backlog:
        lines += ["", "## Awaiting your reply (oldest first)"]
        lines += [f"- {b['subject']} — waiting {_age_phrase(b['age_days'])}"
                  for b in backlog]
    if awaiting:
        lines += ["", "## Waiting on them (longest first)"]
        lines += [
            f"- {b['subject']}"
            + (f" — {b['who']}" if b.get("who") else "")
            + f" — waiting {_age_phrase(b['age_days'])}"
            for b in awaiting]
    lines += ["", "## By category"]
    lines += [f"- **{c['category']}**: {c['count']}"
              for c in by_category] or ["- (none)"]
    lines += ["", "## Noisy senders you never answer"]
    lines += [f"- {s['name']} — {s['count']}"
              for s in top_senders] or ["- (none)"]
    return "\n".join(lines)


def _esc(s: Any) -> str:
    """Minimal HTML escape for the small, trusted digest strings."""
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def _render_digest_html(
    period: str, totals: dict, needs: int,
    by_category: list[dict], top_senders: list[dict],
    backlog: list[dict] | None = None, commitments: list[dict] | None = None,
    awaiting: list[dict] | None = None, brief: str = "",
) -> str:
    """A simple, self-contained HTML body so the emailed digest renders as more
    than a wall of Markdown asterisks in a mail client."""
    def _ul(items: list[str]) -> str:
        if not items:
            return "<p style='color:#888'>(none)</p>"
        lis = "".join(f"<li>{it}</li>" for it in items)
        return f"<ul style='margin:4px 0 12px;padding-left:20px'>{lis}</ul>"

    def _h3(title: str) -> str:
        return ("<h3 style='margin:0 0 4px;font-size:13px;text-transform:"
                f"uppercase;color:#666'>{title}</h3>")

    cats = _ul([f"<b>{_esc(c['category'])}</b>: {c['count']}"
                for c in by_category])
    senders = _ul([f"{_esc(s['name'])} — {s['count']}" for s in top_senders])
    # The two action sections lead, above the summary counts — a brief opens
    # with what needs doing, not with a tally.
    action = ""
    if commitments:
        items = [
            (f"{_esc(c['title'])} — "
             f"<span style='color:"
             f"{'#c0392b' if c.get('overdue') and c.get('due') else '#666'}'>"
             f"{_esc(_due_phrase(c))}</span>")
            for c in commitments]
        action += _h3("Commitments due") + _ul(items)
    if backlog:
        items = [f"{_esc(b['subject'])} — <span style='color:#666'>waiting "
                 f"{_esc(_age_phrase(b['age_days']))}</span>" for b in backlog]
        action += _h3("Awaiting your reply") + _ul(items)
    if awaiting:
        items = [
            f"{_esc(b['subject'])}"
            + (f" — {_esc(b['who'])}" if b.get("who") else "")
            + (f" — <span style='color:#666'>waiting "
               f"{_esc(_age_phrase(b['age_days']))}</span>")
            for b in awaiting]
        action += _h3("Waiting on them") + _ul(items)
    return (
        "<div style='font-family:-apple-system,Segoe UI,Roboto,sans-serif;"
        "max-width:560px;color:#1a1a1a'>"
        f"<h2 style='margin:0 0 4px'>Inbox digest — last {_esc(period)}</h2>"
        + (f"<p style='font-size:14px;font-style:italic;color:#444;"
           f"margin:6px 0 12px'>{_esc(brief)}</p>" if brief else "")
        + "<p style='font-size:15px;margin:8px 0 16px'>"
        f"<b>{totals['inbox']}</b> new in inbox &middot; "
        f"<b>{totals['unread']}</b> unread &middot; "
        f"<b>{needs}</b> awaiting your reply &middot; "
        f"<b>{totals['attachments']}</b> with attachments</p>"
        f"{action}"
        f"{_h3('By category')}{cats}"
        f"{_h3('Noisy senders you never answer')}{senders}"
        "</div>"
    )


#: The tenant Redis namespace of the cached morning brief (WS-17, 2026-10-09).
BRIEF_CACHE_NAMESPACE = "email-brief"
#: A brief lives for one UTC day. The day is part of the key too, so a brief
#: never crosses midnight. The TTL only frees the memory.
BRIEF_CACHE_TTL_SECS = 26 * 3600
#: The model and the system prompt of the brief.
_BRIEF_MODEL = "tier-fast"
_BRIEF_SYSTEM = (
    "You write ONE short sentence orienting someone to their inbox "
    "for the day — what's most pressing and who it's with. Name 1-3 "
    "specific items (a person or subject), newest-pressing first. No "
    "greeting, no preamble, under 25 words. "
    'Respond ONLY JSON {"brief": "<sentence>"}.' + "\n\n" + voice_prompt("summary", json=True))


def _brief_cache_key(account_id: str, user_prompt: str) -> Any:
    """The cache key of one brief: the mailbox, the UTC day and a hash of
    the model input.

    🔴 **Why the input is in the key.** The dashboard asked the model again
    on EACH load, with no cache. The input is the top six threads that need a
    reply and the top six commitments, so the same input gives the same
    sentence. New mail that changes those rows changes the hash, so the next
    load asks again, and an unchanged inbox reads the cache. Build it inside
    ``organization_scope``: ``key`` puts the bound organization in front.
    """
    import hashlib

    from acb_common.tenant_redis import key

    # The model and the system prompt are in the hash too, so a deploy that
    # changes either one does not serve a brief of the old prompt (review
    # round 1).
    source = f"{_BRIEF_MODEL}\n{_BRIEF_SYSTEM}\n{user_prompt}"
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()[:24]
    day = datetime.now(UTC).strftime("%Y-%m-%d")
    return key(BRIEF_CACHE_NAMESPACE, str(account_id), day, digest)


def _brief_org() -> str | None:
    """The organization of the brief cache: the tenant that the request or
    the sync loop bound for ``_tenant_session``. Never a value from input
    (R5). None means no cache, and the brief asks the model as before."""
    from acb_common.db import current_tenant

    return current_tenant()


async def _cached_brief(account_id: str, user_prompt: str) -> str | None:
    """The cached brief, or None for a miss. A Redis failure is a miss."""
    org = _brief_org()
    if not org:
        return None
    try:
        from acb_common.tenant_redis import get_tenant_redis, organization_scope

        with organization_scope(org):
            raw = await get_tenant_redis().get(
                _brief_cache_key(account_id, user_prompt))
    except Exception:  # the cache is best effort
        return None
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    return raw if isinstance(raw, str) and raw else None


async def _remember_brief(account_id: str, user_prompt: str, brief: str) -> None:
    """Cache a brief for the day. Best effort. An empty brief is not cached,
    so a failed answer is asked again on the next load."""
    org = _brief_org()
    if not org or not brief:
        return
    try:
        from acb_common.tenant_redis import get_tenant_redis, organization_scope

        with organization_scope(org):
            await get_tenant_redis().setex(
                _brief_cache_key(account_id, user_prompt),
                BRIEF_CACHE_TTL_SECS, brief)
    except Exception:  # the cache is best effort
        pass


async def _morning_brief_on(db: Any, account_id: str) -> bool:
    """True when the member turned the morning brief on for this mailbox.

    A failed read is off. It runs in a savepoint, so it does not end the block
    of the caller, or the tenant of that block."""
    try:
        async with _savepoint(db):
            row = (await db.execute(text(
                "SELECT morning_brief_enabled FROM email_assistant_settings "
                "WHERE account_id = :aid"
            ), {"aid": account_id})).fetchone()
    except Exception as exc:  # column absent pre-migration, etc.
        _log.warning("email.digest_brief_flag_failed", error=str(exc)[:200])
        return False
    return bool(row and getattr(row, "morning_brief_enabled", False))


async def _digest_brief(
    account_id: str, backlog: list[dict], commitments: list[dict],
) -> str:
    """The opt-in "morning brief": ONE LLM sentence naming what actually needs
    attention today, from the top needs-reply threads + due commitments (the
    data already on the dashboard — no new query). Best-effort: any failure
    (nothing pressing, model error) returns "" and the digest just omits the
    line. It costs a model call, so :func:`_finish_digest` calls it only for a
    member who turned it on.

    ⚠️ Never call it inside an open transaction (EM-T4a-3 item 5). It takes no
    session, so a slow model holds no database connection."""
    if not backlog and not commitments:
        return ""
    reply_lines = "\n".join(
        f"- {b.get('subject', '')}"
        + (f" (from {b['who']})" if b.get("who") else "")
        + (f", waiting {b['age_days']}d" if b.get("age_days") else "")
        for b in backlog[:6])
    due_lines = "\n".join(
        f"- {c.get('title', '')}" + (f" ({_due_phrase(c)})" if c.get("due") else "")
        for c in commitments[:6])
    user_prompt = (
        "Needs a reply:\n" + (reply_lines or "- (none)")
        + "\n\nCommitments due:\n" + (due_lines or "- (none)"))
    # One model call for each mailbox, UTC day and input, not one for each
    # dashboard load (WS-17, 2026-10-09). See `_brief_cache_key`.
    cached = await _cached_brief(account_id, user_prompt)
    if cached is not None:
        return cached
    try:
        data, _content, _used = await _llm_json(
            _BRIEF_MODEL,
            [{"role": "system", "content": _BRIEF_SYSTEM},
             {"role": "user", "content": user_prompt}],
            max_tokens=160,
            feature="digest",
            job="writing",
        )
        if isinstance(data, dict):
            brief = str(data.get("brief", "")).strip()[:280]
            await _remember_brief(account_id, user_prompt, brief)
            return brief
        return ""
    except Exception as exc:  # noqa: BLE001
        _log.warning("email.digest_brief_failed", error=str(exc)[:200])
        return ""


async def _digest_facts(
    db: Any, account_id: str, period_days: int,
    categories: list[str] | None = None, *, full: bool = False,
) -> dict[str, Any]:
    """Every read of an inbox digest for the window, by COMPOSING the shared
    aggregates above (totals, category breakdown, top senders, needs-reply,
    awaiting, commitments), plus the switch of the morning brief.

    It runs in the block of its caller. It asks no model and renders nothing.
    Close the block, then give the answer to :func:`_finish_digest`.

    `categories` (optional) restricts the category breakdown to the selected
    sender categories ("Cold Emails" maps to the "Cold Email" category); empty
    or None includes everything.

    ``full`` is the DASHBOARD projection: same computation, bigger caps (the
    in-app view lists every open loop with ids for navigation) plus undated
    commitments. The scheduled EMAIL keeps the small caps — a brief, not a
    ledger. One computation, two projections.
    """
    params: dict[str, Any] = {"aid": account_id, "days": period_days}
    # The windowed scopes exclude each mailbox of the member through
    # ``SELF_ADDRESSES_SQL`` over ``:aid`` (D-EM-27), so no ``:self`` bind.
    self_row = (await db.execute(text(
        "SELECT user_id FROM email_accounts WHERE id = :aid"
    ), {"aid": account_id})).fetchone()
    # The analytics noisy-senders aggregate excludes the user's OWN connected
    # addresses via a per-user subquery (:uid) — hand it the account owner.
    params["uid"] = (getattr(self_row, "user_id", "") or "") if self_row else ""
    # The UI offers rule names ("Cold Emails", "newsletter", " Marketing "); the
    # aggregates report canonical categories. Normalise each selection through
    # the same canonicaliser the cleaner uses, so casing/whitespace/plural
    # variants match; a name that isn't a category is dropped rather than
    # silently emptying the section.
    raw_cats = ["Cold Email" if c == "Cold Emails" else c
                for c in (categories or [])]
    cats = sorted({canonical_cleanup_category(c) for c in raw_cats} - {None})

    totals = await _digest_totals(db, params)
    by_category = await _digest_categories(db, params)
    if cats:
        # Restrict the breakdown to the configured cleanup categories, applied
        # to the shared aggregate's output (the aggregate itself is not
        # re-parameterized per config — one computation, filtered projection).
        by_category = [
            r for r in by_category
            if canonical_cleanup_category(str(r.get("category") or "")) in cats
        ]
    top_senders = await _digest_top_senders(db, params)
    needs = await _digest_needs_reply(db, account_id)
    totals["needs_reply"] = needs
    totals["awaiting"] = await _digest_status_count(db, account_id, "AWAITING")
    # The "act on this" sections that turn a summary into a daily brief: what's
    # going stale (aging Reply-Zero backlog), who owes US the next move
    # (awaiting), and what I promised to do (commitments). Independent of the
    # digest's category window.
    # Dashboard cap: high enough that the list matches the stat-tile count for
    # any realistic mailbox — at 50 the badge said "104 waiting" while the list
    # silently held 50, and there was no way to see (or close) the rest.
    list_cap = 500 if full else 5
    # Dashboard ranks the reply queue by urgency (act first); the emailed brief
    # keeps it oldest-first (what's going stale).
    backlog = await _digest_backlog_aging(
        db, account_id, list_cap, prioritized=full)
    awaiting = await _digest_awaiting(db, account_id, list_cap)
    commitments = await _digest_commitments(
        db, account_id,
        horizon_days=365 if full else 3,
        limit=50 if full else 8,
        include_undated=full)

    return {
        "period_days": period_days,
        "totals": totals,
        "by_category": by_category,
        "top_senders": top_senders,
        "backlog": backlog,
        "awaiting": awaiting,
        "commitments": commitments,
        "brief_on": await _morning_brief_on(db, account_id),
    }


async def _finish_digest(account_id: str, facts: dict[str, Any]) -> dict[str, Any]:
    """The digest of *facts*: the opt-in brief, and a Markdown and an HTML body.

    ⚠️ Never call it inside an open transaction. It can ask the model, and it
    takes no session, so its caller must hold none (EM-T4a-3 item 5). Fence:
    ``tests/unit/test_email_sync_tail_split.py``."""
    digest = {k: v for k, v in facts.items() if k != "brief_on"}
    # Opt-in one-liner (off by default → no model call). Built from the
    # sections of the facts, so it costs one call and no extra query.
    digest["brief"] = brief = (
        await _digest_brief(account_id, facts["backlog"], facts["commitments"])
        if facts["brief_on"] else "")
    days = facts["period_days"]
    period = "day" if days <= 1 else ("week" if days <= 7 else f"{days} days")
    sections = (
        period, facts["totals"], facts["totals"]["needs_reply"],
        facts["by_category"], facts["top_senders"],
        facts["backlog"], facts["commitments"], facts["awaiting"], brief)
    digest["markdown"] = _render_digest_markdown(*sections)
    digest["html"] = _render_digest_html(*sections)
    return digest


async def _configured_categories(db: Any, account_id: str) -> list[str]:
    """The account's saved digest_categories, so the manual preview and the
    'send now' endpoint filter exactly like the scheduled digest — otherwise the
    user previews one thing and the scheduler emails another."""
    row = (await db.execute(text(
        "SELECT digest_categories FROM email_assistant_settings "
        "WHERE account_id = :aid"
    ), {"aid": account_id})).fetchone()
    return list(getattr(row, "digest_categories", None) or []) if row else []


@router.get("/digest")
async def get_digest(
    account_id: str = Query(...),
    period: str = Query("day"),  # day | week
    user: UserContext = Depends(get_current_user),
):
    """Generate an inbox digest for the account (day or week window)."""
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous", level="read")
        days = 7 if period == "week" else 1
        cats = await _configured_categories(db, account_id)
        # The in-app view is the DASHBOARD projection: full lists + ids so
        # every row can open its thread. The scheduled email keeps small caps.
        facts = await _digest_facts(db, account_id, days, cats, full=True)
    return await _finish_digest(account_id, facts)


class DigestSendRequest(BaseModel):
    account_id: str
    period: str = "day"


@router.post("/digest/send")
async def send_digest(
    req: DigestSendRequest,
    user: UserContext = Depends(get_current_user),
):
    """Generate the digest and email it to the account's own address.

    No session is open across the model ask (EM-T4a-3 item 5), and none across
    the sign-in and the send (EM-T4a-4 slice 6). The second block loads the
    mailbox with the member, so it asks the ownership again. The stamp comes
    after the send. It runs once more when it got no connection, and a failed
    one does not undo the answer.
    Fence: ``tests/unit/test_email_small_sends_no_session_r8.py``."""
    owner = user.email or "anonymous"

    async def _stamp() -> None:
        async with _tenant_session() as db:
            await db.execute(text(
                "UPDATE email_assistant_settings SET last_digest_at = now() "
                "WHERE account_id = :aid"
            ), {"aid": req.account_id})

    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, owner)
        days = 7 if req.period == "week" else 1
        cats = await _configured_categories(db, req.account_id)
        facts = await _digest_facts(db, req.account_id, days, cats)
    digest = await _finish_digest(req.account_id, facts)
    async with _tenant_session() as db:
        provider, store, address = await _provider_for_account(db, req.account_id, owner)
    try:
        async with signed_in_provider(provider, store, req.account_id):
            await provider.send_message(
                to=[address],
                subject=f"📥 Your inbox digest — last {'week' if days > 1 else 'day'}",
                body_text=digest["markdown"],
                body_html=digest["html"],
            )
    except (SignInRefused, ProviderSignInUnchecked):
        raise HTTPException(status_code=502, detail="Provider auth failed") from None
    answer = {"sent": True, "to": address}
    try:
        await once_more(_stamp)
    except Exception as exc:  # the class only: the mail has gone
        _log.error("email.digest_not_stamped", account_id=req.account_id,
                   error=type(exc).__name__)
        return {**answer, "recorded": False}
    return answer


async def _claim_digest(account_id: str, settings: Any) -> datetime | None:
    """Claim the scheduled digest of *settings*, the row that the run read.
    Returns the stamp of the claim, or None when the digest is not this run's:
    another send stamped it, or the member changed the schedule or turned the
    email off."""
    async with _tenant_session() as db:
        row = (await db.execute(text(
            """UPDATE email_assistant_settings SET last_digest_at = now()
               WHERE account_id = :aid
                 AND last_digest_at IS NOT DISTINCT FROM CAST(:was AS timestamptz)
                 AND digest_frequency = :freq AND digest_send_to_email
               RETURNING last_digest_at"""
        ), {"aid": account_id, "was": settings.last_digest_at,
            "freq": settings.digest_frequency})).fetchone()
    return row.last_digest_at if row else None


async def _release_digest(account_id: str, claim: datetime, was: Any) -> None:
    """Give the claim of a failed send back, so the next cycle sends. A newer
    stamp, from "send now", stays. It never raises, because the caller has the
    error of the send to report. A claim that is not given back costs the
    member one digest, so the log is an error."""
    async def _write() -> None:
        async with _tenant_session() as db:
            await db.execute(text(
                """UPDATE email_assistant_settings
                   SET last_digest_at = CAST(:was AS timestamptz)
                   WHERE account_id = :aid
                     AND last_digest_at = CAST(:claim AS timestamptz)"""
            ), {"aid": account_id, "was": was, "claim": claim})

    try:
        await once_more(_write)
    except Exception as exc:
        _log.error("email.digest_claim_kept", account_id=account_id,
                   error_type=type(exc).__name__)


async def _maybe_send_digest(account_id: str) -> None:
    """Background: send a digest if one is due per the account's schedule.

    Honors digest_frequency (DAILY/WEEKLY), digest_time_of_day (don't send
    before that UTC time), digest_day_of_week (WEEKLY only; 0=Sun…6=Sat),
    digest_categories (which categories to include) and digest_send_to_email.

    EM-T4a-3 item 5 (``email_app_master_plan.md`` §10.4.6): no session is open
    across the model call, the sign-in or the send. One block reads. A second
    block reads the mailbox again after the model call. Then the claim sets ``last_digest_at`` in a block of its own BEFORE the send, so two
    runs send one mail, and a full pool after the send cannot cause a second
    one. A send that raises gives the claim back. Each block is a
    ``_tenant_session()`` with the ambient tenant, which the sync loop binds.
    """
    try:
        async with _tenant_session() as db:
            row = (await db.execute(text(
                """SELECT digest_frequency, last_digest_at, digest_time_of_day,
                          digest_day_of_week, digest_categories, digest_send_to_email
                   FROM email_assistant_settings WHERE account_id = :aid"""
            ), {"aid": account_id})).fetchone()
            if not row or (row.digest_frequency or "OFF") == "OFF":
                return
            if not bool(getattr(row, "digest_send_to_email", True)):
                return  # email is the only channel today; nothing to deliver
            period_days = 7 if row.digest_frequency == "WEEKLY" else 1
            now = datetime.now(timezone.utc)

            # Parse the configured send time (HH:MM, treated as UTC).
            try:
                hh, mm = (getattr(row, "digest_time_of_day", None) or "09:00").split(":")
                send_at = now.replace(
                    hour=int(hh), minute=int(mm), second=0, microsecond=0)
            except (ValueError, AttributeError):
                send_at = now.replace(hour=9, minute=0, second=0, microsecond=0)
            if now < send_at:
                return  # too early in the day

            if row.digest_frequency == "WEEKLY":
                # email_assistant_settings uses JS weekdays (0=Sun); Python's
                # weekday() is 0=Mon, so shift.
                js_dow = (now.weekday() + 1) % 7
                if js_dow != int(getattr(row, "digest_day_of_week", 1) or 1):
                    return
                min_gap = timedelta(days=6)
            else:
                min_gap = timedelta(hours=20)

            last = row.last_digest_at
            if last is not None and (last > now - min_gap or last >= send_at):
                return  # already sent recently / already sent today after send time

            # Unscoped loader: this is a scheduler tick, no request user to
            # scope by. Missing account raises 404 → caught by the broad handler
            # below, before the run pays for a model call. It comes before the
            # facts, because a failed commitments read rolls back and so ends
            # the tenant of the block. The sign-in uses the later read below.
            await _provider_for_account_any(db, account_id)
            categories = list(getattr(row, "digest_categories", None) or [])
            facts = await _digest_facts(db, account_id, period_days, categories)
            # Empty-digest suppression: a scheduled digest with no new mail and
            # nothing awaiting a reply is noise. Skip the send WITHOUT stamping
            # last_digest_at, so the moment real mail arrives (still past the
            # send time) the next cycle delivers one.
            if _digest_is_empty(facts):
                _log.info("email.digest_suppressed_empty", account_id=account_id)
                return

        digest = await _finish_digest(account_id, facts)
        # Read the mailbox again: another job can rotate the token during the
        # model call, and the credentials of the first block are then old.
        async with _tenant_session() as db:
            provider, store, owner = await _provider_for_account_any(db, account_id)
        mailbox = Mailbox(account_id, provider, store)
        try:
            if not await mailbox.sign_in():
                return
        except ProviderSignInUnchecked:  # task 4211: no answer, as a refusal
            return
        claim = await _claim_digest(account_id, row)
        if claim is None:
            _log.info("email.digest_not_claimed", account_id=account_id)
            return
        try:
            await mailbox.provider.send_message(
                to=[owner],
                subject=f"📥 Your inbox digest — last "
                        f"{'week' if period_days > 1 else 'day'}",
                body_text=digest["markdown"],
                body_html=digest["html"],
            )
        except Exception:
            await _release_digest(account_id, claim, last)
            raise
        finally:
            await mailbox.keep()
        _log.info("email.digest_sent", account_id=account_id)
    except Exception as exc:  # noqa: BLE001
        _log.warning("email.digest_send_failed", account_id=account_id,
                     error=str(exc)[:200])
