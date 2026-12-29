"""Projects · the agent summary strip of a project (WS-55 EA-13e, EA3-43).

Spec: ``project-docs/specs/external_agent_access.md`` §12.2 item 4.

    GET /projects/{project_id}/agent-summary

Five counts over the tasks of the project and its subprojects that the CALLER
may see: ``queued``, ``working``, ``waiting_on_you``, ``in_review`` and
``merged_this_week``. The Projects board draws them above the board, and each
count is a button that sets the matching filter.

⚠️ **One scope, three reads.** The visible tasks come from the same two clauses
as ``GET /projects/tasks`` (``task_visibility_clause`` and the default archive
and triage exclusions), so a count never names a task that the board hides.
Each count is the number of tasks that ``filters.agent_focus_clause`` keeps.
``GET /projects/tasks?agent_focus=`` filters by the SAME text, which reads
``filters.agent_state_sql`` (the pill on a card). So the strip, the card and
the list behind a click cannot disagree.
The route reads the tenant from the session only (R5, R11), and the session
binds RLS.

⚠️ **The runs flag.** While ``agent_runs_enabled`` is off, the cards show no
pill, so the three state counts read 0 here too. The two pull request counts
do not depend on the flag.

    GET /projects/agents/overview

**The member view of agents (WS-AGA AGA-7, ``agents_view.md`` §3 and §4).**
One row for each agent that the caller may see: the name, a one-line job, the
source, the state, the count of runs, the last run and the last error in plain
words. It is not a mode of the summary above. The summary counts the tasks of
ONE project, and a path id that the caller cannot see answers 404. The
overview reads the whole organization, and most of its agents hold no task.

* **Three sources.** ``built_in`` is the code registry of
  ``gateway.routes.agent``, with the label "shared by Metorite". ``org`` is a
  row of ``dynamic_agents`` of the bound tenant. ``external`` is an outside
  agent, one row for each ``client_via`` of the task runs in
  ``pm_agent_runs``. Its name is ``agent_oauth.client_label(via)``, the one
  label seam of the run pill. The self-declared ``client_name`` of its
  connection never names it, because any host can declare "Claude Code".
* **The state.** An outside agent is ``waiting_on_person`` while one of its
  open runs is ``awaiting``, ``working`` while one is queued or in one of
  ``filters.WORKING_STATES``, and ``idle`` otherwise. A built-in or org agent
  is ``working`` while the live presence of the tenant
  (``acb_common.active_runs``) holds a run of it, and ``idle`` otherwise.
* **D12 (§4).** Each run read sits inside ``task_visibility_clause``. An admin
  (``data:org:read``) sees every run of the organization. A lead also sees
  the runs on the tasks of the projects they lead, through
  ``authority.led_projects``, the one reader of ``pm_projects.lead``. A member
  sees the runs on their own tasks (created by them or assigned to them) and
  their own runs. The live presence counts only the caller's own runs, unless
  the caller is an admin.
* **No cost (§3).** The rows hold no cost and no credit field. A cost that
  nobody measured is "not measured", never zero, and AGA-15 adds it.
* **Dark (AGA-6).** :func:`agents_view_allowed` is the one reader of
  ``AGENTS_VIEW_ORGS``. Off, the route answers 404 before it opens a session.
* The route reads the tenant from the session only (R5), and it writes
  nothing.

    GET /projects/agents/overview?shape=map[&project_id=...][&show_quiet=true]

**The map read (WS-MCP SW-102, ``agent_coordination.md`` §3.12.2).** The
people, the session nodes and the open runs that the caller may see, for the
Map view and the Agents view of a project. It is a shape of the overview, not
a second route.

* **One rule of what the caller sees.** The map reads :data:`_SEEN_RUNS_SQL`,
  so it shows no run that the overview does not count (§3.12.4 rule 1).
* **A session node** keys on the person, the connection and the name, or on
  the session key when the run has no name. Its id is an opaque hash. The
  session key, an address and a model never leave the server.
* **Quiet runs fold.** A run with no event for 2 hours counts in its session
  and is listed only with ``show_quiet=true``. A run that waits never folds.
  An ended run is not on the map. At most :data:`MAP_RUNS_MAX` runs, and
  ``truncated`` says that more exist.
* **A project.** ``project_id`` keeps the runs on the tasks of the project and
  of each project under it, through :data:`_SUBTREE_SQL`. A project that the
  caller cannot see answers the same 404 as the flag off.
* **Dark.** ``AGENTS_VIEW_ORGS`` is checked first, then
  :func:`agent_map_allowed`, the one reader of ``AGENT_MAP_ORGS``. Off, the
  map answers 404 and the plain overview does not change.
* **Handoffs (SW-118).** ``handoffs`` lists the "handed to" lines of the
  handoff notes of the last 24 hours (:data:`_MAP_HANDOFFS_SQL`), in each of
  the three shapes. The giver and an agent taker come through the ONE
  ``seen`` text. ``lines`` keeps the contract of SW-107.

    GET /projects/agents/overview?shape=map&detail=summary
    GET /projects/agents/overview?shape=map&detail=tree
    GET /projects/agents/overview?shape=map&session=<node id>

**The map at scale (WS-MCP AMR-4, ``agent_coordination.md`` §3.12.9).** Two
more reads of the same map, for the Agents view of a large fleet. They act
only for an org that ``AGENT_LENSES_ORGS`` holds. For any other org the two
values are not read, and the answer is the map of SW-102.

* ``detail=summary``. Each session node with ONE lead run, a count of its
  sub-agents (:data:`MAP_SUBAGENT_KEYS`), a count of its jobs
  (:data:`MAP_JOB_KEYS`, SW-116) and the number and the title of at
  most :data:`MAP_SUMMARY_TASKS_MAX` of its tasks (:data:`MAP_TASK_KEYS`), so
  the find box reaches each of them. ``children`` is empty. A session
  with no open run whose newest ended run failed or completed in the last
  :data:`MAP_ENDED_WINDOW_S` seconds reads ``failed`` or ``done``.
* ``session=<node id>``. The runs and the sub-agents of that one node. A node
  that the caller may not see gives the empty map, never an error of its own.
* ``detail=tree`` (AMR-7, task 4208). The summary, and the sub-agent rows of
  each listed session, at most :data:`MAP_TREE_SUBAGENTS_MAX` for a session
  and :data:`MAP_TREE_NODES_MAX` nodes in all. ``truncated_counts`` says how
  many sessions and sub-agents the caps left out. It is the ONE read of the
  summary with one more statement, so the reach stays the ONE ``seen`` text.
  AMR-6 (task 4205): the same statement gives the jobs of SW-116 as rows, in
  the same caps. A job that ended more than :data:`MAP_TREE_JOB_FOLD_S`
  seconds ago folds, and ``truncated_counts`` gains ``jobs``.
* AMR-5b (§3.12.8, G8). ``detail=summary`` with a ``project_id`` adds a context
  row (:data:`MAP_CONTEXT_KEYS`) for an orchestrator of a listed lane whose run
  is outside the project. The ONE ``seen`` text with no project filter decides
  it, so a dispatcher that the caller cannot see adds no row and no line.
* MCAP-6a (§3.12.19). While ``AGENT_MACHINE_STATE_ORGS`` holds the org, the
  plain map, the summary and the tree get ``machines``: the machines that are
  down, and the state of each machine of a listed session
  (:func:`_map_machines`). Off, no read gets the key.
* SW-107c (§3.12.10, "Node lifetime"). The plain map, the summary and the
  tree also list the session node of a run D in ``seen`` that an open run of
  a listed node names as its dispatcher, when no other rule lists that node.
  The node reads ``done`` or ``failed`` and counts no run. The keep read
  (:data:`_MAP_KEEP_SQL`) takes those runs by id, in ONE more statement.

    GET /projects/agents/overview?shape=reviews&pr=<owner/repo#N>
    GET /projects/agents/overview?shape=reviews[&session=...|&run=...][&project_id=...][&days=28]

**The review-round read (WS-SF SF-10b, ``software_factory.md`` §5.3).** The
share of the pull requests that passed the first review, and the rounds of one
pull request, from the review record of SF-10. It is a shape of the overview,
not a second route, and it writes nothing.

* **The unit** is one pull request. It passed the first review when each
  round-1 record of it is ``approve``. The verdict of its row is the worst
  round-1 verdict. A later round changes nothing.
* **D12.** A pull request with one round-1 record under a run that the caller
  cannot see is left out, with no count of it. The check reads the ONE ``seen``
  text with no project, session or run filter. Those filters pick the owner
  run only: the run of the earliest round-1 record.
* **The counts** cover the whole group in SQL, so no cap changes the share.
  Below ``capacity_advice.FLOOR_ITEMS`` the two figures are null.
* **Behind the flags of the map**, so it is live where the map is live. One
  statement, :data:`_REVIEW_ROUNDS_SQL`, is the one reader of the record.

    GET /projects/agents/{agent_key}/runs

**The drill-down of one agent (WS-AGA AGA-9, ``agents_view.md`` §4).** At
most :data:`RUNS_MAX` lean runs, newest first: the id, the state, the start,
the end, the run time in seconds and, for a task run, the task id and its
title. It is a list, not a third summary.

* **The key.** ``agent_key`` is a ``key`` of the overview.
  :func:`parse_agent_key` checks its shape before any read, and each value
  is a bound parameter.
* **What a run is.** An outside agent: its task runs in ``pm_agent_runs``,
  through the SAME ``seen`` text as the overview (:data:`_SEEN_RUNS_SQL`), so
  the drill-down never shows a run that the overview does not count. A
  built-in or org agent: its chat runs in ``agent_run``, by ``agent_name``.
  An admin reads every run of the org. Any other caller reads their own runs
  only, the rule of the live presence above.
* **Lean (§4).** No row holds the trace, the traceback, the tool list, the
  model or the stored error text of ``agent_run``. The trace stays
  executive-only at ``/debug/runs/{run_id}``. A task run carries the one
  line of :func:`_external_error`, as the overview does.
* **No oracle.** An unknown key, a key of another org, a key out of the
  caller's reach, a key of a bad shape and the flag off all answer the SAME
  404, and its body names no input.
"""

from __future__ import annotations

import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import datetime
from types import SimpleNamespace
from typing import Any

from acb_auth import UserContext, agent_oauth, get_current_user
from acb_common import active_runs, get_settings
from acb_common.brand import branded
from acb_common.capacity_advice import FLOOR_ITEMS
from acb_common.db import current_tenant
from fastapi import Depends, HTTPException
from gateway import agent_places
from gateway.agent_lenses_flag import agent_lenses_allowed
from gateway.routes.projects import agent_notices, limit_pause, machine_state
from gateway.routes.projects.agent_runs import (
    AGENT_HOST_KINDS,
    AGENT_RUN_ROLES,
    CHILD_COLUMNS,
    REVIEW_PR_MAX,
    REVIEW_PR_PATTERN,
    RUN_TOPOLOGIES,
    holds_stand_in_role,
    may_end_any,
)
from gateway.routes.projects.analytics import cycle_cte_sql
from gateway.routes.projects.analytics_agents import (
    _TODAY_UTC,
    RUN_AGENT_SECONDS_SQL,
    RUN_MEASURED_SQL,
    run_time_joins_sql,
)
from gateway.routes.projects.authority import led_projects
from gateway.routes.projects.core import (
    CLOSING_CATEGORIES,
    COMPLETED_CATEGORY,
    STARTED_CATEGORY,
    _tenant_session,
    actor,
    load_visible_project,
    resolve_visibility,
    router,
    task_visibility_clause,
    triage_exclusion_clause,
    visible_project_paths,
)
from gateway.routes.projects.filters import (
    AGENT_FOCI,
    AGENT_FOCUS_ME,
    AGENT_RUN_OPEN_STATUSES,
    AGENT_RUN_STATE_SQL,
    BOUND_ORG_SQL,
    WORKING_STATES,
    agent_focus_clause,
    agent_runs_enabled,
    box_checked_sql,
    connection_gone_sql,
    host_source_of,
    run_life_at_sql,
    waiting_of,
)
from gateway.wait_share_flag import wait_share_allowed
from sqlalchemy import text

#: ``scope`` is the CTE of the visible tasks. Each count is the number of
#: those tasks that ``filters.agent_focus_clause`` keeps, so a count is the
#: ``total`` of the list under the same focus (WS-55 EA-13e, task #986).
#: The project ``:pid`` and each project under it, as the CTE ``sub``. ONE
#: text: the summary below and the map of SW-102 with a ``project_id`` read it.
_SUBTREE_SQL = """sub AS (
    SELECT id FROM pm_projects WHERE id = CAST(:pid AS uuid)
    UNION ALL
    SELECT p.id FROM pm_projects p JOIN sub s ON p.parent_project_id = s.id
)"""

_SUMMARY_SQL = """
WITH RECURSIVE """ + _SUBTREE_SQL + """, scope AS (
    SELECT t.id
      FROM pm_tasks t
     WHERE {visible}
       AND t.project_id IN (SELECT id FROM sub)
       AND t.archived_at IS NULL
       AND EXISTS (SELECT 1 FROM pm_projects pp
                    WHERE pp.id = t.project_id AND pp.archived_at IS NULL)
       AND {triage}
)
SELECT
  (SELECT count(*) FROM pm_tasks t JOIN scope sc ON sc.id = t.id WHERE {queued}) AS queued,
  (SELECT count(*) FROM pm_tasks t JOIN scope sc ON sc.id = t.id WHERE {working}) AS working,
  (SELECT count(*) FROM pm_tasks t JOIN scope sc ON sc.id = t.id WHERE {waiting}) AS waiting_on_you,
  (SELECT count(*) FROM pm_tasks t JOIN scope sc ON sc.id = t.id WHERE {review}) AS in_review,
  (SELECT count(*) FROM pm_tasks t JOIN scope sc ON sc.id = t.id WHERE {merged}) AS merged_this_week
"""


@router.get("/{project_id}/agent-summary")
async def agent_summary(
    project_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, int]:
    """The five counts of one project, over the tasks the caller can see.

    A project the caller cannot see answers 404, as the list does. The caller
    is the session's member, never a name from the request.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await load_visible_project(db, vis, project_id)
        sql = _SUMMARY_SQL.format(
            visible=task_visibility_clause(vis),
            triage=triage_exclusion_clause(),
            # SW-121e: the role test of a stand-in comes from the session.
            **{focus: agent_focus_clause(focus, stand_in_role=holds_stand_in_role(user))
               for focus in AGENT_FOCI},
        )
        row = (await db.execute(text(sql), {
            **vis.params,
            "pid": project_id,
            AGENT_FOCUS_ME: actor(user).strip().lower(),
        })).fetchone()
    return _counts(row)


def _counts(row: Any) -> dict[str, int]:
    keys = ("queued", "working", "waiting_on_you", "in_review", "merged_this_week")
    return {key: int(getattr(row, key, 0) or 0) for key in keys}


# ── WS-AGA AGA-6 and AGA-7: the member view of agents ───────────────────────


def agents_view_allowed(organization_id: str | None) -> bool:
    """True when ``AGENTS_VIEW_ORGS`` holds the org, or holds ``*``. Default OFF.

    The one reader of the flag (AGA-6). The org comes from the session, never
    from request input (R5). It reads ``get_settings()`` on each call, so a
    flag reload applies a change with no restart (``docs/flag_reload.md``).
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "agents_view_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def agent_map_allowed(organization_id: str | None) -> bool:
    """True when ``AGENT_MAP_ORGS`` holds the org, or holds ``*``. Default OFF.

    The one reader of the flag of the map (SW-102, ``agent_coordination.md``
    §5.12). ``shape=map`` needs this flag AND :func:`agents_view_allowed`.
    The org comes from the session, never from request input (R5). It reads
    ``get_settings()`` on each call, so a flag reload applies a change.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "agent_map_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def agent_bulk_release_allowed(organization_id: str | None) -> bool:
    """True when ``AGENT_BULK_RELEASE_ORGS`` holds the org, or holds ``*``.
    Default OFF.

    The one reader of the flag of the release of a session (SW-62 item 4,
    task 4137). Off, ``POST /projects/agents/sessions/{node_id}/release``
    answers 404, and the ``session=`` read says ``can_release: false``. On, it
    says true only to a caller who may end one open run of the node. The
    org comes from the session, never from request input (R5). It reads
    ``get_settings()`` on each call, so a flag reload applies a change.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "agent_bulk_release_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def agent_person_review_allowed(organization_id: str | None) -> bool:
    """True when ``AGENT_PERSON_REVIEW_ORGS`` holds the org, or holds ``*``.
    Default OFF.

    The one reader of the flag of a review record from a person (SF-10c,
    task 4387, ``software_factory.md`` §5.3). Off, a person's call of
    ``POST /projects/agent-runs/{run_id}/jobs`` answers the one 404 before
    any read. The agent arm of the route does not read it. The org comes
    from the session, never from request input (R5). It reads
    ``get_settings()`` on each call, so a flag reload applies a change.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "agent_person_review_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


#: The label of an agent that Metorite ships to each organization (§4).
SHARED_LABEL = branded("shared by Metorite")

#: The three sources of an agent (AGA-7).
SOURCES: tuple[str, ...] = ("built_in", "org", "external")

#: The three states of an agent (AGA-7).
STATES: tuple[str, ...] = ("working", "idle", "waiting_on_person")

#: The longest job line and error line, in characters.
LINE_MAX = 140

#: The most outside agents in one answer. A tenant with more is cut, and
#: ``truncated`` says so.
EXTERNAL_MAX = 200

#: The one-line job of an outside agent. Its connection holds no job text.
EXTERNAL_JOB = "An outside agent that works on tasks in Projects for a member."

_OPEN = ", ".join(f"'{s}'" for s in AGENT_RUN_OPEN_STATUSES)
_BUSY = ", ".join(f"'{s}'" for s in ("queued", *WORKING_STATES))

#: The task runs that the caller may see (§4). ONE text: the overview groups
#: them for each outside agent, and the drill-down (AGA-9) lists the runs of
#: one. ``{visible}`` is ``task_visibility_clause`` and ``{reach}`` is the D12
#: arm of :func:`_reach_sql`. ``{only}`` is empty for the overview, and
#: :data:`_ONE_AGENT` for the drill-down. The map (SW-102) sets it to
#: :data:`_IN_SUBTREE` for a ``project_id``. The org predicate is defence in
#: depth beside FORCE RLS, which the session binds. ``session_key`` stays
#: inside SQL: no reader of ``seen`` puts it in an answer. SW-106: the
#: machine, its kind and the model (``agent_host``, ``agent_host_kind`` and
#: ``agent_model``) are display data. ``box_checked`` is True when the
#: connection of the run is a box token (``credential = 'box'``), the one
#: proof of a machine (``agent_coordination.md`` §3.12.3). The run reads
#: share the text (``filters.box_checked_sql``, task 3887). SW-59a: ``role``
#: is the role of the session, display data too. SW-115: ``topology`` is
#: the topology record of a team, display data too. No ``WHERE`` arm reads
#: any of them. Fence: ``test_agent_label_fence.py``. SW-117: the holder
#: of a wait (``waiting_ref_kind``, ``waiting_ref_target``) is display data
#: too. No ``WHERE`` arm reads it, and :func:`_wait_ref_out` gives its target
#: only to a viewer who may see it.
_SEEN_RUNS_SQL = """
    SELECT r.id, r.client_via, r.status, r.created_at, r.task_id,
           r.member_email, r.connection_id, r.agent_label, r.session_key,
           r.agent_host, r.agent_host_kind, r.agent_model, r.role, r.topology,
           r.waiting_on, r.waiting_until, r.waiting_ref_kind, r.waiting_ref_target,
           """ + box_checked_sql("r") + """ AS box_checked,
           r.dispatched_by_run_id,
           t.task_number AS name_no, t.title AS name_title,
           """ + run_life_at_sql("r") + """ AS life_at,
           {state} AS state,
           COALESCE(r.started_at, r.created_at) AS run_at,
           COALESCE(r.ended_at, r.last_activity_at) AS ended_at,
           r.error_metadata->>'body' AS error_body,
           {gone} AS connection_gone
      FROM pm_agent_runs r
      JOIN pm_tasks t ON t.id = r.task_id
     WHERE r.task_id IS NOT NULL
       AND r.organization_id = CAST(:vis_org AS uuid)
       AND {visible}
       AND {reach}{only}
"""

#: The ``{only}`` of the drill-down: the runs of one outside agent.
_ONE_AGENT = "\n       AND r.client_via = :via"

#: A run of ``seen`` that reads as an error (AGA-7): it failed, or it is open
#: on a revoked or expired connection. ONE text for the overview and the
#: drill-down.
_ERR_SQL = f"(status = 'failed' OR (status IN ({_OPEN}) AND connection_gone))"

#: The task runs that the caller may see, one row for each outside agent.
_EXTERNAL_SQL = "WITH seen AS (" + _SEEN_RUNS_SQL + """), agg AS (
    SELECT client_via,
           count(*) AS runs,
           bool_or(status IN ({open}) AND state = 'awaiting') AS waiting,
           bool_or(status IN ({open}) AND state IN ({busy})) AS busy,
           (array_agg(run_at ORDER BY created_at DESC, id DESC))[1] AS last_at,
           (array_agg(state ORDER BY created_at DESC, id DESC))[1] AS last_state
      FROM seen GROUP BY client_via
), err AS (
    SELECT DISTINCT ON (client_via) client_via, status AS err_status,
           error_body, connection_gone AS err_gone, ended_at AS err_at
      FROM seen
     WHERE """ + _ERR_SQL + """
     ORDER BY client_via, created_at DESC, id DESC
)
SELECT agg.*, err.err_status, err.error_body, err.err_gone, err.err_at
  FROM agg LEFT JOIN err USING (client_via)
 ORDER BY agg.last_at DESC NULLS LAST, agg.client_via
 LIMIT :cap
"""

#: The newest task runs of one outside agent that the caller may see
#: (AGA-9). ``shown`` names the error columns as :func:`_external_error`
#: reads them. Each task is one that ``seen`` lets the caller see, so a run
#: on a task that the caller cannot see is left out, never masked.
_AGENT_RUNS_SQL = "WITH seen AS (" + _SEEN_RUNS_SQL + """), shown AS (
    SELECT id, status, state, created_at, run_at, ended_at, task_id,
           error_body, connection_gone AS err_gone, ended_at AS err_at,
           CASE WHEN """ + _ERR_SQL + """ THEN status END AS err_status
      FROM seen
     ORDER BY created_at DESC, id DESC
     LIMIT :cap
)
SELECT shown.*, t.title AS task_title
  FROM shown
  JOIN pm_tasks t ON t.id = shown.task_id
 ORDER BY shown.created_at DESC, shown.id DESC
"""

#: The chat runs of one built-in or org agent in the durable store
#: ``agent_run`` (AGA-9), by ``agent_name``. Lean columns only: never
#: ``trace``, ``error_traceback``, ``error_message``, ``tool_summary`` or
#: ``model``. ``{reach}`` is :func:`_reach_sql` with no task. The org
#: predicate is defence in depth beside FORCE RLS, which the session binds.
_CHAT_RUNS_SQL = """
SELECT ar.run_id AS id, ar.status, ar.started_at, ar.ended_at, ar.duration_ms
  FROM agent_run ar
 WHERE ar.organization_id = CAST(:vis_org AS uuid)
   AND ar.agent_name = :name
   AND {reach}
 ORDER BY ar.started_at DESC NULLS LAST, ar.run_id DESC
 LIMIT :cap
"""

#: The agents that the org registered (``dynamic_agents``, tenant-scoped).
_ORG_AGENTS_SQL = (
    "SELECT name, description FROM dynamic_agents"
    " WHERE organization_id = CAST(:vis_org AS uuid) ORDER BY name"
)


def _reach_sql(admin: bool, *, runner: str = "r.member_email", task: str | None = "t") -> str:
    """The D12 arm of a run read (§4). ONE rule for each run read here.

    An admin sees every visible run. Any other caller sees their own runs
    (*runner* is the member of the run), the runs on their own tasks and the
    runs on the tasks of the projects they lead (``:led``, from
    :func:`authority.led_projects`), over the task alias *task*.

    A chat run of ``agent_run`` has no task (``task=None``). Then only the
    first arm holds: a caller who is not an admin reads their own runs, as
    :func:`_live_by_agent` counts the live presence.
    """
    if admin:
        return "true"
    own = f"lower({runner}) = :me"
    if task is None:
        return f"({own})"
    return (
        f"({own}"
        f" OR lower({task}.created_by) = :me"
        " OR EXISTS (SELECT 1 FROM pm_task_assignees a"
        f"             WHERE a.task_id = {task}.id AND lower(a.assignee) = :me)"
        f" OR {task}.project_id = ANY(CAST(:led AS uuid[])))"
    )


def _line(value: Any, fallback: str = "") -> str:
    """One line of plain text: no control or format character, one space
    between words, at most :data:`LINE_MAX` characters."""
    raw = "".join(" " if unicodedata.category(ch)[0] == "C" else ch for ch in str(value or ""))
    line = re.sub(r"\s+", " ", raw).strip()
    if len(line) > LINE_MAX:
        line = line[: LINE_MAX - 1].rstrip() + "…"
    return line or fallback


def _when(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value) if value else None


def _split_description(name: str, description: str) -> tuple[str, str]:
    """``(name, job)`` from a registry description such as
    ``"Projects Assistant — the AI chat inside the Projects app. ..."``.

    The part before the dash is the name. The first sentence after it is the
    job. A description with no dash keeps the slug as the name.
    """
    text_ = _line(description)
    title, job = name, text_
    for dash in (" — ", " - "):
        if dash in text_:
            head, tail = text_.split(dash, 1)
            if head.strip():
                title, job = head.strip(), tail.strip()
            break
    job = re.split(r"(?<=[.!?])\s", job, maxsplit=1)[0].strip()
    if job and job[0].islower():
        job = job[0].upper() + job[1:]
    return _line(title, name), _line(job, "No job description yet.")


def _external_error(row: Any, *, subject: str = "The last run") -> dict[str, Any] | None:
    """The last error of an outside agent, in plain words: what happened, and
    the next step (AGA-7). ``None`` when no visible run failed.

    The drill-down (AGA-9) shapes the error of each run here too, with the
    *subject* "This run". The agent's text is one :func:`_line`, never more.
    """
    status = getattr(row, "err_status", None)
    if status is None:
        return None
    if getattr(row, "err_gone", False) and status != "failed":
        return {
            "at": _when(getattr(row, "err_at", None)),
            "what": "The connection of this agent was revoked or has expired, "
                    "so its run cannot go on.",
            "next_step": "Connect the agent again in Integrations, AI agents, "
                         "then start it again on the task.",
        }
    reason = _line(getattr(row, "error_body", None))
    what = (f"{subject} failed. The agent said: {reason}" if reason
            else f"{subject} failed, and the agent gave no reason.")
    return {
        "at": _when(getattr(row, "err_at", None)),
        "what": what,
        "next_step": "Open the task to read the run, then start the agent again.",
    }


def _external_state(row: Any) -> str:
    if getattr(row, "waiting", False):
        return "waiting_on_person"
    if getattr(row, "busy", False):
        return "working"
    return "idle"


def _live_by_agent(runs: list[dict[str, Any]], me: str, admin: bool) -> dict[str, list[dict[str, Any]]]:
    """The live presence of the tenant, by agent name. A caller who is not an
    admin counts only their own runs (D12)."""
    out: dict[str, list[dict[str, Any]]] = {}
    for run in runs:
        if not admin and str(run.get("user") or "").strip().lower() != me:
            continue
        out.setdefault(str(run.get("agent") or ""), []).append(run)
    return out


def _cast_row(
    *, name: str, description: str, source: str, live: list[dict[str, Any]],
) -> dict[str, Any]:
    title, job = _split_description(name, description)
    newest = max((str(r.get("ts") or "") for r in live), default="")
    return {
        "key": f"{source}:{name}",
        "name": title,
        "agent": name,
        "job": job,
        "source": source,
        "label": SHARED_LABEL if source == "built_in" else None,
        "state": "working" if live else "idle",
        "runs": len(live),
        "last_run": {"at": newest or None, "state": "working"} if live else None,
        "last_error": None,
    }


def _builtin_registry() -> list[dict[str, Any]]:
    """The code registry of the built-in agents. It reads no database."""
    # A lazy import: `gateway.routes.agent` is a heavy module of another router.
    from gateway.routes.agent import _AGENT_REGISTRY

    return [dict(a) for a in _AGENT_REGISTRY]


def _builtin_names() -> frozenset[str]:
    """The names of the built-in agents, as the overview writes their keys."""
    return frozenset(
        name for name in (str(a.get("name") or "").strip() for a in _builtin_registry()) if name
    )


#: The one body of a 404 here. It names no input, so an unknown key, a key
#: of another org, a key out of reach and the flag off read the same (AGA-9).
NOT_FOUND = "Not Found"


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail=NOT_FOUND)


async def _map_shape(
    user: UserContext, project_id: str | None, show_quiet: str | None,
    detail: str | None, session: str | None,
) -> dict[str, Any]:
    """``shape=map``: the flag, the checks and the one of the three map reads.

    ``detail`` and ``session`` act only for an org that ``AGENT_LENSES_ORGS``
    holds (AMR-4). Each miss is the one 404 of :func:`_not_found`.
    """
    org = getattr(user, "organization_id", None)
    if not agent_map_allowed(org):
        raise _not_found()
    parsed = parse_map_query(project_id, show_quiet)
    if parsed is None:
        raise _not_found()
    pid, quiet = parsed
    if agent_lenses_allowed(org):
        extra = parse_map_extra(detail, session)
        if extra is None:
            raise _not_found()
        wanted, node_id = extra
        if wanted is not None:
            # AMR-18: one suggestion of the capacity advisor, from this answer only.
            from gateway.routes.projects.capacity_advice_map import attach_capacity_advice

            return await attach_capacity_advice(await _agent_map_summary(
                user, project_id=pid, tree=wanted == MAP_DETAIL_TREE), pid, user)
        if node_id is not None:
            return await _agent_map_session(user, project_id=pid, node_id=node_id)
    return await _agent_map(user, project_id=pid, show_quiet=quiet)


@router.get("/agents/overview")
async def agents_overview(
    shape: str | None = None,
    project_id: str | None = None,
    show_quiet: str | None = None,
    detail: str | None = None,
    session: str | None = None,
    pr: str | None = None,
    run: str | None = None,
    days: str | None = None,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Every agent that the caller may see, its state and its last run (AGA-7).

    Off for the org (``AGENTS_VIEW_ORGS``), it answers 404. The org and the
    caller are the session's, never a value from the request (R5).

    ``shape=map`` is the map read of SW-102 (:func:`_agent_map`). It needs
    ``AGENT_MAP_ORGS`` too, and off it answers the same 404. ``project_id``
    and ``show_quiet`` act on the map only. Any other ``shape`` is 404.

    AMR-4: for an org that ``AGENT_LENSES_ORGS`` holds, ``detail=summary`` is
    :func:`_agent_map_summary` and ``session`` is :func:`_agent_map_session`
    (:func:`parse_map_extra`). For any other org, the two values are not read.

    SF-10b: ``shape=reviews`` is the review-round read (:func:`_agent_reviews`),
    behind the same two flags. It takes ``pr`` alone, or ``session`` or
    ``run``, with ``project_id`` and ``days`` (:func:`parse_review_query`). It
    does not read ``show_quiet`` or ``detail``. The map and the plain overview
    do not read ``pr``, ``run`` or ``days``.

    The query values are raw strings with no FastAPI check, so a bad
    value never answers 422 before the flags. The flags come first, then
    :func:`parse_map_query`. Each miss is the one 404 body, which echoes no
    input.
    """
    org = getattr(user, "organization_id", None)
    if not agents_view_allowed(org):
        raise _not_found()
    if shape == "map":
        # SW-119: the stage of the task of each listed run (``work_stage``).
        from gateway.routes.projects.work_stage import attach_map_stages

        return await attach_map_stages(
            await _map_shape(user, project_id, show_quiet, detail, session))
    if shape == "reviews":
        return await _review_shape(
            user, pr=pr, session=session, run=run, project_id=project_id, days=days)
    if shape not in (None, ""):
        raise _not_found()
    me = actor(user).strip().lower()
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        admin = bool(vis.unrestricted)
        led = sorted(await led_projects(db, user)) if not admin else []
        external: list[Any] = []
        if agent_runs_enabled():
            sql = _EXTERNAL_SQL.format(
                state=AGENT_RUN_STATE_SQL, gone=connection_gone_sql("r"),
                visible=task_visibility_clause(vis), reach=_reach_sql(admin),
                only="", open=_OPEN, busy=_BUSY,
            )
            external = list((await db.execute(text(sql), {
                **vis.params, "me": me, "led": led, "cap": EXTERNAL_MAX + 1,
            })).fetchall())
        org_agents = list((await db.execute(
            text(_ORG_AGENTS_SQL), {"vis_org": vis.organization_id},
        )).fetchall())
    live = _live_by_agent(await active_runs(organization_id=vis.organization_id), me, admin)

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in _builtin_registry():
        name = str(entry.get("name") or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        rows.append(_cast_row(name=name, description=str(entry.get("description") or ""),
                              source="built_in", live=live.get(name, [])))
    for entry in org_agents:
        name = str(getattr(entry, "name", "") or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        rows.append(_cast_row(name=name, description=str(getattr(entry, "description", "") or ""),
                              source="org", live=live.get(name, [])))
    for row in external[:EXTERNAL_MAX]:
        via = str(row.client_via)
        rows.append({
            "key": f"external:{via}",
            # The one label seam, as on the run pill. The self-declared
            # client_name of the connection never names an agent.
            "name": _line(agent_oauth.client_label(via), "Agent"),
            "agent": via,
            "job": EXTERNAL_JOB,
            "source": "external",
            "label": None,
            "state": _external_state(row),
            "runs": int(row.runs or 0),
            "last_run": {"at": _when(row.last_at), "state": str(row.last_state)},
            "last_error": _external_error(row),
        })
    order = {state: i for i, state in enumerate(("waiting_on_person", "working", "idle"))}
    rows.sort(key=lambda r: (order[r["state"]], r["name"].lower()))
    return {
        "agents": rows,
        "count": len(rows),
        "viewer": _viewer(admin, led),
        "truncated": len(external) > EXTERNAL_MAX,
    }


def _viewer(admin: bool, led: list[str]) -> str:
    """The viewer level of §4: ``admin``, ``lead`` or ``member``."""
    return "admin" if admin else ("lead" if led else "member")


# ── WS-MCP SW-102: the map read (agent_coordination.md §3.12) ───────────────

#: The most runs that one map lists, and the most session nodes (§3.12.2).
#: The read fetches one more of each, so the next one sets ``truncated``.
MAP_RUNS_MAX = 300
MAP_SESSIONS_MAX = 300

#: A run with no event for this long folds into its session (§3.12.2). The
#: clock is :func:`filters.run_life_at_sql`, the one run clock.
MAP_QUIET_AFTER_S = 2 * 60 * 60

#: The name of a session with no ``agent_label`` (§3.12.2).
UNNAMED_SESSION = "Unnamed session"

#: The top keys of a map answer, one session node and one listed run.
MAP_KEYS: tuple[str, ...] = (
    "people", "sessions", "runs", "lines", "handoffs", "children", "count", "truncated",
    "viewer",
)
MAP_SESSION_KEYS: tuple[str, ...] = (
    "id", "person", "name", "client", "state", "last_at", "run_count", "quiet_count",
    "quiet_last_at", "role", "team", "topology", "host", "host_kind", "host_source", "model",
)
MAP_RUN_KEYS: tuple[str, ...] = (
    "run_id", "session_id", "task_id", "task_number", "title", "state", "quiet", "age",
    "last_at", "waiting_on", "waiting_until", "waiting_ref",
)
#: SW-117 (§3.12.12). The keys of ``waiting_ref`` of a run: the kind of the
#: holder, and its target or null. It is null while the run does not wait.
MAP_WAIT_REF_KEYS: tuple[str, ...] = ("kind", "target")
#: SW-107. One line of who dispatched whom: from the dispatcher's session
#: node to the session node of the run that it dispatched. SW-115 adds
#: ``kind``, one of :data:`MAP_LINE_KINDS` (:func:`line_kind`).
MAP_LINE_KEYS: tuple[str, ...] = ("from", "to", "kind")
#: SW-115 (§3.12.11). The kinds of a line and of a sub-agent, in snake case.
#: The edge holds a copy (``tools.AGENT_MAP_LINE_KINDS``), and
#: ``test_agent_map_r8.py`` pins the two equal. Display data only.
MAP_LINE_KINDS: tuple[str, ...] = (
    "dispatched_by", "hands_off_to", "verifies", "reviews", "merges")
#: SW-115. The kind of a line to a node whose newest run has no role, or the
#: role ``orchestrator``, and the kind of a sub-agent of any other type.
MAP_LINE_DISPATCHED = "dispatched_by"
#: SW-115. The kind of a line by the role of the newest run of the node at
#: its end (``to``). A role that is not here reads :data:`MAP_LINE_DISPATCHED`.
_LINE_KIND_OF_ROLE: dict[str, str] = {
    "builder": "hands_off_to", "verifier": "verifies", "reviewer": "reviews",
    "merger": "merges",
}
#: SW-118 (§3.12.12). One "handed to" line of a handoff note: from the session
#: node of the run that wrote the note to the node of the taker. ``kind`` is
#: always :data:`MAP_HANDOFF_KIND`. ``taker`` is ``agent`` or ``person``. An
#: agent taker fills ``to`` and leaves ``person`` null. A person taker leaves
#: ``to`` null and goes to the People station, and ``person`` is the address
#: or null (:func:`_handoff_row`). ``at`` is the time of the note.
MAP_HANDOFF_KEYS: tuple[str, ...] = ("kind", "from", "to", "taker", "person", "at")
#: AMR-11 (task 4229). ``session=`` adds ``task_id`` to each handoff line: the
#: task of the note. The giver run is in ``seen``, so the viewer already sees
#: that task. The work path of the dock puts the line on the path of its task.
#: The plain map and the summary keep :data:`MAP_HANDOFF_KEYS`.
MAP_SESSION_HANDOFF_KEYS: tuple[str, ...] = (*MAP_HANDOFF_KEYS, "task_id")
#: SW-118. The one value of ``kind`` of a handoff line.
MAP_HANDOFF_KIND = "handed_to"
#: SW-118. The two values of ``taker`` of a handoff line.
MAP_HANDOFF_TAKERS: tuple[str, ...] = ("agent", "person")
#: SW-118. The most handoff lines of one map. The read fetches one more, so
#: the next one sets ``truncated``.
MAP_HANDOFFS_MAX = 300
#: SW-110. One child run (SW-39) of a listed run: the sub-agent, its state,
#: its OWN model and its age. ``run_id`` is the parent run, the same id as in
#: ``runs``, and ``session_id`` is the node of that run. No machine, session
#: key, connection or address of the child is in it (§3.12.4 rules 4 and 5).
#: SW-116 (§3.12.11) adds ``job_kind`` and ``link``: a job is a child too.
#: Both are NULL for a sub-agent. They are display data only. SW-115 adds
#: ``kind`` (:func:`child_kind`): a word of :data:`MAP_LINE_KINDS` for a
#: sub-agent, and the job kind for a job.
MAP_CHILD_KEYS: tuple[str, ...] = (
    "child_id", "run_id", "session_id", "name", "state", "model", "age", "last_at",
    "job_kind", "link", "kind",
)

#: SW-110. The most child runs that one map lists. The read fetches one more,
#: so the next one sets ``truncated``.
MAP_CHILDREN_MAX = 200

#: SW-110. The name of a child run with no ``agent_label``.
UNNAMED_CHILD = "Sub-agent"

#: SW-110. The state of an open child run on the map, in the words of the run
#: states (``filters.AGENT_RUN_STATE_SQL``). A child has no lease, no wait and
#: no question of its own, so an open child is working. An ended child is not
#: on the map.
MAP_CHILD_STATE = "working"

#: SW-116 (§3.12.11). The state of a job that its parent ended first
#: (``abandoned``, ``agent_runs.JOB_ABANDONED_STATUS``). The status of the
#: parent does not say how the job ended, so the read says ``unknown``. A
#: sub-agent keeps the rule of SW-39 and shows its own status.
MAP_JOB_UNKNOWN_STATE = "unknown"

#: The ``{only}`` of the map with a ``project_id``: the runs on the tasks of
#: the project and of each project under it (the CTE ``sub`` of
#: :data:`_SUBTREE_SQL`). ``seen`` keeps its visibility text as it is.
_IN_SUBTREE = "\n       AND t.project_id IN (SELECT id FROM sub)"

#: The opaque id of a session node (§3.12.2). The node key is the person,
#: the connection and the name, or the session key when the run has no name.
#: The id is the first 24 hex characters of a sha256 of that key and the org.
#: So it holds no session key, and nobody can read the key back from it.
_NODE_SQL = (
    "left(encode(sha256(convert_to(concat_ws('|', CAST(:vis_org AS text),"
    " COALESCE(CAST(seen.connection_id AS text), ''), lower(seen.member_email),"
    " CASE WHEN seen.agent_label IS NOT NULL THEN 'l:' || seen.agent_label"
    " ELSE 'k:' || COALESCE(seen.session_key, '') END), 'UTF8')), 'hex'), 24)"
)

#: The open runs of ``seen``, each with its node and its fold. A run that
#: waits on a person (``awaiting``) or on an agent (``waiting``) never folds.
#: An ended run is not on the map. ``{head}`` is ``WITH``, or for a
#: ``project_id`` it is ``WITH RECURSIVE`` and the subtree.
_MAP_CTE = "{head}seen AS (" + _SEEN_RUNS_SQL + """), live AS (
    SELECT seen.id, seen.client_via, seen.task_id, seen.state, seen.run_at,
           seen.life_at, seen.agent_label, lower(seen.member_email) AS person,
           seen.name_no, seen.name_title,
           seen.agent_host, seen.agent_host_kind, seen.agent_model, seen.box_checked,
           seen.role, seen.topology,
           seen.dispatched_by_run_id, seen.waiting_on, seen.waiting_until,
           seen.waiting_ref_kind, seen.waiting_ref_target,
           """ + _NODE_SQL + """ AS node_id,
           (seen.life_at < now() - interval '{quiet_s} seconds'
            AND seen.state NOT IN ('awaiting', 'waiting')) AS quiet
      FROM seen
     WHERE seen.status IN ({open})
)"""

#: One row for each session node. The order is rule 9 of §3.12.7: a session
#: that waits on a person, then a working one, then a quiet one. SW-106: the
#: machine, its kind and the model come from the NEWEST open run of the node
#: that ``seen`` gives the caller, all four from the one run. SW-59a: the
#: role comes from that run too. SW-115: the topology comes from the newest
#: open run of the node that holds one, with no ``WHERE``: a NULL sorts
#: last. The read names no address
#: (``last_seen_addr``) and no chat table (§3.12.4 rules 4 and 5).
#: ``total_runs`` counts every open run of every node, before the cap.
#: LIMIT-1b: ``newest_run_id`` is the run that gives the machine, so the
#: paused word of the node (:func:`limit_pause.paused_of`) reads the same run.
#: It stays in the server.
#: SW-107c: ``refs`` holds the dispatcher runs of the open runs of the node.
#: They stay in the server: only :data:`_MAP_KEEP_SQL` reads them.
_MAP_SESSIONS_SQL = _MAP_CTE + """
SELECT node_id,
       array_agg(DISTINCT dispatched_by_run_id)
         FILTER (WHERE dispatched_by_run_id IS NOT NULL) AS refs,
       (array_agg(person ORDER BY life_at DESC, id DESC))[1] AS person,
       (array_agg(agent_label ORDER BY life_at DESC, id DESC))[1] AS agent_label,
       (array_agg(name_no ORDER BY life_at DESC, id DESC))[1] AS name_no,
       (array_agg(name_title ORDER BY life_at DESC, id DESC))[1] AS name_title,
       (array_agg(client_via ORDER BY life_at DESC, id DESC))[1] AS client_via,
       (array_agg(agent_host ORDER BY life_at DESC, id DESC))[1] AS agent_host,
       (array_agg(agent_host_kind ORDER BY life_at DESC, id DESC))[1] AS agent_host_kind,
       (array_agg(agent_model ORDER BY life_at DESC, id DESC))[1] AS agent_model,
       (array_agg(box_checked ORDER BY life_at DESC, id DESC))[1] AS box_checked,
       (array_agg(role ORDER BY life_at DESC, id DESC))[1] AS role,
       (array_agg(topology ORDER BY topology IS NULL, life_at DESC, id DESC))[1] AS topology,
       (array_agg(id ORDER BY life_at DESC, id DESC))[1] AS newest_run_id,
       count(*) AS run_count,
       count(*) FILTER (WHERE quiet) AS quiet_count,
       max(life_at) AS last_at,
       max(life_at) FILTER (WHERE quiet) AS quiet_last_at,
       bool_or(state = 'awaiting') AS awaiting,
       bool_or(state = 'waiting') AS waiting,
       bool_and(quiet) AS all_quiet,
       sum(count(*)) OVER () AS total_runs
  FROM live
 GROUP BY node_id
 ORDER BY CASE WHEN bool_or(state = 'awaiting') THEN 0
               WHEN bool_and(quiet) THEN 2 ELSE 1 END,
          max(life_at) DESC NULLS LAST, node_id
 LIMIT :cap
"""

#: The runs that the map lists: the open runs first, newest event first, then
#: the quiet ones. So the cap drops a quiet run before a run that waits, whose
#: clock can be old. ``{fold}`` drops the quiet runs unless the caller asks for
#: them (``show_quiet``).
_MAP_RUNS_SQL = _MAP_CTE + """
SELECT live.id, live.node_id, live.task_id, live.state, live.run_at,
       live.life_at, live.quiet, live.waiting_on, live.waiting_until,
       live.waiting_ref_kind, live.waiting_ref_target,
       t.task_number, t.title AS task_title
  FROM live
  JOIN pm_tasks t ON t.id = live.task_id
 WHERE {fold}
 ORDER BY live.quiet, live.life_at DESC NULLS LAST, live.id DESC
 LIMIT :cap
"""


#: SW-107 (§3.12.3, §3.12.4 rule 1). The lines of who dispatched whom. A
#: line joins the dispatcher's session node to the run's session node, so a
#: line outlives the dispatcher's run while its session has a node. The
#: dispatcher's run must be in ``seen`` too, so a run that the viewer cannot
#: see gives no line and no node. ``:nodes`` holds the listed session nodes.
#: It reads ONE step, never the whole chain: two concurrent claims can make
#: a loop (``agent_runs.set_run_dispatcher``), and one step always ends.
#: SW-115: ``last_at`` is the newest event of the runs of that pair, so the
#: ``team`` of a node is its newest dispatcher (:func:`_teams`). The
#: ``DISTINCT`` stays: one line for each pair of nodes.
_MAP_LINES_SQL = _MAP_CTE + """, node_of AS (
    SELECT seen.id, """ + _NODE_SQL + """ AS node_id FROM seen
)
SELECT DISTINCT d.node_id AS from_id, live.node_id AS to_id,
       max(live.life_at) OVER (PARTITION BY d.node_id, live.node_id) AS last_at
  FROM live
  JOIN node_of d ON d.id = live.dispatched_by_run_id
 WHERE d.node_id <> live.node_id
   AND d.node_id = ANY(CAST(:nodes AS text[]))
   AND live.node_id = ANY(CAST(:nodes AS text[]))
 ORDER BY 1, 2
 LIMIT :cap
"""


#: SW-110 (§3.12.4 rule 1). The child runs of SW-39 under the listed runs.
#: A child is reachable ONLY through ``live``, the open runs of ``seen``. So a
#: child shows only under a parent run that the viewer may see, in the scope
#: of ``project_id``. ``:parents`` holds the ids of the runs that the map
#: lists, so a child of a folded quiet run is not listed either. The child
#: names its own subject, ``kind = 'child'``, and the org of the bound session
#: (``filters.BOUND_ORG_SQL``) beside FORCE RLS. The column list is the one of
#: ``agent_runs.CHILD_COLUMNS``. No reader puts the machine of a child in the
#: answer. An ended child is not on the map.
_MAP_CHILDREN_SQL = _MAP_CTE + """
SELECT """ + CHILD_COLUMNS + """, live.node_id,
       """ + run_life_at_sql("c") + """ AS life_at,
       COALESCE(c.started_at, c.created_at) AS run_at
  FROM live
  JOIN pm_agent_runs c ON c.kind = 'child' AND c.parent_run_id = live.id
   AND c.organization_id = """ + BOUND_ORG_SQL + """
 WHERE c.status IN ({open})
   AND CAST(live.id AS text) = ANY(CAST(:parents AS text[]))
 ORDER BY c.created_at DESC, c.id DESC
 LIMIT :cap
"""


# ── WS-MCP AMR-4: the map at scale (agent_coordination.md §3.12.9) ──────────

#: A session with no open run stays on the summary while its newest run ended
#: in this window, in seconds.
MAP_ENDED_WINDOW_S = 24 * 60 * 60

#: The most session nodes of one summary. One more sets ``truncated``.
MAP_SUMMARY_SESSIONS_MAX = 1000

#: The most distinct sub-agent names of one session on the summary, and the
#: most labels that the read takes to find them.
MAP_SUB_NAMES_MAX = 40
MAP_SUB_NAMES_SCAN = 200

#: The keys of the sub-agent count of a summary session.
MAP_SUBAGENT_KEYS: tuple[str, ...] = ("total", "working", "failed", "done", "names")

#: SW-116. The keys of the job count of a summary session. ``unknown`` counts
#: the jobs that their parent ended first (:data:`MAP_JOB_UNKNOWN_STATE`).
MAP_JOB_KEYS: tuple[str, ...] = ("total", "working", "failed", "done", "unknown")

#: The most tasks that one summary session names. The first is the task of
#: the lead run.
MAP_SUMMARY_TASKS_MAX = 20

#: The keys of one task of a summary session. The title is untrusted text.
MAP_TASK_KEYS: tuple[str, ...] = ("number", "title")

#: The values of ``detail``.
MAP_DETAIL_SUMMARY = "summary"
#: AMR-7 (task 4208). The whole tree: the summary and the sub-agent rows.
MAP_DETAIL_TREE = "tree"
MAP_DETAILS: frozenset[str] = frozenset({MAP_DETAIL_SUMMARY, MAP_DETAIL_TREE})

#: AMR-7. The most sub-agent rows of one session on the tree.
MAP_TREE_SUBAGENTS_MAX = 50
#: AMR-7. The most nodes of one tree: the sessions, the context rows and the
#: sub-agent rows. The sessions keep the cap of the summary and come first.
MAP_TREE_NODES_MAX = 2000
#: AMR-7. The keys of ``truncated_counts``: how many of each the caps left out.
#: AMR-6 (task 4205) adds ``jobs``: the job rows that the caps left out.
MAP_TREE_CUT_KEYS: tuple[str, ...] = ("sessions", "subagents", "jobs")
#: AMR-6 (task 4205). A job that ended more than this many seconds ago folds:
#: the tree gives no row for it. An open job always has a row. The job counts
#: of the summary (:data:`MAP_JOB_KEYS`) still count it.
MAP_TREE_JOB_FOLD_S = 60 * 60
#: AMR-6. The state of an open job that has not started (``created``) on the
#: tree. It is a word of the run states (``filters.AGENT_RUN_STATE_SQL``).
MAP_JOB_QUEUED_STATE = "queued"

#: The shape of a node id (:data:`_NODE_SQL`).
MAP_NODE_ID = re.compile(r"[0-9a-f]{24}")

#: The current runs of ``seen``: each open run, and each run that ended in the
#: window. ``is_open`` splits the two. Only an open run can be quiet.
_MAP_CUR_CTE = "{head}seen AS (" + _SEEN_RUNS_SQL + """), cur AS (
    SELECT seen.id, seen.client_via, seen.task_id, seen.state, seen.status, seen.run_at,
           seen.life_at, seen.ended_at, seen.agent_label,
           seen.name_no, seen.name_title,
           lower(seen.member_email) AS person,
           seen.agent_host, seen.agent_host_kind, seen.agent_model, seen.box_checked,
           seen.role, seen.topology,
           seen.dispatched_by_run_id, seen.waiting_on, seen.waiting_until,
           seen.waiting_ref_kind, seen.waiting_ref_target,
           """ + _NODE_SQL + """ AS node_id,
           (seen.status IN ({open})) AS is_open,
           (seen.status IN ({open})
            AND seen.life_at < now() - interval '{quiet_s} seconds'
            AND seen.state NOT IN ('awaiting', 'waiting')) AS quiet
      FROM seen
     WHERE seen.status IN ({open})
        OR seen.ended_at > now() - interval '{window_s} seconds'
)"""

#: The status of the newest ended run of a node.
_END_STATUS_SQL = (
    "(array_agg(status ORDER BY ended_at DESC NULLS LAST, id DESC) FILTER (WHERE NOT is_open))[1]"
)

#: The newest run of a node: an open run before an ended one.
_NEWEST_SQL = "ORDER BY is_open DESC, life_at DESC, id DESC"

#: SW-115. The newest run of a node that holds a topology: a NULL sorts last,
#: then the order of :data:`_NEWEST_SQL`. It needs no ``WHERE``.
_TOPOLOGY_FIRST_SQL = "ORDER BY topology IS NULL, is_open DESC, life_at DESC, id DESC"

#: One row for each session node of the summary. A node with an open run keeps
#: the state rule of the map. A node with none is listed only when its newest
#: ended run failed or completed: a stopped, released or superseded run adds
#: nothing. The order is what needs a person, then the failed, the working, the
#: quiet and the done ones. ``{node}`` keeps one node for ``session=``.
#: SW-107c: ``refs`` holds the dispatcher runs of the OPEN runs of the node.
#: They stay in the server: only :data:`_MAP_KEEP_SQL` reads them.
#: LIMIT-1b: ``newest_run_id`` is the run that gives the machine (the order
#: of :data:`_NEWEST_SQL`), so the paused word of the node reads the same
#: run. It stays in the server.
_MAP_SUMMARY_SQL = _MAP_CUR_CTE + """
SELECT node_id,
       array_agg(DISTINCT dispatched_by_run_id)
         FILTER (WHERE is_open AND dispatched_by_run_id IS NOT NULL) AS refs,
       (array_agg(person """ + _NEWEST_SQL + """))[1] AS person,
       (array_agg(agent_label """ + _NEWEST_SQL + """))[1] AS agent_label,
       (array_agg(name_no """ + _NEWEST_SQL + """))[1] AS name_no,
       (array_agg(name_title """ + _NEWEST_SQL + """))[1] AS name_title,
       (array_agg(client_via """ + _NEWEST_SQL + """))[1] AS client_via,
       (array_agg(agent_host """ + _NEWEST_SQL + """))[1] AS agent_host,
       (array_agg(agent_host_kind """ + _NEWEST_SQL + """))[1] AS agent_host_kind,
       (array_agg(agent_model """ + _NEWEST_SQL + """))[1] AS agent_model,
       (array_agg(box_checked """ + _NEWEST_SQL + """))[1] AS box_checked,
       (array_agg(role """ + _NEWEST_SQL + """))[1] AS role,
       (array_agg(topology """ + _TOPOLOGY_FIRST_SQL + """))[1] AS topology,
       (array_agg(id """ + _NEWEST_SQL + """))[1] AS newest_run_id,
       count(*) FILTER (WHERE is_open) AS run_count,
       count(*) FILTER (WHERE quiet) AS quiet_count,
       COALESCE(max(life_at) FILTER (WHERE is_open), max(ended_at)) AS last_at,
       max(life_at) FILTER (WHERE quiet) AS quiet_last_at,
       bool_or(is_open) AS has_open,
       bool_or(is_open AND state = 'awaiting') AS awaiting,
       bool_or(is_open AND state = 'waiting') AS waiting,
       COALESCE(bool_and(quiet) FILTER (WHERE is_open), false) AS all_quiet,
       """ + _END_STATUS_SQL + """ AS end_status,
       sum(count(*) FILTER (WHERE is_open)) OVER () AS total_runs,
       count(*) OVER () AS total_nodes
  FROM cur
 WHERE {node}
 GROUP BY node_id
HAVING bool_or(is_open) OR """ + _END_STATUS_SQL + """ IN ('failed', 'completed')
 ORDER BY CASE
            WHEN bool_or(is_open AND state = 'awaiting') THEN 0
            WHEN NOT bool_or(is_open) AND """ + _END_STATUS_SQL + """ = 'failed' THEN 1
            WHEN NOT bool_or(is_open) THEN 4
            WHEN bool_and(quiet) FILTER (WHERE is_open) THEN 3
            ELSE 2 END,
          COALESCE(max(life_at) FILTER (WHERE is_open), max(ended_at)) DESC NULLS LAST,
          node_id
 LIMIT :cap
"""

#: The columns of a listed run of the summary and of ``session=``. The last
#: event of an ended run is its end.
_CUR_RUN_COLUMNS = """cur.id, cur.node_id, cur.task_id, cur.state, cur.run_at, cur.quiet,
       cur.waiting_on, cur.waiting_until, cur.waiting_ref_kind, cur.waiting_ref_target,
       CASE WHEN cur.is_open THEN cur.life_at ELSE cur.ended_at END AS life_at,
       t.task_number, t.title AS task_title"""

#: The order of the runs of a node: the one that asks, then the one that
#: waits, then the newest open one, then the newest ended one.
_CUR_RUN_ORDER = """cur.is_open DESC, (cur.state = 'awaiting') DESC,
          (cur.state = 'waiting') DESC, cur.quiet,
          CASE WHEN cur.is_open THEN cur.life_at ELSE cur.ended_at END DESC NULLS LAST,
          cur.id DESC"""

#: The first run of each task of each listed node, in the order of
#: :data:`_CUR_RUN_ORDER`, at most ``:cap`` tasks for a node. The first row of
#: a node is its ONE lead run, so no session loses its title, its wait or its
#: question. Each row names its task, so the find box reaches the other tasks
#: of the session. The rows come from ``cur``, so from the ONE ``seen`` text.
_MAP_TASK_RUNS_SQL = _MAP_CUR_CTE + """, ranked AS (
    SELECT """ + _CUR_RUN_COLUMNS + """,
           row_number() OVER (PARTITION BY cur.node_id
                              ORDER BY """ + _CUR_RUN_ORDER + """) AS pos,
           row_number() OVER (PARTITION BY cur.node_id, cur.task_id
                              ORDER BY """ + _CUR_RUN_ORDER + """) AS of_task
      FROM cur
      JOIN pm_tasks t ON t.id = cur.task_id
     WHERE cur.node_id = ANY(CAST(:nodes AS text[]))
), per_task AS (
    SELECT ranked.*,
           row_number() OVER (PARTITION BY node_id ORDER BY pos) AS task_rank
      FROM ranked
     WHERE of_task = 1
)
SELECT *
  FROM per_task
 WHERE task_rank <= :cap
 ORDER BY node_id, task_rank
"""

#: The runs of one node (``session=``), with the quiet ones.
_MAP_NODE_RUNS_SQL = _MAP_CUR_CTE + """
SELECT """ + _CUR_RUN_COLUMNS + """
  FROM cur
  JOIN pm_tasks t ON t.id = cur.task_id
 WHERE cur.node_id = :node_id
 ORDER BY """ + _CUR_RUN_ORDER + """
 LIMIT :cap
"""

#: The lines of the summary: the rule of :data:`_MAP_LINES_SQL`. The lines of a
#: node with an open run come from its open runs. A node with none takes the
#: lines of its ended runs, so a failed or done lane stays under its
#: orchestrator.
#: The runs of the listed nodes that can draw a line, and the node of each run
#: of ``seen``. ONE text for the lines below and for the dispatchers of
#: AMR-5b (:data:`_MAP_OUTSIDE_REFS_SQL`).
_SUMMARY_SRC_CTE = """, node_of AS (
    SELECT seen.id, """ + _NODE_SQL + """ AS node_id FROM seen
), src AS (
    SELECT cur.node_id, cur.is_open, cur.dispatched_by_run_id, cur.life_at,
           bool_or(cur.is_open) OVER (PARTITION BY cur.node_id) AS node_open
      FROM cur
     WHERE cur.node_id = ANY(CAST(:nodes AS text[]))
)"""

_MAP_SUMMARY_LINES_SQL = _MAP_CUR_CTE + _SUMMARY_SRC_CTE + """
SELECT DISTINCT d.node_id AS from_id, src.node_id AS to_id,
       max(src.life_at) OVER (PARTITION BY d.node_id, src.node_id) AS last_at
  FROM src
  JOIN node_of d ON d.id = src.dispatched_by_run_id
 WHERE (src.is_open OR NOT src.node_open)
   AND d.node_id <> src.node_id
   AND d.node_id = ANY(CAST(:nodes AS text[]))
 ORDER BY 1, 2
 LIMIT :cap
"""

# ── WS-MCP AMR-5b: the orchestrator outside the project (§3.12.8, G8) ───────

#: Step 1, in the scope of a project only. The dispatcher runs that the lines
#: above do not resolve: a run that the scoped ``seen`` does not hold, or whose
#: node is not listed. The rule of the lines holds: the same ``src`` rows, the
#: same ``(src.is_open OR NOT src.node_open)``, and ONE step.
#: It has no cap of its own: a cap here would count runs that the viewer cannot
#: see. Step 2 resolves the runs first, and the cap counts what step 2 keeps.
#: The rows are the dispatcher refs of the current runs of the listed nodes.
_MAP_OUTSIDE_REFS_SQL = _MAP_CUR_CTE + _SUMMARY_SRC_CTE + """
SELECT DISTINCT src.node_id AS to_id, src.dispatched_by_run_id AS ref,
       max(src.life_at) OVER (PARTITION BY src.node_id, src.dispatched_by_run_id) AS last_at
  FROM src
 WHERE (src.is_open OR NOT src.node_open)
   AND src.dispatched_by_run_id IS NOT NULL
   AND NOT EXISTS (SELECT 1 FROM node_of d
                    WHERE d.id = src.dispatched_by_run_id
                      AND d.node_id = ANY(CAST(:nodes AS text[])))
 ORDER BY 1, 2
"""

#: Step 2. The dispatcher runs of step 1, through the ONE ``seen`` text with NO
#: project filter. ``{only}`` is :data:`_THESE_RUNS`, so the read takes only
#: those runs. A run that the viewer cannot see gives no row, so it gives no
#: node and no line. SW-107c (P8): the name and the person of the run, for
#: the context row of a dispatcher that step 3 does not list.
_MAP_DISPATCHERS_SQL = "{head}seen AS (" + _SEEN_RUNS_SQL + """)
SELECT seen.id, """ + _NODE_SQL + """ AS node_id, seen.agent_label,
       seen.name_no, seen.name_title,
       lower(seen.member_email) AS person
  FROM seen
"""

#: Step 4, only for the context nodes that step 3 keeps. The projects of the
#: current runs of each node that are OUTSIDE the scoped subtree (the CTE
#: ``sub``), one row for each project, the newest run first (:data:`_NEWEST_SQL`).
#: It reads ``cur`` with the subtree in its head and no subtree filter in
#: ``seen``, so the runs are those of the map of everyone. A project of the
#: scope is never named. The project id stays in the server: only the name of
#: the first project that the viewer may see leaves, through
#: :func:`core.visible_project_paths`.
_MAP_CONTEXT_PROJECTS_SQL = _MAP_CUR_CTE + """, outside AS (
    SELECT DISTINCT ON (cur.node_id, t.project_id)
           cur.node_id, t.project_id, cur.is_open, cur.life_at, cur.id
      FROM cur
      JOIN pm_tasks t ON t.id = cur.task_id
     WHERE cur.node_id = ANY(CAST(:ctx AS text[]))
       AND t.project_id NOT IN (SELECT id FROM sub)
     ORDER BY cur.node_id, t.project_id, cur.is_open DESC, cur.life_at DESC, cur.id DESC
)
SELECT node_id, project_id
  FROM outside
 ORDER BY node_id, is_open DESC, life_at DESC, id DESC
"""

#: The ``{only}`` of step 2: the runs of ``:refs``.
_THESE_RUNS = "\n       AND r.id = ANY(CAST(:refs AS uuid[]))"

#: SW-108b-2 (``agent_coordination.md`` §3.12.10, Q7). Does the caller see
#: one run? The ONE ``seen`` text with no project filter, narrowed to
#: ``:refs`` by :data:`_THESE_RUNS`, as :data:`_MAP_DISPATCHERS_SQL` reads it.
_RUN_SEEN_SQL = "WITH seen AS (" + _SEEN_RUNS_SQL + """)
SELECT EXISTS (SELECT 1 FROM seen) AS seen
"""


async def run_seen_by(db: Any, user: UserContext, vis: Any, run_id: str) -> bool:
    """SW-108b-2 (Q7). True when *user* sees the task run *run_id* through
    the ONE sight rule of the map (:data:`_SEEN_RUNS_SQL`, the D12 arm of
    :func:`_reach_sql` and ``task_visibility_clause``). The claim's pick of a
    dispatch record calls it, so a record links only a dispatcher that the
    map would draw for the lane. It adds no second rule of sight."""
    admin = bool(vis.unrestricted)
    led = sorted(await led_projects(db, user)) if not admin else []
    sql = _RUN_SEEN_SQL.format(
        state=AGENT_RUN_STATE_SQL, gone=connection_gone_sql("r"),
        visible=task_visibility_clause(vis), reach=_reach_sql(admin), only=_THESE_RUNS,
    )
    seen = (await db.execute(text(sql), {
        **vis.params, "me": actor(user).strip().lower(), "led": led, "refs": [run_id],
    })).scalar()
    return bool(seen)

#: The ``{node}`` of step 3: the unscoped summary keeps the nodes of ``:ctx``.
#: So a context node shows only when the map of everyone lists it.
_CONTEXT_NODES = "node_id = ANY(CAST(:ctx AS text[]))"

#: The keys of a context row (AMR-5b). No machine, model, state, clock, client,
#: task, wait or question of the orchestrator leaves.
MAP_CONTEXT_KEYS: tuple[str, ...] = ("id", "name", "person", "context", "context_project")

# ── WS-MCP SW-107c: a dispatcher node stays while its lanes run (§3.12.10) ──

#: SW-107c, the keep read. The runs that the open runs of the listed nodes
#: name in ``dispatched_by_run_id`` (``refs`` of the sessions read), through
#: the ONE ``seen`` text in the scope of the read. ``{only}`` holds
#: :data:`_THESE_RUNS` (:func:`_keep_only`), as :data:`_MAP_DISPATCHERS_SQL`
#: does. So the read takes those runs by id, and it never scans or hashes the
#: ended runs of the org. A run that the viewer cannot see gives no row, so
#: it gives no node and no line. One row for each run, the newest end first
#: (``COALESCE(ended_at, last_activity_at) DESC, id DESC``). The columns of a
#: listed run (:data:`_CUR_RUN_COLUMNS`) come too, for ``session=``.
_MAP_KEEP_SQL = "{head}seen AS (" + _SEEN_RUNS_SQL + """)
SELECT seen.id, """ + _NODE_SQL + """ AS node_id, seen.task_id, seen.state, seen.status,
       seen.run_at, seen.ended_at, lower(seen.member_email) AS person, seen.agent_label,
       seen.name_no, seen.name_title,
       seen.client_via, seen.agent_host, seen.agent_host_kind, seen.agent_model,
       seen.box_checked, seen.role, seen.topology, seen.waiting_on, seen.waiting_until,
       seen.waiting_ref_kind, seen.waiting_ref_target,
       (seen.status IN ({open})) AS is_open,
       (seen.status IN ({open})
        AND seen.life_at < now() - interval '{quiet_s} seconds'
        AND seen.state NOT IN ('awaiting', 'waiting')) AS quiet,
       CASE WHEN seen.status IN ({open}) THEN seen.life_at ELSE seen.ended_at END AS life_at,
       t.task_number, t.title AS task_title
  FROM seen
  JOIN pm_tasks t ON t.id = seen.task_id
 ORDER BY seen.ended_at DESC NULLS LAST, seen.id DESC
"""


def _keep_only(scoped: bool) -> str:
    """The ``{only}`` of :data:`_MAP_KEEP_SQL`: the runs of ``:refs``, in the
    scope of the read. A ``project_id`` keeps :data:`_IN_SUBTREE` too."""
    return (_IN_SUBTREE if scoped else "") + _THESE_RUNS


def _open_refs(rows: list[Any]) -> list[str]:
    """The ids in ``refs`` of the listed session rows, each once, sorted."""
    return sorted({str(ref) for row in rows for ref in (getattr(row, "refs", None) or [])})


def _time_rank(value: Any) -> float:
    """A sort value for a time, newest first. No time sorts last."""
    return -value.timestamp() if isinstance(value, datetime) else float("inf")


def _kept_nodes(named: list[Any], shown: set[str]) -> list[SimpleNamespace]:
    """SW-107c (``agent_coordination.md`` §3.12.10, "Node lifetime"). The kept
    nodes of the rows of :data:`_MAP_KEEP_SQL`.

    *named* holds the runs D that an open run of a listed node names, each in
    ``seen``. *shown* holds each node that the sessions read gave, also past
    the cap. A node of *shown*, or a node with an open run D, is not kept:
    the existing rule lists it, or it has an open run. The rule takes one
    step, so a kept node never keeps another node.

    A kept node takes its facts from its newest run D (the first row of the
    node). ``last_at`` is the end of that run. It counts no run, no quiet run
    and no quiet time. ``has_open`` is False, so :func:`_summary_state` gives
    ``failed`` or ``done``. The failed ones come first, then the newest end.
    """
    by_node: dict[str, list[Any]] = {}
    for row in named:
        by_node.setdefault(str(row.node_id), []).append(row)
    out: list[SimpleNamespace] = []
    for node, runs in by_node.items():
        if node in shown or any(r.is_open for r in runs):
            continue
        d = runs[0]
        out.append(SimpleNamespace(
            node_id=node, person=d.person, agent_label=d.agent_label,
            name_no=getattr(d, "name_no", None), name_title=getattr(d, "name_title", None),
            client_via=d.client_via, agent_host=d.agent_host,
            agent_host_kind=d.agent_host_kind, agent_model=d.agent_model,
            box_checked=d.box_checked, role=d.role, topology=d.topology,
            last_at=d.ended_at, run_count=0, quiet_count=0, quiet_last_at=None,
            has_open=False, awaiting=False, waiting=False, all_quiet=False,
            end_status=d.status, total_runs=0, runs=runs,
        ))
    out.sort(key=lambda k: (k.end_status != "failed", _time_rank(k.last_at), k.node_id))
    return out


def _kept_row(row: Any, team: str | None) -> dict[str, Any]:
    """One kept node of the summary: a session row with no task, no
    sub-agent and no job (SW-107c P6)."""
    return {
        **_session_row(row, _summary_state(row), team),
        "subagents": _subagent_counts(None),
        "jobs": _job_counts(None),
        "tasks": [],
    }

#: The count of the sub-agents under the current runs of each listed node, and
#: their labels for the find box. The reach rule of :data:`_MAP_CHILDREN_SQL`:
#: a child is reachable ONLY through a run of ``seen``. SW-116: a job is not
#: a sub-agent, so the count reads only ``job_kind IS NULL``.
_MAP_CHILD_COUNTS_SQL = _MAP_CUR_CTE + """
SELECT cur.node_id,
       count(*) AS total,
       count(*) FILTER (WHERE c.status IN ({open})) AS working,
       count(*) FILTER (WHERE c.status = 'failed') AS failed,
       count(*) FILTER (WHERE c.status = 'completed') AS done,
       (array_agg(c.agent_label ORDER BY c.created_at DESC, c.id DESC)
          FILTER (WHERE c.agent_label IS NOT NULL))[1:{names_scan}] AS names
  FROM cur
  JOIN pm_agent_runs c ON c.kind = 'child' AND c.parent_run_id = cur.id
   AND c.job_kind IS NULL
   AND c.organization_id = """ + BOUND_ORG_SQL + """
 WHERE cur.node_id = ANY(CAST(:nodes AS text[]))
 GROUP BY cur.node_id
"""

#: SW-116 (§3.12.11). The count of the jobs under the current runs of each
#: listed node, by the reach rule of :data:`_MAP_CHILD_COUNTS_SQL`. It reads
#: only ``job_kind IS NOT NULL``. A job that its parent ended first counts as
#: ``unknown``.
_MAP_JOB_COUNTS_SQL = _MAP_CUR_CTE + """
SELECT cur.node_id,
       count(*) AS total,
       count(*) FILTER (WHERE c.status IN ({open})) AS working,
       count(*) FILTER (WHERE c.status = 'failed') AS failed,
       count(*) FILTER (WHERE c.status = 'completed') AS done,
       count(*) FILTER (WHERE c.status = 'abandoned') AS unknown
  FROM cur
  JOIN pm_agent_runs c ON c.kind = 'child' AND c.parent_run_id = cur.id
   AND c.job_kind IS NOT NULL
   AND c.organization_id = """ + BOUND_ORG_SQL + """
 WHERE cur.node_id = ANY(CAST(:nodes AS text[]))
 GROUP BY cur.node_id
"""

#: The sub-agents of one node (``session=``), open and ended. The cap drops a
#: done one before a failed one, and a failed one before an open one.
_MAP_NODE_CHILDREN_SQL = _MAP_CUR_CTE + """
SELECT """ + CHILD_COLUMNS + """, cur.node_id,
       CASE WHEN c.status IN ({open}) THEN """ + run_life_at_sql("c") + """
            ELSE COALESCE(c.ended_at, c.last_activity_at) END AS life_at,
       COALESCE(c.started_at, c.created_at) AS run_at,
       (c.status IN ({open})) AS is_open
  FROM cur
  JOIN pm_agent_runs c ON c.kind = 'child' AND c.parent_run_id = cur.id
   AND c.organization_id = """ + BOUND_ORG_SQL + """
 WHERE cur.node_id = :node_id
 ORDER BY (c.status IN ({open})) DESC, (c.status = 'failed') DESC,
          c.created_at DESC, c.id DESC
 LIMIT :cap
"""


#: AMR-7 (task 4208). The sub-agents of the listed nodes for ``detail=tree``,
#: by the reach rule of :data:`_MAP_CHILD_COUNTS_SQL`: a child is reachable
#: ONLY through a run of ``cur``, so through the ONE ``seen`` text. Each node
#: keeps at most ``:per`` rows: the open ones first, then the failed ones, then
#: the newest. The nodes come in the order of ``:nodes``, the order of the
#: summary, so the cap of ``:cap`` rows cuts the rows of the last nodes first.
#:
#: AMR-6 (task 4205). The jobs of SW-116 come back as rows too, by the same
#: join and inside the same two caps. A job that ended more than
#: :data:`MAP_TREE_JOB_FOLD_S` seconds ago folds: it has no row. A sub-agent
#: never folds. ``jobs_held`` counts the job rows before the caps, so
#: ``truncated_counts`` can say how many the caps left out.
_MAP_TREE_CHILDREN_SQL = _MAP_CUR_CTE + """, kids AS (
    SELECT """ + CHILD_COLUMNS + """, cur.node_id,
           CASE WHEN c.status IN ({open}) THEN """ + run_life_at_sql("c") + """
                ELSE COALESCE(c.ended_at, c.last_activity_at) END AS life_at,
           COALESCE(c.started_at, c.created_at) AS run_at,
           (c.status IN ({open})) AS is_open,
           row_number() OVER (PARTITION BY cur.node_id
                              ORDER BY (c.status IN ({open})) DESC, (c.status = 'failed') DESC,
                                       c.created_at DESC, c.id DESC) AS pos,
           count(*) FILTER (WHERE c.job_kind IS NOT NULL) OVER () AS jobs_held
      FROM cur
      JOIN pm_agent_runs c ON c.kind = 'child' AND c.parent_run_id = cur.id
       AND (c.job_kind IS NULL OR c.status IN ({open})
            OR COALESCE(c.ended_at, c.last_activity_at)
               > now() - interval '{job_fold_s} seconds')
       AND c.organization_id = """ + BOUND_ORG_SQL + """
     WHERE cur.node_id = ANY(CAST(:nodes AS text[]))
)
SELECT *
  FROM kids
 WHERE pos <= :per
 ORDER BY array_position(CAST(:nodes AS text[]), node_id), pos
 LIMIT :cap
"""


def parse_map_extra(detail: Any, session: Any) -> tuple[str | None, str | None] | None:
    """``(detail, node id)`` of a map read at scale, or ``None`` for a bad value.

    *detail* is absent, ``summary`` or ``tree`` (AMR-7). *session* is absent,
    or a node id of :data:`MAP_NODE_ID`. The two together are a bad value. The
    check reads nothing, and it echoes nothing.
    """
    if detail is not None and (detail not in MAP_DETAILS or session is not None):
        return None
    if session is not None and (
        not isinstance(session, str) or MAP_NODE_ID.fullmatch(session) is None
    ):
        return None
    return detail, session


#: The longest ``project_id`` of the map, in characters. A longer value is
#: 404 before the parse, as :data:`AGENT_KEY_MAX` does for an agent key.
MAP_PROJECT_ID_MAX = 64

#: The values of ``show_quiet``, in lower case. Any other value is 404.
_QUIET_VALUES = {"true": True, "1": True, "false": False, "0": False}


def parse_map_query(project_id: Any, show_quiet: Any) -> tuple[str | None, bool] | None:
    """``(project_id, show_quiet)`` of a map read, or ``None`` for a bad value.

    *project_id* is absent, or a UUID after a length cap. *show_quiet* is
    absent, or one of ``true``, ``false``, ``1`` and ``0`` in any case. The
    check reads nothing, and it echoes nothing.
    """
    quiet = False
    if show_quiet is not None:
        if not isinstance(show_quiet, str):
            return None
        found = _QUIET_VALUES.get(show_quiet.strip().lower())
        if found is None:
            return None
        quiet = found
    pid: str | None = None
    if project_id is not None:
        if not isinstance(project_id, str) or len(project_id) > MAP_PROJECT_ID_MAX:
            return None
        try:
            pid = str(uuid.UUID(project_id))
        except ValueError:
            return None
    return pid, quiet


def _map_sql(
    template: str, *, vis: Any, admin: bool, scoped: bool, fold: str = "true",
    node: str = "true", only: str | None = None, hand_task: str = "",
) -> str:
    """One map statement over the ONE ``seen`` text (§3.12.4 rule 1).

    *only* narrows ``seen`` further, as :data:`_ONE_AGENT` does for the
    drill-down. ``None`` keeps the scope of *scoped*."""
    if only is None:
        only = _IN_SUBTREE if scoped else ""
    return template.format(
        head="WITH RECURSIVE " + _SUBTREE_SQL + ", " if scoped else "WITH ",
        state=AGENT_RUN_STATE_SQL, gone=connection_gone_sql("r"),
        visible=task_visibility_clause(vis), reach=_reach_sql(admin),
        only=only, open=_OPEN,
        quiet_s=MAP_QUIET_AFTER_S, fold=fold, node=node,
        window_s=MAP_ENDED_WINDOW_S, names_scan=MAP_SUB_NAMES_SCAN,
        job_fold_s=MAP_TREE_JOB_FOLD_S, hand_task=hand_task,
    )


def _age_s(start: Any) -> int | None:
    """The seconds since *start*, the start of a run."""
    if not isinstance(start, datetime):
        return None
    now = datetime.now(start.tzinfo) if start.tzinfo else datetime.now()
    return max(0, int((now - start).total_seconds()))


def _session_state(row: Any) -> str:
    """The chip of a session node: ``waiting_on_person``, ``waiting`` (on an
    agent), ``working`` or ``quiet``."""
    if row.awaiting:
        return "waiting_on_person"
    if row.all_quiet:
        return "quiet"
    return "waiting" if row.waiting else "working"


def _place_of(row: Any) -> dict[str, str | None]:
    """The machine, its kind, its source and the model of a session node
    (SW-106, §3.12.3). Each text is one :func:`_line`. The kind is one of
    :data:`AGENT_HOST_KINDS`, or ``None``. The source is ``checked`` when a
    box token proves the machine (``box_checked``), ``reported`` when the
    agent named it, and ``None`` when the run has no machine and no kind."""
    # BOX-ON-3: a stored host that holds a box token, or its start, shows none.
    host = _line(agent_oauth.host_shown(row.agent_host)) or None
    kind = row.agent_host_kind if row.agent_host_kind in AGENT_HOST_KINDS else None
    source = host_source_of(host, kind, row.box_checked)
    return {"host": host, "host_kind": kind, "host_source": source,
            "model": _line(row.agent_model) or None}


def _wait_of(row: Any) -> dict[str, str | None]:
    """AMR-1: what a ``waiting`` run waits on, and until when, by the one rule
    of :func:`waiting_of`. A run that does not wait gives two nulls. The word
    is one of the CHECK of ``pm_agent_runs.waiting_on``, never agent text."""
    found = waiting_of(row.state, row.waiting_on, row.waiting_until)
    return {"waiting_on": found["on"] if found else None,
            "waiting_until": found["until"] if found else None}


# ── WS-MCP SW-117: the holder of a wait (agent_coordination.md §3.12.12) ────

#: SW-117. The runs of ``seen`` among the run holders of the listed runs. A
#: holder run shows its id only when the viewer sees it through the ONE
#: ``seen`` text, in the scope of ``project_id`` too. ``:targets`` holds ids
#: that :func:`_ref_run_targets` parsed.
_MAP_REF_RUNS_SQL = "{head}seen AS (" + _SEEN_RUNS_SQL + """)
SELECT CAST(seen.id AS text) AS id
  FROM seen
 WHERE seen.id = ANY(CAST(:targets AS uuid[]))
"""


@dataclass(frozen=True)
class _RefView:
    """SW-117. What one viewer may see of the holders of the listed runs:
    the admin level, the viewer's own address, and the holder runs that
    ``seen`` gives the viewer."""

    admin: bool
    me: str
    runs: frozenset[str] = frozenset()


def _ref_run_targets(rows: list[Any]) -> list[str]:
    """SW-117. The run holders of the rows that wait now, each a parsed id."""
    found: set[str] = set()
    for row in rows:
        if getattr(row, "waiting_ref_kind", None) != "run" or _wait_of(row)["waiting_on"] is None:
            continue
        try:
            found.add(str(uuid.UUID(str(row.waiting_ref_target))))
        except (TypeError, ValueError):
            continue
    return sorted(found)


async def _ref_view(db: Any, sql: str, params: dict[str, Any], rows: list[Any], *,
                    admin: bool, me: str) -> _RefView:
    """SW-117. The :class:`_RefView` of a map read. *sql* is
    :data:`_MAP_REF_RUNS_SQL` through :func:`_map_sql`, with the reach of the
    read. It runs only when a listed run waits on a run."""
    targets = _ref_run_targets(rows)
    if not targets:
        return _RefView(admin=admin, me=me)
    seen = (await db.execute(text(sql), {**params, "targets": targets})).fetchall()
    return _RefView(admin=admin, me=me, runs=frozenset(str(r.id) for r in seen))


def _wait_ref_out(row: Any, view: _RefView) -> dict[str, Any] | None:
    """SW-117. ``waiting_ref`` of one run (:data:`MAP_WAIT_REF_KEYS`): the
    kind of the holder, and its target only when *view* may see it (D12,
    §3.12.12 rule 8). Null while the run does not wait, by the one rule of
    :func:`waiting_of`, so a holder never outlives its wait on the map.

    * ``run``: the target shows when ``seen`` gives the viewer that run.
    * ``job``: the target shows. The gateway took only an open job of THIS
      run (``agent_runs.wait_ref_of``), and a job never changes its parent.
      The viewer sees this run, so the viewer sees its jobs.
    * ``question``: the target shows. The gateway took only a question on
      the task of THIS run, which the viewer sees.
    * ``member``: the address shows only to that member and to an admin.
      Another viewer gets the kind with no address, even when that viewer
      can see the task. The rule is the conservative one."""
    kind = getattr(row, "waiting_ref_kind", None)
    target = getattr(row, "waiting_ref_target", None)
    if (_wait_of(row)["waiting_on"] is None or kind not in agent_oauth.RUN_WAITING_REF_KINDS
            or not isinstance(target, str) or not target):
        return None
    if kind == "run":
        shown = target in view.runs
    elif kind in ("job", "question"):
        shown = True
    else:
        shown = view.admin or target.strip().lower() == view.me
    return {"kind": kind, "target": target if shown else None}


# ── WS-MCP SW-118: the taker of a handoff (agent_coordination.md §3.12.12) ──

#: SW-118. The "handed to" lines of the handoff notes of the last
#: :data:`MAP_ENDED_WINDOW_S` seconds. No new store: a note is the
#: ``response`` activity of SW-24, and its taker is ``content.handoff.to``,
#: which ``agent_runs.handoff_to_of`` checked when it wrote.
#:
#: * ``hand`` is the NEWEST note of each task in the window, so a later note
#:   with no taker ends the line of an older one. Only the tasks of the runs
#:   of ``seen`` with an event in the window are read. Each write moves the
#:   run clock, so a note in the window is always on such a run.
#: * The giver is the run that wrote the note, and it must be in ``seen``. So
#:   a giver that the viewer cannot see, or that is outside the scope of
#:   ``project_id``, gives no line.
#: * A ``run`` taker must be in ``seen`` too, and a hidden one gives no line.
#: * A ``lane`` taker is the newest session node that ``seen`` gives, of that
#:   label in any case and of the SAME member as the giver. The note stores
#:   the label as the giver wrote it.
#: * A ``member`` taker gives a line to the People station with the address.
#:   :func:`_handoff_row` shows the address only to that member or an admin.
#: * A line from a node to itself is not drawn. An end can be a node that
#:   ``sessions`` does not list, such as an ended session.
#:
#: ``{node}`` keeps the lines of one node for ``session=``. ``{hand_task}``
#: is empty, or :data:`_HANDOFF_BY_TASK` for ``session=`` (AMR-11): then each
#: task of a note gives its own line, with its ``task_id``. The org predicate
#: is defence in depth beside FORCE RLS, which the session binds.
_MAP_HANDOFFS_SQL = "{head}seen AS (" + _SEEN_RUNS_SQL + """), node_of AS (
    SELECT seen.id, seen.life_at, seen.agent_label,
           lower(seen.member_email) AS person,
           """ + _NODE_SQL + """ AS node_id
      FROM seen
), hand AS (
    SELECT DISTINCT ON (a.task_id) a.task_id, a.run_id, a.created_at,
           a.content -> 'handoff' -> 'to' ->> 'kind' AS to_kind,
           a.content -> 'handoff' -> 'to' ->> 'target' AS to_target
      FROM pm_agent_run_activities a
     WHERE a.task_id IN (SELECT seen.task_id FROM seen
                          WHERE seen.life_at > now() - interval '{window_s} seconds')
       AND a.organization_id = """ + BOUND_ORG_SQL + """
       AND a.type = 'response'
       AND a.content -> 'handoff' IS NOT NULL
       AND a.created_at > now() - interval '{window_s} seconds'
     ORDER BY a.task_id, a.seq DESC
), drawn AS (
    SELECT g.node_id AS from_id, hand.to_kind, hand.created_at, hand.task_id,
           CASE WHEN hand.to_kind = 'member' THEN lower(hand.to_target) END AS person,
           CASE WHEN hand.to_kind = 'run' THEN tr.node_id
                WHEN hand.to_kind = 'lane' THEN ln.node_id END AS to_id
      FROM hand
      JOIN node_of g ON g.id = hand.run_id
      LEFT JOIN node_of tr ON hand.to_kind = 'run' AND CAST(tr.id AS text) = hand.to_target
      LEFT JOIN LATERAL (
          SELECT n.node_id FROM node_of n
           WHERE hand.to_kind = 'lane' AND n.person = g.person
             AND lower(n.agent_label) = lower(hand.to_target)
           ORDER BY n.life_at DESC NULLS LAST, n.id DESC
           LIMIT 1
      ) ln ON true
     WHERE hand.to_kind IN ('run', 'lane', 'member')
)
SELECT from_id, to_kind, to_id, person{hand_task}, max(created_at) AS at
  FROM drawn
 WHERE (CASE WHEN to_kind = 'member' THEN person IS NOT NULL
             ELSE to_id IS NOT NULL AND to_id <> from_id END)
   AND {node}
 GROUP BY from_id, to_kind, to_id, person{hand_task}
 ORDER BY max(created_at) DESC, from_id, to_id NULLS LAST, person NULLS LAST
 LIMIT :cap
"""

#: SW-118. The ``{node}`` of :data:`_MAP_HANDOFFS_SQL` for ``session=``: the
#: lines that start or end at that node.
_HANDOFF_OF_NODE = "(from_id = :node_id OR to_id = :node_id)"

#: AMR-11 (task 4229). The ``{hand_task}`` of :data:`_MAP_HANDOFFS_SQL` for
#: ``session=``. It adds a column and a group key, and no ``WHERE`` arm.
_HANDOFF_BY_TASK = ", task_id"


def _handoff_row(row: Any, view: _RefView, *, by_task: bool = False) -> dict[str, Any]:
    """SW-118. One "handed to" line (:data:`MAP_HANDOFF_KEYS`). An agent taker
    gives its node. A ``member`` taker gives the People station: the address
    only to that member and to an admin, the rule of
    :func:`_wait_ref_out`. Another viewer reads "a person", with no name.
    AMR-11: with *by_task* (``session=``), the line adds ``task_id``
    (:data:`MAP_SESSION_HANDOFF_KEYS`)."""
    if row.to_kind == "member":
        person = str(row.person)
        shown = person if (view.admin or person == view.me) else None
        line = {"kind": MAP_HANDOFF_KIND, "from": str(row.from_id), "to": None,
                "taker": "person", "person": shown, "at": _when(row.at)}
    else:
        line = {"kind": MAP_HANDOFF_KIND, "from": str(row.from_id), "to": str(row.to_id),
                "taker": "agent", "person": None, "at": _when(row.at)}
    if by_task:
        line["task_id"] = str(row.task_id)
    return line


def _handoffs_out(rows: list[Any], view: _RefView, *, by_task: bool = False,
                  ) -> list[dict[str, Any]]:
    """SW-118. The handoff lines of a map, newest first, at most
    :data:`MAP_HANDOFFS_MAX`. Two lines that read the same after the mask of
    an address are one line, with the newer time. AMR-11: *by_task* keeps one
    line for each task (:func:`_handoff_row`)."""
    out: list[dict[str, Any]] = []
    kept: set[tuple[Any, ...]] = set()
    for row in rows[:MAP_HANDOFFS_MAX]:
        line = _handoff_row(row, view, by_task=by_task)
        key = (line["from"], line["to"], line["taker"], line["person"], line.get("task_id"))
        if key not in kept:
            kept.add(key)
            out.append(line)
    return out


def _empty_map(viewer: str) -> dict[str, Any]:
    return {"people": [], "sessions": [], "runs": [], "lines": [], "handoffs": [],
            "children": [], "count": 0, "truncated": False, "viewer": viewer}


def _summary_state(row: Any) -> str:
    """The state of a summary node. With an open run, :func:`_session_state`.
    With none, ``failed`` or ``done``, by its newest ended run."""
    if row.has_open:
        return _session_state(row)
    return "failed" if row.end_status == "failed" else "done"


def line_kind(role: Any) -> str:
    """SW-115 (§3.12.11). The kind of a line, by the role of the newest run of
    the node at its end. ``orchestrator``, no role and any other value read
    :data:`MAP_LINE_DISPATCHED`."""
    return _LINE_KIND_OF_ROLE.get(role, MAP_LINE_DISPATCHED) if isinstance(
        role, str) else MAP_LINE_DISPATCHED


def child_kind(row: Any) -> str:
    """SW-115 (§3.12.11). The kind of one child. A job reads its job kind. A
    sub-agent reads ``verifies`` when its type (``agent_label``) holds
    ``verif``, ``reviews`` when it holds ``review``, and else
    :data:`MAP_LINE_DISPATCHED`. The test ignores case."""
    if row.job_kind is not None:
        return str(row.job_kind)
    kind = str(row.agent_label or "").lower()
    if "verif" in kind:
        return "verifies"
    if "review" in kind:
        return "reviews"
    return MAP_LINE_DISPATCHED


def _line_rows(lines: list[tuple[str, str]], role_of: dict[str, Any]) -> list[dict[str, Any]]:
    """The lines of an answer (:data:`MAP_LINE_KEYS`). *role_of* holds the
    role of each listed node, so ``kind`` reads the node at ``to``."""
    return [{"from": f, "to": t, "kind": line_kind(role_of.get(t))} for f, t in lines]


def _teams(lines: list[tuple[str, str]], at: dict[tuple[str, str], Any]) -> dict[str, str]:
    """SW-115 (§3.12.11). The team of each node at the end of a line: the
    node at ``from`` of its newest line, by *at* (the newest event of each
    pair). Each line joins two listed nodes, so a team never names a node that
    the viewer cannot see. A node with no line is not in the answer, and
    :func:`_session_row` gives it its own id. The read takes one step."""
    best: dict[str, tuple[float, str]] = {}
    for f, t in lines:
        when = at.get((f, t))
        rank = (when.timestamp() if isinstance(when, datetime) else float("-inf"), f)
        if t not in best or rank > best[t]:
            best[t] = rank
    return {t: rank[1] for t, rank in best.items()}


def _session_name(row: Any) -> str:
    """The name of a session node on the read (FORGE-W3, spec §11.4): its own
    label, else ``#<number> <title>`` of the task of its newest run
    (:func:`gateway.agent_places.session_name`). Display data only. The node
    id (:data:`_NODE_SQL`) still reads the stored label alone, so the name is
    no key of any gate, route or lane."""
    return _line(
        agent_places.session_name(
            row.agent_label, getattr(row, "name_no", None), getattr(row, "name_title", None)),
        UNNAMED_SESSION)


def _session_row(row: Any, state: str, team: str | None = None) -> dict[str, Any]:
    """One session node of an answer (:data:`MAP_SESSION_KEYS`). SW-115:
    *team* is the node of its dispatcher (:func:`_teams`), else its own id."""
    return {
        "id": str(row.node_id),
        "person": str(row.person),
        "name": _session_name(row),
        # The one label seam, as on the run pill and the overview.
        "client": _line(agent_oauth.client_label(row.client_via), "Agent"),
        "state": state,
        "last_at": _when(row.last_at),
        "run_count": int(row.run_count or 0),
        "quiet_count": int(row.quiet_count or 0),
        "quiet_last_at": _when(row.quiet_last_at),
        # SW-59a: the role of the newest run, one fixed word or None.
        # Display data only: it grants nothing.
        "role": row.role if row.role in AGENT_RUN_ROLES else None,
        # SW-115: the team and the topology record. Display data only.
        "team": team or str(row.node_id),
        "topology": (getattr(row, "topology", None)
                     if getattr(row, "topology", None) in RUN_TOPOLOGIES else None),
        **_place_of(row),
    }


def _paused_node(node: dict[str, Any], row: Any, paused: dict[str, str],
                 on: bool) -> dict[str, Any]:
    """LIMIT-1b. *node* with ``paused_limit`` after the keys of
    :data:`MAP_SESSION_KEYS`, only while the flag holds the org: the word of
    the newest open run of the node, or None. Display data only."""
    if on:
        node["paused_limit"] = paused.get(str(getattr(row, "newest_run_id", None) or ""))
    return node


async def _paused_words(db: Any, rows: list[Any]) -> dict[str, str]:
    """LIMIT-1b. The paused word of the newest run of each node of *rows*
    (``newest_run_id``), for :func:`_paused_node`. A row with no such run,
    such as a kept node of SW-107c, adds nothing. The caller checked the
    flag, and ``seen`` gave the viewer each run."""
    ids = [str(r.newest_run_id) for r in rows if getattr(r, "newest_run_id", None)]
    return await limit_pause.paused_of(db, ids) if ids else {}


def _steer_node(node: dict[str, Any], row: Any,
                steer: dict[str, dict[str, Any]] | None) -> dict[str, Any]:
    """SW-64b (task 5620). *node* with ``steer_unread``, only while
    ``AGENT_NOTICES_ORGS`` holds the org (*steer* is not None): the count and
    the oldest time of the unread steers of the newest open run of the node,
    the run of :func:`_paused_node`. A node with no open run reads 0. Display
    data only. It holds no body and no sender name."""
    if steer is not None:
        node[agent_notices.STEER_UNREAD_KEY] = steer.get(
            str(getattr(row, "newest_run_id", None) or ""), {"count": 0, "oldest_at": None})
    return node


async def _steer_marks(db: Any, rows: list[Any]) -> dict[str, dict[str, Any]] | None:
    """SW-64b. :func:`agent_notices.steer_unread_of` for the newest run of
    each node of *rows*, or None while the flag is off. ``seen`` gave the
    viewer each run, so the line adds no visibility."""
    ids = [str(r.newest_run_id) for r in rows if getattr(r, "newest_run_id", None)]
    return await agent_notices.steer_unread_of(db, ids)


def _run_row(row: Any, view: _RefView) -> dict[str, Any]:
    """One listed run of an answer (:data:`MAP_RUN_KEYS`). SW-117: *view*
    decides the target of the holder of its wait (:func:`_wait_ref_out`)."""
    return {
        "run_id": str(row.id),
        "session_id": str(row.node_id),
        "task_id": str(row.task_id),
        "task_number": row.task_number,
        "title": _line(row.task_title, "Untitled task"),
        "state": str(row.state),
        "quiet": bool(row.quiet),
        "age": _age_s(row.run_at),
        "last_at": _when(row.life_at),
        **_wait_of(row),
        "waiting_ref": _wait_ref_out(row, view),
    }


def _task_words(row: Any) -> dict[str, Any]:
    """The number and the title of one task of a summary session
    (:data:`MAP_TASK_KEYS`)."""
    return {"number": row.task_number, "title": _line(row.task_title, "Untitled task")}


def _child_state(row: Any, is_open: bool) -> str:
    """The state of one child of an answer. An open child is
    :data:`MAP_CHILD_STATE`. An ended child shows its status, and a job that
    its parent ended first shows :data:`MAP_JOB_UNKNOWN_STATE` (SW-116)."""
    if is_open:
        return MAP_CHILD_STATE
    if row.job_kind is not None and row.status == "abandoned":
        return MAP_JOB_UNKNOWN_STATE
    return str(row.status)


def _tree_child_state(row: Any, is_open: bool) -> str:
    """AMR-6 (task 4205). The state of one row of ``detail=tree``. It is
    :func:`_child_state`, except that an open job that has not started reads
    :data:`MAP_JOB_QUEUED_STATE`. So the tree says queued, running, passed
    and failed for a job. The plain map and ``session=`` do not change."""
    if is_open and row.job_kind is not None and row.status == "created":
        return MAP_JOB_QUEUED_STATE
    return _child_state(row, is_open)


def _child_row(row: Any, state: str) -> dict[str, Any]:
    """One sub-agent or job of an answer (:data:`MAP_CHILD_KEYS`). SW-116: a
    job adds its kind and its link, which the gateway cleaned when it wrote
    them (``agent_runs.clean_job_link``). Both are display data."""
    return {
        "child_id": str(row.id),
        "run_id": str(row.parent_run_id),
        "session_id": str(row.node_id),
        "name": _line(row.agent_label, UNNAMED_CHILD),
        "state": state,
        "model": _line(row.agent_model) or None,
        "age": _age_s(row.run_at),
        "last_at": _when(row.life_at),
        "job_kind": row.job_kind,
        "link": row.external_link if row.job_kind is not None else None,
        "kind": child_kind(row),
    }


def _subagent_names(labels: Any) -> list[str]:
    """The distinct sub-agent names of a node, each one :func:`_line`, newest
    first, at most :data:`MAP_SUB_NAMES_MAX`."""
    seen: dict[str, None] = {}
    for label in labels or []:
        name = _line(label)
        if name:
            seen.setdefault(name, None)
        if len(seen) >= MAP_SUB_NAMES_MAX:
            break
    return list(seen)


def _subagent_counts(row: Any) -> dict[str, Any]:
    """The sub-agent count of one summary node (:data:`MAP_SUBAGENT_KEYS`)."""
    if row is None:
        return {"total": 0, "working": 0, "failed": 0, "done": 0, "names": []}
    return {
        "total": int(row.total or 0), "working": int(row.working or 0),
        "failed": int(row.failed or 0), "done": int(row.done or 0),
        "names": _subagent_names(row.names),
    }


def _job_counts(row: Any) -> dict[str, int]:
    """The job count of one summary node (:data:`MAP_JOB_KEYS`, SW-116)."""
    return {key: int(getattr(row, key, 0) or 0) if row is not None else 0
            for key in MAP_JOB_KEYS}


def _people_of(sessions: list[Any]) -> list[dict[str, Any]]:
    people: dict[str, int] = {}
    for s in sessions:
        people[str(s.person)] = people.get(str(s.person), 0) + 1
    return [{"person": p, "sessions": n} for p, n in people.items()]


async def _map_scope(
    db: Any, user: UserContext, project_id: str | None,
) -> tuple[Any, bool, list[str], str]:
    """``(visibility, admin, led, viewer)`` of a map read. A project that the
    caller cannot see answers the one 404 of :func:`_not_found`."""
    vis = await resolve_visibility(db, user)
    if project_id is not None:
        try:
            await load_visible_project(db, vis, project_id)
        except HTTPException:
            # The same body as the flag off, so the 404 names no input.
            raise _not_found() from None
    admin = bool(vis.unrestricted)
    led = sorted(await led_projects(db, user)) if not admin else []
    return vis, admin, led, _viewer(admin, led)


async def _map_machines(
    db: Any, vis: Any, admin: bool, scoped: bool, params: dict[str, Any], sessions: list[Any],
) -> dict[str, Any]:
    """MCAP-6a (§3.12.19). ``{"machines": [...]}`` for a map answer, or ``{}``
    while ``AGENT_MACHINE_STATE_ORGS`` does not hold the org, or when the read
    of the states failed.

    ``machine_state.states_if_on`` gives each state. A machine that is down
    shows only with a stopped run that the ONE ``seen`` text gives this viewer
    in the scope of the map (D12), so a project map shows no outage of a
    machine that did not work on it."""
    states = await machine_state.states_if_on(db, org=str(current_tenant()))
    if states is None:
        return {}
    targets = machine_state.stopped_runs(states)
    seen = (await db.execute(
        text(_map_sql(_MAP_REF_RUNS_SQL, vis=vis, admin=admin, scoped=scoped)),
        {**params, "targets": targets})).fetchall() if targets else []
    return {"machines": machine_state.map_rows(
        states, seen={str(r.id) for r in seen}, everyone=admin,
        nodes={(str(s.person), str(s.agent_host)) for s in sessions if s.agent_host})}


async def _agent_map_summary(
    user: UserContext, *, project_id: str | None, tree: bool = False,
) -> dict[str, Any]:
    """``detail=summary`` (AMR-4, ``agent_coordination.md`` §3.12.9).

    The session nodes, ONE lead run of each, the lines, a count of the
    sub-agents of each and the words of its tasks (the number and the title, at
    most :data:`MAP_SUMMARY_TASKS_MAX`). No sub-agent row leaves: ``session=``
    reads those.
    ``count`` counts the open runs, as the map does. The reach is that of the
    map: every read goes through the ONE ``seen`` text.

    AMR-5b: with a ``project_id``, ``sessions`` also holds a context row for
    each orchestrator of a listed lane whose run is outside the project
    (:func:`_outside_project`). It counts in no person, run or ``count``.

    AMR-7 (task 4208): with *tree*, ``children`` holds the sub-agent rows of
    each listed session (:data:`MAP_CHILD_KEYS`), at most
    :data:`MAP_TREE_SUBAGENTS_MAX` for a session and :data:`MAP_TREE_NODES_MAX`
    nodes in all, and ``truncated_counts`` says what the caps left out. The
    rows come from :data:`_MAP_TREE_CHILDREN_SQL`, over the same ``cur`` and
    the same ``seen`` text as the counts. So no rule of reach is added.

    AMR-6 (task 4205): ``children`` also holds the job rows of SW-116, from
    the same statement and inside the same caps. A job reads ``queued``,
    ``working``, ``completed``, ``failed`` or ``unknown``
    (:func:`_tree_child_state`). A job that ended more than
    :data:`MAP_TREE_JOB_FOLD_S` seconds ago has no row.
    ``truncated_counts.jobs`` counts the job rows that the caps left out.

    SW-107c (§3.12.10, "Node lifetime"): ``sessions`` also holds the kept
    nodes of :func:`_kept_nodes`, after the listed ones. Each has no run row,
    no task, no sub-agent and no job, and it counts in ``people`` only. They
    share the cap of :data:`MAP_SUMMARY_SESSIONS_MAX` and the room of the
    tree, and a kept node that does not fit sets ``truncated``. They join
    ``:nodes`` of the lines, so a lane keeps its line and its team. With a
    ``project_id``, a node that step 3 of :func:`_outside_project` lists stays
    a context row, and is not kept.

    AMR-16 (task 4299): while :func:`wait_share_allowed` holds the org, the
    answer may hold ``wait_share`` (:data:`WAIT_SHARE_KEYS`), from ONE more
    statement over the same ``seen`` text and the same scope
    (:data:`_WAIT_SHARE_SQL`). :func:`wait_share_out` decides when it is absent.
    """
    me = actor(user).strip().lower()
    async with _tenant_session() as db:
        vis, admin, led, viewer = await _map_scope(db, user, project_id)
        if not agent_runs_enabled():
            return _empty_map(viewer)
        scoped = project_id is not None
        params: dict[str, Any] = {**vis.params, "me": me, "led": led}
        if scoped:
            params["pid"] = project_id

        async def read(template: str, *, wide: bool = False, only: str | None = None,
                       node: str = "true", **more: Any) -> list[Any]:
            # ``wide``: the ONE ``seen`` text with no project filter (AMR-5b).
            sql = _map_sql(template, vis=vis, admin=admin, scoped=scoped and not wide,
                           only=only, node=node)
            return list((await db.execute(text(sql), {**params, **more})).fetchall())

        sessions = await read(_MAP_SUMMARY_SQL, cap=MAP_SUMMARY_SESSIONS_MAX + 1)
        kept = sessions[:MAP_SUMMARY_SESSIONS_MAX]
        nodes = sorted(str(s.node_id) for s in kept)
        # SW-107c: the dispatcher runs of the open runs of the listed nodes.
        refs = _open_refs(kept)
        named = await read(_MAP_KEEP_SQL, only=_keep_only(scoped), refs=refs) if refs else []
        held = _kept_nodes(named, {str(s.node_id) for s in sessions})
        # AMR-5b P8: a ref of an open lane that the scope does not hold.
        outside_open = set(refs) - {str(r.id) for r in named}
        outside = await _outside_project(
            db, vis, read, nodes, held={k.node_id for k in held}, outside_open=outside_open,
        ) if scoped and nodes else None
        if outside:
            # A node that the map of everyone lists stays a context row (AMR-5b).
            ctx_ids = {c["id"] for c in outside.contexts}
            held = [k for k in held if k.node_id not in ctx_ids]
        stays = held[:max(0, MAP_SUMMARY_SESSIONS_MAX - len(kept))]
        cut = len(held) - len(stays)
        if outside:
            gone = {k.node_id for k in held[len(stays):]}
            outside.lines = {p for p in outside.lines if p[0] not in gone}
        line_nodes = sorted({*nodes, *(k.node_id for k in stays)})
        ranked = await read(
            _MAP_TASK_RUNS_SQL, nodes=nodes, cap=MAP_SUMMARY_TASKS_MAX,
        ) if nodes else []
        lines = await read(
            _MAP_SUMMARY_LINES_SQL, nodes=line_nodes, cap=MAP_SUMMARY_SESSIONS_MAX + 1,
        ) if nodes else []
        counted = await read(_MAP_CHILD_COUNTS_SQL, nodes=nodes) if nodes else []
        jobs_counted = await read(_MAP_JOB_COUNTS_SQL, nodes=nodes) if nodes else []
        room = (MAP_TREE_NODES_MAX - len(kept) - len(stays)
                - len(outside.contexts if outside else []))
        kids = await read(
            _MAP_TREE_CHILDREN_SQL, nodes=[str(s.node_id) for s in kept],
            per=MAP_TREE_SUBAGENTS_MAX, cap=room,
        ) if tree and nodes and room > 0 else []
        view = await _ref_view(
            db, _map_sql(_MAP_REF_RUNS_SQL, vis=vis, admin=admin, scoped=scoped), params,
            [r for r in ranked if r.task_rank == 1], admin=admin, me=me)
        # SW-118: the "handed to" lines of the last 24 hours.
        handoffs = await read(_MAP_HANDOFFS_SQL, cap=MAP_HANDOFFS_MAX + 1)
        # LIMIT-1b (§3.12.20): the paused word of each listed node, as the map.
        limits_on = limit_pause.limits_on()
        paused = await _paused_words(db, kept) if limits_on else {}
        steer = await _steer_marks(db, [*kept, *stays])
        # AMR-16: the wait share of today, through the same ``seen`` and scope.
        share_rows = await read(_WAIT_SHARE_SQL, **_WAIT_SHARE_BINDS) if wait_share_allowed(
            getattr(user, "organization_id", None)) else []
        # MCAP-6a: which machine is down, resting or not in use.
        machines = await _map_machines(db, vis, admin, scoped, params, [*kept, *stays])

    counts = {str(c.node_id): c for c in counted}
    job_counts = {str(c.node_id): c for c in jobs_counted}
    order = {str(s.node_id): i for i, s in enumerate(kept)}
    # The first row of a node is its lead run. Each row names one task.
    runs = [r for r in ranked if r.task_rank == 1]
    tasks: dict[str, list[dict[str, Any]]] = {}
    for r in ranked:
        tasks.setdefault(str(r.node_id), []).append(_task_words(r))
    pairs = sorted({(str(x.from_id), str(x.to_id)) for x in lines[:MAP_SUMMARY_SESSIONS_MAX]}
                   | (outside.lines if outside else set()))
    # SW-115: the newest event of each pair, for the team of each node.
    line_at = dict(outside.times if outside else {})
    for x in lines:
        pair = (str(x.from_id), str(x.to_id))
        seen_at = line_at.get(pair)
        if seen_at is None or (x.last_at is not None and x.last_at > seen_at):
            line_at[pair] = x.last_at
    shown_lines = pairs[:MAP_SUMMARY_SESSIONS_MAX]
    teams = _teams(shown_lines, line_at)
    extra: dict[str, Any] = dict(machines)
    # AMR-16: absent with the flag off, under the floor, or with no run time.
    share = wait_share_out(share_rows[0]) if share_rows else None
    if share is not None:
        extra["wait_share"] = share
    if tree:
        # The sub-agents that the counts hold and the rows left out, so the map says so.
        held_kids = sum(int(c.total or 0) for c in counted)
        job_rows = sum(1 for c in kids if c.job_kind is not None)
        # AMR-6: the job rows before the caps. With no row, the read did not run
        # or held none. With no room at all, the open jobs are the floor.
        jobs_held = (int(kids[0].jobs_held or 0) if kids
                     else sum(int(c.working or 0) for c in jobs_counted) if room <= 0 else 0)
        extra["truncated_counts"] = {
            # SW-107c: a kept node that does not fit counts as a session left out.
            "sessions": (max(0, int(sessions[0].total_nodes or 0) - len(kept))
                         if sessions else 0) + cut,
            "subagents": max(0, held_kids - (len(kids) - job_rows)),
            "jobs": max(0, jobs_held - job_rows),
        }
    return {
        "people": _people_of([*kept, *stays]),
        "sessions": [{
            **_steer_node(_paused_node(
                _session_row(s, _summary_state(s), teams.get(str(s.node_id))),
                s, paused, limits_on), s, steer),
            "subagents": _subagent_counts(counts.get(str(s.node_id))),
            # SW-116: the jobs of the node, apart from its sub-agents.
            "jobs": _job_counts(job_counts.get(str(s.node_id))),
            "tasks": tasks.get(str(s.node_id), []),
        } for s in kept]
        # SW-107c: the kept nodes come after the listed ones, with no run row.
        + [_steer_node(_paused_node(_kept_row(k, teams.get(k.node_id)), k, paused, limits_on),
                       k, steer)
           for k in stays]
        + (outside.contexts if outside else []),
        "runs": [_run_row(r, view)
                 for r in sorted(runs, key=lambda r: order[str(r.node_id)])],
        # SW-115: each line gives its kind, by the role of the node at ``to``.
        "lines": _line_rows(shown_lines, {str(s.node_id): s.role for s in [*kept, *stays]}),
        "handoffs": _handoffs_out(handoffs, view),
        "children": [_child_row(c, _tree_child_state(c, bool(c.is_open))) for c in kids],
        "count": int(sessions[0].total_runs or 0) if sessions else 0,
        "truncated": (len(sessions) > MAP_SUMMARY_SESSIONS_MAX
                      or cut > 0
                      or len(lines) > MAP_SUMMARY_SESSIONS_MAX
                      or len(pairs) > MAP_SUMMARY_SESSIONS_MAX
                      or len(handoffs) > MAP_HANDOFFS_MAX
                      or bool(outside and outside.truncated)
                      or any(extra.get("truncated_counts", {}).values())),
        "viewer": viewer,
        **extra,
    }


# ── WS-MCP AMR-16: the wait share of the program strip (software_factory.md §5.1) ──

#: The keys of ``wait_share`` on the summary read and the tree read, in this
#: order. ``share`` is ``person_s / (person_s + agent_s)``, from 0 to 1, with 4
#: places. ``person_s`` and ``agent_s`` are whole seconds. ``runs`` counts the
#: measured runs of the window, and ``finished_tasks`` the tasks done today
#: that hold one of them. ``window`` is :data:`WAIT_SHARE_WINDOW`, and
#: ``asks_only`` is always true: only an ask to a person counts as person time.
WAIT_SHARE_KEYS: tuple[str, ...] = (
    "share", "person_s", "agent_s", "runs", "finished_tasks", "window", "asks_only",
)

#: The window of the wait share: today, as the UTC day (``_TODAY_UTC`` of
#: ``analytics_agents``, the day of the pulse).
WAIT_SHARE_WINDOW = "today_utc"

#: The least number of finished tasks with a measured run in the window. Under
#: it the figure is absent, never 0. It is the one floor of the map advisor.
WAIT_SHARE_FLOOR = FLOOR_ITEMS

#: AMR-16 (owner picks of 2026-12-09, answer 77cafcb2). ONE statement over the
#: ONE ``seen`` text, so the reach (``task_visibility_clause`` and
#: :func:`_reach_sql`) and the project scope (``{only}``) are those of the map.
#: It adds no second rule of reach.
#:
#: * ``measured``: each run of ``seen`` that has an agent time
#:   (``RUN_MEASURED_SQL``) and that ended today, by the run test of
#:   ``analytics_agents.failed_today_sql``. ``person_s`` is ``w.wait_s`` of
#:   ``run_time_joins_sql``: the waits on the asks (``elicitation``) of the run,
#:   to their answers. A member wait with no ask does not count.
#:   ``agent_s`` is ``RUN_AGENT_SECONDS_SQL``, the agent time of the KPI tile.
#: * ``finished``: the tasks of ``measured`` that the cycle text of the
#:   analytics reads (``analytics.cycle_cte_sql``, one window of 1 week) counts
#:   as done, with the finish today. It is no second rule of "done".
#:
#: The org predicate is defence in depth beside FORCE RLS, which the session
#: binds. It binds ``:weeks``, ``:closing``, ``:done_cat`` and ``:started_cat``
#: (:data:`_WAIT_SHARE_BINDS`).
_WAIT_SHARE_SQL = "{head}seen AS (" + _SEEN_RUNS_SQL + """), measured AS (
    SELECT r.id, r.task_id,
           coalesce(w.wait_s, 0) AS person_s,
           """ + RUN_AGENT_SECONDS_SQL + """ AS agent_s
      FROM seen
      JOIN pm_agent_runs r ON r.id = seen.id AND r.task_id IS NOT NULL
     """ + run_time_joins_sql() + """
     WHERE r.organization_id = CAST(:vis_org AS uuid)
       AND """ + RUN_MEASURED_SQL + """
       AND coalesce(r.ended_at, r.last_activity_at) >= """ + _TODAY_UTC + """
), finished AS (
""" + cycle_cte_sql("t.id IN (SELECT task_id FROM measured)") + """
    SELECT c.task_id FROM cyc c
     WHERE c.to_category = :done_cat
       AND c.finished_at >= """ + _TODAY_UTC + """
)
SELECT count(*) AS runs,
       coalesce(sum(person_s), 0) AS person_s,
       coalesce(sum(agent_s), 0) AS agent_s,
       (SELECT count(*) FROM finished) AS finished_tasks
  FROM measured
"""

#: The binds of the cycle text in :data:`_WAIT_SHARE_SQL`. One week holds
#: today, because the week of the window starts on the Monday of today.
_WAIT_SHARE_BINDS: dict[str, Any] = {
    "weeks": 1,
    "closing": sorted(CLOSING_CATEGORIES),
    "done_cat": COMPLETED_CATEGORY,
    "started_cat": STARTED_CATEGORY,
}


def wait_share_out(row: Any) -> dict[str, Any] | None:
    """The ``wait_share`` value (:data:`WAIT_SHARE_KEYS`) of one row of
    :data:`_WAIT_SHARE_SQL`, or None when the figure is absent.

    It is absent with no measured run, with fewer than
    :data:`WAIT_SHARE_FLOOR` finished tasks, and when the person time and the
    agent time add up to 0. A run with no ask adds agent time only, so a
    share of 0 is a real figure above the floor.
    """
    runs = int(getattr(row, "runs", 0) or 0)
    finished = int(getattr(row, "finished_tasks", 0) or 0)
    person = max(0.0, float(getattr(row, "person_s", 0) or 0))
    agent = max(0.0, float(getattr(row, "agent_s", 0) or 0))
    total = person + agent
    if runs == 0 or finished < WAIT_SHARE_FLOOR or total <= 0:
        return None
    return {
        "share": round(person / total, 4),
        "person_s": round(person),
        "agent_s": round(agent),
        "runs": runs,
        "finished_tasks": finished,
        "window": WAIT_SHARE_WINDOW,
        "asks_only": True,
    }


class _Outside:
    """What AMR-5b adds to a summary in the scope of a project: the context
    rows (:data:`MAP_CONTEXT_KEYS`), the lines to the listed lanes, and
    whether its first read passed its cap. SW-115: *times* holds the newest
    event of each line, for the team of each node (:func:`_teams`)."""

    __slots__ = ("contexts", "lines", "times", "truncated")

    def __init__(self, contexts: list[dict[str, Any]], lines: set[tuple[str, str]],
                 truncated: bool, times: dict[tuple[str, str], Any] | None = None) -> None:
        self.contexts = contexts
        self.lines = lines
        self.times = times or {}
        self.truncated = truncated


def _context_row(row: Any, project_name: str | None) -> dict[str, Any]:
    """One context row (:data:`MAP_CONTEXT_KEYS`). It joins ``sessions`` and
    nothing else: no person count, no run, no child and no ``count``."""
    return {
        "id": str(row.node_id),
        "name": _session_name(row),
        "person": str(row.person),
        "context": True,
        "context_project": {"name": project_name} if project_name else None,
    }


def _leaf_name(paths: dict[str, list[dict[str, str]]], project_id: str) -> str | None:
    """The name of *project_id* when the viewer may see it, else ``None``.
    :func:`visible_project_paths` gives an empty path for a hidden project."""
    path = paths.get(project_id) or []
    if not path or path[-1].get("id") != project_id:
        return None
    return _line(path[-1].get("name")) or None


async def _outside_project(
    db: Any, vis: Any, read: Any, nodes: list[str], *,
    held: set[str] | None = None, outside_open: set[str] | None = None,
) -> _Outside:
    """AMR-5b (``agent_coordination.md`` §3.12.8, G8). The orchestrator of a
    listed lane whose run is outside the project.

    1. :data:`_MAP_OUTSIDE_REFS_SQL`: the dispatcher runs of the listed lanes
       that the lines of the scope do not resolve. None: no other read.
    2. :data:`_MAP_DISPATCHERS_SQL` resolves them through the ONE ``seen``
       text with no project filter. A hidden run gives no row, so its line drops.
       A dispatcher whose node is listed gives a line only. The cap of the lines
       counts only these resolved lines, so a hidden run never sets ``truncated``
       and never pushes a visible line out.
    3. Only for a node that is not listed: :data:`_MAP_SUMMARY_SQL` with no
       project filter, kept to those nodes. A node that it does not list
       gives no row and no line. So the rule of a node stays ONE rule.
    4. Only for the nodes of step 3: :data:`_MAP_CONTEXT_PROJECTS_SQL`.

    The project of a context node is that of its newest current run outside
    the scoped subtree whose project ``Visibility.project_clause`` keeps. With
    no such run, it is ``None``. A project of the scope is never named.

    SW-107c. *held* holds the nodes that the keep rule may list in the scope
    (:func:`_kept_nodes`). Step 3 still reads them: a node that it lists stays
    a context row, and the caller does not keep it. Step 3 never makes a row
    for a node of *held* that it does not list, and the line of such a node
    stays, because the caller may keep the node. The caller drops that line
    when the node does not fit. *outside_open* holds the dispatcher runs of
    the OPEN runs of the listed nodes that the scoped ``seen`` does not hold
    (P8). When step 3 does not list the node of such a run, the run of step
    2 still gives its context row, with its name and its person.
    """
    held = held or set()
    outside_open = outside_open or set()
    refs = await read(_MAP_OUTSIDE_REFS_SQL, nodes=nodes)
    if not refs:
        return _Outside([], set(), False)
    found = await read(_MAP_DISPATCHERS_SQL, wide=True, only=_THESE_RUNS,
                       refs=sorted({str(r.ref) for r in refs}))
    by_run = {str(d.id): str(d.node_id) for d in found}
    run_of = {str(d.id): d for d in found}
    resolved = sorted({(by_run[str(r.ref)], str(r.to_id)) for r in refs
                       if str(r.ref) in by_run and by_run[str(r.ref)] != str(r.to_id)})
    over = len(resolved) > MAP_SUMMARY_SESSIONS_MAX
    pairs = resolved[:MAP_SUMMARY_SESSIONS_MAX]
    listed = set(nodes)
    wanted = sorted({f for f, _ in pairs if f not in listed})
    contexts: list[dict[str, Any]] = []
    if wanted:
        rows = await read(_MAP_SUMMARY_SQL, wide=True, node=_CONTEXT_NODES,
                          ctx=wanted, cap=len(wanted))
        got = {str(c.node_id) for c in rows}
        # P8: the dispatcher of an open lane, outside the scope, that step 3
        # does not list. One row for each node, from one of its runs.
        late: dict[str, Any] = {}
        for ref in sorted(outside_open & set(by_run)):
            node = by_run[ref]
            if node in wanted and node not in got and node not in held:
                late.setdefault(node, run_of[ref])
        names = await _context_projects(
            db, vis, read, [str(c.node_id) for c in rows] + sorted(late))
        contexts = [_context_row(c, names.get(str(c.node_id))) for c in rows] + [
            _context_row(late[n], names.get(n)) for n in sorted(late)]
    shown = listed | {c["id"] for c in contexts} | held
    kept = {p for p in pairs if p[0] in shown}
    times: dict[tuple[str, str], Any] = {}
    for r in refs:
        pair = (by_run.get(str(r.ref), ""), str(r.to_id))
        if pair in kept and r.last_at is not None:
            old = times.get(pair)
            times[pair] = r.last_at if old is None else max(old, r.last_at)
    return _Outside(contexts, kept, over, times)


async def _context_projects(db: Any, vis: Any, read: Any, ctx: list[str]) -> dict[str, str]:
    """Node id to the name of its project (step 4 of :func:`_outside_project`):
    the newest current run outside the scope whose project the viewer may see."""
    if not ctx:
        return {}
    rows = await read(_MAP_CONTEXT_PROJECTS_SQL, only="", ctx=ctx)
    paths = await visible_project_paths(db, vis, [r.project_id for r in rows])
    names: dict[str, str] = {}
    for r in rows:
        node = str(r.node_id)
        if node in names:
            continue
        name = _leaf_name(paths, str(r.project_id))
        if name:
            names[node] = name
    return names


async def _kept_node_of(read: Any, node_id: str, scoped: bool) -> SimpleNamespace | None:
    """SW-107c P7. The kept node *node_id* of the summary in the scope of the
    read, or ``None``. It runs the keep rule of :func:`_agent_map_summary`:
    the summary sessions with their cap, then the keep read of their refs.
    So the node id stays the same opaque id, and a node that the viewer
    cannot see gives ``None``. It reads only when the summary does not list
    the node. The cap of the room does not apply: the rule decides alone."""
    every = await read(_MAP_SUMMARY_SQL, MAP_SUMMARY_SESSIONS_MAX + 1)
    refs = _open_refs(every[:MAP_SUMMARY_SESSIONS_MAX])
    if not refs:
        return None
    named = await read(_MAP_KEEP_SQL, 0, only=_keep_only(scoped), refs=refs)
    held = _kept_nodes(named, {str(s.node_id) for s in every})
    return next((k for k in held if k.node_id == node_id), None)


def _merge_runs(runs: list[Any], named: list[Any]) -> list[Any]:
    """SW-107c P7. The runs of a kept node in ``cur`` and its named runs D,
    each run once, in the order of :data:`_CUR_RUN_ORDER`. A kept node has no
    open run, so that order is the end, newest first, then the id. The caller
    applies the cap of :data:`MAP_RUNS_MAX`."""
    by_id = {str(r.id): r for r in [*runs, *named]}
    rows = sorted(by_id.values(), key=lambda r: str(r.id), reverse=True)
    return sorted(rows, key=lambda r: _time_rank(r.life_at))


async def _agent_map_session(
    user: UserContext, *, project_id: str | None, node_id: str,
) -> dict[str, Any]:
    """``session=<node id>`` (AMR-4, ``agent_coordination.md`` §3.12.9).

    The runs and the sub-agents of ONE node, in the shape of the map. A node id
    is a name for a node, never a grant: the rows come through the ONE ``seen``
    text, so a node that the caller may not see gives the empty map, as an id
    that no node has. ``lines`` is empty.

    SW-107c P7: a node that the summary does not list may be a kept node
    (:func:`_kept_node_of`), by the same keep rule in the same scope. Its
    ``runs`` are its runs in ``cur`` and its named runs D, each once.
    ``count`` is 0, and ``can_release`` is False, because no run is open.
    """
    me = actor(user).strip().lower()
    async with _tenant_session() as db:
        vis, admin, led, viewer = await _map_scope(db, user, project_id)
        if not agent_runs_enabled():
            return _empty_map(viewer)
        scoped = project_id is not None
        params: dict[str, Any] = {**vis.params, "me": me, "led": led, "node_id": node_id}
        if scoped:
            params["pid"] = project_id

        async def read(template: str, cap: int, node: str = "true",
                       hand_task: str = "", only: str | None = None,
                       **more: Any) -> list[Any]:
            sql = _map_sql(template, vis=vis, admin=admin, scoped=scoped, node=node,
                           hand_task=hand_task, only=only)
            return list((await db.execute(
                text(sql), {**params, **more, "cap": cap})).fetchall())

        sessions: list[Any] = await read(_MAP_SUMMARY_SQL, 1, node="node_id = :node_id")
        held = None if sessions else await _kept_node_of(read, node_id, scoped)
        if not sessions and held is None:
            return _empty_map(viewer)
        runs = await read(_MAP_NODE_RUNS_SQL, MAP_RUNS_MAX + 1)
        if held is not None:
            sessions = [held]
            runs = _merge_runs(runs, held.runs)
        children = await read(_MAP_NODE_CHILDREN_SQL, MAP_CHILDREN_MAX + 1)
        # SW-62 item 4: offer the release of the session only when the flag
        # is on and the end rule lets the caller end one open run of it.
        can_release = agent_bulk_release_allowed(getattr(user, "organization_id", None)) and (
            await may_end_any(db, user, [str(r.id) for r in runs[:MAP_RUNS_MAX]]))
        view = await _ref_view(
            db, _map_sql(_MAP_REF_RUNS_SQL, vis=vis, admin=admin, scoped=scoped), params,
            runs[:MAP_RUNS_MAX], admin=admin, me=me)
        # SW-118: the "handed to" lines that start or end at this node.
        # AMR-11: one line for each task, with its ``task_id``.
        handoffs = await read(_MAP_HANDOFFS_SQL, MAP_HANDOFFS_MAX + 1, node=_HANDOFF_OF_NODE,
                              hand_task=_HANDOFF_BY_TASK)
        # LIMIT-1b (§3.12.20): the paused word of the node, as the map. A kept
        # node has no open run, so it reads null.
        limits_on = limit_pause.limits_on()
        paused = await _paused_words(db, sessions) if limits_on else {}
        steer = await _steer_marks(db, sessions)

    return {
        "people": _people_of(sessions),
        # SW-115: the read lists one node, so its team is its own id.
        "sessions": [_steer_node(_paused_node(_session_row(s, _summary_state(s)), s, paused,
                                              limits_on), s, steer)
                     for s in sessions],
        "runs": [_run_row(r, view) for r in runs[:MAP_RUNS_MAX]],
        "lines": [],
        "handoffs": _handoffs_out(handoffs, view, by_task=True),
        "children": [
            _child_row(c, _child_state(c, bool(c.is_open)))
            for c in children[:MAP_CHILDREN_MAX]
        ],
        # SW-107c: a kept node counts no run (``total_runs`` is 0).
        "count": int(sessions[0].total_runs or 0),
        "truncated": (len(runs) > MAP_RUNS_MAX or len(children) > MAP_CHILDREN_MAX
                      or len(handoffs) > MAP_HANDOFFS_MAX),
        "viewer": viewer,
        # SW-62 item 4: the flag is on, and the caller may end at least one
        # open run of the node (`agent_runs.may_end_any`, the one end rule).
        # It grants nothing: the route checks each run again.
        "can_release": bool(can_release),
    }


#: SW-62 item 4 (task 4137). The runs of ONE node for the release of a
#: session: each current run of ``cur``, open or ended in the window, through
#: the ONE ``seen`` text (D12). An ended run keeps a released node known, so a
#: second release answers 200 with nothing to do.
_MAP_NODE_RELEASE_SQL = _MAP_CUR_CTE + """
SELECT cur.id, cur.is_open
  FROM cur
 WHERE cur.node_id = :node_id
 ORDER BY cur.is_open DESC, cur.id
 LIMIT :cap
"""

#: The most open runs that one release of a session reads. A session with
#: more keeps the rest open, and the next release takes them.
SESSION_RELEASE_MAX = MAP_RUNS_MAX


async def session_open_runs(
    user: UserContext, *, node_id: str, project_id: str | None,
) -> list[str] | None:
    """The ids of the open runs of the node *node_id* that the caller may see
    (SW-62 item 4), or ``None`` when the caller sees no current run of it.

    The rows come through the ONE ``seen`` text in the scope of *project_id*,
    as ``session=`` reads them, so a node id is a name and never a grant. A
    node of another organization, a node that the caller may not see and an
    id that no node has all give ``None``. A project that the caller cannot
    see answers the one 404 of :func:`_not_found`. *node_id* must match
    :data:`MAP_NODE_ID` (the caller checks it).
    """
    me = actor(user).strip().lower()
    async with _tenant_session() as db:
        vis, admin, led, _viewer_level = await _map_scope(db, user, project_id)
        scoped = project_id is not None
        params: dict[str, Any] = {**vis.params, "me": me, "led": led, "node_id": node_id,
                                  "cap": SESSION_RELEASE_MAX}
        if scoped:
            params["pid"] = project_id
        rows = list((await db.execute(
            text(_map_sql(_MAP_NODE_RELEASE_SQL, vis=vis, admin=admin, scoped=scoped)),
            params,
        )).fetchall())
    if not rows:
        return None
    return [str(r.id) for r in rows if r.is_open]


async def _agent_map(
    user: UserContext, *, project_id: str | None, show_quiet: bool,
) -> dict[str, Any]:
    """The map read of SW-102 (``agent_coordination.md`` §3.12.2).

    People, session nodes and the open runs that the caller may see, through
    the ONE ``seen`` text. ``lines`` joins the session nodes of who
    dispatched whom (SW-107), when the caller sees both runs. No value of the
    answer holds a session key or an address (§3.12.4 rule 5). SW-106: a session
    node holds the machine, its kind and the model of its newest visible run
    (:func:`_place_of`). The read lists no chat agent, so no built-in or org
    agent has a model here (rule 4). *project_id* is a checked UUID
    (:func:`parse_map_query`). A project that the caller cannot see answers
    the one 404 of :func:`_not_found`.

    SW-110: ``children`` lists the open child runs (SW-39) of the listed
    runs, each with its own name, state and model (:data:`MAP_CHILD_KEYS`).
    A child is reachable only through a listed run of ``live``, so a parent
    that the caller cannot see leaves no child. ``count`` counts no child.

    ``truncated`` is True when the runs, the session nodes, the lines or the
    children pass their cap. For the runs it counts the LISTED runs only. When more than
    :data:`MAP_RUNS_MAX` runs are quiet and ``show_quiet`` is off,
    ``truncated`` is False while ``count`` is over the cap.

    SW-107c (§3.12.10, "Node lifetime"): ``sessions`` also holds the kept
    nodes of :func:`_kept_nodes`, after every node with an open run. Each
    reads ``done`` or ``failed`` (:func:`_summary_state`), counts no run and
    counts in ``people`` only. They share :data:`MAP_SESSIONS_MAX`, and a kept
    node that does not fit sets ``truncated``. They join ``:nodes`` of
    :data:`_MAP_LINES_SQL`, so a lane keeps its line and its team.
    """
    me = actor(user).strip().lower()
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        if project_id is not None:
            try:
                await load_visible_project(db, vis, project_id)
            except HTTPException:
                # The same body as the flag off, so the 404 names no input.
                raise _not_found() from None
        admin = bool(vis.unrestricted)
        led = sorted(await led_projects(db, user)) if not admin else []
        viewer = _viewer(admin, led)
        if not agent_runs_enabled():
            # The overview lists no outside agent while the runs flag is off.
            return _empty_map(viewer)
        scoped = project_id is not None
        params: dict[str, Any] = {**vis.params, "me": me, "led": led}
        if scoped:
            params["pid"] = project_id
        sessions = list((await db.execute(
            text(_map_sql(_MAP_SESSIONS_SQL, vis=vis, admin=admin, scoped=scoped)),
            {**params, "cap": MAP_SESSIONS_MAX + 1},
        )).fetchall())
        runs = list((await db.execute(
            text(_map_sql(_MAP_RUNS_SQL, vis=vis, admin=admin, scoped=scoped,
                          fold="true" if show_quiet else "NOT live.quiet")),
            {**params, "cap": MAP_RUNS_MAX + 1},
        )).fetchall())
        kept = sessions[:MAP_SESSIONS_MAX]
        nodes = {str(s.node_id) for s in kept}
        # SW-107c: the node of a dispatcher stays while one of its lanes is open.
        refs = _open_refs(kept)
        named = list((await db.execute(
            text(_map_sql(_MAP_KEEP_SQL, vis=vis, admin=admin, scoped=scoped,
                          only=_keep_only(scoped))),
            {**params, "refs": refs},
        )).fetchall()) if refs else []
        held = _kept_nodes(named, {str(s.node_id) for s in sessions})
        stays = held[:max(0, MAP_SESSIONS_MAX - len(kept))]
        # SW-107: one step from each listed node, and both ends listed.
        lines = list((await db.execute(
            text(_map_sql(_MAP_LINES_SQL, vis=vis, admin=admin, scoped=scoped)),
            {**params, "nodes": sorted(nodes | {k.node_id for k in stays}),
             "cap": MAP_RUNS_MAX + 1},
        )).fetchall()) if nodes else []
        listed = [r for r in runs[:MAP_RUNS_MAX] if str(r.node_id) in nodes]
        # SW-110: the children of the LISTED runs only, through ``live``.
        parents = sorted({str(r.id) for r in listed})
        children = list((await db.execute(
            text(_map_sql(_MAP_CHILDREN_SQL, vis=vis, admin=admin, scoped=scoped)),
            {**params, "parents": parents, "cap": MAP_CHILDREN_MAX + 1},
        )).fetchall()) if parents else []
        # SW-117: the holder runs of the listed runs that ``seen`` gives.
        view = await _ref_view(
            db, _map_sql(_MAP_REF_RUNS_SQL, vis=vis, admin=admin, scoped=scoped), params,
            listed, admin=admin, me=me)
        # SW-118: the "handed to" lines of the last 24 hours.
        handoffs = list((await db.execute(
            text(_map_sql(_MAP_HANDOFFS_SQL, vis=vis, admin=admin, scoped=scoped)),
            {**params, "cap": MAP_HANDOFFS_MAX + 1},
        )).fetchall())
        # LIMIT-1b (§3.12.20): the paused word of the newest run of each
        # node, which `seen` gave the viewer. Only while the flag holds the org.
        limits_on = limit_pause.limits_on()
        paused = await _paused_words(db, kept) if limits_on else {}
        steer = await _steer_marks(db, [*kept, *stays])
        # MCAP-6a: which machine is down, resting or not in use.
        machines = await _map_machines(db, vis, admin, scoped, params, [*kept, *stays])

    # SW-115: the kind of each line, and the team of each node.
    pairs = [(str(x.from_id), str(x.to_id)) for x in lines[:MAP_RUNS_MAX]]
    teams = _teams(pairs, {(str(x.from_id), str(x.to_id)): x.last_at for x in lines})
    return {
        "people": _people_of([*kept, *stays]),
        "sessions": [_steer_node(_paused_node(
            _session_row(s, _session_state(s), teams.get(str(s.node_id))),
            s, paused, limits_on), s, steer)
                     for s in kept]
        # SW-107c: the kept nodes come after every node with an open run.
        + [_steer_node(_paused_node(_session_row(k, _summary_state(k), teams.get(k.node_id)),
                                    k, paused, limits_on), k, steer) for k in stays],
        "runs": [_run_row(r, view) for r in listed],
        # SW-107: who dispatched whom, from session node to session node.
        "lines": _line_rows(pairs, {str(s.node_id): s.role for s in [*kept, *stays]}),
        # SW-118: who handed work to whom, in the last 24 hours.
        "handoffs": _handoffs_out(handoffs, view),
        # SW-110: the sub-agents of the listed runs. ``count`` counts parent
        # runs only. The model is the child's own, or None.
        "children": [_child_row(c, MAP_CHILD_STATE) for c in children[:MAP_CHILDREN_MAX]],
        "count": int(sessions[0].total_runs or 0) if sessions else 0,
        "truncated": (len(runs) > MAP_RUNS_MAX or len(sessions) > MAP_SESSIONS_MAX
                      or len(held) > len(stays)
                      or len(lines) > MAP_RUNS_MAX or len(children) > MAP_CHILDREN_MAX
                      or len(handoffs) > MAP_HANDOFFS_MAX),
        "viewer": viewer,
        **machines,
    }


# ── WS-SF SF-10b: the review-round read (software_factory.md §5.3) ──────────

#: The window of the list, in days: the longest one, and the default.
REVIEW_DAYS_MAX = 90
REVIEW_DAYS_DEFAULT = 28
#: The shape of ``days``: a whole number with no sign, space or leading zero.
_REVIEW_DAYS = re.compile(r"[1-9][0-9]?")

#: The most pull requests of one answer, the newest first, and the most rounds
#: of one pull request. The read fetches one more pull request, so the next one
#: sets ``truncated``. No cap changes a count.
REVIEW_PRS_MAX = 500
REVIEW_ROUNDS_MAX = 100

#: The keys of the answer, of one pull request and of one round.
REVIEW_KEYS: tuple[str, ...] = (
    "floor", "days", "reviewed", "approved_first", "share", "prs", "truncated", "viewer",
)
REVIEW_ENTRY_KEYS: tuple[str, ...] = ("pr", "verdict", "first_pass", "first_at")
REVIEW_ROUND_KEYS: tuple[str, ...] = ("round", "verdict", "at", "run_id")

#: The word of each rank of ``worst``. A higher rank is a worse verdict.
_REVIEW_WORST: dict[int, str] = {1: "approve", 2: "changes", 3: "block"}

#: The one reader of the review record. One row for each pull request that
#: holds a record under a run of ``seen``.
#:
#: ⚠️ D12. The caller gives ``seen`` NO project, session or run filter, so a
#: round-1 record under any run that the viewer sees counts in the fold. A
#: record joins ``seen`` with a LEFT JOIN and no filter on a ``seen`` column,
#: so a hidden record stays in its group and makes the group incomplete.
#: ``complete`` is NULL with no round 1. The verdict and the date of a group
#: leave only when it is complete, and a round leaves only for a record of a
#: run of ``seen``. The owner is the run of the earliest round-1 record, by the
#: time of the record and then its id.
#:
#: ``{node}`` picks the groups: the owner filters and the window of the list,
#: or ``true`` for one ``pr``. It runs AFTER the group, so it never changes a
#: verdict. The two counts cover each group that ``{node}`` keeps, before the
#: ``LIMIT``. The rounds are read only with ``:pr``, at most ``:rounds`` of
#: them. With no ``:pr``, ``rec`` takes only a pull request that holds a round-1
#: record in the window. That pick reads no ``seen`` column and drops no record
#: of a kept pull request. No index serves this read, so its cost still grows
#: with the records of the organization.
_REVIEW_ROUNDS_SQL = "{head}seen AS (" + _SEEN_RUNS_SQL + """), node_of AS (
    SELECT seen.id, seen.task_id, """ + _NODE_SQL + """ AS node_id FROM seen
), rec AS (
    SELECT c.id, c.review_pr AS pr, c.review_verdict AS verdict,
           c.review_round AS round_no, c.ended_at AS at,
           node_of.id AS run_id, node_of.task_id, node_of.node_id
      FROM pm_agent_runs c
      LEFT JOIN node_of ON node_of.id = c.parent_run_id
     WHERE c.kind = 'child' AND c.review_verdict IS NOT NULL
       AND (CAST(:pr AS text) IS NULL OR c.review_pr = CAST(:pr AS text))
       AND (CAST(:pr AS text) IS NOT NULL OR c.review_pr IN (
               SELECT n.review_pr FROM pm_agent_runs n
                WHERE n.kind = 'child' AND n.review_verdict IS NOT NULL
                  AND n.review_round = 1
                  AND n.ended_at > now() - make_interval(days => CAST(:days AS integer))
                  AND n.organization_id = """ + BOUND_ORG_SQL + """))
       AND c.organization_id = """ + BOUND_ORG_SQL + """
), grp AS (
    SELECT pr,
           bool_and(run_id IS NOT NULL) FILTER (WHERE round_no = 1) AS complete,
           max(CASE verdict WHEN 'approve' THEN 1 WHEN 'changes' THEN 2 ELSE 3 END)
             FILTER (WHERE round_no = 1) AS worst,
           min(at) FILTER (WHERE round_no = 1) AS first_at,
           (array_agg(run_id ORDER BY at, id) FILTER (WHERE round_no = 1))[1] AS owner_run,
           (array_agg(node_id ORDER BY at, id) FILTER (WHERE round_no = 1))[1] AS owner_node,
           (array_agg(task_id ORDER BY at, id) FILTER (WHERE round_no = 1))[1] AS owner_task,
           (array_agg(round_no ORDER BY round_no, at, id)
             FILTER (WHERE run_id IS NOT NULL AND CAST(:pr AS text) IS NOT NULL)
           )[1:CAST(:rounds AS integer)] AS round_nos,
           (array_agg(verdict ORDER BY round_no, at, id)
             FILTER (WHERE run_id IS NOT NULL AND CAST(:pr AS text) IS NOT NULL)
           )[1:CAST(:rounds AS integer)] AS verdicts,
           (array_agg(at ORDER BY round_no, at, id)
             FILTER (WHERE run_id IS NOT NULL AND CAST(:pr AS text) IS NOT NULL)
           )[1:CAST(:rounds AS integer)] AS ats,
           (array_agg(run_id ORDER BY round_no, at, id)
             FILTER (WHERE run_id IS NOT NULL AND CAST(:pr AS text) IS NOT NULL)
           )[1:CAST(:rounds AS integer)] AS run_ids
      FROM rec
     GROUP BY pr
    HAVING bool_or(run_id IS NOT NULL)
)
SELECT pr,
       CASE WHEN complete THEN worst END AS shown_worst,
       CASE WHEN complete THEN first_at END AS shown_at,
       round_nos, verdicts, ats, run_ids,
       count(*) FILTER (WHERE complete) OVER () AS reviewed,
       count(*) FILTER (WHERE complete AND worst = 1) OVER () AS approved_first
  FROM grp
 WHERE {node}
 ORDER BY shown_at DESC NULLS LAST, pr
 LIMIT :cap
"""

#: The list: each complete group whose earliest round-1 record is in the
#: window. The window picks pull requests, never records.
_REVIEW_IN_WINDOW = (
    "complete AND first_at > now() - make_interval(days => CAST(:days AS integer))")
#: The owner filters of the list. Each reads the owner run only.
_REVIEW_OF_NODE = "owner_node = CAST(:node_id AS text)"
_REVIEW_OF_RUN = "owner_run = CAST(:run AS uuid)"
_REVIEW_OF_PROJECT = (
    "EXISTS (SELECT 1 FROM pm_tasks ot WHERE ot.id = grp.owner_task"
    " AND ot.project_id IN (SELECT id FROM sub))")


@dataclass(frozen=True)
class ReviewQuery:
    """The checked values of one review read. ``days`` is ``None`` with a
    ``pr``, and a number for the list."""

    pr: str | None = None
    node_id: str | None = None
    run: str | None = None
    project_id: str | None = None
    days: int | None = None


def parse_review_query(
    pr: Any, session: Any, run: Any, project_id: Any, days: Any,
) -> ReviewQuery | None:
    """The values of a review read, or ``None`` for a bad value.

    *pr* excludes each other value. It is ``owner/repo#N`` in ASCII, in any
    case, and it leaves in lower case. *session* is a node id and *run* is a
    UUID, and at most one of the two comes. *project_id* takes the rule of the
    map (:func:`parse_map_query`). *days* is 1 to :data:`REVIEW_DAYS_MAX`, and
    :data:`REVIEW_DAYS_DEFAULT` when absent. The check reads nothing, and it
    echoes nothing.
    """
    if pr is not None:
        if any(value is not None for value in (session, run, project_id, days)):
            return None
        # ASCII first: ``lower`` maps some other letters onto ASCII ones.
        if not isinstance(pr, str) or len(pr) > REVIEW_PR_MAX or not pr.isascii():
            return None
        key = pr.lower()
        if re.fullmatch(REVIEW_PR_PATTERN, key) is None:
            return None
        return ReviewQuery(pr=key)
    if session is not None and run is not None:
        return None
    if session is not None and (
        not isinstance(session, str) or MAP_NODE_ID.fullmatch(session) is None
    ):
        return None
    run_id: str | None = None
    if run is not None:
        if not isinstance(run, str) or len(run) > MAP_PROJECT_ID_MAX:
            return None
        try:
            run_id = str(uuid.UUID(run))
        except ValueError:
            return None
    scope = parse_map_query(project_id, None)
    if scope is None:
        return None
    window = REVIEW_DAYS_DEFAULT
    if days is not None:
        if not isinstance(days, str) or _REVIEW_DAYS.fullmatch(days) is None:
            return None
        window = int(days)
        if window > REVIEW_DAYS_MAX:
            return None
    return ReviewQuery(node_id=session, run=run_id, project_id=scope[0], days=window)


def _review_entry(row: Any, *, with_rounds: bool) -> tuple[dict[str, Any], bool]:
    """``(one pull request of an answer, True when the round cap applied)``."""
    worst = None if row.shown_worst is None else int(row.shown_worst)
    entry: dict[str, Any] = {
        "pr": row.pr,
        "verdict": None if worst is None else _REVIEW_WORST[worst],
        "first_pass": None if worst is None else worst == 1,
        "first_at": _when(row.shown_at),
    }
    if not with_rounds:
        return entry, False
    rounds = list(zip(row.round_nos or [], row.verdicts or [], row.ats or [],
                      row.run_ids or [], strict=True))
    entry["rounds"] = [
        {"round": int(number), "verdict": verdict, "at": _when(at), "run_id": str(run_id)}
        for number, verdict, at, run_id in rounds[:REVIEW_ROUNDS_MAX]
    ]
    return entry, len(rounds) > REVIEW_ROUNDS_MAX


def _review_answer(rows: list[Any], query: ReviewQuery, viewer: str) -> dict[str, Any]:
    """The answer of :data:`REVIEW_KEYS`. Below the floor of the capacity
    advisor, the share and ``approved_first`` are null."""
    reviewed = int(rows[0].reviewed) if rows else 0
    approved = int(rows[0].approved_first) if rows else 0
    enough = reviewed >= FLOOR_ITEMS
    entries = [_review_entry(row, with_rounds=query.pr is not None)
               for row in rows[:REVIEW_PRS_MAX]]
    return {
        "floor": FLOOR_ITEMS,
        "days": query.days,
        "reviewed": reviewed,
        "approved_first": approved if enough else None,
        "share": approved / reviewed if enough else None,
        "prs": [entry for entry, _ in entries],
        "truncated": len(rows) > REVIEW_PRS_MAX or any(cut for _, cut in entries),
        "viewer": viewer,
    }


async def _agent_reviews(user: UserContext, query: ReviewQuery) -> dict[str, Any]:
    """The review-round read of SF-10b (``software_factory.md`` §5.3).

    The records of the bound organization, folded to one row for each pull
    request through the ONE ``seen`` text (:data:`_REVIEW_ROUNDS_SQL`). A
    project that the caller cannot see answers the one 404 of
    :func:`_not_found`. A run or a session that the caller cannot see owns no
    row, so it gives an empty answer. With agent runs off, the answer is empty.
    The read writes nothing.
    """
    me = actor(user).strip().lower()
    async with _tenant_session() as db:
        vis, admin, led, viewer = await _map_scope(db, user, query.project_id)
        if not agent_runs_enabled():
            return _review_answer([], query, viewer)
        scoped = query.project_id is not None
        params: dict[str, Any] = {
            **vis.params, "me": me, "led": led, "pr": query.pr, "cap": REVIEW_PRS_MAX + 1,
            "days": query.days, "rounds": REVIEW_ROUNDS_MAX + 1,
        }
        keep: list[str] = []
        if query.pr is None:
            keep.append(_REVIEW_IN_WINDOW)
        if query.node_id is not None:
            keep.append(_REVIEW_OF_NODE)
            params["node_id"] = query.node_id
        if query.run is not None:
            keep.append(_REVIEW_OF_RUN)
            params["run"] = query.run
        if scoped:
            keep.append(_REVIEW_OF_PROJECT)
            params["pid"] = query.project_id
        # ``only=""``: ``seen`` keeps each run that the viewer sees (D12).
        sql = _map_sql(_REVIEW_ROUNDS_SQL, vis=vis, admin=admin, scoped=scoped,
                       only="", node=" AND ".join(keep) or "true")
        rows = list((await db.execute(text(sql), params)).fetchall())
    return _review_answer(rows, query, viewer)


async def _review_shape(
    user: UserContext, *, pr: str | None, session: str | None, run: str | None,
    project_id: str | None, days: str | None,
) -> dict[str, Any]:
    """``shape=reviews``: the flag of the map, the checks and the read. The
    route checks ``AGENTS_VIEW_ORGS`` first. Each miss is the one 404."""
    if not agent_map_allowed(getattr(user, "organization_id", None)):
        raise _not_found()
    query = parse_review_query(pr, session, run, project_id, days)
    if query is None:
        raise _not_found()
    return await _agent_reviews(user, query)


# ── WS-AGA AGA-9: the drill-down of one agent ───────────────────────────────

#: The most runs in one drill-down (AGA-9, ``agents_view.md`` §6).
RUNS_MAX = 40

#: The longest agent key, in characters. A longer key is 404 before the regex.
AGENT_KEY_MAX = 128

#: The one shape of an agent key, as the overview writes it. ``built_in:<name>``
#: and ``org:<name>`` name a registry agent, and ``external:<client_via>`` an
#: outside agent. The stamp part is the CHECK of ``pm_agent_runs.client_via``
#: (migration 342). A key of another shape never reaches a read.
AGENT_KEY_PATTERN = re.compile(
    r"(?P<source>built_in|org):(?P<name>[A-Za-z0-9][A-Za-z0-9._-]{0,99})"
    r"|external:(?P<via>(?:mcp|studio):[a-z0-9:_.-]{1,60})"
)

#: The top keys of a drill-down answer, and the keys of one run (AGA-9).
#: Lean: no trace, no traceback, no tool list, no model, no stored error text.
ANSWER_KEYS: tuple[str, ...] = ("key", "source", "runs_of", "viewer", "runs", "count", "truncated")
RUN_KEYS: tuple[str, ...] = ("id", "state", "started_at", "ended_at", "run_seconds", "task", "error")

#: What a run of each source is (AGA-9). ``task``: a task run in
#: ``pm_agent_runs``. ``chat``: a chat run in ``agent_run``.
RUNS_OF = {"external": "task", "built_in": "chat", "org": "chat"}

#: The state of a chat run, in the words of the task run states
#: (``filters.AGENT_RUN_STATE_SQL``), so that a run reads one way in each
#: source. ``agent_run.status`` holds these four (``gateway/run_trace.py``).
CHAT_STATES: dict[str, str] = {
    "running": "working",
    "completed": "completed",
    "error": "failed",
    "cancelled": "stopped",
}

#: The error of a failed chat run. It never quotes ``agent_run``: the stored
#: message, the traceback and the trace stay executive-only.
CHAT_ERROR_WHAT = "This run failed before it finished."
CHAT_ERROR_NEXT = "Ask the agent again. If it fails again, tell an admin of your organization."


def parse_agent_key(raw: Any) -> tuple[str, str] | None:
    """``(source, name)`` of an agent key, or ``None`` for any other value.

    The check is the whole key against :data:`AGENT_KEY_PATTERN`, after a
    length cap. It reads nothing, and it echoes nothing.
    """
    if not isinstance(raw, str) or len(raw) > AGENT_KEY_MAX:
        return None
    found = AGENT_KEY_PATTERN.fullmatch(raw)
    if found is None:
        return None
    if found.group("via"):
        return "external", found.group("via")
    return found.group("source"), found.group("name")


def _seconds(start: Any, end: Any) -> float | None:
    if not isinstance(start, datetime) or not isinstance(end, datetime):
        return None
    return round(max(0.0, (end - start).total_seconds()), 1)


def _task_run_row(row: Any) -> dict[str, Any]:
    """One task run of an outside agent, lean (AGA-9).

    An open run has no end and no run time yet. The error is the one line
    of :func:`_external_error`, and the task title is one :func:`_line`.
    """
    is_open = str(row.status) in AGENT_RUN_OPEN_STATUSES
    ended = None if is_open else row.ended_at
    return {
        "id": str(row.id),
        "state": str(row.state),
        "started_at": _when(row.run_at),
        "ended_at": _when(ended),
        "run_seconds": None if is_open else _seconds(row.run_at, ended),
        "task": {"id": str(row.task_id), "title": _line(row.task_title, "Untitled task")},
        "error": _external_error(row, subject="This run"),
    }


def _chat_run_row(row: Any) -> dict[str, Any]:
    """One chat run of a built-in or org agent, lean (AGA-9).

    A running run has no end and no run time yet. The run time is the
    measured ``duration_ms`` when the store holds it. A chat run has no task.
    """
    status = str(row.status or "")
    running = status == "running"
    ended = None if running else row.ended_at
    if running:
        seconds = None
    elif row.duration_ms is not None:
        seconds = round(max(0, int(row.duration_ms)) / 1000, 1)
    else:
        seconds = _seconds(row.started_at, ended)
    error = None
    if status == "error":
        error = {"at": _when(ended), "what": CHAT_ERROR_WHAT, "next_step": CHAT_ERROR_NEXT}
    return {
        "id": str(row.id),
        "state": CHAT_STATES.get(status, "unknown"),
        "started_at": _when(row.started_at),
        "ended_at": _when(ended),
        "run_seconds": seconds,
        "task": None,
        "error": error,
    }


@router.get("/agents/{agent_key}/runs")
async def agent_recent_runs(
    agent_key: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The newest runs of one agent that the caller may see (AGA-9).

    The flag, the key shape and the reach each answer the one 404 of
    :func:`_not_found`. The org and the caller are the session's, never a
    value from the request (R5). The route writes nothing.
    """
    if not agents_view_allowed(getattr(user, "organization_id", None)):
        raise _not_found()
    parsed = parse_agent_key(agent_key)
    if parsed is None:
        raise _not_found()
    source, name = parsed
    builtin = _builtin_names()
    if source == "built_in" and name not in builtin:
        raise _not_found()
    if source == "external" and not agent_runs_enabled():
        # The overview lists no outside agent while the runs flag is off.
        raise _not_found()
    me = actor(user).strip().lower()
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        admin = bool(vis.unrestricted)
        led = sorted(await led_projects(db, user)) if not admin else []
        if source == "external":
            sql = _AGENT_RUNS_SQL.format(
                state=AGENT_RUN_STATE_SQL, gone=connection_gone_sql("r"),
                visible=task_visibility_clause(vis), reach=_reach_sql(admin),
                only=_ONE_AGENT,
            )
            found = list((await db.execute(text(sql), {
                **vis.params, "me": me, "led": led, "via": name, "cap": RUNS_MAX + 1,
            })).fetchall())
            if not found:
                # No run that the caller may see: the overview has no row of
                # this agent for the caller, so the key is out of reach.
                raise _not_found()
            rows = [_task_run_row(r) for r in found[:RUNS_MAX]]
        else:
            if source == "org":
                registered = {
                    str(getattr(r, "name", "") or "").strip()
                    for r in (await db.execute(
                        text(_ORG_AGENTS_SQL), {"vis_org": vis.organization_id},
                    )).fetchall()
                }
                # The overview lists a name of the code registry once, as built-in.
                if name not in registered or name in builtin:
                    raise _not_found()
            sql = _CHAT_RUNS_SQL.format(reach=_reach_sql(admin, runner="ar.user_id", task=None))
            found = list((await db.execute(text(sql), {
                "vis_org": vis.organization_id, "name": name, "me": me, "cap": RUNS_MAX + 1,
            })).fetchall())
            rows = [_chat_run_row(r) for r in found[:RUNS_MAX]]
    return {
        "key": agent_key,
        "source": source,
        "runs_of": RUNS_OF[source],
        "viewer": _viewer(admin, led),
        "runs": rows,
        "count": len(rows),
        "truncated": len(found) > RUNS_MAX,
    }
