"""CRM · a new module from a web form (CRM-FORMS WF-2d, task 5897).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "Modules, the build
rows" and "WF-2d build notes". Epic 4933. No migration.

    POST /crm/forms/{form_id}/module   {version, name, stages?, fields, changes?}
        -> 201 {form, target}

A person who makes an event sign-up form has no place for its answers yet. This
route makes one: a module of the company with a field for each question, and
the form then sends its answers to it.

**The gates, in order.** The CRM router (the kill switch, ``feature:crm``, the
access rule). ``flags.require_crm_forms`` and ``flags.require_crm_modules``: 404
off either list, before the body is read. ``admin:access:manage``, else 403
``not_crm_admin``: it is the right that a new module needs. Then the body.

**The body.** ``version`` is the form that the person saw. ``name`` and
``stages`` are the ones of ``POST /crm/modules``. ``fields`` names one question
for each field of the module, as ``{question, label}``. The server gives the
type, from the question (``form_module_plan.field_type``). A question that is
not in ``fields`` gets no field, and its answer stays in "Answers".
``changes`` holds the edits of the form that are not saved, as a PATCH does.

**One transaction** (:func:`make_form_module`). The order is the lock order of a
post: the mode, the form row ``FOR UPDATE``, then the ``apps`` row and the org
lock of the Studio store. Each wait for a Studio lock stops at 1 second, so the
form row is never held for long, and a visitor who sends the form waits.

1. The version: a stale one is 409, and nothing was made yet. So is a live form
   with changes that wait for Update (``draft_pending``, WF-3c).
2. The rule of a move (``forms._check_move``): a closed form is 409.
3. The module, through ``own_modules.make_module``, the one path.
4. The form, through ``forms.save_change``, the one write of a change. So a
   live or paused form takes the checks of a publish, as each move does.

Each refusal and each fault leaves the session. So the transaction rolls back
whole: no module, no field, no changed form and no history row. ⚠️ Do not
catch one inside the session. ``packages_store.add_org_object`` runs in a
SAVEPOINT, and only the outer rollback takes the module away.

**What a question fills** (:func:`mapped_fields`). The field that the module
got for it. The question "Name" fills the name of the record. The first email,
the first phone and the name also fill the person (``MapsTo.also``), so the
record links to a contact, as WF-2c links each answer.

**Tenancy (R5).** The org is the bound session, and the member is
``user.email``. No body key names either. A form of another org is 404 (RLS).
This module runs no SQL.

Fences: ``tests/unit/test_crm_module_from_form.py`` and
``tests/unit/test_crm_module_from_form_r8.py`` (R8).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import form_module_plan, get_logger
from fastapi import Depends, HTTPException, Request
from gateway.routes.crm import change_log, flags, form_module, own_modules
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.core import _tenant_session, router
from gateway.routes.crm.forms import (
    _GATE,
    FIELDS_MAX,
    FormFieldIn,
    FormIn,
    _bad_body,
    _check_move,
    _form_id,
    _form_in_of,
    _load,
    _member,
    _out,
    _read_json,
    _refuse_mirror,
    _refused,
    refuse_pending,
    refuse_stale,
    refuse_unknown_keys,
    save_change,
)
from pydantic import BaseModel, ConfigDict, Field, ValidationError

_log = get_logger("gateway.crm.forms")

ADMIN_TEXT = "Only a CRM admin can make a module. Ask a CRM admin."
NO_QUESTIONS_TEXT = "This form has no question yet. Add one, then make the module."
QUESTION_GONE_TEXT = "The form has no such question any more. Load it again."
QUESTION_TWICE_TEXT = "One question can have one field only."


class ModuleQuestionIn(BaseModel):
    """One field of the module: the question that fills it, and its name."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(max_length=64)
    label: str


class FormModuleIn(BaseModel):
    """The body of ``POST /crm/forms/{form_id}/module``."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(strict=True, ge=1)
    name: str
    stages: list[str] | None = None
    fields: list[ModuleQuestionIn] = Field(max_length=FIELDS_MAX)
    changes: dict[str, Any] = Field(default_factory=dict)


def _require_module_admin(user: UserContext) -> None:
    if not user.has_permission(ADMIN_PERMISSION):
        raise HTTPException(status_code=403, detail={
            "code": "not_crm_admin", "message": ADMIN_TEXT})


def module_in(body: FormModuleIn, questions: Sequence[FormFieldIn]) -> own_modules.ModuleIn:
    """The body of a new module, with the type of each question. 422 for a
    form with no question, and for a field of a question that is not there."""
    if not questions:
        raise _refused("form_no_questions", NO_QUESTIONS_TEXT)
    kinds = {q.key: q.type for q in questions}
    seen: set[str] = set()
    for pick in body.fields:
        if pick.question not in kinds:
            raise _refused("question_unknown", QUESTION_GONE_TEXT, field=pick.label[:80])
        if pick.question in seen:
            raise _refused("question_twice", QUESTION_TWICE_TEXT, field=pick.label[:80])
        seen.add(pick.question)
    return own_modules.ModuleIn(
        name=body.name, stages=body.stages,
        fields=[own_modules.ModuleFieldIn(
            label=pick.label, type=form_module_plan.field_type(kinds[pick.question]))
            for pick in body.fields])


def mapped_fields(questions: Sequence[FormFieldIn], keys: Mapping[str, str],
                  module: str) -> list[dict[str, Any]]:
    """The questions, each with its place in *module*. *keys* holds the key of
    the module field by the key of its question."""
    plain = [q.model_dump() for q in questions]
    name, people = form_module_plan.name_question(plain), form_module_plan.person_columns(plain)
    for q in plain:
        key = "name" if q["key"] == name and name not in keys else keys.get(q["key"])
        places = [f"{form_module.MODULE}{key}"] if key else []
        if q["key"] in people:
            places.append(f"contact.{people[q['key']]}")
        q["maps_to"] = None if not places else {
            "target_id": module, "field_key": places[0],
            **({"also": places[1]} if len(places) > 1 else {})}
    return plain


#: The keys that a form of a module does not have.
_NO_PIPELINE: Mapping[str, Any] = {
    "lead_pipeline_id": None, "deal_pipeline_id": None, "deal_stage_id": None, "routing": None}


@router.post("/forms/{form_id}/module", status_code=201,
             dependencies=[*_GATE, Depends(flags.require_crm_modules)])
async def make_form_module(form_id: str, request: Request,
                           user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Make a module from the questions of a form, and send the answers of the
    form to it. A CRM admin only. All of it is one transaction."""
    _require_module_admin(user)
    _member(user)
    viewer, fid = own_modules._viewer(user), _form_id(form_id)
    via = await change_log.via_of(request)
    try:
        body = FormModuleIn.model_validate(await _read_json(request))
    except ValidationError as exc:
        raise _bad_body(exc) from None
    refuse_unknown_keys(body.changes, "body", "changes")
    # Filled inside the session, because the type of a field is the one of its
    # question. ``refusals`` reads it when the store refuses a name.
    entry: dict[str, Any] = {}
    with own_modules.refusals(entry):
        async with _tenant_session() as db:
            await _refuse_mirror(db)
            row = await _load(db, fid, lock=True)
            refuse_stale(row, body.version)
            # WF-3c: an Update later would put the old place back.
            await refuse_pending(db, fid)
            await _check_move(db, row, user)
            # The questions alone, so a page that the edits hold is not read here.
            # ``save_change`` checks each edit, and it knows the parts of a page.
            edits = {k: v for k, v in body.changes.items() if k != "landing"}
            try:
                questions = FormIn.model_validate({**_form_in_of(row), **edits}).fields
            except ValidationError as exc:
                raise _bad_body(exc) from None
            entry.update(own_modules.module_entry(module_in(body, questions)))
            own = await own_modules.make_module(db, user, viewer, entry, via)
            # The fields of the admin follow the base fields, in their order.
            made = [f["key"] for f in entry["fields"]][-len(body.fields):] if body.fields else []
            keys = dict(zip((p.question for p in body.fields), made, strict=True))
            form = await save_change(db, user, via, row, {
                **body.changes, **_NO_PIPELINE, "target": own.name,
                "fields": mapped_fields(questions, keys, own.name)})
            target = form_module.target_of(own)
            out = {"form": await _out(db, form), "target": {
                "target_id": target.target_id, "label": target.label,
                "fields": [f.out() for f in await target.fields(db)]}}
    _log.info("crm.forms.module_made", form_id=fid, module=own.name, fields=len(keys))
    return out


__all__ = [
    "FormModuleIn",
    "ModuleQuestionIn",
    "make_form_module",
    "mapped_fields",
    "module_in",
]
