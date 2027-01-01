"""Projects · moving a task between projects, and carrying its meaning with it.

Spec: ``project-docs/specs/project_management_app.md`` §9.13 (WS-27bl) ·
**D-PM-29 / D-PM-30 / D-PM-31**, owner directive 2026-09-19.

    POST /projects/tasks/move/preview   → what the move WOULD do. Writes nothing.
    POST /projects/tasks/move           → do it, with the mapping the human agreed.

## Why a preview endpoint exists at all

A move crosses two vocabularies. Statuses, task types and custom fields are all
scoped to a status owner or a root, so a task that leaves its root arrives
somewhere its lane, its type and half its values may mean nothing. The member
has to be told what will be lost **before** they agree, not in a toast
afterwards (D-PM-29). That is a read the server must do, because only the
server can see both vocabularies at once.

## The rules, in one place

Three resolvers, all pure and all tested without a database:

* :func:`resolve_status_map` defers to the SQL rule that already exists
  (``_REMAP_TARGET_SQL``: name, then category, then any non-triage lane). This
  module does not re-implement it — a second answer to "where does this lane
  land" is the CLAUDE.md §5 defect this feature could most easily author.
* :func:`resolve_field_map` matches ``field_key`` first, then a case-folded
  name, and only ever to a **compatible type**. A `select` value landing in a
  `number` field is not a mapping, it is corruption with an audit trail.
* :func:`shared_source` enforces D-PM-30 — one source project per selection —
  and names the offenders, because a count does not tell anybody what to
  deselect.

## What this module refuses to do

It never auto-creates anything in the destination. A missing tag or a missing
field is reported, never minted: creating one is a write to a vocabulary the
whole root shares, taken as a side effect of one member's move. §9.13.5 records
that as its own decision.
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException
from gateway.routes.projects.agent_review import (
    end_waits_out_of_lane,
    refuse_agent_move,
    refuse_agent_move_out,
)
from gateway.routes.projects.authority import assert_may_move_task
from gateway.routes.projects.bulk import MAX_BULK, dedupe_ids
from gateway.routes.projects.cascade import (
    load_subtree,
    movable_subtree,
    subtree_privacy_refusals,
)
from gateway.routes.projects.core import (
    _REMAP_TARGET_SQL,
    TRIAGE_CATEGORY,
    _tenant_session,
    actor,
    assert_holds_tasks,
    assert_move_keeps_privacy,
    assert_project_open_for_writes,
    assert_task_project_open,
    drop_lost_goal,
    emit,
    finished_home,
    from_jsonb,
    load_visible_project,
    load_visible_task,
    next_task_number,
    record_activity,
    remap_one_type,
    require_status_in_project,
    resolve_visibility,
    root_project_id,
    router,
    status_order_sql,
    status_owner_id,
    transient_as_409,
    type_label,
    update_row,
    visible_parent_ids,
    vocabulary_scope,
)
from gateway.routes.projects.custom_fields import (
    _is_blank,
    load_definitions,
)
from gateway.routes.projects.cycles import detach_moved_tasks
from gateway.routes.projects.landing import (
    CHOICE_TYPES as _CHOICE_TYPES,
)
from gateway.routes.projects.landing import (
    COMPATIBLE_TYPES as _COMPATIBLE_TYPES,
)
from gateway.routes.projects.landing import (
    apply_field_map as _apply_field_map,
)
from gateway.routes.projects.landing import (
    claim_target,
    completion_correction,
    land_custom_fields,
    record_drops,
)
from gateway.routes.projects.landing import (
    compatible as _compatible,
)
from gateway.routes.projects.landing import (
    resolve_field_map as _resolve_field_map,
)
from gateway.routes.projects.notifications import project_grant_holders
from gateway.routes.projects.tasks import MoveTask, move_task_in
from gateway.routes.projects.write_fence import check_task
from pydantic import BaseModel, field_validator
from sqlalchemy import text


def shared_source(tasks: list[Any]) -> str:
    """The one project every task in the selection belongs to (D-PM-30).

    ⚠️ **Raises naming the offenders, never just a count.** The member has to
    know which tasks to deselect, and "3 sources" tells them nothing. The
    majority project is kept as the presumed source so the message can say
    which rows are the odd ones out.
    """
    by_project: dict[str, list[str]] = {}
    for task in tasks:
        by_project.setdefault(str(task.project_id), []).append(
            f"#{task.task_number}" if task.task_number else str(task.id)
        )
    if not by_project:
        raise HTTPException(status_code=422, detail="No tasks selected.")
    if len(by_project) == 1:
        return next(iter(by_project))

    # The biggest group is the presumed source; everything else is the problem.
    presumed = max(by_project, key=lambda pid: len(by_project[pid]))
    strays = sorted(
        ref for pid, refs in by_project.items() if pid != presumed for ref in refs
    )
    raise HTTPException(
        status_code=422,
        detail=(
            "A bulk move needs one source project, so that one mapping applies "
            "to every task. Deselect " + ", ".join(strays[:10])
            + (f" and {len(strays) - 10} more" if len(strays) > 10 else "")
            + "."
        ),
    )


# `COMPATIBLE_TYPES`, `compatible`, `resolve_field_map` and `apply_field_map`
# live in `landing.py` since the S6c repair round, so the narrow route can
# reach them without an import cycle. Re-exported here because the rule
# suite and the SQL suite import them from this module.
COMPATIBLE_TYPES = _COMPATIBLE_TYPES
CHOICE_TYPES = _CHOICE_TYPES
compatible = _compatible
resolve_field_map = _resolve_field_map
apply_field_map = _apply_field_map


# ── The wire ────────────────────────────────────────────────────────────────

class MoveIn(BaseModel):
    task_ids: list[str]
    destination_project_id: str
    #: Old status id → new status id, the answer the member gave in the card.
    #: Applied FIRST; the automatic rule sweeps whatever it does not cover, so
    #: a card built from stale counts cannot leave a task behind. That ordering
    #: is `remap_task_statuses`' and it is deliberate.
    status_map: dict[str, str] | None = None
    #: Source `field_key` → destination `field_key`.
    field_map: dict[str, str] | None = None
    #: The member saw what would be dropped and agreed (D-PM-29). Without it a
    #: move that WOULD drop a value is refused, so a caller cannot lose data by
    #: omitting a flag it never knew about.
    accept_drops: bool = False
    #: ⚠️ The field keys the member was SHOWN as dropping, from the preview.
    #:
    #: `accept_drops` alone is a bare yes to a question asked earlier. If an
    #: administrator deletes a destination field between the preview and the
    #: apply, the drop set grows and a stale yes would accept the extra loss
    #: too. Sending the shown set lets the server refuse a move that would
    #: drop MORE than was agreed to. Omitted means "no list", and the bare
    #: flag then behaves as before.
    accepted_drops: list[str] | None = None
    #: D-PM-38 decision 4 (S5). Take every descendant of the selection along,
    #: each through the narrow move seam (`tasks.move_task_in`), so each one
    #: is remapped into the destination's set by the rule that seam applies.
    #: FALSE by default: old callers move what they name. The Move dialog
    #: sends true, because its box is ticked, and the Projects chat's
    #: `move_task` sends it for a member's "yes" (WS-46 P6).
    include_subtasks: bool = False

    @field_validator("status_map", "field_map")
    @classmethod
    def _no_blank_sides(
        cls, value: dict[str, str] | None,
    ) -> dict[str, str] | None:
        """⚠️ A blank is a 500, and it arrives through the ordinary UI.

        `MoveTasksDialog` renders `<option value="">Pick a lane…</option>` for
        a row with no automatic landing. Choose a lane, then choose that
        placeholder again, and the dialog sends `{"<old>": ""}`. The empty
        string reached `require_status_in_project`, which builds
        `CAST('' AS uuid)`, and the driver raised — a 500 where the honest
        answer is "you did not pick a lane".

        It DROPS the blank entry rather than refusing the whole move: an
        unanswered row means the member has no override for it, and the
        automatic rule already sweeps whatever the card does not cover. A
        blank KEY is different and is refused, because nothing maps from
        nothing.
        """
        if value is None:
            return None
        if any(not str(key).strip() for key in value):
            raise ValueError("a mapping key cannot be blank")
        return {k: v for k, v in value.items() if str(v).strip()}


async def _selection(db: Any, vis: Any, raw_ids: list[str]) -> list[Any]:
    """The tasks, deduped, capped and visible. A task the caller cannot see is
    a 404 rather than a skip: a move names its rows, unlike a bulk edit where
    skipping one is the forgiving choice."""
    ids = dedupe_ids(raw_ids)
    if not ids:
        raise HTTPException(status_code=422, detail="No tasks selected.")
    if len(ids) > MAX_BULK:
        raise HTTPException(
            status_code=422,
            detail=f"At most {MAX_BULK} tasks per move; got {len(ids)}.",
        )
    return [await load_visible_task(db, vis, task_id) for task_id in ids]


#: WS-55 MCP-G1, fix round 1. The three answers of the audience of a move.
#: ``wider``: a member who could not see a moved task before can see it after.
#: ``narrower``: somebody who saw it can no longer, and nobody new can.
#: ``same``: neither. The plan carries the answer for an agent only (``None``
#: for a member), so the Move dialog of the app does no extra read.
AUDIENCE_SAME = "same"
AUDIENCE_NARROWER = "narrower"
AUDIENCE_WIDER = "wider"
#: The code of the 403 of an agent's move whose audience is wider. An agent
#: never widens who sees a task, so a member makes such a move in the app.
#: The edge holds a copy, and ``test_mcp_edge_projects.py`` pins the two equal.
AGENT_AUDIENCE_WIDENS = "audience_widens"


async def _move_audience(
    db: Any, vis: Any, moved: list[Any], dest: Any,
) -> str:
    """Who sees the *moved* tasks after the move, against who sees them now.

    The grant arm of each side is ``notifications.project_grant_holders``,
    the one predicate ``Visibility.project_clause``. The assignee arm of
    ``task_visibility_clause`` moves with the task, so the assignees of each
    task count on both sides. A task of a personal project that moves into a
    project that is not personal is always ``wider`` (D-OP-15: a personal
    node is its owner's only), even when the grants give the same people.
    """
    if not moved:
        return AUDIENCE_SAME
    dest_id = str(dest.id)
    sources = sorted({str(t.project_id) for t in moved})
    personal = {
        str(r.id) for r in (await db.execute(
            text(
                "SELECT id FROM pm_projects WHERE id = ANY(CAST(:ids AS uuid[]))"
                " AND personal_owner IS NOT NULL"
            ),
            {"ids": sources},
        )).fetchall()
    }
    if personal and getattr(dest, "personal_owner", None) is None:
        return AUDIENCE_WIDER
    holders = await project_grant_holders(db, [*sources, dest_id], vis.organization_id)
    assigned: dict[str, set[str]] = {}
    for row in (await db.execute(
        text(
            "SELECT task_id, lower(assignee) AS who FROM pm_task_assignees"
            " WHERE task_id = ANY(CAST(:ids AS uuid[]))"
        ),
        {"ids": sorted({str(t.id) for t in moved})},
    )).fetchall():
        assigned.setdefault(str(row.task_id), set()).add(str(row.who))
    after_grants = holders.get(dest_id, frozenset())
    narrower = False
    for task in moved:
        keep = assigned.get(str(task.id), set())
        before = holders.get(str(task.project_id), frozenset()) | keep
        after = after_grants | keep
        if after - before:
            return AUDIENCE_WIDER
        narrower = narrower or bool(before - after)
    return AUDIENCE_NARROWER if narrower else AUDIENCE_SAME


async def _destination(db: Any, vis: Any, project_id: str) -> Any:
    # FOR SHARE: a concurrent move of the destination to the top waits for
    # this move (`core.load_visible_project`).
    dest = await load_visible_project(db, vis, project_id, lock_share=True)
    # After the visibility load, so a caller who cannot see the folder still
    # gets 404 and never learns from a 422 that it exists (R5).
    assert_holds_tasks(dest, then="Move into")
    assert_project_open_for_writes(dest)
    return dest


async def _status_proposal(
    db: Any, status_ids: list[str], owner_id: str,
) -> list[dict[str, Any]]:
    """Where each distinct source lane would land, by the EXISTING rule.

    ⚠️ Runs `_REMAP_TARGET_SQL` rather than re-deriving it. The rule is
    name → category → any non-triage lane, and a second copy here would be a
    second answer to the question the move itself asks.
    """
    if not status_ids:
        return []
    rows = (await db.execute(
        text(
            "SELECT old.id AS from_id, old.name AS from_name, "
            "       old.category AS from_category, "
            + _REMAP_TARGET_SQL + " AS to_id "
            "  FROM pm_task_statuses old "
            " WHERE old.id = ANY(CAST(:ids AS uuid[]))"
        ),
        {"ids": status_ids, "owner": owner_id, "triage": TRIAGE_CATEGORY},
    )).fetchall()
    targets = {str(r.to_id) for r in rows if r.to_id}
    names = {}
    if targets:
        names = {
            str(r.id): (r.name, r.category) for r in (await db.execute(
                text(
                    "SELECT id, name, category FROM pm_task_statuses "
                    " WHERE id = ANY(CAST(:ids AS uuid[]))"
                ),
                {"ids": sorted(targets)},
            )).fetchall()
        }
    out = []
    for row in rows:
        to_id = str(row.to_id) if row.to_id else None
        to_name, to_category = names.get(to_id or "", (None, None))
        out.append({
            "from": {
                "id": str(row.from_id),
                "name": row.from_name,
                "category": row.from_category,
            },
            "to": (
                {"id": to_id, "name": to_name, "category": to_category}
                if to_id else None
            ),
        })
    return out


async def _type_proposal(
    db: Any, type_ids: list[str], dest_root: str, organization_id: str | None,
) -> list[dict[str, Any]]:
    """Where each distinct source TYPE would land in the destination root.

    Defers to :func:`remap_one_type`, which `/tasks/{id}/move` also calls. One
    rule, so the narrow path and this one cannot disagree about what a move
    does to a type -- which is exactly the CLAUDE.md section 5 defect a second
    move endpoint could most easily author.
    """
    if not type_ids:
        return []
    names = {
        str(r.id): (r.name, type_label(r, organization_id)) for r in (await db.execute(
            text("SELECT id, name, is_system FROM pm_task_types"
                 " WHERE id = ANY(CAST(:ids AS uuid[]))"),
            {"ids": type_ids},
        )).fetchall()
    }
    out = []
    for type_id in type_ids:
        landing = await remap_one_type(db, type_id=type_id, root_id=dest_root)
        name, label = names.get(type_id, (None, None))
        out.append({
            "from": {"id": type_id, "name": name, "label": label},
            "to": {"id": landing} if landing else None,
        })
    return out


def choose_field_map(
    auto_fields: dict[str, str],
    source_defs: list[dict[str, Any]],
    dest_defs: list[dict[str, Any]],
    hand_map: dict[str, str] | None,
) -> dict[str, str]:
    """The resolved map with the caller's entries laid over it, or a 422."""
    # ⚠️ A caller-supplied entry clears the SAME bar the resolved ones do.
    #
    # `chosen` used to merge `payload.field_map` straight over the resolved
    # map, and `apply_field_map` only ever checks `target in dest_keys`. So a
    # client could post `{"<a number key>": "<a boolean key>"}` and write a
    # value the destination's own coercer refuses — the exact hole closed for
    # `status_map` in the same commit that left this one open.
    src_by_key = {str(d["field_key"]): d for d in source_defs}
    dst_by_key = {str(d["field_key"]): d for d in dest_defs}
    chosen = dict(auto_fields)
    for raw_from, raw_to in (hand_map or {}).items():
        src = src_by_key.get(str(raw_from))
        dst = dst_by_key.get(str(raw_to))
        if src is None or dst is None:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Cannot map {raw_from!r} to {raw_to!r}: one of them is "
                    "not a field of its project."
                ),
            )
        if not compatible(
            str(src["field_type"]), str(dst["field_type"]),
            src.get("options"), dst.get("options"),
        ):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Cannot map {src['name']!r} to {dst['name']!r}: a "
                    f"{src['field_type']} value does not fit a "
                    f"{dst['field_type']} field."
                ),
            )
        chosen[str(raw_from)] = str(raw_to)
    # ⚠️ Two source keys may not share one destination key. The resolved map
    # already obeys this, so only a hand entry can break it. Without the check
    # `apply_field_map` keeps whichever key comes first in each task's JSONB, so
    # the winner differs task by task in one bulk move (H-129). Sorted, so the
    # refusal and its message do not depend on the order the client posted.
    claimed: dict[str, str] = {}
    for src_key, dst_key in sorted(chosen.items()):
        holder = claim_target(claimed, dst_key, src_key)
        if holder is not None:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Cannot map both {holder!r} and {src_key!r} to "
                    f"{dst_key!r}: one destination field takes one source "
                    "field. Pick one."
                ),
            )
    return chosen


async def _plan(
    db: Any, vis: Any, payload: MoveIn, user: Any,
) -> dict[str, Any]:
    """Everything both endpoints need to agree about, computed once.

    The preview returns it. The move applies it. Sharing one function is what
    makes "what you were shown" and "what happened" the same computation rather
    than two that drift apart.
    """
    tasks = await _selection(db, vis, payload.task_ids)
    # ARC-2b: a move OUT of an archived project is refused (409). The
    # destination check is in `_destination`. The preview refuses too.
    for task in tasks:
        await assert_task_project_open(db, task)
    source_project_id = shared_source(tasks)          # D-PM-30
    dest = await _destination(db, vis, payload.destination_project_id)
    dest_id = str(dest.id)

    # 🔴 The guard `tasks.py` has always called on the single-task path, and
    # this one did not until review found it (2026-09-19).
    #
    # `tree.py` filters `personal_owner IS NULL`, so a team task moved into a
    # personal project leaves the company board and every grant holder loses
    # it, with nothing on screen to say why. `load_visible_task` admits a task
    # to its ASSIGNEE, so a caller with no grant on the source project could
    # have done this to MAX_BULK tasks in one call.
    #
    # In `_plan`, so the PREVIEW refuses it too — a card must not offer a move
    # the apply would reject.
    for task in tasks:
        await assert_move_keeps_privacy(db, task, dest_id)
    # WS-64 OP-8 (D-OP-14). Each named task needs the member's move
    # authority, in the preview too, so a card never offers a refused move.
    # A task already in the destination does not move, so it is not checked.
    for task in tasks:
        if str(task.project_id) != dest_id:
            await assert_may_move_task(db, user, task)

    # D-PM-38 decision 4 — the descendants a move WITH its subtasks would
    # take, for the dialog's "Include N subtasks" box. Every depth, and not
    # the ones the selection already names. `hidden` is how many the member
    # cannot see: the apply refuses those (409), so the card says so first.
    selected = {str(t.id) for t in tasks}
    descendants: dict[str, Any] = {}
    for task in tasks:
        for row in await load_subtree(db, vis, str(task.id)):
            if str(row.id) not in selected:
                descendants.setdefault(str(row.id), row)
    #: The descendants the apply will move, when the member asked for them.
    #: They join the drop report, the required-field check, the types and the
    #: tags below, so the card shows what THEY cost too (D-PM-29, review of
    #: #493). Only the visible ones: a hidden one refuses the move anyway.
    carried = [
        row for row in descendants.values()
        if payload.include_subtasks and row.visible
        and str(row.project_id) != dest_id
    ]
    #: D62 for each carried subtask (review of #493). The apply refuses them
    #: through `move_task_in`, so the preview names them first: the card
    #: then holds Move and says which subtask, and why.
    privacy_refused = await subtree_privacy_refusals(db, carried, dest_id)
    #: WS-MCP SW-18a. A signed agent moves no work out of a reviewed project,
    #: the named tasks and each carried subtask alike. In `_plan`, so the
    #: preview refuses it too, by the rule above.
    await refuse_agent_move_out(db, user, [*tasks, *carried], dest_id)
    #: WS-55 MCP-G1, fix round 1. For an agent only: the audience of every
    #: task that the move takes, the named ones and the carried ones.
    audience = (
        await _move_audience(
            db, vis,
            [*(t for t in tasks if str(t.project_id) != dest_id), *carried], dest,
        )
        if getattr(user, "agent", None) is not None else None
    )

    source_root = str(tasks[0].root_project_id)
    dest_root = await root_project_id(db, dest_id)
    source_home = await status_owner_id(db, source_project_id)
    dest_home = await status_owner_id(db, dest_id)

    statuses = (
        await _status_proposal(
            db, sorted({str(t.status_id) for t in tasks if t.status_id}), dest_home,
        )
        if dest_home != source_home else []
    )

    source_defs = await load_definitions(db, source_root)
    dest_defs = await load_definitions(db, dest_root)
    auto_fields, orphan_defs = resolve_field_map(source_defs, dest_defs)
    chosen = choose_field_map(
        auto_fields, source_defs, dest_defs, payload.field_map,
    )
    dest_keys = frozenset(str(d["field_key"]) for d in dest_defs)

    # What each task would actually lose, which is NOT the same as the orphan
    # DEFINITIONS: a field with no home costs nothing on a task that never
    # filled it in, and warning about that would be a warning about nothing.
    drops: dict[str, Any] = {}
    #: Each task's values AS THEY WOULD LAND, computed once and read twice —
    #: by the drop report and by the required-field check.
    landed_by_task: list[dict[str, Any]] = []
    # ⚠️ Only when the ROOT changes. `custom_fields` is untouched otherwise, so
    # computing drops for a same-root move made the endpoint demand
    # `accept_drops`, label the button "Move and drop", and then report a loss
    # that never happened — for a stale JSONB key from a deleted field.
    for task in tasks if dest_root != source_root else []:
        landed, dropped = apply_field_map(
            from_jsonb(task.custom_fields), chosen, dest_keys,
        )
        landed_by_task.append(landed)
        for key, value in dropped.items():
            drops.setdefault(key, []).append({
                "task_id": str(task.id),
                "task_number": task.task_number,
                "value": value,
            })

    # D-PM-38 — each carried subtask lands by the map of ITS OWN root: the
    # member's map for the selection's root, the automatic one for another.
    # The apply hands the same map to `move_task_in`, so the card and the
    # write agree, and a subtask's loss is gated by `accept_drops` like any.
    subtree_maps: dict[str, dict[str, str]] = {}
    for row in carried:
        row_root = str(row.root_project_id)
        if row_root == dest_root:
            continue
        if row_root not in subtree_maps:
            subtree_maps[row_root] = (
                chosen if row_root == source_root
                else resolve_field_map(
                    await load_definitions(db, row_root), dest_defs,
                )[0]
            )
        landed, dropped = apply_field_map(
            from_jsonb(row.custom_fields), subtree_maps[row_root], dest_keys,
        )
        landed_by_task.append(landed)
        for key, value in dropped.items():
            drops.setdefault(key, []).append({
                "task_id": str(row.id),
                "task_number": row.task_number,
                "value": value,
            })

    type_ids = {str(t.type_id) for t in tasks if t.type_id} if dest_root != source_root else set()
    type_ids |= {
        str(r.type_id) for r in carried
        if r.type_id and str(r.root_project_id) != dest_root
    }
    types = (
        await _type_proposal(db, sorted(type_ids), dest_root, vis.organization_id)
        if type_ids else []
    )

    # Tags ride the row as NAMES, so they always survive the move. What may not
    # survive is their registry entry, and with it the colour. Reported, never
    # auto-created (section 9.13.5).
    tag_names = sorted({
        tag for t in [*tasks, *carried] for tag in (getattr(t, "tags", None) or [])
    })
    unregistered: list[str] = []
    if tag_names and (dest_root != source_root or carried):
        # ⚠️ `vocabulary_scope()`, not `project_id = :root`. A tag may be
        # ORG-WIDE (`project_id IS NULL`, migration 175), and the narrow read
        # reported every one of them as unregistered — telling the member a
        # tag they can see in the destination "is not a tag" there.
        known = {
            str(r.name).lower() for r in (await db.execute(
                text(f"SELECT name FROM pm_tags WHERE {vocabulary_scope()}"),
                {"root": dest_root},
            )).fetchall()
        }
        unregistered = [tag for tag in tag_names if tag.lower() not in known]

    # P1 — the destination's REQUIRED fields the selection does not satisfy.
    # `tasks.py` refuses a single move without them (migration 192), so
    # omitting the check here let the bulk path land tasks the narrow path
    # rejects. Reported by the preview AND enforced by the apply.
    # ⚠️ `_is_blank`, not a hand-rolled emptiness test.
    #
    # The first version used `in (None, "")`, which calls `"   "` and `[]`
    # PRESENT while `assert_required_fields_present` calls them blank. So the
    # bulk path would have landed a task the single-task path refuses — which
    # is the very disagreement this check was added to close. One predicate,
    # imported from the module that owns it.
    #
    # Computed from `landed_by_task`, which the drop loop already built: the
    # first version re-ran `apply_field_map` once per (required field x task),
    # i.e. 20000 times for a 500-task move into a root with 40 required fields.
    required_missing: list[str] = []
    if landed_by_task:
        for definition in (d for d in dest_defs if d.get("required")):
            key = str(definition["field_key"])
            if any(_is_blank(landed.get(key)) for landed in landed_by_task):
                required_missing.append(str(definition.get("name") or key))

    # 🔴 The destination's OWN lanes, returned with the plan.
    #
    # Without them the card's per-row override was a shipped no-op: the page
    # could only supply the SELECTED project's statuses, and the destination
    # is never the selected project (moving there is refused as "already
    # there"). So every dropdown rendered exactly one option — the automatic
    # landing — and D-PM-31's "adjustable" was unreachable. Found by review,
    # 2026-09-19.
    dest_lanes = [
        {"id": str(r.id), "name": r.name, "category": r.category}
        for r in (await db.execute(
            text(
                "SELECT id, name, category FROM pm_task_statuses "
                " WHERE project_id = CAST(:owner AS uuid) "
                " ORDER BY " + status_order_sql()
            ),
            {"owner": dest_home},
        )).fetchall()
    ]

    return {
        "tasks": tasks,
        "descendants": list(descendants.values()),
        "subtasks": {
            "count": sum(1 for r in descendants.values() if r.visible),
            # ⚠️ Only when the member asked to take the subtasks. The count
            # says hidden tasks EXIST, so it appears only where it changes
            # what the act does: the move then refuses (review of #493).
            "hidden": (
                sum(1 for r in descendants.values() if not r.visible)
                if payload.include_subtasks else 0
            ),
            "refused": privacy_refused,
        },
        "required_missing": required_missing,
        "destination_statuses": dest_lanes,
        "source_project_id": source_project_id,
        "destination_project_id": dest_id,
        "source_root_id": source_root,
        "destination_root_id": dest_root,
        "crosses_status_set": dest_home != source_home,
        "crosses_root": dest_root != source_root,
        "statuses": statuses,
        "field_map": chosen,
        "orphan_fields": [
            {
                "field_key": d["field_key"],
                "name": d["name"],
                "field_type": d["field_type"],
            }
            for d in orphan_defs
        ],
        "drops": drops,
        "types": types,
        "tags": {"carried": tag_names, "unregistered": unregistered},
        "subtree_maps": subtree_maps,
        "audience": audience,
        "dest_keys": dest_keys,
        "dest_defs": dest_defs,
        "dest_home": dest_home,
    }


async def _public(db: Any, vis: Any, plan: dict[str, Any]) -> dict[str, Any]:
    """The plan minus the rows and the internals the wire has no use for.

    Task 6656 (``project_management_app.md`` §14.9, row HP-3b, B4). A root
    that the caller cannot see goes out as null, with its flag true. The apply
    reads :func:`_plan`, so it keeps the real ids.
    """
    public = {
        key: value for key, value in plan.items()
        if key not in {
            "tasks", "dest_keys", "dest_defs", "dest_home", "descendants",
            "subtree_maps",
        }
    }
    public["task_count"] = len(plan["tasks"])
    roots = {public["source_root_id"], public["destination_root_id"]}
    hidden = roots - await visible_parent_ids(db, vis, roots)
    for end in ("source", "destination"):
        public[f"{end}_root_hidden"] = public[f"{end}_root_id"] in hidden
        if public[f"{end}_root_hidden"]:
            public[f"{end}_root_id"] = None
    return public


@router.post("/tasks/move/preview")
async def preview_move(
    payload: MoveIn, user: UserContext = Depends(get_current_user),
) -> dict:
    """What the move would do. **Writes nothing.**

    Every refusal the real move makes is made here too -- one source project, a
    visible destination, not a folder -- so the card cannot offer a move that
    the apply would then reject.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        return await _public(db, vis, await _plan(db, vis, payload, user))


def _refuse_unless_agreed(plan: dict[str, Any], payload: MoveIn) -> None:
    """Every refusal that depends on what the member was SHOWN.

    Lifted out of :func:`move_tasks` because the endpoint's complexity is
    almost entirely these three, and a reader looking for what the move DOES
    should not wade through what it refuses first.
    """
    if plan["source_project_id"] == plan["destination_project_id"]:
        raise HTTPException(
            status_code=422, detail="Those tasks are already there.",
        )
    if plan["required_missing"]:
        raise HTTPException(
            status_code=422,
            detail=(
                "The destination requires "
                + ", ".join(plan["required_missing"])
                + ", which these tasks do not carry. Fill them in first."
            ),
        )
    # D-PM-29. A caller cannot lose a value by omitting a flag it never knew
    # about, so the refusal names the keys and the remedy.
    if plan["drops"] and not payload.accept_drops:
        raise HTTPException(
            status_code=422,
            detail=(
                "This move drops values with no field in the destination: "
                + ", ".join(sorted(plan["drops"]))
                + ". Send accept_drops to confirm."
            ),
        )
    # ⚠️ Bound to the plan the member saw. A bare `accept_drops` is a yes to a
    # question asked earlier; if a field was deleted in between, the drop set
    # grows and a stale yes would accept the extra loss too.
    if payload.accepted_drops is not None:
        unexpected = sorted(set(plan["drops"]) - set(payload.accepted_drops))
        if unexpected:
            raise HTTPException(
                status_code=409,
                detail=(
                    "The destination changed since you looked. This would now "
                    "also drop " + ", ".join(unexpected)
                    + ". Open the move again to see what it costs."
                ),
            )


#: WS-55 MCP-G1 (spec ``external_agent_access.md`` §9.2). The 422 of a signed
#: agent move that sends no ``accepted_drops``. The edge sends the drops that
#: its preview showed, so a move that would drop more gets the 409 below. A
#: bare ``accept_drops`` is a yes to a question that the agent never saw.
AGENT_MOVE_NEEDS_DROPS = (
    "An agent move sends accepted_drops, the drops that its preview showed."
)


@router.post("/tasks/move")
@transient_as_409
async def move_tasks(
    payload: MoveIn, user: UserContext = Depends(get_current_user),
) -> dict:
    """Move the selection, with the mapping the member agreed to.

    **One transaction.** A half-moved selection is worse than a half-applied
    bulk edit, because the tasks are then in two projects and nobody can tell
    which half landed. ``bulk.py`` makes the same argument for the same reason.

    WS-55 MCP-G1. A signed agent move must send ``accepted_drops``
    (:data:`AGENT_MOVE_NEEDS_DROPS`). Fix round 1: a signed agent move whose
    audience is wider (:func:`_move_audience`) gets 403
    :data:`AGENT_AUDIENCE_WIDENS`. A member's move is unchanged.
    """
    if getattr(user, "agent", None) is not None and payload.accepted_drops is None:
        raise HTTPException(status_code=422, detail=AGENT_MOVE_NEEDS_DROPS)
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        plan = await _plan(db, vis, payload, user)
        # SW-16b: each task of the move is inside the write fence. After
        # `_plan`, which loads each one through the visibility seam.
        await check_task(db, user, *payload.task_ids)
        # WS-55 MCP-G1, fix round 1. An agent never widens who sees a task.
        # Before any write, and before the drops: the member makes this move.
        # Fail closed: an agent moves only on a KNOWN same or narrower
        # audience. A member's plan has no audience, and nothing changes.
        is_agent = getattr(user, "agent", None) is not None
        if is_agent and plan.get("audience") not in (AUDIENCE_SAME, AUDIENCE_NARROWER):
            raise HTTPException(status_code=403, detail={
                "error": AGENT_AUDIENCE_WIDENS,
                "message": "This move shows the tasks to people who cannot see "
                           "them now. An agent never widens who sees a task, so "
                           "a member makes this move in the app.",
            })

        _refuse_unless_agreed(plan, payload)
        # Before any write: a hidden descendant refuses the whole move (409),
        # because moving the rest would split the tree unseen.
        subtree = (
            movable_subtree(plan["descendants"]) if payload.include_subtasks
            else []
        )
        # D62 for a carried subtask, named, before any write.
        if subtree and plan["subtasks"]["refused"]:
            raise HTTPException(
                status_code=422, detail=plan["subtasks"]["refused"][0]["reason"],
            )

        # Every destination lane's category, so the completion correction
        # above has the one fact it needs without a second read.
        category_of: dict[str, str] = {
            str(lane["id"]): str(lane["category"])
            for lane in plan["destination_statuses"]
        }
        status_to = {
            str(row["from"]["id"]): str(row["to"]["id"])
            for row in plan["statuses"] if row["to"]
        }
        # The member's answer wins over the automatic one, and the automatic one
        # covers what the card did not -- `remap_task_statuses` orders it this
        # way so a card built from stale counts cannot leave a task behind.
        # 🔴 A caller-supplied landing is validated against the destination's
        # tree before it is trusted. `pm_tasks.status_id` has an FK, so any
        # real uuid passes it — including another department's lane, and
        # (because RI runs with RLS bypassed) another TENANT's. `admin.py`
        # validates its caller-supplied mapping the same way; this endpoint
        # did not until review found it.
        for source_id, wanted in (payload.status_map or {}).items():
            # ⚠️ The status HOME, not the destination ROOT. Since migration 196
            # a subproject may own its lanes, so the two differ — and the root
            # is wrong in both directions: it refuses every lane the card just
            # offered (those come from `dest_home`), and it accepts a root lane
            # the destination board does not render. `core.py` states this rule
            # for this exact call. My first fix read the root and disagreed
            # with the lane list four functions above it.
            await require_status_in_project(db, plan["dest_home"], str(wanted))
            status_to[str(source_id)] = str(wanted)
        type_to = {
            str(row["from"]["id"]): (row["to"]["id"] if row["to"] else None)
            for row in plan["types"]
        }

        moved: list[str] = []
        for task in plan["tasks"]:
            values: dict[str, Any] = {"project_id": plan["destination_project_id"]}

            landing_category: str | None = None
            if plan["crosses_status_set"]:
                landing = status_to.get(str(task.status_id))
                landing_category = category_of.get(str(landing or ""))
                if not landing:
                    raise HTTPException(
                        status_code=422,
                        detail=(
                            f"The destination has no status for #{task.task_number}, "
                            "so there is nowhere for it to land."
                        ),
                    )
                values["status_id"] = landing
            # WS-MCP SW-18a. A signed agent's move never skips the review:
            # no landing in done of a project that needs review. `_plan`
            # already refused a waiting task and a move out of a reviewed
            # project. A member's move is unchanged.
            await refuse_agent_move(db, user, task, plan["destination_project_id"],
                                    landing_category)

            dropped: dict[str, Any] = {}
            if plan["crosses_root"]:
                # The ONE landing seam (`landing.py`), shared with the narrow
                # route: the map, then the required check on the values as
                # they LAND. `required_missing` above is the preview's
                # answer; this is the one that refuses, so the two cannot
                # drift — and the two routes cannot either.
                landed, dropped = await land_custom_fields(
                    db, vis, task,
                    dest_root=plan["destination_root_id"],
                    field_map=plan["field_map"],
                    dest_defs=plan["dest_defs"],
                )
                values["custom_fields"] = landed
                values["root_project_id"] = plan["destination_root_id"]
                # The number belongs to the old root's sequence and would
                # collide in the new one. `tasks.py` takes the same decision,
                # and records the old number for the same reason: a human id
                # changing with no trace breaks every comment that cites it.
                values["task_number"] = await next_task_number(
                    db, plan["destination_root_id"],
                )
                if task.type_id:
                    values["type_id"] = type_to.get(str(task.type_id))
                # WS-39 WM-5. A type that lands as no epic clears the Goal.
                await drop_lost_goal(db, task, values, dropped)

            old_number = task.task_number
            lost_type = (
                plan["crosses_root"]
                and task.type_id
                and not type_to.get(str(task.type_id))
            )
            # ⚠️ **NOT `apply_status_transition`, and the reason is exact.**
            # That helper resolves the lane's owner from `task.project_id` —
            # the task's OWN project, which inside this loop is still the
            # SOURCE, because nothing has been written yet. Every lane here
            # belongs to the DESTINATION's set, so it refused each one with
            # "That status does not belong to this project" and rolled the
            # whole move back. It was the only case that sets a landing, so
            # the fix broke the entire feature. Found by review, 2026-09-19.
            #
            # It also spawns a recurrence successor on a close, which would
            # mint fifty tasks nobody asked for out of one bulk move.
            #
            # `remap_task_statuses` is the precedent for a BULK remap and it
            # does neither: it writes the lane and corrects completion from
            # the lane's CATEGORY. Same rule here, one task at a time.
            values.update(completion_correction(task, landing_category))

            await update_row(db, "pm_tasks", str(task.id), values)

            await record_drops(
                db, task_id=str(task.id), dropped=dropped, by=actor(user),
            )
            if lost_type:
                await record_activity(
                    db, activity_type="system", created_by=actor(user),
                    task_id=str(task.id),
                    body=(
                        "Task type cleared on move: the destination has no "
                        "type of that name"
                    ),
                    meta={"cleared_type_id": str(task.type_id)},
                )
            await record_activity(
                db, activity_type="system", created_by=actor(user),
                task_id=str(task.id),
                body=(
                    f"Moved to another project; was #{old_number}"
                    if plan["crosses_root"] else "Moved to another project"
                ),
            )
            moved.append(str(task.id))

        # WS-MCP SW-18e (task 5932). The loop above writes `status_id` with no
        # `apply_status_transition`, so a wait that a new status set leaves
        # out of its review lane ends here, with its bells. The carried
        # subtasks below go through `move_task_in`, which does the same. One
        # read of the waits only, when no set is crossed: each lane holds.
        await end_waits_out_of_lane(db, moved)

        # ── The subtree (D-PM-38 decision 4), in the SAME transaction ───────
        #
        # Through the narrow seam, one task at a time, because each
        # descendant may sit in its own project and its own status set: the
        # member's `status_map` names the SELECTION's lanes and means nothing
        # for a lane of another set. Each gets the D62 refusal, the rule's
        # remap, the required-field check and its drop record. A refusal on
        # any one rolls the whole move back: no split tree.
        dest_id = plan["destination_project_id"]
        carried: list[str] = []
        crosses_root = bool(plan["crosses_root"])
        for child in subtree:
            if str(child.project_id) == dest_id:
                continue
            taken = await move_task_in(
                db, vis, child, MoveTask(project_id=dest_id), by=actor(user),
                # Carried by the checked selection (D-OP-14).
                user=None,
                field_map=plan["subtree_maps"].get(str(child.root_project_id)),
            )
            crosses_root = crosses_root or taken["crosses_root"]
            carried.append(str(child.id))
        # WS-39 SP-1. A task that left the node of its open cycle leaves it.
        await detach_moved_tasks(db, [*moved, *carried], by=actor(user))
        home = await finished_home(db, vis, [*moved, *carried])

    for task_id in [*moved, *carried]:
        await emit("pm.task.moved", {"task_id": task_id})
    answer: dict[str, Any] = {
        "moved": len(moved),
        "task_ids": moved,
        "destination_project_id": plan["destination_project_id"],
        "dropped_fields": sorted(plan["drops"]),
        # Task 6656 (B7). Undo reads it, because two hidden roots are both null.
        "crosses_root": crosses_root,
    }
    if payload.include_subtasks:
        answer["subtasks_moved"] = len(carried)
        answer["subtask_ids"] = carried
    if home is not None:
        # §9.8.5. The client offers to reopen the project. Additive (R6).
        answer["finished_project"] = home
    return answer
