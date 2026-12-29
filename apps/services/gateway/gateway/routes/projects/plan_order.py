"""Projects · the order of the member's own tasks, by the plan engine (SW-68a).

Spec: ``project-docs/specs/agent_coordination.md`` SW-68 and
``project-docs/specs/project_planning.md`` §3.4 (readers: ``my_work``).

    GET /projects/plan/order?task_ids=<id>,<id>,…

The member's task list (``my_work`` on the MCP edge, ``assigned-to-me`` in the
chat) is a flat list. A task that sits under an epic belongs to a plan. This
module ranks those tasks by the one engine, ``acb_common.planning``, through
``plan_analysis.compute_plan``. It holds no graph maths of its own (D195 Q8).
It writes nothing and keeps no cache.

**The rule.** The tasks that sit under an epic fill the slots that they held in
the input, in plan order: a ready slice before a blocked one, then the least
slack, then the best priority rank, then the least id. That is the order of the
engine's ``next_slice``. A task outside any epic keeps its slot. A slice that
the plan names as blocked goes after every other task, so it is never the top
row. The order of a member with no epic is unchanged.

**Visibility.** The engine runs over the slices that the caller can see. A
hidden slice leaves the plan, and so does each link that touches it. An open
blocker that the caller cannot see holds its task and is COUNTED in
``blocked_by_hidden``. That holds for a blocker of the slice, of a task above
it, or of the epic. It is counted once, and it is never named.

**The cap.** At most :data:`MAX_TASKS` tasks and :data:`MAX_EPICS` epics for
each read. An epic over that cap, a tree over the engine's task limit, an epic
that the caller cannot open, and an epic with a dependency cycle keep the
input order for their tasks.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from acb_auth import UserContext, get_current_user
from acb_auth.agent_oauth import plan_order_allowed
from acb_common.db import statement_ms
from acb_common.planning import CLOSED_CATEGORIES
from fastapi import Depends, HTTPException, Query
from gateway.routes.projects.core import (
    MAX_DEPTH,
    _tenant_session,
    load_visible_task,
    resolve_visibility,
    router,
    task_visibility_clause,
)
from gateway.routes.projects.filters import unheld_clause
from gateway.routes.projects.plan_analysis import _rank, compute_plan
from sqlalchemy import text

#: The most tasks one read orders (the page of ``my_work``).
MAX_TASKS = 100
#: The most epics one read plans. The rest keep the input order.
MAX_EPICS = 10

_NO_RANK = 99

#: Each task in the input with its path to the root, nearest first. ``visible``
#: limits the leaves to tasks the caller can read.
_WALK_SQL = """
WITH RECURSIVE up AS (
    SELECT t.id AS leaf, t.id AS cur, t.parent_task_id AS par, 1 AS depth
      FROM pm_tasks t
     WHERE t.id = ANY(CAST(:ids AS uuid[])) AND ({visible})
    UNION ALL
    SELECT up.leaf, p.id, p.parent_task_id, up.depth + 1
      FROM up JOIN pm_tasks p ON p.id = up.par
     WHERE up.depth < :max_depth
)
SELECT up.leaf, up.cur, up.par, up.depth,
       (coalesce(ty.is_epic, false)
        OR (coalesce(ty.is_system, false) AND ty.name = 'Epic')) AS is_epic
  FROM up
  JOIN pm_tasks p ON p.id = up.cur
  LEFT JOIN pm_task_types ty ON ty.id = p.type_id
"""

_RANK_SQL = """
SELECT t.id, t.importance, t.leveraged, t.due_at
  FROM pm_tasks t WHERE t.id = ANY(CAST(:ids AS uuid[]))
"""

#: The ``blocks`` links that point at a task or at one of its ancestors.
_BLOCKERS_SQL = """
SELECT l.source_task_id AS src, l.target_task_id AS dst, s.category,
       ({visible}) AS vis,
       CASE WHEN ({visible}) THEN t.task_number END AS number,
       CASE WHEN ({visible}) THEN t.title END AS title
  FROM pm_task_links l
  JOIN pm_tasks t ON t.id = l.source_task_id
  JOIN pm_task_statuses s ON s.id = t.status_id
 WHERE l.link_type = 'blocks'
   AND l.target_task_id = ANY(CAST(:ids AS uuid[]))
"""


@dataclass(frozen=True)
class TaskPlan:
    """What the plan says about one task. ``rank`` is for sorting only."""

    epic_id: str
    blocked: bool
    slack_mins: int | None
    blocked_by: tuple[str, ...]
    blocked_by_hidden: int
    rank: int | None = None

    def key(self, task_id: str) -> tuple[Any, ...]:
        # A slice with no computed slack (an epic with under two linked
        # slices) ranks AFTER the slices with a known slack.
        return (self.blocked, self.slack_mins is None, self.slack_mins or 0,
                self.rank or _NO_RANK, task_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "epic_id": self.epic_id,
            "ready": not self.blocked,
            "slack_mins": self.slack_mins,
            "blocked_by": list(self.blocked_by),
            "blocked_by_hidden": self.blocked_by_hidden,
        }


def reorder(ids: Sequence[str], plans: Mapping[str, TaskPlan]) -> list[str]:
    """*ids* in the order of the plan. The pure half of the rule above."""
    planned = sorted((i for i in ids if i in plans), key=lambda i: plans[i].key(i))
    fill = iter(planned)
    seated = [next(fill) if i in plans else i for i in ids]
    return ([i for i in seated if not (i in plans and plans[i].blocked)]
            + [i for i in seated if i in plans and plans[i].blocked])


async def plan_tasks(db: Any, vis: Any, task_ids: Sequence[str],
                     labels: dict[str, dict[str, Any]] | None = None,
                     results: dict[str, dict] | None = None) -> dict[str, TaskPlan]:
    """The plan of each task in *task_ids* that sits under an epic, by id.

    A task that is not in the answer has no plan: no epic above it, a parent
    task, a task the caller cannot read, or an epic that is over the cap.
    """
    ids = list(dict.fromkeys(task_ids))[:MAX_TASKS]
    labels = labels if labels is not None else {}
    results = results if results is not None else {}
    if not ids:
        return {}
    walk = (await db.execute(
        text(_WALK_SQL.format(visible=task_visibility_clause(vis))),
        {"ids": ids, "max_depth": MAX_DEPTH, **vis.params},
    )).fetchall()
    chain: dict[str, list[str]] = {}
    root_of: dict[str, tuple[str, bool]] = {}
    for r in sorted(walk, key=lambda r: r.depth):
        chain.setdefault(str(r.leaf), []).append(str(r.cur))
        if r.par is None:
            root_of[str(r.leaf)] = (str(r.cur), bool(r.is_epic))
    by_epic: dict[str, list[str]] = {}
    for leaf in ids:
        root = root_of.get(leaf)
        if root is not None and root[1] and root[0] != leaf:
            by_epic.setdefault(root[0], []).append(leaf)

    rank_rows = (await db.execute(text(_RANK_SQL), {"ids": ids})).fetchall()
    ranks = {str(r.id): _rank(r) for r in rank_rows}

    plans: dict[str, TaskPlan] = {}
    for epic in list(by_epic)[:MAX_EPICS]:
        try:
            if epic not in results:
                await load_visible_task(db, vis, epic)
                results[epic] = await compute_plan(db, vis, epic)
            result = results[epic]
        except HTTPException:
            continue
        if result.get("cycle"):
            continue
        slices = {s for wave in result["waves"] for s in wave} | set(result["held"])
        ready = set(result["ready"])
        for leaf in by_epic[epic]:
            if leaf not in slices:
                continue
            plans[leaf] = TaskPlan(
                epic_id=epic, blocked=leaf not in ready,
                slack_mins=result["slack"].get(leaf), blocked_by=(),
                blocked_by_hidden=0, rank=ranks.get(leaf))
    if plans:
        plans = await _with_blockers(db, vis, plans, chain, labels)
    return plans


async def _with_blockers(db: Any, vis: Any, plans: dict[str, TaskPlan],
                         chain: Mapping[str, list[str]],
                         labels: dict[str, dict[str, Any]]) -> dict[str, TaskPlan]:
    """Add what blocks each task. A visible open blocker is named by id, and
    only for a task that the engine holds back. An open blocker that the caller
    cannot see is counted once, and it also marks the task as blocked. That
    covers a blocker of the slice and of any task above it up to the epic."""
    targets = sorted({a for leaf in plans for a in chain[leaf]})
    rows = (await db.execute(
        text(_BLOCKERS_SQL.format(visible=task_visibility_clause(vis))),
        {"ids": targets, **vis.params},
    )).fetchall()
    out: dict[str, TaskPlan] = {}
    for leaf, plan in plans.items():
        mine = set(chain[leaf])
        named: set[str] = set()
        hidden_ids: set[str] = set()
        for r in rows:
            src, dst = str(r.src), str(r.dst)
            if dst not in mine or src in mine or r.category in CLOSED_CATEGORIES:
                continue
            if r.vis:
                named.add(src)
                labels[src] = {"number": r.number, "title": r.title}
            else:
                # A hidden open blocker of the slice, of a mid task above it
                # or of the epic holds the slice. It is counted ONCE, however
                # many of these tasks it blocks, and it is never named.
                hidden_ids.add(src)
        hidden = len(hidden_ids)
        out[leaf] = TaskPlan(
            epic_id=plan.epic_id, blocked=plan.blocked or hidden > 0,
            slack_mins=plan.slack_mins,
            blocked_by=tuple(sorted(named)) if plan.blocked else (),
            blocked_by_hidden=hidden, rank=plan.rank)
    return out


async def order_for(db: Any, user: UserContext, task_ids: Sequence[str]) -> tuple[
        list[str], dict[str, TaskPlan], dict[str, dict[str, Any]]]:
    """``(ids in plan order, plan by id, labels of the visible blockers)``."""
    vis = await resolve_visibility(db, user)
    labels: dict[str, dict[str, Any]] = {}
    plans = await plan_tasks(db, vis, task_ids, labels)
    return reorder(list(dict.fromkeys(task_ids)), plans), plans, labels


_log = logging.getLogger(__name__)

#: EOS-7. The time that the whole skip read may take, in milliseconds.
SKIP_READ_MS = 2000

#: The ready slices of an epic that a claim may have skipped: the ones that no
#: run holds (``filters.unheld_clause``, the rule of the claim itself) and that
#: no other member holds. ``:me`` is the claimer, in lower case.
_SKIP_CANDIDATES_SQL = """
SELECT t.id, t.task_number
  FROM pm_tasks t
 WHERE t.id = ANY(CAST(:ids AS uuid[]))
   AND {unheld}
   AND NOT EXISTS (SELECT 1 FROM pm_task_assignees a
                    WHERE a.task_id = t.id AND lower(a.assignee) <> :me)
"""

_SET_TIMEOUT_SQL = "SELECT set_config('statement_timeout', :ms, true)"


class _Budget:
    """A session view that holds every read under ONE deadline. Before each
    statement it sets ``statement_timeout`` to the time that is left
    (``statement_ms``: never so short that the connection is lost)."""

    def __init__(self, db: Any, ms: int) -> None:
        self._db = db
        self._end = time.monotonic() + ms / 1000

    async def execute(self, statement: Any, params: Any = None) -> Any:
        left = self._end - time.monotonic()
        if left <= 0:
            raise TimeoutError("the skip read is out of time")
        await self._db.execute(text(_SET_TIMEOUT_SQL), {"ms": statement_ms(left)})
        return await self._db.execute(statement, params)


async def skipped_slice(db: Any, vis: Any, task_id: str, me: str) -> dict[str, Any] | None:
    """EOS-7. The higher ready slice of the same epic that a claim of *task_id*
    skips, as ``{"task_id", "number"}``, or ``None``. The caller has checked
    the flag. A warning only (``agent_coordination.md`` §3.10 rule 3): any
    failure or timeout gives ``None`` and the claim goes on. The read runs in
    a savepoint, so a failure leaves the claim's transaction alive. Each
    candidate goes through :func:`plan_tasks`, so a hidden blocker holds it as
    it does in ``my_work``. The title of the slice never leaves.
    """
    begin_nested = getattr(db, "begin_nested", None)
    if begin_nested is None:  # pragma: no cover — only the fakes lack it
        return None
    prior = None
    try:
        prior = (await db.execute(
            text("SELECT current_setting('statement_timeout')"))).scalar()
        async with begin_nested():
            timed = _Budget(db, SKIP_READ_MS)
            results: dict[str, dict] = {}
            mine = (await plan_tasks(timed, vis, [task_id], results=results)).get(task_id)
            if mine is None:
                return None
            ready = [i for i in results[mine.epic_id]["ready"] if i != task_id]
            if not ready:
                return None
            numbers = {str(r.id): r.task_number for r in (await timed.execute(
                text(_SKIP_CANDIDATES_SQL.format(unheld=unheld_clause())),
                {"ids": ready, "me": me},
            )).fetchall()}
            # `plan_tasks` takes MAX_TASKS ids at a time, so read them all.
            found = sorted(numbers)
            plans: dict[str, TaskPlan] = {}
            for at in range(0, len(found), MAX_TASKS):
                plans.update(await plan_tasks(
                    timed, vis, found[at:at + MAX_TASKS], results=results))
            higher = sorted(
                (p.key(i), i) for i, p in plans.items()
                if not p.blocked and p.key(i) < mine.key(task_id))
            if not higher:
                return None
            best = higher[0][1]
            return {"task_id": best, "number": numbers[best]}
    except Exception:  # a warning never refuses a claim
        _log.warning("the skip read of a claim failed", exc_info=True)
        return None
    finally:
        # The local setting outlives a released savepoint, so put it back.
        if prior is not None:
            try:
                await db.execute(text(_SET_TIMEOUT_SQL), {"ms": str(prior)})
            except Exception:
                _log.warning("the statement_timeout reset failed", exc_info=True)


@router.get("/plan/order")
async def plan_order(
    task_ids: str = Query(..., description="Task ids, comma-separated, in the order to rank."),
    user: UserContext = Depends(get_current_user),
) -> dict:
    """The ids in plan order, and the plan of each task that sits under an epic."""
    ids: list[str] = []
    for part in task_ids.split(","):
        try:
            ids.append(str(UUID(part.strip())))
        except ValueError:
            continue
    ids = list(dict.fromkeys(ids))[:MAX_TASKS]
    # Dark by default (SW-68a): an org off the list gets the input order, and
    # no plan. The organization comes from the session, never from the request.
    if not plan_order_allowed(getattr(user, "organization_id", None)):
        return {"order": ids, "plan": {}, "labels": {}}
    async with _tenant_session() as db:
        order, plans, labels = await order_for(db, user, ids)
    named = {b for p in plans.values() for b in p.blocked_by}
    return {"order": order, "plan": {i: p.to_dict() for i, p in plans.items()},
            "labels": {i: labels[i] for i in named if i in labels}}
