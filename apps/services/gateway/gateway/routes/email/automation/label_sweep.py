"""The sweep that sends a refused label of the member again (WS-17, task 6501,
part 2b).

Spec: ``email_app_master_plan.md`` §6.6, "The sweep that pushes again". Dark
behind ``EMAIL_STALE_LABEL_ORGS``. With the flag off it opens no session.

An act of the member is OPEN when its label push did not finish
(``stale_labels``). The status and the app are right, and the mail server can
still show the old label. The loop of each mailbox runs :func:`push_again` once
in each cycle, after the follow-up scan. So a slow mailbox delays only itself.

🔴 **The sweep must never undo what the member did in the mail client.**

- It READS each message at the mail server first. A status label that is
  neither the one of the act nor in ``labels_before`` is a choice of the
  member. The sweep then sends nothing for the thread, and the next sync
  learns that label.
- It removes the labels of ``labels_before`` and no other one. So a label
  that the member sets between that read and the send stays.
- The app is the truth for the rest. A label that the member took off, and
  that a sync read, is gone in the app too, so nothing puts it back.

Open does not mean refused: two quick acts and a restart leave the same mark.
A message that is right already gets no write, so its label does not flip, and
no sync starts the pipeline for new mail because of it.

**One replica.** The claim (:data:`_CLAIM_SQL`) takes ONE thread, writes
``labels_tried_at`` and commits, before the first provider call. Another
replica then finds that thread not due. A transaction lock could not do that,
because no session stays open across a provider call.

The learner learns nothing from this. The local labels are right before the
send, so the next sync finds no difference between them and the mail server.
"""

from __future__ import annotations

import json
import time
from typing import Any

from email_ingestion.providers.base import ProviderRateLimited
from gateway.routes.email.automation import mark_done, stale_labels
from gateway.routes.email.core import CLEANUP_CATEGORIES, _log, _tenant_session
from sqlalchemy import text

#: An open act younger than this can still have its label job running. The
#: longest job is ``replyzero.settle_busy_fix``: its waits for busy rows are
#: ``label_settle._FIRST_DELAYS`` and two times ``_LOOK_DELAYS``, after the
#: short wait of the Fix. Each of its blocks can wait 40 s for a connection.
#: That is under 7 minutes, and the rest is for the provider calls. A job of
#: the same act that is slower sends the same labels.
#: Fence: ``test_the_sweep_waits_longer_than_the_longest_label_job``.
_OLD_MINUTES = 20

#: The minutes to wait after a claim, by the count of refusals. The first one
#: is for a thread that was busy, or a restart after the claim.
_WAIT_MINUTES = (15, 60, 240, 720, 1440, 1440)

#: So many refusals, and the sweep leaves the act alone. It stays open, because
#: a closed one lets the next sync undo the status.
_MAX_REFUSALS = len(_WAIT_MINUTES)

#: The threads of one mailbox in one cycle, and the seconds after which no
#: other thread starts. A mailbox syncs again only after this.
_THREADS = 10
_SWEEP_S = 60.0

#: The answers that say something about the mailbox and not about a message:
#: the sign-in is gone, or the mail server wants a pause.
_MAILBOX_STATUSES = frozenset({401, 429})

_CLEANUP = frozenset(CLEANUP_CATEGORIES)
_TALK = frozenset(mark_done._CONVERSATION_LABELS)

#: The open acts of a mailbox that are due. A mailbox that is stopped, or that
#: failed its last sync (a refused sign-in too), has none. So a mailbox that
#: is signed out for a week uses no try.
_DUE = f"""
      FROM email_thread_status s
      JOIN email_accounts a ON a.id = s.account_id
     WHERE s.account_id = CAST(:aid AS uuid)
       AND a.sync_enabled AND a.sync_status IS DISTINCT FROM 'error'
       AND s.labels_pushed_at = s.classified_at
       AND s.labels_before IS NOT NULL
       AND s.classified_at < now() - interval '{_OLD_MINUTES} minutes'
       AND (s.labels_tried_at IS NULL OR s.labels_tried_at < s.classified_at
            OR (s.labels_tries < {_MAX_REFUSALS}
                AND s.labels_tried_at < now() - make_interval(mins =>
                    (CAST(:waits AS int[]))[s.labels_tries + 1])))
"""

_ANY_DUE_SQL = f"SELECT EXISTS (SELECT 1 {_DUE})"

#: One thread for this replica. A row that a writer or a mailbox delete holds
#: is not waited for. No key column changes, so no foreign key is checked.
_CLAIM_SQL = f"""
    WITH due AS (
        SELECT s.account_id, s.thread_id {_DUE}
         ORDER BY s.labels_tried_at NULLS FIRST, s.classified_at
         LIMIT 1 FOR NO KEY UPDATE OF s SKIP LOCKED)
    UPDATE email_thread_status t
       SET labels_tries = CASE WHEN t.labels_tried_at >= t.classified_at
                               THEN t.labels_tries ELSE 0 END,
           labels_tried_at = now()
      FROM due
     WHERE t.account_id = due.account_id AND t.thread_id = due.thread_id
    RETURNING t.thread_id, t.classified_at, t.labels_before, t.status
"""


class _MailboxStops(Exception):
    """The mail server refused the mailbox, not one message."""


def _stops(exc: BaseException) -> bool:
    status = getattr(getattr(exc, "response", None), "status_code", None)
    return isinstance(exc, ProviderRateLimited) or status in _MAILBOX_STATUSES


async def push_again(account_id: str) -> int:
    """Send the labels of the open acts of the mailbox again. Returns how many
    threads it took. It never raises. With the flag off it reads nothing."""
    if not stale_labels.stale_label_on():
        return 0
    params = {"aid": account_id, "waits": list(_WAIT_MINUTES)}
    ended: dict[str, int] = {}
    taken, mailbox = 0, None
    try:
        async with _tenant_session() as db:
            if not (await db.execute(text(_ANY_DUE_SQL), params)).scalar():
                return 0
        mailbox = await _sign_in(account_id)
        if mailbox is None:
            return 0
        deadline = time.monotonic() + _SWEEP_S
        for _ in range(_THREADS):
            if time.monotonic() >= deadline:
                break
            async with _tenant_session() as db:
                act = (await db.execute(text(_CLAIM_SQL), params)).fetchone()
            if act is None:
                break
            taken += 1
            how = await _push_thread(mailbox.provider, account_id, act)
            ended[how] = ended.get(how, 0) + 1
    except _MailboxStops as exc:
        _log.warning("email.label_sweep_stopped", account_id=account_id,
                     error_type=type(exc.__cause__).__name__)
    except Exception as exc:
        _log.warning("email.label_sweep_failed", account_id=account_id,
                     error_type=type(exc).__name__)
    finally:
        if mailbox is not None:
            await mailbox.keep()  # it never raises
    if taken:
        _log.info("email.label_sweep", account_id=account_id, taken=taken,
                  **ended)
    return taken


async def _sign_in(account_id: str) -> Any:
    """The mailbox after its sign-in, or None. Nothing is claimed yet, so a
    refused sign-in costs no try."""
    from acb_llm.key_store import get_key_store
    from gateway.routes.email.automation.label_settle import Mailbox
    from gateway.routes.email.automation.replyzero import _account_row

    acc = await _account_row(account_id)
    if acc is None:
        return None
    store = get_key_store()
    creds = json.loads(store.decrypt(acc.credentials_encrypted))
    mailbox = Mailbox(
        account_id, mark_done._instantiate_provider(acc.provider, creds), store)
    return mailbox if await mailbox.sign_in() else None


async def _push_thread(provider: Any, account_id: str, act: Any) -> str:
    """One claimed act. Returns how it ended:

    - ``whole``: each message is right, and the act is closed;
    - ``refused``: a message refused, so the next wait is longer;
    - ``member``: the member chose another label, and nothing went out. It
      counts as a refusal, because the sync can miss that label (an old
      Outlook mail), and the sweep must end at some point;
    - ``busy``: another writer holds a message or the status, or new mail
      came. No count;
    - ``newer``: another write owns the status now."""
    thread_id, stamp = act.thread_id, act.classified_at
    there = await _read_labels(provider, account_id, thread_id)
    if there is None:
        return await _refused(account_id, act)
    mine = {str(stale_labels._label_of(act.status)).lower(),
            stale_labels._FOLLOW_UP.lower()}
    known = mine | stale_labels._low(act.labels_before)
    worn_there = set().union(*(_canon(labels or ()) for labels in there.values()))
    if (worn_there & mark_done._CONVERSATION_LOWER) - known:
        await _refused(account_id, act)
        return "member"

    here = await _settled_here(account_id, thread_id, stamp)
    if isinstance(here, str):
        return here
    if here.keys() - there.keys():
        return "busy"  # a mail came after the read
    refused = False
    for pmid, labels in sorted(there.items()):
        if labels is None or pmid not in here:
            continue
        gone = [lab for lab in act.labels_before if lab not in here[pmid]]
        # The old names of a label too ("To Reply"), as the server holds them.
        gone += [lab for lab in sorted(labels)
                 if lab not in gone and _canon({lab}) & stale_labels._low(gone)]
        if (_canon(labels) >= stale_labels._low(here[pmid])
                and not labels & set(gone)):
            continue  # right already, so no write
        try:
            await provider.set_labels(
                pmid, add=sorted(here[pmid]), remove=gone)
        except Exception as exc:
            if _stops(exc):
                raise _MailboxStops from exc
            refused = True
    if refused:
        return await _refused(account_id, act)
    await stale_labels.mark_pushed(
        account_id, thread_id, stamp, _TALK.difference(*here.values()))
    async with _tenant_session() as db:
        now = await stale_labels._act_of(db, account_id, thread_id)
    if getattr(now, "classified_at", None) == stamp:
        return "whole"
    # An act or a rule wrote the status during the sends, so a label of the
    # older act can be the last one at the server. Show the new state there.
    await mark_done.converge(provider, account_id, thread_id)
    return "newer"


def _canon(labels: Any) -> set[str]:
    """*labels* of the mail server as the app compares them. A sync stores
    "Reply" and "To Reply" as "Needs Reply"."""
    from email_ingestion.persist import _canon_categories

    return stale_labels._low(_canon_categories(sorted(labels)))


async def _read_labels(
    provider: Any, account_id: str, thread_id: str,
) -> dict[str, set[str] | None] | None:
    """``{provider message id: its labels at the mail server}``, or None when
    one message did not answer. With no session open.

    A deleted message has None for its labels: it needs none. ⚠️ Outlook gives a MOVED
    mail a new id, and the old one then answers "not found". The next sync
    brings the new id, maybe with the old label. So that counts as no answer,
    except for a row in the trash. Else the act closes, and that sync undoes
    it."""
    async with _tenant_session() as db:
        rows = (await db.execute(text(
            "SELECT provider_message_id, LOWER(COALESCE(folder, '')) AS folder "
            "FROM email_messages "
            "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
            "AND provider_message_id IS NOT NULL "
            "AND LOWER(COALESCE(folder, '')) <> 'drafts' "
            "ORDER BY provider_message_id"
        ), {"aid": account_id, "tid": thread_id})).fetchall()
    moves = getattr(provider, "REKEYS_MESSAGE_IDS", False)
    out: dict[str, set[str] | None] = {}
    for row in rows:
        try:
            labels = await provider.message_labels(row.provider_message_id)
        except Exception as exc:
            if _stops(exc):
                raise _MailboxStops from exc
            return None
        if labels is None and moves and row.folder != "trash":
            return None
        out[row.provider_message_id] = labels
    return out


async def _settled_here(
    account_id: str, thread_id: str, stamp: Any,
) -> dict[str, frozenset[str]] | str:
    """The labels that the app shows for each message, after a repair of the
    local rows. ``"busy"`` or ``"newer"`` when they are not the ones of the act
    of *stamp*. The block holds the rows, so no sync writes between."""
    async with _tenant_session() as db:
        await db.execute(text(
            f"SET LOCAL lock_timeout = {stale_labels._MARK_LOCK_MS}"))
        if not await mark_done._take_thread_rows(db, account_id, thread_id):
            return "busy"
        # A job that wrote the status and did not commit yet holds that row. Its
        # status is not readable here, and its label may be on its way.
        if not (await db.execute(text(
                "SELECT 1 FROM email_thread_status "
                "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
                "FOR NO KEY UPDATE SKIP LOCKED"
        ), {"aid": account_id, "tid": thread_id})).fetchone():
            return "busy"
        act = await stale_labels._act_of(db, account_id, thread_id)
        if act is None or not act.open or act.classified_at != stamp:
            return "newer"
        return await stale_labels.repaired(db, account_id, thread_id, act)


async def _refused(account_id: str, act: Any) -> str:
    """Count one refusal on the act, so the next try comes later."""
    async with _tenant_session() as db:
        await db.execute(text(
            f"SET LOCAL lock_timeout = {stale_labels._MARK_LOCK_MS}"))
        tries = (await db.execute(text(
            "UPDATE email_thread_status SET labels_tries = labels_tries + 1 "
            "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
            "AND classified_at = CAST(:at AS timestamptz) "
            "AND labels_pushed_at = classified_at RETURNING labels_tries"
        ), {"aid": account_id, "tid": act.thread_id,
            "at": act.classified_at})).scalar()
    if tries == _MAX_REFUSALS:
        _log.warning("email.label_sweep_gave_up", account_id=account_id,
                     thread_id=act.thread_id, tries=tries)
    return "refused"
