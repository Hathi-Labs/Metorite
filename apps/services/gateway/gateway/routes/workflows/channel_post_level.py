"""The level of a channel post step: the route, with no UI (CH-TEAM-2c, task 6009).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-2c,
D131.5. The owner answered Q2 (answer 6f9fc986, 2026-12-13): "The route
only, with no UI now."

* ``GET /workflows/{workflow_id}/channel-posts/{node_id}/level`` returns the
  stored level of the step and the admin cap.
* ``PUT`` the same path with ``{"level": "ask_each_run" | "act_and_report"}``
  moves it. An unknown key, such as an owner, is a 422. An up-move may also
  send ``"digest"``, the digest of the post that the caller showed
  (CH-TEAM-2d-1). Under the lock of the workflow, a digest that differs from
  the digest of the latest version is a 409 ``digest_changed``. A PUT with no
  digest stores the digest of the latest version, as before.

**The order of the checks.** A 404 comes first while
``channel_post.org_allowed`` does not open the org of the session. Then the
body (422). Then the workflow row, locked in ``_tenant_session()``: a
workflow of another org is a 404 under FORCE RLS. Then the right (403).

**Who moves it.** Only the owner moves the level up. The owner, or an admin
with ``admin:access:manage``, moves it down. The route compares
``workflows.owner_email`` with the session through ``publish._is_owner``.
The request never names the owner (R5).

**An up-move** needs a published workflow, a valid ``pinned_post`` of the
latest version, an approval directly above the step that clears the post and
nothing else (``graph.gate_clears_only``, D131.3), an active channel, an
owner who is an active member, and an admin cap that allows the level. Each
missing fact is a 409 with its code. Then the route stores the channel, the
config digest and the version, and it writes one ``app_audit`` row in the
same transaction.

**A down-move is the Undo** (D131.6). It writes Ask each run with the reason
``owner_undo`` or ``admin_down``. A sent mail cannot come back, so the Undo
only sets the level back. A down-move by an admin files one report task for
the owner. The owner's own Undo files none, because the owner did it.

``gateway.team_channels.post_levels`` is the one writer of the level. This
module holds one read of a version, and no write SQL.

Fences: ``tests/unit/test_workflow_channel_post_ladder.py`` and
``tests/unit/test_workflow_channel_post_ladder_r8.py`` (R8).
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Request
from gateway.routes.apps._common import record_app_audit_in
from gateway.routes.workflows import channel_post, park
from gateway.routes.workflows.core import _log, _tenant_session, parse_jsonb, router
from gateway.routes.workflows.engine.graph import gate_clears_only, runtime_gate_of
from gateway.routes.workflows.publish import _is_owner, _lock_workflow_or_404
from gateway.team_channels import post_levels
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text

_PATH = "/{workflow_id}/channel-posts/{node_id}/level"

#: The right of an admin who may move a level down. It is the right of the
#: team channel policy routes (``routes/admin/team_channel_policy.py``).
ACCESS_MANAGE = "admin:access:manage"

#: The ``detail.op`` of the audit row of a move.
LEVEL_OP = "workflow.channel_post_level"

#: The codes of a refused up-move (409).
NOT_PUBLISHED = "not_published"
NO_GATE = "no_gate"
SCOPE_NOT_POST_ONLY = "scope_not_post_only"
BAD_CONFIG = "bad_config"
NO_CHANNEL = "no_channel"
OWNER_NOT_MEMBER = "owner_not_member"
ABOVE_CAP = "above_cap"
DIGEST_CHANGED = "digest_changed"

_WORDS: dict[str, str] = {
    NOT_PUBLISHED: "Publish the workflow first. Only a published step can move up.",
    NO_GATE: "The step needs one Human approval directly above it.",
    SCOPE_NOT_POST_ONLY: "The approval above the step must lead only to the post, and "
                         "no step may run after the post. Act and report clears the "
                         "post only.",
    BAD_CONFIG: "The step config breaks a rule of publish.",
    NO_CHANNEL: "The team channel of the step is not active in this organization.",
    OWNER_NOT_MEMBER: "The owner of the workflow is not an active member.",
    ABOVE_CAP: "An admin cap of this organization does not allow Act and report.",
    DIGEST_CHANGED: "The post of the live version changed after you read it. Read it "
                    "again, and ask again.",
}

_VERSION_SQL = (
    "SELECT serialized FROM workflow_versions "
    "WHERE workflow_id = CAST(:wid AS uuid) AND version = :v"
)

_NODE_MAX = 200


class LevelIn(BaseModel):
    """The body of a PUT. An unknown key, such as an owner or an org, is a 422."""

    model_config = ConfigDict(extra="forbid")

    level: Literal["ask_each_run", "act_and_report"]
    #: The digest of the post that the caller showed (CH-TEAM-2d-1). Only an
    #: up-move reads it. None keeps the behaviour of CH-TEAM-2c.
    digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


async def require_channel_post_flag(
    user: UserContext = Depends(get_current_user),
) -> UserContext:
    """404 unless ``channel_post.org_allowed`` opens the org of the session.
    It reads ``user.organization_id`` and nothing else from the request."""
    if not channel_post.org_allowed(user.organization_id):
        raise HTTPException(status_code=404, detail="Not Found")
    return user


def _ids_or_404(workflow_id: str, node_id: str) -> str:
    """The workflow id as a uuid string. A bad id or a bad node id is a 404,
    so a bad value never reaches the database."""
    try:
        wid = str(uuid.UUID(str(workflow_id)))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Workflow not found") from exc
    if not node_id or len(node_id) > _NODE_MAX:
        raise HTTPException(status_code=404, detail="Step not found")
    return wid


def _refused(code: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": code, "message": _WORDS[code]})


def _answer(wid: str, node_id: str, stored: post_levels.Level | None,
            cap: post_levels.CapState) -> dict[str, Any]:
    body: dict[str, Any] = {
        "workflow_id": wid, "node_id": node_id, "level": post_levels.ASK_EACH_RUN,
        "channel_id": None, "version": None, "set_by": None, "set_at": None, "reason": "",
    }
    if stored is not None:
        body.update(stored.as_dict())
    body["cap"] = cap.level
    return body


async def _up_facts(db: Any, row: Any, node_id: str, org: str) -> dict[str, Any]:
    """The facts of an up-move, or a 409 with the code of the first missing
    one. The order: published, the step, the gate, the post-only scope, the
    config, the channel, the owner, the cap."""
    from gateway.team_channels.store import resolve_channel

    if str(row.status or "") != "published" or not row.latest_version:
        raise _refused(NOT_PUBLISHED)
    version = int(row.latest_version)
    found = (await db.execute(text(_VERSION_SQL),
                              {"wid": str(row.id), "v": version})).first()
    if found is None:
        raise _refused(NOT_PUBLISHED)
    serialized = parse_jsonb(found.serialized, {})
    if node_id not in channel_post.post_nodes(serialized):
        raise HTTPException(status_code=404, detail="Step not found")
    if runtime_gate_of(serialized, node_id) is None:
        raise _refused(NO_GATE)
    if not gate_clears_only(serialized, node_id):
        raise _refused(SCOPE_NOT_POST_ONLY)
    post = channel_post.pinned_post(serialized, node_id)
    if post is None:
        raise _refused(BAD_CONFIG)
    channel = await resolve_channel(db, post.channel_id)
    if channel is None or channel.state != "active":
        raise _refused(NO_CHANNEL)
    owner = str(row.owner_email or "").strip().lower()
    if not await park._owner_in_org(db, owner, org):
        raise _refused(OWNER_NOT_MEMBER)
    cap = await post_levels.read_cap(db)
    if not post_levels.cap_allows(cap.level, post_levels.ACT_AND_REPORT):
        raise _refused(ABOVE_CAP)
    return {"channel_id": post.channel_id, "version": version, "cap": cap,
            "digest": channel_post.post_digest(post.channel_id, post.text, post.refs, owner)}


@router.get(_PATH, summary="Read the level of a channel post step")
async def get_channel_post_level(
    workflow_id: str,
    node_id: str,
    user: UserContext = Depends(require_channel_post_flag),
) -> dict[str, Any]:
    wid = _ids_or_404(workflow_id, node_id)
    async with _tenant_session() as db:
        found = (await db.execute(text("SELECT id FROM workflows WHERE id = CAST(:id AS uuid)"),
                                  {"id": wid})).first()
        if found is None:
            raise HTTPException(status_code=404, detail="Workflow not found")
        stored = await post_levels.read_level(db, wid, node_id)
        cap = await post_levels.read_cap(db)
    return _answer(wid, node_id, stored, cap)


@router.put(_PATH, summary="Move the level of a channel post step")
async def put_channel_post_level(
    workflow_id: str,
    node_id: str,
    request: Request,
    user: UserContext = Depends(require_channel_post_flag),
) -> dict[str, Any]:
    try:
        body = LevelIn.model_validate(await request.json())
    except (ValueError, ValidationError) as exc:
        raise HTTPException(
            status_code=422, detail='The body is {"level": "ask_each_run"} or '
                                    '{"level": "act_and_report"}.') from exc
    wid = _ids_or_404(workflow_id, node_id)
    org = str(user.organization_id or "").strip().lower()
    who = str(user.email or "").strip().lower()
    report_to = ""
    async with _tenant_session() as db:
        row = await _lock_workflow_or_404(db, wid)
        owner = _is_owner(row, user)
        old = await post_levels.read_level(db, wid, node_id)
        old_level = old.level if old is not None else post_levels.ASK_EACH_RUN
        if body.level == post_levels.ACT_AND_REPORT:
            if not owner:
                raise HTTPException(status_code=403,
                                    detail="Only the owner of the workflow moves the level up.")
            facts = await _up_facts(db, row, node_id, org)
            if body.digest is not None and body.digest != facts["digest"]:
                raise _refused(DIGEST_CHANGED)
            new = await post_levels.raise_level(
                db, workflow_id=wid, node_id=node_id, channel_id=facts["channel_id"],
                digest=facts["digest"], version=facts["version"], by=who)
            cap = facts["cap"]
            moved = True
        else:
            if not (owner or user.has_permission(ACCESS_MANAGE)):
                raise HTTPException(
                    status_code=403,
                    detail="Only the owner of the workflow or an admin moves the level down.")
            reason = post_levels.OWNER_UNDO if owner else post_levels.ADMIN_DOWN
            report_to = "" if owner else str(row.owner_email or "").strip().lower()
            moved = await channel_post.set_back(
                db, workflow_id=wid, workflow_name=str(row.name or ""), node_id=node_id,
                owner=report_to, reason=reason, by=who)
            new = await post_levels.read_level(db, wid, node_id)
            cap = await post_levels.read_cap(db)
        if moved:
            await record_app_audit_in(
                db, app_id=wid, user_email=who, kind="action",
                detail={"op": LEVEL_OP, "subject": "workflow", "node_id": node_id,
                        "from": old_level, "to": body.level},
                app_version=int(row.latest_version) if row.latest_version else None)
    if moved:
        _log.info("workflows.channel_post_level_set", workflow_id=wid, node_id=node_id,
                  level=body.level, by=who)
    if moved and report_to:
        await park.bump_owner_my_day(org, report_to)
    return _answer(wid, node_id, new, cap)
