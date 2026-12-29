"""The publish that migrates the data of a Studio app (STU-MCP S3b-2, task 6508).

Spec: ``project-docs/specs/ai_studio.md`` §6.9, "How the job of S3b-2 writes".
Fence, R8: ``tests/unit/test_studio_data_migrate_r8.py``.

The publish route owns the transaction and the publish path. It calls, in this
order: :func:`prepare`, then ``objects_store.sync_objects`` of each publish, then
:func:`finish`. A refusal of any step rolls back the whole transaction, so the
app keeps its version and each record.

**Why the backup is the source.** Under the locks, the mark of the data equals the
mark of the backup. So the rows of the backup are the live rows, and a restore can
bring back each record that this job changes or removes.

**The job.** The state sits on the row of the backup (migration 819).
:func:`claim` lets one job run. :func:`finish` writes the answer and ``used_at`` in
the transaction of the publish, so the app never migrates twice from one backup.

**No value in a message.** A problem names the table, the record and the field.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from acb_common.db import statement_ms, tenant_session
from acb_common.studio_access import Viewer
from acb_common.studio_fields import autonumber_fields
from acb_common.studio_rules import LOOKUP
from sqlalchemy import text

from gateway.studio import data_backups, data_migrate, files_store, objects_store
from gateway.studio.objects_store import Moved

_BOUND_ORG = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"

#: The longest job, in milliseconds. Each Studio write of the org waits for it.
MIGRATE_TIMEOUT_MS = 60_000
#: A ``running`` job that is older has no process.
STALE_SECONDS = 180
#: The most record text of one migration. The job holds the records in memory.
MAX_MIGRATE_BYTES = 50 * 1024 * 1024
#: The migrations that one process runs at one time, for the same reason.
MAX_JOBS = 1
#: The rows between two turns of the event loop.
PAGE = 500
RUNNING, FAILED, DONE = "running", "failed", "done"
#: S3d. A version waits for a person, and no job runs.
PREPARED = "prepared"

DATA_CHANGED = ("The data of the app changed after this backup, so nothing was published. Export "
                "again, and import the records again.")
#: STU-MCP S2b. The answers for a press that a person made on another state.
SEEN_STAGED = "The records of the agent changed after the box named them, so nothing was published."
SEEN_LIVE = "The live version changed after the box opened, so nothing was published."
TABLE_GOES = "The new version has no table `{name}`, and it holds {n} records."
NO_TABLE = "The draft has no table `{name}`. Import the record again."
ONE_WRITER = ("Only a logic module of the app writes `{name}`, so a migration cannot change its "
              "records.")
APPEND_ONLY = "Records of `{name}` are append-only, so a migration cannot change them."
TWO_RECORDS = "Field `{key}` names a file that another record or field names too."

_CLAIM_SQL = (
    "UPDATE studio_data_backups SET migrate_tree = :tree, migrate_state = 'running', "
    "migrate_job = CAST(:job AS uuid), "
    "migrate_seen_at = now(), migrate_result = NULL "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:bid AS uuid) AND state = 'ready' "
    "AND used_at IS NULL AND expires_at > now() AND (migrate_state IS DISTINCT FROM 'running' "
    "OR migrate_seen_at < now() - make_interval(secs => :stale)) RETURNING id"
)
_STATE_SQL = (
    "SELECT CASE WHEN migrate_state = 'running' AND migrate_seen_at < now() - "
    "make_interval(secs => :stale) THEN 'stopped' ELSE migrate_state END, "
    "migrate_tree, migrate_result, used_at IS NOT NULL "
    f"FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} AND id = CAST(:bid AS uuid)"
)
#: A job in the queue is alive.
_BEAT_SQL = (
    "UPDATE studio_data_backups SET migrate_seen_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:bid AS uuid) "
    "AND migrate_job = CAST(:job AS uuid) AND migrate_state = 'running' AND used_at IS NULL"
)
_FAIL_SQL = (
    "UPDATE studio_data_backups SET migrate_state = 'failed', "
    "migrate_result = CAST(:result AS jsonb) "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:bid AS uuid) "
    "AND migrate_job = CAST(:job AS uuid) AND migrate_state = 'running' AND used_at IS NULL"
)
#: The refusal goes out once, and the next call starts a new job.
_TAKE_FAILURE_SQL = (
    "UPDATE studio_data_backups SET migrate_state = NULL "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:bid AS uuid) "
    "AND migrate_state = 'failed' AND migrate_tree = :tree RETURNING migrate_result"
)
_USED_SQL = (
    "UPDATE studio_data_backups SET used_at = now(), migrate_state = 'done', "
    "migrate_result = CAST(:result AS jsonb), prepared = NULL, "
    "expires_at = now() + make_interval(days => :days) "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:bid AS uuid) AND used_at IS NULL "
    "AND migrate_job = CAST(:job AS uuid) AND migrate_state = 'running'"
)
_LOCK_SQL = (
    f"SELECT used_at FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} "
    "AND id = CAST(:bid AS uuid) AND state = 'ready' AND expires_at > now() FOR UPDATE"
)
_BYTES_SQL = (
    "SELECT coalesce((SELECT sum(octet_length(body::text)) FROM studio_backup_rows "
    f"WHERE organization_id = {_BOUND_ORG} AND backup_id = CAST(:bid AS uuid) "
    "AND kind = 'record'), 0) + coalesce((SELECT sum(size_bytes) FROM studio_migration_rows "
    f"WHERE organization_id = {_BOUND_ORG} AND backup_id = CAST(:bid AS uuid)), 0)"
)
_RECORDS_SQL = (
    "SELECT object_id::text, row_key, body FROM studio_backup_rows "
    f"WHERE organization_id = {_BOUND_ORG} AND backup_id = CAST(:bid AS uuid) "
    "AND kind = 'record' AND (object_id, row_key) > (CAST(:oid AS uuid), :after) "
    "ORDER BY object_id, row_key LIMIT :n"
)
_STAGED_SQL = (
    "SELECT record_id::text, object_name, is_new, data FROM studio_migration_rows "
    f"WHERE organization_id = {_BOUND_ORG} AND backup_id = CAST(:bid AS uuid) ORDER BY record_id"
)
_FILES_SQL = (
    "SELECT id::text, record_id::text, field_key FROM studio_backup_files "
    f"WHERE organization_id = {_BOUND_ORG} AND backup_id = CAST(:bid AS uuid)"
)
_OPEN_BATCH_SQL = (
    f"SELECT EXISTS (SELECT 1 FROM studio_batches WHERE organization_id = {_BOUND_ORG} "
    "AND package_id = CAST(:pid AS uuid) AND status = 'open')"
)


#: One app has one prepared version. A newer one takes the place of the older one.
_UNPREPARE_SQL = (
    "UPDATE studio_data_backups SET prepared = NULL, "
    "migrate_state = CASE WHEN migrate_state = 'prepared' THEN NULL ELSE migrate_state END "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND prepared IS NOT NULL AND used_at IS NULL"
)
_PREPARE_SQL = (
    "UPDATE studio_data_backups SET migrate_state = 'prepared', "
    "migrate_result = CAST(:result AS jsonb), prepared = CAST(:prepared AS jsonb) "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:bid AS uuid) AND used_at IS NULL "
    "AND migrate_job = CAST(:job AS uuid) AND migrate_state = 'running'"
)
_PREPARED_SQL = (
    f"SELECT prepared FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} "
    "AND id = CAST(:bid AS uuid) AND used_at IS NULL AND expires_at > now() FOR UPDATE"
)


class Refused(Exception):
    """The migration cannot run now. ``code`` names why, and ``extra`` holds the
    tables or the numbers. No part of it holds a value of a record."""

    def __init__(self, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.code, self.message, self.extra = code, message, extra


@dataclass(frozen=True)
class Seen:
    """STU-MCP S2b. What the Publish box named when the member pressed: the live version, the
    records that an agent staged on the backup, and how many of them ask to remove a record."""

    live_version: int
    staged: int
    staged_removed: int


@dataclass
class Plan:
    """What :func:`prepare` leaves for :func:`finish`."""

    backup: data_backups.Backup
    records: list[Moved]
    #: The data of each record that leaves a table, by table and id.
    removed: dict[str, dict[str, Any]]
    #: The rules of each table before the migration.
    rules: dict[str, frozenset[str]]
    usage: tuple[int, int]
    #: The keys that the migration may not touch.
    guard: objects_store.MoveGuard
    #: The place of each file: ``id``, ``table``, ``rid`` and ``key``.
    files: list[dict[str, str]]
    #: The tables that held a record. They are empty in the sync, and it must know: a
    #: level never goes down over a value (SHARE-2).
    held: frozenset[str] = frozenset()
    live_version: int | None = None


async def limit_time(db: Any, deadline: float) -> None:
    """Give each statement of this transaction the time to *deadline*, a
    ``time.monotonic``, and never less than the floor of the database seam
    (``acb_common.db.MIN_STATEMENT_MS``). The job ends at its own
    ``asyncio.timeout``, so the floor never moves the deadline of the job."""
    ms = statement_ms(deadline - time.monotonic())
    await db.execute(text("SELECT set_config('statement_timeout', :ms, true)"), {"ms": ms})


def timed_out(exc: Exception) -> bool:
    """True when the database stopped a statement at its time limit."""
    orig = getattr(exc, "orig", None)
    return "57014" in (getattr(orig, "sqlstate", None), getattr(orig, "pgcode", None))


async def claim(db: Any, backup_id: str, tree: str) -> str | None:
    """Let this call run the job of the backup, and answer the id of the job. None
    while another one runs, or after the backup was used. The caller commits
    before it starts the job. Each later write of the job names its id, so a job
    that lost the row to a new claim changes nothing."""
    job = str(uuid.uuid4())
    row = (await db.execute(text(_CLAIM_SQL), {
        "bid": backup_id, "tree": tree, "job": job, "stale": STALE_SECONDS})).first()
    return None if row is None else job


_GATES: dict[int, asyncio.Semaphore] = {}


async def _beat(organization_id: str, backup_id: str, job: str) -> None:
    async with tenant_session(organization_id) as db:
        if not (await db.execute(text(_BEAT_SQL), {
                "bid": backup_id, "job": job})).rowcount:
            raise data_backups.Lost


def gate() -> asyncio.Semaphore:
    """One gate for each event loop, as ``data_backups`` has."""
    loop = id(asyncio.get_running_loop())
    if loop not in _GATES:
        _GATES.clear()
        _GATES[loop] = asyncio.Semaphore(MAX_JOBS)
    return _GATES[loop]


@contextlib.asynccontextmanager
async def turn(organization_id: str, backup_id: str, job: str) -> AsyncIterator[None]:
    """One of the :data:`MAX_JOBS` places. Raises ``data_backups.Lost`` when the job
    ended while it waited."""
    async with data_backups.queued(
            gate(), lambda: _beat(organization_id, backup_id, job), backup_id):
        await _beat(organization_id, backup_id, job)
        yield


async def state(db: Any, backup_id: str) -> tuple[str | None, str | None, Any, bool]:
    """The state, the tree and the result of the job, and whether it is used. A
    job that sent no beat for :data:`STALE_SECONDS` is ``stopped``."""
    row = (await db.execute(text(_STATE_SQL), {
        "bid": backup_id, "stale": STALE_SECONDS})).one()
    return row[0], row[1], row[2], bool(row[3])


async def take_failure(db: Any, backup_id: str, tree: str) -> Any:
    """The refusal of the last job of this tree, once. None when there is none."""
    row = (await db.execute(text(_TAKE_FAILURE_SQL), {"bid": backup_id, "tree": tree})).first()
    return None if row is None else row[0]


async def fail(db: Any, backup_id: str, job: str, result: Mapping[str, Any]) -> None:
    await db.execute(text(_FAIL_SQL), {
        "job": job, "bid": backup_id, "result": json.dumps(result)})


def _drop(problems: list[dict[str, Any]], table: str, rid: str, key: str | None,
          message: str) -> None:
    problems.append({"object": table, "id": rid, "field": key, "message": message})


@dataclass
class _Work:
    """The shape of the draft and the marks of the backup, for each record."""

    tables: dict[str, objects_store.StudioObject]
    #: The field keys of each table of the draft.
    keys: dict[str, frozenset[str]]
    file_keys: dict[str, frozenset[str]]
    #: The keys that the store fills.
    filled: dict[str, frozenset[str]]
    #: The keys that a changed record takes from the backup.
    keep: dict[str, frozenset[str]]
    #: The tables that one logic module writes, live or in the draft.
    written: frozenset[str]
    #: What no migration may touch, from the definitions only (SHARE-2).
    guard: objects_store.MoveGuard
    problems: list[dict[str, Any]] = field(default_factory=list)
    removed: dict[str, dict[str, Any]] = field(default_factory=dict)
    records: list[Moved] = field(default_factory=list)
    #: The records that go with a table, with no staged row.
    lost: dict[str, int] = field(default_factory=dict)

    def leaves(self, table: str, rid: str, old: Mapping[str, Any]) -> None:
        """One record leaves *table*. The agent cannot see a sensitive value, so
        no record of such a table goes, with a value in it or with none."""
        if table in self.guard.stay:
            _drop(self.problems, table, rid, None, data_migrate.SENSITIVE_STAYS.format(name=table))
        self.removed.setdefault(table, {})[rid] = dict(old)

    def closed(self, table: str, rid: str) -> bool:
        """True when no staged record may go into *table*: a table that the draft
        does not have, a live ledger, or a table of one logic module."""
        live = self.tables.get(table)
        if table not in self.keys:
            text_ = NO_TABLE
        elif live is not None and live.append_only:
            text_ = APPEND_ONLY
        elif table in self.written:
            text_ = ONE_WRITER
        else:
            return False
        _drop(self.problems, table, rid, None, text_.format(name=table))
        return True

    def refused(self, table: str, rid: str, data: Mapping[str, Any],
                old: Mapping[str, Any]) -> bool:
        """True when the staged *data* sets a sensitive key, or changes a pinned one.
        A level or a rule can come after the import, so the publish asks again."""
        for key in sorted(self.guard.secret.get(table, frozenset()) & set(data)):
            _drop(self.problems, table, rid, key, data_migrate.SENSITIVE.format(key=key))
            return True
        pinned = self.guard.pinned.get(table, frozenset()) & self.keys[table] - self.filled[table]
        for key in sorted(pinned):
            if data.get(key) != old.get(key):
                _drop(self.problems, table, rid, key, data_migrate.PINNED.format(key=key))
                return True
        return False


def _work(objects: Sequence[Any], live: Sequence[objects_store.StudioObject],
          guard: objects_store.MoveGuard) -> _Work:
    tables = {o.name: o for o in live}
    keys, files, filled, keep = {}, {}, {}, {}
    for entry in objects:
        name = str(entry["name"])
        fields, rules = objects_store.manifest_object(entry, tables.get(name))
        keys[name] = frozenset(f.key for f in fields)
        files[name] = frozenset(f.key for f in fields if f.type == "file")
        looked = {str(r.get("target")) for r in entry.get("rules") or [] if r.get("kind") == LOOKUP}
        keep[name] = frozenset({f.key for f in autonumber_fields(fields)} | looked)
        filled[name] = keep[name] | objects_store.computed_targets(rules)
    written = {o.name for o in live if o.writer} | {
        str(e["name"]) for e in objects if e.get("writer")}
    return _Work(tables, keys, files, filled, keep, frozenset(written), guard)


def _old_record(work: _Work, table: str, rid: str, body: Mapping[str, Any],
                staged: tuple[str, Any] | None) -> None:
    """Work out what one record of the backup becomes."""
    old = dict(body["data"])
    made = {k: body[k] for k in ("created_by", "updated_by", "created_at", "updated_at")}
    secret = work.guard.secret.get(table, frozenset())
    if work.tables[table].append_only:
        if staged is not None:
            _drop(work.problems, table, rid, None, APPEND_ONLY.format(name=table))
        work.records.append(Moved(table, rid, old, old, fixed=True, **made))
        return
    if staged is None and table not in work.keys:
        work.lost[table] = work.lost.get(table, 0) + 1
        work.leaves(table, rid, old)
        return
    if staged is not None and table in work.written:
        _drop(work.problems, table, rid, None, ONE_WRITER.format(name=table))
        return
    if staged is not None and staged[1] is None:
        work.leaves(table, rid, old)
        return
    target = table if staged is None else staged[0]
    if staged is not None and work.closed(target, rid):
        return
    keys = work.keys[target]
    if staged is None:
        data = {k: v for k, v in old.items() if k in keys}
    else:
        data = dict(staged[1])
        if work.refused(target, rid, data, old if target == table else {}):
            return
    if target != table:
        work.leaves(table, rid, old)
        work.records.append(Moved(target, rid, data, None, staged=True, **{
            **made, "updated_by": None, "updated_at": None}))
        return
    if staged is not None:
        data.update({k: old[k] for k in secret | work.keep[table] if k in old and k in keys})
        made |= {"updated_by": None, "updated_at": None}
    work.records.append(Moved(table, rid, data, old, staged=staged is not None, **made))


async def _files(work: _Work, held: Mapping[str, list[tuple[str, str]]]) -> list[dict[str, str]]:
    """The place of each file: ``id``, ``table``, ``rid`` and ``key``. A record that
    the agent did not send keeps each file of a field that stays, also an old
    render that the field no longer names. A record of an append-only table keeps
    each file, and its rows did not go out. No staged record may name a file that
    another record or field names, in any order of the two."""
    places: dict[str, dict[str, str]] = {}
    owner: dict[str, tuple[Moved, str]] = {}
    for n, rec in enumerate(work.records):
        if n % PAGE == 0:
            await asyncio.sleep(0)
        mine = held.get(rec.id, ())
        if rec.fixed:
            found = set(mine)
        else:
            found = {(fid, key) for key in work.file_keys[rec.table]
                     for fid in objects_store.file_ids(rec.data.get(key))}
            if not rec.staged:
                found |= {(fid, key) for fid, key in mine if key in work.file_keys[rec.table]}
        for fid, key in sorted(found):
            other = owner.get(fid)
            if other is not None:
                at, at_key = (rec, key) if rec.staged else other
                if at.staged:
                    _drop(work.problems, at.table, at.id, at_key, TWO_RECORDS.format(key=at_key))
                continue
            owner[fid] = (rec, key)
            if not rec.fixed:
                places[fid] = {"id": fid, "table": rec.table, "rid": rec.id, "key": key}
    return list(places.values())


async def check_no_batch(db: Any, package_id: str, outcome: str) -> None:
    """No open batch of the app names a record of now."""
    if (await db.execute(text(_OPEN_BATCH_SQL), {"pid": package_id})).scalar_one():
        raise Refused("batch_open", f"A batch of this app is open, so {outcome}. Let it end in "
                      "Studio, then try again.")


async def _check_now(db: Any, backup: data_backups.Backup, live_version: int | None) -> None:
    """The backup is free, and it equals the data of now."""
    row = (await db.execute(text(_LOCK_SQL), {"bid": backup.id})).first()
    if row is None or row[0] is not None:
        raise Refused("backup_used", "A migration used this backup, or the backup has expired. "
                      "Make a new one.")
    if (await objects_store.data_mark(db, backup.package_id, live_version) != backup.data_mark
            or await files_store.has_unsaved_files(db, backup.package_id, backup.id)):
        raise Refused("data_changed", DATA_CHANGED)
    await check_no_batch(db, backup.package_id, "nothing was published")
    size = int((await db.execute(text(_BYTES_SQL), {"bid": backup.id})).scalar_one())
    if size > MAX_MIGRATE_BYTES:
        raise Refused("too_large", "This app holds more record text than one migration can take. "
                      "Nothing was published.", needed_bytes=size, limit_bytes=MAX_MIGRATE_BYTES)


def held(plan: Plan | None) -> frozenset[str]:
    """The tables whose records *plan* lifted, for ``held`` of ``sync_objects``. A plain publish lifts none."""
    return frozenset() if plan is None else plan.held


async def prepare(db: Any, backup: data_backups.Backup, *, live_version: int | None,
                  objects: Sequence[Any], remove_objects: Sequence[str],
                  seen: Seen | None = None) -> Plan:
    """Lock the org and the backup, work out each record, take the records out and
    change the tables. The caller holds the ``apps`` row FOR UPDATE, and it runs
    the sync next. Raises :class:`Refused`, or ``MoveRefused`` with the records.
    *seen* is what a person agreed to. An import takes the lock of the backup row too, so the
    records cannot change after this compare."""
    await objects_store.lock_org(db)
    await _check_now(db, backup, live_version)
    if seen is not None:
        if live_version != seen.live_version:
            raise Refused("live_changed", SEEN_LIVE)
        now = (await data_migrate.staged_counts(db, [backup.id])).get(backup.id, (0, 0))
        if now != (seen.staged, seen.staged_removed):
            raise Refused("staged_changed", SEEN_STAGED)
    live = await objects_store.list_objects(db, backup.package_id)
    names = {o.id: o.name for o in live}
    copied = await data_backups.sensitive_keys(db, backup)
    guard = objects_store.move_guard(live, objects, {
        names[oid]: keys for oid, keys in copied.items() if oid in names})
    if guard.problems:
        raise objects_store.MoveRefused([
            {"object": table, "id": None, "field": key, "message": message}
            for table, key, message in guard.problems], len(guard.problems))
    work = _work(objects, live, guard)
    staged: dict[str, tuple[str, Any]] = {}
    fresh: list[tuple[str, str, Any]] = []
    for rid, name, is_new, data in (await db.execute(
            text(_STAGED_SQL), {"bid": backup.id})).all():
        if is_new:
            fresh.append((rid, name, data))
        else:
            staged[rid] = (name, data)
    at = {"oid": str(uuid.UUID(int=0)), "after": ""}
    held_records: set[str] = set()
    while True:
        page = (await db.execute(text(_RECORDS_SQL), {"bid": backup.id, "n": PAGE, **at})).all()
        for oid, rid, body in page:
            held_records.add(names[oid])
            _old_record(work, names[oid], rid, body, staged.get(rid))
        if len(page) < PAGE:
            break
        at = {"oid": page[-1][0], "after": page[-1][1]}
    for rid, name, data in fresh:
        _new_record(work, rid, name, data)
    goes = [{"object": t, "records": n} for t, n in sorted(work.lost.items())
            if t not in remove_objects]
    if goes:
        raise Refused("tables_removed", " ".join(
            TABLE_GOES.format(name=g["object"], n=g["records"]) for g in goes)
            + " Name each one in remove_objects, or move its records first.", tables=goes)
    held: dict[str, list[tuple[str, str]]] = {}
    for fid, rid, key in (await db.execute(text(_FILES_SQL), {"bid": backup.id})).all():
        held.setdefault(rid, []).append((fid, key))
    places = await _files(work, held)
    if work.problems:
        raise objects_store.MoveRefused(work.problems, len(work.problems))
    plan = Plan(backup, work.records, work.removed,
                {o.name: objects_store.rule_forms(o) for o in live},
                await objects_store.org_usage(db), guard, places, frozenset(held_records),
                live_version)
    await objects_store.lift_records(db, backup.package_id)
    await objects_store.reshape(db, backup.package_id, objects)
    return plan


def _new_record(work: _Work, rid: str, name: str, data: Any) -> None:
    if not work.closed(name, rid) and not work.refused(name, rid, data, {}):
        work.records.append(Moved(name, rid, dict(data), None, staged=True))


async def finish(db: Any, member: str, plan: Plan, *, objects: Sequence[Any], deadline: float,
                 via: tuple[str, str] | None) -> dict[str, dict[str, int]]:
    """Put each record and each file back, after the sync, and answer the counts of
    each table: kept, changed, added and removed."""
    pid = plan.backup.package_id
    await objects_store.order_fields(db, pid, objects)
    await objects_store.put_records(
        db, member, package_id=pid, viewer=Viewer(member),
        records=plan.records, removed=plan.removed, old_rules=plan.rules, deadline=deadline,
        usage=plan.usage, guard=plan.guard, via=via)
    ids = {o.name: o.id for o in await objects_store.list_objects(db, pid)}
    await files_store.put_back(db, package_id=pid, backup_id=plan.backup.id, places=[
        {"id": p["id"], "oid": ids[p["table"]], "rid": p["rid"], "key": p["key"]}
        for p in plan.files])
    return _counts(plan)


def _counts(plan: Plan) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for table in {r.table for r in plan.records} | set(plan.removed):
        out[table] = {"kept": 0, "changed": 0, "added": 0,
                      "removed": len(plan.removed.get(table, ()))}
    for r in plan.records:
        what = "added" if r.before is None else "changed" if r.data != r.before else "kept"
        out[r.table][what] += 1
    return dict(sorted(out.items()))


#: Each trigger of a workflow that names a table of the app.
_TRIGGERS_SQL = (
    "SELECT w.id, w.name, lower(w.owner_email) = lower(:me), t.config->'filter'->>'object', "
    "t.config->'filter'->>'timer', t.config->'filter'->'when', "
    "jsonb_exists(t.config->'filter', 'when') FROM workflow_triggers t JOIN workflows w "
    "ON w.id = t.workflow_id AND w.organization_id = t.organization_id "
    f"WHERE t.organization_id = {_BOUND_ORG} AND t.enabled AND w.status = 'published' "
    "AND t.config->'filter'->>'package_id' = :pid "
    "AND t.config->'filter'->>'object' IS NOT NULL ORDER BY w.name, t.id"
)


async def stale_triggers(db: Any, member: str, package_id: str,
                         objects: Sequence[Any]) -> list[dict[str, str | None]]:
    """The workflows that start on a table or a timer that *objects* does not hold, or on a
    value of a field that the stored tables cannot give (S3g). Each is its table and its name
    (S3d), and it is there once for a table, however many triggers it has. The name is None for a workflow of another member. The caller moved the tables
    before. It reads only."""
    from gateway.routes.workflows import record_condition

    rules = {str(o["name"]): {str(r.get("name")) for r in o.get("rules") or []} for o in objects}
    rows = (await db.execute(text(_TRIGGERS_SQL), {"pid": package_id, "me": member})).all()
    stored = ({o.name: o for o in await objects_store.list_objects(db, package_id)}
              if any(asks for *_, asks in rows) else {})
    found = {(wid, str(obj)): str(name) if mine else None
             for wid, name, mine, obj, timer, when, asks in rows
             if obj not in rules or (timer is not None and timer not in rules[obj])
             or (asks and record_condition.gone(when, stored[obj]))}
    return [{"object": obj, "name": name} for (_, obj), name in found.items()]


async def use(db: Any, backup_id: str, job: str, answer: Mapping[str, Any]) -> None:
    """Close the backup, in the transaction of the publish, with its *answer*. Its
    days start again, because it alone holds the records that went."""
    if not (await db.execute(text(_USED_SQL), {
            "bid": backup_id, "job": job, "result": json.dumps(answer),
            "days": data_backups.BACKUP_DAYS})).rowcount:
        raise Refused("backup_used", "A migration used this backup. Make a new one.")


async def put_prepared(db: Any, package_id: str, backup_id: str, job: str,
                       prepared: Mapping[str, Any], answer: Mapping[str, Any]) -> None:
    """End the job with a version that waits for a person (S3d). *prepared* is what
    the owner reads and the press uses. The backup stays unused."""
    await db.execute(text(_UNPREPARE_SQL), {"pid": package_id})
    if not (await db.execute(text(_PREPARE_SQL), {
            "bid": backup_id, "job": job, "result": json.dumps(answer),
            "prepared": json.dumps(prepared)})).rowcount:
        raise Refused("backup_used", "A migration used this backup. Make a new one.")


async def lock_prepared(db: Any, backup_id: str) -> dict[str, Any] | None:
    """Lock the backup and read what waits on it. None when an import or a newer
    version took it back. The caller holds the ``apps`` row and the org lock."""
    return (await db.execute(text(_PREPARED_SQL), {"bid": backup_id})).scalar_one_or_none()


_AUDIT_SQL = (
    "INSERT INTO app_audit (app_id, app_version, user_email, kind, detail) "
    "VALUES (CAST(:pid AS uuid), :version, lower(:me), 'action', CAST(:detail AS jsonb))"
)


async def audit(db: Any, member: str, plan: Plan, answer: Mapping[str, Any], *,
                via: str | None) -> None:
    """One audit row for the migration, with the counts and the connection."""
    detail = {"op": "package.data_migrate", "backup": plan.backup.id,
              "migrated": answer["migrated"], **({"via": via} if via else {})}
    await db.execute(text(_AUDIT_SQL), {
        "pid": plan.backup.package_id, "version": answer["version"]["version"], "me": member,
        "detail": json.dumps(detail)})
