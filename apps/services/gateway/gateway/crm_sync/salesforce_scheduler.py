"""The schedule of the Salesforce mirror (WS-MIR MIR-1c, ``crm_connectors.md`` §7.5).

Every :data:`TICK_SECONDS` the loop looks at the orgs of
``SALESFORCE_MIRROR_ORGS``. It is its own loop, in the idiom of
``crm_sync/scheduler.py`` and ``kb_sync/scheduler.py``, and it does not join
the Zoho loop.

**Which orgs.** The org ids come from the flag. Only the entry ``*`` lists
the orgs through ``scheduler._organization_ids()``, the one unbound read of
the CRM mirror. With the flag empty, a tick makes no DB call and no HTTP
call. An org never comes from a request (R5).

**When an org is due.** All of these hold:

* ``salesforce_mirror.mirror_allowed`` and ``API_CONNECTIONS_ORGS`` hold it,
* it has a ``connected`` Salesforce connection,
* no live run holds ``salesforce:lock``,
* its budget of 24 hours is not spent,
* its last run ended at least :func:`interval` ago, or it never ran, or its
  last run never ended (a dead run whose lock is stale).

The check is one ``tenant_session(org)`` and no provider call.

**The start.** A due org starts through ``salesforce_mirror.start``, so the
claim on ``salesforce:lock`` and ``MAX_RUNS`` apply. Two ticks at the same
moment make one run. The run itself goes on in the background, and binds
``tenant_session(org)`` for each step.

**Always on.** :func:`start_salesforce_mirror_sync` always starts the loop,
so a reload of the flag (SIGHUP) applies with no restart. The flag gate is in
each tick, not in ``main.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
import math
import uuid
from datetime import timedelta
from typing import Any

from acb_common import get_logger
from acb_common.api_connections_flag import api_connections_allowed
from acb_common.db import tenant_session
from sqlalchemy import text

from gateway.connections import store
from gateway.crm_sync import salesforce_mirror as mirror
from gateway.crm_sync import scheduler as crm_scheduler

_log = get_logger("crm.salesforce_scheduler")

#: How often the loop looks for a due org.
TICK_SECONDS = 60.0
#: The least time between two runs of one org.
MIN_INTERVAL = timedelta(minutes=15)
#: The longest time that the spend of a run can add between two runs.
MAX_INTERVAL = timedelta(hours=6)
#: Time to wait for a run in progress when the gateway stops.
STOP_GRACE_SECONDS = 30.0

_task: asyncio.Task[None] | None = None
_stopping = asyncio.Event()
#: The runs that a tick started, so a stop can wait for them.
_started: set[asyncio.Task[Any]] = set()


def interval(last_calls: int | None, allowance: int) -> timedelta:
    """The time between two runs: ``max(15 min, ceil(calls*86400/allowance))``,
    at most 6 hours. A run that spent more calls spaces the next one, so the
    mean spend stays inside the allowance of 24 hours."""
    calls = max(int(last_calls or 0), 0)
    spaced = timedelta(seconds=math.ceil(calls * 86_400 / max(int(allowance), 1)))
    return min(max(MIN_INTERVAL, spaced), MAX_INTERVAL)


def _is_org_id(value: str) -> bool:
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


async def org_ids() -> list[str]:
    """The orgs that a tick looks at. Empty flag: no entry and no DB call."""
    listed = mirror.listed_orgs()
    if not listed:
        return []
    if "*" in listed:
        return [str(o).lower() for o in await crm_scheduler._organization_ids()]
    return sorted(o for o in listed if _is_org_id(o))


_STATE_SQL = (
    "SELECT module, cursor_state, now() AS db_now FROM crm_sync_cursors "
    "WHERE organization_id = CAST(:org AS uuid) AND module IN (:lock, :run, :budget)"
)


async def is_due(org: str) -> bool:
    """Is a run due for *org*? One tenant session, no provider call."""
    if not mirror.mirror_allowed(org) or not api_connections_allowed(org):
        return False
    async with tenant_session(org) as db:
        row = await store.get(db, org, mirror.PROVIDER, mirror.OWNING_APP)
        if row is None or row.status != store.STATUS_CONNECTED:
            return False
        found = (await db.execute(text(_STATE_SQL), {
            "org": org, "lock": mirror.LOCK_KEY, "run": mirror.RUN_KEY,
            "budget": mirror.BUDGET_KEY,
        })).fetchall()
        db_now = (await db.execute(text(mirror._NOW_SQL))).scalar()
    states = {str(r.module): mirror._state_of(r.cursor_state) for r in found}
    if mirror._active(states.get(mirror.LOCK_KEY, {}), db_now):
        return False
    budget = mirror.budget_view(states.get(mirror.BUDGET_KEY, {}), db_now)
    if int(budget["left"] or 0) <= 0:
        return False
    last = states.get(mirror.RUN_KEY, {})
    finished = mirror._when(last.get("finished_at"))
    if finished is None:
        return True
    calls = last.get("calls") if isinstance(last.get("calls"), int) else 0
    return db_now - finished >= interval(calls, int(budget["allowance"] or 1))


async def run_tick() -> list[str]:
    """Start a run for each due org. Returns the ids of the runs it started."""
    started: list[str] = []
    for org in await org_ids():
        if _stopping.is_set():
            break
        try:
            if not await is_due(org):
                continue
            run_id = await mirror.start(org)
        except mirror.TooManyRuns:
            break
        except (mirror.RunActive, mirror.NoConnection):
            continue
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # one org must not hide the others
            _log.warning("crm.salesforce_scheduler.tick_failed class=%s", type(exc).__name__)
            continue
        started.append(run_id)
        task = mirror._runs.get(run_id)
        if task is not None:
            _started.add(task)
            task.add_done_callback(_started.discard)
    if started:
        _log.info("crm.salesforce_scheduler.started runs=%s", len(started))
    return started


async def _loop() -> None:
    while not _stopping.is_set():
        try:
            await run_tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # never let one bad tick end the loop
            _log.warning("crm.salesforce_scheduler.loop_error class=%s", type(exc).__name__)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(_stopping.wait(), timeout=TICK_SECONDS)


async def start_salesforce_mirror_sync() -> bool:
    """Start the loop. Idempotent. It always starts, so a reload of
    ``SALESFORCE_MIRROR_ORGS`` applies. Each tick reads the flag."""
    global _task
    if _task is not None and not _task.done():
        return True
    _stopping.clear()
    _task = asyncio.get_running_loop().create_task(_loop(), name="salesforce-mirror-sync")
    _log.info("crm.salesforce_scheduler.started_loop tick_secs=%s", TICK_SECONDS)
    return True


async def stop_salesforce_mirror_sync() -> None:
    """Stop the loop, and wait for each run that a tick started. A run that
    does not end in time is cancelled, and it writes ``cancelled``. Safe
    when the loop never started."""
    global _task
    _stopping.set()
    task, _task = _task, None
    pending = {t for t in (task, *_started) if t is not None and not t.done()}
    if not pending:
        return
    _done, late = await asyncio.wait(pending, timeout=STOP_GRACE_SECONDS)
    for t in late:
        _log.warning("crm.salesforce_scheduler.stop_timed_out")
        t.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await t


def loop_running() -> bool:
    return _task is not None and not _task.done()


__all__ = [
    "MAX_INTERVAL",
    "MIN_INTERVAL",
    "TICK_SECONDS",
    "interval",
    "is_due",
    "loop_running",
    "org_ids",
    "run_tick",
    "start_salesforce_mirror_sync",
    "stop_salesforce_mirror_sync",
]
