"""The daily sweep of the files that members upload to Studio apps (STU-FILE Q9).

Spec: ``project-docs/specs/ai_studio_rows/STU-FILE.md`` Q9, slice 5 (task
5773). Fence, R8: ``tests/unit/test_studio_files_sweep_r8.py``.

**The one place that deletes the bytes of an upload.** No route and no write
deletes an object. A record delete and a package delete cascade to the file
rows and run no code of ours, and a put can commit with no row. So the sweep
lists the keys of each org and deletes each one that no row names.

**One tick, for each org**, in this order:

1. ``files_store.drop_stale_staged``: the staged rows older than
   :data:`files_store.STAGED_HOURS`, at most 500.
2. ``files_store.drop_released``: the released rows, at most 500. The two run in
   one ``tenant_session(org)``, and it COMMITS before any object goes. So a
   rollback never leaves a row whose bytes are gone.
3. ``object_store.list_keys``: the keys under ``<org>/studio-files/``, with no
   session open. The seam makes the prefix from its tenant check.
4. For each key older than :data:`ORPHAN_AGE`: ``files_store.held_keys`` reads
   which ones a row holds, 1000 in one statement, and ``object_store.delete``
   deletes the others. A young key stays, because the upload route puts the
   object before it writes the row.

**A failed list deletes no object of that org.** It writes
``studio.files_sweep.list_failed`` at the level error, with the org id and the
error type. A failed delete writes ``studio.files_sweep.delete_failed``. The next
tick tries both again.

**The clock guard.** The first statement of an org reads ``now()`` of the
database. When the host clock differs by more than :data:`MAX_CLOCK_SKEW`, the
tick skips the org, because a wrong clock could delete a file that a member
still saves. Each cutoff comes from the database clock.

**The model.** ``package_host/expiry_loop.py``: the start, the stop, the first
delay and the error rules are the same.

**The log.** Counts only, with the org id. Never a file name or a key.

**Dark.** ``STUDIO_FILE_SWEEP_ENABLED`` (default OFF) gates the START inside
:func:`start_files_sweep`. Only a restart changes it. Each tick checks it too,
and a tick with the switch off, or with the object store off, reads nothing.
⚠️ The sweep deletes each object that THIS database does not name. So the
database and the bucket of a box must be a pair.

``_organization_ids`` is the one unbound read, a tenant-discovery site that
``tests/unit/test_db_engine_seam.py`` registers. A tick visits every org, also
one that ``STUDIO_FILE_UPLOAD_ORGS`` leaves out now, because its removed files
must go too.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_common import get_logger, get_settings, object_store
from sqlalchemy import text

from gateway.db import get_db, tenant_session
from gateway.studio import files_store

_log = get_logger("gateway.studio.files_sweep")

#: Seconds between two ticks: one day.
TICK_SECONDS = 86400.0

#: Seconds from the start to the first tick. It is not the delay of the package
#: expiry (600), so the two daily loops do not start at one time.
FIRST_DELAY_SECONDS = 900.0

#: Seconds to wait for a tick in progress when the gateway stops.
STOP_GRACE_SECONDS = 30.0

#: The largest difference between the host clock and the database clock.
MAX_CLOCK_SKEW = timedelta(minutes=5)

#: A staged row that no write claimed goes after this time. A card lives at
#: most 24 hours, so no card that can still spend names a swept row.
STAGED_AGE = timedelta(hours=files_store.STAGED_HOURS)

#: An object that no row names goes after this time. The upload route puts the
#: object and then writes its row, so a young object can still get one.
ORPHAN_AGE = timedelta(hours=1)

#: The failed deletes after which a tick leaves the org. A store that is down
#: then does not hold the tick for hours.
MAX_DELETE_FAILURES = 20

_task: asyncio.Task[None] | None = None
_stopping = asyncio.Event()


def utc_now() -> datetime:
    """The clock of the host, with a time zone."""
    return datetime.now(UTC)


@dataclass
class TickResult:
    """What one tick did. A test reads it, and the log line prints it."""

    orgs: int = 0
    staged: int = 0
    released: int = 0
    objects: int = 0
    list_failed: int = 0
    delete_failed: int = 0
    failed: int = 0
    skipped_skew: int = 0


class _ClockSkew(Exception):
    """Raised inside the tenant session, so the session rolls back."""

    def __init__(self, seconds: float) -> None:
        super().__init__(seconds)
        self.seconds = seconds


def sweep_enabled() -> bool:
    """True when ``STUDIO_FILE_SWEEP_ENABLED`` is on. Default OFF. The one
    reader of the setting."""
    return bool(getattr(get_settings(), "studio_file_sweep_enabled", False))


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


async def db_now(db: Any) -> datetime:
    """The clock of the database: ``now()``, the start of this transaction."""
    return (await db.execute(text("SELECT now()"))).scalar_one()


async def _drop_rows(org: str, *, clock: Callable[[], datetime],
                     db_clock: Callable[[Any], Awaitable[datetime]]
                     ) -> tuple[datetime, int, int]:
    """Steps 1 and 2, in ONE session that commits: the time of the database, and
    the counts of the staged and the released rows that went."""
    async with tenant_session(org) as db:
        now = await db_clock(db)
        skew = abs(now - clock())
        if skew > MAX_CLOCK_SKEW:
            raise _ClockSkew(skew.total_seconds())
        staged = await files_store.drop_stale_staged(db, cutoff=now - STAGED_AGE)
        released = await files_store.drop_released(db, cutoff=now)
    return now, staged, released


async def _drop_orphans(org: str, keys: list[str], result: TickResult) -> None:
    """Step 4: delete each object of *keys* that no row of *org* names."""
    failures, last = 0, ""
    for at in range(0, len(keys), files_store.MAX_KEYS_PER_READ):
        if _stopping.is_set() or failures >= MAX_DELETE_FAILURES:
            break
        batch = keys[at:at + files_store.MAX_KEYS_PER_READ]
        async with tenant_session(org) as db:
            held = await files_store.held_keys(db, batch)
        for key in batch:
            if _stopping.is_set() or failures >= MAX_DELETE_FAILURES:
                break
            if key in held:
                continue
            try:
                await object_store.delete(key, organization_id=org)
            except Exception as exc:  # the next tick tries this key again
                failures, last = failures + 1, type(exc).__name__
            else:
                result.objects += 1
    if failures:
        result.delete_failed += failures
        _log.error("studio.files_sweep.delete_failed", org=org, count=failures, error=last)


async def run_org(org: str, result: TickResult, *,
                  clock: Callable[[], datetime] = utc_now,
                  db_clock: Callable[[Any], Awaitable[datetime]] = db_now) -> None:
    """One org's share of a tick. A skewed clock skips the org, and a failed
    list ends it with no delete of an object."""
    try:
        now, staged, released = await _drop_rows(org, clock=clock, db_clock=db_clock)
    except _ClockSkew as exc:
        result.skipped_skew += 1
        _log.warning("studio.files_sweep.clock_skew", org=org, skew_secs=round(exc.seconds))
        return
    result.staged += staged
    result.released += released
    try:
        listed = await object_store.list_keys(files_store.UPLOAD_SLUG, organization_id=org)
    except Exception as exc:  # never read a failed list as a list with no keys
        result.list_failed += 1
        _log.error("studio.files_sweep.list_failed", org=org, error=type(exc).__name__)
        return
    before = result.objects
    await _drop_orphans(org, [k.key for k in listed if k.modified < now - ORPHAN_AGE], result)
    if staged or released or result.objects > before:
        _log.info("studio.files_sweep.org", org=org, staged=staged, released=released,
                  objects=result.objects - before)


async def run_tick(*, clock: Callable[[], datetime] = utc_now) -> TickResult:
    """One pass over every org. With the switch off, or the object store off, it
    reads nothing."""
    result = TickResult()
    if not sweep_enabled() or not object_store.enabled():
        return result
    orgs = await _organization_ids()
    result.orgs = len(orgs)
    for org in orgs:
        if _stopping.is_set():
            break
        try:
            await run_org(org, result, clock=clock)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # one org must not hide the others
            result.failed += 1
            _log.warning("studio.files_sweep.org_failed", org=org, error=type(exc).__name__)
    _log.info("studio.files_sweep.tick", orgs=result.orgs, staged=result.staged,
              released=result.released, objects=result.objects,
              list_failed=result.list_failed, delete_failed=result.delete_failed,
              failed=result.failed, skipped_skew=result.skipped_skew)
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
            _log.warning("studio.files_sweep.loop_error", error=type(exc).__name__)
        await _wait(TICK_SECONDS)


async def start_files_sweep() -> bool:
    """Start the loop when ``STUDIO_FILE_SWEEP_ENABLED`` is on. Idempotent.

    With the switch off it starts no task, logs once, and returns False.
    """
    global _task
    if not sweep_enabled():
        _log.info("studio.files_sweep.disabled")
        return False
    if _task is not None and not _task.done():
        return True
    _stopping.clear()
    _task = asyncio.get_running_loop().create_task(_loop(), name="studio-files-sweep")
    _log.info("studio.files_sweep.started", tick_secs=TICK_SECONDS,
              first_delay_secs=FIRST_DELAY_SECONDS)
    return True


async def stop_files_sweep() -> None:
    """Stop the loop and wait for a tick in progress. Safe when it never
    started."""
    global _task
    _stopping.set()
    task, _task = _task, None
    if task is None or task.done():
        return
    _done, pending = await asyncio.wait({task}, timeout=STOP_GRACE_SECONDS)
    for still in pending:
        _log.warning("studio.files_sweep.stop_timed_out")
        still.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await still


def loop_running() -> bool:
    return _task is not None and not _task.done()


__all__ = [
    "FIRST_DELAY_SECONDS",
    "MAX_CLOCK_SKEW",
    "MAX_DELETE_FAILURES",
    "ORPHAN_AGE",
    "STAGED_AGE",
    "STOP_GRACE_SECONDS",
    "TICK_SECONDS",
    "TickResult",
    "db_now",
    "loop_running",
    "run_org",
    "run_tick",
    "start_files_sweep",
    "stop_files_sweep",
    "sweep_enabled",
    "utc_now",
]
