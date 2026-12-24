"""Automation · where the acts of a rule write (WS-17 EM-T4a-3 PR 4a).

Spec: ``email_app_master_plan.md`` §10.4.6, "PR 4, the design". One mail runs
through one of two classes, and the code of each act is the same for both:

* :class:`OneBlock`: the caller gives its open block, and each write goes in it
  at once. "Process past emails", the Apply of one mail, retry and approve.
* :class:`RuleRun`: the rules job. The acts run with NO session open.
  :func:`plan_run` reads and marks in the block of the resolver. Each local
  write after an act takes a short block of its own. :meth:`RuleRun.end` writes
  the rest in the final block of the caller.

⚠️ :func:`plan_run` runs in the block of the resolver, and that block commits
before the first act. So an ``LLMUnavailable`` of the resolver rolls back no
act (``email-decision-core-apply-raises-no-unavailable``).

⚠️ The folder waits for the final block. The rules job reads the inbox only, so
with an early folder a restart would leave the mail out of the inbox here with
no stamp, and no later run would take it.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from gateway.routes.email.automation import mark_done
from gateway.routes.email.automation.label_settle import once_more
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

#: The History text of such an action until its run ends. A row that keeps it
#: is of a run that stopped in the middle. The SQL below holds it, so it has no
#: quote and no colon.
RUN_NOT_ENDED = ("Metorite stopped before this action ended, so its result is "
                 "not known. Check the email, and run the rule again if you "
                 "need it.")
#: The History text of an action that got no database connection.
NO_DATABASE = ("The action did not run, because Metorite was busy. Open the "
               "email and run the rule again.")

_MARKER = json.dumps([{"error": RUN_NOT_ENDED}])

#: True for a run (``er``) that the rules job still owns: its mail (``em``) is
#: in the inbox with no stamp, so the next cycle takes it. Repair and the count
#: "repairable" of Analytics both leave it out.
IN_WORK_SQL = f"""COALESCE(er.action_errors @> CAST('{_MARKER}' AS jsonb)
                AND em.rules_processed_at IS NULL
                AND LOWER(em.folder) = 'inbox', FALSE)"""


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
    #: ``{rule id: audit row}``: the rows that the plan block wrote.
    marks: dict[str, str] = field(default_factory=dict)
    #: The rules whose run on this mail stopped in the middle.
    stopped: frozenset[str] = frozenset()
    #: The id that the row holds, as far as this run knows.
    _stored: str = ""
    #: The ids that this run moved away from. They answer 404 at Outlook.
    _left: set[str] = field(default_factory=set)
    _moved_to: str | None = None
    #: Writes after an act that found no database, for the final block.
    _late: list[Step] = field(default_factory=list)
    _ends: list[Step] = field(default_factory=list)
    _hold_unread: bool = False

    def __post_init__(self) -> None:
        self._stored = self.pmid

    def actions_of(self, rule: dict[str, Any]) -> list[dict[str, Any]] | None:
        """The actions that this run takes. A rule whose earlier run stopped
        keeps only the ones that are safe to repeat. None when none is left."""
        actions = rule.get("actions") or []
        if str(rule.get("id")) not in self.stopped:
            return actions
        return [a for a in actions if a.get("type") not in NOT_REPEATED] or None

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
        async def _block() -> str | None:
            async with _tenant_session() as db:
                if step is not None:
                    await step(db)
                return await self._store_id(db)

        try:
            held = await once_more(_block)
        except Exception as exc:
            _log.warning("email.rule_write_waits", account_id=self.account_id,
                         message_id=self.message_id, error_type=type(exc).__name__)
            return False
        if held:
            self._stored = held
            if held not in self._left:
                self.pmid = held  # ours, or the newer id of another writer
        return True

    async def _store_id(self, db: Any) -> str | None:
        """Store the id of the last move, and return the id of the row. The row
        keeps its old id when a sync gave the new one to another row."""
        if self._stored != self.pmid:
            await _rekey(db, self.message_id, self._stored, self.pmid)
        return (await db.execute(text(
            "SELECT provider_message_id FROM email_messages WHERE id = :id"
        ), {"id": self.message_id})).scalar()

    async def recheck_hold(self, provider: Any) -> None:
        """Ask the hold again after the last act (task 3995, D6). With no
        database, the final block asks it."""
        try:
            await once_more(lambda: mark_done.recheck_in_own_block(
                provider, self.account_id, [self.thread_id or ""]))
        except Exception as exc:
            self._hold_unread = True
            _log.warning("email.rule_hold_unread", account_id=self.account_id,
                         message_id=self.message_id, error_type=type(exc).__name__)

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
        if self._late or self._hold_unread:
            await mark_done.recheck_after_io(
                db, None, self.account_id, [self.thread_id or ""])
        for step in self._ends:
            await step(db)


async def plan_run(
    db: Any, provider: Any, account_id: str, r: Any, frm: dict[str, Any],
    matches: list[dict[str, Any]],
) -> RuleRun:
    """The plan of *matches* on the mail *r*, in the block of the resolver.

    The lock on the mail row lets one run of this mail through at a time. The
    second one then finds the stamp of the first, or its marks. A mark is the
    audit row of a rule with a :data:`NOT_REPEATED` action, written BEFORE the
    act. When the process stops, it stays, and no later run repeats the act."""
    message_id = str(r.id)
    row = (await db.execute(text(
        "SELECT provider_message_id, folder FROM email_messages "
        "WHERE id = :id AND account_id = :aid AND rules_processed_at IS NULL "
        "FOR UPDATE"
    ), {"id": message_id, "aid": account_id})).fetchone()
    if row is None:
        _log.info("email.rule_run_skipped", account_id=account_id,
                  message_id=message_id)
        return RuleRun(account_id, message_id, r.thread_id,
                       r.provider_message_id, taken=True)
    run = RuleRun(
        account_id, message_id, r.thread_id,
        getattr(row, "provider_message_id", None) or r.provider_message_id,
        folder=getattr(row, "folder", None))
    kinds = {str(m["rule"].get("id")): [
        a.get("type") for a in m["rule"].get("actions") or []] for m in matches}
    if any("TRASH" in types for types in kinds.values()):
        run.trash_id = await _trash_message_id(db, provider, message_id)
    once = {rid: [t for t in types if t in NOT_REPEATED]
            for rid, types in kinds.items()}
    if not any(once.values()):
        return run
    run.stopped = frozenset(str(x.rule_id) for x in (await db.execute(text(
        "SELECT rule_id FROM email_executed_rules WHERE account_id = :aid "
        "AND message_id = :mid AND rule_id IS NOT NULL "
        "AND action_errors @> CAST(:marker AS jsonb)"
    ), {"aid": account_id, "mid": message_id, "marker": _MARKER})).fetchall())
    for match in matches:
        rid = str(match["rule"].get("id"))
        if not once[rid]:
            continue
        if rid in run.stopped:
            _log.warning("email.rule_acts_not_repeated", account_id=account_id,
                         message_id=message_id, rule_id=rid)
            continue
        run.marks[rid] = await log_execution(db, execution_row(
            account_id, r, frm, match, pmid=run.pmid, status="FAILED", actions=[],
            errors=[{"type": t, "error": RUN_NOT_ENDED} for t in once[rid]]))
    return run


def execution_row(
    account_id: str, r: Any, frm: dict[str, Any], match: dict[str, Any], *,
    pmid: str, status: str, actions: list[str], errors: list[dict[str, str]],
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
    """Write the audit row of a rule, or end the row *mark* of its plan. The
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
