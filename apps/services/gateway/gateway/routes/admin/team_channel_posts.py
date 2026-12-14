"""The pause and the level cap of the team channel posts of an org: the admin routes.

CH-TEAM-2b (task 6008) and CH-TEAM-2c (task 6009). Spec:
``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-2
decision 6 ("The pause"), ``CH-TEAM-2b`` and ``CH-TEAM-2c`` (D131.8).

* ``GET /admin/team-channel-posts/pause`` returns ``{"paused": bool,
  "updated_by": ..., "updated_at": ...}``.
* ``PUT /admin/team-channel-posts/pause`` takes ``{"paused": true | false}``.
  A paused org sends no post. A post that parked before the pause stays
  unsent when it resumes.
* ``GET /admin/team-channel-posts/level-cap`` returns ``{"level": ...,
  "updated_by": ..., "updated_at": ...}``. With no key, the cap is
  ``ask_each_run``, so no step climbs until an admin allows it.
* ``PUT /admin/team-channel-posts/level-cap`` takes ``{"level":
  "ask_each_run" | "act_and_report"}``. A step whose level is above the cap
  parks on its next run, and its stored level stays.

Each route answers 404 first while ``TEAM_CHANNELS_ORGS`` does not hold the
org of the session. Then each needs ``admin:access:manage``, on top of the
package floor ``require_admin_user`` (A4). The body is read after both.

The org comes from the session, never from the request (R5). Each route runs
in ``_tenant_session()``. This module holds no SQL:
``gateway.team_channels.posts`` is the one writer of the pause key, and
``gateway.team_channels.post_levels`` of the cap key. A write that changes
the value writes ``record_admin_change`` after its commit.

Fences: ``tests/unit/test_workflow_channel_post.py``,
``tests/unit/test_workflow_channel_post_r8.py`` (R8),
``tests/unit/test_workflow_channel_post_ladder.py`` and
``tests/unit/test_workflow_channel_post_ladder_r8.py`` (R8).
"""

from __future__ import annotations

from typing import Any, Literal

from acb_auth import UserContext
from fastapi import Depends, HTTPException, Request
from gateway.routes.admin._common import (
    _log,
    _tenant_session,
    get_org_id,
    record_admin_change,
    router,
)
from gateway.routes.admin.team_channel_policy import (
    require_policy_admin,
    require_team_channels_flag,
)
from gateway.team_channels.post_levels import CAP_KEY, read_cap, set_cap
from gateway.team_channels.posts import PAUSE_KEY, read_pause, set_pause
from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError

_PATH = "/team-channel-posts/pause"
_CAP_PATH = "/team-channel-posts/level-cap"


class PauseIn(BaseModel):
    """The body of a PUT. An unknown key, such as an org, is a 422."""

    model_config = ConfigDict(extra="forbid")

    paused: StrictBool


@router.get(
    _PATH, summary="Read the pause of the team channel posts",
    dependencies=[Depends(require_team_channels_flag)],
)
async def get_team_channel_posts_pause(
    admin: UserContext = Depends(require_policy_admin),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        await get_org_id(db, admin)
        state = await read_pause(db)
    return state.as_dict()


@router.put(
    _PATH, summary="Pause or resume the team channel posts",
    dependencies=[Depends(require_team_channels_flag)],
)
async def put_team_channel_posts_pause(
    request: Request,
    admin: UserContext = Depends(require_policy_admin),
) -> dict[str, Any]:
    try:
        body = PauseIn.model_validate(await request.json())
    except (ValueError, ValidationError) as exc:
        raise HTTPException(status_code=422, detail='The body is {"paused": true}.') from exc
    async with _tenant_session() as db:
        await get_org_id(db, admin)
        old, new = await set_pause(db, paused=body.paused, by=admin.email or "")
    if old.paused != new.paused:
        record_admin_change(
            admin.email, "org.team_channel_posts_pause_on" if new.paused
            else "org.team_channel_posts_pause_off", f"org_settings:{PAUSE_KEY}",
            paused=new.paused,
        )
        _log.info("team_channel_posts_pause_set", paused=new.paused, by=admin.email)
    return new.as_dict()


class CapIn(BaseModel):
    """The body of a PUT of the cap. An unknown key, such as an org, is a 422."""

    model_config = ConfigDict(extra="forbid")

    level: Literal["ask_each_run", "act_and_report"]


@router.get(
    _CAP_PATH, summary="Read the level cap of the team channel posts",
    dependencies=[Depends(require_team_channels_flag)],
)
async def get_team_channel_posts_cap(
    admin: UserContext = Depends(require_policy_admin),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        await get_org_id(db, admin)
        state = await read_cap(db)
    return state.as_dict()


@router.put(
    _CAP_PATH, summary="Set the level cap of the team channel posts",
    dependencies=[Depends(require_team_channels_flag)],
)
async def put_team_channel_posts_cap(
    request: Request,
    admin: UserContext = Depends(require_policy_admin),
) -> dict[str, Any]:
    try:
        body = CapIn.model_validate(await request.json())
    except (ValueError, ValidationError) as exc:
        raise HTTPException(
            status_code=422, detail='The body is {"level": "ask_each_run"} or '
                                    '{"level": "act_and_report"}.') from exc
    async with _tenant_session() as db:
        await get_org_id(db, admin)
        old, new = await set_cap(db, level=body.level, by=admin.email or "")
    if old.level != new.level:
        record_admin_change(
            admin.email, "org.team_channel_posts_cap_set", f"org_settings:{CAP_KEY}",
            level=new.level, previous=old.level,
        )
        _log.info("team_channel_posts_cap_set", level=new.level, by=admin.email)
    return new.as_dict()
