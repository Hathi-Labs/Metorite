"""The one writer of the dataset store (WS-DATA DATA-2a, task 5408).

Spec: ``project-docs/specs/datasets.md`` §4.4, §5.2 to §5.4 and §11.2.
Migration: ``infra/postgres/646_data_sets.sql``.

**The one module.** Only this module runs SQL on ``data_sets`` and
``data_set_rows``. The member purge (``routes/admin/members.py``), the
disconnect of a connection (``connections/store.py``) and the sweep
(``datasets/sweep.py``) call it. Fence: ``tests/unit/test_datasets_store.py``.

**The tenant (R5).** The org and the member come from the caller, and the
caller takes them from the session or the run binding, never from a tool
argument. Each statement runs in a short ``tenant_session(org)``, and no
session stays open across a provider call. The purge and the disconnect
delete run on the session of their caller, in its transaction.

**The flag.** ``DATASETS_ORGS`` (default empty). With the org off, each write
refuses with ``off`` and opens no session, and each read returns None. The
sweep, the member purge and the disconnect delete do not read the flag.

**Mail (§4.4).** :func:`create_data_set` asks ``egress.run_holds_mail``
before it writes, under the org of the caller. A run that holds mail, a run
with an unknown mark and a run with no chat session get
:data:`MAIL_REFUSED`. The writer joins the structural fence
``test_each_memory_writer_asks_the_predicate``. DATA-2b: the predicate reads
the bound artifact context itself, and :func:`bound_run` is the one maker of
a :class:`RunRef`. A ref that does not name the bound session counts as mail.

**The read check (§5.3).** Each read checks four things on the server: the
org (RLS), the member is the maker, the member still holds the grant of the
connection, and the set has not expired. The read finds the connection by
``connection_id``, never by its name, and the ``consent_id`` of the row must
equal the one of the fetch. So a reconnect under the same name reads none of
the old sets. Any failure is None, and the caller shows :data:`NOT_FOUND`.

**The bounds.** ``datasets/bounds.py`` holds each number. An append writes
the rows that fit and stops at the first bound. The set then reads
``partial`` and names the bound in ``stopped_by``.

**The query (DATA-2c, §6.2).** :func:`query_set` runs ONE statement that
``datasets/query.py`` compiled, over the rows of one set. The transaction is
READ ONLY and has a LOCAL ``statement_timeout``. The read check of §5.3 runs
first, in the same transaction. The compile runs after the check, so a set
that the caller cannot read gives None and never a grammar error. The
caller's permission check is the folded access of its run, so a room run
reads with the intersection of its members (§5.3).

**The health read (DIG-6c, task 5480).** :data:`HEALTH_SQL` holds the five
reads of the hourly health check (``gateway/mail_health.py``, the store
``zoho_books``, ``email_app_master_plan.md`` §24.2d). They live here because
only this module names the two tables. ``mail_health`` runs them in its own
``tenant_session``, so RLS binds each one. Each read counts rows and never
changes one.
"""

from __future__ import annotations

import json
import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from acb_common import get_logger, get_settings
from acb_common.db import statement_ms
from acb_common.brand import branded
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from gateway.datasets import bounds
from gateway.db import tenant_session

_log = get_logger("gateway.datasets.store")

#: The prefix of a handle. The data engine of the sandbox uses ``ds_``, so a
#: handle never names a container dataset (§5.3).
HANDLE_PREFIX = "dset_"
_HANDLE_RE = re.compile(r"^dset_[0-9a-f]{32}$")

#: The sources of a set. ``mcp`` waits for DATA-5a, so its read and its
#: create give "not found" until that slice adds its grant check.
SOURCE_KINDS: tuple[str, ...] = ("api", "mcp", "file")
#: The end states that :func:`finish_set` takes.
END_STATES: tuple[str, ...] = ("ready", "partial", "failed")
#: The states that a reader may read.
READABLE_STATES: tuple[str, ...] = ("ready", "partial")
_STOP_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")

# ── The fixed texts ─────────────────────────────────────────────────────────

#: The one text of each failed read (§5.3).
NOT_FOUND = "Dataset not found."
#: The refusal of a run that holds mail (§4.4).
MAIL_REFUSED = branded(
    "The data fetch did not run. This chat holds text from email, and Metorite "
    "keeps no copy of email in a dataset. Answer with what you have.")


def mail_refused() -> str:
    """:data:`MAIL_REFUSED`, in the words of a team chat when the chat of this
    run read one (TC-3a, ``egress.in_words_of_mark``)."""
    from acb_skills.egress import in_words_of_mark

    return in_words_of_mark(MAIL_REFUSED)


#: The refusal while ``DATASETS_ORGS`` does not hold the org.
OFF_TEXT = "Datasets are off for this organization."
#: The refusal of a set over the bytes of the org.
ORG_FULL_TEXT = "The datasets of this organization are full. Drop a dataset first."
#: The refusal of an append to a set that is not fetching.
CLOSED_TEXT = "This dataset is complete. Fetch the data again for new rows."
#: The refusal of a bad argument of the code.
BAD_INPUT_TEXT = "The dataset input is not valid."


def quota_text(count: int, oldest: str | None) -> str:
    """The refusal of a member at the quota (§14): it names the oldest set."""
    tail = f" The oldest is {oldest}. Drop it, or wait until it expires." if oldest else ""
    return f"You have {count} datasets.{tail}"


class DataSetRefused(Exception):
    """A write that the store refused. ``reason`` is a short word and ``text``
    is the fixed text for the member."""

    def __init__(self, reason: str, text_: str, *, oldest: str | None = None) -> None:
        super().__init__(text_)
        self.reason = reason
        self.text = text_
        self.oldest = oldest


class DataSetNotFound(Exception):
    """A write that names a set that the caller cannot write. Its text is
    always :data:`NOT_FOUND`."""

    def __init__(self) -> None:
        super().__init__(NOT_FOUND)
        self.text = NOT_FOUND


class DataSetQueryTimeout(Exception):
    """A query that its ``statement_timeout`` cancelled (DATA-2c). The caller
    shows the fixed text of §14."""


class Caller(Protocol):
    """The caller: the org and the member of the session or the run binding,
    and the folded permission check of the run (``ChatCaller`` of
    ``routes/api_connections.py`` has this shape)."""

    organization_id: Any
    email: Any
    has_permission: Callable[[str], bool]


@dataclass(frozen=True)
class RunRef:
    """The run that asks for a set, from the run binding of the server.

    ``thread_id`` is the chat session that holds the egress mark of §4.4.
    Make it with :func:`bound_run` only. That function reads the bound
    artifact context of the run, so no tool argument reaches a field
    (DATA-2a review, P2-2). :func:`_holds_mail` also compares it with the
    bound context, so a ref that another caller made gets the mail refusal.
    Fence: ``tests/unit/test_data_fetch.py``.
    """

    agent_name: str | None
    thread_id: str | None
    run_id: str | None = None


def bound_run() -> RunRef | None:
    """THE maker of a :class:`RunRef`: the agent, the session and the run of
    the artifact context that the executor bound for the run on this frame.

    It takes no argument, so no tool argument and no request field can set a
    field. None when no run is bound, and the store then refuses with the
    mail refusal (an unknown mark counts as mail)."""
    try:
        from acb_skills.write_artifact import artifact_context

        ctx = artifact_context() or {}
    except Exception:
        return None
    session = str(ctx.get("session_id") or "").strip()
    if not session:
        return None
    agent = ctx.get("agent_name")
    run = ctx.get("run_id")
    return RunRef(agent_name=str(agent) if agent else None, thread_id=session,
                  run_id=str(run) if run else None)


@dataclass(frozen=True)
class DataSet:
    """The metadata of one set. It holds no row."""

    handle: str
    source_kind: str
    connection_id: str | None
    op: str | None
    args: dict[str, Any]
    columns: list[Any]
    row_count: int
    bytes: int
    state: str
    stopped_by: str | None
    created_at: datetime | None
    expires_at: datetime | None


@dataclass(frozen=True)
class AppendResult:
    """What one append did: the rows it wrote, the rows of the set after it,
    and the bound that stopped it, or None."""

    written: int
    row_count: int
    stopped_by: str | None


@dataclass
class SweepResult:
    """What one sweep of one org deleted."""

    sets: int = 0
    rows: int = 0
    handles: list[str] = field(default_factory=list)


# ── The flag ────────────────────────────────────────────────────────────────


def datasets_allowed(organization_id: Any) -> bool:
    """True when ``DATASETS_ORGS`` holds the org, or holds ``*``. Default OFF.

    THE reader of the flag. It reads ``get_settings()`` on each call, so a
    flag reload applies a change with no restart. No org is False, and a
    fault reads as off.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        raw = str(getattr(get_settings(), "datasets_orgs", "") or "")
    except Exception:
        return False
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def subagent_data_tools_allowed(organization_id: Any) -> bool:
    """True when ``SUBAGENT_DATA_TOOLS_ORGS`` holds the org, or holds ``*``.
    Default OFF. DATA-3b-1 (task 5416, ``datasets.md`` §9).

    THE reader of the flag. On, a spawn job may name ``data_query``, and the
    worker attaches it with the parent's org, member and folded check
    (``orchestrator._tool_injection``). It never opens ``data_fetch``. It reads
    ``get_settings()`` on each call, so a flag reload applies a change with no
    restart. No org is False, and a fault reads as off. Any value other than
    empty is OWNER-ONLY (``work_plan.md`` §6 D4).
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        raw = str(getattr(get_settings(), "subagent_data_tools_orgs", "") or "")
    except Exception:
        return False
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def is_handle(value: Any) -> bool:
    """True for a string of the shape ``dset_<32 hex>``."""
    return isinstance(value, str) and bool(_HANDLE_RE.fullmatch(value))


def _who(caller: Caller) -> tuple[str, str]:
    org = str(getattr(caller, "organization_id", "") or "").strip()
    member = str(getattr(caller, "email", "") or "").strip().lower()
    return org, member


def _writable(caller: Caller) -> tuple[str, str]:
    """The org and the member of a write, or the refusal ``off``."""
    org, member = _who(caller)
    if not (org and member) or not datasets_allowed(org):
        raise DataSetRefused("off", OFF_TEXT)
    return org, member


# ── The SQL ─────────────────────────────────────────────────────────────────

#: One lock for each org, so two writers never pass the quotas together.
_ORG_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"

_SET_COLUMNS = (
    "id, source_kind, CAST(connection_id AS text) AS connection_id, "
    "CAST(connection_consent_id AS text) AS connection_consent_id, op, args, columns, "
    "row_count, bytes, state, stopped_by, created_at, expires_at"
)

#: The live sets of a member, the oldest first. A failed set is not live.
_MEMBER_LIVE_SQL = (
    "SELECT id FROM data_sets WHERE member_email = :member "
    "AND expires_at > now() AND state <> 'failed' ORDER BY created_at, id"
)

#: The bytes of the live sets of the bound org.
_ORG_BYTES_SQL = (
    "SELECT COALESCE(sum(bytes), 0) FROM data_sets "
    "WHERE expires_at > now() AND state <> 'failed'"
)

_INSERT_SET_SQL = (
    "INSERT INTO data_sets (id, member_email, source_kind, connection_id, "
    "connection_consent_id, op, args, columns, thread_id, run_id, expires_at) "
    "VALUES (:id, :member, :kind, CAST(:cid AS uuid), CAST(:consent AS uuid), :op, "
    "CAST(:args AS jsonb), CAST(:columns AS jsonb), :thread, :run, "
    "now() + make_interval(secs => :life)) "
    f"RETURNING {_SET_COLUMNS}"
)

#: The set of the member, for a write, locked.
_LOCK_SET_SQL = (
    "SELECT row_count, bytes, state FROM data_sets "
    "WHERE id = :id AND member_email = :member AND expires_at > now() FOR UPDATE"
)

_INSERT_ROWS_SQL = (
    "INSERT INTO data_set_rows (data_set_id, ord, row) "
    "SELECT :id, CAST(CAST(:start AS integer) + e.n - 1 AS integer), e.value "
    "FROM jsonb_array_elements(CAST(:rows AS jsonb)) WITH ORDINALITY AS e(value, n)"
)

_UPDATE_COUNTS_SQL = (
    "UPDATE data_sets SET row_count = :rows, bytes = :bytes, "
    "state = CASE WHEN CAST(:stopped AS text) IS NULL THEN state ELSE 'partial' END, "
    "stopped_by = COALESCE(stopped_by, CAST(:stopped AS text)) "
    "WHERE id = :id"
)

#: An end state. A set that an append cut stays ``partial`` unless the walk
#: failed.
_FINISH_SQL = (
    "UPDATE data_sets SET "
    "state = CASE WHEN state = 'partial' AND CAST(:state AS text) <> 'failed' "
    "THEN 'partial' ELSE CAST(:state AS text) END, "
    "stopped_by = COALESCE(stopped_by, CAST(:stopped AS text)) "
    "WHERE id = :id AND member_email = :member AND expires_at > now() "
    "AND state IN ('fetching', 'partial') RETURNING state"
)

#: The set of the member that a reader may read (§5.3, parts 1, 2 and 4).
_READ_SET_SQL = (
    f"SELECT {_SET_COLUMNS} FROM data_sets "
    "WHERE id = :id AND member_email = :member AND expires_at > now() "
    "AND state IN ('ready', 'partial')"
)

_READ_ROWS_SQL = (
    "SELECT row FROM data_set_rows WHERE data_set_id = :id "
    "AND ord >= :offset ORDER BY ord LIMIT :limit"
)

#: The name of the rows of ONE set in a compiled query (DATA-2c). The query
#: module reads ``FROM`` this name only, and :func:`query_set` binds it to
#: :data:`_QUERY_SOURCE_SQL`, so no other module names the table.
QUERY_SOURCE = "dset_rows"
#: The bound parameter of the handle in :data:`_QUERY_SOURCE_SQL`. A compiled
#: query must not use it.
QUERY_SOURCE_PARAM = "dset_id"
_QUERY_SOURCE_SQL = f"SELECT ord, row FROM data_set_rows WHERE data_set_id = :{QUERY_SOURCE_PARAM}"

#: A query writes nothing. The database refuses a write in the transaction.
_READ_ONLY_SQL = "SET TRANSACTION READ ONLY"
#: The LOCAL ``statement_timeout`` of each statement of a query, in ms.
_QUERY_TIMEOUT_SQL = "SELECT set_config('statement_timeout', :ms, true)"
#: The SQLSTATE of a statement that the timeout cancelled.
_QUERY_CANCELED = "57014"

_DROP_SQL = "DELETE FROM data_sets WHERE id = :id AND member_email = :member RETURNING id"

_PURGE_MEMBER_SQL = (
    "DELETE FROM data_sets WHERE organization_id = CAST(:org AS uuid) "
    "AND member_email = :email RETURNING id"
)

_DELETE_FOR_CONNECTION_SQL = (
    "DELETE FROM data_sets WHERE organization_id = CAST(:org AS uuid) "
    "AND connection_id = CAST(:cid AS uuid) RETURNING id"
)

#: The sets that the sweep deletes: expired, or failed (§14).
_SWEEP_SETS_SQL = (
    "SELECT id FROM data_sets WHERE expires_at <= now() OR state = 'failed' "
    "ORDER BY expires_at, id LIMIT :limit"
)

#: One batch of rows of one swept set, so a delete never holds a long lock.
_SWEEP_ROWS_SQL = (
    "DELETE FROM data_set_rows WHERE data_set_id = :id AND ord IN ("
    "SELECT ord FROM data_set_rows WHERE data_set_id = :id ORDER BY ord LIMIT :batch)"
)

_SWEEP_SET_SQL = (
    "DELETE FROM data_sets WHERE id = :id AND (expires_at <= now() OR state = 'failed') "
    "RETURNING id"
)


# ── Helpers ─────────────────────────────────────────────────────────────────


def _clean(value: Any) -> Any:
    """*value* with each NUL character removed. Postgres jsonb takes no NUL."""
    if isinstance(value, str):
        return value.replace("\x00", "")
    if isinstance(value, Mapping):
        return {_clean(str(k)): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    return value


def _dumps(value: Any) -> str:
    """Compact JSON. A value that JSON cannot hold (NaN, an object) refuses."""
    try:
        return json.dumps(_clean(value), ensure_ascii=False, allow_nan=False,
                          separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise DataSetRefused("bad_input", BAD_INPUT_TEXT) from exc


def _json(value: Any, empty: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return empty
    return empty if value is None else value


def _data_set(row: Any) -> DataSet:
    return DataSet(
        handle=str(row.id),
        source_kind=str(row.source_kind),
        connection_id=row.connection_id,
        op=row.op,
        args=dict(_json(row.args, {})),
        columns=list(_json(row.columns, [])),
        row_count=int(row.row_count),
        bytes=int(row.bytes),
        state=str(row.state),
        stopped_by=row.stopped_by,
        created_at=row.created_at,
        expires_at=row.expires_at,
    )


async def _lock_org(db: Any, org: str) -> None:
    await db.execute(text(_ORG_LOCK_SQL), {"key": f"data_sets:{org}"})


async def _source_consent(
    db: Any, caller: Caller, org: str, kind: str, connection_id: str | None,
) -> str | None:
    """The ``consent_id`` of the source connection when the caller may read
    it now, ``""`` for a file, and None for a refusal (§5.3, part 3).

    The connection is found by its id, in the bound org. It must be an org
    API connection that the routes serve, and the caller must hold its grant
    (``routes/api_connections.granted``, the one rule). ``mcp`` is None until
    DATA-5a adds its grant check.
    """
    if kind == "file":
        return ""
    if kind != "api" or not connection_id:
        return None
    from gateway.connections import store as connections
    from gateway.routes import api_connections

    row = await connections.get_by_id(db, org, connection_id)
    if (row is None or not api_connections.served(row)
            or row.owning_app != api_connections.OWNING_APP
            or row.scope_kind != connections.SCOPE_ORG
            or not row.provider.startswith("api:")):
        return None
    if not api_connections.granted(caller.has_permission, row.provider[4:], row):
        return None
    return row.consent_id or ""


async def _holds_mail(org: str, member: str, run: RunRef | None) -> bool:
    """True when the run can hold mail (§4.4), under the org of the caller.

    DATA-2b (the DATA-2a review, P2-2): ``egress.run_holds_mail`` reads the
    bound artifact context of the run itself (``ctx=None``), so the session,
    its mark and the batch flag come from the executor and never from *run*.
    *run* must name the bound session and the bound agent, or the run counts
    as mail. A frame with no bound session has no mark to read, so it counts
    as unknown, and unknown counts as mail. A bound tenant of another org
    fails closed. *member* is the caller's member, and the mark is per
    session, so a member of a shared room reads the same mark.
    """
    from acb_common.db import bind_tenant, current_tenant, release_tenant
    from acb_skills import egress
    from acb_skills.write_artifact import artifact_context

    del member  # the mark is per session (``egress._session_of``)
    try:
        ctx = artifact_context() or {}
    except Exception:
        return True
    session = str(ctx.get("session_id") or "").strip()
    if run is None or not session or str(run.thread_id or "").strip() != session:
        return True
    if str(run.agent_name or "") != str(ctx.get("agent_name") or ""):
        return True
    bound = current_tenant()
    if bound and str(bound) != org:
        return True
    token = None if bound else bind_tenant(org)
    try:
        return await egress.run_holds_mail(run.agent_name, None)
    finally:
        release_tenant(token)


# ── The writes ──────────────────────────────────────────────────────────────


async def create_data_set(
    caller: Caller,
    run: RunRef | None,
    *,
    source_kind: str,
    connection_id: str | None,
    op: str | None,
    args: Mapping[str, Any] | None = None,
    columns: Sequence[Any] = (),
) -> DataSet:
    """Make a new empty set in the state ``fetching``, for the caller.

    The order of the checks: the flag (no session), the input, mail
    (``egress.run_holds_mail``, no session), and then, under the lock of the
    org, the source connection, the live sets of the member and the bytes of
    the org. A refusal raises :class:`DataSetRefused` and writes no row. A
    source that the caller cannot read raises :class:`DataSetNotFound`.
    """
    org, member = _writable(caller)
    if source_kind not in SOURCE_KINDS or (source_kind == "file") != (not connection_id):
        raise DataSetRefused("bad_input", BAD_INPUT_TEXT)
    if op is not None and not (isinstance(op, str) and 0 < len(op) <= 200):
        raise DataSetRefused("bad_input", BAD_INPUT_TEXT)
    args_json = _dumps(dict(args or {}))
    columns_json = _dumps(list(columns))
    if await _holds_mail(org, member, run):
        raise DataSetRefused("mail", mail_refused())

    handle = HANDLE_PREFIX + secrets.token_hex(16)
    async with tenant_session(org) as db:
        await _lock_org(db, org)
        consent = await _source_consent(db, caller, org, source_kind, connection_id)
        if consent is None:
            raise DataSetNotFound()
        live = [str(r[0]) for r in (await db.execute(
            text(_MEMBER_LIVE_SQL), {"member": member})).fetchall()]
        if len(live) >= bounds.MAX_LIVE_SETS_PER_MEMBER:
            raise DataSetRefused("sets", quota_text(len(live), live[0]), oldest=live[0])
        used = int((await db.execute(text(_ORG_BYTES_SQL))).scalar() or 0)
        if used >= bounds.MAX_BYTES_PER_ORG:
            raise DataSetRefused("org_bytes", ORG_FULL_TEXT)
        row = (await db.execute(text(_INSERT_SET_SQL), {
            "id": handle, "member": member, "kind": source_kind,
            "cid": connection_id or None, "consent": consent or None, "op": op,
            "args": args_json, "columns": columns_json,
            "thread": (run.thread_id if run else None) or None,
            "run": (run.run_id if run else None) or None,
            "life": bounds.set_life().total_seconds(),
        })).first()
    _log.info("datasets.created", handle=handle, source_kind=source_kind)
    return _data_set(row)


async def append_rows(caller: Caller, handle: str, rows: Sequence[Mapping[str, Any]]) -> AppendResult:
    """Append *rows* to a set of the caller in the state ``fetching``.

    It writes the rows that fit and stops at the first bound of
    ``bounds.py``: the rows of the set (``rows``), the bytes of the set
    (``bytes``) or the bytes of the org (``org_bytes``). A cut set reads
    ``partial`` and names the bound. A row must be a JSON object.
    """
    org, member = _writable(caller)
    if not is_handle(handle):
        raise DataSetNotFound()
    encoded: list[str] = []
    for one in rows:
        if not isinstance(one, Mapping):
            raise DataSetRefused("bad_input", BAD_INPUT_TEXT)
        encoded.append(_dumps(one))
    async with tenant_session(org) as db:
        await _lock_org(db, org)
        found = (await db.execute(text(_LOCK_SET_SQL),
                                  {"id": handle, "member": member})).first()
        if found is None:
            raise DataSetNotFound()
        if found.state != "fetching":
            raise DataSetRefused("closed", CLOSED_TEXT)
        used = int((await db.execute(text(_ORG_BYTES_SQL))).scalar() or 0)
        count, size = int(found.row_count), int(found.bytes)
        room_org = bounds.MAX_BYTES_PER_ORG - used
        take: list[str] = []
        took_bytes = 0
        stopped: str | None = None
        for item in encoded:
            weight = len(item.encode("utf-8"))
            if count + len(take) >= bounds.MAX_ROWS_PER_SET:
                stopped = "rows"
            elif size + took_bytes + weight > bounds.MAX_BYTES_PER_SET:
                stopped = "bytes"
            elif took_bytes + weight > room_org:
                stopped = "org_bytes"
            if stopped:
                break
            take.append(item)
            took_bytes += weight
        step = bounds.ROWS_PER_STATEMENT
        for start in range(0, len(take), step):
            chunk = take[start:start + step]
            await db.execute(text(_INSERT_ROWS_SQL), {
                "id": handle, "start": count + start, "rows": "[" + ",".join(chunk) + "]"})
        await db.execute(text(_UPDATE_COUNTS_SQL), {
            "id": handle, "rows": count + len(take), "bytes": size + took_bytes,
            "stopped": stopped})
    if stopped:
        _log.info("datasets.append_stopped", handle=handle, rows=count + len(take),
                  stopped_by=stopped)
    return AppendResult(written=len(take), row_count=count + len(take), stopped_by=stopped)


async def finish_set(caller: Caller, handle: str, state: str, *, stopped_by: str | None = None) -> str:
    """End the fetch of a set: ``ready``, ``partial`` or ``failed``. A set
    that an append cut stays ``partial`` unless *state* is ``failed``.
    Returns the state that the set holds now."""
    org, member = _writable(caller)
    if state not in END_STATES or (stopped_by is not None and not _STOP_RE.fullmatch(stopped_by)):
        raise DataSetRefused("bad_input", BAD_INPUT_TEXT)
    if not is_handle(handle):
        raise DataSetNotFound()
    async with tenant_session(org) as db:
        done = (await db.execute(text(_FINISH_SQL), {
            "id": handle, "member": member, "state": state, "stopped": stopped_by})).first()
    if done is None:
        raise DataSetNotFound()
    _log.info("datasets.finished", handle=handle, state=done.state)
    return str(done.state)


async def drop_set(caller: Caller, handle: str) -> bool:
    """Delete a set of the caller and its rows. False when no such set."""
    org, member = _writable(caller)
    if not is_handle(handle):
        return False
    async with tenant_session(org) as db:
        gone = (await db.execute(text(_DROP_SQL), {"id": handle, "member": member})).first()
    if gone is not None:
        _log.info("datasets.dropped", handle=handle)
    return gone is not None


# ── The reads (§5.3) ────────────────────────────────────────────────────────


async def _readable(db: Any, caller: Caller, org: str, member: str, handle: str) -> DataSet | None:
    """The set when each of the four checks passes, else None."""
    row = (await db.execute(text(_READ_SET_SQL), {"id": handle, "member": member})).first()
    if row is None:
        return None
    consent = await _source_consent(db, caller, org, row.source_kind, row.connection_id)
    if consent is None or (row.source_kind != "file"
                           and consent != (row.connection_consent_id or "")):
        return None
    return _data_set(row)


async def read_set(caller: Caller, handle: str) -> DataSet | None:
    """The metadata of a set that the caller may read, or None (§5.3)."""
    org, member = _who(caller)
    if not (org and member) or not datasets_allowed(org) or not is_handle(handle):
        return None
    async with tenant_session(org) as db:
        return await _readable(db, caller, org, member, handle)


async def read_rows(
    caller: Caller, handle: str, *, offset: int = 0, limit: int = bounds.MAX_ROWS_PER_READ,
) -> list[dict[str, Any]] | None:
    """The rows of a set that the caller may read, from *offset*, at most
    ``MAX_ROWS_PER_READ``. None when any check of §5.3 fails."""
    org, member = _who(caller)
    if not (org and member) or not datasets_allowed(org) or not is_handle(handle):
        return None
    offset = max(0, int(offset))
    limit = max(0, min(int(limit), bounds.MAX_ROWS_PER_READ))
    async with tenant_session(org) as db:
        if await _readable(db, caller, org, member, handle) is None:
            return None
        rows = (await db.execute(text(_READ_ROWS_SQL), {
            "id": handle, "offset": offset, "limit": limit})).fetchall()
    return [dict(_json(r[0], {})) for r in rows]


class _OrgZone:
    """The type of :data:`ORG_ZONE`."""

    def __repr__(self) -> str:
        return "ORG_ZONE"


#: The marker of the zone of the org in the parameters of a compiled query
#: (DATA-2d, §6.2). :func:`query_set` puts the zone that
#: ``field_sql.crm_zone`` reads, or UTC, in its place, in the session of the
#: statement. A query with no marker reads no zone.
ORG_ZONE: Any = _OrgZone()


async def _org_zone(db: Any, org: str) -> str:
    """The zone of the days of *org*: the one of ``field_sql.crm_zone``."""
    from gateway.routes.crm import field_sql

    return await field_sql.crm_zone(db, org)


class CompiledQuery(Protocol):
    """One statement that ``datasets/query.py`` compiled. ``sql`` reads the
    rows of the set as :data:`QUERY_SOURCE` only, and ``params`` holds every
    key and value of the query as a bound parameter."""

    sql: str
    params: Mapping[str, Any]


def _cancelled(exc: DBAPIError) -> bool:
    orig = getattr(exc, "orig", None)
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return str(code) == _QUERY_CANCELED


async def query_set(
    caller: Caller,
    handle: str,
    build: Callable[[DataSet], CompiledQuery],
    *,
    timeout_ms: int,
) -> tuple[DataSet, CompiledQuery, list[Mapping[str, Any]]] | None:
    """Run one compiled query over the rows of a set that the caller may
    read (DATA-2c, §6.2). None when any check of §5.3 fails.

    The order, in ONE ``tenant_session(org)``: READ ONLY, the LOCAL
    ``statement_timeout`` of *timeout_ms*, the read check, then
    ``build(set)``, the zone of the org when the query holds
    :data:`ORG_ZONE`, then the statement. *build* compiles the query against
    the columns of the set, and its :class:`QueryError` passes up. A
    statement that the timeout cancels raises :class:`DataSetQueryTimeout`.
    Returns the set, the compiled query and the result rows.
    """
    org, member = _who(caller)
    if not (org and member) or not datasets_allowed(org) or not is_handle(handle):
        return None
    ms = statement_ms(timeout_ms / 1000)
    try:
        async with tenant_session(org) as db:
            await db.execute(text(_READ_ONLY_SQL))
            await db.execute(text(_QUERY_TIMEOUT_SQL), {"ms": ms})
            found = await _readable(db, caller, org, member, handle)
            if found is None:
                return None
            compiled = build(found)
            if QUERY_SOURCE_PARAM in compiled.params:
                raise DataSetRefused("bad_input", BAD_INPUT_TEXT)
            params = dict(compiled.params)
            if any(v is ORG_ZONE for v in params.values()):
                zone = await _org_zone(db, org)
                params = {k: zone if v is ORG_ZONE else v for k, v in params.items()}
            sql = f"WITH {QUERY_SOURCE} AS ({_QUERY_SOURCE_SQL}) {compiled.sql}"
            result = await db.execute(text(sql), {**params, QUERY_SOURCE_PARAM: handle})
            rows = [dict(r) for r in result.mappings().all()]
    except DBAPIError as exc:
        if _cancelled(exc):
            _log.info("datasets.query_timeout", handle=handle)
            raise DataSetQueryTimeout() from None
        raise
    return found, compiled, rows


# ── The deletes of other owners ─────────────────────────────────────────────


async def purge_member(db: Any, org: str, email: str) -> int:
    """Delete each set of *email* in *org*, with its rows, on the session of
    the member purge (``members.purge_member_rows``). It reads no flag.
    Returns the count of sets."""
    member = str(email or "").strip().lower()
    if not member:
        return 0
    gone = (await db.execute(text(_PURGE_MEMBER_SQL),
                             {"org": str(org), "email": member})).fetchall()
    return len(gone)


async def delete_for_connection(db: Any, org: str, connection_id: str) -> int:
    """Delete each set of the connection *connection_id* in *org*, with its
    rows, on the session of the disconnect (``connections/store.py``). It
    reads no flag. Returns the count of sets."""
    gone = (await db.execute(text(_DELETE_FOR_CONNECTION_SQL),
                             {"org": str(org), "cid": str(connection_id)})).fetchall()
    if gone:
        _log.info("datasets.connection_deleted", sets=len(gone))
    return len(gone)


async def sweep_org(org: str, *, max_sets: int = 100) -> SweepResult:
    """Delete the expired and failed sets of *org* (§5.4). Each batch of
    ``SWEEP_BATCH_ROWS`` rows commits in its own short ``tenant_session``,
    so a delete never holds a long lock. It reads no flag."""
    result = SweepResult()
    async with tenant_session(org) as db:
        due = [str(r[0]) for r in (await db.execute(
            text(_SWEEP_SETS_SQL), {"limit": int(max_sets)})).fetchall()]
    for handle in due:
        while True:
            async with tenant_session(org) as db:
                cut = (await db.execute(text(_SWEEP_ROWS_SQL), {
                    "id": handle, "batch": bounds.SWEEP_BATCH_ROWS})).rowcount or 0
            result.rows += int(cut)
            if cut < bounds.SWEEP_BATCH_ROWS:
                break
        async with tenant_session(org) as db:
            gone = (await db.execute(text(_SWEEP_SET_SQL), {"id": handle})).first()
        if gone is not None:
            result.sets += 1
            result.handles.append(handle)
    return result


# ── The health read (DIG-6c, task 5480) ─────────────────────────────────────

#: A set that still reads ``fetching`` this many minutes after it was made
#: is a stalled fetch. A fetch ends in ``bounds.FETCH_SECONDS`` (120 s), and a
#: cancel ends the set ``failed`` (task 5517), so only a dead process leaves one.
HEALTH_STALL_MINUTES = 15

#: The most sample ids of one finding, in the log only.
_HEALTH_SAMPLES = 5

#: The rows of the sets of the subject connections (``:ids``), with the id key
#: and the date key of the op of each set (``:ops``, ``:idks``, ``:dks``: three
#: arrays of one length, an empty key for none). A set of an op with no entry
#: gets empty keys.
_HEALTH_ROWS = (
    "FROM data_set_rows r JOIN data_sets s ON s.organization_id = r.organization_id "
    "AND s.id = r.data_set_id "
    "LEFT JOIN unnest(CAST(:ops AS text[]), CAST(:idks AS text[]), CAST(:dks AS text[])) "
    "AS k(op, idk, dk) ON k.op = s.op "
    "WHERE s.connection_id = ANY(CAST(:ids AS uuid[]))"
)
#: A row with no field that holds a value.
_HEALTH_EMPTY = (
    "NOT EXISTS (SELECT 1 FROM jsonb_each_text(r.row) e WHERE coalesce(e.value, '') <> '')"
)


def _health_agg(where: str) -> str:
    return ("SELECT CAST(s.connection_id AS text) AS account_id, count(*) AS n, "
            f"(array_agg(s.id || ':' || r.ord ORDER BY s.id, r.ord))[1:{_HEALTH_SAMPLES}] "
            f"AS sample {_HEALTH_ROWS} AND ({where}) GROUP BY s.connection_id")


#: The five reads, by class. An empty row counts as ``empty_row`` only, so one
#: broken row is never three findings.
HEALTH_SQL: dict[str, str] = {
    "empty_row": _health_agg(_HEALTH_EMPTY),
    # One record twice in ONE set. Two sets of one op hold the same records by
    # design, so a match across sets is no fault.
    "duplicate": (
        "SELECT CAST(connection_id AS text) AS account_id, count(*) AS n, "
        f"(array_agg(ref ORDER BY ref))[1:{_HEALTH_SAMPLES}] AS sample FROM ("
        "SELECT s.connection_id, s.id || ':' || r.ord AS ref, count(*) OVER "
        "(PARTITION BY s.id, r.row->>k.idk) AS c "
        f"{_HEALTH_ROWS} AND coalesce(k.idk, '') <> '' "
        "AND coalesce(r.row->>k.idk, '') <> '') d WHERE c > 1 GROUP BY connection_id"
    ),
    "bad_id_form": _health_agg(
        f"coalesce(k.idk, '') <> '' AND NOT {_HEALTH_EMPTY} "
        "AND coalesce(r.row->>k.idk, '') !~ :id_form"),
    "no_date": _health_agg(
        f"coalesce(k.dk, '') <> '' AND NOT {_HEALTH_EMPTY} "
        "AND coalesce(r.row->>k.dk, '') = ''"),
    "fetch_stalled": (
        "SELECT CAST(s.connection_id AS text) AS account_id, count(*) AS n, "
        f"(array_agg(s.id ORDER BY s.id))[1:{_HEALTH_SAMPLES}] AS sample FROM data_sets s "
        "WHERE s.connection_id = ANY(CAST(:ids AS uuid[])) AND s.state = 'fetching' "
        "AND s.created_at < now() - make_interval(mins => :stall) "
        "GROUP BY s.connection_id"
    ),
}


__all__ = [
    "BAD_INPUT_TEXT",
    "CLOSED_TEXT",
    "END_STATES",
    "HANDLE_PREFIX",
    "HEALTH_SQL",
    "HEALTH_STALL_MINUTES",
    "MAIL_REFUSED",
    "NOT_FOUND",
    "OFF_TEXT",
    "ORG_FULL_TEXT",
    "ORG_ZONE",
    "QUERY_SOURCE",
    "QUERY_SOURCE_PARAM",
    "READABLE_STATES",
    "SOURCE_KINDS",
    "AppendResult",
    "Caller",
    "CompiledQuery",
    "DataSet",
    "DataSetNotFound",
    "DataSetQueryTimeout",
    "DataSetRefused",
    "RunRef",
    "SweepResult",
    "append_rows",
    "bound_run",
    "create_data_set",
    "datasets_allowed",
    "delete_for_connection",
    "drop_set",
    "finish_set",
    "is_handle",
    "purge_member",
    "query_set",
    "quota_text",
    "read_rows",
    "read_set",
    "subagent_data_tools_allowed",
    "sweep_org",
]
