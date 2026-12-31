"""Background email sync scheduler.

Periodically syncs all enabled email accounts using their configured
sync_interval_secs (default 300s).  Runs as a set of asyncio tasks managed
by the gateway lifespan.

Architecture:
- On startup: list the organizations, then per organization query
  email_accounts WHERE sync_enabled = true inside ``tenant_session(org)``
- For each account: launch an asyncio task that binds its organization and
  calls _sync_account() in a loop
- On shutdown: cancel all tasks, wait for in-flight syncs to finish
- Accounts added/removed at runtime via /email accounts endpoints also
  refresh the task set via the registry pattern.

Tenancy (WS-17 EM-T1b-1, ``email_app_master_plan.md`` §10.4.2). Every session
comes from the shared seam ``acb_common.db``. Each sync loop binds the
organization of its account, and every write runs in ``tenant_session(org)``.
⚠️ A ``commit()`` inside a ``tenant_session`` ends ``SET LOCAL``, and each
statement after it runs with no tenant. So the sync core is split into
PHASES, each one its own ``tenant_session(org)`` with no ``commit()``. The
fence is ``tests/unit/test_email_scheduler_tenancy.py``.

⚠️ No session stays open across an external call (WS-17 EM-T4a-1,
``email_app_master_plan.md`` §10.4.6). Phase (b) authenticates and fetches
with no session. Phases (e) and (f) read in one block, call the provider or
the model with no session, and write in a second block. A session held
across a slow call holds one of the 12 pool slots for the whole call. The
watched fakes of the same test file fail on a call made with a block open.
"""

from __future__ import annotations

import asyncio
import contextvars
import functools
import json
import logging
import os
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import aclosing, asynccontextmanager, suppress
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple

from acb_common.db import (
    TenantUnbound,
    bind_actor,
    bind_tenant,
    current_tenant,
    get_db,
    mark_background,
    release_background,
    release_tenant,
    tenant_session,
)
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from email_ingestion import (
    body_backfill,
    email_embeddings,
    import_window,
    mail_invites,
    storage,
    window_policy,
)
from email_ingestion.auth_failure import (
    AUTH_WAIT_LOG_ROWS,
    SIGN_IN_FAILED_ERROR,
    auth_wait_left,
)
from email_ingestion.persist import _canon_categories, refusal_class, upsert_message
from email_ingestion.post_sync import (
    hooks,
    run_hook,
    run_label_learn_hook,
    triage_once_per_cycle,
)
from email_ingestion.providers.base import USER_FOLDERS_NAME, ProviderRateLimited
from email_ingestion.providers.factory import build_provider
from email_ingestion.providers.gmail import forget_quota_mailbox
from email_ingestion.reconcile import (
    import_reconcile_candidates,
    reconcile_full_snapshot,
    trash_import_rows,
)

# Ceiling for the failure backoff. When an account's sync keeps failing (a
# revoked token, an account the user disconnected upstream), polling it every
# ``sync_interval_secs`` (300s) just burns a failing auth handshake and a Graph
# call twelve times an hour, forever. Back off exponentially from the normal
# interval up to this cap (~1h), and reset to the interval the moment a sync
# succeeds again. A sign-in failure also waits on the ladder of
# ``auth_failure`` (1 h, 6 h, 24 h), which a restart keeps (task 4211).
_MAX_SYNC_BACKOFF_SECS = 3600

logger = logging.getLogger(__name__)

# -- Singleton state ----------------------------------------------------------

_scheduler_tasks: dict[str, asyncio.Task] = {}  # account_id -> running task
_scheduler_lock = asyncio.Lock()
_scheduler_running = False

# -- One sync for each mailbox (WS-17 EM-T4f part 2) --------------------------
#
# ``_sync_account`` takes the lock of its mailbox, so one sync cycle runs for
# each mailbox at a time. Two cycles of one mailbox upsert the same
# ``(account_id, provider_message_id)`` keys, and one waited on the
# uncommitted rows of the other until the statement timeout (production,
# 2026-10-02). The gateway is one uvicorn process
# (``deploy/hostinger/acb-gateway.service``), so a lock in this process is
# enough. A second process would need a database lock instead.
#
# ``_sync_lock_users`` counts the holder and the waiters of each lock. When the
# count goes to zero, both entries go, so the dicts hold only the mailboxes
# that sync now.
_sync_locks: dict[str, asyncio.Lock] = {}
_sync_lock_users: dict[str, int] = {}
# Mailboxes where a caller skipped while a sync held the lock. The holder runs
# one more shallow cycle for them (fix round 2). The set empties with the lock.
_sync_rerun: set[str] = set()

#: Consecutive LOOP cycles whose catch-up stopped short, for each mailbox
#: (fix rounds 3 and 4). Only a cycle of the background loop adds to it
#: (``from_loop``, see ``_watermark_outcome``). It lives in this process, as
#: the mailbox lock does, and a restart starts it again at 0. The later full
#: fix is a watermark for each folder.
_catch_up_misses: dict[str, int] = {}

#: The mailboxes whose catch-up the loop abandoned (fix round 4). The
#: abandon is sticky: a short cycle of any caller then adds no count, keeps
#: no watermark and does not back the loop off. Only a complete cycle clears
#: it, and a restart does too.
_catch_up_abandoned: set[str] = set()
#: The loop cycles in a row whose sweep could not list the user folders, for
#: each mailbox (task 6952, ``_count_missing_folders``).
_folder_list_misses: dict[str, int] = {}

#: After this many short LOOP cycles in a row, the catch-up is abandoned and
#: the watermark moves on, so one folder that always fails cannot stall the
#: mailbox (fix rounds 3 and 4).
CATCH_UP_MAX_MISSES = 6

#: The sleep of the loop after a cycle that stopped early and can go on: an
#: import that read its share, or a rate limit (WS-17 EM-G4b-f3, §12.3.12.9).
#: Google counts its limit in windows of one minute, so one minute clears it.
SYNC_RESUME_SECS = 60

#: The least time between two resumes of an import at the storage limit in
#: this process (WS-17 EM-T6f). After a release, or after a raise of the
#: limit, each mailbox that the limit stopped can resume in the same minute.
#: Each import reads the provider and runs the meter after each batch, and a
#: burst of I/O on a small compute stopped production on 2026-10-07. So one
#: mailbox resumes in each loop interval of 300 seconds, and the others wait
#: for a later cycle. The import keeps its own pacing and batch size.
STORAGE_RESUME_GAP_SECS = 300.0

#: When the last resume in this process took its turn (``time.monotonic``),
#: or None. A restart starts it again at None, as ``_rate_limit_since`` does.
_storage_resume_at: float | None = None

#: The time of the first rate limit that moved nothing, for each mailbox
#: (EM-G4b-f3). A time and not a count, so that clicks of "Sync now" cannot
#: bring the error forward. It lives in this process, as
#: ``_catch_up_misses`` does.
_rate_limit_since: dict[str, float] = {}

#: After this long with no progress the mailbox shows the error and the loop
#: backs off as for a failure, so a long refusal cannot stay out of sight.
RATE_LIMIT_SOFT_SECS = 600

#: The error of a cycle that a rate limit stopped with no exception. The Email
#: app shows it in the banner.
_RATE_LIMIT_ERROR = (
    "The mail provider refuses this mailbox for a rate limit. "
    "The sync tries again."
)

#: Why a first import stopped early. The next cycle resumes it in both cases.
_IMPORT_PAUSED = "paused"
_IMPORT_RATE_LIMITED = "rate_limited"

#: How long a caller that waits (the deep downloads of cleanup and Process
#: past) waits for the sync that holds the mailbox. In production, the
#: first sync of 6410 messages fell inside a window of about 4 minutes (08:47
#: to 08:51 UTC, 2026-10-02). Ten minutes is more than twice that. A longer
#: wait means the holder is stuck, and the waiter gives up rather than queue
#: behind it. The statement timeout (2 minutes) bounds each phase of the
#: holder, and the provider client bounds each request.
SYNC_LOCK_WAIT_SECS = 600.0

#: What ``_sync_account`` returns when it does not run because another sync
#: holds the mailbox. A caller treats it as a success with nothing synced.
SYNC_SKIPPED_BUSY: dict[str, Any] = {"skipped": "busy", "synced": 0}

#: What a sync cycle returns when the account row is gone. It is an error for
#: each caller, and the loop stops on ``gone`` (EM-T4f part 2).
ACCOUNT_GONE: dict[str, Any] = {"error": "Account not found", "gone": True}

#: The job error of a deep download whose wait reached its bound.
DOWNLOAD_BUSY_ERROR = (
    "Another sync of this mailbox ran for too long. Try again when it ends."
)


def download_failure(result: Any) -> str | None:
    """Why a deep download did not fetch, or ``None`` when it ran.

    The deep downloads of cleanup and Process past read this (EM-T4f fix
    round 2). A busy result means that the wait for another sync reached its
    bound. An ``error`` result is a failed download. Both end the job as an
    error, where the job used to say "done" with 0 fetched.
    """
    if not isinstance(result, dict):
        return "The download of older mail gave no result."
    if result.get("skipped") == "busy":
        return DOWNLOAD_BUSY_ERROR
    if result.get("error"):
        return f"The download of older mail failed: {result['error']}"[:200]
    return None


# -- The Graph delta of Outlook, in shadow (WS-17 EM-T4d) ---------------------

#: The modes that a mailbox can run. ``on`` is not one of them: EM-T4d
#: refuses it, and only an edit of the spec section can lift that.
_DELTA_MODES = frozenset({"off", "shadow"})


@functools.lru_cache(maxsize=16)
def _resolve_delta_mode(raw: str) -> str:
    """``off`` or ``shadow`` for the value *raw* of ``email_outlook_delta``.

    ``on`` resolves to ``shadow`` and logs ``email.delta_mode_refused``. Any
    other unknown value resolves to ``off`` and logs the same event. Cached
    on the raw value, so a refusal logs once for each process and value,
    not once for each poll."""
    mode = raw.strip().lower()
    if not mode:
        return "off"
    if mode == "on":
        logger.warning("email.delta_mode_refused mode=on resolved=shadow")
        return "shadow"
    if mode not in _DELTA_MODES:
        logger.warning("email.delta_mode_refused mode=%s resolved=off",
                       mode[:20])
        return "off"
    return mode


@functools.lru_cache(maxsize=16)
def _delta_accounts(raw: str) -> frozenset[str]:
    """The account ids in *raw*, in lower case. Empty means none."""
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def outlook_delta_mode(account_id: str) -> str:
    """The delta mode of one Outlook mailbox for this poll: ``off`` or
    ``shadow`` (WS-17 EM-T4d items 1, 2 and 10).

    The ONE reader of ``email_outlook_delta`` and
    ``email_outlook_delta_accounts``. The mode comes first, and then the
    account list. A mailbox that the list does not name is ``off``, and an
    empty list names none. Setting either on a box is OWNER-GATE
    (``enforcement-flip``)."""
    from acb_common.settings import get_settings

    settings = get_settings()
    mode = _resolve_delta_mode(str(settings.email_outlook_delta or ""))
    if mode == "off":
        return "off"
    accounts = _delta_accounts(str(settings.email_outlook_delta_accounts or ""))
    if str(account_id).strip().lower() not in accounts:
        return "off"
    return mode


def _runs_delta_shadow(
    provider_name: str, account_id: str, row: Any, *, deep: bool | None,
    from_loop: bool,
) -> bool:
    """True when this cycle runs the Graph delta in shadow (WS-17 EM-T4d).

    Only a normal incremental cycle of the background loop runs it, for a
    listed Outlook mailbox (review round 1 F6, EM-T4d-f3). A first import,
    the deep sync of a member act (``deep=True``) and each cycle before
    ``initial_sync_done`` run none. Each caller that is not the loop runs
    none either: a member's "Sync now" and the agent tool ``sync_account``
    send ``deep=None`` like the loop and wait on the 30 seconds of the
    Control Plane proxy, and the webhook and the rerun are not the loop. A
    seed round of a folder can read up to 20 pages. The ``deep`` clause
    keeps a deep cycle of the loop itself out (EM-T4d-f3)."""
    if provider_name != "microsoft" or deep or not from_loop:
        return False
    if not getattr(row, "initial_sync_done", False):
        return False
    return outlook_delta_mode(account_id) == "shadow"


def _log_delta_shadow(account_id: str, sync_result: Any) -> None:
    """Log the record of the delta shadow of one poll (EM-T4d items 8, 11).

    The record holds counts and statuses only: no subject, no address and no
    link. A poll that ran no delta logs nothing."""
    report = getattr(sync_result, "delta_report", None)
    if report is None:
        return
    logger.info(
        "email.delta_shadow account=%s folders=%d both=%d sweep_only=%d "
        "delta_only=%d seeding=%d removed=%d",
        account_id, report.folders, report.both, report.sweep_only,
        report.delta_only, report.seeding, report.removed)
    if report.failed:
        logger.warning("email.delta_shadow_failed account=%s folders=%d status=%s",
                       account_id, report.failed, ",".join(report.statuses))


# -- The import in batches (WS-17 EM-T6b) -------------------------------------

#: The messages in one batch of an import. One ``tenant_session(org)`` writes
#: each batch and its progress.
IMPORT_BATCH_SIZE = 100

#: The margin of the catch-up watermark: the recurring sweep reads back to
#: ``last_synced_at`` minus this (EM-T6b item 9, D-EM-13).
CATCH_UP_MARGIN = timedelta(hours=1)

#: Before the first batch. A fresh import starts its count at 0. A resume
#: keeps the count that it reached. The estimate comes next.
_IMPORT_COUNTING = text(
    """UPDATE email_accounts
       SET import_phase = 'counting', import_count = :count,
           import_estimate = NULL, updated_at = now()
       WHERE id = :id"""
)

_IMPORT_ESTIMATE = text(
    """UPDATE email_accounts
       SET import_estimate = :estimate, updated_at = now()
       WHERE id = :id"""
)

#: With each batch, in the block that writes its messages. A batch that wrote
#: no dated message keeps the point that the import reached.
_IMPORT_BATCH = text(
    """UPDATE email_accounts
       SET import_phase = 'importing',
           import_reached_at = COALESCE(CAST(:reached AS timestamptz),
                                        import_reached_at),
           import_count = :count, updated_at = now()
       WHERE id = :id"""
)

#: The end of a first import that read down to its floor. It writes the start
#: that the import really reached (WS-17 EM-T6g part B, D-EM-83).
_IMPORT_DONE = text(
    f"""UPDATE email_accounts
       SET initial_sync_done = true, import_phase = 'done',
           {import_window.true_start_sql()}, updated_at = now()
       WHERE id = :id"""
)

#: The end of a first import that the storage limit stopped (WS-17 EM-T6c
#: item 5). The newest mail is present, and the gap is at the old end
#: (D-EM-12). The next cycle runs the recurring sweep only (owner answer Q2).
#: When the meter is under the limit again, a loop cycle resumes the import
#: (``_resume_at_storage_limit``, EM-T6f).
_IMPORT_LIMIT = text(
    """UPDATE email_accounts
       SET initial_sync_done = true, import_phase = 'limit', updated_at = now()
       WHERE id = :id"""
)

# -- The history run (WS-17 HIST-2, §14.4.5b) --------------------------------
#
# Each statement holds ``WHERE import_phase = 'history'``. So Stop, a removal
# of older mail or another end that wrote first wins, and a statement that
# finds no row ends the run. None writes ``initial_sync_done``, ``counting``
# or ``importing``.

_HISTORY_ESTIMATE = text(
    """UPDATE email_accounts
       SET import_estimate = :estimate, updated_at = now()
       WHERE id = :id AND import_phase = 'history'"""
)

#: With each batch of the history run, in the block that writes its messages.
_HISTORY_BATCH = text(
    """UPDATE email_accounts
       SET import_reached_at = COALESCE(CAST(:reached AS timestamptz),
                                        import_reached_at),
           import_count = :count, updated_at = now()
       WHERE id = :id AND import_phase = 'history'"""
)

#: The end at the date: the run read down to its floor. When that floor is
#: later than ``import_since``, the start moves (EM-T6g part B, D-EM-83).
_HISTORY_DONE = text(
    f"""UPDATE email_accounts
       SET import_phase = 'done', {import_window.true_start_sql()},
           updated_at = now()
       WHERE id = :id AND import_phase = 'history'"""
)

#: The end at the storage limit (D-EM-14). The window then says what
#: Metorite holds. It never writes the phase ``limit``, because the resume of
#: EM-T6f sets ``initial_sync_done`` to false. Stop writes the same columns
#: (``transport/import_history.py``), from the same ``cut_start_sql``.
_HISTORY_CUT = text(
    f"""UPDATE email_accounts
       SET {import_window.cut_start_sql()}, import_phase = 'done',
           updated_at = now()
       WHERE id = :id AND import_phase = 'history'"""
)


# -- The session budget of the history run (task 5595) -----------------------
#
# A history run reads tens of thousands of old mails over hours, and no
# member waits on it. So it is the lowest rank of background work, and it
# never takes a connection that a chat or a request needs:
#
# * One share runs in this process at a time, for all mailboxes and all
#   organizations (``HISTORY_RUNS_PER_PROCESS``). A second mailbox skips its
#   share and comes back after ``SYNC_RESUME_SECS``. Its sweep still runs.
#   The lane lives in memory. The deploy runs ONE gateway process (the
#   unit ``acb-gateway`` starts uvicorn with no ``--workers``), so one lane
#   is one run for the box. A second process would add a second lane.
# * Each session of the share opens one at a time, and none is open across
#   a provider call. So the run holds ONE connection at most.
# * Before each session it waits, with no session open, while
#   ``acb_common.db.pool_pressure`` says the pool is busy. After
#   ``HISTORY_YIELD_SECS`` of pressure the share stops, and the loop comes
#   back later.
# * Its old mail is not new mail, so it does not run the new-mail pipeline
#   (D-EM-74: no automatic path acts on history).
#
# Fence: ``tests/unit/test_email_history_pool_r8.py`` (R8).

#: History shares that may run at the same time in one process.
HISTORY_RUNS_PER_PROCESS = 1

#: The longest wait of a history share for a quiet pool, before it stops.
HISTORY_YIELD_SECS = 30.0

#: How often that wait reads the pool again.
HISTORY_YIELD_POLL_SECS = 0.5

#: The mailboxes whose history share runs now, in this process.
_history_lane: set[str] = set()


def _enter_history_lane(account_id: str) -> bool:
    """Take a place in the history lane, or return False when it is full.

    No ``await`` runs between the check and the add, so two loops cannot both
    take the last place. A mailbox that already holds a place gets False
    too. A second share of that mailbox must not run, and its early return
    must not free the place of the share that runs."""
    key = _lock_key(account_id)
    if key in _history_lane or len(_history_lane) >= HISTORY_RUNS_PER_PROCESS:
        return False
    _history_lane.add(key)
    return True


def _leave_history_lane(account_id: str) -> None:
    _history_lane.discard(_lock_key(account_id))


async def _history_may_open(account_id: str) -> bool:
    """Wait for a quiet pool before a session of the history run, with NO
    session open. False when the pool stayed busy for ``HISTORY_YIELD_SECS``.
    """
    from acb_common.db import wait_for_quiet_pool

    reason = await wait_for_quiet_pool(
        HISTORY_YIELD_SECS, poll=HISTORY_YIELD_POLL_SECS)
    if reason is None:
        return True
    logger.info("sync.history_yielded account=%s reason=%s waited=%s",
                account_id, reason, HISTORY_YIELD_SECS)
    return False


def _start_of_read(began: datetime | None, clock: float) -> datetime | None:
    """The start of the sweep, by the clock of the database (task 6501). The
    cycle got *began* from the database when ``time.monotonic()`` was *clock*,
    and an import or a history share can run for minutes since then. The
    process measures that duration only, and it costs no statement."""
    if began is None:
        return None
    return began + timedelta(seconds=time.monotonic() - clock)


def _runs_history(row: Any, *, deep: bool | None, first_import: bool) -> bool:
    """True when this cycle runs a share of the history run (WS-17 HIST-2):
    a cycle with no member act, after the first import, in the phase
    ``history``, with ``EMAIL_HISTORY_EXTEND`` on."""
    return (deep is None and not first_import
            and getattr(row, "import_phase", None) == "history"
            and window_policy.history_on())


def _rows(result: Any) -> int:
    """The rows that one UPDATE matched."""
    return int(getattr(result, "rowcount", 0) or 0)


class _HistoryEnded(Exception):
    """A batch of the history run found the phase ended. Raised inside the
    block of the batch, so its writes roll back and Stop wins."""


#: Phase (d) of a cycle whose import failed (fix round 2). The new mail of
#: the cycle has landed. The account shows the error, and the next cycle
#: resumes the import.
_IMPORT_ERROR_ACCOUNT = text(
    """UPDATE email_accounts
       SET sync_status = 'error', sync_error = :import_error,
           updated_at = now()
       WHERE id = :id"""
)

#: The end of a cycle that a rate limit stopped (EM-G4b-f3). The next cycle
#: comes soon, so the member sees no provider failure.
_RATE_LIMITED_ACCOUNT = text(
    """UPDATE email_accounts
       SET sync_status = 'idle', sync_error = NULL, updated_at = now()
       WHERE id = :id"""
)

#: The seed of a first import, before the import reads (EM-G4b-f3).
_STORE_SEED = text(
    """UPDATE email_accounts
       SET last_history_id = :seed, updated_at = now()
       WHERE id = :id"""
)

_IMPORT_ERROR_LOG = text(
    """UPDATE email_sync_log
       SET status = 'error', error_message = :import_error
       WHERE id = :log_id"""
)

#: The account row of phase (a). ``import_phase`` and ``stored_bytes`` are
#: for the resume at the storage limit (EM-T6f). A resume reads the row
#: again, so the rest of the cycle sees ``initial_sync_done`` false.
_ACCOUNT_ROW = text(
    """SELECT id, provider, credentials_encrypted, last_history_id,
              sync_interval_secs, initial_sync_done,
              import_since, import_reached_at, import_count,
              import_phase, stored_bytes, window_chosen_at,
              history_before, last_synced_at, created_at,
              clock_timestamp() AS db_now
       FROM email_accounts
       WHERE id = :id"""
)


async def _resume_at_storage_limit(db: Any, account_id: str, row: Any) -> bool:
    """Resume an import that the storage limit stopped (WS-17 EM-T6f).

    Phase (a) of a loop cycle calls it, in its own block and under the
    mailbox lock, so no removal, webhook sync or rerun runs at the same time.
    ``storage.import_resumes`` is the one rule, and ``storage.resume_import``
    is the one conditional write. Returns True when it wrote the row. The
    import of this cycle then goes on from ``import_reached_at``, with the
    count that it reached, and it stops at the limit again as before.

    Load (``STORAGE_RESUME_GAP_SECS``): one mailbox in this process takes a
    turn in each gap. A mailbox that waits keeps its phase and asks again at
    its next cycle. The turn is taken before the write, with no ``await``
    between the test and the take, so two loops cannot both take it. A write
    that finds no row gives the turn back.

    The log line is ``sync.storage_resume`` with the meter and the limit,
    beside ``sync.storage_limit``."""
    global _storage_resume_at
    phase = getattr(row, "import_phase", None)
    stored = getattr(row, "stored_bytes", None)
    reached = getattr(row, "import_reached_at", None)
    if not storage.import_resumes(phase, stored, reached):
        return False
    now = time.monotonic()
    before = _storage_resume_at
    if before is not None and now - before < STORAGE_RESUME_GAP_SECS:
        logger.info("sync.storage_resume_waits account=%s stored=%s",
                    account_id, stored)
        return False
    _storage_resume_at = now
    resumed = False
    try:
        resumed = await storage.resume_import(
            db, account_id, phase=phase, stored_bytes=stored, reached_at=reached)
    finally:
        if not resumed:
            _storage_resume_at = before
    if resumed:
        logger.info("sync.storage_resume account=%s stored=%s limit=%s",
                    account_id, stored, storage.storage_limit_bytes())
    return resumed


async def _record_import_error(
    db: Any, account_id: str, sync_log_id: Any, import_error: str | None,
) -> None:
    """Write the error of a failed import in the block of phase (d), after
    the account and log rows of the cycle. With no error, it writes nothing.
    It never calls ``commit()``."""
    if not import_error:
        return
    params = {"id": account_id, "log_id": sync_log_id,
              "import_error": import_error[:1000]}
    await db.execute(_IMPORT_ERROR_ACCOUNT, params)
    await db.execute(_IMPORT_ERROR_LOG, params)

_TRASH_DELETED = text(
    """UPDATE email_messages
       SET folder = 'TRASH', updated_at = now()
       WHERE account_id = :account_id
         AND provider_message_id = :provider_id"""
)

#: A ``[DELETED]`` marker for a row in ``drafts`` deletes that row (WS-17
#: EM-G4b E-B2). Each edit of a draft in Gmail web gives the draft a new id
#: and deletes the old one, so a move to Trash left one ghost for each edit.
#: The folder set is the one of ``storage.KEPT_FOLDERS_SQL``. Each table that
#: points at the row cascades or sets NULL.
_DELETE_DELETED_DRAFT = text(
    """DELETE FROM email_messages
       WHERE account_id = :account_id
         AND provider_message_id = :provider_id
         AND LOWER(COALESCE(folder, '')) IN ('drafts', 'draft')"""
)

_STORED_CATEGORIES = text(
    "SELECT categories, labels FROM email_messages "
    "WHERE account_id = :aid AND provider_message_id = :pid"
)

#: The stored categories of a whole batch in ONE read. Production ran the
#: per-message read above 32 million times in nine days.
_STORED_CATEGORIES_MANY = text(
    "SELECT provider_message_id, categories, labels FROM email_messages "
    "WHERE account_id = :aid AND provider_message_id = ANY(:pids)"
)


def _next_backoff(current: int, interval: int, *, failed: bool) -> int:
    """The next sleep length for a sync loop.

    On success returns 0 — the caller sleeps the normal ``interval``. On failure
    doubles from the interval each consecutive time (``interval*2`` → ``*4`` → …)
    capped at ``_MAX_SYNC_BACKOFF_SECS``, so a persistently failing account is
    polled ever less often instead of every interval forever.
    """
    if not failed:
        return 0
    return min(current * 2 if current else interval * 2, _MAX_SYNC_BACKOFF_SECS)


#: The read of the sign-in wait (task 4211): the account status, the clock of
#: the database, and the newest finished sync-log rows. The log rows come only
#: for an account in ``error``, so a healthy mailbox reads one row. The index
#: ``idx_email_sync_log_account (account_id, started_at DESC)`` serves the
#: inner read. RLS binds both tables to the tenant of the session, and the
#: filter on ``organization_id`` binds the account on a catalog without RLS.
#: The log rows join on the account id, so they follow the account.
_AUTH_WAIT_ROWS = text(
    """SELECT a.sync_status, a.sync_error, clock_timestamp() AS db_now,
              l.status, l.error_message, l.started_at
       FROM email_accounts a
       LEFT JOIN LATERAL (
           SELECT s.status, s.error_message, s.started_at
           FROM email_sync_log s
           WHERE s.account_id = a.id AND a.sync_status = 'error'
             AND s.status <> 'running'
           ORDER BY s.started_at DESC
           LIMIT :log_rows
       ) l ON true
       WHERE a.id = :id AND a.organization_id = CAST(:org AS uuid)
       ORDER BY l.started_at DESC NULLS LAST"""
)


async def _auth_wait_left(account_id: str, organization_id: str) -> float | None:
    """The seconds until the loop tries a mailbox with a sign-in failure
    again, or None to sync now (task 4211).

    The wait comes from the database, so a gateway restart keeps it:
    1 hour after the first sign-in failure in a row, then 6 hours, then
    24 hours (``auth_failure.auth_wait_left``). A reconnect clears
    ``sync_error``, and a success does too, so each ends the wait at once.
    A failed read logs and returns None, so the loop syncs as before."""
    try:
        async with tenant_session(organization_id) as db:
            rows = (await db.execute(
                _AUTH_WAIT_ROWS,
                {"id": account_id, "org": organization_id,
                 "log_rows": AUTH_WAIT_LOG_ROWS},
            )).fetchall()
    except Exception as exc:  # noqa: BLE001
        logger.warning("sync.auth_wait_read_failed account_id=%s error=%s",
                       account_id, type(exc).__name__)
        return None
    if not rows:
        return None
    head = rows[0]
    logs = [r for r in rows if r.status is not None]
    return auth_wait_left(head.sync_status, head.sync_error, logs, head.db_now)


async def _wait_out_sign_in(
    account_id: str, organization_id: str, interval_secs: int,
) -> None:
    """Sleep while the mailbox waits after a sign-in failure (task 4211).

    Each tick of the wait reads ``_auth_wait_left`` once, logs one
    ``sync.auth_wait`` line and sleeps up to one interval. It calls no sync
    and no hook, writes no log row and keeps ``sync_error``. A success of a
    manual sync or a reconnect ends the wait at the next tick."""
    while (left := await _auth_wait_left(account_id, organization_id)):
        logger.info("sync.auth_wait account_id=%s next_try_in=%d",
                    account_id, int(left))
        await asyncio.sleep(min(left, interval_secs))


def _rate_limit_is_soft(account_id: str, *, progress: bool) -> bool:
    """True when a rate limit only delays this mailbox (EM-G4b-f3).

    A cycle that moved clears the clock. The first cycle that moved nothing
    starts it. ``RATE_LIMIT_SOFT_SECS`` after that the limit is a failure,
    until a cycle moves, so the member sees a refusal that does not end."""
    key = _lock_key(account_id)
    if progress:
        _rate_limit_since.pop(key, None)
        return True
    now = time.monotonic()
    since = _rate_limit_since.setdefault(key, now)
    logger.info("sync.rate_limit_miss account=%s secs=%d", account_id, now - since)
    return now - since < RATE_LIMIT_SOFT_SECS


async def _close_orphaned_syncs(db: Any, organization_id: str) -> None:
    """Close sync-log rows (and account statuses) left mid-flight by a process
    that crashed or restarted during a sync. Nothing completes them once that
    process is gone, so they linger 'running'/'syncing' forever and lie to any
    "is a sync in progress?" check. A fresh scheduler owns every sync now, so any
    pre-existing in-flight row is by definition orphaned.

    The caller hands in a ``tenant_session(org)``. Both statements ALSO filter
    on ``organization_id``, so on a catalog without RLS they still touch only
    the rows of that one organization. The startup sweep calls it once per
    organization."""
    params = {"org": organization_id}
    await db.execute(text(
        "UPDATE email_sync_log SET status = 'error', "
        "error_message = 'interrupted by scheduler restart', "
        "completed_at = now() WHERE status = 'running' "
        "AND organization_id = CAST(:org AS uuid)"), params)
    await db.execute(text(
        "UPDATE email_accounts SET sync_status = 'idle', "
        "updated_at = now() WHERE sync_status = 'syncing' "
        "AND organization_id = CAST(:org AS uuid)"), params)


async def _list_organizations() -> list[str]:
    """Every organization id, from the RLS-EXEMPT ``organization`` table.

    The one unbound read of the scheduler: it answers "which tenants exist",
    so it cannot run inside one. Same shape as ``routes/tasks/calendar.py``
    ``_run_rollover_sweep``. Ordered, so the sweep is deterministic.
    """
    db = await get_db()
    try:
        rows = (await db.execute(
            text("SELECT id FROM organization ORDER BY id"))).fetchall()
    finally:
        await db.close()
    return [str(r.id) for r in rows]


async def _sweep_one_org(organization_id: str) -> list[tuple[str, int | None]]:
    """Close the orphaned syncs of one organization and list its accounts
    with ``sync_enabled``, inside ONE ``tenant_session(org)``.

    The account read filters on ``organization_id`` as well as RLS, so an
    account binds only the organization that owns it on every catalog."""
    async with tenant_session(organization_id) as db:
        await _close_orphaned_syncs(db, organization_id)
        result = await db.execute(
            text(
                """SELECT id, sync_interval_secs
                   FROM email_accounts
                   WHERE sync_enabled = true
                     AND organization_id = CAST(:org AS uuid)"""
            ),
            {"org": organization_id},
        )
        # str(), not row.id. asyncpg hands back a UUID OBJECT, and this
        # value is the `account_id: str` threaded through the entire
        # new-mail pipeline — sync, rules, drafting, memory scoping.
        # Anything that merely puts it in a SQL parameter works fine, so
        # the wrong type stayed invisible until something did string
        # work with it: the reply drafter raised
        # "'asyncpg.pgproto.pgproto.UUID' object has no attribute
        # 'strip'" and silently produced no draft, while the LABEL
        # action on the same rule succeeded. Every other entry point
        # (routes, webhook) already passes a real str.
        return [(str(row.id), row.sync_interval_secs)
                for row in result.fetchall()]


# -- Core sync logic (shared with manual /email/sync endpoint) ---------------


async def _backfill_bodies(org: str, account_id: str, provider: Any) -> int:
    """Phase (e): hydrate a bounded batch of empty bodies. Returns how many
    it wrote.

    Read the candidates in one ``tenant_session(org)``. Fetch each body with
    NO session open. Write the bodies in a second block (EM-T4a-1). With no
    candidates it opens one block and makes no provider call. No step commits,
    because the seam commits when each block exits."""
    async with tenant_session(org) as db:
        candidates = await body_backfill.select_missing_bodies(db, account_id)
    if not candidates:
        return 0
    fetched = await body_backfill.fetch_bodies(provider, account_id, candidates)
    if not fetched:
        return 0
    async with tenant_session(org) as db:
        return await body_backfill.write_bodies(db, account_id, fetched)


async def _embed_messages(org: str, account_id: str) -> int:
    """Phase (f): embed a bounded batch for semantic search. Returns how many
    it wrote.

    Read the pending messages in one ``tenant_session(org)``. The read step
    returns ``None`` when semantic search is off. Call the model with NO
    session open. Write the vectors in a second block (EM-T4a-1)."""
    async with tenant_session(org) as db:
        pending = await email_embeddings.select_pending_embeddings(
            db, account_id)
    if pending is None:
        return 0
    vectors = await email_embeddings.compute_embeddings(pending)
    if vectors is None:
        return 0
    async with tenant_session(org) as db:
        return await email_embeddings.write_embeddings(
            db, account_id, pending, vectors)


_WRITE_CREDENTIALS = text(
    """UPDATE email_accounts
       SET credentials_encrypted = :creds, updated_at = now()
       WHERE id = :id"""
)

#: The stored ids among the messages below the floor (EM-T6a item 6).
_STORED_IDS = text(
    """SELECT provider_message_id FROM email_messages
       WHERE account_id = :aid AND provider_message_id = ANY(:pids)"""
)

#: The old mail of a long pause starts no rule (WS-17 EM-T6i, D-EM-86). It
#: runs in the transaction of phase (c), and ``created_at`` defaults to the
#: time of that transaction, so it marks only the rows that the sweep just
#: inserted. "Process past emails" still reaches them.
_HOLD_OLD_PAUSE_MAIL = text(
    """UPDATE email_messages SET rules_held_back_at = now()
       WHERE account_id = :aid AND provider_message_id = ANY(:pids)
         AND created_at >= now() AND received_at < :rolled
         AND rules_processed_at IS NULL AND rules_held_back_at IS NULL"""
)


async def _hold_old_pause_mail(
    db: Any, account_id: str, messages: list[Any], *,
    swept: datetime, rolled: datetime,
) -> None:
    """Keep the automatic rules off each mail of a long pause that is older
    than ``rolled``, the floor of a normal cycle. A normal cycle has ``swept``
    at or after ``rolled``, and it then sends no statement."""
    if swept >= rolled:
        return
    old = sorted({m.provider_message_id for m in messages
                  if import_window.below_floor(m.received_at, rolled)})
    if old:
        await db.execute(_HOLD_OLD_PAUSE_MAIL,
                         {"aid": account_id, "pids": old, "rolled": rolled})


async def _drop_below_floor(
    db: Any, account_id: str, messages: list[Any], floor: datetime,
) -> list[Any]:
    """The messages that phase (c) may write: the backstop of the floor.

    It drops each message older than ``floor`` (D-EM-10, EM-T6a item 6). It
    keeps such a message when its row is already stored, so the sync still
    updates it. It keeps a message with no ``received_at``. With no message
    below the floor, it makes no query. Otherwise ONE query reads the stored
    ids. The caller hands in the session of phase (c)."""
    old = {m.provider_message_id for m in messages
           if import_window.below_floor(m.received_at, floor)}
    if not old:
        return messages
    rows = (await db.execute(
        _STORED_IDS, {"aid": account_id, "pids": sorted(old)})).fetchall()
    drop = old - {r.provider_message_id for r in rows}
    kept = [m for m in messages if m.provider_message_id not in drop
            or not import_window.below_floor(m.received_at, floor)]
    if len(kept) < len(messages):
        logger.info("sync.dropped_below_floor account=%s count=%d",
                    account_id, len(messages) - len(kept))
    return kept


#: Task 5395. The class key of a mail whose write the database refused.
#: It joins ``EMPTY_SHELL`` as a reason why a mail adds no row.
WRITE_REFUSED = "write_refused"


#: What :func:`_upsert_isolated` returns for a mail that the database refused.
#: A stubbed upsert returns ``None``, which counts as a change, so ``None``
#: cannot be the signal.
_ROW_REFUSED: Any = object()


#: Task 5395. The mails that one sync cycle skipped. ``_sync_account`` sets
#: it, and the import adds to it, so no signature of the import changes.
_skip_stats: contextvars.ContextVar[dict[str, int] | None] = (
    contextvars.ContextVar("email_sync_skip_stats", default=None))


def _count_skips(count: int) -> None:
    """Add *count* mails that the database refused to the running cycle."""
    stats = _skip_stats.get()
    if stats is not None and count:
        stats["skipped"] = stats.get("skipped", 0) + count


async def _upsert_isolated(
    db: Any, account_id: str, msg: Any, skips: list[str] | None, *,
    reclaim: bool, **kw: Any,
) -> Any:
    """:func:`upsert_message` for one mail, inside its own savepoint.

    A mail that the database refuses (a ``DataError`` such as a value that
    Postgres cannot store) rolls back its savepoint only. The rows of the
    batch that came before it stay. The refusal adds the key of its class to
    *skips*, logs the class and the account (no value of the mail), and
    returns ``_ROW_REFUSED`` so the caller can go on (task 5395). A lost connection
    is not a bad mail: it raises, as before. A database with no savepoint
    (a test fake) runs the plain upsert."""
    begin = getattr(db, "begin_nested", None)
    if begin is None:
        return await upsert_message(db, account_id, msg, reclaim=reclaim, **kw)
    try:
        async with begin():
            return await upsert_message(
                db, account_id, msg, reclaim=reclaim, **kw)
    except DBAPIError as exc:
        if exc.connection_invalidated or not _is_row_error(exc):
            raise
        logger.warning("email.upsert_refused account=%s class=%s error=%s",
                       account_id, WRITE_REFUSED, type(exc.orig).__name__)
        if skips is not None:
            skips.append(WRITE_REFUSED)
        return _ROW_REFUSED


#: The SQLSTATE codes of a row that Postgres cannot store: 22021 (a byte
#: sequence that is not valid, the NUL), 22P05 (a character with no match in
#: the encoding) and 22001 (a value too long). Other data and integrity
#: faults mean a code or schema defect, and they must fail the cycle loud.
_ROW_ERROR_CODES = frozenset({"22021", "22P05", "22001"})


def _is_row_error(exc: DBAPIError) -> bool:
    """True when *exc* is about the data of one row (``_ROW_ERROR_CODES``).
    The asyncpg driver gives a plain ``Error``, so the code decides."""
    code = (getattr(exc.orig, "sqlstate", None)
            or getattr(exc.orig, "pgcode", None) or "")
    return str(code) in _ROW_ERROR_CODES


async def _write_messages(
    db: Any, account_id: str, messages: list[Any], floor: datetime, *,
    learn_labels: bool = False, reclaim: bool = False,
    mark_invites: bool = False, skips: list[str] | None = None,
) -> tuple[list[Any], list[Any], int]:
    """Write *messages* in the session of the caller. Returns the messages
    that it wrote, the label changes, and how many rows really changed (an
    insert, an update or a ``[DELETED]`` marker). An upsert that the guard
    skipped is not a change.

    The ONE write of phase (c) and of each import batch (EM-T6b). It drops
    each message below the floor first (``_drop_below_floor``). A
    ``[DELETED]`` marker deletes a row in ``drafts`` and moves any other row
    to TRASH (WS-17 EM-G4b E-B2). Only the Gmail history sends the marker.
    Every other message goes through the shared upsert. With
    ``learn_labels``, it reads the stored categories of an existing row
    first, because the upsert overwrites them. ONE read covers the batch. A
    message id that repeats in the batch reads its row again, so it sees what
    the first copy wrote.
    ``reclaim`` goes to the upsert. Each caller passes the
    ``REKEYS_MESSAGE_IDS`` attribute of its provider (WS-17 EM-G1, D-EM-34).
    The upsert refuses an empty shell (DIG-1). Such a message stays in the
    list that it returns, because the reconcile reads the listed set. It
    writes one ``email.sync_refused`` line with the count.

    **The batch writes in ONE savepoint, not one for each mail** (task 5528).
    The persist seam removes each character that Postgres refuses before the
    bind (``persist.strip_nul``), so a batch almost never fails. A savepoint
    for each mail held a background slot for about a minute on a batch of
    1,000 mails. When the database still refuses a row
    (``_ROW_ERROR_CODES``), the savepoint of the batch rolls back, and the
    batch runs again with a savepoint for each mail
    (:func:`_upsert_isolated`). Then a refused mail adds no row, fails no
    batch and adds to *skips* (task 5395).
    It never calls ``commit()``."""
    kept = await _drop_below_floor(db, account_id, messages, floor)
    stored_categories: dict[str, list[Any]] = {}
    if learn_labels:
        pids = sorted({m.provider_message_id for m in kept
                       if m.subject != "[DELETED]"})
        if pids:
            rows = (await db.execute(_STORED_CATEGORIES_MANY, {
                "aid": account_id, "pids": pids})).fetchall()
            stored_categories = {r.provider_message_id: _Stored(r) for r in rows}
    write = functools.partial(
        _write_kept, db, account_id, kept, stored_categories,
        learn_labels=learn_labels, reclaim=reclaim, mark_invites=mark_invites)
    begin = getattr(db, "begin_nested", None)
    if begin is None:
        # A test fake with no savepoint: the plain write, as before.
        label_changes, changed = await write(isolate=False, skips=skips)
    else:
        try:
            async with begin():
                label_changes, changed = await write(isolate=False, skips=None)
        except DBAPIError as exc:
            if exc.connection_invalidated or not _is_row_error(exc):
                raise
            # The savepoint of the batch rolled back, so no row of the batch
            # stays. Write each mail again, in its own savepoint.
            logger.warning("email.batch_refused account=%s count=%d error=%s",
                           account_id, len(kept), type(exc.orig).__name__)
            label_changes, changed = await write(isolate=True, skips=skips)
    refused = _refused_count(kept)
    if refused:
        # DIG-1 (§24.4): one line for each write. The upsert logs each
        # refusal. This line gives the count, and no value of a mail.
        logger.info("email.sync_refused account=%s count=%d",
                    account_id, refused)
    return kept, label_changes, changed


async def _write_kept(
    db: Any, account_id: str, kept: list[Any],
    stored_categories: dict[str, list[Any]], *, learn_labels: bool,
    reclaim: bool, mark_invites: bool, isolate: bool,
    skips: list[str] | None,
) -> tuple[list[Any], int]:
    """The loop of :func:`_write_messages` over the kept messages. Returns the
    label changes and the count of changed rows.

    With ``isolate`` False it calls the upsert as it is, so a refused row
    raises and the caller rolls back the batch. With ``isolate`` True each
    mail goes through :func:`_upsert_isolated` (task 5528). The loop keeps
    no state between two runs, so the retry of a batch starts clean."""
    label_changes: list[Any] = []
    seen: set[str] = set()
    changed = 0
    # With the flag off the call is the same as before CE-16b.
    marked = {"mark_invite": True} if mark_invites else {}

    async def upsert(msg: Any, **kw: Any) -> Any:
        if isolate:
            return await _upsert_isolated(
                db, account_id, msg, skips, reclaim=reclaim, **kw)
        return await upsert_message(db, account_id, msg, reclaim=reclaim, **kw)

    for msg in kept:
        pid = msg.provider_message_id
        repeat = pid in seen
        seen.add(pid)
        if msg.subject == "[DELETED]":
            changed += 1
            params = {"account_id": account_id,
                      "provider_id": msg.provider_message_id}
            # Only a real marker deletes a draft, never a subject (review
            # round 1 F3). The draft goes first, so the move to TRASH cannot
            # keep it. A message whose subject is "[DELETED]" moves to TRASH,
            # as on main.
            if getattr(msg, "deletion_marker", False):
                await db.execute(_DELETE_DELETED_DRAFT, params)
            await db.execute(_TRASH_DELETED, params)
            continue
        old_categories = None
        if getattr(msg, "update_only", False):
            # Task 5248: a stub carries no categories. So it never feeds the
            # label learner, which would read it as a member who cleared them.
            if await upsert(msg) not in (False, _ROW_REFUSED):
                changed += 1
            continue
        if learn_labels and repeat:
            stored = (await db.execute(_STORED_CATEGORIES, {
                "aid": account_id, "pid": pid})).fetchone()
            old_categories = _Stored(stored) if stored else None
        elif learn_labels:
            # Existing rows only — a brand-new message has no prior
            # categories to diff against.
            old_categories = stored_categories.get(pid)
        if (old_categories is not None and getattr(msg, "unnamed_labels", None)
                and old_categories.provider_labels is not None):
            _add_named_labels(msg, old_categories)
        # ONE shared ingest upsert (message + attachments); see
        # email_ingestion.persist.upsert_message.
        # ``None`` (a stubbed upsert) counts as a change, never as a skip.
        wrote = await upsert(msg, **marked)
        if wrote is not False and wrote is not _ROW_REFUSED:
            changed += 1
        # DIG-1: a refused shell wrote no row, so it never feeds the label
        # learner, which would read its empty categories as a change. A mail
        # that the database refused (task 5395) feeds it no more.
        # Task 6635: a mail whose categories are not authoritative says
        # nothing about its labels (IMAP, and Gmail with no label list).
        # ``persist`` keeps the stored labels then, so nobody removed one. A
        # missing attribute means False, as in ``persist._message_params``.
        if (old_categories is not None and wrote is not _ROW_REFUSED
                and getattr(msg, "categories_authoritative", False)
                and refusal_class(msg) is None):
            label_changes.append((msg, old_categories))
    return label_changes, changed


class _Stored(list):
    """The stored categories of a mail, before this sync wrote it.

    ``provider_labels`` holds the ``labels`` column: the label set that the
    PROVIDER gave at the last honest read (Gmail ids, Outlook names). Only
    ``persist`` writes that column, so a label that Metorite wrote is not in
    it until the provider gave it back (task 6640). None is a row with no
    such set."""

    def __init__(self, row: Any) -> None:
        super().__init__(row.categories or [])
        got = getattr(row, "labels", None)
        self.provider_labels = None if got is None else set(got)


def _label_names(raw: Any) -> set[str]:
    """The names *raw* as the label learner compares them."""
    return {str(c).strip().lower() for c in raw if c}


def _add_named_labels(msg: Any, old: _Stored) -> None:
    """Join a read with an unnamed label id to the stored labels *old* (task
    6640). The label list named some ids of the mail and not all. A label that
    it named is news, so the read adds it and teaches that. A label that is not
    in the read can be the one with no name, so nothing goes.

    The provider set takes the named ids only. So the next honest read still
    finds each label that went, and the label that had no name here."""
    named = _label_names(_canon_categories(msg.categories))
    msg.categories = [*(c for c in _canon_categories(old)
                        if not _label_names([c]) & named), *msg.categories]
    msg.labels = sorted(old.provider_labels
                        | (set(msg.labels) - msg.unnamed_labels))
    msg.categories_authoritative = True


async def _judge_label_moves(
    provider: Any, changes: list[tuple[Any, _Stored]],
) -> None:
    """Write on each changed mail the labels that the PROVIDER added and took
    since its last read (``EmailMessage.label_moves``, task 6640). The label
    learner learns from no other label.

    A label can be missing with no act of the member on this mail:

    * Metorite wrote it, and the provider does not have it yet, or never got
      it. The provider set did not move, so nothing is judged.
    * The member deleted or renamed the label. So a label that went must still
      be in the label list. When it is not, the mail teaches nothing, because
      an added Outlook name can be the new name of the old one.

    The list is read AFTER the mail, with no session open, so a label that
    went during the sync is not in it. It is ONE read for the sync, and only
    when the provider took a label that we still store."""
    took: list[tuple[Any, set[str]]] = []
    for msg, old in changes:
        before, now = old.provider_labels, set(msg.labels or [])
        msg.label_moves = (set(), set())
        if before is None:
            continue
        missing = _label_names(old) - _label_names(msg.categories or [])
        gone = {i for i in before - now
                if _label_names([provider.label_name(i)]) & missing}
        msg.label_moves = (
            _label_names(provider.label_name(i) for i in now - before), set())
        if gone:
            took.append((msg, gone))
    if not took:
        return
    listed = await provider.labels_listed_now(set().union(*(g for _, g in took)))
    for msg, gone in took:
        msg.label_moves = (
            (msg.label_moves[0], _label_names(listed[i] for i in gone))
            if gone <= listed.keys() else (set(), set()))


def _catch_up_watermark(row: Any) -> datetime | None:
    """How far back the recurring sweep reads after a pause (EM-T6b item 9).

    ``last_synced_at`` minus ``CATCH_UP_MARGIN``, or ``created_at`` when the
    mailbox never finished a sync (D-EM-13). ``None`` when the row holds
    neither, and the sweep then reads its normal pages."""
    synced = getattr(row, "last_synced_at", None)
    if synced is not None:
        return synced - CATCH_UP_MARGIN
    return getattr(row, "created_at", None)


class _CatchUp(NamedTuple):
    """What phase (d) and the loop do after the recurring sweep (fix rounds
    3 and 4)."""

    #: Phase (d) keeps ``last_synced_at``, so the next cycle reads the
    #: pause again.
    keep_watermark: bool
    #: The ``sync_error`` note. It names folders, never a provider message.
    note: str | None
    #: The loop counts the cycle as a soft failure and backs off.
    back_off: bool


def _abandon_note(folders: str) -> str:
    """The ``sync_error`` note of an abandoned catch-up."""
    return (f"The catch-up of {folders} stopped after {CATCH_UP_MAX_MISSES} "
            "tries. Older mail of the pause can be missing.")


def _watermark_outcome(
    account_id: str, sync_result: Any, row: Any, import_error: str | None,
    *, from_loop: bool = False, import_open: bool = False,
) -> _CatchUp:
    """What phase (d) does with the watermark, and the ``sync_error`` note of
    a short catch-up (fix rounds 3 and 4).

    * A failed import on a mailbox that never finished a sync keeps
      ``last_synced_at`` NULL. The next sweep then reads back to
      ``created_at``, so the mail since the connect still lands. An import
      that stopped early (``import_open``, EM-G4b-f3) keeps it NULL too.
    * A complete cycle reads every folder back to the watermark. It clears
      the count and the abandon, whoever called it.
    * A short cycle keeps the watermark and writes a note with the folder
      name. The loop counts it as a soft failure and backs off.
    * Only a LOOP cycle (``from_loop``) adds to the count (fix round 4). The
      loop backs off, so 6 of its cycles span about 3 hours (600 + 1200 +
      2400 + 3600 + 3600 seconds). The webhook, the manual sync, the rerun
      and the deep downloads run when mail arrives or a member acts. If they
      counted, a busy mailbox could abandon a gap within minutes. A minimum
      age was the other choice: it needs a clock and a second state, and the
      loop already gives the time.
    * At ``CATCH_UP_MAX_MISSES`` the catch-up is abandoned. The watermark
      moves on, and the log says ``sync.catch_up_abandoned`` with the folder
      and the gap. The abandon is sticky (fix round 4): each later short
      cycle keeps no watermark, adds no count, writes the note of the
      abandon again and does not back the loop off. Only a complete cycle
      clears it. Before fix round 4 the count started again, and the loop
      backed off in rounds of 6 for as long as the folder failed.

    The note reaches the API only. ``sync_status`` stays ``idle``, and the
    UI shows ``sync_error`` only for ``error`` (spec §10.4.7 EM-T6b).
    """
    keep_null = ((import_error is not None or import_open)
                 and getattr(row, "last_synced_at", None) is None)
    key = _lock_key(account_id)
    if not getattr(sync_result, "catch_up_incomplete", False):
        _catch_up_misses.pop(key, None)
        _catch_up_abandoned.discard(key)
        return _CatchUp(keep_null, None, False)
    folders = ", ".join(getattr(sync_result, "catch_up_folders", None) or []) or "a folder"
    if key in _catch_up_abandoned:
        return _CatchUp(keep_null, _abandon_note(folders), False)
    misses = _catch_up_misses.get(key, 0) + (1 if from_loop else 0)
    if misses < CATCH_UP_MAX_MISSES:
        if misses:
            _catch_up_misses[key] = misses
        return _CatchUp(
            True, f"The catch-up of {folders} is incomplete. The next sync tries again.",
            True)
    _catch_up_misses.pop(key, None)
    _catch_up_abandoned.add(key)
    watermark = _catch_up_watermark(row)
    gap = (datetime.now(UTC) - watermark).total_seconds() if watermark else 0.0
    logger.warning("sync.catch_up_abandoned account=%s folder=%s gap_secs=%d misses=%d",
                   account_id, folders, int(gap), misses)
    return _CatchUp(keep_null, _abandon_note(folders), False)


def _waits_for_folders(row: Any) -> bool:
    """True while the import after a Hard resync is open (WS-17 EM-T6h).

    That act deleted the mail of each folder that it could read. An import
    that ends without one of them loses its mail for good, so it waits for
    each folder, however long (``import_waits_for_all``). The row tells it: a first import is
    open, and ``history_before`` is set. So a restart keeps the answer. Two
    other rows look the same, when an extend or a Hard resync came before: an
    import that goes on after the storage limit, and a new import range. They
    wait too, and they lose nothing."""
    return (not getattr(row, "initial_sync_done", False)
            and getattr(row, "history_before", None) is not None)


def _count_missing_folders(
    account_id: str, sync_result: Any, *, counts: bool,
) -> None:
    """Count the loop cycles in a row with user folders missing (task 6952).

    An import waits for a full folder list. After ``CATCH_UP_MAX_MISSES`` such
    cycles it goes on without the missing folders
    (``take_short_folder_list``), but not after a Hard resync
    (``_waits_for_folders``). The count is not the one of the abandon,
    because a mailbox can reach that one for its inbox alone."""
    key = _lock_key(account_id)
    if USER_FOLDERS_NAME not in (
            getattr(sync_result, "catch_up_folders", None) or []):
        _folder_list_misses.pop(key, None)
    elif counts:
        _folder_list_misses[key] = _folder_list_misses.get(key, 0) + 1


def _cycle_result(
    synced: int, history_id: Any, import_error: str | None, catch_up: _CatchUp,
    *, limit: bool = False, changed: int | None = None,
    resume_soon: bool = False, skipped: int = 0,
) -> dict[str, Any]:
    """The result of a sync cycle. A failed import is an error for each
    caller, after the new mail landed. A short catch-up is a soft failure:
    the loop backs off, and no caller sees an error (fix round 3). An
    abandoned catch-up is no failure, so the loop polls at its interval
    (fix round 4). ``limit`` is true when the storage limit stopped the
    import (WS-17 EM-T6c item 5), and the result then holds ``limit: true``.
    ``changed`` counts the rows the cycle really wrote. ``synced`` counts
    every message it listed, written or not. ``resume_soon`` tells the loop
    to come back after ``SYNC_RESUME_SECS`` (EM-G4b-f3)."""
    result: dict[str, Any] = {"synced": synced, "history_id": history_id}
    if changed is not None:
        result["changed"] = changed
    if limit:
        result["limit"] = True
    if resume_soon:
        result["resume_soon"] = True
    if skipped:
        # Task 5395: the mails that the database refused. The run goes on.
        result["mails_skipped"] = skipped
    if catch_up.back_off:
        result["catch_up_incomplete"] = True
    elif catch_up.note:
        result["catch_up_abandoned"] = True
    if import_error:
        result["error"] = import_error
    return result


def _early_stop(
    account_id: str, sync_result: Any, history_id: Any, *, imported: int,
    import_error: str | None, import_stop: str | None,
) -> tuple[str | None, bool]:
    """The error of a cycle, and whether the loop comes back soon (EM-G4b-f3).

    An import that read its share goes on soon. A rate limit only delays the
    mailbox while the cycles move, so such a cycle shows no error and the
    loop does not back off. Each other cycle clears the clock.

    A cycle moves when the import wrote mail, or when the cursor moved. Mail
    in the result is not enough: a sweep with no seed reads the same labels
    in each cycle and stores nothing. Only an import error that IS the rate
    limit goes away. Each other import error stays."""
    limited_import = import_stop == _IMPORT_RATE_LIMITED
    if not limited_import and getattr(sync_result, "rate_limited", False) is not True:
        _rate_limit_since.pop(_lock_key(account_id), None)
        return import_error, import_stop == _IMPORT_PAUSED
    cursor = getattr(sync_result, "new_history_id", None)
    moved = imported > 0 or cursor not in (None, history_id)
    if not _rate_limit_is_soft(account_id, progress=moved):
        return import_error or _RATE_LIMIT_ERROR, False
    kept = None if limited_import else import_error
    return kept, kept is None


def _raised_limit_is_soft(
    account_id: str, exc: Exception, *, deep: bool | None, imported: int,
    import_error: str | None, import_stop: str | None,
) -> bool:
    """True when the exception of a cycle only delays the mailbox (EM-G4b-f3).

    A deep sync keeps each error, because a download job reads its result
    (``download_failure``) and has no resume point. A cycle whose import
    failed for another reason keeps that failure too."""
    if deep or not isinstance(exc, ProviderRateLimited):
        return False
    if import_error is not None and import_stop != _IMPORT_RATE_LIMITED:
        return False
    return _rate_limit_is_soft(account_id, progress=imported > 0)


def _next_cursor(
    account_id: str, sync_result: Any, catch_up: _CatchUp,
) -> tuple[Any, _CatchUp]:
    """The cursor that phase (d) writes, and the catch-up outcome (WS-17
    EM-G4b E-B1).

    The cursor is ``new_history_id``. When that is None, phase (d) keeps the
    stored cursor through ``COALESCE``. Only Gmail sets ``cursor_reset``,
    after its cursor went stale and it swept back to the watermark. A sweep
    that stopped short returns no cursor, so the stale one stays and the
    next cycle sweeps again. When ``_watermark_outcome`` abandons that
    catch-up after ``CATCH_UP_MAX_MISSES`` short loop cycles, phase (d)
    writes ``reseed_history_id`` instead. A Resync then recovers the older
    gap.

    Each reset logs ``gmail.history_reset`` with the mailbox id. When the
    seed failed too, it logs ``gmail.reseed_failed``, and the cycle backs
    off, because the stale cursor stays and the next cycle sweeps again.
    Without the back-off, a sticky abandon swept at each interval (review
    round 1 F6). No line names a subject or an address.

    A rate limit after a finished history page sets ``rate_limited`` (WS-17
    EM-G4b-f1, D-G4b-f1-2). Phase (d) then writes the page position and the
    messages of the finished pages. The cycle keeps the watermark, because
    the backlog past the position is not read yet, and the loop backs off,
    as for a short catch-up. IMAP sets it when more than one share of new
    mail waits (EM-T6i). Outlook never sets it."""
    new = getattr(sync_result, "new_history_id", None)
    if getattr(sync_result, "rate_limited", False):
        return new, catch_up._replace(back_off=True, keep_watermark=True)
    fresh = getattr(sync_result, "reseed_history_id", None)
    abandoned = bool(catch_up.note and not catch_up.back_off)
    if not getattr(sync_result, "cursor_reset", False):
        # A first sweep of Gmail with a label that still fails (task 6952).
        # Its cursor names the labels to read again, so the abandon takes the
        # seed, and the history read goes on from there.
        return (fresh if abandoned and fresh is not None else new), catch_up
    logger.warning("gmail.history_reset account=%s complete=%s seeded=%s",
                   account_id, new is not None, fresh is not None)
    if fresh is None:
        logger.warning("gmail.reseed_failed account=%s", account_id)
        return new, catch_up._replace(back_off=True)
    if new is None and abandoned:
        logger.warning("email.gmail_history_gap_abandoned account=%s misses=%d",
                       account_id, CATCH_UP_MAX_MISSES)
        return fresh, catch_up
    return new, catch_up


def _log_cursor(cursor: Any) -> Any:
    """The cursor that ``email_sync_log.provider_history_id`` keeps (WS-17
    EM-G4b review round 1 F7).

    A JSON cursor goes in as NULL, as the cursor of the Outlook delta does
    (EM-T4d review round 1 F5), because nothing reads that copy. So a held
    Gmail cursor gives NULL, and a plain history id goes in as it is."""
    if isinstance(cursor, str) and cursor.lstrip().startswith("{"):
        return None
    return cursor


async def _seed_before_import(
    account_id: str, provider: Any, history_id: Any,
) -> Any:
    """The cursor that the sweep after an import reads from (WS-17 EM-G4b
    E-B3).

    With no stored cursor, the provider seeds one BEFORE the import, so the
    sweep of the same cycle reads each change made during the import. A
    provider with no seed returns None, as Outlook and IMAP do, and the
    stored value then goes on unchanged. A fake with no ``seed_cursor`` gets
    the same. A failed seed never stops new mail (owner answer Q2): it logs
    ``sync.seed_failed`` with the class of the error, and the import and
    the sweep still run. The sweep then seeds on its own. A rate limit whose
    tries are spent (``ProviderRateLimited``) is no failed seed. It fails
    the cycle before the import sends a request (EM-G4a item 9, review
    round 1 F2)."""
    if history_id:
        return history_id
    _, seeded = await _ask_seed(account_id, provider)
    return seeded or history_id


async def _ask_seed(account_id: str, provider: Any) -> tuple[bool, Any]:
    """Whether the provider answered, and its fresh cursor. The cursor is
    None for a provider with no seed, such as Outlook and IMAP."""
    seed = getattr(provider, "seed_cursor", None)
    if seed is None:
        return True, None
    try:
        return True, await seed()
    except ProviderRateLimited:
        raise
    except Exception as exc:
        logger.warning("sync.seed_failed account=%s error=%s",
                       account_id, type(exc).__name__)
        return False, None


async def _seed_for_import(
    org: str, account_id: str, provider: Any, stored: Any, *, resets: bool,
) -> tuple[Any, bool, Any]:
    """The cursor before an import, whether the import resets it, and the
    fresh seed of that reset (task 6952).

    A cycle that resets nothing stores a missing seed at once
    (``_seed_and_store``). A Resync keeps its stored cursor and holds the
    fresh seed in memory. When the seed fails, it resets nothing."""
    if not resets:
        return (await _seed_and_store(org, account_id, provider, stored),
                False, None)
    answered, fresh = await _ask_seed(account_id, provider)
    return stored, answered, fresh


async def _reset_cursor_after_import(
    org: str, account_id: str, provider: Any, stored: Any, fresh: Any, *,
    resets: bool, complete: bool,
) -> Any:
    """The cursor that the sweep after an import reads from (task 6952). With
    ``resets`` false it is the stored one.

    The stored cursor names the point where the last good sync stopped, so
    it is the only record of the mail of a pause. It goes only when the
    import read everything (``complete``). *fresh* then replaces it, and that
    seed is older than the import, so the sweep reads each change made during
    the import. It is None for Outlook and IMAP, and their sweep starts new.

    After an import that failed, stopped or reached a cap, the stored cursor
    stays, and the sweep of this cycle reads the pause from it. Before task
    6952 the reset came first. The mailbox then counted as synced, and the
    mail of the pause never came in."""
    if not resets:
        return stored
    if not complete or getattr(provider, "import_capped", False) is True:
        logger.warning("sync.resync_keeps_cursor account=%s", account_id)
        return stored
    async with tenant_session(org) as db:
        await db.execute(_STORE_SEED, {"id": account_id, "seed": fresh})
    return fresh


async def _seed_and_store(
    org: str, account_id: str, provider: Any, history_id: Any,
) -> Any:
    """``_seed_before_import``, with a new seed stored at once (EM-G4b-f3).

    Phase (d) writes the cursor at the end of a cycle. A sweep that raises
    never reaches it. The next cycle would then seed a later value, and mail
    that arrived between the two seeds would reach neither the import, which
    reads older mail, nor the history."""
    seeded = await _seed_before_import(account_id, provider, history_id)
    if seeded and seeded != history_id:
        async with tenant_session(org) as db:
            await db.execute(_STORE_SEED, {"id": account_id, "seed": seeded})
    return seeded


def _storable(messages: list[Any]) -> list[Any]:
    """The messages that may add a row: each one that is not ``update_only``
    (task 5248) and not an empty shell (``persist.refusal_class``, DIG-1).
    A refused message counts as no mail, and it never moves the import
    mark."""
    return [m for m in messages if not getattr(m, "update_only", False)
            and refusal_class(m) is None]


def _refused_count(messages: list[Any]) -> int:
    """How many of *messages* the upsert refuses as an empty shell (DIG-1).
    A stub (``update_only``) never counts, because the upsert does not
    refuse it. A ``[DELETED]`` marker has a subject, so the rule keeps it."""
    return sum(1 for m in messages
               if not getattr(m, "update_only", False)
               and refusal_class(m) is not None)


def _oldest_received(messages: list[Any]) -> datetime | None:
    """The oldest ``received_at`` among *messages*, or None with no date. A
    refused stub does not count (task 5248)."""
    dated = [m.received_at for m in _storable(messages)
             if m.received_at is not None]
    return min(dated) if dated else None


async def _confirm_gone(
    provider: Any, candidates: list[tuple[Any, str | None, str | None]], *,
    account_id: str | None = None,
) -> list[Any]:
    """The candidate rows whose message the provider no longer has.

    It asks the provider with no session open (fix round 3), and the
    provider decides the key (WS-17 EM-G5b item 6, C1):

    * Gmail asks ``message_gone`` by ``provider_message_id``. Gmail never
      changes the id of a message, and a Message-ID can be on two messages.
      Only ``True``, a 404 with the reason ``notFound``, trashes the row.
    * Outlook asks ``message_exists`` by ``internet_message_id``. A move in
      the Outlook client gives the message a new id, so the import did not
      read it, and the lookup still finds it. Only ``False`` trashes the row.

    A row with no key, a failed lookup, or a provider with no lookup keeps
    its row: the reconcile never trashes on doubt. A rate limit whose tries
    are spent (``ProviderRateLimited``) stops the confirm (item 11, C4). The
    rows that it did not confirm keep their folder, and the log line
    ``sync.import_reconcile_rate_limited`` names ``account_id``."""
    gone_by_id = getattr(provider, "message_gone", None)
    exists = getattr(provider, "message_exists", None)
    if gone_by_id is None and exists is None:
        return []
    gone: list[Any] = []
    for asked, (row_id, provider_message_id, internet_message_id) in enumerate(
            candidates):
        try:
            if gone_by_id is not None:
                if provider_message_id and await gone_by_id(
                        provider_message_id) is True:
                    gone.append(row_id)
            elif internet_message_id and await exists(
                    internet_message_id) is False:
                gone.append(row_id)
        except ProviderRateLimited:
            logger.warning("sync.import_reconcile_rate_limited account=%s gone=%d "
                           "unconfirmed=%d", account_id, len(gone),
                           len(candidates) - asked)
            break
        except Exception as exc:
            logger.info("sync.import_reconcile_lookup_failed error=%s",
                        type(exc).__name__)
            continue
    return gone


async def _reconcile_import(
    org: str, account_id: str, provider: Any,
    snapshot: list[tuple[str, str, Any]], started_at: datetime | None,
) -> None:
    """Reconcile deletions against the full snapshot of a member-act import.

    One block reads the candidates. The provider then confirms each one with
    no session open, and a second block moves the confirmed rows to trash
    (fix round 3). A failure rolls back only the reconcile, and the sync goes
    on (fix round 1). With no database time for the start, it trashes
    nothing (fix round 2). A provider that sets
    ``import_reconcile_skips_drafts`` (Gmail) gives no row in drafts to the
    confirm (WS-17 EM-G5b item 9)."""
    if started_at is None:
        logger.warning("sync.import_reconcile_skipped account=%s reason=no_start",
                       account_id)
        return
    skip_drafts = getattr(provider, "import_reconcile_skips_drafts", False) is True
    try:
        async with tenant_session(org) as db:
            candidates = await import_reconcile_candidates(
                db, account_id, snapshot, started_at=started_at,
                skip_drafts=skip_drafts)
        gone = await _confirm_gone(provider, candidates, account_id=account_id)
        if not gone:
            return
        async with tenant_session(org) as db:
            removed = await trash_import_rows(db, gone, started_at=started_at)
        logger.info("sync.import_reconciled_deletions account=%s removed=%d "
                    "candidates=%d", account_id, removed, len(candidates))
    except Exception as exc:
        logger.warning("sync.import_reconcile_failed account=%s err=%s",
                       account_id, str(exc)[:160])


async def _import_in_batches(
    org: str, account_id: str, provider: Any, row: Any, *,
    floor: datetime, progress: bool, history: bool = False,
) -> tuple[int, str | None, bool, str | None]:
    """Run the import. Return the rows that it wrote, its error, whether the
    storage limit stopped it, and why a first import stopped early.

    The error is ``None`` when the import ended. A failed import does not
    raise (fix round 2): the cycle still runs the recurring sweep, so new mail
    lands (owner answer Q2), and then records the error. The next cycle
    resumes the import. The third value is true when the meter reached the
    limit after a batch (WS-17 EM-T6c item 5).

    The fourth value is ``_IMPORT_PAUSED`` after ``IMPORT_CYCLE_MAILS`` mails,
    or ``_IMPORT_RATE_LIMITED`` when a rate limit stopped a first import
    (EM-G4b-f3). A rate limit still returns its error, and the cycle decides
    with ``_rate_limit_is_soft`` whether the error stays. A deep sync gets no
    fourth value, because it has no resume point and its error must show.

    A history share first takes the history lane (task 5595). When another
    mailbox holds it, this share reads nothing and returns
    ``_IMPORT_PAUSED``, so the loop comes back soon."""
    tally: dict[str, Any] = {"written": 0, "limit": False, "paused": False}
    if history and not _enter_history_lane(account_id):
        logger.info("sync.history_waits account=%s reason=lane", account_id)
        return 0, None, False, _IMPORT_PAUSED
    try:
        await _run_import(org, account_id, provider, row, floor=floor,
                          progress=progress, tally=tally, history=history)
    except Exception as exc:
        _count_skips(tally.get("skipped", 0))
        logger.warning("sync.import_failed account=%s written=%d error=%s",
                       account_id, tally["written"], str(exc)[:200])
        stop = (_IMPORT_RATE_LIMITED
                if (progress or history) and isinstance(exc, ProviderRateLimited)
                else None)
        return tally["written"], str(exc), tally["limit"], stop
    finally:
        # Every exit leaves the lane, a cancel included.
        if history:
            _leave_history_lane(account_id)
    _count_skips(tally.get("skipped", 0))
    return (tally["written"], None, tally["limit"],
            _IMPORT_PAUSED if tally["paused"] else None)


#: The mails that an import which goes on from a point reads in one cycle
#: (WS-17 EM-T6f review P2). The mailbox lock is held for the whole import,
#: and the recurring sweep runs after it, so a long import held back new mail
#: (owner answer Q2). A resume at the storage limit can have a gap of tens of
#: thousands of mails, and Outlook and IMAP set no cap of their own. At this
#: cap the cycle pauses: the sweep runs, and the loop comes back after
#: ``SYNC_RESUME_SECS``. A provider cap that is smaller (Gmail, 400) wins.
RESUME_CYCLE_MAILS = 1000


def _cycle_mails(provider: Any, *, progress: bool, goes_on: bool) -> int | None:
    """The mails that this import reads before the cycle pauses, or ``None``.

    A deep sync of a member act has no resume point, so it reads to the end.
    A first import from now keeps the cap of its provider, which is
    ``None`` for Outlook and IMAP. An import that goes on from
    ``import_reached_at`` (``goes_on``) takes ``RESUME_CYCLE_MAILS`` too.
    That is a resume at the storage limit (EM-T6f), and also a first import
    in its second cycle or later."""
    if not progress:
        return None
    own = getattr(provider, "IMPORT_CYCLE_MAILS", None)
    own = own if isinstance(own, int) and not isinstance(own, bool) else None
    if not goes_on:
        return own
    return RESUME_CYCLE_MAILS if own is None else min(own, RESUME_CYCLE_MAILS)


def _estimate_writer(
    org: str, account_id: str, base: int, statement: Any,
) -> Callable[[int | None], Awaitable[None]]:
    """The ``on_estimate`` of an import with progress. A resume counts only
    the mail below the point that it reached, so the total adds ``base``.
    ``statement`` is ``_IMPORT_ESTIMATE``, or ``_HISTORY_ESTIMATE`` for the
    history run (WS-17 HIST-2).

    The history run waits for a quiet pool first (task 5595). When the pool
    stays busy, it writes no estimate in this share, and the next share
    writes one."""
    history = statement is _HISTORY_ESTIMATE

    async def on_estimate(estimate: int | None) -> None:
        total = None if estimate is None else base + estimate
        if total is None:
            logger.info("sync.import_estimate_unknown account=%s", account_id)
        if history and not await _history_may_open(account_id):
            return
        async with tenant_session(org) as db:
            await db.execute(statement, {"id": account_id, "estimate": total})

    return on_estimate


async def _write_progress(
    db: Any, account_id: str, kept: list[Any], count: int, *, history: bool,
) -> int:
    """Write the progress of one batch in its block, and return the count.

    The history run (WS-17 HIST-2) writes only while the phase is
    ``history``. When the UPDATE finds no row, it raises ``_HistoryEnded``,
    so the block rolls back the batch, and Stop wins."""
    # Task 5248: a refused stub counts as no mail, and never moves the mark.
    count += len(_storable(kept))
    params = {"id": account_id, "reached": _oldest_received(kept), "count": count}
    if not history:
        await db.execute(_IMPORT_BATCH, params)
    elif _rows(await db.execute(_HISTORY_BATCH, params)) == 0:
        raise _HistoryEnded
    return count


async def _reconcile_snapshot(
    org: str, account_id: str, provider: Any, row: Any,
    snapshot: list[tuple[str, str, Any]], tally: dict[str, Any],
) -> None:
    """The reconcile of a deep sync that read every folder (fix round 1). A
    run that the limit stopped, or that a provider capped, runs none."""
    if tally["limit"]:
        logger.info("sync.import_reconcile_skipped account=%s reason=limit",
                    account_id)
    elif getattr(provider, "import_capped", False) is True:
        logger.info("sync.import_reconcile_skipped account=%s reason=capped",
                    account_id)
    else:
        await _reconcile_import(org, account_id, provider, snapshot,
                                getattr(row, "db_now", None))


def _floor_read(provider: Any, floor: datetime) -> datetime:
    """The floor that an import really read to (WS-17 EM-T6g). ``floor`` is
    the one that the scheduler gave. A provider that clamps it again, such as
    IMAP, reports its own in ``import_floor``, and the later one counts."""
    own = getattr(provider, "import_floor", None)
    return max(floor, own) if isinstance(own, datetime) else floor


async def _end_history(
    org: str, account_id: str, count: int, *, limit: bool, floor: datetime,
) -> bool:
    """The end of a history run at the date, or at the storage limit (WS-17
    HIST-2). The limit writes ``import_window.cut_start_sql`` too. The
    date writes the start that the run reached, from ``floor`` (EM-T6g).

    It waits for a quiet pool first (task 5595). When the pool stays busy,
    it writes nothing and returns False. The next share reads no new mail
    and writes the end then."""
    if not await _history_may_open(account_id):
        return False
    async with tenant_session(org) as db:
        if limit:
            await db.execute(_HISTORY_CUT, {"id": account_id})
        else:
            await db.execute(_HISTORY_DONE, {"id": account_id, "floor": floor})
    logger.info("sync.history_done account=%s count=%d limit=%s",
                account_id, count, limit)
    return True


async def _run_import(
    org: str, account_id: str, provider: Any, row: Any, *,
    floor: datetime, progress: bool, tally: dict[str, Any],
    history: bool = False,
) -> None:
    """Import the mail of the mailbox newest first, one batch at a time.
    ``tally`` counts the rows that it wrote. WS-17 EM-T6b items 4 to 8.

    The storage limit stops it (WS-17 EM-T6c items 4 and 5). The block of
    each batch writes the meter after its messages. ``storage.ImportMeter``
    runs the full meter after the first batch and near the limit only, and
    it adds the growth of the batch after each other batch (EM-T6f review
    P1). So a run makes at most ``storage.IMPORT_FULL_METERS`` full meters,
    whatever its size. At or over the limit, the
    import fetches no next batch and sets ``tally["limit"]``. A first import
    then writes ``import_phase = 'limit'`` and ``initial_sync_done = true``.
    When the meter is under the limit again, a loop cycle resumes that import
    at ``import_reached_at`` (``_resume_at_storage_limit``, EM-T6f).
    The deep sync of a member act stops in the same way. A stopped import
    runs no reconcile, because a page that it did not read can hold rows of
    the same second as its last message.

    It fetches each batch with NO session open. One ``tenant_session(org)``
    then writes the messages of the batch, and the progress when
    ``progress`` is true. No block calls ``commit()``. An import batch runs
    neither the reconcile nor the label learner (item 10).

    ``progress`` is true for the first import only. That import writes
    ``import_phase = 'counting'``, then the estimate, then ``'importing'``,
    ``import_reached_at`` and ``import_count`` with each batch, and at the
    end ``initial_sync_done = true`` and ``import_phase = 'done'``. A resume
    starts at ``import_reached_at``, with that point as ``until``, and keeps
    the count. The upsert makes the overlap at that point harmless. The deep
    sync of a member act imports from now to the floor, and writes no
    progress column and no ``initial_sync_done``. An error raises past the
    progress, which stays as the last batch left it.

    When the deep sync of a member act ends with no error, and the provider
    reads every folder (``import_full_snapshot``), one more block reconciles
    deletions against the id, folder and time of each message the import
    wrote (fix round 1). Outlook and Gmail set it (WS-17 EM-G5b item 7). The
    recurring sweep reaches only its newest pages, so a Resync otherwise kept
    older mail that the member deleted in the mailbox. It keeps a row written
    after phase (a), and it skips a folder with too many candidates
    (``import_reconcile_candidates``, fix round 2). The provider confirms each
    candidate before a trash (``_confirm_gone``). A failed reconcile is
    logged and does not fail the sync.

    An import that a provider capped runs no reconcile either (EM-G5b item
    12, C5). Gmail sets ``import_capped`` when its import reaches
    ``IMPORT_MAX_PAGES``, so the mail below the cap stays unread. The log
    says ``sync.import_reconcile_skipped`` with ``reason=capped``, as it
    says ``reason=limit`` at the storage limit.

    A first import stops after the ``IMPORT_CYCLE_MAILS`` of its provider
    (EM-G4b-f3). A paced Gmail read takes 0.75 seconds, so the cycle gives
    the mailbox lock back, the recurring sweep gets its turn, and the next
    cycle resumes. The log says ``sync.import_paused``. A deep sync has no
    resume point, so it reads to the end. An import that goes on from
    ``import_reached_at`` also stops after ``RESUME_CYCLE_MAILS``, for each
    provider (``_cycle_mails``, EM-T6f review P2). So a resume at the
    storage limit holds the mailbox lock for one share at a time, and new
    mail syncs between the shares (owner answer Q2).

    A share pauses only after the reached point moved to an earlier second
    (``import_window.share_moved``, WS-17 EM-T6g). When one second holds more
    mails than a share, or a share adds no row, it goes on past its cap. Else
    the next share would read the same mails again, and the import would never
    end.

    ``history`` runs the history phase of an extend (WS-17 HIST-2,
    §14.4.5b). It reads from ``import_reached_at`` (the old start, or now
    when that is NULL) down to the floor, newest first, in shares of
    ``RESUME_CYCLE_MAILS`` at most. Each batch writes ``import_reached_at``
    and ``import_count`` with ``WHERE import_phase = 'history'``. When that
    finds no row, the batch rolls back and the run ends, so Stop wins. At the
    date it writes ``done``, and the start that it reached (EM-T6g). At the storage limit it writes ``done`` and
    the start of ``import_window.cut_start_sql``. It marks no calendar invite, runs
    no reconcile, and never writes ``initial_sync_done``.

    Before each session of the history run, ``_history_may_open`` waits for
    a quiet pool with no session open (task 5595). When the pool stays busy,
    the share stops as a pause, and the loop comes back later."""
    snapshot: list[tuple[str, str, Any]] | None = (
        [] if not progress and not history
        and getattr(provider, "import_full_snapshot", False)
        else None)
    until = (getattr(row, "import_reached_at", None)
             if progress or history else None)
    count = ((getattr(row, "import_count", None) or 0)
             if until is not None or history else 0)
    cycle_mails = _cycle_mails(provider, progress=progress or history,
                               goes_on=until is not None or history)
    read = 0
    # EM-T6g: the reached point that the last batch wrote.
    point = until
    on_estimate = None
    if progress:
        async with tenant_session(org) as db:
            await db.execute(_IMPORT_COUNTING, {"id": account_id, "count": count})
    if progress or history:
        on_estimate = _estimate_writer(
            org, account_id, count,
            _HISTORY_ESTIMATE if history else _IMPORT_ESTIMATE)

    # EM-T6f review P1: the full meter runs after the first batch and near the
    # limit only. Each other batch adds the growth of its own rows.
    meter = storage.ImportMeter(account_id)
    async with aclosing(provider.import_batches(
            since=floor, until=until, size=IMPORT_BATCH_SIZE,
            on_estimate=on_estimate)) as batches:
        async for batch in batches:
            pids = [m.provider_message_id for m in batch if m.provider_message_id]
            skips: list[str] = []
            if history and not await _history_may_open(account_id):
                # Task 5595: the pool stayed busy, so the share stops. The
                # batch in hand stays unwritten. The next share reads it
                # again from ``import_reached_at``, and the upsert makes
                # the overlap harmless.
                tally["paused"] = True
                break
            try:
                async with tenant_session(org) as db:
                    await meter.before_write(db, pids)
                    kept, _, _ = await _write_messages(
                        db, account_id, batch, floor,
                        reclaim=getattr(provider, "REKEYS_MESSAGE_IDS", False),
                        mark_invites=not history and mail_invites.wanted(org),
                        skips=skips)
                    reached = count
                    if progress or history:
                        reached = await _write_progress(
                            db, account_id, kept, count, history=history)
                    stored = await meter.after_write(db, pids)
            except _HistoryEnded:
                tally["ended"] = True
                logger.info("sync.history_ended account=%s count=%d",
                            account_id, count)
                break
            count = reached
            point = _oldest_received(kept) or point
            # Task 5395: the mails that the database refused in this batch.
            if skips:
                tally["skipped"] = tally.get("skipped", 0) + len(skips)
            # Task 5248: a refused stub counts as no mail.
            tally["written"] += len(_storable(kept))
            if snapshot is not None:
                snapshot.extend((m.provider_message_id, m.folder, m.received_at)
                                for m in kept)
            if storage.at_limit(stored):
                tally["limit"] = True
                logger.info("sync.import_stopped_at_limit account=%s stored=%d "
                            "written=%d full_meters=%d", account_id, stored,
                            tally["written"], meter.full_meters)
                break
            read += len(batch)
            if isinstance(cycle_mails, int) and read >= cycle_mails:
                if not import_window.share_moved(point, until):
                    logger.info("sync.import_share_goes_on account=%s read=%d",
                                account_id, read)
                    continue
                tally["paused"] = True
                logger.info("sync.import_paused account=%s read=%d",
                            account_id, read)
                break
    if tally.get("paused"):
        return
    if snapshot is not None:
        await _reconcile_snapshot(org, account_id, provider, row, snapshot, tally)
    if history and not tally.get("ended") and not await _end_history(
            org, account_id, count, limit=tally["limit"],
            floor=_floor_read(provider, floor)):
        tally["paused"] = True
        return
    if progress:
        async with tenant_session(org) as db:
            if tally["limit"]:
                await db.execute(_IMPORT_LIMIT, {"id": account_id})
            else:
                await db.execute(_IMPORT_DONE, {
                    "id": account_id, "floor": _floor_read(provider, floor)})
        logger.info("sync.import_done account=%s count=%d limit=%s "
                    "full_meters=%d", account_id, count, tally["limit"],
                    meter.full_meters)


def _credentials_json(provider: Any) -> str | None:
    """The credentials of *provider* as JSON when a refresh changed them.

    ``None`` when no provider was built, or when nothing changed. Two of
    these values tell whether a refresh happened between them (EM-T4c)."""
    if provider is None or not provider.credentials_dirty():
        return None
    return json.dumps(provider.export_credentials())


def _dirty_credentials(provider: Any, store: Any) -> str | None:
    """The encrypted credentials of *provider* when a refresh changed them.

    The error path of ``_sync_account`` writes this value (EM-T4c). It is
    ``None`` when no provider was built, or when nothing changed. A failure
    to encrypt is logged and also gives ``None``, so the error status still
    lands."""
    if store is None:
        return None
    try:
        plain = _credentials_json(provider)
        return None if plain is None else store.encrypt(plain)
    except Exception as exc:
        logger.warning("sync.credentials_keep_failed error=%s", str(exc)[:160])
        return None


async def _write_credentials_refreshed_since(
    org: str, account_id: str, provider: Any, store: Any, written: str | None,
) -> None:
    """Write the credentials when a refresh changed them after *written*.

    Phase (d) writes the credentials with the account row. Phase (e) then
    fetches bodies, and a 401 there refreshes the token again (EM-T4c).
    Microsoft can rotate the refresh token on use. So this short block
    writes the new tokens, and the next sync does not start with an old one.
    With no change since phase (d), it opens no session.

    It never raises (fix round 2). A failed write is tried once more in a
    new block. The sync has done its work, so a failure here must not turn
    it into an error: ``_webhook_sync`` would skip the new-mail pipeline,
    and the loop would double its backoff. The log names the class of the
    error and never a token."""
    now = _credentials_json(provider)
    if now is None or now == written:
        return
    for attempt in (1, 2):
        try:
            creds = store.encrypt(now)
            async with tenant_session(org) as db:
                await db.execute(_WRITE_CREDENTIALS,
                                 {"id": account_id, "creds": creds})
        except Exception as exc:
            logger.warning(
                "sync.credentials_write_failed account=%s attempt=%d error=%s",
                account_id, attempt, type(exc).__name__)
            continue
        if attempt > 1:
            logger.info("sync.credentials_write_retried account=%s", account_id)
        return
    logger.error("sync.credentials_write_lost account=%s", account_id)


async def _backfill_and_embed(
    org: str, account_id: str, provider: Any, store: Any, written: str | None,
    *, stored: int | None,
) -> None:
    """Phases (e) and (f) of a cycle, after phase (d) wrote the meter.

    At or over the storage limit, neither phase runs, so the cycle makes no
    provider call for a body and no model call (WS-17 EM-T6c item 6, owner
    answer Q3). A message that the member opens still loads its body live.
    Under the limit:

    (e) drain a bounded slice of the empty-body backlog, so full-text search
        can match on the body of mail the member has not opened (Outlook
        syncs headers only). Best effort and bounded. The backlog empties over
        successive ticks. No session is open across the provider calls.
    (f) embed a bounded batch for semantic search. A no-op unless
        ``email_semantic_search_enabled``. No session is open across the
        model call.

    Neither phase fails the sync. A 401 in phase (e) may rotate the tokens
    after phase (d) wrote them (EM-T4c), so the write of the credentials runs
    between the two phases at any meter value. It never raises."""
    over_limit = storage.at_limit(stored)
    if over_limit:
        logger.info("sync.storage_limit account=%s stored=%s "
                    "backfill=skipped embeddings=skipped", account_id, stored)
    else:
        try:
            await _backfill_bodies(org, account_id, provider)
        except Exception as exc:
            logger.warning("sync.body_backfill_failed account=%s err=%s",
                           account_id, str(exc)[:160])
    await _write_credentials_refreshed_since(
        org, account_id, provider, store, written)
    if over_limit:
        return
    try:
        await _embed_messages(org, account_id)
    except Exception as exc:
        logger.warning("sync.email_embed_failed account=%s err=%s",
                       account_id, str(exc)[:160])


def _lock_key(account_id: str) -> str:
    """The key of a mailbox lock: the canonical form of the UUID.

    A UUID in upper case, with no hyphens or in braces is the same mailbox,
    because Postgres reads each form as the same ``uuid`` (WS-17 EM-T6c
    review round 1). The manual sync takes the id from the request, so two
    forms can meet here. An id that is not a UUID keeps its text in lower
    case, and the key never raises."""
    raw = str(account_id).strip()
    try:
        return str(uuid.UUID(raw))
    except ValueError:
        return raw.lower()


def sync_busy(account_id: str) -> bool:
    """True while a sync of the mailbox runs, or a caller waits to run one."""
    return _sync_lock_users.get(_lock_key(account_id), 0) > 0


def _leave_sync_lock(key: str) -> None:
    """Count one holder or waiter out, and drop the lock when none is left."""
    left = _sync_lock_users.get(key, 0) - 1
    if left > 0:
        _sync_lock_users[key] = left
        return
    _sync_lock_users.pop(key, None)
    _sync_locks.pop(key, None)
    _sync_rerun.discard(key)


class MailboxBusy(Exception):
    """A sync held the mailbox for longer than the wait of the caller."""


@asynccontextmanager
async def hold_mailbox(account_id: str, *, wait_secs: float) -> AsyncIterator[None]:
    """Hold the lock of a mailbox for a member act that is not a sync.

    WS-17 EM-T6c gap G3. The removal of older mail holds the lock that each
    sync takes (``_sync_account``), so no import writes older mail again
    while the removal deletes it. It waits up to ``wait_secs``, then raises
    ``MailboxBusy``, and the route answers 409.

    The holder counts in ``_sync_lock_users`` like a sync does, so
    ``sync_busy`` is true while it holds the lock or waits. A loop cycle or a
    webhook sync during that time skips, and its new mail waits for the next
    loop cycle. A waiter here is not a sync, so the rerun of a holder sync
    can be lost too. The lock is released on every exit, a cancel included.

    Call it with NO session open, because the wait must not hold a pool slot.
    It opens no session itself. Fence: ``tests/unit/test_email_storage_limit.py``.
    """
    key = _lock_key(account_id)
    lock = _sync_locks.setdefault(key, asyncio.Lock())
    _sync_lock_users[key] = _sync_lock_users.get(key, 0) + 1
    try:
        try:
            async with asyncio.timeout(wait_secs):
                await lock.acquire()
        except TimeoutError:
            logger.info("sync.hold_busy account_id=%s waited=%s",
                        account_id, wait_secs)
            raise MailboxBusy(account_id) from None
        try:
            yield
        finally:
            lock.release()
    finally:
        _leave_sync_lock(key)


async def _sync_account(
    account_id: str, *, organization_id: str | None = None,
    deep: bool | None = None, since: datetime | None = None,
    if_busy: str = "wait", reset_cursor: bool = False,
    from_loop: bool = False, background: bool = False,
) -> dict[str, Any]:
    """Run one sync cycle of a mailbox, and never two at once (EM-T4f part 2).

    Every caller comes through here: the loop, the manual sync, the resync,
    the webhook sync, and the deep downloads of cleanup and of Process past.
    The cycle itself is ``_sync_cycle``. The lock key is the account id in
    lower case.

    ``if_busy`` says what a caller does when another sync holds the mailbox:

    * ``"skip"`` (the loop, the webhook, the manual sync and the resync):
      return ``SYNC_SKIPPED_BUSY`` at once, log ``sync.skipped_busy``, and
      mark the mailbox "rerun requested". The manual sync and the resync then
      answer 409.
    * ``"wait"`` (the default: the deep downloads of cleanup and Process
      past): wait up to ``SYNC_LOCK_WAIT_SECS``, then run. After the bound,
      log ``sync.busy_wait_timeout`` and return ``SYNC_SKIPPED_BUSY``.

    The holder clears the rerun mark when its cycle starts, because that
    cycle fetches after each earlier skip. A skip during the cycle sets the
    mark again. When the cycle ends with no error and no cancel, and no
    caller waits, the holder runs ONE more shallow cycle (``_rerun_once``).
    The rerun keeps the tenant binding of the holder.

    ``reset_cursor`` (the resync) runs after the import of the cycle
    (``_reset_cursor_after_import``), under the lock, so a running tick
    cannot write the cursor back.

    ``from_loop`` is true for the background loop only. Only a loop cycle
    adds to the count of short catch-ups (fix round 4,
    ``_watermark_outcome``). The rerun never passes it.

    No session is open while a caller waits, because the cycle opens its own
    sessions after the lock. The lock is released on every exit of the cycle,
    a cancel included, and a cancelled waiter leaves with no lock.
    """
    if if_busy not in ("wait", "skip"):
        raise ValueError(f"if_busy must be 'wait' or 'skip', not {if_busy!r}")
    key = _lock_key(account_id)
    if if_busy == "skip" and sync_busy(key):
        _sync_rerun.add(key)
        logger.info("sync.skipped_busy account_id=%s rerun=requested",
                    account_id)
        return dict(SYNC_SKIPPED_BUSY)

    lock = _sync_locks.setdefault(key, asyncio.Lock())
    _sync_lock_users[key] = _sync_lock_users.get(key, 0) + 1
    try:
        try:
            async with asyncio.timeout(SYNC_LOCK_WAIT_SECS):
                await lock.acquire()
        except TimeoutError:
            logger.warning("sync.busy_wait_timeout account_id=%s waited=%s",
                           account_id, SYNC_LOCK_WAIT_SECS)
            return dict(SYNC_SKIPPED_BUSY)
        try:
            # This cycle fetches after each skip made before it starts.
            _sync_rerun.discard(key)
            # H-390: the loop's cycle (fetch, write, embed) is background
            # work. It holds a bounded share of the pool.
            # The webhook passes ``background``; "Sync now" from a member
            # route passes neither and stays member work.
            bg = mark_background() if (from_loop or background) else None
            try:
                result = await _sync_cycle(
                    account_id, organization_id=organization_id,
                    deep=deep, since=since,
                    reset_cursor=reset_cursor, from_loop=from_loop)
            finally:
                release_background(bg)
            # The rerun is automated catch-up for whoever skipped, so it is
            # background work whatever started the first cycle.
            bg2 = mark_background()
            try:
                return await _rerun_once(
                    key, account_id, organization_id, result)
            finally:
                release_background(bg2)
        finally:
            lock.release()
    finally:
        _leave_sync_lock(key)


async def _rerun_once(
    key: str, account_id: str, organization_id: str | None,
    result: dict[str, Any],
) -> dict[str, Any]:
    """Run ONE more shallow cycle when a caller skipped during this one.

    The holder still holds the lock. Nothing runs when no skip came, when a
    caller waits (the cycle of that caller fetches the mail), or when this
    cycle failed. A failed rerun is logged and keeps the result of the
    holder. A merged result adds the two ``synced`` counts, so the new-mail
    pipeline of the caller also sees the mail of the rerun.

    The rerun passes no ``from_loop``, so it never adds to the count of
    short catch-ups, also after a loop cycle (fix round 4).
    """
    if key not in _sync_rerun or _sync_lock_users.get(key, 0) > 1:
        return result
    _sync_rerun.discard(key)
    # An early stop comes back soon, so a rerun would only hold the lock.
    if (not isinstance(result, dict) or result.get("error")
            or result.get("resume_soon")):
        return result
    logger.info("sync.rerun account_id=%s", account_id)
    try:
        again = await _sync_cycle(
            account_id, organization_id=organization_id, deep=False)
    except Exception as exc:
        logger.warning("sync.rerun_failed account_id=%s error=%s",
                       account_id, type(exc).__name__)
        return result
    if not isinstance(again, dict) or again.get("error"):
        logger.warning("sync.rerun_failed account_id=%s error=%s",
                       account_id, str((again or {}).get("error"))[:160])
        return result
    merged = dict(result)
    merged["synced"] = (int(result.get("synced") or 0)
                        + int(again.get("synced") or 0))
    if "changed" in result or "changed" in again:
        merged["changed"] = (int(result.get("changed") or 0)
                             + int(again.get("changed") or 0))
    merged["reran"] = True
    return merged


def _apply_resync(row: Any, *, reset_cursor: bool) -> bool:
    """Whether the cursor reset of a plain resync runs after its import
    (``_reset_cursor_after_import``, task 6952). It writes nothing and it
    deletes no mail. The Hard resync has its own act (``hard_resync.run``,
    EM-T6h).

    After a pause longer than the window, the stored cursor stays, whatever
    the caller asks (WS-17 EM-T6i). The import of the resync reads the window
    only, and the sweep reads the rest. With no cursor, Gmail starts at now,
    and it never reads the rest. The cursor also holds the point of a catch-up
    in shares. A cursor that Gmail no longer knows gives the sweep back to the
    watermark."""
    return bool(reset_cursor and row.last_history_id
                and not import_window.long_pause(
                    _catch_up_watermark(row), import_window.sync_floor(
                        since=None, import_since=None,
                        max_days=window_policy.window_max_days(row))))


async def _record_cycle_failure(
    org: str, account_id: str, sync_log_id: Any, error: str, *,
    soft: bool, creds_blob: str | None,
) -> None:
    """Write the end of a cycle that raised, in one new block.

    A ``soft`` cycle stopped for a rate limit, so the account shows no error
    (EM-G4b-f3). The log row keeps the error in both cases."""
    async with tenant_session(org) as db:
        if soft:
            await db.execute(_RATE_LIMITED_ACCOUNT, {"id": account_id})
        else:
            await db.execute(
                text(
                    """UPDATE email_accounts
                       SET sync_status = 'error', sync_error = :error,
                           updated_at = now()
                       WHERE id = :id"""
                ),
                {"id": account_id, "error": error},
            )
        if sync_log_id is not None:
            await db.execute(
                text(
                    """UPDATE email_sync_log
                       SET status = 'error', completed_at = now(),
                           error_message = :error
                       WHERE id = :log_id"""
                ),
                {"log_id": sync_log_id, "error": error},
            )
        # Keep the rotated tokens. Microsoft revokes the old refresh
        # token on use, so losing the new one forces a reconnect.
        if creds_blob is not None:
            await db.execute(_WRITE_CREDENTIALS,
                             {"id": account_id, "creds": creds_blob})


def open_provider(row: Any) -> tuple[Any, Any]:
    """The provider of one account row, and the store that opened its sign-in.

    The one place of this package that opens ``credentials_encrypted``. It is
    sealed with the master key of the deployment, so ``decrypt`` takes no
    organization. The caller read *row* inside ``tenant_session``, under RLS."""
    from acb_llm.key_store import get_key_store

    store = get_key_store()
    creds = json.loads(store.decrypt(row.credentials_encrypted))
    return build_provider(row.provider, creds), store


async def _sync_cycle(
    account_id: str, *, organization_id: str | None = None,
    deep: bool | None = None, since: datetime | None = None,
    reset_cursor: bool = False, from_loop: bool = False,
) -> dict[str, Any]:
    """Run a full sync cycle for a single account.  Returns sync summary.

    Call ``_sync_account``, never this, so one cycle runs for each mailbox at
    a time (EM-T4f part 2).

    ``reset_cursor`` replaces ``last_history_id`` when the import of phase (b)
    read everything (``_reset_cursor_after_import``), but not after a long
    pause (``_apply_resync``). A cycle with no import resets nothing. It runs
    under the mailbox lock.

    This is the same logic as POST /email/sync but usable from background tasks.

    ``organization_id`` or the bound tenant (``current_tenant()``) names the
    organization. With neither, it raises ``TenantUnbound`` before any write.
    The work runs in phases, and each phase is its own ``tenant_session(org)``
    with no ``commit()`` (EM-T1b-1 item 6):

    (a) read the account, set ``syncing``, write the ``email_sync_log`` row.
        A loop cycle first resumes an import that the storage limit stopped,
        when the meter is under the limit again (EM-T6f,
        ``_resume_at_storage_limit``);
    (b) authenticate and fetch from the provider with NO session open — a
        rotated token is persisted in a short session between the two calls.
        The first import, or the deep sync of a member act, runs here in
        batches (``_import_in_batches``, EM-T6b): it fetches each batch with
        NO session open, and one block writes the batch and its progress.
        With no cursor, the provider seeds one BEFORE the import
        (``_seed_before_import``, EM-G4b E-B3).
        The recurring sweep then fetches with NO session open;
    (c) drop each message below the floor that is not stored yet
        (``_drop_below_floor``), persist the messages, then the reconcile;
    (d) the credentials, account and sync-log rows, and the storage meter
        (``storage.measure_stored_bytes``, WS-17 EM-T6c item 4);
    (e) the body backfill (``_backfill_bodies``): read the empty-body
        candidates, fetch each body with NO session open, and write the
        bodies in a second block. A 401 on a body fetch refreshes the token
        AFTER phase (d) wrote the credentials. So a short block after this
        phase writes them again, only when they changed since phase (d)
        (EM-T4c);
    (f) the embeddings (``_embed_messages``): read the pending messages,
        call the model with NO session open, and write the vectors in a
        second block. It makes no provider call.

    At or over the storage limit, phases (e) and (f) do not run, so they make
    no provider call and no model call (owner answer Q3). The recurring sweep
    and phase (c) still write new mail at any meter value (owner answer Q2).
    An import that the limit stopped returns ``limit: true`` in its result.

    The error path writes in a new ``tenant_session(org)``. When a refresh
    during the sync changed the credentials, it writes them in that block too
    (EM-T4c), so a later failure cannot lose a rotated refresh token. The
    write after phase (e) never reaches the error path: it tries a failed
    write once more in a new block, logs the result, and the sync keeps its
    success.

    ``deep=None`` runs the first import while ``initial_sync_done`` is false.
    ``deep=True`` forces the deep sync of a member act, which writes no
    progress. ``since`` is the explicit floor of a member act
    (Process past emails, Clean older mail). Every sync passes a floor to the
    provider, deep or shallow (WS-17 EM-T6a, ``import_window.sync_floor``).
    With no ``since``, the floor is ``import_since``, the range that the member
    chose. ``window_policy.window_max_days(row)`` bounds every floor: 180
    days, or the chosen window of the mailbox (D-EM-54, WS-17 HIST-1). Those
    days count from now. For a first import and a history run they count from
    the day of the choice (EM-T6g part A, ``import_window.choice_anchor``).
    """
    org = organization_id or current_tenant()
    if not org:
        raise TenantUnbound(
            f"_sync_account({account_id}) has no organization — pass "
            "organization_id or bind a tenant (EM-T1b-1)"
        )

    sync_log_id: Any = None
    # The error path reads these two, to keep the credentials that a refresh
    # during the sync rotated (EM-T4c).
    provider: Any = None
    store: Any = None
    # The error path reads these three, to tell a delay from a failure
    # (EM-G4b-f3).
    imported = 0
    import_error: str | None = None
    skip_stats: dict[str, int] = {}
    _skip_stats.set(skip_stats)
    import_stop: str | None = None
    try:
        # ── (a) the account row, the 'syncing' status and the log row ──────
        async with tenant_session(org) as db:
            row = (await db.execute(_ACCOUNT_ROW, {"id": account_id})).fetchone()
            if not row:
                # ``gone`` tells the loop to stop (EM-T4f part 2).
                return dict(ACCOUNT_GONE)

            # EM-T6f: a loop cycle resumes an import that the storage limit
            # stopped, once the meter is under the limit. The write runs here,
            # under the mailbox lock, and the row is read again, so this cycle
            # runs the import as a first import that goes on.
            if (from_loop and deep is None
                    and await _resume_at_storage_limit(db, account_id, row)):
                row = (await db.execute(
                    _ACCOUNT_ROW, {"id": account_id})).fetchone()
                if not row:
                    return dict(ACCOUNT_GONE)

            # The resync (EM-T4f fix round 2): the cursor reset runs after the
            # import, under the mailbox lock. So a tick that ran before it
            # cannot write the old cursor back.
            history_id = row.last_history_id
            resets = _apply_resync(row, reset_cursor=reset_cursor)

            await db.execute(
                text(
                    """UPDATE email_accounts
                       SET sync_status = 'syncing', updated_at = now()
                       WHERE id = :id"""
                ),
                {"id": account_id},
            )
            sync_log = (await db.execute(
                text(
                    """INSERT INTO email_sync_log (account_id, started_at, status)
                       VALUES (:id, now(), 'running')
                       RETURNING id, started_at"""
                ),
                {"id": account_id},
            )).fetchone()
            sync_log_id = sync_log.id
            # The start of this read, by the clock of the database, before any
            # fetch. The label learner compares it with the end of a label
            # push of the member (task 6501).
            read_from = getattr(sync_log, "started_at", None)
            read_clock = time.monotonic()

        provider_name = row.provider

        # ── (b) the provider, with no session open ──────────────────────────
        # An unknown provider raises ValueError, surfaced as a sync failure
        # by the outer handler.
        provider, store = open_provider(row)
        # A cycle runs in the background, so it paces its Gmail calls. The
        # call of a member builds no cycle, so it never waits (EM-G4b-f3).
        provider.quota_mailbox = _lock_key(account_id)

        if not await provider.authenticate():
            raise RuntimeError(SIGN_IN_FAILED_ERROR)

        # Persist a rotated refresh token IMMEDIATELY after auth — Microsoft
        # rotates it on refresh, and if a later sync step fails before the
        # end-of-sync persist, the new token would be lost and the account
        # would need a manual reconnect.
        if provider.credentials_dirty():
            async with tenant_session(org) as db:
                await db.execute(
                    text(
                        """UPDATE email_accounts
                           SET credentials_encrypted = :creds, updated_at = now()
                           WHERE id = :id"""
                    ),
                    {
                        "id": account_id,
                        "creds": store.encrypt(
                            json.dumps(provider.export_credentials())
                        ),
                    },
                )

        # The floor binds EVERY sync, deep or shallow (EM-T6a items 3 and 4).
        # An explicit ``since`` is a member act. Without one, the range that
        # the member chose binds. ``window_policy`` is the one owner of
        # ``max_days``, so a member act never reaches past the window of its
        # mailbox (WS-17 HIST-1, §14.4.5 item 1). A mailbox with no chosen
        # window keeps 180 days. The IMAP import reads the same value.
        max_days = window_policy.window_max_days(row)
        provider.window_max_days = max_days
        # After a Hard resync, no provider skips a folder or a mail (EM-T6h).
        provider.import_waits_for_all = _waits_for_folders(row)
        # Outlook only (task 6952): a folder that never answers does not stop
        # the import for good.
        provider.take_short_folder_list = (
            not _waits_for_folders(row)
            and _folder_list_misses.get(_lock_key(account_id), 0)
            >= CATCH_UP_MAX_MISSES)
        floor = import_window.sync_floor(
            since=since, import_since=getattr(row, "import_since", None),
            max_days=max_days)

        # The first import, or the deep sync of a member act, runs in batches
        # newest first, and only the first import writes progress (EM-T6b
        # items 4 to 8). A caller forces a deep sync with ``deep=True``.
        first_import = deep is None and not getattr(row, "initial_sync_done", False)
        # The history run of an extend (WS-17 HIST-2): a cycle with no
        # member act, after the first import, while the phase is
        # ``history``. With ``EMAIL_HISTORY_EXTEND`` off, no cycle runs one.
        history_run = _runs_history(row, deep=deep, first_import=first_import)
        # The days of an import that is not finished count from the day of the
        # choice, so a pause loses no month (EM-T6g part A). The IMAP import
        # clamps again with the same anchor. ``floor`` above still rolls, for
        # the sweep and for a member act.
        anchor = (import_window.choice_anchor(row)
                  if since is None and (first_import or history_run) else None)
        provider.import_anchor = anchor
        import_floor = import_window.sync_floor(
            since=since, import_since=getattr(row, "import_since", None),
            max_days=max_days, anchor=anchor)
        # The recurring sweep stays above the old start of an extend. Only
        # the history run and a deep sync read below it (§14.4.5b). After a
        # pause longer than the window, it goes back to the last good sync
        # (EM-T6i, D-EM-86). The provider and the backstop take this value.
        # The range of a member act binds its import only. The end of the
        # sweep moves the watermark, so a sweep that stops at that range
        # loses the mail of a pause that is longer. A range that goes further
        # back than a normal cycle still counts.
        rolled = import_window.sync_floor(
            since=None, import_since=None, max_days=max_days)
        swept = import_window.sweep_floor(
            min(floor, import_window.sync_floor(
                since=None, import_since=getattr(row, "import_since", None),
                max_days=max_days)),
            getattr(row, "history_before", None), rolled=rolled,
            watermark=_catch_up_watermark(row),
            import_since=getattr(row, "import_since", None))
        stopped_at_limit = False
        if first_import or deep or history_run:
            # With no cursor, the seed comes BEFORE the import, so the sweep
            # below reads each change made during the import (EM-G4b E-B3).
            # The history run (HIST-2) has a cursor, so its seed is a no-op.
            # A Resync takes its seed here too, but it stores it only after
            # the import (task 6952). A failed seed keeps the stored cursor.
            history_id, resets, fresh = await _seed_for_import(
                org, account_id, provider, history_id, resets=resets)
            # A failed import does not raise. Phase (d) records its error,
            # and the next cycle resumes it (fix round 2). The storage limit
            # stops it after a batch (EM-T6c item 5). A history run reads one
            # share, and the sweep of new mail runs after it.
            imported, import_error, stopped_at_limit, import_stop = (
                await _import_in_batches(
                    org, account_id, provider, row, floor=import_floor,
                    progress=first_import, history=history_run))
            history_id = await _reset_cursor_after_import(
                org, account_id, provider, history_id, fresh, resets=resets,
                complete=(import_error is None and import_stop is None
                          and not stopped_at_limit))

        # The recurring sweep runs in every call, after an import too, and
        # after a failed import, so new mail always syncs (owner answer Q2,
        # spec §10.2). It reads past its newest pages back to the catch-up
        # watermark after a pause (EM-T6b item 9, D-EM-13). When a page fails
        # short of the watermark, the sweep keeps what it read and sets
        # ``catch_up_incomplete``. Phase (d) then writes that mail and keeps
        # ``last_synced_at``, so the next cycle reads the pause again.
        # ``delta_shadow`` adds the Graph delta of a listed Outlook mailbox
        # after the sweep (EM-T4d). The sweep stays the one writer, and the
        # delta runs inside this one call, with no session open. Only a loop
        # cycle runs it: a first import, a deep sync and a member's "Sync
        # now" run none (review round 1 F6, EM-T4d-f3).
        delta_shadow = _runs_delta_shadow(provider_name, account_id, row,
                                          deep=deep, from_loop=from_loop)
        read_from = _start_of_read(read_from, read_clock)
        sync_result = await provider.sync_messages(
            history_id=history_id,
            max_results=100,
            deep=False,
            since=swept,
            catch_up=_catch_up_watermark(row),
            delta_shadow=delta_shadow,
        )
        _log_delta_shadow(account_id, sync_result)
        import_error, resume_soon = _early_stop(
            account_id, sync_result, history_id, imported=imported,
            import_error=import_error, import_stop=import_stop)
        # A cycle that resumes after a minute does not count, so the count
        # needs the back-off of six real cycles.
        _count_missing_folders(
            account_id, sync_result, counts=from_loop and not resume_soon)
        # Fix rounds 3 and 4: whether phase (d) keeps the watermark, the note
        # of a short catch-up, and whether the loop backs off. Only a loop
        # cycle counts toward the abandon (``_watermark_outcome``).
        catch_up = _watermark_outcome(
            account_id, sync_result, row, import_error, from_loop=from_loop,
            import_open=import_stop is not None)
        # The cursor of phase (d). After a stale Gmail cursor, an abandoned
        # catch-up writes the fresh seed (EM-G4b E-B1). A failed reseed
        # backs the loop off (review round 1 F6).
        cursor, catch_up = _next_cursor(account_id, sync_result, catch_up)

        # Capture pre-upsert categories so the post-sync learner can detect
        # label changes the USER made in their mail client — the upsert
        # overwrites categories on a categories-authoritative provider
        # (Outlook), destroying the "before". The learner and the reconcile
        # stay on the recurring sweep. An import batch runs neither, because
        # a backfill replays history and would mislearn (EM-T6b item 10).
        learn_labels = hooks.learn_label_changes is not None

        # ── (c) persist the messages ────────────────────────────────────────
        sweep_skips: list[str] = []
        async with tenant_session(org) as db:
            # The backstop of the floor, for a provider that ignores ``since``.
            # The reconcile below then reads the same list.
            sync_result.messages, label_changes, changed = await _write_messages(
                db, account_id, sync_result.messages, swept,
                learn_labels=learn_labels,
                reclaim=getattr(provider, "REKEYS_MESSAGE_IDS", False),
                mark_invites=mail_invites.wanted(org), skips=sweep_skips)
            await _hold_old_pause_mail(
                db, account_id, sync_result.messages, swept=swept, rolled=rolled)
        skip_stats["skipped"] = skip_stats.get("skipped", 0) + len(sweep_skips)
        persisted_count = imported + len(_storable(sync_result.messages))
        # Task 5595: the mail of a history share is not new mail (D-EM-74),
        # so it does not start the new-mail pipeline of the loop. That
        # pipeline ran after each share and took about ten sessions.
        changed_count = (0 if history_run else imported) + changed

        # Revive label-learning on the scheduler path (email item 2.1): the
        # gateway-registered hook learns FROM-classification patterns from
        # the manual label changes captured above. Best-effort — a learning
        # failure never fails the sync. The hook opens its own session.
        try:
            await _judge_label_moves(provider, label_changes)
            await run_label_learn_hook(
                hooks.learn_label_changes, account_id, label_changes,
                read_from)
        except Exception as exc:  # noqa: BLE001
            logger.warning("sync.label_learn_failed account=%s err=%s",
                           account_id, str(exc)[:160])

        # Reconcile provider-side deletions on a full snapshot (Outlook):
        # trash local messages that vanished from the mailbox entirely. Its
        # own phase, so a failure rolls back only the reconcile.
        try:
            async with tenant_session(org) as db:
                removed = await reconcile_full_snapshot(db, account_id, sync_result)
            if removed:
                logger.info("sync.reconciled_deletions account=%s removed=%d",
                            account_id, removed)
        except Exception as exc:  # noqa: BLE001
            logger.warning("sync.reconcile_failed account=%s err=%s",
                           account_id, str(exc)[:160])

        # ── (d) the credentials, account and log rows ───────────────────────
        # Persist refreshed OAuth tokens if the provider rotated them, so the
        # next sync cycle doesn't reuse a stale (and soon-invalid) token.
        # ``written`` is what this phase writes, so the write after phase (e)
        # can tell a later refresh from this one (EM-T4c).
        written = _credentials_json(provider)
        async with tenant_session(org) as db:
            if written is not None:
                await db.execute(_WRITE_CREDENTIALS,
                                 {"id": account_id,
                                  "creds": store.encrypt(written)})

            # Update account sync state. The end of the first import writes
            # ``initial_sync_done``, and a deep sync of a member act never
            # does (EM-T6b items 6 and 8). A failed import records its error
            # here, after the new mail landed. A catch-up that stopped short
            # keeps ``last_synced_at`` and writes its note (fix rounds 2, 3).
            await db.execute(
                text(
                    """UPDATE email_accounts
                       SET sync_status = 'idle',
                           last_synced_at = CASE
                               WHEN CAST(:keep_watermark AS boolean)
                               THEN last_synced_at ELSE now() END,
                           last_history_id = COALESCE(
                               :history_id, last_history_id),
                           sync_error = CAST(:sync_note AS text),
                           updated_at = now()
                       WHERE id = :id"""
                ),
                {"id": account_id, "history_id": cursor,
                 "keep_watermark": catch_up.keep_watermark,
                 "sync_note": catch_up.note},
            )

            # Mark sync log success. A cycle with the delta in shadow writes
            # NULL, as ``off`` does for Outlook. Its cursor is 3 to 17 KB,
            # and a row for each poll would keep a copy that nothing reads.
            # ``last_history_id`` above keeps the cursor (EM-T4d review
            # round 1 F5).
            await db.execute(
                text(
                    """UPDATE email_sync_log
                       SET status = 'success', completed_at = now(),
                           messages_synced = :synced, messages_skipped = :skipped,
                           provider_history_id = :history_id
                       WHERE id = :log_id"""
                ),
                {
                    "log_id": sync_log_id,
                    "synced": persisted_count,
                    "skipped": skip_stats.get("skipped", 0),
                    "history_id": None if delta_shadow else _log_cursor(cursor),
                },
            )
            # A failed import records its error after the new mail landed.
            await _record_import_error(db, account_id, sync_log_id, import_error)
            # The meter, after the new mail of this cycle (EM-T6c item 4).
            stored = await storage.measure_stored_bytes(db, account_id)

        # The calendar invites of new mail (CE-16b). A failure never fails the
        # sync. It runs before (e), which writes a token that a read rotated.
        try:
            await mail_invites.run_pending_invites(org, account_id, provider)
        except Exception as exc:
            logger.warning("sync.invites_failed account=%s error=%s",
                           account_id, type(exc).__name__)

        # ── (e) and (f), which stop at the storage limit (Q3) ───────────────
        await _backfill_and_embed(org, account_id, provider, store, written,
                                  stored=stored)

        logger.info(
            "sync.account_done account_id=%s provider=%s synced=%s",
            account_id, provider_name, persisted_count,
        )
        return _cycle_result(persisted_count, cursor,
                             import_error, catch_up, limit=stopped_at_limit,
                             changed=changed_count, resume_soon=resume_soon,
                             skipped=skip_stats.get("skipped", 0))

    except Exception as exc:
        logger.warning(
            "sync.account_failed account_id=%s error=%s",
            account_id, str(exc),
        )

        # A rate limit only delays the mailbox (EM-G4b-f3). The log row below
        # keeps the error, and the account shows none.
        soft = _raised_limit_is_soft(
            account_id, exc, deep=deep, imported=imported,
            import_error=import_error, import_stop=import_stop)

        # A refresh during the sync may have rotated the tokens (EM-T4c).
        # Encrypt them BEFORE the block opens, so a failure here cannot roll
        # back the error status below.
        creds_blob = _dirty_credentials(provider, store)

        # Mark account as error, in a NEW session: the phase that failed has
        # already rolled back.
        with suppress(Exception):
            await _record_cycle_failure(
                org, account_id, sync_log_id, str(exc),
                soft=soft, creds_blob=creds_blob)

        if soft:
            return {"synced": imported, "resume_soon": True}
        return {"error": str(exc)}


# -- Per-account sync loop ----------------------------------------------------


#: The longest a loop goes without the new-mail pipeline while mail is
#: listed. A capped sweep and a failed rules run still get their next pass.
PIPELINE_IDLE_SECS = 1800


def _pipeline_due(result: Any, last_run: float | None) -> bool:
    """Whether a loop cycle runs the ``on_new_mail`` pipeline.

    A cycle runs it when it really wrote a row (``changed``). A cycle that
    only re-listed current mail runs it when the last run is older than
    ``PIPELINE_IDLE_SECS``, or never happened. Before this, every cycle that
    listed any mail ran it, so a quiet mailbox ran the rules, the sweep and
    the sender pass every five minutes. A result with no ``changed`` key
    (an older shape) falls back to ``synced``, as before."""
    if not isinstance(result, dict) or not result.get("synced", 0):
        return False
    if "changed" not in result or result.get("changed"):
        return True
    return last_run is None or time.monotonic() - last_run >= PIPELINE_IDLE_SECS


def _forget_this_loop(account_id: str) -> None:
    """Drop the entry of *account_id* only when it is the calling task.

    No ``await`` and no ``_scheduler_lock``: ``remove_account_sync`` holds that
    lock while it waits for this task, so taking it here could hang both.
    """
    if _scheduler_tasks.get(account_id) is asyncio.current_task():
        _scheduler_tasks.pop(account_id, None)


async def _run_insights_hook(hooks: Any, account_id: str) -> None:
    """The Insights hook of one cycle. A failure never stops the cycle. The
    log carries the error type only, never mail text."""
    try:
        await run_hook(hooks.extract_insights, account_id)
    except Exception as exc:
        logger.warning(
            "sync.extract_insights_failed account_id=%s error_type=%s",
            account_id, type(exc).__name__,
        )


async def _run_attachment_text_hook(hooks: Any, account_id: str) -> None:
    """The file text hook of one cycle (WS-MIQ MIQ-2). A failure never stops
    the cycle. The log carries the error type only, never mail text."""
    try:
        await run_hook(hooks.store_attachment_texts, account_id)
    except Exception as exc:
        logger.warning(
            "sync.attachment_texts_failed account_id=%s error_type=%s",
            account_id, type(exc).__name__,
        )


async def _wait_for_next_cycle(
    hooks: Any, account_id: str, interval_secs: int, *, backoff_secs: int,
    resume_soon: bool,
) -> None:
    """Sleep until the next cycle of the loop.

    Task 6040: after a healthy cycle with no import to go on with, the old-mail
    hook runs first. Its time comes off the sleep, so the next sync is not late.
    A failure of it never stops the loop, and the log carries the error type
    only."""
    if resume_soon:
        await asyncio.sleep(min(SYNC_RESUME_SECS, interval_secs))
        return
    if backoff_secs or hooks.fill_old_mail is None:
        await asyncio.sleep(backoff_secs or interval_secs)
        return
    started = time.monotonic()
    try:
        await run_hook(hooks.fill_old_mail, account_id)
    except Exception as exc:
        logger.warning("sync.old_mail_failed account_id=%s error_type=%s",
                       account_id, type(exc).__name__)
    await asyncio.sleep(max(0, interval_secs - int(time.monotonic() - started)))


async def _account_sync_loop(
    account_id: str, interval_secs: int, *, organization_id: str,
) -> None:
    """Run sync in a loop for a single account forever.

    ⚠️ It binds ``organization_id`` at the top and releases it in ``finally``.
    The binding REPLACES any tenant that the task inherited from a request
    (H4 forbids a forever-loop on a request context). Every hook below then
    runs bound, so ``_ensure_subscription`` can create the Graph push
    subscription again (§10.4.1 risk R-3).

    Task 4211. Before each sync, ``_wait_out_sign_in`` reads the sign-in
    wait from the database, and sleeps while it runs. The
    manual sync of a member never comes through here, so it never waits.

    EM-T4f part 2. A tick skips when another sync holds the mailbox
    (``if_busy="skip"``): the skip is a success with nothing synced, so it
    adds no backoff. When the account row is gone, the loop stops. It removes
    its entry from ``_scheduler_tasks`` only while that entry is this task,
    so it never drops a loop that ``refresh_account_sync`` started after it.
    """
    token = bind_tenant(organization_id)
    try:
        # LOG-2: the loop can hold the member of the request that started it.
        bind_actor("system:email", via="")
        logger.info(
            "sync.loop_started account_id=%s interval=%s",
            account_id, interval_secs,
        )
        backoff_secs = 0  # 0 = healthy, sleep the normal interval; >0 = failing
        last_pipeline_at: float | None = None  # monotonic; None = never ran
        while True:
            sync_failed = False
            resume_soon = False
            try:
                # Task 4211: a mailbox whose sign-in failed waits on the
                # ladder (1 h, 6 h, 24 h) before the sync. It runs inside
                # the try, so an error of the wait cannot end this task.
                await _wait_out_sign_in(
                    account_id, organization_id, interval_secs)
                result = await _sync_account(
                    account_id, organization_id=organization_id,
                    if_busy="skip", from_loop=True)
                if isinstance(result, dict) and result.get("gone"):
                    _forget_this_loop(account_id)
                    logger.info("sync.loop_row_gone account_id=%s", account_id)
                    return
                # _sync_account returns {"error": ...} on a handled failure
                # (auth, provider) rather than raising, so a bad sync is a dict
                # with an "error" key — not an exception. Treat both as failure
                # for backoff.
                # A short catch-up is a soft failure: it backs off too (fix
                # round 3), and its new mail still goes through the pipeline.
                # An abandoned catch-up is not, so it polls at the interval
                # (fix round 4).
                # A cycle that stopped early and can go on is no failure, so
                # it comes back soon (EM-G4b-f3).
                resume_soon = isinstance(result, dict) and bool(
                    result.get("resume_soon"))
                sync_failed = not resume_soon and (
                    not isinstance(result, dict) or "error" in result
                    or bool(result.get("catch_up_incomplete")))
                new_mail = _pipeline_due(result, last_pipeline_at)
                # Process new mail through the shared pipeline — auto-run
                # rules, categorize senders, classify threads (Reply Zero),
                # auto-archive. The gateway registers this hook; it isolates
                # each step's failures internally. The SAME pipeline is
                # enqueued by the manual-sync route and the webhook (H1) so
                # mail is processed identically however it arrived.
                ran_new_mail = False
                if new_mail:
                    last_pipeline_at = time.monotonic()
                    try:
                        registered = hooks.on_new_mail is not None
                        await run_hook(hooks.on_new_mail, account_id)
                        ran_new_mail = registered
                    except Exception as exc:  # noqa: BLE001
                        logger.warning(
                            "sync.process_new_mail_failed account_id=%s error=%s",
                            account_id, str(exc),
                        )
                # Reply Zero classification runs EVERY cycle, not only when
                # new mail landed. It works a backlog — threads older than the
                # rules, or ones a capped earlier cycle didn't reach — so
                # gating it on new mail left a quiet mailbox permanently
                # behind. Measured on a live account: 295 of 3,487 threads had
                # a status. Cheap when idle: the selection query returns no
                # rows and the hook does nothing.
                #
                # WS-17 EM-T16 PR-A (D-EM-62): with the flag on, a cycle in
                # which `on_new_mail` was registered and did not raise skips
                # this hook. `process_new_mail` already ran the classify, so
                # the cycle runs it once. A cycle with no new mail, or with a
                # failed or missing `on_new_mail`, still runs it here.
                if not (ran_new_mail and triage_once_per_cycle()):
                    try:
                        await run_hook(hooks.classify_threads, account_id)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning(
                            "sync.classify_threads_failed account_id=%s error=%s",
                            account_id, str(exc),
                        )
                # WS-17 EM-T14b-2: the Insights job, every cycle. Its gate
                # (EMAIL_INSIGHTS) runs before any session opens.
                await _run_insights_hook(hooks, account_id)
                # WS-MIQ MIQ-2: queue the file text of new mail. Its gate
                # (EMAIL_ATTACHMENT_TEXT_ORGS and JOB_QUEUE) runs before any
                # session opens.
                await _run_attachment_text_hook(hooks, account_id)
                # Send a scheduled digest if one is due (opt-in per account).
                try:
                    await run_hook(hooks.send_digest, account_id)
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "sync.digest_check_failed account_id=%s error=%s",
                        account_id, str(exc),
                    )
                # Label / nudge threads waiting too long for a reply (opt-in).
                try:
                    await run_hook(hooks.send_follow_up_reminders, account_id)
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "sync.follow_up_check_failed account_id=%s error=%s",
                        account_id, str(exc),
                    )
                # Ensure a Graph push subscription exists / is renewed so new
                # mail is processed in near real time (polling stays as a
                # fallback).
                try:
                    await run_hook(hooks.ensure_subscription, account_id)
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "sync.subscription_check_failed account_id=%s error=%s",
                        account_id, str(exc),
                    )
            except Exception as exc:
                sync_failed = True
                logger.warning(
                    "sync.loop_iteration_failed account_id=%s error=%s",
                    account_id, str(exc),
                )

            # Re-read interval in case it was changed via PATCH
            try:
                current_interval = await _get_account_sync_interval(
                    account_id, organization_id)
                if current_interval:
                    interval_secs = current_interval
            except Exception:
                pass

            # Exponential backoff on failure (double each time, capped ~1h);
            # reset to the normal interval the moment a sync succeeds. Stops a
            # revoked account from being hammered every interval forever.
            backoff_secs = _next_backoff(
                backoff_secs, interval_secs, failed=sync_failed)
            if backoff_secs:
                logger.info("sync.backoff account_id=%s next_in=%s",
                            account_id, backoff_secs)
            await _wait_for_next_cycle(
                hooks, account_id, interval_secs, backoff_secs=backoff_secs,
                resume_soon=resume_soon)
    finally:
        release_tenant(token)


async def _get_account_sync_interval(
    account_id: str, organization_id: str,
) -> int | None:
    """Read the current sync_interval_secs for an account, in its tenant."""
    async with tenant_session(organization_id) as db:
        row = (await db.execute(
            text("SELECT sync_interval_secs FROM email_accounts WHERE id = :id"),
            {"id": account_id},
        )).fetchone()
    return row.sync_interval_secs if row else None


# -- Scheduler lifecycle ------------------------------------------------------


async def start_background_sync() -> dict[str, int]:
    """Start background sync for all enabled email accounts.

    Called from the gateway lifespan on startup.  Returns {account_id: interval_secs}
    for all launched sync loops.

    WS-29 launch-defang kill-switch. The gate lives HERE, inside the start
    function — never as an ``if`` at the gateway call site, so the flag has
    exactly one reader (two places that both have to agree about what the flag
    means is how a loop ends up running with the flag off). Default ON;
    ``EMAIL_SYNC_ENABLED`` false stops the loop cleanly, returns an empty dict
    and opens no session.

    The sweep binds per organization (EM-T1b-1 item 2). One unbound read lists
    the RLS-EXEMPT ``organization`` table. For each organization, one
    ``tenant_session(org)`` closes the orphaned syncs and lists the accounts
    with ``sync_enabled``. Each loop starts with its own organization.

    ⚠️ Every per-org statement ALSO filters on ``organization_id = :org``.
    Under FORCE RLS the filter is redundant (defence in depth). On a catalog
    without RLS, each per-org read would otherwise see every row, and an
    account could bind an organization that does not own it. The filter makes
    the binding correct on every catalog. A failure in one organization is
    logged as ``email.sync_sweep_org_failed`` and the sweep goes on.
    """
    global _scheduler_running

    if os.getenv("EMAIL_SYNC_ENABLED", "").strip().lower() in {
        "0", "false", "no", "off",
    }:
        logger.info("sync.email_sync_disabled")
        return {}

    async with _scheduler_lock:
        if _scheduler_running:
            logger.info("sync.scheduler_already_running")
            return {}

        accounts: list[tuple[str, int | None, str]] = []
        for org in await _list_organizations():
            try:
                org_accounts = await _sweep_one_org(org)
            except Exception as exc:
                # One organization's failure must not stop the others.
                logger.warning(
                    "email.sync_sweep_org_failed org=%s error=%s",
                    org, str(exc)[:200],
                )
                continue
            for account_id, interval in org_accounts:
                accounts.append((account_id, interval, org))

        launched: dict[str, int] = {}
        for account_id, interval, org in accounts:
            interval = interval or 300
            task = asyncio.create_task(
                _account_sync_loop(account_id, interval, organization_id=org))
            _scheduler_tasks[account_id] = task
            launched[account_id] = interval

        _scheduler_running = True
        logger.info("sync.scheduler_started accounts=%s", len(launched))
        return launched


async def stop_background_sync() -> None:
    """Stop all background sync tasks gracefully.

    Called from the gateway lifespan on shutdown.
    """
    global _scheduler_running

    async with _scheduler_lock:
        _scheduler_running = False
        tasks = list(_scheduler_tasks.values())
        _scheduler_tasks.clear()

        for task in tasks:
            task.cancel()

        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

        logger.info("sync.scheduler_stopped tasks_cancelled=%s", len(tasks))


async def refresh_account_sync(
    account_id: str, organization_id: str | None = None,
) -> None:
    """Start or restart the sync loop for a single account.

    Call this after creating a new account or toggling sync_enabled on, and
    AFTER the write has committed, so the interval read can see the row.

    ``organization_id`` is required. The OAuth callback passes the organization
    of the verified state, and the account routes pass the organization of the
    authenticated ``UserContext``. A missing organization raises
    ``TenantUnbound``. It is never defaulted.
    """
    if not organization_id:
        raise TenantUnbound(
            f"refresh_account_sync({account_id}) has no organization (EM-T1b-1)"
        )
    async with _scheduler_lock:
        # Cancel existing task if any
        existing = _scheduler_tasks.pop(account_id, None)
        if existing:
            existing.cancel()
            try:
                await existing
            except asyncio.CancelledError:
                pass

        # Read current config
        interval = await _get_account_sync_interval(account_id, organization_id)
        if interval is None:
            logger.warning(
                "sync.refresh_account_not_found account_id=%s", account_id
            )
            return

        task = asyncio.create_task(_account_sync_loop(
            account_id, interval, organization_id=organization_id))
        _scheduler_tasks[account_id] = task
        logger.info(
            "sync.loop_refreshed account_id=%s interval=%s",
            account_id, interval,
        )


async def remove_account_sync(account_id: str) -> None:
    """Stop the sync loop for a single account.

    Call this after deleting an account or toggling sync_enabled off.
    """
    # Not in ``_leave_sync_lock``: that runs after each cycle, and the quota
    # of Google spans cycles (EM-G4b-f3).
    key = _lock_key(account_id)
    _rate_limit_since.pop(key, None)
    forget_quota_mailbox(key)
    async with _scheduler_lock:
        task = _scheduler_tasks.pop(account_id, None)
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            logger.info("sync.loop_removed account_id=%s", account_id)


def get_scheduler_status() -> dict[str, Any]:
    """Return current scheduler state (for health checks / debug)."""
    return {
        "running": _scheduler_running,
        "accounts": list(_scheduler_tasks.keys()),
        "count": len(_scheduler_tasks),
    }
