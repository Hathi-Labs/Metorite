"""The one store of the graphics of a Studio app (WS-STU STU-ART, task 6523).

Migration: the file that adds ``studio_app_assets`` (805, R1).

**One module names the table.** This is the one module that runs SQL on
``studio_app_assets``.

A row is one picture, by the SHA-256 of its bytes, and it is never updated.
The names live in the manifest key ``assets``, so each version keeps its own
map. :func:`prune` deletes only the pictures that neither the draft, nor a
version, nor one of the newest :data:`KEPT_REVISIONS` draft revisions names.

**Tenancy (R5).** Each function takes a session that the caller opened with
``tenant_session()``, so RLS binds each statement. No function takes an org.
The INSERT writes no ``organization_id``: the column DEFAULT reads the bound
tenant, and each other statement filters on ``_BOUND_ORG`` too.

**The caller decides who may read and write.** The store does not
authenticate. The route runs the owner check or the reach check first.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text

__all__ = ["MAX_IMAGES_PER_PACKAGE", "AssetRow", "AssetStoreError", "count_assets", "kinds_of",
           "prune", "put_asset", "read_asset"]

#: The most stored pictures of one package.
MAX_IMAGES_PER_PACKAGE = 120
SOURCES = frozenset({"generated", "uploaded"})

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_INSERT_SQL = (
    "INSERT INTO studio_app_assets "
    "(package_id, stamp, kind, data, width, height, source, created_by) "
    "VALUES (CAST(:pid AS uuid), :stamp, :kind, :data, :width, :height, :source, :me) "
    "ON CONFLICT (package_id, stamp) DO NOTHING"
)

_READ_SQL = (
    "SELECT kind, mime, data FROM studio_app_assets "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) AND stamp = :stamp"
)

_KINDS_SQL = (
    "SELECT stamp, kind FROM studio_app_assets "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid) "
    "AND stamp = ANY(CAST(:stamps AS text[]))"
)

_COUNT_SQL = (
    "SELECT count(*) FROM studio_app_assets "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid)"
)

#: The newest draft revisions whose pictures the prune keeps.
KEPT_REVISIONS = 10

#: Delete the pictures that no kept manifest names: the draft, each version and the
#: newest revisions. A manifest with no ``assets`` object names none.
_PRUNE_SQL = (
    "WITH named AS ("
    " SELECT a.value->>'stamp' AS stamp FROM ("
    f"  SELECT manifest FROM apps WHERE organization_id = {_BOUND_ORG} AND id = CAST(:pid AS uuid)"
    "  UNION ALL SELECT manifest FROM app_versions WHERE app_id = CAST(:pid AS uuid)"
    # Only the newest revisions: the store never deletes one, so all of them would
    # keep each picture for ever and the cap would be a dead end.
    "  UNION ALL (SELECT manifest FROM studio_draft_revisions WHERE app_id = CAST(:pid AS uuid)"
    f"   ORDER BY seq DESC LIMIT {KEPT_REVISIONS})"
    " ) m CROSS JOIN LATERAL jsonb_each(CASE WHEN jsonb_typeof(m.manifest->'assets') = 'object'"
    "  THEN m.manifest->'assets' ELSE '{}'::jsonb END) a"
    ") DELETE FROM studio_app_assets s "
    f"WHERE s.organization_id = {_BOUND_ORG} AND s.package_id = CAST(:pid AS uuid) "
    "AND NOT EXISTS (SELECT 1 FROM named n WHERE n.stamp = s.stamp)"
)


class AssetStoreError(ValueError):
    """A picture that the store refuses before it reaches the database."""


@dataclass(frozen=True)
class AssetRow:
    kind: str
    mime: str
    data: bytes


def _id(raw: Any) -> str:
    try:
        return str(uuid.UUID(str(raw)))
    except (ValueError, TypeError, AttributeError):
        raise AssetStoreError("package_id is not an id.") from None


async def put_asset(db: Any, member: str, *, package_id: str, stamp: str, kind: str,
                    data: bytes, width: int, height: int, source: str) -> None:
    """Keep the picture. A picture with the same bytes is kept once."""
    who = (member or "").strip().lower()
    if not who:
        raise AssetStoreError("A picture needs the member who makes it.")
    if source not in SOURCES:
        raise AssetStoreError("The source of a picture is generated or uploaded.")
    await db.execute(text(_INSERT_SQL), {
        "pid": _id(package_id), "stamp": stamp, "kind": kind, "data": data,
        "width": width, "height": height, "source": source, "me": who})


async def read_asset(db: Any, *, package_id: str, stamp: str) -> AssetRow | None:
    """The picture *stamp* of the package, or None."""
    row = (await db.execute(text(_READ_SQL), {"pid": _id(package_id), "stamp": stamp})).first()
    if row is None:
        return None
    return AssetRow(kind=str(row[0]), mime=str(row[1]), data=bytes(row[2]))


async def kinds_of(db: Any, *, package_id: str, stamps: list[str]) -> dict[str, str]:
    """The kind of each stamp of *stamps* that the package holds."""
    if not stamps:
        return {}
    rows = (await db.execute(text(_KINDS_SQL), {
        "pid": _id(package_id), "stamps": list(stamps)})).all()
    return {str(r[0]): str(r[1]) for r in rows}


async def count_assets(db: Any, *, package_id: str) -> int:
    return int((await db.execute(text(_COUNT_SQL), {"pid": _id(package_id)})).scalar() or 0)


async def prune(db: Any, *, package_id: str) -> int:
    """Delete the pictures that neither the draft, nor a version, nor one of the
    newest :data:`KEPT_REVISIONS` revisions names."""
    done = await db.execute(text(_PRUNE_SQL), {"pid": _id(package_id)})
    return int(getattr(done, "rowcount", 0) or 0)
