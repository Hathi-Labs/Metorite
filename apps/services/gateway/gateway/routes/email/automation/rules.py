"""Automation · rule configuration — Rule models, CRUD, presets, NL rule
generation, reordering, and rule-pattern/feedback management."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid4

from acb_auth import UserContext, get_current_user
from acb_common.brand import branded
from acb_llm.voice import voice_prompt
from fastapi import BackgroundTasks, Depends, HTTPException, Query, status
from gateway.routes.email.account_ref import resolve_account_filter
from gateway.routes.email.automation import rule_once
from gateway.routes.email.automation.identity import resolve_self
from gateway.routes.email.automation.senders import DISPOSED_FOLDERS
from gateway.routes.email.core import (
    _assert_account_owner,
    _assert_mail_in_mailbox,
    _assert_thread_in_mailbox,
    _llm_json,
    _log,
    _tenant_session,
    provider_session,
    router,
)
from gateway.routes.email.mailbox_access import mailbox_predicate
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text


class RuleActionAttachment(BaseModel):
    """A draft attachment sourced from the email-assistant workspace.

    ``path`` is the workspace-relative path (e.g. ``agent-data/budget.pdf``)
    the file was uploaded to / picked from; ``name`` is the display name.
    ``ai_selected`` marks sources the assistant may pick from at draft time
    rather than always attaching. An unknown key is a 422 (EM-T13a review
    round 2): each caller sends these four keys, and the store writes only
    these."""
    model_config = ConfigDict(extra="forbid")

    path: str | None = None
    artifact_id: str | None = None
    name: str | None = None
    ai_selected: bool = False


class RuleActionModel(BaseModel):
    # An unknown key is a 422 (EM-T13a review round 2). The rules UI, the
    # email assistant and the GET of a rule send only these fields.
    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    type: str
    label: str | None = None
    subject: str | None = None
    content: str | None = None
    to_address: str | None = None
    cc_address: str | None = None
    bcc_address: str | None = None
    url: str | None = None
    # inbox-zero parity: optional per-action delay + draft attachments.
    delay_minutes: int | None = None
    attachments: list[RuleActionAttachment] = []
    # inbox-zero per-field AI-vs-manual model:
    #   label_ai       — `label` is an AI prompt ({{...}}) resolved per-email.
    #   content_manual — use the authored `content` template (else AI drafts).
    label_ai: bool = False
    content_manual: bool = False


class RuleModel(BaseModel):
    id: str | None = None
    account_id: str
    name: str
    instructions: str | None = None
    enabled: bool = True
    automated: bool = True
    run_on_threads: bool = False
    conditional_operator: str = "AND"
    from_pattern: str | None = None
    to_pattern: str | None = None
    subject_pattern: str | None = None
    body_pattern: str | None = None
    system_type: str | None = None
    actions: list[RuleActionModel] = []
    # Task 7002 (§27). ``None`` in ``one_time``, and no ``expires_on`` in the
    # request, keep what is stored, so an old client changes neither.
    one_time: bool | None = None
    #: The last day of the rule, in the time zone of the member. Null clears it.
    expires_on: date | None = None
    #: The switch that the editor opened with. A save of an open editor then
    #: never turns on a rule that ended meanwhile.
    enabled_was: bool | None = None


# Canonical system-rule order (inbox-zero parity — see SYSTEM_RULE_ORDER). Rules
# are presented to the classifier and applied (multi-rule) in this fixed order,
# NOT a user-defined "priority". Matching is AI-first: the most specific rule
# wins regardless of position; order is only a deterministic, stable arrangement.
_SYSTEM_RULE_ORDER = [
    "REPLY", "AWAITING_REPLY", "FYI", "DONE", "NEWSLETTER",
    "MARKETING", "CALENDAR", "RECEIPT", "NOTIFICATION", "COLD_EMAIL",
]


def _canonical_rank(rule: dict[str, Any]) -> int:
    """Index of a rule in the fixed system order. Falls back to the rule name
    (so seeded presets without an explicit system_type still sort correctly);
    custom rules sort after all system rules."""
    key = (rule.get("system_type") or "").upper().strip()
    if not key:
        key = (rule.get("name") or "").upper().strip().replace(" ", "_")
    try:
        return _SYSTEM_RULE_ORDER.index(key)
    except ValueError:
        return len(_SYSTEM_RULE_ORDER)


def _sort_rules_canonical(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order rules exactly like inbox-zero's sortRulesForAutomation: enabled
    first, then the fixed system-rule order, then alphabetically by name."""
    return sorted(rules, key=lambda r: (
        0 if r.get("enabled") else 1,
        _canonical_rank(r),
        (r.get("name") or "").lower(),
        (r.get("instructions") or "").lower(),
    ))


#: The new-mail floor of a mailbox (owner decision (d), 2026-10-02): the
#: creation time of its oldest ENABLED rule. The automatic paths touch only
#: mail that arrived at or after it. Older mail changes only through "Process
#: past emails". NULL when no rule is enabled, so a `>=` against it selects
#: nothing. Binds `:aid`. The ONE copy: `runner._NEW_MAIL_ONLY` and the Reply
#: Zero backfill read it.
NEW_MAIL_FLOOR_SQL = (
    "(SELECT MIN(r.created_at) FROM email_rules r "
    "WHERE r.account_id = :aid AND r.enabled)"
)


#: The actions of EVERY rule of one account, in one read (EM-T4e). Binds
#: ``:aid``. Before it, ``_load_rules`` read the actions once for each rule.
#: ``ORDER BY created_at, ctid`` keeps the order of the old read in each rule.
#: One write puts all the actions of a rule in one transaction, so they share
#: ``created_at``. The old read then gave them in the order of the table
#: (``ctid``), and the sort kept that order. One sort over all the rules does
#: not keep it, so ``ctid`` is named.
_ACCOUNT_ACTIONS_SQL = """
    SELECT a.rule_id, a.id, a.type, a.label, a.subject, a.content,
           a.to_address, a.cc_address, a.bcc_address, a.url,
           a.delay_minutes, a.attachments, a.label_ai, a.content_manual
      FROM email_actions a
      JOIN email_rules r ON r.id = a.rule_id
     WHERE r.account_id = :aid
     ORDER BY a.created_at, a.ctid
"""


def _iso(value: Any) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


async def _load_rules(db: Any, account_id: str) -> list[dict[str, Any]]:
    """Load rules + their actions for an account, in canonical system order.

    Two reads for any number of rules (EM-T4e): the rules, then the actions
    of all of them, which Python groups by rule. With no rule, one read.
    """
    rule_rows = (await db.execute(text(
        """SELECT id, account_id, name, instructions, enabled, automated,
                  run_on_threads, conditional_operator, from_pattern, to_pattern,
                  subject_pattern, body_pattern, system_type,
                  one_time, expires_at, armed_at, used_at
           FROM email_rules WHERE account_id = :aid
           ORDER BY created_at"""
    ), {"aid": account_id})).fetchall()
    if not rule_rows:
        return []
    actions_by_rule: dict[str, list[Any]] = {}
    for a in (await db.execute(
            text(_ACCOUNT_ACTIONS_SQL), {"aid": account_id})).fetchall():
        actions_by_rule.setdefault(str(a.rule_id), []).append(a)
    rules: list[dict[str, Any]] = []
    for r in rule_rows:
        act_rows = actions_by_rule.get(str(r.id), [])
        rules.append({
            "id": str(r.id), "account_id": str(r.account_id), "name": r.name,
            "instructions": r.instructions, "enabled": r.enabled,
            "automated": r.automated,
            "run_on_threads": r.run_on_threads,
            "conditional_operator": r.conditional_operator,
            "from_pattern": r.from_pattern, "to_pattern": r.to_pattern,
            "subject_pattern": r.subject_pattern, "body_pattern": r.body_pattern,
            "system_type": r.system_type,
            "one_time": getattr(r, "one_time", False) is True,
            "expires_at": _iso(getattr(r, "expires_at", None)),
            "armed_at": _iso(getattr(r, "armed_at", None)),
            "used_at": _iso(getattr(r, "used_at", None)),
            "actions": [
                {"id": str(a.id), "type": a.type, "label": a.label,
                 "subject": a.subject, "content": a.content,
                 "to_address": a.to_address, "cc_address": a.cc_address,
                 "bcc_address": a.bcc_address, "url": a.url,
                 "delay_minutes": a.delay_minutes,
                 "label_ai": bool(a.label_ai),
                 "content_manual": bool(a.content_manual),
                 "attachments": a.attachments if isinstance(a.attachments, list)
                 else json.loads(a.attachments or "[]")}
                for a in act_rows
            ],
        })
    return _sort_rules_canonical(rules)


@router.get("/rules")
async def list_rules(
    account_id: str = Query(...),
    user: UserContext = Depends(get_current_user),
):
    """List assistant rules (with actions) for an account."""
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous", level="send")
        rules = await _load_rules(db, account_id)
        if any(r["expires_at"] for r in rules):
            zone = await _zone_of(db, user.email or "anonymous")
            for r in rules:
                r["ends_on"] = rule_once.last_day(r["expires_at"], zone)
        return {"rules": rules}


# Default inbox-zero rule set. Each preset carries a provider-agnostic
# ``category_action`` plus a Microsoft/Outlook override (``category_action_ms``),
# mirroring upstream inbox-zero's ``categoryAction`` / ``categoryActionMicrosoft``
# (reference/.../utils/rule/consts.ts). On Outlook, "cleanup" categories file the
# mail into a same-named FOLDER; on Gmail they apply a LABEL. "Action" categories
# (Reply / Awaiting Reply / FYI / Done / Calendar) stay LABEL/category on
# both so they remain in the inbox. ``extra`` holds non-categorization actions.
#
# On Outlook a cleanup category is BOTH tagged with the category (a colored
# Outlook category == our LABEL) AND filed into a same-named FOLDER — Outlook
# keeps categories and folders independent, so the tag stays visible after the
# move. We never add ARCHIVE there: the folder move already removes the mail
# from the inbox, and a trailing archive would re-file it into Archive and undo
# the categorization. On Gmail there are no folders, so cleanup categories just
# LABEL (+ ARCHIVE for Marketing / Cold Email).
#
# category_action values: "label" | "label_archive" | "move_folder"
# (on Outlook "move_folder" expands to LABEL + MOVE_FOLDER)
#
# ``drafts_replies`` marks the ONE preset that the "Auto draft replies" switch
# governs. It carries no DRAFT_EMAIL of its own (D-EM-6: reply drafting is OFF
# for a new mailbox). ``_actions_for_preset`` adds the action only when the
# account's stored ``draft_replies`` is true, so a reset or 'Add defaults'
# keeps the rule and the switch in agreement.
_PRESET_RULES: list[dict[str, Any]] = [
    {"name": "Needs Reply", "instructions": "Emails I need to respond to.",
     "run_on_threads": True, "category_action": "label",
     "drafts_replies": True},
    {"name": "Awaiting Reply", "run_on_threads": True,
     "instructions": "Threads where I've already replied and am now waiting to "
                     "hear back from the other person.",
     "category_action": "label"},
    {"name": "Done", "run_on_threads": True,
     "instructions": "Emails I've already handled or replied to that need no "
                     "further action from me.",
     "category_action": "label"},
    {"name": "FYI", "run_on_threads": True,
     "instructions": "Important emails I should know about, but don't need to "
                     "reply to.",
     "category_action": "label"},
    {"name": "Newsletter",
     "instructions": "Newsletters: regular content from publications, blogs, or "
                     "services I've subscribed to.",
     "category_action": "label", "category_action_ms": "move_folder"},
    {"name": "Marketing",
     "instructions": "Marketing: promotional emails about products, services, "
                     "sales, or offers.",
     "category_action": "label_archive",
     "category_action_ms": "move_folder"},
    {"name": "Calendar",
     "instructions": "Calendar: any email related to scheduling, meeting "
                     "invites, or calendar notifications.",
     "category_action": "label"},
    {"name": "Receipt",
     "instructions": "Receipts: purchase confirmations, payment receipts, "
                     "transaction records or invoices.",
     "category_action": "label", "category_action_ms": "move_folder"},
    {"name": "Notification",
     "instructions": "Notifications: alerts, status updates, or system messages.",
     "category_action": "label", "category_action_ms": "move_folder"},
    {"name": "Cold Email",
     "instructions": "Cold emails: unsolicited sales pitches and outreach from "
                     "people or companies I have no prior relationship with.",
     "category_action": "label_archive",
     "category_action_ms": "move_folder"},
]


def _actions_for_preset(
    preset: dict[str, Any], provider: str, *, draft_replies: bool = False,
) -> list[dict[str, Any]]:
    """Resolve a preset's category_action into concrete actions for a provider.

    On Outlook (``provider == "microsoft"``) the ``category_action_ms`` override
    applies. ``move_folder`` there expands to LABEL **+** MOVE_FOLDER: Outlook
    categories (our LABEL) and folders are independent, so we tag the category
    AND file the mail into the same-named folder (the colored category survives
    the move). No ARCHIVE follows — the folder move already clears the inbox, and
    archiving would re-file the message into Archive. On Gmail (no folders) the
    base ``category_action`` (label-based) is used. ``extra`` actions append.

    ``draft_replies`` is the account's stored "Auto draft replies" choice. A
    preset marked ``drafts_replies`` gets DRAFT_EMAIL only when it is true. The
    default is False, so a caller that does not pass it drafts nothing (D-EM-6).
    """
    name = preset["name"]
    action = preset["category_action"]
    if provider == "microsoft" and preset.get("category_action_ms"):
        action = preset["category_action_ms"]
    actions: list[dict[str, Any]]
    if action == "move_folder":
        # Tag the category first (categories persist across an Outlook move),
        # then file into the folder. No archive (the move already files it).
        actions = [{"type": "LABEL", "label": name},
                   {"type": "MOVE_FOLDER", "label": name}]
    elif action == "label_archive":
        actions = [{"type": "LABEL", "label": name}, {"type": "ARCHIVE"}]
    else:  # "label" (and any unknown value) → categorize only.
        actions = [{"type": "LABEL", "label": name}]
    actions.extend(preset.get("extra", []))
    if draft_replies and preset.get("drafts_replies"):
        actions.append({"type": "DRAFT_EMAIL"})
    return actions


async def _account_provider(db: Any, account_id: str) -> str:
    """The account's mail provider ('gmail' | 'microsoft' | 'imap' | '')."""
    row = (await db.execute(
        text("SELECT provider FROM email_accounts WHERE id = :id"),
        {"id": account_id},
    )).fetchone()
    return (row.provider if row else "") or ""


async def _seed_preset_rules(
    db: Any, account_id: str, provider: str, *, skip_existing: bool,
) -> list[str]:
    """Insert the default inbox-zero rule set for an account; returns the names
    installed. With ``skip_existing`` (the additive 'Add defaults' flow) presets
    whose name already exists are left untouched; otherwise every preset is
    created. The ``provider`` decides whether cleanup categories become folders
    (Outlook) or labels (Gmail). The account's stored "Auto draft replies"
    choice decides whether Needs Reply gets DRAFT_EMAIL. A mailbox with no
    settings row gets none (D-EM-6). Caller commits."""
    draft_replies = await stored_draft_replies(db, account_id)
    existing = (
        {r["name"].lower() for r in await _load_rules(db, account_id)}
        if skip_existing else set()
    )
    # Renamed presets: an account still carrying the OLD rule name must not get
    # the new-name preset installed beside it (two conversation rules for one
    # status). Migration 92 renames stored rules, but 'Add defaults' has to be
    # safe on an un-migrated account too.
    legacy = {"needs reply": {"reply", "to reply"}, "done": {"actioned"}}
    installed: list[str] = []
    for p in _PRESET_RULES:
        key = p["name"].lower()
        if key in existing or existing & legacy.get(key, set()):
            continue
        rid = str(uuid4())
        # Task 5636: the seed at connect and "Add defaults" can run at once.
        # The unique (account_id, name) key then lets one insert win, and the
        # other skips that preset with no error.
        won = (await db.execute(text(
            """INSERT INTO email_rules
                 (id, account_id, name, instructions, run_on_threads)
               VALUES (:id, :aid, :name, :instr, :rot)
               ON CONFLICT (account_id, name) DO NOTHING
               RETURNING id"""
        ), {"id": rid, "aid": account_id, "name": p["name"],
            "instr": p["instructions"],
            "rot": p.get("run_on_threads", False)})).fetchone()
        if won is None:
            continue
        await _replace_actions(
            db, rid,
            [RuleActionModel(**a) for a in _actions_for_preset(
                p, provider, draft_replies=draft_replies)],
        )
        installed.append(p["name"])
    return installed


@router.post("/rules/install-presets")
async def install_preset_rules(
    account_id: str = Query(...),
    user: UserContext = Depends(get_current_user),
):
    """Install the default inbox-zero-style rule set (skips ones already present
    by name). Used by the UI's 'Add defaults' and the assistant's setup flow."""
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous")
        # The account's provider decides whether cleanup categories become
        # folders (Outlook) or labels (Gmail) — inbox-zero parity.
        provider = await _account_provider(db, account_id)
        installed = await _seed_preset_rules(
            db, account_id, provider, skip_existing=True)
        return {"installed": installed,
                "total_presets": len(_PRESET_RULES)}


@router.post("/rules/reset")
async def reset_rules(
    account_id: str = Query(...),
    user: UserContext = Depends(get_current_user),
):
    """Delete ALL of an account's rules and reinstall the default inbox-zero set
    fresh. Provider-aware: on Outlook the cleanup categories file mail into
    folders, on Gmail they label. Backs Settings → 'Reset rules' (the UI guards
    this destructive action behind a confirmation prompt).

    LEARNED PATTERNS SURVIVE. ``email_rule_patterns.rule_id`` is ON DELETE
    CASCADE, so dropping the rules used to silently destroy every correction the
    user had ever made (Fix, auto-learn, label-sync) — months of training gone,
    unrecoverably, behind a dialog that only mentioned rules. Patterns attached
    to a preset are carried across by NAME and re-pointed at the reseeded rule's
    new id. Patterns belonging to a custom rule the user is deleting here are
    genuinely gone with it, which is the expected meaning of 'reset'.
    """
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous")
        provider = await _account_provider(db, account_id)
        # Snapshot the learned patterns keyed by their rule's NAME — the reseed
        # mints fresh UUIDs, so the name is the only stable join.
        saved = (await db.execute(text(
            """SELECT r.name AS rule_name, p.pattern_type, p.value, p.exclude,
                      p.source, p.reason, p.approved_at, p.rejected_at
                 FROM email_rule_patterns p
                 JOIN email_rules r ON r.id = p.rule_id
                WHERE p.account_id = :aid"""
        ), {"aid": account_id})).fetchall()

        # Drop every existing rule (actions cascade) before reseeding so stale
        # label-only rules are replaced by the current provider-aware defaults.
        await db.execute(
            text("DELETE FROM email_rules WHERE account_id = :aid"),
            {"aid": account_id})
        installed = await _seed_preset_rules(
            db, account_id, provider, skip_existing=False)

        restored = 0
        if saved:
            new_ids = {
                (r["name"] or "").lower(): r["id"]
                for r in await _load_rules(db, account_id)
            }
            for s in saved:
                rid = new_ids.get((s.rule_name or "").lower())
                if not rid:
                    continue  # belonged to a custom rule the reset removed
                await db.execute(text(
                    # Carry the review state across. Resetting the RULES
                    # must not silently un-approve patterns the user has
                    # already confirmed — nor resurrect ones they rejected.
                    """INSERT INTO email_rule_patterns
                         (account_id, rule_id, pattern_type, value, exclude,
                          source, reason, approved_at, rejected_at)
                       VALUES (:aid, :rid, :ptype, :val, :excl, :src, :reason,
                               :approved, :rejected)
                       ON CONFLICT DO NOTHING"""
                ), {"aid": account_id, "rid": rid, "ptype": s.pattern_type,
                    "val": s.value, "excl": s.exclude, "src": s.source,
                    "reason": s.reason, "approved": s.approved_at,
                    "rejected": s.rejected_at})
                restored += 1
        return {"installed": installed, "total_presets": len(_PRESET_RULES),
                "reset": True, "patterns_restored": restored}


async def _replace_actions(db: Any, rule_id: str, actions: list[RuleActionModel]) -> None:
    await db.execute(text("DELETE FROM email_actions WHERE rule_id = :rid"),
                     {"rid": rule_id})
    for a in actions:
        await db.execute(text(
            """INSERT INTO email_actions
                 (rule_id, type, label, subject, content, to_address,
                  cc_address, bcc_address, url, delay_minutes, attachments,
                  label_ai, content_manual)
               VALUES (:rid, :type, :label, :subject, :content, :to_addr,
                       :cc, :bcc, :url, :delay, CAST(:attachments AS JSONB),
                       :label_ai, :content_manual)"""
        ), {"rid": rule_id, "type": a.type, "label": a.label, "subject": a.subject,
            "content": a.content, "to_addr": a.to_address, "cc": a.cc_address,
            "bcc": a.bcc_address, "url": a.url,
            "delay": a.delay_minutes,
            "label_ai": bool(a.label_ai),
            "content_manual": bool(a.content_manual),
            "attachments": json.dumps([
                att.model_dump() for att in (a.attachments or [])
            ])})


async def stored_draft_replies(db: Any, account_id: str) -> bool:
    """The account's stored "Auto draft replies" choice.

    A mailbox with no settings row, or a NULL in the column, reads False:
    reply drafting is OFF until a member turns it on (D-EM-6). For a NEW
    mailbox this is the answer ``GET /assistant/settings`` gives. A legacy
    mailbox with no row can differ, see ``reply_rule_drafts``.
    """
    row = (await db.execute(text(
        "SELECT draft_replies FROM email_assistant_settings "
        "WHERE account_id = :aid"
    ), {"aid": account_id})).fetchone()
    # ``is True``, not ``bool()``: only a stored true turns drafting on.
    return getattr(row, "draft_replies", None) is True


#: The providers whose mailbox runs no background write until the member
#: chooses Auto-run (WS-17 EM-G11c2, ``email_app_master_plan.md``
#: §12.3.13.7). For these, a missing settings row reads OFF. Outlook and IMAP
#: keep the old read, ON, so a live mailbox does not stop.
#:
#: Owner 2026-12-08 (task 5636): the default rules run by default. For an org
#: that ``EMAIL_DEFAULT_RULES_ORGS`` lists, this set no longer applies, and a
#: Gmail mailbox with no row reads ON too. A stored value still wins.
AUTO_RUN_OFF_WITHOUT_ROW = frozenset({"gmail"})


def default_rules_on(org: object = None) -> bool:
    """True when ``EMAIL_DEFAULT_RULES_ORGS`` names *org*. THE reader.

    Task 5636 (owner 2026-12-08, §12.3.13.7). For a listed org, a mailbox
    gets the preset rules once after its first sync
    (:func:`seed_default_rules_once`), and a Gmail mailbox with no settings
    row reads Auto-run ON (:func:`auto_run_on`). The value is a comma list
    of organization ids, or ``*`` for each one. Empty means off, the
    default, and nothing changes. It reads the settings at each call, so a
    flag reload applies a change with no restart. *org* defaults to the bound
    tenant. No request field reaches this function (R5). It fails closed: a
    fault, or no org under a list of ids, reads as off.
    """
    try:
        from acb_common import get_settings
        from acb_common.assistant_profile import _parse_orgs

        orgs = _parse_orgs(
            str(getattr(get_settings(), "email_default_rules_orgs", "") or ""),
            star=True)
        if not orgs or "*" in orgs:
            return bool(orgs)
        if org is None:
            from acb_common.db import current_tenant

            org = current_tenant()
        return str(org or "").strip().lower() in orgs
    except Exception:
        return False


async def auto_run_on(db: Any, account_id: str) -> bool:
    """The account's "Run rules automatically on new mail" choice.

    🔴 **The ONE reader of ``email_assistant_settings.auto_run``** (WS-17
    EM-G11c2, §12.3.13.7). Four callers use it: the rule run of each sync
    cycle (``scheduler_hooks.auto_run_rules_for_account``), the Reply Zero
    backfill, the cleanup sweep of each sync cycle and
    ``GET /email/assistant/settings``. The GET must give the same answer,
    because the settings screen and the agent tool PUT its body back. A
    different answer there would store ON for a member who chose nothing.

    - A stored row gives its stored value, with or without the flag. So a
      member's OFF stays OFF (D-EM-75).
    - A missing row gives OFF for a provider in
      :data:`AUTO_RUN_OFF_WITHOUT_ROW` (Gmail), and ON for the others.
      Task 5636: for an org that ``EMAIL_DEFAULT_RULES_ORGS`` lists, a
      missing row gives ON for every provider.
    - A missing mailbox gives OFF, so a failed read writes nothing.

    The read joins ``email_accounts``, so it runs under the RLS of the bound
    tenant and needs no organization argument. The org of the flag comes from
    the stored row, never from a request.
    """
    row = (await db.execute(text(
        "SELECT a.provider, a.organization_id, s.auto_run, "
        "s.account_id AS settings_row "
        "FROM email_accounts a "
        "LEFT JOIN email_assistant_settings s ON s.account_id = a.id "
        "WHERE a.id = :aid"
    ), {"aid": account_id})).fetchone()
    if row is None:
        return False
    if getattr(row, "settings_row", None) is None:
        if (getattr(row, "provider", "") or "") not in AUTO_RUN_OFF_WITHOUT_ROW:
            return True
        org = getattr(row, "organization_id", None)
        return bool(org) and default_rules_on(str(org))
    # ``is True``: only a stored true runs the background writes.
    return getattr(row, "auto_run", None) is True


async def seed_presets_once(db: Any, account_id: str) -> list[str] | None:
    """Give a mailbox the preset rules ONE time (task 5636). Caller commits.

    The one writer of ``email_accounts.preset_rules_seeded_at`` (migration
    656). It CLAIMS first: one ``UPDATE ... WHERE preset_rules_seeded_at IS
    NULL RETURNING``. Postgres lets one transaction win that row, so the
    loop, the webhook and a manual sync never seed twice. The seed runs in
    the same transaction, so a failed seed rolls the claim back. Then:

    - a stamped mailbox returns ``None`` and changes nothing, so a member who
      deleted the rules after the seed never gets them again;
    - a mailbox with any rule, or with a rule run in its log
      (:func:`ran_rules_before`, which leaves out the Email Cleaner rows),
      gets the stamp only, and returns ``[]``;
    - a mailbox with no rule gets ``_seed_preset_rules(skip_existing=True)``
      and the stamp, and returns the names installed.

    It runs no rule. The automatic run acts on mail received after the first
    rule only, and never on history (``runner._NEW_MAIL_ONLY``). D-EM-6
    holds: ``_seed_preset_rules`` adds DRAFT_EMAIL only when the member
    turned on reply drafts. The flag check belongs to the caller
    (:func:`seed_default_rules_once`). The backfill script calls this one
    directly.
    """
    row = (await db.execute(text(
        "UPDATE email_accounts SET preset_rules_seeded_at = now() "
        "WHERE id = :aid AND preset_rules_seeded_at IS NULL "
        "RETURNING provider"
    ), {"aid": account_id})).fetchone()
    if row is None:
        return None
    has_rule = (await db.execute(text(
        "SELECT 1 FROM email_rules WHERE account_id = :aid LIMIT 1"
    ), {"aid": account_id})).fetchone()
    if has_rule:
        return []
    # A mailbox that ran a rule before, and has none now, was emptied by its
    # member before the mark existed. It gets the mark only (task 5636,
    # review P2).
    if await ran_rules_before(db, account_id):
        return []
    return await _seed_preset_rules(
        db, account_id, getattr(row, "provider", "") or "",
        skip_existing=True)


#: The names that the Email Cleaner gives its log rows, as LIKE patterns.
#: ``cleanup.CLEANER_LOG_NAME`` is the name today. "Inbox Cleaner" is the name
#: of the same writer before 2026-07-20, and old rows keep it.
_CLEANER_LOG_PATTERNS = ("Email Cleaner · %", "Inbox Cleaner · %")


async def ran_rules_before(db: Any, account_id: str) -> bool:
    """True when the log of the mailbox holds a row that is not a Cleaner row.

    The ONE reader of "this mailbox ran rules before" (task 5759). Its two
    callers are :func:`seed_presets_once` and the dry run of
    ``scripts/seed_default_email_rules.py``, so the dry run and the seed agree.

    A rule delete keeps the log, because ``email_executed_rules.rule_id`` is
    ON DELETE SET NULL. So a row of a deleted member rule tells that the
    member emptied the rules. The Email Cleaner also writes to this log
    (``cleanup.py``), with no rule. Its rows are not a member's choice, and
    11 mailboxes in production got the mark and no rules from them.

    It leaves out a row only when ALL the fixed values of the Cleaner insert
    match: no rule id, no match source, the actions ``["LABEL"]`` and a
    Cleaner name. A member rule writes its ``match_source`` (``pattern``,
    ``static`` or ``ai``) on each applied row, so a deleted rule with a
    Cleaner-like name still counts. A row with no rule name ("No rule
    matched") still counts, because the sync runs rules only when the mailbox
    has one. ``IS NOT TRUE`` keeps a row whose name is NULL.
    """
    return (await db.execute(text(
        "SELECT 1 FROM email_executed_rules WHERE account_id = :aid "
        "AND (rule_id IS NULL AND match_source IS NULL "
        "     AND actions_taken = CAST('[\"LABEL\"]' AS jsonb) "
        "     AND (rule_name LIKE :cl1 OR rule_name LIKE :cl2)) IS NOT TRUE "
        "LIMIT 1"
    ), {"aid": account_id, "cl1": _CLEANER_LOG_PATTERNS[0],
        "cl2": _CLEANER_LOG_PATTERNS[1]})).fetchone() is not None


async def seed_default_rules_once(db: Any, account_id: str) -> list[str] | None:
    """The seed at connect (task 5636). Caller commits.

    It acts only when ``EMAIL_DEFAULT_RULES_ORGS`` lists the org of the
    mailbox, the first sync is done (``initial_sync_done``) and the mailbox
    has no stamp. Then it calls :func:`seed_presets_once`. Otherwise it
    returns ``None`` and writes nothing, so with the flag off nothing
    changes. The first read takes no lock, so a stamped mailbox costs one
    plain read on each cycle.
    """
    row = (await db.execute(text(
        "SELECT organization_id, initial_sync_done, preset_rules_seeded_at "
        "FROM email_accounts WHERE id = :aid"
    ), {"aid": account_id})).fetchone()
    if (row is None or not getattr(row, "initial_sync_done", False)
            or getattr(row, "preset_rules_seeded_at", None) is not None):
        return None
    org = getattr(row, "organization_id", None)
    if not org or not default_rules_on(str(org)):
        return None
    return await seed_presets_once(db, account_id)


def proposes_only(rule: dict[str, Any]) -> bool:
    """True for a rule with ``automated=false`` (WS-17 EM-G11c2, G5).

    ``create_rule`` promises such a rule "proposes for approval". So the
    runner logs it as a PENDING row in the History and changes nothing in
    the mailbox. The member approves it there
    (``POST /email/rules/history/{id}/approve``). A rule dict with no
    ``automated`` key keeps the old behaviour and applies.
    """
    return rule.get("automated", True) is False


# The rule that the "Auto draft replies" switch governs.
# ``sync_draft_reply_action`` edits it and ``reply_rule_drafts`` reads it, so
# both name it from here. The names cover the renames of migration 92.
_REPLY_SYSTEM_TYPES = ("REPLY", "TO_REPLY")
_REPLY_RULE_NAMES = ("needs reply", "reply", "to reply")


def _is_reply_rule(rule: dict[str, Any]) -> bool:
    return (
        (rule.get("system_type") or "").upper() in _REPLY_SYSTEM_TYPES
        or (rule.get("name") or "").strip().lower() in _REPLY_RULE_NAMES
    )


async def reply_rule_drafts(db: Any, account_id: str) -> bool:
    """True when a reply rule of the account carries a DRAFT_EMAIL action.

    This is what the engine does: a rule runs its own actions and never reads
    the setting. The GET answers this for a mailbox with NO settings row, and
    ``generate_writing_style`` stores it when it creates the row (D-EM-6, EM-T7
    fix round 1). A mailbox from before D-EM-6 got DRAFT_EMAIL from the old
    presets, so its switch reads ON until a member changes it. A new mailbox
    has no rules, so it reads False. The caller holds the tenant session and
    has proved the owner.
    """
    row = (await db.execute(text(
        """SELECT EXISTS (
             SELECT 1
               FROM email_rules r
               JOIN email_actions a ON a.rule_id = r.id
              WHERE r.account_id = :aid
                AND (UPPER(COALESCE(r.system_type, '')) = ANY(:types)
                     OR LOWER(BTRIM(r.name)) = ANY(:names))
                AND UPPER(a.type) = 'DRAFT_EMAIL'
           ) AS drafts"""
    ), {"aid": account_id, "types": list(_REPLY_SYSTEM_TYPES),
        "names": list(_REPLY_RULE_NAMES)})).fetchone()
    return getattr(row, "drafts", None) is True


async def sync_draft_reply_action(db: Any, account_id: str, enabled: bool) -> bool:
    """Mirror inbox-zero's ``enableDraftRepliesAction``: the "Auto draft replies"
    toggle adds (or removes) a ``DRAFT_EMAIL`` action on the account's "Reply"
    rule. With the action present, Reply mail gets an AI draft during the
    normal rule run (gated by ``draft_confidence``); without it, no draft —
    exactly how inbox-zero couples auto-drafting to the Reply system rule.

    Returns True if the rule's actions changed. No-ops (returns False) when the
    account has no "Reply" rule, or the action is already in the desired
    state. Caller commits.
    """
    rules = await _load_rules(db, account_id)
    target = next((r for r in rules if _is_reply_rule(r)), None)
    if not target:
        return False
    actions = target["actions"]
    has_draft = any((a.get("type") or "").upper() == "DRAFT_EMAIL" for a in actions)
    if enabled == has_draft:
        return False
    if enabled:
        actions = [*actions, {"type": "DRAFT_EMAIL"}]
    else:
        actions = [a for a in actions
                   if (a.get("type") or "").upper() != "DRAFT_EMAIL"]
    await _replace_actions(
        db, target["id"], [RuleActionModel(**a) for a in actions])
    return True


async def _zone_of(db: Any, member: str) -> Any:
    """The time zone of *member*. An end date is a day on that clock."""
    from gateway.reminders.loop import member_day

    return (await member_day(db, member)).tz


async def _insert_rule(db: Any, req: RuleModel, member: str) -> str:
    """Insert a rule + its actions; returns the new rule id. Caller commits."""
    rule_id = str(uuid4())
    once = req.one_time is True
    end = None
    if req.expires_on is not None:
        end = rule_once.end_of(req.expires_on, await _zone_of(db, member))
    elif once and "expires_on" not in req.model_fields_set:
        end = rule_once.default_end(await _zone_of(db, member))
    rule_once.refuse({**req.model_dump(), "one_time": once, "expires_at": end})
    await db.execute(text(
        """INSERT INTO email_rules
             (id, account_id, name, instructions, enabled, automated,
              run_on_threads, conditional_operator, from_pattern, to_pattern,
              subject_pattern, body_pattern, system_type,
              one_time, expires_at, armed_at)
           VALUES (:id, :aid, :name, :instr, :enabled, :auto, :rot, :op,
                   :fp, :tp, :sp, :bp, :st, :once, :ends, :armed)"""
    ), {"id": rule_id, "aid": req.account_id, "name": req.name,
        "instr": req.instructions, "enabled": req.enabled,
        "auto": req.automated, "rot": req.run_on_threads,
        "op": req.conditional_operator,
        "fp": req.from_pattern, "tp": req.to_pattern, "sp": req.subject_pattern,
        "bp": req.body_pattern, "st": req.system_type, "once": once, "ends": end,
        "armed": datetime.now(UTC) if once else None})
    await _replace_actions(db, rule_id, req.actions)
    return rule_id


def refuse_move_into_sent(actions: Any) -> None:
    """422 when an action moves mail into Sent or Drafts (H-395).

    Called by every rule SAVE (create, update, batch, generate). It is not in
    ``_replace_actions``, because the Reply toggle also calls that function
    on a rule saved before this check, and the toggle must keep working.
    """
    from email_ingestion.providers.base import move_refusal

    for a in actions or []:
        get = a.get if isinstance(a, dict) else (lambda k, _a=a: getattr(_a, k, None))
        if (get("type") or "").upper() != "MOVE_FOLDER":
            continue
        refusal = move_refusal(get("label"))
        if refusal:
            raise HTTPException(status_code=422, detail=refusal)


@router.post("/rules")
async def create_rule(
    req: RuleModel,
    user: UserContext = Depends(get_current_user),
):
    """Create an assistant rule with its actions."""
    refuse_move_into_sent(req.actions)
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
        rule_id = await _insert_rule(db, req, user.email or "anonymous")
        rules = await _load_rules(db, req.account_id)
        return next((r for r in rules if r["id"] == rule_id), {"id": rule_id})


_GEN_TEXT_FIELDS = ("label", "to_address", "subject", "content", "url")


class _NotText(ValueError):
    """A field of a generated action that is not a string or a number."""


def _gen_text(value: Any) -> str | None:
    """A text field of a generated action, as the route saves it.

    The model can answer a number where the route wants a string. So a number
    becomes its text, and an object, a list or a bool refuses the action (EM-T13a
    review round 1). A 422 on one spec once saved the specs before it."""
    if value is None or value == "":
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise _NotText(type(value).__name__)
    return str(value) or None


_GEN_ACTION_TYPES = {
    "ARCHIVE", "LABEL", "MARK_READ", "STAR", "MARK_SPAM", "TRASH",
    "MOVE_FOLDER", "REPLY", "FORWARD", "DRAFT_EMAIL", "CALL_WEBHOOK",
    # "Notify me". Its label is "push" (task 6997), or "normal" or "urgent"
    # for WhatsApp (WS-59 RE-5).
    "NOTIFY_ME",
}


#: The words of the generator prompt about NOTIFY_ME. They go in only when
#: "Tell me on WhatsApp" is available to the member (review of RE-5, P1-4).
_GEN_NOTIFY_ME_TEXT = (
    "NOTIFY_ME tells the mailbox owner about the email on WhatsApp. Its "
    'label is "urgent" when the user says urgent, else "normal". It '
    "never messages anyone else. 'tell me on WhatsApp' → NOTIFY_ME.\n"
)


#: The same words for the web push (task 6997).
_GEN_PUSH_TEXT = (
    "NOTIFY_ME with the label \"push\" sends the mailbox owner a notification "
    "on their phone or browser. It never messages anyone else. 'notify me', "
    "'tell me', 'alert me' or 'nudge me' → NOTIFY_ME with the label push.\n"
)


def _gen_once_text(today: date) -> str:
    """The words of the generator prompt about one-time rules (task 7002)."""
    return (
        '"one_time" is true when the user waits for ONE email: \'once\', \'the next '
        "time', 'the next email', 'when X replies', 'when the invoice arrives'. It is "
        "false for 'always', 'every time', 'whenever', 'each', and for any description "
        "of a kind of mail with no such word. When you are not sure, use false.\n"
        '"expires_on" is the last day of the rule as YYYY-MM-DD, only when the user '
        "names an end such as 'until Friday' or 'this week'. Today is "
        f"{today.isoformat()}, a {today.strftime('%A')}. Else leave it out.\n"
    )


async def _today_of(user: Any) -> date:
    """The day of the member. The UTC day when the read fails."""
    try:
        async with _tenant_session() as db:
            return datetime.now(await _zone_of(db, user.email or "anonymous")).date()
    except Exception as exc:
        _log.warning("email.generate_rules_day_failed", error=type(exc).__name__)
        return datetime.now(UTC).date()


def _gen_day(value: Any, today: date) -> date | None:
    """``expires_on`` of a generated rule. A day that passed, or no day, is None."""
    try:
        day = date.fromisoformat(str(value or "").strip())
    except ValueError:
        return None
    return day if day >= today else None


async def _push_available(
    user: Any, account_id: str, *, whatsapp: bool = False,
) -> tuple[bool, bool, bool]:
    """``(available, device, own)`` of the "Notify me" push for *user* on the
    mailbox *account_id* (task 6997). Only the owner's own mailbox can ring.
    *whatsapp* is True when WhatsApp is available, and ``own`` binds it too
    (task 7046)."""
    from gateway.reach import mail_push

    org = str(getattr(user, "organization_id", None) or "")
    try:
        available, device = await mail_push.status(org, user.email)
        if (available or whatsapp) and not await mail_push.own_mailbox(
                org, user.email, account_id):
            return False, False, False
        return available, device, True
    except Exception as exc:
        _log.warning("email.generate_rules_push_status_failed",
                     error=type(exc).__name__)
        return False, False, True


async def _notify_me_available(user: Any) -> tuple[bool, bool]:
    """``(available, linked)`` of "Tell me on WhatsApp" for *user* (RE-5)."""
    from gateway.reach import requests as reach_requests

    try:
        return await reach_requests.reach_status(
            str(getattr(user, "organization_id", None) or ""), user.email)
    except Exception as exc:
        _log.warning("email.generate_rules_reach_status_failed",
                     error=type(exc).__name__)
        return False, False


async def _may_nudge(user: Any) -> bool:
    """True when *user* said yes to WhatsApp nudges (WN-1). A failed read is
    a no, so no rule is saved that never rings."""
    from gateway.reach import requests as reach_requests

    try:
        return await reach_requests.may_nudge(
            str(getattr(user, "organization_id", None) or ""), user.email)
    except Exception as exc:
        _log.warning("email.generate_rules_consent_failed", error=type(exc).__name__)
        return False


#: What the member reads when a rule asks for "Notify me" and nothing can
#: deliver it yet. No rule is saved then: a rule that never rings is worse.
_NOTIFY_FIRST_PUSH = (
    "Nothing was saved. Turn on notifications in My Profile first, on the phone or "
    "browser that you use. Then create the rule again.")
_NOTIFY_FIRST_WHATSAPP = (
    "Nothing was saved. Link WhatsApp in My Profile first. Then create the rule again.")
_NOTIFY_FIRST_START = branded(
    "Nothing was saved. Send START to Metorite on WhatsApp first. Then create the rule again.")
_NOTIFY_NOT_OWN = (
    "Nothing was saved. This is a shared mailbox. A notification works only in a "
    "mailbox of your own.")


async def _generate_for(
    user: Any, prompt: str, account_id: str,
) -> tuple[list[dict[str, Any]], str | None]:
    """The specs of *prompt* and an error for the member. "Notify me" goes to a
    channel that can deliver. With a channel that is available and none that can
    deliver, a "Notify me" rule gives no spec, and the error names the step."""
    wa_on, linked = await _notify_me_available(user)
    wa_yes = linked and await _may_nudge(user)
    push_on, device, own = await _push_available(user, account_id, whatsapp=wa_on)
    if not own:  # a shared mailbox tells nobody, on no channel (task 7046)
        wa_on = linked = wa_yes = False
    blocked = (push_on or wa_on or not own) and not (wa_yes or device)
    specs = await _llm_generate_rules(
        prompt, today=await _today_of(user), notify_me=wa_yes or (blocked and wa_on), push=device or (blocked and (push_on or not own)))
    if not specs:
        return [], "Couldn't turn that into a rule — try rephrasing."
    if blocked and any(a.get("type") == "NOTIFY_ME"
                       for s in specs for a in s.get("actions") or []):
        if push_on:
            return [], _NOTIFY_FIRST_PUSH
        if not wa_on:
            return [], _NOTIFY_NOT_OWN
        return [], _NOTIFY_FIRST_START if linked else _NOTIFY_FIRST_WHATSAPP
    return specs, None


async def _llm_generate_rules(prompt: str, *, today: date | None = None,
                              notify_me: bool = False,
                              push: bool = False) -> list[dict[str, Any]]:
    """Turn a natural-language rule description (one or several, often a bullet
    list) into structured rule specs — inbox-zero's plain-text → rules flow.

    Returns a list of dicts shaped like RuleModel (minus account_id). Best
    effort: returns [] if the LLM is unavailable or nothing parses.

    *notify_me* offers NOTIFY_ME on WhatsApp to the model, and *push* offers
    it as a web push. :func:`_generate_for` picks both (RE-5, task 6997). With
    neither, the prompt does not name it, and an answer that holds it drops it."""
    try:
        action_names = ("ARCHIVE, LABEL, MARK_READ, STAR, MARK_SPAM, TRASH, "
                        "MOVE_FOLDER, REPLY, FORWARD, DRAFT_EMAIL, CALL_WEBHOOK"
                        + (", NOTIFY_ME" if notify_me or push else ""))
        sys_prompt = (
            "You convert a user's plain-English description of email rules into "
            "structured automation rules. The user may describe several rules "
            "(often one per line/bullet). Output ONLY a JSON object "
            '{"rules": [ ... ]} where each element is:\n'
            '{"name": "<short name>", "instructions": "<the AI-matched condition '
            'in plain English, or empty if purely static>", "from_pattern": '
            '"<sender substring/email, or empty>", "subject_pattern": "<subject '
            'substring, or empty>", "conditional_operator": "AND"|"OR", '
            '"one_time": true|false, "expires_on": "<YYYY-MM-DD, or empty>", '
            '"actions": [{"type": "<ACTION>", "label": "<label or folder, if '
            'LABEL/MOVE_FOLDER>", "to_address": "<for FORWARD>", "subject": '
            '"<optional>", "content": "<optional draft text; leave empty to let '
            'the AI write it>", "url": "<for CALL_WEBHOOK>"}]}\n'
            f"ACTION must be one of: {action_names}.\n"
            + (_GEN_NOTIFY_ME_TEXT if notify_me else "")
            + (_GEN_PUSH_TEXT if push else "")
            + _gen_once_text(today or datetime.now(UTC).date())
            + "Rules of thumb: 'label X as Y' → LABEL with label Y; 'archive' → "
            "ARCHIVE; 'forward to a@b.com' → FORWARD to_address a@b.com; 'draft a "
            "reply' → DRAFT_EMAIL; 'reply with …' → REPLY content. Prefer an AI "
            "`instructions` condition for fuzzy intent; use from_pattern/"
            "subject_pattern only for literal sender/subject text. Keep names "
            'short. Omit empty fields. Output {"rules": []} if nothing parses.'
        )
        # Rule authoring is quality-sensitive generation → powerful tier; JSON
        # forced. A judgement job: the model thinks first, so the cap holds
        # the thinking and several rules (task 1128).
        data, _content, _used = await _llm_json(
            "tier-powerful",
            [{"role": "system", "content": sys_prompt + "\n\n" + voice_prompt("title", json=True)},
             {"role": "user", "content": prompt[:4000]}],
            max_tokens=8000,
            feature="rules_generate",
            job="judgement",
        )
        rules = data.get("rules") if isinstance(data, dict) else data
        got = _normalize_generated_rules(rules, today)
        return _fit_notify_me(got, whatsapp=notify_me, push=push)
    except Exception as exc:  # noqa: BLE001
        _log.warning("email.generate_rules_failed", error=str(exc)[:200])
        return []


def _fit_notify_me(specs: list[dict[str, Any]], *, whatsapp: bool,
                   push: bool) -> list[dict[str, Any]]:
    """*specs* with each NOTIFY_ME on a channel that the member has. With no
    channel the action goes, and a spec left with no action goes too."""
    out = []
    for spec in specs:
        actions = []
        for a in spec.get("actions") or []:
            if a.get("type") == "NOTIFY_ME":
                label = str(a.get("label") or "").strip().lower()
                if not whatsapp and not push:
                    continue
                if push and (not whatsapp or label not in ("normal", "urgent")):
                    a = {**a, "label": "push"}
                elif label == "push":  # no push here, so WhatsApp takes it
                    a = {**a, "label": "normal"}
            actions.append(a)
        if actions:
            out.append({**spec, "actions": actions})
    return out


def _normalize_generated_rules(
    data: Any, today: date | None = None,
) -> list[dict[str, Any]]:
    """Validate/sanitize the LLM's JSON into rule specs (pure; unit-tested).

    Drops specs without a name or any valid action; clamps action types to the
    supported set; normalizes the conditional operator to AND/OR."""
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        return []
    out: list[dict[str, Any]] = []
    for spec in data:
        if not isinstance(spec, dict) or not str(spec.get("name") or "").strip():
            continue
        actions: list[dict[str, Any]] = []
        for a in spec.get("actions") or []:
            if not isinstance(a, dict):
                continue
            atype = str(a.get("type", "")).upper()
            if atype not in _GEN_ACTION_TYPES:
                continue
            try:
                fields = {f: _gen_text(a.get(f)) for f in _GEN_TEXT_FIELDS}
            except _NotText:
                continue
            actions.append({"type": atype, **fields})
        if not actions:
            continue
        op = str(spec.get("conditional_operator", "AND")).upper()
        day = _gen_day(spec.get("expires_on"), today or datetime.now(UTC).date())
        out.append({
            "name": str(spec["name"]).strip()[:60],
            "instructions": (str(spec.get("instructions") or "")).strip() or None,
            "from_pattern": (str(spec.get("from_pattern") or "")).strip() or None,
            "subject_pattern": (str(spec.get("subject_pattern") or "")).strip() or None,
            "conditional_operator": "OR" if op == "OR" else "AND",
            "actions": actions,
            **({"one_time": True} if spec.get("one_time") is True else {}),
            **({"expires_on": day.isoformat()} if day else {}),
        })
    return out


@router.get("/rules/policies")
async def rule_policies(
    account_id: str = Query(...),
    user: UserContext = Depends(get_current_user),
):
    """Everything ELSE that acts on this mailbox, for display on the Rules
    screen: the cold-email blocker mode, sender-disposition counts (the
    Cleaner's standing per-sender policy), and the provider-native inbox rules
    (Outlook message rules) — including which of those we created ourselves
    (``managed``: its id is recorded on a sender row as the block filter).

    Read-only. The provider listing is best-effort: no scope / consumer MSA /
    auth failure degrade to ``provider_rules_supported: false`` rather than
    failing the screen — the local policies still render.
    """
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous", level="send")
        cb_row = (await db.execute(text(
            "SELECT cold_email_blocker FROM email_assistant_settings "
            "WHERE account_id = :aid"
        ), {"aid": account_id})).fetchone()
        cold = ((cb_row.cold_email_blocker if cb_row else None) or "OFF").upper()

        disp_rows = (await db.execute(text(
            """SELECT status, COUNT(*) AS n,
                      COUNT(auto_archive_filter_id) AS filters
               FROM email_newsletters WHERE account_id = :aid
               GROUP BY status"""
        ), {"aid": account_id})).fetchall()
        dispositions = {r.status: int(r.n) for r in disp_rows}
        filters_active = sum(int(r.filters) for r in disp_rows)
        managed_rows = (await db.execute(text(
            """SELECT auto_archive_filter_id AS fid FROM email_newsletters
               WHERE account_id = :aid AND auto_archive_filter_id IS NOT NULL"""
        ), {"aid": account_id})).fetchall()
        managed_ids = {r.fid for r in managed_rows}

        provider_rules: list[dict[str, Any]] = []
        supported = False
        try:
            async with provider_session(
                db, user.email or "anonymous", account_id=account_id,
                require_auth=False,
            ) as sess:
                if sess.authed:
                    provider_rules = [
                        {**r, "managed": r.get("id") in managed_ids}
                        for r in await sess.provider.list_filters()
                    ]
                    supported = True
        except Exception as exc:  # noqa: BLE001
            # Display-only extra — never fail the screen over it, but the
            # session may be mid-transaction after a provider error. The
            # rollback ends this transaction (and with it the tenant GUC);
            # nothing below touches the DB again, and the wrapper's exit
            # commit closes out an empty transaction.
            await db.rollback()
            _log.warning("email.rule_policies_provider_failed",
                         account_id=account_id, error=str(exc)[:200])
        return {
            "cold_email_blocker": cold,
            "dispositions": dispositions,
            "filters_active": filters_active,
            "provider_rules": provider_rules,
            "provider_rules_supported": supported,
        }


class RuleGenerateRequest(BaseModel):
    account_id: str
    prompt: str


class GeneratedRuleSpec(BaseModel):
    """One rule as ``_normalize_generated_rules`` makes it, with no account."""
    model_config = ConfigDict(extra="forbid")

    name: str
    instructions: str | None = None
    from_pattern: str | None = None
    subject_pattern: str | None = None
    conditional_operator: str = "AND"
    actions: list[RuleActionModel]
    one_time: bool = False
    expires_on: date | None = None


class RuleBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: str
    rules: list[GeneratedRuleSpec] = Field(min_length=1, max_length=50)


async def _insert_specs(
    db: Any, account_id: str, specs: list[dict[str, Any]], member: str,
) -> list[str]:
    """Insert each spec as a rule of ``account_id``. Caller commits, so the
    caller's one session makes the list all or nothing."""
    created_ids: list[str] = []
    for spec in specs:
        refuse_move_into_sent(spec.get("actions"))
        model = RuleModel(
            account_id=account_id,
            name=spec["name"],
            instructions=spec.get("instructions"),
            from_pattern=spec.get("from_pattern"),
            subject_pattern=spec.get("subject_pattern"),
            conditional_operator=spec.get("conditional_operator", "AND"),
            actions=[RuleActionModel(**a) for a in spec["actions"]],
            one_time=spec.get("one_time") is True,
            **({"expires_on": spec["expires_on"]} if spec.get("expires_on") else {}),
        )
        created_ids.append(await _insert_rule(db, model, member))
    return created_ids


@router.get("/rules/notify-channels")
async def notify_channels(
    account_id: str | None = None, user: UserContext = Depends(get_current_user),
) -> dict[str, bool]:
    """The channels of "Notify me" for the signed-in member (task 6997).

    ``available`` and ``linked`` are WhatsApp (``reach_status``). ``linked`` is
    True only with the member's yes to nudges, and ``whatsapp_needs_yes`` is
    True when the phone is linked and the yes is missing (WN-1). And
    ``push_available`` and ``push_device`` are the web push. The Rules UI
    reads it to offer the action. It takes the member from the session only.
    With *account_id*, both are off for a mailbox that is not the member's own,
    and ``own_mailbox`` says so (task 7046). ``auto_run`` is False when the rules of the
    member's own mailbox do not run on new mail, so no rule can ring."""
    from gateway.reach import mail_push
    from gateway.reach import requests as reach_requests

    org = str(getattr(user, "organization_id", None) or "")
    account_id = await resolve_account_filter(None, account_id, user.email or "anonymous")
    available, linked = await reach_requests.reach_status(org, user.email)
    needs_yes = linked and not await reach_requests.may_nudge(org, user.email or "")
    push_available, push_device = await mail_push.status(org, user.email)
    own = account_id is None or await mail_push.own_mailbox(org, user.email, account_id)
    auto_run = True
    if account_id is not None and own:
        async with _tenant_session() as db:
            auto_run = await auto_run_on(db, account_id)
    return {"available": available and own, "linked": linked and own and not needs_yes,
            "whatsapp_needs_yes": needs_yes and own, "own_mailbox": own, "auto_run": auto_run,
            "push_available": push_available and own, "push_device": push_device and own}


@router.post("/rules/generate")
async def generate_rules(
    req: RuleGenerateRequest,
    user: UserContext = Depends(get_current_user),
):
    """Create rule(s) from a plain-English description (inbox-zero's prompt flow).

    The text may describe several rules at once; each is turned into a
    structured rule and created. Returns the created rules."""
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
    if not (req.prompt or "").strip():
        return {"created": [], "error": "Describe at least one rule."}
    # The status reads open sessions of their own, and the model call holds none.
    specs, error = await _generate_for(user, req.prompt, req.account_id)
    if error:
        return {"created": [], "error": error}
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
        created_ids = await _insert_specs(
            db, req.account_id, specs, user.email or "anonymous")
        rules = await _load_rules(db, req.account_id)
        created = [r for r in rules if r["id"] in set(created_ids)]
        return {"created": created}


@router.post("/rules/generate/preview")
async def preview_generated_rules(
    req: RuleGenerateRequest,
    user: UserContext = Depends(get_current_user),
):
    """The specs of a plain-English description, and NO save (EM-T13a, §10.4.15).

    The email assistant asks the member with a card when a spec sends mail
    out, then saves the specs through ``POST /rules/batch``. This is a path of
    its own, not a field of ``/rules/generate``: an older gateway answers 404
    here, so the tool saves nothing, where it would ignore a field and save.
    The model call runs with no session open."""
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
    if not (req.prompt or "").strip():
        return {"specs": [], "error": "Describe at least one rule."}
    specs, error = await _generate_for(user, req.prompt, req.account_id)
    if error:
        return {"specs": [], "error": error}
    return {"specs": specs}


@router.post("/rules/batch")
async def create_rules_batch(
    req: RuleBatchRequest,
    user: UserContext = Depends(get_current_user),
):
    """Create a list of rules in ONE tenant session: all of them or none.

    EM-T13a review round 1. The body is checked whole before the first insert,
    and a failed insert rolls the session back. So a retry never makes a
    second copy of the rules before a bad one. Returns the created rules."""
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
        created_ids = await _insert_specs(
            db, req.account_id, [spec.model_dump() for spec in req.rules],
            user.email or "anonymous")
        rules = await _load_rules(db, req.account_id)
        ids = set(created_ids)
        return {"created": [r for r in rules if r["id"] in ids]}


@router.patch("/rules/{rule_id}")
async def update_rule(
    rule_id: str,
    req: RuleModel,
    user: UserContext = Depends(get_current_user),
):
    """Update a rule and replace its actions."""
    refuse_move_into_sent(req.actions)
    async with _tenant_session() as db:
        owner = (await db.execute(text(
            """SELECT er.account_id, er.enabled, er.one_time, er.expires_at
               FROM email_rules er
               JOIN email_accounts ea ON er.account_id = ea.id
               WHERE er.id = :rid AND """
            + mailbox_predicate("ea", uid="uid", level="manage")
            + " FOR UPDATE OF er"
        ), {"rid": rule_id, "uid": user.email or "anonymous"})).fetchone()
        if not owner:
            raise HTTPException(status_code=404, detail="Rule not found")
        ends_sent = "expires_on" in req.model_fields_set
        zone: Any = UTC
        if owner.one_time or req.one_time or owner.expires_at or req.expires_on:
            zone = await _zone_of(db, user.email or "anonymous")
        # The stored day again is no change. An ended rule then still saves.
        if req.expires_on is not None and req.expires_on.isoformat() == rule_once.last_day(
                owner.expires_at, zone):
            ends_sent = False
        state = rule_once.after_patch(
            {"enabled": owner.enabled, "one_time": owner.one_time,
             "expires_at": owner.expires_at},
            enabled=req.enabled, enabled_was=req.enabled_was, one_time=req.one_time,
            ends=(rule_once.end_of(req.expires_on, zone)
                  if ends_sent and req.expires_on else None),
            ends_sent=ends_sent, tz=zone)
        rule_once.refuse({**req.model_dump(), **state})
        await db.execute(text(
            """UPDATE email_rules SET
                 name = :name, instructions = :instr, enabled = :enabled,
                 automated = :auto, run_on_threads = :rot,
                 conditional_operator = :op,
                 from_pattern = :fp, to_pattern = :tp, subject_pattern = :sp,
                 body_pattern = :bp,
                 system_type = :st, one_time = :once, expires_at = :ends,
                 armed_at = CASE WHEN :armed THEN now() ELSE armed_at END,
                 used_message_id = CASE WHEN :clear THEN NULL ELSE used_message_id END,
                 used_at = CASE WHEN :clear THEN NULL ELSE used_at END,
                 claimed_by = CASE WHEN :clear THEN NULL ELSE claimed_by END,
                 updated_at = now()
               WHERE id = :rid"""
        ), {"rid": rule_id, "name": req.name, "instr": req.instructions,
            "enabled": state["enabled"], "auto": req.automated,
            "once": state["one_time"], "ends": state["expires_at"],
            "armed": state["armed"], "clear": state["clear"],
            "rot": req.run_on_threads,
            "op": req.conditional_operator, "fp": req.from_pattern,
            "tp": req.to_pattern, "sp": req.subject_pattern, "bp": req.body_pattern,
            "st": req.system_type})
        await _replace_actions(db, rule_id, req.actions)
        rules = await _load_rules(db, str(owner.account_id))
        return next((r for r in rules if r["id"] == rule_id), {"id": rule_id})


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule(
    rule_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Delete a rule (cascades to actions)."""
    async with _tenant_session() as db:
        res = await db.execute(text(
            """DELETE FROM email_rules er
               USING email_accounts ea
               WHERE er.id = :rid AND er.account_id = ea.id
                 AND """
            + mailbox_predicate("ea", uid="uid", level="manage")
        ), {"rid": rule_id, "uid": user.email or "anonymous"})
        if res.rowcount == 0:
            raise HTTPException(status_code=404, detail="Rule not found")


# Sources that represent a deliberate human act, so the pattern needs no review:
# the Fix flow, a label the user changed in their own mail client, and patterns
# typed into a rule. Everything else ('AI') is the machine generalising from its
# own output and lands in the review queue — see migration 85.
_USER_AUTHORED_SOURCES = frozenset({
    "FIX", "USER", "LABEL_ADDED", "LABEL_REMOVED",
})


async def _upsert_rule_pattern(
    db: Any, account_id: str, rule_id: str, value: str, exclude: bool,
    source: str, reason: str | None, message_id: str | None, thread_id: str | None,
    pattern_type: str = "FROM",
) -> bool:
    """Record a learned classification pattern (FROM sender or SUBJECT keyword)
    for a rule. Removes the opposite (include vs exclude) for the same
    type+value so a correction never contradicts itself.

    Returns True only if a pattern was actually stored. The guards below refuse
    writes silently, and callers used to report "Learned" regardless — so a user
    whose correction hit a guard was told it worked, forever, while nothing was
    ever recorded. Callers must honour the return value.

    Centralized backstop for two anti-patterns that every learning path (Fix,
    auto-learn, label sync) must avoid — enforced HERE so no single path can
    reintroduce them:
      1. Sender-pinning a conversation-status rule (Reply / Awaiting / FYI /
         Done). Reply state is re-derived from the whole thread and overrides
         any pattern, so "always reply to X" is both wrong and futile.
      2. Pinning the mailbox's OWN address to any rule (e.g. "vjvarada@… →
         Reply") — a meaningless self-reference from a stray label delta."""
    if not (value or "").strip():
        return False
    ptype = "SUBJECT" if (pattern_type or "").upper() == "SUBJECT" else "FROM"
    # (1) Never pin a sender/subject to a conversation-status rule. Mirrors
    #     engine._conversation_rule_key: system_type when set, else the name.
    meta = (await db.execute(text(
        "SELECT name, system_type, one_time FROM email_rules WHERE id = :rid"
    ), {"rid": rule_id})).fetchone()
    if meta is not None:
        # Task 7002: a one-time rule says nothing about later mail.
        if getattr(meta, "one_time", False) is True:
            return False
        key = ((meta.system_type or "").upper().strip()
               or (meta.name or "").upper().strip().replace(" ", "_"))
        # + legacy TO_REPLY / ACTIONED so an un-migrated conversation rule is
        # still recognised and never sender-pinned (the anti-pattern this guards).
        if key in {"REPLY", "AWAITING_REPLY", "FYI", "DONE",
                   "TO_REPLY", "ACTIONED"}:
            return False
    # (2) Never pin an address of the member's own mailboxes (FROM patterns
    #     only). Two halves (EM-T8e-1 review round 1):
    #     - THIS mailbox keeps the old substring rule, so its address and its
    #       domain ("fracktal.in" is in "vj@fracktal.in") are both refused.
    #     - ANOTHER mailbox of the member (D-EM-27) is refused on an exact
    #       address only. A substring test there refused "gmail.com" in a work
    #       mailbox because a second mailbox was vj@gmail.com.
    if ptype == "FROM":
        val_l = value.strip().lower()
        me = await resolve_self(db, account_id)
        own = me.address.strip().lower()
        if own and (own in val_l or val_l in own):
            return False
        if val_l in me.self_addresses:
            return False
    # (3) A pattern the user REJECTED must not come straight back. The auto-
    #     learner fires on any sender with three consistent AI matches, which is
    #     exactly the sender the user just rejected a pattern for — so without
    #     this, rejecting is futile and the same wrong pattern reappears within
    #     the hour. A deliberate user action (Fix, a label change, a hand-typed
    #     rule) is allowed to overturn it; the machine re-inferring it is not.
    user_authored = source in _USER_AUTHORED_SOURCES
    if not user_authored:
        rejected = (await db.execute(text(
            "SELECT 1 FROM email_rule_patterns WHERE account_id = :aid "
            "AND rule_id = :rid AND pattern_type = :ptype "
            "AND lower(value) = lower(:val) AND rejected_at IS NOT NULL"
        ), {"aid": account_id, "rid": rule_id, "ptype": ptype,
            "val": value})).fetchone()
        if rejected is not None:
            return False
    # Drop the opposite disposition for this (rule, type, value) first.
    await db.execute(text(
        "DELETE FROM email_rule_patterns WHERE account_id = :aid AND rule_id = :rid "
        "AND pattern_type = :ptype AND lower(value) = lower(:val) AND exclude = :opp"
    ), {"aid": account_id, "rid": rule_id, "ptype": ptype, "val": value,
        "opp": not exclude})
    # A pattern the user authored is approved by definition — Fix, a label
    # changed in their own mail client, or a rule they typed IS the confirmation
    # the review queue exists to collect. Only 'AI' arrives unreviewed.
    await db.execute(text(
        """INSERT INTO email_rule_patterns
             (account_id, rule_id, pattern_type, value, exclude, source, reason,
              message_id, thread_id, approved_at)
           VALUES (:aid, :rid, :ptype, :val, :exc, :src, :reason, :mid, :tid,
                   CASE WHEN :authored THEN now() ELSE NULL END)
           ON CONFLICT (account_id, rule_id, pattern_type, lower(value), exclude)
           DO UPDATE SET source = EXCLUDED.source, reason = EXCLUDED.reason,
                         created_at = now(),
                         approved_at = CASE WHEN :authored THEN now()
                                       ELSE email_rule_patterns.approved_at END,
                         rejected_at = CASE WHEN :authored THEN NULL
                                       ELSE email_rule_patterns.rejected_at END"""
    ), {"aid": account_id, "rid": rule_id, "ptype": ptype, "val": value,
        "exc": exclude, "src": source, "reason": reason, "mid": message_id,
        "tid": thread_id, "authored": user_authored})
    # The write landed. Every guard above returns False; this is the one path
    # that actually stored a pattern, so it is the one path that returns True.
    # Without this the success path fell off the end as None, and the Fix flow
    # (which honours the return value since #105) told the user "Nothing was
    # saved" while the pattern sat committed in the table.
    return True


async def _upsert_rule_guidance(
    db: Any, account_id: str, rule_id: str | None, guidance: str,
    source: str = "FIX", message_id: str | None = None,
    thread_id: str | None = None,
) -> None:
    """Record a correction that teaches the classifier.

    Idempotent on the text: repeating a correction should not stack duplicates
    into every future prompt, so a re-teach refreshes the existing row instead.
    """
    await db.execute(text(
        """INSERT INTO email_rule_guidance
             (account_id, rule_id, guidance, source, message_id, thread_id)
           VALUES (:aid, :rid, :g, :src, :mid, :tid)
           ON CONFLICT (account_id,
                        COALESCE(rule_id,
                                 '00000000-0000-0000-0000-000000000000'::uuid),
                        LOWER(TRIM(guidance)))
           DO UPDATE SET active = true, updated_at = now(),
                         source = EXCLUDED.source"""
    ), {"aid": account_id, "rid": rule_id, "g": guidance.strip()[:1000],
        "src": source, "mid": message_id, "tid": thread_id})


class RuleGuidanceRequest(BaseModel):
    account_id: str
    guidance: str
    rule_id: str | None = None


@router.get("/rules/guidance")
async def list_rule_guidance(
    account_id: str = Query(...),
    user: UserContext = Depends(get_current_user),
):
    """Corrections that teach the classifier — the "improves the AI" half of the
    Learned Patterns screen."""
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous", level="send")
        rows = (await db.execute(text(
            """SELECT g.id, g.rule_id, r.name AS rule_name, g.guidance,
                      g.source, g.thread_id, g.created_at
                 FROM email_rule_guidance g
                 LEFT JOIN email_rules r ON r.id = g.rule_id
                WHERE g.account_id = :aid AND g.active
                ORDER BY g.created_at DESC"""
        ), {"aid": account_id})).fetchall()
        return {"guidance": [
            {"id": str(r.id),
             "rule_id": str(r.rule_id) if r.rule_id else None,
             "rule_name": r.rule_name,
             "guidance": r.guidance, "source": r.source,
             "thread_id": r.thread_id,
             "created_at": r.created_at.isoformat() if r.created_at else None}
            for r in rows]}


@router.post("/rules/guidance")
async def add_rule_guidance(
    req: RuleGuidanceRequest,
    user: UserContext = Depends(get_current_user),
):
    """Write a correction by hand, without going through a specific email.

    A ``rule_id`` must be a rule of ``account_id``, or the answer is 404 and
    nothing is stored (D-EM-19, EM-T8e-1 review round 1)."""
    text_ = (req.guidance or "").strip()
    if not text_:
        raise HTTPException(status_code=400, detail="Guidance cannot be empty")
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
        if req.rule_id:
            _refuse_foreign_rules(
                {r["id"]: r for r in await _load_rules(db, req.account_id)},
                "none", [req.rule_id])
        await _upsert_rule_guidance(
            db, req.account_id, req.rule_id, text_, "USER")
        return {"ok": True}


@router.delete("/rules/guidance/{gid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule_guidance(
    gid: str,
    account_id: str = Query(...),
    user: UserContext = Depends(get_current_user),
):
    """Withdraw a correction. Deleted outright rather than deactivated — unlike a
    rejected PATTERN, nothing re-infers guidance, so there is no verdict to
    remember and a leftover row would just be clutter the user cannot see."""
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous")
        await db.execute(text(
            "DELETE FROM email_rule_guidance "
            " WHERE id = :gid AND account_id = :aid"
        ), {"gid": gid, "aid": account_id})


class RuleFeedbackRequest(BaseModel):
    account_id: str
    sender: str                       # sender email — the FROM pattern value
    expected: str                     # rule_id | "none" | "new"
    matched_rule_ids: list[str] = []  # rules that currently match this email
    explanation: str | None = None
    message_id: str | None = None
    thread_id: str | None = None
    # Optional SUBJECT keyword to learn alongside (or instead of) the sender —
    # inbox-zero's GroupItem supports both SENDER and SUBJECT signals.
    subject_keyword: str | None = None
    # What the correction should TEACH. Free text that goes into the classifier
    # prompt for `expected`, so the model reasons differently about every sender
    # — not just this one.
    guidance: str | None = None
    # Whether to ALSO pin this sender to the rule, skipping the classifier for
    # them entirely. Defaults OFF: a correction should make the AI better, not
    # carve one sender out of its reach and leave the same misunderstanding in
    # place everywhere else.
    pin_sender: bool = False


#: The values of ``expected`` that name no rule.
_NO_RULE = frozenset({"none", "new"})


def _refuse_foreign_rules(
    rules_of_mailbox: dict[str, Any], expected: str, matched: list[str],
) -> None:
    """404 when ``expected`` or a value of ``matched`` is not a rule of the
    mailbox (D-EM-19, EM-T8e-1). The ids compare without case. An empty
    value of ``matched`` names nothing and passes, as the route skips it."""
    known = {str(k).strip().lower() for k in rules_of_mailbox}
    named = [r for r in matched if r]
    if expected not in _NO_RULE:
        named.append(expected)
    if any(str(r).strip().lower() not in known for r in named):
        raise HTTPException(status_code=404, detail="Rule not found")


async def _refuse_foreign_pair(
    db: Any, req: RuleFeedbackRequest, rules_of_mailbox: dict[str, Any],
) -> None:
    """404 for a Fix that names anything outside ``req.account_id``.

    Each rule the request names is a rule of the mailbox. ``_upsert_rule_pattern``
    reads a rule by its id alone, so a rule of another mailbox would otherwise
    reach its guards. The mail and the thread are of the mailbox too (review
    round 1): a mail of another mailbox got this mailbox's label, and a thread
    of another mailbox got a status row of this one."""
    _refuse_foreign_rules(rules_of_mailbox, req.expected, req.matched_rule_ids)
    if req.message_id:
        await _assert_mail_in_mailbox(db, req.account_id, req.message_id)
    thread_id = (req.thread_id or "").strip()
    if thread_id:
        await _assert_thread_in_mailbox(db, req.account_id, thread_id)


def _conv_key(rules_of_mailbox: dict[str, Any], rid: str | None) -> str:
    """The conversation status that the rule *rid* sets, or an empty string."""
    r = rules_of_mailbox.get(str(rid)) or {}
    k = ((r.get("system_type") or "").upper().strip()
         or (r.get("name") or "").upper().strip().replace(" ", "_"))
    return k if k in {"REPLY", "AWAITING_REPLY", "FYI", "DONE",
                      "TO_REPLY", "ACTIONED"} else ""


@router.post("/rules/feedback")
async def rule_feedback(
    req: RuleFeedbackRequest,
    background: BackgroundTasks,
    user: UserContext = Depends(get_current_user),
):
    """Persist a Fix correction as learned patterns so it sticks (inbox-zero
    parity). "expected = rule_id" teaches the matcher to ALWAYS apply that rule
    to this sender (and to STOP applying any other rule that wrongly matched);
    "none" teaches it to stop applying the matched rules to this sender; "new"
    is handled by creating a rule (returns created=False, action="new").

    A correction can be taught on the sender (FROM), a subject keyword
    (SUBJECT), or both — whichever signals the request carries.

    WS-17 EM-T4a-3 PR 3 (``email_app_master_plan.md`` §10.4.6): a Fix to a
    conversation status runs in three steps, so no session is open while it
    talks to the provider. Block 1 checks the owner and the pair. Then the
    correction runs with no session open here. Block 2 checks the owner and
    the pair AGAIN, because a rule or the thread can be gone by then, and
    stores the lesson. A Fix with no conversation status stays in block 1.

    When block 2 fails after the status was saved, the answer is a success
    with ``lesson_saved: false``, and ``learned`` names the status only. An
    error there would tell the member that the status was not saved. That
    matters for the label too (task 6488): a Fix on a busy thread queues its
    label step in *background*, and FastAPI drops the queue on an error."""
    who = user.email or "anonymous"
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, who)
        if req.expected == "new":
            return {"created": False, "action": "new"}

        # Conversation-status rules (Reply / Awaiting / FYI / Done) are
        # re-derived from the full thread, so a learned sender/subject pattern is
        # OVERRIDDEN and pinning a person to one is wrong. For those, the fix that
        # sticks is to set the thread status directly. Cleanup categories
        # (Newsletter/Receipt/…) are sender-stable → learn FROM/SUBJECT patterns.
        meta = {r["id"]: r for r in await _load_rules(db, req.account_id)}
        # The pair must match (D-EM-19, EM-T8e-1), or the answer is 404 and
        # nothing is written.
        await _refuse_foreign_pair(db, req, meta)

        # The Fix dialog passes the message id; derive its thread for a status fix.
        thread_id = (req.thread_id or "").strip()
        if not thread_id and req.message_id:
            trow = (await db.execute(text(
                "SELECT thread_id FROM email_messages "
                "WHERE id = :mid AND account_id = :aid"
            ), {"mid": req.message_id, "aid": req.account_id})).fetchone()
            thread_id = (trow.thread_id if trow else "") or ""

        # Conversation status → set it directly on the thread. Conversation
        # rules never get learned patterns, so with no resolvable thread
        # there's nothing to persist.
        status_key = _conv_key(meta, req.expected)
        if not (status_key and thread_id):
            return await _store_lesson(db, req, meta, who, None)

    from gateway.routes.email.automation.label_settle import NO_CONNECTION, once_more
    from gateway.routes.email.automation.replyzero import (
        apply_thread_status_correction,
    )
    corrected = await apply_thread_status_correction(
        req.account_id, thread_id, status_key, background=background)

    async def _again() -> dict[str, Any]:
        async with _tenant_session() as db:
            await _assert_account_owner(db, req.account_id, who)
            now = {r["id"]: r for r in await _load_rules(db, req.account_id)}
            await _refuse_foreign_pair(db, req, now)
            return await _store_lesson(db, req, now, who, corrected)

    if not _has_lesson(req, meta):
        return _feedback_answer(req, _status_learned(req, meta, corrected),
                                corrected, None, False)
    try:
        return await once_more(_again)
    except Exception as exc:
        if not (corrected or {}).get("ok"):
            raise  # nothing was saved, so the error is the true answer
        _log.warning("email.fix_lesson_failed", account_id=req.account_id,
                     no_connection=isinstance(exc, NO_CONNECTION),
                     error_type=type(exc).__name__)
        return {**_feedback_answer(
            req, _status_learned(req, meta, corrected), corrected, None, False),
            "lesson_saved": False}


def _signals(req: RuleFeedbackRequest) -> list[tuple[str, str]]:
    """The pattern signals of a Fix. They mean something for cleanup rules
    only."""
    signals: list[tuple[str, str]] = []
    if (req.sender or "").strip():
        signals.append(("FROM", req.sender.strip()))
    if (req.subject_keyword or "").strip():
        signals.append(("SUBJECT", (req.subject_keyword or "").strip()))
    return signals


def _wrong_rules(req: RuleFeedbackRequest, meta: dict[str, Any]) -> list[str]:
    """The cleanup rules that matched and are not the right one."""
    return [rid for rid in req.matched_rule_ids
            if rid and rid != req.expected and not _conv_key(meta, rid)]


def _has_lesson(req: RuleFeedbackRequest, meta: dict[str, Any]) -> bool:
    """True when a Fix to a conversation status holds more than the status."""
    return bool((req.guidance or "").strip() or _wrong_rules(req, meta))


def _status_learned(
    req: RuleFeedbackRequest, meta: dict[str, Any],
    corrected: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """Only report "learned" when the status correction actually landed
    (otherwise the UI would show a false "Learned — will now match …" toast)."""
    if not (corrected or {}).get("ok"):
        return []
    return [{"rule_id": req.expected,
             "status_set": _conv_key(meta, req.expected)}]


def _feedback_answer(
    req: RuleFeedbackRequest, learned: list[dict[str, Any]],
    status_correction: dict[str, Any] | None,
    label_correction: dict[str, list[str]] | None, taught: bool,
) -> dict[str, Any]:
    changed_label = bool(
        label_correction
        and (label_correction["removed"] or label_correction["added"]))
    created = bool(
        learned or taught or changed_label
        or (status_correction and status_correction.get("ok")))
    return {"created": created, "learned": learned,
            "sender": (req.sender or "").strip(),
            "subject_keyword": (req.subject_keyword or "").strip() or None,
            "signals": [t for t, _ in _signals(req)],
            "status_correction": status_correction,
            "label_correction": label_correction}


async def _store_lesson(
    db: Any, req: RuleFeedbackRequest, meta: dict[str, Any], who: str,
    status_correction: dict[str, Any] | None,
) -> dict[str, Any]:
    """What a Fix teaches, in the caller's block: the patterns, the labels of
    the message that it came from, and the guidance. Returns the answer of the
    route. *status_correction* is the answer of the correction that ran before,
    or None when the Fix sets no conversation status.

    ⚠️ ``correct_applied_labels`` still calls the provider inside this block.
    EM-T4a-4 owns that I/O."""
    signals = _signals(req)
    reason = (req.explanation or "").strip() or "Taught via Fix"

    async def _teach(rule_id: str, exclude: bool) -> bool:
        """Store the signals for a rule; True if anything was actually saved.

        _upsert_rule_pattern refuses some writes on purpose (conversation
        rules can't be sender-pinned; the mailbox's own address is never
        pinned). Reporting those as "learned" is worse than reporting
        nothing — the user sees a success toast, changes nothing, and repeats
        the same correction forever.
        """
        # Pattern writes are OPT-IN now. A pattern skips the classifier for
        # one sender; correcting a mistake should instead change how the
        # model reasons, or the same misunderstanding survives untouched for
        # every other sender. Gated here because this is the single choke
        # point for both include and exclude writes in the Fix flow.
        if not req.pin_sender:
            return False
        saved = False
        for ptype, val in signals:
            if await _upsert_rule_pattern(
                db, req.account_id, rule_id, val, exclude, "FIX", reason,
                req.message_id, req.thread_id, pattern_type=ptype,
            ):
                saved = True
        return saved

    learned = _status_learned(req, meta, status_correction)
    names_rule = req.expected not in _NO_RULE
    is_status = bool(_conv_key(meta, req.expected))
    wrong_rids = _wrong_rules(req, meta)
    if names_rule and not is_status and signals:
        if await _teach(req.expected, False):
            learned.append({"rule_id": req.expected, "exclude": False})
    # Stop the wrong CLEANUP rules from matching this sender (conversation
    # rules can't be pattern-excluded — they're thread-state).
    for rid in wrong_rids:
        if signals and await _teach(rid, True):
            learned.append({"rule_id": rid, "exclude": True})

    # Make the correction VISIBLE on the message it came from (H6): strip the
    # label(s) the wrongly-matched cleanup rules put on, and apply the correct
    # rule's label when the fix names one. Teaching alone fixed only FUTURE
    # mail; the offending message kept its wrong chip. Conversation-status
    # corrections set thread state (above), not a category, so they're
    # excluded here. Best-effort — a provider hiccup never unwinds the teach.
    label_correction: dict[str, list[str]] | None = None
    if req.message_id:
        add_rid = req.expected if names_rule and not is_status else None
        if wrong_rids or add_rid:
            from gateway.routes.email.automation.runner import (
                correct_applied_labels,
            )
            try:
                label_correction = await correct_applied_labels(
                    db, req.account_id, req.message_id, who,
                    remove_rule_ids=wrong_rids, add_rule_id=add_rid)
            except Exception:
                label_correction = None

    # The half that teaches rather than bypasses. Attached to the rule the
    # user says is correct; account-wide when they are only saying what this
    # ISN'T, since there is no one rule to hang it on.
    taught = (req.guidance or "").strip()
    if taught:
        target = None if req.expected in ("none", "new") else req.expected
        await _upsert_rule_guidance(
            db, req.account_id, target, taught, "FIX",
            req.message_id, req.thread_id)
    return _feedback_answer(
        req, learned, status_correction, label_correction, bool(taught))


@router.get("/rules/patterns")
async def list_rule_patterns(
    account_id: str = Query(...),
    user: UserContext = Depends(get_current_user),
):
    """List learned classification patterns (sender → rule include/exclude).

    Each row carries its REACH: how many messages in the mailbox the pattern
    matches. Without it this screen could not support review — it showed a
    sender, a rule and a delete button, so "is this pattern right?" was
    unanswerable from what was on the page, which is why 45 machine-inferred
    patterns had accumulated on the live account without one being looked at.

    Reach is an approximation of :func:`_pattern_hit` that Postgres can compute:
    a FROM pattern counts mail whose sender contains the value, a SUBJECT pattern
    counts mail whose subject contains it. It skips the generalised-subject and
    address-boundary refinements, so it is a ceiling, not an exact count — the
    UI presents it as "about". One nested-loop join over the mailbox, on an
    explicitly-opened review screen.
    """
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous", level="send")
        try:
            rows = (await db.execute(text(
                f"""SELECT p.id, p.rule_id, r.name AS rule_name, p.pattern_type,
                          p.value, p.exclude, p.source, p.reason, p.created_at,
                          p.approved_at, p.rejected_at,
                          (SELECT COUNT(*) FROM email_messages m
                            WHERE m.account_id = p.account_id
                              -- Trash/Junk/Drafts are not reach. The live
                              -- account had a Newsletter pattern whose entire
                              -- 46-message "reach" was mail the user had
                              -- deleted — a number that argues FOR approving a
                              -- pattern using the user's own rejection of it.
                              AND LOWER(COALESCE(m.folder, ''))
                                  NOT IN {DISPOSED_FOLDERS}
                              AND ((p.pattern_type = 'SUBJECT'
                                    AND LOWER(COALESCE(m.subject, ''))
                                        LIKE '%' || LOWER(p.value) || '%')
                                OR (p.pattern_type <> 'SUBJECT'
                                    AND LOWER(COALESCE(
                                          m.from_address->>'email', ''))
                                        LIKE '%' || LOWER(p.value) || '%'))
                          ) AS reach
                   FROM email_rule_patterns p
                   LEFT JOIN email_rules r ON p.rule_id = r.id
                   WHERE p.account_id = :aid
                   ORDER BY p.approved_at NULLS FIRST, p.created_at DESC, p.id DESC"""
            ), {"aid": account_id})).fetchall()
        except Exception as e:  # noqa: BLE001 — table may not exist pre-migration
            _log.warning("email.list_rule_patterns_failed",
                         account_id=account_id, error=str(e)[:160])
            rows = []
        return {"patterns": [
            {"id": str(r.id), "rule_id": str(r.rule_id),
             "rule_name": r.rule_name, "pattern_type": r.pattern_type,
             "value": r.value, "exclude": bool(r.exclude), "source": r.source,
             "reason": r.reason, "reach": int(r.reach or 0),
             "approved_at": r.approved_at.isoformat() if r.approved_at else None,
             "rejected_at": r.rejected_at.isoformat() if r.rejected_at else None,
             "created_at": r.created_at.isoformat() if r.created_at else None}
            for r in rows
        ]}


class PatternReviewRequest(BaseModel):
    account_id: str
    # Omit to act on every pattern still awaiting review.
    pattern_ids: list[str] | None = None
    approve: bool = True


@router.post("/rules/patterns/review")
async def review_rule_patterns(
    req: PatternReviewRequest,
    user: UserContext = Depends(get_current_user),
):
    """Approve or reject learned patterns — the gate the Email Cleaner reads.

    Rejecting KEEPS the row, with ``rejected_at`` set. Deleting it would let the
    auto-learner re-infer the same pattern from the same sender within the hour,
    which makes rejection a gesture rather than a decision. ``_upsert_rule_pattern``
    refuses to resurrect a rejected pattern unless the user themselves overturns
    it via Fix or a label change.
    """
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
        params: dict[str, Any] = {"aid": req.account_id}
        where = "account_id = :aid"
        if req.pattern_ids is None:
            # "Approve everything waiting" — deliberately does NOT re-approve or
            # un-reject what has already been decided.
            where += " AND approved_at IS NULL AND rejected_at IS NULL"
        else:
            if not req.pattern_ids:
                return {"updated": 0, "approved": req.approve}
            where += " AND id = ANY(:ids)"
            params["ids"] = [str(p) for p in req.pattern_ids]
        sets = ("approved_at = now(), rejected_at = NULL" if req.approve
                else "rejected_at = now(), approved_at = NULL")
        res = await db.execute(text(
            f"UPDATE email_rule_patterns SET {sets} WHERE {where}"), params)
        updated = int(getattr(res, "rowcount", 0) or 0)
        _log.info("email.rule_patterns_reviewed", account_id=req.account_id,
                  approved=req.approve, updated=updated)
        return {"updated": updated, "approved": req.approve}


@router.delete("/rules/patterns/{pattern_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule_pattern(
    pattern_id: str,
    user: UserContext = Depends(get_current_user),
):
    """Forget a learned classification pattern."""
    async with _tenant_session() as db:
        res = await db.execute(text(
            """DELETE FROM email_rule_patterns p USING email_accounts ea
               WHERE p.id = :id AND p.account_id = ea.id AND """
            + mailbox_predicate("ea", uid="uid", level="manage")
        ), {"id": pattern_id, "uid": user.email or "anonymous"})
        if res.rowcount == 0:
            raise HTTPException(status_code=404, detail="Not found")
