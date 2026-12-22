"""Transport · attachment_texts — the stored text of each file of new mail.

WS-MIQ MIQ-2, task 5656. Spec: ``project-docs/specs/mail_intelligence.md``
§5.1. Table: ``email_attachment_texts`` (migration 796). This module is the
ONE module that runs SQL on that table, except the storage meter.

**The queue** (:func:`queue_new_mail`). The post-sync hook of each cycle. It
reads ``EMAIL_ATTACHMENT_TEXT_ORGS`` and ``JOB_QUEUE`` FIRST, and with one of
them off it opens no session. Then it queues one job of :data:`KIND` for each
mail that has a file with no final row. It takes the mail of the last
:data:`NEW_HOURS` hours only, and never history (``history_sql``). It leaves out
Junk, Trash and Drafts (:data:`_READ_FOLDERS_SQL`). Older mail is MIQ-3. The payload holds the message id only.

**The job** (:func:`store_texts`). A ``detached`` kind with
``idempotent=True`` and ``effect="own_rows"``. It reads one file at a time:

1. One session reads the files that have no final row, and closes.
2. ``attachments.fetch_file_for_account`` gives the bytes, with no session open
   across the provider call (R-MIQ-5).
3. ``acb_skills.attachment_tools.parse_bounded`` gives the text, in the
   confined child, with no session open. It sends a scan to OCR while
   ``ATTACHMENT_OCR`` is on.
4. One session writes the row, and the bytes go. No column holds them.

**The three states.** ``done`` has the text. ``skipped`` has a reason
(:data:`REASONS`), and the job never reads that file again. ``failed`` has an
error class and a count of tries. The job tries a ``failed`` file again until
:data:`MAX_TRIES`. :func:`read_stored` serves a ``done`` row only, so any
other file reads from the provider as before.

**What waits.** A busy reader, a rate limit, a sign-in fault and an outage are
no fault of the file. They write no row and count no try. The job goes back to
the queue with the backoff of ``queue.fail``, from 30 seconds to one hour. So a
mailbox that is down gets about :data:`MAX_ATTEMPTS` calls in a day, and not one
for each sync cycle.

**The time.** One run ends before ``worker.HANDLER_TIMEOUT``. When too little
of :data:`RUN_BUDGET_S` is left for one more file, the run ends as done, and
the next cycle queues the mail again for the files that are left.

**The caps.** :data:`MAX_BYTES`, :data:`MAX_PAGES` and :data:`MAX_CHARS`. A
file over one is ``skipped``. A mailbox at its storage limit gets no row.

⚠️ **No text of a file leaves the database.** A log line holds ids, counts and
reasons. An error of a run becomes :class:`StoreFailed` with the error class
only, because the text of a SQL error can hold a bound value, and the worker
writes that text to ``jobs.last_error``.

Fences: ``tests/unit/test_email_attachment_texts_r8.py`` and
``tests/unit/test_mail_intel_privacy_r8.py`` (R8),
``tests/unit/test_job_effects_fence.py``.
"""
from __future__ import annotations

import asyncio
import uuid
from collections import Counter
from dataclasses import dataclass
from typing import Any

from acb_common.db import bind_tenant, mark_background, release_background, release_tenant
from acb_common.email_attachment_text_flag import email_attachment_text_on
from acb_common.pg_text import storable
from email_ingestion import storage
from email_ingestion.import_window import history_sql
from gateway.db import current_tenant
from gateway.jobs import queue, worker
from gateway.routes.email.core import _log, _tenant_session
from sqlalchemy import text

__all__ = [
    "KIND",
    "MAX_BYTES",
    "MAX_CHARS",
    "MAX_PAGES",
    "MAX_TRIES",
    "REASONS",
    "StoreFailed",
    "page_offsets",
    "queue_new_mail",
    "read_stored",
    "register_jobs",
    "store_texts",
]

KIND = "email.attachment_text"
#: The version of the reader that a row names. A later pass reads old rows again.
VERSION = 1

#: "New mail": received in the last this many hours (§5.1).
NEW_HOURS = 24
#: The mails that one cycle queues at most. The next cycle takes the rest.
MAILS_PER_CYCLE = 20
#: The tries of one job, the bound of the queue. A wait uses one.
MAX_ATTEMPTS = queue.MAX_ATTEMPTS_LIMIT

#: The caps of §5.1. ``MAX_CHARS`` is also the CHECK of the table.
MAX_BYTES = 25 * 1024 * 1024
MAX_PAGES = 300
MAX_CHARS = 400_000
#: The tries of a file that fails. After them the job leaves it.
MAX_TRIES = 3

#: The seconds of one run. The settle needs what is left of the 240 seconds of
#: ``worker.HANDLER_TIMEOUT``.
RUN_BUDGET_S = 200.0
#: The least seconds to start one more file, and to start a parse. The parse
#: takes 22 s at most, and the OCR after it 33 s at most.
FILE_MIN_S = 90.0
PARSE_MIN_S = 60.0

#: Each ``reason`` of a ``skipped`` row.
REASONS: frozenset[str] = frozenset({
    # With no fetch. An image waits for Q-MIQ-3.
    "image", "zip", "unsupported_type", "too_large",
    # The provider: the file is gone, or it is a link to a cloud file.
    "gone", "no_bytes",
    # The caps.
    "too_many_pages", "too_much_text",
    # No words. A pass with ATTACHMENT_OCR on finds `scan_ocr_off`.
    "scan_ocr_off", "ocr_no_words", "no_text",
})


class StoreFailed(Exception):
    """A run that failed. Its text is an error class, never the text of an
    error, so ``jobs.last_error`` holds no text of a file."""


class _Wait(Exception):
    """The file waits: a fault that passes with time. No row, and no try.

    *stop* is True when the next file would meet the same fault: a busy
    reader, a rate limit or a sign-in."""

    def __init__(self, word: str, *, stop: bool) -> None:
        super().__init__(word)
        self.word = word
        self.stop = stop


@dataclass(frozen=True)
class _Result:
    """What one file gave. The columns of a row, and no bytes."""

    status: str
    reason: str | None = None
    error_class: str | None = None
    kind: str | None = None
    text: str | None = None
    pages: int | None = None
    page_offsets: tuple[int, ...] = ()
    ocr: bool = False
    truncated: bool = False
    size_bytes: int | None = None


# ── The SQL ─────────────────────────────────────────────────────────────────

#: The file has no final row: none, or a ``failed`` one with a try left.
_DUE = ("(t.id IS NULL OR (t.status = 'failed' AND t.tries < CAST(:max_tries AS integer)))")

#: The mail whose files the job reads: no draft, no junk and no trash (§5.1).
#: The queue and the job both ask it, so a mail that moves to the trash after
#: the enqueue is not read. It reads ``em``. It is not
#: ``storage.KEPT_FOLDERS_SQL``, which names the drafts that a removal keeps.
_READ_FOLDERS_SQL = ("LOWER(COALESCE(em.folder, '')) NOT IN "
                     "('drafts', 'draft', 'junk', 'spam', 'trash', 'deleted')")

#: The new mails of one mailbox that have a file to read.
_NEW_MAIL_SQL = text(
    "SELECT em.id, a.stored_bytes FROM email_messages em "
    "JOIN email_accounts a ON a.id = em.account_id "
    "WHERE em.account_id = CAST(:account AS uuid) "
    f"AND em.received_at >= now() - interval '{NEW_HOURS} hours' "
    f"AND NOT {history_sql('em')} AND {_READ_FOLDERS_SQL} "
    "AND EXISTS (SELECT 1 FROM email_attachments ea "
    " LEFT JOIN email_attachment_texts t ON t.attachment_id = ea.id "
    f" WHERE ea.message_id = em.id AND {_DUE}) "
    "ORDER BY em.received_at DESC NULLS LAST, em.id LIMIT :mails")

#: The files of one mail that have no final row. A file that failed goes last.
_FILES_SQL = text(
    "SELECT ea.id, ea.filename, ea.mime_type, ea.size_bytes, em.account_id, "
    "a.stored_bytes "
    "FROM email_attachments ea JOIN email_messages em ON em.id = ea.message_id "
    "JOIN email_accounts a ON a.id = em.account_id "
    "LEFT JOIN email_attachment_texts t ON t.attachment_id = ea.id "
    f"WHERE ea.message_id = CAST(:mid AS uuid) AND {_READ_FOLDERS_SQL} AND {_DUE} "
    "ORDER BY COALESCE(t.tries, 0), ea.created_at, ea.id")

_METER_SQL = text(
    "SELECT stored_bytes FROM email_accounts WHERE id = CAST(:account AS uuid)")

#: One row for each file. The ids come from the stored rows, so a file that a
#: sync removed meanwhile writes nothing. Only a ``failed`` row changes. The
#: org comes from the DEFAULT, the bound tenant.
_WRITE_SQL = text(
    "INSERT INTO email_attachment_texts AS t (account_id, message_id, attachment_id, "
    "status, kind, text, chars, pages, page_offsets, ocr, truncated, reason, "
    "error_class, tries, size_bytes, extractor_version) "
    "SELECT em.account_id, em.id, ea.id, CAST(:status AS text), CAST(:kind AS text), "
    "CAST(:text AS text), CAST(:chars AS integer), CAST(:pages AS integer), "
    "CAST(:page_offsets AS integer[]), CAST(:ocr AS boolean), "
    "CAST(:truncated AS boolean), CAST(:reason AS text), CAST(:error_class AS text), "
    "CASE WHEN CAST(:status AS text) = 'failed' THEN 1 ELSE 0 END, "
    "CAST(:size_bytes AS bigint), CAST(:version AS smallint) "
    "FROM email_attachments ea JOIN email_messages em ON em.id = ea.message_id "
    "WHERE ea.id = CAST(:aid AS uuid) "
    "ON CONFLICT (attachment_id) DO UPDATE SET status = EXCLUDED.status, "
    "kind = EXCLUDED.kind, text = EXCLUDED.text, chars = EXCLUDED.chars, "
    "pages = EXCLUDED.pages, page_offsets = EXCLUDED.page_offsets, "
    "ocr = EXCLUDED.ocr, truncated = EXCLUDED.truncated, reason = EXCLUDED.reason, "
    "error_class = EXCLUDED.error_class, tries = t.tries + EXCLUDED.tries, "
    "size_bytes = EXCLUDED.size_bytes, extractor_version = EXCLUDED.extractor_version, "
    "extracted_at = now() WHERE t.status = 'failed'")

_READ_SQL = text(
    "SELECT kind, text, truncated, ocr FROM email_attachment_texts "
    "WHERE attachment_id = CAST(:aid AS uuid) AND status = 'done'")


async def read_stored(db: Any, attachment_id: str) -> Any:
    """The ``done`` row of a file, or None.

    ⚠️ The caller proved that the member may read the file, with
    ``mailbox_predicate``, and it asked the flag. Row level security binds the
    organization only."""
    return (await db.execute(_READ_SQL, {"aid": attachment_id})).fetchone()


# ── The queue ───────────────────────────────────────────────────────────────


async def queue_new_mail(account_id: str) -> int | None:
    """Queue a job for each new mail of the mailbox with a file to read.

    The post-sync hook. The answer is the count of new jobs, or None when a
    switch is off. Then it opened no session."""
    if not email_attachment_text_on(current_tenant()) or not worker.worker_enabled():
        return None
    mark = mark_background()
    try:
        async with _tenant_session() as db:
            rows = (await db.execute(_NEW_MAIL_SQL, {
                "account": account_id, "max_tries": MAX_TRIES,
                "mails": MAILS_PER_CYCLE})).fetchall()
            if not rows or storage.at_limit(rows[0].stored_bytes):
                return 0
            made = 0
            for row in rows:
                job = await queue.enqueue(
                    db, KIND, {"message_id": str(row.id)}, dedupe_key=str(row.id),
                    max_attempts=MAX_ATTEMPTS)
                made += job.created
    finally:
        release_background(mark)
    if made:
        _log.info("email.attachment_texts.queued", account_id=account_id, mails=made)
    return made


# ── One file ────────────────────────────────────────────────────────────────


def _skip_reason(row: Any) -> str | None:
    """Why the job reads nothing of this file, from its row alone."""
    from acb_skills.attachment_text import READ_SUFFIXES
    from gateway.routes.email.transport.attachments import (
        _IMAGE_SUFFIXES,
        _mime_base,
        _name_suffix,
        _text_suffix,
    )

    suffix = _text_suffix(row.filename, row.mime_type)
    named = _name_suffix(row.filename)
    if suffix != ".eml":  # an attached mail, whatever its name is
        if suffix in _IMAGE_SUFFIXES or (
                not named and _mime_base(row.mime_type).startswith("image/")):
            return "image"
        if suffix == ".zip":
            return "zip"
        if suffix not in READ_SUFFIXES:
            return "unsupported_type"
    return "too_large" if (row.size_bytes or 0) > MAX_BYTES else None


def page_offsets(full: str) -> tuple[int, ...]:
    """The character where each page of a PDF starts, page 1 first.

    The reader writes ``[Page 1]``, ``[Page 2]`` and so on, each on a line of
    its own. The text of a page can hold such a line too. So a head counts only
    when it is the next number after the last one. A false head with exactly
    the next number still moves that one page."""
    found: list[int] = []
    at = 0
    while True:
        head = f"[Page {len(found) + 1}]"
        place = full.find(head, at)
        while place >= 0 and not (
                (place == 0 or full[place - 1] == "\n")
                and full[place + len(head):place + len(head) + 1] in ("", "\n")):
            place = full.find(head, place + 1)
        if place < 0:
            return tuple(found)
        found.append(place)
        at = place + len(head)


async def _fetch(row: Any) -> bytes | _Result:
    """The bytes of the file, or the row that says why there are none."""
    from gateway.routes.email.automation.insights_job import (
        _chain,
        _file_gone,
        _org_wide,
        _status_of,
        _transient,
    )
    from gateway.routes.email.transport.attachments import fetch_file_for_account

    try:
        got = await fetch_file_for_account(
            str(row.id), str(row.account_id), max_bytes=MAX_BYTES)
    except Exception as exc:
        if any(_status_of(cur) == 413 for cur in _chain(exc)):
            return _Result("skipped", reason="too_large")
        if _file_gone(exc):
            return _Result("skipped", reason="gone")
        if _transient(exc):
            raise _Wait(type(exc).__name__, stop=_org_wide(exc)) from exc
        return _Result("failed", error_class=type(exc).__name__[:80])
    if got is None:
        return _Result("skipped", reason="gone")
    if not got.content:
        return _Result("skipped", reason="no_bytes")
    if len(got.content) > MAX_BYTES:
        return _Result("skipped", reason="too_large", size_bytes=len(got.content))
    return bytes(got.content)


async def _read(row: Any, content: bytes) -> _Result:
    """The text of the bytes of one file, with no session open."""
    from acb_skills import attachment_ocr
    from acb_skills.attachment_text import ReaderBusy, ReaderStopped, text_state
    from acb_skills.attachment_tools import _BUSY, _OcrMayRead, parse_bounded
    from gateway.routes.email.transport.attachments import _text_suffix

    size = len(content)
    parsed = await parse_bounded(content, _text_suffix(row.filename, row.mime_type))
    if isinstance(parsed, ReaderStopped):
        # The process of the reader ended. The file can be the cause, so it
        # counts a try.
        return _Result("failed", error_class="reader_stopped", size_bytes=size)
    if isinstance(parsed, ReaderBusy) or parsed == _BUSY:
        raise _Wait("reader_busy", stop=True)
    ocr_on = attachment_ocr.ocr_enabled()
    if isinstance(parsed, str):
        if isinstance(parsed, _OcrMayRead) and not ocr_on:
            return _Result("skipped", reason="scan_ocr_off", size_bytes=size)
        return _Result("failed", error_class="reader_refused", size_bytes=size)
    pdf = parsed.kind == "pdf"
    pages = parsed.total if pdf else None
    facts: dict[str, Any] = {
        "kind": parsed.kind, "pages": pages, "ocr": parsed.ocr, "size_bytes": size}
    if pages is not None and pages > MAX_PAGES:
        return _Result("skipped", reason="too_many_pages", **facts)
    if text_state(parsed) != "words":
        reason = "no_text"
        if parsed.ocr:
            reason = "ocr_no_words"
        elif pdf and not ocr_on:
            reason = "scan_ocr_off"
        return _Result("skipped", reason=reason, **facts)
    full = storable(parsed.text)  # it keeps the length, so each offset stays
    if len(full) > MAX_CHARS:
        return _Result("skipped", reason="too_much_text", **facts)
    return _Result(
        "done", text=full, truncated=bool(parsed.stopped),
        page_offsets=page_offsets(full) if pdf else (), **facts)


async def _save(row: Any, result: _Result) -> bool:
    """Write the row of one file. False when the mailbox is at its limit."""
    async with _tenant_session() as db:
        stored = (await db.execute(
            _METER_SQL, {"account": str(row.account_id)})).scalar_one_or_none()
        if storage.at_limit(stored):
            return False
        await db.execute(_WRITE_SQL, {
            "aid": str(row.id), "status": result.status, "kind": result.kind,
            "text": result.text, "chars": len(result.text or ""), "pages": result.pages,
            "page_offsets": list(result.page_offsets), "ocr": result.ocr,
            "truncated": result.truncated, "reason": result.reason,
            "error_class": result.error_class, "size_bytes": result.size_bytes,
            "version": VERSION})
    return True


async def _one_file(row: Any, left: float) -> _Result | None:
    """What one file gives in *left* seconds. None when the time ran out."""
    loop = asyncio.get_running_loop()
    end = loop.time() + left
    scope = asyncio.timeout(left)
    try:
        async with scope:
            content = await _fetch(row)
            if isinstance(content, _Result):
                return content
            if end - loop.time() < PARSE_MIN_S:
                return None
            return await _read(row, content)
    except TimeoutError:
        if scope.expired():
            return None
        raise


# ── The job ─────────────────────────────────────────────────────────────────


async def _read_mail(message_id: str) -> str | None:
    """Store the text of the files of one mail. None when the job is done, else
    one word: why the job waits."""
    loop = asyncio.get_running_loop()
    end = loop.time() + RUN_BUDGET_S
    async with _tenant_session() as db:
        rows = (await db.execute(
            _FILES_SQL, {"mid": message_id, "max_tries": MAX_TRIES})).fetchall()
    if not rows or storage.at_limit(rows[0].stored_bytes):
        return None
    counts: Counter[str] = Counter()
    waits: str | None = None
    fetched = 0
    for row in rows:
        reason = _skip_reason(row)
        if reason is not None:
            result: _Result | None = _Result("skipped", reason=reason)
        else:
            left = end - loop.time()
            if fetched and left < FILE_MIN_S:
                counts["left"] += 1  # the next cycle queues the mail again
                continue
            fetched += 1
            try:
                result = await _one_file(row, left)
            except _Wait as wait:
                counts["waits"] += 1
                waits = wait.word
                if wait.stop:
                    break
                continue
            if result is None:
                if fetched > 1:
                    counts["left"] += 1
                    continue
                # It had the whole time of a run, so the fault is the file's.
                result = _Result("failed", error_class="slow")
        if not await _save(row, result):
            counts["at_limit"] += 1
            break
        counts[result.status] += 1
    _log.info("email.attachment_texts.mail", account_id=str(rows[0].account_id),
              files=len(rows), **{k: counts[k] for k in sorted(counts)})
    return waits


def _message_id(payload: dict[str, Any]) -> str | None:
    try:
        return str(uuid.UUID(str(payload.get("message_id"))))
    except (ValueError, TypeError, AttributeError):
        return None


async def store_texts(org: str, payload: dict[str, Any], claim: queue.Claim) -> None:
    """The detached handler of :data:`KIND`. See the module docstring.

    The org is the org of the job row, never a value of the payload."""
    token, mark = bind_tenant(str(org)), mark_background()
    try:
        message_id = _message_id(payload)
        if message_id is None:
            async with _tenant_session() as db:
                await queue.give_up(db, claim, "BadPayload: no message id", now=worker._now())
            return
        # A flag that went off after the enqueue ends the job with no read.
        waits = await _read_mail(message_id) if email_attachment_text_on(org) else None
        async with _tenant_session() as db:
            if not await queue.hold(db, claim):
                _log.info("email.attachment_texts.lost", job_id=claim.id)
            elif waits is None:
                await queue.complete(db, claim, now=worker._now())
            else:
                await queue.fail(db, claim, f"waits: {waits}", now=worker._now())
    except Exception as exc:
        # The text of a SQL error can hold the text of the file. Keep the class.
        raise StoreFailed(type(exc).__name__) from None
    finally:
        release_background(mark)
        release_tenant(token)


def register_jobs(*, replace: bool = False) -> None:
    """Register the kind. *replace* serves a test that empties the registry."""
    worker.register(KIND, store_texts, mode="detached", idempotent=True, replace=replace,
                    effect="own_rows")


register_jobs()
