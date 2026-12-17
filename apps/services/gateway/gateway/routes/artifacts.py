"""The artifact registry routes (WS-60 AM-1).

Spec: ``project-docs/specs/artifact_management.md`` §8 (the API) and §11
AM-1.

    GET /artifacts               → {rows, limit, offset}
    GET /artifacts/{id}          → the row
    GET /artifacts/{id}/content  → the bytes (AM-10)

Each reads ``artifacts`` through ``acb_memory.artifacts``, under the tenant
the request bound and the member's own ``can_read`` (rules 1 and 2 of §5.2
in this slice). The content route reads the bytes from ``agent_blob`` by the
row's store key. It is the ONE reader of a file that a chat delete kept
(``outputs/.kept/``): every workspace route refuses that path. With
``ARTIFACT_REGISTRY_ENABLED`` off, each answers 404, so the app stays dark.

The router is gated on ``feature:artifacts`` by construction
(``require_feature_router``), so a route added here later is gated too.
"""
from __future__ import annotations

import asyncio
import mimetypes
import uuid
from pathlib import PurePosixPath
from typing import Any, Literal

from acb_auth import UserContext, get_current_user, require_feature_router
from acb_memory import artifacts as registry
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

router = APIRouter(
    prefix="/artifacts",
    tags=["artifacts"],
    dependencies=[require_feature_router("artifacts")],
)


def _off() -> HTTPException:
    return HTTPException(status_code=404, detail="Not found")


@router.get("")
async def list_artifacts(
    q: str | None = Query(None, max_length=200, description="Words to find"),
    kind: str | None = Query(None, max_length=20),
    made_by: str | None = Query(None, max_length=120),
    via: str | None = Query(None, max_length=80),
    by: str | None = Query(None, max_length=10, description="member or agent"),
    session_id: str | None = Query(None, max_length=200),
    scope: str | None = Query(None, max_length=20),
    status: str = Query("active", max_length=20),
    sort: str = Query("recent", max_length=20),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    _user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The artifacts the member can read, newest activity first."""
    if not registry.enabled():
        raise _off()
    rows = await registry.list_artifacts(
        _user.email or "",
        q=q, kind=kind, made_by=made_by, via=via, by=by, session_id=session_id,
        scope=scope, status=status, sort=sort, limit=limit, offset=offset,
    )
    from gateway.chat_keep import stays

    # AM-10: whether a delete of the row's chat keeps the file. The delete
    # dialog counts by it, and the delete acts by the same rule.
    rows = [{**row, "stays": stays(str(row["path"]))} for row in rows]
    return {"rows": rows, "limit": limit, "offset": offset}


@router.get("/{artifact_id}")
async def get_artifact(
    artifact_id: str,
    _user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One artifact. A row the member cannot read answers 404, never 403."""
    if not registry.enabled():
        raise _off()
    try:
        parsed = str(uuid.UUID(artifact_id))
    except ValueError:
        raise _off() from None
    row = await registry.get_artifact(parsed, _user.email or "")
    if row is None:
        raise _off()
    return row


#: The characters a quoted header file name cannot hold.
_HEADER_UNSAFE = frozenset({'"', "\\", "\r", "\n"})


def _header_name(name: str) -> str:
    """*name* as a ``Content-Disposition`` file name: no quote, no line break,
    and no character that a Latin-1 header cannot hold."""
    plain = "".join(c for c in name if c not in _HEADER_UNSAFE)
    return plain.encode("ascii", "replace").decode("ascii") or "file"


#: A type that a browser runs. This route sends it as a download: the bytes
#: come from a member or a model, and they must not run on our own origin.
_ACTIVE_TYPES = frozenset({
    "text/html", "application/xhtml+xml", "image/svg+xml", "text/xml", "application/xml",
})


def _served(path: str) -> bool:
    """False for a name that no reader serves: a secret, a dotfile or build junk.

    A kept file follows ``chat_keep.stays``, so a member still opens their own
    upload. The chat of it is gone, and nothing else serves it.
    """
    from acb_skills.agent_paths import is_blocked_rel, is_kept_rel
    from gateway.chat_keep import stays

    return stays(path) if is_kept_rel(path) else not is_blocked_rel(path)


async def _chat_admits(row: dict[str, Any], user: UserContext) -> bool:
    """False when *row* is a file of a chat that *user* may not read now.

    The registry never widens what H-201 and H-227 narrowed (§5.2). A row keeps
    its owner, so a member who left a room could else read what a later run
    wrote at the same path. A kept file left its chat, and an ``org`` file was
    shared with each member, so the owner rule is enough for both. A chat that
    is gone, or that never had a row, narrows nothing.

    Only a personal dir (``u:<email>``) holds the files of one member, so
    every other store key is checked, the older ``''`` key too. A LOOSE file
    there (from before the thread folders) opens here for nobody. Another session can have written its newest
    bytes, and only the session routes read the history that tells.
    """
    from acb_skills.agent_paths import is_kept_rel, is_personal_instance, thread_file_parts
    from gateway.rooms import resolve_room_access

    path = str(row["path"])
    if row.get("scope") == "org" or is_kept_rel(path) or is_personal_instance(row["instance"]):
        return True
    found = thread_file_parts(path)
    if found is None:
        return False
    room = await asyncio.to_thread(
        resolve_room_access, found[1], user.email or "",
        organization_id=user.organization_id,
    )
    return not room.resolve_failed and (room.unknown_session or room.can_read)


@router.get("/{artifact_id}/content")
async def get_artifact_content(
    artifact_id: str,
    format_: Literal["table", "slides", "text"] | None = Query(
        None, alias="format",
        description="table, slides or text: the file as parsed JSON, as the viewer reads it (AM-2a)",
    ),
    _user: UserContext = Depends(get_current_user),
) -> Response:
    """The bytes of one artifact (AM-10 item 6). AM-2's viewer reads it too.

    The row comes from the tenant session and ``can_read``, as ``GET
    /artifacts/{id}`` does. So a row that the member may not read answers 404,
    and no other status tells that it exists. The bytes come from
    ``agent_blob`` by the row's agent, instance and path, under the tenant of
    the authenticated identity. The size cap is that of ``GET
    /agent/artifacts/file``. A type that a browser runs is a download.
    """
    from acb_memory import get_file
    from gateway.routes.workspace import _MAX_FILE_BYTES

    if not registry.enabled():
        raise _off()
    try:
        parsed = str(uuid.UUID(artifact_id))
    except ValueError:
        raise _off() from None
    row = await registry.get_artifact(parsed, _user.email or "")
    if row is None or not _served(str(row["path"])) or not await _chat_admits(row, _user):
        raise _off()
    data = await get_file(
        str(row["agent_name"]), str(row["path"]), instance=str(row["instance"]),
        organization_id=_user.organization_id,
    )
    if data is None:
        raise _off()
    if len(data) > _MAX_FILE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Maximum is {_MAX_FILE_BYTES} bytes.",
        )
    name = str(row["path"]).rsplit("/", 1)[-1]
    if format_ in ("table", "slides", "text"):
        # AM-2a: the viewer asks for a workbook, a deck or an office file as
        # parsed JSON. The parse is the one the workspace route calls.
        from gateway.table_preview import preview_response

        return await preview_response(format_, data, PurePosixPath(name).suffix)
    mime, _ = mimetypes.guess_type(name)
    media_type = mime or "application/octet-stream"
    how = "attachment" if media_type in _ACTIVE_TYPES else "inline"
    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Content-Disposition": f'{how}; filename="{_header_name(name)}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
