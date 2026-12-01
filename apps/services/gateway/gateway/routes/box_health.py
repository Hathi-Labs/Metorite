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

**The read (SW-77b).** ``GET /agent-machines`` (``list_agent_machines`` on
the MCP) lives here too, so one module still holds the record. It sits
behind the same flag. A member reads the rows of the member's own
connections (``member_email``), and a holder of ``data:org:read`` reads
every row of the organization. The tenant is the bound one (R5), and the
policy of the table holds it again. A row whose ``reported_at`` is older
than ``agent_oauth.BOX_OFFLINE_AFTER_S`` reads ``offline: true``. The
database clock decides, because the database clock stamps ``reported_at``.
The read leaves out ``account_note``: it is the one free text of a box, and
no reader of SW-77b needs it. A runner token never reaches the read:
branch 0 gives it 403 ``box_runner_only``.

**The capacity fields (MCAP-1, ``agent_coordination.md`` §3.12.19).** A
report may also hold the total memory, the lowest free memory of 15
minutes, the CPU count, the CPU use and its peak of 15 minutes, the total
disk, the busiest disk, the OS word, the display label of the machine and
the version of the reporter (``agent_oauth.BOX_CAPACITY_KEYS``). Each is
optional and takes null, because a box sends null for a value that its OS
cannot give. The read returns each one. The rules live in ``agent_oauth``,
and the CHECKs of the MCAP-1 migration hold them again. The label and the
version refuse each control character (Cc) and each format character (Cf),
such as a bidi override, in the model (``agent_oauth.box_text_refused``) and
in the CHECK ``agent_box_health_labels``.

Fence: ``tests/unit/test_agent_box_health_r8.py`` (R8, two orgs).
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Annotated, Any

from acb_auth import UserContext, agent_oauth, get_current_user, require_feature_router
from acb_common import get_logger
from acb_common.db import current_tenant
from fastapi import APIRouter, Depends, HTTPException
from gateway.db import tenant_session as _tenant_session
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    ValidationInfo,
    field_validator,
)
from sqlalchemy import text

_log = get_logger("gateway.box_health")

_NOTE_CONTROL = re.compile(agent_oauth.BOX_NOTE_CONTROL)

_Count = Annotated[StrictInt, Field(ge=0, le=agent_oauth.BOX_COUNT_MAX)]
_LeaseKind = Annotated[str, Field(pattern=rf"^{agent_oauth.BOX_LEASE_KIND_PATTERN}$")]

#: MCAP-1. The fields that take a JSON number: never a bool, never a string.
_NUMBER_FIELDS: tuple[str, ...] = ("load_1m", "cpu_pct", "cpu_pct_peak_15m", "disk_busy_pct")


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


#: SW-77b. The read of the machine record, behind the same two gates.
machines_router = APIRouter(
    prefix=agent_oauth.BOX_MACHINES_ROUTE, tags=["agent-box-health"],
    dependencies=[Depends(require_box_health), require_feature_router("projects")],
)

#: The permission that widens the read to every box of the organization.
_ORG_READ = "data:org:read"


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
    # MCAP-1: the capacity fields. Each is optional and takes null.
    mem_total_mb: StrictInt | None = Field(default=None, ge=0, le=agent_oauth.BOX_MB_MAX)
    mem_free_min_15m_mb: StrictInt | None = Field(default=None, ge=0,
                                                  le=agent_oauth.BOX_MB_MAX)
    cpu_count: StrictInt | None = Field(default=None, ge=agent_oauth.BOX_CPU_COUNT_MIN,
                                        le=agent_oauth.BOX_CPU_COUNT_MAX)
    cpu_pct: float | None = Field(default=None, ge=0, le=agent_oauth.BOX_PCT_MAX,
                                  allow_inf_nan=False)
    cpu_pct_peak_15m: float | None = Field(default=None, ge=0, le=agent_oauth.BOX_PCT_MAX,
                                           allow_inf_nan=False)
    disk_total_mb: StrictInt | None = Field(default=None, ge=0, le=agent_oauth.BOX_MB_MAX)
    disk_busy_pct: float | None = Field(default=None, ge=0, le=agent_oauth.BOX_PCT_MAX,
                                        allow_inf_nan=False)
    os: str | None = None
    host_label: str | None = Field(default=None, min_length=1,
                                   max_length=agent_oauth.BOX_HOST_LABEL_MAX)
    reporter_version: str | None = Field(default=None, min_length=1,
                                         max_length=agent_oauth.BOX_REPORTER_VERSION_MAX)

    @field_validator(*_NUMBER_FIELDS, mode="before")
    @classmethod
    def _a_number(cls, value: Any, info: ValidationInfo) -> Any:
        """A JSON number only: never a bool and never a string."""
        if value is not None and (isinstance(value, bool)
                                  or not isinstance(value, int | float)):
            raise ValueError(f"{info.field_name} must be a number")
        return value

    @field_validator("os")
    @classmethod
    def _os(cls, value: str | None) -> str | None:
        return None if value is None else _closed(value, agent_oauth.BOX_OS_WORDS, "os")

    @field_validator("host_label", "reporter_version")
    @classmethod
    def _plain_text(cls, value: str | None, info: ValidationInfo) -> str | None:
        """The label and the version refuse a control character (Cc) and a
        format character (Cf), such as a bidi override, which could spoof
        a label on the map (``agent_oauth.box_text_refused``)."""
        if value is not None and agent_oauth.box_text_refused(value):
            raise ValueError(f"{info.field_name} holds a control or format character")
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
        account_note, ci_lane_busy, leases, idle_counts, mem_total_mb,
        mem_free_min_15m_mb, cpu_count, cpu_pct, cpu_pct_peak_15m, disk_total_mb,
        disk_busy_pct, os, host_label, reporter_version)
VALUES (CAST(:org AS uuid), CAST(:connection_id AS uuid), :member, now(), :mem,
        :disk, :load, :sessions, :sign_in, :account, :quota,
        :note, :ci, CAST(:leases AS jsonb), CAST(:idle AS jsonb), :mem_total,
        :mem_min, :cpu_count, :cpu_pct, :cpu_peak, :disk_total,
        :disk_busy, :os, :host_label, :reporter_version)
ON CONFLICT (organization_id, connection_id) DO UPDATE SET
       member_email        = EXCLUDED.member_email,
       reported_at         = EXCLUDED.reported_at,
       mem_free_mb         = EXCLUDED.mem_free_mb,
       disk_free_mb        = EXCLUDED.disk_free_mb,
       load_1m             = EXCLUDED.load_1m,
       sessions            = EXCLUDED.sessions,
       sign_in_state       = EXCLUDED.sign_in_state,
       account_state       = EXCLUDED.account_state,
       quota_state         = EXCLUDED.quota_state,
       account_note        = EXCLUDED.account_note,
       ci_lane_busy        = EXCLUDED.ci_lane_busy,
       leases              = EXCLUDED.leases,
       idle_counts         = EXCLUDED.idle_counts,
       mem_total_mb        = EXCLUDED.mem_total_mb,
       mem_free_min_15m_mb = EXCLUDED.mem_free_min_15m_mb,
       cpu_count           = EXCLUDED.cpu_count,
       cpu_pct             = EXCLUDED.cpu_pct,
       cpu_pct_peak_15m    = EXCLUDED.cpu_pct_peak_15m,
       disk_total_mb       = EXCLUDED.disk_total_mb,
       disk_busy_pct       = EXCLUDED.disk_busy_pct,
       os                  = EXCLUDED.os,
       host_label          = EXCLUDED.host_label,
       reporter_version    = EXCLUDED.reporter_version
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
            "mem_total": payload.mem_total_mb,
            "mem_min": payload.mem_free_min_15m_mb,
            "cpu_count": payload.cpu_count,
            "cpu_pct": payload.cpu_pct,
            "cpu_peak": payload.cpu_pct_peak_15m,
            "disk_total": payload.disk_total_mb,
            "disk_busy": payload.disk_busy_pct,
            "os": payload.os,
            "host_label": payload.host_label,
            "reporter_version": payload.reporter_version,
        })).one()
    _log.info("box_health.reported", connection_id=connection_id)
    return {"reported_at": row.reported_at.isoformat()}


#: SW-77b. The read. The org is the bound tenant, and the policy of the table
#: checks it again. ``:all`` is true only for a holder of ``data:org:read``.
#: ``:now`` is ``NULL`` in production, so the database clock that stamped
#: ``reported_at`` decides "offline". A test passes a fixed clock.
_MACHINES_SQL = """
SELECT CAST(connection_id AS text) AS connection_id, member_email, reported_at,
       reported_at < COALESCE(CAST(:now AS timestamptz), now())
                     - CAST(:offline_s AS integer) * interval '1 second' AS offline,
       mem_free_mb, disk_free_mb, load_1m, sessions, sign_in_state, account_state,
       quota_state, ci_lane_busy, leases, idle_counts, mem_total_mb,
       mem_free_min_15m_mb, cpu_count, cpu_pct, cpu_pct_peak_15m, disk_total_mb,
       disk_busy_pct, os, host_label, reporter_version
  FROM agent_box_health
 WHERE organization_id = CAST(:org AS uuid)
   AND (CAST(:all AS boolean) OR member_email = :member)
 ORDER BY reported_at DESC, connection_id
 LIMIT :cap
"""

#: SW-77b. The fixed clock of a test, or ``None`` for the database clock.
_fixed_now: datetime | None = None


def _number(value: Any) -> float | None:
    """A NUMERIC column as a float, or ``None``."""
    return None if value is None else float(value)


def _machine(row: Any) -> dict[str, Any]:
    """One row of the read. Each value is untrusted display data of the box.
    ``account_note`` stays out (see the module text). MCAP-1 adds the
    capacity fields, and each is ``None`` when the box sent none."""
    return {
        "connection_id": row.connection_id,
        "member_email": row.member_email,
        "reported_at": row.reported_at.isoformat(),
        "offline": bool(row.offline),
        "mem_free_mb": row.mem_free_mb,
        "disk_free_mb": row.disk_free_mb,
        "load_1m": _number(row.load_1m),
        "sessions": row.sessions,
        "sign_in_state": row.sign_in_state,
        "account_state": row.account_state,
        "quota_state": row.quota_state,
        "ci_lane_busy": row.ci_lane_busy,
        "leases": dict(row.leases or {}),
        "idle_counts": dict(row.idle_counts or {}),
        "mem_total_mb": row.mem_total_mb,
        "mem_free_min_15m_mb": row.mem_free_min_15m_mb,
        "cpu_count": row.cpu_count,
        "cpu_pct": _number(row.cpu_pct),
        "cpu_pct_peak_15m": _number(row.cpu_pct_peak_15m),
        "disk_total_mb": row.disk_total_mb,
        "disk_busy_pct": _number(row.disk_busy_pct),
        "os": row.os,
        "host_label": row.host_label,
        "reporter_version": row.reporter_version,
    }


@machines_router.get("")
async def list_agent_machines(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The machine record that the caller may see (SW-77b). A member sees the
    boxes of the member's own connections, and a holder of ``data:org:read``
    sees every box of the organization. The tenant and the member come from
    the session, never from request input (R5)."""
    member = str(user.email or "").strip().lower()
    everyone = bool(user.has_permission(_ORG_READ))
    if not member and not everyone:
        return {"machines": [], "offline_after_s": agent_oauth.BOX_OFFLINE_AFTER_S,
                "truncated": False}
    cap = agent_oauth.BOX_MACHINES_MAX
    async with _tenant_session() as db:
        rows = (await db.execute(text(_MACHINES_SQL), {
            "org": str(current_tenant()),
            "all": everyone,
            "member": member,
            "now": _fixed_now,
            "offline_s": agent_oauth.BOX_OFFLINE_AFTER_S,
            "cap": cap + 1,
        })).all()
    return {
        "machines": [_machine(r) for r in rows[:cap]],
        "offline_after_s": agent_oauth.BOX_OFFLINE_AFTER_S,
        "truncated": len(rows) > cap,
    }


__all__ = [
    "BoxHealthIn",
    "IdleCount",
    "list_agent_machines",
    "machines_router",
    "report_box_health",
    "require_box_health",
    "router",
]
