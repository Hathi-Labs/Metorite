"""Chat history CRUD — Postgres-backed sessions and messages.

Endpoints
---------
GET    /chat/sessions                          List every room the caller is in
POST   /chat/sessions                          Upsert a session (create or update metadata)
PATCH  /chat/sessions/{session_id}             Update session title / preview / count
DELETE /chat/sessions/{session_id}             Delete session + all its messages (CASCADE)

GET    /chat/sessions/{session_id}/messages    Fetch messages the caller may read
POST   /chat/sessions/{session_id}/messages    Upsert a batch of messages
POST   /chat/sessions/{session_id}/supersede   An edit replaces the last message
POST   /chat/sessions/{session_id}/continue    Continue a held chat in a fresh chat (WT-1),
                                                or move a typed message to a new chat (CO-19a)
PUT    /chat/sessions/{session_id}/pin         Pin a chat for the caller (CO-11)
DELETE /chat/sessions/{session_id}/pin         Unpin a chat for the caller (CO-11)
PUT    /chat/sessions/{session_id}/topic       Move a chat into a topic, for the caller (CO-2b)

Authorization moved from ownership to membership (migration 138 + gateway/rooms.py).
Every predicate that used to be ``WHERE user_id = :uid`` is now "is this person
in this room", which is the same question when the room has one member. Two
paths were not gated at all before and are now: ``POST /chat/sessions`` could
overwrite any session's metadata by id, and ``POST .../messages`` could write
messages into any session id. Both were reachable by any authenticated user.

🔴 Every helper here opens ``acb_graph.tenant_session(organization_id)``, and
never the unbound ``get_session()`` (WS-27bm S15, ``projects_ai_chat.md``
§21). The chat tables are FORCE RLS in production. An unbound write was
refused on every save, so ``chat_message`` held no row. The tenant comes from
``UserContext.organization_id``, never from the request. With no tenant the
helper raises ``TenantUnbound``, and nothing falls back to an unbound session.
``tests/unit/test_chat_write_under_rls.py`` is the fence.

🔴 A bound read that finds no ``chat_session`` row is not yet a new session
(S15 fix round 1). A session of another tenant reads the same way, and its
unique index and the ``chat_message`` foreign key both ignore RLS. So a write
helper that sees no row asks ``rooms.session_exists_elsewhere`` first, and it
writes nothing under an id that exists in another tenant.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any, Literal, NamedTuple

from acb_auth import UserContext, get_current_user, require_feature_router
from acb_common import get_logger
from acb_common.assistant_profile import PROFILE_USED_EVENT
from acb_common.chat_continue_flag import continue_allowed, move_allowed
from acb_common.linear_text import unescape
from acb_common.pg_text import storable
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from gateway import chat_deleted, chat_topic
from gateway import chat_session_member as chat_pins
from gateway.rooms import (
    SESSION_VISIBLE_SQL,
    RoomAccess,
    SessionOfAnotherTenant,
    refuse_run_of_another_org,
    resolve_room_access,
    session_exists_elsewhere,
)
from pydantic import BaseModel, ConfigDict, Field, field_validator

_log = get_logger("gateway.chat")

router = APIRouter(
    prefix="/chat", tags=["chat"],
    dependencies=[require_feature_router("chat")],
)

# ---------------------------------------------------------------------------
# Pydantic request / response models
# ---------------------------------------------------------------------------

class SessionUpsertRequest(BaseModel):
    id: str
    agent_name: str = "orchestrator"
    title: str | None = None
    last_preview: str | None = None
    message_count: int = 0

    @field_validator("agent_name")
    @classmethod
    def _one_safe_segment(cls, value: str) -> str:
        """H-201 fix round 2 (P0). The workspace routes join the session's
        agent name onto ``repos/``, so ``../../..`` reached ``/``. The name
        must pass the one rule, ``agent_paths.AGENT_NAME_RE``. FastAPI turns
        the ``ValueError`` into a 422."""
        from acb_skills.agent_paths import require_agent_name

        return require_agent_name(value)


class SessionPatchRequest(BaseModel):
    title: str | None = None
    last_preview: str | None = None
    message_count: int | None = None
    #: D99 (migration 254). True archives the chat, False takes it back into
    #: the list, None leaves it. An archive keeps its first time.
    archived: bool | None = None


class MessageRecord(BaseModel):
    id: str
    #: The three roles the ``chat_message`` CHECK allows, and no other string
    #: (S14 fix round 1). The browser draws every role that is not ``user``
    #: as an agent reply, so a free-form role would pass as one. The route
    #: answers 422 for any other value, before any row is written.
    role: Literal["user", "assistant", "system"]
    content: str
    timestamp: int          # epoch-ms in JS; stored as timestamp_ms
    tool_events: list[Any] = []
    progress_lines: list[str] = []
    reasoning: str | None = None
    agent_state: dict[str, Any] | None = None
    custom_events: list[Any] = []
    #: Who produced this turn — a member's email, or an agent's registered name
    #: when ``author_kind == 'agent'``. Clients MAY send it; the server
    #: overrides it for human turns with the authenticated caller, because a
    #: client-supplied author is a client-supplied identity.
    #: A client write that names an agent can only UPDATE a row that the
    #: server created (WS-27bm S14, ``projects_ai_chat.md`` §20). It never
    #: inserts one.
    author_email: str | None = None
    author_kind: str | None = None      # human | agent | system


# ---------------------------------------------------------------------------
# Thin sync helpers (run in a thread to stay non-blocking)
# ---------------------------------------------------------------------------

#: The start of the id of a day's brief row (``chat_brief.brief_message_id``
#: writes ``brief-<YYYY-MM-DD>``). ``_upsert_messages`` refuses a sealing write
#: of such an id, so only ``chat_brief._post_row`` seals one (task 3564).
BRIEF_ID_PREFIX = "brief-"

#: The whole id of a brief row, as Postgres reads it: the rule of
#: ``isBriefRow`` in ``briefTurn.ts``, with each ``\d`` as ``[0-9]``.
#: ``assistant_summaries.BRIEF_ROW`` names the same shape in Python.
BRIEF_ID_SQL_PATTERN = "^brief-[0-9]{4}-[0-9]{2}-[0-9]{2}$"

#: The bound of the ids of a brief row on ``chat_message_pkey`` (review of
#: a26ff7dda). The regex cannot bound an index scan under a non-C collation,
#: so without this the probe reads each row of each chat. Each valid id sorts
#: inside it in C, in en_US.utf8 and in ICU, and the R8 suite checks each
#: collation that the server holds. ⚠️ Never ``>= 'brief-' AND < 'brief.'``:
#: en_US.utf8 skips the hyphen at first, so the real brief sorts after
#: ``'brief.'`` and the mark is lost.
BRIEF_ID_RANGE = ("brief-0000-00-00", "brief-9999-99-99")

#: Whether a chat holds the day's brief: the ``isBrief`` of the list (task
#: 3564). It reads only what the server writes and a member cannot write. A
#: client save inserts only a human row (S14), and the brief row is an agent
#: row. A client update of a sealed row is refused (S13). Only
#: ``chat_brief._post_row`` seals a row with a brief id, because
#: ``_upsert_messages`` refuses a fold of one. The mark is computed and never
#: stored, so it needs no migration. RLS binds the tenant of each row it reads.
#:
#: The probe reads one chat. ``BETWEEN`` gives ``chat_message_pkey`` the range
#: of ids, so the scan reads only the rows of the chat inside that range. The
#: regex stays the exact rule.
#:
#: ⚠️ A scalar subquery with ``LIMIT 1``, never ``EXISTS``. The planner can
#: turn an ``EXISTS`` of the list into ONE hashed scan of every
#: ``chat_message`` row of the tenant, for each list read. A scalar subquery
#: is never hashed. The R8 suite reads the plan.
#:
#: The mark belongs to the chat, not to the reader. A room that holds the
#: brief of another member reads true for each viewer, so the client folds a
#: chat only when ``isOwner`` is true too.
#: Fence: ``tests/unit/test_chat_sessions_is_brief_r8.py``.
_IS_BRIEF_SQL = (
    "COALESCE((SELECT true FROM chat_message b "
    "          WHERE b.session_id = s.id "
    f"           AND b.id BETWEEN '{BRIEF_ID_RANGE[0]}' AND '{BRIEF_ID_RANGE[1]}' "
    f"           AND b.id ~ '{BRIEF_ID_SQL_PATTERN}' "
    "            AND b.author_kind = 'agent' "
    "            AND b.run_final_at IS NOT NULL "
    "          LIMIT 1), false)"
)

#: The start of the id of the first row of an item chat (NDG-3,
#: ``proactive_reach.md`` §19.1): ``item-`` and 32 hex digits
#: (``shell.item_chat.item_message_id``).
ITEM_ID_PREFIX = "item-"
_ITEM_ID = re.compile(r"item-[0-9a-f]{32}")

#: Whether a chat is the chat of a My Day item. The rules of ``_IS_BRIEF_SQL``
#: hold here too: a sealed agent row that only the server writes, a bounded
#: range of ids, and a scalar subquery with ``LIMIT 1``, never ``EXISTS``. The
#: link on the card cannot be the mark, because it moves to a newer chat. A
#: client hides such a chat until the member writes in it.
#: Fence: ``tests/unit/test_item_chat_r8.py``.
_IS_ITEM_SQL = (
    "COALESCE((SELECT true FROM chat_message i "
    "          WHERE i.session_id = s.id "
    f"           AND i.id BETWEEN 'item-{'0' * 32}' AND 'item-{'f' * 32}' "
    "            AND i.id ~ '^item-[0-9a-f]{32}$' "
    "            AND i.author_kind = 'agent' "
    "            AND i.run_final_at IS NOT NULL "
    "          LIMIT 1), false)"
)

#: The session list of ``_get_sessions``. A module constant, so the R8 suite
#: reads the plan of this exact statement.
_SESSIONS_SQL = (
    "SELECT s.id, s.agent_name, s.title, s.last_preview, "
    "       s.message_count, s.created_at, s.updated_at, "
    "       s.user_id, COALESCE(s.visibility, 'private') AS visibility, "
    "       (SELECT count(*) FROM chat_session_participant p "
    "          WHERE p.session_id = s.id) AS participant_count, "
    # WS-62 CF-5 (review of #1216): whether a MEMBER wrote in it.
    # The brief row is an agent turn, so a chat that holds only
    # the brief reads false, and the nudge stays (§4.7). A scalar
    # subquery for the reason of ``_IS_BRIEF_SQL`` (task 3564). It reads
    # the rows of one chat by ``session_id`` until the first member row.
    "       COALESCE((SELECT true FROM chat_message m "
    "                 WHERE m.session_id = s.id AND m.role = 'user' "
    "                 LIMIT 1), false) AS has_user_message, "
    f"      {_IS_BRIEF_SQL} AS is_brief, "
    f"      {_IS_ITEM_SQL} AS is_item, "
    "       me.role AS my_role, s.archived_at, "
    # CO-13: the link of a chat that continues another one. The
    # title is found below, in this same result (§17.5).
    "       s.continued_from "
    "FROM chat_session s "
    # One join on the participant key, so no query per row.
    "LEFT JOIN chat_session_participant me "
    "  ON me.session_id = s.id AND me.subject = :uid "
    f"WHERE {SESSION_VISIBLE_SQL} "
    "ORDER BY s.updated_at DESC"
)


def _get_sessions(user_id: str, *, organization_id: str | None) -> list[dict]:
    """Every room this person can open, newest first.

    The list is the room list now, so it carries what the sidebar needs to
    distinguish "mine" from "shared with me" without a second round trip per
    row: the creator, the visibility, and how many people are in it.
    """
    from acb_graph import tenant_session  # noqa: PLC0415
    from sqlalchemy import text  # noqa: PLC0415

    # CO-11 (`chat_organization.md` §18): the caller's own pins, only with the
    # switch on. Off, the list sends today's one statement and today's keys.
    pins_on = chat_pins.pin_allowed(organization_id)
    pins: dict[str, Any] = {}
    # CO-2b (§6): the caller's own topic of each chat, only with the switch on.
    topics_on = chat_topic.topics_allowed(organization_id)
    topics: dict[str, Any] = {}
    with tenant_session(organization_id) as s:
        rows = s.execute(text(_SESSIONS_SQL), {"uid": user_id}).fetchall()
        if pins_on:
            pins = chat_pins.pinned_at_of(s, user_id)
        if topics_on:
            topics = chat_pins.topics_of_chats(s, [r.id for r in rows], user_id)
    # CO-13 (§17.5): the source of a continued chat is readable by this member
    # exactly when it is a row of this list. The list holds every row that
    # SESSION_VISIBLE_SQL passes, with no limit, under the bound tenant, so a
    # source of another org or one that the member cannot read is not here.
    # No second rule and no second query. A deleted source left a NULL link.
    readable = {r.id: r.title for r in rows}

    def _mark(link: str | None) -> dict | None:
        if not link:
            return None
        if link in readable:
            return {"id": link, "title": readable[link]}
        return {"id": None, "title": None}

    listed = [
        {
            "id": r.id,
            "agentName": r.agent_name,
            "title": r.title,
            "lastPreview": r.last_preview,
            "messageCount": r.message_count,
            "createdAt": r.created_at.isoformat(),
            "updatedAt": r.updated_at.isoformat(),
            "visibility": r.visibility,
            # The caller's own role, not the creator (S14 round 4). A room
            # with no participant row is still its creator's, the same rule
            # as resolve_room_access. A demoted creator is not an owner.
            "isOwner": (
                r.my_role == "owner"
                or (
                    r.user_id == user_id
                    and (
                        int(r.participant_count or 0) == 0
                        # Round 5: a non-email creator keeps the fallback.
                        or "@" not in (user_id or "")
                    )
                )
            ),
            # >1 means somebody else is in here too. The sidebar shows a shared
            # badge on exactly this signal, so it never lies about a solo thread.
            "participantCount": int(r.participant_count or 0),
            "hasUserMessage": bool(r.has_user_message),
            # Task 3564: the chat holds the day's brief (``_IS_BRIEF_SQL``).
            # The sidebar folds a brief chat with no member message.
            "isBrief": bool(r.is_brief),
            # D99 (migration 254): an archived chat stays in the list, and
            # the assistant shows it under "Archived".
            "archivedAt": r.archived_at.isoformat() if r.archived_at else None,
            # CO-13: null for a chat that continues nothing. An archived
            # source stays in the list, so it keeps its title and its link.
            "continuedFrom": _mark(r.continued_from),
        }
        for r in rows
    ]
    # NDG-3: only the chat of an item carries the key, so the answer of an org
    # with no such chat keeps its bytes.
    for item, r in zip(listed, rows, strict=True):
        if r.is_item:
            item["isItemChat"] = True
    if pins_on:
        # Only the caller's pin: a colleague in the same room reads none of
        # it. An archived chat reads as not pinned (`pin_fields`).
        for item, r in zip(listed, rows, strict=True):
            item.update(chat_pins.pin_fields(pins.get(r.id),
                                             archived=r.archived_at is not None))
    if topics_on:
        # Only the caller's topic, and only a topic that shows to the caller.
        # A colleague in the same room reads none of it (CO-2b). An archived
        # chat reads as no topic, as it reads as not pinned.
        for item, r in zip(listed, rows, strict=True):
            item.update(chat_pins.topic_fields(topics.get(r.id),
                                               archived=r.archived_at is not None))
    return listed


def _refuse_if_elsewhere(s: Any, session_id: str) -> bool:
    """Raise when ``session_id`` exists in another tenant. For a bound session.

    Returns True when the caller's tenant can see the session row, and False
    when the id exists nowhere. Raises ``SessionOfAnotherTenant`` otherwise,
    before any write.
    """
    from sqlalchemy import text

    visible = s.execute(
        text("SELECT 1 FROM chat_session WHERE id = :id"), {"id": session_id},
    ).first()
    if visible:
        return True
    if session_exists_elsewhere(s, session_id):
        _log.warning("chat.session_of_another_tenant", session_id=session_id[:12])
        raise SessionOfAnotherTenant(session_id[:12])
    return False


# ---------------------------------------------------------------------------
# A NEW chat never inherits files (H-227, fix round 3 of PR #616)
# ---------------------------------------------------------------------------
# A client chooses the id of a chat. Two ids reach files that are not the
# new chat's:
#
# 1. The id of a chat that a member deleted before the delete route purged
#    its files. Its thread folders, its loose files and their rows stay.
# 2. ``<agent>:<run id>``, the thread that the executor mints for a run with
#    no chat. The run id is in the card of its document, and before H-227
#    such a document was a row of the actor ``agent`` with that session.
#
# So every door that makes a chat session refuses an id with a colon, and
# purges the files of the id before the first row exists. Every client mints
# a chat id with ``crypto.randomUUID()`` (``lib/sessions.ts``), so no real id
# holds a colon. The server mints ``<agent>:<run id>`` and ``email-chat:...``
# itself, through none of these doors, and an existing row keeps its id.
#
# H-242 step 3 (``projects_ai_chat.md`` §22.9): ``POST /chat/sessions`` and
# the three run doors make a new chat through ONE step, :func:`open_new_session`.
# It takes the advisory lock of the id, checks again that no row exists,
# purges, and inserts the row, in one transaction. So a door that comes
# second waits, finds the row, and purges nothing of the first door's chat.


def refuse_run_shaped_id(session_id: str) -> None:
    """Refuse a NEW chat id with a colon (400). No chat can take a run's id."""
    if ":" in (session_id or ""):
        raise HTTPException(
            status_code=400,
            detail="A chat id cannot contain ':'. Start a new chat.",
        )


_NOT_STARTED = "This chat could not be started. Try again."


async def prepare_new_session(
    session_id: str, organization_id: str | None, *, db: Any = None,
) -> None:
    """Make *session_id* safe to create as a NEW chat. Call it before the row.

    It refuses a run's id (:func:`refuse_run_shaped_id`), then removes every
    file and row that the id left in the caller's organization
    (``workspace.purge_thread_files``). When that fails, it answers 503 and
    no row may be made, so the new chat never sees an old chat's files.
    *db* is the open session of :func:`open_new_session`, so the purge of the
    store runs in its transaction (H-242 step 3).
    """
    from gateway.routes.workspace import ThreadPurgeFailed, purge_thread_files

    refuse_run_shaped_id(session_id)
    try:
        await purge_thread_files(session_id, organization_id, db=db)
    except ThreadPurgeFailed:
        raise HTTPException(status_code=503, detail=_NOT_STARTED) from None


#: How long a new-chat step waits for the lock of its id (H-242 step 3).
#: The step that holds the lock purges one id, which takes far less time. A
#: longer wait answers 503, and the member tries again.
_NEW_CHAT_LOCK_TIMEOUT = "10s"


def _lock_chat_id(s: Any, session_id: str) -> None:
    """Take the lock of one chat id for the life of the transaction of *s*.

    A step that makes a chat with the id (:func:`open_new_session`) and a
    delete that keeps the files of one (:func:`_delete_and_keep`) both hold
    it, so the second waits and then reads what the first did. A wait past
    :data:`_NEW_CHAT_LOCK_TIMEOUT` raises.
    """
    from sqlalchemy import text

    s.execute(
        text("SELECT set_config('lock_timeout', :t, true)"),
        {"t": _NEW_CHAT_LOCK_TIMEOUT},
    )
    s.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended('chat_new:' || :id, 0))"),
        {"id": session_id},
    )


def _open_new_session_locked(
    session_id: str, organization_id: str, insert: Any,
) -> bool:
    """The body of :func:`open_new_session`, in one worker thread.

    The transaction stays inside one ``with`` block, so a cancelled request
    never leaves the lock held. The purge is async, so it runs to its end on
    a loop of this thread. The store calls (``session_paths``,
    ``file_history``, ``purge_files``) go through ``asyncio.to_thread``. So
    the one session crosses threads, one call after another and never at the
    same time. No code may run two calls on the session at once, for example
    with ``asyncio.gather``. Its store reads and deletes use this same
    session (``db=s``), so the step takes no second connection of the small
    sync pool, and two steps cannot starve each other.
    """
    from acb_graph import tenant_session  # noqa: PLC0415

    with tenant_session(organization_id) as s:
        _lock_chat_id(s, session_id)
        if _refuse_if_elsewhere(s, session_id):
            return False  # Another door made the row first, so it is no new chat.
        asyncio.run(prepare_new_session(session_id, organization_id, db=s))
        insert(s)
    return True


async def open_new_session(
    session_id: str, organization_id: str | None, *, insert: Any,
) -> bool:
    """Make the row of a NEW chat, safely. True when this call made the row.

    H-242 step 3. In one transaction, it takes the advisory lock of the id,
    checks again that the caller's tenant has no row, purges what the id left
    (:func:`prepare_new_session`), and calls *insert* with the session to
    write the row. A door that comes second waits on the lock, then finds the
    row and returns False with no purge. So no create purges the files of a
    run that another door started. Each door calls it: ``POST /chat/sessions``
    and the three run doors (``agent._prepare_if_new_thread``).

    A colon id answers 400. A failed purge, a failed insert or a lock wait
    that runs out answers 503, and no row is made. A row of another tenant
    raises ``SessionOfAnotherTenant``. With no tenant there is nothing to
    purge and no row to make, so it refuses a colon id and returns False, as
    the purge did before.
    """
    if not organization_id:
        refuse_run_shaped_id(session_id)
        return False
    try:
        return await asyncio.to_thread(
            _open_new_session_locked, session_id, organization_id, insert,
        )
    except (HTTPException, SessionOfAnotherTenant):
        raise
    except Exception as exc:
        _log.warning(
            "chat.new_session_failed", session_id=session_id[:12],
            error=type(exc).__name__,
        )
        raise HTTPException(status_code=503, detail=_NOT_STARTED) from None


def _session_is_new(session_id: str, *, organization_id: str | None) -> bool:
    """True when the caller's tenant has no row for *session_id*.

    Raises ``SessionOfAnotherTenant`` when the id is a row of another tenant.
    """
    from acb_graph import tenant_session  # noqa: PLC0415

    with tenant_session(organization_id) as s:
        return not _refuse_if_elsewhere(s, session_id)


def _upsert_session(
    user_id: str, req: SessionUpsertRequest, *, organization_id: str | None,
    channel: str | None = None, make: bool = True,
) -> None:
    """Create or update one session row, in the caller's tenant.

    ``make=False`` is for a chat that the caller knows has a row. It updates
    only, and raises ``chat_deleted.ChatDeleted`` when a delete took the row
    (task 6075).

    ``channel`` is for a SERVER caller only (WS-47 WAC-3 writes
    ``whatsapp``). It is a keyword and never a field of
    :class:`SessionUpsertRequest`, so no request body can set it. It marks a
    row that has no channel yet and that this ``user_id`` created, in the
    same transaction as the upsert. With no channel the SQL is exactly as
    before.
    """
    from acb_graph import tenant_session  # noqa: PLC0415

    with tenant_session(organization_id) as s:
        if not make:
            chat_deleted.hold_row(s, req.id)
        _upsert_session_rows(s, user_id, req, channel=channel)


def _upsert_session_rows(
    s: Any, user_id: str, req: SessionUpsertRequest, *, channel: str | None = None,
) -> None:
    """The body of :func:`_upsert_session`, on a bound session *s*.

    :func:`open_new_session` calls it too, so the new chat of ``POST
    /chat/sessions`` is written in the transaction of its lock (H-242).
    """
    from sqlalchemy import text  # noqa: PLC0415

    _refuse_if_elsewhere(s, req.id)
    s.execute(
        text(
            """
            INSERT INTO chat_session (id, user_id, agent_name, title, last_preview, message_count)
            VALUES (:id, :uid, :agent_name, :title, :last_preview, :message_count)
            ON CONFLICT (id) DO UPDATE SET
                agent_name    = EXCLUDED.agent_name,
                title         = COALESCE(EXCLUDED.title,        chat_session.title),
                last_preview  = COALESCE(EXCLUDED.last_preview, chat_session.last_preview),
                message_count = EXCLUDED.message_count,
                updated_at    = now()
            WHERE (
                   chat_session.user_id = :uid
                   -- S14 round 3: the creator only while the room has no
                   -- membership. An owner may have removed her. Round 5:
                   -- a non-email creator has no row, so it keeps the arm.
                   AND (
                       chat_session.user_id NOT LIKE '%@%'
                       OR NOT EXISTS (
                           SELECT 1 FROM chat_session_participant p0
                           WHERE p0.session_id = chat_session.id
                       )
                   )
               )
               OR EXISTS (
                   SELECT 1 FROM chat_session_participant p
                   WHERE p.session_id = chat_session.id
                     AND p.subject = :uid
                     AND p.role IN ('owner', 'member')
               )
            """
        ),
        {
            "id": req.id,
            "uid": user_id,
            "agent_name": req.agent_name,
            # The preview is the last reply, so it can hold a NUL too, and
            # a SETUP marker of the model (WS-54 fix round 4, item 2).
            "title": _storable_text(req.title),
            "last_preview": _storable_preview(req.last_preview),
            "message_count": req.message_count,
        },
    )
    if channel:
        s.execute(
            text(
                "UPDATE chat_session SET channel = :channel "
                "WHERE id = :id AND user_id = :uid AND channel IS NULL"
            ),
            {"channel": channel, "id": req.id, "uid": user_id},
        )


def _ensure_session(
    session_id: str,
    user_id: str,
    agent_name: str = "orchestrator",
    *,
    organization_id: str | None,
    make: bool = True,
) -> None:
    """Insert a minimal chat_session row IF one doesn't already exist.

    The authoritative run-end persistence (chat_fold) must be self-sufficient:
    a brand-new session whose first turn's client dies before the frontend's
    own session upsert lands would otherwise hit the chat_message → chat_session
    foreign key and silently lose the message (defeating P0-3). This creates
    the parent row on demand, owned by the acting user, and never clobbers an
    existing session's metadata (DO NOTHING on conflict).

    🔴 **It never raises a role** (S14 fix round 1, ``projects_ai_chat.md``
    §20.4 rule 10). The mint calls it at every run start, as the member who
    starts the run. That member may reach the room only through a group or
    an org grant. So the owner row goes in only for the creator of the
    session, and only while the room has no participant row at all. An
    owner may remove the creator, and a later run must not undo that
    (round 2). The primary agent row goes in only when the room has no
    primary.
    A browser-created session (``_upsert_session``) still gets both on its
    first run, because that writer makes neither.

    ⚠️ **It never brings a deleted chat back** (task 6075). A run whose chat
    had a row at its start passes ``make=False``. With no row it then raises
    ``chat_deleted.ChatDeleted`` and writes nothing.
    """
    from acb_graph import tenant_session  # noqa: PLC0415

    with tenant_session(organization_id) as s:
        if not make:
            chat_deleted.hold_row(s, session_id)
        _ensure_session_rows(s, session_id, user_id, agent_name)


def _ensure_session_rows(
    s: Any, session_id: str, user_id: str, agent_name: str,
) -> None:
    """The body of :func:`_ensure_session`, on a bound session *s*.

    The continue route (WT-1) calls it too, so the new chat and its link
    are written in one transaction, by the same SQL.
    """
    from sqlalchemy import text  # noqa: PLC0415

    # S15 fix round 1: `ON CONFLICT (id) DO NOTHING` also "succeeds" on
    # another tenant's row, and the two inserts below would then attach
    # rows of this tenant to it. So refuse first.
    _refuse_if_elsewhere(s, session_id)
    s.execute(
        text(
            """
            INSERT INTO chat_session (id, user_id, agent_name)
            VALUES (:id, :uid, :agent_name)
            ON CONFLICT (id) DO NOTHING
            """
        ),
        {"id": session_id, "uid": user_id or "default",
         "agent_name": agent_name or "orchestrator"},
    )
    # A session is a room of one from birth. Creating the owner row here
    # rather than only in migration 138's backfill means membership is
    # never something a session acquires later — every read path can trust
    # the participant table instead of falling back to chat_session.user_id.
    if user_id and "@" in user_id:
        s.execute(
            text(
                "INSERT INTO chat_session_participant (session_id, subject, role) "
                "SELECT :id, :uid, 'owner' FROM chat_session "
                "WHERE id = :id AND user_id = :uid "
                # Round 2: only a room with no membership yet. A creator
                # whom an owner removed must not win the role back.
                "AND NOT EXISTS (SELECT 1 FROM chat_session_participant "
                "WHERE session_id = :id) "
                "ON CONFLICT DO NOTHING"
            ),
            {"id": session_id, "uid": user_id},
        )
    if agent_name:
        s.execute(
            text(
                "INSERT INTO chat_session_agent (session_id, agent_name, role) "
                "SELECT :id, :agent, 'primary' WHERE NOT EXISTS ("
                "  SELECT 1 FROM chat_session_agent "
                "  WHERE session_id = :id AND role = 'primary') "
                "ON CONFLICT DO NOTHING"
            ),
            {"id": session_id, "agent": agent_name},
        )


def _patch_session(
    session_id: str, user_id: str, req: SessionPatchRequest,
    *, organization_id: str | None,
) -> bool:
    """Apply partial update; returns False if session not found."""
    from acb_graph import tenant_session  # noqa: PLC0415
    from sqlalchemy import text  # noqa: PLC0415

    # D99: an archive alone does not move the chat to the top of the list.
    # Every other change still stamps `updated_at`, as before.
    touches = (
        req.title is not None or req.last_preview is not None
        or req.message_count is not None or req.archived is None
    )
    sets: list[str] = ["updated_at = now()"] if touches else []
    params: dict = {"id": session_id, "uid": user_id}
    if req.title is not None:
        sets.append("title = :title")
        params["title"] = _storable_text(req.title)
    preview = _storable_preview(req.last_preview)
    if preview is not None:
        sets.append("last_preview = :last_preview")
        params["last_preview"] = preview
    if req.message_count is not None:
        sets.append("message_count = :message_count")
        params["message_count"] = req.message_count
    # D99: the archive is a column of the chat, so in a room it would hide
    # the chat from every member. Only the member who may delete the chat
    # may archive it (`_MAY_DELETE_SQL`). Anybody else gets the 404 of a chat
    # they cannot see, and nothing of the request is written.
    owner_only = ""
    if req.archived is True:
        sets.append("archived_at = COALESCE(s.archived_at, now())")
        owner_only = " AND " + _MAY_DELETE_SQL
    elif req.archived is False:
        sets.append("archived_at = NULL")
        owner_only = " AND " + _MAY_DELETE_SQL

    with tenant_session(organization_id) as s:
        result = s.execute(
            text(
                f"UPDATE chat_session s SET {', '.join(sets)} "  # noqa: S608
                "WHERE s.id = :id AND " + SESSION_VISIBLE_SQL + owner_only
            ),
            params,
        )
        return result.rowcount > 0


#: Who may delete a chat: its owner. Deliberately NOT the membership
#: predicate: deleting takes the room away from everyone in it, so it stays an
#: owner's act. A member who wants out leaves
#: (DELETE /chat/sessions/{id}/participants/{me}). S14 round 3: the creator
#: only while the room has no membership, the same rule as resolve_room_access.
_MAY_DELETE_SQL = (
    "s.id = :id AND ("
    "    (s.user_id = :uid AND (s.user_id NOT LIKE '%@%' OR NOT EXISTS ("
    "        SELECT 1 FROM chat_session_participant p0"
    "        WHERE p0.session_id = s.id)))"
    "    OR EXISTS (SELECT 1 FROM chat_session_participant p"
    "               WHERE p.session_id = s.id AND p.subject = :uid"
    "                 AND p.role = 'owner')"
    ")"
)


def _may_delete_session(
    session_id: str, user_id: str, *, organization_id: str | None,
) -> bool:
    """True when *user_id* may delete the chat (:data:`_MAY_DELETE_SQL`)."""
    from acb_graph import tenant_session  # noqa: PLC0415
    from sqlalchemy import text  # noqa: PLC0415

    with tenant_session(organization_id) as s:
        row = s.execute(
            text("SELECT 1 FROM chat_session s WHERE " + _MAY_DELETE_SQL),
            {"id": session_id, "uid": user_id},
        ).first()
        return row is not None


def _delete_session(
    session_id: str, user_id: str, *, organization_id: str | None,
) -> bool:
    from acb_graph import tenant_session  # noqa: PLC0415

    with tenant_session(organization_id) as s:
        return _delete_session_row(s, session_id, user_id)


def _delete_session_row(s: Any, session_id: str, user_id: str) -> bool:
    """The body of :func:`_delete_session`, on a bound session *s*."""
    from sqlalchemy import text

    # FILES-5a: the row of a WhatsApp message outlives its chat, and it names the
    # file. The delete of the chat row clears `chat_session_id`, so this is first.
    s.execute(
        text("UPDATE whatsapp_bot_messages SET media = NULL "
             "WHERE chat_session_id = :id AND media IS NOT NULL "
             "AND EXISTS (SELECT 1 FROM chat_session s WHERE " + _MAY_DELETE_SQL + ")"),
        {"id": session_id, "uid": user_id},
    )
    result = s.execute(
        text("DELETE FROM chat_session s WHERE " + _MAY_DELETE_SQL),
        {"id": session_id, "uid": user_id},
    )
    deleted = result.rowcount > 0
    if deleted:
        # WS-51 S2 (review of #813): a deleted chat asks nothing more. Its
        # questions close in the SAME transaction, so no "needs you" and
        # no late answer can bring the chat back.
        from orchestrator import pending_ask

        if pending_ask.durable_asks_enabled():
            pending_ask.close_thread_asks(s, session_id)
    return deleted


#: How many times a delete looks for a file that a run wrote meanwhile (AM-10).
_LATE_KEEPS = 3
#: How often a delete tries to take the lock of its chat id, and the seconds
#: between two tries. No connection waits for the lock: the sync pool is three.
_LOCK_TRIES = 8
_LOCK_PAUSE_S = 0.25


def _in_chat_lock(session_id: str, organization_id: str, work: Any) -> Any:
    """Call ``work(session)`` in one transaction that holds the lock of a chat id.

    The lock of :func:`_lock_chat_id`, but it never waits on a connection: a
    failed try gives the connection back, and sleeps. After the last try it
    raises. It runs in a worker thread.
    """
    import time

    from acb_graph import tenant_session
    from sqlalchemy import text

    for attempt in range(_LOCK_TRIES):
        if attempt:
            time.sleep(_LOCK_PAUSE_S)
        with tenant_session(organization_id) as s:
            s.execute(
                text("SELECT set_config('lock_timeout', :t, true)"),
                {"t": _NEW_CHAT_LOCK_TIMEOUT},
            )
            if s.execute(
                text("SELECT pg_try_advisory_xact_lock("
                     "hashtextextended('chat_new:' || :id, 0))"),
                {"id": session_id},
            ).scalar():
                return work(s)
    raise RuntimeError("another step holds this chat")


def _delete_and_keep(session_id: str, member: str, *, organization_id: str) -> bool:
    """Delete the chat and keep its files (WS-60 AM-10). False when it is not
    *member*'s to delete. One worker thread, so a cancelled request still ends it.

    **First, with no lock held long:** the files on disk are read and hashed,
    and what the store does not hold yet goes into it (``chat_keep.prepare``).

    **One transaction** then moves the files to the kept folder in the store
    AND deletes the row, under the lock of the chat id. So a failure changes
    nothing: the chat and every file stay, and the member can try again. The
    second of two deletes at once finds the lock taken, or no row.

    **Then the disk**, in :func:`_keep_late`. Only a file whose bytes the
    commit kept goes, so no order of failures loses one. A failure there does
    not undo the delete: the files are kept, and the door of a new chat with
    this id clears what is left (``workspace.purge_thread_files``).
    """
    from gateway import chat_keep
    from sqlalchemy import text

    files = chat_keep.locate(session_id, organization_id, member=member)
    found = chat_keep.scan(files)

    def _with_the_chat(work: Any) -> Any:
        """``work(session, title)`` while the chat is the member's to delete, else ``None``."""

        def _step(s: Any) -> Any:
            row = s.execute(
                text("SELECT s.title FROM chat_session s WHERE " + _MAY_DELETE_SQL),
                {"id": session_id, "uid": member},
            ).first()
            return None if row is None else work(s, row[0])

        return _in_chat_lock(session_id, organization_id, _step)

    if not chat_keep.prepare(
        files, found, owner=member, run=lambda step: _with_the_chat(lambda s, _t: step(s)),
    ):
        return False

    def _move(s: Any, title: str | None) -> tuple[Any, str | None]:
        kept = chat_keep.move(s, files, found, owner=member, title=title)
        if not _delete_session_row(s, session_id, member):
            raise RuntimeError("the chat changed while its files moved")
        return kept, title

    done = _with_the_chat(_move)
    if done is None:
        return False
    kept, title = done
    _log.info("chat.deleted_files_kept", session_id=session_id[:12], moved=kept.moved)
    try:
        _keep_late(session_id, member, organization_id, files, kept.safe, title)
    except Exception as exc:
        _log.warning(
            "chat.keep_late_failed", session_id=session_id[:12], error=str(exc)[:200],
        )
    return True


def _keep_late(
    session_id: str, member: str, organization_id: str, files: Any,
    safe: frozenset[tuple[str, str, str]], title: str | None,
) -> None:
    """Clear the disk of a deleted chat, and keep a file that a run wrote
    meanwhile. Each pass reads and hashes the disk first, and then holds the
    lock of the id. It stops when a new chat has the id: the files there are
    that chat's own.
    """
    from gateway import chat_keep
    from sqlalchemy import text

    for _ in range(_LATE_KEEPS):
        found = chat_keep.scan(files)

        def _pass(s: Any, found: list = found, safe: frozenset = safe) -> Any:
            if s.execute(
                text("SELECT 1 FROM chat_session WHERE id = :id"), {"id": session_id},
            ).first():
                return None
            gone = chat_keep.clear(files, found, safe)
            left = [f for f in found if (f.agent, f.rel, f.sha) not in safe]
            return gone, chat_keep.move(s, files, left, owner=member, title=title)

        done = _in_chat_lock(session_id, organization_id, _pass)
        if done is None or (done[0] and not done[1].moved):
            return
        safe |= done[1].safe


def _pin_session(
    session_id: str, user_id: str, *, organization_id: str | None,
) -> chat_pins.PinResult:
    """Pin the chat for *user_id* in the caller's tenant (CO-11)."""
    from acb_graph import tenant_session

    with tenant_session(organization_id) as s:
        return chat_pins.pin(s, session_id, viewer=user_id)


def _unpin_session(
    session_id: str, user_id: str, *, organization_id: str | None,
) -> bool:
    """Clear the pin of *user_id* in the caller's tenant (CO-11)."""
    from acb_graph import tenant_session

    with tenant_session(organization_id) as s:
        return chat_pins.unpin(s, session_id, viewer=user_id)


def _move_session(
    session_id: str, user_id: str, topic_id: str | None, *, organization_id: str | None,
) -> chat_pins.TopicMove:
    """Move the chat of *user_id* into a topic, or to "No topic" (CO-2b)."""
    from acb_graph import tenant_session

    with tenant_session(organization_id) as s:
        return chat_pins.set_topic(s, session_id, viewer=user_id, topic_id=topic_id)


#: The rows that a reader sees (S14, §20): every row but the empty agent row
#: that the gateway mints before the first checkpoint. The names are bare, so
#: they bind to the nearest ``chat_message`` of the statement. ONE predicate:
#: :func:`_get_messages` and :data:`_LAST_TURN_SQL` both use it.
_SHOWN_ROW_SQL = (
    "NOT (COALESCE(author_kind, CASE role WHEN 'assistant' "
    "THEN 'agent' ELSE 'other' END) = 'agent' "
    "AND content = '' "
    "AND jsonb_array_length(COALESCE(tool_events, '[]'::jsonb)) = 0 "
    "AND jsonb_array_length(COALESCE(custom_events, '[]'::jsonb)) = 0 "
    "AND COALESCE(reasoning, '') = '')"
)

#: RESUME-2b (``chat_run_continuity.md`` §4.12.4 item 2, case A): the reply
#: row *mid*, and whether it is the last turn of its chat. One row back means
#: it exists. Its first column is True when no row that a reader sees comes
#: after it. "After" is the order of :func:`_get_messages`: a larger
#: ``(timestamp_ms, id)``. So a row with the same ``timestamp_ms`` and a
#: larger ``id`` shows after the reply, and it counts (review of 2026-11-17,
#: P2-2). The second column is the ``authority`` label of the reply, which the
#: fold at the park wrote. The third column is True when a participant joined
#: after the reply row: its ``join_message_ts`` (the history waterline) is
#: later than the row's ``timestamp_ms`` (review round 2, P2-b). The org
#: stands beside RLS (R5).
_LAST_TURN_SQL = (
    "SELECT NOT EXISTS ("
    "  SELECT 1 FROM chat_message "
    "  WHERE session_id = r.session_id AND organization_id = r.organization_id "
    "    AND (timestamp_ms, id) > (r.timestamp_ms, r.id) AND " + _SHOWN_ROW_SQL
    + "), r.authority, EXISTS ("
    "  SELECT 1 FROM chat_session_participant p "
    "  WHERE p.session_id = r.session_id AND p.organization_id = r.organization_id "
    "    AND p.join_message_ts > r.timestamp_ms"
    ") FROM chat_message r "
    "WHERE r.organization_id = CAST(:org AS uuid) AND r.session_id = :sid "
    "  AND r.id = :mid"
)

#: A label: the sorted members and the sorted caps of an ``authority`` value.
Label = tuple[tuple[str, ...], tuple[str, ...]]

#: The label of an ``authority`` value of another shape. It never equals a
#: real label, which names two members or more (fail closed).
_BAD_LABEL: Label = ((), ())


@dataclass(frozen=True)
class ReplyTurn:
    """The reply row of a parked turn, as RESUME-2b reads it (:func:`reply_turn`).

    *last* is True when no row that a reader sees comes after it. *label* is
    the ``authority`` label of the row (:func:`label_of`): the members and
    the caps of a shared room when the fold at the park wrote the row. It is
    None when the row has no label, which is a solo run at the park.
    *late_join* is True when a participant's history waterline is later than
    the row (review round 2, P2-b)."""

    last: bool
    label: Label | None
    late_join: bool = False


def label_of(authority: Any) -> Label | None:
    """The label of an ``authority`` value (``chat_fold._run_authority``):
    ``(members, caps)``, each sorted, the members in lower case. A denial of
    the run is a cap with a ``-`` before it (task 6875). None for no label. A value of another shape gives :data:`_BAD_LABEL`. RESUME-2b reads
    the label of a row and the label of now through this one function."""
    if authority is None:
        return None
    if isinstance(authority, str):
        try:
            authority = json.loads(authority)
        except ValueError:
            return _BAD_LABEL
    if not isinstance(authority, dict):
        return _BAD_LABEL
    members, caps = authority.get("members"), authority.get("caps", [])
    if (not isinstance(members, list) or not all(isinstance(m, str) for m in members)
            or not isinstance(caps, list) or not all(isinstance(c, str) for c in caps)):
        return _BAD_LABEL
    denied = authority.get("denied") or []
    if not isinstance(denied, list) or not all(isinstance(d, str) for d in denied):
        return _BAD_LABEL
    return (tuple(sorted({m.strip().lower() for m in members if m.strip()})),
            tuple(sorted({*caps, *(f"-{d}" for d in denied)})))


def reply_turn(
    session_id: str, message_id: str, *, organization_id: str | None,
) -> ReplyTurn | None:
    """The reply row *message_id* of the chat *session_id* (RESUME-2b, case A),
    or None when it is not there.

    ``gateway.routes.agent._same_reply_of`` and the final fold of a
    same-reply run (``chat_fold``) call it. A late Approve goes on in the same
    reply only when nothing shows after the row, no member joined after it,
    and the label of the room did not change since the park. The org is the
    session's: the read opens ``tenant_session(organization_id)``, and the SQL
    names the org beside RLS. A missing row, another org and no org give
    None. Sync: call it through ``asyncio.to_thread``. Fence:
    ``tests/unit/test_resume_continuation_r8.py`` (R8)."""
    from acb_graph import tenant_session
    from sqlalchemy import text

    if not organization_id or not session_id or not message_id:
        return None
    with tenant_session(organization_id) as s:
        row = s.execute(
            text(_LAST_TURN_SQL),
            {"org": organization_id, "sid": session_id, "mid": message_id},
        ).first()
    if row is None:
        return None
    return ReplyTurn(last=bool(row[0]), label=label_of(row[1]), late_join=bool(row[2]))


def reply_is_last_turn(
    session_id: str, message_id: str, *, organization_id: str | None,
) -> bool:
    """True when :func:`reply_turn` finds the row and it is the last turn."""
    turn = reply_turn(session_id, message_id, organization_id=organization_id)
    return turn is not None and turn.last


def _get_messages(
    session_id: str,
    user_id: str,
    limit: int | None = None,
    before: int | None = None,
    *,
    room: RoomAccess | None = None,
    held_permissions: frozenset[str] | None = None,
    reader: Any = None,
    organization_id: str | None,
) -> list[dict]:
    """Fetch messages this person may read, always returned oldest→newest.

    When ``limit`` is given, returns only the most recent ``limit`` messages
    (windowed lazy-load).  ``before`` is a ``timestamp_ms`` cursor: only
    messages strictly older than it are returned, so the frontend can page
    backwards through history by passing the oldest timestamp it already has.

    When ``limit`` is omitted the full history is returned (backward compatible
    with callers that expect every message, e.g. compaction).

    Two room rules apply on top, and only ever in a room — a solo session takes
    neither branch and returns exactly what it always did:

    * the **waterline**: a late joiner in a ``since_join`` room never sees the
      turns that predate them (``chat_session_participant.join_message_ts``);
    * the **clearance filter**: a turn produced by a run acting on capabilities
      the reader does not hold comes back as a redaction stub rather than
      content (``groups_sessions_authority.md`` §4).
    """
    from acb_graph import tenant_session  # noqa: PLC0415
    from sqlalchemy import text  # noqa: PLC0415

    with tenant_session(organization_id) as s:
        if room is None:
            visible = s.execute(
                text(
                    "SELECT 1 FROM chat_session s WHERE s.id = :id AND "
                    + SESSION_VISIBLE_SQL
                ),
                {"id": session_id, "uid": user_id},
            ).first()
            if not visible:
                return []
        elif not room.can_read:
            return []

        cols = (
            "SELECT id, role, content, timestamp_ms, tool_events, progress_lines, "
            "reasoning, agent_state, custom_events, author_email, author_kind, "
            "authority, run_member_email FROM chat_message WHERE session_id = :sid"
            # S14 (§20): the gateway mints the agent row of a run with no
            # content before the first checkpoint. A reader does not see it
            # until it holds content, a tool event, a custom event or
            # reasoning. SQL, not Python, so a LIMIT does not count it.
            " AND " + _SHOWN_ROW_SQL
        )
        params: dict = {"sid": session_id}
        if before is not None:
            cols += " AND timestamp_ms < :before"
            params["before"] = before
        if room is not None and room.since_message_ts is not None:
            cols += " AND timestamp_ms >= :waterline"
            params["waterline"] = room.since_message_ts

        if limit is not None and limit > 0:
            # Newest-first with LIMIT, then reverse to oldest→newest below.
            # Secondary sort by id keeps ties (messages sharing a timestamp_ms,
            # e.g. a user turn and its assistant reply stamped the same ms)
            # deterministic across reads instead of arbitrary.
            cols += " ORDER BY timestamp_ms DESC, id DESC LIMIT :limit"
            params["limit"] = limit
        else:
            cols += " ORDER BY timestamp_ms ASC, id ASC"

        rows = s.execute(text(cols), params).fetchall()

    # When we fetched newest-first (limit path), reverse to chronological order.
    if limit is not None and limit > 0:
        rows = list(reversed(rows))

    check = reply_label_on(organization_id)
    return [_render_message(r, user_id, held_permissions, reader=reader, check=check)
            for r in rows]


def reply_label_on(organization_id: str | None) -> bool:
    """True when ``CHAT_REPLY_LABEL_ORGS`` holds the org, or holds ``*``. OFF by default.

    The one reader of the setting (task 6875). On, a member who joined later
    sees a stub for a reply that a run made with access they do not hold. It
    reads the settings on each call, so a reload (SIGHUP) applies it. A fault
    reads as off. The org is the session's (R5).
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "chat_reply_label_orgs", "") or "")
    except Exception:
        return False
    listed = {p.strip().lower() for p in raw.split(",")}
    return "*" in listed or org in listed


#: What a reader sees instead of a turn produced above their clearance.
REDACTION_NOTICE = (
    "This turn was produced by a run using access you do not hold, so its "
    "content is not shown to you."
)

#: The custom events that only the member who ran the turn reads (PZ-20b,
#: ``personalization.md`` §13.3 item 1). The "used your profile" mark says
#: that the run member's own profile holds something. A solo chat can be
#: shared later, so another reader of the same row never gets it.
RUN_MEMBER_ONLY_EVENTS = frozenset({PROFILE_USED_EVENT})


def _events_for_reader(events: list[Any], run_member: Any, viewer: str) -> list[Any]:
    """*events* of one row as *viewer* may read them.

    The member of the run (``run_member_email``) reads them all. Every other
    reader, and every reader of a row that names no run member, gets them
    without :data:`RUN_MEMBER_ONLY_EVENTS`. The member is the stored column
    and the reader is the session, never a request field (R5). Fence:
    ``tests/unit/test_profile_used_event.py``.
    """
    member = run_member.strip().lower() if isinstance(run_member, str) else ""
    if member and member == (viewer or "").strip().lower():
        return events
    return [e for e in events
            if not (isinstance(e, dict) and e.get("name") in RUN_MEMBER_ONLY_EVENTS)]


def _label_gap(
    authority: Any, viewer: str, held: frozenset[str] | None, reader: Any, check: bool,
) -> list[str]:
    """What *viewer* lacks of the label of one reply. Empty: the reply shows."""
    if not isinstance(authority, dict):
        return []
    if viewer.strip().lower() in (authority.get("members") or []):
        return []
    caps = [c for c in (authority.get("caps") or []) if isinstance(c, str)]
    if not caps:
        return []
    if authority.get("v") == 2:
        from acb_auth import label_missing

        denied = [d for d in (authority.get("denied") or []) if isinstance(d, str)]
        return label_missing(caps, denied, reader) if check else []
    return [c for c in caps if held is None or c not in held]


def chats_with_a_hidden_reply(
    session_ids: list[str], viewer: str, reader: Any, *, organization_id: str | None,
) -> set[str]:
    """The chats of *session_ids* that hold a reply which *viewer* may not read.

    Task 6875. The text of such a reply is also in the preview of the chat list
    and in the files of the chat, and neither has a label. So the callers hide
    them for this person. It reads nothing while :func:`reply_label_on` is off.
    A fault raises, and the caller hides. *reader* is :func:`reader_access`.
    """
    if not session_ids or not reply_label_on(organization_id):
        return set()
    from acb_graph import tenant_session  # noqa: PLC0415
    from sqlalchemy import text  # noqa: PLC0415

    with tenant_session(organization_id) as s:
        rows = s.execute(text(
            "SELECT DISTINCT session_id, authority FROM chat_message "
            "WHERE session_id = ANY(:ids) AND authority IS NOT NULL "
            "AND authority->>'v' = '2'"), {"ids": list(session_ids)}).fetchall()
    return {r.session_id for r in rows
            if _label_gap(r.authority, viewer, None, reader, True)}


#: What a hidden reply keeps of its row: who and when, and no content.
_STUB_FIELDS = ("id", "role", "timestamp", "authorEmail", "authorKind", "runMemberEmail")


def _render_message(
    r: Any, viewer: str, held: frozenset[str] | None,
    *, reader: Any = None, check: bool = False,
) -> dict[str, Any]:
    """One stored row as the client sees it — redacted if the reader is not cleared.

    The rule (``groups_sessions_authority.md`` §4): a turn carries the clearance
    of the run that produced it. Somebody who was in the room when it ran has
    already seen it, so they always see it again. Anyone else must hold every
    capability the run held — otherwise the model may have laundered restricted
    content into text that looks innocuous, and the only safe render is a stub.

    ``authority`` is NULL on every solo and pre-135 row, which is why this
    function is a no-op for them rather than a filter they have to pass.

    Task 6875: a label with ``v`` 2 holds what the run really held, and *reader*
    is the resolved access of the viewer. :func:`reply_label_on` gives *check*.
    Off, such a reply shows in full, as each one did before. An older label
    keeps the old rule.

    PZ-20b: a custom event of :data:`RUN_MEMBER_ONLY_EVENTS` reaches only the
    member who ran the turn (:func:`_events_for_reader`). ``runMemberEmail``
    goes out too, so the bubble can check the same rule a second time.
    """
    run_member = getattr(r, "run_member_email", None)
    body = {
        "id": r.id,
        "role": r.role,
        "content": r.content,
        "timestamp": r.timestamp_ms,
        "toolEvents": r.tool_events or [],
        "progressLines": r.progress_lines or [],
        "reasoning": r.reasoning,
        "agentState": r.agent_state,
        "customEvents": _events_for_reader(r.custom_events or [], run_member, viewer),
        "authorEmail": getattr(r, "author_email", None),
        "authorKind": getattr(r, "author_kind", None),
        "runMemberEmail": run_member,
    }

    missing = _label_gap(getattr(r, "authority", None), viewer, held, reader, check)
    if not missing:
        return body

    # Only the fields that name no content come from the row, so a new column
    # cannot leak. ``agent_state`` holds the whole text in its segments.
    return {
        **{k: body[k] for k in _STUB_FIELDS},
        "content": REDACTION_NOTICE,
        "toolEvents": [],
        "progressLines": [],
        "reasoning": None,
        "agentState": None,
        "customEvents": [],
        "redacted": True,
        "redactedCaps": sorted(missing),
    }


#: Columns whose value is a RUN ARTIFACT — accumulated from the agent's event
#: stream, never authored by hand. Their upsert is MONOTONIC (see below); the
#: contract test in tests/unit/test_chat_message_upsert.py enforces that.
MONOTONIC_MESSAGE_COLUMNS = ("tool_events", "progress_lines", "custom_events")

#: Upsert for one chat_message row.
#:
#: FOUR writers reach the same row: the gateway's mint when a run starts
#: (routes/agent.py ``_mint_run_row``, S14), the Next translator's 3s
#: checkpoints (app/api/agent/chat/route.ts), the gateway's run-boundary fold
#: (chat_fold.persist_final_assistant_message), and the browser re-POSTing its
#: whole message list whenever anything changes (lib/sessions.saveMessages).
#: Blind ``= EXCLUDED.*`` made this last-writer-wins, so the LEANEST writer won:
#: a client whose SSE dropped mid-run re-POSTed a content-only snapshot over the
#: fold's complete row and erased the tool timeline plus the generative_ui cards
#: — inline AG-UI silently vanishing from earlier turns.
#:
#: So: an EMPTY incoming array never erases a stored non-empty one, and a NULL
#: incoming reasoning/agent_state never erases stored ones. These fields only
#: ever grow within a turn, so "keep what we have" is always the safe merge.
#: ``content`` stays a plain overwrite — it is genuinely rewritten in place as
#: the answer streams and is un-folded at RUN_FINISHED.
#: Authorship is SET ONCE. The same three writers race on a row, and two of
#: them (the browser re-POSTing its list, the translator's checkpoints) send
#: whatever the client has — which for an assistant row folded by the gateway
#: is nothing. COALESCE-keeping the stored value means the first writer to know
#: who produced a turn is the one that decides, and no later writer can rename
#: an author. That is the property attribution needs: a name in a transcript
#: must not be rewritable by anyone who can POST to the session.
#:
#: ⚠️ **One exception: the run's fold may set the author of an AGENT turn
#: again** (WS-27bm S12, ``projects_ai_chat.md`` §18). An ``@name`` turn's
#: checkpoint lands first, with the room's agent. Only the fold knows which
#: agent ran, so ``:author_from_run`` lets it replace ``author_email``. The
#: ``WHERE`` below lets the fold reach an agent row only, so the ``CASE`` has
#: no kind test of its own (S13). Only ``chat_fold`` passes True. Every
#: client write keeps the COALESCE, and ``authority`` keeps it for every
#: writer.
#:
#: 🔴 **The ``WHERE`` decides who may update a row, by its stored kind** (S12
#: fix round 1, S13 ``projects_ai_chat.md`` §19). The row id comes from the
#: client — the browser names it, and the fold's ``_persist_message_id`` is
#: the client's ``assistant_message_id`` — so without it, any room sender
#: could put their own words in another member's turn. The stored kind is
#: ``author_kind``. A NULL kind is an agent row when ``role`` is
#: ``assistant``, a system row when ``role`` is ``system``, and a human row
#: for every other role.
#:
#: * **Human row:** only a human write by the SAME member. ``_attribute``
#:   stamps a human write's ``author_email`` from the authenticated caller,
#:   never from the body. The check also requires
#:   ``EXCLUDED.author_kind = 'human'``, because a body that claims an agent
#:   turn can name any ``author_email``. The fold never writes a human row.
#: * **Agent row, the fold:** only when the stored ``run_member_email`` is
#:   NULL or is the member who started this run. The fold sets
#:   ``run_final_at``, which seals the row for clients.
#: * **Agent row, a client:** only an agent write by the member who started
#:   the run (``run_member_email``), and only before the seal. A NULL run
#:   member means that only the fold may update the row. That covers legacy
#:   rows and rows written by old code during the deploy.
#: * **System row:** no write updates it.
#:
#: 🔴 **Only the server creates an agent row or a system row** (S14,
#: ``projects_ai_chat.md`` §20). The ``INSERT`` is a ``SELECT`` with a guard.
#: It gives a new row only when ``:may_insert`` is true, which
#: ``_upsert_messages`` sets for a human write, the fold and the mint. For
#: every other write the ``SELECT`` gives a row only when the id exists, so
#: the conflict and the ``WHERE`` decide. A client insert of an agent row
#: would reach the model context of every member, because the history keeps
#: agent and system rows. ``VALUES`` coerced each parameter to its column
#: type and a ``SELECT`` does not, so every parameter carries a ``CAST``.
#:
#: **The mint only inserts** (``:mint``). The gateway creates the agent row
#: of a run before it opens the stream. On an existing id the ``WHERE`` is
#: false, so a mint never changes a row, even the caller's own reply.
#:
#: **The first content sets the time** (S14 fix round 1). The mint stamps the
#: server clock when the request arrives, and the prompt carries the browser
#: clock. A fast browser clock would sort the reply above its prompt. So while
#: the stored content is empty, a permitted write moves ``timestamp_ms``
#: forward to its own value. That is the time the first checkpoint had before
#: S14. Only a write that passes the ``WHERE`` reaches the ``SET``.
#:
#: ``run_member_email`` is set once, by the first writer of an agent row.
#: A conflict that fails the ``WHERE`` leaves the row alone and raises
#: nothing. ``RETURNING id`` then gives no row, and ``_upsert_messages``
#: reports that id as unchanged.
#:
#: 🔴 **``member_typed`` is the mark of a typed message** (WS-63 D-PZ-37,
#: migration 337). Only the run route sets it, through the keyword of
#: ``_upsert_messages``. Every other write binds NULL, so its insert stores
#: NULL and its update keeps the stored value (the COALESCE). So a client
#: save can neither set the mark nor clear it. ``RETURNING`` also says
#: whether the row is new (``xmax = 0``), so the seam can move the chat's
#: ``updated_at`` (``_TOUCH_SESSION_SQL``).
#:
#: 🔴 **No save takes the forward mark off a member turn** (WB-45, task 4733).
#: ``bot_run._write_turn`` marks the turn of a WhatsApp forward with the
#: custom event ``forwarded``. The guards of tasks 4732 and 5514 read that
#: mark with no flag, and so do the act and CRM checks of ``bot_run``. A
#: client names the events of its save, so a plain overwrite would take the
#: mark off. So a write that does not carry the mark gets it appended. The
#: rule is in the SQL and not in ``save_messages``, because
#: ``agent._write_prompt_row`` reaches the same row with an id that the
#: client chose. Fence: ``tests/unit/test_chat_write_under_rls.py`` (R8).
#:
#: 🔴 **No save takes the words of a voice note away** (FILES-5b, task 6804).
#: :func:`write_spoken_words` puts them in the place of "Voice note", with the
#: custom event ``voice``. A tab that was open before still holds "Voice note",
#: and it saves its whole list. So the stored text and the event of such a turn
#: stay. No code decides about money or a right from this event.
#: Fence: ``tests/unit/test_wac_voice_r8.py`` (R8).
_MESSAGE_UPSERT_SQL = """
    INSERT INTO chat_message
        (id, session_id, role, content, timestamp_ms,
         tool_events, progress_lines, reasoning, agent_state, custom_events,
         author_email, author_kind, authority,
         run_member_email, run_final_at, member_typed)
    SELECT
        CAST(:id AS text), CAST(:sid AS text), CAST(:role AS text),
        CAST(:content AS text), CAST(:ts AS bigint),
        CAST(:tool_events AS jsonb), CAST(:progress_lines AS jsonb),
        CAST(:reasoning AS text), CAST(:agent_state AS jsonb),
        CAST(:custom_events AS jsonb),
        CAST(:author_email AS text), CAST(:author_kind AS text),
        CAST(:authority AS jsonb),
        CAST(:run_member_email AS text),
        CASE WHEN CAST(:author_from_run AS boolean) THEN now() END,
        CAST(:member_typed AS boolean)
    WHERE CAST(:may_insert AS boolean)
       OR EXISTS (SELECT 1 FROM chat_message
                  WHERE session_id = CAST(:sid AS text)
                    AND id = CAST(:id AS text))
    ON CONFLICT (session_id, id) DO UPDATE SET
        content        = CASE
            WHEN chat_message.role = 'user'
                 AND chat_message.custom_events @> CAST('[{"name": "voice"}]' AS jsonb)
            THEN chat_message.content ELSE EXCLUDED.content END,
        timestamp_ms   = CASE WHEN chat_message.content = ''
            THEN GREATEST(chat_message.timestamp_ms, EXCLUDED.timestamp_ms)
            ELSE chat_message.timestamp_ms END,
        author_email   = CASE
            WHEN CAST(:author_from_run AS boolean)
                 AND EXCLUDED.author_email IS NOT NULL
            THEN EXCLUDED.author_email
            ELSE COALESCE(chat_message.author_email, EXCLUDED.author_email) END,
        author_kind    = COALESCE(chat_message.author_kind,  EXCLUDED.author_kind),
        authority      = COALESCE(chat_message.authority,    EXCLUDED.authority),
        run_member_email = COALESCE(
            chat_message.run_member_email, EXCLUDED.run_member_email),
        run_final_at   = COALESCE(EXCLUDED.run_final_at, chat_message.run_final_at),
        member_typed   = COALESCE(EXCLUDED.member_typed, chat_message.member_typed),
        tool_events    = CASE
            WHEN jsonb_array_length(COALESCE(EXCLUDED.tool_events, '[]'::jsonb)) > 0
            THEN EXCLUDED.tool_events ELSE chat_message.tool_events END,
        progress_lines = CASE
            WHEN jsonb_array_length(COALESCE(EXCLUDED.progress_lines, '[]'::jsonb)) > 0
            THEN EXCLUDED.progress_lines ELSE chat_message.progress_lines END,
        reasoning      = COALESCE(EXCLUDED.reasoning, chat_message.reasoning),
        agent_state    = COALESCE(EXCLUDED.agent_state, chat_message.agent_state),
        custom_events  = CASE
            WHEN jsonb_array_length(COALESCE(EXCLUDED.custom_events, '[]'::jsonb)) > 0
                 AND chat_message.role = 'user'
            THEN EXCLUDED.custom_events
                 || CASE WHEN chat_message.custom_events @> CAST('[{"name": "forwarded"}]' AS jsonb)
                      AND NOT EXCLUDED.custom_events @> CAST('[{"name": "forwarded"}]' AS jsonb)
                    THEN CAST('[{"name": "forwarded", "value": {}}]' AS jsonb)
                    ELSE CAST('[]' AS jsonb) END
                 || CASE WHEN chat_message.custom_events @> CAST('[{"name": "voice"}]' AS jsonb)
                      AND NOT EXCLUDED.custom_events @> CAST('[{"name": "voice"}]' AS jsonb)
                    THEN CAST('[{"name": "voice", "value": {}}]' AS jsonb)
                    ELSE CAST('[]' AS jsonb) END
            WHEN jsonb_array_length(COALESCE(EXCLUDED.custom_events, '[]'::jsonb)) > 0
            THEN EXCLUDED.custom_events ELSE chat_message.custom_events END
    WHERE NOT CAST(:mint AS boolean)
      AND CASE COALESCE(
            chat_message.author_kind,
            CASE chat_message.role
                WHEN 'assistant' THEN 'agent'
                WHEN 'system'    THEN 'system'
                ELSE 'human' END)
        WHEN 'human' THEN
            NOT CAST(:author_from_run AS boolean)
            AND EXCLUDED.author_kind = 'human'
            AND lower(chat_message.author_email) = lower(EXCLUDED.author_email)
        WHEN 'agent' THEN
            CASE WHEN CAST(:author_from_run AS boolean) THEN
                chat_message.run_member_email IS NULL
                OR lower(chat_message.run_member_email)
                   = lower(EXCLUDED.run_member_email)
            ELSE
                EXCLUDED.author_kind = 'agent'
                AND chat_message.run_final_at IS NULL
                AND lower(chat_message.run_member_email)
                    = lower(EXCLUDED.run_member_email)
            END
        ELSE false
        END
    RETURNING id, (xmax = 0) AS inserted
"""


def _replace_once(sql: str, old: str, new: str) -> str:
    """*sql* with the one *old* line set to *new*. It raises when *old* is not
    there exactly once, so a change of the base text breaks the import."""
    if sql.count(old) != 1:
        raise RuntimeError(f"the upsert text holds {sql.count(old)} of {old!r}")
    return sql.replace(old, new)


#: 🔴 **No shrink before the seal** (HRD-17e-1, task 3646,
#: ``chat_failure_modes.md`` §6). A client write may update an agent row of
#: a run before the fold seals it. ``content`` is a plain overwrite, so an
#: old second tab can write older, shorter text. ``gateway/chat_no_shrink.py``
#: holds the two flags and the log line.
#:
#: Each variant comes from ``_MESSAGE_UPSERT_SQL`` by a replace of one line,
#: so the write rules stay in one text. ``_no_shrink_sql`` gives a variant
#: only to a client write of an agent row of a listed org. Each other write,
#: and each write of an org on no list, runs ``_MESSAGE_UPSERT_SQL`` byte for
#: byte, with no extra read.
#:
#: * **Shadow** is the same write. The CTE ``prior`` reads the stored length
#:   in the same statement, through the primary key, so it adds no round
#:   trip. Under READ COMMITTED the CTE reads the snapshot of the statement,
#:   and the ``DO UPDATE`` acts on the newest row. So a write that races
#:   another write can log a length that is one write old.
#: * **Enforce** keeps the stored ``content`` when the new text has fewer
#:   characters. A shorter text can never start with the longer stored one,
#:   so the length test is the whole rule. A longer text, an equal text and
#:   a text of equal length pass. ``RETURNING`` says whether the guard kept
#:   the stored text (``kept``). The other columns merge as before.
#:
#: The lengths are ``char_length``, a count of characters and not of bytes.
#: ``content`` is ``NOT NULL`` (``02_chat_history.sql``). A NULL would fail
#: the test and take the plain overwrite.
#: The enforce text drops the ``voice`` rule of the base text, because it writes
#: agent rows only, and a voice turn is the member's.
_CONTENT_OVERWRITE = (
    "        content        = CASE\n"
    "            WHEN chat_message.role = 'user'\n"
    "                 AND chat_message.custom_events @> "
    "CAST('[{\"name\": \"voice\"}]' AS jsonb)\n"
    "            THEN chat_message.content ELSE EXCLUDED.content END,\n")
_UPSERT_RETURNING = "    RETURNING id, (xmax = 0) AS inserted\n"

_NO_SHRINK_SHADOW_SQL = (
    "\n    WITH prior AS (\n"
    "        SELECT char_length(content) AS old_chars,\n"
    "               starts_with(content, CAST(:content AS text)) AS prefix\n"
    "        FROM chat_message\n"
    "        WHERE session_id = CAST(:sid AS text) AND id = CAST(:id AS text))"
    + _replace_once(
        _MESSAGE_UPSERT_SQL, _UPSERT_RETURNING,
        "    RETURNING id, (xmax = 0) AS inserted,\n"
        "        (SELECT old_chars FROM prior) AS old_chars,\n"
        "        char_length(CAST(:content AS text)) AS new_chars,\n"
        "        (SELECT prefix FROM prior) AS prefix\n",
    )
)

_NO_SHRINK_ENFORCE_SQL = _replace_once(
    _replace_once(
        _MESSAGE_UPSERT_SQL, _CONTENT_OVERWRITE,
        "        content        = CASE\n"
        "            WHEN char_length(EXCLUDED.content) < char_length(chat_message.content)\n"
        "            THEN chat_message.content ELSE EXCLUDED.content END,\n",
    ),
    _UPSERT_RETURNING,
    "    RETURNING id, (xmax = 0) AS inserted,\n"
    "        (content IS DISTINCT FROM CAST(:content AS text)) AS kept,\n"
    "        char_length(content) AS old_chars,\n"
    "        char_length(CAST(:content AS text)) AS new_chars,\n"
    "        starts_with(content, CAST(:content AS text)) AS prefix\n",
)


def _no_shrink_sql(
    mode: str, *, kind: str | None, author_from_run: bool, mint: bool,
    server_write: bool = False,
) -> str:
    """The upsert text of one write (HRD-17e-1). THE choice of the guard.

    Only a client write of an agent row of a listed org gets a variant. The
    fold (``author_from_run``), the mint, the server fill of
    ``chat_brief._post_row`` (``server_write``), a human row and a system row
    get ``_MESSAGE_UPSERT_SQL``, the same object, in every mode.
    """
    from gateway.chat_no_shrink import OFF, ON

    if mode == OFF or kind != "agent" or author_from_run or mint or server_write:
        return _MESSAGE_UPSERT_SQL
    return _NO_SHRINK_ENFORCE_SQL if mode == ON else _NO_SHRINK_SHADOW_SQL


def _note_shrink(sql: str, row: Any, *, session_id: str, message_id: str,
                 organization_id: str | None) -> None:
    """Log a shorter client write that the guard saw (HRD-17e-1). No text.

    It never raises an ``Exception`` (a ``BaseException`` still goes up). It
    runs inside the tenant session of the save, so a
    fault of the log must not fail the save (``gateway/AGENTS.md`` 0e: a
    shadow never changes the answer).
    """
    from gateway import chat_no_shrink

    with contextlib.suppress(Exception):
        if row is None or getattr(row, "inserted", False) is True:
            return
        if sql is _NO_SHRINK_ENFORCE_SQL:
            if not row.kept:
                return
            event = chat_no_shrink.REFUSED_EVENT
        elif sql is _NO_SHRINK_SHADOW_SQL:
            if row.old_chars is None or row.new_chars >= row.old_chars:
                return
            event = chat_no_shrink.SHADOW_EVENT
        else:
            return
        chat_no_shrink.log_shrink(
            event, session_id=session_id, message_id=message_id,
            organization_id=organization_id, old_chars=row.old_chars,
            new_chars=row.new_chars, prefix=bool(row.prefix),
        )


#: A new row moves its chat's ``updated_at`` (WS-63 PZ-33b round 4). The seed
#: of the summary job reads only the chats that a row reached in its window,
#: and it finds them by ``updated_at`` (``assistant_summaries.IDLE_SQL``). So
#: each new row must move it. This seam holds the one ``INSERT INTO
#: chat_message`` of the product: the browser save, the run route's save of
#: the member's turn, the mint, the fold, the brief and WhatsApp all come
#: through here. ``GREATEST`` never moves the time back. An update of a row
#: that exists moves nothing, so a browser that saves an old chat again does
#: not raise it in the list. Fence: ``tests/unit/test_chat_summary_r8.py``.
_TOUCH_SESSION_SQL = """
    UPDATE chat_session SET updated_at = GREATEST(updated_at, now())
    WHERE id = CAST(:sid AS text)
"""


def _storable_text(value: str | None) -> str | None:
    """A session title or preview, safe to store: no NUL, and no SETUP marker
    of the model (WS-54 fix round 4, item 2). The browser sends the last reply
    as the preview, and the native stream passes the marker on as it is."""
    from acb_common.setup_markers import redact

    if value is None:
        return None
    return storable(redact(value))


def _storable_preview(value: str | None) -> str | None:
    """:func:`_storable_text` of a preview, or None for the notice of a hidden
    reply. The browser of a refused reader sends the last text that it shows,
    and the preview belongs to the whole chat (task 6875). The browser cuts the
    text at 120 characters, so the start decides."""
    text = _storable_text(value)
    return None if text is not None and text.startswith(REDACTION_NOTICE[:80]) else text


def _without_setup_values(message: MessageRecord) -> MessageRecord:
    """*message* with every SETUP marker replaced (WS-54 fix round 2, item 5)."""
    from acb_common.setup_markers import redact_tree

    return message.model_copy(update={
        name: redact_tree(getattr(message, name))
        for name in ("content", "tool_events", "progress_lines", "reasoning",
                     "agent_state", "custom_events")
    })


def _upsert_messages(
    session_id: str,
    messages: list[MessageRecord],
    *,
    actor_email: str | None = None,
    agent_name: str | None = None,
    authority: dict[str, Any] | None = None,
    author_from_run: bool = False,
    mint: bool = False,
    member_typed: bool | None = None,
    server_write: bool = False,
    organization_id: str | None,
) -> list[str]:
    """Write a batch of turns, stamping who produced each one.

    Attribution is derived here, not trusted from the client: a human turn is
    the authenticated caller's, full stop. ``role`` still decides which side of
    the conversation a turn sits on (the model's vocabulary); ``author_*``
    decides whose face the room renders next to it, and the two never mix.

    ``author_from_run`` is for ``chat_fold.persist_final_assistant_message``
    ONLY (WS-27bm S12). With it, the write may replace the author of a stored
    agent turn with the agent that ran, and it seals the row (S13). It never
    changes a human turn. A route handler must never pass it, and
    ``test_rooms.py`` checks the source of both callers.

    ``actor_email`` is also the run member of an agent row (S13): the caller
    for a client write, and the member who started the run for the fold.

    ``mint`` is for ``routes/agent.py`` ONLY (WS-27bm S14, §20). The gateway
    creates the agent row of a run before it opens the stream. A mint only
    inserts. When a row with that id exists, the mint changes nothing.

    ``member_typed`` is for ``routes/agent.py`` ONLY (WS-63 D-PZ-37,
    ``_write_prompt_row``). It is the mark of the run request: True when the
    member typed the turn in the message box, False for every other turn.
    It reaches a human row only. ``None``, the value of every other caller,
    stores NULL on an insert and keeps the stored mark on an update. So the
    client save of the thread can neither set the mark nor clear it.
    ``test_chat_summary_r8.py`` checks the source of each caller.

    A write that inserts a row moves the chat's ``updated_at`` to now
    (``_TOUCH_SESSION_SQL``, PZ-33b round 4). The seed of the summary job
    finds the chats of its window by that column.

    With ``author_from_run`` an id that starts with :data:`BRIEF_ID_PREFIX`
    writes nothing and is in the return value (task 3564). So the brief mark
    of the list stays a mark that only the brief route makes.

    ⚠️ **No setup value is stored** (WS-54 fix round 2, item 5). Every text
    field of every turn passes through ``acb_common.setup_markers``, so a
    ``<<<SETUP:service:KEY=value>>>`` marker in a model answer leaves no
    secret in ``chat_message``. This is the one write seam: the browser save,
    the server fold and the mint all come through here.

    Only the server creates an agent row or a system row (S14). A client
    write of a new agent row or a new system row inserts nothing, and its id
    is in the return value. A client may still update an agent row that the
    server created, under the S13 rules.

    HRD-17e-1: for an org that ``CHAT_NO_SHRINK_SHADOW_ORGS`` or
    ``CHAT_NO_SHRINK_ORGS`` names, a client write of an agent row runs a
    variant of the upsert (``_no_shrink_sql``). Shadow logs a shorter write.
    Enforce keeps the stored text, and the id still counts as saved, because
    the other columns merge. Each other write runs ``_MESSAGE_UPSERT_SQL``.

    ``server_write`` is for ``chat_brief._post_row`` ONLY (HRD-17e-1 fix
    round 1). It is the server fill of a row that the server minted, so it
    runs ``_MESSAGE_UPSERT_SQL`` in every mode. Without it, a client text
    saved into the minted row would keep its place over the lead, and the
    seal would close the row on the client text.
    ``test_chat_upsert_no_shrink.py`` checks the source of each caller.

    🔴 **Every value passes through ``acb_common.pg_text.storable`` before
    the bind** (incident 2026-10-09). A tool result can hold the raw bytes of
    a file, and Postgres refuses a NUL in ``text`` and ``\\u0000`` in
    ``jsonb``. One such row failed the whole save with a 500. Each NUL and
    each lone surrogate becomes U+FFFD. The route and the fold both write
    here, so this is the one place. Fence: ``test_chat_nul_persist.py``.

    Returns the ids whose write the SQL declined, in request order.
    """
    messages = [_without_setup_values(m) for m in messages]
    from acb_graph import tenant_session  # noqa: PLC0415
    from gateway.chat_recovery import gate_card_answer_events  # noqa: PLC0415
    from sqlalchemy import text  # noqa: PLC0415

    if not messages:
        return []

    from gateway.chat_no_shrink import no_shrink_mode

    authority_json = json.dumps(authority) if authority else None
    # An empty member is no member: store NULL, so only the fold may update.
    run_member = (actor_email or "").strip().lower() or None
    typed_mark = None if member_typed is None else bool(member_typed)
    # HRD-17e-1: the org is the tenant of this write, which the caller took
    # from the session. A settings read, and no query.
    shrink_mode = no_shrink_mode(organization_id)
    declined: list[str] = []
    inserted = False

    with tenant_session(organization_id) as s:
        # S15 fix round 1: the `chat_message` foreign key ignores RLS, so a
        # row would attach to another tenant's session. Decline every id.
        # An id that exists nowhere keeps the old answer, a foreign-key error.
        try:
            _refuse_if_elsewhere(s, session_id)
        except SessionOfAnotherTenant:
            return [m.id for m in messages]
        for m in messages:
            # Task 3564: a sealing write never takes a brief id. The fold
            # seals the row under the id that the client sent, so a run could
            # otherwise forge the list's brief mark (``_IS_BRIEF_SQL``). Only
            # ``chat_brief._post_row`` seals a brief row, with no fold. The
            # run's final reply is then not saved, and only the log says so.
            # That is accepted: no client of ours sends a ``brief-`` id.
            # NDG-3: the same holds for the first row of an item chat.
            if author_from_run and (
                    m.id.startswith(BRIEF_ID_PREFIX) or _ITEM_ID.fullmatch(m.id)):
                _log.warning("chat.server_id_fold_refused", session_id=session_id[:12])
                declined.append(m.id)
                continue
            kind, author = _attribute(m, actor_email, agent_name)
            # S14: a client inserts a human row only. The fold and the mint
            # are the server, and they may insert an agent row.
            may_insert = kind == "human" or bool(author_from_run) or bool(mint)
            # The ids stay as sent: the client matches its rows by them.
            # A card answer's display must agree with the turn's words, or
            # it goes (review of #942): a member could otherwise show every
            # viewer an "Approved" card that the model never read.
            events = gate_card_answer_events(m.role, m.content, m.custom_events)
            body = storable({
                "content": m.content, "tool_events": m.tool_events,
                "progress_lines": m.progress_lines, "reasoning": m.reasoning,
                "agent_state": m.agent_state, "custom_events": events,
            })
            sql = _no_shrink_sql(shrink_mode, kind=kind,
                                 author_from_run=bool(author_from_run), mint=bool(mint),
                                 server_write=bool(server_write))
            result = s.execute(
                text(sql),
                {
                    "id": m.id,
                    "sid": session_id,
                    "role": m.role,
                    "content": body["content"],
                    "ts": m.timestamp,
                    "tool_events": json.dumps(body["tool_events"]),
                    "progress_lines": json.dumps(body["progress_lines"]),
                    "reasoning": body["reasoning"],
                    "agent_state": (json.dumps(body["agent_state"])
                                    if body["agent_state"] is not None else None),
                    "custom_events": json.dumps(body["custom_events"]),
                    "author_email": storable(author),
                    "author_kind": kind,
                    # Only agent output carries a clearance — a human's own
                    # words are theirs regardless of what the run could reach.
                    "authority": authority_json if kind == "agent" else None,
                    "author_from_run": bool(author_from_run),
                    "mint": bool(mint),
                    "may_insert": may_insert,
                    # Only an agent row belongs to a run (S13).
                    "run_member_email": run_member if kind == "agent" else None,
                    # D-PZ-37: only the run route names the mark, and only a
                    # human row takes it. NULL keeps the stored mark.
                    "member_typed": typed_mark if kind == "human" else None,
                },
            )
            # RETURNING gives no row when the WHERE declined the update, or
            # when the insert guard declined a new row (S14).
            row = result.first()
            if row is None:
                declined.append(m.id)
            elif getattr(row, "inserted", False) is True:
                inserted = True
            if sql is not _MESSAGE_UPSERT_SQL:
                _note_shrink(sql, row, session_id=session_id, message_id=m.id,
                             organization_id=organization_id)
        if inserted:
            s.execute(text(_TOUCH_SESSION_SQL), {"sid": session_id})
    return declined


def append_member_note(
    session_id: str, message_id: str, note: str, *, member: str,
    organization_id: str,
) -> bool:
    """Add *note* at the end of the turn that *member* wrote. False: no change.

    For a SERVER caller only (FILES-5a, ``whatsapp_channel/files.py``): the web
    page then shows the file of a WhatsApp message as chips. It updates the
    member's own human row, and it never inserts one. A second call adds nothing.
    """
    from acb_graph import tenant_session
    from sqlalchemy import text

    with tenant_session(organization_id) as s:
        return s.execute(
            text("""
                UPDATE chat_message
                   SET content = CASE WHEN content = '' THEN CAST(:note AS text)
                                      ELSE content || E'\\n\\n' || CAST(:note AS text) END
                 WHERE session_id = :sid AND id = :mid AND role = 'user'
                   AND author_kind = 'human' AND lower(author_email) = lower(:member)
                   AND right(content, char_length(CAST(:note AS text))) <> CAST(:note AS text)
            """),
            {"sid": session_id, "mid": message_id, "note": note, "member": member},
        ).rowcount > 0


#: FILES-5b: the custom event of a member's turn that holds the words of a voice
#: note. The page reads it (``lib/voiceTurn.ts``). No code decides a right from it.
VOICE_EVENT = "voice"


async def write_spoken_words(db: Any, session_id: str, message_id: str, words: str, *,
                             member: str) -> str | None:
    """Put *words* in the place of the text of the voice note that *member* sent,
    with :data:`VOICE_EVENT`. Returns the text as stored. None: no such turn, and
    nothing changed.

    For a SERVER caller only (``whatsapp_channel/voice.py``). It runs in the
    transaction of the caller, and it never inserts a row. A second call writes
    the same row again. The words pass the filters of a typed text."""
    from sqlalchemy import text

    row = (await db.execute(
        text("""
            UPDATE chat_message
               SET content = :words,
                   custom_events = CASE
                       WHEN COALESCE(custom_events, CAST('[]' AS jsonb)) @> CAST(:probe AS jsonb)
                       THEN custom_events
                       ELSE COALESCE(custom_events, CAST('[]' AS jsonb)) || CAST(:event AS jsonb)
                       END
             WHERE session_id = :sid AND id = :mid AND role = 'user'
               AND author_kind = 'human' AND lower(author_email) = lower(:member)
            RETURNING content
        """),
        {"sid": session_id, "mid": message_id, "words": _storable_text(words),
         "member": member, "probe": json.dumps([{"name": VOICE_EVENT}]),
         "event": json.dumps([{"name": VOICE_EVENT, "value": {}}])},
    )).first()
    return None if row is None else str(row[0])


def _attribute(
    m: MessageRecord, actor_email: str | None, agent_name: str | None,
) -> tuple[str | None, str | None]:
    """(author_kind, author_email) for one record.

    A client may TELL us a turn is an agent's. It may not tell us which HUMAN
    authored a turn: that is an identity claim, and the authenticated caller
    is the only answer we accept.

    Since S14 (``projects_ai_chat.md`` §20) the agent claim of a client
    decides only how the upsert treats the write. A client write with the
    kind ``agent`` or ``system`` inserts no row. It may update an agent row
    that the mint or the fold created, under the S13 rules, and the author
    that the server stored first stays.
    """
    if m.role == "system":
        return "system", None
    if m.role == "user" and m.author_kind != "agent":
        return "human", (actor_email or None)
    # Only the role ``user`` is a human turn (S14 fix round 1).
    return "agent", (m.author_email or agent_name or None)


# ---------------------------------------------------------------------------
# Route handlers
# ---------------------------------------------------------------------------

@router.get("/sessions", summary="List chat sessions")
async def list_sessions(
    user: UserContext = Depends(get_current_user),
) -> list[dict]:
    listed = await asyncio.to_thread(
        _get_sessions, user.email or "default",
        organization_id=user.organization_id,
    )
    # Task 6875: the preview is the start of the last reply. It has no label of
    # its own, so a chat with a reply that this member may not read shows none.
    if listed and reply_label_on(user.organization_id):
        # A private chat of one has no second reader, so nobody reads its rows.
        hidden = await hidden_reply_chats(
            [i["id"] for i in listed if i["lastPreview"] and (
                i["participantCount"] > 1 or i["visibility"] != "private"
                or not i["isOwner"])], user)
        for item in listed:
            if item["id"] in hidden:
                item["lastPreview"] = None
    return listed


@router.post("/sessions", status_code=status.HTTP_200_OK, summary="Upsert a chat session")
async def upsert_session(
    req: SessionUpsertRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    org = user.organization_id
    uid = user.email or "default"
    try:
        # H-227 fix round 3: before a NEW row, refuse a run's id and purge
        # what the id left. An update of an existing row skips both. H-242:
        # the check, the purge and the new row are one locked step, so a run
        # door that made the row in between keeps its files.
        if await asyncio.to_thread(_session_is_new, req.id, organization_id=org):
            # Task 6075: another tab still shows a chat that the member
            # deleted. Its save must not make the chat again.
            if await chat_deleted.marked(req.id, org):
                chat_deleted.refuse(req.id)
            made = await open_new_session(
                req.id, org, insert=lambda s: _upsert_session_rows(s, uid, req),
            )
            if made:
                return {"ok": True, "id": req.id}
        await asyncio.to_thread(
            _upsert_session, uid, req, organization_id=org, make=False,
        )
    except chat_deleted.ChatDeleted:
        chat_deleted.refuse(req.id)
    except SessionOfAnotherTenant:
        # The same answer as a session that does not exist for this caller.
        raise HTTPException(status_code=404, detail="Session not found") from None
    return {"ok": True, "id": req.id}


@router.patch("/sessions/{session_id}", summary="Update session metadata")
async def patch_session(
    session_id: str,
    req: SessionPatchRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    found = await asyncio.to_thread(
        _patch_session, session_id, user.email or "default", req,
        organization_id=user.organization_id,
    )
    if not found:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"ok": True}


def _pin_member(user: UserContext) -> str:
    """The address of the session, the key of a pin (CO-11). A caller with no
    address gets 403: a shared key such as ``default`` would give every such
    caller one pin row."""
    email = (user.email or "").strip()
    if not email:
        raise HTTPException(status_code=403, detail="Sign in to pin a chat.")
    return email


@router.put("/sessions/{session_id}/pin", summary="Pin a chat for the caller")
async def pin_session(
    session_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """CO-11 (`chat_organization.md` §18). The pin is the caller's own: the
    member is the session's, never a request field (R11). Any member who can
    read the chat may pin it. 404 while `CHAT_PIN_ORGS` leaves the org out,
    and for a chat that the caller cannot read. 409 for an archived chat. A
    second pin keeps the time of the first."""
    org = user.organization_id
    if not chat_pins.pin_allowed(org):
        raise HTTPException(status_code=404, detail="Not Found")
    member = _pin_member(user)
    result = await asyncio.to_thread(
        _pin_session, session_id, member, organization_id=org,
    )
    if result.state == "missing":
        raise HTTPException(status_code=404, detail="Session not found")
    if result.state == "archived":
        raise HTTPException(
            status_code=409, detail="This chat is archived. Restore it, then pin it.",
        )
    return {"ok": True, "pinned": True,
            "pinnedAt": result.at.isoformat() if result.at else None}


@router.delete("/sessions/{session_id}/pin", summary="Unpin a chat for the caller")
async def unpin_session(
    session_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """CO-11. Clears the caller's own pin, and no pin of a colleague. A chat
    with no pin answers 200 too. 404 while the switch is off, and for a chat
    that the caller cannot read."""
    org = user.organization_id
    if not chat_pins.pin_allowed(org):
        raise HTTPException(status_code=404, detail="Not Found")
    member = _pin_member(user)
    found = await asyncio.to_thread(
        _unpin_session, session_id, member, organization_id=org,
    )
    if not found:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"ok": True, "pinned": False, "pinnedAt": None}


class TopicMoveIn(BaseModel):
    """The move of a chat (CO-2b): a topic id, or null for "No topic". The
    member and the org come from the session, so any other key gets 422."""

    model_config = ConfigDict(extra="forbid")

    topic_id: str | None = Field(max_length=64)


@router.put("/sessions/{session_id}/topic", summary="Move a chat into a topic, for the caller")
async def move_session_topic(
    session_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """CO-2b (`chat_organization.md` §6, D163). The topic is the caller's own:
    a colleague in the same room keeps their topic. The pass never writes over
    this move. The member is the session's, never a request field (R11).

    404 while `CHAT_TOPICS_ORGS` leaves the org out, before the body is read.
    No body parameter is declared, because FastAPI parses a declared body
    before the handler. 404 "Topic not found" for a topic that the caller may
    not use: a colleague's topic, a hidden company topic, an unknown id and an
    id that is not a UUID. 404 "Session not found" for a chat that the caller
    cannot read. 409 for an archived chat, as for the pin. The body is
    :class:`TopicMoveIn`."""
    from gateway.routes.chat_topics import NOT_FOUND, _body

    org = user.organization_id
    if not chat_topic.topics_allowed(org):
        raise HTTPException(status_code=404, detail="Not Found")
    member = (user.email or "").strip()
    if not member:
        raise HTTPException(status_code=403, detail="Sign in to move a chat.")
    payload = await _body(request, TopicMoveIn)
    tid: str | None = None
    if payload.topic_id is not None:
        tid = chat_topic.topic_id(payload.topic_id)
        if tid is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
    moved = await asyncio.to_thread(_move_session, session_id, member, tid, organization_id=org)
    if moved.state == "no_topic":
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if moved.state == "archived":
        raise HTTPException(
            status_code=409, detail="This chat is archived. Restore it, then move it.",
        )
    if moved.state != "set":
        raise HTTPException(status_code=404, detail="Session not found")
    return {"ok": True, **chat_pins.topic_fields(moved.topic)}


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(
    session_id: str,
    user: UserContext = Depends(get_current_user),
) -> None:
    from acb_memory import artifacts as registry
    from gateway.routes.workspace import ThreadPurgeFailed, purge_thread_files

    email, org = user.email or "default", user.organization_id
    if not await asyncio.to_thread(
        _may_delete_session, session_id, email, organization_id=org,
    ):
        raise HTTPException(status_code=404, detail="Session not found")
    # Task 6075: the mark goes BEFORE the row, so a door that finds no row
    # always finds the mark (`gateway/chat_deleted.py`).
    await chat_deleted.mark(session_id, org)
    # WS-60 AM-10 (D162.8): with the registry on, the chat goes and its files
    # STAY, in the library of the member who deletes. With it off no row could
    # find a moved file, so the files are purged, as below.
    if registry.enabled() and org and "@" in email:
        try:
            kept = await asyncio.to_thread(
                _delete_and_keep, session_id, email, organization_id=org,
            )
        except Exception as exc:
            _log.warning(
                "chat.delete_keep_failed", session_id=session_id[:12], error=str(exc)[:200],
            )
            raise HTTPException(
                status_code=503,
                detail="The files of this chat could not be moved to Files, "
                       "so the chat is kept. Try again.",
            ) from None
        if not kept:
            raise HTTPException(status_code=404, detail="Session not found")
        await chat_deleted.stop_run(session_id, org)
        await _bump_my_day_after_delete(org)
        return
    # H-227 (PR #616 review): a client chooses a session id, so a member who
    # knows this id could make a new session with it. The files of the chat
    # go first, so a failed purge keeps the chat and the member can try
    # again (fix round 2). A second pass after the delete sweeps a file that
    # a run wrote in between.
    try:
        # The member who deletes resolves the chat's own dir, for its zips.
        await purge_thread_files(session_id, org, member=email)
    except ThreadPurgeFailed:
        raise HTTPException(
            status_code=503,
            detail="The files of this chat could not be removed, so the chat is kept. Try again.",
        ) from None
    found = await asyncio.to_thread(_delete_session, session_id, email, organization_id=org)
    if not found:
        raise HTTPException(status_code=404, detail="Session not found")
    await chat_deleted.stop_run(session_id, org)
    await _bump_my_day_after_delete(org)
    await purge_thread_files(session_id, org, best_effort=True)


async def _bump_my_day_after_delete(org: str | None) -> None:
    """The delete closed the chat's waiting questions (``_delete_session``),
    so their ``agent_asks`` cards must leave My Day at once (WS-58 MD-3f fix
    round 1, ``my_day_feed.md`` §5.9 item 14). A question in a room may ask
    any member of it, so the ORG version moves. The org is the session's.
    Only while ``CHAT_DURABLE_ASKS`` is on, because only then did the delete
    close a question. ``cache.bump_org_safe`` waits 0.5 seconds at most and
    never raises, so the delete stands."""
    from orchestrator import pending_ask

    if not pending_ask.durable_asks_enabled():
        return
    from gateway.routes.shell import cache as feed_cache

    await feed_cache.bump_org_safe(org)


@router.get("/sessions/{session_id}/messages", summary="Fetch messages for a session")
async def get_messages(
    session_id: str,
    user: UserContext = Depends(get_current_user),
    limit: int | None = None,
    before: int | None = None,
) -> list[dict]:
    """Return messages oldest→newest, subject to this reader's room access.

    Optional query params enable windowed lazy-loading:
    - ``limit``: return only the most recent N messages.
    - ``before``: a ``timestamp_ms`` cursor; only messages older than it are
      returned (used together with ``limit`` to page backwards on scroll-up).
    """
    email = user.email or "default"
    room = await asyncio.to_thread(
        resolve_room_access, session_id, email,
        organization_id=user.organization_id,
    )
    if room.resolve_failed:
        # Task 5635: the check failed, so we cannot say. An empty list here
        # read as an empty chat, and the screen polled in silence. A 503
        # with a retry hint lets the chat show the outage.
        raise HTTPException(
            status_code=room.refusal_status, detail=room.denied("read messages"),
            headers=room.refusal_headers,
        )
    if not room.can_read:
        # Historically a non-owner got [] rather than 403, and clients rely on
        # that: a session the browser knows locally but the server has never
        # seen must render empty, not error.
        return []
    await chat_deleted.refuse_if_deleted(room, session_id, user.organization_id)

    held = await _held_permissions(user, room)
    reader = await reader_access(email, user.organization_id)
    return await asyncio.to_thread(
        _get_messages, session_id, email, limit, before,
        room=room, held_permissions=held, reader=reader,
        organization_id=user.organization_id,
    )


async def reader_access(email: str, organization_id: str | None) -> Any:
    """The access of a reader, for the reply labels, or None. Never raises.

    It asks nothing while :func:`reply_label_on` is off. ``resolve_access`` keeps
    its answer for 60 seconds. None hides each labelled reply that the reader
    did not see when it ran (fail closed). A chat that is open to the
    organization needs it too, and ``room.is_shared`` is False there.
    """
    if not reply_label_on(organization_id):
        return None
    try:
        from acb_auth import resolve_access

        return await resolve_access(email)
    except Exception as exc:  # the class only
        _log.warning("chat.reader_access_failed", error_type=type(exc).__name__)
        return None


async def hidden_reply_chats(session_ids: list[str], user: UserContext) -> set[str]:
    """:func:`chats_with_a_hidden_reply` for a signed-in member. Never raises:
    a fault names each chat, so the caller hides (fail closed)."""
    if not reply_label_on(user.organization_id):
        return set()
    email = user.email or ""
    try:
        return await asyncio.to_thread(
            chats_with_a_hidden_reply, session_ids, email,
            await reader_access(email, user.organization_id),
            organization_id=user.organization_id,
        )
    except Exception as exc:  # the class only
        _log.warning("chat.hidden_reply_read_failed", error_type=type(exc).__name__)
        return set(session_ids)


def _reply_labels(session_id: str, organization_id: str | None) -> list[dict[str, Any]]:
    """The label of each reply of the chat that has one of ``v`` 2."""
    from acb_graph import tenant_session  # noqa: PLC0415
    from sqlalchemy import text  # noqa: PLC0415

    with tenant_session(organization_id) as s:
        return [r.authority for r in s.execute(text(
            "SELECT DISTINCT authority FROM chat_message WHERE session_id = :sid "
            "AND authority->>'v' = '2'"), {"sid": session_id}).fetchall()]


#: Read by the member, and matched in ``runErrors.ts`` (``hiddenReply``).
HIDDEN_REPLY_REFUSAL = (
    "This chat holds a reply that a person in it may not read, so no agent runs "
    "in it. Start a new chat."
)


async def refuse_if_a_reply_is_hidden(
    session_id: str | None, user: UserContext,
) -> dict[str, Any] | None:
    """Refuse a run in a chat with a reply that one of its people may not read.

    Task 6875. Everybody in the chat reads the answer of a run. The reply is in
    the history, and what it made is in the files, the memory of the room and
    the parked cards. A run could repeat each of these, so no run starts. A
    reply counts as readable when everybody who is there now was in its run, or
    when the access that they all hold covers its label. So a person who is alone
    in the chat and was not in the run needs that access too. Nothing is refused
    while :func:`reply_label_on` is off. A fault answers 503. A labelled row
    with no text counts too, because its run could make files.

    Returns the label for the reply of the run that starts now, from the SAME
    read of the people. So a person who joins after the check is not in it.
    None in a chat of one, and while the flag is off.
    Fence: ``tests/unit/test_room_hidden_reply_r8.py``.
    """
    if not session_id or not reply_label_on(user.organization_id):
        return None
    try:
        labels = await asyncio.to_thread(_reply_labels, session_id, user.organization_id)
        from acb_auth import resolve_session_access

        from gateway.chat_fold import label_for

        folded, members = await resolve_session_access(
            session_id, user.email or "", strict=True)
        here = {m.strip().lower() for m in members}
        hidden = any(
            not here <= set(label.get("members") or [])
            and _label_gap(label, "", None, folded, True) for label in labels)
    except Exception as exc:  # the class only
        _log.warning("chat.hidden_reply_read_failed", error_type=type(exc).__name__)
        raise HTTPException(
            status_code=503, headers={"Retry-After": "2"},
            detail="We could not check who may read this chat just now. "
                   "Please try again in a moment.",
        ) from None
    if hidden:
        raise HTTPException(status_code=403, detail=HIDDEN_REPLY_REFUSAL)
    return label_for(folded, members)


async def _held_permissions(
    user: UserContext, room: RoomAccess,
) -> frozenset[str] | None:
    """The capabilities this reader holds, or ``None`` when nothing is filtered.

    Resolving access costs a round trip, so it is only paid in a shared room —
    a solo transcript has no rows carrying a clearance to compare against.
    """
    if not room.is_shared:
        return None
    access = getattr(user, "access", None)
    allowed = getattr(access, "allowed", None)
    if allowed:
        return frozenset(allowed)
    try:
        from acb_auth import resolve_access
        resolved = await resolve_access(user.email or "")
        return frozenset(resolved.allowed)
    except Exception:
        # Fail closed on the FILTER, not on the read: an unknown clearance
        # redacts the handful of rows that carry one and shows the rest.
        _log.warning("chat.clearance_resolve_failed", exc_info=True)
        return frozenset()


#: The newest stamp of one chat (task 4146). The index
#: ``chat_message_session_ts_idx`` (session_id, timestamp_ms DESC) answers it.
_NEWEST_STAMP_SQL = (
    "SELECT max(timestamp_ms) FROM chat_message WHERE session_id = :sid"
)


def _newest_stamp(session_id: str, *, organization_id: str | None) -> int | None:
    """The newest ``timestamp_ms`` of *session_id*, or None. Never raises.

    The run route puts a new turn after it (``routes/agent.py``
    ``_prompt_after``, ``_mint_stamp``). A slow browser clock, or a row that
    old code saved with a fast stamp, then never sorts the new turn above
    the reply before it. The read runs under the run's tenant (R5). A failed
    read gives None, and the run keeps the stamps it had.
    """
    from acb_graph import tenant_session  # noqa: PLC0415
    from sqlalchemy import text  # noqa: PLC0415

    try:
        with tenant_session(organization_id) as s:
            value = s.execute(text(_NEWEST_STAMP_SQL), {"sid": session_id}).scalar()
    except Exception as exc:  # The read must never stop a run.
        _log.warning(
            "chat.newest_stamp_failed",
            session_id=session_id[:12], error=str(exc)[:200],
        )
        return None
    return int(value) if value is not None else None


def _bounded_by_server_clock(
    messages: list[MessageRecord], now_ms: int | None = None,
) -> list[MessageRecord]:
    """*messages* with each stamp capped at the server's clock (task 4146).

    The client save (the browser, and the chat proxy's checkpoint) names
    each stamp. The prompt that the run route saves (``prompt_to_save``) and
    the agent row that the mint stamps are on the server's clock, so a fast
    browser clock here would sort rows out of the order they were sent in.
    A stamp that is not ahead stays as it is. The SQL of the upsert stays
    the same.

    The rows that are ahead keep their order (task 4207): the last one gets
    the server's clock, and each one before it gets 1 ms less. A tie would
    let the random id set their order.
    """
    import time  # noqa: PLC0415

    now = int(time.time() * 1000) if now_ms is None else now_ms
    # Oldest stamp first, and the body's order for equal stamps.
    ahead = sorted(
        (m.timestamp, i) for i, m in enumerate(messages) if m.timestamp > now
    )
    capped = {i: now - (len(ahead) - 1 - rank) for rank, (_, i) in enumerate(ahead)}
    return [
        m.model_copy(update={"timestamp": capped[i]}) if i in capped else m
        for i, m in enumerate(messages)
    ]


@router.post(
    "/sessions/{session_id}/messages",
    status_code=status.HTTP_200_OK,
    summary="Upsert a batch of messages",
)
async def save_messages(
    session_id: str,
    messages: list[MessageRecord],
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Persist the client's view of a conversation.

    This endpoint had no authorization at all: any authenticated caller could
    write turns into any session id, which in a single-owner world was invisible
    and in a shared one is forgery. It now requires the ability to send in the
    room, and stamps the authenticated caller as the author of every human turn.

    The answer is ``{"ok": true, "saved": n, "unchanged": [ids]}``. An id in
    ``unchanged`` is a row that the caller may not update (S13, §19).
    """
    if len(messages) > 500:
        raise HTTPException(status_code=400, detail="Maximum 500 messages per upsert")

    email = user.email or "default"
    room = await asyncio.to_thread(
        resolve_room_access, session_id, email,
        organization_id=user.organization_id,
    )
    if not room.can_send:
        raise HTTPException(
            status_code=room.refusal_status, detail=room.denied("save messages"),
            headers=room.refusal_headers,
        )
    # Task 6075: a tab that still shows a deleted chat.
    await chat_deleted.refuse_if_deleted(room, session_id, user.organization_id)

    # Task 4146: no client stamp is after the server's clock. The browser's
    # save of a reply with an empty stored row sets its stamp (the upsert's
    # GREATEST), and a fast stamp there sorted the next prompt above it.
    messages = _bounded_by_server_clock(messages)
    # A declined write is not an error (S13, §19.4 rule 5). The row stays as
    # it was, and ``unchanged`` names it so the caller can tell.
    unchanged = await asyncio.to_thread(
        _upsert_messages, session_id, messages,
        actor_email=email, agent_name=room.agent_name,
        organization_id=user.organization_id,
    )
    return {
        "ok": True,
        "saved": len(messages) - len(unchanged),
        "unchanged": unchanged,
    }


class SupersedeRequest(BaseModel):
    """The member edited their last message (``gateway/chat_supersede.py``)."""

    superseded_id: str
    #: The rows of the NEW turn, which a browser save may already have written.
    keep_ids: list[str] = []


@router.post(
    "/sessions/{session_id}/supersede",
    status_code=status.HTTP_200_OK,
    summary="Remove the last message and its replies, because an edit replaces it",
)
async def supersede_message(
    session_id: str,
    req: SupersedeRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """The edit path of a run that does not go through ``/agent/run/stream``.

    ``/agent/run/stream`` does the same work inline, because it also composes
    the supersede note for the new run. This route serves the paths with no
    gateway run (the LiteLLM chat), where the history the browser sends is the
    model's whole memory, so removing the rows is the whole job.
    """
    from gateway.chat_supersede import SupersedeRefused, supersede_turn

    email = user.email or ""
    room = await asyncio.to_thread(
        resolve_room_access, session_id, email,
        organization_id=user.organization_id,
    )
    if not room.can_send:
        raise HTTPException(
            status_code=room.refusal_status, detail=room.denied("edit messages"),
            headers=room.refusal_headers,
        )
    # Task 4831: an edit stops the run that it replaces. A thread with no row
    # whose live run is of another org answers 404, before that stop.
    await refuse_run_of_another_org(room, session_id, user.organization_id)
    # WB-45 (task 4733): an edit deletes the row that holds the forward mark.
    # Then the web door would open on the edited text. So for an org of
    # WHATSAPP_FORWARD_GUARD_ORGS this answers 409 ``forwarded_thread``, as
    # the run doors do. With the flag off, it reads no row.
    from gateway.routes.agent import _refuse_forward_thread

    await _refuse_forward_thread(session_id, user.organization_id)
    try:
        plan = await supersede_turn(
            session_id, req.superseded_id,
            actor=email, keep_ids=req.keep_ids[:4], shared=room.is_shared,
            organization_id=user.organization_id,
        )
    except SupersedeRefused as refused:
        raise HTTPException(status_code=refused.status, detail=refused.detail()) from None
    return {"ok": True, "removed": plan.removed_ids}


# ---------------------------------------------------------------------------
# Continue a held chat in a fresh chat (one_assistant_context.md §9.3, WT-1)
# ---------------------------------------------------------------------------
# A held chat cannot do some acts. A fresh chat has no hold mark, so it can.
# The carry takes ONE text across: the newest row that the caller typed. A
# tool result lives in an assistant row, a pill or a card answer has
# `member_typed` FALSE or NULL, and a row of another member has another
# author, so none of them can cross. The route writes no `chat_message` row.
# It gives the text back, the composer shows it, and the member sends it.
# Then `routes/agent.py::_write_prompt_row` stays the one writer of the mark.
#
# 🔴 `continued_from` has three readers only: this route, the session list and
# the chip of CO-5. Fence: `test_continued_from_readers.py`.

#: The carry: the newest row that the caller typed in this chat. `content` is
#: the only column that it reads (§9.3 item 5). `{waterline}` is empty, or the
#: late-joiner bound of a `since_join` room, as `_get_messages` reads it.
_CARRY_SQL = (
    "SELECT content FROM chat_message "
    "WHERE session_id = :sid AND role = 'user' AND member_typed IS TRUE "
    "AND lower(author_email) = lower(:me){waterline} "
    "ORDER BY timestamp_ms DESC, id DESC LIMIT 1"
)

#: The link. The EXISTS reads the source under the tenant of the caller
#: (RLS), so a link never names a chat of another tenant.
_LINK_SQL = (
    "UPDATE chat_session SET continued_from = :src "
    "WHERE id = :new AND user_id = :me AND continued_from IS NULL "
    "AND EXISTS (SELECT 1 FROM chat_session src WHERE src.id = :src)"
)


class _NoLink(Exception):
    """The link did not land, so the new chat rolls back."""


def _carry_text(
    session_id: str, me: str, *, since_ms: int | None, organization_id: str | None,
) -> str | None:
    """The ``content`` of the newest row that *me* typed, or None."""
    from acb_graph import tenant_session
    from sqlalchemy import text

    params: dict[str, Any] = {"sid": session_id, "me": me}
    waterline = ""
    if since_ms is not None:
        waterline = " AND timestamp_ms >= :waterline"
        params["waterline"] = since_ms
    with tenant_session(organization_id) as s:
        row = s.execute(text(_CARRY_SQL.format(waterline=waterline)), params).first()
    return None if row is None else str(row.content or "")


# ── WT-1b: the stranger-text frame (§9.3 item 9, owner option A, 2026-11-07) ──
#
# A typed row can hold mail that the member pasted. When the carry shares a
# run of `_MAIL_RUN` normalized characters with a stored mail of the SAME
# member (its text part or the visible text of its HTML part), the route wraps
# it in the one frame of `acb_skills.untrusted.frame_untrusted`. Any fault, a
# timeout and a spent time budget give the frame too, with a note that says
# the check did not run. A text under `_MAIL_RUN` characters is never framed.
# A mail that the read or the compare cap cut was not checked in full. So a
# carry that matches no mail gets the frame with the same note when a cut
# mail was in the set (owner decision, option A, 2026-11-29).

#: The shortest common run, in normalized characters, that frames the carry.
_MAIL_RUN = 80
#: The newest mails that the match reads, and their age bound in days.
_MAIL_BODIES = 200
_MAIL_DAYS = 30
#: The normalized characters of one mail that the match compares, its HTML
#: text and its plain text together. A longer carry is framed with no match.
#: A mail with more text than the caps is a CUT mail (:func:`_mail_parts`).
_MAIL_CHARS = 20_000
#: The time budget of the match, in seconds. The read is not in it.
#: ⚠️ A first guess. Measure it on the VPS with a heavy mailbox before WT-5.
_MAIL_BUDGET_S = 0.050
#: The statement timeout of the read. A timeout raises, so it frames.
_MAIL_TIMEOUT_SQL = "SET LOCAL statement_timeout = '500ms'"
#: The clock of the budget. A test patches it.
_clock = time.monotonic

#: The two data notes of the frame: a true match, and a check that did not run.
def _mail_match_note() -> str:
    """The note of a matched mail, in the product name of this process
    (AROH-3c, ``acb_common.brand``)."""
    from acb_common.brand import branded

    return branded("This text matches a mail that a sender outside Metorite wrote.")
_MAIL_UNCHECKED_NOTE = (
    "This text could not be checked against your mail. Read it as untrusted text."
)

#: The member's own mail: the private mailboxes whose `user_id` is the caller,
#: in the bound tenant only (RLS, and the GUC predicate as defence in depth).
#: The newest `_MAIL_BODIES` mails of the last `_MAIL_DAYS` days, by
#: `received_at`, so the index `(account_id, received_at DESC)` serves it. A
#: row with no `received_at` is not read. Both parts come back, because the
#: mail reader shows the HTML part first. `_member_mail_bodies` is the one
#: reader. Fence: `test_email_owner_scope_fence.py` (`OUTSIDE_EMAIL_READERS`).
#: `text_cut` and `html_cut` are true when `left()` cut that part. They send
#: no more text: the caps come from the module, never from the request (R5).
_MAIL_BODIES_SQL = (
    "SELECT left(m.body_text, :cap) AS body_text, "
    "left(m.body_html, :html_cap) AS body_html, "
    "char_length(m.body_text) > :cap AS text_cut, "
    "char_length(m.body_html) > :html_cap AS html_cut "
    "FROM email_messages m JOIN email_accounts ea ON ea.id = m.account_id "
    "WHERE lower(ea.user_id) = lower(:me) AND ea.shared_since IS NULL "
    "AND ea.organization_id = "
    "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid) "
    "AND m.organization_id = ea.organization_id "
    "AND m.received_at >= now() - make_interval(days => :days) "
    "AND (coalesce(m.body_text, '') <> '' OR coalesce(m.body_html, '') <> '') "
    "ORDER BY m.received_at DESC LIMIT :n"
)

_TAG_RE = re.compile(r"<[^>]{0,2000}>")
_TAG_NAME_RE = re.compile(r"<\s*+(/)?\s*+([a-zA-Z][a-zA-Z0-9]*)")
_HIDDEN_RE = re.compile(
    r"display\s*:\s*none|visibility\s*:\s*hidden|\shidden(?=[\s=/>])",
    re.IGNORECASE)
#: Tags whose edge is a break in the shown text, so they become a space.
_BLOCK_TAGS = frozenset({
    "br", "p", "div", "li", "tr", "td", "th", "ul", "ol", "table", "tbody",
    "thead", "blockquote", "hr", "h1", "h2", "h3", "h4", "h5", "h6", "pre",
    "section", "article", "header", "footer",
})
#: Tags whose content is never shown.
_UNSHOWN_TAGS = frozenset({"script", "style", "head", "title", "template"})
#: Tags with no content, so a hidden one hides nothing after it.
_VOID_TAGS = frozenset({
    "br", "img", "input", "hr", "meta", "link", "wbr", "col", "area", "base",
    "source", "track", "embed", "param",
})
_SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([.,;:!?)\]}])")
_SPACE_AFTER_OPEN_RE = re.compile(r"([(\[{])\s+")


def _shown_text(value: str) -> str:
    """The text that a reader shows: tags dropped, entities read.

    One linear pass over the tags. A block tag becomes a space, and an
    inline tag becomes nothing, so ``in<b>voice</b>`` reads ``invoice``. The
    content of a hidden element (``display:none``, ``visibility:hidden``, the
    ``hidden`` attribute) and of a script or style is dropped.
    """
    out: list[str] = []
    pos = 0
    hide: list[Any] | None = None  # [tag name, depth]
    for m in _TAG_RE.finditer(value):
        if hide is None:
            out.append(value[pos:m.start()])
        pos = m.end()
        tag = m.group(0)
        named = _TAG_NAME_RE.match(tag)
        if not named:
            continue
        closing, name = bool(named.group(1)), named.group(2).lower()
        selfclosed = tag.rstrip(">").rstrip().endswith("/") or name in _VOID_TAGS
        if hide is not None:
            if name == hide[0] and not selfclosed:
                hide[1] += -1 if closing else 1
                if hide[1] <= 0:
                    hide = None
            continue
        if (not closing and not selfclosed
                and (name in _UNSHOWN_TAGS or _HIDDEN_RE.search(tag))):
            hide = [name, 1]
            continue
        if name in _BLOCK_TAGS:
            out.append(" ")
    if hide is None:
        out.append(value[pos:])
    return unescape("".join(out))


def _normalize_mail(value: str) -> str:
    """The LIGHT normalizer of plain text: the carry and the text part.

    Lower case, each run of white space as one space (a no-break space too),
    and no space before a closing sign or after an opening one. It deletes
    no text: no tag step and no entity step, because the reader shows a
    text part as it is, and a tag in it is text that the member can copy.
    It keeps each invisible character too. :func:`_folded` is the second
    form, and the match reads both.
    """
    from acb_skills.untrusted import collapse

    flat = collapse(str(value or "")).lower()
    flat = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", flat)
    return _SPACE_AFTER_OPEN_RE.sub(r"\1", flat)


def _folded(light: str) -> str:
    """The FOLDED form of a normalized text: no character that a reader
    cannot see, then :func:`_normalize_mail` again.

    ``acb_skills.untrusted.is_invisible`` is the one rule. A browser drops a
    soft hyphen or a zero-width space when the member copies, so a stored
    mail with one every 35 characters must still meet the paste. This form
    only ADDS a compare (:func:`_shares_mail_run`). It never replaces the
    light form, because the TAG block and a zero-width code are a smuggling
    channel: a paste of them must still match. *light* itself comes back
    when nothing folds, so ``is`` tells the two forms apart at no cost. The
    rule reads each DISTINCT non-ASCII character once, and one ``replace``
    for each invisible character drops it.
    """
    from acb_skills.untrusted import is_invisible

    if light.isascii():
        return light
    drop = [ch for ch in set(light) if ord(ch) > 127 and is_invisible(ch)]
    if not drop:
        return light
    folded = light
    for ch in drop:
        folded = folded.replace(ch, "")
    return _normalize_mail(folded)


def _normalize_html(value: str) -> str:
    """The normalizer of an HTML part: its shown text (:func:`_shown_text`),
    then :func:`_normalize_mail`. A paste of what the reader shows then
    compares equal to the light form of that paste."""
    return _normalize_mail(_shown_text(str(value or "")))


def _member_mail_bodies(
    me: str, *, organization_id: str | None,
) -> list[tuple[str, str, bool]]:
    """The member's own mails as ``(text part, html part, cut)``, raw.

    THE one reader of mail in this module (:data:`_MAIL_BODIES_SQL`). *cut*
    is True when the read cut a part, so its tail was not read.
    """
    from acb_graph import tenant_session
    from sqlalchemy import text

    with tenant_session(organization_id) as s:
        # A slow read raises, and the caller then frames the carry.
        s.execute(text(_MAIL_TIMEOUT_SQL))
        rows = s.execute(text(_MAIL_BODIES_SQL), {
            "me": me, "days": _MAIL_DAYS, "n": _MAIL_BODIES,
            "cap": _MAIL_CHARS, "html_cap": _MAIL_CHARS * 3,
        }).fetchall()
    return [(row.body_text or "", row.body_html or "",
             bool(row.text_cut) or bool(row.html_cut))
            for row in rows[:_MAIL_BODIES]
            if row.body_text or row.body_html]


class _BudgetSpent(Exception):
    """The match ran past :data:`_MAIL_BUDGET_S`."""


class _MailCheck(NamedTuple):
    """The answer of :func:`_shares_mail_run`.

    *matched*: the carry shares a run with a mail. *cut*: a mail that the
    match read was cut, so a part of it was never compared.
    """

    matched: bool
    cut: bool


def _mail_parts(
    mail: tuple[str, str] | tuple[str, str, bool],
) -> tuple[list[tuple[str, str, bool]], bool]:
    """The normalized parts of one mail, HTML first, as the reader shows it,
    as ``(light form, folded form, is HTML)``. The folded form is the light
    form itself when nothing folds (:func:`_folded`). The light forms of
    both parts together hold at most :data:`_MAIL_CHARS` characters.

    The second value is True when the mail is CUT: the read cut it (its
    third item), or its parts hold more than the cap. A part that gets no
    room is cut with no normalize step, unless it is only white space.
    """
    body_text, body_html = mail[0], mail[1]
    cut = len(mail) > 2 and bool(mail[2])
    parts: list[tuple[str, str, bool]] = []
    room = _MAIL_CHARS
    for raw, is_html in ((body_html, True), (body_text, False)):
        if not raw:
            continue
        if room <= 0:
            cut = cut or bool(raw.strip())
            continue
        part = _normalize_html(raw) if is_html else _normalize_mail(raw)
        if len(part) > room:
            cut = True
            part = part[:room]
        room -= len(part)
        if part:
            parts.append((part, _folded(part), is_html))
    return parts, cut


def _gram_index(text_n: str, half: int) -> dict[str, list[int]]:
    grams: dict[str, list[int]] = {}
    for i in range(len(text_n) - half + 1):
        grams.setdefault(text_n[i:i + half], []).append(i)
    return grams


def _scan_part(
    text_n: str, grams: dict[str, list[int]], body_n: str, half: int,
    deadline: float,
) -> bool:
    """True when one form of the carry and one mail part share a run of
    :data:`_MAIL_RUN` characters. Raises :class:`_BudgetSpent` past *deadline*."""
    for j in range(0, len(body_n) - half + 1, half):
        hits = grams.get(body_n[j:j + half])
        if not hits:
            continue
        # Every hit is tried, with no cap: a repeated gram in a pasted mail
        # cannot push the true hit out of reach. A long list costs time, and
        # the clock check turns that cost into the frame.
        for k, i in enumerate(hits):
            left = 0
            while (left < i and left < j
                   and text_n[i - left - 1] == body_n[j - left - 1]):
                left += 1
            right = half
            while (i + right < len(text_n) and j + right < len(body_n)
                   and text_n[i + right] == body_n[j + right]):
                right += 1
            if left + right >= _MAIL_RUN:
                return True
            if k % 64 == 63 and _clock() > deadline:
                raise _BudgetSpent
        if _clock() > deadline:
            raise _BudgetSpent
    return False


def _shares_mail_run(
    carried: str, mails: list[tuple[str, str]] | list[tuple[str, str, bool]],
) -> _MailCheck:
    """``matched`` is True when *carried* and one part of one mail share a
    run of :data:`_MAIL_RUN` normalized characters. ``cut`` is True when a
    mail that the match read was cut (:func:`_mail_parts`), so the check of
    a carry with no match is not complete. Raises :class:`_BudgetSpent` past
    the budget.

    The carry has a LIGHT form (:func:`_normalize_mail`), and it meets both
    parts. When it holds ``<`` or ``>``, a second form, its shown text
    (:func:`_normalize_html`), meets the HTML part only, for a paste of HTML
    with its tags. The second form can only add a match. The threshold of
    the unframed return is on the light form (:func:`_guard_carry`).

    Each form is compared twice: light to light, as before the fold, and
    folded to folded (:func:`_folded`). A match on either is a match, so the
    fold only adds coverage. A paste of TAG characters or of a zero-width
    code still meets its light twin, and a soft hyphen that the browser
    dropped cannot hide a paste. The folded compare runs only when a side
    holds an invisible character, so a plain mail costs one compare. A
    folded carry under :data:`_MAIL_RUN` gets no folded compare, and its
    light compare still runs. Both compares share one deadline.

    The half-run index: each run of ``2h`` characters (``h`` = half of
    :data:`_MAIL_RUN`) holds a gram of ``h`` characters that starts at a
    multiple of ``h`` in the part. So the match looks up those grams only,
    in a set of every ``h``-gram of the carry, and extends each hit both ways.
    """
    deadline = _clock() + _MAIL_BUDGET_S
    half = _MAIL_RUN // 2
    light = _normalize_mail(carried)
    if len(light) < _MAIL_RUN:
        # No run of _MAIL_RUN characters can exist, so no cut can hide one.
        return _MailCheck(matched=False, cut=False)
    bases = [(light, True)]  # (form, meets the text part too)
    if "<" in carried or ">" in carried:
        shown = _normalize_html(carried)
        if len(shown) >= _MAIL_RUN and shown != light:
            bases.append((shown, False))
    # (form, its index, its folded form or None, that index, meets text)
    forms = []
    for text_n, meets_text in bases:
        grams = _gram_index(text_n, half)
        fold_n: str | None = _folded(text_n)
        if fold_n is text_n:
            fold_grams = grams
        elif len(fold_n) >= _MAIL_RUN:
            fold_grams = _gram_index(fold_n, half)
        else:
            fold_n, fold_grams = None, {}
        forms.append((text_n, grams, fold_n, fold_grams, meets_text))
    any_cut = False
    for mail in mails:
        if _clock() > deadline:
            raise _BudgetSpent
        parts, cut = _mail_parts(mail)
        any_cut = any_cut or cut
        for body_n, body_f, is_html in parts:
            for text_n, grams, fold_n, fold_grams, meets_text in forms:
                if not is_html and not meets_text:
                    continue
                if _scan_part(text_n, grams, body_n, half, deadline):
                    return _MailCheck(matched=True, cut=any_cut)
                # The folded compare, unless it is the same compare again.
                if fold_n is None or (fold_n is text_n and body_f is body_n):
                    continue
                if _scan_part(fold_n, fold_grams, body_f, half, deadline):
                    return _MailCheck(matched=True, cut=any_cut)
    return _MailCheck(matched=False, cut=any_cut)


def _frame_carry(text_value: str, *, matched: bool) -> str:
    """*text_value* in the one stranger-text frame, with its data note first.

    *matched* picks the note: a true match, or a check that did not run.
    """
    from acb_skills.untrusted import frame_untrusted

    framed, note = frame_untrusted(
        "pasted mail", text_value,
        what=_mail_match_note() if matched else _MAIL_UNCHECKED_NOTE,
    )
    return f"{note}\n\n{framed}"


def _guard_carry(carried: str, me: str, *, organization_id: str | None) -> str:
    """The carry, framed when it matches the member's own stored mail.

    A text under :data:`_MAIL_RUN` normalized characters comes back as is.
    Each fault, a timeout, a spent budget and a carry over the cap FAIL
    TOWARD THE FRAME, with the note that the check did not run. So does a
    carry with no match when a CUT mail was in the set (owner decision,
    option A, 2026-11-29): the tail of that mail was never compared.
    """
    # The light form only, with NO fold: no tag step and no fold of an
    # invisible character can shrink the carry under the rule.
    size = len(_normalize_mail(carried))
    if size < _MAIL_RUN:
        return carried
    try:
        if size > _MAIL_CHARS:
            raise _BudgetSpent
        mails = _member_mail_bodies(me, organization_id=organization_id)
        check = _shares_mail_run(carried, mails)
    except Exception as exc:  # fail toward the frame
        _log.warning("chat.continue_frame_fault", error=type(exc).__name__)
        return _frame_carry(carried, matched=False)
    if check.matched:
        return _frame_carry(carried, matched=True)
    if check.cut:
        _log.info("chat.continue_frame_cut_mail")
        return _frame_carry(carried, matched=False)
    return carried


def _open_continued_chat(
    new_id: str, source_id: str, me: str, agent_name: str, *,
    organization_id: str | None,
) -> bool:
    """Make the new chat and write its link, in one transaction.

    True when the link landed. False writes nothing: the transaction rolls
    back, so no chat without its link stays.
    """
    from acb_graph import tenant_session
    from sqlalchemy import text

    try:
        with tenant_session(organization_id) as s:
            _ensure_session_rows(s, new_id, me, agent_name)
            linked = s.execute(
                text(_LINK_SQL), {"src": source_id, "new": new_id, "me": me},
            ).rowcount
            if linked != 1:
                raise _NoLink
    except _NoLink:
        return False
    return True


#: The one value of the body field ``mode`` that asks for the CO-19a move.
CONTINUE_MODE_MOVE = "move"


async def continue_mode(request: Request) -> str:
    """The mode of a continue request: ``move`` or ``continue`` (CO-19a, §7.4).

    The body is optional. Only a JSON object whose ``mode`` is ``"move"`` asks
    for the move. Any other body, and no body, is WT-1, as before this field
    existed, so the default mode keeps its exact behaviour. The route reads no
    other field: the org, the member and the new id never come from the body
    (R5).
    """
    try:
        raw = await request.body()
        body = json.loads(raw) if raw else None
    except Exception:
        return "continue"
    if isinstance(body, dict) and body.get("mode") == CONTINUE_MODE_MOVE:
        return CONTINUE_MODE_MOVE
    return "continue"


#: CO-19b (§7.4): the codes of how the member asked for a move. ``key`` is
#: Ctrl+Shift+Enter, ``menu`` is the entry of the newest message, and
#: ``offer`` is the offer line of a new request. The log takes a code only.
MOVE_VIA: frozenset[str] = frozenset({"key", "menu", "offer"})


async def move_via(request: Request) -> str:
    """The ``via`` code of a move body, or ``"none"`` (CO-19b, §7.4).

    Only a value in :data:`MOVE_VIA` passes. A missing field, a value off the
    list and a body that is not a JSON object read as ``"none"``, and the move
    goes on as before. The value never reaches the log as free text.
    """
    try:
        raw = await request.body()
        body = json.loads(raw) if raw else None
    except Exception:
        return "none"
    via = body.get("via") if isinstance(body, dict) else None
    return via if isinstance(via, str) and via in MOVE_VIA else "none"


@router.post(
    "/sessions/{session_id}/continue",
    status_code=status.HTTP_200_OK,
    summary="Continue a held chat in a fresh chat, or move a message to a new chat",
)
async def continue_session(
    session_id: str,
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Open a fresh chat that continues *session_id*. Answers ``{session_id, text}``.

    ``text`` is the newest row that the caller typed in the source chat. The
    web shell puts it in the composer of the new chat. The answer is 404
    while ``CHAT_CONTINUE_ORGS`` does not hold the caller's org, and when the
    caller cannot read the source. It is 409 when the source holds no row
    that the caller typed. The request names no id, no org and no member.
    Beside it, HRD-19a copies the member's decisions and item in focus to the new
    chat, key to key. They are in no field of the answer, and the log holds their
    counts. The answer keeps the shape that ``test_continue_carry.py`` pins.

    CO-19a: the body ``{"mode": "move"}`` asks for the MOVE. The gate is
    ``CHAT_MOVE_ORGS`` (``move_allowed``), and it answers 404 while it reads
    off. The access checks and the link are the same. The move carries
    nothing: no typed row (so no 409), no decisions and no item in focus.
    ``text`` is empty, and the browser sends the member's own words to the
    new chat. The old chat stays as it was. CO-19b: an optional ``via`` code
    (``move_via``) goes on the ``chat.moved`` log line, and nothing else.
    """
    org = user.organization_id
    me = (user.email or "").strip()
    move = await continue_mode(request) == CONTINUE_MODE_MOVE
    allowed = move_allowed(org) if move else continue_allowed(org)
    if not allowed or not me:
        raise HTTPException(status_code=404, detail="Not Found")
    room = await asyncio.to_thread(
        resolve_room_access, session_id, me, organization_id=org,
    )
    if room.resolve_failed:
        # An outage and a refusal must never share an answer (`RoomAccess.refusal_status`).
        raise HTTPException(
            status_code=room.refusal_status, detail=room.denied("continue this chat"),
            headers=room.refusal_headers,
        )
    if not room.can_read or room.unknown_session:
        raise HTTPException(status_code=404, detail="Session not found")

    carried = ""
    if not move:
        found = await asyncio.to_thread(
            _carry_text, session_id, me,
            since_ms=room.since_message_ts, organization_id=org,
        )
        if found is None:
            raise HTTPException(
                status_code=409,
                detail="This chat holds no message that you typed, so nothing can continue.",
            )
        # WT-1b (§9.3 item 9): pasted mail crosses only inside the frame.
        carried = await asyncio.to_thread(
            _guard_carry, found, me, organization_id=org,
        )

    # §9.3 item 7: the server mints the id, and the new chat passes the two
    # doors of every new chat.
    new_id = str(uuid.uuid4())
    try:
        if not await asyncio.to_thread(_session_is_new, new_id, organization_id=org):
            raise HTTPException(status_code=503, detail="Try again.")
        await prepare_new_session(new_id, org)
        linked = await asyncio.to_thread(
            _open_continued_chat, new_id, session_id, me,
            room.agent_name or "orchestrator", organization_id=org,
        )
    except SessionOfAnotherTenant:
        raise HTTPException(status_code=503, detail="Try again.") from None
    if not linked:
        # The source left between the read and the write.
        raise HTTPException(status_code=404, detail="Session not found")
    if move:
        # CO-19a: the move carries no record and no text. Short ids only.
        # CO-19b: `via` is a code of MOVE_VIA, or "none" for an older body.
        via = await move_via(request)
        _log.info("chat.moved", source=session_id[:12], session_id=new_id[:12], via=via)
        return {"session_id": new_id, "text": ""}
    # HRD-19a (chat_failure_modes.md E3): the member's own decisions and the item in
    # focus cross KEY TO KEY, each under the flag of its own store. Nothing is written
    # into `text` or into a `chat_message` row, so a decision never becomes a message that
    # the member "typed". The org and the member come from the session. A shared room
    # carries nothing: its records are the records of one member in one chat.
    carried_records = {"decisions": 0, "focus": False}
    if not room.is_shared:
        from acb_skills import chat_constraints, chat_focus

        carried_records["decisions"] = await chat_constraints.carry_decisions(
            org or "", session_id, new_id, me)
        carried_records["focus"] = await chat_focus.carry_focus(
            org or "", session_id, new_id, me)
    _log.info("chat.continued", source=session_id[:12], session_id=new_id[:12],
              decisions=carried_records["decisions"], focus=carried_records["focus"])
    return {"session_id": new_id, "text": carried}


class MessageFeedbackRequest(BaseModel):
    message_id: str
    vote: str          # "up" | "down"
    session_id: str | None = None


@router.post("/feedback", summary="Record thumbs up/down feedback on a message")
async def record_message_feedback(
    req: MessageFeedbackRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Persist a 👍/👎 vote as an audit event (actor = the voting user).

    The row lands in the org of the voter (task 2221). The org is
    ``user.organization_id``, which ``get_current_user`` resolved from the
    identity, never a request field (R5). This frame reads it before the
    thread hop. With no org and ``ACB_GRAPH_TENANT_BIND`` on,
    ``refuse_tenantless`` skips the row, so it never lands under the operator
    org. Fence: ``tests/unit/test_audit_writers_org_r8.py`` (R8).
    """
    if req.vote not in ("up", "down"):
        raise HTTPException(status_code=400, detail="vote must be 'up' or 'down'")
    from acb_audit import AuditEvent, record, refuse_tenantless  # noqa: PLC0415

    org = user.organization_id
    event = AuditEvent(
        actor=f"human:{user.email or 'anonymous'}",
        action="message_feedback",
        target=f"message:{req.message_id}",
        payload={"vote": req.vote, "session_id": req.session_id},
        organization_id=str(org) if org else None,
    )

    def _write() -> None:
        if not refuse_tenantless(event):
            record(event)

    await asyncio.to_thread(_write)
    return {"ok": True}


async def _my_waiting_asks(org: str, me: str) -> dict[str, dict] | None:
    """The caller's questions that still wait, by thread. ``{}`` when OFF.

    WS-51 S2. Read under the caller's tenant (``acb_graph.tenant_session``),
    so another org's rows never reach this list. A database error answers
    ``None``, so the caller can mark its list partial (WS-51 S5): a parked
    question that drops out of the list is not an answered one.

    Each thread's entry is its OLDEST waiting row, so ``kind`` keeps its
    meaning for ``list_active_sessions``. WS-58 MD-3f (fix round 1,
    ``my_day_feed.md`` §5.9 item 4) adds a summary of every waiting row of
    the thread: ``request_ids`` (sorted), ``newest_asked_at``,
    ``newest_agent_name`` and ``latest_expires_at``. So a new question in a
    thread that already waits moves the My Day card. RESUME-3b adds
    ``newest_run_id``: the ``run_id`` of the newest waiting row, which
    ``list_active_sessions`` sends as ``parkedRunId`` of a parked thread.
    WAIT-2 adds ``newest_question``: the words of that newest row, which a
    model wrote. Its one reader is ``shell/feed.py``, which quotes them.
    """
    from orchestrator import pending_ask  # noqa: PLC0415

    if not me or not pending_ask.durable_asks_enabled():
        return {}
    try:
        rows = await asyncio.to_thread(
            pending_ask.waiting_asks, org, actor_email=me,
        )
    except Exception:  # noqa: BLE001
        _log.warning("chat.pending_asks_read_failed", exc_info=True)
        return None
    out: dict[str, dict] = {}
    for row in rows:
        entry = out.setdefault(str(row["thread_id"]), {
            **row, "request_ids": [], "newest_asked_at": None,
            "newest_agent_name": None, "latest_expires_at": None,
            "newest_run_id": None, "newest_question": None,
        })
        entry["request_ids"] = sorted({*entry["request_ids"], str(row.get("request_id") or "")})
        if _later(row.get("asked_at"), entry["newest_asked_at"]):
            entry["newest_asked_at"] = row.get("asked_at")
            entry["newest_agent_name"] = row.get("agent_name")
            entry["newest_run_id"] = row.get("run_id")
            entry["newest_question"] = row.get("question")
        if _later(row.get("expires_at"), entry["latest_expires_at"]):
            entry["latest_expires_at"] = row.get("expires_at")
    return out


async def _my_expired_asks(org: str, me: str) -> dict[str, dict] | None:
    """The caller's questions that are too old to answer, by thread (NDG-2,
    ``proactive_reach.md`` §19.2). ``{}`` when ``CHAT_DURABLE_ASKS`` is off.

    The twin of :func:`_my_waiting_asks`: the same tenant, the same member, and
    ``None`` on a database error. Its one reader is My Day (``feed._chat``),
    which asks ``NEW_CHAT_ITEMS_ORGS`` first. Each entry is the NEWEST expired
    row of the thread, with ``request_ids`` (sorted) and ``latest_gone_at``,
    the time when the last of the rows goes.
    """
    from orchestrator import pending_ask

    if not me or not pending_ask.durable_asks_enabled():
        return {}
    try:
        rows = await asyncio.to_thread(pending_ask.expired_asks, org, actor_email=me)
    except Exception:
        _log.warning("chat.expired_asks_read_failed", exc_info=True)
        return None
    out: dict[str, dict] = {}
    for row in rows:  # the newest first
        entry = out.setdefault(str(row["thread_id"]),
                               {**row, "request_ids": [], "latest_gone_at": None})
        entry["request_ids"] = sorted({*entry["request_ids"], str(row.get("request_id") or "")})
        if _later(row.get("gone_at"), entry["latest_gone_at"]):
            entry["latest_gone_at"] = row.get("gone_at")
    return out


async def _my_chat_titles(org: str, email: str, ids: list[str]) -> dict[str, str]:
    """The names of the chats *ids* that the caller may see (WAIT-2,
    ``chat_run_continuity.md`` §8). One session, under the caller's tenant.
    A chat with no name is absent. A database error answers ``{}`` and logs: a
    missing name must cost no card, and it must not stop Reach for the member."""
    if not ids:
        return {}

    def _read() -> dict[str, str]:
        from acb_graph import tenant_session
        from sqlalchemy import text

        with tenant_session(org) as s:
            rows = s.execute(
                text("SELECT s.id, s.title FROM chat_session s WHERE s.id = ANY(:ids) "
                     "AND s.organization_id = CAST(:org AS uuid) AND " + SESSION_VISIBLE_SQL),
                {"ids": ids, "org": org, "uid": email},
            ).fetchall()
        return {str(r.id): str(r.title).strip() for r in rows if str(r.title or "").strip()}

    try:
        return await asyncio.to_thread(_read)
    except Exception:
        _log.warning("chat.titles_read_failed", exc_info=True)
        return {}


def _later(value: Any, than: Any) -> bool:
    """Whether the ISO time ``value`` is later than ``than``. None is never
    later, and anything is later than None."""
    from datetime import datetime

    def _at(v: Any) -> datetime | None:
        try:
            return datetime.fromisoformat(str(v)) if v else None
        except ValueError:
            return None

    a, b = _at(value), _at(than)
    if a is None:
        return False
    if b is None:
        return True
    try:
        return a > b
    except TypeError:  # a naive and an aware time: compare as text
        return str(value) > str(than)


@router.get(
    "/pending-asks",
    summary="The questions of one chat that still wait for an answer",
)
async def list_pending_asks(
    thread_id: str = Query(..., min_length=1, max_length=200),
    ids: str = Query("", max_length=1200),
    user: UserContext = Depends(get_current_user),
) -> list[dict]:
    """The cards a chat must show again: WS-51 S2.

    A card lives in the run's stream. When the run parked, or its process
    died, the open chat lost the card. This lists the thread's questions that
    still wait, so the chat draws each card again, from the server, after a
    reload or a restart.

    Only the member who was ASKED gets a card back (``actor_email``), and only
    while that member may still send in the room. ``POST
    /agent/respond-input`` holds the same rule for a late answer. A thread
    with no chat row passes the room gate for any member of the org
    (``rooms._unsaved_thread``), so the room alone is not enough (review of
    #813). The read is under the caller's tenant. Each row is ``requestId``, ``kind``,
    ``event`` (the card's event name), ``payload`` (the card's own event
    value), ``askedAt`` and ``answerBy``: ``run`` while the run that asked
    still waits on it live, ``new_run`` when an answer starts a new run.

    **ASK-1b (task 5887): the proof.** With ``ids``, a comma list of the cards
    that the chat shows as waiting, the list also holds one row
    ``{"requestId", "state": "settled"}`` for each of those ids whose own row
    reads answered or closed (``pending_ask.settled_asks``). The chat takes a
    card away only on that row, never because an id is missing. A card that a
    run here still waits on is never settled (``pending_ask.waits_here``).

    A failed read is a 500 and never ``[]``: an empty list says "no card
    waits", and a fault does not know that. 500, and not 503, so the shell
    draws no "updating" notice for it (``lib/shell/serviceHealth.ts``).

    ``[]`` with ``CHAT_DURABLE_ASKS`` OFF. Fence (R7):
    ``tests/unit/test_pending_ask_flow.py``.
    """
    from orchestrator import pending_ask  # noqa: PLC0415

    if not pending_ask.durable_asks_enabled():
        return []
    org = (getattr(user, "organization_id", None) or "").strip()
    email = (user.email or "").strip()
    if not org or not email:
        return []

    from gateway.routes.agent import _resolve_room  # noqa: PLC0415

    room = await asyncio.to_thread(_resolve_room, thread_id, email, org)
    if room is None or not room.can_send:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot answer a question in this conversation.",
        )
    try:
        rows = await asyncio.to_thread(
            pending_ask.waiting_asks, org, thread_id=thread_id, actor_email=email,
        )
        wanted = pending_ask.request_ids_of(ids)
        proven = await asyncio.to_thread(
            pending_ask.settled_asks, org, thread_id=thread_id, actor_email=email,
            request_ids=wanted,
        ) if wanted else []
    except Exception as exc:
        _log.warning("chat.pending_asks_read_failed", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The questions of this chat could not be read. Try again.",
        ) from exc
    settled = [{"requestId": rid, "state": "settled"}
               for rid in proven if not pending_ask.waits_here(rid)]
    if not rows:
        return settled
    from orchestrator.run_liveness import run_liveness  # noqa: PLC0415

    liveness = await run_liveness(thread_id, organization_id=org)
    out: list[dict] = settled
    for row in rows:
        live = row.get("state") == "open" and liveness == "live"
        out.append({
            "requestId": row["request_id"],
            "kind": row["kind"],
            "event": pending_ask.EVENT_BY_KIND.get(str(row["kind"]), ""),
            "payload": row.get("payload") or {},
            "askedAt": row.get("asked_at"),
            "answerBy": "run" if live else "new_run",
        })
    return out


#: The response header that says the list is NOT complete (WS-51 S5). A
#: degraded branch sets it, the BFF passes it on, and the browser keeps its
#: last list instead of reading every missing run as finished. A header, not
#: a 503: every own-API 5xx raises "Metorite is updating" in the shell
#: (`lib/shell/serviceHealth.ts`), and the old callers read the body alone.
RUNS_PARTIAL_HEADER = "X-Runs-Partial"


def _mark_partial(response: Response | None) -> None:
    if response is not None:
        response.headers[RUNS_PARTIAL_HEADER] = "1"


def _parked_runs_on(org: str, asks: dict[str, dict]) -> bool:
    """RESUME-3b: True when a parked row of *org* may name its run. Both
    ``CHAT_RESUME_ORGS`` and ``CHAT_LATE_APPROVE_ORGS`` must name the
    session's org. Each flag reader fails closed. With no question waiting,
    it reads no flag."""
    if not asks:
        return False
    from acb_skills.late_approve import late_approve_on
    from acb_skills.stored_call import chat_resume_on

    return chat_resume_on(org) and late_approve_on(org)


def _parked_run_field(ask: dict, *, live: bool, on: bool) -> dict[str, str]:
    """RESUME-3b: ``{"parkedRunId": <run id>}`` for a parked row, else ``{}``.

    The run id is the ``run_id`` of the thread's newest waiting question of
    the caller (``newest_run_id`` of :func:`_my_waiting_asks`). A row with a
    live run, a flag that is off (*on* False) and a question with no run id
    add no key, so the row stays the row of before, byte for byte."""
    run_id = ask.get("newest_run_id") if on and not live else None
    return {"parkedRunId": run_id} if isinstance(run_id, str) and run_id else {}


def _live_replies_on(org: str, live: list[dict]) -> bool:
    """RESUME-3d: True when a live row of *org* may name its reply row. Both
    ``CHAT_RESUME_ORGS`` and ``CHAT_LATE_APPROVE_ORGS`` must name the
    session's org. Each flag reader fails closed. With no entry that names a
    reply row, it reads no flag."""
    if not any(run.get("messageId") for run in live):
        return False
    from acb_skills.late_approve import late_approve_on
    from acb_skills.stored_call import chat_resume_on

    return chat_resume_on(org) and late_approve_on(org)


def _live_reply_field(run: dict | None, *, on: bool) -> dict[str, str]:
    """RESUME-3d: ``{"messageId": <reply row>}`` for the live row of a
    continuation run, else ``{}``.

    Only a continuation's entry in the live-run index names a reply row
    (``stream_relay.register_live_run``). A plain run, a parked row with no
    live run and a flag that is off (*on* False) add no key, so the row stays
    the row of before, byte for byte."""
    mid = (run or {}).get("messageId") if on else None
    return {"messageId": mid} if isinstance(mid, str) and mid else {}


@router.get(
    "/active-sessions",
    summary="List session IDs that currently have an active (running) agent",
)
async def list_active_sessions(
    user: UserContext = Depends(get_current_user),
    steps: bool = False,
    response: Response = None,  # type: ignore[assignment]  # FastAPI injects it
) -> list[dict]:
    """Return the caller's live sessions: in their org, and visible to them.

    Used by the conversations sidebar to show a pulsing green dot next to
    sessions that are still running in the background, even after a browser
    refresh. Each row is ``threadId``, ``agentName``, ``title`` and
    ``startedAt``.

    🔴 **Security fix (cross-tenant leak of live thread ids).** This route used
    to SCAN ``cc:active:*``, a key with no tenant, so it read every org's live
    runs. The ``chat_session`` row of another org is invisible under FORCE
    RLS, so the "no row yet" fallback below returned that org's thread ids to
    every caller, and the Postgres-error branch returned all of them.

    Now:

    * The candidates come from ONE hash, ``cc:<org>:liveruns``, built through
      the tenant-prefix wrapper for the caller's org
      (``stream_relay.list_live_runs``). Nothing scans the keyspace.
    * A candidate with a ``chat_session`` row is listed only when
      ``SESSION_VISIBLE_SQL`` passes for the caller, under the caller's tenant.
    * A candidate with no row yet (the run started before the browser's upsert
      landed) is listed only when the caller started it.
    * On a Postgres error only the caller's own runs are listed.

    A run that started before this code has no index entry, so it is not
    listed. The relay lives in this process, so a deploy restart ends it.

    **WS-51 S2: ``state``.** Each row carries ``state``, ``running`` or
    ``needs_input`` (``chat_run_continuity.md`` §4 S2). ``needs_input`` comes
    from the ``chat_pending_ask`` rows of the CALLER (their ``actor_email``),
    read under the caller's tenant. A thread whose run parked, or died with a
    question open, has no live run, and is still listed, as ``needs_input``,
    when the caller may see its chat. With ``CHAT_DURABLE_ASKS`` OFF every row
    is ``running``. ``askKind`` names the card.

    **§4.10: ``runId``.** Each row carries the run's own id, or None. It is
    stable for the whole run, and the open chat keys the run by it.

    **§4.10: ``live``.** Each row says whether a run runs for the thread. A
    ``needs_input`` row with ``live: false`` is parked: no run waits on the
    card, and an answer starts a new run. The open chat draws "waiting for
    you" and "parked" differently from it.

    **RESUME-3b: ``parkedRunId``.** A parked row (``needs_input`` and ``live:
    false``) carries the ``run_id`` of the thread's newest waiting question,
    only when ``CHAT_RESUME_ORGS`` and ``CHAT_LATE_APPROVE_ORGS`` both name
    the caller's org. A late Approve of case A goes on under that run id
    (RESUME-2b), so the open chat reads the run that the list names next as
    the SAME run, in the same reply. The key is absent in every other case.
    It comes from the caller's own questions only, read under the caller's
    tenant, so it widens nothing.

    **RESUME-3d: ``messageId``.** The row of a live continuation run (the run
    of a late Approve, RESUME-2a) names its reply row, only when
    ``CHAT_RESUME_ORGS`` and ``CHAT_LATE_APPROVE_ORGS`` both name the
    caller's org. A tab that did not get the 200 then replays the run into
    that row (case A and case B). The value comes from the org's own index
    entry of the run, and only a row that this route already lists carries
    it, so it widens nothing. The key is absent in every other case.

    **WS-51 S3: ``lastStep``.** With ``?steps=1`` a running row carries the
    run's latest step, for example "Search tasks" or "Writing a reply", read
    from the tail of its own stream (``stream_relay.latest_step``). The step is
    a tool NAME or a fixed label, never the text of a result or a progress
    update. It is plain text, at most 60 characters, and None when there is no
    step. The browser asks for it only while the activity panel is open, so
    the 5 s badge poll reads no stream. It is read only for a row this route
    already lists, so it widens nothing. Without ``steps`` every row carries
    ``lastStep: None``.

    **WS-51 S5: a partial list says so.** A Redis error, a Postgres error
    and a failed read of the waiting questions each answer a list that may
    lack runs that still run. Each sets ``X-Runs-Partial: 1``. The browser
    then keeps its last list, so an outage never reads as "every run ended".

    Fences (R7): ``tests/unit/test_active_sessions_tenant.py``,
    ``tests/unit/test_pending_ask_flow.py`` and
    ``tests/unit/test_run_last_step.py``.
    """
    org = (getattr(user, "organization_id", None) or "").strip()
    if not org:
        return []  # no tenant, so no run can be the caller's to see
    me = (user.email or "").strip().lower()
    user_id = user.email or "default"

    # ── The caller's org's live runs: one hash, no SCAN ────────────────
    try:
        from orchestrator.stream_relay import list_live_runs  # noqa: PLC0415

        live = await list_live_runs(org)
    except Exception:  # noqa: BLE001
        _log.warning("chat.active_sessions_redis_failed", exc_info=True)
        _mark_partial(response)
        return []  # Redis unavailable — frontend falls back to local store

    # ── The caller's own questions that still wait (WS-51 S2) ──────────
    asks = await _my_waiting_asks(org, me)
    if asks is None:
        # The read failed: a parked question may be missing (WS-51 S5).
        _mark_partial(response)
        asks = {}

    if not live and not asks:
        return []
    by_tid = {run["threadId"]: run for run in live}
    ids = list(dict.fromkeys([*by_tid, *asks]))
    parked_runs = _parked_runs_on(org, asks)
    live_replies = _live_replies_on(org, live)

    def _state(tid: str) -> dict:
        # ``live``: a run runs for the thread. A ``needs_input`` row with no
        # live run is a PARKED question: an answer starts a new run (owner
        # report 2026-10-19, ``chat_run_continuity.md`` §4.10).
        live = tid in by_tid
        # ``runId``: the run's own id, written once per run in the index. The
        # browser keys a run by it, so a re-register never reads as a new
        # run (re-review of #1171). Only for a row this route already lists.
        run_id = (by_tid.get(tid) or {}).get("runId") or None
        ask = asks.get(tid)
        reply = _live_reply_field(by_tid.get(tid), on=live_replies)
        if ask is None:
            return {"state": "running", "askKind": None, "live": live, "runId": run_id, **reply}
        return {"state": "needs_input", "askKind": ask.get("kind"), "live": live, "runId": run_id,
                **_parked_run_field(ask, live=live, on=parked_runs), **reply}

    def _own_unknown(tid: str) -> dict:
        return {
            "threadId": tid,
            "agentName": "unknown",
            "title": None,
            "startedAt": by_tid.get(tid, {}).get("startedAt") or None,
            **_state(tid),
        }

    async def _with_steps(rows: list[dict]) -> list[dict]:
        # WS-51 S3: the live step, read only for a row this route already
        # lists, and only for a run that runs. A question has no step.
        from orchestrator.stream_relay import latest_step  # noqa: PLC0415

        async def _one(row: dict) -> str | None:
            if not steps:
                return None  # the badge poll: no stream read at all
            if row.get("state") != "running" or row["threadId"] not in by_tid:
                return None
            return await latest_step(row["threadId"], organization_id=org)

        found = await asyncio.gather(*(_one(r) for r in rows), return_exceptions=True)
        for row, step in zip(rows, found, strict=True):
            row["lastStep"] = step if isinstance(step, str) else None
        return rows

    def _is_mine(tid: str) -> bool:
        # A live run the caller started, or a question the caller was asked.
        return bool(me) and (
            by_tid.get(tid, {}).get("actor") == me or tid in asks
        )

    # ── Cross-reference with Postgres for visibility, name and title ───
    try:
        from acb_graph import tenant_session  # noqa: PLC0415
        from sqlalchemy import text  # noqa: PLC0415

        with tenant_session(org) as s:
            rows = s.execute(
                text(
                    "SELECT s.id, s.agent_name, s.title "
                    "FROM chat_session s "
                    "WHERE s.id = ANY(:ids) AND " + SESSION_VISIBLE_SQL
                ),
                {"ids": ids, "uid": user_id},
            ).fetchall()
            # Every row this tenant holds, visible to the caller or not. A row
            # here that is not in `rows` is somebody else's, and stays hidden.
            known = {
                row.id for row in s.execute(
                    text("SELECT id FROM chat_session WHERE id = ANY(:ids)"),
                    {"ids": ids},
                ).fetchall()
            }
    except Exception:  # noqa: BLE001
        # Postgres unavailable: list only the runs the caller started. Their
        # ids are already the caller's. Nobody else's id leaves this route.
        _log.warning("chat.active_sessions_db_failed", exc_info=True)
        _mark_partial(response)
        return await _with_steps(
            [_own_unknown(tid) for tid in ids if tid in by_tid and _is_mine(tid)],
        )

    result = [
        {
            "threadId": r.id,
            "agentName": r.agent_name,
            "title": r.title,
            "startedAt": by_tid.get(r.id, {}).get("startedAt") or None,
            **_state(r.id),
        }
        for r in rows
    ]
    # No session row yet: the run started before the browser's upsert landed.
    # Only the person who started it may see it. A question with no live run
    # and no chat row is a deleted chat's, and is never listed (WS-51 S2).
    for tid in ids:
        if tid not in known and tid in by_tid and _is_mine(tid):
            result.append(_own_unknown(tid))
    return await _with_steps(result)
