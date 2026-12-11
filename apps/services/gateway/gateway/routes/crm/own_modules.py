"""CRM · the modules that a company makes (CRX-1a, task 2734).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "Modules, the
build rows" and "CRX-1a build notes". ``building_blocks.md`` D205.5.

    POST   /crm/modules                          make a module (a CRM admin)
    PATCH  /crm/modules/{module}                 add or order its stages (a CRM admin)
    POST   /crm/modules/{module}/records         add a record to it
    DELETE /crm/modules/{module}/records/{id}    delete a record

The other paths are the ones of ``modules.py``: ``GET /crm/modules``, the list,
one record, its timeline and the PATCH. Each of them calls :func:`find` first.
A name that this module does not own goes on to the mirrored Zoho modules.

**A module is a Studio object** of the system package ``crm``, as the catalog
product is (``products.py``). So there is one store and no second module
table. ``packages_store.add_org_object`` makes the object, and this module runs
no SQL on the Studio tables. The name of the object is the id of the module:
``m_`` and 12 hex digits, made by the server. The name that a person reads is
the label of the object, and it is free text.

**The fields.** Each module holds six fields (:func:`base_fields`), and then
the fields that the admin asked for. ``name``, ``stage`` and ``added_at`` are
hot, so a list sorts and filters on them. Three hot fields for each module is
the whole cost: a company field is never hot, because the hot budget of an
org (96) is shared with its other apps. The types are :data:`FIELD_TYPES`, the
types of ``acb_common.studio_fields`` that need only a label. A dropdown is not
one of them: only the stages have a route that changes an option list. A member
uses text for it. The server makes each field key.

**The stages.** An admin adds a stage and changes the order. No stage goes,
because a record may hold it. The first stage is the one of a new record.

**The limits.** 20 modules for each org, and no rename and no delete of a
module or of a field yet. Two modules of one org cannot have the same name.
Nothing deletes a module, so a second one with the same name would stay for
ever. The answer is 409 ``module_name_taken``.

**The gates.** The CRM router runs the kill switch (404), ``feature:crm`` (403)
and the access rule (403). Then ``flags.require_crm_modules`` gives 404 to an org
off ``CRM_MODULES_ORGS``, before the admin check (403) and before a body is
read. Each CRM member reads and writes the records (D-CRM-3). A Mirror org
gets 409 ``mirror_mode_module`` on each write, through ``core.assert_writable``.

**Tenancy (R5).** The org is the bound session, and the member is
``user.email``. No body key and no query names either. A record of another
org, or of another module, is 404. A contact id is checked in the bound org.

**The history.** A new module and a change of its stages each write one Change
history row (area ``module``) in the session of the write. Each write of a
record, a delete too, writes the record history of the Studio store.

Fences: ``tests/unit/test_crm_own_modules.py`` and
``tests/unit/test_crm_own_modules_r8.py`` (R8).
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, NoReturn

from acb_auth import UserContext, get_current_user, require_permission
from acb_common import get_logger, studio_query
from acb_common.app_manifests import crm_objects
from acb_common.studio_access import Viewer
from acb_common.studio_fields import (
    MAX_FIELDS_PER_OBJECT,
    MAX_LABEL_CHARS,
    FieldError,
    RecordError,
    is_blank,
    storable_text,
)
from acb_common.studio_rules import RuleViolation
from fastapi import Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from gateway.routes.crm import change_log, flags
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.activities import TimelineResponse
from gateway.routes.crm.core import (
    ENTITIES,
    OWN_MODULE,
    _tenant_session,
    assert_writable,
    checked_uuid,
    current_tenant,
    custom_pairs,
    resolve_owner,
    router,
    wire,
)
from gateway.routes.crm.modules import (
    ModuleFieldDef,
    ModuleLink,
    ModuleListResponse,
    ModuleRecordModel,
    ModuleRecordPage,
    ModuleRecordPatch,
    ModuleSummary,
    _check_owner,
    mirrored_modules,
)
from gateway.studio import objects_store, packages_store
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text
from starlette.responses import Response

_log = get_logger("gateway.crm.modules")

#: The longest name of a module, in characters.
NAME_MAX = 40
#: The longest name of a stage, and the most stages of a module.
STAGE_MAX = 40
STAGES_MAX = 20
#: The stages of a module when the admin names none.
DEFAULT_STAGES: tuple[str, ...] = ("New", "In progress", "Done")
#: The largest body of a write, in bytes.
MAX_BODY_BYTES = 128 * 1024

#: The types of a field that an admin may ask for: each type of
#: ``studio_fields.FIELD_TYPES`` that needs only a label. A select and a
#: multiSelect need an option list that can never change. Each other type needs
#: a target, a unit, a format or an upload that the body does not hold.
FIELD_TYPES: tuple[str, ...] = (
    "text", "longText", "number", "money", "date", "datetime", "checkbox",
    "email", "phone", "url", "person", "rating",
)

#: The Studio type of a field -> the word that the CRM screens and the chat
#: use for it (``ModuleFieldDef.type``). A money value stays
#: ``{minor, currency}``, so it keeps its own word.
CRM_TYPE: Mapping[str, str] = {
    "text": "text", "longText": "textarea", "number": "number", "money": "money",
    "date": "date", "datetime": "datetime", "checkbox": "boolean", "select": "select",
    "email": "email", "phone": "phone", "url": "url", "person": "text",
    "rating": "number", "relation": "lookup",
}

#: The keys that have their own place on the wire: ``name``, ``owner_email`` and
#: ``ext_created_at``. They are no key of ``fields``.
_OWN_PLACE: frozenset[str] = frozenset({"name", "owner", "added_at"})

#: The ``sort`` words of the list -> the hot field. No word is ``added_at``.
SORTS: Mapping[str, str] = {
    "added_at": "added_at", "ext_created_at": "added_at", "name": "name", "stage": "stage",
}
#: The field types that ``custom.<key>=`` filters on. Each one compares as text.
_TEXT_FILTERS: frozenset[str] = frozenset({"text", "email", "select", "person"})

NOT_FOUND = "There is no such module."
BUSY_TEXT = "The CRM is busy. Try again in a moment."
NOT_READY_TEXT = "The modules are not ready. Try again in a moment."
NO_ROOM_TEXT = "Your company has no room for one more module. {cap}"


# ── The bodies ──────────────────────────────────────────────────────────────


class ModuleFieldIn(BaseModel):
    """One field that the admin asks for."""

    model_config = ConfigDict(extra="forbid")

    label: str
    type: str


class ModuleIn(BaseModel):
    """The body of ``POST /crm/modules``."""

    model_config = ConfigDict(extra="forbid")

    name: str
    fields: list[ModuleFieldIn] = Field(default_factory=list)
    stages: list[str] | None = None


class ModulePatch(BaseModel):
    """The body of ``PATCH /crm/modules/{module}``: each stage, in order."""

    model_config = ConfigDict(extra="forbid")

    stages: list[str]


class ModuleRecordIn(BaseModel):
    """The body of ``POST /crm/modules/{module}/records``. The server writes
    the time, and the first stage when the body names none."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=500)
    owner_email: str | None = Field(default=None, max_length=320)
    fields: dict[str, Any] = Field(default_factory=dict)


class OwnModuleOut(ModuleSummary):
    """A module that the company made, as ``POST /crm/modules`` answers it."""

    stages: list[str]
    field_defs: list[ModuleFieldDef]


async def _read_body[Body: BaseModel](request: Request, model: type[Body]) -> Body:
    """The body, read after the gates, so a dark org gets 404 for any request
    (as ``products._read_body``). Too large is 413. Not JSON, or not the shape
    of *model*, is 422 in the shape of FastAPI, with no input."""
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="The body is too large.")
    try:
        # A body that is not UTF-8, is nested too deep or holds a number of
        # thousands of digits is bad JSON too: 422, never a 500.
        doc = json.loads(raw or b"null")
    except (ValueError, RecursionError):
        raise RequestValidationError([{"type": "json_invalid", "loc": ("body",),
                                       "msg": "The body is not JSON."}]) from None
    try:
        return model.model_validate(doc)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors(include_input=False, include_url=False)) from None


# ── The refusals ────────────────────────────────────────────────────────────


def _refused(status: int, code: str, message: str, field: str | None = None) -> HTTPException:
    return HTTPException(status_code=status, detail={
        "code": code, "message": message, "field": field})


def _store_refusal(exc: Exception, obj: objects_store.StudioObject | None = None) -> NoReturn:
    """Raise the answer to a refusal of the Studio store. A fault that it does
    not know stays a fault (500). *obj* gives the label of a field, so a
    member reads the name on the screen and not a key."""
    if isinstance(exc, objects_store.StoreBusy):
        raise HTTPException(status_code=503, detail={"code": "store_busy", "message": BUSY_TEXT},
                            headers={"Retry-After": "2"}) from None
    if isinstance(exc, packages_store.OrgObjectTaken):
        raise _refused(409, "module_name_taken",
                       "Your CRM has a list with this name. Pick another name.",
                       "name") from None
    if isinstance(exc, packages_store.OrgObjectsFull):
        raise _refused(409, "module_no_room", NO_ROOM_TEXT.format(cap=exc)) from None
    if isinstance(exc, objects_store.OptionGone):
        raise _refused(409, "stages_changed",
                       "Someone changed the stages. Load the module again.", "stages") from None
    if isinstance(exc, objects_store.ObjectsOutOfSync):
        full = next((p for p in exc.problems if p.budget), None)
        if full is not None:
            # A cap of the store. A retry cannot pass it, so the answer is 409.
            raise _refused(409, "module_no_room",
                           NO_ROOM_TEXT.format(cap=full.message)) from None
        _log.warning("crm.modules.not_ready", problems=[p.kind for p in exc.problems][:10])
    if isinstance(exc, objects_store.ObjectsOutOfSync | packages_store.PackageStoreError):
        raise HTTPException(status_code=503, detail={
            "code": "module_not_ready", "message": NOT_READY_TEXT}) from None
    if isinstance(exc, FieldError):
        label = next((f.label for f in (obj.fields if obj else ()) if f.key == exc.field), None)
        said = exc.message.replace(f"`{exc.field}`", f'"{label}"') if label else exc.message
        raise _refused(422, "field_invalid", said, exc.field) from None
    if isinstance(exc, studio_query.QueryError):
        raise _refused(503 if exc.code == studio_query.TIMEOUT else 422,
                       exc.code, exc.message, exc.field) from None
    if isinstance(exc, objects_store.OrgCapReached):
        raise _refused(409, "org_cap_reached", str(exc)) from None
    if isinstance(exc, objects_store.AccessDenied):
        raise HTTPException(status_code=403, detail="Forbidden") from None
    if isinstance(exc, RecordError | RuleViolation | objects_store.ObjectStoreError):
        raise _refused(422, "record_invalid", "The CRM cannot keep this record.") from None
    raise exc


#: The refusals that :func:`_store_refusal` maps.
_REFUSALS = (objects_store.ObjectStoreError, packages_store.PackageStoreError, FieldError,
             RuleViolation, RecordError, studio_query.QueryError)


def _viewer(user: UserContext) -> Viewer:
    """The member of the session. A caller with no member address reads and
    writes no record."""
    try:
        return Viewer(str(user.email or ""))
    except ValueError:
        raise HTTPException(status_code=403, detail="Forbidden") from None


# ── A new module ────────────────────────────────────────────────────────────


def base_fields(stages: list[str]) -> list[dict[str, Any]]:
    """The six fields of each module. ⚠️ A stored field never changes, so a
    change here binds the modules that come later only."""
    return [
        {"key": "name", "type": "text", "label": "Name", "required": True, "hot": True},
        {"key": "stage", "type": "select", "label": "Stage", "required": True, "hot": True,
         "options": stages},
        {"key": "added_at", "type": "datetime", "label": "Added", "required": True, "hot": True},
        {"key": "owner", "type": "person", "label": "Owner"},
        {"key": "contact", "type": "relation", "label": "Contact", "to": "crm.contact"},
        {"key": "answers", "type": "longText", "label": "Answers"},
    ]


_BASE_LABELS: tuple[str, ...] = tuple(f["label"] for f in base_fields(["New"]))
#: The most fields that an admin may ask for.
FIELDS_MAX = MAX_FIELDS_PER_OBJECT - len(_BASE_LABELS)


def _clean(value: str) -> str:
    """One line of text: no space at either end, and one space between words."""
    return " ".join(value.split())


def _plain(value: str, most: int) -> bool:
    """True for 1 to *most* characters of text with a letter or a digit in it,
    and with no hidden character."""
    return (1 <= len(value) <= most and storable_text(value)
            and any(c.isalnum() for c in value)
            and not any(_hidden(c) for c in value))


def _hidden(c: str) -> bool:
    """True for a control character, and for a format character such as a
    zero-width space or a tag. The two joiners stay, because an emoji and some
    Indian scripts need them."""
    return unicodedata.category(c) in ("Cc", "Cf") and c not in "\u200c\u200d"


def _field_key(label: str, taken: set[str]) -> str:
    """A key for a field, from its label. Two fields never get one key."""
    ascii_text = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode("ascii")
    root = re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")[:36].strip("_")
    if not root or not root[0].isalpha():
        root = f"field_{root}".strip("_")
    key, n = root, 2
    while key in taken:
        key, n = f"{root}_{n}", n + 1
    taken.add(key)
    return key


def _stages_of(given: list[str] | None) -> list[str]:
    stages = [_clean(s) for s in given] if given is not None else list(DEFAULT_STAGES)
    if not stages:
        raise _refused(422, "stage_invalid", "A module needs one stage or more.", "stages")
    if len(stages) > STAGES_MAX:
        raise _refused(422, "stage_invalid",
                       f"A module has at most {STAGES_MAX} stages.", "stages")
    if not all(_plain(s, STAGE_MAX) for s in stages):
        raise _refused(422, "stage_invalid",
                       f"The name of a stage is 1 to {STAGE_MAX} characters, and none is hidden.",
                       "stages")
    if len({packages_store.org_label_key(s) for s in stages}) != len(stages):
        raise _refused(422, "stage_invalid", "Two stages have the same name.", "stages")
    return stages


def _field_of(asked: ModuleFieldIn, used: set[str], taken: set[str]) -> dict[str, Any]:
    """The spec of one field that the admin asks for, or a plain 422."""
    label = _clean(asked.label)
    if not _plain(label, MAX_LABEL_CHARS):
        raise _refused(422, "field_invalid",
                       f"The name of a field is 1 to {MAX_LABEL_CHARS} characters, and none is "
                       "hidden.", label[:80])
    if packages_store.org_label_key(label) in used:
        raise _refused(422, "field_invalid",
                       f'The module has a field with the name "{label}" already.', label)
    if asked.type in ("select", "multiSelect"):
        raise _refused(422, "field_invalid",
                       f'The choices of "{label}" cannot change later, so a module takes no '
                       "dropdown. Use text.", label)
    if asked.type not in FIELD_TYPES:
        raise _refused(422, "field_invalid",
                       f'The type of "{label}" is not one that a module takes. '
                       f"Use one of these: {', '.join(FIELD_TYPES)}.", label)
    used.add(packages_store.org_label_key(label))
    return {"key": _field_key(label, taken), "type": asked.type, "label": label}


def module_entry(body: ModuleIn) -> dict[str, Any]:
    """The Studio object of *body*, with no name. Each refusal is a 422 in
    plain words: ``name_invalid``, ``stage_invalid`` or ``field_invalid``. It
    runs no statement."""
    name = _clean(body.name)
    if not _plain(name, NAME_MAX):
        raise _refused(422, "name_invalid",
                       f"The name of a module is 1 to {NAME_MAX} characters, and none is hidden.", "name")
    fields = base_fields(_stages_of(body.stages))
    if len(body.fields) > FIELDS_MAX:
        raise _refused(422, "field_invalid",
                       f"A module takes at most {FIELDS_MAX} fields of your own.", "fields")
    taken = {f["key"] for f in fields}
    used = {packages_store.org_label_key(label) for label in _BASE_LABELS}
    fields += [_field_of(asked, used, taken) for asked in body.fields]
    return {"label": name, "fields": fields}


def _entry_refusal(exc: packages_store.OrgObjectRefused, entry: Mapping[str, Any]) -> HTTPException:
    """The manifest check of the Studio refuses a text that looks like a
    colour code, a size in pixels or a password. Name the text."""
    path = exc.paths[0] if exc.paths else ""
    found = re.search(r"\.fields\[(\d+)\]", path)
    what = field = str(entry["label"])
    code = "name_invalid"
    if ".options[" in path:
        code, what, field = "stage_invalid", "A stage", "stages"
    elif found is not None:
        code = "field_invalid"
        what = field = str(entry["fields"][int(found.group(1))]["label"])
    else:
        field = "name"
    return _refused(422, code, (
        f"{what}: the CRM cannot take this name. Use plain words, with no colour code, "
        "no size in pixels and no password."), field)


async def _refuse_a_taken_name(db: Any, name: str) -> None:
    """A module of the company cannot take the name of a record type or of an
    imported module, because the CRM would show two lists with one name."""
    names = {"company", "companies"}
    for slug, entity in ENTITIES.items():
        names.update((slug, entity.label, f"{entity.label}s"))
    for api_name, row in (await mirrored_modules(db)).items():
        names.update(str(n) for n in (api_name, row.get("label")) if n)
    if packages_store.org_label_key(name) in {packages_store.org_label_key(n) for n in names}:
        raise packages_store.OrgObjectTaken("The CRM has a list with this name.")


@router.post("/modules", status_code=201, response_model=OwnModuleOut,
             dependencies=[Depends(flags.require_crm_modules),
                           require_permission(ADMIN_PERMISSION)])
async def create_module(
    request: Request, user: UserContext = Depends(get_current_user),
) -> OwnModuleOut:
    """Make a module of the caller's company. A CRM admin only.

    The order: the mode (409 in Mirror mode, and the row stays held until the
    commit), a taken name (409), then the store under its one lock order. A
    refusal leaves the session, so the transaction rolls back whole.
    """
    viewer = _viewer(user)
    body = await _read_body(request, ModuleIn)
    entry = module_entry(body)
    via = await change_log.via_of(request)
    with refusals(entry):
        async with _tenant_session() as db:
            own = await make_module(db, user, viewer, entry, via)
    return OwnModuleOut(**own.summary().model_dump(), stages=own.stages,
                        field_defs=own.field_defs())


@router.patch("/modules/{module}", response_model=OwnModuleOut,
              dependencies=[Depends(flags.require_crm_modules),
                            require_permission(ADMIN_PERMISSION)])
async def patch_module(
    module: str, request: Request, user: UserContext = Depends(get_current_user),
) -> OwnModuleOut:
    """Add a stage to a module of the company, or change their order. A CRM
    admin only. The body holds each stage, and a stage never goes."""
    _viewer(user)
    stages = _stages_of((await _read_body(request, ModulePatch)).stages)
    via = await change_log.via_of(request)
    try:
        async with _tenant_session() as db:
            await assert_writable(db, current_tenant(), OWN_MODULE)
            own = await find(db, module, user)
            if own is None:
                raise _refused(404, "unknown_module", NOT_FOUND)
            before = own.stages
            gone = [s for s in before if s not in stages]
            if gone:
                raise _refused(422, "stage_in_use", (
                    f'A module keeps each stage that it has, so "{gone[0]}" cannot go. '
                    "Add a stage, or change the order."), "stages")
            if stages != before:
                await packages_store.set_org_object_options(
                    db, crm_objects.PACKAGE, own.name, "stage", stages)
                own = await read_module(db, own.name) or own
                await change_log.log_change(db, user, change_log.Change(
                    area="module", action=change_log.CHANGE, ladder=change_log.COMPANY,
                    summary=f"Changed the stages of the module {change_log.quoted(own.obj.label)}",
                    entity_id=own.name, reversible=False,
                    before={"stages": before}, after={"stages": stages},
                ), via=via)
    except _REFUSALS as exc:
        _store_refusal(exc)
    return OwnModuleOut(**own.summary(None).model_dump(), count=None, stages=own.stages,
                        field_defs=own.field_defs())


# ── One module ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class OwnModule:
    """A module of the bound company: its Studio object and its package."""

    package_id: str
    obj: objects_store.StudioObject

    @property
    def name(self) -> str:
        """The id of the module, ``m_<12 hex digits>``."""
        return self.obj.name

    @property
    def stages(self) -> list[str]:
        field = next((f for f in self.obj.fields if f.key == "stage"), None)
        return list(field.options or ()) if field is not None else []

    def summary(self, count: int | None = 0) -> ModuleSummary:
        """The module in a list. *count* None is a count that nothing read."""
        label = self.obj.label or self.name
        return ModuleSummary(api_name=self.name, label=label, singular_label=label,
                             count=count, own=True)

    def field_defs(self) -> list[ModuleFieldDef]:
        """The fields of ``record.fields``, in their order. ``name``, the owner
        and the time have their own place on the record."""
        return [
            ModuleFieldDef(
                key=f.key, label=f.label or f.key, type=CRM_TYPE.get(f.type, f.type),
                options=list(f.options) if f.options is not None else None,
                position=i, visible=True, source="native", required=f.required,
                lookup_target="contacts" if f.key == "contact" else None)
            for i, f in enumerate(self.obj.fields) if f.key not in _OWN_PLACE
        ]


async def add_module(db: Any, viewer: Viewer, entry: dict[str, Any]) -> OwnModule:
    """Make the module *entry* (:func:`module_entry`) in the open session *db*.
    The one write path of a module."""
    # The mode first, FOR SHARE, so a switch of the mode waits for this write.
    await assert_writable(db, current_tenant(), OWN_MODULE, creating=True)
    await _refuse_a_taken_name(db, entry["label"])
    anchor, name = await packages_store.add_org_object(
        db, viewer.email, crm_objects.PACKAGE, entry)
    obj = await objects_store.get_object_by_name(db, name, package_id=anchor.id)
    if obj is None:
        raise packages_store.PackageStoreError("The new module is not there.")
    _log.info("crm.modules.created", module=name)
    return OwnModule(anchor.id, obj)


@contextmanager
def refusals(entry: Mapping[str, Any]) -> Iterator[None]:
    """Turn a refusal of the Studio store into the answer of the module *entry*.
    Open it OUTSIDE the session, so a refusal rolls the transaction back."""
    try:
        yield
    except packages_store.OrgObjectRefused as exc:
        raise _entry_refusal(exc, entry) from None
    except _REFUSALS as exc:
        _store_refusal(exc)


async def make_module(db: Any, user: UserContext, viewer: Viewer, entry: dict[str, Any],
                      via: str) -> OwnModule:
    """:func:`add_module` and its Change history row, in the open session *db*.
    ``POST /crm/modules`` and the module that a form makes (WF-2d) call it."""
    own = await add_module(db, viewer, entry)
    await change_log.log_change(db, user, change_log.Change(
        area="module", action=change_log.CREATE, ladder=change_log.COMPANY,
        summary=f"Made the module {change_log.quoted(entry['label'])}",
        entity_id=own.name, reversible=False, after={
            "name": entry["label"], "stages": own.stages,
            "fields": [f["label"] for f in entry["fields"]]},
    ), via=via)
    return own


async def find(db: Any, module: str, user: Any) -> OwnModule | None:
    """The module *module* that the bound company made, or None. Then the
    caller goes on to the mirrored modules.

    It reads only. A name with no ``m_``, or an org off ``CRM_MODULES_ORGS``,
    costs no statement. A module of another company is never found, because
    row level security and the org filter of the store bind both reads."""
    if (not packages_store.is_org_object(module)
            or not flags.modules_allowed(user.organization_id)):
        return None
    return await read_module(db, module)


async def read_module(db: Any, module: str) -> OwnModule | None:
    """:func:`find` with no check of the flag. It writes nothing and takes no
    lock, so a path that holds the org lock may call it."""
    anchor = await packages_store.read_system_package(db, crm_objects.PACKAGE)
    if anchor is None or not packages_store.is_org_object(module):
        return None
    try:
        obj = await objects_store.get_object_by_name(db, module, package_id=anchor.id)
    except objects_store.ObjectStoreError:
        return None  # not the shape of an object name
    return None if obj is None else OwnModule(anchor.id, obj)


async def read_modules(db: Any) -> list[OwnModule]:
    """Each module that the bound company made, the oldest first, with no check
    of the flag. It writes nothing and takes no lock."""
    anchor = await packages_store.read_system_package(db, crm_objects.PACKAGE)
    if anchor is None:
        return []
    return [OwnModule(anchor.id, o) for o in await objects_store.list_objects(db, anchor.id)
            if packages_store.is_org_object(o.name)]


async def summaries(db: Any, user: Any) -> list[ModuleSummary]:
    """The modules that the bound company made, in the order of their making,
    with a record count. An org off the flag gets none, with no statement. A
    count that is too slow reads 0, so the list of the mirrored modules never
    fails with it."""
    if not flags.modules_allowed(user.organization_id):
        return []
    made = await read_modules(db)
    if not made:
        return []
    try:
        counts = {c.name: c.records
                  for c in await objects_store.package_counts(db, made[0].package_id)}
    except objects_store.StoreBusy:
        _log.warning("crm.modules.count_too_slow")
        counts = {}
    return [own.summary(counts.get(own.name, 0)) for own in made]


# ── The records ─────────────────────────────────────────────────────────────

_CONTACTS_SQL = (
    "SELECT id::text AS id, first_name, last_name FROM crm_contacts "
    "WHERE id = ANY(CAST(:ids AS uuid[]))"
)


def _contact_id(data: Mapping[str, Any]) -> str | None:
    value = data.get("contact")
    return str(value["id"]) if isinstance(value, Mapping) and value.get("id") else None


def _is_uuid(value: str) -> bool:
    try:
        checked_uuid(value, "id")
    except HTTPException:
        return False
    return True


async def _contact_names(db: Any, ids: list[str]) -> dict[str, str]:
    """The name of each contact of *ids* in the bound org, by id. A contact
    that is gone, or of another org, has no name here."""
    wanted = [i for i in dict.fromkeys(ids) if _is_uuid(i)]
    if not wanted:
        return {}
    rows = (await db.execute(text(_CONTACTS_SQL), {"ids": wanted})).fetchall()
    return {str(r.id): " ".join(p for p in (r.first_name, r.last_name) if p) for r in rows}


async def _checked_contact(db: Any, value: Any) -> dict[str, str] | None:
    """The contact of a record as the store keeps it, ``{"id": ...}``. The body
    gives an id, or an object with an id. An id that is no contact of the
    bound org is 422, because the Studio store does not check this link."""
    given = value.get("id") if isinstance(value, Mapping) else value
    if is_blank(given):
        return None
    bad = _refused(422, "contact_not_found", "This contact is not in your CRM.", "contact")
    if not isinstance(given, str) or not _is_uuid(given):
        raise bad
    contact = checked_uuid(given, "contact")
    if contact not in await _contact_names(db, [contact]):
        raise bad
    return {"id": contact}


def _given_fields(own: OwnModule, fields: Mapping[str, Any]) -> dict[str, Any]:
    """The field values of a body. A key that the module does not have, or
    that has its own place on the record, is 422."""
    known = {f.key for f in own.obj.fields} - _OWN_PLACE
    for key in fields:
        if key not in known:
            raise _refused(422, "field_unknown", "This module has no such field.", str(key)[:80])
    return dict(fields)


def _name_value(value: str | None) -> str:
    name = (value or "").strip()
    if not name:
        raise _refused(422, "name_invalid", "A record needs a name.", "name")
    return name


def record_out(own: OwnModule, record: objects_store.Record,
               names: Mapping[str, str]) -> ModuleRecordModel:
    """One record, in the shape of each generic module. A contact carries its
    name, as a lookup of an imported module does."""
    data = record.data
    fields = {k: v for k, v in data.items() if k not in _OWN_PLACE}
    contact = _contact_id(data)
    if contact is not None:
        fields["contact"] = {"id": contact, "name": names.get(contact)}
    return ModuleRecordModel(
        id=record.id, module=own.name, name=data.get("name"), owner_email=data.get("owner"),
        fields=fields, ext_created_at=data.get("added_at"),
        ext_modified_at=wire(record.updated_at))


async def _page_of(db: Any, own: OwnModule, record: objects_store.Record) -> ModuleRecordPage:
    contact = _contact_id(record.data)
    names = await _contact_names(db, [contact] if contact else [])
    links = {}
    if contact is not None and contact in names:
        links["contact"] = ModuleLink(
            kind="record", entity="contacts", id=contact, name=names[contact])
    return ModuleRecordPage(module=own.summary(None), record=record_out(own, record, names),
                            field_defs=own.field_defs(), links=links)


def _condition(field: str, value: Any, op: str = "eq") -> dict[str, Any]:
    return {"field": field, "op": op, "value": value}


def _filters(own: OwnModule, q: str | None, owner: str | None,
             pairs: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """The conditions of a list. A key that the module does not have is left
    out, so an old link still opens the list (CRM-Q8). A field that the list
    cannot compare as text is 422, because to leave it out would answer with
    the wrong records."""
    out = [_condition("name", q.strip(), "contains")] if q and q.strip() else []
    if owner:
        out.append(_condition("owner", owner.strip().lower()))
    by_key = {f.key: f for f in own.obj.fields}
    for key, value in pairs:
        many = key.endswith(".in") and key not in by_key
        field = by_key.get(key[:-3] if many else key)
        if field is None:
            continue
        if field.type not in _TEXT_FILTERS:
            raise _refused(422, "filter_not_supported",
                           f'The list cannot filter by "{field.label or field.key}" yet.', field.key)
        values = [v.strip() for v in value.split(",") if v.strip()] if many else value
        if values:
            out.append(_condition(field.key, values, "in" if many else "eq"))
    return out


async def list_records(
    db: Any, own: OwnModule, user: UserContext, *, q: str | None, sort: str | None,
    direction: str, page: int, page_size: int, owner: str | None,
    updated_from: str | None, updated_to: str | None, query_params: Any,
) -> ModuleListResponse:
    """One page of the records, the newest first. ``sort`` is one of
    :data:`SORTS`. The Studio store orders by a random id when it gets no sort,
    so each list names one."""
    if updated_from or updated_to or any(
            k.startswith("field.") for k in (query_params or {})):
        raise _refused(422, "filter_not_supported", "The list cannot filter by this yet.")
    key = SORTS.get(sort or "added_at")
    if key is None:
        raise _refused(422, "sort_unknown",
                       f"The list sorts by one of: {', '.join(sorted(SORTS))}.", "sort")
    if direction.lower() not in ("asc", "desc"):
        raise _refused(422, "sort_unknown", "The direction is asc or desc.", "dir")
    try:
        found = await objects_store.query_records(
            db, package_id=own.package_id, object_id=own.obj.id, viewer=_viewer(user),
            filter=_filters(own, q, resolve_owner(owner, user), custom_pairs(query_params)),
            sort={"field": key, "dir": direction.lower()},
            limit=page_size, offset=(page - 1) * page_size)
    except _REFUSALS as exc:
        _store_refusal(exc, own.obj)
    if found is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    names = await _contact_names(
        db, [c for c in (_contact_id(r.data) for r in found.records) if c])
    total = found.total if found.total is not None else found.total_at_least
    return ModuleListResponse(
        rows=[record_out(own, r, names).model_dump() for r in found.records],
        total=int(total or 0), field_defs=own.field_defs(), module=own.name,
        own=True, label=own.obj.label, total_at_least=found.total is None)


async def _record_of(db: Any, own: OwnModule, record_id: str,
                     user: UserContext) -> objects_store.Record:
    """The record *record_id* of the module, or 404."""
    wanted = checked_uuid(record_id, "id")
    record = await objects_store.get_record(
        db, own.obj.id, wanted, package_id=own.package_id, viewer=_viewer(user))
    if record is None:
        raise HTTPException(status_code=404, detail="Record not found")
    return record


async def get_page(db: Any, own: OwnModule, record_id: str,
                   user: UserContext) -> ModuleRecordPage:
    """One record with its fields and its contact link."""
    return await _page_of(db, own, await _record_of(db, own, record_id, user))


async def get_timeline(db: Any, own: OwnModule, record_id: str, user: UserContext, *,
                       strict: bool) -> TimelineResponse:
    """The timeline of one record. ``crm_activities`` points to the mirrored
    records only, so this one is empty. An unknown record is 404."""
    await _record_of(db, own, record_id, user)
    return TimelineResponse(entries=[], has_more=False if strict else None)


async def write_record(db: Any, own: OwnModule, data: Mapping[str, Any], *, actor: str,
                       viewer: Viewer) -> objects_store.Record:
    """The one INSERT of a record of a company module, for a member
    (:func:`add_record`) and for a web form (``form_module.py``). The caller
    checked each value and ran ``core.assert_writable``.

    The server writes ``added_at``, and the first stage when *data* names
    none."""
    values = dict(data)
    if is_blank(values.get("stage")) and own.stages:
        values["stage"] = own.stages[0]
    values["added_at"] = datetime.now(UTC).isoformat()
    record = await objects_store.create_record(
        db, actor, own.obj.id, values, package_id=own.package_id, viewer=viewer)
    if record is None:
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    _log.info("crm.modules.record_created", module=own.name, record_id=record.id)
    return record


async def add_record(db: Any, own: OwnModule, viewer: Viewer, *, name: str,
                     fields: Mapping[str, Any], owner_email: str | None = None,
                     ) -> objects_store.Record:
    """Add one record for a member, in the open session *db*. It checks the
    owner and the contact in the bound org, because the Studio store checks only
    the shape of each. The caller ran ``core.assert_writable``."""
    data = _given_fields(own, fields)
    if "contact" in data:
        data["contact"] = await _checked_contact(db, data["contact"])
    data["name"] = _name_value(name)
    data["owner"] = await _check_owner(db, owner_email, None)
    return await write_record(db, own, data, actor=viewer.email, viewer=viewer)


@router.post("/modules/{module}/records", status_code=201, response_model=ModuleRecordPage,
             dependencies=[Depends(flags.require_crm_modules)])
async def create_module_record(
    module: str, request: Request, user: UserContext = Depends(get_current_user),
) -> ModuleRecordPage:
    """Add one record to a module that the company made. An imported module
    takes no new record, so it is 404 here."""
    viewer = _viewer(user)
    body = await _read_body(request, ModuleRecordIn)
    own: OwnModule | None = None
    try:
        async with _tenant_session() as db:
            await assert_writable(db, current_tenant(), OWN_MODULE, creating=True)
            own = await find(db, module, user)
            if own is None:
                raise _refused(404, "unknown_module", NOT_FOUND)
            record = await add_record(db, own, viewer, name=body.name, fields=body.fields,
                                      owner_email=body.owner_email)
            return await _page_of(db, own, record)
    except _REFUSALS as exc:
        _store_refusal(exc, own.obj if own else None)


async def edit_record(db: Any, own: OwnModule, record_id: str, payload: ModuleRecordPatch,
                      user: UserContext) -> ModuleRecordPage:
    """Edit one record. Only the keys sent change, and a ``null`` in ``fields``
    clears its key. The name, the stage and the time always hold a value."""
    await assert_writable(db, current_tenant(), OWN_MODULE)
    values = payload.model_dump(exclude_unset=True)
    before = await _record_of(db, own, record_id, user)
    changes = _given_fields(own, values.get("fields") or {})
    if "contact" in changes:
        changes["contact"] = await _checked_contact(db, changes["contact"])
    if "name" in values:
        changes["name"] = _name_value(values["name"])
    if "owner_email" in values:
        changes["owner"] = await _check_owner(db, values["owner_email"], before.data.get("owner"))
    record: objects_store.Record | None = before
    if changes:
        viewer = _viewer(user)
        try:
            record = await objects_store.update_record(
                db, viewer.email, own.obj.id, before.id, changes,
                package_id=own.package_id, viewer=viewer)
        except _REFUSALS as exc:
            _store_refusal(exc, own.obj)
    if record is None:
        raise HTTPException(status_code=404, detail="Record not found")
    return await _page_of(db, own, record)


@router.delete("/modules/{module}/records/{record_id}", status_code=204,
               dependencies=[Depends(flags.require_crm_modules)])
async def delete_module_record(
    module: str, record_id: str, user: UserContext = Depends(get_current_user),
) -> Response:
    """Delete one record of a module that the company made, as each CRM member
    may write one. The Studio store keeps the old values in its record history.
    An imported module keeps its records, so it is 404 here."""
    viewer = _viewer(user)
    own: OwnModule | None = None
    try:
        async with _tenant_session() as db:
            await assert_writable(db, current_tenant(), OWN_MODULE)
            own = await find(db, module, user)
            if own is None:
                raise _refused(404, "unknown_module", NOT_FOUND)
            if not await objects_store.delete_record(
                    db, viewer.email, own.obj.id, checked_uuid(record_id, "id"),
                    package_id=own.package_id, viewer=viewer):
                raise HTTPException(status_code=404, detail="Record not found")
    except _REFUSALS as exc:
        _store_refusal(exc, own.obj if own else None)
    _log.info("crm.modules.record_deleted", module=module, record_id=record_id)
    return Response(status_code=204)
