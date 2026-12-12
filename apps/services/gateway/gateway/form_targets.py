"""The registry of form targets (CRM-FORMS S2, task 4936).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", the
second amendment of 2026-12-02 (rule 1) and the "S2 build notes".

A web form saves its answers into ONE target: a CRM lead, a CRM deal, and
later a Studio object (S12). A module registers each target here as one
:class:`FormTarget`. The form store (``routes/crm/forms.py``) reads the
registry for the target list, the fields that a form field may map to and
the dedupe keys. One submit pipeline (S3) does the bot limits, the consent
record, the submission row and the mail. Only "find or make the record" is
code of a target (``create``). So a later target needs no migration: it
registers here.

**Who registers.** ``routes/crm/form_targets.py`` registers ``lead`` and
``deal`` when the CRM routes import. S2 registers the fields and the dedupe
keys and no ``create``. S3 adds the lead ``create`` and S7 (task 4940) the
deal ``create``. ``publish_ready`` says whether a form of the target may go
live now. Both CRM targets are ready since S7. A later target that is not
ready gives 422 ``target_not_ready`` on publish.

**The targets of one org** (WF-2c). A module that a company makes is a target
too, and no import registers it. A :class:`TargetSource` finds it in the bound
org. :func:`resolve_target` is for a save and :func:`org_targets` for the
list. :func:`post_target` is for a post.

**The create contract (S3).** The submit pipeline
(``routes/crm/public_form.py``) calls ``create(ctx)`` with one
:class:`SubmitContext`, inside a savepoint. ``create`` finds or makes the
record of one post and returns a :class:`Made`. It never commits. The
pipeline gives it four callbacks, so a target holds no SQL of the form
store: ``owner`` (the owner by the form's rule, with ``advance`` for a new
record only), ``active`` (is an address an active member), ``recent``
(did the same answers reach the same record within 10 minutes) and
``twins`` (which records the same answers reached in that window, for a
write whose match failed, task 5569). An error
that ``create`` raises makes the outcome ``failed``. The submission row
stays, and the visitor still gets the thank-you.

**The field types.** A form field has one of :data:`FORM_TYPES`. Each type
is a ``studio_fields`` type (``acb_common.studio_fields.FIELD_TYPES``), and
:data:`STUDIO_TYPE` names the two that differ: ``textarea`` is
``longText`` and ``multiselect`` is ``multiSelect`` (WF-3d). A :class:`TargetField` lists the form types that may save into
it.

This module holds no SQL and no flag. A target's ``fields`` reads in the
``tenant_session`` of the caller, so RLS binds each read.

Fence: ``tests/unit/test_crm_forms.py``.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger

_log = get_logger("gateway.form_targets")

#: The types of a form field (CRM-M10 ``FormIn.fields``).
FORM_TYPES: tuple[str, ...] = (
    "text", "email", "phone", "textarea", "select", "checkbox", "number", "date",
    "multiselect", "rating",
)

#: The ``studio_fields`` type of a form type, where the two names differ.
STUDIO_TYPE: dict[str, str] = {"textarea": "longText", "multiselect": "multiSelect"}

#: The form type of a stored ``studio_fields`` type, where the two differ.
FORM_TYPE: dict[str, str] = {studio: form for form, studio in STUDIO_TYPE.items()}

_TARGET_ID_RE = re.compile(r"\A[a-z][a-z0-9_]{0,39}\Z")


def studio_type(form_type: str) -> str:
    """The ``studio_fields`` type that a form type is stored as."""
    return STUDIO_TYPE.get(form_type, form_type)


def form_type(stored: str) -> str:
    """The form type of a stored ``studio_fields`` type."""
    return FORM_TYPE.get(stored, stored)


@dataclass(frozen=True, slots=True)
class TargetField:
    """One field of a target that a form field may map to."""

    field_key: str
    label: str
    #: The form types that may save into this field.
    types: tuple[str, ...]
    #: The target needs a value here: publish refuses a form with no
    #: required form field mapped to it (422 ``required_unmapped``).
    required: bool = False
    #: The picklist of the CRM field: each text that names an option → the
    #: value that the record stores, or None for a text that names two options.
    #: A ``choices`` of None means no picklist, so a form choice is not checked
    #: (FX-6). Not part of :meth:`out`.
    choices: Mapping[str, str | None] | None = None

    def ambiguous(self, answer: Any) -> bool:
        """*answer* names two options of the picklist."""
        return (self.choices is not None and isinstance(answer, str)
                and answer in self.choices and self.choices[answer] is None)

    def stored(self, answer: Any) -> Any:
        """*answer* as the record stores it. An answer that names no option
        stays as it is, and the record write refuses it. An ambiguous answer
        is None, so no record takes the wrong option."""
        if self.choices is None or not isinstance(answer, str):
            return answer
        return self.choices.get(answer, answer)

    def out(self) -> dict[str, Any]:
        """The shape of ``GET /crm/forms/targets``."""
        return {"field_key": self.field_key, "label": self.label,
                "types": list(self.types), "required": self.required}


#: Reads the fields of a target in the caller's ``tenant_session``.
FieldsReader = Callable[[Any], Awaitable[Sequence[TargetField]]]


@dataclass(frozen=True, slots=True)
class FormTarget:
    """One target of a web form: ``{target_id, fields, dedupe_keys,
    owner_rule, create}`` of the spec, and ``publish_ready``."""

    target_id: str
    label: str
    fields: FieldsReader
    #: The field keys that find an existing person (S3), in order.
    dedupe_keys: tuple[str, ...]
    #: The target gives its record an owner by the form's owner rule.
    owner_rule: bool = True
    #: Finds or makes the record of one submission (S3, S7). None in S2.
    create: Callable[..., Awaitable[Any]] | None = None
    #: A form of this target may go live now.
    publish_ready: bool = False
    #: Publish needs a required form field mapped to one of these keys, so
    #: each post names the person (S3). Empty means no such rule.
    name_keys: tuple[str, ...] = ()


#: The outcomes of one post (``crm_form_submissions.outcome``).
OUTCOMES: tuple[str, ...] = ("created", "linked", "duplicate", "failed", "needs_fix")


@dataclass(frozen=True, slots=True)
class Made:
    """What ``create`` did with one post."""

    outcome: str
    record_kind: str | None = None
    record_id: str | None = None
    #: True when the post made a NEW lead or deal (CRX 4b). ``linked`` alone
    #: does not say so: a deal target links a contact and still makes a deal.
    new: bool = False


@dataclass(frozen=True, slots=True)
class SubmitContext:
    """One post to a form, for the ``create`` of its target (S3).

    ``values`` holds the checked answers by target ``field_key``, for the
    mappings that the target still has. ``broken`` is True when a mapping
    names a field that the target no longer has (FX-7): that answer stays on
    the submission only. ``summary`` is each answer as ``label: value``, one
    to a line. ``org`` is the org of the door row, never request input."""

    db: Any
    org: str
    form_id: str
    form_name: str
    values: Mapping[str, Any]
    summary: str
    tag: str | None
    pipeline_id: str | None
    broken: bool
    #: ``owner(advance)``: the owner of a record by the form's rule. Only a
    #: new record passes ``advance=True``, which moves a round robin.
    owner: Callable[[bool], Awaitable[str | None]]
    #: ``active(email)``: True when the address is an active member.
    active: Callable[[str | None], Awaitable[bool]]
    #: ``recent(kind, record_id)``: the same answers reached this record
    #: from this form within 10 minutes.
    recent: Callable[[str, str], Awaitable[bool]]
    #: The deal pipeline and stage of this post (S7, B1, and WF-2b). The deal
    #: target reads them, and the lead target does not.
    deal_pipeline_id: str | None = None
    deal_stage_id: str | None = None
    #: The anchor of the duplicate window (UX-1b). None at the door: the
    #: window counts from now. A retry passes the ``created_at`` of its
    #: submission, so a late try sees the twin that the door saw. A target
    #: that reads its own candidates by age (the deal) counts from it too.
    window_since: Any = None
    #: ``twins()``: ``(record_kind, record_id)`` of each record that the same
    #: answers reached from this form within the window, newest first (task
    #: 5569). It needs no match of the person. The record can be gone now, so
    #: the target checks it. None means no twin check.
    twins: Callable[[], Awaitable[Sequence[tuple[str, str]]]] | None = None
    #: The line for the first task when the place that the form names for this
    #: answer is gone (WF-2b). ``broken`` is True then too.
    place_note: str | None = None
    #: What the post says of where the person came from (CRX 2a,
    #: ``routes/crm/touch.py``), or None for an org off ``CRM_TOUCH_ORGS``.
    touch: Mapping[str, Any] | None = None
    #: CRX 10b: ``owner_reason()``, why a rule of the lead list gave the last
    #: ``owner(True)`` its member ("Rule 1: source Expo"), or None. None, or a
    #: None answer, writes no reason, so the row is as before.
    owner_reason: Callable[[], str | None] | None = None


_TARGETS: dict[str, FormTarget] = {}


def register_target(target: FormTarget) -> None:
    """Register one target. A second target with the same id raises."""
    if not _TARGET_ID_RE.match(target.target_id):
        raise ValueError(f"bad form target id {target.target_id!r}")
    if target.target_id in _TARGETS:
        raise ValueError(f"form target {target.target_id!r} is already registered")
    _TARGETS[target.target_id] = target


def target_for(target_id: str) -> FormTarget | None:
    """The target of *target_id*, or None."""
    return _TARGETS.get(target_id) if isinstance(target_id, str) else None


def targets() -> tuple[FormTarget, ...]:
    """Each registered target, in the order of registration."""
    return tuple(_TARGETS.values())


# ── The targets that an org makes (WF-2c) ───────────────────────────────────


@dataclass(frozen=True, slots=True)
class TargetSource:
    """The targets that an org makes for itself. Each call reads in the bound
    session of its caller, so RLS binds it, and it writes nothing."""

    #: True for a target id of this source, by its shape.
    owns: Callable[[object], bool]
    #: The target, or None when the bound org has no such target now.
    find: Callable[[Any, str], Awaitable[FormTarget | None]]
    #: Each target of the bound org, in the order of the picker.
    every: Callable[[Any], Awaitable[Sequence[FormTarget]]]
    #: The target of a POST whose own target is gone: it keeps the person.
    lost: Callable[[str], FormTarget]


_SOURCES: list[TargetSource] = []


def register_source(source: TargetSource) -> None:
    """Register one source, once."""
    if source not in _SOURCES:
        _SOURCES.append(source)


async def resolve_target(db: Any, target_id: str) -> FormTarget | None:
    """The target of *target_id* in the bound org, for a save or a publish, or
    None. A registered target runs no statement."""
    found = target_for(target_id)
    if found is not None:
        return found
    for source in _SOURCES:
        if source.owns(target_id):
            return await source.find(db, target_id)
    return None


async def org_targets(db: Any) -> list[FormTarget]:
    """Each registered target, and then each target of the bound org."""
    out = list(targets())
    for source in _SOURCES:
        out += await source.every(db)
    return out


async def _unreadable(*_args: Any) -> Any:
    raise RuntimeError("the form target did not load")


async def post_target(db: Any, target_id: str) -> FormTarget | None:
    """The target of *target_id* for the write of one POST. It never raises.

    The read of a source runs in its own savepoint, so a failed read never
    breaks the transaction that stores the answer. A target that is gone gives
    the ``lost`` one of its source. A read that failed gives a target whose
    ``create`` raises, so the post is ``failed`` and the retry job tries again.
    None is an id that no source knows."""
    found = target_for(target_id)
    if found is not None:
        return found
    for source in _SOURCES:
        if not source.owns(target_id):
            continue
        try:
            async with db.begin_nested():
                found = await source.find(db, target_id)
        except Exception as exc:
            _log.warning("form_targets.read_failed", error_class=type(exc).__name__)
            return FormTarget(target_id=target_id, label="", fields=_unreadable,
                              dedupe_keys=(), create=_unreadable)
        return found or source.lost(target_id)
    return None


__all__ = [
    "FORM_TYPE",
    "FORM_TYPES",
    "OUTCOMES",
    "STUDIO_TYPE",
    "FieldsReader",
    "FormTarget",
    "Made",
    "SubmitContext",
    "TargetField",
    "TargetSource",
    "form_type",
    "org_targets",
    "post_target",
    "register_source",
    "register_target",
    "resolve_target",
    "studio_type",
    "target_for",
    "targets",
]
