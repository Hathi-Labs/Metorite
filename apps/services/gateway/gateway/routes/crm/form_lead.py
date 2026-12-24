"""CRM · the ``create`` of the ``lead`` form target (CRM-FORMS S3, task 4937).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms" and its
"S3 build notes": "Dedupe", "Failed write", "Owner and first task" and
"Lead write". The registry is ``gateway/form_targets.py``. The submit
pipeline is ``routes/crm/public_form.py``. ``routes/crm/form_targets.py``
builds ``LEAD`` with :func:`create_lead`.

**Find or make** (:func:`create_lead`), inside the savepoint of the pipeline:

1. The locks. ``pg_advisory_xact_lock`` on the org plus the email key, then
   on the org plus the phone key, in that order. So two posts at the same
   time with one new email make one lead.
2. The match. The lower-case email first, then the phone key against
   ``phone`` and ``mobile``. Leads that are not converted first, then
   contacts, newest first. The phone key is the last 10 digits of a number
   with 10 digits or more, else all its digits (a recorded risk, FX-80).
3. A match whose same answers came from the same form within 10 minutes:
   ``duplicate``, and nothing is written here. Another match: ``linked``. A
   note and a task go on the match, and no field of the match changes
   (FX-67). In an org on ``CRM_TOUCH_ORGS``, ``latest_touch`` of a matched
   lead moves (CRX 2a, ``touch.py``). The task goes to the active owner of
   the match first.
4. No match: ``created``. One new lead (``source='form'``) and its first
   task. A mapping that the target no longer has gives ``needs_fix``, and
   its answer stays on the submission only (FX-7).

**A failed write** (:func:`_full` raises). A minimal lead in a new savepoint:
the name, the email, the phone, and every answer in ``description``, with
its task. The outcome is ``needs_fix``. If that fails too, the error goes up,
and the pipeline stores the submission as ``failed``.

**The twin of a minimal write** (:func:`minimal_twin`, task 5569). Before the
minimal lead, ``ctx.twins`` names the records that the same answers reached
from this form in the window. A lead that is not converted, or a contact, that
still exists gives ``duplicate``, and nothing is written. The check runs in its
own savepoint. When it fails, the minimal lead goes in. A post with no email
and no phone has no check, because the full write never calls it a twin.

**The lead.** ``core.insert_row`` (the one write path, with the Mirror guard
of the bound org), ``core.compute_lead_name`` and
``field_studio.custom_for_create(system=True)``. A post with a phone and no
name, company or email takes the phone as the lead name. The lead takes the
pipeline of the post (``form_routing.place_for``) and its first open status by
position from ``crm_lead_pipeline_stages``. A deleted or empty pipeline gives no pipeline
and the default status (``core.load_default_status``). ``create_record`` is
not used: it opens its own session and takes a member.

**The first task.** ``type='task'``, ``created_by`` the owner in lower case
(My Day reads ``lower(created_by)``), ``due_at`` today at 00:00 UTC. With no
owner, no task.

Each statement runs in the session of the pipeline, which the door bound to
the org of the token row (R5). Fences: ``tests/unit/test_crm_public_form.py``
and ``tests/unit/test_crm_public_form_r8.py`` (R8).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger
from gateway.form_targets import Made, SubmitContext
from gateway.routes.crm import places, touch
from gateway.routes.crm.core import (
    LEADS,
    assert_writable,
    bump_last_activity,
    compute_lead_name,
    insert_row,
    load_default_status,
)
from gateway.routes.crm.field_studio import custom_for_create
from gateway.routes.crm.pipeline import ORIGIN_LIVE, record_entry
from gateway.studio import objects_store
from sqlalchemy import text

_log = get_logger("gateway.crm.form_lead")

#: The fixed lead columns that a form may fill (``form_targets.LEAD_COLUMNS``).
LEAD_COLUMN_KEYS: frozenset[str] = frozenset({
    "first_name", "last_name", "email", "phone", "mobile", "organization_name",
    "website", "industry", "no_of_employees", "annual_revenue", "lead_source",
    "description",
    # CRX 11b-1: offered on ``CRM_PLACES_ORGS`` only (``form_targets.lead_fields``).
    "pin",
})

#: The writer of what a form made with no member behind it.
FORM_ACTOR = "system:form"

#: The longest ``description`` of a minimal lead.
DESCRIPTION_MAX = 8000

_DIGITS = re.compile(r"\D")

#: The record of a twin that still counts, by kind: the records that
#: :func:`find_match` reads.
_TWIN_SQL: dict[str, str] = {
    "lead": "SELECT 1 FROM crm_leads WHERE id = CAST(:r AS uuid) AND converted_at IS NULL "
            "AND converted_deal_id IS NULL",
    "contact": "SELECT 1 FROM crm_contacts WHERE id = CAST(:r AS uuid)",
}

_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"

_LEAD_BY_EMAIL_SQL = (
    "SELECT id, owner_email FROM crm_leads WHERE lower(email) = :e "
    "AND converted_at IS NULL AND converted_deal_id IS NULL "
    "ORDER BY created_at DESC, id DESC LIMIT 1"
)
_CONTACT_BY_EMAIL_SQL = (
    "SELECT id, owner_email FROM crm_contacts WHERE lower(email) = :e "
    "ORDER BY created_at DESC, id DESC LIMIT 1"
)
_LEAD_BY_PHONE_SQL = (
    "SELECT id, owner_email FROM crm_leads WHERE converted_at IS NULL "
    "AND converted_deal_id IS NULL AND ("
    "right(regexp_replace(COALESCE(phone, ''), '[^0-9]', '', 'g'), 10) = :k "
    "OR right(regexp_replace(COALESCE(mobile, ''), '[^0-9]', '', 'g'), 10) = :k) "
    "ORDER BY created_at DESC, id DESC LIMIT 1"
)
_CONTACT_BY_PHONE_SQL = (
    "SELECT id, owner_email FROM crm_contacts WHERE ("
    "right(regexp_replace(COALESCE(phone, ''), '[^0-9]', '', 'g'), 10) = :k "
    "OR right(regexp_replace(COALESCE(mobile, ''), '[^0-9]', '', 'g'), 10) = :k) "
    "ORDER BY created_at DESC, id DESC LIMIT 1"
)

_LEAD_PIPELINE_SQL = "SELECT 1 FROM crm_pipelines WHERE id = CAST(:p AS uuid) AND kind = 'lead'"
_FIRST_OPEN_STATUS_SQL = (
    "SELECT s.id FROM crm_lead_statuses s "
    "JOIN crm_lead_pipeline_stages ps ON ps.status_id = s.id "
    "WHERE ps.pipeline_id = CAST(:p AS uuid) AND s.type IN ('open', 'ongoing') "
    "ORDER BY ps.position, s.position, s.name LIMIT 1"
)

_ACTIVITY_SQL = (
    "INSERT INTO crm_activities (type, subject, body, due_at, lead_id, contact_id, deal_id, "
    "created_by, meta) VALUES (:type, :subject, :body, :due_at, CAST(:lead AS uuid), "
    "CAST(:contact AS uuid), CAST(:deal AS uuid), :created_by, CAST(:meta AS jsonb)) RETURNING id"
)

#: The record table of each record kind that a form activity goes on. The
#: deal target (S7, ``form_deal.py``) puts its task on the deal.
_KINDS: dict[str, str] = {"lead": "crm_leads", "contact": "crm_contacts", "deal": "crm_deals"}


def phone_key(value: Any) -> str:
    """The dedupe key of a phone: the last 10 digits, or all digits of a
    shorter number. Empty for no digits."""
    digits = _DIGITS.sub("", str(value or ""))
    return digits[-10:]


def today_utc() -> datetime:
    """Today at 00:00 UTC, the due time of a first task."""
    now = datetime.now(UTC)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


#: The longest wait of a post for a lock, in milliseconds (the form row and a
#: person). A visitor holds a connection of the gateway for the whole wait.
ROW_WAIT_MS = 1_000


async def lock_key(db: Any, org: str, kind: str, key: str) -> None:
    """``pg_advisory_xact_lock`` on the org, a kind and a key. The lead target
    and the deal target take the same ``email`` and ``phone`` keys, so a lead
    post and a deal post of one person run one after the other (S7, B6).
    The wait has a bound (:data:`ROW_WAIT_MS`). Past it, ``StoreBusy``, and the
    ``create`` of the post fails, so the retry job runs it again."""
    async with objects_store.bounded_wait(db, ROW_WAIT_MS):
        await db.execute(text(_LOCK_SQL), {"k": f"crm-form:{org}:{kind}:{key}"})


async def find_match(db: Any, email: str | None, phone: str | None) -> tuple[str, str, str | None] | None:
    """``(kind, id, owner_email)`` of the person a post names, or None.

    The email first, then the phone key. Leads that are not converted, then
    contacts, newest first."""
    if email:
        for kind, sql in (("lead", _LEAD_BY_EMAIL_SQL), ("contact", _CONTACT_BY_EMAIL_SQL)):
            row = (await db.execute(text(sql), {"e": email})).first()
            if row is not None:
                return kind, str(row.id), row.owner_email
    if phone:
        for kind, sql in (("lead", _LEAD_BY_PHONE_SQL), ("contact", _CONTACT_BY_PHONE_SQL)):
            row = (await db.execute(text(sql), {"k": phone})).first()
            if row is not None:
                return kind, str(row.id), row.owner_email
    return None


async def add_activity(db: Any, org: str, *, kind: str, record_kind: str, record_id: str,
                       subject: str, body: str, created_by: str, due_at: datetime | None,
                       form_id: str) -> str:
    """One note or task on a lead, a contact or a deal. ``meta`` names the
    form, so a reader can tell a form activity (FX-62)."""
    import json

    values = {
        "type": kind, "subject": subject, "body": body, "due_at": due_at,
        "lead": record_id if record_kind == "lead" else None,
        "contact": record_id if record_kind == "contact" else None,
        "deal": record_id if record_kind == "deal" else None,
        "created_by": created_by.strip().lower(),
        "meta": json.dumps({"source": "form", "form_id": form_id}),
    }
    await assert_writable(db, org, "crm_activities", values, creating=True)
    activity_id = (await db.execute(text(_ACTIVITY_SQL), values)).scalar_one()
    await bump_last_activity(db, _KINDS[record_kind], record_id)
    return str(activity_id)


async def lead_status(db: Any, pipeline_id: str | None) -> tuple[str | None, str]:
    """``(pipeline_id, status_id)`` of a new lead. The first open status of the
    form's lead pipeline by position. A deleted or empty pipeline gives no
    pipeline and the default status."""
    if pipeline_id and (await db.execute(text(_LEAD_PIPELINE_SQL), {"p": pipeline_id})).first():
        row = (await db.execute(text(_FIRST_OPEN_STATUS_SQL), {"p": pipeline_id})).first()
        if row is not None:
            return pipeline_id, str(row.id)
    status = await load_default_status(db, "crm_lead_statuses")
    return None, str(status.id)


def lead_name(values: dict[str, Any]) -> str:
    """``compute_lead_name``, and the phone when the post has no name, no
    company and no email (S3 build notes, "Publish rule")."""
    has_name = any(str(values.get(k) or "").strip()
                   for k in ("first_name", "last_name", "organization_name", "email"))
    phone = str(values.get("phone") or values.get("mobile") or "").strip()
    if not has_name and phone:
        return phone
    return compute_lead_name(values)


def task_subject(form_name: str) -> str:
    return f"Follow up a form submission: {form_name}"[:200]


def note_subject(form_name: str) -> str:
    return f"Form submission: {form_name}"[:200]


async def _insert_lead(ctx: SubmitContext, values: dict[str, Any], custom: dict[str, Any] | None,
                       owner: str | None) -> str:
    pipeline_id, status_id = await lead_status(ctx.db, ctx.pipeline_id)
    row_values: dict[str, Any] = {k: v for k, v in values.items() if v not in (None, "")}
    row_values["lead_name"] = lead_name(row_values)
    # CRX 11b-1: the PIN code fills the place. ``places`` owns the columns.
    pin = row_values.pop("pin", None)
    if pin is not None:
        row_values.update(await places.form_place(ctx.db, pin))
    row_values["status_id"] = status_id
    row_values["source"] = "form"
    row_values["owner_email"] = owner
    # CRX 10b: why a rule of the lead list gave this owner. None writes nothing.
    reason = ctx.owner_reason() if ctx.owner_reason is not None else None
    if reason and owner:
        row_values["owner_reason"] = reason
    if pipeline_id:
        row_values["pipeline_id"] = pipeline_id
    if ctx.touch is not None:
        row_values.update(touch.of_new_lead(ctx.touch, row_values.get("lead_source")))
    checked = await custom_for_create(ctx.db, "leads", custom or {}, system=True)
    if checked:
        row_values["custom"] = checked
    row = await insert_row(ctx.db, "crm_leads", row_values)
    # CRX 4a: the entry row. A failed one keeps the lead, and a twin makes none.
    await record_entry(ctx.db, LEADS, row, actor=FORM_ACTOR, origin=ORIGIN_LIVE)
    return str(row.id)


async def _first_task(ctx: SubmitContext, record_kind: str, record_id: str, owner: str | None,
                      note: str | None = None) -> None:
    if not owner:
        return
    await add_activity(ctx.db, ctx.org, kind="task", record_kind=record_kind, record_id=record_id,
                       subject=task_subject(ctx.form_name),
                       body="\n\n".join(x for x in (ctx.summary, note) if x),
                       created_by=owner, due_at=today_utc(), form_id=ctx.form_id)


def _split(values: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The lead columns and the custom values of the mapped answers."""
    columns: dict[str, Any] = {}
    custom: dict[str, Any] = {}
    for key, value in values.items():
        if key.startswith("custom."):
            custom[key.removeprefix("custom.")] = value
        elif key in LEAD_COLUMN_KEYS:
            columns[key] = value
    if isinstance(columns.get("no_of_employees"), float):
        columns["no_of_employees"] = round(columns["no_of_employees"])
    if isinstance(columns.get("email"), str):
        columns["email"] = columns["email"].strip().lower()
    return columns, custom


async def _full(ctx: SubmitContext) -> Made:
    """Find the person, or make the lead, with every mapped answer."""
    columns, custom = _split(dict(ctx.values))
    email = columns.get("email") or None
    phone = phone_key(columns.get("phone") or columns.get("mobile"))
    if email:
        await lock_key(ctx.db, ctx.org, "email", email)
    if phone:
        await lock_key(ctx.db, ctx.org, "phone", phone)
    match = await find_match(ctx.db, email, phone or None)
    if match is not None:
        kind, record_id, match_owner = match
        if await ctx.recent(kind, record_id):
            return Made("duplicate", kind, record_id)
        owner = match_owner if await ctx.active(match_owner) else await ctx.owner(False)
        if kind == "lead" and ctx.touch is not None:
            await touch.move_latest(ctx.db, record_id, ctx.touch)
        note_by = owner or FORM_ACTOR
        await add_activity(ctx.db, ctx.org, kind="note", record_kind=kind, record_id=record_id,
                           subject=note_subject(ctx.form_name), body=ctx.summary,
                           created_by=note_by, due_at=None, form_id=ctx.form_id)
        await _first_task(ctx, kind, record_id, owner)
        return Made("linked", kind, record_id)
    owner = await ctx.owner(True)
    lead_id = await _insert_lead(ctx, columns, custom, owner)
    await _first_task(ctx, "lead", lead_id, owner, ctx.place_note)
    return Made("needs_fix" if ctx.broken else "created", "lead", lead_id, new=True)


async def minimal_twin(ctx: SubmitContext, live: dict[str, str],
                       **params: Any) -> Made | None:
    """``duplicate`` for the newest twin of the post whose record still
    exists, else None (task 5569). *live* maps each record kind of the target
    to the SQL that finds the record ``:r``.

    It never raises. A minimal write exists so that no lead is lost, so a
    failed check gives None, and its savepoint keeps the transaction usable."""
    if ctx.twins is None:
        return None
    try:
        async with ctx.db.begin_nested():
            for kind, record_id in await ctx.twins():
                sql = live.get(kind)
                if sql and (await ctx.db.execute(
                        text(sql), {"r": record_id, **params})).first() is not None:
                    return Made("duplicate", kind, record_id)
    except Exception as exc:  # the record matters more than the check
        _log.warning("crm.form.twin_check_failed", form_id=ctx.form_id,
                     error_class=type(exc).__name__)
    return None


async def _minimal(ctx: SubmitContext) -> Made:
    """A lead with the name, the email, the phone and every answer in
    ``description``, and its task. The outcome is ``needs_fix``. A twin of the
    post gives ``duplicate`` instead (:func:`minimal_twin`)."""
    columns, _ = _split(dict(ctx.values))
    if columns.get("email") or phone_key(columns.get("phone") or columns.get("mobile")):
        twin = await minimal_twin(ctx, _TWIN_SQL)
        if twin is not None:
            return twin
    keep = {k: columns.get(k) for k in ("first_name", "last_name", "email", "phone", "mobile")
            if isinstance(columns.get(k), str) and columns.get(k)}
    keep["description"] = ctx.summary[:DESCRIPTION_MAX]
    owner = await ctx.owner(True)
    lead_id = await _insert_lead(ctx, keep, None, owner)
    await _first_task(ctx, "lead", lead_id, owner, ctx.place_note)
    return Made("needs_fix", "lead", lead_id, new=True)


async def create_lead(ctx: SubmitContext) -> Made:
    """Find or make the lead of one post. See the module docstring."""
    try:
        async with ctx.db.begin_nested():
            return await _full(ctx)
    except objects_store.StoreBusy:
        raise  # a lock that stays busy: a minimal lead would skip the lock and race
    except Exception as exc:  # the minimal lead keeps the answers
        _log.warning("crm.form_lead.full_write_failed", form_id=ctx.form_id,
                     error_class=type(exc).__name__)
    async with ctx.db.begin_nested():
        return await _minimal(ctx)


__all__ = [
    "FORM_ACTOR",
    "LEAD_COLUMN_KEYS",
    "add_activity",
    "create_lead",
    "find_match",
    "lead_name",
    "lead_status",
    "lock_key",
    "minimal_twin",
    "note_subject",
    "phone_key",
    "task_subject",
    "today_utc",
]
