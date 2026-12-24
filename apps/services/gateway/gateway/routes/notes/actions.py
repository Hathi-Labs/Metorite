"""Action-item HITL — approve a draft item into a task, or reject it.

The Meeting→Task counterpart of tasks/capture_email.py's Email→Task flow
(spec §3.9). A meeting's draft ``action_item`` rows only become real tasks when
a human approves them. On approval the task is captured through the ONE task
seam, ``item_source()`` (WS-39 S8c), into the member's personal root as an
INBOX capture, with an ``origin`` provenance link back to the meeting.

The link back is ``action_item.dispatch_ref``, the column every other dispatch
kind already writes (migration 129). ``resulting_task_id`` stays NULL: it
carries a foreign key to the legacy ``task`` table (01_schema.sql), which
refuses a ``pm_tasks`` id. Idempotent twice over: an item that already has a
ref returns it, and a capture already made for the item (``origin
action_item_id``) is found before a second one is written.
"""

from __future__ import annotations

import json

from acb_auth import UserContext, get_current_user
from acb_common.brand import branded
from fastapi import Depends, HTTPException
from gateway.routes.notes.core import (
    OWNED_MEETING_PREDICATE,
    _log,
    _tenant_session,
    load_owned_meeting,
    router,
)
from pydantic import BaseModel
from sqlalchemy import text

#: The answer when a dispatch holds the item (task 4778).
CLAIM_BUSY = branded(
    "Metorite is working on this item in another tab or run. "
    "Refresh the page in a minute."
)


class ApproveResponse(BaseModel):
    action_id: str
    status: str
    resulting_task_id: str | None = None


#: The text that a member reads on a HELD email item (task 4829). A
#: regenerate holds a new email item when an email of the meeting acted
#: already and Metorite cannot prove that the item goes to another person:
#: the same address, the same recipient as written, an unknown recipient,
#: or an act whose address is unknown or changed since. The claim never
#: takes a held row, and approve refuses it. So no path acts on it.
DUPLICATE_ITEM = branded(
    "This meeting already has a sent or drafted email, and Metorite cannot "
    "prove that this item goes to another person. So no click sends this "
    "item. Look in the Sent and Drafts folders of your mailbox. If this "
    "email is new, send it from your mailbox. Then close this item with the "
    "reject (X) button."
)

#: The machine marker of a held row (review round 2 of task 4829). The
#: regenerate writes ``HELD_TOKEN + DUPLICATE_ITEM`` into ``dispatch_error``.
#: Each gate tests the token, never the text, so a change of the text or of
#: the brand never frees a held row. Do not change this string: rows in the
#: database carry it. It holds no ``%`` and no ``_``, so it is safe in LIKE.
#: Fence: ``tests/unit/test_notes_dispatch.py``.
HELD_TOKEN = "[held:duplicate] "

#: What the regenerate writes into ``dispatch_error`` of a held row.
HELD_MARKER = HELD_TOKEN + DUPLICATE_ITEM

#: The exact text that the first build of the hold (5aa5937dd) wrote, with no
#: token. A row that carries it is held too. Do not change it.
_HELD_LEGACY_TEXT = (
    "This meeting already has a sent or drafted email to this person, or "
    "the address is not an attendee of the meeting. So no click sends this "
    "item. Look in the Sent and Drafts folders of your mailbox. If this "
    "email is new, send it from your mailbox. Then close this item with the "
    "reject (X) button."
)

#: The SQL test of a held row. Bind ``HELD_PARAMS`` with it.
HELD_SQL = (
    "(dispatch_error IS NOT NULL AND (dispatch_error LIKE :held_like "
    "OR dispatch_error = :held_old))"
)
HELD_PARAMS = {"held_like": HELD_TOKEN + "%", "held_old": _HELD_LEGACY_TEXT}


def is_held(error: str | None) -> bool:
    """True when ``dispatch_error`` marks a held row (task 4829)."""
    return bool(error) and (
        str(error).startswith(HELD_TOKEN) or error == _HELD_LEGACY_TEXT
    )


def shown_error(error: str | None) -> str | None:
    """``dispatch_error`` as the member reads it: a held row shows
    ``DUPLICATE_ITEM``, with no token."""
    return DUPLICATE_ITEM if is_held(error) else error


#: The prefix of a dispatch claim in ``action_item.dispatch_ref`` (task 4778).
#: ``dispatch._claim`` writes ``claim:<uuid>`` before any outside act, so a
#: second tab, a retry or a racing approve-all cannot act on the item again.
#: A claim is NOT a result. It never means "sent", "drafted" or "task made".
CLAIM_PREFIX = "claim:"


#: A claim older than this is stale (task 4778). ``dispatch`` re-exports it.
#: A stale claim of a task or a document is taken again on a click. A stale
#: email claim never acts again, and reject may close it.
CLAIM_STALE_SECONDS = 600

#: The answer of reject on an email that was sent (task 4778 review round 1).
REJECT_SENT = "This email was sent already, so it cannot be rejected."


def is_claim(ref: str | None) -> bool:
    """True when ``ref`` is a dispatch claim, not the ref of a result."""
    return bool(ref) and str(ref).startswith(CLAIM_PREFIX)


def task_ref(action) -> str | None:
    """The task an action item already became, or None.

    ``dispatch_ref`` for a task captured since WS-39 S8c, and
    ``resulting_task_id`` for one written before it. Only a TASK's ref is a
    task id: an email's ref is ``sent:…`` and a document's is ``artifact:…``.
    A dispatch claim (``claim:…``, task 4778) is not a task id either.
    """
    if getattr(action, "resulting_task_id", None):
        return str(action.resulting_task_id)
    kind = getattr(action, "kind", None) or "task"
    ref = getattr(action, "dispatch_ref", None)
    if is_claim(ref):
        return None
    return str(ref) if kind == "task" and ref else None


async def _create_task_from_action(db, user_email: str, action, *, source: str | None) -> str:
    """Capture a task from an action_item row through the one seam; return its id.

    The task lands in the member's personal root as a stated INBOX capture
    (``insert_capture``, S8a's rule in ``create_personal_task``). The free-text
    ``due_hint`` is kept in the notes body rather than force-parsed into a date.

    ⚠️ Idempotent by ORIGIN, not only by the action row. ``_dispatch`` commits
    the task in one session and marks the row in a second, so a failure between
    the two used to leave a draft whose next dispatch wrote a second task.

    *source* is the ``pm_tasks.source`` of the task (task 6270). A member's
    click passes ``core.acting_task_source`` of the user. ``auto_dispatch``
    passes ``automation``, because nobody clicked.
    """
    from gateway.routes.tasks.item_source import item_source

    src = item_source()
    existing = await src.find_by_origin(
        db, user_email, "action_item_id", str(action.id))
    if existing is not None:
        return str(existing.id)
    notes = f"From meeting notes. Confidence {action.confidence:.0%}."
    if action.due_hint:
        notes += f" Due (as stated): {action.due_hint}."
    origin = {
        "kind": "meeting",
        "meeting_id": str(action.meeting_id),
        "action_item_id": str(action.id),
        "segment_ids": [str(s) for s in (action.segment_ids or [])],
    }
    return await src.insert_capture(db, user_email, {
        "title": action.description[:500],
        "description": notes,
        "disposition": "INBOX",
        "task_source": source,
    }, origin)


async def _load_action(db, action_id: str, owner_email: str | None):
    """The action item — if its meeting belongs to ``owner_email``. 404 else.

    An ``action_item`` has no owner of its own; it inherits the one on its
    meeting, so the scope is a join rather than a column. Written here, at the
    loader both single-item routes share, so neither can acquire the hole
    separately — the same shape ``load_owned_meeting`` has for meetings.

    404 and the same "action item not found" detail either way, matching
    ``dispatch.dispatch_action`` (``dispatch.py:614-622``): "exists but is not
    yours" confirms an id to whoever guessed it.
    """
    row = (
        await db.execute(
            text(
                "SELECT a.id, a.meeting_id, a.description, a.confidence, "
                "a.status, a.due_hint, a.segment_ids, a.resulting_task_id, "
                "a.kind, a.dispatch_ref, a.dispatch_error "
                "FROM action_item a JOIN meeting m ON m.id = a.meeting_id "
                f"WHERE a.id = :id AND {OWNED_MEETING_PREDICATE}"
            ),
            {"id": action_id, "owner": owner_email or ""},
        )
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="action item not found")
    return row


@router.post("/actions/{action_id}/approve")
async def approve_action(
    action_id: str,
    user: UserContext = Depends(get_current_user),
) -> ApproveResponse:
    """Promote a draft action item into a real task.

    Owner only. Two distinct harms, both closed by the loader: approving
    somebody else's item flips THEIR triage state to ``created``, and the
    task it writes is filed under ``user_id = the caller`` with the
    colleague's ``description`` copied into its title — an exfiltration with
    a durable row to show for it, not just a nuisance edit.
    """
    async with _tenant_session() as db:
        action = await _load_action(db, action_id, user.email)
        done = task_ref(action)
        if done:  # idempotent
            return ApproveResponse(
                action_id=action_id, status=action.status,
                resulting_task_id=done,
            )
        if is_claim(action.dispatch_ref):
            # Task 4778: a dispatch holds the item. Do not write over its
            # claim, because the dispatch can then not record its result.
            raise HTTPException(status_code=409, detail=CLAIM_BUSY)
        # Task 4829: a HELD repeat (the marker that a regenerate wrote) acts
        # on nothing. The chat tool ``notes_approve_action`` calls this route.
        if is_held(action.dispatch_error):
            raise HTTPException(status_code=409, detail=DUPLICATE_ITEM)
        # Task 6270: a dispatched run or a sandbox call stamps `agent`.
        from gateway.routes.projects.core import acting_task_source

        task_id = await _create_task_from_action(
            db, user.email or "anonymous", action,
            source=acting_task_source(user, "manual"))
        # `dispatch_ref`, never `resulting_task_id`: that column's foreign key
        # names the legacy `task` table and refuses a `pm_tasks` id.
        # Task 4778: the write is conditional. A dispatch that claimed the
        # item after the read above keeps its claim, and this route answers
        # 409. The raise rolls back the task of this transaction.
        marked = (
            await db.execute(
                text(
                    "UPDATE action_item SET status='created', dispatch_ref=:tid, "
                    "dispatched_at=now(), dispatch_error=NULL WHERE id=:id "
                    "AND (dispatch_ref IS NULL OR dispatch_ref = :tid) "
                    f"AND NOT {HELD_SQL} "
                    "RETURNING id"
                ),
                {"tid": task_id, "id": action_id, **HELD_PARAMS},
            )
        ).fetchone()
        if marked is None:
            raise HTTPException(status_code=409, detail=CLAIM_BUSY)
        await db.execute(
            text(
                "INSERT INTO audit_event (actor, action, target, payload) VALUES "
                "(:actor, 'notes.action_approved', :target, CAST(:p AS JSONB))"
            ),
            {
                "actor": user.email or "unknown",
                "target": f"action_item:{action_id}",
                "p": json.dumps({"task_id": task_id, "meeting_id": str(action.meeting_id)}),
            },
        )
    _log.info("notes.action_approved", action_id=action_id, task_id=task_id)
    return ApproveResponse(action_id=action_id, status="created", resulting_task_id=task_id)


@router.post("/actions/{action_id}/reject")
async def reject_action(
    action_id: str,
    user: UserContext = Depends(get_current_user),
) -> ApproveResponse:
    """Dismiss a draft action item. Owner only — the item is the owner's
    triage queue, and a rejection is not reversible through this API."""
    async with _tenant_session() as db:
        action = await _load_action(db, action_id, user.email)
        if task_ref(action):
            raise HTTPException(
                status_code=409, detail="already created as a task; cannot reject"
            )
        if str(action.dispatch_ref or "").startswith("sent:"):
            raise HTTPException(status_code=409, detail=REJECT_SENT)
        # Task 4778 review round 1: one conditional write. A LIVE claim (a
        # dispatch in flight) refuses with 409, as approve does. An UNSURE
        # claim (`dispatch_error` set) or a dead one (older than
        # CLAIM_STALE_SECONDS) may close: UNSURE_EMAIL tells the member to.
        # A sent email never turns rejected.
        done = (
            await db.execute(
                text(
                    "UPDATE action_item SET status='rejected' WHERE id=:id "
                    "AND (dispatch_ref IS NULL "
                    "OR (dispatch_ref NOT LIKE :claim_like "
                    "AND dispatch_ref NOT LIKE 'sent:%') "
                    "OR (dispatch_ref LIKE :claim_like "
                    "AND (dispatch_error IS NOT NULL OR dispatched_at < now() "
                    "- CAST(:stale AS integer) * interval '1 second'))) "
                    "RETURNING dispatch_ref"
                ),
                {"id": action_id, "claim_like": f"{CLAIM_PREFIX}%",
                 "stale": CLAIM_STALE_SECONDS},
            )
        ).fetchone()
        if done is None:
            raise HTTPException(status_code=409, detail=CLAIM_BUSY)
    return ApproveResponse(action_id=action_id, status="rejected")


class BulkApproveRequest(BaseModel):
    min_confidence: float = 0.8


class BulkApproveResponse(BaseModel):
    created: list[str] = []  # action_ids approved this call


@router.post("/meetings/{meeting_id}/actions/approve-all")
async def approve_all(
    meeting_id: str,
    body: BulkApproveRequest,
    user: UserContext = Depends(get_current_user),
) -> BulkApproveResponse:
    """Dispatch every draft action item at or above a confidence threshold —
    each to its kind's system (task / email / document), not all to tasks.

    Already safe at the seam — every item goes through ``_dispatch``, which
    refuses a cross-owner actor (PR #346) — so a colleague could never make
    this send anything. What it *could* do was read a colleague's draft items
    and get a 200 back, which said "your meeting, nothing qualified" where the
    truth was "not your meeting". The load is owner-scoped here so the answer
    is the same 404 the single-item routes give, and the item rows are never
    read at all. The ``_dispatch`` refusal stays: it is the seam, and this
    check is a second lock on one of its doors, not a replacement for it."""
    # Deferred import: dispatch imports helpers from this module.
    from gateway.routes.notes import dispatch as notes_dispatch

    async with _tenant_session() as db:
        meeting = await load_owned_meeting(
            db, meeting_id, user.email,
            columns="m.id, m.title, m.owner_email, m.attendees, "
                    "m.summary_md, m.start_at",
        )
        rows = (
            await db.execute(
                text(
                    notes_dispatch._ACTION_COLS
                    + "WHERE meeting_id=:mid AND status='draft' "
                    "AND resulting_task_id IS NULL AND dispatch_ref IS NULL "
                    f"AND NOT {HELD_SQL} "
                    "AND confidence >= :min"
                ),
                {"mid": meeting_id, "min": body.min_confidence,
                 **HELD_PARAMS},
            )
        ).fetchall()
    # Task 6270: a dispatched run or a sandbox call stamps `agent`.
    from gateway.routes.projects.core import acting_task_source

    created: list[str] = []
    for action in rows:
        ref, error = await notes_dispatch._dispatch(
            action, meeting, user.email or "anonymous", bound=True,
            task_source=acting_task_source(user, "manual"),
        )
        if error is None and ref is not None:
            created.append(str(action.id))
    if created:
        async with _tenant_session() as db:
            await db.execute(
                text(
                    "INSERT INTO audit_event (actor, action, target, payload) VALUES "
                    "(:actor, 'notes.actions_bulk_approved', :target, CAST(:p AS JSONB))"
                ),
                {
                    "actor": user.email or "unknown",
                    "target": f"meeting:{meeting_id}",
                    "p": json.dumps({"count": len(created), "min_confidence": body.min_confidence}),
                },
            )
    _log.info("notes.actions_bulk_approved", meeting_id=meeting_id, count=len(created))
    return BulkApproveResponse(created=created)
