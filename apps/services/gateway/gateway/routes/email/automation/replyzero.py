"""Automation · Reply Zero — needs-reply classification, the reply-zero views,
and follow-up reminders."""

from __future__ import annotations

import contextlib
import json
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from functools import partial
from types import SimpleNamespace
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import member_actions
from email_ingestion.llm_cap import LLMBudgetExhausted, automation_job
from email_ingestion.post_sync import status_skips_rule_match, triage_once_per_cycle
from fastapi import BackgroundTasks, Depends, Query
from gateway import decide_features
from gateway.routes.email import act_features
from gateway.routes.email.account_ref import resolve_account_filter
from gateway.routes.email.automation import (
    approval_ask,
    mark_done,
    own_labels,
    stale_labels,
)
from gateway.routes.email.automation.assistant import _load_assistant_about
from gateway.routes.email.automation.identity import (
    SELF_ADDRESSES_SQL,
    recipient_lists_sql,
    resolve_org_domains,
    resolve_self,
    resolve_self_addresses,
    sender_scope,
)
from gateway.routes.email.automation.jobs import JobTracker
from gateway.routes.email.automation.label_settle import (
    LabelStep,
    Mailbox,
    label_step,
    once_more,
    push_carried,
    settle_step,
    settle_thread,
    status_stamp,
)
from gateway.routes.email.automation.rule_run import own_block
from gateway.routes.email.core import (
    CLEANUP_CATEGORIES,
    _assert_account_owner,
    _assert_thread_in_mailbox,
    _attachment_summaries,
    _fmt_addr_list,
    _instantiate_provider,
    _llm_json,
    _log,
    _persist_rotated_creds,
    _rekey,
    _savepoint,
    _tenant_session,
    router,
)
from gateway.routes.email.mailbox_access import mailbox_ids_sql
from pydantic import BaseModel
from sqlalchemy import text


def _addr_dict(raw: Any) -> dict:
    return raw if isinstance(raw, dict) else json.loads(raw or "{}")


def _draft_sql(alias: str) -> str:
    """The SQL test "this row is a draft" (task 7164).

    A draft is no message of the thread. A save gives it the time of the save,
    so it reads as the newest row, and as a reply of the owner that nobody got.
    The backfill, the status question and the guard of the write leave it out.

    A discard on Outlook and IMAP moves the row to the trash, and it keeps that
    time. ``draft_kind`` is set on each draft that Metorite writes, so such a
    row still counts as a draft. A draft that the member wrote and discarded in
    the mail app has no ``draft_kind``, and it reads as a trashed mail. So does
    a trashed copy that the sync stores as a new row."""
    folder = f"LOWER(COALESCE({alias}.folder, ''))"
    return (f"({folder} = 'drafts' OR ({folder} = 'trash' "
            f"AND {alias}.draft_kind IS NOT NULL))")


#: The guard of a status write after a model call (WS-17 EM-T4a-2 item 6).
#: A row of the thread that is newer than the newest stored ``received_at``
#: that the read step saw (``:seen``) voids the write. Three kinds of row
#: never void it:
#:
#: - a row in ``sent``, or a draft (:func:`_draft_sql`). The sent copy of the
#:   member's own reply started the recompute, so it is not news. The read step
#:   leaves out the drafts, so ``:seen`` can be older than a discarded one.
#: - a row with a NULL ``received_at``.
#: - a tie: a row with the same ``received_at`` as ``:seen``.
#:
#: When the read saw no row with a date, ``:seen`` is NULL, and any dated row
#: is newer. That is the order of ``build_thread_context``
#: (``ASC NULLS FIRST``).
_NO_NEWER_MAIL_SQL = f"""NOT EXISTS (
               SELECT 1 FROM email_messages m
                WHERE m.account_id = CAST(:aid AS uuid) AND m.thread_id = :tid
                  AND m.received_at IS NOT NULL
                  AND (CAST(:seen AS timestamptz) IS NULL
                       OR m.received_at > CAST(:seen AS timestamptz))
                  AND LOWER(COALESCE(m.folder, '')) <> 'sent'
                  AND NOT {_draft_sql("m")})"""


async def _upsert_thread_status(
    db: Any, account_id: str, thread_id: str, status: str,
    msg_id: Any, msg_at: Any, reason: str, *, preserve_done: bool = False,
    guard: bool = False, seen_at: Any = None, keep_held: bool = False,
    member_guard: bool = False, member_seen: Any = None,
    member_wins: bool = False, approval: Any = approval_ask.NO_MARK,
    memory: stale_labels.Memory = stale_labels.Memory(),
) -> bool:
    """Write a thread's Reply Zero status. Returns True when it wrote the row.

    ``preserve_done`` is for the AUTOMATED re-projection paths (the live runner
    and the backfill, via ``project_reply_status_from_matches``): a thread the
    user MARKED DONE must not be silently re-opened by a trailing notification or
    FYI. With it set, a DONE thread is only re-opened when the new message
    genuinely NEEDS A REPLY (→ NEEDS_REPLY); any other determined status keeps it
    DONE. Explicit user actions (Mark Done / Reopen / Fix) and the user's own
    reply (``_mark_thread_replied``) leave it False, so their intent still wins.

    ``guard`` (WS-17 EM-T4a-2 item 6) is for a write after a model call.
    ``seen_at`` is the newest non-NULL ``received_at`` that the read step
    saw. The guard and the upsert are ONE statement, so there is no gap
    between a separate check and the write. A newer message
    (:data:`_NO_NEWER_MAIL_SQL`) voids the write: no row is written, and
    this returns False. Without ``guard`` the statement is the old one,
    and it always writes.

    Task 3995: an automated write (``preserve_done``, ``guard`` or
    ``keep_held``) keeps a HELD row, one that the member marked done by hand
    (``mark_done.upsert_expressions``). ``keep_held`` changes nothing else
    in the statement.

    ``member_guard`` is for the label learner (§6.6, fix round 5, F2).
    ``member_seen`` is the ``classified_at`` of the row that the learner
    read, or None for no row. With the flag on, the statement then writes no
    row that a member wrote after that read
    (``mark_done.member_wrote_since_sql``), and this returns False. With the
    flag off the statement is the old one.

    ``member_wins`` (EM-T4a-3 PR 3) is the same test for the reply job of
    ``_mark_thread_replied``, with the flag on and off. That job holds no
    session across its model call, so a write of the member can land there.

    ``approval`` (APR-2, §26.3) is the approval mark of a status write:
    True, False or None. Only ``approval_ask.write_mark`` gives it, and that
    step reads ``EMAIL_APPROVAL_ASK_ORGS``, so this reads no flag. With an
    ``approval`` the statement writes ``approval_ask``, None as NULL. An
    automated write keeps the mark of a HELD row
    (``mark_done.keep_held_expression``). With no ``approval`` the
    statement and its parameters are the old ones. This is the ONE writer
    of the column.

    ``memory`` (task 6501) is for the Fix of the member: the labels that it
    replaces (``stale_labels.before_act``), in this one statement. It is empty
    with ``EMAIL_STALE_LABEL_ORGS`` off, and the statement is the old one."""
    automated = preserve_done or guard or keep_held
    marked = approval is not approval_ask.NO_MARK
    mark_col = ", approval_ask" if marked else ""
    mark_val = ", CAST(:appr AS boolean)" if marked else ""
    mark_set = ""
    if marked:
        mark_expr = mark_done.keep_held_expression(
            automated, "approval_ask", "EXCLUDED.approval_ask")
        mark_set = f"\n             approval_ask = {mark_expr},"
    member_guard = member_wins or (member_guard and mark_done.mark_done_on())
    status_expr = "EXCLUDED.status"
    if preserve_done:
        status_expr = (
            "CASE WHEN email_thread_status.status = 'DONE' "
            "AND EXCLUDED.status <> 'NEEDS_REPLY' THEN 'DONE' "
            "ELSE EXCLUDED.status END")
    # Re-arm the follow-up reminder whenever the thread changes hands.
    reminder_expr = """CASE
               WHEN email_thread_status.status IS DISTINCT FROM EXCLUDED.status
                 OR email_thread_status.last_message_id IS DISTINCT FROM EXCLUDED.last_message_id
               THEN NULL ELSE email_thread_status.follow_up_reminded_at END"""
    status_expr, at_expr, reason_expr, classified_expr, reminder_expr = (
        mark_done.upsert_expressions(automated, status_expr, reminder_expr))
    # Tasks 6501 and 6905: an act of the member whose label push is still open.
    carry = (stale_labels.carry_sql(status_expr, classified_expr)
             if preserve_done or guard else "")
    if preserve_done or guard:
        # The label learner (``keep_held``) stores "Fix correction" itself.
        reason = mark_done.automated_reason(reason)
    params = {"aid": account_id, "tid": thread_id, "st": status, "mid": msg_id,
              "mat": msg_at, "reason": reason, **memory.params}
    if marked:
        params["appr"] = approval
    if guard:
        # The uuid and timestamp values carry a cast, so each one has an
        # explicit type. `:aid` also appears in the guard, with the same cast.
        rows = ("SELECT CAST(:aid AS uuid), :tid, :st, CAST(:mid AS uuid),\n"
                f"                  CAST(:mat AS timestamptz), :reason, now(){mark_val}{memory.vals}\n"
                f"            WHERE {_NO_NEWER_MAIL_SQL}")
        returning = "\n           RETURNING 1"
        params["seen"] = seen_at
    else:
        rows = f"VALUES (:aid, :tid, :st, :mid, :mat, :reason, now(){mark_val}{memory.vals})"
        returning = ""
    where = ""
    if member_guard:
        where = (f"\n           WHERE NOT "
                 f"{mark_done.member_wrote_since_sql('email_thread_status')}")
        returning = "\n           RETURNING 1"
        params["member_seen"] = member_seen
    result = await db.execute(text(
        f"""INSERT INTO email_thread_status
             (account_id, thread_id, status, last_message_id, last_message_at,
              reason, classified_at{mark_col}{memory.cols})
           {rows}
           ON CONFLICT (account_id, thread_id) DO UPDATE SET
             status = {status_expr},
             last_message_id = EXCLUDED.last_message_id,
             last_message_at = {at_expr},
             reason = {reason_expr}, classified_at = {classified_expr},{mark_set}
             -- Re-arm the follow-up reminder whenever the thread changes hands.
             follow_up_reminded_at = {reminder_expr}{memory.sets}{carry}{where}{returning}"""
    ), params)
    if not (guard or member_guard):
        return True
    return result.fetchone() is not None


# Reply Zero status → (our thread status, the category label) mapping.
# NOTE: the map/rule KEYS are REPLY / AWAITING_REPLY / FYI / DONE (the user-facing
# labels are "Needs Reply" / "Awaiting Reply" / "FYI" / "Done"). Legacy tokens
# (TO_REPLY / ACTIONED / NEEDS_REPLY-as-rule-name) are still accepted via
# ``_LEGACY_STATUS_KEYS`` so a stale provider label delta or an un-migrated rule
# name still resolves.
_THREAD_STATUS_MAP = {
    "REPLY": ("NEEDS_REPLY", "Needs Reply"),
    "AWAITING_REPLY": ("AWAITING", "Awaiting Reply"),
    "DONE": ("DONE", "Done"),
    "FYI": ("FYI", "FYI"),
}

# Pre/post-rename conversation-status tokens → current keys. Applied wherever a
# system_type / rule-name / LLM status token is normalised, so old data keeps
# working across the "To Reply"→"Reply"→"Needs Reply" / "Actioned"→"Done"
# renames ("NEEDS_REPLY" is what the "Needs Reply" RULE NAME canonicalises to).
_LEGACY_STATUS_KEYS = {"TO_REPLY": "REPLY", "ACTIONED": "DONE",
                       "NEEDS_REPLY": "REPLY"}


def _canon_status_key(key: str | None) -> str:
    """Upper-case a status token and fold any legacy alias to its current key."""
    k = (key or "").upper().strip()
    return _LEGACY_STATUS_KEYS.get(k, k)

# Friendly reason prefix per recompute_thread_status trigger (shown in the UI).
_TRIGGER_REASON = {
    "outbound": "Replied",
    "inbound": "Inbound",
    "backfill": "Backfill",
    "reopen": "Reopened",
}

# The four conversation-status category labels are MUTUALLY EXCLUSIVE per thread
# (inbox-zero's removeConflictingThreadStatusLabels): when a thread's status
# changes, the other three must be cleared so an old label never lingers on the
# previous emails. "Follow-up" is a separate reminder label, cleared whenever the
# thread is no longer awaiting the other person.
_CONVERSATION_LABELS = ("Needs Reply", "Awaiting Reply", "Done", "FYI")
# Pre-rename label strings still living on the provider / local mirror. Always
# swept alongside the current labels so a resync clears the orphaned old tags.
_LEGACY_CONVERSATION_LABELS = ("Reply", "To Reply", "Actioned")
_FOLLOW_UP_LABEL = "Follow-up"

# The canonical definition of a "damaged" conversation thread: a statused
# conversation (#110 — one classification per conversation) that still shows the
# damage #112 repaired — a stale cleanup chip on it, or a message still sitting
# in the exact folder an APPLIED rule-move put it in. FYI is excluded on purpose:
# it is also the default stamp for "nothing matched" (#111), so FYI threads are
# not conversations and are never swept.
#
# This is the ONE copy of that definition. The one-off repair script
# (scripts/repair_conversation_threads.py) selects these rows to heal them, and
# the analytics health metric (count_damaged_conversation_threads) counts them so
# the #110 invariant has a permanent regression alarm instead of a script someone
# has to remember to run. Keep them sharing this constant — if the definition of
# "damaged" ever drifts between the alarm and the fix, the alarm lies.
#
# A Gmail user label is a label and never a folder (O-GM-1), so a rule move to
# "Receipts" leaves the message in ``archive`` and the label compare misses it.
# The ``OR`` branch mirrors ``GmailProvider.folder_after_move``: on a Gmail
# mailbox, a move to a non-blank label that is no system name expects
# ``archive``. Its literals are the keys of ``_CANONICAL_FOLDERS`` whose value is
# not ``archive``, then ``_GMAIL_RESERVED``, then the ``CATEGORY_`` prefix.
# WS-17 EM-G3b-f7 (email_app_master_plan.md §12.3.12.6). Fence:
# test_the_gmail_damage_rule_matches_folder_after_move, which reads the names
# from the Python sets, so a name added on one side only turns it red.
#
# ⚠️ Nothing inside the MOVE_FOLDER ``EXISTS`` may name ``ts.``. The provider
# check reads ``em.account_id``, the same value as ``ts.account_id``. A reference
# to the outermost row stops Postgres from hashing that ``EXISTS``, so it runs
# once for each thread. Measured in review round 1 (non-privileged role, JIT
# off): the live Outlook health query went from 354 ms to 792 ms at 100k
# threads, with 4.7x the buffers. Fence:
# test_the_move_rule_exists_never_correlates_to_the_thread_row.
DAMAGED_CONVERSATION_THREADS_SQL = """
    SELECT DISTINCT ts.account_id, ts.thread_id, ts.status
    FROM email_thread_status ts
    WHERE ts.status IN ('NEEDS_REPLY', 'AWAITING', 'DONE')
      AND (
        EXISTS (SELECT 1 FROM email_messages em
                WHERE em.account_id = ts.account_id
                  AND em.thread_id = ts.thread_id
                  AND em.categories && ARRAY['Newsletter', 'Marketing',
                      'Receipt', 'Calendar', 'Notification', 'Cold Email'])
        OR EXISTS (SELECT 1 FROM email_messages em
                WHERE em.account_id = ts.account_id
                  AND em.thread_id = ts.thread_id
                  AND LOWER(COALESCE(em.folder, '')) NOT IN
                      ('inbox', 'sent', 'drafts', 'trash', 'junk')
                  AND EXISTS (SELECT 1 FROM email_executed_rules er
                        JOIN email_actions ea ON ea.rule_id = er.rule_id
                         AND ea.type = 'MOVE_FOLDER'
                        WHERE er.message_id = em.id
                          AND er.status = 'APPLIED'
                          AND er.actions_taken @> '"MOVE_FOLDER"'
                          AND (LOWER(TRIM(ea.label)) =
                                   LOWER(COALESCE(em.folder, ''))
                               OR (LOWER(COALESCE(em.folder, '')) = 'archive'
                                   AND EXISTS (SELECT 1 FROM email_accounts acct
                                         WHERE acct.id = em.account_id
                                           AND acct.provider = 'gmail')
                                   AND TRIM(ea.label) <> ''
                                   AND LOWER(TRIM(ea.label)) NOT IN
                                       ('inbox', 'sent', 'sentitems',
                                        'sent items', 'sent mail', 'drafts',
                                        'draft', 'trash', 'deleteditems',
                                        'deleted items', 'bin', 'junk',
                                        'junkemail', 'junk email', 'spam')
                                   AND UPPER(TRIM(ea.label)) NOT IN
                                       ('INBOX', 'SENT', 'DRAFT', 'TRASH',
                                        'SPAM', 'UNREAD', 'STARRED',
                                        'IMPORTANT', 'CHAT')
                                   AND NOT starts_with(UPPER(TRIM(ea.label)),
                                                       'CATEGORY_'))))))
"""


async def count_damaged_conversation_threads(
    db: Any, account_id: str | None = None, user_email: str | None = None,
) -> int:
    """How many statused conversations still show #112 damage — the health metric
    behind the #110 invariant. Zero is the only healthy value; a non-zero count
    means the cleaner/runner re-damaged conversations and the repair path (or a
    manual run of the repair script) needs to run.

    Scoped like the analytics overview: to ``account_id`` when given, else every
    account the user owns; unscoped (all accounts) when neither is passed, which
    is how the repair script and ops checks use it.
    """
    where = []
    params: dict[str, Any] = {}
    if account_id:
        where.append("d.account_id = :aid")
        params["aid"] = account_id
    if user_email:
        where.append(
            "d.account_id IN (" + mailbox_ids_sql(uid="uid", level="read") + ")"
        )
        params["uid"] = user_email
    filt = (" WHERE " + " AND ".join(where)) if where else ""
    row = (await db.execute(text(
        f"SELECT COUNT(*) AS n FROM ({DAMAGED_CONVERSATION_THREADS_SQL}) d{filt}"
    ), params)).fetchone()
    return int(row.n or 0)

# Conversation-status rule key → stored Reply Zero status. The rules pipeline is
# the single source of truth: when the engine matches one of these rules for an
# inbound message, the runner projects the corresponding status here (Reply Zero
# is a projection of the rules, not a parallel classifier).
_CONVERSATION_RULE_STATUS = {
    "REPLY": "NEEDS_REPLY",
    "AWAITING_REPLY": "AWAITING",
    "FYI": "FYI",
    "DONE": "DONE",
}
# Priority when several conversation rules match the same email (most actionable
# first) — REPLY must win over AWAITING/FYI/DONE.
_CONVERSATION_PRIORITY = ("REPLY", "AWAITING_REPLY", "FYI", "DONE")


def _match_conversation_key(match: dict[str, Any] | None) -> str:
    """The conversation-status key (REPLY/…) of a matched rule, or ""."""
    if not match:
        return ""
    rule = match.get("rule") or {}
    key = _canon_status_key(rule.get("system_type"))
    if not key:
        key = _canon_status_key((rule.get("name") or "").replace(" ", "_"))
    return key if key in _CONVERSATION_RULE_STATUS else ""


#: D-EM-27 (EM-T8e-1 review rounds 1 and 2): does the thread of ``:aid`` have
#: a participant OUTSIDE the mailboxes of the member? A participant is the
#: sender of a mail that is not in Sent, and each To, Cc and Bcc address of
#: each mail. Two cases keep the status that the thread had before:
#:
#: - An empty address counts as outside.
#: - A mail with no recipient at all (each list empty or NULL) counts as
#:   outside, because its recipients are unknown, not "only the member".
#:
#: ``has_external`` of :class:`ThreadContext` cannot answer this: it reads
#: senders only, and a colleague is ``internal``, not external.
_THREAD_OUTSIDE_SQL = f"""
    SELECT COUNT(*) AS n,
           COALESCE(BOOL_OR(
             (LOWER(COALESCE(m.folder, '')) <> 'sent'
              AND LOWER(COALESCE(m.from_address->>'email', ''))
                  NOT IN ({SELF_ADDRESSES_SQL}))
             OR jsonb_array_length(rc.addrs) = 0
             OR EXISTS (
               SELECT 1 FROM jsonb_array_elements(rc.addrs) AS p(addr)
                WHERE LOWER(COALESCE(p.addr->>'email', ''))
                      NOT IN ({SELF_ADDRESSES_SQL}))
           ), false) AS outside
      FROM email_messages m
      CROSS JOIN LATERAL (SELECT {recipient_lists_sql("m")} AS addrs) AS rc
     WHERE m.account_id = :aid AND m.thread_id = :tid"""

#: The reason on the row of a thread that has only the member's mailboxes.
SELF_ONLY_REASON = "Only your own mailboxes"


async def _thread_is_self_only(db: Any, account_id: str, thread_id: str) -> bool:
    """True when each participant of the thread is a mailbox of the member.

    Mail between two mailboxes of the member is not "awaiting reply"
    (D-EM-27, edge case 14). Such a thread gets no open Reply Zero status: it
    is never NEEDS_REPLY and never AWAITING. It is FYI, so the backfill does
    not ask about it again. A thread with no rows is not self-only."""
    row = (await db.execute(text(_THREAD_OUTSIDE_SQL),
                            {"aid": account_id, "tid": thread_id})).fetchone()
    n = getattr(row, "n", 0) if row is not None else 0
    return isinstance(n, int) and n > 0 and getattr(row, "outside", True) is False


def conversation_match_proposes(
    matches: list[dict[str, Any]] | None,
) -> bool:
    """True when a conversation rule among ``matches`` has ``automated=false``
    (WS-17 EM-G11c2, §12.3.13.7, G5).

    Such a rule proposes for approval, so its label must wait for the member
    too. The status row of the thread is still written for the UI. Each
    caller of :func:`project_reply_status_from_matches` that then calls
    :func:`_reconcile_thread_labels` asks this first.
    """
    from gateway.routes.email.automation.rules import proposes_only
    return any(
        _match_conversation_key(m) and proposes_only(m.get("rule") or {})
        for m in matches or [])


async def project_reply_status_from_matches(
    db: Any, account_id: str, message_row: Any,
    matches: list[dict[str, Any]] | None,
) -> str | None:
    """Store an inbound message's Reply Zero status from the conversation-status
    rule the engine matched — the unified path that makes Reply Zero a projection
    of the rules (no parallel classifier). Called by the rule runner on live runs.

    Picks the highest-priority conversation rule among ``matches``; when none
    matched, stores FYI so the thread stays out of the Reply view and isn't
    re-evaluated by the backfill. Returns the conversation-status LABEL applied
    (e.g. "Reply") when a conversation rule matched — so the caller can
    reconcile the mutually-exclusive thread labels — else None. Best-effort;
    caller commits. Only call for inbound mail (sends → ``_mark_thread_replied``)."""
    plan = await _projection_of(db, account_id, message_row, matches)
    if plan is None:
        return None
    await _write_projection(db, account_id, message_row, plan)
    return plan[2]


async def _projection_of(
    db: Any, account_id: str, message_row: Any, matches: list[dict[str, Any]],
) -> tuple[str, str, str | None, dict[str, Any]] | None:
    """The READ half of :func:`project_reply_status_from_matches`: the
    ``(status, reason, label, mark)`` that the projection writes, or None for
    a row with no thread. It writes nothing.

    ``mark`` (APR-2) is the keyword of the approval mark for the writer
    (``approval_ask.write_mark``). With the flag off it is ``{}``. With the
    flag on it is the mark of the chosen match when the decided status
    holds one (only the determined match of the resolver can). Every other
    projection gets the mark None, so the writer writes NULL: a plain rule
    match, the fallback of ``_resolve_on`` and a self-only thread (APR-2
    fix round 3)."""
    thread_id = getattr(message_row, "thread_id", None)
    if not thread_id:
        return None
    chosen, reason, mark = "", "", {}
    for m in matches or []:
        key = _match_conversation_key(m)
        if not key:
            continue
        if not chosen or (_CONVERSATION_PRIORITY.index(key)
                          < _CONVERSATION_PRIORITY.index(chosen)):
            chosen, reason = key, (m.get("reason") or "")
            mark = approval_ask.match_carry(m)
    status = _CONVERSATION_RULE_STATUS.get(chosen, "FYI")
    # D-EM-27: an open status needs a participant outside the member's own
    # mailboxes. Without one, the thread is FYI, and the FYI label replaces
    # the open label that the matched rule put on (review round 1).
    if status in ("NEEDS_REPLY", "AWAITING") and await _thread_is_self_only(
            db, account_id, thread_id):
        chosen, status, reason, mark = "FYI", "FYI", SELF_ONLY_REASON, {}
    return (status, reason or "Auto-classified",
            _THREAD_STATUS_MAP[chosen][1] if chosen else None,
            approval_ask.write_mark(mark))


async def _write_projection(
    db: Any, account_id: str, message_row: Any,
    plan: tuple[str, str, str | None, dict[str, Any]],
) -> None:
    """The WRITE half of :func:`project_reply_status_from_matches`."""
    status, reason, _label, mark = plan
    # preserve_done: this is an AUTOMATED inbound re-projection — never let a
    # trailing FYI/notification silently re-open a thread the user marked DONE
    # (only a genuine NEEDS_REPLY re-opens it). A non-empty reason keeps the row
    # from looking like an un-determined blank so the backfill doesn't re-chew it.
    await _upsert_thread_status(
        db, account_id, message_row.thread_id, status, message_row.id,
        getattr(message_row, "received_at", None),
        reason, preserve_done=True, **mark)


async def project_and_reconcile(
    db: Any, provider: Any, account_id: str, message_row: Any,
    matches: list[dict[str, Any]], *, labels: bool,
) -> str | None:
    """The projection of the status, then the reconcile of the labels when
    *labels* is true and a conversation rule matched. Returns the label.

    The caller is "Process past emails", until EM-T4a-4. The two jobs of
    EM-T4a-3 call :func:`project_for_labels`, which sets no label in the block.

    With the flag off this is the order of before. Task 3995, with
    ``EMAIL_MARK_DONE_ORGS`` on (§6.6 "The locks"): the reconcile, with its
    provider calls, runs FIRST, and the status row is the LAST write. So the
    block holds the status row across no I/O and waits for no row after it,
    and a Mark done waits at most for the commit. The reconcile asks the hold
    as before, and an automated write keeps a held row, so the result is the
    same.
    """
    if not mark_done.mark_done_on():
        keep_label = await project_reply_status_from_matches(
            db, account_id, message_row, matches)
        if keep_label and labels:
            await _reconcile_thread_labels(
                db, provider, account_id, message_row.thread_id, keep_label)
        return keep_label
    plan = await _projection_of(db, account_id, message_row, matches)
    if plan is None:
        return None
    if plan[2] and labels:
        await _reconcile_thread_labels(
            db, provider, account_id, message_row.thread_id, plan[2])
        # The hold may have begun during the provider calls of the reconcile.
        await mark_done.recheck_after_io(
            db, provider, account_id, [message_row.thread_id])
    await _write_projection(db, account_id, message_row, plan)
    return plan[2]


async def project_for_labels(
    db: Any, account_id: str, message_row: Any,
    matches: list[dict[str, Any]], *, labels: bool,
) -> LabelStep | None:
    """The projection of a job, in its block (EM-T4a-3 item 3, PR 5). It writes
    the status row and changes no label. The caller gives the returned step to
    ``label_settle.settle_step`` after the commit, with no session open.

    None when no conversation rule matched, when *labels* is false, and for a
    rule that proposes (EM-G11c2, G5): its label waits for the member."""
    label = await project_and_reconcile(
        db, None, account_id, message_row, matches, labels=False)
    if not (label and labels) or conversation_match_proposes(matches):
        return None
    return await label_step(db, account_id, message_row.thread_id, label)


# The thread-status judgment is hard to do well on a weak model (it's a
# multi-turn "whose court is it?" call), and any wrong/empty answer collapses to
# the AWAITING fallback — so default to a mid tier. Configurable hook left for
# a future per-account "status" model role.
_STATUS_MODEL = "tier-balanced"
#: The one retry of the old status call, after an answer that we cannot read.
#:
#: 🔴 **Measured 2026-10-02 to 10-08 (usage_event).** The retry used to be
#: `tier-powerful`. The Router binds `tier-balanced` and `tier-powerful` to ONE
#: model, `deepseek/deepseek-v4-pro`, so the retry asked the same model the
#: same question. Each failed ask cost two calls that failed the same way:
#: 4,755 and 4,616 calls, 10,598 credits, all at the output cap.
#:
#: The retry is now a DIFFERENT and cheaper model. An unreadable answer is a
#: format slip, and a second model is the useful second opinion. When this
#: tier resolves to the model of the first try, :func:`_status_retry_model`
#: skips the retry. Fence: ``tests/unit/test_email_ai_cost.py``.
_STATUS_RETRY_MODEL = "tier-fast"
#: The output cap of the old status call. The answer is one JSON object with
#: a key and a one-line reason, which is less than 100 tokens.
_STATUS_MAX_TOKENS = 300
#: The reasoning budget of the old status call: none.
#:
#: 🔴 **The root cause of the failed status calls (WS-17, 2026-10-09).**
#: `deepseek/deepseek-v4-pro` thinks by default (``model_limits`` marks it
#: ``reasoning``, and ``customer_console/reasoning.py`` records that it sends
#: ``reasoning_content`` with no ``thinking`` parameter). The vendor counts
#: the reasoning tokens in ``completion_tokens``. So the model spent the old
#: cap of 500 tokens on reasoning. It stopped with ``finish_reason=length``
#: before it wrote the JSON, ``content`` was empty, ``_safe_json`` read None,
#: and the call fell back to a guessed ``· auto`` status. 98% of the calls
#: stopped at exactly 500 output tokens. The question is a choice of four
#: keys, so it needs no reasoning. litellm sends ``{"type": "disabled"}`` to
#: DeepSeek as it is (``DeepSeekChatConfig.map_openai_params``), and the
#: Router forwards ``thinking`` (``acb_llm.routed._FORWARDABLE``).
_STATUS_THINKING: dict[str, str] = {"type": "disabled"}


def _status_retry_model(model: str) -> str:
    """The tier of the one retry of the old status call, or "" for no retry.

    Off the Router, no retry when :data:`_STATUS_RETRY_MODEL` resolves to the
    model of the first try (``acb_llm.context.resolve_underlying_model``, the
    check that ``acompletion_with_fallback`` uses). A second ask of the same
    model is a second bill for the same failure.

    ⚠️ **On the Router the local table is not the binding** (review round 1).
    ``resolve_underlying_model`` reads ``acb_llm.client._TIER_MODEL``, and
    the Console ``tier_binding`` decides a routed call. So on the Router
    only the tier names are compared, and the two differ. The named
    constraint ``STATUS_TIER_CONSTRAINT`` says what the operator keeps true.
    """
    from acb_llm.context import resolve_underlying_model
    from acb_llm.routed import routing_is_on

    retry = _STATUS_RETRY_MODEL
    if not retry or retry == model:
        return ""
    if routing_is_on():
        return retry
    if resolve_underlying_model(retry) == resolve_underlying_model(model):
        return ""
    return retry


#: ADVISORY (R7: no test can read the live Console). What the operator keeps
#: true for the old status call, when the Router serves it:
#:
#: 1. ``tier-balanced`` and ``tier-fast`` bind DIFFERENT models. Else the
#:    retry asks the same model twice.
#: 2. Each one binds a model that takes ``thinking``: DeepSeek or Anthropic.
#:    The Console sends ``thinking`` to litellm with no ``drop_params``, so an
#:    OpenAI model raises ``UnsupportedParamsError``. The ask then falls back
#:    to a guessed status (review round 1, measured on litellm 1.103.0).
#:
#: ``test_email_ai_cost.py`` holds the SEED to both (``002_seed_catalog.sql``),
#: which is the binding of a new Console. A later binding is an operator act.
STATUS_TIER_CONSTRAINT = (
    "tier-balanced and tier-fast bind different models, and each takes thinking")


# How many chars of the thread the determiner reads. Kept as the TAIL (newest
# messages, incl. the user's closing reply) — never the head, which is what's
# safe to drop as a thread grows.
_THREAD_PROMPT_BUDGET = 8000


def _clip_thread_for_prompt(thread_text: str, limit: int = _THREAD_PROMPT_BUDGET) -> str:
    """Trim ``thread_text`` to its TAIL within ``limit`` chars.

    The determiner reads the thread oldest→newest, but when it's too long the
    OLDEST messages are the safe ones to drop — the status hinges on the NEWEST
    ones (especially the user's closing reply, which callers append last). The
    old ``thread_text[:6000]`` head-slice dropped exactly those, so a long thread
    the user had just replied to read as ending on the other person's message →
    AWAITING. Snap the cut to a message boundary so we never start mid-message,
    and mark the elision."""
    if len(thread_text) <= limit:
        return thread_text
    tail = thread_text[-limit:]
    sep = "\n\n---\n\n"
    idx = tail.find(sep)
    if idx != -1:
        tail = tail[idx + len(sep):]
    return "[… earlier messages omitted …]\n\n---\n\n" + tail


def _status_user_prompt(thread_text: str, user_email: str, about: str) -> str:
    """The user message of the OLD status call. Since EM-T5b-1, ``decide``
    does not use this text. It gets the thread as facts (`_status_state`)."""
    ctx = f"You are acting on behalf of: {user_email}\n"
    if (about or "").strip():
        ctx += f"{about.strip()[:1200]}\n"
    return (
        f"{ctx}\nEmail thread (oldest to newest):\n"
        f"{_clip_thread_for_prompt(thread_text)}\n\n"
        "Determine the current status of this thread."
    )


# ── The thread status on `decide` (EM-T5b-1, §10.4.8) ─────────────────────────
#
# The state is the thread as FACTS: one object for each message, with the
# side that sent it. The rubric of the old system prompt is in the criteria,
# one clause for each key, and in the guidance. No instruction names a key.

#: ``_msg_scope`` → the ``side`` of a message in the state.
_SIDE = {"self": "owner", "internal": "owner_organisation", "external": "other_party"}

_STATUS_QUESTION = ("What is the status of the thread in `thread`, from the side "
                    "of the mailbox owner?")
_STATUS_GUIDANCE = (
    "- Weigh the whole thread. The last message decides whose turn it is. An "
    "earlier open question counts only when the last message did not resolve it.",
    "- A message whose `side` is \"owner\" or \"owner_organisation\" is from the "
    "owner's side. A reply from the owner's organisation means that the owner's "
    "side acted.",
    "- When someone else promised something, the other party owes the next step.",
    "- When the owner promised a later reply or deliverable, the owner owes a reply.",
    "- When `last_message_side` is the owner's side, and that message asks nothing "
    "and promises nothing, the thread is complete.",
    "- A message where `owner_cc_only` is true, with no direct ask, needs no reply.",
)

# ── The approval mark (APR-2, §26.2) ───────────────────────────────────────
#
# With `EMAIL_APPROVAL_ASK_ORGS` on, the ONE status request also asks
# `approval`, a boolean. The status guidance gets one more clause, and the
# state gets `mailbox_owner.name`. With the flag off none of this is sent.

#: The clause that the status guidance gets with the mark (§26.2 item 4).
_APPROVAL_STATUS_CLAUSE = (
    "- A Cc message that names the owner and asks for an approval is a direct ask.")
_APPROVAL_QUESTION = ("Does the thread in `thread` ask the mailbox owner to "
                      "approve, sanction or sign off a thing?")
_APPROVAL_GUIDANCE = (
    "- Weigh the newest message that is not from the owner's side.",
    "- A message where `owner_cc_only` is true counts when it names the owner "
    "(`mailbox_owner.name`) and asks the owner for an approval.",
    "- A notice that an approval already happened is not an ask.",
    "- A request for information, a meeting or a reply, with no approval in "
    "it, is not an approval ask.",
)
#: APR-6 (task 6430, §26.2 item 8): the clauses for a thread whose newest
#: message is from a colleague of the owner. The state then holds the
#: recipients of that newest message (`build_thread_context`). A thread
#: with the other party last keeps the clauses above, byte for byte.
_COLLEAGUE_STATUS_CLAUSE = (
    "- When a colleague of the owner sent the newest message, and it asks the "
    "owner for an approval, the owner owes the next step.")
_COLLEAGUE_APPROVAL_GUIDANCE = (
    "- Weigh the newest message that the owner did not send.",
    *_APPROVAL_GUIDANCE[1:],
    "- An ask to another person, with the owner on Cc, is not an ask to the owner.",
)
_APPROVAL_CRITERIA = {
    "true": ("The mail asks the owner to approve, sanction or sign off a "
             "thing, such as a payment, an order to buy, a quote, leave or a "
             "document."),
    "false": ("Any other ask, a notice that an approval already happened, or "
              "no ask."),
}

#: The criteria copy the old rubric (`_llm_determine_thread_status`, the
#: CRITERIA block and the FYI clause), one clause for each key. They say
#: "the owner" where the old prompt said "the user", to match the state, and
#: they name a meaning where the old prompt named a key.
_STATUS_CRITERIA = {
    "REPLY": (
        "The owner needs to reply. Someone asked the owner a direct question or "
        "requested info/action and the owner hasn't addressed it; OR the owner "
        "promised a follow-up/deliverable and hasn't sent it. A clarifying "
        "question that got answered while a commitment is still pending still "
        "needs a reply."),
    "AWAITING_REPLY": (
        "Waiting for the other party. The ball is in the OTHER person's court: "
        "the owner asked/requested and is still waiting, or someone else owes an "
        "action. If the owner's request was already fulfilled, the owner is NO "
        "longer awaiting."),
    "DONE": (
        "The thread is complete. All questions answered and requests fulfilled, "
        "the conversation concluded, or the owner sent info/recommendations and "
        "isn't waiting for anything. Taking ownership ('I'll handle it') fulfils "
        "a request unless it promises a later deliverable."),
}
_STATUS_FYI = (
    "No reply needed. There are absolutely no questions, requests, or pending "
    "actions anywhere in the thread, and the owner RECEIVED the last message. A "
    "message where the owner is only on Cc (not in To) and isn't directly asked "
    "anything needs no reply.")


def _status_correction_notes(corrections: str) -> list[str]:
    """The correction notes for the ``decide`` instructions, newest first.

    ``_status_corrections_block`` returns a :class:`StatusCorrections`, which
    carries the notes in their ``decide`` order with no rule-name prefix. The
    status path makes no new DB read for them. A plain text (a caller with
    no block of ours) falls back to its ``- note`` lines, newest first. The
    block lists the account-wide notes first, so reversing it puts the
    conversation-rule notes first too.
    """
    notes = getattr(corrections, "decide_notes", None)
    if notes is not None:
        return [n.strip() for n in notes if n and n.strip()]
    start = (corrections or "").find("\n- ")
    if start == -1:
        return []
    body = corrections[start + 3:]
    return [n.strip() for n in reversed(body.split("\n- ")) if n.strip()]


def _status_state(
    messages: list[dict[str, Any]], user_email: str, about: str,
    *, user_sent_last: bool,
) -> dict[str, Any]:
    """The state of the thread status: the newest messages within the budget
    of the old prompt (``_THREAD_PROMPT_BUDGET``), oldest first.

    ``last_message_side`` follows ``user_sent_last``, the same fact that
    decides FYI for the old call, so the two cannot disagree.

    APR-6: the recipients of a colleague message do not count in the budget.
    So a long Cc list never pushes an older message out, such as a customer's
    question. Only the newest message can hold them, at most 1,000 characters
    for each list, and a message with none counts as before.
    """
    kept: list[dict[str, Any]] = []
    size = 0
    for msg in reversed(messages):
        counted = msg if msg.get("side") != "owner_organisation" else {
            **msg, "to": "", "cc": "", "owner_cc_only": False}
        cost = len(json.dumps(counted, ensure_ascii=False, default=str))
        if kept and size + cost > _THREAD_PROMPT_BUDGET:
            break
        kept.append(msg)
        size += cost
    kept.reverse()
    if user_sent_last:
        last = messages[-1].get("side") if messages else None
        last_side = last if last in ("owner", "owner_organisation") else "owner"
    else:
        last_side = "other_party"
    return {
        "thread": kept,
        "earlier_messages_omitted": len(messages) - len(kept),
        "last_message_side": last_side,
        "mailbox_owner": {
            "address": decide_features.clip_fact(user_email, 320),
            "about": decide_features.clip_fact(str(about or "").strip(), 1200),
        },
    }


def _status_question(
    messages: list[dict[str, Any]] | None, user_email: str, about: str,
    *, user_sent_last: bool, corrections: str = "",
    approval: approval_ask.Ask | None = None,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """The ``decide`` request for the thread status (EM-T5b-1), for `shadow` and `on`.

    FYI is an option only when ``last_message_side`` is ``other_party``,
    which is when the owner's side did NOT send last, as in the old call.
    Returns None (skip) when the caller has no structured messages.

    APR-2 (§26.2): with ``approval`` (``approval_ask.read_ask``, so the flag
    lists the org and the mode is ``on``), the SAME request also asks the
    boolean ``approval``. The status guidance gets
    :data:`_APPROVAL_STATUS_CLAUSE`, and the state gets
    ``mailbox_owner.name``. With None, or :data:`approval_ask.CLEAR` (the
    owner sent last), the request is the old one.

    APR-6 (§26.2 item 8): ``read_ask`` asks the mark with our side last only
    when a colleague sent last. So ``user_sent_last`` with an ask means that,
    and the request then holds the colleague clauses.
    """
    if not messages:
        return None
    from acb_llm import BooleanQuestion, ChoiceQuestion  # `shadow` and `on` only

    state = _status_state(messages, user_email, about, user_sent_last=user_sent_last)
    criteria = dict(_STATUS_CRITERIA)
    if state["last_message_side"] == "other_party":
        criteria["FYI"] = _STATUS_FYI
    guidance = _STATUS_GUIDANCE
    asks = isinstance(approval, approval_ask.ApprovalAsk)
    approval_guidance = _APPROVAL_GUIDANCE
    if asks:
        guidance = (*_STATUS_GUIDANCE, _APPROVAL_STATUS_CLAUSE)
        if user_sent_last:  # a colleague, never the owner (`read_ask`)
            guidance = (*guidance, _COLLEAGUE_STATUS_CLAUSE)
            approval_guidance = _COLLEAGUE_APPROVAL_GUIDANCE
        state["mailbox_owner"]["name"] = decide_features.clip_fact(
            approval.owner_name, approval_ask.NAME_CLIP)
    questions: dict[str, Any] = {
        "status": ChoiceQuestion(
            instructions=decide_features.instructions(
                _STATUS_QUESTION, guidance,
                _status_correction_notes(corrections)),
            criteria={k: decide_features.clip(v) for k, v in criteria.items()},
        )}
    if asks:
        questions["approval"] = BooleanQuestion(
            instructions=decide_features.instructions(
                _APPROVAL_QUESTION, approval_guidance),
            criteria=_APPROVAL_CRITERIA,
        )
    return state, questions


def _status_keys(user_sent_last: bool) -> tuple[str, ...]:
    """The status options: FYI only when the owner's side did NOT send last."""
    return ("REPLY", "AWAITING_REPLY", "DONE") + (() if user_sent_last else ("FYI",))


#: The bar of a thread status whose conversation rule MOVES mail (EM-T5b-2
#: fix round 3). The status selects the rule, and the runner then runs its
#: actions. A wrong move hides real mail from the inbox, so the status needs
#: the 0.7 of a rule that moves mail (§10.4.8 "Thresholds"). A status whose
#: rule only labels keeps the plurality of the choice.
_STATUS_MOVE_THRESHOLD = 0.7


def _read_approval(decision: Any) -> tuple[bool | None, float | None]:
    """The approval mark of a ``decide`` answer (APR-2, §26.2 items 6 and 7).

    True at :data:`_STATUS_MOVE_THRESHOLD` (0.7) or more, False under it.

    A missing ``approval`` answer, or a boolean answer with no probability,
    never reaches this function: the parse of ``acb_llm.decide._decision``
    refuses it, and the WHOLE decision is void, as for each question
    (§26.2 item 7). A ``decision`` with no ``approval`` raises here too, so
    ``decide_features.ask`` reads it as no decision. The None path catches
    only a parsed probability that is out of 0 to 1, or NaN."""
    probability = float(decision["approval"].probability)
    if not 0.0 <= probability <= 1.0:  # NaN fails this test too
        return None, None
    return probability >= _STATUS_MOVE_THRESHOLD, probability


def _read_status(
    decision: Any, user_sent_last: bool, move_keys: frozenset[str] = frozenset(),
    *, approval: approval_ask.Ask | None = None,
) -> tuple[tuple[str, bool], dict[str, Any]]:
    """The thread status that a ``decide`` answer gives, in ``on``.

    Returns ``(status, reaches_bar)``. The choice decides the status. When
    the status is in ``move_keys`` (its conversation rule moves mail), it
    must also reach :data:`_STATUS_MOVE_THRESHOLD` with its own probability,
    or ``reaches_bar`` is False. With no ``move_keys`` it is always True.
    An answer that is not one of our option keys raises, and
    ``decide_features.ask`` then logs ``unreadable`` and gives no decision.
    The log fields are our own key and numbers only.

    APR-2: with ``approval`` (the request asked the mark), the status is an
    :class:`approval_ask.Verdict` with the mark of :func:`_read_approval`,
    and the log gets ``approval`` and ``p_approval``. With
    :data:`approval_ask.CLEAR` it is a Verdict with the mark None, and no
    answer of the mark is read. With None it is the old plain tuple.
    """
    answer = decision["status"]
    keys = _status_keys(user_sent_last)
    if answer.choice not in keys:
        raise ValueError("an option outside the question")
    # The probability of the chosen key, as `engine._read_rule_match` reads
    # the `conv` choice: the confidence when the map does not name the key.
    probability = float(answer.probabilities.get(
        answer.choice, answer.confidence or 0.0))
    moves = answer.choice in move_keys
    reaches_bar = not moves or probability >= _STATUS_MOVE_THRESHOLD
    fields: dict[str, Any] = {
        "answer": answer.choice,
        "confidence": answer.confidence,
        "margin": decide_features.top_margin(answer.probabilities),
        "options": len(keys),
        "p_answer": round(probability, 4),
        "moves": moves,
        "move_bar_met": reaches_bar,
    }
    if approval is None:
        return (answer.choice, reaches_bar), fields
    if approval is approval_ask.CLEAR:
        fields["approval"] = None
        return approval_ask.Verdict(answer.choice, reaches_bar, None), fields
    mark, p_mark = _read_approval(decision)
    fields["approval"] = mark
    fields["p_approval"] = None if p_mark is None else round(p_mark, 4)
    return approval_ask.Verdict(answer.choice, reaches_bar, mark), fields


async def _decide_thread_status(
    thread_messages: list[dict[str, Any]] | None, user_email: str, about: str,
    *, user_sent_last: bool, corrections: str,
    account_id: str | None, message_id: str | None, member: str | None,
    move_keys: frozenset[str] = frozenset(),
    approval: approval_ask.Ask | None = None,
    rider: decide_features.Rider | None = None,
) -> tuple[str, bool]:
    """The thread status in ``on``: the ``decide`` answer decides.

    EM-T5b-2 (D-EM-8). No LLM call is made. With no decision this raises
    ``engine.DecisionUnavailable``. Each caller then writes nothing, and a
    later cycle asks again.

    The second value is ``reaches_bar`` of :func:`_read_status`. It is False
    only when the status is in ``move_keys`` and its probability is under
    :data:`_STATUS_MOVE_THRESHOLD` (fix round 3). Only the resolver passes
    ``move_keys``. With none the value is always True, so a decided status
    is confident and never gets the ``· auto`` tag (item 7).

    APR-2: with ``approval`` (``approval_ask.read_ask``), the one request
    also asks the mark, and the verdict is an :class:`approval_ask.Verdict`.
    With None, the request is the old one.
    """
    # Lazy: the engine imports this module.
    from gateway.routes.email.automation.engine import DecisionUnavailable

    verdict = await decide_features.ask(
        "email.thread_status", account_id=account_id, message_id=message_id,
        build=lambda: _status_question(
            thread_messages, user_email, about,
            user_sent_last=user_sent_last, corrections=corrections,
            approval=approval),
        read=lambda decision: _read_status(
            decision, user_sent_last, move_keys, approval=approval),
        member=member, **decide_features.rider_kw(rider),
    )
    if verdict is None:
        raise DecisionUnavailable("decide gave no thread status")
    return verdict


async def _llm_determine_thread_status(
    thread_text: str, user_email: str, about: str, *, user_sent_last: bool = True,
    model: str = _STATUS_MODEL, corrections: str = "",
    account_id: str | None = None,
    thread_messages: list[dict[str, Any]] | None = None,
    message_id: str | None = None,
    member: str | None = None,
    move_keys: frozenset[str] = frozenset(),
    approval: approval_ask.Ask | None = None,
    rider: decide_features.Rider | None = None,
) -> tuple[str, bool]:
    """Determine an email thread's status from the user's perspective — a faithful
    port of inbox-zero's aiDetermineThreadStatus.

    Returns ``(status, confident)`` where status is REPLY / AWAITING_REPLY /
    DONE (and FYI only when the user did NOT send last). ``confident`` is
    False when the call FELL BACK (LLM error, unparseable, or out-of-set) — the
    fallback is always AWAITING_REPLY/FYI, a one-directional bias, so callers
    should treat a non-confident status as PROVISIONAL (mark it for re-check)
    instead of trusting a fabricated AWAITING. One escalating retry to a stronger
    tier is attempted before falling back.

    EM-T5b-1: ``thread_messages`` is ``ThreadContext.messages``, the thread as
    facts for the ``decide`` state. With none, the shadow call is skipped.
    ``thread_text`` stays for the old call. ``message_id`` goes into each
    ``decide`` log line.

    EM-T5b-2: in ``on``, the ``decide`` answer decides and no LLM call is
    made (:func:`_decide_thread_status`). No answer raises
    ``engine.DecisionUnavailable``. ``member`` is the mailbox owner, for a
    deployment Router key. ``move_keys`` (``on`` only) names the statuses
    whose conversation rule moves mail. In ``on`` the second value is then
    False for such a status under the move bar (fix round 3).

    APR-2: ``approval`` is ``approval_ask.read_ask`` of the read step. It
    reaches ``on`` only. ``off`` and ``shadow`` ask no mark (§26.1). A
    caller passes it only when it is not None, so with the flag off each
    call keeps its old arguments."""
    if decide_features.mode_for("email.thread_status") == "on":
        return await _decide_thread_status(
            thread_messages, user_email, about,
            user_sent_last=user_sent_last, corrections=corrections,
            account_id=account_id, message_id=message_id, member=member,
            move_keys=move_keys, **approval_ask.carry(approval),
            **decide_features.rider_kw(rider))

    async def _old() -> tuple[str, bool]:
        fallback = "AWAITING_REPLY" if user_sent_last else "FYI"
        try:
            fyi_state = "" if user_sent_last else "\n* FYI - No reply needed"
            fyi_opt = "" if user_sent_last else "FYI, "
            fyi_rules = "" if user_sent_last else (
                "\n- FYI: ONLY when there are absolutely no questions, requests, or "
                "pending actions anywhere in the thread, and the user RECEIVED the "
                "last message. A message where the user is only on Cc (not in To) "
                "and isn't directly asked anything is FYI, not REPLY.")
            last_rule = (
                "\n- Because the user sent the last email, FYI is NOT an option: "
                "choose AWAITING_REPLY if waiting on a response, or DONE if the "
                "thread is complete. If the user's last message asks no question and "
                "makes no commitment (e.g. a thank-you, acknowledgement, or 'sounds "
                "good'), prefer DONE." if user_sent_last else "")
            sys_prompt = (
                "You analyze an email thread and determine its current status from "
                "the user's perspective. It is in ONE of these mutually exclusive "
                "states:\n"
                "* REPLY - the user needs to reply\n"
                "* AWAITING_REPLY - waiting for the other person to respond/act"
                f"{fyi_state}\n* DONE - the thread is complete\n\n"
                "CRITERIA:\n"
                "- REPLY: someone asked the user a direct question or requested "
                "info/action and the user hasn't addressed it; OR the user promised "
                "a follow-up/deliverable and hasn't sent it. A clarifying question "
                "that got answered while a commitment is still pending is still "
                "REPLY.\n"
                "- AWAITING_REPLY: the ball is in the OTHER person's court — the user "
                "asked/requested and is still waiting, or someone else owes an "
                "action. If the user's request was already fulfilled, they are NO "
                "longer awaiting.\n"
                "- DONE: all questions answered and requests fulfilled, the "
                "conversation concluded, or the user sent info/recommendations and "
                "isn't waiting for anything. Taking ownership ('I'll handle it') "
                "fulfils a request unless it promises a later deliverable."
                f"{fyi_rules}\n\n"
                "RULES: weigh the WHOLE thread but the LAST message decides whose "
                "court the ball is in now; an earlier unanswered question/request "
                "still governs only if the last message didn't resolve it. A message "
                "marked '(you sent)' or '(your organisation sent)' is from YOUR side — "
                "a reply from the user's own organisation counts as your side having "
                "acted, so the ball is then in the OTHER party's court. If "
                "SOMEONE ELSE promised something → AWAITING_REPLY; if the USER "
                "promised a future reply/deliverable → REPLY."
                f"{last_rule}"
                # The user's own corrections outrank the generic criteria — that is
                # what a correction IS. Same contract as the classifier prompt
                # (engine._global_guidance_block), so a lesson taught via Fix
                # steers conversation-status calls too, not only cleanup picks.
                f"{corrections}\n\n"
                'Respond with ONLY a JSON object: {"status": "<one of REPLY, '
                f'AWAITING_REPLY, {fyi_opt}DONE>", "rationale": "<one line>"}}.'
            )
            user_prompt = _status_user_prompt(thread_text, user_email, about)
            allowed = {"REPLY", "AWAITING_REPLY", "DONE"}
            if not user_sent_last:
                allowed.add("FYI")
            messages = [{"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt}]
            # The configured tier, then at most ONE retry on a different,
            # cheaper model. Each try asks for no reasoning, so the cap holds
            # the answer (`_STATUS_THINKING`). A wrong or empty answer here
            # always biases AWAITING, so the retry is cheap insurance.
            attempts = [model]
            retry = _status_retry_model(model)
            if retry:
                attempts.append(retry)
            for attempt_model in attempts:
                data, content, _used = await _llm_json(
                    attempt_model, messages, max_tokens=_STATUS_MAX_TOKENS,
                    feature="thread_status",
                    thinking=dict(_STATUS_THINKING),
                )
                st = ((data.get("status") if isinstance(data, dict) else "") or "")
                st = _canon_status_key(st)  # tolerate a legacy TO_REPLY/ACTIONED reply
                if st in allowed:
                    return st, True
                # Our own numbers only, never the reply text: it can quote mail.
                _log.warning("email.determine_status_unreadable",
                             model=attempt_model, content_chars=len(content or ""),
                             parsed=isinstance(data, dict))
            return fallback, False
        except LLMBudgetExhausted:
            # EM-T4b item 13: a spent daily budget is not an answer. Raise it
            # again and write no `· auto` fallback, so nothing guesses a
            # status, and a later cycle asks again.
            raise
        except Exception as exc:  # noqa: BLE001
            _log.warning("email.determine_status_failed", error=str(exc)[:160])
            return fallback, False

    # EM-T5: in `shadow` mode `decide` runs beside the old call. The result is
    # ALWAYS the old call's, compared after the escalation, and the log keeps
    # the old `confident` flag (§10.4.4 item 9). EM-T5b-1 rebuilt the question
    # to the System One conventions (§10.4.8).
    keys = _status_keys(user_sent_last)
    return await decide_features.shadow(
        "email.thread_status", _old, account_id=account_id, message_id=message_id,
        build=lambda: _status_question(
            thread_messages, user_email, about,
            user_sent_last=user_sent_last, corrections=corrections),
        compare=decide_features.compare_choice(
            lambda r: r[0], qid="status", options=len(keys),
            extra_of=lambda r: {"confident": bool(r[1])},
            keys=keys),
    )


def _msg_scope(
    r: Any, self_email: str,
    extra_domains: frozenset[str] | set[str] = frozenset(),
    self_addresses: frozenset[str] | set[str] = frozenset(),
) -> str:
    """Direction of one stored message: 'self' (the owner sent it — folder='sent'
    or the from-address is the owner), 'internal' (the owner's organisation sent
    it — same/extra domain), or 'external'. The 'sent' folder is authoritative for
    'self' so an owner reply mirrored before its from-address resolves is still
    recognised as ours.

    ``self_addresses`` holds each mailbox of the member (D-EM-27), so mail from
    another mailbox of the member is 'self' and never makes a thread
    "awaiting your reply"."""
    if (getattr(r, "folder", "") or "").lower() == "sent":
        return "self"
    raw = getattr(r, "from_address", None)
    frm = raw if isinstance(raw, dict) else json.loads(raw or "{}")
    return sender_scope(frm.get("email", ""), self_email, extra_domains,
                        self_addresses=self_addresses)


def _fmt_thread_msg(
    r: Any, self_email: str = "",
    extra_domains: frozenset[str] | set[str] = frozenset(),
    attach_line: str = "",
    self_addresses: frozenset[str] | set[str] = frozenset(),
) -> str:
    frm = r.from_address if isinstance(r.from_address, dict) \
        else json.loads(r.from_address or "{}")
    sender = frm.get("name") or frm.get("email") or "?"
    scope = _msg_scope(r, self_email, extra_domains, self_addresses)
    direction = {
        "self": " (you sent)",
        "internal": " (your organisation sent)",
    }.get(scope, "")
    lines = [f"From: {sender}{direction}"]
    # Recipients on INBOUND messages so the determiner can tell a direct (To)
    # recipient from a Cc-only one (Cc-only + no ask → FYI, not Reply).
    if scope == "external":
        to = _fmt_addr_list(getattr(r, "to_addresses", None))
        cc = _fmt_addr_list(getattr(r, "cc_addresses", None))
        if to:
            lines.append(f"To: {to}")
        if cc:
            lines.append(f"Cc: {cc}")
        # Deterministic recipient-role signal — don't make the model infer it from
        # the address lists (Cc-only + no direct ask → FYI, not Reply).
        from gateway.routes.email.automation.engine import (  # noqa: PLC0415
            _recipient_role,
        )
        if _recipient_role(self_email, getattr(r, "to_addresses", None),
                           getattr(r, "cc_addresses", None),
                           self_addresses) == "cc":
            lines.append("(the user is only Cc'd here, not a direct To recipient)")
    dt = getattr(r, "received_at", None)
    if hasattr(dt, "isoformat"):
        lines.append(f"Date: {dt.isoformat()}")
    lines.append(f"Subject: {r.subject or ''}")
    if attach_line:
        lines.append(attach_line)
    body = (r.body_text or r.snippet or "").strip()
    lines.append(body[:1500])
    return "\n".join(lines)


def _thread_message(
    r: Any, self_email: str = "",
    extra_domains: frozenset[str] | set[str] = frozenset(),
    attach_line: str = "",
    self_addresses: frozenset[str] | set[str] = frozenset(),
    *, colleague_recipients: bool = False,
) -> dict[str, Any]:
    """One message of the thread as FACTS, for the ``decide`` state.

    The same facts as :func:`_fmt_thread_msg`: the sender, its side, the
    recipients and the Cc-only flag of an inbound message, the date, the
    subject, the attachment line and the body. No persona and no command.

    APR-6: with ``colleague_recipients``, a message of a colleague holds its
    recipients and the Cc-only flag too, so the question can see who is
    asked. :func:`build_thread_context` alone sets it, for the newest message.
    :func:`_status_state` leaves them out of its size count.
    """
    frm = r.from_address if isinstance(r.from_address, dict) \
        else json.loads(r.from_address or "{}")
    scope = _msg_scope(r, self_email, extra_domains, self_addresses)
    to = cc = ""
    cc_only = False
    if scope == "external" or (colleague_recipients and scope == "internal"):
        to = _fmt_addr_list(getattr(r, "to_addresses", None))
        cc = _fmt_addr_list(getattr(r, "cc_addresses", None))
        # Lazy, as in `_fmt_thread_msg`: the engine imports from this module.
        from gateway.routes.email.automation.engine import _recipient_role
        cc_only = _recipient_role(
            self_email, getattr(r, "to_addresses", None),
            getattr(r, "cc_addresses", None), self_addresses) == "cc"
    dt = getattr(r, "received_at", None)
    # `clip_fact` takes any value, so a name that is None or not text reads
    # as text, as the f-string of `_fmt_thread_msg` reads it. It also bounds
    # the JSON-escaped form that the Console measures.
    fact = decide_features.clip_fact
    return {
        "side": _SIDE.get(scope, "other_party"),
        "from": fact(frm.get("name") or frm.get("email") or "?", 320),
        "to": fact(to, 1000),
        "cc": fact(cc, 1000),
        "owner_cc_only": cc_only,
        "date": dt.isoformat() if hasattr(dt, "isoformat") else "",
        "subject": fact(getattr(r, "subject", None), 500),
        "attachments": fact(attach_line, 1000),
        "body": fact(str(r.body_text or r.snippet or "").strip(), 1500),
    }


async def _conversation_rule_for_status(
    db: Any, account_id: str, status: str,
) -> dict[str, Any] | None:
    """The account's enabled conversation rule for a determined status
    (REPLY / AWAITING_REPLY / FYI / DONE), matched by system_type or name.
    None when no such rule is enabled."""
    from gateway.routes.email.automation.rules import _load_rules  # noqa: PLC0415
    for r in await _load_rules(db, account_id):
        if r.get("enabled") and _match_conversation_key({"rule": r}) == status:
            return r
    return None


async def _enabled_conversation_rules(
    db: Any, account_id: str,
) -> dict[str, dict[str, Any]]:
    """The enabled conversation rule of each status key, in one read.

    The keys are REPLY, AWAITING_REPLY, FYI and DONE. The first rule in the
    canonical order wins, as in :func:`_conversation_rule_for_status`. Empty
    when the mailbox has no enabled conversation rule, and then the ``on``
    resolver asks no status (EM-T5b-2 fix round 3).
    """
    from gateway.routes.email.automation.rules import _load_rules
    out: dict[str, dict[str, Any]] = {}
    for r in await _load_rules(db, account_id):
        key = _match_conversation_key({"rule": r}) if r.get("enabled") else ""
        if key and key not in out:
            out[key] = r
    return out


def _move_keys(rules: dict[str, dict[str, Any]]) -> frozenset[str]:
    """The status keys whose conversation rule moves mail (fix round 3)."""
    # Lazy: the engine imports this module. `_MOVE_ACTIONS` is the one set.
    from gateway.routes.email.automation.engine import _moves_mail

    return frozenset(k for k, r in rules.items() if _moves_mail(r))


async def _thread_is_conversation(
    db: Any, account_id: str, thread_id: str,
) -> bool:
    """Is this thread a CONVERSATION — mail between people — as opposed to a
    stream of bulk mail that happens to share a thread id?

    Decided from thread STATE, not from what the latest message looks like.
    That distinction is the whole bug this exists to fix: a supplier sending an
    invoice copy into a live RFQ thread LOOKS like a receipt in isolation, and
    classifying it per-message ripped one bubble out of the middle of a
    conversation (live account, 2026-07-21).

    Two signals, cheapest first, no model calls:
      1. A status row saying NEEDS_REPLY / AWAITING / DONE — statuses that are
         only ever written from a genuine two-way judgement, which outlives
         any one message. FYI rows are deliberately NOT enough: FYI is also
         the default stamp for "nothing matched" (3,226 of the live account's
         3,535 threads carry one, newsletters included), so an FYI row alone
         proves nothing and falls through to the participation test.
      2. Real back-and-forth: ≥2 messages and OUR side (the owner or their org
         domains) has participated. A newsletter blast never trips this; a
         colleague thread or a vendor exchange does. A message from another
         mailbox of the member is our side too (D-EM-27, EM-T8e-1), through
         ``identity.SELF_ADDRESSES_SQL``.
    """
    st = (await db.execute(text(
        """SELECT 1 FROM email_thread_status
            WHERE account_id = :aid AND thread_id = :tid
              AND status IN ('NEEDS_REPLY', 'AWAITING', 'DONE')"""
    ), {"aid": account_id, "tid": thread_id})).fetchone()
    if st is not None:
        return True
    acc = (await db.execute(text(
        "SELECT email_address FROM email_accounts WHERE id = :id"
    ), {"id": account_id})).fetchone()
    self_email = ((acc.email_address if acc else "") or "").strip().lower()
    doms = {d.lower() for d in await resolve_org_domains(db, account_id)}
    if "@" in self_email:
        doms.add(self_email.split("@", 1)[1])
    if not doms:
        return False
    row = (await db.execute(text(
        f"""SELECT COUNT(*) AS n,
                  BOOL_OR(LOWER(COALESCE(folder, '')) = 'sent'
                          OR split_part(LOWER(COALESCE(
                                 from_address->>'email', '')), '@', 2)
                             = ANY(:doms)
                          OR LOWER(from_address->>'email')
                             IN ({SELF_ADDRESSES_SQL})) AS ours
           FROM email_messages
           WHERE account_id = :aid AND thread_id = :tid"""
    ), {"aid": account_id, "tid": thread_id, "doms": sorted(doms)})).fetchone()
    return bool(row and (row.n or 0) >= 2 and row.ours)


class StatusCorrections(str):
    """The corrections block of the old status prompt, plus the notes for
    ``decide`` (EM-T5b-1).

    The text is the block that the old system prompt carries, byte for byte,
    so the live path does not change. ``decide_notes`` holds the same notes in
    the order the ``decide`` instructions need: the conversation-rule notes
    first, then the account-wide notes, each group newest first. The
    corrections clip (1500 characters) cuts the end, so it drops the oldest
    note and never the newest. The notes carry no ``[<rule name>]`` prefix,
    because the preset rule named "FYI" would put an option key into the
    instructions (§6A.14 "Question conventions").
    """

    decide_notes: tuple[str, ...]

    def __new__(cls, text: str, decide_notes: tuple[str, ...] = ()) -> StatusCorrections:
        obj = super().__new__(cls, text)
        obj.decide_notes = tuple(decide_notes)
        return obj


async def _status_corrections_block(db: Any, account_id: str) -> str:
    """The user's taught corrections, rendered for the status determiner.

    Account-wide guidance plus anything attached to the conversation rules
    (Reply / Awaiting / FYI / Done). Cleanup-rule guidance is left out — "Zoho
    digests are Newsletter" has nothing to tell a determiner choosing between
    REPLY and DONE, and prompt space spent on it is pure noise. Best-effort:
    guidance failing to load must never block a status call.

    Returns a :class:`StatusCorrections`: the old text, plus the notes for
    ``decide`` from the same read."""
    try:
        from gateway.routes.email.automation.engine import (
            _load_rule_guidance,
        )
        g = await _load_rule_guidance(db, account_id)
        if not g:
            return ""
        account_wide = list(g.get("", []))
        notes = list(account_wide)
        rule_notes: list[str] = []
        conv_ids = set()
        if any(k for k in g if k):
            from gateway.routes.email.automation.rules import (
                _load_rules,
            )
            for r in await _load_rules(db, account_id):
                key = _match_conversation_key({"rule": r})
                if key:
                    conv_ids.add(str(r.get("id")))
                    own = g.get(str(r.get("id")), [])
                    for n in own:
                        notes.append(f"[{r.get('name')}] {n}")
                    # Newest first within the rule. `_load_rule_guidance`
                    # gives each list oldest first.
                    rule_notes.extend(reversed(own))
        if not notes:
            return ""
        body = "\n".join(f"- {n}" for n in notes)
        return StatusCorrections(
            "\n\nCORRECTIONS THE USER HAS MADE BEFORE (these override "
            f"your default reading):\n{body}",
            (*rule_notes, *reversed(account_wide)))
    except Exception as exc:
        _log.warning("email.status_corrections_failed",
                     account_id=account_id, error=str(exc)[:160])
        return ""


@dataclass(frozen=True)
class MovedOut:
    """A mail of a conversation that a cleanup rule moved out of the inbox."""

    message_id: str
    provider_message_id: str
    #: The local folder, in lower case.
    folder: str


async def _find_moved_out(
    db: Any, provider: Any, account_id: str, thread_id: str,
) -> list[MovedOut]:
    """The mails of the thread that OUR OWN cleanup rules moved out of it.

    Scope is deliberately narrow — exactly one thing: an APPLIED MOVE_FOLDER by
    one of the account's rules, where the message still sits in that rule's
    destination folder. If the user has since re-filed the message anywhere
    else, their move wins and it is left alone. Trash/junk/drafts are never
    touched (leaving a bin is a different decision than leaving a folder), and
    with no provider nothing moves — a local-only "move" would just be
    re-broken by the next sync."""
    if provider is None:
        return []
    rows = (await db.execute(text(
        """SELECT em.id, em.provider_message_id,
                  LOWER(COALESCE(em.folder, '')) AS folder,
                  ARRAY(SELECT ea.label FROM email_executed_rules er
                         JOIN email_actions ea ON ea.rule_id = er.rule_id
                          AND ea.type = 'MOVE_FOLDER'
                        WHERE er.message_id = em.id
                          AND er.status = 'APPLIED'
                          AND er.actions_taken @> '"MOVE_FOLDER"'
                          AND ea.label IS NOT NULL) AS move_labels
           FROM email_messages em
           WHERE em.account_id = :aid AND em.thread_id = :tid
             AND LOWER(COALESCE(em.folder, '')) NOT IN
                 ('inbox', 'sent', 'drafts', 'trash', 'junk')"""
    ), {"aid": account_id, "tid": thread_id})).fetchall()
    if not rows:
        return []
    # The folder that each rule move left, as the provider decides it
    # (WS-17 EM-G3b item 10, E-M10). A Gmail rule move files a user label
    # as ``archive``, so ``canonical_folder`` of the label would never match.
    from email_ingestion.providers.base import local_folder_after_move
    out = []
    for r in rows:
        dests = {local_folder_after_move(provider, (lbl or "").strip())
                 for lbl in (r.move_labels or []) if (lbl or "").strip()}
        dests.discard(None)
        if r.folder in dests:  # else the user re-filed it: leave it
            out.append(MovedOut(str(r.id), r.provider_message_id, r.folder))
    return out


async def _store_restored(db: Any, mail: MovedOut, new_id: str | None) -> None:
    """The local half of one move back. A move by the member meanwhile keeps
    its folder. Outlook re-keys on move, so the new id is stored in each case,
    or every later action on this message 404s (the #100 lesson)."""
    await db.execute(text(
        "UPDATE email_messages SET folder = 'inbox', updated_at = now() "
        "WHERE id = :id AND LOWER(COALESCE(folder, '')) = :was"
    ), {"id": mail.message_id, "was": mail.folder})
    if new_id and new_id != mail.provider_message_id:
        await _rekey(db, mail.message_id, mail.provider_message_id, new_id)


async def _restore_conversation_messages(
    db: Any, provider: Any, account_id: str, thread_id: str,
) -> None:
    """Bring back the mails of :func:`_find_moved_out`, in the block of the
    caller: the request jobs, until EM-T4a-4. Idempotent: restored mail is in
    the inbox and never selected again. Best-effort per message."""
    for mail in await _find_moved_out(db, provider, account_id, thread_id):
        try:
            new_id = await provider.move_to_folder(
                mail.provider_message_id, "inbox")
            await _store_restored(db, mail, new_id)
            _log.info("email.conversation_message_restored",
                      account_id=account_id, thread_id=thread_id,
                      message_id=mail.message_id, from_folder=mail.folder)
        except Exception as exc:  # one message must not abort the rest
            _log.warning("email.conversation_restore_failed",
                         account_id=account_id, message_id=mail.message_id,
                         error=str(exc)[:160])


async def read_moved_out(
    db: Any, provider: Any, account_id: str, thread_id: str | None,
    matches: list[dict[str, Any]] | None,
) -> list[MovedOut]:
    """What a job must bring back after its block: the READ half of the restore
    (EM-T4a-3 item 10). A job gives the resolver no provider, so the resolver
    moves nothing. Nothing comes back when the status of the thread did not
    decide *matches*. A failed read costs the restore only, and the next mail
    of the thread looks again."""
    if provider is None or not thread_id or not any(
            m.get("source") == "thread_status" for m in matches or []):
        return []
    try:
        async with _savepoint(db):
            return await _find_moved_out(db, provider, account_id, thread_id)
    except Exception as exc:
        _log.warning("email.conversation_restore_unread", account_id=account_id,
                     thread_id=thread_id, error_type=type(exc).__name__)
        return []


async def _still_moved_out(
    db: Any, *, account_id: str, mail: MovedOut,
) -> MovedOut | None:
    """*mail* under the id of now, or None when it left the folder of the read:
    the member filed or trashed it, or deleted it."""
    row = (await db.execute(text(
        "SELECT provider_message_id FROM email_messages "
        "WHERE id = :id AND account_id = :aid "
        "AND LOWER(COALESCE(folder, '')) = :was"
    ), {"id": mail.message_id, "aid": account_id, "was": mail.folder})).fetchone()
    return row and replace(mail, provider_message_id=row.provider_message_id)


async def restore_moved_out(
    mailbox: Mailbox, thread_id: str, moved: list[MovedOut],
) -> dict[str, str | None]:
    """Bring back *moved* with no session open (EM-T4a-3 item 10). A short block
    looks at each mail right before its move. A mail that the member filed since
    the read stays where it is, also at the provider. When the look gets no
    database, nobody knows, so the mail does not move, and the next mail of the
    thread tries again. A second short block writes each move at once. A write that finds no database goes in the block
    of the next mail. Returns ``{message id: new provider id}`` of each mail
    that moved. It never raises.

    Call it BEFORE the acts of the rule and before the final block. An act can
    file the new mail, and a restore after it would undo that."""
    account_id = mailbox.account_id
    done: dict[str, str | None] = {}
    waiting: list[tuple[MovedOut, str | None]] = []

    async def _store(db: Any) -> None:
        for mail, new_id in waiting:
            await _store_restored(db, mail, new_id)

    for planned in moved:
        try:
            mail = await own_block(partial(
                _still_moved_out, account_id=account_id, mail=planned))
        except Exception as exc:
            _log.warning("email.conversation_restore_unread",
                         account_id=account_id, thread_id=thread_id,
                         error_type=type(exc).__name__)
            continue
        if mail is None:
            _log.info("email.conversation_restore_overtaken",
                      account_id=account_id, message_id=planned.message_id)
            continue
        try:
            new_id = await mailbox.provider.move_to_folder(
                mail.provider_message_id, "inbox")
        except Exception as exc:  # one message must not abort the rest
            _log.warning("email.conversation_restore_failed",
                         account_id=account_id, message_id=mail.message_id,
                         error=str(exc)[:160])
            continue
        done[mail.message_id] = new_id
        waiting.append((mail, new_id))
        try:
            await own_block(_store)
        except Exception as exc:
            _log.warning("email.conversation_restore_waits",
                         account_id=account_id, message_id=mail.message_id,
                         error_type=type(exc).__name__)
            continue
        waiting.clear()
        _log.info("email.conversation_message_restored",
                  account_id=account_id, thread_id=thread_id,
                  message_id=mail.message_id, from_folder=mail.folder)
    if waiting:
        # The next sync reads the folder and the new id from the provider.
        _log.error("email.conversation_restore_lost", account_id=account_id,
                   thread_id=thread_id, count=len(waiting))
    await mailbox.keep()
    return done


async def _determine_status_of(
    db: Any, account_id: str, message_row: Any,
    *, move_keys: frozenset[str] = frozenset(),
) -> tuple[str, bool] | None:
    """The status of the thread of ``message_row``, over the FULL thread.

    The one status call of the resolver, in every mode, before or after the
    rule match. Returns ``(status, flag)`` as
    :func:`_llm_determine_thread_status` does, or None when the thread has
    no rows. In ``on`` it raises ``engine.DecisionUnavailable`` with no
    decision. ``move_keys`` reaches ``on`` only (fix round 3).

    A thread whose participants are all mailboxes of the member is FYI, with
    no model call (D-EM-27, :func:`_thread_is_self_only`).

    APR-2: ``approval_ask.read_ask`` decides whether the ask also asks the
    approval mark. With the flag off it reads nothing and adds no argument.
    When the owner sent last it gives ``CLEAR``, and a colleague ask is
    asked (APR-6), as in :func:`read_thread_status`, so both paths agree.
    """
    # Lazy: the engine imports this module.
    from gateway.routes.email.automation.engine import _decide_member

    if await _thread_is_self_only(db, account_id, message_row.thread_id):
        return "FYI", True
    # Thread-status classification only decides whether a thread needs a
    # reply — the knowledge base is drafting facts, pure noise + token cost
    # in this prompt. Drop it (3.5).
    about, _sig = await _load_assistant_about(
        db, account_id, include_kb=False)
    # One read gives the address of this mailbox AND each mailbox of the
    # member, which is "self" over the thread (D-EM-27, EM-T8e-1).
    me = await resolve_self(db, account_id)
    acc_email = me.address
    ctx = await build_thread_context(
        db, account_id, message_row.thread_id, acc_email,
        self_addresses=me.self_addresses)
    if ctx is None:
        return None
    row_id = getattr(message_row, "id", None)
    return await _llm_determine_thread_status(
        ctx.thread_text, acc_email, about,
        user_sent_last=ctx.our_side_last,
        corrections=await _status_corrections_block(db, account_id),
        account_id=account_id,
        thread_messages=getattr(ctx, "messages", None),
        message_id=str(row_id) if row_id is not None else None,
        member=await _decide_member(db, account_id, "email.thread_status"),
        move_keys=move_keys,
        **approval_ask.carry(await approval_ask.read_ask(
            db, account_id, our_side_last=ctx.our_side_last,
            colleague_last=ctx.colleague_last)))


async def _determined_matches(
    db: Any, provider: Any, account_id: str, thread_id: str,
    status: str, target: dict[str, Any], matches: list[dict[str, Any]],
    approval: Any = approval_ask.NO_MARK,
) -> list[dict[str, Any]]:
    """The determined rule as the ONE live match, and the rest suppressed.

    ``approval`` (APR-2) is the mark of the verdict
    (``approval_ask.carry``). When the verdict asked the mark, the
    determined match holds it under ``approval_ask.MATCH_KEY``, and
    :func:`_projection_of` takes it to the writer. With no mark the match is
    the old one."""
    determined = {"rule": target, "reason": f"Thread status: {status}",
                  "source": "thread_status", "is_primary": True}
    if approval is not approval_ask.NO_MARK:
        determined[approval_ask.MATCH_KEY] = approval
    # The losing matches ride along FLAGGED, not live. The runner logs them
    # as SKIPPED so History answers "why wasn't this filed as a Receipt?",
    # but their actions never run — running them is what moved one bubble
    # of a conversation into the Receipt folder while the thread said Done.
    suppressed = [{**m, "suppressed": "conversation"}
                  for m in matches if not _match_conversation_key(m)]
    await _restore_conversation_messages(db, provider, account_id, thread_id)
    return [determined, *suppressed]


@dataclass(frozen=True)
class StatusFirst:
    """What the ``on`` resolver learned BEFORE the rule match (fix round 3).

    ``rules`` is the enabled conversation rule of each status key, and it is
    empty when there is none (then no status is asked). ``conversation`` is
    :func:`_thread_is_conversation`. ``verdict`` is the decided
    ``(status, reaches_bar)``, or None when the status was not asked.

    WS-17 EM-T4a-2 PR-B3: ``seen`` is the read of the status for a job, from
    :func:`read_status_first`. The job asks it with no block open, through
    :func:`ask_status_first`. Then ``verdict`` stays None, and the job
    carries the answer in a :class:`JobStatus`.
    """

    rules: dict[str, dict[str, Any]]
    conversation: bool = False
    verdict: tuple[str, bool] | None = None
    seen: StatusRead | None = None


async def status_before_match(
    db: Any, account_id: str, message_row: Any,
) -> StatusFirst | None:
    """In ``on``, ask the thread status BEFORE the rule match (fix round 3).

    The rule match is a paid call too. So when the status is sure to be
    asked, it is asked first. A missing status then raises
    ``engine.DecisionUnavailable`` before the rule match is paid, and the
    email stays undecided for the next cycle (D-EM-8).

    The status is sure when the mailbox has an enabled conversation rule and
    the thread is already a conversation (:func:`_thread_is_conversation`).
    For another thread, only a conversation rule that the rule match picks
    makes the resolver ask. That ask waits for the match, because an early
    ask would pay for each email that matches no conversation rule. With no
    enabled conversation rule, no status is asked at all.

    Returns None outside ``on`` of ``email.thread_status``, and reads
    nothing then. Any failure other than ``DecisionUnavailable`` gives an
    empty plan, so the resolver keeps the per-message matches, as it does
    on a failure of its own.
    """
    if decide_features.mode_for("email.thread_status") != "on":
        return None
    # Lazy: the engine imports this module.
    from gateway.routes.email.automation.engine import DecisionUnavailable

    thread_id = getattr(message_row, "thread_id", None)
    if not thread_id:
        return StatusFirst(rules={})
    try:
        # Task 3995: a held thread needs no status, so no model is asked.
        if await mark_done.thread_is_held(db, account_id, thread_id):
            return StatusFirst(rules={})
        rules = await _enabled_conversation_rules(db, account_id)
        if not rules:
            return StatusFirst(rules={})
        conversation = await _thread_is_conversation(db, account_id, thread_id)
        verdict = (await _determine_status_of(
            db, account_id, message_row, move_keys=_move_keys(rules))
            if conversation else None)
        return StatusFirst(rules=rules, conversation=conversation, verdict=verdict)
    except DecisionUnavailable:
        raise
    except Exception as exc:  # a failed read never stops the rule match
        _log.warning("email.resolve_conversation_status_failed",
                     account_id=account_id, error=str(exc)[:160])
        return StatusFirst(rules={})


async def read_status_first(
    db: Any, account_id: str, message_row: Any,
) -> StatusFirst | None:
    """The READ half of :func:`status_before_match` for a job (WS-17
    EM-T4a-2 PR-B3). It takes ``db``, opens no block and asks no model. A job
    calls it in Block R.

    It reads the plan of fix round 3 in its order: the enabled conversation
    rules, then the conversation test. For a conversation it also reads the
    status with :func:`read_job_status`, with the move keys of the rules.
    Returns None outside ``on`` of ``email.thread_status``, and reads
    nothing then. A failed read of the plan logs and gives an empty plan, as
    :func:`status_before_match` does.
    """
    if decide_features.mode_for("email.thread_status") != "on":
        return None
    thread_id = getattr(message_row, "thread_id", None)
    if not thread_id:
        return StatusFirst(rules={})
    try:
        rules = await _enabled_conversation_rules(db, account_id)
        if not rules:
            return StatusFirst(rules={})
        conversation = await _thread_is_conversation(db, account_id, thread_id)
        move_keys = _move_keys(rules)
    except Exception as exc:  # a failed read never stops the rule match
        _log.warning("email.resolve_conversation_status_failed",
                     account_id=account_id, error=str(exc)[:160])
        return StatusFirst(rules={})
    seen = (await read_job_status(db, account_id, message_row,
                                  move_keys=move_keys)
            if conversation else None)
    return StatusFirst(rules=rules, conversation=conversation, seen=seen)


async def ask_status_first(first: StatusFirst | None) -> JobStatus:
    """The ASK half of :func:`status_before_match` for a job (PR-B3). It
    takes NO ``db``. The job calls it after Block R and BEFORE the rule-match
    ask, so the status-first order of fix round 3 stays.

    With no plan, no rule or no conversation, it asks nothing. Otherwise it
    runs :func:`ask_job_status`. "Undecided" raises ``DecisionUnavailable``
    here, so the job skips the row before the rule match is paid (D-EM-8).
    """
    # Lazy: the engine imports this module.
    from gateway.routes.email.automation.engine import DecisionUnavailable

    if first is None or not first.rules or not first.conversation:
        return NOT_ASKED
    status = await ask_job_status(first.seen)
    if status.state == UNDECIDED.state:
        raise DecisionUnavailable("decide gave no thread status")
    return status


def skip_rule_match(
    first: StatusFirst | None, status: JobStatus, *, account_id: str, job: str,
) -> bool:
    """Does the job skip the rule-match ask of this row (WS-17 EM-T16 PR-B)?

    Yes when :func:`_resolve_on` is sure to return :func:`_determined_matches`
    with this ``status``: the thread is a known conversation of the ``on``
    plan, the :class:`JobStatus` of :func:`ask_status_first` reaches the bar,
    and the mailbox has an enabled rule for it. Then the rule match only
    pays for suppressed History lines. It takes NO ``db``.

    Only with ``email_status_skips_rule_match`` (``post_sync``). A
    ``dry_run`` (``first`` None) and a new thread (``NOT_ASKED``) never
    skip. A skip logs ``email.rule_match_skipped`` with ids only, so the
    saving can be counted (H-42). Spec: ``email_app_master_plan.md``
    §10.4.17 PR-B.
    """
    if not (first is not None and first.rules and first.conversation):
        return False
    verdict = status.verdict
    if not (status.state == "verdict" and verdict is not None and verdict[1]
            and first.rules.get(verdict[0])):
        return False
    if not status_skips_rule_match():
        return False
    _log.info("email.rule_match_skipped", account_id=account_id,
              status=verdict[0], job=job)
    return True


def status_move_keys(read: Any) -> frozenset[str]:
    """The move keys of the status ask of a job (PR-B3): those of the ``on``
    plan in ``read.first``, and none outside ``on``."""
    first = read.first
    return _move_keys(first.rules) if first is not None else frozenset()


async def _resolve_on(
    db: Any, account_id: str, message_row: Any,
    matches: list[dict[str, Any]], *, provider: Any,
    first: StatusFirst | None, status: JobStatus | None = None,
) -> list[dict[str, Any]]:
    """The resolver in ``on`` of ``email.thread_status`` (fix round 3).

    ``first`` is what :func:`status_before_match` learned before the rule
    match. A caller with none gets it read here. Three rules of fix round 3:

    - With no enabled conversation rule, no status is asked.
    - A status that was not asked first is asked here only when the rule
      match picked a conversation rule.
    - A status whose rule moves mail needs :data:`_STATUS_MOVE_THRESHOLD`.
      Under the bar the rule does not run, and the per-message matches
      stand, as for a status with no enabled rule.

    ``DecisionUnavailable`` passes through, so the runner skips the row
    (D-EM-8). Any other failure keeps the per-message matches.

    WS-17 EM-T4a-2 PR-B3: a job passes ``status``, the :class:`JobStatus`
    that it asked with no block open. Then this asks no model. "Undecided"
    raises ``DecisionUnavailable``, and "not asked" or "no status" keep the
    matches. With ``status`` None it asks, as before, for the request paths.
    """
    # Lazy: the engine imports this module.
    from gateway.routes.email.automation.engine import DecisionUnavailable

    thread_id = getattr(message_row, "thread_id", None)
    if not thread_id:
        return matches
    try:
        plan = first
        if plan is None and status is None:  # a job never asks in Block W
            plan = await status_before_match(db, account_id, message_row)
        if plan is None or not plan.rules:
            return matches
        if status is not None:
            if status.state == UNDECIDED.state:
                raise DecisionUnavailable("decide gave no thread status")
            verdict = status.verdict
            if verdict is None:
                return matches
        else:
            verdict = plan.verdict
        if verdict is None:
            if plan.conversation or not any(
                    _match_conversation_key(m) for m in matches):
                # A conversation with no verdict is a thread with no rows.
                return matches
            verdict = await _determine_status_of(
                db, account_id, message_row, move_keys=_move_keys(plan.rules))
            if verdict is None:
                return matches
        status, reaches_bar = verdict
        target = plan.rules.get(status)
        if not target:
            return matches
        if not reaches_bar:
            row_id = getattr(message_row, "id", None)
            _log.info("email.thread_status_under_move_bar",
                      account_id=account_id,
                      message_id=str(row_id) if row_id is not None else None,
                      status=status)
            return matches
        return await _determined_matches(
            db, provider, account_id, thread_id, status, target, matches,
            **approval_ask.carry(verdict))
    except DecisionUnavailable:
        raise
    except Exception as exc:  # degrade to the per-message pick
        _log.warning("email.resolve_conversation_status_failed",
                     account_id=account_id, error=str(exc)[:160])
        return matches


async def resolve_conversation_status_matches(
    db: Any, account_id: str, message_row: Any,
    matches: list[dict[str, Any]] | None,
    *, provider: Any = None, first: StatusFirst | None = None,
    status: JobStatus | None = None,
) -> list[dict[str, Any]] | None:
    """A conversation has ONE classification, re-evaluated on every new message.

    inbox-zero ``determineConversationStatus`` parity for INBOUND mail — but the
    trigger is the THREAD's state, not the latest message's looks. The old gate
    ran only when the per-message match picked a conversation rule, which is
    exactly backwards: the messages that most need thread context are the ones
    that DON'T look conversational in isolation. A supplier's invoice copy
    inside a live RFQ thread matched Receipt and was moved out of the
    conversation (live account, 2026-07-21); a bare "ok noted" matched nothing
    and left the thread status stale forever.

    So: if a conversation rule matched, OR the thread is already known to be a
    conversation (``_thread_is_conversation``), the status is re-determined over
    the FULL thread — the new message is new EVIDENCE about the conversation,
    not a new thing to classify — and the determined rule becomes the single
    match whose actions run. Non-conversation matches are returned flagged
    ``suppressed``: they are logged (History must explain why Receipt didn't
    fire) but never applied, because applying them is what splintered one
    conversation into Done + Receipt + FYI chips. Messages our own rules moved
    out are brought back (``_restore_conversation_messages``). A job gives no
    ``provider``, and it brings them back after the block (``read_moved_out``).

    Bulk mail — no back-and-forth, no status row, no conversation match — is
    untouched: per-message classification stands, and no model call is spent.
    On any failure (or no enabled rule for the determined status) returns the
    input unchanged, so classification degrades to the per-message pick.

    EM-T5b-2: in ``on`` of ``email.thread_status``, a missing decision is NOT
    such a failure. ``DecisionUnavailable`` passes through the broad handler,
    so the runner skips the row, applies nothing and stamps nothing (D-EM-8).
    The ``decide`` call names the mailbox owner. Fix round 3: ``on`` runs
    :func:`_resolve_on`, with ``first`` from :func:`status_before_match`.
    ``off`` and ``shadow`` run the path below, as before.

    WS-17 EM-T4a-2 PR-B2: a job passes ``status``, the :class:`JobStatus`
    that it asked with no block open. Then the resolver asks no model and
    reads no conversation test (:func:`_resolve_asked`). With ``status``
    None it asks, as before, for the request paths of EM-T4a-4. PR-B3: in
    ``on``, :func:`_resolve_on` takes ``status`` in the same way."""
    # Lazy: the engine imports this module.
    from gateway.routes.email.automation.engine import DecisionUnavailable

    matches = matches or []
    # Task 3995: a held thread keeps its Done. No rule of it runs, and no model
    # is asked. A new inbound message ends the hold before this runs.
    if await mark_done.thread_is_held(
            db, account_id, getattr(message_row, "thread_id", None)):
        return mark_done.hold_matches(matches)
    if decide_features.mode_for("email.thread_status") == "on":
        return await _resolve_on(
            db, account_id, message_row, matches, provider=provider, first=first,
            status=status)
    thread_id = getattr(message_row, "thread_id", None)
    if not thread_id:
        return matches
    if status is not None:
        return await _resolve_asked(
            db, provider, account_id, thread_id, matches, status)
    if not any(_match_conversation_key(m) for m in matches) \
            and not await _thread_is_conversation(db, account_id, thread_id):
        return matches
    try:
        determined = await _determine_status_of(db, account_id, message_row)
        if determined is None:
            return matches
        status, _confident = determined
        target = await _conversation_rule_for_status(db, account_id, status)
        if not target:
            return matches
        return await _determined_matches(
            db, provider, account_id, thread_id, status, target, matches)
    except DecisionUnavailable:
        # `on`, and `decide` gave no status. The email is undecided, so the
        # caller skips it. It is not a failure to degrade from (D-EM-8).
        raise
    except Exception as exc:  # noqa: BLE001
        _log.warning("email.resolve_conversation_status_failed",
                     account_id=account_id, error=str(exc)[:160])
        return matches


async def _resolve_asked(
    db: Any, provider: Any, account_id: str, thread_id: str,
    matches: list[dict[str, Any]], status: JobStatus,
) -> list[dict[str, Any]]:
    """The resolver of ``off`` and ``shadow`` with the status of a job
    (WS-17 EM-T4a-2 PR-B2 items 8 and 9). It asks no model.

    "Undecided" raises ``DecisionUnavailable``, so the job skips the row
    (D-EM-8). "Not asked" and "no status" keep the per-message matches. A
    verdict runs the rest of the resolver: the enabled rule of the status
    becomes the ONE live match. A failure there keeps the matches, as before.
    """
    # Lazy: the engine imports this module.
    from gateway.routes.email.automation.engine import DecisionUnavailable

    if status.state == UNDECIDED.state:
        raise DecisionUnavailable("decide gave no thread status")
    if status.verdict is None:
        return matches
    try:
        determined, _flag = status.verdict
        target = await _conversation_rule_for_status(db, account_id, determined)
        if not target:
            return matches
        return await _determined_matches(
            db, provider, account_id, thread_id, determined, target, matches)
    except Exception as exc:
        _log.warning("email.resolve_conversation_status_failed",
                     account_id=account_id, error=str(exc)[:160])
        return matches


async def _reconcile_thread_labels(
    db: Any, provider: Any, account_id: str, thread_id: str,
    keep_label: str | None,
) -> None:
    """Enforce inbox-zero's mutually-exclusive conversation labels on a thread.

    Across EVERY message in the thread, remove the conversation-status labels
    other than ``keep_label`` (Reply / Awaiting Reply / Done / FYI) — plus
    the "Follow-up" reminder unless the thread is still awaiting — so an old label
    never lingers on the previous emails after the thread changes hands. Then
    ensure ``keep_label`` is present on the latest inbound message. Mirrors the
    change locally (email_messages.categories) and upstream (provider). Best-effort
    per message; caller commits.

    ``provider`` may be None — the local mirror is still corrected, the upstream
    apply is simply skipped. Stated explicitly because callers without a
    provider used to rely on ``None.set_labels`` raising into the best-effort
    handler, which works by accident and reads like a bug.

    With a provider, one statement leaves the note of each label that it took
    off (``own_labels``), after the last removal. ``keep_label`` is a status
    label, so it gets none. With no provider, the caller leaves the notes."""
    # Task 3995: a thread that the member marked done by hand wears "Done" only.
    keep_label = await mark_done.held_label(db, account_id, thread_id, keep_label)
    rows = (await db.execute(text(
        """SELECT id, provider_message_id, categories, folder
           FROM email_messages
           WHERE account_id = :aid AND thread_id = :tid
           ORDER BY received_at ASC NULLS FIRST"""
    ), {"aid": account_id, "tid": thread_id})).fetchall()
    if not rows:
        return
    stale = {lab for lab in (*_CONVERSATION_LABELS, *_LEGACY_CONVERSATION_LABELS)
             if lab != keep_label}
    if keep_label != "Awaiting Reply":  # follow-up only applies while awaiting
        stale.add(_FOLLOW_UP_LABEL)
    if keep_label in _CONVERSATION_LABELS:
        # A conversation has ONE classification: its status. Cleanup chips
        # (Receipt / Marketing / …) stamped on individual messages before the
        # thread was recognised as a conversation are the "Done + Receipt + FYI
        # on one thread" bug, message by message — shed them here, where the
        # thread's labels are already being made mutually exclusive. Engine
        # labels only: the user's own hand-made labels live in `labels`, not
        # `categories`, so they are never touched.
        stale.update(CLEANUP_CATEGORIES)
    off: dict[Any, tuple[tuple[str, ...], list[str]]] = {}
    for r in rows:
        to_remove = [c for c in list(r.categories or []) if c in stale]
        if not to_remove:
            continue
        off[r.id] = ((), to_remove)
        # Update our mirror FIRST so the chip reflects the change immediately,
        # even if the provider call fails or lags; the provider apply is a
        # best-effort follow-up (it must NOT gate the local state, or the UI
        # ends up with a label removed and the replacement never applied).
        await db.execute(text(
            "UPDATE email_messages SET categories = ARRAY("
            "  SELECT c FROM unnest(categories) AS c WHERE NOT (c = ANY(:rm))"
            "), updated_at = now() WHERE id = :id"
        ), {"id": r.id, "rm": to_remove})
        if provider is None:
            continue
        try:
            await provider.set_labels(
                r.provider_message_id, add=[], remove=to_remove)
        except Exception:  # noqa: BLE001 — one bad message shouldn't abort
            continue
    if provider is not None:
        await own_labels.note_all(db, off)
    if not keep_label:
        return
    # Ensure the new status label is on the latest INBOUND message (the one a
    # reader looks at); fall back to the latest message if all are outbound.
    inbound = [r for r in rows if (r.folder or "").lower() != "sent"]
    target = inbound[-1] if inbound else rows[-1]
    if mark_done.mark_done_on():
        # Task 3995 (D3): a draft is no inbound mail. A nudge draft is often
        # the newest row, and the list does not show a label on it.
        kept = [r for r in rows if (r.folder or "").lower() != "drafts"]
        received = [r for r in kept if (r.folder or "").lower() != "sent"]
        target = (received or kept or rows)[-1]
    if keep_label in list(target.categories or []):
        return
    # Mirror first (see above), then best-effort provider apply — so a thread
    # that's just been replied to flips to "Done"/"Awaiting Reply" in the UI
    # at once instead of losing "Reply" and showing no tag at all.
    await db.execute(text(
        "UPDATE email_messages SET categories = CASE "
        "WHEN :lbl = ANY(categories) THEN categories "
        "ELSE array_append(categories, :lbl) END, "
        "updated_at = now() WHERE id = :id"
    ), {"id": target.id, "lbl": keep_label})
    with contextlib.suppress(Exception):  # provider apply is best-effort
        await provider.set_labels(
            target.provider_message_id, add=[keep_label], remove=[])


# ── Thread-status authority ──────────────────────────────────────────────────
# One place builds a thread's context and one function determines + writes its
# status, so every trigger (a sent reply, a new inbound, the backfill, a reopen)
# decides identically — over the WHOLE thread, with direction resolved the same
# way — instead of each call site assembling the thread and guessing
# ``user_sent_last`` for itself.


@dataclass
class ThreadContext:
    """A thread prepared for the status determiner.

    ``our_side_last`` — the last message was sent by YOUR side (the owner or the
    owner's organisation), so FYI is off and the determiner weighs Awaiting vs
    Done. ``thread_text`` is direction-annotated (you / your organisation /
    external) and ``last_message_id``/``last_message_at`` are what the status row
    should be stamped with (``now()`` when an unsynced just-sent reply is folded
    in).

    ``messages`` (EM-T5b-1) is the same thread as facts, one dict for each
    message, oldest first, for the ``decide`` state. ``thread_text`` stays
    for the old LLM call.

    ``newest_received_at`` (EM-T4a-2) is the newest non-NULL ``received_at``
    of the STORED rows, or None when no row has one. The guard of the
    status write compares with it. ``last_message_at`` is not the same
    value: it is ``now()`` when a pending reply is folded in.

    ``colleague_last`` (APR-6, §26.2 item 8) is True when a colleague of the
    owner sent the last message, and the owner did not just reply.
    ``our_side_last`` is then True too, and nothing that reads it changes.
    Only the approval mark reads this field."""
    thread_id: str
    last_message_id: Any
    last_message_at: Any
    our_side_last: bool
    has_external: bool
    thread_text: str
    messages: list[dict[str, Any]] = field(default_factory=list)
    newest_received_at: Any = None
    colleague_last: bool = False


async def build_thread_context(
    db: Any, account_id: str, thread_id: str, self_email: str, *,
    extra_domains: frozenset[str] | set[str] | None = None,
    pending_reply: tuple[str, str] | None = None,
    self_addresses: frozenset[str] | set[str] | None = None,
    owner_replied: bool = False,
) -> ThreadContext | None:
    """Load a thread and render it for the determiner, once, for every caller.

    ``extra_domains`` defaults to None → the account's configured org domains are
    resolved here (so every status path is org-domain-aware without each caller
    plumbing it). Pass an explicit set (e.g. ``frozenset()``) to skip the lookup.

    ``self_addresses`` works the same way: None resolves the address of each
    mailbox of the member here (D-EM-27, EM-T8e-1), so a message from another
    mailbox of the member is "(you sent)" and never leaves a thread awaiting.

    ``pending_reply`` is ``(body, subject)`` of a reply the owner JUST sent that
    isn't mirrored into ``email_messages`` yet — it's appended as the final
    ``(you sent)`` message so the determination is accurate immediately (and
    ``our_side_last`` becomes True). A saved draft is no message
    (:func:`_draft_sql`). Returns None when the thread has no rows.

    ``owner_replied`` (APR-6) is the fact of the caller that the owner just
    sent mail in this thread. A sent mail with no text (HTML only, or only a
    file) gives no ``pending_reply``, so the text cannot carry that fact. It
    keeps ``colleague_last`` False, and it changes nothing else."""
    if extra_domains is None:
        extra_domains = await resolve_org_domains(db, account_id)
    if self_addresses is None:
        self_addresses = await resolve_self_addresses(db, account_id)
    rows = (await db.execute(text(
        f"""SELECT id, from_address, to_addresses, cc_addresses, subject,
                  body_text, snippet, folder, received_at
           FROM email_messages m
           WHERE account_id = :aid AND thread_id = :tid
             AND NOT {_draft_sql("m")}
           ORDER BY received_at ASC NULLS FIRST"""
    ), {"aid": account_id, "tid": thread_id})).fetchall()
    if not rows:
        return None
    latest = rows[-1]
    # Attachment metadata (filename + MIME) per message, so the determiner sees
    # "Attachments: invoice.pdf (…)" — a strong signal for status/intent.
    attach = await _attachment_summaries(db, [r.id for r in rows])
    parts = [_fmt_thread_msg(r, self_email, extra_domains,
                             attach.get(str(r.id), ""), self_addresses)
             for r in rows]
    scopes = [_msg_scope(r, self_email, extra_domains, self_addresses)
              for r in rows]
    has_external = any(s == "external" for s in scopes)
    our_side_last = scopes[-1] != "external"

    reply_pending = bool(pending_reply and pending_reply[0]) and (
        (latest.folder or "").lower() != "sent")
    if reply_pending:
        body, subject = pending_reply  # type: ignore[misc]
        parts.append(
            f"From: {self_email} (you sent)\n"
            f"Subject: {subject or latest.subject or ''}\n{body[:1500]}")
        our_side_last = True
    # APR-6: the owner's own reply is newer than the colleague's mail, also
    # when its text is empty and `reply_pending` is False.
    colleague_last = scopes[-1] == "internal" and not (owner_replied or reply_pending)

    # The thread as facts serves `decide`, in `shadow` and `on` (EM-T5b-1 and
    # EM-T5b-2). In `off` it is not built, so the live path does exactly what
    # it did before. A failure here costs `shadow` its question. In `on` it
    # costs the decision, so the thread stays undecided (D-EM-8).
    messages: list[dict[str, Any]] = []
    if decide_features.mode_for("email.thread_status") != "off":
        try:
            # The recipients of a colleague go only into a request that asks
            # the mark of a colleague ask (APR-6), and only on the newest
            # message, which is that ask. `shadow`, the flag off, each other
            # newest sender and each older message keep the facts of before.
            with_recipients = colleague_last and approval_ask.mark_is_asked()
            messages = [_thread_message(r, self_email, extra_domains,
                                        attach.get(str(r.id), ""),
                                        self_addresses,
                                        colleague_recipients=(
                                            with_recipients and r is rows[-1]))
                        for r in rows]
            if reply_pending:
                fact = decide_features.clip_fact
                messages.append({
                    "side": "owner", "from": fact(self_email, 320),
                    "to": "", "cc": "", "owner_cc_only": False, "date": "",
                    "subject": fact(subject or latest.subject, 500),
                    "attachments": "", "body": fact(body, 1500),
                })
        except Exception as exc:  # the shadow must never break the status
            _log.warning("email.thread_facts_failed", account_id=account_id,
                         error_type=type(exc).__name__)
            messages = []

    # Anchor last activity to the just-sent reply (not yet in the DB) so the
    # follow-up clock starts from NOW, not the inbound message we replied to.
    last_at = (datetime.now(timezone.utc)
               if reply_pending else latest.received_at)
    # The rows come `ASC NULLS FIRST`, so the last row with a date is the
    # newest stored one (EM-T4a-2, the guard of the status write).
    newest = next((r.received_at for r in reversed(rows)
                   if getattr(r, "received_at", None) is not None), None)
    return ThreadContext(
        thread_id=thread_id, last_message_id=latest.id, last_message_at=last_at,
        our_side_last=our_side_last, has_external=has_external,
        thread_text="\n\n---\n\n".join(parts), messages=messages,
        newest_received_at=newest, colleague_last=colleague_last)


@dataclass(frozen=True)
class StatusRead:
    """What the READ step of the thread status saw (WS-17 EM-T4a-2).

    The ask step and the write step take each fact from here, and never read
    a row or a request again: the account, the thread, the trigger, the
    context (with the self addresses of the member inside it), the about
    text, the corrections and the member of a ``decide`` call.
    ``self_only`` means that each participant is a mailbox of the member
    (D-EM-27). Such a thread is FYI, and no model is asked for it.

    PR-B2: ``message_id`` is the id of the row that a job resolves, and the
    ask puts it in each ``decide`` log line. With None the ask uses
    ``ctx.last_message_id``. ``move_keys`` reaches ``on`` only (fix round 3).

    ⚠️ The read of a self-only thread from ``read_job_status`` holds
    ``ctx=None``. Only ``ask_job_status`` takes it, and that step returns FYI
    before it reads ``ctx``. ``write_thread_status`` needs a context.

    APR-2: ``approval`` is ``approval_ask.read_ask`` of the read step. It is
    None while the flag is off or the mode is not ``on``, and then the ask
    is the old one. When the owner sent last it is ``approval_ask.CLEAR``:
    the request asks no mark, and the writer clears the column.
    ``write_thread_status`` forces AWAITING then, but the job path
    (``_resolve_on``) can write NEEDS_REPLY, so an old mark must not stay.
    When a colleague sent last, it is an ask of the mark (APR-6).
    """

    account_id: str
    thread_id: str
    trigger: str
    ctx: Any
    acc_email: str
    about: str
    model: str
    self_only: bool
    corrections: str = ""
    member: str | None = None
    message_id: str | None = None
    move_keys: frozenset[str] = frozenset()
    approval: approval_ask.Ask | None = None
    #: The notice question of the mail (WN-5, ``notify_flag.on_status``). It
    #: rides in ``on`` of ``email.thread_status`` only.
    rider: decide_features.Rider | None = None

    @property
    def seen_at(self) -> Any:
        """The newest non-NULL ``received_at`` of the stored rows that the
        read saw. The guard of the write compares with it, and never with
        ``ctx.last_message_at``, which is ``now()`` for a pending reply."""
        return getattr(self.ctx, "newest_received_at", None)


async def read_thread_status(
    db: Any, account_id: str, thread_id: str, *, trigger: str,
    about: str = "", acc_email: str = "",
    extra_domains: frozenset[str] | set[str] | None = None,
    pending_reply: tuple[str, str] | None = None,
    model: str = _STATUS_MODEL,
    self_addresses: frozenset[str] | set[str] | None = None,
    message_id: str | None = None,
    move_keys: frozenset[str] = frozenset(),
) -> StatusRead | None:
    """The READ step of the thread status (WS-17 EM-T4a-2). It takes ``db``,
    opens no block and asks no model.

    It builds the context over the whole thread (:func:`build_thread_context`
    resolves the self addresses when ``self_addresses`` is None). For a
    thread that is not self-only it also reads the corrections and the
    mailbox owner for a ``decide`` call in ``on``. Returns None when the
    thread has no rows. ``message_id`` and ``move_keys`` go into the
    :class:`StatusRead` as they are (PR-B2)."""
    # Lazy: the engine imports this module.
    from gateway.routes.email.automation.engine import _decide_member

    ctx = await build_thread_context(
        db, account_id, thread_id, acc_email,
        extra_domains=extra_domains, pending_reply=pending_reply,
        self_addresses=self_addresses,
        # Only `_mark_thread_replied` reads with this trigger: the owner sent.
        owner_replied=trigger == "outbound")
    if ctx is None:
        return None
    facts: dict[str, Any] = {
        "account_id": account_id, "thread_id": thread_id, "trigger": trigger,
        "ctx": ctx, "acc_email": acc_email, "about": about, "model": model,
        "message_id": message_id, "move_keys": frozenset(move_keys)}
    if await _thread_is_self_only(db, account_id, thread_id):
        return StatusRead(**facts, self_only=True)
    return StatusRead(
        **facts, self_only=False,
        corrections=await _status_corrections_block(db, account_id),
        member=await _decide_member(db, account_id, "email.thread_status"),
        # APR-2 fix round 2: when the owner sent last, ask no mark and read
        # no name, but CLEAR the column. The job path can still write
        # NEEDS_REPLY on a REPLY answer, and an old TRUE must not stay. APR-6:
        # a colleague can ask the owner for an approval, so ask the mark.
        approval=await approval_ask.read_ask(
            db, account_id, our_side_last=ctx.our_side_last,
            colleague_last=ctx.colleague_last))


async def ask_thread_status(read: StatusRead) -> tuple[str, bool] | None:
    """The ASK step of the thread status (WS-17 EM-T4a-2). It takes NO ``db``.

    Returns ``(status, confident)`` as :func:`_llm_determine_thread_status`
    does, or None when ``decide`` gives no decision in ``on`` (D-EM-8). The
    model await stays in its own slot, in ``_llm_json`` or ``_ask_all``
    (EM-T4b), so this adds no ``llm_slot``. ``LLMBudgetExhausted`` passes up
    (EM-T4b item 13), so no caller writes a guessed status. The caller never
    asks for a self-only thread. The log id is ``read.message_id``, or
    ``ctx.last_message_id`` when that is None (PR-B2 item 4)."""
    # Lazy: the engine imports this module.
    from gateway.routes.email.automation.engine import DecisionUnavailable

    ctx = read.ctx
    last_id = read.message_id if read.message_id is not None \
        else ctx.last_message_id
    try:
        return await _llm_determine_thread_status(
            ctx.thread_text, read.acc_email, read.about,
            user_sent_last=ctx.our_side_last, model=read.model,
            corrections=read.corrections,
            account_id=read.account_id,
            thread_messages=getattr(ctx, "messages", None),
            message_id=str(last_id) if last_id is not None else None,
            member=read.member, move_keys=read.move_keys,
            **approval_ask.carry(read.approval),
            **decide_features.rider_kw(read.rider))
    except DecisionUnavailable:
        return None


async def write_thread_status(
    db: Any, read: StatusRead, verdict: tuple[str, bool] | None, **member: Any,
) -> tuple[str, str] | None:
    """The WRITE step of the thread status (WS-17 EM-T4a-2). It takes ``db``
    and opens no block. After an ask, the caller opens a NEW short block.

    A self-only thread writes FYI with :data:`SELF_ONLY_REASON`, and its
    ``verdict`` is None. Any other thread writes the status of ``verdict``.
    The write goes through the guard of item 6, in ONE statement
    (``_upsert_thread_status(guard=True)``). Returns ``(rz_status, label)``
    when the row was written. Returns None when a newer message voided the
    write: the row stays as it was, the caller reconciles no labels, and the
    next cycle decides the thread again.

    ``member`` holds ``member_wins`` and ``member_seen`` of
    :func:`_upsert_thread_status`. Only ``_mark_thread_replied`` gives them. A
    later write of the member then voids the write too.

    APR-2: a verdict that asked the approval mark (an
    :class:`approval_ask.Verdict`) takes its mark to the writer. With the
    flag on, a plain verdict and a self-only thread write the mark None, so
    the column is NULL (``approval_ask.write_mark``). With the flag off they
    write no mark, as before. APR-6: a forced AWAITING is not the decided
    status, so it writes the mark None too, also when the mark is True."""
    ctx = read.ctx
    coerced = False
    if read.self_only:
        # D-EM-27: mail between the member's own mailboxes is never open. It
        # is FYI, with no model call (review round 1).
        rz_status, label = _THREAD_STATUS_MAP["FYI"]
        reason = SELF_ONLY_REASON
    else:
        if verdict is None:
            raise ValueError("a thread that is not self-only needs a verdict")
        status, confident = verdict
        rz_status, label = _THREAD_STATUS_MAP.get(
            _canon_status_key(status), ("AWAITING", "Awaiting Reply"))
        # Whoever spoke last is a FACT, not a judgment call. The determiner
        # sometimes answers REPLY even when the real last message is the
        # owner's — which stamps "you owe a reply" on a thread the user just
        # answered, and the digest then repeats that lie every morning (10 of
        # 29 NEEDS_REPLY rows on the live account were exactly this). When our
        # side sent last, the only honest open state is AWAITING; the reason
        # records the coercion.
        coerced = ctx.our_side_last and rz_status == "NEEDS_REPLY"
        if coerced:
            rz_status, label = "AWAITING", "Awaiting Reply"
        prefix = _TRIGGER_REASON.get(read.trigger, read.trigger.capitalize())
        # A low-confidence (fallback) determination keeps the "· auto" marker
        # so the backfill re-checks it instead of trusting a guessed AWAITING.
        reason = (f"{prefix} — {status}"
                  + (" → Awaiting (we sent last)" if coerced else "")
                  + ("" if confident else " · auto"))
    written = await _upsert_thread_status(
        db, read.account_id, read.thread_id, rz_status, ctx.last_message_id,
        ctx.last_message_at, reason,
        preserve_done=(read.trigger in ("inbound", "backfill")),
        guard=True, seen_at=read.seen_at, **member,
        **approval_ask.write_mark(
            {} if read.self_only or coerced else approval_ask.carry(verdict)))
    if not written:
        _log.info("email.thread_status_write_voided",
                  account_id=read.account_id, thread_id=read.thread_id)
        return None
    return rz_status, label


async def recompute_thread_status(
    db: Any, account_id: str, thread_id: str, *, trigger: str,
    about: str = "", acc_email: str = "",
    extra_domains: frozenset[str] | set[str] | None = None,
    pending_reply: tuple[str, str] | None = None,
    model: str = _STATUS_MODEL,
    self_addresses: frozenset[str] | set[str] | None = None,
) -> tuple[str, str] | None:
    """THE thread-status authority: build the context, determine the status over
    the whole thread (with ``user_sent_last`` taken from the real last message —
    not assumed by the trigger), and write it through the single writer.

    ``self_addresses`` reaches :func:`build_thread_context`, which resolves
    each mailbox of the member when it is None (D-EM-27).

    ``trigger`` is one of ``outbound`` / ``inbound`` / ``backfill`` / ``reopen``.
    Automated triggers (inbound / backfill) PRESERVE a user's DONE; a reply the
    owner sent (outbound) or an explicit reopen may move it. A low-confidence
    (fallback) determination is tagged ``· auto`` so the backfill re-checks it.
    Returns ``(rz_status, label)`` or None when the thread has no messages.
    Caller commits; reconciling provider labels is the caller's job.

    EM-T5b-2: in ``on`` of ``email.thread_status``, ``decide`` decides and
    names the mailbox owner. A decided status is confident, so it never gets
    ``· auto``, and an old ``· auto`` row gets one more check. With no
    decision this writes nothing and returns None (D-EM-8). The caller then
    leaves the labels, and the backfill asks again in a later cycle.

    WS-17 EM-T4a-2: this is the COMPOSED form. It runs
    :func:`read_thread_status`, :func:`ask_thread_status` and
    :func:`write_thread_status` on the ONE ``db`` of its caller, so it holds
    that session across the ask. It stays for a caller that holds a session
    (the request paths of EM-T4a-4, item 8). ``_mark_thread_replied`` runs
    the three steps itself, with no session open across the ask. The write
    goes through the guard here too, and a voided write returns None."""
    read = await read_thread_status(
        db, account_id, thread_id, trigger=trigger, about=about,
        acc_email=acc_email, extra_domains=extra_domains,
        pending_reply=pending_reply, model=model,
        self_addresses=self_addresses)
    if read is None:
        return None
    verdict = None
    if not read.self_only:
        verdict = await ask_thread_status(read)
        if verdict is None:
            return None
    return await write_thread_status(db, read, verdict)


# ── The status ask of the two jobs (WS-17 EM-T4a-2 PR-B2) ──────────────────
# In `off` and `shadow` of `email.thread_status`, `_run_rules_job` and the gap
# loop of `_maybe_classify_threads` ask the status of the resolver with NO
# block open. After the rule-match ask, `status_ask_needed` says whether the
# job asks. Then Block S calls `read_job_status` and ends with `SELECT 1`,
# `ask_job_status` asks with no block open, and Block W gives the
# `JobStatus` to the resolver. PR-B3 does the same in `on`. Block R reads the
# status-first plan (`read_status_first`), and `ask_status_first` asks it
# before the rule match. Block S reads the status that only a conversation
# match asks.


@dataclass(frozen=True)
class JobStatus:
    """The status that a job carries into Block W (WS-17 EM-T4a-2 PR-B2).

    ``state`` is one of four: ``not_asked`` (the job asked nothing),
    ``none`` (no status: a thread with no rows, or a failed read or ask),
    ``undecided`` (``decide`` gave no decision, D-EM-8) and ``verdict``.
    ``verdict`` holds ``(status, flag)`` in the last state only.
    """

    state: str
    verdict: tuple[str, bool] | None = None


NOT_ASKED = JobStatus("not_asked")
NO_STATUS = JobStatus("none")
UNDECIDED = JobStatus("undecided")


def status_ask_needed(
    read: Any, message_row: Any, matches: list[dict[str, Any]],
) -> bool:
    """Does the job ask the thread status of this row (PR-B2 item 2)?

    ``read`` is the ``engine.ClassifyRead`` of Block R. Outside ``on``, yes
    when the resolver runs, the row has a thread, and a match has a
    conversation key or the thread is a conversation. This is the test of
    :func:`resolve_conversation_status_matches` before it asks.

    PR-B3: in ``on``, yes when the plan of Block R has a conversation rule,
    the thread is not a conversation (so :func:`ask_status_first` asked
    nothing), and a match has a conversation key. This is the test of
    :func:`_resolve_on` before it asks after the match.
    """
    if not (read.resolve and getattr(message_row, "thread_id", None)):
        return False
    conversation_match = any(_match_conversation_key(m) for m in matches)
    if decide_features.mode_for("email.thread_status") == "on":
        first = read.first
        return bool(first is not None and first.rules
                    and not first.conversation and conversation_match)
    return bool(read.conversation or conversation_match)


async def read_job_status(
    db: Any, account_id: str, message_row: Any,
    *, move_keys: frozenset[str] = frozenset(),
) -> StatusRead | None:
    """The read of the status ask of a job (PR-B2 item 3). It takes ``db``,
    opens no block and asks no model. A job calls it in Block S.

    It reads what :func:`_determine_status_of` reads, in its order. A
    self-only thread reads nothing more, and its read says ``self_only``
    with no context (review round 1). Any other thread reads ``about`` with
    ``include_kb=False``, the self addresses, then :func:`read_thread_status`
    with the id of the row. Returns None for a thread with no rows. A failed
    read logs ``email.resolve_conversation_status_failed`` and returns None,
    as the resolver does today. Block S then runs ``SELECT 1``, so a read
    that left the block aborted stops the job (item 6).
    """
    row_id = getattr(message_row, "id", None)
    message_id = str(row_id) if row_id is not None else None
    try:
        # Task 3995: a held thread needs no status, so no model is asked.
        if await mark_done.thread_is_held(db, account_id, message_row.thread_id):
            return None
        # D-EM-27 first, as in `_determine_status_of`: FYI, with no ask.
        if await _thread_is_self_only(db, account_id, message_row.thread_id):
            return StatusRead(
                account_id=account_id, thread_id=message_row.thread_id,
                trigger="inbound", ctx=None, acc_email="", about="",
                model=_STATUS_MODEL, self_only=True, message_id=message_id)
        # The knowledge base is drafting facts, and the status needs none.
        about, _sig = await _load_assistant_about(
            db, account_id, include_kb=False)
        me = await resolve_self(db, account_id)
        return await read_thread_status(
            db, account_id, message_row.thread_id, trigger="inbound",
            about=about, acc_email=me.address,
            self_addresses=me.self_addresses, message_id=message_id,
            move_keys=move_keys)
    except Exception as exc:
        _log.warning("email.resolve_conversation_status_failed",
                     account_id=account_id, error=str(exc)[:160])
        return None


async def ask_job_status(read: StatusRead | None) -> JobStatus:
    """The status ask of a job (PR-B2 items 5 and 7). It takes NO ``db``.

    A read of None gives no status. A self-only thread is FYI, and no model
    is asked (D-EM-27). ``ask_thread_status`` turns ``DecisionUnavailable``
    into None, which is "undecided". Any other error of the ask, and
    ``LLMBudgetExhausted`` too, logs
    ``email.resolve_conversation_status_failed`` and gives no status, so the
    per-message matches stand.
    """
    if read is None:
        return NO_STATUS
    if read.self_only:
        return JobStatus("verdict", ("FYI", True))
    try:
        verdict = await ask_thread_status(read)
    except Exception as exc:
        _log.warning("email.resolve_conversation_status_failed",
                     account_id=read.account_id, error=str(exc)[:160])
        return NO_STATUS
    return UNDECIDED if verdict is None else JobStatus("verdict", verdict)


@automation_job  # EM-T4b: the cap and the daily budget bind its model calls
async def _mark_thread_replied(
    account_id: str, thread_id: str,
    sent_body: str | None = None, sent_subject: str | None = None,
    *, labels: bool = True,
) -> JobStatus | None:
    """After the user sends a reply, re-determine the thread's status with the
    AI (exact inbox-zero aiDetermineThreadStatus parity) and reconcile labels:
    set the Reply Zero status and collapse the thread to a SINGLE conversation
    label (removing any stale Reply / Awaiting / FYI / Follow-up). Since the
    user just sent, FYI is excluded — the AI picks AWAITING_REPLY (waiting on
    them) or DONE (done). Best-effort.

    ``sent_body``/``sent_subject`` carry the reply the user just sent. It usually
    isn't mirrored into email_messages yet (it lands on the next sync), so pass it
    here and we append it to the thread the AI reads — making the Awaiting-vs-
    Done call accurate immediately (inbox-zero sees the sent message at once)
    instead of defaulting to Awaiting and only correcting on the next sync.

    EM-T1b-2 and EM-T4a-2 (``email_app_master_plan.md`` §10.4.2 and
    §10.4.6): ``_tenant_session()`` blocks with the ambient tenant, and no
    ``commit()``. The Reply Zero backfill calls this with no session of its
    own open, and the send and draft routes run it as a BackgroundTask bound
    by the request.

    - Block A reads the account and the thread (:func:`read_thread_status`).
      A self-only thread asks no model, so Block A also writes its FYI row.
    - The status ask runs with NO session open (:func:`ask_thread_status`).
      With no decision it writes nothing, and the labels stay.
    - Block W is a new short block. It writes the status through the guard
      (:func:`write_thread_status`). A newer stored inbound message voids
      the write, and the job then ends: it reconciles no labels.
      EM-T4a-3 PR 3: a write of the member that is newer than the start of
      Block A voids it too, with ``EMAIL_MARK_DONE_ORGS`` on and off.
    - The provider authenticates with no session open, and a rotated token is
      stored at once. Block B sets the local labels. Then ``set_labels`` runs
      with no session open, and a short block looks again
      (``label_settle.settle_thread``).

    The steps after Block A take the account, the member and the self
    addresses from the read, and never read them again.

    WS-17 EM-T16 PR-A: it returns :data:`UNDECIDED` when the ask gave no
    decision, and None in every other case. The Reply Zero backfill then
    writes its back-off mark. The send and draft routes drop the value.

    WS-17 EM-G11c2 (§12.3.13.7, G3): with ``labels=False`` it writes the
    status row and stops. It writes no label, local or at the provider, and
    it builds no provider. The Reply Zero backfill passes the Auto-run choice
    of the mailbox. The send and draft routes keep the default, because the
    member sent the reply.
    """
    if not thread_id:
        return None
    try:
        read: StatusRead | None = None
        result: tuple[str, str] | None = None
        written_at: Any = None
        async with _tenant_session() as db:
            # The first read, so each later write of the member counts.
            member_seen = await status_stamp(db, account_id, thread_id)
            # Thread-status classification only decides whether a thread needs
            # a reply — the knowledge base is drafting facts, pure noise +
            # token cost in this prompt. Drop it (3.5).
            about, _sig = await _load_assistant_about(
                db, account_id, include_kb=False)
            acc = (await db.execute(text(
                "SELECT email_address, provider, credentials_encrypted "
                "FROM email_accounts WHERE id = :id"
            ), {"id": account_id})).fetchone()
            acc_email = (acc.email_address if acc else "") or ""

            # The read step of the thread-status authority, over the whole
            # thread with the just-sent reply folded in. Outbound trigger: the
            # owner replied, so the write may move a DONE thread.
            read = await read_thread_status(
                db, account_id, thread_id, trigger="outbound",
                about=about, acc_email=acc_email,
                pending_reply=(sent_body, sent_subject or "") if sent_body else None)
            if read is not None and read.self_only:
                result = await write_thread_status(
                    db, read, None, member_wins=True, member_seen=member_seen)
                written_at = await status_stamp(db, account_id, thread_id)
        if read is None:
            return
        if not read.self_only:
            # EM-T4a-2: the status ask runs with NO session open.
            verdict = await ask_thread_status(read)
            if verdict is None:
                return UNDECIDED  # D-EM-8: no row, and the labels stay

            async def _write() -> tuple[tuple[str, str] | None, Any]:
                async with _tenant_session() as db:
                    wrote = await write_thread_status(
                        db, read, verdict, member_wins=True,
                        member_seen=member_seen)
                    return wrote, await status_stamp(db, account_id, thread_id)

            result, written_at = await once_more(_write)
        if result is None:
            return
        rz_status, new_cat = result

        # Reconcile the thread to a SINGLE conversation label (mutually
        # exclusive, inbox-zero parity): clear any stale Reply / Awaiting / FYI /
        # Follow-up across the thread and apply the new status label. Needs the
        # provider. EM-G11c2: with Auto-run OFF the backfill writes no label.
        if not acc or not labels:
            return
        from acb_llm.key_store import get_key_store  # noqa: PLC0415
        store = get_key_store()
        creds = json.loads(store.decrypt(acc.credentials_encrypted))
        mailbox = Mailbox(
            account_id, _instantiate_provider(acc.provider, creds), store)
        if not await mailbox.sign_in():
            return
        await settle_thread(mailbox, thread_id, status=rz_status,
                            label=new_cat, written_at=written_at)
        await push_carried(mailbox, thread_id, new_cat)
    except Exception as exc:  # noqa: BLE001
        _log.warning("email.mark_thread_replied_failed", error=str(exc)[:160])


async def _reconcile_labels_bg(
    account_id: str, thread_id: str, keep_label: str | None,
    written_at: Any = None,
) -> None:
    """Background: instantiate the provider and collapse a thread's Reply Zero
    labels to ``keep_label`` (None clears all conversation + Follow-up labels).

    Used by Mark Done / Reopen so the provider + local labels match the new
    status — without this the status row alone moved the thread in our view but
    left the stale Reply / Awaiting / Follow-up labels behind on the provider.
    Best-effort.

    EM-T4a-0 (``email_app_master_plan.md`` §10.4.6): the resolve route starts
    this as a BackgroundTask, inside the tenant scope of its request. So this
    opens one ``_tenant_session()`` block with that ambient tenant, and the
    seam commits it. ⚠️ Never await it inside an open transaction. The close of
    a task did that until task 6520, and the two connections could wait for
    10 minutes. It now uses :func:`settle_closed_task`. With no tenant bound
    the block raises ``TenantUnbound``, and the handler below logs it. The
    provider calls stay inside the block, as they did before, and EM-T4a-4
    owns that I/O.

    *written_at* is the stamp of the act (``stale_labels.before_act``). With
    it, a whole push is stored on that act after the block (task 6501)."""
    if not thread_id:
        return
    try:
        async with _tenant_session() as db:
            acc = (await db.execute(text(
                "SELECT provider, credentials_encrypted FROM email_accounts "
                "WHERE id = :id"
            ), {"id": account_id})).fetchone()
            if not acc:
                return
            from acb_llm.key_store import get_key_store  # noqa: PLC0415
            store = get_key_store()
            creds = json.loads(store.decrypt(acc.credentials_encrypted))
            provider = _instantiate_provider(acc.provider, creds)
            if not await provider.authenticate():
                return
            watched = stale_labels.WatchedProvider(provider)
            await _reconcile_thread_labels(
                db, watched, account_id, thread_id, keep_label)
            if provider.credentials_dirty():
                await _persist_rotated_creds(db, store, account_id, provider)
        await stale_labels.mark_pushed(
            account_id, thread_id, written_at, watched.report.gone())
    except Exception as exc:  # noqa: BLE001
        _log.warning("email.reconcile_labels_bg_failed",
                     account_id=account_id, error=str(exc)[:160])


async def apply_thread_status_correction(
    account_id: str, thread_id: str, status_key: str, *,
    automated: bool = False, seen: dict[str, Any] | None = None,
    background: BackgroundTasks | None = None,
) -> dict[str, Any]:
    """Force a thread's Reply Zero status to a user-corrected value (the Fix flow).

    Conversation status (Reply / Awaiting / FYI / Done) is re-derived from
    the full thread by the classifier, so a learned sender/subject pattern would be
    OVERRIDDEN — the only correction that sticks is to set the status directly and
    swap the labels. ``status_key`` is REPLY / AWAITING_REPLY / FYI / DONE
    (legacy TO_REPLY / ACTIONED still accepted).
    Best-effort; returns ``{ok, status, label}``.

    EM-T1b-2 (``email_app_master_plan.md`` §10.4.2): ``_tenant_session()``
    blocks with the ambient tenant, and no ``commit()``. The Fix route calls
    this inside its request with no session open, and the label learner calls
    it after its own block closes, inside the sync loop's binding. Block A
    writes the status. Block B reads the account.

    EM-T4a-3 PR 3: the sign-in and each ``set_labels`` run with no session
    open (:func:`_swap_labels`). After block A the answer is ``ok: True``,
    also when the labels fail: the status is saved, and ``ok: False`` would
    tell the member that it is not. ``label_changed: False`` then says that the
    label of the thread is still the old one. The key is absent when the label
    step ran. ``label_problem`` names the cause when it is known: ``sign_in``
    when the provider refused the sign-in, and ``busy`` when another writer held
    the messages. The Fix of the member takes the short waits for such a writer
    (``label_settle._MEMBER_FIRST_DELAYS``), and the learner takes the long ones.

    Task 3995: ``automated`` is for the label learner of the sync, a write
    that no member asked for. Its block A keeps a held row, and when the row
    is held after the write, nothing else runs and the answer is
    ``{ok: False, held: True}``. It asks the hold again after the provider
    I/O and puts "Done" back (``mark_done.recheck_in_own_block``). The
    Fix of the member leaves it False, so the Fix still ends the hold.

    Fix round 5 (F2): ``seen`` is the map of ``mark_done.owned_and_seen``,
    which the learner read before its loop. With it, block A writes no row
    that a member wrote after that read, and the answer is
    ``{ok: False, member: True}``. The Fix of the member passes no map.

    Task 6488: ``background`` is for the Fix route. When the label step ends as
    ``busy``, this queues :func:`settle_busy_fix`, and the answer adds
    ``label_later: True``. The stamp of the write goes to that step only,
    because the answer of this function is the JSON of the route.
    """
    rz_status, label = _THREAD_STATUS_MAP.get(
        _canon_status_key(status_key), ("", ""))
    if not rz_status or not thread_id:
        return {"ok": False}
    try:
        async with _tenant_session() as db:
            latest = (await db.execute(text(
                "SELECT id, received_at FROM email_messages "
                "WHERE account_id = :aid AND thread_id = :tid "
                "ORDER BY received_at DESC NULLS LAST LIMIT 1"
            ), {"aid": account_id, "tid": thread_id})).fetchone()
            memory = stale_labels.Memory() if automated else (
                await stale_labels.before_act(
                    db, account_id, thread_id, rz_status))
            # Task 6797: the write of the learner ends an open act. An older mail
            # can still wear a label at the server that the app does not show.
            refused = await stale_labels.may_wear(
                db, account_id, thread_id) if automated else None
            wrote = await _upsert_thread_status(
                db, account_id, thread_id, rz_status,
                latest.id if latest else None,
                latest.received_at if latest else None, "Fix correction",
                keep_held=automated, member_guard=seen is not None,
                member_seen=(seen or {}).get(thread_id),
                memory=memory)
            if not wrote:
                return {"ok": False, "member": True}
            # The upsert holds the row lock, so this read stays true until
            # the block commits. No read with the flag off.
            held = automated and await mark_done.thread_is_held(
                db, account_id, thread_id)
            written_at = await status_stamp(db, account_id, thread_id)
    except Exception as exc:
        _log.warning("email.apply_status_correction_failed",
                     account_id=account_id, error=str(exc)[:160])
        return {"ok": False}
    if held:
        return {"ok": False, "held": True}
    # Best-effort: swap the provider/local labels to the corrected status.
    changed, problem = False, None
    try:
        acc = await _account_row(account_id)
        if acc:
            problem = await _swap_labels(
                account_id, thread_id, acc, status=rz_status, label=label,
                written_at=written_at, automated=automated,
                act_at=memory.written_at, refused=refused)
            changed = problem is None
    except Exception as exc:
        _log.warning("email.apply_status_labels_failed",
                     account_id=account_id, error=str(exc)[:160])
    later = problem == "busy" and background is not None and not automated
    if later:
        background.add_task(settle_busy_fix, account_id, thread_id,
                            rz_status, label, written_at,
                            **({} if memory.written_at is None
                               else {"act_at": memory.written_at}))
    return {"ok": True, "status": rz_status, "label": label,
            **({} if changed else {"label_changed": False}),
            **({"label_problem": problem} if problem else {}),
            **({"label_later": True} if later else {})}


async def settle_busy_fix(
    account_id: str, thread_id: str, status: str, label: str, written_at: Any,
    act_at: Any = None,
) -> None:
    """Background, after the answer of a Fix whose label step ended as
    ``busy``: the label of the corrected status, here and at the provider
    (task 6488).

    *written_at* is the stamp of the write of THAT Fix. ⚠️ Never read a new
    one: a newer status must win over this step. A fault writes
    ``email.fix_labels_skipped`` or ``email.fix_labels_failed``. *act_at* is
    the stamp of ``stale_labels.before_act``, so this push ends that act."""
    await _settle_labels_later(
        account_id, thread_id, status=status, label=label,
        written_at=written_at, act="fix", act_at=act_at)


async def settle_closed_task(
    account_id: str, thread_id: str, written_at: Any, act_at: Any = None,
) -> None:
    """Background, after the tick of a task that came from an email: the label
    "Done" on its thread, here and at the provider (task 6520).

    The status is committed by then (``email_link.propagate_task_done_to_thread``),
    and *written_at* is its stamp. So a rules job that waited for the status row
    goes on, and a newer status wins over this step. A fault writes
    ``email.closed_task_labels_skipped`` or ``..._failed``. *act_at* is the
    stamp of ``stale_labels.before_act``."""
    await _settle_labels_later(
        account_id, thread_id, status="DONE", label="Done",
        written_at=written_at, act="closed_task", act_at=act_at)


async def _settle_labels_later(
    account_id: str, thread_id: str, *, status: str, label: str,
    written_at: Any, act: str, act_at: Any = None,
) -> None:
    """The one body of the label steps that run after an answer. No member
    waits for it, so it takes the long waits for a busy row. It never raises,
    because the act is done. It reads the ambient tenant of the request, and it
    reads the mailbox again, so it signs in with the newest token. *act* names
    the log events."""
    try:
        acc = await once_more(lambda: _account_row(account_id))
        if acc is None:
            return
        problem = await _swap_labels(
            account_id, thread_id, acc, status=status, label=label,
            written_at=written_at, automated=False, member_waits=False,
            act_at=act_at)
        if problem:
            _log.warning(f"email.{act}_labels_skipped",
                         account_id=account_id, problem=problem)
    except Exception as exc:
        _log.warning(f"email.{act}_labels_failed",
                     account_id=account_id, error=str(exc)[:160])


async def _account_row(account_id: str) -> Any:
    """The provider and the credentials of the mailbox, in a block of its own."""
    async with _tenant_session() as db:
        return (await db.execute(text(
            "SELECT provider, credentials_encrypted FROM email_accounts "
            "WHERE id = :id"
        ), {"id": account_id})).fetchone()


async def _swap_labels(
    account_id: str, thread_id: str, acc: Any, *, status: str, label: str,
    written_at: Any, automated: bool, member_waits: bool | None = None,
    act_at: Any = None, refused: tuple[set[str], set[str]] | None = None,
) -> str | None:
    """The labels of a status correction, and of a closed task. It opens no
    block across I/O. *member_waits* defaults to "not automated". When
    the provider refuses the sign-in, no label changes, as before. Returns None
    when the step ran, or why it could not: ``sign_in`` or ``busy``. A provider
    that did not answer the sign-in raises, and that names no cause.

    The act of a member then stores that its push is whole, when no message
    refused a label (task 6501). *act_at* is the stamp of
    ``stale_labels.before_act``, and None stores nothing. The learner is no act.
    *refused* is ``stale_labels.may_wear``: tell the provider these labels of
    these messages too, and not only what changed here. When that is refused, or
    when the sign-in or the rows stop this step, the status that was learned
    becomes an open act. A fault before the sign-in opens nothing."""
    from acb_llm.key_store import get_key_store

    store = get_key_store()
    creds = json.loads(store.decrypt(acc.credentials_encrypted))
    mailbox = Mailbox(
        account_id, _instantiate_provider(acc.provider, creds), store)
    repaired = not refused
    try:
        if not await mailbox.sign_in():
            return "sign_in"
        changed = await settle_thread(
            mailbox, thread_id, status=status, label=label,
            written_at=written_at,
            member_waits=not automated if member_waits is None else member_waits)
        if refused and changed:
            repaired = await mark_done.converge(
                mailbox.provider, account_id, thread_id, only=refused)
    finally:
        if not repaired:
            # An old label can still be there. While this status stays open, no
            # sync learns it, and the label sweep takes it off (task 6778). A
            # job that writes a newer status first carries it on (task 6905).
            await stale_labels.open_again(account_id, SimpleNamespace(
                thread_id=thread_id, status="", labels_before=refused[1]))
    if automated:
        # A click during the provider I/O ends Done.
        await mark_done.recheck_in_own_block(
            mailbox.provider, account_id, [thread_id])
        await mailbox.keep()
    elif changed:
        await stale_labels.mark_pushed(
            account_id, thread_id, act_at, mailbox.push.gone())
    return None if changed else "busy"


# How many newly-detected outbound replies (sent threads) get the full AI status
# determination + label swap per backfill cycle. Replies are bounded USER actions
# (you don't send hundreds a cycle), so this cap is generous. Threads past the cap
# are LEFT UNWRITTEN — NOT stamped a blind AWAITING — so they keep
# `existing[thread] != latest_id` and are re-tried next cycle until they get a
# real determination (newest-first, so the most recent drain first). Stamping a
# blind AWAITING here was the bug that showed concluded replies as "Awaiting".
_REPLY_DETERMINE_CAP = 40
# How many inbound gap threads get an engine match (classification) per cycle.
_BACKFILL_INBOUND_CAP = 25

#: How long a provisional status (a reason that ends in ``· auto``) waits
#: before the backfill asks about its thread again.
#:
#: 🔴 **The re-ask storm (WS-17, 2026-10-09).** A failed status ask writes a
#: guessed status with ``· auto``. The backfill runs on EACH sync cycle,
#: about every 5 minutes, and it selected each ``· auto`` row again at once.
#: While the asks failed (they all did, see ``_STATUS_THINKING``), one thread
#: cost a failed pair of calls in each cycle, up to 40 threads a cycle. Now a
#: thread gets one ask in this window. A new message on the thread still
#: selects it at once, because its ``last_message_id`` changes.
_PROVISIONAL_RECHECK_HOURS = 6

#: The ONE "this thread needs a status" test of the backfill, over the
#: latest message ``l`` of a thread and its status row ``s``. The selection
#: of :func:`_maybe_classify_threads` and the count of
#: :func:`_count_reply_zero_backlog` share it, so the drain stops when the
#: backfill has nothing left to select. Fence: ``test_email_ai_cost.py``.
#:
#: Task 7164: ``latest`` leaves out the drafts (:func:`_draft_sql`). A
#: stored row can still name a draft, because Mark done and Fix take the newest
#: row. Such a row is up to date until a mail comes that is newer than its
#: ``last_message_at``. So a draft in the thread is no reason to ask again over
#: a choice of the member. When the provider deletes the draft row, the row
#: names nothing, and the backfill asks once.
_NEEDS_STATUS_SQL = f"""(s.thread_id IS NULL
       OR (s.last_message_id::text <> l.id::text
           AND NOT (COALESCE(s.last_message_at >= l.received_at, false)
                    AND EXISTS (SELECT 1 FROM email_messages d
                                 WHERE d.id = s.last_message_id
                                   AND d.account_id = :aid
                                   AND {_draft_sql("d")})))
       OR (COALESCE(s.reason, '') LIKE '%· auto'
           AND (s.classified_at IS NULL
                OR s.classified_at < now() - interval '{_PROVISIONAL_RECHECK_HOURS} hours')))"""

# ── The back-off of an undecided status ask in `on` (WS-17 EM-T16 PR-A) ──────
# In `on` of `email.thread_status`, an undecided ask writes no row (D-EM-8),
# so the next cycle selected the thread and asked again. With the flag
# `email_triage_once_per_cycle`, the backfill keeps a mark for each account,
# thread and last message id in tenant Redis, and skips a marked thread
# BEFORE its caps. The mark holds no verdict. A new message makes a new key.
# Outside `on`, `_PROVISIONAL_RECHECK_HOURS` does this job. Spec:
# `email_app_master_plan.md` §10.4.17 PR-A. Fence: `test_email_ai_cost.py`.

STATUS_BACKOFF_NAMESPACE = "email-status-backoff"
STATUS_BACKOFF_TTL_SECS = 1800


def _status_backoff_on() -> bool:
    """True when the backfill keeps back-off marks: the flag is on, and
    ``email.thread_status`` is ``on`` for the bound tenant."""
    return (triage_once_per_cycle()
            and decide_features.mode_for("email.thread_status") == "on")


def _backoff_org() -> str | None:
    """The organization of the marks: the tenant that the sync loop or the
    request bound. Never a value from input (R5). None: no mark."""
    from acb_common.db import current_tenant

    return current_tenant()


async def _status_backoff_marked(account_id: str, rows: list[Any]) -> set[str]:
    """The thread ids of ``rows`` that hold a mark, in ONE ``mget``. Each
    row is the latest message of its thread. No tenant, or a Redis failure,
    gives no mark, and the backfill asks as before."""
    org = _backoff_org()
    if not org or not rows:
        return set()
    try:
        from acb_common.tenant_redis import get_tenant_redis, key, organization_scope

        client = get_tenant_redis()
        with organization_scope(org):
            keys = [key(STATUS_BACKOFF_NAMESPACE, str(account_id),
                        str(r.thread_id), str(r.id)) for r in rows]
            values = await client.mget(keys)
    except Exception as exc:  # the mark is best effort
        _log.info("email.status_backoff_unavailable", account_id=account_id,
                  error_type=type(exc).__name__)
        return set()
    return {str(r.thread_id) for r, v in zip(rows, values, strict=False) if v}


async def _mark_status_backoff(
    account_id: str, thread_id: str, message_id: Any,
) -> None:
    """Keep the mark of an undecided status ask for
    :data:`STATUS_BACKOFF_TTL_SECS`, with one ``setex``. Best effort."""
    org = _backoff_org()
    if not org:
        return
    try:
        from acb_common.tenant_redis import get_tenant_redis, key, organization_scope

        client = get_tenant_redis()
        with organization_scope(org):
            await client.setex(
                key(STATUS_BACKOFF_NAMESPACE, str(account_id), str(thread_id),
                    str(message_id)),
                STATUS_BACKOFF_TTL_SECS, "1")
    except Exception as exc:  # the mark is best effort
        _log.info("email.status_backoff_unavailable", account_id=account_id,
                  error_type=type(exc).__name__)


async def _drop_marked_rows(
    account_id: str, rows: list[Any], backoff: bool,
) -> list[Any]:
    """The backfill rows without a marked thread. The backfill calls it
    BEFORE its two caps, so a marked thread takes no slot. Only inbox and
    sent rows are asked, so only they can hold a mark."""
    if not backoff:
        return rows
    marked = await _status_backoff_marked(account_id, [
        r for r in rows if (r.folder or "").lower() in ("inbox", "sent")])
    return [r for r in rows if str(r.thread_id) not in marked]


async def _back_off_if_undecided(
    backoff: bool, status: JobStatus | None, account_id: str,
    thread_id: str, message_id: Any,
) -> None:
    """Keep the mark when the status ask of this row was undecided."""
    if backoff and status == UNDECIDED:
        await _mark_status_backoff(account_id, thread_id, message_id)


def _split_backfill_rows(
    rows: list[Any], existing: dict[str, tuple[str, str]],
) -> tuple[list[str], list[Any], list[Any]]:
    """Split the backfill rows into (sent thread ids, inbox gap rows, filed
    rows). Pure: it touches no database, so the backfill can split its reads
    before it opens its write phases (EM-T1b-2)."""
    sent_threads: list[str] = []
    gap_inbound: list[Any] = []
    filed_rows: list[Any] = []
    for r in rows:
        prev = existing.get(r.thread_id)
        provisional = bool(prev) and prev[1].endswith("· auto")
        if prev and prev[0] == str(r.id) and not provisional:
            continue  # latest message unchanged + confidently classified
        folder = (r.folder or "").lower()
        if folder == "sent":
            # New outbound message (CC reply OR native-client reply) →
            # re-determine status with the AI and swap labels, exactly like a
            # CC send. Capped per cycle; threads past the cap are left
            # UNWRITTEN (not blind-AWAITING) so they retry next cycle.
            if len(sent_threads) < _REPLY_DETERMINE_CAP:
                sent_threads.append(r.thread_id)
            # else: overflow — leave it for the next cycle, never guess.
        elif folder == "inbox":
            gap_inbound.append(r)
        else:
            filed_rows.append(r)
    return sent_threads, gap_inbound, filed_rows


async def _write_filed_fyi(account_id: str, filed_rows: list[Any]) -> None:
    """The filed phase of the Reply Zero backfill: one block that writes every
    filed thread as FYI. Its failure is logged and stays HERE, so the sent
    threads that come after it still run (EM-T1b-2 fix round 1)."""
    if not filed_rows:
        return
    try:
        async with _tenant_session() as db:
            for r in filed_rows:
                # Inbound-last, but the user already FILED it (archived, or
                # moved to one of their own folders). Filing it is the answer:
                # they dealt with it, so it is FYI and stays out of the Reply
                # view.
                #
                # Deterministic on purpose. These are the bulk of an old
                # mailbox — 2,622 of 3,191 unclassified threads on the live
                # account — and spending a model call apiece to re-litigate
                # mail the user has already put away is exactly the token
                # waste this pipeline was asked to stop. preserve_done keeps an
                # explicit Done intact.
                await _upsert_thread_status(
                    db, account_id, r.thread_id, "FYI", r.id, r.received_at,
                    "Filed without a reply — treated as handled.",
                    preserve_done=True)
    except Exception as exc:
        _log.warning("email.classify_filed_failed", account_id=account_id,
                     error=str(exc)[:200])


def _backfill_candidates_sql() -> str:
    """The threads that the Reply Zero backfill selects. Binds ``:aid``.

    🔴 The new-mail floor (owner decision (d), EM-T5b-2 fix rounds 2 and 3):
    an INBOX or a SENT gap thread is selected only when its latest message
    arrived at or after the oldest enabled rule, and is not history (WS-17
    HIST-2, D-EM-74, the one predicate ``import_window.history_sql``). The
    filed rows keep no floor: they get a fixed FYI, with no model call and
    no provider write. Fence: ``tests/unit/test_email_history_extend_r8.py``
    (``test_reply_zero_skips_history``)."""
    from email_ingestion.import_window import history_sql
    from gateway.routes.email.automation.rules import NEW_MAIL_FLOOR_SQL
    return (f"""WITH latest AS (
                     SELECT DISTINCT ON (thread_id) thread_id, id, subject,
                            from_address, to_addresses, cc_addresses, body_text,
                            snippet, folder, received_at, account_id, created_at
                     FROM email_messages m
                     WHERE account_id = :aid AND thread_id IS NOT NULL
                       AND NOT {_draft_sql("m")}
                     ORDER BY thread_id, received_at DESC
                   )
                   SELECT l.* FROM latest l
                     LEFT JOIN email_thread_status s
                            ON s.account_id = :aid AND s.thread_id = l.thread_id
                    WHERE {_NEEDS_STATUS_SQL}
                      AND (LOWER(COALESCE(l.folder, '')) NOT IN ('inbox', 'sent')
                           OR (l.received_at >= {NEW_MAIL_FLOOR_SQL}
                               AND NOT {history_sql("l")}))
                    -- Inbox first. Those are the threads that might still need a
                    -- reply, so they must not queue behind a filed backlog that is
                    -- both larger and already dealt with — ordering by date alone
                    -- put 2,622 archived threads ahead of the 273 live ones.
                    ORDER BY CASE LOWER(COALESCE(l.folder, ''))
                               WHEN 'inbox' THEN 0 WHEN 'sent' THEN 1 ELSE 2 END,
                             l.received_at DESC
                    LIMIT 200""")


# EM-T4b review round 1, finding C: every caller is a background path. The
# Reply Zero list starts it as a BackgroundTask on a cold mailbox, outside any
# job scope, so the function opens the scope itself.
@automation_job  # EM-T4b: the cap and the daily budget bind its model calls
async def _maybe_classify_threads(
    account_id: str, *, obey_auto_run: bool = True,
) -> None:
    """Reply Zero BACKFILL: fill in per-thread status for threads the live rules
    pipeline hasn't classified yet — historical mail, accounts with auto-apply
    off, or anything the runner missed.

    Reuses the SAME rule engine as live classification, so Reply Zero stays a
    projection of the rules and never a parallel classifier.

    Sent-last GAP threads mean a NEW outbound message arrived — whether sent via
    Metorite OR the user's native email client. They get the SAME AI status
    determination + label swap as a CC-initiated reply (``_mark_thread_replied``),
    so a reply sent from Gmail/Outlook directly still reaches Awaiting/Done and
    loses its "Reply" label — inbox-zero handleOutboundMessage parity. This is
    capped per cycle; sent threads beyond the cap are left UNWRITTEN and re-tried
    next cycle (never blind-stamped AWAITING). Inbound-last gap threads are matched
    by the engine (which applies the Reply Zero pre-filter that keeps newsletters/
    broadcasts out of "Reply") and projected via the matched conversation-status
    rule (FYI when none matches). Touches threads whose latest message changed OR
    whose stored status is provisional ("· auto" — a prior LLM fallback), so a
    guessed AWAITING self-heals. Caps work per cycle. Best-effort (never raises).

    The inbox and the sent gap threads keep the new-mail floor of owner
    decision (d) (``rules.NEW_MAIL_FLOOR_SQL``, EM-T5b-2 fix rounds 2 and 3).

    EM-T1b-2 (``email_app_master_plan.md`` §10.4.2): the backfill runs in
    phases, and each phase is its own ``_tenant_session()`` with the ambient
    tenant, which the sync loop or the request binds. No phase calls
    ``commit()``. Phase 0 reads, and the rows split in Python. Phase 1 writes
    every filed thread as FYI. Each sent thread then goes to
    ``_mark_thread_replied`` with NO session open, because that call spends a
    model call in sessions of its own. Phase 2 reads the gap attachments and
    the account. The provider authenticates with no session open. Each gap
    thread gets Block R, the rule-match ask with no block open, and Block W
    (EM-T4a-2 PR-B1, §10.4.6). When the job asks the thread status, Block S
    reads it between the two, and the ask runs with no block open (PR-B2).
    In ``on``, the status-first ask also runs with no block open, after
    Block R and before the rule-match ask (PR-B3).
    EM-T4a-3 PR 5: the move back of a mail and the labels of the thread run
    with no block open (:func:`restore_moved_out`, ``label_settle``).
    ``Mailbox.keep`` stores a rotated token in a short block of its own.

    EM-T16 PR-A: in ``on``, with ``email_triage_once_per_cycle``, an
    undecided status ask keeps a back-off mark (:func:`_mark_status_backoff`),
    and the selection drops a marked thread before both caps.

    🔴 WS-17 EM-G11c2 (§12.3.13.7, G3): the backfill obeys Auto-run, on each
    provider. Phase 0 reads it through the one helper ``rules.auto_run_on``.
    With Auto-run OFF it still writes each status row for the UI, but it
    builds no provider, moves no mail and writes no label, local or at the
    provider. Fence: ``tests/unit/test_email_background_writes.py``.

    Fix round 1: ``obey_auto_run=False`` is the member-started reclassify
    (``_reclassify_reply_zero_job``). The click is the member's choice, as
    for a manual dispatch and a member sweep, so it writes the labels. Every
    background caller keeps the default True.
    """
    try:
        from gateway.routes.email.automation.engine import (  # noqa: PLC0415
            DecisionUnavailable,
            LLMUnavailable,
            ask_rule_match,
            email_dict_from_row,
            read_classification,
            resolve_classification,
        )
        from gateway.routes.email.automation.rules import auto_run_on
        async with _tenant_session() as db:
            # EM-G11c2: the member's Auto-run choice decides every write of
            # this job other than the status rows.
            writes = await auto_run_on(db, account_id) or not obey_auto_run
            # Select threads that NEED WORK, not simply the newest ones.
            #
            # This used to take the 200 most recent threads from the last 30
            # days and skip the ones already classified. On a real mailbox those
            # 200 are exactly the already-classified ones, so the backfill spun
            # without reaching anything older — measured live: 295 of 3,487
            # threads (8.5%) had a status, and mail older than a month could
            # never acquire one. Filtering in SQL means every cycle picks up 200
            # threads that actually need doing, and the backlog drains instead
            # of standing still.
            #
            # 🔴 The new-mail floor (owner decision (d), EM-T5b-2 fix rounds
            # 2 and 3): an INBOX or a SENT gap thread is selected only when
            # its latest message arrived at or after the oldest enabled rule.
            # The inbox rows go to the split form of `classify_matches`, and
            # the sent rows go to `_mark_thread_replied`. Each one asks for a
            # status (Jev in `on`) and writes it and provider labels. Older
            # mail changes only through "Process past emails". With no
            # enabled rule the floor is NULL, so neither kind is selected.
            # The filed rows keep no floor: they get a fixed FYI, with no
            # model call and no provider write.
            # WS-17 HIST-2 (D-EM-74): a thread whose latest message is
            # history is not selected either (`_backfill_candidates_sql`).
            rows = (await db.execute(text(_backfill_candidates_sql()
            ), {"aid": account_id})).fetchall()
            if not rows:
                return
            # Carry last_message_id + reason so we can both (a) skip threads
            # whose latest message is unchanged, and (b) STILL re-determine a
            # thread whose stored status is PROVISIONAL — a "· auto" reason
            # means a prior LLM fallback guessed AWAITING. Those self-heal here
            # instead of sticking.
            existing = {
                r.thread_id: (str(r.last_message_id), r.reason or "")
                for r in (await db.execute(text(
                    "SELECT thread_id, last_message_id, reason "
                    "FROM email_thread_status WHERE account_id = :aid"
                ), {"aid": account_id})).fetchall()
            }
            # Thread-status classification only decides whether a thread needs
            # a reply — the knowledge base is drafting facts, pure noise +
            # token cost in this prompt. Drop it (3.5).
            about, _sig = await _load_assistant_about(
                db, account_id, include_kb=False)
            # The address of this mailbox and each mailbox of the member, in
            # one read (D-EM-27, EM-T8e-1).
            me = await resolve_self(db, account_id)
            self_email = me.address
            extra_domains = await resolve_org_domains(db, account_id)

        # EM-T16 PR-A: in `on`, with the flag, skip a thread whose last
        # status ask was undecided, BEFORE the two caps. No session is open.
        backoff = _status_backoff_on()
        latest_ids = {r.thread_id: r.id for r in rows}
        rows = await _drop_marked_rows(account_id, rows, backoff)

        sent_threads, gap_inbound, filed_rows = _split_backfill_rows(
            rows, existing)

        # Its own phase with its own handler: a failed filed write must not
        # skip the sent threads of this cycle.
        await _write_filed_fyi(account_id, filed_rows)

        for tid in sent_threads:
            # NO session of ours is open here. `_mark_thread_replied` opens its
            # own sessions and spends a full LLM determination in one.
            #
            # A session held open across that call sits `idle in transaction`,
            # holding ACCESS SHARE on every table it touched, for the length of
            # the call, times up to _REPLY_DETERMINE_CAP consecutive sent
            # threads. That is the exact shape that took production down on
            # 2026-08-06: a session parked mid-LLM-call, a migration's ALTER
            # TABLE queued behind its lock, and Postgres's FIFO lock queue then
            # stalling every later reader of that table.
            outcome = await _mark_thread_replied(account_id, tid, labels=writes)
            await _back_off_if_undecided(
                backoff, outcome, account_id, tid, latest_ids[tid])

        gap = gap_inbound[:_BACKFILL_INBOUND_CAP]  # cap engine work per cycle
        if not gap:
            return
        # The provider is needed to collapse a thread's labels upstream as well
        # as locally. Fetched once, and only when there is inbound work — an
        # auth failure must not stop the deterministic passes above.
        async with _tenant_session() as db:
            gap_attach = await _attachment_summaries(db, [r.id for r in gap])
            acc_row = (await db.execute(text(
                "SELECT provider, credentials_encrypted FROM email_accounts "
                "WHERE id = :id"
            ), {"id": account_id})).fetchone()
        mailbox = Mailbox(account_id, None, None)
        # EM-G11c2: with Auto-run OFF there is no provider, so no mail moves
        # (`read_moved_out`).
        if acc_row and writes:
            from acb_llm.key_store import get_key_store  # noqa: PLC0415
            mailbox.store = get_key_store()
            creds = json.loads(
                mailbox.store.decrypt(acc_row.credentials_encrypted))
            mailbox.provider = _instantiate_provider(acc_row.provider, creds)
            if not await mailbox.sign_in():
                mailbox.provider = None  # the label steps stay local
        for r in gap:
            # extra_domains is a KEYWORD arg (positional lands it in self_name).
            email = email_dict_from_row(
                r, self_email, about, extra_domains=extra_domains,
                attachments=gap_attach.get(str(r.id), ""),
                self_addresses=me.self_addresses)
            # Match + full-thread status determination through the shared
            # split form of engine.classify_matches (the SAME #110 path the
            # live runner uses, EM-T4a-2 PR-B1, §10.4.6). Block R reads, the
            # rule-match ask runs with NO block open, and Block W writes.
            status: JobStatus | None = None
            try:
                async with _tenant_session() as db:
                    plan = await read_classification(
                        db, account_id, r, email, multi_rule=False, resolve=True)
                    # Fail closed: this raises when a reader swallowed a failed statement.
                    await db.execute(text("SELECT 1"))
                # PR-B3: in `on`, the status-first ask runs with NO block
                # open, before the rule match. "Undecided" raises here.
                try:
                    status = await ask_status_first(plan.first)
                except DecisionUnavailable:
                    status = UNDECIDED  # EM-T16 PR-A: the back-off below
                    raise
                # EM-T16 PR-B: when the status decides the thread, the
                # rule match is not asked. The backfill writes no History.
                asked = [] if skip_rule_match(
                    plan.first, status, account_id=account_id,
                    job="backfill") else await ask_rule_match(plan.match)
                # Block S (EM-T4a-2 PR-B2): only when the job asks the
                # status. The ask runs with NO block open after it.
                if status_ask_needed(plan, r, asked):
                    async with _tenant_session() as db:
                        seen = await read_job_status(
                            db, account_id, r, move_keys=status_move_keys(plan))
                        # Fail closed, as at the end of Block R.
                        await db.execute(text("SELECT 1"))
                    status = await ask_job_status(seen)
                # Block W: one block per gap thread. It lands where the
                # per-thread commit used to land. EM-T4a-3 PR 5: no provider
                # call runs in it. When a cleanup rule moved a mail out, the
                # job brings it back between two blocks, and the status row
                # comes last: with it, no later cycle selects the thread.
                async with _tenant_session() as db:
                    matches = await resolve_classification(
                        db, account_id, r, plan, asked, status=status)
                    moved = await read_moved_out(
                        db, mailbox.provider, account_id, r.thread_id, matches)
                    if not moved:
                        step = await project_for_labels(
                            db, account_id, r, matches, labels=writes)
                if moved:
                    await restore_moved_out(mailbox, r.thread_id, moved)
                    step = await own_block(partial(
                        project_for_labels, account_id=account_id, message_row=r,
                        matches=matches, labels=writes))
                # Collapse the thread to that ONE conversation label. This
                # backfill wrote the status row but never reconciled the
                # labels, so earlier messages kept whatever they were tagged
                # with and a thread ended up wearing Reply AND Awaiting AND
                # Done at once — 68 threads on the live account. The status row
                # and the labels are two views of one decision; writing only
                # the first is what let them disagree. EM-G11c2: with Auto-run
                # OFF, the status row is the only write.
                await settle_step(mailbox, step)
            except LLMUnavailable as exc:
                # Classifier down for this one — skip it (this backfill writes
                # no watermark, so the gap query re-selects it next cycle)
                # rather than abort the whole batch on the outer handler. The
                # raise comes before any write of Block W, which rolls back.
                #
                # EM-T16 PR-A: an undecided STATUS ask in `on` keeps a mark,
                # from `ask_status_first` or from `_resolve_on` in Block W.
                # An undecided rule match leaves `status` at no verdict, and
                # a spent budget is not `DecisionUnavailable`, so neither
                # keeps one. No session is open here.
                await _back_off_if_undecided(
                    backoff and isinstance(exc, DecisionUnavailable), status,
                    account_id, r.thread_id, r.id)
                continue
            finally:
                await mailbox.keep()
    except Exception as exc:  # noqa: BLE001
        _log.warning("email.classify_threads_failed",
                     account_id=account_id, error=str(exc)[:200])


# Reclassify progress, so the UI (or a poller) can watch a whole-mailbox rebuild
# drain instead of guessing when a fire-and-forget job finished. Same token guard
# as the other email jobs — a second reclassify supersedes the first cleanly.
_RECLASSIFY_JOBS = JobTracker()


def _business_days_cutoff(days: float) -> datetime:
    """UTC timestamp ``days`` business days before now (weekends skipped) — the
    follow-up window inbox-zero uses so a Friday email isn't chased on Sunday.
    The whole-day part steps over Mon–Fri; any fraction is applied as hours."""
    d = datetime.now(timezone.utc)
    whole = int(days)
    stepped = 0
    while stepped < whole:
        d -= timedelta(days=1)
        if d.weekday() < 5:  # Mon–Fri
            stepped += 1
    frac = days - whole
    if frac > 0:
        d -= timedelta(hours=frac * 24)
    return d


def _dt_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

# Safety ceiling on drain passes: 200 threads scanned per pass, so this covers a
# ~40k-thread mailbox — far past any real one. The real stop is "no more work" or
# "a pass made no progress"; this only bounds a pathological loop.
_RECLASSIFY_MAX_PASSES = 200


async def _count_reply_zero_backlog(db: Any, account_id: str) -> int:
    """How many threads still NEED a status — the same "needs work" predicate the
    backfill selects on (statusless, latest-message changed, or a provisional
    "· auto" status past its recheck window, :data:`_NEEDS_STATUS_SQL`).
    Drives both the progress total and the drain's stop test."""
    return (await db.execute(text(
        f"""WITH latest AS (
             SELECT DISTINCT ON (thread_id) thread_id, id, received_at
             FROM email_messages m
             WHERE account_id = :aid AND thread_id IS NOT NULL
               AND NOT {_draft_sql("m")}
             ORDER BY thread_id, received_at DESC
           )
           SELECT COUNT(*) FROM latest l
             LEFT JOIN email_thread_status s
                    ON s.account_id = :aid AND s.thread_id = l.thread_id
            WHERE {_NEEDS_STATUS_SQL}"""
    ), {"aid": account_id})).scalar() or 0


@automation_job  # EM-T4b: the cap and the daily budget bind its model calls
async def _reclassify_reply_zero_job(
    account_id: str, *, token: int | None = None,
) -> None:
    """Rebuild an account's Reply Zero statuses from scratch with the current
    rules-based logic — used when the classifier changed (e.g. to clear threads
    that the old parallel classifier stale-labelled as needs-reply).

    Drops the DERIVED statuses (NEEDS_REPLY / AWAITING / FYI) but PRESERVES DONE,
    so a user's "Mark done" decisions survive a reclassify. Then DRAINS the whole
    mailbox: it runs the backfill pass repeatedly until nothing still needs a
    status — not a fixed 8 passes, which on a real mailbox (3,500 threads, 200 a
    pass) rebuilt only the newest ~1,600 and left the rest on the old logic.

    Resumable by construction: a pass that makes NO progress (LLM down, so the
    inbound remainder can't be classified) stops the drain rather than spinning —
    those threads keep their gap, so re-triggering reclassify picks up where this
    left off. Progress is published per pass for the UI to poll. Best-effort.

    EM-T4a-0 (``email_app_master_plan.md`` §10.4.6): the reclassify route
    starts this as a BackgroundTask, which runs inside the tenant scope of its
    request. Each step is its own ``_tenant_session()`` block with that ambient
    tenant, and none calls ``commit()``. The reset DELETE is one block, and the
    first count is a second block, where the commit between them was. Each
    pass count is a block of its own. With no tenant bound, the first block
    raises ``TenantUnbound``, and the handler records it on the progress row."""
    try:
        async with _tenant_session() as db:
            await db.execute(text(
                "DELETE FROM email_thread_status "
                "WHERE account_id = :aid AND status <> 'DONE'"
            ), {"aid": account_id})
        async with _tenant_session() as db:
            total = await _count_reply_zero_backlog(db, account_id)
    except Exception as exc:  # noqa: BLE001
        _log.warning("email.reclassify_reset_failed",
                     account_id=account_id, error=str(exc)[:160])
        _RECLASSIFY_JOBS.finish(
            account_id, token, status="error", error=str(exc)[:160],
            finished_at=_dt_now_iso())
        return

    _RECLASSIFY_JOBS.update(account_id, token, total=total, remaining=total)
    prev_remaining: int | None = None
    for _ in range(_RECLASSIFY_MAX_PASSES):
        async with _tenant_session() as db:
            remaining = await _count_reply_zero_backlog(db, account_id)
        _RECLASSIFY_JOBS.update(
            account_id, token, remaining=remaining,
            processed=max(0, total - remaining))
        if remaining == 0:
            break
        # No forward progress since the last pass → the remainder can't be
        # classified right now (e.g. the LLM is unavailable). Stop instead of
        # looping to the safety cap; the gap persists, so this is resumable.
        if prev_remaining is not None and remaining >= prev_remaining:
            break
        prev_remaining = remaining
        # EM-G11c2 fix round 1: the member started this, so Auto-run does
        # not gate it.
        await _maybe_classify_threads(account_id, obey_auto_run=False)
    _RECLASSIFY_JOBS.finish(
        account_id, token, status="done", finished_at=_dt_now_iso())


class ThreadResolveRequest(BaseModel):
    account_id: str
    thread_id: str
    done: bool = True  # True = mark done (resolved); False = reopen
    # Dismiss ≠ Done: "never mind this thread" without pretending completion.
    # Files the thread as FYI (not awaiting anything, nothing claimed finished)
    # and does NOT close tasks captured from it. Overrides ``done``.
    dismiss: bool = False
    # "Move back" after Mark done (task 3995): with ``done=false``, the state
    # to restore. Ignored with the flag off.
    restore: mark_done.ThreadRestore | None = None


@router.post("/reply-zero/resolve")
async def resolve_thread(
    req: ThreadResolveRequest,
    background: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """Mark a thread done (inbox-zero's "Mark Done" / resolved=true) or reopen it.

    Done → status='DONE' (shows under the Done tab) and the provider/local labels
    are collapsed to "Done" (clearing stale Reply / Awaiting / Follow-up).
    Reopen → re-derive NEEDS_REPLY/AWAITING from the latest message's folder and
    swap the label back to Reply / Awaiting Reply.

    The pair must match (D-EM-19, EM-T8e-1): when no mail of ``account_id``
    has ``thread_id``, the answer is 404 and nothing is written. That covers
    the done, the reopen and the dismiss branches. The chat tool
    ``mark_thread_done`` has no mail id, so this check is what makes a wrong
    mailbox from the model fail closed.

    Task 3995, with ``EMAIL_MARK_DONE_ORGS`` on: Done writes a HELD status and
    returns ``previous``, ``restore`` moves the thread back, and a reopen is a
    write of the member (``mark_done.resolve_marked``). With the flag off
    ``restore`` is ignored."""
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous", level="send")
        await _assert_thread_in_mailbox(db, req.account_id, req.thread_id)
        if mark_done.mark_done_on() and not req.dismiss:
            return await mark_done.resolve_marked(
                db, background, account_id=req.account_id,
                thread_id=req.thread_id, done=req.done, restore=req.restore,
                user_email=user.email or "anonymous")
        keep_label = "Done"
        if req.dismiss:
            # A dead loop the user will never answer: file it as FYI. DONE
            # would lie (nothing was completed — and it would close captured
            # tasks); leaving it NEEDS_REPLY keeps a zombie in the ledger.
            keep_label = "FYI"
            memory = await stale_labels.before_act(
                db, req.account_id, req.thread_id, "FYI")
            await db.execute(text(
                "UPDATE email_thread_status SET status = 'FYI', "
                "reason = 'Dismissed by the user', classified_at = now()"
                f"{memory.sets} "
                "WHERE account_id = :aid AND thread_id = :tid"
            ), {"aid": req.account_id, "tid": req.thread_id, **memory.params})
        elif req.done:
            memory = await stale_labels.before_act(
                db, req.account_id, req.thread_id, "DONE")
            res = await db.execute(text(
                "UPDATE email_thread_status SET status = 'DONE', "
                f"classified_at = now(){memory.sets} "
                "WHERE account_id = :aid AND thread_id = :tid"
            ), {"aid": req.account_id, "tid": req.thread_id, **memory.params})
            if res.rowcount == 0:
                # Heuristic mode (no stored status yet) — create one as DONE.
                lm = (await db.execute(text(
                    "SELECT id, received_at FROM email_messages "
                    "WHERE account_id = :aid AND thread_id = :tid "
                    "ORDER BY received_at DESC LIMIT 1"
                ), {"aid": req.account_id, "tid": req.thread_id})).fetchone()
                await db.execute(text(
                    "INSERT INTO email_thread_status (account_id, thread_id, "
                    f"status, last_message_id, last_message_at, reason{memory.cols}) "
                    f"VALUES (:aid, :tid, 'DONE', :lmid, :lmat, 'Marked done'{memory.vals}) "
                    "ON CONFLICT (account_id, thread_id) "
                    f"DO UPDATE SET status = 'DONE', classified_at = now(){memory.sets}"
                ), {"aid": req.account_id, "tid": req.thread_id, **memory.params,
                    "lmid": lm.id if lm else None,
                    "lmat": lm.received_at if lm else None})
            # Marking the thread Done closes any OPEN task captured from it (the
            # commitment task, or an inbound capture on the same thread). The
            # helper only touches non-DONE tasks, so a task the forward path
            # already closed is left alone — no ping-pong.
            from gateway.routes.tasks.email_link import propagate_thread_done_to_tasks
            with contextlib.suppress(Exception):  # best-effort; thread is Done
                await propagate_thread_done_to_tasks(
                    db, user.email or "anonymous", req.account_id,
                    req.thread_id)
            # WS-PZ MM-1: the member marked the thread done. One row in the act
            # record, with no text. Dark behind MEMBER_ACTIONS_ORGS, and it never
            # fails the act (acb_common.member_actions.record_act).
            await member_actions.record_act(
                db, org=member_actions.org_of(user), member=user.email or "",
                app="email", act="mark_done", via="app", item_kind="thread",
                item_id=req.thread_id, mailbox_id=req.account_id,
                features=await act_features.of_thread(
                    db, member_actions.org_of(user), req.account_id, req.thread_id))
        else:
            # Reopen: re-derive from the latest message's folder. Resolve the
            # latest message directly (don't rely on last_message_id, which may
            # be NULL) so the UPDATE always lands.
            lm = (await db.execute(text(
                "SELECT folder FROM email_messages "
                "WHERE account_id = :aid AND thread_id = :tid "
                "ORDER BY received_at DESC NULLS LAST LIMIT 1"
            ), {"aid": req.account_id, "tid": req.thread_id})).fetchone()
            new_status = "AWAITING" if (
                lm and (lm.folder or "").lower() == "sent") else "NEEDS_REPLY"
            keep_label = (
                "Awaiting Reply" if new_status == "AWAITING" else "Needs Reply")
            memory = await stale_labels.before_act(
                db, req.account_id, req.thread_id, new_status)
            await db.execute(text(
                "UPDATE email_thread_status SET status = :st, "
                f"classified_at = now(){memory.sets} "
                "WHERE account_id = :aid AND thread_id = :tid"
            ), {"st": new_status, "aid": req.account_id, "tid": req.thread_id,
                **memory.params})
        # Collapse the provider/local labels to match the new status (clears the
        # stale Reply / Awaiting / Follow-up that the status update alone left).
        background.add_task(
            _reconcile_labels_bg, req.account_id, req.thread_id, keep_label,
            memory.written_at)
        return {"ok": True, "thread_id": req.thread_id, "done": req.done}


class ReplyZeroReclassifyRequest(BaseModel):
    account_id: str


@router.post("/reply-zero/reclassify")
async def reclassify_reply_zero(
    req: ReplyZeroReclassifyRequest,
    background: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """Rebuild Reply Zero from scratch with the current rules-based logic.

    Clears the derived statuses (Reply / Awaiting / FYI) — preserving threads
    you've marked Done — then DRAINS the whole mailbox through the rules engine
    (not a fixed handful of passes). Runs in the background; poll
    GET /email/reply-zero/reclassify/status for progress, or GET /email/reply-zero
    to see the rebuilt buckets."""
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
    # One rebuild at a time per account: a second click while one is draining
    # would double the LLM spend and race on the same status rows.
    if _RECLASSIFY_JOBS.is_running(req.account_id):
        return {"scheduled": False, "already_running": True}
    # Seed the running row + mint the guard token SYNCHRONOUSLY, before the task
    # is scheduled, so an immediate status poll sees "running" rather than a gap.
    token = _RECLASSIFY_JOBS.start(
        req.account_id, status="running", total=0, remaining=0, processed=0,
        started_at=_dt_now_iso(), finished_at=None, error=None)
    background.add_task(
        _reclassify_reply_zero_job, req.account_id, token=token)
    return {"scheduled": True}


@router.get("/reply-zero/reclassify/status")
async def reclassify_reply_zero_status(
    account_id: str = Query(...),
    user: UserContext = Depends(get_current_user),
):
    """Progress of an in-flight (or the last) whole-mailbox reclassify: status,
    total threads to rebuild, how many remain, and how many are done."""
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous", level="read")
    job = _RECLASSIFY_JOBS.get(account_id)
    if not job:
        return {"status": "idle"}
    return {k: v for k, v in job.items() if k != "token"}


#: CAPS-3 (task 5430): the most rows of one /reply-zero page. It was 200.
REPLY_ZERO_MAX_LIMIT = 2000


@router.get("/reply-zero")
async def reply_zero(
    background: BackgroundTasks,
    account_id: str = Query(...),
    type: str = Query("needs_reply"),  # needs_reply | awaiting | done
    limit: int = Query(50, ge=1, le=REPLY_ZERO_MAX_LIMIT),
    # CAPS-3: the page starts here. Zero keeps the old answer.
    offset: int = Query(0, ge=0),
    user: UserContext = Depends(get_current_user),
):
    """Threads in a Reply Zero bucket, read straight from the stored,
    rules-derived status (``email_thread_status``).

    Reply Zero is a PROJECTION of the rules pipeline — a thread shows up only once
    a rule has classified it. There is deliberately NO inbox fallback (the old
    "show every inbox thread until the first pass runs" behaviour is what made
    every email appear under "Reply"). On a cold account with nothing
    classified yet we kick off a one-off background backfill so the next poll is
    populated; an existing draft for the thread is surfaced (``draft_id``) so the
    UI offers "View draft" instead of drafting a second reply."""
    # A direct call that leaves offset out holds the Query default (an object).
    offset = offset if isinstance(offset, int) else 0
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous", level="read")
        want = {"awaiting": "AWAITING", "done": "DONE"}.get(type, "NEEDS_REPLY")
        # Trash is hidden from every bucket. The ACTIVE buckets read the ONE
        # live-thread rule of the digest and the shell's needs feed
        # (``digest._LIVE_THREAD``, HANDOFF H-286): a last message in trash,
        # junk or the archive, or one the member snoozed, is off the reply
        # queue. Done still shows an archived thread, so it hides trash only.
        # (Controlled literals — safe to inline.)
        from gateway.routes.email.digest import _LIVE_THREAD

        hidden = (_LIVE_THREAD if want in ("NEEDS_REPLY", "AWAITING")
                  else "LOWER(COALESCE(em.folder, '')) <> 'trash'")
        rows = (await db.execute(text(
            f"""SELECT ts.thread_id, ts.reason, ts.last_message_at,
                      em.id, em.subject, em.from_address, em.is_read,
                      d.id AS draft_id, d.body_text AS draft_text
               FROM email_thread_status ts
               JOIN email_messages em ON em.id = ts.last_message_id
               LEFT JOIN LATERAL (
                 SELECT id, body_text FROM email_messages dm
                 WHERE dm.account_id = ts.account_id
                   AND dm.thread_id = ts.thread_id
                   AND LOWER(COALESCE(dm.folder, '')) IN ('drafts', 'draft')
                 ORDER BY dm.updated_at DESC NULLS LAST, dm.received_at DESC
                 LIMIT 1
               ) d ON true
               WHERE ts.account_id = :aid AND ts.status = :st
                 -- Trash (all buckets). Junk, archive, snoozed (active buckets).
                 AND {hidden}
               -- The thread id breaks a tie, so a bigger LIMIT begins with
               -- the smaller one and the chat's next page repeats nothing.
               ORDER BY ts.last_message_at DESC NULLS LAST, ts.thread_id DESC
               LIMIT :limit OFFSET :offset"""
        ), {"aid": account_id, "st": want, "limit": limit, "offset": offset})).fetchall()

        # Cold start: nothing classified yet → schedule a one-off backfill so the
        # next poll fills in, instead of the old whole-inbox fallback.
        if not rows:
            has_any = (await db.execute(text(
                "SELECT 1 FROM email_thread_status WHERE account_id = :aid LIMIT 1"
            ), {"aid": account_id})).fetchone()
            if has_any is None:
                background.add_task(_maybe_classify_threads, account_id)

        fu_cutoff = None
        if type == "awaiting":
            fu_row = (await db.execute(text(
                "SELECT follow_up_awaiting_days, follow_up_days "
                "FROM email_assistant_settings WHERE account_id = :aid"
            ), {"aid": account_id})).fetchone()
            fu_days = 0
            if fu_row:
                fu_days = (getattr(fu_row, "follow_up_awaiting_days", 0)
                           or getattr(fu_row, "follow_up_days", 0) or 0)
            # Use the SAME business-day window as the reminder job so the badge
            # appears exactly when the "Follow-up" label / nudge fires — not a
            # day or two early because a weekend was counted.
            if fu_days > 0:
                fu_cutoff = _business_days_cutoff(float(fu_days))
        now = datetime.now(timezone.utc)
        out = []
        for r in rows:
            frm = _addr_dict(r.from_address)
            days = (now - r.last_message_at).days if r.last_message_at else None
            out.append({
                "thread_id": r.thread_id, "message_id": str(r.id),
                "subject": r.subject or "(no subject)",
                "from": frm.get("name") or frm.get("email", ""),
                "from_email": frm.get("email", ""),
                "received_at": (
                    r.last_message_at.isoformat() if r.last_message_at else None
                ),
                "is_read": r.is_read, "reason": r.reason or "",
                "awaiting_days": days,
                "needs_follow_up": bool(
                    fu_cutoff and r.last_message_at is not None
                    and r.last_message_at < fu_cutoff),
                # An existing draft in the thread (auto-drafted or saved) so the
                # UI shows "View draft" rather than drafting another reply.
                "draft_id": str(r.draft_id) if r.draft_id else None,
                "draft_preview": (r.draft_text or "") if r.draft_id else None,
            })
        return {"threads": out, "type": type}


