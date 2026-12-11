"""The chats that read a team chat (TC-3a, task 6044).

Spec: ``project-docs/specs/team_chats.md`` §6.1, §7.3 and D-TCH-8. Only a
person whom the admin names may read a group (D271). An AI chat that read a
group holds its messages. So two doors must close: the share of that chat, and
the save of that chat to memory.

**The fact.** ``chat_session.team_chat_read_at`` holds the time of the first
read. NULL is a chat that read no team chat. The mark of
``acb_skills.egress`` in Redis says that a chat read outside text of ANY kind,
also mail, and a chat that read mail may be shared. So the doors read this
column, and never the Redis mark. Nothing clears the column. A delete of the
chat deletes it.

**One order for the mark and the share.** :func:`mark_chat` and
:func:`refuse_share` each lock the ``chat_session`` row first
(:data:`_LOCK_SQL`), in the transaction that then writes:

* The mark came first: the share waits, reads the column, and refuses.
* The share came first: the mark waits, then reads the people of the chat in
  a NEW statement. The chat is not solo any more, so the mark writes nothing
  and the caller gives no message.

**One transaction for the column and the mark in Redis.** :func:`mark_chat`
sets the mark in Redis (*before_commit*) before its own commit. A Redis fault
rolls the column back, so a chat that read nothing can still be shared.

The lock is ``FOR NO KEY UPDATE``, so it never blocks the insert of a message
or of a participant row. Two transactions that take it wait for each other.

**A chat that comes back.** A member can delete a chat while a run of it goes
on, or while another tab still shows it. The run then saves its answer, or the
tab saves its messages, and a new row of the same id appears with no column
set. So the mark outlives the row: :func:`mark_chat` remembers the chat in this
process, and :func:`keep_mark` writes the column back, in the transaction of
each writer that can make the row. After a restart, :func:`recall` takes it from
the mark in Redis.

**Who calls it.** ``acb_skills.egress.mark_team_chat_read`` is the one caller
of :func:`mark_chat`. A tool calls that seam BEFORE it gives a message.

Each function binds the tenant of its caller (R5). It comes from the run
binding or from the session, never from a request field. Fences:
``tests/unit/test_team_chats_guards.py`` and
``tests/unit/test_team_chats_guards_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import threading
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from typing import Any

from acb_common import get_logger
from acb_skills.egress import TeamChatMark, redis_names_team_chat
from fastapi import HTTPException
from sqlalchemy import text

from gateway.db import tenant_session
from gateway.rooms import SOLO_ROOM_SQL

_log = get_logger("gateway.team_chat_mark")

#: The answer of a share that this module refuses. The Share dialog shows it
#: as it is (``ShareSheet.tsx``, through ``lib/rooms.ts``).
SHARE_REFUSED = (
    "This chat used a team chat, so it can't be shared. "
    "Start a new chat to share something else."
)

#: The first statement of the mark and of the share. It locks the row, and it
#: is a statement of its own on purpose. After a lock wait, the NEXT statement
#: reads with a new snapshot, so it sees what the other transaction wrote.
_LOCK_SQL = (
    "SELECT team_chat_read_at FROM chat_session WHERE id = :sid FOR NO KEY UPDATE"
)

#: Whose chat it is, and whether only that member reads it. It runs under the
#: lock, so a share that comes later sees the mark.
_WHO_SQL = (
    "SELECT lower(btrim(s.user_id)) = lower(btrim(:member)) AS mine, "
    + SOLO_ROOM_SQL + " AS solo FROM chat_session s WHERE s.id = :sid"
)

#: The mark. The first read keeps its time.
_MARK_SQL = (
    "UPDATE chat_session SET team_chat_read_at = COALESCE(team_chat_read_at, now()) "
    "WHERE id = :sid"
)

_STATE_SQL = (
    "SELECT team_chat_read_at IS NOT NULL AS used FROM chat_session WHERE id = :sid"
)

#: The answers of :func:`chat_state`.
USED = "used"        # the chat read a team chat
CLEAR = "clear"      # the chat read none, or no chat was named
GONE = "gone"        # no such chat in the org: a deleted chat, or a workflow
UNKNOWN = "unknown"  # no org, or a fault of the read


#: The most seconds that *before_commit* may take. The Redis client has no
#: timeout of its own, and this transaction holds the row of the chat.
BEFORE_COMMIT_S = 2.0


#: The chats that :func:`keep_mark` knows, ``(org, session)``, the newest
#: :data:`REMEMBERED_MAX`. True for a mark that landed in this process, and
#: False for one that :func:`recall` took from Redis. A mark that rolled back
#: is never True.
_REMEMBERED: OrderedDict[tuple[str, str], bool] = OrderedDict()
_REMEMBERED_LOCK = threading.Lock()
REMEMBERED_MAX = 16384

#: The column of a chat that came back. It changes no chat that holds it. A
#: mark from Redis counts only for a row that THIS transaction made: its
#: ``created_at`` is the ``now()`` of the transaction. Redis can hold a mark
#: whose column rolled back (a slow answer), and that chat read nothing.
_KEEP_SQL = (
    "UPDATE chat_session SET team_chat_read_at = now() "
    "WHERE id = :sid AND team_chat_read_at IS NULL "
    "AND (CAST(:landed AS boolean) OR created_at = now())"
)


def _key(organization_id: str | None, session_id: str | None) -> tuple[str, str]:
    return str(organization_id or "").strip().lower(), str(session_id or "").strip()


def _remember(organization_id: str | None, session_id: str | None, *, landed: bool) -> None:
    key = _key(organization_id, session_id)
    if not all(key):
        return
    with _REMEMBERED_LOCK:
        _REMEMBERED[key] = landed or _REMEMBERED.get(key, False)
        _REMEMBERED.move_to_end(key)
        while len(_REMEMBERED) > REMEMBERED_MAX:
            _REMEMBERED.popitem(last=False)


def keep_mark(s: Any, organization_id: str | None, session_id: str) -> None:
    """Set the column again on a chat that came back after its delete.

    Each writer that can make a ``chat_session`` row calls it, in the same
    transaction and with the sync ``acb_graph`` session *s*. A chat that this
    process did not mark costs one lookup in memory.
    """
    with _REMEMBERED_LOCK:
        landed = _REMEMBERED.get(_key(organization_id, session_id))
    if landed is not None:
        s.execute(text(_KEEP_SQL), {"sid": session_id, "landed": landed})


async def recall(organization_id: str | None, session_id: str) -> None:
    """After a restart: take the mark of the chat from Redis, for
    :func:`keep_mark`. Call it before a step that can make the row of a chat.
    Only the mark of a TEAM CHAT counts, so a chat that read mail is as before.
    A Redis fault keeps nothing, because a new chat must not depend on Redis.
    """
    if all(_key(organization_id, session_id)) and await redis_names_team_chat(
            str(organization_id), session_id):
        _remember(organization_id, session_id, landed=False)


class _NotMarked(Exception):
    """*before_commit* said no. It rolls the column back."""


async def mark_chat(
    organization_id: str, session_id: str, member: str, *,
    before_commit: Callable[[], Awaitable[bool]],
) -> TeamChatMark:
    """Record that *member*'s chat *session_id* read a team chat.

    ``OK`` only when the record holds. ``NOT_A_CHAT`` when the chat has no row
    in the org, or is the chat of another member. ``SHARED`` when another
    person can read it. *before_commit* runs after the write and before the
    commit, and a False rolls the write back (``UNAVAILABLE``). So does a wait
    of more than :data:`BEFORE_COMMIT_S`, and a fault, which raises. ``egress.mark_team_chat_read`` is the one caller.
    """
    try:
        async with tenant_session(organization_id) as db:
            if (await db.execute(text(_LOCK_SQL), {"sid": session_id})).first() is None:
                return TeamChatMark.NOT_A_CHAT
            who = (await db.execute(
                text(_WHO_SQL), {"sid": session_id, "member": member or ""})).first()
            if who is None or not who.mine:
                return TeamChatMark.NOT_A_CHAT
            if not who.solo:
                _log.info("team_chat.mark_refused_not_solo")
                return TeamChatMark.SHARED
            await db.execute(text(_MARK_SQL), {"sid": session_id})
            async with asyncio.timeout(BEFORE_COMMIT_S):
                if not await before_commit():
                    raise _NotMarked
    except (_NotMarked, TimeoutError):
        return TeamChatMark.UNAVAILABLE
    _remember(organization_id, session_id, landed=True)
    return TeamChatMark.OK


def refuse_share(s: Any, session_id: str) -> None:
    """Raise a 409 when the chat *session_id* read a team chat (D-TCH-8).

    The routes of ``routes/rooms.py`` call it FIRST, in the transaction that
    opens the chat to another person, with the sync ``acb_graph`` session *s*.
    It holds the row lock until that transaction ends. A fault of the read ends
    the transaction, so the chat stays as it was.
    """
    row = s.execute(text(_LOCK_SQL), {"sid": session_id}).first()
    if row is not None and row.team_chat_read_at is not None:
        _log.info("team_chat.share_refused")
        raise HTTPException(status_code=409, detail=SHARE_REFUSED)


async def chat_state(organization_id: str | None, session_id: str | None) -> str:
    """What the record says of the chat *session_id* of the org: :data:`USED`,
    :data:`CLEAR`, :data:`GONE` or :data:`UNKNOWN`. It never raises.

    Each caller decides what a missing chat means. The save on close keeps
    nothing of a chat that is gone, because the chat can have read a team chat
    before its delete. A workflow has no chat row, so a Knowledge write takes
    :data:`GONE` as clear.
    """
    sid = str(session_id or "").strip()
    if not sid:
        return CLEAR
    org = str(organization_id or "").strip()
    if not org:
        return UNKNOWN
    try:
        async with tenant_session(org) as db:
            row = (await db.execute(text(_STATE_SQL), {"sid": sid})).first()
    except Exception as exc:  # the record names the class only
        _log.warning("team_chat.mark_unread", error_type=type(exc).__name__)
        return UNKNOWN
    if row is None:
        return GONE
    return USED if row.used else CLEAR
