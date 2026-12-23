"""The backups of the data of a Studio app (STU-MCP S3a, task 6507).

Spec: ``project-docs/specs/ai_studio.md`` §6.9, "S3: the data". Fence, R8:
``tests/unit/test_studio_data_backup_r8.py``.

**What a backup is.** Each object, field, counter, record, history row and
file of ONE app at ONE moment, with the old ids and the old times. S3b migrates
from it, and S3c brings it back.

**Who runs which SQL.** ``objects_store`` and ``files_store`` hold each
statement that reads a live table. This module holds each other statement of
``studio_data_backups``, ``studio_backup_rows`` and ``studio_backup_files``.

**Tenancy (R5).** Each function takes a session that the caller opened with
``tenant_session()``, or it opens one for the org that the caller bound. RLS
binds each statement, and each statement names the bound org too.

**The caller decides who may read.** The routes let only the owner of the app
in. Each read here binds the package too, so a backup of another app of the
org is not found.

**The job.** :func:`start` writes a row with the state ``running``, and
:func:`launch` copies the data in the background: ONE transaction at REPEATABLE
READ. It takes no org lock and stops no record write. The state becomes
``ready`` in that same transaction, so no part of a backup is ever seen. A
serialization error runs the copy once more. A fault, a timeout or a process
that stops gives ``failed``: :func:`start` closes a ``running`` row that is too
old. Such a row holds no data.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger
from acb_common.db import mark_background, release_background
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from gateway.db import tenant_session
from gateway.studio import files_store, objects_store

_log = get_logger("gateway.studio.data_backups")

_BOUND_ORG = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"

EXPORT, BEFORE_RESTORE = "export", "before_restore"
RUNNING, READY, FAILED = "running", "ready", "failed"

#: How long a backup lives.
BACKUP_DAYS = 30
#: How long a failed backup shows its reason.
FAILED_DAYS = 1
#: The unused exports that one app keeps. A new one replaces the oldest.
KEEP_UNUSED = 5
#: The longest copy, in milliseconds.
BACKUP_TIMEOUT_MS = 120_000
#: A ``running`` row older than this has no job, because its process stopped.
STALE_SECONDS = 2 * BACKUP_TIMEOUT_MS // 1000 + 60
#: The bytes of the backups of one org: rows and render files. 4 GiB.
BACKUP_ORG_BYTES = 4 * 1024 ** 3
#: The copies that one process runs at one time.
MAX_JOBS = 2
#: One page of an export.
PAGE_RECORDS, PAGE_BYTES = 500, 1_000_000
#: The rows that one step of a purge deletes.
PURGE_ROWS = 2_000

#: The codes of ``failure``.
TOO_LARGE, TIMED_OUT, STOPPED, FAULT = "too_large", "timed_out", "stopped", "fault"

#: The delete of an app meets a copy that runs now.
BACKUP_RUNS = "A backup of this app is running. Try again in a moment."

_JOBS: set[asyncio.Task[None]] = set()
_GATES: dict[int, asyncio.Semaphore] = {}


class _TooLarge(Exception):
    def __init__(self, size: int) -> None:
        super().__init__(size)
        self.size = size


class _Lost(Exception):
    """Another call closed the row of this job. Nothing of the copy stays."""


@dataclass(frozen=True)
class Backup:
    id: str
    package_id: str
    app_version: int | None
    reason: str
    state: str
    failure: str | None
    summary: dict[str, Any]
    bytes: int
    data_mark: str | None
    created_at: Any
    ready_at: Any
    used_at: Any
    expires_at: Any


_COLUMNS = ("id::text, package_id::text, app_version, reason, state, failure, summary, bytes, "
            "data_mark, created_at, ready_at, used_at, expires_at")

#: A row that no job holds now. The clock is the clock of the database.
_CLOSE_STALE_SQL = (
    "UPDATE studio_data_backups SET state = 'failed', failure = 'stopped', "
    "expires_at = now() + make_interval(days => :days) "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND state = 'running' AND created_at < now() - make_interval(secs => :stale)"
)
_START_SQL = (
    "INSERT INTO studio_data_backups (package_id, reason, created_by, via, expires_at) "
    "VALUES (CAST(:pid AS uuid), :reason, lower(:me), :via, now() + make_interval(days => :days)) "
    "ON CONFLICT (organization_id, package_id) WHERE state = 'running' DO NOTHING "
    f"RETURNING {_COLUMNS}"
)
_RUNNING_SQL = (
    f"SELECT {_COLUMNS} FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} "
    "AND package_id = CAST(:pid AS uuid) AND state = 'running'"
)
_READ_SQL = (
    f"SELECT {_COLUMNS} FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} "
    "AND package_id = CAST(:pid AS uuid) AND id = CAST(:bid AS uuid) AND expires_at > now()"
)
#: The bytes of each backup that is still in the table, an expired one too.
_ORG_BYTES_SQL = (
    f"SELECT coalesce(sum(bytes), 0) FROM studio_data_backups WHERE organization_id = {_BOUND_ORG}"
)
_VERSION_SQL = (
    f"SELECT live_version FROM apps WHERE organization_id = {_BOUND_ORG} "
    "AND id = CAST(:pid AS uuid)"
)
#: What the backup holds, for each object, from the copy itself.
_SUMMARY_SQL = (
    "SELECT o.object_id::text, o.body ->> 'name', o.body ->> 'label', "
    "coalesce((SELECT jsonb_agg(jsonb_build_object('key', f.row_key, 'type', f.body ->> 'type') "
    "ORDER BY (f.body ->> 'position')::int, f.row_key) FROM studio_backup_rows f "
    f"WHERE f.organization_id = {_BOUND_ORG} AND f.backup_id = o.backup_id "
    "AND f.kind = 'field' AND f.object_id = o.object_id), '[]'::jsonb), "
    "(SELECT count(*) FROM studio_backup_rows r "
    f"WHERE r.organization_id = {_BOUND_ORG} AND r.backup_id = o.backup_id "
    "AND r.kind = 'record' AND r.object_id = o.object_id), "
    "(SELECT count(*) FROM studio_backup_files b "
    f"WHERE b.organization_id = {_BOUND_ORG} AND b.backup_id = o.backup_id "
    "AND b.object_id = o.object_id) "
    f"FROM studio_backup_rows o WHERE o.organization_id = {_BOUND_ORG} "
    "AND o.backup_id = CAST(:bid AS uuid) AND o.kind = 'object' ORDER BY 2"
)
_READY_SQL = (
    "UPDATE studio_data_backups SET state = 'ready', ready_at = clock_timestamp(), "
    "app_version = :version, summary = CAST(:summary AS jsonb), bytes = :bytes, data_mark = :mark "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:bid AS uuid) AND state = 'running'"
)
_FAIL_SQL = (
    "UPDATE studio_data_backups SET state = 'failed', failure = :why, "
    "summary = CAST(:summary AS jsonb), expires_at = now() + make_interval(days => :days) "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:bid AS uuid) AND state = 'running'"
)
#: The unused exports past :data:`KEEP_UNUSED` end now. The purge deletes them.
_RETIRE_SQL = (
    f"UPDATE studio_data_backups SET expires_at = now() WHERE organization_id = {_BOUND_ORG} "
    "AND id = ANY(ARRAY(SELECT id FROM studio_data_backups "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND state = 'ready' AND reason = 'export' AND used_at IS NULL AND expires_at > now() "
    "ORDER BY created_at DESC, id OFFSET :keep FOR UPDATE SKIP LOCKED))"
)
_RECORDS_SQL = (
    "SELECT row_key, body, read FROM ("
    "SELECT row_key, body, sum(octet_length(body::text)) OVER (ORDER BY row_key) AS size, "
    "row_number() OVER (ORDER BY row_key) AS n, count(*) OVER () AS read FROM ("
    "SELECT row_key, body FROM studio_backup_rows "
    f"WHERE organization_id = {_BOUND_ORG} AND backup_id = CAST(:bid AS uuid) "
    "AND kind = 'record' AND object_id = CAST(:oid AS uuid) AND row_key > :after "
    "ORDER BY row_key LIMIT :n + 1) a) b "
    "WHERE n <= :n AND (n = 1 OR size <= :bytes) ORDER BY row_key"
)
_EXPIRED_SQL = (
    f"SELECT id::text FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} "
    "AND expires_at <= now() ORDER BY expires_at LIMIT 1 FOR UPDATE SKIP LOCKED"
)
_OF_PACKAGE_SQL = (
    f"SELECT id::text FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} "
    "AND package_id = CAST(:pid AS uuid) ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED"
)
_COUNT_SQL = (
    f"SELECT count(*) FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} "
    "AND package_id = CAST(:pid AS uuid)"
)


def _purge_sql(table: str) -> str:
    """At most ``:n`` rows of one backup. The ids come from an ARRAY of a
    subselect, so Postgres runs it once (``objects_store._PURGE_SQL``)."""
    return (
        f"DELETE FROM {table} WHERE ctid = ANY(ARRAY(SELECT ctid FROM {table} "
        f"WHERE organization_id = {_BOUND_ORG} AND backup_id = CAST(:bid AS uuid) LIMIT :n)) "
        f"AND organization_id = {_BOUND_ORG} AND backup_id = CAST(:bid AS uuid)"
    )


_PURGE_FILES_SQL = _purge_sql("studio_backup_files")
_PURGE_ROWS_SQL = _purge_sql("studio_backup_rows")
_DROP_SQL = (
    f"DELETE FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} "
    "AND id = CAST(:bid AS uuid)"
)


def _backup(row: Any) -> Backup:
    return Backup(*row)


async def start(db: Any, member: str, package_id: str, *, reason: str = EXPORT,
                via: str | None = None) -> tuple[Backup, bool]:
    """Write the row of a new backup of *package_id*, and answer it with True.
    When a copy of the app runs already, answer that one with False. The
    caller commits, and then it calls :func:`launch` for a new one."""
    await db.execute(text(_CLOSE_STALE_SQL), {
        "pid": package_id, "stale": STALE_SECONDS, "days": FAILED_DAYS})
    for _ in range(2):
        row = (await db.execute(text(_START_SQL), {
            "pid": package_id, "reason": reason, "me": member, "via": via,
            "days": BACKUP_DAYS})).first()
        if row is not None:
            return _backup(row), True
        row = (await db.execute(text(_RUNNING_SQL), {"pid": package_id})).first()
        if row is not None:
            return _backup(row), False
    raise objects_store.StoreBusy("This app is busy. Try again in a moment.")


async def read(db: Any, package_id: str, backup_id: str) -> Backup | None:
    """The backup *backup_id* of the package *package_id*, or None."""
    row = (await db.execute(text(_READ_SQL), {"pid": package_id, "bid": backup_id})).first()
    return _backup(row) if row is not None else None


async def list_records(db: Any, backup: Backup, object_id: str, *,
                       after: str = "",
                       limit: int = PAGE_RECORDS) -> tuple[list[dict[str, Any]], str | None]:
    """One page of the records of one object of *backup*, in id order, and the
    cursor of the next page. A page holds at least one record."""
    rows = (await db.execute(text(_RECORDS_SQL), {
        "bid": backup.id, "oid": object_id, "after": after, "n": limit,
        "bytes": PAGE_BYTES})).all()
    records = [{"id": str(r[0]), "data": r[1]["data"], "created_at": r[1]["created_at"],
                "updated_at": r[1]["updated_at"]} for r in rows]
    # ``read`` counts one row past the page, so a row that is left shows here.
    return records, records[-1]["id"] if rows and int(rows[0][2]) > len(rows) else None


# ── the job ──────────────────────────────────────────────────────────────────


def launch(organization_id: str, package_id: str, backup_id: str) -> asyncio.Task[None]:
    """Copy the data in the background. The caller committed the row first, and
    it may wait for the task with ``asyncio.wait``, which never cancels it."""
    task = asyncio.get_running_loop().create_task(
        run(organization_id, package_id, backup_id), name="studio-data-backup")
    _JOBS.add(task)
    task.add_done_callback(_JOBS.discard)
    return task


def _gate() -> asyncio.Semaphore:
    """One gate for each event loop, because a test runs many loops."""
    loop = id(asyncio.get_running_loop())
    if loop not in _GATES:
        _GATES.clear()
        _GATES[loop] = asyncio.Semaphore(MAX_JOBS)
    return _GATES[loop]


def _sqlstate(exc: DBAPIError) -> str:
    return str(getattr(exc.orig, "sqlstate", "") or getattr(exc.orig, "pgcode", "") or "")


async def run(organization_id: str, package_id: str, backup_id: str) -> None:
    """The job of one backup. It never raises, but for a cancel."""
    token = mark_background()
    why, extra = FAULT, {}
    try:
        async with _gate():
            for attempt in (1, 2):
                try:
                    async with asyncio.timeout(BACKUP_TIMEOUT_MS / 1000):
                        await _copy(organization_id, package_id, backup_id)
                    await _after(organization_id, package_id)
                    return
                except DBAPIError as exc:
                    state = _sqlstate(exc)
                    if state == "40001" and attempt == 1:
                        continue
                    why = TIMED_OUT if state == "57014" else FAULT
                    _log.warning("studio.data_backup.failed", backup=backup_id, sqlstate=state)
                break
    except _Lost:
        _log.warning("studio.data_backup.lost", backup=backup_id)
        return
    except _TooLarge as exc:
        why, extra = TOO_LARGE, {"needed": exc.size, "limit": BACKUP_ORG_BYTES}
    except TimeoutError:
        why = TIMED_OUT
    except Exception as exc:
        _log.warning("studio.data_backup.failed", backup=backup_id, error=type(exc).__name__)
    finally:
        release_background(token)
    await _fail(organization_id, backup_id, why, extra)


async def _copy(organization_id: str, package_id: str, backup_id: str) -> None:
    """The whole copy in ONE transaction. The files go last, so the lock on
    an upload row is short."""
    async with tenant_session(organization_id, isolation="REPEATABLE READ") as db:
        await db.execute(text("SELECT set_config('statement_timeout', :ms, true)"),
                         {"ms": str(BACKUP_TIMEOUT_MS)})
        size = (await objects_store.data_bytes(db, package_id)
                + await files_store.render_bytes(db, package_id))
        held = int((await db.execute(text(_ORG_BYTES_SQL))).scalar_one())
        if held + size > BACKUP_ORG_BYTES:
            raise _TooLarge(held + size)
        version = (await db.execute(text(_VERSION_SQL), {"pid": package_id})).scalar_one()
        mark = await objects_store.data_mark(db, package_id, version)
        made = await objects_store.copy_to_backup(db, package_id, backup_id)
        made["file"] = await files_store.copy_files_to_backup(db, package_id, backup_id)
        objects = [{"id": r[0], "name": r[1], "label": r[2], "fields": r[3],
                    "records": int(r[4]), "files": int(r[5])}
                   for r in (await db.execute(text(_SUMMARY_SQL), {"bid": backup_id})).all()]
        done = await db.execute(text(_READY_SQL), {
            "bid": backup_id, "version": version, "bytes": size, "mark": mark,
            "summary": json.dumps({"counts": made, "objects": objects})})
        if not done.rowcount:
            raise _Lost


async def _after(organization_id: str, package_id: str) -> None:
    """Retire the oldest unused exports and delete what has expired. A fault
    here keeps the new backup, and the daily loop tries again."""
    try:
        async with tenant_session(organization_id) as db:
            await db.execute(text(_RETIRE_SQL), {"pid": package_id, "keep": KEEP_UNUSED})
        await drop_expired(organization_id)
    except Exception as exc:
        _log.warning("studio.data_backup.retire_failed", error=type(exc).__name__)


async def _fail(organization_id: str, backup_id: str, why: str, extra: dict[str, Any]) -> None:
    try:
        async with tenant_session(organization_id) as db:
            await db.execute(text(_FAIL_SQL), {
                "bid": backup_id, "why": why, "summary": json.dumps(extra), "days": FAILED_DAYS})
    except Exception as exc:  # the next start closes the row as stale
        _log.warning("studio.data_backup.fail_failed", backup=backup_id,
                     error=type(exc).__name__)


# ── the end of a backup ──────────────────────────────────────────────────────


async def _purge_step(db: Any, backup_id: str, limit: int) -> int:
    """Delete at most *limit* rows of one backup, and the backup itself after
    the last one. Answers the rows deleted, the backup counted as one."""
    for sql in (_PURGE_FILES_SQL, _PURGE_ROWS_SQL):
        gone = int((await db.execute(text(sql), {"bid": backup_id, "n": limit})).rowcount or 0)
        if gone:
            return gone
    return int((await db.execute(text(_DROP_SQL), {"bid": backup_id})).rowcount or 0)


async def drop_expired(organization_id: str, *, max_steps: int = 5_000) -> int:
    """Delete each expired backup of the org in small transactions, and answer
    the number of backups that went."""
    dropped = 0
    for _ in range(max_steps):
        async with tenant_session(organization_id) as db:
            bid = (await db.execute(text(_EXPIRED_SQL))).scalar_one_or_none()
            if bid is None:
                return dropped
            await _purge_step(db, str(bid), PURGE_ROWS)
            if (await db.execute(text(
                    "SELECT 1 FROM studio_data_backups "
                    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:bid AS uuid)"),
                    {"bid": bid})).first() is None:
                dropped += 1
    return dropped


async def purge_chunk(db: Any, package_id: str, *, limit: int = PURGE_ROWS) -> int:
    """One step of the delete of an app: at most *limit* rows of its backups,
    a backup itself counted as one. Fewer than *limit* means that none is left.
    A copy that runs now holds the lock of its row, and then ``StoreBusy``
    raises: the delete holds the org lock, so it must not wait for the copy."""
    gone = 0
    while gone < limit:
        bid = (await db.execute(text(_OF_PACKAGE_SQL), {"pid": package_id})).scalar_one_or_none()
        if bid is None:
            if await count(db, package_id):
                raise objects_store.StoreBusy(BACKUP_RUNS)
            break
        gone += await _purge_step(db, str(bid), limit - gone)
    return gone


async def count(db: Any, package_id: str) -> int:
    """The backups of the app, for the preview of a delete."""
    return int((await db.execute(text(_COUNT_SQL), {"pid": package_id})).scalar_one())
