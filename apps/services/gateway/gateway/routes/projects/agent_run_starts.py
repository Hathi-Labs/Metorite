"""The start order of Metorite Forge (FORGE-3, task 5956, epic 5929).

Spec: ``project-docs/specs/metorite_forge.md`` §4.3 "The states of a start
order", §4.4 "The fields", §4.5 "Start one time only", §5 "The four checks"
and §14.2 FORGE-3.

    POST /projects/tasks/{task_id}/starts   a member orders a start at one seat
    GET  /projects/tasks/{task_id}/starts   the start orders of one task

This module is the ONE writer of ``pm_agent_run_starts`` (migration
``687_pm_agent_run_starts.sql``, FORCE RLS). FORGE-3 writes the order in the
state ``waiting``. FORGE-4 adds the Foreman's call that takes it.

The rules:

* ``forge_checks.forge_allowed`` is the one reader of ``FORGE_ORGS``. Off,
  each route answers 404 before any read. The routes also need the flag of
  agent runs, as the member start of ``agent_runs`` does.
* Only a person orders a start here. A signed agent gets 403 ``member_only``.
  The spec does not say yet which seat a start by a session takes.
* The order of the checks: the project check (404, so the route never shows
  that a task exists), the archived project (409, ``core.assert_task_project_open``),
  the person check (403 ``not_your_machine``), and the caller's own open run of
  the task (409 ``start_exists``).
* The run opens through the existing member start,
  ``agent_runs.start_agent_run``, in the state ``created``. This module does
  not copy that path. A start with no text sends the standard wish
  :data:`DEFAULT_WISH`, because that path refuses an empty instruction.
* That path answers 200 with the open run when the caller already holds one.
  This route answers 409 then, and writes no order.
* A read derives ``cancelled`` for an order that is :data:`ORDER_TTL_HOURS`
  old and has not run (``waiting`` or ``taken``). No sweeper writes it.
* Each route takes its session from ``_tenant_session()``, so the tenant and
  the member are those of the session, never of the request (R5).

**Not atomic.** The run and the order are two transactions, because the
member start owns its own session. If the order insert fails after the run
opened, the run stays ``created`` with no order. The next start of the task
then gets 409, and the member can stop the run as today.
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Response
from gateway.routes.projects import agent_runs
from gateway.routes.projects.agent_runs import (
    MAX_BODY,
    StartIn,
    _clean_body,
    _member,
    _parse_uuid,
    _refusal,
    require_agent_runs,
)
from gateway.routes.projects.core import (
    _tenant_session,
    assert_task_project_open,
    resolve_visibility,
    router,
)
from gateway.routes.projects.filters import AGENT_RUN_OPEN_STATUSES, connection_gone_sql
from gateway.routes.projects.forge_checks import check_person, check_project, forge_allowed
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

#: The standard wish of a start with no text (§14.2 FORGE-3).
DEFAULT_WISH = "Work on this task"
#: The age of an order that has not run, after which a read says ``cancelled``.
ORDER_TTL_HOURS = 24
#: The states of the table (migration 687). FORGE-3 writes ``waiting``.
START_STATES: tuple[str, ...] = (
    "waiting", "taken", "running", "stopping", "ended", "refused", "cancelled",
)
#: The open states: the unique index allows one of them for each run.
OPEN_STATES: tuple[str, ...] = ("waiting", "taken", "running", "stopping")
#: The states that a read turns into ``cancelled`` after :data:`ORDER_TTL_HOURS`.
NOT_RUN_STATES: tuple[str, ...] = ("waiting", "taken")
#: ``ordered_by`` of an order from this route.
ORDERED_BY_MEMBER = "member"
#: The key of a CLI: ``claude``, ``codex``, ``custom:<name>``. The same shape
#: as the CHECK of migration 687.
AGENT_KEY_PATTERN = r"^[a-z0-9][a-z0-9:_.-]{0,63}$"
#: The most orders of one task in one read, newest first.
STARTS_READ_MAX = 50

MEMBER_ONLY = "member_only"
MEMBER_ONLY_TEXT = "Only a person orders a start of an agent here."
START_EXISTS = "start_exists"
START_EXISTS_TEXT = "You already have an open agent run on this task."


class StartOrderIn(BaseModel):
    """``POST /projects/tasks/{id}/starts``. The member and the tenant never
    come from this body (R5)."""

    model_config = ConfigDict(extra="forbid")

    #: The seat: one of the caller's own agent connections with a machine record.
    connection_id: str = Field(min_length=1, max_length=64)
    #: The first instruction. Empty or absent: :data:`DEFAULT_WISH`.
    text: str | None = Field(default=None, max_length=MAX_BODY)
    #: The key of a CLI. Absent: the default of the seat.
    agent: str | None = Field(default=None, pattern=AGENT_KEY_PATTERN)


#: The caller's own open run of the task, with a live connection. The gate of
#: ``agent_runs`` takes over a run whose connection is gone, so this read
#: leaves such a run out.
_OWN_OPEN_RUN_SQL = (
    "SELECT r.id FROM pm_agent_runs r"
    " WHERE r.task_id = CAST(:tid AS uuid) AND r.task_id IS NOT NULL"
    "   AND r.member_email = :me"
    "   AND r.status = ANY(:open)"
    f"  AND NOT {connection_gone_sql('r')}"
    " LIMIT 1"
)

#: The state of an order as a read shows it: ``cancelled`` for an order that
#: has not run and is :data:`ORDER_TTL_HOURS` old.
_STATE_SQL = (
    "CASE WHEN s.state IN ('waiting', 'taken')"
    f"     AND s.made_at <= now() - interval '{ORDER_TTL_HOURS} hours'"
    " THEN 'cancelled' ELSE s.state END"
)

_COLUMNS_SQL = (
    "s.id, s.run_id, s.task_id, s.member_email, s.ordered_by, s.seat_connection_id,"
    " s.agent, s.folder, s.kind, s.reason, s.result, s.commit_sha, s.moved_from,"
    " s.made_at, s.taken_at, s.running_at, s.ended_at,"
    f" {_STATE_SQL} AS state"
)

_INSERT_SQL = (
    "INSERT INTO pm_agent_run_starts AS s"
    " (run_id, task_id, member_email, ordered_by, seat_connection_id, agent, kind, state)"
    " VALUES (CAST(:rid AS uuid), CAST(:tid AS uuid), :me, :by, CAST(:seat AS uuid),"
    "         :agent, 'work', 'waiting')"
    f" RETURNING {_COLUMNS_SQL}"
)

_LIST_SQL = (
    f"SELECT {_COLUMNS_SQL} FROM pm_agent_run_starts s"
    " WHERE s.task_id = CAST(:tid AS uuid)"
    f" ORDER BY s.made_at DESC, s.id LIMIT {STARTS_READ_MAX}"
)


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def start_out(row: Any) -> dict[str, Any]:
    """The wire shape of one order."""
    return {
        "id": str(row.id),
        "run_id": str(row.run_id),
        "task_id": str(row.task_id),
        "member_email": row.member_email,
        "ordered_by": row.ordered_by,
        "seat_connection_id": (
            str(row.seat_connection_id) if row.seat_connection_id is not None else None),
        "agent": row.agent,
        "folder": row.folder,
        "kind": row.kind,
        "state": row.state,
        "reason": row.reason,
        "result": row.result,
        "commit_sha": row.commit_sha,
        "moved_from": str(row.moved_from) if row.moved_from is not None else None,
        "made_at": _iso(row.made_at),
        "taken_at": _iso(row.taken_at),
        "running_at": _iso(row.running_at),
        "ended_at": _iso(row.ended_at),
    }


def _require_forge(user: UserContext) -> None:
    """404 while ``FORGE_ORGS`` does not hold the org of the session."""
    if not forge_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")


async def _forge_gate(user: UserContext = Depends(get_current_user)) -> None:
    """A route dependency, so the 404 comes before FastAPI reads the body.

    A handler check alone lets a malformed POST get 422 with the flag off,
    and that shows the dark route exists.
    """
    _require_forge(user)


_GATES = [Depends(require_agent_runs), Depends(_forge_gate)]


@router.post("/tasks/{task_id}/starts", status_code=201, dependencies=_GATES)
async def post_start_order(
    task_id: str, payload: StartOrderIn,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """A member orders a start of an agent at one of their own seats (FORGE-3).

    201 with the order (state ``waiting``) and the run (state ``created``).
    404 with the flag off, and for a task that the caller cannot open. 409
    for a task of an archived project. 403
    ``member_only`` for a signed agent, and ``not_your_machine`` for a seat
    that is not the caller's. 409 ``start_exists`` when the caller already has
    an open run of the task, and 409 ``task_held`` (from the member start)
    when another holds it.
    """
    _require_forge(user)
    if getattr(user, "agent", None) is not None:
        raise _refusal(403, MEMBER_ONLY, MEMBER_ONLY_TEXT)
    task_id = _parse_uuid(task_id, "Task")
    seat = _parse_uuid(payload.connection_id, "Connection")
    me = _member(user)
    wish = _clean_body(payload.text) or DEFAULT_WISH

    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        task = await check_project(db, vis, task_id)
        # No new agent work on a task of an archived project (409).
        await assert_task_project_open(db, task)
        await check_person(db, me, seat)
        own = (await db.execute(text(_OWN_OPEN_RUN_SQL), {
            "tid": task_id, "me": me, "open": list(AGENT_RUN_OPEN_STATUSES),
        })).fetchone()
        if own is not None:
            raise _refusal(409, START_EXISTS, START_EXISTS_TEXT)

    # The run opens by the existing member start, in `created` (§14.2).
    started = await agent_runs.start_agent_run(
        task_id, StartIn(connection_id=seat, body=wish), Response(), user,
    )
    if not started.get("created"):
        # A concurrent start of the same member won the run first.
        raise _refusal(409, START_EXISTS, START_EXISTS_TEXT)
    run = started["run"]

    async with _tenant_session() as db:
        try:
            async with db.begin_nested():
                row = (await db.execute(text(_INSERT_SQL), {
                    "rid": run["id"], "tid": task_id, "me": me, "by": ORDERED_BY_MEMBER,
                    "seat": seat, "agent": payload.agent,
                })).fetchone()
        except IntegrityError as exc:
            raise _refusal(409, START_EXISTS, START_EXISTS_TEXT) from exc
    return {"start": start_out(row), "run": run, "created": True}


@router.get("/tasks/{task_id}/starts", dependencies=_GATES)
async def list_start_orders(
    task_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The start orders of one task, newest first (FORGE-3).

    404 with the flag off, and for a task that the caller cannot open. Who
    sees an order is who sees its task (§5.1). FORCE RLS keeps each order in
    its own organization.
    """
    _require_forge(user)
    task_id = _parse_uuid(task_id, "Task")
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await check_project(db, vis, task_id)
        rows = (await db.execute(text(_LIST_SQL), {"tid": task_id})).fetchall()
    return {"starts": [start_out(r) for r in rows]}
