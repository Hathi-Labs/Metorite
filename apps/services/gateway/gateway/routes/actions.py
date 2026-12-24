"""Action Broker approval inbox API (audit BO-1 / A2).

The operator-facing face of the ``pending_actions`` queue — the outward-write
sibling of the self-mutation approval routes in ``agent.py``. Lists the
proposals the broker is holding for a human and lets an operator approve
(execute) or reject them.

    GET  /actions/pending               → the approval queue (pending, newest first)
    POST /actions/pending/{id}/approve  → run the registered handler via execute()
    POST /actions/pending/{id}/reject   → refuse it; never executed

Every endpoint is gated on ``require_internal_auth`` (the queue payloads carry
outward-write bodies — CRM/email content — so it is never anonymous-reachable).

⚠️ **Only an admin or a manager reaches this router** (the `admin:members:read` holders) (AP-BUG-2, task 1896). The
``feature:approvals`` gate alone let every member read the whole queue of the
tenant, with the payloads of other members: migration 207 grants ``feature:*``
to ``member`` and ``manager`` in every org. ``pending_actions`` has no
requester column, so a "my rows only" read cannot exist. So the router also
demands ``ADMIN_PERMISSION`` (``routes/shell/intent.py``), the same test the
needs provider ``_approvals`` applies and ``GET /auth/me`` reports as
``is_admin``. Any other member gets 403 on the list, on approve and on reject.
Fence: ``tests/unit/test_actions_pending_admin_r8.py``.
Approve/reject go through ``action_broker.approve``/``reject``, which fail
CLOSED: a missing or non-pending row is never run, and two approves of one row
run it once. A handler that raises marks the row ``failed``, and the answer is a
200 with ``ok: false`` and fixed words. The action may have run, so the words say
that, and they never hold the text of the exception (AP-BUG-4). Real handlers ARE registered (six sites as of
2026-08-05 — task writes, the three ``crm.zoho_*`` pushes, workflow
resume, WhatsApp broadcast, two app-tool actions), so ``approve`` performs the
real write for those actions. An action with no registered handler still gets a
refusal ("no handler") and the row is marked ``failed``. ⚠️ That branch used to
swallow the two task verbs ``delete_task``/``archive_task``; **BO-1a closed
that on 2026-08-11** and a test derived from the gate call sites now fails if a
gated action loses its handler again.
"""
from __future__ import annotations

from acb_auth import (
    UserContext,
    get_current_user,
    require_feature_router,
    require_internal_auth,
    require_permission,
)
from acb_common import get_logger
from fastapi import APIRouter, Depends
from gateway.routes.shell.intent import ADMIN_PERMISSION

_log = get_logger("gateway.actions")

router = APIRouter(
    prefix="/actions", tags=["actions"],
    dependencies=[require_feature_router("approvals"), require_permission(ADMIN_PERMISSION)],
)


def _reviewer(user: UserContext | None) -> str:
    """Best-effort human identity for the audit trail."""
    for attr in ("email", "user_email", "name"):
        val = getattr(user, attr, None)
        if val:
            return str(val)
    return "operator"


@router.get("/pending", dependencies=[Depends(require_internal_auth)])
async def list_pending_actions(
    _user: UserContext = Depends(get_current_user),
) -> dict:
    """Return the Action Broker approval queue (pending proposals, newest first)."""
    from action_broker import list_pending

    rows = list_pending()
    return {"pending": rows, "count": len(rows)}


@router.post(
    "/pending/{action_id}/approve", status_code=200,
    dependencies=[Depends(require_internal_auth)],
)
async def approve_action(
    action_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Approve a pending action → the broker executes its registered handler."""
    from action_broker import approve

    res = await approve(action_id, _reviewer(user))
    _log.info(
        "action.approve", action_id=action_id,
        ok=res.get("ok"), status=res.get("status"),
    )
    return res


@router.post(
    "/pending/{action_id}/reject", status_code=200,
    dependencies=[Depends(require_internal_auth)],
)
async def reject_action(
    action_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Reject a pending action — it is never executed."""
    from action_broker import reject

    res = reject(action_id, _reviewer(user))
    _log.info("action.reject", action_id=action_id)
    return res
