"""A record change that met the condition of a trigger and got no approval card (BRAIN-5f-3a).

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, section 5f-3a, task 6855. Each loss keeps
one row in ``workflow_runs`` with the ids of the workflow, the record and the change. The owner
of the workflow gets one task for each workflow in 24 hours. Nothing here starts a run.

**The mark of a match** is the ``delivery_key`` of :func:`key`. ``triggers.dispatch_event`` gives
it to the run of a match and to the row of a lost one, only for a trigger with a condition. So
one change gives one row, and a run of a trigger with no condition is never read here.

**Two kinds of loss.** The door and the gate know their reason, and they write it as
:data:`WHY` in ``trigger_payload``. A process that stopped wrote nothing, so the sweep finds it:
a run that the startup sweep failed before a card, or a run that is ``paused`` with no pending
pause. Both wait :data:`GRACE_MIN` minutes, because an old process can still make the card. The
sweep changes no status, so a late card stays valid.

**One task.** :func:`_tell` locks the row of the workflow, marks the rows and files the task in
one transaction. A second sweep skips the lock, or finds the marks. ``core.studio_write_on`` is
the one reader of the flag. With an org off the flag, no statement goes out.

No row, task or log holds a value of a record.
"""

from __future__ import annotations

import asyncio
import time
from collections import Counter

from gateway.db import acting_as
from gateway.db import tenant_session as _tenant_session
from gateway.routes.workflows import park, record_write
from gateway.routes.workflows.core import _log, studio_write_on
from sqlalchemy import text

#: The keys that this module adds to ``trigger_payload``.
WHY, TOLD, SINCE = "not_started", "told_at", "no_card_since"
#: BRAIN-5f-3c (``record_again``): the run came again, the number of its cuts, and the first
#: time of its change.
CAME, CUTS, FIRST = "came_again", "start_cuts", "first_at"
#: All of them. They enter the stored payload after the run took its copy, so a reader
#: that compares the two leaves them out (``runs._event_of``, SHARE-1e).
MARKS = frozenset({WHY, TOLD, SINCE, CAME, CUTS, FIRST})

FULL, LIMIT, RUSH, UNREAD = "full", "limit", "rush", "unread"
PAUSED, START, CARD, CUT = "paused", "start", "card", "cut"
LINE, OLD, NEW_STEPS = "line", "old", "new_steps"

#: The line of each reason in the task of the owner.
SAID: dict[str, str] = {
    FULL: f"{record_write.OPEN_CARDS_MAX} write cards of this workflow already waited for your "
          "answer",
    LIMIT: "The workflow was at its limit of runs for record changes",
    RUSH: "Too many runs were live at the same time",
    UNREAD: "The condition of the trigger could not be read, so nobody knows if the record got "
            "the value",
    PAUSED: "The workflow was paused, because a connection was missing or could not be checked",
    START: "The run could not start",
    LINE: "The line of record changes that wait for a free place was full",
    OLD: "The record change waited 30 days and got no free place",
    NEW_STEPS: "The record change waited, and the workflow then got steps that may not start "
               "later. Only data steps and writes with their own approval may",
    CARD: "The approval card could not be made. The run history gives the reason",
    CUT: "The run stopped before its end, for example because the platform restarted",
}

#: The minutes before a run that stopped with no card counts as a loss.
GRACE_MIN = 10
#: The hours between two tasks for one workflow.
QUIET_H = 24
#: The most seconds of one pass for one organization. The schedules wait for it.
SCAN_MAX_S = 20.0
#: The most seconds for one workflow, so one that hangs does not take the whole pass.
TELL_MAX_S = 5.0
#: The seconds between two passes of one organization in one process. No index holds the
#: rows of this sweep, and the loop of the scheduler comes each 30 seconds.
SCAN_EVERY_S = 600.0
_clock = time.monotonic
#: The time of the next pass of each organization in this process.
_next: dict[str, float] = {}

_PREFIX = "record:"


def key(link: tuple[str, str, int | None] | None) -> str | None:
    """The ``delivery_key`` of the match of the change *link*, or None. It holds the id of
    the record too, so the sender of a webhook cannot guess it and take it first."""
    return None if link is None or link[2] is None else f"{_PREFIX}{link[1]}:{link[2]}"


def at_gate(error: str) -> str:
    """The reason of a run that ``record_write.hold`` ended with *error*."""
    known = {record_write.CAP_REASON: FULL,
             record_write.words(record_write.WORKFLOW_PAUSED): PAUSED}
    return known.get(error, CARD)


# ── The rows ────────────────────────────────────────────────────────────────

#: A run or a lost row of a match. ``started_at`` bounds the scan.
_MATCH = (
    f"r.trigger_kind = 'event' AND r.delivery_key LIKE '{_PREFIX}%' "
    "AND r.organization_id = CAST(:org AS uuid) AND r.started_at > now() - interval '30 days'"
)
#: Another run can hold any text in its payload, so only the row of a match is cast.
_SINCE = (f"CASE WHEN {_MATCH} "
          f"THEN CAST(r.trigger_payload ->> '{SINCE}' AS timestamptz) END")
#: The paused runs with a pause that ended after :data:`SINCE`. A later pause has a time of
#: its own. One list for the statement, because no index finds the pauses of one run. A group
#: and no join, because old statistics turn a join into a loop over all pairs.
_RESUMED = (
    "(SELECT u.id FROM (SELECT p.run_id AS id, p.resolved_at AS ended, "
    "CAST(NULL AS timestamptz) AS since FROM workflow_run_pauses p "
    f"UNION ALL SELECT s.id, NULL, {_SINCE.replace('r.', 's.')} "
    "FROM workflow_runs s WHERE s.status = 'paused') u "
    "GROUP BY u.id HAVING max(u.ended) > max(u.since))"
)
_NO_CARD_NOW = (
    "r.status = 'paused' AND r.id NOT IN (SELECT p.run_id FROM workflow_run_pauses p "
    "WHERE p.status = 'pending')"
)
#: The words of ``service.reconcile_orphaned_runs``.
_RESTARTED = "interrupted by a platform restart"
_LOST = (
    f"{_MATCH} AND r.trigger_payload ->> '{TOLD}' IS NULL AND ("
    f"r.trigger_payload ->> '{WHY}' IS NOT NULL "
    f"OR (r.status = 'failed' AND r.error = '{_RESTARTED}' "
    f"    AND r.finished_at < now() - interval '{GRACE_MIN} minutes' "
    "    AND r.id NOT IN (SELECT p.run_id FROM workflow_run_pauses p "
    "                     WHERE p.reason = 'approval')) "
    f"OR ({_NO_CARD_NOW} AND {_SINCE} < now() - interval '{GRACE_MIN} minutes' "
    f"    AND r.id NOT IN {_RESUMED}))"
)
#: The workflow got no task in the last hours.
_QUIET = (
    "NOT EXISTS (SELECT 1 FROM workflow_runs t WHERE t.workflow_id = CAST({wid} AS uuid) "
    f"AND CASE WHEN {_MATCH.replace('r.', 't.')} "
    f"THEN CAST(t.trigger_payload ->> '{TOLD}' AS timestamptz) END "
    f"> now() - interval '{QUIET_H} hours')"
)

#: No column says when a run became ``paused``. So the first pass that finds it with no
#: pause writes the time, and a later pause of the same run gets a new time.
_STAMP_SQL = (
    "UPDATE workflow_runs r SET trigger_payload = r.trigger_payload "
    f"|| jsonb_build_object('{SINCE}', now()) "
    f"WHERE {_MATCH} AND r.trigger_payload ->> '{TOLD}' IS NULL AND {_NO_CARD_NOW} "
    f"AND (r.trigger_payload ->> '{SINCE}' IS NULL OR r.id IN {_RESUMED})"
)
#: The group comes first, so the quiet hours are asked once for each workflow. Asked for each
#: lost row, they read all rows of the workflow each time.
_DUE_SQL = (
    "SELECT g.workflow_id::text AS workflow_id FROM ("
    "SELECT r.workflow_id, min(r.started_at) AS first FROM workflow_runs r "
    f"WHERE {_LOST} GROUP BY r.workflow_id) g "
    "JOIN workflows w ON w.id = g.workflow_id "
    f"WHERE {_QUIET.format(wid='g.workflow_id')} ORDER BY g.first"
)
#: The app of a match: a run has a column for it, and a skipped row has only its payload.
_APP = "COALESCE(CAST(r.package_id AS text), r.trigger_payload ->> 'package_id', '')"
#: The apps come first, so the workflow is read once for each app and not for each lost row.
_APPS_SQL = (
    f"SELECT w.owner_email, g.app FROM (SELECT {_APP} AS app FROM workflow_runs r "
    f"WHERE r.workflow_id = CAST(:wid AS uuid) AND {_LOST} GROUP BY 1) g "
    "JOIN workflows w ON w.id = CAST(:wid AS uuid) ORDER BY g.app"
)
#: The present owner may not read the app, so the row is no loss for this person. It keeps
#: its ids and its error. Without the key it is the plain row of 5f-1, and no pass finds it.
_CLOSE_SQL = (
    "UPDATE workflow_runs r SET delivery_key = NULL, trigger_payload = "
    f"r.trigger_payload - '{WHY}' - '{SINCE}' "
    f"WHERE r.workflow_id = CAST(:wid AS uuid) AND {_LOST} AND {_APP} = ANY(CAST(:apps AS text[]))"
)
#: The lock of a card is the same one. A workflow that is busy waits for the next pass.
_LOCK_SQL = (
    "SELECT name, owner_email FROM workflows WHERE id = CAST(:wid AS uuid) "
    "FOR NO KEY UPDATE SKIP LOCKED"
)
_TELL_SQL = (
    "UPDATE workflow_runs r SET trigger_payload = r.trigger_payload || jsonb_build_object("
    f"'{TOLD}', now(), '{WHY}', COALESCE(r.trigger_payload ->> '{WHY}', '{CUT}')) "
    f"WHERE r.workflow_id = CAST(:wid AS uuid) AND {_LOST} AND {_APP} = ANY(CAST(:apps AS text[])) "
    f"AND {_QUIET.format(wid=':wid')} "
    f"RETURNING r.trigger_payload ->> '{WHY}' AS why"
)


#: For the UPDATE of ``service._fail_paused_run``: the reason, on the run of a match only.
MARK = (
    ", trigger_payload = CASE WHEN r.trigger_kind = 'event' "
    f"AND r.delivery_key LIKE '{_PREFIX}%' THEN r.trigger_payload "
    f"|| jsonb_build_object('{WHY}', CAST(:lost AS text)) ELSE r.trigger_payload END"
)


# ── The task ────────────────────────────────────────────────────────────────


def report(name: str, why: Counter[str]) -> tuple[str, str]:
    """The title and the text of the task: the reasons and the number of each. Pure."""
    total = sum(why.values())
    what = "1 record change was" if total == 1 else f"{total} record changes were"
    each = "This record change" if total == 1 else "Each of these record changes"
    lines = [
        f"The workflow {record_write._quoted(name)} waits for a value in a record. {each} gave "
        "a record that value, or possibly did. The workflow did not finish its work for it.",
        "",
        *(f"- {SAID.get(code, SAID[START])}: {n}" for code, n in sorted(
            why.items(), key=lambda item: (-item[1], item[0]))),
        "",
        "The platform does not start the workflow again for it. The run history of the workflow "
        "has a row for each change. The workflow starts again only for a new change that its "
        "trigger listens for. If it listens for updated records, give the field another value, "
        "and then give it the value again. If it listens only for new records, do the work of "
        "the workflow by hand.",
    ]
    return f"{what} not fully processed: {record_write.shown(name)}", "\n".join(lines)


def _who(owner: object) -> str:
    return str(owner or "").strip().lower()


async def _tell(org: str, workflow_id: str) -> int:
    """Mark the lost rows of one workflow and file the one task, in one transaction.
    Answers the number of rows. An owner who left gets nothing, and the rows wait for the
    next owner.

    A person hears nothing about an app that they may not read (BRAIN-5b), whatever the
    reason of the loss is. So each app is asked again for the present owner. A "no" makes
    its rows plain. A fault leaves them for a later pass, and the other rows go out now.
    With the package host off, nobody reads an app through an install. That can end again,
    so a "no" then leaves the rows too.
    The Studio right is asked with no session open, because the resolver opens its own. The
    apps are read before the lock, so no card waits for them."""
    from gateway.package_host.flags import package_host_allowed
    from gateway.studio import access

    async with _tenant_session(org) as db:
        lost = (await db.execute(text(_APPS_SQL), {"wid": workflow_id, "org": org})).fetchall()
    owner = _who(lost[0].owner_email) if lost else ""
    if not owner:
        return 0
    held = (await access.members_studio_state([owner], org)).get(owner)
    async with acting_as(park.asker(workflow_id)), _tenant_session(org) as db:
        may = {row.app: await access.member_reads_state(
            db, member=owner, package_id=row.app, organization_id=org, studio_held=held)
            for row in lost}
        flow = (await db.execute(text(_LOCK_SQL), {"wid": workflow_id})).fetchone()
        # A new owner has other rights. The next pass asks for that person.
        if (flow is None or _who(flow.owner_email) != owner
                or not await park._owner_in_org(db, owner, org)):
            return 0
        closed = [app for app, answer in may.items() if answer is False]
        if closed and (held is False or package_host_allowed(org)):
            await db.execute(text(_CLOSE_SQL), {"wid": workflow_id, "org": org, "apps": closed})
        rows = (await db.execute(text(_TELL_SQL), {
            "wid": workflow_id, "org": org,
            "apps": [app for app, answer in may.items() if answer]})).fetchall()
        if not rows:
            return 0
        title, description = report(str(flow.name or ""), Counter(str(r.why) for r in rows))
        await park.file_owner_report(db, owner=owner, title=title, description=description)
    _log.info("workflows.lost_matches_told", workflow_id=workflow_id, count=len(rows))
    await park.bump_owner_my_day(org, owner)
    return len(rows)


async def scan(org: str) -> int:
    """Tell the owners of *org* about the lost matches. It never raises, so a fault stops
    no other organization and no schedule. ``scheduler.scan_due_waits`` is the one caller,
    and *org* comes from its own list. The first pass after a start of the process runs at
    once, and the next one after :data:`SCAN_EVERY_S`. Answers the number of rows that it
    told."""
    org = org.strip().lower()
    now = _clock()
    if not studio_write_on(org) or now < _next.get(org, now):
        return 0
    _next[org] = now + SCAN_EVERY_S
    told = 0
    try:
        async with asyncio.timeout(SCAN_MAX_S):
            async with _tenant_session(org) as db:
                await db.execute(text(_STAMP_SQL), {"org": org})
                due = (await db.execute(text(_DUE_SQL), {"org": org})).fetchall()
            for row in due:
                try:
                    async with asyncio.timeout(TELL_MAX_S):
                        told += await _tell(org, row.workflow_id)
                except Exception as exc:  # one workflow must not hide the others
                    _log.warning("workflows.lost_matches_tell_failed",
                                 workflow_id=row.workflow_id, error=type(exc).__name__)
    except Exception as exc:
        _log.warning("workflows.lost_matches_org_failed", organization_id=org,
                     error=type(exc).__name__)
    return told
