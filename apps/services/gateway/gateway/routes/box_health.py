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

**Room for N (MCAP-4, ``agent_coordination.md`` §3.12.19).** Each row of the
read holds ``room_for`` (an int or null) and ``room_limit`` (the limit that
binds). ``acb_common.capacity_advice.machine_room`` computes both, once, on
the server. No client copies the formula. Fence:
``tests/unit/test_capacity_advice.py`` and ``test_agent_box_health_r8.py``.

**The limits (LIMIT-1b, ``agent_coordination.md`` §3.12.20).** A report may
hold ``limits``: the Claude capacity that the machine ran out of. Each item
holds a kind, the time it started, the time it resets, a masked account and
the lanes that stopped (``BoxLimitIn``). ``AGENT_LIMIT_ALERTS_ORGS``
(``agent_oauth.limit_alerts_allowed``) gates the whole part. Off, each write
sets the three limit columns to NULL. On, a report with ``limits`` stores
the list and sets ``limits_at``, and a report without it keeps all three.
FLEET-3 (task 5083) adds the kind ``signed_out`` and its optional item key
``sign_in`` (``claude``, ``metorite``). It has its own bell and "back" texts.

**The last switch (FLEET-9, ``agent_coordination.md`` §3.14 rule F7).** Each
row of the read holds ``last_switch``: ``None``, or the newest switch record
of a ``report_job`` of kind ``account_switch``. The record must be of the
same organization and the same member, and its ``switch_box`` must equal the
``host_label`` of the machine after trim and lower case. This module writes
no switch and never writes ``agent_box_health`` for one.

**One bell for each incident.** An incident is a kind with its ``since``.
The write order holds it under two concurrent first reports: the upsert,
then ``SELECT ... FOR UPDATE``, then the compare, then the UPDATE, and the
bell in the same transaction. The recipients are the member of the box and
the admins of ``gateway.provider_alerts.recipients``. That helper opens its
own sessions, so the route calls it BEFORE the write session. It calls it
only when a bell may be due (:func:`bells_due`, from a read with no lock): a
kind is new, gone or has a new ``since``, or a kind waits on its "back" bell.
A repeat report calls it zero times. The actor is
:data:`LIMIT_ACTOR`, so no recipient drops out as the actor. Each recipient
gets the bell on the first task of the matched runs that the recipient can
see (``notifications.deliverable``). A kind goes into ``limits_notified``
only when one recipient got its bell. A kind that leaves the list sends one
"back" bell and leaves ``limits_notified``.

**The accounts (FLEET-8, ``agent_coordination.md`` §3.14 rules F2 to F4).**
A report may hold ``accounts``: the provider logins on the machine, from
``hub status --json`` of claude-hub (``BoxAccountIn``). An account is keyed
by its 12-hex hub id, never by an address (owner, answer 79b874eb,
2026-12-06). Each item holds the provider, the plan, the live mark, two use
percents, two reset times and a closed word for a usage error. No item holds
a token or an address. ``agent_oauth.box_accounts_ok`` is the ONE rule, and
the edge calls it too. A report with ``accounts`` stores the list, sorted by
id, and sets ``accounts_at`` in the transaction of the upsert. A report
without it (or with null) keeps both. An empty list means no account. The
read returns ``accounts_at``, and ``accounts`` only while ``accounts_at`` is
at most ``agent_oauth.BOX_LIMIT_FRESH_S`` old, else null. The use percents
go stale as the limits do, and a box that stops to send the list must not
show an old use as the use of now. The flag of the route gates it, with no
flag of its own. A refused body is a 422 that never echoes its input.

**The initial and the person-only gate (FORGE-W10b, task 6154,
``metorite_forge.md`` §14.2).** An account item may hold ``initial``: one
lower-case letter or digit, the first character of the address
(``agent_oauth.BOX_ACCOUNT_INITIAL_PATTERN``). It is not a name and holds no
domain. An old reporter sends no key, and the read gives null. The
``initial`` is person-only always: with no flag, the read sets it to null in
each account item of a row whose ``member_email`` is not the address of the
caller (lower case, from the session, never from request input). An empty
address matches no row. ``AGENT_ACCOUNT_PRIVACY_ORGS``
(``agent_oauth.account_privacy_allowed``) gates the rest of the person-only
rule (owner, answer c6f2201f, 2026-12-13). On, the read also sets
``accounts`` and ``accounts_at`` to null on such a row, and the masked names
``from`` and ``to`` of ``last_switch`` and ``account_masked`` of each
``limits`` item. This applies to a holder of ``data:org:read`` too. The time,
the test and the state of the switch and the other keys of each limit stay,
so the caller still sees the machine and its stop state. Off, only the
``initial`` changes.
:func:`list_agent_machines` is the one place that applies it to a read, and
each other reader calls it (``foreman_map``, ``capacity_advice_map``,
``shell/feed`` and the edge tool ``list_agent_machines``). The limit bell is
the one place that applies it to a write. On, :func:`_bell` gives each
recipient who is not the person of the machine a text with no account name
(:func:`_bell_text` with ``named=False``). The machine, the kind, the reset
time and the stop words stay. Off, each bell is the same as before.

**The Foreman (FORGE-4a, ``metorite_forge.md`` §4.2).** :func:`store_report`
is the one write of the record. ``report_box_health`` and the call of the
Foreman (``routes/foreman_sync.py``) both use it. Only the second passes a
:class:`ForemanSeen`, so only it writes ``foreman_version``, ``agents``,
``folders`` and ``foreman_seen_at``. A seat of the Forge (:func:`is_seat`) is
a record with a ``foreman_seen_at``. ``reported_at`` does not prove a Foreman,
because the health runner writes it too.

Fence: ``tests/unit/test_agent_box_health_r8.py`` (R8, two orgs), and
``tests/unit/test_agent_limit_alerts_r8.py`` (R8) for the limits.
``tests/unit/test_agent_box_health_no_secret.py`` holds F2 to F4.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from acb_auth import UserContext, agent_oauth, get_current_user, require_feature_router
from acb_common import get_logger
from acb_common.brand import product_name
from acb_common.capacity_advice import machine_of, machine_room
from acb_common.db import current_tenant
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from gateway.db import tenant_session as _tenant_session
from gateway.routes.projects import limit_pause
from gateway.routes.projects.forge_checks import CLI_KEY_PATTERN, forge_cli_allowed
from gateway.routes.projects.notifications import deliverable, excerpt_of, notify
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    ValidationInfo,
    field_validator,
    model_validator,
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


#: FLEET-8. The keys of a 422 error item that this route sends back. The
#: ``input`` and the ``ctx`` are left out, so a refused value (an account, a
#: note) never comes back in the answer.
_ERROR_KEYS: tuple[str, ...] = ("type", "loc", "msg")


class _NoEchoRoute(APIRoute):
    """FLEET-8. The route class of the write: a 422 of the body keeps
    :data:`_ERROR_KEYS` only. The body stays a typed :class:`BoxHealthIn`,
    so the docs and the edge fence of rule 4 still read its fields."""

    def get_route_handler(self) -> Any:
        handler = super().get_route_handler()

        async def run(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                raise RequestValidationError([
                    {key: error[key] for key in _ERROR_KEYS if key in error}
                    for error in exc.errors()]) from None

        return run


#: The flag first, so a dark route answers 404 for every caller. Then the
#: feature gate of the Projects router, as the other agent routes have.
router = APIRouter(
    prefix=agent_oauth.BOX_HEALTH_ROUTE, tags=["agent-box-health"],
    dependencies=[Depends(require_box_health), require_feature_router("projects")],
    route_class=_NoEchoRoute,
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


_ACCOUNT_MASKED = re.compile(agent_oauth.BOX_ACCOUNT_MASKED_PATTERN)


def limit_time(value: str) -> datetime:
    """LIMIT-1b. The time of a limit in UTC, else ``ValueError`` (a 422 in
    the model). ``agent_oauth.box_limit_time`` holds the rule, and a time
    with no UTC time near the edge of the calendar is a 422 too."""
    return agent_oauth.box_limit_time(value)


class BoxLimitIn(BaseModel):
    """LIMIT-1b. One open limit of the box (§3.12.20). ⚠️ ``extra="forbid"``.
    Each value is untrusted display data of the box: no raw address, no
    token and no error text (rule 3)."""

    model_config = ConfigDict(extra="forbid")

    kind: StrictStr
    since: StrictStr
    resets_at: StrictStr | None = None
    account_masked: StrictStr | None = None
    lanes: list[StrictStr] = Field(max_length=agent_oauth.BOX_LIMIT_LANES_MAX)
    # FLEET-3 (task 5083): the sign-ins of a `signed_out` item. Only that
    # kind takes the key (:meth:`_sign_in_kind`).
    sign_in: list[StrictStr] | None = Field(
        default=None, min_length=1, max_length=len(agent_oauth.BOX_LIMIT_SIGN_INS))

    @field_validator("kind")
    @classmethod
    def _kind(cls, value: str) -> str:
        return _closed(value, agent_oauth.BOX_LIMIT_KINDS, "kind")

    @field_validator("sign_in")
    @classmethod
    def _sign_in(cls, value: list[str] | None) -> list[str] | None:
        """FLEET-3. Each sign-in is a word of ``BOX_LIMIT_SIGN_INS``, once.
        The stored list is sorted."""
        if value is None:
            return None
        for word in value:
            _closed(word, agent_oauth.BOX_LIMIT_SIGN_INS, "sign_in")
        if len(set(value)) != len(value):
            raise ValueError("sign_in holds a word twice")
        return sorted(value)

    @model_validator(mode="after")
    def _sign_in_kind(self) -> BoxLimitIn:
        """FLEET-3. Only a `signed_out` item holds `sign_in`."""
        if self.sign_in is not None and self.kind != agent_oauth.BOX_LIMIT_SIGNED_OUT:
            raise ValueError("only a signed_out limit holds sign_in")
        return self

    @field_validator("since", "resets_at")
    @classmethod
    def _time(cls, value: str | None) -> str | None:
        return None if value is None else limit_time(value).isoformat()

    @field_validator("account_masked")
    @classmethod
    def _masked(cls, value: str | None) -> str | None:
        if value is not None and not _ACCOUNT_MASKED.fullmatch(value):
            raise ValueError("account_masked is not a masked address")
        return value

    @field_validator("lanes")
    @classmethod
    def _lanes(cls, value: list[str]) -> list[str]:
        """Each lane takes the rule of ``host_label``: 1 to 40 characters and
        no control or format character. A lane also refuses ``@``
        (``agent_oauth.box_lane_refused``)."""
        for lane in value:
            if (not 1 <= len(lane) <= agent_oauth.BOX_LIMIT_LANE_MAX
                    or agent_oauth.box_lane_refused(lane)):
                raise ValueError("a lane is not a valid label")
        return value


class BoxAccountIn(BaseModel):
    """FLEET-8. One account of the box (§3.14). ⚠️ ``extra="forbid"``. The
    keys are ``agent_oauth.BOX_ACCOUNT_KEYS``, and
    ``agent_oauth.box_accounts_ok`` checks each value first (the ``accounts``
    validator of :class:`BoxHealthIn`). No key holds a token or an address."""

    model_config = ConfigDict(extra="forbid")

    id: StrictStr
    provider: StrictStr
    plan: StrictStr | None = None
    live: StrictBool
    session_pct: float | None = Field(default=None, ge=0, le=agent_oauth.BOX_PCT_MAX,
                                      allow_inf_nan=False)
    session_resets_at: StrictStr | None = None
    weekly_pct: float | None = Field(default=None, ge=0, le=agent_oauth.BOX_PCT_MAX,
                                     allow_inf_nan=False)
    weekly_resets_at: StrictStr | None = None
    usage_error: StrictStr | None = None
    # FORGE-W10b: one lower-case letter or digit, or null. The ``accounts``
    # validator of the body checks it first (``box_accounts_ok``).
    initial: StrictStr | None = None

    @field_validator(*agent_oauth.BOX_ACCOUNT_TIME_KEYS)
    @classmethod
    def _time(cls, value: str | None) -> str | None:
        """A reset time is stored in UTC, as a limit time is."""
        return None if value is None else limit_time(value).isoformat()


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
    # LIMIT-1b: the open limits. Absent (or null) means unknown, and the
    # stored state does not change. An empty list means no limit.
    limits: list[BoxLimitIn] | None = Field(default=None,
                                            max_length=agent_oauth.BOX_LIMITS_MAX)
    # FLEET-8: the accounts of the box. Absent (or null) means unknown, and
    # the stored list does not change. An empty list means no account.
    accounts: list[BoxAccountIn] | None = None

    @field_validator("accounts", mode="before")
    @classmethod
    def _accounts(cls, value: Any) -> Any:
        """FLEET-8. The ONE rule of the edge and the route
        (``agent_oauth.box_accounts_ok``), before each item is parsed. The
        text names no value, so the 422 echoes nothing."""
        if not agent_oauth.box_accounts_ok(value):
            raise ValueError("accounts holds a value that is not valid")
        return value

    @field_validator("limits")
    @classmethod
    def _distinct_kinds(cls, value: list[BoxLimitIn] | None) -> list[BoxLimitIn] | None:
        """Each item has a distinct kind."""
        if value is not None and len({item.kind for item in value}) != len(value):
            raise ValueError("limits holds a kind twice")
        return value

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
RETURNING reported_at, host_label
"""


def _keep_omitted(payload: BoxHealthIn) -> str:
    """FORGE-4a. :data:`_UPSERT_SQL` for the call of the Foreman. A health
    field that the report omits, or sends as null, keeps its stored value:
    the health runner of the machine may use the same connection. It only
    takes whole assignments out of the constant, so no value enters the SQL."""
    sent = {name for name in payload.model_fields_set if getattr(payload, name) is not None}
    head, rest = _UPSERT_SQL.split("DO UPDATE SET")
    sets, tail = rest.split("RETURNING")
    keep = [part for part in sets.split(",")
            if part.split("=")[0].strip() in {"member_email", "reported_at"} | sent]
    return f"{head}DO UPDATE SET{','.join(keep)}\nRETURNING{tail}"


#: LIMIT-1b. The author of a limit bell. ``notify`` drops only the actor and
#: each ``agent:`` recipient, and no member address starts with ``agent:``.
LIMIT_ACTOR = "agent:box-health"
#: LIMIT-1b. The bell kind: "I am telling you so, once, on purpose" (WS-27bk),
#: as the sweep of SW-10a uses it. No CHECK changes.
LIMIT_BELL_KIND = "nudge"

#: LIMIT-1b. The stored limits of one box, with no lock: the read before the
#: write session, which decides if the route asks for the recipients.
_STORED_LIMITS_SQL = """
SELECT limits, limits_notified
  FROM agent_box_health
 WHERE organization_id = CAST(:org AS uuid) AND connection_id = CAST(:connection_id AS uuid)
"""

#: LIMIT-1b. The lock of the row after the upsert. A second first report
#: waits here, then reads the ``limits_notified`` that the first one wrote.
#: ``db_now`` is the clock of the database, for ``seen_at``.
_LOCK_LIMITS_SQL = """
SELECT limits, limits_notified, now() AS db_now
  FROM agent_box_health
 WHERE organization_id = CAST(:org AS uuid) AND connection_id = CAST(:connection_id AS uuid)
   FOR UPDATE
"""

#: LIMIT-1b. The store of a report that holds ``limits``.
_SET_LIMITS_SQL = """
UPDATE agent_box_health
   SET limits = CAST(:limits AS jsonb), limits_at = now(),
       limits_notified = CAST(:notified AS jsonb)
 WHERE organization_id = CAST(:org AS uuid) AND connection_id = CAST(:connection_id AS uuid)
"""

#: LIMIT-1b. While the flag does not hold the org, each write clears the
#: three columns.
_CLEAR_LIMITS_SQL = """
UPDATE agent_box_health
   SET limits = NULL, limits_at = NULL, limits_notified = NULL
 WHERE organization_id = CAST(:org AS uuid) AND connection_id = CAST(:connection_id AS uuid)
   AND (limits IS NOT NULL OR limits_at IS NOT NULL OR limits_notified IS NOT NULL)
"""


#: FLEET-8. The store of a report that holds ``accounts``, in the
#: transaction of the upsert.
_SET_ACCOUNTS_SQL = """
UPDATE agent_box_health
   SET accounts = CAST(:accounts AS jsonb), accounts_at = now()
 WHERE organization_id = CAST(:org AS uuid) AND connection_id = CAST(:connection_id AS uuid)
"""


def _accounts_of(payload: BoxHealthIn) -> list[dict[str, Any]] | None:
    """FLEET-8. The accounts of a report as stored: sorted by id, with the
    keys of ``agent_oauth.BOX_ACCOUNT_KEYS`` only. ``None`` when the report
    holds no ``accounts``."""
    if payload.accounts is None:
        return None
    return [{key: getattr(item, key) for key in agent_oauth.BOX_ACCOUNT_KEYS}
            for item in sorted(payload.accounts, key=lambda one: one.id)]


def _limits_of(payload: BoxHealthIn) -> list[dict[str, Any]] | None:
    """The limits of a report as stored, sorted by kind, each lane once.
    ``None`` when the report holds no ``limits``."""
    if payload.limits is None:
        return None
    out = []
    for item in sorted(payload.limits, key=lambda one: one.kind):
        lanes = list(dict.fromkeys(item.lanes))
        stored: dict[str, Any] = {
            "kind": item.kind, "since": item.since, "resets_at": item.resets_at,
            "account_masked": item.account_masked, "lanes": lanes}
        if item.sign_in is not None:  # FLEET-3: a signed_out item only
            stored["sign_in"] = item.sign_in
        out.append(stored)
    return out


#: LIMIT-1b. The server key of a stored limit item: when the server first
#: stored that kind, by its own clock. The read never shows it
#: (:func:`_limits_out` keeps ``BOX_LIMIT_KEYS`` only). The sweep reads it,
#: so a bad or future ``since`` of the box cannot stretch the skip of rule 8
#: (``limit_pause.paused_limit_sql``).
LIMIT_SEEN_KEY = "seen_at"


def _seen_at(old: Any, now: datetime) -> str:
    """The ``seen_at`` of one kind: the stored one when it is a good time,
    else *now*. The key is the kind alone, so a box that moves ``since``
    on each report keeps the first time that the server saw."""
    if isinstance(old, str):
        try:
            return limit_time(old).isoformat()
        except ValueError:
            pass
    return now.astimezone(UTC).isoformat()


def _notified_of(value: Any) -> dict[str, str]:
    """``limits_notified`` as ``{kind: since}``, with the known kinds only."""
    if not isinstance(value, dict):
        return {}
    return {k: v for k, v in value.items()
            if k in agent_oauth.BOX_LIMIT_KINDS and isinstance(v, str)}


#: LIMIT-1b (F3). The key of ``limits_notified`` that holds the lanes of a
#: kind that left with no "back" bell yet, as ``{kind: [lane, ...]}``. The
#: stored ``limits`` no longer holds that kind, so the later "back" bell
#: reads its lanes here. It is not a kind, so :func:`_notified_of` skips it.
LIMIT_HELD_LANES_KEY = "held_lanes"


def _held_lanes(value: Any) -> dict[str, list[str]]:
    """The held lanes of ``limits_notified``, with the known kinds only."""
    held = value.get(LIMIT_HELD_LANES_KEY) if isinstance(value, dict) else None
    if not isinstance(held, dict):
        return {}
    return {k: [lane for lane in v if isinstance(lane, str)] for k, v in held.items()
            if k in agent_oauth.BOX_LIMIT_KINDS and isinstance(v, list)}


def bells_due(notified: dict[str, str], limits: list[dict[str, Any]]) -> bool:
    """LIMIT-1b (review P2 a). True when a report may send a bell: a kind of
    *limits* is not in *notified* or has a new ``since``, or a kind of
    *notified* is not in *limits*. That last case is a kind that is gone, and
    also a kind that still waits on its "back" bell (F3). False on a repeat
    report, so the route asks for no recipients."""
    open_now = {item["kind"]: item["since"] for item in limits}
    if any(notified.get(kind) != since for kind, since in open_now.items()):
        return True
    return bool(set(notified) - set(open_now))


async def _stored_notified(org: str, connection_id: str) -> dict[str, str]:
    """The ``limits_notified`` of the stored row, in a session of its own and
    with no lock. Only :func:`bells_due` reads it. The locked read of
    :func:`_store_limits` still decides each bell."""
    async with _tenant_session() as db:
        row = (await db.execute(text(_STORED_LIMITS_SQL), {
            "org": org, "connection_id": connection_id})).fetchone()
    return _notified_of(row.limits_notified) if row is not None else {}


async def _limit_admins(org: str) -> list[str] | None:
    """The admins of *org* (``provider_alerts.recipients``), or ``None`` on a
    fault. That helper opens its own sessions, so the route calls this
    BEFORE its write session. A fault sends no bell and keeps
    ``limits_notified``, so a later report tries again."""
    from gateway import provider_alerts

    try:
        return await provider_alerts.recipients(org)
    except Exception as exc:  # a fault never fails the report
        _log.warning("box_health.limit_admins_failed", error=type(exc).__name__)
        return None


def _bell_text(item: dict[str, Any], machine: str, *, named: bool = True) -> str:
    """The excerpt of the bell of an open limit. Server text and the display
    data of the box, never an error text. FORGE-W10b: with *named* false, the
    text holds no account name. It is the text for each recipient who is not
    the person of the machine while ``AGENT_ACCOUNT_PRIVACY_ORGS`` holds the
    org (:func:`_bell`). The stop and reset words stay."""
    account = (item.get("account_masked") or "an unknown account") if named else None
    if item["kind"] == agent_oauth.BOX_LIMIT_SIGNED_OUT:
        return _signed_out_text(item, account, machine)
    if item["kind"] == "api_credits" and account is None:
        words = f"The API credits on {machine} ran out."
    elif item["kind"] == "api_credits":
        words = f"The API credits of {account} ran out on {machine}."
    elif account is None:
        words = f"The Claude subscription on {machine} reached its limit."
    else:
        words = f"The Claude subscription of {account} reached its limit on {machine}."
    resets = item.get("resets_at")
    if resets:
        words += f" It resets at {limit_time(resets).strftime('%H:%M')} UTC."
    return words + " The agents of its lanes wait."


def _signed_out_text(item: dict[str, Any], account: str | None, machine: str) -> str:
    """FLEET-3. The excerpt of the bell of a `signed_out` limit. It names
    each sign-in that is gone. It has no reset time, because a person must
    sign in again. FORGE-W10b: a *account* of ``None`` gives the text with no
    account name."""
    sign_in = item.get("sign_in") or []
    words = []
    if "claude" in sign_in and account is None:
        words.append(f"The Claude login on {machine} expired.")
    elif "claude" in sign_in:
        words.append(f"The Claude login of {account} expired on {machine}.")
    if "metorite" in sign_in:
        words.append(f"The {product_name()} sign-in of a lane on {machine} is gone.")
    if not words:
        words.append(f"A sign-in on {machine} is gone.")
    return " ".join(words) + " A person must sign in again. The agents of its lanes wait."


def _back_text(kind: str, machine: str) -> str:
    """The excerpt of the "back" bell of a recovery."""
    if kind == agent_oauth.BOX_LIMIT_SIGNED_OUT:
        return f"{machine} is signed in again. The agents of its lanes can go on."
    what = "API credits" if kind == "api_credits" else "Claude capacity"
    return f"{machine} has {what} again. The agents of its lanes can go on."


async def _bell(
    db: Any, people: list[str], tasks: list[str], excerpt: str,
    *, member: str = "", unnamed: str | None = None,
) -> int:
    """One bell for each of *people*, on the first task of *tasks* that the
    person can see (``deliverable``). Returns how many got it. FORGE-W10b:
    with *unnamed* set, each recipient who is not *member* (lower case, and
    an empty *member* matches nobody) gets *unnamed*, and *member* gets
    *excerpt*."""
    got = 0
    for who in people:
        mine = _is_mine({"member_email": member}, str(who or "").strip().lower())
        words = excerpt if unnamed is None or mine else unnamed
        for task_id in tasks:
            if await deliverable(db, [who], task_id):
                sent = await notify(db, recipients=[who], kind=LIMIT_BELL_KIND,
                                    task_id=task_id, actor_id=LIMIT_ACTOR,
                                    excerpt=excerpt_of(words))
                got += len(sent["notified"])
                break
    return got


async def _store_limits(
    db: Any, *, org: str, connection_id: str, member: str, host: str | None,
    limits: list[dict[str, Any]], admins: list[str] | None, need: bool,
) -> None:
    """Lock the row, compare, store, and send the bells, in the write
    transaction. *admins* is ``None`` after a fault of the recipient read."""
    keys = {"org": org, "connection_id": connection_id}
    locked = (await db.execute(text(_LOCK_LIMITS_SQL), keys)).one()
    old = _notified_of(locked.limits_notified)
    held = _held_lanes(locked.limits_notified)
    old_limits = {i.get("kind"): i for i in (locked.limits or []) if isinstance(i, dict)}

    def lanes_of(kind: str) -> list[str]:
        # The lanes of a kind that leaves: the stored limit, else the held lanes.
        return list(old_limits.get(kind, {}).get("lanes") or held.get(kind) or [])

    now_open = {item["kind"]: item for item in limits}
    notified = {k: v for k, v in old.items() if k in now_open}
    if not need or admins is None:
        # F3: `need` comes from a read with no lock, so a parallel report may
        # have written `limits_notified` after it. With no recipients, each
        # kind stays, also a kind that leaves. A later report then sends its
        # "back" bell. A fault of the recipient read keeps it the same way.
        notified = dict(old)
    else:
        people = sorted({member, *(a.strip().lower() for a in admins)})
        machine = host or "a machine"
        # FORGE-W10b: with the privacy flag on, only the person of the
        # machine reads its account name in the bell.
        person_only = agent_oauth.account_privacy_allowed(org)
        for kind, item in now_open.items():
            if old.get(kind) == item["since"]:
                continue
            tasks = await limit_pause.limit_runs(
                db, org=org, member=member, host=host,
                lanes_json=json.dumps(item["lanes"]), recent=False)
            unnamed = _bell_text(item, machine, named=False) if person_only else None
            got = await _bell(db, people, tasks, _bell_text(item, machine),
                              member=member, unnamed=unnamed)
            if got:
                notified[kind] = item["since"]
            else:
                _log.info("box_health.limit_bell_unsent", kind=kind, tasks=len(tasks))
        for kind in sorted(set(old) - set(now_open)):
            lanes = lanes_of(kind)
            tasks = await limit_pause.limit_runs(
                db, org=org, member=member, host=host,
                lanes_json=json.dumps(lanes), recent=True)
            got = await _bell(db, people, tasks, _back_text(kind, machine))
            _log.info("box_health.limit_back", kind=kind, notified=got)
    # A kind that stays notified with no open limit keeps its lanes for its
    # later "back" bell (F3).
    keep: dict[str, Any] = {k: lanes_of(k) for k in sorted(set(notified) - set(now_open))}
    out: dict[str, Any] = {**notified, LIMIT_HELD_LANES_KEY: keep} if keep else dict(notified)
    stored = [{**item, LIMIT_SEEN_KEY: _seen_at(
        old_limits.get(item["kind"], {}).get(LIMIT_SEEN_KEY), locked.db_now)}
        for item in limits]
    await db.execute(text(_SET_LIMITS_SQL), {
        **keys, "limits": json.dumps(stored), "notified": json.dumps(out)})


@dataclass(frozen=True)
class ForemanSeen:
    """FORGE-4a. The part of a Foreman's report that the record keeps. Each
    value is untrusted display data. ``agents`` and ``folders`` are lists of
    plain objects that the body model of ``foreman_sync.py`` checked."""

    version: str
    agents: list[dict[str, Any]]
    folders: list[dict[str, Any]]


#: FORGE-4a. The Foreman columns, in the transaction of the upsert. The
#: database clock stamps ``foreman_seen_at``, never a time of the machine.
_SET_FOREMAN_SQL = """
UPDATE agent_box_health
   SET foreman_version = :version, agents = CAST(:agents AS jsonb),
       folders = CAST(:folders AS jsonb), foreman_seen_at = now()
 WHERE organization_id = CAST(:org AS uuid) AND connection_id = CAST(:connection_id AS uuid)
"""


async def store_report(
    payload: BoxHealthIn, *, connection_id: str, member: str,
    foreman: ForemanSeen | None = None,
) -> datetime:
    """The ONE write of the machine record, in one transaction of its own.
    It returns ``reported_at``. *connection_id* and *member* come from
    :func:`_box_caller`, and the organization is the bound tenant (R5).

    FORGE-4a: only the call of the Foreman passes *foreman*. A health report
    leaves the four Foreman columns as they are, and it replaces each health
    value. The call of the Foreman keeps the ones that it omits
    (:func:`_keep_omitted`)."""
    accounts = _accounts_of(payload)
    idle = {key: payload.idle_counts[key].model_dump()
            for key in agent_oauth.BOX_IDLE_KEYS if key in payload.idle_counts}
    org = str(current_tenant())
    # LIMIT-1b: the recipients come BEFORE the write session, because
    # `provider_alerts.recipients` opens sessions of its own.
    limits_on = agent_oauth.limit_alerts_allowed(org)
    limits = _limits_of(payload) if limits_on else None
    # Review P2 a: a repeat report (the same kinds with the same `since`, and
    # no kind that waits on a "back" bell) asks for no recipients.
    need = limits is not None and bells_due(
        await _stored_notified(org, connection_id), limits)
    admins = await _limit_admins(org) if need else []
    async with _tenant_session() as db:
        upsert = _UPSERT_SQL if foreman is None else _keep_omitted(payload)
        row = (await db.execute(text(upsert), {
            "org": org,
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
        if not limits_on:
            await db.execute(text(_CLEAR_LIMITS_SQL), {
                "org": org, "connection_id": connection_id})
        elif limits is not None:
            await _store_limits(db, org=org, connection_id=connection_id, member=member,
                                host=row.host_label, limits=limits, admins=admins,
                                need=need)
        if accounts is not None:
            await db.execute(text(_SET_ACCOUNTS_SQL), {
                "org": org, "connection_id": connection_id,
                "accounts": json.dumps(accounts)})
        if foreman is not None:
            await db.execute(text(_SET_FOREMAN_SQL), {
                "org": org, "connection_id": connection_id,
                "version": foreman.version, "agents": json.dumps(foreman.agents),
                "folders": json.dumps(foreman.folders)})
    _log.info("box_health.reported", connection_id=connection_id)
    return row.reported_at


@router.post("", status_code=200)
async def report_box_health(
    payload: BoxHealthIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Store the report of the calling box. 403 for any other caller. A 422
    echoes no input (:class:`_NoEchoRoute`)."""
    connection_id, member = _box_caller(user)
    reported_at = await store_report(payload, connection_id=connection_id, member=member)
    return {"reported_at": reported_at.isoformat()}


#: SW-77b. The read. The org is the bound tenant, and the policy of the table
#: checks it again. ``:all`` is true only for a holder of ``data:org:read``.
#: ``:now`` is ``NULL`` in production, so the database clock that stamped
#: ``reported_at`` decides "offline". A test passes a fixed clock.
#:
#: FLEET-9 (``agent_coordination.md`` §3.14 rule F7): ``last_switch`` is the
#: newest switch record (migration ``agent_run_account_switch``) of the same
#: organization and the same member whose ``switch_box`` equals the label of
#: the machine after trim and lower case. The read finds a record by
#: ``switch_box IS NOT NULL`` and never names the job kind. A record of
#: another member never shows on this machine.
_MACHINES_SQL = """
WITH last_switch AS (
  SELECT DISTINCT ON (s.member_email, lower(btrim(s.switch_box)))
         s.member_email, lower(btrim(s.switch_box)) AS box_key,
         s.ended_at AS switch_at, s.switch_from, s.switch_to, s.switch_test,
         s.status AS switch_status
    FROM pm_agent_runs s
   WHERE s.organization_id = CAST(:org AS uuid)
     AND s.switch_box IS NOT NULL
     AND (CAST(:all AS boolean) OR s.member_email = :member)
   ORDER BY s.member_email, lower(btrim(s.switch_box)),
            s.ended_at DESC NULLS LAST, s.id DESC
)
SELECT CAST(h.connection_id AS text) AS connection_id, h.member_email, h.reported_at,
       h.reported_at < COALESCE(CAST(:now AS timestamptz), now())
                       - CAST(:offline_s AS integer) * interval '1 second' AS offline,
       h.mem_free_mb, h.disk_free_mb, h.load_1m, h.sessions, h.sign_in_state,
       h.account_state, h.quota_state, h.ci_lane_busy, h.leases, h.idle_counts,
       h.mem_total_mb, h.mem_free_min_15m_mb, h.cpu_count, h.cpu_pct,
       h.cpu_pct_peak_15m, h.disk_total_mb, h.disk_busy_pct, h.os, h.host_label,
       h.reporter_version, h.agents,
       CASE WHEN CAST(:limits_on AS boolean)
                 AND h.limits_at >= COALESCE(CAST(:now AS timestamptz), now())
                                    - CAST(:fresh_s AS integer) * interval '1 second'
            THEN h.limits END AS limits,
       CASE WHEN h.accounts_at >= COALESCE(CAST(:now AS timestamptz), now())
                                  - CAST(:fresh_s AS integer) * interval '1 second'
            THEN h.accounts END AS accounts,
       h.accounts_at,
       ls.switch_at, ls.switch_from, ls.switch_to, ls.switch_test, ls.switch_status
  FROM agent_box_health h
  LEFT JOIN last_switch ls
    ON ls.member_email = h.member_email
   AND ls.box_key = lower(btrim(h.host_label))
 WHERE h.organization_id = CAST(:org AS uuid)
   AND (CAST(:all AS boolean) OR h.member_email = :member)
 ORDER BY h.reported_at DESC NULLS LAST, h.connection_id
 LIMIT :cap
"""

#: FLEET-9. The run status of a final switch job, as the state of
#: ``last_switch`` (``agent_runs.JOB_STATUS``, read back).
_SWITCH_STATE: dict[str, str] = {"completed": "passed", "failed": "failed"}

#: SW-77b. The fixed clock of a test, or ``None`` for the database clock.
_fixed_now: datetime | None = None


#: FORGE-3 (task 5956, ``metorite_forge.md`` §5). The seat read of the person
#: check: the machine record of one connection of one member. The tenant arm
#: is FORCE RLS. It reads, and it writes nothing. The one channel stays here.
_MEMBER_SEAT_SQL = (
    "SELECT h.connection_id FROM agent_box_health h"
    " WHERE h.connection_id = CAST(:seat AS uuid)"
    "   AND lower(h.member_email) = :me"
)


async def member_has_seat(db: Any, me: str, seat: str) -> bool:
    """True when *seat* is a connection with a machine record of the member
    *me* (lower case, from the session). ``forge_checks.check_person`` asks it,
    so no other module names the table (SW-77a "One channel")."""
    row = (await db.execute(text(_MEMBER_SEAT_SQL), {"seat": seat, "me": me})).fetchone()
    return row is not None


#: FORGE-3b (task 6022). The seat read of the one start door: a machine
#: record of one connection, of any member of the bound org (FORCE RLS).
#: FORGE-4a: a machine that only reports its health is not a seat, because
#: nothing there takes an order. An old ``foreman_seen_at`` still counts: the
#: order then waits for its machine (§4.3 ``offline``).
_SEAT_SQL = (
    "SELECT h.connection_id FROM agent_box_health h"
    " WHERE h.connection_id = CAST(:seat AS uuid)"
    "   AND h.foreman_seen_at IS NOT NULL LIMIT 1"
)


async def is_seat(db: Any, seat: str) -> bool:
    """True when *seat* is a connection whose machine reported a Foreman, in
    the bound org. ``forge_checks.is_seat`` asks it (SW-77a "One channel")."""
    return (await db.execute(text(_SEAT_SQL), {"seat": seat})).fetchone() is not None


def _iso_or_none(value: Any) -> str | None:
    """A TIMESTAMPTZ column as an ISO time, or ``None``."""
    return value.isoformat() if isinstance(value, datetime) else None


def _number(value: Any) -> float | None:
    """A NUMERIC column as a float, or ``None``."""
    return None if value is None else float(value)


def _limits_out(value: Any) -> list[dict[str, Any]] | None:
    """LIMIT-1b. The stored limits of a box with the keys of
    ``agent_oauth.BOX_LIMIT_KEYS`` only, or ``None``."""
    if not isinstance(value, list):
        return None
    return [{key: item.get(key) for key in agent_oauth.BOX_LIMIT_KEYS}
            for item in value if isinstance(item, dict)]


def _accounts_out(value: Any) -> list[dict[str, Any]] | None:
    """FLEET-8. The stored accounts of a box with the keys of
    ``agent_oauth.BOX_ACCOUNT_KEYS`` only, or ``None``."""
    if not isinstance(value, list):
        return None
    return [{key: item.get(key) for key in agent_oauth.BOX_ACCOUNT_KEYS}
            for item in value if isinstance(item, dict)]


#: CLI-3a. The key of a CLI, and the number in its ``--version`` line.
_CLI_KEY_RE = re.compile(CLI_KEY_PATTERN)
_CLI_VERSION_RE = re.compile(r"\d+(?:\.\d+)+(?:-[0-9A-Za-z.]+)?")


def _cli_version(value: Any) -> str | None:
    """CLI-3a. The version of one CLI, or ``None``. A CLI prints a line such as
    ``2.1.357 (Claude Code)`` or ``codex-cli 0.40.0``, so the number is the
    answer. A line with no number stays as it is. Each control or format
    character becomes a space, and the text stops at
    ``agent_oauth.FOREMAN_VERSION_MAX``.

    An older Foreman cuts the whole line at that length, before this code. So a
    line of that length with no number, or with a number that reaches the cut,
    gives ``None``: a part of a number would read as another version."""
    if not isinstance(value, str):
        return None
    plain = "".join(" " if unicodedata.category(c).startswith("C") else c for c in value)
    plain = " ".join(plain.split())[:agent_oauth.FOREMAN_VERSION_MAX].strip()
    number = _CLI_VERSION_RE.search(plain)
    if len(value) >= agent_oauth.FOREMAN_VERSION_MAX and (
            number is None or not plain[number.end():].strip(".-+")):
        return None
    return number.group(0) if number else plain or None


def _clis_out(value: Any) -> list[dict[str, Any]] | None:
    """CLI-3a (``metorite_forge.md`` §20.5). The CLIs that the Foreman of a box
    reported (``agents``): the key and the version of each, one time for each
    key, at most ``FOREMAN_AGENTS_MAX``. ``None`` for no stored list."""
    if not isinstance(value, list):
        return None
    out: dict[str, dict[str, Any]] = {}
    for item in value:
        key = item.get("agent") if isinstance(item, dict) else None
        if isinstance(key, str) and _CLI_KEY_RE.fullmatch(key):
            out.setdefault(key, {"agent": key, "version": _cli_version(item.get("version"))})
    return list(out.values())[:agent_oauth.FOREMAN_AGENTS_MAX]


def _last_switch(row: Any) -> dict[str, Any] | None:
    """FLEET-9. The newest switch record of the machine of *row*, or
    ``None``: the time it ended, the masked names, the test and the state.
    Each value is display data that the orchestrator sent."""
    to = getattr(row, "switch_to", None)
    if to is None:
        return None
    at = getattr(row, "switch_at", None)
    return {
        "at": at.isoformat() if at is not None else None,
        "from": getattr(row, "switch_from", None),
        "to": to,
        "test": getattr(row, "switch_test", None),
        "state": _SWITCH_STATE.get(getattr(row, "switch_status", None) or ""),
    }


def _is_mine(machine: dict[str, Any], me: str) -> bool:
    """FORGE-W10b. True when *machine* is of the person *me*, the lower-case
    address of the session. An empty *me* matches no row, so each rule that
    asks fails closed."""
    return bool(me) and str(machine.get("member_email") or "").strip().lower() == me


def _no_initial(machine: dict[str, Any], me: str) -> dict[str, Any]:
    """FORGE-W10b. The rule with no flag: *machine* with ``initial`` set to
    ``None`` in each account item when the machine is not of *me*. Each other
    key of the row and of the item stays."""
    accounts = machine.get("accounts")
    if _is_mine(machine, me) or not isinstance(accounts, list):
        return machine
    return {**machine, "accounts": [{**item, "initial": None} for item in accounts]}


def _person_only(machine: dict[str, Any], me: str) -> dict[str, Any]:
    """FORGE-W10b. The rule of the flag: when *machine* is not of *me*, set
    ``accounts`` and ``accounts_at`` to ``None``, ``from`` and ``to`` of
    ``last_switch`` to ``None``, and ``account_masked`` of each ``limits``
    item to ``None``. The time, the test and the state of the switch stay,
    and so do the other keys of each limit, so the caller still sees the
    machine and its stop state."""
    if _is_mine(machine, me):
        return machine
    out = {**machine, "accounts": None, "accounts_at": None}
    switch = machine.get("last_switch")
    if isinstance(switch, dict):
        out["last_switch"] = {**switch, "from": None, "to": None}
    limits = machine.get("limits")
    if isinstance(limits, list):
        out["limits"] = [{**item, "account_masked": None} for item in limits]
    return out


def _machine(row: Any, limits_on: bool = False, clis_on: bool = False) -> dict[str, Any]:
    """One row of the read. Each value is untrusted display data of the box.
    ``account_note`` stays out (see the module text). MCAP-1 adds the
    capacity fields, and each is ``None`` when the box sent none. FLEET-9
    adds ``last_switch`` (:func:`_last_switch`). LIMIT-1b
    adds ``limits`` only while ``AGENT_LIMIT_ALERTS_ORGS`` holds the org
    (*limits_on*): the fresh open limits, or ``None`` for no fresh state. An
    empty list means no limit. Off, the key is absent, so a flag-off wire is
    unchanged. MCAP-4 adds ``room_for`` and ``room_limit``
    (``capacity_advice.machine_room``), computed here once for each row.
    FLEET-8 adds ``accounts`` (the fresh list, or ``None``) and
    ``accounts_at``, with no flag of their own. CLI-3a adds ``clis``
    (:func:`_clis_out`) only while ``FORGE_CLI_ORGS`` holds the org
    (*clis_on*). Off, the key is absent."""
    out = {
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
        # FLEET-9: the newest switch of this machine, or None.
        "last_switch": _last_switch(row),
        # FLEET-8: the fresh accounts of the box, or None, and when the
        # server stored the list.
        "accounts": _accounts_out(getattr(row, "accounts", None)),
        "accounts_at": _iso_or_none(getattr(row, "accounts_at", None)),
    }
    # MCAP-4: room for N more agents, from the ONE pure function.
    room = machine_room(machine_of(out))
    out["room_for"] = room.room_for
    out["room_limit"] = room.room_limit
    if limits_on:
        out["limits"] = _limits_out(getattr(row, "limits", None))
    if clis_on:
        out["clis"] = _clis_out(getattr(row, "agents", None))
    return out


@machines_router.get("")
async def list_agent_machines(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The machine record that the caller may see (SW-77b). A member sees the
    boxes of the member's own connections, and a holder of ``data:org:read``
    sees every box of the organization. The tenant and the member come from
    the session, never from request input (R5). FORGE-W10b: only the person
    of a machine reads the ``initial`` of its accounts, with no flag
    (:func:`_no_initial`). While ``AGENT_ACCOUNT_PRIVACY_ORGS`` holds the
    org, only that person also reads its ``accounts``, ``accounts_at`` and
    the account names of ``last_switch`` and ``limits``
    (:func:`_person_only`)."""
    member = str(user.email or "").strip().lower()
    everyone = bool(user.has_permission(_ORG_READ))
    if not member and not everyone:
        return {"machines": [], "offline_after_s": agent_oauth.BOX_OFFLINE_AFTER_S,
                "truncated": False}
    cap = agent_oauth.BOX_MACHINES_MAX
    org = str(current_tenant())
    limits_on = agent_oauth.limit_alerts_allowed(org)
    person_only = agent_oauth.account_privacy_allowed(org)
    clis_on = forge_cli_allowed(org)
    async with _tenant_session() as db:
        rows = (await db.execute(text(_MACHINES_SQL), {
            "org": org,
            "limits_on": limits_on,
            "fresh_s": agent_oauth.BOX_LIMIT_FRESH_S,
            "all": everyone,
            "member": member,
            "now": _fixed_now,
            "offline_s": agent_oauth.BOX_OFFLINE_AFTER_S,
            "cap": cap + 1,
        })).all()
    machines = [_no_initial(_machine(r, limits_on, clis_on), member)
                for r in rows[:cap]]
    if person_only:
        machines = [_person_only(m, member) for m in machines]
    return {
        "machines": machines,
        "offline_after_s": agent_oauth.BOX_OFFLINE_AFTER_S,
        "truncated": len(rows) > cap,
    }


def idle_would(machines: list[dict[str, Any]]) -> tuple[int, int]:
    """IDLE-6d (``agent_coordination.md`` §3.12.21 decision 1). The idle work
    of *machines*, the rows of :func:`list_agent_machines`: the sum ``M`` of
    ``would`` over each key of ``agent_oauth.BOX_IDLE_KEYS``, and the count of
    the machines that hold some of it. A row that reads ``offline`` does not
    count, and ``did`` never counts. A leaf that is not a count reads 0. The
    read decides which rows the caller sees, so this adds no rule of its own."""
    total = held = 0
    for machine in machines:
        if machine.get("offline"):
            continue
        counts = machine.get("idle_counts") or {}
        row = 0
        for key in agent_oauth.BOX_IDLE_KEYS:
            leaf = counts.get(key)
            would = leaf.get("would") if isinstance(leaf, dict) else None
            if isinstance(would, int) and not isinstance(would, bool) and would > 0:
                row += would
        total += row
        held += 1 if row else 0
    return total, held


__all__ = [
    "LIMIT_ACTOR",
    "BoxAccountIn",
    "BoxHealthIn",
    "BoxLimitIn",
    "ForemanSeen",
    "IdleCount",
    "idle_would",
    "list_agent_machines",
    "machines_router",
    "report_box_health",
    "require_box_health",
    "router",
    "store_report",
]
