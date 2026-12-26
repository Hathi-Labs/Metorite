"""A label that a sync brings back after an act of the member (WS-17, task
6501).

Spec: ``email_app_master_plan.md`` §6.6, "A read that is older than the push".
Dark behind ``EMAIL_STALE_LABEL_ORGS``. With the flag off, nothing here reads,
writes or locks anything, and each statement of an act is the one of before.

The member sets the status of a thread: a Fix, a dismiss, a Done, a reopen, a
move back, or the tick of a task. The status and the local label change first,
and the mail server hears later. A sync that read the mail before that brings
the old label back. The label learner cannot tell it from a member who put the
old label on in the mail client, so it undid the act.

The status row now holds what decides it:

- ``labels_before``: the labels that the act replaced (:func:`before_act`). An
  act also takes the cleanup labels, such as Newsletter, off its thread, so
  they are in the list too.
- ``labels_pushed_at``: the act stores its own ``classified_at`` here, in the
  same statement. A later time is the end of the push (:func:`mark_pushed`).

Each status write sets a new ``classified_at``: the ``now()`` of its
transaction. So the two columns count only while ``labels_pushed_at >=
classified_at``. A write of a transaction that began later ends them for the
verdict below, also of older code and with the flag off, and it does not name
them. EQUAL means that the push did not finish.

- ⚠️ A write of a transaction that began BEFORE the act and commits after it has
  an older time. The columns then read as a push that is whole: they judge a
  sync that started before that time, and no later one.
- An automated write that keeps a Done is no new status, so an act that is
  still open goes on (:func:`carry_sql`). A whole act ends there.

**The verdict** (:func:`settle_stale`). A label that came back is stale only
when it is in ``labels_before``, AND the push did not finish or the sync
started before its end. So a third label always wins, and so does the old label
in a sync that started after the push. A stale label teaches nothing. The local
labels go right again, and the mail server hears nothing from here.

A cleanup label that is GONE, and that ``labels_before`` names, teaches nothing
either. The act took it off, so its absence is no news, and a false exclude
would hide a sender. This one rule reads ``labels_before`` after a later status
write too. It ends when a read from after the push shows the label again: it then
leaves ``labels_before`` (:func:`_forget`), and its next removal is news.

⚠️ A label that a RULE puts on again never comes back in a sync, because the
local row has it already. So its removal still teaches nothing.

Each stored time is the ``now()`` of the database. The start of the read is one
too, plus a DURATION that the process measured (``scheduler._start_of_read``).
No time of a process clock is compared with a time of the database.

⚠️ ``mark_done`` and ``replyzero`` import this module, so this module imports
``mark_done`` inside its functions only.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from types import SimpleNamespace
from typing import Any

from gateway.routes.email.core import (
    CLEANUP_CATEGORIES,
    _log,
    _savepoint,
    _tenant_session,
)
from sqlalchemy import text

_FOLLOW_UP = "Follow-up"

#: How long :func:`mark_pushed` waits for the status row. The Fix route waits
#: for it, and a rules job can hold the row across its provider calls. A writer
#: that holds it that long replaces the act, so the mark is then worth nothing.
_MARK_LOCK_MS = 2000

#: The waits, in seconds, between the tries to lock the message rows for the
#: local repair. The sync holds its mailbox lock meanwhile, so they are short.
_REPAIR_DELAYS: tuple[float, ...] = (0, 0.2, 0.5, 1)

#: No local repair and no :func:`_forget` of ONE sync starts later than this, in
#: seconds. The last one ends its own try, which can wait for a connection. A
#: thread after that keeps the label of the read in the app. It still teaches
#: nothing.
_REPAIR_TOTAL_S = 5.0

_CLEANUP_LOWER = frozenset(lab.lower() for lab in CLEANUP_CATEGORIES)


def stale_label_on(org: object = None) -> bool:
    """True when ``EMAIL_STALE_LABEL_ORGS`` names *org*. THE reader.

    A comma list of organization ids, or ``*``. Empty is off, the default. It
    reads the settings at each call, so a flag reload applies with no restart.
    *org* defaults to the bound tenant (R5). It fails closed."""
    try:
        from acb_common import get_settings
        from acb_common.assistant_profile import _parse_orgs

        orgs = _parse_orgs(
            str(getattr(get_settings(), "email_stale_label_orgs", "") or ""),
            star=True)
        if not orgs or "*" in orgs:
            return bool(orgs)
        if org is None:
            from acb_common.db import current_tenant

            org = current_tenant()
        return str(org or "").strip().lower() in orgs
    except Exception:
        return False


# ── The writes ───────────────────────────────────────────────────────────────

def _label_of(status: str) -> str | None:
    from gateway.routes.email.automation import mark_done

    return {**mark_done._RESTORE_LABELS, "DONE": "Done"}.get(status)


#: The stamp of the act, and each label that a message of the thread wears.
_NOW_SQL = """
    SELECT now() AS at,
           ARRAY(SELECT DISTINCT unnest(categories) FROM email_messages
                  WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid
           ) AS labels
"""


@dataclass(frozen=True)
class Memory:
    """What an act adds to ITS OWN status statement. Empty with the flag off,
    so the statement is then the one of before.

    ⚠️ Never write the two columns with a second UPDATE in the same transaction.
    Postgres checks the foreign keys again when a transaction updates its own
    new row, and that locks the mailbox row and the organization row."""

    #: For a SET list, an INSERT column list and its VALUES. Each one starts
    #: with a comma, or it is empty.
    sets: str = ""
    cols: str = ""
    vals: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    #: The stamp that :func:`mark_pushed` takes: ``classified_at`` of the act,
    #: the ``now()`` of its transaction. None when an EARLIER act was still
    #: open. A label job that sends a difference knows no message that refused
    #: that act, so it can prove nothing. Only ``mark_done.converge`` can, for
    #: it sends each message each label.
    #: ⚠️ Open does not mean refused. The push of the earlier act can still
    #: run, and end whole. Nothing stored says so, so this act stays open too.
    written_at: Any = None


async def before_act(
    db: Any, account_id: str, thread_id: str, status: str,
    *, follow_up: bool = False,
) -> Memory:
    """Read the labels that this act of the member replaces. Call it in the
    block of the act, right BEFORE the write of the status, and add the result
    to that statement. With the flag off it runs no statement.

    *follow_up* says that the act keeps "Follow-up". The labels of an earlier
    act whose push did not finish stay in the list. A label that the act sets
    is never in it.

    ⚠️ It locks the status row first, so it can wait for another writer of that
    row, for as long as the write of the act would. The labels are then the
    ones that the other writer left. It runs in a savepoint, and a fault is
    logged: the act of the member must stand."""
    if not stale_label_on():
        return Memory()
    from gateway.routes.email.automation import mark_done

    label = _label_of(status)
    keep = {label} if label else set()
    if follow_up or label == "Awaiting Reply":
        keep.add(_FOLLOW_UP)
    params = {"aid": account_id, "tid": thread_id}
    try:
        async with _savepoint(db):
            row = (await db.execute(text(
                "SELECT labels_before, labels_pushed_at = classified_at AS open "
                "FROM email_thread_status "
                "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
                "FOR NO KEY UPDATE"), params)).fetchone()
            now = (await db.execute(text(_NOW_SQL), params)).one()
    except Exception as exc:
        _log.warning("email.stale_label_remember_failed",
                     account_id=account_id, error=str(exc)[:160])
        return Memory()
    before = set(now.labels) & {
        *mark_done._CONVERSATION_LABELS, *CLEANUP_CATEGORIES}
    earlier = row is not None and row.open
    if earlier:
        before |= set(row.labels_before or ())
    return Memory(
        sets=(", labels_before = CAST(:labels_before AS text[]), "
              "labels_pushed_at = now()"),
        cols=", labels_before, labels_pushed_at",
        vals=", CAST(:labels_before AS text[]), now()",
        params={"labels_before": sorted(before - keep)},
        written_at=None if earlier else now.at)


def carry_sql(classified_expr: str) -> str:
    """The SET clause of the status upsert of an automated write that may KEEP
    a Done (``preserve_done``). Empty with the flag off.

    That write is no new status, but it sets a new ``classified_at``
    (*classified_expr*), which would end the act. So an act that is still open
    takes the new time in the same statement, and it stays open.

    A WHOLE act ends. The end of its push would be older than the new time, and
    a made-up later one would hide a label that the member set in the mail
    client since then. The cost: a sync that started before the end of the
    push, and that stores after this write, still undoes the Done."""
    if not stale_label_on():
        return ""
    s = "email_thread_status"
    return (f",\n             labels_pushed_at = CASE WHEN {s}.status = 'DONE' "
            f"AND EXCLUDED.status <> 'NEEDS_REPLY' "
            f"AND {s}.labels_pushed_at = {s}.classified_at "
            f"THEN {classified_expr} ELSE {s}.labels_pushed_at END")


@dataclass
class PushReport:
    """What one label job told the provider."""

    #: The calls that the provider refused.
    refused: int = 0
    #: The labels that a call took off, and the ones that a message wears now.
    removed: set[str] = field(default_factory=set)
    worn: set[str] = field(default_factory=set)

    def gone(self) -> set[str] | None:
        """The labels that the provider shows no more, or None when it refused
        a call."""
        return None if self.refused else self.removed - self.worn


class WatchedProvider:
    """*provider* with a :class:`PushReport` of its ``set_labels`` calls, for
    the reconcile, which hides each refusal."""

    def __init__(self, provider: Any) -> None:
        self._provider = provider
        self.report = PushReport()

    async def set_labels(
        self, pmid: str, add: list[str] | None = None,
        remove: list[str] | None = None,
    ) -> None:
        try:
            await self._provider.set_labels(pmid, add=add, remove=remove)
        except Exception:
            self.report.refused += 1
            raise
        self.report.removed.update(remove or ())
        self.report.worn.update(add or ())


async def mark_pushed(
    account_id: str, thread_id: str, written_at: Any,
    gone: Iterable[str] | None,
) -> None:
    """The push of the act of *written_at* ended. *gone* is
    :meth:`PushReport.gone`. Call it with no session open, after the last
    provider call. Best effort. With the flag off it opens no session.

    - The stamp: a newer act has another ``classified_at``, so the late push of
      an older act marks nothing.
    - The proof: each conversation label of ``labels_before`` must be gone. The
      cleanup labels are not asked: they say nothing about the status."""
    if written_at is None or gone is None or not stale_label_on():
        return
    from gateway.routes.email.automation import mark_done

    try:
        async with _tenant_session() as db:
            await db.execute(text(
                f"SET LOCAL lock_timeout = {_MARK_LOCK_MS}"))
            await db.execute(text(
                "UPDATE email_thread_status SET labels_pushed_at = "
                "GREATEST(now(), classified_at + interval '1 microsecond') "
                "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
                "AND classified_at = CAST(:at AS timestamptz) "
                "AND labels_pushed_at = classified_at "
                "AND NOT labels_before && CAST(:left AS text[])"
            ), {"aid": account_id, "tid": thread_id, "at": written_at,
                "left": sorted({*mark_done._CONVERSATION_LABELS} - set(gone))})
    except Exception as exc:
        _log.warning("email.stale_label_mark_failed", account_id=account_id,
                     error_type=type(exc).__name__)


async def open_again(account_id: str, act: Any, now: Any) -> None:
    """The label sweep sent labels of *act*, the mail server then refused the
    mailbox, and the newer status *now* owns the thread (task 6797). A label of
    *act* can stay at the server. The next sync would learn it, and the sweep
    takes only an open act. So *now* becomes an open act that replaced the status
    labels of *act*, and a later sweep takes them off.

    - A cleanup label of *act* is not added: a rule can have put it on since.
    - A newer act of the member that is still open keeps its own list too.
    - The stamp names *now*, so a write that is newer again changes nothing.

    The caller read the flag. It is one UPDATE in a transaction of its own."""
    from gateway.routes.email.automation import mark_done

    if now is None:
        return
    ours = {_label_of(act.status), *(act.labels_before or ())}
    old = sorted(ours & {*mark_done._CONVERSATION_LABELS}
                 - {_label_of(now.status), _FOLLOW_UP})
    if not old:
        return
    async with _tenant_session() as db:
        await db.execute(text(f"SET LOCAL lock_timeout = {_MARK_LOCK_MS}"))
        await db.execute(text(
            "UPDATE email_thread_status SET labels_before = ARRAY("
            "  SELECT DISTINCT unnest(CAST(:old AS text[]) || CASE "
            "    WHEN labels_pushed_at = classified_at THEN labels_before END)), "
            "labels_pushed_at = classified_at "
            "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
            "AND classified_at = CAST(:at AS timestamptz)"
        ), {"aid": account_id, "tid": act.thread_id, "old": old,
            "at": now.classified_at})


# ── The verdict of a sync ────────────────────────────────────────────────────

#: The rows of ``:tids`` with an act. ``late``: the LAST write is that act, and
#: its push did not finish, or finished after ``:started``. A read with no known
#: start counts as a new one. ``fresh``: the read began after the push ended.
#: ⚠️ It is not "not late": a later status write ends the act, and the read can
#: still be older than the push. ``after_the_act``: the push did not finish, and
#: the read began after the act, so it can show what the member did since then.
_OPEN_SQL = """
    SELECT s.thread_id, s.status, s.classified_at, s.labels_before,
           s.labels_pushed_at,
           COALESCE(s.labels_pushed_at >= s.classified_at
                AND (s.labels_pushed_at = s.classified_at
                     OR CAST(:started AS timestamptz) < s.labels_pushed_at),
                false) AS late,
           COALESCE(CAST(:started AS timestamptz) >= s.labels_pushed_at,
                    true) AS fresh,
           s.labels_pushed_at = s.classified_at
                AND COALESCE(CAST(:started AS timestamptz) >= s.classified_at,
                             true) AS after_the_act
      FROM email_thread_status s
     WHERE s.account_id = CAST(:aid AS uuid) AND s.thread_id = ANY(:tids)
       AND s.labels_before IS NOT NULL
"""


def _low(labels: Iterable[Any] | None) -> set[str]:
    return {str(lab).strip().lower() for lab in (labels or [])}


def _without(
    changes: list, whole: dict[str, set[str]], hidden: dict[str, set[str]],
    shed: dict[str, set[str]],
) -> list:
    """*changes* as the learner may see them, for :func:`settle_stale`, which
    names the three dicts. A pair with no difference left goes."""
    out = []
    for message, old in changes:
        tid = getattr(message, "thread_id", None)
        now, had = getattr(message, "categories", None) or [], list(old or [])
        if gone := shed.get(tid, set()) - _low(now):
            had = [c for c in had if not _low([c]) & gone]
        if tid in whole:
            # The same labels on both sides make no difference to learn from.
            mute = whole[tid]
            had = [*(c for c in had if not _low([c]) & mute),
                   *(c for c in now if _low([c]) & mute)]
        elif tid in hidden:
            # Only what THIS message wears. A label that it does not wear
            # would read as one that the member took off it.
            had += [c for c in now
                    if _low([c]) & hidden[tid] and not _low([c]) & _low(old)]
        if _low(had) != _low(now):
            out.append((message, had))
    return out


async def settle_stale(
    account_id: str, changes: list, started_at: datetime | None,
) -> list:
    """Take each stale label out of *changes*, the ``(message, old labels)``
    pairs of a sync that started at *started_at*. Returns what the learner may
    learn from. With the flag off it reads nothing and returns *changes*.

    - A third conversation label came back too: the member chose it. The learner
      gets the pairs with no sign of the stale labels.
    - Else the pairs lose their conversation labels, and the local labels go
      right again (:func:`_put_back`). A cleanup label that the act did not
      replace, such as a Newsletter that the member added, still teaches.
    - A cleanup label that the last act took off, and that is gone, teaches no
      exclude. This holds for each thread, also when nothing came back. A
      thread with no local repair needs it at the next sync. It ends when the
      label comes back in a read from after the push (:func:`_forget`).

    The label of the status now is never in ``labels_before``. A fault of the
    read leaves the learner as before."""
    if not changes or not stale_label_on():
        return changes
    from gateway.routes.email.automation import mark_done

    talk = mark_done._CONVERSATION_LOWER
    came: dict[str, set[str]] = {}
    for message, old in changes:
        thread_id = getattr(message, "thread_id", None)
        now, had = _low(getattr(message, "categories", None)), _low(old)
        back = (now - had) & (talk | _CLEANUP_LOWER)
        if thread_id and (back or (had - now) & _CLEANUP_LOWER):
            came.setdefault(thread_id, set()).update(back)
    if not came:
        return changes
    try:
        async with _tenant_session() as db:
            rows = (await db.execute(text(_OPEN_SQL), {
                "aid": account_id, "tids": sorted(came),
                "started": started_at})).fetchall()
    except Exception as exc:
        _log.warning("email.stale_label_read_failed", account_id=account_id,
                     error=str(exc)[:160])
        return changes

    #: ``{thread: the labels that teach nothing}``.
    whole: dict[str, set[str]] = {}
    hidden: dict[str, set[str]] = {}
    #: ``{thread: the cleanup labels that its last act took off}``.
    shed: dict[str, set[str]] = {}
    deadline = time.monotonic() + _REPAIR_TOTAL_S
    left = 0
    #: The rows whose cleanup label is news again. The repairs come first: they
    #: share the time limit, and a label that is wrong in the app is worse.
    news: list[tuple[Any, set[str]]] = []
    for row in rows:
        shed[row.thread_id] = _low(row.labels_before) & _CLEANUP_LOWER
        stale = came[row.thread_id] & _low(row.labels_before)
        if not row.late:
            back = stale & shed[row.thread_id]
            if back and row.fresh:
                news.append((row, back))
            continue
        if not stale:
            continue
        # The label of the status now is no news, and "Follow-up" names no
        # status. So neither is a choice of a third label.
        known = {(_label_of(row.status) or "").lower(), _FOLLOW_UP.lower()}
        if (came[row.thread_id] & talk) - stale - known:
            hidden[row.thread_id] = stale
            continue
        whole[row.thread_id] = talk | stale
        if not await _put_back(
                account_id, row.thread_id, row.classified_at, deadline,
                each=row.after_the_act):
            left += 1
    for row, back in news:
        if time.monotonic() < deadline:
            await _forget(account_id, row, back)
    if whole or hidden:
        _log.info("email.stale_labels", account_id=account_id,
                  threads=len(whole), beside_a_new_one=len(hidden),
                  not_repaired=left)
    return _without(changes, whole, hidden, shed)


async def _forget(account_id: str, row: Any, back: set[str]) -> None:
    """The cleanup labels *back* came back on the thread of *row*, and the
    learner sees them. Take them out of ``labels_before``, so a later removal
    is news again. Best effort: after a fault, or after the time limit of the
    repairs, that removal teaches nothing.

    - Only for an act that is not late, so an open act keeps its list. And only
      for a read that is ``fresh``: an older read shows the label from before
      the act, so nothing came back.
    - ``labels_pushed_at`` names the act. A newer act has another one and wins.
      A status write of a rule leaves it, and changes nothing here.
    - One status row in a transaction of its own, so it is in no lock cycle."""
    try:
        async with _tenant_session() as db:
            await db.execute(text(
                f"SET LOCAL lock_timeout = {_MARK_LOCK_MS}"))
            await db.execute(text(
                "UPDATE email_thread_status "
                "SET labels_before = CAST(:keep AS text[]) "
                "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
                "AND labels_pushed_at = CAST(:at AS timestamptz)"
            ), {"aid": account_id, "tid": row.thread_id,
                "at": row.labels_pushed_at,
                "keep": [lab for lab in row.labels_before
                         if lab.lower() not in back]})
    except Exception as exc:
        _log.warning("email.stale_label_forget_failed", account_id=account_id,
                     error_type=type(exc).__name__)


#: The act of a thread, for a repair of its local labels.
_ACT_SQL = """
    SELECT thread_id, status, reason, classified_at, labels_before,
           labels_pushed_at = classified_at AS open
      FROM email_thread_status
     WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid
"""


async def _act_of(db: Any, account_id: str, thread_id: str) -> Any:
    return (await db.execute(text(_ACT_SQL), {
        "aid": account_id, "tid": thread_id})).fetchone()


async def _repair(db: Any, account_id: str, thread_id: str, act: Any) -> None:
    """Put the labels of *act* on the local rows, which the block holds. A
    cleanup label that the act did not replace stays: the member put it there."""
    from gateway.routes.email.automation import mark_done

    label = _label_of(act.status)
    if not label:
        return
    changes = await mark_done.settle_labels(
        db, account_id, thread_id, label,
        follow_up=act.reason == mark_done.RESTORED_FOLLOW_UP_REASON)
    before = set(act.labels_before or ())
    for change in changes:
        mine = [lab for lab in change.remove
                if lab in CLEANUP_CATEGORIES and lab not in before]
        if mine:
            await db.execute(text(
                "UPDATE email_messages "
                "SET categories = categories || CAST(:labs AS text[]) "
                "WHERE id = CAST(:id AS uuid)"),
                {"id": change.message_id, "labs": mine})


async def _worn(
    db: Any, account_id: str, thread_id: str,
) -> dict[str, frozenset[str]]:
    """``mark_done._mirror_state`` with the cleanup labels too."""
    from gateway.routes.email.automation import mark_done

    names = {*mark_done._CONVERSATION_LABELS, *CLEANUP_CATEGORIES}
    rows = (await db.execute(text(
        "SELECT provider_message_id, categories FROM email_messages "
        "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
        "AND provider_message_id IS NOT NULL "
        "AND LOWER(COALESCE(folder, '')) <> 'drafts'"
    ), {"aid": account_id, "tid": thread_id})).fetchall()
    return {r.provider_message_id: names.intersection(r.categories or [])
            for r in rows}


async def repaired(
    db: Any, account_id: str, thread_id: str, act: Any,
) -> dict[str, frozenset[str]]:
    """The labels of each message (:func:`_worn`) after a repair for the open
    *act*. The block holds the message rows. No write when no message wears a
    label that the act replaced."""
    worn = await _worn(db, account_id, thread_id)
    if not set(act.labels_before or ()) & set().union(*worn.values()):
        return worn
    await _repair(db, account_id, thread_id, act)
    return await _worn(db, account_id, thread_id)


def canon(labels: Iterable[Any]) -> set[str]:
    """*labels* of the mail server as the app compares them. A sync stores
    "Reply" and "To Reply" as "Needs Reply"."""
    from email_ingestion.persist import _canon_categories

    return _low(_canon_categories(sorted(labels)))


def replacement(
    act: Any, worn: Iterable[str], mine: Iterable[str],
) -> tuple[list[str], list[str]]:
    """``(add, remove)`` for ONE message that wears *worn* now. 🔴 It only
    REPLACES: the labels of the act come on where a STATUS label that the act
    replaced is still there. A message with none can be one that the member took
    the label off. *mine*: the labels that this message shows after the act
    (:func:`rows_of`)."""
    from gateway.routes.email.automation import mark_done

    before, have = _low(act.labels_before), canon(worn)
    old = have & before & mark_done._CONVERSATION_LOWER - {_FOLLOW_UP.lower()}
    add = [lab for lab in mine if lab.lower() not in have]
    return (add if old else [],
            [lab for lab in sorted(worn) if canon([lab]) & before])


async def rows_of(
    db: Any, account_id: str, thread_id: str, act: Any,
) -> list[Any]:
    """Each message row of the thread, with ``mine``: the labels that the act
    puts on it.

    - The label of the status: the rows that show it. When no row but a draft
      shows it, also the newest received mail that is not newer than the act.
      With ``EMAIL_MARK_DONE_ORGS`` off, the app can show the label on a draft
      only (``replyzero._reconcile_thread_labels``), and the mail of the other
      person then shows none. A thread with only drafts shows it on a draft with
      the flag on too.
    - "Follow-up", for a move back that restored it: the rows that show it.
      When none does, the newest mail that is no draft, also a sent one, as
      ``mark_done.settle_labels`` does."""
    from gateway.routes.email.automation import mark_done

    rows = [SimpleNamespace(**r._mapping, mine=[]) for r in (await db.execute(text(
        "SELECT id, provider_message_id, categories, "
        "LOWER(COALESCE(folder, '')) = 'drafts' AS draft, "
        "LOWER(COALESCE(folder, '')) = 'sent' AS sent "
        "FROM email_messages "
        "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
        "ORDER BY COALESCE(received_at <= :at, false) DESC, "
        "received_at DESC NULLS LAST"
    ), {"aid": account_id, "tid": thread_id,
        "at": act.classified_at})).fetchall()]
    mails = [r for r in rows if not r.draft]
    received = [r for r in mails if not r.sent] or mails

    def put(label: str, newest: list[Any]) -> None:
        shown = [r for r in rows if label.lower() in _low(r.categories)]
        if not any(not r.draft for r in shown):
            shown += newest[:1]
        for r in shown:
            r.mine.append(label)

    if label := _label_of(act.status):
        put(label, received)
    if act.reason == mark_done.RESTORED_FOLLOW_UP_REASON:
        put(_FOLLOW_UP, mails)
    return rows


async def show_here(db: Any, act: Any, row: Any, after: set[str]) -> None:
    """Take the labels that *act* replaced off the local *row*, and put its own
    labels on where the message wears them (*after*, as :func:`canon` gives)."""
    before, have = _low(act.labels_before), _low(row.categories)
    gone = [c for c in row.categories or [] if c.lower() in before]
    add = [lab for lab in row.mine
           if lab.lower() in after and lab.lower() not in have]
    if gone or add:
        await db.execute(text(
            "UPDATE email_messages SET categories = ARRAY("
            "  SELECT c FROM unnest(categories) AS c "
            "  WHERE NOT (c = ANY(CAST(:gone AS text[])))"
            ") || CAST(:add AS text[]), updated_at = now() "
            "WHERE id = :id"), {"id": row.id, "gone": gone, "add": add})


async def replace_each(
    db: Any, account_id: str, thread_id: str, act: Any,
) -> None:
    """:func:`_repair` that changes only the rows that wear a label that *act*
    replaced. The block holds the rows."""
    for row in await rows_of(db, account_id, thread_id, act):
        add, gone = replacement(act, row.categories or [], row.mine)
        if gone:
            await show_here(db, act, row, _low(add))


def _cleanup_of(act: Any) -> frozenset[str]:
    """The cleanup labels that the open *act* took off. ``converge`` takes them
    off at the mail server too."""
    if act is None or not act.open:
        return frozenset()
    return frozenset(act.labels_before or ()) & frozenset(CLEANUP_CATEGORIES)


async def settle_open(
    db: Any, account_id: str, thread_id: str,
) -> tuple[Any, dict[str, frozenset[str]], frozenset[str]]:
    """What ``mark_done.converge`` sends, with the flag on. A late sync
    can write the label that an OPEN act replaced over the local rows, and
    ``converge`` would then send it to the mail server. This puts the labels of
    the act back first.

    Returns the stamp for :func:`mark_pushed`, the labels of each message
    (``mark_done._mirror_state``), and the cleanup labels to take off each one
    (:func:`_cleanup_of`). The labels are the ones that it checked, or that it
    read while it held the rows, so no sync can write between the two.
    When another writer holds a message row, no repair runs. The labels that
    the act replaced are then left out, and the stamp is None, because that
    push is not the act."""
    from gateway.routes.email.automation import mark_done

    act = await _act_of(db, account_id, thread_id)
    if act is None or not act.open:
        return (getattr(act, "classified_at", None),
                await mark_done._mirror_state(db, account_id, thread_id),
                frozenset())
    talk = frozenset(mark_done._CONVERSATION_LABELS)
    worn = await _worn(db, account_id, thread_id)
    before = frozenset(act.labels_before or ())
    if before & set().union(*worn.values()):
        if not await mark_done._take_thread_rows(db, account_id, thread_id):
            return (None, {pmid: labs & talk - before
                           for pmid, labs in worn.items()}, _cleanup_of(act))
        # A newer act can commit before this block has the rows.
        act = await _act_of(db, account_id, thread_id)
        worn = (await repaired(db, account_id, thread_id, act)
                if act is not None and act.open
                else await _worn(db, account_id, thread_id))
    return (getattr(act, "classified_at", None),
            {pmid: labs & talk for pmid, labs in worn.items()},
            _cleanup_of(act))


async def _put_back(
    account_id: str, thread_id: str, written_at: Any,
    deadline: float = float("inf"), *, each: bool = False,
) -> bool:
    """Put the labels of the act of *written_at* on the LOCAL rows again. The
    mail server hears nothing. A newer write of the status owns the labels, so
    this then does nothing. Best effort: it gives up on a busy thread, and it
    begins no try and no wait that ends after *deadline* (``time.monotonic``). False when
    the labels can still be wrong.

    With *each*, it replaces the old label only where a message wears it
    (:func:`replace_each`). A message with no label can be one that the member
    took the new label off."""
    from gateway.routes.email.automation import mark_done

    busy = False
    try:
        for delay in _REPAIR_DELAYS:
            if time.monotonic() + delay >= deadline:
                break
            if delay:
                await asyncio.sleep(delay)
            async with _tenant_session() as db:
                await db.execute(text(
                    f"SET LOCAL lock_timeout = {_MARK_LOCK_MS}"))
                if not await mark_done._take_thread_rows(
                        db, account_id, thread_id):
                    busy = True
                    continue
                act = await _act_of(db, account_id, thread_id)
                if act is not None and act.classified_at == written_at:
                    await (replace_each if each else _repair)(
                        db, account_id, thread_id, act)
            return True
        if busy:
            _log.info("email.stale_label_rows_busy", account_id=account_id)
    except Exception as exc:
        _log.warning("email.stale_label_repair_failed", account_id=account_id,
                     error=str(exc)[:160])
    return False
