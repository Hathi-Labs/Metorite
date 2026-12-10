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

The lock is ``FOR NO KEY UPDATE``, so it never blocks the insert of a message
or of a participant row. Two transactions that take it wait for each other.

**Who calls it.** ``acb_skills.egress.mark_team_chat_read`` is the one caller
of :func:`mark_chat`. A tool calls that seam BEFORE it gives a message.

Each function binds the tenant of its caller (R5). It comes from the run
binding or from the session, never from a request field. Fences:
``tests/unit/test_team_chats_guards.py`` and
``tests/unit/test_team_chats_guards_r8.py`` (R8).
"""

from __future__ import annotations

from typing import Any

from acb_common import get_logger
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

#: The mark. Only a solo chat of the member of the run takes it, and the first
#: read keeps its time.
_MARK_SQL = (
    "UPDATE chat_session AS s "
    "SET team_chat_read_at = COALESCE(s.team_chat_read_at, now()) "
    "WHERE s.id = :sid AND lower(btrim(s.user_id)) = lower(btrim(:member)) AND "
    + SOLO_ROOM_SQL + " RETURNING s.id"
)

_USED_SQL = (
    "SELECT 1 FROM chat_session WHERE id = :sid AND team_chat_read_at IS NOT NULL"
)


async def mark_chat(organization_id: str, session_id: str, member: str) -> bool:
    """Record that *member*'s chat *session_id* read a team chat. True when the
    record holds.

    False when the chat has no row in the org, when it is the chat of another
    member, or when another person can read it. Then the caller must give no
    message. A fault raises, and ``egress.mark_team_chat_read`` reads it as
    False.
    """
    if not (member or "").strip():
        return False
    async with tenant_session(organization_id) as db:
        if (await db.execute(text(_LOCK_SQL), {"sid": session_id})).first() is None:
            return False
        marked = (await db.execute(
            text(_MARK_SQL), {"sid": session_id, "member": member})).first()
    if marked is None:
        _log.info("team_chat.mark_refused_not_solo")
    return marked is not None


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


async def chat_used_team_chat(organization_id: str | None, session_id: str | None) -> bool:
    """True when the chat *session_id* of the org read a team chat.

    No session is False, because there is no chat. No org is True, and so is a
    fault of the read. The caller then keeps nothing of the chat (fail closed).
    """
    sid = str(session_id or "").strip()
    if not sid:
        return False
    org = str(organization_id or "").strip()
    if not org:
        return True
    try:
        async with tenant_session(org) as db:
            return (await db.execute(text(_USED_SQL), {"sid": sid})).first() is not None
    except Exception as exc:  # the record names the class only
        _log.warning("team_chat.mark_unread", error_type=type(exc).__name__)
        return True
