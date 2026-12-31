"""The Hard resync of a mailbox: delete the stored mail, and read it again.

Spec: ``project-docs/specs/email_app_master_plan.md`` §10.4.7 (WS-17 EM-T6h,
task 6919, D-EM-84). A Hard resync is a new first import, down to the same
start. This module is the ONE owner of its rules:

* **Nothing goes before the provider answered.** :func:`run` signs in and takes
  the first batch of the real import. Only then it deletes. A fault before the
  delete changes nothing.
* **One transaction** deletes the mail, writes the state of a first import and
  measures the storage. The sync loop then reads the mail in shares, and it
  goes on from ``import_reached_at`` after each fault.
* **A mail that may not come back stays** (:data:`_GOES`). That is a draft, a
  mail with no date, a mail outside the range, and the mail of a folder that
  the first read did not see. A discarded draft of Metorite stays too, because
  no read brings its ``draft_kind`` back.
* **A mail that comes back is history** (D-EM-74). Each deleted mail is older
  than ``history_before``, so no automatic rule runs on it.
* **The words** of a refusal (:func:`refusal`) and of the confirm
  (:func:`confirm_lines`). The menu and the chat card show the same ones.

The caller proves the owner first. :func:`run` holds the lock of the mailbox
through ``scheduler.hold_mailbox``, and no session is open during a provider
call. Fence: ``tests/unit/test_email_hard_resync_r8.py``.
"""

from __future__ import annotations

import json
import logging
from contextlib import aclosing
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any, NamedTuple

from acb_common.db import tenant_session
from sqlalchemy import text

from email_ingestion import import_window, scheduler, storage, window_policy

logger = logging.getLogger("email_ingestion.hard_resync")

__all__ = ["HardResyncRefused", "Plan", "confirm_lines", "plan_of", "read_row",
           "refusal", "run"]

#: The wait for the lock of the mailbox. A sync that runs gives a refusal.
LOCK_WAIT_SECS = 1.0
#: The mails of the first batch. It only proves that the import can read.
PROBE_MAILS = 10
#: Mail of the first day of the range stays. The day filter of a provider and
#: its clock can leave a mail of that day out of the read.
EDGE = timedelta(days=1)

GONE = "Account not found"
# Each text speaks for its own request. An earlier act can have deleted after
# its browser lost the answer, so none says that nothing was deleted.
PAUSED = "Sync is off for this mailbox. This request deleted nothing. Turn sync on, then try again."
STILL_IMPORTS = (
    "The mail of this mailbox is still coming in. This request deleted nothing. "
    "Try again when the import ends.")
FULL = (
    "This mailbox is at its storage limit, so the mail could not come back. "
    "This request deleted nothing. Remove older mail first.")
LONG_PAUSE = (
    "This mailbox did not sync for a long time. This request deleted nothing. "
    "Sync the new mail first, then try again.")
BUSY = "A sync of this mailbox runs now. This request deleted nothing. Try again in a minute."
NO_SIGN_IN = (
    "The sign-in to this mailbox failed. This request deleted nothing. "
    "Connect the mailbox again, then try again.")
NO_ANSWER = (
    "The mail provider did not give the mail. This request deleted nothing. Try again later.")
NO_MAIL = (
    "The mail provider shows no mail to read again. This request deleted nothing.")


class HardResyncRefused(Exception):
    """The act did not run, and it deleted nothing. The text is for the member."""


class Plan(NamedTuple):
    """The range of one Hard resync."""

    #: The start of the read, as the first import counts it.
    floor: datetime
    #: ``history_before`` after the act. Only older mail goes.
    before: datetime
    max_days: int
    #: False when the read cannot reach the last good sync.
    reaches: bool


_ROW = """SELECT id, email_address, provider, credentials_encrypted, sync_enabled, shared_since,
              initial_sync_done, import_phase, import_since, window_chosen_at,
              created_at, last_synced_at, history_before, stored_bytes
       FROM email_accounts
       WHERE id = CAST(:id AS uuid)"""

#: The mailbox that a stored IMAP id names, as ``imap.split_imap_message_id``
#: reads it: a bare UID is INBOX, and ``<mailbox>:<uid>`` names its mailbox. An
#: id of another form gives NULL, so that mail stays.
_MAILBOX_OF_ID = """CASE WHEN em.provider_message_id ~ '^[0-9]+$' THEN 'INBOX'
                   ELSE substring(em.provider_message_id from '^(.+):[0-9]+$') END"""

#: The mail that goes. It reads ``em``. ⚠️ Each line keeps a mail that may not
#: come back, so do not take one away. A discarded draft lies in the trash, and
#: only ``draft_kind`` says that it is no mail (``replyzero._draft_sql``). The
#: sync never writes that column, so the row stays, and the read updates it.
_GOES = f"""em.account_id = CAST(:id AS uuid)
         AND em.received_at >= CAST(:start AS timestamptz)
         AND em.received_at < CAST(:before AS timestamptz)
         AND {storage.KEPT_FOLDERS_SQL}
         AND NOT (LOWER(COALESCE(em.folder, '')) = 'trash' AND em.draft_kind IS NOT NULL)
         AND (CAST(:all_folders AS boolean)
              OR LOWER(COALESCE(em.folder, '')) = ANY(CAST(:folders AS text[])))
         AND (CAST(:mailboxes AS jsonb) IS NULL
              OR {_MAILBOX_OF_ID} = CAST(:mailboxes AS jsonb)
                                    ->> LOWER(COALESCE(em.folder, '')))"""

#: A rule run that waits for an answer closes with its mail, as
#: ``persist._DROP_OTHER_MAIL`` does. Else a yes would act on an empty mail.
_CLOSE_RUNS = text(
    f"""UPDATE email_executed_rules x SET status = 'SKIPPED'
        FROM email_messages em
       WHERE x.message_id = em.id AND x.status = 'PENDING' AND {_GOES}""")

#: The files, their texts, the embeddings and the facts cascade.
_DELETE = text(f"DELETE FROM email_messages em WHERE {_GOES}")

#: The state of a first import, with the marks of history. A mailbox from
#: before EM-T6 also closes its guided setup, which it never saw. The right
#: side reads the old row.
_START_AGAIN = text(
    """UPDATE email_accounts
          SET onboarding_done_at = CASE WHEN import_since IS NULL
                  THEN COALESCE(onboarding_done_at, now()) ELSE onboarding_done_at END,
              import_since = COALESCE(import_since, CAST(:floor AS timestamptz)),
              initial_sync_done = false, import_phase = NULL,
              import_reached_at = NULL, import_count = NULL, import_estimate = NULL,
              last_history_id = :cursor,
              history_before = CAST(:before AS timestamptz),
              history_set_at = COALESCE(history_set_at, now()),
              sync_status = 'idle', sync_error = NULL, updated_at = now()
        WHERE id = CAST(:id AS uuid)""")


async def read_row(db: Any, account_id: str, *, lock: bool = False) -> Any | None:
    """The account row of the act, or None. ``lock`` holds it to the commit."""
    return (await db.execute(
        text(_ROW + (" FOR UPDATE" if lock else "")), {"id": account_id})).fetchone()


def plan_of(row: Any, now: datetime | None = None) -> Plan:
    """The range of the act for one account row.

    The floor is the one of a first import (``import_window.sync_floor`` with
    the day of the choice). A mailbox with no start and a long pause goes back
    to its last good sync, ``MAX_WINDOW_DAYS`` at most (D-EM-86). With a
    start, ``import_since`` binds. When the days of the window stop the read
    above it, and above the last good sync, the mail between them would never
    come in, so ``reaches`` is False."""
    now = import_window._now(now)
    max_days = window_policy.window_max_days(row)
    floor = import_window.sync_floor(
        since=None, import_since=row.import_since, now=now, max_days=max_days,
        anchor=import_window.choice_anchor(row, now))
    rolled = import_window.sync_floor(
        since=None, import_since=None, now=now, max_days=max_days)
    watermark = scheduler._catch_up_watermark(row)
    reaches = True
    if import_window.long_pause(watermark, floor):
        if row.import_since is None:
            floor = import_window.sweep_floor(
                floor, None, rolled=floor, watermark=watermark, now=now)
        else:
            reaches = import_window._aware(row.import_since) >= floor
    marks = [import_window._aware(m)
             for m in (row.history_before, watermark, rolled) if m is not None]
    return Plan(floor, max(marks), max_days, reaches)


def refusal(row: Any | None, now: datetime | None = None) -> str | None:
    """Why this mailbox cannot have a Hard resync now, or None.

    The route asks it before the confirm and before the act, and :func:`run`
    asks it again on the locked row."""
    if row is None:
        return GONE
    if not row.sync_enabled:
        return PAUSED
    if not row.initial_sync_done or (row.import_phase or "done") != "done":
        return STILL_IMPORTS
    if storage.at_limit(row.stored_bytes):
        return FULL
    return None if plan_of(row, now).reaches else LONG_PAUSE


def confirm_lines(row: Any, now: datetime | None = None) -> list[str]:
    """What the member reads before the act: what goes, what stays, the date,
    the time and the credits. One sentence group for each line."""
    since = plan_of(row, now).floor
    day = f"{since.day} {since:%B %Y}"
    lines = [
        f"Mailbox: {row.email_address}",
        f"This deletes the stored mail of this mailbox since {day}, and reads it "
        "again from the mail provider. The newest mail comes first. It can take hours.",
    ]
    if row.shared_since is not None:
        lines.append("This mailbox is shared, so the mail goes for each person who uses it.")
    lines += [
        "Your drafts, your scheduled mail and older mail stay."
        + (" Only the Inbox and Sent are read again, so the mail of each other folder stays."
           if row.provider == "imap" else ""),
    ]
    if row.provider == "imap":
        # Its row says Inbox, and the read of the Inbox no longer gives it.
        lines.append("Mail that you moved out of the Inbox or Sent in another mail app "
                     "also goes, and it does not come back here.")
    lines += [
        "Some things do not come back: snoozes, labels that exist only in this app, "
        "links from a task or a chat to this mail, and mail that is no longer at "
        "the provider.",
        "Insights reads the mail again, and that uses AI credits.",
    ]
    return lines


async def _first_mail(provider: Any, plan: Plan, row: Any) -> str | None:
    """Prove that the import can read, and return the new cursor.

    It takes the first batch of the real import, so a folder list that fails,
    or a folder that does not open, stops the act here. No mail in the range
    is a refusal, and never "delete all"."""
    provider.window_max_days = plan.max_days
    # A folder that the later reads must have, and cannot open now, refuses.
    provider.import_waits_for_all = True
    provider.import_anchor = import_window.choice_anchor(SimpleNamespace(
        import_since=plan.floor, window_chosen_at=row.window_chosen_at,
        created_at=row.created_at))
    # Before the read, so the sweep gets each change made during it.
    cursor = await provider.seed_cursor()
    batches = provider.import_batches(since=plan.floor, size=PROBE_MAILS)
    async with aclosing(batches):
        first = await anext(batches, None)
    if not first or not (provider.import_reads_all or provider.import_folders):
        raise HardResyncRefused(NO_MAIL)
    return cursor


async def _replace(
    org: str, account_id: str, provider: Any, cursor: str | None,
) -> int:
    """The one transaction. Returns the count of the mails that went."""
    async with tenant_session(org) as db:
        row = await read_row(db, account_id, lock=True)
        said = refusal(row)
        if row is None or said:
            raise HardResyncRefused(said or GONE)
        plan = plan_of(row)
        scope = {"id": account_id, "start": plan.floor + EDGE, "before": plan.before,
                 "all_folders": provider.import_reads_all,
                 "folders": sorted(provider.import_folders),
                 "mailboxes": None if provider.import_mailboxes is None
                 else json.dumps(provider.import_mailboxes)}
        await db.execute(_CLOSE_RUNS, scope)
        gone = (await db.execute(_DELETE, scope)).rowcount
        await db.execute(_START_AGAIN, {
            "id": account_id, "floor": plan.floor, "before": plan.before,
            "cursor": cursor})
        await storage.measure_stored_bytes(db, account_id)
    return int(gone or 0)


async def run(account_id: str, organization_id: str) -> int:
    """Run one Hard resync, up to the start of the read. Returns the count of
    the mails that went. The caller then starts the loop of the mailbox
    (``scheduler.refresh_account_sync``), and the loop reads the mail.

    Raises ``HardResyncRefused`` when it deleted nothing. Call it with NO
    session open."""
    org = organization_id
    try:
        async with scheduler.hold_mailbox(account_id, wait_secs=LOCK_WAIT_SECS):
            async with tenant_session(org) as db:
                row = await read_row(db, account_id)
            said = refusal(row)
            if row is None or said:
                raise HardResyncRefused(said or GONE)

            provider, store = scheduler.open_provider(row)
            try:
                if not await provider.authenticate():
                    raise HardResyncRefused(NO_SIGN_IN)
                cursor = await _first_mail(provider, plan_of(row), row)
            except HardResyncRefused:
                raise
            except Exception as exc:
                logger.warning("hard_resync.provider_failed account=%s error=%s",
                               account_id, type(exc).__name__)
                raise HardResyncRefused(NO_ANSWER) from exc
            finally:
                # Microsoft rotates the refresh token on use (EM-T4c).
                await scheduler._write_credentials_refreshed_since(
                    org, account_id, provider, store, None)
            gone = await _replace(org, account_id, provider, cursor)
    except scheduler.MailboxBusy:
        raise HardResyncRefused(BUSY) from None
    logger.info("hard_resync.started account=%s removed=%d", account_id, gone)
    return gone
