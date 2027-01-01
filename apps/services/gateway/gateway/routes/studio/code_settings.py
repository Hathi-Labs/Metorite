"""The admin routes of the Studio code right (WS-STU J7a).

Spec: ``project-docs/specs/ai_studio_rows/J7.md`` (section J7a). The store
and the one gate are ``gateway/studio/code_right.py``.

    GET  /studio/settings/code          the list and the switch
    PUT  /studio/settings/code          the list: {"writers": [...]}
    POST /studio/settings/code/pause    the switch on
    POST /studio/settings/code/resume   the switch off
    GET  /studio/settings/code/mine     the gate for the caller (G16a)

The routes register on the one Studio router of ``routes/studio/actions.py``,
so the gate of J1 (``feature:studio``) runs first. Then each handler checks
in this order:

1. ``flags.studio_allowed`` for the org of the session, else 404. No session
   opens, and no body is read.
2. :data:`CODE_ADMIN_RIGHT`, read once in :func:`_admin_gate` (never as a
   dependency, so the router keeps one gate), else 403. It is the right of
   ``routes/crm/access.py`` ``ADMIN_PERMISSION``. D180.5 forbids a new
   permission.
3. ``PUT`` only: the ``If-Match`` header, when the client sends one. The
   token is the ``updated_at`` that ``GET`` answers, and
   ``routes/projects/core.parse_precondition`` reads it (400 for a bad
   token). Then the body, read with a cap (413), then its shape (422). Each
   subject goes through ``validate_grant_subject``, the one D12 grammar.
   ``org`` is 422. The store folds the subjects and removes twins.
4. One ``tenant_session()``. The store locks the row and writes. A token that
   is not the stored time is 412 ``precondition_failed`` with the current
   setting, and nothing is written. With no header, ``PUT`` writes as before
   (D-PM-20: the header is advisory until a client sends it).

``GET /settings/code/mine`` (G16a, task 4787) is not an admin route. Each
holder of ``feature:studio`` asks it for themself, and it answers the one gate
(:func:`get_my_code_right`). It writes nothing.

Each write answers the stored ``updated_by`` and ``updated_at``, so a client
can send that time as the next ``If-Match``.

Task 5540 (D258), dark behind ``STUDIO_CODE_OPEN_ORGS``
(``flags.code_open_allowed``). For a listed org, each answer also holds
``restricted``: False while each holder of ``feature:studio`` writes code,
True while only the list writes code. ``PUT`` then takes an optional
``restricted`` (true or false) beside ``writers``. A ``PUT`` without it keeps
the current value and stores it, so a remove of the last name never opens
the org. For an org off the list, the answer has no such key, and a body
with it is 422 at any value, as each other unknown key is today.

The list and the switch are two writes, so a pause never races an edit of
the list. A write that changes the value writes ONE ``acb_audit`` line after
the commit, with the admin, the old value and the new value. A write with no
change writes nothing and no line. The org and the admin come from the
session, never from the body (R5, R11). An agent, a dispatched run and a
sandbox get 404 on each write (J7-CHAT, task 5031). The dark chat tool
``studio_code_writers`` calls the four admin routes as the admin, and it sends a
write only after the admin presses its card.
"""

from __future__ import annotations

import json
from typing import Any

from acb_audit import AuditEvent, record
from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends, Header, HTTPException, Request
from gateway.db import tenant_session as _tenant_session
from gateway.routes.projects.core import parse_precondition, validate_grant_subject
from gateway.routes.studio import flags
from gateway.routes.studio.actions import NOT_FOUND, router
from gateway.routes.studio.packages import FORBIDDEN, _acting_agent, _studio_held
from gateway.studio import code_right
from pydantic import BaseModel, ConfigDict, Field, ValidationError

_log = get_logger("gateway.routes.studio.code_settings")

#: The right of an org admin over access (``routes/crm/access.py``
#: ``ADMIN_PERMISSION``). The one read is :func:`_admin_gate`.
CODE_ADMIN_RIGHT = "admin:access:manage"

#: The body of a ``PUT`` is small: at most 200 subjects.
MAX_BODY_BYTES = 64 * 1024
MAX_SUBJECT_CHARS = 320

NO_ADMIN_RIGHT = ("Only a holder of admin:access:manage changes who writes code. "
                  "Ask an admin of your organization.")
BAD_BODY = "bad_body"
BAD_BODY_TEXT = ('Send {"writers": [...]}, a list of group:<slug> and email '
                 "addresses. Send an empty list to turn code off for each member.")
BAD_SUBJECT = "bad_subject"
BODY_TOO_LARGE = "body_too_large"
BODY_TOO_LARGE_TEXT = "The body is too large. Send at most 200 writers."
SETTING_UNREADABLE = "setting_unreadable"
SETTING_UNREADABLE_TEXT = ("The code setting of your organization cannot be read now. "
                           "Try again in a few seconds.")
#: The 412 of a stale ``If-Match``. The name is the repo's idiom
#: (``routes/projects/core.require_precondition``).
PRECONDITION_FAILED = "precondition_failed"
PRECONDITION_FAILED_TEXT = ("Another admin changed the list since you loaded it. "
                            "Load it again, then make your change.")


class _WritersBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    writers: list[str] = Field(max_length=code_right.MAX_WRITERS)
    #: Task 5540 (D258). Only for an org on ``STUDIO_CODE_OPEN_ORGS``.
    restricted: bool | None = None


def _refused(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _admin_gate(user: UserContext) -> None:
    """404 for an org outside ``STUDIO_ORGS``, then 403 without the right.
    The switch comes first, so an org off the list learns nothing from a
    403."""
    if not flags.studio_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    if not user.has_permission(CODE_ADMIN_RIGHT):
        raise _refused(403, FORBIDDEN, NO_ADMIN_RIGHT)


def _write_gate(user: UserContext) -> None:
    """:func:`_admin_gate` for a write. An agent, a dispatched run and a sandbox
    get the 404 of a closed org (J7-CHAT), because only a person gives the right."""
    if _acting_agent(user):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    _admin_gate(user)


def _answer(setting: code_right.CodeSetting, *, changed: bool | None = None,
            org: str | None = None) -> dict[str, Any]:
    """The body of an answer. *org* is the org of the session (R5). For an org
    on ``STUDIO_CODE_OPEN_ORGS`` it adds ``restricted`` (task 5540, D258)."""
    out: dict[str, Any] = {
        "writers": list(setting.writers),
        "paused": setting.paused,
        "paused_at": setting.paused_at,
        "paused_by": setting.paused_by,
        "updated_by": setting.updated_by,
        "updated_at": setting.updated_at,
    }
    if org and flags.code_open_allowed(org):
        out["restricted"] = setting.is_restricted
    if changed is not None:
        out["changed"] = changed
    return out


def _org(user: UserContext) -> str | None:
    """The org of the session, as text, or None."""
    org = getattr(user, "organization_id", None)
    return str(org) if org else None


async def _read_body(request: Request) -> bytes:
    """The bytes of the body. The read stops past :data:`MAX_BODY_BYTES`
    (413). No session is open during the read."""
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            raise _refused(413, BODY_TOO_LARGE, BODY_TOO_LARGE_TEXT)
        chunks.append(chunk)
    return b"".join(chunks)


def _writers(raw: bytes, *, open_org: bool = False) -> tuple[list[str], bool | None]:
    """The subjects of the body, each through the one D12 grammar, and the
    ``restricted`` of the body (task 5540, D258). A body of another shape, an
    empty subject, a bad email and ``org`` are 422. With *open_org* False
    (the org is off ``STUDIO_CODE_OPEN_ORGS``), a body that sends
    ``restricted`` is 422, as before the flag. With it True, only true or
    false is taken, and a null is 422."""
    try:
        body = _WritersBody.model_validate(json.loads(raw))
    except (ValueError, RecursionError, ValidationError):
        raise _refused(422, BAD_BODY, BAD_BODY_TEXT) from None
    # The key counts whatever its value, so a null is 422 too.
    if "restricted" in body.model_fields_set and (not open_org or body.restricted is None):
        raise _refused(422, BAD_BODY, BAD_BODY_TEXT)
    out: list[str] = []
    for subject in body.writers:
        if len(subject) > MAX_SUBJECT_CHARS:
            raise _refused(422, BAD_SUBJECT, "A writer is at most 320 characters.")
        try:
            folded = validate_grant_subject(subject)
        except HTTPException as exc:
            raise _refused(422, BAD_SUBJECT, str(exc.detail)) from None
        if folded == "org":
            raise _refused(422, BAD_SUBJECT, "The code right names a group:<slug> or "
                                             "an email address, never org.")
        out.append(folded)
    return out, body.restricted


def _audit(user: UserContext, action: str, old: code_right.CodeSetting,
           new: code_right.CodeSetting) -> None:
    """One audit line for one write that changed the value. It runs after
    the commit, so a write that rolled back writes no line."""
    who = str(user.email or "").strip().lower()
    record(AuditEvent(
        actor=f"user:{who}",
        action=action,
        target=f"org_settings:{code_right.SETTING_KEY}",
        payload={"by": who, "old": old.doc(), "new": new.doc()},
        organization_id=str(user.organization_id),
    ))


async def _store_write(user: UserContext, action: str, write: Any) -> dict[str, Any]:
    """Run one store write in one session, then audit it after the commit."""
    try:
        async with _tenant_session() as db:
            old, new = await write(db)
    except code_right.CodeSettingError as exc:
        raise _refused(422, BAD_SUBJECT, str(exc)) from None
    except code_right.CodeSettingCorrupt as exc:
        _log.warning("studio.code_settings.corrupt", reason=str(exc))
        raise _refused(503, SETTING_UNREADABLE, SETTING_UNREADABLE_TEXT) from None
    except code_right.CodeSettingStale as exc:
        raise HTTPException(status_code=412, detail={
            "code": PRECONDITION_FAILED, "error": PRECONDITION_FAILED,
            "message": PRECONDITION_FAILED_TEXT,
            "current": _answer(exc.current, org=_org(user)),
        }) from None
    changed = new.doc() != old.doc()
    if changed:
        _audit(user, action, old, new)
    return _answer(new, changed=changed, org=_org(user))


@router.get("/settings/code")
async def get_code_setting(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The list and the switch of the bound org. A fault is 503, never the
    empty default, so a client never writes a whole list from a failed read."""
    _admin_gate(user)
    try:
        async with _tenant_session() as db:
            setting = await code_right.read_setting(db)
    except Exception as exc:
        _log.warning("studio.code_settings.read_failed", error=type(exc).__name__)
        raise _refused(503, SETTING_UNREADABLE, SETTING_UNREADABLE_TEXT) from None
    return _answer(setting, org=_org(user))


@router.get("/settings/code/mine")
async def get_my_code_right(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The answer of the one gate for the caller (WS-STU G16a, task 4787):
    ``{"writable": bool, "code": None | "code_off" | "code_paused"}``.

    The chat asks it before it gives the member the file tools of Mira. Any
    holder of ``feature:studio`` may ask it for themself, and it needs no
    admin right. It writes nothing. An org outside ``STUDIO_ORGS`` gets 404.
    The route asks ``members_holding_studio`` BEFORE it opens its session (the
    J7a rule), then passes that answer to ``code_right.code_refusal``. The
    gate never raises, and a fault answers ``code_off``. The member and the
    org come from the session, never from the request (R5)."""
    if not flags.studio_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    held = await _studio_held(user)
    async with _tenant_session() as db:
        code = await code_right.code_refusal(db, user.email, studio_held=held)
    return {"writable": code is None, "code": code}


@router.put("/settings/code")
async def put_code_writers(request: Request,
                           user: UserContext = Depends(get_current_user),
                           if_match: str | None = Header(None, alias="If-Match"),
                           ) -> dict[str, Any]:
    """Replace the list. The switch stays as it is. An ``If-Match`` that is
    not the stored ``updated_at`` is 412, and nothing is written."""
    _write_gate(user)
    # A direct call (a test) gets the Header sentinel, so only a str counts.
    expected = parse_precondition(if_match) if isinstance(if_match, str) else None
    open_org = flags.code_open_allowed(_org(user))
    writers, restricted = _writers(await _read_body(request), open_org=open_org)
    return await _store_write(user, "studio.code_right.writers", lambda db: (
        code_right.save_writers(db, writers=writers, by=str(user.email or ""),
                                if_match=expected, restricted=restricted,
                                open_org=open_org)))


@router.post("/settings/code/pause")
async def post_code_pause(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Turn the switch on: each code path of the org stops. The list stays."""
    _write_gate(user)
    return await _store_write(user, "studio.code_right.pause", lambda db: (
        code_right.pause_code(db, by=str(user.email or ""))))


@router.post("/settings/code/resume")
async def post_code_resume(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Turn the switch off. The list stays."""
    _write_gate(user)
    return await _store_write(user, "studio.code_right.resume", lambda db: (
        code_right.resume_code(db, by=str(user.email or ""))))
