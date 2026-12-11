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

**The claim with an order (FORGE-5, task 5958).** ``claim_task`` calls
:func:`claim_with_order`, which reads an order and never writes it. The
``needs_agent`` list of ``list_my_agent_runs`` adds :func:`one_starter_clause`.
Fence: ``tests/unit/test_forge_claim_r8.py``.

**The order of an answer (FORGE-6a, task 5959).** ``agent_runs._write_activity``
calls :func:`after_member_prompt` after a new prompt of a person. An answer
of the run's member makes one order of kind ``answer`` at the seat of the
newest order, and a withdraw cancels one that did not start.
Fence: ``tests/unit/test_forge_answer_start_r8.py``.
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from acb_common.brand import branded
from fastapi import Depends, HTTPException, Response
from gateway.routes.projects import agent_runs
from gateway.routes.projects.agent_runs import (
    _HOLDER_SQL,
    MAX_BODY,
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
from gateway.routes.projects.tasks import CLAIM_START_ORDER_REFUSED
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

_log = get_logger("gateway.projects.agent_run_starts")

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
    " (run_id, task_id, member_email, ordered_by, seat_connection_id, agent, kind, state)"
    " VALUES (CAST(:rid AS uuid), CAST(:tid AS uuid), :me, :by, CAST(:seat AS uuid),"
    "         :agent, :kind, 'waiting')"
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
                      seat: str, agent: str | None,
                      kind: str = "work") -> dict[str, Any] | None:
    """Write the order of a new run in *db*, the transaction of the run. An
    error rolls back both. ``None`` and no write when *on* is false. *kind*
    is a word of §4.4. A member start writes ``work``."""
    if not on:
        return None
    row = (await db.execute(text(_INSERT_SQL), {
        "rid": run_id, "tid": task_id, "me": me, "by": ORDERED_BY_MEMBER,
        "seat": seat, "agent": agent, "kind": kind,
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

#: The run of one order. A plain read, before the lock of the run.
_ORDER_RUN_SQL = "SELECT s.run_id FROM pm_agent_run_starts s WHERE s.id = CAST(:oid AS uuid)"

#: The order again, after the lock of its run, with its derived state. FOR
#: SHARE: the claim only reads the order, and a write of the order waits.
_CLAIM_ORDER_SQL = (
    "SELECT s.run_id, s.task_id, s.member_email, s.seat_connection_id,"
    f" {_STATE_SQL} AS state"
    " FROM pm_agent_run_starts s WHERE s.id = CAST(:oid AS uuid) FOR SHARE OF s"
)


def one_starter_clause(user: UserContext) -> str | None:
    """FORGE-5 (§4.9). :data:`ONE_STARTER_SQL` while ``FORGE_ORGS`` holds the
    org of the session, else ``None``, and the list is as before."""
    if not forge_allowed(getattr(user, "organization_id", None)):
        return None
    return ONE_STARTER_SQL


def _order_refused() -> HTTPException:
    return HTTPException(status_code=409, detail={
        "error": CLAIM_START_ORDER_REFUSED, "message": START_ORDER_REFUSED_TEXT})


async def claim_with_order(db: Any, user: UserContext, task_id: str,
                           order_id: str | None) -> None:
    """FORGE-5 (§4.6). The part of ``claim_task`` that reads ``start_order``.

    It does nothing with no order, for a person, with the runs flag off, and
    while ``FORGE_ORGS`` does not hold the org. Else, in the tenant session
    of the claim (FORCE RLS), and before the claim locks the task row:

    1. It reads the run of the order, and locks that run.
    2. It reads the order again with its derived state (:data:`_STATE_SQL`).
    3. 409 ``start_order_refused`` unless the order is of the session member
       (``_member``, never a body value), of *task_id*, and its derived state
       is in :data:`CLAIM_STATES`. An unknown order, and an order of another
       organization, are the same 409.
    4. ``agent_runs.take_seat_run``: a run that still holds the stamp of its
       seat takes the caller's connection and session. Any other run is left
       to the gate of the claim.

    It never writes the order. ``write_order`` writes it, and the Foreman
    writes ``running`` (§4.3)."""
    if (order_id is None or getattr(user, "agent", None) is None
            or not agent_runs.agent_runs_enabled()
            or not forge_allowed(getattr(user, "organization_id", None))):
        return
    oid = _parse_uuid(order_id, "Start order")
    found = (await db.execute(text(_ORDER_RUN_SQL), {"oid": oid})).fetchone()
    if found is None:
        raise _order_refused()
    run = await _lock_run(db, str(found.run_id))
    order = (await db.execute(text(_CLAIM_ORDER_SQL), {"oid": oid})).fetchone()
    if (order is None or str(order.run_id) != str(found.run_id)
            or order.member_email != _member(user) or str(order.task_id) != task_id
            or order.state not in CLAIM_STATES):
        raise _order_refused()
    if order.seat_connection_id is not None:
        await agent_runs.take_seat_run(db, user, run,
                                       seat=str(order.seat_connection_id))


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

#: The newest order of one run: its seat and its CLI. An answer order takes
#: both from here, never from a request body.
_LAST_ORDER_SQL = (
    "SELECT s.seat_connection_id, s.agent FROM pm_agent_run_starts s"
    " WHERE s.run_id = CAST(:rid AS uuid)"
    " ORDER BY s.made_at DESC, s.id LIMIT 1"
)

#: One order of kind ``answer``. The conflict target names the predicate of
#: the unique index ``pm_agent_run_starts_one_open_per_run`` (migration 705).
#: That index reads the STORED state. So a run that still has an open order
#: gets no second one, and the answer gets no 500.
_ANSWER_INSERT_SQL = (
    "INSERT INTO pm_agent_run_starts AS s"
    " (run_id, task_id, member_email, ordered_by, seat_connection_id, agent, kind, state)"
    " VALUES (CAST(:rid AS uuid), CAST(:tid AS uuid), :me, :by, CAST(:seat AS uuid),"
    "         :agent, :kind, 'waiting')"
    f" ON CONFLICT (run_id) WHERE state IN ({_OPEN_STATES_SQL}) DO NOTHING"
    " RETURNING s.id"
)

#: A ``waiting`` order of the run that a read shows as ``cancelled``
#: (:data:`_STATE_SQL`: too old, or its run is closed) gets the stored
#: ``cancelled``. The unique index reads the STORED state, so else a stale
#: order blocks each later answer order. It never touches ``taken``,
#: ``running`` or ``stopping``: that is FORGE-4c.
_STALE_WAITING_SQL = (
    "UPDATE pm_agent_run_starts AS s SET state = 'cancelled', ended_at = clock_timestamp()"
    " WHERE s.run_id = CAST(:rid AS uuid) AND s.state = 'waiting'"
    f" AND ({_STATE_SQL}) = 'cancelled'"
)

#: The writer of one answer of the run. A withdraw reads it.
_ANSWER_WRITER_SQL = (
    "SELECT a.actor, a.actor_via FROM pm_agent_run_activities a"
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
      run's member wrote it and the newest order of the run names a seat,
      one order of kind ``answer`` goes to the same seat and CLI. First, a
      ``waiting`` order that a read shows as ``cancelled`` gets the stored
      ``cancelled``. An open order of the run (by the stored state) makes
      the insert do nothing.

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
    # P2-1: a stale `waiting` order must not block the new order.
    await db.execute(text(_STALE_WAITING_SQL), {"rid": rid})
    made =(await db.execute(text(_ANSWER_INSERT_SQL), {
        "rid": rid, "tid": str(run.task_id), "me": _member(user),
        "by": ORDERED_BY_MEMBER, "seat": str(last.seat_connection_id),
        "agent": last.agent, "kind": KIND_ANSWER,
    })).fetchone()
    if made is None:
        _log.info("forge.answer_order_skipped", run_id=rid, reason="open_order")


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
