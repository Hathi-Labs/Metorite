"""The notice channel: a steer or a pause to a running agent (WS-MCP SW-64).

Spec: ``project-docs/specs/agent_coordination.md`` §3.11.1 "The notice
channel", §5.11 SW-64, §3.12.7 rule 8 and Q22 of §8.2. Task 5462.

    POST /projects/agent-runs/{run_id}/notices   a steer or a pause, by a person
    POST /projects/agent-notices                 the same to each run of a target (EOS-3)

and the writer of the edit notice, ``task_changed`` (EOS-4, task 5464):
:func:`notify_task_changed`, called by each write path of a task's title,
description or epic contract.

This module is the ONE writer of ``pm_agent_run_notices`` (migration
``655_pm_agent_run_notices.sql``, FORCE RLS). It also holds the delivery:
:func:`notices_for` reads the unread notices of the caller's own runs for the
five answers that an agent reads, and :func:`mark_read` reads the thought that
names a notice.

The rules:

* :func:`filters.agent_notices_allowed` is the one reader of
  ``AGENT_NOTICES_ORGS``. Off, the route answers 404 before any read, and no
  answer carries ``notices`` or ``unread_notices``.
* Each route takes its session from ``_tenant_session()``, so the tenant and
  the sender are those of the session, never of the request (R5).
* The order of the checks: the visibility of the run (404 for "no such run"
  and "not yours", so the route never shows that a run exists), the replay,
  the authority (403), the status and the child run (409), and the cap (429).
  A replay comes before the 409 and the cap, as the activity route does, and
  it still passes the visibility and the authority.
* Who may steer (:func:`person_may_steer_sql` and :func:`may_steer`): the
  run's member, the app lead of the task (``authority.LED_SUBTREE_SQL``, only
  with ``APP_LEAD_RUNS_ORGS`` on), and an owner or admin who can see the run
  (Q22). A manager, an assignee alone, a holder of
  ``RELEASE_ADMIN_PERMISSION`` alone and any signed agent get 403. An agent
  writes to another agent through SW-65.
* A pause is a steer with fixed words (:data:`PAUSE_WORDS`). No new run state.
* Delivery goes only to the run's OWN agent: the same member, the same client
  stamp, the same connection and the same MCP session (SW-7). A person never
  receives a notice.

SW-64b (task 5620, §5.11) adds two reads of the table, and no write.
:func:`steer_unread_of` gives a run read and a map node the key
``steer_unread`` (the line "Steer not read"). :func:`unread_bell_sql` and
:func:`unread_bell_still_sql` give step 6 of the sweep the notices that get
ONE bell to their sender. :func:`steer_unread_sql` is the one rule of both.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from acb_common.db import current_tenant
from fastapi import Depends, HTTPException, Response
from gateway.routes.projects.agent_runs import (
    _ENABLED,
    _agent_connection,
    _agent_session,
    _agent_via,
    _clock,
    _load_visible_run,
    _lock_run,
    _member,
    _parse_uuid,
    _refusal,
    lead_runs_param,
    steer_target,
)
from gateway.routes.projects.authority import LED_SUBTREE_SQL
from gateway.routes.projects.core import (
    _tenant_session,
    load_visible_project,
    resolve_visibility,
    router,
    task_visibility_clause,
    wire,
)
from gateway.routes.projects.epic_contract import CONTRACT_PARTS
from gateway.routes.projects.filters import agent_notices_allowed
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

#: The kinds of the table (migration 655). SW-64 writes the first two.
NOTICE_KINDS: tuple[str, ...] = ("steer", "pause", "watch", "request", "task_changed")
#: The kinds that a person posts through the route.
POST_KINDS: tuple[str, ...] = ("steer", "pause")
#: The most characters of a stored body (the CHECK of migration 655).
NOTICE_BODY_MAX = 1000
#: The fixed words of a pause. The server adds them, so an agent always reads
#: the same instruction.
PAUSE_WORDS = "Post waiting on member, then stop."
#: The most characters that a person sends with a pause: the words of the
#: server and one space must still fit.
PAUSE_TEXT_MAX = NOTICE_BODY_MAX - len(PAUSE_WORDS) - 1
#: The cap: at most 10 notices for each run in a rolling 60 minutes, counted
#: under the lock of the run. Only the steers and the pauses of a person count
#: (:data:`_CAP_KINDS_SQL`). An edit notice (EOS-4) never counts.
NOTICE_CAP = 10
NOTICE_WINDOW_S = 3600
#: The most notices on one answer, oldest first.
NOTICES_MAX = 3
#: The run statuses that take a notice. A run that stops or ended gets 409.
NOTICE_STATUSES: frozenset[str] = frozenset({"created", "in_progress", "awaiting"})
#: Q22. The organization roles that may steer any run that they can see. A
#: role from the session, never a permission: ``admin:members:manage`` alone
#: does not steer, and neither does the role manager.
STEER_ROLES: frozenset[str] = frozenset({"owner", "admin"})

#: The keys of an answer that carry the notices.
NOTICES_KEY = "notices"
UNREAD_KEY = "unread_notices"

#: The codes of the refusals.
NOTICE_REFUSED = "notice_refused"
NOTICE_REFUSAL = (
    "Only the member of this run, the app lead of its task, or an owner or admin"
    " can steer this agent."
)
NOTICE_AGENT_REFUSAL = (
    "An agent connection cannot steer a run. A person steers a run."
)
NOTICE_RUN_ENDED = "notice_run_ended"
NOTICE_RUN_ENDED_TEXT = "This run is not running, so it takes no steer."
NOTICE_CHILD_RUN = "notice_child_run"
NOTICE_CHILD_RUN_TEXT = (
    "This run is a sub-agent of another run, and it takes no steer. Steer its"
    " parent run."
)
NOTICE_CAP_CODE = "notice_cap"
NOTICE_CAP_TEXT = (
    f"This run got {NOTICE_CAP} notices in the last hour. Wait, then send again."
)
NOTICE_KEY_REUSED = "notice_key_reused"
NOTICE_KEY_REUSED_TEXT = (
    "Another person used this idempotency key on this run. Send a new key."
)

#: A notice id in the text of a thought, in any case.
_UUID_IN_TEXT = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
#: The most ids that one thought marks read. A thought is short text.
_MARK_MAX = 50


def person_may_steer_sql(run: str) -> str:
    """Who may steer, for a PERSON, in SQL over the run alias *run* (SW-64):
    the run's member, or a lead of the project of the run's task, or of any
    ancestor project. It binds ``:me``, the caller's address in lower case,
    and ``:lead_runs`` (:func:`agent_runs.lead_runs_param`).

    Not :func:`agent_runs.person_may_end_sql`: that text admits an assignee,
    and an assignee may not direct the member's agent (a confused deputy). The
    walk is ``authority.LED_SUBTREE_SQL``, embedded and not copied. The role
    half (Q22) is :func:`holds_steer_role`, from the session.
    """
    return (
        f"(lower({run}.member_email) = :me"
        f" OR (CAST(:lead_runs AS boolean) AND EXISTS (SELECT 1 FROM pm_tasks lt"
        f" WHERE lt.id = {run}.task_id AND lt.project_id IN ({LED_SUBTREE_SQL}))))"
    )


def holds_steer_role(user: UserContext) -> bool:
    """Q22. True for a PERSON with a role of :data:`STEER_ROLES`, from the
    session. A signed agent holds no role here."""
    if getattr(user, "agent", None) is not None:
        return False
    return bool(user.roles & STEER_ROLES)


async def may_steer(db: Any, run: Any, user: UserContext) -> bool:
    """True when *user* may send a notice to *run*, a task run that *user*
    can see. A signed agent never may (SW-65 owns the notices of agents)."""
    if getattr(user, "agent", None) is not None:
        return False
    if holds_steer_role(user):
        return True
    held = (await db.execute(
        text(f"SELECT {person_may_steer_sql('r')} FROM pm_agent_runs r"
             " WHERE r.id = CAST(:rid AS uuid) AND r.task_id IS NOT NULL"),
        {"rid": str(run.id), "me": _member(user), "lead_runs": lead_runs_param(user)},
    )).scalar()
    return bool(held)


class NoticeIn(BaseModel):
    """The body of a notice. The sender, the tenant and the run come from the
    session and the path, never from the body (R5)."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["steer", "pause"]
    body: str | None = Field(None, max_length=NOTICE_BODY_MAX)
    idempotency_key: str = Field(..., min_length=1, max_length=200)


def notice_body(payload: NoticeIn) -> str:
    """The stored text: the steer, or the pause with :data:`PAUSE_WORDS`.
    A steer with no text, and a pause text that leaves no room for the
    words, get 422."""
    said = (payload.body or "").replace("\x00", "").strip()
    if payload.kind == "steer":
        if not said:
            raise HTTPException(status_code=422, detail="A steer needs a body.")
        return said
    if len(said) > PAUSE_TEXT_MAX:
        raise HTTPException(
            status_code=422,
            detail=f"The text of a pause holds at most {PAUSE_TEXT_MAX} characters.")
    return f"{said} {PAUSE_WORDS}" if said else PAUSE_WORDS


#: The notices that count in the cap: the kinds that a person sends, with a
#: person sender. An edit notice (EOS-4) and the kinds of a run sender never
#: count, so an edit cannot use up the steers of a run.
_CAP_KINDS_SQL = (
    " AND kind IN (" + ", ".join(f"'{k}'" for k in POST_KINDS) + ")"
    " AND sender_email IS NOT NULL"
)
_REPLAY_SQL = (
    "SELECT * FROM pm_agent_run_notices"
    " WHERE run_id = CAST(:rid AS uuid) AND idempotency_key = :key"
)
_RECENT_SQL = (
    "SELECT count(*) FROM pm_agent_run_notices"
    " WHERE run_id = CAST(:rid AS uuid)" + _CAP_KINDS_SQL +
    "   AND created_at > CAST(:now AS timestamptz) - make_interval(secs => :window)"
)
_INSERT_SQL = (
    "INSERT INTO pm_agent_run_notices"
    " (run_id, kind, body, sender_email, idempotency_key, created_at)"
    " VALUES (CAST(:rid AS uuid), :kind, :body, :me, :key, CAST(:now AS timestamptz))"
    " RETURNING *"
)


def notice_out(row: Any, sender_name: str | None = None) -> dict[str, Any]:
    """The wire of one notice. ``sender_name`` is the display name of the
    sender at read time, or the address when the member has none."""
    sender = getattr(row, "sender_email", None)
    return {
        "id": str(row.id),
        "run_id": str(row.run_id),
        "kind": row.kind,
        "body": row.body,
        "sender_email": sender,
        "sender_name": sender_name or sender,
        "sender_run_id": wire(getattr(row, "sender_run_id", None)),
        "created_at": wire(row.created_at),
    }


async def _steer_target(db: Any, user: UserContext, run_id: str) -> tuple[Any, str | None]:
    """The task run that the caller steers, and the parent id when *run_id*
    is a child run (:func:`agent_runs.steer_target`, the one module that
    names the child columns). A run that the caller cannot see is 404, also a
    child under such a run."""
    found, parent = await steer_target(db, run_id)
    if not found:
        raise HTTPException(status_code=404, detail="Agent run not found")
    steered = parent or run_id
    await _load_visible_run(db, user, steered)
    return await _lock_run(db, steered), parent


@router.post("/agent-runs/{run_id}/notices", status_code=201, dependencies=_ENABLED)
async def post_agent_notice(
    run_id: str, payload: NoticeIn, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Send one steer or pause to a running agent (SW-64).

    201 with the new notice. 200 with the notice that already holds this
    ``idempotency_key``, and that replay writes nothing and counts nothing.
    404 with the flag off, for a run that the caller cannot see, and for no
    such run. 403 for a caller who may not steer. 409 for a run that is not
    running, and for a child run (the code names its parent). 429 for the
    eleventh notice of a run in one hour.
    """
    if not agent_notices_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")
    run_id = _parse_uuid(run_id, "Agent run")
    body = notice_body(payload)
    me = _member(user)
    async with _tenant_session() as db:
        run, parent = await _steer_target(db, user, run_id)
        old = (None if parent is not None else (await db.execute(
            text(_REPLAY_SQL), {"rid": run_id, "key": payload.idempotency_key},
        )).fetchone())
        if not await may_steer(db, run, user):
            agent = getattr(user, "agent", None) is not None
            raise _refusal(403, NOTICE_REFUSED,
                           NOTICE_AGENT_REFUSAL if agent else NOTICE_REFUSAL)
        if old is not None:
            if str(old.sender_email or "") != me:
                raise _refusal(409, NOTICE_KEY_REUSED, NOTICE_KEY_REUSED_TEXT)
            response.status_code = 200
            return {"notice": notice_out(old), "created": False}
        if parent is not None:
            raise HTTPException(status_code=409, detail={
                "error": NOTICE_CHILD_RUN, "message": NOTICE_CHILD_RUN_TEXT,
                "parent_id": parent})
        if run.status not in NOTICE_STATUSES:
            raise _refusal(409, NOTICE_RUN_ENDED, NOTICE_RUN_ENDED_TEXT)
        now = await _clock(db)
        recent = int((await db.execute(text(_RECENT_SQL), {
            "rid": run_id, "now": now, "window": NOTICE_WINDOW_S})).scalar() or 0)
        if recent >= NOTICE_CAP:
            raise _refusal(429, NOTICE_CAP_CODE, NOTICE_CAP_TEXT)
        row = (await db.execute(text(_INSERT_SQL), {
            "rid": run_id, "kind": payload.kind, "body": body, "me": me,
            "key": payload.idempotency_key, "now": now,
        })).fetchone()
    return {"notice": notice_out(row), "created": True}


# ── One message to many runs (EOS-3, task 5463) ─────────────────────────────

#: The kinds of a target. A lane (SW-67) is not a target yet.
TARGET_KINDS: tuple[str, ...] = ("run", "project", "mine")
#: The keys of ``skipped`` in the answer of the target route.
SKIP_NOT_STEERABLE = "not_steerable"
SKIP_CAPPED = "capped"
SKIP_KEY_REUSED = "key_reused"
SKIP_OVER_LIMIT = "over_limit"
#: The most runs that one call of the target route handles (EOS-3b, task 5756).
#: One call locks and writes at most this many runs in one transaction. A
#: run that has no notice of the key comes first, so a retry with the same
#: key reaches the next runs. ``skipped.over_limit`` counts the rest.
NOTICE_RUNS_MAX = 200


class NoticeTarget(BaseModel):
    """The runs that one message goes to. ``run`` and ``project`` name an
    id. ``mine`` names no id: it is the open runs of the sender's member."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["run", "project", "mine"]
    id: str | None = Field(None, max_length=64)


class TargetNoticeIn(NoticeIn):
    """The body of the target route: :class:`NoticeIn` and a target. The
    sender and the tenant come from the session, never from the body (R5)."""

    target: NoticeTarget


def _candidates_sql(vis: Any, target: str, *, open_runs: bool = True) -> str:
    """The candidates of a target: each OPEN task run that the caller can
    see, with the steer test of a person as a column. The visibility is
    ``core.task_visibility_clause`` and the steer test is
    :func:`person_may_steer_sql`, both embedded and never copied. A child
    run has no task, so ``r.task_id IS NOT NULL`` leaves it out."""
    return (
        f"SELECT r.id, {person_may_steer_sql('r')} AS may_steer"
        "  FROM pm_agent_runs r JOIN pm_tasks t ON t.id = r.task_id"
        " WHERE r.task_id IS NOT NULL AND "
        + ("r.status = ANY(:open)" if open_runs else "NOT (r.status = ANY(:open))") +
        f"   AND {task_visibility_clause(vis, 't')}"
        f"   AND {target}"
        " ORDER BY r.id"
    )


#: The target clauses. A project target is that project only, with no
#: subproject.
_TARGET_SQL: dict[str, str] = {
    "run": "r.id = CAST(:target AS uuid)",
    "project": "t.project_id = CAST(:target AS uuid)",
    "mine": "lower(r.member_email) = :me",
}
#: The lock of the steerable runs, in the order of the id, so two calls never
#: wait on each other in a cycle. Postgres reads the status again after a
#: wait, so a run that ended in the meantime drops out.
#:
#: ``FOR NO KEY UPDATE``, never ``FOR UPDATE`` (EOS-3b, task 5756). A claim
#: that sets ``dispatched_by_run_id`` takes ``FOR KEY SHARE`` on another run
#: for the foreign key, while it holds its own run. ``FOR UPDATE`` on that
#: other run would wait on the claim, and the claim on it: a deadlock (40P01).
#: ``FOR NO KEY UPDATE`` still keeps two notice calls, and the agent writes
#: (``FOR UPDATE``), in line on one run, and it never blocks ``KEY SHARE``.
#: No column of the key changes in this route. Fence: ``TestNoticeLocks`` in
#: ``tests/unit/test_agent_notices_r8.py``.
_LOCK_MANY_SQL = (
    "SELECT id FROM pm_agent_runs"
    " WHERE id = ANY(CAST(:ids AS uuid[])) AND task_id IS NOT NULL"
    "   AND status = ANY(:open)"
    " ORDER BY id FOR NO KEY UPDATE"
)
_REPLAY_MANY_SQL = (
    "SELECT * FROM pm_agent_run_notices"
    " WHERE run_id = ANY(CAST(:ids AS uuid[])) AND idempotency_key = :key"
)
#: The notice of the same sender and key on a run that is no longer open
#: (EOS-3b). A retry returns it. It is a read, and no lock is needed.
_REPLAY_ENDED_SQL = (
    "SELECT n.* FROM pm_agent_run_notices n"
    " WHERE n.run_id = ANY(CAST(:ids AS uuid[])) AND n.idempotency_key = :key"
    "   AND n.sender_email = :me"
    " ORDER BY n.run_id LIMIT :lim"
)
_RECENT_MANY_SQL = (
    "SELECT run_id, count(*) AS n FROM pm_agent_run_notices"
    " WHERE run_id = ANY(CAST(:ids AS uuid[]))" + _CAP_KINDS_SQL +
    "   AND created_at > CAST(:now AS timestamptz) - make_interval(secs => :window)"
    " GROUP BY run_id"
)
_INSERT_MANY_SQL = (
    "INSERT INTO pm_agent_run_notices"
    " (run_id, kind, body, sender_email, idempotency_key, created_at)"
    " SELECT x, :kind, :body, :me, :key, CAST(:now AS timestamptz)"
    "   FROM unnest(CAST(:ids AS uuid[])) AS x"
    " RETURNING *"
)


def _target_id(target: NoticeTarget) -> str | None:
    """The id of *target*, or 422 when the kind and the id do not agree. An
    id that is not a uuid names nothing, so it is 404."""
    if target.kind == "mine":
        if target.id is not None:
            raise HTTPException(status_code=422, detail="The target mine takes no id.")
        return None
    if not target.id:
        raise HTTPException(status_code=422, detail=f"The target {target.kind} needs an id.")
    return _parse_uuid(target.id, "Agent run" if target.kind == "run" else "Project")


@router.post("/agent-notices", dependencies=_ENABLED)
async def post_agent_notices(
    payload: TargetNoticeIn, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Send one steer or pause to each open run of a target (EOS-3).

    The target is one run, a project (that project only, no subproject) or
    ``mine``, the open runs of the sender's member. The server writes one
    notice to each open task run of the target that the sender may steer. For
    each run the rules of :func:`post_agent_notice` apply in its order: the
    replay, then the cap, then the write. A capped run or a reused key skips
    that run only, never the call.

    201 when at least one row was written, else 200. ``notices`` holds each
    written and each replayed notice, with ``created``. ``skipped`` counts
    only open task runs that the sender can see, so a count never shows that
    a hidden run exists. 404 with the flag off, and for a project or a run
    that the sender cannot see. 403 for a signed agent, before any read. One
    call handles :data:`NOTICE_RUNS_MAX` runs at most (EOS-3b): ``over_limit``
    counts the rest, and a retry with the same key reaches them. A retry also
    returns the notice of a run that ended after the first call, for at most
    :data:`NOTICE_RUNS_MAX` ended runs more.
    """
    if not agent_notices_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")
    if getattr(user, "agent", None) is not None:
        raise _refusal(403, NOTICE_REFUSED, NOTICE_AGENT_REFUSAL)
    target_id = _target_id(payload.target)
    body = notice_body(payload)
    me = _member(user)
    key = payload.idempotency_key
    open_ = sorted(NOTICE_STATUSES)
    skipped = {SKIP_NOT_STEERABLE: 0, SKIP_CAPPED: 0, SKIP_KEY_REUSED: 0, SKIP_OVER_LIMIT: 0}
    written: list[Any] = []
    replayed: list[Any] = []
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        if payload.target.kind == "project":
            await load_visible_project(db, vis, str(target_id))
        elif payload.target.kind == "run":
            await _load_visible_run(db, user, str(target_id))
        rows = (await db.execute(
            text(_candidates_sql(vis, _TARGET_SQL[payload.target.kind])),
            {**vis.params, "open": open_, "me": me, "lead_runs": lead_runs_param(user),
             "target": target_id},
        )).fetchall()
        role = holds_steer_role(user)
        steerable = [str(r.id) for r in rows if role or r.may_steer]
        skipped[SKIP_NOT_STEERABLE] = len(rows) - len(steerable)
        # EOS-3b item 1: a run with no notice of this key comes first, and the
        # call handles NOTICE_RUNS_MAX runs at most. A retry then reaches the
        # next ones. A read, with no lock.
        pre: dict[str, Any] = {}
        if steerable:
            pre = {str(r.run_id): r for r in (await db.execute(
                text(_REPLAY_MANY_SQL), {"ids": steerable, "key": key})).fetchall()}
        ordered = ([i for i in steerable if i not in pre]
                   + [i for i in steerable if i in pre])
        kept = ordered[:NOTICE_RUNS_MAX]
        skipped[SKIP_OVER_LIMIT] = len(ordered) - len(kept)
        if kept:
            to_lock = [i for i in kept if i not in pre]
            locked = [str(r.id) for r in (await db.execute(
                text(_LOCK_MANY_SQL), {"ids": to_lock, "open": open_})).fetchall()] \
                if to_lock else []
            now = await _clock(db)
            old = {**pre, **{str(r.run_id): r for r in (await db.execute(
                text(_REPLAY_MANY_SQL), {"ids": locked, "key": key})).fetchall()}}
            recent = {str(r.run_id): int(r.n) for r in (await db.execute(
                text(_RECENT_MANY_SQL),
                {"ids": locked, "now": now, "window": NOTICE_WINDOW_S})).fetchall()}
            fresh: list[str] = []
            for rid in [i for i in kept if i in pre] + locked:
                hit = old.get(rid)
                if hit is not None:
                    if str(hit.sender_email or "") == me:
                        replayed.append(hit)
                    else:
                        skipped[SKIP_KEY_REUSED] += 1
                elif recent.get(rid, 0) >= NOTICE_CAP:
                    skipped[SKIP_CAPPED] += 1
                else:
                    fresh.append(rid)
            if fresh:
                written = list((await db.execute(text(_INSERT_MANY_SQL), {
                    "ids": fresh, "kind": payload.kind, "body": body, "me": me,
                    "key": key, "now": now,
                })).fetchall())
        # EOS-3b item 3: a run that ended after the first call is no target,
        # but a retry returns its notice of this key, and counts it as replayed.
        ended = [str(r.id) for r in (await db.execute(
            text(_candidates_sql(vis, _TARGET_SQL[payload.target.kind], open_runs=False)),
            {**vis.params, "open": open_, "me": me, "lead_runs": lead_runs_param(user),
             "target": target_id},
        )).fetchall()]
        # A run that ended between the two reads is in ``steerable`` too: its
        # notice is already in ``pre``, so it is not returned twice.
        ended = [i for i in ended if i not in set(steerable)]
        if ended:
            replayed.extend((await db.execute(text(_REPLAY_ENDED_SQL), {
                "ids": ended, "key": key, "me": me, "lim": NOTICE_RUNS_MAX})).fetchall())
    response.status_code = 201 if written else 200
    notices = sorted(
        [{**notice_out(r), "created": True} for r in written]
        + [{**notice_out(r), "created": False} for r in replayed],
        key=lambda x: x["run_id"])
    return {"written": len(written), "replayed": len(replayed), "skipped": skipped,
            "notices": notices}


# ── The edit notice (EOS-4, task 5464) ──────────────────────────────────────
#
# A person edits the title, the description or the epic contract of a held
# task. Each write path of those three calls :func:`notify_task_changed` AFTER
# the commit of its edit, and this function writes the notice in a session of
# its own. This is the ONE writer of the kind ``task_changed``.
#
# Why after the commit: the insert takes a key-share lock on the run row for
# its foreign key. An agent write locks the run first and the task second
# (``agent_runs._lock_run``, then ``touch_task``). An insert inside the
# transaction of the edit holds the task and then asks for the run, which is
# the other order, so the two can deadlock and the edit dies (40P01). A person
# is never locked out (D140.2), so the edit must never wait on a run or fail
# because of one. After the commit the session holds no task lock, so no cycle
# exists, and ``lock_timeout`` bounds the wait for the run lock. The price: a
# notice can be lost when the run lock stays busy, when the client leaves
# after the commit, or when the process stops between the commit and the
# notice. A bulk edit also loses the notice of a task whose text committed and
# whose patch then raised ``TaskPatchError`` (the task is reported as failed).
# The edit always stands. The holder learns of a lost notice only when it
# writes with a version that the edit made stale.

_log = get_logger("gateway.projects.agent_notices")

#: The names that the words use, in their fixed order. A name never holds the
#: new text. A change of any part of the contract is the one name
#: ``epic_contract``.
TASK_CHANGED_NAMES: tuple[str, ...] = ("title", "description", "epic_contract")
#: The exact ``field_change`` names of the contract parts
#: (``epic_contract.changed_parts``). No other ``epic_`` name counts.
_CONTRACT_FIELDS: frozenset[str] = frozenset(
    {"epic_contract", *(f"epic_{part}" for part in CONTRACT_PARTS)})
_TASK_CHANGED_LEAD = "The task changed: "
_TASK_CHANGED_TAIL = ". Read it again with get_task_context."
#: The longest wait of the notice for the lock of a run, in milliseconds. The
#: edit has committed, so a wait here only delays the answer.
TASK_CHANGED_LOCK_MS = 1500


def task_changed_names(changed: Any) -> list[str]:
    """The stable names of *changed*, the field names of one edit, in the
    fixed order of :data:`TASK_CHANGED_NAMES`. A field that is not one of the
    three gives no name, so an edit of the due date writes nothing."""
    seen: set[str] = set()
    for field in changed or ():
        name = str(field)
        if name in ("title", "description"):
            seen.add(name)
        elif name in _CONTRACT_FIELDS:
            seen.add("epic_contract")
    return [n for n in TASK_CHANGED_NAMES if n in seen]


def task_changed_words(names: list[str]) -> str:
    """The fixed words of an edit notice for the stable *names*. No new text
    of the task goes in, so a notice cannot relay an injection."""
    return f"{_TASK_CHANGED_LEAD}{', '.join(names)}{_TASK_CHANGED_TAIL}"


def task_changed_names_of(body: str) -> list[str]:
    """The names that an edit notice *body* holds. A body of any other shape
    gives none."""
    if not (body.startswith(_TASK_CHANGED_LEAD) and body.endswith(_TASK_CHANGED_TAIL)):
        return []
    inner = body[len(_TASK_CHANGED_LEAD):-len(_TASK_CHANGED_TAIL)]
    return [n for n in inner.split(", ") if n in TASK_CHANGED_NAMES]


#: The open runs of a task, with the columns that :func:`own_agent` reads. A
#: plain read: it takes no row lock.
_TASK_RUNS_SQL = (
    "SELECT r.id, r.member_email, r.client_via, r.connection_id, r.session_key"
    "  FROM pm_agent_runs r"
    " WHERE r.task_id = CAST(:tid AS uuid) AND r.task_id IS NOT NULL"
    "   AND r.status = ANY(:open)"
    " ORDER BY r.id"
)
#: The unread edit notices of ONE run, locked. At most one for each run holds,
#: because each new one reads the older ones (:func:`_write_task_changed`), so
#: an edit notice never pushes a steer or a pause out of the three that ride
#: an answer. ``delivered_at`` tells a notice that a post already carried. The
#: lock waits for a delivery that has not committed, so the read is current.
_UNREAD_CHANGED_SQL = (
    "SELECT id, body, delivered_at IS NOT NULL AS delivered"
    "  FROM pm_agent_run_notices"
    " WHERE run_id = CAST(:rid AS uuid) AND kind = 'task_changed'"
    "   AND read_at IS NULL"
    " ORDER BY created_at, id"
    " FOR UPDATE"
)
#: The run row, first. The insert of a notice takes this lock for its foreign
#: key, and an agent write takes the run ``FOR UPDATE`` and then touches the
#: notice rows (:func:`mark_read` and the delivery). So the notice session
#: takes the run before any notice row, the same order, and no cycle forms.
#: ``FOR KEY SHARE`` is the lock of the foreign key, and it never blocks
#: another notice session.
_RUN_FIRST_SQL = (
    "SELECT 1 FROM pm_agent_runs WHERE id = CAST(:rid AS uuid)"
    " AND task_id IS NOT NULL FOR KEY SHARE"
)
#: One writer of edit notices for each run at a time (the "one unread" rule).
#: Taken after the run lock and before the notice rows.
_RUN_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"
#: The older edit notices that a new one takes over: the server marks them
#: read, in the transaction of the new notice.
_READ_CHANGED_SQL = (
    "UPDATE pm_agent_run_notices SET read_at = clock_timestamp()"
    " WHERE id = ANY(CAST(:ids AS uuid[])) AND kind = 'task_changed'"
    "   AND read_at IS NULL"
)
#: One row. The sender is NULL: an edit notice has no person sender, so SW-64b
#: never counts it and never sends its bell. The key is new for each row, so
#: a notice never replays.
_INSERT_CHANGED_SQL = (
    "INSERT INTO pm_agent_run_notices"
    " (run_id, kind, body, sender_email, idempotency_key, created_at)"
    " VALUES (CAST(:rid AS uuid), 'task_changed', :body, NULL,"
    "         'task_changed:' || CAST(gen_random_uuid() AS text),"
    "         CAST(:now AS timestamptz))"
)
_LOCK_WAIT_SQL = "SELECT set_config('lock_timeout', :ms, true)"


def task_changed_lock_key(run_id: Any) -> str:
    """The key of the advisory lock of the edit notices of one run."""
    return f"task_changed:{run_id}"


async def _write_task_changed(db: Any, user: UserContext, task_id: str,
                              names: list[str]) -> int:
    """The write of one edit notice, in the session *db*. Returns the number
    of rows written. See :func:`notify_task_changed` for the rules.

    One run holds at most ONE unread edit notice. A new notice names the union
    of the unread ones and the new fields, in the fixed order, and it marks
    the older ones read. A run whose undelivered notice already names each
    field gets nothing. For each run the lock order is the run row, the
    advisory lock of the run, then its notice rows (see :data:`_RUN_FIRST_SQL`).
    Two notice sessions of one run never write at once, and a delivery that
    has not committed is waited for, within the ``lock_timeout`` of the
    session. A busy lock loses the notice and never the edit."""
    runs = (await db.execute(
        text(_TASK_RUNS_SQL), {"tid": str(task_id), "open": sorted(NOTICE_STATUSES)},
    )).fetchall()
    ids = [str(r.id) for r in runs if not own_agent(r, user)]
    if not ids:
        return 0
    written = 0
    for run_id in ids:
        # The order is the run, then the advisory lock, then the notice rows.
        # A run that ended and was deleted in the meantime has no row.
        if (await db.execute(text(_RUN_FIRST_SQL), {"rid": run_id})).first() is None:
            continue
        await db.execute(text(_RUN_LOCK_SQL), {"k": task_changed_lock_key(run_id)})
        older = (await db.execute(text(_UNREAD_CHANGED_SQL), {"rid": run_id})).fetchall()
        waiting: set[str] = set()
        every: set[str] = set(names)
        for row in older:
            held = set(task_changed_names_of(row.body))
            every |= held
            if not row.delivered:
                waiting |= held
        if older and set(names) <= waiting:
            continue
        if older:
            await db.execute(text(_READ_CHANGED_SQL), {"ids": [str(r.id) for r in older]})
        await db.execute(text(_INSERT_CHANGED_SQL), {
            "rid": run_id, "now": await _clock(db),
            "body": task_changed_words([n for n in TASK_CHANGED_NAMES if n in every])})
        written += 1
    return written


async def notify_task_changed(user: UserContext, edits: Any) -> int:
    """Write the edit notices of committed edits of held tasks (EOS-4).
    Returns the number of rows written. Call it AFTER the commit of the edit,
    never inside its transaction (see the note above).

    *edits* is a list of ``(task_id, changed)``. *changed* holds the field
    names that moved, as the ``field_change`` activity names them. Only
    ``title``, ``description`` and the parts of the contract count. A task
    gets no notice for any of these:

    * ``AGENT_NOTICES_ORGS`` does not hold the org of the session. This is
      checked first, so a flag-off call opens no session and reads no row.
    * No field of *changed* is one of the three.
    * The task has no open run (:data:`NOTICE_STATUSES`).
    * *user* is the OWN agent of the run (:func:`own_agent`): the holder
      never hears of its own edit.
    * The run holds an edit notice that no answer carried yet, and it names
      each field.

    Each task gets a session and a commit of its own. A bulk call then never
    holds the key-share lock of one run while it asks for another, so it
    cannot deadlock with the fan steer of EOS-3, which locks its runs in the
    order of the id. An edit notice never counts in the steer cap
    (:data:`NOTICE_CAP`). Any error is logged and swallowed: the edit has
    committed, and a notice that fails is lost, never the edit. The words are
    fixed (:func:`task_changed_words`). The sender is NULL.
    """
    todo = [(str(t), task_changed_names(c)) for t, c in edits]
    todo = [(t, names) for t, names in todo if names]
    if not todo or not agent_notices_allowed(getattr(user, "organization_id", None)):
        return 0
    written = 0
    for task_id, names in todo:
        try:
            async with _tenant_session() as db:
                await db.execute(text(_LOCK_WAIT_SQL), {"ms": f"{TASK_CHANGED_LOCK_MS}ms"})
                written += await _write_task_changed(db, user, task_id, names)
        except Exception as exc:  # the edit has committed: log, never raise
            _log.warning("agent_notices.task_changed_lost", task_id=task_id,
                         error=type(exc).__name__)
    return written


# ── Delivery (SW-64, §3.11.1 "Delivery") ────────────────────────────────────


def own_agent(run: Any, user: UserContext) -> bool:
    """True when *user* is the run's OWN agent: a signed agent of the same
    member, the same client stamp and the same connection (SW-13b), in the
    MCP session of the run (SW-7). A run with no session key belongs to each
    session of its connection, as the claim reads it. A person is never the
    agent of a run. An agent with a malformed client stamp is False, never a
    403, so a GET of runs keeps its status with the flag on."""
    if getattr(user, "agent", None) is None:
        return False
    try:
        via = _agent_via(user)
    except HTTPException:
        # A malformed client stamp owns no run. A read gives no notice and
        # keeps its status: only the write routes refuse with 403.
        return False
    if str(getattr(run, "member_email", "") or "").strip().lower() != _member(user):
        return False
    if getattr(run, "client_via", None) != via:
        return False
    connection = getattr(run, "connection_id", None)
    if connection is None or str(connection).lower() != str(_agent_connection(user)).lower():
        return False
    key = getattr(run, "session_key", None)
    return key is None or key == _agent_session(user)


#: The unread notices of a list of runs: at most :data:`NOTICES_MAX` for each
#: run, oldest first, with the count of all unread notices of the run. The
#: name of a sender comes from app_user at read time, in the same org.
_UNREAD_SQL = (
    "SELECT n.*, coalesce(u.display_name, n.sender_email) AS sender_name"
    "  FROM (SELECT x.*,"
    "          row_number() OVER (PARTITION BY x.run_id ORDER BY x.created_at, x.id) AS rn,"
    "          count(*) OVER (PARTITION BY x.run_id) AS unread"
    "          FROM pm_agent_run_notices x"
    "         WHERE x.run_id = ANY(CAST(:ids AS uuid[])) AND x.read_at IS NULL) n"
    "  LEFT JOIN LATERAL (SELECT a.display_name FROM app_user a"
    "                      WHERE lower(a.email) = n.sender_email"
    "                        AND a.organization_id = n.organization_id"
    "                      LIMIT 1) u ON true"
    f" WHERE n.rn <= {NOTICES_MAX}"
    " ORDER BY n.run_id, n.created_at, n.id"
)
#: The first delivery of each notice that an answer holds.
_DELIVERED_SQL = (
    "UPDATE pm_agent_run_notices SET delivered_at = clock_timestamp()"
    " WHERE id = ANY(CAST(:ids AS uuid[])) AND delivered_at IS NULL"
)


async def notices_for(db: Any, user: UserContext,
                      runs: list[Any]) -> dict[str, tuple[list[dict[str, Any]], int]] | None:
    """The unread notices of each run of *runs* whose OWN agent *user* is,
    by run id: ``(notices, unread)``. ``None`` while the flag is off for the
    org of the session, so the caller adds no key and the wire is unchanged.

    One read for the list. A second write stamps ``delivered_at`` only when
    the answer holds a notice that no answer held before. The row of a
    notice stays unread, so it rides each answer until a thought reads it."""
    if not agent_notices_allowed(getattr(user, "organization_id", None)):
        return None
    mine = [str(r.id) for r in runs if own_agent(r, user)]
    if not mine:
        return {}
    out: dict[str, tuple[list[dict[str, Any]], int]] = {i: ([], 0) for i in mine}
    rows = (await db.execute(text(_UNREAD_SQL), {"ids": mine})).fetchall()
    fresh: list[str] = []
    for row in rows:
        key = str(row.run_id)
        shown, _ = out[key]
        shown.append(notice_out(row, row.sender_name))
        out[key] = (shown, int(row.unread))
        if row.delivered_at is None:
            fresh.append(str(row.id))
    if fresh:
        await db.execute(text(_DELIVERED_SQL), {"ids": fresh})
    return out


async def notices_of_run(db: Any, user: UserContext, run: Any) -> list[dict[str, Any]] | None:
    """The notices of one run for an answer, or ``None``: the answer then has
    no key. ``[]`` when the flag is on and the run is the caller's own with
    no unread notice."""
    found = await notices_for(db, user, [run])
    if found is None or str(run.id) not in found:
        return None
    return found[str(run.id)][0]


#: The columns of a run that :func:`own_agent` reads, for an answer that holds
#: only the id of the run (the claim).
_OWNER_SQL = (
    "SELECT r.id, r.member_email, r.client_via, r.connection_id, r.session_key"
    "  FROM pm_agent_runs r WHERE r.id = CAST(:rid AS uuid) AND r.task_id IS NOT NULL"
)


async def notices_of_run_id(db: Any, user: UserContext,
                            run_id: str) -> list[dict[str, Any]] | None:
    """:func:`notices_of_run` for a run that the answer names by id only.
    No read while the flag is off."""
    if not agent_notices_allowed(getattr(user, "organization_id", None)):
        return None
    run = (await db.execute(text(_OWNER_SQL), {"rid": run_id})).fetchone()
    return None if run is None else await notices_of_run(db, user, run)


_MARK_SQL = (
    "UPDATE pm_agent_run_notices"
    "   SET read_at = clock_timestamp(), delivered_at = coalesce(delivered_at, clock_timestamp())"
    " WHERE run_id = CAST(:rid AS uuid) AND read_at IS NULL"
    "   AND id = ANY(CAST(:ids AS uuid[]))"
)


async def mark_read(db: Any, run: Any, user: UserContext, kind: str, body: str | None) -> None:
    """A thought of the run's OWN agent that holds the full id of a notice,
    in any case, reads it (§3.11.1 "Reading"). Only the notices of that run.
    In the transaction of the thought, before the answer reads the notices,
    so a read notice does not ride the answer of the thought itself."""
    if kind != "thought" or not body:
        return
    if not agent_notices_allowed(getattr(user, "organization_id", None)):
        return
    if not own_agent(run, user):
        return
    ids = list(dict.fromkeys(m.lower() for m in _UUID_IN_TEXT.findall(body)))[:_MARK_MAX]
    if ids:
        await db.execute(text(_MARK_SQL), {"rid": str(run.id), "ids": ids})


# ── "Steer not read" and one bell to the sender (SW-64b, task 5620) ─────────
#
# A derived field and one bell. No table, no column and no loop: the line is a
# read of this table, and the bell is step 6 of the SW-10a sweep tick
# (``gateway/agent_run_sweep.py``). This module keeps the SQL of the table.

#: SW-64b. The kinds that count: the ones that a person sends. ``watch``,
#: ``request`` and ``task_changed`` never count, and a row with no
#: ``sender_email`` (a run sender) never counts.
STEER_UNREAD_KINDS: tuple[str, ...] = POST_KINDS
#: SW-64b. The age in seconds of an unread steer before the line shows and the
#: bell goes, by the clock of the database.
STEER_UNREAD_AFTER_S = 600
#: SW-64b. The key of a run read and of a map session node. Absent while
#: ``AGENT_NOTICES_ORGS`` does not hold the bound org.
STEER_UNREAD_KEY = "steer_unread"
#: SW-64b. The meta key of the marker row of a bell on the task timeline.
UNREAD_BELL_META_KEY = "agent_notice_unread"
#: SW-64b. The most notices that one org bells in one tick, the oldest first.
UNREAD_BELL_MAX = 200


def steer_unread_sql(n: str, r: str) -> str:
    """The ONE rule of a counted notice, in SQL over the notice alias *n* and
    the run alias *r* (SW-64b): a steer or a pause from a person, not read,
    at least :data:`STEER_UNREAD_AFTER_S` seconds old by the database clock,
    on a task run of the same org whose status is in
    :data:`NOTICE_STATUSES`. A run that stops, ends or is deleted ends it."""
    kinds = ", ".join(f"'{k}'" for k in STEER_UNREAD_KINDS)
    statuses = ", ".join(f"'{s}'" for s in sorted(NOTICE_STATUSES))
    return (
        f"{r}.id = {n}.run_id AND {r}.organization_id = {n}.organization_id"
        f" AND {r}.task_id IS NOT NULL AND {r}.status IN ({statuses})"
        f" AND {n}.kind IN ({kinds}) AND {n}.sender_email IS NOT NULL"
        f" AND {n}.read_at IS NULL"
        f" AND {n}.created_at <= now() - make_interval(secs => {STEER_UNREAD_AFTER_S})"
    )


#: SW-64b. The count and the oldest ``created_at`` of the counted notices of
#: each run of a list. One query for the list.
_STEER_UNREAD_SQL = (
    "SELECT n.run_id, count(*) AS unread, min(n.created_at) AS oldest_at"
    "  FROM pm_agent_run_notices n, pm_agent_runs r"
    " WHERE n.run_id = ANY(CAST(:ids AS uuid[]))"
    f"  AND {steer_unread_sql('n', 'r')}"
    " GROUP BY n.run_id"
)


#: FORGE-STEER. The newest steer of one sender on each run of a list.
_NEWEST_STEER_SQL = (
    "SELECT DISTINCT ON (run_id) run_id, id, created_at,"
    "       (read_at IS NOT NULL OR delivered_at IS NOT NULL) AS was_read"
    "  FROM pm_agent_run_notices"
    " WHERE run_id = ANY(CAST(:ids AS uuid[]))"
    "   AND kind = 'steer' AND sender_email = :me"
    " ORDER BY run_id, created_at DESC, id DESC"
)


def steer_unread_on() -> bool:
    """True when ``AGENT_NOTICES_ORGS`` holds the bound tenant of the session.
    The org is the one of the session, never request input (R5)."""
    return agent_notices_allowed(current_tenant())


async def newest_steers_of(db: Any, run_ids: list[str],
                           sender: str) -> dict[str, list[dict[str, Any]]]:
    """``{run_id: [steer]}``: the newest steer of *sender* on each run of
    *run_ids*, with its state (FORGE-STEER). ``read`` is True when a post of
    the agent carried it or a thought named it. It holds no body and no other
    sender. The caller read each run through the visibility of the viewer and
    checked that the viewer is the run's member."""
    if not run_ids:
        return {}
    rows = (await db.execute(text(_NEWEST_STEER_SQL),
                             {"ids": run_ids, "me": sender})).fetchall()
    return {str(r.run_id): [{"id": str(r.id), "created_at": wire(r.created_at),
                             "read": bool(r.was_read)}] for r in rows}


async def steer_unread_of(db: Any, run_ids: list[str]) -> dict[str, dict[str, Any]] | None:
    """``{run_id: {"count", "oldest_at"}}`` for each run of *run_ids*, or
    ``None`` while the flag is off for the bound org, so the caller adds no
    key. The caller read each run through the visibility of the viewer, so
    the line adds no visibility. It holds no body and no sender name."""
    if not steer_unread_on():
        return None
    out: dict[str, dict[str, Any]] = {
        str(i): {"count": 0, "oldest_at": None} for i in run_ids}
    if not out:
        return out
    rows = (await db.execute(text(_STEER_UNREAD_SQL), {"ids": list(out)})).fetchall()
    for row in rows:
        out[str(row.run_id)] = {"count": int(row.unread), "oldest_at": wire(row.oldest_at)}
    return out


def _bell_marked_sql(actor: str) -> str:
    """True in SQL when the notice ``n`` already has the marker of its bell:
    ONE ``system`` row on the task timeline by *actor*, with the notice id in
    its meta. A marker row is never a run activity, so it moves no clock of
    the run."""
    return (
        "EXISTS (SELECT 1 FROM pm_activities ma"
        " WHERE ma.task_id = r.task_id AND ma.type = 'system'"
        f"   AND ma.created_by = '{actor}'"
        f"   AND ma.meta ->> '{UNREAD_BELL_META_KEY}' = 'true'"
        "   AND ma.meta ->> 'agent_notice_id' = CAST(n.id AS text))"
    )


def unread_bell_sql(actor: str) -> str:
    """Step 6 of the sweep (SW-64b). The counted notices of the bound org with
    no marker yet, the oldest first. Binds ``:n``."""
    return (
        "SELECT n.id, n.run_id, n.sender_email, r.task_id, r.client_via,"
        "       extract(epoch FROM now() - n.created_at) AS age_s"
        "  FROM pm_agent_run_notices n, pm_agent_runs r"
        f" WHERE {steer_unread_sql('n', 'r')}"
        f"   AND NOT {_bell_marked_sql(actor)}"
        " ORDER BY n.created_at, n.id"
        " LIMIT :n"
    )


def unread_bell_still_sql(actor: str) -> str:
    """Under the lock of the notice: it still counts, and no marker exists
    yet. Binds ``:nid``."""
    return (
        "SELECT n.id FROM pm_agent_run_notices n, pm_agent_runs r"
        " WHERE n.id = CAST(:nid AS uuid)"
        f"  AND {steer_unread_sql('n', 'r')}"
        f"  AND NOT {_bell_marked_sql(actor)}"
    )


def unread_bell_lock_key(notice_id: Any) -> str:
    """The key of the advisory lock of the bell of one notice."""
    return f"agent_notice_unread:{notice_id}"


__all__ = [
    "NOTICES_KEY",
    "NOTICES_MAX",
    "NOTICE_KINDS",
    "PAUSE_WORDS",
    "STEER_UNREAD_AFTER_S",
    "STEER_UNREAD_KEY",
    "STEER_UNREAD_KINDS",
    "TASK_CHANGED_NAMES",
    "UNREAD_BELL_META_KEY",
    "UNREAD_KEY",
    "holds_steer_role",
    "mark_read",
    "may_steer",
    "notices_for",
    "notices_of_run",
    "notices_of_run_id",
    "notify_task_changed",
    "own_agent",
    "person_may_steer_sql",
    "post_agent_notice",
    "post_agent_notices",
    "steer_unread_of",
    "steer_unread_on",
    "steer_unread_sql",
    "task_changed_names",
    "task_changed_words",
    "unread_bell_lock_key",
    "unread_bell_sql",
    "unread_bell_still_sql",
]
