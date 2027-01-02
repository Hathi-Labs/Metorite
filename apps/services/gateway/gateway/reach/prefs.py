"""``user_settings.reach_prefs``: how Reach may reach one member.

Spec: ``project-docs/specs/proactive_reach.md`` §14. Migration
``920_user_settings_reach_prefs.sql``. This module is the ONE reader and the
ONE writer of the column. NDG-6 stores the key ``paused_until`` (§19.4,
``reach/pause.py``).

**Every spelling of the address.** A settings row keys on the spelling of the
session that wrote it, and the loops of Reach know only the lower case. So a
write goes to each row of the member, and a read takes any row that holds the
column. A row that another setting made later holds NULL, and it never hides
the stored value.

**A null is the default.** :func:`write` drops each key whose value is None.

Every statement runs on *db*, a session that the caller bound to the tenant. The
tenant predicate sits beside RLS, not instead of it (R5). A read that fails
raises: the caller decides which way to fail. Fence:
``tests/unit/test_reach_pause_r8.py`` (a real Postgres, two orgs).
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text

_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_READ_SQL = (
    "SELECT reach_prefs FROM user_settings "
    f"WHERE organization_id = {_BOUND_ORG} AND lower(user_id) = lower(:uid) "
    "AND reach_prefs IS NOT NULL "
    "ORDER BY (user_id = :uid) DESC, updated_at DESC NULLS LAST LIMIT 1"
)

#: Any spelling. A second row would hold the default time zone, and each reader
#: prefers the exact spelling, so the member's day would move.
_HAS_ROW_SQL = (
    f"SELECT 1 FROM user_settings WHERE organization_id = {_BOUND_ORG} "
    "AND lower(user_id) = lower(:uid) LIMIT 1"
)

#: The stored object with the patch on top. ``jsonb_strip_nulls`` drops a key
#: that the patch cleared.
_MERGED = (
    "jsonb_strip_nulls(COALESCE(CAST(:old AS jsonb), CAST('{}' AS jsonb)) "
    "|| CAST(:patch AS jsonb))"
)

_ALL_SPELLINGS_SQL = (
    f"UPDATE user_settings SET reach_prefs = {_MERGED}, "
    # The readers take the newest row, so a row of another spelling keeps its time.
    "updated_at = CASE WHEN user_id = :uid THEN now() ELSE updated_at END "
    f"WHERE organization_id = {_BOUND_ORG} AND lower(user_id) = lower(:uid)"
)


def as_object(raw: Any) -> dict[str, Any]:
    """The stored value as a dict. Any other shape reads as no preference."""
    if isinstance(raw, str | bytes):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    return dict(raw) if isinstance(raw, dict) else {}


async def read(db: Any, member: str) -> dict[str, Any]:
    """The stored preferences of *member*. No row is ``{}``."""
    return as_object((await db.execute(text(_READ_SQL), {"uid": member})).scalar())


async def write(db: Any, uid: str, patch: dict[str, Any]) -> dict[str, Any]:
    """Merge *patch* into the preferences of *uid*, the spelling of the
    session, and answer the stored object. A None in *patch* clears its key.

    The caller holds the lock of the member (``outbox.lock_member``), so two
    writes never lose a key. The feed preferences write the same rows and do not
    take that lock. So this write locks the rows in their order first, and the two
    writes never end in a deadlock (SH-12a). A member with no row, in any spelling,
    gets one with the calendar seed, as ``routes/shell/prefs._write`` does (D-PC-16)."""
    from gateway.routes.shell.prefs import _LOCK_SPELLINGS_SQL
    from gateway.routes.tasks.settings import _seed_from_work_schedule, upsert_settings_sql

    await db.execute(text(_LOCK_SPELLINGS_SQL.format(org=_BOUND_ORG)), {"uid": uid})
    params = {"uid": uid, "patch": json.dumps(patch),
              "old": json.dumps(await read(db, uid))}
    if (await db.execute(text(_HAS_ROW_SQL), {"uid": uid})).first() is None:
        seed = await _seed_from_work_schedule(db, uid)
        cols = ["reach_prefs", *seed]
        sql = upsert_settings_sql(
            cols, lambda k: _MERGED if k == "reach_prefs" else f":{k}",
            update=["reach_prefs"])
        await db.execute(text(sql), {**params, **seed})
    await db.execute(text(_ALL_SPELLINGS_SQL), params)
    return await read(db, uid)
