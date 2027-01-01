"""The start order of Metorite Forge (FORGE-3, task 5956, and FORGE-3b, task 6022).

Spec: ``project-docs/specs/metorite_forge.md`` §4.3 "The states of a start
order", §4.4 "The fields", §4.5 "Start one time only", §5 "The four checks"
and §14.2 FORGE-3.

    POST /projects/tasks/{task_id}/starts   a member orders a start at one seat
    GET  /projects/tasks/{task_id}/starts   the start orders of one task

This module is the ONE writer of ``pm_agent_run_starts`` (migration
``705_pm_agent_run_starts.sql``, FORCE RLS). It writes the order in the
state ``waiting``. The call of the Foreman (FORGE-4a, ``routes/foreman_sync.py``)
takes it and reports its job, through :func:`sync_orders` at the end.

**One door (FORGE-3b).** The member start ``POST /tasks/{id}/agent-runs``
(``agent_runs.start_agent_run``) is the one start path. When ``FORGE_ORGS``
holds the org and a person names a seat, that path calls the hooks of this
module. A seat is a connection with a machine record (``forge_checks.is_seat``).

1. :func:`forge_start` reads no row. It is true for a person who names a
   connection while the flag holds the org.
2. :func:`check_start` runs after the project check. A connection with no
   machine record (an editor sign-in, §11.4 ``when_open``) keeps the path of
   before, and the start writes no order. FORGE-4a: so does a machine that
   never reported a Foreman. For a seat: the archived project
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
the 403 of the person check there. A machine with no Foreman gets 409
``no_foreman``. Neither one makes a run with no order.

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
  its run is no longer open. No sweeper writes it. An answer (FORGE-6a)
  stores it on such a ``waiting`` order of its own run. The order never keeps the
  task: only its run does, by the one open run of each task.
* Each route takes its session from ``_tenant_session()``, so the tenant and
  the member are those of the session, never of the request (R5).

**The claim with an order (FORGE-5, task 5958).** ``claim_task`` calls
:func:`claim_with_order`, which reads an order and never writes it. The
``needs_agent`` list of ``list_my_agent_runs`` adds :func:`one_starter_clause`.
Fence: ``tests/unit/test_forge_claim_r8.py``.

**The claim of a fix (FORGE-12, task 5965, §9 rule B4).** While
``FORGE_FIX_ORGS`` holds the org, :func:`check_fix_claim` refuses an agent
claim of a task with an open fix order, unless the connection is a box
connection that reaches the one project of the task. The code is 403
``fix_needs_pinned_connection``. No module of the Forge calls the merge of
GitHub (rule B8). Fences: ``tests/unit/test_forge_fix_r8.py`` (B4) and
``tests/unit/test_forge_nomerge_fence.py`` (B8).

**The order of an answer (FORGE-6a, task 5959).** ``agent_runs._write_activity``
calls :func:`after_member_prompt` after a new prompt of a person. An answer
of the run's member makes one order of kind ``answer`` at the seat of the
newest order, and a withdraw cancels one that did not start.
Fence: ``tests/unit/test_forge_answer_start_r8.py``.

**An answer starts a new run (FORGE-6b, task 5959, §4.9).** When the newest
order of the run is stored ``ended``, :func:`start_answer_run` makes a NEW
run in the transaction of the answer. The old run goes to ``abandoned``, and
no answer order goes on it. The report ``ended`` of the Foreman does the same
when the live answer of the member is unread (:func:`_answer_after_end`).
Each path locks the run first, then the order. Fences:
``tests/unit/test_forge_answer_start_r8.py`` and, for the kind ``fix``,
``tests/unit/test_forge_fix_r8.py``.

**The recover step (FORGE-10a, task 5963, §14.2).** After a restart of a
machine, the Foreman reports a dead job as ``ended`` with the result ``lost``.

    GET  /projects/agent-seats/{connection_id}/lost-jobs   the jobs to start again
    POST /projects/agent-seats/{connection_id}/lost-jobs   one press starts them

FORGE-10b: the press names the runs that the person saw, and it starts no other
one. A job with no sign of life for :data:`RECOVER_MAX_AGE_DAYS` days is too old.

The press makes each new run through :func:`start_answer_run` too, with the
seat, the CLI and the kind of the old order and the reason ``restarted``.
Fence: ``tests/unit/test_forge_recover_r8.py``.

**One press gets the job of a silent machine out (FORGE-4c-1, task 6139,
§14.2).** A person answered, and the machine of the agent is silent, so no
agent reads the answer.

    GET  /projects/agent-seats/silent-jobs              the silent jobs of the caller
    POST /projects/agent-runs/{run_id}/restart-silent   one press starts one again

:func:`declare_order_lost` is the ONE place where Metorite stores ``lost`` by
itself, and only this press calls it. Then :func:`start_answer_run` makes the
new run in the same transaction. No code acts on silence with no press.
Fences: ``tests/unit/test_forge_silent_r8.py`` and
``tests/unit/test_forge_silent_writer.py``.

**Ready places only (FORGE-READY, task 7330, §21).** While
``FORGE_READY_ORGS`` holds the org, :func:`check_ready` tests the machine right
before the insert of a new run, :func:`_silent_target` tests another machine,
and :func:`_take_orders` tests the report of the sync. The ONE rule is
``gateway/agent_place_ready.py``. Fence: ``tests/unit/test_forge_ready_r8.py``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from acb_auth import UserContext, agent_oauth, agent_tokens, get_current_user
from acb_auth.agent_oauth import ACTOR_VIA_PATTERN
from acb_common import get_logger
from acb_common.brand import branded
from acb_common.db import current_tenant
from fastapi import Depends, HTTPException, Response
from gateway import agent_places
from gateway.agent_place_ready import Machine, Target, pick_agent, place_ready, setup_step, words
from gateway.routes.projects import agent_runs
from gateway.routes.projects.agent_runs import (
    _HOLDER_SQL,
    MAX_BODY,
    NOT_OWN_CONNECTION,
    StartIn,
    _clean_body,
    _free,
    _lock_run,
    _member,
    _parse_uuid,
    _refusal,
    _take_over,
    require_agent_runs,
)
from gateway.routes.projects.core import (
    _tenant_session,
    assert_task_project_open,
    load_visible_project,
    load_visible_task,
    project_is_archived,
    resolve_visibility,
    resolve_visibility_for,
    router,
)
from gateway.routes.projects.filters import (
    AGENT_RUN_OPEN_STATUSES,
    BOUND_ORG_SQL,
    task_closed_sql,
)
from gateway.routes.projects.forge_checks import (
    CLI_KEY_PATTERN,
    FIX_NEEDS_PINNED_CONNECTION,
    FIX_NEEDS_PINNED_CONNECTION_TEXT,
    NOT_YOUR_MACHINE,
    NOT_YOUR_MACHINE_TEXT,
    check_person,
    check_project,
    fix_connection_ok,
    forge_allowed,
    forge_fix_allowed,
    forge_ready_allowed,
    is_seat,
    member_sees_project,
)
from gateway.routes.projects.tasks import CLAIM_START_ORDER_REFUSED, CLAIM_START_ORDER_STOPPED
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

_log = get_logger("gateway.projects.agent_run_starts")

#: The standard wish of a start with no text (§14.2 FORGE-3).
DEFAULT_WISH = "Work on this task"
#: The age of an order that has not run, after which a read says ``cancelled``.
ORDER_TTL_HOURS = 24
#: The states of the table (migration 705). Two writes store ``cancelled``,
#: and both are of FORGE-6a: :data:`_STALE_WAITING_SQL` and
#: :data:`_CANCEL_ANSWER_SQL`. Each changes only a ``waiting`` order.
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
#: FORGE-4a. The 409 of ``POST /starts`` at an own machine with no Foreman.
NO_FOREMAN = "no_foreman"
NO_FOREMAN_TEXT = "No Foreman runs on this machine yet."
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

#: FORGE-5 (§4.6). The derived states of an order whose run a claim may take.
CLAIM_STATES: tuple[str, ...] = ("taken", "running")
#: FORGE-5 (§4.9). The derived states of an order that a Foreman holds. Such
#: an order hides its run from the ``needs_agent`` list, so the answer
#: watcher of task 1731 never starts it too. A ``waiting`` order is NOT here:
#: no Foreman may exist to take it, and the watcher must still see the run.
HIDE_STATES: tuple[str, ...] = ("taken", "running", "stopping")

#: FORGE-5. The clause of ``list_my_agent_runs`` over the run ``r``: no order
#: of the run is in a state of :data:`HIDE_STATES`. It reads the derived
#: state (:data:`_STATE_SQL`), so a stale order hides nothing.
ONE_STARTER_SQL = (
    "NOT EXISTS (SELECT 1 FROM pm_agent_run_starts s WHERE s.run_id = r.id"
    f" AND ({_STATE_SQL}) IN ({', '.join(repr(x) for x in HIDE_STATES)}))"
)

_COLUMNS_SQL = (
    "s.id, s.run_id, s.task_id, s.member_email, s.ordered_by, s.seat_connection_id,"
    " s.agent, s.folder, s.kind, s.reason, s.result, s.commit_sha, s.moved_from,"
    " s.made_at, s.taken_at, s.running_at, s.ended_at,"
    f" {_STATE_SQL} AS state"
)

_INSERT_SQL = (
    "INSERT INTO pm_agent_run_starts AS s"
    " (run_id, task_id, member_email, ordered_by, seat_connection_id, agent, kind, state,"
    "  reason, agent_picked)"
    " VALUES (CAST(:rid AS uuid), CAST(:tid AS uuid), :me, :by, CAST(:seat AS uuid),"
    "         :agent, :kind, 'waiting', CAST(:reason AS text), :picked)"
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
                      on: bool, ready: bool = False) -> bool:
    """True when the start writes an order. It runs after the project check
    (``load_visible_task``) and before any write.

    False with no further read when *on* (:func:`forge_start`) is false, and
    for a connection with no machine record, unless *payload* is a
    :class:`SeatStartIn`. Then a CLI key is 422, as the body model refused it
    before FORGE-3b. For a seat, in this order:

    1. The archived project: 409 (``core.assert_task_project_open``).
    2. The person check: 403 ``not_your_machine`` (``forge_checks.check_person``).
    3. FORGE-4a, for a :class:`SeatStartIn` only: 409 :data:`NO_FOREMAN` when
       the machine never reported a Foreman. Nothing there takes an order.

    The stale own run is :func:`free_stale_own_run`, after the replay read.

    FORGE-READY (§21.7). With *ready*, a connection with no machine record that
    comes to ``/starts`` or with a CLI key gets the refusal of the rule here
    (:func:`check_ready`), and not the 403 or the 422. The caller proved that
    the connection is a live one of the member.
    """
    seat = _parse_uuid(str(payload.connection_id), "Connection") if on else None
    if (ready and seat is not None and (isinstance(payload, SeatStartIn) or payload.agent)
            and not await is_seat(db, seat)):
        await check_ready(db, task, me=_member(user), seat=seat, wanted=payload.agent, on=True)
    if seat is None or not (isinstance(payload, SeatStartIn) or await is_seat(db, seat)):
        if payload.agent is not None:
            raise HTTPException(status_code=422, detail=CLI_KEY_REFUSED)
        return False
    await assert_task_project_open(db, task)
    await check_person(db, _member(user), seat)
    if isinstance(payload, SeatStartIn) and not await is_seat(db, seat):
        raise _refusal(409, NO_FOREMAN, NO_FOREMAN_TEXT)
    return True


# ── The rule of a ready place (FORGE-READY, §21) ────────────────────────────


async def ready_target(user: UserContext, task_ids: Sequence[str],
                       project_id: str | None) -> Target:
    """FORGE-READY (§21.6). The projects of the tasks, or the one project, that
    the list asks for. 404 for a task that the caller cannot see, by the
    project check of §5, and for a project that the caller cannot open."""
    if not task_ids and project_id is None:
        return Target()
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        found = [str((await check_project(db, vis, _parse_uuid(t, "Task"))).project_id)
                 for t in dict.fromkeys(task_ids)]
        if project_id is not None:
            found.append(_parse_uuid(project_id, "Project"))
            await load_visible_project(db, vis, found[-1])
        projects = tuple(dict.fromkeys(found))
        archived = [p for p in projects if await project_is_archived(db, p)]
    return Target(projects=projects, archived=bool(archived))


def seat_uses(seen: Mapping[str, Any],
              agents: Mapping[str, frozenset[str]], *,
              ready: bool = False) -> dict[str, agent_places.SeatUse]:
    """What ``agent_places.make_places`` reads of each own machine with a
    Foreman. *seen* is of ``box_health.own_seats``, and *agents* is of
    :func:`seat_agents`. ``agent_left`` is the word of :func:`pick_agent`, the
    rule that gives a start order its CLI. A report with no list of CLIs says
    nothing, so nothing is left. With *ready* (``FORGE_READY_ORGS``, task 7041),
    it is the word of :func:`setup_step`, which counts only a CLI that can take a
    task."""
    def left(clis: Sequence[Mapping[str, Any]] | None) -> str | None:
        if clis is None:
            return None
        return setup_step(clis) if ready else pick_agent(None, clis)[1] or None

    return {cid: agent_places.SeatUse(
                s.seen, agents.get(cid, frozenset()), s.projects,
                left(s.agents),
                silent=s.silent, clis=s.agents)
            for cid, s in seen.items()}


async def _place_left(db: Any, me: str, seat: str, target: Target) -> dict[str, Any] | None:
    """FORGE-READY (§21.2). Why no agent can start at the own connection *seat*
    now: ``code``, ``text`` and ``step``, or ``None`` when one can. It reads the
    machines in *db*, and it asks the function of the list for the answer. So
    a token that stands for a gone Foreman reads the same in both."""
    from gateway.routes.box_health import seat_facts

    now = datetime.now(UTC)
    rows = await agent_tokens.list_connections_in(db, str(current_tenant()), member_email=me)
    boxes = [r for r in rows if r.credential == agent_oauth.BOX_CREDENTIAL]
    facts = await seat_facts(
        db, me, [r.id for r in boxes if agent_oauth.BOX_RUNNER in r.scopes])
    others = [r.id for r in boxes if r.id not in facts]
    # The pairs matter only to a token that is no seat itself.
    agents = await _seat_agents(db, me, list(facts), others, now - agent_places.RUN_WINDOW) \
        if facts and seat in others else {}
    place = agent_places.make_places(
        rows, {}, now, ready=target,
        seats=seat_uses({cid: f.own for cid, f in facts.items()}, agents, ready=True)).get(seat)
    if place is None:
        raise HTTPException(status_code=422, detail=NOT_OWN_CONNECTION)
    return place.get("left")


def _not_ready(left: Mapping[str, Any]) -> HTTPException:
    """The 409 of a place that is not ready: the code, the sentence, the step."""
    refusal = _refusal(409, left["code"], left["text"])
    refusal.detail["step"] = left["step"]  # type: ignore[index]
    return refusal


async def check_ready(db: Any, task: Any, *, me: str, seat: str, wanted: str | None,
                      on: bool) -> None:
    """FORGE-READY (§21.7). 409 when no agent can start at the own connection
    *seat* for *task* now. ``agent_runs.start_agent_run`` calls it right before
    the insert of a new run. An archived project keeps its 409 of before."""
    if not on:
        return
    await assert_task_project_open(db, task)
    left = await _place_left(db, me, seat, Target((str(task.project_id),), wanted))
    if left is not None:
        raise _not_ready(left)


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
                      seat: str, agent: str | None,
                      kind: str = "work", reason: str | None = None,
                      picked: bool = False) -> dict[str, Any] | None:
    """Write the order of a new run in *db*, the transaction of the run. An
    error rolls back both. ``None`` and no write when *on* is false. *kind*
    is a word of §4.4. A member start writes ``work``. *reason* is a closed
    word: only the recover step writes one here (:data:`RESTARTED`). *picked* says
    that no person named *agent*."""
    if not on:
        return None
    row = (await db.execute(text(_INSERT_SQL), {
        "rid": run_id, "tid": task_id, "me": me, "by": ORDERED_BY_MEMBER,
        "seat": seat, "agent": agent, "kind": kind, "reason": reason,
        "picked": picked,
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


# ── The claim with a start order (FORGE-5) ──────────────────────────────────

#: The fixed text of the 409. The edge shows its own text
#: (``agent_edge.tools.CLAIM_TEXTS``), never this one.
START_ORDER_REFUSED_TEXT = (
    "This start order does not give this session the run. It is not yours,"
    " not of this task, or it does not run now.")
#: Task 7348. The words of ``start_order_stopped``.
START_ORDER_STOPPED_TEXT = (
    "The run of this start order was ended, or another agent took it over."
    " Stop the work on this task.")

#: The run of one order. A plain read, before the lock of the run.
_ORDER_RUN_SQL = "SELECT s.run_id FROM pm_agent_run_starts s WHERE s.id = CAST(:oid AS uuid)"

#: The order again, after the lock of its run, with its derived state. FOR
#: SHARE: the claim only reads the order, and a write of the order waits.
_CLAIM_ORDER_SQL = (
    "SELECT s.run_id, s.task_id, s.member_email, s.seat_connection_id, s.result,"
    f" {_STATE_SQL} AS state"
    " FROM pm_agent_run_starts s WHERE s.id = CAST(:oid AS uuid) FOR SHARE OF s"
)

#: FORGE-12 (§9 rule B4). The derived states of a fix order that binds the
#: claim of its task: the states of an order that has not ended.
FIX_OPEN_STATES: tuple[str, ...] = ("waiting", "taken", "running", "stopping")

#: FORGE-12. The project of the task when the task has an open fix order.
#: It reads the derived state, so an order that the read derives as
#: ``cancelled`` binds nothing.
_OPEN_FIX_SQL = (
    "SELECT t.project_id FROM pm_agent_run_starts s"
    " JOIN pm_tasks t ON t.id = s.task_id"
    " WHERE s.task_id = CAST(:tid AS uuid) AND s.kind = 'fix'"
    f" AND ({_STATE_SQL}) IN ({', '.join(repr(x) for x in FIX_OPEN_STATES)})"
    " LIMIT 1"
)

#: FORGE-12. The fields of the caller's connection row that rule B4 reads.
_FIX_CONNECTION_SQL = (
    "SELECT credential, scopes, pinned_projects, include_personal, left_out_projects"
    " FROM agent_connection WHERE id = CAST(:cid AS uuid)"
)

#: FORGE-12. The child projects of one project. A pin reaches each child
#: (``core._AGENT_REACH_SQL``), so rule B4 reads them. A child that the
#: connection leaves out takes its whole subtree out of the reach.
_CHILD_PROJECTS_SQL = (
    "SELECT c.id FROM pm_projects c WHERE c.parent_project_id = CAST(:pid AS uuid)"
)


#: FORGE-8c (§11.4). Each box connection that claimed an order of each seat,
#: for the one row of a machine. A machine can hold more than one agent token,
#: such as an old one that nobody revoked.
#: ⚠️ FORGE-8e (task 6999): it never reads ``r.connection_id``. Each agent
#: write moves that column (``agent_runs._move_run``), so one write from
#: another machine of the member hid that machine for 30 days. The claim sets
#: the stamp ``client_via`` (``agent_runs.take_seat_run``), and no later write
#: moves it. The last 8 characters of a box stamp are the start of the
#: connection id (``agent_oauth._box_stamp``), so a new box name keeps the pair.
#: ``pm_agent_runs_member`` (organization, member, created_at) serves it.
_SEAT_AGENTS_SQL = (
    "SELECT DISTINCT CAST(s.seat_connection_id AS text) AS seat,"
    "       CAST(b.id AS text) AS agent"
    "  FROM pm_agent_runs r JOIN pm_agent_run_starts s ON s.run_id = r.id"
    "  JOIN unnest(CAST(:boxes AS uuid[])) AS b(id)"
    "    ON right(r.client_via, 8) = left(CAST(b.id AS text), 8)"
    f" WHERE r.organization_id = {BOUND_ORG_SQL}"
    "   AND r.member_email = :me AND s.member_email = :me"
    "   AND r.created_at >= :since AND r.task_id IS NOT NULL"
    "   AND s.seat_connection_id = ANY(CAST(:seats AS uuid[]))"
    "   AND starts_with(r.client_via, :box_stamp)"
)


async def seat_agents(
    me: str, seats: list[str], boxes: list[str], since: Any,
) -> dict[str, frozenset[str]]:
    """FORGE-8c. For each of *seats*, those of *boxes* that claimed an order
    of it on a run made since *since*. *me* is the member of the session.
    Display data only: it hides a second row, and it opens nothing."""
    async with _tenant_session() as db:
        return await _seat_agents(db, me, seats, boxes, since)


async def _seat_agents(
    db: Any, me: str, seats: list[str], boxes: list[str], since: Any,
) -> dict[str, frozenset[str]]:
    """The read of :func:`seat_agents`, in the session *db*."""
    rows = (await db.execute(text(_SEAT_AGENTS_SQL), {
        "me": me.strip().lower(), "seats": seats, "boxes": boxes,
        "since": since, "box_stamp": agent_oauth.BOX_STAMP_PREFIX})).fetchall()
    found: dict[str, set[str]] = {}
    for row in rows:
        found.setdefault(row.seat, set()).add(row.agent)
    return {seat: frozenset(agents) for seat, agents in found.items()}


def one_starter_clause(user: UserContext) -> str | None:
    """FORGE-5 (§4.9). :data:`ONE_STARTER_SQL` while ``FORGE_ORGS`` holds the
    org of the session, else ``None``, and the list is as before."""
    if not forge_allowed(getattr(user, "organization_id", None)):
        return None
    return ONE_STARTER_SQL


def _order_refused() -> HTTPException:
    return HTTPException(status_code=409, detail={
        "error": CLAIM_START_ORDER_REFUSED, "message": START_ORDER_REFUSED_TEXT})


def _must_stop(run: Any, user: UserContext) -> bool:
    """Tasks 7348 and 7404. The next sync stops the job of *run*
    (:data:`STOP_RUN_STATUSES`). A ``stopping`` run of the caller's own
    session is left to the gate: that agent reads it, and finishes it. "Own"
    is the rule of ``agent_runs._OPEN_RUN_SQL``: a run with no key counts."""
    own = (run.session_key in (None, agent_runs._agent_session(user))
           and str(run.connection_id or "") == agent_runs._agent_connection(user))
    return run.status in STOP_RUN_STATUSES and not (run.status == "stopping" and own)


def _released_and_ended(run: Any, order: Any) -> bool:
    """Task 7348. The agent gave its task back, and its job finished. No sync
    stops such a job, and its session can stay open (FORGE-7c). When a person
    goes on in it, the agent may claim again with no order. ``done`` is the one
    result that proves it. The agent of a ``lost`` job can still live. The session of a
    ``stopped`` or ``failed`` job can still work after a failed close, and the
    Foreman tries that close again. Each other result, and none, reads stop."""
    return bool(run.status == "released" and order.state == ORDER_ENDED
                and order.result == "done")


async def claim_with_order(db: Any, user: UserContext, task_id: str,
                           order_id: str | None) -> None:
    """FORGE-5 (§4.6). The part of ``claim_task`` that reads ``start_order``.

    It does nothing for a person. Steps 1 to 4 run only with an order, with
    the runs flag on, and while ``FORGE_ORGS`` holds the org. They run in the
    tenant session of the claim (FORCE RLS), before the claim locks the task
    row:

    1. It reads the run of the order, and locks that run.
    2. It reads the order again with its derived state (:data:`_STATE_SQL`).
    3. 409 ``start_order_refused`` unless the order is of the session member
       (``_member``, never a body value) and of *task_id*. An unknown order,
       and an order of another organization, are the same 409. Then 409
       ``start_order_stopped`` when the job of the run must stop
       (:func:`_must_stop`, tasks 7348 and 7404). A new run would lose its
       agent at the next sync. :func:`_released_and_ended` names the one
       exception. Then 409 ``start_order_refused`` unless the derived state
       is in :data:`CLAIM_STATES`.
    4. ``agent_runs.take_seat_run``: a run that still holds the stamp of its
       seat takes the caller's connection and session. So does a run of
       the same connection whose lease ended (task 7404). Any other run is
       left to the gate of the claim.

    It never writes the order. ``write_order`` writes it, and the Foreman
    writes ``running`` (§4.3).

    5. FORGE-12 (§9 rule B4). :func:`check_fix_claim` runs last, with or
       without *order_id*. So a claim with no order cannot skip it. With
       ``FORGE_FIX_ORGS`` off, nothing changes."""
    if getattr(user, "agent", None) is None:
        return
    org = getattr(user, "organization_id", None)
    if order_id is not None and agent_runs.agent_runs_enabled() and forge_allowed(org):
        oid = _parse_uuid(order_id, "Start order")
        found = (await db.execute(text(_ORDER_RUN_SQL), {"oid": oid})).fetchone()
        if found is None:
            raise _order_refused()
        run = await _lock_run(db, str(found.run_id))
        order = (await db.execute(text(_CLAIM_ORDER_SQL), {"oid": oid})).fetchone()
        if (order is None or str(order.run_id) != str(found.run_id)
                or order.member_email != _member(user) or str(order.task_id) != task_id):
            raise _order_refused()
        # Before the state: a Cancel makes the state `cancelled` or `stopping`.
        if _must_stop(run, user) and not _released_and_ended(run, order):
            raise HTTPException(status_code=409, detail={
                "error": CLAIM_START_ORDER_STOPPED, "message": START_ORDER_STOPPED_TEXT})
        if order.state not in CLAIM_STATES:
            raise _order_refused()
        if order.seat_connection_id is not None:
            await agent_runs.take_seat_run(db, user, run,
                                           seat=str(order.seat_connection_id))
    await check_fix_claim(db, task_id, connection=agent_runs._agent_connection(user),
                          organization_id=org)


async def check_fix_claim(db: Any, task_id: str, *, connection: str | None,
                          organization_id: str | None) -> None:
    """FORGE-12 (§9 rule B4). 403 ``fix_needs_pinned_connection`` when *task_id*
    has an open fix order and the AGENT *connection* is not
    :func:`forge_checks.fix_connection_ok` for the project of the task.

    It does nothing for a person (*connection* is ``None``), and while
    ``FORGE_FIX_ORGS`` does not hold *organization_id*. Each door that gives
    an agent a run calls it, so no door skips rule B4:

    * ``claim_with_order``, with or without a start order;
    * ``agent_runs._gate_task``, the one gate of each agent start, each
      adoption of an own run and each takeover after the lease ended;
    * ``agent_runs.check_fix_run``, the one call for each agent write route
      on a locked run: the activity, the plan, the outside decision, the
      dispatch, the finish, the release, and the sub-agent and job reports.

    An open order is one whose derived state (:data:`_STATE_SQL`) is in
    :data:`FIX_OPEN_STATES`. *connection* comes from
    ``UserContext.agent.connection_id``, which branch 0 read from the signed
    request, never from a body (R5). The reads run in the tenant session of
    the caller (FORCE RLS), before any write of the door, so a refusal rolls
    back and writes nothing."""
    if connection is None or not forge_fix_allowed(organization_id):
        return
    fix = (await db.execute(text(_OPEN_FIX_SQL), {"tid": task_id})).fetchone()
    if fix is None:
        return
    row = (await db.execute(text(_FIX_CONNECTION_SQL), {"cid": connection})).fetchone()
    children = [str(r.id) for r in (await db.execute(
        text(_CHILD_PROJECTS_SQL), {"pid": str(fix.project_id)})).fetchall()]
    if not fix_connection_ok(row, str(fix.project_id), children):
        _log.info("agent_run_starts.fix_claim_refused", task_id=task_id)
        raise HTTPException(status_code=403, detail={
            "error": FIX_NEEDS_PINNED_CONNECTION,
            "message": FIX_NEEDS_PINNED_CONNECTION_TEXT})


def with_start(result: dict[str, Any], order: dict[str, Any] | None, *,
               on: bool) -> dict[str, Any]:
    """*result* of the member start, with the key ``start`` when *on*. With
    the flag off, the answer has no new key."""
    if on:
        result["start"] = order
    return result


# ── The order of an answer (FORGE-6a, task 5959) ────────────────────────────

#: ``kind`` of the order that a person's answer makes (§4.9).
KIND_ANSWER = "answer"

_OPEN_STATES_SQL = ", ".join(f"'{s}'" for s in OPEN_STATES)

#: The newest order of one run: its seat, its CLI, its STORED state and its
#: kind. An answer order takes the seat and the CLI from here, never from a
#: request body. FORGE-6b reads the state and the kind.
_LAST_ORDER_SQL = (
    "SELECT s.seat_connection_id, s.agent, s.state, s.kind, s.agent_picked"
    " FROM pm_agent_run_starts s"
    " WHERE s.run_id = CAST(:rid AS uuid)"
    " ORDER BY s.made_at DESC, s.id LIMIT 1"
)

#: One order of kind ``answer``. The conflict target names the predicate of
#: the unique index ``pm_agent_run_starts_one_open_per_run`` (migration 705).
#: That index reads the STORED state. So a run that still has an open order
#: gets no second one, and the answer gets no 500.
_ANSWER_INSERT_SQL = (
    "INSERT INTO pm_agent_run_starts AS s"
    " (run_id, task_id, member_email, ordered_by, seat_connection_id, agent, kind, state,"
    "  agent_picked)"
    " VALUES (CAST(:rid AS uuid), CAST(:tid AS uuid), :me, :by, CAST(:seat AS uuid),"
    "         :agent, :kind, 'waiting', :picked)"
    f" ON CONFLICT (run_id) WHERE state IN ({_OPEN_STATES_SQL}) DO NOTHING"
    " RETURNING s.id"
)

#: A ``waiting`` order of the run that a read shows as ``cancelled``
#: (:data:`_STATE_SQL`: too old, or its run is closed) gets the stored
#: ``cancelled``. The unique index reads the STORED state, so else a stale
#: order blocks each later answer order. It never touches ``taken``,
#: ``running`` or ``stopping``, at any age (§4.10).
_STALE_WAITING_SQL = (
    "UPDATE pm_agent_run_starts AS s SET state = 'cancelled', ended_at = clock_timestamp()"
    " WHERE s.run_id = CAST(:rid AS uuid) AND s.state = 'waiting'"
    f" AND ({_STATE_SQL}) = 'cancelled'"
)

#: The writer of one answer of the run, and its age. A withdraw reads it.
_ANSWER_WRITER_SQL = (
    "SELECT a.actor, a.actor_via, a.created_at,"
    " EXTRACT(EPOCH FROM now() - a.created_at) AS age_s FROM pm_agent_run_activities a"
    " WHERE a.id = CAST(:aid AS uuid) AND a.run_id = CAST(:rid AS uuid)"
)

#: A withdraw cancels the answer order that has not started. A ``taken``,
#: ``running`` or ``stopping`` order stays as it is.
_CANCEL_ANSWER_SQL = (
    "UPDATE pm_agent_run_starts SET state = 'cancelled', ended_at = clock_timestamp()"
    " WHERE run_id = CAST(:rid AS uuid) AND kind = :kind AND state = 'waiting'"
    " RETURNING id"
)


def _runs_member(run: Any, who: str | None) -> bool:
    """True when *who* is the member of *run*. The vet of CIV-14f."""
    return bool(who) and str(who).strip().lower() == str(run.member_email or "").strip().lower()


async def after_member_prompt(db: Any, run: Any, user: UserContext, *,
                              answered: bool, withdraws: str | None) -> None:
    """FORGE-6a (§4.9). ``agent_runs._write_activity`` calls it after it
    wrote a NEW prompt of a person, in the same transaction, on the LOCKED
    run. A replay of a key returns before this point, so it writes nothing.

    It does nothing for an agent, for a run of no task, and while
    ``FORGE_ORGS`` does not hold the org of the run. Else:

    * *withdraws* names the answer that a person took back. When the run's
      member wrote that answer, the answer order of the run that is still
      ``waiting`` becomes ``cancelled``. A started order stays.
    * *answered* is true for a prompt that answers a question. When the
      run's member wrote it and the newest order of the run names a seat:

      - FORGE-6b. The STORED state of that order is ``ended``: the answer
        starts a NEW run (:func:`start_answer_run`). No order goes on this
        run, also when the new run is not made.
      - Else (FORGE-6a), one order of kind ``answer`` goes to the same seat
        and CLI. First, a ``waiting`` order that a read shows as
        ``cancelled`` gets the stored ``cancelled``. An open order of the
        run (by the stored state) makes the insert do nothing. A newest
        order that is ``refused`` or ``cancelled`` started no process, so
        its order goes on this run.

    A replace is a withdraw and a new answer, so it cancels and then writes.
    The member, the seat and the org come from the session and the rows,
    never from a request (R5). A skip writes a log line with no text."""
    if getattr(user, "agent", None) is not None or getattr(run, "task_id", None) is None:
        return
    if not forge_allowed(getattr(run, "organization_id", None)):
        return
    rid = str(run.id)
    if withdraws is not None:
        writer = (await db.execute(text(_ANSWER_WRITER_SQL),
                                   {"aid": withdraws, "rid": rid})).fetchone()
        if writer is None or writer.actor_via is not None or not _runs_member(run, writer.actor):
            return
        gone = (await db.execute(text(_CANCEL_ANSWER_SQL),
                                 {"rid": rid, "kind": KIND_ANSWER})).fetchall()
        if gone:
            _log.info("forge.answer_order_cancelled", run_id=rid, orders=len(gone))
        return
    if not answered:
        return
    if not _runs_member(run, _member(user)):
        _log.info("forge.answer_order_skipped", run_id=rid, reason="not_the_runs_member")
        return
    last = (await db.execute(text(_LAST_ORDER_SQL), {"rid": rid})).fetchone()
    if last is None or last.seat_connection_id is None:
        return
    if last.state == ORDER_ENDED:
        # FORGE-6b: an answer order never goes on the old run.
        await start_answer_run(db, rid, member=_member(user))
        return
    # P2-1: a stale `waiting` order must not block the new order.
    await db.execute(text(_STALE_WAITING_SQL), {"rid": rid})
    made =(await db.execute(text(_ANSWER_INSERT_SQL), {
        "rid": rid, "tid": str(run.task_id), "me": _member(user),
        "by": ORDERED_BY_MEMBER, "seat": str(last.seat_connection_id),
        "agent": last.agent, "kind": KIND_ANSWER, "picked": last.agent_picked,
    })).fetchone()
    if made is None:
        _log.info("forge.answer_order_skipped", run_id=rid, reason="open_order")


#: Task 7432. No agent is left to read a Stop, by the newest order of the run:
#:
#: * The order is over, and no agent acted on the run after it. An act after it
#:   is of another session, which can still finish the run.
#: * No Foreman ever took the order, and no session ever held or worked on the
#:   run. After the Stop, no Foreman takes it (:data:`_TAKEABLE_SQL`).
_JOB_OVER_SQL = (
    "SELECT (s.state IN ('ended', 'refused')"
    "   AND (r.last_agent_activity_at IS NULL OR r.last_agent_activity_at <= s.ended_at))"
    "  OR (s.state IN ('waiting', 'cancelled') AND s.taken_by_instance IS NULL"
    "   AND r.last_agent_activity_at IS NULL AND r.session_key IS NULL)"
    "  FROM pm_agent_run_starts s JOIN pm_agent_runs r ON r.id = s.run_id"
    " WHERE s.run_id = CAST(:rid AS uuid) AND r.task_id IS NOT NULL"
    " ORDER BY s.made_at DESC, s.id LIMIT 1"
)


async def after_stop(db: Any, run: Any) -> None:
    """Task 7432 (§4.7). A person pressed Stop on the LOCKED *run*, in this
    transaction. When no agent is left (:data:`_JOB_OVER_SQL`), no report
    follows, so the run closes here. It reads no flag, as the ``ended`` report
    reads none. A run with no order, or with a live one, stays ``stopping``."""
    rid = str(run.id)
    if (await db.execute(text(_JOB_OVER_SQL), {"rid": rid})).scalar():
        await agent_runs.close_stopped_run(db, rid)


# ── An answer starts a new run (FORGE-6b, task 5959) ────────────────────────

#: The stored state of an order whose process ended (§4.3).
ORDER_ENDED = "ended"
#: ``kind`` of an order of a fix (§9). An answer on a fix run makes a fix
#: order again, so rule B4 of FORGE-12 binds the new run too (§14.2 FORGE-6b
#: item 4).
KIND_FIX = "fix"
#: The marker of CIV-14g. The server prompt of a new run holds this text and
#: the id of the OLD run, and no other text (§4.9 item 5).
HANDOFF_MARKER = "ANSWER WATCHER HAND-OFF for run"
#: The fixed system line on the old run (§14.2 FORGE-6b item 6).
ANSWER_MOVED_TEXT = branded("The answer went to a new run. Metorite closed this run.")

#: FORGE-6b, "nobody read the answer" with no flag: an activity of an agent
#: (``actor_via`` set) on the run after the answer :aid. The rule of
#: ``filters.answer_changeable_sql`` without its status and stamp arms.
_AGENT_AFTER_SQL = (
    "SELECT EXISTS (SELECT 1 FROM pm_agent_run_activities x"
    " WHERE x.run_id = CAST(:rid AS uuid) AND x.actor_via IS NOT NULL"
    "   AND x.seq > (SELECT a.seq FROM pm_agent_run_activities a"
    "                 WHERE a.id = CAST(:aid AS uuid) AND a.run_id = CAST(:rid AS uuid)))"
)

#: The server prompt of the new run (§4.9 item 5). A prompt of the run's
#: member with no client, so each read treats it as the prompt of the person.
#: ``content.system`` is a record only. No other code writes a ``prompt``
#: row with ``content.system``. Fence: ``test_forge_answer_start_r8.py``.
_SERVER_PROMPT_SQL = (
    "INSERT INTO pm_agent_run_activities"
    " (run_id, task_id, type, content, ephemeral, signal, actor, actor_via)"
    " VALUES (CAST(:rid AS uuid), CAST(:tid AS uuid), 'prompt', CAST(:content AS jsonb),"
    "         false, 'continue', :actor, NULL)"
)


def _answer_run_blocked(run: Any, member: str) -> str | None:
    """The ONE vet of a new run of an answer, for both callers of
    :func:`start_answer_run`. ``None`` when the answer may start a run, else
    a closed word for the log line:

    * ``flag_off``: ``FORGE_ORGS`` does not hold the org of the RUN.
    * ``run_not_open``: the run is not ``created``, ``in_progress`` or
      ``awaiting`` (:data:`ANSWER_RUN_STATUSES`). A run in ``stopping`` is
      out: a person said Stop, so no new agent may start.
    * ``not_the_runs_member``: *member* is not the member of the run (the
      vet of CIV-14f)."""
    if run is None or not forge_allowed(getattr(run, "organization_id", None)):
        return "flag_off"
    if run.status not in ANSWER_RUN_STATUSES:
        return "run_not_open"
    if not _runs_member(run, member):
        return "not_the_runs_member"
    return None


class _NoNewRun(Exception):
    """Rolls the savepoint of :func:`start_answer_run` back."""


@dataclass(frozen=True)
class _Target:
    """FORGE-4c. Where a press sends the new run of a silent job: the *seat*,
    the CLI (``None``: the machine picks one), and the fixed system *line* on
    the old run. The caller checked the seat."""

    seat: str
    agent: str | None
    line: str


async def start_answer_run(db: Any, run_id: str, *, member: str,
                           lost_at: str | None = None,
                           to: _Target | None = None) -> str | None:
    """FORGE-6b (§4.9 item 2, §14.2 FORGE-6b). The ONE maker of the new run
    of an answer. The id of the new run, or ``None`` when it makes nothing.

    Two callers, each in its own transaction, after the answer is saved:
    :func:`after_member_prompt` when the newest order is stored ``ended``,
    and :func:`_answer_after_end` when the Foreman reports ``ended`` and an
    unread answer of the run's member waits. *member* is the writer of the
    answer, from the session or from the row, never from a request (R5).

    It locks the run FIRST. Then it reads the orders. It makes nothing when
    ``FORGE_ORGS`` does not hold the org of the run, when the run is not
    open, when *member* is not the run's member, when the newest order is
    not stored ``ended``, and when the seat is revoked or expired. A skip
    writes one log line with no text of the answer.

    Else, under one savepoint: the abandon step, the new run (``created``,
    on the seat, with no session and no act of an agent), the server prompt
    and the new order through :func:`write_order`. The new order has the
    kind ``fix`` when the newest order is a fix, else ``answer``. When the
    insert of the run finds another open run of the task, the savepoint
    rolls back, so the old run stays open.

    FORGE-10a. The recover press is the third caller. *lost_at* is then the
    seat of the press. After the lock, :data:`_LOST_ONE_SQL` tests again that
    the job is still a lost one of that seat and *member*. The new order
    keeps the kind of the old one and has the reason :data:`RESTARTED`, and
    the line on the old run is :data:`RESTARTED_TEXT`.

    FORGE-4c. The press on a silent machine is the fourth caller, after
    :func:`declare_order_lost` in the same transaction. *to* then gives the
    seat, the CLI and the line, in place of those of the newest order. All
    the rest is the rule of an answer."""
    what = "answer" if lost_at is None else "restart"
    await db.execute(text(agent_runs._LOCK_TASK_RUN_SQL), {"rid": run_id})
    run = (await db.execute(text(agent_runs._LOAD_TASK_RUN_SQL), {
        "rid": run_id, **agent_runs._bound_needs_agent_binds()})).fetchone()
    blocked = _answer_run_blocked(run, member)
    if blocked is not None:
        _log.info(f"forge.{what}_run_skipped", run_id=run_id, reason=blocked)
        return None
    if lost_at is not None and (await db.execute(text(_LOST_ONE_SQL), {
            "rid": run_id, "seat": lost_at, "me": member})).fetchone() is None:
        _log.info("forge.restart_run_skipped", run_id=run_id, reason="not_lost")
        return None
    last = (await db.execute(text(_LAST_ORDER_SQL), {"rid": run_id})).fetchone()
    if last is None or last.state != ORDER_ENDED or last.seat_connection_id is None:
        return None
    seat = str(last.seat_connection_id) if to is None else to.seat
    # The seat, live and of the run's member, read as the member start reads
    # it. A revoked or an expired seat gives no row.
    conn, via = await agent_runs.member_connection_stamp(db, seat, run.member_email)
    if conn is None or not ACTOR_VIA_PATTERN.fullmatch(via):
        _log.info(f"forge.{what}_run_skipped", run_id=run_id, reason="seat_gone")
        return None
    if lost_at is not None:
        kind, reason, line = last.kind, RESTARTED, RESTARTED_TEXT
    else:
        kind = KIND_FIX if last.kind == KIND_FIX else KIND_ANSWER
        reason, line = None, ANSWER_MOVED_TEXT if to is None else to.line
    try:
        async with agent_runs._savepoint(db):
            made = await _hand_over(db, run, seat=seat, via=via,
                                    agent=last.agent if to is None else to.agent,
                                    kind=kind, reason=reason, line=line)
    except _NoNewRun:
        _log.info(f"forge.{what}_run_skipped", run_id=run_id, reason="task_held")
        return None
    _log.info(f"forge.{what}_run_made", run_id=run_id, new_run_id=made, kind=kind)
    return made


async def _hand_over(db: Any, run: Any, *, seat: str, via: str, agent: str | None,
                     kind: str, reason: str | None = None,
                     line: str = ANSWER_MOVED_TEXT) -> str:
    """The writes of :func:`start_answer_run`, on the locked open *run*,
    inside its savepoint. ``agent_runs.hand_run_to_seat`` writes the runs:
    the abandon, then the new run. This module writes no run. Then the server
    prompt and the new order. :class:`_NoNewRun` rolls all of it back.
    *line* is the fixed system line on the old run, and *reason* the closed
    word of the new order."""
    rid, tid = str(run.id), str(run.task_id)
    made = await agent_runs.hand_run_to_seat(db, run, seat=seat, via=via,
                                             body=line)
    if made is None:
        raise _NoNewRun
    new = made
    await db.execute(text(_SERVER_PROMPT_SQL), {
        "rid": new, "tid": tid, "actor": run.member_email,
        "content": json.dumps({"body": f"{HANDOFF_MARKER} {rid}", "system": True}),
    })
    # Task 7487. The new order copies the CLI of the newest order. It copies the
    # mark too, so a CLI that no person named never reads as a named one.
    last = (await db.execute(text(_LAST_ORDER_SQL), {"rid": rid})).fetchone()
    picked = agent is not None and last is not None and last.agent == agent and last.agent_picked
    await write_order(db, on=True, run_id=new, task_id=tid, me=run.member_email,
                      seat=seat, agent=agent, kind=kind, reason=reason, picked=picked)
    return new


async def _unread_answer(db: Any, run: Any) -> Any | None:
    """The row of :data:`_ANSWER_WRITER_SQL` of the live answer of *run*, when
    a person wrote it with no client and no agent read it. Else ``None``. The
    ONE test, for the report ``ended`` (FORGE-6b) and for a silent machine
    (FORGE-4c). The caller tests that the writer is the member of the run.

    "Unread" needs no flag: no activity of an agent (a row with
    ``actor_via``) follows the answer on the run (:data:`_AGENT_AFTER_SQL`).
    The SW-43 stamp ``read_at`` exists only while
    ``AGENT_ANSWER_CHANGE_ENABLED`` is on. When it is present, it counts as a
    read too."""
    live = await agent_runs._live_unread(db, run)
    if live is None:
        return None
    binds = {"aid": str(live.id), "rid": str(run.id)}
    if (await db.execute(text(_AGENT_AFTER_SQL), binds)).scalar():
        return None
    writer = (await db.execute(text(_ANSWER_WRITER_SQL), binds)).fetchone()
    return None if writer is None or writer.actor_via is not None else writer


async def _answer_after_end(db: Any, run_id: str) -> None:
    """FORGE-6b (§4.9 item 3). The Foreman reported ``ended`` on an order of
    the LOCKED run *run_id*. An unread answer (:func:`_unread_answer`) then
    starts a new run. :func:`start_answer_run` holds every other vet."""
    run = (await db.execute(text(agent_runs._LOAD_TASK_RUN_SQL), {
        "rid": run_id, **agent_runs._bound_needs_agent_binds()})).fetchone()
    answer = None if run is None else await _unread_answer(db, run)
    if answer is not None:
        await start_answer_run(db, run_id, member=str(answer.actor))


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


# ── The call of the Foreman (FORGE-4a, task 5957) ───────────────────────────
#
# `routes/foreman_sync.py` calls :func:`sync_orders`, in one tenant session
# and after the report committed. Each statement names the seat and the
# member of the SIGNED connection, so a Foreman never reaches the order of
# another seat, also not of its own member. Only `agent_runs` writes a run: the
# hand-over of an answer (FORGE-6b), and the close after a Stop (task 7430).

#: The lease of a taken order, in seconds (§4.3).
TAKE_LEASE_S = 120
#: The most waiting orders that one sync looks at. Far above
#: ``agent_oauth.FOREMAN_ORDERS_MAX``, so an order that fails a check does not
#: hold the place of the next one.
TAKE_READ_MAX = 256
#: The states of a job in a report (§4.2).
JOB_STATES: tuple[str, ...] = ("running", "stopping", "ended", "refused")
#: The states that close an order. Each one locks its run first (task 7432).
_CLOSING_STATES: tuple[str, ...] = ("ended", "refused")
#: The result words of an ended job. The CHECK of migration 705 lists them.
JOB_RESULTS: tuple[str, ...] = ("done", "failed", "stopped", "limit", "signed_out", "lost")
#: The words of a refused job: the codes of §5, and ``bad_order`` for an order
#: that the Foreman could not read. They go in ``reason`` of the order.
JOB_REFUSALS: tuple[str, ...] = (
    "not_your_machine", "machine_not_for_project", "no_folder", "agent_missing",
    "signed_out", "account", "room", "bad_order",
)
#: The statuses of a run whose job must stop: a person pressed Stop or gave
#: the run back, or another agent took the task over. A ``completed`` run is
#: not here, because its agent finished.
STOP_RUN_STATUSES: tuple[str, ...] = ("stopping", "stopped", "abandoned", "released")
#: FORGE-6b. The statuses of a run whose answer may start a new run: open,
#: and not one whose job must stop. So a Stop of a person is never lost.
ANSWER_RUN_STATUSES: tuple[str, ...] = tuple(
    s for s in AGENT_RUN_OPEN_STATUSES if s not in STOP_RUN_STATUSES)

#: The keys of the two orders of the wire (§4.2). An order holds no other key.
#: Fence: ``tests/unit/test_foreman_wire.py``.
START_KEYS: tuple[str, ...] = (
    "start_id", "run_id", "task_id", "project_id", "agent", "folder", "kind")
STOP_KEYS: tuple[str, ...] = ("start_id",)

#: The order *s* is of the calling seat and of its member.
_MINE_SQL = "s.seat_connection_id = CAST(:seat AS uuid) AND s.member_email = :me"

_STOP_STATUSES_SQL = ", ".join(f"'{x}'" for x in STOP_RUN_STATUSES)

#: An older job of the same task may still live at the seat. Its run is over,
#: so the task was free for a new start. The new one waits while this report
#: names the old job as live (``:live``, at any seat of the member, because a
#: machine that signs in again gets a new one), or while the old order is under its
#: lease. The stored ``running`` is no reason, because a job that nobody
#: reports would hold its task for ever.
_TASK_BUSY_SQL = (
    "EXISTS (SELECT 1 FROM pm_agent_run_starts o WHERE o.task_id = s.task_id"
    " AND o.organization_id = s.organization_id AND o.member_email = s.member_email"
    " AND o.id <> s.id AND (o.id = ANY(CAST(:live AS uuid[]))"
    "      OR (o.seat_connection_id = s.seat_connection_id AND o.state = 'taken' AND o.lease_until > now())))"
)

#: Why an order waits for the older job of its task (§4.3).
WAIT_LINE = "line"

#: The order *s* of the run *r* that a sync may take. The derived state must
#: be ``waiting`` (:data:`_STATE_SQL`), so the run is open and the order is
#: young. The run must still be the one that the start wrote: ``created``, on
#: the seat, with no session and no act of an agent. An agent that claimed
#: the run changes one of the four, so a watcher and a Foreman never both
#: start one run. A seat holds ``box:runner`` alone, so it cannot claim.
_TAKEABLE_SQL = (
    f"{_MINE_SQL} AND s.state = 'waiting' AND {_STATE_SQL} = 'waiting'"
    " AND r.task_id IS NOT NULL AND r.status = 'created'"
    " AND r.connection_id = s.seat_connection_id"
    " AND r.session_key IS NULL AND r.last_agent_activity_at IS NULL"
)

_CANDIDATES_SQL = (
    "SELECT s.id, s.task_id, s.agent, s.agent_picked,"
    f" {_TASK_BUSY_SQL} AS busy FROM pm_agent_run_starts s"
    " JOIN pm_agent_runs r ON r.id = s.run_id"
    f" WHERE {_TAKEABLE_SQL}"
    f" ORDER BY s.made_at, s.id LIMIT {TAKE_READ_MAX}"
)

#: The take (§4.5, lock 3). It tests the whole rule again and locks the order
#: and its run. ``SKIP LOCKED``: a second sync, or a claim that is in flight,
#: gives no row and no wait. ``agent_picked`` says that no person named the CLI
#: (task 7346). The two reads of ``s`` see the row of before this take.
_TAKE_SQL = (
    "WITH pick AS ("
    "SELECT s.id FROM pm_agent_run_starts s JOIN pm_agent_runs r ON r.id = s.run_id"
    f" WHERE s.id = CAST(:sid AS uuid) AND {_TAKEABLE_SQL}"
    f" AND NOT {_TASK_BUSY_SQL}"
    " FOR NO KEY UPDATE OF s, r SKIP LOCKED)"
    " UPDATE pm_agent_run_starts AS s SET state = 'taken', taken_at = now(),"
    f" lease_until = now() + interval '{TAKE_LEASE_S} seconds',"
    " taken_by_instance = :instance, agent = :agent, folder = :folder, reason = NULL,"
    " agent_picked = (s.agent IS NULL OR s.agent_picked)"
    " FROM pick WHERE s.id = pick.id"
    " RETURNING s.id, s.run_id, s.task_id, s.kind"
)

#: Why an order still waits: a closed word for the card (§5). It writes only
#: a change, and it waits for no lock.
_WAIT_REASON_SQL = (
    "WITH pick AS (SELECT s.id FROM pm_agent_run_starts s"
    f" WHERE s.id = CAST(:sid AS uuid) AND {_MINE_SQL} AND s.state = 'waiting'"
    "   AND s.reason IS DISTINCT FROM CAST(:why AS text)"
    " FOR NO KEY UPDATE SKIP LOCKED)"
    " UPDATE pm_agent_run_starts AS s SET reason = CAST(:why AS text)"
    " FROM pick WHERE s.id = pick.id"
)

#: A lease that ended with no word (§4.5). ``taken_by_instance`` stays, so a
#: late ``running`` of the seat still counts.
_LEASE_END_SQL = (
    "WITH pick AS (SELECT s.id FROM pm_agent_run_starts s"
    f" WHERE {_MINE_SQL} AND s.state = 'taken' AND s.lease_until <= now()"
    " FOR NO KEY UPDATE SKIP LOCKED)"
    " UPDATE pm_agent_run_starts AS s SET state = 'waiting', lease_until = NULL"
    " FROM pick WHERE s.id = pick.id"
)

#: The counts that the report knows replace the stored ones. A count that it
#: does not know stays (§4.8: never zero).
_JOB_FACTS_SQL = (
    "subagents = s.subagents || CAST(:subagents AS jsonb),"
    " commit_sha = COALESCE(CAST(:sha AS text), s.commit_sha)"
)

#: A live job. Any instance of the seat may report it, also after the lease
#: put the order back or the age made it read ``cancelled``: a Foreman that
#: restarted adopts its process. The seat and the journal are the lock (§4.5).
#: An order that the seat never took does not move.
_JOB_LIVE_SQL = (
    "UPDATE pm_agent_run_starts AS s SET"
    " state = CASE WHEN s.state = 'stopping' THEN s.state ELSE CAST(:to AS text) END,"
    " running_at = COALESCE(s.running_at, now()), lease_until = NULL, reason = NULL,"
    f" {_JOB_FACTS_SQL}"
    f" WHERE s.id = CAST(:sid AS uuid) AND {_MINE_SQL}"
    "   AND (s.state IN ('running', 'stopping')"
    "        OR (s.state IN ('waiting', 'taken') AND s.taken_by_instance IS NOT NULL))"
    " RETURNING s.id"
)

#: A job that ended. A Foreman that restarted reports it with a new instance,
#: so the seat alone decides. The order must have been taken once. FORGE-6b:
#: the run of the order is locked first (:data:`_JOB_RUN_SQL`).
_JOB_ENDED_SQL = (
    "UPDATE pm_agent_run_starts AS s SET state = 'ended', result = CAST(:result AS text),"
    f" ended_at = now(), lease_until = NULL, reason = NULL, {_JOB_FACTS_SQL}"
    f" WHERE s.id = CAST(:sid AS uuid) AND {_MINE_SQL}"
    "   AND s.state IN ('waiting', 'taken', 'running', 'stopping')"
    "   AND s.taken_by_instance IS NOT NULL"
    " RETURNING s.run_id"
)

#: FORGE-6b, the lock order (§14.2). The run of one order of the calling
#: seat, by a plain read. The ``ended`` branch locks this run, and only then
#: updates the order, as each other path does: the run first, then the order.
_JOB_RUN_SQL = (
    f"SELECT s.run_id FROM pm_agent_run_starts s WHERE s.id = CAST(:sid AS uuid) AND {_MINE_SQL}"
    "   AND s.state IN ('waiting', 'taken', 'running', 'stopping')"
    "   AND s.taken_by_instance IS NOT NULL"
)

#: The own check of the Foreman said no. Only the instance that took the order.
_JOB_REFUSED_SQL = (
    "UPDATE pm_agent_run_starts AS s SET state = 'refused', reason = CAST(:result AS text),"
    " ended_at = now(), lease_until = NULL"
    f" WHERE s.id = CAST(:sid AS uuid) AND {_MINE_SQL}"
    "   AND s.state IN ('waiting', 'taken') AND s.taken_by_instance = :instance"
    " RETURNING s.run_id"
)

#: True when a live job that moved no order must stop. It reads the STORED
#: state: an order that only reads ``cancelled`` by its age is no reason.
#: It names the organization and the member and no seat, because a machine
#: that signs in again gets a new connection, and its jobs live on.
_JOB_STOP_SQL = (
    "SELECT s.state IN ('stopping', 'cancelled')"
    f" OR r.status IN ({_STOP_STATUSES_SQL}) AS stop"
    " FROM pm_agent_run_starts s JOIN pm_agent_runs r ON r.id = s.run_id"
    f" WHERE r.task_id IS NOT NULL AND s.id = CAST(:sid AS uuid)"
    "   AND s.organization_id = CAST(:org AS uuid) AND s.member_email = :me"
)

#: A running order whose run must stop moves to ``stopping`` (§4.7).
_MARK_STOPPING_SQL = (
    "WITH pick AS ("
    "SELECT s.id FROM pm_agent_run_starts s JOIN pm_agent_runs r ON r.id = s.run_id"
    f" WHERE r.task_id IS NOT NULL AND {_MINE_SQL}"
    f"   AND s.state = 'running' AND r.status IN ({_STOP_STATUSES_SQL})"
    " FOR NO KEY UPDATE OF s SKIP LOCKED)"
    " UPDATE pm_agent_run_starts AS s SET state = 'stopping'"
    " FROM pick WHERE s.id = pick.id"
)

#: The orders that get a ``stop``: each stopping one, and a taken one under
#: its lease whose run must stop. The stop goes down at each sync until the
#: Foreman reports ``ended``, at any age of the order.
_STOPS_SQL = (
    "SELECT s.id FROM pm_agent_run_starts s JOIN pm_agent_runs r ON r.id = s.run_id"
    f" WHERE r.task_id IS NOT NULL AND {_MINE_SQL}"
    "   AND (s.state = 'stopping' OR (s.state = 'taken' AND s.lease_until > now()"
    f"        AND r.status IN ({_STOP_STATUSES_SQL})))"
    " ORDER BY s.made_at DESC, s.id"
)


async def _apply_job(
    db: Any, job: dict[str, Any], keys: dict[str, Any], *, org: str | None, instance: str,
) -> bool | None:
    """One job of the report. True when the machine must stop it, and ``None``
    for a live job that fits no order.

    A stop needs a positive reason: the run must stop
    (:data:`STOP_RUN_STATUSES`), or the stored order is ``cancelled``. An
    order that the member does not have is none. So one bad release, or a
    machine that connects again, never ends every job (§4.10)."""
    sid = {"sid": job["start_id"], **keys}
    facts = {"subagents": job["subagents"], "sha": job["commit_sha"]}
    if job["state"] in _CLOSING_STATES:
        # FORGE-6b, the lock order: a plain read, the run, then the order.
        found = (await db.execute(text(_JOB_RUN_SQL), sid)).fetchone()
        if found is None:
            return False
        await db.execute(text(agent_runs._LOCK_TASK_RUN_SQL), {"rid": str(found.run_id)})
        if job["state"] == "refused":
            refused = (await db.execute(text(_JOB_REFUSED_SQL), {
                **sid, "result": job["result"], "instance": instance})).fetchone()
            if refused is not None:
                # Task 7432. No process started, so no agent reads the Stop.
                await agent_runs.close_stopped_run(db, str(refused.run_id))
            return False
        ended = (await db.execute(text(_JOB_ENDED_SQL), {
            **sid, **facts, "result": job["result"]})).fetchone()
        if ended is not None:
            # The flag and every other vet: `start_answer_run`.
            await _answer_after_end(db, str(ended.run_id))
            # Task 7430. Also for `lost`: the Foreman never reports that job
            # again, so no later call can close the run.
            await agent_runs.close_stopped_run(db, str(ended.run_id))
        return False
    moved = (await db.execute(text(_JOB_LIVE_SQL), {
        **sid, **facts, "to": job["state"]})).fetchone()
    if moved is not None:
        return False
    must = (await db.execute(text(_JOB_STOP_SQL), {
        "sid": job["start_id"], "me": keys["me"], "org": org})).scalar()
    return True if must else None


async def _take_orders(
    db: Any, keys: dict[str, Any], *, instance: str, room: int, live: Sequence[str],
    agents: Sequence[dict[str, Any]], folders: Sequence[dict[str, Any]], ready: bool = False,
) -> list[dict[str, Any]]:
    """Take at most *room* waiting orders of the seat, oldest first (§4.5).

    Each one passes the project check of its member again (§5). The member of
    the order is the member of the seat, so the person check holds by
    :data:`_MINE_SQL`, and :func:`check_person` reads the record once more. An
    order that fails stays ``waiting``, and the next one gets its turn.

    FORGE-READY (§21.7). With *ready*, ``agent_place_ready.place_ready`` tests
    the report of this sync, so an order waits with the code that the list and
    the press give. An order can hold the CLI of an earlier take: its lease ended,
    or it goes on with the work of another order. When no person named that CLI and
    it is not ready, this take picks again (tasks 7346 and 7487)."""
    out: list[dict[str, Any]] = []
    found = (await db.execute(text(_CANDIDATES_SQL), {**keys, "live": list(live)})
             ).fetchall() if room > 0 else []
    if not found:
        return out
    try:
        await check_person(db, keys["me"], keys["seat"])
    except HTTPException:
        return out
    # The reach of the member, not of the runner token, which sees no task.
    vis = await resolve_visibility_for(db, keys["me"])
    for row in found:
        if len(out) >= room:
            break
        project = await member_sees_project(db, vis, str(row.task_id))
        if project is None:
            continue
        if ready:
            machine = Machine(clis=agents, projects={f["project_id"] for f in folders})
            verdict = place_ready(machine, (project,), row.agent)
            if verdict.cli is None and row.agent_picked:
                verdict = place_ready(machine, (project,))
            agent, why = verdict.cli, verdict.code
        else:
            agent, why = pick_agent(row.agent, agents)
        folder = next((f["label"] for f in folders if f["project_id"] == project), None)
        if row.busy or agent is None or folder is None:
            await db.execute(text(_WAIT_REASON_SQL), {
                **keys, "sid": str(row.id),
                "why": WAIT_LINE if row.busy else why or "no_folder"})
            continue
        taken = (await db.execute(text(_TAKE_SQL), {
            **keys, "sid": str(row.id), "live": list(live), "instance": instance, "agent": agent,
            "folder": folder})).fetchone()
        if taken is not None:
            out.append({
                "start_id": str(taken.id), "run_id": str(taken.run_id),
                "task_id": str(taken.task_id), "project_id": project,
                "agent": agent, "folder": folder, "kind": taken.kind})
    return out


async def sync_orders(
    db: Any, *, organization_id: str | None, seat: str, me: str, instance: str,
    agents: Sequence[dict[str, Any]], folders: Sequence[dict[str, Any]],
    jobs: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """The order half of one call of the Foreman (§4.2, §4.5, §4.7).

    *seat* and *me* are the signed connection and its member, never a body
    value (R5). The steps: the jobs of the report, the closed ones first
    and each group in the order of its ids, the stops, and then the leases
    and the takes. Only the jobs wait for a locked run or order, so two
    syncs wait in one direction and never deadlock. A closed job locks
    its run before its order (FORGE-6b), and an ``ended`` one may start the new run of an
    unread answer (:func:`_answer_after_end`).
    While ``FORGE_ORGS`` does not hold
    *organization_id*, the last step does not run, so the answer carries
    stops only. The stops take at most half of the answer while a start
    waits, so neither one starves the other."""
    keys = {"seat": seat, "me": me}
    cap = agent_oauth.FOREMAN_ORDERS_MAX
    # FORGE-6b: the `ended` jobs first, with the `refused` ones (task 7432).
    # Each one locks its run and then its order. The other jobs lock an order only. So no sync holds an order
    # while it waits for a run, and the lock order of §14.2 holds.
    jobs = sorted(jobs, key=lambda job: (
        job["state"] not in _CLOSING_STATES, job["start_id"]))
    stops: list[str] = []
    strays: list[str] = []
    for job in jobs:
        must = await _apply_job(db, job, keys, org=organization_id, instance=instance)
        if must is not False:
            (stops if must else strays).append(job["start_id"])
    if strays:
        _log.warning("forge.jobs_with_no_order", seat=seat, start_ids=strays)
    await db.execute(text(_MARK_STOPPING_SQL), keys)
    due = [str(r.id) for r in (await db.execute(text(_STOPS_SQL), keys)).fetchall()]
    # A job that lives now goes first, so an old order never holds its place.
    alive = {job["start_id"] for job in jobs if job["state"] in ("running", "stopping")}
    stops = list(dict.fromkeys([*stops, *sorted(due, key=lambda sid: sid not in alive)]))
    start: list[dict[str, Any]] = []
    if forge_allowed(organization_id):
        await db.execute(text(_LEASE_END_SQL), keys)
        start = await _take_orders(
            db, keys, instance=instance, room=cap - min(len(stops), cap // 2),
            live=sorted(alive), agents=agents, folders=folders,
            ready=forge_ready_allowed(organization_id))
    return {"start": start, "stop": [{"start_id": sid} for sid in stops[:cap - len(start)]]}


# ── The recover step of a restarted machine (FORGE-10a, task 5963) ──────────

#: ``reason`` of an order that the recover press made. The take clears it, and
#: a later wait reason replaces it, so :data:`RESTARTED_TEXT` is the record.
RESTARTED = "restarted"
#: The fixed system line on the old run of a recover press (§14.2 C7).
RESTARTED_TEXT = branded(
    "The agent stopped before it finished. A new run goes on with this work."
    " Metorite closed this run.")
#: The result of a job whose process is gone after a restart (§4.10). Only the
#: Foreman reports it. Silence of a machine is never this word.
RESULT_LOST = "lost"
#: The statuses of a run that a press starts again: open, not waiting on a
#: person, and not stopping (§14.2 C4).
RECOVER_RUN_STATUSES: tuple[str, ...] = tuple(
    s for s in ANSWER_RUN_STATUSES if s != "awaiting")
#: The most jobs of one read or one press: the most jobs of one report (§4.2).
RECOVER_MAX = 64
#: The age limit of a lost job (FORGE-10b, §14.2 C10). The age counts from the
#: last sign of life: the last act of an agent on the run, else the order.
#: ``ended_at`` is the time of the report, so a machine that was off for a month
#: reports an old job with a new ``ended_at``.
RECOVER_MAX_AGE_DAYS = 7

_RECOVER_STATUSES_SQL = ", ".join(f"'{s}'" for s in RECOVER_RUN_STATUSES)

#: The order *s* is the newest of its run: the order of :data:`_LAST_ORDER_SQL`.
_NEWEST_SQL = (
    "NOT EXISTS (SELECT 1 FROM pm_agent_run_starts n WHERE n.run_id = s.run_id"
    "        AND (n.made_at > s.made_at OR (n.made_at = s.made_at AND n.id < s.id)))"
)

#: The ONE rule of a lost job (§14.2 C3 and C4), for the read and for the test
#: under the lock. The order *s* is the newest of its run (the order of
#: :data:`_LAST_ORDER_SQL`), of this seat and member, and stored ``ended`` with
#: the result ``lost``. The run is of the member, and its status is in
#: :data:`RECOVER_RUN_STATUSES`. No agent acted on it after the end, and its
#: task is not closed (the rule of Resume). It is not older than
#: :data:`RECOVER_MAX_AGE_DAYS`. ``GREATEST`` leaves a null out.
_LOST_SQL = (
    "SELECT s.id, s.run_id, s.task_id, s.agent, s.kind, s.ended_at,"
    "       t.title, t.task_number"
    "  FROM pm_agent_run_starts s JOIN pm_agent_runs r ON r.id = s.run_id"
    "  JOIN pm_tasks t ON t.id = r.task_id"
    f" WHERE {_MINE_SQL} AND s.state = '{ORDER_ENDED}' AND s.result = '{RESULT_LOST}'"
    "   AND r.task_id IS NOT NULL AND lower(r.member_email) = s.member_email"
    f"  AND r.status IN ({_RECOVER_STATUSES_SQL})"
    "   AND (r.last_agent_activity_at IS NULL OR r.last_agent_activity_at <= s.ended_at)"
    "   AND GREATEST(s.made_at, r.last_agent_activity_at)"
    f"      > now() - interval '{RECOVER_MAX_AGE_DAYS} days'"
    f"  AND NOT {task_closed_sql('r')}"
    f"  AND {_NEWEST_SQL}"
)
_LOST_JOBS_SQL = f"{_LOST_SQL} ORDER BY s.run_id LIMIT {TAKE_READ_MAX}"
_LOST_ONE_SQL = f"{_LOST_SQL} AND s.run_id = CAST(:rid AS uuid)"
#: The lost jobs among the runs that the press names (§14.2 C9).
_LOST_NAMED_SQL = (f"{_LOST_SQL} AND s.run_id = ANY(CAST(:rids AS uuid[]))"
                   f" ORDER BY s.run_id LIMIT {RECOVER_MAX}")


class RestartLostIn(BaseModel):
    """``POST /projects/agent-seats/{id}/lost-jobs`` (FORGE-10b, §14.2 C9). The
    member and the tenant never come from this body (R5). A run id opens
    nothing: the press starts it only when the read of the seat would list it."""

    model_config = ConfigDict(extra="forbid")

    #: The runs that the person saw. The press starts no other one.
    run_ids: Annotated[list[UUID], Field(min_length=1, max_length=RECOVER_MAX)]


async def _recover_seat(db: Any, user: UserContext, seat: str) -> str:
    """The member of the session, when *seat* is a machine record of that
    member with a live connection. Else 403 ``not_your_machine`` (C5)."""
    me = _member(user)
    await check_person(db, me, seat)
    conn, _ = await agent_runs.member_connection_stamp(db, seat, me)
    if conn is None:
        raise _refusal(403, NOT_YOUR_MACHINE, NOT_YOUR_MACHINE_TEXT)
    return me


async def _lost_jobs(db: Any, vis: Any, *, seat: str, me: str,
                     named: list[UUID] | None = None) -> list[Any]:
    """At most :data:`RECOVER_MAX` lost jobs of *seat*, in the order of the run
    ids. With *named*, only those among these runs. Each task passes the
    visibility of the person, and its project is not archived
    (``forge_checks.member_sees_project``)."""
    out: list[Any] = []
    binds: dict[str, Any] = {"seat": seat, "me": me}
    if named is not None:
        binds["rids"] = [str(n) for n in named]
    sql = _LOST_JOBS_SQL if named is None else _LOST_NAMED_SQL
    for row in (await db.execute(text(sql), binds)).fetchall():
        if len(out) >= RECOVER_MAX:
            break
        if await member_sees_project(db, vis, str(row.task_id)) is not None:
            out.append(row)
    return out


@router.get("/agent-seats/{connection_id}/lost-jobs", dependencies=_GATES)
async def list_lost_jobs(
    connection_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The agents of an own seat that stopped before they finished, and that one
    press starts again (FORGE-10a). It writes nothing. A person must see what
    they start, so each row names its task (FORGE-10b).

    404 with the flag off. 403 ``member_only`` for a signed agent, and
    ``not_your_machine`` for a seat that is not a live seat of the caller.
    """
    _require_forge(user)
    if getattr(user, "agent", None) is not None:
        raise _refusal(403, MEMBER_ONLY, MEMBER_ONLY_TEXT)
    seat = _parse_uuid(connection_id, "Connection")
    async with _tenant_session() as db:
        me = await _recover_seat(db, user, seat)
        rows = await _lost_jobs(db, await resolve_visibility(db, user), seat=seat, me=me)
    return {"jobs": [{
        "start_id": str(r.id), "run_id": str(r.run_id), "task_id": str(r.task_id),
        "agent": r.agent, "kind": r.kind, "ended_at": _iso(r.ended_at),
        "title": r.title, "task_number": r.task_number,
    } for r in rows]}


@router.post("/agent-seats/{connection_id}/lost-jobs", dependencies=_GATES)
async def restart_lost_jobs(
    connection_id: str, body: RestartLostIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One press starts the lost jobs that the person saw again (FORGE-10a).

    ``run_ids`` names them (FORGE-10b). A job that got lost after the person
    looked stays, and ``left`` counts it. A named run that is not a lost job of
    this seat gets nothing, and the answer does not name it.

    :func:`start_answer_run` makes each new run and its order. It locks the
    run first and tests the job again, so a second press at the same moment
    makes nothing. Each run has its own savepoint, so one conflict keeps the
    others. The press locks the runs in the order of their ids, so two
    presses wait in one direction.

    ``starts`` holds the new orders. ``left`` counts the lost jobs that still
    wait for a press. The refusals are those of :func:`list_lost_jobs`.
    """
    _require_forge(user)
    if getattr(user, "agent", None) is not None:
        raise _refusal(403, MEMBER_ONLY, MEMBER_ONLY_TEXT)
    seat = _parse_uuid(connection_id, "Connection")
    made: list[dict[str, Any]] = []
    async with _tenant_session() as db:
        me = await _recover_seat(db, user, seat)
        vis = await resolve_visibility(db, user)
        for row in await _lost_jobs(db, vis, seat=seat, me=me, named=body.run_ids):
            new = await start_answer_run(db, str(row.run_id), member=me, lost_at=seat)
            order = await order_of_run(db, new, on=True) if new is not None else None
            if order is not None:
                made.append(order)
        left = len(await _lost_jobs(db, vis, seat=seat, me=me))
    return {"starts": made, "left": left}


# ── One press gets the job of a silent machine out (FORGE-4c, task 6139) ────

#: The age of an answer, in seconds, before the press is offered. It is the
#: time after which a machine is silent, so a live agent had its chance to read.
SILENT_ANSWER_AGE_S = agent_oauth.BOX_OFFLINE_AFTER_S
#: The fixed system line on the old run. With it, a reader tells a ``lost`` of
#: a person from a ``lost`` that a Foreman reported.
DECLARED_LOST_TEXT = branded(
    "A person said that this agent is gone, because its machine was silent."
    " The answer went to a new run. Metorite closed this run.")

NOT_SILENT_JOB = "not_silent_job"
NOT_SILENT_JOB_TEXT = (
    "This agent cannot start again from here now. Its machine or its run changed."
    " Read the task again.")
NOT_YOUR_RUN = "not_your_run"
NOT_YOUR_RUN_TEXT = "Only the person of this agent starts it again."
MACHINE_SILENT = "machine_silent"
MACHINE_SILENT_TEXT = "This machine does not answer now. Pick another one."
NO_FOLDER = "no_folder"
NO_FOLDER_TEXT = "This machine has no folder for the project of the task."

#: The stored states of an order *s* whose process nobody can hear: it runs, or
#: its lease ended with no word. Never the derived state: a read makes
#: ``cancelled`` from the age, and that proves nothing about a process.
_UNHEARD_SQL = "(s.state = 'running' OR (s.state = 'taken' AND s.lease_until <= now()))"

#: The part of the rule of a silent job that is in the rows of the job, for the
#: read and for the test under the locks. The rest is in :func:`_silent_jobs`.
#: ⚠️ It never reads ``r.connection_id``: a claim moves that column from the
#: seat to the connection of the agent (``agent_runs.take_seat_run``).
_SILENT_SQL = (
    "SELECT CAST(s.id AS text) AS order_id, CAST(s.run_id AS text) AS run_id,"
    "       CAST(s.task_id AS text) AS task_id,"
    "       CAST(s.seat_connection_id AS text) AS seat, s.agent, t.title, t.task_number"
    "  FROM pm_agent_run_starts s JOIN pm_agent_runs r ON r.id = s.run_id"
    "  JOIN pm_tasks t ON t.id = r.task_id"
    " WHERE s.member_email = :me AND lower(r.member_email) = s.member_email"
    f"  AND s.seat_connection_id IS NOT NULL AND {_UNHEARD_SQL}"
    f"  AND r.task_id IS NOT NULL AND r.status IN ({_RECOVER_STATUSES_SQL})"
    f"  AND NOT {task_closed_sql('r')}"
    f"  AND {_NEWEST_SQL}"
)
_SILENT_JOBS_SQL = f"{_SILENT_SQL} ORDER BY s.made_at DESC, s.id LIMIT {TAKE_READ_MAX}"
_SILENT_ONE_SQL = f"{_SILENT_SQL} AND s.run_id = CAST(:rid AS uuid)"

#: The lock of the newest order, after the lock of its run. A sync that reports
#: the job holds this row, and its machine record committed before. So the
#: press waits here, and its next read sees that the machine is back.
_LOCK_LAST_ORDER_SQL = (
    "SELECT s.id FROM pm_agent_run_starts s WHERE s.run_id = CAST(:rid AS uuid)"
    " ORDER BY s.made_at DESC, s.id LIMIT 1 FOR NO KEY UPDATE"
)

#: ⚠️ The ONE statement of the gateway that stores ``lost`` by itself (K10).
#: :data:`_JOB_ENDED_SQL` stores the word of the Foreman.
_DECLARE_LOST_SQL = (
    f"UPDATE pm_agent_run_starts AS s SET state = '{ORDER_ENDED}', result = '{RESULT_LOST}',"
    " ended_at = clock_timestamp(), lease_until = NULL, reason = NULL"
    " WHERE s.id = CAST(:oid AS uuid) AND s.run_id = CAST(:rid AS uuid)"
    f"  AND {_UNHEARD_SQL}"
    " RETURNING s.id"
)


class RestartSilentIn(BaseModel):
    """``POST /projects/agent-runs/{id}/restart-silent`` (FORGE-4c). The member
    and the tenant never come from this body (R5)."""

    model_config = ConfigDict(extra="forbid")

    #: The seat of the new job: a live own seat. It can be the old one.
    connection_id: str = Field(min_length=1, max_length=64)


@dataclass(frozen=True)
class _SilentJob:
    """One job that :func:`_silent_jobs` found: its row, its project, the last
    call of its machine and the time of the answer."""

    row: Any
    project_id: str
    last_seen_at: Any
    answered_at: Any


async def _silent_jobs(db: Any, vis: Any, *, me: str,
                       run_id: str | None = None) -> list[_SilentJob]:
    """The ONE rule of a silent job (§14.2 FORGE-4c), for the read and for the
    test of the press under its locks. At most :data:`RECOVER_MAX`, newest
    first. With *run_id*, that run only. All of these hold:

    * the rows of the job (:data:`_SILENT_SQL`);
    * the Foreman of the seat of the order is silent (``box_health.seat_facts``);
    * the member of the run wrote the live answer, no agent read it
      (:func:`_unread_answer`), and it is :data:`SILENT_ANSWER_AGE_S` old;
    * the person still sees the task, and its project is not archived."""
    # The one channel of the machine record (SW-77a). Imported here, because
    # box_health imports this package.
    from gateway.routes.box_health import seat_facts

    sql, binds = _SILENT_JOBS_SQL, {"me": me}
    if run_id is not None:
        sql, binds = _SILENT_ONE_SQL, {"me": me, "rid": run_id}
    rows = (await db.execute(text(sql), binds)).fetchall()
    facts = await seat_facts(db, me, sorted({row.seat for row in rows}))
    out: list[_SilentJob] = []
    for row in rows:
        if len(out) >= RECOVER_MAX:
            break
        seat = facts.get(row.seat)
        if seat is None or not seat.silent:
            continue
        run = (await db.execute(text(agent_runs._LOAD_TASK_RUN_SQL), {
            "rid": row.run_id, **agent_runs._bound_needs_agent_binds()})).fetchone()
        answer = None if run is None else await _unread_answer(db, run)
        if (answer is None or not _runs_member(run, answer.actor)
                or answer.age_s < SILENT_ANSWER_AGE_S):
            continue
        project = await member_sees_project(db, vis, row.task_id)
        if project is not None:
            out.append(_SilentJob(row=row, project_id=project, last_seen_at=seat.seen_at,
                                  answered_at=answer.created_at))
    return out


async def _silent_target(db: Any, me: str, seat: str, job: _SilentJob, *,
                         ready: bool) -> _Target:
    """The target of the press. The caller proved that *seat* is a live own seat
    (:func:`_recover_seat`). 409 :data:`NO_FOREMAN` when its machine never
    reported a Foreman. Another seat than the old one must answer now and must
    have a folder for the project. On the old seat, the order waits for the
    machine. The CLI stays when the target can run it (:func:`pick_agent`).

    FORGE-READY (§21.2). With *ready*, another seat than the old one must pass
    the rule of a ready place. The CLI stays when it is ready. Else any ready
    one will do, and the take picks it."""
    from gateway.routes.box_health import seat_facts

    if ready and seat != job.row.seat:
        for wanted in dict.fromkeys((job.row.agent, None)):
            left = await _place_left(db, me, seat, Target((job.project_id,), wanted))
            if left is None:
                return _Target(seat=seat, agent=wanted, line=DECLARED_LOST_TEXT)
        raise _not_ready(left)
    facts = (await seat_facts(db, me, [seat])).get(seat)
    if facts is None:
        raise _refusal(409, NO_FOREMAN, NO_FOREMAN_TEXT)
    if seat != job.row.seat:
        if facts.silent:
            raise _refusal(409, MACHINE_SILENT, MACHINE_SILENT_TEXT)
        if not any(f.get("project_id") == job.project_id for f in facts.folders):
            raise _refusal(409, NO_FOLDER, NO_FOLDER_TEXT)
    wanted = job.row.agent
    agent = None if wanted is None else pick_agent(wanted, facts.agents)[0]
    return _Target(seat=seat, agent=agent, line=DECLARED_LOST_TEXT)


async def declare_order_lost(db: Any, *, run_id: str, order_id: str) -> bool:
    """A PERSON declares the job of *order_id* dead: the order goes to ``ended``
    with the result ``lost``. True when it did.

    ⚠️ The ONE function where Metorite stores ``lost`` by itself, and FORGE-20
    must call it too (K10). Silence proves no death (§4.10), so only a press of
    a person calls it. The caller holds the lock of the run, tested the rule
    under that lock, and starts the new run in the SAME transaction. When no
    new run starts, the caller raises, so no order reads ``lost`` alone."""
    return (await db.execute(text(_DECLARE_LOST_SQL), {
        "oid": order_id, "rid": run_id})).fetchone() is not None


@router.get("/agent-seats/silent-jobs", dependencies=_GATES)
async def list_silent_jobs(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The own agents that a silent machine holds while a saved answer waits,
    over all seats of the caller (FORGE-4c). It writes nothing, and it holds no
    text of the answer. 404 with the flag off, and 403 ``member_only`` for a
    signed agent."""
    _require_forge(user)
    if getattr(user, "agent", None) is not None:
        raise _refusal(403, MEMBER_ONLY, MEMBER_ONLY_TEXT)
    async with _tenant_session() as db:
        jobs = await _silent_jobs(db, await resolve_visibility(db, user), me=_member(user))
    return {"jobs": [{
        "run_id": j.row.run_id, "task_id": j.row.task_id, "title": j.row.title,
        "task_number": j.row.task_number, "seat_connection_id": j.row.seat,
        "agent": j.row.agent, "last_seen_at": _iso(j.last_seen_at),
        "answered_at": _iso(j.answered_at),
    } for j in jobs]}


@router.post("/agent-runs/{run_id}/restart-silent", status_code=201, dependencies=_GATES)
async def restart_silent_job(
    run_id: str, body: RestartSilentIn, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One press: the agent of *run_id* is gone, and a new one goes on with the
    saved answer at the seat *connection_id* (FORGE-4c). 201 with the new order.

    The refusals: 404 with the flag off, and for a run that the caller cannot
    see. 403 ``member_only`` for a signed agent, ``not_your_run`` for a run of
    another member, and ``not_your_machine`` for a seat that is not a live seat
    of the caller. 409 ``not_silent_job`` when the rule does not hold under the
    locks, and ``no_foreman``, ``machine_silent`` or ``no_folder`` for a bad
    target. While ``FORGE_READY_ORGS`` holds the org, a bad target gets a code
    of ``agent_place_ready`` (FORGE-READY).

    The press locks the run and then its newest order, as each other path does.
    A second press waits, and then the run is ``abandoned``. All writes are in
    one transaction, and each refusal rolls all of them back."""
    _require_forge(user)
    if getattr(user, "agent", None) is not None:
        raise _refusal(403, MEMBER_ONLY, MEMBER_ONLY_TEXT)
    run_id = _parse_uuid(run_id, "Agent run")
    seat = _parse_uuid(body.connection_id, "Connection")
    async with _tenant_session() as db:
        run = await agent_runs._load_visible_run(db, user, run_id)
        if not _runs_member(run, _member(user)):
            raise _refusal(403, NOT_YOUR_RUN, NOT_YOUR_RUN_TEXT)
        me = await _recover_seat(db, user, seat)
        await _lock_run(db, run_id)
        await db.execute(text(_LOCK_LAST_ORDER_SQL), {"rid": run_id})
        found = await _silent_jobs(db, await resolve_visibility(db, user), me=me, run_id=run_id)
        if not found:
            raise _refusal(409, NOT_SILENT_JOB, NOT_SILENT_JOB_TEXT)
        old = found[0].row
        target = await _silent_target(db, me, seat, found[0], ready=forge_ready_allowed(
            getattr(user, "organization_id", None)))
        new = None
        if await declare_order_lost(db, run_id=run_id, order_id=old.order_id):
            new = await start_answer_run(db, run_id, member=me, to=target)
        order = await order_of_run(db, new, on=True) if new is not None else None
        if order is None:
            raise _refusal(409, NOT_SILENT_JOB, NOT_SILENT_JOB_TEXT)
    _log.info("forge.silent_job_declared_lost", run_id=run_id, start_id=old.order_id,
              seat=old.seat, new_run_id=new, new_seat=seat)
    return order


# ── Resume of a stalled session (READY-4, task 7333) ────────────────────────

#: The fixed system line on the old run (§21.12).
RESUMED_TEXT = branded("A new agent goes on with this work. Metorite closed this run.")
#: The STORED states of an order whose process can still live (§4.10).
_LIVE_ORDER_STATES: tuple[str, ...] = ("taken", "running", "stopping")

#: The run that goes on with the run of :body: the one whose server prompt
#: (:data:`_SERVER_PROMPT_SQL`) names it. A replay of Resume reads it.
_GOES_ON_SQL = (
    "SELECT a.* FROM pm_agent_run_activities a"
    " JOIN pm_agent_runs r ON r.id = a.run_id AND r.task_id IS NOT NULL"
    " WHERE a.task_id = CAST(:tid AS uuid) AND a.type = 'prompt'"
    "   AND a.content ->> 'system' = 'true' AND a.content ->> 'body' = :body"
    " ORDER BY r.created_at, r.id LIMIT 1"
)


@dataclass(frozen=True)
class ResumeTarget:
    """READY-4. Where Resume sends the work: the seat, its stamp, the CLI
    (``None``: the take picks one) and the kind of the order."""

    seat: str
    via: str
    agent: str | None
    kind: str


@dataclass(frozen=True)
class GoesOn:
    """READY-4. The run that goes on, its server prompt and its order."""

    run_id: str
    prompt: Any
    order: dict[str, Any] | None


async def _claimed_seat(db: Any, me: str, connection: str) -> str:
    """The machine whose order *connection* claimed before, when there is
    exactly one. Else *connection*. A name never picks a machine."""
    rows = await agent_tokens.list_connections_in(db, str(current_tenant()), member_email=me)
    seats = [r.id for r in rows if r.credential == agent_oauth.BOX_CREDENTIAL
             and agent_oauth.BOX_RUNNER in r.scopes]
    if not seats or connection in seats:
        return connection
    pairs = await _seat_agents(db, me, seats, [connection],
                               datetime.now(UTC) - agent_places.RUN_WINDOW)
    return next(iter(pairs)) if len(pairs) == 1 else connection


async def resume_target(db: Any, user: UserContext, run: Any) -> ResumeTarget | None:
    """READY-4 (§21.12). The caller holds the lock of the stalled *run*, and it
    did each test of ``agent_runs.resume_agent_run``. ``None`` means "as
    before": the flag is off, or the process of the newest order can still
    live. Else a new agent goes on at the returned place.

    403 ``not_your_run`` for another person, because a person starts agents on
    their own machines only. 409 with a code of ``agent_place_ready`` when no
    agent can start there now. It writes nothing."""
    from gateway.routes.box_health import seat_facts

    if not forge_ready_allowed(getattr(user, "organization_id", None)):
        return None
    me = _member(user)
    if not _runs_member(run, me):
        raise _refusal(403, NOT_YOUR_RUN, NOT_YOUR_RUN_TEXT)
    rid, live = str(run.id), False
    # A sync changes the order with no lock of the run. So lock it, then read.
    await db.execute(text(_LOCK_LAST_ORDER_SQL), {"rid": rid})
    last = (await db.execute(text(_LAST_ORDER_SQL), {"rid": rid})).fetchone()
    if last is not None and last.seat_connection_id is not None:
        seat, live = str(last.seat_connection_id), last.state in _LIVE_ORDER_STATES
        if live:
            facts = (await seat_facts(db, me, [seat])).get(seat)
            if facts is not None and not facts.silent:
                return None
    else:
        seat = await _claimed_seat(db, me, str(run.connection_id))
    task = await load_visible_task(db, await resolve_visibility(db, user), str(run.task_id))
    await assert_task_project_open(db, task)
    conn, via = await agent_runs.member_connection_stamp(db, seat, me)
    if conn is None or not ACTOR_VIA_PATTERN.fullmatch(via):
        raise _not_ready(words(NOT_YOUR_MACHINE, ""))
    left: Mapping[str, Any] | None = None
    for wanted in dict.fromkeys((None if last is None else last.agent, None)):
        left = await _place_left(db, me, seat, Target((str(task.project_id),), wanted))
        if left is None and live:
            # The silent machine came back between the two reads, so the process
            # of the order can still live there.
            return None
        if left is None:
            fix = last is not None and last.kind == KIND_FIX
            return ResumeTarget(seat, via, wanted, KIND_FIX if fix else KIND_ANSWER)
    raise _not_ready(left or {})


async def resume_at(db: Any, run: Any, to: ResumeTarget) -> GoesOn:
    """READY-4. The hand-over of the locked *run* to a new agent, after the
    Resume prompt is on it. It raises 409 when no new run comes, so the whole
    press rolls back."""
    try:
        new = await _hand_over(db, run, seat=to.seat, via=to.via, agent=to.agent,
                               kind=to.kind, line=RESUMED_TEXT)
    except _NoNewRun:
        raise HTTPException(status_code=409, detail="Start the run again.") from None
    _log.info("forge.resume_run_made", run_id=str(run.id), new_run_id=new, kind=to.kind)
    found = await goes_on(db, run)
    if found is None or found.run_id != new:  # pragma: no cover (a broken write)
        raise HTTPException(status_code=409, detail="Start the run again.")
    return found


async def goes_on(db: Any, run: Any) -> GoesOn | None:
    """READY-4. The run that goes on with *run*, or ``None``. It writes nothing."""
    row = (await db.execute(text(_GOES_ON_SQL), {
        "tid": str(run.task_id), "body": f"{HANDOFF_MARKER} {run.id}"})).fetchone()
    if row is None:
        return None
    return GoesOn(str(row.run_id), row, await order_of_run(db, str(row.run_id), on=True))
