"""Projects · the personal lens — planning my day out of the ONE task store.

Spec: ``calendar_focus_os.md`` §10 · ``task_manager_app.md`` §13 · **D53/D54** ·
board **WS-39 slice S3a-client**.

    POST /projects/my/calendar/plan            → rebuild my day
    POST /projects/my/calendar/replan          → fit what is left
    POST /projects/my/calendar/rollover        → release yesterday's leftovers
    GET  /projects/my/calendar/estimate-stats  → planned-vs-actual signal

**None of these writes anything.** Each returns a PROPOSAL the client reviews
and then applies through the ordinary overlay PATCH — which is why the apply
path needed no work here: slice 1 already routed it.

⚠️ **This module deliberately contains no planner.** The packer, the LLM
ranker, the horizon parser, the capacity arithmetic and the eviction rules all
live in ``routes/tasks/calendar.py`` and are called from here unchanged. That
module is not "the old app" — ``task_manager_app.md`` §13.3 is explicit that the
calendar routes are NOT superseded by D53; they move to the Calendar app rather
than being deleted. Re-deriving the packer against ``pm_*`` would be a second
implementation of the one piece of this system where the behaviour actually
lives, and the two would drift on the first bug fix that only one of them got.

What this module DOES own is the answer to "which rows", for the new store:
``_LensSource`` below. It sits here rather than beside its sibling in
``routes/tasks/calendar.py`` because it needs ``MY_TASKS_FROM``,
``derive_disposition`` and ``resolve_organization_id`` from this package — and
this package imports that module. Defining it there would close an import cycle
whose failure depends on which package a process loads first.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends
from gateway.db import tenant_session as _tenant_session
from gateway.routes.projects.core import (
    CLOSING_CATEGORIES,
    Visibility,
    router,
    run_visibility,
    task_visibility_clause,
)
from gateway.routes.projects.personal import (
    MY_TASKS_FROM,
    _upsert_personal,
    effective_disposition,
    my_tasks_binds,
)
from gateway.routes.tasks.calendar import (
    DayPlan,
    PlanDayRequest,
    TaskSource,
    estimate_stats_for,
    plan_day_for,
    replan_day_for,
    rollover_day_for,
)
from gateway.routes.tasks.priority import important_from_importance
from sqlalchemy import text

# ── The one store ───────────────────────────────────────────────────────────

#: The planner's row shape over `pm_tasks` + `pm_task_personal`.
#:
#: Composed onto `MY_TASKS_FROM` — the membership + tenancy skeleton the personal
#: inbox uses — so "which tasks are mine" has exactly one definition. Aliased
#: BARE (`scheduled_start`, not `p_scheduled_start`) because the packer reads
#: these names off the row directly; there is no collision, since none of the
#: overlay's columns exists on `pm_tasks`.
#:
#: ⚠️ D77: one name the packer reads is now a SHARED fact, aliased to the name
#: it already knows. `time_estimate_mins` is `pm_tasks.estimate_mins` (the one
#: estimate, the one People capacity reads). The overlay column of that name
#: is no longer read.
#:
#: ⚠️ D78: `importance` and `leveraged` are the SHARED matrix inputs on
#: `pm_tasks`. Important is `importance >= 2`. The overlay's `important` and
#: `leveraged` columns are no longer read. `deep_work` stays the member's own.
_PM_SELECT = """
SELECT t.id::text                AS id,
       t.title,
       t.description             AS notes,
       t.due_at,
       t.project_id::text        AS project_id,
       t.parent_task_id,
       s.category                AS status_category,
       p.disposition             AS stated_disposition,
       p.next_action, p.context, p.energy,
       t.estimate_mins           AS time_estimate_mins,
       p.scheduled_start, p.scheduled_end, p.flexible, p.is_hard_date,
       p.actual_start, p.actual_end,
       t.importance, t.leveraged,
       p.deep_work, p.kept_mine, p.sort_key,
       (SELECT count(*) FROM pm_task_assignees a2 WHERE a2.task_id = t.id)
                                 AS assignee_count,
       EXISTS (SELECT 1 FROM pm_task_assignees a3
               WHERE a3.task_id = t.id AND lower(a3.assignee) = :who)
                                 AS is_mine
"""

#: ⚠️ Every predicate below prunes with the STATED disposition and never decides
#: with it. `(p.disposition IS NULL OR …)` keeps untriaged rows in the result so
#: `effective_disposition` can rule on them in Python; the TRASH half throws away
#: rows whose stated value already settles it. That is a cheap index-friendly
#: filter over a question SQL cannot answer, NOT a second copy of the rule — and
#: the difference matters, because a SQL copy of `derive_disposition` is a mirror
#: and mirrors go stale and then lie.
#:
#: ⚠️ D77 narrowed the prune to TRASH alone. A stated DONE is no longer
#: final: a teammate can reopen the task, and `effective_disposition` then
#: reads it as NEXT. Only the lane can settle DONE, and SQL cannot see the
#: rule, so the stated DONE row is kept and ruled on in Python.
#:
#: The lane half IS decidable in SQL, and it is decided there: a closed lane
#: reads DONE whatever was stated (`effective_disposition`), and every caller
#: of this prune drops DONE. Left to Python, completed rows would crowd the
#: `LIMIT` of `open_items` and `siblings` out of the open rows they want.
_CLOSED_LANE = (
    " AND s.category NOT IN ("
    + ", ".join(f"'{c}'" for c in sorted(CLOSING_CATEGORIES))
    + ")"
)
_PM_ALIVE = (
    " AND (p.disposition IS NULL OR p.disposition <> 'TRASH')" + _CLOSED_LANE
)
_PM_MINE = (
    " AND EXISTS (SELECT 1 FROM pm_task_assignees a4"
    "             WHERE a4.task_id = t.id AND lower(a4.assignee) = :who)"
)
#: D-PM-38 (Subtasks S4) — the Calendar app always shows subtasks, so the
#: planner reads them too. A scheduled subtask is a block on my grid, and a
#: block is busy time. Until S4 every query below carried
#: `t.parent_task_id IS NULL`, so the grid drew a scheduled step while the
#: planner counted its slot as FREE and could book over it.
#:
#: What replaces that clause on CANDIDATE is narrower: a parent that has a
#: step of mine which is itself NEXT is not a candidate. The NEXT steps are
#: the units I schedule, and packing the parent too would book the same work
#: twice. A step in INBOX, SOMEDAY or WAITING is not schedulable, so it must
#: not take its parent out either: then nothing of that work could be planned.
#:
#: NEXT is the EFFECTIVE disposition (`effective_disposition`, D77), so the
#: rule is applied in Python (`_LensSource.candidates`) over the rows of
#: `_PM_MY_STEPS_WHERE`. A SQL copy of the rule would be the mirror the note
#: on `_PM_ALIVE` refuses.
#:
#: The rail's copy of this rule is `plannerCandidates` in
#: `app/calendar/components/shared.ts`. `tests/fixtures/subtask_planner_parity.json`
#: holds both to one set of cases: `shared.test.ts` reads it, and so does
#: `tests/live/live_ws39_subtask_planner.py` on a real Postgres.
_PM_MY_STEPS_WHERE = (
    " AND t.parent_task_id IS NOT NULL" + _PM_ALIVE + _PM_MINE
)
_PM_TODAY_WHERE = (
    " AND (p.disposition IS NULL OR p.disposition <> 'TRASH')"
    " AND p.scheduled_start IS NOT NULL"
    " AND p.scheduled_start >= :day0 AND p.scheduled_start < :day1"
)
_PM_CARRY_WHERE = (
    _PM_ALIVE + _PM_MINE
    + " AND coalesce(p.flexible, true) = true"
    " AND p.scheduled_start IS NOT NULL AND p.scheduled_start < :day0"
)
_PM_CANDIDATE_WHERE = (
    _PM_MINE
    + " AND (p.disposition IS NULL OR p.disposition IN ('NEXT', 'DONE'))"
    + _CLOSED_LANE
    + " AND p.scheduled_start IS NULL"
)
_PM_OVERDUE_WHERE = (
    _PM_ALIVE
    + " AND coalesce(p.flexible, true) = true"
    " AND p.scheduled_start IS NOT NULL AND p.scheduled_end < :now"
)
_PM_BUSY_WHERE = (
    _PM_ALIVE
    + " AND p.scheduled_start IS NOT NULL"
    " AND p.scheduled_start < :win_end AND p.scheduled_end > :win_start"
)

#: The learned-estimate signal, over the overlay. Same shape as the old-store
#: query it mirrors, against the columns migration 187 moved. D77: the plan
#: falls back to the SHARED estimate, `pm_tasks.estimate_mins`, when no block
#: was drawn — the overlay's `time_estimate_mins` is no longer read.
_PM_RATIO_SQL = """
SELECT count(*) AS n,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY r) AS median_ratio
  FROM (
    SELECT EXTRACT(EPOCH FROM (actual_end - actual_start)) / 60.0
             / NULLIF(planned, 0) AS r
      FROM (
        SELECT p.actual_start, p.actual_end,
               COALESCE(
                 EXTRACT(EPOCH FROM (p.scheduled_end - p.scheduled_start)) / 60.0,
                 tk.estimate_mins) AS planned
          FROM pm_task_personal p
          JOIN pm_tasks tk ON tk.id = p.task_id
         WHERE lower(p.member_email) = :who
           AND p.actual_start IS NOT NULL AND p.actual_end IS NOT NULL
           AND p.actual_end > p.actual_start
           AND p.actual_end > now() - interval '90 days'
      ) s
     WHERE planned > 0
  ) t
"""

#: The line of :data:`_PM_RATIO_SQL` that a run's reach goes before (H-444
#: gap 4). The import-time check below fails loud if the SQL moves.
_PM_RATIO_TAIL = "\n      ) s\n"
if _PM_RATIO_SQL.count(_PM_RATIO_TAIL) != 1:  # pragma: no cover - import-time guard
    raise RuntimeError("_PM_RATIO_SQL: the reach anchor moved")


def _pm_row(row: Any) -> SimpleNamespace:
    """A `pm_*` row, wearing the names the planner already reads.

    The one substantive translation is `disposition`: the EFFECTIVE one
    (`effective_disposition`, D77) — the same rule `/projects/my/inbox`
    applies, called rather than restated. Everything else is a passthrough,
    so the packer below cannot tell which store it is working on, which is
    exactly the property that keeps the two from drifting.
    """
    stated = getattr(row, "stated_disposition", None)
    return SimpleNamespace(
        **{k: getattr(row, k) for k in _PM_PASSTHROUGH},
        # D78: the matrix inputs are shared facts on the task.
        important=bool(important_from_importance(getattr(row, "importance", None))),
        leveraged=bool(getattr(row, "leveraged", None)),
        disposition=effective_disposition(
            stated,
            status_category=getattr(row, "status_category", None),
            is_mine=bool(getattr(row, "is_mine", False)),
            has_assignee=int(getattr(row, "assignee_count", 0) or 0) > 0,
        ),
    )


_PM_PASSTHROUGH = (
    "id", "title", "notes", "due_at", "project_id", "parent_task_id",
    "next_action", "context", "energy", "time_estimate_mins",
    "scheduled_start", "scheduled_end", "flexible", "is_hard_date",
    "actual_start", "actual_end",
    "importance", "deep_work", "kept_mine", "sort_key", "is_mine",
)


@dataclass(frozen=True)
class _LensSource(TaskSource):
    """`pm_tasks` + `pm_task_personal` — the one store, D53.

    ``run_vis`` (H-444 gap 4) is ``core.run_visibility`` of a dispatched run.
    With it, each read of the source ANDs the run's task clause, so a run
    plans and counts only the rows of its reach. :data:`LENS_SOURCE` has
    none, and its reads do not change.
    """

    run_vis: Visibility | None = None

    def _reach(self, alias: str) -> tuple[str, dict[str, Any]]:
        if self.run_vis is None:
            return "", {}
        return (f" AND {task_visibility_clause(self.run_vis, alias)}",
                self.run_vis.params)

    async def _rows(self, db, uid, where, params, keep) -> list[Any]:
        """Run one planner query and rule on the rows SQL could not rule on.

        `keep` receives the EFFECTIVE disposition. It exists because the stated
        column cannot answer the question — see `_PM_ALIVE`.
        """
        # A planner never schedules filed work, and there is no view here
        # that would want it to. The binds — tenant and grant closure
        # included — come from the one assembler `MY_TASKS_FROM` names.
        binds = await my_tasks_binds(db, uid, archived=False, **params)
        reach, reach_binds = self._reach("t")
        rows = (await db.execute(
            text(_PM_SELECT + MY_TASKS_FROM + where + reach),
            {**binds, **reach_binds})).fetchall()
        out = [_pm_row(r) for r in rows]
        return [r for r in out if keep(r.disposition)]

    async def scheduled_today(self, db, uid, day0, day1):
        return await self._rows(
            db, uid, _PM_TODAY_WHERE, {"day0": day0, "day1": day1},
            lambda d: d != "TRASH")

    async def carry_forward(self, db, uid, day0):
        # ⚠️ WAITING is refused here and in `candidates` (WS-39 S6a). The
        # membership fragment admits a task I delegated away so I can CHASE
        # it; the planner must never PACK it — it is somebody else's work
        # now, and delegating already cleared my block for it.
        return await self._rows(
            db, uid, _PM_CARRY_WHERE, {"day0": day0},
            lambda d: d not in ("DONE", "TRASH", "WAITING"))

    async def candidates(self, db, uid):
        rows = await self._rows(
            db, uid, _PM_CANDIDATE_WHERE, {}, lambda d: d == "NEXT")
        # D-PM-38 S4 — a parent with a NEXT step of mine is not a candidate
        # (see `_PM_MY_STEPS_WHERE`). A scheduled step still counts: the work
        # is planned through the step.
        steps = await self._rows(
            db, uid, _PM_MY_STEPS_WHERE, {}, lambda d: d == "NEXT")
        held = {str(s.parent_task_id) for s in steps if s.parent_task_id}
        return [r for r in rows if str(r.id) not in held]

    async def overdue(self, db, uid, now):
        return await self._rows(
            db, uid, _PM_OVERDUE_WHERE, {"now": now},
            lambda d: d not in ("DONE", "TRASH"))

    async def busy_window(self, db, uid, win_start, win_end):
        return await self._rows(
            db, uid, _PM_BUSY_WHERE,
            {"win_start": win_start, "win_end": win_end},
            lambda d: d not in ("DONE", "TRASH"))

    async def apply_blocks(self, db, uid, place, clear):
        """Commit a reviewed plan onto MY overlay rows.

        Two differences from the old-store version, both consequences of the
        block being per-member (D53.7) rather than a column on the task:

        * it is an UPSERT, not an UPDATE. A member can be handed a task they
          have never opened and have the assistant schedule it the same day, so
          there may be no overlay row yet — an UPDATE would silently write
          nothing and the plan would apply to an empty set.
        * ownership needs no `AND user_id = :uid` guard, because the row IS the
          member's: `_upsert_personal` keys on `(task_id, member_email)` and
          writes nobody else's. The old clause was doing that job on a shared
          row; here the key does it.

        `_upsert_personal` is imported rather than re-implemented so that the
        agent's writes go through the same binding and coercion path as the
        browser's PATCH — which is where migration 187/188's timestamp and
        jsonb handling lives, and where getting it wrong is a 500 nobody sees
        until the assistant tries it.
        """
        email = uid.lower()
        for task_id, start, end in place:
            await _upsert_personal(db, task_id, email, {
                "scheduled_start": start, "scheduled_end": end})
        for task_id in clear:
            await _upsert_personal(db, task_id, email, {
                "scheduled_start": None, "scheduled_end": None})

    def to_item(self, row):
        return row

    async def estimate_ratio(self, db, uid):
        reach, reach_binds = self._reach("tk")
        sql = _PM_RATIO_SQL if not reach else _PM_RATIO_SQL.replace(
            _PM_RATIO_TAIL, reach + _PM_RATIO_TAIL)
        row = (await db.execute(
            text(sql), {**reach_binds, "who": uid.lower()})).first()
        n = int(row.n or 0) if row else 0
        ratio = float(row.median_ratio) if row and row.median_ratio else 1.0
        return ratio, n

LENS_SOURCE: TaskSource = _LensSource(name="pm_tasks")


async def _source(user: Any) -> TaskSource:
    """:data:`LENS_SOURCE`, narrowed for a dispatched run (H-444 gap 4)."""
    if not getattr(user, "run_agent", None):
        return LENS_SOURCE
    async with _tenant_session() as db:
        vis = await run_visibility(db, user)
    return _LensSource(name="pm_tasks", run_vis=vis)


# ── The routes ───────────────────────────────────────────────────
#
# Four thin wrappers, and thin on purpose. The store is chosen by WHICH ROUTE the
# client calls, not by a parameter and not by a server flag — so there is exactly
# one flag in the whole cutover (`NEXT_PUBLIC_TASKS_LENS`, in the browser) and no
# second one that could disagree with it. The old `/tasks/calendar/*` routes stay
# until S3c, serving the retiring store, unchanged.


@router.post("/my/calendar/plan", response_model=DayPlan)
async def my_plan_day(
    req: PlanDayRequest, user: UserContext = Depends(get_current_user),
) -> DayPlan:
    """Rebuild my day, out of `pm_tasks` + `pm_task_personal`."""
    return await plan_day_for(req, user, await _source(user))


@router.post("/my/calendar/replan", response_model=DayPlan)
async def my_replan_day(
    req: PlanDayRequest, user: UserContext = Depends(get_current_user),
) -> DayPlan:
    """Fit what is left of my day, out of the one store."""
    return await replan_day_for(req, user, await _source(user))


@router.post("/my/calendar/rollover", response_model=DayPlan)
async def my_rollover_day(
    req: PlanDayRequest, user: UserContext = Depends(get_current_user),
) -> DayPlan:
    """Release yesterday's unfinished blocks back onto my list."""
    return await rollover_day_for(req, user, await _source(user))


@router.get("/my/calendar/estimate-stats")
async def my_estimate_stats(
    user: UserContext = Depends(get_current_user),
) -> dict:
    """How long my work actually takes against what I planned."""
    return await estimate_stats_for(user, await _source(user))
