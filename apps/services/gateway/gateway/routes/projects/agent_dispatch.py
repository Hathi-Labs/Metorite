"""Projects · assignment IS dispatch — WS-27f / `workflows_app.md` §13 U7.

Spec: `project-docs/specs/project_management_app.md` §6.4.

Assigning a task to `agent:<name>` starts an agent run. Not a separate
"delegate to AI" button, not a parallel feature with its own field — the same
gesture that hands work to a colleague, because D-PM-4 put both species in one
assignee vocabulary and this is where that stops being a schema note.

**Event-driven, never called from the handler.** `PUT /tasks/{id}/assignees`
emits `pm.task.assigned` and returns; this module is a *sink* on that event,
registered beside the workflows dispatcher at startup. That is Paca's shape
(research §5): the HTTP handler never calls the agent runtime, so a slow or
broken agent cannot make assigning somebody a task fail.

**The activity lands first.** Before the agent produces a single token, an
`agent_run` row is on the task's timeline — Paca's `agent.session.started`
move. A handoff that is invisible until the agent finishes looks, for its whole
duration, exactly like a handoff that never happened.

**Only NEW assignees dispatch.** `set_assignees` emits the *added* set, not the
whole set, so re-asserting an existing assignee cannot start a second run. That
property lives in the emitter and is relied on here; both sides say so.

**The tenant rides the event, and nothing else will do (WS-27aa / H4).** This
module was the H2 ratchet's one Projects exemption, on the grounds that an
event consumer must not inherit the ambient request tenant. That was right, and
the way out was never "convert it" — it was to give it an EXPLICIT one.
`set_assignees` now reads the task's own `organization_id` inside the request's
bound session and puts it on the payload; every session opened here is
`_tenant_session(org)` with that value. A payload without one is **refused**:
no run is dispatched and nothing is written, because writing the refusal would
itself need the unbound session this rule exists to forbid — the refusal is
therefore a WARNING log line (`projects.agent_dispatch_refused`), not a
timeline row. Fenced by `tests/unit/test_projects_automation.py`'s
`test_an_event_without_a_tenant_refuses_*` and by
`tests/unit/test_db_engine_seam.py`, which no longer exempts this file.

**The run gets a dict, and the member gets its reply.** From WS-27f
(2026-08-06) until 2026-10-04 this sink handed `run_agent` the task text as a
string. `run_agent` takes a dict payload, so every dispatched run failed with
`'str' object has no attribute 'keys'` before the agent read a word. Every
test replaced the run with a fake that accepted any message.
`run_payload` and `reply_text` are now the two halves of that contract, and
`tests/unit/test_projects_agent_dispatch_run.py` runs the real sink through
the real executor on a real Postgres.

**Dark by default: `PROJECTS_AGENT_DISPATCH`.** A dispatched run spends the
org's AI credits, and §9.12.10 keeps "Assign to AI" parked. With the flag OFF
the sink starts no run. It writes one `agent_run` row that says the feature
is not switched on, and logs `projects.agent_dispatch_disabled` at INFO. The
flip is the owner's (`work_plan.md` §6). Fenced by both suites named above.

**The run is started, never awaited.** `PUT /tasks/{id}/assignees` awaits
`emit`, which awaits every sink. A sink that awaited the run held the
member's request open for the whole run. `on_event` therefore writes the
handoff row, starts one task per agent, and returns.

**The run acts for the member who assigned the task (H-240, 2026-11-07).**
The emitter puts the signed-in assigner on the event under
:data:`MEMBER_KEY`, from the verified session and never from the body
(:func:`assigning_member`). The sink hands that member to `run_agent` as
``session_user``, the keyword no request body can set, and as the run's own
``user_email``. That is the idiom of `routes/agent.py` `run_agent_sync`:
``_session_member`` names the member, and ``_drop_identity_claims`` keeps
only the session's own claim. The executor then binds the member VERIFIED,
and a `skill-projects` call reaches the gateway as that member, so the
server limits each write to what the member may do. An event with no member
(a signed outside agent, a service caller, an inactive member) starts no
run: the cap of H-444 gap 1 refuses it with one ``capped`` row. Fences:
`tests/unit/test_projects_agent_dispatch_run.py` (R8) and
`tests/unit/test_projects_automation.py`.

**A cap on live runs that holds across workers (H-444 gap 1, task 4693).**
`_RUNS` and `_LIVE` live in one process, so they cannot cap a gateway with
two workers. The cap reads the ledger `pm_agent_dispatch_runs` (migration
575), which every worker shares. Its ``task_id`` has no foreign key, so a
task delete keeps the row of a live run. In the transaction that writes the
"started" row, :func:`_admit` takes an advisory lock on the org and the
member, counts that member's open runs, and inserts one ledger row for each
run it admits. A run is open until its close sets ``closed_at`` by
``run_id``, or until :data:`CAP_WINDOW_SECONDS` ends. A refused agent gets
one ``capped`` row and no run. A database error in the cap starts no run.
The three defaults are in :func:`dispatch_cap`. Fence:
`tests/unit/test_projects_agent_dispatch_cap_r8.py` (R8).
"""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections.abc import Coroutine
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger
from acb_common.settings import run_agent_scope

# ⚠️ H4 DONE (WS-27aa), which is why this is `tenant_session` and NOT the
# ambient no-argument form. This module is an EVENT CONSUMER, not a request
# handler — `on_event` fires from `emit_event`'s sink fan-out and
# `_run_and_record` outlives the request that scheduled it — so
# `tenant_session()` with no argument would inherit whatever tenant happened to
# be in context, which is precisely what the runbook forbids. Every call here
# passes the organization the EVENT carried, and there is no path through this
# module that opens a session without one.
from gateway.db import tenant_session as _tenant_session
from gateway.routes.projects.core import (
    _TRUTHY,
    is_runnable_with_ancestors,
    record_activity,
)
from sqlalchemy import text

_log = get_logger("projects.agent_dispatch")

#: The prefix that makes an assignee an agent rather than a person (D-PM-4).
AGENT_PREFIX = "agent:"

#: How long a dispatched run may take before the activity is marked failed.
#: Matches the workflows engine's agent-node budget — the same runtime, so a
#: different number here would only mean one of the two is lying.
AGENT_RUN_TIMEOUT_SECONDS = 600.0

#: What `payload.source` says for a run this sink starts. The executor binds it
#: into the run's context, so the usage and the logs name where a run came from.
RUN_SOURCE = "projects.agent_dispatch"

#: Ship dark (2026-10-04). A dispatched run spends the org's AI credits, and
#: `project_management_app.md` §9.12.10 keeps "Assign to AI" parked. The flip
#: is the owner's (`work_plan.md` §6). Read at call time, like
#: `PROJECTS_ORG_VOCABULARIES`, so the flip is a restart and not a release.
DISPATCH_FLAG = "PROJECTS_AGENT_DISPATCH"

#: The one row a member sees when the flag is OFF.
DISABLED_BODY = (
    "Assigning work to an AI agent is not switched on for this workspace."
)

#: The fixed half of a failed row. The exception's text can carry SQL or an
#: internal URL, so it goes to the WARNING log, and the member reads only the
#: exception's type and this sentence.
FAILED_HINT = (
    "The details are in the gateway log. Assign the task again to retry."
)

#: The closing row of a run that a restart cancelled.
INTERRUPTED_DETAIL = "interrupted by a restart"

#: How long a cancelled run may take to write its closing row.
INTERRUPTED_WRITE_SECONDS = 5.0

#: The longest reply the closing timeline row keeps.
REPLY_LIMIT = 2000

#: H-444 gap 4. The row a member reads when they may not run the agent. The
#: run does not start. Chat refuses the same member with the same check
#: (``acb_auth.assert_can_run_agent``).
REFUSED_BODY = (
    "The run did not start. {member} may not run the agent {agent}. "
    "An admin can give the permission agents:run:{agent}."
)

#: The runs this sink started that have not ended. asyncio holds a task by a
#: weak reference only, so a run that nothing holds can be collected while it
#: is still running. Each task leaves this set when it is done.
_RUNS: set[asyncio.Task[None]] = set()

#: The ``(task_id, agent)`` pairs that have a live run (H-240). A run acts as
#: its member, so it can assign the task again. Without this check, an agent
#: that takes itself off a task and puts itself back starts a second run of
#: itself, and that run can do the same. A pair leaves when its run ends.
_LIVE: set[tuple[str, str]] = set()

#: The event key that names the member who assigned the task (H-240). Only
#: the gateway's own emitter writes it, from the verified session
#: (:func:`assigning_member`). `tests/unit/test_projects_automation.py` fences
#: that no other code can publish a ``projects`` event.
MEMBER_KEY = "assigned_by"

#: How long an open ledger row (``pm_agent_dispatch_runs``) holds a slot of the cap when nothing closes it
#: (H-444 gap 1). A run ends by its timeout at the latest, and the margin
#: covers the closing write. A run whose closing write failed frees its slot
#: when this window ends.
CAP_WINDOW_SECONDS = AGENT_RUN_TIMEOUT_SECONDS + 60.0

#: The prefix of the advisory lock key of the cap. The key adds the org and
#: the member, so two members never wait for each other.
CAP_LOCK_PREFIX = "pm_agent_dispatch_cap:"

#: The row a member reads when the cap refuses a run.
CAPPED_BODY = (
    "No run started. You have {live} AI agent runs live, and the limit is "
    "{limit}. Assign the task again later, when a run ends."
)

#: The row a member reads when the event names no member.
NO_MEMBER_BODY = (
    "No run started. An AI agent run needs the member who assigned the "
    "task, and this assignment named nobody."
)

#: The open runs of one member in one org (H-444 gap 1). The partial index
#: `pm_agent_dispatch_runs_open_idx` of migration 575 serves it. The alias is
#: the fingerprint that `tests/unit/_projects_fakes.py` answers.
_OPEN_RUNS_SQL = """
    SELECT count(*) AS open_dispatch_runs
      FROM pm_agent_dispatch_runs
     WHERE organization_id = CAST(:org AS uuid)
       AND member = :member
       AND closed_at IS NULL
       AND started_at > now() - make_interval(secs => :window)
"""

#: One ledger row for each run that the cap admits.
_INSERT_RUN_SQL = """
    INSERT INTO pm_agent_dispatch_runs
        (run_id, organization_id, member, agent, task_id)
    VALUES (CAST(:run_id AS uuid), CAST(:org AS uuid), :member, :agent,
            CAST(:task_id AS uuid))
"""

#: The close of one run, by its id. Each close path of a run writes it.
_CLOSE_RUN_SQL = """
    UPDATE pm_agent_dispatch_runs
       SET closed_at = now(), close_state = :state
     WHERE run_id = CAST(:run_id AS uuid) AND closed_at IS NULL
"""


@dataclass(frozen=True)
class DispatchCap:
    """The rule of the cap on live dispatched runs (H-444 gap 1)."""

    #: How many dispatched runs one member may have live in one org.
    limit: int
    #: An event that names no member starts no run.
    refuse_no_member: bool
    #: A limit of 0 starts no run. False reads 0 as "no cap", as chat does.
    zero_dispatches_none: bool


def dispatch_cap() -> DispatchCap:
    """The cap's three defaults, in one place. The owner confirmed them on 2026-12-01 (task 4693, answer 59d4bf30).

    The limit is the chat cap of a member (``CHAT_MAX_RUNS_PER_MEMBER``, D-3),
    read through its one reader. No cap applies to the org as a whole.
    """
    from orchestrator.run_cap import run_cap_limit

    return DispatchCap(
        limit=run_cap_limit(), refuse_no_member=True, zero_dispatches_none=True,
    )


def agent_targets(assignees: Any) -> list[str]:
    """The agent names in an assignee list, in order, deduplicated.

    Case-insensitive on the prefix because the API lowercases on write but an
    event payload is not a database row and should not be trusted to have been
    through it.
    """
    out: list[str] = []
    seen: set[str] = set()
    for raw in assignees if isinstance(assignees, list) else []:
        value = str(raw or "").strip().lower()
        if not value.startswith(AGENT_PREFIX):
            continue
        name = value[len(AGENT_PREFIX):].strip()
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out


def build_message(task: Any) -> str:
    """What the agent is told. The task, not a prompt template.

    Deliberately plain: the agent gets the human-readable identifier it can
    quote back, the title, and the description if there is one. Anything richer
    belongs in the agent's own instructions, which are code-authored in Git —
    inventing a prompt here would put agent behaviour in a route package.
    """
    number = getattr(task, "task_number", None)
    label = f"#{number} " if number else ""
    parts = [f"You have been assigned task {label}{task.title}."]
    description = str(getattr(task, "description", "") or "").strip()
    if description:
        parts.append(description)
    parts.append(f"The task id is {task.id}.")
    return "\n\n".join(parts)


def dispatch_enabled() -> bool:
    """Is a dispatched run released? Default **OFF**, and fail closed.

    Any value outside `_TRUTHY` reads as OFF. OFF means no run starts and
    nothing is spent. The sink writes one timeline row so that the member
    knows the assignment did not reach an agent.
    """
    import os

    return (os.environ.get(DISPATCH_FLAG) or "").strip().lower() in _TRUTHY


def run_payload(message: str, member: str = "") -> dict[str, Any]:
    """The event payload `run_agent` is handed. A dict, never the bare text.

    The same keys the other batch callers send: the workflows agent node and
    the sub-agent path in `executor.py`. `message` is what the agent reads.
    ⚠️ The tenant is NOT a key here. It goes to `run_agent` as the
    `organization_id` keyword, because the payload is agent-visible and a
    tenant read from it is a spoofing hole (R5, R11).

    *member* (H-240) is the verified assigner, or ``""``. The executor binds
    the acting user of the gateway-calling tools from ``user_email``
    (``executor._bind_run_identity``), so the member goes here too. It is
    the same address as ``session_user``, which is what
    ``routes/agent._drop_identity_claims(keep_own=True)`` leaves in a
    ``/agent/run`` body. No caller's body reaches this dict.
    """
    payload: dict[str, Any] = {
        "message": message, "mode": "sub_task", "source": RUN_SOURCE,
    }
    if member:
        payload["user_email"] = member
    return payload


def assigning_member(user: Any) -> str:
    """The member a dispatched run acts for, from the verified session, or ``""``.

    The emitter calls this with the request's ``UserContext``, never with a
    body field (R11). ``routes/agent._session_member`` decides what counts as
    a person, so a service caller (``system:internal``) names nobody. Two more
    cases name nobody:

    * a signed outside agent (``user.agent`` set). Its scope is narrower
      than its member's, and a run as the member would widen it;
    * a member whose access is not active. A run must not act for a person
      the organization has suspended.

    ``""`` names nobody. The cap of H-444 gap 1 then refuses the run
    (:func:`dispatch_cap`).
    """
    if getattr(user, "agent", None) is not None:
        return ""
    if not getattr(getattr(user, "access", None), "is_active", False):
        return ""
    from gateway.routes.agent import _session_member

    return _session_member(user) or ""


def event_member(payload: dict[str, Any]) -> str:
    """The member the event names under :data:`MEMBER_KEY`, or ``""``.

    The value is one the gateway's emitter wrote (:func:`assigning_member`).
    A value that is not a plain address (no ``@``, or a ``:`` such as
    ``agent:x``) reads as nobody, so a run never acts as an agent key.
    """
    member = str(payload.get(MEMBER_KEY) or "").strip()
    if "@" not in member or ":" in member:
        return ""
    return member


def reply_text(result: Any) -> str:
    """The agent's reply in a `run_agent` result, or ``""``.

    `run_agent` returns a dict that carries the reply under ``result`` and
    ``answer``. This reads it the way `orchestrator/agents.py` does. The
    timeline shows a member the reply, never the dict around it.
    """
    if not isinstance(result, dict):
        return str(result or "")
    reply = result.get("result") or result.get("answer") or ""
    if isinstance(reply, dict):
        reply = reply.get("content") or ""
    return str(reply or "")


def _start(
    run: Coroutine[Any, Any, None], key: tuple[str, str] | None = None,
) -> asyncio.Task[None]:
    """Start one run in the background and hold it until it ends.

    *key* is the run's ``(task_id, agent)`` pair. It stays in :data:`_LIVE`
    until the run ends.
    """
    task = asyncio.get_running_loop().create_task(run)
    _RUNS.add(task)
    task.add_done_callback(_RUNS.discard)
    if key is not None:
        _LIVE.add(key)
        task.add_done_callback(lambda _t: _LIVE.discard(key))
    return task


def live_run_count() -> int:
    """How many runs this sink started have not ended (``GET /internal/drain``)."""
    return sum(1 for task in list(_RUNS) if not task.done())


async def stop_runs(timeout: float = INTERRUPTED_WRITE_SECONDS + 1.0) -> None:
    """Cancel every run this sink started, and wait briefly for each to close.

    The gateway lifespan calls this on shutdown. Each cancelled run writes its
    "interrupted by a restart" row before it ends, so no task keeps a
    "started" row that nothing closes. Bounded, so a wedged database cannot
    hold the shutdown open.
    """
    runs = list(_RUNS)
    for task in runs:
        task.cancel()
    if runs:
        await asyncio.wait(runs, timeout=timeout)


async def wait_for_runs() -> None:
    """Wait until every run this sink started has ended.

    For a caller that must see the outcome rows, such as a test or a
    shutdown hook. The sink itself never waits.
    """
    while _RUNS:
        await asyncio.gather(*list(_RUNS), return_exceptions=True)


def event_tenant(payload: dict[str, Any]) -> str:
    """The organization the event says it belongs to, or ``""``.

    Exported and tiny so the refusal has ONE definition that both `on_event`
    and its tests read. The value is a stored fact about the task, stamped by
    the emitter inside the request's bound session — never a field a caller
    chose, which is R11 restated for an event payload.
    """
    return str(payload.get("organization_id") or "").strip()


async def on_event(source: str, event_type: str, payload: dict[str, Any]) -> None:
    """Event sink: start a run for every agent newly assigned to a task.

    Registered alongside the workflows dispatcher, so `pm.task.assigned` fans
    out to both. Best-effort like every sink — `emit_event` swallows sink
    errors by default and that default is load-bearing (a webhook must never
    5xx because a sink failed), so this returns rather than raises.

    ⚠️ **Refuses without a tenant on the payload** (WS-27aa / H4). Not
    "falls back to the ambient one", not "looks it up unbound" — both are the
    unbounded-leak shape the runbook names. The refusal is a WARNING log line
    rather than a timeline row, and that asymmetry is deliberate: the timeline
    lives in `pm_activities`, which is tenant data, so recording the refusal
    there would need exactly the unbound session being refused. Under RLS
    phase 4 such a write lands nowhere anyway. `set_assignees` always stamps
    the field (`pm_tasks.organization_id` is NOT NULL since migration 161), so
    in practice this fires only for a foreign or replayed emitter — which is
    the case worth being loud about.
    """
    if source != "projects" or event_type != "pm.task.assigned":
        return
    agents = agent_targets(payload.get("assignees"))
    if not agents:
        return

    task_id = str(payload.get("task_id") or "").strip()
    if not task_id:
        return

    organization_id = event_tenant(payload)
    if not organization_id:
        _log.warning(
            "projects.agent_dispatch_refused", task_id=task_id,
            agents=agents,
            reason="event carries no organization_id — a sink must not "
                   "inherit an ambient tenant or resolve one unbound (H4)",
        )
        return

    # H-240: the member the gateway's emitter wrote, or "" (the cap refuses it).
    member = event_member(payload)
    # H-240: the pairs this event holds in `_LIVE`. A failure before the
    # runs start, the commit included, gives them back.
    held: list[tuple[str, str]] = []
    try:
        async with _tenant_session(organization_id) as db:
            task = (await db.execute(
                text("SELECT * FROM pm_tasks WHERE id = CAST(:tid AS uuid)"),
                {"tid": task_id},
            )).fetchone()
            if task is None:
                return

            # WS-27bg. An agent is not put to work inside a project that is not
            # running. Assignment in a paused project is planning ("this is yours
            # when we restart"), and dispatching on it would have an agent burn
            # budget on work the org has explicitly suspended.
            #
            # A WARNING rather than a timeline row, for the same reason the tenant
            # refusal above is: this is a sink, and the decision belongs in the log
            # where an operator looks, not in the activity feed of a project nobody
            # is reading.
            # Ancestor-aware: an agent must not be put to work inside an active
            # subproject of a PAUSED department. Reading the immediate project
            # alone was the slice-1 defect (see `is_runnable_with_ancestors`).
            if not await is_runnable_with_ancestors(
                db, getattr(task, "project_id", None)
            ):
                _log.warning(
                    "projects.agent_dispatch_skipped", task_id=task_id,
                    agents=agents,
                    reason="the task's project (or one above it) is not running "
                           "(WS-27bg)",
                )
                return

            # Ship dark. OFF: one row the member reads, an INFO line, no run.
            # Checked after the task and the run state, so a paused project stays
            # as quiet as it was, and before any `agent_run` "started" row.
            if not dispatch_enabled():
                await record_activity(
                    db, activity_type="agent_run",
                    created_by=f"{AGENT_PREFIX}{agents[0]}",
                    task_id=task_id, body=DISABLED_BODY,
                    meta={"agent": agents[0], "agents": agents,
                          "state": "disabled"},
                )
                _log.info(
                    "projects.agent_dispatch_disabled", task_id=task_id,
                    agents=agents, flag=DISPATCH_FLAG,
                )
                return

            # H-240: no second run of an agent on a task while its first one
            # lives. The run acts as its member, so it can assign the task again,
            # and an agent that puts itself back on the task must not start a
            # copy of itself. The pairs are held from here, so a second event
            # that arrives while this one writes its rows is skipped too.
            busy = [name for name in agents if (task_id, name) in _LIVE]
            if busy:
                _log.warning(
                    "projects.agent_dispatch_already_running", task_id=task_id,
                    agents=busy,
                )
            agents = [name for name in agents if name not in busy]
            if not agents:
                return
            held = [(task_id, name) for name in agents]
            _LIVE.update(held)

            # H-444 gap 4: the run check (`agents:run:<name>`, the check of
            # chat). After each skip above, so a skipped event writes nothing
            # more. Before the cap, so a refused agent takes no slot and gets
            # one row, and never a "started" row.
            agents = await _run_checked(db, organization_id, task_id, agents, member)
            held = [(task_id, name) for name in agents]

            # H-444 gap 1: the cap that holds across workers. Same
            # transaction as the "started" rows, so the lock holds until
            # they commit. A refused agent gives its pair back.
            run_ids = await _admit(db, organization_id, task_id, agents, member)
            _LIVE.difference_update(
                (task_id, name) for name in agents if name not in run_ids
            )
            held = [(task_id, name) for name in run_ids]
            agents = list(run_ids)

            message = build_message(task)
            for name in agents:
                # The timeline entry is written and COMMITTED before the run
                # starts — the `_tenant_session` block commits on exit, which is
                # BEFORE the dispatch loop below — so the handoff is visible
                # immediately rather than when the agent finishes.
                await record_activity(
                    db, activity_type="agent_run", created_by=f"{AGENT_PREFIX}{name}",
                    task_id=task_id, body=f"Assigned to {name}; starting a run.",
                    meta={"agent": name, "state": "started",
                          "run_id": run_ids[name], MEMBER_KEY: member},
                )
    except BaseException:
        _LIVE.difference_update(held)
        raise

    # Started, never awaited: `set_assignees` awaits this sink, so awaiting the
    # run here held the member's request open until the agent finished. One
    # task per agent, so a second agent does not wait for the first.
    for name in agents:
        _start(
            _run_and_record(
                name, message, task_id, organization_id, member, run_ids[name],
            ),
            key=(task_id, name),
        )


async def _admit(
    db: Any, organization_id: str, task_id: str, agents: list[str], member: str,
) -> dict[str, str]:
    """The agents of one event that may start a run, with a new run id each.

    H-444 gap 1. The lock is ``pg_advisory_xact_lock`` on the org and the
    member, so a second worker waits here until this transaction commits.
    Then its count sees the ledger rows that this one inserts. Each other
    agent gets one ``capped`` row, and a WARNING names them. A database
    error raises, so no ledger row, no "started" row and no run stays.
    """
    cap = dispatch_cap()
    who = member.lower()
    live = 0
    admitted: dict[str, str] = {}
    if cap.refuse_no_member and not who:
        reason, body = "no_member", NO_MEMBER_BODY
    else:
        try:
            await db.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:scope, 0))"),
                {"scope": f"{CAP_LOCK_PREFIX}{organization_id}:{who}"},
            )
            live = int((await db.execute(text(_OPEN_RUNS_SQL), {
                "org": organization_id, "member": who,
                "window": CAP_WINDOW_SECONDS,
            })).scalar() or 0)
            free = len(agents)
            if cap.limit > 0 or cap.zero_dispatches_none:
                free = max(0, cap.limit - live)
            for name in agents[:free]:
                admitted[name] = str(uuid.uuid4())
                await db.execute(text(_INSERT_RUN_SQL), {
                    "run_id": admitted[name], "org": organization_id,
                    "member": who, "agent": name, "task_id": task_id,
                })
        except Exception as exc:
            _log.warning(
                "projects.agent_dispatch_cap_failed", task_id=task_id,
                agents=agents, error=(str(exc) or type(exc).__name__)[:300],
            )
            raise
        reason, body = "limit", CAPPED_BODY.format(live=live, limit=cap.limit)
    refused = [name for name in agents if name not in admitted]
    for name in refused:
        await record_activity(
            db, activity_type="agent_run", created_by=f"{AGENT_PREFIX}{name}",
            task_id=task_id, body=body,
            meta={"agent": name, "state": "capped", "reason": reason,
                  "limit": cap.limit, MEMBER_KEY: member},
        )
    if refused:
        _log.warning(
            "projects.agent_dispatch_capped", task_id=task_id, agents=refused,
            reason=reason, limit=cap.limit, live=live,
        )
    return admitted


async def _run_and_record(
    agent: str, message: str, task_id: str, organization_id: str,
    member: str = "", run_id: str = "",
) -> None:
    """Run one agent and close its timeline entry either way.

    A dispatch that fails silently is worse than one that never started: the
    task shows a session that appears to still be running and nobody knows to
    pick the work back up. So the failure path writes too, and it logs a
    WARNING, because a row on a task nobody opens is not a signal to anyone.

    ``organization_id`` is threaded down rather than re-read: this coroutine
    outlives the transaction that started it, so there is nothing left to read
    it from, and re-resolving it would be a second answer to a question the
    event already settled.

    ``member`` (H-240) is the verified assigner from the event, or ``""``.
    It goes to `run_agent` as ``session_user``, never as a bare payload key
    that a caller could write.

    ``run_id`` (H-444 gap 1) is the id of the ledger row in
    ``pm_agent_dispatch_runs``. The close sets ``closed_at`` on that row,
    and that is how the cap sees the run end.

    H-444 gap 4: :func:`on_event` checked the member's ``agents:run:<name>``
    before the "started" row. This checks again when the run starts, and a
    refusal closes the started row and the ledger row. The run then binds its
    task beside its agent, so the gateway limits each read of the run to the
    task and to the project tree of the task.
    """
    try:
        from orchestrator.executor import run_agent
    except Exception as exc:  # pragma: no cover — orchestrator is a hard dep
        await _record_outcome(
            task_id, agent, organization_id,
            ok=False, detail="orchestrator unavailable",
            run_id=run_id, member=member,
        )
        _log.warning("projects.agent_dispatch_unavailable", error=str(exc))
        return

    try:
        # H-444 gap 4: a second check, at the start of the run. A revoke
        # between the event and the run, or a failed read, starts no run. The
        # close goes through `_record_outcome`, so gap 1's ledger slot frees
        # at once. It sits inside this `try`, so a cancel while it waits (a
        # restart, `stop_runs`) closes the rows as any other cancel does.
        verdict = await run_check(member, agent, organization_id) if member else RUN_CHECK_OK
        if verdict != RUN_CHECK_OK:
            _log_refusal(task_id, agent, member, verdict)
            state, reason, body = _refusal(member, agent, verdict)
            await _record_outcome(
                task_id, agent, organization_id, ok=False, detail="", body=body,
                run_id=run_id, member=member, timeline_state=state, reason=reason,
            )
            return
        # H-444 gap 5 (D-PM-9): the ONE binder of the run's agent. While it
        # is bound, each internal call of the run sends `X-Run-Agent`, and the
        # gateway writes the run's edits as `agent:<name>` for the member.
        # Gap 4: the task rides beside the agent, as `X-Run-Task`.
        with run_agent_scope(agent, task_id):
            result = await asyncio.wait_for(
                # A dict payload, never the bare text (see `run_payload`).
                # H-201 part 3: the run needs its tenant for its working dir. A
                # shared agent with no tenant is refused. The org is the one the
                # server-side event carries, and the task row was found in it.
                # WS-63 PZ-2 (personalization.md §5.1): the reply goes to the
                # task timeline, which other members read. The run is never solo,
                # whatever context started it, so it gets no profile block.
                # H-240: the assigner, verified by the gateway's emitter, is the
                # run's member. ``None`` keeps a run with no member as it was.
                run_agent(
                    agent, run_payload(message, member),
                    organization_id=organization_id,
                    session_user=member or None,
                    solo_room=False,
                ),
                timeout=AGENT_RUN_TIMEOUT_SECONDS,
            )
    except asyncio.CancelledError:
        # A restart, or `stop_runs`. CancelledError is not an Exception, so
        # without this clause the "started" row stays open for ever. The write
        # is shielded and bounded, and the cancellation is re-raised.
        _log.warning(
            "projects.agent_dispatch_failed", task_id=task_id, agent=agent,
            error=INTERRUPTED_DETAIL,
        )
        with contextlib.suppress(Exception, asyncio.CancelledError):
            await asyncio.wait_for(
                asyncio.shield(_record_outcome(
                    task_id, agent, organization_id,
                    ok=False, detail=INTERRUPTED_DETAIL,
                    run_id=run_id, member=member,
                )),
                timeout=INTERRUPTED_WRITE_SECONDS,
            )
        raise
    except TimeoutError:
        _log.warning(
            "projects.agent_dispatch_failed", task_id=task_id, agent=agent,
            error="timed out", timeout_s=AGENT_RUN_TIMEOUT_SECONDS,
        )
        await _record_outcome(
            task_id, agent, organization_id, ok=False, detail="timed out",
            run_id=run_id, member=member,
        )
        return
    except Exception as exc:
        kind = type(exc).__name__
        # The detail is for the operator. The member reads the type only.
        _log.warning(
            "projects.agent_dispatch_failed", task_id=task_id, agent=agent,
            error=(str(exc) or kind)[:300], error_type=kind,
        )
        from acb_llm.routed import OUT_OF_CREDITS
        from acb_llm.run_errors import credits_refused

        failed = (
            f"The run stopped. {OUT_OF_CREDITS} Then assign the task again."
            if credits_refused(exc)
            else f"Agent run failed ({kind}). {FAILED_HINT}"
        )
        await _record_outcome(
            task_id, agent, organization_id, ok=False, detail="", body=failed,
            run_id=run_id, member=member,
        )
        return
    reply = reply_text(result).strip()
    await _record_outcome(
        task_id, agent, organization_id,
        ok=True, detail=reply[:REPLY_LIMIT] or "Finished with no reply.",
        run_id=run_id, member=member,
    )


async def _record_outcome(
    task_id: str, agent: str, organization_id: str, *, ok: bool, detail: str,
    body: str | None = None, run_id: str = "", member: str = "",
    timeline_state: str | None = None, reason: str | None = None,
) -> None:
    """Write the closing row. ``body`` replaces the text built from ``detail``.

    ``run_id`` and ``member`` (H-444 gap 1) match the "started" row. The
    ledger row of the run closes first, in its own transaction. So a task
    that a member deleted, which refuses the timeline row, still frees the
    slot of the cap.

    *timeline_state* and *reason* (H-444 gap 4) name a run that did not
    start, on the timeline row. The ledger keeps its own two states, so it
    closes as ``failed``.
    """
    if body is None:
        body = detail if ok else f"Agent run failed: {detail}"
    state = "finished" if ok else "failed"
    meta: dict[str, Any] = {"agent": agent, "state": timeline_state or state}
    if reason:
        meta["reason"] = reason
    if run_id:
        meta.update({"run_id": run_id, MEMBER_KEY: member})
        try:
            async with _tenant_session(organization_id) as db:
                await db.execute(
                    text(_CLOSE_RUN_SQL), {"run_id": run_id, "state": state},
                )
        except Exception as exc:  # the window of the cap frees the slot
            _log.warning("projects.agent_dispatch_close_failed", error=str(exc))
    try:
        async with _tenant_session(organization_id) as db:
            await record_activity(
                db, activity_type="agent_run",
                created_by=f"{AGENT_PREFIX}{agent}",
                task_id=task_id,
                body=body,
                meta=meta,
            )
    except Exception as exc:  # pragma: no cover — the outcome write is best-effort
        _log.warning("projects.agent_dispatch_record_failed", error=str(exc))


#: The verdicts of :func:`run_check` (H-444 gap 4).
RUN_CHECK_OK = "ok"
RUN_CHECK_DENIED = "denied"
RUN_CHECK_FAILED = "check_failed"
RUN_CHECK_RETIRED = "agent_retired"

#: RSA-3 row I. The row of an assignment to a retired specialist. The one
#: assistant of chat does its work.
RETIRED_BODY = (
    "The run did not start. The agent {agent} is retired in your organization. "
    "Ask the assistant in Chat to do this task."
)

#: The row a member reads when the check of the permission failed. It does not
#: say the member may not run the agent: nobody knows that yet.
CHECK_FAILED_BODY = (
    "The run did not start. The check of the permission to run the agent "
    "{agent} failed. Assign the task again to retry."
)


async def run_check(member: str, agent: str, organization_id: str) -> str:
    """May *member* run *agent* in *organization_id*? (H-444 gap 4).

    The check of chat: ``acb_auth.assert_can_run_agent`` on the member's
    access, which ``agents:run:<agent>`` grants. Before gap 4 the assignment
    path never called it, so a member denied an agent could run it by
    assigning a task to it. The access is the member's in the event's
    organization (``resolve_access_in_org``, strict), never cached.

    :data:`RUN_CHECK_OK`, :data:`RUN_CHECK_DENIED`, or
    :data:`RUN_CHECK_FAILED` when the read failed. Only OK starts a run.

    RSA-3 row I: :data:`RUN_CHECK_RETIRED` for a specialist of
    ``tool_packs.RETIRED_OWNERS`` when *organization_id*, the organization of
    the event, is on ``SPECIALISTS_RETIRED_ORGS``. It comes before the access
    check, so an admin gets it too. With the flag empty, nothing changes.
    """
    from acb_skills import tool_packs as tp

    if agent in tp.RETIRED_OWNERS and tp.specialists_retired_on(organization_id):
        return RUN_CHECK_RETIRED

    from acb_auth import UserContext, UserRole, assert_can_run_agent
    from acb_auth.access import resolve_access_in_org
    from fastapi import HTTPException

    try:
        access = await resolve_access_in_org(member, organization_id, strict=True)
        assert_can_run_agent(
            UserContext(email=member, role=UserRole.EMPLOYEE,
                        organization_id=organization_id, access=access),
            agent,
        )
    except HTTPException:
        return RUN_CHECK_DENIED
    except Exception as exc:  # a failed read starts no run
        _log.warning("projects.agent_dispatch_access_failed", agent=agent,
                     error=(str(exc) or type(exc).__name__)[:300])
        return RUN_CHECK_FAILED
    return RUN_CHECK_OK


def _refusal(member: str, agent: str, verdict: str) -> tuple[str, str, str]:
    """``(state, reason, body)`` of the row of a run that did not start."""
    if verdict == RUN_CHECK_DENIED:
        return ("refused", "agents:run",
                REFUSED_BODY.format(member=member, agent=agent))
    if verdict == RUN_CHECK_RETIRED:
        return "refused", RUN_CHECK_RETIRED, RETIRED_BODY.format(agent=agent)
    return "not_started", RUN_CHECK_FAILED, CHECK_FAILED_BODY.format(agent=agent)


def _log_refusal(task_id: str, agent: str, member: str, verdict: str) -> None:
    if verdict == RUN_CHECK_RETIRED:
        _log.warning("projects.agent_dispatch_retired",
                     task_id=task_id, agent=agent, member=member)
        return
    _log.warning(
        "projects.agent_dispatch_not_permitted" if verdict == RUN_CHECK_DENIED
        else "projects.agent_dispatch_check_failed",
        task_id=task_id, agent=agent, member=member,
        permission=f"agents:run:{agent}",
    )


async def _run_checked(
    db: Any, organization_id: str, task_id: str, agents: list[str], member: str,
) -> list[str]:
    """The agents of *agents* that pass :func:`run_check` (H-444 gap 4).

    Each other agent gets one row (:func:`_refused_row`) and gives its pair
    of :data:`_LIVE` back. An event with no member is gap 1's case, so its
    agents go on to ``_admit`` unchecked, and ``_admit`` refuses them.
    """
    if not member:
        return agents
    passed: list[str] = []
    for name in agents:
        verdict = await run_check(member, name, organization_id)
        if verdict == RUN_CHECK_OK:
            passed.append(name)
            continue
        await _refused_row(db, task_id, name, member, verdict)
        _LIVE.discard((task_id, name))
    return passed


async def _refused_row(
    db: Any, task_id: str, agent: str, member: str, verdict: str,
) -> None:
    """The one row of an agent that :func:`run_check` did not pass, written
    in the session of :func:`on_event` (H-444 gap 4)."""
    _log_refusal(task_id, agent, member, verdict)
    state, reason, body = _refusal(member, agent, verdict)
    await record_activity(
        db, activity_type="agent_run", created_by=f"{AGENT_PREFIX}{agent}",
        task_id=task_id, body=body,
        meta={"agent": agent, "state": state, "reason": reason, MEMBER_KEY: member},
    )
