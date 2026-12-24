"""The sweep of expired datasets (WS-DATA DATA-2a, ``datasets.md`` §5.4).

Every :data:`SWEEP_EVERY_SECS` this loop deletes the expired and failed sets
of each org, through ``store.sweep_org``. That function deletes the rows in
batches of ``bounds.SWEEP_BATCH_ROWS``, each in its own short session, so a
delete never holds a long lock.

**One org at a time.** :func:`_organization_ids` reads the RLS-exempt
``organization`` table, the one unbound read of this loop (a tenant-discovery
site registered in ``tests/unit/test_db_engine_seam.py``). Each org then runs
in its own ``tenant_session(org)``, and one session never binds a second org.
The model is ``gateway/agent_run_sweep.py``.

**No flag.** The loop reads no flag, so a set never outlives its life when
``DATASETS_ORGS`` goes off. A tick of an org with no set costs one indexed
read. This module runs no SQL on the two tables of the store.

Fences: ``tests/unit/test_datasets_r8.py`` (the sweep of org A deletes no row
of org B) and ``tests/unit/test_db_engine_seam.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass

from acb_common import get_logger
from sqlalchemy import text

from gateway.datasets import store
from gateway.db import get_db

_log = get_logger("gateway.datasets.sweep")

#: Seconds between two ticks. A set lives 24 hours (§11.2), so a tick every
#: 15 minutes deletes it soon after its life ends.
SWEEP_EVERY_SECS = 900.0

#: The most sets that one org deletes in one tick, the oldest first.
MAX_SETS_PER_ORG = 100

#: Seconds to wait for a tick in progress when the gateway stops.
STOP_GRACE_SECONDS = 30.0

_task: asyncio.Task[None] | None = None
_stopping = asyncio.Event()


@dataclass
class TickResult:
    """What one tick did. A test reads it, and the log line prints it."""

    orgs: int = 0
    sets: int = 0
    rows: int = 0
    failed: int = 0


async def _organization_ids() -> list[str]:
    """Every organization id, from the RLS-EXEMPT ``organization`` table.

    The one unbound read of this loop (a tenant-discovery site).
    """
    db = await get_db()
    try:
        rows = (await db.execute(text("SELECT id FROM organization ORDER BY id"))).fetchall()
    finally:
        await db.close()
    return [str(r.id) for r in rows]


async def run_org(org: str, result: TickResult) -> None:
    """Sweep one org, in sessions bound to that org only."""
    swept = await store.sweep_org(org, max_sets=MAX_SETS_PER_ORG)
    result.sets += swept.sets
    result.rows += swept.rows


async def run_tick() -> TickResult:
    """One pass over every org. A failure of one org never hides the others."""
    result = TickResult()
    orgs = await _organization_ids()
    result.orgs = len(orgs)
    for org in orgs:
        if _stopping.is_set():
            break
        try:
            await run_org(org, result)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # one org must not hide the others
            result.failed += 1
            _log.warning("datasets.sweep.org_failed", error=type(exc).__name__)
    if result.sets or result.failed:
        _log.info("datasets.sweep.tick", orgs=result.orgs, sets=result.sets,
                  rows=result.rows, failed=result.failed)
    return result


async def _loop() -> None:
    while not _stopping.is_set():
        try:
            await run_tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # never let one bad tick end the loop
            _log.warning("datasets.sweep.loop_error", error=type(exc).__name__)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(_stopping.wait(), timeout=SWEEP_EVERY_SECS)


async def start_dataset_sweep() -> bool:
    """Start the sweep. Idempotent. It reads no flag (see the module doc)."""
    global _task
    if _task is not None and not _task.done():
        return True
    _stopping.clear()
    _task = asyncio.get_running_loop().create_task(_loop(), name="dataset-sweep")
    _log.info("datasets.sweep.started", tick_secs=SWEEP_EVERY_SECS)
    return True


async def stop_dataset_sweep() -> None:
    """Stop the sweep and wait for a tick in progress. Safe when it never
    started."""
    global _task
    _stopping.set()
    task, _task = _task, None
    if task is None or task.done():
        return
    _done, pending = await asyncio.wait({task}, timeout=STOP_GRACE_SECONDS)
    for still in pending:
        _log.warning("datasets.sweep.stop_timed_out")
        still.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await still


__all__ = [
    "MAX_SETS_PER_ORG",
    "SWEEP_EVERY_SECS",
    "TickResult",
    "run_org",
    "run_tick",
    "start_dataset_sweep",
    "stop_dataset_sweep",
]
