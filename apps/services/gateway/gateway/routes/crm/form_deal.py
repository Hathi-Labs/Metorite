"""CRM · the ``create`` of the ``deal`` form target (CRM-FORMS S7, task 4940).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms" and its
"S7 build notes" (B1 to B10), which win where they differ. The registry is
``gateway/form_targets.py``. The submit pipeline is
``routes/crm/public_form.py``. ``routes/crm/form_targets.py`` builds ``DEAL``
with :func:`create_deal_from_form`. No migration.

**Find or make** (:func:`create_deal_from_form`), inside the savepoint of the
pipeline:

1. The locks of the lead target (``form_lead.lock_key``): the org plus the
   email key, then the org plus the phone key. So a lead post and a deal post
   of one person run one after the other (B6).
2. The contact. The lower-case email first, then the phone key against
   ``phone`` and ``mobile``, newest first. A matched contact never changes. A
   lead is never converted or changed, and the deal names no ``lead_id``. An
   open lead that matches the person is named in the task body.
3. A duplicate (B7). For a matched contact, each deal linked to it that a
   form made within the duplicate window goes to ``recent("deal", id)``. A
   hit is ``duplicate``, and nothing is written. The window counts from
   ``ctx.window_since`` when a retry sets it (UX-1b), else from now.
4. The company (B6). The text of ``company.name`` finds the company with the
   same ``lower(btrim(name))``, oldest first, under an advisory lock on the
   org plus that name. With none, a new company. With no company text, the
   company of the matched contact, or none.
5. The deal, in the stage of the form (B4). A stage that is gone or closed
   gives the start stage of the form's pipeline. A pipeline that is gone gives
   the start stage of the default deal pipeline. Each of these is
   ``needs_fix``, and the task says to change the form (B5, WF-2a). The
   stage is the one that ``form_routing.place_for`` picked for the post.
6. ``core.link_deal_contact(is_primary=True)``, then one task on the deal.

**The outcome.** ``needs_fix`` for a broken mapping or a stage of B4, else
``linked`` when the contact existed, else ``created``. The record is the deal.

**The owner** (B8). The deal takes the owner of the form rule, and a round
robin moves once for each new deal. A matched contact keeps its owner. A new
contact and a new company take the deal owner. The task goes to the deal
owner, due today at 00:00 UTC. With no owner, no task.

**The values** (B9). The deal name is ``deal.name``, else the company name,
else the contact name, else the phone or the email. The win chance is
``core.entry_probability``. Each new record has ``source='form'``. The
currency is ``currency.DEFAULT_CURRENCY``, because the app holds no org
currency. ``field_studio.custom_for_create(system=True)`` runs for the deal,
the contact and the company.

**A failed write** (B10). A minimal write in a new savepoint: the contact,
the deal with every answer in ``description``, and the task, with no company
and no custom values. The outcome is ``needs_fix``. If that fails too, the
error goes up, and the pipeline stores the submission as ``failed``.

**The twin of a minimal write** (task 5569, ``form_lead.minimal_twin``).
Before the contact match of the minimal write, a deal that a form made in the
window, that the same answers reached from this form, gives ``duplicate``.
Nothing is written. A failed check never stops the minimal write.

Each write goes through ``core.insert_row`` (the Mirror guard of the bound
org). Each statement runs in the session of the pipeline, which the door bound
to the org of the token row (R5). ``create_record`` is not used: it opens its
own session and takes a member. Fence: ``tests/unit/test_crm_public_form_deal.py``
(R8).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from acb_common import get_logger
from gateway.form_targets import Made, SubmitContext
from gateway.routes.crm import touch
from gateway.routes.crm.core import (
    CLOSING_TYPES,
    DEALS,
    default_pipeline_id,
    entry_probability,
    hold_deal_place,
    insert_row,
    link_deal_contact,
    load_pipeline_start_status,
    now,
)
from gateway.routes.crm.currency import DEFAULT_CURRENCY
from gateway.routes.crm.field_studio import custom_for_create
from gateway.routes.crm.form_lead import (
    DESCRIPTION_MAX,
    FORM_ACTOR,
    add_activity,
    lock_key,
    minimal_twin,
    phone_key,
    task_subject,
    today_utc,
)
from gateway.routes.crm.pipeline import ORIGIN_LIVE, record_entry
from gateway.studio import objects_store
from sqlalchemy import text

_log = get_logger("gateway.crm.form_deal")

#: The status table of a deal.
STATUS_TABLE = "crm_deal_statuses"

#: The contact fields of the target (``form_targets.DEAL_COLUMNS``).
CONTACT_KEYS: tuple[str, ...] = ("first_name", "last_name", "email", "phone", "mobile", "title")
#: The deal fields of the target that are columns.
DEAL_KEYS: tuple[str, ...] = ("name", "amount", "expected_close_date", "description")

#: The window of a duplicate, in minutes. It equals
#: ``public_form.DUPLICATE_MINUTES`` (a test holds the two equal).
DUPLICATE_MINUTES = 10

_CONTACT_BY_EMAIL_SQL = (
    "SELECT id, owner_email, company_id FROM crm_contacts WHERE lower(email) = :e "
    "ORDER BY created_at DESC, id DESC LIMIT 1"
)
_CONTACT_BY_PHONE_SQL = (
    "SELECT id, owner_email, company_id FROM crm_contacts WHERE ("
    "right(regexp_replace(COALESCE(phone, ''), '[^0-9]', '', 'g'), 10) = :k "
    "OR right(regexp_replace(COALESCE(mobile, ''), '[^0-9]', '', 'g'), 10) = :k) "
    "ORDER BY created_at DESC, id DESC LIMIT 1"
)
_LEAD_BY_EMAIL_SQL = (
    "SELECT id, lead_name FROM crm_leads WHERE lower(email) = :e "
    "AND converted_at IS NULL AND converted_deal_id IS NULL "
    "ORDER BY created_at DESC, id DESC LIMIT 1"
)
_LEAD_BY_PHONE_SQL = (
    "SELECT id, lead_name FROM crm_leads WHERE converted_at IS NULL "
    "AND converted_deal_id IS NULL AND ("
    "right(regexp_replace(COALESCE(phone, ''), '[^0-9]', '', 'g'), 10) = :k "
    "OR right(regexp_replace(COALESCE(mobile, ''), '[^0-9]', '', 'g'), 10) = :k) "
    "ORDER BY created_at DESC, id DESC LIMIT 1"
)
_LINKED_DEALS_SQL = (
    "SELECT d.id FROM crm_deals d JOIN crm_deal_contacts dc ON dc.deal_id = d.id "
    "WHERE dc.contact_id = CAST(:c AS uuid) AND d.source = 'form' "
    "AND d.created_at > COALESCE(CAST(:since AS timestamptz), now()) "
    f"- interval '{DUPLICATE_MINUTES} minutes' "
    "ORDER BY d.created_at DESC, d.id DESC LIMIT 50"
)
#: The deal of a twin that still counts in a minimal write: a form deal of
#: the age that :data:`_LINKED_DEALS_SQL` reads.
_TWIN_SQL: dict[str, str] = {
    "deal": (
        "SELECT 1 FROM crm_deals WHERE id = CAST(:r AS uuid) AND source = 'form' "
        "AND created_at > COALESCE(CAST(:since AS timestamptz), now()) "
        f"- interval '{DUPLICATE_MINUTES} minutes'"
    ),
}
_COMPANY_SQL = (
    "SELECT id FROM crm_companies WHERE lower(btrim(name)) = :n "
    "ORDER BY created_at, id LIMIT 1"
)
_PIPELINE_SQL = "SELECT 1 FROM crm_pipelines WHERE id = CAST(:p AS uuid) AND kind = 'deal'"
_STAGE_SQL = (
    "SELECT s.* FROM crm_deal_statuses s JOIN crm_pipeline_stages ps ON ps.status_id = s.id "
    "WHERE ps.pipeline_id = CAST(:p AS uuid) AND s.id = CAST(:s AS uuid)"
)
_STAGE_NAME_SQL = "SELECT name FROM crm_deal_statuses WHERE id = CAST(:s AS uuid)"


@dataclass(frozen=True, slots=True)
class Place:
    """Where a new deal starts. ``fix`` is the line of the task when the
    stage of the form is gone or closed, or its pipeline is gone (B4, B5)."""

    pipeline_id: str | None
    status: Any
    fix: str | None = None


@dataclass(frozen=True, slots=True)
class Contact:
    """A matched contact, or None for a new one."""

    id: str
    owner_email: str | None
    company_id: str | None


def _split(values: dict[str, Any]) -> tuple[dict[str, Any], str | None, dict[str, Any], dict[str, Any]]:
    """``(contact, company name, deal, deal custom)`` of the mapped answers."""
    contact: dict[str, Any] = {}
    deal: dict[str, Any] = {}
    custom: dict[str, Any] = {}
    company: str | None = None
    for key, value in values.items():
        if key.startswith("deal.custom."):
            custom[key.removeprefix("deal.custom.")] = value
        elif key.startswith("deal.") and key.removeprefix("deal.") in DEAL_KEYS:
            deal[key.removeprefix("deal.")] = value
        elif key.startswith("contact.") and key.removeprefix("contact.") in CONTACT_KEYS:
            contact[key.removeprefix("contact.")] = value
        elif key == "company.name" and isinstance(value, str) and value.strip():
            company = value.strip()
    if isinstance(contact.get("email"), str):
        contact["email"] = contact["email"].strip().lower()
    contact = {k: v for k, v in contact.items() if v not in (None, "")}
    deal = {k: v for k, v in deal.items() if v not in (None, "")}
    return contact, company, deal, custom


def _contact_name(contact: dict[str, Any]) -> str:
    return " ".join(str(contact[k]).strip() for k in ("first_name", "last_name")
                    if str(contact.get(k) or "").strip())


def deal_name(deal: dict[str, Any], company: str | None, contact: dict[str, Any]) -> str:
    """``deal.name``, else the company, else the contact name, else the phone
    or the email (B9). Never empty: the column is NOT NULL."""
    for value in (deal.get("name"), company, _contact_name(contact),
                  contact.get("phone"), contact.get("mobile"), contact.get("email")):
        if str(value or "").strip():
            return str(value).strip()[:200]
    return "Form submission"


def contact_row(contact: dict[str, Any]) -> dict[str, Any]:
    """The columns of a new contact. ``first_name`` is NOT NULL, so a post
    with no first name takes the last name, else the email or the phone."""
    row = {k: v for k, v in contact.items() if k in CONTACT_KEYS}
    if not str(row.get("first_name") or "").strip():
        if str(row.get("last_name") or "").strip():
            row["first_name"] = row.pop("last_name")
        else:
            row["first_name"] = str(row.get("email") or row.get("phone") or row.get("mobile")
                                    or "Form visitor")
    return row


async def find_contact(db: Any, email: str | None, phone: str | None) -> Contact | None:
    """The contact a post names: the email first, then the phone key, newest
    first. Leads are not searched (B6)."""
    for sql, params, given in ((_CONTACT_BY_EMAIL_SQL, {"e": email}, email),
                               (_CONTACT_BY_PHONE_SQL, {"k": phone}, phone)):
        if not given:
            continue
        row = (await db.execute(text(sql), params)).first()
        if row is not None:
            return Contact(str(row.id), row.owner_email,
                           str(row.company_id) if row.company_id else None)
    return None


async def open_lead_line(db: Any, email: str | None, phone: str | None) -> str | None:
    """A line that names an open lead of the same person, or None. The lead
    does not change (B6)."""
    for sql, params, given in ((_LEAD_BY_EMAIL_SQL, {"e": email}, email),
                               (_LEAD_BY_PHONE_SQL, {"k": phone}, phone)):
        if not given:
            continue
        row = (await db.execute(text(sql), params)).first()
        if row is not None:
            return (f"An open lead matches this person: {row.lead_name} ({row.id}). "
                    "The form did not change it. Convert it by hand if it is the same person.")
    return None


async def deal_place(db: Any, pipeline_id: str | None, stage_id: str | None) -> Place:
    """Where a new deal starts (B4). The stage of the form, in its pipeline,
    when both are there and the stage is open. Else the start stage of the
    form's pipeline, else of the default deal pipeline, with a ``fix`` line."""
    if pipeline_id and (await db.execute(text(_PIPELINE_SQL), {"p": pipeline_id})).first():
        if stage_id:
            stage = (await db.execute(text(_STAGE_SQL), {"p": pipeline_id, "s": stage_id})).first()
            if (
                stage is not None and stage.type not in CLOSING_TYPES
                # CRM-M3c: no removal takes the stage out before the INSERT.
                and await hold_deal_place(db, pipeline_id, stage_id)
            ):
                return Place(pipeline_id, stage)
        start = await load_pipeline_start_status(db, STATUS_TABLE, pipeline_id)
        name = await _stage_name(db, stage_id)
        missing = f"The stage {name} of this form is closed or gone" if name else \
            "The stage of this form is gone"
        return Place(pipeline_id, start, (
            f"{missing}, so the deal starts in {start.name}. "
            "Change the form to pick an open stage."))
    default = await default_pipeline_id(db)
    start = await load_pipeline_start_status(db, STATUS_TABLE, default)
    return Place(default, start, (
        f"The pipeline of this form is gone, so the deal starts in {start.name} of the "
        "default pipeline. Change the form to pick a pipeline and a stage."))


async def _stage_name(db: Any, stage_id: str | None) -> str | None:
    if not stage_id:
        return None
    row = (await db.execute(text(_STAGE_NAME_SQL), {"s": stage_id})).first()
    return str(row.name) if row is not None else None


async def _company(ctx: SubmitContext, name: str, owner: str | None) -> str:
    """The company of *name*: the oldest one with the same trimmed lower-case
    name, else a new one with the deal owner (B6, B8)."""
    # The stored name is cut to 200 letters, so the match key must be cut the
    # same way. A longer text would miss its own row and add a company per post.
    stored = name.strip()[:200].strip()
    key = stored.lower()
    await lock_key(ctx.db, ctx.org, "company", key)
    row = (await ctx.db.execute(text(_COMPANY_SQL), {"n": key})).first()
    if row is not None:
        return str(row.id)
    values: dict[str, Any] = {"name": stored, "source": "form", "owner_email": owner}
    custom = await custom_for_create(ctx.db, "organizations", {}, system=True)
    if custom:
        values["custom"] = custom
    return str((await insert_row(ctx.db, "crm_companies", values)).id)


async def _new_contact(ctx: SubmitContext, contact: dict[str, Any], company_id: str | None,
                       owner: str | None, *, custom: bool) -> str:
    values = contact_row(contact)
    values["source"] = "form"
    values["owner_email"] = owner
    if company_id:
        values["company_id"] = company_id
    if custom:
        checked = await custom_for_create(ctx.db, "contacts", {}, system=True)
        if checked:
            values["custom"] = checked
    return str((await insert_row(ctx.db, "crm_contacts", values)).id)


async def _new_deal(ctx: SubmitContext, place: Place, values: dict[str, Any],
                    custom: dict[str, Any] | None, owner: str | None) -> str:
    row: dict[str, Any] = {**values, "status_id": str(place.status.id), "source": "form",
                           "owner_email": owner, "currency": DEFAULT_CURRENCY}
    if place.pipeline_id:
        row["pipeline_id"] = place.pipeline_id
    row["probability"] = await entry_probability(ctx.db, place.status, place.pipeline_id)
    if place.status.type in CLOSING_TYPES:
        row["closed_at"] = now()
    if ctx.touch is not None:  # CRX 2a: where the deal came from
        row.update(touch.of_new_deal(ctx.touch))
    if custom is not None:
        checked = await custom_for_create(ctx.db, "deals", custom, system=True)
        if checked:
            row["custom"] = checked
    made = await insert_row(ctx.db, "crm_deals", row)
    # CRX 4a: the entry row. A failed one keeps the deal, and a twin makes none.
    await record_entry(ctx.db, DEALS, made, actor=FORM_ACTOR, origin=ORIGIN_LIVE)
    return str(made.id)


async def _task(ctx: SubmitContext, deal_id: str, owner: str | None, *lines: str | None) -> None:
    """The first task on the deal, due today at 00:00 UTC, with the summary
    and each extra line as its body. With no owner, no task."""
    if not owner:
        return
    body = "\n\n".join(x for x in (ctx.summary, *lines) if x)
    await add_activity(ctx.db, ctx.org, kind="task", record_kind="deal", record_id=deal_id,
                       subject=task_subject(ctx.form_name), body=body,
                       created_by=owner, due_at=today_utc(), form_id=ctx.form_id)


async def _lock_person(ctx: SubmitContext, contact: dict[str, Any]) -> tuple[str | None, str | None]:
    email = contact.get("email") or None
    phone = phone_key(contact.get("phone") or contact.get("mobile")) or None
    if email:
        await lock_key(ctx.db, ctx.org, "email", email)
    if phone:
        await lock_key(ctx.db, ctx.org, "phone", phone)
    return email, phone


async def _duplicate(ctx: SubmitContext, contact_id: str) -> str | None:
    """The id of a deal of the contact that the same answers reached from
    this form within the window, or None (B7)."""
    rows = (await ctx.db.execute(text(_LINKED_DEALS_SQL), {
        "c": contact_id, "since": ctx.window_since})).fetchall()
    for row in rows:
        if await ctx.recent("deal", str(row.id)):
            return str(row.id)
    return None


async def _full(ctx: SubmitContext) -> Made:
    """Find the contact, then make the company and the deal with every mapped
    answer. See the module docstring."""
    contact, company, deal, custom = _split(dict(ctx.values))
    email, phone = await _lock_person(ctx, contact)
    match = await find_contact(ctx.db, email, phone)
    if match is not None:
        dup = await _duplicate(ctx, match.id)
        if dup is not None:
            return Made("duplicate", "deal", dup)
    owner = await ctx.owner(True)
    company_id = await _company(ctx, company, owner) if company else (
        match.company_id if match is not None else None)
    contact_id = match.id if match is not None else await _new_contact(
        ctx, contact, company_id, owner, custom=True)
    place = await deal_place(ctx.db, ctx.deal_pipeline_id, ctx.deal_stage_id)
    values = dict(deal)
    values["name"] = deal_name(deal, company, contact)
    if company_id:
        values["company_id"] = company_id
    deal_id = await _new_deal(ctx, place, values, custom, owner)
    await link_deal_contact(ctx.db, deal_id, contact_id, is_primary=True)
    await _task(ctx, deal_id, owner, ctx.place_note, place.fix,
                await open_lead_line(ctx.db, email, phone))
    if ctx.broken or place.fix:
        outcome = "needs_fix"
    else:
        outcome = "linked" if match is not None else "created"
    return Made(outcome, "deal", deal_id, new=True)


async def _minimal(ctx: SubmitContext) -> Made:
    """The contact, a deal with every answer in ``description``, and its task.
    No company and no custom value. The outcome is ``needs_fix`` (B10). A twin
    of the post gives ``duplicate`` instead, before the contact match."""
    contact, _, deal, _ = _split(dict(ctx.values))
    keep = {k: v for k, v in contact.items()
            if k in ("first_name", "last_name", "email", "phone", "mobile") and isinstance(v, str)}
    if keep.get("email") or phone_key(keep.get("phone") or keep.get("mobile")):
        twin = await minimal_twin(ctx, _TWIN_SQL, since=ctx.window_since)
        if twin is not None:
            return twin
    email, phone = await _lock_person(ctx, keep)
    match = await find_contact(ctx.db, email, phone)
    owner = await ctx.owner(True)
    contact_id = match.id if match is not None else await _new_contact(
        ctx, keep, None, owner, custom=False)
    place = await deal_place(ctx.db, ctx.deal_pipeline_id, ctx.deal_stage_id)
    values = {"name": deal_name({"name": deal.get("name")}, None, keep),
              "description": ctx.summary[:DESCRIPTION_MAX]}
    deal_id = await _new_deal(ctx, place, values, None, owner)
    await link_deal_contact(ctx.db, deal_id, contact_id, is_primary=True)
    await _task(ctx, deal_id, owner, ctx.place_note, place.fix)
    return Made("needs_fix", "deal", deal_id, new=True)


async def create_deal_from_form(ctx: SubmitContext) -> Made:
    """Find or make the contact, the company and the deal of one post. See the
    module docstring."""
    try:
        async with ctx.db.begin_nested():
            return await _full(ctx)
    except objects_store.StoreBusy:
        raise  # a lock that stays busy: the post is ``failed`` and the retry runs it again
    except Exception as exc:  # the minimal deal keeps the answers
        _log.warning("crm.form_deal.full_write_failed", form_id=ctx.form_id,
                     error_class=type(exc).__name__)
    async with ctx.db.begin_nested():
        return await _minimal(ctx)


__all__ = [
    "CONTACT_KEYS",
    "DEAL_KEYS",
    "DUPLICATE_MINUTES",
    "Contact",
    "Place",
    "contact_row",
    "create_deal_from_form",
    "deal_name",
    "deal_place",
    "find_contact",
    "open_lead_line",
]
