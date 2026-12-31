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
READ. It takes no org lock. It locks the rows of the uploads alone, and it
copies them last, so a delete of one waits only for that short end. The state
becomes ``ready`` in that same transaction, so no part of a backup is ever
seen. A serialization error or a deadlock runs the copy again. A fault, a
timeout or a process that stops gives ``failed``. A job writes ``seen_at``
while it waits for its turn and before each try, so :func:`start`, :func:`read`
and the daily loop close a ``running`` row that no job holds. Such a row holds
no data.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Awaitable, Callable, Collection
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
#: The tries of one copy. Another write can end a try with :data:`_AGAIN`.
MAX_TRIES = 3
#: A serialization error and a deadlock: Postgres asks for a new try.
_AGAIN = frozenset({"40001", "40P01"})
#: A job that waits for its turn writes ``seen_at`` at this interval.
BEAT_SECONDS = 30.0
#: A ``running`` row that no job has seen for longer has no job, because its
#: process stopped. One try is the longest time without a beat.
STALE_SECONDS = BACKUP_TIMEOUT_MS // 1000 + 60
#: The bytes of the backups of one org: rows and render files. 4 GiB.
BACKUP_ORG_BYTES = 4 * 1024 ** 3
#: The copies that one process runs at one time.
MAX_JOBS = 2
#: One page of an export.
PAGE_RECORDS, PAGE_BYTES = 500, 1_000_000
#: One page of the files. Each file gets a link, so a page is smaller.
PAGE_FILES = 100
#: The rows that one step of a purge deletes.
PURGE_ROWS = 2_000

#: The codes of ``failure``.
TOO_LARGE, TIMED_OUT, STOPPED, FAULT = "too_large", "timed_out", "stopped", "fault"

#: The delete of an app meets a copy that runs now.
BACKUP_RUNS = "A backup of this app is running. Try again in a moment."
#: An export meets a restore that runs now.
RESTORE_RUNS = "A restore of this app is running. Try again in a moment."

_JOBS: set[asyncio.Task[None]] = set()
_GATES: dict[int, asyncio.Semaphore] = {}


class _TooLarge(Exception):
    def __init__(self, size: int) -> None:
        super().__init__(size)
        self.size = size


class Lost(Exception):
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
    #: None: the backup stays until the owner deletes it (:func:`keep`).
    expires_at: Any
    #: S3d. What ``data_publish.put_prepared`` wrote, or None.
    prepared: dict[str, Any] | None = None


_COLUMNS = ("id::text, package_id::text, app_version, reason, state, failure, summary, bytes, "
            "data_mark, created_at, ready_at, used_at, NULLIF(expires_at, 'infinity') AS expires_at, "
            "prepared")

#: A row that no job holds now, of one app or of the whole org. The clock is
#: the clock of the database.
_CLOSE_STALE_SQL = (
    "UPDATE studio_data_backups SET state = 'failed', failure = 'stopped', "
    "expires_at = now() + make_interval(days => :days) "
    f"WHERE organization_id = {_BOUND_ORG} "
    "AND (CAST(:pid AS uuid) IS NULL OR package_id = CAST(:pid AS uuid)) "
    "AND state = 'running' AND seen_at < now() - make_interval(secs => :stale)"
)
#: The sign of life of a job. No row: another call closed the backup.
_BEAT_SQL = (
    f"UPDATE studio_data_backups SET seen_at = now() WHERE organization_id = {_BOUND_ORG} "
    "AND id = CAST(:bid AS uuid) AND state = 'running'"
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
#: The bytes of the backups of the org that still live.
_ORG_BYTES_SQL = (
    f"SELECT coalesce(sum(bytes), 0) FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} "
    "AND expires_at > now()"
)
#: The unused exports of one app, the newest first. A new export may replace them.
#: A backup that :func:`keep` holds stays until its owner deletes it, so no export
#: replaces it.
_UNUSED_SQL = (
    f"SELECT id::text, bytes FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} "
    "AND package_id = CAST(:pid AS uuid) AND state = 'ready' AND reason = 'export' "
    "AND used_at IS NULL AND prepared IS NULL AND expires_at > now() AND expires_at < 'infinity' "
    "ORDER BY created_at DESC, id"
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
#: The exports that the new one replaces end with its commit. The purge deletes
#: them. A migration that holds one keeps it (S3b).
_RETIRE_SQL = (
    f"UPDATE studio_data_backups SET expires_at = now() WHERE organization_id = {_BOUND_ORG} "
    "AND id = ANY(ARRAY(SELECT id FROM studio_data_backups "
    f"WHERE organization_id = {_BOUND_ORG} AND id = ANY(CAST(:ids AS uuid[])) "
    "AND used_at IS NULL AND expires_at < 'infinity' FOR UPDATE SKIP LOCKED))"
)
#: One audit row for one ready backup, with the counts and the connection.
_AUDIT_READY_SQL = (
    "INSERT INTO app_audit (app_id, app_version, user_email, kind, detail) "
    "SELECT package_id, app_version, created_by, 'action', jsonb_strip_nulls(jsonb_build_object("
    "'op', 'package.data_backup', 'backup', id::text, 'counts', summary -> 'counts', 'via', via)) "
    f"FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} AND id = CAST(:bid AS uuid)"
)
#: One audit row for the first read of a backup by a person or a connection.
_AUDIT_READ_SQL = (
    "INSERT INTO app_audit (app_id, app_version, user_email, kind, detail) "
    "SELECT CAST(:pid AS uuid), CAST(:version AS integer), lower(:me), 'action', "
    "CAST(:detail AS jsonb) WHERE NOT EXISTS (SELECT 1 FROM app_audit "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:pid AS uuid) "
    "AND user_email = lower(:me) AND detail = CAST(:detail AS jsonb))"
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
_SHAPE_SQL = (
    "SELECT kind, object_id::text, body FROM studio_backup_rows "
    f"WHERE organization_id = {_BOUND_ORG} AND backup_id = CAST(:bid AS uuid) "
    "AND kind IN ('object', 'field') ORDER BY kind, object_id, row_key"
)
_FILES_SQL = (
    "SELECT id::text, record_id::text, field_key, name, mime, size_bytes, "
    "count(*) OVER (), object_key IS NULL FROM (SELECT * FROM studio_backup_files "
    f"WHERE organization_id = {_BOUND_ORG} AND backup_id = CAST(:bid AS uuid) "
    "AND object_id = CAST(:oid AS uuid) "
    "AND (CAST(:after AS uuid) IS NULL OR id > CAST(:after AS uuid)) "
    "ORDER BY id LIMIT :n + 1) a ORDER BY id LIMIT :n"
)
_FILE_SQL = (
    "SELECT id::text, name, mime, size_bytes, content, created_at, app_version, object_key, "
    f"source, sha256 FROM studio_backup_files WHERE organization_id = {_BOUND_ORG} "
    "AND backup_id = CAST(:bid AS uuid) AND id = CAST(:fid AS uuid)"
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
#: The records that an import staged on the backup (``data_migrate``, S3b).
_PURGE_STAGED_SQL = _purge_sql("studio_migration_rows")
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
    await close_stopped(db, package_id)
    found = (await db.execute(text(_RUNNING_SQL), {"pid": package_id})).first()
    if found is not None and found[3] != reason:
        # A restore holds its row, so the INSERT below would wait for all of it.
        raise objects_store.StoreBusy(RESTORE_RUNS)
    for _ in range(2):
        row = (await db.execute(text(_START_SQL), {
            "pid": package_id, "reason": reason, "me": member, "via": via,
            "days": BACKUP_DAYS})).first()
        if row is not None:
            return _backup(row), True
        row = (await db.execute(text(_RUNNING_SQL), {"pid": package_id})).first()
        if row is not None:
            if row[3] != reason:
                raise objects_store.StoreBusy(RESTORE_RUNS)
            return _backup(row), False
    raise objects_store.StoreBusy("This app is busy. Try again in a moment.")


async def runs(db: Any, package_id: str) -> bool:
    """True while a copy or a restore of the app runs. It waits for no lock."""
    return (await db.execute(text(_RUNNING_SQL), {"pid": package_id})).first() is not None


async def close_stopped(db: Any, package_id: str | None = None) -> None:
    """Give ``failed`` to each ``running`` backup that no job holds, of one
    app or of the bound org."""
    await db.execute(text(_CLOSE_STALE_SQL), {
        "pid": package_id, "stale": STALE_SECONDS, "days": FAILED_DAYS})


async def read(db: Any, package_id: str, backup_id: str) -> Backup | None:
    """The backup *backup_id* of the package *package_id*, or None. A backup
    whose process stopped reads as ``failed``, and never as ``running``."""
    await close_stopped(db, package_id)
    row = (await db.execute(text(_READ_SQL), {"pid": package_id, "bid": backup_id})).first()
    return _backup(row) if row is not None else None


async def sensitive_keys(db: Any, backup: Backup) -> dict[str, list[str]]:
    """The fields that no export gives, by object id: each one whose level is not
    ``normal`` (SHARE-2). ``objects_store.sensitive_keys_of_copy`` holds the rule.
    The backup itself keeps each value, because a restore needs it."""
    shape = (await db.execute(text(_SHAPE_SQL), {"bid": backup.id})).all()
    return await objects_store.sensitive_keys_of_copy(db, backup.package_id, shape)


async def list_records(db: Any, backup: Backup, object_id: str, *,
                       withheld: Collection[str] = (), after: str = "",
                       limit: int = PAGE_RECORDS) -> tuple[list[dict[str, Any]], str | None]:
    """One page of the records of one object of *backup*, in id order, and the
    cursor of the next page. A page holds at least one record. No record holds a
    key of *withheld* (:func:`sensitive_keys`)."""
    rows = (await db.execute(text(_RECORDS_SQL), {
        "bid": backup.id, "oid": object_id, "after": after, "n": limit,
        "bytes": PAGE_BYTES})).all()
    records = [{"id": str(r[0]), "data": {k: v for k, v in r[1]["data"].items()
                                          if k not in withheld}, "created_at": r[1]["created_at"],
                "updated_at": r[1]["updated_at"]} for r in rows]
    # ``read`` counts one row past the page, so a row that is left shows here.
    return records, records[-1]["id"] if rows and int(rows[0][2]) > len(rows) else None


async def list_files(db: Any, backup: Backup, object_id: str, *, renders: bool = True,
                     after: str | None = None,
                     limit: int = PAGE_FILES) -> tuple[list[dict[str, Any]], str | None]:
    """One page of the files of one object of *backup*, in id order, with no
    byte of a file and no key of the store, and the cursor of the next page.

    A render prints the values of a record, of its lines and of the records that
    it names, and its name is a title. So with *renders* False each render is
    ``withheld`` and has no name. Its id stays, because a file that no record
    names leaves the app at a migration (S3b)."""
    rows = (await db.execute(text(_FILES_SQL), {
        "bid": backup.id, "oid": object_id, "after": after, "n": limit})).all()
    files = [{"id": str(r[0]), "record_id": str(r[1]), "field": str(r[2]), "name": None if r[7] and not renders else str(r[3]), "mime": str(r[4]),
              "size_bytes": int(r[5]), "withheld": bool(r[7]) and not renders} for r in rows]
    return files, files[-1]["id"] if rows and int(rows[0][6]) > len(rows) else None


async def read_file(db: Any, backup: Backup, file_id: str) -> files_store.RecordFile | None:
    """The file *file_id* of *backup*, or None. It reads the backup only, so a
    file that the app no longer holds still answers."""
    row = (await db.execute(text(_FILE_SQL), {"bid": backup.id, "fid": file_id})).first()
    if row is None:
        return None
    return files_store.RecordFile(
        id=str(row[0]), name=str(row[1]), mime=str(row[2]), size_bytes=int(row[3]),
        content=None if row[4] is None else bytes(row[4]), created_at=row[5],
        app_version=row[6], object_key=row[7], source=row[8], sha256=row[9])


async def audit_read(db: Any, member: str, backup: Backup, *, via: str | None = None,
                     connection: str | None = None) -> None:
    """Write one audit row for the first read of the records of *backup* by
    *member* over the connection *connection*. A later page writes none. Two
    connections of one client share *via*, so the row names the id too."""
    detail = {"op": "package.data_read", "backup": backup.id, **({"via": via} if via else {}),
              **({"connection": connection} if connection else {})}
    await db.execute(text(_AUDIT_READ_SQL), {
        "pid": backup.package_id, "version": backup.app_version, "me": member,
        "detail": json.dumps(detail)})


# ── the job ──────────────────────────────────────────────────────────────────


def launch(organization_id: str, package_id: str, backup_id: str) -> asyncio.Task[None]:
    """Copy the data in the background. The caller committed the row first, and
    it may wait for the task with ``asyncio.wait``, which never cancels it."""
    task = asyncio.get_running_loop().create_task(
        run(organization_id, package_id, backup_id), name="studio-data-backup")
    _JOBS.add(task)
    task.add_done_callback(_JOBS.discard)
    return task


def launch_purge(organization_id: str) -> asyncio.Task[None]:
    """Delete the ended backups of the org in the background."""
    task = asyncio.get_running_loop().create_task(
        _after(organization_id), name="studio-data-purge")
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


async def beat(organization_id: str, backup_id: str) -> None:
    """Say that a job holds the backup, or raise :class:`Lost`."""
    async with tenant_session(organization_id) as db:
        if not (await db.execute(text(_BEAT_SQL), {"bid": backup_id})).rowcount:
            raise Lost


@contextlib.asynccontextmanager
async def _turn(organization_id: str, backup_id: str) -> AsyncIterator[None]:
    """One of the :data:`MAX_JOBS` places."""
    async with queued(_gate(), lambda: beat(organization_id, backup_id), backup_id):
        yield


@contextlib.asynccontextmanager
async def queued(gate: asyncio.Semaphore, beat: Callable[[], Awaitable[None]],
                 backup_id: str) -> AsyncIterator[None]:
    """One place of *gate*. The wait calls *beat*, so no call takes a job in the
    queue for a stopped one. The migration of S3b waits here too."""
    while True:
        try:
            await asyncio.wait_for(gate.acquire(), BEAT_SECONDS)
            break
        except TimeoutError:
            try:
                await beat()
            except Lost:
                raise
            except Exception as exc:  # the next beat is soon enough
                _log.warning("studio.data_backup.beat_failed", backup=backup_id,
                             error=type(exc).__name__)
    try:
        yield
    finally:
        gate.release()


async def run(organization_id: str, package_id: str, backup_id: str) -> None:
    """The job of one backup. It never raises, but for a cancel."""
    token = mark_background()
    why, extra = FAULT, {}
    try:
        async with _turn(organization_id, backup_id):
            for attempt in range(1, MAX_TRIES + 1):
                try:
                    await beat(organization_id, backup_id)
                    async with asyncio.timeout(BACKUP_TIMEOUT_MS / 1000):
                        await _copy(organization_id, package_id, backup_id)
                    await _after(organization_id)
                    return
                except DBAPIError as exc:
                    state = _sqlstate(exc)
                    if state in _AGAIN and attempt < MAX_TRIES:
                        continue
                    why = TIMED_OUT if state == "57014" else FAULT
                    _log.warning("studio.data_backup.failed", backup=backup_id, sqlstate=state)
                break
    except Lost:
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
        unused = [(r[0], int(r[1])) for r in
                  (await db.execute(text(_UNUSED_SQL), {"pid": package_id})).all()]
        # The new export replaces the oldest ones of this app: past the count,
        # and also when their bytes leave no room for it.
        old: list[str] = []
        while unused and (len(unused) >= KEEP_UNUSED or held + size > BACKUP_ORG_BYTES):
            bid, freed = unused.pop()
            old.append(bid)
            held -= freed
        if held + size > BACKUP_ORG_BYTES:
            raise _TooLarge(held + size)
        await _write_copy(db, package_id, backup_id, size)
        if old:
            await db.execute(text(_RETIRE_SQL), {"ids": old})


async def _write_copy(db: Any, package_id: str, backup_id: str, size: int) -> None:
    """The rows and the files of the copy, and the state ``ready``."""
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
        raise Lost
    await db.execute(text(_AUDIT_READY_SQL), {"bid": backup_id})


async def copy_now(db: Any, package_id: str, backup_id: str) -> None:
    """Fill the backup *backup_id* in the transaction of a restore (STU-MCP S3c). The
    caller holds the ``apps`` row and the org lock, so no write falls between this
    copy and the restore. It has no size limit, because nothing may go without it."""
    size = (await objects_store.data_bytes(db, package_id)
            + await files_store.render_bytes(db, package_id))
    await _write_copy(db, package_id, backup_id, size)


async def _after(organization_id: str) -> None:
    """Delete what has expired. A fault here keeps the new backup, and the
    daily loop tries again."""
    try:
        await drop_expired(organization_id)
    except Exception as exc:
        _log.warning("studio.data_backup.retire_failed", error=type(exc).__name__)


async def _fail(organization_id: str, backup_id: str, why: str, extra: dict[str, Any]) -> None:
    try:
        async with tenant_session(organization_id) as db:
            await db.execute(text(_FAIL_SQL), {
                "bid": backup_id, "why": why, "summary": json.dumps(extra), "days": FAILED_DAYS})
    except Exception as exc:  # the next start or read closes the row
        _log.warning("studio.data_backup.fail_failed", backup=backup_id,
                     error=type(exc).__name__)


# ── the end of a backup ──────────────────────────────────────────────────────


async def _purge_step(db: Any, backup_id: str, limit: int) -> int:
    """Delete at most *limit* rows of one backup, and the backup itself after
    the last one. Answers the rows deleted, the backup counted as one."""
    for sql in (_PURGE_FILES_SQL, _PURGE_STAGED_SQL, _PURGE_ROWS_SQL):
        gone = int((await db.execute(text(sql), {"bid": backup_id, "n": limit})).rowcount or 0)
        if gone:
            return gone
    return int((await db.execute(text(_DROP_SQL), {"bid": backup_id})).rowcount or 0)


async def drop_expired(organization_id: str, *, max_steps: int = 5_000) -> int:
    """Close each stopped backup of the org. Then delete each expired one in
    small transactions, and answer the number of backups that went."""
    async with tenant_session(organization_id) as db:
        await close_stopped(db)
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


_KEEP_SQL = (
    "UPDATE studio_data_backups SET expires_at = 'infinity' "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:bid AS uuid) AND state = 'ready' "
    "AND expires_at > now()"
)
_LIST_SQL = (
    f"SELECT {_COLUMNS} FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} "
    "AND package_id = CAST(:pid AS uuid) AND expires_at > now() "
    "ORDER BY created_at DESC, id LIMIT :n"
)
#: A row that a job holds is not free. The caller then answers busy.
_END_SQL = (
    f"UPDATE studio_data_backups SET expires_at = now() WHERE organization_id = {_BOUND_ORG} "
    "AND id = ANY(ARRAY(SELECT id FROM studio_data_backups "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND id = CAST(:bid AS uuid) AND state <> 'running' FOR UPDATE SKIP LOCKED))"
)
#: The most backups that one list gives.
LIST_MAX = 100


async def keep(db: Any, backup_id: str) -> None:
    """Take the expiry off. No restore can use the backup now, and it may be the only
    copy, so the owner decides when it goes (STU-MCP S3c)."""
    await db.execute(text(_KEEP_SQL), {"bid": backup_id})


async def list_backups(db: Any, package_id: str) -> list[Backup]:
    """The backups of the app that still live, the newest first."""
    await close_stopped(db, package_id)
    return [_backup(r) for r in (await db.execute(text(_LIST_SQL), {
        "pid": package_id, "n": LIST_MAX})).all()]


async def next_ends(db: Any, package_id: str) -> frozenset[str]:
    """The backups that one more export of the app ends by the count rule of :func:`_copy`
    (STU-MCP S5b). The limit of the org can end more, and only the copy knows its size."""
    rows = (await db.execute(text(_UNUSED_SQL), {"pid": package_id})).all()
    return frozenset(str(r[0]) for r in rows[KEEP_UNUSED - 1:])


async def end(db: Any, package_id: str, backup_id: str) -> bool:
    """End one backup now, and answer False while a job holds it. The caller commits,
    and then :func:`drop_expired` deletes the rows."""
    return bool((await db.execute(text(_END_SQL), {
        "pid": package_id, "bid": backup_id})).rowcount)


async def count(db: Any, package_id: str) -> int:
    """The backups of the app, for the preview of a delete."""
    return int((await db.execute(text(_COUNT_SQL), {"pid": package_id})).scalar_one())
