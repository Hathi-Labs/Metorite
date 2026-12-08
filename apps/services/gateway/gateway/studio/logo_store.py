"""The one store of the logo of a Studio app (WS-STU STU-LOGO, task 5588).

Migration: the file that adds ``studio_package_logos`` (652 at build, R1).

**One module names the table.** This is the one module that runs SQL on
``studio_package_logos``.

**Tenancy (R5).** Each function takes a session that the caller opened with
``tenant_session()``, so RLS binds each statement. No function takes an org.
The INSERT writes no ``organization_id``: the column DEFAULT reads the bound
tenant, and each SELECT filters on ``_BOUND_ORG`` too.

**The caller decides who may read and write.** The store does not
authenticate. The route runs the owner check (``packages_store.get_package``)
or the reach check (``reach.reach_package``) first.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text

__all__ = ["LogoRow", "LogoStoreError", "put_logo", "read_logo"]

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"
SOURCES = frozenset({"generated", "uploaded"})

_UPSERT_SQL = (
    "INSERT INTO studio_package_logos "
    "(package_id, stamp, png_256, png_64, source, created_by) "
    "VALUES (CAST(:pid AS uuid), :stamp, :big, :small, :source, :me) "
    "ON CONFLICT (package_id) DO UPDATE SET stamp = EXCLUDED.stamp, "
    "png_256 = EXCLUDED.png_256, png_64 = EXCLUDED.png_64, "
    "source = EXCLUDED.source, created_by = EXCLUDED.created_by, updated_at = now()"
)

_READ_SQL = (
    "SELECT stamp, png_256, png_64, source FROM studio_package_logos "
    f"WHERE organization_id = {_BOUND_ORG} AND package_id = CAST(:pid AS uuid)"
)


class LogoStoreError(ValueError):
    """A logo that the store refuses before it reaches the database."""


@dataclass(frozen=True)
class LogoRow:
    stamp: str
    png_256: bytes
    png_64: bytes
    source: str


def _id(raw: Any) -> str:
    try:
        return str(uuid.UUID(str(raw)))
    except (ValueError, TypeError, AttributeError):
        raise LogoStoreError("package_id is not an id.") from None


async def put_logo(db: Any, member: str, *, package_id: str, stamp: str, png_256: bytes,
                   png_64: bytes, source: str) -> None:
    """Write the logo of the package, and replace the old one. The package
    must exist in the bound org: the composite foreign key refuses any other."""
    who = (member or "").strip().lower()
    if not who:
        raise LogoStoreError("A logo needs the member who makes it.")
    if source not in SOURCES:
        raise LogoStoreError("The source of a logo is generated or uploaded.")
    await db.execute(text(_UPSERT_SQL), {
        "pid": _id(package_id), "stamp": stamp, "big": png_256, "small": png_64,
        "source": source, "me": who})


async def read_logo(db: Any, *, package_id: str) -> LogoRow | None:
    """The logo of the package, or None."""
    row = (await db.execute(text(_READ_SQL), {"pid": _id(package_id)})).first()
    if row is None:
        return None
    return LogoRow(stamp=str(row[0]), png_256=bytes(row[1]), png_64=bytes(row[2]),
                   source=str(row[3]))
