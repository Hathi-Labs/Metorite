"""Gateway side of the post-sync hook wiring (C2 layering inversion).

Registers the email rule / categorize / classify / digest / follow-up jobs into
the ingestion scheduler's registry at app startup, so the scheduler runs them
WITHOUT importing up into the gateway. Call :func:`register_email_post_sync_hooks`
once from the gateway lifespan, before background sync starts.
"""

from __future__ import annotations

import functools
from datetime import datetime
from typing import Any

from acb_common.db import mark_background, release_background
from email_ingestion.post_sync import (
    classify_one_at_a_time,
    register_post_sync_hooks,
)
from gateway.db import current_tenant
from gateway.routes.email.automation import rule_once
from gateway.routes.email.core import _get_db, _log, _tenant_session


async def mailbox_owner(account_id: str) -> str | None:
    """The member who owns a mailbox, from ``email_accounts``. Never raises.

    The row's ``user_id`` is the owner's address. It is a stored fact, so a
    job may bind it VERIFIED (H-73). ``None`` when the row is gone or the read
    fails, and the job then runs memberless rather than as a bystander.

    **Two paths (EM-T1b-1 item 7).** When a tenant is bound (the sync loop,
    the webhook, a request job), the read runs inside ``tenant_session()``,
    so it returns the owner under FORCE RLS. When no tenant is bound, it
    keeps ONE unbound TENANT-DISCOVERY read
    (``test_db_engine_seam.H2_TENANT_DISCOVERY_SITES``). Under FORCE RLS that
    read returns zero rows, and the job fails CLOSED to memberless.
    """
    from sqlalchemy import text

    sql = text("SELECT user_id FROM email_accounts WHERE id = :aid")
    try:
        if current_tenant():
            async with _tenant_session() as db:
                row = (await db.execute(sql, {"aid": account_id})).fetchone()
        else:
            db = await _get_db()
            try:
                row = (await db.execute(sql, {"aid": account_id})).fetchone()
            finally:
                await db.close()
    except Exception as exc:  # noqa: BLE001
        _log.warning("email.mailbox_owner_unresolved", account_id=account_id,
                     error=str(exc)[:200])
        return None
    return str(row.user_id) if row is not None and row.user_id else None


def as_mailbox_owner(fn: Any) -> Any:
    """Run a per-mailbox job AS the mailbox's owner (H-152).

    🔴 **The sync loop's model calls named nobody.** Rules, Reply Zero, the
    morning brief and the follow-up drafts all run from the email sync loop or
    the Microsoft Graph webhook. Neither has a session. So every call reached
    the Router with no member, which the per-box deployment key refuses.

    ⚠️ The owner is read from ``email_accounts`` by the ``account_id`` the
    loop holds, never from mail content. ``job_member_scope`` also DROPS the
    member a loop inherited from the request that started it, so a mailbox
    never bills whoever last saved its settings.

    WS-17 EM-T4b: it also opens the automation scope of the mailbox, so the
    cap and the daily budget bind each model call of the job.

    Fences: ``tests/unit/test_background_ai_member.py::TestTheEmailJobs`` and
    ``tests/unit/test_email_llm_cap.py``.
    """

    @functools.wraps(fn)
    async def _wrapped(account_id: str, *args: Any, **kwargs: Any) -> Any:
        from acb_common import job_member_scope
        from email_ingestion.llm_cap import automation_scope

        # H-390: a job holds a bounded share of the pool, so a member read
        # keeps its headroom. The mark covers the owner read below too.
        bg = mark_background()
        try:
            owner = await mailbox_owner(account_id)
            with (
                job_member_scope(owner, app="email", agent="email.automation"),
                automation_scope(account_id),
            ):
                return await fn(account_id, *args, **kwargs)
        finally:
            release_background(bg)

    return _wrapped


async def auto_run_rules_for_account(account_id: str) -> None:
    """Auto-run Assistant rules on newly-synced mail (opt-in per account).

    The switch is ``email_assistant_settings.auto_run``, read through the
    ONE helper ``rules.auto_run_on`` (WS-17 EM-G11c2, §12.3.13.7). A stored
    OFF stops the run. A missing row stops it for Gmail, so a new Gmail
    mailbox runs no rule action until the member chooses Auto-run. A missing
    row keeps Outlook ON, as before.

    Task 5636 (owner 2026-12-08): for an org that
    ``EMAIL_DEFAULT_RULES_ORGS`` lists, the hook first gives the mailbox the
    preset rules once, after its first sync (``rules.seed_default_rules_once``),
    and a missing Gmail row reads ON. A quiet mailbox seeds at its next new
    mail. With the flag off, nothing changes. Moved here from
    ``email_ingestion.scheduler`` as part of the layering inversion — it is
    gateway-domain logic (it needs the gateway DB helper + the rules worker).
    """
    from gateway.routes.email.automation.rules import (
        auto_run_on,
        seed_default_rules_once,
    )
    from gateway.routes.email.automation.runner import _run_rules_job
    from sqlalchemy import text

    # EM-T1b-1: the sync loop binds the organization of the mailbox, and the
    # webhook and the request jobs run bound too. With no tenant bound this
    # raises TenantUnbound, and `process_new_mail` logs it.
    # Task 5636: its own transaction, so a failed seed rolls back its claim
    # and the rule run below still goes on.
    try:
        async with _tenant_session() as db:
            seeded = await seed_default_rules_once(db, account_id)
        if seeded:
            _log.info("email.default_rules_seeded", account_id=account_id,
                      rules=len(seeded))
    except Exception as exc:
        _log.warning("email.default_rules_seed_failed", account_id=account_id,
                     error_type=type(exc).__name__)
    async with _tenant_session() as db:
        # Before the switch: a run by hand can leave a claim with Auto-run off.
        await rule_once.tidy(db, account_id)
        if not await auto_run_on(db, account_id):
            return
        has_rule = (
            await db.execute(
                text(
                    "SELECT 1 FROM email_rules "
                    "WHERE account_id = :aid AND enabled = true LIMIT 1"
                ),
                {"aid": account_id},
            )
        ).fetchone()
        if not has_rule:
            return
    await _run_rules_job(account_id, 50, False, "scheduler")


# H-285: mailboxes whose Reply Zero classify runs now. One gateway process
# holds it, and the sync loop, the webhook and the manual sync all run there.
# `hold_mailbox` does not fit. It queues a caller, it raises when the wait is
# too long, and it makes a sync skip. This guard skips the second classify and
# never blocks a sync.
_classifying: set[str] = set()


async def classify_threads_once(account_id: str) -> None:
    """Run ``_maybe_classify_threads``, one run for a mailbox at a time.

    With ``email_classify_one_at_a_time`` on, a call for a mailbox that
    already runs returns at once. That skip loses no work. The running call
    selects the rows that need a status, and each later cycle selects them
    again, so a row that the running call misses waits for the next cycle.
    A different mailbox runs. The guard clears on every exit, a raise and a
    cancel included. With the flag off, every call runs.
    """
    from gateway.routes.email.automation.replyzero import _maybe_classify_threads

    if not classify_one_at_a_time():
        await _maybe_classify_threads(account_id)
        return
    if account_id in _classifying:
        _log.info("sync.classify_threads_skipped_busy", account_id=account_id)
        return
    _classifying.add(account_id)
    try:
        await _maybe_classify_threads(account_id)
    finally:
        _classifying.discard(account_id)


@as_mailbox_owner
async def process_new_mail(account_id: str) -> None:
    """The shared new-mail pipeline (H1): auto-run rules → sweep the leftovers →
    categorize senders → classify threads (Reply Zero) → auto-archive → CRM
    auto-lead.

    Order matters. The rules run first and are the only thing that *classifies*.
    The sweep then projects that (plus learned patterns) onto inbox mail the
    rules never reached — the rule run is capped per cycle, and mail processed
    before a rule existed is stamped ``rules_processed_at`` and never revisited,
    so without this step a real backlog stays permanently uncategorized and
    invisible to the Email Cleaner. Sender rollup runs after both so it sees the
    complete label set.

    The CRM auto-lead step (WS-26d-autolead) runs LAST, and after auto-archive
    on purpose: it considers what is still in the INBOX once the account's own
    automation has finished with it, so mail the user's rules said "I do not
    need to see this" about never becomes a lead. It is also the only step here
    that belongs to another app — it lives in ``routes/crm/auto_lead.py``,
    because what it does is write a CRM record.

    Each step is isolated so one failure never skips the rest (same guarantee the
    scheduler loop gave when these were separate steps). Registered as the
    ``on_new_mail`` hook AND called directly by the manual-sync route + webhook,
    so new mail is processed identically however it arrived.
    """
    from gateway.routes.email.automation.cleanup import sweep_uncategorized
    from gateway.routes.email.automation.senders import (
        _categorize_senders_job,
        _maybe_auto_archive,
    )

    try:
        await auto_run_rules_for_account(account_id)
    except Exception as exc:  # noqa: BLE001
        _log.warning("sync.auto_run_failed", account_id=account_id, error=str(exc)[:200])
    try:
        # Bounded per cycle by LABELS WRITTEN, not rows read. Each label is a
        # provider round-trip; reading a page is one indexed query.
        #
        # This used to cap the SCAN at 100. The sweep is ordered newest-first
        # and restarts at offset 0 every cycle, so a block of no-evidence mail
        # at the top was re-read forever and nothing behind it was ever reached
        # — production logged "scanned: 100, applied: 0, no_evidence: 100" every
        # five minutes with 575 older messages waiting behind the wall.
        #
        # EM-G11c2 (§12.3.13.7, G4): the sweep of a sync cycle obeys the
        # member's Auto-run choice. With Auto-run OFF it writes no label.
        await sweep_uncategorized(account_id, 5000, dry_run=False,
                                  owner="scheduler", max_apply=100,
                                  obey_auto_run=True)
    except Exception as exc:  # noqa: BLE001
        _log.warning("sync.cleanup_sweep_failed", account_id=account_id,
                     error=str(exc)[:200])
    try:
        # WS-17 HIST-2b: the automatic run leaves history out of its counts.
        await _categorize_senders_job(account_id, 25, automatic=True)
    except Exception as exc:  # noqa: BLE001
        _log.warning("sync.categorize_failed", account_id=account_id, error=str(exc)[:200])
    try:
        await classify_threads_once(account_id)
    except Exception as exc:  # noqa: BLE001
        _log.warning("sync.classify_threads_failed", account_id=account_id,
                     error=str(exc)[:200])
    try:
        await _maybe_auto_archive(account_id)
    except Exception as exc:  # noqa: BLE001
        _log.warning("sync.auto_archive_failed", account_id=account_id,
                     error=str(exc)[:200])
    try:
        # WS-26d-autolead. ⚠️ The flag is checked HERE, before the step is
        # entered — never inside it. With CRM_AUTO_LEAD off the step is not
        # imported, not called, opens no session and issues no query; a gate
        # that lived inside `create_leads_from_new_mail` would open a database
        # session on every sync cycle of every mailbox to discover it had
        # nothing to do.
        #
        # The predicate itself is imported above the gate, and that is
        # deliberate: `auto_lead_enabled` is the flag's ONE definition, and
        # reading `settings.crm_auto_lead` here instead would make two places
        # responsible for agreeing what the flag means — which is how a loop
        # ends up running with its flag off (the `sync_enabled` precedent).
        # The cost is one `sys.modules` lookup, since `routes/crm` is mounted
        # by `main.py` at boot regardless of this flag.
        #
        # ⚠️ Divergence from the five steps above, on purpose: the import sits
        # INSIDE the try. A `routes/crm` module that fails to import must be
        # logged like any other CRM failure, not raised out of the mail path.
        from gateway.routes.crm.auto_lead import auto_lead_enabled

        if auto_lead_enabled():
            from gateway.routes.crm.auto_lead import create_leads_from_new_mail

            await create_leads_from_new_mail(account_id)
    except Exception as exc:  # noqa: BLE001
        _log.warning("sync.auto_lead_failed", account_id=account_id,
                     error=str(exc)[:200])
    try:
        # WS-58 MD-5a: LAST, after every step that changes the mailbox.
        await bump_my_day_owner(account_id)
    except Exception as exc:
        _log.warning("sync.my_day_bump_failed", account_id=account_id,
                     error_type=type(exc).__name__)


async def bump_my_day_owner(account_id: str) -> None:
    """New mail bumps the My Day version of the mailbox OWNER, so the owner's
    next feed read misses the cache (``my_day_feed.md`` §8.4 items 1 and 19).

    Only the ``on_new_mail`` hook calls this. A change from
    ``classify_threads``, or from a path that skips ``on_new_mail``, waits for
    the time edge, 600 seconds at most. A member who reads a mailbox but does
    not own it waits the same way (§8.4 item 8).

    The owner comes from ``email_accounts`` (:func:`mailbox_owner`), and the
    org is the tenant the sync loop bound. With ``MY_DAY_CACHE`` off this
    reads nothing and sends nothing.
    """
    from gateway.routes.shell import cache

    if not cache.enabled():
        return
    org = current_tenant()
    if not org:
        return
    await cache.bump_member(org, await mailbox_owner(account_id))


async def learn_label_changes(
    account_id: str, changes: list, started_at: datetime | None = None,
) -> None:
    """Post-sync hook: learn FROM-classification patterns from the manual label
    changes the scheduler captured during persist (``(message, old_categories)``
    pairs). Runs the SAME orchestration the manual-sync route uses, so the
    background sync path — which is what actually polls every ~300s — finally
    learns from label changes instead of dropping them.

    EM-T1b-1: the orchestration opens its own ``tenant_session()`` for the
    pattern writes, so it reads the organization the sync loop bound.
    *started_at* is the start of the sync, by the database clock (task 6501).
    """
    from gateway.routes.email.transport.sync import (
        learn_from_label_change_events,
    )

    try:
        await learn_from_label_change_events(account_id, changes, started_at)
    except Exception as exc:  # noqa: BLE001
        _log.warning("email.label_learn_hook_failed", account_id=account_id,
                     error=str(exc)[:200])


def check_decide_wiring() -> None:
    """The startup check of EM-T5b-2 (item 9). Never raises.

    In ``on`` an email gets a decision from ``decide`` or none at all, with
    no LLM path (D-EM-8). So a box that sets a feature ``on`` and cannot
    reach ``decide`` leaves every such email undecided, and nothing else
    says why. This logs ``email.decide_not_wired`` at error level, once for
    each call, when a feature is ``on`` and ``decide_enabled`` is false or
    ``router_is_wired()`` is false. It logs nothing when no feature is
    ``on``, or when the box is wired. The line holds feature names and two
    booleans, and no secret.

    Fence: ``tests/unit/test_email_decide_on.py``.
    """
    try:
        from acb_common import get_settings
        from acb_llm.routed import router_wired
        from gateway import decide_features

        features = decide_features.configured_on()
        if not features:
            return
        enabled = bool(getattr(get_settings(), "decide_enabled", False))
        # Through `acb_llm.routed`: the gateway may not add an importer of the
        # Console client (`test_console_dependency_boundary.py`).
        wired = router_wired()
        if enabled and wired:
            return
        _log.error("email.decide_not_wired", decide_features=list(features),
                   decide_enabled=enabled, router_wired=wired)
    except Exception as exc:  # a check never stops startup
        _log.warning("email.decide_wiring_check_failed",
                     error_type=type(exc).__name__)


def register_email_post_sync_hooks() -> None:
    """Register every email post-sync callback into the scheduler registry.

    Imports the individual jobs from their own modules (not the package
    ``__init__``) so the wiring is explicit, and lazily (inside this function)
    so importing this module during app import can't create a cycle.

    EM-T5b-2 item 9: it also runs :func:`check_decide_wiring`, once.
    """
    from gateway.calendar_sync.flags import invites_allowed
    from gateway.calendar_sync.invites import apply_mail_invite
    from gateway.routes.email.automation.followups import (
        _maybe_send_follow_up_reminders,
    )
    from gateway.routes.email.automation.insights_job import extract_insights
    from gateway.routes.email.automation.label_sweep import push_again
    from gateway.routes.email.digest import _maybe_send_digest
    from gateway.routes.email.transport.attachment_texts import queue_new_mail
    from gateway.routes.email.transport.imap_inline_files import fill_old_mail
    from gateway.routes.email.transport.sync import _ensure_subscription

    async def _classify_threads(account_id: str) -> None:
        # Registered separately from process_new_mail so it runs EVERY cycle.
        # It drains a backlog of unclassified threads, so gating it on new mail
        # arriving left a quiet mailbox permanently behind.
        await classify_threads_once(account_id)

    async def _follow_up(account_id: str) -> None:
        # Follow-up reminders return a small stats dict; the scheduler runs it
        # fire-and-forget, so drop the return to match the hook's () -> None shape.
        await _maybe_send_follow_up_reminders(account_id)
        # Task 6501: after the scan and its heal of held threads, so the labels
        # in the app are settled. It reads nothing with its flag off.
        await push_again(account_id)

    # H-152: the three hooks that call a model run as the mailbox owner.
    # `process_new_mail` carries its own decorator, because the manual-sync
    # route and the Graph webhook call it directly.
    register_post_sync_hooks(
        on_new_mail=process_new_mail,
        classify_threads=as_mailbox_owner(_classify_threads),
        # WS-17 EM-T14b-2: NOT wrapped here. It reads its flag first and wraps
        # itself in as_mailbox_owner after, so with the flag off the hook
        # opens no session (§13.5 item 1).
        extract_insights=extract_insights,
        # MIQ-2: it only queues jobs, and no model runs, so it needs no owner.
        store_attachment_texts=queue_new_mail,
        # Task 6040: no model runs, so it needs no owner.
        fill_old_mail=fill_old_mail,
        send_digest=as_mailbox_owner(_maybe_send_digest),
        send_follow_up_reminders=as_mailbox_owner(_follow_up),
        ensure_subscription=as_mailbox_owner(_ensure_subscription),
        learn_label_changes=learn_label_changes,
        # CE-16b: the calendar reads the invite of a mail. No model runs.
        invites_wanted=invites_allowed,
        apply_mail_invite=apply_mail_invite,
    )
    _log.info("email.post_sync_hooks_registered")
    check_decide_wiring()
