"""Projects · the batch path of a set of tasks (MCP-G28b, Metorite task 2541).

Spec: ``project-docs/specs/external_agent_access.md`` §9.2, "MCP-G28b, the
batch path: six decisions" (owner, 2026-12-09).

    POST /projects/tasks/batch    → one outcome for each item

**One place locks, checks and writes a set of tasks.** Each item is
``{task_id, if_match, fields}``, so each task gets its own fields and its own
version. ``update_tasks`` of the MCP edge sends its whole call here as ONE
signed write. ``bulk_edit``, MCP-G26, MCP-G27, MCP-G29 and MCP-G3 move onto
this module in their own slices.

**The order of one call (decision 2).**

1. The shape: 1 to :data:`MAX_BATCH` items, each task once, or 422.
2. Each item in memory: the fields, the values and the ``If-Match`` token.
   An item with a field outside :data:`BATCH_FIELDS` fails alone, before any
   write.
3. One tenant session and one transaction. ONE locked read of every row of
   the call, in id order, with the visibility clause and the archive flag of
   each project.
4. Each item in memory again: visibility (``not_found``, never a 403), the
   archived project and the ``If-Match`` rule of ``precondition_holds``. A
   failed item gets its own code, and the rest go on. Then the write fence
   of an agent session (SW-16b, ``write_fence.outside_of``): at most one
   query for the items that passed. A person, an org off the flag and a
   session with no MCP stamp run no query. A flag-on MCP session that holds
   no task runs the one held-task query, and each item passes. An item
   outside the fence fails with ``outside_write_fence``.
5. The items that pass: ONE ``UPDATE`` and the set form of the field-change
   door (``core.record_field_changes``). No query runs inside a loop, and no
   item takes a savepoint.
6. A database error rolls the whole call back. Then each item answers
   ``busy``, so no call is half written.

**Scope (decision 6).** Only the fields of ``automation.PATCHABLE_FIELDS``.
These have no cascade. A status, an assignee, a tag, a move, a parent, a
project, a Check and an epic contract stay on their own routes.

**After the commit.** The PATCH of one task does five more things, and the
batch does them too, with the same helpers, after the commit of the write:

* It tells the open run of each task whose title or description moved
  (``agent_notices.notify_task_changed``, EOS-4). It sends the names of the
  fields that moved, as the PATCH does, so an edit that sets the same value
  sends nothing.

* It makes the editor a watcher of each changed task
  (``watchers.ensure_watchers``).
* It notifies each person whom a new description names for the first time,
  and makes each one a watcher (``notifications.new_mentions`` and
  ``notify``).
* It queues the alignment check, the vector and the triage jobs of each
  task whose title or description changed (``align.trigger.enqueue_check``,
  ``task_vectors.enqueue_embed`` and ``align.trigger.enqueue_triage``).
  Each helper compares the row of the locked read with the new row, and
  queues nothing when the text is the same or its flag is off.
* It links the new text of each task whose title or description changed
  (``text_links.link_from_text``), in groups of at most
  ``MAX_TASKS_PER_SAVE`` tasks.

The write is ONE transaction with one tenant bind. After the commit, the
watchers, the notices and the jobs run in ONE second transaction, in id
order, so the write keeps a fixed count of statements. Each task of that
pass runs in its own savepoint. A task that fails logs one line, and the
other tasks and the write stand. Each group of links runs in its own
transaction inside ``link_from_text``. Then the call emits
``pm.task.updated`` for each changed task.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_auth.agent_oauth import WRITE_ROWS_PER_CALL
from acb_common import get_logger
from fastapi import Depends, HTTPException
from gateway.align.trigger import enqueue_check, enqueue_triage
from gateway.db import current_tenant
from gateway.routes.projects.automation import PATCHABLE_FIELDS
from gateway.routes.projects.core import (
    _PLAIN_UUID,
    TaskIn,
    TaskModel,
    _tenant_session,
    actor,
    assert_project_open_for_writes,
    coerce_write_values,
    diff_changes,
    emit,
    parse_precondition,
    precondition_holds,
    record_field_changes,
    resolve_visibility,
    router,
    row_to_dict,
    task_visibility_clause,
    transient_as_409,
)
from gateway.routes.projects.due_day import date_only, noon_of
from gateway.routes.projects.filters import attach_agent_state, hide_run_parents
from gateway.routes.projects.notifications import excerpt_of, new_mentions, notify
from gateway.routes.projects.personal import stored_zone
from gateway.routes.projects.task_vectors import enqueue_embed
from gateway.routes.projects.tasks import _refuse_agent_values
from gateway.routes.projects.text_links import MAX_TASKS_PER_SAVE, link_from_text, saved_texts
from gateway.routes.projects.watchers import ensure_watchers
from gateway.routes.projects.write_fence import WRITE_FENCE, outside_of
from pydantic import BaseModel, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

_log = get_logger("gateway.projects.batch")

#: Decision 4: the most items of one call. It is the most rows of one write
#: call of branch 0, so no second number exists.
MAX_BATCH = WRITE_ROWS_PER_CALL

#: Decision 6: the fields that one item may change.
BATCH_FIELDS: tuple[str, ...] = PATCHABLE_FIELDS

#: The code of a failed item. The MCP edge holds a copy of each code and maps
#: it to its own fixed text. ``test_mcp_batch_path_r8.py`` pins the copies.
ITEM_NOT_FOUND = "not_found"
ITEM_STALE = "stale"
ITEM_ARCHIVED = "archived"
ITEM_FIELD = "field_not_in_batch"
ITEM_EMPTY = "empty"
ITEM_INVALID = "invalid"
ITEM_BUSY = "busy"
#: SW-16b: the task is outside the write fence of the agent session. The
#: code of the 403 of each single-task route (``write_fence.WRITE_FENCE``).
ITEM_FENCE = WRITE_FENCE

#: The SQL type of each field of :data:`BATCH_FIELDS`, the column type of
#: ``pm_tasks``. The write reads its values through ``jsonb_to_recordset``.
_FIELD_TYPES: dict[str, str] = {
    "title": "text",
    "description": "text",
    "importance": "smallint",
    "leveraged": "boolean",
    "due_at": "timestamptz",
    "start_date": "date",
    "estimate_mins": "integer",
}
if set(_FIELD_TYPES) != set(BATCH_FIELDS):  # pragma: no cover - an import-time guard
    raise RuntimeError("_FIELD_TYPES must name each field of BATCH_FIELDS")

#: The range of each whole-number column. A value outside it fails its item
#: in memory, so Postgres never refuses the write of the whole call.
_INT_RANGES: dict[str, tuple[int, int]] = {
    "importance": (-(2**15), 2**15 - 1),
    "estimate_mins": (-(2**31), 2**31 - 1),
}

#: Decision 2: ONE locked read of every row of the call. ``ORDER BY t.id``
#: takes the row locks in id order, so two calls with crossed sets wait and
#: never deadlock. The archive flag of each project comes in the same read.
_LOCK_SQL = (
    "SELECT t.*, p.archived_at AS project_archived_at"
    "  FROM pm_tasks t JOIN pm_projects p ON p.id = t.project_id"
    " WHERE t.id = ANY(CAST(:batch_ids AS uuid[])) AND {visible}"
    " ORDER BY t.id FOR UPDATE OF t"
)

#: Decision 2: ONE set-based write of every item that passed. Each item sets
#: only the fields that it sent: ``set_<field>`` says which.
_WRITE_SQL = (
    "UPDATE pm_tasks t SET "
    + ", ".join(
        f"{name} = CASE WHEN v.set_{name} THEN v.{name} ELSE t.{name} END" for name in BATCH_FIELDS
    )
    + ", updated_at = now()"
    " FROM jsonb_to_recordset(CAST(:batch_rows AS jsonb)) AS v(id uuid, "
    + ", ".join(f"set_{name} boolean, {name} {_FIELD_TYPES[name]}" for name in BATCH_FIELDS)
    + ") WHERE t.id = v.id RETURNING t.*"
)


class BatchItemIn(BaseModel):
    task_id: str
    #: The version of the task, as ``If-Match`` of a PATCH. An absent token
    #: passes (D-PM-20), as it does for the PATCH.
    if_match: str | None = None
    fields: dict[str, Any] = {}


class BatchIn(BaseModel):
    items: list[BatchItemIn]


@dataclass
class _Item:
    """One item of a call while the route checks it."""

    task_id: str
    key: str
    values: dict[str, Any] = field(default_factory=dict)
    token: datetime | None = None
    bad_token: bool = False
    error: str | None = None
    row: Any = None


def _key(task_id: str) -> str:
    return (task_id or "").strip().lower()


def _check_values(user: UserContext, item: _Item, fields: dict[str, Any]) -> None:
    """Decision 6, in memory: the fields and the values of one item.

    The rules are those of ``PATCH /tasks/{id}`` for these fields: the body
    model ``TaskIn``, the limits of a signed agent and the parse of a date
    and an instant. A title cannot be blank. A date with no time stays a
    date here, and :func:`_store_dues` makes it local noon.
    """
    if not fields:
        item.error = ITEM_EMPTY
        return
    if any(name not in BATCH_FIELDS for name in fields):
        item.error = ITEM_FIELD
        return
    try:
        values = TaskIn.model_validate(fields).model_dump(include=set(fields))
        _refuse_agent_values(user, values)
        if date_only(values.get("due_at")) is None:
            coerce_write_values({"due_at": values.get("due_at")})
        coerce_write_values({"start_date": values.get("start_date")})
    except (ValidationError, HTTPException):
        item.error = ITEM_INVALID
        return
    if "title" in values and not str(values["title"] or "").strip():
        item.error = ITEM_INVALID
        return
    if not _fits_columns(values):
        item.error = ITEM_INVALID
        return
    item.values = values


def _fits_columns(values: dict[str, Any]) -> bool:
    """True when Postgres takes each value: a whole number in the range of
    its column, and a text with no NUL character."""
    for name, (low, high) in _INT_RANGES.items():
        value = values.get(name)
        if value is not None and not low <= value <= high:
            return False
    return not any(
        isinstance(values.get(name), str) and "\x00" in values[name]
        for name in ("title", "description")
    )


def _check_items(user: UserContext, payload: BatchIn) -> list[_Item]:
    """Decision 2, step 1 and step 2: the shape of the call, then each item
    in memory. Raises 422 for the shape. No query."""
    if not payload.items:
        raise HTTPException(status_code=422, detail="No tasks in the batch.")
    if len(payload.items) > MAX_BATCH:
        raise HTTPException(
            status_code=422,
            detail=f"At most {MAX_BATCH} tasks per batch; got {len(payload.items)}.",
        )
    keys = [_key(i.task_id) for i in payload.items]
    if len(set(keys)) != len(keys):
        raise HTTPException(status_code=422, detail="Each task may be in a batch once.")
    items: list[_Item] = []
    for sent, key in zip(payload.items, keys, strict=True):
        item = _Item(task_id=sent.task_id, key=key)
        items.append(item)
        if not _PLAIN_UUID.fullmatch(key):
            item.error = ITEM_NOT_FOUND
            continue
        _check_values(user, item, sent.fields)
        if item.error is None and isinstance(sent.if_match, str):
            try:
                item.token = parse_precondition(sent.if_match)
            except HTTPException:
                item.bad_token = True
    return items


async def _store_dues(db: Any, user: UserContext, items: list[_Item]) -> None:
    """A date-only ``due_at`` becomes local noon of the member who writes
    (RX-5, the rule of ``personal.stored_due``). One read of the zone for
    the call, and only when an item sends such a date."""
    dated = [i for i in items if i.error is None and date_only(i.values.get("due_at"))]
    if not dated:
        return
    zone = await stored_zone(db, actor(user).lower())
    for item in dated:
        day = date_only(item.values["due_at"])
        if day is not None:
            item.values["due_at"] = noon_of(day, zone)


def _project_open(row: Any) -> bool:
    """The archive guard of ARC-2b (``core.assert_project_open_for_writes``)
    on the project fields of the locked read, so no read runs per item."""
    try:
        assert_project_open_for_writes(SimpleNamespace(archived_at=row.project_archived_at))
    except HTTPException:
        return False
    return True


def _judge(items: list[_Item], rows: list[Any]) -> list[_Item]:
    """Decision 2, step 4, in memory. Returns the items that pass."""
    found = {str(row.id): row for row in rows}
    passing: list[_Item] = []
    for item in items:
        if item.error is not None:
            continue
        row = found.get(item.key)
        if row is None:
            # A task of another org, a hidden task and no task at all read
            # the same (R5: 404, never 403).
            item.error = ITEM_NOT_FOUND
        elif not _project_open(row):
            item.error = ITEM_ARCHIVED
        elif item.bad_token:
            item.error = ITEM_INVALID
        elif item.token is not None and not precondition_holds(row, item.token):
            item.error = ITEM_STALE
        else:
            item.row = row
            passing.append(item)
    return passing


def _wire_value(value: Any) -> Any:
    """A value of a field as the JSON of the write. An instant with no zone
    is UTC, as the driver reads it for a PATCH."""
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _write_rows(passing: list[_Item]) -> str:
    rows = []
    for item in passing:
        values = coerce_write_values(item.values)
        row: dict[str, Any] = {"id": item.key}
        for name in BATCH_FIELDS:
            row[f"set_{name}"] = name in values
            row[name] = _wire_value(values.get(name))
        rows.append(row)
    return json.dumps(rows)


@dataclass
class _Written:
    items: list[_Item]
    after: dict[str, Any]
    answers: dict[str, dict[str, Any]]
    #: The names of the fields that moved, for each written task (EOS-4).
    moved: dict[str, list[str]] = field(default_factory=dict)


async def _write_set(db: Any, user: UserContext, items: list[_Item]) -> _Written:
    """Decision 2, steps 3 to 5, in the one transaction of the call."""
    vis = await resolve_visibility(db, user)
    await _store_dues(db, user, items)
    ids = sorted({i.key for i in items if i.error is None})
    rows = (
        (
            await db.execute(
                text(_LOCK_SQL.format(visible=task_visibility_clause(vis))),
                {"batch_ids": ids, **vis.params},
            )
        ).fetchall()
        if ids
        else []
    )
    passing = _judge(items, rows)
    # SW-16b: the write fence of an agent session, after the visibility of
    # step 4, so a hidden task stays `not_found`. At most one query for the
    # set. A person, an org off the flag and a session with no MCP stamp run
    # none. A flag-on MCP session that holds no task runs the one held-task
    # query, and each item passes.
    blocked = await outside_of(db, user, [item.key for item in passing])
    if blocked:
        for item in passing:
            if item.key in blocked:
                item.error = ITEM_FENCE
        passing = [item for item in passing if item.error is None]
    if not passing:
        return _Written(items=items, after={}, answers={})
    written = (
        await db.execute(
            text(_WRITE_SQL),
            {"batch_rows": _write_rows(passing)},
        )
    ).fetchall()
    after = {str(row.id): row for row in written}
    diffs = [
        (item.key, diff_changes(item.row, after[item.key], BATCH_FIELDS)) for item in passing
    ]
    await record_field_changes(db, created_by=actor(user), items=diffs)
    moved = {key: [str(c["field"]) for c in changes] for key, changes in diffs}
    answers = [row_to_dict(after[item.key], TaskModel) for item in passing]
    await attach_agent_state(db, answers)
    await hide_run_parents(db, vis, answers)
    return _Written(
        items=items, after=after, answers={str(a["id"]): a for a in answers}, moved=moved
    )


async def _watch_and_mention(user: UserContext, written: _Written, changed: list[_Item]) -> None:
    """The watchers, the mention notices and the jobs of the PATCH of one
    task, for each changed task, in one transaction after the commit of the
    write.

    The editor watches each changed task. A description notifies only the
    people that it names for the first time, and each one becomes a watcher.
    A task whose title or description changed queues its jobs, with the row
    of the locked read as ``before``. Each task runs in its own savepoint, so
    a task that fails logs one line, and the other tasks keep their work.
    """
    if not changed:
        return
    by = actor(user)
    org = current_tenant()
    try:
        async with _tenant_session() as db:
            # In id order, as the write locks its rows, so two calls with
            # crossed sets never deadlock on the watcher rows.
            for item in sorted(changed, key=lambda i: i.key):
                try:
                    async with db.begin_nested():
                        await _follow_up_one(db, item, written.after[item.key], by)
                except Exception as exc:  # One task only. The others go on.
                    _log.warning(
                        "projects.batch.follow_up_failed", error=type(exc).__name__, tasks=1
                    )
                if {"title", "description"} & set(item.values):
                    after = written.after[item.key]
                    # Each helper takes its own savepoint and never raises.
                    await enqueue_check(db, item.key, org, row=after, before=item.row)
                    await enqueue_embed(db, item.key, org, row=after, before=item.row)
                    await enqueue_triage(db, item.key, org, row=after, before=item.row)
    except Exception as exc:  # The write has landed, so any failure here only logs.
        _log.warning(
            "projects.batch.follow_up_failed", error=type(exc).__name__, tasks=len(changed)
        )


async def _follow_up_one(db: Any, item: _Item, after: Any, by: str) -> None:
    """The watchers and the mention notices of one changed task."""
    await ensure_watchers(db, item.key, [by], by=by)
    if "description" not in item.values:
        return
    added = new_mentions(getattr(item.row, "description", None), after.description)
    mentioned = await notify(
        db,
        recipients=added,
        kind="mention",
        task_id=item.key,
        actor_id=by,
        excerpt=excerpt_of(after.description),
    )
    await ensure_watchers(db, item.key, mentioned["notified"], by=by)


async def _link_texts(user: UserContext, changed: list[_Item]) -> None:
    """Link the new text of each task whose title or description changed.
    ``link_from_text`` reads at most ``MAX_TASKS_PER_SAVE`` tasks in one
    save, so the call sends the tasks in groups of that size."""
    saved = [(item.key, saved_texts(item.values, item.row)) for item in changed]
    saved = [(task_id, texts) for task_id, texts in saved if texts]
    for start in range(0, len(saved), MAX_TASKS_PER_SAVE):
        await link_from_text(user, saved[start : start + MAX_TASKS_PER_SAVE])


def _results(items: list[_Item], answers: dict[str, dict[str, Any]]) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    for item in items:
        task = answers.get(item.key)
        if item.error is None and task is not None:
            results.append({"task_id": item.task_id, "ok": True, "task": task})
        else:
            results.append({"task_id": item.task_id, "ok": False, "error": item.error or ITEM_BUSY})
    changed = sum(1 for r in results if r["ok"])
    return {"results": results, "changed": changed, "failed": len(results) - changed}


@router.post("/tasks/batch")
@transient_as_409
async def batch_edit(
    payload: BatchIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Change the plain fields of up to :data:`MAX_BATCH` tasks, each with
    its own fields and its own ``If-Match``, in one transaction.

    A failed item never stops the others, and each item says what happened
    to it. A database error writes nothing, and each item answers ``busy``.
    """
    items = _check_items(user, payload)
    try:
        async with _tenant_session() as db:
            written = await _write_set(db, user, items)
    except SQLAlchemyError as exc:
        # Decision 2: the session rolled the whole call back. A deadlock, a
        # lock time-out and a lost connection all land here.
        _log.warning("projects.batch.rolled_back", error=type(exc).__name__, items=len(items))
        for item in items:
            item.error = item.error or ITEM_BUSY
        return _results(items, {})
    answer = _results(written.items, written.answers)
    changed = [item for item in written.items if item.key in written.answers]
    # After the commit. The watchers, the notices and the jobs run in one transaction,
    # each group of links runs in its own, and `emit` is best effort.
    # WS-MCP EOS-4, as the PATCH: a moved title or description tells the open
    # run of the task. Only the fields that moved count. Imported here because
    # `agent_notices` imports `agent_runs`, which imports `tasks`.
    from gateway.routes.projects import agent_notices

    await agent_notices.notify_task_changed(
        user, [(item.key, written.moved.get(item.key, [])) for item in changed]
    )
    await _watch_and_mention(user, written, changed)
    await _link_texts(user, changed)
    for item in changed:
        await emit("pm.task.updated", {"task_id": item.key})
    return answer


__all__ = [
    "BATCH_FIELDS",
    "ITEM_ARCHIVED",
    "ITEM_BUSY",
    "ITEM_EMPTY",
    "ITEM_FENCE",
    "ITEM_FIELD",
    "ITEM_INVALID",
    "ITEM_NOT_FOUND",
    "ITEM_STALE",
    "MAX_BATCH",
    "BatchIn",
    "BatchItemIn",
    "batch_edit",
]
