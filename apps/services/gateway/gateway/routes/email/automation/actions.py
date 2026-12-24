"""Automation · actions — executing a matched rule's actions on the mailbox.

The single label writer (``apply_label`` / ``remove_label`` — provider FIRST,
then the local mirror), the Fix correction that reuses it, and the rule-action
dispatcher ``_apply_rule_actions`` with its helpers (sensitive-content guard,
action attachments, ``{{...}}`` template fill). Moved out of ``runner.py``
(2.3 split): these are the mailbox-mutating MECHANICS, distinct from the jobs
and HTTP routes that decide when to run them.

``runner`` re-exports every name here, so lazy importers (the cleaner's sweep,
senders, rules) and tests keep addressing the runner seam.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import partial
from typing import Any

from email_ingestion.llm_cap import LLMBudgetExhausted, llm_slot
from email_ingestion.providers.base import trash_checked
from gateway import outbound_guard
from gateway.routes.email.automation.assistant import EMAIL_TASK_TIERS
from gateway.routes.email.automation.drafting import (
    _NO_FORMS,
    _agent_draft_reply,
    _build_reply_context,
    _fetch_reply_memories,
    _fetch_sender_reply_examples,
    _fetch_thread_context,
    _is_no_draft,
    _record_rule_draft,
    _resolve_existing_thread_draft,
    _signed_draft,
    _upsert_local_draft,
)
from gateway.routes.email.automation.identity import (
    draft_skip_in_pair,
    resolve_self,
)
from gateway.routes.email.automation.rule_run import (
    NO_DATABASE,
    NOT_REPEATED,
    RUN_NOT_ENDED,
    NotOpened,
    OneBlock,
    RuleRun,
    RunWaits,
    no_connection,
    open_twice,
)
from gateway.routes.email.core import (
    RESERVED_INDICATORS,
    _attachment_summaries,
    _log,
    _persist_rotated_creds,
    _provider_for_message,
    _savepoint,
    _tenant_session,
)
from gateway.routes.email.provider_errors import MESSAGE_GONE_DETAIL, is_message_gone
from gateway.routes.email.signature import SignatureForms
from sqlalchemy import text


async def apply_label(
    db: Any, provider: Any, message_id: str, provider_msg_id: str, label: str,
) -> None:
    """THE way a category label gets onto a message. One writer, two surfaces.

    Writes the provider FIRST, then mirrors into ``email_messages.categories``
    so the viewer shows the chip immediately instead of waiting for the next
    upstream sync. Both halves matter:

    * local-only would be erased on the next re-sync, because providers that
      round-trip labels are authoritative (see EmailMessage.categories_
      authoritative) — and ``rules_processed_at`` is already stamped, so the
      rules would never re-apply it;
    * provider-only leaves the label invisible in-app until a sync catches up.

    The mirror is an atomic append-if-absent on the TEXT[] (race-free, no
    read-modify-write). Every categorizer — the rule engine's LABEL action and
    the uncategorized-inbox sweep — goes through here, so there is exactly one
    place that decides what "applying a label" means.

    The two halves are also callable apart: ``push_label`` (provider only, no
    session) and ``mirror_label`` (DB only). The cleanup sweep calls them
    apart, so no session is open across the provider call (EM-T1b-2). This
    function is the two of them in order, for every other caller.
    """
    lbl = await push_label(provider, message_id, provider_msg_id, label)
    await mirror_label(db, message_id, lbl)


def _writable_label(message_id: str, label: str | None) -> str | None:
    """The cleaned label that a caller may write, or ``None``.

    The ONE check of an empty or reserved label. ``push_label`` and the
    mirror of a rule move both call it (EM-G3b review round 1), so neither
    writes a label that the other refuses.
    """
    lbl = (label or "").strip()
    if not lbl:
        return None
    if lbl.lower() in RESERVED_INDICATORS:
        # "Uncategorized" is the ABSENCE of a category, not a category — an
        # AI-resolved label or a hand-authored rule could still produce it,
        # and writing it (provider or mirror) would make the state permanent.
        _log.warning("email.apply_label_reserved_indicator",
                     message_id=message_id, label=lbl)
        return None
    return lbl


async def push_label(
    provider: Any, message_id: str, provider_msg_id: str, label: str,
) -> str | None:
    """The provider half of ``apply_label``. Touches no database.

    Returns the cleaned label that the caller must mirror, or ``None`` when
    the label is empty or reserved (then nothing is written anywhere). A
    provider failure raises, so the caller writes no mirror for it.
    """
    lbl = _writable_label(message_id, label)
    if lbl is None:
        return None
    if provider is not None and provider_msg_id:
        await provider.set_labels(provider_msg_id, add=[lbl], remove=[])
    return lbl


async def mirror_label(db: Any, message_id: str, lbl: str | None) -> None:
    """The DB half of ``apply_label``: an atomic append-if-absent on the
    ``categories`` mirror. Pass what ``push_label`` returned: ``None`` (an
    empty or reserved label) writes nothing."""
    if not lbl:
        return
    await db.execute(text(
        "UPDATE email_messages SET categories = "
        "CASE WHEN :lbl = ANY(categories) THEN categories "
        "ELSE array_append(categories, :lbl) END, "
        "updated_at = now() WHERE id = :id"
    ), {"id": message_id, "lbl": lbl})


async def remove_label(
    db: Any, provider: Any, message_id: str, provider_msg_id: str, label: str,
) -> None:
    """The mirror image of ``apply_label``: strip ONE category off a message.

    Same one-writer discipline — provider FIRST (so an authoritative round-trip
    provider like Outlook doesn't re-add it on the next sync), then the local
    ``categories`` mirror (:func:`mirror_removal`). This is what makes a
    Fix correction visible on the message it was corrected from, not just on
    future mail.
    """
    lbl = (label or "").strip()
    if not lbl:
        return
    if provider is not None and provider_msg_id:
        await provider.set_labels(provider_msg_id, add=[], remove=[lbl])
    await mirror_removal(db, message_id, [lbl])


async def mirror_removal(db: Any, message_id: str, labels: list[str]) -> None:
    """The DB half of ``remove_label``: take *labels* off the ``categories``
    mirror in one race-free statement. Call it after the provider took them.
    A label that stays here looks to the next sync as a removal by the member,
    and the label learner stores an exclude pattern (task 6640).

    The case of a name does not count, as in the label learner and in Gmail:
    a sync writes "Newsletter" over the "newsletter" of a rule."""
    await db.execute(text(
        "UPDATE email_messages SET categories = ARRAY("
        "  SELECT c FROM unnest(categories) AS c WHERE lower(c) NOT IN ("
        "    SELECT lower(l) FROM unnest(CAST(:rm AS text[])) AS l)"
        "), updated_at = now() WHERE id = :id"
    ), {"id": message_id, "rm": labels})


async def _rule_label_values(db: Any, rule_id: str) -> list[str]:
    """The category label(s) a rule's LABEL action applies — the exact strings
    the undo path removes, so a Fix strips precisely what the rule put on."""
    rows = (await db.execute(text(
        "SELECT label FROM email_actions WHERE rule_id = :rid "
        "AND type = 'LABEL' AND label IS NOT NULL"
    ), {"rid": str(rule_id)})).fetchall()
    return [r.label for r in rows if r.label]


async def correct_applied_labels(
    db: Any, account_id: str, message_id: str, owner: str, *,
    remove_rule_ids: list[str], add_rule_id: str | None = None,
) -> dict[str, list[str]]:
    """Make a Fix correction show on the message it came from: strip the label(s)
    the wrongly-matched cleanup rules applied, and — when the correction names a
    cleanup rule — apply that rule's label instead.

    Reuses the one-writer ``remove_label``/``apply_label`` (provider-first), so
    the fix sticks across the next re-sync. Best-effort and self-contained: a
    provider failure updates the local mirror and returns what it managed, never
    unwinding what ``rule_feedback`` already taught."""
    provider: Any = None
    pmid = ""
    aid, store = "", None
    try:
        provider, pmid, aid, store = await _provider_for_message(
            db, message_id, owner)
        if provider is not None and not await provider.authenticate():
            provider = None  # local-mirror only; can't reach the provider
    except Exception:
        provider, pmid = None, ""

    add_labels = (await _rule_label_values(db, add_rule_id)
                  if add_rule_id else [])
    to_remove: set[str] = set()
    for rid in remove_rule_ids:
        if rid:
            to_remove.update(await _rule_label_values(db, rid))
    # Never strip a label we're about to (re-)apply as the correct one.
    to_remove -= set(add_labels)

    removed: list[str] = []
    for lbl in sorted(to_remove):
        await remove_label(db, provider, message_id, pmid, lbl)
        removed.append(lbl)
    added: list[str] = []
    for lbl in add_labels:
        await apply_label(db, provider, message_id, pmid, lbl)
        added.append(lbl)
    # A 401 on a label write refreshes the token (EM-T4c). Keep it.
    if provider is not None and store is not None:
        await _persist_rotated_creds(db, store, aid, provider)
    return {"removed": removed, "added": added}


_SENSITIVE_RE = re.compile(
    r"\b("
    r"one[\s-]?time\s*(pass(word|code)|code)|\bOTP\b|verification\s+code|"
    r"security\s+code|2fa|two[\s-]?factor|"
    r"password\s*[:=]|reset\s+your\s+password|"
    r"social\s+security|ssn|sort\s+code|routing\s+number|iban|"
    r"card\s+number|cvv|cvc|account\s+number"
    r")\b",
    re.IGNORECASE,
)


_LONG_NUMBER_RE = re.compile(r"(?:\d[ -]?){13,16}")


def _email_looks_sensitive(email: dict[str, str] | None) -> bool:
    """True if the email subject/body looks like it carries secrets (OTP,
    password, card/account numbers). Conservative — favours false negatives."""
    if not email:
        return False
    blob = f"{email.get('subject', '')}\n{email.get('body', '')}"
    if not blob.strip():
        return False
    if _SENSITIVE_RE.search(blob):
        return True
    return bool(_LONG_NUMBER_RE.search(blob))


def _load_action_attachments(
    a: dict[str, Any], user_email: str = "",
) -> list[dict[str, Any]]:
    """Read the files a draft/forward action attaches (stored as
    ``attachments: [{path, name}]`` referencing the email-assistant workspace
    of the rule's acting member — the same tenant directory the rule editor's
    upload landed the file in), returning ``[{filename, content, mime_type}]``
    for the provider.

    H-201 part 3 (``projects_ai_chat.md`` §21.15, the P2 of the part 2
    review): the same three calls as the send path. The source is only
    ``workspace._member_agent_workspace``, the path goes through
    ``_safe_resolve`` and ``_is_blocked_path`` refuses a secret name. The old
    ``_agent_workspace_dir`` gave the shared clone to a rule with no member,
    and its ``startswith`` check let a sibling folder through. A rule runs
    with no request, so a refused ref is skipped with a warning."""
    atts = a.get("attachments") or []
    if not atts:
        return []
    out: list[dict[str, Any]] = []
    try:
        import mimetypes

        from fastapi import HTTPException
        from gateway.routes.workspace import (
            _is_blocked_path,
            _member_agent_workspace,
            _safe_resolve,
        )
        ws = _member_agent_workspace("email-assistant", user_email or None)
        if ws is None:
            _log.warning("email.attachment_workspace_refused")
            return []
        for att in atts:
            if not isinstance(att, dict):
                continue
            rel = (att.get("path") or "").strip()
            if not rel:
                continue
            full = None
            if not _is_blocked_path(rel):
                try:
                    full = _safe_resolve(ws, rel)
                except HTTPException:
                    full = None
            if full is None or not full.is_file():
                _log.warning("email.attachment_ref_refused", path=rel[:200])
                continue
            mime, _ = mimetypes.guess_type(full.name)
            out.append({
                "filename": att.get("name") or full.name,
                "content": full.read_bytes(),
                "mime_type": mime or "application/octet-stream",
            })
    except Exception as exc:
        _log.warning("email.attachment_load_failed", error=str(exc)[:120])
    return out


class TemplateFillFailed(Exception):
    """A ``{{...}}`` template got no filled text from the model (task 1128).

    The action that needs the text fails, and the action loop records the
    error. The raw template, braces and all, never reaches a label, a
    subject or a draft. It is NOT ``LLMUnavailable``: the job keeps the
    actions that it already took.

    The message is what the member reads in History, so it is one of the
    fixed texts below. It says what happened, why, and what to do next
    (``DESIGN_SYSTEM.md`` §10). It never holds model or mail text.
    """


#: The History text of a template fill that got no text from the model.
FILL_EMPTY = ("The AI could not fill this rule's template (it gave no text). "
              "The action did not run. Open the email and run the rule again.")
#: The History text of a template fill whose model call failed.
FILL_FAILED = ("The AI could not fill this rule's template (the AI service did "
               "not answer). The action did not run. Open the email and run the "
               "rule again.")
#: The History text of a template fill that the daily budget refused.
FILL_BUDGET = ("This mailbox reached its daily AI limit. The action did not "
               "run. Run the rule again tomorrow.")


async def _render_template(template: str, email: dict[str, str]) -> str:
    """Fill an inbox-zero-style ``{{...}}`` template against the email context.

    Placeholders describe what to generate, e.g. ``{{choose "urgent",
    "normal"}}`` for a LABEL prompt or ``{{summarize the request}}`` in a draft.
    Returns the input unchanged when it has no ``{{`` placeholders (the common
    case) so static fields never incur an LLM call.

    Raises :class:`TemplateFillFailed` when the model call fails or gives no
    text. The old fall back to the raw template wrote the ``{{...}}`` text
    into the mailbox, so the caller's action now fails with a clear log."""
    if not template or "{{" not in template:
        return template
    try:
        from acb_llm.context import acompletion_with_fallback
        ctx = (
            f"From: {email.get('from', '')}\n"
            f"Subject: {email.get('subject', '')}\n\n"
            f"{(email.get('body', '') or '')[:3000]}"
        )
        sys_prompt = (
            "You fill in templates for an email automation rule. The template "
            "contains {{...}} placeholders describing the value to generate "
            '(e.g. {{choose "urgent","normal"}} or {{summarize the request}}). '
            "Replace every {{...}} with an appropriate value based on the email. "
            "Keep all text outside the braces exactly as written. Output ONLY "
            "the filled-in result — no quotes, labels, or commentary."
        )
        # Field-fill is part of rule evaluation → fast tier. Prose output (a
        # filled template), so no JSON mode.
        async with llm_slot():  # EM-T4b: the cap and the daily budget
            resp, _ = await acompletion_with_fallback(
                model="tier-fast",
                messages=[{"role": "system", "content": sys_prompt},
                          {"role": "user",
                           "content": f"Template:\n{template}\n\nEmail:\n{ctx}"}],
                temperature=0, max_tokens=1000,
                feature="email.template_fill", job="writing",
            )
        out = (resp.choices[0].message.content or "").strip()
    except LLMBudgetExhausted as exc:
        _log.warning("email.template_render_budget")
        raise TemplateFillFailed(FILL_BUDGET) from exc
    except Exception as exc:
        _log.warning("email.template_render_failed", error=str(exc)[:200])
        raise TemplateFillFailed(FILL_FAILED) from exc
    if not out:
        _log.warning("email.template_render_empty")
        raise TemplateFillFailed(FILL_EMPTY)
    return out


async def _draft_from_address(
    db: Any, account_id: str, *payloads: dict[str, Any] | None,
) -> str:
    """The From of a local draft copy: the address of the sending mailbox.

    A rule draft goes out from ``account_id``, never from the sign-in address
    of the member (MB-14, EM-T8e-1). A payload's ``self`` is that address.
    ``approve_execution`` and ``retry_failed_executions`` build a payload with
    no ``self``, so the mailbox row answers then."""
    for payload in payloads:
        own = ((payload or {}).get("self") or "").strip()
        if own:
            return own
    if not account_id:
        return ""
    return (await resolve_self(db, account_id)).address


async def _skip_for_paired_mailbox(
    db: Any, account_id: str, message_id: str,
) -> bool:
    """True when the automatic draft of this mail must not start, because of
    a paired mailbox (WS-17 EM-T8g-3 items 3 and 5, §11.6 edge case 11).

    A paired mailbox holds a copy of this mail whose thread already holds a
    draft or a sent mail, newer than the copy. Or another run for the same
    mail holds the try-lock, so two overlapping runs make one draft at most.
    The caller asks this before its thread check, so a skip trashes nothing.
    The read is best-effort in a savepoint, like the thread check: a failure
    drafts as before. The log names no address."""
    if not account_id:
        return False
    skip: str | None = None
    try:
        async with _savepoint(db):
            skip = await draft_skip_in_pair(db, account_id, str(message_id))
    except Exception as exc:
        _log.warning("email.draft_dedupe_failed", account_id=account_id,
                     error=str(exc)[:160])
    if skip:
        _log.info("email.draft_skipped_other_mailbox",
                  account_id=account_id, reason=skip)
    return bool(skip)


#: The canonical keys of the system folders. A move to one is never a user
#: folder that the provider could not find.
SYSTEM_FOLDER_KEYS = frozenset(
    {"inbox", "sent", "drafts", "trash", "junk", "archive"})


def _move_can_be_a_noop(provider: Any) -> bool:
    """True when a move that returns no new id may have moved nothing.

    WS-17 EM-G3b item 11 (E-M11). That is a provider that re-keys its ids
    (``REKEYS_MESSAGE_IDS``), where a move with no new id found no folder.
    It is also a provider that keeps the no-op move of the base class. IMAP
    keeps it, so IMAP still logs. Gmail keeps its ids by design, so a Gmail
    label move logs nothing."""
    from email_ingestion.providers.base import BaseEmailProvider
    if getattr(provider, "REKEYS_MESSAGE_IDS", False) is True:
        return True
    move = getattr(type(provider), "move_to_folder", None)
    return move is BaseEmailProvider.move_to_folder


async def _move_folder_action(
    mail: OneBlock | RuleRun, provider: Any, label: str, account_id: str,
) -> None:
    """The MOVE_FOLDER rule action. *mail* keeps the provider id of the message
    after the move, which is a new one when the provider re-keys it.

    WS-17 EM-G3b item 7 (``email_app_master_plan.md`` §12.3.4, E-M12). The
    provider gets the ORIGINAL-CASE name, so a created folder reads "Cold
    Email", not "cold email". The row stores the folder that the provider
    says the move leaves (``local_folder_after_move``). Gmail files a user
    label as ``archive``, so after a Gmail label move ``mirror_label`` also
    puts the label into ``categories``. The row then matches the next
    parse."""
    from email_ingestion.providers.base import (
        canonical_folder,
        local_folder_after_move,
        move_refusal,
    )
    dest = label.strip()
    # H-395: a rule saved before the save-time refusal may still hold a move
    # into Sent or Drafts. The run skips that action with one plain sentence,
    # and History shows it as the issue of the rule.
    refusal = move_refusal(dest)
    if refusal:
        raise ValueError(refusal)
    canon = canonical_folder(dest)
    folder = local_folder_after_move(provider, dest)
    if folder is None:
        # The provider refuses this move (Gmail: sent, drafts or a system
        # label), so no provider call and no local write.
        raise ValueError(f"this mailbox cannot move a message to {dest!r}")
    # Provider first: if the move raises, the local folder is NOT
    # rewritten to a destination the message never reached.
    new_pid = await provider.move_to_folder(mail.pmid, dest)
    # The provider filed the name as no folder of that name. A Gmail user
    # label is a label and never a folder (O-GM-1). The mirror takes the check
    # of ``push_label``, so a reserved name such as "Uncategorized" writes no
    # mirror (review round 1).
    lbl = _writable_label(mail.message_id, dest) if folder != canon else None
    await mail.moved(folder, new_pid, (
        lambda db: mirror_label(db, mail.message_id, lbl)) if lbl else None)
    if (not new_pid and canon not in SYSTEM_FOLDER_KEYS
            and _move_can_be_a_noop(provider)):
        # A user folder that produced no move id usually means the
        # provider couldn't resolve/create it — surface it.
        _log.info("email.move_folder_noop", account_id=account_id, folder=canon)


async def _set_flag(mail: OneBlock | RuleRun, provider: Any, column: str) -> None:
    """MARK_READ and STAR: *column* is one of two fixed names."""
    await provider.apply_flags(mail.pmid, **{column: True})
    await mail.write(lambda db: db.execute(text(
        f"UPDATE email_messages SET {column}=true, updated_at=now() WHERE id=:id"
    ), {"id": mail.message_id}))


async def _mailbox_act(
    mail: OneBlock | RuleRun, provider: Any, a: dict[str, Any],
    email: dict[str, str], account_id: str,
) -> bool:
    """The actions that change the mail itself. False when *a* is none of them.

    PROVIDER FIRST, then the local row. An act that the mail server refuses
    (Outlook re-keyed or deleted the message, a 404, a throttle) raises before
    the local write, so it leaves NO local change. The old order wrote
    folder='trash' first. The refused call then left a folder that no server
    had, and a failed TRASH left itself out of its own repair.

    *mail* writes the row, in the block of the caller or in a short block of
    its own, and it keeps the id of the mail after a move (EM-T4a-3 PR 4a)."""
    t = a.get("type")
    if t == "ARCHIVE":
        await mail.moved("archive", await provider.move_to_folder(mail.pmid, "archive"))
    elif t == "TRASH":
        # Task 4095: the IMAP trash checks the stored Message-ID.
        await mail.moved("trash", await trash_checked(
            provider, mail.pmid, await mail.trash_message_id(provider)))
    elif t == "MARK_SPAM":
        await mail.moved("junk", await provider.move_to_folder(mail.pmid, "junk"))
    elif t == "MARK_READ":
        await _set_flag(mail, provider, "is_read")
    elif t == "STAR":
        await _set_flag(mail, provider, "is_starred")
    elif t == "MOVE_FOLDER" and a.get("label"):
        await _move_folder_action(mail, provider, a["label"], account_id)
    elif t == "LABEL" and a.get("label"):
        # label_ai: the label is an AI prompt ({{...}}) resolved per-email.
        lbl = a["label"]
        if a.get("label_ai"):
            lbl = (await _render_template(lbl, email)).strip()
        put = await push_label(provider, mail.message_id, mail.pmid, lbl) if lbl else None
        if put:
            await mail.write(lambda db: mirror_label(db, mail.message_id, put))
    else:
        return False
    return True


async def _notify_me(
    db: Any, action: dict[str, Any], email: dict[str, str], message_id: str, *,
    user_email: str, account_id: str, rule_id: str,
) -> None:
    """NOTIFY_ME: "Tell me on WhatsApp" (WS-59 RE-5, ``proactive_reach.md``
    §11.4 item 1). Records one Reach request for the MAILBOX OWNER, never for
    the sender. The action's ``label`` holds its one option, ``normal`` or
    ``urgent``. The Reach loop decides when it goes. Raises when the owner,
    the rule or the tenant is unknown, so History shows the issue."""
    from acb_common.db import current_tenant
    from gateway.reach import requests as reach_requests
    from gateway.routes.shell.needs import _email_href

    org = current_tenant()
    if not org and db is not None:  # the rules job gives no block
        org = (await db.execute(text(
            "SELECT NULLIF(current_setting('app.tenant_id', true), '')"))).scalar()
    if not org or not user_email or not rule_id or not account_id:
        raise RuntimeError("tell me on WhatsApp needs the mailbox owner and the rule")
    # A request that Reach cannot deliver is not a silent success. History
    # shows the reason (review of RE-5, P1-4).
    available, linked = await reach_requests.reach_status(str(org), user_email)
    if not available:
        raise RuntimeError("Tell me on WhatsApp is not on for this mailbox owner yet")
    if not linked:
        raise RuntimeError("Link WhatsApp in My Profile first")
    sender = (email.get("from") or "").strip() or "an unknown sender"
    subject = (email.get("subject") or "").strip() or "(no subject)"
    urgency = "urgent" if str(action.get("label") or "").strip().lower() == "urgent" \
        else "normal"
    await reach_requests.tell_me(
        str(org), user_email, source="email.rule",
        title=reach_requests.clip(f"Email from {sender}: {subject}",
                                  reach_requests.TITLE_MAX),
        href=_email_href(str(message_id), str(account_id)),
        entity={"type": "email", "id": str(message_id)}, urgency=urgency,
        requested_by=user_email,
        key=f"email:{account_id}:{message_id}:{rule_id}")


#: The actions that call no mail provider. A 404 there is not a gone message.
_NO_MAILBOX_ACTIONS = frozenset({"CALL_WEBHOOK", "NOTIFY_ME"})


#: The seconds that a rule draft may spend on the files of a mail. No member
#: waits at a card, so it is longer than an interactive draft's.
RULE_FILES_BUDGET_S = 20.0


async def _rule_draft_files(db: Any, message_id: str, owner: str) -> Any:
    """The files of the mail for a rule draft (H-377), or None.

    A rule runs with no member session. The member is the OWNER of the
    mailbox, from its row (``user_email`` of the job), and the tenant is the
    one that the job bound. Neither comes from request input (R5). Each read
    proves ownership again (``attachment_text``). With no bound tenant or no
    owner, nothing is read. A follow-up nudge reads no file: it answers the
    member's own last mail, whose files the member sent."""
    from acb_auth.roles import UserContext, UserRole  # noqa: PLC0415
    from acb_common.db import current_tenant  # noqa: PLC0415
    from gateway.routes.email.automation.draft_files import (  # noqa: PLC0415
        RULE_FILE_CHARS,
        RULE_TOTAL_CHARS,
        load_draft_files,
    )

    org = current_tenant()
    if not owner or not org:
        return None
    member = UserContext(email=owner, role=UserRole.EMPLOYEE, organization_id=str(org))
    try:
        return await load_draft_files(db, message_id, member, budget_s=RULE_FILES_BUDGET_S,
                                      vision=None, max_file_chars=RULE_FILE_CHARS,
                                      max_total_chars=RULE_TOTAL_CHARS)
    except Exception as exc:  # noqa: BLE001 - a rule draft still writes
        _log.warning("email.rule_draft_files_failed", error=type(exc).__name__)
        return None


def _action_copies(action: dict[str, Any]) -> tuple[list[str] | None, list[str] | None]:
    """The Cc and the Bcc of a reply or forward action, or None for each
    that the action does not name (H-404). Each field holds one address."""
    cc = str(action.get("cc_address") or "").strip()
    bcc = str(action.get("bcc_address") or "").strip()
    return ([cc] if cc else None), ([bcc] if bcc else None)


async def _unsigned_reply_to(
    provider: Any, draft_id: str, forms: SignatureForms, to: str,
) -> list[str]:
    """The To of a new reply draft, for its local row (WS-17 SG-5b).

    ``createReply`` of Outlook sets the Reply-To of the mail, and the rule
    knows the sender only. In ``none`` mode a send goes with no rewrite, so a
    chat card compares its people with the provider draft. The row then holds
    what the provider holds, or that send answers 409 for a draft that nobody
    changed. In each other mode, and after a failed read, it is *to*, as on
    main."""
    if forms.reply_mode == "none":
        try:
            held = await provider.get_draft_recipients(draft_id)
            return list(held.get("to") or []) or [to]
        except NotImplementedError:
            pass  # IMAP: its send takes the people of the row
        except Exception as exc:  # the draft exists, so keep it
            _log.warning("email.rule_draft_recipients_unread", error=type(exc).__name__)
    return [to]


async def _save_forward_copy(
    db: Any, *, account_id: str, draft_pid: str, email: dict[str, str],
    to: str, subject: str, body: str,
    cc: list[str] | None, bcc: list[str] | None,
) -> None:
    """The local copy of a FORWARD draft that the provider holds."""
    await _upsert_local_draft(
        db, account_id, draft_pid, kind="forward", thread_id=None,
        owner_email=await _draft_from_address(db, account_id, email),
        to_email=to, subject=subject, body=body, cc=cc, bcc=bcc)


async def _draft_in_own_block(
    provider: Any, mail: RuleRun, action: dict[str, Any],
    email: dict[str, str], about: str, forms: SignatureForms, user_email: str,
    account_id: str, errors_out: list[dict[str, str]] | None, rule_id: str,
) -> list[str]:
    """A reply draft of the rules job: ONE block of its own, with the try-lock
    of the paired mailboxes inside, until EM-T4a-3 PR 4b splits it. The act
    catches its own error inside the block, so the block commits. The block
    runs again only when it did not open, so no draft is made twice. When it
    never opens, no draft started: the mark goes, and the run waits for the
    next cycle."""
    errors: list[dict[str, str]] = []

    async def _block(opened: Callable[[], None]) -> list[str]:
        async with _tenant_session() as db:
            opened()
            return await _apply_rule_actions(
                db, provider, mail.message_id, mail.pmid, [action], email,
                about, forms, user_email, account_id=account_id,
                errors_out=errors, rule_id=rule_id)

    try:
        done = await open_twice(_block)
    except NotOpened as exc:
        await mail.release(action["type"])
        raise RunWaits(str(exc)) from exc
    if errors_out is not None:
        errors_out.extend(errors)
    return done


def _action_error(kind: str | None, exc: Exception) -> str:
    """The History text of a failed action. It never shows the text of a
    refused connection. A draft holds a block while it runs, so a connection
    that closed can be from before or after ``create_draft``."""
    if isinstance(exc, outbound_guard.OutboundRefused):
        # It names the host and the reason, and never the path or the query of
        # the URL (EM-T13b-2).
        return f"webhook refused: {exc}"
    if no_connection(exc):
        return RUN_NOT_ENDED if kind in ("REPLY", "DRAFT_EMAIL") else NO_DATABASE
    return str(exc)


async def _apply_rule_actions(
    db: Any, provider: Any, message_id: str, provider_msg_id: str,
    actions: list[dict[str, Any]], email: dict[str, str] | None = None,
    about: str = "", forms: SignatureForms = _NO_FORMS, user_email: str = "",
    account_id: str = "", errors_out: list[dict[str, str]] | None = None,
    rule_id: str = "", mail: OneBlock | RuleRun | None = None,
) -> list[str]:
    """Apply a rule's actions. Reply/forward/draft create provider DRAFTS (never
    auto-send) so a misfiring rule can't email anyone without review.

    ``rule_id`` keys the NOTIFY_ME request, so a second run of one rule on one
    message records one request (WS-59 RE-5). ``user_email`` is the mailbox
    owner, and NOTIFY_ME tells that member only. ``forms`` is the signature of
    the mailbox: a reply draft takes its ``reply`` form and FORWARD takes its
    ``forward`` form (SG-5b part 2, §23.3.6 decision 10).

    ``mail`` takes the local writes (EM-T4a-3 PR 4a, ``rule_run.py``), and its
    ``pmid`` is the id of the mail after the actions. With ``db`` None, the
    rules job runs: ``mail`` is its :class:`RuleRun`, and no session is open
    during an act. With no ``mail``, each write goes in ``db``.

    If ``errors_out`` is provided, each action that raises is appended as
    ``{"type", "error"}`` so the History view can show inbox-zero-style
    "Action issues" (the action is still dropped from the returned list)."""
    email = email or {}
    mail = mail or OneBlock(db, message_id, provider_msg_id)
    done: list[str] = []
    # Draft-confidence threshold (gates AI-written REPLY/DRAFT_EMAIL drafts).
    draft_conf = "ALL_EMAILS"
    sensitive_protection = True
    # The tier of an AI rule draft (REPLY / DRAFT_EMAIL). Our code chooses it,
    # and no stored choice changes it (D-EM-61).
    draft_tier = EMAIL_TASK_TIERS["draft"]
    if db is not None and account_id and any(
        a.get("type") in ("REPLY", "DRAFT_EMAIL") and not (a.get("content") or "").strip()
        for a in actions
    ):
        cr = (await db.execute(text(
            "SELECT draft_confidence, sensitive_data_protection "
            "FROM email_assistant_settings WHERE account_id = :aid"
        ), {"aid": account_id})).fetchone()
        if cr and cr.draft_confidence:
            draft_conf = cr.draft_confidence
        if cr and getattr(cr, "sensitive_data_protection", None) is not None:
            sensitive_protection = bool(cr.sensitive_data_protection)
    # Sensitive-data protection: don't auto-draft on emails that look like they
    # carry secrets (OTPs, passwords, card/account numbers) when the setting is on.
    skip_ai_drafts = sensitive_protection and _email_looks_sensitive(email)
    for a in actions:
        t = a.get("type")
        try:
            if (t in NOT_REPEATED and isinstance(mail, RuleRun)
                    and not await mail.start(t)):
                continue  # another run started it
            if await _mailbox_act(mail, provider, a, email, account_id):
                pass
            elif isinstance(mail, RuleRun) and t in ("REPLY", "DRAFT_EMAIL"):
                done += await _draft_in_own_block(
                    provider, mail, a, email, about, forms, user_email,
                    account_id, errors_out, rule_id)
                continue
            elif t in ("REPLY", "DRAFT_EMAIL"):
                # Manual template wins; otherwise the AI drafts. A template with
                # {{...}} placeholders is rendered against the email first.
                raw = (a.get("content") or "").strip()
                manual = bool(a.get("content_manual")) or bool(raw)
                tmpl = await _render_template(raw, email) if (manual and raw) else ""
                # Sensitive-data protection: never auto-draft an AI reply on an
                # email that looks like it carries secrets (static templates are
                # fine — the user authored them).
                if not tmpl and skip_ai_drafts:
                    _log.info("email.draft_skipped_sensitive", account_id=account_id)
                    continue
                # The draft dedupe across mailboxes (WS-17 EM-T8g-3 items 3
                # and 5) runs FIRST. A run that skips changes nothing, so it
                # never trashes the draft of the thread check below and then
                # leaves the thread with no draft (review round 1, F1).
                if await _skip_for_paired_mailbox(db, account_id, message_id):
                    continue
                # The subject fill runs BEFORE the thread check below, because
                # it can raise and the check can trash the old draft. A failed
                # fill then keeps that draft (task 1128). A kept draft pays one
                # fill for a {{...}} subject, as a template body already does.
                subj = await _render_template(
                    a.get("subject") or f"Re: {email.get('subject', '')}", email)
                # Dedup (inbox-zero handlePreviousDraftDeletion parity): at most
                # one AI draft per thread — replace an unmodified prior draft,
                # preserve one the user edited. Checked BEFORE generating so we
                # don't waste an LLM call when preserving the user's draft.
                # ⚠️ This is a LOOK. It trashes nothing. A NO_DRAFT answer or
                # an empty To then leaves the old draft in place. The old
                # draft is trashed below, after a good new draft exists
                # (task 1128 follow-up, as the subject fill above).
                tid = email.get("thread_id") or ""
                replace_old = False
                if tid and account_id and provider is not None:
                    verdict = await _resolve_existing_thread_draft(
                        db, provider, account_id, tid, trash=False)
                    if verdict == "keep":
                        _log.info("email.draft_skipped_existing",
                                  account_id=account_id)
                        continue
                    replace_old = verdict == "replace"
                # Static template wins; otherwise the orchestrating drafter
                # (memory + sales/task-manager + thread history) writes a
                # context-aware reply. Only the AI path needs the thread.
                if tmpl:
                    body = tmpl
                else:
                    # Build the draft context through the SAME single builder the
                    # interactive paths use (/draft-reply, "Draft with AI"), so the
                    # highest-volume path gets full parity: hydrated body, thread,
                    # sender examples + reply memories AND the direction/recipient-
                    # role signals (self / sender_scope / To / Cc) that make the
                    # drafter greet the right person and pick the right register.
                    # Those signals were silently absent on the rule path before —
                    # the hand-assembled dict carried neither sender_scope nor the
                    # To/Cc lines. Fall back to a hydrated copy of the base dict if
                    # the row can't be resolved (it always should here).
                    draft_email = await _build_reply_context(
                        db, account_id, str(message_id), user_email)
                    if draft_email is None:
                        from gateway.routes.email.core import (
                            hydrate_message_body,
                        )
                        _hb = await hydrate_message_body(
                            db, str(message_id), user_email)
                        draft_email = {
                            **email,
                            "body": (_hb or "").strip() or email.get("body", ""),
                            "thread": await _fetch_thread_context(
                                db, account_id, email.get("thread_id", ""),
                                provider_msg_id) if email.get("thread_id") else "",
                            "sender_examples": await _fetch_sender_reply_examples(
                                db, account_id, email.get("from", "")),
                            "reply_memories": await _fetch_reply_memories(
                                db, account_id, email),
                            "attachments": (await _attachment_summaries(
                                db, [message_id])).get(str(message_id), ""),
                        }
                    # The files of the mail, as an interactive draft reads them
                    # (H-377). No member waits, so the budget is longer.
                    draft_email["_files"] = await _rule_draft_files(
                        db, str(message_id), user_email)
                    draft_email["_rule_draft"] = True  # old thread cap (task 5890)
                    body = await _agent_draft_reply(
                        draft_email, about, forms.of("reply"), user_email, use_agent=True,
                        confidence=draft_conf,
                        model=draft_tier, account_id=account_id,
                    )
                # Draft-confidence gate: the drafter returns the NO_DRAFT
                # sentinel (or empty) when it isn't confident enough — skip.
                if not tmpl and _is_no_draft(body):
                    _log.info("email.draft_skipped_low_confidence",
                              account_id=account_id, confidence=draft_conf)
                    continue
                # Signature-in-body: the rule-created draft shows the signature
                # upstream too (idempotent; send re-signing dedups).
                body = _signed_draft(forms, body, "reply")
                to = a.get("to_address") or email.get("from", "")
                if not to:
                    continue
                # A To that the member typed into the rule is their choice,
                # so Outlook writes it over the To of createReply. With none,
                # createReply keeps its To, which honours a Reply-To (EM-T10
                # review round 1).
                # H-404: the Cc and the Bcc that the rule names go on the
                # draft, as the card that saved the rule showed them.
                cc, bcc = _action_copies(a)
                # A good new draft exists, so the old unmodified one goes now.
                # The call looks again: a member who edited the old draft
                # while the model wrote keeps it.
                if replace_old and await _resolve_existing_thread_draft(
                        db, provider, account_id, tid) == "keep":
                    _log.info("email.draft_skipped_existing",
                              account_id=account_id)
                    continue
                draft_pid = await provider.create_draft(
                    to=[to], subject=subj, body_text=body,
                    reply_to_message_id=provider_msg_id,
                    thread_id=email.get("thread_id") or None,
                    attachments=_load_action_attachments(a, user_email) or None,
                    cc=cc, bcc=bcc,
                    exact_to=bool(a.get("to_address")),
                )
                # Mirror the draft locally so it shows in the Drafts folder and
                # in-thread immediately (matches the manual draft write-path).
                # The From is the sending mailbox (MB-14, EM-T8e-1).
                if draft_pid and account_id:
                    held_to = ([to] if a.get("to_address") else
                               await _unsigned_reply_to(provider, draft_pid, forms, to))
                    await _upsert_local_draft(
                        db, account_id, draft_pid, kind="reply",
                        thread_id=email.get("thread_id") or None,
                        owner_email=await _draft_from_address(
                            db, account_id, None if tmpl else draft_email, email),
                        to_email=to, to_addresses=held_to,
                        subject=subj, body=body, cc=cc, bcc=bcc,
                    )
                # AI-written (non-template) drafts: remember for edit-learning.
                # commit=False: every caller of _apply_rule_actions holds a
                # _tenant_session — a mid-block commit would end that
                # transaction and drop the tenant GUC for everything after it
                # (H2; found by the adversarial review, not the suites).
                # WS-17 EM-G11c2 fix round 1 (G7): a TEMPLATE draft records
                # its text too, under its own key, so the cleanup after a send
                # trashes it, as on main. The key keeps it out of the
                # edit-learning, which reads the bare thread id only.
                if account_id:
                    await _record_rule_draft(
                        db, account_id, email.get("thread_id") or "", body,
                        template=bool(tmpl))
            elif t == "FORWARD" and a.get("to_address"):
                note = await _render_template(
                    (a.get("content") or "").strip(), email)
                fwd = (
                    f"{note}\n\n" if note else ""
                ) + (
                    "---------- Forwarded message ----------\n"
                    f"From: {email.get('from', '')}\n"
                    f"Subject: {email.get('subject', '')}\n\n"
                    f"{(email.get('body', '') or '')[:4000]}"
                )
                fwd_subject = a.get("subject") or f"Fwd: {email.get('subject', '')}"
                # Sign the forward note too — the splitter keeps the signature
                # ABOVE the "---------- Forwarded message" block.
                fwd = _signed_draft(forms, fwd, "forward")
                fcc, fbcc = _action_copies(a)  # H-404, as for a reply
                fwd_pid = await provider.create_draft(
                    to=[a["to_address"]],
                    subject=fwd_subject,
                    body_text=fwd,
                    attachments=_load_action_attachments(a, user_email) or None,
                    cc=fcc, bcc=fbcc,
                )
                if fwd_pid and account_id:
                    # `partial`, because the write can wait for the final
                    # block, and this loop then holds a later action.
                    await mail.write(partial(
                        _save_forward_copy, account_id=account_id,
                        draft_pid=fwd_pid, email=email, to=a["to_address"],
                        subject=fwd_subject, body=fwd, cc=fcc, bcc=fbcc))
            elif t == "NOTIFY_ME":
                await _notify_me(db, a, email, message_id, user_email=user_email,
                                 account_id=account_id, rule_id=rule_id)
            elif t == "CALL_WEBHOOK" and a.get("url"):
                # The one outbound guard (EM-T13b-2): a public host only, the
                # resolved address pinned, no redirect, and capped in time
                # and in the bytes of the answer. A refusal raises
                # OutboundRefused, and the except below records it.
                await outbound_guard.request(
                    "POST", a["url"], json={"message_id": message_id})
            else:
                continue
            done.append(t)
        except RunWaits:
            raise  # not an error of the act: the next cycle does it
        except Exception as exc:
            if t not in _NO_MAILBOX_ACTIONS and is_message_gone(exc):
                # The provider has no such message: it moved or was deleted
                # after the rule read it. Not a fault of the rule, so an info
                # line. The History row still records the issue, so the run
                # never reads as APPLIED and the auto-learn gate still sees it.
                _log.info("email.rule_action_skipped", action=t,
                          reason="message_gone")
                if errors_out is not None:
                    errors_out.append({"type": t or "?",
                                       "error": MESSAGE_GONE_DETAIL})
                continue
            err = _action_error(t, exc)
            _log.warning("email.rule_action_failed", action=t, error=err[:160])
            if errors_out is not None:
                errors_out.append({"type": t or "?", "error": err[:160]})
    return done
