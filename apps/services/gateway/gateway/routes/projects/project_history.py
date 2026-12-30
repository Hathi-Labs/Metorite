"""Projects · the history of one project (WS-39 LOG-1, task 7213).

Spec: ``project-docs/specs/project_management_app.md`` §3.8a, sections 3.8a.9
(the shape of the answer) and 3.8a.10 (the screen).

* ``GET /nodes/{project_id}/history``  who made the project, who leads it, and
  its changes, newest first.

It reads ``pm_activities``, the one feed that members read (§3.8), and only
the rows of the PROJECT (``task_id`` is null). It writes nothing. The flag
``PROJECTS_HISTORY_ORGS`` (default empty) keeps the route at 404.

**Who may read.** :func:`core.load_visible_project`: a member who can open the
project. Any other member gets the 404 of a missing project (R5). The route is
on no agent list: not in ``MCP_ROUTES``, and not in
``run_gate.RUN_ALLOWED_ROUTES``.

**What leaves the route.** An ALLOWLIST, in both halves:

* A row goes out as ``id``, ``at``, ``by``, ``via``, ``text`` and ``changes``.
  Of ``meta``, only the fields of :data:`FIELDS` go out, plus ``via`` as one
  of the four words of :func:`_via`. ``parent_project_id`` is not a field here,
  so a move names no parent, also in an old row that holds the labels.
* A stored ``body`` never goes out as it is. It can hold an address, a group
  subject or the name of a template. :func:`_sentence` knows each body that a
  writer writes, and it makes the words. A body that it does not know reads
  "Changed the project".

Fence: ``tests/unit/test_project_history_r8.py`` (R8).
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_settings
from acb_common.brand import product_name
from fastapi import Depends, HTTPException, Query
from gateway.routes.projects.core import (
    _tenant_session,
    from_jsonb,
    is_team_space,
    load_visible_project,
    node_kind,
    org_groups,
    resolve_visibility,
    router,
)
from sqlalchemy import text

#: The page of the history, and its cap.
DEFAULT_PAGE = 50
MAX_PAGE = 100

#: The 404 of the route while the flag does not hold the org.
HISTORY_OFF = "Project history is off for this organization."

#: The 422 of a cursor that this route did not make.
BAD_CURSOR = "The cursor 'before' is not a page of this history."

#: The longest old or new value of a change. A description can be long, and
#: the row says that it changed, not the whole text.
MAX_VALUE_CHARS = 300

#: ``status`` as a person reads it. The labels of ``PROJECT_STATES`` in
#: ``src/lib/statusAccent.ts``.
STATE_LABELS: dict[str, str] = {
    "queued": "Queued", "active": "Ongoing", "on_hold": "Paused",
    "stopped": "Stopped", "done": "Done",
}

#: ``work_style`` as a person reads it. The labels of
#: ``src/app/projects/lib/workStyle.ts``.
STYLE_LABELS: dict[str, str] = {
    "flow": "Flow", "sprints": "Sprints or Cycles", "shape_up": "Shape Up cycles",
    "plan": "Plan-driven", "personal": "Personal",
}

#: Each field that may leave ``meta.changes``: its label, and what the change
#: did. ``{noun}`` is the project, the folder or the space. A field that is
#: not here leaves nothing.
FIELDS: dict[str, tuple[str, str]] = {
    "name": ("Name", "renamed the {noun}"),
    "description": ("Description", "changed the description"),
    "status": ("State", "changed the state"),
    "lead": ("Lead", "changed the lead"),
    "archive_after_months": ("Archive after", "changed the lifecycle policy"),
    "close_after_months": ("Close after", "changed the lifecycle policy"),
    "timezone": ("Time zone", "changed the time zone"),
    "icon": ("Icon", "changed the icon"),
    "icon_slot": ("Icon colour", "changed the icon"),
    "work_style": ("Work style", "changed how the team works"),
}

_MOVED = "moved the {noun}"
_UNKNOWN = "changed the {noun}"


def history_allowed(organization_id: str | None) -> bool:
    """True when ``PROJECTS_HISTORY_ORGS`` holds the org, or holds ``*``.

    Default OFF. The org comes from the session, never from request input
    (R5). It reads ``get_settings()`` on each call, so a flag reload needs no
    restart (``docs/flag_reload.md``). THE one reader of the flag.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "projects_history_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


async def require_history(user: UserContext = Depends(get_current_user)) -> None:
    """404 while ``PROJECTS_HISTORY_ORGS`` does not hold the caller's org."""
    if not history_allowed(getattr(user, "organization_id", None)):
        raise HTTPException(status_code=404, detail=HISTORY_OFF)


# ── The cursor ──────────────────────────────────────────────────────────────

def _cursor_of(row: Any) -> str:
    """The place of one row: its time and its ``seq``. Two rows of one
    transaction have the same time, so the time alone would skip or repeat."""
    raw = json.dumps([row.created_at.isoformat(), int(row.seq)])
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def _read_cursor(value: str) -> tuple[datetime, int]:
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        at, seq = json.loads(raw)
        when = datetime.fromisoformat(at)
        if when.tzinfo is None or type(seq) is not int or not 0 <= seq < 2**63:
            raise ValueError
        # In UTC: an offset at the edge of year 1 or 9999 names no moment, and
        # the database refuses it. ``astimezone`` raises OverflowError first.
        when = when.astimezone(UTC)
    except (binascii.Error, ValueError, TypeError, OverflowError):
        raise HTTPException(status_code=422, detail=BAD_CURSOR) from None
    return when, seq


# ── The words ───────────────────────────────────────────────────────────────

#: A grant subject → its name for a person.
Named = Callable[[str], str]

#: The bodies that name somebody: ``Granted to …`` and ``Revoked …``
#: (``tree.add_grant``, ``tree.delete_grant``, ``authority.py``).
_GRANTED = re.compile(r"Granted to (\S+)( as a project admin| with a task)?")
_REVOKED = re.compile(r"Revoked (\S+)")

#: Each other body that a writer writes on a project, and what it did. The
#: groups that go out are a count, the word of a health and the member's own
#: area. No name of a project or of a template goes out.
_BODIES: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern, re.DOTALL), words) for pattern, words in (
        (r"Project '.*' created", "created the {noun}"),
        (r"Project '.*' archived", "archived the {noun}"),
        (r"Project '.*' unarchived", "restored the {noun} from the archive"),
        (r"Project moved(; \d+ task\(s\) changed status)?", _MOVED),
        (r"Converted from a folder to a project", "turned the folder into a project"),
        (r"Made from the template '.*'", "made the {noun} from a template"),
        (r"Statuses now inherited from the parent",
         "set the {noun} to use the statuses above it"),
        (r"Statuses are now this project's own", "gave the {noun} its own statuses"),
        (r"Posted a project update: (?P<what>On track|At risk|Off track)",
         "posted a project update: {what}"),
        (r"Deleted a project update", "deleted a project update"),
        (r"Pinned a Knowledge page as the authority of this project",
         "pinned a Knowledge page as the authority of the {noun}"),
        (r"Removed the authority page of this project",
         "removed the authority page of the {noun}"),
        (r"The company moved to project members\..*",
         "limited the {noun} to its members"),
        (r"The move to project members was undone\..*",
         "opened the {noun} to everyone again"),
        (r"Space '.*' imported from .*", "created the {noun} from an import"),
        (r"Imported 1 tasks from .*", "imported 1 task"),
        (r"Imported (?P<what>\d+) tasks from .*", "imported {what} tasks"),
        (r"Area '(?P<what>.*)' deleted", "deleted the area {what}"),
        (r"Area '(?P<what>.*)' archived", "archived the area {what}"),
    )
)


def _body_words(body: str, noun: str, named: Named) -> str:
    """What a ``system`` row says, in our words. See :data:`_BODIES`."""
    granted = _GRANTED.fullmatch(body)
    if granted:
        return f"shared the {noun} with {named(granted[1])}{granted[2] or ''}"
    revoked = _REVOKED.fullmatch(body)
    if revoked:
        return f"stopped sharing the {noun} with {named(revoked[1])}"
    for pattern, words in _BODIES:
        hit = pattern.fullmatch(body)
        if hit:
            return words.format(noun=noun, **hit.groupdict())
    return _UNKNOWN.format(noun=noun)


def _joined(parts: list[str]) -> str:
    """"a", "a and b" or "a, b and c", each part once."""
    unique = list(dict.fromkeys(parts))
    if len(unique) < 2:
        return "".join(unique)
    return f"{', '.join(unique[:-1])} and {unique[-1]}"


def _sentence(row: Any, meta: dict[str, Any], noun: str, named: Named) -> str:
    """One row in plain words. It starts with what was done, so a client can
    put the person before it: "Priya" + "renamed the project"."""
    if row.type == "field_change":
        fields = [str(c.get("field") or "") for c in _raw_changes(meta)]
        words = _joined([
            _MOVED if f == "parent_project_id" else FIELDS[f][1]
            for f in fields if f == "parent_project_id" or f in FIELDS
        ]) or _UNKNOWN
        said = words.format(noun=noun)
    elif row.type == "system":
        said = _body_words(str(row.body or ""), noun, named)
    else:
        said = _UNKNOWN.format(noun=noun)
    return said[0].upper() + said[1:]


# ── The changes ─────────────────────────────────────────────────────────────

def _raw_changes(meta: dict[str, Any]) -> list[dict[str, Any]]:
    found = meta.get("changes")
    return [c for c in found if isinstance(c, dict)] if isinstance(found, list) else []


def _value(field: str, value: Any, named: Named) -> str | None:
    """One side of a change, as a person reads it. Null means empty."""
    if value is None or value == "":
        return None
    said = str(value)
    if field == "status":
        said = STATE_LABELS.get(said, said)
    elif field == "work_style":
        said = STYLE_LABELS.get(said, said)
    elif field == "lead":
        said = named(said)
    elif field in ("archive_after_months", "close_after_months"):
        said = f"{said} month" if said == "1" else f"{said} months"
    return said if len(said) <= MAX_VALUE_CHARS else said[: MAX_VALUE_CHARS - 1] + "…"


def _changes(meta: dict[str, Any], named: Named) -> list[dict[str, Any]]:
    """The changes that may leave, by :data:`FIELDS`. No other key does."""
    out = []
    for change in _raw_changes(meta):
        field = str(change.get("field") or "")
        if field in FIELDS:
            out.append({
                "label": FIELDS[field][0],
                "old": _value(field, change.get("old"), named),
                "new": _value(field, change.get("new"), named),
            })
    return out


# ── The people ──────────────────────────────────────────────────────────────

def _via(created_by: str, meta: dict[str, Any]) -> str | None:
    """Through what the person acted, or null for the app itself.

    One of ``chat``, ``agent``, ``import`` and ``automation``. The stored
    stamp can name a client or a run, so it does not go out."""
    if isinstance(meta.get("import"), dict):
        return "import"
    if meta.get("automation") or created_by.startswith("system:"):
        return "automation"
    stamp = str(meta.get("via") or "")
    if created_by.startswith("agent:") or stamp.startswith(("mcp:", "dispatch:", "agent:")):
        return "agent"
    return "chat" if stamp.startswith("chat:") else None


def _subjects(row: Any, meta: dict[str, Any]) -> list[str]:
    """Each address or group that the words of a row name."""
    found = [str(row.created_by or "")]
    if row.type == "system":
        hit = _GRANTED.fullmatch(row.body or "") or _REVOKED.fullmatch(row.body or "")
        found += [hit[1]] if hit else []
    for change in _raw_changes(meta):
        if change.get("field") == "lead":
            found += [str(change.get(side) or "") for side in ("old", "new")]
    return found


async def _names(db: Any, organization_id: Any, subjects: list[str]) -> dict[str, str]:
    """The name of each subject of one page: one read of the directory, and
    one of the groups when a row names one. A person who left the directory
    has no name here."""
    # Imported here, as `assignees.person_names` does: an import cycle.
    from gateway.routes.people.core import names_of

    wanted = {s.strip().lower() for s in subjects if s}
    names = {"org": "everyone in the company"}
    if any(s.startswith("group:") for s in wanted):
        for group in await org_groups(db, organization_id):
            names[f"group:{group['slug'].lower()}"] = group["display_name"]
    found = await names_of(db, {s for s in wanted if "@" in s})
    # Some directory rows hold the address as the name. It names nobody
    # (`notifications._name_actors`, `lib/personName.ts`).
    names.update({who: name for who, name in found.items() if "@" not in name})
    return names


def _label(subject: str, names: dict[str, str]) -> str:
    """A subject inside a sentence: its name, else the left half of the
    address, which is the rule of ``lib/personName.ts``. Never the address."""
    who = subject.strip().lower()
    return names.get(who) or who.removeprefix("group:").removeprefix("agent:").split("@")[0]


def _person(subject: str | None, names: dict[str, str]) -> dict[str, str | None] | None:
    """An address and a name, or null for nobody. An agent has its own name.
    A job of the platform reads as the product, and its id does not go out."""
    who = str(subject or "").strip()
    if not who:
        return None
    if who.startswith("agent:"):
        return {"address": who, "name": who.removeprefix("agent:")}
    if who.startswith("system:"):
        return {"address": "system", "name": product_name()}
    return {"address": who, "name": names.get(who.lower())}


def _noun(node: Any) -> str:
    if node_kind(getattr(node, "kind", None)) == "folder":
        return "folder"
    return "space" if is_team_space(node) else "project"


@router.get("/nodes/{project_id}/history", dependencies=[Depends(require_history)])
async def get_project_history(
    project_id: str,
    before: str | None = Query(None, max_length=200),
    limit: int = Query(DEFAULT_PAGE, ge=1, le=MAX_PAGE),
    user: UserContext = Depends(get_current_user),
) -> dict:
    """Who made one project, who leads it, and its changes, newest first.

    ``next`` is the ``before`` of the next page, or null on the last page. An
    archived project still answers.
    """
    cursor = _read_cursor(before) if before is not None else None
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        node = await load_visible_project(db, vis, project_id)
        params: dict[str, Any] = {"pid": str(node.id), "lim": limit + 1}
        after_cursor = ""
        if cursor is not None:
            params["cur_at"], params["cur_seq"] = cursor
            after_cursor = (
                "AND (created_at, seq) < (CAST(:cur_at AS timestamptz), "
                "CAST(:cur_seq AS bigint)) "
            )
        # Migration 213 made the index of this exact order.
        rows = (await db.execute(
            text(
                "SELECT id, type, body, meta, created_by, created_at, seq "
                "FROM pm_activities "
                "WHERE project_id = CAST(:pid AS uuid) AND task_id IS NULL "
                "AND deleted_at IS NULL "
                f"{after_cursor}"
                "ORDER BY created_at DESC, seq DESC LIMIT :lim"
            ),
            params,
        )).fetchall()
        page = [(r, _meta(r)) for r in rows[:limit]]
        names = await _names(db, node.organization_id, [
            str(node.created_by or ""), str(node.lead or ""),
            *(s for r, meta in page for s in _subjects(r, meta)),
        ])

    def named(subject: str) -> str:
        return _label(subject, names)

    noun = _noun(node)
    return {
        "created_by": _person(node.created_by, names),
        "created_at": node.created_at.isoformat() if node.created_at else None,
        "lead": _person(node.lead, names),
        "rows": [
            {
                "id": str(r.id),
                "at": r.created_at.isoformat(),
                "by": _person(r.created_by, names),
                "via": _via(str(r.created_by or ""), meta),
                "text": _sentence(r, meta, noun, named),
                "changes": _changes(meta, named),
            }
            for r, meta in page
        ],
        "next": _cursor_of(page[-1][0]) if len(rows) > limit else None,
    }


def _meta(row: Any) -> dict[str, Any]:
    found = from_jsonb(row.meta)
    return found if isinstance(found, dict) else {}
