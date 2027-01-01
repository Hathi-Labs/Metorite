"""Run lifecycle: create → execute (supervised asyncio task) → persist.

Bridges the transport-free engine to the gateway's real seams:

- agent nodes    → ``orchestrator.executor.run_agent`` (MAF batch path,
                   ``source="workflow"`` — constraint #9: event-driven
                   execution goes through MAF, never the Copilot runtime)
- tool nodes     → the workflow tool registry (broker-gated writes)
- module nodes   → ``workflow_modules`` rows (status ``ready``)

Live run events fan out through an in-process hub (per-run replay + tail) that
``runs.py`` serves over SSE. v1 honesty note (spec §3.3): runs execute as
supervised asyncio tasks inside the gateway process — durable queueing across
restarts is BO-20's scope; a run interrupted by a restart is marked failed by
the startup sweep (``reconcile_orphaned_runs``) and, for reads that race it,
lazily on the next status read — never silently lost. Paused runs are exempt:
resume rebuilds from the pause snapshot, so they survive restarts.

Every terminal run also passes through ``evaluate_automation_health`` — the
spec R2 mitigation that takes a published workflow off its triggers once its
unattended runs have failed ``AUTO_DISABLE_AFTER`` times in a row.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import json
import os
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

# H4, DELIBERATELY NOT H2 (`saas_multitenancy_handover.md`): every session in
# this module belongs to the UNATTENDED run lifecycle — run rows written by
# supervised background tasks that outlive the request that may have started
# them (`start_run`, `_finish_run`, `_hold_at_gate`), the startup sweep
# (`reconcile_orphaned_runs`), the health policy
# (`evaluate_automation_health`), and the programmatic/agent entry points
# (F13). Several are DUAL-USE — reached from a member's manual Run AND from
# the scheduler/webhook/event paths (`start_run`, `resume_run`) — and the H2
# rule for that is LEAVE: a run must not behave differently depending on who
# happened to trigger it, and inheriting the ambient request tenant is exactly
# what H4 forbids. So each one takes the org as an argument and binds it with
# `_run_session(org)`. With no org it raises `TenantUnbound` (task 566 S4). The
# exceptions below say where each org comes from.
#
# ⚠️ ONE EXCEPTION, and it is done: `_pm_lifecycle_sweeper` (WS-27aa). It
# opens `_tenant_session(org)` for the sweep — an EXPLICIT tenant from a stored
# fact, which is what H4 asks for, not the ambient inheritance it forbids.
#
# ⚠️ A SECOND EXCEPTION (2026-10-15): the F13 agent entry points. The agent
# tools pass the run's organization, which the orchestrator takes from the run
# binding. `list_published_workflows`, `run_published_workflow` and
# `run_summary` read inside `_tenant_session(org)`, and refuse with no org.
# A run they start carries that org, so `start_run`, `_finish_run` and
# `_hold_at_gate` write it through `_run_session(org)`. An approval resumes
# through `resume_run(org)`, with the approver's org. A long wait refuses at
# the start, because the wait scan resumes a run only for a listed org (part
# (b) below). Since H-328 part (c), each door passes an org (the FIFTH
# exception below). A caller that passes no org gets `TenantUnbound` (task 566 S4).
# Fence: `tests/unit/test_workflows_tool_rls_r8.py`.
#
# ⚠️ A THIRD EXCEPTION (H-328 part (a), 2026-11-02): the node services. A run
# that carries an organization binds it for the module read, the `pm_task`
# write, the lifecycle sweep and the `notify.whatsapp` owner read
# (`build_node_services`). The org is the run's own stored fact, never the
# ambient tenant and never input. ONE EXCEPTION: the approval door opens its
# read with the approver's `current_tenant()` (`resume_run`). RLS makes that
# org equal the stored org, and the resumed nodes take the org from the run
# row. A run with no org raises `TenantUnbound` (task 566 S4). Since part (c),
# no door starts one.
#
# ⚠️ A task write has no member check (`_member_blind_write_nodes`). So
# `run_published_workflow`, the schedule scan (`scheduler._scan_org`), the
# timer scan (`scheduler.scan_due_timers`, STU-E9a), the hook door, the event
# door, the manual door and `resume_run` refuse a `pm_task` or `pm_lifecycle`
# node. Each stays refused until a run checks a
# verified member.
# Fence: `tests/unit/test_workflows_lifecycle_rls_r8.py`.
#
# A FOURTH EXCEPTION (H-328 part (b)): the sweeps. `record_skipped_run`,
# `reconcile_orphaned_runs` and `evaluate_automation_health` take the org of a
# run or a workflow from its row and bind it with `_run_session(org)`. The
# scans in `scheduler.py` loop over `_organization_ids()` and check
# `unattended.org_allowed(org)` for each org BEFORE any run starts. The list
# `WORKFLOW_UNATTENDED_ORGS` ships empty, so no unattended run starts until
# the owner lists an org. `_organization_ids` is the one unbound read, and
# `test_db_engine_seam.H2_TENANT_DISCOVERY_SITES` names it.
#
# A FIFTH EXCEPTION (H-328 part (c)): the three doors. Each passes an org to
# `start_run`, and none takes it from input.
#   * The hook door (`hooks.workflow_hook`) loops over `_organization_ids()`,
#     skips an org that is not listed, and reads the token in
#     `_tenant_session(org)`. The org is the org of the workflow row.
#   * The event door (`triggers.dispatch_event`) reads `current_tenant()` once.
#     Two callers bind one: a member request that emits an event, and the
#     WhatsApp hand-over consumer (WB-46a, rule 5a of
#     `routes/whatsapp/org_handover.py`). The consumer binds each org of
#     `WHATSAPP_BOTS_ORGS` from the org list, never from the message. With no
#     tenant, or with an org that is not listed, the door starts nothing. It
#     never reads the org from the payload, and it never loops over each org.
#   * The manual door (`runs.run_workflow`) reads the row in the member's
#     tenant and passes the org of that row. A person pressed Run, so it
#     needs no list. A long wait refuses when the org is not listed, because
#     no scan resumes that run.
# A replayed webhook delivery starts no second run (`delivery_key`, migration
# 420). Fence: `tests/unit/test_workflows_triggers_r8.py`.
#
# STU-B2c-2d: the Studio write node (`_studio_writer`). It runs only in a
# schedule run, or in a run of a record change of an org on
# `WORKFLOW_STUDIO_WRITE_ORGS` (BRAIN-5b, `record_write.py`). The org is on all
# four lists (`WORKFLOW_UNATTENDED_ORGS`,
# `AUTO_PARK_ORGS`, `DECISIONS_ORGS`, `STUDIO_ORGS`), resumed by the decided
# scan. The org is the run row's, the member is the workflow owner, and the
# parked decision is re-read in `_tenant_session(org)` before the write.
# Fence: `tests/unit/test_studio_workflow_write_r8.py`.
from acb_common.db import TenantUnbound, acting_as, bind_tenant, release_tenant
from gateway.routes.workflows import conversation as convo
from gateway.routes.workflows import (
    human_step,
    park,
    record_again,
    record_loss,
    record_write,
    stop_flag,
    unattended,
)
from gateway.routes.workflows.core import (
    OTHER_INPUT,
    OTHER_INPUT_SQL,
    _get_db,
    _log,
    _tenant_session,
    parse_jsonb,
    publish_workflow_activity,
    run_of_other_member,
    studio_write_on,
)
from gateway.routes.workflows.engine.graph import RETIRED_AGENT_MESSAGE, is_retired_agent
from gateway.routes.workflows.engine.handlers import (
    WAIT_INLINE_MAX_SECONDS,
    NodeExecutionError,
    NodeRefusedError,
    NodeServices,
    resolve_wait_seconds,
)
from gateway.routes.workflows.engine.runner import WORKFLOW_STOPPED, execute_workflow
from gateway.routes.workflows.engine.safe import RUN_MODE_SAFE, safe_services
from gateway.routes.workflows.tools import (
    HTTP_REQUEST,
    NOTIFY_ACTIVITY,
    NOTIFY_WHATSAPP,
    execute_tool,
    http_request,
    notify_activity,
    notify_owner_whatsapp,
)
from sqlalchemy import text

#: Global + per-workflow concurrency caps (spec R2 mitigation).
MAX_CONCURRENT_RUNS = 8
MAX_CONCURRENT_RUNS_PER_WORKFLOW = 2
#: Hub entries are dropped this long after a run finishes.
HUB_TTL_SECS = 600.0

#: Trigger kinds that fire with nobody watching — the only ones the
#: auto-disable policy counts (spec R2). ``manual`` is somebody sitting in the
#: editor pressing Run, and ``api`` is an agent or caller passing its own
#: payload: neither repeats on its own, and neither should be able to take a
#: workflow away from everyone else because one caller sent bad arguments.
UNATTENDED_TRIGGERS = frozenset({"schedule", "webhook", "event"})
#: Consecutive unattended failures that disable a published workflow.
AUTO_DISABLE_AFTER = 5

#: Rendered once from the constant above — a literal fragment, never input.
_UNATTENDED_SQL = ", ".join(f"'{kind}'" for kind in sorted(UNATTENDED_TRIGGERS))


# ── The in-process run event hub ─────────────────────────────────────────────


@dataclass(slots=True)
class RunHub:
    events: list[dict[str, Any]] = field(default_factory=list)
    queues: set[asyncio.Queue] = field(default_factory=set)
    done: bool = False


_HUBS: dict[str, RunHub] = {}
_ACTIVE_BY_WORKFLOW: dict[str, int] = {}
_ACTIVE_TOTAL = 0


def hub_for(run_id: str) -> RunHub | None:
    return _HUBS.get(run_id)


def _hub_emit(run_id: str, event: dict[str, Any]) -> None:
    hub = _HUBS.get(run_id)
    if hub is None:
        return
    event = {**event, "ts": time.time()}
    hub.events.append(event)
    for queue in list(hub.queues):
        with contextlib.suppress(asyncio.QueueFull):  # unbounded queues
            queue.put_nowait(event)


def _hub_close(run_id: str) -> None:
    hub = _HUBS.get(run_id)
    if hub is None:
        return
    hub.done = True
    for queue in list(hub.queues):
        with contextlib.suppress(asyncio.QueueFull):
            queue.put_nowait(None)  # sentinel: stream over

    def _expire() -> None:
        # Identity-guarded: a resumed run replaces the hub before the TTL
        # fires, and the new hub must not be popped by the old timer.
        if _HUBS.get(run_id) is hub:
            _HUBS.pop(run_id, None)

    asyncio.get_running_loop().call_later(HUB_TTL_SECS, _expire)


# ── Real NodeServices ────────────────────────────────────────────────────────


#: Who pays for a workflow's model calls, from OUR tables only (H-152).
#:
#: One read answers both halves. ``owner_email`` is the workflow's owner, an
#: ACTIVE member with an organization. ``ambient_email`` is the member already
#: bound on this run (the person who pressed Run), and it comes back only when
#: that person is an active member of the OWNER's organization. So a run can
#: never bill a person outside the organization the workflow belongs to.
_SQL_WORKFLOW_BILLING_MEMBER = (
    "SELECT o.email AS owner_email, "
    "       (SELECT m.email FROM app_user m "
    "         WHERE lower(m.email) = lower(:ambient) "
    "           AND m.organization_id = o.organization_id "
    "           AND m.status = 'active') AS ambient_email "
    "  FROM workflows w "
    "  JOIN app_user o ON lower(o.email) = lower(w.owner_email) "
    " WHERE w.id = CAST(:wid AS uuid) "
    "   AND o.organization_id IS NOT NULL "
    "   AND o.status = 'active'"
)


async def _organization_ids() -> list[str]:
    """Every organization id, from the RLS-EXEMPT ``organization`` table.

    This is a TENANT-DISCOVERY read, so it is unbound on purpose. It lists the
    orgs and reads no workflow data, so it does not go blind under FORCE RLS.
    Every read after it binds ONE org with ``_tenant_session(org)``. The caller
    checks :func:`unattended.org_allowed` for each id BEFORE it reads or starts
    anything (H-328 part (b)). Same shape as ``crm_sync/scheduler.py``.
    """
    db = await _get_db()
    try:
        rows = (await db.execute(text("SELECT id FROM organization ORDER BY id"))).fetchall()
    finally:
        await db.close()
    return [str(r.id) for r in rows]


async def _workflow_billing_member(workflow_id: str) -> str | None:
    """The member a workflow's agent node runs for. **A stored fact** (H-152).

    🔴 **A scheduled run had no member, and the Router will refuse it.** The
    agent node called ``run_agent`` with no ``session_user``. A manual run
    inherited the clicker from the request, but a schedule, a webhook or an
    event ran with nobody bound. Under the per-box deployment key the Console
    derives the organization from ``X-CC-Member``, and a call without one is a
    400.

    Two answers, in this order:

    1. **The member already bound on this run, if the session VERIFIED them**
       and they belong to the workflow's organization. That is the person who
       pressed Run or approved the gate, so the bill names them.
    2. **The workflow's owner.** A schedule has no person, and the owner is
       the one who set it running.

    ⚠️ **Never a request body.** A webhook payload, an event body and a
    ``user_email`` claim all stay out, because the member decides which
    organization pays. An unverified ambient member is replaced by the owner.

    ⚠️ **``None`` when neither resolves, never a guess.** The node then runs
    as it did before this change. On the org-key arm that still bills the one
    organization, and on the deployment arm the Console refuses it loudly.

    ⚠️ **A TENANT-DISCOVERY read, so it is unbound on purpose.** It decides
    which organization pays, so it cannot run inside that organization's
    session. ``test_db_engine_seam.H2_TENANT_DISCOVERY_SITES`` names it. Once
    FORCE RLS covers ``app_user`` it returns zero rows, like every H4
    resolver, and this function then fails CLOSED to ``None`` (H-152).
    """
    ambient = ""
    try:
        from acb_common import get_run_context

        ctx = get_run_context()
        if ctx.get("member_verified") == "1":
            ambient = str(ctx.get("user") or "").strip()
    except Exception:
        ambient = ""
    if not workflow_id:
        return ambient or None

    try:
        db = await _get_db()
        try:
            row = (
                await db.execute(
                    text(_SQL_WORKFLOW_BILLING_MEMBER),
                    {"wid": workflow_id, "ambient": ambient},
                )
            ).fetchone()
        finally:
            await db.close()
    except Exception as exc:
        _log.warning(
            "workflows.billing_member_unresolved",
            workflow_id=workflow_id,
            error=str(exc)[:160],
        )
        return None
    if row is None:
        _log.warning("workflows.billing_member_unresolved", workflow_id=workflow_id)
        return None
    return str(row.ambient_email or row.owner_email)


def _refuse_retired_agent(agent: str) -> None:
    """Raise :class:`NodeExecutionError` when *agent* names a retired
    assistant (WFC-5, D242 item 6a).

    A stored version can hold such a step from before WFC-5, so the run checks
    the resolved name too. The check reads the static registry, never the
    dynamic agents, so it needs no tenant. A registry that does not load fails
    the step (fail closed).
    """
    try:
        from gateway.routes.workflows.catalog import retired_agent_names

        retired = retired_agent_names()
    except Exception as exc:
        raise NodeExecutionError("the agent list did not load") from exc
    if is_retired_agent(agent, retired):
        raise NodeExecutionError(RETIRED_AGENT_MESSAGE)


def _agent_runner(workflow_id: str, organization_id: str | None) -> Any:
    """The agent node's seam, with this workflow's billing member and the
    run's organization bound in."""

    async def _run_agent_node(agent: str, message: str, model: str | None) -> str:
        # WFC-5: first, before the billing member read and `run_agent`, so a
        # retired assistant never runs and no member is resolved for it.
        _refuse_retired_agent(agent)
        try:
            from orchestrator.executor import AgentRunError, run_agent
        except Exception as exc:  # pragma: no cover - orchestrator is a dep
            raise NodeExecutionError("orchestrator unavailable") from exc
        payload: dict[str, Any] = {
            "message": message,
            "mode": "sub_task",
            "source": "workflow",
        }
        # H-152: a server-derived member goes in as ``session_user``, the
        # keyword no request body can set. The executor then binds it
        # VERIFIED, so the Router names it and a cap may key on it.
        member = await _workflow_billing_member(workflow_id)
        try:
            # WS-63 PZ-2 (personalization.md §5.1): a workflow's output is
            # not one member's solo chat, so the node is never solo. The run
            # copies the context of what started it, and an explicit False
            # stops a solo chat's bit from reaching the node.
            result = await run_agent(
                agent, payload, model=model, session_user=member, solo_room=False,
                organization_id=organization_id,
            )
        except AgentRunError as exc:
            raise NodeExecutionError(f"agent '{agent}' failed: {exc}") from exc
        text_out = str(result.get("result") or result.get("answer") or "")
        if not text_out:
            raise NodeExecutionError(f"agent '{agent}' returned no output")
        return text_out

    return _run_agent_node


def _module_code_reader(organization_id: str | None) -> Any:
    """The module node's read, with the run's organization bound in.

    The read opens :func:`_run_session`, so a run sees only the modules of its
    own organization. A module of another organization reads as no row.
    """

    async def _get_module_code(module_id: str) -> str | None:
        async with _run_session(organization_id) as db:
            row = (
                await db.execute(
                    text("SELECT code FROM workflow_modules WHERE id = :id AND status = 'ready'"),
                    {"id": module_id},
                )
            ).fetchone()
        return row.code if row is not None else None

    return _get_module_code


def _pm_task_updater(workflow_id: str, organization_id: str | None) -> Any:
    """The Projects write seam, with the workflow's identity and the run's
    organization bound in.

    The import is inside the closure so the workflows package gains no
    import-time dependency on an app package, and so a deployment without
    Projects fails the one node that needs it rather than the whole engine.

    :func:`_run_session` commits on a clean exit. A task of another
    organization is not visible, so the patch reads it as ``Task not found``.
    """

    async def _update(task_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        try:
            from gateway.routes.projects.automation import (
                TaskPatchError,
                apply_task_patch,
                workflow_actor,
            )
        except Exception as exc:  # pragma: no cover — Projects ships with the gateway
            raise NodeExecutionError("the Projects app is not available") from exc
        try:
            who = workflow_actor(workflow_id)
            async with acting_as(who), _run_session(organization_id) as db:
                return await apply_task_patch(db, task_id, fields, actor=who)
        except TaskPatchError as exc:
            raise NodeExecutionError(str(exc)) from exc

    return _update


def _pm_lifecycle_sweeper(workflow_id: str, organization_id: str | None) -> Any:
    """The Projects lifecycle sweep (WS-27z), identity AND tenant bound in.

    Mirrors ``_pm_task_updater`` for the identity half — closure import so the
    workflows package gains no import-time dependency on an app package, the
    workflow's ``system:workflow:<id>`` actor bound in, one transaction around
    the whole sweep.

    ⚠️ **WS-27aa / H4 — this one is no longer an unbound background site.**
    ``run_lifecycle_sweep`` used to walk `pm_projects` with no tenant
    predicate, so one workflow's schedule archived and closed every customer's
    work. It now takes a required ``organization_id`` and refuses without one.
    The tenant is bound **explicitly** on the session the sweep writes
    through — never inherited from whoever happened to trigger the run, which
    is the inheritance H4 forbids.

    The tenant is the run's own organization (H-328 part (a)). A run with no
    organization raises :class:`TenantUnbound` (task 566 S4).
    ``tenant_session(org)`` issues ``SET LOCAL app.tenant_id`` for the sweep,
    and commits on clean exit.
    """

    async def _sweep() -> dict[str, Any]:
        try:
            from gateway.routes.projects.automation import (
                run_lifecycle_sweep,
                workflow_actor,
            )
        except Exception as exc:  # pragma: no cover — Projects ships with the gateway
            raise NodeExecutionError("the Projects app is not available") from exc
        org = _require_org(organization_id)
        who = workflow_actor(workflow_id)
        async with acting_as(who), _tenant_session(org) as db:
            return await run_lifecycle_sweep(db, organization_id=org, actor=who)

    return _sweep


async def _workflow_owner(
    workflow_id: str, organization_id: str | None,
) -> tuple[str, str]:
    """The tenant and the owner's email of a workflow. **Stored facts.**

    The tenant is the run's own organization. The owner is read in that
    tenant's session, so a workflow of another organization has no owner to
    read. Raises when either is missing."""
    org = _require_org(organization_id)
    async with _tenant_session(org) as db:
        owner = (
            await db.execute(
                text("SELECT owner_email FROM workflows WHERE id = CAST(:wid AS uuid)"),
                {"wid": workflow_id},
            )
        ).scalar()
    if not owner:
        raise NodeExecutionError(f"workflow {workflow_id} has no owner to tell")
    return org, str(owner).strip().lower()


def _tool_runner(workflow_id: str, organization_id: str | None) -> Any:
    """``execute_tool``, with the workflow's owner bound into the one step
    that tells a member: ``notify.whatsapp`` (WS-59 RE-5). The step's
    arguments never name the member."""

    async def _run(action: str, args: dict[str, Any], actor: str) -> dict[str, Any]:
        if action == NOTIFY_ACTIVITY and organization_id:
            # The feed is keyed for each tenant (H-201c): the run's org,
            # never the ambient value, which a scheduled run does not have.
            return await notify_activity(args, actor, organization_id=organization_id)
        if action == HTTP_REQUEST:
            # FO-62a: the run's org picks the list of allowed hosts. A run with
            # no org goes here too, so that the check can refuse it.
            return await http_request(args, actor, organization_id=organization_id)
        if action != NOTIFY_WHATSAPP:
            return await execute_tool(action, args, actor)
        if not workflow_id:
            raise NodeExecutionError("notify.whatsapp needs a saved workflow")
        org, owner = await _workflow_owner(workflow_id, organization_id)
        return await notify_owner_whatsapp(org, owner, workflow_id, args)

    return _run


@dataclass(frozen=True, slots=True)
class ParkedApproval:
    """The parked decision that ONE resume of the decided scan carries
    (STU-B2c-2d). Only ``scheduler.scan_decided_pauses`` makes one, through
    ``resume_run(decided=True)``. Each value comes from the stored pause row."""

    decision_id: str
    pause_id: str
    gate: str


#: The refusal codes of a Studio write node. Each names no package and no
#: record, because the run row stores the error.
STUDIO_NO_ORG = "no_org"
STUDIO_NOT_SCHEDULED = "not_scheduled"
STUDIO_UNMARKED = "unmarked"
STUDIO_NO_DECISION = "no_decision"
STUDIO_FLAG_OFF = "flag_off"
STUDIO_BAD_GATE = "bad_gate"
STUDIO_SPENT = "spent"
STUDIO_NOT_APPROVED = "not_approved"


def _studio_refusal(
    org: str,
    trigger_kind: str,
    parked: ParkedApproval | None,
    serialized: dict[str, Any],
    node_id: str,
) -> str | None:
    """Why a Studio write node may not run, or None (STU-B2c-2d).

    Only the unattended parked path passes: a schedule run of a listed org,
    marked with no person present, resumed by the decided scan at the
    approval node directly above this node. So a run with no org (an event,
    a webhook or a manual run, H-328 part (c)), a manual or ``api`` run, the
    broker door and the wait scan each refuse here.

    BRAIN-5b: an event run of an org on ``WORKFLOW_STUDIO_WRITE_ORGS`` goes on
    to :func:`record_write.before_write`, which reads the stored run. So a
    timer, a form and a webhook that names the source ``studio`` refuse there.
    """
    from acb_common.no_person import no_person_present
    from gateway.routes.studio import flags as studio_flags
    from gateway.routes.workflows.engine.graph import runtime_gate_of

    if not org:
        return STUDIO_NO_ORG
    if trigger_kind != "schedule" and not (trigger_kind == "event" and studio_write_on(org)):
        return STUDIO_NOT_SCHEDULED
    if not no_person_present():
        return STUDIO_UNMARKED
    if parked is None:
        return STUDIO_NO_DECISION
    if not (unattended.org_allowed(org) and park.park_allowed(org)
            and studio_flags.studio_allowed(org)):
        return STUDIO_FLAG_OFF
    if runtime_gate_of(serialized, node_id) != parked.gate:
        return STUDIO_BAD_GATE
    return None


def _pinned_config(serialized: dict[str, Any], node_id: str) -> dict[str, Any]:
    """The config of *node_id* in the run's pinned graph (fix round 1)."""
    for block in serialized.get("blocks") or []:
        if str(block.get("id")) == node_id and isinstance(block.get("config"), dict):
            return dict(block["config"])
    return {}


def _studio_writer(
    *,
    run_id: str,
    workflow_id: str,
    organization_id: str | None,
    trigger_kind: str,
    serialized: dict[str, Any] | None,
    parked: ParkedApproval | None,
) -> Any:
    """The Studio write node's seam, with the run's facts bound in (B2c-2d).

    The org is the org of the run row, and the member is the workflow owner,
    ``workflows.owner_email``, read in that org. The owner is the decider of
    the parked decision. The node re-reads that decision with
    ``park.approved_write_digest`` in the run's org, and the write runs only
    on its yes. Then ``studio.invoke.run_workflow_write`` runs the write with
    no second card, and only when the write has the digest that the decision
    bound at the park (fix round 1). The config is read from the run's own
    pinned graph (*serialized*, the snapshot of the published version), never
    from the live draft. ONE decision clears ONE write: the seam spends the gate
    before the write, so a second call in this execution refuses. A replay
    never calls the seam, because the runner passes a stored ``ok`` output
    through (``precomputed``).

    BRAIN-5b: a run of a record change passes the same steps. Then
    ``record_write.before_write`` adds the version that the card named and the
    checks that run in the transaction of the write. Its refusals use the plain
    words of ``record_write.words``, and the run ends ``cancelled``.
    """
    spent: set[str] = set()

    async def _write(node_id: str, config: dict[str, Any]) -> dict[str, Any]:
        from gateway.routes.studio.invoke import run_workflow_write

        org = str(organization_id or "").strip()
        refused = _studio_refusal(org, trigger_kind, parked, serialized or {}, node_id)
        if refused is None and parked is not None and parked.gate in spent:
            refused = STUDIO_SPENT
        if refused is None and parked is not None:
            spent.add(parked.gate)
            try:
                _, owner = await _workflow_owner(workflow_id, org)
            except NodeExecutionError:
                if trigger_kind != "event":
                    raise
                # BRAIN-5b: the workflow was deleted after the card.
                raise NodeRefusedError(
                    record_write.words(record_write.WORKFLOW_GONE)) from None
            async with _tenant_session(org) as db:
                digest = await park.approved_write_digest(
                    db, organization_id=org, owner=owner, decision_id=parked.decision_id,
                    run_id=run_id, pause_id=parked.pause_id,
                )
            if digest is None:
                refused = STUDIO_NOT_APPROVED
        # BRAIN-5b: past `_studio_refusal`, an event run has its org on the flag.
        change = trigger_kind == "event" and refused != STUDIO_NOT_SCHEDULED
        extra: dict[str, Any] = {}
        if change and refused is None and parked is not None:
            refused, extra = await record_write.before_write(
                org=org, run_id=run_id, workflow_id=workflow_id, node_id=node_id,
                serialized=serialized or {}, owner=owner, decision_id=parked.decision_id,
                pause_id=parked.pause_id)
        if refused is not None or parked is None:
            _log.warning("workflows.studio_write_refused", run_id=run_id, reason=refused)
            if change:
                if refused == STUDIO_FLAG_OFF:
                    refused = record_write.flag_refusal(org) or refused
                raise NodeRefusedError(record_write.words(refused))
            raise NodeExecutionError(f"the Studio write did not run ({refused})")
        pinned = _pinned_config(serialized or {}, node_id)
        token = bind_tenant(org)
        try:
            result = await run_workflow_write(
                organization_id=org, member=owner,
                package_id=str(pinned.get("package_id") or ""),
                action=str(pinned.get("action") or ""), data=pinned.get("data"),
                record_id=pinned.get("record_id"), run_id=run_id, node_id=node_id,
                expected_digest=digest, decision_id=parked.decision_id, **extra,
            )
        finally:
            release_tenant(token)
        if change and not result.get("ok"):
            code = str(result.get("code") or result.get("outcome") or "")
            error = NodeRefusedError if record_write.is_refusal(code) else NodeExecutionError
            raise error(record_write.words(code, result.get("field")))
        if result.get("code") == park.RECORD_GONE:
            # WFC-4a-2b-2: the record went after the park. Plain words.
            raise NodeExecutionError(_RECORD_GONE_ERROR)
        if not result.get("ok"):
            raise NodeExecutionError(
                f"the Studio write did not run ({result.get('code') or result.get('outcome')})"
            )
        return result

    return _write


def _channel_poster(
    *,
    run_id: str,
    workflow_id: str,
    organization_id: str | None,
    serialized: dict[str, Any] | None,
    parked: ParkedApproval | None,
    test_run: bool,
    levels: dict[str, Any] | None = None,
) -> Any:
    """The channel post node's seam, with the run's facts bound in
    (CH-TEAM-2b). ``channel_post.run_post`` holds the rules. The org is the
    org of the run row, the reader is ``workflows.owner_email`` read in that
    org (:func:`_workflow_owner`), and the config comes from the run's pinned
    graph. ONE decision clears ONE post: the seam spends the gate before the
    send. A replay never calls the seam, because the runner passes a stored
    ``ok`` output through.

    *levels* holds the gates that the stored level cleared (CH-TEAM-2c,
    ``channel_post.level_grants``). Only :func:`_execute_run` makes it."""
    from gateway.routes.workflows import channel_post

    spent: set[str] = set()

    async def _post(node_id: str) -> dict[str, Any]:
        return await channel_post.run_post(
            organization_id=str(organization_id or ""), run_id=run_id,
            workflow_id=workflow_id, node_id=node_id, serialized=serialized,
            parked=parked, test_run=test_run, owner_of=_workflow_owner, spent=spent,
            levels=levels,
        )

    return _post


#: The one read of the stop (STU-J3c-1). It reads, and it writes nothing.
_SQL_WORKFLOW_STATUS = "SELECT status FROM workflows WHERE id = :wid"


def _workflow_stop_reader(
    workflow_id: str, organization_id: str | None, *, test_run: bool = False,
) -> Any:
    """The ``is_stopped`` seam of one run (STU-J3c-1), or ``None``.

    ``None`` when the run has no org, when its org is off
    ``WORKFLOW_STOP_ORGS`` (:func:`stop_flag.stop_on`), or when the run is a
    Test of the draft (*test_run*, ``runs.run_workflow`` with ``draft``). An
    author tests a fix of a disabled workflow before the enable, so a disable
    never stops that run. Then the engine reads
    nothing, and a disable leaves the run alone, as before J3c. The flag is
    read once, when the run starts or resumes.

    The callable reads ``workflows.status`` in :func:`_run_session` of the org
    of the run, so FORCE RLS binds it to that org. It runs ONE ``SELECT`` and
    writes nothing. A read that fails logs and answers False, so the run goes
    on as it does with the flag off.
    """
    if test_run or not organization_id or not stop_flag.stop_on(organization_id):
        return None

    async def _is_stopped() -> bool:
        try:
            async with _run_session(organization_id) as db:
                row = (
                    await db.execute(text(_SQL_WORKFLOW_STATUS), {"wid": workflow_id})
                ).fetchone()
        except Exception as exc:  # a failed read must not fail the run
            _log.warning(
                "workflows.stop_check_failed",
                workflow_id=workflow_id,
                error=type(exc).__name__,
            )
            return False
        return row is not None and str(row.status) == "disabled"

    return _is_stopped


def build_node_services(
    actor: str,
    workflow_id: str,
    organization_id: str | None,
    *,
    run_id: str = "",
    trigger_kind: str = "",
    serialized: dict[str, Any] | None = None,
    parked: ParkedApproval | None = None,
    test_run: bool = False,
    levels: dict[str, Any] | None = None,
    conversation: bool = False,
) -> NodeServices:
    """The node seams of one run, bound to the run's organization.

    *organization_id* has no default, so a call site that forgets it fails at
    once. The value comes from the run (:func:`_execute_run`), never from the
    ambient tenant or from node input. ``None`` means that the run carries no
    organization. Then the module read, the task write, the sweep and
    ``notify.whatsapp`` raise :class:`TenantUnbound` (task 566 S4).

    The module node reads ``organization_id`` too: ``run_module_code`` runs
    the code of a module only for an org on ``MODULE_RUN_ORGS``, and never
    for a run with no org (STU-Q15a).

    The Studio write node (STU-B2c-2d) reads *run_id*, *trigger_kind*,
    *serialized* and *parked*, each from the run (:func:`_execute_run`). Its
    defaults refuse each write: no kind is ``schedule``, and no decision is
    parked.

    ``is_stopped`` is set only for an org on ``WORKFLOW_STOP_ORGS``, and
    never for a Test of the draft (*test_run*) (:func:`_workflow_stop_reader`,
    STU-J3c-1).

    The channel post node (CH-TEAM-2b) reads *run_id*, *serialized*,
    *parked* and *test_run* (:func:`_channel_poster`). Its defaults refuse
    each post: no decision is parked. *levels* (CH-TEAM-2c) holds the gates
    that the stored level cleared, and its default clears none.
    """
    return NodeServices(
        run_agent=_agent_runner(workflow_id, organization_id),
        run_tool=_tool_runner(workflow_id, organization_id),
        get_module_code=_module_code_reader(organization_id),
        actor=actor,
        update_task=_pm_task_updater(workflow_id, organization_id),
        run_lifecycle_sweep=_pm_lifecycle_sweeper(workflow_id, organization_id),
        studio_write=_studio_writer(
            run_id=run_id, workflow_id=workflow_id, organization_id=organization_id,
            trigger_kind=trigger_kind, serialized=serialized, parked=parked,
        ),
        channel_post=_channel_poster(
            run_id=run_id, workflow_id=workflow_id, organization_id=organization_id,
            serialized=serialized, parked=parked, test_run=test_run, levels=levels,
        ),
        organization_id=organization_id,
        conversation=conversation,
        is_stopped=_workflow_stop_reader(workflow_id, organization_id, test_run=test_run),
    )


# ── Run lifecycle ────────────────────────────────────────────────────────────


@contextlib.asynccontextmanager
async def _run_session(organization_id: str | None) -> Any:
    """One session for one run-lifecycle step. It commits on a clean exit.

    A run that carries an organization uses
    ``_tenant_session(organization_id)``, for its run rows and for the module
    read and the task write of its nodes. The F13 agent entry points start
    such a run with the org of the agent run. The scans start or resume one
    with the org of the row, for a listed org only (H-328 part (b)). The org
    is never inherited from the ambient context, which is what H4 forbids.
    The one exception is the read at the approval door (:func:`resume_run`).

    A step with no organization raises :class:`TenantUnbound`, so it reads and
    writes nothing (task 566 S4). Each door passes an org since H-328 part (c).
    """
    async with _tenant_session(_require_org(organization_id)) as db:
        yield db


def _long_wait_nodes(serialized: dict[str, Any]) -> list[str]:
    """Ids of the wait nodes in *serialized* that can pause the run.

    A wait of up to ``WAIT_INLINE_MAX_SECONDS`` runs inline and never pauses.
    A longer wait, or a duration that only the trigger data decides, can
    pause. Only the wait scan resumes such a pause, and it acts only for an org
    on ``WORKFLOW_UNATTENDED_ORGS`` (H-328 part (b)). That list ships empty.
    So the F13 entry point refuses these workflows rather than start a run
    that can stay paused for good. The manual door (``runs.run_workflow``)
    refuses them only for an org that is not listed.
    """
    out: list[str] = []
    for block in serialized.get("blocks") or []:
        if str(block.get("type") or "") != "wait":
            continue
        try:
            seconds = resolve_wait_seconds(block.get("config") or {}, {})
        except NodeExecutionError:
            out.append(str(block.get("id")))
            continue
        if seconds > WAIT_INLINE_MAX_SECONDS:
            out.append(str(block.get("id")))
    return out


#: The node types that write ``pm_tasks`` with no member check.
_MEMBER_BLIND_WRITE_TYPES = frozenset({"pm_task", "pm_lifecycle"})

#: Why such a node does not run. It names no task, so it tells no one that a
#: private task exists.
_MEMBER_BLIND_REASON = "A run does not check which tasks a member can see."
#: What a run row and the approver read when a resume stops at such a node.
_RESUME_REFUSED = (
    "This run stopped at its gate, because a later node can change Projects "
    f"tasks. {_MEMBER_BLIND_REASON}"
)


def _member_blind_write_nodes(serialized: dict[str, Any]) -> list[str]:
    """Ids of the nodes in *serialized* that write tasks with no member check.

    A ``pm_task`` or ``pm_lifecycle`` node writes ``pm_tasks`` by primary key
    in the run's org. No step asks what the run's starter can see, and RLS
    binds only the tenant. So a member's agent could name another member's
    private task in the trigger payload, and the run would change that task.
    A fixed task id has the same gap, because the agent still picks the
    workflow. The sweep has it too, and it archives and closes tasks.

    :func:`run_published_workflow`, the schedule scan (``scheduler._scan_org``),
    the hook door, the event door, the manual door and :func:`resume_run`
    refuse these nodes, whether the task id is a template or fixed. The
    refusal stays until a run checks a verified member. The spec does not say
    yet which member that is (``workflows_app.md``).
    """
    return [
        str(block.get("id"))
        for block in serialized.get("blocks") or []
        if str(block.get("type") or "") in _MEMBER_BLIND_WRITE_TYPES
    ]


#: The node types that call a model (WB-46a, ``whatsapp_bots.md`` §14.3 WB-46
#: decision 7). A run that an outside contact starts has no member, so
#: ``_workflow_billing_member`` would bill the owner of the workflow.
_MODEL_NODE_TYPES = frozenset({"agent"})


def _model_nodes(serialized: dict[str, Any]) -> list[str]:
    """Ids of the nodes in *serialized* that call a model. Pure.

    The event door refuses such a version for the source ``whatsapp``
    (``triggers.dispatch_event``), so a contact outside the org starts no
    model call on the credits of the workflow owner. A step that needs a
    model waits for the ``run_as`` of WB-2."""
    return [
        str(block.get("id"))
        for block in serialized.get("blocks") or []
        if str(block.get("type") or "") in _MODEL_NODE_TYPES
    ]


def _require_org(organization_id: str | None) -> str:
    """The explicit org of an F13 entry point or of a run, or
    :class:`TenantUnbound`.

    ``_tenant_session`` falls back to the ambient tenant when it gets no
    argument. A run must name its org, so an empty value refuses here and
    never reaches that fallback.
    """
    org = str(organization_id or "").strip()
    if not org:
        raise TenantUnbound(
            "a workflow run needs its organization — none was "
            "passed, so nothing is read and nothing runs"
        )
    return org


async def load_version_serialized(
    db: Any,
    workflow_id: str,
    version: int,
) -> dict[str, Any] | None:
    row = (
        await db.execute(
            text(
                "SELECT serialized FROM workflow_versions WHERE workflow_id = :wid AND version = :v"
            ),
            {"wid": workflow_id, "v": version},
        )
    ).fetchone()
    return parse_jsonb(row.serialized, None) if row is not None else None


def _change_link(link_record: str | None, change_id: Any) -> int | None:
    """The history row of the write that caused a run (D22c-1 fix round 3),
    or None. It raises ``ValueError`` for a change with no record link, or for
    a value that is not a positive int (a bool is refused). Pure."""
    if change_id is None:
        return None
    if link_record is None:
        raise ValueError("a run names a change only with its record")
    if type(change_id) is not int or change_id <= 0:
        raise ValueError("the change of a run must be a positive whole number")
    return change_id


def _record_link(package_id: str | None, record_id: str | None) -> tuple[str | None, str | None]:
    """The link of a run to a Studio record (STU-D22c-1): both ids in their
    lower-case UUID form, or ``(None, None)``. It raises ``ValueError`` for
    one id with no other, or for a value that is not a UUID. Pure."""
    if package_id is None and record_id is None:
        return None, None
    if package_id is None or record_id is None:
        raise ValueError("a run links to a record by its package and its record, or by neither")
    out: list[str] = []
    for value in (package_id, record_id):
        if not isinstance(value, str):
            raise ValueError("the link of a run must be two UUIDs")
        try:
            canon = str(uuid.UUID(value))
        except ValueError:
            raise ValueError("the link of a run must be two UUIDs") from None
        if canon != value.lower():
            raise ValueError("the link of a run must be two UUIDs")
        out.append(canon)
    return out[0], out[1]


_LIVE_KEY_SQL = """SELECT id FROM workflow_runs WHERE conversation_key = :ck
   AND status IN ('queued', 'running', 'paused')"""


#: BRAIN-5f-3b. Two sweeps wait for each other here, and the second one finds no waiting row.
#: BRAIN-5f-3c: the number of cuts and the first time stay on the row, and the run gets none of it.
_TAKE_WAITING_SQL = f"""UPDATE workflow_runs SET status = 'running', error = NULL,
       started_at = now(), started_by = :by, version = :v, workflow_name = :name,
       trigger_payload = CAST(:tp AS jsonb) || jsonb_strip_nulls(jsonb_build_object(
         '{record_loss.CUTS}', trigger_payload -> '{record_loss.CUTS}',
         '{record_loss.FIRST}', COALESCE(
             trigger_payload -> '{record_loss.FIRST}', to_jsonb(started_at))))
 WHERE id = CAST(:id AS uuid) AND workflow_id = CAST(:wid AS uuid) AND status = 'queued'
RETURNING id"""


async def start_run(
    *,
    workflow_id: str,
    workflow_name: str,
    version: int,
    serialized: dict[str, Any],
    trigger_kind: str,
    trigger_payload: dict[str, Any],
    variables: dict[str, Any] | None = None,
    started_by: str = "",
    organization_id: str | None = None,
    delivery_key: str | None = None,
    test_run: bool = False,
    package_id: str | None = None,
    record_id: str | None = None,
    change_id: int | None = None,
    conversation: convo.Conversation | None = None,
    run_mode: str | None = None,
    waiting_id: str | None = None,
    other_input: bool = False,
) -> str:
    """Create the run row + hub entry and launch the supervised task.

    *organization_id* binds the run's writes (:func:`_run_session`). Each door
    passes it, and ``tests/unit/test_workflows_start_run_org_fence.py`` names
    each caller. The agent door (:func:`run_published_workflow`) passes the org
    of the agent run's binding. The schedule scan (``scheduler._scan_org``), the
    timer scan (``scheduler.scan_due_timers``, STU-E9a) and the hook door
    (``hooks.workflow_hook``) pass the org of the workflow row, for a listed
    org only. The event door (``triggers.dispatch_event``) passes
    the bound tenant of the emitter, for a listed org only. The emitter is a
    member request, or the WhatsApp hand-over consumer, which binds the org
    from its org list (WB-46a). The manual door
    (``runs.run_workflow``) passes the org of the row that the member read.
    Each caller refuses a node of :func:`_member_blind_write_nodes` first.

    *delivery_key* is the delivery id of a webhook (H-328 part (c)), the
    breach of a timer (STU-E9a), or ``wa_event:<ledger row id>`` of a
    WhatsApp message (WB-46a, through ``triggers.dispatch_event``). A second start with the same key for the same
    workflow writes no row and starts no task. It raises
    :class:`DuplicateDelivery` with the id of the first run.
    ``None`` means no key, so the run is never a duplicate.

    *test_run* is True only for a Test of the draft (``runs.run_workflow``).
    A disable never stops that run (STU-J3c-1).

    *package_id* and *record_id* link the run to the Studio record that
    started it (STU-D22c-1, migration 625). Server code passes both or
    neither, never a value of request input. Only two callers pass them:
    ``scheduler.scan_due_timers`` (from its own read) and
    ``triggers.dispatch_event`` (from the ContextVar of ``studio/preview.py``).
    ``tests/unit/test_workflow_runs_record_link.py`` names them. A bad link
    raises ``ValueError`` before the INSERT.

    *change_id* is the history row of the write that caused the run (fix
    round 3), from the same two callers: the door's write, or the last row
    that the timer scan read. It needs the record link.

    *conversation* is the key and the idle time of a WhatsApp conversation
    (WB-46b-1). Only ``triggers.dispatch_event`` passes it, for the source
    ``whatsapp``. A second start with a live key writes no row and raises
    :class:`ConversationBusy`.

    *run_mode* is ``RUN_MODE_SAFE`` for a safe test (FO-61a), and only
    ``safe_test.py`` passes it. Its run gets no seam that acts.

    *waiting_id* is the row of a record change that waited for a free place
    (BRAIN-5f-3b). Only ``record_queue`` passes it. The start takes that row and
    writes no second one. Each refusal comes first, so a refused start leaves the
    row in the line. When the row waits no longer, another sweep started it, and
    the call raises :class:`DuplicateDelivery`.

    *other_input* is True for a safe test with the input of a run of another member (task
    7410), and only ``safe_test.py`` passes it. The stored input gets ``core.OTHER_INPUT``, and
    the engine gets *trigger_payload* as it is.
    """
    global _ACTIVE_TOTAL
    link_package, link_record = _record_link(package_id, record_id)
    link_change = _change_link(link_record, change_id)
    # CH-TEAM-2b decision 7: the run door of the palette gate. A run with a
    # channel post refuses here, before its row, in an org that the step
    # does not open, and for a Test of the draft.
    from gateway.routes.workflows import channel_post

    # A safe test never runs the post, so the gate does not apply (FO-61a).
    refused_post = None if run_mode == RUN_MODE_SAFE else channel_post.run_refusal(
        serialized, organization_id, test_run=test_run)
    if refused_post is not None:
        raise ChannelPostRefused(channel_post.refusal_words(refused_post))
    if _ACTIVE_TOTAL >= MAX_CONCURRENT_RUNS:
        raise RunRejected("the platform run concurrency limit is reached — retry shortly")
    if _ACTIVE_BY_WORKFLOW.get(workflow_id, 0) >= MAX_CONCURRENT_RUNS_PER_WORKFLOW:
        raise RunRejected("this workflow already has the maximum concurrent runs")

    run_id = waiting_id or str(uuid.uuid4())
    async with _run_session(organization_id) as db:
        result = await db.execute(text(_TAKE_WAITING_SQL), {
            "id": waiting_id, "wid": workflow_id, "name": workflow_name, "v": version,
            "tp": json.dumps(trigger_payload, default=str), "by": started_by,
        }) if waiting_id is not None else await db.execute(
            text(
                """INSERT INTO workflow_runs
                   (id, workflow_id, workflow_name, version, trigger_kind,
                    trigger_payload, status, started_by, delivery_key,
                    package_id, record_id, change_id, conversation_key, run_mode)
                   VALUES (:id, :wid, :name, :v, :tk,
                           :tp ::jsonb, 'running', :by, :dk,
                           CAST(:pkg AS uuid), CAST(:rec AS uuid),
                           CAST(:chg AS bigint), :ck, :mode)
                   ON CONFLICT DO NOTHING
                   RETURNING id"""
            ),
            {
                "id": run_id,
                "wid": workflow_id,
                "name": workflow_name,
                "v": version,
                "tk": trigger_kind,
                "tp": json.dumps({**trigger_payload, OTHER_INPUT: True} if other_input
                                 else trigger_payload, default=str),
                "by": started_by,
                "dk": delivery_key,
                "pkg": link_package,
                "rec": link_record,
                "chg": link_change,
                "ck": conversation.key if conversation else None,
                "mode": run_mode,
            },
        )
        # Only a set key can conflict: the partial unique indexes of the
        # migrations 420 and 816 skip NULL, and the id is a new UUID. So a run
        # with no key never reads the result.
        if waiting_id is not None and result.fetchone() is None:
            raise DuplicateDelivery(waiting_id)
        keyed = delivery_key is not None or conversation is not None
        if keyed and result.fetchone() is None:
            # The index refused the row, so this is a replayed delivery.
            first = (
                await db.execute(
                    text(
                        "SELECT id FROM workflow_runs "
                        "WHERE workflow_id = :wid AND delivery_key = :dk"
                    ),
                    {"wid": workflow_id, "dk": delivery_key},
                )
            ).fetchone()
            if first is not None:
                raise DuplicateDelivery(str(first.id))
            if conversation is not None:
                live = (await db.execute(text(_LIVE_KEY_SQL), {"ck": conversation.key})).fetchone()
                raise ConversationBusy("" if live is None else str(live.id))
            # pragma: no cover - the conflict names a row
            raise RunRejected("the run row was not written — retry shortly")

    _HUBS[run_id] = RunHub()
    _ACTIVE_TOTAL += 1
    _ACTIVE_BY_WORKFLOW[workflow_id] = _ACTIVE_BY_WORKFLOW.get(workflow_id, 0) + 1
    asyncio.get_running_loop().create_task(
        _execute_run(
            run_id=run_id,
            workflow_id=workflow_id,
            workflow_name=workflow_name,
            serialized=serialized,
            trigger_payload=trigger_payload,
            variables=variables or {},
            started_by=started_by,
            trigger_kind=trigger_kind,
            organization_id=organization_id,
            test_run=test_run,
            conversation=conversation,
            run_mode=run_mode,
        ),
        name=f"workflow-run:{run_id}",
    )
    return run_id


class RunRejected(Exception):
    """The run was refused before starting (concurrency limits)."""


class ChannelPostRefused(RunRejected):
    """A run with a channel post that its org may not run (CH-TEAM-2b
    decision 7). A door that catches :class:`RunRejected` refuses it too. The
    message is the plain words of ``channel_post.refusal_words``."""


class ConversationBusy(RunRejected):
    """A run of this conversation key is live (WB-46b-1). No row was written.
    ``run_id`` is that run, or "" when it ended in the meantime."""

    def __init__(self, run_id: str) -> None:
        super().__init__("a run of this conversation is live")
        self.run_id = run_id


class DuplicateDelivery(Exception):
    """A webhook delivery with this key already started a run (H-328 (c)).

    ``run_id`` is the id of the first run. No second row and no task exist.
    """

    def __init__(self, run_id: str) -> None:
        super().__init__(run_id)
        self.run_id = run_id


async def record_skipped_run(
    *,
    workflow_id: str,
    workflow_name: str,
    version: int,
    trigger_kind: str,
    trigger_payload: dict[str, Any],
    reason: str,
    organization_id: str | None = None,
    delivery_key: str | None = None,
) -> str | None:
    """Write a terminal run row for a trigger that fired but could not run.

    *delivery_key* is the key of the record change that got no run (BRAIN-5f-3a,
    ``record_loss.key``). A second row with that key is not written, and the
    answer is ``None``.

    *organization_id* binds the write (:func:`_run_session`). The scan passes
    the org of the workflow row. An org that is not on the allowlist writes
    nothing and returns ``None``, so a refused org leaves no row (H-328 (b)).

    The schedule scanner CAS-claims ``last_fired_at`` *before* it starts the
    run, because the claim is what stops two workers double-firing one tick.
    That ordering means a tick refused afterwards — the workflow is already at
    its concurrency cap, or its published version has gone missing — is
    consumed and never re-offered. Without this row the maker sees a gap in run
    history with no explanation, which is the single most corrosive thing an
    automation tool can do.

    Recorded as ``cancelled``, not ``failed``: the workflow did not break, the
    platform declined to start it. That distinction is load-bearing — the R2
    auto-disable policy counts consecutive *failures*, and being busy must
    never take a healthy automation offline.
    """
    if organization_id and not unattended.org_allowed(organization_id):
        _log.warning("workflows.skipped_run_org_not_listed", workflow_id=workflow_id)
        return None
    run_id = str(uuid.uuid4())
    try:
        async with _run_session(organization_id) as db:
            result = await db.execute(
                text(
                    """INSERT INTO workflow_runs
                       (id, workflow_id, workflow_name, version, trigger_kind,
                        trigger_payload, status, error, started_by, finished_at,
                        delivery_key)
                       VALUES (:id, :wid, :name, :v, :tk, :tp ::jsonb,
                               'cancelled', :err, 'scheduler', now(), :dk)
                       ON CONFLICT DO NOTHING RETURNING id"""
                ),
                {
                    "id": run_id,
                    "wid": workflow_id,
                    "name": workflow_name,
                    "v": version,
                    "tk": trigger_kind,
                    "tp": json.dumps(trigger_payload, default=str),
                    "err": reason[:500],
                    "dk": delivery_key,
                },
            )
            if delivery_key is not None and result.fetchone() is None:
                return None
    except Exception as exc:  # pragma: no cover - best effort bookkeeping
        _log.warning(
            "workflows.skipped_run_persist_failed",
            workflow_id=workflow_id,
            error=str(exc)[:160],
        )
        return None
    _log.warning(
        "workflows.tick_skipped",
        workflow_id=workflow_id,
        workflow_name=workflow_name,
        reason=reason[:160],
    )
    publish_workflow_activity(
        workflow_id,
        workflow_name,
        phase="end",
        run_id=run_id,
        status="cancelled",
        reason=reason[:160],
        organization_id=organization_id,
    )
    return run_id


#: True in the task of a workflow run, and in each task that it starts (task
#: 6820). :func:`no_person_reason` reads it.
_INSIDE_RUN: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "acb_inside_workflow_run", default=False,
)


@contextlib.contextmanager
def _inside_run_scope() -> Iterator[None]:
    """Mark this task as the task of a workflow run."""
    token = _INSIDE_RUN.set(True)
    try:
        yield
    finally:
        _INSIDE_RUN.reset(token)


def no_person_reason() -> str | None:
    """Why no member of a chat waits for the call on this frame, or None (task
    6820). The tool ``run_workflow`` asks it before its card.

    ``workflow_step``: a step of a workflow run makes the call. The run task
    copies the context of what started it, so a step of a run that a chat
    started looks like a call of that chat. But that chat can be over, and
    nobody would answer the card. ``no_person_scope``: the run is marked
    (AUTO-7a). None is no proof of a person, so the caller must fail closed.
    """
    from acb_common.no_person import no_person_present

    if _INSIDE_RUN.get():
        return "workflow_step"
    return "no_person_scope" if no_person_present() else None


async def _execute_run(
    *,
    run_id: str,
    workflow_id: str,
    workflow_name: str,
    serialized: dict[str, Any],
    trigger_payload: dict[str, Any],
    variables: dict[str, Any],
    started_by: str,
    # Deliberately not defaulted: the auto-disable policy only counts
    # unattended kinds, so a call site that forgets to pass this would make the
    # policy silently never fire. Required means the compiler asks instead.
    trigger_kind: str,
    precomputed: dict[str, Any] | None = None,
    resolved_approvals: set[str] | None = None,
    elapsed_waits: set[str] | None = None,
    organization_id: str | None = None,
    parked: ParkedApproval | None = None,
    done_human_steps: dict[str, str] | None = None,
    test_run: bool = False,
    conversation: convo.Conversation | None = None,
    received_messages: dict[str, dict[str, str]] | None = None,
    run_mode: str | None = None,
) -> None:
    global _ACTIVE_TOTAL
    actor = f"workflow:{workflow_name or workflow_id}"
    publish_workflow_activity(
        workflow_id,
        workflow_name,
        user=started_by or None,
        phase="start",
        run_id=run_id,
        organization_id=organization_id,
    )
    _hub_emit(run_id, {"event": "run", "status": "running"})

    def emit(node_id: str, status: str, detail: dict[str, Any]) -> None:
        _hub_emit(
            run_id,
            {
                "event": "node",
                "node_id": node_id,
                "status": status,
                **_safe_detail(detail),
            },
        )

    # H-152: the WHOLE run acts for its billing member, not only the agent
    # node. A tool node can emit an event whose sink starts an agent run
    # (`projects/agent_dispatch.py`), and that run inherits this task's
    # member. Closed as the last act of the `finally` below. An unresolved
    # member binds nothing, so a manual run keeps its clicker as before.
    from acb_common import job_member_scope
    from acb_common.no_person import no_person_scope

    member_scope = contextlib.ExitStack()
    member_scope.enter_context(_inside_run_scope())  # task 6820
    # AUTO-7a (`proactive_agent.md` §4.2): nobody watches these kinds. The kind
    # is a literal of the starting code or the stored run row, never a payload.
    # An elapsed wait has no person present either, whatever the kind: the wait
    # scan resumes it, and nobody decides anything (H-328 part (b)). The wait
    # comes from the `reason` of the stored pause row (`resume_run`).
    # A done human step is the same: the task scan resumes it (STU-E4). So is
    # a message: a contact outside the org sends it (WB-46b-1).
    if (
        trigger_kind in UNATTENDED_TRIGGERS
        or elapsed_waits or done_human_steps or received_messages
    ):
        member_scope.enter_context(no_person_scope())
    billing_member = await _workflow_billing_member(workflow_id)
    if billing_member:
        member_scope.enter_context(
            job_member_scope(billing_member, app="workflows", agent="workflows.automation")
        )

    from gateway.routes.workflows import channel_post

    status = "failed"
    error: str | None = None
    try:
        # CH-TEAM-2c: a channel post at Act and report clears its gate with
        # no park. Each other gate parks as in CH-TEAM-2b (fail closed).
        levels = await channel_post.level_grants(
            organization_id=organization_id, workflow_id=workflow_id,
            workflow_name=workflow_name, serialized=serialized, parked=parked,
            test_run=test_run, owner_of=_workflow_owner,
        )
        approvals = set(resolved_approvals or ()) | {g.gate for g in levels.values()}
        outcome = await execute_workflow(
            serialized,
            trigger_payload,
            safe_services(actor, organization_id)
            if run_mode == RUN_MODE_SAFE
            else build_node_services(
                actor, workflow_id, organization_id, run_id=run_id,
                trigger_kind=trigger_kind, serialized=serialized, parked=parked,
                test_run=test_run, levels=levels, conversation=conversation is not None,
            ),
            variables=variables,
            emit=emit,
            precomputed=precomputed,
            resolved_approvals=approvals,
            elapsed_waits=elapsed_waits,
            done_human_steps=done_human_steps,
            received_messages=received_messages,
        )
        status, error = outcome.status, outcome.error
        first = outcome.paused_nodes[0] if status == "paused" and outcome.paused_nodes else ""
        if conversation and organization_id and convo.is_message_node(serialized, first):
            # WB-46b-1: one transaction writes the pause and the status. No
            # proposal and no decision: the next message resumes the run.
            status, error = await convo.hold(
                organization_id=organization_id, run_id=run_id, node_id=first,
                conversation=conversation, outcome=outcome,
                snapshot=_pause_snapshot(
                    serialized=serialized, trigger_payload=trigger_payload,
                    variables=variables, workflow_id=workflow_id,
                    workflow_name=workflow_name, started_by=started_by,
                    action_id=None, resume_at=None,
                ),
            )
            return
        await _finish_run(
            run_id,
            status=status,
            error=error,
            variables=outcome.state,
            node_results=outcome.node_results,
            outputs=outcome.outputs,
            organization_id=organization_id,
            only_running=conversation is not None,
        )
        if status == "paused" and outcome.paused_nodes:
            node_id = outcome.paused_nodes[0]
            held = await _hold_at_gate(
                run_id=run_id,
                workflow_id=workflow_id,
                workflow_name=workflow_name,
                node_id=node_id,
                serialized=serialized,
                trigger_payload=trigger_payload,
                variables=variables,
                started_by=started_by,
                resume_at=outcome.wait_until.get(node_id),
                organization_id=organization_id,
                test_run=test_run,
                conversation=conversation,
                trigger_kind=trigger_kind,
            )
            if held is not None:
                # A refused hold ended the run `failed` in the row. The hub, the
                # activity feed and the health streak must say the same (STU-E4).
                status, error = held
    except Exception as exc:  # engine bugs must still close the run out
        error = f"{type(exc).__name__}: {exc}"[:500]
        _log.warning("workflows.run_crashed", run_id=run_id, error=error)
        await _finish_run(
            run_id,
            status="failed",
            error=error,
            variables={},
            node_results={},
            outputs=[],
            organization_id=organization_id,
            only_running=conversation is not None,
        )
    finally:
        _ACTIVE_TOTAL = max(0, _ACTIVE_TOTAL - 1)
        remaining = _ACTIVE_BY_WORKFLOW.get(workflow_id, 1) - 1
        if remaining <= 0:
            _ACTIVE_BY_WORKFLOW.pop(workflow_id, None)
        else:
            _ACTIVE_BY_WORKFLOW[workflow_id] = remaining
        _hub_emit(run_id, {"event": "run", "status": status, "error": error})
        _hub_close(run_id)
        publish_workflow_activity(
            workflow_id,
            workflow_name,
            user=started_by or None,
            phase="end",
            run_id=run_id,
            status=status,
            organization_id=organization_id,
            # STU-J3c-1: a stop names its reason, as the resume refusal does.
            **({"reason": WORKFLOW_STOPPED} if error == WORKFLOW_STOPPED else {}),
        )
        try:
            # CH-TEAM-2c (D131.6): a failed run sets each channel post of the
            # workflow back to Ask each run. It never raises.
            await channel_post.set_back_on_failure(
                organization_id=organization_id, workflow_id=workflow_id,
                workflow_name=workflow_name, serialized=serialized, status=status,
                test_run=test_run, owner_of=_workflow_owner,
            )
            await evaluate_automation_health(
                workflow_id,
                workflow_name,
                trigger_kind=trigger_kind,
                status=status,
                organization_id=organization_id,
            )
        finally:
            member_scope.close()


def _safe_detail(detail: dict[str, Any]) -> dict[str, Any]:
    """Keep hub/SSE events small: clamp big node outputs to a preview."""
    out = dict(detail)
    output = out.get("output")
    if output is not None:
        try:
            encoded = json.dumps(output, default=str)
        except (TypeError, ValueError):
            encoded = str(output)
        if len(encoded) > 8000:
            out["output"] = {"_truncated": True, "preview": encoded[:8000]}
    return out


async def _finish_run(
    run_id: str,
    *,
    status: str,
    error: str | None,
    variables: dict[str, Any],
    node_results: dict[str, Any],
    outputs: list[Any],
    organization_id: str | None = None,
    only_running: bool = False,
) -> None:
    """Write the end, or the pause, of a run. *only_running* (a conversation,
    WB-46b-1) writes nothing when the scan already ended the run, so a late
    write never takes its key again."""
    # BRAIN-5f-3c: a process that goes on after its run came again writes nothing.
    guard = (" AND status = 'running'" if only_running else "") + record_again.NOT_AGAIN
    try:
        async with _run_session(organization_id) as db:
            # A paused run has not finished — finished_at stays NULL until
            # the resumed execution reaches a terminal status.
            finished = "now()" if status != "paused" else "NULL"
            await db.execute(
                text(
                    f"""UPDATE workflow_runs SET
                         status = :status, error = :error,
                         variables = :variables ::jsonb,
                         node_results = :node_results ::jsonb,
                         output = :output ::jsonb,
                         finished_at = {finished}
                       WHERE id = :id{guard}"""
                ),
                {
                    "id": run_id,
                    "status": status,
                    "error": error,
                    "variables": json.dumps(variables, default=str),
                    "node_results": json.dumps(node_results, default=str),
                    "output": json.dumps(outputs, default=str),
                },
            )
    except Exception as exc:  # pragma: no cover - best effort persistence
        _log.warning("workflows.finish_persist_failed", run_id=run_id, error=str(exc)[:160])


async def reconcile_orphaned_runs() -> int:
    """Startup sweep (spec §3.3 honesty): mark previous-process runs failed.

    Runs execute as supervised asyncio tasks inside the gateway process, so a
    row still ``running`` when this process boots belonged to a process that
    died — it can never finish. ``runs.py`` already patches such rows lazily
    per read; this sweep persists the truth once at startup so lists, the
    F13 agent tools, and anything else reading the table agree immediately.
    ``paused`` rows are deliberately untouched: resume rebuilds everything
    from the pause snapshot, so they legitimately survive restarts.

    WS-29 launch-defang kill-switch (default ON), same flag as the cron scanner
    — WORKFLOW_SCHEDULER_ENABLED gates the whole workflow scheduling subsystem,
    this reconciler included. The RLS-cutover runbook sets it false so neither
    writes UNBOUND under FORCE ROW LEVEL SECURITY (the sweep is out of launch
    scope and not yet tenant-bound, H4 slice 6c). The gate lives HERE, inside
    the function — never as an ``if`` at the gateway call site. Returns 0 (no
    rows reconciled) when disabled.

    **H-328 part (b): one pass for each LISTED org.** The sweep loops over
    :func:`_organization_ids`, skips an org that is not on
    ``WORKFLOW_UNATTENDED_ORGS``, and binds each listed org with
    :func:`_run_session`. Until the owner lists an org, it reads and writes no
    run row. It marks rows ``failed`` and sends nothing and spends nothing. It
    covers only listed orgs, because a ``failed`` unattended row counts toward
    the auto-disable streak, and ``runs.py`` still patches an orphan lazily on
    each read for every other org.

    BRAIN-5b: for an org on ``WORKFLOW_STUDIO_WRITE_ORGS``, a run that died
    between the yes of its owner and the write goes back on its card first
    (``record_write.repark_unwritten``). It is then ``paused``, so the sweep
    leaves it alone. BRAIN-5f-3c: a run that died before its card ends, and its
    record change waits for a new start (``record_again.at_start``).
    """
    if os.getenv("WORKFLOW_SCHEDULER_ENABLED", "").strip().lower() in {
        "0", "false", "no", "off",
    }:
        _log.info("workflows.reconcile_disabled")
        return 0
    count = 0
    try:
        orgs = await _organization_ids()
    except Exception as exc:  # best effort — reads still self-heal lazily
        _log.warning("workflows.reconcile_failed", error=str(exc)[:160])
        return 0
    for org in orgs:
        if not unattended.org_allowed(org):
            continue
        try:
            # Not in the session below: each run has a transaction of its own.
            await record_again.at_start(org)
            async with _run_session(org) as db:
                await record_write.repark_unwritten(db, org)
                result = await db.execute(
                    text(
                        """UPDATE workflow_runs SET
                             status = 'failed',
                             error = COALESCE(error, 'interrupted by a platform restart'),
                             finished_at = now()
                           WHERE status = 'running'"""
                    ),
                )
                count += int(result.rowcount or 0)
        except Exception as exc:  # one org must not hide the others
            _log.warning("workflows.reconcile_failed", error=str(exc)[:160])
    if count:
        _log.info("workflows.orphaned_runs_reconciled", count=count)
    return count


# ── Automation health (spec R2 — silent drift) ───────────────────────────────


async def evaluate_automation_health(
    workflow_id: str,
    workflow_name: str,
    *,
    trigger_kind: str,
    status: str,
    organization_id: str | None = None,
) -> bool:
    """Disable a published workflow whose unattended runs keep failing.

    *organization_id* is the org of the run row (H-328 part (b)). The read and
    the disable bind it with :func:`_run_session`. An org that is not on the
    allowlist counts nothing and disables nothing, so a workflow of an unlisted
    org never auto-disables. A run with no org counts nothing.

    Spec R2 asks for a "disabled-on-repeated-failure policy with notification"
    because a published workflow keeps firing on its schedule long after the
    business around it moved on — and nobody reads a run list that has been
    green for six months. ``AUTO_DISABLE_AFTER`` consecutive failures from
    unattended triggers is the platform admitting the automation is broken and
    stopping it, rather than failing loudly into an empty room forever.

    Three deliberate narrowings keep this from firing on a working system:

    - **Unattended triggers only** (``UNATTENDED_TRIGGERS``). A maker debugging
      with the Run button must never disable production.
    - **Consecutive**, derived from ``workflow_runs`` rather than a counter
      column: one success breaks the streak with no bookkeeping to get wrong,
      and the number always matches the history a human reads.
    - **Only runs after ``health_since``**, which publish/rollback/enable reset.
      Without that window a re-enabled workflow would re-disable on its next
      failure, since the old failures are still the newest rows.

    Notification is in-product: the reason is persisted on the workflow (the
    gallery and editor show it), a warning is logged, and the activity feed
    gets a ``disabled`` event so it surfaces in /observability. Outward
    notification (email the owner) is an outward write and belongs to the
    Action Broker path, not here.

    Returns True when this call is the one that disabled the workflow.
    """
    if status != "failed" or trigger_kind not in UNATTENDED_TRIGGERS:
        return False
    if organization_id and not unattended.org_allowed(organization_id):
        return False
    reason = (
        f"Auto-disabled after {AUTO_DISABLE_AFTER} consecutive failed runs "
        "from unattended triggers. Fix the workflow, then re-enable it."
    )
    try:
        async with _run_session(organization_id) as db:
            rows = (
                await db.execute(
                    text(
                        f"""SELECT r.status FROM workflow_runs r
                              JOIN workflows w ON w.id = r.workflow_id
                             WHERE r.workflow_id = :wid
                               AND w.status = 'published'
                               AND r.trigger_kind IN ({_UNATTENDED_SQL})
                               AND r.status IN ('succeeded', 'failed', 'cancelled')
                               AND (w.health_since IS NULL
                                    OR r.started_at > w.health_since)
                             ORDER BY r.started_at DESC
                             LIMIT :limit"""
                    ),
                    {"wid": workflow_id, "limit": AUTO_DISABLE_AFTER},
                )
            ).fetchall()
            if len(rows) < AUTO_DISABLE_AFTER or any(r.status != "failed" for r in rows):
                return False
            # CAS on status: two runs failing at once, or a human disabling
            # concurrently, must produce exactly one disable.
            result = await db.execute(
                text(
                    """UPDATE workflows SET status = 'disabled',
                           disabled_reason = :reason, disabled_at = now(),
                           updated_at = now()
                       WHERE id = :id AND status = 'published'"""
                ),
                {"id": workflow_id, "reason": reason},
            )
            if not result.rowcount:
                return False
    except Exception as exc:  # a health check must never fail a run
        _log.warning(
            "workflows.health_check_failed",
            workflow_id=workflow_id,
            error=str(exc)[:160],
        )
        return False
    _log.warning(
        "workflows.auto_disabled",
        workflow_id=workflow_id,
        workflow_name=workflow_name,
        consecutive_failures=AUTO_DISABLE_AFTER,
    )
    publish_workflow_activity(
        workflow_id,
        workflow_name,
        phase="disabled",
        status="auto_disabled",
        reason=reason,
        consecutive_failures=AUTO_DISABLE_AFTER,
        organization_id=organization_id,
    )
    return True


# ── Approval pause / resume (spec F11 — rides the Action Broker inbox) ───────


async def _hold_at_gate(
    *,
    run_id: str,
    workflow_id: str,
    workflow_name: str,
    node_id: str,
    serialized: dict[str, Any],
    trigger_payload: dict[str, Any],
    variables: dict[str, Any],
    started_by: str,
    resume_at: float | None = None,
    organization_id: str | None = None,
    test_run: bool = False,
    conversation: convo.Conversation | None = None,
    trigger_kind: str = "schedule",
) -> tuple[str, str | None] | None:
    """Persist the pause; for an APPROVAL gate, also file the inbox proposal.

    Approval (``resume_at`` is None): the proposal (action
    ``workflow.resume_run``) lands in ``pending_actions`` exactly like any
    outward write — the operator sees it at /approvals and approving it fires
    this package's registered broker handler, which resumes the run.

    Long wait (``resume_at`` set): nobody decides anything, so no proposal is
    filed — the snapshot simply carries a deadline and the schedule scanner
    resumes the run once it passes. Either way everything a resume needs
    travels in the snapshot, so even a draft test run (no published version to
    reload) resumes cleanly, and the pause outlives a gateway restart.

    ⚠️ **Park and ask (AUTO-7b).** An approval gate of a run with no person
    present asks the workflow's owner through ONE decision, when
    ``AUTO_PARK_ORGS`` and ``DECISIONS_ORGS`` list the run's org
    (:func:`_park_with_decision`). Then no proposal is filed. In each other
    case the gate takes the broker door below, as AUTO-7a left it.

    ⚠️ **A gate above a channel post (CH-TEAM-2b decision 1)** always parks
    for the owner (:func:`_park_channel_post`), attended or not. It never
    takes the broker door, and a refusal fails the run with no card.

    ⚠️ **A gate above a Studio write (BRAIN-5b).** With the org on
    ``WORKFLOW_STUDIO_WRITE_ORGS``, each run but a schedule run goes to
    ``record_write.hold``. It parks a run of a record change for the owner, and
    it ends each other run with plain words. It never takes the broker door.
    """
    from gateway.routes.workflows import channel_post

    def snapshot_with(action_id: str | None = None) -> dict[str, Any]:
        stored = _pause_snapshot(
            serialized=serialized, trigger_payload=trigger_payload,
            variables=variables, workflow_id=workflow_id,
            workflow_name=workflow_name, started_by=started_by,
            action_id=action_id, resume_at=resume_at,
        )
        if conversation is not None:
            # WB-46b-1: a later wait for a message keeps the idle time.
            stored[convo.IDLE_FIELD] = conversation.idle_minutes
        return stored

    if resume_at is None and channel_post.post_below(serialized, node_id) is not None:
        return await _park_channel_post(
            run_id=run_id, workflow_id=workflow_id, workflow_name=workflow_name,
            node_id=node_id, serialized=serialized,
            snapshot=snapshot_with(),
            organization_id=organization_id, test_run=test_run,
        )
    node_label = next(
        (
            str(b.get("label") or node_id)
            for b in serialized.get("blocks", [])
            if str(b.get("id")) == node_id
        ),
        node_id,
    )
    if human_step.is_human_step(serialized, node_id):
        # STU-E4: a task for a person, and a pause until it is done. No broker
        # card and no decision: the task scan resumes the run.
        return await _hold_at_human_step(
            run_id=run_id, workflow_id=workflow_id, workflow_name=workflow_name,
            node_id=node_id,
            snapshot=snapshot_with(),
            organization_id=organization_id,
        )
    is_wait = resume_at is not None
    if (not is_wait and trigger_kind == "schedule"
            and (ended := record_write.schedule_refusal(serialized, node_id)) is not None):
        await _fail_paused_run(run_id, organization_id, ended[1], status=ended[0])
        return ended
    if (not is_wait and trigger_kind != "schedule" and studio_write_on(organization_id)
            and record_write.gate_is_for_write(serialized, node_id)):
        ended = await record_write.hold(
            run_id=run_id, workflow_id=workflow_id, workflow_name=workflow_name,
            node_id=node_id, node_label=node_label, serialized=serialized,
            snapshot=snapshot_with(), organization_id=organization_id,
            owner_of=_workflow_owner, session=_run_session,
        )
        if ended is None:
            return None
        again = await record_again.at_gate(
            str(organization_id or ""), run_id, workflow_id, serialized, ended[1])
        if again is not None:
            return ended[0], again
        await _fail_paused_run(
            run_id, organization_id, ended[1], status=ended[0],
            lost=record_loss.at_gate(ended[1]),
            stored="running" if ended[1] == record_write.STILL_RUNNING else "paused")
        return ended
    if not is_wait and await _park_with_decision(
        run_id=run_id,
        workflow_id=workflow_id,
        workflow_name=workflow_name,
        node_id=node_id,
        node_label=node_label,
        snapshot=snapshot_with(),
        organization_id=organization_id,
    ):
        return
    action_id: str | None = None
    if not is_wait:
        try:
            from action_broker.broker import AuthorityTier, propose, submit

            proposal = propose(
                actor=f"workflow:{workflow_name or workflow_id}",
                action="workflow.resume_run",
                target=f"workflow_run:{run_id}",
                payload={
                    "run_id": run_id,
                    "workflow_id": workflow_id,
                    "workflow_name": workflow_name,
                    "node_id": node_id,
                    "node_label": node_label,
                    "requested_by": started_by,
                },
                authority=AuthorityTier.SUGGEST,  # always NEEDS_APPROVAL
                destructive=False,
            )
            result = await submit(proposal)
            action_id = str(result.get("action_id") or "") or None
        except Exception as exc:
            _log.warning("workflows.approval_propose_failed", run_id=run_id, error=str(exc)[:160])
    try:
        async with _run_session(organization_id) as db:
            await db.execute(
                text(
                    """INSERT INTO workflow_run_pauses
                       (run_id, node_id, snapshot, reason, status)
                       VALUES (:run_id, :node_id, :snapshot ::jsonb,
                               :reason, 'pending')"""
                ),
                {
                    "run_id": run_id,
                    "node_id": node_id,
                    "reason": "wait" if is_wait else "approval",
                    "snapshot": json.dumps(
                        snapshot_with(action_id),
                        default=str,
                    ),
                },
            )
    except Exception as exc:  # pragma: no cover - best effort persistence
        _log.warning("workflows.pause_persist_failed", run_id=run_id, error=str(exc)[:160])


def _pause_snapshot(
    *,
    serialized: dict[str, Any],
    trigger_payload: dict[str, Any],
    variables: dict[str, Any],
    workflow_id: str,
    workflow_name: str,
    started_by: str,
    action_id: str | None,
    resume_at: float | None,
) -> dict[str, Any]:
    """What a resume needs, in the key order that the pause row has always
    stored. Both doors of :func:`_hold_at_gate` write it."""
    return {
        "serialized": serialized,
        "trigger_payload": trigger_payload,
        "variables": variables,
        "workflow_id": workflow_id,
        "workflow_name": workflow_name,
        "started_by": started_by,
        "action_id": action_id,
        "resume_at": resume_at,
    }


#: The error of a run whose gate clears a Studio write that does not resolve.
_WRITE_UNRESOLVED_ERROR = (
    "The approval step clears a Studio write that its owner cannot run: the app, "
    "the action or the owner's access is missing. Nothing was written."
)
#: WFC-4a-2b-2. The error of a run whose update names a record that is gone,
#: at the park or at the write.
_RECORD_GONE_ERROR = (
    "The record that this step changes is gone. Nothing was written (record_gone)."
)
#: WFC-4a-2b-2 fix round. The errors of a run whose node the plan refuses.
#: The keys are ``invoke.WORKFLOW_NO_DELETE`` and ``invoke.WORKFLOW_VERB_MISMATCH``.
_DELETE_REFUSED_ERROR = (
    "This step deletes a record, and a workflow cannot delete. Nothing was written "
    "(workflow_delete_refused)."
)
_VERB_MISMATCH_ERROR = (
    "This step's action and its record do not match. Nothing was written "
    "(write_verb_mismatch)."
)


def _gate_fail_words(reason: str) -> str | None:
    """The error of a park refusal that fails the run with no card, or None
    for a refusal that takes the broker door (fix round 2, WFC-4a-2b-2)."""
    from gateway.routes.studio.invoke import WORKFLOW_NO_DELETE, WORKFLOW_VERB_MISMATCH

    return {
        park.WRITE_UNRESOLVED: _WRITE_UNRESOLVED_ERROR,
        park.RECORD_GONE: _RECORD_GONE_ERROR,
        WORKFLOW_NO_DELETE: _DELETE_REFUSED_ERROR,
        WORKFLOW_VERB_MISMATCH: _VERB_MISMATCH_ERROR,
    }.get(reason)


async def _fail_unresolved_write(
    run_id: str, organization_id: str, error: str = _WRITE_UNRESOLVED_ERROR,
) -> None:
    """End a paused run as ``failed`` before any pause row or card exists
    (fix round 2). The guard on ``paused`` changes no other state. *error*
    comes from :func:`_gate_fail_words`."""
    try:
        async with _run_session(organization_id) as db:
            await db.execute(
                text(
                    "UPDATE workflow_runs SET status = 'failed', error = :error, "
                    "finished_at = now() WHERE id = :id AND status = 'paused'"
                ),
                {"id": run_id, "error": error},
            )
    except Exception as exc:  # pragma: no cover - best effort persistence
        _log.warning("workflows.unresolved_fail_failed", run_id=run_id, error=str(exc)[:160])


async def _end_skipped_run(
    run_id: str, organization_id: str | None, *, gate: str, post_node: str, reason: str,
    day: str,
) -> None:
    """End a paused run as ``succeeded`` with no post (CH-TEAM-3b): the
    computed post of the gate *gate* skipped this run. The node results of
    the gate and the post name the reason, and the guard on ``paused``
    changes no other state."""
    from gateway.routes.workflows import channel_post

    patch = {
        gate: {"status": "skipped", "skipped": reason},
        post_node: {"status": "ok", "output": channel_post.skip_result(reason, day)},
    }
    try:
        async with _run_session(organization_id) as db:
            await db.execute(
                text(
                    "UPDATE workflow_runs SET status = 'succeeded', error = NULL, "
                    "node_results = COALESCE(node_results, '{}'::jsonb) "
                    "|| CAST(:patch AS jsonb), finished_at = now() "
                    "WHERE id = CAST(:id AS uuid) AND status = 'paused'"
                ),
                {"id": run_id, "patch": json.dumps(patch)},
            )
    except Exception as exc:  # pragma: no cover - best effort persistence
        _log.warning("workflows.paused_skip_failed", run_id=run_id, error=str(exc)[:160])


async def _fail_paused_run(
    run_id: str, organization_id: str | None, error: str, *, status: str = "failed",
    lost: str | None = None, stored: str = "paused",
) -> None:
    """End a paused run as ``failed`` with a plain *error* (STU-E4), or as
    ``cancelled`` when the platform skipped it (*status*, BRAIN-5b). The guard
    on ``paused`` changes no other state. *lost* is the reason for the owner when
    a record change met a condition (``record_loss``). Each other run ignores it.
    *stored* is ``running`` only when the pause itself was never written (BRAIN-5f-3c)."""
    mark = "" if lost is None else record_loss.MARK
    try:
        async with _run_session(organization_id) as db:
            await db.execute(
                text(
                    f"UPDATE workflow_runs r SET status = :status, error = :error{mark}, "
                    "finished_at = now() WHERE id = CAST(:id AS uuid) AND status = :stored"
                ),
                {"id": run_id, "error": error[:500], "status": status, "stored": stored,
                 **({"lost": lost} if mark else {})},
            )
    except Exception as exc:  # pragma: no cover - best effort persistence
        _log.warning("workflows.paused_fail_failed", run_id=run_id, error=str(exc)[:160])


async def _hold_at_human_step(
    *,
    run_id: str,
    workflow_id: str,
    workflow_name: str,
    node_id: str,
    snapshot: dict[str, Any],
    organization_id: str | None,
) -> tuple[str, str] | None:
    """STU-E4: make the task of a human step and pause the run on it.

    The task and the pause row commit in ONE ``_run_session(org)``
    (:func:`human_step.open_step`). The run needs an org that
    ``WORKFLOW_UNATTENDED_ORGS`` lists, because only the task scan resumes it.
    Without one, or when the step is refused or any write fails, nothing
    commits and the run ends ``failed`` with a plain message. After the commit
    it bumps the assignee's My Day version, because the task sends no event.

    Returns ``("failed", error)`` when the hold ended the run, so the caller
    reports that status, and None when the run is paused on its task.
    """
    error: str | None = None
    made: dict[str, str] = {}
    if not organization_id or not human_step.org_ready(organization_id):
        error = human_step.NOT_READY_ERROR
    else:
        try:
            async with _run_session(organization_id) as db:
                made = await human_step.open_step(
                    db, organization_id=organization_id, workflow_id=workflow_id,
                    workflow_name=workflow_name, run_id=run_id, node_id=node_id,
                    snapshot=snapshot,
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # nothing committed: the run ends failed
            _log.warning(
                "workflows.human_step_refused", run_id=run_id,
                reason=str(getattr(exc, "reason", "") or type(exc).__name__)[:80],
            )
            error = human_step.REFUSED_ERROR
    if error is not None:
        await _fail_paused_run(run_id, organization_id, error)
        return "failed", error
    _log.info("workflows.human_step_opened", run_id=run_id, task_id=made["task_id"])
    await park.bump_owner_my_day(str(organization_id), made["assignee"])
    return None


async def _park_with_decision(
    *,
    run_id: str,
    workflow_id: str,
    workflow_name: str,
    node_id: str,
    node_label: str,
    snapshot: dict[str, Any],
    organization_id: str | None,
) -> bool:
    """AUTO-7b: park a marked run's approval gate on ONE decision of its owner.

    True when the subject task, the decision and the pause row committed in
    one ``_run_session(org)``. False when nothing was written, and then the
    caller files the broker proposal of AUTO-7a. Four facts must hold first:
    the run is marked (``no_person_present``), it carries an org,
    ``park.park_allowed(org)`` is true, and the owner resolves.

    The decider is ``workflows.owner_email``, read in the run's org
    (:func:`_workflow_owner`). It is never the billing member, the ambient
    member or a payload field. The org is the run's stored org, bound for the
    ask with ``bind_tenant`` as a job binds its own record. ``DecisionRefused``,
    a missing owner or any failure rolls the transaction back, and returns
    False. After the commit it bumps the owner's My Day version, because the
    subject task sends no event. Fence: ``tests/unit/test_auto_park.py``.
    """
    from acb_common.no_person import no_person_present
    from gateway.routes.workflows import park

    if not organization_id or not no_person_present():
        return False
    if not park.park_allowed(organization_id):
        return False
    try:
        _, owner = await _workflow_owner(workflow_id, organization_id)
        token = bind_tenant(organization_id)
        try:
            async with _run_session(organization_id) as db:
                parked = await park.park_with_decision(
                    db,
                    organization_id=organization_id,
                    owner=owner,
                    workflow_id=workflow_id,
                    workflow_name=workflow_name,
                    run_id=run_id,
                    node_id=node_id,
                    node_label=node_label,
                    snapshot=snapshot,
                )
        finally:
            release_tenant(token)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # the broker door of AUTO-7a takes the gate
        _log.warning(
            "workflows.park_refused",
            run_id=run_id,
            reason=str(getattr(exc, "reason", "") or type(exc).__name__)[:80],
        )
        words = _gate_fail_words(str(getattr(exc, "reason", "") or ""))
        if words is not None:
            # STU-B2c-2d fix round 2: the gate clears a Studio write that the
            # owner cannot run. A broker card could only end in a failed
            # write, so the run fails here and files no card. WFC-4a-2b-2: a
            # gone record, a delete and a verb mismatch take the same branch,
            # each with its own words.
            await _fail_unresolved_write(run_id, organization_id, words)
            return True
        return False
    _log.info("workflows.parked", run_id=run_id, decision_id=parked["decision_id"])
    # After the commit: the subject task sent no event, so move the owner's
    # My Day version here. It waits a bounded time and never raises.
    await park.bump_owner_my_day(organization_id, owner)
    return True


async def _park_channel_post(
    *,
    run_id: str,
    workflow_id: str,
    workflow_name: str,
    node_id: str,
    serialized: dict[str, Any],
    snapshot: dict[str, Any],
    organization_id: str | None,
    test_run: bool,
) -> tuple[str, str | None] | None:
    """CH-TEAM-2b decision 1: park the gate above a channel post for the
    owner, on every run, attended or not.

    It reads no ``AUTO_PARK_ORGS`` and no ``no_person_present``.
    ``channel_post.org_allowed`` opens it. The subject task, the decision and
    the pause row commit in one ``_run_session(org)``, through
    ``park.park_with_decision`` with the card of ``channel_post.park_post``.
    The reader is the owner, ``workflows.owner_email`` (decision 3).

    A refusal or a failure files no broker proposal and no admin-inbox card.
    The run ends ``failed`` with plain words, and this returns that status.
    None when the run is parked.

    A computed post with nothing to send on this run (CH-TEAM-3b,
    ``channel_post.DigestSkipped``) parks nothing. The run ends
    ``succeeded`` (:func:`_end_skipped_run`), and this returns
    ``("succeeded", None)``.
    """
    from gateway.routes.workflows import channel_post

    org = str(organization_id or "").strip().lower()
    code = channel_post.run_refusal(serialized, org, test_run=test_run) if org \
        else channel_post.NO_ORG
    owner = ""
    if code is None:
        try:
            _, owner = await _workflow_owner(workflow_id, org)
            token = bind_tenant(org)
            try:
                async with _run_session(org) as db:
                    card = await channel_post.park_post(
                        db, serialized=serialized, gate=node_id, reader=owner)
                    parked = await park.park_with_decision(
                        db, organization_id=org, owner=owner, workflow_id=workflow_id,
                        workflow_name=workflow_name, run_id=run_id, node_id=node_id,
                        node_label=node_id, snapshot=snapshot, post=card,
                    )
            finally:
                release_tenant(token)
        except asyncio.CancelledError:
            raise
        except channel_post.DigestSkipped as skipped:
            # CH-TEAM-3b: a computed post with nothing to send on this run.
            # Nothing committed. The run ends with no post and no park, and
            # it does not fail, so no stored level goes back.
            post_node = channel_post.post_below(serialized, node_id) or node_id
            channel_post.log_skip(run_id, post_node, reason=skipped.reason, day=skipped.day,
                                  detail=skipped.detail)
            await _end_skipped_run(run_id, org, gate=node_id, post_node=post_node,
                                   reason=skipped.reason, day=skipped.day)
            return "succeeded", None
        except Exception as exc:  # nothing committed: the run ends failed
            code = str(getattr(exc, "reason", "") or type(exc).__name__)[:80]
    if code is not None:
        _log.warning("workflows.channel_post_park_refused", run_id=run_id, reason=code)
        error = channel_post.refusal_words(code)
        await _fail_paused_run(run_id, organization_id, error)
        return "failed", error
    _log.info("workflows.channel_post_parked", run_id=run_id,
              decision_id=parked["decision_id"])
    await park.bump_owner_my_day(org, owner)
    return None


async def resume_run(
    run_id: str,
    *,
    resumed_by: str = "approver",
    organization_id: str | None = None,
    pause_id: str | None = None,
    decided: bool = False,
    task_done: bool = False,
    message: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Resume a paused run: replay completed nodes from stored outputs and
    let the gate node through.

    Three callers, one path: the broker handler when a human approves, the
    schedule scanner when a long wait's deadline passes, and the decided scan
    when the owner answers a parked gate with yes (AUTO-7b,
    ``scheduler.scan_decided_pauses``). The pause row's ``reason`` decides
    which gate is cleared — an elapsed wait must not also clear an approval
    further down the graph.

    ⚠️ **Exactly one resume** (AUTO-7b). The pause UPDATE names
    ``status = 'pending'`` and the run UPDATE names ``status = 'paused'``.
    Each one returns the row it won. A caller that wins neither starts
    nothing, so two scans, or a scan and the broker door, start one
    ``_execute_run``. Before AUTO-7b these UPDATEs had no guard.

    ⚠️ **The scans name the pause they read** (AUTO-7b). *pause_id* is the id
    of the pause row that the wait scan or the decided scan read. With it,
    only THAT pause can resume, while it is still pending. So a late yes to
    gate 1 finds its pause settled and never opens gate 2. Without it, the
    broker door resumes the newest pending pause, as before.

    *organization_id* binds the read and the claim (:func:`_run_session`).
    The broker handler passes the approver's org. Under FORCE RLS a run of
    another org is not visible, so it reads as ``no run`` and nothing resumes.
    The wait scan passes the org of the run ROW, for a listed org only
    (H-328 part (b)). A run with no org is not found by that scan, so the agent
    entry point still refuses a long wait until part (c). A resume of an
    elapsed wait runs with the AUTO-7a mark, whatever the kind of the run,
    because the scan resumes it and no person is present.

    ⚠️ **The approval door is the one exception to "never the ambient tenant"
    and to "part (a) wakes nothing".** The handler takes the approver's
    ``current_tenant()`` for any paused run, whatever started it. RLS makes
    that org equal the stored org, so no run of another org leaks. The resumed
    run takes its org from the run row. So an approver who clears a run that
    paused before RLS now runs its module and notify nodes. A person approved
    that run, and nothing wakes without one.

    ⚠️ **Only the decided scan carries the decision (STU-B2c-2d).** With
    *decided* and *pause_id*, an approval pause gives its decision id
    (``park.decision_id_of(snapshot)``) to :func:`_execute_run` as a
    :class:`ParkedApproval`. ``scheduler.scan_decided_pauses`` alone passes
    *decided*. The broker door and the wait scan pass nothing, so a Studio
    write node in a run that they resume refuses.

    ⚠️ **A resume never reaches a task write.** A node of
    :func:`_member_blind_write_nodes` that has not run closes the run as
    ``cancelled`` and the pause as ``rejected``, as a rejected approval does.
    That is not ``failed``: the platform stopped the run, so the auto-disable
    policy does not count it. A node that already ran stays replayed, so a
    resume past it goes on.

    ⚠️ **A resume never wakes a disabled workflow** (STU-J3c-1). For an org
    on ``WORKFLOW_STOP_ORGS`` (the org of the run row), a run whose workflow
    is ``disabled`` closes as ``cancelled`` with ``WORKFLOW_STOPPED``, and its
    pause as ``rejected``. No executor starts. The rejected pause is settled,
    so no scan tries it again. A disable that lands after the claim is caught
    by the engine check at the first node that is not replayed.

    ⚠️ **Only a message resumes a ``message`` pause** (WB-46b-1). *message*
    holds the four ids of the message, and it needs *pause_id*. A pause of any
    other reason refuses *message*. The ids become the output of the node and
    the variable ``channel_message``.
    """
    global _ACTIVE_TOTAL
    from acb_common.no_person import no_person_present, no_person_refusal

    if no_person_present():  # AUTO-7a: a marked turn resumes nothing.
        _log.warning("workflows.resume_refused_no_person", run_id=run_id)
        return no_person_refusal()
    async with _run_session(organization_id) as db:
        run = (
            await db.execute(
                text("SELECT * FROM workflow_runs WHERE id = :id"),
                {"id": run_id},
            )
        ).fetchone()
        if run is None or run.status != "paused":
            return {
                "ok": False,
                "error": f"run {run_id} is not paused" if run is not None else f"no run {run_id}",
            }
        if pause_id is not None:
            pause = (
                await db.execute(
                    text(
                        "SELECT * FROM workflow_run_pauses "
                        "WHERE id = CAST(:pid AS uuid) AND run_id = :id "
                        "AND status = 'pending'"
                    ),
                    {"id": run_id, "pid": str(pause_id)},
                )
            ).fetchone()
        else:
            pause = (
                await db.execute(
                    text(
                        "SELECT * FROM workflow_run_pauses "
                        "WHERE run_id = :id AND status = 'pending' "
                        # A human step pause (STU-E4) and a wait for a message
                        # (WB-46b-1) are never the "newest pending pause" of
                        # an approval card.
                        "AND reason NOT IN ('task', 'message') "
                        "ORDER BY created_at DESC LIMIT 1"
                    ),
                    {"id": run_id},
                )
            ).fetchone()
        if pause is None:
            return {"ok": False, "error": f"run {run_id} has no pending pause"}
        snapshot = parse_jsonb(pause.snapshot, {}) or {}
        is_task = str(getattr(pause, "reason", "approval") or "approval") == human_step.REASON
        task_id = human_step.task_id_of(snapshot) if is_task else None
        if is_task != task_done or (is_task and task_id is None):
            # Only the task scan resumes a human step, and it resumes nothing else.
            return {"ok": False, "error": f"run {run_id} has no pending pause"}
        is_message = str(getattr(pause, "reason", "") or "") == convo.REASON
        ids = convo.message_ids(message)
        if is_message != (message is not None) or (is_message and (ids is None or not pause_id)):
            # Only the next message resumes a conversation, and it resumes nothing else.
            return {"ok": False, "error": f"run {run_id} has no pending pause"}
        serialized = snapshot.get("serialized") or {}
        node_results = parse_jsonb(run.node_results, {}) or {}
        precomputed = {
            nid: res.get("output")
            for nid, res in node_results.items()
            if isinstance(res, dict) and res.get("status") == "ok"
        }
        blind = [n for n in _member_blind_write_nodes(serialized) if n not in precomputed]
        # STU-J3c-1: the stop. The flag takes the org of the run row. The read
        # is one SELECT in this session, so FORCE RLS binds it.
        run_org = getattr(run, "organization_id", None)
        stopped = False
        if stop_flag.stop_on(str(run_org) if run_org else organization_id):
            status_row = (
                await db.execute(
                    text(_SQL_WORKFLOW_STATUS), {"wid": str(run.workflow_id)}
                )
            ).fetchone()
            stopped = status_row is not None and str(status_row.status) == "disabled"
        refused_reason = WORKFLOW_STOPPED if stopped else (_RESUME_REFUSED if blind else None)
        # The compare-and-set (AUTO-7b). Each UPDATE names the status that it
        # read, and RETURNING says whether it won. Two concurrent resumers
        # read the same pending pause. The second UPDATE waits for the first
        # one's row lock, then finds the pause settled and matches no row. So
        # exactly one caller starts `_execute_run`.
        claimed = (
            await db.execute(
                text(
                    "UPDATE workflow_run_pauses SET status = :settled, "
                    "resolved_at = now() WHERE id = :id AND status = 'pending' "
                    "RETURNING id"
                ),
                {"id": str(pause.id), "settled": "rejected" if refused_reason else "resolved"},
            )
        ).fetchone()
        if claimed is None:
            return {"ok": False, "error": f"run {run_id} has no pending pause"}
        if refused_reason:
            moved = await db.execute(
                text(
                    "UPDATE workflow_runs SET status = 'cancelled', "
                    "error = :error, finished_at = now() "
                    "WHERE id = :id AND status = 'paused' RETURNING id"
                ),
                {"id": run_id, "error": refused_reason},
            )
        else:
            moved = await db.execute(
                text(
                    "UPDATE workflow_runs SET status = 'running' "
                    "WHERE id = :id AND status = 'paused' RETURNING id"
                ),
                {"id": run_id},
            )
        if moved.fetchone() is None:
            # The run left `paused` under us. Undo the pause claim too.
            await db.rollback()
            return {"ok": False, "error": f"run {run_id} is not paused"}

    gate_node = str(pause.node_id)
    is_wait = str(getattr(pause, "reason", "approval") or "approval") == "wait"
    decision_id = park.decision_id_of(snapshot) if decided and pause_id is not None else None
    parked = (
        ParkedApproval(decision_id=decision_id, pause_id=str(pause.id), gate=gate_node)
        if decision_id is not None and not is_wait
        else None
    )
    workflow_id = str(snapshot.get("workflow_id") or run.workflow_id)
    workflow_name = str(snapshot.get("workflow_name") or run.workflow_name)
    if refused_reason:
        _log.warning(
            "workflows.resume_refused", run_id=run_id, nodes=blind, stopped=stopped,
        )
        publish_workflow_activity(
            workflow_id,
            workflow_name,
            user=resumed_by,
            phase="end",
            run_id=run_id,
            status="cancelled",
            reason=refused_reason,
            organization_id=str(run_org) if run_org else organization_id,
        )
        return {"ok": False, "error": refused_reason, "run_id": run_id, "node_id": gate_node}
    _HUBS[run_id] = RunHub()
    _ACTIVE_TOTAL += 1
    _ACTIVE_BY_WORKFLOW[workflow_id] = _ACTIVE_BY_WORKFLOW.get(workflow_id, 0) + 1
    asyncio.get_running_loop().create_task(
        _execute_run(
            run_id=run_id,
            workflow_id=workflow_id,
            workflow_name=workflow_name,
            serialized=serialized,
            trigger_payload=snapshot.get("trigger_payload") or {},
            variables={
                **(snapshot.get("variables") or {}),
                **({convo.VARIABLE: ids} if is_message else {}),
            },
            started_by=resumed_by,
            # The gate was crossed, but the run still belongs to whatever
            # triggered it — a scheduled run that fails after its approval
            # counts toward the health streak like any other.
            trigger_kind=str(getattr(run, "trigger_kind", "manual") or "manual"),
            precomputed=precomputed,
            resolved_approvals=set() if (is_wait or is_task or is_message) else {gate_node},
            elapsed_waits={gate_node} if is_wait else set(),
            organization_id=str(run_org) if run_org else None,
            parked=parked,
            done_human_steps={gate_node: task_id} if is_task and task_id else None,
            conversation=convo.of_resume(run, snapshot),
            received_messages={gate_node: ids} if is_message and ids else None,
        ),
        name=f"workflow-resume:{run_id}",
    )
    return {"ok": True, "resumed": True, "run_id": run_id, "node_id": gate_node}

# ── Programmatic entry points (F13: workflows as agent tools) ────────────────
#
# ⚠️ Each one takes the org EXPLICITLY and reads inside `_tenant_session(org)`
# (2026-10-15). `workflows` and `workflow_runs` have FORCE RLS, so the unbound
# `_get_db()` these used to open read ZERO rows in production, and an agent
# saw no workflow at all. The caller passes the org of the agent run, which
# the orchestrator takes from the run binding, never from tool input (R5,
# R11). An empty org raises `TenantUnbound` and reads nothing.


async def list_published_workflows(*, organization_id: str) -> list[dict[str, Any]]:
    """Published workflows of *organization_id* that an agent may trigger.

    ``owner_email`` is for the mark of the caller (task 7410). The caller prints it nowhere."""
    org = _require_org(organization_id)
    async with _tenant_session(org) as db:
        rows = (
            await db.execute(
                text(
                    "SELECT id, name, description, latest_version, owner_email FROM workflows "
                    "WHERE status = 'published' AND latest_version IS NOT NULL "
                    # The id breaks a tie of the name: the chat pages this list.
                    "ORDER BY name, id"
                ),
            )
        ).fetchall()
    return [
        {
            "id": str(r.id),
            "name": r.name,
            "description": r.description or "",
            "version": int(r.latest_version),
            "owner_email": getattr(r, "owner_email", None),
        }
        for r in rows
    ]


async def _startable_workflow(ref: str, org: str) -> dict[str, Any]:
    """The published workflow *ref* of *org* that an agent may start now, as
    ``{row, serialized}``, or ``{error}``. It starts nothing.

    Task 7410: an error that names a workflow carries its ``owner_email``, and the ambiguous
    one carries the ``owner_emails`` of its list. The caller prints no address.

    The name match is case-insensitive, and an ambiguous or an unknown ref is
    reported, never guessed. A workflow that holds a node of
    :func:`_member_blind_write_nodes` is refused, so an agent writes no task.
    """
    async with _tenant_session(org) as db:
        rows = (
            await db.execute(
                text(
                    """SELECT id, name, latest_version, variables, owner_email FROM workflows
                       WHERE status = 'published' AND latest_version IS NOT NULL
                         AND (lower(name) = lower(:ref) OR id::text = :ref)"""
                ),
                {"ref": ref.strip()},
            )
        ).fetchall()
        if not rows:
            return {"error": f"no published workflow named or with id '{ref}'"}
        if len(rows) > 1:
            return {
                "error": f"'{ref}' is ambiguous — matching workflows: "
                + ", ".join(f"{r.name} ({r.id})" for r in rows),
                "owner_emails": [getattr(r, "owner_email", None) for r in rows],
            }
        row = rows[0]
        owner = getattr(row, "owner_email", None)
        serialized = await load_version_serialized(db, str(row.id), int(row.latest_version))
        # WS-STU I10b: the facts of the pause, in this same session. The late
        # import: publish imports this module.
        from gateway.routes.workflows import publish

        facts = (
            await publish.pause_facts(db, org, str(row.id), int(row.latest_version))
            if serialized is not None
            else None
        )
    if serialized is None:
        return {"error": f"published version missing for workflow '{row.name}'",
                "owner_email": owner}
    if _member_blind_write_nodes(serialized):
        return {
            "error": f"workflow '{row.name}' can change Projects tasks, so an "
            f"agent cannot start it yet. {_MEMBER_BLIND_REASON} Nothing ran.",
            "owner_email": owner,
        }
    if human_step.human_step_nodes(serialized) and not human_step.org_ready(org):
        return {
            "error": f"workflow '{row.name}' has a human step, and human steps are "
            "not turned on for this organization yet, so an agent cannot start "
            "it. Nothing ran.",
            "owner_email": owner,
        }
    long_waits = _long_wait_nodes(serialized)
    if long_waits:
        return {
            "error": f"workflow '{row.name}' has a wait node that can pause the "
            f"run ({', '.join(long_waits)}). An agent cannot start it yet, "
            "because nothing can resume that pause for this organization.",
            "owner_email": owner,
        }
    # WS-STU I10b: the check runs with no session open.
    try:
        paused = await publish.trigger_pause(org, facts)
    except publish.PauseUnchecked:
        return {"error": publish.PAUSE_CHECK_UNAVAILABLE}
    if paused is not None:
        return {"error": paused + publish.NOTHING_RAN}
    # Task 6820: `start_run` refuses this too, but only after the card.
    from gateway.routes.workflows import channel_post

    refused_post = channel_post.run_refusal(serialized, org, test_run=False)
    if refused_post is not None:
        return {"error": channel_post.refusal_words(refused_post)}
    return {"row": row, "serialized": serialized}


async def check_published_workflow(ref: str, *, organization_id: str) -> dict[str, Any]:
    """What :func:`run_published_workflow` would start, as ``{workflow_id,
    workflow_name, version}``, or its ``{error}`` (task 6820).

    It starts nothing and it writes no row. The agent door calls it before the
    member's card, so a refused workflow shows no card."""
    found = await _startable_workflow(ref, _require_org(organization_id))
    if "error" in found:
        return found
    row = found["row"]
    return {"workflow_id": str(row.id), "workflow_name": row.name,
            "version": int(row.latest_version)}


async def run_published_workflow(
    ref: str, payload: dict[str, Any], *, started_by: str, organization_id: str,
    expected_version: int | None = None,
) -> dict[str, Any]:
    """Start a published workflow of *organization_id* by name or id.

    The programmatic twin of the manual Run button — same entrypoint, same
    concurrency caps, trigger kind ``api``. Returns ``{run_id, …}`` with the
    ``owner_email`` of the workflow, which the caller prints nowhere, or the
    ``{error}`` of :func:`_startable_workflow`. The run carries the org, so its
    writes bind it too (:func:`_run_session`).

    *expected_version* is the version that the member approved on the card
    (task 6820). When the live version moved, nothing starts, and the error
    comes with ``changed``. None starts the live version.
    """
    org = _require_org(organization_id)
    found = await _startable_workflow(ref, org)
    if "error" in found:
        return found
    row, serialized = found["row"], found["serialized"]
    if expected_version is not None and int(row.latest_version) != expected_version:
        return {
            "error": f"workflow '{row.name}' changed after the approval. Its live "
            f"version is now {int(row.latest_version)}. Nothing ran.",
            "changed": True,
            "owner_email": getattr(row, "owner_email", None),
        }
    try:
        run_id = await start_run(
            workflow_id=str(row.id),
            workflow_name=row.name,
            version=int(row.latest_version),
            serialized=serialized,
            trigger_kind="api",
            trigger_payload=payload,
            variables=parse_jsonb(row.variables, {}),
            started_by=started_by,
            organization_id=org,
        )
    except RunRejected as exc:
        return {"error": str(exc)}
    return {
        "run_id": run_id,
        "workflow_id": str(row.id),
        "workflow_name": row.name,
        "version": int(row.latest_version),
        "owner_email": getattr(row, "owner_email", None),
    }


#: What :func:`run_summary` says in place of the result of a safe test.
SAFE_TEST_NOTE = ("This run was a safe test, so its output and its error are not given here. "
                  "Its result shows in the workflow editor.")


async def run_summary(
    run_id: str, *, organization_id: str, reader: str = "",
) -> dict[str, Any]:
    """Status + outputs for one run of *organization_id* (the polling half).

    A run of another org reads as ``no run``: RLS hides the row. A model reads
    this answer. A safe test can hold the sample data of a step (FO-61b), so
    its answer holds the status and a ``note``, and no output and no error.

    SHARE-1e: *reader* is the member that the caller verified, never input. The
    output of a Studio event run takes the cut of ``runs._cut_for`` when that
    member does not own the app, and when there is no member. ``hidden`` is in
    the answer only when the cut changed the output.
    """
    org = _require_org(organization_id)
    async with _tenant_session(org) as db:
        row = (
            await db.execute(
                text(
                    "SELECT r.id, r.workflow_id, r.version, r.status, r.error, r.output, "
                    "r.workflow_name, r.started_by, r.trigger_kind, r.run_mode, "
                    "r.trigger_payload, r.organization_id, r.package_id, "
                    "(SELECT w.owner_email FROM workflows w WHERE w.id = r.workflow_id) "
                    f"AS workflow_owner, {OTHER_INPUT_SQL}, "
                    "(SELECT p.reason FROM workflow_run_pauses p "
                    " WHERE p.run_id = r.id AND p.status = 'pending' "
                    " ORDER BY p.created_at DESC LIMIT 1) AS waits_for "
                    "FROM workflow_runs r WHERE r.id = :id"
                ),
                {"id": run_id},
            )
        ).fetchone()
    if row is None:
        return {"error": f"no run {run_id}"}
    status = row.status
    if status == "running" and hub_for(run_id) is None:
        status = "failed"
    if row.run_mode == RUN_MODE_SAFE:
        shown: dict[str, Any] = {"error": None, "output": None, "note": SAFE_TEST_NOTE}
    else:
        from gateway.routes.workflows.runs import _cut_for  # late: runs imports service

        output = parse_jsonb(row.output, None)
        cut = await _cut_for(row, reader.strip().lower())
        seen = output if cut is None else cut.copies(output)
        shown = {"error": row.error, "output": seen,
                 **({"hidden": True} if seen != output else {})}
    return {
        "run_id": run_id,
        "workflow_name": row.workflow_name,
        "status": status,
        **shown,
        # Task 7410: no reader reads as another member.
        "other_member": run_of_other_member(row, reader),
        **({"waits_for": row.waits_for} if status == "paused" else {}),
    }
