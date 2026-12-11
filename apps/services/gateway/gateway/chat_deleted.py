"""A deleted chat stays deleted (task 6075).

A member may delete a chat while a run of it still answers, or while another
tab still shows it. No later write may make the chat row again: the chat would
come back, and each mark of the old row would be lost.

Two mechanisms hold that:

1. **The row itself.** A writer that knows that its chat had a row takes
   :func:`hold_row` first. It locks the row in the transaction of the write,
   so a delete waits for the write, or the write finds no row and raises
   :class:`ChatDeleted`. No check can go stale between the two. The run start
   and the run end use it (``chat._ensure_session(make=False)``).
2. **The mark.** Only a door that may make a NEW chat needs more, because "no
   row" is its normal case. The delete route writes a Redis key for the id
   BEFORE it deletes the row. Such a door reads the row first and the mark
   second. So a door that finds no row because of a delete always finds the
   mark. A mark of a chat whose delete failed changes nothing, because its row
   is still there.

The key carries the org through ``acb_common.tenant_redis`` (R5), so the mark
of one tenant never reaches another. It fails soft: with no Redis, an id
counts as not deleted, and mechanism 1 still holds.

No client uses the id of a deleted chat again. Each client mints a random id,
the server mints a run id or a message id, and no surface undoes a delete.

Fences: ``tests/unit/test_chat_delete_stays_r8.py`` (R8) and
``lib/chatRefusal.test.ts``.
"""
from __future__ import annotations

import asyncio
from typing import Any

from acb_common import get_logger

_log = get_logger("gateway.chat_deleted")

#: How long the mark of a deleted chat lives. A tab that shows the chat for
#: longer than this can save it as a new chat.
MARK_TTL_S = 30 * 24 * 3600
#: How long a door waits for Redis before it counts the id as not deleted.
REDIS_WAIT_S = 1.0

#: The one sentence for the member. ``CHAT_REFUSAL_WORDS.deleted`` in
#: ``lib/runErrors.ts`` holds the words that the chat shows.
DELETED_WORDS = "This chat was deleted. Start a new chat."


class ChatDeleted(Exception):
    """The chat of a write has no row any more. Nothing was written."""


def _key(session_id: str) -> Any:
    from acb_common.tenant_redis import key

    return key("chat-deleted", session_id)


async def mark(session_id: str, organization_id: str | None) -> None:
    """Say that the member deletes *session_id*. Call it before the delete.
    Never raises."""
    if not organization_id or not session_id:
        return
    try:
        from acb_common.tenant_redis import get_tenant_redis, organization_scope

        with organization_scope(str(organization_id)):
            await asyncio.wait_for(
                get_tenant_redis().set(_key(session_id), "1", ex=MARK_TTL_S), REDIS_WAIT_S,
            )
    except Exception as exc:
        _log.warning("chat_deleted.mark_failed", session_id=session_id[:12],
                     error=type(exc).__name__)


async def marked(session_id: str, organization_id: str | None) -> bool:
    """True when the id has the mark of a delete. Never raises, and fails soft.

    It means something only for an id with no row. Read the row FIRST."""
    if not organization_id or not session_id:
        return False
    try:
        from acb_common.tenant_redis import get_tenant_redis, organization_scope

        with organization_scope(str(organization_id)):
            return bool(await asyncio.wait_for(
                get_tenant_redis().exists(_key(session_id)), REDIS_WAIT_S,
            ))
    except Exception as exc:
        _log.warning("chat_deleted.read_failed", session_id=session_id[:12],
                     error=type(exc).__name__)
        return False


def hold_row(s: Any, session_id: str) -> None:
    """Lock the chat row for the transaction of the bound session *s*.

    Raises :class:`ChatDeleted` when there is none. The lock is the one that a
    foreign key takes, so writers never wait for each other, and a delete waits
    for the writer.
    """
    from sqlalchemy import text

    if s.execute(
        text("SELECT 1 FROM chat_session WHERE id = :id FOR KEY SHARE"), {"id": session_id},
    ).first() is None:
        raise ChatDeleted(session_id[:12])


def row_exists(session_id: str, organization_id: str | None) -> bool | None:
    """Whether the chat has a row in the caller's tenant. None: cannot tell."""
    from acb_graph import tenant_session
    from sqlalchemy import text

    try:
        with tenant_session(organization_id) as s:
            return s.execute(
                text("SELECT 1 FROM chat_session WHERE id = :id"), {"id": session_id},
            ).first() is not None
    except Exception as exc:
        _log.warning("chat_deleted.row_read_failed", session_id=session_id[:12],
                     error=type(exc).__name__)
        return None


async def run_chat_is_gone(
    session_id: str, organization_id: str | None, *, had_row: bool,
) -> bool:
    """True when the chat of a run was deleted while the run worked.

    *had_row* says that the run started on a chat with a row. Then no row now
    is a delete, by the member, by an erase or by a retention job. Without it,
    only the mark can tell a deleted chat from one that never had a row.
    """
    if await asyncio.to_thread(row_exists, session_id, organization_id) is not False:
        return False
    gone = had_row or await marked(session_id, organization_id)
    if gone:
        _log.info("chat_deleted.run_saved_nothing", session_id=session_id[:12])
    return gone


async def refuse_if_deleted(
    room: Any, session_id: str | None, organization_id: str | None,
) -> None:
    """Raise 410 when *session_id* is a chat that the member deleted.

    A door that may make a chat row calls it after its room check. *room* is
    that check's answer: a room with a row costs nothing here. ``None`` (no
    room check) reads the row first.
    """
    if not session_id:
        return
    if room is not None:
        if not getattr(room, "unknown_session", False) or getattr(room, "resolve_failed", False):
            return
    elif await asyncio.to_thread(row_exists, session_id, organization_id) is not False:
        return
    if await marked(session_id, organization_id):
        refuse(session_id)


def refuse(session_id: str) -> None:
    """Raise the 410 of a deleted chat."""
    from fastapi import HTTPException

    _log.info("chat_deleted.refused", session_id=session_id[:12])
    raise HTTPException(
        status_code=410, detail={"error": "chat_deleted", "message": DELETED_WORDS},
    )


async def stop_run(session_id: str, organization_id: str | None) -> None:
    """Stop the live run of a chat that was just deleted. Never raises.

    The same Stop as the member's button (``stream_relay.cancel_run``), which
    refuses a run of another org. Nothing depends on it: a run that goes on
    saves nothing.
    """
    try:
        from orchestrator.stream_relay import cancel_run, get_detached_task, is_active

        if get_detached_task(session_id) is None and not await asyncio.wait_for(
            is_active(session_id, organization_id=organization_id), REDIS_WAIT_S,
        ):
            return
        await cancel_run(session_id, organization_id=organization_id)
    except Exception as exc:
        _log.warning("chat_deleted.stop_failed", session_id=session_id[:12],
                     error=type(exc).__name__)
