"""Automation · where the acts of a rule write (WS-17 EM-T4a-3 PR 4a).

Spec: ``email_app_master_plan.md`` §10.4.6, "PR 4, the design". One mail runs
through one of two classes, and the code of each act is the same for both:

* :class:`OneBlock`: the caller gives its open block, and each write goes in it
  at once. "Process past emails", the Apply of one mail, retry and approve.
* :class:`RuleRun`: the rules job. The acts run with NO session open.
  :func:`plan_run` reads in the block of the resolver. Each local write after
  an act takes a short block of its own. :meth:`RuleRun.end` writes the rest in
  the final block of the caller.

⚠️ An act of :data:`NOT_REPEATED` starts with :meth:`RuleRun.start`. That block
commits a mark, right before the act and never earlier. So a mark says "this
act may have run", and an act that never started has none. When that block gets
no connection, :class:`RunWaits` ends the run with no stamp, and the next cycle
does the act.

⚠️ :func:`plan_run` runs in the block of the resolver, and that block commits
before the first act. So an ``LLMUnavailable`` of the resolver rolls back no
act (``email-decision-core-apply-raises-no-unavailable``).

⚠️ The folder waits for the final block. The rules job reads the inbox only, so
with an early folder a restart would leave the mail out of the inbox here with
no stamp, and no later run would take it.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from acb_common import db_busy
from gateway.routes.email.automation import mark_done
from gateway.routes.email.automation.label_settle import NO_CONNECTION
from gateway.routes.email.core import (
    _log,
    _rekey,
    _savepoint,
    _tenant_session,
    _trash_message_id,
)
from sqlalchemy import text

#: One local write: it gets the open block.
Step = Callable[[Any], Awaitable[Any]]

#: The actions that a second run must not repeat. A label, a move and a flag
#: are safe to repeat. ``NOTIFY_ME`` has a key of its own.
NOT_REPEATED = frozenset({"REPLY", "DRAFT_EMAIL", "FORWARD", "CALL_WEBHOOK"})

#: The actions that Repair never runs, however the rule reads. It repeats a
#: decision that can be weeks old. A label and a move are safe to repeat. A
#: draft, a send or a WhatsApp message to a stale conversation is not (RE-5).
REPAIR_SKIPS = NOT_REPEATED | {"SEND_EMAIL", "NOTIFY_ME"}

#: The History text of such an action until its run ends. A row that keeps it
#: is of a run that stopped in the middle. The SQL below holds it, so it has no
#: quote and no colon.
RUN_NOT_ENDED = ("This run stopped before the action ended, so its result is "
                 "not known. Check the email, and run the rule again if you "
                 "need it.")
#: The History text of an action that got no database connection, and that has
#: no second chance.
NO_DATABASE = ("The action did not run, because the app was busy. Open the "
               "email and run the rule again.")

_MARKER = json.dumps([{"error": RUN_NOT_ENDED}])

#: True for the audit row (``er``) of a run that stopped in the middle. Repair
#: leaves it out, in work or not. The next run of the mail puts its labels and
#: its moves, so a repair could only undo a later choice of the member. It
#: would also write over the mark, and an act could then run twice.
STOPPED_SQL = f"""COALESCE(er.action_errors @> CAST('{_MARKER}' AS jsonb), FALSE)"""

#: True when the rule of ``er`` has an action that Repair runs. A one-time rule
#: acts on one mail only, so Repair leaves it out (task 7002).
CAN_REPAIR_SQL = f"""EXISTS (SELECT 1 FROM email_actions act
                WHERE act.rule_id = er.rule_id AND act.type NOT IN
                ({", ".join(f"'{t}'" for t in sorted(REPAIR_SKIPS))})
                AND NOT EXISTS (SELECT 1 FROM email_rules once
                WHERE once.id = er.rule_id AND once.one_time))"""


class NotOpened(Exception):
    """A block got no connection twice, so nothing of it ran."""


class RunWaits(Exception):
    """No connection before an act that must not run twice. The act did not
    start, and the next cycle takes the mail again."""


def no_connection(exc: BaseException) -> bool:
    """True when *exc* means "no database connection". The gate or the pool
    stayed full, the server refused the connect, or it closed the connection."""
    return isinstance(exc, NO_CONNECTION) or db_busy.is_db_unavailable(exc)


async def open_twice[T](block: Callable[[Callable[[], None]], Awaitable[T]]) -> T:
    """Run *block*, and once more when its session did not OPEN.

    *block* opens one ``_tenant_session`` and calls its argument first in it.
    ``tenant_session`` connects before it yields. So an error before that call
    means that nothing ran, and a second try is safe for any body. An error
    after it passes up, because an act of the body may be done."""
    for last in (False, True):
        opened: list[bool] = []
        try:
            return await block(partial(opened.append, True))
        except Exception as exc:
            # ``is_db_outage`` also reads a bare socket error. That is legal
            # here only, where nothing but the connect ran.
            if opened or not (no_connection(exc) or db_busy.is_db_outage(exc)):
                raise
            _log.warning("email.rule_block_not_opened", last=last,
                         error_type=type(exc).__name__)
            if last:
                raise NotOpened(
                    f"no database connection ({type(exc).__name__})") from exc
    raise AssertionError("unreachable")


async def own_block[T](step: Callable[[Any], Awaitable[T]]) -> T:
    """Run *step* in a block of its own, by the rule of :func:`open_twice`."""
    async def _block(opened: Callable[[], None]) -> T:
        async with _tenant_session() as db:
            opened()
            return await step(db)

    return await open_twice(_block)


class OneBlock:
    """The writes of one rule on one mail, in the block of the caller."""

    def __init__(self, db: Any, message_id: str, pmid: str) -> None:
        self._db = db
        self.message_id = message_id
        #: The provider id of the mail now. A move can change it.
        self.pmid = pmid

    async def trash_message_id(self, provider: Any) -> str | None:
        return await _trash_message_id(self._db, provider, self.message_id)

    async def write(self, step: Step) -> None:
        """A local write that follows an act."""
        await step(self._db)

    async def moved(self, folder: str, new_id: str | None,
                    also: Step | None = None) -> None:
        """The mail is in *folder* at the provider, under *new_id* when the
        move gave one (Outlook). *also* is a second local write."""
        await self._db.execute(text(
            "UPDATE email_messages SET folder=:f, updated_at=now() WHERE id=:id"
        ), {"id": self.message_id, "f": folder})
        if also is not None:
            await also(self._db)
        if new_id and new_id != self.pmid:
            await _rekey(self._db, self.message_id, self.pmid, new_id)
            self.pmid = new_id

    async def at_end(self, step: Step) -> None:
        """A write that belongs with the audit row."""
        await step(self._db)


@dataclass
class RuleRun:
    """The run of the matched rules on one mail of the rules job. It opens its
    own short blocks, and no block is open while an act runs."""

    account_id: str
    message_id: str
    thread_id: str | None
    #: The provider id of the mail now: from the row, then from each move.
    pmid: str
    #: The folder that the plan block read.
    folder: str | None = None
    trash_id: str | None = None
    #: Another run ended this mail, or the mail is gone. Nothing runs.
    taken: bool = False
    #: ``{rule id: audit row}``: the rows that :meth:`start` wrote.
    marks: dict[str, str] = field(default_factory=dict)
    #: ``{rule id: marks}``: what an earlier run of this mail started.
    stopped: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    #: The audit row of the rule in work, and its marks.
    _row: dict[str, Any] = field(default_factory=dict)
    _errors: list[dict[str, Any]] = field(default_factory=list)
    _version: str = ""
    #: True when another run started an act of the rule in work.
    left_out: bool = False
    #: The id that the row holds, as far as this run knows.
    _stored: str = ""
    #: The ids that this run moved away from. They answer 404 at Outlook.
    _left: set[str] = field(default_factory=set)
    _moved_to: str | None = None
    #: Writes after an act that found no database, for the final block.
    _late: list[Step] = field(default_factory=list)
    _ends: list[Step] = field(default_factory=list)
    #: True while no block could ask the hold after the acts.
    hold_unread: bool = False
    #: The cold check that this mail needs (``senders.ColdCheck``), or None.
    #: No rule matched the mail then (PR 5, item 9).
    cold: Any = None
    #: True when that check found a cold mail (WN-5: it stores no notice).
    cold_found: bool = False

    def __post_init__(self) -> None:
        self._stored = self.pmid

    def actions_of(self, rule: dict[str, Any]) -> list[dict[str, Any]] | None:
        """The actions that this run takes, each with its position in the rule
        (``_at``). An action that must not repeat, and that an earlier run
        started, is not one of them. None when that leaves no action."""
        actions = [{**a, "_at": i} for i, a in enumerate(rule.get("actions") or [])]
        started = self.stopped.get(str(rule.get("id")))
        if not started:
            return actions
        _log.warning("email.rule_acts_not_repeated", account_id=self.account_id,
                     message_id=self.message_id, rule_id=str(rule.get("id")))
        version = _version(rule)
        return [a for a in actions if a.get("type") not in NOT_REPEATED
                or not any(_blocks(m, a, version) for m in started)] or None

    async def begin(self, rule: dict[str, Any], row: dict[str, Any]) -> None:
        """The next *rule*, with its audit row. A rule after the first one reads
        the id of the mail again. A webhook, a draft and ``NOTIFY_ME`` read no
        row, and a sync can change the id while they run."""
        first = not self._row
        self._row, self._errors, self.left_out = row, [], False
        self._version = _version(rule)
        if not first:
            await self._now(None)

    async def start(self, action: dict[str, Any]) -> bool:
        """Commit the mark of an *action* of :data:`NOT_REPEATED`, right before
        it runs. False when another run started it or ended the mail. Raises
        :class:`RunWaits` when the database gave no connection."""
        rid, mark = str(self._row["rid"]), _mark(action, self._version)

        async def _block(db: Any) -> tuple[str, str] | None:
            mail = await _lock_mail(db, self.account_id, self.message_id)
            if mail is None:
                return None
            for eid, rule_id, marks in await _started(
                    db, self.account_id, self.message_id):
                if rule_id == rid and eid != self.marks.get(rid) and any(
                        _blocks(m, action, self._version) for m in marks):
                    return None
            row = {**self._row, "pmid": self.pmid, "status": "FAILED",
                   "acts": "[]", "aerr": json.dumps([*self._errors, mark])}
            return (await log_execution(db, row, self.marks.get(rid)),
                    mail.provider_message_id)

        try:
            got = await own_block(_block)
        except Exception as exc:
            if isinstance(exc, NotOpened) or no_connection(exc):
                raise RunWaits(str(exc)) from exc
            raise
        if got is None:
            self.left_out = True
            return False
        self.marks[rid] = got[0]
        self._errors.append(mark)
        self._adopt(got[1])
        return True

    async def still_there[T](
        self, check: Callable[[Any], Awaitable[T | None]],
    ) -> T | None:
        """Look at the mail again after a model call, and right before the first
        act: None when another run ended it, when it left the folder of the plan
        block, when the member marked its thread done (a held thread), or when
        *check* gives None. Raises :class:`RunWaits` when the
        database gave no connection."""
        async def _block(db: Any) -> tuple[T, str] | None:
            mail = await _lock_mail(db, self.account_id, self.message_id)
            if mail is None or mail.folder != self.folder \
                    or await mark_done.thread_is_held(
                        db, self.account_id, self.thread_id):
                return None
            got = await check(db)
            return None if got is None else (got, mail.provider_message_id)

        try:
            seen = await own_block(_block)
        except Exception as exc:
            if isinstance(exc, NotOpened) or no_connection(exc):
                raise RunWaits(str(exc)) from exc
            raise
        if seen is None:
            return None
        self._adopt(seen[1])
        return seen[0]

    def restored(self, new_id: str | None) -> None:
        """The restore of the conversation brought this mail back to the inbox,
        under *new_id* when the move gave one (PR 5, item 10)."""
        self.folder = "inbox"
        if new_id and new_id != self.pmid:
            self._left.add(self.pmid)
            self.pmid = new_id

    async def release(self, action: dict[str, Any], also: Step | None = None) -> None:
        """Take back the mark of :meth:`start`, for an act that did not run.
        When this fails too, the mark stays and no later run does the act.
        *also* is a second write that lands with it, or not at all."""
        rid = str(self._row["rid"])
        left = list(self._errors)
        left.remove(_mark(action, self._version))

        async def _block(db: Any) -> None:
            if also is not None:
                await also(db)
            if left:
                await log_execution(
                    db, {**self._row, "pmid": self.pmid, "status": "FAILED",
                         "acts": "[]", "aerr": json.dumps(left)}, self.marks[rid])
            else:
                await db.execute(text(
                    "DELETE FROM email_executed_rules WHERE id = :eid"
                ), {"eid": self.marks[rid]})

        try:
            await own_block(_block)
        except Exception as exc:
            _log.error("email.rule_act_lost", account_id=self.account_id,
                       message_id=self.message_id, rule_id=rid, action=action.get("type"),
                       error_type=type(exc).__name__)

    async def wait(self, provider: Any) -> None:
        """The run ends with no stamp (:class:`RunWaits`). Store the id of a
        move that has none yet, because the next run needs it, and ask the
        hold, because the acts so far may have put a label."""
        if self._stored != self.pmid:
            await self._now(None)
        await self.recheck_hold(provider)

    async def trash_message_id(self, provider: Any) -> str | None:
        return self.trash_id

    async def write(self, step: Step) -> None:
        if not await self._now(step):
            self._late.append(step)

    async def moved(self, folder: str, new_id: str | None,
                    also: Step | None = None) -> None:
        """As :meth:`OneBlock.moved`, but the folder waits for :meth:`end`."""
        self._moved_to = folder
        if new_id and new_id != self.pmid:
            self._left.add(self.pmid)
            self._left.discard(new_id)
            self.pmid = new_id
        elif also is None:
            return
        if not await self._now(also) and also is not None:
            self._late.append(also)

    async def at_end(self, step: Step) -> None:
        self._ends.append(step)

    async def _now(self, step: Step | None) -> bool:
        """Write *step* and a new id in one short block. False when it failed.
        The act is done at the provider by then, so a failure here never fails
        the act: the write waits for the final block."""
        async def _block(db: Any) -> str | None:
            if step is not None:
                await step(db)
            return await self._store_id(db)

        try:
            self._adopt(await own_block(_block))
        except Exception as exc:
            _log.warning("email.rule_write_waits", account_id=self.account_id,
                         message_id=self.message_id, error_type=type(exc).__name__)
            return False
        return True

    def _adopt(self, held: str | None) -> None:
        """Take the id that the row holds now: ours, or the newer one of
        another writer. An id that this run moved away from is dead."""
        if held:
            self._stored = held
            if held not in self._left:
                self.pmid = held

    async def _store_id(self, db: Any) -> str | None:
        """Store the id of the last move, and return the id of the row. The row
        keeps its old id when a sync gave the new one to another row."""
        if self._stored != self.pmid:
            await _rekey(db, self.message_id, self._stored, self.pmid)
        return (await db.execute(text(
            "SELECT provider_message_id FROM email_messages WHERE id = :id"
        ), {"id": self.message_id})).scalar()

    async def recheck_hold(self, provider: Any) -> None:
        """Ask the hold again after the last act (task 3995, D6). Each step of
        it is safe to repeat. With no database, the final block sets the local
        labels, and the caller asks again after it for the mail server."""
        for last in (False, True):
            try:
                await mark_done.recheck_in_own_block(
                    provider, self.account_id, [self.thread_id or ""])
                self.hold_unread = False
                return
            except Exception as exc:
                if not last and no_connection(exc):
                    continue
                self.hold_unread = True
                _log.warning("email.rule_hold_unread", account_id=self.account_id,
                             message_id=self.message_id,
                             error_type=type(exc).__name__)
                return

    async def end(self, db: Any) -> None:
        """The final block, before the projection and the stamp. It changes
        nothing in this object, so the caller can run it again."""
        if self._stored != self.pmid:
            await self._store_id(db)
        if self._moved_to is not None:
            # A move by the member during the run wins.
            await db.execute(text(
                "UPDATE email_messages SET folder = :f, updated_at = now() "
                "WHERE id = :id AND folder IS NOT DISTINCT FROM CAST(:was AS text)"
            ), {"id": self.message_id, "f": self._moved_to, "was": self.folder})
        for step in self._late:
            try:
                async with _savepoint(db):
                    await step(db)
            except Exception as exc:
                # It failed twice. The next sync reads it from the provider.
                _log.warning("email.rule_write_lost", account_id=self.account_id,
                             message_id=self.message_id,
                             error_type=type(exc).__name__)
        if self._late or self.hold_unread:
            await mark_done.recheck_after_io(
                db, None, self.account_id, [self.thread_id or ""])
        for step in self._ends:
            await step(db)


def _version(rule: dict[str, Any]) -> str:
    """A hash of the actions of *rule*, in their order. An edit writes the
    actions again, and a position of the old rule then names nothing."""
    actions = [{k: v for k, v in a.items() if k not in ("id", "_at")}
               for a in rule.get("actions") or []]
    return hashlib.sha256(json.dumps(
        actions, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _mark(action: dict[str, Any], version: str) -> dict[str, Any]:
    """The mark of one action. The type alone is not enough: a rule can have
    two forwards."""
    return {"type": action.get("type"), "error": RUN_NOT_ENDED,
            "at": action.get("_at"), "of": version}


def _blocks(mark: dict[str, Any], action: dict[str, Any], version: str) -> bool:
    """True when *mark* says that *action* may have run. *action* is one of
    :data:`NOT_REPEATED`.

    In doubt it is True, because a lost act is better than a second send. The
    member can edit the rule between two runs. No position is sure then, so the
    mark blocks each such action of the rule. A mark with no position blocks
    its type."""
    if mark.get("at") is None:
        return mark.get("type") == action.get("type")
    if mark.get("of") != version:
        return True
    return (mark["type"], mark["at"]) == (action.get("type"), action.get("_at"))


async def _lock_mail(db: Any, account_id: str, message_id: str) -> Any:
    """Lock the mail row, and read its id and folder. None when another run
    ended the mail, or when it is gone."""
    return (await db.execute(text(
        "SELECT provider_message_id, folder FROM email_messages "
        "WHERE id = :id AND account_id = :aid AND rules_processed_at IS NULL "
        "FOR UPDATE"
    ), {"id": message_id, "aid": account_id})).fetchone()


async def _started(
    db: Any, account_id: str, message_id: str,
) -> list[tuple[str, str, list[dict[str, Any]]]]:
    """``(audit row, rule, marks)`` of each run on this mail that has a mark."""
    rows = (await db.execute(text(
        "SELECT id, rule_id, action_errors FROM email_executed_rules "
        "WHERE account_id = :aid AND message_id = :mid AND rule_id IS NOT NULL "
        "AND action_errors @> CAST(:marker AS jsonb)"
    ), {"aid": account_id, "mid": message_id, "marker": _MARKER})).fetchall()
    out = []
    for x in rows:
        errors = x.action_errors if isinstance(x.action_errors, list) \
            else json.loads(x.action_errors or "[]")
        out.append((str(x.id), str(x.rule_id), [
            e for e in errors if e.get("error") == RUN_NOT_ENDED]))
    return out


async def plan_run(
    db: Any, provider: Any, account_id: str, r: Any,
    matches: list[dict[str, Any]],
) -> RuleRun:
    """The plan of *matches* on the mail *r*, in the block of the resolver. It
    reads the mail as it is now, and the marks of a run that stopped. It writes
    nothing: :meth:`RuleRun.start` writes each mark, with the same lock."""
    message_id = str(r.id)
    row = await _lock_mail(db, account_id, message_id)
    if row is None:
        _log.info("email.rule_run_skipped", account_id=account_id,
                  message_id=message_id)
        return RuleRun(account_id, message_id, r.thread_id,
                       r.provider_message_id, taken=True)
    run = RuleRun(
        account_id, message_id, r.thread_id,
        getattr(row, "provider_message_id", None) or r.provider_message_id,
        folder=getattr(row, "folder", None))
    kinds = {a.get("type") for m in matches for a in m["rule"].get("actions") or []}
    if "TRASH" in kinds:
        run.trash_id = await _trash_message_id(db, provider, message_id)
    if kinds & NOT_REPEATED:
        for _eid, rule_id, marks in await _started(db, account_id, message_id):
            run.stopped.setdefault(rule_id, []).extend(marks)
    return run


def execution_row(
    account_id: str, r: Any, frm: dict[str, Any], match: dict[str, Any], *,
    pmid: str, status: str, actions: list[str], errors: list[dict[str, Any]],
    reason: str | None = None, automated: bool = True,
) -> dict[str, Any]:
    """The values of one ``email_executed_rules`` row of a rule."""
    rule = match["rule"]
    return {
        "aid": account_id, "rid": rule["id"], "rname": rule["name"],
        "mid": str(r.id), "pmid": pmid, "tid": r.thread_id,
        "subj": r.subject or "", "frm": frm.get("email", ""),
        "status": status, "automated": automated, "acts": json.dumps(actions),
        "reason": reason or match["reason"], "msrc": match.get("source"),
        "aerr": json.dumps(errors)}


async def log_execution(db: Any, row: dict[str, Any], mark: str | None = None) -> str:
    """Write the audit row of a rule, or change the row *mark* of its run. The
    member can delete the mail during a run, so the row then names no mail."""
    if mark is not None:
        await db.execute(text(
            "UPDATE email_executed_rules SET status = :status, "
            "actions_taken = :acts, action_errors = CAST(:aerr AS JSONB), "
            "reason = :reason, provider_message_id = :pmid WHERE id = :eid"
        ), {"eid": mark, **{k: row[k] for k in (
            "status", "acts", "aerr", "reason", "pmid")}})
        return mark
    return str((await db.execute(text(
        """INSERT INTO email_executed_rules
             (account_id, rule_id, rule_name, message_id, provider_message_id,
              thread_id, subject, from_address, status, automated, actions_taken,
              reason, match_source, action_errors)
           VALUES (:aid, :rid, :rname,
                   (SELECT id FROM email_messages WHERE id = :mid), :pmid, :tid,
                   :subj, :frm, :status, :automated, :acts, :reason, :msrc,
                   CAST(:aerr AS JSONB))
           RETURNING id"""
    ), row)).scalar())
