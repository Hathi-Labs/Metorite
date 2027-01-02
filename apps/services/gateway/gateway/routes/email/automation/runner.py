"""Automation · rule execution — applying rule actions, the run/test/history/
undo endpoints, and the background run + process-past jobs."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timezone
from functools import partial
from typing import TYPE_CHECKING, Annotated, Any

from acb_auth import UserContext, get_current_user
from email_ingestion.import_window import history_sql
from email_ingestion.llm_cap import automation_job
from email_ingestion.providers.base import ProviderSignInUnchecked
from fastapi import BackgroundTasks, Depends, HTTPException, Query
from gateway.routes.email.account_ref import resolve_account_filter

# Re-exported action machinery (2.3 split): the lazy importers (cleaner sweep,
# senders, rules) and the tests address these through the runner seam, and the
# apply loop below calls them via this module's namespace — so a test patching
# ``runner.apply_label`` still intercepts every caller.
from gateway.routes.email.automation import (
    mark_done,
    notify_flag,
    own_labels,
    rule_once,
)
from gateway.routes.email.automation.actions import (  # noqa: F401
    _apply_rule_actions,
    _email_looks_sensitive,
    _load_action_attachments,
    _render_template,
    _rule_label_values,
    apply_label,
    correct_applied_labels,
    mirror_label,
    mirror_removal,
    push_label,
    remove_label,
)
from gateway.routes.email.automation.assistant import _load_assistant_about
from gateway.routes.email.automation.engine import (
    _MOVE_ACTIONS,
    UNANSWERED,
    LLMUnavailable,
    MatchRead,
    _email_payload_from_id,
    _is_conversation_status_rule,
    _match_email_to_rule,
    _match_email_to_rules_multi,
    ask_rule_match,
    ask_tells,
    classify_matches,
    email_dict_from_row,
    read_classification,
    read_rule_match,
    read_tells,
    resolve_classification,
    runs_beside,
    tells_only,
)
from gateway.routes.email.automation.identity import (
    resolve_org_domains,
    resolve_self_addresses,
)
from gateway.routes.email.automation.jobs import JobTracker
from gateway.routes.email.automation.label_settle import (
    LabelStep,
    Mailbox,
    once_more,
    settle_step,
)
from gateway.routes.email.automation.learning import (
    SenderPin,
    _is_auto_learnable_rule,
    learn_sender_pin,
)
from gateway.routes.email.automation.rule_run import (
    REPAIR_SKIPS,
    STOPPED_SQL,
    OneBlock,
    RuleRun,
    RunWaits,
    execution_row,
    log_execution,
    own_block,
    plan_run,
)
from gateway.routes.email.automation.rules import (
    NEW_MAIL_FLOOR_SQL,
    proposes_only,
)
from gateway.routes.email.automation.senders import _maybe_block_cold, read_cold_check
from gateway.routes.email.core import (
    SignInRefused,
    _assert_account_owner,
    _attachment_summaries,
    _date_range_clause,
    _instantiate_provider,
    _log,
    _parse_iso_date,
    _persist_rotated_creds,
    _provider_for_account,
    _rekey,
    _savepoint,
    _tenant_session,
    router,
    signed_in_provider,
)
from gateway.routes.email.mailbox_access import mailbox_predicate
from gateway.routes.email.provider_errors import MESSAGE_GONE_DETAIL
from gateway.routes.email.signature import SignatureForms
from pydantic import BaseModel
from sqlalchemy import text

if TYPE_CHECKING:
    from gateway.routes.email.automation.replyzero import MovedOut


def is_mail_gone_skip(status: str | None, action_errors: Any) -> bool:
    """True for a SKIPPED run whose mail was moved or deleted before the rule ran.

    The server decides, so the UI never guesses it. Every error of the run must
    be the "message is gone" detail. A suppressed or no-match skip carries no
    such error, and a mixed run is a real failure.
    """
    if status != "SKIPPED":
        return False
    if isinstance(action_errors, str):
        try:
            action_errors = json.loads(action_errors or "[]")
        except ValueError:
            return False
    if not isinstance(action_errors, list) or not action_errors:
        return False
    return all(
        isinstance(e, dict) and e.get("error") == MESSAGE_GONE_DETAIL
        for e in action_errors
    )


async def _account_self_email(db: Any, account_id: str) -> str:
    """The connected account's own address — passed to the classifier so it can
    tell whether the mailbox owner is a direct recipient (To) or only CC'd."""
    try:
        row = (await db.execute(text(
            "SELECT email_address FROM email_accounts WHERE id = :id"
        ), {"id": account_id})).fetchone()
        return (row.email_address or "") if row else ""
    except Exception:  # noqa: BLE001
        return ""


class RuleTestRequest(BaseModel):
    account_id: str
    email_id: str | None = None
    subject: str | None = None
    from_email: str | None = None
    body: str | None = None


async def _read_preview(
    db: Any, account_id: str, email: dict[str, str], message_id: str | None,
) -> tuple[MatchRead, MatchRead | None]:
    """What :func:`_ask_preview` needs to name the rule of one mail. It reads
    the rules that run beside another only when a model could still say "none"."""
    read = await read_rule_match(db, account_id, email, message_id=message_id)
    return read, None if read.decided else await read_tells(db, read)


async def _ask_preview(
    read: MatchRead, tells: MatchRead | None,
) -> dict[str, Any] | None:
    """The first rule that fits, or None. Call it with NO session open: it asks
    the model (EM-T4a-4 slice 7a). With no rule that files the mail, it is the
    first rule that runs beside another."""
    matches = await ask_rule_match(read) or await ask_tells(tells)
    return matches[0] if matches else None


@router.post("/rules/test")
async def test_rules(
    req: RuleTestRequest,
    user: UserContext = Depends(get_current_user),
):
    """Test the rules against one email (selected message or a pasted sample).

    A selected message must be a mail of ``account_id``, or the answer is
    404 (D-EM-19, EM-T8e-1): the rules of one mailbox never judge the mail
    of another. No session is open while the model answers. Fence:
    ``tests/unit/test_email_rule_routes_no_session_r8.py``."""
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
        if req.email_id:
            email = await _email_payload_from_id(
                db, req.email_id, user.email or "anonymous",
                account_id=req.account_id)
        else:
            email = {"subject": req.subject or "", "from": req.from_email or "",
                     "body": req.body or "", "to": ""}
        reads = await _read_preview(
            db, req.account_id, email, req.email_id or None)
    try:
        match = await _ask_preview(*reads)
    except LLMUnavailable:
        return {"matched": False, "rule": None,
                "reason": "The AI classifier is temporarily unavailable — "
                          "try again in a moment.",
                "actions": []}
    if not match:
        return {"matched": False, "rule": None, "reason": "No rule matched.",
                "actions": []}
    return {
        "matched": True,
        "rule": {"id": match["rule"]["id"], "name": match["rule"]["name"]},
        "reason": match["reason"],
        "actions": match["rule"]["actions"],
    }


class RuleTestRecentRequest(BaseModel):
    account_id: str
    limit: int = 8


@router.post("/rules/test/recent")
async def test_rules_recent(
    req: RuleTestRecentRequest,
    user: UserContext = Depends(get_current_user),
):
    """Test the rules against the most recent inbox messages (read-only).

    Returns, per email, which rule would match and the actions it would take —
    inbox-zero's "test on your real inbox" preview. Applies nothing.

    One session reads the mails and the rules, and it closes before the model
    gets the first question.
    """
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
        self_email = await _account_self_email(db, req.account_id)
        about, _ = await _load_assistant_about(db, req.account_id)
        rows = (await db.execute(text(
            """SELECT id, subject, body_text, snippet, from_address,
                      to_addresses, cc_addresses, thread_id, received_at
               FROM email_messages
               WHERE account_id = :aid AND LOWER(folder) = 'inbox'
               ORDER BY received_at DESC LIMIT :limit"""
        ), {"aid": req.account_id, "limit": min(req.limit, 15)})).fetchall()
        org_domains = await resolve_org_domains(db, req.account_id)
        selves = await resolve_self_addresses(db, req.account_id)
        attach = await _attachment_summaries(db, [r.id for r in rows])
        reads = [await _read_preview(db, req.account_id, email_dict_from_row(
            r, self_email, about, extra_domains=org_domains,
            attachments=attach.get(str(r.id), ""), self_addresses=selves,
        ), str(r.id)) for r in rows]
    results = []
    for r, read in zip(rows, reads, strict=True):
        frm = r.from_address if isinstance(r.from_address, dict) \
            else json.loads(r.from_address or "{}")
        try:
            match = await _ask_preview(*read)
        except LLMUnavailable:
            match = None  # preview only — a transient outage, not a verdict
        results.append({
            "email_id": str(r.id),
            "subject": r.subject or "(no subject)",
            "from": frm.get("name") or frm.get("email", ""),
            "matched": bool(match),
            "rule": {"id": match["rule"]["id"], "name": match["rule"]["name"]}
            if match else None,
            "reason": match["reason"] if match else "",
            "actions": [a["type"] for a in match["rule"]["actions"]]
            if match else [],
        })
    return {"results": results}


#: The rules applied at or after ``:since`` on the named mailboxes of the
#: member, one row for each message (the newest), the newest first. A row
#: with no message stands for itself. The status index
#: ``(account_id, status, created_at DESC)`` (migration 86) serves it.
_APPLIED_SINCE_SQL = """
SELECT id, account_id, message_id, subject, rule_name, created_at FROM (
    SELECT DISTINCT ON (COALESCE(er.message_id, er.id))
           er.id, er.account_id, er.message_id, er.subject, er.rule_name,
           er.created_at
      FROM email_executed_rules er
     WHERE er.account_id IN (SELECT id FROM email_accounts
                              WHERE {owner}
                                AND id = ANY(CAST(:ids AS uuid[])))
       AND er.status = 'APPLIED'
       AND er.created_at >= CAST(:since AS timestamptz)
     ORDER BY COALESCE(er.message_id, er.id), er.created_at DESC, er.id DESC
) newest
ORDER BY created_at DESC, id DESC
LIMIT :limit"""


async def applied_rules_since(
    user: UserContext, account_ids: list[str], since: datetime, *, limit: int,
) -> list[dict[str, Any]]:
    """The rules that ran on my mail at or after ``since``: one bounded read.

    For the shell's Handled group (``my_day_feed.md`` MD-2c). It reads
    ``email_executed_rules`` with status ``APPLIED`` on the mailboxes in
    ``account_ids`` that the member OWNS, the owner predicate of
    :func:`rules_history`. A mailbox in ``account_ids`` that is not the
    member's gives no row. It keeps a row whose message is in the trash,
    because the rule may have put it there. :func:`rules_history` hides such
    a row, and this read must not.

    Not a route. The shell calls it after its own ``feature:email`` check.
    It writes nothing, and the address is the authenticated one.
    """
    ids = [str(a) for a in account_ids]
    if not ids:
        return []
    async with _tenant_session() as db:
        rows = (await db.execute(text(_APPLIED_SINCE_SQL.format(
                owner=mailbox_predicate(uid="uid", level="read"))), {
            "uid": user.email or "anonymous", "ids": ids, "since": since,
            "limit": max(1, int(limit)),
        })).fetchall()
    return [{
        "id": str(r.id),
        "account_id": str(r.account_id),
        "message_id": str(r.message_id) if r.message_id else None,
        "subject": r.subject,
        "rule_name": r.rule_name,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    } for r in rows]


@router.get("/rules/history")
async def rules_history(
    account_id: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    include_deleted: bool = Query(False),
    since: Annotated[datetime | None, Query()] = None,
    user: UserContext = Depends(get_current_user),
):
    """Executed-rule audit log for the user's accounts.

    By default, entries whose underlying message was deleted upstream (moved to
    TRASH by delta reconciliation — e.g. an AI draft the user discarded) are
    hidden, so History reflects the live mailbox. Pass ``include_deleted=true``
    to see the full immutable log.

    ``since`` (EM-S11b) is the start time of a run. The route then returns the
    rows that were written from that time, newest ACT first. Without it the
    order is that of the mail, so the rows of a sweep of old mail fall under
    the limit. ``idx_email_executed_rules_account`` serves the filter and the
    sort for one mailbox."""
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous")
        params: dict[str, Any] = {"uid": user.email or "anonymous", "limit": limit}
        scope = ("er.account_id IN (SELECT id FROM email_accounts WHERE "
                 + mailbox_predicate(uid="uid", level="read"))
        if account_id:
            scope += " AND id = :aid"
            params["aid"] = account_id
        scope += ")"
        if not include_deleted:
            # Keep no-match rows (message_id NULL) and rows for messages we
            # never synced; drop only those we know were trashed/deleted.
            scope += (" AND (em.id IS NULL OR "
                      "lower(coalesce(em.folder, '')) NOT IN ('trash', 'deleted'))")
        # Newest mail first. With ``since``, newest act first.
        order = "COALESCE(em.received_at, er.created_at) DESC, er.id DESC"
        if since is not None:
            params["since"] = since if since.tzinfo else since.replace(tzinfo=UTC)
            scope += " AND er.created_at >= :since"
            if account_id:
                scope += " AND er.account_id = CAST(:aid AS uuid)"
            order = "er.created_at DESC, er.id DESC"
        rows = (await db.execute(text(
            f"""SELECT er.id, er.rule_id, er.rule_name, er.subject, er.from_address,
                       er.status, er.automated, er.actions_taken, er.reason,
                       er.created_at, er.match_source, er.action_errors,
                       er.message_id, em.snippet, em.received_at, em.categories,
                       r.instructions, r.from_pattern, r.to_pattern,
                       r.subject_pattern, r.body_pattern, r.conditional_operator,
                       d.draft_text
                FROM email_executed_rules er
                LEFT JOIN email_messages em ON er.message_id = em.id
                LEFT JOIN email_rules r ON er.rule_id = r.id
                LEFT JOIN email_ai_drafts d
                  ON d.account_id = er.account_id AND d.thread_id = em.thread_id
                WHERE {scope}
                ORDER BY {order}
                LIMIT :limit"""
        ), params)).fetchall()

        # Fetch each matched rule's action specs once so the hover popover can
        # render the actions (label / to / subject …), not just their types.
        rule_ids = sorted({str(r.rule_id) for r in rows if r.rule_id})
        actions_by_rule: dict[str, list[dict[str, Any]]] = {}
        if rule_ids:
            act_rows = (await db.execute(text(
                """SELECT rule_id, type, label, subject, content, to_address,
                          cc_address, bcc_address, url, delay_minutes, attachments
                   FROM email_actions WHERE rule_id = ANY(:rids)
                   ORDER BY rule_id"""
            ), {"rids": rule_ids})).fetchall()
            for a in act_rows:
                actions_by_rule.setdefault(str(a.rule_id), []).append({
                    "type": a.type, "label": a.label, "subject": a.subject,
                    "content": a.content, "to_address": a.to_address,
                    "cc_address": a.cc_address, "bcc_address": a.bcc_address,
                    "url": a.url, "delay_minutes": a.delay_minutes,
                    "attachments": a.attachments if isinstance(a.attachments, list)
                    else json.loads(a.attachments or "[]"),
                })

        return {
            "history": [
                {"id": str(r.id),
                 "rule_id": str(r.rule_id) if r.rule_id else None,
                 "rule_name": r.rule_name, "subject": r.subject,
                 "from": r.from_address, "status": r.status, "automated": r.automated,
                 "actions": r.actions_taken if isinstance(r.actions_taken, list)
                 else json.loads(r.actions_taken or "[]"),
                 "reason": r.reason, "snippet": r.snippet or "",
                 "message_id": str(r.message_id)
                 if getattr(r, "message_id", None) else None,
                 "match_source": getattr(r, "match_source", None),
                 "action_errors": (
                     r.action_errors if isinstance(r.action_errors, list)
                     else json.loads(r.action_errors or "[]")
                 ) if getattr(r, "action_errors", None) is not None else [],
                 "mail_gone": is_mail_gone_skip(
                     r.status, getattr(r, "action_errors", None)),
                 "created_at": r.created_at.isoformat() if r.created_at else None,
                 "received_at": r.received_at.isoformat()
                 if getattr(r, "received_at", None) else None,
                 # The AI draft generated for this thread (DRAFT_EMAIL action),
                 # so the hover pill can preview it. Cleared once the user sends.
                 "draft_preview": (getattr(r, "draft_text", None) or None),
                 "labels": (
                     r.categories if isinstance(r.categories, list)
                     else json.loads(r.categories or "[]")
                 ) if getattr(r, "categories", None) is not None else [],
                 "conditions": {
                     "instructions": r.instructions,
                     "from_pattern": r.from_pattern,
                     "to_pattern": r.to_pattern,
                     "subject_pattern": r.subject_pattern,
                     "body_pattern": r.body_pattern,
                     "conditional_operator": r.conditional_operator or "AND",
                 } if r.rule_id else None,
                 "rule_actions": actions_by_rule.get(
                     str(r.rule_id) if r.rule_id else "", [])}
                for r in rows
            ]
        }


@router.get("/messages/{message_id}/timeline")
async def message_timeline(
    message_id: str,
    user: UserContext = Depends(get_current_user),
):
    """The audit timeline for a single message — every automation event that ever
    touched it, oldest first.

    Reply Zero History is a *global* feed of what the rules engine did across the
    mailbox; this is its per-message inverse: open one email and see its whole
    story — when it arrived, and each rule run that classified, labelled, drafted,
    moved, or failed on it (including corrections that re-ran later). Reuses the
    same `email_executed_rules` audit rows, scoped to this one message and to the
    caller's own accounts."""
    async with _tenant_session() as db:
        # Anchor: the message itself (received event) + ownership check. A message
        # the caller doesn't own — or one we never synced — yields 404, never a
        # cross-account peek.
        msg = (await db.execute(text(
            """SELECT em.id, em.subject, em.received_at, em.folder,
                      em.from_address ->> 'email' AS from_email,
                      em.from_address ->> 'name' AS from_name
               FROM email_messages em
               JOIN email_accounts ea ON ea.id = em.account_id
               WHERE em.id = :mid AND """
            + mailbox_predicate("ea", uid="uid", level="read")
        ), {"mid": message_id, "uid": user.email or "anonymous"})).fetchone()
        if msg is None:
            raise HTTPException(status_code=404, detail="Message not found")

        rows = (await db.execute(text(
            """SELECT er.id, er.rule_id, er.rule_name, er.status, er.automated,
                      er.actions_taken, er.reason, er.action_errors,
                      er.match_source, er.created_at
               FROM email_executed_rules er
               WHERE er.message_id = :mid
               ORDER BY er.created_at ASC"""
        ), {"mid": message_id})).fetchall()

        events: list[dict[str, Any]] = []
        if msg.received_at:
            events.append({
                "kind": "received",
                "at": msg.received_at.isoformat(),
                "from": msg.from_name or msg.from_email or "",
                "from_email": msg.from_email or "",
            })
        for r in rows:
            actions = (r.actions_taken if isinstance(r.actions_taken, list)
                       else json.loads(r.actions_taken or "[]"))
            errors = ((r.action_errors if isinstance(r.action_errors, list)
                       else json.loads(r.action_errors or "[]"))
                      if r.action_errors is not None else [])
            events.append({
                "kind": "skipped" if r.status == "SKIPPED" else "rule",
                "at": r.created_at.isoformat() if r.created_at else None,
                "rule_id": str(r.rule_id) if r.rule_id else None,
                "rule_name": r.rule_name,
                "status": r.status,
                "automated": bool(r.automated),
                "actions": actions,
                "action_errors": errors,
                "match_source": r.match_source,
                "mail_gone": is_mail_gone_skip(r.status, r.action_errors),
                "reason": r.reason,
            })
        # Oldest-first overall: the received anchor may post-date an execution row
        # only in odd backfills, so sort the whole list by timestamp defensively.
        events.sort(key=lambda e: e.get("at") or "")

        return {
            "message_id": message_id,
            "subject": msg.subject or "",
            "events": events,
        }


# Actions a retry will never perform, however the original rule was configured.
# A retry re-runs a decision the assistant ALREADY made, possibly weeks ago; the
# label and the move are idempotent and safe to repeat, but sending or drafting
# a reply to a stale conversation is neither, and doing it unattended as part of
# a bulk repair is exactly the kind of outward-facing surprise the user cannot
# undo. If a reply was genuinely wanted, it can be drafted from the message.
# NOTIFY_ME too: a WhatsApp message about a mail of weeks ago is noise (RE-5).
GONE_RUN_REASON = "The mail was moved or deleted before the rule ran."


def run_status(
    actions_taken: list[Any], action_errors: list[dict[str, str]],
) -> tuple[str, str | None]:
    """The status of a rule run, and a reason when the run has its own.

    No action taken and every error "message gone": SKIPPED. The mail left
    before the rule ran, so the rule did not fail. No action taken with any
    other error: FAILED. Anything else, including partial success: APPLIED.
    """
    if action_errors and not actions_taken:
        if all(e.get("error") == MESSAGE_GONE_DETAIL for e in action_errors):
            return "SKIPPED", GONE_RUN_REASON
        return "FAILED", None
    return "APPLIED", None


_RETRY_SKIPPED_ACTIONS = REPAIR_SKIPS


async def retry_failed_executions(
    account_id: str, *, limit: int = 200, user_email: str | None = None,
) -> dict[str, Any]:
    """Re-apply rule runs whose every action the mail server refused.

    Deterministic repair, NOT re-classification: it replays the rule the
    assistant already chose, so it costs no model calls and cannot change any
    decision. The only thing that differs from the original run is the message
    id — Outlook re-keys a message when it moves, which is what stranded these
    in the first place, so each one is re-read immediately before acting.

    Safe to run repeatedly: LABEL and MOVE_FOLDER are idempotent, and a row that
    succeeds is flipped to APPLIED so it is not retried again.
    """
    async with _tenant_session() as db:
        owner = user_email
        if owner is None:
            owner = (await db.execute(text(
                "SELECT user_id FROM email_accounts WHERE id = :aid"
            ), {"aid": account_id})).scalar()
        if not owner:
            raise HTTPException(status_code=404, detail="Account not found")

        rows = (await db.execute(text(
            f"""SELECT er.id, er.rule_id, er.rule_name, er.message_id,
                      em.provider_message_id, em.thread_id, em.subject,
                      em.body_text, em.from_address
                 FROM email_executed_rules er
                 JOIN email_messages em ON em.id = er.message_id
                WHERE er.account_id = :aid AND er.status = 'FAILED'
                  AND er.rule_id IS NOT NULL
                  -- NEVER repair mail the user has since thrown away. Most of
                  -- these failures are the provider racing us, and by far the
                  -- commonest way that happens is the message being deleted or
                  -- junked — 92 of the 138 live failures ended in trash. A
                  -- MOVE_FOLDER replayed against one of those would lift it
                  -- back OUT of the bin into a category folder, resurrecting
                  -- mail the user deleted. A repair must never be able to do
                  -- that.
                  AND LOWER(COALESCE(em.folder, '')) NOT IN
                      ('trash', 'junk', 'spam', 'drafts', 'draft')
                  -- NEVER repair a run that stopped in the middle
                  -- (`rule_run.STOPPED_SQL` says why, EM-T4a-3 PR 4a).
                  AND NOT {STOPPED_SQL}
                  -- A one-time rule acts on one mail, and never in a repair.
                  AND NOT EXISTS (SELECT 1 FROM email_rules once
                                   WHERE once.id = er.rule_id AND once.one_time)
                ORDER BY er.created_at DESC
                LIMIT :limit"""
        ), {"aid": account_id, "limit": limit})).fetchall()
        if not rows:
            return {"considered": 0, "repaired": 0, "still_failing": 0,
                    "skipped_actions": []}

        provider, store, _owner_email = await _provider_for_account(
            db, account_id, owner)
        if not await provider.authenticate():
            raise HTTPException(status_code=502, detail="Provider auth failed")
        about, forms = await _load_assistant_about(db, account_id)

        # One lookup per distinct rule rather than per row: a batch repair is
        # usually a handful of rules across many messages.
        actions_by_rule: dict[str, list[dict[str, Any]]] = {}
        for rid in {str(r.rule_id) for r in rows}:
            act_rows = (await db.execute(text(
                """SELECT type, label, subject, content, to_address, cc_address,
                          bcc_address, url FROM email_actions
                    WHERE rule_id = :rid"""
            ), {"rid": rid})).fetchall()
            actions_by_rule[rid] = [dict(a._mapping) for a in act_rows]

        repaired = 0
        still_failing = 0
        skipped: set[str] = set()
        # Task 3995 (D5): a repair replays a rule, and no rule runs in a held
        # conversation. Its row says why. No read with the flag off.
        held = await mark_done.held_threads(
            db, account_id, [r.thread_id for r in rows if r.thread_id])
        for r in rows:
            if r.thread_id in held:
                await _skip_held_execution(db, str(r.id))
                continue
            actions = [a for a in actions_by_rule.get(str(r.rule_id), [])
                       if a.get("type") not in _RETRY_SKIPPED_ACTIONS]
            skipped.update(
                a["type"] for a in actions_by_rule.get(str(r.rule_id), [])
                if a.get("type") in _RETRY_SKIPPED_ACTIONS)
            if not actions:
                continue
            frm = r.from_address if isinstance(r.from_address, dict) \
                else json.loads(r.from_address or "{}")
            email = {"subject": r.subject or "", "from": frm.get("email", ""),
                     "body": r.body_text or "", "thread_id": r.thread_id or ""}
            errors: list[dict[str, str]] = []
            mail = OneBlock(db, str(r.message_id), r.provider_message_id)
            taken = await _apply_rule_actions(
                db, provider, str(r.message_id), r.provider_message_id,
                actions, email, about, forms, owner,
                account_id=account_id, errors_out=errors,
                rule_id=str(r.rule_id), mail=mail,
            )
            status, gone_reason = run_status(taken, errors)
            if status == "APPLIED":
                repaired += 1
            elif status == "FAILED":
                still_failing += 1
            # A SKIPPED row (mail gone) is neither repaired nor failing.
            await db.execute(text(
                "UPDATE email_executed_rules SET status = :st, "
                "actions_taken = :acts, action_errors = CAST(:aerr AS JSONB), "
                "reason = COALESCE(:reason, reason), "
                "provider_message_id = :pmid WHERE id = :eid"
            ), {"eid": str(r.id), "st": status, "acts": json.dumps(taken),
                "aerr": json.dumps(errors), "reason": gone_reason,
                "pmid": mail.pmid})

        # The hold may have begun during the provider I/O above.
        await mark_done.recheck_after_io(
            db, provider, account_id,
            [r.thread_id for r in rows if r.thread_id not in held])
        await _persist_rotated_creds(db, store, account_id, provider)
        _log.info("email.retry_failed_done", account_id=account_id,
                  considered=len(rows), repaired=repaired,
                  still_failing=still_failing)
        return {"considered": len(rows), "repaired": repaired,
                "still_failing": still_failing,
                "skipped_actions": sorted(skipped)}


async def _skip_held_execution(db: Any, exec_id: str) -> None:
    """A rule run that the hold stops (task 3995): SKIPPED, with the reason of
    the hold, so History says why it did not run."""
    await db.execute(text(
        "UPDATE email_executed_rules SET status = 'SKIPPED', reason = :reason "
        "WHERE id = :eid"
    ), {"eid": exec_id, "reason": mark_done.HELD_SKIP_REASON})


class RetryFailedRequest(BaseModel):
    account_id: str
    limit: int = 200


@router.post("/rules/history/retry-failed")
async def retry_failed(
    req: RetryFailedRequest,
    user: UserContext = Depends(get_current_user),
):
    """Repair rule runs the mail server refused. Never drafts or sends."""
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
    return await retry_failed_executions(
        req.account_id, limit=max(1, min(req.limit, 1000)),
        user_email=user.email or "anonymous")


def _sender_email(value: Any) -> str:
    """The sender's address from ``email_executed_rules.from_address``.

    The writers store the plain address. A JSON object (``{name, email}``),
    as ``email_messages`` holds it, also reads, so a title of "Tell me on
    WhatsApp" never shows the raw object (WS-59 RE-5)."""
    if isinstance(value, dict):
        return str(value.get("email") or "")
    raw = str(value or "").strip()
    if raw.startswith("{"):
        try:
            parsed = json.loads(raw)
        except ValueError:
            return raw
        if isinstance(parsed, dict):
            return str(parsed.get("email") or "")
    return raw


@router.post("/rules/history/{exec_id}/approve")
async def approve_execution(
    exec_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Apply a PENDING (proposed) rule execution — the approval queue."""
    async with _tenant_session() as db:
        row = (await db.execute(text(
            """SELECT er.status, er.rule_id, er.message_id,
                      COALESCE(em.provider_message_id, er.provider_message_id)
                        AS provider_message_id,
                      er.thread_id, er.subject, er.from_address, er.account_id,
                      er.reason, ea.provider, ea.credentials_encrypted,
                      ea.user_id, em.body_text
               FROM email_executed_rules er
               JOIN email_accounts ea ON er.account_id = ea.id
               LEFT JOIN email_messages em ON er.message_id = em.id
               WHERE er.id = :eid AND """
            + mailbox_predicate("ea", uid="uid", level="manage")
        ), {"eid": exec_id, "uid": user.email or "anonymous"})).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Execution not found")
        if row.status != "PENDING":
            raise HTTPException(status_code=400, detail="Not pending")
        if not row.rule_id:
            raise HTTPException(status_code=400, detail="Rule no longer exists")
        # Task 7002: a one-time rule never proposes, so this row is of a test.
        if (await db.execute(text(
                "SELECT one_time FROM email_rules WHERE id = :rid"
        ), {"rid": row.rule_id})).scalar() is True:
            raise HTTPException(status_code=409, detail=rule_once.NOT_FROM_A_TEST)
        # Task 3995 (D5): a proposal of a held conversation does not run. The
        # member marked the conversation done after the rule proposed it.
        if await mark_done.thread_is_held(db, str(row.account_id), row.thread_id):
            await _skip_held_execution(db, exec_id)
            return {"ok": True, "status": "SKIPPED", "actions": [],
                    "reason": mark_done.HELD_SKIP_REASON}

        act_rows = (await db.execute(text(
            """SELECT type, label, subject, content, to_address, cc_address,
                      bcc_address, url FROM email_actions WHERE rule_id = :rid"""
        ), {"rid": row.rule_id})).fetchall()
        actions = [dict(a._mapping) for a in act_rows]

        from acb_llm.key_store import get_key_store
        store = get_key_store()
        creds = json.loads(store.decrypt(row.credentials_encrypted))
        provider = _instantiate_provider(row.provider, creds)
        if not await provider.authenticate():
            raise HTTPException(status_code=502, detail="Provider auth failed")

        about, forms = await _load_assistant_about(db, str(row.account_id))
        email = {"subject": row.subject or "", "from": _sender_email(row.from_address),
                 "body": row.body_text or "", "thread_id": row.thread_id or ""}
        mail = OneBlock(db, str(row.message_id), row.provider_message_id)
        taken = await _apply_rule_actions(
            db, provider, str(row.message_id), row.provider_message_id,
            actions, email, about, forms, row.user_id,
            account_id=str(row.account_id), rule_id=str(row.rule_id), mail=mail,
        )
        await db.execute(text(
            "UPDATE email_executed_rules SET status='APPLIED', actions_taken=:acts, "
            "provider_message_id=:pmid WHERE id=:eid"
        ), {"eid": exec_id, "acts": json.dumps(taken), "pmid": mail.pmid})
        # The hold may have begun during the provider I/O above.
        await mark_done.recheck_after_io(
            db, provider, str(row.account_id), [row.thread_id])
        if row.message_id:
            await _stamp_processed_watermark(
                db, row.message_id, provider=provider)
        await _persist_rotated_creds(db, store, str(row.account_id), provider)
        return {"ok": True, "status": "APPLIED", "actions": taken}


@router.post("/rules/history/{exec_id}/reject")
async def reject_execution(
    exec_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Dismiss a PENDING rule execution without applying it."""
    async with _tenant_session() as db:
        res = await db.execute(text(
            """UPDATE email_executed_rules er
               SET status = 'REJECTED'
               FROM email_accounts ea
               WHERE er.id = :eid AND er.account_id = ea.id
                 AND """
            + mailbox_predicate("ea", uid="uid", level="manage")
            + " AND er.status = 'PENDING'"
        ), {"eid": exec_id, "uid": user.email or "anonymous"})
        if res.rowcount == 0:
            raise HTTPException(status_code=404, detail="Pending execution not found")
        return {"ok": True, "status": "REJECTED"}


async def _applied_execution(db: Any, exec_id: str, owner: str) -> Any:
    """The APPLIED run that *owner* can undo, or 404 or 400. ``labels`` holds
    the labels that its rule puts on a mail."""
    row = (await db.execute(text(
        # The id of the mail NOW. Outlook gives a moved mail a new id, and
        # the old one answers 404. The audit row serves a mail that we no
        # longer hold (EM-T4a-3 PR 4a).
        """SELECT er.status, er.message_id, em.folder,
                  COALESCE(em.provider_message_id, er.provider_message_id)
                    AS provider_message_id,
                  er.actions_taken, er.account_id, ea.provider,
                  ea.credentials_encrypted,
                  ARRAY(SELECT a.label FROM email_actions a
                         WHERE a.rule_id = er.rule_id AND a.type = 'LABEL'
                           AND a.label <> '') AS labels
           FROM email_executed_rules er
           JOIN email_accounts ea ON er.account_id = ea.id
           LEFT JOIN email_messages em ON er.message_id = em.id
           WHERE er.id = :eid AND """
        + mailbox_predicate("ea", uid="uid", level="manage")
    ), {"eid": exec_id, "uid": owner})).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Execution not found")
    if row.status != "APPLIED":
        raise HTTPException(
            status_code=400, detail="Only applied executions can be undone")
    return row


@router.post("/rules/history/{exec_id}/undo")
async def undo_execution(
    exec_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Reverse an APPLIED rule execution where possible: restore the message to
    the inbox (archive/move/trash/spam) and remove any labels the rule added.

    No session is open at the mail provider (EM-T4a-4 slice 7a). The run is read
    again after the sign-in, so an undo that came first answers 400 here, and
    the move gets the id that the mail has now. The new place is stored right
    after the move. The status comes last, so an undo that stops can be tried
    again. Fence: ``tests/unit/test_email_rule_routes_no_session_r8.py``."""
    from acb_llm.key_store import get_key_store

    owner = user.email or "anonymous"
    async with _tenant_session() as db:
        row = await _applied_execution(db, exec_id, owner)
    store = get_key_store()
    provider = _instantiate_provider(
        row.provider, json.loads(store.decrypt(row.credentials_encrypted)))
    account_id = str(row.account_id)
    try:
        async with signed_in_provider(provider, store, account_id):
            async with _tenant_session() as db:
                row = await _applied_execution(db, exec_id, owner)
            return await _undo(provider, exec_id, row)
    except SignInRefused:
        raise HTTPException(status_code=502, detail="Provider auth failed") from None


async def _before_labels(
    row: Any, labels: list[str], *, moved: bool, new_pid: str,
) -> None:
    """The block of :func:`_undo` between the move and the label push: the new
    place of the mail, and the note of the label learner. A sync can read the
    mail between that push and our last block (task 6680)."""
    mid = str(row.message_id)
    async with _tenant_session() as db:
        if moved:
            # A member who moved the mail during the call wins here.
            await db.execute(text(
                "UPDATE email_messages SET folder='inbox', updated_at=now() "
                "WHERE id=:id AND folder IS NOT DISTINCT FROM :was"
            ), {"id": mid, "was": row.folder})
        if new_pid != row.provider_message_id:
            await _rekey(db, mid, row.provider_message_id, new_pid)
        await own_labels.note(db, mid, removed=labels)


async def _undo(provider: Any, exec_id: str, row: Any) -> dict[str, Any]:
    """The provider half of :func:`undo_execution`, with each store in its own
    short session."""
    taken = row.actions_taken if isinstance(row.actions_taken, list) \
        else json.loads(row.actions_taken or "[]")
    pmid, mid = row.provider_message_id, str(row.message_id or "")
    labels = list(row.labels) if "LABEL" in taken else []
    reversed_actions: list[str] = []
    # The one set of moving actions. The rule match reads the same set for
    # its higher threshold (`engine._MOVE_ACTIONS`).
    moved, new_pid = any(t in _MOVE_ACTIONS for t in taken), pmid
    if moved:
        new_pid = await provider.move_to_folder(pmid, "inbox") or pmid
        reversed_actions.append("restored to inbox")
    if mid and (moved or labels):
        await once_more(partial(
            _before_labels, row, labels, moved=moved, new_pid=new_pid))
    gone: list[str] = []
    if labels:
        try:
            await provider.set_labels(new_pid, add=[], remove=labels)
        except Exception:
            # A refused push keeps the label here too (task 6640).
            _log.warning("email.undo_label_kept", execution_id=exec_id)
        else:
            gone = labels
            reversed_actions.append(f"removed label(s): {', '.join(gone)}")

    async def _undone() -> None:
        async with _tenant_session() as db:
            if gone and mid:
                # One note is enough. A second one can outlive the sync that
                # ended the first, and then it hides an act of the member.
                await mirror_removal(db, mid, gone, told=False)
            await db.execute(text(
                "UPDATE email_executed_rules SET status='UNDONE' "
                "WHERE id=:eid AND status='APPLIED'"
            ), {"eid": exec_id})

    await once_more(_undone)
    return {"status": "UNDONE", "reversed": reversed_actions}


class RuleRunRequest(BaseModel):
    account_id: str
    limit: int = 20
    dry_run: bool = True


@router.post("/rules/run")
async def run_rules(
    req: RuleRunRequest,
    background: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """Run enabled rules over recent inbox mail (scheduled in the background).

    `dry_run` (default) only logs what WOULD happen to the history; set it false
    to actually apply the matched actions. Poll GET /email/rules/history for
    results.
    """
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
    background.add_task(
        _run_rules_job, req.account_id, min(req.limit, 50), req.dry_run,
        user.email or "anonymous",
    )
    return {"scheduled": True, "dry_run": req.dry_run}


# ── "Process past emails" live progress ──────────────────────────────────────
# The process-past job runs as a fire-and-forget BackgroundTask. The frontend
# had no way to know it was running, so the UI showed nothing after the dialog
# closed. We track per-account progress in memory (the gateway runs a single
# uvicorn worker, so the request handler and the background task share this dict)
# and expose it via GET /rules/process-past/status for the UI to poll. State is
# ephemeral by design: if the process restarts the job dies too, so losing the
# tracker with it is correct.
# The "Process past emails" progress tracker. The monotonic-token guard that
# stops a stale run from clobbering a newer one now lives in JobTracker, shared
# with the cleaner's sweep (automation/jobs.py).
_PAST_JOBS = JobTracker()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _past_job_start(
    account_id: str, owner: str, total: int, dry_run: bool,
    *, downloading: bool = False, already_processed: int = 0,
) -> int:
    """Seed the tracker for a new run; returns a token the background job passes
    back so a superseded (older) run can't mutate the newer entry.

    ``downloading`` marks the run as in the pre-apply provider-backfill phase
    (the range is being fetched from upstream). The job then calls
    ``_past_job_begin_processing`` with the real in-range total once mail lands."""
    running = downloading or total > 0
    return _PAST_JOBS.start(
        account_id,
        owner=owner,
        status="running" if running else "done",
        phase="downloading" if downloading else "processing",
        total=total,
        processed=0,
        applied=0,
        skipped=0,
        # Excluded up front as already-processed — NOT part of `total`, and not
        # a failure. Kept distinct from `skipped` (in range, processed, matched
        # no rule) so the UI can tell "already done" from "nothing applied".
        already_processed=already_processed,
        dry_run=dry_run,
        started_at=_now_iso(),
        finished_at=None if running else _now_iso(),
        error=None,
        error_cause=None,
        error_code=None,
    )


#: The causes of a failed run, as a member reads them (EM-S11). The sync
#: banner draws "Sorting stopped: <cause>." ``error`` keeps the raw text for
#: the logs and for AI settings. A cause holds no exception text and no address.
PAST_CAUSE_UNKNOWN = "something went wrong while it ran"
PAST_CAUSE_DOWNLOAD = "the older mail could not be downloaded from your mailbox"
PAST_CAUSE_BUSY = "another sync of this mailbox was still running"
PAST_CAUSE_SIGN_IN = "your mailbox sign-in failed"

#: The code of each cause (``error_code``). The app picks the next step from
#: the code, never from the sentence.
PAST_CAUSE_CODES = {
    PAST_CAUSE_UNKNOWN: "unknown",
    PAST_CAUSE_DOWNLOAD: "download",
    PAST_CAUSE_BUSY: "busy",
    PAST_CAUSE_SIGN_IN: "sign_in",
}


def rules_job_of(account_id: str, owner: str) -> dict[str, Any] | None:
    """The run that applies rules to *account_id* now, for ``GET /accounts``.

    EM-S11 (D-EM-73, §14.4.6b). ``None`` with no run in flight, for a dry run,
    and for a run of another member (the owner check of
    :func:`process_past_status`). It reads memory only, so the list of
    mailboxes gets no new query.
    """
    job = _PAST_JOBS.get(account_id)
    if (not job or job.get("owner") != owner
            or job.get("status") != "running" or job.get("dry_run")):
        return None
    return {"phase": job.get("phase"), "processed": job.get("processed", 0),
            "total": job.get("total", 0)}


def _past_job_begin_processing(
    account_id: str, *, token: int | None = None, total: int,
    already_processed: int | None = None,
) -> None:
    """Leave the 'downloading' phase and record the real in-range total once the
    upstream backfill has landed, so the UI's 'N of M' reflects everything that
    will actually be processed (not the pre-download local count).

    ``already_processed`` is re-measured here for the same reason: the endpoint's
    figure predates the download, so mail that arrived (or was first synced)
    during it isn't reflected in it."""
    job = _PAST_JOBS.guarded(account_id, token)
    if not job:
        return
    job["total"] = total
    if already_processed is not None:
        job["already_processed"] = already_processed
    job["phase"] = "processing"
    if total <= 0:
        job["status"] = "done"
        job["finished_at"] = _now_iso()


def _past_job_tick(
    account_id: str, *, token: int | None = None,
    applied: int = 0, skipped: int = 0,
) -> None:
    job = _PAST_JOBS.guarded(account_id, token)
    if not job or job.get("status") != "running":
        return  # gone, superseded by a newer run, or already finished
    job["processed"] += 1
    job["applied"] += applied
    job["skipped"] += skipped


def _past_job_finish(
    account_id: str, *, token: int | None = None, error: str | None = None,
    drafts_skipped: int = 0, cause: str | None = None,
) -> None:
    job = _PAST_JOBS.guarded(account_id, token)
    if not job:
        return  # gone, or a newer run replaced this one — leave it running
    job["status"] = "error" if error else "done"
    job["error"] = error
    cause = (cause or PAST_CAUSE_UNKNOWN) if error else None
    job["error_cause"] = cause
    job["error_code"] = PAST_CAUSE_CODES[cause] if cause else None
    # Report suppressed drafting, so a run that deliberately skipped it doesn't
    # read as one where the rules simply ran in full.
    job["drafts_skipped"] = drafts_skipped
    job["finished_at"] = _now_iso()


# Rule actions that WRITE A DRAFT — the expensive, and on old mail usually
# unwanted, half of a rule. Each one calls the drafting model per message.
DRAFTING_ACTIONS = ("REPLY", "DRAFT_EMAIL", "FORWARD")


#: Rule actions a backfill NEVER runs, whatever the run asked. A WhatsApp
#: message about a mail of weeks ago is noise, and a 90-day backfill would
#: send one for each matched mail (WS-59 RE-5).
PAST_SKIPPED_ACTIONS = ("NOTIFY_ME",)


def _without_actions(match: dict[str, Any],
                     types: tuple[str, ...]) -> tuple[dict[str, Any], bool]:
    """A copy of ``match`` with the actions of *types* removed. Returns
    ``(match, stripped)``, and the same object when nothing was removed."""
    rule = match.get("rule") or {}
    actions = rule.get("actions") or []
    kept = [a for a in actions if a.get("type") not in types]
    if len(kept) == len(actions):
        return match, False
    return {**match, "rule": {**rule, "actions": kept}}, True


def _without_drafting(match: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """A copy of ``match`` with its drafting actions removed.

    Returns ``(match, stripped)``. The rule's other actions — label, archive,
    folder, mark-read — still run, because filing old mail is the point of a
    backfill; writing replies to it is not.
    """
    return _without_actions(match, DRAFTING_ACTIONS)


def _backfill_matches(matches: list[dict[str, Any]],
                      draft_replies: bool) -> tuple[list[dict[str, Any]], int]:
    """The matches of a backfill, and how many lost a drafting action.

    :data:`PAST_SKIPPED_ACTIONS` go always. Drafting goes unless the run
    asked for it."""
    out, drafts_skipped = [], 0
    for match in matches:
        match, _ = _without_actions(match, PAST_SKIPPED_ACTIONS)
        if not draft_replies:
            match, stripped = _without_drafting(match)
            drafts_skipped += 1 if stripped else 0
        out.append(match)
    return out, drafts_skipped


class RuleProcessPastRequest(BaseModel):
    account_id: str
    start_date: str | None = None  # ISO date (YYYY-MM-DD), inclusive
    end_date: str | None = None    # ISO date (YYYY-MM-DD), inclusive
    is_test: bool = False          # True = dry-run preview; False = apply for real
    include_read: bool = True      # False = only process unread mail in the range
    # Write drafts while backfilling. OFF BY DEFAULT, unlike a live run.
    #
    # A backfill walks months of already-resolved mail, and every draft action
    # spends a call on the drafting model. Defaulting this on meant pointing the
    # date picker at 90 days silently generated (and paid for) replies to
    # conversations that ended long ago, which the user then had to delete by
    # hand. Categorizing old mail is the point of a backfill; replying to it is
    # a separate, deliberate choice — so it has to be asked for.
    draft_replies: bool = False
    # Skip mail the rules have already run over (rules_processed_at IS NULL).
    # The date picker is a RANGE, not a cursor, so re-running it — or widening
    # it by a week — re-covers everything already done. Each of those messages
    # costs a classification call and rewrites a label it already has. Default
    # ON; turn it off to deliberately re-apply after changing a rule.
    skip_processed: bool = True
    limit: int = 1000


# Processing past mail is the ONE surface that spends a model call per message
# on a range the user picks by hand, and the picker is a free date input. Since
# "Clean older mail" can pull the whole mailbox into the local store, an
# unbounded range here stopped meaning "a few thousand" and started meaning
# "everything ever received".
#
#   "When processing past emails with AI, display a warning that extensive
#    categorization can be costly; limit processing to a few months up to a
#    year."                                                     — 2026-07-20
#
# Enforced HERE and not only in the dialog: the cap exists to bound spend, and a
# cap that lives only in the client is not a bound. A year is the ceiling, not
# the suggestion — the dialog's presets stop at 90 days.
_PROCESS_PAST_MAX_SPAN_DAYS = 366


def _assert_span_within_cap(
    start: datetime | None, end: datetime | None,
) -> int:
    """Days covered by [start, end]; 400 if it exceeds the cap.

    A missing ``start`` is not "a small range" — it is every message ever
    received, which is the most expensive request the API accepts. It is
    rejected with the same message as an over-wide one so the fix is the same:
    pick a start date.
    """
    if start is None:
        raise HTTPException(
            status_code=400,
            detail=f"Pick a start date. Processing past emails is limited to "
                   f"{_PROCESS_PAST_MAX_SPAN_DAYS} days per run because every "
                   f"email in the range costs an AI call.")
    span = ((end or datetime.now(timezone.utc)) - start).days + 1
    if span > _PROCESS_PAST_MAX_SPAN_DAYS:
        raise HTTPException(
            status_code=400,
            detail=f"That range covers {span} days. Processing past emails is "
                   f"limited to {_PROCESS_PAST_MAX_SPAN_DAYS} days per run "
                   f"because every email in the range costs an AI call — run "
                   f"it a year at a time.")
    return span


@router.get("/rules/process-past/estimate")
async def process_past_estimate(
    account_id: str,
    start_date: str | None = None,
    end_date: str | None = None,
    include_read: bool = True,
    skip_processed: bool = True,
    limit: int = 1000,
    user: UserContext = Depends(get_current_user),
):
    """How many emails a Process-past run would send to the model, before it runs.

    The dialog previously offered a free date picker and a Process button with no
    number between them, so the only way to learn that a range covered 4,000
    emails was to spend 4,000 AI calls finding out.

    ``will_process`` is deliberately not ``eligible``: the job reads
    ``LIMIT :limit`` rows, so a range wider than the limit is silently truncated
    and the tracker then reports that truncated figure as the total — which reads
    as "processed everything in the range" when it was "processed the oldest N".

    Counts what is synced LOCALLY. The job downloads the range from the provider
    first, so the real figure can be higher for a range that predates the
    initial import. That download never reaches back past 180 days (EM-T6a,
    D-EM-10). The dialog says so rather than presenting this as exact.
    """
    start_dt = _parse_iso_date(start_date, end_of_day=False)
    end_dt = _parse_iso_date(end_date, end_of_day=True)
    only_unread = not include_read
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous")

        async def _count(extra: str = "", unprocessed: bool = False) -> int:
            clause, params = _date_range_clause(
                account_id, start_dt, end_dt, only_unread, unprocessed)
            row = (await db.execute(text(
                f"SELECT COUNT(*) AS c FROM email_messages em "
                f"WHERE {clause}{extra}"
            ), params)).fetchone()
            return int(row.c) if row else 0

        in_range = await _count()
        eligible = await _count(unprocessed=skip_processed) \
            if skip_processed else in_range
        # Mail "Clean older mail" downloaded and deliberately kept away from the
        # model. It is eligible here — a deliberate, bounded, user-initiated run
        # is exactly the case the hold-back leaves room for — but the user should
        # know this range is mostly freshly-fetched history.
        held_back = await _count(
            extra=" AND em.rules_held_back_at IS NOT NULL", unprocessed=True)
    capped = max(0, min(limit, 2000))
    return {
        "in_range": in_range,
        "eligible": eligible,
        "already_processed": max(0, in_range - eligible),
        "held_back": held_back,
        "will_process": min(eligible, capped),
        "capped": eligible > capped,
        "limit": capped,
        "max_span_days": _PROCESS_PAST_MAX_SPAN_DAYS,
    }


@router.post("/rules/process-past")
async def process_past_emails(
    req: RuleProcessPastRequest,
    background: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """Run rules over PAST inbox mail within a date range (inbox-zero parity).

    Unlike /rules/run (which only touches unprocessed mail), this reprocesses
    every inbox email whose received_at falls in [start_date, end_date]. Test
    mode logs a PENDING preview; Apply mode executes the matched actions. Poll
    GET /email/rules/history for results.

    Drafting is OFF unless ``draft_replies`` is set — see the field comment on
    RuleProcessPastRequest. Filing old mail is the point; replying to it costs a
    model call per message on conversations that have usually long since ended.
    """
    start_dt = _parse_iso_date(req.start_date, end_of_day=False)
    end_dt = _parse_iso_date(req.end_date, end_of_day=True)
    _assert_span_within_cap(start_dt, end_dt)
    only_unread = not req.include_read
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
        # One run per mailbox. The job reads its rows once, so a second run over
        # the same range would classify, apply and draft each message twice. The
        # sibling jobs refuse the same way (reclassify, the cleanup sweep).
        if _PAST_JOBS.is_running(req.account_id):
            return {"scheduled": False, "already_running": True}
        # Best-effort pre-count of what's ALREADY synced locally — just a hint for
        # the caller. The job downloads the range from upstream first, so the real
        # total is recomputed there (the picker can reach past what's been synced).
        clause, params = _date_range_clause(
            req.account_id, start_dt, end_dt, only_unread, req.skip_processed)
        n = (await db.execute(text(
            f"SELECT COUNT(*) AS c FROM email_messages em "
            f"WHERE {clause}"
        ), params)).fetchone()
        count = int(n.c) if n else 0
        # Count what the skip excluded, so a run that finds nothing can say
        # "already done" instead of "no emails found in that range" — otherwise
        # the correct behaviour reads as the feature being broken.
        already_processed = 0
        if req.skip_processed:
            all_clause, all_params = _date_range_clause(
                req.account_id, start_dt, end_dt, only_unread)
            n_all = (await db.execute(text(
                f"SELECT COUNT(*) AS c FROM email_messages em "
                f"WHERE {all_clause}"
            ), all_params)).fetchone()
            already_processed = max(0, (int(n_all.c) if n_all else 0) - count)
    # Always schedule: the job first downloads [start, end] from the provider so a
    # range that predates the local sync still has mail to process, THEN counts +
    # applies. The tracker starts in the 'downloading' phase and the UI polls it
    # (there's no meaningful synchronous count to gate on before the backfill).
    token = _past_job_start(
        req.account_id, user.email or "anonymous", count, req.is_test,
        downloading=True, already_processed=already_processed)
    background.add_task(
        _process_past_emails_job, req.account_id, start_dt, end_dt,
        # `dry_run` IS `is_test`. This passed `not req.is_test` from f1a13861
        # until 2026-10-02, so an apply ran as a preview and a preview applied.
        min(req.limit, 2000), req.is_test, user.email or "anonymous",
        only_unread, token, req.draft_replies, req.skip_processed,
    )
    return {"scheduled": True, "count": count, "dry_run": req.is_test,
            "draft_replies": req.draft_replies,
            "skip_processed": req.skip_processed,
            "already_processed": already_processed}


@router.get("/rules/process-past/status")
async def process_past_status(
    account_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Live progress for the most recent 'Process past emails' run on this
    account so the UI can show an ongoing indicator + auto-refresh History.

    Returns {"status": "idle"} when no run has happened (or it belongs to a
    different user)."""
    account_id = await resolve_account_filter(
        None, account_id, user.email or "anonymous", required=True)
    job = _PAST_JOBS.get(account_id)
    if not job or job.get("owner") != (user.email or "anonymous"):
        return {"status": "idle"}
    return {k: v for k, v in job.items() if k != "owner"}


class RuleRunMessageRequest(BaseModel):
    account_id: str
    message_id: str
    is_test: bool = True  # True = dry-run preview; False = apply for real


@router.post("/rules/run-message")
async def run_rules_on_message(
    req: RuleRunMessageRequest,
    user: UserContext = Depends(get_current_user),
):
    """Run rules against a single message — the Test tab's per-row Test/Apply.

    `is_test=True` returns the matched rule + actions without touching the
    mailbox. `is_test=False` applies the matched rule's actions, logs an APPLIED
    (or SKIPPED) row to the history, and marks the message processed.
    """
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
        row = (await db.execute(text(
            """SELECT id, provider_message_id, thread_id, subject, body_text,
                      snippet, from_address, to_addresses, cc_addresses,
                      received_at
               FROM email_messages
               WHERE id = :mid AND account_id = :aid"""
        ), {"mid": req.message_id, "aid": req.account_id})).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Message not found")

        frm = row.from_address if isinstance(row.from_address, dict) \
            else json.loads(row.from_address or "{}")
        about, _ = await _load_assistant_about(db, req.account_id)
        org_domains = await resolve_org_domains(db, req.account_id)
        attach = (await _attachment_summaries(db, [row.id])).get(str(row.id), "")
        email = email_dict_from_row(
            row, await _account_self_email(db, req.account_id), about,
            extra_domains=org_domains, attachments=attach,
            self_addresses=await resolve_self_addresses(db, req.account_id))
        try:
            match = await _match_email_to_rule(
                db, req.account_id, email, message_id=str(row.id))
        except LLMUnavailable:
            # Classifier down — don't log SKIPPED or stamp the watermark (that
            # would consume the message unseen). Report it so the user retries.
            return {"matched": False, "applied": False, "rule": None,
                    "reason": "The AI classifier is temporarily unavailable — "
                              "try again in a moment.",
                    "actions": [], "unavailable": True}

        if req.is_test:
            if not match:
                return {"matched": False, "applied": False, "rule": None,
                        "reason": "No rule matched.", "actions": []}
            return {
                "matched": True, "applied": False,
                "rule": {"id": match["rule"]["id"], "name": match["rule"]["name"]},
                "reason": match["reason"],
                "actions": match["rule"]["actions"],
            }

        # Apply mode — load the provider and execute.
        if not match:
            await db.execute(text(
                """INSERT INTO email_executed_rules
                     (account_id, rule_id, rule_name, message_id,
                      provider_message_id, thread_id, subject, from_address,
                      status, automated, actions_taken, reason)
                   VALUES (:aid, NULL, NULL, :mid, :pmid, :tid, :subj, :frm,
                           'SKIPPED', true, '[]', 'No rule matched this email.')"""
            ), {"aid": req.account_id, "mid": str(row.id),
                "pmid": row.provider_message_id, "tid": row.thread_id,
                "subj": row.subject or "", "frm": frm.get("email", "")})
            return {"matched": False, "applied": False, "rule": None,
                    "reason": "No rule matched.", "actions": []}

        acc = (await db.execute(text(
            "SELECT provider, credentials_encrypted, user_id "
            "FROM email_accounts WHERE id = :id"
        ), {"id": req.account_id})).fetchone()
        if not acc:
            raise HTTPException(status_code=404, detail="Account not found")
        from acb_llm.key_store import get_key_store  # noqa: PLC0415
        store = get_key_store()
        creds = json.loads(store.decrypt(acc.credentials_encrypted))
        provider = _instantiate_provider(acc.provider, creds)
        if not await provider.authenticate():
            raise HTTPException(status_code=502, detail="Provider auth failed")

        about, forms = await _load_assistant_about(db, req.account_id)
        # Multi-rule execution (inbox-zero parity): apply EVERY matching rule.
        mr_row = (await db.execute(text(
            "SELECT multi_rule_execution FROM email_assistant_settings "
            "WHERE account_id = :aid"
        ), {"aid": req.account_id})).fetchone()
        multi_rule = bool(mr_row and getattr(mr_row, "multi_rule_execution", None))
        # Through the shared enforcement point, so a single-message re-run obeys
        # the #110 conversation invariant too (it used to skip the resolve — the
        # run-message bypass). resolve=True because this is an apply, not a test.
        try:
            matches = await classify_matches(
                db, req.account_id, row, email,
                multi_rule=multi_rule, resolve=True, provider=provider,
            )
            if not matches or not (_filing(matches) or runs_beside(match["rule"])):
                matches = [match, *matches]
        except LLMUnavailable:
            # §10.4.8 EM-T5b-2 item 6: a missing SECOND answer is the same as
            # a missing first one. Apply nothing and stamp nothing, so the
            # message stays undecided and a later run asks again (D-EM-8).
            # It used to apply the first match anyway.
            await _persist_rotated_creds(db, store, req.account_id, provider)
            return {"matched": False, "applied": False, "rule": None,
                    "reason": "The AI classifier is temporarily unavailable — "
                              "try again in a moment.",
                    "actions": [], "unavailable": True}
        # An apply (never a dry-run) with a guaranteed fallback match, so
        # log_no_match is off — this path always has something to apply.
        pin = await _apply_matches(
            db, provider, row, frm, email, matches,
            apply=True, dry_run=False, about=about, forms=forms,
            account_user=acc.user_id, account_id=req.account_id,
            log_no_match=False,
        )
        await _stamp_processed_watermark(db, row.id, provider=provider)
        await _persist_rotated_creds(db, store, req.account_id, provider)
        # Return the row's POST-apply category + folder so the caller can refresh
        # its inbox row in place — the "Uncategorized" pill in the list reruns
        # this endpoint and needs the applied label to resolve without a full
        # refetch (the actions above may also have archived/moved the message).
        fresh = (await db.execute(text(
            "SELECT categories, folder FROM email_messages WHERE id = :id"
        ), {"id": str(row.id)})).fetchone()
        primary = matches[0]
        # Task 3995: in a held conversation no rule ran, and the answer says so.
        held = primary.get("suppressed") == mark_done.HELD_SUPPRESSION
        not_run = primary.get("not_run")
        answer = {
            "matched": True, "applied": not (held or not_run),
            "rule": {"id": primary["rule"]["id"], "name": primary["rule"]["name"]},
            "reason": (mark_done.HELD_SKIP_REASON if held
                       else not_run or primary["reason"]),
            "actions": primary["rule"]["actions"],
            "applied_rules": [m["rule"]["name"] for m in matches],
            "categories": list(fresh.categories or []) if fresh else [],
            "folder": fresh.folder if fresh else None,
        }
    # After the commit, with no session open (EM-T4a-3 item 8). Never raises.
    await learn_sender_pin(pin)
    return answer


def _suppressed_reason(why: Any) -> str:
    """The History line of a match that did not run."""
    if why == mark_done.HELD_SUPPRESSION:
        return mark_done.HELD_SKIP_REASON
    if why == UNANSWERED:
        return "This rule did not run, because the AI gave no answer for it."
    return ("Suppressed: part of a conversation — the thread's status is the "
            "classification.")


async def _apply_and_log_match(
    db: Any, provider: Any, r: Any, frm: dict[str, Any], email: dict[str, str],
    match: dict[str, Any], apply: bool, about: str, forms: SignatureForms,
    account_user: str, account_id: str, *, sole_match: bool = True,
    run: RuleRun | None = None,
) -> SenderPin | None:
    """Apply one matched rule's actions (or compute a dry-run preview) and log an
    email_executed_rules row. Shared by the auto-run and process-past jobs so
    multi-rule execution behaves identically in both.

    Returns the sender pin that this match may teach, or None. The caller gives
    it to ``learn_sender_pin`` after its block commits (EM-T4a-3 item 8).

    With ``run`` there is no ``db`` (EM-T4a-3 PR 4a): the acts run with no
    session open, and the final block writes the audit row."""
    rule = match["rule"]
    pmid = run.pmid if run is not None else r.provider_message_id
    mail = run or OneBlock(db, str(r.id), pmid)
    if match.get("suppressed"):
        # Single thread classification: this rule DID match the message in
        # isolation, but the thread's classification won. Log it — History must
        # be able to answer "why wasn't this filed as a Receipt?" — and stop.
        # Guarded HERE, at the one choke point every apply path goes through,
        # so no future caller can accidentally run a suppressed match's
        # actions; the same shape as the pattern-write gate in rules._teach.
        await mail.at_end(lambda own: own.execute(text(
            """INSERT INTO email_executed_rules
                 (account_id, rule_id, rule_name, message_id,
                  provider_message_id, thread_id, subject, from_address,
                  status, automated, actions_taken, reason)
               VALUES (:aid, :rid, :rname,
                       (SELECT id FROM email_messages WHERE id = :mid),
                       :pmid, :tid, :subj, :frm,
                       'SKIPPED', true, '[]', :reason)"""
        ), {"aid": account_id, "rid": rule.get("id"),
            "rname": rule.get("name"), "mid": str(r.id),
            "pmid": pmid, "tid": r.thread_id,
            "subj": r.subject or "", "frm": frm.get("email", ""),
            "reason": _suppressed_reason(match["suppressed"])}))
        return None
    pin: SenderPin | None = None
    last: Any = None  # the end of the claim of a one-time rule, after the audit row
    action_errors: list[dict[str, str]] = []
    gone_reason: str | None = None
    # 🔴 WS-17 EM-G11c2 (§12.3.13.7, G5): a rule with `automated=false`
    # proposes and never applies on its own. It logs a PENDING row, with
    # `automated` false, and the member approves it in the History
    # (`approve_execution`). Guarded HERE, the one choke point of every
    # apply path. Fence: tests/unit/test_email_background_writes.py.
    proposal = apply and proposes_only(rule)
    if apply and not proposal:
        # Outlook RE-KEYS a message when it moves: /move returns a new id and
        # the old one 404s. `r` was fetched once, BEFORE the per-match loop, so
        # with multi_rule_execution on (it is, on the live account) the second
        # rule called Graph with the id the first rule's move had just
        # invalidated. _apply_rule_actions already persists the new id, so
        # re-reading it here is enough — and it also picks up a re-key done by
        # anything else since the row was read. A `run` reads it in `begin`.
        #
        # Live evidence: 138 rule applications in 30 days 404'd, 46 of them a
        # sibling rule acting after a successful MOVE_FOLDER in the same run.
        actions = rule["actions"]
        once = rule_once.is_once(rule)  # it claims, acts, then ends (§27.3)
        if run is None:
            mail.pmid = (await db.execute(text(
                "SELECT provider_message_id FROM email_messages WHERE id = :id"
            ), {"id": str(r.id)})).scalar() or pmid
        else:
            actions = run.actions_of(rule)
            if actions is None:
                if once:
                    await mail.at_end(partial(rule_once.done_by_stopped,
                                              rule_id=str(rule["id"]), message_id=str(r.id)))
                return None  # each action ran in the run that stopped
        held = await rule_once.claim(rule, str(r.id), job=run is not None) if once else ""
        if held is None:
            match["not_run"] = rule_once.NOT_CLAIMED
            await mail.at_end(lambda own: log_execution(own, execution_row(
                account_id, r, frm, match, pmid=mail.pmid, status="SKIPPED",
                actions=[], errors=[], reason=rule_once.NOT_CLAIMED), None))
            return None
        try:
            if run is not None:
                await run.begin(rule, execution_row(
                    account_id, r, frm, match, pmid=mail.pmid, status="FAILED",
                    actions=[], errors=[]))
            actions_taken = await _apply_rule_actions(
                db, provider, str(r.id), mail.pmid,
                actions, email, about, forms, account_user,
                account_id=account_id, errors_out=action_errors,
                rule_id=str(rule.get("id") or ""), mail=mail,
            )
        except RunWaits:
            if held:
                await rule_once.give_back(str(rule["id"]), held)
            raise
        if run is not None and run.left_out and not (actions_taken or action_errors):
            return None  # another run started its one action, and logs it
        # A row that changed NOTHING must not claim it did. APPLIED is what the
        # auto-learn gate counts as evidence and what Analytics counts as work
        # done, so logging a total failure as APPLIED both overstated the
        # assistant and let a rule that never touched the mailbox teach a
        # permanent sender pattern. Partial success stays APPLIED — the errors
        # ride along in action_errors.
        status, gone_reason = run_status(actions_taken, action_errors)
        if held:
            last = rule_once.last_step(
                str(rule["id"]), str(r.id), held,
                ran=rule_once.may_have_run(actions_taken, action_errors) or (
                    run is not None and str(rule["id"]) in run.stopped),
                left_out=run is not None and bool(run.left_out))
        # inbox-zero parity: when the AI (not a static/learned-pattern rule)
        # picks a rule, cache the sender→rule as a learned FROM pattern so future
        # mail from that sender short-circuits the LLM. Consistency-gated like
        # inbox-zero's analyze-sender-pattern: only learn once the sender has
        # CONSISTENTLY matched this one rule, so a single early
        # misclassification can't entrench itself. Best-effort.
        #
        # NEVER auto-learn a sender→rule pattern for the conversation-status rules
        # (Reply / Awaiting / FYI / Done): a person's mail flows between
        # those states per-thread, so pinning a sender to one (e.g. "accounts team
        # → always FYI") is wrong — and futile, since reply status is re-derived
        # from the full thread and overrides any learned pattern. Sender→rule only
        # makes sense for the stable cleanup categories (Newsletter/Receipt/etc.).
        sender = (frm.get("email") or "").strip()
        # `sole_match` is the multi-rule guard. With multi_rule_execution on
        # (it is, on the live account) one message legitimately matches several
        # rules, and _apply_and_log_match is called once per match IN A LOOP —
        # so the first rule's consistency check read a log that did not yet
        # contain its own siblings, and the "no other rule ever matched this
        # sender" invariant was unenforceable. Live result: Info@yourstory.com
        # was pinned to Marketing although every one of its messages matches
        # Marketing + Newsletter or Marketing + Cold Email, and the pattern then
        # short-circuits the classifier down to the single pinned rule.
        #
        # Pinning a sender only means anything when the classification was
        # unambiguous, so an ambiguous message teaches nothing.
        #
        # A rule whose every action failed taught a pattern anyway, because the
        # gate only ever asked whether a rule MATCHED. Three 404s against a
        # message Outlook had already re-keyed were three votes for pinning that
        # sender forever, off a mailbox that was never touched.
        #
        # EM-T4a-3 item 8: these checks need no database. The rest of the gate,
        # with its model call, runs after this block commits, with no session
        # open (`learning.learn_sender_pin`).
        if (status == "APPLIED"
                and sole_match and match.get("source") == "ai" and sender
                and rule.get("id")
                # A pin on a rule that only tells would ring for each mail of
                # the sender (task 6997).
                and not runs_beside(rule)
                and not _is_conversation_status_rule(rule)
                and _is_auto_learnable_rule(rule)):
            pin = SenderPin(
                account_id=account_id, sender=sender, rule=rule,
                message_id=str(r.id), thread_id=getattr(r, "thread_id", None))
    else:
        actions_taken = [a["type"] for a in rule["actions"]]
        # A dry-run preview, or the proposal of a manual rule (G5).
        status = "PENDING"
    # The id of the mail when this rule ended. With no move, it is the id that
    # the run called. After a move it is the new one, because Undo calls the
    # provider with the id of this row when we no longer hold the mail.
    row = execution_row(
        account_id, r, frm, match, pmid=mail.pmid, status=status,
        actions=actions_taken, errors=action_errors, reason=gone_reason,
        automated=not proposal)
    mark = run.marks.get(str(rule["id"])) if run is not None else None
    await mail.at_end(lambda own: log_execution(own, row, mark))
    if last:
        await mail.at_end(last)
    return pin


async def _apply_matches(
    db: Any, provider: Any, r: Any, frm: dict[str, Any], email: dict[str, str],
    matches: list[dict[str, Any]], *, apply: bool, dry_run: bool,
    about: str, forms: SignatureForms, account_user: str, account_id: str,
    log_no_match: bool = True, run: RuleRun | None = None,
) -> SenderPin | None:
    """Apply already-classified ``matches`` and log to ``email_executed_rules``
    — the match→apply tail shared by the live runner (``_run_rules_job``), the
    single-message re-run (``run_rules_on_message``), and process-past.

    Each match runs through ``_apply_and_log_match`` (``apply=False`` → dry-run
    preview only). When NOTHING matched, log one SKIPPED "No rule matched" row
    (unless ``log_no_match`` is False, e.g. the re-run always has a fallback
    match). When the run holds a cold check (``run.cold``, from
    :func:`_plan_split`), the cold-email blocker then looks.

    Deliberately does NOT stamp the processed watermark: some callers project
    Reply Zero status BETWEEN the apply and the stamp, so the watermark must stay
    last (a message is "processed" only once everything that reads it has run).
    Call ``_stamp_processed_watermark`` at the call site after that work.

    Returns the sender pin that the match may teach, or None. Give it to
    ``learn_sender_pin`` AFTER the block commits, never inside it (EM-T4a-3
    item 8). Only a sole match teaches, so there is one pin at most.

    Task 3995: in a thread that the member marked done by hand, each match is
    suppressed and the cold blocker does not run. This is the one choke point of
    the three apply paths, and Process past reaches it with no resolver.
    The hold may begin during the provider I/O of an apply (D6), so the apply
    asks again after it and puts "Done" back (``mark_done.recheck_after_io``).

    EM-T4a-3 PR 4a: the rules job gives ``run`` and no ``db``. No session is
    open here then, and ``run.end`` writes what waits. :func:`plan_run` made
    the run, so the thread was not held.
    """
    held = run is None and await mark_done.thread_is_held(
        db, account_id, r.thread_id)
    if held:
        matches = mark_done.hold_matches(matches)
    pin: SenderPin | None = None
    if matches:
        for match in matches:
            taught = await _apply_and_log_match(
                db, provider, r, frm, email, match, apply,
                about, forms, account_user, account_id,
                sole_match=sum(not runs_beside(m["rule"]) for m in matches) == 1, run=run,
            )
            pin = pin or taught
        if run is not None:
            if run.cold is not None:
                await _maybe_block_cold(run, provider, r, email)
            await run.recheck_hold(provider)
        elif apply and not dry_run and not held:
            await mark_done.recheck_after_io(
                db, provider, account_id, [r.thread_id])
        return pin
    if dry_run or not log_no_match:
        return None
    # No rule matched — log a SKIPPED row so History shows a "No match found"
    # entry, then (the rules job only) let the cold-email blocker look.
    mail = run or OneBlock(db, str(r.id), r.provider_message_id)
    await mail.at_end(lambda own: own.execute(text(
        """INSERT INTO email_executed_rules
             (account_id, rule_id, rule_name, message_id,
              provider_message_id, thread_id, subject, from_address,
              status, automated, actions_taken, reason)
           VALUES (:aid, NULL, NULL, :mid, :pmid, :tid, :subj, :frm,
                   'SKIPPED', true, '[]', 'No rule matched this email.')"""
    ), {"aid": account_id, "mid": str(r.id),
        "pmid": mail.pmid, "tid": r.thread_id,
        "subj": r.subject or "", "frm": frm.get("email", "")}))
    if run is not None and run.cold is not None:
        await _maybe_block_cold(run, provider, r, email)
        # The hold may have begun during the model call (task 3995, D6).
        await run.recheck_hold(provider)
    return None


async def _stamp_processed_watermark(
    db: Any, message_id: Any, *, provider: Any, dry_run: bool = False,
    notice: notify_flag.Flag | None = None,
) -> None:
    """Mark a message rules-processed — the guarded write every apply path shares.

    Stamps ONLY when the run could actually act (not a dry-run, and a provider
    was present). ``rules_processed_at`` is permanent — ``/rules/run`` selects
    ``rules_processed_at IS NULL`` — so stamping a message the run couldn't touch
    burns it forever. That is exactly what an expired refresh token used to do:
    one scheduler tick with a failed ``authenticate()`` marked 50 emails
    processed, applied nothing, and they were never looked at again.

    WN-5: *notice* is the answer of the notice question. The same UPDATE stores
    it. With None the statement is the one of before.
    """
    if dry_run or provider is None:
        return
    if notice is not None:
        await db.execute(text(
            "UPDATE email_messages SET rules_processed_at = now(), "
            "rules_held_back_at = NULL, notify_answer = :notify_answer, "
            "notify_reason = :notify_reason, notify_asked_at = now() WHERE id = :id"
        ), {"id": str(message_id), "notify_answer": notice.answer,
            "notify_reason": notice.reason})
        return
    await db.execute(text(
        "UPDATE email_messages SET rules_processed_at = now(), "
        "rules_held_back_at = NULL WHERE id = :id"
    ), {"id": str(message_id)})


async def _project_thread_status_for_backfill(
    provider: Any, account_id: str,
    latest_by_thread: dict[str, tuple[Any, list[dict[str, Any]]]],
) -> None:
    """Record Reply Zero status + collapse labels for threads a backfill touched.

    The backfill applied per-message labels but never wrote a thread status or
    cleared the superseded conversation labels, so a thread it walked could end
    up carrying Reply AND Awaiting AND Done while Reply Zero showed nothing for
    it at all — the status row and the labels being two views of one decision,
    with only the second written.

    Two deliberate restraints:

    * **Only threads whose newest message was actually in range.** If newer mail
      exists outside the date window, the newest message we saw is NOT the
      thread's newest, and projecting from it would move the thread backwards.
      Those are left for the periodic classifier, which always reads the true
      latest message.
    * **No AI.** This projects the rule the engine already matched
      (``project_reply_status_from_matches`` picks the highest-priority
      conversation rule deterministically). Re-determining each thread from its
      full text would be one model call per thread across a whole mailbox, on
      conversations that are usually long finished. The periodic classifier
      spends that budget where it pays — threads still sitting in the inbox.

    EM-T4a-0 (``email_app_master_plan.md`` §10.4.6): the stale read is one
    ``_tenant_session()`` block with the ambient tenant, and each thread is a
    block of its own, where the per-thread commit was. The handler wraps each
    thread's block, so a failed thread rolls back only its own writes.
    """
    from gateway.routes.email.automation.replyzero import (  # noqa: PLC0415
        conversation_match_proposes,
        project_and_reconcile,
    )
    tids = list(latest_by_thread)
    # Threads with mail newer than what this run saw — skip them.
    async with _tenant_session() as db:
        stale = {
            str(row.thread_id)
            for row in (await db.execute(text(
                """SELECT em.thread_id, MAX(em.received_at) AS newest
                     FROM email_messages em
                    WHERE em.account_id = :aid AND em.thread_id = ANY(:tids)
                    GROUP BY em.thread_id"""
            ), {"aid": account_id, "tids": tids})).fetchall()
            if (seen := latest_by_thread.get(str(row.thread_id)))
            and getattr(seen[0], "received_at", None) is not None
            and row.newest is not None
            and row.newest > seen[0].received_at
        }
    for tid, (row, matches) in latest_by_thread.items():
        if tid in stale:
            continue
        try:
            async with _tenant_session() as db:
                # EM-G11c2 (G5): a manual conversation rule proposes. Task
                # 3995: with the flag on, the status row is the last write.
                await project_and_reconcile(
                    db, provider, account_id, row, matches,
                    labels=not conversation_match_proposes(matches))
        except Exception as exc:  # noqa: BLE001 — one thread must not abort the rest
            _log.warning("email.past_project_status_failed",
                         account_id=account_id, thread_id=tid,
                         error=str(exc)[:160])


async def _download_past_range(
    account_id: str, start: datetime | None, job_token: int | None = None,
) -> str | None:
    """The deep download before a Process past run. Returns why it failed.

    A raised error stays best-effort: it is logged, and the apply runs over
    the mail that IS present locally (``None``). A busy result or an
    ``error`` result returns its reason, and the job ends as an error with it
    (EM-T4f fix round 2). Before, the job said "done" over a range that the
    download never fetched.
    """
    try:
        from email_ingestion.scheduler import (  # noqa: PLC0415
            _sync_account,
            download_failure,
        )
        # Waits for a sync of this mailbox that runs now, with no session
        # open, then runs (EM-T4f part 2).
        res = await _sync_account(account_id, deep=True, since=start)
    except Exception as e:  # noqa: BLE001 — never abort the apply on a backfill error
        _log.warning("email.process_past_sync_failed",
                     account_id=account_id, error=str(e)[:200])
        return None
    failure = download_failure(res)
    if failure:
        _log.warning("email.process_past_sync_failed",
                     account_id=account_id, error=failure)
    # Task 5395: a mail that the database refused is skipped, and the run
    # goes on. The polled progress row says how many.
    skipped = res.get("mails_skipped") if isinstance(res, dict) else None
    if isinstance(skipped, int) and not isinstance(skipped, bool) and skipped:
        job = _PAST_JOBS.guarded(account_id, job_token)
        if job:
            job["mails_skipped"] = skipped
    return failure


def _download_cause(failure: str) -> str:
    """The member sentence for a failed download (``download_failure``).

    A refused sign-in comes back from the sync as a failed download. The one
    classifier of a sign-in failure reads it, as the reconnect banner does.
    """
    from email_ingestion.auth_failure import is_auth_failure
    from email_ingestion.scheduler import DOWNLOAD_BUSY_ERROR

    if failure == DOWNLOAD_BUSY_ERROR:
        return PAST_CAUSE_BUSY
    return PAST_CAUSE_SIGN_IN if is_auth_failure(failure) else PAST_CAUSE_DOWNLOAD


@automation_job  # EM-T4b: the cap and the daily budget bind its model calls
async def _process_past_emails_job(
    account_id: str, start: datetime | None, end: datetime | None,
    limit: int, dry_run: bool, user_email: str, only_unread: bool = False,
    job_token: int | None = None, draft_replies: bool = False,
    skip_processed: bool = True,
) -> None:
    """Background worker: process PAST inbox mail in a date range (inbox-zero
    'Process past emails'), oldest email first so rules/learning build up
    chronologically.

    By default this touches only mail the rules have never run over. The date
    picker is a range rather than a cursor, so re-running it — or widening it —
    otherwise re-covers everything already done, at one classification call per
    message, to rewrite labels those messages already carry. Pass
    ``skip_processed=False`` to deliberately re-apply after changing a rule.

    Updates the in-memory progress tracker (_PAST_JOBS) per email so the UI's
    'Processing N of M…' indicator advances live and History can auto-refresh.

    EM-T4a-0 (``email_app_master_plan.md`` §10.4.6): the process-past route
    starts this as a BackgroundTask, which runs inside the tenant scope of its
    request. The job runs in phases, and each phase is its own
    ``_tenant_session()`` block with that ambient tenant. No block calls
    ``commit()``. Phase 0 reads, and it ends where the commit before the
    provider call was. The provider authenticates with no session open. Each
    row is one block, where the per-row commit was. The thread projection
    opens its own blocks. With no tenant bound, phase 0 raises
    ``TenantUnbound``, and the handler records it on the progress row."""
    # Download the requested range from the provider BEFORE applying. The date
    # picker can reach back past what's been synced locally; without this the
    # range query below is simply empty and the feature no-ops ("No emails found
    # in that range."). A deep sync from the `start` floor backfills it; the apply
    # itself stays bounded to [start, end] via _date_range_clause.
    failure = await _download_past_range(account_id, start, job_token)
    if failure:
        _past_job_finish(account_id, token=job_token, error=failure,
                         cause=_download_cause(failure))
        return
    # The ``finally`` below reads these two. A 401 in the apply loop refreshes
    # the token (EM-T4c), and the new tokens live in the provider only.
    provider: Any = None
    store: Any = None
    # The first block is INSIDE the try: if the pool is exhausted or Postgres
    # blips, the exception used to escape the BackgroundTask entirely, leaving
    # the tracker stuck on {"status": "running"} forever. The UI then polls
    # every 1.5s for the rest of the session behind a banner whose dismiss
    # button is hidden precisely because it thinks a run is in flight.
    try:
        # Phase 0: every read the loop needs.
        async with _tenant_session() as db:
            clause, params = _date_range_clause(
                account_id, start, end, only_unread, skip_processed)
            params["limit"] = limit
            rows = (await db.execute(text(
                f"""SELECT em.id, em.provider_message_id, em.thread_id, em.subject,
                           em.body_text, em.snippet, em.from_address,
                           em.to_addresses, em.cc_addresses, em.received_at
                    FROM email_messages em
                    WHERE {clause}
                    ORDER BY em.received_at ASC LIMIT :limit"""
            ), params)).fetchall()
            # The backfill may have pulled in mail the pre-schedule count
            # didn't see — record the real total and switch the tracker to
            # per-email progress.
            done_before = 0
            if skip_processed:
                seen_clause, seen_params = _date_range_clause(
                    account_id, start, end, only_unread)
                seen_clause += " AND em.rules_processed_at IS NOT NULL"
                seen = (await db.execute(text(
                    f"SELECT COUNT(*) AS c FROM email_messages em "
                    f"WHERE {seen_clause}"
                ), seen_params)).fetchone()
                done_before = int(seen.c) if seen else 0
            _past_job_begin_processing(account_id, token=job_token,
                                       total=len(rows),
                                       already_processed=done_before)
            if not rows:
                # Not an error, and not "no emails found": when done_before > 0
                # the range was simply already covered. The tracker carries
                # the number so the UI can say which of the two it was.
                _past_job_finish(account_id, token=job_token)
                return

            about, forms = await _load_assistant_about(db, account_id)
            owner_row = (await db.execute(text(
                "SELECT user_id, email_address FROM email_accounts WHERE id = :aid"
            ), {"aid": account_id})).fetchone()
            account_user = owner_row.user_id if owner_row else (user_email or "")
            self_email = (owner_row.email_address or "") if owner_row else ""
            mr_row = (await db.execute(text(
                "SELECT multi_rule_execution FROM email_assistant_settings "
                "WHERE account_id = :aid"
            ), {"aid": account_id})).fetchone()
            multi_rule = bool(
                mr_row and getattr(mr_row, "multi_rule_execution", None))
            org_domains = await resolve_org_domains(db, account_id)
            selves = await resolve_self_addresses(db, account_id)
            attach = await _attachment_summaries(db, [r.id for r in rows])
            acc = None
            if not dry_run:
                acc = (await db.execute(text(
                    "SELECT provider, credentials_encrypted FROM email_accounts "
                    "WHERE id = :id"
                ), {"id": account_id})).fetchone()

        # The provider authenticates with NO session open — a session parked
        # `idle in transaction` across a provider call is what queues a
        # migration's ALTER TABLE behind it (2026-08-06).
        if acc:
            from acb_llm.key_store import get_key_store
            store = get_key_store()
            creds = json.loads(store.decrypt(acc.credentials_encrypted))
            provider = _instantiate_provider(acc.provider, creds)
            if not await provider.authenticate():
                # No sign-in, so nothing can be applied. Stop before the first
                # model call: no History row, no thread status, no stamp. The
                # run ends as an error, never as "done" (EM-S11).
                _past_job_finish(account_id, token=job_token,
                                 error="Provider sign-in failed.",
                                 cause=PAST_CAUSE_SIGN_IN)
                return

        # How many messages had a drafting action suppressed — surfaced on the
        # job tracker so the UI can say what was skipped rather than let the run
        # look like the rules ran in full.
        drafts_skipped = 0
        # Newest in-range message per thread + what it matched, for the Reply
        # Zero projection after the loop. This job cannot project inline the way
        # the live runner does: the live runner reads newest-first and takes the
        # first message per thread, while this one reads OLDEST-first, so
        # projecting inline would let a thread's oldest message decide its
        # status — the exact thing the live runner's ordering exists to prevent.
        latest_by_thread: dict[str, tuple[Any, list[dict[str, Any]]]] = {}

        for r in rows:
            frm = r.from_address if isinstance(r.from_address, dict) \
                else json.loads(r.from_address or "{}")
            email = email_dict_from_row(
                r, self_email, about, extra_domains=org_domains,
                attachments=attach.get(str(r.id), ""), self_addresses=selves)
            # One block per row. It lands where the per-row commit used to
            # land. EM-T4a-4 owns the model and provider I/O inside it.
            async with _tenant_session() as db:
                try:
                    if multi_rule:
                        matches = await _match_email_to_rules_multi(
                            db, account_id, email, message_id=str(r.id))
                    else:
                        # A run over past mail never tells (RE-5).
                        m = await _match_email_to_rule(
                            db, account_id, email, message_id=str(r.id),
                            tells=False)
                        matches = [m] if m else []
                except LLMUnavailable as exc:
                    # Classifier down — don't stamp the watermark on mail it
                    # never evaluated (see _run_rules_job). The backfill can
                    # be re-run; the message stays rules_processed_at IS NULL
                    # and is picked up again.
                    _log.warning("email.process_past_classify_unavailable_skip",
                                 account_id=account_id, message_id=str(r.id),
                                 error=str(exc)[:160])
                    continue
                apply = (not dry_run) and provider is not None
                # Strip drafting unless the run explicitly asked for it, so a
                # 90-day backfill files old mail without spending a drafting
                # call per message on threads that ended months ago. Strip
                # "Tell me on WhatsApp" always (RE-5). Done as a pre-pass so
                # the apply loop itself is the shared _apply_matches.
                if matches:
                    matches, skipped_now = _backfill_matches(matches, draft_replies)
                    drafts_skipped += skipped_now
                pin = await _apply_matches(
                    db, provider, r, frm, email, matches,
                    apply=apply, dry_run=dry_run, about=about,
                    forms=forms, account_user=account_user,
                    account_id=account_id,
                )
                await _stamp_processed_watermark(
                    db, r.id, provider=provider, dry_run=dry_run)
            # After the commit, and before the next row reads the patterns
            # (EM-T4a-3 item 8). Never raises.
            await learn_sender_pin(pin)
            # Remember the NEWEST in-range message per thread and what it
            # matched. Rows are oldest-first (deliberately, so learning builds
            # chronologically), so the last write per thread is its newest.
            if r.thread_id:
                latest_by_thread[r.thread_id] = (r, matches)
            _past_job_tick(
                account_id,
                token=job_token,
                applied=1 if matches else 0,
                skipped=0 if matches else 1,
            )

        if not dry_run and latest_by_thread:
            await _project_thread_status_for_backfill(
                provider, account_id, latest_by_thread)

        _past_job_finish(account_id, token=job_token,
                         drafts_skipped=drafts_skipped)
    except Exception as e:  # noqa: BLE001 — record failure for the UI, don't crash the worker
        _log.warning("email.process_past_failed", account_id=account_id, error=str(e)[:200])
        _past_job_finish(account_id, token=job_token, error=str(e))
    finally:
        # Keep the tokens that a refresh in the loop rotated (EM-T4c fix
        # round 2), on success and on failure alike. A short block of its
        # own, after the last provider call, and it never raises.
        if (provider is not None and store is not None
                and provider.credentials_dirty()):
            try:
                async with _tenant_session() as db:
                    await _persist_rotated_creds(db, store, account_id, provider)
            except Exception as exc:
                _log.warning("email.process_past_creds_keep_failed",
                             account_id=account_id, error=type(exc).__name__)


def _classify_unavailable(account_id: str, r: Any, exc: Exception) -> None:
    """Log a row of the rules job that the classifier could not decide.

    The classifier was down — this is NOT "no rule matched". The row gets no
    apply and no stamp, so the next cycle retries it, instead of burning it
    as processed forever (D-EM-8)."""
    _log.warning("email.classify_unavailable_skip",
                 account_id=account_id, message_id=str(r.id),
                 error=str(exc)[:160])



async def _project_and_stamp(
    db: Any, provider: Any, account_id: str, r: Any,
    matches: list[dict[str, Any]], *, dry_run: bool, projected_threads: set[str],
    notice: notify_flag.Flag | None = None,
) -> LabelStep | None:
    """The tail of the last block of a mail in :func:`_run_rules_job`: the
    Reply Zero projection of the thread, then the watermark stamp. It makes no
    provider call. Returns the label step of the thread, for
    ``label_settle.settle_step`` after the commit (EM-T4a-3 PR 5)."""
    step: LabelStep | None = None
    # Task 3995 (§6.6 "The locks"): with the flag on, the
    # status row is the last write of the block, so the stamp
    # goes first. One commit holds both, so the order inside
    # the block changes nothing that a reader sees.
    status_last = mark_done.mark_done_on()
    if status_last:
        await _stamp_processed_watermark(
            db, r.id, provider=provider, dry_run=dry_run, **_notice_kw(notice))
    # Reply Zero: project this thread's status from the matched
    # rule (latest message per thread only). Read-only of the
    # mailbox — runs even when the provider failed to
    # authenticate.
    if not dry_run and r.thread_id \
            and r.thread_id not in projected_threads:
        projected_threads.add(r.thread_id)
        # The savepoint keeps a failed projection from aborting
        # the row block, so the watermark stamp below still
        # lands.
        try:
            from gateway.routes.email.automation.replyzero import (  # noqa: PLC0415
                project_for_labels,
            )
            async with _savepoint(db):
                # The step collapses the thread to that one
                # conversation label, clearing any stale Reply /
                # Awaiting / FYI / Follow-up left on earlier
                # messages (inbox-zero mutually-exclusive labels).
                step = await project_for_labels(
                    db, account_id, r, matches, labels=provider is not None)
        except Exception as exc:  # noqa: BLE001
            _log.warning("email.project_reply_status_failed",
                         account_id=account_id,
                         error=str(exc)[:160])
    # Stamp the watermark LAST — after Reply Zero projection —
    # and only when the run could actually act (guarded inside
    # the helper).
    if not status_last:
        await _stamp_processed_watermark(
            db, r.id, provider=provider, dry_run=dry_run, **_notice_kw(notice))
    return step


def _notice_kw(notice: notify_flag.Flag | None) -> dict[str, Any]:
    """The keyword of a notice answer for the stamp. With none, the call keeps
    its old arguments (WN-5)."""
    return {} if notice is None else {"notice": notice}


def _acting(matches: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """The matches whose rule acts in a live run. A suppressed match and a rule
    that proposes only write a History row."""
    return [m for m in matches or [] if not m.get("suppressed")
            and not proposes_only(m["rule"])]


def _filing(matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The matches that are not of a rule that only tells (task 6997)."""
    return [m for m in matches if not tells_only(m["rule"])]


async def _plan_split(
    db: Any, provider: Any, account_id: str, r: Any, email: dict[str, str],
    matches: list[dict[str, Any]], *, apply: bool, cold_blocker: str | None,
) -> RuleRun | None:
    """The run of this mail with no session open, or None when nothing acts on
    it: a preview, a proposal, a suppressed match, a held thread or no provider.
    The caller then keeps its one block (EM-T4a-3 PR 4a).

    A mail that no rule matched gets a run only when the cold check must ask
    about its sender (PR 5, item 9). *cold_blocker* is None when that check
    must not run."""
    acting = _acting(matches) if apply else []
    # A rule that only tells the member files no mail, so the check still runs.
    cold_on = apply and not _filing(matches) and (cold_blocker or "OFF") != "OFF"
    if not (acting or cold_on) or await mark_done.thread_is_held(
            db, account_id, r.thread_id):
        return None
    cold = await read_cold_check(
        db, account_id, str(r.id), email, cold_blocker) if cold_on else None
    if not acting and cold is None:
        return None
    run = await plan_run(db, provider, account_id, r, acting)
    run.cold = cold
    return run


async def _write_in_block(
    db: Any, provider: Any, r: Any, frm: dict[str, Any], email: dict[str, str],
    matches: list[dict[str, Any]], opts: dict[str, Any],
    projected_threads: set[str], mail: notify_flag.MailNotify | None = None,
) -> tuple[SenderPin | None, LabelStep | None]:
    """A mail of the rules job on which nothing acts: its log, its projection
    and its stamp, in one block. ``_apply_matches`` gets no provider, so nothing
    here can call one inside the block (PR 5). A live run that holds a rule that
    acts is here only for a held thread, so that rule is suppressed for sure."""
    logged = mark_done.hold_matches(matches) \
        if opts["apply"] and _acting(matches) else matches
    pin = await _apply_matches(db, None, r, frm, email, logged, **opts)
    return pin, await _project_and_stamp(
        db, provider, opts["account_id"], r, matches,
        dry_run=opts["dry_run"], projected_threads=projected_threads,
        **_notice_kw(notify_flag.stamp_of(mail)))


async def _apply_split(
    run: RuleRun | None, moved: list[MovedOut], mailbox: Mailbox, r: Any,
    frm: dict[str, Any], email: dict[str, str], matches: list[dict[str, Any]],
    opts: dict[str, Any], projected_threads: set[str],
    mail: notify_flag.MailNotify | None = None,
) -> tuple[SenderPin | None, LabelStep | None]:
    """One mail of the rules job after its plan block (EM-T4a-3 PR 4a): the
    acts with no session open, then ONE final block. The audit rows, the
    projection and the stamp commit together. A final block that gets no
    connection twice passes its error up: the job ends, the mail has no stamp,
    and the next cycle takes it.

    First, the mails *moved* come back to the inbox (PR 5, item 10). *run* is
    None when they are all that there is to do before the final block.

    A mail that ends here with no projection still counts as the newest one of
    its thread. An older mail must not write the thread status in its place."""
    if run is not None and run.taken:
        projected_threads.add(r.thread_id)
        return None, None
    if moved:
        from gateway.routes.email.automation.replyzero import restore_moved_out

        back = await restore_moved_out(mailbox, r.thread_id, moved)
        if run is not None and str(r.id) in back:
            run.restored(back[str(r.id)])
    if run is None:
        return await own_block(partial(
            _write_in_block, provider=mailbox.provider, r=r, frm=frm,
            email=email, matches=matches, opts=opts,
            projected_threads=projected_threads, mail=mail))
    try:
        pin = await _apply_matches(
            None, mailbox.provider, r, frm, email, matches, run=run, **opts)
    except RunWaits as exc:
        projected_threads.add(r.thread_id)
        _log.warning("email.rule_run_waits", account_id=run.account_id,
                     message_id=run.message_id, reason=str(exc))
        await run.wait(mailbox.provider)
        return None, None
    await mailbox.keep()

    async def _end(db: Any) -> LabelStep | None:
        await run.end(db)
        return await _project_and_stamp(
            db, mailbox.provider, run.account_id, r, matches,
            dry_run=False, projected_threads=projected_threads,
            **_notice_kw(notify_flag.stamp_of(mail, run)))

    step = await own_block(_end)
    if run.hold_unread:
        # The final block set the local labels. The mail server hears it here.
        await run.recheck_hold(mailbox.provider)
    return pin, step


async def _rules_job_mailbox(account_id: str, acc: Any) -> Mailbox | None:
    """The signed-in provider of the rules job, or None with no account row or
    a refused sign-in. It signs in here with no session open, and a rotated
    token is stored at once.

    WS-17 EM-T4a-2 PR-B2 moved this out of ``_run_rules_job`` unchanged, so
    Block S fits under the ``C901`` cap of 15."""
    if not acc:
        return None
    from acb_llm.key_store import get_key_store
    store = get_key_store()
    creds = json.loads(store.decrypt(acc.credentials_encrypted))
    mailbox = Mailbox(
        account_id, _instantiate_provider(acc.provider, creds), store)
    try:
        authed = await mailbox.sign_in()
    except ProviderSignInUnchecked:  # task 4211: no answer, as before
        authed = False
    return mailbox if authed else None


#: The caller name of the automatic run (`scheduler_hooks.auto_run_rules_for_account`).
_SCHEDULER = "scheduler"

#: The AUTOMATIC run touches new mail only (owner decision (d), 2026-10-02):
#: mail received at or after the creation of the first enabled rule of the
#: mailbox. Older synced mail changes only through "Process past emails",
#: which the member starts. With no enabled rule, the bound is NULL and the
#: run selects nothing (the hook already returns early then). The manual run
#: and Process past keep no bound.
#:
#: WS-17 HIST-2 (D-EM-74): it skips history too, through the one predicate
#: ``import_window.history_sql``. The floor is not enough, because a rule can
#: be older than ``history_before``.
_NEW_MAIL_ONLY = f"""
       AND em.received_at >= {NEW_MAIL_FLOOR_SQL}
       AND NOT {history_sql("em")}"""


@automation_job  # EM-T4b: the cap and the daily budget bind its model calls
async def _run_rules_job(
    account_id: str, limit: int, dry_run: bool, user_email: str
) -> None:
    """Background worker: match UNPROCESSED inbox mail to rules and log/apply.

    Live runs (dry_run=False) apply every matched rule's actions and mark the
    message processed; no-match mail is logged SKIPPED so the History feed shows
    a "No match found" entry (inbox-zero parity). Dry runs only log a PENDING
    preview and never touch the mailbox.

    EM-T1b-2 (``email_app_master_plan.md`` §10.4.2): the job runs in phases,
    and each phase is its own ``_tenant_session()`` with the ambient tenant.
    The sync loop binds it for the auto-run hook, and the request binds it for
    the BackgroundTask. No phase calls ``commit()``: a commit part way ends
    ``SET LOCAL``, and each statement after it runs with no tenant. With no
    tenant bound, the first block raises ``TenantUnbound`` before it opens a
    session, and the broad handler logs it.
    """
    try:
        # Lazy, as the projection import in Block W: replyzero owns the status ask.
        from gateway.routes.email.automation import replyzero as rz

        # Phase 0: every read the loop needs.
        # The floor is one of two fixed texts, never a value from a request.
        new_mail_only = _NEW_MAIL_ONLY if user_email == _SCHEDULER else ""
        async with _tenant_session() as db:
            rows = (await db.execute(text(
                f"""SELECT em.id, em.provider_message_id, em.thread_id, em.subject,
                          em.body_text, em.snippet, em.from_address,
                          em.to_addresses, em.cc_addresses, em.received_at
                   FROM email_messages em
                   WHERE em.account_id = :aid AND LOWER(em.folder) = 'inbox'
                     AND em.rules_processed_at IS NULL
                     AND em.rules_held_back_at IS NULL{new_mail_only}
                   ORDER BY em.received_at DESC LIMIT :limit"""
            ), {"aid": account_id, "limit": limit})).fetchall()
            if not rows:
                return

            about, forms = await _load_assistant_about(db, account_id)
            owner_row = (await db.execute(text(
                "SELECT user_id, email_address FROM email_accounts WHERE id = :aid"
            ), {"aid": account_id})).fetchone()
            account_user = owner_row.user_id if owner_row else (user_email or "")
            self_email = (owner_row.email_address or "") if owner_row else ""
            cold_blocker = "OFF"
            multi_rule = False
            cb_row = (await db.execute(text(
                "SELECT cold_email_blocker, multi_rule_execution, org_domains "
                "FROM email_assistant_settings WHERE account_id = :aid"
            ), {"aid": account_id})).fetchone()
            if cb_row and cb_row.cold_email_blocker:
                cold_blocker = cb_row.cold_email_blocker
            if cb_row and getattr(cb_row, "multi_rule_execution", None):
                multi_rule = bool(cb_row.multi_rule_execution)
            # Configured extra "your organisation" domains → direction-aware
            # classification (outbound/internal mail isn't a received category).
            # Via resolve_org_domains, like every other caller: reading the
            # column raw skipped normalize_domain, so a user who typed
            # "ops@acme.com" or "https://acme.com" got their org recognised on
            # the test/process-past paths and NOT on this one — the path that
            # actually processes new mail.
            org_domains = await resolve_org_domains(db, account_id)
            # Each mailbox of the member is "self" (D-EM-27): its mail is not
            # external, and the cold check never flags it.
            selves = await resolve_self_addresses(db, account_id)
            acc = None
            if not dry_run:
                acc = (await db.execute(text(
                    "SELECT provider, credentials_encrypted FROM email_accounts "
                    "WHERE id = :id"
                ), {"id": account_id})).fetchone()
            attach = await _attachment_summaries(db, [r.id for r in rows])

        # The provider authenticates with NO session open.
        mailbox = await _rules_job_mailbox(account_id, acc)
        provider = mailbox.provider if mailbox else None
        # WN-5: None while `email.notify` is off, in each manual run and for a
        # shared mailbox. Each `notify_flag` step below then does nothing.
        notices = await notify_flag.start_job(
            auto=user_email == _SCHEDULER and not dry_run,
            account_id=account_id, owner=account_user, provider=provider)

        # Reply Zero (unified): project each thread's reply status from the rule
        # the engine matched. Rows are newest-first, so the first message seen per
        # thread is the latest — project only that one (older ones must not clobber
        # a newer status).
        projected_threads: set[str] = set()
        # The thread status that this run asked, for each thread (WS-17,
        # 2026-10-09). The ask reads the WHOLE thread, so each new row of one
        # thread in one run gets the same answer. Before this, a thread with
        # five new rows cost five status asks in one run. `on` never reaches
        # this map: each row asks, as before, so the decide path does not
        # change (EM-T4a-2 PR-B3).
        asked_status: dict[str, Any] = {}

        for r in rows:
            frm = r.from_address if isinstance(r.from_address, dict) \
                else json.loads(r.from_address or "{}")
            # extra_domains is a KEYWORD arg — passing it positionally lands it in
            # self_name and silently drops the configured org domains.
            email = email_dict_from_row(
                r, self_email, about, extra_domains=org_domains,
                attachments=attach.get(str(r.id), ""), self_addresses=selves)
            # Match + conversation-resolve, through the ONE shared split form
            # of engine.classify_matches (EM-T4a-2 PR-B1, §10.4.6). Block R
            # reads, the rule-match ask runs with NO block open, and Block W
            # writes. resolve is live-runs-only — the dry-run preview stays
            # per-message and spends no thread-status model call.
            try:
                async with _tenant_session() as db:
                    plan = await read_classification(
                        db, account_id, r, email,
                        multi_rule=multi_rule, resolve=not dry_run)
                    mail = await notify_flag.plan(notices, db, r, email)
                    # Fail closed: this raises when a reader swallowed a failed statement.
                    await db.execute(text("SELECT 1"))
                # PR-B3: in `on`, the status-first ask runs with NO block
                # open, before the rule match. "Undecided" raises here.
                # WN-5: the notice question rides on the first ask that runs.
                status = await rz.ask_status_first(
                    notify_flag.on_status_first(mail, plan.first))
                # EM-T16 PR-B: when the status decides the thread, the rule
                # match is not asked. The APPLIED line of the status rule is
                # its History, and the skip writes no line of its own.
                skipped = rz.skip_rule_match(
                    plan.first, status, account_id=account_id, job="runner")
                # Multi-rule applies every match; otherwise the single best.
                asked = [] if skipped else await ask_rule_match(
                    notify_flag.on_match(mail, plan.match))
                # Task 6997: a rule that only tells the member runs beside the
                # rule that wins, and beside the status of a conversation.
                told = await ask_tells(plan.tells, filed=skipped or bool(asked))
                # Block S (EM-T4a-2 PR-B2): only when the job asks the
                # thread status. The ask runs with NO block open after it.
                if rz.status_ask_needed(plan, r, asked):
                    memo = asked_status if plan.first is None else {}
                    status = memo.get(r.thread_id, rz.NOT_ASKED)
                    if status is rz.NOT_ASKED:
                        async with _tenant_session() as db:
                            seen = await rz.read_job_status(
                                db, account_id, r,
                                move_keys=rz.status_move_keys(plan))
                            # Fail closed, as at the end of Block R.
                            await db.execute(text("SELECT 1"))
                        status = await rz.ask_job_status(
                            notify_flag.on_status(mail, seen))
                        memo[r.thread_id] = status
                await notify_flag.ask_alone(mail)
                # Block W: ONE block, where the per-row commit used to land.
                # With no rule that acts, the log, the projection and the
                # stamp commit together. A rule that acts makes it the plan
                # block, and `_apply_split` does the rest (EM-T4a-3 PR 4a).
                # No provider and no model call runs in it (PR 5).
                async with _tenant_session() as db:
                    # The resolver re-evaluates the whole thread so a
                    # conversation keeps its ONE status (#110), even when the
                    # message matched no rule.
                    # With no provider it moves no mail here, and
                    # `_apply_split` does that after the block (PR 5).
                    matches = await resolve_classification(
                        db, account_id, r, plan, asked, status=status)
                    moved = await rz.read_moved_out(
                        db, provider, account_id, r.thread_id, matches)
                    matches = [*matches, *told]
                    apply = (not dry_run) and provider is not None
                    # A skip has no per-message match, so it logs no "No
                    # rule matched" line and never runs the cold blocker
                    # (D2, also when `_determined_matches` raised).
                    opts = {"apply": apply, "dry_run": dry_run, "about": about,
                            "forms": forms, "account_user": account_user,
                            "account_id": account_id,
                            "log_no_match": not skipped}
                    run = await _plan_split(
                        db, provider, account_id, r, email, matches, apply=apply,
                        cold_blocker=None if skipped else cold_blocker)
                    split = run is not None or bool(moved)
                    if not split:
                        pin, step = await _write_in_block(
                            db, provider, r, frm, email, matches, opts,
                            projected_threads, mail)
                if split:
                    pin, step = await _apply_split(
                        run, moved, mailbox, r, frm, email, matches, opts,
                        projected_threads, mail)
                # The labels of the thread, with no session open. Never raises.
                await settle_step(mailbox, step)
                # After the last block commits, and before the next row reads
                # the patterns (EM-T4a-3 item 8). Never raises.
                await learn_sender_pin(pin)
            except LLMUnavailable as exc:
                # From Block R, from the ask, or from the resolver at the head
                # of Block W, before any write. The block rolls back, so the
                # row is neither applied nor stamped (D-EM-8).
                _classify_unavailable(account_id, r, exc)
            finally:
                if mailbox is not None:
                    await mailbox.keep()  # a token that a 401 refreshed

        if not dry_run and provider is None:
            _log.warning("email.run_rules_no_provider", account_id=account_id,
                         messages=len(rows),
                         reason="provider auth failed — nothing applied, "
                                "mail left unprocessed for the next run")
    except Exception as exc:  # noqa: BLE001
        _log.warning("email.run_rules_failed", account_id=account_id,
                     error=str(exc)[:200])


