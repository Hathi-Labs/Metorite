"""``POST /agent-box-health`` — the heartbeat of an agent box (WS-MCP SW-77a).

Spec: ``project-docs/specs/agent_coordination.md`` SW-77a, and
``project-docs/specs/external_agent_access.md`` §10.9 (box tokens).

The runner on a box (SW-78) posts the health of its box each minute through
the MCP tool ``report_box_health``. This module is the ONE writer of the
machine record (the "one channel" rule of SW-77a). The read and "offline" are
SW-77b. The route is dark behind ``AGENT_BOX_HEALTH_ORGS``
(``agent_oauth.box_health_allowed``): 404 while the org is not listed.

**Only a box writes.** The pair is in ``agent_oauth.MCP_WRITE_ROUTES`` and in
``agent_oauth.BOX_WRITE_ROUTES``. Branch 0 (``deps._claim_call``) admits it
only for a connection of credential ``box`` whose row holds ``box:runner``,
else the coded 403 ``box_only``. This route checks again: the caller is a
signed agent, its stamp is a box stamp, and its scopes hold ``box:runner``.
A person, an OAuth connection and a box with no runner scope get the same 403.

**One row for each box.** A report is an upsert on
``(organization_id, connection_id)``. The organization is the bound tenant,
the connection is the signed one (``user.agent.connection_id``), and the
member is the connection's member (``user.email``, from the connection row).
No body names any of them: the model forbids an unknown key, so a body
``organization_id`` or ``connection_id`` is a 422 (R5).

**Untrusted display data.** Each value comes from the box. The model holds
each number to its range and each state to its closed list, and refuses a
control character in the note, an unknown key of ``idle_counts`` and each leaf
that is not an integer (422). The rules live once, in ``agent_oauth``
(``BOX_*``), and the CHECKs of the migration hold them too. The server time
stamps the row, never a time of the box.

**No rate cap of its own.** The write cap of a connection covers the report,
and the upsert keeps one row for each box.

Fence: ``tests/unit/test_agent_box_health_r8.py`` (R8, two orgs).
"""

from __future__ import annotations

import json
import re
from typing import Annotated, Any

from acb_auth import UserContext, agent_oauth, get_current_user, require_feature_router
from acb_common import get_logger
from acb_common.db import current_tenant
from fastapi import APIRouter, Depends, HTTPException
from gateway.db import tenant_session as _tenant_session
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator
from sqlalchemy import text

_log = get_logger("gateway.box_health")

_NOTE_CONTROL = re.compile(agent_oauth.BOX_NOTE_CONTROL)

_Count = Annotated[StrictInt, Field(ge=0, le=agent_oauth.BOX_COUNT_MAX)]
_LeaseKind = Annotated[str, Field(pattern=rf"^{agent_oauth.BOX_LEASE_KIND_PATTERN}$")]


async def require_box_health(user: UserContext = Depends(get_current_user)) -> None:
    """404 while ``AGENT_BOX_HEALTH_ORGS`` does not hold the caller's org.
    The org is the one of the session, never request input (R5)."""
    if not agent_oauth.box_health_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")


#: The flag first, so a dark route answers 404 for every caller. Then the
#: feature gate of the Projects router, as the other agent routes have.
router = APIRouter(
    prefix=agent_oauth.BOX_HEALTH_ROUTE, tags=["agent-box-health"],
    dependencies=[Depends(require_box_health), require_feature_router("projects")],
)


class IdleCount(BaseModel):
    """The counts of one state of ``scripts/idle_work.py``. Counts only."""

    model_config = ConfigDict(extra="forbid")

    did: _Count
    would: _Count


class BoxHealthIn(BaseModel):
    """One report. ⚠️ ``extra="forbid"``: a body cannot name an org, a member
    or a connection. Each field is optional, so a report with no field still
    says that the box is alive."""

    model_config = ConfigDict(extra="forbid")

    mem_free_mb: StrictInt | None = Field(default=None, ge=0, le=agent_oauth.BOX_MB_MAX)
    disk_free_mb: StrictInt | None = Field(default=None, ge=0, le=agent_oauth.BOX_MB_MAX)
    load_1m: float | None = Field(default=None, ge=0, le=agent_oauth.BOX_LOAD_MAX,
                                  allow_inf_nan=False)
    sessions: StrictInt | None = Field(default=None, ge=0, le=agent_oauth.BOX_SESSIONS_MAX)
    sign_in_state: str = "unknown"
    account_state: str = "unknown"
    quota_state: str = "unknown"
    account_note: str | None = Field(default=None, max_length=agent_oauth.BOX_NOTE_MAX)
    ci_lane_busy: StrictBool | None = None
    leases: dict[_LeaseKind, _Count] = Field(
        default_factory=dict, max_length=agent_oauth.BOX_LEASE_KINDS_MAX)
    idle_counts: dict[str, IdleCount] = Field(default_factory=dict)

    @field_validator("load_1m", mode="before")
    @classmethod
    def _a_number(cls, value: Any) -> Any:
        """A JSON number only: never a bool and never a string."""
        if value is not None and (isinstance(value, bool)
                                  or not isinstance(value, int | float)):
            raise ValueError("load_1m must be a number")
        return value

    @field_validator("sign_in_state")
    @classmethod
    def _sign_in(cls, value: str) -> str:
        return _closed(value, agent_oauth.BOX_SIGN_IN_STATES, "sign_in_state")

    @field_validator("account_state")
    @classmethod
    def _account(cls, value: str) -> str:
        return _closed(value, agent_oauth.BOX_ACCOUNT_STATES, "account_state")

    @field_validator("quota_state")
    @classmethod
    def _quota(cls, value: str) -> str:
        return _closed(value, agent_oauth.BOX_QUOTA_STATES, "quota_state")

    @field_validator("account_note")
    @classmethod
    def _note(cls, value: str | None) -> str | None:
        if value is not None and _NOTE_CONTROL.search(value):
            raise ValueError("account_note holds a control character")
        return value

    @field_validator("idle_counts")
    @classmethod
    def _idle_keys(cls, value: dict[str, IdleCount]) -> dict[str, IdleCount]:
        unknown = sorted(set(value) - set(agent_oauth.BOX_IDLE_KEYS))
        if unknown:
            raise ValueError("idle_counts holds an unknown key")
        return value


def _closed(value: str, allowed: tuple[str, ...], name: str) -> str:
    """*value* when it is in the closed list *allowed*, else a 422."""
    if value not in allowed:
        raise ValueError(f"{name} is not in its list")
    return value


def _box_caller(user: UserContext) -> tuple[str, str]:
    """``(connection_id, member)`` of a box that holds ``box:runner``, else
    the 403 ``box_only``.

    The second lock after branch 0 (``deps._claim_call``). A person has no
    ``agent``. An OAuth connection never has a box stamp, because
    ``agent_oauth.actor_via_for`` gives a box stamp only for credential
    ``box``. A box with no runner scope lacks ``box:runner``.
    """
    agent = getattr(user, "agent", None)
    if (
        agent is None
        or not str(agent.actor_via or "").startswith(agent_oauth.BOX_STAMP_PREFIX)
        or agent_oauth.BOX_RUNNER not in tuple(agent.scopes or ())
        or not agent.connection_id
        or not user.email
    ):
        raise HTTPException(status_code=403, detail=agent_oauth.BOX_ONLY_CODE)
    return str(agent.connection_id), str(user.email).strip().lower()


#: The upsert of one report. The org is the bound tenant, and the policy of
#: the table checks it again (WITH CHECK).
_UPSERT_SQL = """
INSERT INTO agent_box_health
       (organization_id, connection_id, member_email, reported_at, mem_free_mb,
        disk_free_mb, load_1m, sessions, sign_in_state, account_state, quota_state,
        account_note, ci_lane_busy, leases, idle_counts)
VALUES (CAST(:org AS uuid), CAST(:connection_id AS uuid), :member, now(), :mem,
        :disk, :load, :sessions, :sign_in, :account, :quota,
        :note, :ci, CAST(:leases AS jsonb), CAST(:idle AS jsonb))
ON CONFLICT (organization_id, connection_id) DO UPDATE SET
       member_email  = EXCLUDED.member_email,
       reported_at   = EXCLUDED.reported_at,
       mem_free_mb   = EXCLUDED.mem_free_mb,
       disk_free_mb  = EXCLUDED.disk_free_mb,
       load_1m       = EXCLUDED.load_1m,
       sessions      = EXCLUDED.sessions,
       sign_in_state = EXCLUDED.sign_in_state,
       account_state = EXCLUDED.account_state,
       quota_state   = EXCLUDED.quota_state,
       account_note  = EXCLUDED.account_note,
       ci_lane_busy  = EXCLUDED.ci_lane_busy,
       leases        = EXCLUDED.leases,
       idle_counts   = EXCLUDED.idle_counts
RETURNING reported_at
"""


@router.post("", status_code=200)
async def report_box_health(
    payload: BoxHealthIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Store the report of the calling box. 403 for any other caller."""
    connection_id, member = _box_caller(user)
    idle = {key: payload.idle_counts[key].model_dump()
            for key in agent_oauth.BOX_IDLE_KEYS if key in payload.idle_counts}
    async with _tenant_session() as db:
        row = (await db.execute(text(_UPSERT_SQL), {
            "org": str(current_tenant()),
            "connection_id": connection_id,
            "member": member,
            "mem": payload.mem_free_mb,
            "disk": payload.disk_free_mb,
            "load": payload.load_1m,
            "sessions": payload.sessions,
            "sign_in": payload.sign_in_state,
            "account": payload.account_state,
            "quota": payload.quota_state,
            "note": payload.account_note,
            "ci": payload.ci_lane_busy,
            "leases": json.dumps(dict(sorted(payload.leases.items()))),
            "idle": json.dumps(idle),
        })).one()
    _log.info("box_health.reported", connection_id=connection_id)
    return {"reported_at": row.reported_at.isoformat()}


__all__ = [
    "BoxHealthIn",
    "IdleCount",
    "report_box_health",
    "require_box_health",
    "router",
]
