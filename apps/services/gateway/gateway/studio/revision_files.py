"""The files of a draft revision, with each file text stored one time (WS-STU STU-CAP-3).

Spec: ``project-docs/specs/ai_studio_rows/STU-CAP-3.md`` (task 7361). Migration: the file
that creates ``studio_draft_blobs`` (`*_studio_draft_blobs.sql`). ``packages_store`` is the one caller.
``tests/unit/test_studio_draft_blobs_r8.py`` runs this SQL on a real Postgres.

**A reference row.** ``studio_draft_revisions.files_map`` holds each path with the SHA-256
of its text. ``studio_draft_blobs`` holds each text one time for each app. ``files`` holds
:data:`MARKER`, and ``files_sha256`` stays the hash of the REAL files. So the history list,
``_holds`` and a publish read the same hash as on a full row.

⚠️ **The marker protects old code (R6).** Old code reads ``files`` only, and
``check_file_paths`` refuses the path of the marker. So an undo in old code stops and
writes nothing. Never make that path legal. Never store NULL or ``{}`` there: old code
would then clear the draft, or report a success that is not true.

⚠️ **The read proves the files.** No foreign key goes from a map to a text. So
:func:`read` builds the files and compares the hash with ``files_sha256``. A missing text
or a wrong hash raises :class:`RevisionFilesDamaged`. It never gives a part of the files.

**The lock.** The caller of :func:`keep` holds the package row ``FOR UPDATE``, as for each
revision. A delete of a text needs the same lock (slice B).

**Tenancy (R5).** The session is the ``tenant_session`` of the caller. Each statement
filters on the bound org, and no function takes an org.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Mapping
from typing import Any

from acb_common import get_logger
from acb_skills.studio_checks import PackageStoreError, files_text
from sqlalchemy import text

_log = get_logger("gateway.studio.revision_files")

#: What ``files`` of a reference row holds. The CHECK of the migration holds the same value.
MARKER = {"#stored-apart": "1"}
MARKER_JSON = json.dumps(MARKER)

#: The one refusal. The member reads it, so it names no id, no path and no hash.
DAMAGED_TEXT = (
    "Studio cannot read the saved files of this app at that point in its history, because a "
    "part of them is missing. Nothing was written, and your draft did not change. Choose "
    "another point in the history, or tell the support team.")

#: The diff of a save whose earlier revision is damaged. The save itself passes.
NO_FILE_DIFF_TEXT = (
    "The files of revision {seq} cannot be read, so this diff does not list the files that "
    "changed. This revision holds all its files.")

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_HELD_SQL = (
    f"SELECT sha256 FROM studio_draft_blobs WHERE organization_id = {_BOUND_ORG} "
    "AND app_id = CAST(:id AS uuid) AND sha256 = ANY(CAST(:shas AS text[]))"
)

_KEEP_SQL = (
    "INSERT INTO studio_draft_blobs (app_id, sha256, body) "
    "SELECT CAST(:id AS uuid), t.sha256, t.body "
    "FROM unnest(CAST(:shas AS text[]), CAST(:bodies AS text[])) AS t(sha256, body) "
    "ON CONFLICT DO NOTHING"
)

_READ_SQL = (
    f"SELECT sha256, body FROM studio_draft_blobs WHERE organization_id = {_BOUND_ORG} "
    "AND app_id = CAST(:id AS uuid) AND sha256 = ANY(CAST(:shas AS text[]))"
)


class RevisionFilesDamaged(PackageStoreError):
    """The stored files of a revision are not whole. Nothing was written."""

    def __init__(self) -> None:
        super().__init__(DAMAGED_TEXT)


def _sha(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _hashes(files: Mapping[str, str]) -> tuple[dict[str, str], str]:
    """The map of path to hash, and the hash of the whole files."""
    return {path: _sha(body) for path, body in files.items()}, _sha(files_text(files))


async def keep(db: Any, package_id: str, files: Mapping[str, str],
               files_sha256: str) -> dict[str, str] | None:
    """Store each text of *files* that the app does not hold yet, and give the map.

    It asks which texts the app holds, and sends only the others. So a save never depends
    on the map of an older revision, and a text that went away comes back.

    None when *files_sha256* is not the hash of *files*. A reference row with such a hash
    could never be read, so the caller then writes a full row, as before."""
    file_map, whole = await asyncio.to_thread(_hashes, files)
    if whole != files_sha256:
        _log.warning("studio.revision_hash_differs", package_id=package_id)
        return None
    texts = {sha: files[path] for path, sha in file_map.items()}
    held = {str(r[0]) for r in (await db.execute(
        text(_HELD_SQL), {"id": package_id, "shas": list(texts)})).all()}
    new = [sha for sha in texts if sha not in held]
    if new:
        await db.execute(text(_KEEP_SQL), {
            "id": package_id, "shas": new, "bodies": [texts[sha] for sha in new]})
    return file_map


async def read(db: Any, package_id: str, file_map: Mapping[str, Any],
               files_sha256: str | None) -> dict[str, str]:
    """The whole files of a reference row, proved by *files_sha256*. Any gap raises."""
    if not file_map:  # an app with no files has no map
        raise damaged(package_id, "map_missing")
    shas = sorted({str(sha) for sha in file_map.values()})
    rows = (await db.execute(text(_READ_SQL), {"id": package_id, "shas": shas})).all()
    bodies = {str(r[0]): str(r[1]) for r in rows}
    if len(bodies) != len(shas):
        raise damaged(package_id, "text_missing")
    files = {str(path): bodies[str(sha)] for path, sha in file_map.items()}
    if await asyncio.to_thread(lambda: _sha(files_text(files))) != files_sha256:
        raise damaged(package_id, "hash_differs")
    return files


def damaged(package_id: str, why: str) -> RevisionFilesDamaged:
    """Log *why* for the support team, and give the refusal for the member."""
    _log.error("studio.revision_files_damaged", package_id=package_id, why=why)
    return RevisionFilesDamaged()
