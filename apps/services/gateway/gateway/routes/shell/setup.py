"""``GET /shell/setup``: the state of the setup steps of the member (OB-1a).

``GET /shell/connect`` gives the rows of "Connect your work" (OB-15a, spec
§12.4), from ``gateway.connect_surfaces``. It answers 404 for an org that
``CONNECT_SURFACES_ORGS`` does not name.

Spec: ``project-docs/specs/onboarding.md`` §7.1. The route runs no SQL. The one
function ``gateway.setup_status.setup_status`` holds the registry and the
queries. The card (OB-2) and the chat (OB-5) read the same function.

The org and the member come from the session (R5, R11). The request names
neither. The route needs no feature, as ``/shell/feed/prefs`` needs none, and
each step carries its own audience. A signed agent has no setup list, so it
gets 404. The card reads it, and so does the chat tool ``home_read`` (OB-5).
Each of the two has its own flag.

Fence: ``tests/unit/test_setup_status_r8.py`` and
``tests/unit/test_setup_status_source.py``.
"""

from __future__ import annotations

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException
from gateway.connect_surfaces import connect_surfaces, surfaces_on
from gateway.routes.shell.search import router
from gateway.setup_status import setup_status


@router.get("/setup", summary="The setup steps of the member (OB-1a)")
async def get_setup(user: UserContext = Depends(get_current_user)) -> dict:
    """One item for each step that the member's role and features allow."""
    org = getattr(user, "organization_id", None)
    if getattr(user, "agent", None) is not None or not org or not user.email:
        raise HTTPException(status_code=404, detail="Not found")
    steps = await setup_status(
        str(org), user.email,
        permission=user.has_permission, feature=user.can_use_feature,
    )
    return {"steps": steps}


@router.get("/connect", summary='The rows of "Connect your work" (OB-15a)')
async def get_connect(user: UserContext = Depends(get_current_user)) -> dict:
    """One row for each surface of the member: who connects it, and its state."""
    org = getattr(user, "organization_id", None)
    if (getattr(user, "agent", None) is not None or not org or not user.email
            or not surfaces_on(org)):
        raise HTTPException(status_code=404, detail="Not found")
    return {"surfaces": await connect_surfaces(str(org), user)}
