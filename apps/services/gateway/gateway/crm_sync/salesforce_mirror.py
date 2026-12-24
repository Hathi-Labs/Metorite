"""The Salesforce mirror: the runner, the claim and the delete of the copy
(WS-MIR MIR-1b, ``crm_connectors.md`` §4.5 to §4.8).

The routes (``routes/integrations_salesforce_mirror.py``) call :func:`start`,
:func:`state` and :func:`delete_copy`. They name no door of the mirror.

**The stores (§4.6).** No new table.

* Records: ``crm_module_records``, ``ext_source = 'salesforce'``, module
  ``SF_<Object>``, through ``core.upsert_module_records_from_source``.
* Fields: ``crm_field_defs``, entity ``module:SF_<Object>``,
  ``source = 'salesforce'``.
* State: ``crm_sync_cursors`` rows whose key starts with ``salesforce:``.
  ``salesforce:lock`` is the run lock, ``salesforce:run`` is the summary of
  the last run, ``salesforce:budget`` is the 24-hour spend, and
  ``salesforce:obj:<Object>`` is the keyset cursor of one object.
  ``salesforce:include`` is the list of objects that an admin chose
  (MIR-2b). No row, or an empty list, means every object.
* The runner writes NO row of ``crm_sync_runs``. The Zoho cutover reads the
  newest row there.

**The lock.** The claim is one short transaction: ``SELECT ... FOR UPDATE``
on ``salesforce:lock``, then ``{run_id, heartbeat}``. A heartbeat older than
15 minutes is stale, and a new claim takes it over. Each page write locks the
same row and checks ``run_id`` in its own transaction, so a run that was
taken over writes nothing. The page, its cursor, the heartbeat and the spend
commit together. No transaction stays open across a request.

**The budget (§4.5).** A run may spend 20 percent of the daily limit of the
org in 24 hours, with a floor of :data:`BUDGET_FLOOR` calls. The runner
passes the calls left into the adapter, which refuses the call that would
pass them. The adapter also stops when Salesforce shows less than 20 percent
of the limit left.

**The credential (§4.1).** The refresh is ``shared_token.fresh_credential``
over ``api_egress.refresher(SALESFORCE)``, so the chat and the mirror share
one token. Before the first request, the run refuses a row whose plain
``api_domain`` differs from the sealed one, and checks the host with
``call.check_host``.

**The source of the copy (MIR-12a, §7.3 MS1 and MS2).** Each run writes the
sealed ``api_domain`` of the connection into ``salesforce:run`` and into each
``salesforce:obj:<Object>`` cursor, as ``source_host``. The host comes from
the sealed credential only, never from a request. A run whose sealed host
differs from a stored ``source_host`` stops with :data:`SOURCE_CHANGED`
before its first read of an object. It writes no record, no field and no
object cursor. A copy with no ``source_host`` counts as changed. Only the
delete of the copy or the CRM start over clears the stored hosts, because
each deletes ``salesforce:run`` and every object cursor. A refresh that
brings another host raises :class:`SourceChanged` in the refresh itself
(:func:`_same_host`), so no request goes with that credential. Each write
after a Salesforce call checks the host again (:func:`_check_source`).

**The Salesforce org of the copy (MIR-4, §7.4 MR5).** A sandbox refresh keeps
the host and makes a new org. So each run also writes the sealed org id of
the token answer (``connect.META_SOURCE_ORG_ID``) into ``salesforce:run`` and
into each object cursor, as ``source_org_id``, and every check above compares
it beside the host. A credential with no org id asks for a new token once
(:func:`_needs_refresh`), and a run whose credential still has none stops
with :data:`ORG_ID_UNKNOWN`, which a later sync repairs. Only a real change
of the host or the org gives :data:`SOURCE_CHANGED`, the one code whose next
step deletes the copy. The chat reader
(``crm_sync/salesforce_mirror_read.py``) compares both too.

**Logs.** A log line holds an object name, a count and a code. It holds no
record value, no field value, no host, no token and no secret.

**The deletes (MIR-1c, §4.4).** After the read of changes, each object reads
its delete feed (``list_deleted``) from ``del_since`` and ``del_after`` of its
``salesforce:obj:`` state. When all objects are read, each object runs the id
walk once in 24 hours. The walk stamps ``ext_seen_at``, and after a complete
walk a row goes only when two walks missed it, by the rule of
``engine._drop_stale``. ``salesforce_scheduler.py`` starts a run on a
schedule, through :func:`start`.

**The include list (MIR-2b).** :func:`set_include` writes the object names
that an admin chose into ``salesforce:include``. Each name must be in the
``discovered`` list of the last run, so the route makes no Salesforce call.
With a list, a run reads only the included objects that discovery returned.
An object left out keeps its rows, its fields and its cursor, and its delete
feed and its id walk do not run. When an admin puts it back,
:func:`set_include` clears its walk keys. Then two new complete walks must
miss a row before the row goes. The delete of the copy and the CRM start
over remove the list. A setup change keeps it.

One limit of this slice. Each JSON answer is parsed on the event loop by the
adapter.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import uuid
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_common import get_logger
from acb_common.db import tenant_session
from sqlalchemy import text

from gateway.connections import shared_token, store
from gateway.crm_sources.base import (
    BudgetExhausted,
    NeedsReconnect,
    SourceCredential,
    SourceCursor,
    SourceError,
    SourceRecord,
    UntrustedHost,
)
from gateway.crm_sync import runs
from gateway.crm_sync.engine import MODULE_WALK_GAP, REFUSE_FRACTION, REFUSE_MIN_ROWS
from gateway.crm_sync.runs import CursorRow, RunLost
from gateway.routes.crm.core import (
    delete_module_records_from_source,
    mark_module_records_seen_from_source,
    savepoint,
    upsert_module_records_from_source,
)

_log = get_logger("crm.salesforce_mirror")

#: The ``ext_source`` of each mirrored row, and the ``source`` of each field.
EXT_SOURCE = "salesforce"
#: The module of an object is ``SF_<Object>``. The prefix keeps a Salesforce
#: object apart from a Zoho module with the same name (§4.6).
MODULE_PREFIX = "SF_"
#: Each cursor key of the mirror starts with it.
KEY_PREFIX = "salesforce:"
LOCK_KEY = f"{KEY_PREFIX}lock"
RUN_KEY = f"{KEY_PREFIX}run"
BUDGET_KEY = f"{KEY_PREFIX}budget"
OBJECT_KEY_PREFIX = f"{KEY_PREFIX}obj:"
#: The objects that an admin chose (MIR-2b). State ``{"objects": [names]}``.
INCLUDE_KEY = f"{KEY_PREFIX}include"
#: The most names in the include list.
INCLUDE_MAX = 500
#: The most characters of an object label that the state keeps (MIR-2d).
LABEL_MAX = 120
#: The skip code of an included name that the last discovery did not return.
NOT_DISCOVERED = "not_discovered"

#: The connection of API-11 (``api_connections.md`` §2.13).
PROVIDER = "api:salesforce"
OWNING_APP = "integrations"

#: A heartbeat older than this is a dead run (§4.6).
STALE_AFTER = timedelta(minutes=15)
#: The most Salesforce runs at once in one gateway process (§4.8).
MAX_RUNS = 2
#: The share of the daily limit that a mirror may spend in 24 hours, and the
#: floor of that spend (§4.5).
BUDGET_PERCENT = 20
BUDGET_FLOOR = 500

STATUS_RUNNING = "running"
STATUS_OK = "ok"
STATUS_STOPPED = "stopped"
STATUS_FAILED = "failed"

#: The code of a run whose connection names another Salesforce org than the
#: copy (MIR-12a, MS2).
SOURCE_CHANGED = "source_changed"
#: The code of a credential that Metorite cannot open or use (MR5). A new
#: connect repairs it, and the copy stays.
CREDENTIAL_UNREADABLE = "credential_unreadable"
#: The code of a credential that names no Salesforce org id (MR5). The next
#: sync asks for a new token, which names it, and the copy stays.
ORG_ID_UNKNOWN = "org_id_unknown"
#: The stop code of a connection that only a new connect repairs.
NEEDS_RECONNECT = "needs_reconnect"
#: The code of a copy on the same host that names no org id, because a build
#: before MIR-4 made it (MR5). A sandbox refresh keeps the host and makes a
#: new org, so the runner cannot adopt the org id of the credential: it might
#: be another org. Only a delete of the copy repairs it.
COPY_ORG_UNKNOWN = "copy_org_unknown"
_RECONNECT_STEP = (
    "The stored Salesforce credential does not work. An admin connects "
    "Salesforce again. Do not delete the copy.")

#: The next step of a stop code that only an admin can clear. The state
#: route shows it beside the code. It names no host and no record.
NEXT_STEPS: dict[str, str] = {
    SOURCE_CHANGED: (
        "The Salesforce connection now names another Salesforce org than the "
        "copy. Delete the copy, then sync again."),
    CREDENTIAL_UNREADABLE: _RECONNECT_STEP,
    NEEDS_RECONNECT: _RECONNECT_STEP,
    COPY_ORG_UNKNOWN: (
        "A sync is not enough to repair this. The copy names no Salesforce "
        "org, because an older build made it. To read the copy again, an "
        "admin deletes the copy, then syncs again."),
    ORG_ID_UNKNOWN: (
        "The Salesforce connection does not name its Salesforce org yet. A sync "
        "asks Salesforce for a new token that names it. If this stays after a "
        "sync, an admin connects Salesforce again. Do not delete the copy."),
}

#: The codes of a stop of the adapter that end the whole run. Any other code
#: of a read of ``User`` means that the connection cannot read users, and the
#: run goes on with no owner.
_RUN_STOP_CODES = frozenset({
    "session_invalid", "disconnected", "transport_error", "egress_refused",
    "redirect", "encoded", "http_429",
})


# ── The flag ────────────────────────────────────────────────────────────────


@functools.lru_cache(maxsize=16)
def _parse_orgs(raw: str) -> frozenset[str]:
    return frozenset(p.strip().lower() for p in raw.split(",") if p.strip())


def mirror_allowed(organization_id: str | None) -> bool:
    """True when ``SALESFORCE_MIRROR_ORGS`` holds the org, or holds ``*``.

    The one reader of the flag. Default OFF, and a fault reads as off. The
    reader runs on each call, so a reload (SIGHUP) applies a change."""
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    listed = listed_orgs()
    return "*" in listed or org in listed


def listed_orgs() -> frozenset[str]:
    """The entries of ``SALESFORCE_MIRROR_ORGS``, in lower case (MIR-1c).

    :func:`mirror_allowed` reads the flag through it, and the schedule reads
    it to know which orgs to look at. ``*`` is one entry. Empty, or a fault,
    gives no entry."""
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "salesforce_mirror_orgs", "") or "")
    except Exception:
        return frozenset()
    return _parse_orgs(raw)


# ── Refusals that a route turns into a status ───────────────────────────────


class NoConnection(Exception):
    """The org has no connected Salesforce connection."""


class RunActive(Exception):
    """A Salesforce run of the org holds the lock."""


class TooManyRuns(Exception):
    """This process runs :data:`MAX_RUNS` Salesforce runs already."""


class SourceChanged(Exception):
    """The credential of the run names another source than the copy (MS2,
    MR5). *code* says why: :data:`SOURCE_CHANGED`,
    :data:`CREDENTIAL_UNREADABLE`, :data:`ORG_ID_UNKNOWN` or
    :data:`COPY_ORG_UNKNOWN`."""

    def __init__(self, code: str = SOURCE_CHANGED) -> None:
        super().__init__(code)
        self.code = code


def source_problem(host: str | None, org_id: str | None) -> str | None:
    """The code of a sealed source that no compare can prove, or None: a
    credential with no host is :data:`CREDENTIAL_UNREADABLE`, and one with no
    org id is :data:`ORG_ID_UNKNOWN`. The runner and the chat reader share it."""
    if host is None:
        return CREDENTIAL_UNREADABLE
    if org_id is None:
        return ORG_ID_UNKNOWN
    return None


def copy_problem(sealed: tuple[str | None, str | None],
                 stored: list[tuple[str | None, str | None]]) -> str | None:
    """The code of a copy whose stored ``(source_host, source_org_id)`` pairs
    do not prove the *sealed* source, or None (MR5). The runner and the chat
    reader share it.

    Another host, a missing host or another org id is :data:`SOURCE_CHANGED`.
    The same host with no stored org id is :data:`COPY_ORG_UNKNOWN`: a copy
    of a build before MIR-4. No code adopts the sealed org id for it, because
    a sandbox refresh keeps the host and makes a new org."""
    host, org_id = sealed
    if any(found != host for found, _org in stored):
        return SOURCE_CHANGED
    if any(found is not None and found != org_id for _host, found in stored):
        return SOURCE_CHANGED
    if any(found is None for _host, found in stored):
        return COPY_ORG_UNKNOWN
    return None


class BadInclude(Exception):
    """The include list is refused. :attr:`code` is ``bad_name``,
    ``too_many`` or ``unknown_object``. The code names no value."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class RunFirst(Exception):
    """No run discovered the objects yet, so no name can be checked."""


# ── The lock row ────────────────────────────────────────────────────────────

_ENSURE_SQL = (
    "INSERT INTO crm_sync_cursors (organization_id, module, last_run_at, last_status, "
    "cursor_state) VALUES (CAST(:org AS uuid), :module, now(), 'ok', '{}'::jsonb) "
    "ON CONFLICT (organization_id, module) DO NOTHING"
)

_LOCK_SQL = (
    "SELECT cursor_state, now() AS db_now FROM crm_sync_cursors "
    "WHERE organization_id = CAST(:org AS uuid) AND module = :module FOR UPDATE"
)

_SET_STATE_SQL = (
    "INSERT INTO crm_sync_cursors (organization_id, module, last_run_at, last_status, "
    "cursor_state) VALUES (CAST(:org AS uuid), :module, now(), :status, "
    "CAST(:state AS jsonb)) ON CONFLICT (organization_id, module) DO UPDATE SET "
    "cursor_state = EXCLUDED.cursor_state, last_run_at = now(), "
    "last_status = EXCLUDED.last_status"
)


def _state_of(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        value = json.loads(value)
    return dict(value) if isinstance(value, Mapping) else {}


def _when(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        found = datetime.fromisoformat(value)
    except ValueError:
        return None
    return found if found.tzinfo is not None else None


async def _lock_row(db: Any, org: str, module: str) -> tuple[dict[str, Any], datetime]:
    """Lock the row *module* of *org*, made first when it is absent, and give
    its state and the time of the database.

    A row that a start over deleted while this waited gives no row, so the
    row is made again and locked again."""
    params = {"org": org, "module": module}
    for _ in range(3):
        await db.execute(text(_ENSURE_SQL), params)
        row = (await db.execute(text(_LOCK_SQL), params)).first()
        if row is not None:
            return _state_of(row.cursor_state), row.db_now
    raise RunLost("the lock row of the Salesforce mirror went away")


def _active(lock: Mapping[str, Any], db_now: datetime) -> bool:
    """True when *lock* names a run whose heartbeat is not stale."""
    beat = _when(lock.get("heartbeat"))
    return bool(lock.get("run_id")) and beat is not None and beat > db_now - STALE_AFTER


async def _set_state(db: Any, org: str, module: str, state: Mapping[str, Any],
                     status: str = "ok") -> None:
    await db.execute(text(_SET_STATE_SQL), {
        "org": org, "module": module, "state": json.dumps(state, default=str),
        "status": status,
    })


_PEEK_SQL = (
    "SELECT cursor_state, now() AS db_now FROM crm_sync_cursors "
    "WHERE organization_id = CAST(:org AS uuid) AND module = :module"
)


async def run_active(db: Any, org: str, *, lock: bool = True) -> bool:
    """Lock ``salesforce:lock`` of *org* in the caller's transaction, and say
    whether a live run holds it.

    The CRM start over and the delete of the copy call it first, so a page
    write of a run waits for them, and then finds no lock of its own. With
    ``lock=False`` it only reads, and makes no row: an early check before a
    step that no answer can undo."""
    if not lock:
        row = (await db.execute(text(_PEEK_SQL), {"org": org, "module": LOCK_KEY})).first()
        return row is not None and _active(_state_of(row.cursor_state), row.db_now)
    state, db_now = await _lock_row(db, org, LOCK_KEY)
    return _active(state, db_now)


async def claim(org: str, run_id: str) -> bool:
    """Take the run lock of *org* for *run_id*, in one short transaction.

    False when a live run holds it. A stale heartbeat is taken over."""
    async with tenant_session(org) as db:
        lock, db_now = await _lock_row(db, org, LOCK_KEY)
        if _active(lock, db_now):
            return False
        await _set_state(db, org, LOCK_KEY,
                         {"run_id": run_id, "heartbeat": db_now.isoformat()}, STATUS_RUNNING)
    return True


async def _owned(db: Any, org: str, run_id: str) -> datetime:
    """Check that *run_id* still holds the lock, and beat. Else :class:`RunLost`."""
    lock, db_now = await _lock_row(db, org, LOCK_KEY)
    if lock.get("run_id") != run_id:
        raise RunLost("the Salesforce run lock was taken over")
    await _set_state(db, org, LOCK_KEY,
                     {"run_id": run_id, "heartbeat": db_now.isoformat()}, STATUS_RUNNING)
    return db_now


# ── The budget (§4.5) ───────────────────────────────────────────────────────


def _hour(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H")


def _window(hours: Mapping[str, Any], db_now: datetime) -> dict[str, int]:
    """The hour buckets of the last 24 hours. The bucket of the hour 24
    hours ago stays too, so the sum errs on the high side."""
    oldest = (db_now - timedelta(hours=24)).astimezone(UTC).replace(
        minute=0, second=0, microsecond=0)
    kept: dict[str, int] = {}
    for key, value in hours.items():
        try:
            start = datetime.strptime(key, "%Y-%m-%dT%H").replace(tzinfo=UTC)
        except (TypeError, ValueError):
            continue
        if start >= oldest and isinstance(value, int) and not isinstance(value, bool):
            kept[key] = max(value, 0)
    return kept


def allowance(limit: Any) -> int:
    """The calls of 24 hours: 20 percent of the daily *limit*, at least
    :data:`BUDGET_FLOOR`. An unknown limit gives the floor."""
    if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0:
        return max(limit * BUDGET_PERCENT // 100, BUDGET_FLOOR)
    return BUDGET_FLOOR


def budget_view(state: Mapping[str, Any], db_now: datetime) -> dict[str, int | None]:
    """The spend of the last 24 hours, the allowance and the calls left."""
    hours = state.get("hours")
    spent = sum(_window(hours if isinstance(hours, Mapping) else {}, db_now).values())
    limit = state.get("limit") if isinstance(state.get("limit"), int) else None
    most = allowance(limit)
    return {"spent_24h": spent, "allowance": most, "left": max(most - spent, 0),
            "daily_limit": limit}


async def _spend(db: Any, org: str, calls: int, limit: int | None, db_now: datetime) -> None:
    """Add *calls* to the hour of *db_now*, and keep the daily *limit*."""
    state, _ = await _lock_row(db, org, BUDGET_KEY)
    hours = state.get("hours")
    kept = _window(hours if isinstance(hours, Mapping) else {}, db_now)
    if calls > 0:
        key = _hour(db_now)
        kept[key] = kept.get(key, 0) + calls
    out: dict[str, Any] = {"hours": kept}
    known = limit if limit is not None else state.get("limit")
    if isinstance(known, int) and not isinstance(known, bool):
        out["limit"] = known
    await _set_state(db, org, BUDGET_KEY, out)


# ── The record values ───────────────────────────────────────────────────────


def module_of(sobject: str) -> str:
    """The module of a Salesforce object in the mirror tables."""
    return f"{MODULE_PREFIX}{sobject}"


def _object_key(sobject: str) -> str:
    return f"{OBJECT_KEY_PREFIX}{sobject}"


def _clean(value: Any) -> Any:
    """*value* with no NUL in any text. Postgres refuses NUL in ``jsonb``
    and in ``text``."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, dict):
        return {str(k).replace("\x00", ""): _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def _time(value: Any) -> datetime | None:
    from gateway.crm_sources.salesforce import soql

    return soql.parse_time(value)


def _record_values(
    record: SourceRecord, name_field: str | None, owners: Mapping[str, str], link: str | None,
) -> dict[str, Any]:
    fields = _clean(record.fields)
    name = fields.get(name_field) if name_field else None
    owner = owners.get(str(fields.get("OwnerId") or ""))
    return {
        "name": name if isinstance(name, str) else None,
        "owner_email": owner,
        "fields": fields,
        "ext_url": link,
        "ext_created_at": _time(fields.get("CreatedDate")),
        "ext_modified_at": _time(fields.get("LastModifiedDate")) or record.modified_at,
    }


#: The fields of one object. A replay of the same definition changes
#: nothing, not even ``updated_at``. Only a ``salesforce`` row is updated.
_FIELD_DEF_SQL = (
    "INSERT INTO crm_field_defs (entity, key, label, type, options, source, "
    "provider_api_name, position, visible, updated_at) VALUES (:entity, :key, :label, "
    ":type, CAST(:options AS jsonb), 'salesforce', :key, :position, true, now()) "
    "ON CONFLICT (organization_id, entity, key) DO UPDATE SET label = EXCLUDED.label, "
    "type = EXCLUDED.type, options = EXCLUDED.options, position = EXCLUDED.position, "
    "updated_at = now() WHERE crm_field_defs.source = 'salesforce' AND "
    "(crm_field_defs.label, crm_field_defs.type, crm_field_defs.options, "
    "crm_field_defs.position) IS DISTINCT FROM (EXCLUDED.label, EXCLUDED.type, "
    "EXCLUDED.options, EXCLUDED.position)"
)


def _field_def_params(sobject: str, definition: Mapping[str, Any], position: int) -> dict[str, Any] | None:
    key = definition.get("name")
    if not isinstance(key, str) or not key:
        return None
    label = definition.get("label")
    values = definition.get("picklistValues")
    options = [
        {"label": str(v.get("label") or v.get("value") or ""), "value": str(v.get("value") or "")}
        for v in values if isinstance(v, dict)
    ] if isinstance(values, list) and values else None
    return {
        "entity": f"module:{module_of(sobject)}",
        "key": key,
        "label": _clean(label) if isinstance(label, str) and label else key,
        "type": str(definition.get("type") or "string"),
        "options": json.dumps(_clean(options)) if options else None,
        "position": position,
    }


# ── The run ─────────────────────────────────────────────────────────────────


@dataclass
class _Run:
    """One run of one org. Each write is its own transaction."""

    org: str
    run_id: str
    started_at: str
    source: Any = None
    recorded: int = 0
    written: int = 0
    failed: int = 0
    objects: int = 0
    #: MIR-1c: the rows that the delete feed and the id walk removed.
    deleted: int = 0
    skipped: dict[str, str] = field(default_factory=dict)
    owners: dict[str, str] = field(default_factory=dict)
    #: The sealed host of the copy (MS1). Before the check of MS2 it is the
    #: host of the last run, so a stop keeps it.
    source_host: str | None = None
    #: The sealed Salesforce org id of the copy (MR5), kept as the host is.
    source_org_id: str | None = None
    #: MIR-2b: the include list that the run read at its start, or ``None``
    #: for every object.
    include: frozenset[str] | None = None
    #: MIR-2b: the sorted object names of the discovery. Before the
    #: discovery it is the list of the last run, so a stop keeps it.
    discovered: list[str] | None = None
    #: MIR-2d: ``{api name: label}`` of the discovery, for the names in
    #: ``discovered`` only. It follows ``discovered`` like the list does.
    labels: dict[str, str] = field(default_factory=dict)

    @contextlib.asynccontextmanager
    async def tx(self) -> AsyncIterator[tuple[Any, datetime]]:
        """One transaction that holds the lock of this run, and records the
        calls spent since the last one."""
        async with tenant_session(self.org) as db:
            db_now = await _owned(db, self.org, self.run_id)
            yield db, db_now
            await self._record_spend(db, db_now)

    async def _record_spend(self, db: Any, db_now: datetime) -> None:
        src = self.source
        if src is None:
            return
        calls = int(src.credits_used) - self.recorded
        usage = src.api_usage
        await _spend(db, self.org, calls, usage[1] if usage else None, db_now)
        self.recorded += calls

    def summary(self, status: str, code: str | None, finished_at: str | None) -> dict[str, Any]:
        src = self.source
        return {
            "run_id": self.run_id,
            "status": status,
            "code": code,
            "started_at": self.started_at,
            "finished_at": finished_at,
            "objects": self.objects,
            "written": self.written,
            "failed": self.failed,
            "deleted": self.deleted,
            "rows_partial": int(getattr(src, "rows_partial", 0) or 0),
            "calls": int(getattr(src, "credits_used", 0) or 0),
            "skipped": dict(sorted(self.skipped.items())),
            "source_host": self.source_host,
            "source_org_id": self.source_org_id,
            "discovered": self.discovered,
            "labels": self.labels,
        }


def _refresh_for(org: str, row_id: str) -> Any:
    """The ``refresh`` of the adapter (§4.1): the stored token of the API-11
    row, refreshed and stored when due."""
    from gateway.connections import api_egress
    from gateway.connections.api.salesforce import SALESFORCE
    from gateway.crm_sources.zoho import auth

    async def _refresh() -> SourceCredential | None:
        return await shared_token.fresh_credential(
            org, provider=PROVIDER, owning_app=OWNING_APP,
            refresh=api_egress.refresher(SALESFORCE),
            needs_refresh=_needs_refresh, now=auth.utcnow,
            accept=lambda found: found.id == row_id,
        )

    return _refresh


def _needs_refresh(credential: SourceCredential, now: datetime) -> bool:
    """``auth.needs_refresh``, and also True for a credential with no sealed
    Salesforce org id (MR5). A token from before MIR-4 holds none, and one
    new token seals it."""
    from gateway.connections.api import connect
    from gateway.crm_sources.zoho import auth

    return auth.needs_refresh(credential, now) or not credential.provider_meta.get(
        connect.META_SOURCE_ORG_ID)


async def _source_for(org: str, budget: int) -> Any:
    """The adapter of *org*, or a stop code.

    It reads the stored credential, refuses a row whose plain host differs
    from the sealed one, and checks the host by the rule of API-11."""
    from gateway.connections import api as api_templates
    from gateway.connections.api import call
    from gateway.connections.api.salesforce import SALESFORCE
    from gateway.crm_sources.salesforce import SalesforceSource
    from gateway.crm_sources.zoho import auth

    async with tenant_session(org) as db:
        row = await store.get(db, org, PROVIDER, OWNING_APP)
    if row is None or row.status != store.STATUS_CONNECTED:
        return "disconnected"
    refresh = _refresh_for(org, row.id)
    try:
        credential = await refresh()
    except NeedsReconnect:
        return "needs_reconnect"
    except SourceError:
        return "refresh_failed"
    if credential is None:
        return "disconnected"
    domain = credential.provider_meta.get(auth.META_API_DOMAIN)
    if row.provider_meta.get(auth.META_API_DOMAIN) != domain:
        return "untrusted_host"
    try:
        call.check_host(SALESFORCE, domain, api_templates.CLIENT_HOSTS)
    except UntrustedHost:
        return "untrusted_host"
    _host, org_id = sealed_source(credential)
    return SalesforceSource(credential, refresh=_same_host(refresh, domain, org_id=org_id),
                            budget=budget)


def _same_host(refresh: Any, host: str, *, org_id: str | None = None) -> Any:
    """*refresh*, guarded (MS2, MR5): a fresh credential whose sealed host is
    not *host*, or whose sealed org id is not *org_id*, raises
    :class:`SourceChanged` in the refresh itself. So the adapter sends no
    request with it, and no answer of the other org comes back to a write, a
    skip or the summary."""

    async def _guarded() -> SourceCredential | None:
        fresh = await refresh()
        found = sealed_source(fresh) if fresh is not None else None
        if found is not None and found != (host, org_id):
            raise SourceChanged(source_problem(*found) or SOURCE_CHANGED)
        return fresh

    return _guarded


# ── The source of the copy (MS1, MS2) ───────────────────────────────────────

#: True when the org holds a Salesforce record or field definition.
_COPY_SQL = (
    "SELECT EXISTS (SELECT 1 FROM crm_module_records WHERE organization_id = "
    "CAST(:org AS uuid) AND ext_source = 'salesforce') OR EXISTS (SELECT 1 FROM "
    "crm_field_defs WHERE organization_id = CAST(:org AS uuid) AND source = 'salesforce')"
)


def _text_of(state: Mapping[str, Any] | None, key: str) -> str | None:
    found = state.get(key) if isinstance(state, Mapping) else None
    return found if isinstance(found, str) and found else None


def _host_of(state: Mapping[str, Any] | None) -> str | None:
    """The ``source_host`` of a stored state, or ``None``."""
    return _text_of(state, "source_host")


def _org_of(state: Mapping[str, Any] | None) -> str | None:
    """The ``source_org_id`` of a stored state, or ``None`` (MR5)."""
    return _text_of(state, "source_org_id")


def stored_source(state: Mapping[str, Any] | None) -> tuple[str | None, str | None]:
    """The ``(source_host, source_org_id)`` of a stored state. The chat
    reader compares it with :func:`sealed_source`."""
    return _host_of(state), _org_of(state)


def sealed_source(credential: Any) -> tuple[str | None, str | None]:
    """The sealed ``api_domain`` and the sealed Salesforce org id of
    *credential*, each ``None`` when absent (MS1, MR5)."""
    from gateway.connections.api import connect
    from gateway.crm_sources.zoho import auth

    meta = getattr(credential, "provider_meta", None)
    return (_text_of(meta, auth.META_API_DOMAIN) if isinstance(meta, Mapping) else None,
            _text_of(meta, connect.META_SOURCE_ORG_ID) if isinstance(meta, Mapping) else None)


def _sealed_host(src: Any) -> str | None:
    """The sealed ``api_domain`` of the credential that *src* holds now. A
    refresh replaces the credential, so each call reads it again."""
    return sealed_source(getattr(src, "credential", None))[0]


def _sealed_org(src: Any) -> str | None:
    """The sealed Salesforce org id of the credential that *src* holds now."""
    return sealed_source(getattr(src, "credential", None))[1]


async def _source_changed(run: _Run, host: str | None,
                          org_id: str | None = None) -> str | None:
    """The code of a copy of *run.org* that does not prove *host* and
    *org_id* (:func:`source_problem`, :func:`copy_problem`), or None.

    The stored sources are the host and org id of the last run and of each
    object cursor. A cursor with no host counts as another source. A record
    or a field of the copy with no stored source counts as another source
    too. The read runs in a transaction that holds the lock of the run."""
    problem = source_problem(host, org_id)
    if problem is not None:
        return problem
    async with run.tx() as (db, _):
        cursors = await runs.read_cursors(db, run.org, OBJECT_KEY_PREFIX)
        copy = bool((await db.execute(text(_COPY_SQL), {"org": run.org})).scalar())
    stored = [(run.source_host, run.source_org_id)] if run.source_host is not None else []
    stored.extend(stored_source(row.state) for row in cursors.values())
    if copy and not stored:
        stored.append((None, None))
    return copy_problem((host, org_id), stored)


def _check_source(run: _Run) -> None:
    """:class:`SourceChanged` when the credential of *run* names another host
    or another Salesforce org than the copy. A refresh during the run can
    change the credential."""
    found = (_sealed_host(run.source), _sealed_org(run.source))
    if found != (run.source_host, run.source_org_id):
        raise SourceChanged(source_problem(*found) or SOURCE_CHANGED)


async def _write_run(run: _Run, status: str, code: str | None, *, final: bool) -> None:
    """Write the summary of *run*. A final write also frees the lock. A run
    that was taken over writes nothing."""
    async with run.tx() as (db, db_now):
        finished = db_now.isoformat() if final else None
        await _set_state(db, run.org, RUN_KEY, run.summary(status, code, finished), status)
        if final:
            await _set_state(db, run.org, LOCK_KEY,
                             {"run_id": None, "heartbeat": db_now.isoformat()}, status)


async def _owners(run: _Run) -> None:
    """The email of each Salesforce user who is an active member of the org.
    A refused read of ``User`` leaves the owners empty, and the run goes on."""
    from gateway.crm_sources.salesforce.client import STOP_CODES, SalesforceStop

    try:
        users = await run.source.list_users()
    except SalesforceStop as exc:
        if exc.code in STOP_CODES or exc.code in _RUN_STOP_CODES or exc.code.startswith("http_5"):
            raise
        _log.info("crm.salesforce_mirror.users_unreadable code=%s", exc.code)
        return
    async with tenant_session(run.org) as db:
        members = await runs.member_emails(db, run.org)
    for user in users:
        email = user.fields.get("Email")
        if isinstance(email, str) and email.strip().lower() in members:
            run.owners[user.ext_id] = email.strip().lower()


async def _field_defs(run: _Run, sobject: str) -> None:
    definitions = await run.source.list_field_defs(sobject)
    _check_source(run)
    async with run.tx() as (db, _):
        for position, definition in enumerate(definitions):
            params = _field_def_params(sobject, definition, position)
            if params is not None:
                await db.execute(text(_FIELD_DEF_SQL), params)


def _cursor_of(row: CursorRow | None) -> tuple[SourceCursor | None, dict[str, Any]]:
    state = dict(row.state or {}) if row is not None else {}
    since = _when(state.get("since"))
    after = state.get("after") if isinstance(state.get("after"), str) else None
    if since is None and after is None:
        return None, state
    return SourceCursor(since=since, page_token=after), state


async def _read_object(run: _Run, sobject: str) -> None:
    """Read one object page by page from its cursor. Each page, its cursor,
    the heartbeat and the spend commit in one transaction."""
    src = run.source
    described = await src.described(sobject)
    name_field = next(
        (str(d["name"]) for d in described.defs if d.get("nameField") is True and d.get("name")),
        None)
    module = module_of(sobject)
    key = _object_key(sobject)
    async with tenant_session(run.org) as db:
        found = await runs.read_cursors(db, run.org, key)
    row = found.get(key)
    cursor, state = _cursor_of(row)
    if state.get("keyset") not in (None, described.keyset):
        # The describe names another keyset now, so the stored cursor is of
        # the wrong kind. The object is read again from its start.
        cursor = None
    initial_done = row.initial_done_at if row is not None else None
    while True:
        page = await src.list_changed(sobject, cursor)
        last = page.records[-1] if page.records else None
        nxt = page.next_cursor
        nxt_state: SourceCursor | None
        if nxt is None and last is not None:
            # The object ends on this page. The cursor is its last row, so the
            # next run reads only what changed after it.
            since = None if described.keyset == "Id" else last.modified_at
            if described.keyset == "Id" or since is not None:
                nxt_state = SourceCursor(since=since, page_token=last.ext_id)
            else:
                nxt_state = cursor
        else:
            nxt_state = nxt if nxt is not None else cursor
        _check_source(run)
        async with run.tx() as (db, db_now):
            for record in page.records:
                values = _record_values(record, name_field, run.owners,
                                        src.deep_link(sobject, record.ext_id))
                try:
                    async with savepoint(db):
                        written = await upsert_module_records_from_source(
                            db, EXT_SOURCE, module, record.ext_id, values)
                except Exception as exc:  # one bad record must not lose the page
                    run.failed += 1
                    _log.warning("crm.salesforce_mirror.record_failed sobject=%s error=%s",
                                 sobject, type(exc).__name__)
                    continue
                run.written += int(written)
            done = nxt is None
            if done and initial_done is None:
                initial_done = db_now
            state = {
                **{k: v for k, v in state.items() if k not in ("since", "after", "skipped")},
                "since": nxt_state.since.isoformat() if nxt_state and nxt_state.since else None,
                "after": nxt_state.page_token if nxt_state else None,
                "done": bool(state.get("done")) or done,
                "keyset": described.keyset,
                "source_host": run.source_host,
                "source_org_id": run.source_org_id,
                "secret_fields": int(described.secret_fields),
                "secret_field_names": list(described.secret_field_names),
            }
            if done:
                state["read_at"] = db_now.isoformat()
            await runs.write_cursor(db, run.org, CursorRow(
                key, nxt_state.since if nxt_state else None, state, initial_done, None,
            ), "ok")
        if nxt is None:
            _log.info("crm.salesforce_mirror.object_read sobject=%s rows=%s",
                      sobject, len(page.records))
            return
        cursor = nxt


async def _skip(run: _Run, sobject: str, code: str) -> None:
    _check_source(run)
    run.skipped[sobject] = code
    key = _object_key(sobject)
    async with run.tx() as (db, _):
        found = await runs.read_cursors(db, run.org, key)
        row = found.get(key)
        state = {**(dict(row.state or {}) if row is not None else {}), "skipped": code,
                 "source_host": run.source_host, "source_org_id": run.source_org_id}
        await runs.write_cursor(db, run.org, CursorRow(
            key, row.last_pulled_at if row else None, state,
            row.initial_done_at if row else None, None), "skipped")


#: The modules of the other sources that start with the Salesforce prefix.
_TAKEN_SQL = (
    "SELECT DISTINCT module FROM crm_module_records "
    "WHERE organization_id = CAST(:org AS uuid) AND ext_source <> 'salesforce' "
    "AND module LIKE 'SF\\_%'"
)


async def _taken_modules(org: str) -> frozenset[str]:
    """The module names that a Zoho setup of *org* holds already: each module
    of the latest Zoho profile, and each module of a Zoho row.

    A Salesforce object whose ``SF_<Object>`` is one of them is skipped with
    ``name_taken``. Else a CRM tool that reads that Zoho module would show the
    Salesforce rows and fields too (§4.7)."""
    from gateway.crm_sync import profiles

    async with tenant_session(org) as db:
        latest = await profiles.latest(db, org)
        rows = (await db.execute(text(_TAKEN_SQL), {"org": org})).fetchall()
    names = {str(r.module) for r in rows}
    profile = latest.profile if latest is not None else None
    modules = profile.get("modules") if isinstance(profile, dict) else None
    for entry in modules if isinstance(modules, list) else []:
        name = entry.get("api_name") if isinstance(entry, dict) else None
        if isinstance(name, str):
            names.add(name)
    return frozenset(names)


# ── The delete feed and the id walk (MIR-1c, §4.4) ──────────────────────────

#: The keys of the delete feed in the ``salesforce:obj:<Object>`` state:
#: the keyset cursor of ``list_deleted``, the keyset it was taken with, and
#: ``none`` when the object has no delete feed.
DEL_SINCE = "del_since"
DEL_AFTER = "del_after"
DEL_KEYSET = "del_keyset"
DEL_FEED = "del_feed"

#: The keys of the id walk in the same state. ``walk_prev`` is the start of
#: the last complete walk whose delete check passed. ``walk_start``,
#: ``walk_after``, ``walk_count`` and ``walk_known`` keep a walk in progress
#: over several runs: its start (the stamp of each row it lists), its last
#: id, the ids it read, and the count of Salesforce at its start (-1 when
#: that count failed). ``walk_done_at`` is the end of the last complete walk,
#: and ``walk_refused`` is the code of its refusal, or absent.
WALK_PREV = "walk_prev"
WALK_START = "walk_start"
WALK_AFTER = "walk_after"
WALK_COUNT = "walk_count"
WALK_KNOWN = "walk_known"
WALK_DONE = "walk_done_at"
WALK_REFUSED = "walk_refused"
#: Each key of the id walk. :func:`set_include` clears them all when an
#: admin puts an object back in the list.
WALK_KEYS = (WALK_PREV, WALK_START, WALK_AFTER, WALK_COUNT, WALK_KNOWN, WALK_DONE,
             WALK_REFUSED)

#: A walk starts at most once in this time for each object, and two walks
#: closer than this are one strike (the rule of the Zoho walk, task 3870).
WALK_EVERY = MODULE_WALK_GAP


def _whole(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


async def _merge_state(
    db: Any, org: str, key: str, changes: Mapping[str, Any], *, source_host: str | None,
) -> None:
    """Merge *changes* into the state of the row *key*, in the caller's
    transaction. A ``None`` value removes its key. Every other key stays, so
    the cursor of the read of changes stays too.

    *source_host* is the sealed host of the run (MIR-12a, MS1). The merge
    writes it into the state, so each write of the delete feed and the id
    walk names the source of the copy."""
    found = await runs.read_cursors(db, org, key)
    row = found.get(key)
    state = dict(row.state or {}) if row is not None else {}
    for name, value in changes.items():
        if value is None:
            state.pop(name, None)
        else:
            state[name] = value
    if source_host is not None:
        state["source_host"] = source_host
    await runs.write_cursor(db, org, CursorRow(
        key, row.last_pulled_at if row else None, state,
        row.initial_done_at if row else None, row.last_reconciled_at if row else None), "ok")


async def _object_state(org: str, key: str) -> dict[str, Any]:
    async with tenant_session(org) as db:
        found = await runs.read_cursors(db, org, key)
    row = found.get(key)
    return dict(row.state or {}) if row is not None else {}


async def _read_deleted(run: _Run, sobject: str) -> None:
    """Read the delete feed of one object from its cursor, and delete each
    listed row of the copy. Each page, its deletes and its cursor commit in
    one transaction. An object with no delete feed is not skipped: the id
    walk finds its deletes."""
    from gateway.crm_sources.salesforce.client import SalesforceObjectSkipped

    src = run.source
    described = await src.described(sobject)
    _check_source(run)
    module = module_of(sobject)
    key = _object_key(sobject)
    state = await _object_state(run.org, key)
    since = _when(state.get(DEL_SINCE))
    after = state.get(DEL_AFTER) if isinstance(state.get(DEL_AFTER), str) else None
    cursor: SourceCursor | None = None
    if state.get(DEL_KEYSET) == described.keyset and (since is not None or after is not None):
        cursor = SourceCursor(since=since, page_token=after)
    while True:
        try:
            page = await src.list_deleted(sobject, cursor)
        except SalesforceObjectSkipped as exc:
            if exc.code != "no_delete_feed":
                raise
            _check_source(run)
            async with run.tx() as (db, _):
                await _merge_state(db, run.org, key, {DEL_FEED: "none"},
                                   source_host=run.source_host)
            return
        last = page.records[-1] if page.records else None
        nxt = page.next_cursor
        nxt_state: SourceCursor | None
        if nxt is None and last is not None:
            # The feed ends on this page. Its last row is the next cursor.
            at = None if described.keyset == "Id" else last.modified_at
            keep = described.keyset == "Id" or at is not None
            nxt_state = SourceCursor(since=at, page_token=last.ext_id) if keep else cursor
        else:
            nxt_state = nxt if nxt is not None else cursor
        # MS2: the page names ids of the source. A credential of another
        # host stops the run here, before any row goes.
        _check_source(run)
        async with run.tx() as (db, _):
            removed = await delete_module_records_from_source(
                db, EXT_SOURCE, module, [r.ext_id for r in page.records], org=run.org)
            run.deleted += removed
            await _merge_state(db, run.org, key, {
                DEL_SINCE: nxt_state.since.isoformat() if nxt_state and nxt_state.since else None,
                DEL_AFTER: nxt_state.page_token if nxt_state else None,
                DEL_KEYSET: described.keyset,
                DEL_FEED: None,
            }, source_host=run.source_host)
        if nxt is None:
            if page.records:
                _log.info("crm.salesforce_mirror.deletes_read sobject=%s listed=%s",
                          sobject, len(page.records))
            return
        cursor = nxt


_LOCAL_SQL = (
    "SELECT count(*) AS n FROM crm_module_records WHERE organization_id = CAST(:org AS uuid) "
    "AND ext_source = 'salesforce' AND module = :module"
)
#: The rows that the last complete walk and this walk both missed: the
#: rule of ``engine._drop_stale``.
_STALE_SQL = (
    "SELECT ext_id FROM crm_module_records WHERE organization_id = CAST(:org AS uuid) "
    "AND ext_source = 'salesforce' AND module = :module AND "
    "((ext_seen_at IS NULL AND created_at < :prev) OR ext_seen_at < :prev)"
)


def walk_refusal(local: int, walked: int, known: int | None, stale: int) -> str | None:
    """The code that refuses the delete of a complete walk, or ``None``.

    The ladder of ``engine._drop_stale``: ``count_unknown`` when the count of
    Salesforce is not known, ``empty_walk`` when the walk read nothing while
    rows exist here, ``short_walk`` when it read fewer ids than Salesforce
    counts, and ``large_delete`` for more than 20 percent of more than 10
    rows."""
    if known is None:
        return "count_unknown"
    if local and walked == 0:
        return "empty_walk"
    if walked < known:
        return "short_walk"
    if local > REFUSE_MIN_ROWS and stale > REFUSE_FRACTION * local:
        return "large_delete"
    return None


async def _end_walk(
    run: _Run, db: Any, module: str, start: datetime, prev: datetime | None,
    walked: int, known: int | None,
) -> tuple[datetime | None, str | None]:
    """The delete check of a complete walk. Returns the new ``walk_prev`` and
    the code of a refusal.

    A walk that started less than :data:`WALK_EVERY` after the last complete
    walk is no second strike, so it deletes nothing and keeps ``walk_prev``.
    A refusal keeps the rows and ``walk_prev``."""
    if prev is not None and start - prev < WALK_EVERY:
        return prev, None
    params = {"org": run.org, "module": module}
    local = int((await db.execute(text(_LOCAL_SQL), params)).scalar() or 0)
    stale: list[str] = []
    if prev is not None:
        stale = [str(r.ext_id) for r in
                 (await db.execute(text(_STALE_SQL), {**params, "prev": prev})).fetchall()]
    code = walk_refusal(local, walked, known, len(stale))
    if code is not None:
        _log.warning("crm.salesforce_mirror.walk_refused module=%s code=%s walked=%s "
                     "known=%s local=%s stale=%s", module, code, walked, known, local, len(stale))
        return prev, code
    if stale:
        # MS2: the walk read the ids of the source. Check the host again
        # before the delete, in the transaction of the last page.
        _check_source(run)
        run.deleted += await delete_module_records_from_source(
            db, EXT_SOURCE, module, sorted(stale), org=run.org)
    _log.info("crm.salesforce_mirror.walk_done module=%s walked=%s known=%s dropped=%s",
              module, walked, known, len(stale))
    return start, None


async def _walk_object(run: _Run, sobject: str) -> None:
    """The id walk of one object (§4.4). It starts once in
    :data:`WALK_EVERY`, after the first read of the object is done, and goes
    on from its own state keys. It reads the count of Salesforce at its
    start. Each page stamps ``ext_seen_at`` of the rows it lists, in the
    transaction of the page. The last page runs the delete check."""
    src = run.source
    module = module_of(sobject)
    key = _object_key(sobject)
    state = await _object_state(run.org, key)
    if not state.get("done"):
        return
    start = _when(state.get(WALK_START))
    prev = _when(state.get(WALK_PREV))
    if start is None:
        async with tenant_session(run.org) as db:
            db_now = (await db.execute(text(_NOW_SQL))).scalar()
        last = _when(state.get(WALK_DONE))
        if last is not None and db_now - last < WALK_EVERY:
            return
        known = await src.count_records(sobject)
        _check_source(run)
        async with run.tx() as (db, db_now):
            start = db_now
            await _merge_state(db, run.org, key, {
                WALK_START: start.isoformat(), WALK_AFTER: None, WALK_COUNT: 0,
                WALK_KNOWN: known if known is not None else -1,
            }, source_host=run.source_host)
        walked, after = 0, None
    else:
        walked = _whole(state.get(WALK_COUNT)) or 0
        stored = _whole(state.get(WALK_KNOWN))
        # A walk with no stored count refuses at its end (fail closed).
        known = stored if stored is not None and stored >= 0 else None
        after = state.get(WALK_AFTER) if isinstance(state.get(WALK_AFTER), str) else None
    while True:
        page = await src.list_ids(sobject, SourceCursor(page_token=after) if after else None)
        ids = [r.ext_id for r in page.records]
        done = page.next_cursor is None
        # MS2: before the stamp of this page and before the delete of the
        # last page.
        _check_source(run)
        async with run.tx() as (db, db_now):
            if ids:
                await mark_module_records_seen_from_source(
                    db, EXT_SOURCE, module, ids, start, org=run.org)
            walked += len(ids)
            after = ids[-1] if ids else after
            if not done:
                await _merge_state(db, run.org, key, {WALK_AFTER: after, WALK_COUNT: walked},
                                   source_host=run.source_host)
            else:
                new_prev, code = await _end_walk(run, db, module, start, prev, walked, known)
                await _merge_state(db, run.org, key, {
                    WALK_START: None, WALK_AFTER: None, WALK_COUNT: None, WALK_KNOWN: None,
                    WALK_PREV: new_prev.isoformat() if new_prev else None,
                    WALK_DONE: db_now.isoformat(), WALK_REFUSED: code,
                }, source_host=run.source_host)
        if done:
            return


async def _read_objects(run: _Run) -> None:
    """Discover the objects of the source of *run*, and read each one: its
    fields, its changes and its delete feed. Then run the id walk of each
    object that was read. The walks go after every read of changes, so a
    walk never spends the budget that a read of changes needs (MIR-1c)."""
    from gateway.crm_sources.salesforce.client import SalesforceObjectSkipped

    discovered = await run.source.discover()
    # The check runs before the summary takes any name of the answer, so a
    # run that it stops keeps no object name of another org.
    _check_source(run)
    names = sorted(str(o["name"]) for o in discovered.get("objects") or [])
    run.objects = len(names)
    run.discovered = names
    run.labels = _labels_of(
        {str(o["name"]): o.get("label") for o in discovered.get("objects") or []}, names)
    run.skipped.update({str(s["name"]): str(s["code"]) for s in discovered.get("skipped") or []})
    if run.include:
        # MIR-2b: only the included objects that discovery returned. An
        # object left out keeps its rows, its fields and its cursor.
        for sobject in sorted(run.include.difference(names)):
            run.skipped.setdefault(sobject, NOT_DISCOVERED)
        names = [n for n in names if n in run.include]
    await _write_run(run, STATUS_RUNNING, None, final=False)
    await _owners(run)
    _check_source(run)
    taken = await _taken_modules(run.org)
    read: list[str] = []
    for sobject in names:
        if module_of(sobject) in taken:
            await _skip(run, sobject, "name_taken")
            continue
        try:
            await _field_defs(run, sobject)
            await _read_object(run, sobject)
            await _read_deleted(run, sobject)
        except SalesforceObjectSkipped as exc:
            await _skip(run, sobject, exc.code)
            continue
        read.append(sobject)
    for sobject in read:
        try:
            await _walk_object(run, sobject)
        except SalesforceObjectSkipped as exc:
            await _skip(run, sobject, exc.code)


async def execute(org: str, run_id: str) -> str:
    """Run the mirror of *org* once, as the holder of *run_id*. Returns the
    final status. It never raises, except a cancel."""
    from gateway.crm_sources.salesforce.client import SalesforceStop

    run = _Run(org=org, run_id=run_id, started_at=datetime.now(UTC).isoformat())
    status, code = STATUS_OK, None
    try:
        async with tenant_session(org) as db:
            budget_state, db_now = await _lock_row(db, org, BUDGET_KEY)
            last = (await runs.read_cursors(db, org, RUN_KEY)).get(RUN_KEY)
            chosen = (await runs.read_cursors(db, org, INCLUDE_KEY)).get(INCLUDE_KEY)
        # The host of the last run goes into each summary of this run, so the
        # first write below keeps it for the check of MS2.
        run.source_host = _host_of(last.state if last is not None else None)
        run.source_org_id = _org_of(last.state if last is not None else None)
        # MIR-2b: the list of the last discovery stays until this run finds
        # a new one. The include list holds for the whole run.
        run.discovered = _names_of(last.state.get("discovered") if last is not None else None)
        run.labels = _labels_of(last.state.get("labels") if last is not None else None, run.discovered)
        run.include = frozenset(_include_of(chosen.state if chosen is not None else None)) or None
        left = int(budget_view(budget_state, db_now)["left"] or 0)
        await _write_run(run, STATUS_RUNNING, None, final=False)
        if left <= 0:
            raise BudgetExhausted("The Salesforce mirror budget is spent", used=0, budget=0)
        made = await _source_for(org, left)
        if isinstance(made, str):
            status = STATUS_FAILED if made == "untrusted_host" else STATUS_STOPPED
            code = made
        elif (problem := source_problem(_sealed_host(made), _sealed_org(made))) is not None:
            # MR5: a credential that cannot prove its org changes nothing of
            # the copy. A later sync or connect repairs it.
            raise SourceChanged(problem)
        elif (changed := await _source_changed(
                run, _sealed_host(made), _sealed_org(made))) is not None:
            # MS2: before any read of an object, and before any write of a
            # record, a field or an object cursor.
            raise SourceChanged(changed)
        else:
            run.source_host = _sealed_host(made)
            run.source_org_id = _sealed_org(made)
            run.source = made
            await _read_objects(run)
    except RunLost:
        _log.info("crm.salesforce_mirror.run_lost")
        return "lost"
    except SourceChanged as exc:
        _log.warning("crm.salesforce_mirror.source_changed code=%s", exc.code)
        status, code = STATUS_STOPPED, exc.code
    except BudgetExhausted:
        status, code = STATUS_STOPPED, "budget"
    except SalesforceStop as exc:
        status, code = STATUS_STOPPED, exc.code
    except NeedsReconnect:
        status, code = STATUS_STOPPED, "needs_reconnect"
    except UntrustedHost:
        status, code = STATUS_FAILED, "untrusted_host"
    except SourceError:
        status, code = STATUS_FAILED, "source_error"
    except asyncio.CancelledError:
        await asyncio.shield(_finish(run, STATUS_STOPPED, "cancelled"))
        raise
    except Exception as exc:
        _log.warning("crm.salesforce_mirror.run_failed error=%s", type(exc).__name__)
        status, code = STATUS_FAILED, "error"
    await _finish(run, status, code)
    return status


async def _finish(run: _Run, status: str, code: str | None) -> None:
    try:
        await _write_run(run, status, code, final=True)
    except RunLost:
        return
    except Exception as exc:  # the class only
        _log.warning("crm.salesforce_mirror.finish_failed error=%s", type(exc).__name__)
        return
    _log.info("crm.salesforce_mirror.finished status=%s code=%s objects=%s written=%s",
              status, code, run.objects, run.written)


# ── The start of a run (the route) ──────────────────────────────────────────

#: The runs of this process. A reserved slot holds ``None`` until its task
#: starts, so two starts in the same moment cannot both pass the cap.
_runs: dict[str, asyncio.Task[Any] | None] = {}


def _slots_used() -> int:
    return sum(1 for task in _runs.values() if task is None or not task.done())


async def start(org: str) -> str:
    """Start a run of *org* in the background, and give its id.

    Raises :class:`TooManyRuns`, :class:`NoConnection` or :class:`RunActive`.
    The claim commits before the task starts."""
    if _slots_used() >= MAX_RUNS:
        raise TooManyRuns()
    run_id = str(uuid.uuid4())
    _runs[run_id] = None
    try:
        async with tenant_session(org) as db:
            row = await store.get(db, org, PROVIDER, OWNING_APP)
        if row is None or row.status != store.STATUS_CONNECTED:
            raise NoConnection()
        if not await claim(org, run_id):
            raise RunActive()
        task = asyncio.get_running_loop().create_task(
            execute(org, run_id), name="salesforce-mirror")
    except BaseException:
        _runs.pop(run_id, None)
        raise
    _runs[run_id] = task
    task.add_done_callback(lambda _t: _runs.pop(run_id, None))
    return run_id


# ── The state (the route) ───────────────────────────────────────────────────

_COUNTS_SQL = (
    "SELECT module, count(*) AS n FROM crm_module_records "
    "WHERE organization_id = CAST(:org AS uuid) AND ext_source = 'salesforce' "
    "GROUP BY module"
)

_NOW_SQL = "SELECT now() AS db_now"


async def state(org: str) -> dict[str, Any]:
    """The run, each object with its count and cursor, each skip with its
    code, and the budget. Object names, counts and codes only."""
    async with tenant_session(org) as db:
        rows = await runs.read_cursors(db, org, KEY_PREFIX)
        counts = {str(r.module): int(r.n) for r in
                  (await db.execute(text(_COUNTS_SQL), {"org": org})).fetchall()}
        db_now = (await db.execute(text(_NOW_SQL))).scalar()
    def _of(key: str) -> dict[str, Any]:
        row = rows.get(key)
        return dict(row.state or {}) if row is not None else {}

    lock, last, budget = _of(LOCK_KEY), _of(RUN_KEY), _of(BUDGET_KEY)
    include = _include_of(_of(INCLUDE_KEY))
    chosen = frozenset(include)
    objects: dict[str, dict[str, Any]] = {}
    for key, row in rows.items():
        if not key.startswith(OBJECT_KEY_PREFIX):
            continue
        sobject = key[len(OBJECT_KEY_PREFIX):]
        cursor = dict(row.state or {})
        secret = cursor.get("secret_fields")
        names = cursor.get("secret_field_names")
        objects[sobject] = {
            "name": sobject, "module": module_of(sobject), "count": 0,
            "done": bool(cursor.get("done")), "since": cursor.get("since"),
            "read_at": cursor.get("read_at"), "skipped": cursor.get("skipped"),
            "secret_fields": secret if isinstance(secret, int) and not isinstance(secret, bool)
            else 0,
            # The names of the fields that the secret rule left out (§4.2).
            "secret_field_names": [n for n in names if isinstance(n, str)]
            if isinstance(names, list) else [],
            "included": not chosen or sobject in chosen,
        }
    for module, n in counts.items():
        sobject = module.removeprefix(MODULE_PREFIX)
        entry = objects.setdefault(sobject, {
            "name": sobject, "module": module, "count": 0, "done": False, "since": None,
            "read_at": None, "skipped": None, "secret_fields": 0,
            "secret_field_names": [], "included": not chosen or sobject in chosen})
        entry["count"] = n
    found = last.get("skipped")
    skipped: dict[str, Any] = found if isinstance(found, dict) else {}
    # The host stays out of the state: the code and its next step suffice.
    run = {k: last.get(k) for k in (
        "status", "code", "started_at", "finished_at", "objects", "written", "failed",
        "deleted", "rows_partial", "calls")} if last else None
    if run is not None:
        run["next_step"] = NEXT_STEPS.get(str(run.get("code") or ""))
    return {
        "active": _active(lock, db_now),
        "run": run,
        "objects": [objects[k] for k in sorted(objects)],
        "skipped": [{"name": k, "code": v} for k, v in sorted(skipped.items())],
        "budget": budget_view(budget, db_now),
        # MIR-2b: the chosen objects (empty for every object), and the object
        # names of the last discovery (``None`` before the first one).
        "include": include,
        "discovered": _names_of(last.get("discovered")),
        # MIR-2d: the readable label of each discovered name. ``{}`` when absent.
        "labels": _labels_of(last.get("labels"), _names_of(last.get("discovered"))),
    }


# ── The include list (the route, MIR-2b) ────────────────────────────────────

_DELETE_INCLUDE_SQL = (
    "DELETE FROM crm_sync_cursors WHERE organization_id = CAST(:org AS uuid) "
    "AND module = :key"
)


def _names_of(value: Any) -> list[str] | None:
    """The sorted object names of a stored list, or ``None`` when *value* is
    no list. A name off the shape of ``objects.NAME`` is dropped."""
    from gateway.crm_sources.salesforce.objects import NAME

    if not isinstance(value, list):
        return None
    return sorted({n for n in value if isinstance(n, str) and NAME.fullmatch(n)})


def _labels_of(value: Any, names: list[str] | None) -> dict[str, str]:
    """The ``{name: label}`` map of a stored value. A name outside *names* is
    dropped. A label that is no text is dropped. A long label is cut."""
    if not isinstance(value, Mapping) or not names:
        return {}
    keep = set(names)
    return {
        k: v[:LABEL_MAX] for k, v in value.items()
        if isinstance(k, str) and k in keep and isinstance(v, str) and v
    }


def _include_of(state: Mapping[str, Any] | None) -> list[str]:
    """The names of a stored ``salesforce:include`` state. Empty for no list."""
    found = state.get("objects") if isinstance(state, Mapping) else None
    return _names_of(found) or []


def clean_include(names: Any) -> list[str]:
    """*names*, with no duplicate, sorted. :class:`BadInclude` when *names*
    is no list of names of the shape ``objects.NAME``, or holds more than
    :data:`INCLUDE_MAX` names."""
    from gateway.crm_sources.salesforce.objects import NAME

    if not isinstance(names, list) or not all(
            isinstance(n, str) and NAME.fullmatch(n) for n in names):
        raise BadInclude("bad_name")
    kept = sorted(set(names))
    if len(kept) > INCLUDE_MAX:
        raise BadInclude("too_many")
    return kept


async def set_include(org: str, names: Any) -> dict[str, list[str]]:
    """Write the include list of *org*, in one transaction. An empty list
    removes the key, so the next run reads every object. It makes no
    Salesforce call.

    Raises :class:`BadInclude`, or :class:`RunFirst` when no run discovered
    the objects yet. Each object that the old list left out and the new list
    puts back loses its walk keys, so the stale stamps of the time it was out
    delete no row. Returns the list and the objects put back."""
    kept = clean_include(names)
    async with tenant_session(org) as db:
        # The lock row first, as each page write of a run takes it. So a run
        # and this write do not write the same object cursor at once.
        await _lock_row(db, org, LOCK_KEY)
        rows = await runs.read_cursors(db, org, KEY_PREFIX)
        last = rows.get(RUN_KEY)
        discovered = _names_of(last.state.get("discovered") if last is not None else None)
        if kept and discovered is None:
            raise RunFirst()
        if kept and not set(kept) <= set(discovered or []):
            raise BadInclude("unknown_object")
        old = frozenset(_include_of(rows[INCLUDE_KEY].state if INCLUDE_KEY in rows else None))
        new = frozenset(kept)
        restored = sorted(
            key[len(OBJECT_KEY_PREFIX):] for key in rows
            if key.startswith(OBJECT_KEY_PREFIX) and old
            and key[len(OBJECT_KEY_PREFIX):] not in old
            and (not new or key[len(OBJECT_KEY_PREFIX):] in new))
        for sobject in restored:
            # No credential here, so the write keeps the stored source_host.
            await _merge_state(db, org, _object_key(sobject), dict.fromkeys(WALK_KEYS),
                               source_host=None)
        if kept:
            await _set_state(db, org, INCLUDE_KEY, {"objects": kept})
        else:
            await db.execute(text(_DELETE_INCLUDE_SQL), {"org": org, "key": INCLUDE_KEY})
    _log.info("crm.salesforce_mirror.include_set objects=%s restored=%s", len(kept), len(restored))
    return {"include": kept, "restored": restored}


# ── The delete of the copy (the route) ──────────────────────────────────────

_DELETE_RECORDS_SQL = (
    "DELETE FROM crm_module_records WHERE organization_id = CAST(:org AS uuid) "
    "AND ext_source = 'salesforce'"
)
_DELETE_FIELDS_SQL = (
    "DELETE FROM crm_field_defs WHERE organization_id = CAST(:org AS uuid) "
    "AND source = 'salesforce'"
)
#: Every cursor of the mirror, but the 24-hour spend: a delete of the copy
#: gives no API calls back to the Salesforce org. The lock row goes in its
#: own statement, because the delete made it to hold it, and it is no count.
_DELETE_CURSORS_SQL = (
    "DELETE FROM crm_sync_cursors WHERE organization_id = CAST(:org AS uuid) "
    "AND module LIKE 'salesforce:%' AND module <> :budget AND module <> :lock"
)
_DELETE_LOCK_SQL = (
    "DELETE FROM crm_sync_cursors WHERE organization_id = CAST(:org AS uuid) "
    "AND module = :lock"
)


async def delete_copy(org: str) -> dict[str, int]:
    """Delete every mirrored Salesforce row, field and cursor of *org*, in one
    transaction. :class:`RunActive` while a live run holds the lock. Returns
    what went from each table."""
    async with tenant_session(org) as db:
        if await run_active(db, org):
            raise RunActive()
        params = {"org": org, "budget": BUDGET_KEY, "lock": LOCK_KEY}
        records = (await db.execute(text(_DELETE_RECORDS_SQL), params)).rowcount or 0
        fields = (await db.execute(text(_DELETE_FIELDS_SQL), params)).rowcount or 0
        cursors = (await db.execute(text(_DELETE_CURSORS_SQL), params)).rowcount or 0
        await db.execute(text(_DELETE_LOCK_SQL), params)
    _log.info("crm.salesforce_mirror.deleted records=%s fields=%s", records, fields)
    return {"crm_module_records": int(records), "crm_field_defs": int(fields),
            "crm_sync_cursors": int(cursors)}


__all__ = [
    "BUDGET_FLOOR",
    "COPY_ORG_UNKNOWN",
    "CREDENTIAL_UNREADABLE",
    "EXT_SOURCE",
    "INCLUDE_MAX",
    "KEY_PREFIX",
    "MAX_RUNS",
    "MODULE_PREFIX",
    "NEEDS_RECONNECT",
    "NEXT_STEPS",
    "ORG_ID_UNKNOWN",
    "SOURCE_CHANGED",
    "BadInclude",
    "NoConnection",
    "RunActive",
    "RunFirst",
    "SourceChanged",
    "TooManyRuns",
    "allowance",
    "claim",
    "clean_include",
    "copy_problem",
    "delete_copy",
    "execute",
    "listed_orgs",
    "mirror_allowed",
    "module_of",
    "run_active",
    "sealed_source",
    "set_include",
    "source_problem",
    "start",
    "state",
    "stored_source",
    "walk_refusal",
]
