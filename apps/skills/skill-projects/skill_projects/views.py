"""Views — reads that also draw. A timeline, a board, a table, a report card.

Spec: ``project-docs/specs/projects_ai_chat.md`` §3.4, §4.2 (S4).

Every tool here is class A: it reads through the routes the manifest gives
its composite (``manifest.COMPOSITE``) and then emits ONE generative UI
template through ``emit_generative_ui`` (``generative_ui_2.md`` §3), so the
member sees the rows as a card and not as a wall of text. The text the tool
returns is the same facts in the row convention the cards read, so the agent
can reason over them and the transcript keeps them when a card is dismissed.

The template names and their ``data`` shapes live in
``genUITemplates.tsx::TEMPLATE_CATALOG``, mirrored into the
``emit_generative_ui`` docstring. ``tests/unit/test_genui_catalog_lockstep.py``
holds the two equal, and ``genUITemplates.test.ts`` holds the catalog equal
to the registry, so a name emitted here is a name the renderer draws.

Emitting is best-effort: with no active run stream (a test, a batch run) the
emit returns ``ok: False`` and the tool still returns its text.

Every card is INLINE. The Projects rail renders ``AgentChat`` and no side
panel host, so a ``surface: "panel"`` spec is a chip that opens nothing
there (S4 review). The templates scroll inside the card instead.
"""

from __future__ import annotations

import importlib
import json
import re
from typing import Any

from acb_common.paging import paged

from skill_projects.client import GatewayRefusal, data, get, post, request, uuid_of
from skill_projects.milestone_report import FOR_YOU, PLAN_SECTIONS, plan_tables, table_lines
from skill_projects.priority import change_view, level_label
from skill_projects.reads import (
    _MISSING,
    HIDDEN_LINE_SECTIONS,
    _day,
    _dig,
    _hygiene_groups,
    _report_section,
    _status_names,
    _task_line,
    hidden_people_line,
    lane_nodes,
    legend,
    pulse_status_words,
)

try:
    from acb_skills.tool_annotations import annotate as _annotate
except Exception:  # pragma: no cover — platform package absent in isolation

    def _annotate(**_hints):  # type: ignore[misc]
        def _wrap(fn):
            return fn

        return _wrap


#: How many timeline rows a drawn timeline carries. More than the detail
#: read's dozen, because the card scrolls and the text does not.
TIMELINE_CARD_ROWS = 40
#: How many tasks a board or a table draws. The route caps a page at 50.
BOARD_ROWS = 50
#: The board shows OPEN work. The list route hides nothing by default, so the
#: categories are named (a CSV the route splits); done and cancelled stay off.
OPEN_CATEGORIES = "backlog,todo,in_progress,triage"


async def _emit(spec: dict[str, Any]) -> dict[str, Any]:
    """One door to ``emit_generative_ui``, through the module attribute so a
    test can record what was drawn. The package re-exports the FUNCTION
    ``write_artifact`` at top level, which shadows the submodule, so the
    module is imported by name."""
    wa = importlib.import_module("acb_skills.write_artifact")
    try:
        return await wa.emit_generative_ui(json.dumps(spec))
    except Exception as exc:  # pragma: no cover — the emit never raises by contract
        return {"ok": False, "error": str(exc)}


def _template(name: str, payload: dict[str, Any], *, surface: str = "inline") -> dict[str, Any]:
    spec: dict[str, Any] = {"type": "template", "props": {"name": name, "data": payload}}
    if surface != "inline":
        spec["surface"] = surface
    return spec


def _plain(value: Any) -> str:
    """Member text for a card: newlines collapsed, no fence. A card cell is
    not a line the receipt parser reads, so the guillemets would only clutter.

    Only ``None`` is empty. A count of 0 is a fact and prints as "0" (S8
    fix round 4: ``str(value or "")`` blanked "Cancelled 0" and "Spare
    hours 0")."""
    return " ".join(("" if value is None else str(value)).split())


def _change_text(meta: dict[str, Any]) -> tuple[str, str, str]:
    """``(field, before, after)`` from a field-change row's meta."""
    changes = meta.get("changes") or []
    if isinstance(changes, list) and changes:
        first = changes[0] if isinstance(changes[0], dict) else {}
        field, was, now = change_view(
            str(first.get("field") or ""),
            first.get("old_label", first.get("old")),
            first.get("new_label", first.get("new")),
        )
        return field, _plain(was), _plain(now)
    if meta.get("field"):
        field, was, now = change_view(str(meta.get("field")), meta.get("before"), meta.get("after"))
        return field, _plain(was), _plain(now)
    return "", "", ""


# ── The timeline ─────────────────────────────────────────────────────────────


@_annotate(read_only=True, idempotent=True, open_world=False)
async def render_timeline(task_id: str, kind: str = "all") -> str:
    """Draw a task's timeline as a card: every comment, field change,
    assignment and system note, newest first, with who and when. kind is
    all, comments or events. Use it when the member asks what happened on a
    task, or to review a change before revert_activity."""
    tid = uuid_of(task_id, "task_id")
    which = str(kind or "all").strip().lower()
    if which not in ("all", "comments", "events"):
        return "kind is all, comments or events."
    task = await get(f"/projects/tasks/{tid}")
    payload = await get(
        f"/projects/tasks/{tid}/timeline",
        {"kind": which, "page": 1, "page_size": TIMELINE_CARD_ROWS},
    )
    events = (payload or {}).get("rows") or []
    total = int((payload or {}).get("total") or len(events))
    rows: list[dict[str, Any]] = []
    lines = [legend(), *_task_line(task), f"Timeline ({len(events)} of {total}):"]
    for ev in events:
        meta = ev.get("meta") or {}
        field, before, after = _change_text(meta if isinstance(meta, dict) else {})
        row: dict[str, Any] = {
            "id": str(ev.get("id") or ""),
            "at": str(ev.get("created_at") or ""),
            "type": str(ev.get("type") or ""),
            "actor": _plain(ev.get("created_by")),
            "body": _plain(str(ev.get("body") or "")[:400]),
        }
        if field:
            row.update({"field": field, "before": before, "after": after})
        if isinstance(meta, dict) and meta.get("via"):
            # D-PM-36 stamps `chat:projects-assistant`. A member reads "the AI
            # chat", not the identifier (visual review, 2026-09-23).
            via = str(meta.get("via"))
            row["via"] = "the AI chat" if via.startswith("chat:") else via
        rows.append(row)
        line = f"- {_day(ev.get('created_at'))} {ev.get('type')} by {data(ev.get('created_by') or '?')}"
        if ev.get("body"):
            line += f": {data(str(ev.get('body'))[:200])}"
        elif field:
            line += f": {field} {data(before)} → {data(after)}"
        lines.append(f"{line} (activity id {ev.get('id')})")
    await _emit(
        _template(
            "timeline",
            {
                "title": f"#{task.get('task_number')} {_plain(task.get('title'))}",
                "taskId": tid,
                "total": total,
                "rows": rows,
            },
        )
    )
    return "\n".join(lines)


# ── The board and the table ──────────────────────────────────────────────────


def _task_cell(task: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(task.get("id") or ""),
        "number": task.get("task_number"),
        "title": _plain(task.get("title")),
        "assignees": [_plain(a) for a in task.get("assignees") or []],
        "due": _day(task.get("due_at")),
        # D78 (H-173): the card derives the level with `projects/lib/matrix`
        # `taskCell`, the one client rule, from the three stored inputs.
        "due_at": task.get("due_at"),
        "importance": task.get("importance"),
        "leveraged": bool(task.get("leveraged")),
        "done": bool(task.get("completed_at")),
    }


def _list_params(project_id: str, **extra: Any) -> dict[str, Any]:
    params: dict[str, Any] = {"include_subtree": True, "page": 1, "page_size": BOARD_ROWS}
    if project_id:
        params["project_id"] = uuid_of(project_id, "project_id")
    for key, value in extra.items():
        if value not in ("", None, False):
            params[key] = value
    return params


@_annotate(read_only=True, idempotent=True, open_world=False)
async def render_board(project_id: str, assignee: str = "", tags: str = "") -> str:
    """Draw a project's board as a card: one column per status lane, the
    OPEN tasks in each (done and cancelled lanes stay empty), with assignee
    and due date. Up to 50 tasks; the text names the total. assignee and
    tags narrow it the way the app's filters do. Each row opens the task in
    the app."""
    pid = uuid_of(project_id, "project_id")
    node = await get(f"/projects/nodes/{pid}")
    lanes = ((await get(f"/projects/nodes/{pid}/statuses")) or {}).get("rows") or []
    listing = await get(
        "/projects/tasks",
        _list_params(pid, assignees=assignee, tags=tags, status_category=OPEN_CATEGORIES),
    )
    tasks = (listing or {}).get("rows") or []
    total = int((listing or {}).get("total") or len(tasks))
    lane_names = {str(lane.get("id")): str(lane.get("name") or "") for lane in lanes}
    by_status: dict[str, list[dict[str, Any]]] = {}
    for t in tasks:
        by_status.setdefault(str(t.get("status_id")), []).append(t)
    columns = [
        {
            "id": str(lane.get("id")),
            "name": _plain(lane.get("name")),
            "category": lane.get("category"),
            "tasks": [_task_cell(t) for t in by_status.get(str(lane.get("id")), [])],
        }
        for lane in lanes
    ]
    lines = [
        legend(),
        f"Board for {data(node.get('name'))}: {total} tasks, showing {len(tasks)}",
    ]
    for lane in lanes:
        held = by_status.get(str(lane.get("id")), [])
        lines.append(f"{data(lane.get('name'))} ({len(held)}):")
        for t in held:
            lines.extend(_task_line(t, lane_names.get(str(t.get("status_id")), "")))
    await _emit(
        _template(
            "taskBoard",
            {"title": _plain(node.get("name")), "total": total, "columns": columns},
        )
    )
    return "\n".join(lines)


@_annotate(read_only=True, idempotent=True, open_world=False)
async def render_tasks(
    project_id: str = "",
    status_category: str = "",
    assignee: str = "",
    overdue: bool = False,
    tags: str = "",
    query: str = "",
) -> str:
    """Draw a task list as a table card: number, title, status, assignees,
    due, priority level. The same filters as list_tasks. Each row opens the
    task in the app. Use it when the member wants to SEE a list, not read
    one."""
    params = _list_params(
        project_id,
        status_category=status_category,
        assignees=assignee,
        overdue=overdue,
        tags=tags,
        q=query,
    )
    listing = await get("/projects/tasks", params)
    tasks = (listing or {}).get("rows") or []
    total = int((listing or {}).get("total") or len(tasks))
    # A list row carries `status_id` only (`SELECT t.*`); the name lives on
    # the lane. Resolved the way `list_tasks` does (S4 verifier: the Status
    # column was blank for every row).
    names = await _status_names(lane_nodes(tasks))
    rows = [
        {
            "id": str(t.get("id") or ""),
            "cells": [
                f"#{t.get('task_number')}",
                _plain(t.get("title")),
                _plain(names.get(str(t.get("status_id")), "")),
                ", ".join(_plain(a) for a in t.get("assignees") or []) or "unassigned",
                _day(t.get("due_at")),
                level_label(t),
            ],
        }
        for t in tasks
    ]
    lines = [legend(), f"Tasks ({total} total, showing {len(tasks)}):"]
    for t in tasks:
        lines.extend(_task_line(t, names.get(str(t.get("status_id")), "")))
    await _emit(
        _template(
            "dataGrid",
            {
                "title": f"Tasks ({total})",
                "columns": ["#", "Title", "Status", "Assignees", "Due", "Priority"],
                "rows": rows,
                "openBase": "/projects?task=",
            },
        )
    )
    return "\n".join(lines)


# ── The report card ──────────────────────────────────────────────────────────

#: How the report card names each section, its headline numbers and its
#: columns (WS-27bm S8 visual review: the card printed raw keys such as
#: "load open_tasks"). The section titles are the Reports app's own words,
#: from ``RenderedBody`` in ``app/projects/components/ReportsView.tsx``, so
#: the card and the app say the same thing. ``test_projects_agent.py`` reads
#: that file and fails if a title here is not there.
#:
#: Each entry: ``title``, ``stats`` as ``(key, label)`` pairs, ``rows`` as the
#: key of the row list, and ``columns`` as ``(key, label)`` pairs.
#:
#: WS-27bn R3a. A key may be a dotted path into a nested dict, such as
#: ``plan.slip_days``. An entry with ``fields`` and no ``rows`` draws the
#: section itself as a table of one row, because the outlook has no list.
REPORT_CARD_SECTIONS: dict[str, dict[str, Any]] = {
    # EM-13b. Each project on one picture. `plan_tables` draws its two tables.
    "all_projects": {
        "title": "All projects",
        "stats": [("total", "Projects with milestones")],
        "rows": "projects",
        "columns": [
            ("name", "Project"), ("state.word", "State"),
            ("answer", "Where it stands"), ("progress", "Milestones"),
        ],
    },
    # EM-13a. The tiles come from here. `plan_tables` draws its tables, with
    # the answer first (:func:`_card_tables`).
    "milestones": {
        "title": "Milestones",
        "stats": [("total", "Milestones"), ("met", "Met"), ("holds_up.total", "Tasks behind")],
        "rows": "milestones",
        "columns": [
            ("title", "Milestone"), ("state.word", "State"),
            ("due_words", "Date"), ("progress", "Progress"),
        ],
    },
    # EM-13d. How the dates moved. `plan_tables` draws its three tables.
    "date_moves": {
        "title": "How dates moved",
        "stats": [("total", "Milestones"), ("moved", "Moved"), ("moves.total", "Moves")],
        "rows": "milestones",
        "columns": [
            ("title", "Milestone"), ("state.word", "State now"),
            ("due_words", "Date"), ("change", "Change"),
        ],
    },
    # EM-13e. What a client may read. `plan_tables` draws its tables. No tile: a
    # client gets no count.
    "client_update": {
        "title": "Client update", "stats": [], "rows": "next.rows",
        "columns": [("title", "Milestone"), ("when", "When")],
    },
    "finished": {
        "title": "What we finished",
        "stats": [("total_completed", "Finished"), ("total_cancelled", "Cancelled")],
        "rows": "projects",
        "columns": [("name", "Project"), ("completed", "Finished"), ("cancelled", "Cancelled")],
    },
    "throughput": {
        "title": "How long it took",
        "stats": [("median_hours", "Median hours"), ("measured", "Measured")],
    },
    "outlook": {
        "title": "Forecast",
        "stats": [("plan.slip_days", "Slip days"), ("velocity.remaining_tasks", "Tasks left")],
        "fields": [
            ("velocity.verdict", "Forecast"),
            ("plan.planned_finish", "Planned finish"),
            ("velocity.finish_date", "Forecast finish"),
            # WS-27bn RA-6. The forecast by count: the finish above is the
            # 50% date, and this is the 85% date.
            ("velocity.p85_date", "85% finish"),
        ],
    },
    "stuck": {
        "title": "Stuck work",
        "stats": [("overdue_total", "Overdue")],
        "rows": "overdue",
        "columns": [("name", "Project"), ("overdue", "Overdue")],
    },
    # WS-27bn R3d. One row for each card. A status and the help reasons
    # print in words, and a key the row does not carry prints empty.
    "pulse": {
        "title": "Team pulse",
        "stats": [("people_total", "People")],
        "rows": "rows",
        "columns": [
            ("name", "Person"),
            ("status", "Status"),
            ("open_tasks", "Open"),
            ("focus_total", "Focus"),
            ("help_reasons", "Needs help"),
        ],
    },
    # WS-27bn RA-3. The three counts, then one row for each waiting task.
    # `_card_section` joins the three lists into one table, with a kind.
    "waiting": {
        "title": "Waiting on people",
        "stats": [
            ("questions_total", "Questions"),
            ("reviews_total", "Reviews"),
            ("handoffs_total", "Handoffs"),
        ],
        "rows": "questions",
        "columns": [
            ("kind", "Waiting for"),
            ("title", "Task"),
            ("agent", "Agent"),
            ("member", "For"),
            # `_card_section` copies `since` here, so the date cut applies.
            ("since_at", "Since"),
        ],
    },
    # WS-27bn RA-4. The outcomes of 14 days, then one row for each silent
    # run. `_card_section` names the member over the address, as the panel
    # does. The success rate and the long runs are in the text beside it.
    "agent_runs": {
        "title": "Agent runs",
        "stats": [
            ("outcomes.completed", "Completed"),
            ("outcomes.failed", "Failed"),
            ("outcomes.abandoned", "Abandoned"),
            ("outcomes.server_closed", "Closed by Metorite"),
            ("silent_total", "Silent now"),
            ("long_total", "4 hours or more"),
        ],
        "rows": "silent",
        "columns": [
            ("title", "Task"),
            ("agent", "Agent"),
            ("member", "For"),
            # `_card_section` copies `since` here, so the date cut applies.
            ("since_at", "Silent since"),
        ],
    },
    # WS-27bn RA-5. The pull requests and the rework in numbers, then one row
    # for each open agent pull request whose checks fail. `_card_rows` names
    # the member over the address. The summary sits in the text beside it.
    "quality": {
        "title": "Quality",
        "stats": [
            ("prs.merged", "Agent PRs merged"),
            ("prs.closed", "Closed, not merged"),
            ("prs.open", "Open now"),
            ("checks.failing_total", "Failing checks"),
            ("checks.merged_red", "Merged while red"),
            ("rework.reopened.agents.reopened", "Tasks reopened after agents"),
            ("rework.reopened.people.reopened", "Tasks reopened after people"),
            ("rework.reopened.agents.undone", "Agent finishes reopened later"),
            ("rework.reopened.people.undone", "Person finishes reopened later"),
        ],
        "rows": "checks.failing",
        "columns": [
            ("title", "Task"),
            ("agent", "Agent"),
            ("member", "For"),
            ("ref", "Pull request"),
        ],
    },
    # WS-27bn R3c. The four counts, then one row for each named task.
    "hygiene": {
        "title": "Data hygiene",
        "stats": [
            ("by_kind.no_assignee", "No assignee"),
            ("by_kind.no_due_date", "No due date"),
            ("by_kind.no_estimate", "No estimate"),
            ("by_kind.stale_in_progress", "Stale in progress"),
        ],
        "rows": "rows",
        "columns": [
            ("kind", "Missing"),
            ("title", "Task"),
            ("project_name", "Project"),
            ("updated_at", "Last change"),
        ],
    },
    "load": {
        "title": "Open work",
        # WS-27bn RA-6. The open tasks with no assignee and no open run.
        "stats": [("total_tasks", "Open tasks"), ("needs_owner.total", "Need an owner")],
        "rows": "people",
        "columns": [("assignee", "Assignee"), ("open_tasks", "Open"), ("overdue", "Overdue")],
    },
    "capacity": {
        "title": "Who has the hours",
        "stats": [("total_tasks", "Open tasks")],
        "rows": "people",
        "columns": [
            ("name", "Person"),
            ("open_tasks", "Open"),
            ("spare_hours_horizon", "Spare hours"),
        ],
    },
    "conflicts": {
        "title": "Where the plan conflicts",
        "stats": [("total", "Conflicts")],
        "rows": "rows",
        "columns": [("severity", "Severity"), ("sentence", "Conflict")],
    },
    # WS-27bn R3b. One row per at-risk task, with its first helper. The
    # idle people print as a count only: a pickup row names skills.
    "rebalance": {
        "title": "Who could help",
        "stats": [("at_risk_total", "At risk"), ("idle_total", "Idle people")],
        "rows": "at_risk",
        "columns": [
            ("title", "Task"),
            ("holder.name", "Held by"),
            ("due_on", "Due"),
            ("candidates.0.name", "Could help"),
        ],
        # Without the HR grant the section has no rows. The card says why,
        # in the Reports app's words, and draws no zero.
        "hr_hint": "This part shows people's skills and hours, so only admins see it. Ask an admin if you need it.",
    },
}

#: WS-27bn RA-6. A verdict whose §5 word is not its key in plain case.
VERDICT_WORDS: dict[str, str] = {"no_history": "Not enough history"}

#: A value that is an ISO timestamp. The card prints its date only, as the
#: Reports app's `shortDate` does (H-185 item 1).
#:
#: H-186 item 1. A time must follow the `T`. A title such as
#: "2026-10-01T-minus checklist" is not a timestamp, and prints whole.
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")

#: WS-27bn R3c. The endings of a key that holds a date. Only such a key gets
#: the date cut, so a title "2026-10-01T09:30 kickoff" prints whole.
_DATE_KEY_ENDINGS = ("_at", "_on", "_date", "_finish")


def _is_date_key(key: str) -> bool:
    """``updated_at``, ``due_on``, ``plan.planned_finish``: yes. ``title``: no."""
    return key.rsplit(".", 1)[-1].endswith(_DATE_KEY_ENDINGS)


def _human(key: str) -> str:
    """A key the table does not name: ``open_tasks`` → ``Open tasks``."""
    text = str(key).replace("_", " ").strip()
    return text[:1].upper() + text[1:]


def _card_cell(key: str, row: dict[str, Any], numbers: bool = False) -> Any:
    """One cell of a section table. With ``numbers`` (a report, §14.10.9), a
    number stays the route's number. The card prints every cell as text."""
    value = _dig(row, key)
    if value is _MISSING:
        value = None
    if numbers and isinstance(value, int | float) and not isinstance(value, bool):
        return value
    if key.endswith("verdict") and isinstance(value, str):
        # A server word such as ``not_converging`` reads as "Not converging".
        # WS-27bn RA-6: ``no_history`` reads as the §5 word.
        return VERDICT_WORDS.get(value) or _human(value)
    if key in ("assignee", "name") and not value:
        # The Unassigned row carries no person. Say so, as the Reports app does.
        return _plain(row.get("assignee") or "Unassigned")
    if key == "holder.name" and not value:
        # H-186 item 4. A holder with no directory name is still somebody:
        # print the address, as the panel does.
        value = _dig(row, "holder.email")
        if value is _MISSING:
            value = None
    if key == "kind" and isinstance(value, str):
        # WS-27bn R3c. A server word such as ``no_due_date`` reads as
        # "No due date".
        return _human(value)
    if isinstance(value, str) and _is_date_key(key) and _TIMESTAMP.match(value):
        return value[:10]
    return _plain(value)


#: WS-27bn R3d. The words of a help reason, as the Pulse panel says them
#: (`HELP_REASON_LABEL` in `app/projects/lib/pulse.ts`).
HELP_REASON_WORDS: dict[str, str] = {
    "blocked": "Blocked",
    "stale": "Stale",
    "waiting_overdue": "Waiting past its date",
}


def _pulse_cell(key: str, row: dict[str, Any], numbers: bool = False) -> Any:
    """One cell of a pulse card row. A status and a reason print in words."""
    if key == "help_reasons":
        reasons = row.get("help_reasons")
        if not isinstance(reasons, list):
            return ""
        return ", ".join(HELP_REASON_WORDS.get(str(r), _human(str(r))) for r in reasons)
    if key == "status":
        status = row.get("status")
        return pulse_status_words(status) if isinstance(status, str) else ""
    return _card_cell(key, row, numbers)


def _report_card_notes(name: str, section: dict[str, Any]) -> list[str]:
    """The hidden line of a `load`, `capacity` or `conflicts` card (WS-27bn
    R5a), or nothing. The pulse card prints its own line in its table."""
    if name not in HIDDEN_LINE_SECTIONS or name == "pulse":
        return []
    line = hidden_people_line(section)
    return [line] if line else []


#: The most rows a section table of the report card holds.
REPORT_CARD_ROWS = 25


def _card_rows(name: str, rows: Any) -> Any:
    """The rows of a section as its card table reads them.

    WS-27bn RA-4. A row of ``agent_runs`` names the member over the
    address, as the panel shows it, and its ``since`` takes the date cut.
    The rows then go through the one table of :func:`_card_section`, with
    its one cut. Every other section keeps its rows as they are.
    """
    if name not in ("agent_runs", "quality") or not isinstance(rows, list):
        return rows
    if name == "quality":
        return [
            {**r, "member": r.get("member_name") or r.get("member")}
            for r in rows
            if isinstance(r, dict)
        ]
    return [
        {**r, "member": r.get("member_name") or r.get("member"), "since_at": r.get("since")}
        for r in rows
        if isinstance(r, dict)
    ]


def _spec_rows(section: dict[str, Any], spec: dict[str, Any]) -> Any:
    """The list a card spec names. WS-27bn RA-5: a dotted key reads a nested
    list (``checks.failing``), and a key that is absent reads as no list."""
    if not spec.get("rows"):
        return None
    rows = _dig(section, spec["rows"])
    return None if rows is _MISSING else rows


def _card_tables(
    name: str, section: dict[str, Any], table: dict[str, Any] | None, rows_max: int,
) -> list[dict[str, Any]]:
    """The tables of a section: five for the plan (EM-13a), two for all projects
    (EM-13b), three for the look back (EM-13d), the
    parts of the client update (EM-13e), else its one."""
    if name in PLAN_SECTIONS:
        return plan_tables(section, rows_max, name)
    return [table] if table else []


def _card_section(
    name: str, section: dict[str, Any], *, numbers: bool = False,
    rows_max: int = REPORT_CARD_ROWS,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """The tiles and the table one section adds to the card.

    The report of §14.10.9 reads the same tiles and table, so the chat knows
    each section in ONE place. It passes ``numbers`` to keep a number a
    number, and a ``rows_max`` above every list, to cut the rows itself."""
    spec = REPORT_CARD_SECTIONS.get(name)
    title = spec["title"] if spec else _human(name)
    if spec:
        stats = [
            {"label": label, "value": value}
            for key, label in spec["stats"]
            if isinstance(value := _dig(section, key), int | float)
            and not isinstance(value, bool)
        ]
        if spec.get("fields"):
            # WS-27bn R3a. The section is its own one row. A generic
            # fallback skips a nested dict, and would print nothing here.
            rows = [section]
            columns = spec["fields"]
        else:
            rows = _spec_rows(section, spec)
            columns = spec.get("columns") or []
    else:
        stats = [
            {"label": f"{title}: {_human(key)}", "value": section[key]}
            for key in ("total", "count", "open_tasks", "blocked_total")
            if isinstance(section.get(key), int | float) and not isinstance(section.get(key), bool)
        ]
        rows = section.get("rows") or section.get("people") or section.get("projects")
        columns = []
        if isinstance(rows, list) and rows and isinstance(rows[0], dict):
            columns = [
                (k, _human(k)) for k in rows[0] if not isinstance(rows[0][k], dict | list)
            ][:6]
    table = None
    if spec and spec.get("hr_hint") and section.get("hr_visible") is False:
        # WS-27bn R3b. No rows to draw, and no zero to show. One line says why.
        return stats, {
            "title": title,
            "columns": ["Note"],
            "rows": [{"cells": [spec["hr_hint"]]}],
        }
    if name == "pulse" and columns:
        # WS-27bn R3d. One row for each card, then the E5 line when the
        # report hides the cards of other people from this reader.
        cells = [
            {"cells": [_pulse_cell(key, r, numbers) for key, _ in columns]}
            for r in (rows if isinstance(rows, list) else [])[:rows_max]
            if isinstance(r, dict)
        ]
        if line := hidden_people_line(section):
            cells.append({"cells": [line, *[""] * (len(columns) - 1)]})
        if not cells:
            return stats, None
        return stats, {
            "title": title,
            "columns": [label for _, label in columns],
            "rows": cells,
        }
    if name == "waiting" and columns:
        # WS-27bn RA-3. The three lists in one table, in the panel's order,
        # each row with the kind of wait. The member name wins over the
        # address, as the panel shows it.
        joined = [
            {**r, "kind": kind, "member": r.get("member_name") or r.get("member"),
             "since_at": r.get("since")}
            for key, kind in (("questions", "An answer"), ("reviews", "A review"),
                              ("handoffs", "A handoff"))
            for r in section.get(key) or []
            if isinstance(r, dict)
        ]
        if not joined:
            return stats, None
        return stats, {
            "title": title,
            "columns": [label for _, label in columns],
            "rows": [
                {"cells": [_card_cell(key, r, numbers) for key, _ in columns]}
                for r in joined[:rows_max]
            ],
        }
    if name == "hygiene" and isinstance(rows, list) and rows and columns:
        # WS-27bn R3c. Five rows of each kind, then a count of the rest. The
        # rows come sorted by kind, so one cap of 25 hid the later kinds.
        cells: list[dict[str, Any]] = []
        for kind, shown, more in _hygiene_groups(section, rows):
            cells.extend(
                {"cells": [_card_cell(key, r, numbers) for key, _ in columns]} for r in shown
            )
            if more > 0:
                blank = [""] * (len(columns) - 2)
                cells.append({"cells": [_human(kind), f"…and {more} more", *blank]})
        return stats, {
            "title": title,
            "columns": [label for _, label in columns],
            "rows": cells,
        }
    rows = _card_rows(name, rows)
    notes = _report_card_notes(name, section)
    if isinstance(rows, list) and rows and isinstance(rows[0], dict) and columns:
        table = {
            "title": title,
            "columns": [label for _, label in columns],
            "rows": [
                {"cells": [_card_cell(key, r, numbers) for key, _ in columns]}
                for r in rows[:rows_max]
                if isinstance(r, dict)
            ] + [
                # WS-27bn R5a. The rows this reader cannot see.
                {"cells": [note, *[""] * (len(columns) - 1)]} for note in notes
            ],
        }
    elif notes:
        table = {
            "title": title,
            "columns": ["Note"],
            "rows": [{"cells": [note]} for note in notes],
        }
    return stats, table


# ── A rendered report as a kept report (B3, §14.10.9) ────────────────────────

#: The chart a kept report draws for a section with a ranking or a series:
#: ``(rows key, label key, value key, chart type, title)``. The card draws no
#: chart, so this is the one place a section gets one. Every other figure of
#: a section comes from :func:`_card_section`, the card's own reading.
REPORT_CHARTS: dict[str, tuple[str, str, str, str, str]] = {
    "finished": ("projects", "name", "completed", "bar", "Tasks finished by project"),
    "throughput": ("series", "week_start", "completed", "line", "Tasks finished each week"),
    "load": ("people", "assignee", "open_tasks", "bar", "Open tasks by person"),
    "stuck": ("overdue", "name", "overdue", "bar", "Overdue tasks by project"),
}
#: A bar chart holds 12 bars and a line chart 60 points (``whatsapp_render``).
REPORT_CHART_BARS = 12
REPORT_CHART_POINTS = 60
#: A table visual of a project report shows 20 rows, the rows of one table
#: image (``whatsapp_render.MAX_ROWS``). The card takes more since CAPS-4.
REPORT_ROWS = 20
#: A report holds 12 visuals, and the KPI tiles count as one (``documents``).
REPORT_VISUALS = 12
#: The KPI tiles of a report, as on the card.
REPORT_KPIS = 8
#: Above every list a section sends, so the report cuts the rows itself.
_ALL_ROWS = 10_000


def _figure(value: Any) -> str:
    """A number as the route gave it: 12, 30.5. Never "12.0"."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _report_chart(name: str, section: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """The chart of one section, and a note when the chart shows only part.

    Each value is the route's number. A row with no number means no chart,
    so the chart never drops a row in silence."""
    spec = REPORT_CHARTS.get(name)
    rows = section.get(spec[0]) if spec else None
    if not spec or not isinstance(rows, list) or not rows:
        return None, ""
    _, label_key, value_key, kind, title = spec
    points: list[tuple[str, int | float]] = []
    for row in rows:
        value = row.get(value_key) if isinstance(row, dict) else None
        if not isinstance(value, int | float) or isinstance(value, bool):
            return None, ""
        label = (_day(row.get(label_key)) if label_key == "week_start"
                 else str(_card_cell(label_key, row)))
        points.append((label, value))
    if kind == "line" and len(points) < 2:
        kind = "bar"
    most = REPORT_CHART_POINTS if kind == "line" else REPORT_CHART_BARS
    shown = paged(points, 0, most, default=most, maximum=most).items
    note = (f"The chart shows the first {len(shown)} of {len(points)} rows."
            if len(points) > len(shown) else "")
    return {"kind": "chart", "type": kind, "title": title,
            "labels": [label for label, _ in shown],
            "values": [value for _, value in shown]}, note


#: The line of a table that the visual cap of a report leaves out.
REPORT_TABLE_LEFT_OUT = (f"This report holds at most {REPORT_VISUALS} visuals, "
                         "so this table is left out.")


def _sentence(text: str) -> str:
    """*text* with one full stop at its end, never two."""
    text = text.rstrip()
    return text if text.endswith((".", "!", "?")) else f"{text}."


def _report_table(
    name: str, section: dict[str, Any], table: dict[str, Any] | None,
) -> tuple[dict[str, Any] | None, list[str], str]:
    """The card's table of one section as a table visual, its notes, and the
    line that says when the table shows only part of the rows.

    A note row of the card (the hidden-people line, the HR hint, a line of a
    plan section) becomes a
    line of text, because each is code's own words. Every other cell stays a
    cell: a project name, a task title or a sentence that a member wrote is
    text in a cell, so no markdown-lite check reads it."""
    if not table:
        return None, [], ""
    known = set(_report_card_notes(name, section))
    if name in PLAN_SECTIONS:
        known.update(table_lines(section))
    if name == "pulse" and (line := hidden_people_line(section)):
        known.add(line)
    hint = (REPORT_CARD_SECTIONS.get(name) or {}).get("hr_hint")
    if hint:
        known.add(hint)
    rows: list[list[Any]] = []
    notes: list[str] = []
    for row in table.get("rows") or []:
        cells = list(row.get("cells") or []) if isinstance(row, dict) else []
        if cells and cells[0] in known and all(c == "" for c in cells[1:]):
            notes.append(_sentence(str(cells[0])))
        elif cells:
            rows.append(cells)
    if not rows:
        return None, notes, ""
    shown = paged(rows, 0, REPORT_ROWS, default=REPORT_ROWS, maximum=REPORT_ROWS).items
    cut = (f"The table shows {len(shown)} of {len(rows)} rows. "
           "The Reports app shows them all." if len(rows) > len(shown) else "")
    return {"kind": "table", "title": str(table.get("title") or "")[:80],
            "columns": list(table.get("columns") or []), "rows": shown}, notes, cut


def _cap_visuals(parts: list[dict[str, Any]], budget: int) -> None:
    """Keep at most *budget* visuals: drop the charts first, from the end,
    then the tables. A dropped visual loses its cut line, and a dropped table
    says why it is not there. The notes of the part (the hidden-people line,
    the HR hint) stay."""
    for drop_charts in (True, False):
        for part in reversed(parts):
            if sum(1 for p in parts if p.get("visual")) <= budget:
                return
            if part.get("visual") and bool(part.get("chart")) == drop_charts:
                part["visual"] = None
                part["cut"] = "" if drop_charts else REPORT_TABLE_LEFT_OUT


def _report_part(part: dict[str, Any]) -> dict[str, Any]:
    """One section of the spec: its heading, its text and its visual."""
    out: dict[str, Any] = {}
    if part.get("heading"):
        out["heading"] = part["heading"]
    text = " ".join(t for t in (part.get("facts"), part.get("cut"), part.get("note")) if t)
    if text:
        out["text"] = text
    if part.get("visual"):
        out["visual"] = part["visual"]
    return out


def _report_spec(payload: dict[str, Any]) -> dict[str, Any]:
    """A rendered report as a ``make_report`` spec (``projects_ai_chat.md``
    §14.10.9). Code builds it from the payload of the render route, through
    the card's own reading of each section, so every number is the route's.

    The text fields hold code's words and numbers only. A name or a title
    that a member wrote goes into a table cell or a chart label."""
    report = payload.get("report") or {}
    period = f"{_day(payload.get('period_start'))} to {_day(payload.get('period_end'))}"
    kpis: list[dict[str, Any]] = []
    parts: list[dict[str, Any]] = []
    for name, section in (payload.get("sections") or {}).items():
        if not isinstance(section, dict):
            continue
        name = str(name)
        stats, card_table = _card_section(name, section, numbers=True, rows_max=_ALL_ROWS)
        kpis.extend(stats)
        heading = (REPORT_CARD_SECTIONS.get(name) or {}).get("title") or _human(name)
        facts = " ".join(f"{s['label']}: {_figure(s['value'])}." for s in stats)
        if name in PLAN_SECTIONS:
            # EM-13a. One part for each table, the answer first. The answer
            # holds names, so it stays in a cell.
            for i, one in enumerate(_card_tables(name, section, card_table, _ALL_ROWS)):
                if one["title"] == FOR_YOU:
                    # EM-13e. A kept report is a document that somebody can send.
                    continue
                table, notes, cut = _report_table(name, section, one)
                parts.append({"heading": one["title"], "facts": "" if i else facts,
                              "cut": cut, "note": " ".join(notes), "visual": table})
            continue
        chart, chart_note = _report_chart(name, section)
        table, notes, cut = _report_table(name, section, card_table)
        if chart:
            parts.append({"heading": heading, "facts": facts, "cut": chart_note,
                          "visual": chart, "chart": True})
            if table or notes:
                parts.append({"cut": cut, "note": " ".join(notes), "visual": table})
        else:
            parts.append({"heading": heading, "facts": facts, "cut": cut,
                          "note": " ".join(notes), "visual": table})
    _cap_visuals(parts, REPORT_VISUALS - (1 if kpis else 0))
    sections = [out for part in parts if (out := _report_part(part))]
    if not sections:
        sections = [{"heading": "No data", "text": "This report has no section for this period."}]
    spec: dict[str, Any] = {
        "title": (_plain(report.get("name")) or "Report")[:120],
        "period": period,
        # EM-13e. A client can read this line of a client update.
        "summary": f"This update covers {period}." if "client_update" in (payload.get("sections") or {})
        else f"This report covers {period}. The Reports app computed each number.",
        "sections": sections,
        "sources": [f"Projects Reports, {period}"],
    }
    if kpis:
        spec["kpis"] = paged(kpis, 0, REPORT_KPIS, default=REPORT_KPIS,
                             maximum=REPORT_KPIS).items
    return spec


async def _draw_report(payload: dict[str, Any], rid: str | None,
                       make_report: bool = False) -> str:
    """The one formatter of a rendered report: the text and one card.

    A saved report and the name form (WS-27bn R-final) both call it, so the
    chat prints one report in one way. A preview has no row, so its card
    carries no ``reportId``. With ``make_report`` and a run that holds the
    tool, code makes the kept report from the same payload, and the report
    card replaces the report card of W3 (§14.10.9).
    """
    report = payload.get("report") or {}
    sections = payload.get("sections") or {}
    lines = [
        legend(),
        f"Report {data(report.get('name'))} · {payload.get('period_start')} to "
        f"{payload.get('period_end')}",
    ]
    stats: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    for name, section in sections.items():
        if not isinstance(section, dict):
            continue
        lines.extend(_report_section(str(name), section))
        section_stats, table = _card_section(str(name), section)
        stats.extend(section_stats)
        tables.extend(_card_tables(str(name), section, table, REPORT_CARD_ROWS))
    from acb_skills.reports import by_code

    outcome = await by_code(lambda: _report_spec(payload), make_report,
                            tool="render_report",
                            say="Say in one or two lines what the report shows.")
    lines.extend(outcome.lines)
    if outcome.state == "made":
        return "\n".join(lines)
    card: dict[str, Any] = {
        "title": _plain(report.get("name")),
        "period": f"{payload.get('period_start')} to {payload.get('period_end')}",
        "stats": stats[:8],
        "tables": tables,
    }
    if rid:
        card["reportId"] = rid
    await _emit(_template("reportCard", card))
    return "\n".join(lines)


def _said(value: Any) -> str:
    """A name as a member says it: no case, and ``_`` or ``-`` is a space."""
    return " ".join(str(value or "").replace("_", " ").replace("-", " ").split()).casefold()


def _named(asked: str, entries: list[dict[str, Any]], keys: tuple[str, ...]) -> list[dict[str, Any]]:
    """Each entry that one of ``keys`` names exactly, with no regard to case."""
    want = _said(asked)
    return [e for e in entries if any(_said(e.get(k)) == want for k in keys if e.get(k))]


def _partly_named(asked: str, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each entry whose ``name`` holds every word of ``asked`` as a whole
    word, so "Asha" finds "Asha Rao". Only a fallback, when no entry matches
    exactly. The entries are the reader's own subjects, so this widens
    nothing the reader may see."""
    words = _said(asked).split()
    if not words:
        return []
    return [e for e in entries if set(words) <= set(_said(e.get("name")).split())]


def _choices(head: str, rows: list[str]) -> str:
    """A line that says why, then one row for each choice."""
    return "\n".join([head, *[f"- {r}" for r in rows]])


def _subject_options(asked: str, found: dict[str, Any]) -> list[tuple[dict[str, str], str, str]]:
    """``(subject, label, choice row)`` for each team and person that
    ``asked`` names, from the reader's own subjects list."""
    me = str(found.get("me") or "")
    if not asked.strip() or _said(asked) in ("me", "myself"):
        return [({"kind": "person", "email": me}, me, me)]
    teams = _named(asked, found.get("teams") or [], ("slug", "name"))
    people = _named(asked, found.get("people") or [], ("email", "name"))
    if not teams and not people:
        teams = _partly_named(asked, found.get("teams") or [])
        people = _partly_named(asked, found.get("people") or [])
    return [
        ({"kind": "team", "slug": str(t.get("slug"))}, _plain(t.get("name") or t.get("slug")),
         f"team {_plain(t.get('name'))} ({t.get('slug')})")
        for t in teams
    ] + [
        ({"kind": "person", "email": str(p.get("email"))}, _plain(p.get("name") or p.get("email")),
         f"person {_plain(p.get('name') or p.get('email'))} ({p.get('email')})")
        for p in people
    ]


# read_only=False, idempotent=False (§14.10.9): with make_report=true it
# writes two files and draws a card, as status_report does. Its manifest class
# stays A, because it reaches only reads. CHAT_FILE_WRITERS names it.
@_annotate(read_only=False, idempotent=False, open_world=False)
async def render_report(
    report_id: str = "", template: str = "", subject: str = "", make_report: bool = False,
) -> str:
    """Draw a report as a card: its headline numbers as tiles and each section
    as a table. The Reports app's own SQL computes the numbers now. For a
    report the member keeps, pass make_report=true, only when you hold
    make_report: code then makes the report card and its PDF from the same
    numbers, with no number from you.

    Two forms. Give ``report_id`` to draw a saved report, for "show me the
    weekly report". Give ``template`` and ``subject`` and no ``report_id``
    when the member names a kind of report and a person or a team, and no
    saved report: "team pulse for Design", "1:1 prep for Asha", "my day".
    ``template`` is a template name or key. ``subject`` is a team name, or a
    person's name or address. "My day" needs no subject. The names match
    with no regard to case, and a first name finds a full name. When two
    entries match, this tool lists them,
    and you ask the member which one. The server decides who the member may
    report on. Relay its refusal as it is, and do not try another way."""
    if report_id.strip():
        rid = uuid_of(report_id, "report_id")
        payload = await get(f"/projects/reports/{rid}/render")
        return await _draw_report(payload, rid, make_report)
    if not template.strip():
        raise GatewayRefusal(
            "Name a saved report (report_id from report_list), or a template"
            " and a subject, for example template='team pulse', subject='Design'."
        )
    catalogue = [
        t for t in (await get("/projects/reports/templates")).get("templates") or []
        if isinstance(t, dict) and t.get("available")
    ]
    hits = _named(template, catalogue, ("key", "name"))
    if len(hits) > 1:
        return _choices(
            f"More than one template matches {data(template)}. Ask the member which one:",
            [f"{_plain(t.get('name'))} ({t.get('key')})" for t in hits],
        )
    if not hits:
        return _choices(
            f"No live template matches {data(template)}. The live templates are:",
            [f"{_plain(t.get('name'))} ({t.get('key')})" for t in catalogue],
        )
    picked = hits[0]
    config: dict[str, Any] = {
        "template": picked.get("key"),
        "sections": list(picked.get("sections") or []),
        "weeks": picked.get("weeks"),
        "skip_current_week": picked.get("skip_current_week"),
    }
    name = _plain(picked.get("name"))
    if subject.strip() or picked.get("requires_subject") == "self":
        options = _subject_options(subject, await get("/projects/reports/subjects"))
        if len(options) > 1:
            return _choices(
                f"More than one person or team matches {data(subject)}."
                " Ask the member which one:",
                [row for _, _, row in options],
            )
        if options:
            config["subject"], label = options[0][0], options[0][1]
        else:
            # Not one of the subjects this member may report on (§7.1 rule
            # 1). Send it as it is, so the server says why. Never guess.
            raw = subject.strip().lower()
            config["subject"] = (
                {"kind": "person", "email": raw} if "@" in raw
                else {"kind": "team", "slug": raw.replace(" ", "-")}
            )
            label = subject.strip()
        # The server refuses a name over 120 characters, and a long
        # display name must not turn a valid subject into a 422.
        name = f"{name} · {label}"[:120]
    payload = await post("/projects/reports/preview", {"name": name, "config": config})
    return await _draw_report(payload, None, make_report)


# ── W2 · the status report ───────────────────────────────────────────────────

FLAG_ORDER = ("blocked", "at risk", "on track")


def _flag(child: dict[str, Any], blocked_ids: set[str], overdue_ids: set[str]) -> str:
    """One of three flags per project (spec §3.4 W2).

    Blocked: a task in it has an open blocking link. At risk: it has
    overdue work, or the stuck read names it. On track: neither.
    """
    cid = str(child.get("id") or "")
    if cid in blocked_ids:
        return "blocked"
    if cid in overdue_ids or int(child.get("overdue") or 0) > 0:
        return "at risk"
    return "on track"


#: The most rows of the project table in a status report. A table visual
#: holds 20 rows (``whatsapp_render.MAX_ROWS``).
REPORT_TABLE_ROWS = 20
#: The most blocked tasks a status report lists, in a table of 20 rows.
REPORT_BLOCKED_ROWS = 20


def _status_report_spec(
    scope_name: str,
    summary: dict[str, Any],
    stuck: dict[str, Any],
    flags: list[tuple[dict[str, Any], str]],
    counts: dict[str, int],
    *,
    load_rows: list[list[Any]],
    load_note: str,
    forecast: str,
) -> dict[str, Any]:
    """The W2 status report as a ``make_report`` spec (``projects_ai_chat.md``
    §14.10). Code builds it from the reads of :func:`status_report`, so every
    number in it is the analytics routes' number, never the model's.

    Member text (a task title, a name) goes only into TABLE cells. Both
    renderers draw a cell as text, and make_report's markdown-lite check reads
    model prose, so a title such as "Fix <Button>" or a URL never trips it.
    The text fields hold code's own words and numbers."""
    blocked_rows = stuck.get("blocked") or []
    kpis = [
        {"label": "Open tasks", "value": summary.get("tasks") or 0},
        {"label": "Overdue tasks", "value": summary.get("overdue") or 0},
        {"label": "Blocked by open work", "value": stuck.get("blocked_total") or 0},
        {"label": "Blocked projects", "value": counts["blocked"]},
        {"label": "At risk projects", "value": counts["at risk"]},
        {"label": "On track projects", "value": counts["on track"]},
    ]
    sections: list[dict[str, Any]] = []
    health = {
        "heading": "Project health",
        "text": (
            f"{counts['blocked']} blocked, {counts['at risk']} at risk and "
            f"{counts['on track']} on track. A project is blocked when a task in it "
            "has an open blocking link, and at risk when it has overdue work."
        ),
    }
    shown = [(f.capitalize(), counts[f], tone)
             for f, tone in zip(FLAG_ORDER, ("red", "amber", "green"), strict=True)
             if counts[f]]
    if shown:
        health["visual"] = {
            "kind": "chart", "type": "donut", "title": "Projects by flag",
            "labels": [s[0] for s in shown], "values": [s[1] for s in shown],
            "tones": [s[2] for s in shown],
        }
    sections.append(health)
    if flags:
        ordered = sorted(flags, key=lambda cf: FLAG_ORDER.index(cf[1]))
        page = paged(ordered, 0, REPORT_TABLE_ROWS, default=REPORT_TABLE_ROWS)
        table = {
            "heading": "Projects",
            "visual": {
                "kind": "table", "title": "Each project and its flag",
                "columns": ["Project", "Flag", "Open", "Overdue"],
                "rows": [
                    [_plain(c.get("name")), flag, c.get("tasks") or 0, c.get("overdue") or 0]
                    for c, flag in page.items
                ],
            },
        }
        if page.total > len(page.items):
            table["text"] = (
                f"The table shows {len(page.items)} of {page.total} projects, "
                "the blocked and at-risk ones first."
            )
        sections.append(table)
    if blocked_rows:
        page = paged(blocked_rows, 0, REPORT_BLOCKED_ROWS, default=REPORT_BLOCKED_ROWS)
        blocked: dict[str, Any] = {
            "heading": "Blocked work",
            "visual": {
                "kind": "table", "title": "Tasks blocked by open work",
                "columns": ["Task", "Title", "Due"],
                "rows": [
                    [f"#{r.get('task_number')}", _plain(r.get("title")), _day(r.get("due_at"))]
                    for r in page.items
                ],
            },
        }
        total = stuck.get("blocked_total") or page.total
        if total > len(page.items):
            blocked["text"] = f"The first {len(page.items)} of {total} blocked tasks."
        sections.append(blocked)
    if load_rows:
        sections.append({
            "heading": "Load",
            "text": load_note,
            "visual": {
                "kind": "table", "title": "Open work by person",
                "columns": ["Person", "Open", "Overdue"], "rows": load_rows,
            },
        })
    if forecast:
        sections.append({"heading": "Forecast", "text": forecast})
    return {
        "title": f"Status report · {scope_name[:100]}",
        "summary": (
            f"**{counts['blocked']} blocked**, {counts['at risk']} at risk and "
            f"{counts['on track']} on track. {summary.get('overdue') or 0} of "
            f"{summary.get('tasks') or 0} open tasks are overdue."
        ),
        "kpis": kpis,
        "sections": sections,
        "sources": [
            "Projects analytics: the summary, stuck, load and outlook reads",
        ],
    }


#: What the model does after a status report: the follow-up of W2.
_STATUS_FOLLOW_UP = "Offer to comment on each at-risk task (one class B batch)."
_STATUS_THEN = "Then offer to comment on each at-risk task (one class B batch)."


# read_only=False, idempotent=False (review of #1064): with make_report=true
# it writes two files and draws a card, so an edited turn must not run it
# again unseen (``chat_supersede.is_side_effect_tool``). Its manifest class
# stays A: the class names the Projects routes a tool reaches, and it reaches
# only reads. ``test_projects_chat_coverage.CHAT_FILE_WRITERS`` names it.
@_annotate(read_only=False, idempotent=False, open_world=False)
async def status_report(project_id: str = "", make_report: bool = False) -> str:
    """W2: a status report for a node or the portfolio. Every child project
    gets one flag from the server's reads: blocked (a task with an open
    blocking link), at risk (overdue work, or named by the stuck read), on
    track. Returns the report as Markdown and draws a dashboard card. For a
    report the member keeps, pass make_report=true: code then makes the
    report card and its PDF from these reads, with no number from you. The
    numbers are the analytics routes'; nothing here counts a list."""
    params: dict[str, Any] = {"include_subtree": True}
    scope_name = "the portfolio"
    pid = ""
    if project_id.strip():
        pid = uuid_of(project_id, "project_id")
        params["project_id"] = pid
        summary = await get(f"/projects/nodes/{pid}/summary")
        scope_name = _plain(summary.get("name"))
    else:
        summary = await get("/projects/summary")
    stuck = await get("/projects/analytics/stuck", params)
    load = await get("/projects/analytics/load", params)
    outlook = await get("/projects/analytics/outlook", params)

    blocked_rows = stuck.get("blocked") or []
    blocked_ids = {str(r.get("project_id")) for r in blocked_rows if r.get("project_id")}
    overdue_ids = {
        str(r.get("project_id")) for r in stuck.get("overdue") or [] if int(r.get("overdue") or 0)
    }
    children = list(summary.get("children") or [])
    if not children and pid:
        # A leaf project has no children row. Its own work (`own`, always
        # present on the summary) is the one row the report flags.
        own = summary.get("own") or {}
        children = [
            {
                "id": pid,
                "name": summary.get("name"),
                "tasks": own.get("tasks", summary.get("tasks", 0)),
                "overdue": own.get("overdue", summary.get("overdue", 0)),
            }
        ]
    flags = [(c, _flag(c, blocked_ids, overdue_ids)) for c in children]
    counts = {f: sum(1 for _, flag in flags if flag == f) for f in FLAG_ORDER}
    people = load.get("people") or []
    top = max(people, key=lambda p: int(p.get("open_tasks") or 0), default=None)

    md = [
        f"# Status report · {scope_name}",
        "",
        f"Open tasks: {summary.get('tasks', 0)} · overdue: {summary.get('overdue', 0)} · "
        f"blocked by open work: {stuck.get('blocked_total', 0)}",
        "",
        "| Project | Flag | Open | Overdue |",
        "|---|---|---|---|",
    ]
    for child, flag in sorted(flags, key=lambda cf: FLAG_ORDER.index(cf[1])):
        md.append(
            f"| {_plain(child.get('name'))} | {flag} | {child.get('tasks', 0)} | "
            f"{child.get('overdue', 0)} |"
        )
    if blocked_rows:
        md += ["", "## Blocked", ""]
        for r in blocked_rows[:20]:
            md.append(
                f"- #{r.get('task_number')} {_plain(r.get('title'))} (due {_day(r.get('due_at'))})"
            )
    hidden = hidden_people_line(load, "view")
    load_rows: list[list[Any]] = []
    load_note = ""
    if hidden:
        # WS-27bn R5a. The load rows are only the people this reader may
        # report on. "Most" over those rows is false, so list them and say
        # how many people the view hides.
        shown = [p for p in people if int(p.get("open_tasks") or 0)][:10]
        load_rows = [
            [_plain(p.get("assignee") or "unassigned"), p.get("open_tasks"), p.get("overdue", 0)]
            for p in shown
        ]
        load_note = f"{hidden}."
        md += ["", "## Load", ""]
        md += [f"- {a}: {o} open, {d} overdue." for a, o, d in load_rows]
        md.append(load_note)
    elif top and int(top.get("open_tasks") or 0):
        load_rows = [[_plain(top.get("assignee") or "unassigned"),
                      top.get("open_tasks"), top.get("overdue", 0)]]
        load_note = "The person with the most open work."
        md += [
            "",
            "## Load",
            "",
            f"Most open work: {load_rows[0][0]} with "
            f"{load_rows[0][1]} open, {load_rows[0][2]} overdue.",
        ]
    plan = outlook.get("plan") or {}
    forecast = ""
    if plan.get("planned_finish"):
        forecast = (
            f"Planned finish {_day(plan.get('planned_finish'))} over {plan.get('dated', 0)} dated "
            f"of {plan.get('tasks', 0)} tasks; slip {plan.get('slip_days', 0)} days."
        )
        md += ["", "## Forecast", "", forecast]
    text_lines = [legend(), *md]
    # §14.10 (owner, 2026-10-16): code makes the report from these reads, so
    # the model copies no number. Access is an intersection: the run must hold
    # make_report itself (`reports.by_code`, the one gate, §14.10.9).
    from acb_skills.reports import by_code

    outcome = await by_code(
        lambda: _status_report_spec(
            scope_name, summary, stuck, flags, counts,
            load_rows=load_rows, load_note=load_note, forecast=forecast,
        ),
        make_report, tool="status_report",
        say=f"Say the flags in one or two lines. {_STATUS_THEN}",
    )
    if outcome.state == "made":
        return "\n".join([*text_lines, *outcome.lines])
    # Final review P2: with no report the member still gets the plain status
    # report and its dashboard card.
    text_lines.extend(outcome.lines)
    await _emit(
        _template(
            "statDashboard",
            {
                "title": f"Status · {scope_name}",
                "stats": [
                    {"label": "Blocked", "value": counts["blocked"], "icon": "octagon-alert"},
                    {"label": "At risk", "value": counts["at risk"], "icon": "triangle-alert"},
                    {"label": "On track", "value": counts["on track"], "icon": "circle-check"},
                    {"label": "Overdue tasks", "value": summary.get("overdue", 0)},
                ],
            },
        )
    )
    if outcome.state == "offer":
        text_lines[-1] += f" {_STATUS_THEN}"
    elif outcome.state in ("off", "none"):
        text_lines.append(_STATUS_FOLLOW_UP)
    return "\n".join(text_lines)


# ── The filtered list as a file of the chat (WS-64 OP-6c, D-OP-9) ────────────

#: The columns of an export when the member names none. The route sends only
#: ``#`` and ``Title`` for an empty ``shown_fields``, which is a sheet nobody
#: wants, so the chat asks for the usual set. Each key is one of the route's
#: ``filters.SHOWN_FIELDS``, and ``test_projects_nudge_attach_tools.py`` holds
#: that.
DEFAULT_EXPORT_FIELDS = "status,type,assignees,start_date,due_at,importance,tags,estimate"


def _csv_rows(body: bytes) -> int:
    """The data rows of a CSV body, a header excluded. A cell may span lines."""
    import csv
    import io

    text = body.decode("utf-8-sig", errors="replace")
    return max(0, sum(1 for _ in csv.reader(io.StringIO(text))) - 1)


def _export_stem(resp: Any) -> str:
    """The file name the route chose, without ``.csv``, else a fixed stem."""
    header = ""
    try:
        header = str((getattr(resp, "headers", None) or {}).get("Content-Disposition") or "")
    except AttributeError:
        header = ""
    hit = re.search(r'filename="([A-Za-z0-9._-]{1,80})\.csv"', header)
    return hit.group(1) if hit else "projects-tasks"


# read_only=False, idempotent=False: it writes one file into the chat's
# outputs, never a Projects row. Its manifest class stays A, because it reaches
# only a read. CHAT_FILE_WRITERS names it (OP-6c).
@_annotate(read_only=False, idempotent=False, open_world=False)
async def export_tasks(
    project_id: str = "",
    include_subtree: bool = True,
    status_category: str = "",
    assignee: str = "",
    unassigned: bool = False,
    overdue: bool = False,
    due_before: str = "",
    tags: str = "",
    watching: bool = False,
    include_archived: bool = False,
    query: str = "",
    shown_fields: str = "",
) -> str:
    """Export the tasks that a filter picks as a CSV file in this chat. The
    filters are those of list_tasks: project_id, include_subtree,
    status_category, assignee, unassigned, overdue, due_before, tags,
    watching, include_archived and query. shown_fields is a comma list of
    columns from status, type, source, assignees, start_date, due_at,
    importance, subtasks, blocked, pr, tags, attachments, estimate and
    created_at. Empty shown_fields gives the usual columns. A file card shows
    the file, so name it in words and paste no link. The export is complete or
    refused: above the row limit it exports nothing, and the answer says to
    narrow the filter. Nothing is written to Projects."""
    params: dict[str, Any] = {
        "include_subtree": bool(include_subtree),
        "shown_fields": (shown_fields or "").strip() or DEFAULT_EXPORT_FIELDS,
    }
    if project_id:
        params["project_id"] = uuid_of(project_id, "project_id")
    if status_category:
        params["status_category"] = status_category
    if assignee:
        params["assignees"] = assignee
    if unassigned:
        params["unassigned"] = True
    if overdue:
        params["overdue"] = True
    if due_before:
        params["due_before"] = due_before
    if tags:
        params["tags"] = tags
    if watching:
        params["watching"] = True
    if include_archived:
        params["include_archived"] = True
    term = (query or "").strip()
    if term:
        params["q"] = term
    try:
        resp = await request("GET", "/projects/export/tasks.csv", params=params, timeout=60.0)
    except GatewayRefusal as exc:
        if exc.status == 422 and "export cap" in (exc.detail or ""):
            return (
                f"Nothing was exported. {exc.detail} Ask the member which filter to add, "
                "then export again."
            )
        raise
    body = bytes(resp.content or b"")
    rows = _csv_rows(body)
    # The route's own count, when it sent one; the file is complete by construction.
    header = (getattr(resp, "headers", None) or {}).get("X-Export-Rows")
    if header is not None and str(header).isdigit():
        rows = int(header)
    from acb_skills import documents as docs

    saved = await docs.save_outputs(
        _export_stem(resp), (".csv",), lambda _rels: {".csv": body}, announce=True
    )
    if "error" in saved:
        return f"The tasks were read but the file was not saved: {saved['error']}"
    written = saved["files"][".csv"]
    return (
        f"Exported {rows} task{'' if rows == 1 else 's'} to {written['path']} "
        f"({written['size']} bytes), with the columns {params['shown_fields']}. "
        "A card in the chat shows the file. Name it in words, say in one line what it "
        "holds, and paste no link."
    )


__all__ = [  # noqa: RUF022 — grouped by what they draw
    "render_timeline",
    "render_board",
    "render_tasks",
    "render_report",
    "status_report",
    "export_tasks",
]
