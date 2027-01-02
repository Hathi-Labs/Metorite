"""The one store of the files that a record of a Studio app holds (WS-STU D13b).

Spec: ``project-docs/specs/ai_studio.md`` §14 D13b, and the row
``ai_studio_rows/STU-FILE.md`` for an upload. Migrations: the file that adds
``studio_record_files`` (442 at build, 523 at merge), the file that adds
``app_version`` (595 at merge, D13c-3), and the file that adds the upload
columns (673 at build, STU-FILE slice 1). The serve route is
``routes/studio/files.py``. ``tests/unit/test_studio_record_files_r8.py`` and
``tests/unit/test_studio_file_upload_r8.py`` run this SQL on a real Postgres.

**One module names the table.** This is the one module that runs SQL on
``studio_record_files``. Fence:
``test_studio_record_files.py::test_one_module_runs_sql_on_the_table``.

**Tenancy (R5).** Each function takes a session that the caller opened with
``tenant_session()``, so RLS binds each statement. No function takes an org.
An INSERT writes no ``organization_id``: the column DEFAULT reads the bound
tenant, and each other statement filters on ``_BOUND_ORG`` too. Fence:
``test_each_upload_statement_names_the_bound_org``.

**Two kinds of row (STU-FILE Q1).** A render (D13c) keeps its PDF in
``content``, and ``source`` is ``'render'`` (NULL for a row from before 673).
An upload keeps its bytes in the one object store
(``acb_common/object_store.py``, slug :data:`UPLOAD_SLUG`), and the row holds
the key, the digest and ``source = 'upload'``. A CHECK holds that each row has
exactly one home for its bytes. Postgres never holds the bytes of an upload.

**The life of an upload (STU-FILE Q3).**

1. :func:`stage_file` writes a STAGED row: ``record_id`` is NULL.
2. A create or an update of a record CLAIMS it: :func:`claim_staged` sets
   ``record_id`` in ONE statement, only for a staged row of the same org,
   package, object, field and member.
3. A later write that takes the file out of its field RELEASES it:
   :func:`release_files` sets ``released_at``. :func:`held_files` and
   :func:`read_file` skip a released row.
4. The daily sweep deletes the staged rows that nobody claimed
   (:func:`drop_stale_staged`), the released rows (:func:`drop_released`), and
   each object that no row holds (:func:`held_keys`).

**No statement UPDATEs the name, the type, the size, the key or the digest of
a row**, also through ``ON CONFLICT ... DO UPDATE``. So the names that a card
shows (:func:`describe`) are the names of the rows that the write claims.
Fence: ``test_no_statement_updates_the_name_type_or_size``.

**The caller decides who may read.** The store does not authenticate and
runs no row rule. The route runs the door order first, and calls
:func:`read_file` last, with the ids that the visible record named.

:func:`put_file` has two callers. One is the picture of a catalog product
(OI-6b-5a, ``routes/crm/product_pictures.py``). It holds the record lock, and it
puts no value in the record. The other is the render of D13c (``object:<name>.render``,
``routes/studio/invoke.py::_render_store``). It puts the file and sets the
``file`` field of the record in ONE SAVEPOINT, so a refused write leaves no
file row. It writes ``source = 'render'``.

**The version of a render (D13c-3, slice 4771b).** A render row holds
``app_version``: the live version of the app that the render read. The serve
route gives a viewer a render file only when this number is the live version.
NULL means that no version is known, and the route closes such a render row
to each viewer. An upload writes NULL, and the serve route compares no
version for it (STU-FILE Q4): an upload holds no value of the record.

**The sweep of a render (D13c-3).** :func:`drop_replaced` has two callers, the
picture of a product and the same ``_render_store``. In the same SAVEPOINT, after the write of the field,
it deletes each other row of the same record and field. So a field of a
render holds one file row, and a refused render keeps the old row. A row of
another field of the record stays. The record delete still removes each row
by cascade.

**The check of a write (D13b-2).** :func:`held_files` is the one read that
``objects_store._apply_write`` runs for the ``file`` values that an update
sets. A value must name a row of this table for the same org, package,
object, record and field, or a staged row that the write claims. The SQL
stays here, so one module still names the table.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text

__all__ = ["ALLOWED_MIMES", "MAX_FILE_BYTES", "MAX_KEYS_PER_READ", "SOURCE_RENDER",
           "SOURCE_UPLOAD", "STAGED_HOURS", "SWEEP_LIMIT", "UPLOAD_RATE_SQL", "UPLOAD_SLUG",
           "FileInfo", "FileStoreError", "RecordFile", "claim_staged", "describe",
           "drop_field_files", "drop_released", "drop_replaced", "drop_stale_staged", "field_bytes", "field_files", "held_files", "held_keys",
           "put_file", "read_file", "release_files", "stage_file",
           "staged_count", "upload_rate", "used_bytes"]

#: The most bytes of one file. The CHECK ``studio_record_files_size`` holds the
#: same number, and it is ``pdf_render.MAX_DOCUMENT_PDF_BYTES``.
MAX_FILE_BYTES = 10_000_000
#: The types that the CHECK ``studio_record_files_mime`` allows.
ALLOWED_MIMES = frozenset({"application/pdf", "image/png", "image/jpeg"})
#: The most characters of the name of a file.
MAX_NAME = 255
#: STU-FILE Q1. The slug of the object store for an upload, so a key is
#: ``<org>/studio-files/<32 hex>``. The CHECK ``studio_record_files_object_key``
#: holds the same text. Only the upload route puts with it (slice 2), so the
#: sweep of Q9 never deletes a key of another writer.
UPLOAD_SLUG = "studio-files"
#: The two values of ``source`` (STU-FILE Q4). NULL is a render from before 673.
SOURCE_RENDER = "render"
SOURCE_UPLOAD = "upload"
#: STU-FILE Q5. A staged row lives this long. The cap of the staged rows of a
#: member counts only the younger rows, and the sweep deletes the older ones.
STAGED_HOURS = 48
#: STU-FILE Q9. The most keys that :func:`held_keys` reads in one statement.
MAX_KEYS_PER_READ = 1000
#: STU-FILE Q9. The most rows that one sweep statement deletes.
SWEEP_LIMIT = 500

_KEY = re.compile(r"[a-z][a-z0-9_]{0,47}", re.ASCII)
#: The CHECK ``studio_record_files_object_key``. The CHECK
#: ``studio_record_files_key_org`` also holds that the org part is the org of
#: the row.
_OBJECT_KEY = re.compile(r"[0-9a-f-]{36}/studio-files/[0-9a-f]{32}", re.ASCII)
_SHA256 = re.compile(r"[0-9a-f]{64}", re.ASCII)

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

#: The pair test of one write: each ``(field_key, id)`` of the two arrays.
_PAIRS = ("(field_key, id) IN (SELECT k, f FROM unnest(CAST(:keys AS text[]), "
          "CAST(:fids AS uuid[])) AS w(k, f))")

#: The file of one field of one record. It reads ``content`` only for a row
#: with no ``object_key`` (a render), so the bytes of an upload never pass
#: through Postgres. A released row never answers (STU-FILE Q7).
_READ_SQL = (
    "SELECT id::text, name, mime, size_bytes, "
    "CASE WHEN object_key IS NULL THEN content END, created_at, app_version, "
    "object_key, source, sha256, released_at "
    "FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND object_id = CAST(:oid AS uuid) AND record_id = CAST(:rid AS uuid) "
    "AND field_key = :key AND id = CAST(:fid AS uuid) AND released_at IS NULL"
)

#: D13b-2. The files of one record among the pairs ``(field_key, id)`` of one
#: write, in ONE statement. ``id = ANY`` reads the primary key. The pair test
#: binds the field key of each id. STU-FILE slice 1: a released row is not
#: held, so a write cannot take back a released file.
_HELD_SQL = (
    "SELECT field_key, id::text FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND object_id = CAST(:oid AS uuid) AND record_id = CAST(:rid AS uuid) "
    "AND released_at IS NULL "
    f"AND id = ANY(CAST(:fids AS uuid[])) AND {_PAIRS}"
)

#: STU-FILE Q3 (verifier P2-B). The names of the files that a record holds,
#: for the card of a write that takes them out. It reads no bytes.
_HELD_NAMES_SQL = (
    "SELECT field_key, id::text, name FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND object_id = CAST(:oid AS uuid) AND record_id = CAST(:rid AS uuid) "
    "AND released_at IS NULL "
    f"AND id = ANY(CAST(:fids AS uuid[])) AND {_PAIRS}"
)

#: Task 6781. The metadata of the files that the records of one page hold. It reads
#: no bytes. ``id = ANY`` reads the primary key.
_SHOWN_SQL = (
    "SELECT record_id::text, field_key, id::text, name, mime, source FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND object_id = CAST(:oid AS uuid) AND record_id = ANY(CAST(:rids AS uuid[])) "
    "AND id = ANY(CAST(:fids AS uuid[])) AND released_at IS NULL"
)

#: D13c. The file of a render. ``source`` is the literal ``'render'``.
_INSERT_SQL = (
    "INSERT INTO studio_record_files "
    "(package_id, object_id, record_id, field_key, name, mime, size_bytes, content, "
    "created_by, app_version, source) "
    "VALUES (CAST(:pid AS uuid), CAST(:oid AS uuid), CAST(:rid AS uuid), :key, :name, "
    ":mime, :size, :content, :me, :version, 'render') "
    "RETURNING id::text"
)

#: STU-FILE Q3. A staged upload: no record, no content, no version. The bytes
#: are in the object store at ``object_key``.
_STAGE_SQL = (
    "INSERT INTO studio_record_files "
    "(package_id, object_id, record_id, field_key, name, mime, size_bytes, content, "
    "created_by, app_version, source, object_key, sha256) "
    "VALUES (CAST(:pid AS uuid), CAST(:oid AS uuid), NULL, :key, :name, :mime, :size, "
    "NULL, :me, NULL, 'upload', :object_key, :sha256) "
    "RETURNING id::text"
)

#: STU-FILE Q3. The claim of the staged rows of one write, in ONE statement.
#: Only a staged (``record_id IS NULL``), unreleased upload of the same org,
#: package, object, field and member is claimed. A second write that claims
#: the same row finds no row with ``record_id IS NULL``, so it claims nothing.
_CLAIM_SQL = (
    "UPDATE studio_record_files SET record_id = CAST(:rid AS uuid) "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND object_id = CAST(:oid AS uuid) AND record_id IS NULL "
    "AND source = 'upload' AND released_at IS NULL AND created_by = lower(:me) "
    f"AND id = ANY(CAST(:fids AS uuid[])) AND {_PAIRS} "
    "RETURNING field_key, id::text"
)

#: STU-FILE Q3. The release of the upload rows that a write took out of their
#: field. A render row stays: ``drop_replaced`` (D13c-3) owns it.
_RELEASE_SQL = (
    "UPDATE studio_record_files SET released_at = now() "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND object_id = CAST(:oid AS uuid) AND record_id = CAST(:rid AS uuid) "
    "AND source = 'upload' AND released_at IS NULL "
    f"AND id = ANY(CAST(:fids AS uuid[])) AND {_PAIRS}"
)

#: STU-FILE Q3, the card. The metadata of the staged rows that a write would
#: claim. It reads no bytes.
_DESCRIBE_SQL = (
    "SELECT field_key, id::text, name, mime, size_bytes FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND object_id = CAST(:oid AS uuid) AND record_id IS NULL "
    "AND source = 'upload' AND released_at IS NULL AND created_by = lower(:me) "
    f"AND id = ANY(CAST(:fids AS uuid[])) AND {_PAIRS} "
    "ORDER BY created_at, id"
)

#: STU-FILE Q5. The staged rows of one member that are younger than
#: :data:`STAGED_HOURS`. ``studio_upload_staged_idx`` serves it.
_STAGED_COUNT_SQL = (
    "SELECT count(*) FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} AND created_by = lower(:me) "
    "AND record_id IS NULL AND created_at > now() - make_interval(hours => :hours)"
)

#: STU-FILE Q5. Each byte that the org holds in this table: staged, claimed,
#: released and render rows. A released row counts until the sweep deletes it.
#: SHARE-1f: the second sum holds the uploads of one member, over all apps of the
#: org. A render is no upload, so it is not in that sum.
_USED_BYTES_SQL = (
    "SELECT COALESCE(sum(size_bytes), 0)::bigint, COALESCE(sum(size_bytes) FILTER "
    "(WHERE source = 'upload' AND created_by = lower(:me)), 0)::bigint "
    f"FROM studio_record_files WHERE organization_id = {_BOUND_ORG}"
)

#: STU-FILE Q9. The keys of a list that a row of the org holds, in ONE
#: statement. ``studio_upload_key_idx`` serves it. STU-MCP S3a: a backup holds
#: a key too, so the sweep keeps the bytes that only a backup names.
_HELD_KEYS_SQL = (
    "SELECT object_key FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} AND object_key = ANY(CAST(:keys AS text[])) "
    "UNION SELECT object_key FROM studio_backup_files "
    f"WHERE organization_id = {_BOUND_ORG} AND object_key = ANY(CAST(:keys AS text[]))"
)

#: STU-FILE Q9. The staged rows older than the cutoff. The predicate goes in
#: the OUTER ``WHERE`` and in the subselect, and the subselect skips a row
#: that a claim holds. So the outer predicate checks the row again after any
#: wait, and the sweep never deletes a row that a claim committed. Do not copy
#: ``objects_store._PURGE_CHANGES_SQL``: it filters in the subselect only.
_DROP_STALE_SQL = (
    "DELETE FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} "
    "AND record_id IS NULL AND created_at < :cutoff "
    "AND id = ANY(ARRAY("
    "SELECT id FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} "
    "AND record_id IS NULL AND created_at < :cutoff "
    "ORDER BY created_at LIMIT :n FOR UPDATE SKIP LOCKED))"
)

#: STU-FILE Q9. The released rows older than the cutoff, in the shape of
#: :data:`_DROP_STALE_SQL`.
_DROP_RELEASED_SQL = (
    "DELETE FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} "
    "AND released_at IS NOT NULL AND released_at < :cutoff "
    "AND id = ANY(ARRAY("
    "SELECT id FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} "
    "AND released_at IS NOT NULL AND released_at < :cutoff "
    "ORDER BY released_at LIMIT :n FOR UPDATE SKIP LOCKED)) "
    "RETURNING object_key"
)

#: D13c-3. Each row of one record and one field but the row *keep*, in ONE
#: statement. The bound org, the package, the object, the record and the
#: field key all bind, so no row of another field, record or org goes.
_DROP_SQL = (
    "DELETE FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND object_id = CAST(:oid AS uuid) AND record_id = CAST(:rid AS uuid) "
    "AND field_key = :key AND id <> CAST(:keep AS uuid)"
)

#: OI-6b-5a. The file of one field of each record of a list. The newest row of a
#: record wins, so a reader never sees two.
_FIELD_WHERE = (
    "FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND object_id = CAST(:oid AS uuid) AND record_id = ANY(CAST(:rids AS uuid[])) "
    "AND field_key = :key AND released_at IS NULL "
)
_FIELD_ORDER = "ORDER BY record_id, created_at DESC, id"
#: The metadata only.
_FIELD_FILES_SQL = ("SELECT DISTINCT ON (record_id) record_id::text, id::text, name, mime, source "
                    + _FIELD_WHERE + _FIELD_ORDER)
#: With the bytes, in the same statement, so no replace comes between the two. Only the
#: files that this server made: an upload has its bytes in the object store.
_FIELD_BYTES_SQL = ("SELECT DISTINCT ON (record_id) record_id::text, mime, content "
                    + _FIELD_WHERE + "AND source = 'render' " + _FIELD_ORDER)

#: OI-6b-5a. Each render row of one field of one record. An upload row has its
#: bytes in the object store, so :func:`release_files` owns it.
_DROP_FIELD_SQL = (
    "DELETE FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND object_id = CAST(:oid AS uuid) AND record_id = CAST(:rid AS uuid) "
    "AND field_key = :key AND source = 'render'"
)

#: STU-FILE Q5. The upload rows of one member in one package in the last day
#: and in the last minute, from ``app_audit`` (slice 2 writes them), in ONE
#: statement. The partial index ``studio_upload_rate_idx`` of 674 serves it.
#: ⚠️ ``'upload'`` is a SQL literal, never a bind: ``->>`` is not leakproof,
#: so the planner can use the partial index only when it proves the predicate
#: of the index from this text, and a generic plan has no value of a bind.
#: A refused photo that used the encoder counts too (``encoder`` is ``'ran'``),
#: so a loop of bad photos of one member never holds the one encoder (review of
#: PR 4249).
#: The R8 test reads the plan of this exact statement as the app role. The
#: bound org filters it beside RLS, as each statement of this module does. The
#: app role keeps the same index condition, and the org check is a filter.
#: ⚠️ The member compares as plain text, never as ``lower(user_email)``. The
#: upload route (slice 2) writes ``user_email`` lower-cased and trimmed, and
#: :func:`upload_rate` binds *me* the same way. ``lower()`` on the column is
#: not leakproof, so under FORCE RLS it is a filter and never an index
#: condition, also with an index on ``lower(user_email)``
#: (``docs/rls_and_indexes.md``, measured in the R8 test).
UPLOAD_RATE_SQL = (
    "SELECT count(*) FILTER (WHERE at > now() - interval '1 minute'), count(*) "
    "FROM app_audit "
    f"WHERE organization_id = {_BOUND_ORG} AND app_id = CAST(:pid AS uuid) "
    "AND user_email = :me "
    "AND at > now() - interval '1 day' "
    "AND detail->>'op' = 'upload' "
    "AND (detail->>'outcome' = 'ok' OR detail->>'encoder' = 'ran')"
)


class FileStoreError(ValueError):
    """A file that the store refuses before it reaches the database."""


@dataclass(frozen=True)
class RecordFile:
    """One file of a record. *app_version* is the live app version that the
    render read, or None (D13c-3).

    STU-FILE Q7. *content* holds the bytes of a render row. It is None for an
    upload row, whose bytes are in the object store at *object_key*."""

    id: str
    name: str
    mime: str
    size_bytes: int
    content: bytes | None
    created_at: datetime
    app_version: int | None = None
    object_key: str | None = None
    source: str | None = None
    sha256: str | None = None
    released_at: datetime | None = None


@dataclass(frozen=True)
class FileInfo:
    """STU-FILE Q3. The metadata of a staged upload, for the card. No bytes."""

    field_key: str
    id: str
    name: str
    mime: str
    size_bytes: int


def _id(raw: Any, what: str) -> str:
    try:
        return str(uuid.UUID(str(raw)))
    except (ValueError, TypeError, AttributeError):
        raise FileStoreError(f"{what} is not an id.") from None


def _key(raw: Any) -> str:
    if not isinstance(raw, str) or _KEY.fullmatch(raw) is None:
        raise FileStoreError("field_key is not a field key.")
    return raw


def _member(raw: Any) -> str:
    who = (raw if isinstance(raw, str) else "").strip().lower()
    if not who:
        raise FileStoreError("A file needs the member who makes it.")
    return who


def _name(raw: Any) -> str:
    if not isinstance(raw, str) or not 1 <= len(raw) <= MAX_NAME:
        raise FileStoreError(f"The name of a file holds 1 to {MAX_NAME} characters.")
    return raw


def _pairs(wanted: Sequence[tuple[str, str]]) -> dict[str, list[str]]:
    """The two arrays of the pair test. A bad key or id raises before a
    statement runs."""
    return {"keys": [_key(k) for k, _ in wanted],
            "fids": [_id(f, "file_id") for _, f in wanted]}


def _place(package_id: str, object_id: str) -> dict[str, str]:
    return {"pid": _id(package_id, "package_id"), "oid": _id(object_id, "object_id")}


async def read_file(db: Any, *, package_id: str, object_id: str, record_id: str,
                    field_key: str, file_id: str) -> RecordFile | None:
    """The file *file_id* that the field *field_key* of the record *record_id*
    holds, or None. The ids of the package, the object and the record all
    bind, so a file of another record never answers. A released row never
    answers. A bad id raises :class:`FileStoreError` before a statement runs.

    STU-FILE Q7. The answer of a render row holds its bytes. The answer of an
    upload row holds its key and no bytes: the caller streams them from the
    object store with no session open."""
    row = (await db.execute(text(_READ_SQL), {
        **_place(package_id, object_id), "rid": _id(record_id, "record_id"),
        "key": _key(field_key), "fid": _id(file_id, "file_id")})).first()
    if row is None:
        return None
    return RecordFile(id=str(row[0]), name=str(row[1]), mime=str(row[2]),
                      size_bytes=int(row[3]),
                      content=None if row[4] is None else bytes(row[4]),
                      created_at=row[5],
                      app_version=None if row[6] is None else int(row[6]),
                      object_key=None if row[7] is None else str(row[7]),
                      source=None if row[8] is None else str(row[8]),
                      sha256=None if row[9] is None else str(row[9]),
                      released_at=row[10])


async def held_files(db: Any, *, package_id: str, object_id: str, record_id: str,
                     wanted: Sequence[tuple[str, str]]) -> set[tuple[str, str]]:
    """D13b-2. Each pair ``(field_key, file_id)`` of *wanted* that names a file
    of the field *field_key* of the record *record_id*, in the package
    *package_id* and the bound org. One statement reads all the pairs of one
    write. A pair of another org, package, object, record or field is not in
    the answer, and neither is an id that names no row, nor a released row
    (STU-FILE slice 1). No pair runs no statement. A bad id raises
    :class:`FileStoreError` before a statement."""
    if not wanted:
        return set()
    rows = (await db.execute(text(_HELD_SQL), {
        **_place(package_id, object_id), "rid": _id(record_id, "record_id"),
        **_pairs(wanted)})).all()
    return {(str(r[0]), str(r[1])) for r in rows}


async def held_names(db: Any, *, package_id: str, object_id: str, record_id: str,
                     wanted: Sequence[tuple[str, str]]) -> dict[tuple[str, str], str]:
    """STU-FILE Q3 (verifier P2-B). The name of each file of *wanted* that the
    record *record_id* holds in that field, in the bound org: metadata only,
    for the card of a write that takes it out. No pair runs no statement."""
    if not wanted:
        return {}
    rows = (await db.execute(text(_HELD_NAMES_SQL), {
        **_place(package_id, object_id), "rid": _id(record_id, "record_id"),
        **_pairs(wanted)})).all()
    return {(str(r[0]), str(r[1])): str(r[2]) for r in rows}


@dataclass(frozen=True)
class ShownFile:
    """The metadata of one file that a record holds (task 6781)."""

    id: str
    name: str
    mime: str
    upload: bool


async def shown_files(db: Any, *, package_id: str, object_id: str,
                      wanted: Sequence[tuple[str, str, str]]) -> list[ShownFile]:
    """Task 6781. The metadata of each file of *wanted*, as ``(record id, field
    key, file id)``, that this record holds in this field, in the bound org. The
    ids of the package, the object, the record and the field all bind, as in
    :func:`read_file`. So a value that names a file of another record gives none.
    A released row gives none. An entry with a bad id is skipped, because one bad
    value must not close a page. No entry runs no statement."""
    good: set[tuple[str, str, str]] = set()
    for rid, key, fid in wanted:
        try:
            good.add((_id(rid, "record_id"), _key(key), _id(fid, "file_id")))
        except FileStoreError:
            continue
    if not good:
        return []
    rows = (await db.execute(text(_SHOWN_SQL), {
        **_place(package_id, object_id), "rids": sorted({r for r, _, _ in good}),
        "fids": sorted({f for _, _, f in good})})).all()
    return [ShownFile(id=str(r[2]), name=str(r[3]), mime=str(r[4]), upload=r[5] == SOURCE_UPLOAD)
            for r in rows if (str(r[0]), str(r[1]), str(r[2])) in good]


async def put_file(db: Any, member: str, *, package_id: str, object_id: str,
                   record_id: str, field_key: str, name: str, mime: str,
                   content: bytes, app_version: int | None) -> str:
    """Write one file that this server made, and answer its id. The render of D13c and
    the picture of a product (OI-6b-5a) call it. The row holds ``source = 'render'`` (STU-FILE slice 1).

    *app_version* is the live app version that the caller read, or None. A
    viewer reads the file only at that version, and never when it is None
    (D13c-3). The argument has no default, so each caller decides.

    The record must exist in the bound org: the composite foreign key refuses
    any other. The caps repeat the CHECKs, so a refusal here is a sentence and
    never a database error."""
    who = _member(member)
    if mime not in ALLOWED_MIMES:
        raise FileStoreError("A file is a PDF, a PNG or a JPEG.")
    if not isinstance(content, bytes | bytearray | memoryview):
        raise FileStoreError("The content of a file is bytes.")
    data = bytes(content)
    if len(data) > MAX_FILE_BYTES:
        raise FileStoreError(f"A file holds at most {MAX_FILE_BYTES} bytes.")
    _name(name)
    if app_version is not None and (
            isinstance(app_version, bool) or not isinstance(app_version, int) or app_version < 1):
        raise FileStoreError("The app version of a file is a number of 1 or more.")
    row = (await db.execute(text(_INSERT_SQL), {
        **_place(package_id, object_id), "rid": _id(record_id, "record_id"),
        "key": _key(field_key), "name": name, "mime": mime, "size": len(data),
        "content": data, "me": who, "version": app_version})).first()
    return str(row[0])


async def stage_file(db: Any, member: str, *, package_id: str, object_id: str,
                     field_key: str, name: str, mime: str, size_bytes: int,
                     object_key: str, sha256: str) -> str:
    """STU-FILE Q3. Write one STAGED upload row and answer its id. The row
    names no record, holds no bytes and no version, and holds
    ``source = 'upload'``. The bytes are already in the object store at
    *object_key*, which the caller put with :data:`UPLOAD_SLUG`.

    The package must be of the bound org: the composite foreign key refuses
    any other. The CHECK of 673 refuses a key of another org. The caps repeat
    the CHECKs, so a refusal here is a sentence and never a database error."""
    who = _member(member)
    if mime not in ALLOWED_MIMES:
        raise FileStoreError("A file is a PDF, a PNG or a JPEG.")
    if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) \
            or not 0 <= size_bytes <= MAX_FILE_BYTES:
        raise FileStoreError(f"A file holds at most {MAX_FILE_BYTES} bytes.")
    _name(name)
    if not isinstance(object_key, str) or _OBJECT_KEY.fullmatch(object_key) is None:
        raise FileStoreError("The key of an upload is not a key of the upload store.")
    if not isinstance(sha256, str) or _SHA256.fullmatch(sha256) is None:
        raise FileStoreError("The digest of an upload is 64 lower-case hex characters.")
    row = (await db.execute(text(_STAGE_SQL), {
        **_place(package_id, object_id), "key": _key(field_key), "name": name,
        "mime": mime, "size": size_bytes, "me": who, "object_key": object_key,
        "sha256": sha256})).first()
    return str(row[0])


async def claim_staged(db: Any, member: str, *, package_id: str, object_id: str,
                       record_id: str, wanted: Sequence[tuple[str, str]]
                       ) -> set[tuple[str, str]]:
    """STU-FILE Q3. Claim each staged upload of *wanted* for the record
    *record_id*, in ONE statement, and answer the pairs ``(field_key, id)``
    that it claimed.

    A row is claimed only when it is a staged, unreleased upload of the bound
    org, the package *package_id*, the object *object_id*, the field of its
    pair and the member *member*. The caller runs this in the SAVEPOINT of
    the write, and refuses the write when a pair is missing, so a refused
    write rolls the claim back. No pair runs no statement. A bad id raises
    :class:`FileStoreError` before a statement."""
    if not wanted:
        return set()
    rows = (await db.execute(text(_CLAIM_SQL), {
        **_place(package_id, object_id), "rid": _id(record_id, "record_id"),
        "me": _member(member), **_pairs(wanted)})).all()
    return {(str(r[0]), str(r[1])) for r in rows}


async def release_files(db: Any, *, package_id: str, object_id: str, record_id: str,
                        released: Sequence[tuple[str, str]]) -> int:
    """STU-FILE Q3. Set ``released_at`` on each upload row of *released* that
    the record *record_id* holds, and answer the count. A render row, a row
    of another record or field, and a row that is already released stay. No
    pair runs no statement."""
    if not released:
        return 0
    res = await db.execute(text(_RELEASE_SQL), {
        **_place(package_id, object_id), "rid": _id(record_id, "record_id"),
        **_pairs(released)})
    return int(res.rowcount or 0)


async def describe(db: Any, member: str, *, package_id: str, object_id: str,
                   wanted: Sequence[tuple[str, str]]) -> list[FileInfo]:
    """STU-FILE Q3, the card. The name, the type and the size of each staged
    upload of *wanted* that the member *member* made for its field. It reads
    no bytes. A file of another member, field, object or package adds
    nothing."""
    if not wanted:
        return []
    rows = (await db.execute(text(_DESCRIBE_SQL), {
        **_place(package_id, object_id), "me": _member(member), **_pairs(wanted)})).all()
    return [FileInfo(field_key=str(r[0]), id=str(r[1]), name=str(r[2]), mime=str(r[3]),
                     size_bytes=int(r[4])) for r in rows]


async def staged_count(db: Any, member: str) -> int:
    """STU-FILE Q5. The staged rows of *member* in the bound org that are
    younger than :data:`STAGED_HOURS`."""
    return int((await db.execute(text(_STAGED_COUNT_SQL), {
        "me": _member(member), "hours": STAGED_HOURS})).scalar_one())


async def used_bytes(db: Any, member: str) -> tuple[int, int]:
    """STU-FILE Q5 and SHARE-1f. The bytes of each file row of the bound org, and
    the bytes of the uploads of *member* in it. One statement reads both."""
    row = (await db.execute(text(_USED_BYTES_SQL), {"me": _member(member)})).one()
    return int(row[0]), int(row[1])


async def upload_rate(db: Any, member: str, *, package_id: str) -> tuple[int, int]:
    """STU-FILE Q5. The ``ok`` uploads of *member* in the package *package_id*,
    and the refused photos that used the encoder, in the last minute and in
    the last day, from ``app_audit`` (:data:`UPLOAD_RATE_SQL`). The member binds lower-cased and trimmed, the
    form in which the upload route writes ``user_email``."""
    row = (await db.execute(text(UPLOAD_RATE_SQL), {
        "pid": _id(package_id, "package_id"), "me": _member(member)})).one()
    return int(row[0]), int(row[1])


async def held_keys(db: Any, keys: Sequence[str]) -> set[str]:
    """STU-FILE Q9. Each key of *keys* that a row of the bound org holds, in
    ONE statement. At most :data:`MAX_KEYS_PER_READ` keys. No key runs no
    statement."""
    if not keys:
        return set()
    if len(keys) > MAX_KEYS_PER_READ:
        raise FileStoreError(f"One read takes at most {MAX_KEYS_PER_READ} keys.")
    if not all(isinstance(k, str) for k in keys):
        raise FileStoreError("A key is text.")
    rows = (await db.execute(text(_HELD_KEYS_SQL), {"keys": list(keys)})).all()
    return {str(r[0]) for r in rows}


def _limit(limit: int) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= SWEEP_LIMIT:
        raise FileStoreError(f"A sweep deletes 1 to {SWEEP_LIMIT} rows.")
    return limit


async def drop_stale_staged(db: Any, *, cutoff: datetime, limit: int = SWEEP_LIMIT) -> int:
    """STU-FILE Q9. Delete at most *limit* staged rows of the bound org made
    before *cutoff*, and answer the count. A row that a claim holds is
    skipped, and a row that a claim committed no longer matches."""
    res = await db.execute(text(_DROP_STALE_SQL), {"cutoff": cutoff, "n": _limit(limit)})
    return int(res.rowcount or 0)


async def drop_released(db: Any, *, cutoff: datetime, limit: int = SWEEP_LIMIT,
                        keys: list[str] | None = None) -> int:
    """STU-FILE Q9. Delete at most *limit* rows of the bound org released
    before *cutoff*, and answer the count. *keys* gets the object key of each
    row that went."""
    binds = {"cutoff": cutoff, "n": _limit(limit)}
    rows = (await db.execute(text(_DROP_RELEASED_SQL), binds)).all()
    if keys is not None:
        keys.extend(str(r[0]) for r in rows)
    return len(rows)


async def drop_replaced(db: Any, *, package_id: str, object_id: str, record_id: str,
                        field_key: str, keep_id: str) -> int:
    """D13c-3. Delete each file of the field *field_key* of the record
    *record_id* but the file *keep_id*, and answer the count.

    The caller holds the record lock and runs this in the SAVEPOINT of the
    write that set the field to *keep_id*. A file of another field, record,
    object, package or org stays. A bad id raises :class:`FileStoreError`
    before a statement runs."""
    res = await db.execute(text(_DROP_SQL), {
        **_place(package_id, object_id), "rid": _id(record_id, "record_id"),
        "key": _key(field_key), "keep": _id(keep_id, "file_id")})
    return int(res.rowcount or 0)


async def field_files(db: Any, *, package_id: str, object_id: str, field_key: str,
                      record_ids: Sequence[str]) -> dict[str, ShownFile]:
    """OI-6b-5a. The file of the field *field_key* of each record of *record_ids*, by
    record id, in the bound org. Metadata only, in one statement. A record with no
    file is not in the answer. No record runs no statement."""
    if not record_ids:
        return {}
    binds = _field_binds(package_id, object_id, field_key, record_ids)
    rows = (await db.execute(text(_FIELD_FILES_SQL), binds)).all()
    return {str(r[0]): ShownFile(id=str(r[1]), name=str(r[2]), mime=str(r[3]),
                                 upload=r[4] == SOURCE_UPLOAD) for r in rows}


async def field_bytes(db: Any, *, package_id: str, object_id: str, field_key: str,
                      record_ids: Sequence[str]) -> dict[str, tuple[str, bytes]]:
    """OI-6b-5a. As :func:`field_files`, with the type and the bytes of each file that
    this server made. The caller keeps the files small, because it gets all of them."""
    if not record_ids:
        return {}
    binds = _field_binds(package_id, object_id, field_key, record_ids)
    rows = (await db.execute(text(_FIELD_BYTES_SQL), binds)).all()
    return {str(r[0]): (str(r[1]), bytes(r[2])) for r in rows}


def _field_binds(package_id: str, object_id: str, field_key: str,
                 record_ids: Sequence[str]) -> dict[str, Any]:
    if len(record_ids) > MAX_KEYS_PER_READ:
        raise FileStoreError(f"One read takes at most {MAX_KEYS_PER_READ} records.")
    return {**_place(package_id, object_id), "key": _key(field_key),
            "rids": [_id(r, "record_id") for r in record_ids]}


async def drop_field_files(db: Any, *, package_id: str, object_id: str, record_id: str,
                           field_key: str) -> int:
    """OI-6b-5a. Delete each file that this server made for the field *field_key* of the
    record *record_id*, and answer the count. The caller holds the record lock."""
    res = await db.execute(text(_DROP_FIELD_SQL), {
        **_place(package_id, object_id), "rid": _id(record_id, "record_id"),
        "key": _key(field_key)})
    return int(res.rowcount or 0)


#: STU-MCP S3a (``ai_studio.md`` §6.9). The files of one app into a backup, with
#: each column. A staged upload has no record, and a released one is out of its
#: field, so neither goes in. A render holds its bytes in its row, so its copy
#: needs no lock. ``FOR KEY SHARE`` stops a delete of an upload until the backup
#: commits, and then :func:`held_keys` counts the key. The uploads go last and
#: in id order, because a delete of one waits for the end of the copy.
_FILE_COPY_COLUMNS = (
    "id, object_id, record_id, field_key, name, mime, size_bytes, content, created_by, "
    "created_at, app_version, source, object_key, sha256"
)
_COPY_SQL = (
    f"INSERT INTO studio_backup_files (backup_id, {_FILE_COPY_COLUMNS}) "
    f"SELECT CAST(:bid AS uuid), {_FILE_COPY_COLUMNS} FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND record_id IS NOT NULL AND released_at IS NULL "
)
_COPY_RENDERS_SQL = _COPY_SQL + "AND object_key IS NULL"
_COPY_UPLOADS_SQL = _COPY_SQL + "AND object_key IS NOT NULL ORDER BY id FOR KEY SHARE"
#: The bytes that a copy adds to Postgres: the renders. An upload adds a key.
_RENDER_BYTES_SQL = (
    "SELECT coalesce(sum(size_bytes), 0) FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND record_id IS NOT NULL AND released_at IS NULL AND content IS NOT NULL"
)


async def render_bytes(db: Any, package_id: str) -> int:
    """The bytes of the render files of the package *package_id*, for the size
    limit of a backup (STU-MCP S3a)."""
    return int((await db.execute(text(_RENDER_BYTES_SQL), {
        "pid": _id(package_id, "package_id")})).scalar_one())


async def copy_files_to_backup(db: Any, package_id: str, backup_id: str) -> int:
    """STU-MCP S3a. Copy each file that a record of the package *package_id*
    holds into the backup *backup_id*, and answer the count. The bytes of an
    upload stay in the object store. An upload that went after the snapshot of
    the caller raises 40001, and the caller runs the copy again."""
    binds = {"pid": _id(package_id, "package_id"), "bid": _id(backup_id, "backup_id")}
    renders = await db.execute(text(_COPY_RENDERS_SQL), binds)
    uploads = await db.execute(text(_COPY_UPLOADS_SQL), binds)
    return int(renders.rowcount or 0) + int(uploads.rowcount or 0)


#: STU-MCP S3b. A live file that the backup does not hold. A render makes no
#: history row, so the mark of the data does not see it.
_UNSAVED_SQL = (
    "SELECT EXISTS (SELECT 1 FROM studio_record_files f "
    f"WHERE f.organization_id = {_BOUND_ORG} AND f.package_id = CAST(:pid AS uuid) "
    "AND f.record_id IS NOT NULL AND f.released_at IS NULL AND NOT EXISTS ("
    f"SELECT 1 FROM studio_backup_files b WHERE b.organization_id = {_BOUND_ORG} "
    "AND b.backup_id = CAST(:bid AS uuid) AND b.id = f.id))"
)
_PUT_BACK_SQL = (
    "INSERT INTO studio_record_files (package_id, id, object_id, record_id, field_key, name, "
    "mime, size_bytes, content, created_by, created_at, app_version, source, object_key, sha256) "
    "SELECT CAST(:pid AS uuid), b.id, x.oid, x.rid, x.key, b.name, b.mime, b.size_bytes, "
    "b.content, b.created_by, b.created_at, b.app_version, b.source, b.object_key, b.sha256 "
    "FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS x(id uuid, oid uuid, rid uuid, key text) "
    f"JOIN studio_backup_files b ON b.organization_id = {_BOUND_ORG} "
    "AND b.backup_id = CAST(:bid AS uuid) AND b.id = x.id"
)


async def has_unsaved_files(db: Any, package_id: str, backup_id: str) -> bool:
    """STU-MCP S3b. True when a record of the package *package_id* holds a file
    that the backup *backup_id* does not. The org lock is held, so no file comes."""
    return bool((await db.execute(text(_UNSAVED_SQL), {
        "pid": _id(package_id, "package_id"), "bid": _id(backup_id, "backup_id")})).scalar_one())


async def put_back(db: Any, *, package_id: str, backup_id: str,
                   places: Sequence[Mapping[str, str]]) -> int:
    """STU-MCP S3b. Write files of the backup *backup_id* into the live table, and
    answer the count. Each of *places* holds ``id``, ``oid``, ``rid`` and ``key``: the
    file, and the table, the record and the field that hold it now. Each other
    column is the column of the backup, so a render keeps its source and version."""
    done = 0
    for start in range(0, len(places), SWEEP_LIMIT):
        done += int((await db.execute(text(_PUT_BACK_SQL), {
            "pid": _id(package_id, "package_id"), "bid": _id(backup_id, "backup_id"),
            "rows": json.dumps([dict(p) for p in places[start:start + SWEEP_LIMIT]])})).rowcount or 0)
    return done


#: STU-MCP S3c. An upload that the record let go of may still have its row.
_CLEAR_COPIES_SQL = (
    f"DELETE FROM studio_record_files f WHERE f.organization_id = {_BOUND_ORG} "
    "AND f.package_id = CAST(:pid AS uuid) AND f.id = ANY(ARRAY("
    f"SELECT b.id FROM studio_backup_files b WHERE b.organization_id = {_BOUND_ORG} "
    "AND b.backup_id = CAST(:bid AS uuid) AND b.object_id <> ALL(CAST(:stay AS uuid[]))))"
)
#: Each render keeps its number. :func:`renew_renders` gives the new one.
_PUT_COPY_BACK_SQL = (
    f"INSERT INTO studio_record_files (package_id, {_FILE_COPY_COLUMNS}) "
    "SELECT CAST(:pid AS uuid), id, object_id, record_id, field_key, name, mime, size_bytes, "
    "content, created_by, created_at, app_version, source, object_key, sha256 "
    f"FROM studio_backup_files WHERE organization_id = {_BOUND_ORG} "
    "AND backup_id = CAST(:bid AS uuid) AND object_id <> ALL(CAST(:stay AS uuid[]))"
)


async def put_copy_back(db: Any, *, package_id: str, backup_id: str, stay: Sequence[str]) -> int:
    """STU-MCP S3c. Write each file of the backup *backup_id* back at its old record
    and field, and answer the count. *stay* holds the tables whose files did not go.
    ``objects_store.put_copy_back`` runs first, because a file needs its record."""
    binds = {"pid": _id(package_id, "package_id"), "bid": _id(backup_id, "backup_id"),
             "stay": list(stay)}
    await db.execute(text(_CLEAR_COPIES_SQL), binds)
    return int((await db.execute(text(_PUT_COPY_BACK_SQL), binds)).rowcount or 0)


_RENEW_RENDERS_SQL = (
    "UPDATE studio_record_files f SET app_version = CAST(:version AS integer) "
    f"FROM studio_backup_files b WHERE b.organization_id = {_BOUND_ORG} "
    "AND b.backup_id = CAST(:bid AS uuid) AND b.object_id <> ALL(CAST(:stay AS uuid[])) "
    f"AND f.organization_id = {_BOUND_ORG} AND f.package_id = CAST(:pid AS uuid) "
    "AND f.id = b.id AND f.app_version = CAST(:was AS integer)"
)


async def renew_renders(db: Any, *, package_id: str, backup_id: str, stay: Sequence[str],
                        was: int, version: int) -> int:
    """STU-MCP S3c. Give each render that was current at the backup the number *version*,
    and answer the count. An older one keeps its number, so the app makes it again.

    ⚠️ A viewer opens a render of the live version. So the caller asks
    ``objects_store.same_reach`` first: a render of then may print a value that is
    closed now."""
    return int((await db.execute(text(_RENEW_RENDERS_SQL), {
        "pid": _id(package_id, "package_id"), "bid": _id(backup_id, "backup_id"),
        "stay": list(stay), "was": was, "version": version})).rowcount or 0)
