"""The sweep that sends a refused label of the member again (WS-17, task 6501,
part 2b).

Spec: ``email_app_master_plan.md`` §6.6, "The sweep that pushes again". Dark
behind ``EMAIL_STALE_LABEL_ORGS``. With the flag off it opens no session.

An act of the member is OPEN when its label push did not finish
(``stale_labels``). The status and the app are right, and the mail server can
still show the old label. The loop of each mailbox runs :func:`push_again` once
in each cycle, after the follow-up scan. So a slow mailbox delays only itself.

🔴 **The sweep only REPLACES. When it is unsure, the member wins.** It decides for
each message, from the labels that the mail server shows now. The app can be
behind the member, so the app never says what to add.

- It takes off the labels of ``labels_before`` that the message wears, and no
  other one. There is one exception: the second send, after a write during the
  sends (``converge``). It takes off a status label that the app does not show.
  When a rule kept the Done, that is only a label that the first send named.
- It puts the label of the act on only where it takes a STATUS label off, on the
  message that the act labelled (``stale_labels.rows_of``). It never adds a
  cleanup label.
- An empty row in the app is no evidence about the member: the app writes empty
  rows itself. No table says that a sync read ONE message after the act.
  ``email_messages.labels`` holds the last read, with no time. So an old label at
  the mail server is always replaced, and the status of the act stands. While
  another message keeps the act open, each try does that again, 6 times at most.
- A message that wears none of ``labels_before`` stays as it is, here and there.
  The member may have taken the label off.
- A status label that is neither the one of the act nor in ``labels_before``, and
  that the app does not show, is a choice of the member. The sweep then sends
  nothing for the thread, and the next sync learns that label. When the app
  shows it too, only that message stays as it is.
- A mail that came after the act wears no label that the act replaced. The plan
  leaves that mail out, whatever it wears, and a sync learns from its labels.
- An old label on a mail that the rules can have in work now stops the sweep for
  that thread (:data:`_WITH_RULES_HOURS`). A rule puts its label on at the mail
  server first, and the app and the status hear of it later.
- It reads a message again right before it writes it. When the labels changed,
  it does not write.

⚠️ With ``EMAIL_MARK_DONE_ORGS`` on, this is true for a Fix, a tick and a dismiss
only. A Done by hand is HELD. The sync itself puts its label back
(``mark_done.reclean_returned_labels``) until another person writes, and for 10
minutes after a move back.

Open does not mean refused: two quick acts and a restart leave the same mark.
A message that is right already gets no write, so its label does not flip, and
no sync starts the pipeline for new mail because of it.

⚠️ An act on a thread that wore no status label looks the same after a refusal
and after a removal by the member. The sweep adds nothing there. An act that
replaced no label at all is never taken, so it logs nothing.

**One replica.** The claim (:data:`_CLAIM_SQL`) takes ONE thread, writes
``labels_tried_at`` and commits, before the first provider call. Another
replica then finds that thread not due. A transaction lock could not do that,
because no session stays open across a provider call.

The next sync mostly learns nothing from this. The local labels of a message are
right before its send, or right after it for a row that showed no status label.
⚠️ A sync that runs DURING the sweep can still see a difference. The learner then
writes the same status again, with the reason "Fix correction".
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from email_ingestion.providers.base import ProviderRateLimited
from gateway.routes.email.automation import mark_done, own_labels, stale_labels
from gateway.routes.email.core import _log, _tenant_session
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

_TALK = frozenset(mark_done._CONVERSATION_LABELS)
_TALK_LOWER = mark_done._CONVERSATION_LOWER

#: A mail that was stored so long ago, and that no rule took, is one that the
#: rules never take. The limit keeps such a mail from stopping the sweep for
#: ever. It also holds after the rules took a mail: "Process past emails" writes
#: the status of a thread only at the end of its whole run.
_WITH_RULES_HOURS = 4

#: The waits, in seconds, for the rows of the thread after the sends. A writer
#: that sends before it commits holds them ("Process past emails").
_LOOK_DELAYS: tuple[float, ...] = (0, 0.2, 0.5, 1, 2, 4, 8)

#: The mails that the rules can have in work, or that they took after the act.
#: The status can then still come.
_WITH_RULES_SQL = """
    SELECT id FROM email_messages
     WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid
       AND CASE WHEN rules_processed_at IS NULL
                THEN LOWER(COALESCE(folder, '')) = 'inbox'
                     AND created_at > now() - make_interval(hours => :hours)
                ELSE rules_processed_at > :at
                     AND rules_processed_at > now() - make_interval(hours => :hours)
           END
"""

#: The open acts of a mailbox that are due. A mailbox that is stopped, or that
#: failed its last sync (a refused sign-in too), has none. So a mailbox that
#: is signed out for a week uses no try. An act that replaced no label has
#: nothing that the sweep can replace. After the last refusal the list of the
#: waits has no entry, so the thread is not due any more.
_DUE = f"""
      FROM email_thread_status s
      JOIN email_accounts a ON a.id = s.account_id
     WHERE s.account_id = CAST(:aid AS uuid)
       AND a.sync_enabled AND a.sync_status IS DISTINCT FROM 'error'
       AND s.labels_pushed_at = s.classified_at
       AND cardinality(s.labels_before) > 0
       AND s.classified_at < now() - interval '{_OLD_MINUTES} minutes'
       AND (s.labels_tried_at IS NULL
            OR s.labels_tried_at < {stale_labels.act_time_sql("s")}
            OR s.labels_tried_at < now() - make_interval(mins =>
                (CAST(:waits AS int[]))[s.labels_tries + 1]))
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
       SET labels_tries = CASE WHEN t.labels_tried_at >=
                                    {stale_labels.act_time_sql("t")}
                               THEN t.labels_tries ELSE 0 END,
           labels_tried_at = now()
      FROM due
     WHERE t.account_id = due.account_id AND t.thread_id = due.thread_id
    RETURNING t.thread_id, t.classified_at, t.labels_before, t.status,
              {stale_labels.act_time_sql("t")} AS act_at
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
    from gateway.routes.email.automation.label_settle import Mailbox

    opened = await mark_done.open_mailbox(account_id)
    if opened is None:
        return None
    mailbox = Mailbox(account_id, *opened)
    return mailbox if await mailbox.sign_in() else None


async def _push_thread(
    provider: Any, account_id: str, act: Any, *, count: bool = True,
) -> str:
    """One claimed act. Returns how it ended:

    - ``whole``: the act is closed. Each message answered, or it is deleted, or
      it is a draft that the server does not know. No message refused or changed
      since the first read. So none wears a label of ``labels_before``, as far as
      the last read and write of each one tell;
    - ``refused``: a message did not answer or refused. The others are right;
    - ``member``: the member chose another label, and nothing went out;
    - ``left``: a message wears an old label beside a status label that the app
      shows too, so it stays as it is, and the act cannot close;
    - ``busy``: another writer holds a message or the status, new mail came, the
      rules can have a mail in work, a label changed after the read, or a writer
      still holds the thread after the sends. It counts no try, also when a
      message refused;
    - ``newer``: another write owns the status now.

    ``refused``, ``member`` and ``left`` use a try, because the sync can miss
    such a label (an old Outlook mail), and the sweep must end at some point. With
    *count* False they use none: a job claimed no try (task 6905)."""
    thread_id, stamp = act.thread_id, act.classified_at
    there, unknown, faults = await _read_labels(provider, account_id, thread_id)
    plan = await _settle_here(account_id, thread_id, stamp, there,
                              unknown | faults)
    if plan == "member":
        await _refused(account_id, act, why="member", count=count)
    if isinstance(plan, str):
        return plan
    sent, changed, stop = await _send(provider, plan, there, faults)
    if sent & plan.later:
        await _show_later(account_id, plan.act, sent & plan.later)
    ended_at, watched = None, stale_labels.WatchedProvider(provider)
    if sent or faults:  # a fault can come after the write
        how, stamp, ended_at = await _look(account_id, plan.act)
        if how == "newer":
            # An act or a rule wrote the status during the sends, so a label of
            # the older act can be the last one at the server. Show the new
            # state there, now or in a later sweep.
            opened = await stale_labels.open_again(account_id, plan.act)
            if stop is not None:
                raise _MailboxStops from stop
            await _converge(watched, account_id, thread_id)
            if plan.drafts & (sent | faults):
                # ``converge`` sends to no draft, so our label can still be there.
                # It can have closed the newer status, which keeps its own list.
                await stale_labels.open_again(
                    account_id, plan.act, opened=opened)
            return "newer"
        if stamp != plan.act.classified_at:
            # The act stands, but a rule kept its Done during the sends. The label
            # step of that rule can have changed the app before our send landed.
            # Only the mails that we sent to, and the labels that we sent: the
            # rest can be a new choice of the member, or of the rule. A label
            # that stays there shows in the app too (:func:`_show_left`).
            ours = plan.send.keys() & (sent | faults)
            labels = _TALK & {
                lab for p in ours for side in plan.send[p] for lab in side}
            again = "stopped"
            try:
                if stop is None:
                    again = await _converge(
                        watched, account_id, thread_id, (ours, labels))
            finally:  # it never raises, so a stop of the mailbox passes up
                await _show_left(account_id, plan, ours - watched.told)
            faults |= ours if again == "refused" else set()
            how = "busy" if again == "busy" else how
            ended_at = None  # the sends end now
        if how == "busy" and stop is None:
            return "busy"
    if stop is not None:
        raise _MailboxStops from stop
    if not (unknown or faults or plan.left or changed):
        # After the look: a writer that held the rows can own the labels. The
        # stamp is the last write that the look saw, so a later one is not hit.
        await stale_labels.mark_pushed(
            account_id, thread_id, stamp, _TALK, ended_at=ended_at)
        return "whole"
    if faults or unknown:
        await _refused(account_id, act, why="refused" if faults else "unknown",
                       count=count)
        return "refused"
    if plan.left:
        await _refused(account_id, act, why="left", count=count)
        return "left"
    return "busy"


async def _converge(
    watched: stale_labels.WatchedProvider, account_id: str, thread_id: str,
    only: tuple[set[str], set[str]] | None = None,
) -> str:
    """``mark_done.converge`` after a write during the sends. Returns ``"right"``,
    ``"refused"`` for a message, or ``"busy"`` when a writer holds a row. It
    raises when the mail server refuses the mailbox."""
    clean = await mark_done.converge(watched, account_id, thread_id, only=only)
    if stop := next(filter(_stops, watched.faults), None):
        raise _MailboxStops from stop
    return "right" if clean else "refused" if watched.faults else "busy"


async def _send(
    provider: Any, plan: _Plan, there: dict[str, set[str]], faults: set[str],
) -> tuple[set[str], bool, Exception | None]:
    """Send *plan* with no session open. Returns the messages that took it,
    whether the labels of one changed since *there*, and the refusal of the
    mailbox that ended the sends. A message that refuses goes into *faults*."""
    sent: set[str] = set()
    changed = False
    for pmid, (add, gone) in sorted(plan.send.items()):
        try:
            if await provider.message_labels(pmid) != there[pmid]:
                changed = True
                continue
            await provider.set_labels(pmid, add=add, remove=gone)
            sent.add(pmid)
        except Exception as exc:
            if _stops(exc):
                return sent, changed, exc
            faults.add(pmid)
    return sent, changed, None


async def _read_labels(
    provider: Any, account_id: str, thread_id: str,
) -> tuple[dict[str, set[str]], set[str], set[str]]:
    """The labels at the mail server for each message that answers, the ids that
    it does not know, and the ids that gave a fault. With no session open.

    A deleted message is in the first one with no label: it needs none. ⚠️ Outlook
    gives a MOVED mail a new id, and the old one then answers "not found". The
    next sync brings the new id, maybe with the old label. So that id is an
    unknown one, except for a row in the trash. Else the act closes, and that
    sync undoes it.

    A draft is asked, because it can wear a status label
    (``stale_labels.rows_of``). An unknown id of a draft counts as deleted. Gmail
    gives a draft a new id at each save. Outlook keeps the id, so an unknown one
    was sent, moved or deleted there. The old label can then go into the sent
    mail, and the status stands."""
    async with _tenant_session() as db:
        rows = (await db.execute(text(
            "SELECT provider_message_id, LOWER(COALESCE(folder, '')) AS folder "
            "FROM email_messages "
            "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
            "AND provider_message_id IS NOT NULL "
            "ORDER BY provider_message_id"
        ), {"aid": account_id, "tid": thread_id})).fetchall()
    moves = getattr(provider, "REKEYS_MESSAGE_IDS", False)
    there: dict[str, set[str]] = {}
    unknown: set[str] = set()
    faults: set[str] = set()
    for row in rows:
        pmid = row.provider_message_id
        try:
            labels = await provider.message_labels(pmid)
        except Exception as exc:
            if _stops(exc):
                raise _MailboxStops from exc
            faults.add(pmid)
            continue
        if labels is None and moves and row.folder not in ("trash", "drafts"):
            unknown.add(pmid)
        else:
            there[pmid] = labels or set()
    return there, unknown, faults


async def _hold(db: Any, account_id: str, thread_id: str) -> bool:
    """Lock the message rows and the status row of the thread for this block.
    False when another writer holds one of them, and it waits for none. A job
    that wrote the status and did not commit yet holds that row. Its status is
    not readable here, and its label may be on its way."""
    await db.execute(text(
        f"SET LOCAL lock_timeout = {stale_labels._MARK_LOCK_MS}"))
    if not await mark_done._take_thread_rows(db, account_id, thread_id):
        return False
    return (await db.execute(text(
        "SELECT 1 FROM email_thread_status "
        "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
        "FOR NO KEY UPDATE SKIP LOCKED"
    ), {"aid": account_id, "tid": thread_id})).fetchone() is not None


def _stands(now: Any, act: Any) -> bool:
    """True when the status row *now* still holds *act*. A write that keeps the
    Done of the act changes neither value. A rule that began before the act, and
    that commits later, leaves the time and changes the status."""
    return (now is not None and now.act_at == act.act_at
            and now.status == act.status)


async def _look(account_id: str, act: Any) -> tuple[str, Any, Any]:
    """The status after the sends of *act*, the stamp of its last write, and the
    time of the database when the sends ended. ``"same"``: the act stands, also
    after a write that kept its Done; ``"newer"``: another status came;
    ``"busy"``: a writer still holds the thread, and no newer status is
    committed.

    A writer that commits AFTER this look sends its labels after that commit, so
    they land after the ones of the sweep. "Process past emails" sends them
    BEFORE its commit, and it holds the rows meanwhile. So the look waits for
    the rows. When they stay busy, it reads what is committed."""
    ended_at = None
    for delay in _LOOK_DELAYS:
        if delay:
            await asyncio.sleep(delay)
        async with _tenant_session() as db:
            if ended_at is None:
                ended_at = (await db.execute(text("SELECT now()"))).scalar()
            # The lock comes first, so the read sees the last commit.
            free = await _hold(db, account_id, act.thread_id)
            now = await stale_labels._act_of(db, account_id, act.thread_id)
        stamp = getattr(now, "classified_at", None)
        if not _stands(now, act):
            return "newer", stamp, ended_at
        if free:
            return "same", stamp, ended_at
    return "busy", stamp, ended_at


@dataclass
class _Plan:
    """What the sweep sends for each message, and whether one stays wrong."""

    act: Any
    send: dict[str, tuple[list[str], list[str]]] = field(default_factory=dict)
    left: bool = False
    #: The messages that show no status label in the app. A sync can have read
    #: one since the first read of the sweep. So the app shows the new label
    #: only after the send.
    later: set[str] = field(default_factory=set)
    #: The drafts that get a label. The second send leaves each draft out.
    drafts: set[str] = field(default_factory=set)


async def _settle_here(
    account_id: str, thread_id: str, stamp: Any,
    there: dict[str, set[str]], no_answer: set[str],
) -> _Plan | str:
    """Decide for each message, and repair the local rows of the ones that
    change. ``"busy"``, ``"newer"`` or ``"member"`` when nothing may go out.
    The block holds the rows, so no sync writes between.

    The block leaves the notes of the plan, before :func:`_send` sends it
    (``own_labels``). The notes come after each UPDATE of a row."""
    async with _tenant_session() as db:
        if not await _hold(db, account_id, thread_id):
            return "busy"
        act = await stale_labels._act_of(db, account_id, thread_id)
        if act is None or not act.open or act.classified_at != stamp:
            return "newer"
        rows = await stale_labels.rows_of(db, account_id, thread_id, act)
        asked = there.keys() | no_answer
        if any(r.provider_message_id
               and r.provider_message_id not in asked for r in rows):
            return "busy"  # a mail came after the read
        with_rules = set((await db.execute(text(_WITH_RULES_SQL), {
            "aid": account_id, "tid": thread_id, "at": act.act_at,
            "hours": _WITH_RULES_HOURS})).scalars())
        rows = [r for r in rows if not r.after_act]
        before = stale_labels._low(act.labels_before)
        if any(r.id in with_rules and stale_labels.canon([
                   *there.get(r.provider_message_id, ()),
                   *(r.categories or ())]) & before
               for r in rows):
            # A rule can have put that label on just now. The app counts too:
            # it can have stored the label after the read of the server.
            return "busy"
        third = {r.id: _third(act, there.get(r.provider_message_id, ()))
                 for r in rows}
        if any(third[r.id] - stale_labels._low(r.categories) for r in rows):
            return "member"
        plan = _Plan(act=act)
        for row in rows:
            await _settle_row(db, act, row, there.get(row.provider_message_id),
                              bool(third[row.id]), plan)
        await own_labels.note_all(db, plan.send, account_id=account_id)
        return plan


def _third(act: Any, labels: Iterable[str]) -> set[str]:
    """The status labels in *labels* that are neither of the act nor replaced
    by it. "Follow-up" names no status."""
    known = {str(stale_labels._label_of(act.status)).lower(),
             stale_labels._FOLLOW_UP.lower()}
    return ((stale_labels.canon(labels) & mark_done._CONVERSATION_LOWER)
            - known - stale_labels._low(act.labels_before))


async def _settle_row(
    db: Any, act: Any, row: Any, worn: set[str] | None, third: bool,
    plan: _Plan,
) -> None:
    """One message that wears *worn* at the mail server. None: it did not
    answer, so only the local row is repaired."""
    here = stale_labels.canon(row.categories or ())
    before = stale_labels._low(act.labels_before)
    add, gone = stale_labels.replacement(
        act, row.categories or () if worn is None else worn, row.mine)
    if third:
        plan.left = plan.left or bool(gone)
        return
    if worn is not None and gone:
        plan.send[row.provider_message_id] = (add, gone)
        if add and row.draft:
            plan.drafts.add(row.provider_message_id)
        if add and not here & (stale_labels._low(row.mine) | before):
            plan.later.add(row.provider_message_id)
            return
    if gone or here & before:
        await stale_labels.show_here(
            db, act, row, stale_labels._low(add) | stale_labels.canon(worn or ()))


async def _show_later(account_id: str, act: Any, pmids: set[str]) -> None:
    """Show the labels of *act* on the local rows of *pmids*, which the mail
    server has now. When another writer holds a row, or the status is a newer
    one, it does nothing, and the next sync shows them. Neither when a rule kept
    the Done and put its own status label on a newer mail: the thread wears one
    status label, and :func:`_push_thread` takes ours off at the mail server."""
    async with _tenant_session() as db:
        await db.execute(text(
            f"SET LOCAL lock_timeout = {stale_labels._MARK_LOCK_MS}"))
        if not await mark_done._take_thread_rows(db, account_id, act.thread_id):
            return
        now = await stale_labels._act_of(db, account_id, act.thread_id)
        if not _stands(now, act):
            return
        rows = await stale_labels.rows_of(db, account_id, act.thread_id, act)
        if now.classified_at != act.classified_at and any(
                r.after_act and stale_labels._low(r.categories) & _TALK_LOWER
                for r in rows):
            return
        for row in rows:
            if row.provider_message_id in pmids:
                await stale_labels.show_here(
                    db, act, row, stale_labels._low(row.mine))


async def _show_left(account_id: str, plan: _Plan, pmids: set[str]) -> None:
    """The first send can have put a label on *pmids* at the mail server, and
    nothing took it off again. Show it in the app too (task 6778). No sync then
    learns it, and the label step of the next status takes it off at both.

    It takes no label off: a label too many in the app teaches nothing. When a
    newer status came, that one opens again. When the rows stay busy, nothing
    changes, and the next sync can learn that label (a known limit). It never
    raises: after a fault it is the same limit, and the log names the mailbox."""
    left = {pmid: add for pmid in pmids if (add := plan.send[pmid][0])}
    if not left:
        return
    try:
        for delay in stale_labels._REPAIR_DELAYS:
            if delay:
                await asyncio.sleep(delay)
            async with _tenant_session() as db:
                if not await _hold(db, account_id, plan.act.thread_id):
                    continue
                if _stands(await stale_labels._act_of(
                        db, account_id, plan.act.thread_id), plan.act):
                    await stale_labels.show_more(db, account_id, left)
                    return
            await stale_labels.open_again(account_id, plan.act)
            return
    except Exception as exc:
        _log.warning("email.label_sweep_not_shown", account_id=account_id,
                     thread_id=plan.act.thread_id,
                     error_type=type(exc).__name__)


async def _refused(
    account_id: str, act: Any, *, why: str, count: bool,
) -> None:
    """Count one try on the act, so the next one comes later. It names the act by
    its time, so a write that kept the Done meanwhile hides no try. The last one says
    so. It is a warning only when the mail server gave a fault: a choice of the
    member, or a mail that moved, says nothing about the mailbox. With *count*
    False it does nothing."""
    if not count:
        return
    async with _tenant_session() as db:
        await db.execute(text(
            f"SET LOCAL lock_timeout = {stale_labels._MARK_LOCK_MS}"))
        tries = (await db.execute(text(
            "UPDATE email_thread_status SET labels_tries = labels_tries + 1 "
            "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
            f"AND {stale_labels.act_time_sql('email_thread_status')} = "
            "CAST(:at AS timestamptz) "
            "AND labels_pushed_at = classified_at RETURNING labels_tries"
        ), {"aid": account_id, "tid": act.thread_id,
            "at": act.act_at})).scalar()
    if tries == _MAX_REFUSALS:
        ids = {"account_id": account_id, "thread_id": act.thread_id,
               "tries": tries}
        if why == "refused":
            _log.warning("email.label_sweep_gave_up", **ids)
        else:
            _log.info("email.label_sweep_ended", why=why, **ids)
