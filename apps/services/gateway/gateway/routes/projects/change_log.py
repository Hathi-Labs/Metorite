"""Projects · the lookup of deleted work (WS-39 LOG-6, task 7218).

Spec: ``project-docs/specs/project_management_app.md`` §3.8a.9 and §3.8a.7.

* ``GET /deleted``              the deleted projects and tasks, newest first.
* ``GET /deleted/{kind}/{id}``  one of them as it was at its delete, and its
  changes, newest first.

THE one reader of ``pm_change_log`` in the app. The triggers of the database
write it, and nothing here writes. The flag ``PROJECTS_DELETED_LOOKUP_ORGS``
(default empty) keeps both routes at 404.

**Who may read.** A member with ``admin:access:manage`` AND ``data:org:read``.
Any other member gets 403 in words. An agent and a dispatched run get 404: the
routes are not in ``MCP_ROUTES`` and not in ``run_gate.RUN_ALLOWED_ROUTES``, and
:func:`require_lookup` refuses them too.

**Private work.** The restrictive policy of the table hides each private row from
the role of the app, and each read here says ``NOT is_private`` too. So a private
item, an item of another organization and an unknown id give one 404.

**What leaves the route.** An ALLOWLIST, as in ``project_history.py``. Of a row,
only the fields of :data:`TASK_FIELDS` and :data:`PROJECT_FIELDS` go out, with a
name in the place of an id. ``stamp``, ``db_role``, ``tx_id`` and ``seq`` do not.
``seq`` counts the private rows too, so the cursor holds a time and a count and
never a ``seq``.

Fence: ``tests/unit/test_deleted_work_r8.py`` (R8).
"""

from __future__ import annotations

import base64
import binascii
import json
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from acb_common import get_settings
from acb_common.priority import important_from_importance
from fastapi import Depends, HTTPException, Query
from gateway.routes.projects.core import _tenant_session, from_jsonb, router
from gateway.routes.projects.filters import BOUND_ORG_SQL, like_escape
from gateway.routes.projects.project_history import FIELDS as PROJECT_FIELDS
from gateway.routes.projects.project_history import (
    MAX_VALUE_CHARS,
    _joined,
    _label,
    _names,
    _person,
    _value,
)
from sqlalchemy import text

#: The page of both routes, and its cap.
DEFAULT_PAGE = 50
MAX_PAGE = 100

LOOKUP_OFF = "The lookup of deleted work is off for this organization."
ADMIN_ONLY = "Only an admin can look up deleted work."
NOT_FOUND = "No deleted project or task with this id."
BAD_CURSOR = "The cursor 'before' is not a page of this list."
BAD_TIME = "This is not a time that the log can hold."

#: The two permissions. An admin holds both.
RIGHTS = ("admin:access:manage", "data:org:read")

#: An id with no name in the log. The log can be younger than the task.
UNKNOWN = "not known"

#: Each field of a task that may leave: its label, and what a change of it did.
TASK_FIELDS: dict[str, tuple[str, str]] = {
    "title": ("Title", "renamed the task"),
    "description": ("Description", "changed the description"),
    "project_id": ("Project", "moved the task"),
    "status_id": ("Status", "changed the status"),
    "type_id": ("Type", "changed the type"),
    "importance": ("Important", "changed whether the task is important"),
    "leveraged": ("High leverage", "changed the leverage"),
    "estimate_mins": ("Estimate", "changed the estimate"),
    "start_date": ("Start date", "changed the start date"),
    "due_at": ("Due date", "changed the due date"),
    "completed_at": ("Completed", "changed the completion"),
    "tags": ("Tags", "changed the tags"),
    "check_text": ("Check", "changed the check"),
    "created_by": ("Created by", "changed the creator"),
    "created_at": ("Created", "changed the creation time"),
}

#: The columns that say only that something changed. Their values are ids.
SILENT = {
    "archived_at": "archived or restored the {noun}",
    "parent_project_id": "moved the {noun}",
    "parent_task_id": "changed the parent task",
    "goal_task_id": "changed the Goal",
    "merged_into_task_id": "merged the task into another task",
    "recurrence_id": "changed the repeat",
    "custom_fields": "changed a custom field",
}

#: The other kinds of rows in the story of an item, and their words.
PARTS: dict[str, str] = {
    "status": "the status", "type": "the task type", "field": "the custom field",
    "tag": "the tag", "repeat": "a repeat rule", "link": "a link to another task",
    "contract": "the contract of the epic", "authority": "a pinned Knowledge page",
    "policy": "a policy for agents", "guidance": "a rule for agents",
}
_NAMED_PARTS = {"status", "type", "field", "tag"}
_DID = {"create": "added", "delete": "removed", "became_shared": "added",
        "became_private": "removed"}

#: Kinds whose row never changes in place: each save, also a clear, is a new row
#: (§3.8a.5 item 16). So a `create` row does not mean that the thing is new.
_SAVED_PARTS = {"policy", "guidance"}

_SHOWN = f"organization_id = {BOUND_ORG_SQL} AND NOT is_private"

#: One deleted item. ``tasks`` counts the tasks that went with a project.
#: ``with_project`` is the name of the project that went with a task. ``before``
#: is the whole row, so only the read of one item asks for it.
_LIST_SQL = (
    "SELECT d.entity, d.entity_id, d.at, d.actor, d.on_behalf_of, d.channel, d.labels,"
    "{before} CASE WHEN d.entity = 'project' THEN (SELECT count(*) FROM pm_change_log t"
    "   WHERE t.organization_id = d.organization_id AND NOT t.is_private"
    "     AND t.project_id = d.entity_id AND t.entity = 'task' AND t.action = 'delete'"
    "     AND t.tx_id = d.tx_id) END AS tasks,"
    " CASE WHEN d.entity = 'task' THEN (SELECT p.labels ->> 'title' FROM pm_change_log p"
    "   WHERE p.organization_id = d.organization_id AND NOT p.is_private"
    "     AND p.project_id = d.project_id AND p.entity = 'project' AND p.action = 'delete'"
    "     AND p.tx_id = d.tx_id ORDER BY p.seq DESC LIMIT 1) END AS with_project"
    f" FROM (SELECT * FROM pm_change_log WHERE {_SHOWN} AND action = 'delete'"
    "   AND entity = ANY(:kinds){where} ORDER BY at DESC, seq DESC"
    "   LIMIT :lim OFFSET :skip) d ORDER BY d.at DESC, d.seq DESC"
)

#: One item, with the column that has an index. ``entity_id`` has none.
_ONE = {
    "task": " AND task_id = CAST(:id AS uuid) AND entity_id = CAST(:id AS uuid)",
    "project": " AND project_id = CAST(:id AS uuid) AND entity_id = CAST(:id AS uuid)",
}

#: The rows of one item. A row of a part of a project holds the id of the project.
_STORY = {
    "task": "(task_id = CAST(:id AS uuid) OR (entity = 'link' AND entity_key = CAST(:id AS text)))",
    "project": "(project_id = CAST(:id AS uuid) AND task_id IS NULL AND entity <> 'task')",
}
_CHANGES_SQL = (
    "SELECT entity, entity_key, action, at, actor, on_behalf_of, channel, before, after,"
    f" labels FROM pm_change_log WHERE {_SHOWN} AND {{story}}{{where}}"
    " ORDER BY at DESC, seq DESC LIMIT :lim OFFSET :skip"
)
#: The name that each status, type and project had when a task got it.
_TASK_NAMES_SQL = (
    "SELECT v.field, v.id, v.name FROM ("
    "  SELECT seq, labels, coalesce(after, CASE WHEN action IN ('delete', 'became_private')"
    "         THEN before END) AS side FROM pm_change_log"
    f"  WHERE {_SHOWN} AND task_id = CAST(:id AS uuid) AND entity = 'task') r"
    " CROSS JOIN LATERAL (VALUES ('status_id', side ->> 'status_id', labels ->> 'status'),"
    "   ('type_id', side ->> 'type_id', labels ->> 'type'),"
    "   ('project_id', side ->> 'project_id', labels ->> 'project')) v(field, id, name)"
    " WHERE v.id IS NOT NULL AND v.name IS NOT NULL ORDER BY r.seq"
)

Kind = Literal["project", "task"]


def lookup_allowed(organization_id: str | None) -> bool:
    """True when ``PROJECTS_DELETED_LOOKUP_ORGS`` holds the org, or holds ``*``.

    Default OFF. The org comes from the session (R5). It reads ``get_settings()``
    on each call, so a flag reload needs no restart. THE one reader of the flag.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "projects_deleted_lookup_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


async def require_lookup(user: UserContext = Depends(get_current_user)) -> None:
    """404 with the flag off, 404 for an agent, then 403 for a member who is no admin."""
    if (not lookup_allowed(getattr(user, "organization_id", None))
            or getattr(user, "agent", None) is not None
            or getattr(user, "run_agent", None)):
        raise HTTPException(status_code=404, detail=LOOKUP_OFF)
    if not all(user.has_permission(right) for right in RIGHTS):
        raise HTTPException(status_code=403, detail=ADMIN_ONLY)


# ── The page and the filters ────────────────────────────────────────────────

def _cursor_of(rows: list[Any], old: tuple[datetime, int] | None) -> str:
    """The time of the last row, and how many rows of that time went out. A row of
    the log never changes, so the count stays right."""
    last = rows[-1].at
    sent = sum(1 for r in rows if r.at == last)
    if old is not None and old[0] == last:
        sent += old[1]
    raw = json.dumps([last.isoformat(), sent])
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _read_cursor(value: str) -> tuple[datetime, int]:
    try:
        at, sent = json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))
        when = datetime.fromisoformat(at)
        if when.tzinfo is None or type(sent) is not int or not 0 < sent < 2**31:
            raise ValueError
        return when.astimezone(UTC), sent
    except (binascii.Error, ValueError, TypeError, OverflowError):
        raise HTTPException(status_code=422, detail=BAD_CURSOR) from None


def _moment(value: datetime) -> datetime:
    """In UTC. A time with no zone is UTC. An offset at the edge of the calendar
    names no moment, and the database refuses it."""
    try:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    except OverflowError:
        raise HTTPException(status_code=422, detail=BAD_TIME) from None


def _page(before: str | None, limit: int) -> tuple[tuple[datetime, int] | None, str,
                                                   dict[str, Any]]:
    cursor = _read_cursor(before) if before is not None else None
    params: dict[str, Any] = {"lim": limit + 1, "skip": cursor[1] if cursor else 0}
    if cursor is None:
        return None, "", params
    return cursor, " AND at <= :cur_at", {**params, "cur_at": cursor[0]}


# ── The words ───────────────────────────────────────────────────────────────

def _side(value: Any) -> dict[str, Any]:
    found = from_jsonb(value)
    return found if isinstance(found, dict) else {}


def _said(kind: str, field: str, value: Any, names: dict[str, str],
          known: dict[tuple[str, str], str]) -> str | None:
    """One value as a person reads it. Null means empty. An id gives its name."""
    if value in (None, "", [], {}):
        return None
    if kind == "project":
        return _value(field, value, lambda who: _label(who, names))
    if field in ("status_id", "type_id", "project_id"):
        said = known.get((field, str(value)), UNKNOWN)
    elif field == "created_by":
        said = _label(str(value), names)
    elif field == "importance" and isinstance(value, int):
        # A person sees "important" and never the stored number (H-196).
        said = "Yes" if important_from_importance(value) else "No"
    elif isinstance(value, bool):
        said = "Yes" if value else "No"
    elif field == "estimate_mins":
        said = f"{value} minutes"
    elif isinstance(value, list):
        said = ", ".join(str(v) for v in value)
    else:
        said = str(value)
    return said if len(said) <= MAX_VALUE_CHARS else said[: MAX_VALUE_CHARS - 1] + "…"


def _fields(kind: str) -> dict[str, tuple[str, str]]:
    return TASK_FIELDS if kind == "task" else PROJECT_FIELDS


def _sentence(row: Any, kind: str, names: dict[str, str]) -> str:
    """One row in plain words, without the person who did it."""
    labels = _side(row.labels)
    if row.entity == "assignee":
        who = _label(str(row.entity_key or ""), names)
        said = (f"took {who} off the task" if row.action in ("delete", "became_private")
                else f"gave the task to {who}")
    elif row.entity == "grant":
        who = _label(str(row.entity_key or ""), names)
        said = (f"stopped sharing the project with {who}"
                if row.action in ("delete", "became_private")
                else f"changed what {who} may do" if row.action == "change"
                else f"shared the project with {who}")
    elif row.entity in PARTS:
        title = f" {labels.get('title')}" if row.entity in _NAMED_PARTS else ""
        said = f"{_did(row)} {PARTS[row.entity]}{title}"
    elif row.action == "change":
        fields = {*_side(row.before), *_side(row.after)}
        words = [w for f, (_, w) in _fields(kind).items() if f in fields]
        words += [w for f, w in SILENT.items() if f in fields]
        said = (_joined(words) or "changed the {noun}").format(noun=kind)
    else:
        said = {
            "create": f"created the {kind}", "delete": f"deleted the {kind}",
            "became_shared": f"moved the {kind} from private work to the team",
            "became_private": f"moved the {kind} from the team to private work",
        }.get(row.action, f"changed the {kind}")
    return said[0].upper() + said[1:]


def _did(row: Any) -> str:
    """What happened to a part of a project. An end of a policy, of a rule or of a
    pin is a saved row, and not a delete."""
    new = _side(row.after)
    if row.entity in _SAVED_PARTS and row.action == "create":
        # An empty `value` is a cleared policy or the value "none". The log does
        # not tell which, so the word is "saved".
        return "retired" if new.get("state") == "retired" else "saved"
    if row.entity == "authority" and new.get("state") == "removed":
        return "removed"
    return _DID.get(row.action, "changed")


def _changes(row: Any, kind: str, names: dict[str, str],
             known: dict[tuple[str, str], str]) -> list[dict[str, Any]]:
    """The old and the new value of each field that may leave. Only a change has them."""
    if row.entity != kind or row.action != "change":
        return []
    old, new = _side(row.before), _side(row.after)
    said = [(f, label, _said(kind, f, old.get(f), names, known), _said(kind, f, new.get(f), names, known))
            for f, (label, _) in _fields(kind).items() if f in old or f in new]
    # A stored 3 and a stored 2 both read "Yes", so that is no change to a person.
    return [{"label": label, "old": a, "new": b}
            for f, label, a, b in said if f != "importance" or a != b]


def _people(row: Any, kind: str) -> list[str]:
    """Each address or group that the words of a row name."""
    found = [row.actor, row.on_behalf_of]
    if getattr(row, "entity", None) in ("assignee", "grant"):
        found.append(getattr(row, "entity_key", None))
    for side in (_side(row.before), _side(getattr(row, "after", None))):
        found += [side.get("lead"), side.get("created_by")]
        found += [_holder(e) for key in ("assignees", "grants") for e in side.get(key) or []]
    return [str(who) for who in found if who]


def _holder(entry: Any) -> str:
    """Who has the task, or whom the project was shared with."""
    found = entry if isinstance(entry, dict) else {}
    return str(found.get("assignee") or found.get("subject") or "")


def _item(row: Any, names: dict[str, str]) -> dict[str, Any]:
    """One row of the list."""
    labels = _side(row.labels)
    out: dict[str, Any] = {
        "kind": row.entity,
        "id": str(row.entity_id),
        "name": labels.get("title") or "",
        "ref": labels.get("ref"),
        "project_name": labels.get("project"),
        "deleted_at": row.at.isoformat(),
        "deleted_by": _person(row.actor, names),
        "on_behalf_of": _person(row.on_behalf_of, names),
        "channel": row.channel,
    }
    if row.entity == "project":
        out["tasks"] = int(row.tasks or 0)
    else:
        out["deleted_with"] = row.with_project
    return out


# ── The routes ──────────────────────────────────────────────────────────────

@router.get("/deleted", dependencies=[Depends(require_lookup)])
async def list_deleted_work(
    kind: Kind | None = Query(None),
    q: str | None = Query(None, max_length=200),
    by: str | None = Query(None, max_length=320),
    since: datetime | None = Query(None),
    until: datetime | None = Query(None),
    before: str | None = Query(None, max_length=200),
    limit: int = Query(DEFAULT_PAGE, ge=1, le=MAX_PAGE),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The deleted projects and tasks, newest first.

    ``q`` is a part of the name, or the human id with or without its ``#``.
    ``by`` is the address of the person who deleted, or for whom an agent did.
    ``until`` is not in the range. ``next`` is the ``before`` of the next page.
    """
    cursor, where, params = _page(before, limit)
    params["kinds"] = [kind] if kind else ["project", "task"]
    word = (q or "").replace("\x00", "").strip()
    if word:
        where += " AND (labels ->> 'title' ILIKE :q OR labels ->> 'ref' = :ref)"
        params |= {"q": f"%{like_escape(word)}%", "ref": f"#{word.removeprefix('#')}"}
    who = (by or "").replace("\x00", "").strip().lower()
    if who:
        where += " AND (lower(actor) = :who OR lower(on_behalf_of) = :who)"
        params["who"] = who
    if since is not None:
        where += " AND at >= :since"
        params["since"] = _moment(since)
    if until is not None:
        where += " AND at < :until"
        params["until"] = _moment(until)
    async with _tenant_session() as db:
        rows = (await db.execute(text(_LIST_SQL.format(where=where, before="")), params)).fetchall()
        page = rows[:limit]
        names = await _names(db, user.organization_id,
                             [w for r in page for w in (r.actor, r.on_behalf_of) if w])
    return {"rows": [_item(r, names) for r in page],
            "next": _cursor_of(page, cursor) if len(rows) > limit else None}


@router.get("/deleted/{kind}/{item_id}", dependencies=[Depends(require_lookup)])
async def get_deleted_work(
    kind: Kind,
    item_id: str,
    before: str | None = Query(None, max_length=200),
    limit: int = Query(DEFAULT_PAGE, ge=1, le=MAX_PAGE),
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One deleted item as it was, and its changes, newest first.

    ``fields`` holds each field that had a value. ``changes`` holds the rows that
    are not private. The last state is the ``delete`` row, never the newest row
    (§3.8a.5 item 4).
    """
    cursor, where, params = _page(before, limit)
    try:
        params["id"] = str(uuid.UUID(item_id))
    except ValueError:
        raise HTTPException(status_code=404, detail=NOT_FOUND) from None
    async with _tenant_session() as db:
        item = (await db.execute(
            text(_LIST_SQL.format(where=_ONE[kind], before=" d.before,")),
            {"id": params["id"], "kinds": [kind], "lim": 1, "skip": 0})).fetchone()
        if item is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND)
        rows = (await db.execute(
            text(_CHANGES_SQL.format(story=_STORY[kind], where=where)), params)).fetchall()
        known = {} if kind == "project" else {
            (r.field, r.id): r.name for r in (await db.execute(
                text(_TASK_NAMES_SQL), {"id": params["id"]})).fetchall()}
        page = rows[:limit]
        names = await _names(db, user.organization_id,
                             [w for r in (item, *page) for w in _people(r, kind)])
    was = _side(item.before)
    fields = [{"label": label, "value": said} for f, (label, _) in _fields(kind).items()
              if (said := _said(kind, f, was.get(f), names, known)) is not None]
    if kind == "project" and was.get("created_by"):
        fields.append({"label": "Created by", "value": _label(str(was["created_by"]), names)})
    label, people = (("Assignees", was.get("assignees")) if kind == "task"
                     else ("Shared with", was.get("grants")))
    shown = [_label(who, names) for entry in people or [] if (who := _holder(entry))]
    if shown:
        fields.append({"label": label, "value": ", ".join(shown)})
    return {
        **_item(item, names),
        "fields": fields,
        "changes": [{
            "at": r.at.isoformat(),
            "by": _person(r.actor, names),
            "on_behalf_of": _person(r.on_behalf_of, names),
            "channel": r.channel,
            "text": _sentence(r, kind, names),
            "changes": _changes(r, kind, names, known),
        } for r in page],
        "next": _cursor_of(page, cursor) if len(rows) > limit else None,
    }
