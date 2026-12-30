"""Automation · assistant configuration — settings, knowledge base, writing-style
generation, learned-pattern listing, and the shared about-context loader."""

from __future__ import annotations

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any
from uuid import uuid4

# Word tokens for lexical KB relevance ranking (letters/digits, 2+ chars).
_KB_WORD_RE = re.compile(r"[a-z0-9]{2,}")

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Query, status
from gateway.routes.email.account_ref import resolve_account_filter
from gateway.routes.email.core import (
    _assert_account_owner,
    _log,
    _tenant_session,
    router,
)
from gateway.routes.email.mailbox_access import mailbox_predicate
from gateway.routes.email.mailbox_identity import CONSUMER_DOMAINS  # noqa: E402
from gateway.routes.email.memory_purge import writable_memory_scope
from gateway.routes.email.quoting import split_quoted_text
from gateway.routes.email.signature import SignatureForms  # noqa: E402 (as each import here)
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import text


def _rank_kb_by_relevance(
    kb_rows: list, query: str | None,
) -> list:
    """Order KB entries by relevance to ``query`` (lexical term overlap on
    title+content), then recency — replacing the old recency-first-fit that let
    a 4k budget fill with the newest entries while the one that actually answers
    the email sat just past the cut. No query → recency order (unchanged)."""
    if not query or not query.strip():
        return list(kb_rows)
    terms = {t for t in _KB_WORD_RE.findall(query.lower()) if len(t) >= 3}
    if not terms:
        return list(kb_rows)

    def _score(k: Any) -> int:
        hay = f"{k.title or ''} {k.content or ''}".lower()
        return sum(1 for t in terms if t in hay)
    # Stable sort by score desc; equal scores keep the incoming recency order.
    return sorted(kb_rows, key=_score, reverse=True)


async def _load_assistant_about(
    db: Any, account_id: str, *,
    include_kb: bool = True, query: str | None = None,
) -> tuple[str, SignatureForms]:
    """Return (enriched_about, forms) for draft context. ``forms`` holds each
    form of the signature, and each writer takes the form of its own kind
    (SG-5b part 2, §23.3.6 decision 10).

    `enriched_about` bundles the user's About text with their personal
    instructions, writing style, and knowledge base as tagged blocks, so the
    single `about` string carries the full drafting context into both the LLM
    drafter and the MAF agent. Empty string if nothing is set.

    ``include_kb=False`` drops the knowledge base — the thread-status classifier
    only decides whether a thread needs a reply, so drafting facts are pure noise
    (and token cost) in that prompt. ``query`` (the message being replied to)
    ranks the KB by relevance to it rather than recency, so the entries that
    actually bear on this email make the budget.
    """
    row = (await db.execute(text(
        """SELECT about, personal_instructions, writing_style,
                  learned_writing_style
           FROM email_assistant_settings WHERE account_id = :aid"""
    ), {"aid": account_id})).fetchone()
    about = (row.about if row else "") or ""
    # WS-17 SG-2 (D-EM-66): the resolver gives the signature.
    from gateway.routes.email.signature import signature_forms

    forms = await signature_forms(db, account_id)
    personal = (getattr(row, "personal_instructions", None) or "") if row else ""
    style = (getattr(row, "writing_style", None) or "") if row else ""
    learned_style = (
        getattr(row, "learned_writing_style", None) or "") if row else ""

    # KB is DRAFTING knowledge; the thread-status classifier (include_kb=False)
    # doesn't need it. Fetch a wider recency window than the budget holds so the
    # relevance ranking has something to reorder — then the top-scoring entries
    # for THIS email make the 4k budget, not just the newest. Only 'active'
    # entries feed prompts — 'suggested' ones (proposed by the voice-profile
    # builder) wait for the user's approval.
    kb_rows = (await db.execute(text(
        """SELECT title, content FROM email_knowledge
           WHERE account_id = :aid AND status = 'active'
           ORDER BY updated_at DESC LIMIT 40"""
    ), {"aid": account_id})).fetchall() if include_kb else []

    parts: list[str] = []
    if about.strip():
        parts.append(f"<about>\n{about.strip()}\n</about>")
    if personal.strip():
        parts.append(
            "<personal_instructions>\n"
            f"{personal.strip()}\n</personal_instructions>"
        )
    if style.strip():
        parts.append(f"<writing_style>\n{style.strip()}\n</writing_style>")
    # The voice profile built from the user's own past sent/drafted mail —
    # sits between the explicit writing_style (outranks it) and the
    # auto-derived learned_writing_style (advisory).
    from gateway.routes.email.automation.voice_profile import (  # noqa: PLC0415
        load_voice_profile_block,
    )
    vp_block = await load_voice_profile_block(db, account_id)
    if vp_block:
        parts.append(vp_block)
    # Auto-derived from the user's draft edits — advisory, lower priority than an
    # explicit writing_style.
    if learned_style.strip():
        parts.append(
            "<learned_writing_style>\n"
            f"{_learned_text(learned_style)}\n</learned_writing_style>"
        )
    if kb_rows:
        kb_text, budget = [], 4000
        for k in _rank_kb_by_relevance(kb_rows, query):
            chunk = f"## {k.title}\n{(k.content or '').strip()}"
            if budget - len(chunk) < 0:
                break
            kb_text.append(chunk)
            budget -= len(chunk)
        if kb_text:
            parts.append(
                "<knowledge_base>\n" + "\n\n".join(kb_text) + "\n</knowledge_base>"
            )

    # GLOBAL patterns learned from how the user edits drafts (advisory, always
    # applicable). Scope-specific memories (sender/domain/topic) are injected
    # per-email via `_fetch_reply_memories` as <reply_memories> instead.
    lp_rows = (await db.execute(text(
        """SELECT pattern FROM email_learned_patterns
           WHERE account_id = :aid AND scope_type = 'GLOBAL'
           ORDER BY weight DESC, updated_at DESC LIMIT 12"""
    ), {"aid": account_id})).fetchall()
    if lp_rows:
        parts.append(
            "<learned_patterns>\n"
            + "\n".join(f"- {_learned_text(r.pattern, one_line=True)}" for r in lp_rows)
            + "\n</learned_patterns>"
        )

    return "\n\n".join(parts), forms


def _learned_text(value: Any, *, one_line: bool = False) -> str:
    """Text that a model learned from mail, for the prompt of a drafter.

    WS-17 EM-G11d (UMCC). The reply-memory extractor and the style learner
    read mail, so a mail could steer what they store. The drafter trusts this
    text outside every frame, so it takes mode (b) of ``acb_skills.untrusted``
    (round 3): :func:`~acb_skills.untrusted.defang_trusted` turns EVERY angle
    bracket, of any form, into ``(`` or ``)``. So it can never close
    ``<learned_patterns>`` or open ``<personal_instructions>``, in any spacing
    or with any name. With *one_line*, as for a bullet, the text collapses
    first."""
    from acb_skills.untrusted import collapse, defang_trusted

    text = collapse(value) if one_line else str(value or "").strip()
    return defang_trusted(text)


# The tier of each email AI task (D-EM-61, owner, 2026-10-09). Our code
# chooses it, and no member does. "It is hard-coded depending on our best
# process for email." The settings once let a member pick these three, and the
# three columns stay until the contract step of R6 (HANDOFF). Nothing reads
# them. Fence: tests/unit/test_email_no_tier_choice.py.
#
# The triage decisions are not here. They run on `decide` (`tier-decide`)
# through decide_features (D-EM-7). The other email AI calls name their tier at
# the call site. The email chat sends no model at all when AI_TIER_ROUTING
# covers email-assistant, because the tier policy then picks each step (D90).
EMAIL_TASK_TIERS: Mapping[str, str] = MappingProxyType({
    # BACKGROUND draft writing: a rule draft action and a follow-up nudge.
    # Nobody waits on these, so the strong tier writes them.
    "draft": "tier-powerful",
    # MANUAL "Draft with AI" in the composer. The owner chose the strong tier
    # for a better draft, and accepted a few seconds more for each click
    # (2026-11-16, task 3541, amends D-EM-61). A long thread stays on it,
    # because tier_for_size never lowers a tier. A stalled model shows the
    # member a named error, never a stock reply (task 3541).
    "compose": "tier-powerful",
    # The email chat when the tier policy does not cover it. A strong
    # tool-caller keeps the chat actions reliable.
    "chat": "tier-powerful",
    # BACKGROUND Insights extraction (WS-17 EM-T14b-2, §13.5 item 4). The
    # quote rule binds each value, so the fast tier reads it (D-EM-43).
    "insights": "tier-fast",
})

# The request fields that once chose a tier (D-EM-61). The model declares them
# for one release only so the PUT can SEE a client that still sends one. The
# model ignores an unknown field (pydantic's default `extra="ignore"`), so
# removing them causes no 422. It only removes the signal. The route ignores
# each value and logs one line for each field, once in each process. The
# contract step removes them (HANDOFF H-282).
RETIRED_MODEL_FIELDS = ("draft_model", "compose_model", "chat_model")
_retired_fields_logged: set[str] = set()


def _log_retired_model_fields(req: AssistantSettingsModel) -> None:
    """Log once, for each process and field, that a client sent a retired
    tier field. The line is the signal for the contract step: when no line
    shows for one release, the fields can go."""
    for name in RETIRED_MODEL_FIELDS:
        if getattr(req, name, None) is None or name in _retired_fields_logged:
            continue
        _retired_fields_logged.add(name)
        _log.info("email.assistant_settings.model_field_ignored", field=name)


#: The columns that the upsert of the settings PUT writes. ``changed`` names
#: these and ``insights_enabled``, whose write needs its marker too.
_SAVED_COLUMNS = (
    "about", "signature", "auto_run", "cold_email_blocker", "digest_frequency",
    "personal_instructions", "writing_style", "draft_replies", "follow_up_days",
    "draft_confidence", "follow_up_awaiting_days", "follow_up_needs_reply_days",
    "follow_up_auto_draft", "digest_categories", "digest_day_of_week",
    "digest_time_of_day", "digest_send_to_email", "morning_brief_enabled",
    "multi_rule_execution", "sensitive_data_protection", "org_domains",
)
_SETTABLE = frozenset(_SAVED_COLUMNS) | {"insights_enabled"}
#: One wait under two names: the column and its old alias change together.
_FOLLOW_UP_WAIT = ("follow_up_awaiting_days", "follow_up_days")
#: The text settings that the GET answers as "" when no row exists.
_EMPTY_TEXTS = ("about", "signature", "personal_instructions", "writing_style")
#: The update of each column. ``whole`` is a body with no ``changed``. Else a
#: column that ``changed`` does not name keeps the value of the locked row.
_UPSERT_COLUMNS = ",\n                 ".join(
    f"{c} = CASE WHEN CAST(:whole AS boolean) OR '{c}' = ANY(CAST(:changed AS text[]))"
    f" THEN EXCLUDED.{c} ELSE email_assistant_settings.{c} END"
    for c in _SAVED_COLUMNS)


class AssistantSettingsModel(BaseModel):
    account_id: str
    about: str | None = None
    signature: str | None = None
    # Global "Run rules automatically on new mail" switch (inbox-zero style).
    # WS-17 EM-G11c2 fix round 1: None means "the body does not say". The PUT
    # then stores what `rules.auto_run_on` reads now (OFF for a Gmail mailbox
    # with no row, ON for Outlook, a stored value as it is). A model default of
    # True stored ON for a member who chose nothing.
    auto_run: bool | None = None
    # Task 2305: the write-only marker of the member's own Auto-run act. Only
    # the Auto-run switch, setup Done, the notice's "Turn on" and a chat
    # change of ``auto_run`` send it. With a value of ``auto_run``, the PUT
    # stamps ``auto_run_chosen_at``. Every client spreads the GET body into
    # the PUT, so the name differs from the GET field ``auto_run_chosen``,
    # and the answers never carry it.
    auto_run_choice: bool = False
    cold_email_blocker: str = "OFF"  # OFF | LABEL | ARCHIVE
    # No member chooses a model or a tier (D-EM-7 for the rules, D-EM-61 for
    # the rest). EMAIL_TASK_TIERS holds the tier of each task. These three
    # fields stay for one release so the PUT can log a client that still
    # sends one. The PUT ignores them (_log_retired_model_fields). The GET and
    # PUT answers leave them out. The columns stay (R6), and nothing reads or
    # writes them, as with `rule_model`.
    draft_model: str | None = None
    compose_model: str | None = None
    chat_model: str | None = None
    digest_frequency: str = "OFF"  # OFF | DAILY | WEEKLY
    personal_instructions: str | None = None
    writing_style: str | None = None
    # LIVE drafting is OFF for a new mailbox (D-EM-6, owner, 2026-10-02: "Turn
    # the default autodraft emails to off"). A member turns it on in AI
    # settings, and the save adds DRAFT_EMAIL to the Needs Reply rule through
    # sync_draft_reply_action. Every draft is a call on the drafting model, so
    # nobody should find it already running. This reverses the ON default of
    # migration 82 (2026-07-20). Migration 224 sets the column default to
    # false, and the GET fallback below agrees, so a save that omits the field
    # stores false. The backfill was already OFF
    # (RuleProcessPastRequest.draft_replies).
    draft_replies: bool = False
    follow_up_days: int = 0  # legacy alias for follow_up_awaiting_days
    # inbox-zero parity (migration 29)
    draft_confidence: str = "ALL_EMAILS"  # ALL_EMAILS | STANDARD | HIGH_CONFIDENCE
    follow_up_awaiting_days: int = 0  # remind when THEY haven't replied after N days
    follow_up_needs_reply_days: int = 0  # remind when I haven't replied after N days
    # OFF by default for the same reason — and with a sharper edge: the scan had
    # been dead since it shipped (fixed in #84), so the first working run on a
    # long-configured account releases a nudge for every thread in the window at
    # once. Defaulting this ON meant that backlog would arrive as AI drafts.
    follow_up_auto_draft: bool = False
    digest_categories: list[str] = Field(default_factory=list)
    digest_day_of_week: int = 1  # 0=Sun … 6=Sat (used when WEEKLY)
    digest_time_of_day: str = "09:00"  # HH:MM, account-local
    digest_send_to_email: bool = True
    # Opt-in "morning brief" (migration 107): an LLM one-liner atop the dashboard
    # and the emailed digest. OFF by default — it costs a model call per build.
    morning_brief_enabled: bool = False
    # inbox-zero parity (migration 30)
    multi_rule_execution: bool = False  # allow >1 rule to run on one email
    sensitive_data_protection: bool = True  # skip drafting on sensitive emails
    # Extra "your organisation" domains (migration 46). The account's own domain
    # is always internal; these are additional domains/aliases (multi-brand orgs)
    # whose mail also counts as outbound/internal for direction-aware
    # classification. Read-only ``own_domain`` is returned by GET for display.
    org_domains: list[str] = Field(default_factory=list)
    # Insights for this mailbox (WS-17 EM-T14a, migration 231). D-EM-76
    # (owner 2026-12-08, amends D-EM-39): ON by default. A mailbox with no
    # settings row, or with no stamp in ``insights_chosen_at``, reads ON. Only
    # a member who chose OFF keeps it off (``insights_store.opt_in_sql``). The
    # feature flag EMAIL_INSIGHTS is the dark switch, and its one reader is
    # automation/insights_store.insights_enabled. The GET answers the value
    # that the job reads. The PUT writes it only with ``insights_choice``.
    insights_enabled: bool = True
    # Task 5644: the write-only marker of the member's own Insights act, as
    # ``auto_run_choice``. Every client spreads the GET body into the PUT, so
    # a body with no marker never changes the stored choice. With the marker,
    # the PUT writes ``insights_enabled`` and stamps ``insights_chosen_at``.
    insights_choice: bool = False
    # Task 6954 (D-EM-87): write-only. The names of the settings that this save
    # changes. With it, the PUT writes only these, and each other setting keeps
    # its stored value. Without it, the PUT writes the whole body.
    changed: list[str] | None = None

    @model_validator(mode="after")
    def _changed_names_are_in_the_body(self) -> AssistantSettingsModel:
        """422 for a name that is no setting, for a named setting with no
        value in the body (its model default must never be stored), and for
        ``insights_enabled`` with no marker, which the PUT would not write."""
        named = set(self.changed or ())
        if unknown := sorted(named - _SETTABLE):
            raise ValueError(f"changed names an unknown setting: {', '.join(unknown)}")
        if missing := sorted(named - self.model_fields_set):
            raise ValueError(f"changed names a setting with no value: {', '.join(missing)}")
        if "insights_enabled" in named and not self.insights_choice:
            raise ValueError("changed names insights_enabled, so it needs insights_choice")
        return self


def insights_on(row: Any) -> bool:
    """True when Insights is ON for the mailbox of ``row`` (D-EM-76).

    The Python form of ``insights_store.opt_in_sql``, for the GET and the PUT
    answer: no row is ON, a row with no stamp is ON, and a stamped row reads
    its ``insights_enabled``. Fence: ``tests/unit/test_email_insights_job.py``.
    """
    if row is None or getattr(row, "insights_chosen_at", None) is None:
        return True
    return getattr(row, "insights_enabled", None) is not False


def _insights_available() -> bool:
    """True when Insights exists for the bound organization (task 6933).

    ``EMAIL_INSIGHTS`` and its organization list, through their ONE reader.
    The settings page draws the Insights switch only for True.
    """
    from gateway.routes.email.automation.insights_store import (
        insights_enabled,
    )
    return insights_enabled()


def auto_run_chosen(row: Any) -> bool:
    """True when the member chose Auto-run (task 2305, §12.3.13.7).

    A stored ``auto_run_chosen_at`` (an explicit act), or a stored
    ``auto_run = true``, is a choice. A row with ``auto_run = false`` and no
    stamp is not one: a save of another field wrote it from the GET body.
    No row is no choice. The GET and the PUT answer both use this rule.
    """
    if row is None:
        return False
    return (getattr(row, "auto_run_chosen_at", None) is not None
            or getattr(row, "auto_run", None) is True)


def _named_only(req: AssistantSettingsModel) -> AssistantSettingsModel:
    """*req* with only the settings that ``changed`` names (task 6954). Each
    other setting gets the default that the GET answers with no row. A new row
    stores these, and a stored row keeps its own (``_UPSERT_COLUMNS``).
    ``auto_run`` stays None, so ``auto_run_on`` gives it. A retired tier field
    stays, so ``_log_retired_model_fields`` still sees it (task 7197)."""
    named = set(req.changed or ())
    if named & set(_FOLLOW_UP_WAIT):
        first = next(n for n in _FOLLOW_UP_WAIT if n in named)
        wait = getattr(req, first)
        req = req.model_copy(update=dict.fromkeys(_FOLLOW_UP_WAIT, wait))
        named |= set(_FOLLOW_UP_WAIT)
    values = dict.fromkeys(_EMPTY_TEXTS, "")
    values |= {n: getattr(req, n) for n in (*named, *RETIRED_MODEL_FIELDS)}
    return AssistantSettingsModel.model_construct(
        account_id=req.account_id, changed=sorted(named),
        auto_run_choice=req.auto_run_choice and "auto_run" in named,
        insights_choice=req.insights_choice and "insights_enabled" in named,
        **values)


def _signature_upload_on() -> bool:
    """True when this server can host a signature image (WS-17 SG-1)."""
    from gateway.routes.email.signature_images import public_base_url

    return public_base_url() is not None


@router.get("/assistant/settings")
async def get_assistant_settings(
    account_id: str = Query(...),
    user: UserContext = Depends(get_current_user),
):
    """Get the assistant's About/signature/auto-run settings for an account."""
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous", level="send")
        row = (await db.execute(text(
            """SELECT about, auto_run, auto_run_chosen_at,
                      cold_email_blocker,
                      digest_frequency, personal_instructions, writing_style,
                      learned_writing_style,
                      draft_replies, follow_up_days, draft_confidence,
                      follow_up_awaiting_days, follow_up_needs_reply_days,
                      follow_up_auto_draft, digest_categories, digest_day_of_week,
                      digest_time_of_day, digest_send_to_email,
                      morning_brief_enabled,
                      multi_rule_execution, sensitive_data_protection,
                      org_domains, insights_enabled, insights_chosen_at
               FROM email_assistant_settings WHERE account_id = :aid"""
        ), {"aid": account_id})).fetchone()
        # The account's own email domain is ALWAYS treated as internal; surface
        # it (read-only) so the UI can show it as the always-included default.
        acc_row = (await db.execute(text(
            "SELECT email_address FROM email_accounts WHERE id = :aid"
        ), {"aid": account_id})).fetchone()
        from gateway.routes.email.automation.identity import _domain_of  # noqa: PLC0415
        own_domain = _domain_of(getattr(acc_row, "email_address", "") or "")
        awaiting = (getattr(row, "follow_up_awaiting_days", 0) if row else 0) or 0
        # Fall back to the legacy single field if the new column is still 0.
        if not awaiting and row:
            awaiting = getattr(row, "follow_up_days", 0) or 0
        from gateway.routes.email.signature import (  # noqa: PLC0415
            signature_forms,
            signature_text,
        )
        # WS-17 SG-2 (D-EM-66): the editor gets the stored free HTML, and the
        # composer seeds the text of the ``new`` form that the resolver gives.
        forms = await signature_forms(db, account_id)
        # A stored value always wins. With NO settings row, answer what the
        # engine does: drafting is ON only when a reply rule carries
        # DRAFT_EMAIL. A new mailbox has no rules, so it reads OFF (D-EM-6).
        # A mailbox from before D-EM-6 got DRAFT_EMAIL from the old presets
        # and reads ON, so the switch and the engine agree. The agent's
        # update_assistant_settings PUTs this body back, so a wrong answer
        # here would change the choice when it saved another field.
        if row and row.draft_replies is not None:
            draft_replies = bool(row.draft_replies)
        else:
            from gateway.routes.email.automation.rules import (
                reply_rule_drafts,
            )
            draft_replies = await reply_rule_drafts(db, account_id)
        # WS-17 EM-G11c2: the ONE auto_run reader, so a missing Gmail row
        # reads OFF here too. A PUT of this body then stores no ON that the
        # member did not choose.
        from gateway.routes.email.automation.rules import auto_run_on
        auto_run = await auto_run_on(db, account_id)
        return {
            "account_id": account_id,
            "about": row.about if row else "",
            "signature": forms.stored,
            # The SERVER's plain-text rendering of the signature — the composer
            # seeds this exact text into the body so the draft-write paths'
            # idempotent re-signing recognises it (a client-side re-derivation
            # could differ by whitespace and get double-signed).
            "signature_text": signature_text(forms.of("new")),
            # SG-5b (§23.3.6 decision 11): the text of a reply and of a forward.
            # Each one equals ``signature_text`` while the flag is off.
            "signature_text_reply": signature_text(forms.of("reply")),
            "signature_text_forward": signature_text(forms.of("forward")),
            # Each form that a stored draft can hold, in any ``reply_mode``.
            "signature_texts_held": [signature_text(f) for f in forms.held()],
            # SG-3d: the forms from before the last edits. They have a stricter
            # rule (``signature._earlier_place``), so they are a list of their own.
            "signature_texts_earlier": [signature_text(f) for f in forms.earlier],
            "auto_run": auto_run,
            # Read-only (task 2267, rule of task 2305): true when the member
            # chose Auto-run, so the client can tell "the member chose" from
            # "no stored choice". A row alone is no choice, because a save of
            # another field writes one. The PUT model has no such field, and
            # it ignores the one the screen sends back. ``auto_run`` above is
            # unchanged.
            "auto_run_chosen": auto_run_chosen(row),
            "cold_email_blocker": (row.cold_email_blocker if row else "OFF") or "OFF",
            "digest_frequency": (row.digest_frequency if row else "OFF") or "OFF",
            "personal_instructions": (
                getattr(row, "personal_instructions", None) if row else ""
            ) or "",
            "writing_style": (
                getattr(row, "writing_style", None) if row else ""
            ) or "",
            # Auto-derived from how the user edits this account's drafts.
            # Read-only and advisory (an explicit writing_style outranks it) —
            # surfaced so the chat assistant can match the same voice the
            # drafter already does, per account.
            "learned_writing_style": (
                getattr(row, "learned_writing_style", None) if row else ""
            ) or "",
            "draft_replies": draft_replies,
            "follow_up_days": awaiting,  # legacy alias
            "draft_confidence": (
                getattr(row, "draft_confidence", None) if row else None
            ) or "ALL_EMAILS",
            "follow_up_awaiting_days": awaiting,
            "follow_up_needs_reply_days": (
                getattr(row, "follow_up_needs_reply_days", 0) if row else 0
            ) or 0,
            "follow_up_auto_draft": (
                bool(row.follow_up_auto_draft)
                if row and getattr(row, "follow_up_auto_draft", None) is not None
                else False
            ),
            "digest_categories": (
                list(getattr(row, "digest_categories", None) or []) if row else []
            ),
            "digest_day_of_week": (
                getattr(row, "digest_day_of_week", 1) if row else 1
            ),
            "digest_time_of_day": (
                getattr(row, "digest_time_of_day", None) if row else None
            ) or "09:00",
            "digest_send_to_email": (
                bool(row.digest_send_to_email)
                if row and getattr(row, "digest_send_to_email", None) is not None
                else True
            ),
            "morning_brief_enabled": (
                bool(row.morning_brief_enabled)
                if row and getattr(row, "morning_brief_enabled", None) is not None
                else False
            ),
            "multi_rule_execution": (
                bool(row.multi_rule_execution)
                if row and getattr(row, "multi_rule_execution", None) is not None
                else False
            ),
            "sensitive_data_protection": (
                bool(row.sensitive_data_protection)
                if row and getattr(row, "sensitive_data_protection", None) is not None
                else True
            ),
            "org_domains": (
                list(getattr(row, "org_domains", None) or []) if row else []
            ),
            # D-EM-76: a missing row, or a row with no stamp, reads ON. The
            # rule of ``insights_store.opt_in_sql``, read in Python.
            "insights_enabled": insights_on(row),
            # Read-only (task 6933): False hides the Insights switch.
            "insights_available": _insights_available(),
            # Read-only: the account's own domain, always treated as internal.
            "own_domain": own_domain,
            # Read-only (WS-17 SG-1, §23.3.9): False when this server has no
            # https address to host a signature image. The editor turns its
            # upload button off.
            "signature_image_upload": _signature_upload_on(),
            # Only a save removes anything (the PUT answer). The key is here so
            # the GET and the PUT carry the same keys.
            "signature_removed": [],
        }


async def _sync_drafts(db: Any, account_id: str, enabled: bool) -> None:
    """inbox-zero parity: the "Auto draft replies" toggle adds or removes the
    DRAFT_EMAIL action on the "Reply" rule (like inbox-zero's
    enableDraftRepliesAction), so to-reply mail is auto-drafted when on."""
    try:
        from gateway.routes.email.automation.rules import (  # noqa: PLC0415
            sync_draft_reply_action,
        )
        # The wrapper's exit commit lands any action change this makes. A
        # failed statement aborts its transaction, so the savepoint keeps the
        # settings of this save (task 6954 review F2).
        async with db.begin_nested():
            await sync_draft_reply_action(db, account_id, enabled)
    except Exception as exc:  # noqa: BLE001 — best-effort; the settings save must not fail over it
        _log.warning("email.draft_replies_sync_failed",
                     account_id=account_id, error=str(exc)[:200])


@router.put("/assistant/settings")
async def put_assistant_settings(
    req: AssistantSettingsModel,
    user: UserContext = Depends(get_current_user),
):
    """Upsert the assistant settings for an account."""
    whole = req.changed is None
    if not whole:
        req = _named_only(req)
    changed = req.changed or []
    signature_saved = whole or "signature" in changed
    # WS-17 SG-1 (D-EM-70): a new HTML signature is cleaned on save, and each
    # `data:` image in it becomes a hosted image first. This runs BEFORE the
    # session below, because a hosted image runs a child process for up to
    # 10 s, and no session waits on it. A signature equal to the stored one
    # stays byte for byte.
    from gateway.routes.email.signature_images import (
        signature_for_save,
    )
    signature, signature_removed = req.signature, []
    if signature_saved:
        signature, signature_removed = await signature_for_save(
            req.account_id, user.email or "anonymous", req.signature)
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
        _log_retired_model_fields(req)
        # `follow_up_awaiting_days` is canonical; accept the legacy `follow_up_days`
        # as a fallback so older clients keep working.
        awaiting = req.follow_up_awaiting_days or req.follow_up_days or 0
        # Normalize + dedupe the extra org domains (the account's own domain is
        # always internal, so it never needs to be stored here).
        from gateway.routes.email.automation.identity import normalize_domain  # noqa: PLC0415
        org_domains = list(dict.fromkeys(
            nd for d in (req.org_domains or [])
            if isinstance(d, str) and (nd := normalize_domain(d))))
        # EM-G11c2 fix round 1: a body with no auto_run keeps the effective
        # choice, read before the upsert. The one reader decides.
        from gateway.routes.email.automation.rules import auto_run_on
        auto_run = (req.auto_run if req.auto_run is not None
                    else await auto_run_on(db, req.account_id))
        # Task 2305: only the member's own Auto-run act stamps the choice: the
        # marker AND a value. The upsert keeps a stamp that exists (COALESCE),
        # so no body clears it, and a body with no marker leaves it as it is.
        choice = req.auto_run_choice is True and req.auto_run is not None
        if not whole and "draft_replies" not in changed:
            # The value of a NEW row. A stored row keeps its own.
            from gateway.routes.email.automation.rules import reply_rule_drafts
            req.draft_replies = await reply_rule_drafts(db, req.account_id)
        # SG-3e: a draft from before this save can hold the old signature. A
        # save with no signature change must not read "" as a clear.
        from gateway.routes.email.signature import keep_pasted
        if signature_saved:
            await keep_pasted(db, req.account_id, signature)
        saved = (await db.execute(text(
            """INSERT INTO email_assistant_settings
                 (account_id, about, signature, auto_run, auto_run_chosen_at,
                  cold_email_blocker,
                  digest_frequency,
                  personal_instructions,
                  writing_style, draft_replies, follow_up_days, draft_confidence,
                  follow_up_awaiting_days, follow_up_needs_reply_days,
                  follow_up_auto_draft, digest_categories, digest_day_of_week,
                  digest_time_of_day, digest_send_to_email, morning_brief_enabled,
                  multi_rule_execution, sensitive_data_protection, org_domains,
                  insights_enabled, insights_chosen_at, updated_at)
               VALUES (:aid, :about, :sig, :auto,
                       CASE WHEN CAST(:choice AS boolean) THEN now() END,
                       :cold,
                       :digest,
                       :pi, :ws, :dr, :fu, :dc, :fua, :funr, :fuad, :dcat,
                       :ddow, :dtod, :dste, :mbe, :mre, :sdp, :orgd,
                       CASE WHEN CAST(:ins_choice AS boolean)
                            THEN CAST(:ins AS boolean) ELSE false END,
                       CASE WHEN CAST(:ins_choice AS boolean) THEN now() END,
                       now())
               ON CONFLICT (account_id) DO UPDATE SET
                 """ + _UPSERT_COLUMNS + """,
                 auto_run_chosen_at = COALESCE(
                     email_assistant_settings.auto_run_chosen_at,
                     EXCLUDED.auto_run_chosen_at),
                 insights_enabled = CASE WHEN CAST(:ins_choice AS boolean)
                     THEN EXCLUDED.insights_enabled
                     ELSE email_assistant_settings.insights_enabled END,
                 insights_chosen_at = CASE WHEN CAST(:ins_choice AS boolean)
                     THEN EXCLUDED.insights_chosen_at
                     ELSE email_assistant_settings.insights_chosen_at END,
                 updated_at = now()
               RETURNING learned_writing_style, auto_run, auto_run_chosen_at,
                         insights_enabled, insights_chosen_at, draft_replies"""
        ), {"aid": req.account_id, "about": req.about, "sig": signature,
            "auto": auto_run, "choice": choice,
            "cold": req.cold_email_blocker or "OFF",
            "digest": req.digest_frequency or "OFF",
            "pi": req.personal_instructions, "ws": req.writing_style,
            "dr": req.draft_replies, "fu": awaiting,
            "dc": req.draft_confidence or "ALL_EMAILS",
            "fua": awaiting, "funr": req.follow_up_needs_reply_days or 0,
            "fuad": req.follow_up_auto_draft,
            "dcat": list(req.digest_categories or []),
            "ddow": req.digest_day_of_week,
            "dtod": req.digest_time_of_day or "09:00",
            "dste": req.digest_send_to_email,
            "mbe": req.morning_brief_enabled,
            "mre": req.multi_rule_execution,
            "sdp": req.sensitive_data_protection,
            "orgd": org_domains,
            "ins": bool(req.insights_enabled),
            "ins_choice": req.insights_choice is True,
            "whole": whole, "changed": changed})).fetchone()
        # The rule follows the STORED switch: with ``changed``, a save of
        # another setting must not put back the value of an old body.
        await _sync_drafts(db, req.account_id,
                           req.draft_replies if whole else bool(saved.draft_replies))
        if whole:
            acc_row = (await db.execute(text(
                "SELECT email_address FROM email_accounts WHERE id = :aid"
            ), {"aid": req.account_id})).fetchone()
            from gateway.routes.email.automation.identity import _domain_of  # noqa: PLC0415
            from gateway.routes.email.signature import signature_forms, signature_text
            # WS-17 SG-2 (D-EM-66): the composer seeds the text of the ``new`` form.
            forms = await signature_forms(db, req.account_id, stored=signature or "")
            own_domain = _domain_of(getattr(acc_row, "email_address", "") or "")
            # The answer carries EVERY key the GET carries. SettingsTab keeps this
            # body as its state and PUTs it back on the next change, so a missing
            # key is stored as its model default. That is how morning_brief_enabled
            # turned itself off. Fence: test_the_put_answer_carries_every_get_key.
            return {
                "account_id": req.account_id,
                "about": req.about or "",
                "signature": signature or "",
                "signature_text": signature_text(forms.of("new")),
                # SG-5b (§23.3.6 decision 11): the text of a reply and of a forward.
                # Each one equals ``signature_text`` while the flag is off.
                "signature_text_reply": signature_text(forms.of("reply")),
                "signature_text_forward": signature_text(forms.of("forward")),
                # Each form that a stored draft can hold, in any ``reply_mode``.
                "signature_texts_held": [signature_text(f) for f in forms.held()],
                # SG-3d: the forms from before the last edits. They have a stricter
                # rule (``signature._earlier_place``), so they are a list of their own.
                "signature_texts_earlier": [signature_text(f) for f in forms.earlier],
                "auto_run": auto_run,
                # Task 2305: the GET's rule over the row that the upsert
                # RETURNs. A save of another field is no choice.
                "auto_run_chosen": auto_run_chosen(saved),
                "cold_email_blocker": req.cold_email_blocker or "OFF",
                "digest_frequency": req.digest_frequency or "OFF",
                "personal_instructions": req.personal_instructions or "",
                "writing_style": req.writing_style or "",
                # Read-only, so the upsert RETURNs the stored value.
                "learned_writing_style": (
                    getattr(saved, "learned_writing_style", None) or ""),
                "draft_replies": req.draft_replies,
                "follow_up_days": awaiting,
                "draft_confidence": req.draft_confidence or "ALL_EMAILS",
                "follow_up_awaiting_days": awaiting,
                "follow_up_needs_reply_days": req.follow_up_needs_reply_days or 0,
                "follow_up_auto_draft": req.follow_up_auto_draft,
                "digest_categories": list(req.digest_categories or []),
                "digest_day_of_week": req.digest_day_of_week,
                "digest_time_of_day": req.digest_time_of_day or "09:00",
                "digest_send_to_email": req.digest_send_to_email,
                "morning_brief_enabled": req.morning_brief_enabled,
                "multi_rule_execution": req.multi_rule_execution,
                "sensitive_data_protection": req.sensitive_data_protection,
                "org_domains": org_domains,
                # D-EM-76: the stored choice, which the upsert RETURNs. A body
                # with no marker changes nothing.
                "insights_enabled": insights_on(saved),
                "insights_available": _insights_available(),
                "own_domain": own_domain,
                "signature_image_upload": _signature_upload_on(),
                # WS-17 SG-1 (D-EM-70): each link or image address that the clean
                # of THIS save removed, so the dialog can name it.
                "signature_removed": signature_removed,
            }
    # With ``changed``, the answer is the STORED state, read after the commit:
    # this save and each save before it.
    answer = await get_assistant_settings(account_id=req.account_id, user=user)
    return {**answer, "signature_removed": signature_removed}


class KnowledgeModel(BaseModel):
    id: str | None = None
    account_id: str
    title: str
    content: str


@router.get("/knowledge")
async def list_knowledge(
    account_id: str = Query(...),
    user: UserContext = Depends(get_current_user),
):
    """List the account's knowledge-base entries (used when drafting replies)."""
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous", level="send")
        # Suggested entries (voice-profile candidates awaiting review) first,
        # so they surface for approval instead of sinking below the fold.
        rows = (await db.execute(text(
            """SELECT id, title, content, source, status, updated_at
               FROM email_knowledge
               WHERE account_id = :aid
               ORDER BY (status = 'suggested') DESC, updated_at DESC"""
        ), {"aid": account_id})).fetchall()
        return {"entries": [
            {"id": str(r.id), "account_id": account_id, "title": r.title,
             "content": r.content,
             "source": getattr(r, "source", None) or "manual",
             "status": getattr(r, "status", None) or "active",
             "updated_at": r.updated_at.isoformat() if r.updated_at else None}
            for r in rows
        ]}


@router.post("/knowledge")
async def create_knowledge(
    req: KnowledgeModel,
    user: UserContext = Depends(get_current_user),
):
    """Add (or overwrite by title) a knowledge-base entry."""
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
        kid = str(uuid4())
        # A user-authored save is manual + active — including when it lands on
        # a title the voice-profile builder had only 'suggested': re-authoring
        # it IS the approval.
        await db.execute(text(
            """INSERT INTO email_knowledge
                 (id, account_id, title, content, source, status)
               VALUES (:id, :aid, :title, :content, 'manual', 'active')
               ON CONFLICT (account_id, title) DO UPDATE SET
                 content = EXCLUDED.content, source = 'manual',
                 status = 'active', updated_at = now()"""
        ), {"id": kid, "aid": req.account_id, "title": req.title,
            "content": req.content})
        return {"id": kid, "account_id": req.account_id, "title": req.title,
                "content": req.content}


@router.patch("/knowledge/{kid}")
async def update_knowledge(
    kid: str,
    req: KnowledgeModel,
    user: UserContext = Depends(get_current_user),
):
    """Edit a knowledge-base entry."""
    async with _tenant_session() as db:
        owner = (await db.execute(text(
            """SELECT ek.id FROM email_knowledge ek
               JOIN email_accounts ea ON ek.account_id = ea.id
               WHERE ek.id = :id AND """
            + mailbox_predicate("ea", uid="uid", level="manage")
        ), {"id": kid, "uid": user.email or "anonymous"})).fetchone()
        if not owner:
            raise HTTPException(status_code=404, detail="Not found")
        await db.execute(text(
            """UPDATE email_knowledge SET title = :title, content = :content,
                      updated_at = now() WHERE id = :id"""
        ), {"id": kid, "title": req.title, "content": req.content})
        return {"id": kid, "account_id": req.account_id, "title": req.title,
                "content": req.content}


@router.delete("/knowledge/{kid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_knowledge(
    kid: str,
    user: UserContext = Depends(get_current_user),
):
    """Delete a knowledge-base entry."""
    async with _tenant_session() as db:
        res = await db.execute(text(
            """DELETE FROM email_knowledge ek USING email_accounts ea
               WHERE ek.id = :id AND ek.account_id = ea.id
                 AND """
            + mailbox_predicate("ea", uid="uid", level="manage")
        ), {"id": kid, "uid": user.email or "anonymous"})
        if res.rowcount == 0:
            raise HTTPException(status_code=404, detail="Not found")


async def _llm_writing_style(samples: list[str]) -> str:
    """Summarize the user's writing style from sample sent emails.

    A generation task → runs on the powerful tier with the input fitted to the
    model's context window (acompletion_with_fallback handles keys + fitting)."""
    try:
        from acb_llm.context import acompletion_with_fallback  # noqa: PLC0415
        from email_ingestion.llm_cap import llm_slot
        joined = "\n\n---\n\n".join(samples)
        sys_prompt = (
            "Analyze the user's sent emails and describe their writing style as a "
            "short, reusable style guide (4-6 bullet points). Cover typical "
            "length, greeting/sign-off habits, formality, sentence style, and any "
            "distinctive traits. Phrase each point as an instruction a writer "
            "could follow, e.g. 'Keep replies to 2-3 short sentences.' Output ONLY "
            "the guide."
        )
        # A member drives the writing style, so the slot binds nothing (EM-T4b).
        async with llm_slot():
            resp, _ = await acompletion_with_fallback(
                model="tier-powerful",
                messages=[{"role": "system", "content": sys_prompt},
                          {"role": "user", "content": joined[:8000]}],
                temperature=0, max_tokens=1500,
                feature="email.voice_profile", job="writing",
            )
        return (resp.choices[0].message.content or "").strip()
    except Exception as exc:  # noqa: BLE001
        _log.warning("email.writing_style_failed", error=str(exc)[:200])
        return ""


@router.post("/assistant/writing-style/generate")
async def generate_writing_style(
    account_id: str = Query(...),
    user: UserContext = Depends(get_current_user),
):
    """Derive a writing-style guide from the account's recent sent mail + save it."""
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous")
        rows = (await db.execute(text(
            """SELECT body_text FROM email_messages
               WHERE account_id = :aid AND LOWER(folder) = 'sent'
               ORDER BY received_at DESC LIMIT 25"""
        ), {"aid": account_id})).fetchall()
        # Strip the quoted chain from each sent message: the style guide must
        # describe the OWNER's voice, not the correspondents' prose quoted
        # beneath every reply (which would otherwise dominate the samples).
        samples = [
            s for s in (
                split_quoted_text((r.body_text or "").strip())[0].strip()[:1200]
                for r in rows
            ) if s
        ][:15]
        if not samples:
            raise HTTPException(
                status_code=400, detail="No sent emails to analyze yet.")
        style = await _llm_writing_style(samples)
        if not style:
            raise HTTPException(
                status_code=502, detail="Could not derive a writing style.")
        # This can create the FIRST settings row. A new row stores what the
        # engine does now (reply_rule_drafts), never the column default. A
        # mailbox from before D-EM-6 drafts through its Needs Reply rule, and a
        # stored false would show the switch OFF while the engine drafts. The
        # DO UPDATE does not name draft_replies, so a stored choice stays.
        # WS-17 EM-G11c2 fix round 1 (P1): the same rule for auto_run. The
        # column default is false, so a first row that omits it turned OFF
        # the rules, the Reply Zero labels and the sweep of an Outlook mailbox
        # with one click. The new row stores what `auto_run_on` reads now.
        from gateway.routes.email.automation.rules import (
            auto_run_on,
            reply_rule_drafts,
        )
        await db.execute(text(
            """INSERT INTO email_assistant_settings
                 (account_id, writing_style, draft_replies, auto_run, updated_at)
               VALUES (:aid, :ws, :dr, :auto, now())
               ON CONFLICT (account_id) DO UPDATE SET
                 writing_style = EXCLUDED.writing_style, updated_at = now()"""
        ), {"aid": account_id, "ws": style,
            "dr": await reply_rule_drafts(db, account_id),
            "auto": await auto_run_on(db, account_id)})
        # Index the derived style into Mem0 — keyed PER ACCOUNT so a user's other
        # mailboxes don't inherit this inbox's writing voice (see
        # email_memory_scope). The drafter reads it back under the same scope.
        # WS-17 EM-G11f2 item 2: only a key that a disconnect purges. A missing
        # owner is "anonymous", the owner that the disconnect route keys on.
        scope = writable_memory_scope(user.email or "anonymous", account_id,
                                      "writing_style")
        try:
            if scope is not None:
                from acb_memory import add_memories_background  # noqa: PLC0415
                await add_memories_background(
                    scope,
                    [{"role": "assistant",
                      "content": f"My email writing style: {style}"}],
                    agent_id="email",
                )
        except Exception:  # noqa: BLE001
            pass
        return {"writing_style": style}


@router.get("/learned-patterns")
async def list_learned_patterns(
    account_id: str = Query(...),
    user: UserContext = Depends(get_current_user),
):
    """Preferences the assistant has learned from the user's draft edits.

    Each row holds ``applies`` (task 6913). It is false for a DOMAIN memory
    of a free mail host, because ``drafting._fetch_reply_memories`` leaves
    that row out of each draft. The row stays, so the member can delete it. A
    PREFERENCE row of this kind still feeds the learned writing style.
    """
    async with _tenant_session() as db:
        account_id = await resolve_account_filter(
            db, account_id, user.email or "anonymous", required=True)
        await _assert_account_owner(db, account_id, user.email or "anonymous", level="send")
        rows = (await db.execute(text(
            """SELECT id, pattern, weight, kind, scope_type, scope_value
               FROM email_learned_patterns
               WHERE account_id = :aid
               ORDER BY weight DESC, updated_at DESC, id DESC"""
        ), {"aid": account_id})).fetchall()
        return {"patterns": [
            {"id": str(r.id), "pattern": r.pattern, "weight": r.weight,
             "kind": getattr(r, "kind", None),
             "scope_type": getattr(r, "scope_type", None),
             "scope_value": getattr(r, "scope_value", None),
             "applies": not (
                 getattr(r, "scope_type", None) == "DOMAIN"
                 and (getattr(r, "scope_value", None) or "").lower() in CONSUMER_DOMAINS
             )}
            for r in rows
        ]}


@router.delete("/learned-patterns/{pid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_learned_pattern(
    pid: str,
    user: UserContext = Depends(get_current_user),
):
    """Forget a learned preference."""
    async with _tenant_session() as db:
        res = await db.execute(text(
            """DELETE FROM email_learned_patterns lp USING email_accounts ea
               WHERE lp.id = :id AND lp.account_id = ea.id
                 AND """
            + mailbox_predicate("ea", uid="uid", level="manage")
        ), {"id": pid, "uid": user.email or "anonymous"})
        if res.rowcount == 0:
            raise HTTPException(status_code=404, detail="Not found")
