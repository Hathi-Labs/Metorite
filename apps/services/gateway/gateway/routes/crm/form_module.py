"""CRM · a module of the company as the place of a form's answers (WF-2c, task 5896).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "Modules, the build
rows" and "WF-2c build notes". Epic 4933. No migration. Dark behind
``CRM_MODULES_ORGS``: with the flag off, no module is a target.

The registry (``gateway/form_targets.py``) asks this module for each target id
that starts with ``m_``. ``own_modules.py`` holds the modules, and this module
runs no SQL on them.

**The safety of an anonymous post.** The org comes from the token's row only:
the door binds it, and each read and write here runs in that session, so
row level security binds it too. The target id comes from the stored form,
never from the body. :func:`find` reads only, and the door runs it in its own
savepoint (``form_targets.post_target``). It takes no lock and it never makes
the anchor row of the modules. The record is made by :data:`ACTOR`, with the
viewer :data:`VIEWER`, so no member's name is on a record that no member made.

**What a form may fill** (:func:`_fields_of`). ``module.<key>``: each field of
the module whose type takes a form answer (:data:`FORM_TYPES`), and the name
and the stage of the record. ``contact.<key>``: the contact columns of the deal
target. No field of a module is required. The ``Answers`` field of the record
always holds every answer, and no question maps to it.

**One answer, two places** (``MapsTo.also``, WF-2d). A question that fills a
field of the module can name the person too, so "Email" is a field of the
record and the email of the contact (:func:`feeds_contact`). A module that is
gone loses the first place only, so the contact is still made.

**One post** (:func:`create_record`), inside the savepoint of the pipeline:

1. The person locks of the other targets, the email and then the phone. Two
   posts of one person run one after the other, whatever each form makes.
   Each wait has a bound (:data:`ROW_WAIT_MS`).
2. A twin. With an email or a phone, a record of this module that the same
   answers of this form made within the window is ``duplicate``. With none, two
   visitors may send the same answers, so each one makes a record.
3. The contact (D-WF rule 4): the one that the email or the phone names, else a
   new one. A matched contact never changes. A note and the owner's task go on
   it. With no email and no phone: no contact, no note and no task.
4. The record, last, because the Studio store takes the lock of the org. It
   links to the contact. The wait for that lock is :data:`STUDIO_WAIT_MS`.

The outcome is ``needs_fix`` for a broken mapping, else ``linked`` when the
contact existed, else ``created``.

**A value that the field refuses** (a phone with no country code, a text that is
no web address) stays out of the field. It is in ``Answers`` and on the
submission, so nothing is lost and the record still goes in.

**A failed write.** A busy Studio store raises at once, so the post is ``failed``
and the retry job tries again. Any other failure of the full write gives a
minimal one: the contact, and a record with its name and its answers, as
``needs_fix``. If that fails too, the error goes up, and the post is ``failed``.

**A Studio store with no room** for one more record (``OrgCapReached``). A try
again cannot pass, so the post is ``needs_fix``, and the contact, the note and
the task go in with no record (:data:`FULL_LINE`).

**A module that is gone** (:func:`lost`), or whose org left the flag. The
submission stays, as ``needs_fix``, and it waits for a member. The contact is
made, with the note and the task, and the note says why.

Fences: ``tests/unit/test_crm_form_module.py`` and
``tests/unit/test_crm_form_module_r8.py`` (R8).
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, nullcontext
from functools import partial
from typing import Any

from acb_common import get_logger
from acb_common.studio_access import Viewer
from acb_common.studio_fields import (
    MAX_LONG_TEXT_CHARS,
    MAX_RECORD_BYTES,
    FieldError,
    FieldSpec,
    check_value,
)
from gateway import form_targets
from gateway.form_targets import FormTarget, Made, SubmitContext, TargetField
from gateway.routes.crm import flags, form_deal, own_modules
from gateway.routes.crm.core import OWN_MODULE, assert_writable, current_tenant
from gateway.routes.crm.form_lead import (
    DESCRIPTION_MAX,
    add_activity,
    note_subject,
    phone_key,
    task_subject,
    today_utc,
)
from gateway.routes.crm.form_targets import DEAL_COLUMNS, DEAL_DEDUPE
from gateway.studio import objects_store, packages_store
from sqlalchemy import text

_log = get_logger("gateway.crm.form_module")

#: Who makes the record of a post. No member made it.
ACTOR = "system:form"
#: The viewer of the Studio store for a post. ``.invalid`` is a reserved name,
#: so no member has this address.
VIEWER = Viewer("web-form@crm.invalid")

#: The first letters of a ``field_key`` of the module itself.
MODULE = "module."

#: The Studio type of a module field -> the form types that it takes. A money
#: amount needs a currency, a date and time needs an hour, and a person is a
#: member. No question of a form gives one, so those types are not here.
FORM_TYPES: Mapping[str, tuple[str, ...]] = {
    "text": ("text", "select"),
    "longText": ("textarea", "text", "select"),
    "number": ("number",),
    "rating": ("number",),
    "date": ("date",),
    "checkbox": ("checkbox",),
    "email": ("email",),
    "phone": ("phone",),
    "url": ("text",),
}
#: The fields of each module that the server fills, so no question maps to one.
_SERVER_FILLS = frozenset({"added_at", "owner", "contact", "answers"})

#: The longest wait of a post, in milliseconds. A visitor holds a connection of
#: the gateway for the whole wait, and the gateway is one process with a few.
#: The Studio lock first: a publish holds it for seconds, and the retry job runs
#: the post again. Then a row or a person that another post holds.
STUDIO_WAIT_MS = 100
ROW_WAIT_MS = 1_000

#: The line of the note when the Studio store has no room for the record.
FULL_LINE = (
    "The CRM has no room for one more record, so this answer made no record. "
    "Delete records that you do not use. Then add this one by hand."
)

GONE_LINE = (
    "The place that this form sends its answers to is gone, so this answer made no record. "
    "Open the form and pick another place."
)

#: The contact fields of a module form. None is required, because a form may ask
#: for no person.
CONTACT_FIELDS: tuple[TargetField, ...] = tuple(
    TargetField(field_key=key, label=label, types=types)
    for key, label, types, _ in DEAL_COLUMNS if key.startswith("contact."))

#: The columns of the contact that an answer may fill beside a module field.
PERSON_KEYS: frozenset[str] = frozenset({
    "contact.first_name", "contact.last_name", "contact.email", "contact.phone"})

_CONTACT_ALIVE_SQL = "SELECT 1 FROM crm_contacts WHERE id = CAST(:r AS uuid)"

_SCHEME_RE = re.compile(r"\A[a-z][a-z0-9+.-]*:", re.IGNORECASE)


# ── The target ──────────────────────────────────────────────────────────────


def _module_fields(own: own_modules.OwnModule) -> list[TargetField]:
    """The fields of the module that a question may fill, in their order."""
    out: list[TargetField] = []
    for f in own.obj.fields:
        if f.key in _SERVER_FILLS:
            continue
        label = f.label or f.key
        if f.key == "stage":
            out.append(TargetField(field_key=f"{MODULE}stage", label=label, types=("select",),
                                   choices={s: s for s in own.stages}))
        elif f.type in FORM_TYPES:
            out.append(TargetField(field_key=f"{MODULE}{f.key}", label=label,
                                   types=FORM_TYPES[f.type]))
    return out


def feeds_contact(target_id: object, field_key: str, also: str) -> bool:
    """True when an answer that fills *field_key* of a module may fill *also*, a
    column of the person, too (WF-2d)."""
    return (packages_store.is_org_object(target_id) and field_key.startswith(MODULE)
            and also in PERSON_KEYS)


def target_of(own: own_modules.OwnModule) -> FormTarget:
    """The target of one module of the company."""

    async def fields(_db: Any) -> Sequence[TargetField]:
        return [*_module_fields(own), *CONTACT_FIELDS]

    return FormTarget(target_id=own.name, label=own.obj.label or own.name, fields=fields,
                      dedupe_keys=DEAL_DEDUPE, create=partial(create_record, own),
                      publish_ready=True)


def _open() -> bool:
    """True when the bound org may make modules now. No bound org is False."""
    return flags.modules_allowed(current_tenant())


async def find(db: Any, target_id: str) -> FormTarget | None:
    """The target of the module *target_id* that the bound org made, or None.
    It reads only."""
    if not _open():
        return None
    own = await own_modules.read_module(db, target_id)
    return None if own is None else target_of(own)


async def every(db: Any) -> list[FormTarget]:
    """The target of each module that the bound org made, the oldest first. An
    org off the flag gets none, with no statement."""
    if not _open():
        return []
    return [target_of(own) for own in await own_modules.read_modules(db)]


def form_wait(db: Any, target_id: str) -> AbstractAsyncContextManager[None]:
    """The bound of the wait for the form row, when the form feeds a module.
    Past it, ``StoreBusy``, and the door answers 503. A lead or a deal form
    waits as before."""
    if packages_store.is_org_object(target_id):
        return objects_store.bounded_wait(db, ROW_WAIT_MS)
    return nullcontext()


def lost(target_id: str) -> FormTarget:
    """The target of a post whose module is gone (see the module docstring)."""

    async def fields(_db: Any) -> Sequence[TargetField]:
        return CONTACT_FIELDS

    return FormTarget(target_id=target_id, label="", fields=fields, dedupe_keys=DEAL_DEDUPE,
                      create=keep_the_person)


# ── The values ──────────────────────────────────────────────────────────────


def _value(spec: FieldSpec, answer: Any) -> Any:
    """*answer* as the module field *spec* keeps it, or None when it does not
    fit. The one check is the one of the Studio store."""
    value = answer
    if spec.type == "phone":
        value = re.sub(r"[^\d+]", "", str(answer))
        value = f"+{value[2:]}" if value.startswith("00") else value
    elif spec.type == "url":
        value = str(answer).strip()
        value = value if _SCHEME_RE.match(value) else f"https://{value}"
    elif spec.type == "rating" and isinstance(answer, float) and answer.is_integer():
        value = int(answer)
    try:
        return check_value(spec, value)
    except FieldError:
        return None


def module_values(own: own_modules.OwnModule, values: Mapping[str, Any]) -> dict[str, Any]:
    """The module fields that the mapped answers of a post fill."""
    by_key = {f.key: f for f in own.obj.fields if f.key not in _SERVER_FILLS}
    out: dict[str, Any] = {}
    for key, answer in values.items():
        spec = by_key.get(key.removeprefix(MODULE)) if key.startswith(MODULE) else None
        kept = _value(spec, answer) if spec is not None else None
        if kept not in (None, ""):
            out[spec.key] = kept
    return out


def record_name(given: Any, contact: Mapping[str, Any], form_name: str) -> str:
    """The name of a new record: the mapped answer, else the person, else the
    email or the phone, else the name of the form. Never empty."""
    for value in (given, form_deal._contact_name(dict(contact)), contact.get("email"),
                  contact.get("phone"), contact.get("mobile"), form_name):
        if str(value or "").strip():
            return " ".join(str(value).split())[:500]
    return "Form submission"


def _answers(summary: str, data: Mapping[str, Any], most: int) -> str:
    """Each answer of the post as text, cut so that the record fits the store."""
    room = MAX_RECORD_BYTES - 2_048 - len(json.dumps(dict(data), ensure_ascii=False).encode())
    out = summary[:most]
    while out and len(json.dumps(out, ensure_ascii=False).encode("utf-8")) > max(room, 0):
        out = out[:len(out) // 2]
    return out


# ── The person ──────────────────────────────────────────────────────────────


def _contact(ctx: SubmitContext, *, full: bool) -> dict[str, Any]:
    """The contact columns of a post. With *full* False, only what names the
    person, as the minimal write of the other targets."""
    contact = form_deal._split(dict(ctx.values))[0]
    if full:
        return contact
    return {k: v for k, v in contact.items()
            if k in ("first_name", "last_name", "email", "phone", "mobile") and isinstance(v, str)}


async def _lock_person(ctx: SubmitContext,
                       contact: dict[str, Any]) -> tuple[str | None, str | None]:
    """The person locks, with a bound. Past it, ``StoreBusy``."""
    async with objects_store.bounded_wait(ctx.db, ROW_WAIT_MS):
        return await form_deal._lock_person(ctx, contact)


async def _tell(ctx: SubmitContext, contact_id: str, owner: str | None, line: str) -> None:
    """A note with the answers, and the owner's task, on the contact. With no
    owner, the note is by :data:`ACTOR` and there is no task."""
    body = "\n\n".join(x for x in (ctx.summary, line) if x)
    common: dict[str, Any] = {"record_kind": "contact", "record_id": contact_id,
                              "body": body, "form_id": ctx.form_id}
    await add_activity(ctx.db, ctx.org, kind="note", subject=note_subject(ctx.form_name),
                       created_by=owner or ACTOR, due_at=None, **common)
    if owner:
        await add_activity(ctx.db, ctx.org, kind="task", subject=task_subject(ctx.form_name),
                           created_by=owner, due_at=today_utc(), **common)


async def _person(ctx: SubmitContext, contact: dict[str, Any], match: Any, owner: str | None,
                  line: str, *, full: bool) -> str | None:
    """The contact of the post, with its note and its task. None for a post with
    no email and no phone."""
    if match is not None:
        contact_id = match.id
    elif contact.get("email") or phone_key(contact.get("phone") or contact.get("mobile")):
        contact_id = await form_deal._new_contact(ctx, contact, None, owner, custom=full)
    else:
        return None
    await _tell(ctx, contact_id, owner, line)
    return contact_id


async def _twin(ctx: SubmitContext,
                alive: Callable[[str, str], Awaitable[bool]]) -> Made | None:
    """``duplicate`` for the newest record that the same answers of this form
    made in the window and that is still there. It never raises: a failed check
    must not stop the record."""
    if ctx.twins is None:
        return None
    try:
        async with ctx.db.begin_nested():
            for kind, record_id in await ctx.twins():
                if await alive(kind, record_id):
                    return Made("duplicate", kind, record_id)
    except Exception as exc:
        _log.warning("crm.form_module.twin_check_failed", form_id=ctx.form_id,
                     error_class=type(exc).__name__)
    return None


# ── The write ───────────────────────────────────────────────────────────────


async def _write(own: own_modules.OwnModule, ctx: SubmitContext, *, full: bool) -> Made:
    """The contact, its note and its task, and then the record."""

    async def alive(kind: str, record_id: str) -> bool:
        return kind == own.name and await objects_store.get_record(
            ctx.db, own.obj.id, record_id, package_id=own.package_id, viewer=VIEWER) is not None

    # The mode, as each other write of a module reads it (Native only).
    await assert_writable(ctx.db, ctx.org, OWN_MODULE, creating=True)
    contact = _contact(ctx, full=full)
    email, phone = await _lock_person(ctx, contact)
    if email or phone:
        twin = await _twin(ctx, alive)
        if twin is not None:
            return twin
    match = await form_deal.find_contact(ctx.db, email, phone)
    owner = await ctx.owner(True)
    contact_id = await _person(
        ctx, contact, match, owner, f'This answer is a record of "{own.obj.label}" in the CRM.',
        full=full)
    data = module_values(own, ctx.values) if full else {}
    data["name"] = record_name(data.get("name") or ctx.values.get(f"{MODULE}name"), contact,
                               ctx.form_name)
    data["owner"] = owner
    data["contact"] = {"id": contact_id} if contact_id else None
    data["answers"] = _answers(ctx.summary, data,
                               MAX_LONG_TEXT_CHARS if full else DESCRIPTION_MAX)
    # Last: the store takes the lock of the org, and holds it to the commit.
    await objects_store.lock_org(ctx.db, wait_ms=STUDIO_WAIT_MS)
    record = await own_modules.write_record(ctx.db, own, data, actor=ACTOR, viewer=VIEWER)
    if not full or ctx.broken:
        outcome = "needs_fix"
    else:
        outcome = "linked" if match is not None else "created"
    return Made(outcome, own.name, record.id)


async def create_record(own: own_modules.OwnModule, ctx: SubmitContext) -> Made:
    """The ``create`` of a module target. See the module docstring."""
    try:
        try:
            async with ctx.db.begin_nested():
                return await _write(own, ctx, full=True)
        except (objects_store.StoreBusy, objects_store.OrgCapReached):
            raise  # a minimal record waits for the same lock, and needs the same room
        except Exception as exc:  # the minimal record keeps the answers
            _log.warning("crm.form_module.full_write_failed", form_id=ctx.form_id,
                         error_class=type(exc).__name__)
        async with ctx.db.begin_nested():
            return await _write(own, ctx, full=False)
    except objects_store.OrgCapReached:
        _log.warning("crm.form_module.no_room", form_id=ctx.form_id)
    async with ctx.db.begin_nested():
        return await keep_the_person(ctx, FULL_LINE)


async def keep_the_person(ctx: SubmitContext, line: str = GONE_LINE) -> Made:
    """The contact, its note with *line* and its task, and ``needs_fix``. It is
    the ``create`` of a target whose module is gone."""

    async def alive(kind: str, record_id: str) -> bool:
        return kind == "contact" and (await ctx.db.execute(
            text(_CONTACT_ALIVE_SQL), {"r": record_id})).first() is not None

    contact = _contact(ctx, full=False)
    email, phone = await _lock_person(ctx, contact)
    if not email and not phone:
        return Made("needs_fix")
    twin = await _twin(ctx, alive)
    if twin is not None:
        return twin
    match = await form_deal.find_contact(ctx.db, email, phone)
    owner = await ctx.owner(False)
    contact_id = await _person(ctx, contact, match, owner, line, full=False)
    return Made("needs_fix", "contact" if contact_id else None, contact_id)


# ── The test of a member (``form_test.py``) ─────────────────────────────────


async def made_record(db: Any, made: Made) -> dict[str, Any] | None:
    """What a post wrote on the module record that it made, for the answer of a
    test: the label of the module, the stage, the owner, the contact id and each
    value by its label. None when the post made no such record."""
    if not packages_store.is_org_object(made.record_kind) or not made.record_id:
        return None
    own = await own_modules.read_module(db, str(made.record_kind))
    record = None if own is None else await objects_store.get_record(
        db, own.obj.id, made.record_id, package_id=own.package_id, viewer=VIEWER)
    if own is None or record is None:
        return None
    data = record.data
    contact = data.get("contact")
    labels = {f.key: f.label or f.key for f in own.obj.fields
              if f.key not in _SERVER_FILLS and f.key not in ("name", "stage")}
    return {
        "module": own.obj.label, "stage": data.get("stage"), "owner": data.get("owner"),
        "contact_id": contact.get("id") if isinstance(contact, dict) else None,
        "values": {"name": data.get("name"),
                   **{label: data[key] for key, label in labels.items() if key in data}},
    }


# ── The registry ────────────────────────────────────────────────────────────

SOURCE = form_targets.TargetSource(
    owns=packages_store.is_org_object, find=find, every=every, lost=lost)


def register() -> None:
    """Register the modules once. A second call does nothing."""
    form_targets.register_source(SOURCE)


register()


__all__ = [
    "ACTOR",
    "CONTACT_FIELDS",
    "FORM_TYPES",
    "GONE_LINE",
    "PERSON_KEYS",
    "VIEWER",
    "create_record",
    "every",
    "feeds_contact",
    "find",
    "keep_the_person",
    "lost",
    "made_record",
    "module_values",
    "record_name",
    "target_of",
]
