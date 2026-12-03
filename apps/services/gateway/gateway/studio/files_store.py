"""The one store of the files that a record of a Studio app holds (WS-STU D13b).

Spec: ``project-docs/specs/ai_studio.md`` §14 D13b. Migration: the file that
adds ``studio_record_files`` (442 at build, 523 at merge), and the file that
adds ``app_version`` (595 at merge, D13c-3). The serve route is
``routes/studio/files.py``. ``tests/unit/test_studio_record_files_r8.py`` runs
this SQL on a real Postgres.

**One module names the table.** This is the one module that runs SQL on
``studio_record_files``. Fence:
``test_studio_record_files.py::test_one_module_runs_sql_on_the_table``.

**Tenancy (R5).** Each function takes a session that the caller opened with
``tenant_session()``, so RLS binds each statement. No function takes an org.
An INSERT writes no ``organization_id``: the column DEFAULT reads the bound
tenant, and each SELECT filters on ``_BOUND_ORG`` too.

**The caller decides who may read.** The store does not authenticate and
runs no row rule. The route runs the door order first, and calls
:func:`read_file` last, with the ids that the visible record named.

:func:`put_file` has one caller: the render of D13c (``object:<name>.render``,
``routes/studio/invoke.py::_render_store``). It puts the file and sets the
``file`` field of the record in ONE SAVEPOINT, so a refused write leaves no
file row.

**The version of a file (D13c-3, slice 4771b).** A row holds ``app_version``:
the live version of the app that the render read. The render passes the
version that session B checked under the ``apps`` row lock. The serve route
gives a viewer a file only when this number is the live version, so a file of
an older version stays closed after a later publish, also when it committed
after that publish. NULL means that no version is known, and the route closes
such a file to each viewer. Each caller of :func:`put_file` names the version,
or None. An upload (FO-10, FO-67) must decide what it writes.

**The sweep of a render (D13c-3).** :func:`drop_replaced` has one caller, the
same ``_render_store``. In the same SAVEPOINT, after the write of the field,
it deletes each other row of the same record and field. So a field of a
render holds one file row, and a refused render keeps the old row. A row of
another field of the record stays. The record delete still removes each row
by cascade.

**The check of a write (D13b-2).** :func:`held_files` is the one read that
``objects_store._apply_write`` runs for the ``file`` values that an update
sets. A value must name a row of this table for the same org, package,
object, record and field. The SQL stays here, so one module still names the
table.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text

__all__ = ["ALLOWED_MIMES", "MAX_FILE_BYTES", "FileStoreError", "RecordFile", "drop_replaced",
           "held_files", "put_file", "read_file"]

#: The most bytes of one file. The CHECK ``studio_record_files_size`` holds the
#: same number, and it is ``pdf_render.MAX_DOCUMENT_PDF_BYTES``.
MAX_FILE_BYTES = 10_000_000
#: The types that the CHECK ``studio_record_files_mime`` allows.
ALLOWED_MIMES = frozenset({"application/pdf", "image/png", "image/jpeg"})
#: The most characters of the name of a file.
MAX_NAME = 255
_KEY = re.compile(r"[a-z][a-z0-9_]{0,47}", re.ASCII)

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_READ_SQL = (
    "SELECT id::text, name, mime, size_bytes, content, created_at, app_version "
    "FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND object_id = CAST(:oid AS uuid) AND record_id = CAST(:rid AS uuid) "
    "AND field_key = :key AND id = CAST(:fid AS uuid)"
)

#: D13b-2. The files of one record among the pairs ``(field_key, id)`` of one
#: write, in ONE statement. ``id = ANY`` reads the primary key. The pair test
#: binds the field key of each id.
_HELD_SQL = (
    "SELECT field_key, id::text FROM studio_record_files "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND object_id = CAST(:oid AS uuid) AND record_id = CAST(:rid AS uuid) "
    "AND id = ANY(CAST(:fids AS uuid[])) "
    "AND (field_key, id) IN (SELECT k, f FROM unnest(CAST(:keys AS text[]), "
    "CAST(:fids AS uuid[])) AS w(k, f))"
)

_INSERT_SQL = (
    "INSERT INTO studio_record_files "
    "(package_id, object_id, record_id, field_key, name, mime, size_bytes, content, "
    "created_by, app_version) "
    "VALUES (CAST(:pid AS uuid), CAST(:oid AS uuid), CAST(:rid AS uuid), :key, :name, "
    ":mime, :size, :content, :me, :version) "
    "RETURNING id::text"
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


class FileStoreError(ValueError):
    """A file that the store refuses before it reaches the database."""


@dataclass(frozen=True)
class RecordFile:
    """One file of a record, with its bytes. *app_version* is the live app
    version that the render read, or None (D13c-3)."""

    id: str
    name: str
    mime: str
    size_bytes: int
    content: bytes
    created_at: datetime
    app_version: int | None = None


def _id(raw: Any, what: str) -> str:
    try:
        return str(uuid.UUID(str(raw)))
    except (ValueError, TypeError, AttributeError):
        raise FileStoreError(f"{what} is not an id.") from None


def _key(raw: Any) -> str:
    if not isinstance(raw, str) or _KEY.fullmatch(raw) is None:
        raise FileStoreError("field_key is not a field key.")
    return raw


async def read_file(db: Any, *, package_id: str, object_id: str, record_id: str,
                    field_key: str, file_id: str) -> RecordFile | None:
    """The file *file_id* that the field *field_key* of the record *record_id*
    holds, or None. The ids of the package, the object and the record all
    bind, so a file of another record never answers. A bad id raises
    :class:`FileStoreError` before a statement runs."""
    row = (await db.execute(text(_READ_SQL), {
        "pid": _id(package_id, "package_id"), "oid": _id(object_id, "object_id"),
        "rid": _id(record_id, "record_id"), "key": _key(field_key),
        "fid": _id(file_id, "file_id")})).first()
    if row is None:
        return None
    return RecordFile(id=str(row[0]), name=str(row[1]), mime=str(row[2]),
                      size_bytes=int(row[3]), content=bytes(row[4]), created_at=row[5],
                      app_version=None if row[6] is None else int(row[6]))


async def held_files(db: Any, *, package_id: str, object_id: str, record_id: str,
                     wanted: Sequence[tuple[str, str]]) -> set[tuple[str, str]]:
    """D13b-2. Each pair ``(field_key, file_id)`` of *wanted* that names a file
    of the field *field_key* of the record *record_id*, in the package
    *package_id* and the bound org. One statement reads all the pairs of one
    write. A pair of another org, package, object, record or field is not in
    the answer, and neither is an id that names no row. No pair runs no
    statement. A bad id raises :class:`FileStoreError` before a statement."""
    if not wanted:
        return set()
    keys = [_key(k) for k, _ in wanted]
    fids = [_id(f, "file_id") for _, f in wanted]
    rows = (await db.execute(text(_HELD_SQL), {
        "pid": _id(package_id, "package_id"), "oid": _id(object_id, "object_id"),
        "rid": _id(record_id, "record_id"), "keys": keys, "fids": fids})).all()
    return {(str(r[0]), str(r[1])) for r in rows}


async def put_file(db: Any, member: str, *, package_id: str, object_id: str,
                   record_id: str, field_key: str, name: str, mime: str,
                   content: bytes, app_version: int | None) -> str:
    """Write one file and answer its id. D13c is the first caller.

    *app_version* is the live app version that the caller read, or None. A
    viewer reads the file only at that version, and never when it is None
    (D13c-3). The argument has no default, so each caller decides.

    The record must exist in the bound org: the composite foreign key refuses
    any other. The caps repeat the CHECKs, so a refusal here is a sentence and
    never a database error."""
    who = (member or "").strip().lower()
    if not who:
        raise FileStoreError("A file needs the member who makes it.")
    if mime not in ALLOWED_MIMES:
        raise FileStoreError("A file is a PDF, a PNG or a JPEG.")
    if not isinstance(content, bytes | bytearray | memoryview):
        raise FileStoreError("The content of a file is bytes.")
    data = bytes(content)
    if len(data) > MAX_FILE_BYTES:
        raise FileStoreError(f"A file holds at most {MAX_FILE_BYTES} bytes.")
    if not isinstance(name, str) or not 1 <= len(name) <= MAX_NAME:
        raise FileStoreError(f"The name of a file holds 1 to {MAX_NAME} characters.")
    if app_version is not None and (
            isinstance(app_version, bool) or not isinstance(app_version, int) or app_version < 1):
        raise FileStoreError("The app version of a file is a number of 1 or more.")
    row = (await db.execute(text(_INSERT_SQL), {
        "pid": _id(package_id, "package_id"), "oid": _id(object_id, "object_id"),
        "rid": _id(record_id, "record_id"), "key": _key(field_key), "name": name,
        "mime": mime, "size": len(data), "content": data, "me": who,
        "version": app_version})).first()
    return str(row[0])


async def drop_replaced(db: Any, *, package_id: str, object_id: str, record_id: str,
                        field_key: str, keep_id: str) -> int:
    """D13c-3. Delete each file of the field *field_key* of the record
    *record_id* but the file *keep_id*, and answer the count.

    The caller holds the record lock and runs this in the SAVEPOINT of the
    write that set the field to *keep_id*. A file of another field, record,
    object, package or org stays. A bad id raises :class:`FileStoreError`
    before a statement runs."""
    res = await db.execute(text(_DROP_SQL), {
        "pid": _id(package_id, "package_id"), "oid": _id(object_id, "object_id"),
        "rid": _id(record_id, "record_id"), "key": _key(field_key),
        "keep": _id(keep_id, "file_id")})
    return int(res.rowcount or 0)
