"""Vectors of Bug and Ticket tasks, for search by meaning (WS-SF SF-1).

Spec: ``project-docs/specs/software_factory.md`` §3.1, task 4307.

**This module is the one home of ``pm_task_vectors``.** It holds the write
trigger, the ``task.embed`` job, the daily prune and reconcile hook, and the
visibility read. Nothing else writes or reads the table. The seam is the
per-app vector table in the shape of the CRM note vector table (migration 279,
``gateway/crm_sync/note_vectors.py``), choice (b) of §3.1. ``kb_chunks``
cannot hold a task: its ``space_id`` is NOT NULL, its ``source_kind`` takes
``page``, ``file`` and ``document`` only, and each read of it must join
``kb_pages``. There is no second embed door: the job calls
``gateway.kb_index.embed.embed``.

**What gets a vector.** An OPEN task whose type NAME is Bug or Ticket
(:data:`TYPE_NAMES`, matched by name with no case, because the types are the
vocabulary of the org). OPEN means the status category is not in
``core.CLOSING_CATEGORIES`` and ``archived_at`` is NULL. An archive and a
merge set ``archived_at`` and keep the status, so both count as closed, and an
unarchive opens the task again. The text is the title and the description
(:data:`TEXT_CLIP` characters at most). A task that closes keeps its row, and
``closed_at`` starts its 90 days (:data:`CLOSED_DAYS`). A task whose type
changes away loses its row. A delete of the task removes the row by cascade.
The archive, the unarchive and the merge (``merge.merge_tasks``, each source)
enqueue the job too.

**The trigger.** The four handlers that call the ALN-1 trigger
(``gateway/align/trigger.py``) call :func:`enqueue_embed` beside it, on the
session of the write: ``tasks.create_task_in``, ``tasks.patch_task``,
``tasks.move_task_in`` and ``intake.capture_task_in``, the one capture core.
``github_issues.apply_issue`` calls it too, for a text, type or status that
GitHub changed. So the write and its job commit together. The enqueue runs in a savepoint, and a failure never fails
the write. An edit enqueues only when the title, the description, the status
or the type changed. The paths that ALN-1 leaves out (the file import, a
template, recurrence, the merge, an automation patch and a revert) enqueue
nothing. The daily reconcile catches them.

**The job** (:func:`run_job`, ``detached``). It reads the current row, so a
job that waits sees the newest text. :func:`decide` gives one action. For an
embed, the job closes its session, calls the door inside
``job_member_scope(payer)`` and writes in a new session. The write is guarded
on the md5 that the job read, so an edit during the call writes nothing, and
the job of that edit writes its own vector. A failed vector counts one
failure. After :data:`MAX_FAILURES` the task waits until its text changes. A
refusal for credits (402) is no failure (task 7289). The job only clears the
vector of an older text, and the daily reconcile finds the task again. So the
vectors come after a top-up, at :data:`RECONCILE_LIMIT` tasks a day. For 15
minutes after the refusal each job of this kind makes no call for the org
(``acb_llm.decide_policy``, the area ``jobs.embed.``), so one refusal answers
for a whole batch.

**The payer.** The door needs a proven member (H-152). The job takes the
task's ``created_by``, then each assignee, and binds the first one that is an
ACTIVE member of THIS org (``my_day_loop.departed``). For a task of a GitHub
issue (SF-7, ``software_factory.md`` §4.2), the admin who turned the repo on
is the last candidate, while the repo stays on. Each candidate comes from our
tables, never from a request. With no such member, the job parks the row
(:data:`_PARKED_SQL`) until the text changes, so the reconcile goes on to the
next tasks. A failed identity read parks nothing.

**The prune and the reconcile** (:func:`prune_hook`, on
``worker.prune_hooks``, once a day for each org). It deletes each row that
closed more than :data:`CLOSED_DAYS` days ago. The delete runs with the flag
off too, because retention binds each row that exists, and an org with no
rows deletes nothing. With the flag on, it also enqueues one job for each task
whose row is missing, stale or in the wrong state, at most
:data:`RECONCILE_LIMIT` in a day.

**The read** (:func:`nearest`). One SQL statement joins ``pm_tasks`` and ANDs
``core.task_visibility_clause`` into its WHERE, so the D12 filter runs in SQL
and never after the fetch. A task in another member's personal tree is out on
both arms of the clause. An assignee still sees the task. The org and the
member come from the caller's ``Visibility``, which reads the session, never a
request (R5). It opens no session: the caller passes its own ``get_db()``
session. A task parked in triage is out unless ``include_triage`` is True.
SF-2 (``similar.find_similar_tasks``) is its first caller.
:func:`stored_vector` reads the vector of one task, with the same clause, so
a search by a task sends no embed call (SF-2).

**Off.** With ``TASK_VECTORS_ORGS`` (``flags.task_vectors_allowed``) not
naming the org, :func:`enqueue_embed` sends no SQL and enqueues no job, and the
reconcile enqueues nothing. The worker must be on, and ``main.py`` imports
this module so the kind is registered, or :func:`jobs_enabled` answers False.

**No tenant text out.** A row holds a key, an md5, a vector, times and a
count. A log line holds a task id, the reason and counts.

Fences: ``tests/unit/test_task_vectors.py`` and, R8 on a real database,
``tests/unit/test_task_vectors_r8.py``.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from acb_common import get_logger
from acb_common.db import tenant_session
from gateway.jobs import queue, worker
from gateway.kb_index import embed as embed_door
from gateway.kb_index.index import vector_literal
from gateway.routes.projects.core import (
    CLOSING_CATEGORIES,
    task_visibility_clause,
    triage_exclusion_clause,
)
from gateway.routes.projects.flags import task_vectors_allowed
from sqlalchemy import text

_log = get_logger("projects.task_vectors")

#: The job kind. The CHECK ``jobs_kind`` is a regex, so a kind needs no migration.
KIND = "task.embed"

#: The name of each call in the logs, and the agent of the job scope.
FEATURE = "projects.task_vectors"

#: The app that a call reports.
MODULE_SLUG = "projects"

#: The type names that get a vector, in lower case. Types are org vocabulary,
#: so the match is by name and with no case (§3.1).
TYPE_NAMES: tuple[str, ...] = ("bug", "ticket")

#: The days a closed task keeps its row (§3.1).
CLOSED_DAYS = 90

#: The failures of one text before the task waits for a new text.
MAX_FAILURES = 3

#: The characters of the embedded text, about 1,000 tokens.
TEXT_CLIP = 4000

#: The jobs that one daily reconcile enqueues for one org, at most.
RECONCILE_LIMIT = 500

#: The separator of the dedupe digest. Postgres text cannot hold it.
_SEPARATOR = "\x00"

#: The md5 of the embedded text, in SQL. The read, the guard of the write and
#: the reconcile use this one expression, so they never disagree.
_MD5 = "md5(coalesce(t.title, '') || E'\\n' || coalesce(t.description, ''))"


# ── The gate ────────────────────────────────────────────────────────────────


def jobs_enabled(org: str | None) -> bool:
    """True when a task write of *org* may enqueue. No database work.

    It needs the org on ``TASK_VECTORS_ORGS``, the worker on
    (``worker.worker_enabled``) and :data:`KIND` registered. ``queue.prune``
    deletes no queued row, so a queue with no worker would grow with no bound."""
    if not org or not task_vectors_allowed(org):
        return False
    if not worker.worker_enabled():
        return False
    return KIND in worker.kinds()


# ── The trigger ─────────────────────────────────────────────────────────────


def _watched(row: Any) -> tuple[str, str, str, str, str]:
    """The fields whose change can change the vector or the state of a row.
    An archive or a merge sets ``archived_at``, so it gives another key."""
    return (
        getattr(row, "title", None) or "",
        getattr(row, "description", None) or "",
        str(getattr(row, "status_id", None) or ""),
        str(getattr(row, "type_id", None) or ""),
        "archived" if getattr(row, "archived_at", None) is not None else "",
    )


def dedupe_key(task_id: str, row: Any) -> str:
    """``task_embed:<task_id>:<sha256 hex>`` of the watched fields: 112
    characters, under the 200 of ``queue.DEDUPE_CHARS``."""
    digest = hashlib.sha256(_SEPARATOR.join(_watched(row)).encode("utf-8")).hexdigest()
    return f"task_embed:{task_id}:{digest}"


async def enqueue_embed(
    db: Any, task_id: str, org: str | None, *, row: Any, before: Any = None,
) -> queue.Enqueued | None:
    """Queue one ``task.embed`` job on the session *db* of the write.

    *row* is the task after the write, and *org* is the tenant that *db*
    binds. Given *before*, nothing happens unless a watched field changed.
    Answers the job, or None when the gate is closed, nothing changed or the
    enqueue failed. It never raises an ``Exception``, and the session stays
    usable."""
    if not jobs_enabled(org):
        return None
    try:
        if before is not None and _watched(before) == _watched(row):
            return None
        async with db.begin_nested():
            return await queue.enqueue(
                db, KIND, {"task_id": str(task_id)},
                dedupe_key=dedupe_key(str(task_id), row),
            )
    except Exception as exc:
        # The class only. An error of the driver quotes the statement.
        _log.warning("task_vectors.enqueue_failed", task_id=str(task_id),
                     error=type(exc).__name__)
        return None


# ── The decision ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class TaskState:
    """The task and its row, as the job reads them. Never logged."""

    task_id: str
    title: str | None
    description: str | None
    category: str
    type_name: str | None
    content_md5: str
    has_row: bool = False
    row_md5: str | None = None
    has_vector: bool = False
    failures: int = 0
    closed: bool = False
    #: ``pm_tasks.archived_at`` is set: an archive or a merge. It counts as
    #: closed, because the status of a merged stub does not change.
    archived: bool = False


def eligible_type(type_name: str | None) -> bool:
    """True for a type named Bug or Ticket, with no case."""
    return (type_name or "").strip().lower() in TYPE_NAMES


def is_open(category: str | None) -> bool:
    """True when the status category does not close the task."""
    return (category or "") not in CLOSING_CATEGORIES


def decide(state: TaskState) -> str:
    """The one action of the job.

    * ``drop``: the type is not Bug or Ticket, and a row exists.
    * ``close``: the task is closed or archived (a merge archives its
      source), and its row is not marked closed.
    * ``reopen``: the task is open, its row is closed, and its text has a
      vector or has failed too often.
    * ``embed``: the task is open and eligible, and it has no row, its text
      changed, or its last try failed fewer than :data:`MAX_FAILURES` times.
    * ``none``: nothing to do. A closed task with no row stays with no row.
    """
    if not eligible_type(state.type_name):
        return "drop" if state.has_row else "none"
    if state.archived or not is_open(state.category):
        return "close" if state.has_row and not state.closed else "none"
    same = state.has_row and state.row_md5 == state.content_md5
    if same and (state.has_vector or state.failures >= MAX_FAILURES):
        return "reopen" if state.closed else "none"
    return "embed"


def task_text(state: TaskState) -> str:
    """The text that the door embeds: the title and the description, clipped.

    The md5 covers the whole text, also past the clip, so an edit past the
    clip still re-embeds the task."""
    return f"{state.title or ''}\n{state.description or ''}".strip()[:TEXT_CLIP]


# ── SQL ─────────────────────────────────────────────────────────────────────

_READ_SQL = (
    "SELECT t.id::text AS task_id, t.title, t.description, t.created_by, "
    f"s.category, ty.name AS type_name, {_MD5} AS content_md5, "
    "v.task_id IS NOT NULL AS has_row, v.content_md5 AS row_md5, "
    "v.embedding IS NOT NULL AS has_vector, coalesce(v.failures, 0) AS failures, "
    "v.closed_at IS NOT NULL AS closed, t.archived_at IS NOT NULL AS archived "
    "FROM pm_tasks t "
    "JOIN pm_task_statuses s ON s.id = t.status_id "
    "LEFT JOIN pm_task_types ty ON ty.id = t.type_id "
    "LEFT JOIN pm_task_vectors v ON v.task_id = t.id "
    "WHERE t.id = CAST(:task_id AS uuid) AND t.organization_id = CAST(:o AS uuid)"
)

_ASSIGNEES_SQL = (
    "SELECT assignee FROM pm_task_assignees "
    "WHERE task_id = CAST(:task_id AS uuid) ORDER BY assignee"
)

#: One vector. ``INSERT … SELECT`` from the task, guarded on the md5 that the
#: job read, so a task edited or deleted since the read writes nothing.
_VECTOR_SQL = (
    "INSERT INTO pm_task_vectors (task_id, organization_id, content_md5, "
    "embedding, embedded_at, failures, closed_at) "
    "SELECT t.id, t.organization_id, :md5, CAST(:vec AS vector), now(), 0, NULL "
    "FROM pm_tasks t "
    f"WHERE t.id = CAST(:task_id AS uuid) AND t.organization_id = CAST(:o AS uuid) "
    f"AND {_MD5} = :md5 "
    "ON CONFLICT (task_id) DO UPDATE SET content_md5 = EXCLUDED.content_md5, "
    "embedding = EXCLUDED.embedding, embedded_at = EXCLUDED.embedded_at, "
    "failures = 0, closed_at = NULL"
)

#: One failure. The count starts again at 1 when the text changed, and the
#: vector of an older text is cleared, so a row never pairs a new md5 with an
#: old vector.
_FAILED_SQL = (
    "INSERT INTO pm_task_vectors (task_id, organization_id, content_md5, "
    "embedding, embedded_at, failures, closed_at) "
    "SELECT t.id, t.organization_id, :md5, NULL, NULL, 1, NULL "
    "FROM pm_tasks t "
    f"WHERE t.id = CAST(:task_id AS uuid) AND t.organization_id = CAST(:o AS uuid) "
    f"AND {_MD5} = :md5 "
    "ON CONFLICT (task_id) DO UPDATE SET "
    "failures = CASE WHEN pm_task_vectors.content_md5 = EXCLUDED.content_md5 "
    "AND pm_task_vectors.embedding IS NULL "
    "THEN LEAST(pm_task_vectors.failures + 1, 32767) ELSE 1 END, "
    "embedding = NULL, embedded_at = NULL, closed_at = NULL, "
    "content_md5 = EXCLUDED.content_md5"
)

#: A task that waits for credits (task 7289): the vector of an older text goes
#: away, so the search never serves the old words. No failure counts, and the
#: md5 of the row stays, so the reconcile finds the task again.
_OUTDATED_SQL = (
    "UPDATE pm_task_vectors v SET embedding = NULL, embedded_at = NULL "
    "FROM pm_tasks t WHERE t.id = v.task_id "
    "AND v.task_id = CAST(:task_id AS uuid) AND v.organization_id = CAST(:o AS uuid) "
    f"AND v.embedding IS NOT NULL AND v.content_md5 <> :md5 AND {_MD5} = :md5"
)

#: A task with no text or no payer: the row says "wait for an edit". It holds
#: :data:`MAX_FAILURES` failures and no vector, so :func:`decide` and the
#: reconcile skip it until the md5 changes. Without it, the reconcile would
#: pick the same first :data:`RECONCILE_LIMIT` tasks on each day.
_PARKED_SQL = (
    "INSERT INTO pm_task_vectors (task_id, organization_id, content_md5, "
    "embedding, embedded_at, failures, closed_at) "
    "SELECT t.id, t.organization_id, :md5, NULL, NULL, :max_failures, NULL "
    "FROM pm_tasks t "
    f"WHERE t.id = CAST(:task_id AS uuid) AND t.organization_id = CAST(:o AS uuid) "
    f"AND {_MD5} = :md5 "
    "ON CONFLICT (task_id) DO UPDATE SET content_md5 = EXCLUDED.content_md5, "
    "embedding = NULL, embedded_at = NULL, failures = EXCLUDED.failures, closed_at = NULL"
)

#: The task closed: its 90 days start at ``archived_at``, then
#: ``completed_at``, or now.
_CLOSE_SQL = (
    "UPDATE pm_task_vectors v "
    "SET closed_at = coalesce(t.archived_at, t.completed_at, now()) "
    "FROM pm_tasks t WHERE t.id = v.task_id AND v.task_id = CAST(:task_id AS uuid) "
    "AND v.organization_id = CAST(:o AS uuid) AND v.closed_at IS NULL"
)

_REOPEN_SQL = (
    "UPDATE pm_task_vectors SET closed_at = NULL "
    "WHERE task_id = CAST(:task_id AS uuid) AND organization_id = CAST(:o AS uuid)"
)

_DROP_SQL = (
    "DELETE FROM pm_task_vectors "
    "WHERE task_id = CAST(:task_id AS uuid) AND organization_id = CAST(:o AS uuid)"
)

#: The rows that closed more than :data:`CLOSED_DAYS` days ago. RLS holds the
#: delete to the bound org, and the WHERE says so too.
_PRUNE_SQL = (
    "DELETE FROM pm_task_vectors "
    "WHERE organization_id = CAST(:o AS uuid) AND closed_at IS NOT NULL "
    "AND closed_at < now() - make_interval(days => :days)"
)

#: The tasks whose row is missing, stale or in the wrong state: the rule of
#: :func:`decide`, in SQL, so the reconcile enqueues only work. The work that
#: needs no credits goes first, then a vector of an older text. So the tasks
#: that wait for credits never keep the other work out of the limit (task 7289).
_CLOSED = "(s.category = ANY(:closing) OR t.archived_at IS NOT NULL)"
_STALE_SQL = (
    "SELECT t.id::text AS task_id FROM pm_tasks t "
    "JOIN pm_task_statuses s ON s.id = t.status_id "
    "LEFT JOIN pm_task_types ty ON ty.id = t.type_id "
    "LEFT JOIN pm_task_vectors v ON v.task_id = t.id "
    "WHERE t.organization_id = CAST(:o AS uuid) AND ("
    " (v.task_id IS NULL AND lower(btrim(ty.name)) = ANY(:types) "
    f"  AND NOT {_CLOSED})"
    " OR (v.task_id IS NOT NULL AND ("
    "  ty.name IS NULL OR NOT (lower(btrim(ty.name)) = ANY(:types))"
    f"  OR ({_CLOSED} AND v.closed_at IS NULL)"
    f"  OR (NOT {_CLOSED} AND ("
    f"   v.closed_at IS NOT NULL OR v.content_md5 <> {_MD5}"
    "   OR (v.embedding IS NULL AND v.failures < :max_failures))))))"
    " ORDER BY CASE"
    "  WHEN v.task_id IS NULL THEN 2"
    f"  WHEN ty.name IS NULL OR NOT (lower(btrim(ty.name)) = ANY(:types)) OR {_CLOSED} THEN 0"
    f"  WHEN v.content_md5 = {_MD5}"
    "   AND (v.embedding IS NOT NULL OR v.failures >= :max_failures) THEN 0"
    "  WHEN v.embedding IS NOT NULL THEN 1 ELSE 2 END, t.id LIMIT :n"
)


#: The tenant that the session binds (``acb_common.db.tenant_session``).
_BOUND_ORG_SQL = "SELECT NULLIF(current_setting('app.tenant_id', true), '')"


def _params(org: str, task_id: str, **more: Any) -> dict[str, Any]:
    return {"o": org, "task_id": task_id, **more}


async def read_state(db: Any, org: str, task_id: str) -> tuple[TaskState, list[str]] | None:
    """The task, its row and its payer candidates, or None when it is gone."""
    row = (await db.execute(text(_READ_SQL), _params(org, task_id))).fetchone()
    if row is None:
        return None
    state = TaskState(
        task_id=str(row.task_id), title=row.title, description=row.description,
        category=str(row.category or ""), type_name=row.type_name,
        content_md5=str(row.content_md5), has_row=bool(row.has_row),
        row_md5=row.row_md5, has_vector=bool(row.has_vector),
        failures=int(row.failures or 0), closed=bool(row.closed),
        archived=bool(row.archived),
    )
    assignees = (await db.execute(text(_ASSIGNEES_SQL), {"task_id": task_id})).fetchall()
    candidates = [str(row.created_by or "")] + [str(a.assignee or "") for a in assignees]
    # SF-7: the admin of the repo of a GitHub task. One shared read (SF-7b).
    from gateway import github_issues

    candidates += await github_issues.payer_admins(db, org, task_id)
    return state, candidates


# ── The job ─────────────────────────────────────────────────────────────────


def _now() -> datetime:
    return datetime.now(UTC)


def _task_id(payload: dict[str, Any]) -> str | None:
    raw = payload.get("task_id") if isinstance(payload, dict) else None
    try:
        return str(uuid.UUID(str(raw)))
    except (TypeError, ValueError):
        return None


async def _settle(org: str, claim: queue.Claim, sql: str | None = None,
                  params: dict[str, Any] | None = None) -> int:
    """Hold the claim, run *sql* if any, and complete, in one session.
    Answers the rows that *sql* changed."""
    changed = 0
    async with tenant_session(org) as db:
        if not await queue.hold(db, claim):
            return 0
        if sql is not None:
            changed = int((await db.execute(text(sql), params or {})).rowcount or 0)
        await queue.complete(db, claim, now=_now())
    return changed


async def _payer(org: str, candidates: Iterable[str]) -> tuple[str | None, bool]:
    """The first candidate that is an ACTIVE member of *org*, or None, and
    whether a read failed. A failed read proves nothing, so that candidate
    does not pay, and the job does not park the task on it."""
    from gateway import my_day_loop

    seen: set[str] = set()
    failed = False
    for raw in candidates:
        member = raw.strip().lower()
        if "@" not in member or member in seen:
            continue
        seen.add(member)
        try:
            if await my_day_loop.departed(org, member) is None:
                return member, failed
        except Exception:  # a failed read does not prove the member
            failed = True
    return None, failed


async def _wait_for_credits(org: str, claim: queue.Claim, params: dict[str, Any]) -> None:
    """Settle a job of an org with no credits. No model ran, so no failure
    counts."""
    await _settle(org, claim, _OUTDATED_SQL, params)
    _log.info("task_vectors.job", task_id=params["task_id"], action="skipped",
              reason="no_credits")


async def run_job(org: str, payload: dict[str, Any], claim: queue.Claim) -> None:
    """The detached handler of :data:`KIND` (see the module text)."""
    from acb_common._log import job_member_scope
    from acb_llm import decide_policy

    task_id = _task_id(payload)
    if task_id is None:
        async with tenant_session(org) as db:
            await queue.give_up(db, claim, "bad payload", now=_now())
        return
    if not task_vectors_allowed(org):
        await _settle(org, claim)
        return
    async with tenant_session(org) as db:
        found = await read_state(db, org, task_id)
    if found is None:
        await _settle(org, claim)
        return
    state, candidates = found
    action = decide(state)
    params = _params(org, task_id)
    if action == "none":
        await _settle(org, claim)
        return
    if action in ("close", "reopen", "drop"):
        sql = {"close": _CLOSE_SQL, "reopen": _REOPEN_SQL, "drop": _DROP_SQL}[action]
        await _settle(org, claim, sql, params)
        _log.info("task_vectors.job", task_id=task_id, action=action)
        return
    words = task_text(state)
    member, read_failed = await _payer(org, candidates) if words else (None, False)
    params["md5"] = state.content_md5
    if member is None:
        if read_failed:
            # An identity read failed: park nothing. The reconcile tries again.
            await _settle(org, claim)
        else:
            # No text or no payer: park the row until the text changes, so the
            # reconcile goes on to the tasks after it.
            await _settle(org, claim, _PARKED_SQL, {**params, "max_failures": MAX_FAILURES})
        _log.info("task_vectors.job", task_id=task_id, action="skipped",
                  reason="no_text" if not words else
                  ("identity_failed" if read_failed else "no_member"))
        return
    if decide_policy.cooling(org, area=decide_policy.EMBED_JOBS_AREA):
        await _wait_for_credits(org, claim, params)
        return
    refused: list[int] = []
    # No session is open here: the read above has closed, and the write
    # below opens its own.
    with job_member_scope(member, app=MODULE_SLUG, agent=FEATURE):
        raw = await embed_door.embed([words], org=org, on_refusal=refused.append)
    vector = raw[0] if raw else None
    usable = isinstance(vector, list | tuple) and len(vector) == embed_door.EMBED_DIMS
    if usable:
        params["vec"] = vector_literal(list(vector))
        wrote = await _settle(org, claim, _VECTOR_SQL, params)
    elif 402 in refused:
        decide_policy.start_cooldown(org, area=decide_policy.EMBED_JOBS_AREA)
        await _wait_for_credits(org, claim, params)
        return
    else:
        wrote = await _settle(org, claim, _FAILED_SQL, params)
    _log.info("task_vectors.job", task_id=task_id,
              action="embedded" if usable else "failed", wrote=wrote)


# ── The prune and the reconcile ─────────────────────────────────────────────


async def prune_hook(db: Any, today: date) -> None:
    """The ``worker.prune_hooks`` hook: delete the rows closed more than
    :data:`CLOSED_DAYS` days ago, then, with the flag on, enqueue the stale
    tasks. Never raises: each step runs in a savepoint, and a failure is one
    log line with the class only."""
    deleted = 0
    try:
        # The org is the tenant that the prune session binds, so it can never
        # differ from the rows that RLS lets this session touch.
        org = (await db.execute(text(_BOUND_ORG_SQL))).scalar()
    except Exception as exc:
        _log.warning("task_vectors.prune_failed", error=type(exc).__name__)
        return
    if not org:
        return
    org = str(org)
    try:
        async with db.begin_nested():
            result = await db.execute(text(_PRUNE_SQL), {"o": org, "days": CLOSED_DAYS})
            deleted = int(result.rowcount or 0)
    except Exception as exc:
        _log.warning("task_vectors.prune_failed", error=type(exc).__name__)
    queued = await reconcile(db, org, today)
    if deleted or queued:
        _log.info("task_vectors.pruned", deleted=deleted, queued=queued)


async def reconcile(db: Any, org: str, today: date) -> int:
    """Enqueue one job for each stale task of *org*, at most
    :data:`RECONCILE_LIMIT`. Nothing with the gate closed. Never raises."""
    if not jobs_enabled(org):
        return 0
    queued = 0
    try:
        async with db.begin_nested():
            rows = (await db.execute(text(_STALE_SQL), {
                "o": org, "types": list(TYPE_NAMES),
                "closing": sorted(CLOSING_CATEGORIES),
                "max_failures": MAX_FAILURES, "n": RECONCILE_LIMIT,
            })).fetchall()
            for row in rows:
                done = await queue.enqueue(
                    db, KIND, {"task_id": str(row.task_id)},
                    dedupe_key=f"task_embed:{row.task_id}:sweep:{today.isoformat()}",
                )
                queued += int(done.created)
    except Exception as exc:
        _log.warning("task_vectors.reconcile_failed", error=type(exc).__name__)
        return 0
    return queued


# ── The read ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Nearest:
    """One task near the query. ``closed`` is True inside its 90 days."""

    task_id: str
    distance: float
    closed: bool


def nearest_sql(vis: Any, *, include_triage: bool = False) -> str:
    """The read of :func:`nearest`. The visibility clause sits in the WHERE,
    so no row the member may not see leaves the database. A task parked in
    triage is out unless *include_triage* (``core.triage_exclusion_clause``,
    as each search read)."""
    triage = "" if include_triage else f"AND {triage_exclusion_clause('t')} "
    return (
        "SELECT v.task_id::text AS task_id, "
        "(v.embedding <=> CAST(:vec AS vector)) AS distance, "
        "v.closed_at IS NOT NULL AS closed "
        "FROM pm_task_vectors v "
        "JOIN pm_tasks t ON t.id = v.task_id AND t.organization_id = v.organization_id "
        "WHERE v.organization_id = CAST(:vis_org AS uuid) AND v.embedding IS NOT NULL "
        f"AND {task_visibility_clause(vis, 't')} "
        f"{triage}"
        "AND (CAST(:exclude AS uuid) IS NULL OR v.task_id <> CAST(:exclude AS uuid)) "
        "ORDER BY v.embedding <=> CAST(:vec AS vector), v.task_id "
        "LIMIT :n"
    )


async def nearest(
    db: Any, vis: Any, vector: Sequence[float], *, limit: int = 10,
    exclude_task_id: str | None = None, include_triage: bool = False,
) -> list[Nearest]:
    """The tasks nearest *vector* that the member of *vis* may see.

    *db* is the caller's tenant session, and *vis* is its
    ``core.resolve_visibility`` answer. A *vis* with no org sees nothing,
    because each arm compares a column to a NULL org."""
    if vis is None or not getattr(vis, "organization_id", None):
        return []
    if len(vector) != embed_door.EMBED_DIMS or limit < 1:
        return []
    # RLS and the clause filter AFTER the HNSW scan, so an iterative scan keeps
    # reading until the LIMIT is met (as ``kb_index.query``).
    await db.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
    sql = nearest_sql(vis, include_triage=include_triage)
    rows = (await db.execute(text(sql), {
        **vis.params, "vec": vector_literal(list(vector)), "n": int(limit),
        "exclude": exclude_task_id,
    })).fetchall()
    return [Nearest(task_id=str(r.task_id), distance=float(r.distance), closed=bool(r.closed))
            for r in rows]


def stored_vector_sql(vis: Any) -> str:
    """The read of :func:`stored_vector`: the vector of one task, with the
    visibility clause in the WHERE (WS-SF SF-2, ``software_factory.md`` §3.2)."""
    return (
        "SELECT v.embedding::text AS embedding "
        "FROM pm_task_vectors v "
        "JOIN pm_tasks t ON t.id = v.task_id AND t.organization_id = v.organization_id "
        "WHERE v.task_id = CAST(:task_id AS uuid) "
        "AND v.organization_id = CAST(:vis_org AS uuid) AND v.embedding IS NOT NULL "
        f"AND {task_visibility_clause(vis, 't')}"
    )


async def stored_vector(db: Any, vis: Any, task_id: str) -> list[float] | None:
    """The stored vector of *task_id*, or None (WS-SF SF-2).

    The seed of ``similar.find_similar_tasks`` uses it, so a search by a task
    sends no embed call. None when the task has no vector, when the member of
    *vis* may not see the task, and when *vis* has no org."""
    if vis is None or not getattr(vis, "organization_id", None):
        return None
    row = (await db.execute(text(stored_vector_sql(vis)), {
        **vis.params, "task_id": str(task_id),
    })).fetchone()
    raw = getattr(row, "embedding", None) if row is not None else None
    if not raw:
        return None
    try:
        vector = [float(x) for x in str(raw).strip("[]").split(",")]
    except ValueError:
        return None
    return vector if len(vector) == embed_door.EMBED_DIMS else None


# ── Registration ────────────────────────────────────────────────────────────


def register_jobs(*, replace: bool = False) -> None:
    """Register the kind and add the prune hook. Safe to call twice."""
    worker.register(KIND, run_job, mode="detached", idempotent=True, replace=replace,
                    effect="own_rows")
    if prune_hook not in worker.prune_hooks:
        worker.prune_hooks.append(prune_hook)


register_jobs()


__all__ = [
    "CLOSED_DAYS",
    "FEATURE",
    "KIND",
    "MAX_FAILURES",
    "RECONCILE_LIMIT",
    "TYPE_NAMES",
    "Nearest",
    "TaskState",
    "decide",
    "dedupe_key",
    "eligible_type",
    "enqueue_embed",
    "is_open",
    "jobs_enabled",
    "nearest",
    "nearest_sql",
    "prune_hook",
    "read_state",
    "reconcile",
    "register_jobs",
    "run_job",
    "stored_vector",
    "stored_vector_sql",
    "task_text",
]
