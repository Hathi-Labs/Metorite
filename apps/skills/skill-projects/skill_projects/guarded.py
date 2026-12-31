"""Class C tools — hard to undo. One act, one card, the impact first.

Spec: ``project-docs/specs/projects_ai_chat.md`` §3.3, §5.2 and §10.2.

Three rules bind every tool here, and ``test_projects_agent_writes.py``
holds each one:

1. **One act, one card.** A tool given a list where it takes one id refuses
   before any card (``_many``). A member who wants five projects archived
   answers five cards. ``bulk_update`` and ``merge_tasks`` take a selection
   because the SELECTION is the act the route performs in one transaction;
   both cap it at ``MAX_BATCH`` and name every task on the card.
2. **No pre-approval.** No argument skips the card, and no tool passes
   ``non_interactive_default``. The card is ``writes._confirm``, the one
   door class B uses, so the same source fence covers both files.
3. **The impact comes first.** The card's first line after ``CARD_NOTE`` is
   ``impact: …`` — the counts the route will act on, read BEFORE the write
   wherever a read exists: the summary and the tree for an archive, the
   task list's total for a status, ``/tags/{id}/impact`` for a tag, the
   preview for a status set. Where no read exists (a type's tasks, a field's
   values, a view's positions) the line names the scope and says the receipt
   carries the count the route reports. A card that says "delete X" with no
   size is a signature bought under a misdescription.

Hard delete of a project or a task IS here since 2026-10-22 (owner, over
D-PM-35): ``delete_project`` and ``delete_task``, one act per card. A grant
write IS here since WS-64 OP-6b (D-OP-9, which reverses D-PM-40):
``grant_access`` and ``revoke_access``, one grant per card. The route decides
who may write a grant (D-OP-11). What is deliberately NOT here: a bulk
``delete`` action.
"""

from __future__ import annotations

import contextlib
import json
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from acb_common.card_body import CardWontFit
from acb_common.no_person import NO_PERSON_TEXT, no_person_present

from skill_projects import client as _client
from skill_projects import task_files
from skill_projects.client import (
    GatewayRefusal,
    data,
    delete,
    get,
    patch,
    post,
    post_file,
    uuid_of,
)
from skill_projects.inbox import (
    DECISIONS_OFF,
    TEMPLATES_OFF,
    UPDATE_HEALTHS,
    UPDATES_OFF,
    UPDATES_PAGE_MAX,
    _area_key,
    _clean_area_name,
    _my_area,
    subject_words,
)
from skill_projects.milestone_word import type_word
from skill_projects.priority import (
    Removed,
    card_view,
    level_note,
    priority_fields,
    takes_priority,
)
from skill_projects.reads import (
    DELIVERY_MAY_BE_OFF,
    DELIVERY_OFF,
    DELIVERY_ON,
    REMINDERS,
    SCHEDULE_WORDS,
    _day,
    _names_of,
    _task_line,
    for_the_model,
    is_root,
)
from skill_projects.refusals import REFUSED
from skill_projects.writes import (
    _REOPENING,
    CARD_CONTEXT_LIMIT,
    FORGED_BATCH_ROWS,
    JOINS_KEY,
    MAX_BATCH,
    OVERLAY_ARGUMENTS,
    REPORT_CHANGE_REFUSED,
    AssignRefused,
    _assignee_rows,
    _clears,
    _confirm,
    _date_arg,
    _field_of,
    _fields_block,
    _held_chat,
    _held_param_refusal,
    _int_or_none,
    _join_rows,
    _my_reminder,
    _node,
    _not_confirmed,
    _one_named,
    _org_wide,
    _overlay_values,
    _ref,
    _reminder_card,
    _reminder_gate,
    _reminder_named,
    _reminder_not_found,
    _resolve_assignee,
    _resolve_assignee_name,
    _same_chase,
    _space_of,
    _split,
    _subtask_counts,
    _subtask_receipt,
    _subtasks_phrase,
    _subtasks_wanted,
    _task,
    _vocab,
    _with_line,
    agent_assignee_refusal_as_text,
    ask_about_subtasks,
    owner_refusal,
    question_lines,
    shared_set_line,
    shared_vocab_line,
    status_edit_refusal,
)

try:
    from acb_skills.tool_annotations import annotate as _annotate
except Exception:  # pragma: no cover — platform package absent in isolation

    def _annotate(**_hints):  # type: ignore[misc]
        def _wrap(fn):
            return fn

        return _wrap


CLOSING = ("done", "cancelled")
ONE_ACT = "takes ONE id. A guarded act is one card per row. Ask again for each one."

#: WS-27bn R5d (§9 Q12). The words of the server's 403, in
#: ``reports.DELETE_REFUSED``. A test pins the two as one sentence.
REPORT_DELETE_REFUSED = "Only the author of this report or an admin may delete it."

def delete_refusal(row: dict[str, Any], noun: str, name: Any) -> str:
    """The server's "no" before a delete card, or ``""`` to go on (WS-64 OP-8).

    *row* is ``GET /projects/tasks/{id}`` or ``GET /projects/nodes/{id}``. Its
    ``can_delete`` and ``delete_refusal`` come from ``authority.py``, the rule
    and the 403 words of the delete route (D-OP-12). So the tool quotes the
    server and never decides who may act. Only an explicit ``False`` stops the
    tool. A row without the flag lets the tool go on, and the route decides.
    """
    if row.get("can_delete") is not False:
        return ""
    lines = [
        f"{REFUSED} The server says that this member may not delete the {noun} "
        f"{name}. Nothing was done."
    ]
    said = str(row.get("delete_refusal") or "").strip()
    if said:
        lines.append(f"Gateway said: {data(said)}")
    lines.append(
        "Next: Tell the member what the gateway said. Do not try again, and do "
        "not try another tool for the same act."
    )
    return "\n".join(lines)


#: A product rule, not a permission (owner directive 2026-10-07,
#: ``projects_agent_parity.md`` §16). Since H-205 (2026-10-01) the routes let
#: a member with organization settings permission delete a shared tag, field
#: or type, and merge two shared tags, after the count. The chat has no tool
#: for that count (``GET /projects/vocabulary/{kind}/{id}/impact`` is class X
#: in the manifest), so the chat does not do the act for ANY member, the
#: owner too. The text says where the act lives and names no permission.
def _shared_entry_text(row: dict[str, Any], verb: str) -> str:
    return (
        f"{data(row.get('name'))} is an organization-wide entry. The chat does not "
        f"{verb} a shared entry, for any member. In the app, Projects settings, "
        "Shared vocabulary does it and shows the count first."
    )


def _many(value: str) -> bool:
    """A comma or a newline in a one-row argument is a list. A space is
    not: a status is named, and "In progress" is one status."""
    raw = str(value or "").strip()
    return ("," in raw) or ("\n" in raw)


def _guard_card(impact: str, rest: dict[str, Any]) -> str:
    """The class C card body: the note, then ``impact: …``, then the rest.

    The impact line is the tool's own sentence, so it is not fenced the way
    a member value is. Member values inside it already carry their fence.
    """
    return _fields_block(rest, lead="impact: " + " ".join(impact.split()))


def _open_count(summary: dict[str, Any]) -> int:
    """Open tasks from a summary's ``by_category``, or its total when the
    breakdown is absent. Never a sum of a page (§9.12.7)."""
    by_cat = summary.get("by_category")
    if isinstance(by_cat, dict) and by_cat:
        return sum(int(v or 0) for k, v in by_cat.items() if k not in CLOSING)
    return int(summary.get("tasks") or 0)


def _find_node(rows: list[dict[str, Any]], pid: str) -> dict[str, Any] | None:
    for row in rows:
        if str(row.get("id")) == pid:
            return row
        found = _find_node(row.get("children") or [], pid)
        if found is not None:
            return found
    return None


def _descendants(node: dict[str, Any] | None, *, archived: bool | None = None) -> int:
    """How many projects sit under a node in the tree read.

    ``archived=None`` counts every descendant, ``False`` the live ones and
    ``True`` the filed ones.
    """
    if node is None:
        return 0
    total = 0
    for child in node.get("children") or []:
        is_archived = bool(child.get("archived_at"))
        if archived is None or is_archived == archived:
            total += 1
        total += _descendants(child, archived=archived)
    return total


async def _tree_node(pid: str) -> dict[str, Any] | None:
    tree = (await get("/projects/tree")) or {}
    return _find_node(tree.get("rows") or [], pid)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


#: A title on a many-row card is clipped here, so all fifty rows fit the
#: 4000-character card and the member sees every NAME (S3 review). The
#: clip cuts titles, never rows: a row behind the truncation marker is a
#: row the member never signed.
TITLE_CLIP = 60


def _short_ref(task: dict[str, Any]) -> str:
    title = " ".join(str(task.get("title") or "").split())
    if len(title) > TITLE_CLIP:
        title = title[: TITLE_CLIP - 1] + "…"
    number = task.get("task_number")
    return f"#{number} {data(title)}" if number is not None else data(title)


async def _offer_undo(kind: str, row_id: str, version: Any) -> None:
    """Offer Undo on the receipt of the archive card just approved (WT-6a).

    Only while ``HELD_CLASS_C_ORGS`` holds the org, so the receipt line stays
    dark with the flag. The Undo line reads that flag only, and not
    ``HELD_CARD_WRITES_ORGS``. So it shows in a held chat and in an open chat
    alike. ``ask_tools.publish_card_undo`` sends the row and its
    version on the card's own channel. The browser then calls the unarchive
    route under the member's session, with ``If-Match``. Nothing here writes,
    and no fault of it changes the answer of the tool."""
    try:
        from acb_skills.ask_tools import publish_card_undo
        from acb_skills.egress import held_class_c_on
    except ImportError:  # pragma: no cover — platform package absent in isolation
        return
    if held_class_c_on():
        await publish_card_undo(kind, row_id, None if version is None else str(version))


# ── Projects ─────────────────────────────────────────────────────────────────


# WT-6a: ``card_write`` lets a held chat keep it while HELD_CARD_WRITES_ORGS
# and HELD_CLASS_C_ORGS both hold the org (``egress.HELD_CLASS_C_TOOLS``). The
# Undo line of its receipt is gated on HELD_CLASS_C_ORGS only (``_offer_undo``).
@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False,
           card_write=True)
async def archive_project(project_id: str) -> str:
    """File a project and its whole subtree out of the default surfaces.
    ONE project per call. The card leads with how many projects the archive
    stamps and how many open tasks go out of sight with them. Tasks are not
    touched. unarchive_project restores exactly these rows."""
    if _many(project_id):
        return f"archive_project {ONE_ACT}"
    pid, node = await _node(project_id)
    if node.get("archived_at"):
        return f"{data(node.get('name'))} is already archived."
    summary = (await get(f"/projects/nodes/{pid}/summary")) or {}
    below = _descendants(await _tree_node(pid), archived=False)
    open_tasks = _open_count(summary)
    # Both reads are visibility-filtered and the archive is not: it stamps
    # the whole subtree. So the card says "you can see", and never claims
    # the number is the whole.
    impact = (
        f"{_plural(1 + below, 'project')} you can see archived · "
        f"{_plural(open_tasks, 'open task')} you can see leave the boards, lists and "
        "searches with them; the whole subtree is filed, including any rows you cannot see"
    )
    if not await _confirm(
        title="Archive this project?",
        detail=f"{data(node.get('name'))} · {impact}",
        context=_guard_card(
            impact,
            {
                "project": data(node.get("name")),
                "tasks": "not changed; they follow their project out of view",
                "undo": "restoring it from the archive brings back exactly these rows",
            },
        ),
    ):
        return _not_confirmed()
    result = (await post(f"/projects/nodes/{pid}/archive")) or {}
    if result.get("updated_at"):
        # The stamp that THIS archive wrote on the root row. A read after the
        # archive could see a later archive by another member, and its Undo
        # would then clear that one. No stamp (an older gateway) means no Undo.
        with contextlib.suppress(Exception):
            await _offer_undo("project", pid, result.get("updated_at"))
    return (
        f"Archived {data(node.get('name'))}: {_plural(int(result.get('projects') or 0), 'project')} "
        f"filed, {_plural(int(result.get('open_tasks') or 0), 'open task')} out of view."
        f"\n  project_id: {pid}"
    )


#: Task 6484 (row HP-3a, A3 and A5). The gateway's refusal
#: (``tree.HIDDEN_ARCHIVE_ROOT_REFUSED``), said before the card. It says "not
#: visible to you", as HP-2 does, because ``test_projects_agent_grants.py``
#: allows no new permission claim in a tool. The skill imports no gateway code,
#: and ``test_hidden_parent_flag.py`` pins the rest of the sentence.
HIDDEN_ARCHIVE_REFUSAL = (
    "This was archived together with a space or project that is not visible to you. "
    "Ask a person who can open it to restore it."
)


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def unarchive_project(project_id: str) -> str:
    """Bring an archived project back, with every row its own archive filed.
    ONE project per call. A project filed by an ANCESTOR's archive is refused
    by the route: restore that ancestor instead. The card leads with how many
    archived projects sit in the subtree."""
    if _many(project_id):
        return f"unarchive_project {ONE_ACT}"
    pid, node = await _node(project_id)
    if not node.get("archived_at"):
        return f"{data(node.get('name'))} is not archived."
    if node.get("archived_root_hidden") is True:
        return HIDDEN_ARCHIVE_REFUSAL
    origin = node.get("archived_root_id")
    if origin and str(origin) != pid:
        # The route's 422 (tree.py `unarchive_node`), said before the card.
        return (
            f"{data(node.get('name'))} was filed by an ancestor's archive (project {origin}). "
            "Restore that project instead; restoring this one alone would leave it "
            "visible inside an archived tree."
        )
    filed = _descendants(await _tree_node(pid), archived=True)
    impact = (
        f"up to {_plural(1 + filed, 'project')} restored — this one and the archived rows "
        "under it that its own archive filed"
    )
    if not await _confirm(
        title="Restore this project?",
        detail=f"{data(node.get('name'))} · archived {_day(node.get('archived_at'))}",
        context=_guard_card(
            impact,
            {
                "project": data(node.get("name")),
                "note": "a subproject archived on its own before this stays archived",
            },
        ),
    ):
        return _not_confirmed()
    result = (await post(f"/projects/nodes/{pid}/unarchive")) or {}
    return (
        f"Restored {data(node.get('name'))}: {_plural(int(result.get('projects') or 0), 'project')} "
        f"back on the surface.\n  project_id: {pid}"
    )


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def delete_project(project_id: str) -> str:
    """Delete a project and EVERYTHING under it for good: its subprojects,
    their tasks (archived ones too), comments and grants. ONE project per
    call. There is no undo. The card leads with how many projects and open
    tasks you can see go with it. When the member only wants it out of the
    way, archive_project is the reversible act: offer that first."""
    if _many(project_id):
        return f"delete_project {ONE_ACT}"
    pid, node = await _node(project_id)
    refused = delete_refusal(node, "project", data(node.get("name")))
    if refused:
        return refused
    summary = (await get(f"/projects/nodes/{pid}/summary")) or {}
    below = _descendants(await _tree_node(pid))
    open_tasks = _open_count(summary)
    # Both reads are visibility-filtered and the delete is not: it takes the
    # whole subtree, archived tasks included. So the card says "you can see".
    impact = (
        f"{_plural(1 + below, 'project')} you can see deleted for good · "
        f"{_plural(open_tasks, 'open task')} you can see go with them, with every "
        "archived task, comment and grant below; rows you cannot see go too"
    )
    if not await _confirm(
        title="Delete this project for good?",
        detail=f"{data(node.get('name'))} · {impact}",
        context=_guard_card(
            impact,
            {
                "project": data(node.get("name")),
                "undo": "none; deleting is permanent. Archiving is the reversible way",
            },
        ),
    ):
        return _not_confirmed()
    result = (await delete(f"/projects/nodes/{pid}")) or {}
    gone = result.get("cascaded") or {}
    return (
        f"Deleted {data(node.get('name'))}: {_plural(int(gone.get('projects') or 0), 'project')}, "
        f"{_plural(int(gone.get('tasks') or 0), 'task')} and "
        f"{_plural(int(gone.get('grants') or 0), 'grant')} removed."
        f"\n  project_id: {pid}"
    )


def convert_refusal(row: dict[str, Any], name: Any) -> str:
    """The server's "no" before a convert card, or ``""`` to go on (WS-64 OP-10).

    *row* is ``GET /projects/nodes/{id}``. Its ``can_convert`` and
    ``convert_refusal`` come from ``authority.py``, the rule and the 403
    words of the convert route (D-OP-16). Only an explicit ``False`` stops
    the tool. A row without the flag lets the tool go on, and the route
    decides.
    """
    if row.get("can_convert") is not False:
        return ""
    lines = [
        f"{REFUSED} The server says that this member may not turn the folder "
        f"{name} into a project. Nothing was done."
    ]
    said = str(row.get("convert_refusal") or "").strip()
    if said:
        lines.append(f"Gateway said: {data(said)}")
    lines.append(
        "Next: Tell the member what the gateway said. Do not try again, and do "
        "not try another tool for the same act."
    )
    return "\n".join(lines)


#: How many child names the convert card lists before it says "and N more".
#: The same number as ``CONVERT_LIST_LIMIT`` in the app's
#: ``projects/lib/projectConvert.ts``, and
#: ``test_projects_folder_convert.py`` fails if the two differ.
CONVERT_LIST_LIMIT = 8


def _convert_list(names: list[str]) -> str:
    """The names, capped at :data:`CONVERT_LIST_LIMIT`, as the dialog says them."""
    shown = names[:CONVERT_LIST_LIMIT]
    more = len(names) - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more > 0 else "")


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def convert_folder_to_project(project_id: str) -> str:
    """Turn a folder into a project. ONE folder per call. The projects inside
    the folder become its subprojects. Their tasks, statuses and access do
    not change, and the folder keeps its name, lead and access. The route
    refuses when a project inside has subprojects of its own, and names it.
    The card leads with how many projects become subprojects. A project
    does not turn back into a folder."""
    if _many(project_id):
        return f"convert_folder_to_project {ONE_ACT}"
    pid, node = await _node(project_id)
    name = data(node.get("name"))
    if str(node.get("kind") or "project") != "folder":
        return f"{name} is already a project. Only a folder converts to a project."
    refused = convert_refusal(node, name)
    if refused:
        return refused
    found = await _tree_node(pid)
    kids = list((found or {}).get("children") or [])
    # The tree read is visibility-filtered and the conversion is not: every
    # project inside becomes a subproject. So the card says "you can see".
    impact = (
        f"{name} becomes a project · {_plural(len(kids), 'project')} you can see inside it "
        "become its subprojects; their tasks and statuses do not change"
    )
    rest: dict[str, Any] = {
        "folder": name,
        "subprojects": _convert_list([data(c.get("name")) for c in kids]) or "none",
        "undo": "none; a project does not turn back into a folder",
    }
    if not await _confirm(
        title="Convert this folder to a project?",
        detail=f"{name} · the projects inside it become subprojects",
        context=_guard_card(impact, rest),
    ):
        return _not_confirmed()
    await post(f"/projects/nodes/{pid}/convert", {"to": "project"})
    return (
        f"Converted {name} to a project. The {_plural(len(kids), 'project')} inside it "
        f"are now its subprojects.\n  project_id: {pid}"
    )


#: The most rows one card holds (``acb_skills.ask_tools.MAX_CARD_ROWS``). The
#: task is the first row, so a task with more subtasks than this draws no
#: tick boxes, and the choice is "none" or "all".
DELETE_CARD_ROWS = 100


#: The most ids one delete sends in its query. Same number as the route's
#: ``MAX_QUERY_DELETE_IDS``. More than this and "all" sends a flag instead.
DELETE_QUERY_IDS = 200


def _subtree_order(subs: list[dict[str, Any]], root: str) -> list[dict[str, Any]]:
    """The visible subtasks depth first, each parent before its children.
    A row whose parent the member cannot see counts as a child of the task."""
    ids = {str(r["id"]) for r in subs}
    kids: dict[str, list[dict[str, Any]]] = {}
    for r in subs:
        p = str(r.get("parent_task_id") or "")
        kids.setdefault(p if p in ids and p != str(r["id"]) else root, []).append(r)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def walk(pid: str) -> None:
        for r in kids.get(pid, []):
            rid = str(r["id"])
            if rid not in seen:
                seen.add(rid)
                out.append(r)
                walk(rid)

    walk(root)
    out.extend(r for r in subs if str(r["id"]) not in seen)
    return out


def _subtree_depths(subs: list[dict[str, Any]], root: str) -> dict[str, int]:
    """Each visible subtask's depth below the task. A row whose parent the
    member cannot see counts as a child of the task, as the app draws it."""
    ids = {str(r["id"]) for r in subs}
    parent = {str(r["id"]): str(r.get("parent_task_id") or "") for r in subs}
    depth: dict[str, int] = {}
    for rid in parent:
        d, cur, seen = 1, parent[rid], {rid}
        while cur in ids and cur != root and cur not in seen:
            seen.add(cur)
            d += 1
            cur = parent[cur]
        depth[rid] = d
    return depth


def _subtasks_choice(value: str, offered: set[str]) -> frozenset[str] | str:
    """``subtasks_to_delete`` as ids: "none", "all", or a list of ids.

    A wrong word or an id that is not a visible subtask is a refusal text
    and no card. The route checks the ids again (422 ``subtask_not_below``).
    """
    raw = str(value or "none").strip()
    word = raw.lower()
    if word in ("", "none"):
        return frozenset()
    if word == "all":
        return frozenset(offered)
    ids = frozenset(uuid_of(part, "subtasks_to_delete") for part in _split(raw.replace("\n", ",")))
    if ids - offered:
        return (
            "subtasks_to_delete names an id that is not a subtask of this task that you "
            "can see. Read task_detail for the subtasks, or pass none or all. "
            "Nothing was changed."
        )
    return ids


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def delete_task(task_id: str, subtasks_to_delete: str = "none") -> str:
    """Delete one task for good, with its comments, attachments and links.
    ONE task per call. There is no undo. subtasks_to_delete is none (the
    default: every subtask moves up one level, to this task's own parent),
    all (every subtask the member can see is deleted too), or a comma list
    of subtask ids to delete. The others move up. The card shows the subtask
    tree with a box for each. Your choice is ticked, and the member may change
    the ticks before the yes. Subtasks the member cannot see are never deleted.
    When the member only wants it out of the way, archive_task is the
    reversible act."""
    if _many(task_id):
        return f"delete_task {ONE_ACT}"
    tid, task = await _task(task_id)
    refused = delete_refusal(task, "task", _ref(task))
    if refused:
        return refused
    tree = (await get(f"/projects/tasks/{tid}/subtree")) or {}
    subs: list[dict[str, Any]] = [r for r in tree.get("subtasks") or [] if r.get("id")]
    hidden = int(tree.get("hidden") or 0)
    offered = {str(r["id"]) for r in subs}
    chosen = _subtasks_choice(subtasks_to_delete, offered)
    if isinstance(chosen, str):
        return chosen
    lane = await _status_name(task)
    total = len(subs)
    ticks = len(subs) + 1 <= DELETE_CARD_ROWS
    if total and not ticks and chosen not in (frozenset(), frozenset(offered)):
        return (
            f"This task has {total} subtasks, too many for tick boxes on one card. "
            "Pass subtasks_to_delete as none or all. Nothing was changed."
        )
    if total:
        tail = (
            f"{len(chosen)} of {_plural(total, 'subtask')} marked to delete, "
            f"{total - len(chosen)} would move up one level"
        )
        if hidden:
            tail += f" · {_plural(hidden, 'subtask')} hidden from you, kept and moved up"
    else:
        tail = "no subtasks" if not hidden else (
            f"{_plural(hidden, 'subtask')} hidden from you, kept and moved up"
        )
    impact = f"1 task deleted for good from lane {lane} · {tail}"
    rows = None
    if total and ticks:
        depth = _subtree_depths(subs, tid)
        rows = [{"id": tid, "label": f"Delete this task {_ref(task)}", "hint": f"lane {lane}",
                 "checked": True}]
        for r in _subtree_order(subs, tid):
            rid = str(r["id"])
            state = str(r.get("status_name") or "")
            if r.get("archived"):
                state += " · archived" if state else "archived"
            rows.append({
                "id": rid,
                "label": "— " * (depth[rid] - 1) + data(r.get("title")),
                "hint": state,
                "checked": rid in chosen,
            })
    answer = await _confirm(
        title="Delete this task for good?",
        detail=f"{_ref(task)} · {impact}",
        context=_guard_card(
            impact,
            {
                "task": _ref(task),
                "status": lane,
                "subtasks": (
                    "a ticked box deletes that subtask. A subtask left unticked stays and "
                    "moves up to its nearest kept parent. Untick the first box to cancel"
                    if rows
                    else (
                        "all of them are deleted too" if total and chosen
                        else "none is deleted; each moves up one level"
                    )
                ),
                "undo": "none; deleting is permanent. Archiving is the reversible way",
            },
        ),
        rows=rows,
    )
    if rows is not None:
        # The task is the first row, so a yes always ticks it. A card where
        # the member cleared it is no yes to the delete.
        if not isinstance(answer, frozenset) or tid not in answer:
            return _not_confirmed()
        if not answer <= {r["id"] for r in rows}:
            return FORGED_BATCH_ROWS
        chosen = frozenset(answer - {tid})
    elif not answer:
        return _not_confirmed()
    if len(chosen) > DELETE_QUERY_IDS or (chosen and chosen == frozenset(offered)):
        # "All" sends the flag, as the app does. A named list that holds a
        # subtask of an archived project gets a 409 (ARC-2b), and "all" keeps
        # that subtask. A flag has no id list to overrun the URL either: a card
        # with tick boxes holds under 100 rows, and a wider tree refuses any
        # list above.
        params: dict[str, Any] | None = {"delete_all_subtasks": "true"}
    else:
        params = {"delete_subtask_ids": sorted(chosen)} if chosen else None
    result = (await delete(f"/projects/tasks/{tid}", params)) or {}
    gone = result.get("cascaded") or {}
    deleted = int(gone.get("subtasks_deleted") or 0)
    moved = int(gone.get("subtasks_promoted") or 0)
    unseen = int(gone.get("subtasks_kept_hidden") or 0)
    return (
        f"Deleted {_ref(task)}."
        + (f" {_plural(deleted, 'subtask')} deleted too." if deleted else "")
        + (f" {_plural(moved, 'subtask')} moved up one level." if moved else "")
        + (f" Kept, because hidden from you: {_plural(unseen, 'subtask')}." if unseen else "")
        + f"\n  task_id: {tid}"
    )


# ── The order of a node among its siblings (WS-46 P7, G13) ─────────────────
#
# The tree drag's maths (``lib/treeDrop.ts``), mirrored: a float position, the
# midpoint of the two neighbours, and a one-time spread of a sibling set that
# was never ordered. ``tests/unit/test_projects_project_fields.py`` holds the
# two constants equal to the TypeScript.

#: What a first, unordered sibling set is spread across (``POSITION_SPAN``).
POSITION_SPAN = 65536
#: The gap below which two positions are re-spread (``MIN_GAP``).
MIN_GAP = 1e-6
PLACES = ("first", "last", "before", "after")


def _place_of(place: str) -> tuple[str, str] | str:
    """``first``, ``last``, ``before <full_id>`` or ``after <full_id>`` ->
    ``(word, sibling id)``, ``("", "")`` for none, or the refusal."""
    raw = " ".join(str(place or "").replace(":", " ").split())
    if not raw:
        return "", ""
    word, _, rest = raw.partition(" ")
    word = word.lower()
    if word in ("first", "last") and not rest:
        return word, ""
    if word in ("before", "after") and rest:
        return word, uuid_of(rest, "place")
    return (
        "place is first, last, before <full_id> or after <full_id>, where the id is a "
        "sibling's full_id from projects_tree."
    )


def _position_at(others: list[dict[str, Any]], index: int) -> float | None:
    """``positionAt``: the float for a node landing at *index* among
    *others*, or ``None`` when the set must be spread first."""
    if any(not isinstance(n.get("position"), (int, float)) for n in others):
        return None
    before = float(others[index - 1]["position"]) if index > 0 else None
    after = float(others[index]["position"]) if index < len(others) else None
    if before is None and after is None:
        return POSITION_SPAN / 2
    if before is None:
        return after / 2  # type: ignore[operator]
    if after is None:
        return before + POSITION_SPAN / 2
    if after - before < MIN_GAP:
        return None
    return (before + after) / 2


def _spread(others: list[dict[str, Any]], moving: str, index: int) -> list[tuple[str, float]]:
    """``spreadPositions``: every sibling, evenly spread, the node at *index*."""
    order = [str(n["id"]) for n in others[:index]] + [moving]
    order += [str(n["id"]) for n in others[index:]]
    step = POSITION_SPAN / (len(order) + 1)
    return [(nid, step * (i + 1)) for i, nid in enumerate(order)]


#: Task 3852. A node under a parent that the member cannot see. The gateway
#: refuses its move to the top level with words of its own. The chat says
#: so before the card, and it never names the parent (§14.9 rule 4).
HIDDEN_PARENT_REFUSAL = (
    "Its parent is not visible to you, so it cannot move to the top level, and "
    "the order of its siblings cannot be read. Move it into a team space you "
    "can see first, then move it to the top level."
)


def _plan_place(
    rows: list[dict[str, Any]], pid: str, parent_id: str | None, word: str, sibling: str
) -> tuple[float, list[tuple[str, float]], str] | str | None:
    """``(position, spread, phrase)`` for the node *pid* placed by *word*
    under *parent_id*, ``None`` when it is there already, or the refusal.

    The siblings are the live children of the parent in the tree's order,
    which is the order the app draws.
    """
    if parent_id is None:
        # Only the true roots. The tree shows a node whose parent the member
        # cannot see as a root (tree.py `get_tree`). A spread that wrote
        # `parent_project_id: null` for it would make it a space (review
        # round 1). Task 3852: the flag marks it, also with no parent id.
        siblings = [n for n in rows if is_root(n)]
    else:
        parent = _find_node(rows, parent_id)
        if parent is None:
            return (
                "Its parent is not visible to you, so the order of its siblings "
                "cannot be read. Ask a person who can see the parent."
            )
        siblings = parent.get("children") or []
    live = [n for n in siblings if not n.get("archived_at")]
    others = [n for n in live if str(n.get("id")) != pid]
    if word in ("first", "last"):
        index = 0 if word == "first" else len(others)
        phrase = f"{word} among {_plural(len(others) + 1, 'sibling')}"
    else:
        at = next((i for i, n in enumerate(others) if str(n.get("id")) == sibling), None)
        if at is None:
            return (
                f"{sibling} is not a live sibling there. The siblings are: "
                + ", ".join(f"{data(n.get('name'))} ({n.get('id')})" for n in others)
            )
        index = at if word == "before" else at + 1
        phrase = f"{word} {data(others[at].get('name'))}"
    now = next((i for i, n in enumerate(live) if str(n.get("id")) == pid), None)
    if now is not None and now == index:
        return None
    position = _position_at(others, index)
    if position is not None:
        return position, [], phrase
    spread = _spread(others, pid, index)
    mine = next(p for nid, p in spread if nid == pid)
    return mine, [(nid, p) for nid, p in spread if nid != pid], phrase


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def move_project(
    project_id: str, parent_project_id: str = "", to_top_level: bool = False, place: str = ""
) -> str:
    """Re-parent a project, folder or subproject under another node, or
    make it a space (to_top_level=true). ONE node per call. Every task under
    it is re-rooted, its types and counter follow the new root, and a task
    whose lane the new set lacks is re-pointed by category. The card leads
    with the subtree size and the task count.
    place sets its order among its siblings, as the tree drag does: first,
    last, before <full_id> or after <full_id> of a sibling. With place and no
    parent, the node stays under its parent and only its order changes. A
    sibling set that was never ordered is numbered once, and the card says
    how many siblings that touches."""
    if _many(project_id):
        return f"move_project {ONE_ACT}"
    placed = _place_of(place)
    if isinstance(placed, str):
        return placed
    word, sibling = placed
    reorder = bool(word) and not parent_project_id.strip() and not to_top_level
    if not reorder and bool(parent_project_id.strip()) == bool(to_top_level):
        return (
            "Pass parent_project_id, or to_top_level=true to make it a space, not both. "
            "To change only the order, pass place alone."
        )
    pid, node = await _node(project_id)
    if word and parent_project_id.strip() and uuid_of(parent_project_id, "parent_project_id") == str(
        node.get("parent_project_id")
    ):
        # The node's own parent with a place is a reorder, and its card says
        # so. It is not a move (review round 1).
        reorder, parent_project_id = True, ""
    found = await _move_target(pid, node, parent_project_id, word, reorder)
    if isinstance(found, str):
        return found
    target, parent, where, tree_rows = found
    plan = _plan_place(tree_rows, pid, target, word, sibling) if word else (0.0, [], "")
    if plan is None:
        return f"{data(node.get('name'))} is already {word} there. Nothing changed."
    if isinstance(plan, str):
        return plan
    position, spread, phrase = plan
    card = await _move_card(
        pid, node, parent, target, where, tree_rows, phrase if word else "", len(spread), reorder
    )
    if isinstance(card, str):
        return card
    title, detail, impact, rest = card
    if not await _confirm(title=title, detail=detail, context=_guard_card(impact, rest)):
        return _not_confirmed()
    # The spread first, every row of it, as the tree drag writes it: the
    # node's own position means nothing until its siblings carry one.
    for sid, at in spread:
        sibling_id = uuid_of(sid, "sibling")
        await post(
            f"/projects/nodes/{sibling_id}/move",
            {"parent_project_id": target, "position": at},
        )
    payload: dict[str, Any] = {"parent_project_id": target}
    if word:
        payload["position"] = position
    result = (await post(f"/projects/nodes/{pid}/move", payload)) or {}
    if reorder:
        return f"Placed {data(node.get('name'))} {phrase} under {where}.\n  project_id: {pid}"
    remapped = (result.get("statuses_remapped") or {}).get("moved")
    tail = f" {remapped} task(s) changed lane." if remapped else ""
    spot = f", {phrase}" if word else ""
    return f"Moved {data(node.get('name'))} under {where}{spot}.{tail}\n  project_id: {pid}"


async def _move_target(
    pid: str, node: dict[str, Any], parent_project_id: str, word: str, reorder: bool
) -> tuple[str | None, dict[str, Any] | None, str, list[dict[str, Any]]] | str:
    """``(target parent id, parent row, its name, the tree)`` for a move, or
    the refusal. A reorder keeps the node's own parent."""
    parent: dict[str, Any] | None = None
    parent_id = ""
    # Task 3852. A node under a hidden parent keeps that parent. A move to the
    # top level and a reorder would both post `parent_project_id: null`, and
    # the gateway reads that as a real re-parent to the top level.
    if not parent_project_id.strip() and node.get("parent_hidden") is True:
        return HIDDEN_PARENT_REFUSAL
    if parent_project_id.strip():
        parent_id, parent = await _node(parent_project_id)
        if parent_id == pid:
            return "A project cannot be moved under itself."
        if not word and str(parent.get("id")) == str(node.get("parent_project_id")):
            return f"{data(node.get('name'))} is already under {data(parent.get('name'))}."
    elif not reorder and is_root(node):
        return f"{data(node.get('name'))} is already a space."
    rows = ((await get("/projects/tree")) or {}).get("rows") or []
    if not reorder:
        where = "the top level (a space)" if parent is None else data(parent.get("name"))
        return parent_id or None, parent, where, rows
    current = node.get("parent_project_id")
    if not current:
        return None, None, "the top level", rows
    target = uuid_of(current, "parent_project_id")
    return target, None, data((_find_node(rows, target) or {}).get("name") or "its parent"), rows


async def _move_card(
    pid: str,
    node: dict[str, Any],
    parent: dict[str, Any] | None,
    target: str | None,
    where: str,
    rows: list[dict[str, Any]],
    phrase: str,
    spread: int,
    reorder: bool,
) -> tuple[str, str, str, dict[str, Any]] | str:
    """``(title, detail, impact, rest)`` of the move card, or the refusal.
    *target* is the new parent's id as the caller gave it, canonical."""
    pid = uuid_of(pid, "project_id")
    name = data(node.get("name"))
    order: dict[str, Any] = {"place": phrase} if phrase else {}
    if spread:
        order["order"] = (
            f"the siblings had no order yet, so {_plural(spread, 'other sibling')} "
            "get a position too, once"
        )
    if reorder:
        rest = {"project": name, "under": where, **order, "undo": "move it back with place"}
        impact = f"{name} placed {phrase} under {where}"
        return "Reorder this project?", f"{name} → {phrase} under {where}", impact, rest
    summary = (await get(f"/projects/nodes/{pid}/summary")) or {}
    subtree = _find_node(rows, pid)
    if parent is not None and target and subtree is not None and _find_node(
        subtree.get("children") or [], target
    ):
        # `assert_no_project_cycle`'s 422, said before the card.
        return f"{data(parent.get('name'))} is inside {name}. A tree cannot loop."
    tasks = int(summary.get("tasks") or 0)
    impact = (
        f"{_plural(1 + _descendants(subtree), 'project')} moved · "
        f"{_plural(tasks, 'task')} re-rooted under {where}"
    )
    rest = {
        "project": name,
        "to": where,
        **order,
        "statuses": "a task whose lane the destination set lacks is re-pointed by category",
        "undo": "move it back; the counter and types follow the new root",
    }
    return "Move this project?", f"{name} → {where} · {impact}", impact, rest


# ── Tasks ────────────────────────────────────────────────────────────────────


async def _status_name(task: dict[str, Any]) -> str:
    rows = await _vocab(str(task.get("project_id")), "statuses")
    for row in rows:
        if str(row.get("id")) == str(task.get("status_id")):
            return data(row.get("name"))
    return "(unknown)"


# WT-6a: as ``archive_project``, behind HELD_CLASS_C_ORGS.
@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False,
           card_write=True)
async def archive_task(task_id: str, include_subtasks: str = "") -> str:
    """Shelve one task from every board, list, calendar and search. ONE
    task per call, from any status; archiving is a filing decision and
    claims no outcome. include_subtasks (yes or no): yes shelves its
    subtasks too. When the task has subtasks and no answer is given, the
    tool asks first (D-PM-38: the app takes them along by default). The card
    carries the title, the lane and what happens to the subtasks.
    unarchive_task is the undo, and it restores one task."""
    if _many(task_id):
        return f"archive_task {ONE_ACT}"
    # WT-6a: a held chat archives ONE task, with Undo, and never a subtree.
    # The Undo restores one row, so a cascade there would have none.
    if str(include_subtasks or "").strip():
        refused = await _held_param_refusal("archive_task", "include_subtasks")
        if refused:
            return refused
    wanted = _subtasks_wanted(include_subtasks)
    tid, task = await _task(task_id)
    if task.get("archived_at"):
        return f"{_ref(task)} is already archived."
    count = await _subtask_counts(tid)
    if wanted is None and count.total:
        if not await _held_chat():
            return ask_about_subtasks(task, count.total, "archive", count.capped)
        # A held chat cannot answer yes, so it does not ask. The card says
        # that the subtasks stay on the board.
        wanted = False
    lane = await _status_name(task)
    if wanted and count.total:
        tail = f"{_subtasks_phrase(count.total, 'archive', count.capped)} archived with it"
    else:
        tail = f"{_subtasks_phrase(count.open, 'complete', count.capped)} left on the board"
    impact = f"1 task archived from lane {lane} · {tail}"
    rest = {"task": _ref(task), "status": lane, "undo": "restore it from the archive"}
    if not await _confirm(
        title="Archive this task?",
        detail=f"{_ref(task)} · {impact}",
        context=_guard_card(impact, rest),
    ):
        return _not_confirmed()
    params = {"include_subtasks": True} if wanted else None
    row = await post(f"/projects/tasks/{tid}/archive", params=params)
    merged = {**task, **(row if isinstance(row, dict) else {})}
    # Undo restores ONE task, as the unarchive route does. An archive that
    # filed subtasks too offers no Undo, because the receipt could not put
    # each of them back under its own version. Only an open chat can file
    # them: a held chat refuses include_subtasks above.
    # ``was_archived`` true: another member archived the task after the read
    # above, and this call wrote nothing. Its ``updated_at`` is THAT archive's
    # version, so an Undo would clear the other member's archive. A reply with
    # no ``was_archived`` (an older gateway) offers none either, as
    # ``archive_project`` reads a reply with no stamp.
    if (
        isinstance(row, dict)
        and row.get("was_archived") is False
        and not row.get("subtask_ids")
    ):
        await _offer_undo("task", tid, row.get("updated_at"))
    return "\n".join(
        ["Archived:", *_task_line(merged), *_subtask_receipt(row, "subtasks_archived", "archive")]
    )


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def merge_tasks(target_task_id: str, source_task_ids: str) -> str:
    """Fold one or more tasks into a survivor, in the SAME project. Their
    comments, attachments, links, subtasks and watchers move to the
    survivor; each source is archived and points at it. The card names the
    survivor and every source. Not reversible: the sources become stubs."""
    if _many(target_task_id):
        return f"merge_tasks {ONE_ACT.replace('ONE id', 'ONE survivor')}"
    ids = [uuid_of(t, "source_task_id") for t in _split(source_task_ids)]
    if not ids:
        return "Name at least one source task."
    if len(ids) > MAX_BATCH:
        return f"That is {len(ids)} sources. The limit for one card is {MAX_BATCH}."
    tid, target = await _task(target_task_id)
    if tid in ids:
        return "A task cannot be merged into itself."
    if target.get("merged_into_task_id"):
        return f"{_ref(target)} has itself been merged away. Merge into the task it went to."
    sources = [(await _task(s))[1] for s in ids]
    gone = [s for s in sources if s.get("merged_into_task_id")]
    if gone:
        return "Already merged away: " + ", ".join(_ref(s) for s in gone) + "."
    wrong = [s for s in sources if str(s.get("project_id")) != str(target.get("project_id"))]
    if wrong:
        return (
            "Merge is same-project only. Move first: "
            + ", ".join(_ref(s) for s in wrong)
            + f" are not in the project of {_ref(target)}."
        )
    impact = f"{_plural(len(sources), 'task')} merged into {_ref(target)} and archived as stubs"
    rest: dict[str, Any] = {"survivor": _ref(target)}
    for i, s in enumerate(sources):
        rest[f"source {i + 1}"] = _short_ref(s)
    rest["moves"] = "comments, attachments, links, subtasks and watchers go to the survivor"
    if not await _confirm(
        title=f"Merge {_plural(len(sources), 'task')} into {_ref(target)}?",
        detail=impact,
        context=_guard_card(impact, rest),
    ):
        return _not_confirmed()
    row = await post(f"/projects/tasks/{tid}/merge", {"sources": ids})
    merged = (row or {}).get("merged") or ids
    out = [f"Merged {len(merged)} into {_ref(target)}:", *_task_line({**target, **(row or {})})]
    return "\n".join(out)


BULK_ACTIONS = ("archive", "unarchive")
_CLEARABLE = {"due": "due_at", "start": "start_date", "estimate": "estimate_mins"}


def _bulk_patch(
    status: str,
    importance: Any,
    due: str,
    start: str,
    estimate_mins: int,
    clear: str,
    priority: str = "",
    important: str = "",
    leveraged: str = "",
) -> dict[str, Any] | str:
    """The ``patch`` half of a bulk body, or the refusal.

    A selection is mixed, so each passed flag is written as it stands (no
    ``current``), and a flag not passed is left alone on every task. This is
    the bulk bar's rule (``BULK_FLAG_OPTIONS``, review 2026-09-24). So
    ``important=true`` writes 2 over a stored 3, which still reads as
    Important (``priority_fields``).
    """
    patch: dict[str, Any] = {}
    if status.strip():
        patch["status"] = status.strip()
    flags = priority_fields(
        priority=priority, important=important, leveraged=leveraged, importance=importance
    )
    if isinstance(flags, str):
        return flags
    patch.update(flags)
    if due.strip():
        patch["due_at"] = due.strip()
    if start.strip():
        patch["start_date"] = start.strip()
    est = _int_or_none(estimate_mins)
    if est is not None:
        patch["estimate_mins"] = est
    cleared = _clears(clear, _CLEARABLE, patch)
    if isinstance(cleared, str):
        return cleared
    return {**patch, **cleared}


async def _bulk_body(
    ids: list[str],
    patch: dict[str, Any],
    assignees_add: str,
    assignees_remove: str,
    tags_add: str,
    tags_remove: str,
    action: str,
) -> dict[str, Any] | str:
    """The wire body of ``POST /projects/tasks/bulk``, or the refusal."""
    body: dict[str, Any] = {"task_ids": ids}
    if patch:
        body["patch"] = patch
    for key, raw in (("assignees_add", assignees_add), ("assignees_remove", assignees_remove)):
        # H-236: only an assignee to ADD can start an agent's run.
        people = [
            await _resolve_assignee(a, dispatch=key == "assignees_add") for a in _split(raw)
        ]
        if people:
            body[key] = people
    for key, raw in (("tags_add", tags_add), ("tags_remove", tags_remove)):
        values = _split(raw)
        if values:
            body[key] = values
    verb = str(action or "").strip().lower()
    if verb == "delete":
        return "Deleting tasks is not offered here (D-PM-35). Archive is the remove verb."
    if verb and verb not in BULK_ACTIONS:
        return f"action is {' or '.join(BULK_ACTIONS)}."
    if verb and len(body) > 1:
        return f"'{verb}' goes on its own. Send it without a patch, assignees or tags."
    if verb:
        body["action"] = verb
    if len(body) == 1:
        return "Nothing to change. Pass a field, assignees, tags or an action."
    return body


def _bulk_subtasks(body: dict[str, Any], include_subtasks: str) -> dict[str, str]:
    """``include_subtasks`` on a bulk act, asked once for the whole selection.

    It means something with ``action: archive`` and with a status patch,
    where the route cascades into a Done lane. It is set on *body* here.
    Returns the card's ``subtasks`` line. A bulk act does not read each
    task's subtree first, so the line states the rule and not a count.
    """
    wanted = _subtasks_wanted(include_subtasks)
    archiving = body.get("action") == "archive"
    closing = "status" in (body.get("patch") or {})
    if not archiving and not closing:
        if wanted is not None:
            raise GatewayRefusal(
                "include_subtasks goes with action archive, or with a status in a Done lane."
            )
        return {}
    if wanted:
        body["include_subtasks"] = True
        if archiving:
            return {"subtasks": "archived with each task"}
        return {"subtasks": "open subtasks completed too, where a task lands in a Done lane"}
    return {"subtasks": "stay as they are, unless you ask for them too"}


def _bulk_impact(body: dict[str, Any], n: int) -> str:
    """The card's one-line impact. It names no wire key (owner report,
    2026-10-07: the member read "tags_add → Bug"). The change itself is on
    the card as fields, from :func:`_bulk_changes`, and the card draws each
    one by its key: a tag as a tag, a status as a status."""
    verb = body.get("action")
    if verb:
        return f"{_plural(n, 'task')} {verb}d"
    return f"one change across {_plural(n, 'task')}"


def _bulk_changes(body: dict[str, Any]) -> dict[str, Any]:
    """The change of a bulk body as card fields: ``key: value`` lines, each
    member value fenced. The keys are the ones the card's label map knows
    (``cardFields.ts``). A cleared field reads ``cleared``."""
    out: dict[str, Any] = {}
    for key, value in (body.get("patch") or {}).items():
        # The flags as a member reads them, never the stored number (H-173).
        if key in ("importance", "leveraged"):
            out.update({k: data(v) for k, v in card_view({key: value}).items()})
        else:
            out[key] = "cleared" if value is None else data(value)
    for key in ("assignees_add", "assignees_remove", "tags_add", "tags_remove"):
        if key in body:
            out[key] = ", ".join(data(v) for v in body[key])
    return out


async def _bulk_joins(tasks: list[dict[str, Any]], who: list[str]) -> dict[str, str]:
    """Who a bulk assign adds, over each project of the selection (PJM-4).

    The server answers for each task, so a project that refuses is one line of
    the card. The tool refuses only when each project of the selection does. A
    person who holds a task already is not new on it.
    """
    homes: dict[str, set[str]] = {}
    for task in tasks if who else ():
        held = {str(a).strip().lower() for a in task.get("assignees") or []}
        homes.setdefault(str(task.get("project_id") or ""), set()).update(
            a for a in who if a.lower() not in held)
    joins: list[str] = []
    refused: list[AssignRefused] = []
    for home, new in homes.items():
        try:
            joins += (await _join_rows(home, sorted(new))).values()
        except AssignRefused as exc:
            refused.append(exc)
    if refused and len(refused) == len(homes):
        raise refused[0]
    rows = {JOINS_KEY: ", ".join(dict.fromkeys(joins))} if joins else {}
    if refused:
        rows["will fail"] = f"{_plural(len(refused), 'project')}: {refused[0].reason}"
    return rows


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
@takes_priority
@agent_assignee_refusal_as_text
async def bulk_update(
    task_ids: str,
    status: str = "",
    due: str = "",
    start: str = "",
    estimate_mins: int = 0,
    clear: str = "",
    assignees_add: str = "",
    assignees_remove: str = "",
    tags_add: str = "",
    tags_remove: str = "",
    action: str = "",
    priority: str = "",
    important: str = "",
    leveraged: str = "",
    importance: Removed = None,
    include_subtasks: str = "",
    personal: str = "",
) -> str:
    """One change across a selection of tasks, in one transaction. task_ids
    is comma-separated, at most 50. status is by NAME and is resolved per
    task's project. due and start YYYY-MM-DD, clear empties due, start,
    estimate, important, leveraged or priority (both flags). A flag you do
    not pass stays as it is on every task. assignees_add/remove and
    tags_add/remove take comma-separated values. action is archive or
    unarchive, on its own with no other change. Deleting is not offered.
    include_subtasks (yes or no) is asked once for the whole selection: yes
    with action archive shelves each task's subtasks too, and yes with a
    status in a Done lane completes their open subtasks. Without it the
    subtasks stay as they are, and the card says so.
    personal sets the member's OWN overlay on every task, as the My Tasks
    bulk bar does: a JSON object with set_my_overlay's arguments, for example
    {"disposition": "someday", "context": "@home"}. It goes on its own, with
    no other change.
    The card names every task and the exact change."""
    ids = [uuid_of(t, "task_id") for t in _split(task_ids)]
    if not ids:
        return "Give at least one task id."
    if len(ids) > MAX_BATCH:
        return f"That is {len(ids)} tasks. The limit for one card is {MAX_BATCH}."
    if str(personal or "").strip():
        others = [
            name for name, value in (
                ("status", status), ("due", due), ("start", start), ("clear", clear),
                ("estimate_mins", estimate_mins), ("assignees_add", assignees_add),
                ("assignees_remove", assignees_remove), ("tags_add", tags_add),
                ("tags_remove", tags_remove), ("action", action), ("priority", priority),
                ("important", important), ("leveraged", leveraged),
                ("include_subtasks", include_subtasks),
            )
            if str(value or "").strip() not in ("", "0")
        ]
        if others:
            return (
                f"personal goes on its own. Send {', '.join(others)} in another call: the "
                "overlay is yours, and the other fields are the team's."
            )
        return await _bulk_personal(ids, personal)
    patch = _bulk_patch(
        status, importance, due, start, estimate_mins, clear, priority, important, leveraged
    )
    if isinstance(patch, str):
        return patch
    body = await _bulk_body(
        ids, patch, assignees_add, assignees_remove, tags_add, tags_remove, action
    )
    if isinstance(body, str):
        return body
    subtasks = _bulk_subtasks(body, include_subtasks)
    tasks = [(await _task(t))[1] for t in ids]
    impact = _bulk_impact(body, len(tasks))
    rest: dict[str, Any] = {**_bulk_changes(body), **subtasks}
    # Task 3634 and 3636: an address to ADD that the people directory does not
    # know, or whose person cannot open the task (not active, no login), is named
    # on the card as the create cards name it (H-162), so the member sees it
    # before the Approve. One lookup. A change with no address to add reads
    # nothing. One fence round a comma list, and each address once.
    rest.update(await _assignee_rows(list(dict.fromkeys(body.get("assignees_add") or []))))
    rest.update(await _bulk_joins(tasks, body.get("assignees_add") or []))
    # Whole titles when the card holds them, and the UI cuts a long one with
    # its full title as the tooltip. Only a card too long for the limit clips
    # the titles, and the clip comes BEFORE the fence (owner, 2026-10-07).
    whole = {f"task {i + 1}": _ref(t) for i, t in enumerate(tasks)}
    try:
        fits = len(_guard_card(impact, {**rest, **whole})) <= CARD_CONTEXT_LIMIT
    except CardWontFit:
        fits = False
    for i, t in enumerate(tasks):
        rest[f"task {i + 1}"] = whole[f"task {i + 1}"] if fits else _short_ref(t)
    if not await _confirm(
        title=f"Change {_plural(len(tasks), 'task')} at once?",
        detail=impact,
        context=_guard_card(impact, rest),
    ):
        return _not_confirmed()
    result = (await post("/projects/tasks/bulk", body)) or {}
    out = [f"Applied to {result.get('applied', 0)} of {result.get('requested', len(ids))} tasks."]
    door = ("subtasks_archived", "archive") if body.get("action") else ("subtasks_completed", "complete")
    out.extend(_subtask_receipt(result, *door))
    for row in result.get("skipped") or []:
        out.append(f"- skipped {row.get('task_id')}: {data(row.get('reason'))}")
    for row in result.get("failed") or []:
        out.append(f"- failed {row.get('task_id')}: {data(row.get('reason'))}")
    # Rows for what the route APPLIED. A skipped or failed id printed as a
    # task row would read as done on the receipt card.
    applied = {str(r.get("task_id")) for r in result.get("results") or [] if isinstance(r, dict)}
    for t in tasks:
        if str(t.get("id")) in applied:
            out.extend(_task_line(t))
            # The level asked for, against each task's own due date.
            out.extend(level_note(priority, {**t, **patch}))
    return "\n".join(out)


def _overlay_shown(value: Any) -> str:
    """One overlay value on the card. A flag reads yes or no: ``data(False)``
    is ``«»``, which the card would draw as "none" (review round 1)."""
    if value is None:
        return "cleared"
    if isinstance(value, bool):
        return data("yes" if value else "no")
    if isinstance(value, dict):
        return data(value.get("email"))
    return data(value)


#: The arguments of ``personal``: set_my_overlay's, less ``todays_focus``. The cap of
#: today's focus holds for one mark at a time, so the bulk route takes none.
_BULK_OVERLAY_ARGUMENTS = tuple(a for a in OVERLAY_ARGUMENTS if a != "todays_focus")


async def _bulk_personal(ids: list[str], personal: str) -> str:
    """``action: personal`` (``bulk.py`` ``validate_personal``): the member's
    own overlay on every task of the selection, under one class C card."""
    try:
        given = json.loads(personal)
    except ValueError:
        given = None
    if not isinstance(given, dict):
        return (
            "personal is a JSON object with set_my_overlay's arguments, for example "
            f'{{"disposition": "someday"}}. The arguments are {", ".join(_BULK_OVERLAY_ARGUMENTS)}.'
        )
    if "todays_focus" in given:
        # WS-MDC CC-2: the bulk route takes no mark, because the cap of
        # today's focus holds for one mark at a time.
        return "Mark today's focus on one task at a time, with set_my_overlay todays_focus."
    values = await _overlay_values(given, {})
    if isinstance(values, str):
        return values
    if not values:
        return "Nothing to change in personal."
    tasks = [(await _task(t))[1] for t in ids]
    groups = await _chase_groups(ids, values, bool(str(given.get("waiting_since") or "").strip()))
    shown = ", ".join(
        f"{k} → {'cleared' if v is None else (v.get('email') if isinstance(v, dict) else v)}"
        for k, v in values.items()
    )
    # The card names no wire key in its prose (owner, 2026-10-07). The
    # values are fields, which the card labels and draws by kind.
    impact = f"your own triage of {_plural(len(tasks), 'task')}"
    rest: dict[str, Any] = {k: _overlay_shown(v) for k, v in values.items()}
    rest["seen by"] = "you only. The board does not change"
    kept = sum(len(g) for g, v in groups if "waiting_on" in v and "delegated_at" not in v)
    if kept:
        rest["waiting since"] = (
            f"{_plural(kept, 'task')} already wait on this person and keep their start. "
            "The others start now"
        )
    finished = [t for t in tasks if t.get("completed_at")]
    if values.get("disposition") in _REOPENING and finished:
        rest["reopens"] = (
            f"{_plural(len(finished), 'finished task')} reopen on the board (D77)"
        )
    for i, t in enumerate(tasks):
        rest[f"task {i + 1}"] = _short_ref(t)
    if not await _confirm(
        title=f"Set your triage of {_plural(len(tasks), 'task')}?",
        detail=impact,
        context=_guard_card(impact, rest),
    ):
        return _not_confirmed()
    applied, skipped, failed = 0, [], []
    for group_ids, group_values in groups:
        body = {"task_ids": group_ids, "action": "personal", "personal": group_values}
        result = (await post("/projects/tasks/bulk", body)) or {}
        applied += int(result.get("applied") or 0)
        skipped += result.get("skipped") or []
        failed += result.get("failed") or []
    out = [f"Your triage is set on {applied} of {len(ids)} tasks: {shown}."]
    for row in skipped:
        out.append(f"- skipped {row.get('task_id')}: {data(row.get('reason'))}")
    for row in failed:
        out.append(f"- failed {row.get('task_id')}: {data(row.get('reason'))}")
    return "\n".join(out)


async def _chase_groups(
    ids: list[str], values: dict[str, Any], since_given: bool
) -> list[tuple[list[str], dict[str, Any]]]:
    """The bulk bodies for one overlay: ``[(task ids, values)]``.

    The route writes ONE overlay to every task of a request. A chase needs a
    since-when (migration 188), and the tool stamps now. A task that already
    waits on the same person keeps its start, because the age is what a
    person scans before a nudge (PR #683 review). So each overlay is read
    first, and those tasks get a second body with no ``delegated_at``. The
    app's own bulk bar sends a disposition only, and never a chase.
    """
    if "waiting_on" not in values or since_given:
        return [(ids, values)]
    same: list[str] = []
    new: list[str] = []
    for tid in ids:
        task_id = uuid_of(tid, "task_id")
        try:
            mine = (await get(f"/projects/my/tasks/{task_id}")) or {}
        except GatewayRefusal:
            mine = {}
        (same if _same_chase(values["waiting_on"], mine) else new).append(tid)
    keep = {k: v for k, v in values.items() if k != "delegated_at"}
    return [g for g in ((same, keep), (new, values)) if g[0]]


# ── The timeline ─────────────────────────────────────────────────────────────


async def _timeline_row(task_id: str, activity_id: str, kind: str) -> dict[str, Any] | None:
    tid = uuid_of(task_id, "task_id")
    aid = uuid_of(activity_id, "activity_id")
    payload = await get(
        f"/projects/tasks/{tid}/timeline", {"kind": kind, "page": 1, "page_size": 50}
    )
    for row in (payload or {}).get("rows") or []:
        if str(row.get("id")) == aid:
            return row
    return None


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def delete_comment(task_id: str, comment_id: str) -> str:
    """Delete a comment the member wrote. The words are cleared and the row
    is hidden; replies keep their place. The author only, checked before the
    card. The card shows the exact text that goes."""
    if _many(comment_id):
        return f"delete_comment {ONE_ACT}"
    tid, task = await _task(task_id)
    row = await _timeline_row(tid, comment_id, "comments")
    if row is None:
        return f"No comment with that id is in the latest 50 comments of {_ref(task)}."
    author = str(row.get("created_by") or "").lower()
    # Through the module, not a bound name: the acting member is a run
    # ContextVar read at call time, and a test patches it on the module.
    if author != _client.current_user_email().lower():
        return f"Only the author can delete a comment. This one is by {data(author)}."
    aid = uuid_of(comment_id, "comment_id")
    impact = "1 comment deleted; its text is cleared for everyone"
    if not await _confirm(
        title="Delete your comment?",
        detail=f"on {_ref(task)}",
        context=_guard_card(impact, {"task": _ref(task), "comment": data(row.get("body"))}),
    ):
        return _not_confirmed()
    await delete(f"/projects/comments/{aid}")
    return f"Deleted your comment on {_ref(task)}.\n  full_id: {tid}"


def _change_lines(changes: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """``(field, "now → restored")`` per change, labels over ids."""
    out: list[tuple[str, str]] = []
    for c in changes:
        field = str(c.get("field") or "?")
        now = c.get("new_label", c.get("new"))
        back = c.get("old_label", c.get("old"))
        out.append((field, f"{data(now)} → {data(back)}"))
    return out


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def revert_activity(task_id: str, activity_id: str) -> str:
    """Undo one field change from a task's timeline: the values it recorded
    as "old" are written back. activity_id comes from task_detail's
    timeline. The revert is itself a change, so the timeline shows it
    happened. The card lists each field as now → restored. A move between
    projects or a status change is not revertible here."""
    if _many(activity_id):
        return f"revert_activity {ONE_ACT}"
    tid, task = await _task(task_id)
    row = await _timeline_row(tid, activity_id, "events")
    if row is None or row.get("type") != "field_change":
        return f"No field change with that id is in the latest 50 events of {_ref(task)}."
    changes = [c for c in ((row.get("meta") or {}).get("changes") or []) if isinstance(c, dict)]
    if not changes:
        return "That change carries nothing to restore."
    lines = _change_lines(changes)
    impact = f"{_plural(len(lines), 'field')} restored on {_ref(task)}"
    aid = uuid_of(activity_id, "activity_id")
    if not await _confirm(
        title="Revert this change?",
        # The fields are rows on the card. The detail names no wire key.
        detail=impact,
        context=_guard_card(impact, {"task": _ref(task), **dict(lines)}),
    ):
        return _not_confirmed()
    result = (await post(f"/projects/activities/{aid}/revert")) or {}
    reverted = ", ".join(result.get("reverted") or []) or "nothing"
    skipped = result.get("skipped") or []
    tail = f" Not revertible here: {', '.join(skipped)}." if skipped else ""
    return f"Reverted {reverted} on {_ref(task)}.{tail}\n  full_id: {tid}"


# ── Vocabulary deletes ───────────────────────────────────────────────────────


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def delete_status(
    project_id: str, status: str, move_to: str = "", change_whole_set: bool = False,
) -> str:
    """Delete a lane, moving the tasks in it to move_to (a status NAME in
    the same set) first. The card leads with how many tasks move: the count
    the statuses read returns per lane, which is the count the route acts
    on. The last lane, the last Done lane (D79) and the last lane that
    closes a task cannot be deleted, and the tool says so before any card.
    Pass change_whole_set=true only when the member asks to change a set that
    other projects share."""
    if _many(status):
        return f"delete_status {ONE_ACT.replace('id', 'name')}"
    pid, node = await _node(project_id)
    # ONE read for the lanes AND the counts (admin.py `list_statuses`): its
    # docstring says the count exists so a delete can be offered safely.
    # A second count through the task list was visibility- and
    # triage-filtered, and the route's own `count_where` is neither.
    listing = (await get(f"/projects/nodes/{pid}/statuses")) or {}
    lanes = listing.get("rows") or []
    counts = listing.get("counts") or {}
    row = _one_named(lanes, status, "status", "statuses")
    sid = uuid_of(str(row.get("id")), "status_id")
    survivors = [lane for lane in lanes if str(lane.get("id")) != sid]
    # The route's three 409s (admin.py `delete_status`), said before the card.
    if not survivors:
        return f"{data(row.get('name'))} is the only status here. A project needs at least one."
    # D79: every status set keeps a Done status, because Mark done needs one.
    if str(row.get("category")) == "done" and not any(
        str(lane.get("category")) == "done" for lane in survivors
    ):
        return (
            f"{data(row.get('name'))} is the last Done status here. Every status set "
            "keeps at least one Done status. Add another Done status first."
        )
    if not any(str(lane.get("category")) in CLOSING for lane in survivors):
        return (
            f"{data(row.get('name'))} is the only lane that closes a task. Add another Done "
            "or Cancelled lane first."
        )
    owner = (await get(f"/projects/nodes/{pid}/status-set")) or {}
    refused = status_edit_refusal(
        owner, node.get("name"), guard_shared=True, change_shared=change_whole_set,
    )
    if refused:
        return refused
    in_use = int(counts.get(sid) or 0)
    target: dict[str, Any] | None = None
    if move_to.strip():
        target = _one_named(lanes, move_to, "status", "statuses")
        if str(target.get("id")) == sid:
            return "A status cannot hand its tasks to itself."
    elif in_use:
        return (
            f"{data(row.get('name'))} still holds {_plural(in_use, 'task')}. "
            "Pass move_to, the status they go to."
        )
    where = data(target.get("name")) if target else "(none needed; the lane is empty)"
    impact = f"1 lane deleted · {_plural(in_use, 'task')} moved to {where}"
    shared = shared_set_line(owner)
    if not await _confirm(
        title="Delete this status?",
        detail=(
            f"{data(row.get('name'))} in {data(node.get('name'))} · {impact}"
            + (f" · {shared}" if shared else "")
        ),
        context=_guard_card(
            impact,
            {"status": data(row.get("name")), "category": row.get("category"), "move to": where},
        ),
    ):
        return _not_confirmed()
    params: dict[str, Any] = {}
    if target is not None:
        params["move_to"] = uuid_of(str(target.get("id")), "move_to")
    result = (await delete(f"/projects/statuses/{sid}", params)) or {}
    # The route returns `tasks_affected` (admin.py `delete_status`). The
    # first version read `moved`, which a fake that echoed anything let
    # through (R8).
    moved = result.get("tasks_affected", in_use)
    return (
        f"Deleted status {data(row.get('name'))}; {_plural(int(moved or 0), 'task')} moved to {where}."
        f"\n  status_id: {sid}"
    )


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def set_status_set(project_id: str, mode: str, copy_from: str = "") -> str:
    """Switch where a project's lanes come from. mode=inherit drops its own
    set and uses the parent's; mode=own gives it a set of its own, copied
    from copy_from (a project id) or from the set it uses today. Every task
    is re-pointed by category in one transaction. The card leads with the
    preview's counts: tasks that change lane, that become done, that
    reopen."""
    if _many(project_id):
        return f"set_status_set {ONE_ACT}"
    which = str(mode or "").strip().lower()
    if which not in ("inherit", "own"):
        return "mode is inherit or own."
    pid, node = await _node(project_id)
    current = (await get(f"/projects/nodes/{pid}/status-set")) or {}
    refused = status_edit_refusal(current, node.get("name"), switch=True)
    if refused:
        return refused
    if which == "inherit" and not current.get("can_inherit"):
        return f"{data(node.get('name'))} is a space. It has nothing to inherit from."
    if which == "inherit" and not current.get("owns"):
        return f"{data(node.get('name'))} already inherits its statuses."
    payload: dict[str, Any] = {"mode": which}
    source_name = ""
    if copy_from.strip():
        if which != "own":
            return "copy_from goes with mode=own."
        src_id, src = await _node(copy_from)
        payload["copy_from"] = src_id
        source_name = data(src.get("name"))
    preview = (await post(f"/projects/nodes/{pid}/status-set/preview", payload)) or {}
    moving = int(preview.get("moving") or 0)
    completing = int(preview.get("completing") or 0)
    reopening = int(preview.get("reopening") or 0)
    lanes = ", ".join(data(lane.get("name")) for lane in preview.get("lanes") or [])
    impact = (
        f"{_plural(moving, 'task')} change lane · {completing} become done · {reopening} reopen"
    )
    rest: dict[str, Any] = {"project": data(node.get("name")), "mode": which, "lanes after": lanes}
    if source_name:
        rest["copied from"] = source_name
    if which == "inherit":
        rest["inherits from"] = data(current.get("inherit_from_name"))
    if not await _confirm(
        title="Switch this project's status set?",
        detail=f"{data(node.get('name'))} → {which} · {impact}",
        context=_guard_card(impact, rest),
    ):
        return _not_confirmed()
    result = (await post(f"/projects/nodes/{pid}/status-set", payload)) or {}
    moved = result.get("moved", moving)
    return (
        f"{data(node.get('name'))} now {'inherits its statuses' if which == 'inherit' else 'owns its statuses'}; "
        f"{_plural(int(moved or 0), 'task')} changed lane.\n  project_id: {pid}"
    )


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def delete_type(project_id: str, type_name: str) -> str:
    """Delete a task type from the project's root. Tasks that carry it keep
    existing, untyped. The route counts them as it deletes and the receipt
    carries the number. The Epic system type and an org-wide type cannot
    be deleted from here."""
    if _many(type_name):
        return f"delete_type {ONE_ACT.replace('id', 'name')}"
    pid, node = await _node(project_id)
    row = _one_named(await _vocab(pid, "types"), type_name, "type")
    refused = owner_refusal(row)
    if refused:
        return refused
    if _org_wide(row):
        return _shared_entry_text(row, "delete")
    if row.get("is_system"):
        return f"{data(type_word(row))} is a system type and cannot be deleted."
    kid = uuid_of(str(row.get("id")), "type_id")
    # HRD-9a: the type is the space's, so the card names the space and N.
    space = await _space_of(pid, node)
    impact = (
        f"1 type deleted · every task in the tree of {space.words} that carries it becomes "
        "untyped (the receipt carries the count)"
    )
    if not await _confirm(
        title="Delete this task type?",
        detail=_with_line(
            f"{data(type_word(row))} in {space.words}", shared_vocab_line("types", space),
        ),
        context=_guard_card(impact, {"type": data(type_word(row))}),
    ):
        return _not_confirmed()
    result = (await delete(f"/projects/types/{kid}")) or {}
    return (
        f"Deleted type {data(type_word(row))}; {_plural(int(result.get('tasks_untyped') or 0), 'task')} "
        f"now untyped.\n  type_id: {kid}"
    )


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def delete_field(project_id: str, field: str) -> str:
    """Delete a custom field AND every value filed under its key, across
    the project's tree. The route counts the values as it clears them and
    the receipt carries the number. An org-wide field is not deleted from
    here."""
    if _many(field):
        return f"delete_field {ONE_ACT.replace('id', 'name')}"
    pid, node = await _node(project_id)
    row = _field_of(await _vocab(pid, "fields"), field)
    refused = owner_refusal(row)
    if refused:
        return refused
    if _org_wide(row):
        return _shared_entry_text(row, "delete")
    fid = uuid_of(str(row.get("id")), "field_id")
    # HRD-9a: the field is the space's, so the card names the space and N.
    space = await _space_of(pid, node)
    impact = (
        f"1 field deleted · every value under key {data(row.get('field_key'))} in "
        f"the tree of {space.words} is cleared (the receipt carries the count)"
    )
    if not await _confirm(
        title="Delete this custom field and its values?",
        detail=_with_line(
            f"{data(row.get('name'))} (key {data(row.get('field_key'))}) in {space.words}",
            shared_vocab_line("fields", space),
        ),
        context=_guard_card(
            impact, {"field": data(row.get("name")), "type": row.get("field_type")}
        ),
    ):
        return _not_confirmed()
    result = (await delete(f"/projects/fields/{fid}")) or {}
    cleared = int(((result.get("cascaded") or {}).get("values_cleared")) or 0)
    return (
        f"Deleted field {data(row.get('name'))}; {_plural(cleared, 'value')} cleared."
        f"\n  field_id: {fid}"
    )


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def delete_tag(project_id: str, tag: str) -> str:
    """Delete a tag and strip it from every task in the project's tree.
    The card leads with the impact read: how many tasks, in how many
    trees. An org-wide tag is not deleted from here."""
    if _many(tag):
        return f"delete_tag {ONE_ACT.replace('id', 'name')}"
    pid, node = await _node(project_id)
    row = _one_named(await _vocab(pid, "tags"), tag, "tag")
    refused = owner_refusal(row)
    if refused:
        return refused
    if _org_wide(row):
        return _shared_entry_text(row, "delete")
    gid = uuid_of(str(row.get("id")), "tag_id")
    hit = (await get(f"/projects/tags/{gid}/impact")) or {}
    tasks = int(hit.get("tasks") or 0)
    impact = f"1 tag deleted · {_plural(tasks, 'task')} untagged"
    # HRD-9a: the tag is the space's, so the card names the space and N.
    space = await _space_of(pid, node)
    if not await _confirm(
        title="Delete this tag?",
        detail=_with_line(
            f"{data(row.get('name'))} in {space.words} · {impact}",
            shared_vocab_line("tags", space),
        ),
        context=_guard_card(impact, {"tag": data(row.get("name"))}),
    ):
        return _not_confirmed()
    result = (await delete(f"/projects/tags/{gid}")) or {}
    stripped = int(((result.get("cascaded") or {}).get("tasks_untagged")) or 0)
    return f"Deleted tag {data(row.get('name'))}; {_plural(stripped, 'task')} untagged.\n  tag_id: {gid}"


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def merge_tags(project_id: str, tag: str, into: str) -> str:
    """Fold one tag into another and delete the first. Every task wearing
    the first gets the second once. Same project only, root-local only.
    The card leads with how many tasks are retagged."""
    if _many(tag) or _many(into):
        return f"merge_tags {ONE_ACT.replace('id', 'name')}"
    pid, node = await _node(project_id)
    rows = await _vocab(pid, "tags")
    source = _one_named(rows, tag, "tag")
    target = _one_named(rows, into, "tag")
    if source.get("id") == target.get("id"):
        return "A tag cannot be merged into itself."
    refused = owner_refusal(source) or owner_refusal(target)
    if refused:
        return refused
    if _org_wide(source) or _org_wide(target):
        return _shared_entry_text(source if _org_wide(source) else target, "merge")
    sid = uuid_of(str(source.get("id")), "tag_id")
    tid = uuid_of(str(target.get("id")), "into")
    # The list's `task_count` excludes archived tasks; the merge's rewrite
    # does not (tags.py `_rewrite`). `/impact` counts with the merge's scope.
    hit = (await get(f"/projects/tags/{sid}/impact")) or {}
    worn = int(hit.get("tasks") or 0)
    impact = (
        f"{_plural(worn, 'task')} retagged {data(source.get('name'))} → "
        f"{data(target.get('name'))} · 1 tag deleted"
    )
    # HRD-9a: both tags are the space's, so the card names the space and N.
    space = await _space_of(pid, node)
    if not await _confirm(
        title="Merge these tags?",
        detail=_with_line(
            f"{data(source.get('name'))} into {data(target.get('name'))} in {space.words}",
            shared_vocab_line("tags", space),
        ),
        context=_guard_card(
            impact, {"from": data(source.get("name")), "into": data(target.get("name"))}
        ),
    ):
        return _not_confirmed()
    result = (await post(f"/projects/tags/{sid}/merge", {"into_tag_id": tid})) or {}
    return (
        f"Merged {data(result.get('merged') or source.get('name'))} into "
        f"{data(result.get('into') or target.get('name'))}; "
        f"{_plural(int(result.get('retagged') or 0), 'task')} retagged.\n  tag_id: {tid}"
    )


# ── Views, reports, attachments ──────────────────────────────────────────────


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def delete_view(project_id: str, view_name: str) -> str:
    """Delete a saved view, its hand-arranged order and every member's
    arrangement of it. The route counts both as it deletes and the receipt
    carries the numbers."""
    if _many(view_name):
        return f"delete_view {ONE_ACT.replace('id', 'name')}"
    pid, node = await _node(project_id)
    rows = ((await get(f"/projects/nodes/{pid}/views")) or {}).get("rows") or []
    row = _one_named(rows, view_name, "view")
    vid = uuid_of(str(row.get("id")), "view_id")
    impact = (
        "1 view deleted · its manual order and every member's arrangement of it go with it "
        "(the receipt carries the counts)"
    )
    if not await _confirm(
        title="Delete this view?",
        detail=f"{data(row.get('name'))} ({row.get('view_type')}) in {data(node.get('name'))}",
        context=_guard_card(impact, {"view": data(row.get("name")), "type": row.get("view_type")}),
    ):
        return _not_confirmed()
    result = (await delete(f"/projects/views/{vid}")) or {}
    cascaded = result.get("cascaded") or {}
    return (
        f"Deleted view {data(row.get('name'))}; {cascaded.get('positions', 0)} positions and "
        f"{cascaded.get('user_states', 0)} member arrangements went with it.\n  view_id: {vid}"
    )


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def report_delete(report_id: str) -> str:
    """Delete a saved report definition, with its schedule and recipients.
    The numbers it renders are not stored, so nothing else is lost."""
    if _many(report_id):
        return f"report_delete {ONE_ACT}"
    rid = uuid_of(report_id, "report_id")
    row = (await get(f"/projects/reports/{rid}")) or {}
    if row.get("can_delete") is False:
        # WS-27bn R5d (§9 Q12). The server computed the rule. Say it, and
        # show no card that the DELETE would refuse.
        return f"{REPORT_DELETE_REFUSED}\n  report_id: {rid}"
    scope = "the portfolio"
    if row.get("project_id"):
        _scope_id, scope_node = await _node(str(row.get("project_id")))
        scope = data(scope_node.get("name"))
    impact = "1 report deleted, with its schedule and recipient list"
    if not await _confirm(
        title="Delete this report?",
        detail=f"{data(row.get('name'))} · {scope}",
        context=_guard_card(impact, {"report": data(row.get("name")), "scope": scope}),
    ):
        return _not_confirmed()
    await delete(f"/projects/reports/{rid}")
    return f"Deleted report {data(row.get('name'))}.\n  report_id: {rid}"


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def delete_attachment(task_id: str, attachment_id: str) -> str:
    """Detach a file from a task. The bytes are kept, because the same
    file may hang off another task. attachment_id comes from task_detail.
    The card names the file."""
    if _many(attachment_id):
        return f"delete_attachment {ONE_ACT}"
    tid, task = await _task(task_id)
    aid = uuid_of(attachment_id, "attachment_id")
    files = ((await get(f"/projects/tasks/{tid}/attachments")) or {}).get("rows") or []
    row = next((f for f in files if str(f.get("attachment_id") or f.get("id")) == aid), None)
    if row is None:
        return f"{_ref(task)} has no attachment with that id. task_detail lists them."
    impact = f"1 file detached from {_ref(task)}; the bytes are kept"
    if not await _confirm(
        title="Detach this file?",
        detail=f"{data(row.get('name'))} from {_ref(task)}",
        context=_guard_card(impact, {"file": data(row.get("name")), "task": _ref(task)}),
    ):
        return _not_confirmed()
    await delete(f"/projects/tasks/{tid}/attachments/{aid}")
    return f"Detached {data(row.get('name'))} from {_ref(task)}.\n  full_id: {tid}"


# ── The member's own areas (WS-64 OP-6a, D-OP-9) ─────────────────────────────


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def rename_area(area: str, new_name: str) -> str:
    """Rename one of the member's own areas, the categories of their private
    tasks. area is its project_id from my_areas, or its exact name. The card
    shows the old name and the new name. Tasks in the area stay in it."""
    if _many(area):
        return f"rename_area {ONE_ACT.replace('id', 'area')}"
    row = await _my_area(area)
    aid = uuid_of(str(row.get("id")), "area")
    clean = _clean_area_name(new_name)
    if clean == str(row.get("name") or ""):
        return f"The area is already called {data(clean)}. Nothing changed.\n  area_id: {aid}"
    rows = ((await get("/projects/my/areas")) or {}).get("rows") or []
    key = _area_key(clean)
    twin = next(
        (r for r in rows if not r.get("archived") and str(r.get("id")) != aid
         and _area_key(r.get("name")) == key),
        None,
    )
    if twin is not None:
        return (
            f"You already have another area called {data(twin.get('name'))}. "
            f"Choose a different name.\n  area_id: {aid}"
        )
    held = int(row.get("open_tasks") or 0)
    impact = (
        f"1 area renamed {data(row.get('name'))} → {data(clean)} · "
        f"{held} open task{'' if held == 1 else 's'} in it, none moved"
    )
    if not await _confirm(
        title="Rename this area?",
        detail=f"{data(row.get('name'))} → {data(clean)}",
        context=_guard_card(impact, {"area": data(row.get("name")), "name": data(clean)}),
    ):
        return _not_confirmed()
    result = (await patch(f"/projects/my/areas/{aid}", {"name": clean})) or {}
    return f"Renamed the area to {data(result.get('name') or clean)}.\n  area_id: {aid}"


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def delete_area(area: str) -> str:
    """Delete one of the member's own areas. The route deletes an area that
    holds no task and no folder inside it. Any other area is archived and
    everything in it stays. The card says which, with the open count,
    and the receipt says which happened. area is its project_id from
    my_areas, or its exact name."""
    if _many(area):
        return f"delete_area {ONE_ACT.replace('id', 'area')}"
    row = await _my_area(area)
    aid = uuid_of(str(row.get("id")), "area")
    held = int(row.get("open_tasks") or 0)
    impact = (
        f"{held} open task{'' if held == 1 else 's'} in the area. "
        "An area with no task and no folder inside is deleted for good. "
        "Otherwise it is archived and everything stays. "
        "The receipt says which happened"
    )
    if not await _confirm(
        title="Delete this area?",
        detail=data(row.get("name")),
        context=_guard_card(impact, {"area": data(row.get("name"))}),
    ):
        return _not_confirmed()
    result = (await delete(f"/projects/my/areas/{aid}")) or {}
    tasks = int(result.get("tasks") or 0)
    if result.get("outcome") == "archived":
        return (
            f"Archived the area {data(row.get('name'))}. It held {tasks} "
            f"task{'' if tasks == 1 else 's'}, and they stay.\n  area_id: {aid}"
        )
    if result.get("outcome") == "deleted":
        return f"Deleted the empty area {data(row.get('name'))}.\n  area_id: {aid}"
    return f"Removed the area {data(row.get('name'))}.\n  area_id: {aid}"


# ── Nudge and attach (WS-64 OP-6c, D-OP-9) ───────────────────────────────────

#: The budget, the blocked types and the checks of a task file are in
#: ``task_files.py``, which ``create_task`` calls too (IMG-2). The names stay
#: here for the tests and the callers that import them.
TASK_FILE_BUDGET = task_files.TASK_FILE_BUDGET
BLOCKED_FILE_TYPES = task_files.BLOCKED_FILE_TYPES
_mb = task_files.mb


def _nudge_refusal(task: dict[str, Any], mine: dict[str, Any]) -> str:
    """The route's refusal for a task that nobody can be chased on, in the
    route's own words, said before the card. ``""`` when the nudge may go."""
    if task.get("completed_at"):
        return "This task is done. There is nobody to chase."
    person = mine.get("waiting_on") if isinstance(mine.get("waiting_on"), dict) else {}
    email = str(person.get("email") or "").strip()
    if not email:
        return (
            "You are not waiting on anybody for this task. set_my_overlay with "
            "waiting_on starts a chase."
        )
    if email.lower().startswith("agent:"):
        return (
            "An agent has no inbox to nudge. Agents are handed work by "
            "dispatch, not by a notification."
        )
    return ""


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def nudge_task(task_id: str) -> str:
    """Nudge the person the member is waiting on for a task. It sends ONE
    notification to their bell inside Metorite. It sends no email and no
    message, and it never repeats: one call is one nudge. The card names the
    person and the task. The route refuses a task that is done or that the
    member is not waiting on, and the refusal comes back in its words."""
    if _many(task_id):
        return f"nudge_task {ONE_ACT}"
    tid, task = await _task(task_id)
    try:
        mine = (await get(f"/projects/my/tasks/{tid}")) or {}
    except GatewayRefusal as exc:
        # A task that is not in the member's own lists holds no chase of theirs.
        if exc.status != 404:
            raise
        mine = {}
    refusal = _nudge_refusal(task, mine)
    if refusal:
        return f"{refusal}\n  full_id: {tid}"
    person = mine["waiting_on"]
    who = data(person.get("name") or person.get("email"))
    impact = (
        f"1 notification to {who} in their Metorite bell, about {_ref(task)} · "
        "no email, no message outside Metorite · one nudge, and it does not repeat"
    )
    rest: dict[str, Any] = {
        "person": who,
        "task": _ref(task),
        "sent as": "a notification in their bell only",
    }
    if mine.get("last_nudged_at"):
        rest["last nudged"] = _day(mine.get("last_nudged_at"))
    if not await _confirm(
        title="Nudge this person?",
        detail=f"{who} about {_ref(task)}",
        context=_guard_card(impact, rest),
    ):
        return _not_confirmed()
    result = (await post(f"/projects/tasks/{tid}/nudge")) or {}
    if not result.get("notified"):
        skipped = ", ".join(data(x) for x in result.get("skipped") or []) or who
        return (
            f"Nobody was told. {skipped} cannot open this task, so the nudge reached no one."
            f"\n  full_id: {tid}"
        )
    return (
        f"Nudged {who} about {_ref(task)}. They see it in their Metorite bell. "
        f"I sent no email.\n  full_id: {tid}"
    )


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def attach_to_task(task_id: str, file_name: str) -> str:
    """Attach a file that the member uploaded to THIS chat onto a task. Pass
    the file name that the upload message shows. The card names the file, its
    size and the task, because everyone who can open the task can open the
    file. One task holds 10 MB of files in all. A file over that, or of a
    blocked type such as .exe, is refused before the card."""
    if _many(task_id):
        return f"attach_to_task {ONE_ACT}"
    tid, task = await _task(task_id)
    got = await task_files.read_checked([file_name])
    if isinstance(got, str):
        return got
    [(name, content)] = got
    size = len(content)
    held = ((await get(f"/projects/tasks/{tid}/attachments")) or {}).get("rows") or []
    used = sum(int(f.get("size") or 0) for f in held)
    over = task_files.budget_refusal(got, used, _ref(task))
    if over:
        return over
    impact = (
        f"1 file of {_mb(size)} attached to {_ref(task)} · everyone who can open "
        "the task can open the file"
    )
    if not await _confirm(
        title="Attach this file?",
        detail=f"{data(name)} ({_mb(size)}) to {_ref(task)}",
        context=_guard_card(
            impact,
            {"file": data(name), "size": _mb(size), "task": _ref(task),
             "visible to": "everyone who can open the task"},
        ),
    ):
        return _not_confirmed()
    row = (
        await post_file(
            f"/projects/tasks/{tid}/attachments", "file", name, content, task_files.mime_of(name)
        )
    ) or {}
    return (
        f"Attached {data(row.get('name') or name)} to {_ref(task)}."
        f"\n  full_id: {tid}\n  attachment_id: {row.get('attachment_id')}"
    )


# ── Who can see a project (WS-64 OP-6b, D-OP-9, D-OP-11) ────────────────────


def grant_refusal(node: dict[str, Any]) -> str:
    """The server's "no" before a grant card, or ``""`` to go on.

    *node* is ``GET /projects/nodes/{id}``. Its ``can_write_grants`` and
    ``grant_refusal`` come from ``authority.attach_can_write_grants``, the rule
    and the 403 words of the two grant routes (D-OP-11). So the tool quotes the
    server and never decides who may act. Only an explicit ``False`` stops the
    tool. A row without the flag lets the tool go on, and the route decides.
    """
    if node.get("can_write_grants") is not False:
        return ""
    lines = [
        f"{REFUSED} The server says that this member may not change who can see "
        f"the project {data(node.get('name'))}. Nothing was done."
    ]
    said = str(node.get("grant_refusal") or "").strip()
    if said:
        lines.append(f"Gateway said: {data(said)}")
    lines.append(
        "Next: Tell the member what the gateway said. Do not try again, and do "
        "not try another tool for the same act."
    )
    return "\n".join(lines)


def _subject_or_refusal(tool: str, subject: str) -> tuple[str, str]:
    """``(subject, "")`` in its stored form, or ``("", refusal)``.

    The grammar is the ONE grant grammar of D12,
    ``acb_auth.permissions.normalize_grant_subject``, which the route also
    calls. The chat holds no copy of it.
    """
    from acb_auth.permissions import normalize_grant_subject

    try:
        return normalize_grant_subject(subject), ""
    except ValueError as exc:
        return "", (
            f"{REFUSED} {tool} could not read the subject, so nothing was done.\n"
            f"Gateway said: {data(str(exc))}\n"
            "Next: Pass org for everyone in the organization, group:<slug> for a "
            "group, or one member's email address. Then call the tool once more."
        )


def _me_as_subject(subject: str) -> str:
    """The word ``me`` as the address of the member. The session gives it."""
    if str(subject or "").strip().lower() == "me":
        return _client.current_user_email()
    return subject


async def _join_or_refusal(
    pid: str, node: dict[str, Any], subject: str, role: str, refused: str,
) -> tuple[bool, str]:
    """Is this write a Join, or what stops it? *refused* is the server's no to a
    grant of a person who is not a project admin."""
    if not refused:
        return False, ""
    joins, inside = await _may_join(pid, subject, role)
    if inside:
        return False, (
            f"You are in {data(node.get('name'))} already. Nothing changed."
            f"\n  project_id: {uuid_of(pid, 'project_id')}"
        )
    return joins, "" if joins else refused


async def _may_join(pid: str, subject: str, role: str) -> tuple[bool, bool]:
    """May the member join this project without a project admin, and are they in
    it already? (PJM-3.)

    The members read answers it: the project is open to everyone, and the
    member is not in it. The route decides again (``assert_may_add_grant``).
    """
    if subject != _client.current_user_email().strip().lower():
        return False, False
    if str(role or "").strip().lower() not in ("", "member"):
        return False, False
    pid = uuid_of(pid, "project_id")
    got = (await get(f"/projects/nodes/{pid}/members")) or {}
    is_open = bool(got.get("open_here") or got.get("open_above"))
    on, inside = bool(got.get("members_on")), bool(got.get("my_role"))
    return on and is_open and not inside, on and inside


def _unknown_group(subject: str, grants: dict[str, Any]) -> str:
    """A refusal when *subject* is ``group:<slug>`` and no such group exists.

    *grants* is ``GET /projects/nodes/{id}/grants``. Its ``groups`` come from
    the gateway (``core.org_groups``), the list that ``POST`` checks too, so
    the tool holds no copy of the directory. A payload without ``groups``
    lets the tool go on, and the route decides.
    """
    groups = grants.get("groups")
    if not subject.startswith("group:") or not isinstance(groups, list):
        return ""
    slug = subject.split(":", 1)[1]
    if any(str(g.get("slug") or "").lower() == slug for g in groups):
        return ""
    lines = [f"{REFUSED} There is no group called {data(slug)}, so nothing was done."]
    if groups:
        listed = ", ".join(
            f"{data(g.get('display_name'))} ({data('group:' + str(g.get('slug') or ''))})"
            for g in groups
        )
        lines.append(f"The groups are: {listed}.")
        lines.append(
            "Next: Ask the member which group they mean. Then call the tool once "
            "more with its group:<slug>."
        )
    else:
        lines.append("This organization has no groups.")
        lines.append(
            "Next: Tell the member. Pass org or one member's email address, or ask "
            "an admin to make the group first."
        )
    return "\n".join(lines)


#: The roles of a project member (WS-64 PJM-2, D-OP-18), as a card says them.
_ROLE_WORDS = {"member": "Member", "admin": "Project admin"}
_ROLE_IMPACT = {
    "member": "they can create, change, move and delete any task, and change the statuses",
    "admin": "they can also add and remove people, and archive or delete the project",
}


def _role_or_refusal(
    role: str, subject: str, grants: dict[str, Any],
) -> tuple[str, str]:
    """``(role, "")``, or ``("", refusal)``. An empty *role* sends none.

    ``admins`` is in the grants read only while the organization has project
    members, so its absence is the server's answer that a role does nothing.
    """
    clean = str(role or "").strip().lower()
    if not clean or (subject == "org" and clean == "member"):
        return "", ""
    if clean not in _ROLE_WORDS:
        return "", f"{REFUSED} role is member or admin, so nothing was done."
    if not isinstance(grants.get("admins"), list):
        return "", (
            f"{REFUSED} Project roles are not on for this organization yet, so nothing "
            "was done.\nNext: To let them see the project, call the tool with no role."
        )
    if subject == "org":
        return "", (
            f"{REFUSED} Everyone in the company cannot be a project admin, so nothing was "
            "done.\nNext: Ask the member which person or group gets the role."
        )
    return clean, ""


#: The clauses of a change from project admin to member (PJM-2, review 1).
LOWER_ROLE_IMPACT = (
    "they can no longer add or remove people, or archive or delete the project, "
    "unless they are an admin of the company. They still work on every task"
)
OWN_ROLE_CLAUSE = "This takes your own project admin role."


async def _member_rows(pid: str) -> list[dict[str, Any]]:
    """The rows of the members read, with ``last_admin`` and ``stays_admin``."""
    pid = uuid_of(pid, "project_id")
    return ((await get(f"/projects/nodes/{pid}/members")) or {}).get("rows") or []


_STAYS_ADMIN = {
    "lead": "this person leads the project. Choose another lead first",
    "above": "of a role on a project above it. Change it there",
    "group": "of a group that is a project admin here. Change the group",
}


def _stays_admin(pid: str, node: dict[str, Any], row: dict[str, Any]) -> str:
    """Why a lower role here changes nothing for this person, or ``""``.

    The members read says it (``members.stays_admin``), so the tool holds no
    copy of rule 3. A card that says otherwise tells a lie.
    """
    why = _STAYS_ADMIN.get(str(row.get("stays_admin") or ""))
    if not why:
        return ""
    return (
        f"{subject_words(str(row.get('subject') or ''))} stays a project admin of "
        f"{data(node.get('name'))}, because {why}. Nothing changed."
        f"\n  project_id: {uuid_of(pid, 'project_id')}"
    )


async def _change_role(
    pid: str, node: dict[str, Any], now: dict[str, Any], subject: str, role: str,
) -> str:
    """One card for a new role of a person or a group that has a grant."""
    pid = uuid_of(pid, "project_id")
    row = next((r for r in await _member_rows(pid)
                if str(r.get("grant_id")) == str(now.get("id"))), {})
    kept = _stays_admin(pid, node, row) if role == "member" else ""
    if kept:
        return kept
    path, who = await _project_path(node), subject_words(subject)
    impact = _ROLE_IMPACT[role] if role == "admin" else LOWER_ROLE_IMPACT
    own = f"{OWN_ROLE_CLAUSE} " if role == "member" and row.get("last_admin") else ""
    if not await _confirm(
        title="Change the role of this member?",
        detail=f"{path} · {who}: {_ROLE_WORDS[role]}",
        context=_guard_card(
            f"{own}the role changes: as a {_ROLE_WORDS[role].lower()}, {impact}",
            {"project": path, "person": who,
             "role": f"{_ROLE_WORDS[role]}, before {_ROLE_WORDS[now.get('role') or 'member']}",
             "covers": "this project and every sub-project under it"},
        ),
    ):
        return _not_confirmed()
    made = (await post(f"/projects/nodes/{pid}/grants", {"subject": subject, "role": role})) or {}
    return (
        f"{who} is now a {_ROLE_WORDS[role].lower()} of {path}."
        f"\n  project_id: {pid}\n  grant_id: {made.get('id')}"
    )


async def _sees_parent(node: dict[str, Any]) -> bool:
    """Can the member see the parent of *node*? A grant covers the subtree, so a
    member who sees the parent also sees *node* without a grant on it."""
    parent = node.get("parent_project_id")
    if not parent:
        return False
    parent_id = uuid_of(str(parent), "parent_project_id")
    try:
        await get(f"/projects/nodes/{parent_id}")
    except GatewayRefusal:
        return False
    return True


#: The impact clauses of a revoke that removes the last way in (OP-6b, fix
#: round 1). They come first on the card.
LAST_GRANT_CLAUSE = (
    "This is the last grant. Afterwards only a member who can see every "
    "project will see this project."
)
LOSE_SIGHT_CLAUSE = "You will lose sight of this project."


async def _revoke_warnings(
    node: dict[str, Any], row: dict[str, Any], grants: dict[str, Any],
) -> list[str]:
    """The clauses that go first on a revoke card, or ``[]``.

    *grants* is ``GET /projects/nodes/{id}/grants``. Its ``yours`` and
    ``you_see_all`` come from the gateway's own visibility. A sub-project
    stays in sight of each member who sees its parent, so the last-grant
    clause is for a top project only.
    """
    rows = grants.get("rows") or []
    others = [g for g in rows if str(g.get("id")) != str(row.get("id"))]
    clauses = []
    if not others and is_root(node):
        clauses.append(LAST_GRANT_CLAUSE)
    if (
        row.get("yours") is True
        and not grants.get("you_see_all")
        and not any(g.get("yours") is True for g in others)
        and not await _sees_parent(node)
    ):
        clauses.append(LOSE_SIGHT_CLAUSE)
    return clauses


async def _project_path(node: dict[str, Any]) -> str:
    """``«Space» / «Team» / «Project»``: the node and the parents the member
    can see, walked up through ``parent_project_id``. Capped, because a cycle
    is a database fault and not a reason to loop."""
    names = [data(node.get("name"))]
    current = node
    for _ in range(8):
        parent = current.get("parent_project_id")
        if not parent:
            break
        parent_id = uuid_of(str(parent), "parent_project_id")
        try:
            current = (await get(f"/projects/nodes/{parent_id}")) or {}
        except GatewayRefusal:
            break
        names.append(data(current.get("name")))
    return " / ".join(reversed(names))


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def grant_access(project_id: str, subject: str, role: str = "") -> str:
    """Let more people see a project and every sub-project under it. subject
    is org (everyone in the organization), group:<slug> (one group), one
    member's email address, or me to join an open project. ONE subject per call. role is member or admin (a
    project admin adds people). For a subject with access it changes the role.
    The card names the project path and who will see it. The server decides if
    the member may do it, and a refusal comes back in its words."""
    if _many(subject) or _many(project_id):
        return f"grant_access {ONE_ACT.replace('id', 'subject')}"
    clean, refused = _subject_or_refusal("grant_access", _me_as_subject(subject))
    if refused:
        return refused
    pid, node = await _node(project_id)
    refused = grant_refusal(node)
    joins, refused = await _join_or_refusal(pid, node, clean, role, refused)
    if refused:
        return refused
    grants = (await get(f"/projects/nodes/{pid}/grants")) or {}
    refused = _unknown_group(clean, grants)
    if refused:
        return refused
    wanted, refused = _role_or_refusal(role, clean, grants)
    if refused:
        return refused
    held = grants.get("rows") or []
    now = next((g for g in held if str(g.get("subject") or "").lower() == clean), None)
    if now is not None and wanted and wanted != (now.get("role") or "member"):
        return await _change_role(pid, node, now, clean, wanted)
    if now is not None:
        return (
            f"{subject_words(clean)} can already see {data(node.get('name'))} through a "
            f"grant on it. Nothing changed.\n  project_id: {pid}"
        )
    if not joins and isinstance(grants.get("admins"), list):
        # A project admin or an org admin may join too, and the server refuses
        # them nothing. The card must still say that they see it already.
        joins, _ = await _may_join(pid, clean, role)
    path = await _project_path(node)
    who = subject_words(clean)
    impact = (
        f"access widens: {who} will see {path} and every sub-project under it, "
        "with their tasks"
    )
    if joins:
        impact = (
            f"you join {path} and every sub-project under it. You can see it already, "
            "because it is open to everyone"
        )
    body = {"subject": clean}
    facts = {"project": path, "gives access to": who,
             "covers": "this project and every sub-project under it"}
    if wanted:
        body["role"] = wanted
    if clean != "org" and isinstance(grants.get("admins"), list):
        # With project members on, a grant with no role makes a member. The
        # card says what that person can do.
        given = wanted or "member"
        facts["role"] = _ROLE_WORDS[given]
        impact += f". Role: {_ROLE_IMPACT[given]}"
    if not await _confirm(
        title="Join this project?" if joins else "Change who can see this project?",
        detail=f"{path} · add {who}",
        context=_guard_card(impact, facts),
    ):
        return _not_confirmed()
    row = (await post(f"/projects/nodes/{pid}/grants", body)) or {}
    return (
        f"{who} can now see {path} and every sub-project under it."
        f"\n  project_id: {pid}\n  grant_id: {row.get('id')}"
    )


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def revoke_access(project_id: str, grant: str) -> str:
    """Remove one grant from a project. grant is a grant_id from
    project_access, or the grant's subject (org, group:<slug> or an email
    address). ONE grant per call. The card names the project path and whose
    access goes. grant me leaves the project. A person with another way in, such as another grant, keeps
    it. To change the audience, grant the new one with grant_access first, and
    then revoke the old one. The card warns when this is the last grant, or
    when the member loses sight of the project. The server decides if the
    member may change who can see the project."""
    if _many(grant) or _many(project_id):
        return f"revoke_access {ONE_ACT.replace('id', 'grant')}"
    pid, node = await _node(project_id)
    refused = grant_refusal(node)
    grants = (await get(f"/projects/nodes/{pid}/grants")) or {}
    rows = grants.get("rows") or []
    wanted = str(_me_as_subject(grant) or "").strip()
    row = next((g for g in rows if str(g.get("id") or "").lower() == wanted.lower()), None)
    if row is None:
        # Not a grant_id of this project, so read it as a subject. A value that
        # is neither finds no grant, and the answer below says so.
        clean, _bad = _subject_or_refusal("revoke_access", wanted)
        row = next(
            (g for g in rows if clean and str(g.get("subject") or "").lower() == clean), None
        )
    # PJM-3 (rule 9): Leave needs no project admin. `admins` is in the read of
    # the grants only while projects have members.
    mine = _client.current_user_email().strip().lower()
    own = (
        row is not None and str(row.get("subject") or "").lower() == mine
        # The owner never leaves a personal project. The server says so.
        and not node.get("personal")
    )
    members = isinstance(grants.get("admins"), list)
    if members and row is None and wanted.lower() == mine and not node.get("personal"):
        # A leave by a person whose way in is a group, or a project above.
        why = ("You see every project of the company" if grants.get("you_see_all") else
               "Your access comes another way, such as a group or a project above it")
        return (
            f"{data(node.get('name'))} has no grant for you by name, so there is nothing to "
            f"leave here. {why}. project_access shows who can see it.\n  project_id: {pid}"
        )
    if refused and not (own and members):
        return refused
    if row is None:
        return (
            f"{data(node.get('name'))} has no grant like that. project_access lists "
            f"its grants, each with a grant_id.\n  project_id: {pid}"
        )
    gid = uuid_of(str(row.get("id")), "grant")
    path = await _project_path(node)
    who = subject_words(str(row.get("subject") or ""))
    warnings = await _revoke_warnings(node, row, grants)
    if row.get("yours") is True and row.get("role") == "admin" and any(
        str(r.get("grant_id")) == gid and r.get("last_admin") for r in await _member_rows(pid)
    ):
        warnings.append(OWN_ROLE_CLAUSE)
    impact = " ".join([*warnings, (
        f"access narrows: {who} loses the access this grant gives to {path} and every "
        "sub-project under it. Another grant can still let some of them see it"
    )])
    if not await _confirm(
        title="Change who can see this project?",
        detail=f"{path} · remove {who}",
        context=_guard_card(
            impact,
            {"project": path, "takes access from": who,
             "covers": "this project and every sub-project under it"},
        ),
    ):
        return _not_confirmed()
    await delete(f"/projects/nodes/{pid}/grants/{gid}")
    return (
        f"Removed the grant of {who} on {path}."
        f"\n  project_id: {pid}\n  grant_id: {gid}"
    )


# ── The authority page of a project (WS-ALN ALN-4) ──────────────────────────

#: What the member reads for a 403 or a 404 of the authority routes. A 409
#: carries the route's own words (not published, or narrower than the project).
_PIN_REFUSALS = {
    403: "The server says that you may not change the authority page of this project.",
    404: "The project, the page or the pin was not found, or it is hidden from you.",
}


#: The answer while ``AUTHORITY_PINS_ORGS`` does not hold the org. The routes
#: answer 404, and a tool makes no card.
PINS_OFF = "Authority pages are not on for this organization yet. Nothing was changed."


async def _pins_or_off(pid: str) -> tuple[list[dict[str, Any]], str]:
    """``(pins, "")``, or ``([], PINS_OFF)`` when the flag is off. This read
    runs BEFORE any card. A 404 here, for a project the member just read, is
    the flag. Any other refusal is raised again."""
    pid = uuid_of(pid, "project_id")
    try:
        got = (await get(f"/projects/nodes/{pid}/authorities")) or {}
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 404:
            return [], PINS_OFF
        raise
    return got.get("rows") or [], ""


def _pin_refusal(exc: GatewayRefusal) -> str:
    """One plain sentence for a 403, 404 or 409 of the authority routes.

    Any other status is raised again for the shared wrapper.
    """
    status = getattr(exc, "status", None)
    if status in _PIN_REFUSALS:
        return f"{REFUSED} {_PIN_REFUSALS[status]} Nothing was changed."
    if status == 409:
        said = str(getattr(exc, "detail", "") or "").strip()
        return f"{REFUSED} {data(said) if said else 'The server refused the pin.'} Nothing was changed."
    raise exc


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def pin_authority(project_id: str, page_id: str) -> str:
    """Pin one published Knowledge page to a project as its authority: the
    page that holds the project's rules. page_id is the full id of a page.
    ONE page per call. The card names the project and the page id. The server
    decides if the member may pin. It refuses a page that is not published,
    and a page that fewer people can read than can see the project. A refusal
    comes back in one sentence."""
    if _many(page_id) or _many(project_id):
        return f"pin_authority {ONE_ACT.replace('id', 'page_id')}"
    page = uuid_of(page_id, "page_id")
    pid, node = await _node(project_id)
    refused = grant_refusal(node)
    if refused:
        return refused
    held, off = await _pins_or_off(pid)
    if off:
        return off
    same = next((r for r in held if str(r.get("page_id") or "").lower() == page), None)
    if same is not None:
        name = "a page hidden from you" if same.get("page_hidden") is True else data(same.get("title"))
        return (
            f"{name} is already the authority page of {data(node.get('name'))}. "
            f"Nothing changed.\n  project_id: {pid}\n  pin_id: {same.get('id')}"
        )
    path = await _project_path(node)
    impact = (
        f"a finding of {path} will quote this page to everyone who can see the "
        "project. The server refuses a page that fewer people can read"
    )
    if not await _confirm(
        title="Pin this page as the authority of the project?",
        detail=f"{path} · page {page}",
        context=_guard_card(
            impact,
            {"project": path,
             "covers": f"page {page} becomes the source of the rules of this project"},
        ),
    ):
        return _not_confirmed()
    try:
        row = (await post(f"/projects/nodes/{pid}/authorities", {"page_id": page})) or {}
    except GatewayRefusal as exc:
        return _pin_refusal(exc)
    name = "a page hidden from you" if row.get("page_hidden") is True else data(row.get("title"))
    return (
        f"{name} is now the authority page of {path}."
        f"\n  project_id: {pid}\n  pin_id: {row.get('id')}"
    )


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def unpin_authority(project_id: str, pin_id: str) -> str:
    """Remove one authority pin from a project. pin_id is a pin_id from
    project_authorities. ONE pin per call. The card names the project and the
    page title, and the title shows only when the member can read the page.
    The page itself stays. The server decides if the member may remove the
    pin, and a refusal comes back in one sentence."""
    if _many(pin_id) or _many(project_id):
        return f"unpin_authority {ONE_ACT.replace('id', 'pin_id')}"
    pid, node = await _node(project_id)
    refused = grant_refusal(node)
    if refused:
        return refused
    rows, off = await _pins_or_off(pid)
    if off:
        return off
    wanted = str(pin_id or "").strip().lower()
    row = next((r for r in rows if str(r.get("id") or "").lower() == wanted), None)
    if row is None:
        return (
            f"{data(node.get('name'))} has no pin like that. project_authorities lists "
            f"its pins, each with a pin_id.\n  project_id: {pid}"
        )
    pin = uuid_of(str(row.get("id")), "pin_id")
    path = await _project_path(node)
    name = "a page hidden from you" if row.get("page_hidden") is True else data(row.get("title"))
    impact = (
        f"{path} loses {name} as its authority page. A finding of the project "
        "stops quoting its rules to everyone who sees the project. The page itself stays"
    )
    if not await _confirm(
        title="Remove the authority page of this project?",
        detail=f"{path} · remove {name}",
        context=_guard_card(
            impact,
            {"project": path, "covers": f"{name} stops being the authority page of this project"},
        ),
    ):
        return _not_confirmed()
    try:
        await delete(f"/projects/nodes/{pid}/authorities/{pin}")
    except GatewayRefusal as exc:
        return _pin_refusal(exc)
    return f"Removed {name} as the authority page of {path}.\n  project_id: {pid}\n  pin_id: {pin}"


# ── WS-39 LP-1a: delete a project update ─────────────────────────────────────

#: The pages of updates that the delete reads to find the named one. Each
#: page holds :data:`inbox.UPDATES_PAGE_MAX` updates.
UPDATE_DELETE_PAGES = 10


async def _find_update(pid: str, wanted: str) -> tuple[dict[str, Any] | None, str]:
    """The live update *wanted* of a project, read page by page.

    Returns ``(row, "")``, or ``(None, "")`` when no page holds it, or
    ``(None, UPDATES_OFF)`` while the flag is off. Every call is a read.
    """
    pid = uuid_of(pid, "project_id")
    before = ""
    for _ in range(UPDATE_DELETE_PAGES):
        params: dict[str, Any] = {"limit": UPDATES_PAGE_MAX}
        if before:
            params["before"] = before
        try:
            got = (await get(f"/projects/nodes/{pid}/updates", params)) or {}
        except GatewayRefusal as exc:
            if getattr(exc, "status", None) == 404:
                return None, UPDATES_OFF
            raise
        for row in got.get("rows") or []:
            if str(row.get("id") or "").lower() == wanted:
                return row, ""
        before = str(got.get("next_before") or "")
        if not before:
            break
    return None, ""


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def delete_project_update(project_id: str, update_id: str) -> str:
    """Delete one update of a project. update_id is an update_id from
    list_project_updates. ONE update per call. The card names the project, the
    health, the author and the text. The update leaves the project and its
    list, and the app has no undo for it. The server decides if the member may
    delete it, and a refusal comes back in one sentence."""
    if _many(update_id) or _many(project_id):
        return f"delete_project_update {ONE_ACT.replace('id', 'update_id')}"
    pid, node = await _node(project_id)
    uid = uuid_of(update_id, "update_id")
    row, off = await _find_update(pid, uid)
    if off:
        return off
    name = data(node.get("name"))
    if row is None:
        return (
            f"{name} has no live update like that. list_project_updates lists its "
            f"updates, each with an update_id.\n  project_id: {pid}"
        )
    health = UPDATE_HEALTHS.get(str(row.get("health")), str(row.get("health")))
    refused = delete_refusal(row, "update of", name)
    if refused:
        return refused
    impact = (
        f"1 update ({health}) leaves {name} and its list of updates. The app has "
        "no undo for it"
    )
    if not await _confirm(
        title="Delete this project update?",
        detail=f"{name} · {health}",
        context=_guard_card(
            impact,
            {
                "project": name,
                "health": health,
                "author": data(row.get("author")),
                "body": str(row.get("body") or ""),
            },
        ),
    ):
        return _not_confirmed()
    await delete(f"/projects/nodes/{pid}/updates/{uid}")
    return (
        f"Deleted the update ({health}) of {name}.\n  project_id: {pid}\n"
        f"  update_id: {uid}"
    )


# ── One person decides (WS-ALN ALN-2a, D-OP-9) ──────────────────────────────

#: What the member reads for a 403, a 404 or a 409 of the answer route.
_DECISION_REFUSALS = {
    403: "The server says that a person must answer this decision.",
    404: "The decision was not found, or it does not name you.",
}
#: AP-9d: the key of a person ask whose answer is words (``decisions.REPLY_KEY``),
#: and the most characters of those words (``decisions.REASON_MAX``).
REPLY_KEY = "reply"
REPLY_MAX = 500


def _decision_refusal(exc: GatewayRefusal) -> str:
    """One plain sentence for a 403, 404, 409 or 422 of the answer route."""
    status = getattr(exc, "status", None)
    if status in _DECISION_REFUSALS:
        return f"{REFUSED} {_DECISION_REFUSALS[status]} Nothing was changed."
    if status == 409:
        said = str(getattr(exc, "detail", "") or "")
        late = "expired" in said
        why = "The decision expired." if late else "The decision already has an answer."
        return f"{REFUSED} {why} Nothing was changed."
    if status == 422:
        # AP-9d: the server's own words, never a guess of the cause.
        said = " ".join(str(getattr(exc, "detail", "") or "").split())
        return f"{REFUSED} {said or 'The server refused the answer.'} Nothing was changed."
    raise exc


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def answer_decision(decision_id: str, answer_key: str, reply: str = "") -> str:
    """Answer one decision that names the member. decision_id and the option
    keys come from my_decisions. ONE decision per call. For the key reply,
    reply holds the words. A run that no person watches cannot answer. The
    card shows the question, the answer and the task. The answer goes on the
    task as a comment, and runs no action. A refusal comes back in one
    sentence."""
    if no_person_present():
        return f"{REFUSED} {NO_PERSON_TEXT} Nothing was changed."
    if _many(decision_id):
        return f"answer_decision {ONE_ACT.replace('id', 'decision_id')}"
    did = uuid_of(decision_id, "decision_id")
    key = str(answer_key or "").strip()
    try:
        rows = ((await get("/projects/decisions")) or {}).get("decisions") or []
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 404:
            return DECISIONS_OFF
        raise
    row = next((r for r in rows if str(r.get("id") or "").lower() == did), None)
    if row is None:
        return (
            "No open decision like that waits for you. my_decisions lists them, "
            "each with a decision_id."
        )
    label = next(
        (str(o.get("label")) for o in row.get("options") or [] if o.get("key") == key), None
    )
    if label is None:
        keys = ", ".join(str(o.get("key")) for o in row.get("options") or [])
        return f"answer_key must be one of: {keys}. Nothing was done."
    # AP-9d: the words of a reply as the card fences them (one line, no
    # guillemets), so the route stores what the member read. Only the key reply
    # carries words.
    words = data(reply)[1:-1].strip()
    if not any(ch.isprintable() and not ch.isspace() for ch in words):
        words = ""  # invisible characters only are no words
    if words and key != REPLY_KEY:
        return f"reply holds words only for the answer_key {REPLY_KEY}. Nothing was done."
    if key == REPLY_KEY and not words and row.get("source", "person") == "person":
        return "A reply needs its words. Put them in reply. Nothing was done."
    if len(words) > REPLY_MAX:
        return f"reply is at most {REPLY_MAX} characters. Nothing was done."
    task = uuid_of(str(row.get("subject_id")), "task_id")
    try:
        title = data(((await get(f"/projects/tasks/{task}")) or {}).get("title"))
    except GatewayRefusal:
        title = f"task {task}"
    impact = (
        "your answer goes on the task as a comment that everyone who can open the task "
        "reads. It runs no action. The decision takes one answer"
    )
    if not await _confirm(
        title="Answer this decision?",
        detail=f"{title} · {data(label)}",
        context=_guard_card(
            impact,
            {
                "question": data(row.get("question")), "answer": data(label), "task": title,
                **({"reply": data(words)} if words else {}),
            },
        ),
    ):
        return _not_confirmed()
    body: dict[str, Any] = {"answer_key": key, **({"reason": words} if words else {})}
    try:
        await post(f"/projects/decisions/{did}/answer", body)
    except GatewayRefusal as exc:
        return _decision_refusal(exc)
    return f"Answered {data(row.get('question'))} with {data(label)}.{chr(10)}  decision_id: {did}"


# ── The member's own answer to an agent (SW-43c, agent_coordination.md §3.9) ─
#
# The member answered an outside agent's question on the task card. Until an
# agent reads the answer or posts after it, the member may take it back or
# change it. The two routes decide that window under the lock of the run
# (`filters.answer_changeable_sql`), so these tools only name the answer on
# the card and send the member's act. Neither tool answers an open question,
# and neither touches the answer to an archive request (EA3-40, D-OP-13).

#: The tool text while ``agent_answer_change_enabled`` is off. The gateway then
#: sends no ``answer`` key on a run, and both routes answer 404.
ANSWER_CHANGE_OFF = (
    "Changing an answer to an agent is not on in this organization yet. Nothing was changed."
)
#: The tool text while agent runs are off (``require_agent_runs`` answers 404).
ANSWER_RUNS_OFF = "Agent runs are off in this organization. Nothing was changed."
#: The words of the routes when an agent already read the answer or posted
#: after it (``agent_runs._ANSWER_STALE``). A pin test holds the copy.
ANSWER_READ = "The agent already has your answer. Send a comment instead."
#: SW-43b. The second step of a costly option on the run card (``agentRuns.ts``
#: ``ARE_YOU_SURE``). A pin test holds the copy.
ARE_YOU_SURE = "Are you sure?"
#: SW-120. The tool text when the live answer is the answer of the person
#: that the question named (``for``), not the member's.
ANSWER_NOT_YOURS = (
    "The answer on {name} came from the person that the question named, not from you."
    " Only that person's answer stands."
)
#: The tool text when the new answer is the answer that already stands.
ANSWER_SAME = "That is already your answer. Nothing was changed."
#: The tool text when one call both takes the answer back and gives a new one.
ANSWER_BOTH = (
    "Take the answer back, or give a new answer. One call does one of the two. "
    "Nothing was changed."
)
#: The most characters of the agent's question, and of the old answer, on a
#: card. Both are context: neither route writes them. So each is cut with an
#: ellipsis, and the card always fits under ``CARD_CLIP``. A long question of
#: an agent never makes the card refuse (SW-43c review, P2). The new answer
#: is the write, so it shows whole.
ANSWER_CARD_CONTEXT_MAX = 600


def _clip_context(text: Any) -> str:
    """*text* as one line of at most :data:`ANSWER_CARD_CONTEXT_MAX`
    characters, cut with an ellipsis when it is longer."""
    flat = " ".join(str(text or "").split())
    if len(flat) <= ANSWER_CARD_CONTEXT_MAX:
        return flat
    return f"{flat[: ANSWER_CARD_CONTEXT_MAX - 1]}…"


@dataclass(frozen=True)
class _LiveAnswer:
    """The member's live answer on one task: the task, the run, the answer and
    the question it answers, each as the gateway sent it."""

    task_id: str
    task: dict[str, Any]
    run: dict[str, Any]
    answer: dict[str, Any]
    question: dict[str, Any]


def _answer_words(activity: dict[str, Any]) -> str:
    """The words of the old answer, fenced and cut to the context size: its
    option labels, then its text."""
    content = activity.get("content") or {}
    parts = [str(label) for label in content.get("labels") or [] if str(label).strip()]
    body = str(content.get("body") or "").strip()
    if body:
        parts.append(body)
    return data(_clip_context(", ".join(parts))) if parts else "(no words)"


def _question_words(question: dict[str, Any]) -> str:
    """The agent's question, fenced and cut to the context size."""
    return question_lines((question.get("content") or {}).get("body"), ANSWER_CARD_CONTEXT_MAX)


def _options_of(question: dict[str, Any]) -> list[dict[str, Any]]:
    meta = question.get("signal_metadata") or {}
    return [o for o in meta.get("options") or [] if isinstance(o, dict) and o.get("id")]


def _option_list(options: list[dict[str, Any]]) -> str:
    return ", ".join(f"{data(o.get('label'))} (id {data(o.get('id'))})" for o in options)


async def _answered_by_another(run: dict[str, Any], me: str) -> bool:
    """SW-120. True when the live answer of *run* is a prompt of another
    person: the person that the question named in ``for``. That answer is the
    run's answer, and only its author's words stand, so the member's tool
    says so and never says "the agent already has your answer"."""
    rid = uuid_of(run.get("id"), "run_id")
    aid = str((run.get("answer") or {}).get("id") or "").lower()
    got = (await get(f"/projects/agent-runs/{rid}")) or {}
    for act in got.get("activities") or []:
        if isinstance(act, dict) and str(act.get("id")).lower() == aid:
            by = str(act.get("actor") or "").strip().lower()
            return bool(by) and by != me
    return False


async def _live_answer(task_id: str) -> _LiveAnswer | str:
    """The member's live answer on *task_id*, or the one sentence that says
    why no change can go. Every call here is a read, and a read of a member
    closes no window (``agent_runs._reads_for_member``)."""
    tid, task = await _task(task_id)
    name = _ref(task)
    try:
        page = (await get(f"/projects/tasks/{tid}/agent-runs")) or {}
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 404:
            return ANSWER_RUNS_OFF
        raise
    rows = [r for r in page.get("rows") or [] if isinstance(r, dict)]
    if rows and not any("answer" in r for r in rows):
        return ANSWER_CHANGE_OFF
    answered = [r for r in rows if isinstance(r.get("answer"), dict)]
    if not answered:
        return f"No answer of a member waits for an agent on {name}. Nothing was changed."
    me = _client.current_user_email().strip().lower()
    mine = [r for r in answered if str(r.get("member_email") or "").strip().lower() == me]
    if not mine:
        return (
            f"{REFUSED} The answer on {name} is on the agent run of another member. Only "
            "that member changes it. Nothing was changed."
        )
    run = next((r for r in mine if r["answer"].get("changeable") is True), None)
    if run is None:
        if await _answered_by_another(mine[0], me):
            return f"{REFUSED} {ANSWER_NOT_YOURS.format(name=name)} Nothing was changed."
        return f"{REFUSED} {ANSWER_READ} Nothing was changed."
    rid = uuid_of(run.get("id"), "run_id")
    aid = uuid_of(run["answer"].get("id"), "answer_id")
    got = (await get(f"/projects/agent-runs/{rid}")) or {}
    acts = {str(a.get("id")).lower(): a for a in got.get("activities") or []
            if isinstance(a, dict)}
    answer = acts.get(aid)
    question = acts.get(str((answer or {}).get("in_reply_to") or "").lower())
    if answer is None or question is None:
        return (
            f"{REFUSED} The agent run of {name} is too long to read here. Change the answer "
            f"on the task card: /projects?task={tid}. Nothing was changed."
        )
    if (question.get("content_metadata") or {}).get("request"):
        return (
            f"{REFUSED} This answer is to a request to archive {name}. That answer changes "
            f"on the task card only: /projects?task={tid}. Nothing was changed."
        )
    return _LiveAnswer(tid, task, run, answer, question)


def _change_refusal(exc: GatewayRefusal) -> str:
    """One plain sentence for a 403, 404, 409 or 422 of the two answer routes."""
    status = getattr(exc, "status", None)
    said = str(getattr(exc, "detail", "") or "")
    if status == 404:
        return f"{REFUSED} The server found no answer to change. Nothing was changed."
    if status == 403:
        return (
            f"{REFUSED} The server says that only the member of this agent run changes "
            "its answer. Nothing was changed."
        )
    if status == 409 and "already has your answer" in said:
        return f"{REFUSED} {ANSWER_READ} Nothing was changed."
    if status == 409:
        return (
            f"{REFUSED} This answer is no longer the live answer, and the question may "
            "be open again. Read the task card. Nothing was changed."
        )
    if status == 422:
        return f"{REFUSED} The new answer is not an option of the question. Nothing was changed."
    raise exc


def _new_answer(
    question: dict[str, Any], option: str, text: str,
) -> tuple[list[str], list[dict[str, Any]], str] | str:
    """``(option ids, the options, text)`` of a new answer, or the refusal.

    *option* is an id or a label of the question, matched whole and without
    case. A question that takes many options also takes a comma list. Each
    name must match one option, and never the first of two."""
    options = _options_of(question)
    wanted = " ".join(str(option or "").split())
    body = str(text or "").strip()
    if not wanted and not body:
        listed = f" The options are: {_option_list(options)}." if options else ""
        return (
            f"Give the new answer: an option of the question, a text, or both.{listed} "
            "Nothing was changed."
        )
    if not wanted:
        return [], [], body
    if not options:
        return "This question has no options. Give the new answer as a text. Nothing was changed."

    def named(name: str) -> list[dict[str, Any]]:
        key = name.lower()
        return [o for o in options if key in (
            str(o.get("id")).lower(), " ".join(str(o.get("label") or "").split()).lower())]

    many = bool((question.get("signal_metadata") or {}).get("allow_multiple"))
    names = [wanted] if named(wanted) or not many else [
        p.strip() for p in wanted.split(",") if p.strip()]
    picked: list[dict[str, Any]] = []
    for name in names:
        found = named(name)
        if len(found) != 1:
            why = "matches no option" if not found else "matches two options"
            return (
                f"{data(name)} {why}. The options are: {_option_list(options)}. "
                "Nothing was changed."
            )
        if found[0] not in picked:
            picked.append(found[0])
    if len(picked) > 1 and not many:
        return "This question takes one option. Nothing was changed."
    return [str(o["id"]) for o in picked], picked, body


@dataclass(frozen=True)
class _ChangeCard:
    """One card of :func:`change_agent_answer`: what the member reads, what
    goes on the wire after the approve, and the receipt."""

    title: str
    detail: str
    context: str
    body: dict[str, Any]
    receipt: str


def _withdraw_card(live: _LiveAnswer) -> _ChangeCard:
    name, words = _ref(live.task), _answer_words(live.answer)
    impact = (
        "1 answer leaves the agent run. The question is open again on the task card, "
        "and the agent sees that you took the answer back"
    )
    return _ChangeCard(
        title="Take back your answer?",
        detail=f"{name} · {words}",
        context=_guard_card(impact, {
            "task": name,
            "agent question": _question_words(live.question),
            "answer": words,
            "undo": "answer the question again on the task card",
        }),
        body={},
        receipt=(f"Took back your answer {words} on {name}. The question is open again "
                 "on the task card."),
    )


def _replace_card(live: _LiveAnswer, option: str, text: str) -> _ChangeCard | str:
    new = _new_answer(live.question, option, text)
    if isinstance(new, str):
        return new
    selected, picked, body = new
    old = live.answer.get("content") or {}
    if selected == list(old.get("selected") or []) and body == str(old.get("body") or "").strip():
        return ANSWER_SAME
    name = _ref(live.task)
    words = ", ".join([data(o.get("label")) for o in picked] + ([data(body)] if body else []))
    rows: dict[str, Any] = {
        "task": name, "agent question": _question_words(live.question), "answer": words}
    costly = [data(o.get("label")) for o in picked if o.get("confirm") is True]
    if costly:
        rows["note"] = (
            f"{ARE_YOU_SURE} The agent marked {', '.join(costly)} as a costly choice, such "
            "as a stop or a restart. Approve only if you are sure."
        )
    impact = (
        "1 answer changes. The agent reads the new answer and not the old one. You may "
        "change it again until the agent reads it"
    )
    sent: dict[str, Any] = {}
    if selected:
        sent["selected"] = selected
    if body:
        sent["body"] = body
    return _ChangeCard(
        title=f"{ARE_YOU_SURE} Change your answer?" if costly else "Change your answer?",
        detail=f"{name} · {words}",
        context=_fields_block(rows, before={"answer": _answer_words(live.answer)},
                              lead="impact: " + " ".join(impact.split())),
        body=sent,
        receipt=f"Changed your answer on {name} to {words}. The agent reads the new answer.",
    )


async def _send_change(live: _LiveAnswer, body: dict[str, Any], withdraw: bool) -> None:
    """The one write of :func:`change_agent_answer`, after the card. The key is
    new for each approve, so a second act needs a second card."""
    rid = uuid_of(live.run.get("id"), "run_id")
    sent = {"answer_id": uuid_of(live.answer.get("id"), "answer_id"),
            "idempotency_key": uuid.uuid4().hex, **body}
    if withdraw:
        await post(f"/projects/agent-runs/{rid}/answer/withdraw", sent)
    else:
        await post(f"/projects/agent-runs/{rid}/answer/replace", sent)


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def change_agent_answer(
    task_id: str, option: str = "", answer: str = "", withdraw: bool = False,
) -> str:
    """Take back or change the member's own answer to an outside agent's
    question on one task, before the agent reads it. ONE task per call. With
    withdraw true, the answer goes back, and the question is open again on
    the task card. Else option names an option of the question by its label
    or id, and answer is a text that may go with it. With neither, the tool
    lists the options and changes nothing. A run that no person watches
    cannot do this, and the tool refuses it before any read. The card shows
    the question and the answer. An option that the agent marked as costly
    puts "Are you sure?" on the card. When the agent already read the answer,
    the server refuses, and the member sends a comment instead."""
    if no_person_present():
        return f"{REFUSED} {NO_PERSON_TEXT} Nothing was changed."
    if _many(task_id):
        return f"change_agent_answer {ONE_ACT.replace('id', 'task_id')}"
    if withdraw and (str(option or "").strip() or str(answer or "").strip()):
        return ANSWER_BOTH
    live = await _live_answer(task_id)
    if isinstance(live, str):
        return live
    card = _withdraw_card(live) if withdraw else _replace_card(live, option, answer)
    if isinstance(card, str):
        return card
    if not await _confirm(title=card.title, detail=card.detail, context=card.context):
        return _not_confirmed()
    try:
        await _send_change(live, card.body, withdraw)
    except GatewayRefusal as exc:
        return _change_refusal(exc)
    tid = uuid_of(live.task_id, "task_id")
    return f"{card.receipt}\n  link: /projects?task={tid}\n  full_id: {tid}"


# ── A person accepts agent work (SW-18c, agent_coordination.md SW-18c) ──────
#
# The route of SW-18a and SW-18b decides: `POST /projects/tasks/{id}/agent-review`.
# The tool reads the wait from the task (`agent_review`, G1), refuses before
# the card where the read says no, shows ONE card, and quotes the route after
# it. No run input: the route picks the run. No key: the conditional clear of
# the route lets one decision through, and a second gets 409 `not_waiting`.

#: The two decisions of the route (``agent_review.AgentReviewIn``).
REVIEW_APPROVE = "approve"
REVIEW_REQUEST_CHANGES = "request_changes"
#: The longest comment, after the trim (``agent_review.MAX_CHANGES_COMMENT``).
#: A pin test holds the copy.
REVIEW_COMMENT_MAX = 4_000
#: The tool text while ``agent_review_enabled`` is off. The route then answers
#: 404 "Not Found", and the task read has no ``agent_review`` key.
REVIEW_OFF = "Agent review is not on in this organization. Nothing was changed."
#: The words of the 403 of the route (``authority.AGENT_REVIEW_REFUSED``). A
#: pin test holds the copy.
REVIEW_REFUSED = "Only the reviewer of this task or the project lead can approve the agent's work."
#: The run statuses that an approve closes while the agent still works (G5).
_REVIEW_LIVE_RUN = frozenset({"in_progress", "awaiting"})
#: One sentence for each plain 409 code of the route. A 409 of SW-18b carries
#: its own ``message``, and the tool quotes it.
_REVIEW_CODES = {
    "not_waiting": (
        "The task no longer waits for review. A person decided it, or moved it."
    ),
    "no_done_status": (
        "The statuses of this task have no done status. Ask a project lead to add one."
    ),
}


def _review_refusal(exc: GatewayRefusal) -> str:
    """One plain sentence for each refusal of the review route, after the
    card. A 5xx is raised again for the shared wrapper."""
    status = getattr(exc, "status", None)
    said = str(getattr(exc, "detail", "") or "").strip()
    if status == 404 and said.lower() == "not found":
        return REVIEW_OFF
    if status == 404:
        return f"{REFUSED} The server found no such task. Nothing was changed."
    if status == 412:
        return (f"{REFUSED} The task changed after the card. Read it again. "
                "Nothing was changed.")
    if status == 403:
        why = data(said) if said else REVIEW_REFUSED
        return f"{REFUSED} {why} Nothing was changed."
    if status == 409:
        why = _REVIEW_CODES.get(said) or (data(said) if said else "The server refused it.")
        return f"{REFUSED} {why} Nothing was changed."
    if status == 422:
        return (f"{REFUSED} The server refused the decision or the comment. "
                "Nothing was changed.")
    raise exc


def _review_args(decision: str, comment: str) -> tuple[str, str] | str:
    """``(decision, comment)`` as the route takes them, or the refusal."""
    chosen = str(decision or "").strip().lower().replace(" ", "_")
    if chosen not in (REVIEW_APPROVE, REVIEW_REQUEST_CHANGES):
        return "decision must be approve or request_changes. Nothing was changed."
    words = str(comment or "").replace("\x00", "").strip()
    if chosen == REVIEW_APPROVE and words:
        return ("An approve takes no comment. To send the work back with a comment, "
                "use request_changes. Nothing was changed.")
    if chosen == REVIEW_REQUEST_CHANGES and not words:
        return ("A request for changes needs a comment that tells the agent what to "
                "change. Nothing was changed.")
    if len(words) > REVIEW_COMMENT_MAX:
        return (f"The comment holds at most {REVIEW_COMMENT_MAX} characters. "
                "Nothing was changed.")
    return chosen, words


async def _live_review_run(task_id: str) -> bool:
    """True when the open run of the task still works (G5). A 404 of the read
    means that agent runs are off, so no run line shows."""
    tid = uuid_of(task_id, "task_id")
    try:
        page = (await get(f"/projects/tasks/{tid}/agent-runs")) or {}
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 404:
            return False
        raise
    return any(
        isinstance(r, dict) and str(r.get("status") or "") in _REVIEW_LIVE_RUN
        for r in page.get("rows") or []
    )


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def approve_agent_work(task_id: str, decision: str, comment: str = "") -> str:
    """Decide the agent work that waits for review on ONE task: approve it, or
    send it back with request_changes. decision is approve or
    request_changes. comment is required for request_changes: it tells the
    agent what to change. An approve takes no comment. Only the reviewer of
    the task or a project lead decides. A run that no person watches cannot
    decide, and the tool refuses it before any read. The card shows the task,
    the decision and the comment. An approve closes the agent run, so the
    card says "Are you sure?" while that run still works."""
    if no_person_present():
        return f"{REFUSED} {NO_PERSON_TEXT} Nothing was changed."
    if _many(task_id):
        return f"approve_agent_work {ONE_ACT.replace('id', 'task_id')}"
    args = _review_args(decision, comment)
    if isinstance(args, str):
        return args
    chosen, words = args
    tid, task = await _task(task_id)
    name = _ref(task)
    wait = task.get("agent_review")
    if not isinstance(wait, dict):
        return (f"{name} does not wait for a person to review agent work, or agent "
                "review is not on. Nothing was changed.")
    if wait.get("can_decide") is not True:
        return f"{REFUSED} {REVIEW_REFUSED} Nothing was changed."
    live = chosen == REVIEW_APPROVE and await _live_review_run(tid)
    rows: dict[str, Any] = {"task": name}
    if chosen == REVIEW_APPROVE:
        rows["decision"] = "approve"
        # SW-18g (task 6005): "any open run", because the card cannot know which
        # run states the route closes. The route closes each open run.
        impact = ("1 task moves to done, and any open agent run of the task closes. "
                  "The chat cannot undo it")
        title = "Approve the agent's work?"
        if live:
            rows["note"] = (f"{ARE_YOU_SURE} The agent run of this task still works. "
                            "Approve closes it.")
            title = f"{ARE_YOU_SURE} {title}"
    else:
        rows["decision"] = "request changes"
        rows["comment"] = data(words)
        # SW-18g (task 6005): the card names no run effect. Whether a run wakes
        # depends on the gateway, so the result text says it after the decision.
        impact = "1 task goes back to a work status, with your comment"
        title = "Send the work back to the agent?"
    if wait.get("reviewer"):
        rows["reviewer"] = data(wait.get("reviewer"))
    if not await _confirm(title=title, detail=f"{name} · {rows['decision']}",
                          context=_guard_card(impact, rows)):
        return _not_confirmed()
    body: dict[str, Any] = {"decision": chosen}
    if chosen == REVIEW_REQUEST_CHANGES:
        body["comment"] = words
    version = str(task.get("updated_at") or "").strip()
    try:
        got = (await post(f"/projects/tasks/{tid}/agent-review", body,
                          headers={"If-Match": version} if version else None)) or {}
    except GatewayRefusal as exc:
        return _review_refusal(exc)
    if chosen == REVIEW_APPROVE:
        said = f"Approved the agent's work on {name}. The task is done."
    elif got.get("woken"):
        said = (f"Sent the work on {name} back to the agent. The agent reads your "
                "comment on its run.")
    else:
        said = (f"Sent the work on {name} back to a work status. No agent run woke, so "
                "your comment is on the task.")
    return f"{said}\n  link: /projects?task={tid}\n  full_id: {tid}"


# ── One person asks one person (WS-AP AP-10a, waiting_on_me.md §7.2) ─────────

#: What the member reads when either wait flag is off (the routes answer 404).
WAITS_OFF = "Waiting asks are not on for this organization."


def _ask_refusal(exc: GatewayRefusal) -> str:
    """One plain sentence for a refused ask or withdraw. It holds no number
    (V6, ALN-Q5). The tool reads the status and the route's words, because
    the client keeps the message and not the error code."""
    status = getattr(exc, "status", None)
    said = str(getattr(exc, "detail", "") or "").lower()
    if status == 404 and said.strip() == "not found":
        return WAITS_OFF
    if status == 403:
        return f"{REFUSED} A person must ask. Nothing was changed."
    if status == 404 and said.strip() == "ask not found":
        return f"{REFUSED} The ask is not yours, or it is already gone. Nothing was changed."
    if status == 404:
        return f"{REFUSED} The task was not found, or it is hidden from you. Nothing was changed."
    if status == 422 and "cannot open" in said:
        return (
            f"{REFUSED} This person cannot open the task. Share the project with "
            "them first. Nothing was changed."
        )
    if status == 422 and "yourself" in said:
        return f"{REFUSED} The addressee is you. Ask another person. Nothing was changed."
    if status == 409 and "already wait" in said:
        return f"{REFUSED} You already wait on this person here. Nothing was changed."
    if status == 409:
        return f"{REFUSED} The ask is already closed. Nothing was changed."
    if status == 429:
        return f"{REFUSED} You asked enough people today. Try again tomorrow. Nothing was changed."
    if status == 422:
        words = "".join(ch for ch in said if not ch.isdigit())
        return f"{REFUSED} The server did not accept the ask: {data(words)}. Nothing was changed."
    raise exc


async def _asks_of_task(task: str) -> dict[str, Any] | str:
    """The asks read of one task, or one sentence for the member. The flag
    guards answer 404 "Not Found" and a missing task answers "Task not found".
    No ``asks`` key means that WAITING_ORGS is off."""
    try:
        got = (await get("/projects/decisions", params={"task_id": task})) or {}
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) != 404:
            raise
        if str(getattr(exc, "detail", "") or "").strip().lower() == "task not found":
            return f"{REFUSED} The task was not found, or it is hidden from you. Nothing was changed."
        return WAITS_OFF
    return got if "asks" in got else WAITS_OFF


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def ask_person(
    task_id: str,
    addressee: str,
    question: str,
    choices: list[dict[str, str]] | None = None,
    due_at: str | None = None,
) -> str:
    """Ask one member a question about one task. ONE task per call. The
    addressee is an email, never a name: find the email with people_for. The
    question is plain words. choices is nothing, or two to three {key, label}
    rows. due_at is an ISO time with a zone. A run that no person watches
    cannot ask, and the tool refuses it before any card. The card shows the
    addressee, the question, each choice, the due date and the task. Only the
    addressee reads the question while the ask is open. Other readers of the
    task see only that the member waits on that person. An answer puts the
    question and the answer on the task as a comment. The server takes the
    asker from the session, and it refuses a person who cannot open the task."""
    if no_person_present():
        return f"{REFUSED} {NO_PERSON_TEXT} Nothing was changed."
    if _many(task_id):
        return f"ask_person {ONE_ACT.replace('id', 'task_id')}"
    task = uuid_of(task_id, "task_id")
    who = str(addressee or "").strip()
    words = str(question or "").strip()
    if not who or not words:
        return "ask_person needs an addressee and a question. Nothing was done."
    if "@" not in who:
        # AP-10a review: a name or a guess reaches the server as an address,
        # and its refusal ("share the project") sends the member the wrong way.
        return (
            "ask_person needs the email of the addressee, not a name. Find the "
            "email with people_for, then ask again. Nothing was done."
        )
    probe = await _asks_of_task(task)
    if isinstance(probe, str):
        return probe
    try:
        title = data(((await get(f"/projects/tasks/{task}")) or {}).get("title"))
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 404:
            return f"{REFUSED} The task was not found, or it is hidden from you. Nothing was changed."
        raise
    # AP-Q5 (owner, 2026-11-29): the question stays with the two parties until
    # an answer. The answer then puts the question and the answer on the task.
    impact = (
        "Only this person reads your question now. Other readers of the task see "
        "that you wait on them. When they answer, the question and the answer go "
        "on the task as a comment. The person gets 1 bell row and can answer or "
        "say it is not them"
    )
    # AP-10a review: the card shows all that the addressee gets. A picked
    # label goes on the task in the answer comment, so the member sees it here.
    shown: dict[str, Any] = {"person": data(who), "question": data(words)}
    if choices:
        shown["options"] = ", ".join(
            data(c.get("label") if isinstance(c, dict) else c) for c in choices
        )
    if due_at:
        shown["due"] = data(due_at)
    shown["task"] = title
    if not await _confirm(
        title="Ask this person?",
        detail=f"{data(who)} · {title}",
        context=_guard_card(impact, shown),
    ):
        return _not_confirmed()
    body: dict[str, Any] = {"addressee": who, "question": words}
    if choices:
        body["choices"] = choices
    if due_at:
        body["due_at"] = str(due_at)
    try:
        await post(f"/projects/tasks/{task}/asks", body)
    except GatewayRefusal as exc:
        return _ask_refusal(exc)
    return f"Asked {data(who)} about {title}.{chr(10)}  task_id: {task}"


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def withdraw_ask(task_id: str, ask_id: str | None = None) -> str:
    """Withdraw one open ask of the member on ONE task. The tool reads the
    asks of the member on the task. With no ask_id and one open ask, it takes
    that ask. With several, it lists them, and the member says which, so call
    it again with an ask_id. A run that no person watches cannot withdraw, and
    the tool refuses it before any card. The card shows the task and the
    addressee. The server refuses an ask that is not yours or that is closed."""
    if no_person_present():
        return f"{REFUSED} {NO_PERSON_TEXT} Nothing was changed."
    if _many(task_id) or (ask_id and _many(ask_id)):
        return f"withdraw_ask {ONE_ACT.replace('id', 'task_id and ask_id')}"
    task = uuid_of(task_id, "task_id")
    aid = uuid_of(ask_id, "ask_id") if ask_id else ""
    got = await _asks_of_task(task)
    if isinstance(got, str):
        return got
    asks = got.get("asks") or []
    if not aid:
        if not asks:
            return "You have no open ask on this task. Nothing was changed."
        if len(asks) > 1:
            rows = chr(10).join(
                f"  ask_id: {a.get('id')} · {data(a.get('decider'))}" for a in asks
            )
            return f"You have {len(asks)} open asks on this task. Call again with one ask_id:{chr(10)}{rows}"
        aid = str(asks[0].get("id") or "").lower()
    row = next((a for a in asks if str(a.get("id") or "").lower() == aid), None)
    if row is None:
        return f"{REFUSED} The ask is not yours, or it is already gone. Nothing was changed."
    try:
        title = data(((await get(f"/projects/tasks/{task}")) or {}).get("title"))
    except GatewayRefusal:
        title = f"task {task}"
    aid = uuid_of(row.get("id"), "ask_id")
    person = data(row.get("decider"))
    if not await _confirm(
        title="Withdraw this ask?",
        detail=f"{person} · {title}",
        context=_guard_card(
            "1 open ask closes. You no longer wait on this person. Their bell row "
            "closes. Nothing goes on the task",
            {"person": person, "task": title},
        ),
    ):
        return _not_confirmed()
    try:
        await post(f"/projects/asks/{aid}/withdraw")
    except GatewayRefusal as exc:
        return _ask_refusal(exc)
    return f"Withdrew the ask.{chr(10)}  ask_id: {aid}"


# ── Who gets a report, and when (WS-64 OP-6d, D-OP-9) ───────────────────────


async def _report_for_change(report_id: str, tool: str) -> tuple[str, dict[str, Any], str]:
    """``(id, report, "")`` when the member may change the report, else
    ``("", {}, refusal)``. The server decides: ``can_edit`` is its answer
    (``reports._report_dict``, one rule with the 403 of the three routes).
    Only an explicit ``False`` stops the tool. A report without the flag lets
    the tool go on, and the route decides."""
    if _many(report_id):
        return "", {}, f"{tool} {ONE_ACT}"
    rid = uuid_of(report_id, "report_id")
    report = (await get(f"/projects/reports/{rid}")) or {}
    if report.get("can_edit") is False:
        return "", {}, f"{REPORT_CHANGE_REFUSED}\n  report_id: {rid}"
    return rid, report, ""


def _path_address(value: str) -> str:
    """A recipient address as ONE path segment of the delete route. A slash, a
    dot-dot or a query mark cannot ride in it."""
    raw = str(value or "").strip().lower()
    if "@" not in raw or any(c in raw for c in "/\\?#% \t\n"):
        raise GatewayRefusal("A recipient must be an email address.")
    return quote(raw, safe="@")


async def _recipient_rows(report_id: str) -> list[str]:
    rid = uuid_of(report_id, "report_id")
    payload = (await get(f"/projects/reports/{rid}/recipients")) or {}
    return [str(r.get("recipient") or "").lower() for r in payload.get("recipients") or []]


async def _recipient_address(value: str) -> str:
    """An address as typed, or the one person a name means. A report goes to a
    person, so an ``agent:`` value gets the route's own sentence."""
    address = await _resolve_assignee_name(value)
    if address.startswith("agent:"):
        raise GatewayRefusal("A report goes to a person, never to an agent.")
    return address


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def add_report_recipient(report_id: str, recipient: str) -> str:
    """Add ONE person to the list that receives a saved report by email.
    recipient is a member's email address, or a name that matches one person.
    The card names the address, the name, the report and its schedule. Only
    the author of the report or an admin may change the list, and only a
    person the directory knows can be added. A refusal comes back in the
    words of the server. Delivery may be switched off, and the card says so."""
    if _many(recipient):
        return f"add_report_recipient {ONE_ACT.replace('id', 'recipient')}"
    rid, report, refused = await _report_for_change(report_id, "add_report_recipient")
    if refused:
        return refused
    rid = uuid_of(rid, "report_id")
    email = await _recipient_address(recipient)
    held = await _recipient_rows(rid)
    if email in held:
        return (
            f"{data(email)} already receives {data(report.get('name'))}. Nothing changed."
            f"\n  report_id: {rid}"
        )
    name = (await _names_of([email])).get(email)
    who = f"{data(name)} ({data(email)})" if name else f"{data(email)} (not in the directory)"
    when = (
        SCHEDULE_WORDS.get(str(report.get("schedule")), "on its schedule")
        if report.get("enabled")
        else "not scheduled"
    )
    impact = (
        f"1 person joins the list of {data(report.get('name'))}, which has {len(held)} now. "
        f"Each report is rendered with their own access · {DELIVERY_MAY_BE_OFF}"
    )
    if not await _confirm(
        title="Add this person to a report?",
        detail=f"{data(report.get('name'))} · add {who}",
        context=_guard_card(
            impact,
            {"report": data(report.get("name")), "recipient": who,
             "schedule": when, "people on the list now": len(held)},
        ),
    ):
        return _not_confirmed()
    await post(f"/projects/reports/{rid}/recipients", {"recipient": email})
    return (
        f"{who} is now on the list of {data(report.get('name'))}. {DELIVERY_MAY_BE_OFF}"
        f"\n  report_id: {rid}"
    )


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def remove_report_recipient(report_id: str, recipient: str) -> str:
    """Take ONE person off the list that receives a saved report. recipient
    is the address from report_recipients, or the name of one person on the
    list. The card names the person and the report. The server decides if
    the member may change the list, and a refusal comes back in its words."""
    if _many(recipient):
        return f"remove_report_recipient {ONE_ACT.replace('id', 'recipient')}"
    rid, report, refused = await _report_for_change(report_id, "remove_report_recipient")
    if refused:
        return refused
    rid = uuid_of(rid, "report_id")
    held = await _recipient_rows(rid)
    wanted = str(recipient or "").strip().lower()
    email = wanted if wanted in held else ""
    if not email:
        names = await _names_of(held)
        hits = [e for e in held if names.get(e, "").lower() == wanted]
        email = hits[0] if len(hits) == 1 else ""
    if not email:
        return (
            f"{data(recipient)} is not on the list of {data(report.get('name'))}. "
            f"report_recipients shows who is.\n  report_id: {rid}"
        )
    name = (await _names_of([email])).get(email)
    who = f"{data(name)} ({data(email)})" if name else data(email)
    impact = (
        f"1 person leaves the list of {data(report.get('name'))}, which has {len(held)} now. "
        "They no longer receive the report. Their access to the data does not change"
    )
    if report.get("enabled") and len(held) == 1:
        impact += (
            ". This is the LAST person on the list, and the schedule is on, "
            "so the report would go to nobody"
        )
    if not await _confirm(
        title="Take this person off a report?",
        detail=f"{data(report.get('name'))} · remove {who}",
        context=_guard_card(
            impact,
            {"report": data(report.get("name")), "recipient": who,
             "people on the list now": len(held)},
        ),
    ):
        return _not_confirmed()
    tail = _path_address(email)
    await delete(f"/projects/reports/{rid}/recipients/{tail}")
    return (
        f"{who} is off the list of {data(report.get('name'))}. {DELIVERY_MAY_BE_OFF}"
        f"\n  report_id: {rid}"
    )


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def set_report_schedule(report_id: str, enabled: bool) -> str:
    """Turn the weekly schedule of a saved report on (enabled=true) or off
    (enabled=false). The card names the report, the schedule in plain words
    and the people on the list. A report with nobody on the list cannot be
    turned on. Delivery may be switched off for the deployment, which is the
    owner's choice and not a tool's. The receipt says what the server
    answered. The server decides if the member may change the schedule."""
    rid, report, refused = await _report_for_change(report_id, "set_report_schedule")
    if refused:
        return refused
    rid = uuid_of(rid, "report_id")
    if not isinstance(enabled, bool):
        return "enabled must be true or false."
    held = await _recipient_rows(rid)
    if enabled and not held:
        return (
            "Add at least one recipient before you turn this on. A schedule with no "
            f"audience reads as armed and delivers nothing.\n  report_id: {rid}"
        )
    if bool(report.get("enabled")) == enabled:
        state = "on" if enabled else "off"
        return (
            f"The schedule of {data(report.get('name'))} is already {state}. "
            f"Nothing changed.\n  report_id: {rid}"
        )
    names = await _names_of(held)
    shown: list[str] = []
    for e in held:
        if len(shown) == 10:
            break
        shown.append(f"{data(names[e])} ({data(e)})" if e in names else data(e))
    people = ", ".join(shown) + (f" and {len(held) - 10} more" if len(held) > 10 else "")
    if enabled:
        impact = (
            f"the schedule goes on: {data(report.get('name'))} goes by email to {_plural(len(held), 'person')} "
            f"every week · {DELIVERY_MAY_BE_OFF}"
        )
        rest = {"report": data(report.get("name")), "schedule": "every week",
                "sent to": people or "nobody"}
    else:
        impact = (
            f"the schedule goes off: {data(report.get('name'))} stops going to its "
            f"{_plural(len(held), 'person')}. The list stays"
        )
        rest = {"report": data(report.get("name")), "schedule": "off",
                "stops going to": people or "nobody"}
    if not await _confirm(
        title="Turn this report's schedule on?" if enabled else "Turn this report's schedule off?",
        detail=f"{data(report.get('name'))} · {'every week' if enabled else 'off'}",
        context=_guard_card(impact, rest),
    ):
        return _not_confirmed()
    row = (await patch(f"/projects/reports/{rid}/schedule", {"enabled": enabled})) or {}
    if not enabled:
        return f"The schedule of {data(report.get('name'))} is off.\n  report_id: {rid}"
    armed = row.get("delivery_armed_on_this_deployment")
    tail = DELIVERY_ON if armed is True else DELIVERY_OFF if armed is False else DELIVERY_MAY_BE_OFF
    return (
        f"The schedule of {data(report.get('name'))} is on, every week, for "
        f"{_plural(len(held), 'person')}. {tail}\n  report_id: {rid}"
    )


# ── A reminder becomes a task (WS-66 RM-3, D114) ─────────────────────────────


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False, card_write=True)
async def promote_reminder(reminder_id: str) -> str:
    """Make one of the member's OPEN reminders a private task in their own
    personal project ("make it a task"). The task takes the reminder's
    title and notes. The reminder ends, and it cannot reopen, so the card
    asks first. Use it when the reminder is real work to track. Pass the
    reminder_id that list_reminders or set_reminder printed."""
    if _many(reminder_id):
        return f"promote_reminder {ONE_ACT}"
    gate = await _reminder_gate("promote_reminder")
    if gate:
        return gate
    rid, row, whole = await _my_reminder(reminder_id)
    if row is None and whole:
        return _reminder_not_found()
    impact = (
        f"1 private task in your personal project, made from {_reminder_named(row)} · "
        "the reminder ends, and it cannot reopen"
    )
    rest: dict[str, Any] = dict(_reminder_card(row))
    if row is not None and row.get("notes"):
        rest["notes"] = row["notes"]
    rest["visible to"] = "you only"
    if not await _confirm(
        title="Make this reminder a task?", detail=_reminder_named(row), context=_guard_card(impact, rest),
    ):
        return _not_confirmed()
    saved = (await post(f"{REMINDERS}/{rid}/promote")) or {}
    task_id = saved.get("promoted_task_id")
    if not task_id:
        # No `reminder_id:` line: the receipt reads an id line as "done".
        return (
            "The server answered with no task id, so the task may not exist.\n"
            + for_the_model("Do not tell the member that the task exists. Check with list_reminders.")
        )
    return (
        f"Made a private task from {data(saved.get('title'))} in your personal project. "
        f"The reminder is closed, and it cannot reopen.\n  full_id: {task_id}\n"
        f"  reminder_id: {rid}"
    )


__all__ = [  # noqa: RUF022 — grouped by what they act on
    "archive_project",
    "unarchive_project",
    "move_project",
    "convert_folder_to_project",
    "archive_task",
    "merge_tasks",
    "bulk_update",
    "delete_comment",
    "revert_activity",
    "delete_status",
    "set_status_set",
    "delete_type",
    "delete_field",
    "delete_tag",
    "merge_tags",
    "delete_view",
    "report_delete",
    "delete_attachment",
    "rename_area",
    "delete_area",
    "nudge_task",
    "attach_to_task",
    "grant_access",
    "revoke_access",
    "pin_authority",
    "unpin_authority",
    "delete_project_update",
    "answer_decision",
    "change_agent_answer",
    "approve_agent_work",
    "ask_person",
    "withdraw_ask",
    "add_report_recipient",
    "remove_report_recipient",
    "set_report_schedule",
    "promote_reminder",
]


# ── Templates (WS-39 TPL-1a, task 18) ───────────────────────────────────────

#: The longest template name and description (``templates.NAME_MAX`` and
#: ``templates.DESCRIPTION_MAX`` of the gateway). A pin test holds the copies.
TEMPLATE_NAME_MAX = 120
TEMPLATE_DESCRIPTION_MAX = 2000


async def _templates_or_off(template_id: str = "") -> tuple[list[dict[str, Any]], str]:
    """``(templates, "")``, or ``([], TEMPLATES_OFF)`` when the flag is off.
    This read runs BEFORE any card. A 404 here is the flag. Any other
    refusal is raised again for the shared wrapper. *template_id* reads that
    one template, so a template past the first page of the list is found."""
    params = {"template_id": template_id} if template_id else None
    try:
        got = (await get("/projects/templates", params)) or {}
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 404:
            return [], TEMPLATES_OFF
        raise
    return list(got.get("rows") or []), ""


def _template_refusal(exc: GatewayRefusal) -> str:
    """One plain sentence for a refusal of a template route. The server's own
    words say what happened and what to do next. A 5xx is raised again."""
    status = getattr(exc, "status", None)
    if status in (403, 404, 409, 422):
        said = str(getattr(exc, "detail", "") or "").strip()
        return (f"{REFUSED} {data(said) if said else 'The server refused the template.'} "
                "Nothing was changed.")
    raise exc


def _counts_line(counts: dict[str, Any]) -> str:
    return (
        f"{int(counts.get('tasks') or 0)} starter tasks, "
        f"{int(counts.get('statuses') or 0)} statuses, "
        f"{int(counts.get('types') or 0)} task types, "
        f"{int(counts.get('fields') or 0)} fields and "
        f"{int(counts.get('tags') or 0)} tags"
    )


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def save_as_template(
    project_id: str, name: str, description: str = "", start_date: str = "",
) -> str:
    """Save one project as a template of the organization (WS-39 TPL-1a).
    ONE project per call. The template copies the project's statuses, task
    types, fields and tags, and its tasks and subtasks with their dates as
    days from the start. It copies no person, no comment and no history. A
    done task becomes an open starter task. Every member of the organization
    can list the template, so the server takes only a project that the whole
    organization can see. start_date (YYYY-MM-DD) is the day that the
    offsets count from. Leave it out to count from the earliest task date."""
    if _many(project_id):
        return f"save_as_template {ONE_ACT}"
    title = " ".join(str(name or "").split())
    if not title:
        return "A template needs a name. Nothing was changed."
    if len(title) > TEMPLATE_NAME_MAX:
        return f"A template name has {TEMPLATE_NAME_MAX} characters at most. Nothing was changed."
    about = " ".join(str(description or "").split())
    if len(about) > TEMPLATE_DESCRIPTION_MAX:
        return (f"A template description has {TEMPLATE_DESCRIPTION_MAX} characters at most. "
                "Nothing was changed.")
    start = _date_arg(start_date, "start_date")
    pid, node = await _node(project_id)
    held, off = await _templates_or_off()
    if off:
        return off
    taken = next((r for r in held if str(r.get("name") or "").strip().lower() == title.lower()), None)
    if taken is not None:
        return (f"A template called {data(taken.get('name'))} already exists. Pick another name. "
                f"Nothing was changed.\n  template_id: {taken.get('id')}")
    impact = (
        "every member of the organization can list this template and make a project from it. "
        f"It copies the statuses, types, fields, tags and tasks of {data(node.get('name'))}, "
        "with no person, comment or history"
    )
    rest: dict[str, Any] = {"project": data(node.get("name")), "name": data(title)}
    if about:
        rest["description"] = data(about)
    rest["starts from"] = start or "the earliest task date"
    if not await _confirm(
        title="Save this project as a template?",
        detail=f"{data(node.get('name'))} · {data(title)}",
        context=_guard_card(impact, rest),
    ):
        return _not_confirmed()
    body: dict[str, Any] = {"project_id": pid, "name": title}
    if about:
        body["description"] = about
    if start:
        body["start_date"] = start
    try:
        row = (await post("/projects/templates", body)) or {}
    except GatewayRefusal as exc:
        return _template_refusal(exc)
    return (
        f"Saved the template {data(row.get('name'))}: {_counts_line(row.get('counts') or {})}."
        f"\n  template_id: {row.get('id')}"
    )


@_annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def create_project_from_template(
    template_id: str, parent_id: str, name: str = "", description: str = "",
    start_date: str = "",
) -> str:
    """Make a new project from a template (WS-39 TPL-1a). ONE template per
    call. template_id comes from list_templates. parent_id is the space, the
    folder or the project to make the new project in. A space holds no
    tasks, so the template always makes a project. When the statuses that
    the new project inherits differ from the template's, a member who may
    change status settings gets a copy of the template's statuses. Else each
    task takes the inherited lane of its stage. The project gets the starter
    tasks and subtasks with their dates: start_date (YYYY-MM-DD, today when
    left out) plus the days of each task.
    A task type, field or tag that the space lacks is added to the whole
    space. name is the project name, the template's name when left out."""
    if _many(template_id) or _many(parent_id):
        return f"create_project_from_template {ONE_ACT}"
    tid = uuid_of(template_id, "template_id")
    title = " ".join(str(name or "").split())
    about = " ".join(str(description or "").split())
    start = _date_arg(start_date, "start_date")
    held, off = await _templates_or_off(tid)
    if off:
        return off
    template = next((r for r in held if str(r.get("id") or "").lower() == tid), None)
    if template is None:
        return "No template has that template_id. Call list_templates. Nothing was changed."
    pid, node = await _node(parent_id)
    path = await _project_path(node)
    counts = template.get("counts") or {}
    impact = (
        f"a new project with {_counts_line(counts)} goes inside {path}. Each person who "
        "can see it there sees the new project. A task type, field or tag that the space "
        "lacks is added to the whole space"
    )
    rest = {
        "from": data(template.get("name")),
        "under": path,
        "name": data(title or template.get("name")),
        "start": start or "today",
    }
    if about:
        rest["description"] = data(about)
    if not await _confirm(
        title="Make a project from this template?",
        detail=f"{data(template.get('name'))} · inside {data(node.get('name'))}",
        context=_guard_card(impact, rest),
    ):
        return _not_confirmed()
    # One key for each approved card. A retry of this request makes no
    # second project: the gateway returns the first one (TPL-1a).
    body: dict[str, Any] = {
        "idempotency_key": f"chat-{uuid.uuid4().hex}", "parent_project_id": pid,
    }
    if title:
        body["name"] = title
    if about:
        body["description"] = about
    if start:
        body["start_date"] = start
    try:
        made = (await post(f"/projects/templates/{tid}/apply", body)) or {}
    except GatewayRefusal as exc:
        return _template_refusal(exc)
    project = made.get("project") or {}
    created = made.get("created") or {}
    lanes = ("its own copy of the template's statuses" if made.get("own_statuses")
             else "the statuses of the space")
    return (
        f"Made {data(project.get('name'))} from the template {data(template.get('name'))}: "
        f"{int(created.get('tasks') or 0)} tasks, with {lanes}."
        f"\n  project_id: {project.get('id')}"
    )
