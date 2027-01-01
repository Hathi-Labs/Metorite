"""A start that was cut off before its approval card comes again (BRAIN-5f-3c).

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, section 5f-3c, task 6856. A record change
that met the condition of a trigger comes one time only. When its run stops before the card, the
run ends here, and the change goes back into the line of ``record_queue`` as a NEW row.

**Why a new row.** An old process can still go on with the old start. Its run id then names an
ended run. ``record_write.hold`` makes a card only for a run that is ``paused``, and
``service._finish_run`` writes nothing to a run that came again (:data:`NOT_AGAIN`). So the old
process cannot touch the new start, and one change gives at most one card.

**The order of the locks** is the workflow, and then its run, as in ``hold`` and in
``record_loss._tell``. The lock is a statement of its own. So the UPDATE after it has a new
snapshot, and it sees the card that another process committed during the wait.

**Three callers.** :func:`at_gate` (no free place, or a pause), :func:`at_start` (the start of the
gateway) and :func:`stuck` (a run that waits with no card). Each one asks
``record_queue.can_wait`` for the version of the run: data steps and approved writes only. So
nothing outside the run happened, and a second start repeats nothing.

``core.studio_write_on`` is the one reader of the flag. With an org off the flag, no statement
goes out. No row and no log holds a value of a record.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from gateway.db import tenant_session as _tenant_session
from gateway.routes.workflows import record_loss, record_queue, record_write
from gateway.routes.workflows.core import _log, parse_jsonb, studio_write_on
from sqlalchemy import text

#: A change starts at most this number of times after a cut. The next cut is told (5f-3a).
CUTS_MAX = 3
#: The minutes before a run that waits with no card counts as cut off.
GRACE_MIN = 2
#: The seconds for all runs of one organization at the start of the gateway, for one pass of
#: :func:`stuck`, and for one lock. The gateway serves nobody before the first one ends.
START_MAX_S, STUCK_MAX_S, LOCK_MS = 10.0, 5.0, 2000
_clock = time.monotonic

FULL = ("No place was free at the approval step. So the record change waits again, and the "
        "platform starts it later.")
PAUSED = ("The workflow was paused at the approval step. So the record change waits again, and the "
          "platform starts it later.")
CUT = ("The run stopped before its approval card, for example because the platform restarted. So "
       "the record change waits again, and the platform starts it later.")

_CAME, _CUTS, _FIRST = record_loss.CAME, record_loss.CUTS, record_loss.FIRST
#: The payload of another run can hold any text, so only one digit is a number of cuts.
_CUT_COUNT = (f"CASE WHEN r.trigger_payload ->> '{_CUTS}' ~ '^[0-9]$' "
              f"THEN CAST(r.trigger_payload ->> '{_CUTS}' AS int) ELSE 0 END")
#: A run of a match that the owner knows nothing of: no card, no task, no reason.
_OPEN = (
    "r.organization_id = CAST(:org AS uuid) AND r.trigger_kind = 'event' "
    "AND r.started_by = 'event:studio' AND r.package_id IS NOT NULL "
    "AND r.delivery_key = 'record:' || CAST(r.record_id AS text) || ':' || CAST(r.change_id AS text) "
    f"AND r.trigger_payload ->> '{record_loss.TOLD}' IS NULL "
    f"AND r.trigger_payload ->> '{record_loss.WHY}' IS NULL "
    # A list and no join, because no index finds the pauses of one run.
    "AND r.id NOT IN (SELECT p.run_id FROM workflow_run_pauses p)"
)
_ONCE_MORE = f"{_CUT_COUNT} < {CUTS_MAX - 1}"
_LINK_SQL = (
    "SELECT r.package_id::text AS package_id, r.record_id::text AS record_id, r.change_id "
    "FROM workflow_runs r WHERE r.id = CAST(:id AS uuid)"
)
_TAKE_SQL = (
    "UPDATE workflow_runs r SET status = 'cancelled', error = :err, finished_at = now(), "
    "delivery_key = NULL, trigger_payload = r.trigger_payload "
    f"|| jsonb_build_object('{_CAME}', true) "
    "WHERE r.id = CAST(:id AS uuid) AND r.workflow_id = CAST(:wid AS uuid) "
    f"AND r.status = :status AND {_OPEN} AND (NOT CAST(:cut AS boolean) OR {_ONCE_MORE}) "
    "RETURNING r.workflow_name, r.version, r.trigger_payload AS payload, "
    f"{_CUT_COUNT} AS cuts, "
    f"COALESCE(r.trigger_payload ->> '{_FIRST}', CAST(r.started_at AS text)) AS first_at"
)
#: No ``ON CONFLICT``: a second row of the change must undo the end of the old run too.
_BACK_SQL = (
    "INSERT INTO workflow_runs (workflow_id, workflow_name, version, trigger_kind, "
    "trigger_payload, status, error, started_by, delivery_key, package_id, record_id, "
    "change_id, started_at) "
    "VALUES (CAST(:wid AS uuid), :name, :v, 'event', CAST(:tp AS jsonb), 'queued', :err, "
    f"'{record_queue.STARTED_BY}', :dk, CAST(:pkg AS uuid), CAST(:rec AS uuid), "
    "CAST(:chg AS bigint), CAST(CAST(:first AS text) AS timestamptz)) RETURNING id::text AS id"
)
_RUNS = (
    "SELECT r.id::text AS id, r.workflow_id::text AS wid, r.version, "
    "r.package_id::text AS package_id, r.record_id::text AS record_id, r.change_id{} "
    f"FROM workflow_runs r WHERE r.status = :status AND {_OPEN} AND {_ONCE_MORE} "
    "AND r.started_at > now() - interval '30 days' ORDER BY r.started_at, r.id"
)
_CUT_OFF_SQL = _RUNS.format("")
#: :data:`_OPEN` comes first in the CASE, so the text of another run is never cast.
_STUCK_SQL = _RUNS.format(
    f", r.trigger_payload ->> '{record_loss.SINCE}' IS NULL AS new, "
    f"CASE WHEN {_OPEN} THEN CAST(r.trigger_payload ->> '{record_loss.SINCE}' AS timestamptz) END "
    f"< now() - interval '{GRACE_MIN} minutes' AS due")
#: No column says when a run became ``paused``. So the first pass that finds it writes the time.
_STAMP_SQL = (
    "UPDATE workflow_runs r SET trigger_payload = r.trigger_payload "
    f"|| jsonb_build_object('{record_loss.SINCE}', now()) "
    f"WHERE r.status = 'paused' AND {_OPEN} "
    f"AND r.trigger_payload ->> '{record_loss.SINCE}' IS NULL"
)
#: For the WHERE of ``service._finish_run``. A member can type any payload, so the mark alone
#: never decides. Only :data:`_TAKE_SQL` makes an ended run with the link and without the key.
NOT_AGAIN = (
    " AND NOT (status = 'cancelled' AND package_id IS NOT NULL AND delivery_key IS NULL "
    f"AND COALESCE(trigger_payload ->> '{_CAME}', '') <> '')"
)


async def _again(
    org: str, run_id: str, workflow_id: str, serialized: Any, *, status: str, cut: bool,
    why: str,
) -> str | None:
    """End the run and put its change back into the line, in one transaction. Answers the id of
    the new row, or None when the run may not come again. Then nothing changed."""
    if not studio_write_on(org):
        return None
    async with _tenant_session(org) as db:
        await db.execute(text("SELECT set_config('lock_timeout', :ms, true)"), {"ms": str(LOCK_MS)})
        flow = (await db.execute(text(record_write._LOCK_CARD), {"wid": workflow_id})).fetchone()
        run = (await db.execute(text(_LINK_SQL), {"id": run_id})).fetchone()
        if flow is None or run is None:
            return None
        link = (run.package_id, run.record_id, run.change_id)
        if not record_queue.can_wait(org, serialized, link):
            return None
        old = (await db.execute(text(_TAKE_SQL), {
            "id": run_id, "wid": workflow_id, "org": org, "status": status, "cut": cut,
            "err": why})).fetchone()
        if old is None:
            return None
        event = {k: v for k, v in (parse_jsonb(old.payload, {}) or {}).items()
                 if k not in record_loss.MARKS}
        cuts = int(old.cuts) + int(cut)
        new = (await db.execute(text(_BACK_SQL), {
            "wid": workflow_id, "name": old.workflow_name, "v": old.version,
            "tp": json.dumps({**event, _CUTS: cuts, _FIRST: old.first_at}, default=str),
            "err": record_queue.WAITS, "dk": record_loss.key(link),
            "pkg": link[0], "rec": link[1], "chg": link[2], "first": old.first_at})).one()
    _log.info("workflows.record_change_came_again", workflow_id=workflow_id, run_id=run_id,
              change_id=link[2], cuts=cuts)
    return str(new.id)


async def at_gate(
    org: str, run_id: str, workflow_id: str, serialized: Any, error: str,
) -> str | None:
    """The words of a run that ``record_write.hold`` refused with *error*, when its change waits
    again. None when it does not. Only a full gate, a pause and a run that lost its own status come again. Never raises."""
    found = {record_write.CAP_REASON: ("paused", False, FULL),
             record_write.words(record_write.WORKFLOW_PAUSED): ("paused", False, PAUSED),
             record_write.STILL_RUNNING: ("running", True, CUT)}.get(error)
    if found is None:
        return None
    status, cut, why = found
    try:
        new = await _again(org, run_id, workflow_id, serialized, status=status, cut=cut, why=why)
    except Exception as exc:
        _log.warning("workflows.record_change_not_again", run_id=run_id, error=type(exc).__name__)
        return None
    if new is not None and why == PAUSED:
        # A check that fails now and then must not start the change in each pass.
        record_queue.ask_later(new)
    return None if new is None else why


async def _each(org: str, rows: list[Any], status: str, end: float) -> int:
    """Each run comes again in a transaction of its own. A fault leaves one run as it is."""
    from gateway.routes.workflows.service import load_version_serialized

    back, graphs = 0, {}
    for row in rows:
        left = end - _clock()
        if left <= 0:
            break
        try:
            async with asyncio.timeout(left):
                at = (row.wid, int(row.version))
                if at not in graphs:
                    async with _tenant_session(org) as db:
                        graphs[at] = await load_version_serialized(db, *at)
                # Asked before the lock too: a run that may never come again is here in each pass.
                if not record_queue.can_wait(
                        org, graphs[at], (row.package_id, row.record_id, row.change_id)):
                    continue
                back += await _again(
                    org, row.id, row.wid, graphs[at], status=status, cut=True, why=CUT) is not None
        except Exception as exc:  # one run must not hide the others
            _log.warning("workflows.record_change_not_again", run_id=row.id,
                         error=type(exc).__name__)
    return back


async def at_start(org: str) -> int:
    """The runs that a dead process left ``running`` before their card.
    ``service.reconcile_orphaned_runs`` calls it before it fails each run that is left. It never
    raises, and it takes at most :data:`START_MAX_S`, because the gateway waits for it."""
    if not studio_write_on(org):
        return 0
    end = _clock() + START_MAX_S
    try:
        async with asyncio.timeout(START_MAX_S), _tenant_session(org) as db:
            rows = (await db.execute(
                text(_CUT_OFF_SQL), {"org": org, "status": "running"})).fetchall()
    except Exception as exc:
        _log.warning("workflows.cut_runs_unread", organization_id=org, error=type(exc).__name__)
        return 0
    return await _each(org, rows, "running", end)


async def stuck(org: str) -> int:
    """The runs that are ``paused`` with no card for :data:`GRACE_MIN` minutes: their process
    stopped between the two writes. ``record_queue.scan`` calls it. It never raises."""
    if not studio_write_on(org):
        return 0
    end = _clock() + STUCK_MAX_S
    try:
        async with asyncio.timeout(STUCK_MAX_S), _tenant_session(org) as db:
            rows = (await db.execute(
                text(_STUCK_SQL), {"org": org, "status": "paused"})).fetchall()
            if any(row.new for row in rows):
                await db.execute(text(_STAMP_SQL), {"org": org})
    except Exception as exc:
        _log.warning("workflows.stuck_runs_unread", organization_id=org, error=type(exc).__name__)
        return 0
    return await _each(org, [row for row in rows if row.due], "paused", end)
