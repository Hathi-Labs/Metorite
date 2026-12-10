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
   one ``tenant_session(org)`` with the audit row of their keys, and it COMMITS
   before any object goes. So a rollback never leaves a row whose bytes are
   gone.
3. ``object_store.list_keys``: the keys under ``<org>/studio-files/``, with no
   session open. The seam makes the prefix from its tenant check.
4. :func:`_choose`: which keys go, and which keys the sweep KEEPS (the brake,
   below). It writes their audit rows, and it COMMITS.
5. ``object_store.delete`` of each key that goes.

**A failed list deletes no object of that org.** It writes
``studio.files_sweep.list_failed`` at the level error, with the org id and the
error type. A failed delete writes ``studio.files_sweep.delete_failed``. The next
tick tries both again.

**The brake (review of slice 5, P1).** ``files_store.held_keys`` is the
dangerous read. A restore of an older night, or a ``pg_restore`` that fails on
``studio_record_files``, gives an answer that lacks live rows. Each file of
that gap then looks like an orphan. So an orphan goes only when nothing points
at a restore. The sweep keeps it in three cases:

* **no_row_left.** No row of the org names any listed key.
* **too_many.** More than :data:`MAX_ORPHANS` keys have no row, and they are
  more than :data:`MAX_ORPHAN_SHARE` of the list.
* **unseen.** The database remembers no upload of the org near the time of the
  object (:data:`TRACE_BEFORE`, :data:`TRACE_AFTER`). Each upload leaves an
  audit row, and no cascade deletes one. So such an object is newer than a
  restored database, which is the mark of a restore.

The first two are :func:`brake`. While it holds, NO orphan of the org goes, whatever
its age. A key that the sweep keeps stays kept for :data:`KEPT_AGE`, also when
the org uploads new files, because a new upload does not bring the old rows
back. After that time it goes only at a tick where the brake is clear. Each tick
writes ``studio.files_sweep.kept`` at the level error, with the counts and what
to do. A person lets the keys of a real bulk delete go
(``backup_and_restore.md`` section 3b).

**The brake never stops a key that the sweep chose itself.** The key of a row of
step 1 or 2, and the key of an earlier choice, is in an :data:`OP_DELETE` audit
row. So a delete that failed is tried again, and a removed file goes at the next
tick (Q3). A key that a row names never goes, whatever an audit row says.

**The audit rows.** ``app_audit`` holds the keys of each choice, so a person can
choose what to bring back from the nightly copy of the bucket. A key is random
hex, and it names no file. :data:`OP_DELETE` rows commit before the first delete,
and :data:`OP_KEEP` rows hold the kept keys.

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
from bisect import bisect_left
from collections.abc import Awaitable, Callable, Iterable, Mapping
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

#: An object that no row names goes after this time. The upload route puts the
#: object and then writes its row, so a young object can still get one.
ORPHAN_AGE = timedelta(hours=1)

#: The failed deletes after which a tick leaves the org. A store that is down
#: then does not hold the tick for hours.
MAX_DELETE_FAILURES = 20

# ── The brake ────────────────────────────────────────────────────────────────

#: The orphans of one org that always go, whatever share of the list they are.
#: It is the most files that one ``many`` field holds, so the delete of one
#: record never reaches the brake.
MAX_ORPHANS = 20

#: Past :data:`MAX_ORPHANS`, the largest share of the listed keys that may have no
#: row. A day of normal deletes stays far below a tenth of the files of an org.
#: A restore of a week ago, or the lost rows of a table, passes it.
MAX_ORPHAN_SHARE = 0.10

#: The database remembers an upload when one of its times is in this window of
#: the time of the object. The route writes its audit row seconds after the put.
#: A member who meets a crash sends the file again within minutes. The first
#: number is the clock skew that the sweep accepts. ⚠️ The limit of the window: an
#: upload of the org within 15 minutes after a lost file, or 5 minutes before it,
#: explains that file too.
TRACE_BEFORE = MAX_CLOCK_SKEW
TRACE_AFTER = timedelta(minutes=15)

#: How long the sweep keeps a key at least. The box keeps 14 nights of backups,
#: so a person has two times that to bring the rows back.
KEPT_AGE = timedelta(days=30)

#: The audit rows that a tick reads back. It is longer than :data:`KEPT_AGE`.
PAST_DAYS = 60

#: The app, the actor and the two ops of the audit rows. ``app_audit.app_id`` is
#: NOT NULL and has no foreign key, and an orphan names no app.
NO_APP = "00000000-0000-0000-0000-000000000000"
ACTOR = "system:studio-files-sweep"
OP_DELETE = "files_sweep"
OP_KEEP = "files_sweep_kept"

#: Why the sweep keeps keys. ``waiting`` names keys of an earlier tick only.
UNSEEN, NO_ROW_LEFT, TOO_MANY, WAITING = "unseen", "no_row_left", "too_many", "waiting"

#: What a person does about kept keys. The error line of the sweep holds it.
KEPT_TEXT = (
    "Was this database restored, or did it lose rows? Then set STUDIO_FILE_SWEEP_ENABLED=false, "
    "restart the gateway, and bring the rows back. Did the members delete these files? Then let "
    "them go. backup_and_restore.md section 3b holds both.")

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: Each key that the sweep chose or kept for the bound org, oldest first.
_PAST_SQL = (
    "SELECT a.detail->>'op', a.at, k FROM app_audit a, "
    "jsonb_array_elements_text(a.detail->'keys') AS k "
    f"WHERE a.organization_id = {_BOUND_ORG} AND a.app_id = CAST(:app AS uuid) "
    f"AND a.at > now() - make_interval(days => :days) "
    f"AND a.detail->>'op' IN ('{OP_DELETE}', '{OP_KEEP}') ORDER BY a.at, a.id"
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
    the keys that the sweep keeps, and why it keeps them."""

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


async def _audit(db: Any, op: str, keys: Iterable[str], **counts: int) -> None:
    """One audit row for each 1000 *keys*, in the open session. A key keeps only
    its random part, because the row belongs to the org already."""
    names = [key.rsplit("/", 1)[1] for key in keys]
    for at in range(0, len(names), files_store.MAX_KEYS_PER_READ):
        batch = names[at:at + files_store.MAX_KEYS_PER_READ]
        await record_app_audit_in(db, app_id=NO_APP, user_email=ACTOR, kind="action",
                                  detail={"op": op, "keys": batch, **counts})


async def _drop_rows(org: str, *, clock: Callable[[], datetime],
                     db_clock: Callable[[Any], Awaitable[datetime]]
                     ) -> tuple[datetime, int, int]:
    """Steps 1 and 2, in ONE session that commits: the time of the database, and
    the counts of the staged and the released rows that went. The audit row of
    their keys is in the same transaction."""
    keys: list[str] = []
    async with tenant_session(org) as db:
        now = await db_clock(db)
        skew = abs(now - clock())
        if skew > MAX_CLOCK_SKEW:
            raise _ClockSkew(skew.total_seconds())
        staged = await files_store.drop_stale_staged(db, cutoff=now - STAGED_AGE, keys=keys)
        released = await files_store.drop_released(db, cutoff=now, keys=keys)
        await _audit(db, OP_DELETE, keys, staged=staged, released=released)
    return now, staged, released


async def _past(db: Any, org: str) -> tuple[set[str], dict[str, datetime]]:
    """The keys that the sweep chose before, and the keys that it kept, each with
    the time at which it kept the key first."""
    chosen: set[str] = set()
    kept: dict[str, datetime] = {}
    rows = (await db.execute(text(_PAST_SQL), {"app": NO_APP, "days": PAST_DAYS})).all()
    for op, at, name in rows:
        key = f"{org}/{files_store.UPLOAD_SLUG}/{name}"
        if op == OP_DELETE:
            chosen.add(key)
        else:
            kept.setdefault(key, at)
    return chosen, kept


def brake(listed: int, held: int, orphans: int) -> str:
    """Why the sweep keeps each orphan of an org, or ``""``. *listed* is the count
    of the old keys, *held* the ones that a row names, and *orphans* the ones
    that no row names and that the sweep did not choose itself."""
    if orphans and not held:
        return NO_ROW_LEFT
    if orphans > MAX_ORPHANS and orphans > MAX_ORPHAN_SHARE * listed:
        return TOO_MANY
    return ""


async def _unseen(db: Any, orphans: Mapping[str, datetime]) -> set[str]:
    """The keys of *orphans* near whose time the database remembers no upload."""
    if not orphans:
        return set()
    times = await files_store.upload_times(db, since=min(orphans.values()) - TRACE_BEFORE)
    out = set()
    for key, put in orphans.items():
        at = bisect_left(times, put - TRACE_BEFORE)
        if at == len(times) or times[at] > put + TRACE_AFTER:
            out.add(key)
    return out


async def _choose(org: str, listed: list[object_store.ListedKey], now: datetime) -> Choice:
    """Step 4: the keys that go. It reads which keys a row names, runs the brake
    (module docstring), and writes the audit rows, in ONE session that commits."""
    async with tenant_session(org) as db:
        chosen, kept = await _past(db, org)
        # A key that the sweep chose needs no age: its row went in step 1 or 2.
        old = {k.key: k.modified for k in listed
               if k.key in chosen or k.modified < now - ORPHAN_AGE}
        names = list(old)
        held: set[str] = set()
        for at in range(0, len(names), files_store.MAX_KEYS_PER_READ):
            held |= await files_store.held_keys(
                db, names[at:at + files_store.MAX_KEYS_PER_READ])
        mine = {key for key in names if key in chosen and key not in held}
        orphans = {key: put for key, put in old.items() if key not in held and key not in mine}
        fresh = {key: put for key, put in orphans.items() if key not in kept}
        reason = brake(len(old), len(held), len(orphans))
        hold = set(fresh) if reason else await _unseen(db, fresh)
        # The brake is clear: the fresh orphans that the database explains, and
        # the kept ones whose time is over.
        new = [] if reason else sorted(
            key for key in orphans
            if (key not in hold if key in fresh else kept[key] < now - KEPT_AGE))
        await _audit(db, OP_KEEP, sorted(hold), kept=len(hold))
        await _audit(db, OP_DELETE, new, orphans=len(new))
    return Choice(go=sorted(mine) + new, kept=len(orphans) - len(new), listed=len(old),
                  held=len(held), reason=reason or (UNSEEN if hold else WAITING))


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
    if choice.kept:
        result.kept += choice.kept
        _log.error("studio.files_sweep.kept", org=org, reason=choice.reason, kept=choice.kept,
                   listed=choice.listed, held=choice.held, do=KEPT_TEXT)
    before = result.objects
    await _delete(org, choice.go, result)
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
    "OP_DELETE",
    "OP_KEEP",
    "ORPHAN_AGE",
    "STAGED_AGE",
    "STOP_GRACE_SECONDS",
    "TICK_SECONDS",
    "TRACE_AFTER",
    "TRACE_BEFORE",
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
