"""The switch of the work log of agent sessions, and its days: the admin routes
(SRV-5a, task 7391).

Spec: ``project-docs/specs/metorite_forge.md`` §23.5 F and rules 5 and 6.

* ``GET /admin/agent-work-log`` returns ``{"on": bool, "works": bool, "why":
  str | null, "days": int, "updated_by": ..., "updated_at": ...}``. ``on`` is the
  choice of the admin. ``works`` is false while the daily delete cannot run, and
  ``why`` then says it in plain words. With no stored value the log is off, with
  30 days.
* ``PUT /admin/agent-work-log`` takes the whole value, ``{"on": bool, "days":
  1 | 3 | 7 | 14 | 30}``. Off stops new lines and hides the log. The rows still
  end after their days. On is a 409 with the text of ``why`` while the daily
  delete cannot run.

Each route answers 404 first while ``FORGE_LOG_ORGS`` does not hold the org of
the session. Then each needs ``admin:access:manage``, on top of the package
floor ``require_admin_user``. The PUT takes a person only: a dispatched run
holds the access of its member, and an agent must not open the log of a company.
The body is read after all of them.

The org comes from the session, never from the request (R5). This module holds
no SQL: ``gateway.routes.foreman_log`` is the one module that names the key. A
write that changes the value writes ``record_admin_change`` after its commit.
Fence: ``tests/unit/test_forge_log_r8.py`` (R8).
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext
from fastapi import Depends, HTTPException, Request
from gateway.routes.admin._common import (
    _log,
    _tenant_session,
    get_org_id,
    record_admin_change,
    router,
)
from gateway.routes.admin.team_channel_policy import require_policy_admin
from gateway.routes.box_health import is_person
from gateway.routes.foreman_log import (
    NO_DELETE,
    SETTING_KEY,
    WorkLogSetting,
    days_ok,
    read_setting,
    require_forge_log,
    save_setting,
)
from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, ValidationError

_PATH = "/agent-work-log"


class WorkLogIn(BaseModel):
    """The body of a PUT. An unknown key, such as an org, is a 422."""

    model_config = ConfigDict(extra="forbid")

    on: StrictBool
    days: StrictInt


@router.get(
    _PATH, summary="Read the work log setting of agent sessions",
    dependencies=[Depends(require_forge_log)],
)
async def get_agent_work_log(
    admin: UserContext = Depends(require_policy_admin),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        await get_org_id(db, admin)
        setting = await read_setting(db)
    return setting.as_dict()


async def _body(request: Request) -> WorkLogIn:
    try:
        body = WorkLogIn.model_validate(await request.json())
    except (ValueError, RecursionError, ValidationError):
        body = None
    if body is None or not days_ok(body.days):
        raise HTTPException(
            status_code=422,
            detail='The body is {"on": true, "days": 30}. The days are 1, 3, 7, 14 or 30.')
    return body


@router.put(
    _PATH, summary="Set the work log of agent sessions",
    dependencies=[Depends(require_forge_log)],
)
async def put_agent_work_log(
    request: Request, admin: UserContext = Depends(require_policy_admin),
) -> dict[str, Any]:
    if not is_person(admin):
        raise HTTPException(status_code=403, detail="Only a person changes this setting.")
    body = await _body(request)
    if body.on and not WorkLogSetting(on=True).works:
        raise HTTPException(status_code=409, detail=NO_DELETE)
    async with _tenant_session() as db:
        await get_org_id(db, admin)
        old, new = await save_setting(db, on=body.on, days=body.days, by=admin.email or "")
    if (old.on, old.days) != (new.on, new.days):
        record_admin_change(
            admin.email, "org.agent_work_log_set", f"org_settings:{SETTING_KEY}",
            on=new.on, days=new.days, previous_on=old.on, previous_days=old.days)
        _log.info("agent_work_log_set", on=new.on, days=new.days, by=admin.email)
    return new.as_dict()
