"""Automation · Insights — the job that reads mail and writes facts.

WS-17 EM-T14b-2. Spec: ``project-docs/specs/email_app_master_plan.md``
§13.5 items 1 to 4, 8 and 10, §13.6 and §13.9.2. Decisions D-EM-37,
D-EM-41, D-EM-43 and D-EM-76 (owner 2026-12-08: ON by default, and the
job reads imported history too).

**The gate.** :func:`extract_insights` is the post-sync hook. It reads
:func:`job_ready` FIRST, and returns before it opens any session or reads the
mailbox owner. With ``EMAIL_INSIGHTS`` off, or the screen feature
``email.insights_screen`` not ``on``, nothing runs. The flag is the one dark
gate. The screen mode is checked here too, because a screen that does not
answer is a skip (D-EM-8), and the job must not count a try for each mail
while the screen is off.

**One batch** (:func:`run_batch`), in this order:

1. One read session. It reads the opt-in of the mailbox
   (``insights_store.opt_in_sql``), the owner for the screen
   (``engine._decide_member``), at most ``limit`` messages and their files.
   Each message has ``insights_at IS NULL`` and fewer than
   :data:`MAX_TRIES` tries. History is in (D-EM-76). A message waits for
   the rules for :data:`RULES_GRACE_MINUTES`, so its labels exist. After that
   it qualifies with or without a rules stamp, because the rules never stamp
   history or a mailbox with Auto-run off. Mail of the last
   :data:`RECENT_HOURS` hours goes first, newest first. The backlog follows,
   OLDEST first (§13.9.2 item 6, key squatting).
   ⚠️ **Two kinds of mail stay out of the batch, and unmarked** (WS-MIQ
   MIQ-9h, task 6692). A mail with no text and no HTML waits for it. After
   :data:`TEXT_WAIT_DAYS` days its file alone is enough (:data:`_TEXT_DONE`),
   and a mail with no file still waits. A mail that a free filter
   of §13.5 item 3 skips makes no model call and gets no mark. So when it
   leaves Junk, or loses its label, a later batch reads it.
2. A mail with no words and no file is marked read with no model call. A mail
   whose text never came, and whose files give no words, gets a try and no
   model call.
3. For each other message: fetch and parse up to
   ``insights_screen.FILE_LIMIT`` files, a PDF first and then by name
   (:func:`_file_order`), and ``drop_files_left_out`` of the log line counts the
   others. Each fetch has its own session, and a parse has none. Then the screen
   (stage 1), then one extraction for each file and the body (stage 2). Then the
   writes, in one transaction through ``write_facts``, the ONE writer of
   ``email_insights``:
   the files with real words, the body, and the files that OCR read.

**One mail, one transaction** (WS-MIQ MIQ-9l, ``mail_intelligence.md`` §5.1).
:func:`_write_mail` stores each fact of a mail and its mark together. So a
fault or a restart in the middle leaves the mail unread, and a later batch
reads it again. Each source has a savepoint. On the last try, a source that
fails loses its own facts only, and ``gave_up`` counts the mail.

**A file that comes late** (WS-MIQ MIQ-9i, ``mail_intelligence.md`` §5.1a). The
mark of a mail is the START of the batch read. A file row that is newer than it
(:data:`_LATE`) brings the mail back: one screen, then one extraction for each
late file, and never for the body. :data:`LATE_PLACES` places of a batch are for
such mail. The filters, the tries and the budget are the ones of new mail.

**A mail that waited** (WS-MIQ MIQ-9t, ``mail_intelligence.md`` §5.1a). A mail with
a running clock goes last, so a large backlog holds it back for weeks.
:data:`WAITED_PLACES` places of a batch are for new mail whose
:data:`BUSY_LIMIT_HOURS` hours are over. One read then ends most of these waits. A
fault that adds no try, such as a 403, ends none. So the mail then leaves its place
for :data:`FAULT_PAUSE_SECONDS` (:func:`_leave_place`).

**Another mail on the row** (WS-MIQ MIQ-9m, ``mail_intelligence.md`` §5.1). An
IMAP server that builds a folder again gives a UID to another mail. The sync
then puts that mail on the row of the old one, with no mark. So a write after a
model call asks if the row holds the mail that the batch read
(:data:`_SAME_READ`). When it does not, the job writes nothing, and a later
batch reads the new mail.

**A scan in doubt** (WS-MIQ MIQ-9k, ``mail_intelligence.md`` §5.1). OCR can read a
wrong digit. A scan that reads another amount or another number than the text of
its mail stays outside the totals, and the answer names it. :func:`_write_mail`
writes the text first, and then it asks ``insights_store.doubt_scans`` one time
for all the scans.

**A file that the reader could not finish** (WS-MIQ MIQ-9r, §5.1a, D-EM-81). A
stop of the reader makes the mail wait with no try, and the job reads the file
again after :data:`READER_PAUSE_SECONDS`. After :data:`BUSY_LIMIT_HOURS` hours,
:func:`_one_message` leaves out a file that stops again. It stores the facts of
the other sources, and the same commit closes the mail as ``gave_up``.

**The stored text of a file** (WS-MIQ MIQ-9f, ``mail_intelligence.md`` §5.1).
For an org on ``EMAIL_ATTACHMENT_TEXT_ORGS``, a file with a ``done`` row in
``email_attachment_texts`` costs no fetch and no parse. This is the only way
that a scan gives facts, because the job runs no OCR itself. With the flag off
the job sends no SQL to that table.

🔴 **No session is open during a model call or a parse.** The write session
opens after the last model call. It holds the lock of the mailbox, so a slow
call inside it would stop each other writer. A failed write never aborts the
work of another one, because it has its own savepoint (H-249).

**The budget (§13.6).** ``llm_cap.calls_today`` reads the one counter. At
100 % of ``EMAIL_LLM_DAILY_CALLS`` the job makes no call. At 50 % or more,
or when the count is unknown, it reads mail of the last 24 hours only. The
backfill script passes ``backlog=True``, ``daily_cap=False`` and a hard
``max_calls`` instead.

The log line ``email.insights.batch`` holds counts only, never mail text and
never an amount (§13.5 item 10).

Fence: ``tests/unit/test_email_insights_job.py`` (R8).
"""
from __future__ import annotations

import asyncio
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, NamedTuple

from acb_common import get_settings
from acb_common.email_attachment_text_flag import email_attachment_text_on
from email_ingestion.body_backfill import _html_to_text
from email_ingestion.persist import OTHER_MAIL_SQL
from gateway import decide_features
from gateway.db import current_tenant
from gateway.routes.email.automation import insights_screen
from gateway.routes.email.automation.identity import SELF_ADDRESSES_SQL
from gateway.routes.email.automation.insights_extract import (
    EXTRACT_SUFFIXES,
    VERSION,
    Source,
    body_source,
    build_prompt,
    check_answer,
    file_source,
)
from gateway.routes.email.automation.insights_store import (
    Money,
    Order,
    WriteResult,
    doubt_scans,
    insights_enabled,
    lock_mailbox,
    opt_in_sql,
    order_of,
    stored_orders,
    write_facts,
)
from gateway.routes.email.core import _log, _savepoint, _tenant_session
from sqlalchemy import text

__all__ = [
    "BATCH",
    "BUSY_LIMIT_HOURS",
    "DOMAINS",
    "LATE_PLACES",
    "MAX_TRIES",
    "TEXT_WAIT_DAYS",
    "UNREAD_CAP",
    "WAITED_PLACES",
    "BatchStats",
    "Pending",
    "Unread",
    "count_pending",
    "count_unread",
    "extract_insights",
    "job_ready",
    "more_files",
    "run_batch",
]

#: Messages in one batch (§13.5 item 2).
BATCH = 10
#: The places of a batch for the mail with a late file (MIQ-9i). Else a large
#: backlog of new mail keeps the late files out for days. A place that one kind
#: does not use goes to the other kind.
LATE_PLACES = 2
#: The places of a batch for a new mail whose clock is OVER (MIQ-9t). 0 turns them
#: off. ⚠️ Never for each mail with a clock: the job has no memory of the last read,
#: so the same mails would hold the places for a day, and pay for a screen each time.
WAITED_PLACES = 2
#: After this many failures the job marks a message read with no facts.
MAX_TRIES = 3
#: Mail of the last this many hours always goes first (§13.6).
RECENT_HOURS = 24
#: A message with no rules stamp waits this long for the rules (D-EM-76).
RULES_GRACE_MINUTES = 60
#: A mail with no text yet waits this long for it, from the day it was stored.
#: Then the job reads its files alone, or ``gave_up`` counts it (MIQ-9h). The
#: text fill reads 25 mails each 5 minutes, so 56,000 mails take about 8 days.
#: An engineering default (``mail_intelligence.md`` §5.1a).
TEXT_WAIT_DAYS = 14
#: The share of the daily calls under which the job reads the backlog.
BACKLOG_SHARE = 0.5
#: Finance first (D-EM-37).
DOMAINS: tuple[str, ...] = ("finance",)
#: The output cap of one extraction call: 10 facts of about 100 tokens.
EXTRACT_MAX_TOKENS = 1500
#: The labels that mark a message read with no model call (§13.5 item 3).
#: ``Receipt`` stays in, because a receipt is a finance fact.
SKIP_LABELS: tuple[str, ...] = (
    "Newsletter", "Marketing", "Notification", "Calendar", "Cold Email")
#: The files that the job reads: the extraction suffixes with no image,
#: because the job parses with no OCR (a short budget, as the drafter).
_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp"})
FILE_SUFFIXES = frozenset(EXTRACT_SUFFIXES - _IMAGE_SUFFIXES)


@dataclass
class BatchStats:
    """The counts of one batch, for the log line and the backfill script.
    Counts only, never mail text."""

    read: int = 0
    #: The part of ``read`` that a file made late (MIQ-9i).
    late: int = 0
    #: The part of ``read`` that is new and whose clock was over (MIQ-9t).
    waited: int = 0
    skipped: Counter[str] = field(default_factory=Counter)
    screen: Counter[str] = field(default_factory=Counter)
    calls: int = 0
    facts: int = 0
    kept: int = 0
    drops: Counter[str] = field(default_factory=Counter)
    failed: int = 0
    busy: int = 0
    #: The files whose text came from ``email_attachment_texts`` (MIQ-9f).
    stored_files: int = 0
    stopped: str | None = None
    #: Ids only, for the backfill script. Never in the log line.
    busy_ids: set[str] = field(default_factory=set)

    def fields(self) -> dict[str, Any]:
        return {
            "read": self.read, "late": self.late, "waited": self.waited,
            "calls": self.calls, "facts": self.facts,
            "kept": self.kept, "failed": self.failed, "busy": self.busy,
            "stored_files": self.stored_files, "stopped": self.stopped,
            **{f"skip_{k}": v for k, v in sorted(self.skipped.items())},
            **{f"screen_{k}": v for k, v in sorted(self.screen.items())},
            **{f"drop_{k}": v for k, v in sorted(self.drops.items())},
        }


class _BadAnswer(Exception):
    """Stage 2 gave an answer that does not parse. It counts a try."""


#: The reasons of ``decide_features.last_no_answer`` that made NO Router
#: call. The message keeps its tries, and the call is not counted.
_NO_CALL_REASONS = frozenset({"mode_off", "cooldown", "no_question", "cap", "disabled"})


#: The reasons of ``decide_features.last_no_answer`` that come from the org
#: or the Console, never from this mail: no credits, a refusal, the Router
#: down, a rate limit, no tier bound. The mail waits, and its busy clock does
#: not run (review of 105955bc65, P1: a week with no credits must not use up
#: the tries of each mail).
_PAUSE_REASONS = frozenset({
    "insufficient_credits", "forbidden", "unavailable", "tier_unknown",
    "HTTP 401", "HTTP 402", "HTTP 403", "HTTP 429"})


def _screen_outcome(reason: str | None) -> str:
    """What a screen with no decision means for the message.

    ``try``: a model answered, but with no decision or with an answer that
    does not parse (§13.5 item 8), or a caller bug. One more try.
    ``no_call``: no Router call happened. No try, and no call counted.
    ``wait``: the Router did not answer (a timeout, an outage, an HTTP
    refusal). No try, but the call stays counted, so ``max_calls`` stays a
    hard cap and the daily check sees it.
    ``pause``: the org or the Console refused or is down (no credits, a
    refusal, a rate limit, no tier). No try, and the busy clock does not run.
    ``budget``: the decide budget is spent. The batch stops.
    """
    if reason is None or reason == "request_invalid" or reason.startswith("unreadable"):
        return "try"
    if reason == "budget":
        return "budget"
    if reason in _NO_CALL_REASONS or reason.startswith("build_failed"):
        return "no_call"
    if reason in _PAUSE_REASONS or "Unavailable" in reason:
        return "pause"
    return "wait"


class _Busy(Exception):
    """The message waits for the next cycle and counts no try (§13.5 item 4).

    ``counted`` is False when no Router call and no provider call happened
    (a cool-down, the screen mode off). Only a counted wait adds to the busy
    clock of ``insights_busy_since``.

    ``had_turn`` is True when the provider was asked for a file of this mail, or when
    its screen was paid (MIQ-9t). A refusal of the screen, a cool-down and a reader
    with no free slot are no turn: they come before the work of the mail."""

    def __init__(self, counted: bool = True, *, had_turn: bool = False) -> None:
        super().__init__("busy")
        self.counted = counted
        self.had_turn = had_turn


class _ReaderStop(_Busy):
    """The reader did not finish a file (MIQ-9r). The file or the server can be
    the cause. The wait is counted, and it never costs a try."""


#: The HTTP statuses that pass with time: a refusal for credits (402, the
#: org buys more), a sign-in that expired (401, 403), a timeout (408, 425),
#: a rate limit (429) and each server error (5xx).
_TRANSIENT_STATUS = frozenset({401, 402, 403, 408, 425, 429})
#: Class names of errors that pass with time, matched by name so that this
#: module imports no provider library. ``SignIn`` covers the provider sign-in
#: errors (``ProviderSignInUnchecked`` holds a 5xx of the probe as text only).
_TRANSIENT_NAMES = ("Timeout", "Unavailable", "RefreshError", "Busy", "SignIn",
                    "TransportError", "ConnectError", "NetworkError")
#: The statuses and the class names that come from the mailbox or the org,
#: never from this mail: a sign-in (401, 403), no credits (402), a rate limit
#: (429), the Router down. Such a wait does not run the busy clock, so a
#: mailbox that stays disconnected, or an org with no credits, loses no try
#: (review of 105955bc65, P1).
_ORG_STATUS = frozenset({401, 402, 403, 429})
_ORG_NAMES = ("SignIn", "Unavailable", "RefreshError", "Busy")

#: The HTTP statuses that say a file is gone for good. 413 is a file or a
#: mail that is too large to read, and no later batch reads it (task 6029).
_GONE_STATUS = frozenset({404, 410, 413})


def _status_of(exc: BaseException) -> int | None:
    for attr in ("status", "status_code"):
        val = getattr(exc, attr, None)
        if isinstance(val, int):
            return val
    resp = getattr(exc, "response", None)
    val = getattr(resp, "status_code", None)
    return val if isinstance(val, int) else None


def _chain(exc: BaseException):
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        yield cur
        cur = cur.__cause__ or cur.__context__


def _transient(exc: BaseException) -> bool:
    """True when a stage 2 error passes with time: an outage, a timeout, a
    rate limit, no credits or a sign-in that expired. Each other error is the
    fault of the request or the mail, and costs a try (review of 6c2eee28e9,
    P1: a permanent error must leave the queue)."""
    for cur in _chain(exc):
        status = _status_of(cur)
        if status is not None:
            return status in _TRANSIENT_STATUS or status >= 500
        if isinstance(cur, (TimeoutError, ConnectionError)):
            return True
        name = type(cur).__name__
        if any(n in name for n in _TRANSIENT_NAMES):
            return True
    return False


def _org_wide(exc: BaseException) -> bool:
    """True when the error comes from the mailbox or the org (a sign-in, no
    credits, a rate limit, the Router down), not from this mail."""
    for cur in _chain(exc):
        status = _status_of(cur)
        if status is not None:
            return status in _ORG_STATUS
        name = type(cur).__name__
        if any(n in name for n in _ORG_NAMES):
            return True
    return False


#: The texts of ``ConsoleRouterUnavailable`` that come from the org or the
#: Console set-up. Each other text (a transport error, "HTTP 5xx") is a fault
#: of this one call.
_ROUTER_ORG_TEXTS = frozenset({"HTTP 401", "HTTP 402", "HTTP 403", "HTTP 429", "unwired"})


def _stage2_org_wide(exc: BaseException) -> bool:
    """:func:`_org_wide` for a stage 2 call. Stage 2 runs only after a screen
    that the Router answered, so the Router is up. A timeout or a 5xx then is
    a fault of this call, and runs the busy clock, even when the Router path
    names it ``ConsoleRouterUnavailable`` (review of a0d7719645, P1)."""
    for cur in _chain(exc):
        status = _status_of(cur)
        if status is not None:
            return status in _ORG_STATUS
        name = type(cur).__name__
        if name == "ConsoleRouterUnavailable":
            return str(cur) in _ROUTER_ORG_TEXTS
        if "SignIn" in name or "RefreshError" in name:
            return True
    return False


def _file_gone(exc: BaseException) -> bool:
    """True only when the provider says that the file is gone for good: a
    404 or a 410, or a "not found" answer (IMAP). Each other fetch error
    waits (review of b860c28001, P1-a: a sign-in probe with no answer must
    never lose the facts of a file)."""
    for cur in _chain(exc):
        status = _status_of(cur)
        if status is not None:
            return status in _GONE_STATUS
        if isinstance(cur, FileNotFoundError):
            return True
        if isinstance(cur, ValueError) and "not found" in str(cur).lower():
            return True
    return False


#: A message that waits longer than this gets one try, and its wait starts
#: again. So a wait that never ends leaves the queue after MAX_TRIES days.
#: The start of the wait is in the database (``insights_busy_since``,
#: migration 682), so a restart at a release slot does not reset it
#: (review of b860c28001, P1-b).
#: A file that the reader did not finish uses no try. It ends its wait here too
#: (:func:`_one_message`, MIQ-9r).
BUSY_LIMIT_HOURS = 24

#: The job reads a file that the reader did not finish again after this time
#: (MIQ-9r). A read takes a slot of the process for 22 seconds, and a cycle comes
#: every 5 minutes. So a retry with no pause makes a busy server slower.
READER_PAUSE_SECONDS = 60 * 60
#: The id of a file to the time of its last stop. A restart clears it, and that
#: costs one read of each file.
_reader_stops: dict[str, float] = {}
_MAX_READER_STOPS = 1_000


def _note_stop(file_id: str) -> None:
    _reader_stops.pop(file_id, None)  # The newest stop goes last.
    if len(_reader_stops) >= _MAX_READER_STOPS:
        del _reader_stops[next(iter(_reader_stops))]
    _reader_stops[file_id] = time.monotonic()


#: A waited mail whose turn ended in a fault that adds no try stays out of the read
#: of :data:`WAITED_PLACES` for this time (MIQ-9t). Else the same mails take the places
#: in each cycle, and a refusal of stage 2 costs a paid screen each time.
FAULT_PAUSE_SECONDS = 60 * 60
#: The mailbox and the id of such a mail, to the time of the fault. ⚠️ Each process has
#: its own, as with ``_reader_stops``. A restart clears it, and that costs one more round.
_waited_faults: dict[tuple[str, str], float] = {}
_MAX_WAITED_FAULTS = 1_000


def _leave_place(account_id: str, message_id: str) -> None:
    key = (account_id, message_id)
    _waited_faults.pop(key, None)  # The newest fault goes last.
    if len(_waited_faults) >= _MAX_WAITED_FAULTS:
        del _waited_faults[next(iter(_waited_faults))]
    _waited_faults[key] = time.monotonic()


def _left_places(account_id: str) -> set[str]:
    """The mails of the mailbox whose pause still runs."""
    now = time.monotonic()
    return {mid for (aid, mid), at in _waited_faults.items()
            if aid == account_id and now - at < FAULT_PAUSE_SECONDS}


class _OptedOut(Exception):
    """The member turned Insights off during the batch."""


def job_ready() -> bool:
    """True when the job may run: the flag of the bound organization is on,
    and the screen feature is ``on``. Reads settings only, never a session."""
    if not insights_enabled():
        return False
    return decide_features.mode_for(insights_screen.FEATURE) == "on"


async def extract_insights(account_id: str) -> BatchStats | None:
    """The post-sync hook (§13.5 item 1). The gate runs BEFORE
    ``as_mailbox_owner``, because ``mailbox_owner`` opens a session."""
    if not job_ready():
        return None
    from gateway.routes.email.scheduler_hooks import as_mailbox_owner

    return await as_mailbox_owner(run_batch)(account_id)


_OPT_IN_SQL = text(
    f"SELECT {opt_in_sql('s')} AS on_ "
    "FROM (SELECT CAST(:aid AS uuid) AS aid) a "
    "LEFT JOIN email_assistant_settings s ON s.account_id = a.aid")

_RECENT = f"COALESCE(em.received_at >= now() - interval '{RECENT_HOURS} hours', false)"

#: A file that the job reads: its name has a suffix of :data:`FILE_SUFFIXES`,
#: and it is no attached mail.
_READ_FILE = (
    "lower(substring(ea.filename from '\\.[^.]+$')) = ANY(CAST(:suffixes AS text[])) "
    "AND ea.mime_type <> 'message/rfc822'")

#: A file that takes the free skip of a newsletter away: each attachment, as
#: before. An inline file of an IMAP mail (the part ids ``i<n>``, task 6040)
#: was no file before, so a picture in a newsletter still costs no call, and
#: only one that the job reads counts.
_KEEPS_THE_READ = (
    "(ea.provider_part_id IS NULL OR ea.provider_part_id !~ '^i[0-9]+$' "
    f"OR ({_READ_FILE}))")

# The free filters run in SQL, so a skip costs no model call (§13.5 item 3).
# The order of the CASE gives one reason for each skip. The batch, the estimate
# of the backfill script and the count of a period use this ONE text.
# ⚠️ The two sender lists are read ONE time for a statement, because they name
# ``:aid`` and not ``em.account_id``. As an EXISTS for each mail, a batch on
# 56,000 mails took 12 s right after an import, before Postgres had statistics.
_SKIP_CASE = (
    "CASE "
    " WHEN LOWER(COALESCE(em.folder, '')) NOT IN ('inbox', 'archive') THEN 'folder' "
    f" WHEN LOWER(em.from_address->>'email') IN ({SELF_ADDRESSES_SQL}) THEN 'self' "
    " WHEN em.categories && CAST(:skip_labels AS text[]) THEN 'label' "
    " WHEN LOWER(em.from_address->>'email') IN ("
    "   SELECT LOWER(c.from_email) FROM email_cold_senders c "
    "   WHERE c.account_id = CAST(:aid AS uuid) AND c.status = 'AI_LABELED_COLD') THEN 'cold' "
    " WHEN LOWER(em.from_address->>'email') IN ("
    "   SELECT LOWER(n.email) FROM email_newsletters n "
    "   WHERE n.account_id = CAST(:aid AS uuid)) THEN 'newsletter' "
    " WHEN em.unsubscribe_link IS NOT NULL AND NOT EXISTS ("
    f"   SELECT 1 FROM email_attachments ea WHERE ea.message_id = em.id AND {_KEEPS_THE_READ}) "
    "   THEN 'unsubscribe' "
    "END")

# The rows that the job has not finished: not read yet, and under the tries.
# The one copy of this rule. The batch and the count of a period both use it.
_NOT_READ = (
    "em.account_id = CAST(:aid AS uuid) "
    "AND em.insights_at IS NULL AND em.insights_tries < :max_tries ")

# Past the grace time of the rules (D-EM-76).
_PAST_GRACE = (
    "AND (em.rules_processed_at IS NOT NULL "
    "     OR em.received_at < now() - make_interval(mins => :grace)) ")

# The mail has something to read: a text, or its HTML (MIQ-9h). '' and NULL say
# "not fetched". The text fill stores one space for a mail in which it found no
# words (``body_backfill.fetch_bodies``). ⚠️ One space is no proof that the mail
# is empty: a Gmail mail whose large body part could not be fetched gets it too.
# Gmail and IMAP store the HTML with the mail, and the rows of the files in the
# same transaction, so nothing else comes later.
_HAS_TEXT = "(COALESCE(em.body_text, '') <> '' OR COALESCE(em.body_html, '') <> '')"

# The wait for the text is over. ``synced_at`` is written on INSERT only, so a
# re-sync never starts the wait again.
_WAIT_OVER = (
    "(COALESCE(em.synced_at, '-infinity') "
    f"< now() - interval '{TEXT_WAIT_DAYS} days')")

_HAS_FILE = (
    "EXISTS (SELECT 1 FROM email_attachments ea "
    f"WHERE ea.message_id = em.id AND {_READ_FILE})")

# The batch may read the mail. After the wait, a file stands in for the text.
_TEXT_DONE = f"({_HAS_TEXT} OR ({_WAIT_OVER} AND {_HAS_FILE}))"

# After the wait there is still nothing to read. The batch leaves such a mail
# out and never marks it, so a text that comes later is read with no change in
# any writer. The count of a period gives it as ``gave_up``.
# ⚠️ Keep the wait out of _NOT_READ. Else the mail that waits leaves the count,
# and a total is too low with no word.
_NO_TEXT = f"({_WAIT_OVER} AND NOT {_HAS_TEXT} AND NOT {_HAS_FILE})"

# The rows that a batch may read now, before the free filters.
_PENDING = f"{_NOT_READ}{_PAST_GRACE}AND {_TEXT_DONE} "

# A file whose row came AFTER the job read its mail (MIQ-9i). ``insights_at`` is
# the start of that read, and an upsert keeps the ``created_at`` of a row.
# ⚠️ ``created_at`` is the start of the transaction that wrote the row. A row
# whose transaction starts before the read and commits after it is lost. No
# writer waits for a provider inside that transaction, so the gap is short.
_LATE_FILE = f"ea.message_id = em.id AND ea.created_at > em.insights_at AND {_READ_FILE}"

# A mail that the job read, with a late file. ⚠️ Keep it out of _NOT_READ: that
# rule names mail with no mark, and a mail must be in one of the two only. A mail
# that the job gave up is in ``gave_up``, and no batch reads its late files.
# ⚠️ Keep the form. Each IN with IS TRUE is a hash that Postgres makes one time, so
# no plan compares each row of one side with each row of the other. The mark and
# the files meet in a GROUP BY and not in a join, for the same reason. With old
# statistics, an EXISTS, an IN alone or a join took 13 to 34 s on 56,000 mails, and
# an array of ids took 4 s. DISTINCT keeps the estimate of ``m`` small. Without it,
# Postgres makes no hash above about 210,000 read mails (work_mem), and one read ran
# for over 60 s. The price: the read looks at each file row of the organization once.
_LATE = (
    "em.account_id = CAST(:aid AS uuid) AND (em.id IN ("
    "WITH m AS MATERIALIZED (SELECT lm.id, lm.insights_at FROM email_messages lm "
    "WHERE lm.account_id = CAST(:aid AS uuid) "
    "AND lm.insights_at IS NOT NULL AND lm.insights_tries < :max_tries) "
    "SELECT u.id FROM ("
    "SELECT m.id, m.insights_at AS mark, CAST(NULL AS timestamptz) AS newest FROM m "
    "UNION ALL SELECT ea.message_id, NULL, ea.created_at FROM email_attachments ea "
    f"WHERE (ea.message_id IN (SELECT DISTINCT m.id FROM m)) IS TRUE AND {_READ_FILE}) u "
    "GROUP BY u.id HAVING max(u.newest) > max(u.mark))) IS TRUE ")

# The wait of the mail passed its limit. The batch and the clock use this one text.
_WAITED_OUT = f"insights_busy_since < now() - interval '{BUSY_LIMIT_HOURS} hours'"

_COLUMNS = (
    "SELECT em.id, em.subject, em.from_address->>'email' AS sender, "
    f"em.received_at, em.body_text, em.insights_tries, {_HAS_TEXT} AS has_text, "
    f"{_RECENT} AS recent, em.insights_at, now() AS read_at, em.internet_message_id, "
    f"COALESCE(em.{_WAITED_OUT}, false) AS waited_out "
    "FROM email_messages em WHERE ")

# The filters of each kind of mail, in one text.
_MAY_PICK = (
    # A skipped mail gets no mark, so it must never take a place in the batch.
    f"AND ({_SKIP_CASE}) IS NULL "
    f"AND (CAST(:backlog AS boolean) OR {_RECENT}) "
    "AND NOT (em.id = ANY(CAST(:skip_ids AS uuid[]))) ")

# The order of new mail and of late mail.
_PICK = (
    f"{_MAY_PICK}ORDER BY {_RECENT} DESC, "
    # A mail that waits goes after the others, so ten waits never block the
    # queue (review of 6c2eee28e9, P1).
    "(em.insights_busy_since IS NOT NULL), "
    f"CASE WHEN {_RECENT} THEN em.received_at END DESC NULLS LAST, "
    "em.received_at ASC NULLS LAST, em.id "
    "LIMIT :limit")

_BATCH_SQL = text(f"{_COLUMNS}{_PENDING}{_PICK}")
_LATE_SQL = text(f"{_COLUMNS}{_LATE}{_PICK}")
# The new mail whose clock is over (MIQ-9t). The oldest clock goes first.
_WAITED_SQL = text(
    f"{_COLUMNS}{_PENDING}AND em.{_WAITED_OUT} {_MAY_PICK}"
    "ORDER BY em.insights_busy_since, em.id LIMIT :limit")

# JIT makes a batch read of 60 ms take 570 ms (56,000 mails), because the cost
# of the skip filter starts it. LOCAL, so it ends with the transaction.
_NO_JIT_SQL = text("SET LOCAL jit = off")

# The HTML of the mails with a blank text (:func:`_words_of`).
_HTML_SQL = text(
    "SELECT id, body_html FROM email_messages "
    "WHERE account_id = CAST(:aid AS uuid) AND id = ANY(CAST(:ids AS uuid[])) "
    "AND body_html <> ''")

# The estimate of the backfill script: counts only, never a value of a row.
_COUNT_SQL = text(
    f"SELECT {_SKIP_CASE} AS skip, {_HAS_TEXT} AS has_text, {_WAIT_OVER} AS wait_over, "
    "(COALESCE(btrim(em.body_text), '') <> '' OR COALESCE(em.body_html, '') <> '') "
    "AS has_body, "
    f"(SELECT count(*) FROM email_attachments ea WHERE ea.message_id = em.id AND {_READ_FILE}"
    ") AS files "
    f"FROM email_messages em WHERE {_NOT_READ}{_PAST_GRACE}")

_LATE_COUNT_SQL = text(
    f"SELECT (SELECT count(*) FROM email_attachments ea WHERE {_LATE_FILE}) AS files "
    f"FROM email_messages em WHERE {_LATE}AND ({_SKIP_CASE}) IS NULL")

# ⚠️ A row that lands between the start of the read and this statement stays out.
# It is newer than the mark, so a later batch reads it, and it is read one time.
_FILES_SQL = text(
    "SELECT ea.id, ea.message_id, ea.filename, ea.size_bytes, ea.created_at, "
    "ea.provider_part_id FROM email_attachments ea "
    f"WHERE ea.message_id = ANY(CAST(:ids AS uuid[])) AND {_READ_FILE} "
    "AND (ea.created_at > now()) IS NOT TRUE")

# A mark with no facts: an empty mail, a screen with no domain, or the last
# failed try. Only the job's own progress columns (D-EM-42).
# ⚠️ ``:read_at`` is the start of the batch read, and never ``now()`` of the
# write: a file that lands during a model call is then newer than the mark
# (MIQ-9i). GREATEST ignores a NULL, so a mark never moves back.
_READ_AT = "GREATEST(insights_at, COALESCE(CAST(:read_at AS timestamptz), now()))"
# The mail has the mark that its own batch read: NULL for new mail, and the first
# mark for a late file. Else another runner finished it.
_SAME_MARK = "insights_at IS NOT DISTINCT FROM CAST(:mark AS timestamptz)"
# The row also holds the mail that the batch read (MIQ-9m). ⚠️ The mark alone does
# not say it: the sync gives the new mail an empty mark, and the old one had an
# empty mark too. An id that comes later (NULL, then a value) is the same mail.
_SAME_READ = f"{_SAME_MARK} AND {OTHER_MAIL_SQL} IS NOT TRUE"
_MARK_READ_SQL = text(
    f"UPDATE email_messages SET insights_at = {_READ_AT}, insights_busy_since = NULL "
    "WHERE account_id = CAST(:aid AS uuid) AND id = CAST(:mid AS uuid) "
    f"AND {_SAME_READ}")

# A mail that another runner finished gets no try from this one (MIQ-9l). Else
# a complete mail can count in ``gave_up``.
_ADD_TRY_SQL = text(
    "UPDATE email_messages SET insights_tries = insights_tries + 1, "
    "insights_busy_since = NULL, "
    f"insights_at = CASE WHEN insights_tries + 1 >= :max_tries THEN {_READ_AT} "
    "ELSE insights_at END "
    "WHERE account_id = CAST(:aid AS uuid) AND id = CAST(:mid AS uuid) "
    f"AND {_SAME_READ} RETURNING insights_tries")

# The mail is closed, and one of its sources is lost: a file that the reader did not
# finish (MIQ-9r), or a write that failed on the last try. It gets the mark and all
# the tries, so that ``gave_up`` counts it. A mark with fewer tries is in no number.
_GIVE_UP = (
    f"UPDATE email_messages SET insights_at = {_READ_AT}, insights_busy_since = NULL, "
    "insights_tries = GREATEST(insights_tries, :max_tries) "
    "WHERE account_id = CAST(:aid AS uuid) AND id = CAST(:mid AS uuid) "
    "{same}RETURNING 1")
_GIVE_UP_SQL = text(_GIVE_UP.format(same=f"AND {_SAME_READ} "))
# For :func:`_write_mail`, whose good sources marked the mail just before.
_GIVE_UP_IN_WRITE_SQL = text(_GIVE_UP.format(same=""))


# One counted wait. The first wait starts the clock. A wait past
# BUSY_LIMIT_HOURS answers over = true, and the caller adds a try, which
# clears the clock. A stop of the reader adds none (MIQ-9r). Only the job's own
# progress columns (D-EM-42).
# ⚠️ A mail that a filter skips keeps its clock, because no batch looks at it.
# So a mail that waited, went to Junk and came back after a day can lose one of
# its tries at the next wait. It keeps the other tries.
_BUSY_SQL = text(
    "UPDATE email_messages SET "
    "insights_busy_since = COALESCE(insights_busy_since, now()) "
    "WHERE account_id = CAST(:aid AS uuid) AND id = CAST(:mid AS uuid) "
    f"AND {_SAME_READ} "
    f"RETURNING {_WAITED_OUT} AS over")


_CLEAR_BUSY_SQL = text(
    "UPDATE email_messages SET insights_busy_since = NULL "
    "WHERE account_id = CAST(:aid AS uuid) AND id = CAST(:mid AS uuid) "
    "AND insights_busy_since IS NOT NULL")


# The parents of the facts, locked to the end of the transaction. The foreign
# keys of an INSERT take the same locks. ⚠️ Keep this order: the mailbox lock,
# the org, the account, the mail. The purges and the disconnect lock the org or
# the account first, and their cascade takes the mail after it. With the mail
# first here, the two stop each other. KEY SHARE waits for a delete only, so the
# sync still writes its columns of the account.
_LOCK_ORG_SQL = text(
    "SELECT 1 FROM organization WHERE id = CAST(:org AS uuid) FOR KEY SHARE")
_LOCK_ACCOUNT_SQL = text(
    "SELECT 1 FROM email_accounts WHERE id = CAST(:aid AS uuid) FOR KEY SHARE")
# The mail of the write. Its tries and its mark do not change, and a delete
# waits. It is the lock that an UPDATE of the row takes.
_LOCK_MAIL_SQL = text(
    f"SELECT insights_tries, insights_at, {OTHER_MAIL_SQL} IS TRUE AS other_mail "
    "FROM email_messages "
    "WHERE account_id = CAST(:aid AS uuid) AND id = CAST(:mid AS uuid) "
    "FOR NO KEY UPDATE")


def _suffix(name: Any) -> str:
    name = str(name or "")
    return ("." + name.rsplit(".", 1)[1].lower()) if "." in name else ""


def _file_order(file: Any) -> tuple[bool, str, str, str]:
    """The order in which a mail gives its files: each PDF first, then by name. Two
    files of one name go by their place in the mail, and then by id.

    ⚠️ The order can change a total, so it must be the same in each read (MIQ-9o). Our
    id is random. ``provider_part_id`` is the place for Gmail and IMAP, such as 2 or
    1.10. For Outlook it is the id of the file, so it gives a stable order and no place.
    A row from before migration 660 has none.

    It decides which files stay out above ``insights_screen.FILE_LIMIT``. The
    files of one open share one ``created_at``, so the date cannot decide it. A
    picture and a sheet are not in :data:`FILE_SUFFIXES`, so they take no place."""
    part = str(file.provider_part_id or "")
    if re.fullmatch(r"[0-9.]+", part):  # 2 goes before 10.
        part = ".".join(n.zfill(6) for n in part.split("."))
    return (_suffix(file.filename) != ".pdf", str(file.filename or "").lower(), part,
            str(file.id))


def _daily_limit() -> int:
    try:
        return int(get_settings().email_llm_daily_calls or 0)
    except (TypeError, ValueError):
        return 0


async def _budget(account_id: str) -> tuple[bool, bool]:
    """``(may_call, backlog)`` from the one counter (§13.6)."""
    from email_ingestion.llm_cap import calls_today

    count = await calls_today(account_id)
    limit = _daily_limit()
    if count is None:
        return True, False
    if limit >= 1 and count >= limit:
        return False, False
    return True, limit < 1 or count < limit * BACKLOG_SHARE


class _Mail(NamedTuple):
    """One mail of the batch, with the words that the job reads. ``has_text``
    is False when only its files are there (:data:`_HAS_TEXT`)."""

    id: Any
    subject: Any
    sender: Any
    received_at: Any
    body_text: str
    has_text: bool
    #: ``insights_at`` as the batch read it. None is a mail that nobody read. A
    #: date is a mail with a LATE file, and only that file is new (MIQ-9i).
    mark: datetime | None = None
    #: The start of the batch read. It is the next mark.
    read_at: datetime | None = None
    #: The Message-ID as the batch read it. It names the mail (:data:`_SAME_READ`).
    message_key: str | None = None
    #: The mail waited longer than :data:`BUSY_LIMIT_HOURS` when the batch read it.
    waited_out: bool = False


async def _mark_read(account_id: str, mails: list[_Mail]) -> None:
    if not mails:
        return
    async with _tenant_session() as db:
        for mail in mails:
            await db.execute(_MARK_READ_SQL, {
                "aid": account_id, "mid": str(mail.id), "mark": mail.mark,
                "read_at": mail.read_at, "imid": mail.message_key})


async def _note_busy(account_id: str, mail: _Mail) -> bool:
    """Record one counted wait. True when the wait passed
    :data:`BUSY_LIMIT_HOURS`, and the caller adds a try. ⚠️ Not for a stop of the
    reader: the clock can end during the parse, and a try can cost the body."""
    async with _tenant_session() as db:
        row = (await db.execute(_BUSY_SQL, {
            "aid": account_id, "mid": str(mail.id), "mark": mail.mark,
            "imid": mail.message_key})).fetchone()
    return bool(row is not None and row.over)


async def _add_try(account_id: str, mail: _Mail) -> int:
    async with _tenant_session() as db:
        row = (await db.execute(_ADD_TRY_SQL, {
            "aid": account_id, "mid": str(mail.id), "max_tries": MAX_TRIES,
            "mark": mail.mark, "read_at": mail.read_at, "imid": mail.message_key,
        })).fetchone()
    return int(row.insights_tries) if row is not None else 0


async def _close(account_id: str, mail: _Mail, slow: int, stats: BatchStats) -> None:
    """Close a mail with no fact to write. With *slow* files that the reader did not
    finish, ``gave_up`` counts it (MIQ-9r)."""
    if not slow:
        await _mark_read(account_id, [mail])
        return
    async with _tenant_session() as db:
        row = (await db.execute(_GIVE_UP_SQL, {
            "aid": account_id, "mid": str(mail.id), "max_tries": MAX_TRIES,
            "mark": mail.mark, "read_at": mail.read_at, "imid": mail.message_key,
        })).fetchone()
    if row is not None:
        _count_slow(account_id, str(mail.id), slow, stats)


def _count_slow(account_id: str, message_id: str, slow: int, stats: BatchStats) -> None:
    """After the commit, as each other count of a write."""
    if not slow:
        return
    stats.drops["files_slow"] += slow
    _log.warning("email.insights.gave_up", account_id=account_id, message_id=message_id,
                 lost_sources=slow, error_type="ReaderStopped")


class _FileText(NamedTuple):
    """The text of one file. ``cut``: the reader stopped before the end.
    ``ocr``: OCR read the text from a picture, and it can hold a wrong digit."""

    id: str
    name: str
    text: str
    cut: bool
    ocr: bool = False


async def _stored_file(att: Any) -> _FileText | None:
    """The stored text of one file (MIQ-9f), or None: read it from the provider.

    With ``EMAIL_ATTACHMENT_TEXT_ORGS`` off it opens no session.

    ⚠️ ``read_stored`` checks no owner. ``att`` must come from
    :data:`_FILES_SQL`, which reads the files of the bound mailbox only."""
    if not email_attachment_text_on(current_tenant()):
        return None
    from gateway.routes.email.transport.attachment_texts import read_stored

    async with _tenant_session() as db:
        got = await read_stored(db, str(att.id))
    if got is None:
        return None
    return _FileText(str(att.id), str(att.filename or ""), got.text,
                     cut=bool(got.truncated), ocr=bool(got.ocr))


async def _in_pause(files: list[Any]) -> bool:
    """True when the reader stopped on one of *files* in the last hour, and no
    stored text of it came since. The job then reads no file of the mail, so a
    good file beside it costs no fetch in each cycle."""
    now = time.monotonic()
    for att in files:
        at = _reader_stops.get(str(att.id))
        if at is None or now - at >= READER_PAUSE_SECONDS:
            continue
        try:
            if await _stored_file(att) is None:
                return True
        except Exception as exc:  # A fault of the database waits, as in _read_file.
            raise _Busy(counted=not _org_wide(exc)) from exc
    return False


async def _read_file(
    account_id: str, att: Any, stats: BatchStats | None = None,
) -> _FileText | None:
    """The text of one file, or None when it gives no text.

    The stored text answers first (:func:`_stored_file`). The fetch runs in
    its own session. The parse runs with no session. Raises :class:`_Busy`
    when the reader is busy, and on a fault that is not of the mail. Raises
    :class:`_ReaderStop` when the reader did not finish the file (MIQ-9r)."""
    from acb_skills.attachment_text import (
        ReaderBusy,
        ReaderGaveUp,
        ReaderStopped,
        text_state,
    )
    from acb_skills.attachment_tools import _BUSY, parse_bounded
    from gateway.routes.email.transport.attachments import (
        MAX_TEXT_INPUT_BYTES,
        fetch_attachment_for_account,
    )
    from gateway.routes.email.transport.imap_files import read_pending

    try:
        # Inside the try: a fault of the database waits, and costs no try.
        stored = await _stored_file(att)
        if stored is not None:
            if stats is not None:
                stats.stored_files += 1
            return stored
        async with _tenant_session() as db:
            got = await fetch_attachment_for_account(
                db, str(att.id), account_id, max_bytes=MAX_TEXT_INPUT_BYTES)
        got = await read_pending(got)
    except Exception as exc:
        # A sign-in that expired, a provider outage or a 429 is no fault of
        # the mail. It waits for a later batch and keeps its tries. Only a
        # file that the provider no longer has (404, 410, "not found") is
        # skipped, so the mail and its other files still get facts.
        if _file_gone(exc):
            _log.info("email.insights.file_skipped", account_id=account_id,
                      error_type=type(exc).__name__)
            return None
        _log.info("email.insights.file_busy", account_id=account_id,
                  error_type=type(exc).__name__)
        raise _Busy(counted=not _org_wide(exc), had_turn=True) from exc
    if got is None or not got.content:
        return None
    parsed = await parse_bounded(got.content, _suffix(att.filename), ocr=False)
    if isinstance(parsed, (ReaderGaveUp, ReaderStopped)):
        # The file or the server is slow, and nothing says which one.
        _note_stop(str(att.id))
        _log.info("email.insights.file_stopped", account_id=account_id,
                  attachment_id=str(att.id))
        raise _ReaderStop
    if isinstance(parsed, ReaderBusy) or parsed == _BUSY:
        # The shared reader of the process is busy: no fault of the mail.
        raise _Busy(counted=False)
    if isinstance(parsed, str):
        if stats is not None:
            stats.drops["files_refused"] += 1
        return None
    if text_state(parsed) != "words":
        return None
    return _FileText(str(att.id), str(att.filename or ""), parsed.text,
                     cut=bool(parsed.stopped))


async def _extract(source: Source, domains: tuple[str, ...], stats: BatchStats) -> list[Any]:
    """One stage 2 call, with no session open, and its checks."""
    from email_ingestion.llm_cap import LLMBudgetExhausted
    from gateway.routes.email.automation.assistant import EMAIL_TASK_TIERS
    from gateway.routes.email.core import _llm_json

    # A prompt that cannot be built is a fault of the mail: it raises to the
    # caller, which adds a try.
    prompt = build_prompt(source, domains=domains)
    stats.calls += 1
    try:
        data, _content, _used = await _llm_json(
            EMAIL_TASK_TIERS["insights"], prompt,
            max_tokens=EXTRACT_MAX_TOKENS, feature="insights_extract", job="structured")
    except LLMBudgetExhausted:
        raise
    except Exception as exc:
        if not _transient(exc):
            # A refusal of the request (400, 422) or a caller bug. It counts
            # a try, as the same refusal does on the screen.
            stats.screen["extract_failed"] += 1
            raise
        # The model did not answer (an outage, a timeout). No try, but the
        # call stays counted, so max_calls stays a hard cap.
        stats.screen["extract_wait"] += 1
        _log.info("email.insights.extract_busy", error_type=type(exc).__name__)
        raise _Busy(counted=not _stage2_org_wide(exc), had_turn=True) from exc
    checked = check_answer(data, source, domains=domains)
    stats.drops.update(checked.drops)
    if data is None or checked.drops.get("bad_answer"):
        # An answer that does not parse is an error, never "no facts"
        # (§13.5 item 8). The caller adds a try, and nothing is marked read.
        raise _BadAnswer
    return checked.facts


async def _stored_orders(db: Any, account_id: str, message_id: str, *,
                         last_try: bool, failed: list[str]) -> list[Order]:
    """The stored facts of the mail, for a late scan (MIQ-9k). A fact of a scan
    is marked as one, because it proves no figure.

    On the last try, an error goes into *failed*, as the one of a source does. The
    files keep their facts, and a scan counts as it does with no text beside it."""
    from gateway.routes.email.transport.attachment_texts import read_by_ocr

    try:
        async with _savepoint(db):
            orders = await stored_orders(db, account_id, message_id)
            files = {o.source for o in orders if o.source}
            scans = await read_by_ocr(db, files) if files else set()
    except Exception as exc:
        if not last_try:
            raise
        failed.append(type(exc).__name__)
        return []
    return [o._replace(scan=o.scan or o.source in scans) for o in orders]


async def _write_mail(account_id: str, row: _Mail,
                      sources: list[tuple[str | None, list[Any]]],
                      scans: list[tuple[str | None, list[Any]]],
                      stats: BatchStats, slow: int = 0) -> None:
    """Write the facts of each source of one mail, in ONE transaction, through
    the one writer (WS-MIQ MIQ-9l, ``mail_intelligence.md`` §5.1).

    A restart in the middle stores nothing. The locks come first, in one order,
    also for a mail with no amount: ``insights_store.lock_mailbox``, the org,
    the account and the mail (:data:`_LOCK_ORG_SQL`).

    **Another runner can finish the mail during the model calls** (the hook and
    the backfill script). Then the mark is not the one that this batch read, and
    this write stores nothing and adds no try. Two answers of a model can name one
    order in two ways. When the other runner GAVE UP a new mail, this write goes
    on. It does not for a late file (MIQ-9i): the mail has facts, and ``gave_up``
    says that one can be missing. ⚠️ The tries do not say WHICH read failed. So a
    runner that is still on the first read, while a second one finished it and a
    third one gave up a late file, stores its facts too (§5.1a, the limits).

    **Another mail can be on the row now** (MIQ-9m, :data:`_SAME_READ`). Then this
    write stores nothing and adds no try, and a later batch reads that mail.

    * An error with tries left raises, and rolls back each source. The caller
      adds the try, and a later batch reads the whole mail again.
    * An error on the LAST try costs its own source only, because no later
      batch reads the mail. The try goes into the same transaction. It marks
      the mail, and ``gave_up`` counts it.
    * An opt-out during the writes stores nothing, on each try.

    **The scans go last** (MIQ-9k). *sources* are the files with real words and
    the body. ``doubt_scans`` then compares *scans* with each of them that has its
    rows. ⚠️ A text whose write failed is no partner. Else the scan stays out of the
    total for a figure that is not in it. A late scan (MIQ-9i) has no body here, so
    the rows of the mail stand in for it.

    ⚠️ A lost connection or a failed commit is no error of one source. It raises
    on the last try too, and the mail then keeps no fact. When only the answer of
    the commit is lost, the facts and the mark stay, and no try is added.

    *slow* is the number of files that the reader did not finish and that the mail
    no longer waits for (MIQ-9r). The same commit then closes the mail as
    ``gave_up``. An error with tries left closes nothing.

    *stats* and the log lines count a fact only after the commit."""
    #: The numbered facts of the sources before (MIQ-9j).
    numbers: set[Money] = set()
    message_id = str(row.id)
    done: list[tuple[str | None, WriteResult]] = []
    failed: list[str] = []
    async with _tenant_session() as db:
        await lock_mailbox(db, account_id)
        await db.execute(_LOCK_ORG_SQL, {"org": current_tenant()})
        box = (await db.execute(_LOCK_ACCOUNT_SQL, {"aid": account_id})).fetchone()
        mail = None if box is None else (await db.execute(_LOCK_MAIL_SQL, {
            "aid": account_id, "mid": message_id, "imid": row.message_key})).fetchone()
        if mail is None:
            _log.info("email.insights.mail_gone", account_id=account_id,
                      message_id=message_id)
            return
        if mail.other_mail:
            _log.info("email.insights.other_mail", account_id=account_id,
                      message_id=message_id)
            return
        if mail.insights_at != row.mark and (
                row.mark is not None or mail.insights_tries < MAX_TRIES):
            _log.info("email.insights.already_read", account_id=account_id,
                      message_id=message_id)
            return
        last_try = mail.insights_tries + 1 >= MAX_TRIES

        async def write(att_id: str | None, facts: list[Any]) -> bool:
            """One source in its savepoint. True when its facts are in."""
            try:
                async with _savepoint(db):
                    result = await write_facts(db, account_id, message_id, att_id,
                                               VERSION, facts, numbers=frozenset(numbers),
                                               read_at=row.read_at)
            except Exception as exc:
                if not last_try:
                    raise
                failed.append(type(exc).__name__)
                return False
            if result.refused == "not_opted_in":
                raise _OptedOut
            # ⚠️ After the savepoint. A number whose write failed must never
            # drop the equal fact of the text.
            numbers.update(result.numbers)
            done.append((att_id, result))
            return result.refused is None

        # ⚠️ Before the writes. A late file with a number takes the equal row of the
        # body, and that row shows that the order has its document.
        texts = (await _stored_orders(db, account_id, message_id,
                                      last_try=last_try, failed=failed)
                 if scans and row.mark is not None else [])
        for att_id, facts in sources:
            if await write(att_id, facts):
                texts += [o for f in facts if (o := order_of(att_id, f)) is not None]
        for att_id, facts in doubt_scans(texts, scans):
            await write(att_id, facts)
        ids = {"aid": account_id, "mid": message_id}
        if failed or slow:
            await db.execute(_GIVE_UP_IN_WRITE_SQL, {
                **ids, "max_tries": MAX_TRIES, "read_at": row.read_at})
        else:
            # The mail is read: its wait, if any, is over.
            await db.execute(_CLEAR_BUSY_SQL, ids)
    for att_id, result in done:
        stats.facts += result.written
        stats.kept += result.kept
        stats.drops["write_dropped"] += result.dropped
        if result.refused is None:
            _log.info("email.insights.write", account_id=account_id,
                      message_id=message_id, attachment_id=att_id,
                      written=result.written, kept=result.kept,
                      deleted=result.deleted, dropped=result.dropped,
                      extractor_version=VERSION)
    if failed:
        stats.failed += 1
        _log.warning("email.insights.gave_up", account_id=account_id,
                     message_id=message_id, lost_sources=len(failed),
                     error_type=failed[0])
    _count_slow(account_id, message_id, slow, stats)


class _NoWords(Exception):
    """The text never came, and no file of the mail gave a word. It counts a
    try, so ``gave_up`` holds the mail after :data:`MAX_TRIES` tries."""


async def _words_of(row: Any, html: str | None) -> str:
    """The words of the body. A blank text gives the words of the stored HTML.

    The text fill never takes a mail whose text part is only line breaks,
    because its text is not empty (MIQ-9h). The same goes for a mail of a full
    mailbox: its HTML is stored, and no fill runs."""
    if html and not (row.body_text or "").strip():
        return await asyncio.to_thread(_html_to_text, html)
    return row.body_text or ""


async def _read_files(account_id: str, row: _Mail, files: list[Any],
                      stats: BatchStats) -> tuple[list[_FileText], int]:
    """The texts of the files, and the number of files that were left out.

    A file that the reader did not finish makes the mail wait. When the wait is
    over, the job leaves that file out and reads the others (MIQ-9r)."""
    if await _in_pause(files):
        raise _ReaderStop
    read: list[_FileText] = []
    slow = 0
    for att in files:
        try:
            got = await _read_file(account_id, att, stats)
        except _ReaderStop:
            if not row.waited_out:
                raise
            slow += 1
            continue
        if got is not None:
            read.append(got)
    return read, slow


async def _one_message(account_id: str, row: _Mail, files: list[Any],
                       owner: str | None, stats: BatchStats) -> None:
    """Stage 1 and stage 2 of one message. Raises on a failure.

    With a mark, *files* are the late files of a mail that the job read
    (MIQ-9i). The screen sees the body too, but stage 2 reads the files alone.
    So the facts of the body stay as they are, with the mark of the member.

    ⚠️ With a file that was left out (*slow*, MIQ-9r), each way out closes the mail
    as ``gave_up``, because the file can still hold an order."""
    mid = str(row.id)
    read, slow = await _read_files(account_id, row, files, stats)
    if slow and not read and (row.mark is not None or not row.has_text):
        await _close(account_id, row, slow, stats)
        return
    if row.mark is not None and not read:
        # A late scan, or a late file that is gone. The mail was read before, so
        # this costs no call and no try. Task 6570 reads the text of a scan.
        stats.skipped["late_no_words"] += 1
        await _mark_read(account_id, [row])
        return
    if not row.has_text and not read:
        # A scan, or a file that is gone. The screen would see no word, answer
        # "no", and mark the mail as read (MIQ-9h).
        raise _NoWords
    state = insights_screen.screen_state(
        subject=row.subject, sender=row.sender,
        date=row.received_at.isoformat() if row.received_at else "",
        body=row.body_text, files=[(f.name, f.text) for f in read])
    stats.calls += 1
    passed = await insights_screen.screen(account_id, mid, state, DOMAINS,
                                          member=owner)
    if passed is None:
        # Undecided is never a yes (D-EM-8). A try counts only when the model
        # was asked. With no call (a cool-down, a timeout, the Router down),
        # the message waits for a later batch and keeps its tries.
        from email_ingestion.llm_cap import LLMBudgetExhausted

        if decide_features.mode_for(insights_screen.FEATURE) != "on":
            # The screen returned before ``ask``, so last_no_answer is the
            # reason of an earlier mail. No call happened.
            outcome = "no_call"
        else:
            outcome = _screen_outcome(decide_features.last_no_answer())
        if outcome == "budget":
            stats.calls -= 1
            raise LLMBudgetExhausted("decide budget")
        if outcome != "try":
            if outcome == "no_call":
                stats.calls -= 1
            stats.screen[outcome] += 1
            raise _Busy(counted=outcome == "wait")
        stats.screen["undecided"] += 1
        await _add_try(account_id, row)
        return
    domains = tuple(d for d in DOMAINS if d in passed)
    if not domains:
        stats.screen["no_domain"] += 1
        await _close(account_id, row, slow, stats)
        return
    stats.screen["passed"] += 1
    # Every call first, then every write in one transaction (MIQ-9l). A failed
    # call raises before any write, and the mail gets a try.
    found: list[tuple[str | None, list[Any]]] = []
    scans: list[tuple[str | None, list[Any]]] = []
    for f in read:
        facts = await _extract(
            file_source(f.name, f.text, truncated=f.cut or f.ocr), domains, stats)
        (scans if f.ocr else found).append((f.id, facts))
    if row.mark is None:
        body_facts: list[Any] = []
        if row.body_text.strip():
            body_facts = await _extract(
                body_source(row.subject, row.sender, row.received_at, row.body_text),
                domains, stats)
        found.append((None, body_facts))
    # The files with real words, then the body (§13.9.2 item 5), then the
    # scans (MIQ-9f). The FIRST write of a dedupe key keeps it, and an equal
    # fact of a later source is only counted in ``kept``. So a guess of OCR
    # never takes the key from the words of the body. ⚠️ This holds for one
    # key only. A scan with a number takes the equal body fact that has none
    # (MIQ-9e, ``insights_store``). A scan that reads another figure is in doubt.
    await _write_mail(account_id, row, found, scans, stats, slow)


@dataclass
class Pending:
    """The counts of the backlog of one mailbox, for ``--estimate``.
    ``rows`` is ``skipped`` plus ``waiting_text`` plus ``no_text`` plus
    ``candidates``. The mail with a late file (MIQ-9i) is in ``candidates``."""

    rows: int = 0
    #: The mail that no filter skips and whose text is not there yet (MIQ-9h).
    waiting_text: int = 0
    #: The same mail after its wait, with no file that the job reads.
    no_text: int = 0
    skipped: int = 0
    candidates: int = 0
    files: int = 0
    #: The part of ``candidates`` with a late file. It costs no read of the body.
    late: int = 0


async def count_pending(db: Any, account_id: str) -> Pending:
    """Count the rows that the job has not read in ``account_id``, the rows
    that a free filter skips, the rows that wait for their text, the rows
    whose text did not come, the candidates for the screen, and their
    readable files (at most ``FILE_LIMIT`` each). A mail with a late file that
    a free filter skips is in no number. Counts only."""
    binds = {"aid": account_id, "max_tries": MAX_TRIES,
             "skip_labels": list(SKIP_LABELS), "suffixes": sorted(FILE_SUFFIXES)}
    rows = (await db.execute(
        _COUNT_SQL, {**binds, "grace": RULES_GRACE_MINUTES})).fetchall()
    late = (await db.execute(_LATE_COUNT_SQL, binds)).fetchall()
    out = Pending(
        rows=len(rows) + len(late), candidates=len(late), late=len(late),
        files=sum(min(int(r.files), insights_screen.FILE_LIMIT) for r in late))
    for r in rows:
        files = min(int(r.files or 0), insights_screen.FILE_LIMIT)
        if r.skip is None and not r.has_text and not r.wait_over:
            out.waiting_text += 1
        elif r.skip is None and not r.has_text and not files:
            out.no_text += 1
        elif r.skip is not None or (not r.has_body and not files):
            out.skipped += 1
        else:
            out.candidates += 1
            out.files += files
    return out


#: The most unread mails that :func:`count_unread` counts in one mailbox.
UNREAD_CAP = 1000


class Unread(NamedTuple):
    """The mail of a period that gave no facts yet, in one mailbox.
    ``waiting`` is at most ``UNREAD_CAP + 1``."""

    waiting: int
    gave_up: int


async def count_unread(
    db: Any, account_id: str, start: datetime | None, end: datetime | None,
) -> Unread:
    """Count the mail of ``account_id`` from *start* up to, not with, *end*
    (WS-MIQ MIQ-9d). None leaves that end open. A mail with no date counts
    only when both ends are open.

    ``waiting``: the job has not finished it, and no free filter skips it. It
    holds the mail in the grace time of the rules and the mail that waits for
    its text, because that mail can hold a fact too. It also holds the mail
    with a late file (:data:`_LATE`, MIQ-9i). ``gave_up``: the job stopped after
    :data:`MAX_TRIES` tries, or the wait is over and there is nothing to read
    (:data:`_NO_TEXT`). No skip filter runs on the failed mail, so it holds mail
    that is in the trash now. A mail is in one number at most.

    ⚠️ It checks no owner and no opt-in. The caller gives only a mailbox that
    the member may read. A fault raises, and never reads as 0."""
    binds: dict[str, Any] = {
        "aid": account_id, "max_tries": MAX_TRIES, "cap": UNREAD_CAP + 1,
        "skip_labels": list(SKIP_LABELS), "suffixes": sorted(FILE_SUFFIXES)}
    # Plain bounds, so that an index on received_at serves them.
    days = ""
    if start is not None:
        days += "AND em.received_at >= :start "
        binds["start"] = start
    if end is not None:
        days += "AND em.received_at < :end "
        binds["end"] = end
    row = (await db.execute(text(
        "SELECT (SELECT count(*) FROM (SELECT 1 FROM email_messages em "
        f"WHERE {_NOT_READ}{days}AND ({_SKIP_CASE}) IS NULL AND NOT {_NO_TEXT} "
        "UNION ALL SELECT 1 FROM email_messages em "
        f"WHERE {_LATE}{days}AND ({_SKIP_CASE}) IS NULL "
        "LIMIT :cap) w) AS waiting, "
        "(SELECT count(*) FROM email_messages em "
        "WHERE em.account_id = CAST(:aid AS uuid) "
        f"{days}AND em.insights_tries >= :max_tries) "
        "+ (SELECT count(*) FROM email_messages em "
        f"WHERE {_NOT_READ}{days}AND ({_SKIP_CASE}) IS NULL AND {_NO_TEXT}) AS gave_up"),
        binds)).one()
    return Unread(int(row.waiting), int(row.gave_up))


#: The most mails that :func:`more_files` names (MIQ-9q).
MAX_MORE_FILES = 5

# The same test as ``ea.message_id = m.message_id``, one more time. ⚠️ Keep it, and keep
# the ``LIMIT 1`` of ``em`` with its mailbox test outside. With no statistics, Postgres
# sees no difference between the index of one mail and the one of the organization or the
# mailbox. It then took the large one for each mail, and the read of 10,000 facts ran for
# 2 to 30 s. In this form it takes the index of the mail. Advisory: no test measures it.
# ``mail_intelligence.md`` §6.2 holds the times.
_BY_THE_MAIL = "ea.message_id = ANY(ARRAY[m.message_id])"


async def more_files(db: Any, folded: str, params: dict[str, Any]) -> dict[str, Any]:
    """The mails of the facts of *folded* with more files than one read takes
    (WS-MIQ MIQ-9q), as ``{count, rows}``, with 0 for no such mail. ``count``
    holds each mail, and ``rows`` the newest :data:`MAX_MORE_FILES` of them, each
    with its id and the number of its files.

    A file counts when a batch can read it (:data:`_READ_FILE`) and when its row is
    not newer than the mark. A newer one waits, and :func:`count_unread` holds its
    mail. ⚠️ No row says which files the job read. A mail whose files came in two
    reads can have each file read, so the answer says "can be missing".

    ⚠️ It checks no owner. *folded* is the finished SELECT of the route, with the
    owner scope and each filter of the request, and *params* are its binds. A fault
    raises, and never reads as "no such mail"."""
    rows = (await db.execute(text(
        f"WITH folded AS ({folded}), "
        "m AS MATERIALIZED (SELECT DISTINCT f.account_id, f.message_id FROM folded f "
        "WHERE f.state <> 'dismissed'), "
        "n AS MATERIALIZED (SELECT m.*, a.dates FROM m CROSS JOIN LATERAL ("
        "SELECT array_agg(ea.created_at) AS dates, count(*) AS files "
        "FROM email_attachments ea WHERE ea.message_id = m.message_id "
        f"AND {_BY_THE_MAIL} AND {_READ_FILE}) a WHERE a.files > :file_limit) "
        "SELECT em.id, r.files, count(*) OVER () AS mails FROM n "
        "CROSS JOIN LATERAL (SELECT e.id, e.account_id, e.received_at, e.insights_at "
        "FROM email_messages e WHERE e.id = n.message_id LIMIT 1) em "
        "CROSS JOIN LATERAL (SELECT count(*) AS files FROM unnest(n.dates) d "
        "WHERE (d > em.insights_at) IS NOT TRUE) r WHERE r.files > :file_limit "
        "AND em.insights_at IS NOT NULL AND em.account_id = n.account_id "
        f"ORDER BY em.received_at DESC NULLS LAST, em.id LIMIT {MAX_MORE_FILES}"),
        {**params, "suffixes": sorted(FILE_SUFFIXES),
         "file_limit": insights_screen.FILE_LIMIT})).fetchall()
    return {"count": int(rows[0].mails) if rows else 0, "rows": [
        {"message_id": str(r.id), "files": int(r.files)} for r in rows]}


async def _opted_in(db: Any, account_id: str) -> bool:
    """True when the member did not choose OFF (``opt_in_sql``, D-EM-76)."""
    row = (await db.execute(_OPT_IN_SQL, {"aid": account_id})).fetchone()
    return row is not None and bool(row.on_)


async def _plan(
    account_id: str, *, limit: int, backlog: bool, stats: BatchStats,
    skip_ids: frozenset[str] = frozenset(),
) -> tuple[str | None, list[tuple[_Mail, list[Any]]]] | None:
    """The read session of a batch, then the marks of the mail with no words.

    Returns None when the member chose OFF. Else the owner for the screen,
    and each message that has words or a file, with its files."""
    from gateway.routes.email.automation.engine import _decide_member

    async with _tenant_session() as db:
        if not await _opted_in(db, account_id):
            return None
        owner = await _decide_member(db, account_id, insights_screen.FEATURE)
        await db.execute(_NO_JIT_SQL)
        binds = {
            "aid": account_id, "max_tries": MAX_TRIES, "backlog": backlog,
            "skip_labels": list(SKIP_LABELS), "skip_ids": sorted(skip_ids),
            "suffixes": sorted(FILE_SUFFIXES)}
        new = {**binds, "grace": RULES_GRACE_MINUTES}
        rows = (await db.execute(_BATCH_SQL, {**new, "limit": limit})).fetchall()
        # A batch of one place gives it to new mail first.
        late = (await db.execute(_LATE_SQL, {**binds, "limit": max(
            min(LATE_PLACES, limit - 1), limit - len(rows))})).fetchall()
        room = limit - len(late)
        # The mail that waited (MIQ-9t). New mail keeps one place, and late mail keeps
        # its own. When *rows* holds each pending mail and each one fits, no read is due.
        places = min(WAITED_PLACES, room - 1)
        waited: list[Any] = []
        if places > 0 and (len(rows) == limit or len(rows) > room):
            waited = list((await db.execute(
                _WAITED_SQL, {**new, "limit": places, "skip_ids": sorted(
                    skip_ids | _left_places(account_id))})).fetchall())
        taken = {r.id for r in waited}
        rows = [r for r in rows if r.id not in taken]
        rows = [*rows[:room - len(waited)], *waited, *late]
        ids = [str(r.id) for r in rows]
        file_rows = (await db.execute(_FILES_SQL, {
            "ids": ids, "suffixes": sorted(FILE_SUFFIXES)})).fetchall() if ids else []
        blank = [str(r.id) for r in rows if not (r.body_text or "").strip()]
        html = {str(h.id): h.body_html for h in (await db.execute(_HTML_SQL, {
            "aid": account_id, "ids": blank})).fetchall()} if blank else {}

    files: dict[str, list[Any]] = {}
    for f in file_rows:
        if _suffix(f.filename) in FILE_SUFFIXES:
            files.setdefault(str(f.message_id), []).append(f)

    empty: list[_Mail] = []
    todo: list[tuple[_Mail, list[Any]]] = []
    for r in rows:
        mine = files.get(str(r.id), [])
        if r.insights_at is not None:
            mine = [f for f in mine if f.created_at and f.created_at > r.insights_at]
            if not mine:
                continue  # Its file landed after the read started.
            stats.late += 1
        elif r.waited_out:
            stats.waited += 1
        mine.sort(key=_file_order)
        if len(mine) > insights_screen.FILE_LIMIT:
            # The mark moves past them, so no later batch reads them.
            stats.drops["files_left_out"] += len(mine) - insights_screen.FILE_LIMIT
        stats.read += 1
        words = await _words_of(r, html.get(str(r.id)))
        mail = _Mail(
            r.id, r.subject, r.sender, r.received_at, words, r.has_text,
            mark=r.insights_at, read_at=r.read_at, message_key=r.internet_message_id,
            waited_out=r.waited_out)
        if words.strip() or mine:
            todo.append((mail, mine[: insights_screen.FILE_LIMIT]))
        elif r.has_text:
            stats.skipped["empty"] += 1
            empty.append(mail)
    await _mark_read(account_id, empty)
    return owner, todo


async def _stop_before(
    account_id: str, mail: _Mail, files: list[Any], stats: BatchStats, *,
    max_calls: int | None, daily_cap: bool,
) -> str | None:
    """Why the batch stops before ``mail``, or None.

    OFF can come during a batch (task 6933), so the choice is read before each
    mail. A mail that the batch did not reach keeps its mark and its tries, so
    a later ON reads it. A choice that cannot be read stops the batch too:
    ``choice_unread``, and no model call."""
    # The hard cap: a screen, each file and the body. No late file reads it.
    if max_calls is not None and (
            stats.calls + 1 + len(files) + (mail.mark is None) > max_calls):
        return "max_calls"
    if daily_cap and stats.calls and not (await _budget(account_id))[0]:
        return "daily_cap"
    try:
        async with _tenant_session() as db:
            opted = await _opted_in(db, account_id)
    except Exception as exc:  # a fault is never a yes
        _log.warning("email.insights.choice_unread", account_id=account_id,
                     error_type=type(exc).__name__)
        return "choice_unread"
    return None if opted else "opted_out"


async def run_batch(
    account_id: str, *, limit: int = BATCH, backlog: bool | None = None,
    max_calls: int | None = None, daily_cap: bool = True,
    skip_ids: frozenset[str] = frozenset(),
) -> BatchStats:
    """One batch of one mailbox. The caller binds the tenant and the owner
    (``as_mailbox_owner``). ``backlog`` None follows the throttle of §13.6.
    ``max_calls`` is a hard cap on the model calls of this batch, screen
    and extraction both. ``daily_cap`` False skips the 100 % stop (the
    backfill script, which carries its own cap). ``skip_ids`` are messages
    that this run found busy: the backfill reads none of them again, and
    ``BatchStats.busy_ids`` names the new ones."""
    from email_ingestion.llm_cap import LLMBudgetExhausted

    stats = BatchStats()
    may_call, under_share = await _budget(account_id)
    if daily_cap and not may_call:
        stats.stopped = "daily_cap"
        _log.info("email.insights.batch", account_id=account_id, **stats.fields())
        return stats
    read_backlog = under_share if backlog is None else backlog

    plan = await _plan(account_id, limit=limit, backlog=read_backlog, stats=stats,
                       skip_ids=skip_ids)
    if plan is None:
        stats.stopped = "opted_out"
        return stats
    owner, todo = plan

    for r, mine in todo:
        stop = await _stop_before(account_id, r, mine, stats,
                                  max_calls=max_calls, daily_cap=daily_cap)
        if stop:
            stats.stopped = stop
            break
        try:
            await _one_message(account_id, r, mine, owner, stats)
            _waited_faults.pop((account_id, str(r.id)), None)
        except LLMBudgetExhausted:
            stats.stopped = "budget"
            break
        except _OptedOut:
            stats.stopped = "opted_out"
            break
        except _Busy as busy:
            stats.busy += 1
            stats.busy_ids.add(str(r.id))
            if not busy.counted:
                if busy.had_turn and r.waited_out and r.mark is None:
                    _leave_place(account_id, str(r.id))
                continue
            try:
                over = await _note_busy(account_id, r)
                if over and not isinstance(busy, _ReaderStop):
                    # A wait that does not end: one try, so it leaves the
                    # queue after MAX_TRIES days (review of 6c2eee28e9, P1).
                    stats.drops["busy_limit"] += 1
                    _log.info("email.insights.busy_limit", account_id=account_id,
                              message_id=str(r.id))
                    await _add_try(account_id, r)
            except Exception as exc2:  # the next wait tries again
                _log.warning("email.insights.busy_not_counted",
                             account_id=account_id, error_type=type(exc2).__name__)
        except Exception as exc:  # one message, never the batch
            stats.failed += 1
            _log.warning("email.insights.message_failed", account_id=account_id,
                         message_id=str(r.id), error_type=type(exc).__name__)
            try:
                tries = await _add_try(account_id, r)
                if tries >= MAX_TRIES:
                    _log.info("email.insights.gave_up", account_id=account_id,
                              message_id=str(r.id), tries=tries)
            except Exception as exc2:  # the next cycle tries again
                _log.warning("email.insights.try_not_counted", account_id=account_id,
                             error_type=type(exc2).__name__)
    _log.info("email.insights.batch", account_id=account_id, **stats.fields())
    return stats
