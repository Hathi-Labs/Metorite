"""``POST /foreman/sync``: the call of the Foreman (FORGE-4a, task 5957).

Spec: ``project-docs/specs/metorite_forge.md`` §4.2 "The wire", §4.5 and §14.2
FORGE-4. The edge door of FORGE-4b signs a call and forwards it here.

The Foreman is the program on the machine of a member. Its report goes up, and
its orders come down in the answer. This module is thin:

* ``box_health.store_report`` writes the machine record. It stays the one
  writer of it (SW-77a "One channel").
* ``projects.agent_run_starts.sync_orders`` moves the start orders. It stays
  the one writer of ``pm_agent_run_starts``.

**Three transactions.** The report commits first, so a bad order cannot lose
it. The start orders commit next. The update order of CLI-3b (§20.6) is last,
and :func:`_update_order` swallows its fault. So a fault there never loses a
start order that is already ``taken``, and a fault of the start orders never
spends an update order that did not leave.

**Who calls.** A connection of credential ``box`` that holds ``box:runner``,
at branch 0 (``agent_oauth.BOX_WRITE_ROUTES``) and again here
(``box_health._box_caller``). Any other caller gets 403 ``box_only``. The seat
and the member come from the signed connection, and the organization is the
bound tenant. The body names none of them, and an unknown key is a 422 (R5).

**Dark.** 404 while ``AGENT_BOX_HEALTH_ORGS`` does not hold the org, as the
health report is. While ``FORGE_ORGS`` does not hold it, the report is stored
and the answer carries ``stop`` orders only.

**The answer.** ``start`` (the keys of ``agent_run_starts.START_KEYS``),
``stop`` (``STOP_KEYS``) and ``wait_s``. Each value is an id, a closed word or
a label that the person typed on that machine. No order holds free text, a
path, a command or a prompt. CLI-3b adds ``update``, a list of one order with
the keys of ``agent_oauth.UPDATE_ORDER_KEYS``, only when an order goes down.
Fences: ``tests/unit/test_foreman_wire.py`` and
``tests/unit/test_foreman_sync_r8.py``.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal
from uuid import UUID

from acb_auth import UserContext, agent_oauth, get_current_user, require_feature_router
from acb_common import get_logger
from acb_common.db import current_tenant
from fastapi import APIRouter, Depends
from gateway.db import tenant_session as _tenant_session
from gateway.no_echo import NoEchoRoute
from gateway.routes.box_health import (
    CLI_UPDATE_WORDS,
    BoxHealthIn,
    ForemanSeen,
    _box_caller,
    require_box_health,
    store_report,
    take_cli_update,
)
from gateway.routes.projects import agent_run_starts
from gateway.routes.projects.forge_checks import (
    CLI_KEY_PATTERN,
    CLI_NEEDS_UPDATE_PATTERN,
    cli_updates_open,
)
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    model_validator,
)

_log = get_logger("gateway.foreman_sync")

router = APIRouter(
    prefix=agent_oauth.FOREMAN_SYNC_ROUTE, tags=["foreman"],
    dependencies=[Depends(require_box_health), require_feature_router("projects")],
    route_class=NoEchoRoute,
)


def _plain(value: str) -> str:
    """No control or format character (``agent_oauth.box_text_refused``)."""
    if agent_oauth.box_text_refused(value):
        raise ValueError("the text holds a control or format character")
    return value


def _label(value: str) -> str:
    """A folder label is never a path."""
    if "/" in value or "\\" in value:
        raise ValueError("a folder label holds no path")
    return _plain(value)


_Version = Annotated[StrictStr, Field(min_length=1, max_length=agent_oauth.FOREMAN_VERSION_MAX),
                     AfterValidator(_plain)]
_Label = Annotated[StrictStr, Field(min_length=1, max_length=agent_oauth.FOREMAN_FOLDER_LABEL_MAX),
                   AfterValidator(_label)]
_CliKey = Annotated[StrictStr, Field(pattern=CLI_KEY_PATTERN)]
_Count = Annotated[StrictInt, Field(ge=0, le=agent_oauth.BOX_COUNT_MAX)]


class _Closed(BaseModel):
    """⚠️ ``extra="forbid"``: a body names no seat, no member and no org."""

    model_config = ConfigDict(extra="forbid")


class ForemanAgentIn(_Closed):
    """One coding CLI of the machine (§7)."""

    agent: StrictStr = Field(pattern=CLI_KEY_PATTERN)
    version: _Version | None = None
    signed_in: Literal["yes", "no", "unknown"] = "unknown"
    proof: Literal["live", "docs", "help", "untested"] = "untested"
    # CLI-4a (§20.8): the CLI refused to start because it is too old. The
    # version that it needs, or ``unknown``. Absent (or null) means no mark.
    needs_update: StrictStr | None = Field(default=None, pattern=CLI_NEEDS_UPDATE_PATTERN)
    # FORGE-READY (§21.3): this CLI can take a Metorite task on this machine.
    # Absent (or null) means a Foreman that does not know the key.
    takes_tasks: StrictBool | None = None
    # FORGE-READY (§21.3): why the CLI cannot start one more job now. Absent
    # (or null) means that nothing blocks it. The words are
    # ``agent_place_ready.BLOCKED_WORDS``.
    blocked: Literal["room", "account", "sign_in"] | None = None


#: The keys that came after FORGE-4a (CLI-4a and FORGE-READY).
_LATER_KEYS: tuple[str, ...] = ("needs_update", "takes_tasks", "blocked")


class ForemanFolderIn(_Closed):
    """One folder that the person allowed for one project. Never a path."""

    label: _Label
    project_id: UUID


class ForemanSubagentsIn(_Closed):
    """The counts of sub-agents. A count that is not known is absent."""

    running: _Count | None = None
    done: _Count | None = None
    failed: _Count | None = None


class ForemanJobIn(_Closed):
    """One job of the machine. ``result`` is the result word of an ended job,
    or the reason of a refused one. A live job has none."""

    start_id: UUID
    state: Literal["running", "stopping", "ended", "refused"]
    result: StrictStr | None = None
    subagents: ForemanSubagentsIn = Field(default_factory=ForemanSubagentsIn)
    commit_sha: StrictStr | None = Field(default=None, pattern=r"^[0-9a-f]{7,64}$")

    @model_validator(mode="after")
    def _result_word(self) -> ForemanJobIn:
        words = {"ended": agent_run_starts.JOB_RESULTS,
                 "refused": agent_run_starts.JOB_REFUSALS}.get(self.state, ())
        if self.result is not None and self.result not in words:
            raise ValueError("result is not in the list of this state")
        return self


class ForemanCliUpdateIn(_Closed):
    """CLI-3b (§20.6). What became of one update order. ``running`` has no
    result. ``ended`` and ``refused`` need one, each from its own list."""

    order_id: UUID
    state: Literal["running", "ended", "refused"]
    result: StrictStr | None = None

    @model_validator(mode="after")
    def _result_word(self) -> ForemanCliUpdateIn:
        words = CLI_UPDATE_WORDS[self.state]
        if (self.result is not None) != bool(words) or (words and self.result not in words):
            raise ValueError("result is not in the list of this state")
        return self


class ForemanSyncIn(BoxHealthIn):
    """The report of one sync: the fields of ``report_box_health``, and the
    Foreman fields of §4.2 and §20.6. ``machine`` is checked and not stored: its column
    is of FORGE-17 (§6.2)."""

    instance: StrictStr = Field(pattern=rf"^{agent_oauth.FOREMAN_INSTANCE_PATTERN}$")
    machine: StrictStr = Field(pattern=rf"^{agent_oauth.FOREMAN_MACHINE_PATTERN}$")
    foreman_version: _Version
    agents: list[ForemanAgentIn] = Field(
        default_factory=list, max_length=agent_oauth.FOREMAN_AGENTS_MAX)
    folders: list[ForemanFolderIn] = Field(
        default_factory=list, max_length=agent_oauth.FOREMAN_FOLDERS_MAX)
    jobs: list[ForemanJobIn] = Field(
        default_factory=list, max_length=agent_oauth.FOREMAN_JOBS_MAX)
    # CLI-3b: the CLIs that this machine lets Metorite update. Absent (or
    # null) means no, and it clears the stored list. Any valid key may stand
    # here, so a newer Foreman never gets a 422 for a CLI that we do not know.
    cli_updates: list[_CliKey] | None = Field(
        default=None, max_length=agent_oauth.FOREMAN_AGENTS_MAX)
    # CLI-3b: the state of one update order of this machine.
    cli_update: ForemanCliUpdateIn | None = None


def _job(job: ForemanJobIn) -> dict[str, Any]:
    """A job as ``sync_orders`` takes it. An unknown count stays out."""
    return {"start_id": str(job.start_id), "state": job.state, "result": job.result,
            "subagents": json.dumps(job.subagents.model_dump(exclude_none=True)),
            "commit_sha": job.commit_sha}


def _agent(agent: ForemanAgentIn) -> dict[str, Any]:
    """A CLI as ``store_report`` stores it. Each key of :data:`_LATER_KEYS`
    with no value stays out, so the row of an older Foreman is as before."""
    return agent.model_dump(exclude={k for k in _LATER_KEYS if getattr(agent, k) is None})


def _cli_update(sent: ForemanCliUpdateIn | None) -> dict[str, Any] | None:
    """The state of an update order as ``store_report`` takes it."""
    if sent is None:
        return None
    return {"order_id": str(sent.order_id), "state": sent.state, "result": sent.result}


async def _update_order(
    org: str, *, seat: str, member: str, keys: list[str],
) -> dict[str, Any]:
    """CLI-3b. ``{"update": [order]}``, or nothing. It runs last, after the
    start orders committed. ⚠️ A fault here must not fail the answer, because
    the start orders in it are already ``taken``. The order then reads
    ``lost`` or goes at the next call."""
    if not cli_updates_open(org):
        return {}
    try:
        order = await take_cli_update(connection_id=seat, member=member, keys=keys)
    except Exception as exc:  # the class only: a message can echo a value
        _log.warning("foreman_sync.cli_update_failed", error=type(exc).__name__)
        return {}
    return {} if order is None else {"update": [order]}


@router.post("", status_code=200)
async def foreman_sync(
    payload: ForemanSyncIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Store the report of the calling Foreman, and give it its orders. 403
    ``box_only`` for any other caller. A 422 echoes no input."""
    seat, member = _box_caller(user)
    agents = [_agent(a) for a in payload.agents]
    folders = [{"label": f.label, "project_id": str(f.project_id)} for f in payload.folders]
    await store_report(payload, connection_id=seat, member=member, foreman=ForemanSeen(
        version=payload.foreman_version, agents=agents, folders=folders,
        cli_updates=payload.cli_updates, cli_update=_cli_update(payload.cli_update),
        stamp=str(user.agent.actor_via)))
    org = str(current_tenant())
    async with _tenant_session() as db:
        orders = await agent_run_starts.sync_orders(
            db, organization_id=org, seat=seat, me=member,
            instance=payload.instance, agents=agents, folders=folders,
            jobs=[_job(j) for j in payload.jobs])
    update = await _update_order(
        org, seat=seat, member=member, keys=payload.cli_updates or [])
    return {**orders, "wait_s": agent_oauth.FOREMAN_WAIT_S, **update}


__all__ = ["ForemanSyncIn", "foreman_sync", "router"]
