"""The member's list of approved MCP operations, and the withdraw (task 6229).

Spec: ``project-docs/specs/agent_architecture.md`` §12.2, WS-8c item 38.

GET  /me/mcp-approvals                  the member's own active approvals
POST /me/mcp-approvals/{id}/withdraw    withdraw one of them

The orchestrator writes a row when a member approves a card
(``orchestrator/mcp_approvals.py``). Settings lists the rows and lets the
member withdraw one. The next call of that operation then asks a card again.

R5. The member and the organization come from the session
(``get_current_user``), never from a path, a query or a body. Each query names
the member, and the table holds FORCE row level security by organization.
A row of another member answers 404 on withdraw, the same as a row that does
not exist, so the route never confirms that an id exists.
"""
from __future__ import annotations

import uuid
from typing import Any

from acb_auth import UserContext, get_current_user, require_feature_router
from fastapi import APIRouter, Depends, HTTPException
from gateway.db import tenant_session
from sqlalchemy import text

router = APIRouter(
    prefix="/me/mcp-approvals", tags=["mcp-approvals"],
    dependencies=[require_feature_router("chat")],
)

#: The most rows one list returns. A member holds far fewer.
LIST_MAX = 200

_LIST = """
SELECT id, server, label, operation, approved_at, expires_at
  FROM mcp_call_approvals
 WHERE member_email = :member AND withdrawn_at IS NULL AND expires_at > now()
 ORDER BY approved_at DESC
 LIMIT :cap
"""

_WITHDRAW = """
UPDATE mcp_call_approvals SET withdrawn_at = now()
 WHERE id = CAST(:id AS uuid) AND member_email = :member
   AND withdrawn_at IS NULL AND expires_at > now()
RETURNING id
"""


def _member(user: UserContext) -> str:
    """The member of the session, lower case. 401-class faults never reach here."""
    member = (getattr(user, "email", "") or "").strip().lower()
    if not member or not str(getattr(user, "organization_id", "") or "").strip():
        raise HTTPException(status_code=404, detail="Not found")
    return member


@router.get("", summary="The approved MCP operations of the member")
async def list_approvals(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The member's OWN active approvals, newest first."""
    member = _member(user)
    async with tenant_session() as db:
        rows = (await db.execute(text(_LIST), {"member": member, "cap": LIST_MAX})).mappings().all()
    return {"approvals": [
        {"id": str(r["id"]), "server": r["server"], "label": r["label"] or r["operation"],
         "operation": r["operation"], "approved_at": r["approved_at"].isoformat(),
         "expires_at": r["expires_at"].isoformat()}
        for r in rows]}


@router.post("/{approval_id}/withdraw", summary="Withdraw one approved MCP operation")
async def withdraw_approval(approval_id: str,
                            user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Set ``withdrawn_at`` on one row of this member. 404 for any other row."""
    member = _member(user)
    try:
        uuid.UUID(approval_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Not found") from None
    async with tenant_session() as db:
        found = (await db.execute(text(_WITHDRAW), {"id": approval_id, "member": member})).first()
    if found is None:
        raise HTTPException(status_code=404, detail="Not found")
    return {"withdrawn": True, "id": approval_id}
