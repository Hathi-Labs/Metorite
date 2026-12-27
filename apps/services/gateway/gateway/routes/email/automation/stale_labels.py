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
- An automated write (a rule, the reply job, the backfill) moves an act that is
  still open to its own time (:func:`carry_sql`). It can keep a Done, or write a
  new status: the old label can still be at the mail server in both cases. A
  whole act ends there. The label learner ends an open act too, and it repairs
  the mail server itself (:func:`may_wear`).
- ``labels_act_at`` is the time of the act (:func:`act_time_sql`). That write
  moves ``classified_at``, and the app must still know which mail came after the
  act. It counts only while the other two do.

**The verdict** (:func:`settle_stale`). A label that came back is stale only
when it is in ``labels_before``, on a mail that did not come after the act, AND
the push did not finish or the sync started before its end. So a third label always wins, and so does the old label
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

#: The waits, in seconds, between the tries of :func:`open_again`. Each try
#: waits for the status row too, so all of them take 15 s at most.
_OPEN_DELAYS: tuple[float, ...] = (0, 1, 2, 4)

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

    ⚠️ Never write the three columns with a second UPDATE in the same transaction.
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
              "labels_pushed_at = now(), labels_act_at = now()"),
        cols=", labels_before, labels_pushed_at, labels_act_at",
        vals=", CAST(:labels_before AS text[]), now(), now()",
        params={"labels_before": sorted(before - keep)},
        written_at=None if earlier else now.at)


def act_time_sql(s: str) -> str:
    """The time of the act of the status row *s* (task 6797): the mails that came
    after it wear no label that the act replaced. It counts while the act does.
    ``classified_at`` is the time of the last WRITE, and an automated write over an
    open act moves it (:func:`carry_sql`). NULL is an act from before the column,
    and then the two are one.

    An older version of the code writes an act and leaves the column. ⚠️ Nothing
    stored tells that act from one that a job carried, so the flag goes off
    before a rollback to such a version (§6.6)."""
    return (f"CASE WHEN {s}.labels_pushed_at >= {s}.classified_at "
            f"THEN COALESCE({s}.labels_act_at, {s}.classified_at) "
            f"ELSE {s}.classified_at END")


def carry_sql(status_expr: str, classified_expr: str) -> str:
    """The SET clause of the status upsert of an automated write (the rules, the
    backfill, the reply job). Empty with the flag off. *status_expr* and
    *classified_expr* are what the statement stores.

    The write sets a new ``classified_at``, and that would end the act. While the
    act is open, the mail server can still show a label that it replaced, and no
    sync may learn that label over the new status. So an act that is still open
    takes the same time in the same statement, and it stays open. It does not
    name ``labels_act_at``, so that is still the time of the act.

    - A write that keeps the Done of the act changes the time only.
    - A new status (task 6905) takes its own label out of the list, and "Follow-up"
      when the thread waits for a reply, as :func:`before_act` does. When no label
      is left, the act ends. The label step of the job then repairs the mail
      server and closes it (``label_settle.push_carried``), or a later sweep does.

    A WHOLE act ends. The end of its push would be older than the new time, and
    a made-up later one would hide a label that the member set in the mail
    client since then. The cost: a sync that started before the end of the
    push, and that stores after this write, still undoes the status."""
    if not stale_label_on():
        return ""
    from gateway.routes.email.automation import mark_done

    s = "email_thread_status"
    whens = " ".join(
        f"WHEN '{status}' THEN ARRAY['{label}'"
        + (f", '{_FOLLOW_UP}']" if label == "Awaiting Reply" else "]")
        for status, label in {**mark_done._RESTORE_LABELS, "DONE": "Done"}.items())
    left = (f"ARRAY(SELECT lab FROM unnest({s}.labels_before) AS lab "
            f"WHERE lab <> ALL(CASE ({status_expr}) {whens} ELSE '{{}}' END))")
    opened = f"{s}.labels_pushed_at = {s}.classified_at"
    kept = f"{s}.status = 'DONE' AND ({status_expr}) = 'DONE'"
    return (f",\n             labels_pushed_at = CASE WHEN {opened} "
            f"AND ({kept} OR cardinality({left}) > 0) "
            f"THEN {classified_expr} ELSE {s}.labels_pushed_at END,"
            f"\n             labels_before = CASE WHEN {opened} "
            f"AND NOT ({kept}) AND cardinality({left}) > 0 "
            f"THEN {left} ELSE {s}.labels_before END")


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
        #: Each refusal, for the sweep: one can name the whole mailbox.
        self.faults: list[Exception] = []
        #: The messages that took the last call that named them.
        self.told: set[str] = set()

    async def set_labels(
        self, pmid: str, add: list[str] | None = None,
        remove: list[str] | None = None,
    ) -> None:
        try:
            await self._provider.set_labels(pmid, add=add, remove=remove)
        except Exception as exc:
            self.report.refused += 1
            self.faults.append(exc)
            self.told.discard(pmid)
            raise
        self.told.add(pmid)
        self.report.removed.update(remove or ())
        self.report.worn.update(add or ())


async def mark_pushed(
    account_id: str, thread_id: str, written_at: Any,
    gone: Iterable[str] | None, *, ended_at: Any = None,
) -> None:
    """The push of the act of *written_at* ended. *gone* is
    :meth:`PushReport.gone`. Call it with no session open, after the last
    provider call. Best effort. With the flag off it opens no session.

    - The stamp: a newer act has another ``classified_at``, so the late push of
      an older act marks nothing.
    - The proof: each conversation label of ``labels_before`` must be gone. The
      cleanup labels are not asked: they say nothing about the status.
    - *ended_at*: a time of the database after the last provider call. A caller
      that did other work since then gives it. Else it is the time of now."""
    if written_at is None or gone is None or not stale_label_on():
        return
    from gateway.routes.email.automation import mark_done

    try:
        async with _tenant_session() as db:
            await db.execute(text(
                f"SET LOCAL lock_timeout = {_MARK_LOCK_MS}"))
            await db.execute(text(
                "UPDATE email_thread_status SET labels_pushed_at = "
                "GREATEST(COALESCE(CAST(:ended AS timestamptz), now()), "
                "classified_at + interval '1 microsecond') "
                "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
                "AND classified_at = CAST(:at AS timestamptz) "
                "AND labels_pushed_at = classified_at "
                "AND NOT labels_before && CAST(:left AS text[])"
            ), {"aid": account_id, "tid": thread_id, "at": written_at,
                "ended": ended_at, "left": sorted({*mark_done._CONVERSATION_LABELS} - set(gone))})
    except Exception as exc:
        _log.warning("email.stale_label_mark_failed", account_id=account_id,
                     error_type=type(exc).__name__)


async def open_again(account_id: str, act: Any, *, opened: Any = None) -> Any:
    """The label sweep sent labels of *act*, and a newer status owns the thread
    now (task 6797). A label of *act* can stay at the server when the repair of
    the caller fails. The next sync could learn it, and the sweep takes only an
    open act. So the newer status becomes an open act that replaced the status
    labels of *act*. A push that no message refuses closes it again.

    The label learner calls it too, when its repair is refused or cannot start
    (task 6778). *act* then names the thread and the replaced labels only.

    Returns the stamp of the status that is open now, or None. A caller that
    calls it again gives that as *opened*. A push can have closed that status in
    between, and with the same stamp it keeps its list.

    - It reads the status under the lock, so it opens the newest one.
    - The label of the status now is not in the list, and no cleanup label is: a
      rule can have put it on since. "Follow-up" names no status. ⚠️ So a newer
      act that was whole loses its cleanup labels (a known limit, §6.6). A status
      that is open keeps its list, also one that a job carried on.
    - A label that the app still shows is not in the list. Its label step comes
      later than the sends of the caller, or the write brings no label at all
      (Auto-run off), and the app and the server then agree.
    - A newer act of the member that is still open keeps its own list too. Its
      own time stays (:func:`act_time_sql`), also when a rule kept it since.

    The caller read the flag. It never raises: after :data:`_OPEN_DELAYS` the
    newer status stays as it is, and the log names the mailbox."""
    from gateway.routes.email.automation import mark_done

    ours = {_label_of(act.status), *(act.labels_before or ())}
    ours &= {*mark_done._CONVERSATION_LABELS} - {_FOLLOW_UP}
    for delay in _OPEN_DELAYS:
        if delay:
            await asyncio.sleep(delay)
        try:
            async with _tenant_session() as db:
                await db.execute(text(
                    f"SET LOCAL lock_timeout = {_MARK_LOCK_MS}"))
                now = (await db.execute(
                    text(f"{_ACT_SQL} FOR NO KEY UPDATE"),
                    {"aid": account_id, "tid": act.thread_id})).fetchone()
                if now is None:
                    return None
                worn = await _worn(db, account_id, act.thread_id)
                old = ours.difference({_label_of(now.status)}, *worn.values())
                if not old:
                    return now.classified_at if now.open else None
                keep = (set(now.labels_before or ())
                        if now.open or now.classified_at == opened else set())
                await db.execute(text(
                    "UPDATE email_thread_status SET labels_pushed_at = "
                    "classified_at, labels_before = CAST(:old AS text[]), "
                    f"labels_act_at = {act_time_sql('email_thread_status')} "
                    "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid"
                ), {"aid": account_id, "tid": act.thread_id,
                    "old": sorted(old | keep)})
            return now.classified_at
        except Exception as exc:
            why = type(exc).__name__
    _log.warning("email.stale_label_not_opened", account_id=account_id,
                 thread_id=act.thread_id, error_type=why)
    return None


# ── The verdict of a sync ────────────────────────────────────────────────────

#: The rows of ``:tids`` with an act. ``late``: the LAST write is that act, and
#: its push did not finish, or finished after ``:started``. A read with no known
#: start counts as a new one. ``fresh``: the read began after the push ended.
#: ⚠️ It is not "not late": a later status write ends the act, and the read can
#: still be older than the push. ``after_the_act``: the push did not finish, and
#: the read began after the act, so it can show what the member did since then.
#: ``newer``: the mails that came after the act, by provider id. An act
#: replaced no label on them (:func:`rows_of` has the same test).
_OPEN_SQL = f"""
    SELECT s.thread_id, s.status, s.classified_at, s.labels_before,
           s.labels_pushed_at,
           COALESCE(s.labels_pushed_at >= s.classified_at
                AND (s.labels_pushed_at = s.classified_at
                     OR CAST(:started AS timestamptz) < s.labels_pushed_at),
                false) AS late,
           COALESCE(CAST(:started AS timestamptz) >= s.labels_pushed_at,
                    true) AS fresh,
           s.labels_pushed_at = s.classified_at
                AND COALESCE(CAST(:started AS timestamptz) >= {act_time_sql("s")},
                             true) AS after_the_act,
           ARRAY(SELECT m.provider_message_id FROM email_messages m
                  WHERE m.account_id = s.account_id
                    AND m.thread_id = s.thread_id
                    AND m.created_at > {act_time_sql("s")}
                    AND m.received_at > {act_time_sql("s")}) AS newer
      FROM email_thread_status s
     WHERE s.account_id = CAST(:aid AS uuid) AND s.thread_id = ANY(:tids)
       AND s.labels_before IS NOT NULL
"""


def _low(labels: Iterable[Any] | None) -> set[str]:
    return {str(lab).strip().lower() for lab in (labels or [])}


def _without(
    changes: list, whole: dict[str, set[str]], hidden: dict[str, set[str]],
    shed: dict[str, set[str]], newer: set[str],
) -> list:
    """*changes* as the learner may see them, for :func:`settle_stale`, which
    names the three dicts and *newer*. A pair with no difference left goes."""
    out = []
    for message, old in changes:
        tid = getattr(message, "thread_id", None)
        if _pmid_of(message) in newer:
            out.append((message, old))
            continue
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


def _pmid_of(message: Any) -> str:
    return str(getattr(message, "provider_message_id", None) or "")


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
    - A mail that came after the act teaches each change (task 6797). The act
      replaced no label on it, so a label there is a choice of the member, or a
      rule put it on a moment ago. Without the act, the learner takes it too.

    The label of the status now is never in ``labels_before``. A fault of the
    read leaves the learner as before."""
    if not changes or not stale_label_on():
        return changes
    from gateway.routes.email.automation import mark_done

    talk = mark_done._CONVERSATION_LOWER
    came: dict[str, dict[str, set[str]]] = {}
    for message, old in changes:
        thread_id = getattr(message, "thread_id", None)
        now, had = _low(getattr(message, "categories", None)), _low(old)
        back = (now - had) & (talk | _CLEANUP_LOWER)
        if thread_id and (back or (had - now) & _CLEANUP_LOWER):
            came.setdefault(thread_id, {}).setdefault(
                _pmid_of(message), set()).update(back)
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
    newer = {pmid for row in rows for pmid in row.newer}
    #: The rows whose cleanup label is news again. The repairs come first: they
    #: share the time limit, and a label that is wrong in the app is worse.
    news: list[tuple[Any, set[str]]] = []
    for row in rows:
        shed[row.thread_id] = _low(row.labels_before) & _CLEANUP_LOWER
        back_on = came[row.thread_id]
        came_old = set().union(*(b for p, b in back_on.items() if p not in newer))
        stale = came_old & _low(row.labels_before)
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
        if (came_old - stale) & talk - known:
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
    return _without(changes, whole, hidden, shed, newer)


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
_ACT_SQL = f"""
    SELECT thread_id, status, reason, classified_at, labels_before,
           labels_pushed_at = classified_at AS open,
           {act_time_sql("email_thread_status")} AS act_at
      FROM email_thread_status
     WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid
"""


def _new_status_over(act: Any) -> bool:
    """True when a job wrote a new status over the open *act* (:func:`carry_sql`),
    and not a Done that it kept. The time of the act is then older. ⚠️ Nothing stored
    tells a NEW Done of a job from a kept one, so a Done is never one here (a known
    limit, §6.6)."""
    return (act.open and act.status != "DONE"
            and act.act_at != act.classified_at)


async def _act_of(db: Any, account_id: str, thread_id: str) -> Any:
    """The status row of the thread, for a repair. Under a new status of a job
    (task 6905) the list holds no cleanup label. The job decides about those, and
    a rule can have put one on since. The stored list keeps them, because the
    verdict of a sync asks them (``shed`` in :func:`settle_stale`)."""
    row = (await db.execute(text(_ACT_SQL), {
        "aid": account_id, "tid": thread_id})).fetchone()
    if row is None or not _new_status_over(row):
        return row
    return SimpleNamespace(**{**row._mapping, "labels_before": [
        lab for lab in row.labels_before or () if lab not in CLEANUP_CATEGORIES]})


async def may_wear(
    db: Any, account_id: str, thread_id: str,
) -> tuple[set[str], set[str]] | None:
    """What an open act leaves at the mail server when a write that is no act
    ends it (the label learner): the messages that the act changed, by provider
    id, and the status labels that they can still wear there, with the old names
    ("Reply" for "Needs Reply"). None when no act is open. With the flag off it
    reads nothing."""
    if not stale_label_on():
        return None
    from gateway.routes.email.automation import mark_done

    act = await _act_of(db, account_id, thread_id)
    if act is None or not act.open:
        return None
    return ({r.provider_message_id
             for r in await rows_of(db, account_id, thread_id, act)
             if not r.after_act},
            {lab for lab in mark_done._CONVERSATION_LABELS
             if canon([lab]) & _low(act.labels_before)})


async def _repair(db: Any, account_id: str, thread_id: str, act: Any) -> None:
    """Put the labels of *act* on the local rows, which the block holds. A
    cleanup label that the act did not replace stays: the member put it there."""
    from gateway.routes.email.automation import mark_done

    label = _label_of(act.status)
    if not label:
        return
    changes = await mark_done.settle_labels(
        db, account_id, thread_id, label, told=False,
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
    db: Any, account_id: str, thread_id: str, act: Any, *, each: bool = False,
) -> dict[str, frozenset[str]]:
    """The labels of each message (:func:`_worn`) after a repair for the open
    *act*. The block holds the message rows. No write when no message wears a
    label that the act replaced. *each* is the one of :func:`_put_back`."""
    worn = await _worn(db, account_id, thread_id)
    if not set(act.labels_before or ()) & set().union(*worn.values()):
        return worn
    await (replace_each if each else _repair)(db, account_id, thread_id, act)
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
    puts on it. ``after_act``: the mail came after the act, so the act replaced
    no label on it. Outlook stores a moved mail as a new row with its old
    ``received_at``, so that time and ``created_at`` count both.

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
        "LOWER(COALESCE(folder, '')) = 'sent' AS sent, "
        "COALESCE(created_at > :at AND received_at > :at, false) AS after_act "
        "FROM email_messages "
        "WHERE account_id = CAST(:aid AS uuid) AND thread_id = :tid "
        "ORDER BY COALESCE(received_at <= :at, false) DESC, "
        "received_at DESC NULLS LAST"
    ), {"aid": account_id, "tid": thread_id,
        "at": act.act_at})).fetchall()]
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


async def show_more(
    db: Any, account_id: str, labels: dict[str, list[str]],
) -> None:
    """Add *labels*, ``{provider id: labels}``, to the local rows that do not show
    them. The block holds the rows."""
    for pmid, add in labels.items():
        await db.execute(text(
            "UPDATE email_messages SET categories = COALESCE(categories, '{}') "
            "|| CAST(:add AS text[]), updated_at = now() "
            "WHERE account_id = CAST(:aid AS uuid) "
            "AND provider_message_id = :pmid "
            "AND NOT COALESCE(categories, '{}') && CAST(:add AS text[])"
        ), {"aid": account_id, "pmid": pmid, "add": add})


async def replace_each(
    db: Any, account_id: str, thread_id: str, act: Any,
) -> None:
    """:func:`_repair` that changes only the rows that wear a label that *act*
    replaced. The block holds the rows. A mail that came after the act stays."""
    for row in await rows_of(db, account_id, thread_id, act):
        if row.after_act:
            continue
        add, gone = replacement(act, row.categories or [], row.mine)
        if gone:
            await show_here(db, act, row, _low(add))


def _cleanup_of(act: Any) -> frozenset[str]:
    """The cleanup labels that the open *act* took off, and "Follow-up".
    ``converge`` takes them off at the mail server too, and it leaves a note of
    them (``own_labels``)."""
    if act is None or not act.open:
        return frozenset()
    return frozenset(act.labels_before or ()) & {*CLEANUP_CATEGORIES, _FOLLOW_UP}


async def settle_open(
    db: Any, account_id: str, thread_id: str, *, each: bool = False,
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
    push is not the act.

    *each*: the caller sends to some messages only. The repair then leaves a mail
    that came after the act (:func:`replace_each`). A rule can have put a label
    on it, and the mail server would not hear of a change here. It is the same
    after a job wrote a new status over the act (:func:`_new_status_over`)."""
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
        worn = (await repaired(db, account_id, thread_id, act,
                               each=each or _new_status_over(act))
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
