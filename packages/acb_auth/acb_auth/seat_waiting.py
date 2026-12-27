"""Who waits for a seat: the flag, and the ONE store of ``seat_waiting``.

Spec: ``project-docs/specs/signin_and_joining.md`` §3.2 and §4.5 (SGN-7, task
6620). At the seat limit no session starts. The person reads one card on the
sign-in page, and each admin reads who waits.

🔴 The answer ``seat-waiting`` tells the person that the admin can see them. So
:func:`record_waiting` runs BEFORE the answer, and a write that failed is an
outage and never the card.

The org is always the org of the tenant row that the landing read, or the org
of the session of an admin. It never comes from request input (R5). The table
holds no address, and no Console word. It grants nothing (D19.3).

⚠️ Dark behind ``SEAT_WAITING_ORGS``. It acts on the landing path only, so it
does nothing alone. Turn it on with ``SIGNIN_LANDING_ENABLED``, or before it. With the flag off for an org, no
statement of this module runs for it.

Fences: ``tests/unit/test_seat_waiting_r8.py`` (R8),
``tests/unit/test_signin_landing_structure.py`` (one module writes the table).
"""
from __future__ import annotations

from typing import Any

from acb_common import get_logger, get_settings
from acb_common.db import tenant_session

__all__ = [
    "clear_waiting",
    "drop_waiting",
    "people_waiting",
    "record_waiting",
    "seat_waiting_allowed",
]

_log = get_logger("acb_auth.seat_waiting")


def seat_waiting_allowed(organization_id: str | None) -> bool:
    """True when ``SEAT_WAITING_ORGS`` holds the org, or holds ``*``.

    The one reader of the flag. The key is the id of the TENANT org, never a
    slug and never an alias. It reads ``get_settings()`` on each call, so a
    flag reload applies a change. A fault reads as off. Default empty, so OFF.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        raw = str(getattr(get_settings(), "seat_waiting_orgs", "") or "")
    except Exception:
        return False
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


#: The first refusal sets ``waiting_since``, and a later one keeps it. The
#: SELECT binds the row to a member who may still get in: a person whom an
#: admin suspended a moment ago does not wait for a seat.
_RECORD_SQL = """
    INSERT INTO seat_waiting (organization_id, user_id)
    SELECT organization_id, id
      FROM app_user
     WHERE lower(email) = lower(:email)
       AND organization_id = CAST(:org AS uuid)
       AND status IN ('active', 'invited')
    ON CONFLICT (organization_id, user_id)
    DO UPDATE SET last_seen_at = now()
    RETURNING user_id
"""

_CLEAR_SQL = """
    DELETE FROM seat_waiting
     WHERE organization_id = CAST(:org AS uuid)
       AND user_id IN (SELECT id FROM app_user
                        WHERE lower(email) = lower(:email)
                          AND organization_id = CAST(:org AS uuid))
"""

_DROP_SQL = """
    DELETE FROM seat_waiting
     WHERE organization_id = CAST(:org AS uuid)
       AND user_id = CAST(:uid AS uuid)
"""

#: The join keeps a missed clear out of the count: a paused or a removed person
#: never shows as a person who waits.
_WAITING_SQL = """
    SELECT u.email, w.waiting_since
      FROM seat_waiting w
      JOIN app_user u
        ON u.id = w.user_id
       AND u.organization_id = w.organization_id
     WHERE w.organization_id = CAST(:org AS uuid)
       AND u.status IN ('active', 'invited')
     ORDER BY w.waiting_since, u.email
"""


async def record_waiting(*, email: str, org_id: str) -> bool:
    """Write that this member of *org_id* waits. True only when a row is there.

    No tenant is bound at a sign-in, so it opens the session of the org of the
    person row, as ``access.promote_invited_member`` does. It never raises.
    """
    try:
        from sqlalchemy import text

        async with tenant_session(org_id) as session:
            row = (
                await session.execute(text(_RECORD_SQL), {"email": email, "org": org_id})
            ).first()
    except Exception as exc:
        _log.error("seat_waiting.write_failed", org=org_id, error=str(exc)[:200])
        return False
    if row is None:
        _log.error("seat_waiting.no_member_row", org=org_id)
        return False
    return True


async def clear_waiting(*, email: str, org_id: str) -> None:
    """The person got in, so they wait no more. Best effort, and never raises.

    A clear that failed leaves a row that the next sign-in clears. It never
    refuses a person whom the Console admitted.
    """
    try:
        from sqlalchemy import text

        async with tenant_session(org_id) as session:
            await session.execute(text(_CLEAR_SQL), {"email": email, "org": org_id})
    except Exception as exc:
        _log.warning("seat_waiting.clear_failed", org=org_id, error=str(exc)[:200])


async def drop_waiting(db: Any, *, org_id: str, user_id: str) -> None:
    """An admin suspended or removed the member, so they wait no more.

    It runs in the transaction of the status write, on the caller's session.
    With the flag off for the org it runs no statement.
    """
    if not seat_waiting_allowed(org_id):
        return
    from sqlalchemy import text

    await db.execute(text(_DROP_SQL), {"org": org_id, "uid": user_id})


async def people_waiting(db: Any, *, org_id: str) -> list[dict[str, Any]]:
    """Each member of *org_id* who waits, the longest wait first.

    ``db`` is the tenant session of an admin of the org. With the flag off for
    the org the list is empty, and no statement runs.
    """
    if not seat_waiting_allowed(org_id):
        return []
    from sqlalchemy import text

    rows = (await db.execute(text(_WAITING_SQL), {"org": org_id})).mappings().all()
    return [dict(r) for r in rows]
