"""The daily end of old data backups of Studio apps (STU-MCP S3a, task 6507).

Spec: ``project-docs/specs/ai_studio.md`` §6.9. Each day this loop deletes the
expired backups of each org, through ``data_backups.drop_expired``, in small
transactions. The model is ``gateway/datasets/sweep.py``.

**One org at a time.** :func:`_organization_ids` reads the RLS-exempt
``organization`` table, the one unbound read of this loop (a tenant-discovery
site registered in ``tests/unit/test_db_engine_seam.py``). Each delete then
runs in a ``tenant_session`` of one org.

**No flag.** An old copy of member data must go, also when
``STUDIO_DATA_HANDOVER_ORGS`` goes off. With no backup, an org costs one
indexed read. This module runs no SQL on the backup tables.

Fence, R8: ``tests/unit/test_studio_data_backup_r8.py``.
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass

from acb_common import get_logger
from sqlalchemy import text

from gateway.db import get_db
from gateway.studio import data_backups

_log = get_logger("gateway.studio.backups_loop")

#: Seconds between two ticks: one day.
TICK_SECONDS = 86400.0

#: Seconds from the start to the first tick, so a restart deletes nothing at once.
FIRST_DELAY_SECONDS = 900.0

#: Seconds to wait for a tick in progress when the gateway stops.
STOP_GRACE_SECONDS = 30.0

_task: asyncio.Task[None] | None = None
_stopping = asyncio.Event()


@dataclass
class TickResult:
    """What one tick did. A test reads it, and the log line prints it."""

    orgs: int = 0
    backups: int = 0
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
    """Delete the expired backups of one org, in sessions bound to that org."""
    result.backups += await data_backups.drop_expired(org)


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
            _log.warning("studio.backups.org_failed", error=type(exc).__name__)
    if result.backups or result.failed:
        _log.info("studio.backups.tick", orgs=result.orgs, backups=result.backups,
                  failed=result.failed)
    return result


async def _wait(seconds: float) -> None:
    """Wait *seconds*, or less when the gateway stops."""
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(_stopping.wait(), timeout=seconds)


async def _loop() -> None:
    await _wait(FIRST_DELAY_SECONDS)
    while not _stopping.is_set():
        try:
            await run_tick()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # never let one bad tick end the loop
            _log.warning("studio.backups.loop_error", error=type(exc).__name__)
        await _wait(TICK_SECONDS)


async def start_studio_backups() -> bool:
    """Start the loop. Idempotent. It reads no flag (see the module doc)."""
    global _task
    if _task is not None and not _task.done():
        return True
    _stopping.clear()
    _task = asyncio.get_running_loop().create_task(_loop(), name="studio-backups")
    _log.info("studio.backups.started", tick_secs=TICK_SECONDS)
    return True


async def stop_studio_backups() -> None:
    """Stop the loop and wait for a tick in progress. Safe when it never
    started."""
    global _task
    _stopping.set()
    task, _task = _task, None
    if task is None or task.done():
        return
    _done, pending = await asyncio.wait({task}, timeout=STOP_GRACE_SECONDS)
    for still in pending:
        _log.warning("studio.backups.stop_timed_out")
        still.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await still


__all__ = [
    "FIRST_DELAY_SECONDS",
    "TICK_SECONDS",
    "TickResult",
    "run_org",
    "run_tick",
    "start_studio_backups",
    "stop_studio_backups",
]
