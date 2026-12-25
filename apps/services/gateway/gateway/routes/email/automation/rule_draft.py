"""Automation · the reply draft of a rule, in short blocks (WS-17 EM-T4a-3 PR 4b).

Spec: ``email_app_master_plan.md`` §10.4.6, "PR 4b, the reply draft".
``actions._reply_draft`` is the one flow of a REPLY or a DRAFT_EMAIL. It calls
the database through one of two forms of :class:`DraftSteps`:

* ``actions._OneBlockDraft``: a caller that gives its open block. It holds the
  try-lock of the paired mailboxes to its commit.
* :class:`SplitDraft`: the rules job. No session is open during the template,
  the body fetch, the embedding, the files, the model, the trash of the old
  draft or ``create_draft``. A claim (``identity.DraftClaim``) holds the paired
  mailbox off.

⚠️ :attr:`DraftSteps.started` is the line between two kinds of failure. Before
it no draft exists, so a missing connection ends in ``RunWaits`` and the next
cycle drafts. After it the provider can hold the draft, so nothing repeats.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from gateway.routes.email.automation.drafting import (
    _build_reply_context,
    _fetch_reply_memories,
    _fetch_sender_reply_examples,
    _fetch_thread_context,
    _PhasedReply,
    look_at_thread_draft,
    trash_old_draft,
)
from gateway.routes.email.automation.identity import DraftClaim
from gateway.routes.email.automation.rule_run import Step, no_connection, own_block
from gateway.routes.email.core import (
    BODY_FETCH_TIMEOUT_S,
    BodyFetch,
    _attachment_summaries,
    _log,
    _savepoint,
    hydrate_message_body,
    mail_refused,
)
from sqlalchemy import text


@dataclass
class DraftSteps:
    """What the two forms share: the mail that the draft answers. Each step
    takes the open block of the caller, or None in the rules job."""

    provider: Any
    account_id: str
    message_id: str
    #: The provider id of the mail.
    pmid: str
    email: dict[str, str]
    user_email: str
    #: True from right before ``create_draft``.
    started: bool = False

    @property
    def thread_id(self) -> str:
        return self.email.get("thread_id") or ""

    @property
    def one_per_thread(self) -> bool:
        """False when no thread check can run."""
        return bool(self.thread_id and self.account_id and self.provider is not None)


async def draft_settings(db: Any, account_id: str) -> tuple[str, bool]:
    """The draft confidence and the sensitive-data protection of a mailbox."""
    row = (await db.execute(text(
        "SELECT draft_confidence, sensitive_data_protection "
        "FROM email_assistant_settings WHERE account_id = :aid"
    ), {"aid": account_id})).fetchone()
    protect = getattr(row, "sensitive_data_protection", None)
    return ((row and row.draft_confidence) or "ALL_EMAILS",
            True if protect is None else bool(protect))


async def base_reply_context(db: Any, at: DraftSteps) -> dict[str, Any]:
    """The context of a mail whose row is gone: what the rule matched on, and
    the reads that need no row. The hydrate finds no row, so it asks nobody."""
    email = at.email
    body = await hydrate_message_body(db, at.message_id, at.user_email)
    return {
        **email,
        "body": (body or "").strip() or email.get("body", ""),
        "thread": await _fetch_thread_context(
            db, at.account_id, at.thread_id, at.pmid) if at.thread_id else "",
        "sender_examples": await _fetch_sender_reply_examples(
            db, at.account_id, email.get("from", "")),
        "reply_memories": await _fetch_reply_memories(db, at.account_id, email),
        "attachments": (await _attachment_summaries(
            db, [at.message_id])).get(at.message_id, ""),
    }


@dataclass
class SplitDraft(DraftSteps):
    """The database steps of one reply draft of the rules job. Each one opens a
    short block of its own through ``rule_run.own_block``."""

    #: The old draft of the thread that nobody changed.
    _old: Any = None
    claim: DraftClaim = field(init=False)

    def __post_init__(self) -> None:
        self.claim = DraftClaim(self.account_id, self.message_id)

    async def begin(
        self, _db: None, fill: Callable[[], Awaitable[str]],
    ) -> tuple[str, bool] | None:
        """The subject, and then the claim block. None when no draft starts.
        A failed fill raises before the claim, so it holds nobody off."""
        subject = await fill()
        verdict = await own_block(lambda db: self._ask(db, self.claim.take))
        return None if verdict is None else (subject, verdict == "replace")

    async def _ask(self, db: Any, claim: Step) -> str | None:
        """Take or renew the claim, ask the pair, and look at the draft of the
        thread. None ends the draft. It trashes nothing.

        Each part runs in a savepoint. A database error in one is best effort,
        as in the one-block form, and the draft goes on. A lost connection
        passes up, and the run waits."""
        why: str | None = None
        try:
            async with _savepoint(db):
                why = await claim(db)
        except Exception as exc:
            if no_connection(exc):
                raise
            _log.warning("email.draft_dedupe_failed", account_id=self.account_id,
                         error_type=type(exc).__name__)
        if why:
            _log.info("email.draft_skipped_other_mailbox",
                      account_id=self.account_id, reason=why)
            return None
        verdict, self._old = "none", None
        if self.one_per_thread:
            try:
                async with _savepoint(db):
                    verdict, self._old = await look_at_thread_draft(
                        db, self.account_id, self.thread_id)
            except Exception as exc:
                if no_connection(exc):
                    raise
                _log.warning("email.resolve_existing_draft_failed",
                             error_type=type(exc).__name__)
        if verdict == "keep":
            _log.info("email.draft_skipped_existing", account_id=self.account_id)
            return None
        return verdict

    async def context(self, _db: None) -> dict[str, Any]:
        """The context of ``_build_reply_context``, by the phases of
        ``_PhasedReply``. The body fetch keeps the bound of the rule path."""
        parts = _PhasedReply(self.account_id)
        found = await own_block(lambda db: _build_reply_context(
            db, self.account_id, self.message_id, self.user_email, phased=parts))
        if found is None:
            return await own_block(lambda db: base_reply_context(db, self))
        await parts.fetch_and_embed(bound_s=BODY_FETCH_TIMEOUT_S)
        if parts.fetch is not None:
            await self._store_body(parts.fetch)
            if parts.fetch.refused is not None:
                raise mail_refused(parts.fetch.refused)
        await own_block(parts.read_side)
        return parts.email

    async def _store_body(self, fetch: BodyFetch) -> None:
        """The body and a rotated token. The draft goes on without them."""
        if not fetch.needs_store():
            return
        try:
            await own_block(fetch.store)
        except Exception as exc:
            _log.warning("email.draft_body_store_failed",
                         account_id=self.account_id, error_type=type(exc).__name__)

    async def confirm(self, _db: None, replace_old: bool) -> bool:
        """Right before ``create_draft``: renew the claim, and ask the pair and
        the thread again, because the model took time. Then the old draft that
        nobody changed goes, at the provider first."""
        verdict = await own_block(lambda db: self._ask(db, self.claim.renew))
        if verdict is None:
            return False
        if verdict == "replace":
            old = self._old
            await trash_old_draft(self.provider, old)
            await own_block(lambda db: db.execute(text(
                "DELETE FROM email_messages WHERE id = :id"), {"id": old.id}))
        return True

    async def save(self, _db: None, write: Step) -> None:
        """The draft block: the local copy, the record and the end of the
        claim, in one commit. The provider holds the draft by now. So a failure
        does not fail the act, and the next sync brings the copy. The claim
        then stays for its 15 minutes, because the pair cannot see the draft."""
        async def _block(db: Any) -> None:
            await write(db)
            await self.claim.drop(db)

        try:
            await own_block(_block)
        except Exception as exc:
            _log.error("email.rule_draft_copy_lost", account_id=self.account_id,
                       message_id=self.message_id, error_type=type(exc).__name__)

    async def drop(self) -> None:
        """The run made no draft, so its claim goes. With no database, the
        claim ends by itself."""
        if not self.claim.held:
            return
        try:
            await own_block(self.claim.drop)
        except Exception as exc:
            _log.warning("email.rule_draft_claim_left", account_id=self.account_id,
                         message_id=self.message_id, error_type=type(exc).__name__)
