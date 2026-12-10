"""Projects · dependencies and subtasks, made reachable (WS-27p).

Spec: ``project-docs/specs/project_management_app.md`` §11.2 item 8, §11.14.

    GET /projects/tasks/{task_id}/relations   → subtasks + links, both directions,
                                                and the report count (SF-4)

*"`pm_task_links` and `parent_task_id` both exist, unreachable from the board.
Data with no surface is a promise the product does not keep."*

**Both halves were genuinely unreachable, and for different reasons.** Links
could be created and deleted since WS-27a but never LISTED — `get_task` returns
a `links` *count* and nothing else, so no client could draw one. Subtasks could
be created from the panel but never listed either: `?parent_task_id=` exists on
the list endpoint and nothing called it.

**No migration.** The tables have been right since 146; what was missing was a
way to read them and one rule nobody had written down.

**That rule: `blocks` may not form a cycle.** `assert_no_task_cycle` has guarded
`parent_task_id` since WS-27a, and the same hazard sat unguarded on links — A
blocks B blocks C blocks A is a deadlock no human can resolve by finishing
something, and any "is this blocked" walk over it does not terminate.

**Blocked-ness is DERIVED and SHOWN, never enforced.** A task is blocked when
something that blocks it is still open. Refusing to close a blocked task is the
obvious next step and is deliberately not taken: dependencies in a real
workspace are frequently approximate, and a tool that will not let somebody
finish work they have finished is a tool they route around — after which the
links stop being maintained and the feature is worse than absent.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException
from gateway.routes.projects.core import (
    CLOSING_CATEGORIES,
    MAX_DEPTH,
    _tenant_session,
    actor,
    load_visible_task,
    record_activity,
    resolve_visibility,
    router,
    task_visibility_clause,
    touch_task,
    wire,
)
from gateway.routes.projects.filters import AGENT_RUN_OPEN_STATUSES, connection_gone_sql
from sqlalchemy import text

LINK_TYPES: tuple[str, ...] = ("blocks", "relates_to", "duplicates", "affects")

#: The link types that carry a note (SW-25). The note is agent text at times,
#: so every reader of it fences it as untrusted.
NOTE_TYPES: tuple[str, ...] = ("affects", "relates_to")
#: The longest note, in characters. The column has the same CHECK (554).
MAX_NOTE_CHARS = 500

#: The only link type with a direction that means anything to scheduling, and so
#: the only one a cycle can deadlock. `relates_to` and `duplicates` are
#: associations — a cycle in them is redundant, not harmful, and refusing one
#: would be a rule with no failure to prevent.
DIRECTED_TYPES: tuple[str, ...] = ("blocks",)


def blocked_by_open(blockers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Of the tasks blocking this one, those that are still open.

    Pure, and separate from the query, because "blocked" is a derived word this
    app now shows in three places and it must mean the same thing in all of
    them: a blocker that is `done` or `cancelled` no longer blocks anything.
    """
    return [b for b in blockers if b.get("category") not in CLOSING_CATEGORIES]


def subtask_progress(children: list[dict[str, Any]]) -> dict[str, int]:
    """``{done, total}`` for a set of subtasks.

    Counted from the child's status CATEGORY rather than from `completed_at`,
    for the same reason everything else in this app keys off the category: a
    project can name its finished lane anything, and `cancelled` counts as
    resolved even though nothing was completed.
    """
    total = len(children)
    done = sum(1 for c in children if c.get("category") in CLOSING_CATEGORIES)
    return {"done": done, "total": total}


def canonical_task_id(value: Any) -> str:
    """The one text form of a task id.

    Postgres casts ``A1B2...`` and ``a1b2...`` to one uuid, and a comparison of
    text sees two tasks. So an id from a path or a body passes through this
    before any comparison with an id that the database gave back (SW-16a).
    """
    try:
        return str(UUID(str(value)))
    except ValueError:
        return str(value).lower()


#: One ``blocks`` writer at a time in one organization. The org is the one that
#: the session is bound to, never a value from the request.
_BLOCK_GRAPH_LOCK_SQL = (
    "SELECT pg_advisory_xact_lock(hashtextextended('pm_task_links:blocks:' "
    "|| COALESCE(current_setting('app.tenant_id', true), ''), 0))"
)


async def lock_block_graph(db: Any) -> None:
    """Hold the ``blocks`` graph of this organization to the end of the transaction.

    The loop check reads the graph and the caller then writes it. Without the
    lock, "A blocks B" and "B blocks A" can both pass the check and both land,
    and ``my_work`` then skips both tasks with no error. A transaction-level
    lock is safe under transaction pooling. ⚠️ Take it before any row lock of
    the transaction, so that one lock order holds.
    """
    await db.execute(text(_BLOCK_GRAPH_LOCK_SQL))


async def assert_no_block_cycle(db: Any, source_id: str, target_id: str) -> None:
    """Refuse a ``blocks`` link that would close a loop.

    Every writer of a ``blocks`` edge calls this, so the lock lives here. The
    caller writes the edge in the SAME transaction, and the lock holds until
    that transaction ends.

    Walks forward from the proposed target: if the chain of things *it* blocks
    ever reaches the source, the new link would complete a cycle.

    The same hazard `assert_no_task_cycle` guards on `parent_task_id`, and it
    was unguarded here — A blocks B blocks C blocks A is a deadlock no human can
    resolve by finishing something, and every walk over it runs forever.

    Bounded by `MAX_DEPTH` like its sibling: a chain longer than that is already
    a chain nobody is reading, and an unbounded walk over data somebody can
    create is a denial-of-service surface rather than a thorough check.
    """
    source, target = canonical_task_id(source_id), canonical_task_id(target_id)
    if source == target:
        raise HTTPException(
            status_code=422, detail="A task cannot block itself.",
        )
    await lock_block_graph(db)
    frontier = {target}
    seen: set[str] = set()
    for _ in range(MAX_DEPTH):
        if not frontier:
            return
        if source in frontier:
            raise HTTPException(
                status_code=422,
                detail="That link would make a loop: this task already depends "
                       "on the one you are blocking, so neither could ever "
                       "start.",
            )
        seen |= frontier
        rows = (await db.execute(
            text(
                "SELECT target_task_id FROM pm_task_links "
                " WHERE link_type = 'blocks' "
                "   AND source_task_id = ANY(CAST(:ids AS uuid[]))"
            ),
            {"ids": sorted(frontier)},
        )).fetchall()
        frontier = {str(r.target_task_id) for r in rows} - seen
    raise HTTPException(
        status_code=422,
        detail="This dependency chain is longer than the supported maximum.",
    )


async def insert_task_link_row(
    db: Any, source_id: str, target_id: str, link_type: str, *, by: str,
    note: str | None = None,
) -> tuple[str, bool]:
    """Write one task link inside the caller's transaction.

    Returns ``(id, news)``. ``news`` is true when the row is new, or when its
    note changed (SW-25), so the caller sends the bell for a note once.

    The ONE insert of ``pm_task_links``. ``POST /tasks/{id}/links`` calls it
    after its checks, and so do the links from text (TR-5, ``text_links.py``).
    A new row writes the ``link`` activity on the source and bumps the target,
    because a link is readable from both ends. A link that is already there
    changes nothing: no activity and no bump, so a repeated add cannot stale
    the ``expected_version`` that another writer holds (SW-16a). A repeated
    add with a NEW note replaces the note and clears ``note_read_at``, so the
    holder reads the new text. It writes no activity either. The caller has
    checked that both tasks are visible, and the cycle rule for ``blocks``.
    """
    before = (await db.execute(
        text(
            "SELECT note FROM pm_task_links "
            " WHERE source_task_id = CAST(:src AS uuid) "
            "   AND target_task_id = CAST(:tgt AS uuid) AND link_type = :kind"
        ),
        {"src": source_id, "tgt": target_id, "kind": link_type},
    )).fetchone()
    row = (await db.execute(
        text(
            "INSERT INTO pm_task_links "
            "(source_task_id, target_task_id, link_type, created_by, note) "
            "VALUES (CAST(:src AS uuid), CAST(:tgt AS uuid), :kind, :who, :note) "
            "ON CONFLICT (source_task_id, target_task_id, link_type) "
            "DO UPDATE SET link_type = EXCLUDED.link_type, "
            "  note = COALESCE(EXCLUDED.note, pm_task_links.note), "
            "  note_read_at = CASE WHEN EXCLUDED.note IS NOT NULL "
            "    AND EXCLUDED.note IS DISTINCT FROM pm_task_links.note "
            "    THEN NULL ELSE pm_task_links.note_read_at END "
            # `xmax = 0` is true for a row this statement inserted, and false
            # for a row that the conflict arm found.
            "RETURNING id, (xmax = 0) AS inserted"
        ),
        {"src": source_id, "tgt": target_id, "kind": link_type, "who": by,
         "note": note},
    )).fetchone()
    changed = note is not None and (
        before is None or getattr(before, "note", None) != note)
    if not row.inserted:
        return str(row.id), changed
    await record_activity(
        db, activity_type="link", created_by=by, task_id=source_id,
        meta={"target": target_id, "type": link_type},
    )
    # WS-27ae / P-27 — the activity above bumps the SOURCE. A link is
    # readable from both ends (`attach_relation_counts` draws "blocked" on
    # the target), so the target changed too and a delta client watching
    # only the blocked task would otherwise never learn it is blocked.
    await touch_task(db, target_id)
    return str(row.id), True


async def insert_task_link(
    db: Any, source_id: str, target_id: str, link_type: str, *, by: str,
    note: str | None = None,
) -> str:
    """:func:`insert_task_link_row`, and only the id of the link."""
    return (await insert_task_link_row(
        db, source_id, target_id, link_type, by=by, note=note))[0]


#: The delete of a link that a caller removes. The path may name either end.
#: ``merge.py`` has one more delete, for a link that a merge makes redundant.
_DELETE_LINK_SQL = (
    "DELETE FROM pm_task_links WHERE id = CAST(:lid AS uuid) "
    "AND (source_task_id = CAST(:tid AS uuid) "
    "     OR target_task_id = CAST(:tid AS uuid)) "
    "{far_end}"
    "RETURNING id, source_task_id, target_task_id, link_type"
)

#: The far end of the link, inside the reach of a signed agent. In the DELETE
#: itself, so no read can go stale before the write.
_FAR_END_VISIBLE_SQL = (
    "AND EXISTS (SELECT 1 FROM pm_tasks t WHERE t.id = "
    "CASE WHEN pm_task_links.source_task_id = CAST(:tid AS uuid) "
    "     THEN pm_task_links.target_task_id "
    "     ELSE pm_task_links.source_task_id END "
    "AND {visible}) "
)

#: The timeline line of a removal. This text names no task, because the reader
#: of one end may not see the other end. ``meta.target`` does hold the other
#: task: :func:`drop_unseen_link_targets` takes it out of each read for a
#: reader who cannot see that task.
LINK_REMOVED_BODY = "Removed a link"


async def delete_task_link(
    db: Any, task_id: str, link_id: str, *, by: str,
    far_end_vis: Any | None = None,
) -> bool:
    """Remove one task link inside the caller's transaction. True when it went.

    ``DELETE /tasks/{id}/links/{link_id}`` calls it after it has checked that
    the caller sees ``task_id``. A signed agent passes ``far_end_vis``: its
    reach must hold the other end too, as ``create_link`` requires. A link
    that leaves its pin then matches no row, so the agent reads the answer of
    a missing link and nothing is written. A person passes nothing, and the
    end that they see is enough.

    A removal writes one ``link`` activity on EACH end, and each activity bumps
    its task. ``meta.link_action`` says that the link went, ``meta.target`` is
    the other task and ``meta.direction`` is the side of this task. Without
    the row, an agent removes "A1 blocks A2", A2 becomes startable, and nobody
    can see who did it (SW-16a).
    """
    far_end = (
        _FAR_END_VISIBLE_SQL.format(visible=task_visibility_clause(far_end_vis))
        if far_end_vis is not None else ""
    )
    row = (await db.execute(
        text(_DELETE_LINK_SQL.format(far_end=far_end)),
        {
            "lid": link_id, "tid": task_id,
            **(far_end_vis.params if far_end_vis is not None else {}),
        },
    )).fetchone()
    if row is None:
        return False
    source, target = str(row.source_task_id), str(row.target_task_id)
    # In id order, as `touch_task` writes them, so that two removals over the
    # same pair of tasks take their row locks in one order.
    for here, other, direction in sorted((
        (source, target, "outgoing"), (target, source, "incoming"),
    )):
        await record_activity(
            db, activity_type="link", created_by=by, task_id=here,
            body=LINK_REMOVED_BODY,
            meta={
                "target": other, "type": row.link_type,
                "direction": direction, "link_action": "removed",
            },
        )
    return True


#: One link of a task, with its ends and its type (SW-16b). ``{far_end}`` is
#: :data:`_FAR_END_VISIBLE_SQL` or empty, as for :data:`_DELETE_LINK_SQL`.
_READ_LINK_SQL = (
    "SELECT id, source_task_id, target_task_id, link_type FROM pm_task_links "
    "WHERE id = CAST(:lid AS uuid) "
    "AND (source_task_id = CAST(:tid AS uuid) "
    "     OR target_task_id = CAST(:tid AS uuid)) "
    "{far_end}"
)


async def read_task_link(
    db: Any, task_id: str, link_id: str, *, far_end_vis: Any | None = None,
) -> Any | None:
    """One link of *task_id*, or ``None`` (SW-16b). It reads the row that
    :func:`delete_task_link` would remove, with the same far-end rule. So a
    link whose far end the caller cannot see reads as no link, and the route
    still answers 404. It writes nothing."""
    far_end = (
        _FAR_END_VISIBLE_SQL.format(visible=task_visibility_clause(far_end_vis))
        if far_end_vis is not None else ""
    )
    return (await db.execute(
        text(_READ_LINK_SQL.format(far_end=far_end)),
        {
            "lid": link_id, "tid": task_id,
            **(far_end_vis.params if far_end_vis is not None else {}),
        },
    )).fetchone()


async def drop_unseen_link_targets(
    db: Any, vis: Any, activities: list[dict[str, Any]],
) -> None:
    """Take ``meta.target`` out of each ``link`` row whose task the reader cannot see.

    A timeline read checks only the task that it names. A ``link`` row of that
    task holds the id of the other task, so without this a pinned agent reads
    the id of a task that ``get_task`` hides. One query over the page. The
    stored row keeps ``target``, for a reader who can see both ends.
    """
    def target_of(row: dict[str, Any]) -> Any:
        meta = row.get("meta")
        if row.get("type") != "link" or not isinstance(meta, dict):
            return None
        return meta.get("target")

    wanted = sorted({
        canonical_task_id(target) for row in activities
        if (target := target_of(row)) and _is_uuid(target)
    })
    if not wanted:
        visible: set[str] = set()
    else:
        visible = {str(r.id) for r in (await db.execute(
            text(
                "SELECT t.id FROM pm_tasks t "
                "WHERE t.id = ANY(CAST(:target_ids AS uuid[])) "
                f"AND {task_visibility_clause(vis)}"
            ),
            {"target_ids": wanted, **vis.params},
        )).fetchall()}
    for row in activities:
        target = target_of(row)
        if target and canonical_task_id(target) not in visible:
            row["meta"] = {k: v for k, v in row["meta"].items() if k != "target"}


def _is_uuid(value: Any) -> bool:
    try:
        UUID(str(value))
    except ValueError:
        return False
    return True


#: The most steps of a walk back to a reporter. `similar.MAX_HOPS` is this
#: number, so the redirect of SF-2 and the count walk the same distance.
REPORT_HOPS = 5

#: The duplicate rulings of the org: a capture that a person ruled a
#: duplicate, and that no merge moved, points at its original. SF-2 reads
#: this set of the WHOLE org once for each statement (``POINTER_EDGES_SQL``).
#: The report count does not: its ruling arm (:data:`_RULING_STEP_SQL`) reads
#: only the rulings of one step, by ``idx_pm_intake_duplicate_of`` (SF-4c).
_RULING_EDGES_SQL = (
    "SELECT i.task_id, i.duplicate_of_task_id FROM pm_intake i "
    "JOIN pm_tasks t ON t.id = i.task_id "
    "WHERE i.organization_id = CAST(:vis_org AS uuid) AND i.status = 'duplicate' "
    "AND i.duplicate_of_task_id IS NOT NULL AND t.archived_at IS NOT NULL "
    "AND t.merged_into_task_id IS NULL"
)

#: WS-SF SF-2 (`software_factory.md` §3.2). The two POINTERS of the org. A
#: merged task points at its target, and a ruled capture at its original.
#: SF-2 follows these pointers to the task of an answer. The two arms never
#: hold one child, so `UNION ALL` gives the rows that `UNION` gives. The
#: partial index of the merge (`idx_pm_tasks_merged_into`) serves the merge
#: arm. The ruling arm reads as :data:`_RULING_EDGES_SQL` says.
POINTER_EDGES_SQL = (
    "SELECT t.id, t.merged_into_task_id FROM pm_tasks t "
    "WHERE t.organization_id = CAST(:vis_org AS uuid) "
    "AND t.merged_into_task_id IS NOT NULL "
    f"UNION ALL {_RULING_EDGES_SQL}"
)

#: SF-4c (task 4606). The ruling arm of one step of the report count: the
#: rulings that point AT the task of the step (``v``). The conditions of
#: :data:`_RULING_EDGES_SQL`, with the step value added. The partial index
#: ``idx_pm_intake_duplicate_of`` (migration 565) holds
#: ``duplicate_of_task_id`` of each ``duplicate`` wrapper, so each step is one
#: index lookup and never reads the rulings of the org.
_RULING_STEP_SQL = (
    "SELECT i.task_id FROM pm_intake i "
    "JOIN pm_tasks t ON t.id = i.task_id "
    "WHERE i.duplicate_of_task_id = v.id AND i.status = 'duplicate' "
    "AND i.organization_id = CAST(:vis_org AS uuid) "
    "AND i.duplicate_of_task_id IS NOT NULL AND t.archived_at IS NOT NULL "
    "AND t.merged_into_task_id IS NULL"
)


def report_counts_sql(vis: Any) -> str:
    """The one statement of the report count (SF-4b, owner ruling 2026-11-30).

    ``rev`` starts at the ids and walks back, at most :data:`REPORT_HOPS`
    steps. Each step reads only the rows that point AT the task of the step,
    one arm for each kind of edge (the LATERAL ``e``):

    * a merge: ``idx_pm_tasks_merged_into`` on ``merged_into_task_id``;
    * a ``duplicates`` link, from the repeat (``source_task_id``) to the bug
      (``target_task_id``): ``idx_pm_task_links_target_task_id``;
    * a duplicate ruling (SF-4c): ``idx_pm_intake_duplicate_of`` on
      ``duplicate_of_task_id``, of the ``duplicate`` wrappers
      (:data:`_RULING_STEP_SQL`).

    So the cost follows the reports, not the tasks, the links or the rulings
    of the org. No arm reads a set of the org before the walk. A
    link is a report, never a pointer: SF-2 never follows it to an answer.
    The visibility clause of the reader binds the root (``r``) and EACH step
    (``c``), so a task that the reader cannot open is not counted, and the
    walk does not go on behind it. ``UNION`` and the step cap both end a walk
    on a cycle of links. Each arm binds the org itself."""
    return (
        "WITH RECURSIVE rev (root, id, depth) AS ("
        "SELECT r.id, r.id, 0 FROM pm_tasks r "
        "WHERE r.id = ANY(CAST(:report_ids AS uuid[])) "
        "AND r.organization_id = CAST(:vis_org AS uuid) "
        f"AND {task_visibility_clause(vis, 'r')} "
        "UNION "
        "SELECT v.root, c.id, v.depth + 1 FROM rev v "
        "CROSS JOIN LATERAL ("
        "SELECT m.id FROM pm_tasks m "
        "WHERE m.merged_into_task_id = v.id AND m.merged_into_task_id IS NOT NULL "
        "AND m.organization_id = CAST(:vis_org AS uuid) "
        "UNION ALL "
        "SELECT l.source_task_id FROM pm_task_links l "
        "WHERE l.target_task_id = v.id AND l.link_type = 'duplicates' "
        "AND l.organization_id = CAST(:vis_org AS uuid) "
        "UNION ALL "
        f"{_RULING_STEP_SQL}"
        ") e (child) "
        "JOIN pm_tasks c ON c.id = e.child "
        "WHERE v.depth < :report_hops "
        f"AND {task_visibility_clause(vis, 'c')}) "
        "SELECT root::text AS report_root, count(DISTINCT id) AS reports "
        "FROM rev GROUP BY root"
    )


async def report_counts(db: Any, vis: Any, ids: Any) -> dict[str, int]:
    """How many times each task of *ids* was reported, as the reader sees it.

    THE one count (owner ruling, 2026-11-30: "visible only"). A task counts
    itself, the first report. Then each task whose merge, duplicate ruling or
    ``duplicates`` link reaches it within :data:`REPORT_HOPS` steps adds one,
    once, when the reader can open it. *vis* is the
    ``core.resolve_visibility`` answer of the reader. SF-2 search, the
    relations read and the attach all read this, so the three agree. An id
    that the reader cannot open reads 1. One statement for all ids."""
    wanted = sorted({canonical_task_id(i) for i in ids if i})
    if not wanted:
        return {}
    rows = (await db.execute(text(report_counts_sql(vis)), {
        **vis.params, "report_ids": wanted, "report_hops": REPORT_HOPS,
    })).fetchall()
    found = {str(r.report_root): int(r.reports) for r in rows}
    return {i: max(1, found.get(i, 1)) for i in wanted}


async def report_count(db: Any, vis: Any, bug_id: str) -> int:
    """:func:`report_counts` of one task."""
    key = canonical_task_id(bug_id)
    return (await report_counts(db, vis, [key])).get(key, 1)


#: Subtasks, with the one status field the panel needs to draw progress.
#:
#: Visibility is applied to the CHILDREN, not inherited from the parent. A
#: subtask can be moved into a project the reader cannot see, and listing it
#: because its parent is readable would disclose a title from behind a grant.
_SUBTASKS_SQL = """
SELECT t.id, t.title, t.task_number, t.status_id, t.completed_at,
       t.start_date, t.due_at,
       s.name AS status_name, s.category
  FROM pm_tasks t
  JOIN pm_task_statuses s ON s.id = t.status_id
 WHERE t.parent_task_id = CAST(:tid AS uuid)
   AND t.archived_at IS NULL
   AND {visible}
 ORDER BY t.task_number NULLS LAST, t.created_at
"""

#: Links in BOTH directions, in one query.
#:
#: `direction` says which end this task is on, because the two read completely
#: differently: `blocks` outgoing means "this holds those up", incoming means
#: "this is waiting". A client given only one side would have to ask twice and
#: would still not know which was which.
_LINKS_SQL = """
SELECT l.id, l.link_type, 'outgoing' AS direction, l.note, l.note_read_at,
       t.id AS other_id, t.title, t.task_number, t.completed_at,
       t.start_date, t.due_at,
       s.name AS status_name, s.category
  FROM pm_task_links l
  JOIN pm_tasks t ON t.id = l.target_task_id
  JOIN pm_task_statuses s ON s.id = t.status_id
 WHERE l.source_task_id = CAST(:tid AS uuid) AND {visible}
UNION ALL
SELECT l.id, l.link_type, 'incoming' AS direction, l.note, l.note_read_at,
       t.id AS other_id, t.title, t.task_number, t.completed_at,
       t.start_date, t.due_at,
       s.name AS status_name, s.category
  FROM pm_task_links l
  JOIN pm_tasks t ON t.id = l.source_task_id
  JOIN pm_task_statuses s ON s.id = t.status_id
 WHERE l.target_task_id = CAST(:tid AS uuid) AND {visible}
"""


def _row(row: Any) -> dict[str, Any]:
    return {
        "id": str(row.other_id),
        "link_id": str(row.id),
        "link_type": row.link_type,
        "direction": row.direction,
        "title": row.title,
        "task_number": row.task_number,
        "status_name": row.status_name,
        "category": row.category,
        "completed_at": wire(row.completed_at),
        # SW-25: the note of an affects or relates_to link, or null. Text that
        # an agent may have written: the edge fences it as untrusted.
        "note": getattr(row, "note", None),
        "note_unread": (getattr(row, "note", None) is not None
                        and getattr(row, "note_read_at", None) is None),
        # WS-27t — the dates the schedule-conflict warning is computed from.
        # Carried here so ONE pure rule serves the timeline's red arrow and the
        # panel's sentence; two implementations of "does this start before its
        # blocker finishes" would eventually disagree, and the surface that got
        # it wrong would be the one nobody was looking at.
        "start_date": wire(row.start_date),
        "due_at": wire(row.due_at),
    }


@router.get("/tasks/{task_id}/relations")
async def get_relations(
    task_id: str, mark_read: bool = False,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """One task's subtasks and links, with enough of each to render.

    ONE endpoint rather than three, because the panel needs all of it at once
    and three round trips to fill one block is three chances to paint a
    half-drawn dependency section.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await load_visible_task(db, vis, task_id)
        visible = task_visibility_clause(vis)

        children = [
            {
                "id": str(r.id), "title": r.title, "task_number": r.task_number,
                "status_id": str(r.status_id), "status_name": r.status_name,
                "category": r.category, "completed_at": wire(r.completed_at),
                "start_date": wire(r.start_date), "due_at": wire(r.due_at),
            }
            for r in (await db.execute(
                text(_SUBTASKS_SQL.format(visible=visible)),
                {"tid": task_id, **vis.params},
            )).fetchall()
        ]

        links = [
            _row(r) for r in (await db.execute(
                text(_LINKS_SQL.format(visible=visible)),
                {"tid": task_id, **vis.params},
            )).fetchall()
        ]

        # SW-25: an agent that reads the context of the task has read the
        # affects notes that point at it. `my_work` then stops listing them.
        # Only for the signed agent session that HOLDS the task: a person who
        # opens the panel, and an agent that only looks, marks nothing. The
        # task version stays put: no touch, and no activity.
        held = session_hold_binds(user)
        if mark_read and held is not None:
            unread = [
                link["link_id"] for link in links
                if link["link_type"] == "affects" and link["direction"] == "incoming"
                and link["note_unread"]
            ]
            if unread:
                await db.execute(
                    text(
                        "UPDATE pm_task_links SET note_read_at = now() "
                        " WHERE id = ANY(CAST(:ids AS uuid[])) "
                        "   AND note_read_at IS NULL "
                        f"  AND EXISTS ({held_run_sql('CAST(:tid AS uuid)')})"
                    ),
                    {"ids": unread, "tid": task_id, **held},
                )

        # "Blocked by" is the INCOMING half of `blocks`: somebody else's task
        # names this one as the thing it holds up.
        blockers = [
            link for link in links
            if link["link_type"] == "blocks" and link["direction"] == "incoming"
        ]
        return {
            "subtasks": children,
            "progress": subtask_progress(children),
            "links": links,
            "blocked_by": blocked_by_open(blockers),
            # SF-4: the Triage rail shows "N reports" beside a known bug.
            # Additive (R6). SF-4b: the one count, of the reports that this
            # reader can open, as SF-2 search and the attach count them.
            "report_count": await report_count(db, vis, task_id),
        }


#: The most notes that one read answers.
NOTES_MAX_ROWS = 50


#: The rule of a run that the CALLER's agent session holds (SW-25, SW-16b).
#: The one copy: :func:`held_run_sql` and :func:`held_tasks_sql` both read it.
#: It names the alias ``h`` of ``pm_agent_runs``.
_HELD_RULE_SQL = (
    "   AND h.member_email = :hme"
    "   AND h.status = ANY(:hopen) AND h.client_via = :hvia"
    "   AND h.connection_id = CAST(:hcid AS uuid)"
    "   AND (h.session_key IS NULL OR h.session_key = CAST(:hsk AS text))"
    f"  AND NOT {connection_gone_sql('h')}"
)


def held_run_sql(task_col: str) -> str:
    """The newest open run of the CALLER's agent session on the task
    *task_col* (SW-25). The rule of ``agent_runs._OPEN_RUN_SQL``: this member,
    this client stamp, this connection, and the session key of this session or
    no key yet (SW-7). A run on a revoked or expired connection holds nothing
    (SW-13c). The binds come from :func:`session_hold_binds`."""
    return (
        "SELECT h.id FROM pm_agent_runs h"
        f" WHERE h.task_id = {task_col} AND h.task_id IS NOT NULL"
        + _HELD_RULE_SQL +
        " ORDER BY h.created_at DESC, h.id DESC LIMIT 1"
    )


def held_tasks_sql() -> str:
    """The ids of each task that the CALLER's agent session holds, by the
    rule of :func:`held_run_sql` (SW-16b). One column, ``task_id``. The binds
    come from :func:`session_hold_binds`."""
    return (
        "SELECT h.task_id FROM pm_agent_runs h"
        " WHERE h.task_id IS NOT NULL"
        + _HELD_RULE_SQL
    )


def session_hold_binds(user: UserContext) -> dict[str, Any] | None:
    """The binds of :func:`held_run_sql`, from the SIGNED agent of *user*
    (branch 0 fills ``UserContext.agent``). Never from the request. ``None``
    for a person, and for an agent with no client stamp or no connection."""
    agent = getattr(user, "agent", None)
    if agent is None:
        return None
    via = str(getattr(agent, "actor_via", "") or "").strip().lower()
    connection = getattr(agent, "connection_id", None)
    if not via.startswith("mcp:") or connection is None:
        return None
    return {
        "hme": actor(user).strip().lower(), "hvia": via, "hcid": str(connection),
        "hsk": getattr(agent, "session_key", None),
        "hopen": list(AGENT_RUN_OPEN_STATUSES),
    }


#: The unread affects notes on the tasks that the caller's agent session
#: holds (SW-25). BOTH ends pass the visibility clause of the reader, so a
#: note from a task that the reader cannot see is never listed, and its
#: source is never named. The run id is the open run of the session.
_NOTES_SQL = """
SELECT l.id, l.note, l.created_at, l.target_task_id, held.run_id,
       s.id AS from_id, s.title AS from_title, s.task_number AS from_number
  FROM pm_task_links l
  JOIN pm_tasks t ON t.id = l.target_task_id
  JOIN pm_tasks s ON s.id = l.source_task_id
  CROSS JOIN LATERAL ({held}) held(run_id)
 WHERE l.link_type = 'affects'
   AND l.note IS NOT NULL AND l.note_read_at IS NULL
   AND {visible_target}
   AND {visible_source}
 ORDER BY l.created_at, l.id
 LIMIT :cap
"""


@router.get("/affects-notes")
async def affects_notes(user: UserContext = Depends(get_current_user)) -> dict:
    """The unread affects notes on the tasks that the caller's agent session
    holds, oldest first (SW-25).

    ``my_work`` calls it once. The gateway finds the held tasks from the
    signed session, so the edge sends no task id and reads no extra runs
    list. A person holds no task through a session, so a person reads no
    notes here. It never marks a note read: ``get_relations`` does, for the
    session that holds the task and reads its context.
    """
    held = session_hold_binds(user)
    if held is None:
        return {"notes": []}
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        rows = (await db.execute(
            text(_NOTES_SQL.format(
                held=held_run_sql("l.target_task_id"),
                visible_target=task_visibility_clause(vis, "t"),
                visible_source=task_visibility_clause(vis, "s"),
            )),
            {"cap": NOTES_MAX_ROWS, **held, **vis.params},
        )).fetchall()
    return {"notes": [
        {
            "link_id": str(r.id), "task_id": str(r.target_task_id),
            "run_id": str(r.run_id),
            "from_task_id": str(r.from_id), "from_title": r.from_title,
            "from_task_number": r.from_number, "note": r.note,
            "created_at": wire(r.created_at),
        }
        for r in rows
    ]}


__all__ = [
    "DIRECTED_TYPES",
    "LINK_REMOVED_BODY",
    "LINK_TYPES",
    "MAX_NOTE_CHARS",
    "NOTE_TYPES",
    "POINTER_EDGES_SQL",
    "REPORT_HOPS",
    "assert_no_block_cycle",
    "blocked_by_open",
    "canonical_task_id",
    "delete_task_link",
    "drop_unseen_link_targets",
    "held_run_sql",
    "held_tasks_sql",
    "insert_task_link",
    "insert_task_link_row",
    "lock_block_graph",
    "read_task_link",
    "report_count",
    "report_counts",
    "report_counts_sql",
    "session_hold_binds",
    "subtask_progress",
]
