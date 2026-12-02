"""WS-WB WB-5a — the hand-over setting of an org.

Spec: ``project-docs/specs/whatsapp_bots.md`` §14.3 (WB-5a). Task 2656.

``GET /whatsapp/org/handover`` and ``PUT /whatsapp/org/handover`` read and
write the one org setting ``whatsapp_handover``, with the shape
``{project_id, reply_text?}``. WB-5b reads it to make the task of a hand-over
and to send the fixed reply. In WB-5a nothing else reads it.

Who may call them: ``feature:whatsapp`` (the router of the package) and
``integrations:manage``, as the org connect (``org_numbers.py``). The org
comes from the session, never from the body (contract R11).

The order is the contract:

1. Refuse with 403 when ``WHATSAPP_BOTS_ORGS`` does not hold the org
   (``org_events.bots_enabled``, the one reader of the flag). So with the flag
   off, no route here answers 200.
2. The PUT refuses a ``reply_text`` that is blank, longer than
   :data:`REPLY_MAX` characters, or that holds a control character other than
   a new line (422).
3. The PUT opens the project through the project visibility seam
   (``core.load_visible_project``). A project of another org, an unknown
   project and a project that the caller cannot open give the same 404. The
   caller holds ``integrations:manage``, and that right alone does not open
   a private or a sealed project. The statement gets only the canonical id
   (:func:`canonical_id`), so an id that Postgres refuses also gives 404.
   Only the PUT reads the project ``FOR SHARE``.
4. ``github_issues.intake_refusal`` refuses a personal, archived or sealed
   project, and a node that holds no tasks (422, with the word as the code).
5. One upsert of ``org_settings`` in the bound session, then one audit event.

**The read.** :func:`load_setting` reads the setting in the caller's bound
async session. It never calls ``acb_common.org_settings.load_org_setting``,
because that opens a sync connection and turns a fault into the default.
Here a fault raises. WB-5b's consumer calls :func:`load_setting` in its own
bound session.

Fence: ``tests/unit/test_wa_handover_setting_r8.py`` (R8).
"""

from __future__ import annotations

import json
import unicodedata
import uuid
from typing import Any

from acb_auth import UserContext, get_current_user, require_permission
from acb_common import get_logger
from fastapi import Depends, HTTPException
from gateway.routes.integrations import MANAGE_PERMISSION
from gateway.routes.whatsapp import org_events
from gateway.routes.whatsapp.core import _tenant_session, router
from gateway.routes.whatsapp.org_numbers import BOTS_OFF, _org
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

_log = get_logger("gateway.whatsapp.org_handover")

#: The key of the one org setting of the hand-over.
SETTING_KEY = "whatsapp_handover"

#: The longest fixed reply that an org may set, in characters.
REPLY_MAX = 1000

#: The bound org, from the session. RLS checks the same value.
_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_READ_SQL = (
    f"SELECT value FROM org_settings WHERE organization_id = {_BOUND_ORG} "
    "AND key = :key"
)

#: The upsert of ``routes/people/schedule.py``: it names the bound org and
#: arbitrates on ``(organization_id, key)``, the key of migration 234.
_UPSERT_SQL = (
    "INSERT INTO org_settings (organization_id, key, value, updated_by, updated_at) "
    f"VALUES ({_BOUND_ORG}, :key, CAST(:value AS JSONB), :by, now()) "
    "ON CONFLICT (organization_id, key) DO UPDATE "
    "SET value = EXCLUDED.value, updated_by = EXCLUDED.updated_by, updated_at = now()"
)

PROJECT_NOT_FOUND = "Project not found"

#: The 422 of each word of ``github_issues.intake_refusal``.
_REFUSAL_WORDS = {
    "missing": "Pick a project.",
    "personal": "A personal project cannot take WhatsApp hand-overs. Pick another project.",
    "archived": "This project is archived. Pick another project.",
    "sealed": "This project is sealed. Pick another project.",
    "no_tasks": "This node holds no tasks. Pick a project.",
}


class HandoverIn(BaseModel):
    """What an admin sends. No field names an org."""
    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(max_length=64)
    reply_text: str | None = None


class HandoverOut(BaseModel):
    #: The stored project, only when the caller can open it.
    project_id: str | None
    reply_text: str | None
    #: True when the org has a stored project, also one that the caller
    #: cannot open.
    configured: bool


def reply_refusal(reply_text: str | None) -> str | None:
    """Why *reply_text* cannot be the fixed reply, or ``None``. Pure."""
    if reply_text is None:
        return None
    if not reply_text.strip():
        return "The reply text is blank. Leave it out to use the default reply."
    if len(reply_text) > REPLY_MAX:
        return f"The reply text is longer than {REPLY_MAX} characters."
    if any(ch != "\n" and unicodedata.category(ch) == "Cc" for ch in reply_text):
        return "The reply text holds a control character. Only a new line is allowed."
    # A lone surrogate (category Cs) is not text. Postgres refuses it, so the
    # upsert would answer 500.
    if any(unicodedata.category(ch) == "Cs" for ch in reply_text):
        return "The reply text holds a broken character."
    return None


def parse_setting(value: Any) -> dict[str, str | None] | None:
    """The stored value as ``{project_id, reply_text}``, or ``None`` when no
    project id is in it. Pure."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if not isinstance(value, dict):
        return None
    project_id = value.get("project_id")
    if not isinstance(project_id, str) or not project_id:
        return None
    reply = value.get("reply_text")
    return {"project_id": project_id,
            "reply_text": reply if isinstance(reply, str) else None}


async def load_setting(db: Any) -> dict[str, str | None] | None:
    """The setting of the org that *db* is bound to, or ``None``.

    The statement names the bound org, and RLS checks it. A fault raises."""
    row = (await db.execute(text(_READ_SQL), {"key": SETTING_KEY})).fetchone()
    return parse_setting(row.value) if row is not None else None


def _require_on(org: str) -> None:
    if not org_events.bots_enabled(org):
        raise HTTPException(status_code=403, detail=BOTS_OFF)


def canonical_id(project_id: str) -> str | None:
    """The canonical form of *project_id*, or ``None`` when it is no UUID. Pure.

    Python's ``uuid.UUID`` takes forms that Postgres refuses, such as
    ``urn:uuid:...``, a sign, an underscore or a hyphen in any place. So the
    statement gets only ``str(uuid.UUID(...))``, and such an id gives 404 and
    not 500."""
    try:
        return str(uuid.UUID(project_id))
    except ValueError:
        return None


async def _open_project(db: Any, user: UserContext, project_id: str, *,
                        lock_share: bool) -> Any:
    """The project that the caller can open, or 404. Never 403 (R5).

    Only the PUT passes *lock_share*: it writes the setting in the same
    transaction. The GET writes nothing, so it takes no ``FOR SHARE``."""
    from gateway.routes.projects.core import load_visible_project, resolve_visibility

    canonical = canonical_id(project_id)
    if canonical is None:
        raise HTTPException(status_code=404, detail=PROJECT_NOT_FOUND)
    vis = await resolve_visibility(db, user)
    return await load_visible_project(db, vis, canonical, lock_share=lock_share)


async def _visible_id(db: Any, user: UserContext, project_id: str | None) -> str | None:
    if project_id is None:
        return None
    try:
        return str((await _open_project(db, user, project_id, lock_share=False)).id)
    except HTTPException:
        return None


@router.get("/org/handover", response_model=HandoverOut,
            dependencies=[require_permission(MANAGE_PERMISSION)])
async def get_org_handover(user: UserContext = Depends(get_current_user)) -> HandoverOut:
    """The hand-over setting of the caller's org."""
    org = _org(user)
    _require_on(org)
    async with _tenant_session() as db:
        stored = await load_setting(db)
        shown = await _visible_id(db, user, stored["project_id"] if stored else None)
    return HandoverOut(project_id=shown,
                       reply_text=stored["reply_text"] if stored else None,
                       configured=stored is not None)


@router.put("/org/handover", response_model=HandoverOut,
            dependencies=[require_permission(MANAGE_PERMISSION)])
async def put_org_handover(
    payload: HandoverIn, user: UserContext = Depends(get_current_user),
) -> HandoverOut:
    """Point the hand-overs of the org at one project."""
    from gateway.github_issues import intake_refusal

    org = _org(user)
    _require_on(org)
    refusal = reply_refusal(payload.reply_text)
    if refusal is not None:
        raise HTTPException(status_code=422, detail=refusal)
    reply = payload.reply_text.strip() if payload.reply_text is not None else None
    async with _tenant_session() as db:
        project = await _open_project(db, user, payload.project_id.strip(),
                                        lock_share=True)
        word = intake_refusal(project)
        if word is not None:
            raise HTTPException(status_code=422, detail={
                "code": f"project_{word}", "message": _REFUSAL_WORDS[word]})
        project_id = str(project.id)
        value = {"project_id": project_id}
        if reply is not None:
            value["reply_text"] = reply
        await db.execute(text(_UPSERT_SQL), {
            "key": SETTING_KEY, "value": json.dumps(value),
            "by": (user.email or "").strip().lower()})
    from gateway.routes.integrations import audit_integration

    audit_integration(user, org, "whatsapp", action="whatsapp.handover.set",
                      project_id=project_id, custom_reply=reply is not None)
    _log.info("whatsapp.handover.set", project_id=project_id,
              custom_reply=reply is not None)
    return HandoverOut(project_id=project_id, reply_text=reply, configured=True)
