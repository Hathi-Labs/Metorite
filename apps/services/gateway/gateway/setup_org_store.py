"""The org store of the company setup list (SH-12).

Spec: ``project-docs/specs/personalization.md`` §18.15 e. One row of
``org_settings`` under the key ``setup`` holds the snooze and the "We do not
use this" of each company item, for the whole org::

    {"items": {<item id>: {"snoozed_until", "skipped_at", "by", "at"}}}

⚠️ This is the ONE module that names that key of ``org_settings``.
``acb_common.org_settings.save_org_setting`` replaces the whole value, so it
would lose the write of a second admin. Never call it for this key.

**One statement, and no read before it.** ``ON CONFLICT DO UPDATE`` locks the
row and merges into its newest value. So two admins who write at the same time
lose nothing. An org has one row by its key, so one lock is enough, and the
order of SH-12a (``prefs._LOCK_SPELLINGS_SQL``) is not needed.

**A write changes only the fields that it names.** Each level is built with
``||``, because ``jsonb_set`` changes nothing when a parent key is absent. A
stored value that is no object counts as empty.

**Tenancy (R5).** The caller gives a session of ``tenant_session(org)``. FORCE
row level security binds it, and each statement also names the bound org.

Fence: ``tests/unit/test_setup_company.py`` and
``tests/unit/test_setup_company_r8.py``.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text

from gateway.setup_status import _BOUND_ORG

#: The key in ``org_settings``. ⚠️ The ONE place that names it.
ORG_SETUP_KEY = "setup"

_READ_SQL = (
    f"SELECT value->'items' FROM org_settings WHERE organization_id = {_BOUND_ORG} "
    "AND key = :key"
)


def _write_sql() -> str:
    """The upsert of the named fields of one item.

    The import is inside, because the package of the shell routes imports this
    module."""
    from gateway.routes.shell.prefs import _object

    item, patch = "CAST(:item AS text)", "CAST(:patch AS jsonb)"
    stored = "org_settings.value"
    items = f"{stored}->'items'"
    merged_item = f"({_object(f'{items}->{item}')}) || {patch}"
    merged_items = f"({_object(items)}) || jsonb_build_object({item}, {merged_item})"
    return (
        "INSERT INTO org_settings (organization_id, key, value, updated_by, updated_at) "
        f"VALUES ({_BOUND_ORG}, :key, "
        f"jsonb_build_object('items', jsonb_build_object({item}, {patch})), :by, now()) "
        "ON CONFLICT (organization_id, key) DO UPDATE SET "
        f"value = ({_object(stored)}) || jsonb_build_object('items', {merged_items}), "
        "updated_by = EXCLUDED.updated_by, updated_at = now() "
        f"RETURNING {items}->{item}"
    )


async def read_items(db: Any) -> dict[str, dict[str, Any]]:
    """The stored choice of each item of the bound org. A value of another shape
    reads as no choice."""
    row = (await db.execute(text(_READ_SQL), {"key": ORG_SETUP_KEY})).first()
    stored = row[0] if row is not None else None
    if not isinstance(stored, dict):
        return {}
    return {k: v for k, v in stored.items() if isinstance(v, dict)}


async def write_item(db: Any, item: str, patch: dict[str, Any], by: str) -> dict[str, Any]:
    """Merge the fields of *patch* into one item, and return the item after it."""
    row = (await db.execute(text(_write_sql()), {
        "key": ORG_SETUP_KEY, "item": item, "patch": json.dumps(patch), "by": by})).first()
    return dict(row[0]) if row is not None and isinstance(row[0], dict) else {}
