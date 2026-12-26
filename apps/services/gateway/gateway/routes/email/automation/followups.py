"""Automation · follow-ups — nudges for threads still awaiting a reply.

The follow-up scan endpoint and the scheduler's reminder job. Moved out of
``replyzero.py`` (2.3 split): follow-ups CONSUME thread status (Awaiting
Reply), they don't decide it.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common.db import BackgroundSlotTimeout
from email_ingestion.import_window import history_sql
from fastapi import Depends
from gateway.routes.email.automation import mark_done, own_labels
from gateway.routes.email.automation.assistant import (
    EMAIL_TASK_TIERS,
    _load_assistant_about,
)
from gateway.routes.email.automation.drafting import (
    _agent_draft_reply,
    _is_no_draft,
)
from gateway.routes.email.automation.identity import SelfIdentity, resolve_self
from gateway.routes.email.automation.replyzero import (
    _FOLLOW_UP_LABEL,
    _business_days_cutoff,
)
from gateway.routes.email.core import (
    BODY_FETCH_TIMEOUT_S,
    BodyFetch,
    _assert_account_owner,
    _instantiate_provider,
    _log,
    _persist_rotated_creds,
    _savepoint,
    _tenant_session,
    router,
)
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import TimeoutError as PoolTimeout


class FollowUpScanRequest(BaseModel):
    account_id: str


@router.post("/follow-ups/scan")
async def scan_follow_ups(
    req: FollowUpScanRequest,
    user: UserContext = Depends(get_current_user),
):
    """On-demand "Find follow-ups" (inbox-zero parity): scan now for threads
    waiting too long for a reply, label them "Follow-up", and — when auto-draft
    is on — draft nudges. Returns ``{configured, scanned, labeled, drafted}``.

    Respects the configured reminder windows; if neither is set, returns
    ``configured: false`` so the UI can prompt the user to set them first."""
    async with _tenant_session() as db:
        await _assert_account_owner(db, req.account_id, user.email or "anonymous")
    return await _maybe_send_follow_up_reminders(req.account_id)


# How stale a thread may be and still be worth chasing. The reminder answers
# "you're still waiting on this" — useful about last week, noise about last
# autumn. Without a ceiling, the first run after this job was repaired would
# have chased threads back to October 2025 and, with auto-draft on, written an
# AI nudge for each. Threads past the ceiling are simply left alone; if one
# comes back to life, _upsert_thread_status re-arms follow_up_reminded_at and it
# becomes eligible again on its own merits.
_FOLLOW_UP_MAX_AGE_DAYS = 30


#: A block got no database connection: the background gate stayed full (30 s,
#: task 5528), or the pool did (``db_pool_timeout``, 10 s). That is about the
#: box and not about a thread, so the scan ends, and the next one takes the
#: rest. The builtin ``TimeoutError`` is not here on purpose: a provider or a
#: model that is slow is about one thread. Each handler below uses this tuple.
_NO_CONNECTION = (BackgroundSlotTimeout, PoolTimeout)


@dataclass(frozen=True)
class _Reminders:
    """The reminder settings of the mailbox, as one read saw them."""

    awaiting_days: float = 0
    needs_days: float = 0
    auto_draft: bool = False

    def on_for(self, status: str) -> bool:
        """True when the member wants a reminder for a thread of *status*."""
        return (self.awaiting_days if status == "AWAITING" else self.needs_days) > 0


@dataclass
class _Scan:
    """What the read block of one scan gives to the steps after it. ``provider``
    and ``store`` are set after that block, with no session open."""

    account_id: str
    user_id: str
    provider_name: str
    credentials: Any
    rows: list[Any]
    about: str
    signature: str
    me: SelfIdentity
    provider: Any = None
    store: Any = None
    #: The credentials that the scan wrote last. See :func:`_keep_creds`.
    creds_written: str | None = None
    #: The name of the error of :data:`_NO_CONNECTION` that ended the scan.
    no_connection: str = ""


#: The thread is still the one that the scan read (EM-T4a-3 item 4). Each ask
#: right before an act uses this one test:
#:
#: - no other scan stamped it;
#: - its status and its last message are the same. That is the test which
#:   re-arms the reminder in ``_upsert_thread_status``, so a thread that
#:   changed hands or was marked done fails it;
#: - no newer mail is stored. A reply can land before its status changes. A
#:   draft is no reply, and ``:newest`` is what the read block saw.
_UNCHANGED_SQL = """ts.follow_up_reminded_at IS NULL
      AND ts.status = :st
      AND ts.last_message_id IS NOT DISTINCT FROM CAST(:mid AS uuid)
      AND NOT EXISTS (
            SELECT 1 FROM email_messages n
             WHERE n.account_id = ts.account_id AND n.thread_id = ts.thread_id
               AND LOWER(COALESCE(n.folder, '')) <> 'drafts'
               AND n.received_at > COALESCE(CAST(:newest AS timestamptz),
                                            '-infinity'))"""

#: The one write of the stamp. A stamp that is already there stays as it is.
_STAMP_SQL = """UPDATE email_thread_status ts SET follow_up_reminded_at = now()
    WHERE ts.account_id = :aid AND ts.thread_id = :tid
      AND ts.follow_up_reminded_at IS NULL"""


async def _maybe_send_follow_up_reminders(account_id: str) -> dict[str, int | bool]:
    """Label (and optionally draft a nudge for) threads waiting too long for a
    reply. Runs both on the sync loop (background) and on demand via the
    "Find follow-ups" button (POST /email/follow-ups/scan).

    AWAITING  → they haven't replied to us after follow_up_awaiting_days.
    NEEDS_REPLY → we haven't replied after follow_up_needs_reply_days.
    Each qualifying thread's latest message is labelled "Follow-up"; when
    follow_up_auto_draft is on, AWAITING threads also get a draft nudge.
    Idempotent via email_thread_status.follow_up_reminded_at.

    Returns ``{configured, scanned, labeled, drafted}`` so the UI can report the
    scan outcome (the scheduler ignores the return value).

    EM-T4a-3 item 4 (``email_app_master_plan.md`` §10.4.6): no session is open
    across a provider call or a model call, and no two sessions are open at
    once. The scan reads in one block and closes it. Then each thread runs in
    short blocks of its own (:func:`_remind`). Each block is a
    ``_tenant_session()`` with the ambient tenant, and it has no ``commit()``.
    The sync loop binds the tenant, and the scan route calls this inside its
    request.

    A thread that fails leaves the stamps of the others alone, and the scan
    goes on. The next scan reads the failed thread again. One cause ends the
    scan: a block that gets no connection (:data:`_NO_CONNECTION`), because
    the next thread would wait for the same full gate or pool. ``scanned``
    counts the threads that the scan started.

    A block waits 40 s at most: 30 s at the gate, then 10 s for the pool. From
    the time that they stay full, the blocks of a scan wait 160 s at most: two
    tries of the block after an act, and two tries of the write of a rotated
    token. This covers the blocks of the scan only. The drafter can consult two
    specialist agents at most, and each consult has its own limit of 90 s.

    After the last thread, ``mark_done.heal_held`` sweeps the held threads of
    the mailbox (task 3995). With ``EMAIL_MARK_DONE_ORGS`` off it reads nothing.
    A scan that got no connection leaves the sweep to the next cycle.
    """
    result: dict[str, int | bool] = {
        "configured": False, "scanned": 0, "labeled": 0, "drafted": 0,
    }
    scan: _Scan | None = None
    no_connection = False
    try:
        async with _tenant_session() as db:
            scan = await _read_scan(db, account_id, result)
        if scan is None or not await _sign_in(scan):
            return result
        left = len(scan.rows)
        for r in scan.rows:
            if scan.no_connection:
                break
            result["scanned"] += 1
            try:
                await _remind(scan, r, result)
                left -= 1
            except _NO_CONNECTION as exc:
                scan.no_connection = type(exc).__name__
            except Exception as exc:
                left -= 1
                _log.warning("email.follow_up_thread_failed",
                             account_id=account_id, error=str(exc)[:200])
            finally:
                await _keep_creds(scan)
        if left:
            _log.warning("email.follow_up_no_connection", account_id=account_id,
                         error_type=scan.no_connection,
                         left=left, total=len(scan.rows))
        _log.info("email.follow_ups_processed", account_id=account_id,
                  count=len(scan.rows) - left)
    except Exception as exc:
        no_connection = isinstance(exc, _NO_CONNECTION)
        _log.warning("email.follow_up_failed", account_id=account_id,
                     error=str(exc)[:200])
    finally:
        # Each other exit of the scan, an early return too, runs the sweep. No
        # block of the scan is open here, so the sweep reads each commit.
        if not (no_connection or (scan is not None and scan.no_connection)):
            await mark_done.heal_held(account_id)
    return result


async def _reminders(db: Any, account_id: str) -> _Reminders:
    row = (await db.execute(text(
        """SELECT follow_up_awaiting_days, follow_up_needs_reply_days,
                  follow_up_auto_draft
           FROM email_assistant_settings WHERE account_id = :aid"""
    ), {"aid": account_id})).fetchone()
    if not row:
        return _Reminders()
    return _Reminders(
        awaiting_days=float(getattr(row, "follow_up_awaiting_days", 0) or 0),
        needs_days=float(getattr(row, "follow_up_needs_reply_days", 0) or 0),
        auto_draft=bool(getattr(row, "follow_up_auto_draft", False)))


async def _read_scan(
    db: Any, account_id: str, result: dict[str, int | bool],
) -> _Scan | None:
    """The read block: the settings, the due threads, the mailbox and what a
    nudge needs. None when there is nothing to do."""
    want = await _reminders(db, account_id)
    if want.awaiting_days <= 0 and want.needs_days <= 0:
        return None
    result["configured"] = True

    # Business-day windows (inbox-zero parity) — don't chase over the weekend.
    cutoff_aw = (_business_days_cutoff(want.awaiting_days)
                 if want.awaiting_days > 0 else None)
    cutoff_nd = (_business_days_cutoff(want.needs_days)
                 if want.needs_days > 0 else None)

    # A bare ``:param IS NOT NULL`` gives asyncpg no type to infer from,
    # so this whole statement raised AmbiguousParameterError on EVERY
    # sync — caught by the handler of the scan, logged as a warning nobody
    # reads, and the follow-up feature was silently dead in production
    # for its entire life. The NULL guards were redundant anyway:
    # ``last_message_at < NULL`` is NULL, which is not TRUE, so an
    # unconfigured window already excludes its own branch. The explicit
    # casts keep the types unambiguous by construction rather than by
    # inference.
    #
    # ``:floor`` is a staleness ceiling — see _FOLLOW_UP_MAX_AGE_DAYS. A
    # nudge about last week is useful; one about last autumn is noise,
    # and the only reason such threads are queued at all is that this
    # job has been broken long enough for them to pile up.
    #
    # HIST-2c (task 5400, D-EM-74): no automatic path acts on history.
    # The latest message of the thread decides, through the one
    # predicate ``import_window.history_sql``. A thread with no
    # message row is no history, and the loop only marks it.
    #
    # ``newest_at`` is what ``_UNCHANGED_SQL`` compares with before an act.
    rows = (await db.execute(text(
        """SELECT ts.thread_id, ts.status, ts.last_message_id,
                  em.provider_message_id, em.subject, em.from_address,
                  em.to_addresses, em.body_text, em.snippet,
                  (SELECT max(n.received_at) FROM email_messages n
                    WHERE n.account_id = ts.account_id
                      AND n.thread_id = ts.thread_id
                      AND LOWER(COALESCE(n.folder, '')) <> 'drafts') AS newest_at
           FROM email_thread_status ts
           LEFT JOIN email_messages em ON ts.last_message_id = em.id
           WHERE ts.account_id = :aid
             AND ts.follow_up_reminded_at IS NULL
             AND ts.last_message_at > CAST(:floor AS timestamptz)
             AND NOT {history}
             AND (
               (ts.status = 'AWAITING'
                AND ts.last_message_at < CAST(:caw AS timestamptz))
               OR (ts.status = 'NEEDS_REPLY'
                AND ts.last_message_at < CAST(:cnd AS timestamptz))
             )
           ORDER BY ts.last_message_at DESC
           LIMIT 50""".format(history=history_sql("em"))
    ), {"aid": account_id, "caw": cutoff_aw, "cnd": cutoff_nd,
        "floor": datetime.now(UTC)
        - timedelta(days=_FOLLOW_UP_MAX_AGE_DAYS)})).fetchall()
    if not rows:
        return None

    acc = (await db.execute(text(
        "SELECT provider, credentials_encrypted, user_id "
        "FROM email_accounts WHERE id = :id"
    ), {"id": account_id})).fetchone()
    if not acc:
        return None
    about, forms = await _load_assistant_about(db, account_id)
    # A nudge speaks as THIS mailbox, the same as a reply (MB-14,
    # EM-T8e-1 review round 1). One read for the run.
    me = await resolve_self(db, account_id)
    return _Scan(account_id=account_id, user_id=acc.user_id,
                 provider_name=acc.provider,
                 credentials=acc.credentials_encrypted, rows=rows,
                 # A nudge writes no local row, so no ``draft_kind`` holds its
                 # kind and its send reads it as ``new`` (§23.3.6, answer c).
                 about=about, signature=forms.of("new"), me=me)


async def _sign_in(scan: _Scan) -> bool:
    """Build the provider and authenticate it, with no session open. A rotated
    token is stored at once, so a later failure cannot lose it."""
    from acb_llm.key_store import get_key_store

    scan.store = get_key_store()
    scan.provider = _instantiate_provider(
        scan.provider_name, json.loads(scan.store.decrypt(scan.credentials)))
    try:
        return bool(await scan.provider.authenticate())
    finally:
        await _keep_creds(scan)


async def _keep_creds(scan: _Scan) -> None:
    """Store the credentials when a refresh changed them after the last write
    of this scan. It opens no session with no change, and it never raises. So
    the scan does not write its old token over the one that a body fetch or a
    sync stored later."""
    try:
        if not scan.provider.credentials_dirty():
            return
        now = json.dumps(scan.provider.export_credentials())
        if now == scan.creds_written:
            return

        async def _write() -> None:
            async with _tenant_session() as db:
                await _persist_rotated_creds(
                    db, scan.store, scan.account_id, scan.provider)

        await _once_more(_write)
        scan.creds_written = now
    except Exception as exc:
        if isinstance(exc, _NO_CONNECTION):
            scan.no_connection = type(exc).__name__
        # The type only: the text can hold a token.
        _log.error("email.follow_up_creds_lost", account_id=scan.account_id,
                   error_type=type(exc).__name__)


async def _once_more[T](step: Callable[[], Awaitable[T]]) -> T:
    """Run a block that comes after an act, and try it once more when it fails.

    Each block can fail to get a connection (:data:`_NO_CONNECTION`). The act is
    done by then, so one busy moment must not lose its record. A block before the first
    act of a thread gets one try, because nothing is lost."""
    try:
        return await step()
    except Exception as exc:
        _log.warning("email.follow_up_block_retry",
                     error_type=type(exc).__name__)
        return await step()


def _thread_params(scan: _Scan, r: Any) -> dict[str, Any]:
    return {"aid": scan.account_id, "tid": r.thread_id, "st": r.status,
            "mid": r.last_message_id, "newest": r.newest_at}


async def _remind(scan: _Scan, r: Any, result: dict[str, int | bool]) -> None:
    """One thread: look again, label, draft, stamp, save the draft.

    The stamp lands after the label and BEFORE ``create_draft``, and it is the
    claim on the draft (:func:`_stamp`). Two scans can run at once: the sync
    loop and the "Find follow-ups" button. No lock covers them, so only the
    scan whose stamp lands saves a draft.

    When the stamp fails twice, no draft is saved. The next scan reads the
    thread again. It puts the same label, which changes nothing, and it drafts
    once. When ``create_draft`` fails, or the process stops after the stamp,
    the member gets no nudge for this message. One missed nudge does less harm
    than a second one."""
    if not r.provider_message_id:
        await _stamp(scan, r)
        return
    want, labeled_ok = await _look_and_mirror(scan, r)
    if want is None:
        return
    try:
        await scan.provider.set_labels(
            r.provider_message_id, add=[_FOLLOW_UP_LABEL], remove=[])
        labeled_ok = True
    except Exception as exc:  # best effort, the mirror holds the label
        _log.info("email.follow_up_label_failed", account_id=scan.account_id,
                  error=str(exc)[:160])
    # Task 3995: the hold may have begun during the label I/O. Then "Done"
    # goes back at once, and no nudge is drafted.
    if await _held_now(scan, r):
        return
    if labeled_ok:
        result["labeled"] += 1
    body = ""
    if want.auto_draft and r.status == "AWAITING":
        to, body = await _nudge(scan, r)
        # The model call took time, so ask the hold again.
        if await _held_now(scan, r):
            return
    may_draft = await _once_more(lambda: _stamp(scan, r))
    if not (body and may_draft):
        return
    try:
        await scan.provider.create_draft(
            to=[to],
            subject=f"Re: {r.subject or ''}",
            body_text=body,
            reply_to_message_id=r.provider_message_id,
            thread_id=r.thread_id or None,
        )
        result["drafted"] += 1
    except Exception as exc:
        _log.warning("email.follow_up_draft_failed",
                     account_id=scan.account_id, error=str(exc)[:160])


async def _look_and_mirror(scan: _Scan, r: Any) -> tuple[_Reminders | None, bool]:
    """The block right before the first act of a thread.

    It asks whether the thread is still due, and then puts the "Follow-up" tag
    on the local row (email_messages.categories), so the tag shows as a chip
    and a filter in the mailbox view at once. The provider hears it after the
    block. Returns the settings of now, or None to leave the thread alone, and
    whether the local label landed."""
    async with _tenant_session() as db:
        # Task 3995 (D1): a held thread is stamped and gets nothing else.
        if await mark_done.thread_is_held(db, scan.account_id, r.thread_id):
            await db.execute(text(_STAMP_SQL),
                             {"aid": scan.account_id, "tid": r.thread_id})
            return None, False
        want = await _reminders(db, scan.account_id)
        due = want.on_for(r.status) and (await db.execute(text(
            "SELECT 1 FROM email_thread_status ts WHERE ts.account_id = :aid "
            f"AND ts.thread_id = :tid AND {_UNCHANGED_SQL}"
        ), _thread_params(scan, r))).fetchone() is not None
        if not due:
            # No stamp: another scan stamped it, or the thread is a new wait
            # with a reminder of its own.
            return None, False
        try:
            # A savepoint, because the failure is swallowed (EM-T1b-2).
            async with _savepoint(db):
                await db.execute(text(
                    "UPDATE email_messages SET categories = CASE "
                    "WHEN :lbl = ANY(categories) THEN categories "
                    "ELSE array_append(categories, :lbl) END, "
                    "updated_at = now() WHERE id = :id"
                ), {"id": r.last_message_id, "lbl": _FOLLOW_UP_LABEL})
        except Exception as exc:
            _log.info("email.follow_up_mirror_failed",
                      account_id=scan.account_id,
                      error_type=type(exc).__name__)
            return want, False
        # Task 6680: the push of the caller is ours, so it teaches no pattern.
        await own_labels.note(db, r.last_message_id, added=[_FOLLOW_UP_LABEL])
        return want, True


async def _held_now(scan: _Scan, r: Any) -> bool:
    """Ask the hold again after I/O (task 3995). A held thread gets "Done"
    back and the stamp, each in a block of its own. No block with the flag
    off, where the test of :func:`_stamp` sees the DONE status."""
    if not await _once_more(lambda: mark_done.recheck_in_own_block(
            scan.provider, scan.account_id, [r.thread_id])):
        return False

    async def _mark() -> None:
        async with _tenant_session() as db:
            await db.execute(text(_STAMP_SQL),
                             {"aid": scan.account_id, "tid": r.thread_id})

    await _once_more(_mark)
    return True


async def _stamp(scan: _Scan, r: Any) -> bool:
    """Stamp the thread in a block of its own, when it is still the thread that
    the scan read. True when THIS scan stamped it and the member still wants a
    draft. The row lock of the UPDATE lets one of two scans win."""
    async with _tenant_session() as db:
        want = await _reminders(db, scan.account_id)
        stamped = (await db.execute(
            text(f"{_STAMP_SQL} AND {_UNCHANGED_SQL} RETURNING 1"),
            _thread_params(scan, r))).fetchone() is not None
    return stamped and want.auto_draft and want.on_for(r.status)


async def _nudge(scan: _Scan, r: Any) -> tuple[str, str]:
    """The recipient and the text of the nudge, with no session open across
    the body fetch or the model call. An empty text means no draft."""
    from gateway.routes.email.signature import append_signature_text

    # A nudge is background draft writing. Our code chooses its tier,
    # and no stored choice changes it (D-EM-61).
    fu_model = EMAIL_TASK_TIERS["draft"]
    try:
        to_list = r.to_addresses if isinstance(r.to_addresses, list) \
            else json.loads(r.to_addresses or "[]")
        to = (to_list[0].get("email") if to_list else "") or ""
        if not to:
            return "", ""
        hb = await _full_body(scan, r)
        email = {
            "subject": r.subject or "",
            "from": to,  # nudging the recipient of our last msg
            "body": hb.strip() or r.body_text or r.snippet or "",
            "thread_id": r.thread_id or "",
            "self": scan.me.address,
            "self_label": scan.me.label,
        }
        body = await _agent_draft_reply(
            email, scan.about, scan.signature, scan.user_id,
            use_agent=True, follow_up=True, model=fu_model,
            account_id=scan.account_id,
        )
        # Confidence gate (defense-in-depth): don't persist a declined /
        # empty draft as a real provider draft.
        if _is_no_draft(body):
            return to, ""
        # Signature-in-body: the nudge draft shows the signature upstream too
        # (idempotent).
        return to, append_signature_text(scan.signature, body)
    except _NO_CONNECTION:
        raise  # the scan ends, and the next one drafts this nudge
    except Exception as exc:
        _log.warning("email.follow_up_draft_failed",
                     account_id=scan.account_id, error=str(exc)[:160])
        return "", ""


async def _full_body(scan: _Scan, r: Any) -> str:
    """The FULL body of our own last message. A header-only Outlook row
    otherwise hands the drafter a ~200-char snippet cut off mid-sentence.

    ``core.BodyFetch`` reads in a block, fetches with none and stores in a
    later one. Best effort: "" lets the caller use what the row holds."""
    if (r.body_text or "").strip():
        return ""
    try:
        async with _tenant_session() as db:
            fetch = await BodyFetch.load(db, str(r.last_message_id), scan.user_id)
            if fetch is None:
                # Another path stored the body after the read block.
                return (await db.execute(text(
                    "SELECT body_text FROM email_messages WHERE id = :id"
                ), {"id": r.last_message_id})).scalar() or ""
        await fetch.fetch(bound_s=BODY_FETCH_TIMEOUT_S)
        if fetch.needs_store():
            async def _store() -> None:
                async with _tenant_session() as db:
                    await fetch.store(db)
            try:
                await _once_more(_store)
            except _NO_CONNECTION:
                raise  # else the drafter runs, and the stamp waits again
            except Exception as exc:
                # The next reader fetches the body again.
                _log.warning("email.follow_up_body_store_failed",
                             account_id=scan.account_id,
                             error_type=type(exc).__name__)
        return fetch.body_text or ""
    except _NO_CONNECTION:
        raise
    except Exception as exc:  # a refused mail or a failed read
        _log.info("email.follow_up_body_failed", account_id=scan.account_id,
                  error_type=type(exc).__name__)
        return ""
