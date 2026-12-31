"""Projects · activities — the task timeline, comments, and revert.

Spec: ``project-docs/specs/project_management_app.md`` §4 (``activities.py``).

    GET    /projects/tasks/{id}/timeline
    POST   /projects/tasks/{id}/comments
    PATCH  /projects/comments/{activity_id}
    DELETE /projects/comments/{activity_id}
    POST   /projects/activities/{activity_id}/revert

Comments and system events share one table, discriminated by ``type`` (§3.8) —
the shape Paca, trycompai and our own ``crm_activities`` all converged on. The
comment routes are spelled ``/comments`` rather than ``/activities`` because a
caller may only ever create, edit or delete that one type: a route that accepted
any type would let a client forge a ``status_change`` nobody performed.
"""

from __future__ import annotations

import functools
import json
from collections.abc import Awaitable, Callable
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common.brand import branded
from fastapi import Depends, HTTPException
from gateway.routes.projects.core import (
    ActivityModel,
    Page,
    _tenant_session,
    actor,
    notice_actor,
    emit,
    from_jsonb,
    is_transient,
    assert_task_id_project_open,
    load_visible_task,
    lock_task,
    now,
    record_activity,
    record_field_change,
    resolve_visibility,
    router,
    row_to_dict,
    touch_task,
    update_row,
    visible_parent_ids,
    word_type_changes,
)
from gateway.routes.projects.notifications import (
    excerpt_of,
    mention_targets,
    new_mentions,
    notify,
    task_audience,
)
from gateway.routes.projects.relations import drop_unseen_link_targets
from gateway.routes.projects.text_links import link_from_text
from gateway.routes.projects.watchers import ensure_watchers
from gateway.routes.projects.write_fence import check_comment
from pydantic import BaseModel
from sqlalchemy import text

#: Columns ``revert`` is willing to restore. Everything a ``field_change``
#: activity can record is here EXCEPT the structural ones (`project_id`,
#: `parent_task_id`, `type_id`): those move a task between hierarchies and
#: scopes, and undoing one by writing a bare column would skip the root
#: re-stamping and the status re-point that ``/move`` owes. Reverting a move is
#: a move.
_REVERTIBLE: frozenset[str] = frozenset({
    "title", "description", "importance", "leveraged", "due_at", "start_date",
    "estimate_mins",
})

#: The prefix `patch_task` files a custom-field change under (WS-27l).
#:
#: Custom fields ARE revertible, and deliberately so: the whole reason §3.8
#: stores both ends of a change is diff-and-revert, and a field that can be
#: edited from the panel but not undone from the timeline is a second-class
#: field. They cannot go in ``_REVERTIBLE`` because that set names COLUMNS —
#: a custom value is one key inside the `custom_fields` object, so restoring it
#: is a merge rather than an assignment.
_CUSTOM_PREFIX = "custom."


class CommentIn(BaseModel):
    body: str
    #: Migration 208 — the comment this one answers. Absent means top level.
    #:
    #: Only ``POST`` reads it. An EDIT deliberately cannot re-parent a comment:
    #: moving somebody's reply under a different question changes what it
    #: appears to say, and no surface asks for it.
    parent_id: str | None = None


#: How deep a comment thread goes. Owner ruling, 2026-09-21: *"Limit the
#: depth. I think just one layer of reply should be fine."*
#:
#: A root and its replies, and that is all. The reason to write it down as a
#: number rather than as an `if` is that the client caps the SAME thing —
#: `TaskPanel` offers Reply on a root and not on a reply — and two places
#: enforcing one rule should be able to point at each other.
MAX_COMMENT_DEPTH = 1

#: The longest comment that a signed agent request may write (WS-55 EA-6c,
#: EA3-35, ``external_agent_access.md`` §9.2). The edge refuses a longer body
#: first (``agent_edge.tools.MAX_COMMENT_CHARS``). This is the gateway's own
#: copy of the rule, as ``tasks._narrow_agent_body`` is for a task write. A
#: member's comment has no cap here. ``test_mcp_edge_comments.py`` pins the
#: two numbers equal.
AGENT_MAX_COMMENT_CHARS = 20_000

#: WS-55 MCP-G9 (``external_agent_access.md`` §9.2). The ``detail`` of the 403
#: when a signed agent edits or deletes a comment that its own client did not
#: write. It names who may change the comment. The edge matches this text and
#: sends its own copy (``agent_edge.tools.COMMENT_NOT_OWN_DETAIL``), and
#: ``test_mcp_edge_comment_edit_r8.py`` pins the two equal. Rules 1 to 3 of
#: ``_load_agent_comment`` (fix rounds 1 to 3) send the same detail.
AGENT_COMMENT_NOT_OWN = branded("Only its author can change this comment in Metorite.")

#: MCP-G9 fix round 4. The ``detail`` of the 409 when a signed agent's edit or
#: delete of a comment meets a transient SQLSTATE (``_agent_comment_race_as_409``).
#: The edge holds a copy (``agent_edge.tools.COMMENT_RACE_DETAIL``), and
#: ``test_mcp_edge_comment_edit_r8.py`` pins the two equal.
AGENT_COMMENT_RACE = "The task changed while this ran, so nothing changed. Try again."

#: MCP-G9 fix round 1, rule 1. The key in ``meta`` that a person's edit sets
#: on a comment (``_mark_person_edit``). After a person edits a comment, the
#: words are the person's, so ``_load_agent_comment`` refuses it to an agent
#: with the 403, also when an agent of the member's own client wrote it first.
PERSON_EDITED_KEY = "person_edited"

#: MCP-G9 fix round 1, rule 2. The key in ``meta`` of the comment that an
#: agent run writes for each activity that is not ephemeral
#: (``agent_runs._comment``): a question, an answer, an error, and the answer
#: that ``record_outside_decision`` records. The run reads that comment as the
#: record of what the member was asked, so ``_load_agent_comment`` refuses it
#: to an agent with the 403.
RUN_COMMENT_KEY = "agent_run_id"

#: MCP-G9. The body of the timeline row that an agent's edit or delete of a
#: comment writes. An existing type (``system``), so no migration. The web
#: timeline prints the body of a ``system`` row (``activityStream.ts``). The
#: row never holds the old text: a deleted comment's words stay gone.
AGENT_COMMENT_CHANGE_BODIES: dict[str, str] = {
    "edited": "Edited a comment",
    "deleted": "Deleted a comment",
}


async def _parent_comment(db: Any, parent_id: str, task_id: str) -> Any:
    """The comment a reply may attach to, or a 4xx that says why not.

    Four refusals, and each one is a thing a client could otherwise create
    that nothing downstream knows how to draw:

    * **Not found** covers a deleted parent and a bad id together, for
      `_load_own_comment`'s reason — "no such row" and "not yours to see" are
      one answer.
    * **A different task.** A reply is read inside its task's thread. Attached
      across tasks it is invisible in one place and orphaned in the other.
    * **Not a comment.** Answering a `status_change` is answering an event
      nobody wrote. The type is on the OTHER row, which is exactly why no
      CHECK in migration 208 can say this.
    * **Already a reply.** The depth cap. Refused rather than silently
      re-parented onto the root: a comment that quietly answers something
      other than what the author picked is worse than an error, because the
      author never finds out.
    """
    row = (await db.execute(
        text(
            "SELECT id, type, task_id, parent_id FROM pm_activities "
            "WHERE id = CAST(:pid AS uuid) AND deleted_at IS NULL"
        ),
        {"pid": parent_id},
    )).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Comment not found")
    if str(row.task_id) != str(task_id):
        raise HTTPException(
            status_code=422,
            detail="A reply must be on the same task as the comment it answers.",
        )
    if row.type != "comment":
        raise HTTPException(
            status_code=422, detail="You can only reply to a comment.",
        )
    if row.parent_id is not None:
        raise HTTPException(
            status_code=422,
            detail="Replies go one level deep. Reply to the first comment instead.",
        )
    return row


#: What a timeline read may ask for, and the SQL that narrows it.
#:
#: Owner request, 2026-09-21: *"we should separate out activity and comments
#: because the comments are getting muddled up with the activity"*. Two lists
#: on the surface, and each one has to paginate on its own — a client that
#: fetched `all` and filtered in the browser would show "5 of 50" where 50 is
#: mostly the other list, and its "show older" button would fetch a page that
#: is entirely the wrong kind.
#:
#: ⚠️ A FILTER on the one endpoint, never a second route (§5). The store is
#: still one table and the stream is still one stream — `kind` narrows the
#: read, and `all` remains the default so every existing caller is unchanged.
_KIND_CLAUSES: dict[str, str] = {
    "all": "",
    "comments": " AND type = 'comment'",
    "events": " AND type <> 'comment'",
}


async def drop_unseen_sources(
    db: Any, vis: Any, activities: list[dict[str, Any]],
) -> None:
    """Take ``meta.from_project`` out of each move row whose old project the
    reader cannot see (task 6656). That project is often the private root of
    the person who moved the task. One read over the page, or none. The stored
    row keeps the id."""
    moves = [row for row in activities if (row.get("meta") or {}).get("from_project")]
    seen = await visible_parent_ids(
        db, vis, {row["meta"]["from_project"] for row in moves})
    for row in moves:
        if str(row["meta"]["from_project"]) not in seen:
            row["meta"] = {k: v for k, v in row["meta"].items() if k != "from_project"}


@router.get("/tasks/{task_id}/timeline")
async def get_timeline(
    task_id: str,
    kind: str = "all",
    user: UserContext = Depends(get_current_user),
    page: Page = Depends(),
) -> dict:
    """One task's timeline, newest first.

    Deleted comments are withheld; system events have no ``deleted_at`` and are
    never withheld — the history of what happened to a task is not editable by
    the people it happened to.

    ``kind`` narrows the read to ``comments`` or to ``events``; the default
    ``all`` is the whole stream, which is what every caller before 2026-09-21
    asked for. ``total`` counts what the filter matched, not the table, because
    a "show 45 older" button computed from the wrong total lies.

    ⚠️ **A reply can arrive without its root**, on any page but the last: the
    order is by time and a root can be older than the page boundary. The
    client promotes such a reply to top level rather than dropping it —
    ``activityStream.ts::threadComments``, and its suite pins that. Paging the
    thread as a unit would mean ordering by root and breaking the one property
    a timeline owes, which is that it reads in time order.
    """
    clause = _KIND_CLAUSES.get(kind)
    if clause is None:
        raise HTTPException(
            status_code=422,
            detail=f"kind must be one of {', '.join(sorted(_KIND_CLAUSES))}.",
        )
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        await load_visible_task(db, vis, task_id)
        params = {
            "tid": task_id, "limit": page.limit, "offset": page.offset,
        }
        total = (await db.execute(
            text(
                "SELECT count(*) FROM pm_activities "
                "WHERE task_id = CAST(:tid AS uuid) AND deleted_at IS NULL"
                + clause
            ),
            {"tid": task_id},
        )).scalar() or 0
        rows = (await db.execute(
            text(
                "SELECT * FROM pm_activities "
                "WHERE task_id = CAST(:tid AS uuid) AND deleted_at IS NULL "
                + clause +
                # `seq`, not `id` — see migration 213. This one pages, and
                # an unstable sort under LIMIT/OFFSET is the classic
                # duplicate-or-skip bug: two pages are two queries, and
                # nothing made them agree about a tied group.
                " ORDER BY created_at DESC, seq DESC LIMIT :limit OFFSET :offset"
            ),
            params,
        )).fetchall()
        activities = [row_to_dict(r, ActivityModel) for r in rows]
        # SW-16a: a `link` row names the other task. This read checks only the
        # near task, so the far end goes through the reader's visibility too.
        await drop_unseen_link_targets(db, vis, activities)
        await drop_unseen_sources(db, vis, activities)
        await word_type_changes(db, activities, vis.organization_id)
        return {"rows": activities, "total": int(total)}


@router.post("/tasks/{task_id}/comments", status_code=201)
async def add_comment(
    task_id: str, payload: CommentIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    body = (payload.body or "").strip()
    if not body:
        raise HTTPException(status_code=422, detail="A comment needs a body.")
    if getattr(user, "agent", None) is not None and len(body) > AGENT_MAX_COMMENT_CHARS:
        raise HTTPException(
            status_code=422,
            detail=f"A comment from an agent holds at most {AGENT_MAX_COMMENT_CHARS}"
                   " characters.",
        )
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        seen = await load_visible_task(db, vis, task_id)
        # SW-16b: a fenced agent session comments inside its fence, or on the
        # direct parent of a task that it holds.
        await check_comment(db, user, seen.id)
        await assert_task_id_project_open(db, task_id)
        # ⚠️ AFTER the visibility check, never before. Asked first, the parent
        # lookup would answer 404 or 422 for a task the caller may not see,
        # and the difference between those two says whether a comment exists.
        if payload.parent_id is not None:
            await _parent_comment(db, payload.parent_id, task_id)
        row = await record_activity(
            db, activity_type="comment", created_by=actor(user),
            task_id=task_id, body=body, parent_id=payload.parent_id,
        )
        # WS-27v — commenting subscribes the commenter, BEFORE the audience is
        # read so their row exists for the next event too. Harmless for this
        # one: `notify` never addresses the actor (rule 1).
        await ensure_watchers(db, task_id, [actor(user)], by=actor(user))
        # WS-27j. Two audiences, and the order matters: a person who is BOTH
        # mentioned and a watcher/assignee should get the mention, because "you
        # were named" is a stronger claim on their attention than "the task you
        # follow got a comment". `notifiable` dedupes within a call, so the
        # audience pass is handed only whoever the mention pass did not take.
        mentioned = mention_targets(body)
        snippet = excerpt_of(body)
        mention_result = await notify(
            db, recipients=mentioned, kind="mention", task_id=task_id,
            actor_id=notice_actor(user), activity_id=str(row.id), excerpt=snippet,
        )
        # Being @mentioned subscribes you — but only the DELIVERED mentions:
        # a person who cannot open the task must not be silently enrolled in a
        # stream of its titles they could never have asked for.
        await ensure_watchers(
            db, task_id, mention_result["notified"], by=actor(user),
        )
        rest = [
            who for who in await task_audience(db, task_id)
            if who.strip().lower() not in set(mentioned)
        ]
        await notify(
            db, recipients=rest, kind="comment", task_id=task_id,
            actor_id=notice_actor(user), activity_id=str(row.id), excerpt=snippet,
        )
        if mention_result["notified"]:
            # On the timeline too, not only in the recipients' bells. Somebody
            # reading the task later has to be able to see why a colleague
            # turned up in the thread; otherwise the reason is recorded only in
            # rows that one person can read.
            await record_activity(
                db, activity_type="mention", created_by=actor(user),
                task_id=task_id,
                meta={"mentioned": mention_result["notified"]},
            )
        result = row_to_dict(row, ActivityModel)
        # Surfaced, not swallowed: a mention that reached nobody would
        # otherwise leave the author believing they pulled a colleague in.
        result["not_notified"] = mention_result["skipped"]

    await emit("pm.task.comment_added", {"task_id": task_id})
    # WS-57 TR-5 — `#N` and GitHub or document URLs in the comment, after the
    # commit and in a transaction of its own (`text_links.py`). A new comment
    # has no old body, so every number in it is new.
    await link_from_text(user, [(task_id, [(body, True, None)])])
    return result


#: The author rule of :func:`_load_own_comment` for a person (H-444 gap 5):
#: their own comment, or a comment that a dispatched agent wrote on their
#: behalf (``record_activity`` wrote ``meta.on_behalf_of``).
_PERSON_AUTHOR_SQL = (
    "(lower(created_by) = :who OR (created_by LIKE 'agent:%' "
    "AND lower(meta ->> 'on_behalf_of') = :who))"
)


async def _load_own_comment(db: Any, activity_id: str, user: UserContext) -> Any:
    """A comment the caller wrote, or 404.

    Authorship is the boundary, and it is checked in the same query that finds
    the row so "someone else's comment" and "no such comment" are one answer
    (R5). Editing another member's words is not an admin action either — there
    is deliberately no override.

    H-444 gap 5 (D-PM-9). A call of a dispatched run (``user.run_agent``) may
    change only a comment of ``agent:<run_agent>`` written on behalf of the
    run's own member (``meta.on_behalf_of``). It never changes a person's
    comment, the assigner's included, nor the agent's comment for another
    member. A person may change their own comment and a comment that an agent
    wrote on their behalf (``_PERSON_AUTHOR_SQL``).

    MCP-G9 rule 1 binds a run too: once a person edited the agent's comment
    (``meta.person_edited``), the words are the person's, and the run gets
    the 403 of a signed agent (:func:`_refuse_run_on_person_edit`, after the
    reach check of the route).

    ``FOR NO KEY UPDATE`` holds the row of a run. A person's edit that is in
    flight holds the row lock and sets the mark in the same transaction. So
    the run's read waits for that commit, then reads the row with the mark.
    Without the lock the run reads the old row, and its UPDATE overwrites
    the person's correction. Fence (R7):
    ``test_projects_agent_dispatch_actor_r8.py``
    ``test_a_run_waits_for_a_correction_in_flight``.
    """
    agent = getattr(user, "run_agent", None)
    run = isinstance(agent, str) and bool(agent)
    if run:
        rule = ("lower(created_by) = :who AND lower(meta ->> 'on_behalf_of') = :member"
                " FOR NO KEY UPDATE")
        who = f"agent:{agent}".lower()
    else:
        rule, who = _PERSON_AUTHOR_SQL, actor(user).lower()
    row = (await db.execute(
        text(
            "SELECT * FROM pm_activities WHERE id = CAST(:aid AS uuid) "
            "AND type = 'comment' AND deleted_at IS NULL "
            f"AND {rule}"
        ),
        {"aid": activity_id, "who": who, "member": actor(user).lower()},
    )).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Comment not found")
    return row


def _refuse_run_on_person_edit(comment: Any, user: UserContext) -> None:
    """MCP-G9 rule 1 for a dispatched run (H-444 gap 5): 403 when a person
    edited the agent's comment (``meta.person_edited``).

    The caller runs it AFTER ``load_visible_task``, so only a comment on a
    task that the run can already read reaches the 403, as for a signed
    agent. A comment out of reach stays the same 404 as no comment.
    """
    if not getattr(user, "run_agent", None):
        return
    meta = from_jsonb(comment.meta)
    if isinstance(meta, dict) and PERSON_EDITED_KEY in meta:
        raise HTTPException(status_code=403, detail=AGENT_COMMENT_NOT_OWN)


async def _load_agent_comment(
    db: Any, activity_id: str, user: UserContext, via: str,
) -> Any:
    """A comment that a signed agent may change, or the refusal (MCP-G9).

    The author column holds the member, so the rule of a person would let an
    agent rewrite words that the member typed in the app. So an agent may
    change a comment only when the member wrote it AND ``meta.via`` equals
    *via*, the stamp of the connection's own client (``AgentScope.actor_via``,
    which ``record_activity`` wrote on the agent's own comment).

    The order is the rule. A missing comment, a comment of another tenant
    (RLS hides the row) and a comment on a task outside the reach of the
    connection (its pins, through ``load_visible_task``) all answer the same
    404. Only a comment on a task that the agent can already read reaches the
    403, and the timeline of that task already shows its author.

    Fix rounds 1 to 3 add three refusals after the 404 checks, with the same
    403. Rule 1: a comment that a person edited (``meta.person_edited``, set
    by ``_mark_person_edit``), because its words are now the person's. Rule 2:
    a comment of an agent run (``meta.agent_run_id``), because the run reads
    it as the record of what the agent asked and answered. Rule 3, the last
    word (fix round 3): a comment after which somebody else wrote a comment on
    the same task (``_has_later_comment``), because that comment may answer
    the words that this comment holds now.

    ``FOR NO KEY UPDATE`` holds the row until the change commits, so a delete
    that commits first makes this read find nothing (404), and the change
    never writes words into a deleted comment. A person's edit that commits
    first makes this read find the mark of rule 1. The lock is NO KEY, as the
    UPDATE of a person takes: it does not block the foreign key check of a
    reply. So a reply that already holds the task row (``record_activity``
    bumps the task before it inserts) never waits on this row, and the two
    cannot deadlock on ``lock_task`` below.
    """
    row = (await db.execute(
        text(
            "SELECT * FROM pm_activities WHERE id = CAST(:aid AS uuid) "
            "AND type = 'comment' AND deleted_at IS NULL FOR NO KEY UPDATE"
        ),
        {"aid": activity_id},
    )).fetchone()
    if row is None or row.task_id is None:
        raise HTTPException(status_code=404, detail="Comment not found")
    vis = await resolve_visibility(db, user)
    try:
        await load_visible_task(db, vis, str(row.task_id))
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        raise HTTPException(status_code=404, detail="Comment not found") from None
    meta = from_jsonb(row.meta)
    if not isinstance(meta, dict):
        meta = {}
    stamp = meta.get("via")
    author = str(row.created_by or "").strip().lower()
    if author != actor(user).lower() or not via or stamp != via:
        raise HTTPException(status_code=403, detail=AGENT_COMMENT_NOT_OWN)
    # Rule 1: a person edited the comment, so the words are the person's.
    if PERSON_EDITED_KEY in meta:
        raise HTTPException(status_code=403, detail=AGENT_COMMENT_NOT_OWN)
    # Rule 2: an agent run wrote the comment, as the record of its question
    # or its answer.
    if RUN_COMMENT_KEY in meta:
        raise HTTPException(status_code=403, detail=AGENT_COMMENT_NOT_OWN)
    # Rule 3, the last word. Without a lock a new comment CAN slip in: its
    # insert is invisible to this read until it commits, and it can commit
    # before the change does. `record_activity` bumps the task row BEFORE it
    # inserts any comment, so the task lock makes each new comment on the task
    # wait. A comment that bumped first commits first, and this read sees it.
    try:
        await lock_task(db, str(row.task_id))
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        raise HTTPException(status_code=404, detail="Comment not found") from None
    if await _has_later_comment(db, activity_id, actor(user).lower(), via):
        raise HTTPException(status_code=403, detail=AGENT_COMMENT_NOT_OWN)
    return row


#: Rule 3 of MCP-G9 (fix round 3), the last word. A comment row on the task
#: of *aid* that is later than it, by ``created_at`` and then by ``id``, and
#: that is not the agent's own. The agent's own means that *who* (the member)
#: wrote it, its ``meta.via`` is *via*, no person edited it (rule 1), and no
#: agent run wrote it (rule 2, fix round 4). A question or an answer of a run
#: always blocks, also one that this client wrote, such as the answer of
#: ``record_outside_decision``. A soft-deleted row counts too, so the check
#: fails closed. A reply is on the same task and always later, so the rule
#: covers a direct reply.
_LATER_COMMENT_SQL = (
    "SELECT 1 FROM pm_activities o"
    " JOIN pm_activities me ON me.id = CAST(:aid AS uuid)"
    " WHERE o.task_id = me.task_id AND o.type = 'comment'"
    " AND (o.created_at, o.id) > (me.created_at, me.id)"
    " AND NOT (lower(o.created_by) = :who"
    " AND COALESCE(o.meta ->> 'via', '') = :via"
    " AND (o.meta ->> CAST(:mark AS text)) IS NULL"
    " AND (o.meta ->> CAST(:run AS text)) IS NULL) LIMIT 1"
)


async def _has_later_comment(db: Any, activity_id: str, who: str, via: str) -> bool:
    """Rule 3 of MCP-G9, the last word: True when somebody else wrote a
    comment on the task after this comment (``_LATER_COMMENT_SQL``).

    Somebody else is any author but this client: the member in the app or the
    chat, another member, another agent client, the client's own comment
    after a person edited it, and each comment of an agent run. The caller holds the task lock, so no new
    comment on the task commits between this read and the change.
    """
    found = (await db.execute(
        text(_LATER_COMMENT_SQL),
        {"aid": activity_id, "who": who, "via": via, "mark": PERSON_EDITED_KEY,
         "run": RUN_COMMENT_KEY},
    )).fetchone()
    return found is not None


async def _mark_person_edit(db: Any, activity_id: str) -> None:
    """Rule 1 of MCP-G9 fix round 1: set ``meta.person_edited`` on a comment
    that a person edits.

    The jsonb ``||`` merge keeps ``via`` and every other key. The mark stays
    for the life of the comment, so no later agent session can change the
    person's words (``_load_agent_comment``). The web app and the chat card
    ``edit_comment`` both reach this path.
    """
    await db.execute(
        text(
            "UPDATE pm_activities SET meta = COALESCE(meta, CAST('{}' AS jsonb))"
            " || CAST(:mark AS jsonb) WHERE id = CAST(:aid AS uuid)"
        ),
        {"aid": activity_id, "mark": json.dumps({PERSON_EDITED_KEY: True})},
    )


async def _record_agent_change(
    db: Any, comment: Any, user: UserContext, via: str, action: str,
) -> None:
    """The ONE timeline row of an agent's edit or delete of a comment (MCP-G9).

    Type ``system``, the actor as ``created_by``, and in ``meta`` the stamp of
    the client, the action and the comment id. It holds NO text of the comment,
    old or new: the comment row holds the words, and a deleted comment's
    words stay gone.
    """
    await record_activity(
        db, activity_type="system", created_by=actor(user),
        task_id=str(comment.task_id),
        body=AGENT_COMMENT_CHANGE_BODIES[action],
        meta={"via": via, "action": f"comment_{action}",
              "comment_id": str(comment.id)},
    )


def _agent_comment_race_as_409(
    route: Callable[..., Awaitable[Any]],
) -> Callable[..., Awaitable[Any]]:
    """Answer a transient SQLSTATE of a SIGNED AGENT's edit or delete of a
    comment with a 409, not a 500 (MCP-G9 fix round 4).

    The agent path locks the comment, then the task (``lock_task``). A task
    delete locks the task, then its cascade reaches the comment. So the two
    can deadlock, and Postgres rolls one of them back, with nothing of it
    kept. The set is ``core.TRANSIENT_SQLSTATES`` (40P01, 40001, 55P03),
    read by ``core.is_transient``, as ``tree._tree_race_as_409`` and
    ``cycles._cycle_race_as_409`` read it. A person's request is as it was:
    the guard maps only a request with ``UserContext.agent``. FastAPI passes
    ``user`` as a keyword, and ``functools.wraps`` keeps the signature that
    FastAPI reads.
    """

    @functools.wraps(route)
    async def guarded(*args: Any, **kwargs: Any) -> Any:
        try:
            return await route(*args, **kwargs)
        except HTTPException:
            raise
        except Exception as err:
            agent = getattr(kwargs.get("user"), "agent", None)
            if agent is not None and is_transient(err):
                raise HTTPException(status_code=409, detail=AGENT_COMMENT_RACE) from err
            raise

    guarded.agent_comment_race_guard = True  # type: ignore[attr-defined]
    return guarded


@router.patch("/comments/{activity_id}")
@_agent_comment_race_as_409
async def edit_comment(
    activity_id: str, payload: CommentIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    body = (payload.body or "").strip()
    if not body:
        raise HTTPException(status_code=422, detail="A comment needs a body.")
    # WS-55 MCP-G9: a signed agent has the cap of `add_comment`, and a rule of
    # its own (`_load_agent_comment`). A person keeps the path below as it was,
    # and the edit also sets the mark of rule 1 (`_mark_person_edit`).
    agent = getattr(user, "agent", None)
    if agent is not None and len(body) > AGENT_MAX_COMMENT_CHARS:
        raise HTTPException(
            status_code=422,
            detail=f"A comment from an agent holds at most {AGENT_MAX_COMMENT_CHARS}"
                   " characters.",
        )
    async with _tenant_session() as db:
        if agent is None:
            comment = await _load_own_comment(db, activity_id, user)
            # The task must still be visible: a member removed from a Center
            # keeps authorship of what they wrote but not access to it.
            vis = await resolve_visibility(db, user)
            await load_visible_task(db, vis, str(comment.task_id))
            _refuse_run_on_person_edit(comment, user)
            await assert_task_id_project_open(db, str(comment.task_id))
            # MCP-G9 fix round 1, rule 1: the words are now the person's, so
            # no agent may change this comment after this edit. H-444 gap 5:
            # a dispatched run edits only its own comment, and its words stay
            # the agent's, so it sets no mark.
            if not getattr(user, "run_agent", None):
                await _mark_person_edit(db, activity_id)
        else:
            comment = await _load_agent_comment(
                db, activity_id, user, agent.actor_via)
            # SW-16b: the comment rule of the write fence.
            await check_comment(db, user, comment.task_id)
            await assert_task_id_project_open(db, str(comment.task_id))
        row = await update_row(db, "pm_activities", activity_id, {"body": body})
        task_id = str(comment.task_id)
        # WS-27ae / P-27 — an edit UPDATEs an existing activity row rather than
        # inserting one, so it never reaches `record_activity`'s bump. Reworded
        # comments are exactly the change a delta client must not miss.
        await touch_task(db, task_id)
        if agent is not None:
            await _record_agent_change(db, comment, user, agent.actor_via, "edited")
        # WS-27v — mention DIFFING: only the addresses this edit ADDED are
        # notified. The old body is the one loaded above, before the update, so
        # fixing a typo next to `@priya@…` re-pings nobody, while appending
        # `@ravi@…` reaches exactly Ravi. Editing your own comment is a touch,
        # so the editor (re-)subscribes too — idempotently, since they already
        # subscribed when they commented.
        added = new_mentions(getattr(comment, "body", None), body)
        mention_result = await notify(
            db, recipients=added, kind="mention", task_id=task_id,
            actor_id=notice_actor(user), activity_id=activity_id,
            excerpt=excerpt_of(body),
        )
        await ensure_watchers(
            db, task_id, [actor(user), *mention_result["notified"]],
            by=actor(user),
        )
        if mention_result["notified"]:
            # On the timeline, as add_comment does: why a colleague turned up
            # must be readable by everyone, not only in one person's bell.
            await record_activity(
                db, activity_type="mention", created_by=actor(user),
                task_id=task_id,
                meta={"mentioned": mention_result["notified"]},
            )
        result = row_to_dict(row, ActivityModel)
        result["not_notified"] = mention_result["skipped"]
    # WS-57 TR-5 — the edited words may name new tasks and URLs. A link the
    # old words made stays, and a number the old words held adds nothing,
    # so a link a member removed stays removed (`text_links.py`, rule 4).
    await link_from_text(
        user, [(task_id, [(body, True, getattr(comment, "body", None))])],
    )
    return result


@router.delete("/comments/{activity_id}")
@_agent_comment_race_as_409
async def delete_comment(
    activity_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """Soft-delete a comment.

    Soft because the timeline is a record: a hard delete would leave replies
    referring to something that never existed. The body is cleared as well as
    the row hidden, so "deleted" means the words are gone rather than merely
    filtered out of one read path.

    WS-55 MCP-G9: a signed agent deletes only a comment of its own client on a
    task in its reach (``_load_agent_comment``), and the delete writes one
    timeline row with no text.

    ARC-2b: a person's delete needs sight of the task, as the edit does. So
    an author who lost sight of the task gets 404, and never learns from the
    archived-project 409 that the project is filed (R5).
    """
    agent = getattr(user, "agent", None)
    async with _tenant_session() as db:
        if agent is None:
            comment = await _load_own_comment(db, activity_id, user)
            vis = await resolve_visibility(db, user)
            await load_visible_task(db, vis, str(comment.task_id))
            _refuse_run_on_person_edit(comment, user)
        else:
            comment = await _load_agent_comment(
                db, activity_id, user, agent.actor_via)
            # SW-16b: the comment rule of the write fence.
            await check_comment(db, user, comment.task_id)
        await assert_task_id_project_open(db, str(comment.task_id))
        await update_row(
            db, "pm_activities", activity_id,
            {"deleted_at": now(), "body": None},
        )
        # WS-27ae / P-27 — same reason as the edit: a soft delete is an UPDATE,
        # so nothing on the activity spine bumps the task. A client that never
        # hears about it keeps rendering words their author retracted.
        await touch_task(db, getattr(comment, "task_id", None))
        if agent is not None:
            await _record_agent_change(db, comment, user, agent.actor_via, "deleted")
        return {"deleted": activity_id}


def _restore_custom(task: Any, changes: list[dict]) -> dict | None:
    """The `custom_fields` object a revert should write, or ``None`` if this
    change touched no custom field.

    ``None`` and ``{}`` are different answers: an empty object means "this
    revert clears every custom value the task has", which is what reverting the
    creation of the only value legitimately does.
    """
    custom = [
        c for c in changes
        if str(c.get("field") or "").startswith(_CUSTOM_PREFIX)
    ]
    if not custom:
        return None
    merged = dict(from_jsonb(getattr(task, "custom_fields", None)) or {})
    for change in custom:
        key = str(change["field"])[len(_CUSTOM_PREFIX):]
        old = change.get("old")
        # `old` of None means the key did not exist before this change, so the
        # revert REMOVES it rather than storing a null — the same rule
        # `apply_values` follows, because "never set" and "set to nothing" must
        # not become one value.
        if old is None:
            merged.pop(key, None)
        else:
            merged[key] = old
    return merged


@router.post("/activities/{activity_id}/revert")
async def revert_change(
    activity_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    """Restore the values a ``field_change`` activity recorded as ``old``.

    Paca's diff-and-revert, and the reason §3.8 stores both ends of every change
    rather than only the new one. The revert is itself a normal edit: it writes
    a fresh ``field_change`` activity rather than erasing the one it undoes, so
    the timeline shows that a revert happened instead of history appearing never
    to have contained the change.
    """
    async with _tenant_session() as db:
        row = (await db.execute(
            text(
                "SELECT * FROM pm_activities WHERE id = CAST(:aid AS uuid) "
                "AND type = 'field_change'"
            ),
            {"aid": activity_id},
        )).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Change not found")
        vis = await resolve_visibility(db, user)
        task = await load_visible_task(db, vis, str(row.task_id))
        await assert_task_id_project_open(db, str(row.task_id))

        meta = from_jsonb(getattr(row, "meta", None)) or {}
        changes = [c for c in (meta.get("changes") or []) if isinstance(c, dict)]
        restore = {
            c["field"]: c.get("old") for c in changes
            if c.get("field") in _REVERTIBLE
        }
        # Custom values are restored by MERGING onto whatever the task holds
        # now, never by writing back the whole object: another field may have
        # been edited since, and replacing the blob would silently undo that
        # too — a revert that reverts more than it names.
        custom_restored = _restore_custom(task, changes)
        if custom_restored is not None:
            restore["custom_fields"] = custom_restored

        skipped = sorted(
            {
                str(c.get("field")) for c in changes
                if c.get("field") not in _REVERTIBLE
                and not str(c.get("field") or "").startswith(_CUSTOM_PREFIX)
            }
        )
        if not restore:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Nothing on this change can be reverted here"
                    + (f"; {skipped} must be undone by moving the task." if skipped
                       else ".")
                ),
            )

        # WS-MCP EOS-4. The fields whose text moves back, read before the write.
        moved_back = [
            f for f in ("title", "description")
            if f in restore
            and (getattr(task, f, None) or "") != (restore[f] or "")
        ]
        await update_row(db, "pm_tasks", str(task.id), restore)
        # The ONE field_change door (WS-27w). `extra_meta` marks this as a
        # revert, which also exempts it from description coalescing — undoing
        # an edit must never be folded into the edit it undoes.
        await record_field_change(
            db, created_by=actor(user), task_id=str(task.id),
            changes=[
                {"field": f, "old": c.get("new"), "new": c.get("old")}
                for c in changes for f in [c.get("field")]
                if f in restore or (
                    custom_restored is not None
                    and str(f or "").startswith(_CUSTOM_PREFIX)
                )
            ],
            extra_meta={"reverted_activity_id": activity_id},
        )
        task_id = str(task.id)
        reverted = sorted(
            [k for k in restore if k != "custom_fields"]
            + [
                str(c["field"]) for c in changes
                if str(c.get("field") or "").startswith(_CUSTOM_PREFIX)
            ]
        )

    # WS-MCP EOS-4. A revert of the title or the description is an edit of it,
    # so the open run hears of it, AFTER the commit. Imported here, as `tasks`
    # does.
    from gateway.routes.projects import agent_notices

    await agent_notices.notify_task_changed(user, [(task_id, moved_back)])
    await emit("pm.task.updated", {"task_id": task_id})
    return {"task_id": task_id, "reverted": reverted, "skipped": skipped}
