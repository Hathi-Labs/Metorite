"""Projects · admin — task statuses and task types, per root project.

Spec: ``project-docs/specs/project_management_app.md`` §4 (``admin.py`` row).

    GET    /projects/nodes/{project_id}/statuses
    POST   /projects/nodes/{project_id}/statuses
    PATCH  /projects/statuses/{status_id}
    DELETE /projects/statuses/{status_id}          → 409 while in use
    GET    /projects/nodes/{project_id}/types
    POST   /projects/nodes/{project_id}/types
    PATCH  /projects/types/{type_id}
    DELETE /projects/types/{type_id}

Statuses are DATA, not an enum (§3.3): the importer has to represent ClickUp's
real per-list status names and the owner has to reshape a workflow without a
deploy. ``category`` is the machine-readable half and is the only part other
code may key off.
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_settings
from fastapi import Depends, HTTPException
from gateway.routes.projects.authority import (
    assert_may_edit_statuses,
    may_edit_statuses,
    members_on,
    status_edit_refusal,
)
from gateway.routes.projects.core import (
    CLOSING_CATEGORIES,
    COMPLETED_CATEGORY,
    EPIC_TYPE_NAME,
    LAST_DONE_REFUSAL,
    MAX_DEPTH,
    STATUS_CATEGORIES,
    TRIAGE_CATEGORY,
    StatusModel,
    _tenant_session,
    actor,
    assert_can_manage_settings,
    assert_goal_type_has_no_links,
    attach_owner_hidden,
    clean_payload,
    clear_goals_of_type,
    count_where,
    epic_words,
    hidden_project_ids,
    holds_lanes,
    hue_values,
    is_epic_type,
    is_goal_type,
    is_org_wide,
    is_system_label,
    load_visible_project,
    org_wide_exists,
    record_activity,
    refuse_org_wide_rescope,
    refuse_org_wide_write,
    remap_task_statuses,
    require_done_status,
    require_goals,
    require_known_tenant,
    require_org_vocabulary_edit,
    require_org_vocabulary_write,
    require_row,
    require_same_tenant,
    resolve_visibility,
    root_project_id,
    router,
    row_to_dict,
    shadowed,
    status_order_sql,
    status_owner_id,
    status_scope_ids,
    status_users,
    type_wire,
    update_row,
    validate_choice,
    vocabulary_scope,
)
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError


class StatusIn(BaseModel):
    name: str | None = None
    color: str | None = None
    position: int | None = None
    category: str | None = None
    #: PST-4. A place in the stage of the lane, never a sort key. ``slot`` is
    #: 1-based inside the stage group. ``after`` names a lane of the same
    #: stage. The server renumbers the group (:func:`stage_placement`). The
    #: old ``position`` keeps working, so this is additive. Not a column:
    #: both are removed before the row is written.
    slot: int | None = None
    after: str | None = None
    #: ⚠️ ``is_default`` is GONE from a status (owner directive 2026-09-06).
    #: The first open lane in stage order is where work starts — see
    #: ``core.load_default_status`` for why the flag was the wrong answer.
    #: Pydantic drops an unknown field, so a client still sending one is
    #: ignored rather than refused, which is what R6 asks of the release that
    #: removes a field. The column itself stays until a later migration.


class TypeIn(BaseModel):
    name: str | None = None
    icon: str | None = None
    color: str | None = None
    is_default: bool | None = None
    #: WS-27bj. ``"org"`` mints an org-wide type; anything else, including the
    #: default, keeps today's per-project behaviour verbatim. A field rather than
    #: a second endpoint so there stays ONE create path — a parallel one is how
    #: the two drift on the next validation somebody adds.
    scope: str | None = None
    #: WS-27ae / P-28. Unlike `is_system`, this IS the caller's to set: it says
    #: "this type is a top level", which is a workflow decision a project makes
    #: about its own vocabulary. `is_system` stays a hard-coded literal below,
    #: because that one grants an exemption rather than accepting a rule.
    is_epic: bool | None = None
    #: WS-39 WM-5 (migration 516). A task of this type is a Goal. 422 while
    #: ``PROJECTS_GOALS_ORGS`` does not hold the org. A type is never both a
    #: Goal and an epic (:func:`_refuse_goal_and_epic`).
    is_goal: bool | None = None


def _goal_and_epic_refusal(user: UserContext) -> HTTPException:
    return HTTPException(status_code=422, detail=epic_words(
        "A task type cannot be a Goal and an Epic.",
        getattr(user, "organization_id", None)))


def _refuse_goal_and_epic(user: UserContext, values: dict, existing: Any = None) -> None:
    """WM-5. The flag first, then one level for each type: a Goal is not an
    epic, because an epic points at its Goal and a type cannot be both ends."""
    if "is_goal" not in values:
        if values.get("is_epic") and existing is not None and getattr(
            existing, "is_goal", False,
        ):
            raise _goal_and_epic_refusal(user)
        return
    require_goals(getattr(user, "organization_id", None))
    goal = bool(values.get("is_goal"))
    epic = (
        bool(values.get("is_epic")) if "is_epic" in values
        else existing is not None and is_epic_type(existing)
    )
    if goal and epic:
        raise _goal_and_epic_refusal(user)
    values["is_goal"] = goal


async def _root_for(db: Any, vis: Any, project_id: str) -> str:
    """The root whose TYPES a project inherits.

    Types are root-scoped and the subtree inherits, so a caller may pass any
    node in the tree and reach the same set — otherwise every subproject would
    need its own duplicated list.

    ⚠️ **Statuses left this function on 2026-09-06.** They now resolve to the
    nearest node that owns a set (:func:`core.status_owner_id`), which is the
    same answer as this one until somebody overrides a subproject and a
    different answer afterwards. Two names for two questions, because the bug
    where they diverge is silent.
    """
    await load_visible_project(db, vis, project_id)
    return await root_project_id(db, project_id)


#: Task 3885 (``project_management_app.md`` §14.9 rule 4). The name of a
#: status-set owner, or of an inherit target, that the member cannot see. The
#: id goes null, and ``owner_hidden`` or ``inherit_from_hidden`` says so.
HIDDEN_SPACE_NAME = "a space you cannot see"


async def _shown_lanes(db: Any, vis: Any, project_id: str, lanes: list[Any]) -> list[dict]:
    """Lane rows as the member may see them (task 3885, review P1 of PR 4794).

    A lane carries the id of the node that owns its set. When that node is a
    space that the member cannot see, the lane goes out with ``project_id:
    null``. The preview of a switch and the echo of a new lane use it.
    """
    shown = [row_to_dict(lane, StatusModel) for lane in lanes]
    hidden = await hidden_project_ids(
        db, vis, project_id, *{str(lane["project_id"]) for lane in shown},
    )
    for lane in shown:
        if str(lane["project_id"]) in hidden:
            lane["project_id"] = None
    return shown


async def _status_owner_for(db: Any, vis: Any, project_id: str) -> str:
    """The node whose status set ``project_id`` uses, checked for visibility."""
    await load_visible_project(db, vis, project_id)
    return await status_owner_id(db, project_id)


async def _clear_other_defaults(
    db: Any, table: str, root: str, keep: str,
) -> None:
    """Exactly one default TYPE per project.

    The migration cannot express this — a partial unique index would need the
    project in its predicate — so it is enforced here, by demoting the others
    rather than refusing the write. Refusing would make "make this the default"
    a two-step operation that is broken in between.

    ⚠️ **Statuses no longer come here at all** (owner directive 2026-09-06).
    A status has no default any more: the first open lane in stage order is where
    work starts, and the drag that orders the lanes is the whole control. See
    ``core.load_default_status``, which records why the flag lost — the owner
    could not see it, and on the dev database it was set wrong on every root.

    A type keeps its flag, because a type list has no order to read an answer
    out of. Nothing here is a narrowing rule any more, so the ``category``
    parameter went with the status caller that needed it.
    """
    await db.execute(
        text(
            f"UPDATE {table} SET is_default = false "
            "WHERE project_id = CAST(:root AS uuid) AND id <> CAST(:keep AS uuid)"
        ),
        {"root": root, "keep": keep},
    )


# ── Statuses ────────────────────────────────────────────────────────────────

def _assert_settings_first(user: UserContext) -> None:
    """The settings check of a status write, before any read. (Flag off.)

    With ``PROJECT_MEMBERS_ORGS`` on, a member of the project may write too
    (D-OP-18), and only a read can say who is a member. So the check then
    waits for :func:`authority.assert_may_edit_statuses`, after the project
    loads through the visibility. A hidden project answers 404 there.
    """
    if not members_on(user):
        assert_can_manage_settings(user)


#: Gap between two lanes after a renumber, so a later hand edit has room.
_SLOT_STEP = 10


def status_set_guard_allowed(organization_id: str | None) -> bool:
    """True when ``STATUS_SET_GUARD_ORGS`` holds the org, or holds ``*``.
    Default OFF (WS-42 PST-4, ``projects_settings.md`` §7.1).

    The ONE reader of the flag. It sets ``guard_on`` on the status-set read,
    and the chat tools read that and never the setting. The org comes from
    the session, never from request input (R5). It reads ``get_settings()``
    on each call, so a flag reload applies a change with no restart.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "status_set_guard_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def _one_placement(values: dict[str, Any], slot: Any, after: Any) -> None:
    """Refuse a body that places a lane two ways."""
    if (slot is not None or after) and values.get("position") is not None:
        raise HTTPException(
            status_code=422,
            detail="Send a slot, a lane name in 'after', or a position, not more than one.",
        )


def _slot_refusal(stage: str, size: int, names: list[str], why: str) -> HTTPException:
    """The 422 for a bad ``slot`` or ``after``: what happened, the range, the
    lanes in order, and the next step."""
    others = f" The other lanes of this stage, in order: {', '.join(names)}." if names else ""
    return HTTPException(
        status_code=422,
        detail=(
            f"{why} The {stage.replace('_', ' ')} stage has {size} place"
            f"{'' if size == 1 else 's'} for this lane.{others} "
            f"Use a slot from 1 to {size}, or name a lane of this stage in "
            "'after'."
        ),
    )


def stage_placement(
    others: list[tuple[str, str]],
    stage: str,
    *,
    slot: int | None,
    after: str | None,
) -> int:
    """Where a lane goes inside its stage group, as a 0-based index into
    ``others``. ``others`` is the stage group in order, without the lane.

    ``slot`` is 1-based. The lane then stands at that place, so slot 1 is first
    and the last slot is the group size, which is ``len(others) + 1``. ``after``
    names a lane of the same stage, and the lane goes right behind it. A slot
    outside ``1..len(others) + 1`` is refused with the allowed range. A lane
    never leaves its stage, so the order rule (stage, then position, then
    name) holds after the renumber.
    """
    size = len(others) + 1
    names = [name for _id, name in others]
    if slot is not None and after:
        raise HTTPException(
            status_code=422,
            detail="Send a slot or a lane name in 'after', not both.",
        )
    if after:
        wanted = after.strip().lower()
        hit = next(
            (i for i, (_id, name) in enumerate(others) if name.strip().lower() == wanted),
            None,
        )
        if hit is None:
            raise _slot_refusal(
                stage, size, names,
                f"No lane named '{after.strip()}' is in the {stage.replace('_', ' ')} stage.",
            )
        return hit + 1
    assert slot is not None
    if slot < 1 or slot > size:
        raise _slot_refusal(stage, size, names, f"Slot {slot} is outside the stage.")
    return slot - 1


async def _renumber_stage(
    db: Any, owner: str, stage: str, keep_id: str | None,
    *, slot: int | None, after: str | None,
) -> int:
    """Place a lane in its stage group and return its new ``position``.

    Locks the whole set first (D79), reads the stage group in the one order
    (:func:`core.status_order_sql`), and renumbers the lanes of THIS stage
    only: 10, 20, 30. Other stages keep their positions. The lane being
    placed (``keep_id``, or a new one) takes the gap.
    """
    await _lock_status_sets(db, [owner])
    rows = (await db.execute(
        text(
            "SELECT id, name, position FROM pm_task_statuses "
            " WHERE project_id = CAST(:owner AS uuid) AND category = :stage "
            f" ORDER BY {status_order_sql()}"
        ),
        {"owner": owner, "stage": stage},
    )).fetchall()
    others = [(str(r.id), str(r.name)) for r in rows if str(r.id) != str(keep_id)]
    own_name = next(
        (str(r.name).strip().lower() for r in rows if str(r.id) == str(keep_id)), "",
    )
    if after and own_name and after.strip().lower() == own_name:
        raise HTTPException(
            status_code=422, detail="A lane cannot go after itself. Name another lane.",
        )
    at = stage_placement(others, stage, slot=slot, after=after)
    old = {str(r.id): int(r.position or 0) for r in rows}
    for i, (lane_id, _name) in enumerate(others):
        new = (i + (2 if i >= at else 1)) * _SLOT_STEP
        if old.get(lane_id) != new:
            await db.execute(
                text(
                    "UPDATE pm_task_statuses SET position = :p, updated_at = now() "
                    " WHERE id = CAST(:id AS uuid)"
                ),
                {"p": new, "id": lane_id},
            )
    return (at + 1) * _SLOT_STEP


@router.get("/nodes/{project_id}/statuses")
async def list_statuses(
    project_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        root = await _status_owner_for(db, vis, project_id)
        rows = (await db.execute(
            text(
                "SELECT * FROM pm_task_statuses WHERE project_id = CAST(:root AS uuid) "
                f"ORDER BY {status_order_sql()}"
            ),
            {"root": root},
        )).fetchall()
        # How many tasks sit in each lane, within the scope this set governs.
        #
        # Returned WITH the lanes rather than from a second endpoint, because
        # every consumer needs both together: the editor prints the count on
        # the row, and a delete cannot be offered safely without it — the old
        # screen learned the number from a 409 AFTER the click. One call, so
        # the two halves cannot disagree about which lane holds what.
        scope = await status_scope_ids(db, project_id)
        counts = {
            str(r.status_id): int(r.tasks)
            for r in (await db.execute(
                text(
                    "SELECT status_id, count(*) AS tasks FROM pm_tasks "
                    " WHERE project_id = ANY(CAST(:scope AS uuid[])) "
                    " GROUP BY status_id"
                ),
                {"scope": scope},
            )).fetchall()
        }
        # Task 3885. The lanes of a node can come from a space above it that
        # the member cannot see. The lanes show, and the owner's id does not:
        # each lane row carries it too.
        owner_hidden = bool(await hidden_project_ids(db, vis, project_id, root))
        shown = [row_to_dict(r, StatusModel) for r in rows]
        if owner_hidden:
            for lane in shown:
                lane["project_id"] = None
        return {
            "rows": shown,
            "total": len(rows),
            "counts": counts,
            "owner_id": None if owner_hidden else root,
            "owner_hidden": owner_hidden,
        }


@router.post("/nodes/{project_id}/statuses", status_code=201)
async def create_status(
    project_id: str, payload: StatusIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    _assert_settings_first(user)
    values = hue_values(clean_payload(payload))
    slot, after = values.pop("slot", None), values.pop("after", None)
    name = str(values.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="A status needs a name.")
    category = values.get("category") or "todo"
    validate_choice(category, STATUS_CATEGORIES, "status category")
    _one_placement(values, slot, after)

    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        root = await _status_owner_for(db, vis, project_id)
        await assert_may_edit_statuses(db, user, root)
        if slot is not None or after:
            values["position"] = await _renumber_stage(
                db, root, category, None, slot=slot, after=after,
            )
        row = (await db.execute(
            text(
                "INSERT INTO pm_task_statuses "
                "(project_id, name, color, position, category) "
                "VALUES (CAST(:root AS uuid), :name, :color, :position, "
                "        :category) RETURNING *"
            ),
            {
                "root": root, "name": name,
                "color": values.get("color") or "gray",
                "position": values.get("position") or 0,
                "category": category,
            },
        )).fetchone()
        # Task 3885: the set can belong to a space that the writer cannot see.
        return (await _shown_lanes(db, vis, project_id, [row]))[0]


@router.patch("/statuses/{status_id}")
async def patch_status(
    status_id: str, payload: StatusIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    _assert_settings_first(user)
    values = hue_values(clean_payload(payload))
    slot, after = values.pop("slot", None), values.pop("after", None)
    validate_choice(values.get("category"), STATUS_CATEGORIES, "status category")
    _one_placement(values, slot, after)
    async with _tenant_session() as db:
        existing = await require_row(db, "pm_task_statuses", status_id, "Status")
        vis = await resolve_visibility(db, user)
        await load_visible_project(db, vis, str(existing.project_id))
        await assert_may_edit_statuses(db, user, existing.project_id)
        if slot is not None or after:
            # The lane keeps its stage unless the same body moves it.
            stage = str(values.get("category") or existing.category)
            values["position"] = await _renumber_stage(
                db, str(existing.project_id), stage, str(existing.id),
                slot=slot, after=after,
            )
        if not values:
            return row_to_dict(existing, StatusModel)
        # D79: the last Done status cannot leave the Done category. Asked
        # BEFORE the write, so the refusal names the status and changes nothing.
        leaving_done = (
            str(existing.category) == COMPLETED_CATEGORY
            and values.get("category") not in (None, COMPLETED_CATEGORY)
        )
        if leaving_done and not _has_done(await _other_lanes(db, existing)):
            raise HTTPException(
                status_code=409, detail=_last_done_detail(existing.name),
            )
        row = await update_row(db, "pm_task_statuses", status_id, values)
        return row_to_dict(row, StatusModel)


#: The WHOLE status set, locked (D79). Two admins who each delete one of the
#: last two Done statuses would otherwise both see "another Done stays" and
#: leave none. The target row is locked too, and every writer locks in id
#: order: locking "all except self" lets two such writers each hold their own
#: row and wait for the other's, which Postgres ends as a deadlock (a 500).
#:
#: ⚠️ **FOR NO KEY UPDATE, not FOR UPDATE** (review of #480). Every task
#: write that sets `pm_tasks.status_id` checks the foreign key with FOR KEY
#: SHARE on the status row. FOR UPDATE conflicts with that, and FOR NO KEY
#: UPDATE does not. With FOR UPDATE, a task edit that held its task row and
#: then wrote a status into a locked set waited on the set writer, while the
#: set writer's task remap waited on that task: a deadlock, and a 500. NO KEY
#: UPDATE still conflicts with itself, so two set writers still queue. A
#: DELETE of a status row still takes FOR UPDATE on that one row itself.
#: Fence: `test_projects_done_guard.py::test_live_a_task_status_write_passes_a_locked_set`.
_LOCK_STATUS_SET_SQL = (
    "SELECT id, category FROM pm_task_statuses "
    " WHERE project_id = CAST(:owner AS uuid) "
    " ORDER BY id FOR NO KEY UPDATE"
)


async def _lock_status_sets(db: Any, owners: list[str | None]) -> None:
    """Lock each status set in ``owners`` whole, before any write (D79).

    For a writer that touches more than one row of a set, or more than one
    set. ``set_status_set`` upserts and deletes rows in no set order, so
    without this it could hold one row a concurrent ``delete_status`` wants
    while that delete holds the next, and Postgres aborts one of them with a
    deadlock (a 500). Every writer takes :data:`_LOCK_STATUS_SET_SQL` first,
    so the second one waits instead. Two sets lock in id order, which gives
    two such writers one order to queue in.

    In inherit mode one of the two sets is the PARENT's. The lock is NO KEY
    UPDATE, so a task write into the parent set does not wait for the switch:
    its foreign-key check takes FOR KEY SHARE, and the two do not conflict.
    Only a second set writer on the parent set waits.
    """
    for owner in sorted({str(o) for o in owners if o}):
        await db.execute(text(_LOCK_STATUS_SET_SQL), {"owner": owner})


async def _other_lanes(db: Any, existing: Any) -> list[Any]:
    """Every other status in the set ``existing`` belongs to, with the whole
    set locked until the transaction ends. Filtered here, not in SQL."""
    rows = (await db.execute(
        text(_LOCK_STATUS_SET_SQL), {"owner": str(existing.project_id)},
    )).fetchall()
    return [r for r in rows if str(r.id) != str(existing.id)]


def _has_done(lanes: list[Any]) -> bool:
    """True when one of ``lanes`` is in the Done category (D79)."""
    return any(str(r.category) == COMPLETED_CATEGORY for r in lanes)


def _last_done_detail(name: str) -> str:
    return f"'{name}' is the last Done status here. {LAST_DONE_REFUSAL}"


@router.delete("/statuses/{status_id}")
async def delete_status(
    status_id: str,
    move_to: str | None = None,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Delete a lane, moving whatever is in it to ``move_to`` first.

    ``pm_tasks.status_id`` is ``ON DELETE RESTRICT``, so the database refuses a
    lane in use — as an opaque IntegrityError 500. This used to turn that into a
    409 naming the count and stop there, which told the caller to go and empty
    the lane by hand, one card at a time.

    ``move_to`` is the answer to the question the 409 was asking (owner
    directive 2026-09-06). Absent, the 409 stands and still names the count, so
    a client that has not adopted the parameter behaves exactly as before.

    Two lanes cannot be deleted at all, whatever ``move_to`` says:

    * **the last one** — every task needs a status and the column is NOT NULL;
    * **the last DONE one** (D79) — Mark done moves a task into the first
      Done status, so a set without one cannot complete anything by the
      one gesture every surface offers;
    * **the last CLOSING one** — with no `done` and no `cancelled` lane left,
      nothing in this project could ever complete and every roll-up under it
      would read 0% forever. That failure is silent and permanent, which is
      exactly the kind this refuses rather than warns about. Since D79 it can
      only fire on a set that already had no Done status.
    """
    _assert_settings_first(user)
    async with _tenant_session() as db:
        existing = await require_row(db, "pm_task_statuses", status_id, "Status")
        vis = await resolve_visibility(db, user)
        await load_visible_project(db, vis, str(existing.project_id))
        await assert_may_edit_statuses(db, user, existing.project_id)

        # The rows themselves, counted here rather than by the database. A
        # status set is a handful of lanes — the aggregate saved nothing and
        # cost a `FILTER` clause that only Postgres understands.
        survivors = await _other_lanes(db, existing)
        if not survivors:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"'{existing.name}' is the only status here. A project "
                    "needs at least one, because every task must be in one."
                ),
            )
        # D79 — it binds on every set: the last Done status stays, because
        # Mark done moves a task into it. A Cancelled lane is not enough.
        if str(existing.category) == COMPLETED_CATEGORY and not _has_done(survivors):
            raise HTTPException(
                status_code=409, detail=_last_done_detail(existing.name),
            )
        if not any(str(r.category) in CLOSING_CATEGORIES for r in survivors):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"'{existing.name}' is the only lane that closes a task. "
                    "Without one, nothing here could ever be completed and "
                    "every roll-up would read 0%. Add another Done or "
                    "Cancelled lane first."
                ),
            )

        in_use = await count_where(db, "pm_tasks", "status_id", status_id)
        if in_use and not move_to:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"'{existing.name}' still holds {in_use} task(s). "
                    "Say which status they move to."
                ),
            )
        handed: list[str] = []
        if in_use:
            target = await require_row(db, "pm_task_statuses", move_to, "Status")
            if str(target.project_id) != str(existing.project_id):
                raise HTTPException(
                    status_code=422,
                    detail="Tasks can only move to a status in the same set.",
                )
            if str(target.id) == status_id:
                raise HTTPException(
                    status_code=422,
                    detail="A status cannot hand its tasks to itself.",
                )
            handed = [str(r.id) for r in (await db.execute(
                text(
                    "UPDATE pm_tasks SET status_id = CAST(:new AS uuid) "
                    " WHERE status_id = CAST(:old AS uuid) RETURNING id"
                ),
                {"new": str(target.id), "old": status_id},
            )).fetchall()]
            # The lane they land in may close a task when the one they left did
            # not, or the other way round. Same correction the switch makes, and
            # for the same reason: `completed_at` is derived from the category.
            await db.execute(
                text(
                    "UPDATE pm_tasks SET completed_at = CASE WHEN :closes "
                    "         THEN COALESCE(completed_at, now()) ELSE NULL END "
                    " WHERE status_id = CAST(:new AS uuid) "
                    "   AND (:closes) <> (completed_at IS NOT NULL)"
                ),
                {
                    "new": str(target.id),
                    "closes": str(target.category) in CLOSING_CATEGORIES,
                },
            )
        await db.execute(
            text("DELETE FROM pm_task_statuses WHERE id = CAST(:sid AS uuid)"),
            {"sid": status_id},
        )
        if handed:
            # WS-MCP SW-18e (task 5932). The hand-over skips
            # `apply_status_transition`. AFTER the DELETE, so the review lane
            # is the lane that stays: a wait that lands out of it ends, with
            # its bells, and a wait that lands in it holds.
            from gateway.routes.projects.agent_review import end_waits_out_of_lane

            await end_waits_out_of_lane(db, handed)
        return {"deleted": status_id, "tasks_affected": in_use}


# ── Which set a project uses (WS-27 status sets, 2026-09-06) ────────────────
#
# One model, one sentence: a project uses the set of the NEAREST node at or
# above it that owns one. These three routes are the only way that changes.
#
# ⚠️ **A mapping travels by target NAME, not by target id**, and that is not
# sloppiness. When the switch is a COPY the destination lanes do not exist yet —
# the card is chosen before the rows are written — so an id is unavailable at
# exactly the moment the human decides. Names are unique per set
# (`UNIQUE (project_id, name)`), so a name is a stable handle in both cases, and
# one wire shape serves inherit, copy and dormant alike. `_apply_set` resolves
# names to ids after materialising the target, and refuses an unknown one.


class StatusSetIn(BaseModel):
    #: ``"inherit"`` gives the node no set of its own. ``"own"`` gives it one.
    mode: str
    #: ``own`` only — the node whose lanes to duplicate. Absent reuses this
    #: node's dormant set if it has one, else copies the set it uses today, so
    #: "use its own statuses" never starts from an empty board.
    copy_from: str | None = None
    #: ``{old status id: target lane NAME}``, from the mapping card. Applied
    #: before the automatic rule, which then sweeps anything left over.
    mapping: dict[str, str] | None = None


async def _resolve_set_choice(
    db: Any, vis: Any, project_id: str, payload: StatusSetIn,
) -> tuple[str | None, list[Any]]:
    """What the node would use, and the lanes it would have.

    Returns ``(source_project_id, lanes)``. ``source_project_id`` is ``None``
    for a dormant set, which is already this node's own rows.

    Task 6484 (§14.9 rule 4): ``copy_from`` must be a node that the member
    can see. Any other id is 404, as a direct link is, so the preview never
    shows the lanes of a hidden project.
    """
    mode = (payload.mode or "").strip().lower()
    if mode not in ("inherit", "own"):
        raise HTTPException(
            status_code=422, detail="mode must be 'inherit' or 'own'.",
        )

    if mode == "inherit":
        parent = (await db.execute(
            text(
                "SELECT parent_project_id FROM pm_projects "
                " WHERE id = CAST(:id AS uuid)"
            ),
            {"id": project_id},
        )).fetchone()
        if parent is None or parent.parent_project_id is None:
            raise HTTPException(
                status_code=422,
                detail=(
                    "A space has nothing above it to inherit from, so it "
                    "always carries its own statuses."
                ),
            )
        source = await status_owner_id(db, str(parent.parent_project_id))
        return source, await _lanes_of(db, source)

    if payload.copy_from:
        await load_visible_project(db, vis, payload.copy_from)
        source = await status_owner_id(db, payload.copy_from)
        return source, await _lanes_of(db, source)

    dormant = await _lanes_of(db, project_id)
    if dormant:
        return None, dormant
    source = await status_owner_id(db, project_id)
    return source, await _lanes_of(db, source)


async def _lanes_of(db: Any, owner_id: str) -> list[Any]:
    return list((await db.execute(
        text(
            "SELECT * FROM pm_task_statuses "
            f" WHERE project_id = CAST(:owner AS uuid) ORDER BY {status_order_sql()}"
        ),
        {"owner": owner_id},
    )).fetchall())


async def _moves_for(
    db: Any, project_id: str, lanes: list[Any],
) -> list[dict]:
    """Every lane the scope's tasks sit in now, and where each would land.

    The suggestion is the same rule :func:`core.remap_task_statuses` applies —
    an exact name, then the first lane of the same category — so the card
    pre-fills with the answer that would happen anyway, and a human touching
    nothing gets the automatic outcome rather than a different one.
    """
    scope = await status_scope_ids(db, project_id)
    if not scope:
        return []
    rows = (await db.execute(
        text(
            "SELECT s.id, s.name, s.category, count(*) AS tasks "
            "  FROM pm_tasks t JOIN pm_task_statuses s ON s.id = t.status_id "
            " WHERE t.project_id = ANY(CAST(:scope AS uuid[])) "
            " GROUP BY s.id, s.name, s.category ORDER BY s.name"
        ),
        {"scope": scope},
    )).fetchall()

    by_name = {str(lane.name).strip().lower(): lane for lane in lanes}
    moves: list[dict] = []
    for row in rows:
        keeps = by_name.get(str(row.name).strip().lower())
        # A lane that survives the switch by name AND category is not a move at
        # all. Listing it would ask the reader to confirm that nothing happens.
        same = keeps is not None and str(keeps.category) == str(row.category)
        # ⚠️ THREE arms, because `core._REMAP_TARGET_SQL` has three. This read
        # carried only the first two until 2026-09-16, so a lane matching
        # neither by name nor by category previewed as a BLANK target — and the
        # apply then moved its tasks to the first lane that is not triage. A
        # "Backlog" task previewed as going nowhere and landed in "To do".
        #
        # A preview that under-describes a destructive act is worse than no
        # preview, because it is the screen somebody reads before deciding.
        # `test_projects_status_sets.py` compares the card against the apply on
        # the same tasks, so the two cannot drift apart again.
        suggestion = (
            keeps
            or next(
                (x for x in lanes if str(x.category) == str(row.category)), None,
            )
            or next(
                (x for x in lanes if str(x.category) != TRIAGE_CATEGORY), None,
            )
        )
        moves.append({
            "status_id": str(row.id),
            "name": row.name,
            "category": row.category,
            "tasks": int(row.tasks),
            "unchanged": bool(same),
            "suggested": None if suggestion is None else str(suggestion.name),
            "closes": (
                None if suggestion is None
                else str(suggestion.category) in CLOSING_CATEGORIES
            ),
            "closed_now": str(row.category) in CLOSING_CATEGORIES,
        })
    return moves


#: Projects that BROKE AWAY from this node's set — the complement of
#: :data:`core._STATUS_SCOPE_SQL`.
#:
#: The scope walk descends through children that do NOT own a set. These are
#: the children of those nodes that DO. Anything deeper is a breakaway from a
#: breakaway, and belongs to that project's own screen rather than to this one.
_OVERRIDES_BELOW_SQL = """
WITH RECURSIVE scope AS (
    SELECT id FROM pm_projects WHERE id = CAST(:pid AS uuid)
    UNION ALL
    SELECT p.id FROM pm_projects p
      JOIN scope s ON p.parent_project_id = s.id
     WHERE NOT p.owns_statuses
)
SELECT p.id, p.name
  FROM pm_projects p
  JOIN scope s ON p.parent_project_id = s.id
 WHERE p.owns_statuses
 ORDER BY p.name
"""


async def _overrides_below(db: Any, project_id: str) -> list[dict]:
    """Which projects under this one keep their own lanes.

    ⚠️ **Nothing in the product could answer this.** An override is invisible
    from outside: a space owner edits the space's lanes, and silently does not
    reach the projects that opted out. You found out one project at a time, by
    opening each dialog — which nobody does, so in practice you did not find
    out at all.

    That mattered little while statuses were root-scoped and an override could
    not exist. Migration 196 made it ordinary, and left the reader with no way
    to see it.

    ⚠️ **IMMEDIATE breakaways only.** A project that overrides a project that
    overrides this space is not this space's business — its lanes were never
    going to come from here, and naming it would make this list grow with the
    tree rather than with the decisions somebody took.
    """
    rows = (await db.execute(
        text(_OVERRIDES_BELOW_SQL), {"pid": project_id},
    )).fetchall()
    return [{"id": str(r.id), "name": r.name} for r in rows]


#: The mark that stands for one or more hidden names in a ``path``.
ELIDED = "…"

#: Each breakaway and the chain above it, for the ``path`` of §9.4 (PST-1).
#: Depth 0 is the breakaway itself, and depth 1 is its parent. Each row says
#: if the caller may see that node, through ``{visible}``, which is
#: ``Visibility.project_clause``, the rule of ``load_visible_project``. One
#: query for the whole list, never one for each row. The walk stops at
#: :data:`core.MAX_DEPTH`, as ``status_owner_id`` does.
_OVERRIDE_CHAINS_SQL = """
WITH RECURSIVE override_chain AS (
    SELECT p.id AS leaf, p.id AS id, 0 AS depth
      FROM pm_projects p WHERE p.id = ANY(CAST(:ids AS uuid[]))
    UNION ALL
    SELECT c.leaf, a.parent_project_id, c.depth + 1
      FROM override_chain c JOIN pm_projects a ON a.id = c.id
     WHERE a.parent_project_id IS NOT NULL AND c.depth < :max_depth
)
SELECT c.leaf, c.depth, a.name, ({visible}) AS visible
  FROM override_chain c JOIN pm_projects a ON a.id = c.id
 ORDER BY c.leaf, c.depth DESC
"""


def visible_path(chain: list[tuple[str, bool]]) -> list[str]:
    """The names above a breakaway, with no name the caller cannot see.

    ``chain`` is ``(name, visible)`` from the top, and the breakaway itself is
    not in it. The path starts at the first node the caller can see (§9.4),
    so a LEADING hidden run leaves no mark. A hidden run after a visible name
    becomes one :data:`ELIDED`, so a hidden ancestor never shows its name. A
    test of the flag, not of the text, keeps a project that is named "…"
    apart from a hidden run.

    ⚠️ Not ``core.visible_project_paths``. That climb stops at the first
    hidden parent, so it drops a visible grandparent above it. §9.4 shows
    that grandparent, with a mark for the hidden part.
    """
    path: list[str] = []
    hidden_run = False
    for name, visible in chain:
        if visible:
            path.append(str(name))
            hidden_run = False
        elif path and not hidden_run:
            path.append(ELIDED)
            hidden_run = True
    return path


async def _status_set_reach(db: Any, vis: Any, owner_id: str) -> dict:
    """Who uses the set of ``owner_id``, and who left it (§9.4, PST-1).

    * ``used_by`` counts every project that uses the set, the owner left out.
      It counts a project the caller cannot see, because an edit changes it.
      It leaves a folder out, because a folder holds no lanes.
    * ``overrides`` holds only the breakaways of :func:`_overrides_below`
      that the caller can see, each with its ``path`` and its own
      ``used_by``. A path holds no hidden name.
    * ``hidden_overrides`` counts the breakaways the caller cannot see. The
      UI says "and N more that you cannot see", and names none of them.

    The tenant session binds every read to one organization (RLS). Nothing
    here takes a tenant or an identity from the request.
    """
    breakaways = await _overrides_below(db, owner_id)
    ids = [row["id"] for row in breakaways]
    chains: dict[str, list[Any]] = {}
    if ids:
        rows = (await db.execute(
            text(_OVERRIDE_CHAINS_SQL.replace(
                "{visible}", vis.project_clause("a.id"),
            )),
            {"ids": ids, "max_depth": MAX_DEPTH, **vis.params},
        )).fetchall()
        for row in rows:
            chains.setdefault(str(row.leaf), []).append(row)

    def _seen(pid: str) -> bool:
        return any(r.depth == 0 and bool(r.visible) for r in chains.get(pid, []))

    shown = [row for row in breakaways if _seen(row["id"])]
    counts = await status_users(db, [owner_id, *(row["id"] for row in shown)])
    overrides = [
        {
            "id": row["id"],
            "name": row["name"],
            # Ordered from the top by the query. Depth 0 is the breakaway
            # itself, and its name is in `name`, so the path stops above it.
            "path": visible_path([
                (r.name, bool(r.visible))
                for r in chains.get(row["id"], []) if r.depth > 0
            ]),
            "used_by": counts.get(row["id"], 0),
        }
        for row in shown
    ]
    return {
        "used_by": counts.get(owner_id, 0),
        "overrides": overrides,
        "hidden_overrides": len(breakaways) - len(shown),
    }


async def _inherit_target(db: Any, node: Any) -> tuple[str | None, str | None]:
    """Where inheriting would take ``node`` — its PARENT's status owner.

    ⚠️ **Not the node's current owner, and the difference is the bug this
    exists for.** ``status_owner_id(node)`` answers *where do the lanes come
    from today*, which is the node ITSELF once it owns a set. Labelling the
    inherit control with that produced "Inherit from Mobile App" on Mobile
    App's own editor (owner report, 2026-09-16).

    A function rather than four lines inside the route, so
    ``test_projects_status_sets.py`` can pin the real resolution instead of
    re-deriving it — a transcribed copy agrees with itself forever.

    Returns ``(None, None)`` for a space, which has nothing above it.
    """
    parent = getattr(node, "parent_project_id", None)
    if parent is None:
        return None, None
    owner = await status_owner_id(db, str(parent))
    row = await require_row(db, "pm_projects", owner, "Project")
    return owner, row.name


@router.get("/nodes/{project_id}/status-set")
async def describe_status_set(
    project_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """Where this project's statuses come from, and whether it may change."""
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        node = await load_visible_project(db, vis, project_id)
        owner = await status_owner_id(db, project_id)
        owner_row = await require_row(db, "pm_projects", owner, "Project")

        # Where inheriting would take it — see `_inherit_target`. This is the
        # same walk `_resolve_set_choice` performs for `mode="inherit"`, so the
        # label names the node the button actually moves it to.
        inherit_from, inherit_name = await _inherit_target(db, node)

        dormant = [] if getattr(node, "owns_statuses", False) else await _lanes_of(
            db, project_id,
        )
        # The write's own rule (`authority.may_edit_statuses`). A lane is
        # the owner's, and a switch of the set is this node's.
        may_edit = await may_edit_statuses(db, user, owner)
        may_switch = may_edit if owner == str(node.id) else (
            await may_edit_statuses(db, user, str(node.id))
        )
        # ⚠️ Asked of the OWNER, not of this node. The question the reader
        # has is "I am about to edit these lanes — who sees the change?",
        # and the answer is the owner's scope. A project that inherits is
        # editing its ancestor's set, so the breakaways that matter are the
        # ones that broke away from THAT. PST-1 (projects_settings.md §9.4)
        # adds the counts, the paths and the hidden count.
        reach = await _status_set_reach(db, vis, owner)
        # Task 3885 (§14.9 rule 4). The owner, or the node that inheriting
        # takes the lanes from, can be a space above that the member cannot
        # see. Neither is named, by id or by name.
        hidden = await hidden_project_ids(db, vis, project_id, owner, inherit_from)
        owner_hidden = owner in hidden
        inherit_hidden = inherit_from in hidden
        return {
            "project_id": project_id,
            "owns": bool(getattr(node, "owns_statuses", False)),
            "owner_id": None if owner_hidden else owner,
            "owner_name": HIDDEN_SPACE_NAME if owner_hidden else owner_row.name,
            "owner_hidden": owner_hidden,
            # A space is a root. Migration 196's CHECK makes it own its set.
            "owner_kind": (
                "space" if owner_row.parent_project_id is None else "project"
            ),
            # The number in "shared with N" for the owner and for each user.
            "used_by": reach["used_by"],
            # Every board that an edit changes: the users, and the owner when
            # its own board shows lanes (`core.holds_lanes`). A team space
            # shows none. The N of "A change here changes the lanes of N".
            "reach": reach["used_by"] + (1 if holds_lanes(owner_row) else 0),
            "inherit_from_id": None if inherit_hidden else inherit_from,
            "inherit_from_name": HIDDEN_SPACE_NAME if inherit_hidden else inherit_name,
            "inherit_from_hidden": inherit_hidden,
            "overrides": reach["overrides"],
            "hidden_overrides": reach["hidden_overrides"],
            # A space has nothing above it, so "inherit" is not a choice it can
            # make. The UI disables the control and says why rather than hiding
            # it — an absent option reads as a missing feature.
            "can_inherit": node.parent_project_id is not None,
            "has_dormant_set": bool(dormant),
            # PST-4. True when STATUS_SET_GUARD_ORGS holds the caller's org.
            # The chat tools read this and never the setting (§9.4).
            "guard_on": status_set_guard_allowed(
                getattr(user, "organization_id", None)
            ),
            # The write's own predicate, and the write's own words when it
            # says no. A chat tool reads both before its card and quotes them
            # (owner directive 2026-10-07). `may_edit` is the right to change
            # a lane. `may_switch` is the right to give this project a set of
            # its own, or to take the parent's (PJM-1). With
            # PROJECT_MEMBERS_ORGS off, the two are one answer, so the read
            # keeps its shape of before.
            "may_edit": may_edit,
            "edit_refusal": "" if may_edit else status_edit_refusal(user),
            **({"may_switch": may_switch} if members_on(user) else {}),
        }


@router.post("/nodes/{project_id}/status-set/preview")
async def preview_status_set(
    project_id: str, payload: StatusSetIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """What a switch would move, without moving it.

    Read-only on purpose: the card is opened far more often than it is
    confirmed, and a preview that wrote anything would make opening it a
    decision.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await load_visible_project(db, vis, project_id)
        _source, lanes = await _resolve_set_choice(db, vis, project_id, payload)
        moves = await _moves_for(db, project_id, lanes)
        return {
            # Task 3885: "inherit" shows the lanes of the space above, which
            # the member may not see. The lanes show, and its id does not.
            "lanes": await _shown_lanes(db, vis, project_id, lanes),
            "moves": moves,
            "moving": sum(m["tasks"] for m in moves if not m["unchanged"]),
            "completing": sum(
                m["tasks"] for m in moves if m["closes"] and not m["closed_now"]
            ),
            "reopening": sum(
                m["tasks"] for m in moves
                if m["closes"] is False and m["closed_now"]
            ),
        }


@router.post("/nodes/{project_id}/status-set")
async def set_status_set(
    project_id: str, payload: StatusSetIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Switch which set a project uses, and move its tasks in one transaction.

    ⚠️ **The flag and the task moves commit together.** That is what closes the
    window a task could be created in: anything written after this commit
    already resolves to the new set, so there is no sweep to run afterwards and
    no half-switched state to recover from.
    """
    _assert_settings_first(user)
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        node = await load_visible_project(db, vis, project_id)
        await assert_may_edit_statuses(db, user, str(node.id))
        mode = (payload.mode or "").strip().lower()
        source, lanes = await _resolve_set_choice(db, vis, project_id, payload)
        if not lanes:
            raise HTTPException(
                status_code=422,
                detail="That set has no statuses in it, so nothing could move.",
            )

        # D79: lock every set this switch touches, before its first write.
        # The set the tasks leave (the current owner), and the set they land
        # in: the parent's for inherit, this node's own for own. A source it
        # only copies from is read, never written, so it stays unlocked.
        await _lock_status_sets(db, [
            await status_owner_id(db, project_id),
            source if mode == "inherit" else project_id,
        ])

        if mode == "inherit":
            await db.execute(
                text(
                    "UPDATE pm_projects SET owns_statuses = false "
                    " WHERE id = CAST(:id AS uuid)"
                ),
                {"id": project_id},
            )
            owner = await status_owner_id(db, project_id)
        else:
            owner = project_id
            stale: list[str] = []
            if source is not None:
                # A copy REPLACES a dormant set rather than merging into it
                # (design G3): names are unique per project, so a merge would
                # need its own mapping card for lanes nobody is looking at.
                #
                # ⚠️ DO UPDATE, not DO NOTHING. A dormant lane whose name the
                # source also uses must end up looking like the SOURCE's lane,
                # not keep an old colour and category under a matching name.
                # Updating in place also keeps the row id, so a task already
                # sitting there does not move at all.
                await db.execute(
                    text(
                        "INSERT INTO pm_task_statuses "
                        "  (project_id, name, color, position, category) "
                        "SELECT CAST(:me AS uuid), s.name, s.color, s.position, "
                        "       s.category "
                        "  FROM pm_task_statuses s "
                        " WHERE s.project_id = CAST(:src AS uuid) "
                        "ON CONFLICT (project_id, name) DO UPDATE SET "
                        "  color = EXCLUDED.color, "
                        "  position = EXCLUDED.position, "
                        "  category = EXCLUDED.category"
                    ),
                    {"me": project_id, "src": source},
                )
                # What the source does NOT have — read AFTER the insert, so a
                # lane the copy just re-used by name is correctly not in here.
                stale = [str(r.id) for r in (await db.execute(
                    text(
                        "SELECT me.id FROM pm_task_statuses me "
                        " WHERE me.project_id = CAST(:me AS uuid) "
                        "   AND NOT EXISTS ("
                        "     SELECT 1 FROM pm_task_statuses s "
                        "      WHERE s.project_id = CAST(:src AS uuid) "
                        "        AND lower(btrim(s.name)) = lower(btrim(me.name)))"
                    ),
                    {"me": project_id, "src": source},
                )).fetchall()]
            await db.execute(
                text(
                    "UPDATE pm_projects SET owns_statuses = true "
                    " WHERE id = CAST(:id AS uuid)"
                ),
                {"id": project_id},
            )

        # Names → ids, now that the target set certainly exists.
        target = {
            str(r.name).strip().lower(): str(r.id)
            for r in await _lanes_of(db, owner)
        }
        mapping: dict[str, str] = {}
        for old_id, wanted in (payload.mapping or {}).items():
            found = target.get(str(wanted).strip().lower())
            if found is None:
                raise HTTPException(
                    status_code=422,
                    detail=f"'{wanted}' is not a status in the set being moved to.",
                )
            mapping[str(old_id)] = found

        result = await remap_task_statuses(
            db, project_id=project_id, owner_id=owner, mapping=mapping or None,
        )

        if mode == "own" and stale:
            # Only the rows nothing landed on. `remap_task_statuses` has just
            # moved every task in scope onto the new lanes, so an id still
            # holding tasks here is one a task OUTSIDE the scope points at —
            # left alone rather than force-deleted through a RESTRICT.
            await db.execute(
                text(
                    "DELETE FROM pm_task_statuses s "
                    " WHERE s.id = ANY(CAST(:ids AS uuid[])) "
                    "   AND NOT EXISTS (SELECT 1 FROM pm_tasks t "
                    "                    WHERE t.status_id = s.id)"
                ),
                {"ids": stale},
            )

        # D79. A dormant set is reused as it was left, and it may hold no
        # Done status. Checked after the write, so a refusal rolls it back.
        await require_done_status(db, owner)

        await record_activity(
            db, activity_type="system", created_by=actor(user),
            project_id=project_id,
            body=(
                "Statuses now inherited from the parent"
                if mode == "inherit" else "Statuses are now this project's own"
            ),
        )
        # Task 6484: "inherit" can take the lanes of a space above that the
        # writer cannot see. The echo names it by no id, as the status set does.
        owner_hidden = bool(await hidden_project_ids(db, vis, project_id, owner))
        return {
            "project_id": project_id, "owns": mode == "own",
            "owner_id": None if owner_hidden else owner,
            "owner_hidden": owner_hidden, **result,
        }


# ── Types ───────────────────────────────────────────────────────────────────

#: WS-42 PS-2 — is this name taken by ANOTHER type of the same space? Migration
#: 175's `uq_pm_task_types_project_name` would answer a clash with an
#: IntegrityError, a 500, which is how the first real walk of the type screen
#: found it. A 409 that names the clash belongs there, as fields and tags give.
TYPE_NAME_TAKEN_SQL = (
    "SELECT 1 FROM pm_task_types "
    " WHERE project_id = CAST(:root AS uuid) AND name = :name "
    "   AND id <> CAST(:id AS uuid)"
)
_NO_ID = "00000000-0000-0000-0000-000000000000"


def _refuse_system_label(organization_id: str | None, name: str, existing: Any = None) -> None:
    """EM-6. No second type with the word of the system type "Epic", or a
    person reads two equal words. A type that has the name already keeps it,
    so a save that sends the whole form still works."""
    if not is_system_label(name, organization_id) or (
        existing is not None and is_system_label(str(existing.name or ""), organization_id)
    ):
        return
    raise HTTPException(
        status_code=409,
        detail=f"'{name}' is the name of a built-in task type. Pick another name.",
    )


async def _refuse_taken_type_name(db: Any, root: str, name: str, own_id: str = _NO_ID) -> None:
    taken = (
        await db.execute(text(TYPE_NAME_TAKEN_SQL), {"root": root, "name": name, "id": own_id})
    ).fetchone()
    if taken is not None:
        raise HTTPException(
            status_code=409, detail=f"A task type called '{name}' already exists here."
        )


#: A shared type renamed onto a name ANY space already holds (PS-3 review).
#: `list_types` collapses rows by exact name and the space's own row wins, so
#: tasks there that carry the shared type would lose their chip, silently. The
#: same rule `patch_tag` holds for tags, at the scope the row actually has.
ORG_TYPE_NAME_TAKEN_SQL = (
    "SELECT 1 FROM pm_task_types "
    " WHERE organization_id = CAST(:org AS uuid) AND name = :name "
    "   AND id <> CAST(:id AS uuid)"
)


async def _refuse_org_type_name(db: Any, row: Any, name: str) -> None:
    taken = (
        await db.execute(
            text(ORG_TYPE_NAME_TAKEN_SQL),
            {"org": str(row.organization_id), "name": name, "id": str(row.id)},
        )
    ).fetchone()
    if taken is not None:
        raise HTTPException(
            status_code=409,
            detail=f"A task type called '{name}' already exists in this organization, "
                   "shared or in a space. Pick another name.",
        )


@router.get("/nodes/{project_id}/types")
async def list_types(
    project_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """This project's EFFECTIVE task types: org-wide ∪ root-local (WS-27bj).

    A root-local type shadows an org-wide one of the same name, so a project that
    has always had its own "Bug" keeps its own icon and colour after the
    organization gains one.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        root = await _root_for(db, vis, project_id)
        rows = (await db.execute(
            text(
                f"SELECT * FROM pm_task_types WHERE {vocabulary_scope()} "
                "ORDER BY name"
            ),
            {"root": root},
        )).fetchall()
        rows = shadowed(rows, lambda r: r.name)
        # Task 6484: a hidden root is never named, also as the owner of a type.
        shown = await attach_owner_hidden(
            db, vis, project_id, [type_wire(r, vis.organization_id) for r in rows],
        )
        return {"rows": shown, "total": len(shown)}


@router.post("/nodes/{project_id}/types", status_code=201)
async def create_type(
    project_id: str, payload: TypeIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    values = hue_values(clean_payload(payload))
    name = str(values.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="A task type needs a name.")
    _refuse_goal_and_epic(user, values)
    org_wide = values.get("scope") == "org"
    if org_wide:
        require_org_vocabulary_write(user)
        if values.get("is_default"):
            # "Exactly one default per project" is a per-project invariant
            # (`_clear_other_defaults`), and an org-wide default would be a
            # second answer to the same question for every project at once.
            # Which type a project starts tasks in is that project's call.
            raise HTTPException(
                status_code=422,
                detail="An organization-wide task type cannot be the default; "
                       "the default is each project's own choice.",
            )

    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        root = await _root_for(db, vis, project_id)
        _refuse_system_label(vis.organization_id, name)
        if org_wide:
            require_known_tenant(vis, "task type")
            if await org_wide_exists(db, "pm_task_types", root, name):
                raise HTTPException(
                    status_code=409,
                    detail=f"An organization-wide task type called '{name}' already exists.",
                )
        else:
            await _refuse_taken_type_name(db, root, name)
        # ⚠️ The tenant is passed EXPLICITLY for an org-wide row, and it has to
        # be. Migration 161's trigger derives `organization_id` from the parent
        # project, so with no `project_id` nothing fills it and `NOT NULL`
        # refuses the insert. That is the migration's stated design — "the
        # application must decide the tenant exactly once", as it already does
        # for a root project — not a gap. It comes from the resolved visibility,
        # never from the payload (R5: never trust a tenant from request input).
        #
        # The per-project arm passes it too, so there is one statement rather
        # than two. That is not a no-op: 161's trigger switches from FILLING the
        # column to VERIFYING it against the parent project, which turns a
        # cross-tenant insert into a refusal instead of a stored row.
        try:
            row = (await db.execute(
                text(
                    "INSERT INTO pm_task_types "
                    "(project_id, organization_id, name, icon, color, is_default, "
                    " is_epic, is_goal, is_system) "
                    "VALUES (CAST(:root AS uuid), CAST(:org AS uuid), :name, :icon, "
                    "        :color, :is_default, :is_epic, :is_goal, false) RETURNING *"
                ),
                {
                    "root": None if org_wide else root,
                    "org": vis.organization_id,
                    "name": name,
                    "icon": values.get("icon"), "color": values.get("color"),
                    "is_default": bool(values.get("is_default")),
                    "is_epic": bool(values.get("is_epic")),
                    "is_goal": bool(values.get("is_goal")),
                },
            )).fetchone()
        except IntegrityError as exc:
            # The pre-check above covers every case but a race: two creates of
            # one name in the same instant. The index answers the second; this
            # turns its 500 into the same 409 (PS-2 review).
            raise HTTPException(
                status_code=409, detail=f"A task type called '{name}' already exists here.",
            ) from exc
        # is_system is written as a literal false, never from the payload: the
        # Epic rule keys off it (§3.4), so a caller able to set it could mint a
        # second root-only type — or, worse, a type that claims Epic's exemption.
        if row.is_default:
            await _clear_other_defaults(db, "pm_task_types", root, str(row.id))
        return (await attach_owner_hidden(
            db, vis, project_id, [type_wire(row, vis.organization_id)],
        ))[0]


@router.patch("/types/{type_id}")
async def patch_type(
    type_id: str, payload: TypeIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    values = hue_values(clean_payload(payload))
    # `scope` selects where a NEW row lands; it is not a column and re-scoping an
    # existing row is not this ticket's (see `refuse_org_wide_write`). Dropped
    # rather than refused: it arrives from a client reusing one form model for
    # both verbs, which is a shape, not a mistake.
    values.pop("scope", None)
    async with _tenant_session() as db:
        existing = await require_row(db, "pm_task_types", type_id, "Task type")
        if is_org_wide(existing):
            # Owner decision, 2026-09-20. `pm_tasks.type_id` is a foreign key,
            # so renaming a type rewrites no task at all — there is nothing to
            # preview. `is_default` is refused: `_clear_other_defaults` is
            # scoped to one root, so an org-wide default would un-default one
            # tree and quietly leave every other tree's alone.
            require_org_vocabulary_edit(user, existing.name)
            refuse_org_wide_rescope(
                values, frozenset({"name", "description"}), "task type",
            )
            vis = await resolve_visibility(db, user)
            require_known_tenant(vis, "task type")
            require_same_tenant(vis, existing)
            if "name" in values:
                values["name"] = str(values["name"] or "").strip()
                if not values["name"]:
                    raise HTTPException(status_code=422, detail="A task type needs a name.")
                await _refuse_org_type_name(db, existing, values["name"])
        else:
            refuse_org_wide_write(existing, "task type")
            vis = await resolve_visibility(db, user)
            await load_visible_project(db, vis, str(existing.project_id))
            if "name" in values:
                values["name"] = str(values["name"] or "").strip()
                if not values["name"]:
                    raise HTTPException(status_code=422, detail="A task type needs a name.")
                await _refuse_taken_type_name(
                    db, str(existing.project_id), values["name"], type_id
                )
        if getattr(existing, "is_system", False) and "name" in values:
            raise HTTPException(
                status_code=409,
                detail=epic_words(
                    f"'{EPIC_TYPE_NAME}' is a system type and cannot be renamed; "
                    "the hierarchy rule keys off it.",
                    vis.organization_id,
                ),
            )
        if "name" in values:
            _refuse_system_label(vis.organization_id, values["name"], existing)
        # WS-27ae — and it cannot be un-flagged either, for exactly the same
        # reason the rename is refused. `core.is_epic_type` still recognises the
        # seeded system type by name, so clearing the flag would answer 200 and
        # change nothing: a write that reports success while the rule stays on
        # is worse than one that says no.
        if getattr(existing, "is_system", False) and values.get("is_epic") is False:
            raise HTTPException(
                status_code=409,
                detail=epic_words(
                    f"'{EPIC_TYPE_NAME}' is a system type and stays the top "
                    "level; the hierarchy rule keys off it.",
                    vis.organization_id,
                ),
            )
        # WM-5. The flag, and one level for each type.
        _refuse_goal_and_epic(user, values, existing)
        if values.get("is_goal") is False and is_goal_type(existing):
            # WM-5. A Goal that epics point at keeps a Goal type, so no epic
            # links to a task that is not a Goal. 409 names the count.
            await assert_goal_type_has_no_links(
                db, getattr(existing, "organization_id", None), type_id,
            )
        if values.get("is_epic") is False and is_epic_type(existing):
            # WM-5. Only an epic carries a Goal. The tasks of a type that
            # stops being an epic type lose their Goal in this same write.
            await clear_goals_of_type(
                db, getattr(existing, "organization_id", None), type_id,
            )
        if not values:
            return type_wire(existing, vis.organization_id)
        try:
            row = await update_row(db, "pm_task_types", type_id, values)
        except IntegrityError as exc:
            raise HTTPException(
                status_code=409,
                detail=f"A task type called '{values.get('name')}' already exists here.",
            ) from exc
        if values.get("is_default"):
            await _clear_other_defaults(
                db, "pm_task_types", str(row.project_id), type_id,
            )
        return type_wire(row, vis.organization_id)


@router.delete("/types/{type_id}")
async def delete_type(
    type_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """Delete a task type. Tasks carrying it keep existing, untyped.

    ``pm_tasks.type_id`` is ``ON DELETE SET NULL`` — unlike a status, a type
    carries no workflow semantics, so losing it costs a label rather than a
    lane. The count is reported (R7/R8) because "12 tasks became untyped" is
    not something to discover from a board.
    """
    async with _tenant_session() as db:
        existing = await require_row(db, "pm_task_types", type_id, "Task type")
        if is_org_wide(existing):
            # H-205 (owner, 2026-10-01): a shared task type may be deleted by
            # somebody who can change organization settings, after the count.
            require_org_vocabulary_edit(user, existing.name)
            vis = await resolve_visibility(db, user)
            require_known_tenant(vis, "task type")
            require_same_tenant(vis, existing)
        else:
            vis = await resolve_visibility(db, user)
            await load_visible_project(db, vis, str(existing.project_id))
        if getattr(existing, "is_system", False):
            raise HTTPException(
                status_code=409,
                detail=epic_words(
                    f"'{EPIC_TYPE_NAME}' is a system type and cannot be deleted.",
                    vis.organization_id,
                ),
            )
        affected = await count_where(db, "pm_tasks", "type_id", type_id)
        org = getattr(existing, "organization_id", None)
        if is_goal_type(existing):
            # WM-5. The delete leaves each Goal of the type with no type. A
            # Goal that epics point at keeps a Goal type, so 409 names them.
            await assert_goal_type_has_no_links(db, org, type_id)
        elif is_epic_type(existing):
            # WM-5. Only an epic carries a Goal. The tasks of the type lose
            # their type here, so they lose their Goal in the same write.
            await clear_goals_of_type(db, org, type_id)
        await db.execute(
            text("DELETE FROM pm_task_types WHERE id = CAST(:tid AS uuid)"),
            {"tid": type_id},
        )
        return {"deleted": type_id, "tasks_untyped": affected}
