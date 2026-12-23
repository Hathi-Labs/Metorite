"""Projects — which projects the sidebar draws (WS-64 PJM-3, D-OP-18 rule 9).

``GET /projects/tree`` gives each project that the caller can see, and it says
which of them the caller is in. The sidebar draws those. This module holds:

* :func:`tree_facts`: ``my_role`` and ``open_to_all`` of each node. Browse
  projects lists the open projects with no role.
* :func:`stored_scope` and ``PUT /projects/my/scope``: "My projects" or "All
  projects", for a holder of ``data:org:read``. The setting is stored for each
  person in ``user_settings.projects_scope``, so it holds on a second device.

⚠️ **A view filter, and no permission.** No read of this module narrows or
widens what a route answers. The one visibility rule is ``core``, and the one
write rule is ``authority.py``.

Everything is dark behind ``PROJECT_MEMBERS_ORGS`` (``authority.members_on``).
Fence: ``tests/unit/test_project_scope_r8.py`` (R8).
"""

from __future__ import annotations

from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException
from gateway.routes.projects.authority import members_on, open_projects
from gateway.routes.projects.core import ORG_READ, router
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

_SCOPE_SQL = (
    "SELECT projects_scope FROM user_settings"
    " WHERE organization_id = CAST(:org AS uuid) AND lower(user_id) = lower(:uid)"
    " ORDER BY (user_id = :uid) DESC, updated_at DESC LIMIT 1"
)


def may_see_all(user: Any) -> bool:
    """Does the caller see each project of the company? Only then "All
    projects" shows more than Browse projects does, so only they get it."""
    return bool(user.has_permission(ORG_READ)) and getattr(user, "agent", None) is None


async def stored_scope(db: Any, user: Any) -> str:
    """``mine`` or ``all``. No row, and a NULL, read as ``mine``."""
    value = (await db.execute(text(_SCOPE_SQL), {
        "org": str(user.organization_id), "uid": str(user.email or ""),
    })).scalar()
    return "all" if value == "all" else "mine"


async def tree_facts(
    db: Any, user: Any, reach: Any, nodes: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Write ``my_role`` and ``open_to_all`` on each team node, and return the
    keys of the answer. (Rule 9.) The caller asks :func:`members_on` first."""
    opened = await open_projects(db, user)
    for pid, node in nodes.items():
        node["my_role"] = (
            "admin" if pid in reach.admin else "member" if pid in reach.member else None
        )
        node["open_to_all"] = pid in opened
    facts: dict[str, Any] = {"members_on": True}
    if may_see_all(user):
        facts["scope"] = await stored_scope(db, user)
    return facts


class ScopeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["mine", "all"]


@router.put("/my/scope")
async def put_my_scope(
    payload: ScopeIn, user: UserContext = Depends(get_current_user),
) -> dict[str, str]:
    """Save "My projects" or "All projects" for the caller.

    404 while the organization has no project members, as an absent route. A
    person who does not see each project has no such switch, so 403.
    """
    from gateway.routes.tasks.core import _uid
    from gateway.routes.tasks.settings import write_member_settings

    if not members_on(user):
        raise HTTPException(status_code=404, detail="Not Found")
    if not may_see_all(user):
        raise HTTPException(
            status_code=403,
            detail="Only a person who can see every project has this choice.",
        )
    await write_member_settings(_uid(user), {"projects_scope": payload.scope})
    return {"scope": payload.scope}

