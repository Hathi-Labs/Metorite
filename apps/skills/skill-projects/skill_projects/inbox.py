"""The rest of the manifest — views, calendar, contexts, watchers, intake,
notifications, grants (S5).

Spec: ``project-docs/specs/projects_ai_chat.md`` §3.1, §3.2, §10 (S5).

With this module every ``/projects`` route the manifest carries is either
built or excluded by name, and ``manifest.PLANNED`` is empty. The reads are
class A in the row convention the cards read. The four writes are class B
over ``writes._confirm``, the one card door: a saved view, an intake
capture, an intake decision, and clearing the bell. Each is undone by the
app's own next act (rename or delete the view, unarchive a declined task,
the bell refills).
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from typing import Any

from acb_common.paging import bounds, page_line
from acb_common.plan_view_flag import plan_view_on

from skill_projects.client import GatewayRefusal, data, get, patch, post, uuid_of
from skill_projects.milestone_word import milestone_words
from skill_projects.priority import (
    Removed,
    level_note,
    priority_fields,
    takes_priority,
)
from skill_projects.reads import _day, _task_line, legend
from skill_projects.writes import (
    MAX_BATCH,
    _access_lines,
    _bind_card_facts,
    _confirm,
    _fields_block,
    _held_chat,
    _node,
    _not_confirmed,
    _priority_card,
    _resolve_assignee,
    _resolve_status,
    _split,
    _task,
    is_team_space,
    mailbox_line,
    space_refusal,
)

try:
    from acb_skills.tool_annotations import annotate as _annotate
except Exception:  # pragma: no cover — platform package absent in isolation

    def _annotate(**_hints):  # type: ignore[misc]
        def _wrap(fn):
            return fn

        return _wrap


VIEW_TYPES = ("list", "board")
#: What a view may group by, and how it draws a subtask: the server's
#: ``filters.GROUP_BY`` and ``filters.SUBTASK_MODES``. The skill cannot import
#: gateway code, so ``tests/unit/test_projects_project_fields.py`` holds these
#: copies equal to the route's (WS-46 P7).
# WS-55 EA-13e: `agent` groups by the agent state of a row (EA3-43), as the board does.
GROUP_BY = ("status", "category", "assignee", "project", "importance", "tag", "agent",
            "milestone", "none")
SUBTASK_MODES = ("nested", "separate", "hidden")
#: The status categories a view may filter on: the route's
#: ``filters.STATUS_CATEGORIES``, held equal by the same test.
STATUS_CATEGORIES = ("backlog", "todo", "in_progress", "done", "cancelled", "triage")
#: A view filter, in ``list_tasks``'s words -> the key the app stores. The
#: keys are the app's own (``grouping.ts`` ``toConfig``), so the app opens
#: a view the chat saved with every filter on.
VIEW_FILTERS = {
    "query": "q",
    "status_category": "status_category",
    "assignee": "assignee",
    "unassigned": "unassigned",
    "overdue": "overdue",
    "watching": "watching",
    "archived": "archived_only",
    "tags": "tags",
}
_VIEW_FLAGS = ("unassigned", "overdue", "watching", "archived")
INTAKE_ACTIONS = ("accept", "decline", "duplicate", "snooze", "undo_duplicate")


# ── Reads ────────────────────────────────────────────────────────────────────


@_annotate(read_only=True, idempotent=True, open_world=False)
async def project_access(project_id: str) -> str:
    """Who may see a project: its grants, each org, a `group:<slug>` or a
    member address, with its grant_id. grant_access adds a grant and
    revoke_access removes one, each behind a card (WS-64 OP-6b)."""
    pid, node = await _node(project_id)
    got = (await get(f"/projects/nodes/{pid}/grants")) or {}
    rows = got.get("rows") or []
    if isinstance(got.get("admins"), list):
        said = await _project_members(pid, node, rows)
        if said:
            return said
    out = [legend(), f"Access to {data(node.get('name'))} ({len(rows)} grants):"]
    for row in rows:
        out.append(
            f"- {subject_words(str(row.get('subject') or ''))} ({data(row.get('subject'))})"
            f" · granted by {data(row.get('created_by') or '?')} · grant_id {row.get('id')}"
        )
    if not rows:
        out.append("(no grants of its own; visibility comes from its Center or the org)")
    return "\n".join(out)


async def _project_members(
    pid: str, node: dict[str, Any], grants: list[dict[str, Any]],
) -> str:
    """The members of a project with their roles (WS-64 PJM-2, D-OP-18).

    Only an organization with project members reads this. The gateway says who
    is a member and who may change it, and this only writes it down. ``""`` for
    a personal project.
    """
    pid = uuid_of(pid, "project_id")
    got = (await get(f"/projects/nodes/{pid}/members")) or {}
    if got.get("personal"):
        # Nobody is a member of a personal project. The grants list stays, so a
        # stray grant can still be found and removed.
        return ""
    rows = got.get("rows") or []
    out = [legend(), f"Members of {data(node.get('name'))} ({len(rows)}):"]
    for row in rows:
        words = [f"- {data(row.get('name') or row.get('subject'))} ({data(row.get('subject'))})"]
        words.append("project admin" if row.get("role") == "admin" else "member")
        if row.get("lead"):
            words.append("project lead")
        source = row.get("source")
        if source:
            words.append("from a space hidden from you, above this project"
                         if source.get("hidden") else f"from {data(source.get('name'))}, above it")
        elif row.get("grant_id"):
            words.append(f"grant_id {row.get('grant_id')}")
        out.append(" · ".join(words))
    if not rows:
        out.append("(nobody is a member yet)")
    everyone = next((g for g in grants if g.get("subject") == "org"), None)
    if everyone:
        out.append(f"Everyone in the company can also see it (org) · grant_id {everyone.get('id')}")
    elif got.get("open_above"):
        out.append("Everyone in the company can also see it, through a project above it.")
    else:
        out.append("Only the members can see it.")
    if (everyone or got.get("open_above")) and "my_role" in got and not got["my_role"]:
        out.append("This member is not in it. grant_access with subject me joins it.")
    if got.get("may_write") is False:
        who = ", ".join(data(a.get("name") or a.get("address")) for a in got.get("admins") or [])
        out.append(f"This member cannot change the list. The project admins are: {who or 'nobody'}.")
    return "\n".join(out)


@_annotate(read_only=True, idempotent=True, open_world=False)
async def project_authorities(project_id: str, include_removed: bool = False) -> str:
    """The Knowledge pages pinned to a project as its authority (the pages
    that hold its rules), each with its pin_id and its state: active or
    stale. A page the member cannot read shows no title. pin_authority pins a
    page and unpin_authority removes a pin, each behind a card.
    include_removed=true lists removed pins too."""
    pid, node = await _node(project_id)
    params = {"include_removed": True} if include_removed else None
    try:
        got = (await get(f"/projects/nodes/{pid}/authorities", params)) or {}
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 404:
            return "Authority pages are not on for this organization yet."
        raise
    rows = got.get("rows") or []
    out = [legend(), f"Authority pages of {data(node.get('name'))} ({len(rows)} pins):"]
    for row in rows:
        hidden = row.get("page_hidden") is True
        name = "a page hidden from you" if hidden else data(row.get("title"))
        state = str(row.get("state") or "?")
        if state == "stale" and row.get("stale_reason"):
            state = f"stale ({data(row.get('stale_reason'))})"
        out.append(
            f"- {name} · {state} · pinned by {data(row.get('pinned_by') or '?')}"
            f" · pin_id {row.get('id')} · page_id {row.get('page_id')}"
        )
    if not rows:
        out.append("(no page is pinned as its authority)")
    return "\n".join(out)


#: What the member reads while PROJECTS_TEMPLATES_ORGS is off for the
#: organization (WS-39 TPL-1a). The routes answer 404, and a tool makes no card.
TEMPLATES_OFF = "Project templates are not on for this organization yet. Nothing was changed."


def _template_line(row: dict[str, Any]) -> str:
    """One template as one line: the name, what it holds, and its id."""
    counts = row.get("counts") or {}
    line = (
        f"- {data(row.get('name'))} · {int(counts.get('tasks') or 0)} starter tasks"
        f" · {int(counts.get('statuses') or 0)} statuses"
        f" · {int(counts.get('types') or 0)} task types"
        f" · {int(counts.get('fields') or 0)} fields"
        f" · {int(counts.get('tags') or 0)} tags · template_id {row.get('id')}"
    )
    if row.get("description"):
        line += f"\n  {data(row.get('description'))}"
    return line


@_annotate(read_only=True, idempotent=True, open_world=False)
async def list_templates() -> str:
    """The project templates of the organization, by name (WS-39 TPL-1a).
    Each row has its template_id and what it holds: the statuses, task types,
    fields, tags and starter tasks. Every member of the organization sees
    the same list. create_project_from_template makes a new project from one,
    and save_as_template saves a project as a new one, each behind a card."""
    try:
        got = (await get("/projects/templates")) or {}
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 404:
            return TEMPLATES_OFF
        raise
    rows = got.get("rows") or []
    out = [legend(), f"Project templates ({len(rows)}):"]
    out.extend(_template_line(row) for row in rows)
    if not rows:
        out.append("(no template yet. save_as_template saves a project as one)")
    if got.get("more"):
        out.append("(more templates exist. This list shows the first ones by name)")
    return "\n".join(out)


#: What the member reads while DECISIONS_ORGS is off for the organization.
DECISIONS_OFF = "Decisions are not on for this organization yet."


@_annotate(read_only=True, idempotent=True, open_world=False)
async def my_decisions() -> str:
    """The questions that wait for the member's own answer: a question, two to
    four options, and the task each one is about. Each has a decision_id.
    answer_decision answers one, behind a card. The member sees only the
    decisions that name them."""
    try:
        rows = ((await get("/projects/decisions")) or {}).get("decisions") or []
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 404:
            return DECISIONS_OFF
        raise
    out = [legend(), f"Decisions that wait for you ({len(rows)}):"]
    for row in rows:
        options = " | ".join(
            f"{o.get('key')} = {data(o.get('label'))}" for o in row.get("options") or []
        )
        out.append(
            f"- {data(row.get('question'))} · options: {options}"
            f" · task_id {row.get('subject_id')} · decision_id {row.get('id')}"
            f" · expires {row.get('expires_at')}"
        )
    if not rows:
        out.append("(no decision waits for you)")
    return chr(10).join(out)


def subject_words(subject: str) -> str:
    """A grant subject in plain words, for a card, a receipt and a read."""
    if subject == "org":
        return "everyone in the organization"
    if subject.startswith("group:"):
        return f"every member of the group {data(subject[len('group:'):])}"
    return data(subject)


@_annotate(read_only=True, idempotent=True, open_world=False)
async def my_areas(include_archived: bool = False) -> str:
    """The member's own areas: the categories of their private tasks in My
    Tasks, such as Home or Finance, with how much open work each holds and
    its project_id. Read this before you file a private task under an area.
    include_archived=true lists archived areas too. Nobody else sees them.
    create_area, rename_area and delete_area change them."""
    params = {"include_archived": True} if include_archived else None
    rows = ((await get("/projects/my/areas", params)) or {}).get("rows") or []
    if not rows:
        return "You have no areas yet. create_area makes one."
    out = [legend(), f"My areas ({len(rows)}):"]
    for row in rows:
        tail = " · archived" if row.get("archived") else ""
        out.append(
            f"- {data(row.get('name'))} · {int(row.get('open_tasks') or 0)} open{tail}"
            f" · project_id {row.get('id')}"
        )
    return "\n".join(out)


AREA_NAME_MAX = 120


def _area_key(name: Any) -> str:
    """A name with case, spacing and punctuation removed. Two areas that
    share a key are near-equal, and the chat does not pick between them."""
    return "".join(ch for ch in str(name or "").casefold() if ch.isalnum())


async def _my_area(area: str) -> dict[str, Any]:
    """The one live area of the member that ``area`` means, or a refusal.

    ``area`` is an id from ``my_areas`` or an exact name. The route finds an
    area only among the member's own, so this list is the member's list. A name
    that is near-equal to another area ("Home" and "home!") is a question for
    the member, not a coin toss.
    """
    wanted = str(area or "").strip()
    if not wanted:
        raise GatewayRefusal("Name the area, or pass its project_id from my_areas.")
    rows = ((await get("/projects/my/areas")) or {}).get("rows") or []
    live = [r for r in rows if not r.get("archived")]
    try:
        aid = uuid_of(wanted, "area")
    except GatewayRefusal:
        aid = ""
    if aid:
        hit = next((r for r in live if str(r.get("id")) == aid), None)
        if hit is None:
            raise GatewayRefusal("You have no live area with that id. my_areas lists them.")
        return hit
    key = _area_key(wanted)
    near = [r for r in live if key and _area_key(r.get("name")) == key]
    if len(near) > 1:
        quoted = ", ".join(data(r.get("name")) for r in near)
        raise GatewayRefusal(
            f"{data(wanted)} matches more than one area ({quoted}). "
            "Ask the member which one they mean, then pass its project_id."
        )
    if not near:
        names = ", ".join(data(r.get("name")) for r in live) or "(none yet)"
        raise GatewayRefusal(f"No area is called {data(wanted)}. Your areas are: {names}.")
    return near[0]


def _clean_area_name(name: str) -> str:
    """The route's rule, said before the card: a name, at most 120 characters."""
    clean = " ".join(str(name or "").split())
    if not clean:
        raise GatewayRefusal("An area needs a name.")
    if len(clean) > AREA_NAME_MAX:
        raise GatewayRefusal(f"An area name is at most {AREA_NAME_MAX} characters.")
    return clean


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def create_area(name: str) -> str:
    """Make a new area: a category for the member's private tasks in My
    Tasks, such as Home or Finance. Nobody else sees it. The card shows the
    name. rename_area and delete_area change an area later."""
    clean = _clean_area_name(name)
    rows = ((await get("/projects/my/areas")) or {}).get("rows") or []
    key = _area_key(clean)
    twin = next((r for r in rows if not r.get("archived") and _area_key(r.get("name")) == key), None)
    if twin is not None:
        return (
            f"You already have an area called {data(twin.get('name'))}. "
            f"Use it, or choose a different name.\n  area_id: {twin.get('id')}"
        )
    if not await _confirm(
        title="Make this area?",
        detail=data(clean),
        context=_fields_block({"area": data(clean), "visible to": "you only"}),
    ):
        return _not_confirmed()
    row = (await post("/projects/my/areas", {"name": clean})) or {}
    return f"Made the area {data(row.get('name') or clean)}.\n  area_id: {row.get('id')}"


@_annotate(read_only=True, idempotent=True, open_world=False)
async def project_views(project_id: str) -> str:
    """A project's saved views: name, type (list or board) and id. save_view
    adds or renames one; delete_view removes one."""
    pid, node = await _node(project_id)
    rows = ((await get(f"/projects/nodes/{pid}/views")) or {}).get("rows") or []
    out = [legend(), f"Views of {data(node.get('name'))} ({len(rows)}):"]
    for row in rows:
        out.append(f"- {data(row.get('name'))} [{row.get('view_type')}] · view_id {row.get('id')}")
    return "\n".join(out)


@_annotate(read_only=True, idempotent=True, open_world=False)
async def calendar(
    start: str,
    end: str,
    project_id: str = "",
    mine: bool = False,
    include_subtree: bool = True,
) -> str:
    """Tasks on the calendar between two dates (YYYY-MM-DD). mine=true reads
    the member's own scheduled blocks (the Calendar app's read); otherwise
    every visible task whose schedule overlaps the window, narrowed by
    project_id. A project_id reads that node with its subprojects, as the
    app's calendar does. include_subtree=false reads the node alone. Dates
    are the server's."""
    frm, to = str(start or "").strip()[:10], str(end or "").strip()[:10]
    try:
        first, last = date.fromisoformat(frm), date.fromisoformat(to)
    except ValueError:
        return "start and end are dates, YYYY-MM-DD."
    if last <= first:
        # The routes take a half-open window and refuse end <= start. "Today"
        # is one day, so the end moves to the next morning.
        to = (first + timedelta(days=1)).isoformat()
    if mine:
        payload = await get("/projects/my/calendar", {"start": frm, "end": to})
        title = f"My calendar {frm} to {to}"
    else:
        params: dict[str, Any] = {"from": frm, "to": to}
        if project_id.strip():
            params["project_id"] = uuid_of(project_id, "project_id")
            # WS-46 P5. The route reads the named node ALONE by default, so a
            # space's calendar showed no subproject work. The app's calendar
            # sends include_subtree=true (page.tsx loadMonth), and so does
            # this read, unless the member asks for the node alone.
            params["include_subtree"] = bool(include_subtree)
        payload = await get("/projects/calendar", params)
        title = f"Calendar {frm} to {to}"
    rows = (payload or {}).get("rows") or []
    # `/projects/calendar` returns no `total`: a window is capped
    # (`truncated`), and the cap is what the member must hear about.
    capped = " · the window is capped; narrow the dates" if (payload or {}).get("truncated") else ""
    out = [legend(), f"{title} ({len(rows)} tasks{capped}):"]
    for row in rows:
        out.extend(_task_line(row))
        if not row.get("due_at") and row.get("start_date"):
            out[-2] += f" · starts {_day(row.get('start_date'))}"
        # A scheduled block lives on the member's overlay, so only the
        # `mine=true` rows carry it (`personal.py`); the company rows never do.
        block = row.get("scheduled_start") if mine else None
        if block:
            out[-2] += f" · block {str(block)[:16].replace('T', ' ')}"
    return "\n".join(out)


@_annotate(read_only=True, idempotent=True, open_world=False)
async def my_contexts() -> str:
    """The GTD contexts the member uses on their own overlay (@office,
    @calls), with how many open tasks carry each."""
    rows = ((await get("/projects/my/contexts")) or {}).get("rows") or []
    out = [legend(), f"Your contexts ({len(rows)}):"]
    for row in rows:
        out.append(f"- {data(row.get('context'))} · {row.get('total', 0)} tasks")
    return "\n".join(out)


@_annotate(read_only=True, idempotent=True, open_world=False)
async def my_led_projects() -> str:
    """The projects the member LEADS, with how much open work each holds and
    the member's own open tasks in it first (WS-39 S6e). A project with no
    task assigned to the member still lists — leading it is the fact."""
    rows = ((await get("/projects/my/led")) or {}).get("rows") or []
    out = [legend(), f"Projects you lead ({len(rows)}):"]
    for row in rows:
        mine = row.get("my_tasks") or []
        out.append(
            f"- {data(row.get('name'))} · its open tasks show only on its board"
            if row.get("off_lists") else
            f"- {data(row.get('name'))} · {row.get('open_tasks', 0)} open"
            f" · {len(mine)} assigned to you",
        )
        for task in mine:
            out.extend("  " + line for line in _task_line(task))
    if not rows:
        out.append("(none — nobody has named you lead of a project)")
    return "\n".join(out)


@_annotate(read_only=True, idempotent=True, open_world=False)
async def watchers(target_id: str, kind: str = "task") -> str:
    """Who watches a task or a project, and whether the member does. For a
    project, `inherited` means an ancestor's watch already covers it."""
    which = str(kind or "task").strip().lower()
    if which not in ("task", "project"):
        return "kind is task or project."
    if which == "task":
        tid, task = await _task(target_id)
        payload = await get(f"/projects/tasks/{tid}/watchers")
        head = f"Watchers of #{task.get('task_number')} {data(task.get('title'))}"
    else:
        pid, node = await _node(target_id)
        payload = await get(f"/projects/nodes/{pid}/watchers")
        head = f"Watchers of {data(node.get('name'))}"
    names = [data(w) for w in (payload or {}).get("watchers") or []]
    out = [legend(), f"{head} ({len(names)}): " + (", ".join(names) or "nobody")]
    out.append("You watch it." if (payload or {}).get("watching") else "You do not watch it.")
    if (payload or {}).get("inherited"):
        out.append("An ancestor's watch already covers it.")
    return "\n".join(out)


def _intake_facts(row: dict[str, Any]) -> str:
    wrapper = row.get("intake") or {}
    facts = [f"intake {wrapper.get('status') or '?'}"]
    if wrapper.get("source"):
        facts.append(f"from {data(wrapper.get('source'))}")
    if wrapper.get("snoozed_until"):
        facts.append(f"snoozed until {_day(wrapper.get('snoozed_until'))}")
    if wrapper.get("duplicate_of_task_id"):
        facts.append(f"duplicate of {wrapper.get('duplicate_of_task_id')}")
    return " · ".join(facts)


@_annotate(read_only=True, idempotent=True, open_world=False)
async def intake_queue(project_id: str = "", offset: int = 0) -> str:
    """The intake queue: captured tasks waiting for a decision (accept,
    decline, duplicate, snooze). project_id narrows it. triage_intake
    decides one. 50 a page: offset reads the next."""
    start, size = _page(offset)
    params: dict[str, Any] = {"page": start // size + 1, "page_size": size}
    if project_id.strip():
        params["project_id"] = uuid_of(project_id, "project_id")
    payload = await get("/projects/intake", params)
    rows = (payload or {}).get("rows") or []
    total = int((payload or {}).get("total") or len(rows))
    out = [legend(), f"Intake ({total} waiting):"]
    for row in rows:
        lines = _task_line(row)
        lines[0] += " · " + _intake_facts(row)
        out.extend(lines)
    if line := page_line(total, start, len(rows)):
        out.append(line)
    return "\n".join(out)


def _page(offset: Any) -> tuple[int, int]:
    """A page of ``MAX_BATCH`` on a page-numbered route. The offset rounds
    down to a page boundary, so the start the hint names is the real one."""
    start, size = bounds(offset, MAX_BATCH, default=MAX_BATCH)
    return start // size * size, size


@_annotate(read_only=True, idempotent=True, open_world=False)
async def notifications(unread_only: bool = True, offset: int = 0) -> str:
    """The member's notifications, newest first: mentions, assignments,
    comments on watched tasks. The bell counts are the server's.
    mark_notifications_read clears them. 50 a page: offset reads the next."""
    start, size = _page(offset)
    payload = await get(
        "/projects/notifications",
        {"unread_only": bool(unread_only), "page": start // size + 1,
         "page_size": size},
    )
    rows = (payload or {}).get("rows") or []
    unread = (payload or {}).get("unread") or {}
    out = [
        legend(),
        f"Notifications ({len(rows)} shown · unread {unread.get('total', 0)}, "
        f"mentions {unread.get('mentions', 0)}):",
    ]
    for row in rows:
        # The row grammar the list card parses: `- #<n> «title» · facts`,
        # then `full_id:`. A line that led with the date drew no rows.
        out.append(
            f"- #{row.get('task_number')} {data(row.get('task_title'))} · "
            f"{row.get('kind')} by {data(row.get('actor'))} · {_day(row.get('created_at'))}"
            + (f" · {data(row.get('excerpt'))}" if row.get("excerpt") else "")
            + f" · notification id {row.get('id')}"
        )
        out.append(f"  full_id: {row.get('task_id')}")
    # The route counts the unread rows only, so a full page is the one sign
    # that another exists. A wrong guess costs one empty page, never a row.
    if line := page_line(None, start, len(rows), more=len(rows) >= size):
        out.append(line)
    return "\n".join(out)


# ── Writes (class B) ─────────────────────────────────────────────────────────


async def _view_filters(raw: str) -> dict[str, Any] | str:
    """*raw*, a JSON object in ``list_tasks``'s words, as the filters the app
    stores, or the refusal. A person is resolved by name, as on every card."""
    try:
        given = json.loads(raw)
    except ValueError:
        given = None
    if not isinstance(given, dict):
        return (
            'filters is a JSON object, for example {"overdue": true, "assignee": "Priya"}. '
            f"Its keys are {', '.join(VIEW_FILTERS)}."
        )
    unknown = sorted(set(given) - set(VIEW_FILTERS))
    if unknown:
        return f"A view filters on {', '.join(VIEW_FILTERS)}, not {', '.join(unknown)}."
    out: dict[str, Any] = {}
    for key, value in given.items():
        if key in _VIEW_FLAGS:
            if not isinstance(value, bool):
                return f"{key} is true or false."
            if value:
                out[VIEW_FILTERS[key]] = True
            continue
        text = ", ".join(value) if isinstance(value, list) else str(value or "").strip()
        if text:
            out[VIEW_FILTERS[key]] = await _filter_value(key, text)
    return out


async def _filter_value(key: str, text: str) -> str:
    """One text filter, as the app stores it. Raises the refusal."""
    if key == "status_category" and text not in STATUS_CATEGORIES:
        raise GatewayRefusal(
            f"status_category is one of {', '.join(STATUS_CATEGORIES)}, for one view."
        )
    if key == "assignee":
        if "," in text:
            raise GatewayRefusal("A view filters on one assignee. Save one view for each person.")
        return await _resolve_assignee(text, dispatch=False)
    if key == "query" and len(text) < 3 and not text.lstrip("#").isdigit():
        raise GatewayRefusal("query needs 3 characters, or a task number such as #7.")
    if key == "tags":
        return ",".join(_split(text))
    return text


def axis_refusal(name: str, axis: str) -> str | None:
    """Why a view cannot take *axis*, or None. With the plan view off, the page
    draws no milestone groups, so the chat must not say that it did (EM-7)."""
    offered = GROUP_BY
    if not plan_view_on():
        if axis == "milestone":
            return ("Grouping by milestone is not on for this organization. "
                    f"Use another {name}.")
        offered = tuple(a for a in GROUP_BY if a != "milestone")
    return None if axis in offered else f"{name} is one of {', '.join(offered)}."


def _view_config(
    filters: dict[str, Any] | None, group_by: str, subtasks: str, current: dict[str, Any]
) -> dict[str, Any] | str:
    """The view's ``config``: the saved one with the member's change on it,
    or the refusal. The route REPLACES ``config`` on a PATCH, so a change of
    one part keeps the rest (``views.py`` ``patch_view``)."""
    config = dict(current or {})
    config.setdefault("filters", {})
    config.setdefault("group_by", "status")
    if filters is not None:
        config["filters"] = filters
    axis = str(group_by or "").strip().lower()
    if axis:
        refused = axis_refusal("group_by", axis)
        if refused:
            return refused
        config["group_by"] = axis
        if config.get("sub_group_by") == axis:
            config.pop("sub_group_by")
    mode = str(subtasks or "").strip().lower()
    if mode:
        if mode not in SUBTASK_MODES:
            return f"subtasks is one of {', '.join(SUBTASK_MODES)}."
        config["subtasks"] = mode
    return config


def _config_card(config: dict[str, Any]) -> dict[str, Any]:
    """The view's settings as the card lines a member reads."""
    shown = config.get("filters") or {}
    lines: dict[str, Any] = {
        "filters": ", ".join(f"{k} {v}" for k, v in shown.items()) or "none (every task)",
        "group by": config.get("group_by") or "status",
    }
    if config.get("subtasks"):
        lines["subtasks"] = config["subtasks"]
    return lines


async def _change_view(
    pid: str,
    node: dict[str, Any],
    vid: str,
    label: str,
    change: tuple[dict[str, Any] | None, str, str] | None,
) -> str:
    """``save_view`` with a view_id: a new name, new settings, or both. The
    card shows each before and after."""
    pid = uuid_of(pid, "project_id")
    vid = uuid_of(vid, "view_id")
    rows = ((await get(f"/projects/nodes/{pid}/views")) or {}).get("rows") or []
    row = next((r for r in rows if str(r.get("id")) == vid), None)
    if row is None:
        return f"{data(node.get('name'))} has no view with that id. views lists them."
    if not label and change is None:
        return "Nothing to change. Pass a new name, filters, group_by or subtasks."
    body: dict[str, Any] = {}
    card: dict[str, Any] = {"project": data(node.get("name"))}
    before: dict[str, Any] = {}
    if label:
        body["name"] = card["name"] = label
        before["name"] = row.get("name")
    if change is not None:
        config = _view_config(*change, row.get("config") or {})
        if isinstance(config, str):
            return config
        body["config"] = config
        card.update(_config_card(config))
        before.update(_config_card(row.get("config") or {}))
    if not await _confirm(
        title="Change this view?" if change is not None else "Rename this view?",
        detail=f"{data(row.get('name'))} in {data(node.get('name'))}",
        context=_fields_block(card, before=before),
    ):
        return _not_confirmed()
    await patch(f"/projects/views/{vid}", body)
    return f"Saved view {data(label or row.get('name'))}.\n  view_id: {vid}"


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def save_view(
    project_id: str,
    name: str = "",
    view_type: str = "list",
    view_id: str = "",
    filters: str = "",
    group_by: str = "",
    subtasks: str = "",
) -> str:
    """Save a view on a project (name and type: list or board), or change
    one (pass view_id, and a new name or new settings). filters is a JSON
    object in list_tasks's words: query, status_category (one), assignee
    (one person), unassigned, overdue, watching, archived (true or false) and
    tags (comma-separated), for example {"overdue": true, "assignee": "Priya"}.
    A changed view takes the new filters as a whole. group_by is status,
    category, assignee, project, importance, tag, milestone or none. subtasks is
    nested, separate or hidden. The app opens the view with the same filters.
    The card names the project. delete_view is the guarded undo."""
    pid, node = await _node(project_id)
    label = str(name or "").strip()
    kind = str(view_type or "list").strip().lower()
    if kind not in VIEW_TYPES:
        return f"view_type is {' or '.join(VIEW_TYPES)}."
    wanted: dict[str, Any] | None = None
    if str(filters or "").strip():
        found = await _view_filters(filters)
        if isinstance(found, str):
            return found
        wanted = found
    configured = wanted is not None or bool(str(group_by or "").strip()) or bool(
        str(subtasks or "").strip()
    )
    if view_id.strip():
        change = (wanted, group_by, subtasks) if configured else None
        return await _change_view(pid, node, uuid_of(view_id, "view_id"), label, change)
    if not label:
        return "A view needs a name."
    payload: dict[str, Any] = {"name": label, "view_type": kind}
    if configured:
        config = _view_config(wanted, group_by, subtasks, {})
        if isinstance(config, str):
            return config
        payload["config"] = config
    shown = {k: v for k, v in payload.items() if k != "config"}
    if configured:
        shown.update(_config_card(payload["config"]))
    if not await _confirm(
        title="Save this view?",
        detail=f"{data(label)} in {data(node.get('name'))}",
        context=_fields_block({**shown, "project": data(node.get("name"))}),
    ):
        return _not_confirmed()
    row = await post(f"/projects/nodes/{pid}/views", payload)
    return f"Saved view {data(row.get('name') or label)} [{kind}] in {data(node.get('name'))}.\n  view_id: {row.get('id')}"


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
@takes_priority
async def capture_intake(
    title: str,
    project_id: str = "",
    description: str = "",
    due: str = "",
    priority: str = "",
    important: str = "",
    leveraged: str = "",
    importance: Removed = None,
    source: str = "",
    source_ref: str = "",
) -> str:
    """Capture a task into a project's intake queue for someone to triage,
    rather than straight onto its board. project_id empty captures into
    the member's own personal project, when they have one. The card shows
    the title, the priority and where it lands. Omit every priority argument
    to leave the task unjudged. source says where the capture came from, such
    as email, and source_ref is the reference there, such as the message id.
    For a mail, the card then says that the text leaves the mailbox."""
    label = str(title or "").strip()
    if not label:
        return "A task needs a title."
    # H-196: `IntakeIn` takes `leveraged`, and writes it the way create does.
    flags = priority_fields(
        priority=priority, important=important, leveraged=leveraged, importance=importance
    )
    if isinstance(flags, str):
        return flags
    payload: dict[str, Any] = {"title": label}
    if project_id.strip():
        pid, node = await _node(project_id)
        stop = await space_refusal(pid, node)
        if stop:
            return stop
        payload["project_id"] = pid
        where = data(node.get("name"))
    else:
        # The route refuses a capture with no project (intake.py, 422).
        # The member's own project is the one default the app has, and it
        # exists once they have captured anything (`/my/project`).
        try:
            mine = (await get("/projects/my/project")) or {}
        except GatewayRefusal:
            mine = {}
        if not mine.get("id"):
            return (
                "Intake needs a project, and you have no personal project yet. "
                "projects_tree lists the projects; create_personal_task makes yours."
            )
        payload["project_id"] = uuid_of(str(mine.get("id")), "project_id")
        where = f"{data(mine.get('name'))} (your personal project)"
    if description.strip():
        payload["description"] = description.strip()
    if due.strip():
        if len(due.strip()) != 10:
            return "due is a date, YYYY-MM-DD."
        payload["due_at"] = due.strip()
    payload.update(flags)
    # WS-46 P9 (G11): the route keeps both words on the capture. They are
    # free text there, so the card shows them whole.
    card: dict[str, Any] = {}
    origin = source.strip()[:80]
    reference = source_ref.strip()[:200]
    held = await _held_chat()
    if origin:
        payload["source"] = origin
    if held or origin.lower() == "email":
        # RX-1: a held chat says it from the server's answer, because a steered
        # model would leave out `source`.
        card["mailbox"] = mailbox_line(where)
    if held:
        card.update(await _access_lines(str(payload["project_id"])))
    if reference:
        payload["source_ref"] = reference
    if not await _confirm(
        title="Capture this into intake?",
        detail=f"{data(label)} → {where}",
        context=_fields_block(
            {
                **card,
                **_priority_card(payload),
                "lands in": f"the intake queue of {where}",
            }
        ),
    ):
        return _not_confirmed()
    result = (await post("/projects/intake", payload)) or {}
    task = result.get("task") or {}
    return "\n".join(
        [
            f"Captured into the intake queue of {where}:",
            *_task_line(task),
            *level_note(priority, task),
        ]
    )


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def triage_intake(
    task_id: str, action: str, status: str = "", duplicate_of: str = "", until: str = ""
) -> str:
    """Decide one intake task. action is accept (onto the board, in status
    by NAME or the default lane), decline (archives it; unarchive_task
    restores), duplicate (of duplicate_of; archives it), undo_duplicate
    (task_id from its receipt or the member), or snooze (until
    YYYY-MM-DD)."""
    verb = str(action or "").strip().lower()
    if verb not in INTAKE_ACTIONS:
        return f"action is one of {', '.join(INTAKE_ACTIONS)}."
    tid, task = await _task(task_id)
    body: dict[str, Any] = {}
    card: dict[str, Any] = {
        "task": f"#{task.get('task_number')} {data(task.get('title'))}",
        "decision": verb,
    }
    if verb == "accept" and status.strip():
        row = await _resolve_status(str(task.get("project_id")), status)
        body["status_id"] = str(row.get("id"))
        card["status"] = data(row.get("name"))
    elif verb == "accept":
        card["status"] = "the project's first lane"
    elif verb == "duplicate":
        if not duplicate_of.strip():
            return "duplicate needs duplicate_of, the task it repeats."
        oid, other = await _task(duplicate_of)
        body["duplicate_of_task_id"] = oid
        card["duplicate of"] = f"#{other.get('task_number')} {data(other.get('title'))}"
        card["note"] = "marking a duplicate archives this task. undo_duplicate puts it back in the queue"
    elif verb == "snooze":
        when = str(until or "").strip()[:10]
        if len(when) != 10:
            return "snooze needs until, a date YYYY-MM-DD."
        body["until"] = when
        card["until"] = when
    elif verb == "undo_duplicate":
        card["note"] = (
            "the task returns to the queue. A duplicate link goes only when an "
            "attach wrote it. Any other link stays"
        )
    else:
        card["note"] = "declining archives the task. Restore it from the archive to undo"
    titles = {
        "accept": "Accept this task onto the board?",
        "decline": "Decline this task?",
        "duplicate": "Mark this task a duplicate?",
        "snooze": "Snooze this task?",
        "undo_duplicate": "Undo the duplicate ruling?",
    }
    if not await _confirm(title=titles[verb], detail=card["task"], context=_fields_block(card)):
        return _not_confirmed()
    # One literal path per verb: a path segment is an id from `uuid_of` or a
    # literal, never a value (the writes' path fence).
    paths = {
        "accept": f"/projects/intake/{tid}/accept",
        "decline": f"/projects/intake/{tid}/decline",
        "duplicate": f"/projects/intake/{tid}/duplicate",
        "snooze": f"/projects/intake/{tid}/snooze",
        "undo_duplicate": f"/projects/intake/{tid}/undo-duplicate",
    }
    row = (await post(paths[verb], body)) or {}
    merged = {**task, **(row.get("task") if isinstance(row.get("task"), dict) else row or {})}
    head = [f"Intake: {verb}."]
    if verb == "undo_duplicate":
        head.append(_undo_link_line(row))
    return "\n".join([*head, *_task_line(merged)])


# ── SF-5b: the triage verdict in chat (software_factory.md §3.5) ────────────

#: The longest wait for the verdict of one item, in seconds. A job computes the
#: verdict after the capture, so ``check_known_bug`` reads it again and again.
VERDICT_WAIT_SECONDS = 45.0
#: The pause between two reads of the verdict, in seconds.
VERDICT_POLL_SECONDS = 3.0
#: The answer when no verdict comes back. The route answers the same empty
#: list for each cause (the flag, no job yet, a hidden row), so it names none.
NO_VERDICT = "No verdict is available yet."
#: The three words of a verdict, as the route sends them.
VERDICT_WORDS = {"duplicate_of": "duplicate of", "related_to": "related to", "new": "new"}
#: The verdict row of the card. The card names the known bug in its own row.
CARD_VERDICT_WORDS = {"duplicate_of": "duplicate", "new": "new bug"}


async def _sleep(seconds: float) -> None:
    """The pause between two reads. A test replaces it, so no test waits."""
    await asyncio.sleep(seconds)


def _verdict_line(row: dict[str, Any]) -> str:
    """One verdict as one line: ids, the verdict word and the fenced reason."""
    word = VERDICT_WORDS.get(str(row.get("verdict") or ""), "unknown")
    parts = [f"task {row.get('task_id')}: {word}"]
    if row.get("target_task_id"):
        parts[0] += f" {row.get('target_task_id')}"
    if row.get("reason"):
        parts.append(f"reason {data(row.get('reason'))}")
    suggested = row.get("suggested") or {}
    if suggested.get("project_id"):
        parts.append(f"suggested project {suggested.get('project_id')}")
    if suggested.get("epic_id"):
        parts.append(milestone_words("suggested epic ") + str(suggested.get('epic_id')))
    if suggested.get("rung") is not None:
        parts.append(f"suggested rung {suggested.get('rung')}")
    return "- " + " · ".join(parts)


@_annotate(read_only=True, idempotent=True, open_world=False)
async def triage_verdict(project_id: str = "", task_id: str = "", offset: int = 0) -> str:
    """The stored triage verdicts of the intake queue: duplicate of a known
    task, related to a task, or new. project_id narrows it to a project.
    task_id reads the verdict of one intake item. The verdicts are of 50 queue
    items a page: offset reads the next. check_known_bug acts on a verdict."""
    start, size = _page(offset)
    params: dict[str, Any] = {"page": start // size + 1, "page_size": size}
    if project_id.strip():
        params["project_id"] = uuid_of(project_id, "project_id")
    if task_id.strip():
        params["task_id"] = uuid_of(task_id, "task_id")
    rows = ((await get("/projects/intake/verdicts", params)) or {}).get("rows") or []
    if not rows:
        return NO_VERDICT
    out = [f"Triage verdicts ({len(rows)}):", *(_verdict_line(r) for r in rows)]
    if "task_id" not in params:
        out.append(f"These are the verdicts of the queue items from {start + 1} to "
                   f"{start + size}. offset={start + size} reads the next items.")
    return "\n".join(out)


async def _verdict_of(tid: str) -> tuple[dict[str, Any] | None, bool]:
    """``(verdict, waiting)`` of the item *tid*. The last row of the item
    wins, as on the Triage rail. ``waiting`` is False when the route says no
    verdict can still come. A missing key counts as True, for an old gateway
    during a deploy."""
    payload = (await get("/projects/intake/verdicts", {"task_id": tid})) or {}
    found = None
    for row in payload.get("rows") or []:
        if str(row.get("task_id") or "").lower() == tid.lower():
            found = row
    return found, payload.get("waiting", True) is not False


async def _await_verdict(tid: str) -> dict[str, Any] | None:
    """The verdict of *tid*, read again and again for at most
    :data:`VERDICT_WAIT_SECONDS`. None when no verdict comes in that time, or
    at once when the route says that no verdict can come. A refusal of the
    gateway is not caught, so it reaches the member."""

    async def poll() -> dict[str, Any] | None:
        tries = max(1, int(VERDICT_WAIT_SECONDS // max(VERDICT_POLL_SECONDS, 0.001)))
        for n in range(tries + 1):
            found, waiting = await _verdict_of(tid)
            if found is not None:
                return found
            if not waiting:
                return None
            if n < tries:
                await _sleep(VERDICT_POLL_SECONDS)
        return None

    try:
        return await asyncio.wait_for(poll(), timeout=VERDICT_WAIT_SECONDS)
    except TimeoutError:
        return None


async def _readable_task(task_id: str) -> tuple[str, dict[str, Any]] | None:
    """``(id, row)`` of a task the member can open, or None. A target the
    member cannot open hides the verdict, as on the Triage rail (D12)."""
    try:
        return await _task(task_id)
    except GatewayRefusal:
        return None


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def check_known_bug(task_id: str) -> str:
    """Is this intake item a known bug? Reads the stored verdict of the item
    (wait up to 45 seconds after capture_intake), then shows one card. A
    duplicate: Approve attaches the item to the known bug. A new bug: Approve
    accepts it into the default lane. A related task shows no card. Reject
    writes nothing. task_id is the intake item, from capture_intake."""
    tid = uuid_of(task_id, "task_id")
    verdict = await _await_verdict(tid)
    if verdict is None:
        return NO_VERDICT
    word = str(verdict.get("verdict") or "")
    target_id = str(verdict.get("target_task_id") or "")
    if word not in VERDICT_WORDS or target_id.lower() == tid.lower():
        return NO_VERDICT
    if word in ("duplicate_of", "related_to"):
        if not target_id:
            return NO_VERDICT
        target = await _readable_task(target_id)
        if target is None:
            return NO_VERDICT
        oid, other = target
    if word == "related_to":
        # §3.4 rule 21: a related task is a suggestion, with no Accept and no card.
        return "\n".join([
            f"Verdict: related to #{other.get('task_number')} {data(other.get('title'))} "
            f"(task_id {oid}).",
            "A related task is a suggestion. Open it, then rule on this item with "
            "triage_intake.",
        ])
    _, item = await _task(tid)
    named = f"#{item.get('task_number')} {data(item.get('title'))}"
    card: dict[str, Any] = {"task": named, "verdict": CARD_VERDICT_WORDS[word]}
    if verdict.get("reason"):
        card["reason"] = data(verdict.get("reason"))
    if word == "duplicate_of":
        card["duplicate of"] = f"#{other.get('task_number')} {data(other.get('title'))}"
        card["if you approve"] = (
            "mark this item a duplicate of the known bug, archive it, and attach it "
            "as a report. An undo puts it back in the queue"
        )
        title = "Attach this report to the known bug?"
        path = f"/projects/intake/{tid}/duplicate"
        body: dict[str, Any] = {"duplicate_of_task_id": oid, "attach": True}
    else:
        card["if you approve"] = "accept this item onto the board, in the default lane of its project"
        title = "Accept this item as a new bug?"
        path = f"/projects/intake/{tid}/accept"
        body = {}
    if await _held_chat():
        # RX-1: the item can hold the text of a mail, as in capture_intake.
        pid, node = await _node(str(item.get("project_id")))
        card["mailbox"] = mailbox_line(data(node.get("name")))
        card.update(await _access_lines(pid))
    card["if you reject"] = "nothing is written. The item stays in the queue"
    if word == "duplicate_of":
        # WS-47 WAC-4: the card names the known bug by number and title. It
        # binds its id, so a Confirm never attaches to another task.
        _bind_card_facts(target=oid)
    if not await _confirm(title=title, detail=named, context=_fields_block(card)):
        return _not_confirmed()
    row = (await post(path, body)) or {}
    merged = {**item, **(row.get("task") if isinstance(row.get("task"), dict) else {})}
    head = "Attached as a report to the known bug." if word == "duplicate_of" else (
        "Accepted onto the board.")
    return "\n".join([head, *_task_line(merged)])


def _undo_link_line(row: dict[str, Any]) -> str:
    """What the undo did to the link. The route says it, so the receipt does too."""
    if row.get("link_removed"):
        return "The duplicate link that the attach wrote is removed."
    if row.get("link_kept"):
        return ("A duplicate link from before the attach stays. It still counts as a report "
                "for each reader who can open this task.")
    return "No link was removed. A duplicate link between the two tasks, if there is one, stays."


@_annotate(read_only=False, destructive=False, idempotent=True, open_world=False, card_write=True)
async def mark_notifications_read(ids: str = "", all_unread: bool = False) -> str:
    """Clear the bell: mark the listed notification ids read
    (comma-separated, from notifications), or every unread one with
    all_unread=true. Idempotent, and only the member's own rows."""
    wanted = [uuid_of(i, "notification_id") for i in _split(ids)]
    if not wanted and not all_unread:
        return "Pass ids, or all_unread=true."
    body: dict[str, Any] = {"all": True} if all_unread else {"ids": wanted}
    if all_unread:
        bell = (
            await get("/projects/notifications", {"unread_only": True, "page": 1, "page_size": 1})
        ) or {}
        unread = int(((bell.get("unread") or {}).get("total")) or 0)
        if not unread:
            return "Nothing is unread."
        what = f"every unread notification ({unread})"
    else:
        what = f"{len(wanted)} notification{'s' if len(wanted) != 1 else ''}"
    if not await _confirm(
        title="Mark as read?",
        detail=what,
        context=_fields_block({"marks read": what, "scope": "your own notifications only"}),
    ):
        return _not_confirmed()
    result = (await post("/projects/notifications/read", body)) or {}
    marked = int(result.get("marked") or 0)
    if not marked:
        return "Nothing was marked; those notifications were not yours or were read already."
    # No row to open. `done:` is the receipt line the card reads for a write
    # that touches no single row (`classifyActionResult`, this tool only).
    return f"Marked {marked} read.\n  done: {marked} marked"


# ── WS-39 LP-1a: the updates of a project, with their health ─────────────────

#: The three values of the health of a project update, and their words. The
#: gateway's ``updates.HEALTH_LABELS`` holds the same, and a test pins them.
UPDATE_HEALTHS: dict[str, str] = {
    "on_track": "On track",
    "at_risk": "At risk",
    "off_track": "Off track",
}

#: The cap of the text, as the gateway's ``updates.MAX_UPDATE_CHARS``.
MAX_UPDATE_CHARS = 20_000

#: What the member reads while PROJECTS_UPDATES_ORGS is off for the organization.
UPDATES_OFF = "Project updates are not on for this organization yet."

#: The default page of ``list_project_updates``, and the route's cap.
UPDATES_PAGE = 5
UPDATES_PAGE_MAX = 50


def _health_key(value: str) -> str | None:
    """``on_track``, ``at_risk`` or ``off_track`` from the member's words, or None."""
    key = "_".join(str(value or "").strip().lower().replace("-", " ").split())
    return key if key in UPDATE_HEALTHS else None


def _not_a_project(node: dict[str, Any]) -> bool:
    """A team space or a folder holds no update. The gateway refuses it too."""
    return is_team_space(node) or str(node.get("kind") or "project") == "folder"


@_annotate(read_only=True, idempotent=True, open_world=False)
async def list_project_updates(project_id: str, limit: int = UPDATES_PAGE, before: str = "") -> str:
    """The updates of a project, newest first. Each has its health (On track,
    At risk or Off track), its text, the member who posted it, the time and
    its update_id. The first line is the newest update. To read older
    updates, pass the update_id of the last line as before.
    post_project_update posts a new update behind a card."""
    pid, node = await _node(project_id)
    params: dict[str, Any] = {"limit": max(1, min(int(limit or UPDATES_PAGE), UPDATES_PAGE_MAX))}
    if str(before or "").strip():
        params["before"] = uuid_of(before, "before")
    try:
        got = (await get(f"/projects/nodes/{pid}/updates", params)) or {}
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 404:
            return UPDATES_OFF
        raise
    rows = got.get("rows") or []
    out = [legend(), f"Updates of {data(node.get('name'))}, newest first ({len(rows)} shown):"]
    for row in rows:
        health = UPDATE_HEALTHS.get(str(row.get("health")), str(row.get("health")))
        out.append(
            f"- {health} · by {data(row.get('author') or '?')} · {row.get('posted_at')}"
            f" · update_id {row.get('id')}"
        )
        out.append(f"  text: {data(str(row.get('body') or '')[:1200])}")
    if got.get("next_before"):
        out.append(f"(older updates exist. Pass before={got['next_before']} to read them)")
    if not rows:
        out.append("(no update yet)")
    return "\n".join(out)


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def post_project_update(project_id: str, health: str, body: str) -> str:
    """Post an update on a project: its health and a short text, in the
    member's own words. health is on_track, at_risk or off_track. The member
    picks it, so ask the member when the words do not say it. The card shows
    the project, the health and the exact text. The newest update shows on
    the project, so a later update takes the place of this one there."""
    wanted = _health_key(health)
    if wanted is None:
        return (
            "health is on_track, at_risk or off_track. Ask the member which one "
            "fits, and post nothing until the member says."
        )
    text_body = str(body or "").strip()
    if not text_body or "\x00" in text_body:
        return "An update needs a text. Ask the member what the update says."
    if len(text_body) > MAX_UPDATE_CHARS:
        return (
            f"The text is {len(text_body)} characters, and an update holds at most "
            f"{MAX_UPDATE_CHARS}. Make it shorter."
        )
    pid, node = await _node(project_id)
    if _not_a_project(node):
        return (
            f"{data(node.get('name'))} is a space or a folder, and it has no project "
            "updates. Ask the member which project inside it the update is for."
        )
    # A filed project takes no new update. Say so before the card, as
    # `writes._file_destinations` does for a task.
    if node.get("archived_at") or node.get("archived"):
        return (
            f"{data(node.get('name'))} is archived, so it takes no new update. "
            "Restore it first, or post on another project."
        )
    # The read before the card: it also says when the feature is off, so the
    # member never answers a card that cannot post.
    try:
        await get(f"/projects/nodes/{pid}/updates", {"limit": 1})
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 404:
            return UPDATES_OFF
        raise
    label = UPDATE_HEALTHS[wanted]
    if not await _confirm(
        title="Post this project update?",
        detail=f"on {data(node.get('name'))}",
        context=_fields_block(
            {"project": data(node.get("name")), "health": label, "body": text_body}
        ),
    ):
        return _not_confirmed()
    row = (await post(f"/projects/nodes/{pid}/updates", {"health": wanted, "body": text_body})) or {}
    return (
        f"Posted the update on {data(node.get('name'))}: {label}"
        f" (update id {row.get('id')}).\n  full_id: {pid}"
    )


# ── WS-39 LOG-1: the history of a project ────────────────────────────────────

#: What the member reads while PROJECTS_HISTORY_ORGS is off for the organization.
HISTORY_OFF = "Project history is not on for this organization yet."

#: The default page of ``project_history``, and the route's cap.
HISTORY_PAGE = 20
HISTORY_PAGE_MAX = 100

#: The ``via`` of a row, as the dialog of the app says it.
HISTORY_VIA: dict[str, str] = {
    "chat": "in chat",
    "agent": "by an agent",
    "import": "by an import",
    "automation": "automatically",
}


def _who(person: Any) -> str:
    """A person of the history: the name, else the left half of the address,
    as the screen says it (``lib/personName.ts``)."""
    found = person if isinstance(person, dict) else {}
    short = str(found.get("address") or "").removeprefix("agent:").split("@")[0]
    return data(found.get("name") or short or "nobody")


@_annotate(read_only=True, idempotent=True, open_world=False)
async def project_history(project_id: str, limit: int = HISTORY_PAGE, before: str = "") -> str:
    """Who created a project, who leads it, and who changed it, newest
    first: its name, lead, state, sharing, moves and archive. For the
    changes of ONE task read task_detail. A move never says from where. To
    read older changes, pass the before value of the last line."""
    pid, node = await _node(project_id)
    params: dict[str, Any] = {"limit": max(1, min(int(limit or HISTORY_PAGE), HISTORY_PAGE_MAX))}
    if str(before or "").strip():
        params["before"] = str(before).strip()
    try:
        got = (await get(f"/projects/nodes/{pid}/history", params)) or {}
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 404:
            return HISTORY_OFF
        raise
    rows = got.get("rows") or []
    lead = f"led by {_who(got['lead'])}" if got.get("lead") else "no lead"
    out = [
        legend(),
        f"History of {data(node.get('name'))}: created by {_who(got.get('created_by'))}"
        f" on {got.get('created_at')}, {lead}. Newest change first ({len(rows)} shown):",
    ]
    for row in rows:
        via = HISTORY_VIA.get(str(row.get("via")))
        out.append(
            f"- {row.get('at')} · {_who(row.get('by'))} · {data(row.get('text') or '')}"
            + (f" · {via}" if via else "")
        )
        for change in row.get("changes") or []:
            old, new = change.get("old"), change.get("new")
            out.append(
                f"  {change.get('label')}: {data(old) if old else 'empty'}"
                f" → {data(new) if new else 'empty'}"
            )
    if got.get("next"):
        out.append(f"(older changes exist. Pass before={got['next']} to read them)")
    if not rows:
        out.append("(no changes yet)")
    return "\n".join(out)


# ── WS-39 LOG-6: deleted work ────────────────────────────────────────────────

#: What the member reads while PROJECTS_DELETED_LOOKUP_ORGS is off.
DELETED_OFF = "The lookup of deleted work is not on for this organization yet."
#: What a member who is no admin reads, and the answer for an id with no row.
DELETED_ADMIN_ONLY = "Only an admin can look up deleted work."
DELETED_NOT_FOUND = (
    "No deleted project or task with this id. A private one is never shown here.")
#: The first words of the route's 404 while the flag is off.
_DELETED_OFF_DETAIL = "The lookup of deleted work is off"


def _through(row: dict[str, Any]) -> str:
    """For whom an agent acted, and the channel when it is not the app."""
    told = f" for {_who(row['on_behalf_of'])}" if row.get("on_behalf_of") else ""
    via = {**HISTORY_VIA, "direct": "directly in the database"}.get(str(row.get("channel")))
    return told + (f" · {via}" if via else "")


@_annotate(read_only=True, idempotent=True, open_world=False)
async def find_deleted_work(
    query: str = "", kind: str = "", by: str = "", since: str = "", until: str = "",
    item_id: str = "", limit: int = HISTORY_PAGE, before: str = "",
) -> str:
    """Find a deleted project or task: who deleted it, when, and how it was.
    Only an admin can read it. query is a part of the name or a number such as
    #12. kind is project or task. by is the email address of the person who
    deleted. since and until are dates in UTC (YYYY-MM-DD), and until is not
    in the range. To read one item with its changes, pass its kind and its item_id. To
    read older rows, pass the before value of the last line. Entries stay for
    one year. Private work is never in it. It restores nothing."""
    wanted = str(kind or "").strip().lower()
    if wanted not in ("", "project", "task"):
        return "kind must be project or task."
    one = str(item_id or "").strip()
    if one and not wanted:
        return "Pass kind (project or task) together with item_id."
    params: dict[str, Any] = {"limit": max(1, min(int(limit or HISTORY_PAGE), HISTORY_PAGE_MAX))}
    if str(before or "").strip():
        params["before"] = str(before).strip()
    if one:
        iid = uuid_of(one)
        path = (f"/projects/deleted/task/{iid}" if wanted == "task"
                else f"/projects/deleted/project/{iid}")
    else:
        path = "/projects/deleted"
        for key, value in (("kind", wanted), ("q", query), ("by", by),
                           ("since", since), ("until", until)):
            if str(value or "").strip():
                params[key] = str(value).strip()
    try:
        got = (await get(path, params)) or {}
    except GatewayRefusal as exc:
        status = getattr(exc, "status", None)
        if status == 403:
            return DELETED_ADMIN_ONLY
        if status == 404:
            return DELETED_OFF if _DELETED_OFF_DETAIL in str(exc) else DELETED_NOT_FOUND
        raise
    out = [legend()]
    if one:
        out += _deleted_item(got)
    else:
        rows = got.get("rows") or []
        out.append(f"Deleted projects and tasks, newest first ({len(rows)} shown):")
        out += [_deleted_line(row) for row in rows] or ["(nothing found)"]
    if got.get("next"):
        out.append(f"(older rows exist. Pass before={got['next']} to read them)")
    return "\n".join(out)


def _deleted_line(row: dict[str, Any]) -> str:
    """One row of the list. Its id opens it."""
    ref = f"{row['ref']} " if row.get("ref") else ""
    where = f" in {data(row['project_name'])}" if row.get("project_name") else ""
    extra = (f" · with {row.get('tasks') or 0} tasks of its own" if row.get("kind") == "project"
             else " · it went with its project" if row.get("deleted_with") else "")
    return (f"- {row.get('kind')} {ref}{data(row.get('name') or '')}{where} · deleted"
            f" {row.get('deleted_at')} by {_who(row.get('deleted_by'))}{_through(row)}{extra}"
            f" · item_id={row.get('id')}")


def _deleted_item(got: dict[str, Any]) -> list[str]:
    out = [_deleted_line(got), "As it was at the delete:"]
    out += [f"  {f.get('label')}: {data(f.get('value') or '')}" for f in got.get("fields") or []]
    out.append("Its changes, newest first:")
    for row in got.get("changes") or []:
        out.append(f"- {row.get('at')} · {_who(row.get('by'))} · {data(row.get('text') or '')}"
                   + _through(row))
        for change in row.get("changes") or []:
            old, new = change.get("old"), change.get("new")
            out.append(f"  {change.get('label')}: {data(old) if old else 'empty'}"
                       f" → {data(new) if new else 'empty'}")
    return out


__all__ = [  # noqa: RUF022 — reads first, then the writes
    "calendar",
    "intake_queue",
    "my_contexts",
    "my_led_projects",
    "notifications",
    "project_access",
    "project_authorities",
    "project_views",
    "watchers",
    "my_decisions",
    "list_project_updates",
    "project_history",
    "find_deleted_work",
    "capture_intake",
    "mark_notifications_read",
    "save_view",
    "triage_intake",
    "post_project_update",
]
