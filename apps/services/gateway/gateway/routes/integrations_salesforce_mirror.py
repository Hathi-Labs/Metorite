"""The routes of the Salesforce mirror (WS-MIR MIR-1b and MIR-2b, ``crm_connectors.md`` §4.8).

    POST   /integrations/api/salesforce/mirror/sync     start a run in the background
    GET    /integrations/api/salesforce/mirror          the state of the mirror
    DELETE /integrations/api/salesforce/mirror          delete the copy of the org
    PUT    /integrations/api/salesforce/mirror/include  choose the objects (MIR-2b)

**Dark.** Each route answers 404 unless ``API_CONNECTIONS_ORGS`` and
``SALESFORCE_MIRROR_ORGS`` both hold the org of the session. The two flags run
before the feature gate, so a dark route is a 404 for every caller.

**Who.** Each route needs ``integrations:manage``. The tenant is
``UserContext.organization_id``, never request input (R5, R11). Only the
include route takes a body, and it reads the body by hand AFTER the flags, so
a dark route is a 404 also for a bad body.

**What each answers.** The start answers 202, 409 ``no_connection`` when the
org has no connected Salesforce connection, 409 ``run_active`` while a run of
the org holds the lock, and 429 ``too_many_runs`` when this gateway process
runs :data:`salesforce_mirror.MAX_RUNS` runs already. The delete answers 409
``run_active`` while a run holds the lock, and it names what went from each
table. The include route answers 422 ``bad_body``, ``bad_name``,
``too_many`` or ``unknown_object``, and 409 ``run_first`` when no run found
the objects yet. No 422 names a value. It makes no Salesforce call. The
start, the delete and the include route each write one audit line.

The route names no door of the mirror. ``gateway/crm_sync/salesforce_mirror.py``
holds the runner, the claim and the delete.
"""

from __future__ import annotations

import json
from typing import Annotated, Any

from acb_auth import UserContext, get_current_user, require_feature_router, require_permission
from fastapi import APIRouter, Depends, HTTPException, Request
from gateway.crm_sync import salesforce_mirror
from gateway.routes.integrations_api_connect import (
    MANAGE_PERMISSION,
    SALESFORCE_PROVIDER,
    require_api_connections,
)

SYNC_ROUTE = "/api/salesforce/mirror/sync"
STATE_ROUTE = "/api/salesforce/mirror"
INCLUDE_ROUTE = "/api/salesforce/mirror/include"
#: The largest body of the include route: 500 names of 80 characters fit.
MAX_INCLUDE_BODY = 64 * 1024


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


async def _include_body(request: Request) -> Any:
    """The ``objects`` value of the body, read AFTER the flags. A body that is
    no JSON object with the one key ``objects`` is ``bad_body``."""
    raw = await request.body()
    try:
        data = json.loads(raw) if 0 < len(raw) <= MAX_INCLUDE_BODY else None
    except (ValueError, UnicodeDecodeError, RecursionError):
        data = None
    if not isinstance(data, dict) or set(data) != {"objects"}:
        raise HTTPException(status_code=422, detail="bad_body")
    return data["objects"]


@router.put(INCLUDE_ROUTE, dependencies=[require_permission(MANAGE_PERMISSION)])
async def set_include(
    request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Choose the objects that each run reads. An empty list means every
    object. Each name must be in the discovered list of the last run."""
    org = _organization(user)
    names = await _include_body(request)
    try:
        result = await salesforce_mirror.set_include(org, names)
    except salesforce_mirror.BadInclude as exc:
        raise HTTPException(status_code=422, detail=exc.code) from None
    except salesforce_mirror.RunFirst:
        raise HTTPException(status_code=409, detail="run_first") from None
    _audit(user, org, "integration.salesforce_mirror.include",
           objects=len(result["include"]), restored=len(result["restored"]))
    return result


__all__ = ["require_salesforce_mirror", "router"]
