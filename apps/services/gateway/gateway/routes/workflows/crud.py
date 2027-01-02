"""Workflow CRUD — the edit-model lifecycle (spec F1, §6).

Workflows are org-internal: any member holding the ``workflows`` feature sees
every workflow (v1 — per-workflow ACLs are an open question, spec Q3 covers
publish rights). ``owner_email`` is attribution, not access.

A write (create, duplicate, edit, delete) also carries ``AUTHOR_GATE``: it
needs ``feature:studio`` where ``WORKFLOW_STUDIO_GATE_ORGS`` holds the org
(STU-J1-3, ``core.py``). ``validate`` writes nothing, so it is a read and
keeps the router gate only.

A Save of a PUBLISHED workflow that arms a schedule, webhook or event trigger
also needs ``workflows:publish`` (STB-6c, owner decision of 2026-11-13):
``publish.refuse_live_arming``. A Save that arms nothing is unchanged.

A Save by a member who is not the owner may not add or change a
``studio_write`` step (WFC-4a-2s): ``_refuse_foreign_studio_write``.

A Save of a graph with an agent step that names a retired assistant gets 422
``graph_invalid`` (WFC-5): ``refuse_retired_agents``.

A Save that adds or changes the condition of a record trigger needs the flag, the
owner of the workflow and a field that fits (BRAIN-5f): ``_check_conditions``.
"""

from __future__ import annotations

import json
import re
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException
from gateway.routes.workflows import record_condition, unattended
from gateway.routes.workflows.core import (
    AUTHOR_GATE,
    HOOK_PATH,
    MAX_GRAPH_BYTES,
    _tenant_session,
    _uid,
    hook_url,
    iso,
    load_triggers,
    load_workflow_or_404,
    new_hook_token,
    of_other_member,
    parse_jsonb,
    router,
    studio_write_on,
)
from gateway.routes.workflows.engine.graph import (
    pin_problem,
    retired_agent_nodes,
    studio_write_prints,
    validate_graph,
    without_pins,
)

# `__init__` imports publish before crud, so this import keeps the order in
# which the routes register.
from gateway.routes.workflows.publish import (
    pause_facts,
    pause_note,
    refuse_live_arming,
)
from gateway.routes.workflows.triggers import TIMER_ARM_KEY
from pydantic import BaseModel, Field
from sqlalchemy import text

TRIGGER_KINDS = ("manual", "api", "schedule", "webhook", "event")


class WorkflowCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)


class TriggerSpec(BaseModel):
    kind: str
    config: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True


class WorkflowUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    graph: dict[str, Any] | None = None
    variables: dict[str, Any] | None = None
    triggers: list[TriggerSpec] | None = None


def _row_summary(row: Any) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "name": row.name,
        "description": row.description or "",
        "owner_email": row.owner_email,
        "status": row.status,
        "latest_version": row.latest_version,
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
        # Why a workflow is off — written by the human who hit Disable or by
        # the R2 auto-disable policy (migration 134). ``getattr`` so a gateway
        # running ahead of its migration degrades to "no reason" instead of
        # 500-ing the whole gallery.
        "disabled_reason": getattr(row, "disabled_reason", None),
        "disabled_at": iso(getattr(row, "disabled_at", None)),
    }


@router.get("")
async def list_workflows(
    user: UserContext = Depends(get_current_user),
) -> list[dict[str, Any]]:
    async with _tenant_session() as db:
        rows = (
            await db.execute(
                text(
                    """SELECT w.*,
                      (SELECT status FROM workflow_runs r
                        WHERE r.workflow_id = w.id AND r.run_mode IS NULL
                          AND r.status <> 'queued'
                        ORDER BY r.started_at DESC LIMIT 1) AS last_run_status,
                      (SELECT started_at FROM workflow_runs r
                        WHERE r.workflow_id = w.id AND r.run_mode IS NULL
                          AND r.status <> 'queued'
                        ORDER BY r.started_at DESC LIMIT 1) AS last_run_at,
                      (SELECT count(*) FROM workflow_triggers t
                        WHERE t.workflow_id = w.id AND t.enabled) AS trigger_count
                 FROM workflows w ORDER BY w.updated_at DESC"""
                )
            )
        ).fetchall()
    return [
        {
            **_row_summary(r),
            "last_run_status": r.last_run_status,
            "last_run_at": iso(r.last_run_at),
            "trigger_count": int(r.trigger_count or 0),
        }
        for r in rows
    ]


@router.post("", status_code=201, dependencies=[AUTHOR_GATE])
async def create_workflow(
    body: WorkflowCreate,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        row = (
            await db.execute(
                text(
                    """INSERT INTO workflows (name, description, owner_email, hook_token)
                   VALUES (:name, :description, :owner, :token)
                   RETURNING *"""
                ),
                {
                    "name": body.name.strip(),
                    "description": body.description.strip(),
                    "owner": _uid(user),
                    "token": new_hook_token(),
                },
            )
        ).fetchone()
    return {
        **_row_summary(row),
        "graph": parse_jsonb(row.graph, {}),
        "variables": parse_jsonb(row.variables, {}),
        "triggers": [],
    }


@router.post("/{workflow_id}/duplicate", status_code=201, dependencies=[AUTHOR_GATE])
async def duplicate_workflow(
    workflow_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Copy a workflow into a fresh DRAFT (spec F1).

    Everything editable travels: graph, variables, triggers (kind/config/
    enabled — safe to copy verbatim because triggers only fire for PUBLISHED
    workflows, and the copy starts as a draft with no versions). The webhook
    hook token is always regenerated: it is a credential, never cloned.
    The sample data of a step stays with the source (FO-61b).

    BRAIN-5f: a trigger with a condition goes to another owner only when that
    owner may store it. Else the copy has no such trigger.
    """
    async with _tenant_session() as db:
        row = await load_workflow_or_404(db, workflow_id)
        triggers = await load_triggers(db, workflow_id)
        triggers = await _conditions_for_copy(db, row, user, triggers)
        name = f"{row.name} (copy)"[:120]
        new = (
            await db.execute(
                text(
                    """INSERT INTO workflows
                       (name, description, owner_email, hook_token, graph, variables)
                   VALUES (:name, :description, :owner, :token,
                           :graph ::jsonb, :variables ::jsonb)
                   RETURNING *"""
                ),
                {
                    "name": name,
                    "description": row.description or "",
                    "owner": _uid(user),
                    "token": new_hook_token(),
                    "graph": json.dumps(without_pins(parse_jsonb(row.graph, {})), default=str),
                    "variables": json.dumps(parse_jsonb(row.variables, {}), default=str),
                },
            )
        ).fetchone()
        for t in triggers:
            await db.execute(
                text(
                    """INSERT INTO workflow_triggers (workflow_id, kind, config, enabled)
                       VALUES (:wid, :kind, :config ::jsonb, :enabled)"""
                ),
                {
                    "wid": str(new.id),
                    "kind": t["kind"],
                    "config": json.dumps(t["config"], default=str),
                    "enabled": t["enabled"],
                },
            )
    return {
        **_row_summary(new),
        "graph": parse_jsonb(new.graph, {}),
        "variables": parse_jsonb(new.variables, {}),
        "triggers": [
            # id/last_fired_at belong to the source's triggers, not the copy's.
            {k: v for k, v in t.items() if k not in ("id", "last_fired_at")}
            for t in triggers
        ],
    }


@router.get("/{workflow_id}")
async def get_workflow(
    workflow_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    facts = None
    async with _tenant_session() as db:
        row = await load_workflow_or_404(db, workflow_id)
        triggers = await load_triggers(db, workflow_id)
        # WS-STU I10b-2: the facts of the live version, read in this session.
        # With no live version, or an org off the flag, nothing is read (R5:
        # the org of the row).
        if row.status == "published" and row.latest_version:
            facts = await pause_facts(
                db, str(row.organization_id or ""), workflow_id, int(row.latest_version)
            )
        versions = (
            await db.execute(
                text(
                    "SELECT version, published_by, published_at "
                    "FROM workflow_versions WHERE workflow_id = :id "
                    "ORDER BY version DESC LIMIT 20"
                ),
                {"id": workflow_id},
            )
        ).fetchall()
    # WS-STU I10b-2: the check runs with no session open (the STU-E3 pool rule).
    paused = (
        await pause_note(str(row.organization_id or ""), workflow_id, facts)
        if facts is not None
        else None
    )
    return {
        **_row_summary(row),
        "graph": parse_jsonb(row.graph, {"nodes": [], "edges": []}),
        "variables": parse_jsonb(row.variables, {}),
        "hook_token": row.hook_token,
        # The gateway names the URL rather than letting the browser assemble
        # one from its own origin — external callers must hit the gateway
        # directly, not the control-plane proxy (see core.hook_url).
        "hook_url": hook_url(row.hook_token),
        "hook_path": HOOK_PATH.format(token=row.hook_token or ""),
        # STB-6b (ai_studio.md E13b): whether a schedule, a webhook or an event
        # of this org can start a run with no person present. It is the answer
        # of the one reader for the org of the ROW, as `runs.run_workflow`
        # takes it, and never the list. The chat card of a publish names it.
        "runs_unattended": unattended.org_allowed(
            str(getattr(row, "organization_id", "") or "") or None),
        # WS-STU I10b-2: the pause sentence of the live version, or null.
        "paused": paused,
        "triggers": triggers,
        "versions": [
            {
                "version": v.version,
                "published_by": v.published_by,
                "published_at": iso(v.published_at),
            }
            for v in versions
        ],
    }


@router.put("/{workflow_id}", dependencies=[AUTHOR_GATE])
async def update_workflow(
    workflow_id: str,
    body: WorkflowUpdate,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    if body.graph is not None:
        refuse_bad_pins(body.graph)
        encoded = json.dumps(body.graph, default=str)
        if len(encoded.encode()) > MAX_GRAPH_BYTES:
            raise HTTPException(status_code=413, detail="Graph too large")
        refuse_retired_agents(body.graph)
    if body.triggers is not None:
        _validate_trigger_specs(body.triggers)
    async with _tenant_session() as db:
        row = await load_workflow_or_404(db, workflow_id)
        old_triggers: list[Any] = []
        if body.triggers is not None:
            # Lock the triggers before any check reads them. The trigger state
            # route (publish.py) locks them first too, so a Save cannot judge
            # an old state while that route changes it.
            old_triggers = (
                await db.execute(
                    text(
                        "SELECT kind, config, enabled, last_fired_at "
                        "FROM workflow_triggers WHERE workflow_id = :id "
                        "ORDER BY created_at, id FOR UPDATE"
                    ),
                    {"id": workflow_id},
                )
            ).fetchall()
            if not _is_author(row, user):
                await _refuse_foreign_studio_trigger(db, workflow_id, body.triggers)
            await _check_conditions(db, row, user, old_triggers, body.triggers)
            # STB-6c: a Save that arms a trigger of a workflow with a version
            # (published or disabled) needs workflows:publish.
            refuse_live_arming(
                user,
                row.latest_version,
                [(r.kind, parse_jsonb(r.config, {}) or {}, bool(r.enabled)) for r in old_triggers],
                [(t.kind, t.config, t.enabled) for t in body.triggers],
            )
        # WFC-4a-2s. It runs after the trigger lock, so a Save takes the
        # trigger rows and then the workflow row, as before.
        await _refuse_foreign_studio_write(db, workflow_id, row, user, body.graph)
        sets, params = [], {"id": workflow_id}
        if body.name is not None:
            sets.append("name = :name")
            params["name"] = body.name.strip()
        if body.description is not None:
            sets.append("description = :description")
            params["description"] = body.description.strip()
        if body.graph is not None:
            sets.append("graph = :graph ::jsonb")
            params["graph"] = json.dumps(body.graph, default=str)
        if body.variables is not None:
            sets.append("variables = :variables ::jsonb")
            params["variables"] = json.dumps(body.variables, default=str)
        if sets:
            sets.append("updated_at = now()")
            await db.execute(
                text(f"UPDATE workflows SET {', '.join(sets)} WHERE id = :id"),
                params,
            )
        if body.triggers is not None:
            # Triggers are replaced wholesale, but `last_fired_at` is not part
            # of the maker's document — it is the scheduler's dedup state. Drop
            # it on every save and a cron would be re-armed each time anyone
            # touched the canvas, which both loses the "already fired this
            # tick" guarantee and (before the baseline fix) parked the schedule
            # in a state that never fires again. Carry it across for triggers
            # that did not actually change; a schedule whose cron or timezone
            # was edited is deliberately re-armed from now.
            # STU-E9a: a timer trigger also keeps the print of its arm in
            # `config.timer_arm`. It is server state too, so it is carried the
            # same way, and a value that the body sends is dropped. The rows
            # are the ones read and locked above.
            previous: dict[tuple[str, str], tuple[Any, Any]] = {}
            for r in old_triggers:
                cfg = parse_jsonb(r.config, {}) or {}
                previous[_trigger_identity(r.kind, cfg)] = (
                    r.last_fired_at, cfg.get(TIMER_ARM_KEY))
            await db.execute(
                text("DELETE FROM workflow_triggers WHERE workflow_id = :id"),
                {"id": workflow_id},
            )
            for trig in body.triggers:
                last_fired, arm = previous.get(
                    _trigger_identity(trig.kind, trig.config), (None, None))
                config = {k: v for k, v in trig.config.items() if k != TIMER_ARM_KEY}
                if arm is not None and last_fired is not None:
                    config[TIMER_ARM_KEY] = arm
                await db.execute(
                    text(
                        """INSERT INTO workflow_triggers
                           (workflow_id, kind, config, enabled, last_fired_at)
                           VALUES (:wid, :kind, :config ::jsonb, :enabled, :last_fired)"""
                    ),
                    {
                        "wid": workflow_id,
                        "kind": trig.kind,
                        "config": json.dumps(config, default=str),
                        "enabled": trig.enabled,
                        "last_fired": last_fired,
                    },
                )
        # No mid-block commit: the wrapper owns the one transaction (a commit
        # here would end it and drop the tenant GUC for the reads below). The
        # re-reads see this transaction's own writes, same rows as before.
        row = await load_workflow_or_404(db, workflow_id)
        triggers = await load_triggers(db, workflow_id)
    return {
        **_row_summary(row),
        "graph": parse_jsonb(row.graph, {"nodes": [], "edges": []}),
        "variables": parse_jsonb(row.variables, {}),
        "triggers": triggers,
    }


@router.delete("/{workflow_id}", status_code=204, dependencies=[AUTHOR_GATE])
async def delete_workflow(
    workflow_id: str,
    user: UserContext = Depends(get_current_user),
) -> None:
    async with _tenant_session() as db:
        await load_workflow_or_404(db, workflow_id)
        await db.execute(
            text("DELETE FROM workflows WHERE id = :id"),
            {"id": workflow_id},
        )


@router.post("/{workflow_id}/validate")
async def validate_workflow(
    workflow_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Design-time validation for editor badges (spec F4, §3.2 rung 3)."""
    async with _tenant_session() as db:
        row = await load_workflow_or_404(db, workflow_id)
        ready_modules = (
            await db.execute(
                text("SELECT id FROM workflow_modules WHERE status = 'ready'"),
            )
        ).fetchall()
    from gateway.routes.workflows.catalog import known_agent_names, retired_agent_names
    from gateway.routes.workflows.tools import (
                destructive_action_names,
                tool_arg_schemas,
            )

    issues = validate_graph(
        parse_jsonb(row.graph, {"nodes": [], "edges": []}),
        known_modules={str(m.id) for m in ready_modules},
        known_agents=known_agent_names(),
        destructive_actions=destructive_action_names(),
        tool_schemas=tool_arg_schemas(),
        retired_agents=retired_agent_names(),
        record_values=studio_write_on(getattr(row, "organization_id", None)),
    )
    return {"ok": not issues, "issues": [i.as_dict() for i in issues],
            "other_member": of_other_member(
                getattr(row, "owner_email", None), getattr(user, "email", None))}


def refuse_bad_pins(graph: Any) -> None:
    """422 in plain words when the sample data of a step cannot be saved (FO-61b)."""
    problem = pin_problem(graph)
    if problem is not None:
        raise HTTPException(status_code=422, detail=problem)


def refuse_retired_agents(graph: Any) -> None:
    """422 ``graph_invalid`` when *graph* holds an agent node that names a
    retired assistant (WFC-5, D242 item 6a).

    A Save keeps every other draft problem, because the editor shows those as
    badges. This one check runs on each Save, before the session, so the
    store never takes a retired step. The answer has the publish shape, and
    each issue names its node.
    """
    from gateway.routes.workflows.catalog import retired_agent_names

    issues = retired_agent_nodes(graph, retired_agent_names())
    if issues:
        raise HTTPException(
            status_code=422,
            detail={"error": "graph_invalid", "issues": [i.as_dict() for i in issues]},
        )


def _is_author(row: Any, user: Any) -> bool:
    """True when the caller is the author (``owner_email``) of the workflow.
    The compare ignores case and outer spaces."""
    return str(row.owner_email or "").strip().lower() == str(_uid(user) or "").strip().lower()


def _studio_event_keys(triggers: list[tuple[str, dict[str, Any], bool]]) -> set[str]:
    """The enabled Studio event triggers, one canonical key each: a record
    trigger, and a form trigger (STU-E3-2a, source ``studio.form``). The
    server half of a timer (``timer_arm``) is no part of the key."""
    from gateway.studio.preview import STUDIO_EVENT_SOURCES

    return {
        json.dumps({k: v for k, v in cfg.items() if k != TIMER_ARM_KEY},
                   sort_keys=True, default=str)
        for kind, cfg, enabled in triggers
        if enabled and kind == "event"
        and str(cfg.get("source") or "").strip() in STUDIO_EVENT_SOURCES
    }


FOREIGN_STUDIO_TRIGGER = "Only the author of this workflow can add or change a Studio trigger."
_UNKNOWN_FILTER_KEY = "Unknown trigger filter key '{key}'"


async def _refuse_foreign_studio_trigger(
    db: Any, workflow_id: str, new: list[Any]
) -> None:
    """403 when a member who is not the workflow author ADDS or CHANGES a Studio
    record-event trigger (STU-E3 fix, task 3076), or a Studio form trigger
    (STU-E3-2a, source ``studio.form``).

    A record event starts the workflow when its AUTHOR can read the package.
    The run shows the payload to every member who reads runs. So another
    member must not point the author's workflow at a package they cannot read.
    Removing a trigger, or any other trigger kind, is unchanged.
    """
    wanted = _studio_event_keys([(t.kind, t.config, t.enabled) for t in new])
    if not wanted:
        return
    old_rows = (
        await db.execute(
            text("SELECT kind, config, enabled FROM workflow_triggers WHERE workflow_id = :id"),
            {"id": workflow_id},
        )
    ).fetchall()
    old = _studio_event_keys(
        [(r.kind, parse_jsonb(r.config, {}) or {}, bool(r.enabled)) for r in old_rows]
    )
    if wanted - old:
        raise HTTPException(
            status_code=403,
            detail=FOREIGN_STUDIO_TRIGGER,
        )


def _config_key(config: dict[str, Any]) -> str:
    """One trigger config as a text to compare, with no server half."""
    return json.dumps({k: v for k, v in config.items() if k != TIMER_ARM_KEY},
                      sort_keys=True, default=str)


async def _check_conditions(
    db: Any, row: Any, user: Any, old: list[Any], new: list[TriggerSpec],
) -> None:
    """Refuse a new or changed condition on a record trigger that may not be
    stored (BRAIN-5f). A trigger that is stored already passes with the flag off
    too, so each other part of the workflow still saves. A Save with no condition
    sends no statement.

    422 for an org off ``WORKFLOW_STUDIO_WRITE_ORGS``, for a field that the owner
    may not test and for a value that does not fit. 403 for a member who is not
    the owner, also for a trigger that is off: the check reads the app as the
    owner, so its answer would tell another member which fields that app has."""
    wanted = [t for t in new if t.kind == "event" and record_condition.has(t.config)]
    if not wanted:
        return
    stored = {_config_key(parse_jsonb(r.config, {}) or {}) for r in old if r.kind == "event"}
    org = str(getattr(row, "organization_id", "") or "")
    for trig in wanted:
        if _config_key(trig.config) in stored:
            continue
        if not studio_write_on(org):
            raise HTTPException(status_code=422, detail=_UNKNOWN_FILTER_KEY.format(
                key=record_condition.WHEN))
        if not _is_author(row, user):
            raise HTTPException(status_code=403, detail=FOREIGN_STUDIO_TRIGGER)
        wrong = await record_condition.save_problem(
            db, member=str(row.owner_email).strip().lower(), org=org, config=trig.config)
        if wrong is not None:
            raise HTTPException(status_code=422, detail=f"{wrong}.")


async def _conditions_for_copy(
    db: Any, row: Any, user: Any, triggers: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """The *triggers* that a copy for *user* takes (BRAIN-5f). A copy of the own
    workflow takes each one. For another owner, a condition passes the check of a
    Save as that owner, or its trigger stays out. It never comes without its
    condition, because it would then start at each change."""
    if _is_author(row, user):
        return triggers
    org = str(getattr(row, "organization_id", "") or "")
    out: list[dict[str, Any]] = []
    for trig in triggers:
        if trig["kind"] == "event" and record_condition.has(trig["config"]) and (
                not studio_write_on(org)
                or record_condition.problem(trig["config"]) is not None
                or await record_condition.save_problem(
                    db, member=str(_uid(user)).strip().lower(), org=org,
                    config=trig["config"]) is not None):
            continue
        out.append(trig)
    return out


#: The 403 of a Save in which a member who is not the owner adds or changes a
#: Studio write step (WFC-4a-2s). ``{owner}`` is the address of the owner.
STUDIO_WRITE_REFUSAL = (
    "Only the owner of this workflow may add or change a step that writes a record. "
    "Ask {owner}."
)


async def _refuse_foreign_studio_write(
    db: Any, workflow_id: str, row: Any, user: Any, new: dict[str, Any] | None
) -> None:
    """403 when a member who is not the workflow owner ADDS or CHANGES a
    ``studio_write`` node (WFC-4a-2s, task 3309). A Save with no graph, and
    each Save of the owner (``_is_author``), pass with no read.

    The write runs as ``owner_email`` after the owner approves a card. The
    card hides a value whose key looks like a secret, and it clips a long
    value (``park.py``). So another member must not write a step that the
    owner approves without seeing each value. A node whose print
    (``graph.studio_write_prints``: the id, the exact type and the config) is
    not in the stored draft is new or changed. Keeping a write as it is, or
    removing it, is unchanged.

    It reads the stored draft again with ``FOR UPDATE``, in the tenant session
    of the Save. So a Save of the owner cannot change the draft between this
    check and the write.
    """
    if new is None or _is_author(row, user):
        return
    wanted = studio_write_prints(new)
    if not wanted:
        return
    stored = (
        await db.execute(
            text("SELECT graph FROM workflows WHERE id = :id FOR UPDATE"),
            {"id": workflow_id},
        )
    ).fetchone()
    old = studio_write_prints(parse_jsonb(getattr(stored, "graph", None), {}))
    if wanted - old:
        owner = str(row.owner_email or "").strip() or "the owner"
        raise HTTPException(status_code=403, detail=STUDIO_WRITE_REFUSAL.format(owner=owner))


def _trigger_identity(kind: str, config: dict[str, Any]) -> tuple[str, str]:
    """What makes two saves "the same trigger" for fire-state purposes.

    For a schedule that is the cron expression and its timezone: change either
    and the maker meant a different schedule, so it re-arms from now rather
    than inheriting a baseline that could fire an unexpected catch-up tick.

    A timer trigger (STU-E9a) keeps its arm time in ``last_fired_at``. The
    package, the object and the rule are its identity. A save that keeps them
    keeps the arm time, so no breach is lost. A save that changes one re-arms
    the trigger from the next scan, so a record that was due before it starts
    no run. Other kinds carry no scheduler state, so the kind alone is enough.
    """
    from gateway.routes.workflows.triggers import is_breach_trigger

    if kind == "schedule":
        cron = str(config.get("cron") or "").strip()
        timezone = str(config.get("timezone") or "UTC").strip() or "UTC"
        return (kind, f"{cron}@{timezone}")
    if kind == "event" and is_breach_trigger(config):
        flt = config.get("filter") or {}
        parts = [str(flt.get(k) or "") for k in ("package_id", "object", "timer")]
        return (kind, "timer:" + json.dumps(parts))
    return (kind, "")


def _validate_trigger_specs(triggers: list[TriggerSpec]) -> None:
    """422 on malformed trigger bindings (kind vocabulary + per-kind config)."""
    for trig in triggers:
        if trig.kind not in TRIGGER_KINDS:
            raise HTTPException(status_code=422, detail=f"Unknown trigger kind '{trig.kind}'")
        if trig.kind == "schedule":
            cron = str(trig.config.get("cron") or "").strip()
            timezone = str(trig.config.get("timezone") or "UTC").strip() or "UTC"
            if not _timezone_is_valid(timezone):
                raise HTTPException(
                    status_code=422,
                    detail=f"Unknown timezone '{timezone}' — use an IANA name like Asia/Kolkata",
                )
            if not cron or not _cron_is_valid(cron, timezone):
                raise HTTPException(
                    status_code=422,
                    detail="Schedule triggers need a valid cron expression",
                )
        if trig.kind == "event" and not str(trig.config.get("source") or "").strip():
            raise HTTPException(
                status_code=422,
                detail="Event triggers need a source (e.g. zoho)",
            )
        if trig.kind == "event" and trig.config.get("filter") is not None:
            _validate_event_filter(trig.config)
        if trig.kind == "event" and "idle_timeout_minutes" in trig.config:
            _validate_idle_timeout(trig.config)
        if trig.kind == "event" and "timer" in trig.config:
            # STU-E9a: the rule of a timer is `filter.timer`, never a key of
            # its own, so no stray key reads as a timer.
            raise HTTPException(status_code=422, detail="A timer trigger names its rule as filter.timer")


def _validate_idle_timeout(config: dict[str, Any]) -> None:
    """422 on a bad idle time of a WhatsApp conversation (WB-46b-1). Only the
    WhatsApp trigger has one: whole minutes, from 1 to 1440."""
    from gateway.routes.workflows.catalog import CHANNEL_SOURCE
    from gateway.routes.workflows.conversation import IDLE_FIELD, IDLE_MAX, IDLE_MIN

    if str(config.get("source") or "").strip() != CHANNEL_SOURCE:
        raise HTTPException(status_code=422, detail="Only a WhatsApp trigger has an idle time")
    value = config.get(IDLE_FIELD)
    if isinstance(value, bool) or not isinstance(value, int) or not IDLE_MIN <= value <= IDLE_MAX:
        raise HTTPException(
            status_code=422,
            detail=f"The idle time is whole minutes, from {IDLE_MIN} to {IDLE_MAX}",
        )


def _validate_form_filter(flt: dict[str, Any], keys: tuple[str, ...]) -> None:
    """422 on a malformed filter of a Studio form trigger (STU-E3-2a): a key
    outside *keys* (``op`` and ``timer`` too), or a value that is not a
    non-empty text."""
    for key, val in flt.items():
        if key not in keys:
            raise HTTPException(
                status_code=422,
                detail=f"A studio.form filter takes package_id and view only, not '{key}'",
            )
        if not isinstance(val, str) or not val.strip() or val != val.strip():
            raise HTTPException(status_code=422, detail=f"Trigger filter '{key}' must be a text")


def _validate_event_filter(config: dict[str, Any]) -> None:
    """422 on a malformed record filter (STU-E3). Only a Studio trigger has
    one, and only the keys of ``RECORD_FILTER_KEYS``, each a non-empty string.

    A form trigger (STU-E3-2a, source ``studio.form``) takes only the keys of
    ``FORM_FILTER_KEYS``: ``package_id`` and ``view``. Its save refuses ``op``
    and ``timer``.

    A timer trigger (STU-E9a) has the op ``breach``. It names the package, the
    object and the rule (``timer``), and its event type is empty or
    ``studio.record.breached``. Only a timer trigger names a ``timer``."""
    from acb_common.studio_fields import NAME_PATTERN
    from gateway.routes.workflows.triggers import (
        BREACH_EVENT_TYPE,
        BREACH_OP,
        FORM_FILTER_KEYS,
        RECORD_FILTER_KEYS,
    )
    from gateway.studio.preview import FORM_EVENT_SOURCE, RECORD_EVENT_SOURCE

    flt = config.get("filter")
    source = str(config.get("source") or "").strip()
    if source not in (RECORD_EVENT_SOURCE, FORM_EVENT_SOURCE):
        raise HTTPException(status_code=422, detail="Only a studio event trigger has a filter")
    if not isinstance(flt, dict) or not flt:
        raise HTTPException(status_code=422, detail="The trigger filter must be an object")
    if source == FORM_EVENT_SOURCE:
        _validate_form_filter(flt, FORM_FILTER_KEYS)
        return
    if record_condition.has(config):
        # BRAIN-5f: `_check_conditions` asks the flag and the fields later.
        wrong = record_condition.problem(config)
        if wrong is not None:
            raise HTTPException(status_code=422, detail=f"{wrong}.")
        flt = {k: v for k, v in flt.items() if k != record_condition.WHEN}
    for key, val in flt.items():
        if key not in RECORD_FILTER_KEYS:
            raise HTTPException(status_code=422, detail=_UNKNOWN_FILTER_KEY.format(key=key))
        if not isinstance(val, str) or not val.strip() or val != val.strip():
            raise HTTPException(status_code=422, detail=f"Trigger filter '{key}' must be a text")
        if key == "op" and val not in ("create", "update", "delete", BREACH_OP):
            raise HTTPException(
                status_code=422, detail="Trigger filter 'op' is create, update, delete or breach"
            )
    breach = flt.get("op") == BREACH_OP
    if "timer" in flt and not breach:
        raise HTTPException(status_code=422, detail="Only a breach trigger names a timer")
    if not breach:
        return
    if not all(k in flt for k in ("package_id", "object", "timer")):
        raise HTTPException(
            status_code=422,
            detail="A breach trigger names the package_id, the object and the timer",
        )
    if not re.fullmatch(NAME_PATTERN, flt["timer"], re.ASCII):
        raise HTTPException(status_code=422, detail="Trigger filter 'timer' names a rule")
    if str(config.get("event_type") or "").strip() not in ("", BREACH_EVENT_TYPE):
        raise HTTPException(
            status_code=422,
            detail=f"A breach trigger has the event type {BREACH_EVENT_TYPE}",
        )


def _cron_is_valid(expr: str, timezone: str = "UTC") -> bool:
    try:
        from apscheduler.triggers.cron import CronTrigger

        CronTrigger.from_crontab(expr, timezone=timezone)
        return True
    except (ValueError, TypeError):
        return False


def _timezone_is_valid(name: str) -> bool:
    """IANA zone names only — the same vocabulary APScheduler resolves.

    Validated here rather than at fire time because a bad zone discovered by
    the scanner is a schedule that silently never runs; discovered at save
    time it is a 422 the maker can act on.
    """
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        ZoneInfo(name)
        return True
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        return False
