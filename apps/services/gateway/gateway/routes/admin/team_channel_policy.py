"""The policy of a team channel: the admin routes (FO-43b, task 5512).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 FO-43b, and
``project-docs/specs/front_office_apps.md`` §2.7 rules 1 and 2.

* ``GET /admin/team-channels/{channel_id}/policy`` returns the policy row,
  or ``{"policy": null}``.
* ``PUT /admin/team-channels/{channel_id}/policy`` saves the whole policy:
  ``{"group_subject": "group:<slug>", "scope": {...}, "actions": []}``.
* ``DELETE /admin/team-channels/{channel_id}/policy`` removes the row (the
  unbind). The channel then reads nothing (D-CHT-1).

Each route answers 404 first while ``TEAM_CHANNELS_ORGS`` does not hold the
org of the session. Then each needs ``admin:access:manage``, on top of the
package floor ``require_admin_user`` (A4). A ``channel_id`` that is not a
uuid, a channel of another org and an ``archived`` channel each get 404.

The org comes from the session, never from the request (R5). Each route runs
in ``_tenant_session()``, and ``gateway.team_channels.policy`` reads the org
from that bound session. This module holds no SQL: the package is the one
writer of ``team_channel_policies``. Each save and each unbind writes
``record_admin_change`` after its commit.
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Request
from gateway.routes.admin._common import (
    _log,
    _tenant_session,
    get_org_id,
    record_admin_change,
    require_admin_user,
    router,
)
from gateway.team_channels.flags import team_channels_allowed
from gateway.team_channels.policy import (
    PolicyError,
    check_actions,
    check_group_subject,
    check_scope,
    delete_policy,
    read_policy,
    save_policy,
)
from gateway.team_channels.store import TeamChannel, resolve_channel
from gateway.team_channels.wa_link import is_linked
from pydantic import BaseModel, ConfigDict, Field, ValidationError

#: The right that each route needs (A4). A policy is an access write.
ACCESS_MANAGE = "admin:access:manage"

_PATH = "/team-channels/{channel_id}/policy"


class PolicyIn(BaseModel):
    """The body of a PUT. An unknown key, such as an org, is a 422."""

    model_config = ConfigDict(extra="forbid")

    group_subject: Any
    scope: Any = Field(default_factory=dict)
    actions: Any = Field(default_factory=list)


async def require_team_channels_flag(
    user: UserContext = Depends(get_current_user),
) -> None:
    """404 unless ``TEAM_CHANNELS_ORGS`` holds the org of the session.

    It reads ``user.organization_id`` and nothing else from the request.
    """
    if not team_channels_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")


async def require_policy_admin(
    admin: UserContext = Depends(require_admin_user),
) -> UserContext:
    """403 without ``admin:access:manage``."""
    if not admin.has_permission(ACCESS_MANAGE):
        raise HTTPException(
            status_code=403, detail=f"Forbidden: missing permission '{ACCESS_MANAGE}'.",
        )
    return admin


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=422, detail=detail)


def _no_channel() -> HTTPException:
    """One answer for a bad id, a channel of another org and an archived one,
    so the status code is no oracle (R5)."""
    return HTTPException(status_code=404, detail="No team channel with this id.")


async def _active_channel(db: Any, channel_id: str) -> TeamChannel:
    channel = await resolve_channel(db, channel_id)
    if channel is None or channel.state != "active":
        raise _no_channel()
    return channel


async def _read_body(request: Request) -> PolicyIn:
    """The body, read AFTER the flag and the permission, so a dark route is
    404 for any body."""
    try:
        raw = await request.json()
    except ValueError as exc:
        raise _unprocessable("The body is not JSON.") from exc
    try:
        return PolicyIn.model_validate(raw)
    except ValidationError as exc:
        raise _unprocessable(
            "The body is {\"group_subject\": \"group:<slug>\", \"scope\": {}, "
            "\"actions\": []}."
        ) from exc


@router.get(
    _PATH, summary="Read the policy of a team channel",
    dependencies=[Depends(require_team_channels_flag)],
)
async def get_team_channel_policy(
    channel_id: str,
    admin: UserContext = Depends(require_policy_admin),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        await get_org_id(db, admin)
        await _active_channel(db, channel_id)
        policy = await read_policy(db, channel_id)
    return {"policy": policy.as_dict() if policy is not None else None}


@router.put(
    _PATH, summary="Save the policy of a team channel",
    dependencies=[Depends(require_team_channels_flag)],
)
async def put_team_channel_policy(
    channel_id: str,
    request: Request,
    admin: UserContext = Depends(require_policy_admin),
) -> dict[str, Any]:
    """Save the whole policy, in the order of the spec.

    1. Check the body: the group subject, the scope keys and the actions.
    2. Lock the ``org_group`` row ``FOR NO KEY UPDATE``. No row is 422 (A7).
    3. Limit (a): each project and the CRM must pass the read of the group.
    4. One upsert on ``(organization_id, channel_id)``.
    """
    body = await _read_body(request)
    try:
        subject = check_group_subject(body.group_subject)
        scope = check_scope(body.scope)
        actions = check_actions(body.actions, scope)
    except PolicyError as exc:
        raise _unprocessable(str(exc)) from exc

    async with _tenant_session() as db:
        await get_org_id(db, admin)
        channel = await _active_channel(db, channel_id)
        # The page of that group shows what Mira may share, and it asks for the
        # notice. A save here would change it with neither (FO-71b part 5).
        if await is_linked(db, channel):
            raise HTTPException(
                status_code=409, detail="Change this on the page of the group in Team chats.")
        try:
            policy = await save_policy(
                db, channel_id, group_subject=subject, scope=scope, actions=actions,
                updated_by=admin.email or "",
            )
        except PolicyError as exc:
            raise _unprocessable(str(exc)) from exc
        # Verify, do not predict: read the row back in the same transaction.
        stored = await read_policy(db, channel_id)
        if stored is None or stored.group_subject != subject or stored.scope != scope:
            raise HTTPException(status_code=500, detail="The policy did not read back.")

    record_admin_change(
        admin.email, "org.team_channel_policy_set", f"team_channel:{policy.channel_id}",
        group_subject=subject, scope=scope, actions=actions,
    )
    _log.info("team_channel_policy_set", channel=policy.channel_id, group=subject,
              by=admin.email)
    return {"policy": stored.as_dict()}


@router.delete(
    _PATH, summary="Remove the policy of a team channel",
    dependencies=[Depends(require_team_channels_flag)],
)
async def delete_team_channel_policy(
    channel_id: str,
    admin: UserContext = Depends(require_policy_admin),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        await get_org_id(db, admin)
        channel = await _active_channel(db, channel_id)
        removed = await delete_policy(db, channel_id)
        if not removed:
            raise HTTPException(status_code=404, detail="This channel has no policy.")

    record_admin_change(
        admin.email, "org.team_channel_policy_removed", f"team_channel:{channel.id}",
    )
    _log.info("team_channel_policy_removed", channel=channel.id, by=admin.email)
    return {"status": "removed", "channel_id": channel.id}
