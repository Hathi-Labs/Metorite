"""Run endpoints: start, history, detail, live SSE (spec F5, F8, F9).

``GET /runs/{run_id}/steps`` lists the human steps of one run (STU-E4b,
``ai_studio.md`` row E4). It has the access of ``GET /runs/{run_id}``. This
route gives the task id only to the person of the step. ``GET /runs/{run_id}``
and the stream still show the task id of a done step in ``node_results``. That
is a known gap, and this route does not change it.

Test runs of the unpublished draft compile on the fly (``draft: true``) so the
editor's "Test ▸" loop needs no publish; real triggers always execute the
published version.

A test run of the draft is authoring, so it also needs ``feature:studio``
where ``WORKFLOW_STUDIO_GATE_ORGS`` holds the org (STU-J1-3,
``core.check_author``). A run of the published version is use, and the router
gate alone decides it (owner rule 1, task 1818).
"""

from __future__ import annotations

import asyncio
import itertools
import json
import uuid
from dataclasses import dataclass
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException
from fastapi.responses import StreamingResponse
from gateway.routes.workflows import conversation, human_step, record_loss, triggers, unattended
from gateway.routes.workflows.core import (
    MAX_RUN_STEPS,
    MAX_RUNS_PAGE,
    OTHER_INPUT,
    OTHER_INPUT_SQL,
    _log,
    _tenant_session,
    _uid,
    check_author,
    iso,
    load_workflow_or_404,
    of_other_member,
    parse_jsonb,
    router,
    run_of_other_member,
    studio_write_on,
)
from gateway.routes.workflows.engine.graph import (
    GraphValidationError,
    compile_graph,
)
from gateway.routes.workflows.engine.safe import RUN_MODE_SAFE, SAMPLE_KEY
from gateway.routes.workflows.service import (
    _MEMBER_BLIND_REASON,
    ChannelPostRefused,
    RunRejected,
    _long_wait_nodes,
    _member_blind_write_nodes,
    hub_for,
    load_version_serialized,
    start_run,
)
from pydantic import BaseModel, Field
from sqlalchemy import text

#: What a run says when its approval ended with no resume. The person of the
#: approval reads the reason on the Approvals page.
APPROVAL_REJECTED = conversation.REFUSED_ERROR
APPROVAL_FAILED = conversation.APPROVAL_FAILED
#: The final states of the approval row that leave the run with no way on.
_DEAD_APPROVALS = {"rejected": APPROVAL_REJECTED, "failed": APPROVAL_FAILED}


class RunRequest(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)
    draft: bool = False  # compile + run the current draft (Test ▸)


async def compile_draft(db: Any, row: Any, reader: str) -> dict[str, Any]:
    """The run model of the stored draft of *row*, or a 422 with its issues.
    A Test and a safe test (``safe_test.py``) both run it. An issue can hold text of the
    draft, so the 422 says ``other_member`` for the session member *reader* (task 7410)."""
    ready_modules = (
        await db.execute(
            text("SELECT id FROM workflow_modules WHERE status = 'ready'"),
        )
    ).fetchall()
    from gateway.routes.workflows.catalog import known_agent_names, retired_agent_names

    try:
        return compile_graph(
            parse_jsonb(row.graph, {"nodes": [], "edges": []}),
            known_modules={str(m.id) for m in ready_modules},
            known_agents=known_agent_names(),
            retired_agents=retired_agent_names(),
            record_values=studio_write_on(getattr(row, "organization_id", None)),
        )
    except GraphValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "graph_invalid",
                "issues": [i.as_dict() for i in exc.issues],
                "other_member": of_other_member(getattr(row, "owner_email", None), reader),
            },
        ) from exc


@router.post("/{workflow_id}/run", status_code=202)
async def run_workflow(
    workflow_id: str,
    body: RunRequest,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    if body.draft:
        # Before the session: a refused caller learns nothing of the workflow.
        await check_author(user)
    from gateway.routes.workflows import publish  # late: publish imports service

    facts = None
    async with _tenant_session() as db:
        row = await load_workflow_or_404(db, workflow_id)
        if body.draft:
            serialized = await compile_draft(db, row, _reader(user))
            version = int(row.latest_version or 0)
        else:
            if row.status != "published" or not row.latest_version:
                raise HTTPException(
                    status_code=409,
                    detail="Workflow is not published — run as draft or publish first",
                )
            version = int(row.latest_version)
            serialized = await load_version_serialized(db, workflow_id, version)
            if serialized is None:
                raise HTTPException(status_code=500, detail="Published version missing")
            # WS-STU I10b: only a run of the published version can pause. A
            # Test of the draft is authoring, and it is never paused.
            facts = await publish.pause_facts(
                db, str(row.organization_id), workflow_id, version
            )
        variables = parse_jsonb(row.variables, {})
        name = row.name
        # H-328 part (c): the org of the ROW that the member read in the
        # member's own tenant. Never the payload, and never a second read of
        # the ambient tenant. A person pressed Run, so no list gates it.
        org = str(row.organization_id)
    if _member_blind_write_nodes(serialized):
        # A task node writes `pm_tasks` with no member check, and the spec
        # does not say yet which member a run checks. So the door refuses, as
        # the agent door does (`service.run_published_workflow`).
        raise HTTPException(
            status_code=409,
            detail=f"This workflow can change Projects tasks, so it cannot run "
            f"yet. {_MEMBER_BLIND_REASON} Nothing ran.",
        )
    if human_step.human_step_nodes(serialized) and not human_step.org_ready(org):
        # Only the task scan resumes a human step, and it acts only for a
        # listed org, so the run could stay paused for good (STU-E4).
        raise HTTPException(
            status_code=409,
            detail="This workflow has a human step, and human steps are not "
            "turned on for this organization yet, so it cannot run. Nothing ran.",
        )
    long_waits = _long_wait_nodes(serialized)
    if long_waits and not unattended.org_allowed(org):
        # Only the wait scan resumes such a pause, and it acts only for a
        # listed org. So the run could stay paused for good.
        raise HTTPException(
            status_code=409,
            detail=f"This workflow has a wait node that can pause the run "
            f"({', '.join(long_waits)}). Nothing can resume that pause for this "
            "organization yet, so it cannot run. Nothing ran.",
        )
    # WS-STU I10b: the check runs with no session open.
    try:
        paused = await publish.trigger_pause(org, facts)
    except publish.PauseUnchecked as exc:
        raise HTTPException(status_code=503, detail=publish.PAUSE_CHECK_UNAVAILABLE,
                            headers={"Retry-After": "2"}) from exc
    if paused is not None:
        raise HTTPException(status_code=409, detail=paused + publish.NOTHING_RAN)
    # The session is closed before `start_run`: the run opens its own
    # sessions in `org` and outlives this request's transaction.
    try:
        run_id = await start_run(
            workflow_id=workflow_id,
            workflow_name=name,
            version=version,
            serialized=serialized,
            trigger_kind="manual",
            trigger_payload=body.payload,
            variables=variables,
            started_by=_uid(user),
            organization_id=org,
            # STU-J3c-1: a Test of the draft is never stopped by a disable, so
            # an author can test a fix of a disabled workflow before the enable.
            test_run=body.draft,
        )
    except ChannelPostRefused as exc:
        # CH-TEAM-2b decision 7: no retry helps, so this is no 429.
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RunRejected as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    return {"run_id": run_id, "status": "running", "version": version}


_RUN_COLUMNS = ("id, version, trigger_kind, run_mode, status, error, started_by, started_at, "
                f"finished_at, change_id, {OTHER_INPUT_SQL}")
#: BRAIN-5f-3b: the record changes that wait for a free place come after the runs, and the next
#: one to start is the first of them. So they hide no card and no failure. A derived table,
#: because PostgreSQL sorts a union by its columns only.
#: The limit holds for each of the two parts.
_RUNS_SQL = (
    # Task 7410: the owner of the workflow, for `other_member`. The answer never holds it.
    "SELECT r.*, (SELECT w.owner_email FROM workflows w WHERE w.id = :wid) AS workflow_owner "
    f"FROM ((SELECT {_RUN_COLUMNS}, 0 AS part FROM workflow_runs "
    "WHERE workflow_id = :wid AND status <> 'queued' ORDER BY started_at DESC LIMIT :limit) "
    f"UNION ALL (SELECT {_RUN_COLUMNS}, 1 AS part FROM workflow_runs "
    "WHERE workflow_id = :wid AND status = 'queued' ORDER BY change_id LIMIT :limit)) r "
    "ORDER BY part, CASE WHEN part = 0 THEN started_at END DESC, change_id"
)


@router.get("/{workflow_id}/runs")
async def list_runs(
    workflow_id: str,
    limit: int = 25,
    user: UserContext = Depends(get_current_user),
) -> list[dict[str, Any]]:
    limit = max(1, min(limit, MAX_RUNS_PAGE))
    async with _tenant_session() as db:
        rows = (
            await db.execute(
                text(_RUNS_SQL),
                {"wid": workflow_id, "limit": limit},
            )
        ).fetchall()
    return [
        {
            "id": str(r.id),
            "version": r.version,
            "trigger_kind": r.trigger_kind,
            "run_mode": r.run_mode,
            "status": r.status,
            "error": r.error,
            "started_by": r.started_by,
            "started_at": iso(r.started_at),
            "finished_at": iso(r.finished_at),
            "other_member": run_of_other_member(r, _reader(user)),
        }
        for r in rows
    ]


def _studio_event_run(row: Any) -> bool:
    """True for a run of a Studio record, form or timer event (SHARE-1e). Only
    server code writes the two facts: ``started_by`` of the door and of the
    timer scan, and the record link.

    Two rows copy an event and hold neither fact: a safe test that runs a past
    run again (``safe_test.py``), and the row of a skipped event
    (``triggers._record_skip``). For those two the stored source decides too. A
    member can type that source in a sample, and it then only takes data away."""
    from gateway.routes.workflows.scheduler import TIMER_STARTED_BY
    from gateway.studio.preview import STUDIO_EVENT_SOURCES

    doors = {TIMER_STARTED_BY, *(f"event:{s}" for s in STUDIO_EVENT_SOURCES)}
    if row.started_by in doors or getattr(row, "package_id", None) is not None:
        return True
    if not (row.run_mode == RUN_MODE_SAFE
            or (row.trigger_kind == "event" and row.started_by == "scheduler")):
        return False
    stored = parse_jsonb(row.trigger_payload, {})
    return isinstance(stored, dict) and stored.get("source") in STUDIO_EVENT_SOURCES


def _short(value: Any) -> dict[str, Any]:
    """The payload that a non-owner reads: ``triggers.shared_payload``, with the
    source and the event type of the door."""
    stored = value if isinstance(value, dict) else {}
    return {**{k: stored[k] for k in ("source", "event_type") if k in stored},
            **triggers.shared_payload(stored)}


def _event_of(value: dict[str, Any]) -> dict[str, Any]:
    """*value* with no mark of ``record_loss``. That module marks the stored payload
    after the run, and a step output that copied the payload before has no mark."""
    return {k: v for k, v in value.items() if k not in record_loss.MARKS}


@dataclass(frozen=True)
class _RunCut:
    """The cut of a Studio event run for a reader who does not own the app
    (SHARE-1e). *steps* holds the ids of the trigger steps, whose output is a
    copy of *payload*, the stored one with no mark (:func:`_event_of`). ``None`` means that the graph is unknown,
    and then the output of EACH step takes the cut. A piece of the payload in a
    later step, such as one id in a text, stays a gap of C8d."""

    steps: frozenset[str] | None
    payload: dict[str, Any]

    def copies(self, value: Any) -> Any:
        """*value* with each copy that equals the payload cut, at any depth. An
        output step can answer ``{{trigger}}``. It changes nothing in place."""
        if isinstance(value, dict):
            if _event_of(value) == self.payload:
                return _short(value)
            return {k: self.copies(v) for k, v in value.items()}
        return [self.copies(v) for v in value] if isinstance(value, list) else value

    def result(self, node_id: str, result: Any) -> Any:
        """A node result with its output cut. It returns a copy."""
        if not isinstance(result, dict) or result.get("output") is None:
            return result
        trigger = self.steps is None or node_id in self.steps
        return {**result, "output": (_short if trigger else self.copies)(result["output"])}

    def event(self, event: dict[str, Any]) -> dict[str, Any]:
        """An event of the hub, which holds the raw output of the engine. So the
        output takes the JSON form of the stored payload first. A clamped output
        (``service._safe_detail``) is text that can hold a copy, so its preview
        goes, unless the stored payload is short already and hides nothing. The
        readers of a run share the event, and it does not change."""
        if event.get("output") is None:
            return event
        output = json.loads(json.dumps(event["output"], default=str))
        if isinstance(output, dict) and output.get("_truncated"):
            if self.payload and _short(self.payload) == self.payload:
                return event
            output = {"_truncated": True}
        cut: dict[str, Any] = self.result(
            str(event.get("node_id") or ""), {**event, "output": output})
        return cut


async def _cut_for(row: Any, reader: str) -> _RunCut | None:
    """The cut of *row* for the member *reader*, or None for the full run. The
    ONE owner question of :func:`get_run`, :func:`stream_run` and
    ``service.run_summary`` (the chat tool), asked once for each read. An empty
    *reader* owns nothing.

    A run of another source gets None with no read. A Studio event names a
    record and its writer, so only the owner of the app reads it in full, by
    the rule of the event door. It covers the rows of before the rule. It fails
    closed: a deleted app, a fault or an unknown graph gives a cut."""
    if not _studio_event_run(row):
        return None
    from gateway.studio import access, packages_store

    payload = _stored_input(row)
    stored = payload if isinstance(payload, dict) else {}
    steps: frozenset[str] = frozenset()
    try:
        org = str(row.organization_id)
        # Before the session: the resolver opens a session of its own.
        held = await access.members_holding_studio([reader], org)
        async with _tenant_session(org) as db:
            found = await access.member_package(
                db, member=reader, package_id=row.package_id or stored.get("package_id"),
                organization_id=org, studio_held=held.get(reader, False))
            if isinstance(found, packages_store.Package):
                return None
            # A safe test ran the draft, and no version holds that graph.
            graph = {} if row.run_mode == RUN_MODE_SAFE else await _pinned_graph(db, row)
        steps = frozenset(str(b.get("id")) for b in graph.get("blocks") or []
                          if b.get("type") == "trigger")
    except Exception as exc:  # fail closed
        _log.warning("workflows.run_payload_check_failed", run_id=str(row.id),
                     error=type(exc).__name__)
    return _RunCut(steps or None, _event_of(stored))


def _reader(user: UserContext) -> str:
    return str(getattr(user, "email", "") or "").strip().lower()


def _stored_input(row: Any) -> Any:
    """The stored input of the run *row*, with no :data:`core.OTHER_INPUT` of a safe test."""
    stored = parse_jsonb(row.trigger_payload, {})
    if isinstance(stored, dict) and getattr(row, "run_mode", None) == RUN_MODE_SAFE:
        return {k: v for k, v in stored.items() if k != OTHER_INPUT}
    return stored


async def input_for(row: Any, user: UserContext) -> dict[str, Any]:
    """The stored input of the run *row* as *user* may read it. "Run again"
    (``safe_test.py``) copies it to a new run, so the copy takes the same cut."""
    stored = _stored_input(row)
    if await _cut_for(row, _reader(user)) is not None:
        return _short(stored)
    if not isinstance(stored, dict):
        return {}
    # A mark of `record_loss` says something of the old run, and never of the new one. The
    # marks of a run are on a run with a record link. The payload of each other run belongs to its sender.
    return _event_of(stored) if getattr(row, "package_id", None) else stored


def _cut_run(cut: _RunCut, payload: Any, results: Any, output: Any) -> tuple[Any, Any, Any]:
    """The payload, the node results and the output of a run, with *cut*."""
    if isinstance(results, dict):
        results = {nid: cut.result(str(nid), res) for nid, res in results.items()}
    return _short(payload), results, cut.copies(output)


@router.get("/runs/{run_id}")
async def get_run(
    run_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        row = (
            await db.execute(
                text(
                    f"SELECT r.*, {OTHER_INPUT_SQL}, (SELECT w.owner_email FROM workflows w "
                    "WHERE w.id = r.workflow_id) AS workflow_owner "
                    "FROM workflow_runs r WHERE r.id = :id"
                ),
                {"id": run_id},
            )
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Run not found")
    status = row.status
    error = row.error
    # Honesty about restarts (spec §3.3): a "running" run with no live hub
    # entry died with the process — report it failed rather than forever-live.
    if status == "running" and hub_for(str(row.id)) is None:
        status = "failed"
        error = error or "interrupted by a platform restart"
    # Lazy reject reconciliation (spec F11): the broker only marks a rejected
    # proposal — nothing calls back into the run. Reads reconcile it.
    if status == "paused":
        status, error = await _reconcile_rejected_pause(str(row.id), status, error)
    payload = _stored_input(row)
    results, output = parse_jsonb(row.node_results, {}), parse_jsonb(row.output, None)
    cut = await _cut_for(row, _reader(user))
    if cut is not None:
        payload, results, output = _cut_run(cut, payload, results, output)
    return {
        "id": str(row.id),
        "workflow_id": str(row.workflow_id),
        "workflow_name": row.workflow_name,
        "version": row.version,
        "trigger_kind": row.trigger_kind,
        "run_mode": row.run_mode,
        "trigger_payload": payload,
        "status": status,
        "error": error,
        "node_results": results,
        "output": output,
        "started_by": row.started_by,
        "started_at": iso(row.started_at),
        "finished_at": iso(row.finished_at),
        "other_member": run_of_other_member(row, _reader(user)),
    }


@router.get("/runs/{run_id}/steps")
async def get_run_steps(
    run_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The human steps of one run, in walk order (STU-E4b, ``ai_studio.md`` E4).

    Each step is ``node_id``, ``title``, ``assignee``, ``state`` and
    ``task_id``. The title and the person come from the literal config of the
    graph that the run pinned. The state comes from the node result, the
    ``task`` pause and the task, through :func:`human_step.task_outcome`.

    **Access is the access of** :func:`get_run`: the router gate and the
    tenant session, with no other check. A run of another org, an unknown id
    and an id that is not a UUID each get the same 404.

    **This route gives the task id only to the person of the step.** The task
    is in the personal project of that person. ``task_id`` is null unless the
    caller IS that person and the task still exists. Each other caller gets
    the state word and nothing else of the task. :func:`get_run` and the stream
    still show the task id of a done step in ``node_results``. That is a known
    gap, and this route does not change it.

    **A cap.** The answer holds at most :data:`MAX_RUN_STEPS` steps, the first
    ones in walk order, and ``truncated`` says when the run has more.

    ``other_member`` is True when the caller does not own the workflow (task 7410).
    """
    try:
        rid = str(uuid.UUID(str(run_id).strip()))
    except ValueError:
        # Before the session: a bad id is a 404, never a database error.
        raise HTTPException(status_code=404, detail="Run not found") from None
    viewer = str(getattr(user, "email", "") or "").strip().lower()
    alive = hub_for(rid) is not None
    # ONE session: the run, its pauses and each task are read in one
    # transaction, so a resume between two reads cannot split the answer.
    async with _tenant_session() as db:
        read = await _read_steps(db, rid, viewer, alive)
    if read is None:
        raise HTTPException(status_code=404, detail="Run not found")
    steps, truncated, owner = read
    return {"run_id": rid, "steps": steps, "truncated": truncated,
            "other_member": of_other_member(owner, viewer)}


async def _read_steps(
    db: Any, run_id: str, viewer: str, alive: bool,
) -> tuple[list[dict[str, Any]], bool, str | None] | None:
    """The steps of *run_id* on *db*, the ``truncated`` mark and the owner of the
    workflow, or None when the session sees no run. Only the first
    :data:`MAX_RUN_STEPS` steps read a task."""
    run = (
        await db.execute(
            text(
                "SELECT r.id, r.workflow_id, r.version, r.status, r.node_results, "
                "r.organization_id, (SELECT w.owner_email FROM workflows w "
                "WHERE w.id = r.workflow_id) AS workflow_owner "
                "FROM workflow_runs r WHERE r.id = CAST(:id AS uuid)"
            ),
            {"id": run_id},
        )
    ).fetchone()
    if run is None:
        return None
    status = str(run.status or "")
    if status == "running" and not alive:
        status = "failed"  # the honesty rule of `get_run`
    results = parse_jsonb(run.node_results, {})
    results = results if isinstance(results, dict) else {}
    pauses = (
        await db.execute(text(human_step.RUN_PAUSES_SQL), {"run_id": run_id})
    ).fetchall()
    newest: dict[str, Any] = {}
    for pause in pauses:
        newest.setdefault(str(pause.node_id), pause)
    org = str(getattr(run, "organization_id", "") or "").strip().lower()
    serialized = await _pinned_graph(db, run)
    rows = human_step.step_rows(serialized)
    shown = list(itertools.islice(rows, MAX_RUN_STEPS))
    steps = [
        await _one_step(db, run_id, row, results.get(row["node_id"]),
                        newest.get(row["node_id"]), status, viewer, org)
        for row in shown
    ]
    return steps, len(rows) > len(shown), getattr(run, "workflow_owner", None)


async def _pinned_graph(db: Any, run: Any) -> dict[str, Any]:
    """The graph that the run pinned. The newest pause snapshot holds it, and
    a run with no pause reads its published version."""
    row = (
        await db.execute(text(human_step.PINNED_GRAPH_SQL), {"run_id": str(run.id)})
    ).fetchone()
    found = parse_jsonb(row.serialized, None) if row is not None else None
    if not isinstance(found, dict):
        found = await load_version_serialized(db, str(run.workflow_id), int(run.version or 0))
    return found if isinstance(found, dict) else {}


async def _one_step(
    db: Any, run_id: str, row: dict[str, Any], result: Any, pause: Any,
    run_status: str, viewer: str, org: str,
) -> dict[str, Any]:
    """One step of the answer. The task is read only when the state needs it
    (a pending pause), or when the caller is its person and may get its id. A
    rejected or resolved pause decides the state with no read, so a reader who
    is not the person never learns the live state of the private task after
    the run ended."""
    node_id = row["node_id"]
    task_id = human_step.task_id_of({"task_id": pause.task_id}) if pause is not None else None
    output = result.get("output") if isinstance(result, dict) else None
    if task_id is None and isinstance(output, dict):
        task_id = human_step.task_id_of(output)  # the runner's copy (`runner.py`)
    person = human_step.step_person(pause.assignee) if pause is not None else None
    person = person or row["assignee"]
    mine = bool(viewer) and viewer == person
    pause_status = str(pause.status) if pause is not None else None
    task: Any = None
    outcome: str | None = None
    if task_id is not None and (mine or pause_status == "pending"):
        task = await human_step.read_task(db, task_id, run_id, node_id, person or "", org)
        if pause_status == "pending":
            outcome = human_step.task_outcome(task)
    return {
        "node_id": node_id,
        "title": row["title"],
        "assignee": row["assignee"],
        "state": human_step.step_state(
            result=result, pause_status=pause_status, outcome=outcome, run_status=run_status,
        ),
        # This route gives the task id only to the person of the step, and only
        # while the task exists.
        "task_id": task_id if mine and task is not None else None,
    }


@router.get("/runs/{run_id}/stream")
async def stream_run(
    run_id: str,
    user: UserContext = Depends(get_current_user),
) -> StreamingResponse:
    """SSE: replay this run's node events, then tail live until it finishes.

    SHARE-1e: the run row is read first, in the tenant session, on each path.
    It tells the source of the run, so the cut is known before the first event.
    A run that the session does not see gets ``run not found``, live or not."""

    async def _generate():
        # The tenant scope is still bound here: `TenantScopeMiddleware` is
        # pure ASGI, so the streamed body is produced inside the request's
        # scope, not after it.
        async with _tenant_session() as db:
            row = (
                await db.execute(
                    text(
                        "SELECT id, workflow_id, version, status, error, node_results, "
                        "started_by, trigger_kind, run_mode, trigger_payload, "
                        "organization_id, package_id "
                        "FROM workflow_runs WHERE id = :id"
                    ),
                    {"id": run_id},
                )
            ).fetchone()
        if row is None:
            yield _sse({"event": "error", "error": "run not found"})
            return
        cut = await _cut_for(row, _reader(user))
        hub = hub_for(run_id)
        if hub is None:
            # Finished (or lost) run: serve the stored summary once and close.
            for node_id, result in (parse_jsonb(row.node_results, {}) or {}).items():
                result = result if cut is None else cut.result(str(node_id), result)
                yield _sse(
                    {
                        "event": "node",
                        "node_id": node_id,
                        "status": result.get("status", "ok"),
                        "output": result.get("output"),
                        "error": result.get("error"),
                        # FO-61b: the step gave its sample data and did not run.
                        **({SAMPLE_KEY: True} if result.get(SAMPLE_KEY) is True else {}),
                    }
                )
            yield _sse({"event": "run", "status": row.status, "error": row.error})
            return

        queue: asyncio.Queue = asyncio.Queue()
        hub.queues.add(queue)
        try:
            for event in list(hub.events):
                yield _sse(event if cut is None else cut.event(event))
            if hub.done:
                return
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=30.0)
                except TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if event is None:
                    return
                yield _sse(event if cut is None else cut.event(event))
        finally:
            hub.queues.discard(queue)

    return StreamingResponse(
        _generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, default=str)}\n\n"


async def _reconcile_rejected_pause(
    run_id: str, status: str, error: str | None
) -> tuple[str, str | None]:
    """If the pause's approvals-inbox proposal was rejected, or was approved
    and its resume failed, the run is over: mark it cancelled (and the pause
    rejected). Nobody can approve that proposal again. Best-effort on read.

    The scan of ``conversation.py`` ends each such run too, with nobody who
    opens it (task 6756). This read is faster for the person who looks. Each
    UPDATE names the status that it read, as ``resume_run`` does. So a resume
    that wins the row keeps the run (task 6742).

    The best-effort `except` wraps the `async with`: an exception mid-write
    rolls the transaction back and the caller keeps the stored status, same
    as before the H2 conversion."""
    try:
        async with _tenant_session() as db:
            pause = (
                await db.execute(
                    text(
                        "SELECT id, snapshot FROM workflow_run_pauses "
                        "WHERE run_id = :id AND status = 'pending' "
                        "ORDER BY created_at DESC LIMIT 1"
                    ),
                    {"id": run_id},
                )
            ).fetchone()
            if pause is None:
                return status, error
            action_id = str((parse_jsonb(pause.snapshot, {}) or {}).get("action_id") or "")
            if not action_id:
                return status, error
            action = (
                await db.execute(
                    text("SELECT status FROM pending_actions WHERE id = :id"),
                    {"id": action_id},
                )
            ).fetchone()
            reason = _DEAD_APPROVALS.get(action.status) if action is not None else None
            if reason is None:
                return status, error
            won = (
                await db.execute(
                    text(
                        "UPDATE workflow_run_pauses SET status = 'rejected', "
                        "resolved_at = now() WHERE id = :id AND status = 'pending' "
                        "RETURNING id"
                    ),
                    {"id": str(pause.id)},
                )
            ).fetchone()
            if won is None:
                return status, error
            moved = (
                await db.execute(
                    text(
                        "UPDATE workflow_runs SET status = 'cancelled', "
                        "error = :error, finished_at = now() "
                        "WHERE id = :id AND status = 'paused' RETURNING id"
                    ),
                    {"id": run_id, "error": reason},
                )
            ).fetchone()
            if moved is None:
                await db.rollback()
                return status, error
            return "cancelled", reason
    except Exception:
        return status, error
