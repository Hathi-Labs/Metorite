"""Post-sync hook registry — the gateway registers its rule / classify / digest
callbacks here at startup so the ingestion scheduler can run them WITHOUT
importing up into the gateway package.

Historically the scheduler lazy-imported ``gateway.routes.email`` to run these
post-sync jobs — an ``email_ingestion -> gateway`` dependency, i.e. the *lower*
layer reaching *up* into the higher one (the C2 layering inversion). Now the
direction is correct: the gateway (higher layer) imports this module and
registers its callbacks; the scheduler (this package) only ever reads the
registry.

Every hook is optional and takes a single ``account_id``; an unregistered hook
is a no-op, so ``email_ingestion`` still runs standalone (e.g. in unit tests, or
any process that syncs mail without the gateway wired in).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

PostSyncHook = Callable[[str], Awaitable[None]]
# Unlike the plain hooks, the label-learning hook needs the per-message data the
# scheduler captured DURING persist — it takes ``(account_id, changes)`` where
# ``changes`` is a list of ``(message, old_categories)`` pairs (the categories a
# message had BEFORE this sync's upsert overwrote them). See ``learn_label_changes``.
# The third argument is the start of the sync by the database clock, or None
# (task 6501).
LabelLearnHook = Callable[..., Awaitable[None]]
# CE-16b. ``(org)``: whether the calendar reads the invites of this org.
InvitesWantedHook = Callable[[str], bool]
# ``(db, org, account_id, data, *, message_id, from_email, folder) -> word``.
# It writes in the session of the caller and never commits.
MailInviteHook = Callable[..., Awaitable[str]]


@dataclass
class PostSyncHooks:
    """The callbacks the scheduler invokes after a successful account sync."""

    # The new-mail pipeline (auto-run rules → categorize senders → classify
    # threads → auto-archive), run when a sync brought in new mail. The SAME
    # hook is enqueued by the manual-sync route and the webhook (H1), so new mail
    # is processed identically however it arrived.
    on_new_mail: PostSyncHook | None = None
    # Run every cycle (each is internally time-gated):
    #
    # Reply Zero classification is deliberately NOT part of on_new_mail alone.
    # It has a BACKLOG to work through — threads that predate the rules, or that
    # a capped earlier cycle didn't reach — and gating it on new mail arriving
    # means a quiet mailbox never catches up. It is cheap when there is nothing
    # to do: one indexed query returning no rows.
    classify_threads: PostSyncHook | None = None
    # WS-17 EM-T14b-2: the Insights job. Every cycle, as classify_threads, so
    # a quiet mailbox drains its backlog. The hook reads its flag before it
    # opens a session, so with EMAIL_INSIGHTS off it costs nothing.
    extract_insights: PostSyncHook | None = None
    # WS-MIQ MIQ-2: queue one job for each new mail with a file that has no
    # stored text. Every cycle, so a mail that a cap or a wait left out comes
    # back. The hook reads its flag before it opens a session.
    store_attachment_texts: PostSyncHook | None = None
    # Task 6040: one share of the inline files of old IMAP mail. Last in a
    # cycle, and its time comes off the wait, so no sync starts later for it.
    fill_old_mail: PostSyncHook | None = None
    send_digest: PostSyncHook | None = None
    send_follow_up_reminders: PostSyncHook | None = None
    # Subscription/watch upkeep:
    ensure_subscription: PostSyncHook | None = None
    # Learn FROM-classification patterns from manual label changes the USER made
    # in their mail client, detected as a category delta during persist. Carries
    # the per-message pre-upsert categories (destroyed by the upsert on a
    # categories-authoritative provider like Outlook), so it does NOT fit the
    # plain () -> None shape. The scheduler path used to skip this entirely —
    # every label change made during normal polling was silently lost.
    learn_label_changes: LabelLearnHook | None = None
    # The calendar invite of a mail (WS-CAL CE-16b, ``mail_invites``). Both are
    # unset in a process with no gateway, and then no mail is marked.
    invites_wanted: InvitesWantedHook | None = None
    apply_mail_invite: MailInviteHook | None = None


hooks = PostSyncHooks()


def register_post_sync_hooks(**kwargs: Callable[..., Any] | None) -> None:
    """Wire the gateway's post-sync callbacks in — called once at app startup.

    Raises ``AttributeError`` for an unknown hook name so a typo fails loudly
    rather than silently registering nothing.
    """
    for name, fn in kwargs.items():
        if not hasattr(hooks, name):
            raise AttributeError(f"unknown post-sync hook: {name!r}")
        setattr(hooks, name, fn)


def triage_once_per_cycle() -> bool:
    """The ONE reader of ``email_triage_once_per_cycle`` (WS-17 EM-T16 PR-A).

    True: a cycle that ran ``on_new_mail`` skips ``classify_threads``, and
    the Reply Zero backfill keeps its back-off marks in ``on``. The scheduler
    and ``replyzero`` both read it here. Fence:
    ``tests/unit/test_email_triage_once.py``.
    """
    from acb_common.settings import get_settings

    return bool(getattr(get_settings(), "email_triage_once_per_cycle", False))


def classify_one_at_a_time() -> bool:
    """The ONE reader of ``email_classify_one_at_a_time`` (WS-17 EM-T16 H-285).

    True: the gateway runs one Reply Zero classify of a mailbox at a time.
    Fence: ``tests/unit/test_email_classify_one_at_a_time.py``.
    """
    from acb_common.settings import get_settings

    return bool(getattr(get_settings(), "email_classify_one_at_a_time", False))


def status_skips_rule_match() -> bool:
    """The ONE reader of ``email_status_skips_rule_match`` (WS-17 EM-T16
    PR-B).

    True: in ``on`` of ``email.thread_status``, the rules job and the Reply
    Zero backfill ask no rule match when the conversation status decides the
    thread (``replyzero.skip_rule_match``). Fence: the EM-T16 PR-B section of
    ``tests/unit/test_email_automation_tenancy.py``.
    """
    from acb_common.settings import get_settings

    return bool(getattr(get_settings(), "email_status_skips_rule_match", False))


async def run_hook(hook: PostSyncHook | None, account_id: str) -> None:
    """Await ``hook`` if one is registered; no-op otherwise."""
    if hook is not None:
        await hook(account_id)


async def run_label_learn_hook(
    hook: LabelLearnHook | None, account_id: str, changes: list[Any],
    started_at: datetime | None = None,
) -> None:
    """Await the label-learning hook with the ``(message, old_categories)``
    changes captured during persist; no-op if unregistered or nothing changed."""
    if hook is not None and changes:
        await hook(account_id, changes, started_at)
