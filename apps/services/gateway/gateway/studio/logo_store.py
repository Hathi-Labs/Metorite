"""The one store of the logo of a Studio app (WS-STU STU-LOGO, task 5588).

Migration: the file that adds ``studio_package_logos`` (675, R1).

**One module names the table.** This is the one module that runs SQL on
``studio_package_logos``. It also counts the ``app_audit`` rows of the logo
generates of one member (:func:`generates_today`), for the daily cap of the
route, under the lock of that member (:func:`lock_generates`). The route
writes each row through ``record_app_audit_in``, in the same transaction.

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

__all__ = ["GENERATE_OP", "LogoRow", "LogoStoreError", "generates_today", "lock_generates", "put_logo",
           "read_logo"]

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


#: The generates of ONE member in the bound org in the last 24 h. It names the
#: org, the member, the op and the time only (PR 4187 re-review P2-1): a row of
#: a package that was deleted still counts, so a delete and a new package do not
#: start the cap again. The member test is on the lower case, as the audit
#: writer keeps the address as given.
#:
#: The op is a literal of the SQL, never a parameter, so the partial index
#: ``app_audit_logo_generates`` of migration 675 serves each plan, a generic
#: plan of a prepared statement too. Its key is ``at`` alone: the plain ladder
#: has no ``app_audit.organization_id`` (only the generated MT-1b phases add
#: it), and under FORCE RLS ``lower()`` is no index condition. So the org and
#: the member are filters on the few generate rows of the last 24 h.
GENERATE_OP = "package.logo.generate"
_GENERATES_SQL = (
    "SELECT count(*) FROM app_audit "
    f"WHERE organization_id = {_BOUND_ORG} AND kind = 'action' "
    f"AND detail->>'op' = '{GENERATE_OP}' AND lower(user_email) = :me "
    "AND at > now() - interval '24 hours'"
)

#: The lock of the generates of ONE member in the bound org (PR 4187 re-review
#: P2-2). It holds until the transaction ends, so the count and the insert of a
#: second request wait for the first to commit, and a burst over many packages
#: cannot pass the cap. The key names the bound tenant, never an argument (R5).
_LOCK_SQL = (
    "SELECT pg_advisory_xact_lock(hashtextextended('studio.logo.generate:' || "
    "coalesce(current_setting('app.tenant_id', true), '') || ':' || :me, 0))"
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


async def generates_today(db: Any, member: str) -> int:
    """How many logos *member* generated in the bound org in the last 24 h,
    counted from the ``app_audit`` rows with the op :data:`GENERATE_OP`."""
    who = (member or "").strip().lower()
    if not who:
        raise LogoStoreError("A count needs the member.")
    return int((await db.execute(text(_GENERATES_SQL), {"me": who})).scalar() or 0)


async def lock_generates(db: Any, member: str) -> None:
    """Take the lock of the generates of *member* in the bound org, until the
    transaction of *db* ends. Call it before :func:`generates_today`."""
    who = (member or "").strip().lower()
    if not who:
        raise LogoStoreError("A lock needs the member.")
    await db.execute(text(_LOCK_SQL), {"me": who})
