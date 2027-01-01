"""A match that found no free place waits, and it starts later (BRAIN-5f-3b).

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, section 5f-3b, task 6848. A record change
that met the condition of a trigger comes one time only. When 5 write cards are open, when two
runs are live, or when the workflow is paused, the change waits as ONE row of ``workflow_runs``
with the status ``queued``. The row names the app, the record and the change. It holds no value.

**The door** calls :func:`no_place` and :func:`keep`. A new match goes behind the waiting ones.

**The sweep** is :func:`scan`, in the org loop of ``scheduler.scan_due_waits``. It asks the rights
of the present owner and the condition again, with the code of the door, and it starts the live
version. ``service.start_run`` takes the row with one UPDATE, so two sweeps start it once. The
started run counts for the stop limit of 5a, and ``record_write.hold`` counts the cards again.

**No loop can live here.** Only a workflow whose steps are data steps and approved writes may wait
(:func:`can_wait`). The door asks it, and the sweep asks it again for the live version. So each
turn needs a yes of the owner.

``core.studio_write_on`` is the one reader of the flag. With an org off the flag, no statement
goes out, and the rows stay.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from gateway.db import tenant_session as _tenant_session
from gateway.routes.workflows import record_loss, record_write
from gateway.routes.workflows.core import _log, parse_jsonb, studio_write_on
from gateway.routes.workflows.engine.safe import SAFE_RUN_TYPES
from sqlalchemy import text

#: ``workflow_runs.started_by`` of a waiting row. It is not the word of a started run, so the
#: row does not count for the stop limit of 5a.
STARTED_BY = "waiting:studio"
#: The most waiting changes of one workflow, and the most days that one waits.
WAITING_MAX = 100
WAITING_DAYS = 30

WAITS = (
    "Waits for a free place. The platform starts this change when the workflow can run and has "
    f"fewer than {record_write.OPEN_CARDS_MAX} open write cards."
)
LINE_REASON = (
    f"Skipped: {WAITING_MAX} record changes of this workflow already waited for a free place."
)
OLD_REASON = f"Skipped: this record change waited {WAITING_DAYS} days for a free place."
#: The live version may not wait, so it may not start from the line either. The owner is told.
STEPS_REASON = (
    "Skipped: the workflow got a new version while this record change waited. A version may start "
    "later only when it has data steps and writes with their own approval, and no other step."
)
#: The plain ends. The owner gets no task for them.
NOT_NOW = "Not started: the record does not have the value of the trigger any more, or it is gone."
NO_TRIGGER = "Not started: the workflow does not listen for this change any more."
NO_WORKFLOW = "Not started: the workflow was deleted."

#: The seconds for all workflows of one organization, for one workflow, and for the questions
#: about one change. The schedules wait for the sweep.
SCAN_MAX_S, FLOW_MAX_S, ASK_MAX_S = 20.0, 5.0, 3.0
#: A change that could not be asked, or whose app is closed, is asked again after this time.
RETRY_S = 600.0
_clock = time.monotonic
#: The time of the next question for a waiting row, and the last turn of a workflow, in this
#: process. The workflow that waited longest for its turn comes first.
_later: dict[str, float] = {}
_served: dict[str, float] = {}

_WAITING = f"r.status = 'queued' AND r.started_by = '{STARTED_BY}'"
#: A run of a record change that can still make a card: it is ``running``, also after a yes, or
#: it is ``paused`` and its card is not written yet. A process that stopped leaves such a row
#: until the next start of the gateway. So it holds a place for one hour after its start or its
#: last answer.
_LIVE = (
    "r.started_by = 'event:studio' AND (r.status = 'running' OR (r.status = 'paused' "
    "AND NOT EXISTS (SELECT 1 FROM workflow_run_pauses p "
    "WHERE p.run_id = r.id AND p.status = 'pending'))) "
    "AND GREATEST(r.started_at, (SELECT max(p.resolved_at) FROM workflow_run_pauses p "
    "WHERE p.run_id = r.id)) > now() - interval '1 hour'"
)
#: BRAIN-5f-3c: a run with its yes, before the next pass goes on with it.
_HOLDS = f"(({_LIVE}) OR {record_write._ANSWERED})"
_COUNT = "(SELECT count(*) FROM workflow_runs r WHERE r.workflow_id = CAST(:wid AS uuid) AND {})"
_TAKEN = f"(({record_write._OPEN_CARDS_SQL}) + {_COUNT.format(_HOLDS)})"
_PLACES_SQL = f"SELECT {_TAKEN} AS taken, {_COUNT.format(_WAITING)} AS waiting"
_KEEP_SQL = (
    "INSERT INTO workflow_runs (workflow_id, workflow_name, version, trigger_kind, "
    "trigger_payload, status, error, started_by, delivery_key, package_id, record_id, change_id) "
    "VALUES (CAST(:wid AS uuid), :name, :v, 'event', CAST(:tp AS jsonb), 'queued', :err, "
    f"'{STARTED_BY}', :dk, CAST(:pkg AS uuid), CAST(:rec AS uuid), CAST(:chg AS bigint)) "
    "ON CONFLICT DO NOTHING"
)
_FLOWS_SQL = (
    "SELECT r.workflow_id::text AS wid, bool_or(w.id IS NULL) AS gone, "
    f"bool_or(r.started_at < now() - interval '{WAITING_DAYS} days') AS old "
    "FROM workflow_runs r LEFT JOIN workflows w ON w.id = r.workflow_id "
    f"WHERE {_WAITING} AND r.organization_id = CAST(:org AS uuid) GROUP BY r.workflow_id"
)
#: ``started_at`` is the time of the end, as in each skipped row. ``record_loss`` reads 30 days.
_OLD_SQL = (
    "UPDATE workflow_runs r SET status = 'cancelled', error = :err, started_at = now(), "
    "finished_at = now(), trigger_payload = r.trigger_payload "
    f"|| jsonb_build_object('{record_loss.WHY}', '{record_loss.OLD}') "
    f"WHERE r.workflow_id = CAST(:wid AS uuid) AND {_WAITING} "
    f"AND r.started_at < now() - interval '{WAITING_DAYS} days'"
)
_END_SQL = (
    "UPDATE workflow_runs r SET status = 'cancelled', error = :err, finished_at = now(), "
    "started_at = CASE WHEN CAST(:lost AS boolean) THEN now() ELSE r.started_at END, "
    "trigger_payload = r.trigger_payload || CAST(:more AS jsonb) "
    f"WHERE r.workflow_id = CAST(:wid AS uuid) AND {_WAITING} "
    "AND (CAST(:id AS uuid) IS NULL OR r.id = CAST(:id AS uuid))"
)
_FLOW_SQL = (
    "SELECT t.config, COALESCE(t.enabled, false) AS enabled, w.id AS workflow_id, w.name, "
    "w.owner_email, w.latest_version, w.variables, w.status "
    "FROM workflows w LEFT JOIN workflow_triggers t ON t.workflow_id = w.id AND t.kind = 'event' "
    "WHERE w.id = CAST(:wid AS uuid)"
)
#: One statement gives the places and the line. With two, another sweep could take a row in
#: between, and its place would count as free.
_LINE_SQL = (
    f"SELECT {_TAKEN} AS taken, r.id::text AS id, r.trigger_payload AS payload, r.package_id::text AS package_id, "
    "r.record_id::text AS record_id, r.change_id FROM workflow_runs r "
    f"WHERE r.workflow_id = CAST(:wid AS uuid) AND {_WAITING} ORDER BY r.change_id, r.id"
)


# ── The door ────────────────────────────────────────────────────────────────


def can_wait(org: str, serialized: Any, lost: tuple[str, str, int | None] | None) -> bool:
    """True when the match *lost* of this version may wait. Each write needs its own approval,
    and each other step is a data step. Pure but for the flag."""
    if record_loss.key(lost) is None or not studio_write_on(org):
        return False
    blocks = record_write._blocks(serialized)
    writes = [nid for nid, block in blocks.items() if record_write._is_write(block)]
    gates = {record_write._step(serialized, nid)[1] for nid in writes}
    return bool(writes) and None not in gates and all(
        nid in writes or nid in gates or str(block.get("type") or "") in SAFE_RUN_TYPES
        for nid, block in blocks.items())


async def no_place(org: str, workflow_id: str) -> bool:
    """True when a new match must wait: all places are taken, or other changes wait already.
    A count that fails is no reason to wait, because ``record_write.hold`` counts again."""
    try:
        async with _tenant_session(org) as db:
            row = (await db.execute(text(_PLACES_SQL), {"wid": workflow_id})).one()
    except Exception as exc:
        _log.warning("workflows.open_cards_unread", workflow_id=workflow_id,
                     error=type(exc).__name__)
        return False
    return int(row.waiting) > 0 or int(row.taken) >= record_write.OPEN_CARDS_MAX


async def keep(
    org: str, row: Any, payload: dict[str, Any], link: tuple[str, str, int | None], reason: str,
) -> str:
    """Put the change *link* in the line. Answers ``""``, or the reason of a lost match when the
    line is full or a fault stopped the write (*reason*). A change that has a row already keeps
    it. The lock on the row of the workflow makes the count exact. Never raises."""
    wid = str(row.workflow_id)
    try:
        async with _tenant_session(org) as db:
            await db.execute(text(record_write._LOCK_CARD), {"wid": wid})
            line = (await db.execute(text(_PLACES_SQL), {"wid": wid})).one()
            if int(line.waiting) >= WAITING_MAX:
                return LINE_REASON
            await db.execute(text(_KEEP_SQL), {
                "wid": wid, "name": row.name, "v": int(row.latest_version),
                "tp": json.dumps(payload, default=str), "err": WAITS,
                "dk": record_loss.key(link), "pkg": link[0], "rec": link[1], "chg": link[2]})
    except Exception as exc:
        _log.warning("workflows.record_change_not_kept", workflow_id=wid, change_id=link[2],
                     error=type(exc).__name__)
        return reason
    _log.info("workflows.record_change_waits", workflow_id=wid, change_id=link[2])
    return ""


# ── The sweep ───────────────────────────────────────────────────────────────


async def _end(
    org: str, workflow_id: str, words: str, row_id: str | None = None, *, lost: str = "",
) -> None:
    """End one waiting row, or each one of the workflow, with plain *words*. Only a row with
    the code *lost* is a lost match, and the owner gets the task of ``record_loss`` for it. The
    flag can go off in the middle of a pass. Then no trigger answers, and the rows stay."""
    if not studio_write_on(org):
        return
    more = json.dumps({record_loss.WHY: lost} if lost else {})
    async with asyncio.timeout(ASK_MAX_S), _tenant_session(org) as db:
        await db.execute(text(_END_SQL), {
            "wid": workflow_id, "id": row_id, "err": words, "more": more,
            "lost": bool(lost)})


async def _start(org: str, flow: Any, one: Any, serialized: dict[str, Any],
                 payload: dict[str, Any]) -> str:
    """Start the waiting row *one* as a run of the live version."""
    from gateway.routes.workflows.service import start_run

    return await start_run(
        workflow_id=str(flow.workflow_id), workflow_name=flow.name,
        version=int(flow.latest_version), serialized=serialized, trigger_kind="event",
        trigger_payload=payload, variables=parse_jsonb(flow.variables, {}),
        started_by="event:studio", organization_id=org, waiting_id=one.id)


async def _ask(
    org: str, wid: str, one: Any, flows: list[Any], live: Any,
) -> tuple[Any, dict[str, Any]] | str:
    """The match of the door and its payload when the change still starts the workflow. Else
    the words of an end, or ``""`` for a later question. As at the door, a trigger with no
    condition that hears the change now starts the run, and no condition is asked.

    BRAIN-5f-3c: *live* is the live version. One that may not wait never starts from the line, so
    the rights of a start are not asked. Only the condition is, and a record that lost the value
    then ends with no task. The marks of ``record_loss`` are no part of the event."""
    from gateway.routes.workflows import record_condition, triggers

    payload = {k: v for k, v in parse_jsonb(one.payload, {}).items()
               if k not in record_loss.MARKS}
    source, event_type = str(payload.get("source")), str(payload.get("event_type"))
    link = (one.package_id, one.record_id, int(one.change_id))

    def heard_by(rows: list[Any]) -> tuple[list[Any], dict[str, Any]]:
        plain = triggers._candidates(rows, source, event_type, payload)
        return plain, record_condition.asked(org, rows, plain, source, event_type, payload)

    plain, asked = heard_by([f for f in flows if f.enabled])
    if not plain and not asked:
        return "" if any(heard_by(flows)) else NO_TRIGGER
    if live is None:
        return ""
    owners: set[str] = set()
    row = plain[0] if plain else asked[wid][0]
    waits, heard = can_wait(org, live, link), []
    if waits:
        heard = await triggers._heard(org, link, source, event_type, payload, [row], asked, owners)
        if not heard:
            return ""
    if asked:
        answer = (await record_condition.starts(
            org, link, str(payload.get("object") or ""),
            [(wid, triggers._author(row), asked[wid][1])]))[wid]
        if answer != record_condition.YES:
            return NOT_NOW if answer == record_condition.NO else ""
    if not waits:
        return STEPS_REASON
    event = {k: v for k, v in payload.items() if k not in ("source", "event_type")}
    return heard[0], {"source": source, "event_type": event_type,
                      **triggers._payload_for(row, source, event, owners)}


async def _advance(org: str, wid: str, end: float) -> int:
    """Start the oldest waiting changes of one workflow in its free places."""
    from gateway.routes.workflows import triggers
    from gateway.routes.workflows.service import (
        ChannelPostRefused,
        DuplicateDelivery,
        RunRejected,
        load_version_serialized,
    )

    async with asyncio.timeout(ASK_MAX_S), _tenant_session(org) as db:
        flows = (await db.execute(text(_FLOW_SQL), {"wid": wid})).fetchall()
        line = (await db.execute(text(_LINE_SQL), {"wid": wid})).fetchall()
        if (not line or not flows or flows[0].status != "published"
                or flows[0].latest_version is None):
            return 0  # off: the changes wait
        live = await load_version_serialized(db, wid, int(flows[0].latest_version))
    free, started = record_write.OPEN_CARDS_MAX - int(line[0].taken), 0
    for one in line:
        if free <= 0 or _clock() >= end or not studio_write_on(org):
            break
        if _later.get(one.id, 0.0) > _clock():
            continue
        # A fault, a closed app and a start that breaks: this row comes again later.
        _later[one.id] = _clock() + RETRY_S
        try:
            async with asyncio.timeout(ASK_MAX_S):
                found = await _ask(org, wid, one, flows, live)
            if isinstance(found, str):
                if found:
                    await _end(org, wid, found, one.id,
                               lost=record_loss.NEW_STEPS if found == STEPS_REASON else "")
                continue
            (flow, serialized, facts), stored = found
            if not can_wait(org, serialized, (one.package_id, one.record_id, one.change_id)):
                await _end(org, wid, STEPS_REASON, one.id, lost=record_loss.NEW_STEPS)
                continue
            async with asyncio.timeout(ASK_MAX_S):
                held = (await triggers._event_paused(org, wid, facts)
                        or await triggers._crm_event_storm(
                            org, wid, stored["source"], stored["event_type"]))
            if held:
                _later.pop(one.id, None)
                break
            free -= 1
            # No deadline here: a stop after the commit would leave a run with no task.
            await _start(org, flow, one, serialized, stored)
            started += 1
        except DuplicateDelivery:
            continue  # another sweep started it
        except Exception as exc:
            if isinstance(exc, RunRejected) and not isinstance(exc, ChannelPostRefused):
                _later.pop(one.id, None)
                break  # two runs are live
            _log.warning("workflows.record_change_not_started", workflow_id=wid,
                         change_id=one.change_id, error=type(exc).__name__)
    return started


def ask_later(row_id: str) -> None:
    """Ask the waiting row *row_id* again after :data:`RETRY_S`, in this process."""
    _later[row_id] = _clock() + RETRY_S


def _forget() -> None:
    """Drop the old times, so the two maps stay small."""
    now = _clock()
    for key in [k for k, at in _later.items() if at <= now]:
        del _later[key]
    for key in [k for k, at in _served.items() if at < now - RETRY_S]:
        del _served[key]


async def scan(org: str) -> int:
    """Start the waiting changes of *org* that have a place now. It never raises, so a fault
    stops no other organization and no schedule. ``scheduler.scan_due_waits`` is the one caller,
    and *org* comes from its own list. Answers the number of runs that it started."""
    if not studio_write_on(org):
        return 0
    from gateway.routes.workflows import record_again

    _forget()
    await record_again.stuck(org)  # BRAIN-5f-3c
    started, end = 0, _clock() + SCAN_MAX_S
    try:
        async with asyncio.timeout(ASK_MAX_S), _tenant_session(org) as db:
            flows = (await db.execute(text(_FLOWS_SQL), {"org": org})).fetchall()
    except Exception as exc:
        _log.warning("workflows.record_line_unread", organization_id=org, error=type(exc).__name__)
        return 0
    for flow in sorted(flows, key=lambda f: _served.get(f.wid, 0.0)):
        if _clock() >= end:
            break
        _served[flow.wid] = _clock()
        try:
            if flow.gone:
                await _end(org, flow.wid, NO_WORKFLOW)
                continue
            if flow.old:
                async with asyncio.timeout(ASK_MAX_S), _tenant_session(org) as db:
                    await db.execute(text(_OLD_SQL), {"wid": flow.wid, "err": OLD_REASON})
            started += await _advance(org, flow.wid, min(end, _clock() + FLOW_MAX_S))
        except Exception as exc:  # one workflow must not hide the others
            _log.warning("workflows.record_line_failed", workflow_id=flow.wid,
                         error=type(exc).__name__)
    return started
