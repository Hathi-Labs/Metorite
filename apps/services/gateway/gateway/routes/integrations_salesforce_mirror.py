"""The three routes of the Salesforce mirror (WS-MIR MIR-1b, ``crm_connectors.md`` §4.8).

    POST   /integrations/api/salesforce/mirror/sync   start a run in the background
    GET    /integrations/api/salesforce/mirror        the state of the mirror
    DELETE /integrations/api/salesforce/mirror        delete the copy of the org

**Dark.** Each route answers 404 unless ``API_CONNECTIONS_ORGS`` and
``SALESFORCE_MIRROR_ORGS`` both hold the org of the session. The two flags run
before the feature gate, so a dark route is a 404 for every caller.

**Who.** Each route needs ``integrations:manage``. The tenant is
``UserContext.organization_id``, never request input (R5, R11). No route takes
a body.

**What each answers.** The start answers 202, 409 ``no_connection`` when the
org has no connected Salesforce connection, 409 ``run_active`` while a run of
the org holds the lock, and 429 ``too_many_runs`` when this gateway process
runs :data:`salesforce_mirror.MAX_RUNS` runs already. The delete answers 409
``run_active`` while a run holds the lock, and it names what went from each
table. The start and the delete each write one audit line.

The route names no door of the mirror. ``gateway/crm_sync/salesforce_mirror.py``
holds the runner, the claim and the delete.
"""

from __future__ import annotations

from typing import Annotated, Any

from acb_auth import UserContext, get_current_user, require_feature_router, require_permission
from fastapi import APIRouter, Depends, HTTPException
from gateway.crm_sync import salesforce_mirror
from gateway.routes.integrations_api_connect import (
    MANAGE_PERMISSION,
    SALESFORCE_PROVIDER,
    require_api_connections,
)

SYNC_ROUTE = "/api/salesforce/mirror/sync"
STATE_ROUTE = "/api/salesforce/mirror"


async def require_salesforce_mirror(
    user: Annotated[UserContext, Depends(get_current_user)],
) -> None:
    """404 unless ``SALESFORCE_MIRROR_ORGS`` holds the org of the session."""
    if not salesforce_mirror.mirror_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


router = APIRouter(
    prefix="/integrations", tags=["integrations"],
    # ⚠️ The ORDER is load-bearing: both flags run first, so a dark route is
    # a 404 for every caller, also one that the feature gate would refuse.
    dependencies=[
        Depends(require_api_connections),
        Depends(require_salesforce_mirror),
        require_feature_router("integrations"),
    ],
)


def _organization(user: UserContext) -> str:
    if not user.organization_id:
        raise HTTPException(status_code=403, detail="Forbidden: you are in no organization.")
    return str(user.organization_id)


def _audit(user: UserContext, org: str, action: str, **payload: Any) -> None:
    from gateway.routes.integrations import audit_integration

    audit_integration(user, org, SALESFORCE_PROVIDER, action=action, **payload)


@router.post(SYNC_ROUTE, status_code=202, dependencies=[require_permission(MANAGE_PERMISSION)])
async def start_sync(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Start a run of the mirror in the background."""
    org = _organization(user)
    try:
        await salesforce_mirror.start(org)
    except salesforce_mirror.TooManyRuns:
        raise HTTPException(status_code=429, detail="too_many_runs") from None
    except salesforce_mirror.NoConnection:
        raise HTTPException(status_code=409, detail="no_connection") from None
    except salesforce_mirror.RunActive:
        raise HTTPException(status_code=409, detail="run_active") from None
    _audit(user, org, "integration.salesforce_mirror.sync")
    return {"started": True}


@router.get(STATE_ROUTE, dependencies=[require_permission(MANAGE_PERMISSION)])
async def mirror_state(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The run, each object with its count and cursor, each skip with its
    code, and the budget. No record value."""
    return await salesforce_mirror.state(_organization(user))


@router.delete(STATE_ROUTE, dependencies=[require_permission(MANAGE_PERMISSION)])
async def delete_mirror(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Delete every mirrored Salesforce row, field and cursor of the org."""
    org = _organization(user)
    try:
        removed = await salesforce_mirror.delete_copy(org)
    except salesforce_mirror.RunActive:
        raise HTTPException(status_code=409, detail="run_active") from None
    _audit(user, org, "integration.salesforce_mirror.deleted", removed=removed)
    return {"removed": removed}


__all__ = ["require_salesforce_mirror", "router"]
