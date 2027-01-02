"""Projects · the plan door: milestones and tasks saved in one go (WS-39 EM-2).

Spec: ``project-docs/specs/project_management_app.md`` §13.10.5. Migration: the
file that creates ``pm_plan_applies``. Metorite task 7174, epic 7172.

    POST /projects/plan/apply              save a plan, once for each key
    POST /projects/plan/undo               take the saved plan back, for 24 hours
    GET  /projects/nodes/{project_id}/plan the milestones and the other tasks

THE one writer of ``pm_plan_applies``. A person reads "milestone". The code
keeps the stored word: a milestone is a top-level task whose type passes
``core.is_epic_type``.

**The flag.** ``PROJECTS_PLAN_VIEW_ORGS`` (default empty), read by
``flags.plan_view_allowed`` alone. Off, each route answers 404 with no SQL.

**No second writer.** A task comes from ``tasks.create_task_in``, a new parent
from ``tasks.move_task_in``, an archive from ``tasks.archive_task_in``, the
outcome and the checks from ``epic_contract.save_contract``, a link from
``relations.insert_task_link_row``, and a revoke from ``tree.revoke_grant_in``.

**The apply** runs in two transactions.

1. :func:`_prepare` answers a replay, runs each refusal, then reserves the task
   numbers. So a refused call claims no key and reserves no number.
2. :func:`_write` holds every other write. It takes the lock of the ``blocks``
   graph before any row lock, claims the key, locks the old rows, and runs the
   refusals again under the locks. An error rolls all of it back, and only a
   gap in the numbers stays.

**The undo** decides on every row before its first write. It gives each old
task its old parent, archives the new tasks, then the new milestones, then ends
the memberships that the plan made. It leaves a row whose fields somebody
changed (``core.precondition_holds``), a row that got an activity of
:data:`TOUCH_REASONS` or a link of another person after the plan
(:func:`_touched`), a new task or milestone that holds other live work, and a
task whose old milestone is gone. It says so in ``left``. A new task that stays
loses the ``blocks`` links that the plan made from an archived new task. It counts
other work that the member cannot see and never names it.

**The read** orders the milestones by date, with no date last. The other tasks
come 50 at a time with an opaque cursor, in the same order. A hidden task is
counted and never named. An archived project still answers.

Fence: ``tests/unit/test_projects_plan_apply_r8.py`` (R8).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Annotated, Any

from acb_auth import UserContext, get_current_user
from acb_common.priority import importance_for
from fastapi import Depends, HTTPException, Query, Response
from gateway.routes.projects.authority import admit_assignees, assign_scope, lock_grants
from gateway.routes.projects.core import (
    MAX_DEPTH,
    Visibility,
    _tenant_session,
    actor,
    assert_holds_tasks,
    assert_project_open_for_writes,
    emit,
    from_jsonb,
    is_epic_type,
    is_goal_type,
    load_visible_project,
    precondition_holds,
    require_organization,
    reserve_task_numbers,
    resolve_visibility,
    root_project_id,
    router,
    task_visibility_clause,
    transient_as_409,
    triage_exclusion_clause,
    vocabulary_scope,
)
from gateway.routes.projects.epic_contract import (
    MAX_CHECKS,
    AcceptanceCheckIn,
    EpicContractIn,
    clean_contract,
    epic_contracts_allowed,
    refuse_when_off,
    save_contract,
)
from gateway.routes.projects.flags import plan_view_allowed
from gateway.routes.projects.notifications import project_grant_holders
from gateway.routes.projects.relations import (
    assert_no_block_cycle,
    delete_task_link,
    insert_task_link_row,
    lock_block_graph,
)
from gateway.routes.projects.rollup import epic_progress, milestone_states
from gateway.routes.projects.tasks import (
    AGENT_ASSIGNEE_REFUSED,
    MEMBER_KEY,
    MoveTask,
    _assert_agent_may_assign_here,
    _bump_closed_runs,
    archive_task_in,
    assigning_member,
    check_task_values,
    create_task_in,
    move_task_in,
)
from gateway.routes.projects.text_links import MAX_TASKS_PER_SAVE, link_from_text
from gateway.routes.projects.tree import TREE_RACE_DETAIL, revoke_grant_in
from gateway.routes.projects.write_fence import check_link, check_parent, check_task
from pydantic import BaseModel, ConfigDict, Field, Strict
from sqlalchemy import text

#: The caps of one call (§13.10.5 rule 8).
MAX_MILESTONES = 10
MAX_TASKS = 100
#: Not in the spec. A call holds at most this many links, so one press cannot
#: hold the lock of the ``blocks`` graph for a long time.
MAX_AFTER = 20
MAX_LINKS = 100
#: The hours that an undo works (rule 10).
UNDO_HOURS = 24
#: The read: the other tasks of one page, and the milestones of one answer.
PAGE = 50
MAX_READ_MILESTONES = 200

KEY_PATTERN = r"^[A-Za-z0-9._:-]{1,128}$"
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
#: A date outside these years is a 422 and never a 500, as in ``templates``.
MIN_YEAR, MAX_YEAR = 1900, 2999

#: The error codes. A client maps each one to its own text.
INVALID = "plan_invalid"
TOO_LARGE = "plan_too_large"
KEY_USED = "key_used"
NEEDS_ACCESS = "needs_access"
TASK_REFUSED = "task_refused"
NO_MILESTONE_TYPE = "no_milestone_type"
UNDO_EXPIRED = "undo_expired"
AGENT_UNDO_REFUSED = "agent_undo_refused"

NO_TYPE_TEXT = "This project has no milestone type. Contact support to restore it."
#: The same code for a member's own tree, which has no milestone type by design.
PERSONAL_TEXT = "A personal project holds no milestones. Make the milestone in a team project."

#: Why the undo left a row. The answer carries the code and the sentence.
LEFT_TEXT = {
    "changed": "It changed after the plan.",
    "commented": "Somebody commented on it after the plan.",
    "linked": "Somebody linked other work to it after the plan.",
    "file_added": "Somebody added a file to it after the plan.",
    "deleted": "It is deleted.",
    "has_other_work": "It holds other work now.",
    "old_milestone_gone": "Its old milestone is gone or closed to you.",
}

#: Each activity type that keeps a row, and its reason. These writes move
#: ``updated_at`` and not ``fields_at``, so ``precondition_holds`` passes them.
#: The first type of this order gives the reason. A ``link`` counts only when
#: another person made it, because ``link_from_text`` writes the links of the
#: plan's own texts after the commit. An ``agent_run`` does not count: an
#: assigned agent starts by itself, and the archive ends its run.
TOUCH_REASONS = {
    "assignment": "changed",
    "field_change": "changed",
    "merge": "changed",
    "comment": "commented",
    "attachment": "file_added",
    "link": "linked",
}


# ── The body ────────────────────────────────────────────────────────────────


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlanTaskIn(_Strict):
    """A task that exists (``task_id`` alone), or a new one (``key``, ``title``)."""

    task_id: str | None = None
    key: str | None = None
    title: str | None = None
    description: str | None = None
    assignee: str | None = None
    #: Calendar days, ``YYYY-MM-DD``.
    start: str | None = None
    due: str | None = None
    estimate_mins: Annotated[int, Strict(), Field(ge=0, le=2_147_483_647)] | None = None
    important: Annotated[bool, Strict()] | None = None
    leveraged: Annotated[bool, Strict()] | None = None
    #: Keys of this call, or ids of tasks. Each one blocks this task.
    after: list[str] = Field(default_factory=list)


class PlanMilestoneIn(_Strict):
    """A milestone that exists (``milestone_id``), or a new one (``name``)."""

    milestone_id: str | None = None
    name: str | None = None
    date: str | None = None
    outcome: str | None = None
    checks: list[str] = Field(default_factory=list)
    out_of_scope: str | None = None
    tasks: list[PlanTaskIn] = Field(default_factory=list)


class PlanApplyIn(_Strict):
    """The body of ``POST /plan/apply``. The member and the organization come
    from the session and are never keys here (R5)."""

    project_id: str
    idempotency_key: str = Field(pattern=KEY_PATTERN)
    #: The addresses that the member confirmed after a ``needs_access``.
    confirm_access: list[str] = Field(default_factory=list)
    milestones: list[PlanMilestoneIn] = Field(default_factory=list)
    tasks: list[PlanTaskIn] = Field(default_factory=list)


class PlanUndoIn(_Strict):
    plan_id: str


def _refusal(status: int, error: str, message: str, **more: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": error, "message": message, **more})


def _invalid(message: str) -> HTTPException:
    return _refusal(422, INVALID, message)


def _uuid(value: Any) -> str | None:
    """The canonical form of an id, or None."""
    try:
        return str(uuid.UUID(str(value).strip()))
    except (TypeError, ValueError):
        return None


def _task_id(value: Any) -> str:
    """404 for an id that names nothing, as for a hidden one (rule 7)."""
    found = _uuid(value)
    if found is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return found


def _words(value: str | None, what: str) -> str | None:
    """A trimmed text, or None. Postgres cannot store a NUL."""
    if value is not None and "\x00" in value:
        raise _invalid(f"The {what} holds a character that cannot be saved.")
    return (value or "").strip() or None


def _day(value: str | None, what: str) -> str | None:
    if not value:
        return None
    try:
        day = date.fromisoformat(value) if _DATE_RE.fullmatch(value) else None
    except ValueError:
        day = None
    if day is None or not MIN_YEAR <= day.year <= MAX_YEAR:
        raise _invalid(f"The {what} is a calendar date, such as 2027-01-31.")
    return value


@dataclass
class NewTask:
    key: str
    values: dict[str, Any]
    assignee: str | None
    after_keys: list[str]
    after_ids: list[str]
    #: The index of its milestone in :attr:`Plan.milestones`, or None.
    home: int | None


@dataclass
class Milestone:
    #: The id of a milestone that exists, or None for a new one.
    id: str | None
    values: dict[str, Any]
    #: The clean contract of a new milestone, or None.
    contract: dict[str, Any] | None
    old_tasks: list[str] = field(default_factory=list)


@dataclass
class Plan:
    """The body after the checks that need no database."""

    project_id: str
    key: str
    digest: str
    confirmed: frozenset[str]
    milestones: list[Milestone]
    #: In an order where each task comes after the tasks that block it.
    tasks: list[NewTask]

    @property
    def people(self) -> set[str]:
        return {t.assignee for t in self.tasks if t.assignee}

    @property
    def old_tasks(self) -> list[str]:
        return [t for m in self.milestones for t in m.old_tasks]

    @property
    def old_milestones(self) -> list[str]:
        return [m.id for m in self.milestones if m.id]

    @property
    def after_ids(self) -> list[str]:
        return sorted({i for t in self.tasks for i in t.after_ids})

    @property
    def links(self) -> bool:
        return any(t.after_keys or t.after_ids for t in self.tasks)

    @property
    def numbers(self) -> int:
        return len(self.tasks) + sum(1 for m in self.milestones if m.id is None)


def _digest(body: PlanApplyIn) -> str:
    """The SHA-256 of the body as the client sent it, the key left out."""
    shape = body.model_dump(exclude={"idempotency_key"})
    shape["project_id"] = body.project_id.strip().lower()
    shape["confirm_access"] = sorted({a.strip().lower() for a in body.confirm_access})
    return hashlib.sha256(
        json.dumps(shape, sort_keys=True, separators=(",", ":")).encode("utf-8", "surrogatepass"),
    ).hexdigest()


def _in_order(tasks: list[NewTask]) -> list[NewTask]:
    """*tasks* with each blocker first. 422 for a loop in ``after``, and for a
    chain longer than ``MAX_DEPTH``, which the loop check of a later link
    could not walk. An old task never waits for a new one, so a loop needs
    keys only."""
    waits = {t.key: set(t.after_keys) for t in tasks}
    depth: dict[str, int] = {}
    out: list[NewTask] = []
    left = list(tasks)
    while left:
        ready = [t for t in left if waits[t.key] <= depth.keys()]
        if not ready:
            raise _invalid("These tasks wait for each other in a loop, so none could start: "
                           + ", ".join(sorted(t.values["title"] for t in left)[:5]) + ".")
        for task in ready:
            depth[task.key] = 1 + max((depth[k] for k in task.after_keys), default=0)
            if depth[task.key] >= MAX_DEPTH:
                raise _refusal(422, TOO_LARGE, "One chain of tasks is too long. Make it shorter.")
        out += ready
        left = [t for t in left if t.key not in depth]
    return out


def _read_task(row: PlanTaskIn, home: int | None) -> NewTask:
    key = (row.key or "").strip()
    if not re.fullmatch(KEY_PATTERN, key) or _uuid(key):
        raise _invalid("Each new task needs a key: letters, digits, '.', '_', ':' or '-'. "
                       "A key is not an id.")
    title = _words(row.title, "title")
    if title is None:
        raise _invalid("Each new task needs a title.")
    values: dict[str, Any] = {"title": title}
    for name, value in (
        ("description", _words(row.description, "description")),
        ("start_date", _day(row.start, "start")),
        ("due_at", _day(row.due, "due date")),
        ("estimate_mins", row.estimate_mins),
        ("importance", None if row.important is None else importance_for(row.important)),
        ("leveraged", row.leveraged),
    ):
        if value is not None:
            values[name] = value
    return NewTask(key=key, values=values, assignee=(_words(row.assignee, "assignee") or "").lower()
                   or None, after_keys=[], after_ids=[], home=home)


def _old_row(row: BaseModel, id_field: str, *free: str) -> bool:
    """True when *row* names old work. 422 when it also carries a new value:
    the door never edits old work."""
    sent = row.model_fields_set - {id_field, *free}
    if getattr(row, id_field) is None:
        return False
    if any(getattr(row, name) not in (None, []) for name in sent):
        raise _invalid(f"A row with a {id_field} takes no other field. "
                       "This door does not edit work that exists.")
    return True


def _contract_of(row: PlanMilestoneIn) -> dict[str, Any] | None:
    """The clean contract of a new milestone. The rules are those of
    ``epic_contract``, the one owner of the outcome and the checks."""
    if not (row.checks or row.outcome or row.out_of_scope):
        return None
    if len(row.checks) > MAX_CHECKS:
        raise _refusal(422, TOO_LARGE, f"A milestone holds at most {MAX_CHECKS} checks.")
    for item in (*row.checks, row.outcome, row.out_of_scope):
        _words(item, "milestone")
    return clean_contract(EpicContractIn(
        outcome=row.outcome, out_of_scope=row.out_of_scope,
        acceptance=[AcceptanceCheckIn(text=c) for c in row.checks],
    ))


def _check_caps(body: PlanApplyIn) -> None:
    """Rule 8, and the cap of the links."""
    rows = [*body.tasks, *(t for m in body.milestones for t in m.tasks)]
    if len(body.milestones) > MAX_MILESTONES:
        raise _refusal(422, TOO_LARGE, f"One plan holds at most {MAX_MILESTONES} milestones.")
    if len(rows) > MAX_TASKS:
        raise _refusal(422, TOO_LARGE, f"One plan holds at most {MAX_TASKS} tasks.")
    if (sum(len(t.after) for t in rows) > MAX_LINKS
            or any(len(t.after) > MAX_AFTER for t in rows)):
        raise _refusal(422, TOO_LARGE, f"One task waits for at most {MAX_AFTER} tasks, "
                                       f"and one plan holds at most {MAX_LINKS} links.")


def _milestone(row: PlanMilestoneIn) -> Milestone:
    if _old_row(row, "milestone_id", "tasks"):
        return Milestone(id=_task_id(row.milestone_id), values={}, contract=None)
    name = _words(row.name, "name")
    if name is None:
        raise _invalid("Each milestone needs a milestone_id or a name.")
    values: dict[str, Any] = {"title": name}
    if day := _day(row.date, "date"):
        values["due_at"] = day
    return Milestone(id=None, values=values, contract=_contract_of(row))


def _check_names(milestones: list[Milestone], tasks: list[NewTask]) -> None:
    """Each row once, and at least one row that makes or moves work."""
    old = [t for m in milestones for t in m.old_tasks]
    homes = [m.id for m in milestones if m.id]
    if len(set(old)) < len(old) or len(set(homes)) < len(homes):
        raise _invalid("The plan names one task or one milestone twice.")
    if len({t.key for t in tasks}) < len(tasks):
        raise _invalid("Two tasks of the plan have the same key.")
    if not tasks and not old and len(homes) == len(milestones):
        raise _invalid("The plan holds no work to save.")


def _read_after(sent: list[str], task: NewTask, keys: set[str], own: str | None) -> None:
    """Split ``after`` in keys of this call and ids of tasks. *own* is the
    milestone of the task: it waits for its tasks, so none waits for it."""
    for entry in dict.fromkeys(a.strip() for a in sent):
        if entry in keys:
            task.after_keys.append(entry)
        elif (found := _uuid(entry)) is None:
            raise _invalid(f"'{task.values['title']}' waits for a key that is not in the plan.")
        elif found == own:
            raise _invalid(f"'{task.values['title']}' cannot wait for its own milestone.")
        elif found not in task.after_ids:
            task.after_ids.append(found)


def read_plan(body: PlanApplyIn) -> Plan:
    """The checks of the body that need no database. Each refusal is a 422."""
    _check_caps(body)
    milestones = [_milestone(row) for row in body.milestones]
    made: list[tuple[PlanTaskIn, NewTask]] = []
    for index, row in enumerate(body.milestones):
        for task in row.tasks:
            if _old_row(task, "task_id"):
                milestones[index].old_tasks.append(_task_id(task.task_id))
            else:
                made.append((task, _read_task(task, index)))
    for task in body.tasks:
        if task.task_id is not None:
            raise _invalid("A task that exists goes under a milestone. "
                           "This door takes no task out of a milestone.")
        made.append((task, _read_task(task, None)))
    tasks = [new for _, new in made]
    _check_names(milestones, tasks)
    keys = {t.key for t in tasks}
    for sent, new in made:
        _read_after(sent.after, new, keys,
                    milestones[new.home].id if new.home is not None else None)
    return Plan(
        project_id=body.project_id, key=body.idempotency_key, digest=_digest(body),
        confirmed=frozenset(a.strip().lower() for a in body.confirm_access),
        milestones=milestones, tasks=_in_order(tasks),
    )


# ── The reads that both transactions share ──────────────────────────────────


@dataclass(frozen=True)
class Old:
    """One task that the caller sees, with what the rules of a parent need."""

    row: Any
    is_epic: bool
    is_goal: bool
    project_archived: bool
    #: The parent, or None at the top level. ``seen`` is False when the caller
    #: cannot see it, and then nothing names it.
    parent: Any
    parent_is_epic: bool


async def _types(db: Any, org: str) -> tuple[set[str], set[str]]:
    """The ids of the milestone types and of the Goal types of *org*."""
    rows = (await db.execute(
        text("SELECT * FROM pm_task_types WHERE organization_id = CAST(:org AS uuid)"),
        {"org": org},
    )).fetchall()
    return ({str(r.id) for r in rows if is_epic_type(r)},
            {str(r.id) for r in rows if is_goal_type(r)})


async def _visible(db: Any, vis: Visibility, ids: Iterable[str]) -> dict[str, Old]:
    """Each task of *ids* that the caller sees, by id. ONE visibility rule,
    ``core.task_visibility_clause``, as ``load_visible_task`` reads it."""
    wanted = sorted(set(ids))
    if not wanted:
        return {}
    epics, goals = await _types(db, require_organization(vis))
    rows = (await db.execute(
        text(
            "SELECT t.* FROM pm_tasks t WHERE t.id = ANY(CAST(:ids AS uuid[]))"
            f" AND {task_visibility_clause(vis)}"
        ),
        {"ids": wanted, **vis.params},
    )).fetchall()
    closed = {str(r.id) for r in (await db.execute(
        text("SELECT id FROM pm_projects WHERE id = ANY(CAST(:ids AS uuid[]))"
             " AND archived_at IS NOT NULL"),
        {"ids": sorted({str(r.project_id) for r in rows})},
    )).fetchall()}
    parents = {str(r.id): r for r in (await db.execute(
        text(
            "SELECT t.id, t.title, t.type_id, t.parent_task_id,"
            f" ({task_visibility_clause(vis)}) AS seen FROM pm_tasks t"
            " WHERE t.id = ANY(CAST(:ids AS uuid[]))"
            "   AND t.organization_id = CAST(:vis_org AS uuid)"
        ),
        {"ids": sorted({str(r.parent_task_id) for r in rows if r.parent_task_id}), **vis.params},
    )).fetchall()}
    out: dict[str, Old] = {}
    for row in rows:
        parent = parents.get(str(row.parent_task_id)) if row.parent_task_id else None
        out[str(row.id)] = Old(
            row=row, is_epic=str(row.type_id) in epics, is_goal=str(row.type_id) in goals,
            project_archived=str(row.project_id) in closed, parent=parent,
            parent_is_epic=parent is not None and str(parent.type_id) in epics,
        )
    return out


async def _lock_tasks(db: Any, vis: Visibility, ids: Iterable[str]) -> set[str]:
    """Lock the rows in one order, and answer the ids that exist."""
    wanted = sorted(set(ids))
    if not wanted:
        return set()
    rows = (await db.execute(
        text("SELECT id FROM pm_tasks WHERE id = ANY(CAST(:ids AS uuid[]))"
             " AND organization_id = CAST(:org AS uuid) ORDER BY id FOR UPDATE"),
        {"ids": wanted, "org": vis.organization_id},
    )).fetchall()
    return {str(r.id) for r in rows}


# ── The refusals of the apply ───────────────────────────────────────────────


def _no(message: str) -> HTTPException:
    return _refusal(422, TASK_REFUSED, message)


def _check_milestone(old: Old, project_id: str) -> None:
    name = str(old.row.title)
    if not old.is_epic:
        raise _no(f"{name} is not a milestone.")
    if str(old.row.project_id) != project_id:
        raise _no(f"{name} is in another project.")
    if old.row.parent_task_id is not None:
        raise _no(f"{name} is not at the top level. Move it out first.")
    if old.row.archived_at is not None:
        raise _no(f"{name} is archived. Restore it first.")


def _check_old_task(old: Old, project_id: str) -> None:
    """``move_task_in`` checks neither the project nor the parent of the task,
    so the door does (rules 4 to 6)."""
    name = str(old.row.title)
    if str(old.row.project_id) != project_id:
        raise _no(f"{name} is in another project. Move it to this project first.")
    if old.is_epic:
        raise _no(f"{name} is a milestone. A milestone never sits in a milestone.")
    if old.is_goal:
        raise _no(f"{name} is a Goal. A Goal never sits in a milestone.")
    if old.row.archived_at is not None:
        raise _no(f"{name} is archived. Restore it first.")
    if old.row.parent_task_id is None or old.parent_is_epic:
        return
    if old.parent is None or not old.parent.seen:
        raise _no(f"{name} is a subtask of a task that you cannot see.")
    raise _no(f"This is a subtask of {old.parent.title}. Move it out first.")


async def _check_fence(db: Any, user: UserContext, plan: Plan) -> None:
    """The write fence of an agent session (SW-16b). ``move_task_in`` does not
    ask it. A new milestone is outside a fence, as a null parent is."""
    await check_task(db, user, *plan.old_milestones, *plan.old_tasks)
    used = {t.home for t in plan.tasks if t.home is not None}
    for index, milestone in enumerate(plan.milestones):
        if milestone.old_tasks or index in used:
            await check_parent(db, user, milestone.id)
    if any(t.home is None and (t.after_keys or t.after_ids) for t in plan.tasks):
        await check_parent(db, user, None)


async def _check_old_work(
    db: Any, vis: Visibility, user: UserContext, plan: Plan, project_id: str,
) -> dict[str, Old]:
    """Each refusal about work that exists (rules 4 to 7). It runs before the
    reserve, and again under the row locks."""
    wanted = {*plan.old_milestones, *plan.old_tasks, *plan.after_ids}
    found = await _visible(db, vis, wanted)
    if wanted - found.keys():
        raise HTTPException(status_code=404, detail="Task not found")
    for mid in plan.old_milestones:
        _check_milestone(found[mid], project_id)
    for tid in plan.old_tasks:
        _check_old_task(found[tid], project_id)
    await _check_fence(db, user, plan)
    for tid in plan.after_ids:
        # A link writes on both ends, so both projects are open (ARC-2b).
        if found[tid].project_archived:
            raise _refusal(409, TASK_REFUSED,
                           f"{found[tid].row.title} is in an archived project. "
                           "Restore the project first.")
        # Task 7325: nor does an archived task take a link.
        if found[tid].row.archived_at is not None:
            raise _no(f"{found[tid].row.title} is archived. Restore it first.")
    return found


async def _check_people(db: Any, vis: Visibility, user: UserContext, plan: Plan) -> None:
    """Rule 11. ``authority`` holds the access rule, and this only asks it.

    It locks the accounts of the joiners, so call it before a project lock
    (``authority.removed_among``)."""
    if not plan.people:
        return
    await _assert_agent_may_assign_here(db, user, plan.project_id, plan.people)
    if getattr(user, "agent", None) is not None:
        # The rule of ``tasks._refuse_agent_assignees``, before a task exists.
        people = sorted(p for p in plan.people if not p.startswith("agent:"))
        holders = (await project_grant_holders(
            db, [plan.project_id], vis.organization_id))[plan.project_id]
        if refused := [p for p in people if p not in holders]:
            raise _refusal(
                422, AGENT_ASSIGNEE_REFUSED,
                "An agent can assign only a person who can already open the task. "
                "Assign anybody else in the app.", assignees=refused)
        return
    await admit_assignees(db, user, plan.project_id, plan.people, write=False)
    scope = await assign_scope(db, user, plan.project_id)
    joiners = scope.joiners(user, plan.people) if scope is not None else []
    await _need_access(db, [who for who in joiners if who not in plan.confirmed])


async def _need_access(db: Any, unconfirmed: list[str]) -> None:
    """409 with the names, when the member did not confirm each new person."""
    if not unconfirmed:
        return
    from gateway.routes.people.core import names_of

    names = await names_of(db, unconfirmed)
    raise _refusal(
        409, NEEDS_ACCESS,
        "These people cannot open the project yet. Confirm that they join it: "
        + ", ".join(names.get(who, who) for who in unconfirmed) + ".",
        people=[{"email": who, "name": names.get(who)} for who in unconfirmed],
    )


async def _milestone_type(db: Any, root: str) -> str:
    """The system type of the space, else its oldest milestone type."""
    rows = (await db.execute(
        text(f"SELECT * FROM pm_task_types WHERE {vocabulary_scope()} ORDER BY created_at, id"),
        {"root": root},
    )).fetchall()
    kinds = [r for r in rows if is_epic_type(r)]
    for row in kinds:
        if row.is_system:
            return str(row.id)
    if not kinds:
        # The ROOT owns the types, so its owner gives the reason. A project in a
        # personal tree can have no owner of its own.
        owner = (await db.execute(
            text("SELECT personal_owner FROM pm_projects WHERE id = CAST(:root AS uuid)"),
            {"root": root},
        )).scalar()
        raise _refusal(422, NO_MILESTONE_TYPE, PERSONAL_TEXT if owner else NO_TYPE_TEXT)
    return str(kinds[0].id)


# ── The claim ───────────────────────────────────────────────────────────────

_CLAIM_SQL = (
    "INSERT INTO pm_plan_applies (project_id, applied_by, idempotency_key, request_hash)"
    " VALUES (CAST(:pid AS uuid), :by, :key, :hash)"
    " ON CONFLICT (organization_id, applied_by, idempotency_key) DO NOTHING"
    " RETURNING id, project_id, undone_at"
)
_CLAIMED_SQL = (
    "SELECT * FROM pm_plan_applies"
    " WHERE organization_id = CAST(:org AS uuid) AND applied_by = :by"
    "   AND idempotency_key = :key"
)
_SAVE_RESULT_SQL = (
    "UPDATE pm_plan_applies SET result = CAST(:result AS jsonb) WHERE id = CAST(:id AS uuid)"
)
_MARK_SQL = "SELECT nextval(pg_get_serial_sequence('pm_activities', 'seq'))"
_OF_UNDO_SQL = (
    f"SELECT *, created_at > now() - interval '{UNDO_HOURS} hours' AS fresh, now() AS now_at"
    " FROM pm_plan_applies"
    " WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid)"
    "   AND applied_by = :by FOR UPDATE"
)
_SAVE_UNDO_SQL = (
    "UPDATE pm_plan_applies SET result = CAST(:result AS jsonb), undone_at = now()"
    " WHERE id = CAST(:id AS uuid)"
)


async def _replay(
    db: Any, vis: Visibility, user: UserContext, plan: Plan,
) -> dict[str, Any] | None:
    """The first answer of the key, or None when no call of it committed.

    409 for the key with another body. The member must still see the project,
    and :func:`_answer` reads each task again through visibility."""
    claim = (await db.execute(text(_CLAIMED_SQL), {
        "org": require_organization(vis), "by": actor(user).lower(), "key": plan.key,
    })).first()
    if claim is None:
        return None
    if claim.request_hash != plan.digest:
        raise _refusal(409, KEY_USED,
                       "This idempotency_key was sent with another plan. Send a new key.")
    await load_visible_project(db, vis, str(claim.project_id))
    return await _answer(db, vis, claim, from_jsonb(claim.result), replayed=True)


async def _answer(
    db: Any, vis: Visibility, claim: Any, result: dict[str, Any], *, replayed: bool,
) -> dict[str, Any]:
    """The wire form of one plan. The stored result holds ids. A task that the
    member no longer sees is counted in ``hidden`` and never named."""
    moved = result["moved"]
    seen = await _visible(db, vis, [
        *(r["id"] for part in ("milestones", "tasks", "moved") for r in result[part]),
        *result["unchanged"], *(r["from"] for r in moved if r["from"]),
    ])
    hidden = 0

    def shown(tid: str, **more: Any) -> list[dict[str, Any]]:
        nonlocal hidden
        old = seen.get(tid)
        if old is None:
            hidden += 1
            return []
        return [{"id": tid, "task_number": old.row.task_number, "title": old.row.title, **more}]

    milestones = [x for r in result["milestones"] for x in shown(r["id"], made=r["made"])]
    tasks = [x for r in result["tasks"]
             for x in shown(r["id"], key=r["key"], milestone_id=r["milestone_id"])]
    went = []
    for r in moved:
        source = seen.get(r["from"]) if r["from"] else None
        # EM-7: ``version`` is the ``updated_at`` that THIS plan left on the
        # task (:meth:`_Writer.settle`). The board drag chains its Undo on it,
        # so it never takes a version from a later read.
        went += shown(r["id"], milestone_id=r["milestone_id"], version=r.get("version"), moved_from=(
            {"id": r["from"], "title": source.row.title} if source is not None else None))
    unchanged = [x for tid in result["unchanged"] for x in shown(tid)]
    return {
        "plan_id": str(claim.id), "project_id": str(claim.project_id),
        "replayed": replayed,
        "undone_at": claim.undone_at.isoformat() if claim.undone_at else None,
        "milestones": milestones, "tasks": tasks, "moved": went, "unchanged": unchanged,
        "members_added": [{k: v for k, v in m.items() if k != "project_id"}
                          for m in result["members"]],
        "hidden": hidden,
    }


# ── The apply ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Prepared:
    root: str
    numbers: list[int]
    #: The rows to lock: the old tasks, the milestones, their parents and
    #: the tasks that a new one waits for.
    touched: frozenset[str]


async def _prepare(user: UserContext, plan: Plan) -> Prepared | dict[str, Any]:
    """The replay, then each refusal, then the numbers, in one short
    transaction (rule 1). So the lock of the counter row lasts one statement."""
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        if (earlier := await _replay(db, vis, user, plan)) is not None:
            return earlier
        project = await load_visible_project(db, vis, plan.project_id)
        plan.project_id = str(project.id)
        assert_holds_tasks(project, then="Make the plan in")
        assert_project_open_for_writes(project)
        found = await _check_old_work(db, vis, user, plan, plan.project_id)
        root = str(await root_project_id(db, plan.project_id))
        if any(m.id is None for m in plan.milestones):
            await _milestone_type(db, root)
        await _check_people(db, vis, user, plan)
        # A count of 0 raises, so a plan of old work skips the reserve.
        first = await reserve_task_numbers(db, root, plan.numbers) if plan.numbers else 0
    return Prepared(
        root=root, numbers=list(range(first, first + plan.numbers)),
        touched=frozenset(found) | {
            str(o.row.parent_task_id) for o in found.values() if o.row.parent_task_id},
    )


@dataclass
class Done:
    """What :func:`_write` committed, for the events after it."""

    organization_id: str
    answer: dict[str, Any] = field(default_factory=dict)
    #: ``(task_id, title, description, assignees)`` of each new row.
    made: list[tuple[str, str, str | None, list[str]]] = field(default_factory=list)
    moved: list[str] = field(default_factory=list)


@dataclass
class _Writer:
    """The writes of one plan, inside the one transaction of :func:`_write`."""

    db: Any
    vis: Visibility
    user: UserContext
    plan: Plan
    meta: dict[str, Any]
    numbers: Any
    done: Done
    result: dict[str, Any] = field(default_factory=lambda: {
        "milestones": [], "tasks": [], "moved": [], "unchanged": [], "members": [],
        "links": []})

    async def make(self, values: dict[str, Any], who: str | None) -> Any:
        """One new row, through the one creator."""
        body = {**values, "project_id": self.plan.project_id}
        if who:
            body["assignees"] = [who]
        first = check_task_values(self.user, body)
        new = await create_task_in(
            self.db, self.user, body, first, vis=self.vis,
            task_number=next(self.numbers), activity_meta=dict(self.meta))
        joined = new.assigned.members_added if new.assigned is not None else []
        # The access could change after the check. Nobody joins unconfirmed.
        await _need_access(self.db, [
            g["subject"] for g in joined if g["subject"] not in self.plan.confirmed])
        self.result["members"] += joined
        self.done.made.append((
            str(new.row.id), values["title"], values.get("description"),
            sorted(new.assigned.added) if new.assigned is not None else []))
        return new.row

    async def milestones(self, root: str) -> list[str]:
        """The id of each milestone, in the order of the plan."""
        homes: list[str] = []
        kind = (await _milestone_type(self.db, root)
                if any(m.id is None for m in self.plan.milestones) else None)
        for milestone in self.plan.milestones:
            home = milestone.id
            if home is None:
                # §13.10.4 rule 7: no assignee by itself.
                row = await self.make({**milestone.values, "type_id": kind}, None)
                home = str(row.id)
                if milestone.contract is not None:
                    await save_contract(self.db, self.user, row, milestone.contract)
            homes.append(home)
            self.result["milestones"].append({"id": home, "made": milestone.id is None})
        return homes

    async def tasks(self, homes: list[str]) -> None:
        """The new tasks and their links. The tasks come in the order of the
        links, so a new task has no link out yet, and each loop check reads
        one step."""
        ids: dict[str, str] = {}
        for task in self.plan.tasks:
            home = homes[task.home] if task.home is not None else None
            under = {"parent_task_id": home} if home else {}
            row = await self.make({**task.values, **under}, task.assignee)
            ids[task.key] = tid = str(row.id)
            self.result["tasks"].append({"id": tid, "key": task.key, "milestone_id": home})
            for source in (*(ids[k] for k in task.after_keys), *task.after_ids):
                await check_link(self.db, self.user, source, tid, "blocks")
                await assert_no_block_cycle(self.db, source, tid)
                link_id, _news = await insert_task_link_row(
                    self.db, source, tid, "blocks", by=actor(self.user))
                if source not in task.after_ids:
                    # The undo reads it. An old task is never archived by it.
                    self.result["links"].append({"id": link_id, "from": source, "to": tid})

    async def moves(self, homes: list[str], old: dict[str, Old]) -> None:
        """The old tasks, through the one move. A task that sits in the
        milestone already is not written."""
        for milestone, home in zip(self.plan.milestones, homes, strict=True):
            for tid in milestone.old_tasks:
                row = old[tid].row
                before = str(row.parent_task_id) if row.parent_task_id else None
                if before == home:
                    self.result["unchanged"].append(tid)
                    continue
                await move_task_in(
                    self.db, self.vis, row, MoveTask(parent_task_id=home),
                    by=actor(self.user), user=self.user, activity_meta=dict(self.meta))
                self.result["moved"].append(
                    {"id": tid, "from": before, "milestone_id": home})
                self.done.moved.append(tid)

    async def settle(self, plan_id: str) -> None:
        """The versions, read last: a link, a move and an activity each move one.

        ``mark`` is a number of the sequence of ``pm_activities.seq``. Each row
        of the plan is below it. A later write on one of its tasks waits for
        the row lock of the task, so its row is above it. The clock cannot say
        this, because ``created_at`` is the START of a transaction."""
        rows = [r for part in ("milestones", "tasks", "moved") for r in self.result[part]]
        versions = await _versions(self.db, [r["id"] for r in rows])
        for r in rows:
            r["version"] = versions[r["id"]]
        self.result["mark"] = (await self.db.execute(text(_MARK_SQL))).scalar()
        await self.db.execute(
            text(_SAVE_RESULT_SQL), {"id": plan_id, "result": json.dumps(self.result)})


async def _write(user: UserContext, plan: Plan, ready: Prepared) -> Done:
    """Every write of the plan, in one transaction (rule 1)."""
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        org = require_organization(vis)
        done = Done(organization_id=org)
        if plan.links:
            # Before any row lock of this transaction, so one lock order holds.
            await lock_block_graph(db)
        claim = (await db.execute(text(_CLAIM_SQL), {
            "pid": plan.project_id, "by": actor(user).lower(),
            "key": plan.key, "hash": plan.digest,
        })).first()
        if claim is None:
            # The other call of this key committed while this one waited.
            earlier = await _replay(db, vis, user, plan)
            if earlier is None:
                raise HTTPException(status_code=409, detail=TREE_RACE_DETAIL)
            done.answer = earlier
            return done
        await _check_people(db, vis, user, plan)
        # FOR SHARE: a move or an archive of the project waits for the plan.
        project = await load_visible_project(db, vis, plan.project_id, lock_share=True)
        assert_holds_tasks(project, then="Make the plan in")
        assert_project_open_for_writes(project)
        if str(await root_project_id(db, plan.project_id)) != ready.root:
            # The numbers belong to the counter of the old space.
            raise HTTPException(status_code=409, detail=TREE_RACE_DETAIL)
        await _lock_tasks(db, vis, ready.touched)
        old = await _check_old_work(db, vis, user, plan, plan.project_id)
        writer = _Writer(db=db, vis=vis, user=user, plan=plan, done=done,
                         meta={"plan_id": str(claim.id)}, numbers=iter(ready.numbers))
        homes = await writer.milestones(ready.root)
        await writer.tasks(homes)
        await writer.moves(homes, old)
        await writer.settle(str(claim.id))
        done.answer = await _answer(db, vis, claim, writer.result, replayed=False)
    return done


async def _versions(db: Any, ids: list[str]) -> dict[str, str]:
    rows = (await db.execute(
        text("SELECT id, updated_at FROM pm_tasks WHERE id = ANY(CAST(:ids AS uuid[]))"),
        {"ids": ids},
    )).fetchall()
    return {str(r.id): r.updated_at.isoformat() for r in rows}


async def _tell(user: UserContext, project_id: str, done: Done) -> None:
    """The events and the links from text, after the commit, as
    ``POST /tasks`` and ``POST /tasks/{id}/move`` send them."""
    for tid, title, _text, people in done.made:
        await emit("pm.task.created", {"task_id": tid, "project_id": project_id, "title": title})
        if people:
            await emit("pm.task.assigned", {
                "task_id": tid, "assignees": people,
                "organization_id": done.organization_id,
                MEMBER_KEY: assigning_member(user),
            })
    for tid in done.moved:
        await emit("pm.task.moved", {"task_id": tid})
    saved = [(tid, [(title, False, None), (body, True, None)])
             for tid, title, body, _people in done.made]
    for start in range(0, len(saved), MAX_TASKS_PER_SAVE):
        await link_from_text(user, saved[start:start + MAX_TASKS_PER_SAVE])


async def require_plan_view(user: UserContext = Depends(get_current_user)) -> None:
    """404 while the flag does not hold the org. It runs before the body is read."""
    if not plan_view_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")


_ENABLED = [Depends(require_plan_view)]


@router.post("/plan/apply", status_code=201, dependencies=_ENABLED)
@transient_as_409
async def apply_plan(
    body: PlanApplyIn, response: Response, user: UserContext = Depends(get_current_user),
) -> dict:
    """Save milestones and tasks in one go. 201 for the first call of a key,
    and 200 with ``replayed`` for the same key and body again."""
    plan = read_plan(body)
    if any(m.contract is not None for m in plan.milestones):
        refuse_when_off(getattr(user, "organization_id", None))
    ready = await _prepare(user, plan)
    if isinstance(ready, dict):
        response.status_code = 200
        return ready
    done = await _write(user, plan, ready)
    if done.answer["replayed"]:
        response.status_code = 200
        return done.answer
    await _tell(user, plan.project_id, done)
    return done.answer


# ── The undo ────────────────────────────────────────────────────────────────


async def _live_children(db: Any, vis: Visibility, parents: list[str]) -> dict[str, set[str]]:
    """The children of each parent that are not archived, hidden ones too. The
    undo only asks whether they exist, and never names one."""
    out: dict[str, set[str]] = {}
    if not parents:
        return out
    for row in (await db.execute(
        text("SELECT id, parent_task_id FROM pm_tasks"
             " WHERE parent_task_id = ANY(CAST(:ids AS uuid[]))"
             "   AND organization_id = CAST(:org AS uuid) AND archived_at IS NULL"),
        {"ids": parents, "org": vis.organization_id},
    )).fetchall():
        out.setdefault(str(row.parent_task_id), set()).add(str(row.id))
    return out


async def _undo_answer(
    db: Any, vis: Visibility, claim: Any, undo: dict[str, Any], *, replayed: bool,
) -> dict[str, Any]:
    seen = await _visible(db, vis, [
        *undo["restored"], *undo["archived"], *(r["id"] for r in undo["left"])])
    hidden = 0

    def named(tid: str, **more: Any) -> list[dict[str, Any]]:
        nonlocal hidden
        if tid not in seen:
            hidden += 1
            return []
        return [{"id": tid, "title": seen[tid].row.title, **more}]

    left: list[dict[str, Any]] = []
    for r in undo["left"]:
        if r["reason"] == "deleted":
            left.append({"id": r["id"], "title": None, "reason": "deleted",
                         "message": LEFT_TEXT["deleted"]})
        else:
            left += named(r["id"], reason=r["reason"], message=LEFT_TEXT[r["reason"]])
    return {
        "plan_id": str(claim.id), "project_id": str(claim.project_id), "replayed": replayed,
        "undone_at": undo["at"],
        "restored": [x for tid in undo["restored"] for x in named(tid)],
        "archived": [x for tid in undo["archived"] for x in named(tid)],
        "left": left,
        "members_removed": undo["members_removed"], "members_kept": undo["members_kept"],
        "hidden": hidden,
    }


def _changed(old: Old, version: str) -> bool:
    return not precondition_holds(old.row, datetime.fromisoformat(version))


#: Each write on a task after the plan. A link names its activity on the source
#: only, so the second arm reads the links that come IN. A write of an agent
#: for the member is a write of the member, as in ``core.activity_stamp``.
_TOUCHED_SQL = """
SELECT a.task_id AS id, a.type AS kind
  FROM pm_activities a
 WHERE a.task_id = ANY(CAST(:ids AS uuid[]))
   AND a.organization_id = CAST(:org AS uuid)
   AND a.seq > CAST(:mark AS bigint) AND a.deleted_at IS NULL
   AND a.type = ANY(CAST(:kinds AS text[]))
   AND (a.type <> 'link'
        OR lower(COALESCE(a.meta->>'on_behalf_of', a.created_by)) <> :by)
UNION
SELECT l.target_task_id, 'link'
  FROM pm_task_links l
 WHERE l.target_task_id = ANY(CAST(:ids AS uuid[]))
   AND l.created_at > :since AND lower(l.created_by) <> :by
"""


async def _touched(
    db: Any, vis: Visibility, claim: Any, result: dict[str, Any],
) -> dict[str, str]:
    """The reason of each task of the plan that somebody wrote on after it.

    Call it under the row locks of the tasks. A write that commits after that
    waits for the undo."""
    ids = [r["id"] for part in ("milestones", "tasks", "moved") for r in result[part]]
    if not ids:
        return {}
    kinds: dict[str, set[str]] = {}
    for row in (await db.execute(text(_TOUCHED_SQL), {
        "ids": ids, "org": require_organization(vis), "mark": result["mark"],
        "kinds": list(TOUCH_REASONS), "by": claim.applied_by, "since": claim.created_at,
    })).fetchall():
        kinds.setdefault(str(row.id), set()).add(row.kind)
    return {tid: next(why for kind, why in TOUCH_REASONS.items() if kind in got)
            for tid, got in kinds.items()}


def _left_reason(
    row: dict[str, Any], alive: set[str], seen: dict[str, Old],
    children: dict[str, set[str]], touched: dict[str, str], project_id: str,
) -> str | None:
    """Why the undo leaves *row*, or None when it takes it back."""
    tid = row["id"]
    if tid not in alive:
        return "deleted"
    if tid not in seen or _changed(seen[tid], row["version"]):
        return "changed"
    if tid in touched:
        return touched[tid]
    if children.get(tid):
        return "has_other_work"
    if row.get("from"):
        home = seen.get(row["from"])
        if (home is None or not home.is_epic or home.row.parent_task_id is not None
                or home.row.archived_at is not None
                or str(home.row.project_id) != project_id):
            return "old_milestone_gone"
    return None


#: The grants that the people of the plan hold now. ``again`` says that somebody
#: gave the access by hand after the plan. That upsert keeps the id of the row,
#: so only its activity tells (``meta.granted`` of ``tree.create_grant``).
_HELD_SQL = """
SELECT g.subject, EXISTS (
         SELECT 1 FROM pm_activities a
          WHERE a.project_id = g.project_id AND a.seq > CAST(:mark AS bigint)
            AND a.type = 'system' AND a.meta->>'granted' = g.subject) AS again
  FROM pm_project_grants g
 WHERE g.project_id = CAST(:pid AS uuid) AND g.organization_id = CAST(:org AS uuid)
   AND g.subject = ANY(CAST(:people AS text[]))
"""


async def _undo_members(
    db: Any, user: UserContext, project: Any, result: dict[str, Any], undo: dict[str, Any],
) -> None:
    """End each membership that the plan made. PJM rule 10 keeps a person with
    other work or a role here, and so does the undo. It also keeps an access
    that somebody gave again after the plan. A person whose grant is gone is
    in neither list. The caller holds ``lock_grants``."""
    if not result["members"]:
        return
    held = {r.subject: r.again for r in (await db.execute(text(_HELD_SQL), {
        "pid": str(project.id), "org": str(user.organization_id), "mark": result["mark"],
        "people": [g["subject"] for g in result["members"]],
    })).fetchall()}
    for grant in result["members"]:
        again = held.get(grant["subject"])
        if again is None:
            continue
        if again:
            undo["members_kept"].append(grant["subject"])
            continue
        try:
            async with db.begin_nested():
                await revoke_grant_in(db, user, project, grant["grant_id"], only_if_unused=True)
        except HTTPException:
            # In use, or a new grant row took the place of the plan's row.
            undo["members_kept"].append(grant["subject"])
        else:
            undo["members_removed"].append(grant["subject"])


async def _undo_in(
    db: Any, vis: Visibility, user: UserContext, claim: Any, project: Any,
    result: dict[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """The writes of the undo, and the members whose agent runs it ended. Each
    decision comes before the first write, because a write moves the versions
    of the rows beside it."""
    project_id = str(project.id)
    homes = [r for r in result["milestones"] if r["made"]]
    alive = await _lock_tasks(db, vis, [
        *(r["id"] for r in (*homes, *result["tasks"], *result["moved"])),
        *(r["from"] for r in result["moved"] if r["from"])])
    seen = await _visible(db, vis, alive)
    children = await _live_children(db, vis, [r["id"] for r in result["tasks"]])
    touched = await _touched(db, vis, claim, result)
    undo: dict[str, Any] = {
        "restored": [], "archived": [], "left": [], "members_removed": [], "members_kept": []}

    def mine(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out = []
        for row in rows:
            reason = _left_reason(row, alive, seen, children, touched, project_id)
            if reason is None:
                out.append(row)
            else:
                undo["left"].append({"id": row["id"], "reason": reason})
        return out

    back, drop, homes = mine(result["moved"]), mine(result["tasks"]), mine(homes)
    meta = {"plan_id": str(claim.id), "undo": True}
    for row in back:
        await move_task_in(
            db, vis, seen[row["id"]].row, MoveTask(parent_task_id=row["from"]),
            by=actor(user), user=user, activity_meta=dict(meta))
        undo["restored"].append(row["id"])

    # A task that stays never waits for a task that this undo archives. The
    # archived end finds the link, because a merge of the other end moves the
    # link to the task that stays. A merged source is archived with a change, so
    # it is not in ``gone``, and its link holds the task that it went into.
    gone = {r["id"] for r in drop}
    for link in result["links"]:
        if link["from"] in gone and link["to"] not in gone:
            await delete_task_link(db, link["from"], link["id"], by=actor(user))

    cleared: list[str] = []

    async def shelve(tid: str) -> None:
        outcome = await archive_task_in(
            db, vis, seen[tid].row, user, include_subtasks=False, end_runs=True)
        cleared.extend(outcome.runs_cleared)
        undo["archived"].append(tid)

    for row in drop:
        await shelve(row["id"])
    # A new milestone goes only when no live task is left in it, whoever put
    # the task there. So the undo never hides the work of somebody.
    holds = await _live_children(db, vis, [r["id"] for r in homes])
    for row in homes:
        if holds.get(row["id"]):
            undo["left"].append({"id": row["id"], "reason": "has_other_work"})
        else:
            await shelve(row["id"])
    await _undo_members(db, user, project, result, undo)
    return undo, sorted(set(cleared))


@router.post("/plan/undo", dependencies=_ENABLED)
@transient_as_409
async def undo_plan(body: PlanUndoIn, user: UserContext = Depends(get_current_user)) -> dict:
    """Take one saved plan back, in one transaction (rule 10).

    Only the member who saved it, and only for :data:`UNDO_HOURS` hours. A
    second undo answers the first undo and writes nothing. An agent never
    undoes a plan, because an archive by an agent needs the answer of a member
    (WS-55 EA-6g)."""
    if getattr(user, "agent", None) is not None:
        raise _refusal(403, AGENT_UNDO_REFUSED, "Only a member can undo a plan, in the app.")
    plan_id = _uuid(body.plan_id)
    if plan_id is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        claim = (await db.execute(text(_OF_UNDO_SQL), {
            "id": plan_id, "org": require_organization(vis), "by": actor(user).lower(),
        })).first()
        if claim is None:
            raise HTTPException(status_code=404, detail="Plan not found")
        project = await load_visible_project(db, vis, str(claim.project_id))
        result = from_jsonb(claim.result)
        if claim.undone_at is not None:
            return await _undo_answer(db, vis, claim, result["undo"], replayed=True)
        if result["members"]:
            # The stronger lock first, so two undos never wait for each other.
            await lock_grants(db, user, str(claim.project_id))
        # FOR SHARE: an archive of the project waits for the undo. The project
        # comes before the tasks, the lock order of the apply.
        project = await load_visible_project(db, vis, str(claim.project_id), lock_share=True)
        assert_project_open_for_writes(project)
        if not claim.fresh:
            raise _refusal(
                409, UNDO_EXPIRED,
                f"A plan can be undone for {UNDO_HOURS} hours. Change the tasks by hand.")
        undo, cleared = await _undo_in(db, vis, user, claim, project, result)
        undo["at"] = claim.now_at.isoformat()
        await db.execute(text(_SAVE_UNDO_SQL), {
            "id": plan_id, "result": json.dumps({**result, "undo": undo})})
        answer = await _undo_answer(db, vis, claim, undo, replayed=False)

    await _bump_closed_runs(user, cleared)
    for tid in undo["restored"]:
        await emit("pm.task.moved", {"task_id": tid})
    for tid in undo["archived"]:
        await emit("pm.task.archived", {"task_id": tid})
    return answer


# ── The read ────────────────────────────────────────────────────────────────

#: The project and each project below it, hidden ones too: a hidden task is
#: counted. ``:archived`` keeps the archived ones when the project itself is
#: archived, because an archive stamps the whole subtree.
_PROJECTS_SQL = """
WITH RECURSIVE sub AS (
    SELECT p.id, 0 AS depth FROM pm_projects p
     WHERE p.id = CAST(:pid AS uuid) AND p.organization_id = CAST(:vis_org AS uuid)
    UNION ALL
    SELECT c.id, sub.depth + 1 FROM pm_projects c JOIN sub ON c.parent_project_id = sub.id
     WHERE c.organization_id = CAST(:vis_org AS uuid) AND sub.depth < :max_depth
       AND (:archived OR c.archived_at IS NULL)
)
SELECT p.id, CASE WHEN {seen} THEN p.name END AS name
  FROM pm_projects p WHERE p.id IN (SELECT id FROM sub)
"""

#: One top-level task of the plan. The order is the date, with no date last,
#: then the time of the create, then the id.
_TOP = """
  FROM pm_tasks t
  LEFT JOIN pm_task_statuses s ON s.id = t.status_id
 WHERE t.project_id = ANY(CAST(:pids AS uuid[]))
   AND t.organization_id = CAST(:vis_org AS uuid)
   AND t.parent_task_id IS NULL AND t.archived_at IS NULL
   AND {triage}
"""
_COLUMNS = ("SELECT t.id, t.task_number, t.title, t.project_id, t.due_at, t.created_at,"
            " t.updated_at, t.completed_at, s.name AS status, s.category")
_ORDER = " ORDER BY t.due_at ASC NULLS LAST, t.created_at, t.id LIMIT :n"
_IS_MILESTONE = "t.type_id = ANY(CAST(:epics AS uuid[]))"
_IS_OTHER = "(t.type_id IS NULL OR NOT t.type_id = ANY(CAST(:not_loose AS uuid[])))"


async def plan_projects(db: Any, vis: Visibility, project: Any) -> dict[str, str | None]:
    """The project and each one below it, by id. The name is ``None`` for one
    that the reader cannot see."""
    return {str(r.id): r.name for r in (await db.execute(
        text(_PROJECTS_SQL.format(seen=vis.project_clause("p.id"))),
        {"pid": str(project.id), "max_depth": MAX_DEPTH,
         "archived": project.archived_at is not None, **vis.params},
    )).fetchall()}


async def report_milestones(
    db: Any, vis: Visibility, project: Any, *, include_subtree: bool,
) -> list[Any]:
    """The milestones that the status report counts (EM-13a), in the order of
    the plan. It is the list of the Plan tab, with two changes. A cancelled
    milestone is out, because no plan waits for it. A milestone that the reader
    cannot see is in, with ``seen`` false and no name or date, for the counts.
    ``total`` is the count before :data:`MAX_READ_MILESTONES`."""
    root = str(project.id)
    pids = list(await plan_projects(db, vis, project)) if include_subtree else [root]
    return await lane_milestones(db, vis, dict.fromkeys(pids, root), MAX_READ_MILESTONES)


async def lane_milestones(
    db: Any, vis: Visibility, lanes: dict[str, str], limit: int,
) -> list[Any]:
    """The rows of :func:`report_milestones` for each project in *lanes*, which
    gives the lane of a project (EM-13b). ``lane`` is on a hidden row too, so the
    caller sends only projects below a lane that the reader can see."""
    if not lanes:
        return []
    epics, _ = await _types(db, require_organization(vis))
    seen = task_visibility_clause(vis)
    pids = sorted(lanes)
    return list((await db.execute(
        text(
            f"SELECT t.id, t.completed_at, s.category, ({seen}) AS seen,"
            f" CASE WHEN {seen} THEN t.due_at END AS due_at,"
            f" CASE WHEN {seen} THEN t.title END AS title,"
            f" CASE WHEN {seen} THEN t.task_number END AS task_number,"
            f" CASE WHEN {seen} THEN t.project_id END AS project_id,"
            " (CAST(:lanes AS uuid[]))[array_position(CAST(:pids AS uuid[]), t.project_id)]"
            " AS lane,"
            " (SELECT r.timezone FROM pm_projects r WHERE r.id = t.root_project_id) AS timezone,"
            " count(*) OVER () AS total"
            f"{_TOP.format(triage=triage_exclusion_clause('t'))} AND {_IS_MILESTONE}"
            " AND s.category IS DISTINCT FROM 'cancelled'"
            f"{_ORDER}"
        ),
        {"pids": pids, "lanes": [lanes[p] for p in pids], "epics": sorted(epics),
         "n": limit, **vis.params},
    )).fetchall())


def _encode(row: Any) -> str:
    raw = json.dumps([row.due_at.isoformat() if row.due_at else None,
                      row.created_at.isoformat(), str(row.id)])
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _decode(cursor: str) -> tuple[datetime | None, datetime, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        due, made, tid = json.loads(raw)
        at = datetime.fromisoformat(due) if due is not None else None
        created = datetime.fromisoformat(made)
        if created.tzinfo is None or (at is not None and at.tzinfo is None):
            raise ValueError("naive")
        return at, created, str(uuid.UUID(tid))
    except (binascii.Error, ValueError, TypeError, AttributeError) as exc:
        raise _invalid("This cursor is not from this list. Read the first page again.") from exc


@router.get("/nodes/{project_id}/plan", dependencies=_ENABLED)
async def get_project_plan(
    project_id: str, cursor: str | None = Query(None, max_length=400),
    user: UserContext = Depends(get_current_user),
) -> dict:
    """The milestones of a project and its sub-projects, and the top-level
    tasks in no milestone, :data:`PAGE` at a time.

    ``milestones`` comes with each page. A Goal and a task that waits in
    triage are in neither list. The counts come from ``rollup.epic_progress``,
    so no client counts again. ``state`` comes from ``rollup.milestone_states``."""
    after = _decode(cursor) if cursor else None
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        org = require_organization(vis)
        project = await load_visible_project(db, vis, project_id)
        names = await plan_projects(db, vis, project)
        epics, goals = await _types(db, org)
        binds = {"pids": sorted(names), "epics": sorted(epics),
                 "not_loose": sorted(epics | goals), **vis.params}
        seen = task_visibility_clause(vis)
        top = _TOP.format(triage=triage_exclusion_clause("t"))
        counts = (await db.execute(text(
            f"SELECT count(*) FILTER (WHERE {_IS_MILESTONE} AND {seen}) AS milestones,"
            f" count(*) FILTER (WHERE {_IS_MILESTONE} AND NOT {seen}) AS milestones_hidden,"
            f" count(*) FILTER (WHERE {_IS_OTHER} AND {seen}) AS tasks,"
            f" count(*) FILTER (WHERE {_IS_OTHER} AND NOT {seen}) AS tasks_hidden" + top
        ), binds)).first()
        found = (await db.execute(
            text(f"{_COLUMNS}{top} AND {_IS_MILESTONE} AND {seen}{_ORDER}"),
            {**binds, "n": MAX_READ_MILESTONES},
        )).fetchall()
        progress = await epic_progress(db, vis, [str(r.id) for r in found])
        states = await milestone_states(db, vis, [str(r.id) for r in found])
        outcomes: dict[str, str] = {}
        if found and epic_contracts_allowed(org):
            outcomes = {str(r.task_id): r.outcome for r in (await db.execute(
                text("SELECT task_id, outcome FROM pm_epic_contracts"
                     " WHERE task_id = ANY(CAST(:ids AS uuid[]))"),
                {"ids": [str(r.id) for r in found]},
            )).fetchall()}
        step, extra = "", {}
        if after is not None:
            due, made, tid = after
            extra = {"c_made": made, "c_id": tid}
            later = "(t.created_at, t.id) > (:c_made, CAST(:c_id AS uuid))"
            if due is None:
                step = f" AND t.due_at IS NULL AND {later}"
            else:
                extra["c_due"] = due
                step = (f" AND (t.due_at > :c_due OR t.due_at IS NULL"
                        f" OR (t.due_at = :c_due AND {later}))")
        others = (await db.execute(
            text(f"{_COLUMNS}{top} AND {_IS_OTHER} AND {seen}{step}{_ORDER}"),
            {**binds, **extra, "n": PAGE + 1},
        )).fetchall()

    def shown(row: Any) -> dict[str, Any]:
        return {
            "id": str(row.id), "task_number": row.task_number, "title": row.title,
            "project_id": str(row.project_id), "project_name": names.get(str(row.project_id)),
            "due_at": row.due_at.isoformat() if row.due_at else None,
            "status": row.status, "category": row.category,
            "updated_at": row.updated_at.isoformat(),
        }

    page = others[:PAGE]
    return {
        "project_id": str(project.id),
        "archived": project.archived_at is not None,
        "milestones": [
            {**shown(r), "outcome": outcomes.get(str(r.id)), **progress[str(r.id)],
             "state": states[str(r.id)]}
            for r in found
        ],
        "milestones_total": counts.milestones,
        "milestones_hidden": counts.milestones_hidden,
        "tasks": [shown(r) for r in page],
        "tasks_total": counts.tasks,
        "tasks_hidden": counts.tasks_hidden,
        "next_cursor": _encode(page[-1]) if len(others) > PAGE else None,
    }


__all__ = [
    "MAX_AFTER",
    "MAX_LINKS",
    "MAX_MILESTONES",
    "MAX_TASKS",
    "PlanApplyIn",
    "apply_plan",
    "get_project_plan",
    "lane_milestones",
    "plan_projects",
    "read_plan",
    "report_milestones",
    "require_plan_view",
    "undo_plan",
]
