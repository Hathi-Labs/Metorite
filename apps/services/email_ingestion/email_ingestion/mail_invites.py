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
no session and sends no request.

**The one-time read (CE-16h).** The flag went on for every org at
``BACKFILL_BEFORE``. The mail of a mailbox that existed then was never marked.
So the step marks that mail one time, under the lock of the mailbox: mail of
the last ``BACKFILL_DAYS`` days with an ``.ics`` or ``text/calendar`` file. It
then writes ``email_accounts.invite_backfill_at`` in the same transaction, so a
second run marks nothing. It sends no request. The marks wait in the same queue
as new mail, and the writer makes no row for a meeting that is over. A mailbox
made after the flip needs no read, because its first import marks its mail.

**The Outlook read (CE-16h2).** Graph keeps the calendar data of a meeting
mail out of the attachments, so the read above finds no Outlook mail. A
provider with ``list_invite_ids`` (Outlook) gets a second one-time read, with
its own record, ``email_accounts.invite_graph_backfill_at``. The first
transaction only asks whether the read is due. Then one Graph list runs with
no session open, and it gives the ids of the meeting mail. A second
transaction marks the stored rows with those ids, under the same rules as the
read above, and writes the record. A rate limit, or a failure that can pass,
writes no record, so the next cycle lists again, until ``GRAPH_RETRY_UNTIL``. A 400, 403 or 404 of Graph (``ProviderListRefused``) writes the
record, because a second list gets the same answer. A refused token refresh
does not. Gmail has no list, so its mail is never read twice.

**Order (CE-16i item 3).** A fresh mail that was not tried is read first, the
newest first. Then the others, by tries and the newest first. So a fresh invite
never waits behind the marks of an import. The writer orders the versions of
one meeting by SEQUENCE and DTSTAMP. One case needs the mail order: a cancel
with no time that finds no row writes nothing (the writer answers
``unmatched``). Its request can be in an older mail that still waits. So the
step then keeps the mark and counts one try. The mail then sorts after the
untried marks, and the next read finds the row of the request.

**Identity (R5).** The organization comes from the sync loop. Every session is
bound to it. No field of a mail names an organization or an owner.

**The log** holds ids, a word and an error class. Never a subject, an address,
a title or a link.

Fence: ``tests/unit/test_calendar_mail_invites_gmail.py``.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_common.db import tenant_session
from sqlalchemy import text

from email_ingestion import sender_auth
from email_ingestion.post_sync import hooks
from email_ingestion.providers.base import (
    MailInvite,
    ProviderListRefused,
    ProviderRateLimited,
)

logger = logging.getLogger("email_ingestion.mail_invites")

#: The mails of one cycle. The step runs under the lock of the mailbox.
BATCH = 20
#: After this many failed reads a mail waits and is not read again.
TRIES_MAX = 100

#: The flip of ``CALENDAR_INVITES_ORGS=*`` (2026-12-09 06:02:37 UTC). The
#: one-time read takes mail of a mailbox made before it, received before it.
BACKFILL_BEFORE = datetime(2026, 12, 9, 6, 3, tzinfo=UTC)
#: The one-time read takes the mail of these last days.
BACKFILL_DAYS = 60
#: A mail of these last hours that was not tried is "fresh", and it goes first.
FRESH_HOURS = 48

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
    # Fresh new mail first, then by tries. The newest first in each group.
    "ORDER BY (m.invite_tries = 0 AND m.received_at "
    ">= now() - make_interval(hours => :fresh)) DESC, "
    "m.invite_tries, m.received_at DESC NULLS LAST, m.id LIMIT :batch")

#: The one-time read of one mailbox (CE-16h). It marks only a row that waits for
#: nothing, so it never resets the count of a failed read.
_BACKFILL = text(
    "WITH box AS (SELECT a.id FROM email_accounts a "
    "WHERE a.id = CAST(:account AS uuid) AND a.organization_id = CAST(:org AS uuid) "
    "AND a.invite_backfill_at IS NULL AND a.shared_since IS NULL "
    "AND a.created_at < :before FOR UPDATE), "
    "marked AS (UPDATE email_messages m SET invite_tries = 0 FROM box "
    "WHERE m.organization_id = CAST(:org AS uuid) AND m.account_id = box.id "
    "AND m.invite_tries IS NULL AND m.received_at < :before "
    "AND m.received_at >= now() - make_interval(days => :days) "
    f"AND {_WAIT_FOLDERS} AND upper(m.folder) NOT IN ('SENT', 'SENT ITEMS', 'SENTITEMS') "
    "AND EXISTS (SELECT 1 FROM email_attachments t WHERE t.message_id = m.id "
    "AND (lower(t.mime_type) IN ('text/calendar', 'application/ics') "
    "OR lower(t.filename) LIKE '%.ics')) RETURNING 1) "
    "SELECT (SELECT count(*) FROM box) AS due, (SELECT count(*) FROM marked) AS marked")

#: The record that the one-time read ran. A mailbox made after the flip gets it
#: too, so the step never asks again.
_BACKFILL_DONE = text(
    "UPDATE email_accounts SET invite_backfill_at = now() "
    "WHERE id = CAST(:account AS uuid) AND organization_id = CAST(:org AS uuid) "
    "AND invite_backfill_at IS NULL")

#: The mailbox rules of the one-time reads. ``{stamp}`` names the record.
_BOX = ("SELECT a.id FROM email_accounts a "
        "WHERE a.id = CAST(:account AS uuid) AND a.organization_id = CAST(:org AS uuid) "
        "AND a.{stamp} IS NULL AND a.shared_since IS NULL AND a.created_at < :before")

#: True when the Outlook read of one mailbox is due (CE-16h2).
_GRAPH_DUE = text(_BOX.format(stamp="invite_graph_backfill_at"))

#: The Outlook read marks the rows that Graph listed (CE-16h2). The mail rules
#: are the rules of ``_BACKFILL``. The ``.ics`` row is the only difference.
_GRAPH_MARK = text(
    f"WITH box AS ({_BOX.format(stamp='invite_graph_backfill_at')} FOR UPDATE), "
    "marked AS (UPDATE email_messages m SET invite_tries = 0 FROM box "
    "WHERE m.organization_id = CAST(:org AS uuid) AND m.account_id = box.id "
    "AND m.provider_message_id = ANY(CAST(:ids AS text[])) "
    "AND m.invite_tries IS NULL AND m.received_at < :before "
    "AND m.received_at >= now() - make_interval(days => :days) "
    f"AND {_WAIT_FOLDERS} AND upper(m.folder) NOT IN ('SENT', 'SENT ITEMS', 'SENTITEMS') "
    "RETURNING 1) "
    "SELECT (SELECT count(*) FROM box) AS due, (SELECT count(*) FROM marked) AS marked")

_GRAPH_DONE = text(
    "UPDATE email_accounts SET invite_graph_backfill_at = now() "
    "WHERE id = CAST(:account AS uuid) AND organization_id = CAST(:org AS uuid) "
    "AND invite_graph_backfill_at IS NULL")

#: Until this time, a list that fails with a failure that can pass writes no
#: record, and the next cycle lists again. After it, the failure writes the
#: record, so a broken mailbox does not list on each cycle for ever. It is
#: two weeks after the build (task 5807), and not a time after the flip, so
#: a late release still gets its retries.
GRAPH_RETRY_UNTIL = datetime(2026, 12, 23, tzinfo=UTC)

#: The stored facts, read again in the transaction that writes.
_FACTS = text(
    "SELECT m.folder, m.from_address->>'email' AS from_email FROM email_messages m "
    "WHERE m.organization_id = CAST(:org AS uuid) AND m.id = CAST(:id AS uuid) "
    f"AND m.invite_tries IS NOT NULL AND {_WAIT_FOLDERS} FOR UPDATE")

_CLEAR = text(
    "UPDATE email_messages SET invite_tries = NULL "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid)")

#: True when an older mail of the same mailbox still waits.
_OLDER_WAITS = text(
    # ``m`` is the older mail, so the folder rule of the queue reads it.
    "SELECT EXISTS (SELECT 1 FROM email_messages c, email_messages m "
    "WHERE c.organization_id = CAST(:org AS uuid) AND c.id = CAST(:id AS uuid) "
    "AND m.organization_id = c.organization_id AND m.account_id = c.account_id "
    "AND m.id <> c.id AND m.invite_tries IS NOT NULL AND m.invite_tries < :cap "
    f"AND m.received_at <= c.received_at AND {_WAIT_FOLDERS}) AS waits")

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


async def _backfill(db: Any, org: str, account_id: str) -> None:
    """Mark the old invite mail of one mailbox, one time (CE-16h). The caller
    commits, so the marks and the record land together."""
    row = (await db.execute(_BACKFILL, {
        "org": org, "account": account_id, "before": BACKFILL_BEFORE,
        "days": BACKFILL_DAYS})).one()
    await db.execute(_BACKFILL_DONE, {"org": org, "account": account_id})
    if row.due:
        logger.info("sync.invite_backfill org=%s account=%s marked=%d",
                    org, account_id, row.marked)


async def _graph_backfill(org: str, account_id: str, listed: Any) -> None:
    """The Outlook read of one mailbox, one time (CE-16h2). No session is open
    across the list."""
    try:
        ids = await listed(since=datetime.now(UTC) - timedelta(days=BACKFILL_DAYS),
                           until=BACKFILL_BEFORE)
    except ProviderRateLimited:
        return  # the next cycle lists again
    except Exception as exc:
        final = isinstance(exc, ProviderListRefused) or (
            datetime.now(UTC) >= GRAPH_RETRY_UNTIL)
        logger.warning("sync.invite_backfill_failed account=%s final=%s error=%s",
                       account_id, final, type(exc).__name__)
        if not final:
            return
        ids = []
    async with tenant_session(org) as db:
        row = (await db.execute(_GRAPH_MARK, {
            "org": org, "account": account_id, "before": BACKFILL_BEFORE,
            "days": BACKFILL_DAYS, "ids": list(dict.fromkeys(ids))})).one()
        await db.execute(_GRAPH_DONE, {"org": org, "account": account_id})
    if row.due:
        logger.info("sync.invite_backfill org=%s account=%s source=graph listed=%d "
                    "marked=%d", org, account_id, len(ids), row.marked)


async def _pending(db: Any, org: str, account_id: str) -> list[Any]:
    return list((await db.execute(_PENDING, {
        "org": org, "account": account_id, "cap": TRIES_MAX,
        "batch": BATCH, "fresh": FRESH_HOURS})).fetchall())


async def run_pending_invites(org: str, account_id: str, provider: Any) -> None:
    """Read the waiting invites of one mailbox, fresh new mail first. No session
    is open across a provider read."""
    read = getattr(provider, "get_calendar_invite", None)
    if read is None or not wanted(org):
        return
    apply = hooks.apply_mail_invite
    listed = getattr(provider, "list_invite_ids", None)
    async with tenant_session(org) as db:
        await _backfill(db, org, account_id)
        due = listed is not None and (await db.execute(_GRAPH_DUE, {
            "org": org, "account": account_id,
            "before": BACKFILL_BEFORE})).first() is not None
        rows = [] if due else await _pending(db, org, account_id)
    if due:
        await _graph_backfill(org, account_id, listed)
        async with tenant_session(org) as db:
            rows = await _pending(db, org, account_id)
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
                if word == "unmatched" and (await db.execute(_OLDER_WAITS, {
                        "org": org, "id": row.id, "cap": TRIES_MAX})).scalar():
                    # Read it again after the older mail (CE-16h review P1).
                    await db.execute(_COUNT, {"org": org, "id": row.id, "cap": TRIES_MAX})
                elif word != "off":
                    await db.execute(_CLEAR, {"org": org, "id": row.id})
            logger.info("sync.invite account=%s mail=%s result=%s",
                        account_id, row.id, word)
        except Exception as exc:
            await _failed(org, account_id, row.id, exc)
