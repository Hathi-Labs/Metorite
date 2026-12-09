"""The calendar invite of a mail, read after the sync (WS-CAL CE-16b).

Spec: ``project-docs/specs/calendar_events_reminders.md`` §8.4. The sync marks a
new mail row that holds an invite part (``email_messages.invite_tries``). This
step reads the part from the provider and hands it to the calendar through the
post-sync registry, because this layer never imports the gateway.

**Nothing is lost.** The mark commits with the mail row, and it goes only in the
transaction that wrote the entry. A failed read adds one try, and the next cycle
reads the mail again. After ``TRIES_MAX`` the step stops reading that mail and
keeps the mark.

**Off.** With the flag off for the org, no mail is marked, and this step opens
no session and sends no request. Mail that arrived while it was off is never
read.

**Identity (R5).** The organization comes from the sync loop. Every session is
bound to it. No field of a mail names an organization or an owner.

**The log** holds ids, a word and an error class. Never a subject, an address,
a title or a link.

Fence: ``tests/unit/test_calendar_mail_invites_gmail.py``.
"""
from __future__ import annotations

import logging
from typing import Any

from acb_common.db import tenant_session
from sqlalchemy import text

from email_ingestion import sender_auth
from email_ingestion.post_sync import hooks
from email_ingestion.providers.base import MailInvite, ProviderRateLimited

logger = logging.getLogger("email_ingestion.mail_invites")

#: The mails of one cycle. The step runs under the lock of the mailbox.
BATCH = 20
#: After this many failed reads a mail waits and is not read again.
TRIES_MAX = 100

#: A mail in these stored folders waits. A mail that leaves spam is then read.
_WAIT_FOLDERS = "lower(m.folder) NOT IN ('drafts', 'junk', 'trash', 'spam')"

_PENDING = text(
    "SELECT m.id::text AS id, m.provider_message_id FROM email_messages m "
    "JOIN email_accounts a ON a.id = m.account_id "
    "AND a.organization_id = m.organization_id "
    "WHERE m.organization_id = CAST(:org AS uuid) "
    "AND m.account_id = CAST(:account AS uuid) AND m.invite_tries < :cap "
    # A shared mailbox adds no event, so it costs no read (§8.4 rule 1).
    f"AND a.shared_since IS NULL AND {_WAIT_FOLDERS} "
    "ORDER BY m.invite_tries, m.received_at LIMIT :batch")

#: The stored facts, read again in the transaction that writes.
_FACTS = text(
    "SELECT m.folder, m.from_address->>'email' AS from_email FROM email_messages m "
    "WHERE m.organization_id = CAST(:org AS uuid) AND m.id = CAST(:id AS uuid) "
    f"AND m.invite_tries IS NOT NULL AND {_WAIT_FOLDERS} FOR UPDATE")

_CLEAR = text(
    "UPDATE email_messages SET invite_tries = NULL "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid)")

_COUNT = text(
    "UPDATE email_messages SET invite_tries = invite_tries + 1 "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid) "
    "AND invite_tries < :cap")


def wanted(org: str) -> bool:
    """True when a calendar is wired and it reads the invites of *org*."""
    check = hooks.invites_wanted
    return hooks.apply_mail_invite is not None and check is not None and check(org)


async def _failed(org: str, account_id: str, mail_id: str, exc: Exception) -> None:
    logger.warning("sync.invite_failed account=%s mail=%s error=%s",
                   account_id, mail_id, type(exc).__name__)
    async with tenant_session(org) as db:
        await db.execute(_COUNT, {"org": org, "id": mail_id, "cap": TRIES_MAX})


async def run_pending_invites(org: str, account_id: str, provider: Any) -> None:
    """Read the waiting invites of one mailbox, oldest first. No session is open
    across a provider read."""
    read = getattr(provider, "get_calendar_invite", None)
    if read is None or not wanted(org):
        return
    apply = hooks.apply_mail_invite
    async with tenant_session(org) as db:
        rows = (await db.execute(_PENDING, {
            "org": org, "account": account_id, "cap": TRIES_MAX,
            "batch": BATCH})).fetchall()
    for row in rows:
        try:
            data = await read(row.provider_message_id)
        except ProviderRateLimited:
            return  # the mails wait, and no try counts
        except Exception as exc:
            await _failed(org, account_id, row.id, exc)
            continue
        try:
            async with tenant_session(org) as db:
                facts = (await db.execute(_FACTS, {"org": org, "id": row.id})).first()
                if facts is None:
                    continue  # purged, or moved to a folder that waits
                word = "skipped" if not isinstance(data, MailInvite) else await apply(
                    db, org, account_id, data.text, message_id=row.id,
                    from_email=facts.from_email, folder=facts.folder,
                    # CE-16i item 1: the check of the receiving service, for
                    # the From domain of the stored mail.
                    sender_auth=sender_auth.verdict(data.auth_results, facts.from_email))
                if word != "off":
                    await db.execute(_CLEAR, {"org": org, "id": row.id})
            logger.info("sync.invite account=%s mail=%s result=%s",
                        account_id, row.id, word)
        except Exception as exc:
            await _failed(org, account_id, row.id, exc)
