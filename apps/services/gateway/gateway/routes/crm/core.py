"""CRM routes — the shared kernel.

The leaf module: it imports nothing from its siblings except ``flags``, the
kill switch (WS-53 CRM-0), and ``access``, the access rule (WS-53 CRM-T5).
Both are leaves too. It owns the shared
``router``, the entity registry, the Pydantic models, the row→model mapper, the
list contract, and the small set of SQL helpers every feature module builds on.
Spec: ``project-docs/specs/crm_app.md`` sections 3 and 4 (WS-26a).

Two things here are load-bearing and worth stating once:

**The engine.** This package makes **zero** ``create_async_engine`` calls. It
consumes ``gateway.db`` — the shared seam BO-10 asked for and D-CRM-4 records —
and ``routes/tasks/core.py`` was converted to the same seam in the same change
as the proof it works.

**Sort keys are an allowlist, never interpolation.** Every identifier that
reaches an f-string in this module comes from a literal we wrote (a table name,
an entry in :attr:`Entity.sorts`, a model field name); every value the caller
supplies is a bound parameter. An unknown sort key is a 422, not a slower query
— trycompai's ``resolveOrderBy`` lesson, and the one place a list endpoint
usually grows an injection.

**Visibility.** CRM data is org-visible to ``feature:crm`` holders in v1 and
``owner_email`` is *assignment*, not an ACL (D-CRM-3, a departure recorded per
``user_management_contract.md`` §7). So there is deliberately no owner
predicate here and no 404-not-403 scoping — unlike ``routes/notes``, where the
opposite decision is equally deliberate. Do not "fix" one to look like the
other without changing the decision first. Since WS-53 CRM-T5, ``access.py``
decides which ``feature:crm`` holders may open the CRM at all. It does not
filter rows.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any, NamedTuple
from uuid import UUID

from acb_auth import require_feature_router
from acb_common import get_logger, name_match

# The shared seam (BO-10 / D-CRM-4 → MT-1c/H2). `_tenant_session` IS
# `acb_common.db.tenant_session`, aliased per-package for the same reason
# `_get_db` was: every request-handler submodule imports it from here BY NAME,
# which is the seam `tests/unit/_crm_fakes.bind_db` patches per module. The
# tenant comes from the request context — bound centrally in
# `_with_resolved_access` — so no call site passes one (H2). A call outside a
# bound request raises `TenantUnbound` rather than defaulting: fail closed,
# never "the usual org".
#
# `_get_db` stays exported for ONE non-request leaf: `sync_zoho`, the sync
# engine, which no path reaches until CRM-Z5 rebuilds it per tenant. WS-53
# CRM-T3 moved the other two leaves to `tenant_session(org)`: `auto_lead`
# takes the tenant the email hook bound, and `broker_handlers` takes the
# tenant the `approve` call bound. Each passes that tenant by value.
from acb_common.db import current_tenant
from fastapi import APIRouter, Depends, HTTPException
from gateway.db import get_db as _get_db  # noqa: F401
from gateway.db import tenant_session as _tenant_session  # noqa: F401
from gateway.routes.crm.access import require_crm_access
from gateway.routes.crm.flags import (
    mirror_journey_allowed,
    require_crm_enabled,
    stage_edit_allowed,
)
from pydantic import BaseModel, Field
from sqlalchemy import text

_log = get_logger("gateway.crm")

#: The kill switch goes FIRST (WS-53 CRM-0). FastAPI runs router dependencies
#: in list order, so an organization outside ``CRM_ORGS`` gets 404 before the
#: feature gate can answer 403. Fence: ``tests/unit/test_crm_kill_switch.py``.
#:
#: The access rule goes THIRD (WS-53 CRM-T5): ``crm_settings.access`` picks
#: who of the ``feature:crm`` holders may open the CRM, and an admin always
#: passes. Fence: ``tests/unit/test_crm_access.py``.
router = APIRouter(
    prefix="/crm", tags=["crm"],
    dependencies=[
        Depends(require_crm_enabled),
        require_feature_router("crm"),
        Depends(require_crm_access),
    ],
)

#: The `source` vocabulary, mirrored from the CHECK constraint in migration 144.
#: Kept here so a bad value is a 422 at the boundary rather than an IntegrityError
#: 500 from the driver. CRM-FORMS S2 (task 4936): migration 612 widens the CHECK
#: of the four record tables with `form`, the source of a record that a web
#: form makes (S3). Fence: ``tests/unit/test_crm_forms_r8.py``.
SOURCES: tuple[str, ...] = ("manual", "import", "email", "agent", "form")

#: `crm_*_statuses.type` — the machine-readable class the pipeline rules key off.
STATUS_TYPES: tuple[str, ...] = ("open", "ongoing", "on_hold", "won", "lost")

#: Status types that close a record (§3.6: entering one stamps `closed_at`).
CLOSING_TYPES: tuple[str, ...] = ("won", "lost")

#: Status types whose deals are IN the pipeline, and therefore the only ones
#: weighted ₹ is summed over (D-CRM-10 / §5.1). `won` is *closed* revenue and
#: never pipeline; `lost` is nothing; and `on_hold` — the fifth type §5.1's
#: prose never mentions — is deliberately excluded too: a deal nobody is
#: working is not a forecast, and counting it at its stage's prior is how a
#: pipeline number stays high while the quarter empties.
WEIGHTED_TYPES: tuple[str, ...] = ("open", "ongoing")

#: The weighted-₹ aggregate — ONE expression, shared by every forecast surface.
#:
#: It lives here rather than beside its first caller because it now has two
#: (``pipeline.get_pipeline`` and ``reports``), and a second copy would defeat
#: ``tests/unit/_crm_fakes.py::_WEIGHTED_SUM_RE``, which reads the formula OUT
#: of the statement text precisely so a drifted copy changes the test's answer
#: rather than agreeing with itself. Import it; never retype it (WS-26g).
#:
#: ``COALESCE(probability, :stage_probability)`` is §5.1's inheritance rule read
#: at query time: the deal's own probability is what forecast math reads
#: (D-CRM-10), and a NULL only survives on rows that predate a move — which is
#: every imported deal, i.e. most of the live board. Reading those as 0% would
#: zero the forecast on exactly the rows the forecast is about.
#:
#: It also cannot be derived from a page of rows: ``get_pipeline`` caps ``rows``
#: at ``per_lane`` and the browser sends no cap, so a rows-derived figure would
#: silently under-report exactly the busy lane somebody is looking at.
#:
#: Cross-language twin: ``lib/board.ts::weightedDeal``/``weightedRows``. The one
#: fixture both sides read is ``tests/fixtures/crm_weighted_parity.json`` — two
#: independently typed tables are not parity.
WEIGHTED_SQL = (
    "COALESCE(SUM(amount * COALESCE(probability, :stage_probability) / 100.0), 0) "
    "AS weighted"
)

#: The deal columns a stage may demand before a deal is allowed to ENTER it
#: (WS-26h, §5.1 system 3) — an allowlist, validated when `required_fields` is
#: written rather than when it is read.
#:
#: An allowlist and not free text because the column is user-managed through
#: the settings grid: a typo'd name would name a column no deal can ever carry,
#: and the lane it guards would refuse every move with a message about a field
#: that does not exist. Validating on the way IN means the bad value never
#: reaches the row, so no lane can be bricked by a save.
#:
#: All four are nullable columns on `crm_deals` that a human fills in — which
#: is the whole population a requirement can sensibly name. `status_id` is not
#: here (it is what the move sets), nor is any NOT NULL column (already
#: guaranteed), nor `probability` (D-CRM-10 inherits it from the stage, so
#: demanding it would demand something the platform is about to supply).
STAGE_REQUIREABLE_FIELDS: tuple[str, ...] = (
    "amount", "expected_close_date", "company_id", "owner_email",
)

#: The lead columns a lead status may demand before a lead may ENTER it (CRX
#: 9d, task 6150, migration 762). The same rule as the deal list above: each
#: one is a nullable column of ``crm_leads`` that a person fills in. The name
#: of the lead is not here (it is never empty), nor is ``status_id`` (the move
#: sets it). Only an org on ``CRM_STAGE_RULES_ORGS`` may store one.
#:
#: Cross-language twin: ``lib/board.ts::LEAD_REQUIREABLE_FIELDS``. Fence:
#: ``tests/unit/test_crm_stage_discipline_parity.py``.
LEAD_STAGE_REQUIREABLE_FIELDS: tuple[str, ...] = (
    "email", "phone", "organization_name", "lead_source", "owner_email",
)

#: The prefix of a field that the company made, in ``required_fields`` (CRX
#: 9d): ``custom.<key>`` names the key of a ``crm_field_defs`` row of the
#: entity. Only an org on ``CRM_STAGE_RULES_ORGS`` may store one.
REQUIRED_CUSTOM_PREFIX = "custom."

#: Each fixed field that a stage may need, in the words a person reads, with
#: the kind of input that a dialog asks it with (CRX 9d). The labels of
#: ``lib/board.ts`` say the same words.
REQUIREABLE_FIELD_WORDS: dict[str, dict[str, tuple[str, str]]] = {
    "crm_deal_statuses": {
        "amount": ("Amount", "number"),
        "expected_close_date": ("Expected close date", "date"),
        "company_id": ("Company", "company"),
        "owner_email": ("Owner", "email"),
    },
    "crm_lead_statuses": {
        "email": ("Email", "email"),
        "phone": ("Phone", "phone"),
        "organization_name": ("Company", "text"),
        "lead_source": ("Lead source", "text"),
        "owner_email": ("Owner", "email"),
    },
}

#: `crm_activities.type`, mirrored from the same migration.
ACTIVITY_TYPES: tuple[str, ...] = (
    "note", "call", "meeting", "task", "status_change", "system",
)

MAX_PAGE_SIZE = 100


# ── Models ──────────────────────────────────────────────────────────────────
#
# Output model field names are the table's column names, 1:1, so `row_to_model`
# can map any row generically. Input models are all-optional: the same model
# serves POST and PATCH, with the create-time requirements declared once on the
# Entity (`required`) and checked in `records.py`. Two near-identical models per
# entity is the shape that drifts.

class MirrorFields(BaseModel):
    """What a provider mirror adds to a record on the wire (WS-53 CRM-Z6).

    The UI reads ``ext_source`` to lock a mirrored record's fields. ``custom``
    holds the provider fields that have no native column.
    """

    ext_source: str | None = None
    ext_id: str | None = None
    ext_modified_at: str | None = None
    #: The link to the record in the provider's own app ("Open in Zoho"). It is
    #: NOT a column: :func:`attach_ext_urls` computes it from the connection of
    #: the organization, and it stays ``None`` until the sync has read the org
    #: domain (WS-53 CRM-Q1).
    ext_url: str | None = None
    custom: dict = {}


class OrganizationModel(MirrorFields):
    id: str
    name: str
    website: str | None = None
    industry: str | None = None
    no_of_employees: int | None = None
    annual_revenue: float | None = None
    phone: str | None = None
    email: str | None = None
    address: dict | None = None
    description: str | None = None
    linkedin_url: str | None = None
    owner_email: str | None = None
    source: str = "manual"
    zoho_id: str | None = None
    last_activity_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class OrganizationIn(BaseModel):
    name: str | None = None
    website: str | None = None
    industry: str | None = None
    no_of_employees: int | None = None
    annual_revenue: float | None = None
    phone: str | None = None
    email: str | None = None
    address: dict | None = None
    description: str | None = None
    linkedin_url: str | None = None
    owner_email: str | None = None
    source: str | None = None
    #: CRM-C4a: a partial map of custom key to value. See :class:`CustomMerge`.
    custom: dict[str, Any] | None = None
    #: CRX 11a: the place, an object of ``country_code``, ``state_name``,
    #: ``district``, ``city`` and ``pin``. Any value passes here, as an unknown
    #: key did before the slice. ``places.resolve`` checks it, on the flag only.
    place: Any = None


class ContactModel(MirrorFields):
    id: str
    first_name: str
    last_name: str | None = None
    email: str | None = None
    phone: str | None = None
    mobile: str | None = None
    title: str | None = None
    company_id: str | None = None
    description: str | None = None
    linkedin_url: str | None = None
    owner_email: str | None = None
    source: str = "manual"
    zoho_id: str | None = None
    last_activity_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class ContactIn(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    phone: str | None = None
    mobile: str | None = None
    title: str | None = None
    company_id: str | None = None
    description: str | None = None
    linkedin_url: str | None = None
    owner_email: str | None = None
    source: str | None = None
    #: CRM-C4a: a partial map of custom key to value. See :class:`CustomMerge`.
    custom: dict[str, Any] | None = None
    #: CRX 11a: the place, an object of ``country_code``, ``state_name``,
    #: ``district``, ``city`` and ``pin``. Any value passes here, as an unknown
    #: key did before the slice. ``places.resolve`` checks it, on the flag only.
    place: Any = None


class LeadModel(MirrorFields):
    id: str
    first_name: str | None = None
    last_name: str | None = None
    lead_name: str
    email: str | None = None
    phone: str | None = None
    mobile: str | None = None
    organization_name: str | None = None
    website: str | None = None
    industry: str | None = None
    no_of_employees: int | None = None
    annual_revenue: float | None = None
    status_id: str | None = None
    #: NOT a column — the status name, projected by :func:`project_joined`
    #: (WS-53 CRM-X1). ``None`` on a row read straight from ``crm_leads``.
    status_name: str | None = None
    lead_source: str | None = None
    owner_email: str | None = None
    #: CRX 10b: why a rule gave the lead its owner ("Rule 1: source Expo"). Left
    #: out for each lead that no rule placed, so its body is as before.
    owner_reason: str | None = Field(default=None, exclude_if=lambda value: value is None)
    description: str | None = None
    lost_reason_id: str | None = None
    lost_note: str | None = None
    converted_at: str | None = None
    converted_contact_id: str | None = None
    converted_organization_id: str | None = None
    converted_deal_id: str | None = None
    #: CRM-M4b: the lead pipeline. Left out for a lead on the default lead
    #: list, so the body of such a lead is as before.
    pipeline_id: str | None = Field(default=None, exclude_if=lambda value: value is None)
    source: str = "manual"
    zoho_id: str | None = None
    last_activity_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class LeadIn(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    lead_name: str | None = None
    email: str | None = None
    phone: str | None = None
    mobile: str | None = None
    organization_name: str | None = None
    website: str | None = None
    industry: str | None = None
    no_of_employees: int | None = None
    annual_revenue: float | None = None
    status_id: str | None = None
    lead_source: str | None = None
    owner_email: str | None = None
    description: str | None = None
    lost_reason_id: str | None = None
    lost_note: str | None = None
    #: CRM-M4b: the lead pipeline of a NEW lead. A PATCH that changes it is a 422.
    pipeline_id: str | None = None
    source: str | None = None
    #: CRM-C4a: a partial map of custom key to value. See :class:`CustomMerge`.
    custom: dict[str, Any] | None = None
    #: CRX 11a: the place, an object of ``country_code``, ``state_name``,
    #: ``district``, ``city`` and ``pin``. Any value passes here, as an unknown
    #: key did before the slice. ``places.resolve`` checks it, on the flag only.
    place: Any = None


class DealModel(MirrorFields):
    id: str
    name: str
    company_id: str | None = None
    #: NOT a column — projected by the LEFT JOIN in :func:`project_joined` so a
    #: kanban card can print the account name without the browser client-side
    #: joining a paged organization list against it (WS-26c done-when 2). A row
    #: read straight from ``crm_deals`` leaves it None, which is the honest
    #: answer for a deal with no organization.
    organization_name: str | None = None
    #: The deal pipeline (WS-53 CRM-Q2). ``None`` for a deal that no pipeline holds.
    pipeline_id: str | None = None
    status_id: str | None = None
    #: NOT a column — the stage name, projected by :func:`project_joined`
    #: (WS-53 CRM-X1). ``None`` on a row read straight from ``crm_deals``.
    status_name: str | None = None
    status_changed_at: str | None = None
    amount: float | None = None
    currency: str = "INR"
    probability: int | None = None
    expected_close_date: str | None = None
    closed_at: str | None = None
    lost_reason_id: str | None = None
    lost_note: str | None = None
    next_step: str | None = None
    lead_id: str | None = None
    owner_email: str | None = None
    description: str | None = None
    source: str = "manual"
    zoho_id: str | None = None
    last_activity_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class DealIn(BaseModel):
    name: str | None = None
    company_id: str | None = None
    pipeline_id: str | None = None
    status_id: str | None = None
    amount: float | None = None
    currency: str | None = None
    probability: int | None = None
    expected_close_date: str | None = None
    lost_reason_id: str | None = None
    lost_note: str | None = None
    next_step: str | None = None
    lead_id: str | None = None
    owner_email: str | None = None
    description: str | None = None
    source: str | None = None
    #: CRM-C4a: a partial map of custom key to value. See :class:`CustomMerge`.
    custom: dict[str, Any] | None = None


class ActivityModel(MirrorFields):
    id: str
    type: str
    subject: str | None = None
    body: str | None = None
    occurred_at: str | None = None
    due_at: str | None = None
    completed_at: str | None = None
    lead_id: str | None = None
    deal_id: str | None = None
    contact_id: str | None = None
    company_id: str | None = None
    #: CRM-Q23a: the generic module record of a mirrored activity whose parent
    #: is a custom module (``crm_module_records``). Only the sync sets it.
    module_record_id: str | None = None
    created_by: str | None = None
    meta: dict | None = None
    zoho_id: str | None = None
    created_at: str | None = None


class StatusModel(BaseModel):
    """A stage or a lead status on the wire.

    ``position``, ``probability`` and ``color`` carry the EFFECTIVE value
    (WS-53 CRM-C3, ``crm_platform.md`` §20.6 item 5): the overlay value when an
    admin set one, else the source value. So each reader of the old shape gets
    the effective value with no change. The ``source_*`` and ``ui_*`` fields
    serve the settings grid and the lane order.
    """

    id: str
    name: str
    color: str = "gray"
    position: int = 0
    type: str = "open"
    is_default: bool = False
    #: Deal statuses only — a lead status has no win probability.
    probability: int | None = None
    #: WS-26h — the fields a record must carry before it may ENTER this stage,
    #: drawn from :data:`STAGE_REQUIREABLE_FIELDS`. CRX 9d (migration 762): a
    #: lead status has the column too, drawn from
    #: :data:`LEAD_STAGE_REQUIREABLE_FIELDS`, and a name may be
    #: ``custom.<key>``. Only an org on ``CRM_STAGE_RULES_ORGS`` stores one of
    #: those, so for each other org a lead status holds ``[]``, as before.
    required_fields: list[str] = []
    #: Deal statuses only (WS-26h) — days a deal may sit here before its card
    #: wears an age badge. ``None`` = this stage never rots.
    max_dwell_days: int | None = None
    #: Deal statuses only (WS-53 CRM-Q2) — the forecast category as the provider
    #: names it ("Pipeline", "Closed Won"). ``None`` for a native stage.
    forecast_category: str | None = None
    #: CRM-C3: the values the source gave — Zoho in Mirror mode, the admin in
    #: Native mode. ``source_probability`` is the stored value on both kinds.
    source_position: int = 0
    source_probability: int | None = None
    source_color: str = "gray"
    #: CRM-C3: the overlay as stored. ``None`` means "not set", so the source
    #: value applies. ``ui_probability`` is ``None`` until an admin sets it.
    ui_position: int | None = None
    ui_probability: int | None = None
    ui_color: str | None = None
    #: CRM-C3: no picker offers a hidden row, except as the current value.
    hidden: bool = False
    #: CRM-C3: when the Zoho picklist stopped listing the value, else ``None``.
    source_gone_at: datetime | None = None
    #: CRM-C3: the id of the Zoho picklist value, else ``None``.
    ext_id: str | None = None
    #: CRM-C3: True when a row of this kind has ``ui_position``, so an admin
    #: order applies to the lanes.
    admin_order: bool = False


class LostReasonModel(BaseModel):
    id: str
    label: str
    position: int = 0
    #: CRM-C3: no picker offers a hidden reason. The only overlay column of a
    #: lost reason, so a Mirror admin may set it.
    hidden: bool = False


class ListResponse(BaseModel):
    """The one list shape every collection endpoint returns."""

    rows: list[dict]
    total: int
    #: CRX 2b (task 6056): the key of a filter on a value group or on one value
    #: of it → the stored values that it counted. Absent without such a filter.
    matched: dict[str, list[str]] | None = Field(
        default=None, exclude_if=lambda value: value is None)
    #: CRX 10c (task 6190): set only when "Best first" ranked the newest
    #: ``lead_points.MAX_RANKED`` leads and the filters match more. Absent otherwise.
    ranked_cap: int | None = Field(
        default=None, exclude_if=lambda value: value is None)


# ── Entity registry ─────────────────────────────────────────────────────────

#: The WHERE clause of an OPEN lead (CRM-Q5). A native lead is converted while the
#: deal it became exists (§3.3/B6). A mirrored lead is converted when Zoho says so,
#: because Zoho allows a conversion with no deal, and the deal can be absent here.
#: The second half avoids ``IS NOT NULL`` on purpose: the CRM test fake reads each
#: ``IS [NOT] NULL`` as a plain filter, so a comparison keeps it one clause.
OPEN_LEAD_SQL = (
    "converted_deal_id IS NULL "
    "AND NOT COALESCE(ext_source > '' AND converted_at > '-infinity'::timestamptz, false)"
)


@dataclass(frozen=True)
class RelatedSearch:
    """A ``?q=`` match on the names of a related table (CRM-X1, HRD-18a).

    :func:`related_hits` reads each one ONCE for a request, before the list
    query. So the count, the page and each lane of the board share one read,
    and the list query holds no sub-select. Each text is a constant of THIS
    module, never caller text. FORCE RLS keeps each read in the tenant of the
    session.
    """

    #: The FROM of the read, with its aliases.
    source: str
    #: The name columns that a word matches, by the aliases of :attr:`source`.
    columns: tuple[str, ...]
    #: Each link: an expression of :attr:`source`, and the column of the
    #: entity that its value fills.
    links: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class RelatedHits:
    """What each word of ``?q=`` reaches through a name (HRD-18a).

    One dict for each word of :func:`search_words`: a column of the entity,
    and the values that the word reaches in it. :func:`related_hits` builds
    the exact hits. The near pass builds its own, of the near names.
    """

    words: tuple[dict[str, tuple[str, ...]], ...] = ()


@dataclass(frozen=True)
class Entity:
    """One CRM record type, and everything generic code needs to know about it."""

    slug: str
    table: str
    #: Singular, capitalised — what a 404 calls this record ("Lead not found").
    label: str
    #: The column in ``crm_activities`` that points at this entity.
    activity_column: str
    model: type[BaseModel]
    payload: type[BaseModel]
    #: Fields a POST must supply. PATCH never re-checks them.
    required: tuple[str, ...]
    #: Wire sort key → the SQL expression it is allowed to order by. This dict
    #: IS the allowlist: anything not a key here is a 422.
    sorts: dict[str, str]
    default_sort: str
    #: Columns ``?q=`` matches with ILIKE.
    search: tuple[str, ...] = ()
    #: The names of related tables that ``?q=`` matches too (WS-53 CRM-X1,
    #: HRD-18a). :func:`search_where` adds each one to the OR group of each
    #: word, beside :attr:`search`.
    related_search: tuple[RelatedSearch, ...] = ()
    #: Phone columns that ``?q=`` also matches on their digits alone, so
    #: "98450 12345" finds "+91-98450-12345" (CRM-X1 review round 1). Each
    #: name is a constant of this module, never caller text.
    phone_search: tuple[str, ...] = ()
    #: The statuses table this entity's ``status_id`` points at, if any.
    status_table: str | None = None
    #: Leads only: default lists hide converted rows (§3.3). ``?include_converted``
    #: brings them back rather than a second endpoint.
    hides_converted: bool = False
    #: Child tables a DELETE takes with it, as ``(table, fk_column)``. Reported
    #: in the delete response — R7/R8: a destructive route names what cascaded.
    cascades: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    #: The Zoho module this entity's rows live in (WS-26b, §7.1's mapping
    #: table). Declared HERE rather than in a second dict beside the sync
    #: engine so "which Zoho module is a deal" has one answer that the
    #: importer, the sync engine and the delete path all read.
    zoho_module: str | None = None
    #: What ``crm_zoho_tombstones.entity_type`` calls this entity — singular,
    #: matching ``crm_status_changes``' vocabulary rather than the URL slug.
    zoho_entity_type: str | None = None
    #: Display columns that live on a *related* table and are projected onto
    #: every listed row by :func:`project_joined`, as
    #: ``(output_name, "<alias>.<column>")``. Empty for entities that need no
    #: join — the statement is then byte-identical to the un-joined one.
    joined_columns: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    #: The ``LEFT JOIN`` that supplies :attr:`joined_columns`. Written against
    #: the derived table ``base`` (see :func:`project_joined`) so the join can
    #: never make an unqualified column in a WHERE clause ambiguous.
    join_sql: str = ""


_TIMESTAMP_SORTS = {
    "created_at": "created_at",
    "updated_at": "updated_at",
    "last_activity_at": "last_activity_at",
}

ORGANIZATIONS = Entity(
    slug="organizations",
    table="crm_companies",
    label="Organization",
    activity_column="company_id",
    model=OrganizationModel,
    payload=OrganizationIn,
    required=("name",),
    sorts={"name": "name", "owner_email": "owner_email", **_TIMESTAMP_SORTS},
    default_sort="last_activity_at",
    search=("name", "email", "website", "phone"),
    phone_search=("phone",),
    cascades=(("crm_activities", "company_id"),),
    # Zoho calls an organization an Account — the one place that rename lives.
    zoho_module="Accounts",
    zoho_entity_type="organization",
)

CONTACTS = Entity(
    slug="contacts",
    table="crm_contacts",
    label="Contact",
    activity_column="contact_id",
    model=ContactModel,
    payload=ContactIn,
    required=("first_name",),
    sorts={
        "first_name": "first_name", "last_name": "last_name", "email": "email",
        "owner_email": "owner_email", **_TIMESTAMP_SORTS,
    },
    default_sort="last_activity_at",
    search=("first_name", "last_name", "email", "phone", "mobile"),
    phone_search=("phone", "mobile"),
    cascades=(
        ("crm_activities", "contact_id"),
        ("crm_deal_contacts", "contact_id"),
    ),
    zoho_module="Contacts",
    zoho_entity_type="contact",
)

LEADS = Entity(
    slug="leads",
    table="crm_leads",
    label="Lead",
    activity_column="lead_id",
    model=LeadModel,
    payload=LeadIn,
    required=(),  # lead_name is computed, never demanded — see compute_lead_name
    sorts={
        "lead_name": "lead_name", "email": "email", "owner_email": "owner_email",
        "status_id": "status_id", "annual_revenue": "annual_revenue",
        "converted_at": "converted_at", **_TIMESTAMP_SORTS,
    },
    default_sort="created_at",
    search=("lead_name", "email", "organization_name", "phone", "mobile"),
    phone_search=("phone", "mobile"),
    status_table="crm_lead_statuses",
    hides_converted=True,
    cascades=(("crm_activities", "lead_id"),),
    zoho_module="Leads",
    zoho_entity_type="lead",
    # The list draws the status by name (CRM-X1).
    joined_columns=(("status_name", "st.name"),),
    join_sql=" LEFT JOIN crm_lead_statuses st ON st.id = base.status_id",
)

DEALS = Entity(
    slug="deals",
    table="crm_deals",
    label="Deal",
    activity_column="deal_id",
    model=DealModel,
    payload=DealIn,
    required=("name",),
    sorts={
        "name": "name", "amount": "amount", "probability": "probability",
        "expected_close_date": "expected_close_date", "closed_at": "closed_at",
        "status_changed_at": "status_changed_at", "owner_email": "owner_email",
        **_TIMESTAMP_SORTS,
    },
    default_sort="last_activity_at",
    search=("name", "next_step"),
    # A deal also matches the name of its company (CRM-X1), the names of its
    # contacts and the name of its source lead (HRD-18a). A lead is the
    # source when it converted into the deal, or when the deal names it.
    # FORCE RLS keeps each inner read in the tenant of the session.
    related_search=(
        RelatedSearch(
            source="crm_companies c", columns=("c.name",),
            links=(("c.id", "company_id"),),
        ),
        RelatedSearch(
            source="crm_contacts c JOIN crm_deal_contacts dc ON dc.contact_id = c.id",
            columns=("c.first_name", "c.last_name"),
            links=(("dc.deal_id", "id"),),
        ),
        RelatedSearch(
            source="crm_leads l", columns=("l.lead_name",),
            links=(("l.converted_deal_id", "id"), ("l.id", "lead_id")),
        ),
    ),
    status_table="crm_deal_statuses",
    cascades=(
        ("crm_activities", "deal_id"),
        ("crm_deal_contacts", "deal_id"),
    ),
    zoho_module="Deals",
    zoho_entity_type="deal",
    # A kanban card prints the account name. Serving it here rather than in the
    # browser is not an optimisation: the org list the client would join
    # against is paged at 100, so a board with the 101st organization on it
    # would render blank labels that look like missing data (WS-26c dw 2).
    # The list and the board draw the stage by name (CRM-X1).
    joined_columns=(("organization_name", "org.name"), ("status_name", "st.name")),
    join_sql=(
        " LEFT JOIN crm_companies org ON org.id = base.company_id"
        " LEFT JOIN crm_deal_statuses st ON st.id = base.status_id"
    ),
)

#: URL segment → entity. The segment is matched against this dict, never
#: interpolated, so `/crm/{entity}/…` cannot name a table we did not choose.
ENTITIES: dict[str, Entity] = {
    e.slug: e for e in (LEADS, DEALS, CONTACTS, ORGANIZATIONS)
}

#: ``crm_status_changes.event`` of the birth of a record in its first stage
#: (CRX 4a). It is no stage change, so each reader of moves
#: leaves it out. The other event is ``move``, the column default, so a writer
#: that names no event writes a move.
EVENT_ENTERED = "entered"

#: The log rows of a Mirror org that no screen shows yet (CRX 7a): the moves of
#: the sync and of the Zoho history. Slice 7b shows them. A read of the log that
#: answers in Mirror mode puts this in its WHERE. Native rows always pass.
SHOWN_MOVES_SQL = (
    "NOT (COALESCE(crm_status_changes.origin, '') IN "
    "('mirror', 'zoho_history') AND EXISTS (SELECT 1 FROM crm_settings t "
    "WHERE t.organization_id = crm_status_changes.organization_id AND t.mode = 'mirror'))"
)

#: Activity target column → the table whose recency that target drives.
#: :func:`record_activity` bumps through this, so no caller can forget to.
TABLE_BY_ACTIVITY_TARGET: dict[str, str] = {
    e.activity_column: e.table for e in ENTITIES.values()
}


# ── System fields (WS-53 CRM-C4a) ───────────────────────────────────────────

@dataclass(frozen=True)
class SystemField:
    """One fixed column of an entity, as the field studio shows it.

    ``type`` is a type word of the studio (``crm_platform.md`` §20.7 item 1).
    ``lookup_target`` names the entity slug that a lookup column points at.
    """

    key: str
    label: str
    type: str
    lookup_target: str | None = None


def _sf(key: str, label: str, type_: str, target: str | None = None) -> SystemField:
    return SystemField(key=key, label=label, type=type_, lookup_target=target)


#: The fixed columns of each entity that a member can see and edit, in the
#: order the studio starts with (§20.7 item 3). The studio shows them beside
#: the custom fields. An admin may change their label, order, section and
#: ``visible``, and the first such edit writes a ``crm_field_defs`` row with
#: ``is_system = true``. The studio cannot delete or retype one. A column in
#: :attr:`Entity.required` stays required. ``test_crm_field_studio.py`` checks
#: that each key is a field of the entity's input model.
SYSTEM_FIELDS: dict[str, tuple[SystemField, ...]] = {
    "leads": (
        _sf("first_name", "First name", "text"),
        _sf("last_name", "Last name", "text"),
        _sf("lead_name", "Lead name", "text"),
        _sf("email", "Email", "email"),
        _sf("phone", "Phone", "phone"),
        _sf("mobile", "Mobile", "phone"),
        _sf("organization_name", "Company", "text"),
        _sf("website", "Website", "url"),
        _sf("industry", "Industry", "text"),
        _sf("no_of_employees", "Employees", "number"),
        _sf("annual_revenue", "Annual revenue", "currency"),
        _sf("status_id", "Status", "select"),
        _sf("lead_source", "Lead source", "text"),
        _sf("owner_email", "Owner", "email"),
        _sf("description", "Description", "textarea"),
        _sf("lost_reason_id", "Lost reason", "select"),
        _sf("lost_note", "Lost note", "textarea"),
    ),
    "deals": (
        _sf("name", "Deal name", "text"),
        _sf("company_id", "Company", "lookup", "organizations"),
        _sf("pipeline_id", "Pipeline", "select"),
        _sf("status_id", "Stage", "select"),
        _sf("amount", "Amount", "currency"),
        _sf("currency", "Currency", "text"),
        _sf("probability", "Win chance", "percent"),
        _sf("expected_close_date", "Closing date", "date"),
        _sf("next_step", "Next step", "text"),
        _sf("lead_id", "Lead", "lookup", "leads"),
        _sf("owner_email", "Owner", "email"),
        _sf("description", "Description", "textarea"),
        _sf("lost_reason_id", "Lost reason", "select"),
        _sf("lost_note", "Lost note", "textarea"),
    ),
    "contacts": (
        _sf("first_name", "First name", "text"),
        _sf("last_name", "Last name", "text"),
        _sf("email", "Email", "email"),
        _sf("phone", "Phone", "phone"),
        _sf("mobile", "Mobile", "phone"),
        _sf("title", "Title", "text"),
        _sf("company_id", "Company", "lookup", "organizations"),
        _sf("linkedin_url", "LinkedIn", "url"),
        _sf("owner_email", "Owner", "email"),
        _sf("description", "Description", "textarea"),
    ),
    "organizations": (
        _sf("name", "Company name", "text"),
        _sf("website", "Website", "url"),
        _sf("industry", "Industry", "text"),
        _sf("no_of_employees", "Employees", "number"),
        _sf("annual_revenue", "Annual revenue", "currency"),
        _sf("phone", "Phone", "phone"),
        _sf("email", "Email", "email"),
        _sf("linkedin_url", "LinkedIn", "url"),
        _sf("owner_email", "Owner", "email"),
        _sf("description", "Description", "textarea"),
    ),
}


def system_field(slug: str, key: str) -> SystemField | None:
    """The system field *key* of the entity *slug*, or ``None``."""
    return next((f for f in SYSTEM_FIELDS.get(slug, ()) if f.key == key), None)


# ── Wire conversion ─────────────────────────────────────────────────────────

def wire(value: Any) -> Any:
    """One DB value → its JSON-safe form. UUIDs and instants become strings."""
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


def from_jsonb(value: Any) -> Any:
    """A ``JSONB`` column as the driver hands it back.

    Raw ``text()`` over asyncpg returns jsonb as a **string** — there is no
    declared column type to decode against — so a model field typed ``dict``
    would reject it. Same rule, same reason, as
    ``routes/tasks/core.py::_parse_jsonb``.
    """
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return None
    return value


def row_to_model(row: Any, model: type[BaseModel]) -> Any:
    """Map a DB row onto ``model`` by field name.

    Generic on purpose: the output models' fields ARE the table's columns, so a
    column added to a table and its model needs no mapper edit — and a column
    added to only one of the two shows up as a missing field rather than as a
    silently dropped value.
    """
    data = {
        name: (
            from_jsonb(getattr(row, name, None)) if name in JSONB_COLUMNS
            else wire(getattr(row, name, None))
        )
        for name in model.model_fields
    }
    if "custom" in data and data["custom"] is None:
        data["custom"] = {}  # NOT NULL in the table; a fake or a stale row may omit it
    return model(**data)


def row_to_dict(row: Any, model: type[BaseModel]) -> dict[str, Any]:
    return row_to_model(row, model).model_dump()


def status_wire(row: Any) -> StatusModel:
    """A ``crm_{lead,deal}_statuses`` row → its wire model.

    Not :func:`row_to_model`: every reader wants the same defensive defaults
    (a NULL ``color`` renders as grey, a missing ``position`` sorts first),
    and ``probability`` exists on deal statuses only.

    It lives here rather than beside a caller because there are now THREE —
    ``admin``, ``pipeline`` and ``reports`` — and three hand-kept copies of one
    projection is how one of them quietly stops reporting ``probability``,
    which is the number every forecast surface reads.
    """
    color = getattr(row, "color", "gray") or "gray"
    position = int(getattr(row, "position", 0) or 0)
    probability = getattr(row, "probability", None)
    return StatusModel(
        id=str(row.id),
        name=row.name,
        color=color,
        position=position,
        type=getattr(row, "type", "open"),
        is_default=bool(getattr(row, "is_default", False)),
        probability=probability,
        # `or []` covers both a lead-status row (no such column) and the window
        # R6 opens on deploy, where the running code meets a table that has not
        # got the column yet. Copied rather than aliased so a caller cannot
        # mutate the row's own list.
        required_fields=list(getattr(row, "required_fields", None) or []),
        max_dwell_days=getattr(row, "max_dwell_days", None),
        forecast_category=getattr(row, "forecast_category", None),
        # CRM-C3. A row read with ``SELECT *`` (a ``RETURNING *``, a test fake)
        # has no ``source_*`` column, and its own columns ARE the source.
        source_position=int(getattr(row, "source_position", position) or 0),
        source_probability=getattr(row, "source_probability", probability),
        source_color=getattr(row, "source_color", color) or "gray",
        ui_position=getattr(row, "ui_position", None),
        ui_probability=getattr(row, "ui_probability", None),
        ui_color=getattr(row, "ui_color", None),
        hidden=bool(getattr(row, "hidden", False)),
        source_gone_at=getattr(row, "source_gone_at", None),
        ext_id=getattr(row, "ext_id", None),
        admin_order=bool(getattr(row, "admin_order", False)),
    )


#: Where the rows with no ``ui_position`` sort once an admin ordered a kind
#: (CRM-C3, §20.6 item 12): after each ordered row, in source order. The order
#: route writes ``ui_position`` from 0 up, so the two ranges never meet.
ADMIN_ORDER_TAIL = 1_000_000


def _effective_columns(table: str, *, deal: bool, membership: str | None = None) -> str:
    """The SELECT list of one status table, over the alias ``s``.

    *membership* is the alias of a ``crm_pipeline_stages`` row of the read
    (CRM-M3b, D166). Then the win chance and the warning days come from that
    row, and a NULL there reads the stage row. The Mirror overlay
    ``ui_probability`` still wins over both."""
    # A scalar subquery with no WHERE: row level security binds it to the
    # tenant, and it reads the whole kind even when the outer read is a subset.
    ordered = f"(SELECT bool_or(o.ui_position IS NOT NULL) FROM {table} o)"
    columns = [
        "s.id", "s.name", "s.type", "s.is_default", "s.hidden", "s.ext_id",
        "s.source_gone_at", "s.ui_position", "s.ui_color",
        "s.position AS source_position", "s.color AS source_color",
        f"COALESCE({ordered}, false) AS admin_order",
        f"CASE WHEN s.ui_position IS NOT NULL THEN s.ui_position "
        f"WHEN {ordered} THEN {ADMIN_ORDER_TAIL} + s.position "
        "ELSE s.position END AS position",
        "COALESCE(s.ui_color, s.color) AS color",
    ]
    # Both kinds carry a win chance since migration 288 (CRM-U6).
    source = f"COALESCE({membership}.probability, s.probability)" if membership else "s.probability"
    columns += [
        "s.ui_probability", f"{source} AS source_probability",
        f"COALESCE(s.ui_probability, {source}) AS probability",
    ]
    if deal:
        dwell = (
            f"COALESCE({membership}.max_dwell_days, s.max_dwell_days)"
            if membership else "s.max_dwell_days"
        )
        columns += [
            "s.required_fields", f"{dwell} AS max_dwell_days", "s.forecast_category",
        ]
    else:
        # CRX 9d (migration 762): a lead status has the rules of a stage too.
        # It holds `[]` until an org on `CRM_STAGE_RULES_ORGS` sets one, so the
        # wire is the wire of before for each other org.
        columns.append("s.required_fields")
    return ", ".join(columns)


#: The ONE SELECT list of the effective and the source values of a status
#: (WS-53 CRM-C3, ``crm_platform.md`` §20.6 item 6). A read names its table
#: ``s``. No route computes an effective value on its own: the lanes of
#: ``GET /crm/pipeline``, the reports, ``GET /crm/pipelines`` and
#: ``GET /crm/statuses/{kind}`` all read this list, and :func:`status_wire`
#: maps it. ``ORDER BY position`` then sorts by the effective position, because
#: an ORDER BY name matches an output column first.
EFFECTIVE_STATUS_COLUMNS: dict[str, str] = {
    "crm_deal_statuses": _effective_columns("crm_deal_statuses", deal=True),
    "crm_lead_statuses": _effective_columns("crm_lead_statuses", deal=False),
}

#: CRM-M3b (D166, migration 513): the SELECT list of a deal stage ``s`` in one
#: deal pipeline, over its membership ``ps`` (``crm_pipeline_stages``). The win
#: chance is ``COALESCE(s.ui_probability, ps.probability, s.probability)``, and
#: the warning days are ``COALESCE(ps.max_dwell_days, s.max_dwell_days)``. A
#: read with no membership row (a LEFT JOIN that found none) reads the stage
#: row, as :data:`EFFECTIVE_STATUS_COLUMNS` does. ``GET /crm/statuses/{kind}``
#: keeps that list, because it serves the stage row.
PIPELINE_STAGE_COLUMNS = _effective_columns("crm_deal_statuses", deal=True, membership="ps")


async def read_statuses(db: Any, table: str) -> list[Any]:
    """Each row of one status table, with the effective values, in lane order."""
    return list((await db.execute(
        text(
            f"SELECT {EFFECTIVE_STATUS_COLUMNS[table]} FROM {table} s "
            "ORDER BY position, name"
        ),
        {},
    )).fetchall())


async def read_deal_stages(db: Any, pipeline_id: str | None = None) -> list[Any]:
    """Each deal stage, with the values of its membership of one deal pipeline,
    in lane order (CRM-M3b).

    The pipeline is *pipeline_id*, else the default deal pipeline: the board
    of all pipelines and the reports read the default one. A stage that the
    pipeline does not list reads its stage row. With no deal pipeline at all,
    this is :func:`read_statuses`."""
    target = pipeline_id or await default_pipeline_id(db)
    if not target:
        return await read_statuses(db, "crm_deal_statuses")
    return list((await db.execute(
        text(
            f"SELECT {PIPELINE_STAGE_COLUMNS} FROM crm_deal_statuses s "
            "LEFT JOIN crm_pipeline_stages ps ON ps.status_id = s.id "
            "AND ps.pipeline_id = CAST(:pipeline_id AS uuid) "
            "ORDER BY position, name"
        ),
        {"pipeline_id": str(target)},
    )).fetchall())


async def read_status(db: Any, table: str, status_id: str) -> Any | None:
    """One row of a status table, with the effective values, or ``None``."""
    return (await db.execute(
        text(
            f"SELECT {EFFECTIVE_STATUS_COLUMNS[table]} FROM {table} s "
            "WHERE s.id = CAST(:id AS uuid)"
        ),
        {"id": str(status_id)},
    )).fetchone()


def actor(user: Any) -> str:
    """The acting identity, from the authenticated context only (R3/R4).

    Never from a query parameter or a body field: ``created_by`` is what the
    timeline attributes an action to, and a client-supplied one would let a
    caller write history in somebody else's name.
    """
    email = (getattr(user, "email", None) or "").strip()
    return email or "anonymous"


def compute_lead_name(values: dict[str, Any]) -> str:
    """§3.3's fallback chain — a lead always renders as *something*.

    names → organization_name → email local-part → 'Unnamed lead'. A NOT NULL
    column with no computed fallback is how "Untitled" ends up in a pipeline.
    """
    explicit = (values.get("lead_name") or "").strip()
    if explicit:
        return explicit
    person = " ".join(
        part for part in (values.get("first_name"), values.get("last_name"))
        if (part or "").strip()
    ).strip()
    if person:
        return person
    org = (values.get("organization_name") or "").strip()
    if org:
        return org
    email = (values.get("email") or "").strip()
    if email and "@" in email:
        return email.split("@", 1)[0]
    return email or "Unnamed lead"


def lead_name_is_derived(values: dict[str, Any]) -> bool:
    """Does this lead's stored ``lead_name`` still equal its computed one?

    The question a PATCH has to answer before re-deriving: a name the fallback
    chain produced is the chain's to update, and a name somebody typed is not.
    Answered by recomputing rather than by a ``lead_name_is_custom`` column,
    because a flag has to be maintained by every writer — the importer, the
    agent tools, the sync engine — and the one that forgets it silently turns
    a hand-edited name back into "Unnamed lead" (WS-26c dw 3).

    The one accepted cost: hand-typing exactly what the chain would have
    produced leaves the name derived, and a later name change re-derives it.
    That produces the same string, so nobody can tell.
    """
    stored = (values.get("lead_name") or "").strip()
    return stored == compute_lead_name({**values, "lead_name": None})


# ── The list contract ───────────────────────────────────────────────────────

DIRECTIONS: dict[str, str] = {"asc": "ASC", "desc": "DESC"}

#: The fewest digits a query needs before a phone matches on digits alone.
#: Fewer would match nearly every number.
MIN_PHONE_DIGITS = 4

#: A ``?q=`` of more words than this is one phrase, as before HRD-18a. It
#: bounds the size of the SQL.
MAX_SEARCH_WORDS = 8

#: The longest ``?q=``, in characters. A longer one is a 422, never a slow
#: read (HRD-18a repair round: 5,000 characters took 33 s).
MAX_Q_CHARS = 200

#: The most rows of one near pass (HRD-18a). The pass answers page 1 only.
NEAR_LIMIT = 20

#: The most near rows that the ``also`` mode adds after the exact rows
#: (HRD-18a repair round). The chat must see «Sharat» beside «Sharath .».
NEAR_ALSO_LIMIT = 5

#: The most rows that the last read of a near pass orders by nearness.
NEAR_SCAN = 500

#: The near modes of a list read. ``fallback`` answers the near pass when the
#: exact read finds no row. ``also`` does that too, and when the exact read
#: has rows, it adds the near rows that are not exact.
NEAR_MODES = ("fallback", "also")


@dataclass(frozen=True)
class NearPlan:
    """The near pass of one list read (HRD-18a). :func:`run_list` runs it.

    ``clauses`` are the clauses of the list, with the exact search clause
    ``exact`` at ``search_at``. The pass reads candidates with the other
    clauses, judges them with ``acb_common.name_match``, and reads the near
    rows with each clause. ``also`` leaves the exact rows out.
    """

    q: str
    related: RelatedHits | None
    clauses: tuple[str, ...]
    search_at: int
    params: dict[str, Any]
    exact: str
    order_by: str
    limit: int
    also: bool = False


@dataclass(frozen=True)
class ListQuery:
    """A validated list request, rendered as SQL fragments + bound parameters.

    ``near`` is the near pass of HRD-18a, when the caller asked for one and
    the query allows one. :func:`run_list` runs it only when this query finds
    no row. ``also`` is the near pass without the exact rows (the ``also``
    mode), and :func:`run_list` runs it only when this query finds rows.
    """

    where: str
    order_by: str
    limit: int
    offset: int
    params: dict[str, Any]
    near: NearPlan | None = None
    also: NearPlan | None = None


def checked_uuid(value: str, what: str) -> str:
    """*value* as a canonical UUID string, or a 422 that names *what*."""
    try:
        return str(UUID(str(value)))
    except ValueError:
        raise HTTPException(
            status_code=422, detail=f"'{what}' is not a valid id.",
        ) from None


def search_words(q: str | None) -> list[str]:
    """The words of ``?q=`` (HRD-18a). Each word must match.

    A word holds a letter or a digit, so a lone dash is no word. A query with
    no such word, or with more than :data:`MAX_SEARCH_WORDS` words, is one
    phrase, as before HRD-18a. A query of more than :data:`MAX_Q_CHARS`
    characters is a 422.
    """
    phrase = (q or "").strip()
    if not phrase:
        return []
    if len(phrase) > MAX_Q_CHARS:
        raise HTTPException(
            status_code=422,
            detail=f"The search is longer than {MAX_Q_CHARS} characters.",
        )
    found = [w for w in phrase.split() if any(ch.isalnum() for ch in w)]
    if not found or len(found) > MAX_SEARCH_WORDS:
        return [phrase]
    return found


def clip_query(q: str | None) -> str:
    """*q* cut to :data:`MAX_Q_CHARS` characters at the last word bound.

    For a search that is no route: the command bar and the company search
    take a longer query (``retrieval/company.MAX_CHARS`` is 300), and a 422
    there would leave the CRM out. A list route keeps its 422 for a long
    ``?q=``. One word longer than the cap is cut at the cap.
    """
    phrase = " ".join((q or "").split())
    if len(phrase) <= MAX_Q_CHARS:
        return phrase
    head = phrase[:MAX_Q_CHARS + 1]
    cut = head.rfind(" ")
    return (head[:cut] if cut > 0 else head[:MAX_Q_CHARS]).strip()


def near_words(q: str | None) -> list[tuple[int, str]]:
    """The words of ``?q=`` that may match nearly, each with its index in
    :func:`search_words`. None when the query has more than
    ``name_match.NEAR_MAX_WORDS`` words: a long query gets no near pass, and
    neither does the one phrase of a query of more than
    :data:`MAX_SEARCH_WORDS` words."""
    tokens = [w for w in (q or "").split() if any(ch.isalnum() for ch in w)]
    if not name_match.near_query(tokens):
        return []
    return [(i, w) for i, w in enumerate(tokens) if name_match.near_eligible(w)]


def _value_arms(found: dict[str, tuple[str, ...]], key: str,
                params: dict[str, Any]) -> list[str]:
    """One ``= ANY`` arm for each column of *found* that holds a value. The
    column names are constants of this module, and the values are bound."""
    arms = []
    for column in sorted(found):
        if not found[column]:
            continue
        params[f"{key}_{column}"] = list(found[column])
        arms.append(f"{column} = ANY(CAST(:{key}_{column} AS uuid[]))")
    return arms


def _exact_arms(entity: Entity, i: int, related: RelatedHits | None,
                params: dict[str, Any]) -> list[str]:
    """The exact arms of word *i*: each search column, and its related hits."""
    arms = [f"{col} ILIKE :q{i}" for col in entity.search]
    if related is not None and i < len(related.words):
        arms += _value_arms(related.words[i], f"r{i}", params)
    return arms


def search_where(
    entity: Entity, q: str | None, *,
    related: RelatedHits | None = None, near: RelatedHits | None = None,
) -> tuple[str | None, dict[str, Any]]:
    """The ONE search predicate of ``?q=`` and its bound values (CRM-X1, HRD-18a).

    The list contract and the board read (``GET /crm/pipeline``) both call it,
    so a search finds the same deals on both. ``(None, {})`` when there is
    nothing to search for.

    Each word must match one search column or one related name: AND across
    the words, OR across the columns. A deal also matches the names of its
    company, its contacts and its source lead. Those come from *related*,
    which :func:`related_hits` read for this request, so the predicate holds
    no sub-select. An entity with related names refuses to build without them.
    *near* adds the near names of the near pass (:func:`run_list`).
    """
    found = search_words(q)
    if not found or not (entity.search or entity.related_search):
        return None, {}
    if entity.related_search and related is None:
        raise ValueError(
            f"{entity.slug}: read related_hits() first, so ?q= matches the "
            "related names",
        )
    params: dict[str, Any] = {}
    groups: list[str] = []
    for i, word in enumerate(found):
        params[f"q{i}"] = f"%{word}%"
        arms = _exact_arms(entity, i, related, params)
        if near is not None and i < len(near.words):
            arms += _value_arms(near.words[i], f"n{i}", params)
        groups.append(f"({' OR '.join(arms) or 'false'})")
    clause = " AND ".join(groups)
    digits = "".join(ch for ch in (q or "") if ch.isascii() and ch.isdigit())
    if entity.phone_search and len(digits) >= MIN_PHONE_DIGITS:
        # The digits are their own bound parameter. The column names are
        # constants of the entity. No index serves this, and none is
        # needed at the size of one tenant's CRM.
        params["q_digits"] = f"%{digits}%"
        phones = " OR ".join(
            f"regexp_replace({col}, '\\D', '', 'g') LIKE :q_digits"
            for col in entity.phone_search
        )
        clause = f"({clause}) OR {phones}"
    return f"({clause})", params


async def related_hits(db: Any, entity: Entity, q: str | None) -> RelatedHits:
    """What each word of ``?q=`` reaches through the related names of *entity*.

    One read of each :class:`RelatedSearch`, for all the words at once. The
    list, the board and the command bar call it before they build the
    predicate, in the session of their read. An entity with no related name
    gives no read.
    """
    found = search_words(q)
    hits: list[dict[str, set[str]]] = [{} for _ in found]
    if not found or not entity.related_search:
        return RelatedHits(tuple({} for _ in found))
    params = {f"q{i}": f"%{w}%" for i, w in enumerate(found)}
    for related in entity.related_search:
        flags = [
            "(" + " OR ".join(f"{col} ILIKE :q{i}" for col in related.columns) + ")"
            for i in range(len(found))
        ]
        picked = [f"{expr} AS link_{j}" for j, (expr, _col) in enumerate(related.links)]
        picked += [f"{flag} AS hit_{i}" for i, flag in enumerate(flags)]
        rows = (await db.execute(text(
            f"SELECT {', '.join(picked)} FROM {related.source} WHERE {' OR '.join(flags)}"
        ), params)).fetchall()
        for row in rows:
            for i in range(len(found)):
                if not getattr(row, f"hit_{i}", None):
                    continue
                for j, (_expr, column) in enumerate(related.links):
                    value = getattr(row, f"link_{j}", None)
                    if value is not None:
                        hits[i].setdefault(column, set()).add(str(value))
    return RelatedHits(tuple(
        {column: tuple(sorted(values)) for column, values in word.items()}
        for word in hits
    ))


def list_contract(
    entity: Entity,
    *,
    q: str | None = None,
    sort: str | None = None,
    direction: str = "desc",
    page: int = 1,
    page_size: int = 50,
    status_id: str | None = None,
    owner: str | None = None,
    source: str | None = None,
    pipeline_id: str | None = None,
    pipeline_takes_unset: bool = False,
    extra_where: tuple[str, ...] = (),
    extra_params: dict[str, Any] | None = None,
    near: bool | str = False,
    related: RelatedHits | None = None,
) -> ListQuery:
    """Validate one list request and render it. The same contract for all four.

    Raises 422 for an unknown sort key or direction. That is deliberately not a
    silent fall back to the default: a client sorting by a column it thinks
    exists and quietly getting `created_at` is a bug that survives review.

    *related* is the read of :func:`related_hits` for ``q``. An entity with
    related names needs it.

    ``near=True`` (or ``"fallback"``) adds the near pass of HRD-18a as
    ``ListQuery.near``, for page 1 of a query that :func:`near_words` allows.
    The pass keeps every other filter. It answers at most :data:`NEAR_LIMIT`
    rows, nearest first. ``near="also"`` adds ``ListQuery.also`` too: the same
    pass with the exact rows left out, at most :data:`NEAR_ALSO_LIMIT` rows.
    Only :func:`run_list` runs either, so an export and an aggregate stay
    exact.
    """
    column = entity.sorts.get(sort or entity.default_sort)
    if column is None:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Unknown sort key '{sort}' for {entity.slug}. "
                f"One of: {sorted(entity.sorts)}."
            ),
        )
    order = DIRECTIONS.get((direction or "").lower())
    if order is None:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown sort direction '{direction}'. One of: asc, desc.",
        )

    clauses: list[str] = list(extra_where)
    params: dict[str, Any] = dict(extra_params or {})

    search_at = len(clauses)
    search_clause, search_params = search_where(entity, q, related=related)
    if search_clause:
        clauses.append(search_clause)
        params.update(search_params)
    if status_id:
        if not entity.status_table:
            # Contacts and organizations have no pipeline. Ignoring the filter
            # would answer 200 with the WHOLE table for a caller who asked for
            # one lane — the same class of silent-wrong-answer as falling back
            # to the default sort key, and the one a UI reuses the shared list
            # component into (WS-26c dw 3).
            raise HTTPException(
                status_code=422,
                detail=(
                    f"{entity.slug} have no status pipeline, so '?status_id' "
                    "cannot filter them. Drop the parameter."
                ),
            )
        clauses.append("status_id = CAST(:status_id AS uuid)")
        params["status_id"] = status_id
    if pipeline_id and entity.table == "crm_leads":
        # CRM-M4b: one lead pipeline, or the default lead list, which holds
        # each lead with no pipeline.
        if pipeline_id.strip().lower() == DEFAULT_LEAD_LIST:
            clauses.append("pipeline_id IS NULL")
        else:
            clauses.append("pipeline_id = CAST(:pipeline_id AS uuid)")
            params["pipeline_id"] = checked_uuid(pipeline_id, "pipeline_id")
    elif pipeline_id:
        if entity.table != "crm_deals":
            raise HTTPException(
                status_code=422,
                detail=(
                    f"{entity.slug} have no pipeline, so '?pipeline_id' cannot "
                    "filter them. Drop the parameter."
                ),
            )
        clauses.append(pipeline_scope_sql(pipeline_takes_unset))
        params["pipeline_id"] = checked_uuid(pipeline_id, "pipeline_id")
    if owner:
        # R10 — email comparisons are case-insensitive on both sides.
        clauses.append("lower(owner_email) = :owner")
        params["owner"] = owner.strip().lower()
    if source:
        clauses.append("source = :source")
        params["source"] = source

    page = max(1, page)
    page_size = max(1, min(page_size, MAX_PAGE_SIZE))
    # `column` is a value from the entity's own allowlist and `order` is one
    # of two literals — neither is caller text.
    order_by = f"{column} {order} NULLS LAST, id {order}"
    mode = "fallback" if near is True else (near or "")
    if mode and mode not in NEAR_MODES:
        raise ValueError(f"unknown near mode {mode!r}")
    near_pass: NearPlan | None = None
    also_pass: NearPlan | None = None
    if mode and search_clause and page == 1 and near_words(q):
        near_pass = NearPlan(
            q=q or "", related=related, clauses=tuple(clauses), search_at=search_at,
            params=dict(params), exact=search_clause, order_by=order_by,
            limit=min(page_size, NEAR_LIMIT),
        )
        if mode == "also":
            also_pass = replace(near_pass, limit=NEAR_ALSO_LIMIT, also=True)
    return ListQuery(
        where=(" WHERE " + " AND ".join(clauses)) if clauses else "",
        order_by=order_by,
        limit=page_size,
        offset=(page - 1) * page_size,
        params=params,
        near=near_pass,
        also=also_pass,
    )


#: CRM-Q3 — the related lists of a record page. A company shows its contacts
#: and deals, and a contact shows its deals. Only these entities carry the link.
_COMPANY_FILTERABLE = frozenset({"contacts", "deals"})


def _uuid_param(name: str, value: str) -> str:
    """A UUID from the query string, or a 422 — never a database cast error."""
    try:
        return str(UUID(value))
    except ValueError:
        raise HTTPException(status_code=422, detail=f"'{name}' must be a UUID.") from None


def related_filters(
    entity: Entity, *, company_id: str | None, contact_id: str | None,
) -> tuple[tuple[str, ...], dict[str, Any]]:
    """The ``?company_id=`` and ``?contact_id=`` filters, as SQL and parameters.

    Refused with a 422 on an entity that has no such link. Ignoring the filter
    would answer 200 with the whole table, as ``?status_id`` is refused on
    contacts. The SQL is a literal here, and the id is a bound parameter.
    """
    clauses: list[str] = []
    bound: dict[str, Any] = {}
    if company_id:
        if entity.slug not in _COMPANY_FILTERABLE:
            raise HTTPException(
                status_code=422,
                detail=f"{entity.slug} have no company link, so '?company_id' "
                       "cannot filter them. Drop the parameter.",
            )
        clauses.append("company_id = CAST(:company_id AS uuid)")
        bound["company_id"] = _uuid_param("company_id", company_id)
    if contact_id:
        if entity.slug != "deals":
            raise HTTPException(
                status_code=422,
                detail=f"'?contact_id' filters deals only, not {entity.slug}. "
                       "Drop the parameter.",
            )
        clauses.append(
            "id IN (SELECT deal_id FROM crm_deal_contacts "
            "WHERE contact_id = CAST(:contact_id AS uuid))"
        )
        bound["contact_id"] = _uuid_param("contact_id", contact_id)
    return tuple(clauses), bound


# ── The extra list filters (WS-53 CRM-Q8) ──────────────────────────────────

#: The API slug of each entity → the value that ``crm_field_defs.entity`` holds.
#: The sync writes the singular form (``crm_sync.engine.FIELD_DEF_ENTITIES``).
FIELD_ENTITY_BY_SLUG: dict[str, str] = {
    "leads": "lead",
    "contacts": "contact",
    "organizations": "company",
    "deals": "deal",
}

#: The query-string prefix of a custom field filter: ``custom.<key>=<value>``.
CUSTOM_PREFIX = "custom."


def parse_iso_date(name: str, value: str | None) -> date | None:
    """*value* as a date, ``None`` when it is empty, or a 422 that names *name*.

    The check runs before any SQL, so a bad date never becomes a database cast
    error (a 500).
    """
    if not value:
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        raise HTTPException(
            status_code=422, detail=f"'{name}' must be an ISO date (YYYY-MM-DD).",
        ) from None


def custom_pairs(query_params: Any) -> list[tuple[str, str]]:
    """Every ``custom.<name>=<value>`` pair of a query string, in order.

    *query_params* is ``request.query_params`` or ``None``. FastAPI cannot
    declare a parameter name that is not known up front, so the dynamic names
    are read off the request.
    """
    if query_params is None:
        return []
    return [
        (key[len(CUSTOM_PREFIX):], value)
        for key, value in query_params.multi_items()
        if key.startswith(CUSTOM_PREFIX) and key != CUSTOM_PREFIX
    ]


#: The query name of the place filters (CRX 11a): ``place.country``,
#: ``place.state``, ``place.city`` and ``place=none``.
PLACE_PARAM = "place"


def place_pairs(query_params: Any) -> list[tuple[str, str]]:
    """Every ``place`` and ``place.<part>`` pair of a query string, in order
    (CRX 11a). ``places.list_filters`` checks them, on the flag only."""
    if query_params is None:
        return []
    return [
        (key, value) for key, value in query_params.multi_items()
        if key == PLACE_PARAM or key.startswith(PLACE_PARAM + ".")
    ]


def resolve_owner(owner: str | None, user: Any) -> str | None:
    """``me`` is the caller. The identity comes from the session (R5), never
    from the request."""
    if owner and owner.strip().lower() == "me" and user is not None:
        return actor(user)
    return owner


@dataclass(frozen=True)
class ExtraFilterInput:
    """The Q8 filters as the caller sent them, before they are checked."""

    created_from: str | None = None
    created_to: str | None = None
    updated_from: str | None = None
    updated_to: str | None = None
    close_from: str | None = None
    close_to: str | None = None
    #: Deals only (AH-4, ``navigation_shell.md`` §4.6.9a): a range of
    #: ``closed_at`` by day in the CRM zone, for the "Won this month" link.
    closed_from: str | None = None
    closed_to: str | None = None
    custom: tuple[tuple[str, str], ...] = ()
    #: CRX 11a: the ``place`` pairs of :func:`place_pairs`.
    place: tuple[tuple[str, str], ...] = ()


#: ``?state=`` of the deal list (AH-4, ``navigation_shell.md`` §4.6.9a): the
#: deals whose stage type is open (not won and not lost), or won. The Home
#: tiles "Closing this month" and "Won this month" link to these lists. Each
#: value is a literal of this module, and the types are bound.
DEAL_STATES: dict[str, tuple[str, str]] = {
    "open": ("type <> ALL(CAST(:state_types AS text[]))", "closing"),
    "won": ("type = ANY(CAST(:state_types AS text[]))", "won"),
}


def deal_state_filter(
    entity: Entity, state: str | None,
) -> tuple[tuple[str, ...], dict[str, Any]]:
    """The ``?state=`` filter of a list, as SQL and bound values.

    ``open`` keeps a deal whose stage type is not in :data:`CLOSING_TYPES`.
    ``won`` keeps a deal whose stage type is ``won``. A value outside
    :data:`DEAL_STATES`, or the filter on an entity other than deals, is a
    422. A silent drop would answer with the whole table. The stage read
    keeps the row level security scope of the session.
    """
    if not state:
        return (), {}
    word = str(state).strip().lower()
    if entity.table != "crm_deals":
        raise HTTPException(
            status_code=422,
            detail=f"{entity.slug} have no deal stage, so '?state' cannot filter "
                   "them. Drop the parameter.",
        )
    if word not in DEAL_STATES:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown state '{state}'. One of: {', '.join(DEAL_STATES)}.",
        )
    clause, types = DEAL_STATES[word]
    return (
        (f"status_id IN (SELECT id FROM crm_deal_statuses WHERE {clause})",),
        {"state_types": list(CLOSING_TYPES) if types == "closing" else ["won"]},
    )


def in_parts(value: str) -> list[str]:
    """The values of one ``.in`` filter: *value* split on commas, each part
    trimmed, and each empty part dropped. The ONE grammar of ``.in``: the
    ``custom.<key>.in`` filter of a list and the ``field.<key>.in`` filter
    of a module (CRM-Q34-5, ``field_sql``) both read it."""
    return [part.strip() for part in value.split(",") if part.strip()]


def custom_value_clauses(
    column: str, grouped: dict[tuple[str, bool], list[str]],
) -> tuple[list[str], dict[str, Any]]:
    """The SQL of the custom field filters, over the JSONB *column*.

    *grouped* maps ``(key, is_in)`` to the chosen values. *column* is a literal
    of the caller (``custom`` or ``fields``). Every key and value is a bound
    parameter (``ck<n>``, ``cv<n>``). One seam for the four core lists and the
    module lists (CRM-U9).
    """
    clauses: list[str] = []
    bound: dict[str, Any] = {}
    for index, ((key, is_in), values) in enumerate(grouped.items()):
        bound[f"ck{index}"] = key
        if is_in or len(values) > 1:
            # A multiselect field holds a JSON array (`["Red","Blue"]`),
            # and `->>` would give its text. The array arm matches when
            # any chosen option is in the array. Every value is bound.
            clauses.append(
                f"({column} ->> :ck{index} = ANY(CAST(:cv{index} AS text[])) "
                f"OR (jsonb_typeof({column} -> :ck{index}) = 'array' "
                f"AND jsonb_exists_any({column} -> :ck{index}, "
                f"CAST(:cv{index} AS text[]))))"
            )
            bound[f"cv{index}"] = values
        else:
            clauses.append(custom_exact_clause(column, f"ck{index}", f"cv{index}"))
            bound[f"cv{index}"] = values[0]
    return clauses, bound


def custom_exact_clause(column: str, k: str, v: str) -> str:
    """The exact ``=`` clause of one custom value over the JSONB *column*:
    the text of the key, or one item of a JSON array. *k* and *v* are the
    bound names of the key and the value, never caller text. The ``.not``
    word of a core list (CRM-UI-1g, ``field_sql.core_word_filter``) negates
    this same clause."""
    return (
        f"({column} ->> :{k} = :{v} "
        f"OR (jsonb_typeof({column} -> :{k}) = 'array' "
        f"AND jsonb_exists({column} -> :{k}, :{v})))"
    )


async def extra_filters(
    db: Any, entity: Entity, given: ExtraFilterInput,
) -> tuple[tuple[str, ...], dict[str, Any]]:
    """The date-range and custom field filters, as SQL and bound parameters.

    A bad date, or a ``close_*`` filter on an entity without a close date, or a
    custom key that ``crm_field_defs`` does not list for this entity, is a 422
    before the list query runs. Every value is a bound parameter. The custom
    key is bound too (``custom ->> :ck``), so no caller text enters the SQL.

    **A day is a day in the CRM zone** (CRM-Q25b fix round). A ``created_*``
    or ``updated_*`` range starts and ends at midnight on the clock of
    ``field_sql.crm_zone``, the zone that each month bucket reads. So "the
    deals updated in October, by month" holds no November group. The zone
    is the bound ``field_sql.ZONE_PARAM``, never text. ``close_*`` reads a
    ``date`` column, which has no time, so no zone moves it. The list, the
    pipeline, the export and the aggregate all take this one rule.

    **The filter words** (CRM-UI-1g, ``crm_platform.md`` §21). For an org on
    ``CRM_CORE_FILTER_WORDS_ORGS``, a name ``<key><word>`` with a word of
    ``field_sql.CORE_WORDS`` filters the field ``<key>``. The order of the
    parse: a known key wins, then ``<key>.in``, then a word
    (``field_sql.filter_end``). So a key ``Notes.has`` stays a key, and
    ``.in`` keeps its clause of before. ``field_sql.core_word_filter``
    builds each word, after the clauses of ``=`` and ``.in``. With the flag
    off, a word is the 422 of before, and the SQL of each other filter is
    the SQL of before.
    """
    from gateway.routes.crm.field_sql import ZONE_PARAM, crm_zone, day_start

    clauses: list[str] = []
    bound: dict[str, Any] = {}
    ranges = (
        ("created_from", given.created_from,
         f"created_at >= {day_start('CAST(:created_from AS date)')}"),
        ("created_to", given.created_to,
         f"created_at < {day_start('CAST(:created_to AS date) + 1')}"),
        # ⚠️ The provider's modified time, when the row has one. A mirrored
        # row's own `updated_at` is the import time, so ranging on it would
        # show the day of the last sync and not the day of the change.
        ("updated_from", given.updated_from,
         f"coalesce(ext_modified_at, updated_at) >= {day_start('CAST(:updated_from AS date)')}"),
        ("updated_to", given.updated_to,
         "coalesce(ext_modified_at, updated_at) < "
         f"{day_start('CAST(:updated_to AS date) + 1')}"),
        ("close_from", given.close_from,
         "expected_close_date >= CAST(:close_from AS date)"),
        ("close_to", given.close_to, "expected_close_date <= CAST(:close_to AS date)"),
        # AH-4: a day of `closed_at` in the CRM zone, as `created_*` reads.
        ("closed_from", given.closed_from,
         f"closed_at >= {day_start('CAST(:closed_from AS date)')}"),
        ("closed_to", given.closed_to,
         f"closed_at < {day_start('CAST(:closed_to AS date) + 1')}"),
    )
    mirror: bool | None = None
    for name, raw, clause in ranges:
        parsed = parse_iso_date(name, raw)
        if parsed is None:
            continue
        if not name.startswith("close_") and ZONE_PARAM not in bound:
            bound[ZONE_PARAM] = await crm_zone(db, current_tenant())
        if name.startswith("closed_"):
            # AH-4: the Zoho sync writes no `closed_at`, so in Mirror mode a
            # range on it would answer with no deal. Refused, as `created_*`.
            if mirror is None:
                mirror = await is_mirror_mode(db, current_tenant())
            if mirror:
                raise HTTPException(status_code=422, detail={
                    "code": "closed_range_mirror",
                    "message": "The close time of a synced deal is not kept. "
                               "Filter by the close date instead.",
                })
        if name.startswith("created_"):
            # ⚠️ In Mirror mode `created_at` is the import time:
            # `upsert_from_source` refuses to write it. A range on it would
            # answer with the sync day and hide every older record. Refused,
            # until a mirrored created column exists (spec 18.5, CRM-Q8).
            if mirror is None:
                mirror = await is_mirror_mode(db, current_tenant())
            if mirror:
                raise HTTPException(status_code=422, detail={
                    "code": "created_range_mirror",
                    "message": "The created date of a synced record is not "
                               "kept. Filter by the updated date instead.",
                })
        if name.startswith(("close_", "closed_")) and entity.table != "crm_deals":
            raise HTTPException(
                status_code=422,
                detail=f"{entity.slug} have no close date, so '?{name}' cannot "
                       "filter them. Drop the parameter.",
            )
        clauses.append(clause)
        bound[name] = parsed
    if given.custom:
        more, more_bound = await _custom_filters(
            db, entity, given.custom, zoned=ZONE_PARAM in bound)
        clauses.extend(more)
        bound.update(more_bound)
    if given.place:
        # CRX 11a: the place filters. Off the flag, no pair is taken and no
        # clause is added, as an unknown name was before. `places` imports
        # this module, so the import is here.
        from gateway.routes.crm import places
        from gateway.routes.crm.flags import places_allowed

        # A Mirror CRM answers as off: Zoho owns its records (one read, on the flag only).
        mirror = places_allowed(current_tenant()) and await is_mirror_mode(db, current_tenant())
        more, more_bound = places.list_filters(entity, given.place, mirror=mirror)
        clauses.extend(more)
        bound.update(more_bound)
    return tuple(clauses), bound


async def _custom_filters(
    db: Any, entity: Entity, custom: tuple[tuple[str, str], ...], *, zoned: bool,
) -> tuple[list[str], dict[str, Any]]:
    """The clauses of the ``custom.<name>`` filters of :func:`extra_filters`.

    CRM-C4a (§20.7 item 11): a row with ``is_system`` overlays a fixed
    column, so it is no custom key. A retired key is refused with 422. The
    clauses of ``=`` and ``.in`` come first, then each word (CRM-UI-1g).
    *zoned* is True when the caller bound ``field_sql.ZONE_PARAM`` already.
    """
    rows = (await db.execute(
        text(
            "SELECT key, label, is_system, retired_at FROM crm_field_defs "
            "WHERE entity = :entity"
        ),
        {"entity": FIELD_ENTITY_BY_SLUG[entity.slug]},
    )).fetchall()
    known = {r.key for r in rows if not getattr(r, "is_system", False)}
    retired = {
        r.key: getattr(r, "label", None) or r.key for r in rows
        if r.key in known and getattr(r, "retired_at", None) is not None
    }
    # CRX 2b (task 6056): a field with value groups, such as the lead source.
    # It is a fixed column, so it is no custom key. Off the flag, no pair is
    # taken and no statement runs.
    # CRX 6e (task 6132): the tag filter, on the same terms.
    from gateway.routes.crm import tags
    from gateway.routes.crm.value_groups import list_filters

    left, tag_clauses, tag_bound = await tags.list_filters(db, entity, custom)
    left, group_clauses, group_bound = await list_filters(db, entity, left, known)
    grouped, worded = _parse_custom(entity, tuple(left), known, retired)
    clauses, bound = custom_value_clauses("custom", grouped)
    clauses.extend([*tag_clauses, *group_clauses])
    bound.update({**tag_bound, **group_bound})
    if worded:
        more, more_bound = await _word_clauses(db, entity, worded, zoned=zoned)
        clauses.extend(more)
        bound.update(more_bound)
    return clauses, bound


def _parse_custom(
    entity: Entity, custom: tuple[tuple[str, str], ...], known: set[str],
    retired: dict[str, str],
) -> tuple[dict[tuple[str, bool], list[str]], list[tuple[str, str, str]]]:
    """Each ``custom.<name>`` pair as ``=``, ``.in`` or a word, or a 422.

    The order: a known key wins, then ``<key>.in``, then a word of
    ``field_sql.CORE_WORDS`` (``field_sql.core_word_name``, the parse that
    a saved view reads too), only for an org on
    ``CRM_CORE_FILTER_WORDS_ORGS``. ``.in`` is no word there, so it keeps
    its clause of before. Returns the ``(key, is_in)`` groups of
    :func:`custom_value_clauses`, and ``(key, word, value)`` of each word,
    in order.
    """
    from gateway.routes.crm.field_sql import core_word_name
    from gateway.routes.crm.flags import core_filter_words_allowed

    grouped: dict[tuple[str, bool], list[str]] = {}
    worded: list[tuple[str, str, str]] = []
    words = core_filter_words_allowed(current_tenant())
    for name, value in custom:
        base = name[:-3] if name.endswith(".in") and name not in known else name
        word: str | None = None
        found = core_word_name(name, known) if words else None
        if found is not None:
            base, word = found
        if base in retired:
            raise HTTPException(status_code=422, detail={
                "code": "field_retired",
                "message": f"{retired[base]} is retired. Restore it to filter by it.",
            })
        if name in known:
            grouped.setdefault((name, False), []).append(value)
        elif name.endswith(".in") and name[:-3] in known:
            grouped.setdefault((name[:-3], True), []).extend(in_parts(value))
        elif word is not None and base in known:
            worded.append((base, word, value))
        else:
            raise HTTPException(
                status_code=422,
                detail=f"'{name}' is not a custom field of {entity.slug}.",
            )
    return grouped, worded


async def _word_clauses(
    db: Any, entity: Entity, worded: list[tuple[str, str, str]], *, zoned: bool,
) -> tuple[list[str], dict[str, Any]]:
    """The clause of each filter word (CRM-UI-1g), through
    ``field_sql.core_word_clause`` on ``field_sql.core_scope``: the one
    check that a saved view reads too. A key that the defs lost between the
    two reads is the 422 of before. A datetime range binds the CRM zone,
    unless *zoned* says it is bound already."""
    from gateway.routes.crm.field_sql import (
        ZONE_PARAM,
        core_scope,
        core_word_clause,
        core_word_zone,
        crm_zone,
    )

    scope = await core_scope(db, entity.slug)
    clauses: list[str] = []
    bound: dict[str, Any] = {}
    for index, (key, end, value) in enumerate(worded):
        clause, word_bound = core_word_clause(scope, key, end, value, index)
        if core_word_zone(scope.fields[key], end) and not zoned and ZONE_PARAM not in bound:
            bound[ZONE_PARAM] = await crm_zone(db, current_tenant())
        clauses.append(clause)
        bound.update(word_bound)
    return clauses, bound


def project_joined(entity: Entity, inner: str, order_by: str) -> str:
    """Wrap a base-table SELECT so its rows carry their joined display names.

    The join is applied to a **derived table** rather than inlined into the
    base ``FROM``:

    .. code-block:: sql

        SELECT base.*, org.name AS organization_name
        FROM (SELECT * FROM crm_deals WHERE … ORDER BY … LIMIT …) base
        LEFT JOIN crm_companies org ON org.id = base.company_id
        ORDER BY base.…

    Inlining it would put two relations in scope for the WHERE clause, and
    ``crm_companies`` carries ``owner_email``, ``source``, ``name`` and the
    timestamp trio too — so every unqualified predicate
    :func:`list_contract` renders would become ambiguous, and the fix would be
    to qualify all of them, in all four entities, for one entity's benefit.
    Filtering first also means the join runs over one page of deals, not the
    whole table.

    The outer ``ORDER BY`` is not decoration: a join over an ordered subquery
    does not preserve its order.
    """
    if not entity.joined_columns:
        return inner
    projected = ", ".join(f"{expr} AS {name}" for name, expr in entity.joined_columns)
    return (
        f"SELECT base.*, {projected} FROM ({inner}) base{entity.join_sql} "
        f"ORDER BY {order_by}"
    )


def qualify(order_by: str, prefix: str) -> str:
    """``created_at DESC NULLS LAST, id DESC`` → the same, prefixed.

    Only the column names :func:`list_contract` itself emitted are rewritten —
    each is an allowlist value or the literal ``id``, never caller text.
    """
    return ", ".join(f"{prefix}.{term.strip()}" for term in order_by.split(","))


async def run_list(
    db: Any, entity: Entity, query: ListQuery, *, rows_only: bool = False,
) -> ListResponse:
    """Execute a :class:`ListQuery` and return the ``{rows, total}`` shape.

    ``rows_only`` is for the shell's search (WS-53 CRM-X2, §19.10). It reads
    the page and nothing else: no count, no provider link and no next
    activity, because the command bar has 1.5 seconds for every app. Then
    ``total`` is the count of the rows on the page.

    **The near pass (HRD-18a).** When the query finds no row and carries
    ``query.near``, the near pass answers instead. Each of its rows carries
    ``near: true``, and ``total`` counts the near rows. When the query finds
    rows and carries ``query.also``, the near rows that are not exact follow
    the exact rows, each with ``near: true``. ``total`` then counts the exact
    rows only. A caller that shows the rows must say that the near rows are
    near spellings, not matches.
    """
    found = await _read_list(db, entity, query, rows_only=rows_only)
    if found.total:
        if query.also is None:
            return found
        extra = await _near_read(db, entity, query.also, rows_only=True)
        return ListResponse(rows=[*found.rows, *extra.rows], total=found.total)
    if query.near is None:
        return found
    return await _near_read(db, entity, query.near, rows_only=rows_only)


async def _read_list(
    db: Any, entity: Entity, query: ListQuery, *, rows_only: bool,
) -> ListResponse:
    """One exact read of :func:`run_list`: the count, then the page."""
    if not rows_only:
        total = (await db.execute(
            text(f"SELECT count(*) FROM {entity.table}{query.where}"), query.params,
        )).scalar() or 0
    inner = (
        f"SELECT * FROM {entity.table}{query.where} "
        f"ORDER BY {query.order_by} LIMIT :limit OFFSET :offset"
    )
    rows = (await db.execute(
        text(project_joined(entity, inner, qualify(query.order_by, "base"))),
        {**query.params, "limit": query.limit, "offset": query.offset},
    )).fetchall()
    wired = [row_to_dict(r, entity.model) for r in rows]
    if rows_only:
        return ListResponse(rows=wired, total=len(wired))
    await attach_ext_urls(db, entity.table, wired)
    await attach_next_activity(db, entity, wired)
    return ListResponse(rows=wired, total=int(total))


async def _near_candidates(
    db: Any, source: str, links: tuple[tuple[str, str], ...], columns: tuple[str, ...],
    filters: list[str], words: list[tuple[int, str]], params: dict[str, Any],
) -> list[tuple[dict[str, str], list[str], float]]:
    """The candidates of one table for the near words: SQL only finds them.

    ``strict_word_similarity`` at the low floor ``name_match.
    NEAR_CANDIDATE_SIMILARITY``, nearest first, ``name_match.NEAR_CANDIDATES``
    rows at most. Each candidate is its links, its names and its SQL score.
    Every text is a constant of this module, and each word a bound value.
    """
    # One call for each word over all the names of the row, not one for each
    # column: the measure stops at word bounds, so the result is the same.
    names = f"concat_ws(' ', {', '.join(columns)})" if len(columns) > 1 else columns[0]
    scores = ", ".join(f"strict_word_similarity(:w{i}, {names})" for i, _w in words)
    picked = [f"{expr} AS link_{j}" for j, (expr, _col) in enumerate(links)]
    picked += [f"{col} AS name_{k}" for k, col in enumerate(columns)]
    where = f" WHERE {' AND '.join(filters)}" if filters else ""
    rows = (await db.execute(text(
        f"SELECT * FROM (SELECT {', '.join(picked)}, GREATEST({scores}) AS near_s "
        f"FROM {source}{where}) cand WHERE near_s >= :near_floor "
        "ORDER BY near_s DESC LIMIT :near_cap"
    ), params)).fetchall()
    out = []
    for row in rows:
        link = {col: getattr(row, f"link_{j}") for j, (_expr, col) in enumerate(links)}
        names = [getattr(row, f"name_{k}") for k in range(len(columns))]
        out.append(({c: str(v) for c, v in link.items() if v is not None},
                    [str(n) for n in names if n], float(row.near_s or 0.0)))
    return out


async def _near_read(
    db: Any, entity: Entity, plan: NearPlan, *, rows_only: bool,
) -> ListResponse:
    """The near pass of HRD-18a, with the cost bounded (repair round 2).

    1. SQL finds candidates: the entity's own rows under the list's other
       clauses, and each related table (:func:`_near_candidates`).
    2. ``acb_common.name_match`` judges each one. Only a name at
       ``NEAR_SCORE`` or more is near, so the CRM search never calls near a
       name that the colleague lookups call far. A pair whose raw letters
       differ a lot (Laxmi and Lakshmi) is not a candidate yet (HRD-18b).
    3. One read takes the rows that each word matches exactly or nearly, with
       every clause of the list, by ``= ANY`` of the near values. No
       sub-select runs for each row.
    4. Python orders them by their nearness. A word that the row holds
       exactly counts in full, because the candidates of a common word stop
       at ``NEAR_CANDIDATES``. A tie goes to the raw spelling
       that SQL scored nearer ("Sharat" before "Sarath" for "Sharath", which
       fold alike), then to the list's order.

    Each row carries ``near: true``. ``total`` is what the pass can answer:
    the near rows, :data:`NEAR_LIMIT` at most.
    """
    words = near_words(plan.q)
    if not words:
        return ListResponse(rows=[], total=0)
    params: dict[str, Any] = {
        **plan.params,
        "near_floor": name_match.NEAR_CANDIDATE_SIMILARITY,
        "near_cap": name_match.NEAR_CANDIDATES,
        **{f"w{i}": w for i, w in words},
    }
    filters = [c for k, c in enumerate(plan.clauses) if k != plan.search_at]
    sources = [(entity.table, (("id", "id"),), entity.search, filters)]
    sources += [(r.source, r.links, r.columns, []) for r in entity.related_search]
    #: For each word: an entity column → a value → its best (score, SQL score).
    scored: dict[int, dict[str, dict[str, tuple[float, float]]]] = {i: {} for i, _w in words}
    for source, links, columns, where in sources:
        for link, names, sql_score in await _near_candidates(
            db, source, links, columns, where, words, params,
        ):
            for i, word in words:
                score = max((name_match.name_score(word, n) for n in names), default=0.0)
                if score < name_match.NEAR_SCORE:
                    continue
                for column, value in link.items():
                    best = scored[i].setdefault(column, {})
                    best[value] = max((score, sql_score), best.get(value, (0.0, 0.0)))
    if not any(scored[i] for i, _w in words):
        return ListResponse(rows=[], total=0)
    count = len(search_words(plan.q))
    near_hits = RelatedHits(tuple(
        {col: tuple(sorted(vals)) for col, vals in scored.get(i, {}).items()}
        for i in range(count)
    ))
    clause, near_params = search_where(
        entity, plan.q, related=plan.related, near=near_hits,
    )
    clauses = list(plan.clauses)
    clauses[plan.search_at] = clause or "false"
    if plan.also:
        # COALESCE, because a NULL column can make the exact group NULL, and
        # NOT NULL is NULL, which would drop a near row.
        clauses.append(f"NOT COALESCE({plan.exact}, false)")
    # Whether each near word matches the row exactly, for the order below.
    flags = [
        f"COALESCE(({' OR '.join(_exact_arms(entity, i, plan.related, near_params))}),"
        f" false) AS near_exact_{i}"
        for i, _w in words
    ]
    inner = (
        f"SELECT *, {', '.join(flags)} FROM {entity.table} WHERE {' AND '.join(clauses)} "
        f"ORDER BY {plan.order_by} LIMIT :near_scan"
    )
    rows = (await db.execute(
        text(project_joined(entity, inner, qualify(plan.order_by, "base"))),
        {**params, **near_params, "near_scan": NEAR_SCAN},
    )).fetchall()

    def nearness(row: Any) -> tuple[float, float]:
        score = sql_score = 0.0
        for i, _w in words:
            if getattr(row, f"near_exact_{i}", False):
                best = (1.0, 1.0)
            else:
                best = max(
                    (vals.get(str(getattr(row, col, None)), (0.0, 0.0))
                     for col, vals in scored[i].items()),
                    default=(0.0, 0.0),
                )
            score += best[0]
            sql_score += best[1]
        return score, sql_score

    # `sorted` is stable, so a tie keeps the order of the list.
    ranked = sorted(rows, key=nearness, reverse=True)
    page = [row_to_dict(r, entity.model) for r in ranked[:plan.limit]]
    for row in page:
        row["near"] = True
    if not rows_only:
        await attach_ext_urls(db, entity.table, page)
        await attach_next_activity(db, entity, page)
    return ListResponse(rows=page, total=min(len(ranked), NEAR_LIMIT))


# ── The link to a record in the provider's app (WS-53 CRM-Q1) ──────────────

#: Mirror table to the canonical entity that ``crm_sources.zoho.links`` knows.
_LINK_ENTITIES: dict[str, str] = {
    "crm_companies": "company", "crm_contacts": "contact",
    "crm_leads": "lead", "crm_deals": "deal",
}


@dataclass(frozen=True)
class ProviderLinkContext:
    """What the record wire needs to build an "Open in Zoho" link."""

    accounts_server: str | None
    domain_name: str | None
    tabs: dict[str, str]


async def provider_link_context(db: Any) -> ProviderLinkContext | None:
    """The link context of the caller's organization, or ``None``.

    It reads the registry row (``provider_meta``) and never the token blob. The
    organization is the bound tenant. A missing connection, or one the sync has
    not yet discovered, gives ``None``, and the wire shows no link.
    """
    from gateway.connections import store

    org = current_tenant()
    if not org:
        return None
    try:
        connection = await store.get(db, str(org), "zoho", "crm")
    except ValueError:  # a tenant that is not a UUID has no connection
        return None
    if connection is None:
        return None
    meta = connection.provider_meta
    tabs = meta.get("tabs")
    return ProviderLinkContext(
        accounts_server=str(meta.get("accounts_server") or "") or None,
        domain_name=str(meta.get("domain_name") or "") or None,
        tabs={str(k): str(v) for k, v in tabs.items()} if isinstance(tabs, dict) else {},
    )


async def attach_ext_urls(db: Any, table: str, rows: list[dict[str, Any]]) -> None:
    """Set ``ext_url`` on each mirrored row of *rows*, in place.

    One registry read for the whole page, and none when no row is mirrored.
    ``ext_url`` stays ``None`` when the org domain is not known yet.
    """
    from gateway.crm_sources.zoho import links

    entity = _LINK_ENTITIES.get(table)
    mirrored = [r for r in rows if r.get("ext_source") == "zoho" and r.get("ext_id")]
    if entity is None or not mirrored:
        return
    context = await provider_link_context(db)
    if context is None:
        return
    for row in mirrored:
        row["ext_url"] = links.deep_link(
            context.accounts_server, context.domain_name, entity, row["ext_id"],
            context.tabs,
        )


# ── The next activity on a card (WS-53 CRM-X3, crm_platform.md §19.7) ──────

#: What counts as a record's next activity, over ``crm_activities a``. It is
#: the ONE rule: the card chip (:func:`attach_next_activity`) and the lane sort
#: (``pipeline.get_pipeline``) both read it. An open task counts when it has a
#: due date. A call or a meeting counts while it is still ahead. The rule has
#: no branch on ``ext_source``: CRM-Q5 writes a Zoho task with the same
#: ``type`` and ``due_at`` as the composer writes a native one.
NEXT_ACTIVITY_SQL = (
    "a.completed_at IS NULL AND ("
    "(a.type = 'task' AND a.due_at IS NOT NULL) "
    "OR (a.type IN ('call', 'meeting') AND a.occurred_at > now()))"
)

#: The instant that orders the next activities of one record.
NEXT_AT_SQL = "COALESCE(a.due_at, a.occurred_at)"

#: The entities whose rows carry ``next_activity``. Contacts and companies
#: get nothing, because a card is a deal or a lead.
_NEXT_ACTIVITY_SLUGS = frozenset({"deals", "leads"})


async def attach_next_activity(
    db: Any, entity: Entity, rows: list[dict[str, Any]],
) -> None:
    """Set ``next_activity`` on each deal or lead of *rows*, in place.

    ONE statement for all the rows, whatever their count: ``DISTINCT ON`` the
    target column keeps the first row of each record under
    :data:`NEXT_AT_SQL`, then the smaller ``id``. The column comes from
    ``Entity.activity_column``, a registry literal and never caller text, and
    the index on ``(<column>, created_at)`` serves ``= ANY``. Row level
    security keeps another tenant's activity off every card.

    Each row gets ``{id, type, subject, at, all_day}``, or ``None`` when
    nothing counts. ``all_day`` is true for a task, whose ``due_at`` holds a
    date at 00:00 UTC.
    """
    if entity.slug not in _NEXT_ACTIVITY_SLUGS:
        return
    for row in rows:
        row["next_activity"] = None
    ids = [str(row["id"]) for row in rows if row.get("id")]
    if not ids:
        return
    column = entity.activity_column
    found = (await db.execute(
        text(
            f"SELECT DISTINCT ON (a.{column}) a.{column} AS record_id, a.id, "
            f"a.type, a.subject, {NEXT_AT_SQL} AS at, "
            "(a.type = 'task') AS all_day "
            "FROM crm_activities a "
            f"WHERE a.{column} = ANY(CAST(:ids AS uuid[])) "
            f"AND {NEXT_ACTIVITY_SQL} "
            f"ORDER BY a.{column}, {NEXT_AT_SQL}, a.id"
        ),
        {"ids": ids},
    )).fetchall()
    by_record = {
        str(r.record_id): {
            "id": wire(r.id), "type": r.type, "subject": r.subject,
            "at": wire(r.at), "all_day": bool(r.all_day),
        }
        for r in found
    }
    for row in rows:
        row["next_activity"] = by_record.get(str(row.get("id")))


async def add_stage_to_default_pipeline(db: Any, status_id: str) -> None:
    """Append a new deal stage to the default pipeline, last (WS-53 CRM-Q2).

    The stage route calls it in the same transaction as the insert, so a stage
    an admin creates in Native mode is usable on the board at once. It goes
    through the one write guard: Mirror mode refuses (409), and the stage route
    has refused already. With no pipeline it does nothing.
    """
    await assert_writable(db, current_tenant(), "crm_pipeline_stages")
    pipeline = await default_pipeline_id(db)
    if pipeline is None:
        return
    # CRM-M3b: the membership copies the win chance and the warning days of
    # the stage row (migration 513).
    await db.execute(
        text(
            "INSERT INTO crm_pipeline_stages (pipeline_id, status_id, position, "
            "probability, max_dwell_days) "
            "SELECT CAST(:p AS uuid), s.id, COALESCE((SELECT "
            "max(position) + 1 FROM crm_pipeline_stages WHERE pipeline_id = "
            f"CAST(:p AS uuid)), 0), {copied_values_sql()} "
            "FROM crm_deal_statuses s WHERE s.id = CAST(:s AS uuid) "
            "ON CONFLICT (pipeline_id, status_id) DO NOTHING"
        ),
        {"p": pipeline, "s": str(status_id)},
    )


def pipeline_scope_sql(takes_unset: bool) -> str:
    """The WHERE term for ``:pipeline_id`` on ``crm_deals``.

    With *takes_unset* a deal with no pipeline matches too (see
    :func:`pipeline_takes_unset`).
    """
    if takes_unset:
        return "(pipeline_id = CAST(:pipeline_id AS uuid) OR pipeline_id IS NULL)"
    return "pipeline_id = CAST(:pipeline_id AS uuid)"


async def pipeline_takes_unset(db: Any, pipeline_id: str | None) -> bool:
    """True when a deal with no pipeline belongs on *pipeline_id*'s board.

    A deal with no pipeline belongs to the default pipeline (CRM-M4), but only
    in an organization with two or more pipelines. With one or none, no
    filter is in play and nothing changes. The list, the board, the export and
    the aggregate all call this, so every reader agrees.
    """
    if not pipeline_id:
        return False
    row = (await db.execute(
        text(f"SELECT count(*) AS total FROM crm_pipelines WHERE {DEAL_PIPELINE_SQL}"), {},
    )).first()
    if row is None or int(row.total or 0) < 2:
        return False
    default = await default_pipeline_id(db)
    return default is not None and str(default).lower() == str(pipeline_id).strip().lower()


#: CRM-M4a (migration 386): ``crm_pipelines`` holds the deal pipelines AND the
#: lead pipelines, told apart by ``kind``. Each reader that means a deal
#: pipeline names this term: the list, the board, a deal's own pipeline, the
#: default, the reports, the switch and the sync. A lead pipeline never
#: reaches a deal surface. ``tests/unit/test_crm_lead_pipelines.py`` holds it.
DEAL_PIPELINE_SQL = "kind = 'deal'"


#: The order that picks the default deal pipeline: the flagged one, then the
#: first by place and age. :func:`default_pipeline_id` and
#: :func:`default_deal_pipeline_sql` share it, so the two never disagree.
_DEFAULT_PIPELINE_ORDER = "ORDER BY is_default DESC, position, created_at LIMIT 1"


async def default_pipeline_id(db: Any) -> str | None:
    """The id of the organization's default deal pipeline, or ``None``.

    A deal with no stated pipeline joins it (native create and lead convert).
    A lead pipeline is never the default (CRM-M4a).
    """
    row = (await db.execute(
        text(
            f"SELECT id FROM crm_pipelines WHERE {DEAL_PIPELINE_SQL} "
            f"{_DEFAULT_PIPELINE_ORDER}"
        ),
        {},
    )).first()
    return str(row.id) if row is not None else None


async def own_stage_order(db: Any, pipeline_id: Any) -> bool:
    """True when the board of one deal pipeline ranks its stages by its own
    places (CRM-M3c): an org on ``CRM_STAGE_EDIT_ORGS``, and a pipeline that is
    not the default. Each other board keeps the lane order of the CRM. The two
    funnels read this, so a report never ranks in another order than the board."""
    return (
        stage_edit_allowed(current_tenant())
        and str(pipeline_id) != await default_pipeline_id(db)
    )


def default_deal_pipeline_sql(org_column: str) -> str:
    """The default deal pipeline of the org in *org_column*, as a scalar
    subquery (CRM-M3b). The rule of :func:`default_pipeline_id`.

    It names the org itself, so a read under a role that row level security
    does not bind still reads one org. *org_column* is SQL of this package,
    such as ``d.organization_id``, never caller text."""
    return (
        f"(SELECT dp.id FROM crm_pipelines dp WHERE {DEAL_PIPELINE_SQL} "
        f"AND dp.organization_id = {org_column} {_DEFAULT_PIPELINE_ORDER})"
    )


# ── The win chance and the warning days of a stage in a pipeline (CRM-M3b) ──

#: The two values of a deal stage that sit on its membership of one deal
#: pipeline (D166, migration 513). NULL there reads the stage row. The stage
#: row keeps both columns: ``GET /crm/statuses/deal`` serves it, and a new
#: membership copies it.
MEMBERSHIP_COLUMNS: tuple[str, ...] = ("probability", "max_dwell_days")

#: D-CRM-10: a ``won`` stage forecasts 100 and a ``lost`` stage 0, in each
#: pipeline. ``admin.py`` and ``pipelines.py`` refuse a write that breaks it,
#: with a 422 and words. A write that copies a value, or puts a stored value
#: back, writes NULL in its place (:func:`fitted_value_sql`).
CLAMPED_PROBABILITY: dict[str, int] = {"won": 100, "lost": 0}


def fitted_value_sql(column: str, value: str, stage: str = "s") -> str:
    """*value*, as SQL, when it passes each rule of *column* for the stage row
    *stage* NOW, else NULL (CRM-M3b repair 1).

    The rules are the CHECKs of migration 513, and for the win chance the
    clamp of D-CRM-10 for the CURRENT type of the stage. NULL on a membership
    reads the stage row, and the old route keeps that row clamped. So a write
    that copies a value, or puts a stored value back, leaves a state that
    ``PATCH /crm/pipelines/{id}/stages/{status_id}`` takes. It never refuses,
    so no Undo stays stuck on a stage whose type changed. *value* and *stage*
    are SQL of this package, never caller text."""
    if column == "max_dwell_days":
        return f"CASE WHEN {value} >= 1 THEN {value} END"
    if column != "probability":
        raise ValueError(f"not a membership column: {column}")
    pinned = " ".join(
        f"WHEN '{kind}' THEN {value} = {chance}"
        for kind, chance in sorted(CLAMPED_PROBABILITY.items())
    )
    return (
        f"CASE WHEN {value} BETWEEN 0 AND 100 "
        f"AND (CASE {stage}.type {pinned} ELSE true END) THEN {value} END"
    )


def copied_values_sql(source: str | None = None) -> str:
    """The two values of a new membership of the deal stage ``s``, as SQL, in
    the order of :data:`MEMBERSHIP_COLUMNS`.

    With *source*, the alias of the membership of the pipeline that a create
    copies, each value comes from there first. Else from the stage row. Each
    value passes :func:`fitted_value_sql`, else it is NULL."""
    return ", ".join(
        fitted_value_sql(c, f"COALESCE({source}.{c}, s.{c})" if source else f"s.{c}")
        for c in MEMBERSHIP_COLUMNS
    )


def restored_values_sql() -> str:
    """The two values that the Undo of a take-out puts back, from the binds
    ``:probability`` and ``:max_dwell_days``, as SQL over the stage row ``s``.
    Each value passes :func:`fitted_value_sql` for the stage now, else it is
    NULL (CRM-M3b repair 1)."""
    return ", ".join(
        fitted_value_sql(c, f"CAST(:{c} AS smallint)") for c in MEMBERSHIP_COLUMNS
    )


async def fit_member_values(
    db: Any, status_id: str, values: dict[str, Any],
) -> dict[str, Any]:
    """Each membership value of *values*, or None where it fails the rules of
    the deal stage *status_id* NOW (CRM-M3b repair 1).

    One read through :func:`fitted_value_sql`, so SQL holds the one rule. An
    Undo that puts stored values back calls it before its write, so its row
    logs what it wrote."""
    columns = [c for c in MEMBERSHIP_COLUMNS if c in values]
    if not columns:
        return {}
    row = (await db.execute(
        text(
            "SELECT "
            + ", ".join(
                f"{fitted_value_sql(c, f'CAST(:{c} AS smallint)')} AS {c}" for c in columns
            )
            + " FROM crm_deal_statuses s WHERE s.id = CAST(:status_id AS uuid)"
        ),
        {"status_id": str(status_id), **{c: values[c] for c in columns}},
    )).first()
    return {c: (getattr(row, c, None) if row is not None else None) for c in columns}


async def entry_probability(db: Any, status: Any, pipeline_id: Any) -> int | None:
    """The win chance that a deal takes when it enters *status* (CRM-M3b).

    It reads the membership of the deal's pipeline, else of the default deal
    pipeline when the deal names none. A NULL there, or no membership, reads
    the stage row, as before CRM-M3b. A new deal, a moved deal and the deal of
    a convert call it, so the three agree. Two small reads, so the hermetic
    fakes answer them too."""
    fallback = getattr(status, "probability", None)
    target = str(pipeline_id) if pipeline_id else await default_pipeline_id(db)
    if not target:
        return fallback
    row = (await db.execute(
        text(
            "SELECT probability FROM crm_pipeline_stages "
            "WHERE pipeline_id = CAST(:p AS uuid) AND status_id = CAST(:s AS uuid)"
        ),
        {"p": target, "s": str(status.id)},
    )).first()
    found = getattr(row, "probability", None) if row is not None else None
    return found if found is not None else fallback


async def stage_memberships(
    db: Any, status_id: str, columns: Sequence[str],
) -> dict[str, dict[str, Any]]:
    """The stored values of *columns* in each membership of one deal stage, by
    pipeline id. It locks the rows ``FOR UPDATE`` in pipeline id order, so
    two writers of one stage take them in one order (CRM-M3b)."""
    rows = (await db.execute(
        text(
            "SELECT pipeline_id, probability, max_dwell_days FROM crm_pipeline_stages "
            "WHERE status_id = CAST(:s AS uuid) ORDER BY pipeline_id FOR UPDATE"
        ),
        {"s": str(status_id)},
    )).fetchall()
    return {
        str(r.pipeline_id): {c: getattr(r, c, None) for c in columns}
        for r in rows
    }


async def write_memberships(
    db: Any, status_id: str, values: dict[str, dict[str, Any]],
) -> None:
    """Write the values of each membership of one deal stage (CRM-M3b).

    *values* is ``{pipeline id: {column: value}}``, with columns of
    :data:`MEMBERSHIP_COLUMNS` only. The memberships follow the guard of the
    stage row, because each write here goes with a write of that row: a
    Mirror admin may write ``max_dwell_days`` (UX-Q5) and no other column."""
    for pipeline_id, row in sorted(values.items()):
        columns = [c for c in MEMBERSHIP_COLUMNS if c in row]
        if not columns:
            continue
        await assert_writable(
            db, current_tenant(), "crm_deal_statuses", {c: row[c] for c in columns},
        )
        await db.execute(
            text(
                "UPDATE crm_pipeline_stages SET "
                + ", ".join(f"{c} = :{c}" for c in columns)
                + " WHERE pipeline_id = CAST(:p AS uuid) AND status_id = CAST(:s AS uuid)"
            ),
            {**{c: row[c] for c in columns}, "p": pipeline_id, "s": str(status_id)},
        )


async def fan_out_stage_values(
    db: Any, status_id: str, values: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Each membership of one deal stage takes the membership columns of
    *values* (CRM-M3b). The write of the stage row calls it in the same
    transaction: the old route ``PATCH /crm/statuses/deal/{id}`` sets a value
    for every pipeline, and so does the stage import.

    Returns ``(before, after)`` of each membership that changed, by pipeline
    id, so a Change history row can put each one back. The caller has locked
    the stage row first, then this locks the memberships (one order)."""
    columns = [c for c in MEMBERSHIP_COLUMNS if c in values]
    if not columns:
        return {}, {}
    held = await stage_memberships(db, status_id, columns)
    before: dict[str, dict[str, Any]] = {}
    after: dict[str, dict[str, Any]] = {}
    for pipeline_id, stored in held.items():
        changed = {c: values[c] for c in columns if stored.get(c) != values[c]}
        if changed:
            before[pipeline_id] = {c: stored.get(c) for c in changed}
            after[pipeline_id] = changed
    await write_memberships(db, status_id, after)
    return before, after


async def clamp_stage_memberships(
    db: Any, status_id: str,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Each membership of one deal stage that holds a value that fails the
    rules of the stage NOW takes NULL there (CRM-M3b round 2).

    A write that changes the ``type`` of a stage calls it after the stage row:
    the status PATCH, its Undo and the stage repair. NULL reads the stage row,
    which those writes keep clamped. So no pipeline shows a ``won`` stage at
    a win chance other than 100, and a value that a membership took while
    the stage had another type cannot stay. The rule is
    :func:`fitted_value_sql`. It locks the memberships ``FOR UPDATE`` in
    pipeline id order, as :func:`stage_memberships` does.

    Returns ``(before, after)`` of each membership that it changed, by
    pipeline id, so the change row of the caller can put each one back."""
    fitted = ", ".join(
        f"ps.{c} AS {c}, {fitted_value_sql(c, f'ps.{c}')} AS fitted_{c}"
        for c in MEMBERSHIP_COLUMNS
    )
    rows = (await db.execute(
        text(
            f"SELECT ps.pipeline_id, {fitted} FROM crm_pipeline_stages ps "
            "JOIN crm_deal_statuses s ON s.id = ps.status_id "
            "WHERE ps.status_id = CAST(:s AS uuid) ORDER BY ps.pipeline_id FOR UPDATE OF ps"
        ),
        {"s": str(status_id)},
    )).fetchall()
    before: dict[str, dict[str, Any]] = {}
    after: dict[str, dict[str, Any]] = {}
    for row in rows:
        broken = [
            c for c in MEMBERSHIP_COLUMNS
            if getattr(row, c, None) is not None and getattr(row, f"fitted_{c}", None) is None
        ]
        if broken:
            before[str(row.pipeline_id)] = {c: getattr(row, c, None) for c in broken}
            after[str(row.pipeline_id)] = dict.fromkeys(broken)
    await write_memberships(db, status_id, after)
    return before, after


async def require_deal_pipeline(db: Any, pipeline_id: str) -> Any:
    """The row of one deal pipeline, else 404 (CRM-M4a).

    A deal names a deal pipeline only, so the id of a lead pipeline reads as
    an unknown pipeline: the board, a new deal, a moved deal and a convert
    all call this. The row of a lead pipeline has ``kind = 'lead'``.
    """
    row = await require_row(db, "crm_pipelines", pipeline_id, "Pipeline")
    if str(getattr(row, "kind", "deal") or "deal") != "deal":
        raise HTTPException(status_code=404, detail="Pipeline not found")
    return row


async def require_lead_pipeline(db: Any, pipeline_id: str) -> Any:
    """The row of one lead pipeline, else 404 (CRM-M4b). The mirror of
    :func:`require_deal_pipeline`: a lead never names a deal pipeline."""
    row = await require_row(db, "crm_pipelines", pipeline_id, "Pipeline")
    if str(getattr(row, "kind", "deal") or "deal") != "lead":
        raise HTTPException(status_code=404, detail="Pipeline not found")
    return row


#: ``?pipeline_id=none`` on ``GET /crm/leads``: the leads with no pipeline.
DEFAULT_LEAD_LIST = "none"


async def fed_pipeline_id(db: Any, lead_pipeline_id: Any) -> str | None:
    """The deal pipeline that a lead pipeline feeds, or ``None`` (CRM-M4b).

    ``None`` for a lead with no pipeline, a lead pipeline with no feed, and a
    feed that is gone or is no deal pipeline. The caller then takes the
    default, so a convert never fails on its feed."""
    if not lead_pipeline_id:
        return None
    row = (await db.execute(
        text(
            "SELECT fed.id FROM crm_pipelines p "
            "JOIN crm_pipelines fed ON fed.id = p.feeds_pipeline_id AND fed.kind = 'deal' "
            "WHERE p.id = CAST(:p AS uuid) AND p.kind = 'lead'"
        ),
        {"p": str(lead_pipeline_id)},
    )).first()
    return str(row.id) if row is not None else None


async def lead_closing_status(
    db: Any, closing: str, *, pipeline_id: Any = None, visible_only: bool = False,
) -> Any | None:
    """The lead status that closes a lead: the ONE rule of a convert and of a
    lead pipeline create (CRM-M4b). *closing* is ``won`` or ``lost``.

    The first status of the type, in this order: a visible one before a hidden
    one (hidden, or gone from the source), one of the lead's own *pipeline_id*
    in that pipeline's order, then the lane order. With *visible_only* a
    hidden status never counts: a create puts no hidden status in a pipeline.
    A convert takes a hidden one when the org has no other, as before."""
    rows = list((await db.execute(
        text("SELECT * FROM crm_lead_statuses WHERE type = :t ORDER BY position, name"),
        {"t": closing},
    )).fetchall())
    place: dict[str, int] = {}
    if pipeline_id and rows:
        listed = (await db.execute(
            text(
                "SELECT status_id FROM crm_lead_pipeline_stages "
                "WHERE pipeline_id = CAST(:p AS uuid) ORDER BY position, status_id"
            ),
            {"p": str(pipeline_id)},
        )).fetchall()
        place = {str(r.status_id): i for i, r in enumerate(listed)}

    def hidden(row: Any) -> bool:
        return bool(getattr(row, "hidden", False)) or (
            getattr(row, "source_gone_at", None) is not None)

    if visible_only:
        rows = [r for r in rows if not hidden(r)]
    # A stable sort, so the lane order breaks each tie.
    rows.sort(key=lambda r: (hidden(r), place.get(str(r.id), len(place))))
    return rows[0] if rows else None


#: One pipeline create at a time in an org (CRM-M3a). ``crm_pipelines`` has no
#: unique index on the name (migration 247), so the create holds this lock
#: from the check of the name to the INSERT.
PIPELINE_CREATE_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"


async def lock_pipeline_creates(db: Any) -> None:
    """Take the pipeline create lock of the bound org until the transaction ends.

    ⚠️ One lock order (CRM-M4a repair 3): this lock FIRST, then a row of
    ``crm_change_log``, then a status row or a pipeline row. Each path that
    can change who holds a status takes it first: the create of a pipeline,
    each Undo (``change_log.undo_change``, before it locks its row), each
    delete of a status, and the routes that put a stage in a pipeline or take
    it out. So no two of them wait on each other in a cycle (40P01). A status
    delete then reads :func:`pipelines_holding` and deletes in one state. The
    status PATCH of a deal stage takes it first too (CRM-M3b repair 3), and
    so does the stage repair of the Zoho import (``stage_metadata.
    apply_repair``). Each locks the memberships of the stage after the stage
    row. The lock is re-entrant inside one transaction.
    ``tests/unit/test_crm_lead_pipelines.py`` holds the order in the source."""
    await db.execute(text(PIPELINE_CREATE_LOCK_SQL), {
        "key": f"crm_pipeline_create:{current_tenant()}",
    })


class Holder(NamedTuple):
    """A pipeline that holds a status (:func:`pipelines_holding`)."""

    id: str
    name: str


#: CRM-M4a repair 4: the pipelines of one kind that hold a status, by their
#: names now. A pipeline holds the status when it still exists AND an open
#: change of that pipeline (not undone, and not itself an Undo) names it:
#:
#: * its create lists the status, new or reused (``after.stages``);
#: * a stage add put the status in it (``after.status_id``);
#: * a take-out took the status out of it (``before.status_id``).
#:
#: The Undo of each of these needs the status. A pipeline that only holds the
#: status, with no open change, holds nothing here, as on main: an imported
#: pipeline, or the default deal pipeline that a new stage joins with no row
#: (:func:`add_stage_to_default_pipeline`). The ids are canonical
#: (:func:`checked_uuid` and :class:`uuid.UUID`), because JSONB compares text.
_HOLDERS_SQL = (
    "SELECT p.id, p.name FROM crm_pipelines p WHERE p.kind = :kind AND EXISTS ("
    "SELECT 1 FROM crm_change_log c WHERE c.organization_id = p.organization_id "
    "AND c.entity_id = p.id::text AND c.undone_by IS NULL AND c.undoes_id IS NULL AND ("
    "(c.area = 'pipeline' AND c.action = 'create' "
    "AND c.after -> 'stages' @> CAST(:listed AS jsonb)) "
    "OR (c.area = 'pipeline_stage' AND c.action = 'create' AND c.after ->> 'status_id' = :s) "
    "OR (c.area = 'pipeline_stage' AND c.action = 'delete' AND c.before ->> 'status_id' = :s))) "
    "ORDER BY p.position, p.name, p.id"
)


async def pipelines_holding(db: Any, table: str, status_id: str) -> list[Holder]:
    """The pipelines that hold one status of *table*, in order.

    A status that a pipeline holds cannot go (CRM-M4a repairs 2 to 4). The
    cascade would take it out of that pipeline with no row, and then an Undo
    of that pipeline never matches again. A lead pipeline has no route that
    removes a status, so it could never go. It reads the tables under the
    tenant session. *status_id* may come from a path in any case, so it is
    made canonical first."""
    canonical = str(UUID(str(status_id)))
    kind = "lead" if table == "crm_lead_statuses" else "deal"
    rows = (await db.execute(text(_HOLDERS_SQL), {
        "s": canonical, "kind": kind, "listed": json.dumps([{"id": canonical}]),
    })).fetchall()
    return [Holder(str(r.id), str(r.name)) for r in rows]


# ── SQL helpers ─────────────────────────────────────────────────────────────
#
# Every identifier reaching an f-string below is one of ours: a table name from
# the registry, or a key of a dict this module built from a Pydantic model's
# declared fields. Caller values are always bound parameters.

@asynccontextmanager
async def savepoint(db: Any) -> AsyncIterator[None]:
    """A nested transaction around ONE unit of work (WS-26b).

    ⚠️ **Postgres aborts the entire transaction on any statement error.** Not
    the statement — the transaction. After one `numeric field overflow` every
    later statement answers `current transaction is aborted, commands ignored
    until end of transaction block`, so a loop with a per-record
    ``try/except`` looks like it survived one bad row while in fact it lost
    every row after it, plus the cursor write, plus the commit. The next cycle
    then reads the same data and dies identically — forever.

    A ``SAVEPOINT`` is the only thing that makes "one bad record must not lose
    the batch" true against a real database. The test fakes have no nested
    transactions, so this degrades to a pass-through there and the seam stays
    unit-testable; that is also why the tests that matter assert the savepoint
    was *taken*, not that the fake rolled anything back.
    """
    begin_nested = getattr(db, "begin_nested", None)
    if begin_nested is None:  # pragma: no cover — only the fakes lack it
        yield
        return
    async with begin_nested():
        yield


async def load_row(
    db: Any, table: str, record_id: str, *, lock: bool = False, share: bool = False,
) -> Any | None:
    """One row by id, or None. ``lock=True`` reads it ``FOR UPDATE``, so a
    check of its values holds until the write of the same transaction (the
    Undo of a change, CRM-M1). ``share=True`` reads it ``FOR SHARE``: the row stays
    until the commit, and other readers go on (a quote of a deal, CRX 10g-1). An id that is not a UUID names no row, so it
    is None and the caller answers 404, not a 500 from the cast (task 2313:
    ``GET /crm/deals/aggregate`` read "aggregate" as a deal id).

    ⚠️ ``lock=True`` holds the settings row of the CRM first (tasks 7491 and 7554), as the
    start over does. The write that follows asks for that row in :func:`assert_writable`, and
    without it each can hold what the other wants (40P01). An organization with no settings
    row has no such lock. Fence: ``test_crm_reset_locks_r8.py``."""
    try:
        UUID(str(record_id))
    except ValueError:
        return None
    if lock:
        await is_mirror_mode(db, current_tenant(), lock=True)
    return (await db.execute(
        text(
            f"SELECT * FROM {table} WHERE id = CAST(:id AS uuid)"
            + (" FOR UPDATE" if lock else " FOR SHARE" if share else "")
        ),
        {"id": record_id},
    )).fetchone()


async def require_row(
    db: Any, table: str, record_id: str, what: str, *, lock: bool = False,
    share: bool = False,
) -> Any:
    """One row by id, or 404. ``lock=True`` reads it ``FOR UPDATE``, and
    ``share=True`` reads it ``FOR SHARE`` (:func:`load_row`)."""
    row = await load_row(db, table, record_id, lock=lock, share=share)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{what} not found")
    return row


#: Columns declared ``JSONB`` in migration 144. asyncpg has no codec for a bare
#: Python dict, so these are serialized here and cast in the statement.
JSONB_COLUMNS: frozenset[str] = frozenset({
    "address", "meta", "custom",
    # CRX 2a: the touches of a lead and of a deal (``touch.py``).
    "first_touch", "latest_touch",
})

#: ``TIMESTAMPTZ`` / ``DATE`` columns a request body may set as an ISO string.
#: asyncpg binds real ``datetime``/``date`` objects, so the string is parsed
#: here rather than cast in SQL — a ``CAST(:col AS timestamptz)`` would force
#: the parameter to text and then break the paths that bind a real datetime.
TIMESTAMP_COLUMNS: frozenset[str] = frozenset({
    "occurred_at", "due_at", "completed_at", "converted_at", "closed_at",
    "status_changed_at", "changed_at", "last_activity_at",
})
DATE_COLUMNS: frozenset[str] = frozenset({"expected_close_date"})


def coerce_write_values(values: dict[str, Any]) -> dict[str, Any]:
    """Request-shaped values → driver-shaped values. ONE choke point.

    Every write in this package goes through :func:`insert_row` or
    :func:`update_row`, so this runs on all of them and a new endpoint inherits
    it. A malformed instant answers **422 naming the column** rather than
    surfacing as a driver error a caller cannot act on.
    """
    out = dict(values)
    for column, value in values.items():
        if value is None or not isinstance(value, str):
            continue
        if column in TIMESTAMP_COLUMNS:
            out[column] = _parse(datetime.fromisoformat, value, column, "instant")
        elif column in DATE_COLUMNS:
            out[column] = _parse(date.fromisoformat, value, column, "date")
    return out


#: Table → the columns migration 144 declares ``NOT NULL DEFAULT <x>``.
#:
#: These are the columns where **omitting** the field and **sending it as
#: ``null``** are two different requests and only one of them is legal:
#: omitting asks for the default, ``null`` asks Postgres to violate a NOT NULL
#: constraint. ``clean_payload`` keeps an explicit ``null`` on purpose (it is
#: how a client clears a nullable field), so without this the driver answers
#: with an IntegrityError the caller reads as a 500 — a client bug reported as
#: a server fault (WS-26c dw 3).
#:
#: Hand-kept against the migration and pinned against it by
#: ``test_crm_migration.py``. Only NOT NULL columns **with a default** belong
#: here: a NOT NULL column without one is a missing *required* field, which
#: ``Entity.required`` and the route-level checks already answer.
NOT_NULL_DEFAULTED: dict[str, frozenset[str]] = {
    "crm_companies": frozenset({"source"}),
    "crm_contacts": frozenset({"source"}),
    "crm_leads": frozenset({"source"}),
    "crm_deals": frozenset({"source", "currency", "status_changed_at"}),
    # CRM-C3 (migration 257): `hidden` on the three settings tables. An admin
    # PATCHes it from the settings grid, in both modes.
    # CRX 9d (migration 762): `required_fields` arrives by ALTER, as on the deal
    # stages below.
    "crm_lead_statuses": frozenset({
        "color", "is_default", "hidden", "probability", "required_fields",
    }),
    # `required_fields` arrives by ALTER in the WS-26h migration rather than in
    # 144's CREATE TABLE, and it is here for the same reason the others are: the
    # settings grid PATCHes it, so an explicit `null` is a request a client can
    # actually make and must answer 422 rather than a driver 500.
    "crm_deal_statuses": frozenset({
        "color", "is_default", "probability", "required_fields", "hidden",
    }),
    "crm_lost_reasons": frozenset({"position", "hidden"}),
    "crm_deal_contacts": frozenset({"is_primary"}),
    # Platform-written only (pipeline.apply_status_transition), and named here
    # anyway: the map is keyed by table, so a table left out is silently
    # unguarded rather than loudly wrong.
    # `event` came with the journey log (CRX 4a). No request body names it.
    "crm_status_changes": frozenset({"changed_at", "event"}),
}


def reject_null_on_defaulted(table: str, values: dict[str, Any]) -> None:
    """422 for an explicit ``null`` on a defaulted NOT NULL column.

    Called from :func:`insert_row` and :func:`update_row` — the package's only
    two write paths — so a route added later inherits it rather than having to
    remember it.
    """
    nulled = sorted(
        column for column in NOT_NULL_DEFAULTED.get(table, frozenset())
        if column in values and values[column] is None
    )
    if nulled:
        raise HTTPException(
            status_code=422,
            detail=(
                f"{nulled} cannot be set to null on {table} — the column is "
                "NOT NULL with a default. Omit the field to take the default."
            ),
        )


def _parse(parser: Any, value: str, column: str, what: str) -> Any:
    try:
        return parser(value)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"'{column}' is not a valid ISO-8601 {what}: {value!r}.",
        ) from exc


def _placeholder(column: str) -> str:
    """The bind expression for one column — jsonb needs the cast, nothing else."""
    return f"CAST(:{column} AS jsonb)" if column in JSONB_COLUMNS else f":{column}"


def _bindable(values: dict[str, Any]) -> dict[str, Any]:
    """Coerce, then serialize the jsonb columns to the text their cast expects."""
    out = coerce_write_values(values)
    for column in JSONB_COLUMNS & out.keys():
        if out[column] is not None and not isinstance(out[column], str):
            out[column] = json.dumps(out[column])
    return out


#: The four tables the Zoho sync dirty-tracks (§7.1, migration 145). Statuses,
#: activities and the change log are deliberately absent: pipeline vocabulary
#: flows DOWN only, and an activity carries its own push signal (a NULL
#: ``zoho_id``), so a dirty column there would be a second answer to one
#: question.
ZOHO_TRACKED_TABLES: frozenset[str] = frozenset({
    "crm_companies", "crm_contacts", "crm_leads", "crm_deals",
})


def mark_dirty_on_insert(table: str, values: dict[str, Any]) -> dict[str, Any]:
    """A new tracked row starts dirty **unless it came from Zoho** (§7.1).

    "Came from Zoho" is read off the values themselves: the importer and the
    pull both carry a ``zoho_id``, a native create never does. That is the
    create half of echo suppression, and keying it on the payload rather than
    on a flag the caller must remember means a pull path added later cannot
    accidentally push everything it just read back up.
    """
    if table not in ZOHO_TRACKED_TABLES or "zoho_dirty" in values:
        return values
    return {**values, "zoho_dirty": values.get("zoho_id") is None}


def mark_dirty_on_update(
    table: str, values: dict[str, Any], *, touch: bool,
) -> dict[str, Any]:
    """A native update dirties a tracked row; a pull-applied one never does.

    ``touch`` is the seam, and it is the seam on purpose: it already means
    "this is a real edit, bump ``updated_at``". A pull applies its writes with
    ``touch=False`` (so LWW keeps comparing Zoho's ``Modified_Time`` against a
    timestamp Zoho itself produced), and the same flag therefore answers
    "should this row be pushed back". One switch, not two that can disagree.

    An explicit ``zoho_dirty`` in *values* wins — that is how the push phase
    clears the flag and how a conflict resolved in Zoho's favour discards the
    native edit.
    """
    if not touch or table not in ZOHO_TRACKED_TABLES or "zoho_dirty" in values:
        return values
    return {**values, "zoho_dirty": True}


# ── The mirror write guard (WS-53 CRM-Z6) ──────────────────────────────────

#: The record tables. In Mirror mode a provider owns their rows.
#: ``crm_module_records`` joins them (CRM-Z10d): the generic-module edit route
#: calls the guard, and the sync writes through its own door and never does.
MIRROR_RECORD_TABLES: frozenset[str] = frozenset({
    "crm_companies", "crm_contacts", "crm_leads", "crm_deals",
    "crm_module_records",
})

#: Targets that the guard refuses on a CREATE only (WS-OPS OPM-1b). They are no
#: table. The catalog product is a Studio record of the system package
#: ``crm``. In Mirror mode Zoho owns the products: the sync mirrors its
#: ``Products`` module into ``crm_module_records``. So a new product is made in
#: Zoho, and ``POST /crm/products`` gives 409 ``mirror_mode_create``. The PATCH of its
#: tax fields (CRX 10f-3) passes ``creating=True`` too, so it gets the same 409.
CATALOG_PRODUCT = "studio:crm.product"
#: CRX 10f-1 (task 6199): the price of a catalog product. Zoho owns the products of
#: a Mirror org, and so their prices. ``routes/crm/prices.py`` passes
#: ``creating=True`` on each write of a price, so a Mirror org gets 409
#: ``mirror_mode_create`` for a new price and for a change alike.
CATALOG_PRICE = "studio:crm.price"
MIRROR_CREATE_ONLY: frozenset[str] = frozenset({CATALOG_PRODUCT, CATALOG_PRICE})

#: Targets that the guard refuses on each write (CRX-1a). They are no table. A
#: module that the org makes is a Studio object of the system package ``crm``,
#: and it belongs to the Native CRM. So a Mirror org makes none, and it
#: changes no record of one: 409 ``mirror_mode_module``.
OWN_MODULE = "studio:crm.module"
MIRROR_NATIVE_ONLY: frozenset[str] = frozenset({OWN_MODULE})

#: The quotes (CRX 10g-1, task 7089). Zoho owns the deals of a Mirror org, and so
#: their quotes. Each write of a quote is 409 ``mirror_mode_quote``.
CRM_QUOTES = "crm_quotes"

#: Pipeline settings. In Mirror mode the provider owns the stage picklist and
#: the deal pipelines (WS-53 CRM-Q2).
MIRROR_SETTINGS_TABLES: frozenset[str] = frozenset({
    "crm_deal_statuses", "crm_lead_statuses", "crm_lost_reasons",
    "crm_pipelines", "crm_pipeline_stages",
    # CRM-M4a: the lead statuses of each lead pipeline. A Mirror org creates
    # no pipeline, so each write gives 409.
    "crm_lead_pipeline_stages",
    # CRM-C4a (§20.7 item 10): the field studio. In Mirror mode Zoho owns the
    # fields until CRM-C5, so each studio route gives 409. The sync writes
    # `crm_field_defs` with raw SQL and never calls the guard.
    "crm_field_defs", "crm_field_sections",
    # CRM-C6a (§20.9): the lead-conversion mapping. In Mirror mode Zoho owns
    # it (CRM-C6b reads it), so each mapping route gives 409.
    "crm_convert_mappings",
})

#: The tables of the field studio, for the sentence of their 409.
FIELD_STUDIO_TABLES: frozenset[str] = frozenset({"crm_field_defs", "crm_field_sections"})

#: The Metorite-only columns of each settings table (WS-53 CRM-C3, migration
#: 257, ``crm_platform.md`` §20.6 item 1). In Mirror mode an admin may write
#: these and no other column. No Zoho write reads them (D95: one store, two
#: writers, fenced doors). The sync writes them in one case only. When
#: :func:`merge_status_from_source` folds two rows, the kept row takes the
#: folded row's value for a NULL column, and ``hidden`` follows its own rule
#: (task #1096). No other SQL of the sync names them.
#: ``max_dwell_days`` is here because UX-Q5 lets a Mirror admin set it (§19.4).
#: Fence: ``tests/unit/test_crm_mirror_readonly.py`` names this map exactly, and
#: its SQL scan refuses each of these names in ``crm_sync/`` and ``crm_sources/``.
MIRROR_OVERLAY_COLUMNS: dict[str, frozenset[str]] = {
    "crm_deal_statuses": frozenset({
        "hidden", "ui_position", "ui_probability", "ui_color", "max_dwell_days",
    }),
    "crm_lead_statuses": frozenset({
        "hidden", "ui_position", "ui_probability", "ui_color",
    }),
    "crm_lost_reasons": frozenset({"hidden"}),
}

#: ``ext_source`` value → the name a person reads.
SOURCE_LABELS: dict[str, str] = {"zoho": "Zoho"}


def source_label(source: str | None) -> str:
    return SOURCE_LABELS.get(str(source or "").lower(), str(source or "the source"))


async def is_mirror_mode(
    db: Any, organization_id: str | None, *, lock: bool = False,
) -> bool:
    """True when ``crm_settings.mode`` is ``'mirror'`` for the organization.

    Read on each guarded write and cached nowhere, so a mode change takes
    effect on the next request. The organization comes from the bound tenant
    (never from the request). Row level security filters the read as well.

    ``lock=True`` reads the row ``FOR SHARE`` (CRM-Z10b), as a sync page does
    (``engine.MODE_SHARE_SQL``). The switch to Native takes the row ``FOR
    UPDATE``, so a write that read ``mirror`` commits before the switch folds
    the overlay, and a write that starts later reads ``native``. The write
    guard (:func:`assert_writable`) and the auto-lead step use it.
    """
    share = " FOR SHARE" if lock else ""
    if organization_id:
        row = (await db.execute(
            text(
                "SELECT mode FROM crm_settings "
                f"WHERE organization_id = CAST(:organization_id AS uuid){share}"
            ),
            {"organization_id": str(organization_id)},
        )).first()
    else:
        row = (await db.execute(text(f"SELECT mode FROM crm_settings{share}"))).first()
    return row is not None and getattr(row, "mode", None) == "mirror"


def _conflict(code: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(
        status_code=409, detail={"code": code, "message": message, **extra},
    )


async def refuse_in_mirror_mode(
    db: Any, code: str, message: str, *, lock: bool = False,
) -> None:
    """409 ``code`` when the organization is in Mirror mode. For whole routes.

    ⚠️ ``lock=True`` is for a route that locks a CRM row and then writes another one (task
    7491). It holds the settings row first, as the start over does. Without it, each can hold
    what the other wants (40P01). Fence: ``test_crm_reset_locks_r8.py``."""
    if await is_mirror_mode(db, current_tenant(), lock=lock):
        raise _conflict(code, message)


#: The fewest moves of the log that let a Mirror org read its stage moves (CRX
#: 7b). With fewer, a funnel of estimates only would look like a finding.
MIRROR_MOVES_MIN = 10

#: The moves of a Mirror org: the ones that the sync saw and the ones of the
#: Zoho history (CRX 7a). ``n`` counts both. ``since`` is the first move of the
#: SYNC only: one old history row of one deal must not move the day of the org.
#: With no move of the sync, it is the first move of the history.
_MIRROR_MOVES_SQL = (
    "SELECT count(*) AS n, COALESCE(min(changed_at) FILTER (WHERE origin = 'mirror'), "
    "min(changed_at)) AS since FROM crm_status_changes "
    "WHERE organization_id = CAST(:org AS uuid) AND event = 'move' "
    "AND origin IN ('mirror', 'zoho_history')"
)


async def mirror_moves_since(db: Any, organization_id: str | None) -> datetime | None:
    """The time of the first move that the sync saw, for a Mirror org that may
    read its moves, else None (CRX 7b, task 6189).

    The org needs ``CRM_MIRROR_JOURNEY_ORGS`` (``flags.mirror_journey_allowed``)
    AND :data:`MIRROR_MOVES_MIN` moves. The gate counts the moves of the sync AND
    of the Zoho history. The time is the first move of the sync only (origin
    ``mirror``), because the history of one deal can go back years. With no move
    of the sync, it is the first move of the history. An org off the flag sends no
    SQL. The caller knows that the org is in Mirror mode."""
    if not organization_id or not mirror_journey_allowed(organization_id):
        return None
    row = (await db.execute(
        text(_MIRROR_MOVES_SQL), {"org": str(organization_id)},
    )).first()
    if row is None or int(row.n or 0) < MIRROR_MOVES_MIN:
        return None
    return row.since


async def refuse_unread_moves(db: Any, code: str, message: str) -> datetime | None:
    """The ONE gate of each read of the stage moves (CRX 7b, task 6189): the
    funnel, the flow and the journey strip. The cohorts (5d) keep the 409 of a
    Mirror org, because a Mirror record has no entry date and is in no month.

    A Native org reads, and gets None. A Mirror org reads when
    :func:`mirror_moves_since` gives a time, and gets that time: the moves count
    from then. Each other org gets the 409 ``code`` of before."""
    org = current_tenant()
    if not await is_mirror_mode(db, org):
        return None
    since = await mirror_moves_since(db, org)
    if since is None:
        raise _conflict(code, message)
    return since


async def assert_writable(
    db: Any, organization_id: str | None, entity: Any,
    fields: dict[str, Any] | None = None, *,
    row: Any = None, record_id: str | None = None, creating: bool = False,
    lock: bool = True,
) -> None:
    """Refuse a native write to data that a provider owns (CRM-Z6, Mirror mode).

    ``entity`` is an :class:`Entity` or a table name. This guard is the ONE
    write guard (``crm_platform.md`` §3.5 rule 2). :func:`insert_row` and
    :func:`update_row` call it, and each route that writes with raw SQL (a
    delete) or acts before it writes (a status move) calls it first with the
    loaded ``row``. In Native mode, or with no mode, it does nothing.

    * a write to a row with ``ext_source`` set: 409 ``mirrored_record``;
    * a new lead, deal, contact or company: 409 ``mirror_mode_create``;
    * a new catalog product (:data:`MIRROR_CREATE_ONLY`, OPM-1b): 409
      ``mirror_mode_create``. A change of it or of its price passes ``creating=True``
      too, so it gets the same answer;
    * a write to a module that the org made (:data:`MIRROR_NATIVE_ONLY`,
      CRX-1a): 409 ``mirror_mode_module``;
    * a write to a quote (:data:`CRM_QUOTES`, CRX 10g-1): 409 ``mirror_mode_quote``;
    * a write to pipeline settings: 409 ``mirror_mode_settings``, except an
      edit whose every column is in :data:`MIRROR_OVERLAY_COLUMNS` (CRM-C3);
    * an activity with ``ext_source`` NULL passes (§3.3).

    The sync's ``upsert_from_source`` is the only bypass. It never calls this.

    It reads the mode ``FOR SHARE`` (CRM-Z10b), so the write that follows
    holds the mode until it commits, and the switch to Native waits for it.
    ⚠️ ``lock=False`` is for a session that writes nothing. The session that writes
    calls it again with the lock (``quotes.quote_pdf`` and ``quotes._issue``).
    """
    table = getattr(entity, "table", entity)
    guarded = (
        table in MIRROR_RECORD_TABLES or table in MIRROR_SETTINGS_TABLES
        or table == "crm_activities"
        or (table in MIRROR_CREATE_ONLY and creating)
        or table in MIRROR_NATIVE_ONLY
        or table == CRM_QUOTES
    )
    if not guarded or not await is_mirror_mode(db, organization_id, lock=lock):
        return
    if table == CRM_QUOTES:
        raise _conflict(
            "mirror_mode_quote",
            "Your CRM shows a copy of Zoho, so you make no quote here. "
            "Make it in Zoho, or move the CRM here first.",
        )
    if table in MIRROR_NATIVE_ONLY:
        raise _conflict(
            "mirror_mode_module",
            "Your CRM shows a copy of Zoho, so it takes no module of your own. "
            "Move the CRM here first.",
        )
    if table in MIRROR_SETTINGS_TABLES:
        # The overlay is Metorite-only, so a Mirror admin may edit it. A create
        # or a delete is never an overlay edit, and neither is an empty edit.
        overlay = MIRROR_OVERLAY_COLUMNS.get(table, frozenset())
        if fields and not creating and set(fields) <= overlay:
            return
        if table == "crm_convert_mappings":
            raise _conflict(
                "mirror_mode_settings",
                "The conversion mapping comes from Zoho. Change it in Zoho.",
            )
        if table in FIELD_STUDIO_TABLES:
            raise _conflict(
                "mirror_mode_settings",
                "The fields come from Zoho. Change them in Zoho.",
            )
        raise _conflict(
            "mirror_mode_settings",
            "The stages, pipelines and lost reasons come from Zoho. Change them in Zoho.",
        )
    if creating:
        if table == "crm_activities":
            return
        raise _conflict(
            "mirror_mode_create",
            "In Mirror mode, new records are created in Zoho. "
            "Create it there; the next sync brings it here.",
            source="zoho",
        )
    if row is None and record_id is not None:
        row = await load_row(db, table, record_id)
    source = getattr(row, "ext_source", None) if row is not None else None
    if source:
        raise _conflict(
            "mirrored_record",
            f"This record comes from {source_label(source)}. "
            f"Change it in {source_label(source)}; "
            "the next sync brings the change here.",
            source=source,
        )


async def insert_row(db: Any, table: str, values: dict[str, Any]) -> Any:
    await assert_writable(db, current_tenant(), table, values, creating=True)
    reject_null_on_defaulted(table, values)
    values = mark_dirty_on_insert(table, values)
    columns = list(values)
    placeholders = ", ".join(_placeholder(c) for c in columns)
    return (await db.execute(
        text(
            f"INSERT INTO {table} ({', '.join(columns)}) "
            f"VALUES ({placeholders}) RETURNING *"
        ),
        _bindable(values),
    )).fetchone()


@dataclass(frozen=True)
class CustomMerge:
    """A change to ``custom`` that names some keys and leaves the rest (CRM-C4a).

    ``put`` holds the keys to write and ``drop`` the keys to remove. A plain
    dict in ``values["custom"]`` replaces the whole object. This merges per
    key in one statement, with jsonb ``||`` and ``-``, so two edits of two
    keys never lose one. A key that the write does not name keeps its value,
    and so does the value of a retired field (``crm_platform.md`` §20.7 item 5).
    """

    put: dict[str, Any]
    drop: tuple[str, ...] = ()


#: The assignment of a :class:`CustomMerge`. Both values are bound.
CUSTOM_MERGE_SQL = (
    "custom = (COALESCE(custom, '{}'::jsonb) || CAST(:custom AS jsonb)) "
    "- CAST(:custom_drop AS text[])"
)


#: CRX 10b: a new owner of a lead clears the reason of the rule that gave the
#: old one. This is the ONE place for it, so the patch, the import, the merge,
#: the bulk edit and the chat cannot miss it. The right side of SET reads the
#: old row. A lead with no reason keeps its NULL, and the case and the spaces
#: of an address do not count as a new owner. Fence: ``test_crm_assign_r8.py``.
OWNER_REASON_CLEAR_SQL = (
    "owner_reason = CASE WHEN owner_reason IS NOT NULL "
    "AND lower(btrim(COALESCE(owner_email, ''))) IS DISTINCT FROM "
    "lower(btrim(COALESCE(CAST(:owner_email AS text), ''))) "
    "THEN NULL ELSE owner_reason END"
)


async def update_row(
    db: Any, table: str, record_id: str, values: dict[str, Any],
    *, touch: bool = True,
) -> Any:
    await assert_writable(db, current_tenant(), table, values, record_id=record_id)
    reject_null_on_defaulted(table, values)
    values = mark_dirty_on_update(table, values, touch=touch)
    merge = values.get("custom")
    plain = (
        {c: v for c, v in values.items() if c != "custom"}
        if isinstance(merge, CustomMerge) else values
    )
    assignments = [f"{c} = {_placeholder(c)}" for c in plain]
    bound = _bindable(plain)
    if isinstance(merge, CustomMerge):
        assignments.append(CUSTOM_MERGE_SQL)
        bound["custom"] = json.dumps(merge.put)
        bound["custom_drop"] = list(merge.drop)
    if table == "crm_leads" and "owner_email" in plain and "owner_reason" not in plain:
        assignments.append(OWNER_REASON_CLEAR_SQL)
    if touch:
        assignments.append("updated_at = now()")
    return (await db.execute(
        text(
            f"UPDATE {table} SET {', '.join(assignments)} "
            f"WHERE id = CAST(:record_id AS uuid) RETURNING *"
        ),
        {**bound, "record_id": record_id},
    )).fetchone()


#: Columns an ``ON CONFLICT (organization_id, zoho_id)`` upsert writes on
#: INSERT and never
#: rewrites on the conflict arm.
#:
#: ``zoho_id`` is the key it matched on. ``source`` is **provenance**: a row
#: typed into this app is ``'manual'`` forever, even after the sync pushes it
#: to Zoho and pulls it back. Rewriting it would flip every native-origin row
#: to ``'import'`` on its first echo — a silent, one-way rewrite of the column
#: the `source` filter and every "where did this come from" question read.
INSERT_ONLY_COLUMNS: frozenset[str] = frozenset({"zoho_id", "source"})


async def upsert_by_zoho_id(db: Any, table: str, values: dict[str, Any]) -> Any:
    """Write a row keyed on its Zoho provenance — §7.1's upsert.

    One statement, so a backfill replayed after a partial failure (or two
    cycles racing) cannot produce a second copy of the same Zoho record. The
    key is ``(organization_id, zoho_id)``, the per-tenant unique index of
    migration 241 (WS-53 CRM-T1). Two organizations may each hold the same
    Zoho id. ``organization_id`` is never in *values*: the column DEFAULT
    takes the tenant that the session bound, and the policy refuses another.

    ⚠️ It deliberately does **not** touch ``updated_at`` on the conflict arm.
    ``updated_at`` is the timestamp last-writer-wins compares against Zoho's
    ``Modified_Time``, so it has to keep meaning "when a HUMAN last changed
    this here". Bumping it on every pull would make the native side look
    perpetually newer and turn LWW into always-native-wins. (It also could not
    be applied generically: ``crm_activities`` has no such column.)

    ⚠️ Nor does it rewrite :data:`INSERT_ONLY_COLUMNS` — see that constant.
    """
    values = mark_dirty_on_insert(table, values)
    columns = list(values)
    placeholders = ", ".join(_placeholder(c) for c in columns)
    assignments = ", ".join(
        f"{c} = EXCLUDED.{c}" for c in columns if c not in INSERT_ONLY_COLUMNS
    )
    return (await db.execute(
        text(
            f"INSERT INTO {table} ({', '.join(columns)}) "
            f"VALUES ({placeholders}) "
            f"ON CONFLICT (organization_id, zoho_id) DO UPDATE SET {assignments} "
            f"RETURNING *"
        ),
        _bindable(values),
    )).fetchone()


#: The five tables a provider mirror may write (migration 244, CRM-Z3). Every
#: other crm_* table is native vocabulary or bookkeeping and has no ``ext_*``.
MIRROR_TABLES: frozenset[str] = frozenset({
    "crm_companies", "crm_contacts", "crm_leads", "crm_deals", "crm_activities",
})

#: Columns the mirror upsert never rewrites on the conflict arm. The first
#: two are the key. ``source`` is provenance, as in :data:`INSERT_ONLY_COLUMNS`.
MIRROR_INSERT_ONLY: frozenset[str] = frozenset({
    "ext_source", "ext_id", "source", "zoho_id",
})

#: Column names the mirror upsert refuses. ``id`` and ``created_at`` belong to
#: the row, ``organization_id`` to the bound session, and ``zoho_dirty`` to the
#: native write path.
MIRROR_REFUSED: frozenset[str] = frozenset({
    "id", "organization_id", "zoho_dirty", "created_at",
})

#: The settings tables a provider mirror may also write (CRM-Q2). They are keyed
#: ``(organization_id, ext_source, ext_id)`` like the five above, but they have
#: no ``zoho_id`` column, and the sync writes them only from the discovery step.
MIRROR_SETTINGS_SOURCE_TABLES: frozenset[str] = frozenset({"crm_pipelines"})

_COLUMN_NAME = re.compile(r"^[a-z_][a-z0-9_]*$")


async def upsert_from_source(db: Any, table: str, values: dict[str, Any]) -> Any:
    """Write a row a provider owns, keyed on ``(organization_id, ext_source, ext_id)``.

    This is the mirror's ONE write path (WS-53 CRM-Z3). Two calls with one key
    give one row, and the second updates it. Two organizations may each hold
    the same ``ext_id``, because the key includes the tenant, and the tenant
    comes from the column DEFAULT that the bound session sets.

    A mirror write is not a native edit, so this never sets ``zoho_dirty``.
    A caller that passes it gets a ``ValueError``, because the sync would push
    the row straight back to the provider. Callers outside ``gateway/crm_sync/``
    must not import this: ``tests/unit/test_crm_upsert_from_source_fence.py``
    refuses it.

    Like :func:`upsert_by_zoho_id`, it leaves ``updated_at`` alone on the
    conflict arm, so last-writer-wins keeps comparing against ``ext_modified_at``.
    The conflict arm overwrites every passed column: deciding WHETHER the source
    is newer than a native edit is the caller's job, before it calls.

    ⚠️ A Zoho row also gets ``zoho_id = ext_id`` (CRM-Z3 review, P1). The old
    sync pushes an activity whose ``zoho_id`` is NULL as a NEW Zoho record, and
    the old importer keys on ``zoho_id``. Without it, a mirrored activity went
    back to Zoho as a duplicate, and the importer made a second native row.

    Column names come from the caller's dict, so each one must be a plain
    identifier and none may be in :data:`MIRROR_REFUSED`.
    """
    if table not in MIRROR_TABLES and table not in MIRROR_SETTINGS_SOURCE_TABLES:
        raise ValueError(
            f"upsert_from_source: {table!r} is not a mirror table "
            f"(allowed: {sorted(MIRROR_TABLES | MIRROR_SETTINGS_SOURCE_TABLES)})"
        )
    for required in ("ext_source", "ext_id"):
        if not values.get(required):
            raise ValueError(f"upsert_from_source: {required!r} is required")
    for column in values:
        if column in MIRROR_REFUSED:
            raise ValueError(f"upsert_from_source: {column!r} must not be passed")
        if not _COLUMN_NAME.match(column):
            raise ValueError(f"upsert_from_source: {column!r} is not a column name")
    if values["ext_source"] == "zoho" and table in MIRROR_TABLES:
        if values.get("zoho_id") not in (None, values["ext_id"]):
            raise ValueError("upsert_from_source: zoho_id must equal ext_id for Zoho")
        values = {**values, "zoho_id": values["ext_id"]}
    columns = list(values)
    placeholders = ", ".join(_placeholder(c) for c in columns)
    assignments = ", ".join(
        f"{c} = EXCLUDED.{c}" for c in columns if c not in MIRROR_INSERT_ONLY
    ) or "ext_id = EXCLUDED.ext_id"  # a key-only write still RETURNs the row
    return (await db.execute(
        text(
            f"INSERT INTO {table} ({', '.join(columns)}) "
            f"VALUES ({placeholders}) "
            f"ON CONFLICT (organization_id, ext_source, ext_id) "
            f"DO UPDATE SET {assignments} RETURNING *"
        ),
        _bindable(values),
    )).fetchone()


async def delete_from_source(
    db: Any, table: str, ext_source: str, ext_ids: Sequence[str],
) -> int:
    """Delete the mirror rows that a provider deleted. Returns how many went.

    The second door of the mirror write path (WS-53 CRM-Z4), beside
    :func:`upsert_from_source`, with the same table allowlist and the same
    fence (``tests/unit/test_crm_upsert_from_source_fence.py`` refuses both
    names outside ``gateway/crm_sync/``). It matches ``ext_source`` and
    ``ext_id`` only, so a native row (both NULL) is never touched. The
    tenant policy binds the organization.

    It writes NO tombstone. A tombstone queues a delete for the provider, and
    this delete came from the provider.
    """
    if table not in MIRROR_TABLES and table not in MIRROR_SETTINGS_SOURCE_TABLES:
        raise ValueError(
            f"delete_from_source: {table!r} is not a mirror table "
            f"(allowed: {sorted(MIRROR_TABLES | MIRROR_SETTINGS_SOURCE_TABLES)})"
        )
    if not ext_source:
        raise ValueError("delete_from_source: 'ext_source' is required")
    ids = sorted({str(i) for i in ext_ids if i})
    if not ids:
        return 0
    result = await db.execute(
        text(
            f"DELETE FROM {table} WHERE ext_source = :ext_source "
            f"AND ext_id = ANY(CAST(:ext_ids AS text[]))"
        ),
        {"ext_source": ext_source, "ext_ids": ids},
    )
    return int(result.rowcount or 0)


async def set_pipeline_stages_from_source(
    db: Any, pipeline_id: str, stages: Sequence[tuple[str, int]],
) -> None:
    """Set which stages sit in one MIRRORED pipeline, and in what order.

    The third door of the mirror write path (WS-53 CRM-Q2), beside
    :func:`upsert_from_source` and :func:`delete_from_source`, with the same
    fence (``tests/unit/test_crm_upsert_from_source_fence.py`` refuses all three
    names outside ``gateway/crm_sync/``). ``crm_pipeline_stages`` has no
    ``ext_id``, so the ``(pipeline_id, status_id)`` key is the whole identity.

    *stages* is ``[(status_id, position), ...]``. A stage that the list leaves
    out is removed from the pipeline. The stage row (``crm_deal_statuses``) stays,
    because it is one global list. The tenant policy binds the organization.
    """
    ids = [str(status_id) for status_id, _ in stages]
    await db.execute(
        text(
            "DELETE FROM crm_pipeline_stages WHERE pipeline_id = CAST(:p AS uuid) "
            "AND NOT (status_id = ANY(CAST(:ids AS uuid[])))"
        ),
        {"p": pipeline_id, "ids": ids},
    )
    for status_id, position in stages:
        await db.execute(
            text(
                "INSERT INTO crm_pipeline_stages (pipeline_id, status_id, position) "
                "VALUES (CAST(:p AS uuid), CAST(:s AS uuid), :pos) "
                "ON CONFLICT (pipeline_id, status_id) "
                "DO UPDATE SET position = EXCLUDED.position"
            ),
            {"p": pipeline_id, "s": str(status_id), "pos": int(position)},
        )


async def set_deal_contacts_from_source(
    db: Any, deal_id: str, contacts: Sequence[tuple[str, str | None]],
) -> tuple[int, int]:
    """Set the contacts, and their roles, of one MIRRORED deal (WS-53 CRM-Q5).

    The fourth door of the mirror write path, beside :func:`upsert_from_source`,
    :func:`delete_from_source` and :func:`set_pipeline_stages_from_source`, with
    the same fence (``tests/unit/test_crm_upsert_from_source_fence.py``).
    ``crm_deal_contacts`` has no ``ext_id``, so ``(deal_id, contact_id)`` is the
    natural key. *contacts* is ``[(contact_id, role), ...]`` with LOCAL ids.

    A row that the list leaves out is removed only when its ``ext_source`` is
    ``'zoho'`` (migration 249), so a link a person made here on a mirrored deal
    survives. The primary contact is never removed. The primary comes from the ``Contact_Name`` of the deal itself, and a deal can
    list no role for it. ``is_primary`` is never changed here. The tenant
    policy binds the organization, and the column default fills it on insert.

    Returns ``(written, removed)``.
    """
    ids = [str(contact_id) for contact_id, _ in contacts]
    removed = await db.execute(
        text(
            "DELETE FROM crm_deal_contacts WHERE deal_id = CAST(:d AS uuid) "
            "AND ext_source = 'zoho' AND NOT is_primary AND NOT (contact_id = ANY(CAST(:ids AS uuid[])))"
        ),
        {"d": deal_id, "ids": ids},
    )
    for contact_id, role in contacts:
        await db.execute(
            text(
                "INSERT INTO crm_deal_contacts (deal_id, contact_id, role, ext_source) "
                "VALUES (CAST(:d AS uuid), CAST(:c AS uuid), :role, 'zoho') "
                "ON CONFLICT (deal_id, contact_id) DO UPDATE SET "
                "role = EXCLUDED.role, ext_source = 'zoho' "
                "WHERE crm_deal_contacts.ext_source = 'zoho' "
                "OR crm_deal_contacts.is_primary"
            ),
            {"d": deal_id, "c": str(contact_id), "role": role},
        )
    return len(contacts), int(removed.rowcount or 0)


#: A status table → (the record table that points at it, the ``crm_views``
#: entity whose ``status`` filter holds its ids). Two entries, written out, so
#: the merge never names a table that a caller chose.
STATUS_REFERENCES: dict[str, tuple[str, str]] = {
    "crm_deal_statuses": ("crm_deals", "deals"),
    "crm_lead_statuses": ("crm_leads", "leads"),
}


#: The pipeline membership table of each status table (CRM-Q2, CRM-M4a).
_STAGE_TABLES: dict[str, str] = {
    "crm_deal_statuses": "crm_pipeline_stages",
    "crm_lead_statuses": "crm_lead_pipeline_stages",
}


async def merge_status_from_source(
    db: Any, table: str, keep_id: str, drop_id: str, name: str,
) -> None:
    """Fold one stage row into another, then give the kept row its new name.

    The seventh door of the mirror write path (WS-53 CRM-C3, ``crm_platform.md``
    §20.6 item 8). Only ``gateway/crm_sync/`` may name it
    (``tests/unit/test_crm_upsert_from_source_fence.py``).

    The case: a record pull reads a stage name that Zoho renamed before the
    picklist read. It inserts a row under the new name with no ``ext_id``. The
    picklist read then finds the row that holds the ``ext_id`` under the old
    name. A rename would break the unique name of the org. So:

    * *keep_id* is the row with the ``ext_id``. It holds the overlay, so it
      stays.
    * Each deal or lead, each pipeline membership and each saved view that
      names *drop_id* moves to *keep_id*. A pipeline that holds both rows
      keeps one membership, at the place of *keep_id*. These are the only
      references to a status id: the foreign keys of ``crm_deals``,
      ``crm_leads``, ``crm_pipeline_stages`` and ``crm_lead_pipeline_stages``
      (CRM-M4a), and the ``status`` filter of a view.
    * ``crm_status_changes`` keeps the names and, since CRX 4a, the stage ids
      of the time of the move. A row that names the merged stage keeps its id.
    * **The overlay rule** (task #1096). The kept row's overlay wins. A NULL
      overlay column of the kept row takes the value of the folded row, so a
      value that only the folded row holds does not go. The columns are
      :data:`MIRROR_OVERLAY_COLUMNS` less ``hidden``. An empty
      ``required_fields`` of a kept deal stage takes the list of the folded
      row in the same way.
    * **The hidden rule** (task #1096). ``hidden`` is NOT NULL, so the merge
      cannot tell "never set" from "shown on purpose". The kept row shows
      when either row showed. An admin can hide the empty Zoho-id lane while
      the folded row holds the records. A lane that shows in error costs less
      than a hidden lane that holds deals.
    * The *drop_id* row goes, and the kept row takes *name*.

    The sync calls it in two cases. A Zoho rename that a record pull read
    first, and the heal of an org that the old name rule split (a row named by
    ``actual_value`` with the Zoho id, and a row named by the label with
    none).

    It takes no savepoint and catches nothing. The caller runs it inside one
    transaction, and a failed statement fails the caller's step.
    """
    try:
        records, view_entity = STATUS_REFERENCES[table]
    except KeyError:
        raise ValueError(
            f"merge_status_from_source: {table!r} is not a status table "
            f"(allowed: {sorted(STATUS_REFERENCES)})"
        ) from None
    keep, drop = str(keep_id), str(drop_id)
    if keep == drop:
        raise ValueError("merge_status_from_source: the two rows are one row")
    ids = {"keep": keep, "drop": drop}
    await db.execute(
        text(
            f"UPDATE {records} SET status_id = CAST(:keep AS uuid) "
            "WHERE status_id = CAST(:drop AS uuid)"
        ),
        ids,
    )
    # CRM-M4a repair 1: a lead status sits in lead pipelines, so a merged
    # lead status keeps its places there too, and the cascade takes none.
    stages = _STAGE_TABLES.get(table)
    if stages is not None:
        await db.execute(
            text(
                f"DELETE FROM {stages} ps "
                "WHERE ps.status_id = CAST(:drop AS uuid) AND EXISTS ("
                f"SELECT 1 FROM {stages} k WHERE k.pipeline_id = "
                "ps.pipeline_id AND k.status_id = CAST(:keep AS uuid))"
            ),
            ids,
        )
        # CRM-M3b: a moved deal membership holds the values of the folded row.
        # It takes NULL, so it reads the kept row, as one value per stage of
        # Mirror mode needs (migration 513).
        values = (
            ", probability = NULL, max_dwell_days = NULL"
            if stages == "crm_pipeline_stages" else ""
        )
        await db.execute(
            text(
                f"UPDATE {stages} SET status_id = CAST(:keep AS uuid){values} "
                "WHERE status_id = CAST(:drop AS uuid)"
            ),
            ids,
        )
    await db.execute(
        text(
            "UPDATE crm_views SET filters = jsonb_set(filters, '{status}', "
            "to_jsonb(CAST(:keep AS text))) "
            "WHERE entity = :entity AND filters->>'status' = :drop"
        ),
        {**ids, "entity": view_entity},
    )
    # The overlay rule of the docstring: the kept row wins, and a NULL column
    # of it takes the folded row's value. The hidden rule: the kept row shows
    # when either row showed. Before the DELETE, which ends the folded row.
    fills = [
        f"{column} = COALESCE(k.{column}, d.{column})"
        for column in sorted(MIRROR_OVERLAY_COLUMNS[table] - {"hidden"})
    ]
    fills.append("hidden = k.hidden AND d.hidden")
    if table == "crm_deal_statuses":
        fills.append(
            "required_fields = CASE WHEN cardinality(k.required_fields) = 0 "
            "THEN d.required_fields ELSE k.required_fields END"
        )
    await db.execute(
        text(
            f"UPDATE {table} k SET {', '.join(fills)} FROM {table} d "
            "WHERE k.id = CAST(:keep AS uuid) AND d.id = CAST(:drop AS uuid)"
        ),
        ids,
    )
    await db.execute(text(f"DELETE FROM {table} WHERE id = CAST(:drop AS uuid)"), ids)
    await db.execute(
        text(f"UPDATE {table} SET name = :name WHERE id = CAST(:keep AS uuid)"),
        {"keep": keep, "name": name},
    )


# ── The generic record store (WS-53 CRM-Q6a, migration 251) ────────────────

#: A provider module API name: a letter, then letters, digits and ``_``. The
#: name reaches only a bound parameter, and the check keeps junk out of the key.
_MODULE_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,99}$")

#: The columns that the module door writes. The caller passes no column name.
MODULE_RECORD_COLUMNS: tuple[str, ...] = (
    "name", "owner_email", "fields", "ext_url", "ext_created_at", "ext_modified_at",
)

_UPSERT_MODULE_RECORD_SQL = (
    "INSERT INTO crm_module_records (module, ext_source, ext_id, name, "
    "owner_email, fields, ext_url, ext_created_at, ext_modified_at) VALUES "
    "(:module, :ext_source, :ext_id, :name, :owner_email, CAST(:fields AS jsonb), "
    ":ext_url, :ext_created_at, :ext_modified_at) "
    "ON CONFLICT (organization_id, ext_source, module, ext_id) DO UPDATE SET "
    "name = EXCLUDED.name, owner_email = EXCLUDED.owner_email, "
    "fields = EXCLUDED.fields, ext_url = EXCLUDED.ext_url, "
    "ext_created_at = EXCLUDED.ext_created_at, "
    "ext_modified_at = EXCLUDED.ext_modified_at, updated_at = now() "
    # A replay of the same record changes nothing, not even updated_at.
    "WHERE (crm_module_records.name, crm_module_records.owner_email, "
    "crm_module_records.fields, crm_module_records.ext_url, "
    "crm_module_records.ext_created_at, crm_module_records.ext_modified_at) "
    "IS DISTINCT FROM (EXCLUDED.name, EXCLUDED.owner_email, EXCLUDED.fields, "
    "EXCLUDED.ext_url, EXCLUDED.ext_created_at, EXCLUDED.ext_modified_at) "
    "RETURNING id"
)


def _module_key(ext_source: str, module: str) -> None:
    if not ext_source:
        raise ValueError("module records: 'ext_source' is required")
    if not _MODULE_NAME.match(module or ""):
        raise ValueError(f"module records: {module!r} is not a module API name")


async def upsert_module_records_from_source(
    db: Any, ext_source: str, module: str, ext_id: str, values: dict[str, Any],
) -> bool:
    """Write one record of a generic module, keyed on
    ``(organization_id, ext_source, module, ext_id)`` (WS-53 CRM-Q6a).

    The fifth door of the mirror write path, beside :func:`upsert_from_source`,
    with the same fence (``tests/unit/test_crm_upsert_from_source_fence.py``
    refuses its name outside ``gateway/crm_sync/``). No native writer of
    ``crm_module_records`` exists. The table has no ``zoho_id`` column, so this
    door sets none.

    *values* holds only :data:`MODULE_RECORD_COLUMNS`. A key outside them is a
    ``ValueError``, so a column name never comes from the caller. The tenant
    comes from the column DEFAULT that the bound session sets.

    Returns True when a row was written, and False for a replay that changed
    nothing.
    """
    _module_key(ext_source, module)
    if not ext_id:
        raise ValueError("module records: 'ext_id' is required")
    unknown = sorted(set(values) - set(MODULE_RECORD_COLUMNS))
    if unknown:
        raise ValueError(f"module records: {unknown} are not columns this door writes")
    params = {column: values.get(column) for column in MODULE_RECORD_COLUMNS}
    params["fields"] = json.dumps(params["fields"] or {}, default=str)
    row = (await db.execute(text(_UPSERT_MODULE_RECORD_SQL), {
        **params, "module": module, "ext_source": ext_source, "ext_id": str(ext_id),
    })).first()
    return row is not None


async def delete_module_records_from_source(
    db: Any, ext_source: str, module: str, ext_ids: Sequence[str],
    *, org: str | None = None,
) -> int:
    """Delete the generic records that a provider deleted. Returns how many went.

    The sixth door of the mirror write path (WS-53 CRM-Q6a), with the same
    fence as :func:`delete_from_source`. It matches the module, ``ext_source``
    and ``ext_id``, and the tenant policy binds the organization.

    *org* (task 3870): the delete walk of a generic module names the org in
    the statement too, beside the policy. The deleted list passes none, and
    its statement is as before.
    """
    _module_key(ext_source, module)
    ids = sorted({str(i) for i in ext_ids if i})
    if not ids:
        return 0
    params: dict[str, Any] = {"ext_source": ext_source, "module": module, "ext_ids": ids}
    sql = (
        "DELETE FROM crm_module_records WHERE ext_source = :ext_source "
        "AND module = :module AND ext_id = ANY(CAST(:ext_ids AS text[]))"
    )
    if org is not None:
        sql += " AND organization_id = CAST(:org AS uuid)"
        params["org"] = org
    result = await db.execute(text(sql), params)
    return int(result.rowcount or 0)


#: Task 3870: the seen stamp of the generic records that one page of a
#: complete full read listed. It sets ``ext_seen_at`` and nothing else, so
#: ``updated_at`` and the content stay as they are. A row that has the stamp
#: already is not written again.
MARK_MODULE_SEEN_SQL = (
    "UPDATE crm_module_records SET ext_seen_at = :seen "
    "WHERE organization_id = CAST(:org AS uuid) AND ext_source = :ext_source "
    "AND module = :module AND ext_id = ANY(CAST(:ext_ids AS text[])) "
    "AND (ext_seen_at IS NULL OR ext_seen_at < :seen)"
)


async def mark_module_records_seen_from_source(
    db: Any, ext_source: str, module: str, ext_ids: Sequence[str], seen_at: datetime,
    *, org: str,
) -> int:
    """Stamp the generic records that a full read of the provider listed
    (WS-53 task 3870, ``crm_platform.md`` §18.7). Returns how many rows moved.

    The third door of the generic record store, with the same fence as
    :func:`delete_module_records_from_source`. Only the delete walk of
    ``gateway/crm_sync/engine.py`` calls it, in the transaction of the page.
    *seen_at* is the start of that read. The statement names the org, and the
    tenant policy binds it too. It is an UPDATE, so an id with no row here
    makes no row.
    """
    _module_key(ext_source, module)
    if not org:
        raise ValueError("module records: 'org' is required")
    ids = sorted({str(i) for i in ext_ids if i})
    if not ids:
        return 0
    result = await db.execute(text(MARK_MODULE_SEEN_SQL), {
        "seen": seen_at, "org": org, "ext_source": ext_source, "module": module,
        "ext_ids": ids,
    })
    return int(result.rowcount or 0)


# ── The field rules (WS-53 CRM-Q7a, migration 253) ─────────────────────────

#: The rows that one call of the field-rule door writes at most.
FIELD_RULE_BATCH = 500

#: CRM-Q18-1: the order in which a writer locks the rule rows of a provider.
#: ``(entity, field_api_name)`` is unique for each tenant and provider.
#:
#: ⚠️ CRM-Q18-1b: each column sorts with ``COLLATE "C"``. The collation of the
#: database (``en_US.utf8`` on our images) skips the ``_``, so it puts
#: ``Linked_Account`` before ``LinkedIn_URL``. Python sorts a ``str`` by code
#: point, and puts them the other way. ``"C"`` sorts UTF-8 text by byte, and
#: that is the code-point order. So a writer that sorts in Python with
#: :func:`field_rule_key` and this lock agree on one order.
FIELD_RULE_LOCK_ORDER = 'entity COLLATE "C", field_api_name COLLATE "C"'
#: Every rule row of a provider, locked in that ONE order. The plan approve
#: (``routes/crm/mapping_plans.py``), the sync's ``mark_stale``
#: (``crm_sync/field_rules.py``) and the proposer of CRM-Q7b
#: (``routes/crm/field_rules.py``) all lock through it before they write a
#: rule row, so none waits on another in a cycle (a 40P01 deadlock). Fence:
#: ``tests/unit/test_crm_map_plan_r8.py`` (the lock-order tests).
#:
#: CRM-Q18-3: it also reads ``opened_empty``, the column of the migration of
#: CRM-Q18-3. The sync's ``mark_stale`` passes it to
#: ``mapping.rule_stale_reason``, and the approve keeps it on a rule that
#: stays as it is. NULL means false.
FIELD_RULE_LOCK_SQL = (
    "SELECT id, entity, field_api_name, field_type, profile_version, "
    "target_column, status, opened_empty FROM crm_field_rules "
    "WHERE ext_source = :src "
    f"ORDER BY {FIELD_RULE_LOCK_ORDER} FOR UPDATE"
)


def field_rule_key(entity: str, field_api_name: str) -> tuple[str, str]:
    """The Python sort key of one rule row: ``(entity, field_api_name)``.

    CRM-Q18-1b. Each writer of more than one rule row in one transaction
    writes in the order of this key, which is the order of
    :data:`FIELD_RULE_LOCK_SQL`. Fence: ``tests/unit/test_crm_map_plan_r8.py``.
    """
    return (str(entity), str(field_api_name))

#: The four entities that a field rule can name.
MIRROR_RULE_ENTITIES: frozenset[str] = frozenset({"lead", "contact", "company", "deal"})


def _field_rule_target(table: str, column: str) -> Any:
    """The legal target ``column`` of ``table``, or a ``ValueError``.

    The column name reaches the SQL text, so it must be one of
    ``FIELD_RULE_TARGETS`` (``crm_sources/zoho/mapping.py``) for the entity of
    the table, and never a caller's word.
    """
    from gateway.crm_sources.zoho.mapping import ENTITY_TABLES, rule_target

    entity = next(
        (e for e, t in ENTITY_TABLES.items() if t == table and e in MIRROR_RULE_ENTITIES),
        None,
    )
    target = rule_target(entity, column) if entity else None
    if target is None or not _COLUMN_NAME.match(column):
        raise ValueError(f"field rules: {table}.{column} is not a rule target")
    return target


async def apply_field_rule_from_source(
    db: Any,
    table: str,
    column: str,
    ext_source: str,
    values: Sequence[tuple[str, Any]] | None,
    *,
    organization_id: str,
) -> int:
    """Write one batch of an approved field rule into a mirror table, or clear
    a free column. Returns the rows written (WS-53 CRM-Q7a).

    The seventh door of the mirror write path, beside :func:`upsert_from_source`.
    ``tests/unit/test_crm_upsert_from_source_fence.py`` lets only
    ``gateway/crm_sync/`` name it. It writes a raw UPDATE, so it leaves
    ``zoho_dirty`` and ``updated_at`` alone: a rule is not a native edit, and
    it must never push a row back to the provider.

    * *values* ``[(row id, value), ...]``: the backfill. Each value is already
      coerced to the column type. A row gets its value only when it is a row
      of *ext_source* and its column is still NULL, so the door never
      overwrites a value from the fixed map.
    * *values* ``None``: the clear of a free column (a rejected or stale rule).
      It sets the column to NULL on at most :data:`FIELD_RULE_BATCH` rows of
      *ext_source* that hold a value. The caller repeats it until it gives 0.
      A fixed column is refused: a full read restores it.

    *column* must be a legal target of the table's entity. The tenant policy
    binds the organization, and each statement also names *organization_id*,
    as :func:`reset_crm_from_admin` does. So a session with row level
    security off still writes one organization.
    """
    target = _field_rule_target(table, column)
    if not ext_source:
        raise ValueError("field rules: 'ext_source' is required")
    if not organization_id:
        raise ValueError("field rules: 'organization_id' is required")
    org = str(organization_id)
    if values is None:
        if target.standard_field is not None:
            raise ValueError(f"field rules: {column} is a fixed column, read it again")
        result = await db.execute(
            text(
                f"UPDATE {table} SET {column} = NULL "
                f"WHERE organization_id = CAST(:org AS uuid) AND id IN ("
                f"SELECT id FROM {table} WHERE organization_id = CAST(:org AS uuid) "
                f"AND ext_source = :src AND {column} IS NOT NULL "
                f"ORDER BY id LIMIT {FIELD_RULE_BATCH})"
            ),
            {"src": ext_source, "org": org},
        )
        return int(result.rowcount or 0)
    rows = [(str(row_id), value) for row_id, value in values if value is not None]
    if len(rows) > FIELD_RULE_BATCH:
        raise ValueError(f"field rules: at most {FIELD_RULE_BATCH} rows in one batch")
    written = 0
    for row_id, value in rows:
        result = await db.execute(
            text(
                f"UPDATE {table} SET {column} = :value WHERE id = CAST(:id AS uuid) "
                f"AND organization_id = CAST(:org AS uuid) "
                f"AND ext_source = :src AND {column} IS NULL"
            ),
            {"value": value, "id": row_id, "src": ext_source, "org": org},
        )
        written += int(result.rowcount or 0)
    return written


#: Rows one call of :func:`restamp_deal_stage_from_source` repairs at most.
STAGE_RESTAMP_BATCH = 500

class StageRestamp(NamedTuple):
    """One batch of :func:`restamp_deal_stage_from_source`."""

    written: int
    scanned: int
    skipped_bad: int
    last_id: str | None


def _stage_instant(value: Any) -> datetime | None:
    """A Zoho stage time with an explicit offset or ``Z``, else ``None``."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


async def restamp_deal_stage_from_source(
    db: Any, ext_source: str, *, organization_id: str, after_id: str | None = None,
) -> StageRestamp:
    """Set ``status_changed_at`` from the provider's stage time on stored deals.

    The eighth door of the mirror write path (CRM-U14). Only
    ``gateway/crm_sync/`` may name it (the fence test). A deal that was read
    before the mapping took ``Stage_Modified_Time`` holds the import time in
    ``status_changed_at``, and the provider's own time sits in
    ``custom->>'Stage_Modified_Time'``. This reads at most
    :data:`STAGE_RESTAMP_BATCH` rows of *ext_source* after *after_id*, in id
    order, and parses each value in Python. A value with no offset, or one
    that does not parse, is skipped and counted, and never raises. The
    UPDATE per row writes only ``status_changed_at``, and only when it
    differs, so a repeat writes nothing. The caller passes ``last_id`` back
    until ``scanned`` is under the batch size. It leaves ``zoho_dirty`` and
    ``updated_at`` alone, because a repair is not a native edit.
    """
    if not ext_source:
        raise ValueError("stage restamp: 'ext_source' is required")
    if not organization_id:
        raise ValueError("stage restamp: 'organization_id' is required")
    org = str(organization_id)
    rows = (await db.execute(
        text(
            "SELECT id, status_changed_at, "
            "custom->>'Stage_Modified_Time' AS stage_time "
            "FROM crm_deals WHERE organization_id = CAST(:org AS uuid) "
            "AND ext_source = :src "
            # A deal with a native edit still to push is not the provider's.
            "AND zoho_dirty IS NOT TRUE "
            "AND custom->>'Stage_Modified_Time' IS NOT NULL "
            "AND (CAST(:after AS uuid) IS NULL OR id > CAST(:after AS uuid)) "
            f"ORDER BY id LIMIT {STAGE_RESTAMP_BATCH}"
        ),
        {"src": ext_source, "org": org, "after": after_id},
    )).fetchall()
    written = skipped = 0
    for row in rows:
        parsed = _stage_instant(row.stage_time)
        if parsed is None:
            skipped += 1
            continue
        # A run in a steady state finds the clock already right. Skip the
        # round trip, so a sync every 10 minutes writes nothing.
        if row.status_changed_at == parsed:
            continue
        result = await db.execute(
            text(
                "UPDATE crm_deals SET status_changed_at = :t "
                "WHERE id = CAST(:id AS uuid) "
                "AND organization_id = CAST(:org AS uuid) "
                "AND ext_source = :src AND zoho_dirty IS NOT TRUE "
                "AND status_changed_at IS DISTINCT FROM :t"
            ),
            {"t": parsed, "id": str(row.id), "org": org, "src": ext_source},
        )
        written += int(result.rowcount or 0)
    return StageRestamp(
        written, len(rows), skipped, str(rows[-1].id) if rows else after_id,
    )


# ── The start over (WS-53 CRM-X0, crm_platform.md §19.11 item 6) ────────────

#: The records, as the setup hub and the start-over dialog count them:
#: ``(key, table)``. The keys are the API's slugs, and ``module_records`` is the
#: generic record store of CRM-Q6a.
RECORD_COUNT_TABLES: tuple[tuple[str, str], ...] = (
    ("leads", "crm_leads"),
    ("contacts", "crm_contacts"),
    ("organizations", "crm_companies"),
    ("deals", "crm_deals"),
    ("activities", "crm_activities"),
    ("module_records", "crm_module_records"),
)

#: Every table that the start over empties, child first. A record names a
#: stage with ``ON DELETE RESTRICT``, so the records go before the stages.
#: ``tests/unit/test_crm_reset_r8.py`` holds its own copy of this list.
#:
#: ⚠️ CRM-Q18-1b: ``crm_mapping_plans`` goes BEFORE ``crm_field_rules``. A
#: plan approve locks the plan rows first and the rule rows second
#: (``mapping_plans.lock_plan``, then ``lock_rules``). A start over that
#: deletes the rules first waits on the approve in a cycle (40P01).
RESET_TABLES: tuple[str, ...] = (
    # CRM-Q26: the labels of the notes below. The cascade from
    # ``crm_activities`` takes them too, and naming them keeps the list whole.
    "crm_note_labels",
    # CRM-Q27: the vectors of the notes below, on the same terms.
    "crm_note_vectors",
    "crm_activities", "crm_deal_contacts", "crm_deals", "crm_leads",
    "crm_contacts", "crm_companies", "crm_module_records",
    "crm_status_changes", "crm_field_defs", "crm_pipeline_stages",
    # CRM-M4a: the lead statuses of each lead pipeline. The cascade from the
    # two tables below takes them too, and naming them keeps the list whole.
    "crm_lead_pipeline_stages",
    "crm_pipelines", "crm_deal_statuses", "crm_lead_statuses",
    "crm_lost_reasons",
    # The sync state of the old account. A cursor with ``initial_done_at``
    # would make the next connection skip its first import.
    "crm_sync_cursors", "crm_source_profiles",
    # The push queue of the old two-way sync names records that are gone.
    "crm_zoho_tombstones",
    # CRM-Q18-1: the versions of the plan name the field rules below. They go
    # first, in the lock order of the plan approve (CRM-Q18-1b).
    "crm_mapping_plans",
    # CRM-Q7a: a field rule names a field of the old account. It must not
    # apply to the next one.
    "crm_field_rules",
    # CRM-C4a: the studio sections. ``crm_field_defs`` above holds the
    # ``source = 'metorite'`` fields too, so the start over takes both.
    "crm_field_sections",
    # CRM-C6a: the lead-conversion mapping names the fields above.
    "crm_convert_mappings",
    # CRM-Q17a-1: the fill rank counts the records and fields above.
    "crm_field_fill",
    # CRM-Q28: the weekly digests count the records of the old account.
    "crm_digests",
    # CRX 2b (task 6056): the value groups hold the values of the records above.
    "crm_value_group_members", "crm_value_groups",
    # CRX 6a (task 2735): an import names the records above, and it holds the
    # rows of a file of the old account.
    "crm_import_rows", "crm_import_runs",
    # CRX 6d (task 6114): the Recycle bin holds deleted records of the old account.
    # ⚠️ Task 7428: before the tags and the quotes, as the cleanup and the erase of the
    # bin lock them. In the other order, the two can stop each other (40P01).
    "crm_deleted_records",
    # BRAIN-12b (task 7256): the ids of its old merges. ⚠️ After the bin, as the cleanup
    # locks them. In the other order, a cleanup leaves new pairs behind.
    "crm_merged_ids",
    # CRX 6e (task 6132): the tags name the records above.
    "crm_record_tags", "crm_tags",
    # CRX 10g-1 (task 7089): a quote belongs to one of the deals above.
    "crm_quote_lines", "crm_quotes",
    # CRX 10b (task 6195): the owner rules name the lead pipelines above.
    "crm_lead_assign_rules",
    # CRX 9c (task 6151): a target names the pipelines and the owners of the old
    # setup. A start over starts a new plan too.
    "crm_targets",
)

#: What the start over keeps: the access rule and the mode row, the saved
#: views, the run history, and the cursor of the mail hook (not a record).
#: CRM-Q33: the business rules too. A rule describes the business ("all
#: amounts net of GST"), never the old Zoho account.
#: CRM-M1: the Change history too. It is the record of what changed, and a
#: start over does not erase it. The Undo of a row whose thing went refuses.
#: CRM-FORMS S2 (task 4936): the web forms and their submissions too. A form is
#: the capture of the business, not of the old account. Its live door stays,
#: so a start over never breaks a snippet on a site. A pipeline or stage that
#: went reads as gone (FX-9), and a submission keeps its answers.
#: CRM-FORMS S4 (task 1439): the consent records too. A consent is the record
#: of what a person agreed to. Only an org purge, and later UX-7 (task 5017),
#: removes one.
RESET_KEEPS: tuple[str, ...] = (
    "crm_settings", "crm_views", "crm_sync_runs", "crm_auto_lead_cursors",
    "crm_business_rules", "crm_change_log", "crm_forms", "crm_form_submissions",
    "crm_consents",
    # CRM-FORMS S13b (task 5349): the thank-you mail queue names the forms and
    # the submissions above, so it stays with them.
    "crm_form_mails",
    # CRM-FORMS WF-4 LP-3 (task 5900): the pictures of the pages of those forms.
    "crm_form_pictures",
    # CRM-FORMS WF-3c (task 6092): the old versions of those forms.
    "crm_form_versions",
    # OI-6b-3 (task 7495): the numbers of the quotes. ⚠️ The highest one is the counter, and
    # a customer holds the old pages. So no number of a quote ever comes twice.
    "crm_quote_numbers",
    # CRX 10j-4 (task 7564): a template is a set-up of the business. It names products, and
    # the start over deletes no product.
    "crm_quote_templates",
)


#: MIR-1b (``crm_connectors.md`` §4.8): the counts of the CRM leave out each
#: row of the Salesforce mirror. The setup hub, the start-over dialog and the
#: switch show the CRM's own records, and an admin of the CRM may hold no
#: grant of the Salesforce connection (§4.7). The literal matches
#: ``crm_sync.salesforce_mirror.EXT_SOURCE``. Fence:
#: ``tests/unit/test_salesforce_mirror_r8.py``.
_COUNT_KEEP: dict[str, str] = {
    "crm_module_records": "ext_source IS DISTINCT FROM 'salesforce'",
}

#: The key of the start-over answer that names the Salesforce rows it
#: deleted. Present only when the org held some.
SALESFORCE_REMOVED_KEY = "salesforce_records"

#: The rows that the start over keeps in a table it empties. The 24-hour
#: spend of the Salesforce mirror stays, so a start over gives no API call
#: back to the Salesforce org (``crm_connectors.md`` §4.8).
RESET_KEEP_ROWS: dict[str, str] = {
    "crm_sync_cursors": "module <> 'salesforce:budget'",
}

_SALESFORCE_COUNT_SQL = (
    "SELECT count(*) FROM crm_module_records "
    "WHERE organization_id = CAST(:o AS uuid) AND ext_source = 'salesforce'"
)


#: CRX 10g-1 (task 7089): the quotes ``q`` whose deal is in the CRM now. A quote of a
#: deal in the Recycle bin is 404 on each route, so no count and no copy shows it. The
#: deal itself is in neither while it is in the bin.
QUOTE_HAS_DEAL = ("EXISTS (SELECT 1 FROM crm_deals d WHERE d.organization_id = "
                  "q.organization_id AND d.id = q.deal_id)")

_QUOTES_COUNT_SQL = ("SELECT count(*) FROM crm_quotes q WHERE q.organization_id = "
                     f"CAST(:o AS uuid) AND {QUOTE_HAS_DEAL}")


async def count_quotes(db: Any, organization_id: str) -> int:
    """The quotes that the start over deletes and that "Download a copy" holds. It reads
    no flag: an org that went off ``CRM_QUOTES_ORGS`` still has its quotes."""
    return int((await db.execute(
        text(_QUOTES_COUNT_SQL), {"o": str(organization_id)})).scalar() or 0)


async def count_records(db: Any, organization_id: str) -> dict[str, int]:
    """The records of the org, by key of :data:`RECORD_COUNT_TABLES`. A row of
    the Salesforce mirror is not a record of the CRM (:data:`_COUNT_KEEP`).
    ``quotes`` is there only when the org has one (CRX 10g-1)."""
    counts: dict[str, int] = {}
    for key, table in RECORD_COUNT_TABLES:
        keep = _COUNT_KEEP.get(table)
        counts[key] = int((await db.execute(
            text(f"SELECT count(*) FROM {table} WHERE organization_id = CAST(:o AS uuid)"
                 + (f" AND {keep}" if keep else "")),
            {"o": str(organization_id)},
        )).scalar() or 0)
    quotes = await count_quotes(db, organization_id)
    if quotes:
        counts["quotes"] = quotes
    return counts


async def count_salesforce_records(db: Any, organization_id: str) -> int:
    """The rows of the Salesforce copy of the org. They are not in
    :func:`count_records`. The start-over dialog shows them on their own line,
    because the start over deletes them (``crm_connectors.md`` §4.8)."""
    return int((await db.execute(
        text(_SALESFORCE_COUNT_SQL), {"o": str(organization_id)})).scalar() or 0)


async def reset_crm_from_admin(db: Any, organization_id: str) -> dict[str, int]:
    """Delete every CRM record of the org. Returns the counts before the delete.

    ⚠️ **A fenced door, like the mirror writes.** It bypasses the Mirror write
    guard, because a start over in Mirror mode must remove mirrored rows.
    Only ``routes/crm/settings.py`` may call it, after the admin check, the
    typed confirm and the stop of the sync.
    ``tests/unit/test_crm_upsert_from_source_fence.py`` refuses any other
    caller, in the whole gateway package.

    The caller owns the transaction (one ``tenant_session``) and holds the
    ``crm_settings`` row ``FOR UPDATE``. Each statement also names the
    organization, so a session with row level security off still deletes one
    organization. It keeps :data:`RESET_KEEPS`, and the rows of
    :data:`RESET_KEEP_ROWS`.

    MIR-1b: it deletes the Salesforce copy too. The counts name those rows
    under :data:`SALESFORCE_REMOVED_KEY`, apart from ``module_records``, so
    the answer names each row it destroyed.
    """
    org = str(organization_id)
    counts = await count_records(db, org)
    salesforce = await count_salesforce_records(db, org)
    if salesforce:
        counts[SALESFORCE_REMOVED_KEY] = salesforce
    for table in RESET_TABLES:
        keep = RESET_KEEP_ROWS.get(table)
        await db.execute(
            text(f"DELETE FROM {table} WHERE organization_id = CAST(:o AS uuid)"
                 + (f" AND {keep}" if keep else "")),
            {"o": org},
        )
    return counts


async def load_by_zoho_id(db: Any, table: str, zoho_id: str) -> Any | None:
    """The native row a Zoho record already maps to, if there is one."""
    return (await db.execute(
        text(f"SELECT * FROM {table} WHERE zoho_id = :zoho_id"),
        {"zoho_id": zoho_id},
    )).fetchone()


async def record_zoho_tombstone(
    db: Any, entity: Entity, record: Any, *, deleted_by: str,
) -> bool:
    """Remember a zoho-linked record we are about to delete (§7.1).

    Called from inside the delete transaction, **before** the ``DELETE``, and
    returns whether a tombstone was written. A tombstone cannot be a column on
    a row that no longer exists, and it cannot be written afterwards either:
    the ``zoho_id`` it needs disappears with the row.

    Returns ``False`` — writing nothing — for a record Zoho has never seen.
    There is nothing upstream to delete, and a tombstone with no ``zoho_id``
    would be a permanent un-pushable row in the backlog.
    """
    zoho_id = (getattr(record, "zoho_id", None) or "").strip()
    if not zoho_id or not entity.zoho_module:
        return False
    await insert_row(db, "crm_zoho_tombstones", {
        "module": entity.zoho_module,
        "zoho_id": zoho_id,
        "entity_type": entity.zoho_entity_type,
        "deleted_by": deleted_by,
    })
    return True


async def load_default_status(db: Any, table: str) -> Any:
    """The status a new record lands in: the flagged default, else the first lane.

    Falling back to the lowest ``position`` rather than failing is deliberate —
    an owner who deletes the row that happened to carry ``is_default`` must not
    discover it by being unable to create a deal.
    """
    for clause in ("WHERE is_default ", ""):
        row = (await db.execute(
            text(f"SELECT * FROM {table} {clause}ORDER BY position, name LIMIT 1"),
            {},
        )).fetchone()
        if row is not None:
            return row
    raise HTTPException(
        status_code=422,
        detail=f"No statuses are configured in {table}; create one first.",
    )


async def hold_deal_place(db: Any, pipeline_id: Any, status_id: Any) -> bool:
    """Hold the place of one deal stage in one pipeline until the transaction
    ends (CRM-M3c). Each write that puts a deal in a stage calls it BEFORE it
    reads whether the pipeline lists the stage. A deal with no pipeline holds
    the place of the DEFAULT pipeline, because that board shows it.

    It returns False when that pipeline does not list the stage. The caller
    then decides: a pipeline that lists no stage takes any of them. The removal of a stage locks the
    stage row ``FOR UPDATE`` first. So the removal waits for this transaction
    and counts its deal, or this call waits and reads no membership.

    ``FOR KEY SHARE``: an edit of the order or of the win chance never waits.
    ⚠️ One lock order: the stage, the pipeline, then the membership. The INSERT
    of a deal takes the key locks of the first two in that order, and each
    Undo of a pipeline takes them in that order too, so none waits in a cycle
    (40P01). Off ``CRM_STAGE_EDIT_ORGS`` it reads nothing."""
    if not status_id or not stage_edit_allowed(current_tenant()):
        return True
    pipeline = pipeline_id or await default_pipeline_id(db)
    if not pipeline:
        return True
    place = {"p": str(pipeline), "s": str(status_id)}
    row = None
    for statement in (
        "SELECT 1 FROM crm_deal_statuses WHERE id = CAST(:s AS uuid) FOR KEY SHARE",
        "SELECT 1 FROM crm_pipelines WHERE id = CAST(:p AS uuid) FOR KEY SHARE",
        "SELECT 1 FROM crm_pipeline_stages WHERE pipeline_id = CAST(:p AS uuid) "
        "AND status_id = CAST(:s AS uuid) FOR KEY SHARE",
    ):
        row = (await db.execute(text(statement), place)).first()
    return row is not None


async def load_pipeline_start_status(db: Any, table: str, pipeline_id: Any) -> Any:
    """The stage a new deal in *pipeline_id* starts in (CRM-M3), or the status
    of a new lead in a lead pipeline (CRM-M4b).

    The first not-closed stage (type ``open`` or ``ongoing``) that the pipeline
    lists, else its first listed stage.
    A pipeline that lists none falls back to :func:`load_default_status`.

    CRM-M3c: the place of a deal stage is held (:func:`hold_deal_place`). A
    removal that took the stage out since the read starts the read again.
    """
    while pipeline_id:
        row = (await db.execute(
            text(
                f"SELECT s.* FROM {table} s "
                f"JOIN {_STAGE_TABLES.get(table, 'crm_pipeline_stages')} ps "
                "ON ps.status_id = s.id "
                "WHERE ps.pipeline_id = CAST(:p AS uuid) "
                "ORDER BY (s.type IN ('open', 'ongoing')) DESC, ps.position, s.name LIMIT 1"
            ),
            {"p": str(pipeline_id)},
        )).fetchone()
        if row is None:
            break
        if table != "crm_deal_statuses" or await hold_deal_place(db, pipeline_id, row.id):
            return row
    return await load_default_status(db, table)


def has_column(entity: Entity, name: str) -> bool:
    """Does this entity's table carry ``name``?

    Answered from the output model, which mirrors the columns 1:1 — so
    "deals have a stage-age clock and leads do not" is read from the schema's
    own projection rather than from a second hand-kept list.
    """
    return name in entity.model.model_fields


async def count_where(db: Any, table: str, column: str, value: str) -> int:
    total = (await db.execute(
        text(f"SELECT count(*) FROM {table} WHERE {column} = CAST(:value AS uuid)"),
        {"value": value},
    )).scalar()
    return int(total or 0)


async def bump_last_activity(db: Any, table: str, record_id: str) -> None:
    """Denormalized recency, maintained by every write to a record's timeline.

    trycompai's discipline, and the reason "sort by last touched" is an index
    scan rather than a correlated subquery over the activity spine.
    """
    await db.execute(
        text(
            f"UPDATE {table} SET last_activity_at = now() "
            f"WHERE id = CAST(:id AS uuid)"
        ),
        {"id": record_id},
    )


async def record_activity(
    db: Any,
    *,
    activity_type: str,
    created_by: str,
    target_column: str,
    target_id: str,
    subject: str | None = None,
    body: str | None = None,
    occurred_at_now: bool = True,
    extra: dict[str, Any] | None = None,
) -> Any:
    """Write one timeline row and bump its target's ``last_activity_at``.

    ``target_column`` is an entity's ``activity_column`` — one of four literals
    from the registry — so the CHECK constraint requiring at least one target
    can never be reached with all four NULL through this path.
    """
    values: dict[str, Any] = {
        "type": activity_type,
        "subject": subject,
        "body": body,
        "created_by": created_by,
        target_column: target_id,
        **(extra or {}),
    }
    if occurred_at_now:
        values.setdefault("occurred_at", _now())
    row = await insert_row(db, "crm_activities", values)
    # The docstring's promise, kept HERE so the next caller (the WS-26b
    # importer, WS-26d's agent tools) cannot ship a record that sorts as
    # never-touched by trusting it.
    await bump_last_activity(db, TABLE_BY_ACTIVITY_TARGET[target_column], target_id)
    return row


def _now() -> datetime:
    from datetime import UTC

    return datetime.now(UTC)


def now() -> datetime:
    """The one clock this package reads, so tests can freeze it in one place."""
    return _now()


async def link_deal_contact(
    db: Any,
    deal_id: str,
    contact_id: str,
    *,
    role: str | None = None,
    is_primary: bool | None = None,
) -> Any:
    """Attach a contact to a deal, keeping "one primary per deal" true.

    §3.5 says the rule is enforced *in code* — the migration deliberately has
    no partial unique index, because the WS-26b importer sets primaries in a
    pass that would fight one. "In code" was WS-26a's convention and nothing
    else: the only writer was the convert path, and it wrote ``is_primary``
    straight into an INSERT. This function is the enforcement WS-26c owes
    (dw 2), and it is on the **shared** seam rather than on the route, so the
    convert path and the deal-contacts endpoints cannot disagree about it.

    Promoting a contact demotes the incumbent in the same transaction, before
    the promotion — the intermediate state is "no primary", never "two".

    ⚠️ **Both optional fields are tri-state: ``None`` means "leave it alone".**
    ``role`` was written that way from the start and ``is_primary`` was not,
    so ``PATCH``-ing a contact's role demoted the deal's primary as a side
    effect — the caller said nothing about the flag and a default of ``False``
    said "no". A field the caller did not mention must not be a decision.
    """
    if is_primary:
        await db.execute(
            text(
                "UPDATE crm_deal_contacts SET is_primary = false "
                "WHERE deal_id = CAST(:deal_id AS uuid)"
            ),
            {"deal_id": deal_id},
        )
    existing = (await db.execute(
        text(
            "SELECT * FROM crm_deal_contacts "
            "WHERE deal_id = CAST(:deal_id AS uuid) "
            "AND contact_id = CAST(:contact_id AS uuid)"
        ),
        {"deal_id": deal_id, "contact_id": contact_id},
    )).fetchone()
    if existing is None:
        values: dict[str, Any] = {
            "deal_id": deal_id,
            "contact_id": contact_id,
            "role": role,
        }
        # Unstated on a NEW row means the column's own default (false) —
        # omitted rather than sent as null, which the NOT NULL guard refuses.
        if is_primary is not None:
            values["is_primary"] = is_primary
        return await insert_row(db, "crm_deal_contacts", values)
    # The PK is (deal_id, contact_id), so re-adding a linked contact is an
    # update of its role/primary flag rather than a 409: "make Priya the
    # primary" is the same request whether or not she is already on the deal.
    return (await db.execute(
        text(
            "UPDATE crm_deal_contacts SET role = :role, is_primary = :is_primary "
            "WHERE deal_id = CAST(:deal_id AS uuid) "
            "AND contact_id = CAST(:contact_id AS uuid) RETURNING *"
        ),
        {
            "deal_id": deal_id, "contact_id": contact_id,
            "role": role if role is not None else getattr(existing, "role", None),
            "is_primary": (
                is_primary if is_primary is not None
                else bool(getattr(existing, "is_primary", False))
            ),
        },
    )).fetchone()


def clean_payload(payload: BaseModel) -> dict[str, Any]:
    """A PATCH body → only the fields the caller actually sent.

    ``exclude_unset`` and not ``exclude_none``: sending ``null`` is how a client
    clears a field, and collapsing the two would make "unset" and "clear" the
    same request.
    """
    return payload.model_dump(exclude_unset=True)


def validate_source(values: dict[str, Any]) -> None:
    source = values.get("source")
    if source is not None and source not in SOURCES:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown source '{source}'. One of: {list(SOURCES)}.",
        )
