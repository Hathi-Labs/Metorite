"""Projects · templates — a project saved as a template, and a project made from one.

Spec: ``project-docs/specs/project_management_app.md`` §14.2 (rows TPL-1a and
TPL-1b) and §14.8 (the design). Migration: the file that creates
``pm_templates``. Metorite task 18, Linear parity P7.

    POST /projects/templates                       save a project as a template
    GET  /projects/templates                       the templates of the org
    POST /projects/templates/{template_id}/apply   a new project from a template

THE one writer of ``pm_templates`` and ``pm_template_applies``.

**The flag.** ``PROJECTS_TEMPLATES_ORGS`` (default empty). While it does not
hold the org, each route answers 404 and nothing is written.
:func:`templates_allowed` is its one reader.

**Who may do what.**

* Save: the right that edits the source project, which is
  ``core.load_visible_project`` (the check of ``PATCH /nodes/{id}``).
* List: each member of the org (``feature:projects``, the router's floor). A
  template is org-wide, as a task type is since migration 175.
* Apply: the right to make a project under the parent, which is
  ``tree.create_node_in``, the one creator of ``POST /nodes``.

**The private-source rule (§14.8, the safer of the two choices).** A template
is org-wide, so each member can list it and apply it. The save therefore
refuses a source project that a member with no group and no admin right
cannot see: the project, or a project above it, must hold the ``org`` grant,
and it must not be sealed or personal. :func:`_org_reader` builds that member,
and ``load_visible_project`` asks the one visibility seam. So a template never
holds a title or a description that a lister could not read at the save.

**An outside agent.** A connection with pins or a left-out list narrows the
member's sight (D-EA-12). An agent lists and applies only a template whose
source project it can still see (:func:`_reach_clause`), so a pin narrows the
templates too. A template whose source is gone is hidden from every agent.

**The payload is data, never code.** :func:`parse_payload` checks it on each
save and on each apply: ``schema_version`` 1, no extra key, and the caps of
:data:`CAPS`. It holds no id of the source, no person, no comment and no
activity. Text in it leaves the MCP edge as ``untrusted_text``.

**The apply** runs in three transactions (task 2454).

1. :func:`_reserve` runs each check that can refuse the apply, and reserves
   the task numbers. A refused apply spends no number.
2. :func:`_make_node` claims the idempotency key (``INSERT … ON CONFLICT DO
   NOTHING`` on the unique index), makes the empty project through
   ``tree.create_node_in``, links it to the claim, and commits at once. So the
   share locks that ``create_node_in`` takes on the parent and on each node
   above it end before the long fill.
3. :func:`_fill` holds the claim ``FOR UPDATE`` and fills the project. It gives
   the project the template's statuses (it inherits its parent's set when the
   two sets match, else the caller's right decides), adds each missing task
   type, field and tag to the space, makes the task tree through
   ``tasks.create_task_in``, and marks the claim settled as its last write.
   After the last task, it share-locks the chain above the project
   (``tree.hold_ancestor_chain``) and reads the root and the status owner
   again. When either changed during the fill, the apply answers 409.

A replay of the key during a fill waits for the fill, then returns its
project. A fill that fails removes the empty project and gives the key back,
so a refused apply leaves nothing. A fill that dies with its process leaves a
claim with no mark, and a replay of the key fills the same project. A date is
the start date plus the offset, in calendar days. The apply is quiet, as the
file import is: it emits ``pm.project.created`` once, and no event, link or
check job for each task.

Fence: ``tests/unit/test_pm_templates_r8.py`` (R8).
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import uuid
from datetime import date, timedelta
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from acb_common import get_logger, get_settings
from fastapi import Depends, HTTPException, Query, Response
from gateway.routes.projects.authority import may_edit_statuses
from gateway.routes.projects.core import (
    CLOSING_CATEGORIES,
    COMPLETED_CATEGORY,
    MILESTONE_LABEL,
    TRIAGE_CATEGORY,
    ProjectModel,
    Visibility,
    _tenant_session,
    actor,
    as_read,
    emit,
    from_jsonb,
    goals_allowed,
    insert_row,
    is_epic_type,
    is_team_space,
    load_visible_project,
    node_kind,
    record_activity,
    require_done_status,
    require_organization,
    reserve_task_numbers,
    resolve_visibility,
    root_project_id,
    router,
    row_to_dict,
    shadowed,
    status_order_sql,
    status_owner_id,
    takes_system_type,
    type_label,
    update_row,
    vocabulary_scope,
)
from gateway.routes.projects.custom_fields import (
    MAX_FIELDS,
    MAX_OPTIONS,
    load_definitions,
)
from gateway.routes.projects.due_day import day_of
from gateway.routes.projects.personal import member_today, stored_zone
from gateway.routes.projects.tags import (
    MAX_TAG,
    MAX_TAGS_PER_PROJECT,
    MAX_TAGS_PER_TASK,
    load_registry_rows,
    register,
)
from gateway.routes.projects.tasks import check_task_values, create_task_in
from gateway.routes.projects.tree import (
    TREE_RACE_DETAIL,
    _tree_race_as_409,
    attach_parent_hidden,
    check_new_child,
    check_node_values,
    create_node_in,
    hold_ancestor_chain,
)
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

_log = get_logger("gateway.projects.templates")

# ── The bounds ──────────────────────────────────────────────────────────────

#: The kinds of the CHECK ``pm_templates_kind``. TPL-1a saves ``project``.
TEMPLATE_KINDS: tuple[str, ...] = ("project", "task")
PROJECT_KIND = "project"
#: The one version of the payload that this module reads and writes.
SCHEMA_VERSION = 1
#: The bounds of the text columns. The CHECKs of the migration hold them too.
NAME_MAX = 120
DESCRIPTION_MAX = 2000
#: The longest name of the project that an apply makes (the edge's
#: ``MAX_PROJECT_NAME``).
PROJECT_NAME_MAX = 200
#: The caps of one payload. A save refuses a source that breaks one, and an
#: apply refuses a stored payload that breaks one.
MAX_STATUSES = 50
MAX_TYPES = 50
MAX_TASKS = 500
#: The levels of the task tree. A task with no parent is level 1.
MAX_TASK_DEPTH = 10
MAX_TITLE = 2000
MAX_TASK_DESCRIPTION = 20_000
MAX_VOCAB_NAME = 100
MAX_OFFSET_DAYS = 3650
MAX_ESTIMATE_MINS = 2_147_483_647
MAX_TASK_FIELDS = 50
#: The bytes of the payload as JSON text. The CHECK
#: ``pm_templates_payload_size`` holds the same number.
MAX_PAYLOAD_BYTES = 1_048_576
#: Every cap, by name, for the refusal text and the fence.
CAPS: dict[str, int] = {
    "statuses": MAX_STATUSES,
    "types": MAX_TYPES,
    "fields": MAX_FIELDS,
    "tags": MAX_TAGS_PER_PROJECT,
    "tasks": MAX_TASKS,
    "depth": MAX_TASK_DEPTH,
    "bytes": MAX_PAYLOAD_BYTES,
}
#: The most templates that one list returns, by name.
LIST_LIMIT = 200
#: The shape of an idempotency key: the shape of the MCP edge's key input.
KEY_PATTERN = r"^[A-Za-z0-9._:-]{1,128}$"
_DATE_PATTERN = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
#: The years that a date of a template may name. Python adds days only up to
#: 9999-12-31, and the due-date seam turns a day into an instant in a zone, so
#: a date outside these years is a 422 and never a 500 (repair P2-a).
MIN_YEAR = 1900
MAX_YEAR = 2999
#: The unique index of one name for each kind in each org.
NAME_INDEX = "uq_pm_templates_name"
#: The CHECK of the size of the payload.
SIZE_CHECK = "pm_templates_payload_size"

#: The error codes of the refusals. The chat tools and the MCP edge map each
#: one to a fixed text.
SOURCE_NOT_ORG_WIDE = "source_not_org_wide"
SOURCE_NOT_A_PROJECT = "source_not_a_project"
NAME_TAKEN = "template_name_taken"
TOO_LARGE = "template_too_large"
INVALID = "template_invalid"
KEY_USED = "key_used"
FIELD_CONFLICT = "field_conflict"
DATE_OUT_OF_RANGE = "date_out_of_range"
NOT_A_PROJECT_TEMPLATE = "not_a_project_template"


# ── The flag ────────────────────────────────────────────────────────────────


def templates_allowed(organization_id: str | None) -> bool:
    """True when ``PROJECTS_TEMPLATES_ORGS`` holds the org, or holds ``*``.
    Default OFF.

    The org comes from the session, never from request input (R5). It reads
    ``get_settings()`` on each call, so a flag reload applies a change with
    no restart.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "projects_templates_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


async def require_templates(user: UserContext = Depends(get_current_user)) -> None:
    """404 while ``PROJECTS_TEMPLATES_ORGS`` does not hold the caller's org."""
    if not templates_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail="Not Found")


_ENABLED = [Depends(require_templates)]


# ── Small helpers ───────────────────────────────────────────────────────────


def _refusal(status: int, error: str, message: str) -> HTTPException:
    """A refusal that says what happened and what to do next."""
    return HTTPException(status_code=status, detail={"error": error, "message": message})


def _uuid_or_404(value: Any, what: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=f"{what} not found") from exc


def _clean_text(value: Any, what: str, limit: int, *, required: bool) -> str | None:
    """A trimmed text of the body, or None. Refuses a NUL, which Postgres
    cannot store, and a text over *limit* characters."""
    if value is None:
        if required:
            raise _refusal(422, INVALID, f"Send a {what}.")
        return None
    cleaned = str(value).strip()
    if "\x00" in cleaned:
        raise _refusal(422, INVALID, f"The {what} holds a NUL character. Remove it.")
    if not cleaned:
        if required:
            raise _refusal(422, INVALID, f"The {what} holds no text. Send a {what}.")
        return None
    if len(cleaned) > limit:
        raise _refusal(422, INVALID, f"The {what} is longer than {limit} characters.")
    return cleaned


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def _day(value: str | None) -> date | None:
    """A ``YYYY-MM-DD`` of the body as a date, or None. The pattern of the
    model passes 2026-02-30, so the parse refuses it here with 422."""
    if not value:
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError as exc:
        raise _refusal(422, INVALID, f"{value} is not a real date. Send a date such as 2026-12-01.") from exc
    _in_range(day)
    return day


def _in_range(day: date) -> date:
    """*day*, or a 422 when its year is outside :data:`MIN_YEAR` to :data:`MAX_YEAR`."""
    if not MIN_YEAR <= day.year <= MAX_YEAR:
        raise _refusal(
            422, DATE_OUT_OF_RANGE,
            f"A template date must fall in the years {MIN_YEAR} to {MAX_YEAR}. Send another start date.",
        )
    return day


def _offset_day(start: date, days: int) -> str:
    """*start* plus *days* calendar days, as ``YYYY-MM-DD``, or a 422 when the
    sum leaves the range. ``timedelta`` raises OverflowError past 9999-12-31."""
    try:
        day = start + timedelta(days=days)
    except OverflowError:
        day = date.max
    return _in_range(day).isoformat()


# ── The payload (schema_version 1) ──────────────────────────────────────────


class _Strict(BaseModel):
    """No extra key, and no silent coercion of a type."""

    model_config = ConfigDict(extra="forbid", strict=True)


class StatusSpec(_Strict):
    name: str = Field(min_length=1, max_length=MAX_VOCAB_NAME)
    category: Literal["backlog", "todo", "in_progress", "done", "cancelled", "triage"]
    color: str | None = Field(default=None, max_length=32)
    position: int = Field(default=0, ge=0, le=1_000_000)


class TypeSpec(_Strict):
    name: str = Field(min_length=1, max_length=MAX_VOCAB_NAME)
    icon: str | None = Field(default=None, max_length=64)
    color: str | None = Field(default=None, max_length=32)
    is_epic: bool = False
    #: WS-39 WM-5. The type makes a Goal. The apply writes it only while
    #: ``PROJECTS_GOALS_ORGS`` holds the org, and never on an epic type.
    is_goal: bool = False


class FieldSpec(_Strict):
    field_key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,62}$")
    name: str = Field(min_length=1, max_length=MAX_VOCAB_NAME)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX)
    field_type: Literal["text", "number", "date", "select", "multi_select", "boolean", "url"]
    options: list[str] = Field(default_factory=list, max_length=MAX_OPTIONS)
    position: int = Field(default=0, ge=0, le=1_000_000)
    #: Kept as the source had it. An apply never sets it (§14.8): a field
    #: that an apply adds lands on the whole space.
    required: bool = False


class TagSpec(_Strict):
    name: str = Field(min_length=1, max_length=MAX_TAG)
    color: str | None = Field(default=None, max_length=32)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX)


class TaskSpec(_Strict):
    title: str = Field(min_length=1, max_length=MAX_TITLE)
    description: str | None = Field(default=None, max_length=MAX_TASK_DESCRIPTION)
    #: A status NAME of the template, or None for the first open lane.
    status: str | None = Field(default=None, max_length=MAX_VOCAB_NAME)
    #: A type NAME of the template, or None.
    type: str | None = Field(default=None, max_length=MAX_VOCAB_NAME)
    tags: list[str] = Field(default_factory=list, max_length=MAX_TAGS_PER_TASK)
    #: Values keyed by a ``field_key`` of the template. The apply checks each
    #: value against the definition of the space (``custom_fields.apply_values``).
    custom_fields: dict[str, Any] = Field(default_factory=dict, max_length=MAX_TASK_FIELDS)
    importance: int | None = Field(default=None, ge=0, le=3)
    leveraged: bool | None = None
    estimate_mins: int | None = Field(default=None, ge=0, le=MAX_ESTIMATE_MINS)
    #: Days from the project start. Calendar days (§14.8).
    start_offset_days: int | None = Field(default=None, ge=-MAX_OFFSET_DAYS, le=MAX_OFFSET_DAYS)
    due_offset_days: int | None = Field(default=None, ge=-MAX_OFFSET_DAYS, le=MAX_OFFSET_DAYS)
    children: list[TaskSpec] = Field(default_factory=list, max_length=MAX_TASKS)


class Counts(_Strict):
    statuses: int = Field(ge=0)
    types: int = Field(ge=0)
    fields: int = Field(ge=0)
    tags: int = Field(ge=0)
    tasks: int = Field(ge=0)


class PayloadV1(_Strict):
    schema_version: Literal[1]
    #: The work style (WM-0). No work style exists yet, so it is None.
    work_style: str | None = Field(default=None, max_length=40)
    statuses: list[StatusSpec] = Field(min_length=1, max_length=MAX_STATUSES)
    types: list[TypeSpec] = Field(default_factory=list, max_length=MAX_TYPES)
    fields: list[FieldSpec] = Field(default_factory=list, max_length=MAX_FIELDS)
    tags: list[TagSpec] = Field(default_factory=list, max_length=MAX_TAGS_PER_PROJECT)
    tasks: list[TaskSpec] = Field(default_factory=list, max_length=MAX_TASKS)
    #: Written by the save, so a list reads the numbers and not the tree.
    counts: Counts


def _raw_shape(raw: Any) -> tuple[int, int]:
    """``(tasks, depth)`` of a raw payload, walked with a stack, never with
    recursion. It runs BEFORE the model, so a payload nested a million levels
    deep is refused by its depth and never reaches a recursive parser."""
    tasks = raw.get("tasks") if isinstance(raw, dict) else None
    if not isinstance(tasks, list):
        return 0, 0
    count, deepest = 0, 0
    stack: list[tuple[Any, int]] = [(t, 1) for t in tasks]
    while stack:
        node, depth = stack.pop()
        count += 1
        deepest = max(deepest, depth)
        if count > MAX_TASKS or deepest > MAX_TASK_DEPTH:
            break
        children = node.get("children") if isinstance(node, dict) else None
        if isinstance(children, list):
            stack.extend((c, depth + 1) for c in children)
    return count, deepest


def _too_large(cap: str, found: int) -> HTTPException:
    return _refusal(
        422, TOO_LARGE,
        f"A template holds at most {CAPS[cap]} {cap} and this one has {found} or "
        f"more. Make it smaller first, then save it again.",
    )


def _walk(tasks: list[TaskSpec]) -> list[tuple[TaskSpec, int]]:
    """Each task with its level, parents before children, with a stack."""
    out: list[tuple[TaskSpec, int]] = []
    stack: list[tuple[TaskSpec, int]] = [(t, 1) for t in reversed(tasks)]
    while stack:
        task, depth = stack.pop()
        out.append((task, depth))
        stack.extend((c, depth + 1) for c in reversed(task.children))
    return out


def parse_payload(raw: Any) -> PayloadV1:
    """The payload as data that this module trusts, or a 422.

    The ONE check of a payload: the save calls it on the payload it built,
    and the apply calls it on the payload it read. It refuses a payload of
    another version, an extra key, a wrong type, a broken cap, a task that
    names a status or a type that the template does not hold, and a status
    set with no Done status.
    """
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (ValueError, RecursionError) as exc:
            raise _refusal(422, INVALID, "The template is not readable JSON.") from exc
    if not isinstance(raw, dict) or raw.get("schema_version") != SCHEMA_VERSION:
        raise _refusal(
            422, INVALID,
            f"The template is not of version {SCHEMA_VERSION}. Save it again from a project.",
        )
    # The shape first, with a stack: the size below writes the JSON again,
    # and a writer recurses.
    count, depth = _raw_shape(raw)
    if count > MAX_TASKS:
        raise _too_large("tasks", count)
    if depth > MAX_TASK_DEPTH:
        raise _too_large("depth", depth)
    # The separators of the jsonb text, so the count is the one the CHECK
    # `pm_templates_payload_size` reads (`octet_length(payload::text)`).
    try:
        size = len(json.dumps(raw, ensure_ascii=False).encode("utf-8"))
    except (RecursionError, ValueError, TypeError) as exc:
        raise _refusal(422, INVALID, "The template holds a value that is not plain JSON.") from exc
    if size > MAX_PAYLOAD_BYTES:
        raise _too_large("bytes", size)
    for name in ("statuses", "types", "fields", "tags"):
        found = raw.get(name)
        if isinstance(found, list) and len(found) > CAPS[name]:
            raise _too_large(name, len(found))
    try:
        payload = PayloadV1.model_validate(raw)
    except RecursionError as exc:
        raise _too_large("depth", MAX_TASK_DEPTH + 1) from exc
    except ValidationError as exc:
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(part) for part in first.get("loc", ())) or "the template"
        raise _refusal(
            422, INVALID,
            f"The template has a value of the wrong shape at {where}: {first.get('msg', 'not valid')}.",
        ) from exc
    _check_references(payload)
    return payload


def _check_references(payload: PayloadV1) -> None:
    """Names inside one payload agree: unique names, each task status and
    type in the template, and one Done status at least (D79)."""
    def unique(names: list[str], what: str) -> None:
        seen: set[str] = set()
        for n in names:
            key = n.strip().lower()
            if key in seen:
                raise _refusal(422, INVALID, f"The template names the {what} '{n}' twice.")
            seen.add(key)

    unique([s.name for s in payload.statuses], "status")
    unique([f.field_key for f in payload.fields], "field")
    unique([t.name for t in payload.tags], "tag")
    # A type is named in its case (`core.VOCABULARY_IDENTITY`), so "Bug" and
    # "bug" are two types, and only the same name twice is refused.
    exact = [t.name.strip() for t in payload.types]
    if len(set(exact)) != len(exact):
        raise _refusal(422, INVALID, "The template names one task type twice.")
    if not any(s.category == COMPLETED_CATEGORY for s in payload.statuses):
        raise _refusal(422, INVALID, "The template has no Done status. A status set keeps one.")
    statuses = {s.name.strip().lower() for s in payload.statuses}
    types = set(exact)
    walked = _walk(payload.tasks)
    for task, _depth in walked:
        if task.status is not None and task.status.strip().lower() not in statuses:
            raise _refusal(422, INVALID, f"A task names the status '{task.status}', which the template does not hold.")
        if task.type is not None and task.type.strip() not in types:
            raise _refusal(422, INVALID, f"A task names the task type '{task.type}', which the template does not hold.")
    expected = Counts(
        statuses=len(payload.statuses), types=len(payload.types),
        fields=len(payload.fields), tags=len(payload.tags), tasks=len(walked),
    )
    if payload.counts != expected:
        raise _refusal(422, INVALID, "The counts of the template do not match its rows.")


# ── Visibility ──────────────────────────────────────────────────────────────


def _org_reader(vis: Visibility) -> Visibility:
    """A member of the caller's org with no group, no grant of their own and
    no admin right. What this member sees, every member sees.

    The email is empty, so only an ``org`` grant seeds the closure, and a
    sealed or a personal node stays out (``core._VISIBLE_PROJECTS_SQL``). It
    carries no agent narrowing: it asks about the org, not about a caller.
    """
    return Visibility(
        unrestricted=False, email="", groups=(), organization_id=vis.organization_id,
    )


def _reach_clause(vis: Visibility) -> tuple[str, dict[str, Any]]:
    """The extra arm for an outside agent, or nothing for a member.

    A connection with pins or a left-out list sees less than its member
    (D-EA-12). A template carries the text of its source project, so an agent
    reaches a template only while it can see that project now. A NULL source
    matches nothing, so a template whose source is gone is hidden from every
    agent. Strict ``vis.agent``, as in ``core.task_visibility_clause``.
    """
    if vis.agent is None:
        return "", {}
    return f" AND {vis.project_clause('t.source_project_id')}", dict(vis.params)


# ── The wire ────────────────────────────────────────────────────────────────


def _template_wire(row: Any) -> dict[str, Any]:
    """One template as the routes show it: the numbers, never the tree."""
    counts = from_jsonb(row.counts) or {}
    return {
        "id": str(row.id),
        "kind": row.kind,
        "name": row.name,
        "description": row.description,
        "work_style": row.work_style,
        "counts": {k: int(counts.get(k) or 0) for k in ("statuses", "types", "fields", "tags", "tasks")},
        "created_by": row.created_by,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }


_TEMPLATE_COLUMNS = (
    "t.id, t.kind, t.name, t.description, t.work_style, t.created_by, "
    "t.created_at, t.updated_at, t.payload -> 'counts' AS counts"
)
#: The same columns, as the RETURNING of the save names them.
_RETURNED_COLUMNS = (
    "id, kind, name, description, work_style, created_by, "
    "created_at, updated_at, payload -> 'counts' AS counts"
)


# ── GET /templates ──────────────────────────────────────────────────────────


@router.get("/templates", dependencies=_ENABLED)
async def list_templates(
    user: UserContext = Depends(get_current_user),
    template_id: str | None = Query(None),
) -> dict:
    """The templates of the caller's org, by name, or one by its id.

    Each row holds the numbers of the template, never its tree. The org is
    in the WHERE as well as in RLS, two fences on purpose. ``template_id``
    reads one template, so a caller never looks for an id inside the first
    :data:`LIST_LIMIT` rows (repair P3-b). An id of another org, or one that
    the reach of an agent hides, gives no row.
    """
    one = ""
    extra: dict[str, Any] = {}
    if template_id is not None:
        try:
            extra["tid"] = str(uuid.UUID(str(template_id)))
        except ValueError as exc:
            raise _refusal(422, INVALID, "template_id is not an id. Send an id from the list.") from exc
        one = " AND t.id = CAST(:tid AS uuid)"
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        org = require_organization(vis)
        reach, params = _reach_clause(vis)
        rows = (await db.execute(
            text(
                f"SELECT {_TEMPLATE_COLUMNS} FROM pm_templates t"
                " WHERE t.organization_id = CAST(:org AS uuid)"
                f"{one}{reach}"
                " ORDER BY lower(t.name), t.kind, t.id"
                " LIMIT :limit"
            ),
            {**params, **extra, "org": org, "limit": LIST_LIMIT + 1},
        )).fetchall()
    more = len(rows) > LIST_LIMIT
    shown = [_template_wire(r) for r in rows[:LIST_LIMIT]]
    return {"rows": shown, "total": len(shown), "more": more}


# ── POST /templates ─────────────────────────────────────────────────────────


class TemplateSaveIn(BaseModel):
    """The body of a save. The wire forbids an extra key, the org above all."""

    model_config = ConfigDict(extra="forbid")

    project_id: str
    name: str
    description: str | None = None
    #: The day that the offsets count from, ``YYYY-MM-DD``. Absent: the
    #: earliest start or due day of the starter tasks.
    start_date: str | None = Field(default=None, pattern=_DATE_PATTERN)


_SOURCE_TASKS_SQL = (
    "SELECT t.id, t.parent_task_id, t.type_id, t.title, t.description,"
    "       t.importance, t.leveraged, t.estimate_mins, t.start_date, t.due_at,"
    "       t.tags, t.custom_fields, s.name AS status_name, s.category"
    "  FROM pm_tasks t"
    "  JOIN pm_task_statuses s ON s.id = t.status_id"
    " WHERE t.project_id = CAST(:pid AS uuid)"
    "   AND t.organization_id = CAST(:org AS uuid)"
    "   AND t.archived_at IS NULL"
    "   AND s.category <> :triage"
    " ORDER BY t.task_number NULLS LAST, t.created_at, t.id"
    " LIMIT :limit"
)


async def _source_vocabulary(db: Any, source_id: str) -> dict[str, list[Any]]:
    """The effective statuses, types, fields and tags of the source project,
    read through the seams that its boards read."""
    owner = await status_owner_id(db, source_id)
    statuses = (await db.execute(
        text(
            "SELECT name, color, position, category FROM pm_task_statuses"
            f" WHERE project_id = CAST(:owner AS uuid) ORDER BY {status_order_sql()}"
        ),
        {"owner": owner},
    )).fetchall()
    root = await root_project_id(db, source_id)
    types = (await db.execute(
        text(f"SELECT * FROM pm_task_types WHERE {vocabulary_scope()} ORDER BY name"),
        {"root": root},
    )).fetchall()
    return {
        "statuses": list(statuses),
        # Every effective row, so a task whose type is a shadowed org-wide
        # row still finds its name. The template lists each name once.
        "all_types": list(types),
        "types": shadowed(list(types), lambda r: r.name),
        "fields": await load_definitions(db, root),
        "tags": await load_registry_rows(db, root),
    }


def _due_day(due_at: Any, zone: str | None) -> date | None:
    return day_of(zone, due_at) if due_at is not None else None


async def build_payload(
    db: Any, source_id: str, org: str, saver: str, anchor: date | None,
) -> dict[str, Any]:
    """The payload of one project, as plain JSON data.

    No id of the source, no assignee, no comment and no activity. A starter
    task keeps its status only while the status is open: a done or a
    cancelled task starts open in the new project. A task parked in triage
    holds intake text from outside, so it stays out. The offsets count in
    calendar days from *anchor*, or from the earliest start or due day.
    """
    vocab = await _source_vocabulary(db, source_id)
    type_names = {str(r.id): r.name for r in vocab["all_types"]}
    field_keys = {str(f["field_key"]) for f in vocab["fields"]}
    rows = (await db.execute(
        text(_SOURCE_TASKS_SQL),
        {"pid": source_id, "org": org, "triage": TRIAGE_CATEGORY, "limit": MAX_TASKS + 1},
    )).fetchall()
    if len(rows) > MAX_TASKS:
        raise _too_large("tasks", len(rows))
    zone = await stored_zone(db, saver)
    if anchor is None:
        days = [d for r in rows for d in (r.start_date, _due_day(r.due_at, zone)) if d is not None]
        anchor = min(days) if days else None

    def offset(day: date | None) -> int | None:
        # Clamped to the bound of `TaskSpec`, so a source date far from the
        # anchor gives the farthest offset and never refuses the save.
        if day is None or anchor is None:
            return None
        return max(-MAX_OFFSET_DAYS, min(MAX_OFFSET_DAYS, (day - anchor).days))

    by_id: dict[str, dict[str, Any]] = {}
    for r in rows:
        values = from_jsonb(r.custom_fields) or {}
        by_id[str(r.id)] = {
            "title": r.title,
            "description": r.description,
            "status": None if r.category in CLOSING_CATEGORIES else r.status_name,
            "type": type_names.get(str(r.type_id)) if r.type_id else None,
            "tags": list(r.tags or []),
            "custom_fields": {k: v for k, v in (values or {}).items() if k in field_keys},
            "importance": r.importance,
            "leveraged": r.leveraged,
            "estimate_mins": r.estimate_mins,
            "start_offset_days": offset(r.start_date),
            "due_offset_days": offset(_due_day(r.due_at, zone)),
            "children": [],
        }
    roots: list[dict[str, Any]] = []
    for r in rows:
        node = by_id[str(r.id)]
        parent = by_id.get(str(r.parent_task_id)) if r.parent_task_id else None
        # A task whose parent stays out (archived, parked, or in another
        # project) becomes a root of the tree.
        (parent["children"] if parent is not None else roots).append(node)

    statuses = [
        {"name": s.name, "category": s.category, "color": s.color, "position": int(s.position or 0)}
        for s in vocab["statuses"]
    ]
    types = [
        {
            "name": t.name, "icon": t.icon, "color": t.color,
            "is_epic": bool(getattr(t, "is_epic", False)),
            "is_goal": bool(getattr(t, "is_goal", False)),
        }
        for t in vocab["types"]
    ]
    fields = [
        {
            "field_key": str(f["field_key"]), "name": f["name"], "description": f.get("description"),
            "field_type": f["field_type"], "options": list(f.get("options") or []),
            "position": int(f.get("position") or 0), "required": bool(f.get("required")),
        }
        for f in vocab["fields"]
    ]
    tags = [{"name": t.name, "color": t.color, "description": t.description} for t in vocab["tags"]]
    count = len(rows)
    return {
        "schema_version": SCHEMA_VERSION,
        "work_style": None,
        "statuses": statuses,
        "types": types,
        "fields": fields,
        "tags": tags,
        "tasks": roots,
        "counts": {
            "statuses": len(statuses), "types": len(types), "fields": len(fields),
            "tags": len(tags), "tasks": count,
        },
    }


@router.post("/templates", status_code=201, dependencies=_ENABLED)
async def save_template(
    payload: TemplateSaveIn, user: UserContext = Depends(get_current_user),
) -> dict:
    """Save one project as a template of the org.

    The right is the right that edits the project. The project must be one
    that the whole org can see (the private-source rule of the module text).
    A space or a folder holds no tasks, so it is no source.
    """
    name = _clean_text(payload.name, "name", NAME_MAX, required=True)
    description = _clean_text(payload.description, "description", DESCRIPTION_MAX, required=False)
    source_id = _uuid_or_404(payload.project_id, "Project")
    anchor = _day(payload.start_date)
    saver = actor(user).lower()

    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        source = await load_visible_project(db, vis, source_id)
        org = require_organization(vis)
        if node_kind(getattr(source, "kind", None)) == "folder" or is_team_space(source):
            raise _refusal(
                422, SOURCE_NOT_A_PROJECT,
                "A space or a folder holds no tasks. Save a template from a project.",
            )
        try:
            await load_visible_project(db, _org_reader(vis), source_id)
        except HTTPException:
            raise _refusal(
                403, SOURCE_NOT_ORG_WIDE,
                "Each member of the organization can read a template, so a template "
                "comes only from a project that the whole organization can see. Save "
                "it from such a project, or give this project the organization grant first.",
            ) from None
        built = await build_payload(db, source_id, org, saver, anchor)
        checked = parse_payload(built)
        taken = (await db.execute(
            text(
                "SELECT 1 FROM pm_templates WHERE organization_id = CAST(:org AS uuid)"
                " AND lower(name) = lower(:name) AND kind = :kind"
            ),
            {"org": org, "name": name, "kind": PROJECT_KIND},
        )).first()
        if taken is not None:
            raise _name_taken(name)
        try:
            async with db.begin_nested():
                row = (await db.execute(
                    text(
                        "INSERT INTO pm_templates (kind, name, description, work_style, payload,"
                        " source_project_id, created_by)"
                        " VALUES (:kind, :name, :description, :work_style, CAST(:payload AS jsonb),"
                        " CAST(:source AS uuid), :by)"
                        f" RETURNING {_RETURNED_COLUMNS}"
                    ),
                    {
                        "kind": PROJECT_KIND, "name": name, "description": description,
                        "work_style": checked.work_style,
                        "payload": json.dumps(built, ensure_ascii=False),
                        "source": source_id, "by": saver,
                    },
                )).fetchone()
        except IntegrityError as exc:
            if NAME_INDEX in str(exc):
                raise _name_taken(name) from None
            if SIZE_CHECK in str(exc):
                raise _too_large("bytes", MAX_PAYLOAD_BYTES + 1) from None
            raise
        return _template_wire(row)


def _name_taken(name: str) -> HTTPException:
    return _refusal(
        409, NAME_TAKEN,
        f"A template called '{name}' already exists in this organization. Pick another name.",
    )


# ── POST /templates/{template_id}/apply ─────────────────────────────────────


class TemplateApplyIn(BaseModel):
    """The body of an apply. The wire forbids an extra key, the org above all."""

    model_config = ConfigDict(extra="forbid")

    #: The client's key. The same key and the same body again return the
    #: first project and make nothing.
    idempotency_key: str = Field(pattern=KEY_PATTERN)
    #: The node to make the project under: a space, a folder or a project. A
    #: space holds no tasks, so a template never makes a space.
    parent_project_id: str
    #: The name of the new project. Absent: the template's name.
    name: str | None = None
    description: str | None = None
    #: The project start, ``YYYY-MM-DD``. Absent: the caller's today.
    start_date: str | None = Field(default=None, pattern=_DATE_PATTERN)


def request_hash(template_id: str, body: TemplateApplyIn) -> str:
    """The SHA-256 of one apply as the client sent it, the key left out."""
    shape = {
        "template_id": template_id,
        "parent_project_id": str(body.parent_project_id).strip().lower(),
        "name": body.name,
        "description": body.description,
        "start_date": body.start_date,
    }
    return hashlib.sha256(
        json.dumps(shape, sort_keys=True, separators=(",", ":")).encode("utf-8"),
    ).hexdigest()


_CLAIM_SQL = (
    "INSERT INTO pm_template_applies (applied_by, idempotency_key, request_hash)"
    " VALUES (:by, :key, :hash)"
    " ON CONFLICT (organization_id, applied_by, idempotency_key) DO NOTHING"
    " RETURNING id"
)
_CLAIMED_SQL = (
    "SELECT id, template_id, project_id, request_hash FROM pm_template_applies"
    " WHERE organization_id = CAST(:org AS uuid) AND applied_by = :by"
    "   AND idempotency_key = :key"
)
#: The claim as a replay reads it. A fill holds the claim FOR UPDATE, so this
#: read waits for a running fill, then sees its commit.
_CLAIMED_SHARE_SQL = _CLAIMED_SQL + " FOR SHARE"
#: The claim as the fill holds it, to the end of the fill. One fill runs for
#: a key at a time.
_CLAIMED_UPDATE_SQL = _CLAIMED_SQL + " FOR UPDATE"
#: The short transaction links the new, empty project to its claim.
_LINK_SQL = (
    "UPDATE pm_template_applies SET project_id = CAST(:pid AS uuid)"
    " WHERE id = CAST(:id AS uuid)"
)
#: The last write of the fill. A claim with its template is settled.
_SETTLE_SQL = (
    "UPDATE pm_template_applies SET template_id = CAST(:tid AS uuid)"
    " WHERE id = CAST(:id AS uuid)"
)
#: A failed fill gives the key back, so the same key works again.
_RELEASE_SQL = "DELETE FROM pm_template_applies WHERE id = CAST(:id AS uuid)"
#: The row lock of the project before :data:`_DISCARD_SQL`.
_LOCK_PROJECT_SQL = "SELECT 1 FROM pm_projects WHERE id = CAST(:pid AS uuid) FOR UPDATE"
#: A failed fill removes the project that the apply made, only while the
#: project holds no task and no node. The foreign keys take its activity row.
_DISCARD_SQL = (
    "DELETE FROM pm_projects WHERE id = CAST(:pid AS uuid)"
    " AND NOT EXISTS (SELECT 1 FROM pm_tasks WHERE project_id = CAST(:pid AS uuid))"
    " AND NOT EXISTS (SELECT 1 FROM pm_projects c"
    "                  WHERE c.parent_project_id = CAST(:pid AS uuid))"
)


def _settled(claim: Any) -> bool:
    """True when the fill of *claim* committed: the fill writes the template
    last. A claim with a project and no template is the leftover of a fill
    that died, and a replay of the key fills that project."""
    return claim.template_id is not None


def _judge(claim: Any, digest: str) -> None:
    """409 for a key sent with another body, and for a key whose project is
    gone. A committed claim names its project from the short transaction on,
    so a claim with no project lost it to a delete."""
    if claim.request_hash != digest:
        raise _refusal(
            409, KEY_USED,
            "This idempotency_key was sent with another request. Send a new key.",
        )
    if claim.project_id is None:
        raise _refusal(
            409, KEY_USED,
            "The project that this idempotency_key made is gone. Send a new key.",
        )


async def _replay(db: Any, vis: Visibility, claim: Any) -> dict:
    """The answer to a key whose apply is settled: its project."""
    project = await load_visible_project(db, vis, str(claim.project_id))
    shown = row_to_dict(project, ProjectModel)
    # Task 3852 — every node echo carries `parent_hidden`. Additive (R6).
    await attach_parent_hidden(db, vis, [shown])
    return {
        "project": shown,
        "template_id": str(claim.template_id) if claim.template_id else None,
        "replayed": True,
        "own_statuses": bool(getattr(project, "owns_statuses", False)),
        "created": None,
    }


async def _apply_statuses(
    db: Any, user: UserContext, project_id: str, payload: PayloadV1,
) -> tuple[dict[str, str | None], bool, int, str]:
    """``(lane id by lower name, owns, lanes made, status owner)`` of the new
    project. The status owner is the node whose lanes the tasks take. The fill
    reads it again at its end (task 2454).

    The project inherits its parent's set, as each new child does. When the
    template's set is the same set (the names and the stages), it keeps it.

    When the sets differ, the caller's right decides (repair P2-c). A set of
    its own is a write of a status set (``authority.may_edit_statuses``, the
    right of ``admin.set_status_set``). With the right, the project owns a copy of the
    template's set, with no task to move, and D79 holds. Without it, the
    project keeps the parent's set, and each template status maps to a lane of
    that set: the lane of the same name and stage, else the first lane of the
    same stage, else none, so the task takes the first open lane.
    """
    owner = await status_owner_id(db, project_id)
    lanes = (await db.execute(
        text(
            "SELECT id, name, category FROM pm_task_statuses"
            f" WHERE project_id = CAST(:o AS uuid) ORDER BY {status_order_sql()}"
        ),
        {"o": owner},
    )).fetchall()
    have = {(str(r.name).strip().lower(), str(r.category)) for r in lanes}
    want = {(s.name.strip().lower(), s.category) for s in payload.statuses}
    if have == want:
        return {str(r.name).strip().lower(): str(r.id) for r in lanes}, False, 0, str(owner)
    if not await may_edit_statuses(db, user, project_id):
        mapped: dict[str, str | None] = {}
        for spec in payload.statuses:
            name = spec.name.strip().lower()
            same = next((r for r in lanes if str(r.name).strip().lower() == name
                         and str(r.category) == spec.category), None)
            stage = same or next((r for r in lanes if str(r.category) == spec.category), None)
            mapped[name] = str(stage.id) if stage is not None else None
        return mapped, False, 0, str(owner)
    ids: dict[str, str | None] = {}
    for spec in payload.statuses:
        row = await insert_row(db, "pm_task_statuses", {
            "project_id": project_id, "name": spec.name.strip(),
            "color": spec.color or "gray", "position": spec.position,
            "category": spec.category, "is_default": False,
        })
        ids[spec.name.strip().lower()] = str(row.id)
    await db.execute(
        text("UPDATE pm_projects SET owns_statuses = true WHERE id = CAST(:id AS uuid)"),
        {"id": project_id},
    )
    await require_done_status(db, project_id)
    return ids, True, len(ids), project_id


#: The insert of one task type of a space. ``ON CONFLICT DO NOTHING`` on the
#: unique name of migration 175, so a second apply into the same space at the
#: same moment waits for the first and then reuses its row (repair P2-b). The
#: tenant is explicit, as ``admin.create_type`` passes it.
_TYPE_INSERT_SQL = (
    "INSERT INTO pm_task_types (project_id, organization_id, name, icon, color,"
    " is_default, is_epic, is_goal, is_system)"
    " VALUES (CAST(:root AS uuid), CAST(:org AS uuid), :name, :icon, :color,"
    " false, :is_epic, :is_goal, false)"
    " ON CONFLICT DO NOTHING RETURNING id"
)
#: The name of a Goal type of a template whose own name reads as the system type
#: (EM-6b, :func:`_apply_types`). Fixed, so a second apply finds the same type.
GOAL_TWIN_NAME = f"{MILESTONE_LABEL} (Goal)"
_TYPE_OF_SQL = (
    "SELECT id FROM pm_task_types WHERE project_id = CAST(:root AS uuid) AND name = :name"
)


async def _apply_types(
    db: Any, root: str, org: str, payload: PayloadV1,
) -> tuple[dict[str, str], int, set[str]]:
    """``(type id by name, types made, the names that took the system type)``.
    A name the space already holds, of its own or org-wide, is reused. A type
    is never the default and never a system type: those are each space's own.

    EM-6. While the plan flag is on, a person reads the system type "Epic" as
    "Milestone". So a type of that name takes the system type and makes no
    second one. An older type with that name is reused, as any other.
    EM-6b: a look-alike name takes it too (``core.takes_system_type``). A team
    type that reads the same comes first, as ``import_writer._type_id`` does.

    The one suffix: a Goal type with that name becomes "Milestone (Goal)". The
    system type would make each Goal a milestone, and a Goal is another level."""
    rows = (await db.execute(
        text(f"SELECT * FROM pm_task_types WHERE {vocabulary_scope()}"), {"root": root},
    )).fetchall()
    held = shadowed(list(rows), lambda r: r.name)
    by_name = {r.name: str(r.id) for r in held}
    system = next((str(r.id) for r in held if type_label(r, org) != r.name), None)
    made, as_system = 0, set()
    for spec in payload.types:
        name = spec.name.strip()
        if name in by_name:
            continue
        # WM-5. A Goal type only while the flag holds the org, and one level
        # for each type, as `admin._refuse_goal_and_epic` says.
        goal, stored = bool(spec.is_goal) and not spec.is_epic and goals_allowed(org), name
        if system is not None and takes_system_type(name, org):
            team = next((r for r in held if str(r.id) != system
                         and as_read(r.name) == as_read(name)), None)
            if team is not None:
                by_name[name] = str(team.id)
                if is_epic_type(team):
                    # A top-level type of the team. A subtask cannot take it.
                    as_system.add(name)
                continue
            if not goal:
                by_name[name] = system
                as_system.add(name)
                continue
            stored = GOAL_TWIN_NAME
            if stored in by_name:
                by_name[name] = by_name[stored]
                continue
        row = (await db.execute(text(_TYPE_INSERT_SQL), {
            "root": root, "org": org, "name": stored, "icon": spec.icon,
            "color": spec.color, "is_epic": spec.is_epic, "is_goal": goal,
        })).first()
        if row is None:
            # Another apply made it a moment ago. Its commit is visible now.
            row = (await db.execute(text(_TYPE_OF_SQL), {"root": root, "name": stored})).first()
            if row is None:
                raise _refusal(409, FIELD_CONFLICT, f"The task type '{name}' changed at the same moment. Try again.")
        else:
            made += 1
        by_name[name] = by_name[stored] = str(row.id)
    return {t.name.strip(): by_name[t.name.strip()] for t in payload.types}, made, as_system


#: The insert of one custom field of a space: the SQL of
#: ``custom_fields.create_field`` (``options`` is JSONB, and the tenant is
#: explicit for the trigger of migration 161), with ``ON CONFLICT DO NOTHING``
#: for an apply of the same moment (repair P2-b).
_FIELD_INSERT_SQL = (
    "INSERT INTO pm_custom_fields (project_id, organization_id, field_key, name,"
    " description, field_type, options, position, created_by)"
    " VALUES (CAST(:root AS uuid), CAST(:org AS uuid), :key, :name, :description,"
    " :type, CAST(:options AS jsonb), :position, :by)"
    " ON CONFLICT DO NOTHING RETURNING id"
)


def _field_clash(key: str, held: str, wanted: str) -> HTTPException:
    return _refusal(
        409, FIELD_CONFLICT,
        f"The space already has the field '{key}' of type {held}, and the template "
        f"has it as {wanted}. Make the project in another space, or change the field "
        "there first.",
    )


async def _apply_fields(db: Any, root: str, org: str, by: str, payload: PayloadV1) -> int:
    """Add each field the space lacks. A key the space holds with another
    type is a 409, because a value of the template would not fit it."""
    existing = {str(d["field_key"]): d for d in await load_definitions(db, root)}
    missing = [f for f in payload.fields if f.field_key not in existing]
    for spec in payload.fields:
        held = existing.get(spec.field_key)
        if held is not None and str(held["field_type"]) != spec.field_type:
            raise _field_clash(spec.field_key, str(held["field_type"]), spec.field_type)
    if len(existing) + len(missing) > MAX_FIELDS:
        raise _refusal(
            409, FIELD_CONFLICT,
            f"The space would hold more than {MAX_FIELDS} custom fields. Remove some fields first.",
        )
    made = 0
    for spec in missing:
        row = (await db.execute(text(_FIELD_INSERT_SQL), {
            "root": root, "org": org, "key": spec.field_key, "name": spec.name.strip(),
            "description": spec.description, "type": spec.field_type,
            "options": json.dumps(spec.options), "position": spec.position, "by": by,
        })).first()
        if row is not None:
            made += 1
            continue
        # Another apply made it a moment ago: read it again, and refuse a
        # field of another type, as above.
        now = {str(d["field_key"]): d for d in await load_definitions(db, root)}
        held = now.get(spec.field_key)
        if held is None:
            raise _refusal(409, FIELD_CONFLICT, f"The field '{spec.field_key}' changed at the same moment. Try again.")
        if str(held["field_type"]) != spec.field_type:
            raise _field_clash(spec.field_key, str(held["field_type"]), spec.field_type)
    return made


async def _apply_tags(db: Any, root: str, by: str, payload: PayloadV1) -> int:
    """Register each tag the space lacks, through ``tags.register`` and its
    cap. A tag the space holds keeps its own colour."""
    before = {r.name.lower() for r in await load_registry_rows(db, root)}
    fresh = [t for t in payload.tags if t.name.strip().lower() not in before]
    await register(db, root, [t.name.strip() for t in fresh], by=by)
    for spec in fresh:
        extra = {k: v for k, v in (("color", spec.color), ("description", spec.description)) if v}
        if not extra:
            continue
        row = (await db.execute(
            text("SELECT id FROM pm_tags WHERE project_id = CAST(:root AS uuid) AND lower(name) = :key"),
            {"root": root, "key": spec.name.strip().lower()},
        )).first()
        if row is not None:
            await update_row(db, "pm_tags", str(row.id), extra)
    return len(fresh)


async def _apply_tasks(
    db: Any, user: UserContext, vis: Visibility, project_id: str, start: date,
    payload: PayloadV1, lanes: dict[str, str | None], types: dict[str, str],
    numbers: list[int], as_system: set[str],
) -> tuple[int, int]:
    """Make the task tree through ``tasks.create_task_in``, parents first.
    ``(tasks made, subtasks that took no type)``. *as_system* holds the type
    names that took the system type (:func:`_apply_types`).

    Each task takes the next of *numbers*, which the caller reserved before
    this transaction, so this transaction never locks the counter row of the
    space (repair P1-b).
    """
    made = left_out = 0
    stack: list[tuple[TaskSpec, str | None]] = [(t, None) for t in reversed(payload.tasks)]
    while stack:
        spec, parent = stack.pop()
        values: dict[str, Any] = {"project_id": project_id, "title": spec.title}
        if spec.description is not None:
            values["description"] = spec.description
        if parent is not None:
            values["parent_task_id"] = parent
        lane = lanes.get(spec.status.strip().lower()) if spec.status is not None else None
        if lane is not None:
            values["status_id"] = lane
        if spec.type is not None:
            if parent is not None and spec.type.strip() in as_system:
                # The system type is the top level only (§3.4). The task keeps
                # its place and takes no type, as an import does.
                left_out += 1
            else:
                values["type_id"] = types[spec.type.strip()]
        if spec.tags:
            values["tags"] = list(spec.tags)
        if spec.custom_fields:
            values["custom_fields"] = dict(spec.custom_fields)
        for key in ("importance", "leveraged", "estimate_mins"):
            if getattr(spec, key) is not None:
                values[key] = getattr(spec, key)
        if spec.start_offset_days is not None:
            values["start_date"] = _offset_day(start, spec.start_offset_days)
        if spec.due_offset_days is not None:
            # A date with no time: the one seam stores noon of that day in
            # the caller's zone (`personal.stored_due`, RX-5).
            values["due_at"] = _offset_day(start, spec.due_offset_days)
        first = check_task_values(user, values, narrow=False)
        task = await create_task_in(db, user, values, first, vis=vis, align=False,
                                    task_number=numbers[made])
        made += 1
        stack.extend((c, str(task.row.id)) for c in reversed(spec.children))
    return made, left_out


_TEMPLATE_OF_SQL = (
    "SELECT t.* FROM pm_templates t WHERE t.id = CAST(:id AS uuid)"
    " AND t.organization_id = CAST(:org AS uuid)"
)


def _check_dates(payload: PayloadV1, start: date) -> None:
    """422 when a date of a starter task falls outside the years. A pure walk,
    so the apply refuses it before it writes anything (task 2454)."""
    for task, _depth in _walk(payload.tasks):
        for days in (task.start_offset_days, task.due_offset_days):
            if days is not None:
                _offset_day(start, days)


@dataclasses.dataclass(frozen=True)
class _Prepared:
    """What :func:`_reserve` hands to the two transactions after it."""

    row: Any
    spec: PayloadV1
    #: The space whose counter gave *numbers*.
    root: str
    numbers: list[int]
    start: date
    #: The project of an earlier apply of the key that did not settle. The
    #: fill fills it, and the apply makes no project.
    leftover: str | None


async def _reserve(
    user: UserContext, tid: str, parent: str, by: str, key: str, digest: str,
    start_day: date | None,
) -> _Prepared | dict:
    """The first, short transaction of an apply (repair P1-b).

    It answers a replay of a settled key at once. Else it reads the template
    and the parent, and it runs each check that can refuse the apply: the
    archived parent, the tree grammar and the dates (task 2454). Then it
    reserves one task number for each starter task with
    ``core.reserve_task_numbers``, the one allocator, as the file import does.
    So a refused apply spends no number. It commits at once, so the lock of
    the counter row lasts one statement, and a task create in the same space
    never waits for the long apply. A failed fill leaves a gap in the numbers.

    The claim is read ``FOR SHARE``, so a replay during a fill waits for the
    fill, then answers its project.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        org = require_organization(vis)
        earlier = (await db.execute(
            text(_CLAIMED_SHARE_SQL), {"org": org, "by": by, "key": key},
        )).first()
        if earlier is not None:
            _judge(earlier, digest)
            if _settled(earlier):
                return await _replay(db, vis, earlier)
        reach, params = _reach_clause(vis)
        row = (await db.execute(text(_TEMPLATE_OF_SQL + reach), {**params, "id": tid, "org": org})).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Template not found")
        if row.kind != PROJECT_KIND:
            raise _refusal(422, NOT_A_PROJECT_TEMPLATE, "This template makes no project.")
        spec = parse_payload(row.payload)
        parent_row = await load_visible_project(db, vis, parent)
        if earlier is None:
            await check_new_child(db, parent_row, "project")
            root = await root_project_id(db, parent)
        else:
            root = await root_project_id(db, str(earlier.project_id))
        start = start_day or _in_range(await member_today(db, by))
        _check_dates(spec, start)
        count = spec.counts.tasks
        first = await reserve_task_numbers(db, root, count) if count else 0
    return _Prepared(
        row=row, spec=spec, root=root, numbers=list(range(first, first + count)),
        start=start, leftover=str(earlier.project_id) if earlier is not None else None,
    )


async def _make_node(
    user: UserContext, prepared: _Prepared, parent: str, name: str | None,
    description: str | None, by: str, key: str, digest: str,
) -> None:
    """The second, short transaction: claim the key and make the empty project.

    ``tree.create_node_in`` share-locks the parent and each node above it
    (``tree._lock_ancestor_chain``), and a lock lasts to the commit. So this
    transaction makes the project and commits at once, and the long fill holds
    no share lock on the parent. A rename of the parent never waits for an
    apply (task 2454: it waited 11.0 s for an apply of 500 tasks). This is the ONE
    caller of ``create_node_in`` here. A fence holds it out of the fill.

    When another apply of the same key claimed it a moment ago, this makes
    nothing, and :func:`_fill` waits for that apply.
    """
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        claim = (await db.execute(
            text(_CLAIM_SQL), {"by": by, "key": key, "hash": digest},
        )).first()
        if claim is None:
            return
        values: dict[str, Any] = {
            "name": name or prepared.row.name,
            "parent_project_id": parent,
        }
        if description is not None:
            values["description"] = description
        kind = check_node_values(user, values)
        node = await create_node_in(db, user, vis, values, kind)
        project_id = str(node.id)
        if await root_project_id(db, project_id) != prepared.root:
            # The parent moved to another space after the reserve. Its numbers
            # belong to the other counter. The rollback takes the claim back
            # too, so the client sends the same key again.
            raise HTTPException(status_code=409, detail=TREE_RACE_DETAIL)
        await db.execute(text(_LINK_SQL), {"pid": project_id, "id": str(claim.id)})


async def _discard(db: Any, project_id: str, claim_id: str) -> None:
    """Give the key back, and remove the empty project of a failed fill.

    In a savepoint of its own, so a failure here does not abort the commit.
    Then the claim stays with no mark, and a replay of the key fills the
    project. The project goes only while it holds no task and no node, so the
    work of another member who used it during the fill stays. The row lock
    comes first, in a statement of its own: it waits for a task insert of
    another member that is not committed yet, and the delete then reads with
    a new snapshot, which sees that task.
    """
    try:
        async with db.begin_nested():
            await db.execute(text(_RELEASE_SQL), {"id": claim_id})
            await db.execute(text(_LOCK_PROJECT_SQL), {"pid": project_id})
            await db.execute(text(_DISCARD_SQL), {"pid": project_id})
    except Exception as exc:
        _log.warning("templates.discard_failed", project_id=project_id, error=str(exc))


async def _fill_project(
    db: Any, user: UserContext, vis: Visibility, org: str, by: str, tid: str,
    prepared: _Prepared, project_id: str, claim_id: str,
) -> dict:
    """The writes of the fill, in order. :func:`_fill` holds the claim."""
    spec, root = prepared.spec, prepared.root
    # A move or an archive of the new project waits for the fill. So does an
    # archive of a node above it, because the archive stamps the subtree.
    await load_visible_project(db, vis, project_id, lock_share=True)
    lanes, owns, lanes_made, owner = await _apply_statuses(db, user, project_id, spec)
    types, types_made, as_system = await _apply_types(db, root, org, spec)
    fields_made = await _apply_fields(db, root, org, by, spec)
    tags_made = await _apply_tags(db, root, by, spec)
    tasks_made, left_out = await _apply_tasks(
        db, user, vis, project_id, prepared.start, spec, lanes, types, prepared.numbers,
        as_system)
    # No lock held the chain during the fill. Lock it now, after the last
    # task insert, then read the root and the status owner again. A write of
    # the chain that committed during the fill shows here, and a later one
    # waits for the commit and then sees the new tasks.
    await hold_ancestor_chain(db, project_id)
    # A move to another space: the numbers and the vocabulary belong to the
    # old space.
    if await root_project_id(db, project_id) != root:
        raise HTTPException(status_code=409, detail=TREE_RACE_DETAIL)
    # A status-set switch above the project, or a move under a node with
    # another set. Its remap did not see the new tasks, so their lanes belong
    # to the old set.
    if await status_owner_id(db, project_id) != owner:
        raise HTTPException(status_code=409, detail=TREE_RACE_DETAIL)
    await db.execute(text(_SETTLE_SQL), {"tid": tid, "id": claim_id})
    await record_activity(
        db, activity_type="system", created_by=actor(user), project_id=project_id,
        body=f"Made from the template '{prepared.row.name}'",
        meta={"template_id": tid},
    )
    project = await load_visible_project(db, vis, project_id)
    shown = row_to_dict(project, ProjectModel)
    # Task 3852 — every node echo carries `parent_hidden`. Additive (R6).
    await attach_parent_hidden(db, vis, [shown])
    return {
        "project": shown,
        "template_id": tid,
        "replayed": False,
        "own_statuses": owns,
        "created": {
            "statuses": lanes_made, "types": types_made, "fields": fields_made,
            "tags": tags_made, "tasks": tasks_made,
        },
        # EM-6: the subtasks that lost the type "Milestone" in the fill.
        "types_left_out": left_out,
    }


async def _fill(
    user: UserContext, prepared: _Prepared, tid: str, by: str, key: str, digest: str,
) -> dict:
    """The third, long transaction: fill the project of the claim.

    It holds the claim ``FOR UPDATE`` to its end, so one fill runs for a key,
    and a replay waits for it. It reads the claim again under the lock. A
    settled claim answers its project. A claim that a failed fill gave back
    answers 409, and the client sends the same key again.

    The fill runs in a savepoint. When a write fails, the transaction removes
    the empty project and gives the key back (:func:`_discard`), commits, and
    raises the error again. So a refused apply leaves nothing, and the same
    key works again. A fill that dies with its process leaves the claim with
    no mark, and a replay of the key fills the same project.

    A cancel of the request is a ``BaseException``. The fill gives the key
    back for it too, then raises it again.
    """
    failed: BaseException | None = None
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        org = require_organization(vis)
        claim = (await db.execute(
            text(_CLAIMED_UPDATE_SQL), {"org": org, "by": by, "key": key},
        )).first()
        if claim is None:
            raise HTTPException(status_code=409, detail=TREE_RACE_DETAIL)
        _judge(claim, digest)
        if _settled(claim):
            return await _replay(db, vis, claim)
        project_id = str(claim.project_id)
        try:
            async with db.begin_nested():
                result = await _fill_project(
                    db, user, vis, org, by, tid, prepared, project_id, str(claim.id))
        except BaseException as exc:
            # Also a cancel, so a stopped request leaves no empty project.
            failed = exc
            await _discard(db, project_id, str(claim.id))
    if failed is not None:
        raise failed
    return result


@router.post("/templates/{template_id}/apply", status_code=201, dependencies=_ENABLED)
@_tree_race_as_409
async def apply_template(
    template_id: str, payload: TemplateApplyIn, response: Response,
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Make a new project from a template.

    Three transactions (task 2454). :func:`_reserve` answers a replay, or runs
    the checks and reserves the task numbers. :func:`_make_node` claims the
    key and makes the empty project, and commits at once. :func:`_fill` makes
    its statuses, the space's missing vocabulary and the task tree. 201 with
    the new project. The same ``idempotency_key`` with the same body again
    answers 200 with the first project, ``replayed: true``, and makes nothing.
    The same key with another body answers 409.
    """
    tid = _uuid_or_404(template_id, "Template")
    parent = _uuid_or_404(payload.parent_project_id, "Project")
    name = _clean_text(payload.name, "name", PROJECT_NAME_MAX, required=False)
    description = _clean_text(payload.description, "description", DESCRIPTION_MAX, required=False)
    start_day = _day(payload.start_date)
    by = actor(user).lower()
    digest = request_hash(tid, payload)
    key = payload.idempotency_key

    prepared = await _reserve(user, tid, parent, by, key, digest, start_day)
    if isinstance(prepared, dict):
        response.status_code = 200
        return prepared
    if prepared.leftover is None:
        await _make_node(user, prepared, parent, name, description, by, key, digest)
    result = await _fill(user, prepared, tid, by, key, digest)
    if result["replayed"]:
        response.status_code = 200
        return result

    project = result["project"]
    await emit("pm.project.created", {"project_id": str(project["id"]), "name": project["name"]})
    return result


__all__ = [
    "CAPS",
    "INVALID",
    "KEY_USED",
    "MAX_PAYLOAD_BYTES",
    "MAX_TASKS",
    "MAX_TASK_DEPTH",
    "NAME_TAKEN",
    "SOURCE_NOT_ORG_WIDE",
    "TOO_LARGE",
    "apply_template",
    "build_payload",
    "list_templates",
    "parse_payload",
    "require_templates",
    "save_template",
    "templates_allowed",
]
