"""The live post of a channel post step, for the chat card (CH-TEAM-2d-1, task 6314).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-2d.

``GET /workflows/{workflow_id}/channel-posts/{node_id}`` returns what the
chat card of a level move shows: the name of the workflow, the latest
version, the channel and the text of the post in that version, and the
digest that an up-move stores. It also returns who may move the level, and
the 409 that an up-move would get now. The chat tool
``studio_workflow_post_level`` reads it before its card, and again after
``approved``.

Why a read of its own: the up-move of ``channel_post_level.py`` binds the
post of the LATEST VERSION. ``GET /workflows/{id}`` gives the draft, and a
draft can differ from the live version (a rollback leaves the draft alone).
So the card must show the text of the version, and no other route gives it.

Rules that must stay true:

* It writes nothing. It holds no write SQL.
* It answers 404 first while ``channel_post.org_allowed`` does not open the
  org of the session, as the level route does. A workflow of another org is
  a 404 under FORCE RLS.
* The facts of an up-move are the facts of the level route: it calls
  ``channel_post_level._up_facts``, so the two can never differ. Only the
  owner gets ``up_refusal``, because only the owner moves a level up.
* The post (the channel, its title and the text) goes only to a caller who
  may move the level: the owner (``publish._is_owner``), or an admin with
  ``admin:access:manage``. Another member gets ``post: null``. Fence: R8
  ``test_r8_a_member_who_may_not_move_it_reads_no_post``.
* A step that the latest version no longer holds, but that has a stored
  level, is NOT a 404. The read gives ``in_version: false`` and
  ``post: null``, so the chat Undo can still set the level back. A rollback
  to an old version must never find the step at Act and report. Fence: R8
  ``test_r8_the_undo_of_a_step_that_the_live_version_dropped``.
* The request never names the owner or the org (R5).

Fences: ``tests/unit/test_studio_workflow_level_tool.py`` and
``tests/unit/test_studio_workflow_level_tool_r8.py`` (R8). The 404 of an org
off the flag: R8 ``test_r8_an_org_off_the_flag_reads_a_404``.
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext
from fastapi import Depends, HTTPException
from gateway.routes.workflows import channel_post
from gateway.routes.workflows.channel_post_level import (
    _VERSION_SQL,
    ACCESS_MANAGE,
    _ids_or_404,
    _up_facts,
    require_channel_post_flag,
)
from gateway.routes.workflows.core import (
    _tenant_session,
    load_workflow_or_404,
    parse_jsonb,
    router,
)
from gateway.routes.workflows.publish import _is_owner
from gateway.team_channels import post_levels
from sqlalchemy import text

_PATH = "/{workflow_id}/channel-posts/{node_id}"


async def _post_of(db: Any, row: Any,
                   node_id: str) -> tuple[bool, channel_post.PinnedPost | None]:
    """``(dropped, post)``. *dropped* is True when the latest version holds no
    such step. *post* is the pinned post of *node_id* in that version, or None."""
    if not row.latest_version:
        return False, None
    found = (await db.execute(text(_VERSION_SQL),
                              {"wid": str(row.id), "v": int(row.latest_version)})).first()
    if found is None:
        return False, None
    serialized = parse_jsonb(found.serialized, {})
    if node_id not in channel_post.post_nodes(serialized):
        return True, None
    return False, channel_post.pinned_post(serialized, node_id)


@router.get(_PATH, summary="Read the live post of a channel post step")
async def get_channel_post_view(
    workflow_id: str,
    node_id: str,
    user: UserContext = Depends(require_channel_post_flag),
) -> dict[str, Any]:
    from gateway.team_channels.store import resolve_channel

    wid = _ids_or_404(workflow_id, node_id)
    org = str(user.organization_id or "").strip().lower()
    async with _tenant_session() as db:
        row = await load_workflow_or_404(db, wid)
        owner = _is_owner(row, user)
        may_lower = owner or user.has_permission(ACCESS_MANAGE)
        dropped, post = await _post_of(db, row, node_id)
        # A dropped step with no stored level is a step that never was.
        if dropped and await post_levels.read_level(db, wid, node_id) is None:
            raise HTTPException(status_code=404, detail="Step not found")
        refusal: dict[str, Any] | None = None
        if owner and not dropped:
            try:
                await _up_facts(db, row, node_id, org)
            except HTTPException as exc:
                if exc.status_code != 409:
                    raise
                refusal = exc.detail if isinstance(exc.detail, dict) else {
                    "code": "", "message": str(exc.detail)}
        shown: dict[str, Any] | None = None
        if post is not None and may_lower:
            channel = await resolve_channel(db, post.channel_id)
            stored_owner = str(row.owner_email or "").strip().lower()
            shown = {
                "channel_id": post.channel_id,
                "channel_title": channel.title if channel is not None else None,
                "text": post.text,
                "refs": len(post.refs),
                "digest": channel_post.post_digest(
                    post.channel_id, post.text, post.refs, stored_owner),
            }
    return {
        "workflow_id": wid,
        "node_id": node_id,
        "workflow_name": str(row.name or ""),
        "status": str(row.status or ""),
        "version": int(row.latest_version) if row.latest_version else None,
        "owner": owner,
        "may_lower": may_lower,
        "in_version": not dropped,
        "post": shown,
        "up_refusal": refusal,
    }
