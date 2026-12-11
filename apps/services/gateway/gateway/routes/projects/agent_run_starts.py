"""The start order of Metorite Forge (FORGE-3, task 5956, and FORGE-3b, task 6022).

Spec: ``project-docs/specs/metorite_forge.md`` §4.3 "The states of a start
order", §4.4 "The fields", §4.5 "Start one time only", §5 "The four checks"
and §14.2 FORGE-3.

    POST /projects/tasks/{task_id}/starts   a member orders a start at one seat
    GET  /projects/tasks/{task_id}/starts   the start orders of one task

This module is the ONE writer of ``pm_agent_run_starts`` (migration
``705_pm_agent_run_starts.sql``, FORCE RLS). It writes the order in the
state ``waiting``. FORGE-4 adds the Foreman's call that takes it.

**One door (FORGE-3b).** The member start ``POST /tasks/{id}/agent-runs``
(``agent_runs.start_agent_run``) is the one start path. When ``FORGE_ORGS``
holds the org and a person names a seat, that path calls the hooks of this
module. A seat is a connection with a machine record (``forge_checks.is_seat``).

1. :func:`forge_start` reads no row. It is true for a person who names a
   connection while the flag holds the org.
2. :func:`check_start` runs after the project check. A connection with no
   machine record (an editor sign-in, §11.4 ``when_open``) keeps the path of
   before, and the start writes no order. For a seat: the archived project
   (409) and the person check (403 ``not_your_machine``). A CLI key
   (``agent``) on a start that writes no order is 422.
   :func:`free_stale_own_run` takes the stale own run over after the replay
   read of ``idempotency_key`` (see below).
3. :func:`write_order` writes the order in the SAME transaction as the run.
   A failed insert rolls back the run too, so no run stays ``created``
   with no order.

``POST /starts`` calls the same path with :data:`DEFAULT_WISH` when the text
is empty. It adds the flag 404 (a route dependency) and the 403
``member_only`` of a signed agent first. It has no write of its own. Its
body is a :class:`SeatStartIn`, so a connection with no machine record gets
the 403 of the person check there, and never a run with no order.

The rules:

* **A double click joins.** A second start of the same member finds the open
  run by the EA12-6 rule. Both doors answer 200 with ``created: false``, the
  run and its order. The second start writes no order. It writes no prompt
  on a ``created`` run with the same text, or from ``/starts``
  (:func:`skips_prompt`). Any other join is a prompt, as before.
* **A stale own run does not block.** The open-run rule of a person takes no
  lease, so a ``created`` run with no Foreman would hold its member for
  ever. :func:`free_stale_own_run` moves the member's own open run of the
  task to ``abandoned`` when it keeps the task no longer
  (``filters.holder_free``).
  The gate then opens a new run, as it does for the run of another member.
* **A read derives** ``cancelled`` for an order that has not run
  (``waiting`` or ``taken``) when it is :data:`ORDER_TTL_HOURS` old, or when
  its run is no longer open. No sweeper writes it. The order never keeps the
  task: only its run does, by the one open run of each task.
* Each route takes its session from ``_tenant_session()``, so the tenant and
  the member are those of the session, never of the request (R5).
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common.brand import branded
from fastapi import Depends, HTTPException, Response
from gateway.routes.projects import agent_runs
from gateway.routes.projects.agent_runs import (
    _HOLDER_SQL,
    MAX_BODY,
    StartIn,
    _clean_body,
    _free,
    _member,
    _parse_uuid,
    _refusal,
    _take_over,
    require_agent_runs,
)
from gateway.routes.projects.core import (
    _tenant_session,
    assert_task_project_open,
    resolve_visibility,
    router,
)
from gateway.routes.projects.filters import AGENT_RUN_OPEN_STATUSES
from gateway.routes.projects.forge_checks import (
    CLI_KEY_PATTERN,
    check_person,
    check_project,
    forge_allowed,
    is_seat,
)
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

#: The standard wish of a start with no text (§14.2 FORGE-3).
DEFAULT_WISH = "Work on this task"
#: The age of an order that has not run, after which a read says ``cancelled``.
ORDER_TTL_HOURS = 24
#: The states of the table (migration 705). This module writes ``waiting``.
START_STATES: tuple[str, ...] = (
    "waiting", "taken", "running", "stopping", "ended", "refused", "cancelled",
)
#: The open states: the unique index allows one of them for each run.
OPEN_STATES: tuple[str, ...] = ("waiting", "taken", "running", "stopping")
#: The states that a read turns into ``cancelled`` (:data:`_STATE_SQL`).
NOT_RUN_STATES: tuple[str, ...] = ("waiting", "taken")
#: ``ordered_by`` of an order from a member start.
ORDERED_BY_MEMBER = "member"
#: The key of a CLI: ``claude``, ``codex``, ``custom:<name>``.
AGENT_KEY_PATTERN = CLI_KEY_PATTERN
#: The most orders of one task in one read, newest first.
STARTS_READ_MAX = 50

MEMBER_ONLY = "member_only"
MEMBER_ONLY_TEXT = "Only a person orders a start of an agent here."
#: The 422 of a CLI key on a start that writes no order.
CLI_KEY_REFUSED = branded("Only a start at a seat of Metorite Forge names a CLI.")


class SeatStartIn(StartIn):
    """The member start of ``POST /starts``: it must be at a seat. Only
    :func:`post_start_order` makes one. No request body builds it, because
    the route of ``/agent-runs`` reads :class:`StartIn`."""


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


_OPEN_RUN_STATES_SQL = ", ".join(f"'{s}'" for s in AGENT_RUN_OPEN_STATUSES)

#: The state of an order as a read shows it. An order that has not run reads
#: ``cancelled`` when it is :data:`ORDER_TTL_HOURS` old, or when its run is
#: no longer open (a takeover, a release, a stop).
_STATE_SQL = (
    "CASE WHEN s.state IN ('waiting', 'taken')"
    f"     AND (s.made_at <= now() - interval '{ORDER_TTL_HOURS} hours'"
    "          OR NOT EXISTS (SELECT 1 FROM pm_agent_runs sr"
    "                          WHERE sr.id = s.run_id AND sr.task_id IS NOT NULL"
    f"                           AND sr.status IN ({_OPEN_RUN_STATES_SQL})))"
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

#: The newest order of one run: the answer of a start that joins the run.
_RUN_ORDER_SQL = (
    f"SELECT {_COLUMNS_SQL} FROM pm_agent_run_starts s"
    " WHERE s.run_id = CAST(:rid AS uuid)"
    " ORDER BY s.made_at DESC, s.id LIMIT 1"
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


# ── The hooks of the one start path (FORGE-3b) ──────────────────────────────


def forge_start(user: UserContext, payload: StartIn) -> bool:
    """True when this member start may write a start order: ``FORGE_ORGS``
    holds the org of the session, the caller is a person, and the body names
    a connection. It reads no row. :func:`check_start` decides at the seat.
    A CLI key on any other start is 422 here, before any read, as the body
    model refused it before FORGE-3b."""
    wanted = (
        getattr(user, "agent", None) is None
        and bool(payload.connection_id)
        and forge_allowed(getattr(user, "organization_id", None))
    )
    if payload.agent is not None and not wanted:
        raise HTTPException(status_code=422, detail=CLI_KEY_REFUSED)
    return wanted


async def check_start(db: Any, user: UserContext, task: Any, payload: StartIn, *,
                      on: bool) -> bool:
    """True when the start writes an order. It runs after the project check
    (``load_visible_task``) and before any write.

    False with no further read when *on* (:func:`forge_start`) is false, and
    for a connection with no machine record, unless *payload* is a
    :class:`SeatStartIn`. Then a CLI key is 422, as the body model refused it
    before FORGE-3b. For a seat, in this order:

    1. The archived project: 409 (``core.assert_task_project_open``).
    2. The person check: 403 ``not_your_machine`` (``forge_checks.check_person``).

    The stale own run is :func:`free_stale_own_run`, after the replay read.
    """
    seat = _parse_uuid(str(payload.connection_id), "Connection") if on else None
    if seat is None or not (isinstance(payload, SeatStartIn) or await is_seat(db, seat)):
        if payload.agent is not None:
            raise HTTPException(status_code=422, detail=CLI_KEY_REFUSED)
        return False
    await assert_task_project_open(db, task)
    await check_person(db, _member(user), seat)
    return True


async def free_stale_own_run(db: Any, user: UserContext, task: Any, *, on: bool) -> None:
    """The stale own run, when *on* (:func:`check_start` said the start writes
    an order). The caller's own open run of the task moves to ``abandoned``
    when its lease ended or its connection is gone (``filters.holder_free``).
    Else the open-run rule of a person would join that run for ever. A live
    own run stays, so a double click joins.

    The start calls it after the replay read of ``idempotency_key``. So a
    replay with the key of the stale run returns that run and commits no
    takeover."""
    if not on:
        return
    me = _member(user)
    holder = (await db.execute(text(_HOLDER_SQL), {
        "tid": str(task.id), "open": list(AGENT_RUN_OPEN_STATUSES),
    })).fetchone()
    if holder is not None and holder.member_email == me and _free(holder):
        await _take_over(db, holder, me=me, via=None)


#: The first prompt of one run: the text of the start that made it.
_FIRST_PROMPT_SQL = (
    "SELECT a.content ->> 'body' FROM pm_agent_run_activities a"
    " WHERE a.run_id = CAST(:rid AS uuid) AND a.type = 'prompt'"
    " ORDER BY a.seq LIMIT 1"
)


def start_text(payload: StartIn) -> str:
    """The text of a start, as the first prompt stores it: cleaned and
    stripped (``agent_runs._clean_body``), or :data:`DEFAULT_WISH` when empty."""
    return _clean_body(payload.body) or DEFAULT_WISH


async def skips_prompt(db: Any, run: Any, payload: StartIn, *, on: bool) -> bool:
    """True when a start that joins the caller's own open *run* writes no
    prompt. Only an order start (*on*) skips it, in two cases:

    * ``/agent-runs`` on a run that is still ``created``, with the SAME text as
      the first prompt of the run. That is the double click that the order
      covers. Another text on a ``created`` run takes the old path, so the
      status machine answers 409 "The agent has not picked this run up yet".
    * Any start of ``/starts`` (:class:`SeatStartIn`). That route is dark,
      and it is the only maker of the class. Its text on a live run is
      dropped with 200, so a screen must not say "sent" for it.

    Any other join writes the prompt as before, and the status machine
    decides. A retry of the same request reuses its ``idempotency_key``, and
    the replay read answers it before this point."""
    if not on:
        return False
    if isinstance(payload, SeatStartIn):
        return True
    if run.status != "created":
        return False
    first = (await db.execute(text(_FIRST_PROMPT_SQL), {"rid": str(run.id)})).scalar()
    return first == start_text(payload)


async def write_order(db: Any, *, on: bool, run_id: str, task_id: str, me: str,
                      seat: str, agent: str | None) -> dict[str, Any] | None:
    """Write the order of a new run in *db*, the transaction of the run. An
    error rolls back both. ``None`` and no write when *on* is false."""
    if not on:
        return None
    row = (await db.execute(text(_INSERT_SQL), {
        "rid": run_id, "tid": task_id, "me": me, "by": ORDERED_BY_MEMBER,
        "seat": seat, "agent": agent,
    })).fetchone()
    return start_out(row)


async def order_of_run(db: Any, run_id: str, *, on: bool) -> dict[str, Any] | None:
    """The newest order of *run_id*, or ``None``: the answer of a start that
    joins an open run. A run from a start before the flag has none. ``None``
    and no read when *on* is false."""
    if not on:
        return None
    row = (await db.execute(text(_RUN_ORDER_SQL), {"rid": run_id})).fetchone()
    return start_out(row) if row is not None else None


def with_start(result: dict[str, Any], order: dict[str, Any] | None, *,
               on: bool) -> dict[str, Any]:
    """*result* of the member start, with the key ``start`` when *on*. With
    the flag off, the answer has no new key."""
    if on:
        result["start"] = order
    return result


# ── The routes ──────────────────────────────────────────────────────────────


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
    task_id: str, payload: StartOrderIn, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """A member orders a start of an agent at one of their own seats.

    The one start path writes the run and the order (``start_agent_run``).
    201 with the order (state ``waiting``) and the run (state ``created``).
    200 with ``created: false``, the open run and its order, when the caller
    already has an open run of the task. 404 with the flag off, and for a task
    that the caller cannot open. 409 for a task of an archived project, and
    ``task_held`` when another holds the task. 403 ``member_only`` for a
    signed agent, and ``not_your_machine`` for a seat that is not the caller's.
    """
    _require_forge(user)
    if getattr(user, "agent", None) is not None:
        raise _refusal(403, MEMBER_ONLY, MEMBER_ONLY_TEXT)
    task_id = _parse_uuid(task_id, "Task")
    seat = _parse_uuid(payload.connection_id, "Connection")
    wish = _clean_body(payload.text) or DEFAULT_WISH
    started = await agent_runs.start_agent_run(
        task_id, SeatStartIn(connection_id=seat, body=wish, agent=payload.agent), response, user,
    )
    return {"start": started.get("start"), "run": started["run"],
            "created": started["created"]}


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
