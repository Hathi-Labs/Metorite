"""The migration of the data of a Studio app (STU-MCP S3b, task 6508).

Spec: ``project-docs/specs/ai_studio.md`` §6.9, "The import and the publish that
migrates". Fence, R8: ``tests/unit/test_studio_data_import_r8.py``.

**S3b-1, this module: the import.** :func:`stage` writes ``studio_migration_rows``
and nothing else, so no member sees a staged record. A call stages each of its
records, or none of them. The publish of S3b-2 reads the rows, and it checks
each one again against the draft and the data of that moment.

**What the agent may not send.** The store fills some fields: a computed one, an
auto-number, and the author and the time of a note. The agent leaves each of them
out, or sends the value of the backup, and the record keeps it. A sensitive field
(``data_backups.sensitive_keys``) never left Metorite, so no import names it. No
import removes a record that holds a value in one, or moves it to another table.

**No value in a message.** A problem names the record and the field only.

**Tenancy (R5).** The caller binds the org and lets only the owner of the app in.
RLS binds each statement, and each statement names the bound org too.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from acb_common.studio_fields import (
    MAX_RECORD_BYTES_PER_ORG,
    MAX_RECORDS_PER_ORG,
    FieldError,
    FieldSpec,
    RecordError,
    autonumber_fields,
    drop_blank_texts,
    filled_fields,
    record_json,
    validate_record,
)
from acb_common.studio_rules import Rule
from sqlalchemy import text

from gateway.studio import data_backups, objects_store

_BOUND_ORG = "NULLIF(current_setting('app.tenant_id', true), '')::uuid"

#: The records of one import.
IMPORT_RECORDS = 500
#: The problems that one answer names.
MAX_PROBLEMS = 50

#: A migration that took the backup sets ``used_at``, and then no import may
#: change what it read. The lock makes the two wait for each other.
_LOCK_SQL = (
    f"SELECT used_at FROM studio_data_backups WHERE organization_id = {_BOUND_ORG} "
    "AND id = CAST(:bid AS uuid) AND state = 'ready' AND expires_at > now() FOR UPDATE"
)
_RECORDS_SQL = (
    "SELECT row_key, object_id::text, body -> 'data' FROM studio_backup_rows "
    f"WHERE organization_id = {_BOUND_ORG} AND backup_id = CAST(:bid AS uuid) "
    "AND kind = 'record' AND object_id = ANY(CAST(:oids AS uuid[])) "
    "AND row_key = ANY(CAST(:ids AS text[]))"
)
_NEW_SQL = (
    f"SELECT record_id::text FROM studio_migration_rows WHERE organization_id = {_BOUND_ORG} "
    "AND backup_id = CAST(:bid AS uuid) AND is_new AND record_id = ANY(CAST(:ids AS uuid[]))"
)
_FILES_SQL = (
    f"SELECT id::text FROM studio_backup_files WHERE organization_id = {_BOUND_ORG} "
    "AND backup_id = CAST(:bid AS uuid) AND id = ANY(CAST(:ids AS uuid[]))"
)
#: It ends the claim of a job too. A job that prepares lets the rows go between its two
#: transactions, and it must not store the counts of the rows before this import.
_WITHDRAW_SQL = (
    "UPDATE studio_data_backups SET prepared = NULL, migrate_job = NULL, migrate_state = "
    "CASE WHEN migrate_state IN ('prepared', 'running') THEN NULL ELSE migrate_state END "
    f"WHERE organization_id = {_BOUND_ORG} AND id = CAST(:bid AS uuid) "
    "AND (prepared IS NOT NULL OR migrate_state = 'running')"
)
_CLEAR_SQL = (
    f"DELETE FROM studio_migration_rows WHERE organization_id = {_BOUND_ORG} "
    "AND backup_id = CAST(:bid AS uuid)"
)
_UNSTAGE_SQL = _CLEAR_SQL + " AND is_new AND record_id = ANY(CAST(:ids AS uuid[]))"
_STAGE_SQL = (
    "INSERT INTO studio_migration_rows "
    "(backup_id, record_id, object_name, is_new, data, size_bytes, created_by, via) "
    "SELECT CAST(:bid AS uuid), r.id, :name, r.is_new, r.data, "
    "coalesce(octet_length(r.data::text), 0), lower(:me), :via "
    "FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS r(id uuid, is_new boolean, data jsonb) "
    "ON CONFLICT (organization_id, backup_id, record_id) DO UPDATE SET "
    "object_name = EXCLUDED.object_name, is_new = EXCLUDED.is_new, data = EXCLUDED.data, "
    "size_bytes = EXCLUDED.size_bytes, "
    "created_by = EXCLUDED.created_by, via = EXCLUDED.via, updated_at = now()"
)
#: Two imports of two apps count one after the other, until the transaction ends.
_COUNT_LOCK_SQL = (
    "SELECT pg_advisory_xact_lock(hashtextextended("
    f"'studio_migration_rows:' || {_BOUND_ORG}::text, 0))"
)
#: The staged records of the backup, then the records and the bytes of the org.
_TOTAL_SQL = (
    "SELECT count(*) FILTER (WHERE backup_id = CAST(:bid AS uuid)), count(*), "
    "coalesce(sum(size_bytes), 0) FROM studio_migration_rows "
    f"WHERE organization_id = {_BOUND_ORG}"
)

_STAGED_OF_SQL = (
    "SELECT backup_id::text, count(*), count(*) FILTER (WHERE data IS NULL) FROM studio_migration_rows "
    f"WHERE organization_id = {_BOUND_ORG} AND backup_id = ANY(CAST(:bids AS uuid[])) GROUP BY 1"
)


async def staged_counts(db: Any, backup_ids: Sequence[str]) -> dict[str, tuple[int, int]]:
    """How many records an agent staged for each backup of *backup_ids*, and how many of them it
    asks to remove (STU-MCP S2b). A backup with none has no entry."""
    if not backup_ids:
        return {}
    return {str(r[0]): (int(r[1]), int(r[2])) for r in (await db.execute(
        text(_STAGED_OF_SQL), {"bids": list(backup_ids)})).all()}


NOT_IN_BACKUP = ("The backup holds no record of this id. Leave id out for a new record, or send "
                 "an id that an import gave.")
TWICE = "This call holds the record more than once."
OTHER_TABLE = "The record is in another table of the backup. Name that table to remove it."
SENSITIVE = ("Field `{key}` is sensitive, so no import can set it. Leave it out, and the record "
             "keeps its value.")
SENSITIVE_STAYS = ("Table `{name}` has a sensitive field, or a rule or a relation reads it with one. So "
                   "an import cannot remove its records or move them to another table.")
PINNED = ("A rule reads field `{key}` together with a sensitive field, so an import cannot set it. "
          "Leave it out, and a record of the backup keeps its value.")
STORE_FILLS = ("The store fills field `{key}`. Leave it out, or send the value that the backup "
               "holds.")
NO_FILE = "Field `{key}` names a file that the backup does not hold."
NOT_A_RECORD = "A record is {\"id\": \"<uuid>\", \"data\": {...} or null}. Only id may be left out."
NEW_IS_NULL = "A new record needs data. Only a record of the backup can be null."


class NoDraftTable(Exception):
    """The draft has no table of that name."""


class BackupUsed(Exception):
    """A migration used the backup, or it ended. It takes no more records."""


class DoesNotFit(Exception):
    """The records do not fit. Nothing of the call is staged."""

    def __init__(self, problems: Sequence[dict[str, Any]]) -> None:
        super().__init__("The records do not fit the draft.")
        self.problems = list(problems[:MAX_PROBLEMS])
        self.count = len(problems)


class TooMuch(Exception):
    """The staged records of all backups of the org pass a limit."""


@dataclass(frozen=True)
class Staged:
    #: The id of each record of the call, in the order of the call.
    ids: list[str]
    #: The staged records of the backup after the call.
    total: int


@dataclass
class _Draft:
    """The table of the draft that takes the records."""

    fields: tuple[FieldSpec, ...]
    #: The keys that the store fills.
    filled: frozenset[str]
    file_keys: tuple[str, ...]
    rules: tuple[Rule, ...]


@dataclass
class _Call:
    problems: list[dict[str, Any]] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    unstage: list[str] = field(default_factory=list)
    #: Each file that a record names: the place, the record, the key and the id.
    files: list[tuple[int, str | None, str, str]] = field(default_factory=list)

    def refuse(self, index: int, rid: str | None, key: str | None, message: str) -> None:
        self.problems.append({"index": index, "id": rid, "field": key, "message": message})


def _draft(objects: Any, name: str, live: Sequence[objects_store.StudioObject]) -> _Draft:
    entry = next((o for o in objects or [] if isinstance(o, Mapping) and o.get("name") == name),
                 None)
    if entry is None:
        raise NoDraftTable
    fields, rules = objects_store.manifest_object(
        entry, next((o for o in live if o.name == name), None))
    filled = objects_store.computed_targets(rules) | {
        f.key for f in (*autonumber_fields(fields), *filled_fields(fields))}
    # The store fills these, so a record with no value yet still fits.
    fields = [replace(f, required=False) if f.key in filled else f for f in fields]
    return _Draft(tuple(fields), filled, tuple(f.key for f in fields if f.type == "file"), rules)


def new_id(backup_id: str, name: str, key: str, index: int) -> str:
    """The id of a new record. The same call gives the same id, so a repeat
    after a lost answer stages the record again and makes no second one. The
    table is in it, so one key on two tables replaces nothing."""
    return str(uuid.uuid5(uuid.UUID(backup_id), f"{name}:{key}:{index}"))


def _parse(records: Sequence[Any], call: _Call) -> list[tuple[int, str | None, Any]]:
    """The place, the id and the data of each record that has the right form."""
    out: list[tuple[int, str | None, Any]] = []
    seen: set[str] = set()
    for i, raw in enumerate(records):
        rid = raw.get("id") if isinstance(raw, Mapping) else None
        ok = (isinstance(raw, Mapping) and set(raw) <= {"id", "data"} and "data" in raw
              and (raw["data"] is None or isinstance(raw["data"], Mapping)))
        if ok and rid is not None:
            try:
                rid = str(uuid.UUID(rid)) if isinstance(rid, str) else ""
            except ValueError:
                rid = ""
            ok = bool(rid)
        if not ok:
            call.refuse(i, None, None, NOT_A_RECORD)
            continue
        if rid is not None and rid in seen:
            call.refuse(i, rid, None, TWICE)
            continue
        if rid is not None:
            seen.add(rid)
        out.append((i, rid, raw["data"]))
    return out


def _check(call: _Call, draft: _Draft, name: str, i: int, rid: str | None,
           data: Mapping[str, Any], old: Mapping[str, Any],
           guard: objects_store.MoveGuard, *, stays: bool) -> dict[str, Any] | None:
    """The values to stage for one record of the table *name*, or None with a
    problem. *stays* is True for a record of the backup in this table, and *old* is
    then that record. For any other record *old* is empty.

    ⚠️ No answer depends on a hidden value, because the agent writes the draft and
    could then read the value from the answers (SHARE-2). So the check never
    reads one, and the guard keeps the definition of each sensitive field."""
    secret, pinned = (g.get(name, frozenset()) for g in (guard.secret, guard.pinned))
    # A record that is new in the table reads a blank text as a create does (task 6674).
    # A sensitive key stays in, so the refusal below also names a blank one.
    values = dict(data)
    if not stays:
        values = {k: data[k] for k in data if k in secret} | drop_blank_texts(draft.fields, data)
    for key in sorted(k for k in values if isinstance(k, str) and k in secret):
        call.refuse(i, rid, key, SENSITIVE.format(key=key))
        return None
    for key in sorted(draft.filled & set(values)):
        if values.pop(key) != old.get(key):
            call.refuse(i, rid, key, STORE_FILLS.format(key=key))
            return None
    for key in sorted(pinned - draft.filled):
        if key in values and values[key] != old.get(key):
            call.refuse(i, rid, key, PINNED.format(key=key))
            return None
        if key in old and any(f.key == key for f in draft.fields):
            values[key] = old[key]
    # A record of this table keeps its hidden values, so only the others must fit.
    fields = [f for f in draft.fields if not (stays and f.key in secret)]
    try:
        started = objects_store.start_states(
            draft.rules, values, old if stays else None, secret | pinned)
        whole = objects_store.one_of_each_file(fields, validate_record(fields, started), old)
        objects_store.check_file_counts(fields, whole, old)
        record_json(whole)
        if stays:
            objects_store.check_move_size(draft.fields, secret, whole, old)
    except FieldError as exc:
        call.refuse(i, rid, exc.field, exc.message)
        return None
    except RecordError as exc:
        call.refuse(i, rid, None, str(exc))
        return None
    # The publish fills a first state again, so the staged row holds only what was sent.
    whole = {k: v for k, v in whole.items() if k in values and started[k] == values[k]}
    for key in draft.file_keys:
        value = whole.get(key)
        for one in value if isinstance(value, list) else [value] if value else []:
            call.files.append((i, rid, key, one["id"]))
    return whole


def _remove(call: _Call, i: int, rid: str | None, home: str | None, name: str,
            guard: objects_store.MoveGuard) -> bool:
    """Stage the removal of one record of the table *home*. A new record only
    leaves the staged rows. Answers False with a problem."""
    if rid is None:
        call.refuse(i, None, None, NEW_IS_NULL)
    elif home is None:
        call.unstage.append(rid)
        return True
    elif home != name:
        call.refuse(i, rid, None, OTHER_TABLE)
    elif home in guard.stay:
        call.refuse(i, rid, None, SENSITIVE_STAYS.format(name=home))
    else:
        call.rows.append({"id": rid, "is_new": False, "data": None})
        return True
    return False


async def _check_files(db: Any, backup: data_backups.Backup, call: _Call) -> None:
    """Refuse each value that names a file outside *backup*."""
    if not call.files:
        return
    known = {r[0] for r in (await db.execute(text(_FILES_SQL), {
        "bid": backup.id, "ids": sorted({f[3] for f in call.files})})).all()}
    for i, rid, key, fid in call.files:
        if fid not in known:
            call.refuse(i, rid, key, NO_FILE.format(key=key))


async def _guard(db: Any, backup: data_backups.Backup, live: Sequence[objects_store.StudioObject],
                 objects: Sequence[Any]) -> objects_store.MoveGuard:
    """The guard of the sensitive fields, or :class:`DoesNotFit` when the draft
    changes one. Then no record of any table is staged."""
    withheld = await data_backups.sensitive_keys(db, backup)
    guard = objects_store.move_guard(live, objects, {
        str(o["name"]): withheld.get(str(o["id"]), ()) for o in backup.summary["objects"]})
    if guard.problems:
        raise DoesNotFit([{"index": None, "id": None, "field": key, "message": message}
                          for _table, key, message in guard.problems])
    return guard


async def stage(db: Any, member: str, backup: data_backups.Backup, objects: Any, name: str,
                records: Sequence[Any], *, key: str, via: str | None = None,
                start_over: bool = False) -> Staged:
    """Stage *records* for the table *name* of the draft, whose objects are
    *objects*. *key* names the call. With *start_over*, the call first removes
    each staged record of the backup.

    Raises :class:`BackupUsed`, :class:`NoDraftTable`, :class:`DoesNotFit` and
    :class:`TooMuch`, and then the caller must roll back."""
    locked = (await db.execute(text(_LOCK_SQL), {"bid": backup.id})).first()
    if locked is None or locked[0] is not None:
        raise BackupUsed
    # S3d: the owner read the counts of the old records, so the version waits no more.
    await db.execute(text(_WITHDRAW_SQL), {"bid": backup.id})
    live = await objects_store.list_objects(db, backup.package_id)
    draft = _draft(objects, name, live)
    if start_over:
        await db.execute(text(_CLEAR_SQL), {"bid": backup.id})

    call = _Call()
    parsed = _parse(records, call)
    ids = [rid for _, rid, _ in parsed if rid is not None]
    names = {str(o["id"]): str(o["name"]) for o in backup.summary["objects"]}
    old: dict[str, tuple[str, dict[str, Any]]] = {}
    staged_new: set[str] = set()
    if ids:
        old = {r[0]: (r[1], dict(r[2])) for r in (await db.execute(text(_RECORDS_SQL), {
            "bid": backup.id, "oids": list(names), "ids": ids})).all()}
        staged_new = {r[0] for r in (await db.execute(
            text(_NEW_SQL), {"bid": backup.id, "ids": ids})).all()}
    guard = await _guard(db, backup, live, objects)

    out: list[str] = []
    for i, rid, data in parsed:
        oid, before = old.get(rid or "", ("", {}))
        home = names.get(oid)
        if rid is not None and home is None and rid not in staged_new:
            call.refuse(i, rid, None, NOT_IN_BACKUP)
        elif data is None:
            if _remove(call, i, rid, home, name, guard):
                out.append(str(rid))
        elif home not in (None, name) and home in guard.stay:
            call.refuse(i, rid, None, SENSITIVE_STAYS.format(name=home))
        else:
            values = _check(call, draft, name, i, rid, data, before if home == name else {}, guard,
                            stays=home == name)
            if values is None:
                continue
            made = rid or new_id(backup.id, name, key, i)
            if rid is None and made in ids:
                call.refuse(i, made, None, TWICE)
                continue
            call.rows.append({"id": made, "is_new": home is None, "data": values})
            out.append(made)

    await _check_files(db, backup, call)
    if call.problems:
        raise DoesNotFit(sorted(call.problems, key=lambda p: p["index"]))
    if call.unstage:
        await db.execute(text(_UNSTAGE_SQL), {"bid": backup.id, "ids": call.unstage})
    if call.rows:
        await db.execute(text(_STAGE_SQL), {
            "bid": backup.id, "name": name, "me": member, "via": via,
            "rows": json.dumps(call.rows, ensure_ascii=False)})
    await db.execute(text(_COUNT_LOCK_SQL))
    total, of_org, size = (await db.execute(text(_TOTAL_SQL), {"bid": backup.id})).one()
    if of_org > MAX_RECORDS_PER_ORG or size > MAX_RECORD_BYTES_PER_ORG:
        raise TooMuch
    return Staged(out, int(total))
