"""Tasks ⇄ email — propagate completion across the commitment link.

A task captured from a sent-reply commitment (or any email capture) carries an
``origin`` linking it back to the email thread (``origin.kind == 'email'`` with a
``thread_id``). This module keeps the two "done" states in sync, both ways:

  task closed  → email thread marked Done   (``propagate_task_done_to_thread``)
  thread Done  → linked open tasks closed   (``propagate_thread_done_to_tasks``)

Both directions are GUARDED against a ping-pong loop: each only writes the OTHER
side, and only when that side isn't already in the terminal state. So closing a
task marks the thread Done; the thread going Done then finds the task already
DONE and stops — one hop each way, no oscillation.

**The labels of the thread come after the commit** (task 6520). The first
direction writes the status row and nothing else. It hands back a
:class:`ThreadMarkedDone`, and the route gives that to
:func:`queue_label_step` after its transaction commits. A label job inside the
transaction needs a second connection. It then waits for the message rows of a
rules job that waits for the status row of the tick, and Postgres sees no
deadlock.

These run best-effort (a failure to propagate never fails the originating
action). Only ``complete_for_member`` in ``routes/projects/personal.py``
calls the first one. Three paths reach that helper: the tick
(``POST /projects/tasks/{id}/complete``), organize do-now
(``organize_my_task``, kind ``do-now``), and
``item_lens._PmLens.mark_done_by_thread``, which closes the tasks of a thread
that is already Done. A status move through ``PATCH /projects/tasks/{id}`` (a
board drag, the MCP tool ``set_task_status``) does NOT mark the thread Done.
The owner chose that on 2026-11-11 (MCP task 1095, option A). The email
resolve path calls the second one. Fence: ``test_task_linked_email.py``
``test_only_the_tick_modules_reach_the_done_hop``. Kept in the tasks package because the linkage lives on the task's
``origin``, whichever store holds it (``item_source``, WS-39 S6d); the email
side imports lazily to avoid a package cycle.
"""

from __future__ import annotations

import uuid
from typing import Any, NamedTuple

from acb_common import get_logger
from fastapi import BackgroundTasks
from sqlalchemy import text

_log = get_logger("gateway.tasks.email_link")


def _thread_from_origin(origin: Any) -> tuple[str, str] | None:
    """(account_id, thread_id) from a task's origin, or None if it isn't an
    email-linked item with a usable thread. ``origin`` may be a dict (asyncpg
    JSONB) or a JSON string depending on the driver path.

    ``account_id`` must parse as a UUID, and the canonical form comes back.
    ``email_accounts.id`` is a UUID column, so Postgres refuses any other
    string. That error would fail the task read for every reader, and it
    would leave the transaction of a tick unusable (MCP task 1095)."""
    if not origin:
        return None
    if isinstance(origin, str):
        import json  # noqa: PLC0415
        try:
            origin = json.loads(origin)
        except Exception:
            return None
    if not isinstance(origin, dict) or origin.get("kind") != "email":
        return None
    account_id = str(origin.get("account_id") or "").strip()
    thread_id = str(origin.get("thread_id") or "").strip()
    if not account_id or not thread_id:
        return None
    try:
        account_id = str(uuid.UUID(account_id))
    except ValueError:
        return None
    return account_id, thread_id


async def _closer_owns_mailbox(db: Any, account_id: str, closer_email: str) -> bool:
    """True when ``closer_email`` owns the mailbox ``account_id``.

    The comparison ignores case, because the closer's email reaches this module
    lowercased (the callers of ``complete_for_member`` lower it) while
    ``email_accounts.user_id`` keeps the case of the session address that
    connected the mailbox. ``app_user`` is unique on ``lower(email)``
    (migration 162), so ignoring case cannot match a second member."""
    if not closer_email:
        return False
    row = (await db.execute(text(
        "SELECT 1 FROM email_accounts "
        "WHERE id = :aid AND LOWER(user_id) = LOWER(:uid)"
    ), {"aid": account_id, "uid": closer_email})).fetchone()
    return row is not None


async def linked_email_of(
    db: Any, origin: Any, viewer_email: str,
) -> dict[str, str] | None:
    """``{account_id, thread_id}`` of the email thread that a task links to, or
    None. IDS ONLY: no subject, no text, no address (MCP task 1095).

    The link shows only to the member who owns the mailbox. That is the same
    guard as :func:`propagate_task_done_to_thread` (D-EM-4). A member who does
    not own the account gets None, so the id of a mailbox does not leak to a
    reader of a shared task. The ids come from the task row, never from the
    request."""
    link = _thread_from_origin(origin)
    if link is None or not await _closer_owns_mailbox(db, link[0], viewer_email):
        return None
    return {"account_id": link[0], "thread_id": link[1]}


class ThreadMarkedDone(NamedTuple):
    """The email thread that a closed task marked Done. ``written_at`` is
    ``label_settle.status_stamp`` of that write, so the label step can see a
    newer status."""

    account_id: str
    thread_id: str
    written_at: Any
    #: The stamp of ``stale_labels.before_act`` (task 6501).
    act_at: Any = None


def queue_label_step(
    background: BackgroundTasks, marked: ThreadMarkedDone | None,
) -> None:
    """Start the label step of a committed tick, in the background of the
    request. Nothing to do on None.

    ⚠️ Call it AFTER the block of the tick, never inside it. A tick that rolls
    back then starts no label step. The step runs after the answer, inside the
    tenant scope of the request, as the label job of the resolve route does. It
    never raises (``replyzero.settle_closed_task``)."""
    if marked is None:
        return
    # Lazy: the email package must not load with the tasks package (cycle).
    from gateway.routes.email.automation import settle_closed_task
    act = {} if marked.act_at is None else {"act_at": marked.act_at}
    background.add_task(settle_closed_task, *marked[:3], **act)


async def propagate_task_done_to_thread(
    db: Any, item_row: Any, *, closer_email: str,
) -> ThreadMarkedDone | None:
    """A task just closed. When it links back to an email thread, write the
    status Done (Reply Zero DONE) on that thread.

    Returns a :class:`ThreadMarkedDone` when this call marked the thread Done,
    and None when it changed nothing. The tick writes its timeline line from
    that answer (MCP task 1095), so a no-op writes no line.

    ⚠️ It writes the status only (task 6520). It calls no provider, it opens no
    second session, and it takes no message row. The caller gives the answer to
    :func:`queue_label_step` after its commit. Fence: ``tick-writes-status-only``
    in ``tests/unit/test_email_label_settle.py``.

    Guarded: no-op if the thread is already DONE, so the reverse propagation
    (thread Done → close tasks) that may follow finds nothing to do. Best-effort.
    Does NOT commit — the caller owns the transaction (so a task-patch and this
    write land together). The caller runs it in a savepoint, so an SQL error here
    does not abort that transaction.

    ⚠️ Owner guard (D-EM-4, EM-T2c item 8): a task can be shared, so the member
    who closes it may not own the mailbox in its origin. Then this function
    skips the mailbox write and logs ``tasks.email_link.not_owner``. The task
    close itself stands. ``closer_email`` is keyword-only with no default, so a
    new caller must name who closes the task. Fence:
    ``tests/unit/test_email_chat_context_owner.py`` (R8)."""
    link = _thread_from_origin(getattr(item_row, "origin", None))
    if link is None:
        return None
    account_id, thread_id = link

    if not await _closer_owns_mailbox(db, account_id, closer_email):
        _log.info(
            "tasks.email_link.not_owner",
            account_id=account_id, task_id=str(getattr(item_row, "id", "") or ""),
        )
        return None

    # Already Done? Nothing to do — and critically, don't start a second label
    # step (that's what would ping-pong with the reverse direction).
    cur = (await db.execute(text(
        "SELECT status FROM email_thread_status "
        "WHERE account_id = :aid AND thread_id = :tid"
    ), {"aid": account_id, "tid": thread_id})).fetchone()
    if cur is not None and cur.status == "DONE":
        return None

    # Lazy: the email package must not load with the tasks package (cycle).
    from gateway.routes.email.automation import stale_labels
    from gateway.routes.email.automation.label_settle import status_stamp

    # Task 6501: with its flag on, it locks the status row that the next
    # statement writes, and reads the labels. It takes no message row.
    memory = await stale_labels.before_act(db, account_id, thread_id, "DONE")
    if cur is not None:
        await db.execute(text(
            "UPDATE email_thread_status SET status = 'DONE', "
            f"classified_at = now(), reason = 'Task completed'{memory.sets} "
            "WHERE account_id = :aid AND thread_id = :tid"
        ), {"aid": account_id, "tid": thread_id, **memory.params})
    else:
        # Heuristic mode (no stored status yet) — create one as DONE, anchored
        # on the thread's latest message (mirrors resolve_thread's create path).
        lm = (await db.execute(text(
            "SELECT id, received_at FROM email_messages "
            "WHERE account_id = :aid AND thread_id = :tid "
            "ORDER BY received_at DESC NULLS LAST LIMIT 1"
        ), {"aid": account_id, "tid": thread_id})).fetchone()
        await db.execute(text(
            "INSERT INTO email_thread_status (account_id, thread_id, status, "
            f"last_message_id, last_message_at, reason{memory.cols}) "
            f"VALUES (:aid, :tid, 'DONE', :lmid, :lmat, 'Task completed'{memory.vals}) "
            "ON CONFLICT (account_id, thread_id) "
            f"DO UPDATE SET status = 'DONE', classified_at = now(){memory.sets}"
        ), {"aid": account_id, "tid": thread_id, **memory.params,
            "lmid": lm.id if lm else None,
            "lmat": lm.received_at if lm else None})

    return ThreadMarkedDone(
        account_id, thread_id, await status_stamp(db, account_id, thread_id),
        memory.written_at)


async def propagate_thread_done_to_tasks(
    db: Any, uid: str, account_id: str, thread_id: str,
) -> list[str]:
    """An email thread was just marked Done — close any OPEN tasks captured from
    it (a commitment or an inbound capture on the same thread). Returns the ids
    of the tasks it closed (may be empty).

    Guarded: only touches tasks that aren't already DONE/TRASH, so the forward
    propagation (task Done → thread Done) that fired first finds the thread
    already handled and this finds nothing new. Best-effort; caller commits.

    ⚠️ Mailbox guard (task 5153, D-EM-4): only the tasks whose
    ``origin.account_id`` is ``account_id`` close. One thread id can be in two
    mailboxes, and the member's My Tasks include tasks of a colleague's
    mailbox that are assigned to her. An empty ``account_id`` closes nothing
    and logs ``tasks.email_link.thread_done_no_mailbox``. It never falls back
    to the match with no mailbox. A task with no ``account_id`` in its origin
    does not close. Fence: ``tests/unit/test_thread_done_mailbox_r8.py``."""
    if not thread_id:
        return []
    if not str(account_id or "").strip():
        _log.info("tasks.email_link.thread_done_no_mailbox")
        return []
    from gateway.routes.tasks.item_source import item_source

    return await item_source().mark_done_by_thread(
        db, uid, str(thread_id), account_id=str(account_id))
