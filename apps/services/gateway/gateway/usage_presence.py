"""``POST /usage/presence``: which module a member has on the screen (USG-2).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §5.1 (task 7035, D279).
The hook ``usePresence.ts`` of the app shell sends once a minute, through the
BFF ``/api/usage/presence``. This module is the ONE writer of ``usage_minute``.

**What a caller can send.** ``module``, a key of the closed list
``acb_common.usage_keys.MODULE_KEYS``, and ``app_id``, a UUID. Each other field
gets 422. So no URL, no title and no name can reach the table (§3).

**What the server decides (R5).** The org and the person are the ones of the
session. The database sets the minute. An ``app_id`` that names no app of the
org is dropped, and so is one beside another module.

**Who is not a person.** A signed agent call, a sandbox call and a dispatched
run write nothing. It is the rule of ``routes/admin/me._stamp_visit``.

**A failure is quiet.** The write runs under a statement limit of one second. A
fault logs its class only, with no address, and the answer stays
``{"on": true}``. No line of this module logs the body. The route class
``NoEchoRoute`` keeps a refused value out of the 422 and out of the log.

Dark behind ``USAGE_PRESENCE_ORGS``. Off, no statement runs and the answer is
``{"on": false}``, which stops the hook until the next page load. The answer is
off too when the job queue of the box is off, because then no prune runs.

Fences: ``tests/unit/test_usage_presence.py``,
``tests/unit/test_usage_closed_keys.py``, ``tests/unit/test_usage_rls_r8.py``.
"""
from __future__ import annotations

import uuid

from acb_auth import UserContext, get_current_user
from acb_common import (
    clear_run_context,
    get_logger,
    get_settings,
    run_context_scope,
)
from acb_common.db import tenant_session
from acb_common.usage_keys import CUSTOM_APP, MODULE_KEYS
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import text

from gateway.jobs import worker
from gateway.no_echo import NoEchoRoute

router = APIRouter(prefix="/usage", tags=["usage"], route_class=NoEchoRoute)

_log = get_logger("gateway.usage_presence")

#: The longest time of one statement of the write, in milliseconds.
STATEMENT_MS = 1000

_LIMIT_SQL = "SELECT set_config('statement_timeout', :ms, true)"

#: One row for each person, minute, module and app. A second send of the same
#: minute changes nothing, so ``at`` stays the first moment.
RECORD_SQL = """
INSERT INTO usage_minute (organization_id, user_id, minute, module, app_id, at)
SELECT u.organization_id, u.id, date_trunc('minute', now()), CAST(:module AS text),
       (SELECT a.id FROM apps a
         WHERE a.id = CAST(:app AS uuid)
           AND a.organization_id = u.organization_id),
       now()
  FROM app_user u
 WHERE u.organization_id = CAST(:org AS uuid)
   AND lower(u.email) = lower(CAST(:email AS text))
   AND u.status = 'active'
ON CONFLICT DO NOTHING
"""


def presence_allowed(organization_id: str | None) -> bool:
    """True when ``USAGE_PRESENCE_ORGS`` holds the org, or holds ``*``.

    The one reader of the flag. The route and the totals job ask it. It reads
    ``get_settings()`` on each call, so a flag reload applies a change. A fault
    reads as off. Default empty, so OFF.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        raw = str(getattr(get_settings(), "usage_presence_orgs", "") or "")
    except Exception:
        return False
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


class PresenceBody(BaseModel):
    """The whole body. A field that is not here gets 422."""

    model_config = ConfigDict(extra="forbid")

    module: str
    app_id: uuid.UUID | None = None

    @field_validator("module")
    @classmethod
    def _closed(cls, value: str) -> str:
        if value not in MODULE_KEYS:
            raise ValueError("not a module key")
        return value


class PresenceAnswer(BaseModel):
    on: bool


def _is_a_person(user: UserContext) -> bool:
    """The rule of ``me._stamp_visit``. Plain reads, so a renamed field fails
    loudly in the tests."""
    if "@" not in str(user.email or "") or not user.access.is_active:
        return False
    return user.agent is None and user.sandbox is None and not user.run_agent


@router.post("/presence", summary="Record the module that is on the screen")
async def record_presence(
    body: PresenceBody, user: UserContext = Depends(get_current_user),
) -> PresenceAnswer:
    org = str(user.organization_id or "")
    if not presence_allowed(org) or not worker.worker_enabled():
        return PresenceAnswer(on=False)
    if _is_a_person(user):
        app = str(body.app_id) if body.app_id and body.module == CUSTOM_APP else None
        try:
            async with tenant_session(org) as db:
                await db.execute(text(_LIMIT_SQL), {"ms": str(STATEMENT_MS)})
                await db.execute(text(RECORD_SQL), {
                    "org": org, "email": str(user.email).strip(),
                    "module": body.module, "app": app})
        except Exception as exc:  # the class only: a DB message can echo a value
            with run_context_scope():
                clear_run_context()  # the run context of a request holds the address
                _log.warning("usage_presence.write_failed", error=type(exc).__name__)
    return PresenceAnswer(on=True)
