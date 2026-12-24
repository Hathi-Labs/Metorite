"""The CRM mirror sync engine (WS-53 CRM-Z4 and CRM-Z5).

Spec: ``project-docs/specs/crm_platform.md`` §3.5, §4.3, §5.1, §5.2 and §5.4.

One run reads one organization's records from its provider and writes them to
the five mirror tables. **It reads only.** No call in this package writes to
the provider. The engine is generic: it calls the :class:`CrmSource` protocol
and the mapping of the provider (``crm_sources/registry.py``). It names Zoho
only in the constants below, and builds the adapter through the registry.

**One run.**

* ``import`` (the first run, and every run until each entity has had one full
  read): field definitions, then the records in dependency order (companies,
  contacts, leads, deals, then the notes, calls and meetings).
* ``incremental``: the records changed since the cursor of each entity, then
  the deleted list of each entity.
* ``reconcile``: an incremental run that also compares ids. A module that
  hides ``Modified_Time`` is read by offset, so its read is a full id list.
  Local rows whose id is missing from that list are deleted. It runs at most
  once in 24 hours for each such entity. It also runs when the last good run
  is older than 50 days, because the provider keeps a delete for 60 days only.
  A generic module has no reconcile. Its weekly full read is its walk, with
  the same delete rule (task 3870, :class:`_SeenWalk`).

**Where a run touches the database.** One ``tenant_session(org)`` for each
step and each page, never one long transaction, and never a session open
across a provider call (§4.3). The cursor of an entity moves in the SAME
transaction as the page it covers, so a stopped run resumes with no gap and
no repeat. The key ``(organization_id, ext_source, ext_id)`` also makes a
replay safe. A SAVEPOINT wraps each record, so one bad record does not lose
the page. A bad record is counted. Its id and the class of its error are
logged. Its content is not.

**The lock.** ``crm_sync_runs`` holds one ``running`` row for each
organization (a partial unique index, migration 246). It works across gateway
workers. A run with a heartbeat older than 15 minutes is taken over.

**The credential.** Each provider call first asks
``connection.fresh_zoho_credential(org)`` for the shared token, which refreshes
under a row lock and marks ``needs_reconnect`` itself. A dead token stops the
run with the code ``needs_reconnect``. The engine never retries a dead token.

**The budget.** A run spends at most the credits left of 10 % of the daily
credits of the edition, counted over 24 hours (CRM-Q1). The edition comes from
the source profile (:func:`daily_budget`). With no profile, or an edition that
the provider does not name, the budget is the 500-credit floor of CRM-Z5
(:data:`DAILY_CREDIT_BUDGET`). A run stops with the code ``budget`` before a
call that would pass it. It also stops when the provider reports fewer than
:data:`CREDITS_FLOOR` credits left.

**Discovery** (CRM-Q1, :func:`_discover`). At the first import, and once in 24
hours after that, the run reads the shape of the customer's account. That is
the org, the modules, the layouts, the fields and the deal pipelines. It reads
metadata only and never a record. The result is the versioned source profile
(``profiles.py``). The same step writes the deal pipelines and their stages
through the mirror bypass (CRM-Q2) and the org domain into ``provider_meta``.

**Writes.** Every record write goes through ``core.upsert_from_source`` and
every delete through ``core.delete_from_source``. The stages of a pipeline go
through ``core.set_pipeline_stages_from_source``. Those three are the ONLY
bypass of the write guard, and ``tests/unit/test_crm_upsert_from_source_fence.py``
keeps them out of routes, agents and skills.
"""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import hashlib
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, TypeVar

import httpx
from acb_common import get_logger
from acb_common.db import tenant_session
from fastapi import HTTPException
from sqlalchemy import text

from gateway.connections import store
from gateway.crm_sources.base import (
    IDS_PER_CALL,
    BudgetExhausted,
    CrmSource,
    NeedsReconnect,
    RateLimited,
    SourceCredential,
    SourceCursor,
    SourceError,
    SourceModuleUnavailable,
    SourceRecord,
    SourceScopeError,
    UntrustedHost,
    is_plain_id,
)
from gateway.crm_sources.registry import mapping_for, source_class
from gateway.crm_sync import field_rules, fill, holds, profiles, runs
from gateway.crm_sync import recover as recovery
from gateway.crm_sync.runs import CursorRow, RunLost, SyncRunning
from gateway.routes.crm import access as crm_access
from gateway.routes.crm import flags
from gateway.routes.crm.core import (
    DEAL_PIPELINE_SQL,
    DEALS,
    LEADS,
    STAGE_RESTAMP_BATCH,
    compute_lead_name,
    delete_from_source,
    delete_module_records_from_source,
    mark_module_records_seen_from_source,
    merge_status_from_source,
    restamp_deal_stage_from_source,
    savepoint,
    set_deal_contacts_from_source,
    set_pipeline_stages_from_source,
    upsert_from_source,
    upsert_module_records_from_source,
)
from gateway.routes.crm.import_zoho import guess_status_type

_log = get_logger("crm.sync")

T = TypeVar("T")

PROVIDER = "zoho"
OWNING_APP = "crm"
#: The ``ext_source`` of every row this provider writes.
EXT_SOURCE = "zoho"

#: Dependency order: a parent is read before its children.
ENTITY_ORDER: tuple[str, ...] = (
    "company", "contact", "lead", "deal", "note", "call", "meeting", "task",
)

#: An entity the run may skip when the connection lacks its scope (CRM-Q5). A
#: connection made before the scope existed must reconnect to grant it. Until
#: then the run reports the module as unavailable and goes on. A missing scope
#: is not a dead token, so it never marks the connection ``needs_reconnect``.
#: Each generic module (``module:<ApiName>``, CRM-Q6a) follows the same rule
#: (:func:`_is_optional`).
#:
#: CRM-Q15 adds one case for EVERY module, core ones too. When the account
#: refuses the whole module (``SourceModuleUnavailable``: the customer turned
#: it off, or the user who connected cannot see it), the run skips it with the
#: reason ``hidden`` and goes on. A reconnect does not cure that, so a core
#: module that fails this way must not stop the other modules for ever.
OPTIONAL_ENTITIES: frozenset[str] = frozenset({"task"})
#: An unavailable module is asked again after this long.
UNAVAILABLE_RETRY = timedelta(hours=1)

#: The entities whose rows link to a core entity (CRM-Q15). A child that landed
#: while its parent module was off has no link. When the parent comes back, each
#: child is read in full once, through the re-read list of the field rules, so
#: the link fills in. That read stamps nothing and deletes nothing. A lead is
#: never a child here, because ``_relink_leads`` fills its links at the end of
#: every run. A lead IS a parent of activities.
DEPENDENTS: dict[str, tuple[str, ...]] = {
    "company": ("contact", "deal", "note", "call", "meeting", "task"),
    "contact": ("deal", "note", "call", "meeting", "task"),
    "lead": ("note", "call", "meeting", "task"),
    "deal": ("note", "call", "meeting", "task"),
}

#: The entities that have field definitions.
FIELD_DEF_ENTITIES: tuple[str, ...] = ("company", "contact", "lead", "deal")

#: The API name of each entity in counts, estimate and ``GET /crm/sync/status``.
SLUGS: dict[str, str] = {
    "company": "organizations",
    "contact": "contacts",
    "lead": "leads",
    "deal": "deals",
    "note": "activities",
    "call": "activities",
    "meeting": "activities",
    "task": "activities",
}
SLUG_ORDER: tuple[str, ...] = ("organizations", "contacts", "leads", "deals", "activities")

#: The ``type`` of a ``crm_activities`` row for an activity entity.
ACTIVITY_TYPES = {"note": "note", "call": "call", "meeting": "meeting", "task": "task"}

#: The steps that report under a key of their own in ``crm_sync_runs.counts``
#: (CRM-Q5), so the health panel can show each one. ``unlinked`` is the number
#: of Zoho ids that still have no local row. ``skipped`` is the number of
#: records or deals the step left alone. ``unavailable`` is 1 when the module
#: could not be read (a missing scope).
STEP_KEYS: tuple[str, ...] = ("converted_leads", "tasks", "deal_contacts")
STEP_COUNTS: tuple[str, ...] = (
    "seen", "upserted", "deleted", "unlinked", "skipped", "unavailable",
)

#: The cursor row that queues the deals whose contact roles are still unread.
ROLES_MODULE = f"{PROVIDER}:deal_roles"
#: A role read costs one credit for each deal. The step stops while this many
#: credits remain, so it never starves the record passes of the next run.
ROLES_RESERVE = 20
ROLES_PENDING_CAP = 20_000
#: A deal whose roles fail to read this many times is dropped from the queue.
ROLES_MAX_ATTEMPTS = 3

#: The generic record store (CRM-Q6a). Each module reads after the known
#: entities and the CRM-Q5 steps, and the step stops while this many credits
#: remain, as the roles step does. The next run goes on from the cursor.
MODULES_RESERVE = 20
#: The count keys of a generic module, under ``module:<ApiName>``.
MODULE_COUNTS: tuple[str, ...] = (
    "seen", "upserted", "deleted", "failed", "skipped", "unavailable",
)
#: The cursor row that keeps the provider count of each generic module, for
#: the estimate. A count is read again after :data:`DISCOVERY_EVERY`.
MODULE_COUNTS_ROW = f"{PROVIDER}:module_counts"
MODULE_TABLE = "crm_module_records"

#: The cursor row of CRM-Q23b. Its row says that the one full read of the
#: activity entities was queued (``queued_at``), and when an overflow of each
#: entity last queued a full read (``overflow_at``).
ACTIVITY_BACKFILL_ROW = f"{PROVIDER}:activity_backfill"

#: The cursor row of CRM-Q24. For each activity entity, its state keeps the
#: ``activity_drops`` of the last FULL read of that entity, by parent module,
#: under ``drops``, and the end of that read under ``at``. Each run counts
#: only what it drops, so an incremental run after the import counts about
#: 0. This row keeps the numbers that Sync health shows.
ACTIVITY_DROPS_ROW = f"{PROVIDER}:activity_drops"

#: CRM-Q24: the cursor-state key of a short read. A full read of a core
#: entity or a module writes Zoho's count minus the mirrored rows here, when
#: that is above 0. The activity entities get none (``ACTIVITY_DROPS_ROW``
#: explains their gap).
SHORT_BY_KEY = "short_by"
#: CRM-Q24: the cursor-state keys of a full read that runs over several
#: runs. ``full_read`` marks the read, and ``read_drops`` keeps the drops of
#: an activity entity that the read counted so far, by parent module.
FULL_READ_KEY = "full_read"
READ_DROPS_KEY = "read_drops"
#: Task #1096: the full read that the label check of ``_mirror_statuses`` asks
#: for. In the state of :data:`FIELD_RULES_ROW` the key lists the entities that
#: wait for the read. In the cursor of an entity it marks the read while it
#: runs. This read does not share the ``reread`` list. A read of that list can
#: owe contact roles, and a label read owes them only for a deal that changed.
LABEL_REREAD_KEY = "label_reread"
#: Task #1117: the restart of a stopped read, in the cursor of its entity. The
#: label check of ``_mirror_statuses`` writes it in the transaction of the
#: rename, when the read of that entity is ``in_progress``. The pages of that
#: read used the old row names. So a read for a rule or a label read starts
#: again from page 1, also in a later run whose check does not fire. The next
#: page of the entity writes a new state, through :func:`cursor_state` or the
#: state of the last page, so the key goes. A read with no such mark goes on,
#: and the label read follows.
LABEL_RESTART_KEY = "label_restart"
#: CRM-Q24: the ``SourceError.code`` of a tie at one second that is wider
#: than the provider serves by offset (``ZohoTieTooWide``). A test pins the
#: two. The engine counts it as ``failed`` and keeps the cursor. It also sets
#: this key to 1 in the counts of the entity, so Sync health can say that
#: the sync of that entity is paused until those records change.
TIE_TOO_WIDE_CODE = "tie_too_wide"
#: CRM-Z10b round 6: the delete check of a walk (``_drop_stale``) refused, and
#: the walk read fewer records than Zoho holds (``empty_walk``, or
#: ``short_walk``). The READ is not complete, so the switch from Zoho waits.
#: Set to 1 in the counts of the entity, as :data:`TIE_TOO_WIDE_CODE` is.
WALK_SHORT_FLAG = "walk_short"
#: CRM-Z10b round 6: the delete check refused after a complete read
#: (``count_unknown`` or ``large_delete``). It kept rows that Zoho may have
#: deleted, which D133 accepts, so the switch does not wait for it.
DELETE_KEPT_FLAG = "delete_kept"

#: The cursor row of the field rules (CRM-Q7a). Its state holds the rules the
#: sync applied, and the entities that wait for a full read because a rule on
#: a fixed column was rejected or went stale.
FIELD_RULES_ROW = f"{PROVIDER}:field_rules"
#: After its first import, a generic module reads its changed list at most
#: this often, the cadence of the deleted lists. A module with no change
#: still costs one credit for each read, and ten idle modules on every run
#: would double the cost of a run and slow the Leads and Deals.
MODULE_READ_EVERY = timedelta(hours=1)
#: Task 3869: a generic module that a cursor reads (not by offset) is read
#: again in full once in this long, for an org on ``CRM_MODULE_REREAD_ORGS``
#: (:func:`_weekly_reread`). Zoho can change a status or rename a pick-list
#: value and leave ``Modified_Time`` as it was, so only a full read sees it.
MODULE_REREAD_EVERY = timedelta(days=7)
#: Task 3869 (review F1): a weekly read that fails this many times in a row
#: ends (:func:`_module_read_failed`). Its count is in the cursor state under
#: :data:`REREAD_FAILURES_KEY`, and each page that lands writes a state with
#: no count. So an error that comes back at one page costs at most this many
#: tries in each :data:`MODULE_REREAD_EVERY`.
REREAD_MAX_FAILURES = 3
REREAD_FAILURES_KEY = "reread_failures"
#: Task 3869: the marks of the pick-list drift of each generic module, in the
#: state of :data:`FIELD_RULES_ROW`: ``{entity: [mark, ...]}``. A mark is a
#: short hash of one stored value that the current options do not list
#: (:func:`_drift_mark`). It holds no Zoho text. A module joins the label list
#: (:data:`LABEL_REREAD_KEY`) only for a mark that is not here yet, so a value
#: that a full read cannot repair queues no second read.
LABEL_DRIFT_KEY = "label_drift"
#: Task 3870: the cursor-state keys of the delete walk of a generic module
#: (:class:`_SeenWalk`). ``seen_prev`` is the start of the last complete walk
#: whose delete check passed. A row with an older seen stamp was missed by
#: that walk and by the walk that ends now: two strikes. ``seen_start``,
#: ``seen_count`` and ``seen_known`` keep the walk in progress over several
#: runs: its start, which is the stamp of each row that it lists, the records
#: it read, and the Zoho count that it read at its start (None when that count
#: failed). Only a complete walk writes ``seen_prev``, so the first walk can
#: only strike.
#: Task 4254: ``seen_prev_end`` is the END of that walk. The gap between two
#: strikes (:data:`MODULE_WALK_GAP`) runs from it, because the reserve can pace
#: one walk over days.
SEEN_PREV_KEY = "seen_prev"
SEEN_PREV_END_KEY = "seen_prev_end"
SEEN_START_KEY = "seen_start"
SEEN_COUNT_KEY = "seen_count"
SEEN_KNOWN_KEY = "seen_known"
#: Task 6467: the runs in a row that read only the last page of a walk and
#: then had no credit above :data:`MODULES_RESERVE` for the check at Zoho.
#: Each one keeps the walk for the next run, at most
#: :data:`SEEN_MAX_PAUSES` times. The next run then refuses, so a walk never
#: waits for ever. A page that lands writes a state with no count.
SEEN_PAUSES_KEY = "seen_pauses"
SEEN_MAX_PAUSES = 3
#: Task 3870: two walks closer than this are one strike. A read for the label
#: list can follow a weekly read by minutes, and two misses that close are not
#: two looks at the module. The time runs from the END of the last passing walk
#: to the start of the next (task 4254). The core walk runs at most once in
#: this time too.
MODULE_WALK_GAP = timedelta(hours=24)
#: The most missing values that one drift check reads for one module.
LABEL_DRIFT_CAP = 50
#: The LOCAL ``statement_timeout`` of one drift check, in milliseconds.
LABEL_DRIFT_TIMEOUT_MS = 5_000

LEAD_STATUSES = "crm_lead_statuses"
DEAL_STATUSES = "crm_deal_statuses"
#: The status of a record that names none. ``status_id`` is NOT NULL.
UNKNOWN_STATUS = "Unknown"

#: ``created_by`` of an activity whose owner is not a member.
SYNC_ACTOR = "crm:zoho-sync"

#: The time between two runs of one organization.
INTERVAL_SECONDS = 10 * 60

#: The edition of the customer is not known, so assume the Free edition: 5,000
#: credits a day (§5.2 item 6). The sync may spend 10 % of that in 24 hours.
#: Zoho sends ``X-API-CREDITS-REMAINING`` only after half of the day is spent,
#: so that header alone cannot protect a small organization.
ASSUMED_DAILY_CREDITS = 5_000
BUDGET_FRACTION = 0.10
DAILY_CREDIT_BUDGET = int(ASSUMED_DAILY_CREDITS * BUDGET_FRACTION)

#: Stop when the provider reports fewer credits than this.
CREDITS_FLOOR = 1_000

#: CRM-Q10: the credits that discovery may spend while the edition is unknown
#: (no profile, or an edition that the provider did not name), the profile is
#: absent or 24 hours old, and the run uses the default budget. It holds also
#: when that budget is spent (``_discovery_allowance_due``). One
#: discovery costs 2 + 2 x 4 calls plus one for each Deals layout, so 11 with
#: one layout (``test_crm_discovery.py``). 25 covers 15 Deals layouts, or 14
#: retries. Without it, an org whose profile was dropped after it spent the
#: 500-credit floor could not discover, and the mirror froze for up to 24 hours.
DISCOVERY_ALLOWANCE = 25

RECONCILE_EVERY = timedelta(hours=24)
#: The source profile is read again after this long (CRM-Q1).
DISCOVERY_EVERY = timedelta(hours=24)
#: The deleted lists cost 2 credits each, so an idle run reads them hourly.
DELETED_EVERY = timedelta(hours=1)
#: The longest wait that the spend of a run can add between two runs.
MAX_INTERVAL_SECONDS = 6 * 3600
#: A record that fails to write is read again for this many runs.
RETRY_LIMIT = 5
FAILED_CAP = 200
#: A reconcile refuses to delete more than this share of the local rows, once
#: an organization holds more than ``REFUSE_MIN_ROWS`` of them.
REFUSE_FRACTION = 0.2
REFUSE_MIN_ROWS = 10
#: Task 6467: the most calls of the check at Zoho (:func:`_confirmed_gone`)
#: when a walk missed more than :data:`REFUSE_FRACTION` of the rows. A larger
#: set is refused with no call. A smaller share has no cap of its own, as
#: before: the budget and :data:`MODULES_RESERVE` bound it.
WALK_CHECK_MAX_CALLS = 10


def daily_budget(profile: dict[str, Any] | None) -> int:
    """The credits a sync may spend in 24 hours (CRM-Q1).

    It is 10 % of the daily credits of the edition in the source profile. With
    no profile, or an edition that is not known, it is
    :data:`DAILY_CREDIT_BUDGET`, the 500-credit floor of CRM-Z5.
    """
    return profiles.sync_budget(profile) or DAILY_CREDIT_BUDGET


def next_interval(credits_used: int | None, budget: int | None = None) -> int:
    """Seconds between two runs. A run that spent credits spaces the next one,
    so the average spend stays inside the daily budget. ``budget`` is
    :func:`daily_budget`. With none given it is :data:`DAILY_CREDIT_BUDGET`."""
    spent = int(credits_used or 0)
    spaced = -(-spent * 86_400 // max(int(budget or DAILY_CREDIT_BUDGET), 1))
    return min(max(INTERVAL_SECONDS, spaced), MAX_INTERVAL_SECONDS)
#: The provider keeps a delete for 60 days. Past 50 days without a good run,
#: only a full id compare finds the deletes.
GAP_RECONCILE = timedelta(days=50)
#: A deleted list reads from this long before the start of the pass, so a
#: delete near the edge is read twice and never missed. A repeat is harmless.
DELETED_MARGIN = timedelta(minutes=10)

#: A test sets this to put a fake transport under every provider call.
TRANSPORT: httpx.AsyncBaseTransport | None = None

#: The mode, read by each page with a share lock (CRM-X0). ``POST /crm/reset``
#: holds the row ``FOR UPDATE`` while it deletes, so a page never writes a
#: record that the start over does not see.
MODE_SHARE_SQL = (
    "SELECT mode FROM crm_settings "
    "WHERE organization_id = CAST(:org AS uuid) FOR SHARE"
)


class NotConnected(Exception):
    """The organization has no live connection to the provider."""


class ModeChanged(Exception):
    """The organization is no longer in Mirror mode, or the switch went off."""


class Stopped(Exception):
    """The caller asked the run to stop (a shutdown)."""


SourceFactory = Callable[[SourceCredential, int | None], CrmSource]


def _make_source(credential: SourceCredential, budget: int | None) -> CrmSource:
    """The adapter for the provider, built through the registry."""
    from gateway.routes.crm.connection import zoho_oauth_config

    return source_class(PROVIDER)(
        zoho_oauth_config(), credential, transport=TRANSPORT, credit_budget=budget,
    )


#: Replaced by a test. Production uses :func:`_make_source`.
source_factory: SourceFactory = _make_source


async def _fresh_credential(org: str) -> SourceCredential | None:
    from gateway.routes.crm.connection import fresh_zoho_credential

    return await fresh_zoho_credential(org, transport=TRANSPORT)


def _now() -> datetime:
    return datetime.now(UTC)


def changed_module(entity: str) -> str:
    return f"{PROVIDER}:{entity}"


def deleted_module(entity: str) -> str:
    return f"{PROVIDER}:{entity}:deleted"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _parse(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _table(entity: str) -> str:
    return mapping_for(PROVIDER).ENTITY_TABLES[entity]


# ── Cursor state ────────────────────────────────────────────────────────────


def cursor_state(cursor: SourceCursor, **extra: Any) -> dict[str, Any]:
    """A read that stops, as JSON. :func:`cursor_from` reads it back."""
    return {
        "in_progress": True,
        "since": _iso(cursor.since),
        "page": cursor.page,
        "page_token": cursor.page_token,
        "seen_ids": list(cursor.seen_ids),
        **extra,
    }


def cursor_from(state: dict[str, Any]) -> SourceCursor:
    return SourceCursor(
        since=_parse(state.get("since")),
        page=int(state.get("page") or 1),
        page_token=state.get("page_token") or None,
        seen_ids=tuple(str(i) for i in state.get("seen_ids") or ()),
    )


# ── The plan ────────────────────────────────────────────────────────────────


def count_key(entity: str) -> str:
    """The count key of an entity: its slug, ``tasks``, or ``module:<ApiName>``.

    A hold names this key (CRM-Q16), and the card lists it.
    """
    if entity == "task":
        return "tasks"
    if _module(entity):
        return entity
    return SLUGS[entity]


def plan(
    cursors: dict[str, CursorRow],
    now: datetime,
    last_ok: datetime | None,
    held: frozenset[str] = frozenset(),
) -> tuple[str, frozenset[str]]:
    """The kind of the next run, and the entities that need a full id compare.

    A held entity (CRM-Q16) neither keeps the plan at ``import`` nor asks for a
    full compare. Otherwise one held module would stop the deleted lists of
    every other module for as long as it is held.
    """
    for entity in ENTITY_ORDER:
        row = cursors.get(changed_module(entity))
        if entity in OPTIONAL_ENTITIES or count_key(entity) in held:
            # An optional module that never read must not hold the plan at
            # import for ever (CRM-Q5). The incremental run reads it.
            continue
        if row is None or row.initial_done_at is None:
            return runs.KIND_IMPORT, frozenset()
    due: set[str] = set()
    for entity in ENTITY_ORDER:
        row = cursors.get(changed_module(entity))
        if row is None or count_key(entity) in held:
            continue
        state = row.state or {}
        if state.get("unavailable"):
            continue  # a module the account refuses (CRM-Q15) cannot be walked
        gone = cursors.get(deleted_module(entity))
        if state.get("in_progress") and state.get("walk_start"):
            due.add(entity)  # a walk that stopped resumes first
        elif state.get("offset_paged") and (
            row.last_reconciled_at is None or now - row.last_reconciled_at >= RECONCILE_EVERY
        ):
            due.add(entity)
        elif (
            gone is not None and gone.last_pulled_at is not None
            and now - gone.last_pulled_at >= GAP_RECONCILE
            and (
                row.last_reconciled_at is None
                or now - row.last_reconciled_at >= GAP_RECONCILE
            )
        ):
            # Its deleted list is older than the provider keeps (a long hold,
            # CRM-Q16 review). Only a full id compare finds those deletes. One
            # completed compare then answers for the next 50 days, so a list
            # that never moves (a refused deleted list) cannot ask every run.
            due.add(entity)
    if last_ok is not None and now - last_ok >= GAP_RECONCILE:
        due = {e for e in ENTITY_ORDER if count_key(e) not in held}
    if due:
        return runs.KIND_RECONCILE, frozenset(due)
    return runs.KIND_INCREMENTAL, frozenset()


# ── The safe code of a failure ──────────────────────────────────────────────


def error_code(exc: BaseException) -> str:
    """A short code for ``crm_sync_runs.error``. Never free text from the provider."""
    if isinstance(exc, NeedsReconnect):
        return "needs_reconnect"
    if isinstance(exc, BudgetExhausted):
        return "budget"
    if isinstance(exc, RateLimited):
        return "rate_limited"
    if isinstance(exc, UntrustedHost):
        return "untrusted_host"
    if isinstance(exc, SourceError):
        return store.safe_error_code(exc.code) if exc.code else "source_error"
    if isinstance(exc, httpx.HTTPError | TimeoutError):
        return "transport"
    if isinstance(exc, HTTPException):
        return "not_configured"
    if isinstance(exc, ModeChanged):
        return "mode_changed"
    if isinstance(exc, Stopped):
        return "shutdown"
    return "internal"


def _fatal(exc: BaseException) -> bool:
    return isinstance(exc, NeedsReconnect | BudgetExhausted | RateLimited)


def _module(entity: str) -> str | None:
    """The API name of a generic module entity (``module:<ApiName>``), or None."""
    return mapping_for(PROVIDER).module_of(entity)


def _is_optional(entity: str) -> bool:
    """An optional module: Tasks (CRM-Q5), or any generic module (CRM-Q6a)."""
    return entity in OPTIONAL_ENTITIES or _module(entity) is not None


def _skip_module(entity: str, exc: BaseException) -> bool:
    """True when a module's read failure means "not available here".

    Any module, core or optional, is skipped when the account refuses the
    whole module (``SourceModuleUnavailable``, CRM-Q15). An optional module is
    skipped for any other failure too, except the ones below.

    A plain HTTP 401 is a token that went stale mid-run, not a missing module,
    so it fails the run like any other module would. A 401 that names a scope
    arrives as ``SourceScopeError`` and is still skipped.
    """
    if _fatal(exc) or isinstance(exc, UntrustedHost):
        return False
    if isinstance(exc, SourceModuleUnavailable):
        return True
    if not _is_optional(entity):
        return False
    return isinstance(exc, SourceScopeError) or "HTTP 401" not in str(exc)


def _unavailable_reason(exc: BaseException) -> str:
    """``hidden`` when the account refuses the module, else ``scope``."""
    return "hidden" if isinstance(exc, SourceModuleUnavailable) else "scope"


# ── The run ─────────────────────────────────────────────────────────────────


@dataclass
class RunHandle:
    """A run that holds the lock and has not started to read."""

    org: str
    run_id: str
    kind: str
    connection_id: str
    reconcile: frozenset[str]
    cursors: dict[str, CursorRow]
    counts: dict[str, dict[str, int]]
    estimate: dict[str, int] | None
    #: The scopes of the connection. They decide which generic module the
    #: profile mirrors (CRM-Q6a).
    scopes: tuple[str, ...] = ()
    #: CRM-Q16: the hold entries of the org when the run was planned.
    holds: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: CRM-Q16: the count keys that this run reads, and no other. ``None`` is
    #: a normal run. A key here is read also when it is held.
    only: frozenset[str] | None = None
    #: CRM-Z10b: the final sync of the switch from Zoho. It reads each generic
    #: module whatever :data:`MODULE_READ_EVERY` says, and an offset-paged one
    #: in full. The row says so in ``counts[RUN_FINAL_KEY]``.
    final: bool = False
    #: CRM-Z10b round 5: the keys that the admin left out of the switch. The
    #: final sync treats them as held, so it neither reads nor walks them.
    final_skip: frozenset[str] = frozenset()
    #: CRM-Z10b round 5: the final sync's own budget (:func:`final_budget`).
    #: ``execute`` takes it when the caller passes no ``credit_budget``.
    credit_budget: int | None = None


@dataclass(frozen=True)
class RunResult:
    run_id: str
    kind: str
    status: str
    error: str | None
    counts: dict[str, dict[str, int]]
    credits_used: int


def _blank_counts() -> dict[str, dict[str, int]]:
    return {
        slug: {
            "seen": 0, "upserted": 0, "deleted": 0, "unlinked": 0, "failed": 0,
            "refused": 0,
            # CRM-Q17a-1: rows that a re-link changed (``_relink_leads``,
            # ``_relink_deals``). The stale rule of the fill rank reads it.
            "relinked": 0,
            # CRM-Q19: the values that an approved field rule found filled and
            # could not map (``executor``). A count only, never a value. Sync
            # health passes it through ``last_run``.
            "unmapped": 0,
        }
        for slug in SLUG_ORDER
    } | {key: dict.fromkeys(STEP_COUNTS, 0) for key in STEP_KEYS}


def _merge_counts(saved: dict[str, Any]) -> dict[str, dict[str, int]]:
    counts = _blank_counts()
    for slug, values in (saved or {}).items():
        if slug == ACTIVITY_DROPS_KEY and isinstance(values, dict):
            # CRM-Q23a: a resumed import keeps the drops it counted before.
            counts[slug] = {
                str(k): int(v) for k, v in values.items()
                if isinstance(v, int) and not isinstance(v, bool)
            }
            continue
        if _module(slug) and isinstance(values, dict):
            counts[slug] = dict.fromkeys(MODULE_COUNTS, 0)
        if slug in counts and isinstance(values, dict):
            for key in counts[slug]:
                counts[slug][key] = int(values.get(key) or 0)
    return counts


def _enabled(org: str) -> bool:
    """The kill switch, ``CRM_MIRROR`` and the org lists, read in one place."""
    return flags.mirror_sync_enabled() and flags.crm_mirror_allowed(org)


async def acquire(
    org: str, *, only: frozenset[str] | None = None, final: bool = False,
    leave_out: frozenset[str] = frozenset(),
) -> RunHandle:
    """Take the run lock for ``org`` and plan the run.

    ``only`` limits the run to those count keys (CRM-Q16, "sync it on its
    own"). The caller checks the keys first.

    ``final`` is the final sync of the switch from Zoho (CRM-Z10b). It reads
    each generic module with no wait of :data:`MODULE_READ_EVERY`, and it
    writes :data:`RUN_FINAL_KEY`, which phase 2 of the switch needs. It has
    its own budget (:func:`final_budget`, round 5). ``leave_out`` names the
    keys that the admin left out of the switch: the final sync treats them as
    held, so it neither reads nor walks them (round 5).

    Raises :class:`NotConnected` with no live connection and
    :class:`SyncRunning` when a run holds the lock. It makes no provider call.
    """
    now = _now()
    skip = frozenset(leave_out) if final else frozenset()
    budget: int | None = None
    async with tenant_session(org) as db:
        connection = await store.get(db, org, PROVIDER, OWNING_APP)
        if connection is None or connection.status != store.STATUS_CONNECTED:
            raise NotConnected(connection.status if connection else "none")
        if not _enabled(org):
            raise NotConnected("disabled")
        settings = await crm_access.read_settings(db, org)
        if getattr(settings, "mode", None) != "mirror":
            raise NotConnected("mode")
        cursors = await runs.read_cursors(db, org, f"{PROVIDER}:")
        last_ok = await runs.last_success_at(db, org)
        entries = await holds.read(db, org)
        held = holds.held_keys(entries) | skip
        kind, reconcile = plan(cursors, now, last_ok, held)
        if final:
            budget = await final_budget(db, org)
        if final:
            # CRM-Z10b round 4: an offset-paged core entity has no cursor to
            # move, so only its walk reads it. The final sync runs the 24 h
            # walk of each such entity now.
            walks = _final_walks(cursors, held)
            if walks and kind == runs.KIND_INCREMENTAL:
                kind = runs.KIND_RECONCILE
            reconcile = reconcile | walks
        saved_counts: dict[str, Any] = {}
        saved_estimate: dict[str, Any] | None = None
        if kind == runs.KIND_IMPORT:
            saved_counts, saved_estimate = await runs.resumable_import(db, org)
        counts = _merge_counts(saved_counts)
        if only is not None:
            # The row says which keys this run reads (CRM-Z10b). Each page
            # writes ``counts`` again, and the key stays with it.
            counts[RUN_ONLY_KEY] = {key: 1 for key in sorted(only)}
        if final:
            # ``planned_ms``: the time of this plan by the gateway's clock. A
            # read that ENDS in this run stamps a later ``checked_at`` by the
            # same clock, so phase 2 compares two stamps of one clock.
            counts[RUN_FINAL_KEY] = {
                "final": 1, "planned_ms": _ms(now), "budget": int(budget or 0),
            }
        run_id = await runs.start(
            db, org, connection.id, kind, counts=counts, estimate=saved_estimate,
        )
    return RunHandle(
        org=org, run_id=run_id, kind=kind, connection_id=connection.id,
        reconcile=reconcile, cursors=cursors, counts=counts, estimate=saved_estimate,
        scopes=tuple(connection.scopes or ()), holds=entries, only=only, final=final,
        final_skip=skip, credit_budget=budget,
    )


#: The credits that the final syncs of the switch spent in the last 24 hours.
_FINAL_SPENT_SQL = (
    "SELECT COALESCE(sum(credits_used), 0) FROM crm_sync_runs "
    "WHERE organization_id = CAST(:org AS uuid) "
    "AND started_at > now() - interval '24 hours' "
    "AND counts -> 'run_final' IS NOT NULL"
)


async def final_budget(db: Any, org: str) -> int:
    """The final sync's own budget (CRM-Z10b round 5): one day's share of
    the edition (:func:`daily_budget`), less what the final syncs of the last
    24 hours spent. So the switch spends up to one day's share once in 24
    hours, whatever the scheduled runs spent. Without it, an org whose paced
    runs spend the whole daily budget would start each final sync with no
    credit, and it could never switch.

    ⚠️ :data:`CREDITS_FLOOR` still stops the run on what Zoho reports, so a
    final sync never drains the org's Zoho account (``_Ctx.call``).
    """
    profile = await profiles.latest(db, org)
    spent = int((await db.execute(text(_FINAL_SPENT_SQL), {"org": org})).scalar() or 0)
    return max(daily_budget(profile.profile if profile else None) - spent, 0)


def _final_walks(cursors: dict[str, CursorRow], held: frozenset[str]) -> frozenset[str]:
    """The core entities that the final sync of the switch walks now: each one
    that pages by offset, has finished its first import, and is not held or
    unavailable (CRM-Z10b round 4)."""
    walks: set[str] = set()
    for entity in ENTITY_ORDER:
        row = cursors.get(changed_module(entity))
        if row is None or row.initial_done_at is None or count_key(entity) in held:
            continue
        state = row.state or {}
        if state.get("offset_paged") and not state.get("unavailable"):
            walks.add(entity)
    return frozenset(walks)


def _ms(moment: datetime) -> int:
    """Milliseconds since the epoch, for a number in ``counts``."""
    return int(moment.timestamp() * 1000)


class _Ctx:
    """The state of one run."""

    def __init__(
        self,
        handle: RunHandle,
        *,
        should_stop: Callable[[], bool],
        credit_budget: int | None,
    ) -> None:
        self.handle = handle
        self.org = handle.org
        self.kind = handle.kind
        self.cursors = dict(handle.cursors)
        self.reconcile = handle.reconcile
        self.counts = handle.counts
        self.estimate = handle.estimate
        #: CRM-Q16: the hold entries, the keys held now, and the keys of an
        #: "on its own" run.
        self.holds: dict[str, dict[str, Any]] = dict(handle.holds)
        # CRM-Z10b round 5: the keys left out of the switch count as held.
        self.held: frozenset[str] = holds.held_keys(self.holds) | handle.final_skip
        self.only = handle.only
        #: CRM-Z10b: the final sync of the switch reads every generic module.
        self.final = handle.final
        #: CRM-Q16: the provider count by COUNT KEY, from ``_estimate``. The
        #: estimate itself is by slug, and ``activities`` there includes tasks.
        self.key_counts: dict[str, int] | None = None
        self.should_stop = should_stop
        self.mapping = mapping_for(PROVIDER)
        self.started = _now()
        self.credits = 0
        self.credits_left: int | None = None
        self.budget_total: int | None = credit_budget
        self.members: frozenset[str] = frozenset()
        self.owners: dict[str, str] | None = None
        #: The start of a full id walk. A written row is stamped with it.
        self.stamp: datetime | None = None
        #: The newest source profile, and the credits of the last 24 hours that
        #: other runs spent. The budget is the edition's share minus that.
        self.profile: profiles.ProfileRow | None = None
        self.used_24h = 0
        self.budget_is_default = credit_budget is None
        #: Discovery reads at most once in a run, also when it failed (CRM-Q10).
        self.discovery_tried = False
        #: CRM-Q10: the early discovery of the allowance stored the profile but
        #: left its pipelines to the normal slot, after the Stage picklist.
        self.pipelines_deferred = False
        #: The local pipelines of the org, loaded once for the deal writes.
        self.pipelines: _PipelineIndex | None = None
        #: The deals whose contact roles are not read yet, oldest first.
        self.roles_pending: list[str] | None = None
        #: Failed reads for each queued deal, and whether the queue was seeded.
        self.roles_attempts: dict[str, int] = {}
        self.roles_seeded = False
        #: The generic modules (CRM-Q6a): API name -> its profile row, and the
        #: ``provider_meta`` of the connection, for the deep link.
        self.modules: dict[str, dict[str, Any]] = {}
        self.link_meta: dict[str, Any] = {}
        #: The approved field rules (CRM-Q7a), ``{entity: {column: field}}``,
        #: and the entities that a rejected or stale rule makes read in full.
        self.rules: dict[str, dict[str, str]] = {}
        self.rule_rereads: set[str] = set()
        #: The entities on the label list, and those whose check fired in
        #: this run (task #1096, :data:`LABEL_REREAD_KEY`). The cursor keeps
        #: the restart for a later run (:data:`LABEL_RESTART_KEY`).
        self.label_rereads: set[str] = set()
        self.label_fired: set[str] = set()
        #: The approved rules that ``_field_rules`` handled, and the ids that
        #: discovery made stale in this run. ``map_record`` applies the first
        #: list minus the second, and never a rule approved during the run.
        self.handled_rules: list[field_rules.Rule] = []
        self.stale_rule_ids: set[str] = set()
        #: CRM-Q23b: the kept activities of each activity entity, loaded from
        #: its cursor on first use, and the entities whose list overflowed.
        self.recover: dict[str, dict[str, list[str]]] = {}
        self.recover_overflow: dict[str, bool] = {}
        #: The modules of the drops that overflowed, for each entity. The
        #: overflow guard checks them (review of fix round 1, P1).
        self.recover_overflow_modules: dict[str, set[str]] = {}
        #: The reads by id of each kept id that left it on the list, and the
        #: time of the last refused read by ids, for each activity entity.
        self.recover_tries: dict[str, dict[str, int]] = {}
        self.recover_paused: dict[str, str | None] = {}
        #: ``(entity, ext_id)`` -> the drop key, for each activity that THIS run
        #: dropped and kept. A recovery read of one of them takes its drop
        #: back, so ``activity_drops`` counts what the run lost.
        self.run_drops: dict[tuple[str, str], str] = {}

    # ── Provider calls ──────────────────────────────────────────────────────

    def _budget_left(self) -> int | None:
        if self.budget_total is None:
            return None
        return max(self.budget_total - self.credits, 0)

    async def call(
        self, op: Callable[[CrmSource], Awaitable[T]], *, floor: bool = True,
    ) -> T:
        """One provider call, with a fresh shared credential and the budget.

        No database session is open while the call runs.
        """
        if self.should_stop():
            raise Stopped()
        if not _enabled(self.org):
            raise ModeChanged()
        if floor and self.credits_left is not None and self.credits_left <= CREDITS_FLOOR:
            # Checked BEFORE the next call, so the page already paid for is kept.
            raise BudgetExhausted(
                "The provider reports few credits left",
                used=self.credits, budget=self.budget_total or 0,
            )
        left = self._budget_left()
        if left is not None and left <= 0:
            raise BudgetExhausted(
                "The credit budget of this run is spent",
                used=self.credits, budget=self.budget_total or 0,
            )
        credential = await _fresh_credential(self.org)
        if credential is None:
            raise NotConnected("disconnected")
        source = source_factory(credential, left)
        try:
            return await op(source)
        finally:
            self.credits += source.credits_used
            reported = await source.credits_remaining()
            if reported is not None:
                self.credits_left = reported

    # ── Pages ───────────────────────────────────────────────────────────────

    @asynccontextmanager
    async def page(self) -> AsyncIterator[Any]:
        """One ``tenant_session`` for one page. It writes the progress, and the
        heartbeat, in the same transaction as the page.

        On a failure the in-memory counts return to what the last commit holds.

        The page reads the mode ``FOR SHARE`` (CRM-X0). The start over takes the
        same row ``FOR UPDATE``, so it waits until this page commits, and a page
        that starts after it reads the new mode and stops here.
        """
        snapshot = copy.deepcopy(self.counts)
        try:
            async with tenant_session(self.org) as db:
                mode = (await db.execute(
                    text(MODE_SHARE_SQL), {"org": self.org},
                )).scalar()
                if mode != "mirror":
                    raise ModeChanged()
                yield db
                await runs.progress(
                    db, self.org, self.handle.run_id, self.counts, self.estimate,
                    self.credits,
                )
        except BaseException:
            self.counts = snapshot
            raise

    def bump(self, entity: str, name: str, amount: int = 1) -> None:
        if _module(entity):
            self.module_step(entity, name, amount)
            return
        self.counts[SLUGS[entity]][name] += amount
        if entity == "task":
            self.step("tasks", name, amount)

    def flag(self, entity: str, name: str) -> None:
        """Set the count ``name`` of ``entity`` to 1 for this run, also when
        the entity does not keep that name (CRM-Q24 fix round). Sync health
        passes the key through in ``last_run``. The tie of
        :data:`TIE_TOO_WIDE_CODE` is the one caller."""
        if _module(entity):
            self.counts.setdefault(entity, dict.fromkeys(MODULE_COUNTS, 0))[name] = 1
            return
        self.counts[SLUGS[entity]][name] = 1

    def module_step(self, entity: str, name: str, amount: int = 1) -> None:
        """Count under ``module:<ApiName>`` (CRM-Q6a). A name that a module does
        not keep (``unlinked``, ``refused``) is ignored."""
        counts = self.counts.setdefault(entity, dict.fromkeys(MODULE_COUNTS, 0))
        if name in counts:
            counts[name] += amount

    def step(self, key: str, name: str, amount: int = 1) -> None:
        """Count under the key of a step. A name that the step does not keep
        (``failed``, ``refused``) is ignored."""
        if name in self.counts[key]:
            self.counts[key][name] += amount

    # ── Lookups ─────────────────────────────────────────────────────────────

    async def load_owners(self) -> dict[str, str]:
        if self.owners is None:
            owners: dict[str, str] = {}
            try:
                # One credit, and it must not drop the page that waits for it.
                users = await self.call(lambda s: s.list_users(), floor=False)
            except (NotConnected, Stopped):
                raise
            except SourceError as exc:
                if _fatal(exc):
                    raise
                _log.warning("crm.sync.users_unreadable: %s", error_code(exc))
            else:
                for user in users:
                    email = user.fields.get("email")
                    if isinstance(email, str) and email.strip():
                        owners[user.ext_id] = email.strip().lower()
            self.owners = owners
        return self.owners


# ── Writing one record ──────────────────────────────────────────────────────

#: The columns of ``crm_activities`` that name a parent. ``module_record_id``
#: names a generic module record (CRM-Q23a, migration 275). It gets no
#: ``_BUMP_SQL``, because ``crm_module_records`` has no ``last_activity_at``.
_ACTIVITY_TARGETS = (
    "lead_id", "deal_id", "contact_id", "company_id", "module_record_id",
)

#: The counts key of the activities that the sync did not store, by the
#: provider's name of the parent module (CRM-Q23a). Numbers only, never an id.
#: It is not an entity, so Sync health shows no row for it
#: (``routes/crm/sync.py`` ``NOT_ENTITY_KEYS``).
ACTIVITY_DROPS_KEY = "activity_drops"
#: The drop key of an activity that names no parent module.
NO_PARENT_MODULE = "(none)"
#: The counts key of the kept activities that the recovery step linked, by
#: the provider's name of the parent module (CRM-Q24). Numbers only. It is
#: not an entity either (``routes/crm/sync.py`` ``NOT_ENTITY_KEYS``), and a
#: test pins the two. Sync health sums it over the runs of the last 7 days.
ACTIVITY_RECOVERED_KEY = "activity_recovered"
#: The counts key of an "on its own" run (CRM-Q16): ``{count key: 1}`` for each
#: key that the run reads, and no key for a normal run. The run row says
#: nothing else about it, and the core keys of a one-module run count zero
#: as a normal run with no change does. The switch from Zoho (CRM-Z10b) reads
#: it, so phase 2 never takes such a run as the final sync. It is no entity
#: either (``routes/crm/sync.py`` ``NOT_ENTITY_KEYS``), and a test pins it.
RUN_ONLY_KEY = "run_only"
#: The counts key of the final sync of the switch from Zoho (CRM-Z10b):
#: ``{"final": 1}``, and no key for any other run. Phase 2 of the switch takes
#: only such a run. It is no entity either (``routes/crm/sync.py``
#: ``NOT_ENTITY_KEYS``), and a test pins it with :data:`RUN_ONLY_KEY`.
RUN_FINAL_KEY = "run_final"

_LOCAL_ID_SQL = (
    "SELECT id FROM {table} WHERE organization_id = CAST(:org AS uuid) "
    "AND ext_source = :src AND ext_id = :ext"
)

#: A generic module record by its module and provider id (CRM-Q23a). The
#: module name is a bound parameter, never SQL text.
_MODULE_LOCAL_ID_SQL = (
    "SELECT id FROM crm_module_records WHERE organization_id = CAST(:org AS uuid) "
    "AND ext_source = :src AND module = :module AND ext_id = :ext"
)

_DEAL_CONTACT_SQL = (
    "INSERT INTO crm_deal_contacts (deal_id, contact_id, is_primary, ext_source) "
    "SELECT CAST(:deal_id AS uuid), CAST(:contact_id AS uuid), "
    "       NOT EXISTS (SELECT 1 FROM crm_deal_contacts "
    "                    WHERE deal_id = CAST(:deal_id AS uuid) AND is_primary), "
    "       'zoho' "
    "ON CONFLICT DO NOTHING"
)

#: The key of ``custom`` that keeps the Zoho ids of a converted lead.
CONVERTED_KEY = "_converted"
#: The canonical entity of each Zoho id -> the column of ``crm_leads`` it fills.
_CONVERSION_COLUMNS = {
    "contact": "converted_contact_id",
    "company": "converted_organization_id",
    "deal": "converted_deal_id",
}

_BUMP_SQL = (
    "UPDATE {table} SET last_activity_at = :at WHERE id = CAST(:id AS uuid) "
    "AND (last_activity_at IS NULL OR last_activity_at < :at)"
)


def _mirrored_modules(ctx: _Ctx) -> frozenset[str]:
    """The API names of the generic modules that the profile mirrors. The same
    rule as ``routes/crm/modules.mirrored_modules``: ``generic`` and
    ``mirrored`` true."""
    profile = ctx.profile.profile if ctx.profile is not None else None
    return frozenset(
        str(row["api_name"]) for row in ctx.mapping.generic_modules(profile)
        if row.get("mirrored") and row.get("api_name")
    )


async def _local_id(
    ctx: _Ctx, db: Any, entity: str, ext_id: str, cache: dict[tuple[str, str], str | None],
) -> str | None:
    key = (entity, ext_id)
    if key not in cache:
        api_name = _module(entity)
        if api_name is not None:
            # CRM-Q23a: a generic module record, in the tenant session of the
            # page. A module that the profile does not mirror, or a record
            # that the module pass has not read yet, gives None.
            row = None
            if api_name in _mirrored_modules(ctx):
                row = (await db.execute(
                    text(_MODULE_LOCAL_ID_SQL),
                    {"org": ctx.org, "src": EXT_SOURCE, "module": api_name, "ext": ext_id},
                )).first()
        else:
            row = (await db.execute(
                text(_LOCAL_ID_SQL.format(table=_table(entity))),
                {"org": ctx.org, "src": EXT_SOURCE, "ext": ext_id},
            )).first()
        cache[key] = str(row.id) if row is not None else None
    return cache[key]


# The stage tables are written with raw SQL here and never through
# ``core.insert_row``, which refuses a write in Mirror mode (CRM-Z6). The key
# is ``(organization_id, name)``: one stage name is one stage (§5.2 row 11).
# ``table`` is one of two constants of this module, never caller input.
#
# D95 (CRM-C3, ``crm_platform.md`` §20.6 item 7): the sync writes the SOURCE
# columns only. No statement here names an overlay column of
# ``core.MIRROR_OVERLAY_COLUMNS``, or ``color``. The SQL scan of
# ``tests/unit/test_crm_mirror_readonly.py`` refuses one.
#
# A record pull and a pipeline stage only ADD a row they do not know. They
# never change the order or the probability of a row that exists.
_STATUS_INSERT_SQL = (
    "INSERT INTO {table} (name, position, type) VALUES (:name, "
    "COALESCE((SELECT max(position) + 1 FROM {table}), 0), :type) "
    "ON CONFLICT (organization_id, name) DO NOTHING"
)
_STATUS_ID_SQL = "SELECT id FROM {table} WHERE name = :name"

# The picklist read is the one step that keeps the source values current
# (CRM-C3, §20.6 items 7 to 9). It matches a row by the Zoho id of the value
# first, then by name. The name is the Zoho label (``display_value``), which
# is the name that a record carries (task #1096).
_STATUS_BY_EXT_SQL = "SELECT id, name FROM {table} WHERE ext_id = :ext"
_STATUS_BY_NAME_SQL = "SELECT id, ext_id FROM {table} WHERE name = :name"
_PICKLIST_INSERT_SQL = (
    "INSERT INTO {table} (name, position, type, ext_id{prob_col}) "
    "VALUES (:name, :position, :type, :ext{prob_val}) RETURNING id"
)
#: ``position`` each time. ``probability`` only when Zoho names one. A listed
#: value is not gone, so ``source_gone_at`` clears.
_PICKLIST_UPDATE_SQL = (
    "UPDATE {table} SET name = :name, position = :position, "
    "ext_id = COALESCE(CAST(:ext AS text), ext_id), source_gone_at = NULL{prob_set} "
    "WHERE id = CAST(:id AS uuid)"
)
#: CRM-M3b (D166, migration 513): the win chance of a stage sits on each of
#: its pipeline memberships too, and each reader takes that value first. So a
#: Zoho win chance goes to every membership of the stage in the same step:
#: Mirror mode keeps one value for each stage, and Zoho wins. A membership
#: that the sync makes (``core.set_pipeline_stages_from_source``) holds NULL,
#: which reads the stage row.
_MEMBERSHIP_PROBABILITY_SQL = (
    "UPDATE crm_pipeline_stages SET probability = :probability "
    "WHERE status_id = CAST(:id AS uuid)"
)
#: Two values of one picklist can trade names in one Zoho edit. The row that
#: holds the name of another value moves aside under this name, and its own
#: picklist value names it again in the same run.
_STATUS_PARK_SQL = "UPDATE {table} SET name = :parked WHERE id = CAST(:id AS uuid)"
#: The gone rule: a row with a Zoho id that the picklist no longer lists.
#: The sync never deletes it, because its deals keep it.
_STATUS_GONE_SQL = (
    "UPDATE {table} SET source_gone_at = now() WHERE ext_id IS NOT NULL "
    "AND source_gone_at IS NULL AND NOT (ext_id = ANY(CAST(:listed AS text[])))"
)


_FORECAST_SQL = (
    "UPDATE crm_deal_statuses SET forecast_category = :category "
    "WHERE id = CAST(:id AS uuid) AND forecast_category IS DISTINCT FROM :category"
)

#: A pipeline stage that names ``won`` or ``lost`` gives its row that type, also
#: a row that exists already. The insert above never changes an existing row,
#: so without this a stage first seen as ``open`` stayed open for good.
#: A stage with a Zoho id finds its row by that id when a row holds it, else
#: by name (task #1096). A row can hold an old name until the picklist read.
_STAGE_TYPE_SQL = (
    "UPDATE crm_deal_statuses SET type = :type "
    "WHERE organization_id = CAST(:org AS uuid) AND type IS DISTINCT FROM :type "
    "AND CASE WHEN EXISTS (SELECT 1 FROM crm_deal_statuses x WHERE "
    "x.organization_id = CAST(:org AS uuid) AND x.ext_id = CAST(:ext AS text)) "
    "THEN ext_id = CAST(:ext AS text) ELSE name = :name END"
)
#: The stage types a pipeline can state. A stage with no type keeps its row.
STAGE_TYPES = ("won", "lost")


def stage_types(pipelines: list[dict[str, Any]]) -> dict[str, str]:
    """Stage name → ``won`` or ``lost``, from the pipelines of a profile.

    A stage with no type is absent. When two pipelines give one stage two
    types, the first pipeline in the profile decides.
    """
    found: dict[str, str] = {}
    for pipeline in pipelines:
        if not isinstance(pipeline, dict):
            continue
        for stage in pipeline.get("stages") or []:
            if not isinstance(stage, dict):
                continue
            name, kind = stage.get("name"), stage.get("type")
            if isinstance(name, str) and name and kind in STAGE_TYPES:
                found.setdefault(name, kind)
    return found


async def _apply_stage_types(db: Any, org: str, pipelines: list[dict[str, Any]]) -> None:
    """Give each mirrored stage the type its pipeline names (won or lost).

    A stage that carries the Zoho id of its value finds its row by that id
    first (task #1096). A profile from before that change has no id, so its
    stages find their rows by name, as before.
    """
    ids: dict[str, str] = {}
    for pipeline in pipelines:
        for stage in (pipeline.get("stages") or []) if isinstance(pipeline, dict) else []:
            if isinstance(stage, dict) and stage.get("ext_id") and isinstance(stage.get("name"), str):
                ids.setdefault(stage["name"], str(stage["ext_id"]))
    for name, kind in stage_types(pipelines).items():
        await db.execute(
            text(_STAGE_TYPE_SQL),
            {"org": org, "name": name, "type": kind, "ext": ids.get(name)},
        )


async def _ensure_status(
    db: Any, table: str, name: str, *, type_: str | None = None,
    forecast_category: str | None = None,
) -> str:
    """The id of the status called ``name``. A new one is appended.

    A row that exists keeps its order and its probability: a record pull and a
    pipeline stage never move them (CRM-C3, §20.6 item 7).
    ``forecast_category`` (deal stages only) is kept when the provider names one.
    """
    deal = table == DEAL_STATUSES
    params: dict[str, Any] = {"name": name, "type": type_ or guess_status_type(name)}
    await db.execute(text(_STATUS_INSERT_SQL.format(table=table)), params)
    row = (await db.execute(text(_STATUS_ID_SQL.format(table=table)), {"name": name})).first()
    if deal and forecast_category:
        await db.execute(text(_FORECAST_SQL), {"id": str(row.id), "category": forecast_category})
    return str(row.id)


@dataclass(frozen=True)
class _PicklistValue:
    """One value of the Stage or Lead_Status picklist, as the sync reads it."""

    name: str
    ext_id: str | None
    position: int
    type: str
    probability: int | None
    forecast_category: str | None


async def _source_status(
    db: Any, table: str, value: _PicklistValue, listed: frozenset[str],
    journey_org: str | None = None,
) -> str:
    """Keep one status row equal to one picklist value. Returns its id.

    The order of the match (§20.6 items 7 and 8):

    1. The row with the Zoho id of the value. A Zoho rename then changes
       ``name`` in place, and the row keeps its overlay and its deals.
    2. Else the row with the name. It takes the Zoho id.
    3. Else a new row.

    When the name belongs to ANOTHER row than the id row:

    * that row has no Zoho id (a record pull made it before this read): the
      fenced door ``core.merge_status_from_source`` folds it into the id row.
      This also heals an org that the old name rule split (task #1096). That
      rule named the id row by ``actual_value``, so each record that carried
      the label made a second row with no Zoho id. The label is now the name,
      so the next picklist read folds each such row into its id row;
    * that row holds the id of another value that Zoho still lists: two
      values traded names, so it moves aside until its own value names it.
      Its records can belong to this value, and
      :func:`_mirror_statuses` queues one full read for that case;
    * that row holds an id that Zoho no longer lists: it moves aside too, and
      the gone rule marks it. Its deals keep it, until the full read of
      :func:`_label_collision` moves each record that carries this label.

    *journey_org* (CRX 7a) is the org whose mirror keeps its moves. A fold then
    takes back the moves that the rename made (``pipeline.fold_mirror_stage``).

    No savepoint here catches a failure. A failed merge fails the picklist
    step, and the run logs it.
    """
    deal = table == DEAL_STATUSES
    by_ext = None
    if value.ext_id:
        by_ext = (await db.execute(
            text(_STATUS_BY_EXT_SQL.format(table=table)), {"ext": value.ext_id},
        )).first()
    by_name = (await db.execute(
        text(_STATUS_BY_NAME_SQL.format(table=table)), {"name": value.name},
    )).first()
    target = str(by_ext.id) if by_ext is not None else None
    if by_name is not None and str(by_name.id) != target:
        other_ext = getattr(by_name, "ext_id", None)
        if other_ext is None and target is not None:
            await merge_status_from_source(db, table, target, str(by_name.id), value.name)
            if journey_org is not None:
                from gateway.routes.crm import pipeline

                await pipeline.fold_mirror_stage(
                    db, DEALS if deal else LEADS, journey_org, target, str(by_name.id))
        elif other_ext is None or (target is None and other_ext not in listed):
            target = str(by_name.id)  # the row takes the Zoho id of this value
        else:
            await db.execute(
                text(_STATUS_PARK_SQL.format(table=table)),
                {"id": str(by_name.id), "parked": f"{value.name} [{other_ext}]"},
            )
    prob = deal and value.probability is not None
    if target is None:
        row = (await db.execute(
            text(_PICKLIST_INSERT_SQL.format(
                table=table, prob_col=", probability" if prob else "",
                prob_val=", :probability" if prob else "",
            )),
            {"name": value.name, "position": value.position, "type": value.type,
             "ext": value.ext_id, "probability": value.probability},
        )).first()
        target = str(row.id)
    else:
        await db.execute(
            text(_PICKLIST_UPDATE_SQL.format(
                table=table, prob_set=", probability = :probability" if prob else "",
            )),
            {"id": target, "name": value.name, "position": value.position,
             "ext": value.ext_id, "probability": value.probability},
        )
        if prob:
            await db.execute(
                text(_MEMBERSHIP_PROBABILITY_SQL),
                {"id": target, "probability": value.probability},
            )
    if deal and value.forecast_category:
        await db.execute(
            text(_FORECAST_SQL), {"id": target, "category": value.forecast_category},
        )
    return target


async def _status_id(
    db: Any, table: str, name: str | None, cache: dict[tuple[str, str], str],
) -> str:
    wanted = name if name and name != "-None-" else UNKNOWN_STATUS
    key = (table, wanted)
    if key not in cache:
        cache[key] = await _ensure_status(db, table, wanted)
    return cache[key]


_STATUS_FIELDS = {"lead": ("Lead_Status", LEAD_STATUSES), "deal": ("Stage", DEAL_STATUSES)}


def _picklist_type(item: dict[str, Any], name: str) -> str:
    forecast = item.get("forecast_category")
    label = str(forecast.get("name") if isinstance(forecast, dict) else forecast or "").lower()
    if "won" in label:
        return "won"
    if "lost" in label:
        return "lost"
    return guess_status_type(name)


def _picklist_values(
    ctx: _Ctx, definition: dict[str, Any],
) -> list[_PicklistValue]:
    """The values of one picklist definition, in Zoho order.

    The name of a value is its LABEL (``display_value``), and
    ``actual_value`` is the fallback (WS-53 task #1096, ``crm_platform.md``
    §20.6 item 7). A Zoho admin who renames a value changes the label only.
    ``actual_value`` keeps the first name. A record carries the label in
    ``Stage`` and ``Lead_Status``, so a row named by ``actual_value`` gave a
    second row for each renamed value. The order stays ``sequence_number``.
    """
    items = [i for i in definition.get("pick_list_values") or [] if isinstance(i, dict)]
    items.sort(key=lambda i: int(i.get("sequence_number") or 0))
    values: list[_PicklistValue] = []
    for position, item in enumerate(items):
        name = (
            str(item.get("display_value") or "").strip()
            or str(item.get("actual_value") or "").strip()
        )
        if not name or name == "-None-":
            continue
        raw_prob = item.get("probability")
        prob = raw_prob if isinstance(raw_prob, int) and 0 <= raw_prob <= 100 else None
        raw_id = item.get("id")
        values.append(_PicklistValue(
            name=name, ext_id=str(raw_id) if raw_id not in (None, "") else None,
            position=position, type=_picklist_type(item, name), probability=prob,
            forecast_category=ctx.mapping.forecast_category_of(item),
        ))
    return values


#: Each status row with a Zoho id, for the label check of :func:`_mirror_statuses`.
_STATUS_EXT_ROWS_SQL = "SELECT ext_id, name FROM {table} WHERE ext_id IS NOT NULL"


def _label_collision(
    values: list[_PicklistValue], rows: list[Any], listed: frozenset[str],
) -> bool:
    """True when a row holds the label of ANOTHER listed value, and the picklist
    read will give that label to a different row (task #1096).

    A record pull finds its row by the label that the record carries. So each
    record of that other value went onto the wrong row. The rename of the
    picklist read cannot move them, because a row keeps its records.

    * A row of a listed value counts.
    * A row of a retired value counts when a holder of the label has its own
      row. :func:`_source_status` then parks the retired row, and the records
      of the holder stay in a parked lane. With no such row, the new value
      adopts the retired row with its records, so no read is due.
    * A row that holds its own label does not count, also when a second value
      shares that label. No read can tell those records apart.

    The picklist read renames each counted row, so the next check finds none.
    """
    owners: dict[str, set[str]] = {}
    for value in values:
        if value.ext_id:
            owners.setdefault(value.name, set()).add(value.ext_id)
    own_rows = {str(row.ext_id) for row in rows}
    for row in rows:
        ext, holders = str(row.ext_id), owners.get(str(row.name))
        if holders is None or ext in holders:
            continue
        if ext in listed or holders & own_rows:
            return True
    return False


async def _mirror_statuses(
    ctx: _Ctx, db: Any, entity: str, definitions: list[dict[str, Any]],
) -> None:
    """Mirror the Stage / Lead_Status picklist into the org's status table.

    Only this step runs the gone rule (CRM-C3, §20.6 item 9), and only when
    the definition was read. A run that could not read it marks nothing. A
    row with no Zoho id (a stage that only a pipeline lists, and
    ``UNKNOWN_STATUS``) is never marked. A list with no Zoho id marks nothing.

    Before it writes, the step looks for a row that holds the label of
    another listed value (:func:`_label_collision`). The old name rule made
    such a row when one label was the ``actual_value`` of another value. A
    Zoho edit that trades two labels makes one too, and so does a label that
    a retired value held. Then the step puts the entity on the label list
    (:data:`LABEL_REREAD_KEY`), in this transaction, for ONE full read. That
    read maps each record by its label again, after this step named each
    row by its label. A repaired org has no such row, so the next read
    queues nothing.

    A read of the entity that stopped used the old row names. So the step
    also writes the restart into its cursor (:data:`LABEL_RESTART_KEY`), in
    this transaction. A run that stops before the next page of that read
    keeps it, and the next run starts the read from page 1 (task #1117).
    """
    api_name, table = _STATUS_FIELDS[entity]
    for definition in definitions:
        if definition.get("api_name") != api_name:
            continue
        values = _picklist_values(ctx, definition)
        listed = frozenset(v.ext_id for v in values if v.ext_id)
        rows = (await db.execute(text(_STATUS_EXT_ROWS_SQL.format(table=table)))).fetchall()
        collided = _label_collision(values, list(rows), listed)
        journey = {"journey_org": ctx.org} if flags.mirror_journey_allowed(ctx.org) else {}
        for value in values:
            async with savepoint(db):
                await _source_status(db, table, value, listed, **journey)
        if listed:
            await db.execute(
                text(_STATUS_GONE_SQL.format(table=table)), {"listed": sorted(listed)},
            )
        if collided:
            await _save_label_rereads(ctx, db, ctx.label_rereads | {entity})
            await _mark_label_restart(ctx, db, entity)
            ctx.label_fired.add(entity)
            _log.info("crm.sync.status_label_collision entity=%s", entity)


@dataclass
class _PipelineIndex:
    """The local pipelines, so a deal finds its own by id, by name, or the default."""

    by_ext: dict[str, str] = field(default_factory=dict)
    by_name: dict[str, str] = field(default_factory=dict)
    default: str | None = None


_PIPELINE_INDEX_SQL = (
    "SELECT id, name, ext_id, is_default FROM crm_pipelines "
    # CRM-M4a: Zoho mirrors the deal pipelines only.
    f"WHERE ext_source = :src AND {DEAL_PIPELINE_SQL} ORDER BY position, created_at, id"
)


async def _pipeline_index(ctx: _Ctx, db: Any) -> _PipelineIndex:
    if ctx.pipelines is None:
        index = _PipelineIndex()
        for row in (await db.execute(text(_PIPELINE_INDEX_SQL), {"src": EXT_SOURCE})).fetchall():
            index.by_ext[str(row.ext_id)] = str(row.id)
            index.by_name.setdefault(str(row.name).strip().lower(), str(row.id))
            if row.is_default or index.default is None:
                index.default = str(row.id)
        ctx.pipelines = index
    return ctx.pipelines


async def _deal_pipeline_id(
    ctx: _Ctx, db: Any, ref: tuple[str | None, str | None] | None,
) -> str | None:
    """The local pipeline of a deal: by the id Zoho sent, else by its name, else
    the default pipeline. ``None`` when the org has no pipeline yet."""
    index = await _pipeline_index(ctx, db)
    ext_id, name = ref or (None, None)
    if ext_id and ext_id in index.by_ext:
        return index.by_ext[ext_id]
    if name and name.strip().lower() in index.by_name:
        return index.by_name[name.strip().lower()]
    # A deal that names a pipeline we do not know stays unlinked. Only a deal
    # that names none joins the default pipeline.
    return None if (ext_id or name) else index.default


@dataclass
class _Caches:
    links: dict[tuple[str, str], str | None] = field(default_factory=dict)
    statuses: dict[tuple[str, str], str] = field(default_factory=dict)
    #: CRM-Q23b: the dropped activities whose parent module the profile
    #: mirrors, as ``{ext_id: (module, parent_ext_id)}``, and the mirrored
    #: modules, read once for each page.
    dropped: dict[str, tuple[str, str]] = field(default_factory=dict)
    mirrored: frozenset[str] | None = None


def _count_drop(ctx: _Ctx, parent_module: str | None) -> None:
    """Count one activity that the sync did not store, under the provider's
    name of its parent module (CRM-Q23a). A number only, never an id. The
    page's snapshot holds the key too, so a failed page takes it back."""
    drops = ctx.counts.setdefault(ACTIVITY_DROPS_KEY, {})
    name = parent_module or NO_PARENT_MODULE
    drops[name] = int(drops.get(name) or 0) + 1


def _note_dropped(ctx: _Ctx, mapped: Any, ext_id: str, caches: _Caches) -> None:
    """Note a dropped activity for the recovery step (CRM-Q23b).

    Only an activity whose ``$se_module`` names a module that the profile
    mirrors is noted. Its parent is the link whose candidate names that module.
    An activity that names no module (DEWiN's 1,145 tasks) is never kept: the
    owner decided on 2026-10-16 that it stays out.
    """
    module = mapped.parent_module
    if not module:
        return
    if caches.mirrored is None:
        caches.mirrored = _mirrored_modules(ctx)
    if module not in caches.mirrored:
        return
    for link in mapped.links:
        if any(_module(kind) == module for _column, kind in link.candidates):
            caches.dropped[ext_id] = (module, link.ext_id)
            return


def _kept(ctx: _Ctx, entity: str) -> dict[str, list[str]]:
    """The kept activities of an activity entity (CRM-Q23b). The first use in
    a run loads them, and the overflow mark, from the entity's cursor."""
    if entity not in ctx.recover:
        state = _row(ctx, changed_module(entity)).state
        ctx.recover[entity] = recovery.entries_of(state)
        ctx.recover_overflow[entity] = bool((state or {}).get(recovery.OVERFLOW_KEY))
        ctx.recover_overflow_modules[entity] = recovery.overflow_modules_of(state)
        ctx.recover_tries[entity] = recovery.tries_of(state)
        pause = (state or {}).get(recovery.PAUSE_KEY)
        ctx.recover_paused[entity] = pause if isinstance(pause, str) else None
    return ctx.recover[entity]


def _recover_state(ctx: _Ctx, entity: str) -> dict[str, Any]:
    """The CRM-Q23b keys of a cursor state. Empty for any entity that is not
    an activity, so a cursor of another entity does not change."""
    if entity not in ACTIVITY_TYPES:
        return {}
    kept = _kept(ctx, entity)
    tries = ctx.recover_tries.get(entity) or {}
    return {
        recovery.KEY: kept,
        recovery.OVERFLOW_KEY: bool(ctx.recover_overflow.get(entity)),
        recovery.OVERFLOW_MODULES_KEY: sorted(ctx.recover_overflow_modules.get(entity) or ()),
        recovery.TRIES_KEY: {k: v for k, v in tries.items() if k in kept},
        recovery.PAUSE_KEY: ctx.recover_paused.get(entity),
    }


def _keep_dropped(
    ctx: _Ctx, entity: str, landed: set[str], dropped: dict[str, tuple[str, str]],
) -> None:
    """Update the kept activities after one page (CRM-Q23b). An id that the
    page stored leaves the list, and a dropped one joins it. The caller writes
    the list in the transaction of the page, through the cursor state."""
    kept, overflow = recovery.merge(
        _kept(ctx, entity), landed, dropped, _iso(ctx.started) or "",
    )
    ctx.recover[entity] = kept
    for ext_id, (module, _parent) in dropped.items():
        if ext_id in kept:
            ctx.run_drops.setdefault((entity, ext_id), module)
    if overflow:
        if not ctx.recover_overflow.get(entity):
            _log.warning("crm.sync.recover_overflow entity=%s cap=%s", entity, recovery.CAP)
        ctx.recover_overflow[entity] = True
        ctx.recover_overflow_modules[entity] = (
            ctx.recover_overflow_modules.get(entity, set()) | overflow
        )


#: The stage that the mirror holds for a record, before the sync writes it. The
#: lock is the one that the write takes a moment later.
_STAGE_HELD_SQL = (
    "SELECT status_id, ext_modified_at FROM {table} "
    "WHERE organization_id = CAST(:org AS uuid) AND ext_source = :src "
    "AND ext_id = :ext FOR UPDATE"
)


async def _stage_held(ctx: _Ctx, db: Any, entity: str, ext_id: str) -> Any:
    """The stage of a record before this write, for an org whose mirror keeps
    its moves (CRX 7a). None for a record that the mirror sees for the first
    time, and for each other org, which sends no SQL."""
    if entity not in _STATUS_FIELDS or not flags.mirror_journey_allowed(ctx.org):
        return None
    return (await db.execute(
        text(_STAGE_HELD_SQL.format(table=_table(entity))),
        {"org": ctx.org, "src": EXT_SOURCE, "ext": ext_id},
    )).first()


async def _keep_move(
    ctx: _Ctx, db: Any, entity: str, record: SourceRecord, held: Any, row: Any,
    staged: datetime | None,
) -> None:
    """Write the move of a mirrored lead or deal (CRX 7a, task 6145).

    Only a change in the provider is a move. Our own repair of a stage reads
    records again and can put them in another stage, and those records have the
    time of before. So with no newer ``Modified_Time``, and during the full read
    of the label repair (:data:`LABEL_REREAD_KEY`), there is no move. A
    provider that hides that time gives no such proof, and the move counts.

    The time is *staged*, the provider's time of the stage, if it is newer than
    what the mirror held. The row holds our own time when there is none. Else it is the time of the last change of the record. With
    neither, it is now.
    """
    if str(held.status_id) == str(row.status_id) or entity in ctx.label_rereads:
        return
    now = _now()
    # A hidden Modified_Time: ``modified_at`` is then the day it was created.
    changed = record.modified_at if record.fields.get("Modified_Time") else None
    before = held.ext_modified_at
    if changed is not None and before is not None and changed <= before:
        return
    at = now
    for seen in (staged, changed):
        if seen is not None and seen <= now and (before is None or seen > before):
            at = seen
            break
    from gateway.routes.crm import pipeline

    await pipeline.record_mirror_move(
        db, DEALS if entity == "deal" else LEADS, ctx.org, record_id=str(row.id),
        pipeline_id=str(row.pipeline_id) if getattr(row, "pipeline_id", None) else None,
        old_status_id=str(held.status_id), new_status_id=str(row.status_id), at=at,
        no_stage=UNKNOWN_STATUS,
    )


async def _write_record(  # noqa: C901 - one record, one linear mapping to columns
    ctx: _Ctx, db: Any, entity: str, record: SourceRecord, caches: _Caches,
) -> bool:
    """Map and write one record. False when the record has no parent here."""
    mapped = ctx.mapping.map_record(
        entity, record.fields, modified_at=record.modified_at, owners=ctx.owners or {},
        rules=ctx.rules.get(entity),
    )
    values = dict(mapped.values)
    custom = dict(values.get("custom") or {})
    values["ext_source"] = EXT_SOURCE
    values["ext_id"] = record.ext_id
    if ctx.stamp is not None:
        values["ext_seen_at"] = ctx.stamp

    member = mapped.owner_email if mapped.owner_email in ctx.members else None
    if member is None and mapped.owner_name:
        custom[ctx.mapping.OWNER_NAME_KEY] = mapped.owner_name
    values["custom"] = custom
    if mapped.table == "crm_activities":
        values["created_by"] = member or SYNC_ACTOR
    else:
        values["owner_email"] = member

    unlinked = 0
    for link in mapped.links:
        for column, _kind in link.candidates:
            values.setdefault(column, None)
        for column, kind in link.candidates:
            local = await _local_id(ctx, db, kind, link.ext_id, caches.links)
            if local:
                values[column] = local
                break
        else:
            unlinked += 1
    if entity in ("contact", "deal"):
        values.setdefault("company_id", None)
    if mapped.table == "crm_activities":
        for column in _ACTIVITY_TARGETS:
            values.setdefault(column, None)
        if not any(values[c] for c in _ACTIVITY_TARGETS):
            ctx.bump(entity, "unlinked", max(unlinked, 1))
            if entity == "task":
                ctx.step("tasks", "skipped")
            _count_drop(ctx, mapped.parent_module)
            _note_dropped(ctx, mapped, record.ext_id, caches)
            return False

    if entity in ("lead", "deal"):
        values["status_id"] = await _status_id(
            db, LEAD_STATUSES if entity == "lead" else DEAL_STATUSES,
            mapped.status_name, caches.statuses,
        )
    if entity == "deal":
        values["pipeline_id"] = await _deal_pipeline_id(ctx, db, mapped.pipeline)
    if "lead_name" in mapped.derived:
        values["lead_name"] = compute_lead_name(values)
    if mapped.conversion is not None:
        # The Zoho ids stay in ``custom``, so a later pass resolves the ones
        # that were not written yet (a deal is read after its lead).
        values["custom"] = {**values["custom"], CONVERTED_KEY: mapped.conversion}
        for key, column in _CONVERSION_COLUMNS.items():
            ext = mapped.conversion.get(key)
            values[column] = (
                await _local_id(ctx, db, key, ext, caches.links) if ext else None
            )

    held = await _stage_held(ctx, db, entity, record.ext_id)
    row = await upsert_from_source(db, mapped.table, values)
    if held is not None:
        await _keep_move(
            ctx, db, entity, record, held, row, values.get("status_changed_at"))
    if mapped.conversion is not None:
        ctx.step("converted_leads", "seen")
        ctx.step("converted_leads", "upserted")
        if not mapped.conversion:
            ctx.step("converted_leads", "skipped")

    if mapped.deal_contact is not None:
        contact = await _local_id(
            ctx, db, "contact", mapped.deal_contact.ext_id, caches.links,
        )
        if contact:
            await db.execute(
                text(_DEAL_CONTACT_SQL), {"deal_id": str(row.id), "contact_id": contact},
            )
        else:
            unlinked += 1
    if mapped.table == "crm_activities" and entity != "task":
        when = values.get("occurred_at") or record.modified_at
        if when is not None:
            for column, table in (
                ("lead_id", "crm_leads"), ("deal_id", "crm_deals"),
                ("contact_id", "crm_contacts"), ("company_id", "crm_companies"),
            ):
                if values.get(column):
                    await db.execute(
                        text(_BUMP_SQL.format(table=table)),
                        {"id": values[column], "at": when},
                    )
    if unlinked:
        ctx.bump(entity, "unlinked", unlinked)
    if mapped.unmapped:
        # CRM-Q19: a rule value that did not map, counted once the record is in.
        ctx.bump(entity, "unmapped", len(mapped.unmapped))
    return True


async def _write_module_record(
    ctx: _Ctx, db: Any, entity: str, record: SourceRecord, caches: _Caches,
) -> bool:
    """Map and write one record of a generic module (CRM-Q6a).

    ``name`` is the value of the module's display field. The owner is kept
    only when it is a member, as for a known record. A lookup stays in
    ``fields`` as the provider sends it. The write goes through the module
    door, which sets no ``zoho_id``. False for a replay that changed nothing.
    """
    api_name = _module(entity) or ""
    info = ctx.modules.get(api_name) or {}
    values = ctx.mapping.map_module_record(
        api_name, record.fields, modified_at=record.modified_at,
        owners=ctx.owners or {}, display_field=info.get("display_field"),
    )
    if values.get("owner_email") not in ctx.members:
        values["owner_email"] = None
    values["ext_url"] = ctx.mapping.module_record_link(
        ctx.link_meta, info.get("tab"), record.ext_id,
    )
    return await upsert_module_records_from_source(
        db, EXT_SOURCE, api_name, record.ext_id, values,
    )


async def _apply_records(
    ctx: _Ctx, db: Any, entity: str, records: tuple[SourceRecord, ...],
) -> tuple[set[str], list[tuple[str, str | None]]]:
    """Write the records. Returns the ids that landed, and the ids that failed
    with their ``Modified_Time`` (for the retry)."""
    caches = _Caches()
    landed: set[str] = set()
    failed: list[tuple[str, str | None]] = []
    write = _write_module_record if _module(entity) else _write_record
    for record in records:
        ctx.bump(entity, "seen")
        try:
            async with savepoint(db):
                written = await write(ctx, db, entity, record, caches)
        except Exception as exc:  # one bad record must not lose the page
            ctx.bump(entity, "failed")
            # The id and the class of the error only. A database error text
            # can quote a value, and a value is the customer's data.
            _log.warning(
                "crm.sync.record_failed entity=%s ext_id=%s error=%s",
                entity, record.ext_id, type(exc).__name__,
            )
            stamp = record.fields.get("Modified_Time")
            failed.append((record.ext_id, stamp if isinstance(stamp, str) else None))
            continue
        landed.add(record.ext_id)
        if written:
            ctx.bump(entity, "upserted")
    if entity in ACTIVITY_TYPES:
        _keep_dropped(ctx, entity, landed, caches.dropped)
    return landed, failed


# ── The passes ──────────────────────────────────────────────────────────────


def _row(ctx: _Ctx, module: str) -> CursorRow:
    return ctx.cursors.get(module) or CursorRow(module, None, None, None, None)


async def _save_cursor(ctx: _Ctx, db: Any, row: CursorRow, status: str) -> None:
    await runs.write_cursor(db, ctx.org, row, status)


def _later(left: datetime | None, right: datetime | None) -> datetime | None:
    if left is None:
        return right
    if right is None:
        return left
    return right if right > left else left


async def _safe_count(ctx: _Ctx, entity: str) -> int | None:
    """The provider count of an entity, or None. A failure other than a stop is
    not an answer, so the reconcile then refuses to delete (``count_unknown``).

    It runs BEFORE the walk reads its first page, and it skips the credit floor,
    so a stop here can never drop a page that was already paid for.
    """
    try:
        return await ctx.call(lambda s: s.count_records(entity), floor=False)
    except (NotConnected, Stopped, ModeChanged):
        raise
    except SourceError as exc:
        if _fatal(exc):
            raise
        return None


def _merge_failed(
    failed: dict[str, list[Any]],
    landed: set[str],
    bad: list[tuple[str, str | None]],
) -> dict[str, list[Any]]:
    """The ids to read again: ``{id: [modified_time, runs_retried]}``, capped."""
    merged = {k: v for k, v in failed.items() if k not in landed}
    for ext_id, stamp in bad:
        merged.setdefault(ext_id, [stamp, 0])
    while len(merged) > FAILED_CAP:
        merged.pop(next(iter(merged)))
    return merged


def _tick_failed(failed: dict[str, list[Any]]) -> dict[str, list[Any]]:
    """One run spends one retry of each failed id. An id past its retries
    expires. The log gets the id only."""
    kept: dict[str, list[Any]] = {}
    for ext_id, (stamp, used) in failed.items():
        if int(used) + 1 >= RETRY_LIMIT:
            _log.warning("crm.sync.record_expired ext_id=%s", ext_id)
            continue
        kept[ext_id] = [stamp, int(used) + 1]
    return kept


def _pin(failed: dict[str, list[Any]]) -> datetime | None:
    """The earliest time that a failed record needs a re-read from."""
    stamps = [t for t in (_parse(v[0]) for v in failed.values() if v[0]) if t is not None]
    return min(stamps) - timedelta(seconds=1) if stamps else None


async def _retry_page(
    ctx: _Ctx, entity: str, failed: dict[str, list[Any]],
) -> dict[str, list[Any]]:
    """Read failed records again: ONE page from the oldest of them, no more.

    An old failing record must not make each run re-read many pages.
    """
    failed = _tick_failed(failed)
    since = _pin(failed)
    if since is None:
        return failed
    page = await ctx.call(lambda s: s.list_changed(entity, SourceCursor(since=since)))
    if page.records and ctx.owners is None:
        await ctx.load_owners()
    async with ctx.page() as db:
        landed, bad = await _apply_records(ctx, db, entity, page.records)
    return _merge_failed(failed, landed, bad)


# ── A short read and the drops of a full read (CRM-Q24) ─────────────────────

#: The mirrored rows of a core entity. ``{table}`` comes from the mapping,
#: never from input.
_OURS_SQL = (
    "SELECT count(*) FROM {table} WHERE organization_id = CAST(:org AS uuid) "
    "AND ext_source = :src"
)
#: The mirrored rows of one generic module. The name is a bound parameter.
_MODULE_OURS_SQL = (
    "SELECT count(*) FROM crm_module_records WHERE organization_id = CAST(:org AS uuid) "
    "AND ext_source = :src AND module = :module"
)


def _tie_too_wide(exc: BaseException) -> bool:
    """True for a tie at one second that the provider cannot page (CRM-Q24)."""
    return isinstance(exc, SourceError) and exc.code == TIE_TOO_WIDE_CODE


def _whole(value: Any) -> int | None:
    """A count from JSON as an int. A bool or any other value is None."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _kept_short_by(state: dict[str, Any] | None) -> dict[str, int]:
    """The ``short_by`` of a cursor state, kept as it is. A read that is not
    full, or a full read with no provider count, keeps it this way."""
    value = _whole((state or {}).get(SHORT_BY_KEY))
    return {SHORT_BY_KEY: value} if value is not None and value > 0 else {}


def _provider_count(ctx: _Ctx, entity: str, known: Any) -> int | None:
    """The provider count that this run read for ``entity`` (CRM-Q24 item 5).

    A generic module takes the count of :func:`_module_estimate`. A core
    entity takes the count of its walk (:func:`_safe_count`), else the
    estimate of the run (:func:`_estimate`). None when the run read none.
    """
    if _module(entity):
        counts = (_row(ctx, MODULE_COUNTS_ROW).state or {}).get("counts") or {}
        return _whole(counts.get(entity))
    if _whole(known) is not None:
        return _whole(known)
    return _whole((ctx.key_counts or ctx.estimate or {}).get(count_key(entity)))


async def _short_by(
    ctx: _Ctx, db: Any, entity: str, known: Any, saved: dict[str, Any],
) -> dict[str, int]:
    """The ``short_by`` key of the page that ends a full read (CRM-Q24).

    It is the provider count minus the mirrored rows of the entity, when that
    is above 0. Some records are hidden from the user who connected, and no
    code can read them. An activity entity gets none. With no provider count
    in this run, the key stays as the cursor had it.
    """
    if entity in ACTIVITY_TYPES:
        return {}
    zoho = _provider_count(ctx, entity, known)
    if zoho is None:
        return _kept_short_by(saved)
    api_name = _module(entity)
    if api_name is not None:
        ours = (await db.execute(text(_MODULE_OURS_SQL), {
            "org": ctx.org, "src": EXT_SOURCE, "module": api_name,
        })).scalar()
    else:
        ours = (await db.execute(text(_OURS_SQL.format(table=_table(entity))), {
            "org": ctx.org, "src": EXT_SOURCE,
        })).scalar()
    gap = zoho - int(ours or 0)
    return {SHORT_BY_KEY: gap} if gap > 0 else {}


def _drops_of(value: Any) -> dict[str, int]:
    """A map of drop counts by module from JSON. A bad value is dropped."""
    if not isinstance(value, dict):
        return {}
    return {str(k): n for k, v in value.items() if (n := _whole(v)) is not None and n > 0}


def _add_page_drops(total: dict[str, int], before: dict[str, Any], after: dict[str, Any]) -> None:
    """Add the drops of one page to the drops of a full read. The page's drops
    are the growth of ``activity_drops`` while the page wrote its records."""
    for name, value in _drops_of(after).items():
        grew = value - (_whole(before.get(name)) or 0)
        if grew > 0:
            total[name] = total.get(name, 0) + grew


async def _save_read_drops(ctx: _Ctx, db: Any, entity: str, drops: dict[str, int]) -> None:
    """Keep the drops of the full read of ``entity`` that ends in this page
    (CRM-Q24 item 8), in its transaction. The other entities stay."""
    old = _row(ctx, ACTIVITY_DROPS_ROW)
    state = dict(old.state or {})
    saved = CursorRow(
        ACTIVITY_DROPS_ROW, old.last_pulled_at,
        {
            "drops": {**activity_drop_maps(state), entity: dict(drops)},
            "at": {**(state.get("at") or {}), entity: _iso(_now())},
        },
        old.initial_done_at or ctx.started, old.last_reconciled_at,
    )
    await _save_cursor(ctx, db, saved, "ok")
    ctx.cursors[ACTIVITY_DROPS_ROW] = saved


def activity_drop_maps(state: dict[str, Any] | None) -> dict[str, dict[str, int]]:
    """The ``drops`` of the :data:`ACTIVITY_DROPS_ROW` state, by activity
    entity. A bad value is dropped. Sync health reads it too."""
    raw = (state or {}).get("drops")
    if not isinstance(raw, dict):
        return {}
    return {str(e): _drops_of(v) for e, v in raw.items() if e in ACTIVITY_TYPES}


async def _changed_pass(ctx: _Ctx, entity: str) -> None:  # noqa: C901 - one resumable loop
    """Read the records changed since the cursor, one page at a time.

    A module that hides ``Modified_Time`` has no cursor to move, so an
    incremental run does not list it. A reconcile (a full id walk) reads it, at
    most once in 24 hours. A walk stamps each row it reads with its start, and
    it can stop and resume across runs. The first import is also a walk.

    A walk deletes only a row that the PREVIOUS complete walk and this one both
    missed (two strikes), and only when the walk looks whole
    (:func:`_drop_stale`). The reconcile never walks a generic module. Its
    weekly read is its walk (task 3870, :class:`_SeenWalk`), with the same rule.
    """
    module = changed_module(entity)
    row = _row(ctx, module)
    saved = row.state or {}
    generic = _module(entity) is not None
    parent_only = _parent_of_only(ctx, entity)
    if parent_only and (
        row.initial_done_at is None or saved.get("in_progress")
        or saved.get("held_skipped") or saved.get("unavailable")
        or (entity == "lead" and not saved.get("converted_both"))
    ):
        # Not in yet, mid-walk, marked from a hold (CRM-Q16) or from a refusal
        # (CRM-Q15), or a lead cursor that still owes its CRM-Q5 full read: the
        # next normal run owns it. A parent-only read here would rebuild the
        # cursor without the mark, and the relink or the backfill would be lost.
        # The children this run reads now may miss a parent that is not in yet,
        # so mark the parent: the read that completes it re-reads them.
        if (
            entity in DEPENDENTS and not saved.get("held_skipped")
            and not saved.get("unavailable")
        ):
            await _mark_held_skipped(ctx, entity, row)
        return
    if not parent_only and _skip_held(ctx, entity):
        # A held parent's children land with no link (review P1). Mark it, so
        # its next read, released or on its own, re-reads them once.
        if (
            not generic and entity in DEPENDENTS and count_key(entity) in ctx.held
            and not saved.get("held_skipped")
        ):
            await _mark_held_skipped(ctx, entity, row)
        return
    if _unavailable_now(ctx, entity):
        return
    # The reconcile never walks a generic module (CRM-Q6a). Its weekly read
    # is its delete walk (task 3870, ``seen`` below).
    walking = entity in ctx.reconcile and not generic and not parent_only
    rereading = generic and (_module_reread(ctx, entity, row) or _final_reread(ctx, row))
    weekly = _is_weekly(saved, generic, rereading)
    # CRM-Z10b: the final sync of the switch reads each module, also one that
    # it read less than MODULE_READ_EVERY ago. An edit of that hour is in it.
    if generic and not rereading and not ctx.final and _module_read_recently(ctx, row):
        return
    # A rejected or stale field rule on a fixed column (CRM-Q7a): one full read
    # writes the fixed map's value again. It stamps nothing and deletes
    # nothing, like the CRM-Q5 lead read below.
    rule_wanted = not generic and not parent_only and entity in ctx.rule_rereads
    # The full read that the label check asks for (task #1096).
    label_wanted = not generic and not parent_only and entity in ctx.label_rereads
    if (
        row.initial_done_at is not None and saved.get("offset_paged") and not walking
        and not rereading and not rule_wanted and not label_wanted
        and not (generic and saved.get("in_progress"))
    ):
        return
    stamping = walking or row.initial_done_at is None
    resumed = (
        bool(saved.get("in_progress")) and (bool(saved.get("walk_start")) or not stamping)
        and not _weekly_read_stopped(saved, generic, rereading)
    )
    if (
        resumed and ctx.final and row.initial_done_at is not None
        and (rereading or (walking and saved.get("offset_paged")))
    ):
        # CRM-Z10b round 4: a read by offset that stopped (a module's re-read,
        # or a core entity's walk) goes on from its saved page in a normal
        # run. An edit on an earlier page would then miss the final sync, so
        # the final sync reads from page 1 again.
        resumed = False
    # The module was off and is asked again (CRM-Q15). When this read ENDS, its
    # children are read in full once, so their links fill in. A read that runs
    # over several runs carries the mark in its cursor, and queues only at its
    # last page: a child read before that would clear its entry too early.
    recovering = not generic and not parent_only and (
        bool(saved.get("unavailable")) or bool(saved.get("held_skipped"))
        or (resumed and bool(saved.get("recovering")))
    )
    # A full read for a rule starts fresh, or goes on with its own mark. A
    # read that was already under way when the rule changed does not count.
    rule_reread = (rule_wanted and not resumed) or (resumed and bool(saved.get("rule_reread")))
    label_reread = (label_wanted and not resumed) or (
        resumed and bool(saved.get(LABEL_REREAD_KEY))
    )
    backfill = (
        entity == "lead" and row.initial_done_at is not None
        and not saved.get("converted_both") and not resumed and not parent_only
    )
    # The check fired in this run, or in a run that stopped before the next
    # page of this read (task #1117, ``LABEL_RESTART_KEY``).
    label_restart = entity in ctx.label_fired or bool(saved.get(LABEL_RESTART_KEY))
    if resumed and label_restart and (rule_reread or label_reread):
        # Task #1096: the pages of this read used the old row names, and its
        # last page would clear the entity. So it starts over from page 1. It
        # still counts for each rule, and ``recovering`` keeps its mark.
        resumed, rule_reread, label_reread = False, rule_reread or rule_wanted, True
    # A label read moves ``status_id`` and changes no contact role, so it queues
    # a role call only for a deal that changed. A read for a rule, a walk and a
    # read after a hold still queue each deal (task #1096).
    label_only = label_reread and not (rule_reread or stamping or recovering)
    role_floor = row.last_pulled_at
    hidden = bool(saved.get("offset_paged")) if resumed else False
    walk_start = ctx.started
    walk_count = 0
    known: int | None = None
    if resumed and stamping:
        walk_start = _parse(saved.get("walk_start")) or ctx.started
        walk_count = int(saved.get("walk_count") or 0)
        known = saved.get("walk_known")
    elif walking:
        known = await _safe_count(ctx, entity)
    prev_walk = _parse(saved.get("prev_walk_start"))
    ctx.stamp = walk_start if stamping else None
    failed_map: dict[str, list[Any]] = {
        str(k): list(v) for k, v in (saved.get("failed") or {}).items()
    }
    if not stamping and not resumed and failed_map:
        try:
            failed_map = await _retry_page(ctx, entity, failed_map)
        except SourceError as exc:
            # The retry is the first read of this run, so it meets a module
            # that was turned off first (CRM-Q15).
            if not _skip_module(entity, exc):
                raise
            await _module_read_failed(ctx, entity, row, _unavailable_reason(exc), weekly=weekly)
            return
    if resumed:
        cursor = cursor_from(saved)
        newest = _parse(saved.get("max_modified"))
        newest_ids = set(saved.get("watermark_ids") or ())
    else:
        since = (
            None if walking or backfill or rereading or rule_reread or label_reread
            else row.last_pulled_at
        )
        ids = tuple(saved.get("watermark_ids") or ()) if since is not None else ()
        cursor = SourceCursor(since=since, seen_ids=ids)
        newest = since
        newest_ids = set(ids)
    first_pass = row.initial_done_at is None and not resumed
    # Leads were read without ``converted=both`` before CRM-Q5, and an incremental
    # read never returns a lead that did not change. So the first read of a lead
    # cursor made earlier is a full read, once (CRM-Q5). It does not stamp and
    # it deletes nothing.
    marks: dict[str, Any] = {"converted_both": True} if entity == "lead" else {}
    if rereading:
        # Kept in the cursor while the full re-read runs, so a stop at the
        # reserve resumes it as a re-read (CRM-Q6a).
        marks["reread"] = True
    # The mark of a full read for a field rule (CRM-Q7a). It is kept only while
    # the read runs, so a stop resumes it as that read.
    progress_marks: dict[str, Any] = {**marks, "rule_reread": True} if rule_reread else marks
    if label_reread:
        progress_marks = {**progress_marks, LABEL_REREAD_KEY: True}
    if recovering:
        progress_marks = {**progress_marks, "recovering": True}
    # CRM-Q24: a full read lists every record, not the changes since a cursor.
    # Its last page writes ``short_by``, and for an activity entity the drops
    # of the whole read. A read over several runs carries its mark.
    full = (
        stamping or rereading or rule_reread or label_reread or backfill
        or (resumed and bool(saved.get(FULL_READ_KEY)))
    )
    if full:
        progress_marks = {**progress_marks, FULL_READ_KEY: True}
    tally_drops = full and entity in ACTIVITY_TYPES
    read_drops = _drops_of(saved.get(READ_DROPS_KEY)) if (resumed and tally_drops) else {}
    table = MODULE_TABLE if generic else _table(entity)
    seen = _seen_walk(ctx, row, saved, weekly, resumed)
    pages_here = 0
    try:
        if not resumed and not await _start_seen_walk(ctx, entity, seen):
            return
        while True:
            if generic and _budget_low(ctx, MODULES_RESERVE):
                # The cursor of the last page is saved, so the next run goes
                # on from it (CRM-Q6a).
                _log.info("crm.sync.module_paused entity=%s reason=reserve", entity)
                return
            try:
                page = await ctx.call(lambda s, c=cursor: s.list_changed(entity, c))
            except (SourceScopeError, SourceError) as exc:
                if _tie_too_wide(exc):
                    # CRM-Q24: a tie wider than the provider pages by offset.
                    # The read must not end as done, so the cursor stays as
                    # the last page saved it, and no ``initial_done_at`` moves.
                    ctx.bump(entity, "failed")
                    ctx.flag(entity, TIE_TOO_WIDE_CODE)
                    _log.warning("crm.sync.tie_too_wide entity=%s", entity)
                    if weekly:
                        await _module_read_failed(ctx, entity, row, None, weekly=True)
                    return
                # An optional module that cannot be read for ANY reason that is
                # not a dead token, a spent budget or a throttle is skipped. So
                # is any module that the account refuses (CRM-Q15).
                if not _skip_module(entity, exc):
                    raise
                await _module_read_failed(
                    ctx, entity, row, _unavailable_reason(exc), weekly=weekly,
                )
                return
            if page.records and ctx.owners is None:
                await ctx.load_owners()
            for record in page.records:
                stamp = _parse(record.fields.get("Modified_Time"))
                if stamp is None:
                    hidden = True
                    continue
                if newest is None or stamp > newest:
                    newest, newest_ids = stamp, {record.ext_id}
                elif stamp == newest:
                    newest_ids.add(record.ext_id)
            walk_count += len(page.records)
            last_page = page.next_cursor is None
            pages_here += 1
            gone: frozenset[str] | None = None
            if last_page:
                # Task 4254: before a walk deletes, Zoho says which of the
                # missed records it still holds. No session is open here.
                listed = set(failed_map) | {r.ext_id for r in page.records}
                control = min((r.ext_id for r in page.records), default=None)
                pauses = _whole((row.state or {}).get(SEEN_PAUSES_KEY)) or 0
                if walking:
                    gone = await _confirmed_gone(
                        ctx, entity, table, prev_walk, walk_count, known, listed, control,
                    )
                elif not hidden and _seen_walk_may_strike(ctx, entity, seen):
                    try:
                        gone = await _confirmed_gone(
                            ctx, entity, table, seen.prev,
                            seen.count + len(page.records), seen.known, listed, control,
                            may_pause=pages_here > 1 or pauses < SEEN_MAX_PAUSES,
                        )
                    except _CheckPaused:
                        # The last page did not land, so the next run reads it
                        # again and then asks Zoho. A run that landed no page
                        # made no progress, so its pause counts (task 6467).
                        _log.info("crm.sync.module_paused entity=%s reason=reserve", entity)
                        if pages_here == 1:
                            await _count_check_pause(ctx, row, pauses + 1)
                        return
            async with ctx.page() as db:
                drops_before = dict(ctx.counts.get(ACTIVITY_DROPS_KEY) or {})
                landed, bad = await _apply_records(ctx, db, entity, page.records)
                await _mark_seen(ctx, db, entity, page.records, seen)
                if tally_drops:
                    _add_page_drops(
                        read_drops, drops_before, ctx.counts.get(ACTIVITY_DROPS_KEY) or {},
                    )
                failed_map = _merge_failed(failed_map, landed, bad)
                if entity == "deal" and landed:
                    roles = (
                        _changed_ids(page.records, landed, role_floor)
                        if label_only else landed
                    )
                    if roles:
                        await _queue_roles(ctx, db, roles)
                if not last_page and page.next_cursor is not None:
                    extra: dict[str, Any] = {}
                    if stamping:
                        extra = {
                            "walk_start": _iso(walk_start), "walk_count": walk_count,
                            "walk_known": known,
                        }
                    state = cursor_state(
                        page.next_cursor,
                        max_modified=_iso(newest),
                        watermark_ids=sorted(newest_ids),
                        offset_paged=hidden,
                        failed=failed_map,
                        retry_from=_iso(_pin(failed_map)),
                        prev_walk_start=_iso(prev_walk),
                        **progress_marks,
                        **extra,
                        **seen.progress(),
                        **_recover_state(ctx, entity),
                        # CRM-Q24: the short read of the last full read stays
                        # until the next one ends, and the drops so far ride.
                        **_kept_short_by(saved),
                        **({READ_DROPS_KEY: dict(read_drops)} if tally_drops else {}),
                    )
                    row = CursorRow(
                        module, row.last_pulled_at, state, row.initial_done_at,
                        row.last_reconciled_at,
                    )
                else:
                    complete_at = _now()
                    # A walk of nothing says nothing about the paging mode.
                    final_hidden = hidden if walk_count else bool(saved.get("offset_paged"))
                    next_prev = prev_walk
                    if walking:
                        if await _drop_stale(
                            ctx, db, entity, table, prev_walk, walk_count, known,
                            set(failed_map), gone,
                        ):
                            next_prev = walk_start
                    elif stamping:
                        next_prev = walk_start
                    ended = await _end_seen_walk(
                        ctx, db, entity, seen, hidden or final_hidden, set(failed_map),
                        gone, complete_at,
                    )
                    mark = None if final_hidden else _later(row.last_pulled_at, newest)
                    # CRM-Q24 item 5: the short read, after the walk's deletes.
                    short = (
                        await _short_by(ctx, db, entity, known, saved)
                        if full else _kept_short_by(saved)
                    )
                    if tally_drops:
                        # CRM-Q24 item 8: the drops of this whole full read.
                        await _save_read_drops(ctx, db, entity, read_drops)
                    row = CursorRow(
                        module,
                        mark,
                        {
                            "in_progress": False,
                            "offset_paged": final_hidden,
                            "watermark_ids": [] if final_hidden else sorted(newest_ids),
                            "failed": failed_map,
                            "retry_from": _iso(_pin(failed_map)),
                            "prev_walk_start": _iso(next_prev),
                            **ended.progress(),
                            **marks,
                            # The end of a read, for each entity: the hourly
                            # cadence of a generic module (CRM-Q6a), and the
                            # proof that phase 2 of the switch needs (CRM-Z10b
                            # round 4: a read ended in the final sync).
                            "checked_at": _iso(ctx.started),
                            # The kept activities of CRM-Q23b. Activities only.
                            **_recover_state(ctx, entity),
                            **short,
                        },
                        row.initial_done_at or complete_at,
                        # A generic first import that ran over several runs is
                        # still a full read, so it counts as the re-read too.
                        complete_at if (
                            walking or first_pass or rereading
                            or (generic and row.initial_done_at is None)
                        )
                        else row.last_reconciled_at,
                    )
                await _save_cursor(ctx, db, row, "ok" if last_page else "partial")
                if last_page and rule_reread:
                    await _rule_reread_done(ctx, db, entity)
                if last_page and label_reread:
                    await _save_label_rereads(ctx, db, ctx.label_rereads - {entity})
                if last_page and rereading:
                    await _module_label_read_done(ctx, db, entity)
                if last_page and recovering:
                    await _queue_dependents(ctx, db, entity)
            ctx.cursors[module] = row
            if last_page:
                break
            cursor = page.next_cursor  # type: ignore[assignment]
    finally:
        ctx.stamp = None


def _module_reread(ctx: _Ctx, entity: str, row: CursorRow) -> bool:
    """True when a generic module is due for its full re-read, or one that
    stopped at the reserve goes on. This is the one rule of that read.

    A module that hides ``Modified_Time`` pages by offset and has no cursor
    to move, so an incremental read cannot see a new record. It is read again
    in full once each :data:`RECONCILE_EVERY` (CRM-Q6a). Any other module
    follows :func:`_weekly_reread` (task 3869). The door skips each record
    that did not change, so a re-read that finds nothing new writes nothing.
    It deletes nothing.

    A read that is in progress goes on as the read that it is. So a stopped
    incremental read never turns into a second, full read, and a stopped full
    read never starts again from page 1 (outside the final sync). A stopped
    weekly read goes on only while its gates hold (:func:`_weekly_allowed`).
    With the flag off or the key held, :func:`_weekly_read_stopped` ends it,
    and the read of changes goes on from the cursor. A stopped read of an
    offset-paged module goes on as before.
    """
    state = row.state or {}
    if state.get("in_progress"):
        if not state.get("reread"):
            return False
        return bool(state.get("offset_paged")) or _weekly_allowed(ctx, entity)
    if row.initial_done_at is None:
        return False
    if not state.get("offset_paged"):
        return _weekly_reread(ctx, entity, row)
    done = row.last_reconciled_at
    return done is None or ctx.started - done >= RECONCILE_EVERY


def _weekly_reread(ctx: _Ctx, entity: str, row: CursorRow) -> bool:
    """True when a generic module that a cursor reads is due for a full read
    (task 3869, ``crm_platform.md`` §18.7, CRM-Q6a).

    Only for an org on ``CRM_MODULE_REREAD_ORGS``. Off the list, such a module
    reads its changes only, as before. A held key (CRM-Q16) is never read in
    full here, also in an "on its own" run that names it. The read is due
    when the last full read ended :data:`MODULE_REREAD_EVERY` ago or more
    (``last_reconciled_at``, which the first import and each full read set),
    or when the drift check of discovery put the module on the label list
    (:func:`_check_label_drift`). The read uses the full-read path of
    :func:`_changed_pass`, so the reserve and the budget stop it page by
    page, and the next run goes on from its cursor. A failed read goes on at
    its page, and :data:`REREAD_MAX_FAILURES` failures end it
    (:func:`_module_read_failed`).
    """
    if not _weekly_allowed(ctx, entity):
        return False
    if entity in ctx.label_rereads:
        return True
    done = row.last_reconciled_at
    return done is None or ctx.started - done >= MODULE_REREAD_EVERY


def _weekly_allowed(ctx: _Ctx, entity: str) -> bool:
    """The gates of a weekly read (task 3869): the org is on
    ``CRM_MODULE_REREAD_ORGS``, and the key is not held (CRM-Q16)."""
    return count_key(entity) not in ctx.held and flags.module_reread_allowed(ctx.org)


def _is_weekly(saved: dict[str, Any], generic: bool, rereading: bool) -> bool:
    """True when this read of a generic module is a weekly full read (task
    3869): a full read of a module that a cursor reads, not by offset. Before
    task 3869 no such read existed, so its failure rule is new and the rule of
    every other read stays."""
    return generic and rereading and not saved.get("offset_paged")


def _weekly_read_stopped(saved: dict[str, Any], generic: bool, rereading: bool) -> bool:
    """True when a stopped weekly read may not go on (task 3869, review F5).
    The flag went off or the key is held, so :func:`_module_reread` said no.
    The read does not resume: the read of changes goes on from the cursor,
    and the next page writes a state with no ``reread`` mark."""
    return (
        generic and not rereading and bool(saved.get("in_progress"))
        and bool(saved.get("reread")) and not saved.get("offset_paged")
    )


def _final_reread(ctx: _Ctx, row: CursorRow) -> bool:
    """True when the final sync of the switch (CRM-Z10b) must read an
    offset-paged module in full: it has no cursor to move, so only a full
    read sees its changes. This costs about one full read of the module.
    A read of it that stopped starts again from page 1 (round 4)."""
    state = row.state or {}
    return (
        ctx.final and row.initial_done_at is not None and bool(state.get("offset_paged"))
    )


def _module_read_recently(ctx: _Ctx, row: CursorRow) -> bool:
    """True when a generic module read its changed list less than
    :data:`MODULE_READ_EVERY` ago (CRM-Q6a). A module whose first import is not
    done, or that stopped mid-read at the reserve, reads on every run."""
    state = row.state or {}
    if row.initial_done_at is None or state.get("in_progress") or state.get("unavailable"):
        return False
    checked = _parse(state.get("checked_at"))
    return checked is not None and ctx.started - checked < MODULE_READ_EVERY


def _unavailable_now(ctx: _Ctx, entity: str) -> bool:
    """True when the module was found unavailable less than an hour ago.

    The run then reads nothing and counts the module as unavailable. After the
    hour it asks once more, so a reconnect that grants the scope heals the sync.

    An "on its own" run that names the key asks at once (CRM-Q17b item 8).
    That is "Check again" on Sync health: the admin turned the module on in
    Zoho, and an hour of waiting would read as a broken button.
    """
    state = _row(ctx, changed_module(entity)).state or {}
    if not state.get("unavailable"):
        return False
    if ctx.only is not None and count_key(entity) in ctx.only:
        return False
    checked = _parse(state.get("checked_at"))
    if checked is not None and ctx.started - checked >= UNAVAILABLE_RETRY:
        return False
    _count_unavailable(ctx, entity, str(state.get("reason") or "scope"))
    return True


def _skip_held(ctx: _Ctx, entity: str) -> bool:
    """True when this run must not read ``entity`` (CRM-Q16).

    An "on its own" run reads its keys and nothing else, and it counts nothing
    under the others. A normal run skips a held key and counts ``held: 1``.
    """
    key = count_key(entity)
    if ctx.only is not None:
        return key not in ctx.only
    if key in ctx.held:
        if _module(entity):
            ctx.module_step(entity, "seen", 0)  # makes the key
        ctx.counts.setdefault(key, {})["held"] = 1
        return True
    return False


async def _mark_held_skipped(ctx: _Ctx, entity: str, row: CursorRow) -> None:
    """Record that a hold skipped this parent (CRM-Q16). The next read of it
    re-reads its dependents, through ``recovering``. Every other key of the
    state stays, so a stopped walk resumes as it was."""
    marked = CursorRow(
        changed_module(entity), row.last_pulled_at,
        {**(row.state or {}), "held_skipped": True},
        row.initial_done_at, row.last_reconciled_at,
    )
    async with ctx.page() as db:
        await _save_cursor(ctx, db, marked, "held")
    ctx.cursors[changed_module(entity)] = marked


def _done_at_start(ctx: _Ctx, entity: str) -> bool:
    """True when the first import of ``entity`` was done when this run began."""
    row = ctx.handle.cursors.get(changed_module(entity))
    return row is not None and row.initial_done_at is not None


def _parent_of_only(ctx: _Ctx, entity: str) -> bool:
    """True when ``entity`` is an unheld parent of a key of this "on its own"
    run, and not a key of the run itself. Its CHANGES are read too, so a child
    of a parent made since the last normal run gets its link and is not
    dropped (review P2). Nothing else of the parent runs: no walk, no first
    import, no re-read, no deleted list and no deal roles (review round 3)."""
    if ctx.only is None or count_key(entity) in ctx.only or count_key(entity) in ctx.held:
        return False
    return any(count_key(c) in ctx.only for c in DEPENDENTS.get(entity, ()))


def _entities_of(key: str) -> tuple[str, ...]:
    """The entities that one count key covers."""
    if key.startswith(holds.MODULE_PREFIX):
        return (key,)
    return tuple(e for e in ENTITY_ORDER if count_key(e) == key)


async def _auto_hold(ctx: _Ctx, counts: dict[str, int]) -> None:
    """Hold each large key whose first import is not done (CRM-Q16).

    It runs before the first record read of the key. A key that has an entry
    already (an admin turned it on, or it is held) is left alone, and so is
    the key of an "on its own" run. The write and the run see the same map.
    """
    for key, count in counts.items():
        if not holds.is_large(count) or key in ctx.holds:
            continue
        if ctx.only is not None and key in ctx.only:
            continue
        entities = _entities_of(key)
        if not entities or all(
            _row(ctx, changed_module(e)).initial_done_at is not None for e in entities
        ):
            continue
        async with ctx.page() as db:
            written = await holds.write(
                db, ctx.org, key, held=True, by=holds.BY_AUTO, count=int(count),
                only_new=True,
            )
            if written is None:
                # No settings row, or an admin wrote the key since the run
                # began. Their entry wins: read it and go on.
                ctx.holds = await holds.read(db, ctx.org)
                ctx.held = holds.held_keys(ctx.holds)
                continue
        ctx.holds = written
        ctx.held = holds.held_keys(written)
        _log.warning("crm.sync.module_held key=%s count=%s by=auto", key, count)


def _count_unavailable(ctx: _Ctx, entity: str, reason: str = "scope") -> None:
    """Set ``unavailable`` under the count key of the module.

    An optional module has a step key of its own. A core module reports under
    its slug (CRM-Q15). ``hidden`` is set beside it when the account refuses
    the module, so the health card can say "turned off in Zoho" and not
    "connect again", which would not help.
    """
    if entity == "task":
        key = "tasks"
    elif _module(entity):
        ctx.module_step(entity, "unavailable", 0)  # makes the key
        key = entity
    else:
        key = SLUGS[entity]
    ctx.counts[key]["unavailable"] = 1
    if reason == "hidden":
        ctx.counts[key]["hidden"] = 1


#: The cursor keys that a module keeps while it is unavailable (CRM-Q15), and
#: the kept activities of CRM-Q23b.
_KEPT_WHEN_UNAVAILABLE = frozenset({
    "failed", "retry_from", "converted_both", recovery.KEY, recovery.OVERFLOW_KEY,
    recovery.OVERFLOW_MODULES_KEY, recovery.TRIES_KEY, recovery.PAUSE_KEY,
})


async def _mark_unavailable(
    ctx: _Ctx, entity: str, row: CursorRow, reason: str = "scope",
) -> None:
    """Record that the connection cannot read ``entity``, and go on.

    The row is marked done, so a module that never reads does not hold the
    plan at ``import`` for ever. The error text is not kept, only the fact and
    its reason. It deletes nothing: the rows that a core module mirrored
    before it was turned off stay, and no reconcile runs while it is off.

    It keeps the records still to retry and the CRM-Q5 lead mark, so a module
    that comes back loses neither. It drops the walk marks on purpose: with no
    ``prev_walk_start``, the first walk after the module comes back cannot
    delete a row.
    """
    now = _now()
    # Task 3864: log the CHANGE only. A module that stays hidden is marked on
    # every pass (637 lines in 3 days); the saved cursor says it was already.
    was = row.state or {}
    if not (was.get("unavailable") and was.get("reason") == reason):
        _log.warning("crm.sync.module_unavailable entity=%s reason=%s", entity, reason)
    kept = {k: v for k, v in (row.state or {}).items() if k in _KEPT_WHEN_UNAVAILABLE}
    if entity in ctx.recover:
        # A page of this pass may have changed the list since the cursor.
        kept.update(_recover_state(ctx, entity))
    marked = CursorRow(
        changed_module(entity), row.last_pulled_at,
        {
            **kept,
            "in_progress": False, "unavailable": True, "reason": reason,
            "checked_at": _iso(now),
        },
        row.initial_done_at or now, row.last_reconciled_at,
    )
    async with ctx.page() as db:
        _count_unavailable(ctx, entity, reason)
        await _save_cursor(ctx, db, marked, "unavailable")
    ctx.cursors[changed_module(entity)] = marked


async def _module_read_failed(
    ctx: _Ctx, entity: str, row: CursorRow, reason: str | None, *, weekly: bool,
) -> None:
    """A read of a generic module failed with an error that is not fatal.

    ``reason`` is the reason of :func:`_mark_unavailable`. ``None`` is a tie
    that is too wide (:data:`TIE_TOO_WIDE_CODE`), which marks nothing.

    Every read that is not a weekly read keeps the rule of before: the module
    is marked unavailable for :data:`UNAVAILABLE_RETRY`.

    A weekly read (task 3869, review F1) keeps its place. *row* is the cursor
    of the last page that landed, so the read goes on at the page that
    failed, with its ``reread`` mark, and it does not start again from page
    1. A reason also marks the module unavailable, so the next try waits for
    :data:`UNAVAILABLE_RETRY`. The count of failures in a row is in the state
    (:data:`REREAD_FAILURES_KEY`). At :data:`REREAD_MAX_FAILURES` the read
    ends: the progress goes, ``last_reconciled_at`` becomes now, so the
    module is not due for :data:`MODULE_REREAD_EVERY`, and it leaves the
    label list. The read of changes then goes on from the cursor.
    """
    if not weekly:
        if reason is not None:
            await _mark_unavailable(ctx, entity, row, reason)
        return
    state = dict(row.state or {})
    failures = (_whole(state.get(REREAD_FAILURES_KEY)) or 0) + 1
    if failures >= REREAD_MAX_FAILURES:
        await _end_weekly_read(ctx, entity, row, reason, failures)
        return
    state[REREAD_FAILURES_KEY] = failures
    if reason is not None:
        state.update({"unavailable": True, "reason": reason, "checked_at": _iso(_now())})
    paused = CursorRow(
        row.module, row.last_pulled_at, state, row.initial_done_at, row.last_reconciled_at,
    )
    _log.warning("crm.sync.module_reread_failed entity=%s failures=%s", entity, failures)
    async with ctx.page() as db:
        if reason is not None:
            _count_unavailable(ctx, entity, reason)
        await _save_cursor(ctx, db, paused, "unavailable" if reason else "partial")
    ctx.cursors[row.module] = paused


async def _end_weekly_read(
    ctx: _Ctx, entity: str, row: CursorRow, reason: str | None, failures: int,
) -> None:
    """End a weekly read that failed :data:`REREAD_MAX_FAILURES` times in a row
    (task 3869, review F1). One log line. The cursor of the changes stays."""
    _log.warning("crm.sync.module_reread_ended entity=%s failures=%s", entity, failures)
    state = row.state or {}
    ended = CursorRow(
        row.module, row.last_pulled_at,
        {
            "in_progress": False, "offset_paged": False, "watermark_ids": [],
            "failed": state.get("failed") or {}, "retry_from": state.get("retry_from"),
            "checked_at": _iso(ctx.started), **_kept_short_by(state),
        },
        row.initial_done_at, _now(),
    )
    if reason is not None:
        await _mark_unavailable(ctx, entity, ended, reason)
        async with ctx.page() as db:
            await _module_label_read_done(ctx, db, entity)
        return
    async with ctx.page() as db:
        await _save_cursor(ctx, db, ended, "partial")
        await _module_label_read_done(ctx, db, entity)
    ctx.cursors[row.module] = ended


async def _drop_stale(
    ctx: _Ctx, db: Any, entity: str, table: str, prev_walk: datetime | None,
    walked: int, known: int | None, failed_ids: set[str], gone: frozenset[str] | None,
) -> bool:
    """Delete the rows that two complete walks in a row did not read (reconcile).

    The delete cannot be undone, so it refuses when the walk may be short:

    * ``count_unknown``: the provider count is not known, so nothing proves
      that the walk read everything;
    * ``empty_walk``: the walk read nothing while rows exist here;
    * ``short_walk``: the walk read fewer records than the provider counts;
    * ``large_delete``: the delete is more than 20 % of more than 10 local
      rows, or that many rows are stale and Zoho did not say which it holds;
    * ``unconfirmed``: Zoho did not say which stale records it still holds.

    Task 6467: the 20 % counts the rows that Zoho confirms gone. A record that
    Zoho still holds is never deleted, so it does not count.

    ``gone`` is the answer of :func:`_confirmed_gone` (task 4254): the ids that
    Zoho no longer holds, or None with no answer. Only an id in it is deleted.
    So a stale row whose record Zoho still holds stays, and a stale row that
    nobody asked about stays too.

    Offset paging can skip a row when the provider changes under the walk, so a
    row goes only when its stamp is older than the start of the previous complete
    walk. A refusal keeps the rows and their stamps, logs ``reconcile_refused``
    with the figures and counts in ``refused``. It also flags the entity:
    :data:`WALK_SHORT_FLAG` when the walk read fewer records than Zoho holds,
    else :data:`DELETE_KEPT_FLAG` (CRM-Z10b round 6). It returns False for a refusal,
    and the caller then keeps its old previous-walk time. A record that failed
    to write is never deleted.

    Task 3870: the delete walk of a generic module uses this same rule, with
    ``table`` :data:`MODULE_TABLE`. :func:`_walk_scope` then reads the rows of
    that one module, and :func:`_delete_stale` deletes through the door of the
    deleted list. A module key keeps no ``refused`` count, so the flag is the
    mark of a refusal there.
    """
    base, params = _walk_scope(ctx, entity, table)
    local = int((await db.execute(text(f"SELECT count(*) AS n {base}"), params)).scalar() or 0)
    stale = await _stale_ids(db, base, params, prev_walk, failed_ids)
    drop = [ext_id for ext_id in stale if ext_id in (gone or ())]
    reason = _refuse_reason(local, walked, known, len(drop))
    if reason is None and stale and gone is None:
        reason = "large_delete" if _too_many(local, len(stale)) else "unconfirmed"
    if reason:
        ctx.bump(entity, "refused")
        # CRM-Z10b round 6: the causes count apart. A walk that read fewer
        # records than Zoho holds is not a complete read, and the switch
        # waits for it. A refusal after a complete read only kept rows.
        # Task 3870: the walk of a generic module rides a read whose last page
        # landed, and its ``short_by`` already says when Zoho holds more. So
        # its refusal only kept rows, and the switch does not wait for it.
        short = table != MODULE_TABLE and _walk_short(local, walked, known)
        ctx.flag(entity, WALK_SHORT_FLAG if short else DELETE_KEPT_FLAG)
        _log.warning(
            "crm.sync.reconcile_refused entity=%s reason=%s walked=%s known=%s "
            "local=%s stale=%s", entity, reason, walked, known, local, len(stale),
        )
        return False
    if len(drop) < len(stale):
        _log.info(
            "crm.sync.walk_kept_held entity=%s kept=%s", entity, len(stale) - len(drop),
        )
    if drop:
        removed = await _delete_stale(ctx, db, entity, table, sorted(drop))
        ctx.bump(entity, "deleted", removed)
    return True


async def _stale_ids(
    db: Any, base: str, params: dict[str, Any], prev_walk: datetime | None,
    skip: set[str],
) -> list[str]:
    """The ids of the rows that no walk listed since ``prev_walk``, without
    ``skip``. ``base`` and ``params`` come from :func:`_walk_scope`."""
    if prev_walk is None:
        return []
    rows = (await db.execute(
        text(f"SELECT ext_id {base} AND ((ext_seen_at IS NULL AND created_at < :prev) OR ext_seen_at < :prev)"),
        {**params, "prev": prev_walk},
    )).fetchall()
    return [str(r.ext_id) for r in rows if str(r.ext_id) not in skip]


def _too_many(local: int, rows: int) -> bool:
    """True when *rows* is more than :data:`REFUSE_FRACTION` of more than
    :data:`REFUSE_MIN_ROWS` local rows."""
    return local > REFUSE_MIN_ROWS and rows > REFUSE_FRACTION * local


def _refuse_reason(local: int, walked: int, known: int | None, drop: int) -> str | None:
    """Why a walk may not delete *drop* rows, by its counts alone
    (:func:`_drop_stale`)."""
    if known is None:
        return "count_unknown"
    if local and walked == 0:
        return "empty_walk"
    if walked < known:
        return "short_walk"
    if _too_many(local, drop):
        return "large_delete"
    return None


class _CheckPaused(Exception):
    """The check of :func:`_confirmed_gone` would spend the module reserve."""


async def _confirmed_gone(
    ctx: _Ctx, entity: str, table: str, prev_walk: datetime | None,
    walked: int, known: int | None, listed: set[str], control: str | None,
    *, may_pause: bool = False,
) -> frozenset[str] | None:
    """The missed records of a walk that Zoho no longer holds (task 4254).

    Zoho's record list shows approved records only, by its documented default.
    So a Quote that goes back into approval leaves the list, and two walks miss
    a record that still exists. This function runs before the last page lands.
    It reads each stale id with ``any_state``, :data:`IDS_PER_CALL` in one call
    of 1 credit, and an id that Zoho returns is not gone. It writes nothing, so
    an unapproved record never enters the mirror here.

    None means "no answer", and :func:`_drop_stale` then refuses. That is the
    result when the counts of the walk refuse in any case (no call is made),
    when the budget is too low, and when Zoho refuses the read. A dead token, a
    throttle and a stop go up, as in :func:`_safe_count`: the last page did not
    land, and the next run reads it again.

    The check of a generic module never spends :data:`MODULES_RESERVE`. With
    ``may_pause`` it then raises :class:`_CheckPaused`, so the walk goes on in
    the next run. Without it the walk refuses. The caller gives it when this
    run read an earlier page of the walk, and else at most
    :data:`SEEN_MAX_PAUSES` times (task 6467), so a walk never waits for ever.

    Task 6467: with more than 20 % of the rows stale, the old code refused and
    never asked. Now it asks under three more rules, and each one refuses:

    * the check needs more than :data:`WALK_CHECK_MAX_CALLS` calls. No call is
      made;
    * an answer lacks *control*, a record that Zoho listed on the last page of
      this walk. Each call asks for it too. So an empty or a cut answer never
      proves a record gone;
    * more than 20 % of the rows are gone. The calls stop there.
    """
    if prev_walk is None:
        return frozenset()
    base, params = _walk_scope(ctx, entity, table)
    async with ctx.page() as db:
        local = int(
            (await db.execute(text(f"SELECT count(*) AS n {base}"), params)).scalar() or 0
        )
        stale = sorted(await _stale_ids(db, base, params, prev_walk, listed))
    if _refuse_reason(local, walked, known, 0) is not None:
        return None
    large = _too_many(local, len(stale))
    if large and control is None:
        return None
    extra = [control] if large and control is not None else []
    size = IDS_PER_CALL - len(extra)
    chunks = [stale[i:i + size] for i in range(0, len(stale), size)]
    if large and len(chunks) > WALK_CHECK_MAX_CALLS:
        return None
    if chunks and _module(entity) and _budget_low(ctx, MODULES_RESERVE + len(chunks) - 1):
        if may_pause:
            raise _CheckPaused
        _log.warning("crm.sync.walk_unconfirmed entity=%s error=reserve", entity)
        return None
    gone: set[str] = set()
    for chunk in chunks:
        try:
            records = await ctx.call(
                lambda s, c=(*chunk, *extra): s.list_by_ids(entity, c, any_state=True),
            )
        except (NotConnected, Stopped, ModeChanged):
            raise
        except SourceError as exc:
            if _fatal(exc) and not isinstance(exc, BudgetExhausted):
                raise
            _log.warning(
                "crm.sync.walk_unconfirmed entity=%s error=%s", entity, error_code(exc),
            )
            return None
        held = {r.ext_id for r in records}
        if not held.issuperset(extra):
            _log.warning("crm.sync.walk_unconfirmed entity=%s error=control_missing", entity)
            return None
        gone.update(ext_id for ext_id in chunk if ext_id not in held)
        if large and _too_many(local, len(gone)):
            return None
    return frozenset(gone)


async def _count_check_pause(ctx: _Ctx, row: CursorRow, pauses: int) -> None:
    """Keep the count of :data:`SEEN_PAUSES_KEY` in the cursor (task 6467).
    Every other key stays, so the next run reads the same page again."""
    paused = CursorRow(
        row.module, row.last_pulled_at, {**(row.state or {}), SEEN_PAUSES_KEY: pauses},
        row.initial_done_at, row.last_reconciled_at,
    )
    async with ctx.page() as db:
        await _save_cursor(ctx, db, paused, "partial")
    ctx.cursors[row.module] = paused


def _walk_scope(ctx: _Ctx, entity: str, table: str) -> tuple[str, dict[str, Any]]:
    """The ``FROM`` clause and the parameters of the rows of one walk.

    Each names the org and the source. An activity entity adds its type, and a
    generic module adds its API name (task 3870), so a walk never counts or
    deletes a row of another type or module. ``table`` comes from the
    mapping or is :data:`MODULE_TABLE`, never from input.
    """
    params: dict[str, Any] = {"org": ctx.org, "src": EXT_SOURCE}
    clause = ""
    if table == "crm_activities":
        clause, params["type"] = " AND type = :type", ACTIVITY_TYPES[entity]
    elif table == MODULE_TABLE:
        clause, params["module"] = " AND module = :module", _module(entity) or ""
    base = (
        f"FROM {table} WHERE organization_id = CAST(:org AS uuid) "
        f"AND ext_source = :src{clause}"
    )
    return base, params


async def _delete_stale(
    ctx: _Ctx, db: Any, entity: str, table: str, ext_ids: list[str],
) -> int:
    """Delete the rows that a walk found stale, through the door of the table.

    A generic module (task 3870) uses the door of its deleted list,
    ``delete_module_records_from_source``, so its activities go by the same
    cascade as after a delete that Zoho listed. That statement names the org
    too. A core table uses ``delete_from_source``, as before.
    """
    api_name = _module(entity)
    if table == MODULE_TABLE and api_name is not None:
        return await delete_module_records_from_source(
            db, EXT_SOURCE, api_name, ext_ids, org=ctx.org,
        )
    return await delete_from_source(db, table, EXT_SOURCE, ext_ids)


@dataclass
class _SeenWalk:
    """The delete walk of a generic module (task 3870, ``crm_platform.md``
    §18.7). It rides the weekly full read of task 3869, so it reads no page of
    its own. It spends 1 credit, for the Zoho count at its start, and the credits
    of :func:`_confirmed_gone` before a delete (task 4254).

    Each page of the read stamps the rows that it lists with :attr:`start`
    (:func:`_mark_seen`). The last page runs :func:`_drop_stale` with
    :attr:`prev`, the start of the last complete walk, and :attr:`known`. A
    row that the two walks both missed is deleted, never a row that one walk
    missed.
    """

    #: The start of the walk, or None when this read is no walk.
    start: datetime | None
    #: The records that the walk listed so far, over each run of the read.
    count: int
    #: :data:`SEEN_PREV_KEY` of the cursor: the start of the last complete
    #: walk whose delete check passed.
    prev: datetime | None
    #: The Zoho count that the walk read at its start (:func:`_start_seen_walk`),
    #: or None. None makes the walk refuse at its end (``count_unknown``).
    known: int | None = None
    #: :data:`SEEN_PREV_END_KEY` of the cursor: the end of the walk of
    #: :attr:`prev` (task 4254).
    prev_end: datetime | None = None

    def progress(self) -> dict[str, Any]:
        """The keys of the walk in a cursor state. A read that is no walk
        keeps only ``seen_prev`` and its end, so the strikes stay as they are."""
        state: dict[str, Any] = {}
        if self.prev is not None:
            state[SEEN_PREV_KEY] = _iso(self.prev)
            if self.prev_end is not None:
                state[SEEN_PREV_END_KEY] = _iso(self.prev_end)
        if self.start is not None:
            state[SEEN_START_KEY] = _iso(self.start)
            state[SEEN_COUNT_KEY] = self.count
            state[SEEN_KNOWN_KEY] = self.known
        return state


def _seen_walk(
    ctx: _Ctx, row: CursorRow, saved: dict[str, Any], weekly: bool, resumed: bool,
) -> _SeenWalk:
    """The walk of this read of a generic module (task 3870).

    Only a weekly read (:func:`_is_weekly`) is a walk: the flag
    ``CRM_MODULE_REREAD_ORGS`` holds the org, the key is not held, the
    module is not read by offset, and its first import is done. Any other
    read (a read of changes, a first import, the 24 h read by offset) marks
    nothing and deletes nothing. A walk that goes on takes its start, its
    listed records and its start count from the cursor. A weekly read from
    before task 3870 has no start there, because it stamped none of its pages,
    so it is no walk. A cursor with a start and no ``seen_known`` gives None,
    so the walk refuses (fail closed).

    A cursor from before task 4254 has a ``seen_prev`` and no end of it. The
    end is then ``last_reconciled_at``, the end of the last full read. That is
    the end of the last passing walk or a later time, so it can only delay a
    strike. The next page writes it as ``seen_prev_end``.
    """
    prev = _parse(saved.get(SEEN_PREV_KEY))
    prev_end = _parse(saved.get(SEEN_PREV_END_KEY)) or row.last_reconciled_at
    if not weekly or row.initial_done_at is None or saved.get("offset_paged"):
        return _SeenWalk(None, 0, prev, prev_end=prev_end)
    if not resumed:
        return _SeenWalk(ctx.started, 0, prev, prev_end=prev_end)
    start = _parse(saved.get(SEEN_START_KEY))
    if start is None:
        return _SeenWalk(None, 0, prev, prev_end=prev_end)
    return _SeenWalk(
        start, _whole(saved.get(SEEN_COUNT_KEY)) or 0, prev,
        _whole(saved.get(SEEN_KNOWN_KEY)), prev_end,
    )


def _seen_walk_may_strike(ctx: _Ctx, entity: str, seen: _SeenWalk) -> bool:
    """True when the end of this walk may run :func:`_drop_stale` (task 3870).
    Both :func:`_start_seen_walk` and :func:`_end_seen_walk` ask it, so a walk
    counts only when its end can use the count.

    The final sync of the switch (CRM-Z10b) deletes nothing: no read of Zoho
    follows the switch, so a wrong delete there could never heal. A gate that
    closed during the run deletes nothing. A walk that started less than
    :data:`MODULE_WALK_GAP` after the END of the last passing walk is no second
    strike (task 4254). The reserve can pace one walk over days, so its start
    says nothing about how fresh its last look was. With a ``seen_prev`` whose
    end is not known, the walk is no strike.
    """
    if seen.start is None or ctx.final or not _weekly_allowed(ctx, entity):
        return False
    if seen.prev is None:
        return True
    return seen.prev_end is not None and seen.start - seen.prev_end >= MODULE_WALK_GAP


async def _start_seen_walk(ctx: _Ctx, entity: str, seen: _SeenWalk) -> bool:
    """The start of a walk (task 3870): read its own Zoho count, as the core
    walk does with :func:`_safe_count`. False: the read does not start now.

    A walk that cannot strike (:func:`_seen_walk_may_strike`) counts nothing.
    The count is 1 credit, and a walk needs its first page after it. So with
    1 credit or less above :data:`MODULES_RESERVE`, by the run's own budget or
    by the count that Zoho reports above its floor, the read does not start:
    no count and no page, and the cursor stays as it was. A later run starts
    the walk, and counts at that start. A walk is never given an old count.
    A failed count is None, the read goes on, and its end refuses with
    ``count_unknown``. :attr:`_SeenWalk.known` keeps the count in the cursor,
    so a walk over several runs keeps the count of its start.

    No credit is held here for the check at Zoho, because the start does not
    know whether a record will be missing. A walk that then lacks the credit
    waits for a later run (:data:`SEEN_PAUSES_KEY`, task 6467).
    """
    if not _seen_walk_may_strike(ctx, entity, seen):
        return True
    if _budget_low(ctx, MODULES_RESERVE + 1):
        _log.info("crm.sync.module_paused entity=%s reason=reserve", entity)
        return False
    seen.known = await _safe_count(ctx, entity)
    if seen.known is None:
        _log.warning("crm.sync.module_walk_count_unknown entity=%s", entity)
    return True


async def _mark_seen(
    ctx: _Ctx, db: Any, entity: str, records: tuple[SourceRecord, ...], seen: _SeenWalk,
) -> None:
    """Stamp the rows that one page of a walk listed, in the transaction of
    the page (task 3870). Each listed record counts, also one whose write
    failed: Zoho holds it. A read that is no walk writes nothing."""
    if seen.start is None or not records:
        return
    seen.count += len(records)
    await mark_module_records_seen_from_source(
        db, EXT_SOURCE, _module(entity) or "", [r.ext_id for r in records], seen.start,
        org=ctx.org,
    )


async def _end_seen_walk(
    ctx: _Ctx, db: Any, entity: str, seen: _SeenWalk, hidden: bool, failed_ids: set[str],
    gone: frozenset[str] | None, ended_at: datetime,
) -> _SeenWalk:
    """The last page of a read of a generic module landed (task 3870).
    Returns the strikes that its cursor keeps: ``seen_prev`` and its end.
    A walk that passes ends at *ended_at* (task 4254).

    A read that is no walk keeps the strikes as they are. So does a walk that
    :func:`_seen_walk_may_strike` refuses, and a walk that met a record with
    no ``Modified_Time`` (offset paging can skip a row). Else
    :func:`_drop_stale` decides, with the count that the walk read at its
    start (:attr:`_SeenWalk.known`). An unknown count refuses there with
    ``count_unknown``. A refusal keeps the old ``seen_prev``. One log line
    names the module and the counts, never a record.
    """
    kept = _SeenWalk(None, 0, seen.prev, prev_end=seen.prev_end)
    if seen.start is None:
        return kept
    if hidden or not _seen_walk_may_strike(ctx, entity, seen):
        return kept
    before = _whole((ctx.counts.get(entity) or {}).get("deleted")) or 0
    if not await _drop_stale(
        ctx, db, entity, MODULE_TABLE, seen.prev, seen.count, seen.known, failed_ids,
        gone,
    ):
        return kept
    dropped = (_whole((ctx.counts.get(entity) or {}).get("deleted")) or 0) - before
    _log.info(
        "crm.sync.module_walk_done entity=%s walked=%s known=%s dropped=%s",
        entity, seen.count, seen.known, dropped,
    )
    return _SeenWalk(None, 0, seen.start, prev_end=ended_at)


def _walk_short(local: int, walked: int, known: int | None) -> bool:
    """True when a walk read fewer records than Zoho holds (CRM-Z10b round 6):
    it read none while rows exist here (``empty_walk``), or fewer than the
    count of Zoho (``short_walk``). With no count, an empty walk is short
    too. A ``count_unknown`` walk that read records, and a ``large_delete``,
    follow a complete read."""
    empty = bool(local) and walked == 0
    short = known is not None and walked < known
    return empty or short


async def _deleted_pass(ctx: _Ctx, entity: str) -> None:
    """Read the deleted list since the cursor, and delete those rows here."""
    module = deleted_module(entity)
    row = _row(ctx, module)
    saved = row.state
    if _skip_held(ctx, entity):
        return
    # A module the changed pass found unavailable has no deleted list to read.
    # Since CRM-Q15 that can be a core module too.
    if (_row(ctx, changed_module(entity)).state or {}).get("unavailable"):
        return
    generic = _module(entity)
    resumed = bool(saved and saved.get("in_progress"))
    checked = _parse((saved or {}).get("checked_at"))
    if (
        not resumed and checked is not None and entity not in ctx.reconcile
        and ctx.started - checked < DELETED_EVERY
    ):
        return
    if resumed and saved is not None:
        cursor = cursor_from(saved)
        window = _parse(saved.get("window_start")) or ctx.started - DELETED_MARGIN
    else:
        cursor = SourceCursor(since=row.last_pulled_at)
        window = ctx.started - DELETED_MARGIN
    table = MODULE_TABLE if generic else _table(entity)
    while True:
        if generic and _budget_low(ctx, MODULES_RESERVE):
            return
        try:
            page = await ctx.call(lambda s, c=cursor: s.list_deleted(entity, c))
        except SourceError as exc:
            if not _skip_module(entity, exc):
                raise
            if isinstance(exc, SourceModuleUnavailable):
                # The changed list read, and the deleted list alone is refused.
                # Say so on the card, so the missing deletes are not silent.
                _count_unavailable(ctx, entity, "hidden")
            _log.warning("crm.sync.module_unavailable entity=%s reason=deleted", entity)
            return
        last_page = page.next_cursor is None
        async with ctx.page() as db:
            gone = [r.ext_id for r in page.records]
            removed = await (
                delete_module_records_from_source(db, EXT_SOURCE, generic, gone)
                if generic else delete_from_source(db, table, EXT_SOURCE, gone)
            )
            ctx.bump(entity, "deleted", removed)
            if not last_page and page.next_cursor is not None:
                row = CursorRow(
                    module, row.last_pulled_at,
                    cursor_state(page.next_cursor, window_start=_iso(window)),
                    row.initial_done_at, row.last_reconciled_at,
                )
            else:
                row = CursorRow(
                    module, window,
                    {"in_progress": False, "checked_at": _iso(ctx.started)},
                    row.initial_done_at or _now(), row.last_reconciled_at,
                )
            await _save_cursor(ctx, db, row, "ok" if last_page else "partial")
        ctx.cursors[module] = row
        if last_page:
            break
        cursor = page.next_cursor  # type: ignore[assignment]


async def _start_deleted_windows(
    ctx: _Ctx, entities: tuple[str, ...] = ENTITY_ORDER,
) -> None:
    """On the first import, mark where the deleted lists start.

    An import mirrors what exists, so a delete before the import is nothing to
    undo. The window opens at the start of the import: a record deleted after
    this moment is read by the first incremental run. A generic module opens
    its window before its first read, in whatever run that is (CRM-Q6a).
    """
    missing = [e for e in entities if deleted_module(e) not in ctx.cursors]
    if not missing:
        return
    opened = ctx.started - DELETED_MARGIN
    async with ctx.page() as db:
        for entity in missing:
            module = deleted_module(entity)
            row = CursorRow(module, opened, {"in_progress": False}, None, None)
            await _save_cursor(ctx, db, row, "ok")
            ctx.cursors[module] = row


# ── Field definitions and the estimate ──────────────────────────────────────

#: ⚠️ CRM-C4a (D95, ``crm_platform.md`` §20.7 item 13): the conflict update
#: never touches a row that the field studio wrote (``source = 'metorite'``).
#: A Native field and a Zoho field can have the same key. The statement names
#: none of the seven studio columns, so a sync leaves them as they are.
#: Fence: ``tests/unit/test_crm_field_studio_r8.py``.
_FIELD_DEF_SQL = (
    "INSERT INTO crm_field_defs (entity, key, label, type, options, source, "
    "provider_api_name, position, visible, updated_at) VALUES (:entity, :key, "
    ":label, :type, CAST(:options AS jsonb), :source, :api_name, :position, "
    ":visible, now()) ON CONFLICT (organization_id, entity, key) DO UPDATE SET "
    "label = EXCLUDED.label, type = EXCLUDED.type, options = EXCLUDED.options, "
    "source = EXCLUDED.source, provider_api_name = EXCLUDED.provider_api_name, "
    "position = EXCLUDED.position, visible = EXCLUDED.visible, updated_at = now() "
    "WHERE crm_field_defs.source IS DISTINCT FROM 'metorite'"
)


async def _field_defs(
    ctx: _Ctx, entities: tuple[str, ...] = FIELD_DEF_ENTITIES, *,
    statuses_only: bool = False,
) -> None:
    """The custom fields of each entity, so the UI knows what ``custom`` holds.

    ``statuses_only`` reads the Stage and Lead_Status picklists and writes no
    field definition (CRM-C3, the discovery cadence in :func:`_execute`).
    """
    import json

    for entity in entities:
        try:
            definitions = await ctx.call(lambda s, e=entity: s.list_field_defs(e))
        except (NotConnected, Stopped):
            raise
        except SourceError as exc:
            if _fatal(exc):
                raise
            # A missing scope must not block the import of the records.
            _log.warning("crm.sync.field_defs_unreadable entity=%s error=%s",
                         entity, error_code(exc))
            continue
        async with ctx.page() as db:
            if entity in _STATUS_FIELDS:
                await _mirror_statuses(ctx, db, entity, definitions)
            if statuses_only:
                continue
            for position, definition in enumerate(definitions):
                mapped = ctx.mapping.map_field_def(entity, definition, position)
                if mapped is None:
                    continue
                async with savepoint(db):
                    await db.execute(text(_FIELD_DEF_SQL), {
                        **mapped,
                        "options": json.dumps(mapped["options"])
                        if mapped["options"] is not None else None,
                        "source": EXT_SOURCE,
                        "api_name": mapped["provider_api_name"],
                    })


def _discovery_due(ctx: _Ctx) -> bool:
    """First import, a new connection, a profile older than 24 hours, or a
    profile that no longer fits the connection.

    CRM-Q6a adds two cases. A connection whose scope set differs from the one
    the profile was built with (a reconnect that grants or drops a module
    scope) makes discovery due at once. A profile that still waits for the
    fields of a module (the reserve stopped their read) is due after an hour.
    CRM-Q7a adds one: a profile with no ``layout_fields`` is due at once.
    """
    current = ctx.profile
    if current is None or current.fetched_at is None:
        return True
    if current.connection_id != ctx.handle.connection_id:
        return True
    if current.profile.get("scope_set") != ctx.mapping.scope_set_key(ctx.handle.scopes):
        return True
    # CRM-Q7a: a profile from before the Field map has no layout list, so no
    # fixed column can take a rule until discovery reads it once.
    if "layout_fields" not in current.profile:
        return True
    age = ctx.started - current.fetched_at
    pending = any(
        row.get("fields_pending") for row in ctx.mapping.generic_modules(current.profile)
    )
    if pending and age >= DELETED_EVERY:
        return True
    return age >= DISCOVERY_EVERY


def _discovery_allowance_due(ctx: _Ctx) -> bool:
    """CRM-Q10: the edition is not known, the profile is absent or at least
    :data:`DISCOVERY_EVERY` old, the run uses the default budget, and less than
    :data:`DISCOVERY_ALLOWANCE` of it is left.

    "Not known" is no profile, or a profile whose edition the provider did not
    name, so the budget is the floor. Then discovery may spend the allowance,
    and it reads before the other steps. The age rule holds it to once in 24
    hours. ``_discovery_due`` alone does not: pending module fields make
    discovery due after one hour (re-review, 2026-10-13). A known edition never
    gets it, and neither does a test budget (``credit_budget``).
    """
    if not ctx.budget_is_default:
        return False
    if profiles.sync_budget(ctx.profile.profile if ctx.profile else None) is not None:
        return False
    current = ctx.profile
    if (
        current is not None
        and current.fetched_at is not None
        and ctx.started - current.fetched_at < DISCOVERY_EVERY
    ):
        return False
    left = ctx._budget_left()
    return left is not None and left < DISCOVERY_ALLOWANCE


_NAMED = (
    "lower(btrim(CASE jsonb_typeof(custom->'Pipeline') "
    "WHEN 'string' THEN custom->>'Pipeline' "
    "WHEN 'object' THEN custom->'Pipeline'->>'name' END))"
)
_UNLINKED = (
    "UPDATE crm_deals SET pipeline_id = CAST(:p AS uuid) "
    "WHERE ext_source = :src AND pipeline_id IS NULL AND "
)
_RELINK_BY_EXT = _UNLINKED + "custom->'Pipeline'->>'id' = :ext"
_RELINK_BY_NAME = _UNLINKED + _NAMED + " = :name"
_RELINK_DEFAULT = _UNLINKED + (
    "(custom->'Pipeline' IS NULL OR jsonb_typeof(custom->'Pipeline') = 'null' "
    "OR (jsonb_typeof(custom->'Pipeline') = 'string' AND btrim(custom->>'Pipeline') = ''))"
)


async def _relink_deals(db: Any) -> int:
    """Give a mirrored deal with no pipeline the pipeline its stored Zoho
    ``Pipeline`` value names (CRM-Q2 review). A deal read before the pipelines
    existed keeps that value in ``custom``. By id first, then by name in
    pipeline order. A deal that names no pipeline joins the default one, and a
    deal that names an unknown one stays unlinked."""
    # These raw UPDATEs on ``crm_deals`` are the sync's own write, like
    # ``upsert_from_source``. ``crm_sync/`` is the only place they may live, and
    # the fence holds that by directory: no route, agent or skill scans in. They
    # leave ``zoho_dirty`` and ``updated_at`` alone on purpose, because a re-link
    # is not a native edit and must not push the deal back to Zoho. The partial
    # index of migration 247 (``crm_deals_unlinked_idx``) serves them.
    #
    # It returns the deals that it changed. The caller counts them under
    # ``relinked``, so the fill rank sees the change (CRM-Q17a-1).
    changed = 0
    rows = (await db.execute(text(_PIPELINE_INDEX_SQL), {"src": EXT_SOURCE})).fetchall()
    for row in rows:
        changed += _rowcount(await db.execute(text(_RELINK_BY_EXT), {
            "p": str(row.id), "src": EXT_SOURCE, "ext": str(row.ext_id)}))
    for row in rows:
        changed += _rowcount(await db.execute(text(_RELINK_BY_NAME), {
            "p": str(row.id), "src": EXT_SOURCE, "name": str(row.name).strip().lower()}))
    default = next((r for r in rows if r.is_default), rows[0] if rows else None)
    if default is not None:
        changed += _rowcount(await db.execute(
            text(_RELINK_DEFAULT), {"p": str(default.id), "src": EXT_SOURCE}))
    return changed


def _rowcount(result: Any) -> int:
    """The rows that one UPDATE changed. 0 when the driver does not say."""
    count = getattr(result, "rowcount", None)
    return count if isinstance(count, int) and count > 0 else 0


_RELINK_LEAD_SQL = (
    "UPDATE crm_leads l SET {column} = t.id FROM {table} t "
    "WHERE l.ext_source = :src AND l.{column} IS NULL "
    "AND t.ext_source = :src AND t.organization_id = l.organization_id "
    "AND t.ext_id = l.custom->'{key}'->>'{kind}'"
)
_UNRESOLVED_LEAD_SQL = (
    "SELECT count(*) AS n FROM crm_leads WHERE ext_source = :src AND ("
    "(custom->'{key}'->>'contact' IS NOT NULL AND converted_contact_id IS NULL) OR "
    "(custom->'{key}'->>'company' IS NOT NULL AND converted_organization_id IS NULL) OR "
    "(custom->'{key}'->>'deal' IS NOT NULL AND converted_deal_id IS NULL))"
)
_CONVERSION_TABLES = {"contact": "crm_contacts", "company": "crm_companies", "deal": "crm_deals"}


async def _relink_leads(ctx: _Ctx) -> None:
    """Give a converted lead the local contact, company and deal that its stored
    Zoho ids name (CRM-Q5). A lead is read before the deals, so a deal id is not
    resolvable on the first pass. A later run, or this pass, fills it in. An id
    that names a record that is not here stays NULL, and ``unlinked`` counts it.

    Like :func:`_relink_deals`, these raw UPDATEs are the sync's own write. They
    leave ``zoho_dirty`` and ``updated_at`` alone, because a re-link is not a
    native edit and must not push the lead back to Zoho.
    """
    async with ctx.page() as db:
        changed = 0
        for kind, column in _CONVERSION_COLUMNS.items():
            changed += _rowcount(await db.execute(text(_RELINK_LEAD_SQL.format(
                column=column, table=_CONVERSION_TABLES[kind], key=CONVERTED_KEY, kind=kind,
            )), {"src": EXT_SOURCE}))
        # CRM-Q17a-1: the page writes this count with the change itself.
        ctx.counts[SLUGS["lead"]]["relinked"] += changed
        row = (await db.execute(
            text(_UNRESOLVED_LEAD_SQL.format(key=CONVERTED_KEY)), {"src": EXT_SOURCE},
        )).first()
        # A gauge, not a sum: the leads that still wait for a record.
        ctx.counts["converted_leads"]["unlinked"] = int(row.n if row is not None else 0)


#: Batches of one run for the stage-time repair (CRM-U14). Batch size is
#: ``core.STAGE_RESTAMP_BATCH``, so a run repairs at most 10,000 deals and the
#: next run goes on.
_RESTAMP_BATCHES = 20


async def _restamp_stages(ctx: _Ctx) -> None:
    """Copy Zoho's stage time onto the deals stored before the mapping took it.

    Idempotent and bounded: the door selects only the rows that differ, and the
    step stops after :data:`_RESTAMP_BATCHES` batches. Each batch is one page.
    """
    after: str | None = None
    for _ in range(_RESTAMP_BATCHES):
        async with ctx.page() as db:
            batch = await restamp_deal_stage_from_source(
                db, EXT_SOURCE, organization_id=ctx.org, after_id=after,
            )
        if batch.skipped_bad:
            _log.warning("crm.sync.stage_restamp_skipped_bad count=%s", batch.skipped_bad)
        after = batch.last_id
        if batch.scanned < STAGE_RESTAMP_BATCH:
            return


async def _roles_pending(ctx: _Ctx) -> list[str]:
    if ctx.roles_pending is None:
        state = _row(ctx, ROLES_MODULE).state or {}
        ctx.roles_pending = [str(i) for i in state.get("pending") or ()]
        ctx.roles_attempts = {
            str(k): int(v) for k, v in (state.get("attempts") or {}).items()
        }
        ctx.roles_seeded = bool(state.get("seeded"))
    return ctx.roles_pending


async def _save_roles_pending(ctx: _Ctx, db: Any) -> None:
    pending = ctx.roles_pending or []
    if len(pending) > ROLES_PENDING_CAP:
        _log.warning("crm.sync.roles_queue_capped dropped=%s", len(pending) - ROLES_PENDING_CAP)
        pending = pending[-ROLES_PENDING_CAP:]
        ctx.roles_pending = pending
    old = _row(ctx, ROLES_MODULE)
    live = set(pending)
    attempts = {k: v for k, v in ctx.roles_attempts.items() if k in live}
    row = CursorRow(ROLES_MODULE, old.last_pulled_at,
                    {"pending": pending, "attempts": attempts, "seeded": ctx.roles_seeded},
                    old.initial_done_at or _now(), old.last_reconciled_at)
    await _save_cursor(ctx, db, row, "ok")
    ctx.cursors[ROLES_MODULE] = row


def _changed_ids(
    records: tuple[SourceRecord, ...], landed: set[str], floor: datetime | None,
) -> set[str]:
    """The landed records that an incremental read from *floor* would list.

    A label read moves the cursor past them, so no later read lists them. A
    record that hides ``Modified_Time`` is not one: only a walk reads it.
    """
    found: set[str] = set()
    for record in records:
        stamp = _parse(record.fields.get("Modified_Time"))
        if record.ext_id in landed and stamp is not None and (floor is None or stamp >= floor):
            found.add(record.ext_id)
    return found


async def _queue_roles(ctx: _Ctx, db: Any, landed: set[str]) -> None:
    """Remember the deals that changed, in the SAME transaction as their page.

    A run that stops before it reads the roles still owes them to the next run.
    """
    pending = await _roles_pending(ctx)
    known = set(pending)
    pending.extend(sorted(i for i in landed if i not in known))
    await _save_roles_pending(ctx, db)


def _budget_low(ctx: _Ctx, reserve: int) -> bool:
    """True when the run has *reserve* credits or fewer left, by its own
    budget or by the count the provider reports."""
    left = ctx._budget_left()
    if left is not None and left <= reserve:
        return True
    return ctx.credits_left is not None and ctx.credits_left <= CREDITS_FLOOR + reserve


def _roles_budget_low(ctx: _Ctx) -> bool:
    return _budget_low(ctx, ROLES_RESERVE)


_SEED_ROLES_SQL = (
    "SELECT ext_id FROM crm_deals WHERE ext_source = :src AND ext_id IS NOT NULL "
    "ORDER BY ext_id"
)


async def _seed_roles(ctx: _Ctx) -> None:
    """Queue every mirrored deal once (CRM-Q5). A deal that was mirrored before
    the roles step existed would never be queued, because its cursor is past
    it. The queue drains over several runs, inside the budget and the reserve."""
    await _roles_pending(ctx)
    if ctx.roles_seeded:
        return
    async with ctx.page() as db:
        rows = (await db.execute(text(_SEED_ROLES_SQL), {"src": EXT_SOURCE})).fetchall()
        known = set(ctx.roles_pending or [])
        ctx.roles_pending = [*(ctx.roles_pending or []),
                             *(str(r.ext_id) for r in rows if str(r.ext_id) not in known)]
        ctx.roles_seeded = True
        await _save_roles_pending(ctx, db)


async def _deal_roles(ctx: _Ctx) -> None:
    """Read the contact roles of the deals that changed (CRM-Q5), one call each.

    The deals wait in ``zoho:deal_roles``. Each call costs one credit, so the
    step stops when the budget is low and leaves the rest queued. ``skipped``
    counts the deals it left. A role that Zoho no longer lists is removed, and a
    contact that is not here is counted in ``unlinked``. A scope refusal or a
    failed read keeps the deal queued, and the third failure drops it.

    While Deals is off in Zoho (CRM-Q15) the step reads nothing and keeps the
    queue, so it neither spends credits on calls that fail nor drops a deal.
    The same holds while Deals is held, or out of an "on its own" run (CRM-Q16).
    """
    if (_row(ctx, changed_module("deal")).state or {}).get("unavailable"):
        return
    if _skip_held(ctx, "deal"):
        return
    await _seed_roles(ctx)
    pending = list(ctx.roles_pending or [])
    if not pending:
        return
    done: list[str] = []
    for ext_id in list(pending):
        if _roles_budget_low(ctx):
            break
        try:
            roles = await ctx.call(lambda s, i=ext_id: s.list_deal_contact_roles(i))
        except (NotConnected, Stopped, ModeChanged):
            raise
        except SourceScopeError:
            _log.warning("crm.sync.deal_roles_unavailable reason=scope")
            ctx.counts["deal_contacts"]["unavailable"] = 1
            break
        except SourceError as exc:
            if _fatal(exc):
                raise
            _log.warning("crm.sync.deal_roles_unreadable deal=%s error=%s",
                         ext_id, error_code(exc))
            tries = ctx.roles_attempts.get(ext_id, 0) + 1
            ctx.roles_attempts[ext_id] = tries
            if tries >= ROLES_MAX_ATTEMPTS:
                _log.warning("crm.sync.deal_roles_dropped deal=%s", ext_id)
                ctx.step("deal_contacts", "skipped")
                done.append(ext_id)
            continue
        ctx.step("deal_contacts", "seen")
        async with ctx.page() as db:
            await _write_roles(ctx, db, ext_id, roles)
            done.append(ext_id)
            gone = set(done)
            ctx.roles_pending = [i for i in pending if i not in gone]
            await _save_roles_pending(ctx, db)
    if pending and len(done) < len(pending):
        ctx.step("deal_contacts", "skipped", len(pending) - len(done))
    if done or ctx.roles_attempts:
        # Save the queue and the attempt counts of the reads that failed.
        async with ctx.page() as db:
            gone = set(done)
            ctx.roles_pending = [i for i in pending if i not in gone]
            await _save_roles_pending(ctx, db)


async def _write_roles(
    ctx: _Ctx, db: Any, deal_ext_id: str, roles: list[tuple[str, str | None]],
) -> None:
    deal = await _local_id(ctx, db, "deal", deal_ext_id, {})
    if deal is None:
        ctx.step("deal_contacts", "skipped")  # the deal was deleted since
        return
    cache: dict[tuple[str, str], str | None] = {}
    wanted: list[tuple[str, str | None]] = []
    for contact_ext, role in roles:
        local = await _local_id(ctx, db, "contact", contact_ext, cache)
        if local is None:
            ctx.step("deal_contacts", "unlinked")
        else:
            wanted.append((local, role))
    if roles and not wanted:
        # No contact here yet: removing rows now would drop real links.
        return
    async with savepoint(db):
        written, removed = await set_deal_contacts_from_source(db, deal, wanted)
    ctx.step("deal_contacts", "upserted", written)
    ctx.step("deal_contacts", "deleted", removed)


async def _pipeline_stage_status(db: Any, stage: dict[str, Any]) -> str:
    """The status row of one pipeline stage (task #1096).

    1. The row whose Zoho id is the ``ext_id`` of the stage, when the stage
       has one and such a row exists. A map entry of a Zoho pipeline carries
       the id of its Stage picklist value. So the stage finds its row even in
       a run that did not read the picklist, where the row can still have an
       old name.
    2. Else the row with the name (the Zoho label), through
       :func:`_ensure_status`. A stage that no row has is appended.

    The step adds a row and a membership only. It never renames a row, and it
    never moves the order or the probability of a row (§20.6 item 7).
    """
    ext = stage.get("ext_id")
    category = stage.get("forecast_category")
    if ext:
        row = (await db.execute(
            text(_STATUS_BY_EXT_SQL.format(table=DEAL_STATUSES)), {"ext": str(ext)},
        )).first()
        if row is not None:
            if category:
                await db.execute(text(_FORECAST_SQL), {"id": str(row.id), "category": category})
            return str(row.id)
    return await _ensure_status(
        db, DEAL_STATUSES, stage["name"], type_=stage.get("type"),
        forecast_category=category,
    )


async def _mirror_pipelines(
    ctx: _Ctx, db: Any, rows: list[dict[str, Any]],
) -> None:
    """Write the discovered deal pipelines and their stages (CRM-Q2).

    A stage is one global row (``crm_deal_statuses``), so a stage that two
    pipelines share is one row with two memberships. A stage the picklist did
    not list is appended. A pipeline that Zoho no longer lists is deleted here,
    and its deals keep their row with a NULL pipeline.

    Each stage finds its row by its Zoho id first, then by its label
    (:func:`_pipeline_stage_status`). Most runs that mirror the pipelines read
    the picklist first (:func:`_execute`), so a label row with no Zoho id is
    already folded into its id row. Some runs do not read it first. The
    picklist read can fail. An early discovery of CRM-Q10 stores a new
    profile, so discovery is no longer due. An incremental run then skips the
    picklist read, and :func:`_mirror_deferred_pipelines` mirrors the stored
    profile. In each such run the id match still puts the membership on the id
    row. The next picklist read folds the label row.
    """
    seen: list[str] = []
    for position, row in enumerate(rows):
        async with savepoint(db):
            pipeline = await upsert_from_source(db, "crm_pipelines", {
                "name": row["name"],
                "position": position,
                "is_default": bool(row["default"]),
                "layout_ext_id": row.get("layout_ext_id"),
                "ext_source": EXT_SOURCE,
                "ext_id": row["ext_id"],
            })
            members: list[tuple[str, int]] = []
            for stage in row.get("stages") or []:
                status_id = await _pipeline_stage_status(db, stage)
                if all(status_id != existing for existing, _ in members):
                    members.append((status_id, len(members)))
            await set_pipeline_stages_from_source(db, str(pipeline.id), members)
        seen.append(row["ext_id"])
    if not seen:
        return
    await _apply_stage_types(db, ctx.org, rows)
    known = [
        str(r.ext_id) for r in (await db.execute(
            text(_PIPELINE_INDEX_SQL), {"src": EXT_SOURCE},
        )).fetchall()
    ]
    gone = [ext_id for ext_id in known if ext_id not in set(seen)]
    if gone:
        await delete_from_source(db, "crm_pipelines", EXT_SOURCE, gone)
    # CRM-Q17a-1: counted in the page of the change (the caller's).
    ctx.counts[SLUGS["deal"]]["relinked"] += await _relink_deals(db)
    ctx.pipelines = None


async def _read_module_fields(
    ctx: _Ctx, profile: dict[str, Any],
) -> tuple[dict[str, list[dict[str, Any]]], set[str]]:
    """The ``settings/fields`` rows of each mirrored generic module (CRM-Q6a),
    and the modules whose read waits for the next discovery.

    Metadata only, one credit for each module. Discovery runs before the known
    entities, so these reads stop while :data:`MODULES_RESERVE` credits remain.
    The skipped modules stay ``fields_pending`` in the profile, and the next
    discovery reads them. A module whose fields cannot be read for another
    reason keeps its old display field, and its records still sync.
    """
    found: dict[str, list[dict[str, Any]]] = {}
    skipped: set[str] = set()
    for row in ctx.mapping.generic_modules(profile):
        if not row.get("mirrored"):
            continue
        if _budget_low(ctx, MODULES_RESERVE):
            skipped.add(row["api_name"])
            continue
        entity = ctx.mapping.module_entity(row["api_name"])
        try:
            found[row["api_name"]] = await ctx.call(
                lambda s, e=entity: s.list_field_defs(e),
            )
        except (NotConnected, Stopped, ModeChanged):
            raise
        except SourceError as exc:
            if _fatal(exc):
                raise
            _log.warning("crm.sync.module_fields_unreadable entity=%s error=%s",
                         entity, error_code(exc))
    return found, skipped


async def _write_module_field_defs(
    ctx: _Ctx, db: Any, module_fields: dict[str, list[dict[str, Any]]],
) -> None:
    """Write the fields of each generic module into ``crm_field_defs`` with
    ``entity = 'module:<ApiName>'`` (CRM-Q6a). The upsert is the one that the
    known entities use."""
    import json

    for api_name, definitions in module_fields.items():
        for position, definition in enumerate(definitions):
            mapped = ctx.mapping.map_module_field_def(api_name, definition, position)
            if mapped is None:
                continue
            async with savepoint(db):
                await db.execute(text(_FIELD_DEF_SQL), {
                    **mapped,
                    "options": json.dumps(mapped["options"])
                    if mapped["options"] is not None else None,
                    "source": EXT_SOURCE,
                    "api_name": mapped["provider_api_name"],
                })


async def _discover(ctx: _Ctx) -> None:
    """Read the shape of the customer's account, once in 24 hours (CRM-Q1).

    It reads metadata only, through ``CrmSource.discover``, and counts each
    call. A section that cannot be read keeps the value of the previous profile.
    A fatal failure (a dead token, a spent budget, a throttle) ends the run, and
    any other failure only costs the section.

    Task 3869: after the profile is stored, the drift check compares the
    stored select values of each generic module with the options read now
    (:func:`_check_label_drift`).
    """
    if ctx.discovery_tried or not _discovery_due(ctx):
        return
    ctx.discovery_tried = True
    budget_before = ctx.budget_total
    if _discovery_allowance_due(ctx):
        # CRM-Q10: the discovery call may spend the allowance, and no more.
        # Advisory: the floor check of ``ctx.call`` sees only a count that Zoho
        # reported earlier in this run, and an early discovery is the first
        # call of its run. The cap of the allowance bounds it.
        ctx.budget_total = ctx.credits + DISCOVERY_ALLOWANCE
    try:
        raw = await ctx.call(lambda s: s.discover())
    except (NotConnected, Stopped, ModeChanged):
        raise
    except SourceError as exc:
        ctx.budget_total = budget_before
        if _fatal(exc):
            raise
        _log.warning("crm.sync.discovery_failed: %s", error_code(exc))
        return
    previous = ctx.profile.profile if ctx.profile is not None else None
    profile = ctx.mapping.build_profile(raw, previous, ctx.handle.scopes)
    if ctx.budget_is_default:
        # The edition is known now. The module fields and the rest of the run
        # obey its budget, and the credits of this run count against it.
        ctx.budget_total = max(daily_budget(profile) - ctx.used_24h, 0)
    module_fields, fields_skipped = await _read_module_fields(ctx, profile)
    profile = ctx.mapping.with_module_fields(
        profile, module_fields, previous, pending=fields_skipped,
    )
    org = profile.get("org") or {}
    meta = {
        "domain_name": org.get("domain_name"),
        "edition": org.get("edition"),
        "tabs": ctx.mapping.profile_tabs(profile) or None,
    }
    async with ctx.page() as db:
        await profiles.store(db, ctx.org, ctx.handle.connection_id, profile)
        # CRM-Q7a: an approved rule that the new profile breaks goes stale.
        ctx.stale_rule_ids.update(
            await field_rules.mark_stale(db, ctx.mapping, EXT_SOURCE, profile),
        )
        await store.merge_provider_meta(db, ctx.org, ctx.handle.connection_id, meta)
        readable = "pipelines" not in (profile.get("unreadable") or [])
        if readable and not ctx.pipelines_deferred:
            await _mirror_pipelines(ctx, db, profile.get("pipelines") or [])
        await _write_module_field_defs(ctx, db, module_fields)
        ctx.profile = await profiles.latest(db, ctx.org)
    # Task 3869: after the commit, with the field rows read now. A read that
    # failed above never reaches it, so a refused discovery queues nothing.
    await _check_label_drift(ctx, module_fields)


#: The Zoho pipelines that this org already mirrors (CRM-Q10).
_ZOHO_PIPELINES_SQL = (
    f"SELECT count(*) FROM crm_pipelines WHERE ext_source = :src AND {DEAL_PIPELINE_SQL}"
)


async def _mirror_deferred_pipelines(ctx: _Ctx) -> None:
    """Write the pipelines of the stored profile at the normal discovery slot,
    after the Stage picklist (CRM-Q10). No provider call.

    Two cases. The early discovery of this run deferred them. Or an earlier run
    stored the profile and stopped before this slot, so the org mirrors no Zoho
    pipeline yet (a start over deletes them). An org that already mirrors a
    Zoho pipeline and deferred nothing is left alone.
    """
    current = ctx.profile
    if current is None or str(current.connection_id) != str(ctx.handle.connection_id):
        return
    profile = current.profile or {}
    pipelines = profile.get("pipelines") or []
    if "pipelines" in (profile.get("unreadable") or []) or not pipelines:
        return
    async with ctx.page() as db:
        if not ctx.pipelines_deferred and (await db.execute(
            text(_ZOHO_PIPELINES_SQL), {"src": EXT_SOURCE},
        )).scalar():
            return
        await _mirror_pipelines(ctx, db, pipelines)
    ctx.pipelines_deferred = False


async def _stage_types_from_profile(ctx: _Ctx) -> None:
    """Apply the stage types of the latest stored profile. No provider call.

    Discovery reads the pipelines once in 24 hours. This pass makes each run
    apply what the profile already holds, so a fix of the type rule reaches an
    org on its next run. ``ctx.page`` refuses an org that is not in Mirror
    mode, so a Native org's stages are never touched.
    """
    current = ctx.profile
    if current is None or str(current.connection_id) != str(ctx.handle.connection_id):
        return
    profile = current.profile or {}
    if "pipelines" in (profile.get("unreadable") or []):
        return
    pipelines = profile.get("pipelines") or []
    if not stage_types(pipelines):
        return
    async with ctx.page() as db:
        await _apply_stage_types(db, ctx.org, pipelines)


async def _estimate(ctx: _Ctx) -> None:
    """The record count of each entity, for the progress bar. Best effort."""
    totals: dict[str, int] = {}
    by_key: dict[str, int] = {}
    for entity in ENTITY_ORDER:
        try:
            count = await ctx.call(lambda s, e=entity: s.count_records(e))
        except (NotConnected, Stopped):
            raise
        except SourceError as exc:
            if _fatal(exc):
                raise
            continue
        if count is not None:
            totals[SLUGS[entity]] = totals.get(SLUGS[entity], 0) + count
            key = count_key(entity)
            by_key[key] = by_key.get(key, 0) + count
            if key != SLUGS[entity]:
                # ``tasks`` rides in the saved estimate too, so a resumed import
                # can derive the hold counts with no new call (CRM-Q16).
                totals[key] = totals.get(key, 0) + count
    ctx.estimate = totals or None
    ctx.key_counts = by_key
    async with ctx.page():
        pass


def _key_counts_from(estimate: dict[str, Any] | None) -> dict[str, int] | None:
    """The hold counts of a saved estimate, or None for one from before
    CRM-Q16 (no ``tasks`` key). ``activities`` there includes the tasks."""
    if not estimate or "tasks" not in estimate:
        return None
    out = {str(k): int(v or 0) for k, v in estimate.items() if k != "tasks"}
    tasks = int(estimate.get("tasks") or 0)
    out["activities"] = max(out.get("activities", 0) - tasks, 0)
    out["tasks"] = tasks
    return out


def _hold_decision_pending(ctx: _Ctx) -> bool:
    """True when a core key has no hold entry and its first import is not done.

    A resumed import whose estimate predates CRM-Q16 counts once more, so the
    import that the incident interrupted can still be held (review P1).
    """
    for entity in ENTITY_ORDER:
        key = count_key(entity)
        if key in ctx.holds or (ctx.only is not None and key in ctx.only):
            continue
        if _row(ctx, changed_module(entity)).initial_done_at is None:
            return True
    return False


# ── Execute ─────────────────────────────────────────────────────────────────


async def _execute(ctx: _Ctx) -> None:
    async with tenant_session(ctx.org) as db:
        ctx.members = await runs.member_emails(db, ctx.org)
        used = await runs.credits_used_24h(db, ctx.org)
        ctx.profile = await profiles.latest(db, ctx.org)
    ctx.used_24h = int(used or 0)
    if ctx.budget_total is None:
        ctx.budget_total = max(
            daily_budget(ctx.profile.profile if ctx.profile else None) - ctx.used_24h, 0,
        )
    if _discovery_allowance_due(ctx):
        # CRM-Q10: with the edition unknown and too little of the default budget
        # left, discovery reads first, on its allowance. It finds the edition,
        # and so the budget that pays for the estimate and the field
        # definitions. It stores the profile, and the pipelines wait for the
        # normal slot below, after the Stage picklist.
        ctx.pipelines_deferred = True
        await _discover(ctx)
    await _stage_types_from_profile(ctx)
    # CRM-Q7a: before the first provider call, so it costs no credit.
    await _field_rules(ctx)
    if ctx.kind == runs.KIND_IMPORT:
        await _start_deleted_windows(ctx)
        if ctx.estimate is None:
            await _estimate(ctx)
        # CRM-Q16: hold a large key before its first record read. A resumed
        # import derives the counts from its saved estimate. An estimate from
        # before this code has no ``tasks`` key, so it counts once more.
        if ctx.key_counts is None:
            ctx.key_counts = _key_counts_from(ctx.estimate)
        if ctx.key_counts is None and _hold_decision_pending(ctx):
            await _estimate(ctx)
        if ctx.key_counts is not None:
            await _auto_hold(ctx, ctx.key_counts)
    if ctx.kind in (runs.KIND_IMPORT, runs.KIND_RECONCILE):
        await _field_defs(ctx)
    elif _discovery_due(ctx):
        # CRM-C3 (crm_platform.md §20.6 item 7): the Stage and Lead_Status
        # picklists on the discovery cadence too, in every run kind. Most
        # runs are incremental, and a reconcile can stop on its budget, so
        # without this a Zoho reorder, a Zoho probability and the Zoho id of
        # each value would wait for a reconcile that may not come. Two calls
        # once in 24 hours. Read before `_discover`, which makes it not due.
        await _field_defs(ctx, tuple(_STATUS_FIELDS), statuses_only=True)
    # After the stages are mirrored, so a pipeline stage that the picklist did
    # not list is appended and a listed one keeps its place. Before the records,
    # so a deal finds its pipeline.
    await _discover(ctx)
    await _mirror_deferred_pipelines(ctx)
    # After discovery, so a rule that went stale is not applied.
    await _load_rules(ctx)
    # CRM-Q23b: one full read of the activities, before their passes.
    await _queue_activity_backfill(ctx)
    for entity in ENTITY_ORDER:
        await _changed_pass(ctx, entity)
    # An import run reads the deleted list of each entity that was already in
    # when the run started (CRM-Q16 review). Otherwise a released hold, which
    # puts the org back at ``import`` for days, would stop every delete.
    for entity in ENTITY_ORDER:
        if ctx.kind != runs.KIND_IMPORT or _done_at_start(ctx, entity):
            await _deleted_pass(ctx, entity)
    await _relink_leads(ctx)
    await _deal_roles(ctx)
    await _restamp_stages(ctx)
    await _module_records(ctx)
    await _recover_activities(ctx)
    # CRM-Q17a-1 (§18.9.3): the fill rank, after the module step, at most once
    # in 24 hours for each entity. Nothing runs outside CRM_FILL_RANK_ORGS.
    await fill.refresh(ctx, every=DISCOVERY_EVERY)


# ── The field rules (CRM-Q7a) ───────────────────────────────────────────────


def _rules_row(
    ctx: _Ctx, applied: list[field_rules.Rule], reread: set[str],
) -> CursorRow:
    """The rules cursor row with a new state. The label list and the drift
    marks of task 3869 ride along."""
    old = _row(ctx, FIELD_RULES_ROW)
    state = field_rules.state_of(applied, reread)
    for key in (LABEL_REREAD_KEY, LABEL_DRIFT_KEY):
        kept = (old.state or {}).get(key)
        if kept:
            state[key] = kept
    return CursorRow(
        FIELD_RULES_ROW, old.last_pulled_at, state,
        old.initial_done_at or _now(), old.last_reconciled_at,
    )


async def _field_rules(ctx: _Ctx) -> None:
    """Apply the decisions of the Field map (``crm_platform.md`` §18.7).

    It runs before the run's first provider call and reads no provider data,
    so it costs no credit. First it undoes each applied rule that is no longer
    approved: a free column goes back to NULL, and a fixed column asks for one
    full read of its entity. Then it backfills each approved rule that it has
    not applied yet. Each batch is one ``tenant_session``.

    A rule enters the applied state, marked ``backfilling``, in the
    transaction of its FIRST batch, and the last batch clears the mark (review
    P1). So each value that a batch wrote belongs to an applied rule: a stop
    between two batches, then a reject, still undoes it. The next run goes on
    with a rule that still has the mark, and a repeat writes nothing new.
    """
    state = _row(ctx, FIELD_RULES_ROW).state or {}
    applied = field_rules.applied_of(state)
    reread = {str(e) for e in state.get("reread") or ()}
    async with ctx.page() as db:
        approved = await field_rules.approved_rules(db, EXT_SOURCE)
    current = {rule.key for rule in approved}

    for rule in [r for r in applied if r.key not in current]:
        target = ctx.mapping.rule_target(rule.entity, rule.target_column)
        free = target is not None and target.standard_field is None
        if target is not None and not free:
            reread.add(rule.entity)
        applied = [r for r in applied if r.key != rule.key]
        cleared = 0
        while True:
            async with ctx.page() as db:
                written = (
                    await field_rules.clear_batch(
                        db, ctx.mapping, rule, EXT_SOURCE, organization_id=ctx.org,
                    )
                    if free else 0
                )
                cleared += written
                finished = written < field_rules.BATCH
                if finished:
                    saved = _rules_row(ctx, applied, reread)
                    await _save_cursor(ctx, db, saved, "ok")
            if finished:
                ctx.cursors[FIELD_RULES_ROW] = saved
                break
        _log.info("crm.sync.field_rule_undone rule=%s cleared=%s", rule.id, cleared)

    done = {rule.key for rule in applied if not rule.backfilling}
    for rule in [r for r in approved if r.key not in done]:
        applied = [r for r in applied if r.key != rule.key]
        marked = dataclasses.replace(rule, backfilling=True)
        after: str | None = None
        filled = 0
        first = True
        while True:
            async with ctx.page() as db:
                batch = await field_rules.backfill_batch(
                    db, ctx.mapping, rule, EXT_SOURCE, after, organization_id=ctx.org,
                )
                after = batch.after
                filled += batch.written
                if batch.unmapped:
                    # CRM-Q19: counted in the page, so a failed page drops it.
                    ctx.bump(rule.entity, "unmapped", batch.unmapped)
                finished = batch.seen < field_rules.BATCH
                if first or finished:
                    saved = _rules_row(
                        ctx, [*applied, rule if finished else marked], reread,
                    )
                    await _save_cursor(ctx, db, saved, "ok")
            if first or finished:
                ctx.cursors[FIELD_RULES_ROW] = saved
            first = False
            if finished:
                applied = [*applied, rule]
                break
        _log.info("crm.sync.field_rule_backfilled rule=%s written=%s", rule.id, filled)
    ctx.rule_rereads = reread
    ctx.label_rereads = {str(e) for e in state.get(LABEL_REREAD_KEY) or ()}
    ctx.handled_rules = list(approved)


async def _load_rules(ctx: _Ctx) -> None:
    """The rules that ``map_record`` applies in this run: exactly the list that
    ``_field_rules`` handled, minus the rules that discovery made stale. It
    does not read the table again (review P1). A rule approved during
    the run is not in the applied state yet, so the next run handles it."""
    ctx.rules = field_rules.by_entity(
        r for r in ctx.handled_rules if r.id not in ctx.stale_rule_ids
    )


async def _queue_dependents(ctx: _Ctx, db: Any, entity: str) -> None:
    """``entity`` came back (CRM-Q15), or a hold on it ended (CRM-Q16). Queue
    one FULL read of each entity that links to it, in the transaction of its
    last page. A child that comes later in this run is read in this run.

    A full read, on purpose. A read bounded to the hold loses a child whose
    import never ran, and one made between the parent's last read and the
    hold (review round 3). The cost is one read of each child module for
    each release, and an admin chooses each release.
    """
    deps = set(DEPENDENTS.get(entity, ()))
    if not deps:
        return
    await _add_rereads(ctx, db, deps)
    _log.info("crm.sync.module_back entity=%s reread=%s", entity, ",".join(sorted(deps)))


async def _add_rereads(ctx: _Ctx, db: Any, entities: set[str]) -> None:
    """Queue one FULL read of each of ``entities`` through the re-read list of
    the field rules, in the caller's transaction. The read stamps nothing and
    deletes nothing, and the last page of each read takes it off the list."""
    state = _row(ctx, FIELD_RULES_ROW).state or {}
    reread = {str(e) for e in state.get("reread") or ()} | entities
    saved = _rules_row(ctx, field_rules.applied_of(state), reread)
    await _save_cursor(ctx, db, saved, "ok")
    ctx.cursors[FIELD_RULES_ROW] = saved
    ctx.rule_rereads |= entities


async def _save_label_rereads(
    ctx: _Ctx, db: Any, entities: set[str],
    drift: dict[str, list[str]] | None = None,
) -> None:
    """Write the label list in the rules cursor row, in the caller's transaction
    (:data:`LABEL_REREAD_KEY`). The check of ``_mirror_statuses`` adds to it, and
    the last page of a read with the label mark takes its entity off it.

    Task 3869: the drift check of a generic module adds to the same list
    (:func:`_check_label_drift`). It passes its marks as *drift*, and they
    replace :data:`LABEL_DRIFT_KEY`. ``None`` keeps the stored marks."""
    old = _row(ctx, FIELD_RULES_ROW)
    state = {k: v for k, v in (old.state or {}).items() if k != LABEL_REREAD_KEY}
    if entities:
        state[LABEL_REREAD_KEY] = sorted(entities)
    if drift is not None:
        state.pop(LABEL_DRIFT_KEY, None)
        if drift:
            state[LABEL_DRIFT_KEY] = {e: sorted(m) for e, m in sorted(drift.items())}
    saved = CursorRow(
        FIELD_RULES_ROW, old.last_pulled_at, state,
        old.initial_done_at or _now(), old.last_reconciled_at,
    )
    await _save_cursor(ctx, db, saved, "ok")
    ctx.cursors[FIELD_RULES_ROW] = saved
    ctx.label_rereads = set(entities)


async def _mark_label_restart(ctx: _Ctx, db: Any, entity: str) -> None:
    """Write :data:`LABEL_RESTART_KEY` into the cursor of *entity*, in the
    caller's transaction, when a read of it stopped (``in_progress``). Every
    other key of the state stays, so the read keeps its marks (task #1117).
    A cursor that is not in progress gets no key, because its next read
    starts from page 1. A held cursor (``held_skipped``) keeps its status.

    The row also goes into ``ctx.cursors``. A later step of this run that
    writes the cursor from that map (:func:`_mark_held_skipped`) then keeps
    the key."""
    old = _row(ctx, changed_module(entity))
    state = old.state or {}
    if not state.get("in_progress") or state.get(LABEL_RESTART_KEY):
        return
    row = CursorRow(
        old.module, old.last_pulled_at, {**state, LABEL_RESTART_KEY: True},
        old.initial_done_at, old.last_reconciled_at,
    )
    await _save_cursor(ctx, db, row, "held" if state.get("held_skipped") else "partial")
    ctx.cursors[old.module] = row


async def _rule_reread_done(ctx: _Ctx, db: Any, entity: str) -> None:
    """The full read for a field rule of *entity* is done. It runs in the
    transaction of the read's last page."""
    state = _row(ctx, FIELD_RULES_ROW).state or {}
    ctx.rule_rereads.discard(entity)
    reread = {str(e) for e in state.get("reread") or ()} - {entity}
    saved = _rules_row(ctx, field_rules.applied_of(state), reread)
    await _save_cursor(ctx, db, saved, "ok")
    ctx.cursors[FIELD_RULES_ROW] = saved


# ── The pick-list drift of a generic module (task 3869) ─────────────────────

#: The stored values of the select fields of one module that the current
#: options do not list, one row for each ``(key, value)``. ``:labels`` maps
#: each select field to the labels of its current options. A v2 record
#: carries the LABEL of a value (:func:`_picklist_values`), so a label is the
#: test. The module is a bound parameter. The unique index
#: ``(organization_id, ext_source, module, ext_id)`` serves the scan, and the
#: ORDER BY makes the capped answer the same on each day.
_LABEL_DRIFT_SQL = (
    "SELECT DISTINCT f.key AS key, r.fields ->> f.key AS value "
    "FROM crm_module_records r "
    "CROSS JOIN jsonb_each(CAST(:labels AS jsonb)) AS f(key, labels) "
    "WHERE r.organization_id = CAST(:org AS uuid) AND r.ext_source = :src "
    "AND r.module = :module AND jsonb_typeof(r.fields -> f.key) = 'string' "
    "AND r.fields ->> f.key NOT IN ('', '-None-') "
    "AND NOT (f.labels ? (r.fields ->> f.key)) "
    "ORDER BY 1, 2 LIMIT :cap"
)
_DRIFT_TIMEOUT_SQL = "SELECT set_config('statement_timeout', :ms, true)"


def _drift_mark(key: str, value: str) -> str:
    """A short hash of one missing value of one field. It holds no Zoho text."""
    return hashlib.sha256(f"{key}\x00{value}".encode()).hexdigest()[:16]


def _select_labels(
    ctx: _Ctx, api_name: str, definitions: list[dict[str, Any]],
) -> dict[str, list[str]]:
    """The labels of the current options of each select field of a module,
    from the field rows that discovery read now. The mapping of the field
    definition makes each label (:func:`mapping._field_def_row`). A select
    field with no label is left out, so it can never look like drift."""
    labels: dict[str, list[str]] = {}
    for position, definition in enumerate(definitions):
        row = ctx.mapping.map_module_field_def(api_name, definition, position)
        if row is None or row.get("type") != "select":
            continue
        options = row.get("options") if isinstance(row.get("options"), list) else []
        names = sorted({
            str(o["label"]) for o in options if isinstance(o, dict) and o.get("label")
        })
        if names:
            labels[str(row["key"])] = names
    return labels


def _drift_checkable(ctx: _Ctx, entity: str) -> bool:
    """True when the drift check may queue a read of *entity*. Its first
    import is done, no read of it is in progress, the account does not refuse
    it, and it is not held. A read in progress is checked by the next
    discovery, so a check never doubles a read."""
    row = _row(ctx, changed_module(entity))
    state = row.state or {}
    return (
        row.initial_done_at is not None and not state.get("in_progress")
        and not state.get("unavailable") and count_key(entity) not in ctx.held
    )


async def _missing_labels(
    ctx: _Ctx, api_name: str, labels: dict[str, list[str]],
) -> list[str] | None:
    """The drift marks of one module: one mark for each stored value of a
    select field that ``labels`` does not list, at most
    :data:`LABEL_DRIFT_CAP`. ``None`` when the read failed.

    One statement in its own ``tenant_session`` of the org, under a LOCAL
    ``statement_timeout`` (the shape of ``fill.py``). It reads no record into
    the gateway, only the missing values, and it never fails the run. A log
    line names the class of a failure, never a value.
    """
    try:
        async with tenant_session(ctx.org) as db:
            await db.execute(
                text(_DRIFT_TIMEOUT_SQL), {"ms": str(LABEL_DRIFT_TIMEOUT_MS)},
            )
            rows = (await db.execute(text(_LABEL_DRIFT_SQL), {
                "org": ctx.org, "src": EXT_SOURCE, "module": api_name,
                "labels": json.dumps(labels), "cap": LABEL_DRIFT_CAP,
            })).fetchall()
    except Exception as exc:
        # Review F7: any error, also one of the session itself and not of
        # SQLAlchemy. The profile is stored already, and the run must go on.
        _log.warning(
            "crm.sync.label_drift_failed module=%s error=%s", api_name, type(exc).__name__,
        )
        return None
    return sorted({_drift_mark(str(r.key), str(r.value)) for r in rows})


def _drift_marks(state: dict[str, Any] | None) -> dict[str, list[str]]:
    """The stored :data:`LABEL_DRIFT_KEY` marks. A bad value is dropped."""
    raw = (state or {}).get(LABEL_DRIFT_KEY)
    if not isinstance(raw, dict):
        return {}
    return {
        str(e): sorted(str(m) for m in v)
        for e, v in raw.items() if isinstance(v, list)
    }


async def _check_label_drift(
    ctx: _Ctx, module_fields: dict[str, list[dict[str, Any]]],
) -> None:
    """Queue ONE full read of each generic module whose stored select values
    left the current options (task 3869, ``crm_platform.md`` §18.7).

    Discovery calls it after it stored the profile, with the field rows that
    it read now. A module whose fields it could not read is not here, and a
    refused discovery never calls it. Only for an org on
    ``CRM_MODULE_REREAD_ORGS``.

    A Zoho admin who renames a pick-list value changes its label, and the
    record keeps its ``Modified_Time``. So an incremental read never brings
    the new label, and the mirror keeps the old one. The check reads the
    stored values that no current option lists (:func:`_missing_labels`).
    For a mark that it has not seen, it puts the module on the label list of
    task 1096 (:data:`LABEL_REREAD_KEY`). :func:`_weekly_reread` then reads
    the module in full, and the end of that read takes it off the list. A
    value that a full read cannot repair keeps its mark, so it queues no
    second read. A module with no missing value loses its marks.
    """
    if not module_fields or not flags.module_reread_allowed(ctx.org):
        return
    found: dict[str, list[str]] = {}
    for api_name, definitions in module_fields.items():
        entity = ctx.mapping.module_entity(api_name)
        labels = _select_labels(ctx, api_name, definitions)
        if not labels or not _drift_checkable(ctx, entity):
            continue
        marks = await _missing_labels(ctx, api_name, labels)
        if marks is not None:
            found[entity] = marks
    await _save_label_drift(ctx, found)


async def _save_label_drift(ctx: _Ctx, found: dict[str, list[str]]) -> None:
    """Write what the drift check found, in one short page. Writes nothing
    when the label list and the marks stay as they are."""
    state = _row(ctx, FIELD_RULES_ROW).state or {}
    queued = {str(e) for e in state.get(LABEL_REREAD_KEY) or ()}
    stored = _drift_marks(state)
    marks = dict(stored)
    wanted = set(queued)
    for entity, current in found.items():
        if not current:
            marks.pop(entity, None)
            continue
        if set(current) - set(stored.get(entity, ())):
            wanted.add(entity)
            _log.info("crm.sync.label_drift entity=%s values=%s", entity, len(current))
        marks[entity] = current
    if marks == stored and wanted == queued:
        return
    async with ctx.page() as db:
        await _save_label_rereads(ctx, db, wanted, marks)


async def _module_label_read_done(ctx: _Ctx, db: Any, entity: str) -> None:
    """A full read of a generic module ended, in the transaction of its last
    page. It read each record with the current labels, so the module leaves
    the label list of task 3869. Any full read counts, also the 24 h read of
    an offset-paged module and the final sync."""
    if entity in ctx.label_rereads:
        await _save_label_rereads(ctx, db, ctx.label_rereads - {entity})


# ── The generic record store (CRM-Q6a) ──────────────────────────────────────


async def _module_records(ctx: _Ctx) -> None:
    """Read each generic module of the profile, after the known entities and
    the CRM-Q5 steps (``crm_platform.md`` §18.7).

    A module whose read scope the connection lacks is counted as unavailable,
    with no call. The run decides that from the scopes of the connection NOW
    (``RunHandle.scopes``), not only from the ``mirrored`` flag that discovery
    stored. A module whose fields wait for the next discovery is not read
    yet, so no record lands without its name. Each other module reads the same
    way as a known entity: the changed records since its cursor
    ``zoho:module:<ApiName>``, then the deleted list. The step stops while
    :data:`MODULES_RESERVE` credits remain, and the next run goes on from the
    cursor. A scope error, a 400 or a 500 marks that one module unavailable,
    with the CRM-Q5 rule.
    """
    rows = ctx.mapping.generic_modules(ctx.profile.profile if ctx.profile else None)
    if not rows:
        return
    ctx.modules = {row["api_name"]: row for row in rows}
    granted = set(ctx.handle.scopes)
    entities: list[str] = []
    for row in rows:
        entity = ctx.mapping.module_entity(row["api_name"])
        if row.get("scope") not in granted:
            _count_unavailable(ctx, entity)
        elif row.get("fields_pending"):
            ctx.module_step(entity, "skipped")
        else:
            entities.append(entity)
    if not entities or _budget_low(ctx, MODULES_RESERVE):
        return
    async with ctx.page() as db:
        connection = await store.get(db, ctx.org, PROVIDER, OWNING_APP)
    ctx.link_meta = dict(connection.provider_meta) if connection is not None else {}
    await _start_deleted_windows(ctx, tuple(entities))
    for entity in entities:
        if _budget_low(ctx, MODULES_RESERVE):
            break
        if _skip_held(ctx, entity):
            continue
        ctx.module_step(entity, "seen", 0)  # the key shows in the counts
        if _row(ctx, changed_module(entity)).initial_done_at is None:
            # CRM-Q16: count a module before its first import, so a large
            # one is held before its first page is read.
            await _module_estimate(ctx, entity)
            known = (_row(ctx, MODULE_COUNTS_ROW).state or {}).get("counts") or {}
            if entity in known:
                await _auto_hold(ctx, {entity: int(known[entity])})
            if _skip_held(ctx, entity):
                continue
        await _changed_pass(ctx, entity)
        if (ctx.kind != runs.KIND_IMPORT or _done_at_start(ctx, entity)) and not _unavailable_now(ctx, entity):
            await _deleted_pass(ctx, entity)
        if not _unavailable_now(ctx, entity):
            await _module_estimate(ctx, entity)


async def _module_estimate(ctx: _Ctx, entity: str) -> None:
    """The provider count of one generic module, for Sync health's
    ``zoho_count``. One credit, read again after :data:`DISCOVERY_EVERY`.

    The count is kept in the cursor row :data:`MODULE_COUNTS_ROW`, so an
    incremental run still reports it. A failure costs only the count, and its
    time is kept too, so a module that cannot be counted is asked once a day
    and not on every run.
    """
    row = _row(ctx, MODULE_COUNTS_ROW)
    state = row.state or {}
    counts = {str(k): v for k, v in (state.get("counts") or {}).items()}
    stamps = {str(k): v for k, v in (state.get("at") or {}).items()}
    stamp = _parse(stamps.get(entity))
    due = stamp is None or ctx.started - stamp >= DISCOVERY_EVERY
    if due and not _budget_low(ctx, MODULES_RESERVE):
        try:
            count = await ctx.call(lambda s: s.count_records(entity))
        except (NotConnected, Stopped, ModeChanged):
            raise
        except SourceError as exc:
            if _fatal(exc):
                raise
            count = None
        if count is not None:
            counts[entity] = int(count)
        stamps[entity] = _iso(ctx.started)
        saved = CursorRow(
            MODULE_COUNTS_ROW, row.last_pulled_at,
            {"counts": counts, "at": stamps},
            row.initial_done_at or ctx.started, row.last_reconciled_at,
        )
        if isinstance(counts.get(entity), int):
            ctx.estimate = {**(ctx.estimate or {}), entity: counts[entity]}
        async with ctx.page() as db:
            await _save_cursor(ctx, db, saved, "ok")
        ctx.cursors[MODULE_COUNTS_ROW] = saved
        return
    if isinstance(counts.get(entity), int):
        ctx.estimate = {**(ctx.estimate or {}), entity: counts[entity]}


# ── Recover a dropped activity (CRM-Q23b) ───────────────────────────────────

#: The kept activities whose parent is in now. One query for every activity
#: entity. The names are bound parameters, never SQL text. The unique index
#: ``crm_module_records_ext_key`` serves it.
_RECOVERABLE_SQL = (
    "SELECT module, ext_id FROM crm_module_records "
    "WHERE organization_id = CAST(:org AS uuid) AND ext_source = :src "
    "AND module = ANY(CAST(:modules AS text[])) "
    "AND ext_id = ANY(CAST(:ids AS text[]))"
)


async def _queue_activity_backfill(ctx: _Ctx) -> None:
    """Queue one full read of the four activity entities, one time (CRM-Q23b).

    A run before CRM-Q23a dropped each activity on a module record, and those
    records sit behind the cursor now. Only a full read brings them back. The
    step runs when no :data:`ACTIVITY_BACKFILL_ROW` exists and the profile
    mirrors a module. It writes that row in the transaction that queues the
    reads, so a second run queues nothing. The reads go through the re-read
    list of the field rules. A held key (CRM-Q16) keeps its entry there until
    an admin releases it, because the changed pass does not read a held key.
    It runs before the activity passes, so on a new org it is the first import.
    """
    if ACTIVITY_BACKFILL_ROW in ctx.cursors or not _mirrored_modules(ctx):
        return
    now = _now()
    row = CursorRow(
        ACTIVITY_BACKFILL_ROW, None, {"queued_at": _iso(now), "overflow_at": {}},
        now, None,
    )
    async with ctx.page() as db:
        await _add_rereads(ctx, db, set(recovery.ACTIVITY_ENTITIES))
        await _save_cursor(ctx, db, row, "ok")
    ctx.cursors[ACTIVITY_BACKFILL_ROW] = row
    _log.info("crm.sync.activity_backfill_queued")


async def _save_recover(ctx: _Ctx, db: Any, entity: str) -> None:
    """Write the kept activities of ``entity`` into its cursor. Every other
    key of the state stays, so a read that stopped resumes as it was."""
    old = _row(ctx, changed_module(entity))
    state = {**(old.state or {}), **_recover_state(ctx, entity)}
    row = CursorRow(
        old.module, old.last_pulled_at, state, old.initial_done_at,
        old.last_reconciled_at,
    )
    await _save_cursor(ctx, db, row, "partial" if state.get("in_progress") else "ok")
    ctx.cursors[old.module] = row


async def _recover_activities(ctx: _Ctx) -> None:
    """Read again each kept activity whose parent is in now (CRM-Q23b).

    It runs after the module pass, so a module record and its activity that
    arrive in one run link in that run. For each activity entity that this run
    may read (:func:`_skip_held`) and that is not unavailable, it drops the
    entries older than ``recovery.MAX_AGE``. Then ONE query, in one tenant
    session, finds the entries whose parent is in. Only those are read again,
    :data:`IDS_PER_CALL` ids in each call. A list with nothing to recover costs
    no provider call. The step stops at :data:`MODULES_RESERVE`, and the next
    run goes on. Last, an entity whose list overflowed may queue a full read.
    """
    mirrored = _mirrored_modules(ctx)
    entities = [
        e for e in recovery.ACTIVITY_ENTITIES
        if not _skip_held(ctx, e)
        and not (_row(ctx, changed_module(e)).state or {}).get("unavailable")
    ]
    aged: list[str] = []
    for entity in entities:
        kept = _kept(ctx, entity)
        # An id that a read by ids cannot send never recovers, so it leaves
        # now, and it does not hold back the other ids of its call.
        fresh = {k: v for k, v in recovery.expire(kept, ctx.started).items()
                 if is_plain_id(k)}
        if len(fresh) != len(kept):
            ctx.recover[entity] = fresh
            aged.append(entity)
    pairs: set[tuple[str, str]] = set()
    for entity in entities:
        pairs |= recovery.parents(ctx.recover[entity], mirrored)
    present: set[tuple[str, str]] = set()
    if pairs or aged:
        async with ctx.page() as db:
            if pairs:
                rows = (await db.execute(text(_RECOVERABLE_SQL), {
                    "org": ctx.org, "src": EXT_SOURCE,
                    "modules": sorted({m for m, _ in pairs}),
                    "ids": sorted({i for _, i in pairs}),
                })).fetchall()
                present = {(str(r.module), str(r.ext_id)) for r in rows} & pairs
            for entity in aged:
                await _save_recover(ctx, db, entity)
    reading = True
    for entity in entities:
        ids = recovery.recoverable(ctx.recover[entity], present)
        if recovery.paused(ctx.recover_paused.get(entity), ctx.started):
            continue  # a refused read waits for READ_PAUSE, and costs nothing
        if reading and ids:
            reading = await _read_kept(ctx, entity, ids)
    for entity in entities:
        if ctx.recover_overflow.get(entity) and _overflow_ready(ctx, entity, mirrored):
            await _queue_overflow(ctx, entity)


async def _read_kept(ctx: _Ctx, entity: str, ids: list[str]) -> bool:
    """Read the kept activities ``ids`` by id and write them, one page for
    each call. False when the step stopped at the reserve.

    An id that the answer lacks is asked once more in a later call, so a
    short answer loses nothing. An id that the second call lacks too is gone
    in the provider, and it leaves the list. A failure that is not fatal keeps
    the list for the next run, and pauses the reads by ids of the entity for
    ``recovery.READ_PAUSE``. A plain HTTP 401 and an untrusted host fail the
    run, as they do in the changed pass (:func:`_skip_module`).

    A kept id that a read returns and that stays on the list (it fails to
    write, or it drops again) spends one try. At :data:`RETRY_LIMIT` tries it
    leaves the list, as a failed record leaves the retry list of a pass. A
    read of an activity that this run dropped takes that drop back out of
    ``activity_drops``: the record is stored now, or the drop counts again.
    """
    queue = list(ids)
    asked: set[str] = set()
    while queue:
        if _budget_low(ctx, MODULES_RESERVE):
            _log.info("crm.sync.recover_paused entity=%s reason=reserve", entity)
            return False
        chunk, queue = queue[:IDS_PER_CALL], queue[IDS_PER_CALL:]
        try:
            records = await ctx.call(lambda s, c=tuple(chunk): s.list_by_ids(entity, c))
        except (NotConnected, Stopped, ModeChanged):
            raise
        except SourceError as exc:
            if _fatal(exc) or isinstance(exc, UntrustedHost) or (
                not isinstance(exc, SourceScopeError) and "HTTP 401" in str(exc)
            ):
                raise
            _log.warning("crm.sync.recover_unreadable entity=%s error=%s",
                         entity, error_code(exc))
            ctx.recover_paused[entity] = _iso(ctx.started)
            async with ctx.page() as db:
                await _save_recover(ctx, db, entity)
            return True
        ctx.recover_paused[entity] = None
        got = {r.ext_id for r in records}
        missing = [i for i in chunk if i not in got]
        gone = {i for i in missing if i in asked}
        asked.update(chunk)
        queue = [i for i in missing if i not in gone] + queue
        if records and ctx.owners is None:
            await ctx.load_owners()
        async with ctx.page() as db:
            # Inside the page: a failed page takes the counts back too.
            _net_run_drops(ctx, entity, got)
            kept_before = dict(ctx.recover[entity])
            await _apply_records(ctx, db, entity, records)
            _count_recovered(ctx, kept_before, ctx.recover[entity], got)
            _spend_tries(ctx, entity, got, gone)
            await _save_recover(ctx, db, entity)
    return True


def _net_run_drops(ctx: _Ctx, entity: str, got: set[str]) -> None:
    """Take back the drop of each activity in ``got`` that this run dropped
    and kept. A read that stores it leaves the drop out, and a read that
    drops it again counts it again, so the run counts each loss once."""
    drops = ctx.counts.get(ACTIVITY_DROPS_KEY)
    for ext_id in got:
        name = ctx.run_drops.pop((entity, ext_id), None)
        if name is None or not isinstance(drops, dict) or not drops.get(name):
            continue
        drops[name] = int(drops[name]) - 1
        if drops[name] <= 0:
            del drops[name]


def _count_recovered(
    ctx: _Ctx,
    before: dict[str, list[str]],
    after: dict[str, list[str]],
    got: set[str],
) -> None:
    """Count each kept activity that a read by ids linked (CRM-Q24 item 9).

    A read takes an id off the list when it stores the record, and keeps it
    when the record fails or drops again (``_keep_dropped``). So an id of
    ``got`` that was on the list before the write, and is not after it, is
    linked now. It counts under ``activity_recovered``, by the parent module
    of its entry. A number only, never an id.
    """
    for ext_id in got:
        entry = before.get(ext_id)
        if entry is None or ext_id in after:
            continue
        recovered = ctx.counts.setdefault(ACTIVITY_RECOVERED_KEY, {})
        recovered[entry[0]] = int(recovered.get(entry[0]) or 0) + 1


def _spend_tries(ctx: _Ctx, entity: str, got: set[str], gone: set[str]) -> None:
    """Count one try for each id that a read returned and that is still on
    the list. An id at :data:`RETRY_LIMIT` tries leaves the list, and so does
    each id in ``gone``. The log gets the id only."""
    kept = dict(ctx.recover[entity])
    tries = dict(ctx.recover_tries.get(entity) or {})
    for ext_id in gone:
        kept.pop(ext_id, None)
    for ext_id in got:
        if ext_id not in kept:
            continue
        tries[ext_id] = tries.get(ext_id, 0) + 1
        if tries[ext_id] >= RETRY_LIMIT:
            _log.warning("crm.sync.recover_expired entity=%s ext_id=%s", entity, ext_id)
            kept.pop(ext_id)
    ctx.recover[entity] = kept
    ctx.recover_tries[entity] = {k: v for k, v in tries.items() if k in kept}


def _overflow_ready(ctx: _Ctx, entity: str, mirrored: frozenset[str]) -> bool:
    """True when an overflow of ``entity`` may queue its full read now.

    The first import of the entity is done, each mirrored module that its
    list names, and each module of a drop that overflowed, has had its first
    import, is not mid-read, is not unavailable (CRM-Q15) and is not held
    (CRM-Q16). The
    marker row exists, and the last
    overflow read of the entity was queued more than ``recovery.OVERFLOW_EVERY``
    ago. A full read before that would drop the same activities again.
    """
    if _row(ctx, changed_module(entity)).initial_done_at is None:
        return False
    # The modules of the list AND of the drops that overflowed. The list can
    # expire in the run that OVERFLOW_EVERY lapses, and an empty list names no
    # module, so the overflowed modules must hold the guard on their own.
    named = recovery.modules_named(ctx.recover.get(entity) or {})
    named |= ctx.recover_overflow_modules.get(entity) or set()
    for module in named & mirrored:
        module_entity = ctx.mapping.module_entity(module)
        target = _row(ctx, changed_module(module_entity))
        if target.initial_done_at is None:
            return False
        if (target.state or {}).get("unavailable") or count_key(module_entity) in ctx.held:
            # ``_mark_unavailable`` stamps ``initial_done_at`` too, and a held
            # module may have imported before its hold. Neither gains a
            # record, so a full read now would drop the same activities again,
            # every 7 days, for ever.
            return False
        if (target.state or {}).get("in_progress"):
            # A module that came back may stop mid-read at MODULES_RESERVE. Its
            # records are not all in yet, so a full read now drops the same
            # activities again and holds the overflow for 7 more days.
            return False
    marker = ctx.cursors.get(ACTIVITY_BACKFILL_ROW)
    if marker is None:
        return False
    last = ((marker.state or {}).get("overflow_at") or {}).get(entity)
    return recovery.overflow_due(last, ctx.started)


async def _queue_overflow(ctx: _Ctx, entity: str) -> None:
    """Queue one full read of ``entity`` for an overflow, through the re-read
    list. The marker row, the re-read list and the cleared overflow mark move
    in ONE transaction."""
    marker = _row(ctx, ACTIVITY_BACKFILL_ROW)
    state = dict(marker.state or {})
    overflow_at = {**(state.get("overflow_at") or {}), entity: _iso(ctx.started)}
    saved = CursorRow(
        ACTIVITY_BACKFILL_ROW, marker.last_pulled_at, {**state, "overflow_at": overflow_at},
        marker.initial_done_at or ctx.started, marker.last_reconciled_at,
    )
    ctx.recover_overflow[entity] = False
    ctx.recover_overflow_modules[entity] = set()
    async with ctx.page() as db:
        await _add_rereads(ctx, db, {entity})
        await _save_cursor(ctx, db, saved, "ok")
        await _save_recover(ctx, db, entity)
    ctx.cursors[ACTIVITY_BACKFILL_ROW] = saved
    _log.info("crm.sync.recover_overflow_queued entity=%s", entity)


async def _finish(
    ctx: _Ctx, status: str, error: str | None, *, connection_synced: bool,
) -> None:
    async with tenant_session(ctx.org) as db:
        await runs.finish(
            db, ctx.org, ctx.handle.run_id, status, error, ctx.counts, ctx.estimate,
            ctx.credits,
        )
        if connection_synced:
            await store.mark_synced(db, ctx.org, ctx.handle.connection_id)


async def execute(
    handle: RunHandle,
    *,
    should_stop: Callable[[], bool] = lambda: False,
    credit_budget: int | None = None,
) -> RunResult:
    """Run the sync that :func:`acquire` locked, and close its row.

    It never raises for a failure of the run. It writes the failure to the row
    as a status and a safe code. ``credit_budget`` overrides the default
    budget, for a test. With none, a final sync takes its own budget
    (``handle.credit_budget``, CRM-Z10b round 5). A budget that is not the
    default skips only the discovery allowance. :data:`CREDITS_FLOOR` holds
    for every run.
    """
    if credit_budget is None:
        credit_budget = handle.credit_budget  # the final sync's own (round 5)
    ctx = _Ctx(handle, should_stop=should_stop, credit_budget=credit_budget)
    status, error = runs.STATUS_OK, None
    try:
        await _execute(ctx)
    except RunLost:
        _log.warning("crm.sync.run_lost run=%s", handle.run_id)
        return RunResult(handle.run_id, handle.kind, runs.STATUS_FAILED, "stale",
                         ctx.counts, ctx.credits)
    except asyncio.CancelledError:
        await asyncio.shield(_finish(ctx, runs.STATUS_STOPPED, "shutdown",
                                     connection_synced=False))
        raise
    except Exception as exc:
        error = error_code(exc)
        stopped = isinstance(
            exc, NeedsReconnect | BudgetExhausted | Stopped | NotConnected | ModeChanged,
        )
        status = runs.STATUS_STOPPED if stopped else runs.STATUS_FAILED
        if isinstance(exc, NotConnected):
            error = "disconnected"
        # The class only: a message can quote the provider.
        _log.warning("crm.sync.run_ended status=%s error=%s class=%s",
                     status, error, type(exc).__name__)
    try:
        await _finish(ctx, status, error, connection_synced=status == runs.STATUS_OK)
    except Exception as exc:
        _log.error("crm.sync.finish_failed class=%s", type(exc).__name__)
    return RunResult(handle.run_id, handle.kind, status, error, ctx.counts, ctx.credits)


async def run_org(
    org: str,
    *,
    should_stop: Callable[[], bool] = lambda: False,
    credit_budget: int | None = None,
    only: frozenset[str] | None = None,
) -> RunResult:
    """:func:`acquire`, then :func:`execute`. ``only``: see :func:`acquire`."""
    handle = await acquire(org, only=only)
    return await execute(handle, should_stop=should_stop, credit_budget=credit_budget)


__all__ = [
    "CREDITS_FLOOR",
    "DAILY_CREDIT_BUDGET",
    "ENTITY_ORDER",
    "INTERVAL_SECONDS",
    "MODE_SHARE_SQL",
    "SLUGS",
    "SLUG_ORDER",
    "ModeChanged",
    "NotConnected",
    "RunHandle",
    "RunResult",
    "Stopped",
    "SyncRunning",
    "acquire",
    "count_key",
    "daily_budget",
    "error_code",
    "execute",
    "next_interval",
    "plan",
    "run_org",
]
