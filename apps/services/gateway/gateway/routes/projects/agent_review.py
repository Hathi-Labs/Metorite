"""Projects · a person accepts agent work before it is done (WS-MCP SW-18a
and SW-18b, Metorite task 349).

Spec: ``project-docs/specs/agent_coordination.md`` SW-18a and SW-18b.

    POST /projects/tasks/{id}/agent-review   → a person approves the work,
                                               or asks for changes (SW-18b)

**The setting** is two keys of the policy store of SW-94 (owner, 2026-11-26):
``review_required`` (default false) and ``review_reviewer`` (a member's email,
or null for a lead). ``POST /agent-policies`` is the one writer, with its
writer rules: a lead of the project or of an ancestor for a project row, and
an org admin for any row. :func:`needs_review` and :func:`reviewer_for` read
them through ``agent_policies.policy_for``, the one reader. It walks the
task's project, each parent, the organization, then the default, on the one
project-tree walk (``agent_guidance.project_chains``). So a parent's row
reaches a child project, and an org row reaches every project. While
``AGENT_POLICY_ORGS`` does not name the org, the store gives the default,
false, so nothing redirects.

**The redirect.** When a SIGNED agent (``UserContext.agent``) moves a task
that needs review into a ``done`` lane, the move lands in the review lane of the
task's own status set instead (:func:`review_lane`), and the task records the
reviewer and the time (``pm_tasks.agent_reviewer``,
``pm_tasks.agent_review_requested_at``). A person's move is never redirected.
Two doors call :func:`redirect_for`: the PATCH of a task (``tasks.py``, which
serves ``set_task_status``, ``update_task`` and ``update_tasks``) and the report
of a Check (``checks.py``). Two more doors on the MCP edge move a status, and
neither gives done. ``move_tasks`` refuses a signed agent's landing in done
and a move out of a reviewed project (:func:`refuse_agent_move`,
:func:`refuse_agent_move_out`). ``release_task`` moves the task only to a
review lane, a To Do lane or the lane that its claim left, and never to a
closing lane (``core.lane_like``). Such a move ends a wait (below), so the
next done of the agent is redirected again.

**The review lane.** The first status of category ``in_progress`` in the
task's own status set with a word of its name that starts with ``review`` in
any case, in lane order (``core.status_order_sql``). "In review" and "Code
review" match, and "Preview" does not. It is the one word-start rule of RA-3
(``analytics_waiting.review_lane_sql``), and ``core.pick_lane`` of
``release_task`` holds the same rule. This is the convention that the MCP
routine already teaches (``agent_edge/prompts.py``). With no such lane the
setting does nothing: the agent's done goes to done as before, and the answer
says so.

**The approve.** On the approve route, the named reviewer, or a lead of the
project or of an ancestor, approves (``authority.assert_may_approve_agent_work``).
Every other caller of THIS ROUTE gets 403. A signed agent and a run with no
person present get 403 before any read. The approve clears the wait in ONE
conditional UPDATE, so a second approve finds nothing to approve (409). Then
it moves the task to the first ``done`` lane of its set and closes the open
agent run of the task (``agent_runs.close_reviewed_run``), in the same
transaction. Each decision also marks read the ``agent_review`` bell rows of
the task, for every recipient (:func:`close_review_bells`, SW-18d). The 403 guards this route only: a person who can write the task
can also end the wait by a status move (the next paragraph).

**The request for changes (SW-18b).** The same route with the decision
``request_changes`` and a ``comment``. The same people decide. It clears the
wait, moves the task to the work lane of its set (:func:`work_lane`, never a
review lane), and wakes the agent: the comment becomes a member ``prompt`` on
the run of G1 (``agent_runs.lock_review_run``), so the run reads
``needs_agent`` ``answered``. ``agent_runs.review_wake_skip`` holds the G2
table: a state where the prompt would answer an open question, or where the
status machine takes no prompt, refuses with 409, and nothing changes. A
state with no run to wake moves the task and keeps the comment as a task
comment. It adds no table and no column.

**A wait ends on any other move.** A status move through
``core.apply_status_transition`` that is not the redirect clears the wait: the
PATCH, Mark done, the bulk edit and workflows. So a person who can write the
task and moves it by hand, to done or back to work, decides the review too,
also when that person is not the reviewer or a lead. An agent ends a wait
only by a move to another open lane or by ``release_task``, and neither gives
done. Whether the PATCH refuses the done of such a person on a waiting task
is an open choice of the owner, before ``AGENT_POLICY_ORGS`` names an org
(spec SW-18a, "Who decides"). A write that sets ``status_id`` directly (a
move across projects with two status sets, a remap of the status set, the
delete of a status) ends a wait that it leaves out of the review lane, and
keeps a wait that stays in it (:func:`end_waits_out_of_lane`, SW-18e).

Dark twice: while ``agent_review_enabled`` is off (``agent_oauth.agent_review_enabled``,
the one reader), the approve answers 404 and :func:`redirect_for` returns None.
While ``AGENT_POLICY_ORGS`` does not name the org, the setting reads false.
Fence: ``tests/unit/test_pm_agent_review_r8.py``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from acb_auth.agent_oauth import agent_review_enabled
from acb_common.no_person import NO_PERSON_PRESENT, NO_PERSON_TEXT, no_person_present
from fastapi import Depends, Header, HTTPException
from gateway.routes.projects.authority import (
    app_owner,
    assert_may_approve_agent_work,
    may_approve_agent_work,
)
from gateway.routes.projects.core import (
    CLOSING_CATEGORIES,
    COMPLETED_CATEGORY,
    STARTED_CATEGORY,
    TaskModel,
    _tenant_session,
    actor,
    apply_status_transition,
    assert_task_project_open,
    emit,
    load_default_status,
    load_visible_task,
    record_activity,
    require_precondition,
    require_row,
    resolve_visibility,
    resolve_visibility_for,
    router,
    row_to_dict,
    status_order_sql,
    status_owner_id,
    transient_as_409,
    wire,
)
from gateway.routes.projects.filters import (
    BOUND_ORG_SQL,
    agent_runs_enabled,
    task_closed_sql,
)
from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import text

#: The outcome of an agent's done while the setting is on: the move landed in
#: the review lane, or the set has no review lane and the move went to done.
OUTCOME_REVIEW_REQUESTED = "review_requested"
OUTCOME_NO_REVIEW_LANE = "no_review_lane"

#: The words of each outcome, for the answer of the PATCH.
REVIEW_REQUESTED_NOTE = (
    "This project needs a person to accept agent work. The task waits in its "
    "review status until the reviewer or a project lead approves it."
)
NO_REVIEW_LANE_NOTE = (
    "This project needs a person to accept agent work, but its statuses have no "
    "in progress status whose name says review. So the task moved to done. Add "
    "such a status to make the review work."
)

#: The detail codes of the approve.
NOT_WAITING = "not_waiting"
NO_DONE_STATUS = "no_done_status"
#: SW-18e (task 5932). The 409 of an approve of an archived task. A request
#: for changes refuses it too, with :data:`TASK_CLOSED`.
TASK_ARCHIVED = "task_archived"
APPROVE_ARCHIVED_TEXT = (
    "This task is archived, so nobody decides its review. Restore the task "
    "first, then decide."
)
#: The 403 of a signed agent on the approve.
AGENT_REFUSED = "A person decides this. An agent connection cannot."

#: The two keys of the policy store that hold the setting (SW-94 REGISTRY).
REVIEW_KEY = "review_required"
REVIEWER_KEY = "review_reviewer"

#: The body of the system line of a request, and of an approve.
REQUESTED_BODY = "The agent's work waits for review."
APPROVED_BODY = "A person approved the agent's work."

# ── SW-18b: the request for changes ─────────────────────────────────────────

#: The two decisions of the route.
DECISION_APPROVE = "approve"
DECISION_REQUEST_CHANGES = "request_changes"
#: The longest comment of a request for changes, after the clean.
MAX_CHANGES_COMMENT = 4_000
#: The first line of the prompt to the agent. The comment follows after one
#: blank line. The agent reads the whole body as ``untrusted_text``.
CHANGES_PROMPT = (
    "A reviewer asked for changes before this task is done. Make them, then set "
    "the task to done again. The reviewer wrote:"
)
#: The body of the system line of a request for changes.
CHANGES_BODY = "A reviewer asked for changes to the agent's work."
#: The ``wake_skipped`` codes that the route sets itself. The run codes of G2
#: are in ``agent_runs`` (``REVIEW_*``), beside the read of the run.
WAKE_RUNS_OFF = "runs_off"
WAKE_NO_RUN = "no_run"
#: The 409 codes of a request for changes on the task.
TASK_CLOSED = "task_closed"
NO_WORK_LANE = "no_work_lane"
#: The next step of the reviewer for each 409 of a request for changes. The
#: keys are the codes. A text holds no input.
CHANGES_REFUSALS: dict[str, str] = {
    TASK_CLOSED: (
        "This task is done, cancelled or archived, so it cannot go back to work. "
        "Restore an archived task first, then ask again. Else approve the work, or "
        "move the task by hand and write a comment for the agent."
    ),
    NO_WORK_LANE: (
        "The statuses of this task have no in progress status that is not a review "
        "status. Ask a lead to add one, then ask again."
    ),
    "run_queued": (
        "The agent has not picked up its run yet. Wait until the run changes status, "
        "then ask again."
    ),
    "run_stopping": (
        "The agent run is stopping. Wait until the run changes status, then ask again."
    ),
    "question_open": (
        "The agent waits for an answer to its question. Answer the question on the "
        "agent run first, then ask again."
    ),
    "archive_pending": (
        "The agent asked to archive this task. Ask the member of the run to decline "
        "the request, or wait until it expires. Then ask again."
    ),
}


def _changes_refused(code: str) -> HTTPException:
    """The 409 of a request for changes: the code and the next step."""
    return HTTPException(status_code=409, detail={
        "error": code, "message": CHANGES_REFUSALS[code],
    })


def review_on() -> bool:
    """The flag ``agent_review_enabled`` (default OFF, SW-18a), through its one
    reader ``agent_oauth.agent_review_enabled``."""
    return agent_review_enabled()


async def require_review() -> None:
    """404 while the review flag is off. A route dependency, so it answers
    before the body is read, as ``checks.require_checks`` does."""
    if not review_on():
        raise HTTPException(status_code=404, detail="Not Found")


def _refuse_agent_or_absent_person(user: UserContext) -> None:
    """A person approves. A signed agent gets 403, and so does a run with no
    person present (AUTO-7a), before any read. ``POST /agent-policies``
    refuses a signed agent itself (SW-94)."""
    if getattr(user, "agent", None) is not None:
        raise HTTPException(status_code=403, detail=AGENT_REFUSED)
    if no_person_present():
        raise HTTPException(status_code=403, detail={
            "error": NO_PERSON_PRESENT, "message": NO_PERSON_TEXT,
        })


def _uuid_or_none(value: Any) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError):
        return None


def _field(row: Any, name: str) -> Any:
    return row.get(name) if isinstance(row, dict) else getattr(row, name, None)


# ── The setting, read from the policy store ─────────────────────────────────


def _as_landed(task: Any, project_id: Any) -> dict[str, Any]:
    """*task* as it would be in *project_id*: the fields that ``policy_for``
    reads, with the project changed."""
    return {
        "organization_id": _field(task, "organization_id"),
        "project_id": str(project_id),
        "risk_tier": _field(task, "risk_tier"),
    }


async def _policy(db: Any, subject: Any, key: str) -> Any:
    """``agent_policies.policy_for``, the one reader of the store."""
    # Imported here: `agent_policies` imports `agent_guidance`, which imports
    # the projects package, and the package imports this module through
    # `tasks.py`. A module import would make a cycle.
    from gateway.routes.agent_policies import policy_for

    return (await policy_for(db, subject, key)).value


async def needs_review(db: Any, task: Any, *, project_id: Any = None) -> bool:
    """True when the policy ``review_required`` holds for *task*, a row of
    ``pm_tasks``, or for *task* in *project_id* when the caller gives it.

    The one read of the setting. ``agent_policies.policy_for`` walks the
    project, each parent, the organization and the default. It gives the
    default (false) while ``AGENT_POLICY_ORGS`` does not name the org. The
    tenant comes from the row or the session, never from request input (R5).
    """
    subject = task if project_id is None else _as_landed(task, project_id)
    return await _policy(db, subject, REVIEW_KEY) is True


async def reviewer_for(db: Any, task: Any) -> str | None:
    """The reviewer of agent work on *task*: the policy ``review_reviewer``,
    or ``None`` for a lead.

    A reviewer who is not an active member of the tenant, or who cannot open
    the task's project, is ``None`` too, so a lead decides. The store checks
    only the shape of the email, because an org row names no project.
    """
    value = await _policy(db, task, REVIEWER_KEY)
    reviewer = str(value or "").strip().lower() or None
    if reviewer is None:
        return None
    if not await _reviewer_sees(db, reviewer, str(_field(task, "project_id"))):
        return None
    return reviewer


async def _reviewer_sees(db: Any, reviewer: str, project_id: str) -> bool:
    """True when *reviewer* is an active member of this tenant who opens the
    project. The visibility of ``core.resolve_visibility_for``, the seam that
    the bell reads for a person who is not the caller."""
    vis = await resolve_visibility_for(db, reviewer)
    if not vis.organization_id:
        return False
    row = (await db.execute(
        text(
            "SELECT 1 FROM pm_projects p WHERE p.id = CAST(:pid AS uuid)"
            " AND p.organization_id = CAST(:vis_org AS uuid)"
            f" AND {vis.project_clause('p.id')} LIMIT 1"
        ),
        {"pid": project_id, **vis.params},
    )).fetchone()
    return row is not None


# ── The review lane ─────────────────────────────────────────────────────────

def _review_lane_sql() -> str:
    """The first review lane of one status set, in lane order.

    The lane rule is the one word-start rule of RA-3
    (``analytics_waiting.review_lane_sql``): "In review" and "Code review"
    match, and "Preview" does not. ``core.pick_lane`` is its Python twin for
    ``release_task``. The SQL binds ``:owner`` and ``:started_cat``.
    """
    # Imported here: `analytics_waiting` imports `agent_runs`, which imports
    # `tasks`, and `tasks` imports this module. A module import makes a cycle.
    from gateway.routes.projects.analytics_waiting import review_lane_sql

    return (
        "SELECT s.* FROM pm_task_statuses s"
        " WHERE s.project_id = CAST(:owner AS uuid)"
        f" AND {review_lane_sql('s')}"
        f" ORDER BY {status_order_sql('s')} LIMIT 1"
    )


async def review_lane_of_set(db: Any, owner_id: str) -> Any | None:
    """The review lane of the status set that *owner_id* owns, or ``None``."""
    return (await db.execute(text(_review_lane_sql()), {
        "owner": owner_id, "started_cat": STARTED_CATEGORY,
    })).fetchone()


async def review_lane(db: Any, task: Any) -> Any | None:
    """The review lane of the task's own status set, or ``None``."""
    return await review_lane_of_set(db, await status_owner_id(db, str(task.project_id)))


def _work_lane_sql() -> str:
    """The first work lane of one status set, in lane order (SW-18b, G3): a
    status of category ``in_progress`` whose name fails the review rule of
    RA-3. So a request for changes never sends a task to a second review
    lane. The SQL binds ``:owner`` and ``:started_cat``."""
    # Imported here for the reason of `_review_lane_sql`.
    from gateway.routes.projects.analytics_waiting import review_lane_sql

    return (
        "SELECT s.* FROM pm_task_statuses s"
        " WHERE s.project_id = CAST(:owner AS uuid)"
        "   AND s.category = :started_cat"
        f"  AND NOT {review_lane_sql('s')}"
        f" ORDER BY {status_order_sql('s')} LIMIT 1"
    )


async def work_lane(db: Any, task: Any) -> Any | None:
    """The work lane of the task's own status set, or ``None`` (SW-18b, G3).
    No fall back to a To Do lane: a later claim moves a To Do task into the
    first ``in_progress`` lane, which on such a set is the review lane."""
    owner = await status_owner_id(db, str(task.project_id))
    return (await db.execute(text(_work_lane_sql()), {
        "owner": owner, "started_cat": STARTED_CATEGORY,
    })).fetchone()


# ── The redirect of an agent's done ─────────────────────────────────────────


@dataclass(frozen=True)
class Redirect:
    """An agent's done under the setting. ``lane`` is the review lane, or
    ``None`` when the set has none and the move goes to done."""

    lane: Any | None
    reviewer: str | None

    @property
    def outcome(self) -> str:
        return OUTCOME_REVIEW_REQUESTED if self.lane is not None else OUTCOME_NO_REVIEW_LANE

    def wire(self) -> dict[str, Any]:
        """The ``agent_review`` key of the answer of the PATCH."""
        return {
            "outcome": self.outcome,
            "status_id": str(self.lane.id) if self.lane is not None else None,
            "reviewer": self.reviewer,
            "note": (REVIEW_REQUESTED_NOTE if self.lane is not None
                     else NO_REVIEW_LANE_NOTE),
        }


_TARGET_SQL = (
    "SELECT * FROM pm_task_statuses"
    " WHERE id = CAST(:sid AS uuid) AND project_id = CAST(:owner AS uuid)"
)
_CATEGORY_SQL = "SELECT category FROM pm_task_statuses WHERE id = CAST(:sid AS uuid)"


async def redirect_for(db: Any, user: UserContext, task: Any, target_status_id: Any
                       ) -> Redirect | None:
    """The redirect of a move of *task* to *target_status_id*, or ``None``.

    ``None`` when the rule does not apply: the flag is off, the caller is a
    person, the target is not a ``done`` lane of the task's own set, the task
    is done already, or :func:`needs_review` is false. A cancelled task is
    redirected. A target that is not in the set is
    left to ``apply_status_transition``, which refuses it as before.
    """
    if not review_on() or getattr(user, "agent", None) is None:
        return None
    sid = _uuid_or_none(target_status_id)
    if sid is None:
        return None
    owner = await status_owner_id(db, str(task.project_id))
    target = (await db.execute(text(_TARGET_SQL), {"sid": sid, "owner": owner})).fetchone()
    if target is None or target.category != COMPLETED_CATEGORY:
        return None
    # A done task stays done: a repeated done never opens it again into
    # review. A CANCELLED task is redirected like an open one, so an agent
    # cannot undo a person's Cancel with a done that skips the review.
    current = (await db.execute(text(_CATEGORY_SQL), {"sid": str(task.status_id)})).fetchone()
    if current is not None and current.category == COMPLETED_CATEGORY:
        return None
    if not await needs_review(db, task):
        return None
    return Redirect(lane=await review_lane_of_set(db, owner),
                    reviewer=await reviewer_for(db, task))


async def review_target(db: Any, user: UserContext, task: Any, new_status: Any
                        ) -> tuple[Redirect | None, Any]:
    """``(redirect, status)`` for a PATCH that may move *task* to *new_status*.

    The status is the review lane when the redirect has one, else
    *new_status* as it came. ``(None, new_status)`` when the rule does not
    apply, so a person's PATCH and a PATCH with no status are unchanged.
    """
    if new_status is None:
        return None, None
    redirect = await redirect_for(db, user, task, new_status)
    if redirect is not None and redirect.lane is not None:
        return redirect, str(redirect.lane.id)
    return redirect, new_status


async def attach_review_wait(db: Any, user: UserContext, task: Any,
                             row: dict[str, Any]) -> None:
    """Put ``agent_review`` on the answer of ``GET /tasks/{id}`` while a wait
    holds (SW-18c, G1): ``{waiting_since, reviewer, can_decide}``.

    The key is absent while the flag is off and when the task does not wait,
    so the wire changes only under the flag. ``can_decide`` is the rule of the
    route (``authority.may_approve_agent_work``), so the chat refuses before
    its card and holds no copy of the rule. The route still decides. The MCP
    edge names each key of ``get_task``, so this key never reaches an agent.
    """
    seen = _field(task, "agent_review_requested_at")
    if not review_on() or seen is None:
        return
    row["agent_review"] = {
        "waiting_since": wire(seen),
        "reviewer": _field(task, "agent_reviewer"),
        "can_decide": await may_approve_agent_work(db, user, task),
    }


def attach_review_outcome(row: dict[str, Any], redirect: Redirect | None) -> None:
    """Put ``agent_review`` on the answer of a PATCH or a Check report, only
    when the rule ran.

    *row* is the answer, read after :func:`record_request`. When the redirect
    has a review lane but the task is not in it, no wait holds: a person
    approved or moved the task while this request ran. Then the answer holds
    no ``agent_review``, so it never says that the task waits for review.
    """
    if redirect is None:
        return
    if redirect.lane is not None and str(row.get("status_id")) != str(redirect.lane.id):
        return
    row["agent_review"] = redirect.wire()


#: The wait starts only on a task that is still in the review lane and has no
#: wait. The lane guard stops a race: an approve that commits after the PATCH
#: read the task leaves it done with no wait, and READ COMMITTED would let a
#: guard on the wait alone match that done task.
_REQUEST_SQL = (
    "UPDATE pm_tasks SET agent_reviewer = :reviewer, agent_review_requested_at = now(),"
    " updated_at = now()"
    " WHERE id = CAST(:tid AS uuid) AND agent_review_requested_at IS NULL"
    "   AND status_id = CAST(:lane AS uuid)"
    " RETURNING id"
)


async def record_request(db: Any, user: UserContext, task_id: str, redirect: Redirect
                         ) -> bool:
    """Start the wait on *task_id*, once, with one system line. True when it
    wrote.

    False, with no write and no system line, when the redirect has no lane,
    when a wait already holds (it keeps its reviewer and its time), or when
    the task is no longer in the review lane (a person approved or moved it
    first). The caller reads the row again, and :func:`attach_review_outcome`
    then claims no wait for a task that left the lane.
    """
    if redirect.lane is None:
        return False
    started = (await db.execute(text(_REQUEST_SQL), {
        "tid": task_id, "reviewer": redirect.reviewer, "lane": str(redirect.lane.id),
    })).fetchone()
    if started is None:
        return False
    line = await record_activity(
        db, activity_type="system", created_by=actor(user), task_id=task_id,
        body=REQUESTED_BODY,
        meta={"agent_review": OUTCOME_REVIEW_REQUESTED, "reviewer": redirect.reviewer},
    )
    await _bell_reviewer(db, user, task_id, redirect, line)
    return True


#: The kind of the bell row of a wait (SW-18c, G3). Not a web push.
BELL_KIND = "agent_review"


async def _bell_reviewer(db: Any, user: UserContext, task_id: str, redirect: Redirect,
                         line: Any) -> None:
    """ONE bell to the reviewer when a wait starts (SW-18c, G4).

    :data:`_REQUEST_SQL` matches once for each wait, so this runs once for
    each wait. The actor is the agent's stamp, never the member's email, so a
    member who reviews the work of the member's own agent still gets the
    bell. In the route's transaction, so the wait and its bell land together.
    :func:`_send_bell` holds the recipient rule and the write.
    """
    agent = getattr(user, "agent", None)
    actor_id = str(getattr(agent, "actor_via", "") or "") or f"agent:{actor(user)}"
    await _send_bell(db, user, task_id, redirect.reviewer, actor_id, line)


async def _send_bell(db: Any, user: Any, task_id: str, reviewer: Any, actor_id: str,
                     line: Any) -> list[str]:
    """Write ONE review bell for *task_id*. The members who got it.

    The recipient is the named *reviewer*, else the nearest lead of the
    task's project (``authority.app_owner``). A named reviewer who gets no
    bell, for example one who cannot open the task, falls back to the lead.
    ``notifications.notify`` is the one writer: it drops an agent and the
    actor, and keeps only a person who can open the task. *user* may be
    ``None`` where a caller has only the email of the actor, because the
    lead lookup reads no other field.
    """
    # Imported here: `notifications` imports `watchers`, and the package
    # imports this module through `tasks.py`. A local import keeps the
    # import order of the package as it is.
    from gateway.routes.projects.notifications import notify

    if reviewer:
        sent = await notify(
            db, recipients=[reviewer], kind=BELL_KIND, task_id=task_id,
            actor_id=actor_id, activity_id=str(line.id) if line is not None else None,
            excerpt=REQUESTED_BODY,
        )
        if (sent or {}).get("notified"):
            return list(sent["notified"])
    # No reviewer is named, or the named one cannot open the task now (SW-18f):
    # the nearest lead gets the bell, so the wait is never silent.
    project_id = (await db.execute(
        text("SELECT project_id FROM pm_tasks WHERE id = CAST(:tid AS uuid)"),
        {"tid": task_id},
    )).scalar()
    lead = (await app_owner(db, user, project_id))[0]
    if not lead or lead == reviewer:
        return []
    sent = await notify(
        db, recipients=[lead], kind=BELL_KIND, task_id=task_id,
        actor_id=actor_id, activity_id=str(line.id) if line is not None else None,
        excerpt=REQUESTED_BODY,
    )
    return list((sent or {}).get("notified") or [])


#: SW-18d (task 5833). The unread ``agent_review`` bell rows of one task, for
#: each recipient. The org arm is defence in depth beside FORCE RLS: the
#: tenant comes from the session, never from input (R5).
_REVIEW_BELLS_SQL = (
    "SELECT n.id, n.recipient FROM pm_notifications n"
    f" WHERE n.kind = '{BELL_KIND}' AND n.read_at IS NULL"
    "   AND n.task_id = CAST(:tid AS uuid)"
    f"  AND n.organization_id = {BOUND_ORG_SQL}"
)


async def _close_bells(db: Any, sql: str, params: dict[str, Any]) -> list[str]:
    """Mark read the rows that *sql* selects, one ``mark_rows_read`` for each
    recipient in sorted order. The sorted recipients it marked."""
    # Imported here for the reason of `_send_bell`.
    from gateway.routes.projects.notifications import mark_rows_read

    rows = (await db.execute(text(sql), params)).fetchall()
    by_recipient: dict[str, list[str]] = {}
    for row in rows:
        by_recipient.setdefault(str(row.recipient), []).append(str(row.id))
    cleared: list[str] = []
    for recipient in sorted(by_recipient):
        if await mark_rows_read(db, recipient, sorted(by_recipient[recipient])):
            cleared.append(recipient)
    return cleared


async def close_review_bells(db: Any, task_id: str) -> list[str]:
    """Mark read the unread ``agent_review`` bell rows of *task_id*, in the
    caller's transaction (SW-18d, task 5833). The sorted recipients it marked.

    A decision ends the wait, so no bell of the task asks any more. The bell
    goes to the named reviewer, or to the nearest lead when no reviewer is
    named. The person who decides can be someone else: a lead decides on the
    reviewer's bell, or another lead (of an ancestor) decides on the nearest
    lead's bell. So the rows of EVERY recipient close, not only the decider's:
    the first decision closes the wait for all, as the close of an agent
    question does (``agent_runs._close_question_bells``). A row of another
    task or of another kind stays as it is. The write goes through the ONE
    writer of ``read_at``, ``notifications.mark_rows_read``.

    Two callers. The approve and the request for changes add the recipients
    to their ``cleared`` list, so ``bump_cleared`` moves their My Day after the
    commit. ``core.apply_status_transition`` calls it when a move by hand ends
    a wait, and drops the list. A writer of many tasks calls
    :func:`close_review_bells_many` instead. Fence (R8):
    ``tests/unit/test_pm_agent_review_r8.py``.
    """
    return await _close_bells(db, _REVIEW_BELLS_SQL, {"tid": task_id})


#: SW-18f (task 5946). :data:`_REVIEW_BELLS_SQL` for many tasks. The select
#: locks the rows (``FOR UPDATE``) in the order of the sort: recipient, then
#: row id. The write that follows locks nothing new, so the bell rows of two
#: requests lock in one order. Another lock can still come first: the task
#: rows of two bulk writes, or a mark-all-read that scans in its own order.
#: A row that another request closed meanwhile drops out of the select.
_REVIEW_BELLS_MANY_SQL = (
    "SELECT n.id, n.recipient FROM pm_notifications n"
    f" WHERE n.kind = '{BELL_KIND}' AND n.read_at IS NULL"
    "   AND n.task_id = ANY(CAST(:tids AS uuid[]))"
    f"  AND n.organization_id = {BOUND_ORG_SQL}"
    " ORDER BY n.recipient, n.id FOR UPDATE OF n"
)


async def close_review_bells_many(db: Any, task_ids: Any) -> list[str]:
    """:func:`close_review_bells` for many tasks, with ONE select and one
    ordered write for each recipient (SW-18f, task 5946). The sorted
    recipients it marked.

    A writer that archives or ends the waits of many tasks calls this once
    after its loop. Two requests on overlapping tasks then take the row locks
    of the bells in one order: recipient, then row id. A close task by task
    took them in the order of each caller, and two such callers could
    deadlock. The tenant comes from the session (R5).
    """
    ids = sorted({str(t) for t in task_ids if _uuid_or_none(t) is not None})
    if not ids:
        return []
    return await _close_bells(db, _REVIEW_BELLS_MANY_SQL, {"tids": ids})


#: SW-18f (task 5946). The wait of a task that a restore put back on its
#: board: the named reviewer and the project. The org arm is defence in depth
#: beside FORCE RLS (R5).
_RESTORED_WAIT_SQL = (
    "SELECT t.project_id, t.agent_reviewer FROM pm_tasks t"
    " WHERE t.id = CAST(:tid AS uuid) AND t.agent_review_requested_at IS NOT NULL"
    "   AND t.archived_at IS NULL"
    f"  AND t.organization_id = {BOUND_ORG_SQL}"
)

#: The stamp of the bell that a restore sends. It starts with ``agent:`` as
#: the stamp of a request does, so a reviewer who restores the task still
#: gets the card. The bell shows the word after the colon.
RESTORE_ACTOR = "agent:review"


async def restore_review_bell(db: Any, task_id: str, *, user: Any = None,
                              line: Any = None) -> list[str]:
    """Send the review bell again when a restore brings back a task that still
    waits (SW-18f, task 5946). The members who got it, to move their My Day.

    An archive closes the bells and keeps the wait (SW-18e). After the Undo
    the wait asks again, but its bell row is read, so My Day would show no
    card. This sends ONE new bell, in the caller's transaction, through
    :func:`_send_bell`. It sends nothing in four cases. The flag
    ``agent_review_enabled`` is off. The task holds no wait. The task is still
    archived. An unread bell of the task exists, so a second Undo, or a task
    that no archive closed, never gets a second card. *line* is the activity
    line of the restore. Fence (R8): ``tests/unit/test_pm_agent_review_r8.py``.
    """
    if not review_on():
        return []
    wait = (await db.execute(text(_RESTORED_WAIT_SQL), {"tid": task_id})).fetchone()
    if wait is None:
        return []
    if (await db.execute(text(_REVIEW_BELLS_SQL), {"tid": task_id})).fetchone() is not None:
        return []
    return await _send_bell(db, user, task_id, wait.agent_reviewer, RESTORE_ACTOR, line)


#: SW-18e (task 5932). The tasks among ``:ids`` that hold a wait. The org arm
#: is defence in depth beside FORCE RLS (R5).
_WAITING_SQL = (
    "SELECT t.id, t.project_id, t.status_id FROM pm_tasks t"
    " WHERE t.id = ANY(CAST(:ids AS uuid[]))"
    "   AND t.agent_review_requested_at IS NOT NULL"
    f"  AND t.organization_id = {BOUND_ORG_SQL}"
    " ORDER BY t.id"
)

#: SW-18e. End one wait: the clear of :data:`_CLAIM_SQL` with no ``:seen``,
#: because the caller holds the row lock of its own status write.
_END_WAIT_SQL = (
    "UPDATE pm_tasks SET agent_reviewer = NULL, agent_review_requested_at = NULL,"
    " updated_at = now()"
    " WHERE id = CAST(:tid AS uuid)"
    "   AND agent_review_requested_at IS NOT NULL"
    f"  AND organization_id = {BOUND_ORG_SQL}"
    " RETURNING id"
)


async def end_waits_out_of_lane(db: Any, task_ids: Any) -> list[str]:
    """End each wait among *task_ids* that a direct status write left out of
    its review lane, and close its bells (SW-18e, task 5932). The sorted ids
    of the tasks whose wait ended.

    **The rule.** A wait is valid only while the task sits in the review lane
    of its own status set: :func:`review_lane_of_set` of
    ``core.status_owner_id`` of the task's project, as the task is NOW. That
    is the lane that :data:`_REQUEST_SQL` requires. So a task whose status is
    not that lane loses its wait, and a task whose status is that lane keeps
    it. A set with no review lane keeps no wait.

    **The callers.** Each writer of ``status_id`` that does not go through
    ``core.apply_status_transition`` calls it AFTER its write, in its own
    transaction: ``core.remap_task_statuses`` (a switch of the status set, a
    copy, a move of a node), the delete of a status (``admin.py``, after the
    DELETE, so the lane is the lane that stays), the bulk move
    (``move.move_tasks``) and the narrow move (``tasks.move_task_in``). The
    bells close through :func:`close_review_bells_many`, once after the loop.

    The tenant comes from the session, never from input (R5). A task id of
    another tenant matches no row. No flag gates it, as
    ``apply_status_transition`` clears a wait with no flag.
    """
    ids = sorted({str(t) for t in task_ids if _uuid_or_none(t) is not None})
    if not ids:
        return []
    waiting = (await db.execute(text(_WAITING_SQL), {"ids": ids})).fetchall()
    lanes: dict[str, str | None] = {}
    ended: list[str] = []
    for row in waiting:
        owner = await status_owner_id(db, str(row.project_id))
        if owner not in lanes:
            lane = await review_lane_of_set(db, owner)
            lanes[owner] = str(lane.id) if lane is not None else None
        if lanes[owner] == str(row.status_id):
            continue
        if (await db.execute(text(_END_WAIT_SQL), {"tid": str(row.id)})).fetchone() is None:
            continue
        ended.append(str(row.id))
    # One close for all, in one lock order (SW-18f).
    await close_review_bells_many(db, ended)
    return ended


def _merge_cleared(*lists: list[str]) -> list[str]:
    """One sorted list of the members whose My Day moves, each once."""
    return sorted({email for each in lists for email in each})


async def settle_after_move(db: Any, user: UserContext, task_id: str, before: Any,
                            redirect: Redirect | None, moved: Any) -> bool:
    """The wait after a status move of the PATCH or of a Check report.

    A redirect into the review lane starts the wait. Every status move ends
    a wait in ``core.apply_status_transition``, the one seam of a move, so
    this function only starts one. True when it wrote, so the caller reads
    the row again for its version. *before* and *moved* stay for the callers.
    """
    del before, moved
    if redirect is not None and redirect.lane is not None:
        return await record_request(db, user, task_id, redirect)
    return False


#: The detail codes of a signed agent's move that would leave the review.
MOVE_WAITING = "review_waiting"
MOVE_LEAVES_REVIEW = "review_project"
MOVE_NEEDS_REVIEW = "review_needed"


async def refuse_agent_move_out(db: Any, user: UserContext, rows: list[Any],
                                dest_project_id: Any) -> None:
    """A signed agent never moves work out of a reviewed project (SW-18a).

    ``move._plan`` calls it for the named tasks AND each carried subtask, so
    the preview and the apply refuse alike. A move out is a person's act,
    because the destination may not need review: a project row can turn the
    policy off there. While the flag is on, a signed agent gets 403 for a
    task that waits for review, and for a task that :func:`needs_review`.
    The policy is read once for each (project, tier) of the tasks that
    leave. A task that stays in the destination is not checked. A person's
    move is unchanged.
    """
    if not review_on() or getattr(user, "agent", None) is None:
        return
    leaving = [r for r in rows if str(r.project_id) != str(dest_project_id)]
    if any(getattr(r, "agent_review_requested_at", None) is not None for r in leaving):
        raise HTTPException(status_code=403, detail={
            "error": MOVE_WAITING,
            "message": "A task in this move waits for a person to review the "
                       "agent's work, so a person moves it.",
        })
    read: set[tuple[str, Any]] = set()
    for row in leaving:
        key = (str(row.project_id), _field(row, "risk_tier"))
        if key in read:
            continue
        read.add(key)
        if not await needs_review(db, row):
            continue
        raise HTTPException(status_code=403, detail={
            "error": MOVE_LEAVES_REVIEW,
            "message": "A person accepts agent work in this project, so a person "
                       "moves work out of it.",
        })


async def refuse_agent_move(db: Any, user: UserContext, task: Any, dest_project_id: Any,
                            landing_category: str | None) -> None:
    """A signed agent's bulk move lands no task in ``done`` of a reviewed
    project (SW-18a, ``move.move_tasks``).

    A move with a ``status_map`` is a status move too. While the flag is on,
    a signed agent gets 403 for a landing in ``done`` when
    :func:`needs_review` holds for the task in the source or in the
    destination project. :func:`refuse_agent_move_out` has
    already refused a waiting task and a move out of a reviewed project. A
    person's move is unchanged.
    """
    if not review_on() or getattr(user, "agent", None) is None:
        return
    if landing_category != COMPLETED_CATEGORY:
        return
    for pid in sorted({str(task.project_id), str(dest_project_id)}):
        if await needs_review(db, task, project_id=pid):
            raise HTTPException(status_code=403, detail={
                "error": MOVE_NEEDS_REVIEW,
                "message": "A person accepts agent work in this project. Move the "
                           "task to an open status, then set its status to done.",
            })


async def settle_review(db: Any, user: UserContext, task_id: str, before: Any,
                        redirect: Redirect | None, moved: Any, row: Any) -> Any:
    """:func:`settle_after_move`, then the task row for the answer.

    The row is read again whenever the redirect has a review lane: after a
    write, for the version that counts, and after no write, for the status
    that holds now. A person's approve can commit while this PATCH runs, and
    the answer must then show the task done with no wait. Else *row* as it
    came."""
    await settle_after_move(db, user, task_id, before, redirect, moved)
    if redirect is not None and redirect.lane is not None:
        return await require_row(db, "pm_tasks", task_id, "Task")
    return row


# ── POST /tasks/{id}/agent-review ───────────────────────────────────────────


def _clean_comment(value: str | None) -> str | None:
    """The clean of a member's text, ``agent_runs._clean_body``: no NUL, no
    space at either end, and ``None`` when nothing is left."""
    # Imported here: `agent_runs` imports `tasks`, and `tasks` imports this
    # module, so a module import would make a cycle.
    from gateway.routes.projects.agent_runs import _clean_body

    return _clean_body(value)


class AgentReviewIn(BaseModel):
    """The body of ``POST /tasks/{id}/agent-review``. No other key.

    ``decision`` is ``approve`` (SW-18a) or ``request_changes`` (SW-18b). A
    request for changes needs a ``comment`` of 1 to
    :data:`MAX_CHANGES_COMMENT` characters after the clean, and an approve
    takes none. The model holds these rules, so each refusal is a 422 before
    any read (G4)."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "request_changes"]
    comment: str | None = None

    @model_validator(mode="after")
    def _the_comment(self) -> AgentReviewIn:
        if self.decision == DECISION_APPROVE:
            if self.comment is not None:
                raise ValueError("An approve takes no comment.")
            return self
        cleaned = _clean_comment(self.comment)
        if cleaned is None:
            raise ValueError("A request for changes needs a comment.")
        if len(cleaned) > MAX_CHANGES_COMMENT:
            raise ValueError(
                f"The comment holds at most {MAX_CHANGES_COMMENT} characters.")
        self.comment = cleaned
        return self


#: The one write that a second approve cannot pass: the wait that the caller
#: read must still hold. The row lock queues a second approve, and Postgres
#: then reads the cleared row, so it matches nothing.
_CLAIM_SQL = (
    "UPDATE pm_tasks SET agent_reviewer = NULL, agent_review_requested_at = NULL,"
    " updated_at = now()"
    " WHERE id = CAST(:tid AS uuid)"
    "   AND agent_review_requested_at IS NOT NULL"
    "   AND agent_review_requested_at = :seen"
    " RETURNING *"
)


async def _done_lane(db: Any, task: Any) -> Any | None:
    """The first ``done`` lane of the task's own status set, or ``None``."""
    try:
        return await load_default_status(
            db, await status_owner_id(db, str(task.project_id)), COMPLETED_CATEGORY,
        )
    except HTTPException as exc:
        if exc.status_code == 422:
            return None
        raise


@router.post("/tasks/{task_id}/agent-review", dependencies=[Depends(require_review)])
@transient_as_409
async def decide_agent_review(
    task_id: str, payload: AgentReviewIn,
    user: UserContext = Depends(get_current_user),
    if_match: str | None = Header(None, alias="If-Match"),
) -> dict:
    """A person approves the agent work that waits on a task (SW-18a), or
    asks for changes (SW-18b).

    The order: the flag (404), the body (422, :class:`AgentReviewIn`), a
    person (403), the visibility (404, so a task of another tenant or a
    hidden task is a task that does not exist), an archived project (409,
    ARC-2b, because both decisions move the task), ``If-Match`` when sent
    (412), a wait (409 :data:`NOT_WAITING`), the authority (403), then the
    decision, in one transaction. :func:`_approve_in` and
    :func:`_request_changes_in` hold the rest of each decision.

    Lock order: the run row first, then the task row. An agent write locks
    its run and then bumps the task, so this order adds no deadlock. A
    transient SQLSTATE still answers 409 (``core.transient_as_409``).
    """
    _refuse_agent_or_absent_person(user)
    if _uuid_or_none(task_id) is None:
        raise HTTPException(status_code=404, detail="Task not found")
    # Imported here: `agent_runs` imports `tasks`, and `tasks` imports this
    # module, so a module import would make a cycle.
    from gateway.routes.projects.agent_runs import bump_cleared

    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        before = await load_visible_task(db, vis, task_id)
        # ARC-2b: both decisions move the task, so an archived project
        # refuses them (409), as the PATCH and the Check report do.
        await assert_task_project_open(db, before)
        if isinstance(if_match, str):
            require_precondition(before, if_match, row_to_dict(before, TaskModel))
        # The wait before the authority: a decision clears the reviewer, so a
        # replay of the reviewer reads 409, never 403. The caller sees the
        # task, so the state is no secret.
        seen = getattr(before, "agent_review_requested_at", None)
        if seen is None:
            raise HTTPException(status_code=409, detail=NOT_WAITING)
        await assert_may_approve_agent_work(db, user, before)
        if payload.decision == DECISION_REQUEST_CHANGES:
            answer, moved, cleared = await _request_changes_in(
                db, user, before, seen, str(payload.comment))
        else:
            answer, moved, cleared = await _approve_in(db, user, task_id, seen)

    # After the commit: the My Day of each member whose question the move of
    # an awaiting run marked read, as the other close paths do, and of each
    # recipient whose review bell the decision closed (SW-18d).
    await bump_cleared(user, cleared)
    await emit("pm.task.updated", {"task_id": task_id})
    if moved is not None:
        await emit("pm.task.status_changed", {
            "task_id": task_id,
            "from": moved["from"].name, "to": moved["to"].name,
            "to_category": moved["to"].category,
        })
    return answer


async def _approve_in(db: Any, user: UserContext, task_id: str, seen: Any
                      ) -> tuple[dict, Any, list[str]]:
    """The approve (SW-18a), in the route's transaction: clear the wait,
    move the task to done and close the open agent run. A second approve
    finds no wait: 409, and nothing changes. An archived task gets 409
    :data:`TASK_ARCHIVED` (SW-18e). Returns the answer, the move
    and the members whose question rows or review bell rows (SW-18d) the
    decision marked read."""
    from gateway.routes.projects.agent_runs import close_reviewed_run, lock_open_task_run

    moved = None
    run = await lock_open_task_run(db, task_id)
    claimed = (await db.execute(text(_CLAIM_SQL), {"tid": task_id, "seen": seen})
               ).fetchone()
    if claimed is None:
        raise HTTPException(status_code=409, detail=NOT_WAITING)
    # SW-18e. An archived task is decided by nobody: the request for changes
    # refuses it (`_task_closed`), so the approve does too. After the claim,
    # which holds the task row, so the read is exact. The raise rolls the
    # claim back with the transaction, and the wait stays.
    if getattr(claimed, "archived_at", None) is not None:
        raise HTTPException(status_code=409, detail={
            "error": TASK_ARCHIVED, "message": APPROVE_ARCHIVED_TEXT,
        })
    status = await require_row(db, "pm_task_statuses", str(claimed.status_id), "Status")
    if status.category not in CLOSING_CATEGORIES:
        done = await _done_lane(db, claimed)
        if done is None:
            # Raised inside the transaction, so the wait stays.
            raise HTTPException(status_code=409, detail=NO_DONE_STATUS)
        moved = await apply_status_transition(
            db, claimed, str(done.id), created_by=actor(user),
        )
    run_id, cleared = (await close_reviewed_run(db, run) if run is not None
                       else (None, []))
    # SW-18d: the decision ends the wait, so its bell closes in this
    # transaction for every recipient (:func:`close_review_bells`).
    cleared = _merge_cleared(cleared, await close_review_bells(db, task_id))
    await record_activity(
        db, activity_type="system", created_by=actor(user), task_id=task_id,
        body=APPROVED_BODY,
        meta={"agent_review": "approved", "agent_run_id": run_id},
    )
    after = await require_row(db, "pm_tasks", task_id, "Task")
    return {
        "task_id": task_id,
        "approved": True,
        "status_id": str(after.status_id),
        "closed_run_id": run_id,
        "version": wire(after.updated_at),
    }, moved, cleared


#: The one predicate of a closed task (``filters.task_closed_sql``): the task
#: is archived, or its status category is ``done`` or ``cancelled``.
_TASK_CLOSED_SQL = (
    f"SELECT {task_closed_sql('x')} FROM (SELECT CAST(:tid AS uuid) AS task_id) x"
)


async def _task_closed(db: Any, task_id: str) -> bool:
    return bool((await db.execute(text(_TASK_CLOSED_SQL), {"tid": task_id})).scalar())


async def _request_changes_in(db: Any, user: UserContext, before: Any, seen: Any,
                              comment: str) -> tuple[dict, Any, list[str]]:
    """A person asks for changes to the agent work that waits on a task
    (SW-18b, ``agent_coordination.md`` SW-18b), in the route's transaction.

    After the checks of the route: a closed task (409 :data:`TASK_CLOSED`),
    the work lane (409 :data:`NO_WORK_LANE`), then the run of G1 and its
    state (G2). Each 409 leaves the wait, the lane and the run as they were.
    Then the writes: lock the run, clear the wait (:data:`_CLAIM_SQL`, so a
    second request gets 409 :data:`NOT_WAITING`), move the task to the work
    lane, wake the run with one member prompt, and write the system line.
    With no run to wake, the comment is a task comment. No bell goes out, and
    no ``pm.task.comment_added``: the comment is a note to the agent. The
    review bell of the wait closes (SW-18d). Returns the answer, the move and
    the members whose question rows or review bell rows the decision marked
    read.
    """
    from gateway.routes.projects.agent_runs import (
        REVIEW_WAKE_REFUSALS,
        lock_review_run,
        review_wake_skip,
        wake_for_changes,
    )

    task_id = str(before.id)
    moved = None
    cleared: list[str] = []
    if await _task_closed(db, task_id):
        raise _changes_refused(TASK_CLOSED)
    lane = await work_lane(db, before)
    if lane is None:
        raise _changes_refused(NO_WORK_LANE)
    run: Any | None = None
    skipped: str | None
    if not agent_runs_enabled():
        # G2 row 1: the run store is dark, so no run is read or written.
        skipped = WAKE_RUNS_OFF
    else:
        run = await lock_review_run(db, task_id)
        skipped = WAKE_NO_RUN if run is None else await review_wake_skip(db, run)
        if skipped in REVIEW_WAKE_REFUSALS:
            raise _changes_refused(str(skipped))
    claimed = (await db.execute(text(_CLAIM_SQL), {"tid": task_id, "seen": seen})
               ).fetchone()
    if claimed is None:
        raise HTTPException(status_code=409, detail=NOT_WAITING)
    # The claim holds the task row, so this read is exact. An archive that
    # committed after the first check refuses here, and the claim rolls back
    # with the transaction.
    if await _task_closed(db, task_id):
        raise _changes_refused(TASK_CLOSED)
    if str(claimed.status_id) != str(lane.id):
        # No closer: the task stays out of a closing category, so the move
        # ends or opens no run.
        moved = await apply_status_transition(
            db, claimed, str(lane.id), created_by=actor(user),
        )
    woken = run is not None and skipped is None
    if woken:
        cleared = await wake_for_changes(db, run, user, f"{CHANGES_PROMPT}\n\n{comment}")
    else:
        await record_activity(
            db, activity_type="comment", created_by=actor(user), task_id=task_id,
            body=comment,
        )
    # SW-18d: the decision ends the wait, so its bell closes in this
    # transaction for every recipient. The next done of the agent starts a
    # new wait and writes a new bell, so only that row is unread then.
    cleared = _merge_cleared(cleared, await close_review_bells(db, task_id))
    run_id = str(run.id) if run is not None else None
    await record_activity(
        db, activity_type="system", created_by=actor(user), task_id=task_id,
        body=CHANGES_BODY,
        meta={"agent_review": "changes_requested", "agent_run_id": run_id,
              "woken": woken, "wake_skipped": skipped},
    )
    after = await require_row(db, "pm_tasks", task_id, "Task")
    return {
        "task_id": task_id,
        "changes_requested": True,
        "status_id": str(after.status_id),
        "version": wire(after.updated_at),
        "run_id": run_id,
        "woken": woken,
        "wake_skipped": skipped,
    }, moved, cleared
