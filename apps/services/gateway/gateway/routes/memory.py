"""Memory API endpoints — Mem0 episodic memory (WBS 2.5).

Endpoints
---------
GET    /memory/{scope}                    List stored memories in a scope
POST   /memory/{scope}/search             Semantic search over a scope
DELETE /memory/{scope}/{memory_id}        Delete a single memory
POST   /memory/{scope}/add                Manually save a conversation to Mem0

Authorization
-------------
The path parameter is a **scope key**, not a user id — ``acb_memory.scope_key``
mints three shapes and this router must answer for all of them:

    a@b.com        that person's private episodic memory
    agent:<name>   memory shared across every user of that agent
    org:<org id>   the memory of one organization (KG-9). Only its own members
                   reach it. Another org's id answers 404
    org:global     the OLD org key, shared by every organization. Nothing
                   writes it after KG-9. The memory tenant guard keeps Mem0
                   off while two organizations exist

``require_internal_auth`` was doing the whole job here, and it was the wrong
job. It proves the CALLER IS THE PLATFORM — which the Next.js BFF is, on behalf
of every signed-in user (``src/app/api/memory/[...path]/route.ts`` forwards the
internal token and the caller's identity headers together). So it stopped
outsiders and nobody else: any member could read, search, or delete any
colleague's private memories by putting their email in a URL, and the code
comment saying "would otherwise be an anonymous IDOR" was right about the shape
and wrong about who was excluded. See ``docs/multiplayer/memory-clearance.md``
§2.1 and ``docs/multiplayer/README.md`` §8 (Phase 0).

Both dependencies now apply: the token proves the request came through the
platform, ``_authorize_scope`` proves this person may touch this scope.
"""
from __future__ import annotations

import asyncio
from typing import Any

from acb_auth import UserContext, get_current_user, require_internal_auth
from acb_auth.roles import UserRole
from acb_common import get_logger
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

_log = get_logger("gateway.memory")

router = APIRouter(
    prefix="/memory", tags=["memory"],
    dependencies=[Depends(require_internal_auth)],
)

#: Mirrors ``acb_memory.compartments``. Duplicated as constants rather than
#: imported so authorization still works when Mem0 is not installed — a router
#: that fails open because an optional dependency is missing is not a gate.
AGENT_SCOPE_PREFIX = "agent:"
ORG_SCOPE_KEY = "org:global"
ORG_SCOPE_PREFIX = "org:"
ROOM_SCOPE_PREFIX = "room:"
PREFS_SCOPE_PREFIX = "prefs:"


#: Why the save on close kept nothing (TC-3a). The words of a chat that is gone
#: and of a fault are neutral, because nobody knows what that chat read.
_SKIPPED = {"used": "team_chat", "gone": "chat_gone", "unknown": "not_checked"}


class SearchRequest(BaseModel):
    query: str
    limit: int = 8


class AddRequest(BaseModel):
    messages: list[dict[str, str]]
    agent_id: str = "orchestrator"
    #: The chat thread that the turns come from (task 4732). When it holds a
    #: forwarded WhatsApp message, the save is skipped.
    thread_id: str | None = None


def _deny(detail: str, status_code: int = 403) -> HTTPException:
    return HTTPException(status_code=status_code, detail=detail)


def _authorize_org(user: UserContext, *, write: bool) -> None:
    """Everyone with a role reads org memory; contributing to it is the gated
    act, because an agent that can silently append is how org memory fills with
    noise (migration 131)."""
    needed = "memory:write_org" if write else "memory:read_org"
    if not user.has_permission(needed):
        raise _deny(f"Forbidden: organisation memory needs '{needed}'.")


def _authorize_own_org(scope: str, user: UserContext, *, write: bool) -> None:
    """KG-9: ``org:<org id>`` is the memory of one organization.

    The org id must be the member's own, from the session. Another org's id
    answers 404, as an unknown scope does, so the answer says nothing about
    that org. Then the ``memory:*_org`` rule applies as for the old key.
    """
    org = scope[len(ORG_SCOPE_PREFIX):].strip().lower()
    mine = str(getattr(user, "organization_id", None) or "").strip().lower()
    if not org or not mine or org != mine:
        raise _deny("Unknown memory scope", 404)
    _authorize_org(user, write=write)


def _authorize_room(scope: str, user: UserContext, *, write: bool) -> None:
    """A room's memory has exactly the room's audience, so membership already
    answers this — the same predicate the transcript uses, because a room
    compartment holds what the transcript established."""
    thread_id = scope[len(ROOM_SCOPE_PREFIX):]
    if not thread_id:
        raise _deny("Unknown memory scope", 404)
    from gateway.rooms import resolve_room_access
    access = resolve_room_access(
        thread_id, user.email or "",
        organization_id=getattr(user, "organization_id", None),
    )
    if not access.can_read or (write and not access.can_send):
        raise _deny("Forbidden: that is another conversation's memory.")


def _authorize_prefs(scope: str, user: UserContext) -> None:
    """Preferences describe a person and travel with them into rooms, but they
    remain that person's to read and change."""
    owner = scope[len(PREFS_SCOPE_PREFIX):]
    if not owner or owner.strip().lower() != (user.email or "").strip().lower():
        raise _deny("Forbidden: those are somebody else's preferences.")


def _authorize_agent(scope: str, user: UserContext) -> None:
    """Agent memory is shared across the agent's users by design, so the
    question is whether you are one of them — the same ``agents:run:<name>``
    the run path enforces."""
    agent = scope[len(AGENT_SCOPE_PREFIX):]
    if not agent or not user.can_run_agent(agent):
        raise _deny(f"Forbidden: no access to agent '{agent}'.")


def _authorize_person(scope: str, user: UserContext) -> None:
    """A person's episodic memory is theirs alone.

    Deliberately not readable by admins: administering members is not the same
    as reading what they told an agent in private, and nothing in the product
    needs it. If that changes it should arrive as a named feature with an audit
    trail, not as a side effect of holding ``admin:members:manage``.
    """
    if scope.strip().lower() != (user.email or "").strip().lower():
        _log.warning(
            "memory.cross_user_denied",
            actor=(user.email or "")[:40], scope=scope[:40],
        )
        raise _deny("Forbidden: that is somebody else's private memory.")


def _canonical_scope(scope: str) -> str:
    """The one spelling of a scope key that the readers use (KG-9 review).

    ``org:<org id>`` is lowercase, as ``acb_memory.org_scope_key`` writes it.
    Each handler authorizes and then calls Mem0 with this value, never with the
    raw path. Else ``org:<ID>`` in capitals passes the check and writes a key
    that no reader reads.
    """
    scope = (scope or "").strip()
    if scope.startswith(ORG_SCOPE_PREFIX):
        return scope.lower()
    return scope


def _authorize_scope(scope: str, user: UserContext, *, write: bool) -> None:
    """Raise 403/404 unless *user* may touch this memory scope.

    One rule per scope shape, and an unrecognised shape is refused rather than
    waved through — a scope vocabulary that grows must fail closed here, not
    quietly become world-readable.
    """
    scope = (scope or "").strip()
    if not scope:
        raise _deny("Unknown memory scope", 404)

    #: Scopes naming a PERSON or a membership rather than a shared store. A
    #: service principal must assert an identity to reach any of them: omitting
    #: an identity has to fail closed, since omission is how the original hole
    #: happened (`lib/memory.ts` forgot the header and got god mode).
    personal = (
        "@" in scope
        or scope.startswith(PREFS_SCOPE_PREFIX)
        or scope.startswith(ROOM_SCOPE_PREFIX)
    )
    if user.role is UserRole.AGENT and user.has_permission("*"):
        if not personal:
            return
        _log.warning("memory.service_call_without_identity", scope=scope[:40])
        raise _deny(
            "Forbidden: reading a person's memory requires acting as that "
            "person — send X-User-Email alongside the token."
        )

    if scope == ORG_SCOPE_KEY:
        return _authorize_org(user, write=write)
    if scope.startswith(ORG_SCOPE_PREFIX):
        return _authorize_own_org(scope, user, write=write)
    if scope.startswith(ROOM_SCOPE_PREFIX):
        return _authorize_room(scope, user, write=write)
    if scope.startswith(PREFS_SCOPE_PREFIX):
        return _authorize_prefs(scope, user)
    if scope.startswith(AGENT_SCOPE_PREFIX):
        return _authorize_agent(scope, user)
    if "@" in scope:
        return _authorize_person(scope, user)
    raise _deny("Unknown memory scope", 404)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_mem0() -> Any:
    """Return the MemoryClient, or None if Mem0 is disabled."""
    try:
        from acb_memory import get_memory_client  # noqa: PLC0415
        return get_memory_client()
    except ImportError:
        return None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/{scope}", summary="List all memories in a scope")
async def list_memories(
    scope: str,
    user: UserContext = Depends(get_current_user),
) -> list[dict]:
    """Return all stored episodic memories in *scope*."""
    scope = _canonical_scope(scope)
    _authorize_scope(scope, user, write=False)
    client = _get_mem0()
    if client is None:
        return []
    return await client.get_all(scope)


@router.post("/{scope}/search", summary="Semantic search over memories")
async def search_memories(
    scope: str,
    req: SearchRequest,
    user: UserContext = Depends(get_current_user),
) -> list[dict]:
    """Return memories in *scope* semantically relevant to the query."""
    scope = _canonical_scope(scope)
    _authorize_scope(scope, user, write=False)
    client = _get_mem0()
    if client is None:
        return []
    return await client.search(scope, req.query, limit=req.limit)


@router.delete("/{scope}/{memory_id}", status_code=204, summary="Delete a memory")
async def delete_memory(
    scope: str,
    memory_id: str,
    user: UserContext = Depends(get_current_user),
) -> None:
    """Delete a single stored memory by ID, from a scope you may write.

    Two checks, because ``MemoryClient.delete`` takes only a memory id and so
    cannot enforce anything itself: authorize the scope, then confirm the
    memory is actually IN it. Without the second, naming your own scope and
    somebody else's memory id would delete their memory — the same IDOR one
    level down, and the one a path-parameter check alone would leave open.
    """
    scope = _canonical_scope(scope)
    _authorize_scope(scope, user, write=True)
    client = _get_mem0()
    if client is None:
        return
    # KG-9 review: the owner read of a delete is not gated by the memory
    # tenant guard, as the delete is not. A refused layer must still forget.
    # The read names this one authorized scope, so the isolation check holds.
    # The keys `agent:<name>` and `org:global` hold no org. While the layer
    # is refused (two orgs exist) their ids span every org, so a delete there
    # could remove another org's memory. Refuse them until KG-11 (review P2).
    from acb_memory import memory_tenancy_ok  # noqa: PLC0415

    if (scope.startswith("agent:") or scope == "org:global") and not (
        await memory_tenancy_ok()
    ):
        raise HTTPException(status_code=404, detail="Memory not found")
    owned = await client.scope_ids(scope)
    if memory_id not in owned:
        # 404, not 403: whether a memory id exists elsewhere is itself
        # something the caller should not be able to probe for.
        raise HTTPException(status_code=404, detail="Memory not found")
    await client.delete(memory_id)


#: One row when a member other than *me* wrote a message of the chat. A row
#: with no author is older than the column, and it is the creator's.
_OTHER_AUTHOR_SQL = (
    "SELECT 1 FROM chat_message m JOIN chat_session s ON s.id = m.session_id "
    "WHERE m.session_id = :sid AND m.role = 'user' "
    "AND LOWER(COALESCE(NULLIF(TRIM(m.author_email), ''), TRIM(s.user_id), '')) <> :me LIMIT 1"
)


async def other_member_wrote(org: str | None, me: str, thread_id: str) -> bool:
    """True when a member other than *me* wrote in the chat.

    It holds a chat that was shared and is private again: the words of the
    others are still in it. The run end asks it too
    (``routes/agent.py::_extract_run_memory``). The org and the member are the
    session's (R5). A fault is True, so nothing is kept (fail closed).
    """
    from gateway.db import tenant_session
    from sqlalchemy import text

    me = me.strip().lower()
    if not me or not org:
        return True
    try:
        async with tenant_session(org) as db:
            return (await db.execute(
                text(_OTHER_AUTHOR_SQL), {"sid": thread_id, "me": me})).first() is not None
    except Exception as exc:  # the class only
        _log.warning("memory.author_check_failed", error_type=type(exc).__name__)
        return True


async def _own_chat_only(user: UserContext, thread_id: str) -> bool:
    """True when only *user* can read the chat *thread_id*, and each member
    message in it is theirs. The room rule is ``rooms.room_is_solo``. A fault
    is False, so the save is skipped (fail closed).
    """
    from gateway.rooms import resolve_room_access, room_is_solo

    me = (user.email or "").strip().lower()
    org = getattr(user, "organization_id", None)
    if not me or not org:
        return False
    try:
        room = await asyncio.to_thread(
            resolve_room_access, thread_id, me, organization_id=org)
    except Exception as exc:  # the class only
        _log.warning("memory.room_check_failed", error_type=type(exc).__name__)
        return False
    return room_is_solo(room) and not await other_member_wrote(org, me, thread_id)


@router.post("/{scope}/add", status_code=202, summary="Save a conversation to Mem0")
async def add_memories(
    scope: str,
    req: AddRequest,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Extract and store facts from the provided messages.

    This endpoint is called by the Control Plane after a session ends.
    The extraction runs asynchronously — returns 202 immediately.
    """
    scope = _canonical_scope(scope)
    _authorize_scope(scope, user, write=True)
    # Task 4732 (WB-45): a forwarded WhatsApp message is never the member's
    # own words. The web chat sends its thread's turns as plain member turns,
    # so a thread that holds a forward is not saved at all. The org is the
    # session's (R5), and a fault of the read skips the save (fail closed).
    # No flag: the path is older than WB-45. Fence:
    # ``tests/unit/test_memory_forward_guard.py``.
    from gateway.routes.whatsapp_channel.bot_run import forward_blocks_memory

    if await forward_blocks_memory(getattr(user, "organization_id", None), req.thread_id):
        _log.info("memory.add_skipped_forwarded_thread")
        return {"status": "skipped", "reason": "forwarded_thread"}
    # TC-3a (team_chats.md §7.3): no memory keeps a message of a team chat
    # (D251). A chat that read one saves nothing. A chat that is gone saves
    # nothing too, because it can have read one before its delete in another
    # tab. So does a fault of the read. The org is the session's. A chat that
    # read mail is not held here (H-336). Fence:
    # ``tests/unit/test_team_chats_guards_r8.py``.
    from gateway import team_chat_mark

    state = await team_chat_mark.chat_state(
        getattr(user, "organization_id", None), req.thread_id)
    if state != team_chat_mark.CLEAR:
        _log.info("memory.add_skipped_team_chat", state=state)
        return {"status": "skipped", "reason": _SKIPPED.get(state, "not_checked")}
    # Task 6173: the memory of one member never keeps a chat that another
    # member reads or wrote in. A room keeps its own memory at the run end.
    # Fence: ``tests/unit/test_private_memory_in_rooms_r8.py``.
    if req.thread_id and scope != f"{ROOM_SCOPE_PREFIX}{req.thread_id}" and not (
        await _own_chat_only(user, req.thread_id)
    ):
        _log.info("memory.add_skipped_shared_room")
        return {"status": "skipped", "reason": "shared_room"}
    client = _get_mem0()
    if client is None:
        return {"status": "mem0_disabled"}
    # WS-54 fix round 4, item 2: the chat sends its turns here
    # (chatMemorySave.ts). A SETUP marker of the model must not reach Mem0.
    from acb_common.setup_markers import redact_tree

    messages = redact_tree(req.messages)
    # Fire-and-forget: don't block the response
    asyncio.create_task(
        client.add(scope, messages, agent_id=req.agent_id)
    )
    return {"status": "queued", "message_count": len(req.messages)}


@router.get("/{scope}/status", summary="Memory system status")
async def memory_status(
    scope: str,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Return the status of both memory layers for *scope*.

    Gated like the others: the count alone tells you how much a colleague has
    stored, which is not much and is still not yours to know.
    """
    scope = _canonical_scope(scope)
    _authorize_scope(scope, user, write=False)
    from acb_common import get_settings  # noqa: PLC0415

    settings = get_settings()
    mem0_enabled: bool = getattr(settings, "mem0_enabled", False)
    graphiti_enabled: bool = getattr(settings, "graphiti_enabled", False)

    mem0_count = 0
    if mem0_enabled:
        client = _get_mem0()
        if client:
            memories = await client.get_all(scope)
            mem0_count = len(memories)

    return {
        "mem0_enabled": mem0_enabled,
        "graphiti_enabled": graphiti_enabled,
        "count": mem0_count,
    }
