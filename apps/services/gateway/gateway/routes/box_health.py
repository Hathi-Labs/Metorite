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

**The state (MCAP-6a, ``agent_coordination.md`` §3.12.19).** While
``AGENT_MACHINE_STATE_ORGS`` holds the org, the answer gets ``states``: each
machine that the caller may see, also one that never sent a report, with
``down``, ``active``, ``resting`` or ``not_in_use``.
``projects/machine_state.py`` gives each state, and this module gives it the
reports (:func:`machine_reports`), so the name of the table stays here.
:func:`post_in_use` is the write of "Not in use". Off, the answer has no
``states``, and the write answers 404. Fence:
``tests/unit/test_machine_state_r8.py``.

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

**"Update now" (CLI-3b, ``metorite_forge.md`` §20.6).** The record has one
slot for one order: "update this coding CLI". :func:`post_cli_update` writes
it for an org admin, :func:`take_cli_update` gives it to its own machine one
time, and :func:`store_report` stores the result. The person of the machine
agrees on the machine first: ``cli_updates`` holds the CLIs, and each call of
the Foreman replaces it. The stored state never holds ``expired`` or ``lost``.
:data:`_CLI_STATE_SQL` makes them, in each read and in each write.
``forge_checks.cli_updates_open`` gates the press, the take and the two keys
of the read. It does not gate the result. Fences:
``tests/unit/test_forge_cli_update_r8.py`` (R8) and
``tests/unit/test_forge_cli_update.py``.

Fence: ``tests/unit/test_agent_box_health_r8.py`` (R8, two orgs), and
``tests/unit/test_agent_limit_alerts_r8.py`` (R8) for the limits.
``tests/unit/test_agent_box_health_no_secret.py`` holds F2 to F4.
"""

from __future__ import annotations

import json
import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any, NamedTuple

from acb_auth import (
    UserContext,
    agent_oauth,
    get_current_user,
    require_feature_router,
    require_permission,
)
from acb_auth.roles import UserRole
from acb_common import get_logger
from acb_common.brand import product_name
from acb_common.capacity_advice import machine_of, machine_room
from acb_common.db import current_tenant
from fastapi import APIRouter, Depends, HTTPException, Response
from gateway.agent_place_ready import BLOCKED_WORDS
from gateway.db import tenant_session as _tenant_session
from gateway.no_echo import NoEchoRoute
from gateway.routes.projects import limit_pause, machine_state
from gateway.routes.projects.forge_checks import (
    CLI_KEY_PATTERN,
    CLI_NEEDS_UPDATE_PATTERN,
    cli_updates_open,
    forge_cli_allowed,
)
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


#: The flag first, so a dark route answers 404 for every caller. Then the
#: feature gate of the Projects router, as the other agent routes have.
router = APIRouter(
    prefix=agent_oauth.BOX_HEALTH_ROUTE, tags=["agent-box-health"],
    dependencies=[Depends(require_box_health), require_feature_router("projects")],
    # FLEET-8: a refused value (an account, a note) never comes back.
    route_class=NoEchoRoute,
)


#: SW-77b. The read of the machine record, behind the same two gates.
machines_router = APIRouter(
    prefix=agent_oauth.BOX_MACHINES_ROUTE, tags=["agent-box-health"],
    dependencies=[Depends(require_box_health), require_feature_router("projects")],
)

#: The permission that widens the read to every box of the organization.
_ORG_READ = "data:org:read"

#: CLI-3b (§20.6). The permission of "Update now". §5.2 names the same one for
#: the approval of a company machine.
_MANAGE = "admin:settings:manage"
#: CLI-3b. The system role of a service caller. No person holds it.
AGENT_SERVICE_ROLE = "agent_service"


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
    #: CLI-3b (§20.6). The CLIs that the machine lets Metorite update, or
    #: ``None`` when it did not agree.
    cli_updates: list[str] | None = None
    #: CLI-3b. ``order_id``, ``state`` and ``result`` of an update order.
    cli_update: dict[str, Any] | None = None
    #: CLI-3b. The box stamp of the caller, for the audit row of a result.
    stamp: str = ""


#: FORGE-4a. The Foreman columns, in the transaction of the upsert. The
#: database clock stamps ``foreman_seen_at``, never a time of the machine.
_SET_FOREMAN_SQL = """
UPDATE agent_box_health
   SET foreman_version = :version, agents = CAST(:agents AS jsonb),
       folders = CAST(:folders AS jsonb), foreman_seen_at = now(),
       cli_updates = CAST(:cli_updates AS jsonb)
 WHERE organization_id = CAST(:org AS uuid) AND connection_id = CAST(:connection_id AS uuid)
"""


# ── "Update now" for a coding CLI (CLI-3b, §20.6) ───────────────────────────

#: The result words of each state that a machine may report. ``running`` has
#: none. The CHECK ``agent_box_health_cli_order`` holds the same words.
CLI_UPDATE_WORDS: dict[str, tuple[str, ...]] = {
    "running": (),
    "ended": ("updated", "unchanged", "failed", "returned", "broken", "lost"),
    "refused": ("not_allowed", "not_installed", "not_native", "no_version", "busy",
                "admin", "bad_order"),
}
#: The states that hold the slot. A press then gives the same order.
CLI_OPEN_STATES: tuple[str, ...] = ("waiting", "taken", "running")

#: The derived state of the order of the row ``h``. An order that no machine
#: took in 1 hour reads ``expired``. A taken order with no result in 45
#: minutes reads ``lost``, because the limits of §20.4 sum to about 24
#: minutes. ``:now`` is ``NULL`` in production, as in :data:`_MACHINES_SQL`.
_CLI_STATE_SQL = """CASE
         WHEN h.cli_order_state = 'waiting'
              AND h.cli_order_at <= COALESCE(CAST(:now AS timestamptz), now())
                                    - interval '1 hour' THEN 'expired'
         WHEN h.cli_order_state IN ('taken', 'running')
              AND h.cli_order_taken_at <= COALESCE(CAST(:now AS timestamptz), now())
                                          - interval '45 minutes' THEN 'lost'
         ELSE h.cli_order_state END"""

#: The lock of the press, and what decides its answer. A second press waits
#: here, and then reads the order of the first one. The organization is the
#: bound tenant, so a machine of another organization gives no row.
_CLI_SLOT_SQL = f"""
SELECT h.cli_updates, h.cli_order_agent, h.cli_order_result, h.cli_order_at,
       {_CLI_STATE_SQL} AS cli_state,
       COALESCE(h.foreman_seen_at < COALESCE(CAST(:now AS timestamptz), now())
                - CAST(:offline_s AS integer) * interval '1 second', true) AS foreman_silent
  FROM agent_box_health h
 WHERE h.organization_id = CAST(:org AS uuid) AND h.connection_id = CAST(:connection_id AS uuid)
   FOR UPDATE
"""

#: The new order. The server makes the id. The states of the WHERE clause are
#: :data:`CLI_OPEN_STATES`, so an open order is never written over.
_CLI_ORDER_SQL = f"""
UPDATE agent_box_health AS h
   SET cli_order_id = CAST(:order_id AS uuid), cli_order_agent = :agent,
       cli_order_state = 'waiting', cli_order_result = NULL, cli_order_at = now(),
       cli_order_taken_at = NULL, cli_order_ended_at = NULL
 WHERE h.organization_id = CAST(:org AS uuid) AND h.connection_id = CAST(:connection_id AS uuid)
   AND COALESCE({_CLI_STATE_SQL}, '') NOT IN ('waiting', 'taken', 'running')
RETURNING h.cli_order_agent, h.cli_order_result, h.cli_order_at, h.cli_order_state AS cli_state
"""

#: The one delivery. It names the signed connection and its member, the
#: derived state and the CLIs of THIS report. So the order goes one time, to
#: its own machine, and only while that machine agrees.
_CLI_TAKE_SQL = f"""
UPDATE agent_box_health AS h
   SET cli_order_state = 'taken', cli_order_taken_at = now()
 WHERE h.organization_id = CAST(:org AS uuid) AND h.connection_id = CAST(:connection_id AS uuid)
   AND h.member_email = :member
   AND {_CLI_STATE_SQL} = 'waiting'
   AND h.cli_order_agent = ANY(CAST(:keys AS text[]))
RETURNING CAST(h.cli_order_id AS text) AS order_id, h.cli_order_agent AS agent
"""

#: The report of the machine about its order. The id must still be in the slot
#: of the SAME connection. The stored state decides, so a late result of an
#: order that reads ``lost`` still counts. ``running`` moves only from
#: ``taken``, so it never opens an order that is over.
_CLI_RESULT_SQL = """
UPDATE agent_box_health
   SET cli_order_state = :state, cli_order_result = :result,
       cli_order_ended_at = CASE WHEN CAST(:over AS boolean) THEN now() END
 WHERE organization_id = CAST(:org AS uuid) AND connection_id = CAST(:connection_id AS uuid)
   AND cli_order_id = CAST(:order_id AS uuid)
   AND (cli_order_state = 'taken' OR (CAST(:over AS boolean) AND cli_order_state = 'running'))
RETURNING cli_order_id
"""

CLI_UPDATE_ACTION = "agent_machine.cli_update"
CLI_UPDATE_RESULT_ACTION = "agent_machine.cli_update_result"


def _audit_cli_update(
    action: str, *, actor: str, org: str, connection_id: str, payload: dict[str, Any],
) -> None:
    """One audit row, after the write committed. The payload holds ids and
    closed words only, never a text of the machine. As ``audit_revoke``, a
    fault logs a warning and never blocks."""
    try:
        from acb_audit import AuditEvent, record

        record(AuditEvent(actor=actor, action=action,
                          target=f"agent_connection:{connection_id}",
                          payload=payload, organization_id=org))
    except Exception as exc:  # an audit backend that is down must not block this
        _log.warning("box_health.cli_update_audit_failed", error=type(exc).__name__)


async def _store_cli_result(
    db: Any, *, org: str, connection_id: str, sent: dict[str, Any],
) -> bool:
    """CLI-3b. Store the state that the machine reports for its order. True
    when the order is over because of this call, so the caller audits it once.
    A repeat, and a state that comes too late, change nothing."""
    over = sent["state"] != "running"
    row = (await db.execute(text(_CLI_RESULT_SQL), {
        "org": org, "connection_id": connection_id, "order_id": sent["order_id"],
        "state": sent["state"], "result": sent["result"], "over": over})).fetchone()
    return over and row is not None


async def take_cli_update(
    *, connection_id: str, member: str, keys: list[str],
) -> dict[str, str] | None:
    """CLI-3b. The waiting update order of the calling machine, one time, or
    ``None``. *connection_id* and *member* are of the signed caller, and
    *keys* is ``cli_updates`` of this report. The caller checks the flag.

    ⚠️ FORGE-17 must stop this take too while ``copied_at`` is set (§6.2)."""
    allowed = [key for key in agent_oauth.UPDATE_CLI_KEYS if key in keys]
    if not allowed:
        return None
    async with _tenant_session() as db:
        row = (await db.execute(text(_CLI_TAKE_SQL), {
            "org": str(current_tenant()), "connection_id": connection_id,
            "member": member, "now": _fixed_now, "keys": allowed})).fetchone()
    return None if row is None else {"order_id": row.order_id, "agent": row.agent}


async def store_report(
    payload: BoxHealthIn, *, connection_id: str, member: str,
    foreman: ForemanSeen | None = None,
) -> datetime:
    """The ONE write of the machine record, in one transaction of its own.
    It returns ``reported_at``. *connection_id* and *member* come from
    :func:`_box_caller`, and the organization is the bound tenant (R5).

    FORGE-4a: only the call of the Foreman passes *foreman*. A health report
    leaves the Foreman columns and the CLI-3b columns as they are, and it
    replaces each health value. The call of the Foreman keeps the ones that it omits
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
    order_over = False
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
                "folders": json.dumps(foreman.folders),
                "cli_updates": (None if foreman.cli_updates is None else json.dumps(
                    list(dict.fromkeys(foreman.cli_updates))))})
            if foreman.cli_update is not None:
                order_over = await _store_cli_result(
                    db, org=org, connection_id=connection_id, sent=foreman.cli_update)
    if order_over and foreman is not None and foreman.cli_update is not None:
        _audit_cli_update(
            CLI_UPDATE_RESULT_ACTION, actor=foreman.stamp, org=org,
            connection_id=connection_id,
            payload={"order_id": foreman.cli_update["order_id"],
                     "result": foreman.cli_update["result"]})
    _log.info("box_health.reported", connection_id=connection_id)
    return row.reported_at


@router.post("", status_code=200)
async def report_box_health(
    payload: BoxHealthIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Store the report of the calling box. 403 for any other caller. A 422
    echoes no value (:class:`~gateway.no_echo.NoEchoRoute`)."""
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
_MACHINES_SQL = f"""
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
       h.reporter_version, h.agents, h.cli_updates, h.cli_order_agent,
       h.cli_order_result, h.cli_order_at, {_CLI_STATE_SQL} AS cli_state,
       COALESCE(h.foreman_seen_at < COALESCE(CAST(:now AS timestamptz), now())
                - CAST(:offline_s AS integer) * interval '1 second', true) AS foreman_silent,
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


class OwnSeat(NamedTuple):
    """One own machine with a Foreman: its last sync, the ids of the projects
    that have a folder there, and its CLIs with their sign-in (FORGE-8f).
    *agents* is ``None`` when the report has no list. *silent* (FORGE-READY) is
    the word of the database clock (:data:`_SEAT_FACTS_SQL`)."""

    seen: datetime
    projects: tuple[str, ...]
    agents: tuple[dict[str, Any], ...] | None = None
    silent: bool = True


def _agent_sign_ins(agents: Any) -> tuple[dict[str, Any], ...] | None:
    """The CLIs of a stored report, with the two keys that ``pick_agent`` reads.
    A row without a sign-in word reads ``unknown``, which refuses no start.
    FORGE-READY (§21.3) adds ``takes_tasks`` and ``blocked``, only when the
    report has them. Only ``agent_place_ready.place_ready`` reads the two."""
    if not isinstance(agents, list):
        return None
    return tuple({
        "agent": a["agent"], "signed_in": str(a.get("signed_in") or "unknown"),
        **({"takes_tasks": a["takes_tasks"]} if isinstance(a.get("takes_tasks"), bool) else {}),
        **({"blocked": a["blocked"]} if a.get("blocked") in BLOCKED_WORDS else {}),
    } for a in agents if isinstance(a, dict) and isinstance(a.get("agent"), str))


def _folder_projects(folders: Any) -> tuple[str, ...]:
    """The distinct project ids of a stored folder report. The report is of the
    machine, so each other value is left out. No label leaves here."""
    ids = [f.get("project_id") for f in folders if isinstance(f, dict)] \
        if isinstance(folders, list) else []
    return tuple(dict.fromkeys(i for i in ids if isinstance(i, str)))


#: FORGE-4c (``metorite_forge.md`` §14.2). What the last call of the Foreman
#: said, for own seats of one member. The tenant arm is FORCE RLS, and the
#: member arm is the one of :data:`_MEMBER_SEAT_SQL`. ``silent`` reads ``foreman_seen_at`` only: another
#: program can send a health report, so ``reported_at`` proves no Foreman. It
#: does not read the connection, so a revoked seat still answers.
_SEAT_FACTS_SQL = (
    "SELECT CAST(h.connection_id AS text) AS connection_id, h.foreman_seen_at,"
    "       h.agents, h.folders,"
    "       h.foreman_seen_at < now() - CAST(:offline_s AS integer) * interval '1 second'"
    "         AS silent"
    "  FROM agent_box_health h"
    " WHERE h.connection_id = ANY(CAST(:ids AS uuid[]))"
    "   AND lower(h.member_email) = :me"
    "   AND h.foreman_seen_at IS NOT NULL"
)


@dataclass(frozen=True)
class SeatFacts:
    """FORGE-4c. The last call of the Foreman of one seat. ``agents`` and
    ``folders`` are untrusted display data of the machine. ``own`` is the same
    report as the list reads it."""

    seen_at: datetime
    silent: bool
    agents: list[dict[str, Any]]
    folders: list[dict[str, Any]]
    own: OwnSeat


async def seat_facts(db: Any, me: str, seats: list[str]) -> dict[str, SeatFacts]:
    """FORGE-4c. The :class:`SeatFacts` of each of *seats* that is a seat of
    the member *me* and whose machine reported a Foreman. *me* is the member of
    the session. It reads in *db*, so a press reads it under its own locks."""
    if not seats:
        return {}
    rows = (await db.execute(text(_SEAT_FACTS_SQL), {
        "ids": seats, "me": me.strip().lower(),
        "offline_s": agent_oauth.BOX_OFFLINE_AFTER_S})).fetchall()
    return {row.connection_id: SeatFacts(
        seen_at=row.foreman_seen_at, silent=bool(row.silent),
        agents=row.agents if isinstance(row.agents, list) else [],
        folders=row.folders if isinstance(row.folders, list) else [],
        own=OwnSeat(row.foreman_seen_at, _folder_projects(row.folders),
                    _agent_sign_ins(row.agents), bool(row.silent)),
    ) for row in rows}


async def own_seats(me: str, connection_ids: list[str]) -> dict[str, OwnSeat]:
    """FORGE-8c. The :class:`OwnSeat` of each connection of *connection_ids*
    whose machine reported a Foreman. *me* is the member of the session, never
    an input. A machine that only reports its health is not in the answer."""
    async with _tenant_session() as db:
        facts = await seat_facts(db, me, connection_ids)
    return {cid: fact.own for cid, fact in facts.items()}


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
#: CLI-4a. The stored ``needs_update`` of a CLI (§20.8).
_CLI_NEEDS_UPDATE_RE = re.compile(CLI_NEEDS_UPDATE_PATTERN)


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
    key, at most ``FOREMAN_AGENTS_MAX``. ``None`` for no stored list. CLI-4a
    adds ``needs_update`` (§20.8), only when the stored value has its shape."""
    if not isinstance(value, list):
        return None
    out: dict[str, dict[str, Any]] = {}
    for item in value:
        key = item.get("agent") if isinstance(item, dict) else None
        if not isinstance(key, str) or not _CLI_KEY_RE.fullmatch(key) or key in out:
            continue
        out[key] = {"agent": key, "version": _cli_version(item.get("version"))}
        needs = item.get("needs_update")
        if isinstance(needs, str) and _CLI_NEEDS_UPDATE_RE.fullmatch(needs):
            out[key]["needs_update"] = needs
    return list(out.values())[:agent_oauth.FOREMAN_AGENTS_MAX]


def _cli_update_out(row: Any) -> dict[str, Any] | None:
    """CLI-3b. The last update order of a machine: the CLI key, the derived
    state, the result word and the time of the press. ``None`` for no order.
    It holds no id and no name."""
    state = getattr(row, "cli_state", None)
    if state is None:
        return None
    return {"agent": row.cli_order_agent, "state": state,
            "result": row.cli_order_result, "at": _iso_or_none(row.cli_order_at)}


def _agreed(value: Any, key: str) -> bool:
    """True when the stored ``cli_updates`` *value* holds the CLI *key*."""
    return isinstance(value, list) and key in value


def _cli_can_update(row: Any) -> list[str]:
    """CLI-3b. The CLIs that a press can update on this machine now: the
    machine agreed, its Foreman is not silent and no order is open."""
    if row.foreman_silent or row.cli_state in CLI_OPEN_STATES:
        return []
    return [key for key in agent_oauth.UPDATE_CLI_KEYS if _agreed(row.cli_updates, key)]


def is_person(user: UserContext) -> bool:
    """CLI-3b. True for a member who acts as a person. ``user.agent is None``
    is not enough. The internal caller with no member holds ``*``, the legacy
    fallback gives ``agent_service`` the permission
    (``access.legacy_access``), and a dispatched run or a sandbox call holds
    the access of its member. Each of them is refused."""
    return (bool(user.email)
            and getattr(user, "agent", None) is None
            and getattr(user, "sandbox", None) is None
            and getattr(user, "run_agent", None) is None
            and getattr(user, "role", None) is not UserRole.AGENT
            and AGENT_SERVICE_ROLE not in user.roles)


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
    machine and its stop state. FORGE-W10c: ``accounts_hidden`` is there only
    when a list was hidden, so the page can say "Private". It says no number."""
    if _is_mine(machine, me):
        return machine
    out = {**machine, "accounts": None, "accounts_at": None}
    if machine.get("accounts") is not None:
        out["accounts_hidden"] = True
    switch = machine.get("last_switch")
    if isinstance(switch, dict):
        out["last_switch"] = {**switch, "from": None, "to": None}
    limits = machine.get("limits")
    if isinstance(limits, list):
        out["limits"] = [{**item, "account_masked": None} for item in limits]
    return out


def _machine(row: Any, limits_on: bool = False, clis_on: bool = False,
             updates_on: bool = False, may_update: bool = False) -> dict[str, Any]:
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
    (*clis_on*). Off, the key is absent. CLI-3b adds ``cli_update``
    (:func:`_cli_update_out`) and ``cli_can_update`` (:func:`_cli_can_update`)
    only while the act is open for the org (*updates_on*). ``cli_can_update``
    is empty for a caller who may not press (*may_update*)."""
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
    if updates_on:
        out["cli_update"] = _cli_update_out(row)
        out["cli_can_update"] = _cli_can_update(row) if may_update else []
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
    updates_on = cli_updates_open(org)
    may_update = updates_on and is_person(user) and bool(user.has_permission(_MANAGE))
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
        states = await machine_state.states_if_on(db, org=org)
    machines = [_no_initial(_machine(r, limits_on, clis_on, updates_on, may_update), member)
                for r in rows[:cap]]
    if person_only:
        machines = [_person_only(m, member) for m in machines]
    return {
        "machines": machines,
        "offline_after_s": agent_oauth.BOX_OFFLINE_AFTER_S,
        "truncated": len(rows) > cap,
        # MCAP-6a: the key only while the flag holds the org. Null says that the
        # read failed, so no reader takes a failure for "not on" (MCAP-6c).
        **({"states": None if states is None else machine_state.list_rows(
            states, member=member, everyone=everyone)} if machine_state.states_on() else {}),
    }


#: MCAP-6a. The reports that tell a silence: the newest time of each box of
#: the bound organization, with the name that a run can match.
_REPORTS_SQL = """
SELECT CAST(h.connection_id AS text) AS connection_id, h.host_label, h.reported_at,
       lower(btrim(h.member_email)) AS person, lower(btrim(h.host_label)) AS host_key
  FROM agent_box_health h
 WHERE h.organization_id = CAST(:org AS uuid)
   AND h.reported_at >= CAST(:since AS timestamptz)
 ORDER BY h.connection_id
"""


async def machine_reports(db: Any, *, org: str, since: datetime) -> list[Any]:
    """MCAP-6a. The time of the last report of each box of the bound
    organization since *since*, for ``machine_state.machine_states``. No health
    value leaves here. The caller decides which machine a viewer may see."""
    return list((await db.execute(
        text(_REPORTS_SQL), {"org": org, "since": since})).fetchall())


class InUseIn(BaseModel):
    """MCAP-6a. The body of "Not in use". ``host`` is the name of the machine.
    ``person`` names another member, and only an org admin may send it."""

    model_config = ConfigDict(extra="forbid")

    host: StrictStr = Field(min_length=1, max_length=60)
    in_use: StrictBool
    person: StrictStr | None = Field(default=None, min_length=1, max_length=320)


IN_USE_ACTION = "agent_machine.in_use"


async def _in_use_gate(user: UserContext = Depends(get_current_user)) -> None:
    """MCAP-6a. 404 while the flag does not hold the org, then 403
    ``member_only`` for a caller who is not a person. A route dependency, so
    each answer comes before FastAPI reads the body."""
    if not agent_oauth.machine_state_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")
    if not is_person(user):
        raise HTTPException(status_code=403, detail={
            "error": "member_only", "message": "Only a person can change this."})


@machines_router.post("/in-use", dependencies=[Depends(_in_use_gate)])
async def post_in_use(
    payload: InUseIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """A person sets a machine to "Not in use", or takes it back (MCAP-6a).

    The answer is the state of the machine after the write. 404 for a machine
    that the caller may not see or that the organization does not have, with
    one body for both. 403 when the machine is of another member and the caller
    does not manage the settings. 409 ``machine_active`` when it works now. The
    organization is the bound tenant (R5). It starts, stops and moves nothing."""
    me = str(user.email or "").strip().lower()
    person = (payload.person or me).strip().lower()
    if person != me:
        # A holder of the settings right may change each machine, also with no
        # right to read them all. ``write_out`` then sends no time and no count.
        may_manage = user.has_permission(_MANAGE)
        if not may_manage and not user.has_permission(_ORG_READ):
            raise HTTPException(status_code=404, detail="Not Found")
        if not may_manage:
            raise HTTPException(status_code=403, detail={
                "error": "not_your_machine",
                "message": "Only an admin can change a machine of another person."})
    org = str(current_tenant())
    async with _tenant_session() as db:
        found = await machine_state.set_in_use(
            db, org=org, person=person, host=payload.host, in_use=payload.in_use)
    if found is None:
        raise HTTPException(status_code=404, detail="Not Found")
    if found.state == machine_state.ACTIVE and not payload.in_use:
        raise HTTPException(status_code=409, detail={
            "error": "machine_active", "message": "This machine works now."})
    _audit_in_use(actor=f"user:{user.email}", org=org, person=person, in_use=payload.in_use)
    everyone = user.has_permission(_ORG_READ)
    if person == me:
        return machine_state.state_out(found, everyone=everyone)
    return machine_state.write_out(found, may_read=everyone)


def _audit_in_use(*, actor: str, org: str, person: str, in_use: bool) -> None:
    """One audit row, after the write committed. It holds no text of the
    machine. A fault logs a warning and never blocks."""
    try:
        from acb_audit import AuditEvent, record

        record(AuditEvent(actor=actor, action=IN_USE_ACTION, target=f"member:{person}",
                          payload={"in_use": in_use}, organization_id=org))
    except Exception as exc:  # an audit backend that is down must not block this
        _log.warning("box_health.in_use_audit_failed", error=type(exc).__name__)


class CliUpdateIn(BaseModel):
    """CLI-3b. The body of the press. ⚠️ ``extra="forbid"``: it names one CLI
    of the fixed list, and never a version, a path or a command."""

    model_config = ConfigDict(extra="forbid")

    agent: StrictStr

    @field_validator("agent")
    @classmethod
    def _known(cls, value: str) -> str:
        return _closed(value, agent_oauth.UPDATE_CLI_KEYS, "agent")


#: The codes and the sentences of the refusals. No text of a machine is in
#: one, and none says "Foreman" (UX-5, §11.1).
CLI_UPDATE_REFUSED: dict[str, tuple[int, str]] = {
    "member_only": (403, "Only a person can ask a machine to update."),
    "updates_not_allowed": (409, "This machine does not allow updates from here."),
    "machine_offline": (409, "This machine is offline."),
}


def _cli_refusal(code: str) -> HTTPException:
    status, message = CLI_UPDATE_REFUSED[code]
    return HTTPException(status_code=status, detail={"error": code, "message": message})


async def _cli_update_gate(user: UserContext = Depends(get_current_user)) -> None:
    """CLI-3b. 404 while the act is not open for the org, then 403
    ``member_only`` for a caller who is not a person. A route dependency, so
    each answer comes before FastAPI reads the body."""
    if not cli_updates_open(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")
    if not is_person(user):
        raise _cli_refusal("member_only")


@machines_router.post("/{connection_id}/cli-update", status_code=201,
                      dependencies=[Depends(_cli_update_gate), require_permission(_MANAGE)])
async def post_cli_update(
    connection_id: str, payload: CliUpdateIn, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """An org admin asks one machine to update one coding CLI (§20.6).

    201 with the new order. 200 with the open order, for a second press. 404
    with the flag off, and for a machine that is not in the organization. 409
    ``updates_not_allowed`` when the machine did not agree, and
    ``machine_offline`` when its Foreman is silent. The organization is the
    bound tenant, and the admin is the session (R5)."""
    try:
        seat = str(uuid.UUID(connection_id))
    except ValueError:
        raise HTTPException(status_code=404, detail="Not Found") from None
    org = str(current_tenant())
    keys = {"org": org, "connection_id": seat, "now": _fixed_now}
    async with _tenant_session() as db:
        slot = (await db.execute(text(_CLI_SLOT_SQL), {
            **keys, "offline_s": agent_oauth.BOX_OFFLINE_AFTER_S})).fetchone()
        if slot is None:
            raise HTTPException(status_code=404, detail="Not Found")
        if not _agreed(slot.cli_updates, payload.agent):
            raise _cli_refusal("updates_not_allowed")
        if slot.foreman_silent:
            raise _cli_refusal("machine_offline")
        made = (await db.execute(text(_CLI_ORDER_SQL), {
            **keys, "order_id": str(uuid.uuid4()), "agent": payload.agent})).fetchone()
    if made is None:
        response.status_code = 200
        return {"connection_id": seat, "created": False, "cli_update": _cli_update_out(slot)}
    _audit_cli_update(CLI_UPDATE_ACTION, actor=f"user:{user.email}", org=org,
                      connection_id=seat, payload={"agent": payload.agent})
    return {"connection_id": seat, "created": True, "cli_update": _cli_update_out(made)}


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
    "CLI_UPDATE_WORDS",
    "LIMIT_ACTOR",
    "BoxAccountIn",
    "BoxHealthIn",
    "BoxLimitIn",
    "CliUpdateIn",
    "ForemanSeen",
    "IdleCount",
    "InUseIn",
    "idle_would",
    "list_agent_machines",
    "machine_reports",
    "machines_router",
    "post_cli_update",
    "post_in_use",
    "report_box_health",
    "require_box_health",
    "router",
    "store_report",
    "take_cli_update",
]
