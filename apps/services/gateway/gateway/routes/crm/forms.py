"""CRM · the web forms of CRM-M10: the store and the member routes (CRM-FORMS S2).

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms" (the
route table, ``FormIn`` and ``Form``), its "S2 build notes", which win where
they differ, and the Forms UX rows FX-1, FX-2, FX-13 to FX-15, FX-42, FX-50,
FX-51 and FX-56. Task 4936, epic 4933. migration 612.

    GET    /crm/forms?status=&cursor=           {items:[FormSummary], next_cursor}
    GET    /crm/forms/targets                   {items:[{target_id,label,fields}]}
    POST   /crm/forms                           201 Form
    GET    /crm/forms/{form_id}                 Form
    PATCH  /crm/forms/{form_id}                 Form (FormIn keys and version)
    POST   /crm/forms/{form_id}/publish         Form
    POST   /crm/forms/{form_id}/pause           Form
    POST   /crm/forms/{form_id}/close           Form
    POST   /crm/forms/{form_id}/rotate-token    {token}
    DELETE /crm/forms/{form_id}                 204
    GET    /crm/forms/{form_id}/submissions     {items:[...], next_cursor}
    GET    /crm/forms/{form_id}/preview         text/html (S3)
    POST   /crm/forms/preview                   text/html of unsaved edits (WF-1a)
    POST   /crm/forms/{form_id}/confirmation-mail/approve   Form (S13b)

S3 (task 4937) adds ``/preview``: the page of ``form_page.render_form`` with
submit off, no script, and a CSP with ``sandbox``. WF-1a (task 5891) adds the
preview of edits that are not saved, and ``routes/crm/form_preview.py`` holds
both. S6 (task 4939) adds
``/embed`` and ``/qr.svg`` in ``routes/crm/form_embed.py``. The hosted page and the submit route are
``routes/crm/public_form.py``.

**The gates, in order.** The CRM router runs the kill switch (404),
``feature:crm`` (403) and the access rule (403). Then the route dependency
``flags.require_crm_forms`` gives 404 to an org off ``CRM_FORMS_ORGS``. It
runs before a body or a query value is read, so a dark org gets 404 for any
request. Publish, pause, close and rotate then need ``admin:access:manage``,
else 403 with the code ``not_crm_admin`` (FX-51). A PATCH or a delete of a
form that is not a draft needs it too, so a rep cannot change what a live
form takes in or where it sends a visitor. Each write then refuses a
Mirror org with 409 ``mirror_mode_create`` (FX-50). ``crm_forms`` is not in
``core.MIRROR_RECORD_TABLES``, so this module reads the mode itself, ``FOR
SHARE``, as ``core.assert_writable`` does. A member with CRM access drafts,
and edits and deletes a draft.

**The states** (S2 build notes). ``draft`` → ``live`` on publish. ``live``
↔ ``paused``. ``live`` or ``paused`` → ``closed``. A form never goes back to
draft. Publish of a live form and pause of a paused form answer 200 with no
change. Each change bumps ``version``.

**The door.** The first publish opens the form's row of ``public_doors``
through ``gateway.public_door.create_door``, and the form keeps the token in
clear text (the token is public, the door keeps the hash). Pause and close
change ``crm_forms.status`` only: the door row stays live, so S3 can show the
paused or closed page. A rotate writes a new hash on the door row, so the old
token gives the flat 404 at once (FX-42). A delete closes the door row. A
change of ``allowed_origins`` writes the form row and the door row in one
transaction. Only ``public_door.py`` runs SQL on ``public_doors``. A door
row that is not there (``public_door.DoorMissing``) is 409 ``door_missing``,
and the transaction rolls back.

**A save.** :func:`check_form` runs each check of a save, in one order, for
the create, the PATCH and the publish: the target, the origins, the redirect,
each field spec (``studio_fields.validate_field_spec``, after the form keys
``placeholder`` and ``maps_to`` leave the spec), each mapping, the pipeline
and stage, and the owner members. ``textarea`` is stored as ``longText``.
A refusal is 422 with a code: ``unknown_target``, ``bad_origin``,
``bad_redirect``, ``invalid_field_spec`` (with ``problems``),
``unknown_field_key``, ``duplicate_mapping`` (FX-2), ``choice_not_in_list``
or ``choice_ambiguous`` (FX-6, each with ``choices``), ``pipeline_not_found``,
``stage_not_in_pipeline``, ``owner_not_member`` or
``privacy_contact_required`` (a ``privacy_contact`` that is not an email
address). Publish adds ``target_not_ready``, ``required_unmapped`` (FX-1)
and ``privacy_contact_required`` for a form with no ``privacy_contact``
(S4, B4). A deal form needs its pipeline (``pipeline_not_found``) and a
stage (``stage_not_in_pipeline``) on publish, and a won or lost stage is
``stage_closed`` (S7, B2). The server never uses the address of a member in its place.

**The consent wording** (S4, task 1439). Each ``Form`` answer carries
``consent_wording`` ``{version, note, notice, box}`` from
``form_consent.wording_out``, for members only. The note "Not read by a
lawyer" shows there and never on the page. The preview shows the notice and,
when it shows, the marketing box. This module writes no consent row.

**The thank-you mail** (S13b, task 5349, CRM-M12, "S13 build notes" B1, B2,
B8 and B9). ``confirmation_mail`` is a key of ``FormIn``
(``form_mail.ConfirmationMailIn``). :func:`check_mail` runs for the create
and the PATCH. The same member keys keep the stored approval, and any change
clears it. A change while the org is off ``CRM_FORMS_MAIL_ORGS`` is 409
``mail_off``, unless the change only stops the mail. A new mailbox needs a
CRM admin who owns that private mailbox, else 403 ``not_mailbox_owner``. A
block that is on with no mailbox is 422 ``mailbox_required``. The approve
route stores the approver, the time and ``form_mail.mail_hash``. Only a CRM
admin who owns the mailbox approves. The ``Form`` answer carries
``confirmation_mail`` (the member keys) and ``confirmation_mail_approval``.

**A PATCH** (FX-13, FX-15). The body holds ``version``. A stale version is
409 ``version_conflict``. A PATCH of a live or paused form runs the checks of
a publish too, so a change that publish would refuse is refused, with the same
code, and nothing changes. A resume from paused runs the same checks.

**A move** (WF-2a, task 5894). A CRM admin may change the target, a pipeline,
the stage or the rules of a form in any state but closed. The token and each
record stay, and the next answer goes to the new place. The PATCH and a post
both lock the form row, so a post goes to the old place or to the new one,
never to a part of each. A closed form refuses a move with 409 ``form_closed``.
A member who is not an admin gets 403 on a form that is not a draft, and 409
``form_live`` on a draft that has an answer.

**The rules** (WF-2b, task 5895, migration 685). ``routing`` is a key of
``FormIn``. ``form_routing`` checks it and picks with it.

**A picklist that changes** (FX-6). A choice that leaves the CRM list after
the save, or that then names two options, refuses the next PATCH, publish or
resume. Pause and close still work. The live form keeps taking posts, because
no post runs :func:`check_mappings`. For a choice that left the list, the
full write of a new record fails and the minimal write of ``form_lead`` or
``form_deal`` keeps the person only. A lead keeps the name, the email, the
phone, the mobile and each answer in ``description``. The outcome is
``needs_fix``. A lead form post of a person who exists is ``linked``. A choice
that names two options is not written, and the other answers are.

**A delete** is soft. It sets ``deleted_at``, and the form leaves each list
and read. The submissions stay (the key from a submission to its form keeps
them). A live or paused form gives 409 ``form_live`` (Forms UX, Decision 3).
A closed form needs a CRM admin. A member deletes a draft.

**The landing page** (WF-4 LP-1, task 5900, migration 690). ``landing`` is a key
of ``FormIn`` (``form_landing.Landing``), and null is a plain form. While the
org is off ``CRM_FORM_LANDING_ORGS``, a form reads as a plain form: no answer
holds the key, and no check reads the page. :func:`landing_value` keeps the
stored page then, and a new page is 409 ``landing_off``. A publish of a landing
page whose label asks for a password or a card number is 422 ``asks_for_secret``.
A save that names a picture that the org does not hold is 422
``unknown_picture`` (LP-3, ``form_pictures``).

**The look** (WF-1a and UX-6, tasks 5891 and 5016, migration 679). ``design`` is
a key of ``FormIn`` (``form_design.FormDesign``). ``form_design`` is its one
reader and writer, and ``form_page`` draws with it.

**The kit** (WF-3d, task 6093). Two more question types, and ``show_if`` of a
question (``form_kit``). :func:`check_show_if` refuses a rule that cannot work,
with 422 ``show_if_invalid``. :func:`check_kit` refuses a new one, and a new
layout or picture look (WF-3e, ``form_design.adds_kit``), with 409
``kit_off`` while the org is off ``CRM_FORM_KIT_ORGS``. A question with a rule
fills no required CRM field and names no person, because it can be hidden.

**The install check** (CRM-M10-UX-5, task 5015, migration 686). Each ``Form``
answer carries ``seen_on``, the websites that loaded the form
(``form_seen.shown``): the host, and never a page. It is no key of ``FormIn``
and not in the history. A new link clears it. A list row carries
``seen_host``, the newest website. Both leave out a website that is not on the
list of allowed sites now.

**The draft of a live form** (WF-3c, task 6092, migration 715). While the org is
on ``CRM_FORM_DRAFT_ORGS``, each ``Form`` answer carries ``pending``, the changes
that wait for Update. ``form_versions.py`` holds the routes. A PATCH stays as it
is: it changes the live form at once. A PATCH of a key that waits in ``pending``
is 409 ``draft_pending``. A list row carries ``has_pending``.

**Tenancy (R5).** The org is the bound session of the request, and the
member is ``user.email``. No body key and no query names either. Each
statement runs in the one ``tenant_session``, so RLS binds it.
``created_by`` is text, so a removed member leaves the form as it is (FX-56).

**The history** (CRM-M10-UX-7a, task 5670, FX-55). Each of the 8 write
routes calls :func:`_log_form` in the session of its write, so a refused or
rolled back write leaves no row of ``crm_change_log``. The area is
``form``, ``entity_id`` is the form id, and no row can be undone. The ladder
is ``company`` for the create, the PATCH and the pause, and ``always_ask``
for the publish, the close, the new link, the delete and the approval.
``before`` and ``after`` hold :data:`HISTORY_KEYS` only, through
:func:`history_values`. They hold no token and no visitor value. A new link
stores ``{"token": "old"}`` and ``{"token": "new"}``. A publish of a live
form and a pause of a paused form change nothing and log nothing. A chat
write logs ``via='chat'`` through ``change_log.via_of``.

Fences: ``tests/unit/test_crm_forms.py``, ``tests/unit/test_crm_forms_r8.py``
(R8) and ``tests/unit/test_crm_forms_audit_r8.py`` (R8, the history).
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, NamedTuple
from urllib.parse import urlsplit

from acb_auth import UserContext, get_current_user
from acb_common import get_logger
from acb_common.brand import branded
from acb_common.studio_fields import MAX_OPTION_CHARS, validate_field_spec
from fastapi import Depends, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from gateway import form_targets, public_door
from gateway.routes.crm import (
    change_log,
    flags,
    form_consent,
    form_design,
    form_kit,
    form_landing,
    form_mail,
    form_module,
    form_pictures,
    form_routing,
    form_seen,
)
from gateway.routes.crm import form_targets as crm_form_targets
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.core import (
    CLOSING_TYPES,
    _conflict,
    _tenant_session,
    current_tenant,
    is_mirror_mode,
    router,
)
from gateway.routes.crm.records import ACTIVE_MEMBER_RULE
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import text
from starlette.responses import Response

_log = get_logger("gateway.crm.forms")

# The imports register ``lead`` and ``deal``, and the modules that a company
# makes (WF-2c). Name them so the imports stay.
_TARGETS_MODULE = crm_form_targets
_MODULE_TARGETS = form_module

#: The kind of a form's row of ``public_doors``. S3 registers its handler.
DOOR_KIND = "crm_form"

STATUSES: tuple[str, ...] = ("draft", "live", "paused", "closed")

#: The most fields of one form (the CHECK ``crm_forms_fields``).
FIELDS_MAX = 60
#: The largest body of a create or a PATCH, in bytes.
MAX_BODY_BYTES = 64 * 1024
#: One page of the list and of the submissions.
PAGE_SIZE = 50

TAG_RE = re.compile(r"\A[a-z0-9][a-z0-9_-]{0,39}\Z")
_ORIGIN_HOST_RE = re.compile(r"\A[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*\Z")

DEFAULT_THANK_YOU: dict[str, str] = {"kind": "message", "text": "Thank you. We got your answer."}

MIRROR_TEXT = "Forms are not available while your CRM is synced from Zoho."
ADMIN_TEXT = "Ask a CRM admin."
NOT_FOUND_TEXT = "Form not found"


# ── The body ────────────────────────────────────────────────────────────────


class MapsTo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_id: str = Field(max_length=40)
    field_key: str = Field(max_length=120)
    #: WF-2d: the column of the contact that the same answer fills too, such as
    #: ``contact.email``. Only beside a field of a module (:func:`check_mappings`).
    also: str | None = Field(default=None, max_length=120)


class ShowIf(BaseModel):
    """Show a question only when an earlier one holds one choice (WF-3d)."""

    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    key: str = Field(min_length=1, max_length=64)
    is_: str = Field(alias="is", min_length=1, max_length=MAX_OPTION_CHARS)


class FormFieldIn(BaseModel):
    """One field of a form. ``placeholder`` and ``maps_to`` are form keys:
    they leave the spec before ``validate_field_spec`` reads it."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(max_length=64)
    label: str = Field(max_length=120)
    type: Literal["text", "email", "phone", "textarea", "select", "checkbox", "number", "date",
                  "multiselect", "rating"]
    required: bool = False
    placeholder: str | None = Field(default=None, max_length=120)
    options: list[str] | None = None
    maps_to: MapsTo | None = None
    #: WF-3d: the question shows only for this answer (``form_kit``).
    show_if: ShowIf | None = None


class OwnerMember(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["member"]
    email: str = Field(max_length=254)


class OwnerRoundRobin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["round_robin"]
    emails: list[str] = Field(min_length=2, max_length=50)


class ThankMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["message"]
    text: str = Field(min_length=1, max_length=500)


class ThankRedirect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["redirect"]
    url: str = Field(max_length=2048)


OwnerRule = Annotated[OwnerMember | OwnerRoundRobin, Field(discriminator="kind")]
ThankYou = Annotated[ThankMessage | ThankRedirect, Field(discriminator="kind")]


class FormIn(BaseModel):
    """The keys of a form (CRM-M10 ``FormIn``). The server keys of ``Form``
    are never in a body."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=80)
    target: str = Field(default="lead", max_length=40)
    lead_pipeline_id: str | None = None
    deal_pipeline_id: str | None = None
    deal_stage_id: str | None = None
    fields: list[FormFieldIn] = Field(default_factory=list, max_length=FIELDS_MAX)
    owner_rule: OwnerRule | None = None
    allowed_origins: list[str] = Field(default_factory=list, max_length=32)
    thank_you: ThankYou | None = None
    show_marketing_box: bool = True
    source_tags: list[str] = Field(default_factory=list, max_length=50)
    daily_cap: int = Field(default=500, ge=1, le=10000)
    privacy_contact: str | None = Field(default=None, max_length=254)
    campaign_id: str | None = None
    closes_at: datetime | None = None
    #: The thank-you mail (S13b). The approval keys are the server's.
    confirmation_mail: form_mail.ConfirmationMailIn | None = None
    #: The words and the look of the page (WF-1a).
    design: form_design.FormDesign | None = None
    #: The parts of a landing page (WF-4). None is a plain form.
    landing: form_landing.Landing | None = None
    #: "Depends on an answer" (WF-2b). None is one place.
    routing: form_routing.Routing | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A form needs a name.")
        return value

    @field_validator("source_tags")
    @classmethod
    def _tags(cls, value: list[str]) -> list[str]:
        out: list[str] = []
        for tag in value:
            if not TAG_RE.match(tag):
                raise ValueError("A source tag is lower-case letters, digits, - and _, at most 40.")
            if tag not in out:
                out.append(tag)
        return out

    @field_validator("campaign_id", "lead_pipeline_id", "deal_pipeline_id", "deal_stage_id")
    @classmethod
    def _uuid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return str(uuid.UUID(value))
        except ValueError:
            raise ValueError("This is not an id.") from None

    @field_validator("closes_at")
    @classmethod
    def _aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


#: The keys of :class:`FormIn`, for the merge of a PATCH.
FORM_KEYS: tuple[str, ...] = tuple(FormIn.model_fields)

#: The keys whose change sends the answers of a form somewhere else (WF-2a).
TARGET_KEYS: tuple[str, ...] = (
    "target", "lead_pipeline_id", "deal_pipeline_id", "deal_stage_id", "routing")


def _bad_body(exc: ValidationError) -> RequestValidationError:
    return RequestValidationError(exc.errors(include_input=False, include_url=False))


async def _read_json(request: Request) -> Any:
    """The body as JSON, read after the gates. Past :data:`MAX_BODY_BYTES` is
    413. A body that is not UTF-8 JSON is 422 in the shape of FastAPI."""
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise HTTPException(status_code=413, detail="The body is too large.")
    try:
        return json.loads(raw or b"null")
    # ValueError: no JSON, no UTF-8, or a number with too many digits.
    except (ValueError, RecursionError):
        raise RequestValidationError([{"type": "json_invalid", "loc": ("body",),
                                       "msg": "The body is not JSON."}]) from None


# ── The answers ─────────────────────────────────────────────────────────────


def _refused(code: str, message: str, status: int = 422, **extra: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message, **extra})


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail=NOT_FOUND_TEXT)


def _require_admin(user: UserContext) -> None:
    """403 ``not_crm_admin`` unless the caller holds ``admin:access:manage``."""
    if not user.has_permission(ADMIN_PERMISSION):
        raise HTTPException(status_code=403, detail={"code": "not_crm_admin", "message": ADMIN_TEXT})


def _door_missing() -> HTTPException:
    """409 ``door_missing``: the door row of the form is not in the org, or a
    rotate found it closed. The raise rolls the transaction back."""
    return _refused("door_missing", "The public link of this form is gone. Make a copy of the form.",
                    status=409)


def _member(user: UserContext) -> str:
    """The caller's address, in lower case. A caller with none writes no form."""
    email = str(getattr(user, "email", "") or "").strip().lower()
    if not email or "@" not in email:
        raise HTTPException(status_code=403, detail="Forbidden")
    return email


async def _refuse_mirror(db: Any) -> None:
    """409 ``mirror_mode_create`` in Mirror mode. The mode is read ``FOR
    SHARE``, so a switch to Native waits for this write (CRM-Z10b)."""
    if await is_mirror_mode(db, current_tenant(), lock=True):
        raise _conflict("mirror_mode_create", MIRROR_TEXT)


def _form_id(raw: str) -> str:
    try:
        return str(uuid.UUID(raw))
    except (ValueError, TypeError):
        raise _not_found() from None


def _json(value: Any) -> Any:
    """A jsonb value as Python. psycopg gives Python, asyncpg gives text."""
    if isinstance(value, str | bytes):
        return json.loads(value)
    return value


def _iso(value: Any) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else (None if value is None else str(value))


def _sid(value: Any) -> str | None:
    return None if value is None else str(value)


def _field_out(stored: dict[str, Any]) -> dict[str, Any]:
    out = {
        "key": stored.get("key"),
        "label": stored.get("label"),
        "type": form_targets.form_type(str(stored.get("type") or "")),
        "required": bool(stored.get("required")),
        "placeholder": stored.get("placeholder"),
        "options": stored.get("options"),
        "maps_to": stored.get("maps_to"),
    }
    if stored.get("show_if"):  # WF-3d. A question with no rule keeps the keys of before.
        out["show_if"] = stored["show_if"]
    return out


def form_out(row: Any, org_name: str | None = None) -> dict[str, Any]:
    """One form as the routes answer it. The token shows on a live form only.
    With *org_name*, the answer carries ``consent_wording`` (S4)."""
    mail = form_mail.stored_block(getattr(row, "confirmation_mail", None))
    out = {
        "id": str(row.id),
        "name": row.name,
        "target": row.target,
        "lead_pipeline_id": _sid(row.lead_pipeline_id),
        "deal_pipeline_id": _sid(row.deal_pipeline_id),
        "deal_stage_id": _sid(row.deal_stage_id),
        "fields": [_field_out(f) for f in (_json(row.fields) or [])],
        "owner_rule": _json(row.owner_rule),
        "allowed_origins": list(row.allowed_origins or []),
        "thank_you": _json(row.thank_you),
        "show_marketing_box": bool(row.show_marketing_box),
        "source_tags": list(row.source_tags or []),
        "daily_cap": int(row.daily_cap),
        "privacy_contact": row.privacy_contact,
        "campaign_id": _sid(row.campaign_id),
        "closes_at": _iso(row.closes_at),
        "confirmation_mail": form_mail.input_of(mail),
        "confirmation_mail_approval": form_mail.approval_out(mail),
        "design": form_design.design_of(getattr(row, "design", None)),
        "routing": form_routing.out(getattr(row, "routing", None)),
        "status": row.status,
        "version": int(row.version),
        "token": row.token if row.status == "live" else None,
        "submissions_total": int(row.submissions_total),
        "created_by": row.created_by,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
        # UX-5: the websites that loaded the form. A claim of the browser.
        "seen_on": form_seen.shown(getattr(row, "seen_on", None), row.allowed_origins),
    }
    if flags.form_landing_allowed(current_tenant()):
        # With the flag off, the form reads as a plain form. The key is absent
        # and not null, so an editor sends none, and the stored page stays.
        out["landing"] = form_landing.landing_out(getattr(row, "landing", None))
    if org_name is not None:
        out["consent_wording"] = form_consent.wording_out(org_name, row.privacy_contact)
    return out


async def _out(db: Any, row: Any) -> dict[str, Any]:
    """:func:`form_out` with ``consent_wording``, read in the session of the
    request. The org is the bound tenant, never a value of the request. While
    the org is on ``CRM_FORM_DRAFT_ORGS`` (WF-3c), the answer also carries
    ``pending``, the changes of a live form that wait for Update, or null, with
    ``pending_by`` and ``pending_at``, the last save of them."""
    org = current_tenant()
    out = form_out(row, await form_consent.org_name(db, org))
    if flags.form_draft_allowed(org):
        held = await draft_of(db, str(row.id))
        out["pending"] = held.values or None
        out["pending_by"] = held.by if held.values else None
        out["pending_at"] = held.at if held.values else None
    return out


#: The changes of a live form that wait for Update (WF-3c, migration 715). A read of
#: its own, so an org off ``CRM_FORM_DRAFT_ORGS`` gets the statements of before.
_PENDING_SQL = ("SELECT pending, pending_base, pending_by, pending_at FROM crm_forms "
                "WHERE id = CAST(:id AS uuid)")
#: The forms of one page of the list that hold such changes.
_HAS_PENDING_SQL = ("SELECT id FROM crm_forms WHERE id = ANY(CAST(:ids AS uuid[])) "
                    "AND pending IS NOT NULL")

DRAFT_PENDING_TEXT = ("This form has changes that are not published. "
                      "Publish or discard them first.")


class Draft(NamedTuple):
    """The changes of a live form that wait for Update. *values* is empty with no
    change. *base* holds the live value of each key when it went into the draft."""

    values: dict[str, Any]
    base: dict[str, Any]
    by: str | None
    at: str | None


async def draft_of(db: Any, form_id: str) -> Draft:
    """The changes that wait for Update. The public door never reads them, and
    ``form_versions`` is the one writer."""
    row = (await db.execute(text(_PENDING_SQL), {"id": form_id})).first()
    values, base = (_json(row.pending), _json(row.pending_base)) if row is not None else (None, None)
    return Draft(values if isinstance(values, dict) else {}, base if isinstance(base, dict) else {},
                 getattr(row, "pending_by", None), _iso(getattr(row, "pending_at", None)))


async def refuse_pending(db: Any, form_id: str, sent: Mapping[str, Any] | None = None,
                         live: Mapping[str, Any] | None = None) -> None:
    """409 ``draft_pending`` while a live form keeps changes that nobody published
    (WF-3c). With *sent*, the keys of a PATCH, only for a key that waits and that
    the PATCH changes: *live* holds the values of now. Else the later Update would
    take the change of the PATCH back. An org off the flag reads nothing."""
    if not flags.form_draft_allowed(current_tenant()):
        return
    held = (await draft_of(db, form_id)).values
    if sent is not None:
        held = {k: v for k, v in held.items() if k in sent and sent[k] != (live or {}).get(k)}
    if held:
        raise _refused("draft_pending", DRAFT_PENDING_TEXT, status=409, keys=list(held))


#: The keys of a form that a Change history row holds (CRM-M10-UX-7a). Never
#: the token, the door, the counts or a visitor value.
HISTORY_KEYS: tuple[str, ...] = (
    "name", "status", "target", "lead_pipeline_id", "deal_pipeline_id", "deal_stage_id",
    "fields", "owner_rule", "allowed_origins", "thank_you", "show_marketing_box",
    "source_tags", "daily_cap", "privacy_contact", "campaign_id", "closes_at",
    "confirmation_mail", "design", "landing", "routing",
)
#: The keys of one field in a history row.
HISTORY_FIELD_KEYS: tuple[str, ...] = (
    "key", "label", "type", "required", "placeholder", "options", "maps_to",
)
#: The area of a form in ``crm_change_log``.
HISTORY_AREA = "form"


def history_values(row: Any) -> dict[str, Any]:
    """The :data:`HISTORY_KEYS` of a stored form, for ``before`` or ``after``.
    The mail block keeps its member keys and the approver, and never the
    approval hash."""
    out = form_out(row)
    values = {key: out[key] for key in HISTORY_KEYS
              if key not in ("fields", "confirmation_mail", "landing")}
    # A record of what the row holds, so it names a page with the flag off too.
    values["landing"] = form_landing.landing_out(getattr(row, "landing", None))
    values["fields"] = [{**{key: f.get(key) for key in HISTORY_FIELD_KEYS},
                         **({"show_if": f["show_if"]} if f.get("show_if") else {})}
                        for f in out["fields"]]
    mail = form_mail.stored_block(getattr(row, "confirmation_mail", None))
    values["confirmation_mail"] = None if mail is None else {
        **(form_mail.input_of(mail) or {}),
        "approved_by": mail.get("approved_by"),
        "approved_at": mail.get("approved_at"),
    }
    return {key: values[key] for key in HISTORY_KEYS}


async def _log_form(db: Any, user: UserContext, via: str, form_id: str, *, action: str,
                    ladder: str, summary: str, before: dict[str, Any] | None = None,
                    after: dict[str, Any] | None = None) -> None:
    """One Change history row of a form write, in the session of the write.
    A value past ``change_log.VALUE_MAX_BYTES`` becomes its key names."""
    before, after = change_log.bounded(before, after)
    await change_log.log_change(db, user, change_log.Change(
        area=HISTORY_AREA, action=action, summary=summary, ladder=ladder,
        entity_id=form_id, before=before, after=after, reversible=False,
    ), via=via)


async def _log_status(db: Any, user: UserContext, via: str, old: Any, new: Any, *,
                      verb: str, ladder: str) -> None:
    """The row of a publish, a pause, a close or an approval: the keys that changed."""
    before, after = change_log.diff(history_values(old), history_values(new))
    await _log_form(db, user, via, str(new.id), action=change_log.CHANGE, ladder=ladder,
                    summary=f"{verb} the form {change_log.quoted(new.name)}",
                    before=before, after=after)


def _form_in_of(row: Any) -> dict[str, Any]:
    """The :class:`FormIn` keys of a stored form, for a PATCH merge and the
    checks of a publish."""
    out = form_out(row)
    if "landing" in out:  # the model knows no part of a later release
        out["landing"] = form_landing.landing_of(getattr(row, "landing", None))
    return {key: out[key] for key in FORM_KEYS if key in out}


# ── The checks of a save ────────────────────────────────────────────────────


def norm_origin(raw: str) -> str | None:
    """``https://host[:port]`` in lower case, or None. No path, no query, no
    user part and no wildcard. One closing ``/`` is dropped."""
    if not isinstance(raw, str):
        return None
    value = raw.strip()
    if value.endswith("/"):
        value = value[:-1]
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme.lower() != "https" or parts.path or parts.query or parts.fragment:
        return None
    if "@" in parts.netloc or "*" in parts.netloc:
        return None
    host = (parts.hostname or "").lower()
    if not host or not _ORIGIN_HOST_RE.match(host):
        return None
    return f"https://{host}" + (f":{port}" if port is not None else "")


def redirect_ok(url: str) -> bool:
    """An https URL with a host, and no user part."""
    try:
        parts = urlsplit(url.strip())
        _ = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (parts.scheme.lower() == "https" and bool(host) and "@" not in parts.netloc
            and bool(_ORIGIN_HOST_RE.match(host)))


def field_spec(field: FormFieldIn) -> dict[str, Any]:
    """The ``studio_fields`` spec of a form field: no ``placeholder``, no
    ``maps_to``, and ``textarea`` as ``longText``."""
    spec: dict[str, Any] = {
        "key": field.key,
        "type": form_targets.studio_type(field.type),
        "label": field.label,
        "required": field.required,
    }
    if field.options is not None:
        spec["options"] = field.options
    return spec


def stored_field(field: FormFieldIn) -> dict[str, Any]:
    """One field as ``crm_forms.fields`` stores it."""
    return {
        **field_spec(field),
        # With no rule, the keys of before.
        **({"show_if": field.show_if.model_dump()} if field.show_if else {}),
        "placeholder": field.placeholder,
        "options": field.options,
        # With no ``also``, the two keys of before.
        "maps_to": field.maps_to.model_dump(exclude_none=True) if field.maps_to else None,
    }


def spec_problems(fields: list[FormFieldIn]) -> list[dict[str, Any]]:
    """Each problem of each field spec, with the index of the field."""
    problems: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, field in enumerate(fields):
        for p in validate_field_spec(field_spec(field)):
            problems.append({"field": index, "path": p.path, "message": p.message})
        if field.key in seen:
            problems.append({"field": index, "path": "key",
                             "message": "Two fields have this key. Give each field its own key."})
        seen.add(field.key)
    return problems


async def check_mappings(db: Any, target: form_targets.FormTarget,
                         fields: list[FormFieldIn]) -> dict[str, form_targets.TargetField]:
    """Each mapping names a field of the target that takes the form type, no
    two fields map to one target field (FX-2), and each choice of a dropdown
    that saves to a picklist names one option of that list (FX-6). Returns the fields of the
    target by key."""
    by_key = {f.field_key: f for f in await target.fields(db)}
    taken: dict[str, int] = {}
    for index, field in enumerate(fields):
        if field.maps_to is None:
            continue
        key = field.maps_to.field_key
        tf = by_key.get(key)
        if field.maps_to.target_id != target.target_id:
            # WF-2a: the target of the form changed, and this mapping did not.
            raise _refused("unknown_field_key",
                           f"'{field.label}' saves to a field of another record. This form makes "
                           f"a {target.label}, so pick a {target.label} field for it.",
                           field=index, field_key=key)
        if tf is None:
            raise _refused("unknown_field_key",
                           f"Field {index + 1} saves to a field that the {target.label} has not.",
                           field=index, field_key=key)
        if field.type not in tf.types:
            raise _refused("invalid_field_spec", "A field cannot save to its CRM field.",
                           problems=[{"field": index, "path": "maps_to",
                                      "message": f"A {field.type} field cannot save to {tf.label}."}])
        if key in taken:
            raise _refused("duplicate_mapping", f"Two fields save to {tf.label}. Pick one.",
                           field=index, field_key=key)
        taken[key] = index
        if tf.choices is not None:
            missing = [o for o in field.options or [] if o not in tf.choices]
            if missing:
                raise _refused("choice_not_in_list",
                               f"Choice '{missing[0]}' is not in the CRM list. Add it or remove it.",
                               field=index, field_key=key, choices=missing)
            twice = [o for o in field.options or [] if tf.ambiguous(o)]
            if twice:
                raise _refused("choice_ambiguous",
                               f"Choice '{twice[0]}' matches two options in the CRM list. "
                               "Rename an option in the CRM, or change the form choice.",
                               field=index, field_key=key, choices=twice)
    _check_also(target, fields, by_key, taken)
    return by_key


def _check_also(target: form_targets.FormTarget, fields: list[FormFieldIn],
                by_key: dict[str, form_targets.TargetField], taken: dict[str, int]) -> None:
    """The second place of an answer (``MapsTo.also``, WF-2d): a column of the
    contact, beside a field of a module. It takes the form type, and no other
    field fills it (FX-2). *taken* holds the first place of each field."""
    for index, field in enumerate(fields):
        also = field.maps_to.also if field.maps_to else None
        if also is None:
            continue
        tf = by_key.get(also)
        if tf is None or not form_module.feeds_contact(target.target_id, field.maps_to.field_key, also):
            raise _refused("unknown_field_key",
                           f"'{field.label}' saves to a field of the person that this form cannot fill.",
                           field=index, field_key=also)
        if field.type not in tf.types:
            raise _refused("invalid_field_spec", "A field cannot save to its CRM field.",
                           problems=[{"field": index, "path": "maps_to",
                                      "message": f"A {field.type} field cannot save to {tf.label}."}])
        if also in taken:
            raise _refused("duplicate_mapping", f"Two fields save to {tf.label}. Pick one.",
                           field=index, field_key=also)
        taken[also] = index


_LEAD_PIPELINE_SQL = "SELECT 1 FROM crm_pipelines WHERE id = CAST(:p AS uuid) AND kind = 'lead'"
_DEAL_PIPELINE_SQL = "SELECT 1 FROM crm_pipelines WHERE id = CAST(:p AS uuid) AND kind = 'deal'"
_STAGE_SQL = (
    "SELECT 1 FROM crm_pipeline_stages "
    "WHERE pipeline_id = CAST(:p AS uuid) AND status_id = CAST(:s AS uuid)"
)
_STAGE_TYPE_SQL = "SELECT type FROM crm_deal_statuses WHERE id = CAST(:s AS uuid)"
_MEMBERS_SQL = (
    "SELECT lower(email) AS email FROM app_user "
    f"WHERE {ACTIVE_MEMBER_RULE} AND lower(email) = ANY(CAST(:emails AS text[]))"
)


async def check_pipelines(db: Any, body: FormIn) -> None:
    """Each pipeline id names a pipeline of its kind in the org, and the stage
    is a stage of the deal pipeline."""
    if body.lead_pipeline_id and (await db.execute(
            text(_LEAD_PIPELINE_SQL), {"p": body.lead_pipeline_id})).first() is None:
        raise _refused("pipeline_not_found", "The lead pipeline is not in your CRM.")
    if body.deal_pipeline_id and (await db.execute(
            text(_DEAL_PIPELINE_SQL), {"p": body.deal_pipeline_id})).first() is None:
        raise _refused("pipeline_not_found", "The deal pipeline is not in your CRM.")
    if body.deal_stage_id and (not body.deal_pipeline_id or (await db.execute(text(_STAGE_SQL), {
            "p": body.deal_pipeline_id, "s": body.deal_stage_id})).first() is None):
        raise _refused("stage_not_in_pipeline", "The stage is not in the deal pipeline.")


async def check_deal_place(db: Any, body: FormIn) -> None:
    """A deal form goes live with a pipeline and an open stage (S7, B2). The
    save checks of :func:`check_pipelines` ran first, so a given pipeline is
    in the org and a given stage is in it."""
    if not body.deal_pipeline_id:
        raise _refused("pipeline_not_found", "Pick the deal pipeline of this form.")
    if not body.deal_stage_id:
        raise _refused("stage_not_in_pipeline", "Pick the stage of this form.")
    row = (await db.execute(text(_STAGE_TYPE_SQL), {"s": body.deal_stage_id})).first()
    if row is not None and row.type in CLOSING_TYPES:
        raise _refused("stage_closed", "The stage is won or lost. Pick an open stage.")


async def check_routing(db: Any, body: FormIn, *, publish: bool = False) -> dict[str, Any] | None:
    """The checks of the rules of a form (WF-2b): the switch question, each
    choice, each pipeline and stage, and each owner. Returns the value to
    store, or None for one place."""
    routing = body.routing
    if routing is None:
        return None
    form_routing.check_question(routing, [stored_field(f) for f in body.fields])
    await form_routing.check_places(db, body.target, routing, publish=publish)
    out = routing.model_dump()
    for rule in out["rules"]:
        if rule["owner_rule"] is not None:
            rule["owner_rule"] = await check_owner(db, rule["owner_rule"])
    return out


def owner_emails(rule: dict[str, Any]) -> list[str]:
    if rule.get("kind") == "member":
        return [str(rule.get("email") or "")]
    return [str(e) for e in rule.get("emails") or []]


async def check_owner(db: Any, rule: dict[str, Any]) -> dict[str, Any]:
    """The owner rule in lower case, each address an active member of the org
    (the members of ``GET /crm/owners``)."""
    if rule["kind"] == "member":
        rule = {"kind": "member", "email": rule["email"].strip().lower()}
    else:
        emails: list[str] = []
        for e in rule["emails"]:
            e = e.strip().lower()
            if e not in emails:
                emails.append(e)
        if len(emails) < 2:
            raise _refused("owner_not_member", "A round robin needs two members or more.")
        rule = {"kind": "round_robin", "emails": emails}
    wanted = owner_emails(rule)
    found = {r.email for r in (await db.execute(text(_MEMBERS_SQL), {"emails": wanted})).fetchall()}
    missing = [e for e in wanted if e not in found]
    if missing:
        raise _refused("owner_not_member", "An owner of this form is not a member of your company.",
                       emails=missing)
    return rule


async def check_form(db: Any, body: FormIn, member: str) -> dict[str, Any]:
    """Each check of a save, in one order. Returns the column values."""
    target = await form_targets.resolve_target(db, body.target)
    if target is None:
        raise _refused("unknown_target", "This form target is not known.", target=body.target)
    origins: list[str] = []
    for index, raw in enumerate(body.allowed_origins):
        origin = norm_origin(raw)
        if origin is None:
            raise _refused("bad_origin", "A site is https://host with no path and no wildcard.",
                           index=index)
        if origin not in origins:
            origins.append(origin)
    thank_you = body.thank_you.model_dump() if body.thank_you else dict(DEFAULT_THANK_YOU)
    if thank_you["kind"] == "redirect":
        if not redirect_ok(thank_you["url"]):
            raise _refused("bad_redirect", "The page after a submit needs an https address.")
        thank_you["url"] = thank_you["url"].strip()
    problems = spec_problems(body.fields)
    if problems:
        raise _refused("invalid_field_spec", "A field of this form is not valid.", problems=problems)
    await check_mappings(db, target, body.fields)
    check_show_if(body)
    await check_pipelines(db, body)
    routing = await check_routing(db, body)
    rule = body.owner_rule.model_dump() if body.owner_rule else {"kind": "member", "email": member}
    rule = await check_owner(db, rule)
    contact = body.privacy_contact.strip() if body.privacy_contact else None
    if contact and not form_consent.is_email(contact):
        raise _privacy_contact_required()
    return {
        "name": body.name,
        "target": body.target,
        "lead_pipeline_id": body.lead_pipeline_id,
        "deal_pipeline_id": body.deal_pipeline_id,
        "deal_stage_id": body.deal_stage_id,
        "fields": json.dumps([stored_field(f) for f in body.fields]),
        "owner_rule": json.dumps(rule),
        "allowed_origins": origins,
        "thank_you": json.dumps(thank_you),
        "show_marketing_box": body.show_marketing_box,
        "source_tags": list(body.source_tags),
        "daily_cap": body.daily_cap,
        "privacy_contact": contact or None,
        "campaign_id": body.campaign_id,
        "closes_at": body.closes_at,
        "design": json.dumps(form_design.stored_design(body.design)),
        "routing": json.dumps(routing) if routing is not None else None,
    }


def check_show_if(body: FormIn) -> None:
    """Each rule of "show only if" works (``form_kit.problem``). The question
    that picks the pipeline always shows (WF-2b), so it takes no rule."""
    fields = [stored_field(f) for f in body.fields]
    for index, field in enumerate(body.fields):
        if field.show_if is None:
            continue
        why = form_kit.problem(fields, index)
        if why is None and body.routing is not None and body.routing.field_key == field.key:
            why = "it picks the pipeline, so it must always show."
        if why is not None:
            raise _refused("show_if_invalid", f"'{field.label}' cannot wait for an answer: {why}",
                           field=index)


def check_kit(body: FormIn, row: Any = None) -> None:
    """While the org is off ``CRM_FORM_KIT_ORGS``, a save adds no question of
    the kit and no rule: 409 ``kit_off`` (WF-3d). One that the stored form *row*
    holds already may stay, so a flip back never blocks a save."""
    if flags.form_kit_allowed(current_tenant()):
        return
    held = {str(f.get("key")): f for f in _json(getattr(row, "fields", None)) or []}
    for field in (stored_field(f) for f in body.fields):
        old = held.get(field["key"], {})
        if ((form_kit.kind_of(field) in form_kit.TYPES and old.get("type") != field["type"])
                or (field.get("show_if") and field["show_if"] != old.get("show_if"))):
            raise _refused("kit_off", "Choose many, ratings and \"show only if\" are off for your "
                           "company.", status=409)
    if form_design.adds_kit(form_design.stored_design(body.design),
                            form_design.design_of(getattr(row, "design", None))):
        raise _refused("kit_off", "The picture look and the form layouts are off for your "
                       "company.", status=409)


async def check_picture(db: Any, body: FormIn, row: Any = None) -> None:
    """422 ``unknown_picture`` when the look names a picture that the org does not
    hold (WF-3e). It checks a picture that the page draws, so another look may keep
    one that is gone. The picture that the page of *row* draws already passes."""
    await form_pictures.check_look(
        db, form_design.picture_id(form_design.stored_design(body.design)),
        form_design.picture_id(form_design.design_of(getattr(row, "design", None))))


async def landing_value(db: Any, body: FormIn, row: Any = None, *, sent: bool = True,
                        later: Sequence[tuple[int, dict[str, Any]]] = ()) -> str | None:
    """The ``landing`` that a save stores, as JSON text, or None. *row* is the
    stored form of a PATCH, *sent* is True when the body names the key, and
    *later* holds the parts that ``form_landing.set_aside`` took out of it.

    A save that does not name the key writes the stored value back as it is, so
    it never drops a part. While the org is off ``CRM_FORM_LANDING_ORGS``, null
    removes the page, the same page stays, and any other is 409 ``landing_off``."""
    kept = _json(getattr(row, "landing", None))
    if not sent:
        return None if kept is None else json.dumps(kept)
    page = form_landing.stored(body.landing)
    if not flags.form_landing_allowed(current_tenant()):
        if page is not None and page != form_landing.landing_of(kept):
            raise _refused("landing_off", "Landing pages are off for your company.", status=409)
        return None if page is None or kept is None else json.dumps(kept)
    if page is None:
        return None
    await form_pictures.check(db, page, kept)
    whole = json.dumps(form_landing.put_back(page, later))
    if later and len(whole) > form_landing.LANDING_MAX:
        raise RequestValidationError([{"type": "value_error", "loc": ("body", "landing"),
                                       "msg": "This page is too long. Make its texts shorter."}])
    return whole


def _privacy_contact_required() -> HTTPException:
    return _refused("privacy_contact_required",
                    "Add the email address that takes privacy requests for this form.")


def required_unmapped(target_fields: dict[str, form_targets.TargetField],
                      fields: list[FormFieldIn]) -> list[form_targets.TargetField]:
    """Each required field of the target that no required form field fills (FX-1)."""
    # WF-3d: a question with a rule can be hidden, so it fills nothing for sure.
    filled = {f.maps_to.field_key for f in fields
              if f.required and f.maps_to is not None and f.show_if is None}
    return [tf for key, tf in target_fields.items() if tf.required and key not in filled]


async def check_publish(db: Any, body: FormIn, member: str) -> dict[str, Any]:
    """The checks of a publish, in one order: the target is known and ready,
    each check of a save, and each required CRM field has a required form
    field (FX-1). A publish, a resume and a PATCH of a live or paused form
    run it. Returns the column values."""
    target = await form_targets.resolve_target(db, body.target)
    if target is None:
        raise _refused("unknown_target", "This form target is not known.", target=body.target)
    if not target.publish_ready:
        raise _refused("target_not_ready",
                       f"A {target.label} form cannot go live yet.", target=body.target)
    values = await check_form(db, body, member)
    if (body.landing is not None and flags.form_landing_allowed(current_tenant())
            and (secret := form_landing.secret_label(json.loads(values["fields"])))):
        raise _refused("asks_for_secret",
                       f"The question '{secret[:60]}' asks for a password, a PIN or a card number. "
                       "A landing page must not. Change its words or remove it, or make the form "
                       "a plain form.")
    if body.target == "deal":
        await check_deal_place(db, body)
    await check_routing(db, body, publish=True)
    if not values["privacy_contact"]:
        raise _privacy_contact_required()
    by_key = await check_mappings(db, target, body.fields)
    missing = required_unmapped(by_key, body.fields)
    if missing:
        names = ", ".join(tf.label for tf in missing)
        raise _refused("required_unmapped",
                       f"Add a required field for {names}. Your CRM needs it.",
                       fields=[tf.field_key for tf in missing])
    if target.name_keys and not names_the_person(target, body.fields):
        labels = ", ".join(by_key[k].label for k in target.name_keys if k in by_key)
        raise _refused("required_unmapped",
                       f"Add a required field that saves to one of: {labels}.",
                       fields=list(target.name_keys))
    return values


def _stops_mail(block: dict[str, Any] | None) -> bool:
    return block is None or not block.get("enabled")


async def check_mail(db: Any, user: UserContext, given: form_mail.ConfirmationMailIn | None,
                     stored: dict[str, Any] | None) -> str | None:
    """The checks of the mail block of a save (S13b, B1, B2, B8, B9). Returns
    the block to store as JSON text, or None. The same member keys keep the
    stored block and its approval. Any change clears the approval."""
    block = form_mail.new_block(given, stored)
    if block is stored:
        return json.dumps(stored) if stored is not None else None
    if not flags.forms_mail_allowed(current_tenant()) and not _stops_mail(block):
        raise _refused("mail_off", "Thank-you mail is off for your company.", status=409)
    if given is not None:
        mailbox = given.mailbox_account_id
        if mailbox and mailbox != (stored or {}).get("mailbox_account_id"):
            _require_admin(user)
            if not await form_mail.owns_mailbox(db, mailbox, str(user.email or "")):
                raise _not_mailbox_owner()
        if given.enabled and not mailbox:
            raise _refused("mailbox_required",
                           "Pick the mailbox that sends the thank-you mail.")
    return json.dumps(block) if block is not None else None


def _not_mailbox_owner() -> HTTPException:
    return _refused("not_mailbox_owner",
                    "Only the owner of this mailbox can pick it or approve its mail.", status=403)


def names_the_person(target: form_targets.FormTarget, fields: list[FormFieldIn]) -> bool:
    """A required form field maps to a ``name_keys`` field of the target, so
    each post names the person (S3 publish rule)."""
    return any(f.required and f.show_if is None and f.maps_to is not None
               and f.maps_to.field_key in target.name_keys
               for f in fields)


# ── The SQL ─────────────────────────────────────────────────────────────────

_COLUMNS = (
    "id, name, target, lead_pipeline_id, deal_pipeline_id, deal_stage_id, fields, "
    "owner_rule, allowed_origins, thank_you, show_marketing_box, source_tags, landing, "
    "daily_cap, privacy_contact, campaign_id, closes_at, status, version, door_id, "
    "token, submissions_total, created_by, created_at, updated_at, confirmation_mail, design, "
    "routing, seen_on"
)

_INSERT_SQL = (
    "INSERT INTO crm_forms (name, target, lead_pipeline_id, deal_pipeline_id, "
    "deal_stage_id, fields, owner_rule, allowed_origins, thank_you, show_marketing_box, "
    "source_tags, daily_cap, privacy_contact, campaign_id, closes_at, created_by, "
    "confirmation_mail, design, landing, routing) VALUES (:name, :target, CAST(:lead_pipeline_id AS uuid), CAST(:deal_pipeline_id AS uuid), "
    "CAST(:deal_stage_id AS uuid), CAST(:fields AS jsonb), CAST(:owner_rule AS jsonb), "
    "CAST(:allowed_origins AS text[]), CAST(:thank_you AS jsonb), :show_marketing_box, "
    "CAST(:source_tags AS text[]), :daily_cap, :privacy_contact, CAST(:campaign_id AS uuid), "
    ":closes_at, :created_by, CAST(:confirmation_mail AS jsonb), CAST(:design AS jsonb), "
    "CAST(:landing AS jsonb), CAST(:routing AS jsonb)) "
    f"RETURNING {_COLUMNS}"
)

_UPDATE_SQL = (
    "UPDATE crm_forms SET name = :name, target = :target, "
    "lead_pipeline_id = CAST(:lead_pipeline_id AS uuid), "
    "deal_pipeline_id = CAST(:deal_pipeline_id AS uuid), "
    "deal_stage_id = CAST(:deal_stage_id AS uuid), fields = CAST(:fields AS jsonb), "
    "owner_rule = CAST(:owner_rule AS jsonb), allowed_origins = CAST(:allowed_origins AS text[]), "
    "thank_you = CAST(:thank_you AS jsonb), show_marketing_box = :show_marketing_box, "
    "source_tags = CAST(:source_tags AS text[]), daily_cap = :daily_cap, "
    "privacy_contact = :privacy_contact, campaign_id = CAST(:campaign_id AS uuid), "
    "closes_at = :closes_at, confirmation_mail = CAST(:confirmation_mail AS jsonb), "
    "design = CAST(:design AS jsonb), landing = CAST(:landing AS jsonb), "
    "routing = CAST(:routing AS jsonb), "
    "version = version + 1, updated_at = now() "
    f"WHERE id = CAST(:id AS uuid) RETURNING {_COLUMNS}"
)

_LOAD_SQL = (
    f"SELECT {_COLUMNS} FROM crm_forms WHERE id = CAST(:id AS uuid) AND deleted_at IS NULL"
)

_STATUS_SQL = (
    "UPDATE crm_forms SET status = :status, version = version + 1, updated_at = now() "
    f"WHERE id = CAST(:id AS uuid) RETURNING {_COLUMNS}"
)

_PUBLISH_SQL = (
    "UPDATE crm_forms SET status = 'live', door_id = CAST(:door AS uuid), token = :token, "
    "version = version + 1, updated_at = now() "
    f"WHERE id = CAST(:id AS uuid) RETURNING {_COLUMNS}"
)

#: UX-5: the old code stops at once, so no website is connected any more.
_TOKEN_SQL = (
    "UPDATE crm_forms SET token = :token, seen_on = NULL, version = version + 1, "
    "updated_at = now() "
    "WHERE id = CAST(:id AS uuid)"
)

_MAIL_SQL = (
    "UPDATE crm_forms SET confirmation_mail = CAST(:mail AS jsonb), version = version + 1, "
    f"updated_at = now() WHERE id = CAST(:id AS uuid) RETURNING {_COLUMNS}"
)

_DELETE_SQL = (
    "UPDATE crm_forms SET deleted_at = now(), version = version + 1, updated_at = now() "
    "WHERE id = CAST(:id AS uuid)"
)

_HAS_SUBMISSION_SQL = "SELECT 1 FROM crm_form_submissions WHERE form_id = CAST(:id AS uuid) LIMIT 1"

_LIST_SQL = (
    "SELECT f.id, f.name, f.target, f.status, f.submissions_total, f.updated_at, "
    "f.seen_on, f.allowed_origins, "
    "(SELECT count(*) FROM crm_form_submissions s WHERE s.form_id = f.id "
    " AND s.created_at > now() - interval '7 days') AS submissions_7d "
    "FROM crm_forms f WHERE f.deleted_at IS NULL "
    "AND (CAST(:status AS text) IS NULL OR f.status = CAST(:status AS text)) "
    "AND (CAST(:after_at AS timestamptz) IS NULL "
    "     OR (f.updated_at, f.id) < (CAST(:after_at AS timestamptz), CAST(:after_id AS uuid))) "
    "ORDER BY f.updated_at DESC, f.id DESC LIMIT :limit"
)

#: A ``retrying`` row older than this many seconds reads as ``failed``
#: (UX-1b, ``public_form.RETRY_STUCK``). A lost lease on the last try of the
#: retry job leaves such a row.
RETRY_STUCK_SECONDS = 3600
#: The outcome of a submission as a member reads it: a stuck ``retrying``
#: row is ``failed``. ``s`` is the alias of ``crm_form_submissions``. The
#: bell and the submissions list read it.
STUCK_FAILED_SQL = (
    "(CASE WHEN s.outcome = 'retrying' AND s.created_at < now() - "
    f"interval '{RETRY_STUCK_SECONDS} seconds' THEN 'failed' ELSE s.outcome END)"
)

#: The range of the Results tab and of the chat (task 6103): the answers from
#: one instant on. NULL is each answer. The list, the counts and the deals all
#: take it, so one range has one cohort: a won deal counts when its answer is in
#: the range, whenever it was won.
_SINCE_SQL = (
    "AND (CAST(:since AS timestamptz) IS NULL OR s.created_at >= CAST(:since AS timestamptz))"
)
_SUBMISSIONS_SQL = (
    f"SELECT s.id, s.created_at, {STUCK_FAILED_SQL} AS outcome, s.tag, s.utm, "
    "s.record_kind, s.record_id, s.page_url, s.answers "
    f"FROM crm_form_submissions s WHERE s.form_id = CAST(:id AS uuid) {_SINCE_SQL} "
    "AND (CAST(:after_at AS timestamptz) IS NULL "
    "     OR (s.created_at, s.id) < (CAST(:after_at AS timestamptz), CAST(:after_id AS uuid))) "
    f"AND (NOT CAST(:failed AS boolean) OR {STUCK_FAILED_SQL} = 'failed') "
    "ORDER BY s.created_at DESC, s.id DESC LIMIT :limit"
)


#: The count of the stored submissions of one form for each source tag. The
#: Results tab reads it with ``?detail=1`` (CRM-M10-UX-2).
_SUBMISSION_COUNTS_SQL = (
    "SELECT s.tag, count(*) AS n FROM crm_form_submissions s "
    f"WHERE s.form_id = CAST(:id AS uuid) {_SINCE_SQL} GROUP BY s.tag"
)


#: The distinct deals that the answers of one form made, for each source tag
#: and in all (WF-5a, task 6091, ``CRM_FORM_RESULTS_ORGS``). An answer reaches a
#: deal in two ways: its record is a deal, or its record is a lead that became
#: a deal (``converted_deal_id``). The inner join to ``crm_deals`` drops a deal
#: that an admin deleted. A record of a module, a contact or an unconverted lead
#: is no deal. ``count(DISTINCT)`` counts two answers of one deal once. ``won``
#: counts the deals whose status has the type ``won``. The grand total is the
#: ``GROUPING`` row, because the sum of the tags would count a deal twice when
#: its answers carry two tags. The org terms repeat what RLS does.
_SUBMISSION_DEALS_SQL = (
    "SELECT k.tag, GROUPING(k.tag) AS whole, count(DISTINCT d.id) AS deals, "
    "count(DISTINCT d.id) FILTER (WHERE st.type = 'won') AS won "
    "FROM (SELECT s.organization_id, s.tag, CASE s.record_kind WHEN 'deal' THEN s.record_id "
    "WHEN 'lead' THEN l.converted_deal_id END AS deal_id "
    "FROM crm_form_submissions s LEFT JOIN crm_leads l ON s.record_kind = 'lead' "
    "AND l.id = s.record_id AND l.organization_id = s.organization_id "
    f"WHERE s.form_id = CAST(:id AS uuid) {_SINCE_SQL}) k "
    "JOIN crm_deals d ON d.id = k.deal_id AND d.organization_id = k.organization_id "
    "LEFT JOIN crm_deal_statuses st ON st.id = d.status_id "
    "AND st.organization_id = d.organization_id "
    "GROUP BY GROUPING SETS ((k.tag), ())"
)


async def _load(db: Any, form_id: str, *, lock: bool = False) -> Any:
    sql = _LOAD_SQL + (" FOR UPDATE" if lock else "")
    row = (await db.execute(text(sql), {"id": form_id})).first()
    if row is None:
        raise _not_found()
    return row


#: The notices of the forms of one org (UX-1c, task 5558): each live or old
#: form with a ``failed`` submission of the last :data:`FAILED_NOTICE_DAYS`
#: days (a stuck ``retrying`` row counts as ``failed``, UX-1b), and each live form whose stored posts of this UTC day reached its
#: daily cap. A form past ``closes_at`` takes no post, so it is never full.
#: The day is the day of the cap count of ``public_form``. One row
#: for each form. It reads no answer and no visitor value. The join and the
#: filter name the organization, and ``crm_form_submissions_form_idx`` serves
#: the range of each form.
_NOTICES_SQL = (
    "SELECT f.id, f.name, "
    "(date_trunc('day', now() AT TIME ZONE 'UTC'))::date AS day, "
    f"count(*) FILTER (WHERE {STUCK_FAILED_SQL} = 'failed') AS failed, "
    f"max(s.created_at) FILTER (WHERE {STUCK_FAILED_SQL} = 'failed') AS failed_at, "
    "(f.status = 'live' AND (f.closes_at IS NULL OR f.closes_at > now()) "
    "  AND count(*) FILTER (WHERE s.created_at >= "
    "  (date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC')) >= f.daily_cap) "
    "  AS full_today, "
    "max(s.created_at) AS last_at "
    "FROM crm_forms f JOIN crm_form_submissions s "
    "  ON s.organization_id = f.organization_id AND s.form_id = f.id "
    "  AND s.created_at >= now() - make_interval(days => :days) "
    "WHERE f.organization_id = CAST(:org AS uuid) AND f.deleted_at IS NULL "
    "GROUP BY f.id "
    f"HAVING count(*) FILTER (WHERE {STUCK_FAILED_SQL} = 'failed') > 0 "
    "  OR (f.status = 'live' AND (f.closes_at IS NULL OR f.closes_at > now()) "
    "  AND count(*) FILTER (WHERE s.created_at >= "
    "  (date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC')) >= f.daily_cap) "
    "ORDER BY max(s.created_at) DESC, f.id LIMIT :limit"
)
#: How long a ``failed`` submission stays in the bell.
FAILED_NOTICE_DAYS = 7
#: The forms that our staff closed lately (:func:`take_down`), the newest first.
#: ``idx_crm_change_log_at`` serves the range of the org.
_TAKEN_SQL = (
    "SELECT c.entity_id AS id, f.name, c.after ->> 'taken_down' AS reason, max(c.at) AS at "
    "FROM crm_change_log c LEFT JOIN crm_forms f ON f.organization_id = c.organization_id "
    "  AND CAST(f.id AS text) = c.entity_id "
    "WHERE c.organization_id = CAST(:org AS uuid) AND c.area = 'form' AND c.via = 'system' "
    "  AND c.actor_email = :actor AND c.after ->> 'taken_down' IS NOT NULL "
    "  AND c.at >= now() - make_interval(days => :days) "
    "GROUP BY 1, 2, 3 ORDER BY 4 DESC LIMIT :limit"
)


async def my_form_notices(user: UserContext, *, limit: int) -> list[dict[str, Any]]:
    """The form notices of the caller (UX-1c). The needs source ``crm_forms``
    calls it, and it is the only reader. Only a CRM admin gets one, because
    only an admin can change a live form (FX-13). It opens ONE tenant session,
    and the tenant is the bound one, never a request value. The caller has
    applied the forms flag and the CRM access rule.

    Each row is ``{form_id, name, day, failed, failed_at, full_today,
    last_at}``. ``name`` is the text of a member, never of a visitor.
    ``limit`` bounds the count of forms.
    """
    if not user.has_permission(ADMIN_PERMISSION):
        return []
    async with _tenant_session() as db:
        org = current_tenant()
        if not org:
            return []
        rows = (await db.execute(text(_NOTICES_SQL), {
            "org": str(org), "days": FAILED_NOTICE_DAYS, "limit": max(1, int(limit)),
        })).fetchall()
    return [{
        "form_id": str(r.id), "name": r.name, "day": r.day, "failed": int(r.failed),
        "failed_at": r.failed_at, "full_today": bool(r.full_today), "last_at": r.last_at,
    } for r in rows]


async def my_taken_down(user: UserContext, *, limit: int) -> list[dict[str, Any]]:
    """The forms that our own staff closed lately (:func:`take_down`), the newest
    first, for a CRM admin. The needs source ``crm_forms`` calls it, also in an
    org that is off the forms flag: the company must read it in each state. It
    opens ONE tenant session, and the tenant is the bound one.

    Each row is ``{form_id, name, reason, at}``. ``name`` is None for a form
    that is gone."""
    if not user.has_permission(ADMIN_PERMISSION):
        return []
    async with _tenant_session() as db:
        org = current_tenant()
        if not org:
            return []
        rows = (await db.execute(text(_TAKEN_SQL), {
            "org": str(org), "actor": change_log.STAFF_ACTOR, "days": TAKEN_NOTICE_DAYS,
            "limit": max(1, int(limit)),
        })).fetchall()
    return [{"form_id": str(r.id), "name": r.name, "reason": r.reason, "at": r.at} for r in rows]


# ── The cursor ──────────────────────────────────────────────────────────────


def encode_cursor(at: datetime, row_id: Any) -> str:
    raw = json.dumps([at.isoformat(), str(row_id)]).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str | None) -> tuple[datetime | None, str | None]:
    """``(at, id)`` of a cursor, or ``(None, None)``. A bad cursor is 422."""
    if not cursor:
        return None, None
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        at_text, row_id = json.loads(raw)
        at = datetime.fromisoformat(at_text)
        return at, str(uuid.UUID(row_id))
    except (ValueError, TypeError, binascii.Error, json.JSONDecodeError):
        raise _refused("bad_cursor", "The page cursor is not valid.") from None


# ── The routes ──────────────────────────────────────────────────────────────

_GATE = [Depends(flags.require_crm_forms)]


@router.get("/forms", dependencies=_GATE)
async def list_forms(
    status: str | None = Query(default=None),
    cursor: str | None = Query(default=None, max_length=200),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One page of the forms of the caller's org, newest change first. A
    deleted form is not in the list."""
    if status is not None and status not in STATUSES:
        raise _refused("bad_status", "A status is draft, live, paused or closed.")
    after_at, after_id = decode_cursor(cursor)
    async with _tenant_session() as db:
        rows = (await db.execute(text(_LIST_SQL), {
            "status": status, "after_at": after_at, "after_id": after_id,
            "limit": PAGE_SIZE + 1,
        })).fetchall()
        page = rows[:PAGE_SIZE]
        drafts = flags.form_draft_allowed(current_tenant())
        waits = {str(r.id) for r in (await db.execute(text(_HAS_PENDING_SQL), {
            "ids": [str(r.id) for r in page]})).fetchall()} if drafts and page else set()
    items = [{
        "id": str(r.id), "name": r.name, "target": r.target, "status": r.status,
        "submissions_7d": int(r.submissions_7d), "submissions_total": int(r.submissions_total),
        "updated_at": _iso(r.updated_at),
        "seen_host": next((s["host"] for s in form_seen.shown(r.seen_on, r.allowed_origins)), None),
        **({"has_pending": str(r.id) in waits} if drafts else {}),
    } for r in page]
    more = len(rows) > PAGE_SIZE
    return {"items": items,
            "next_cursor": encode_cursor(page[-1].updated_at, page[-1].id) if more else None}


def _no_kit(out: dict[str, Any]) -> dict[str, Any]:
    """A target field with no type of the kit, for an org off its flag (WF-3d)."""
    return {**out, "types": [t for t in out["types"] if t not in form_kit.TYPES]}


@router.get("/forms/targets", dependencies=_GATE)
async def list_targets(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Each form target, with the fields that a form field may map to."""
    items: list[dict[str, Any]] = []
    async with _tenant_session() as db:
        kit = flags.form_kit_allowed(current_tenant())
        for target in await form_targets.org_targets(db):
            fields = await target.fields(db)
            items.append({"target_id": target.target_id, "label": target.label,
                          "fields": [f.out() if kit else _no_kit(f.out()) for f in fields]})
    return {"items": items}


@router.post("/forms", status_code=201, dependencies=_GATE)
async def create_form(request: Request, user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Save a new draft form. A member with CRM access drafts."""
    member = _member(user)
    via = await change_log.via_of(request)
    try:
        body = FormIn.model_validate(await _read_json(request))
    except ValidationError as exc:
        raise _bad_body(exc) from None
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        check_kit(body)
        await check_picture(db, body)
        values = await check_form(db, body, member)
        values["landing"] = await landing_value(db, body)
        values["confirmation_mail"] = await check_mail(db, user, body.confirmation_mail, None)
        row = (await db.execute(text(_INSERT_SQL), {**values, "created_by": member})).first()
        await _log_form(db, user, via, str(row.id), action=change_log.CREATE,
                        ladder=change_log.COMPANY,
                        summary=f"Made the form {change_log.quoted(row.name)}",
                        after=history_values(row))
        out = await _out(db, row)
    _log.info("crm.forms.created", form_id=str(row.id), target=row.target)
    return out


@router.get("/forms/{form_id}", dependencies=_GATE)
async def get_form(form_id: str, user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """One form of the caller's org. A deleted form is 404."""
    fid = _form_id(form_id)
    async with _tenant_session() as db:
        row = await _load(db, fid)
        return await _out(db, row)


def moved_keys(body: FormIn, current: dict[str, Any]) -> list[str]:
    """Each key of :data:`TARGET_KEYS` that *body* changes. *current* is
    :func:`_form_in_of` of the stored form."""
    given = body.model_dump(include=set(TARGET_KEYS))
    return [k for k in TARGET_KEYS if given[k] != current[k]]


async def _check_move(db: Any, row: Any, user: UserContext) -> None:
    """The rule of a move (WF-2a). A draft with no answer moves freely. Else a
    CRM admin moves it, in any state but closed."""
    if row.status == "draft" and (await db.execute(
            text(_HAS_SUBMISSION_SQL), {"id": str(row.id)})).first() is None:
        return
    if row.status == "closed":
        raise _refused("form_closed", "This form is closed, so it takes no more answers.",
                       status=409)
    if not user.has_permission(ADMIN_PERMISSION):
        raise _refused("form_live",
                       "This form has answers. Ask a CRM admin to change where they go.",
                       status=409)


def version_of(raw: dict[str, Any]) -> int:
    """The ``version`` that a change names, or 422."""
    version = raw.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise RequestValidationError([{"type": "missing", "loc": ("body", "version"),
                                       "msg": "A change needs the version of the form."}])
    return version


def refuse_unknown_keys(sent: dict[str, Any], *loc: str) -> None:
    """422 for a key that is no key of a form."""
    unknown = sorted(set(sent) - set(FORM_KEYS))
    if unknown:
        raise RequestValidationError([{"type": "extra_forbidden", "loc": (*loc, k),
                                       "msg": "This key is not a key of a form."} for k in unknown])


def refuse_stale(row: Any, version: int) -> None:
    """409 ``version_conflict`` when the stored form is not *version* (FX-13)."""
    if int(row.version) != version:
        raise _refused("version_conflict",
                       "Someone changed this form. Load it again, then save.",
                       status=409, version=int(row.version))


async def save_change(db: Any, user: UserContext, via: str, row: Any,
                      sent: dict[str, Any]) -> Any:
    """The ONE write of a change of a form: the PATCH, the module that a
    form makes (``form_new_module.py``, WF-2d) and the Update of a live form
    (``form_versions.py``, WF-3c). *row* is the form ``FOR UPDATE``,
    and the caller checked the admin rule and the version. *sent* holds the
    keys that change. Returns the new row.

    It runs the rule of a move (WF-2a), the checks of a save, and the checks of
    a publish for a live or paused form. Then it writes the form, the sites of
    its door, and one Change history row."""
    fid, member = str(row.id), _member(user)
    # LP-3: the parts of a page that this release does not know go back as they are.
    sent, later = dict(sent), []
    if "landing" in sent:
        sent["landing"], later = form_landing.set_aside(sent["landing"], row.landing)
    try:
        body = FormIn.model_validate({**_form_in_of(row), **sent})
    except ValidationError as exc:
        raise _bad_body(exc) from None
    check_kit(body, row)
    await check_picture(db, body, row)
    moved = moved_keys(body, _form_in_of(row))
    if moved:
        await _check_move(db, row, user)
    if row.status in ("live", "paused"):
        values = await check_publish(db, body, member)
    else:
        values = await check_form(db, body, member)
    values["landing"] = await landing_value(db, body, row, sent="landing" in sent, later=later)
    values["confirmation_mail"] = await check_mail(
        db, user, body.confirmation_mail, form_mail.stored_block(row.confirmation_mail))
    updated = (await db.execute(text(_UPDATE_SQL), {**values, "id": fid})).first()
    if row.door_id is not None and list(values["allowed_origins"]) != list(row.allowed_origins or []):
        try:
            await public_door.set_door_origins(db, str(row.door_id), values["allowed_origins"])
        except public_door.DoorMissing:
            raise _door_missing() from None
    before, after = change_log.diff(history_values(row), history_values(updated))
    # A save that changes no value writes no row: a row of the history can
    # never be removed, so it must name what changed.
    if after:
        await _log_form(db, user, via, fid, action=change_log.CHANGE, ladder=change_log.COMPANY,
                        summary=(f"Changed the form {change_log.quoted(updated.name)}: "
                                 f"{', '.join(after)}"),
                        before=before, after=after)
    if moved:
        _log.info("crm.forms.moved", form_id=fid, keys=moved, status=str(row.status))
    return updated


@router.patch("/forms/{form_id}", dependencies=_GATE)
async def patch_form(form_id: str, request: Request,
                     user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Change the keys of a form. The body holds ``version`` (FX-13). A form
    that is not a draft needs a CRM admin. A live or paused form takes the
    checks of a publish. A change of where the answers go is a move
    (:func:`_check_move`)."""
    _member(user)
    fid = _form_id(form_id)
    via = await change_log.via_of(request)
    raw = await _read_json(request)
    if not isinstance(raw, dict):
        raise RequestValidationError([{"type": "dict_type", "loc": ("body",),
                                       "msg": "The body is an object."}])
    version = version_of(raw)
    sent = {k: v for k, v in raw.items() if k != "version"}
    refuse_unknown_keys(sent, "body")
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        row = await _load(db, fid, lock=True)
        if row.status != "draft":
            _require_admin(user)
        refuse_stale(row, version)
        await refuse_pending(db, fid, sent, _form_in_of(row))
        updated = await save_change(db, user, via, row, sent)
        return await _out(db, updated)


async def _publish_version(request: Request) -> int | None:
    """The ``version`` of the form that a publish names, or None. The card of
    the chat and the confirm of the Forms tab show one version, so a publish of
    another one is refused (WF-6a). A call with no body names none."""
    raw = await _read_json(request)
    if raw is None:
        return None
    version = raw.get("version") if isinstance(raw, dict) else None
    if (not isinstance(raw, dict) or set(raw) - {"version"} or isinstance(version, bool)
            or not isinstance(version, int | None)):
        raise RequestValidationError([{"type": "int_type", "loc": ("body", "version"),
                                       "msg": "A publish takes the version of the form only."}])
    return version


@router.post("/forms/{form_id}/publish", dependencies=_GATE)
async def publish_form(form_id: str, request: Request,
                       user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Make a form live: a draft opens its door, a paused form takes posts
    again. A live form answers with no change. A draft and a paused form
    take the checks of a publish. A body ``{"version"}`` publishes that version
    only (WF-6a). A CRM admin only."""
    _require_admin(user)
    member = _member(user)
    fid = _form_id(form_id)
    shown = await _publish_version(request)
    via = await change_log.via_of(request)
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        row = await _load(db, fid, lock=True)
        if row.status == "closed":
            raise _refused("form_closed", "This form is closed.", status=409)
        if shown is not None and int(row.version) != shown:
            raise _refused("version_conflict",
                           "Someone changed this form. Load it again, then publish.",
                           status=409, version=int(row.version))
        if row.status == "live":
            return await _out(db, row)
        body = FormIn.model_validate(_form_in_of(row))
        values = await check_publish(db, body, member)
        if row.status == "paused":
            resumed = (await db.execute(text(_STATUS_SQL), {"status": "live", "id": fid})).first()
            await _log_status(db, user, via, row, resumed, verb="Published",
                              ladder=change_log.ALWAYS_ASK)
            return await _out(db, resumed)
        door_id, token = await public_door.create_door(
            db, kind=DOOR_KIND, ref_id=fid, allowed_origins=values["allowed_origins"],
            created_by=member)
        live = (await db.execute(text(_PUBLISH_SQL), {"door": door_id, "token": token,
                                                      "id": fid})).first()
        await _log_status(db, user, via, row, live, verb="Published",
                          ladder=change_log.ALWAYS_ASK)
        out = await _out(db, live)
    _log.info("crm.forms.published", form_id=fid)
    return out


@router.post("/forms/{form_id}/pause", dependencies=_GATE)
async def pause_form(form_id: str, request: Request,
                     user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Stop the posts of a live form for a time. The door stays live, so the
    page can say so (S3). A CRM admin only."""
    _require_admin(user)
    fid = _form_id(form_id)
    via = await change_log.via_of(request)
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        row = await _load(db, fid, lock=True)
        if row.status == "closed":
            raise _refused("form_closed", "This form is closed.", status=409)
        if row.status == "draft":
            raise _refused("form_not_live", "This form is not live.", status=409)
        if row.status == "paused":
            return await _out(db, row)
        paused = (await db.execute(text(_STATUS_SQL), {"status": "paused", "id": fid})).first()
        await _log_status(db, user, via, row, paused, verb="Paused", ladder=change_log.COMPANY)
        return await _out(db, paused)


@router.post("/forms/{form_id}/close", dependencies=_GATE)
async def close_form(form_id: str, request: Request,
                     user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Close a live or paused form for good. The door stays live, so the
    page can say "This form is closed" (S3). A CRM admin only."""
    _require_admin(user)
    fid = _form_id(form_id)
    via = await change_log.via_of(request)
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        row = await _load(db, fid, lock=True)
        if row.status == "closed":
            raise _refused("form_closed", "This form is closed.", status=409)
        if row.status == "draft":
            raise _refused("form_not_live", "This form is not live.", status=409)
        closed = (await db.execute(text(_STATUS_SQL), {"status": "closed", "id": fid})).first()
        await _log_status(db, user, via, row, closed, verb="Closed", ladder=change_log.ALWAYS_ASK)
        return await _out(db, closed)


# ── Taking a form off the public host (our own staff) ───────────────────────

#: The key of ``after`` that holds why our staff closed a form (``_TAKEN_SQL``).
TAKEN_DOWN = "taken_down"
#: The most letters of the reason, and the days that it stays in the bell.
REASON_MAX = 300
TAKEN_NOTICE_DAYS = 30


def clean_reason(value: str) -> str | None:
    """Why our staff closed a form, as one line, or None for no words."""
    line = " ".join(form_landing.seen_text(value).split())[:REASON_MAX].strip()
    return line if len(line) >= 3 else None


async def public_form(db: Any, form_id: str) -> dict[str, Any] | None:
    """What our staff reads of a form, before and after they close it. No
    answer, no field and no token. ``up`` is True while its link opens it. *db*
    is the session of its org."""
    row = (await db.execute(text(_LOAD_SQL), {"id": form_id})).first()
    return None if row is None else {
        "form_id": str(row.id), "form": row.name, "status": row.status,
        "up": await _door_up(db, row)}


async def _door_up(db: Any, row: Any) -> bool:
    return row.door_id is not None and await public_door.door_open(db, str(row.door_id))


async def take_down(db: Any, form_id: str, reason: str, staff: str = "") -> dict[str, Any] | None:
    """Close a form for good and close its public door, for our own staff
    (``routes/operator.py``). None when the org of *db* has no such form.

    The door goes too, so the link, the frame and a post get the flat 404 of the
    host. The "This form is closed" page is not enough here, because it shows
    the headline that the company wrote. Nothing opens a closed form again. A
    draft stays a draft with no door. The Change history row is the record, and
    the bell of the CRM admins reads it (:func:`my_taken_down`). It names the
    person, *staff*, for us only (``change_log.STAFF_KEY``). A repeat writes
    nothing.

    It has no CRM flag and no Mirror refusal, because a bad page must go down in
    each state of the company."""
    row = (await db.execute(text(_LOAD_SQL + " FOR UPDATE"), {"id": form_id})).first()
    if row is None:
        return None
    door = await _door_up(db, row)
    done = row.status in ("closed", "draft") and not door
    if not done:
        if row.status in ("live", "paused"):
            await db.execute(text(_STATUS_SQL), {"status": "closed", "id": form_id})
        if door:
            await public_door.close_door(db, str(row.door_id))
        await change_log.log_change(db, _Staff(), change_log.Change(
            area=HISTORY_AREA, action=change_log.CHANGE, ladder=change_log.ALWAYS_ASK,
            # ``branded`` takes a literal only, never the words of a person.
            summary=(branded("Metorite closed the form")
                     + f" {change_log.quoted(row.name)}: {reason}"),
            entity_id=form_id, before={"status": row.status},
            after={"status": "closed", TAKEN_DOWN: reason,
                   **({change_log.STAFF_KEY: staff} if staff else {})},
            reversible=False), via="system")
    return {"form_id": form_id, "form": row.name, "already_closed": done}


class _Staff:
    """Our own staff, as the actor of a Change history row."""

    email = change_log.STAFF_ACTOR


@router.post("/forms/{form_id}/rotate-token", dependencies=_GATE)
async def rotate_form_token(form_id: str, request: Request,
                            user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Give a live or paused form a new token. The old token gives the flat
    404 at once (FX-42). A CRM admin only. The history row holds the words
    ``old`` and ``new``, never a token."""
    _require_admin(user)
    fid = _form_id(form_id)
    via = await change_log.via_of(request)
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        row = await _load(db, fid, lock=True)
        if row.status == "closed":
            raise _refused("form_closed", "This form is closed.", status=409)
        if row.status == "draft":
            raise _refused("form_not_live", "This form is not live.", status=409)
        try:
            token = await public_door.rotate_door(db, str(row.door_id))
        except public_door.DoorMissing:
            raise _door_missing() from None
        await db.execute(text(_TOKEN_SQL), {"token": token, "id": fid})
        await _log_form(db, user, via, fid, action=change_log.CHANGE, ladder=change_log.ALWAYS_ASK,
                        summary=f"Made a new link for the form {change_log.quoted(row.name)}",
                        before={"token": "old"}, after={"token": "new"})
    _log.info("crm.forms.token_rotated", form_id=fid)
    return {"token": token}


@router.post("/forms/{form_id}/confirmation-mail/approve", dependencies=_GATE)
async def approve_confirmation_mail(form_id: str, request: Request,
                                    user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """Approve the text of the thank-you mail of a form (S13b, B2). The body
    holds ``version``. Only a CRM admin who owns the mailbox of the block
    approves. A later change of the block clears the approval."""
    _require_admin(user)
    member = _member(user)
    fid = _form_id(form_id)
    via = await change_log.via_of(request)
    raw = await _read_json(request)
    version = raw.get("version") if isinstance(raw, dict) else None
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise RequestValidationError([{"type": "missing", "loc": ("body", "version"),
                                       "msg": "An approval needs the version of the form."}])
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        if not flags.forms_mail_allowed(current_tenant()):
            raise _refused("mail_off", "Thank-you mail is off for your company.", status=409)
        row = await _load(db, fid, lock=True)
        if int(row.version) != version:
            raise _refused("version_conflict",
                           "Someone changed this form. Load it again, then save.",
                           status=409, version=int(row.version))
        block = form_mail.stored_block(row.confirmation_mail)
        mailbox = (block or {}).get("mailbox_account_id")
        if block is None or not mailbox:
            raise _refused("mailbox_required",
                           "Pick the mailbox that sends the thank-you mail.")
        if not await form_mail.owns_mailbox(db, str(mailbox), str(user.email or "")):
            raise _not_mailbox_owner()
        approved = form_mail.approve_block(block, member)
        updated = (await db.execute(text(_MAIL_SQL), {"mail": json.dumps(approved),
                                                      "id": fid})).first()
        await _log_status(db, user, via, row, updated, verb="Approved the thank-you mail of",
                          ladder=change_log.ALWAYS_ASK)
        out = await _out(db, updated)
    _log.info("crm.forms.mail_approved", form_id=fid)
    return out


@router.delete("/forms/{form_id}", status_code=204, dependencies=_GATE)
async def delete_form(form_id: str, request: Request,
                      user: UserContext = Depends(get_current_user)) -> Response:
    """Delete a draft or a closed form. The delete is soft: the submissions
    stay, and the door row closes. A live or paused form is 409 ``form_live``.
    A member deletes a draft. A closed form needs a CRM admin."""
    fid = _form_id(form_id)
    via = await change_log.via_of(request)
    async with _tenant_session() as db:
        await _refuse_mirror(db)
        row = await _load(db, fid, lock=True)
        if row.status != "draft":
            _require_admin(user)
        if row.status in ("live", "paused"):
            raise _refused("form_live", "Close this form first, then delete it.", status=409)
        await db.execute(text(_DELETE_SQL), {"id": fid})
        if row.door_id is not None:
            try:
                await public_door.close_door(db, str(row.door_id))
            except public_door.DoorMissing:
                raise _door_missing() from None
        await _log_form(db, user, via, fid, action=change_log.DELETE,
                        ladder=change_log.ALWAYS_ASK,
                        summary=f"Deleted the form {change_log.quoted(row.name)}",
                        before=history_values(row))
    _log.info("crm.forms.deleted", form_id=fid)
    return Response(status_code=204)


@router.get("/forms/{form_id}/submissions", dependencies=_GATE)
async def list_submissions(
    form_id: str,
    cursor: str | None = Query(default=None, max_length=200),
    detail: bool = Query(default=False),
    counts_only: bool = Query(default=False, alias="counts"),
    since: str | None = Query(default=None, max_length=40),
    failed: bool = Query(default=False),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One page of the submissions of one form, newest first. The answers are
    not in the list, so the chat tool never reads them. The Results tab sends
    ``detail=1``. Then each item also holds ``page_url`` and ``answers`` (by
    field key, outside data), and the answer holds ``counts``: the ``total``
    and one count for each source tag. ``counts`` is the whole form, never the
    page. While the org is on ``CRM_FORM_RESULTS_ORGS`` (WF-5a), ``counts``
    also holds ``deals`` and ``won``, in all and for each tag. The chat tool
    sends ``counts=1`` for the counts with no answer text. While the org is off
    the flag, ``counts=1`` changes nothing, and the body is as before.

    ``since`` (task 6103) is a date or a time with its offset. The items, the
    counts and the deals are then of the answers from that instant on, and
    ``counts.since`` names it. A date starts at 00:00 UTC, as each day of a form
    does (the daily cap, the bell). It needs the same flag: off it, ``since``
    changes nothing.

    While the org is on ``CRM_FORM_RETRY_ORGS``, ``failed=1`` gives the failed
    answers only, as the bell counts them, and ``detail=1`` adds ``can_retry``:
    True for a CRM admin (UX-1b2, ``form_again.py``)."""
    fid = _form_id(form_id)
    after_at, after_id = decode_cursor(cursor)
    counts: list[Any] = []
    deals: list[Any] = []
    results = flags.form_results_allowed(current_tenant())
    floor = _since(since) if results else None
    # A page after the first asks for no counts, because the client keeps the first ones.
    want = (detail or (counts_only and results)) and not (cursor and not counts_only)
    async with _tenant_session() as db:
        await _load(db, fid)
        rows = (await db.execute(text(_SUBMISSIONS_SQL), {
            "id": fid, "after_at": after_at, "after_id": after_id, "limit": PAGE_SIZE + 1,
            "since": floor,
            "failed": failed and flags.form_retry_allowed(current_tenant()),
        })).fetchall()
        if want:
            binds = {"id": fid, "since": floor}
            counts = list((await db.execute(text(_SUBMISSION_COUNTS_SQL), binds)).fetchall())
            if results:
                deals = list((await db.execute(text(_SUBMISSION_DEALS_SQL), binds)).fetchall())
    page = rows[:PAGE_SIZE]
    items = [{
        "id": str(r.id), "created_at": _iso(r.created_at), "outcome": r.outcome, "tag": r.tag,
        "utm": _json(r.utm),
        "record": ({"kind": r.record_kind, "id": str(r.record_id)}
                   if r.record_id is not None else None),
        **({"page_url": r.page_url, "answers": _json(r.answers) or {}} if detail else {}),
    } for r in page]
    more = len(rows) > PAGE_SIZE
    out: dict[str, Any] = {
        "items": items,
        "next_cursor": encode_cursor(page[-1].created_at, page[-1].id) if more else None}
    if want:
        out["counts"] = {
            "total": sum(int(c.n) for c in counts),
            "by_tag": sorted(({"tag": c.tag, "count": int(c.n)} for c in counts),
                             key=lambda c: (-c["count"], str(c["tag"] or ""))),
        }
        if results:
            _put_deals(out["counts"], deals)
        if floor is not None:
            out["counts"]["since"] = floor.isoformat()
    if detail and flags.form_retry_allowed(current_tenant()):
        out["can_retry"] = user.has_permission(ADMIN_PERMISSION)
    return out


def _since(value: str | None) -> datetime | None:
    """The first instant of a range, in UTC. A date is its start in UTC, and a
    time with no offset is UTC. Anything else is a 422."""
    if not (value or "").strip():
        return None
    try:
        when = datetime.fromisoformat(value.strip())
        return when.replace(tzinfo=UTC) if when.tzinfo is None else when.astimezone(UTC)
    except (ValueError, OverflowError):
        raise HTTPException(status_code=422, detail=(
            "'since' is a date such as 2026-12-05, or a time with its offset.")) from None


def _put_deals(counts: dict[str, Any], rows: list[Any]) -> None:
    """Add ``deals`` and ``won`` to the counts of one form (WF-5a). The row
    with ``whole`` set is the form in all. A tag with no deal reads 0."""
    by_tag = {r.tag: r for r in rows if not r.whole}
    whole = next((r for r in rows if r.whole), None)
    counts["deals"] = int(whole.deals) if whole is not None else 0
    counts["won"] = int(whole.won) if whole is not None else 0
    for item in counts["by_tag"]:
        r = by_tag.get(item["tag"])
        item["deals"] = int(r.deals) if r is not None else 0
        item["won"] = int(r.won) if r is not None else 0
