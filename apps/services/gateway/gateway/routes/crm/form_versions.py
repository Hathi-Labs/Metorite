"""CRM · the draft and the old versions of a live form (CRM-FORMS WF-3c, task 6092).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-3c build notes".
Epic 4933. Migration 715: ``crm_forms.pending`` and ``crm_form_versions``.

    PUT    /crm/forms/{form_id}/pending     {version, <keys of a form>, rebase?}  -> Form
    DELETE /crm/forms/{form_id}/pending?version=                         -> Form
    POST   /crm/forms/{form_id}/update      {version}                    -> Form
    GET    /crm/forms/{form_id}/versions/{number}  one version with its values
    GET    /crm/forms/{form_id}/versions    {items:[{number, by, at, live, changed}]}
    POST   /crm/forms/{form_id}/versions/{number}/restore  {version}
                                  -> Form, ``missing_pictures`` and ``left_out``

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
checks of a publish: those run at the Update. ``pending_base`` holds the live
value of each key when it went in. When a live value changed since, such as by a
PATCH while the flag was off, the Update is 409 ``live_changed``, so it never takes
that change back. While the flag is on, the PATCH itself is 409 ``draft_pending``.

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
from collections.abc import Iterable
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Annotated, Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from fastapi import Depends, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from gateway.routes.crm import change_log, flags, form_design, form_landing, form_pictures
from gateway.routes.crm.core import _tenant_session, current_tenant, router
from gateway.routes.crm.form_mail import stored_block
from gateway.routes.crm.forms import (
    _COLUMNS,
    _GATE,
    FORM_KEYS,
    HISTORY_AREA,
    Draft,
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
    check_kit,
    check_mail,
    check_picture,
    draft_of,
    landing_value,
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
LIVE_CHANGED_TEXT = ("Someone changed the live form after these changes began. Discard the changes, "
                     "and make them again.")
NO_VERSION_TEXT = "This version of the form is gone."

_DRAFT_GATE = [*_GATE, Depends(flags.require_form_draft)]

#: A base that the draft does not hold. It is equal to no value.
_UNKNOWN = object()

#: The number of a version, inside the INTEGER of the column.
Number = Annotated[int, Path(ge=1, le=2_000_000_000)]


# ── The SQL ─────────────────────────────────────────────────────────────────

_SAVE_PENDING_SQL = (
    "UPDATE crm_forms SET pending = CAST(:pending AS jsonb), "
    "pending_base = CAST(:base AS jsonb), pending_by = :by, pending_at = now(), "
    "version = version + 1, "
    f"updated_at = now() WHERE id = CAST(:id AS uuid) RETURNING {_COLUMNS}"
)
#: After ``save_change``, which bumped the version already.
_CLEAR_PENDING_SQL = (
    "UPDATE crm_forms SET pending = NULL, pending_base = NULL, pending_by = NULL, "
    "pending_at = NULL WHERE id = CAST(:id AS uuid)"
)

#: No content leaves the database for the list. ``live`` says that the content is
#: the one of now.
_HEAD = ("number, changed, actor_email, created_at, "
         "content = CAST(:live AS jsonb) AS live")
_FORM_SQL = ("FROM crm_form_versions WHERE organization_id = CAST(:org AS uuid) "
             "AND form_id = CAST(:id AS uuid) ")
_VERSIONS_SQL = f"SELECT {_HEAD} {_FORM_SQL} ORDER BY number DESC LIMIT :limit"
_VERSION_SQL = f"SELECT {_HEAD}, content {_FORM_SQL} AND number = :number"
_NEWEST_SQL = f"SELECT number, content {_FORM_SQL} ORDER BY number DESC LIMIT 1"
#: The org comes from the DEFAULT of the column, the bound tenant.
_KEEP_SQL = (
    "INSERT INTO crm_form_versions (form_id, number, content, changed, actor_email) "
    "VALUES (CAST(:id AS uuid), :number, CAST(:content AS jsonb), CAST(:changed AS text[]), :by)"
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


def pictures_of(content: dict[str, Any]) -> list[str]:
    """The id of each picture of a version: of its page, and of its look (WF-3e)."""
    look = form_design.picture_id(form_design.design_of(content.get("design")))
    return form_landing.ids_of([*form_landing.picture_ids(content.get("landing")), look])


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
    check_kit(body, row)
    await check_picture(db, body, row)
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


def changed_since(row: Any, held: Draft) -> list[str]:
    """The keys of a draft whose live value changed after they went into it, so an
    Update would take that change back. The base goes through the same reader as
    the row, so a key that a later release adds to a question is no change."""
    live = content_of(row)
    raw = {k: v for k, v in held.base.items() if isinstance(v, dict | list)}
    base = content_of(SimpleNamespace(**{**row._mapping, **raw}))
    # A live value that is the one of the draft already is nothing to take back.
    return [k for k in FORM_KEYS if k in held.values and held.values[k] != live[k]
            and (base[k] if k in raw else held.base.get(k, _UNKNOWN)) != live[k]]


def restored(content: dict[str, Any], live: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The draft that brings the version *content* back over the live form, and the
    keys that it leaves out: a closing time that is past, because it would close the
    form, and the page while landing pages are off. A key that the version does not
    know stays as it is."""
    out = {key: content[key] for key in FORM_KEYS if key in content and content[key] != live[key]}
    left = []
    if out.get("closes_at") and datetime.fromisoformat(out["closes_at"]) <= datetime.now(UTC):
        left.append("closes_at")
    if "landing" in out:
        if flags.form_landing_allowed(current_tenant()):
            # A part of a later release that the live page does not hold is left out.
            out["landing"] = form_landing.landing_of(out["landing"])
        else:
            left.append("landing")
    return {key: value for key, value in out.items() if key not in left}, left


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


def _rebase_of(raw: dict[str, Any]) -> frozenset[str]:
    """The ``rebase`` of a PUT: keys of a form, or 422."""
    keys = raw.get("rebase", [])
    if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
        raise RequestValidationError([{"type": "list_type", "loc": ("body", "rebase"),
                                       "msg": "This is a list of keys of a form."}])
    refuse_unknown_keys(dict.fromkeys(keys), "body", "rebase")
    return frozenset(keys)


_PLACE = "Where answers go"
#: The name of each part of a form, for a person. ``partsOfKeys`` of the workbench
#: (``lib/forms/drafts.ts``) has the same words.
PART_WORDS: dict[str, str] = {
    "name": "Form name", "design": "Words and look", "landing": "Page", "fields": "Questions",
    **dict.fromkeys(("target", "lead_pipeline_id", "deal_pipeline_id", "deal_stage_id",
                     "routing"), _PLACE),
    "owner_rule": "Owner of new answers", "thank_you": "After the visitor sends it",
    "confirmation_mail": "Thank-you mail", "show_marketing_box": "Marketing opt-in box",
    "daily_cap": "Daily cap", "privacy_contact": "Privacy contact", "closes_at": "Last day",
    "allowed_origins": "Websites that may show the form", "source_tags": "Source tags",
    "campaign_id": "Campaign",
}


def parts_of(keys: Iterable[str]) -> list[str]:
    """The names of the parts that *keys* belong to, once each."""
    return list(dict.fromkeys(PART_WORDS.get(k) or k.replace("_", " ") for k in keys))


async def _put(db: Any, user: UserContext, via: str, row: Any, held: Draft,
               new: dict[str, Any], summary: str, *, fresh: bool = False,
               rebase: frozenset[str] = frozenset()) -> Any:
    """Store *new* as the draft of the form *row*, with one Change history row. A
    draft that does not change writes nothing. Returns the row after it. A key that
    waits already keeps its base, so a later save never hides a live change. *fresh*
    is a draft that replaces the one of before, with the live values of now. A key of
    *rebase* takes the live value of now too: the person saw it, and keeps their own."""
    live = content_of(row)
    kept = {} if fresh else held.base
    base = {key: kept[key] if key in kept and key in held.values and key not in rebase
            else live[key] for key in new}
    if new == held.values and base == held.base:
        return row
    fid = str(row.id)
    saved = (await db.execute(text(_SAVE_PENDING_SQL), {
        "id": fid, "pending": json.dumps(new) if new else None, "by": _member(user),
        "base": json.dumps(base) if new else None})).first()
    before, after = change_log.bounded({"pending": held.values or None}, {"pending": new or None})
    await change_log.log_change(db, user, change_log.Change(
        area=HISTORY_AREA, action=change_log.CHANGE, summary=summary, ladder=change_log.COMPANY,
        entity_id=fid, before=before, after=after, reversible=False), via=via)
    return saved


# ── The versions ────────────────────────────────────────────────────────────


async def keep_version(db: Any, form_id: str, content: dict[str, Any], by: str | None) -> None:
    """Keep *content* as the newest version, unless it is that already. The
    caller holds the row lock of the form, so two writes never take one number."""
    newest = (await db.execute(text(_NEWEST_SQL), {
        "org": str(current_tenant()), "id": form_id})).first()
    before = _json(newest.content) if newest is not None else None
    if before == content:
        return
    number = int(newest.number) + 1 if newest is not None else 1
    changed = None if before is None else [
        k for k in FORM_KEYS if content.get(k) != before.get(k)]
    await db.execute(text(_KEEP_SQL), {"id": form_id, "number": number, "by": by,
                                       "changed": changed, "content": json.dumps(content)})
    if number > VERSIONS_MAX:
        await db.execute(text(_TRIM_SQL), {"org": str(current_tenant()), "id": form_id,
                                           "oldest": number - VERSIONS_MAX})


async def _version(db: Any, form_id: str, number: int, live: dict[str, Any]) -> Any:
    """One version, or 409 ``version_gone``."""
    found = (await db.execute(text(_VERSION_SQL), {
        "org": str(current_tenant()), "id": form_id, "number": number,
        "live": json.dumps(live)})).first()
    if found is None:
        raise _refused("version_gone", NO_VERSION_TEXT, status=409)
    return found


def _version_out(row: Any) -> dict[str, Any]:
    return {"number": int(row.number), "by": row.actor_email, "at": _iso(row.created_at),
            "live": bool(row.live),
            "changed": list(row.changed) if row.changed is not None else None}


# ── The routes ──────────────────────────────────────────────────────────────


@router.put("/forms/{form_id}/pending", dependencies=_DRAFT_GATE)
async def save_pending(form_id: str, request: Request,
                       user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Keep changes of a live form that no visitor sees yet. The body holds
    ``version`` and each key that changes, and it replaces the draft of before. A
    key with the live value leaves the draft. ``rebase`` names the keys whose live
    change the person saw after a 409 ``live_changed``, and keeps their own value.
    A CRM admin only."""
    _require_admin(user)
    fid = _form_id(form_id)
    via = await change_log.via_of(request)
    raw = await _object(request)
    version = version_of(raw)
    sent = {k: v for k, v in raw.items() if k not in ("version", "rebase")}
    refuse_unknown_keys(sent, "body")
    rebase = _rebase_of(raw)
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        row = await _load(db, fid, lock=True)
        _refuse_not_in_use(row)
        refuse_stale(row, version)
        held = await draft_of(db, fid)
        new = await pending_values(db, user, row, sent, held.values)
        saved = await _put(db, user, via, row, held, new,
                           f"Saved changes of the form {change_log.quoted(row.name)} that are "
                           f"not published: {', '.join(parts_of(new)) or 'none'}", rebase=rebase)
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
        saved = await _put(db, user, via, row, await draft_of(db, fid), {},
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
        held = await draft_of(db, fid)
        if not held.values:
            raise _refused("nothing_pending", NOTHING_PENDING_TEXT, status=409)
        since = changed_since(row, held)
        if since:
            raise _refused("live_changed", LIVE_CHANGED_TEXT, status=409, keys=since)
        updated = await save_change(db, user, via, row, held.values)
        await db.execute(text(_CLEAR_PENDING_SQL), {"id": fid})
        await keep_version(db, fid, content_of(row), None)
        await keep_version(db, fid, content_of(updated), member)
        out = await _out(db, updated)
    _log.info("crm.forms.updated", form_id=fid, keys=sorted(held.values))
    return out


@router.get("/forms/{form_id}/versions", dependencies=_DRAFT_GATE)
async def list_versions(form_id: str,
                        user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """The versions of a form, the newest first. ``by`` is the member who pressed
    Update, or null for a version that was live before one. ``live`` says that the
    form has these values now. ``changed`` names the keys that differ from the
    version before, or null for the first one. It gives no values. A member with
    CRM access reads it."""
    fid = _form_id(form_id)
    async with _tenant_session() as db:
        live = content_of(await _load(db, fid))
        rows = (await db.execute(text(_VERSIONS_SQL), {
            "org": str(current_tenant()), "id": fid, "live": json.dumps(live),
            "limit": VERSIONS_MAX})).fetchall()
    return {"items": [_version_out(r) for r in rows]}


@router.get("/forms/{form_id}/versions/{number}", dependencies=_DRAFT_GATE)
async def get_version(form_id: str, number: Number,
                      user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """One version with its values: the row of the list, ``content`` with the keys
    of a form, and ``missing_pictures``. A member with CRM access reads it."""
    fid = _form_id(form_id)
    async with _tenant_session() as db:
        found = await _version(db, fid, number, content_of(await _load(db, fid)))
        content = _json(found.content)
        if not flags.form_landing_allowed(current_tenant()):
            content.pop("landing", None)
        gone = await form_pictures.missing(db, pictures_of(content))
    return {**_version_out(found), "content": content, "missing_pictures": gone}


@router.post("/forms/{form_id}/versions/{number}/restore", dependencies=_DRAFT_GATE)
async def restore_version(form_id: str, number: Number, request: Request,
                          user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Put an old version in the draft of a live form. It replaces the draft of
    before, and it never changes the live page: Update does. The body holds
    ``version``, the one of the form. The answer is the form, with
    ``missing_pictures``, the ids of the pictures of that version that are gone, and
    ``left_out``, the keys that do not come back. A CRM admin only."""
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
        live = content_of(row)
        found = await _version(db, fid, number, live)
        new, left = restored(_json(found.content), live)
        gone = await form_pictures.missing(db, pictures_of(new))
        saved = await _put(db, user, via, row, await draft_of(db, fid), new,
                           f"Put version {number} of the form {change_log.quoted(row.name)} "
                           "in its changes that are not published", fresh=True)
        return {**await _out(db, saved), "missing_pictures": gone, "left_out": left}


__all__ = [
    "VERSIONS_MAX",
    "changed_since",
    "content_of",
    "drop_pending",
    "get_version",
    "keep_version",
    "list_versions",
    "pending_values",
    "restore_version",
    "restored",
    "save_pending",
    "update_form",
]
