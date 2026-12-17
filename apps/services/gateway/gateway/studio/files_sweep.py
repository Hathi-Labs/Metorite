"""The daily sweep of the files that members upload to Studio apps (STU-FILE Q9).

Spec: ``project-docs/specs/ai_studio_rows/STU-FILE.md`` Q9, slice 5 (task
5773). Fence, R8: ``tests/unit/test_studio_files_sweep_r8.py``.

**The one place that deletes the bytes of an upload.** No route and no write
deletes an object. A record delete and a package delete cascade to the file
rows and run no code of ours, and a put can commit with no row. So the sweep
lists the keys of each org and deletes each one that no row names.

**One rule: only a RELEASED row loses its object at the next tick** (owner
question Q3: a member removed that file). Every other key that no row names
waits :data:`KEPT_AGE` first, from the tick that saw it first. A restore of the
database then costs no file for that time.

**One tick, for each org**, in this order:

1. ``files_store.drop_stale_staged``: the staged rows older than
   :data:`files_store.STAGED_HOURS`, at most 500. Their keys wait.
2. ``files_store.drop_released``: the released rows, at most 500. The two run in
   one ``tenant_session(org)`` with the audit row of the released keys, and it
   COMMITS before any object goes. So a rollback never leaves a row whose bytes
   are gone.
3. ``object_store.list_keys``: the keys under ``<org>/studio-files/``, with no
   session open. The seam makes the prefix from its tenant check.
4. :func:`_choose`: which keys go, and which keys wait. It writes their audit
   rows, and it COMMITS.
5. ``object_store.delete`` of each key that goes.

**A failed list deletes no object of that org.** It writes
``studio.files_sweep.list_failed`` at the level error, with the org id and the
error type. A failed delete writes ``studio.files_sweep.delete_failed``. The next
tick tries both again.

**A database that lost rows (reviews of slice 5).** ``files_store.held_keys`` is
the dangerous read. A restore of an older night, or a ``pg_restore`` that fails
on ``studio_record_files``, gives an answer that lacks live rows. Each file of
that gap then looks like an orphan. So the sweep does three things:

* **It waits**, as above. The box keeps 14 nights of backups.
* **It brakes.** More than :data:`MAX_ORPHANS` orphans of an org, when they are
  more than :data:`MAX_ORPHAN_SHARE` of its keys, never go, whatever their age. A
  person lets the keys of a real bulk delete go (``backup_and_restore.md``
  section 3b).
* **It says so**, with ``studio.files_sweep.kept`` at the level error. The brake
  (``too_many``) says it at each tick. These two say it once, for new orphans:
  ``no_row_left`` (no row of the org names any key) and ``unseen`` (no audit row
  of an upload names the key, so this database never saw that upload).

**The audit rows.** ``app_audit`` holds the random part of each key, and a key
names no file. An :data:`OP_DELETE` row holds keys that go, and it commits before
the first delete. An :data:`OP_KEEP` row holds keys that wait. An
:data:`OP_CLEAR` row takes both marks off a key that a row names again, so a
second loss starts the wait again. A key that a row names never goes.

⚠️ **There is no copy of the bucket today** (MT-1g-2 is not built), so a delete is
final. Do not switch the sweep on before that copy exists.

**The clock guard.** The first statement of an org reads ``now()`` of the
database. When the host clock differs by more than :data:`MAX_CLOCK_SKEW`, the
tick skips the org, because a wrong clock could delete a file that a member
still saves. Each cutoff comes from the database clock.

**The model.** ``package_host/expiry_loop.py``: the start, the stop, the first
delay and the error rules are the same.

**The log.** Counts only, with the org id. Never a file name or a key. The keys
are in the audit rows.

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
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_common import get_logger, get_settings, object_store
from sqlalchemy import text

from gateway.db import get_db, tenant_session
from gateway.routes.apps._common import record_app_audit_in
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

#: A staged row that no write claimed goes after this time. A card that a member
#: opens after the first 24 hours can outlive the row. Its Approve is then
#: refused with "Upload it again", and nothing is written.
STAGED_AGE = timedelta(hours=files_store.STAGED_HOURS)

#: An object that no row names is an orphan after this time. The upload route puts
#: the object and then writes its row, so a young object can still get one.
ORPHAN_AGE = timedelta(hours=1)

#: The failed deletes after which a tick leaves the org. A store that is down
#: then does not hold the tick for hours.
MAX_DELETE_FAILURES = 20

# ── A database that lost rows ────────────────────────────────────────────────

#: How long an orphan waits, from the tick that saw it first. The box keeps 14
#: nights of backups, so a person has two times that to bring the rows back.
KEPT_AGE = timedelta(days=30)

#: The audit rows that a tick reads back. It is longer than :data:`KEPT_AGE`.
PAST_DAYS = 60

#: The orphans of one org that the brake lets go, whatever share of the keys they
#: are. It is the most files that one ``many`` field holds, so the delete of one
#: record never reaches the brake.
MAX_ORPHANS = 20

#: Past :data:`MAX_ORPHANS`, the largest share of the keys that may have no row. A
#: month of normal deletes stays below a tenth of the files of an org. The lost
#: rows of a table pass it.
MAX_ORPHAN_SHARE = 0.10

#: The app, the actor and the three ops of the audit rows. ``app_audit.app_id`` is
#: NOT NULL and has no foreign key, and an orphan names no app.
NO_APP = "00000000-0000-0000-0000-000000000000"
ACTOR = "system:studio-files-sweep"
OP_DELETE = "files_sweep"
OP_KEEP = "files_sweep_kept"
OP_CLEAR = "files_sweep_cleared"

#: Why the sweep writes its error line.
TOO_MANY, NO_ROW_LEFT, UNSEEN = "too_many", "no_row_left", "unseen"

#: What a person does. The error line of the sweep holds it.
KEPT_TEXT = (
    "Was this database restored, or did it lose rows? Then set STUDIO_FILE_SWEEP_ENABLED=false, "
    "restart the gateway, and bring the rows back. Did the members delete these files? Then read "
    "backup_and_restore.md section 3b.")

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: Each mark that the sweep put on a key of the bound org, oldest first.
_PAST_SQL = (
    "SELECT a.detail->>'op', a.at, k FROM app_audit a, "
    "jsonb_array_elements_text(a.detail->'keys') AS k "
    f"WHERE a.organization_id = {_BOUND_ORG} AND a.app_id = CAST(:app AS uuid) "
    f"AND a.at > now() - make_interval(days => :days) "
    f"AND a.detail->>'op' IN ('{OP_DELETE}', '{OP_KEEP}', '{OP_CLEAR}') ORDER BY a.at, a.id"
)

#: The keys among *names* that an audit row of an upload holds (the upload route
#: writes ``key``). ``'upload'`` is a literal, so ``studio_upload_rate_idx`` serves
#: the read (see ``files_store.UPLOAD_RATE_SQL``).
_SEEN_SQL = (
    "SELECT detail->>'key' FROM app_audit "
    f"WHERE organization_id = {_BOUND_ORG} AND detail->>'op' = 'upload' "
    "AND detail->>'key' = ANY(CAST(:names AS text[]))"
)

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
    kept: int = 0
    list_failed: int = 0
    delete_failed: int = 0
    failed: int = 0
    skipped_skew: int = 0


@dataclass
class Choice:
    """What :func:`_choose` decided for one org: the keys that go, the count of
    the keys that wait, and why the sweep writes its error line, or ``""``."""

    go: list[str] = field(default_factory=list)
    kept: int = 0
    reason: str = ""
    listed: int = 0
    held: int = 0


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


def _name(key: str) -> str:
    """The random part of *key*. An audit row holds no more of it, because the row
    belongs to the org already."""
    return key.rsplit("/", 1)[1]


async def _audit(db: Any, op: str, keys: Sequence[str]) -> None:
    """One audit row for each 1000 *keys*, in the open session."""
    for at in range(0, len(keys), files_store.MAX_KEYS_PER_READ):
        batch = [_name(key) for key in keys[at:at + files_store.MAX_KEYS_PER_READ]]
        await record_app_audit_in(db, app_id=NO_APP, user_email=ACTOR, kind="action",
                                  detail={"op": op, "keys": batch})


async def _drop_rows(org: str, *, clock: Callable[[], datetime],
                     db_clock: Callable[[Any], Awaitable[datetime]]
                     ) -> tuple[datetime, int, int]:
    """Steps 1 and 2, in ONE session that commits: the time of the database, and
    the counts of the staged and the released rows that went. The audit row of
    the released keys is in the same transaction."""
    keys: list[str] = []
    async with tenant_session(org) as db:
        now = await db_clock(db)
        skew = abs(now - clock())
        if skew > MAX_CLOCK_SKEW:
            raise _ClockSkew(skew.total_seconds())
        staged = await files_store.drop_stale_staged(db, cutoff=now - STAGED_AGE)
        released = await files_store.drop_released(db, cutoff=now, keys=keys)
        await _audit(db, OP_DELETE, keys)
    return now, staged, released


async def _past(db: Any, org: str) -> tuple[set[str], dict[str, datetime]]:
    """The marks of the keys of *org*: the keys that the sweep chose, and the keys
    that wait, each with the time of its first mark. A cleared key has none."""
    chosen: set[str] = set()
    waits: dict[str, datetime] = {}
    rows = (await db.execute(text(_PAST_SQL), {"app": NO_APP, "days": PAST_DAYS})).all()
    for op, at, name in rows:
        key = f"{org}/{files_store.UPLOAD_SLUG}/{name}"
        if op == OP_DELETE:
            chosen.add(key)
        elif op == OP_KEEP:
            waits.setdefault(key, at)
        else:
            chosen.discard(key)
            waits.pop(key, None)
    return chosen, waits


def brake(keys: int, orphans: int) -> bool:
    """True when the sweep holds each orphan of an org. *keys* is the count of the
    old keys, less the ones that the sweep chose itself, and *orphans* the ones
    among them that no row names."""
    return orphans > MAX_ORPHANS and orphans > MAX_ORPHAN_SHARE * keys


async def _unseen(db: Any, keys: Sequence[str]) -> bool:
    """True when no audit row of an upload names some key of *keys*."""
    names = {_name(key) for key in keys}
    if not names:
        return False
    rows = (await db.execute(text(_SEEN_SQL), {"names": sorted(names)})).all()
    return not names <= {str(r[0]) for r in rows}


async def _choose(org: str, listed: list[object_store.ListedKey], now: datetime) -> Choice:
    """Step 4: the keys that go, and the keys that wait (module docstring). It
    reads which keys a row names, and writes the marks, in ONE session that
    commits."""
    async with tenant_session(org) as db:
        chosen, waits = await _past(db, org)
        # A key that the sweep chose needs no age: its row went before.
        old = [k.key for k in listed if k.key in chosen or k.modified < now - ORPHAN_AGE]
        held: set[str] = set()
        for at in range(0, len(old), files_store.MAX_KEYS_PER_READ):
            held |= await files_store.held_keys(db, old[at:at + files_store.MAX_KEYS_PER_READ])
        # A row names the key again, so no old mark may count at the next loss.
        await _audit(db, OP_CLEAR, sorted(k for k in held if k in chosen or k in waits))
        mine = [k for k in old if k in chosen and k not in held]
        orphans = [k for k in old if k not in chosen and k not in held]
        fresh = [k for k in orphans if k not in waits]
        keys = len(old) - len(mine)
        stopped = brake(keys, len(orphans))
        due = [] if stopped else [k for k in orphans if k in waits and waits[k] < now - KEPT_AGE]
        await _audit(db, OP_KEEP, fresh)
        await _audit(db, OP_DELETE, due)
        if stopped:
            reason = TOO_MANY
        elif fresh and not held:
            reason = NO_ROW_LEFT
        else:
            reason = UNSEEN if await _unseen(db, fresh) else ""
    return Choice(go=mine + due, kept=len(orphans) - len(due), reason=reason, listed=keys,
                  held=len(held))


async def _delete(org: str, keys: list[str], result: TickResult) -> None:
    """Step 5: delete each object of *keys*. Each one is in an audit row now."""
    failures, last = 0, ""
    for key in keys:
        if _stopping.is_set() or failures >= MAX_DELETE_FAILURES:
            break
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
        listed = await object_store.list_keys(
            files_store.UPLOAD_SLUG, organization_id=org, stop=_stopping.is_set)
    except object_store.ObjectListStopped:
        return  # the gateway stops, and the next tick starts again
    except Exception as exc:  # never read a failed list as a list with no keys
        result.list_failed += 1
        _log.error("studio.files_sweep.list_failed", org=org, error=type(exc).__name__)
        return
    if not listed:
        return
    choice = await _choose(org, listed, now)
    result.kept += choice.kept
    if choice.reason:
        _log.error("studio.files_sweep.kept", org=org, reason=choice.reason, kept=choice.kept,
                   listed=choice.listed, held=choice.held, do=KEPT_TEXT)
    before = result.objects
    await _delete(org, choice.go, result)
    if staged or released or choice.kept or result.objects > before:
        _log.info("studio.files_sweep.org", org=org, staged=staged, released=released,
                  objects=result.objects - before, kept=choice.kept)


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
              released=result.released, objects=result.objects, kept=result.kept,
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
    "KEPT_AGE",
    "KEPT_TEXT",
    "MAX_CLOCK_SKEW",
    "MAX_DELETE_FAILURES",
    "MAX_ORPHANS",
    "MAX_ORPHAN_SHARE",
    "OP_CLEAR",
    "OP_DELETE",
    "OP_KEEP",
    "ORPHAN_AGE",
    "STAGED_AGE",
    "STOP_GRACE_SECONDS",
    "TICK_SECONDS",
    "Choice",
    "TickResult",
    "brake",
    "db_now",
    "loop_running",
    "run_org",
    "run_tick",
    "start_files_sweep",
    "stop_files_sweep",
    "sweep_enabled",
    "utc_now",
]
