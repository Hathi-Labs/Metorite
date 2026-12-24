"""CRM · the two form targets of CRM-M10: ``lead`` and ``deal`` (CRM-FORMS S2).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms" (the
second amendment, rule 1, and ``FormIn``) and its "S2 build notes". The
registry is ``gateway/form_targets.py``. This module registers the two CRM
targets when ``routes/crm/forms.py`` imports it.

**The lead target.** A ``field_key`` is a column of the lead, such as
``email``, or ``custom.<key>`` for a custom field of ``crm_field_defs``. A
system row of ``crm_field_defs`` (``is_system``) overlays the label and the
"required" mark of its fixed column (CRM-C4a).

**The deal target.** A ``field_key`` names the record first:
``contact.email``, ``company.name``, ``deal.amount``, ``deal.custom.<key>``.
A contact needs a first name, so ``contact.first_name`` is required.

**What a custom field takes.** A custom field of a type in
:data:`CUSTOM_TYPES` takes the form types beside it. A multi-select and a
lookup take no form field, so they are not in the list.

**The picklist** (FX-6, CRM-M10-UX-1d). A custom field of the type
``select`` carries the ``choices`` of its active options
(``field_studio.option_choices``). No fixed column of a target has a
picklist, so ``industry`` and ``lead_source`` take any text.

S2 registers ``fields`` and ``dedupe_keys``. S3 (task 4937) gives ``lead``
its ``create`` (``routes/crm/form_lead.py``). S7 (task 4940) gives ``deal``
its ``create`` (``routes/crm/form_deal.py``). ``FormTarget`` is frozen, so
each ``create`` is set where its target is built. Both are ``publish_ready``.

**The publish rule of a deal** (S7 build notes, B3). A deal form needs a
required form field mapped to one of :data:`DEAL_NAME_KEYS`, so each post
names the contact by an email or a phone. ``contact.first_name`` stays a
required field of the target. Publish also needs the pipeline and an open
stage (``routes/crm/forms.py``, B2).

**The publish rule of a lead** (S3 build notes). A lead form needs a
required form field mapped to one of :data:`LEAD_NAME_KEYS`, so each post
gives the lead a name, an email or a phone. :data:`LEAD_NAME_KEYS` is the
``name_keys`` of ``LEAD``. Publish, resume and an edit of a live or paused
form give 422 ``required_unmapped`` without one.

Each read names a native entity in its SQL (``entity = 'lead'``), so the
Salesforce copy never reaches it (``test_salesforce_mirror_fence.py``).
A retired field is not a target field. Fence: ``tests/unit/test_crm_forms.py``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from gateway import form_targets
from gateway.form_targets import FormTarget, TargetField
from gateway.routes.crm import places
from gateway.routes.crm.field_studio import CustomField, option_choices
from gateway.routes.crm.form_deal import create_deal_from_form
from gateway.routes.crm.form_lead import create_lead
from sqlalchemy import text

#: The form types that a text column takes.
_TEXT = ("text", "select")

#: The fixed lead columns that a form may fill, as ``(key, label, types)``.
LEAD_COLUMNS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("first_name", "First name", _TEXT),
    ("last_name", "Last name", _TEXT),
    ("email", "Email", ("email",)),
    ("phone", "Phone", ("phone",)),
    ("mobile", "Mobile", ("phone",)),
    ("organization_name", "Company", _TEXT),
    ("website", "Website", ("text",)),
    # CRX 11b-1: fills the place of the lead. On ``CRM_PLACES_ORGS`` only.
    ("pin", "PIN code", _TEXT),
    ("industry", "Industry", _TEXT),
    ("no_of_employees", "Employees", ("number",)),
    ("annual_revenue", "Annual revenue", ("number",)),
    ("lead_source", "Lead source", _TEXT),
    ("description", "Description", ("textarea", "text", "select", "multiselect")),
)

#: The fixed fields of the deal target, as ``(key, label, types, required)``.
DEAL_COLUMNS: tuple[tuple[str, str, tuple[str, ...], bool], ...] = (
    ("contact.first_name", "First name", _TEXT, True),
    ("contact.last_name", "Last name", _TEXT, False),
    ("contact.email", "Email", ("email",), False),
    ("contact.phone", "Phone", ("phone",), False),
    ("contact.mobile", "Mobile", ("phone",), False),
    ("contact.title", "Job title", _TEXT, False),
    ("company.name", "Company", _TEXT, False),
    ("deal.name", "Deal name", _TEXT, False),
    ("deal.amount", "Amount", ("number",), False),
    ("deal.expected_close_date", "Expected close date", ("date",), False),
    ("deal.description", "Description", ("textarea", "text", "select", "multiselect"), False),
)

#: The type of a CRM custom field (``field_studio.FIELD_TYPES``) → the form
#: types that it takes.
CUSTOM_TYPES: dict[str, tuple[str, ...]] = {
    "text": _TEXT,
    # WF-3d: choose many is saved as text, and it can be long. A rating is a number.
    "textarea": ("textarea", "text", "select", "multiselect"),
    "number": ("number", "rating"),
    "decimal": ("number", "rating"),
    "percent": ("number",),
    "currency": ("number",),
    "date": ("date",),
    "boolean": ("checkbox",),
    "email": ("email",),
    "phone": ("phone",),
    "url": ("text",),
    "select": ("select",),
}

#: The field rows of one native entity. One literal for each entity, so
#: each read names its entity (the Salesforce fence).
_DEFS_SQL: dict[str, str] = {
    "lead": (
        "SELECT key, label, type, options, required, is_system FROM crm_field_defs "
        "WHERE entity = 'lead' AND retired_at IS NULL ORDER BY position, key"
    ),
    "deal": (
        "SELECT key, label, type, options, required, is_system FROM crm_field_defs "
        "WHERE entity = 'deal' AND retired_at IS NULL ORDER BY position, key"
    ),
}

LEAD_DEDUPE: tuple[str, ...] = ("email", "phone", "mobile")

#: The lead fields that give a lead its name, email or phone. A lead form
#: needs a required form field mapped to one of them (S3 publish rule).
LEAD_NAME_KEYS: tuple[str, ...] = ("first_name", "last_name", "email", "phone", "mobile")
DEAL_DEDUPE: tuple[str, ...] = ("contact.email", "contact.phone", "contact.mobile")

#: The deal fields that name the contact. A deal form needs a required form
#: field mapped to one of them (S7, B3).
DEAL_NAME_KEYS: tuple[str, ...] = ("contact.email", "contact.phone", "contact.mobile")


async def _defs(db: Any, entity: str) -> list[Any]:
    return list((await db.execute(text(_DEFS_SQL[entity]))).fetchall())


def _fields(fixed: Sequence[tuple[str, str, tuple[str, ...], bool]],
            rows: Sequence[Any], *, fixed_prefix: str, custom_prefix: str) -> list[TargetField]:
    """The fixed fields with the overlay of each system row, then each custom
    field whose type takes a form field."""
    overlay = {
        f"{fixed_prefix}{r.key}": r for r in rows if bool(getattr(r, "is_system", False))
    }
    out: list[TargetField] = []
    for key, label, types, required in fixed:
        row = overlay.get(key)
        out.append(TargetField(
            field_key=key,
            label=str(getattr(row, "label", "") or label) if row is not None else label,
            types=types,
            required=required or bool(row is not None and getattr(row, "required", False)),
        ))
    for r in rows:
        if bool(getattr(r, "is_system", False)):
            continue
        types = CUSTOM_TYPES.get(str(getattr(r, "type", "") or ""))
        if not types:
            continue
        out.append(TargetField(
            field_key=f"{custom_prefix}{r.key}", label=str(r.label or r.key),
            types=types, required=bool(getattr(r, "required", False)),
            choices=(option_choices(CustomField.from_row(r).options)
                     if r.type == "select" else None),
        ))
    return out


async def lead_fields(db: Any) -> list[TargetField]:
    """The fields of the lead target, in the bound org. ``pin`` is one of them
    for an org with places only (``places.on_for_form``)."""
    pins = await places.on_for_form(db)
    fixed = [(k, label, t, False) for k, label, t in LEAD_COLUMNS if pins or k != "pin"]
    return _fields(fixed, await _defs(db, "lead"), fixed_prefix="", custom_prefix="custom.")


async def deal_fields(db: Any) -> list[TargetField]:
    """The fields of the deal target, in the bound org."""
    return _fields(DEAL_COLUMNS, await _defs(db, "deal"),
                   fixed_prefix="deal.", custom_prefix="deal.custom.")


LEAD = FormTarget(target_id="lead", label="Lead", fields=lead_fields,
                  dedupe_keys=LEAD_DEDUPE, create=create_lead, publish_ready=True,
                  name_keys=LEAD_NAME_KEYS)
DEAL = FormTarget(target_id="deal", label="Deal", fields=deal_fields,
                  dedupe_keys=DEAL_DEDUPE, create=create_deal_from_form, publish_ready=True,
                  name_keys=DEAL_NAME_KEYS)


def register() -> None:
    """Register ``lead`` and ``deal`` once. A second call does nothing."""
    for target in (LEAD, DEAL):
        if form_targets.target_for(target.target_id) is None:
            form_targets.register_target(target)


register()
