"""CRM · the draft and the old versions of a live form (CRM-FORMS WF-3c, task 6092).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-3c build notes".
Epic 4933. Migration 713: ``crm_forms.pending`` and ``crm_form_versions``.

    PUT    /crm/forms/{form_id}/pending     {version, <keys of a form>}  -> Form
    DELETE /crm/forms/{form_id}/pending?version=                         -> Form
    POST   /crm/forms/{form_id}/update      {version}                    -> Form
    GET    /crm/forms/{form_id}/versions    {items:[{number, by, at, live, changed}]}
    POST   /crm/forms/{form_id}/versions/{number}/restore  {version}
                                            -> Form and ``missing_pictures``

A person edits a live form in safety. The changes wait in ``pending``, and no
visitor sees them. Update makes them live. "Go back" puts an old version in
``pending``, and Update makes that live.

**The gates, in order.** The CRM router (the kill switch, ``feature:crm``, the
access rule). ``flags.require_crm_forms`` and ``flags.require_form_draft``: 404
off either list, before the body is read. ``admin:access:manage`` for each
write, else 403 ``not_crm_admin``, as the PATCH of a live form needs it. A
Mirror org is 409. Each write names the ``version`` that the person saw, and a
stale one is 409 ``version_conflict``. Each write bumps ``version``, so a second
editor always gets that 409.

**The states.** Only a live or a paused form keeps a draft. A draft form is 409
``form_not_live``, because its own save reaches no visitor. A closed form is 409
``form_closed``.

**Safe by shape.** The public door reads the live columns by name
(``public_form._FORM_COLUMNS``), and ``pending`` is not one of them. This module
writes no live column: :func:`update_form` calls ``forms.save_change``, the one
write of a change. So an Update runs the checks of a publish, the rule of a move
and the rule of a mailbox, as a PATCH of a live form does.

**What ``pending`` holds.** The keys whose value differs from the live form, in
the shape of a ``Form`` answer. A PUT replaces all of it. It runs the checks of
a save, so a value that no save takes is never stored. It does not run the
checks of a publish: those run at the Update.

**A version** (:func:`content_of`). Each key of a form. It holds no token, no
door, no approval of a mail and no visitor value. An Update keeps the version
that it made. The first Update also keeps the one that was live before it, and
so does an Update after a PATCH. The newest :data:`VERSIONS_MAX` stay. A version
keeps no picture, so a restore names each one that is gone
(``missing_pictures``), and an Update of such a page is 422 ``unknown_picture``.

**Tenancy (R5).** The org is the bound session, and the member is
``user.email``. No body key names either. A form of another org is 404 (RLS),
and its versions too.

Fences: ``tests/unit/test_crm_form_versions_r8.py`` (R8) and
``tests/unit/test_crm_form_draft_tools.py`` (the chat).
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Annotated, Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from gateway.routes.crm import change_log, flags, form_landing, form_pictures
from gateway.routes.crm.core import _tenant_session, current_tenant, router
from gateway.routes.crm.form_mail import stored_block
from gateway.routes.crm.forms import (
    _COLUMNS,
    _GATE,
    FORM_KEYS,
    HISTORY_AREA,
    FormIn,
    _bad_body,
    _form_id,
    _form_in_of,
    _iso,
    _json,
    _load,
    _member,
    _out,
    _read_json,
    _refuse_mirror,
    _refused,
    _require_admin,
    check_form,
    check_mail,
    landing_value,
    pending_of,
    refuse_stale,
    refuse_unknown_keys,
    save_change,
    version_of,
)
from pydantic import ValidationError
from sqlalchemy import text

_log = get_logger("gateway.crm.forms")

#: The most versions of one form.
VERSIONS_MAX = 50

NOTHING_PENDING_TEXT = "This form has no changes to publish."
NO_VERSION_TEXT = "This version of the form is gone."

_DRAFT_GATE = [*_GATE, Depends(flags.require_form_draft)]

#: The number of a version, inside the INTEGER of the column.
Number = Annotated[int, Path(ge=1, le=2_000_000_000)]


# ── The SQL ─────────────────────────────────────────────────────────────────

_SAVE_PENDING_SQL = (
    "UPDATE crm_forms SET pending = CAST(:pending AS jsonb), version = version + 1, "
    f"updated_at = now() WHERE id = CAST(:id AS uuid) RETURNING {_COLUMNS}"
)
#: After ``save_change``, which bumped the version already.
_CLEAR_PENDING_SQL = "UPDATE crm_forms SET pending = NULL WHERE id = CAST(:id AS uuid)"

_VERSIONS_SQL = (
    "SELECT number, content, actor_email, created_at FROM crm_form_versions "
    "WHERE organization_id = CAST(:org AS uuid) AND form_id = CAST(:id AS uuid) "
    "ORDER BY number DESC LIMIT :limit"
)
_VERSION_SQL = (
    "SELECT content FROM crm_form_versions WHERE organization_id = CAST(:org AS uuid) "
    "AND form_id = CAST(:id AS uuid) AND number = :number"
)
#: The org comes from the DEFAULT of the column, the bound tenant.
_KEEP_SQL = (
    "INSERT INTO crm_form_versions (form_id, number, content, actor_email) "
    "VALUES (CAST(:id AS uuid), :number, CAST(:content AS jsonb), :by)"
)
_TRIM_SQL = (
    "DELETE FROM crm_form_versions WHERE organization_id = CAST(:org AS uuid) "
    "AND form_id = CAST(:id AS uuid) AND number <= :oldest"
)


# ── The values ──────────────────────────────────────────────────────────────


def content_of(row: Any) -> dict[str, Any]:
    """Each key of a stored form, as JSON gives it back: the content of a version.
    The page of a landing form is the stored one, also while its flag is off."""
    values = {**_form_in_of(row), "landing": _json(getattr(row, "landing", None))}
    return json.loads(json.dumps({key: values[key] for key in FORM_KEYS}))


async def pending_values(db: Any, user: UserContext, row: Any, sent: dict[str, Any],
                         old: dict[str, Any] | None) -> dict[str, Any]:
    """The keys of *sent* that differ from the live form *row*, after each check
    of a save. *old* is the stored draft: a mail block that it holds already was
    checked for the member who put it there."""
    given, later = dict(sent), []
    if "landing" in given:
        given["landing"], later = form_landing.set_aside(given["landing"], row.landing)
    try:
        body = FormIn.model_validate({**_form_in_of(row), **given})
    except ValidationError as exc:
        raise _bad_body(exc) from None
    values = await check_form(db, body, _member(user))
    values["landing"] = await landing_value(db, body, row, sent="landing" in given, later=later)
    mail = body.confirmation_mail.model_dump() if body.confirmation_mail else None
    if "confirmation_mail" in given and mail != (old or {}).get("confirmation_mail"):
        await check_mail(db, user, body.confirmation_mail, stored_block(row.confirmation_mail))
    values["confirmation_mail"] = mail
    live = content_of(row)
    # The row that a save would store, so each value has the shape of an answer.
    new = content_of(SimpleNamespace(**{**row._mapping, **values}))
    return {key: new[key] for key in FORM_KEYS if key in sent and new[key] != live[key]}


def restored(content: dict[str, Any], live: dict[str, Any]) -> dict[str, Any]:
    """The draft that brings the version *content* back over the live form. A key
    that the version does not know stays as it is."""
    out = {key: content[key] for key in FORM_KEYS if key in content and content[key] != live[key]}
    if "landing" in out:
        if not flags.form_landing_allowed(current_tenant()):
            del out["landing"]
        else:
            # A part of a later release that the live page does not hold is left out.
            out["landing"] = form_landing.landing_of(out["landing"])
    return out


def _refuse_not_in_use(row: Any) -> None:
    if row.status == "draft":
        raise _refused("form_not_live", "This form is not live.", status=409)
    if row.status == "closed":
        raise _refused("form_closed", "This form is closed.", status=409)


async def _object(request: Request, *only: str) -> dict[str, Any]:
    """The body as an object. With *only*, it holds no other key."""
    raw = await _read_json(request)
    if not isinstance(raw, dict):
        raise RequestValidationError([{"type": "dict_type", "loc": ("body",),
                                       "msg": "The body is an object."}])
    extra = sorted(set(raw) - set(only)) if only else []
    if extra:
        raise RequestValidationError([{"type": "extra_forbidden", "loc": ("body", k),
                                       "msg": "This key is not a key of the body."} for k in extra])
    return raw


async def _put(db: Any, user: UserContext, via: str, row: Any, old: dict[str, Any] | None,
               new: dict[str, Any], summary: str) -> Any:
    """Store *new* as the draft of the form *row*, with one Change history row. A
    draft that does not change writes nothing. Returns the row after it."""
    if new == (old or {}):
        return row
    fid = str(row.id)
    saved = (await db.execute(text(_SAVE_PENDING_SQL), {
        "id": fid, "pending": json.dumps(new) if new else None})).first()
    before, after = change_log.bounded({"pending": old}, {"pending": new or None})
    await change_log.log_change(db, user, change_log.Change(
        area=HISTORY_AREA, action=change_log.CHANGE, summary=summary, ladder=change_log.COMPANY,
        entity_id=fid, before=before, after=after, reversible=False), via=via)
    return saved


# ── The versions ────────────────────────────────────────────────────────────


async def _versions(db: Any, form_id: str, limit: int = VERSIONS_MAX) -> list[Any]:
    return list((await db.execute(text(_VERSIONS_SQL), {
        "org": str(current_tenant()), "id": form_id, "limit": limit})).fetchall())


async def keep_version(db: Any, form_id: str, content: dict[str, Any], by: str | None) -> None:
    """Keep *content* as the newest version, unless it is that already. The
    caller holds the row lock of the form, so two writes never take one number."""
    newest = next(iter(await _versions(db, form_id, 1)), None)
    if newest is not None and _json(newest.content) == content:
        return
    number = int(newest.number) + 1 if newest is not None else 1
    await db.execute(text(_KEEP_SQL), {"id": form_id, "number": number, "by": by,
                                       "content": json.dumps(content)})
    if number > VERSIONS_MAX:
        await db.execute(text(_TRIM_SQL), {"org": str(current_tenant()), "id": form_id,
                                           "oldest": number - VERSIONS_MAX})


# ── The routes ──────────────────────────────────────────────────────────────


@router.put("/forms/{form_id}/pending", dependencies=_DRAFT_GATE)
async def save_pending(form_id: str, request: Request,
                       user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Keep changes of a live form that no visitor sees yet. The body holds
    ``version`` and each key that changes, and it replaces the draft of before. A
    key with the live value leaves the draft. A CRM admin only."""
    _require_admin(user)
    fid = _form_id(form_id)
    via = await change_log.via_of(request)
    raw = await _object(request)
    version = version_of(raw)
    sent = {k: v for k, v in raw.items() if k != "version"}
    refuse_unknown_keys(sent, "body")
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        row = await _load(db, fid, lock=True)
        _refuse_not_in_use(row)
        refuse_stale(row, version)
        old = await pending_of(db, fid)
        new = await pending_values(db, user, row, sent, old)
        saved = await _put(db, user, via, row, old, new,
                           f"Saved changes of the form {change_log.quoted(row.name)} that are "
                           f"not published: {', '.join(new) or 'none'}")
        return await _out(db, saved)


@router.delete("/forms/{form_id}/pending", dependencies=_DRAFT_GATE)
async def drop_pending(form_id: str, request: Request, version: int = Query(ge=1),
                       user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Discard the changes of a form that nobody published, in any state. The live
    page does not change. A CRM admin only."""
    _require_admin(user)
    fid = _form_id(form_id)
    via = await change_log.via_of(request)
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        row = await _load(db, fid, lock=True)
        refuse_stale(row, version)
        saved = await _put(db, user, via, row, await pending_of(db, fid), {},
                           f"Discarded the changes of the form {change_log.quoted(row.name)}")
        return await _out(db, saved)


@router.post("/forms/{form_id}/update", dependencies=_DRAFT_GATE)
async def update_form(form_id: str, request: Request,
                      user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Make the saved changes of a live form live, and keep the version that they
    make. The body holds ``version``. One transaction, through
    ``forms.save_change``. A CRM admin only."""
    _require_admin(user)
    member, fid = _member(user), _form_id(form_id)
    via = await change_log.via_of(request)
    version = version_of(await _object(request, "version"))
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        row = await _load(db, fid, lock=True)
        _refuse_not_in_use(row)
        refuse_stale(row, version)
        pending = await pending_of(db, fid)
        if pending is None:
            raise _refused("nothing_pending", NOTHING_PENDING_TEXT, status=409)
        updated = await save_change(db, user, via, row, pending)
        await db.execute(text(_CLEAR_PENDING_SQL), {"id": fid})
        await keep_version(db, fid, content_of(row), None)
        await keep_version(db, fid, content_of(updated), member)
        out = await _out(db, updated)
    _log.info("crm.forms.updated", form_id=fid, keys=sorted(pending))
    return out


@router.get("/forms/{form_id}/versions", dependencies=_DRAFT_GATE)
async def list_versions(form_id: str,
                        user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The versions of a form, the newest first. ``by`` is the member who pressed
    Update, or null for a version that was live before one. ``live`` says that the
    form has these values now. ``changed`` names the keys that differ from the
    version before, or null for the oldest one. It gives no values. A member with
    CRM access reads it."""
    fid = _form_id(form_id)
    async with _tenant_session() as db:
        live = content_of(await _load(db, fid))
        rows = await _versions(db, fid)
    contents = [_json(r.content) for r in rows]
    items = []
    for at, row in enumerate(rows):
        older = contents[at + 1] if at + 1 < len(rows) else None
        items.append({
            "number": int(row.number), "by": row.actor_email, "at": _iso(row.created_at),
            "live": contents[at] == live,
            "changed": None if older is None else [
                k for k in FORM_KEYS if contents[at].get(k) != older.get(k)],
        })
    return {"items": items}


@router.post("/forms/{form_id}/versions/{number}/restore", dependencies=_DRAFT_GATE)
async def restore_version(form_id: str, number: Number, request: Request,
                          user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Put an old version in the draft of a live form. It replaces the draft of
    before, and it never changes the live page: Update does. The body holds
    ``version``, the one of the form. The answer is the form, with
    ``missing_pictures``, the ids of the pictures of that version that are gone. A
    CRM admin only."""
    _require_admin(user)
    _member(user)
    fid = _form_id(form_id)
    via = await change_log.via_of(request)
    version = version_of(await _object(request, "version"))
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        row = await _load(db, fid, lock=True)
        _refuse_not_in_use(row)
        refuse_stale(row, version)
        found = (await db.execute(text(_VERSION_SQL), {
            "org": str(current_tenant()), "id": fid, "number": number})).first()
        if found is None:
            raise _refused("version_gone", NO_VERSION_TEXT, status=409)
        new = restored(_json(found.content), content_of(row))
        gone = await form_pictures.missing(db, form_landing.picture_ids(new.get("landing")))
        saved = await _put(db, user, via, row, await pending_of(db, fid), new,
                           f"Put version {number} of the form {change_log.quoted(row.name)} "
                           "in its changes that are not published")
        return {**await _out(db, saved), "missing_pictures": gone}


__all__ = [
    "VERSIONS_MAX",
    "content_of",
    "drop_pending",
    "keep_version",
    "list_versions",
    "pending_values",
    "restore_version",
    "restored",
    "save_pending",
    "update_form",
]
