"""Projects · Needs attention — WS-55 SW-11a (Metorite task #342).

Spec: ``project-docs/specs/external_agent_access.md`` §12.7.

    GET /projects/needs-attention?project_id=&mine=&offset=&limit=
        → {rows, counts, total, listed, offset, limit, capped}

The work that stopped and that waits for a person, in three kinds. Each row
names one task and the one next action that ends it:

1. ``stalled``. An open recovery record of SW-10a that still fits its run
   (``filters.open_recovery_sql``). The action is Resume
   (``agent_runs.resume_agent_run``), and Close the run is the second one.
2. ``dangling``. An open run of a closed task (``filters.task_closed_sql``).
   The action is Close the run, which is the release of EA-14a.
3. ``blocked``. One row for each blocked task that an open ``blocks`` link
   (``filters.open_block_sql``) holds, with the list of its parked blockers.
   A link counts when the blocked task is active, or the blocker's epic has
   a slice in progress (spec §12.7). The blocker is parked: a
   ``backlog`` status and nobody holds it by RA-1's holder rule
   (``analytics.holder_label_sql``). The action opens the first blocker.
4. ``no_lead`` (WS-MCP SW-44, ``agent_coordination.md`` §3.10.1). An app
   project with open work and no lead of its own. An app project is a direct
   child of an app root that ``APP_OWNER_ROOT_ORGS`` names for the caller's
   org. The row names a project, not a task. The action opens the project.
   Only a caller who may write a grant on the project
   (``authority.may_write_grant``) gets the row, because only that caller
   may set its lead. The open work is Load's open-work predicate, and the
   lead test is ``authority.no_lead_sql``.

5. ``digest`` (SW-62 items 1 to 3, ``agent_coordination.md`` SW-62). ONE
   row for the open digest of the org: "N runs have no live session". The
   sweep writes the digest when one pass finds a backlog
   (``agent_run_sweep.DIGEST_AFTER``). The row lists only the runs that still
   fit the digest (``filters.digest_entry_fits_sql``), on a task that the
   reader can see (D12, ``task_visibility_clause``) and that is not closed,
   and that the reader may END: ``person_may_end_sql`` or
   :data:`RELEASE_ADMIN_PERMISSION`, the rule of Release (item 6). With no
   such run, the reader gets no row. The runs whose task has open subtasks
   that the reader can see are grouped as ``epic_holds``. A run that the
   digest holds is never a ``stalled`` row too.

EOS-5 (task 5465, ``agent_coordination.md`` §3.3). While
``AGENT_BLOCKER_NUDGE_ORGS`` holds the org, the ``stalled`` kind also lists
each early quiet blocking run (``filters.quiet_blocking_clause``) with the
reason ``quiet_blocking``, derived on read. The row stays after the lease ends
or the connection is revoked, until a recovery record replaces it. Its one act
is Close the run,
because it has no recovery record and Resume refuses it. Each stalled row
then carries ``blocks_open``, the open tasks it blocks that the reader can
see, and the kind sorts by it, the most first, before the cap.

⚠️ **Each rule here is a rule that already exists, joined.** The scope is
``analytics.scope_clause``, the open-work predicate is Load's
``analytics.load_open_where`` (as the handoffs of RA-3 read it), and who may
act is ``agent_runs.person_may_end_sql``, the rule of Release. A second copy
of any of them would let this list and the board disagree.

⚠️ **§7 rule 1.** Each query carries ``task_visibility_clause``, the blocker's
too, and the caller's tenant session runs each one. Nothing here reads a
tenant or a person from the request (R5, R11): ``mine`` and ``yours`` read
the session's member.

⚠️ **It only reads.** It sends no bell and writes nothing, so a deploy brings
no storm of notifications (spec §12.7, "Rollout: prospective only"). The
three task kinds have no flag of their own. While ``agent_runs_enabled`` is
off, the two run kinds read nothing, as ``agent_summary.py`` does, because
their actions answer 404 then. ``no_lead`` reads nothing while
``APP_OWNER_ROOT_ORGS`` names no root for the caller's org (:func:`app_roots_of`).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from acb_auth import UserContext, agent_oauth, get_current_user
from acb_common import get_settings
from fastapi import Depends, Query
from gateway.routes.projects.agent_runs import (
    RELEASE_ADMIN_PERMISSION,
    lead_runs_param,
    person_may_end_sql,
)
from gateway.routes.projects.analytics import (
    holder_label_sql,
    load_open_where,
    load_params,
    scope_clause,
)
from gateway.routes.projects.authority import (
    may_write_grant,
    no_lead_sql,
    project_reach,
)
from gateway.routes.projects.core import (
    _tenant_session,
    actor,
    can_manage_settings,
    resolve_visibility,
    router,
    task_visibility_clause,
)
from gateway.routes.projects.filters import (
    AGENT_RUN_OPEN_STATUSES,
    DIGEST_REASON,
    QUIET_BLOCKING_REASON,
    agent_runs_enabled,
    blocked_open_from_sql,
    blocker_nudge_allowed,
    connection_gone_sql,
    digest_entry_fits_sql,
    in_open_digest_sql,
    open_block_sql,
    open_digest_from_sql,
    open_recovery_sql,
    quiet_blocking_clause,
    task_closed_sql,
)
from sqlalchemy import text

#: The five kinds, in the order the list prints them. SW-62: the one
#: ``digest`` row comes first, because it stands for the most runs.
KIND_DIGEST = "digest"
KIND_STALLED = "stalled"
KIND_DANGLING = "dangling"
KIND_BLOCKED = "blocked"
KIND_NO_LEAD = "no_lead"
KINDS: tuple[str, ...] = (KIND_DIGEST, KIND_STALLED, KIND_DANGLING, KIND_BLOCKED,
                          KIND_NO_LEAD)
#: The kinds whose row names a task. A ``no_lead`` row names a project.
TASK_KINDS: tuple[str, ...] = (KIND_STALLED, KIND_DANGLING, KIND_BLOCKED)

#: The actions. ``resume`` and ``close_run`` are member writes on the run.
#: ``open_blocker`` only opens a task.
ACTION_RESUME = "resume"
ACTION_CLOSE_RUN = "close_run"
ACTION_OPEN_BLOCKER = "open_blocker"
#: ``open_project`` only opens a project. The row offers no write (SW-44).
ACTION_OPEN_PROJECT = "open_project"

#: The one next action of each kind, then any second action.
#:
#: Resume asks the SAME agent client to continue, and the run keeps the task.
#: Close the run frees the task for anyone. A stalled run whose agent
#: connection is revoked or expired takes Close the run only
#: (:data:`STALLED_CONNECTION_GONE`): no session of that client can come back,
#: and the resume route refuses it.
ACTIONS: dict[str, tuple[str, ...]] = {
    KIND_STALLED: (ACTION_RESUME, ACTION_CLOSE_RUN),
    KIND_DANGLING: (ACTION_CLOSE_RUN,),
    KIND_BLOCKED: (ACTION_OPEN_BLOCKER,),
    KIND_NO_LEAD: (ACTION_OPEN_PROJECT,),
    # SW-62. The reader closes each listed run. The row lists only the runs
    # that the reader may end.
    KIND_DIGEST: (ACTION_CLOSE_RUN,),
}
#: The acts of a stalled run with a dead connection (spec §12.7).
STALLED_CONNECTION_GONE: tuple[str, ...] = (ACTION_CLOSE_RUN,)
#: EOS-5. The acts of an early quiet blocking run. It has no recovery record,
#: so ``resume_agent_run`` answers 409, and the row offers Close the run only.
QUIET_BLOCKING_ACTIONS: tuple[str, ...] = (ACTION_CLOSE_RUN,)

#: The status category of a parked blocker.
PARKED_CATEGORY = "backlog"

#: A blocked task is active in these categories. Its blocker raises a row.
ACTIVE_CATEGORIES: tuple[str, ...] = ("todo", "in_progress")
#: A slice of the blocker's epic has started in these categories.
STARTED_CATEGORIES: tuple[str, ...] = ("in_progress",)

#: The most rows that one kind reads, the oldest first. Its count stays
#: exact, and ``capped`` says when a kind holds more.
MAX_PER_KIND = 200
#: The largest page, and the page when the caller names none.
MAX_LIMIT = 200
DEFAULT_LIMIT = 100


def _name(email: str) -> str:
    """The directory name of a member, as ``filters.agent_state_sql`` reads it."""
    return (
        f"(SELECT u.display_name FROM app_user u"
        f" WHERE lower(u.email) = lower({email}) LIMIT 1)"
    )


_OPEN_LIST = ", ".join(f"'{s}'" for s in AGENT_RUN_OPEN_STATUSES)

#: The task columns of every kind, over the task alias ``t``, the status
#: alias ``s`` and the project alias ``tp``.
_TASK_COLUMNS = (
    "t.id AS task_id, t.task_number, t.title, t.project_id, t.parent_task_id,"
    " t.archived_at, tp.name AS project_name, s.category"
)


def _run_where(scope_sql: str, vis: Any) -> str:
    """The tasks of the two run kinds: in the scope, and visible to the reader.

    Not Load's open-work predicate: a dangling run is a run of a CLOSED or an
    archived task, and that predicate keeps only open ones.
    """
    return f"({scope_sql}) AND ({task_visibility_clause(vis, 't')})"


def blocks_open_sql(vis: Any) -> str:
    """EOS-5. The number of open tasks that the task ``t`` blocks and that
    the reader can see (§7 rule 1: a hidden task adds nothing to the count).
    The task status alias is ``s``. Binds ``:closed`` and the visibility
    binds."""
    return (
        f"(SELECT count(DISTINCT bt.id){blocked_open_from_sql('t', 's')}"
        f" AND ({task_visibility_clause(vis, 'bt')}))"
    )


def stalled_sql(scope_sql: str, vis: Any, *, blocks: bool = False) -> str:
    """The ``stalled`` kind: an open recovery record that still fits its run,
    on a task that is not closed. One row for each run. Binds ``:me`` and
    ``:cap``. With *blocks* (EOS-5) each row also carries ``blocks_open``."""
    extra = f"       {blocks_open_sql(vis)} AS blocks_open," if blocks else ""
    return (
        f"SELECT DISTINCT ON (r.id) {_TASK_COLUMNS},"
        f"       r.id AS run_id, r.status AS run_status, r.client_via,"
        f"       r.member_email AS owner, {_name('r.member_email')} AS owner_name,"
        f"       s2.reason AS reason, r.last_activity_at AS since,"
        f"{extra}"
        f"       {person_may_end_sql('r')} AS may_end,"
        f"       {connection_gone_sql('r')} AS connection_gone,"
        f"       (r.member_email = :me) AS yours"
        f"  FROM pm_agent_run_strands s2"
        f"  JOIN pm_agent_runs r ON r.id = s2.run_id"
        f"  JOIN pm_tasks t ON t.id = r.task_id"
        f"  JOIN pm_projects tp ON tp.id = t.project_id"
        f"  LEFT JOIN pm_task_statuses s ON s.id = t.status_id"
        f" WHERE {open_recovery_sql('s2', 'r')}"
        f"   AND r.task_id IS NOT NULL"
        f"   AND NOT {task_closed_sql('r')}"
        f"   AND {_run_where(scope_sql, vis)}"
        f" ORDER BY r.id, s2.recovered_at DESC NULLS LAST"
    )


def quiet_blocking_sql(scope_sql: str, vis: Any, *, skip_paused: bool) -> str:
    """EOS-5. The early quiet blocking runs, as stalled rows with the reason
    :data:`filters.QUIET_BLOCKING_REASON`. The rule is the one text of
    ``filters.quiet_blocking_clause``, which the sweep reads for its bell. It
    is derived on read and writes nothing.

    The list passes ``only_in_lease=False``. So a run stays listed after its
    lease ends or its connection is revoked, until the recovery record of the
    second miss takes over. The early bell of the sweep keeps the lease test.

    A blocked task counts only when the reader can see it, so a run whose
    blocked tasks are all hidden gives no row. A run with an open recovery
    record is a stalled row already, so it is left out here. Binds ``:me``,
    ``:closed`` and the visibility binds. Same columns as
    :func:`stalled_sql` with ``blocks``."""
    rule = quiet_blocking_clause(
        skip_paused=skip_paused, task_status="s",
        blocked_where=task_visibility_clause(vis, "bt"), only_in_lease=False,
    )
    return (
        f"SELECT {_TASK_COLUMNS},"
        f"       r.id AS run_id, r.status AS run_status, r.client_via,"
        f"       r.member_email AS owner, {_name('r.member_email')} AS owner_name,"
        f"       CAST('{QUIET_BLOCKING_REASON}' AS text) AS reason,"
        f"       r.last_activity_at AS since,"
        f"       {blocks_open_sql(vis)} AS blocks_open,"
        f"       {person_may_end_sql('r')} AS may_end,"
        f"       {connection_gone_sql('r')} AS connection_gone,"
        f"       (r.member_email = :me) AS yours"
        f"  FROM pm_agent_runs r"
        f"  JOIN pm_tasks t ON t.id = r.task_id"
        f"  JOIN pm_projects tp ON tp.id = t.project_id"
        f"  JOIN pm_task_statuses s ON s.id = t.status_id"
        f" WHERE {rule}"
        f"   AND r.task_id IS NOT NULL"
        f"   AND NOT EXISTS (SELECT 1 FROM pm_agent_run_strands s3"
        f"                    WHERE {open_recovery_sql('s3', 'r')})"
        # SW-62. A run that an open digest holds is a digest row already.
        f"   AND NOT {in_open_digest_sql('r')}"
        f"   AND {_run_where(scope_sql, vis)}"
    )


def epic_hold_sql(vis: Any) -> str:
    """SW-62. True in SQL when the task ``t`` has an open subtask that the
    reader can see: the run holds an epic (§3.10.11, cause 7). The open test
    is ``task_closed_sql``, as the claim warning of SW-63 reads it, and a
    hidden subtask never counts. Binds the visibility binds."""
    return (
        "EXISTS (SELECT 1 FROM (SELECT st.id AS task_id FROM pm_tasks st"
        f" WHERE st.parent_task_id = t.id AND ({task_visibility_clause(vis, 'st')})) sub"
        f" WHERE NOT {task_closed_sql('sub')})"
    )


def digest_sql(scope_sql: str, vis: Any) -> str:
    """SW-62. The runs of the open digest of the org that this reader gets:
    one row for each run, the oldest first. The route folds them into ONE
    row (:func:`digest_row`).

    A run is listed only when it still fits the digest
    (``filters.digest_entry_fits_sql``), its task is not closed, the task is
    in the scope and the reader can see it (D12), and the reader may end the
    run: an admin of Release (``:admin``) or ``person_may_end_sql``. Binds
    ``:me``, ``:lead_runs``, ``:admin``, ``:cap`` and the visibility
    binds."""
    return (
        f"SELECT d.id AS digest_id, d.nudged_at AS opened_at, d.recovered_at AS rolled_up_at,"
        f"       {_TASK_COLUMNS},"
        f"       r.id AS run_id, r.status AS run_status, r.client_via,"
        f"       r.member_email AS owner, {_name('r.member_email')} AS owner_name,"
        f"       e ->> 'reason' AS reason, r.last_activity_at AS since,"
        f"       {epic_hold_sql(vis)} AS epic_hold,"
        f"       (r.member_email = :me) AS yours,"
        f"       count(*) OVER () AS kind_total"
        f"  FROM {open_digest_from_sql('d', 'e')}"
        f"  JOIN pm_agent_runs r ON r.organization_id = d.organization_id"
        f"   AND {digest_entry_fits_sql('e', 'r')}"
        f"  JOIN pm_tasks t ON t.id = r.task_id"
        f"  JOIN pm_projects tp ON tp.id = t.project_id"
        f"  LEFT JOIN pm_task_statuses s ON s.id = t.status_id"
        f" WHERE d.reason = '{DIGEST_REASON}' AND d.cleared_at IS NULL"
        f"   AND r.task_id IS NOT NULL"
        f"   AND NOT {task_closed_sql('r')}"
        f"   AND {_run_where(scope_sql, vis)}"
        f"   AND (CAST(:admin AS boolean) OR {person_may_end_sql('r')})"
        f" ORDER BY r.last_activity_at ASC, r.id ASC LIMIT :cap"
    )


def digest_title(n: int) -> str:
    """The one line of a digest row. Server text, with no member text."""
    return "1 run has no live session" if n == 1 else f"{n} runs have no live session"


def _digest_run(hit: Any, clock: datetime) -> dict[str, Any]:
    """One run of a digest row."""
    via = getattr(hit, "client_via", None)
    return {
        "run_id": str(hit.run_id),
        "run_status": hit.run_status,
        "task_id": str(hit.task_id),
        "task_number": int(hit.task_number) if hit.task_number is not None else None,
        "title": hit.title,
        "project_id": str(hit.project_id),
        "project_name": hit.project_name,
        "parent_task_id": str(hit.parent_task_id) if hit.parent_task_id else None,
        "owner": hit.owner,
        "owner_name": hit.owner_name or hit.owner,
        "client_via": via,
        "client_name": agent_oauth.client_label(via) if via else None,
        "reason": hit.reason,
        "since": _iso(hit.since),
        "age_hours": _hours(clock, hit.since),
        "yours": bool(hit.yours),
    }


def digest_row(hits: list[Any], clock: datetime) -> dict[str, Any] | None:
    """SW-62. ONE row for the listed runs of the digest, or None when the
    reader gets no run. It holds every key of a task row, so a reader of one
    shape reads it. The task keys are null. ``runs`` lists the runs that hold
    a task with no open subtask, and ``epic_holds`` lists the runs that hold
    an epic. ``run_count`` counts both. ``can_act`` is true, because each
    listed run is one that the reader may end."""
    if not hits:
        return None
    runs = [_digest_run(h, clock) for h in hits if not h.epic_hold]
    epics = [_digest_run(h, clock) for h in hits if h.epic_hold]
    first = hits[0]
    return {
        "kind": KIND_DIGEST,
        "task_id": None,
        "task_number": None,
        "title": digest_title(len(hits)),
        "project_id": None,
        "project_name": None,
        "parent_task_id": None,
        "category": None,
        "archived": False,
        "owner": None,
        "owner_name": None,
        "since": _iso(first.opened_at),
        "age_hours": _hours(clock, first.opened_at),
        "run_id": None,
        "run_status": None,
        "client_via": None,
        "client_name": None,
        "reason": DIGEST_REASON,
        "blocker_id": None,
        "blocker_number": None,
        "blocker_title": None,
        "digest_id": str(first.digest_id),
        "rolled_up": first.rolled_up_at is not None,
        "run_count": len(hits),
        "runs": runs,
        "epic_holds": epics,
        "action": ACTION_CLOSE_RUN,
        "actions": list(ACTIONS[KIND_DIGEST]),
        "can_act": True,
        "connection_gone": False,
        "can_resume": False,
        "yours": any(h.yours for h in hits),
    }


def dangling_sql(scope_sql: str, vis: Any) -> str:
    """The ``dangling`` kind: an open run of a task that is archived, done or
    cancelled. ``reason`` says which, ``archived`` first, as the sweep's
    close reads it. Binds ``:me``."""
    return (
        f"SELECT {_TASK_COLUMNS},"
        f"       r.id AS run_id, r.status AS run_status, r.client_via,"
        f"       r.member_email AS owner, {_name('r.member_email')} AS owner_name,"
        f"       CASE WHEN t.archived_at IS NOT NULL THEN 'archived'"
        f"            ELSE s.category END AS reason,"
        f"       r.last_activity_at AS since,"
        f"       {person_may_end_sql('r')} AS may_end,"
        f"       {connection_gone_sql('r')} AS connection_gone,"
        f"       (r.member_email = :me) AS yours"
        f"  FROM pm_agent_runs r"
        f"  JOIN pm_tasks t ON t.id = r.task_id"
        f"  JOIN pm_projects tp ON tp.id = t.project_id"
        f"  LEFT JOIN pm_task_statuses s ON s.id = t.status_id"
        f" WHERE r.status IN ({_OPEN_LIST})"
        f"   AND r.task_id IS NOT NULL"
        f"   AND {task_closed_sql('r')}"
        f"   AND {_run_where(scope_sql, vis)}"
    )


def blocked_sql(open_where: str, blocking_where: str) -> str:
    """The ``blocked`` kind: one row for each blocked task that has a parked
    blocker which matters (spec §12.7, tasks 2545 and 2817).

    A link counts when the blocked task is active (``todo`` or
    ``in_progress``), or when the blocker's epic has a started slice: another
    child of the blocker's parent, in ``in_progress``. A plan whose tasks all
    wait in the Backlog, or whose slices are done, raises no row. The row
    names the blocked task, and ``blockers`` lists every counted parked
    blocker, the oldest link first. ``blocker_count`` is its length.

    ``open_where`` is Load's open-work predicate over the scope, for the
    blocked task ``t``. ``blocking_where`` is the same predicate over every
    task the reader can see. The blocker test runs in a subquery whose own
    ``pm_tasks t`` and ``pm_task_statuses s`` hide the outer ones, so RA-1's
    ``holder_label_sql`` and ``load_open_where`` read the blocker with no
    copy. A NULL holder label is nobody: no assignee and no open run that
    keeps the task. Binds ``:closed``, ``:parked`` and ``:me``.
    """
    active = ", ".join(f"'{c}'" for c in ACTIVE_CATEGORIES)
    started = ", ".join(f"'{c}'" for c in STARTED_CATEGORIES)
    return (
        f"SELECT t.id AS task_id, t.task_number, t.title, t.project_id,"
        f"       t.parent_task_id, t.archived_at, tp.name AS project_name,"
        f"       s.category,"
        f"       min(l.created_at) AS since,"
        f"       ow.owner, {_name('ow.owner')} AS owner_name,"
        f"       count(DISTINCT b.id) AS blocker_count,"
        f"       jsonb_agg(jsonb_build_object("
        f"         'id', CAST(b.id AS text), 'number', b.task_number,"
        f"         'title', b.title) ORDER BY l.created_at ASC, b.id ASC) AS blockers,"
        f"       bool_or(EXISTS (SELECT 1 FROM pm_task_assignees y"
        f"                WHERE y.task_id = t.id AND lower(y.assignee) = :me))"
        f"         AS yours"
        f"  FROM pm_task_links l"
        f"  JOIN pm_tasks t ON t.id = l.target_task_id"
        f"  JOIN pm_task_statuses s ON s.id = t.status_id"
        f"  JOIN pm_projects tp ON tp.id = t.project_id"
        f"  JOIN pm_tasks b ON b.id = l.source_task_id"
        f"  JOIN pm_task_statuses bs ON bs.id = b.status_id"
        # The owner of a blocked row is the EARLIEST assignee of the blocked
        # task (`assigned_at`), with the address as the tie-break. A blank
        # assignee is no assignee, as RA-1's holder rule reads it.
        f"  LEFT JOIN LATERAL (SELECT x.assignee AS owner FROM pm_task_assignees x"
        f"     WHERE x.task_id = t.id AND btrim(coalesce(x.assignee, '')) <> ''"
        f"     ORDER BY x.assigned_at ASC, x.assignee ASC LIMIT 1) ow ON TRUE"
        f" WHERE {open_block_sql('l', 'bs')}"
        f"   AND bs.category = :parked"
        f"   AND ({open_where})"
        f"   AND (s.category IN ({active})"
        f"        OR EXISTS (SELECT 1 FROM pm_tasks sib"
        f"                     JOIN pm_task_statuses ss ON ss.id = sib.status_id"
        f"                    WHERE sib.parent_task_id = b.parent_task_id"
        f"                      AND sib.id <> b.id AND sib.archived_at IS NULL"
        f"                      AND ss.category IN ({started})))"
        f"   AND EXISTS (SELECT 1 FROM pm_tasks t"
        f"                 JOIN pm_task_statuses s ON s.id = t.status_id"
        f"                WHERE t.id = b.id AND ({blocking_where})"
        f"                  AND ({holder_label_sql()}) IS NULL)"
        f" GROUP BY t.id, t.task_number, t.title, t.project_id, t.parent_task_id,"
        f"          t.archived_at, tp.name, s.category, ow.owner"
    )


def app_roots_of(organization_id: str | None) -> tuple[str, ...]:
    """The app roots that ``APP_OWNER_ROOT_ORGS`` names for one org (SW-44).

    THE one reader of the flag. The value holds ``org_id=root_project_id``
    pairs with a comma between pairs. A pair with no ``=``, or a root that is
    not a UUID, names nothing. No ``*`` exists, because a root is a project of
    one org. The org comes from the session, never from request input (R5).
    It reads ``get_settings()`` on each call, so a flag reload applies a
    change with no restart. Empty, the default, gives no root, and then the
    ``no_lead`` kind reads nothing.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return ()
    raw = str(getattr(get_settings(), "app_owner_root_orgs", "") or "")
    roots: list[str] = []
    for pair in raw.split(","):
        key, sep, root = pair.partition("=")
        if not sep or key.strip().lower() != org:
            continue
        try:
            value = str(uuid.UUID(root.strip()))
        except ValueError:
            continue
        if value not in roots:
            roots.append(value)
    return tuple(roots)


def no_lead_kind_sql(scope_sql: str, vis: Any) -> str:
    """The ``no_lead`` kind: each app project that the reader can see, with no
    lead of its own and open work below it (SW-44).

    An app project is a direct child of a root in ``:app_roots``, and it is
    not archived. ``scope_sql`` is :func:`analytics.scope_clause`'s answer,
    over a task alias ``t``. The derived table gives it the project as
    ``t.project_id``, so a project scope keeps the app projects inside it
    with no copy of the subtree walk. ``open_tasks`` counts the open tasks of
    the project and of each project below it, by Load's open-work predicate.
    Who may set the lead is NOT here. The route asks
    :func:`authority.may_write_grant` for each row.

    Binds ``:app_roots``, ``:closed``, ``:reportable_states`` and the
    visibility binds.
    """
    open_where = load_open_where("TRUE", vis)
    return (
        f"SELECT k.* FROM ("
        f"SELECT p.id AS project_id, p.name AS project_name,"
        f"       p.parent_project_id, p.created_at AS since,"
        f"       (SELECT count(*) FROM pm_tasks t"
        f"          JOIN pm_task_statuses s ON s.id = t.status_id"
        f"         WHERE t.project_id IN ("
        f"           WITH RECURSIVE sub AS ("
        f"             SELECT p.id AS id"
        f"             UNION"
        f"             SELECT c.id FROM pm_projects c JOIN sub ON c.parent_project_id = sub.id"
        f"           ) SELECT id FROM sub)"
        f"           AND ({open_where})) AS open_tasks"
        f"  FROM pm_projects p"
        f" WHERE p.parent_project_id = ANY(CAST(:app_roots AS uuid[]))"
        f"   AND p.archived_at IS NULL"
        f"   AND {no_lead_sql('p')}"
        f"   AND {vis.project_clause('p.id')}"
        f"   AND EXISTS (SELECT 1 FROM (SELECT p.id AS project_id) t WHERE {scope_sql})"
        f") k WHERE k.open_tasks > 0"
        f" ORDER BY k.project_name ASC, k.project_id ASC"
    )


def _capped(inner: str, *, by_blocks: bool = False) -> str:
    """At most :data:`MAX_PER_KIND` rows of a kind, the oldest first, each
    with the exact count of the kind. Binds ``:cap``.

    EOS-5: with *by_blocks* the rows sort by ``blocks_open``, the most first,
    then the oldest first. The sort comes before the cap, so a run that
    blocks the most work is never cut."""
    order = "k.blocks_open DESC, " if by_blocks else ""
    return (
        f"SELECT k.*, count(*) OVER () AS kind_total FROM ({inner}) k"
        f" ORDER BY {order}k.since ASC, k.task_id ASC LIMIT :cap"
    )


def stalled_kind_sql(scope_sql: str, vis: Any, *, blocks: bool, skip_paused: bool) -> str:
    """The whole ``stalled`` kind, capped. Flag off, it is the read of the
    recovery records as before. Flag on (EOS-5), it adds the early quiet
    blocking runs and sorts by the open tasks that each row blocks."""
    if not blocks:
        return _capped(stalled_sql(scope_sql, vis))
    inner = (f"({stalled_sql(scope_sql, vis, blocks=True)})"
             f" UNION ALL ({quiet_blocking_sql(scope_sql, vis, skip_paused=skip_paused)})")
    return _capped(inner, by_blocks=True)


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def _hours(clock: datetime, at: datetime | None) -> float | None:
    return None if at is None else round((clock - at).total_seconds() / 3600.0, 2)


def _blockers(value: Any) -> list[dict[str, Any]] | None:
    """The blockers list of a blocked row. The driver may give JSON text."""
    if value is None:
        return None
    if isinstance(value, str):
        value = json.loads(value)
    return [
        {"id": str(v["id"]), "number": v.get("number"), "title": v.get("title")}
        for v in value
    ]


def _row(kind: str, hit: Any, clock: datetime, admin: bool) -> dict[str, Any]:
    """The wire shape of one row. A field that does not apply is null."""
    run_id = getattr(hit, "run_id", None)
    via = getattr(hit, "client_via", None)
    gone = bool(getattr(hit, "connection_gone", False))
    quiet = kind == KIND_STALLED and getattr(hit, "reason", None) == QUIET_BLOCKING_REASON
    actions = ACTIONS[kind]
    if kind == KIND_STALLED and gone:
        actions = STALLED_CONNECTION_GONE
    elif quiet:
        actions = QUIET_BLOCKING_ACTIONS
    can_act = True if kind == KIND_BLOCKED else bool(admin or hit.may_end)
    owner = getattr(hit, "owner", None)
    blockers = _blockers(getattr(hit, "blockers", None))
    first = blockers[0] if blockers else None
    return {
        "kind": kind,
        "task_id": str(hit.task_id),
        "task_number": int(hit.task_number) if hit.task_number is not None else None,
        "title": hit.title,
        "project_id": str(hit.project_id),
        "project_name": hit.project_name,
        "parent_task_id": str(hit.parent_task_id) if hit.parent_task_id else None,
        "category": hit.category,
        "archived": hit.archived_at is not None,
        "owner": owner,
        "owner_name": getattr(hit, "owner_name", None) or owner,
        "since": _iso(hit.since),
        "age_hours": _hours(clock, hit.since),
        "run_id": str(run_id) if run_id else None,
        "run_status": getattr(hit, "run_status", None),
        "client_via": via,
        "client_name": agent_oauth.client_label(via) if via else None,
        "reason": getattr(hit, "reason", None),
        "blocker_id": first["id"] if first else None,
        "blocker_number": first["number"] if first else None,
        "blocker_title": first["title"] if first else None,
        # Every counted parked blocker of the blocked task, and their number.
        # `blocker_*` above name the first one. Null on a run row.
        "blocker_count": (
            int(hit.blocker_count) if getattr(hit, "blocker_count", None) is not None
            else None
        ),
        "blockers": blockers,
        "action": actions[0],
        "actions": list(actions),
        # The rule of Release. A blocked row only opens a task, so any reader
        # who sees the row may take its action.
        "can_act": can_act,
        # True when the run's agent connection is revoked or expired. Then
        # no session of that client can come back, and Resume is refused.
        "connection_gone": gone,
        "can_resume": kind == KIND_STALLED and can_act and not gone and not quiet,
        "yours": bool(hit.yours),
    }


def _project_row(hit: Any, clock: datetime) -> dict[str, Any]:
    """The wire shape of a ``no_lead`` row. It holds every key of a task row,
    so a reader of one shape reads both. The task keys are null. ``title`` is
    the project name, and ``open_tasks`` is the count of its open work.

    ``yours`` is false. The row asks for a decision about the project, and it
    is no member's own work, so ``mine`` never lists it. ``can_act`` is true:
    the route lists the row only for a caller who may write a grant on it.
    """
    return {
        "kind": KIND_NO_LEAD,
        "task_id": None,
        "task_number": None,
        "title": hit.project_name,
        "project_id": str(hit.project_id),
        "project_name": hit.project_name,
        "parent_task_id": None,
        "category": None,
        "archived": False,
        "owner": None,
        "owner_name": None,
        "since": _iso(hit.since),
        "age_hours": _hours(clock, hit.since),
        "run_id": None,
        "run_status": None,
        "client_via": None,
        "client_name": None,
        "reason": None,
        "blocker_id": None,
        "blocker_number": None,
        "blocker_title": None,
        "open_tasks": int(hit.open_tasks),
        "action": ACTION_OPEN_PROJECT,
        "actions": list(ACTIONS[KIND_NO_LEAD]),
        "can_act": True,
        "connection_gone": False,
        "can_resume": False,
        "yours": False,
    }


async def _no_lead_hits(
    db: Any, user: UserContext, vis: Any, scope_sql: str, params: dict[str, Any],
) -> list[Any]:
    """The ``no_lead`` rows that this caller may act on (SW-44).

    No root for the caller's org reads nothing. Each candidate then passes
    :func:`authority.may_write_grant`, the one rule of who may set a lead, so
    a member who may not set the lead gets no row. The reach is read once.
    """
    roots = app_roots_of(vis.organization_id)
    if not roots:
        return []
    hits = (await db.execute(
        text(no_lead_kind_sql(scope_sql, vis)), {**params, "app_roots": list(roots)},
    )).fetchall()
    if not hits:
        return []
    reach = None if can_manage_settings(user) else await project_reach(db, user)
    return [h for h in hits
            if await may_write_grant(db, user, {"id": str(h.project_id)}, reach=reach)]


@router.get("/needs-attention")
async def needs_attention(
    project_id: str | None = None,
    mine: bool = False,
    offset: int = Query(0, ge=0),
    limit: int = Query(DEFAULT_LIMIT, ge=0, le=MAX_LIMIT),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The stalled, dangling and blocked work of one project and its
    subprojects, or of every task the reader can see when ``project_id`` is
    absent (spec §12.7). Then the app projects with no lead (SW-44).

    A project the reader cannot see answers 404. ``mine`` keeps the rows the
    caller owns. SW-62: the one ``digest`` row comes first, and it counts
    as one. The rows come stalled, dangling, blocked, and the oldest
    first inside each kind. ``no_lead`` comes last, in name order.
    ``counts`` and ``total`` are exact. ``listed``
    is the count of rows the page reads from, which is smaller than
    ``total`` only when a kind is ``capped``.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        scope_sql = await scope_clause(db, vis, project_id, True)
        params: dict[str, Any] = {
            **load_params(vis, project_id),
            "me": actor(user).strip().lower(),
            # SW-48: the lead arm of the rule of Release, as the route binds it.
            "lead_runs": lead_runs_param(user),
            "parked": PARKED_CATEGORY,
            "cap": MAX_PER_KIND,
        }
        # One clock for every age, the database's, as the run states read it.
        clock = (await db.execute(text("SELECT now()"))).scalar()
        found: dict[str, list[Any]] = {kind: [] for kind in TASK_KINDS}
        # EOS-5. Off, the stalled kind and the wire are as before.
        blocks = agent_runs_enabled() and blocker_nudge_allowed(vis.organization_id)
        admin = user.has_permission(RELEASE_ADMIN_PERMISSION)
        digest_hits: list[Any] = []
        if agent_runs_enabled():
            # SW-62. The runs of the open digest that this reader may end.
            digest_hits = list((await db.execute(text(digest_sql(scope_sql, vis)), {
                **params, "admin": admin,
            })).fetchall())
            found[KIND_STALLED] = list((await db.execute(text(stalled_kind_sql(
                scope_sql, vis, blocks=blocks,
                skip_paused=agent_oauth.limit_alerts_allowed(vis.organization_id),
            )), params)).fetchall())
            found[KIND_DANGLING] = list((await db.execute(
                text(_capped(dangling_sql(scope_sql, vis))), params)).fetchall())
        open_where = load_open_where(scope_sql, vis)
        blocking_where = load_open_where("TRUE", vis)
        found[KIND_BLOCKED] = list((await db.execute(
            text(_capped(blocked_sql(open_where, blocking_where))), params)).fetchall())
        # SW-44. A `no_lead` row is never `yours`, so `mine` reads none.
        no_lead = [] if mine else await _no_lead_hits(db, user, vis, scope_sql, params)

    counts: dict[str, int] = {}
    capped = False
    rows: list[dict[str, Any]] = []
    # SW-62. ONE digest row first. With `mine` it keeps the caller's runs.
    # The key `digest` of `counts` exists only when the row does, so with no
    # open digest (the sweep is dark) the wire is as before.
    if digest_hits:
        capped = int(digest_hits[0].kind_total) > len(digest_hits)
    digest = digest_row([h for h in digest_hits if h.yours] if mine else digest_hits, clock)
    if digest is not None:
        counts[KIND_DIGEST] = 1
        if blocks:
            digest["blocks_open"] = None
        rows.append(digest)
    for kind in TASK_KINDS:
        hits = [h for h in found[kind] if h.yours] if mine else found[kind]
        # `kind_total` counts the whole kind. With `mine` the page counts
        # only the caller's rows of the capped read, so `capped` then says
        # that the count may be short.
        total = int(found[kind][0].kind_total) if found[kind] else 0
        counts[kind] = len(hits) if mine else total
        capped = capped or total > len(found[kind])
        for hit in hits:
            row = _row(kind, hit, clock, admin)
            if blocks:
                # EOS-5. The open tasks that the row's task blocks and that
                # the reader can see. Only on a stalled row. The key exists
                # only while the flag holds the org.
                n = getattr(hit, "blocks_open", None)
                row["blocks_open"] = int(n) if n is not None else None
            rows.append(row)
    # The authority filter runs after the read, so the count is exact here,
    # and the list keeps at most MAX_PER_KIND rows, as the other kinds do.
    counts[KIND_NO_LEAD] = len(no_lead)
    capped = capped or len(no_lead) > MAX_PER_KIND
    for hit in no_lead[:MAX_PER_KIND]:
        row = _project_row(hit, clock)
        if blocks:
            row["blocks_open"] = None
        rows.append(row)
    page = rows[offset:offset + limit]
    return {
        "rows": page,
        "counts": counts,
        "total": sum(counts.values()),
        "listed": len(rows),
        "offset": offset,
        "limit": limit,
        "capped": capped,
    }


__all__ = [
    "ACTIONS",
    "KINDS",
    "MAX_PER_KIND",
    "PARKED_CATEGORY",
    "QUIET_BLOCKING_ACTIONS",
    "STALLED_CONNECTION_GONE",
    "TASK_KINDS",
    "app_roots_of",
    "blocked_sql",
    "dangling_sql",
    "digest_row",
    "digest_sql",
    "digest_title",
    "epic_hold_sql",
    "needs_attention",
    "no_lead_kind_sql",
    "quiet_blocking_sql",
    "stalled_kind_sql",
    "stalled_sql",
]
