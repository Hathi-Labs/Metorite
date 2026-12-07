"""``GET /studio/screen/me`` — who views a custom screen (STU-CF-R3 A1, task 5549).

Spec: ``project-docs/specs/ai_studio.md`` §14 Group R3, row R3-A1. The route
registers on the one Studio router of ``routes/studio/actions.py``, so the gate
of J1 (``feature:studio``) runs first. The Control Plane proxy
``/api/studio/[[...path]]`` forwards it. The parent page of a screen frame
reads it for ``cc.me()``, and its 404 is the one sign that the screen SDK is off
for the org. The frame never calls it: the frame has no network.

The checks come in this order:

1. ``flags.studio_allowed`` for the org of the session, else 404.
2. ``flags.screen_sdk_allowed`` (``STUDIO_SCREEN_SDK_ORGS``), else 404.
3. A member caller: an email with ``@``, no outside agent and no agent role,
   else 404. A screen has no other viewer.
4. One ``tenant_session()`` reads the display name of the member and the name
   of the bound org.

**Identity (R5).** The member is ``user.email`` of the session, and the org is
the bound session. No value comes from the path, the query or a body. The answer
holds ``name``, ``email``, ``role`` and ``org_name``, and NEVER an org id, a
tenant id or a user id. A read writes no audit row.
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException
from gateway.db import tenant_session as _tenant_session
from gateway.routes.studio import flags
from gateway.routes.studio.actions import NOT_FOUND, router
from sqlalchemy import text

__all__ = ["ME_KEYS", "screen_me"]

#: The keys of the answer, and no other. A test holds that none names an id.
ME_KEYS: tuple[str, ...] = ("name", "email", "role", "org_name")

_NAME_SQL = "SELECT display_name FROM app_user WHERE lower(email) = lower(:me) LIMIT 1"
_ORG_SQL = "SELECT display_name FROM organization WHERE id = CAST(:o AS uuid)"


def _member(user: UserContext) -> bool:
    """True for a member of the org: an email with ``@``, no outside agent, and
    not the agent role."""
    email = getattr(user, "email", None)
    return (isinstance(email, str) and "@" in email and getattr(user, "agent", None) is None
            and not getattr(user, "is_agent", False))


@router.get("/screen/me")
async def screen_me(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The viewer of a screen: ``{name, email, role, org_name}``. See the module
    docstring for the order of the checks."""
    org = getattr(user, "organization_id", None)
    if not flags.studio_allowed(org) or not flags.screen_sdk_allowed(org):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not _member(user):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    email = str(user.email)
    async with _tenant_session() as db:
        name = (await db.execute(text(_NAME_SQL), {"me": email})).scalar()
        org_name = (await db.execute(text(_ORG_SQL), {"o": str(org)})).scalar()
    role = getattr(getattr(user, "role", None), "value", None)
    return {
        "name": str(name) if name else email,
        "email": email,
        "role": str(role) if role else None,
        "org_name": str(org_name) if org_name else None,
    }
