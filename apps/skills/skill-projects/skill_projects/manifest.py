"""The route manifest — every ``/projects`` route, and what the chat does with it.

Spec: ``project-docs/specs/projects_ai_chat.md`` §5.2 (the classes) and §7.1
(D-PM-37, the fence).

**This table is the chat's allowlist and its coverage record at once.** The
client (:mod:`skill_projects.client`) refuses a verb-plus-path the table does
not carry, and ``tests/unit/test_projects_chat_coverage.py`` walks the real
router and fails on a route the table does not carry. So a new Projects route
cannot ship until somebody decides what the chat does with it, and a tool
cannot reach a route nobody decided about. One table, two fences.

Classes:

    A   a read — no card
    B   a write the app can undo — one card, may list many rows
    C   a write that is hard to undo — one card per act, with counts
    X   not on the chat surface — ``reason`` says why

A row may name a tool that is not built yet. Every such tool is in
:data:`PLANNED` with the slice that builds it, and the fence asserts that.

WS-46 P4 (D91) takes the same rule from the route to the FIELD. :data:`SENDS`,
:data:`FIELD_EXEMPT` and :data:`FIELD_PLANNED` hold every field of a mapped
route's request, and ``tests/unit/test_projects_field_parity.py`` (fence F2)
reads the fields from the real router.

WS-46 P5 takes it to the UI client METHOD. :data:`UI_ACTIONS`,
:data:`UI_EXEMPT` and :data:`UI_PLANNED` hold every method of the Projects
client, and ``tests/unit/test_projects_ui_actions.py`` (fence F3) reads the
methods and the routes they call from the TypeScript source.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = [
    "CLASSES",
    "COMPOSITE",
    "FIELD_EXEMPT",
    "FIELD_GAPS",
    "FIELD_PLANNED",
    "IDENTITY_HEADERS",
    "MANIFEST",
    "PLANNED",
    "READ_ONLY_POSTS",
    "SENDS",
    "UI_ACTIONS",
    "UI_EXEMPT",
    "UI_PLANNED",
    "Route",
    "allowed",
    "is_read",
    "reaches",
    "route_for",
    "tool_class",
    "tools_by_class",
    "witnesses",
]

CLASSES = ("A", "B", "C", "X")


@dataclass(frozen=True)
class Route:
    method: str
    #: The path template as FastAPI reports it, prefix included.
    path: str
    #: The tool that reaches this route, or ``""`` for class X.
    tool: str
    cls: str
    #: Required for class X. Why the chat does not reach this route.
    reason: str = ""

    def __post_init__(self) -> None:
        if self.cls not in CLASSES:
            raise ValueError(
                f"{self.method} {self.path}: class {self.cls!r} is not one of {CLASSES}"
            )
        if self.cls == "X" and not self.reason:
            raise ValueError(f"{self.method} {self.path}: an excluded route needs a reason")
        if self.cls == "X" and self.tool:
            raise ValueError(f"{self.method} {self.path}: an excluded route names no tool")
        if self.cls != "X" and not self.tool:
            raise ValueError(f"{self.method} {self.path}: class {self.cls} needs a tool")


#: Why My Tasks' purge is not a chat route. The chat deletes a task through
#: `delete_task` (owner, 2026-10-22, over D-PM-35, one card per act). The purge
#: is the member's own finishing step on a soft delete, and it stays in the app.
_DELETE_REASON = (
    "The purge of a soft-deleted personal task is My Tasks' own step. The chat has delete_task."
)
#: WS-55 EA-6h (EA3-51). An outside agent deletes a task over MCP, after the
#: member said yes in the agent and turned on their own switch. The chat
#: deletes through `delete_task` and its card (D-PM-35 binds the chat).
_AGENT_DELETE_REASON = (
    "The MCP door only (EA3-51): an outside agent deletes after the member's yes. "
    "The chat deletes through delete_task and its card."
)
#: An agent's archive request is answered on the task card only (EA3-40,
#: D-OP-13). A chat tool that answered it would be a second door to the answer.
_CARD_ANSWER_REASON = (
    "Only the run's member answers an agent's request, on the task card (EA3-40, "
    "D-OP-13). The chat lists the request and links the card."
)
#: AP-16 (task 5284): a person takes a question that names no decider.
_TAKE_QUESTION_REASON = (
    "AP-16: a person takes a question that names no decider, in the Everyone "
    "tab of Questions. The route refuses an agent caller. The chat has no "
    "tool for it."
)
#: SW-121a: the stand-in record. SW-121c (task 5039) gives the chat its three
#: tools (one read, two class B writes with one card each). Until then the
#: chat does not reach the routes, and they refuse an agent caller.
_STAND_IN_REASON = (
    "SW-121a: who may answer for a member is an identity write of that member. "
    "SW-121c adds the chat tools. Until then the panel of SW-121b is the door, "
    "and the routes refuse an agent caller."
)
#: SW-62 item 4: the release of a session on the Agents map. SW-62 item 5 gives
#: the chat its own tool (class B, one confirm card). Until then the chat
#: releases one run at a time through `release_agent_run`.
_SESSION_RELEASE_REASON = (
    "The release of the open runs of one session node of the Agents map (SW-62 "
    "item 4). SW-62 item 5 builds its chat tool. Until then the chat releases one "
    "run at a time."
)
#: SW-39 (task 3799). A child run is a sub-agent of an open run. A hook of
#: the agent writes it, and only a signed agent may (a person gets 422). The
#: chat starts no sub-agent, and SW-114 adds the edge tool.
_CHILD_RUN_REASON = (
    "A child run is a sub-agent of an open run. Only a signed agent starts one, "
    "through its hook, and the parent run shows it (SW-39). The chat starts no sub-agent."
)
#: SW-116. A job of a run is a child run with a job kind. A lane hook reports it.
_JOB_REASON = (
    "A job is an external job of an open run, such as CI or the merge queue. Only a "
    "signed agent reports one, through its hook (SW-116). The chat runs no job."
)
#: WS-MCP SW-64 (task 5462). A person steers a running agent from the run
#: panel or the map. SW-86 builds that control, and SW-65 gives agents their
#: own notices. The chat gets no tool in SW-64.
_NOTICE_REASON = (
    "SW-86 owns the steer act, and SW-65 owns agent notices. A person steers a "
    "running agent from its run panel. The chat has no run of its own to steer."
)
#: WS-MCP SW-108b-1.
_DISPATCH_REASON = (
    "A dispatch record names a task that an orchestrator gives out from its own open run. "
    "Only a signed agent records one, through dispatch_task (SW-108b). The chat gives out no task."
)
#: WS-SF SF-9.
_STAGE_TIMES_REASON = (
    "The stage entry times of a project scope feed the flow figures of the Agents map "
    "(SF-9, AMR-14). No chat tool reads them yet."
)
#: Per-client UI state and board order. The browser owns these.
_UI_STATE_REASON = "Client UI state. The browser writes it, and a chat has no view to keep."
#: The day planner belongs to the Calendar app and the Tasks assistant
#: (``calendar_ai_review.md`` §4). A second caller would be a second planner.
#: CAL-1a (task 1675): the main chat reaches it through the ``calendar-day``
#: pack, which holds the My Tasks planner tools. No Projects tool calls these routes.
_SPREADSHEET_REASON = (
    "The Excel file of a task query is for make_document (format spreadsheet, "
    "chat_parity.md DOC-6). It reads the tasks through the CSV export as the member."
)
_PLANNER_REASON = (
    "The day planner is the Calendar app's and the Tasks assistant's (calendar_ai_review.md §4). "
    "The chat reaches it through the calendar-day pack (my_tasks_plan_day and its siblings)."
)
#: WS-MDC CC-5a ships the focus-session log with no chat tool. CC-10 adds the
#: tools (``my_day_command_centre.md`` §9.3), and `test_projects_chat_x_pin.py`
#: holds these rows as pending for that slice.
_FOCUS_LOG_REASON = "The tools come with CC-10 (my_day_command_centre.md §9.3)."
#: A file import is an admin's upload through a wizard (project_import.md §7.7).
_IMPORT_REASON = (
    "A file import is an admin's upload and review through the import wizard "
    "(project_import.md §7.7). A chat holds no file and makes no bulk write."
)

MANIFEST: tuple[Route, ...] = (
    # ── tree.py ──────────────────────────────────────────────────────────
    Route("GET", "/projects/tree", "projects_tree", "A"),
    Route(
        "GET",
        "/projects/nodes",
        "",
        "X",
        "The flat form of /projects/tree. The chat reads the tree.",
    ),
    Route("GET", "/projects/nodes/{project_id}", "project_summary", "A"),
    Route("GET", "/projects/summary", "project_summary", "A"),
    Route("GET", "/projects/nodes/{project_id}/summary", "project_summary", "A"),
    Route("POST", "/projects/nodes", "create_project", "B"),
    Route("PATCH", "/projects/nodes/{project_id}", "update_project", "B"),
    Route("POST", "/projects/nodes/{project_id}/move", "move_project", "C"),
    # WS-64 OP-10 (D-OP-16): a folder becomes a project, one card per folder.
    Route("POST", "/projects/nodes/{project_id}/convert", "convert_folder_to_project", "C"),
    Route("DELETE", "/projects/nodes/{project_id}", "delete_project", "C"),
    Route("POST", "/projects/nodes/{project_id}/archive", "archive_project", "C"),
    Route("POST", "/projects/nodes/{project_id}/unarchive", "unarchive_project", "C"),
    Route("GET", "/projects/nodes/{project_id}/grants", "project_access", "A"),
    # RX-1: who can see a project, for the card of a held chat.
    Route("GET", "/projects/nodes/{project_id}/audience", "project_access", "A"),
    # WS-64 OP-6b (D-OP-9 reverses D-PM-40): one grant per card. The route
    # decides who may write it (D-OP-11, `authority.assert_may_write_grant`).
    Route("POST", "/projects/nodes/{project_id}/grants", "grant_access", "C"),
    Route("DELETE", "/projects/nodes/{project_id}/grants/{grant_id}", "revoke_access", "C"),
    # WS-ALN ALN-4 repair (D-OP-9): the pin of a Knowledge page to a project.
    # The route decides who may pin (`authority.assert_may_write_grant`).
    Route("GET", "/projects/nodes/{project_id}/authorities", "project_authorities", "A"),
    Route("POST", "/projects/nodes/{project_id}/authorities", "pin_authority", "C"),
    Route(
        "DELETE", "/projects/nodes/{project_id}/authorities/{pin_id}", "unpin_authority", "C"
    ),
    # WS-39 LP-1a (project_management_app.md §14.2a): the updates of a project.
    # The post is class B: one card, and a newer update takes its place. An
    # outside agent reaches both routes over MCP (MCP_ROUTES).
    Route("GET", "/projects/nodes/{project_id}/updates", "list_project_updates", "A"),
    Route("POST", "/projects/nodes/{project_id}/updates", "post_project_update", "B"),
    # The soft delete: the author or a Projects admin. Class C, one card. It
    # stays off the MCP in LP-1a (test_mcp_edge_coverage.NEVER_ON_THE_EDGE).
    Route(
        "DELETE", "/projects/nodes/{project_id}/updates/{update_id}",
        "delete_project_update", "C",
    ),
    # WS-ALN ALN-2a (D-OP-9): one person decides. The reader is the decider
    # only, and the route is dark behind DECISIONS_ORGS. The answer is the
    # person's word: the tool refuses a run with no person present, then raises
    # one card, and the route refuses an agent connection.
    Route("GET", "/projects/decisions", "my_decisions", "A"),
    Route("POST", "/projects/decisions/{decision_id}/answer", "answer_decision", "C"),
    # WS-AP AP-8a (waiting_on_me.md §7.2): a member asks a member. Dark behind
    # WAITING_ORGS and DECISIONS_ORGS. The route refuses an agent connection
    # and a run with no person present. AP-10a built the tool `ask_person`.
    Route("POST", "/projects/tasks/{task_id}/asks", "ask_person", "C"),
    # The asker withdraws an ask on its card (AP-9). A member does it by a
    # click, so D-OP-9 gives it a chat tool: AP-10a built `withdraw_ask`.
    Route("POST", "/projects/asks/{ask_id}/withdraw", "withdraw_ask", "C"),
    # ── cycles.py — the cycle store (WS-39 SP-1, D195) ───────────────────
    # Dark behind PROJECTS_SPRINTS_ORGS. SP-5a (Metorite task 964) built six
    # tools: list_cycles, cycle_detail, create_cycle, plan_cycle, start_cycle
    # and close_cycle (skill_projects/cycles.py). update_cycle and delete_cycle
    # stay PLANNED. A delete of a planned cycle, a start and a close are hard
    # to undo, so they are class C. A plan and an edit change rows that the app
    # can change back, so they are class B.
    Route("GET", "/projects/nodes/{project_id}/cycles", "list_cycles", "A"),
    Route("POST", "/projects/nodes/{project_id}/cycles", "create_cycle", "B"),
    Route("GET", "/projects/cycles/{cycle_id}", "cycle_detail", "A"),
    Route("PATCH", "/projects/cycles/{cycle_id}", "update_cycle", "B"),
    Route("DELETE", "/projects/cycles/{cycle_id}", "delete_cycle", "C"),
    Route("POST", "/projects/cycles/{cycle_id}/tasks", "plan_cycle", "B"),
    Route("DELETE", "/projects/cycles/{cycle_id}/tasks/{task_id}", "plan_cycle", "B"),
    Route("POST", "/projects/cycles/{cycle_id}/start", "start_cycle", "C"),
    Route("POST", "/projects/cycles/{cycle_id}/close", "close_cycle", "C"),
    # ── tasks.py ─────────────────────────────────────────────────────────
    Route("GET", "/projects/tasks", "list_tasks", "A"),
    # MCP-G19a (task 1957): the count read. The chat tool is task 2223.
    Route("GET", "/projects/tasks/stats", "board_stats", "A"),
    # MCP-G21 (task 2216): the members a task can go to. The chat tool waits.
    Route("GET", "/projects/assignable-members", "assignable_members", "A"),
    Route("GET", "/projects/tasks/{task_id}", "task_detail", "A"),
    # D-OP-10 (OP-7): the subtasks a delete card offers, hidden ones counted.
    Route("GET", "/projects/tasks/{task_id}/subtree", "delete_task", "C"),
    Route("POST", "/projects/tasks", "create_task", "B"),
    Route("PATCH", "/projects/tasks/{task_id}", "update_task", "B"),
    Route("POST", "/projects/tasks/{task_id}/move", "move_task", "B"),
    Route("DELETE", "/projects/tasks/{task_id}", "delete_task", "C"),
    Route("POST", "/projects/tasks/{task_id}/archive", "archive_task", "C"),
    Route("POST", "/projects/tasks/{task_id}/unarchive", "unarchive_task", "B"),
    Route("PUT", "/projects/tasks/{task_id}/assignees", "assign", "B"),
    # WS-55 EA-6b (EA3-34). An outside agent reaches it over MCP as
    # `claim_task` (external_agent_access.md §9.2). The chat has no tool yet.
    Route("POST", "/projects/tasks/{task_id}/claim", "claim_task", "B"),
    # WS-MCP SW-23 (agent_coordination.md SW-23). An outside agent reports a
    # run of the task's Check over MCP as `report_check`. A pass moves the task
    # to done, which a member moves back. A newer run replaces the result. So
    # class B. Dark behind AGENT_TASK_CHECKS_ENABLED. The chat has no tool yet.
    Route("POST", "/projects/tasks/{task_id}/check-result", "report_check", "B"),
    # WS-MCP SW-18a and SW-18b (agent_coordination.md). A person approves the
    # agent work that waits in review: the task moves to done and the agent
    # run closes, so class C. SW-18b: the same route asks for changes, which
    # wakes the agent. A signed agent and a run with no person present get
    # 403, and the pair is off MCP_ROUTES. Dark behind AGENT_REVIEW_ENABLED.
    # SW-18c (task 4581) builds the chat tool, with one card.
    Route("POST", "/projects/tasks/{task_id}/agent-review", "approve_agent_work", "C"),
    Route("POST", "/projects/tasks/{task_id}/links", "link_tasks", "B"),
    Route("DELETE", "/projects/tasks/{task_id}/links/{link_id}", "unlink_tasks", "B"),
    # ── epic_contract.py (SP-8a, project_management_app.md §13.3) ────────
    # The tool reads the contract before its card, and the PUT replaces it.
    # An outside agent reaches the PUT through the `epic_contract` block of
    # `update_task` (external_agent_access.md §9.2).
    Route("GET", "/projects/tasks/{task_id}/epic-contract", "set_epic_contract", "B"),
    Route("PUT", "/projects/tasks/{task_id}/epic-contract", "set_epic_contract", "B"),
    # ── bulk.py · move.py · merge.py ─────────────────────────────────────
    Route("POST", "/projects/tasks/bulk", "bulk_update", "C"),
    Route("POST", "/projects/tasks/move/preview", "move_task", "B"),
    Route("POST", "/projects/tasks/move", "move_task", "B"),
    Route("POST", "/projects/tasks/{task_id}/merge", "merge_tasks", "C"),
    # ── activities.py ────────────────────────────────────────────────────
    Route("GET", "/projects/tasks/{task_id}/timeline", "task_detail", "A"),
    Route("POST", "/projects/tasks/{task_id}/comments", "comment", "B"),
    Route("PATCH", "/projects/comments/{activity_id}", "edit_comment", "B"),
    Route("DELETE", "/projects/comments/{activity_id}", "delete_comment", "C"),
    Route("POST", "/projects/activities/{activity_id}/revert", "revert_activity", "C"),
    # ── github_repo.py (WS-SF SF-7a, task 4380) ──────────────────────────
    # One tool sets or clears the repository of a project. It reads the link
    # before its card. Dark behind GITHUB_APP_ENABLED and GITHUB_APP_ORGS.
    Route("GET", "/projects/nodes/{project_id}/github-repo", "set_project_github_repo", "B"),
    Route("PUT", "/projects/nodes/{project_id}/github-repo", "set_project_github_repo", "B"),
    Route("DELETE", "/projects/nodes/{project_id}/github-repo", "set_project_github_repo", "B"),
    # ── admin.py — statuses, status sets, types ──────────────────────────
    Route("GET", "/projects/nodes/{project_id}/statuses", "vocabulary", "A"),
    Route("POST", "/projects/nodes/{project_id}/statuses", "create_status", "B"),
    Route("PATCH", "/projects/statuses/{status_id}", "update_status", "B"),
    Route("DELETE", "/projects/statuses/{status_id}", "delete_status", "C"),
    Route("GET", "/projects/nodes/{project_id}/status-set", "vocabulary", "A"),
    Route("POST", "/projects/nodes/{project_id}/status-set/preview", "set_status_set", "C"),
    Route("POST", "/projects/nodes/{project_id}/status-set", "set_status_set", "C"),
    Route("GET", "/projects/nodes/{project_id}/types", "vocabulary", "A"),
    Route("POST", "/projects/nodes/{project_id}/types", "create_type", "B"),
    Route("PATCH", "/projects/types/{type_id}", "update_type", "B"),
    Route("DELETE", "/projects/types/{type_id}", "delete_type", "C"),
    # ── custom_fields.py ─────────────────────────────────────────────────
    Route("GET", "/projects/nodes/{project_id}/fields", "vocabulary", "A"),
    Route("POST", "/projects/nodes/{project_id}/fields", "create_field", "B"),
    Route("PATCH", "/projects/fields/{field_id}", "update_field", "B"),
    Route("DELETE", "/projects/fields/{field_id}", "delete_field", "C"),
    # ── tags.py ──────────────────────────────────────────────────────────
    Route("GET", "/projects/nodes/{project_id}/tags", "vocabulary", "A"),
    Route("POST", "/projects/nodes/{project_id}/tags", "create_tag", "B"),
    Route("PATCH", "/projects/tags/{tag_id}", "update_tag", "B"),
    Route("GET", "/projects/tags/{tag_id}/impact", "delete_tag", "C"),
    Route("POST", "/projects/tags/{tag_id}/merge", "merge_tags", "C"),
    Route("DELETE", "/projects/tags/{tag_id}", "delete_tag", "C"),
    # ── views.py ─────────────────────────────────────────────────────────
    Route("GET", "/projects/nodes/{project_id}/views", "project_views", "A"),
    Route("POST", "/projects/nodes/{project_id}/views", "save_view", "B"),
    Route("PATCH", "/projects/views/{view_id}", "save_view", "B"),
    Route("DELETE", "/projects/views/{view_id}", "delete_view", "C"),
    Route("GET", "/projects/views/{view_id}/state", "", "X", _UI_STATE_REASON),
    Route("PUT", "/projects/views/{view_id}/state", "", "X", _UI_STATE_REASON),
    Route("GET", "/projects/views/{view_id}/positions", "", "X", _UI_STATE_REASON),
    Route("PUT", "/projects/views/{view_id}/positions", "", "X", _UI_STATE_REASON),
    # ── me.py · personal.py ──────────────────────────────────────────────
    Route("GET", "/projects/assigned-to-me", "my_work", "A"),
    # SW-68a: the plan order of the member's tasks. The MCP `my_work` reads it.
    Route("GET", "/projects/plan/order", "my_work", "A"),
    # SW-45: the free tasks of the member's own apps. The MCP `my_work` reads
    # it. The chat `my_work` does not read it yet, so its tool is PLANNED.
    Route("GET", "/projects/my/own-app-free", "own_app_free", "A"),
    # LBB-2: the open PRs to land of an agent session. The MCP `my_work`
    # reads it. A person's chat holds no PR of an agent label, so the chat
    # `my_work` never reads it, and the route answers no row for a person.
    Route("GET", "/projects/agent-work/landing", "land_your_pr", "A"),
    Route("GET", "/projects/my/project", "my_work", "A"),
    Route(
        "POST",
        "/projects/my/project",
        "",
        "X",
        "The first capture creates the personal project itself "
        "(personal.py ensure_personal_project). A second door is redundant.",
    ),
    Route("POST", "/projects/my/tasks", "create_personal_task", "B"),
    Route(
        "POST",
        "/projects/my/tasks/batch",
        "",
        "X",
        "The multi-line capture box (WS-39 S6a). The chat captures one thought "
        "per turn through create_personal_task; a paste of twelve lines is a "
        "browser gesture.",
    ),
    Route(
        "POST",
        "/projects/my/tasks/{task_id}/organize",
        "",
        "X",
        "The Clarify card's one-transaction decision (WS-39 S6a). The chat "
        "holds each half as its own tool: set_my_overlay, move_task, assign, "
        "complete, add_subtasks.",
    ),
    Route(
        "POST",
        "/projects/my/tasks/{task_id}/subtasks",
        "",
        "X",
        "My Tasks' checklist door for new steps (D-PM-38 S4): the organize "
        "helper, so a step lands in the parent's open lane and states NEXT "
        "under a NEXT parent. The chat adds steps through add_subtasks, on "
        "POST /tasks. Both doors take the lane from core.parent_lane_status "
        "(spec 11.42). Only the NEXT rule stays on this door.",
    ),
    Route("PATCH", "/projects/tasks/{task_id}/personal", "set_my_overlay", "B"),
    # WS-39 S6e — `?untriaged=true` is a query flag on this same route, so
    # it needs no row: the manifest keys on the verb and the path, and
    # `my_work` may pass the flag ("what landed on my plate").
    Route("GET", "/projects/my/inbox", "my_work", "A"),
    Route("GET", "/projects/my/tasks/{task_id}", "my_task", "A"),
    # WS-64 OP-11 — the Overview of My tasks: counts over the one "mine".
    Route(
        "GET",
        "/projects/my/summary",
        "",
        "X",
        "The counts the Overview tab of My tasks draws (WS-64 OP-11). A second "
        "door to a read the chat has: my_work and list_tasks read the same "
        "tasks, and the chat counts them in its answer.",
    ),
    # WS-39 S6g — My Tasks' purge: the hard delete that finalises a soft
    # delete, and only for a task in the caller's personal tree. A delete is
    # never a chat act, for the reason `DELETE /projects/tasks/{id}` gives.
    Route("DELETE", "/projects/my/tasks/{task_id}", "", "X", _DELETE_REASON),
    Route(
        "GET",
        "/projects/my/tasks/{task_id}/lanes",
        "vocabulary",
        "A",
    ),
    Route("GET", "/projects/my/calendar", "calendar", "A"),
    Route("GET", "/projects/my/contexts", "my_contexts", "A"),
    # WS-46 P7 - the member's date and zone (`user_settings.timezone`). It is
    # my_work's read, and the tools that guess a day reach it as a composite.
    # WS-MDC CC-2: `with_tasks=true` adds the Today set of the one predicate.
    # The chat sends no `with_tasks` until CC-10 (FIELD_EXEMPT below).
    Route("GET", "/projects/my/today", "my_work", "A"),
    # WS-39 S6e — the projects I lead, with their open work and mine.
    Route("GET", "/projects/my/led", "my_led_projects", "A"),
    # WS-39 S6b — a member's own categories. WS-64 OP-6a (2026-10-23, D-OP-9):
    # the chat now makes, renames and deletes an area. Before this, the three
    # writes were class X on the worry that a guess renames the wrong
    # category. The tools answer that worry: a name resolves among the
    # member's own areas only, two near-equal names are a question to the
    # member (`_my_area`), and a rename or a delete shows a card first. The
    # card is a brake and not authority: the route finds an area by its owner,
    # so another member's area is NOT FOUND (`_load_my_area`).
    Route("GET", "/projects/my/areas", "my_areas", "A"),
    Route("POST", "/projects/my/areas", "create_area", "B"),
    Route("PATCH", "/projects/my/areas/{area_id}", "rename_area", "C"),
    Route("DELETE", "/projects/my/areas/{area_id}", "delete_area", "C"),
    Route("POST", "/projects/tasks/{task_id}/complete", "complete", "B"),
    Route("POST", "/projects/tasks/{task_id}/defer", "defer", "B"),
    # WS-64 OP-6c (D-OP-9, 2026-10-23): a card names the person and the task, and
    # the route writes one in-app notification. It sends no mail.
    Route("POST", "/projects/tasks/{task_id}/nudge", "nudge_task", "C"),
    # ── reminders.py (WS-66 RM-1, D114) ──────────────────────────────────
    # The member's private reminders (calendar_events_reminders.md §5.8).
    # RM-3 built the tools. The writes are class B, because each one is a
    # reversible write on the member's own record, and `reopen` is the Undo
    # of a done or a drop. RX-2 (2026-11-01): these five tools act at once
    # in a chat that read no outside mail, with an Undo on the receipt, and
    # show one card in any other chat (`writes._reminder_acts_at_once`,
    # `egress.write_must_show_card`). They stay class B:
    # the class marks "a reversible write", and the one reader decides the
    # card. The promote makes a task and has no undo, so it is class C and
    # always shows its card. The route finds a reminder by its OWNER only.
    Route("GET", "/projects/my/reminders", "list_reminders", "A"),
    Route("POST", "/projects/my/reminders", "set_reminder", "B"),
    Route("PATCH", "/projects/my/reminders/{reminder_id}", "update_reminder", "B"),
    Route("POST", "/projects/my/reminders/{reminder_id}/resolve", "resolve_reminder", "B"),
    Route("POST", "/projects/my/reminders/{reminder_id}/reopen", "reopen_reminder", "B"),
    Route("POST", "/projects/my/reminders/{reminder_id}/promote", "promote_reminder", "C"),
    Route("POST", "/projects/my/reminders/{reminder_id}/snooze", "reschedule_reminder", "B"),
    Route(
        "POST", "/projects/my/reminders/{reminder_id}/reschedule", "reschedule_reminder", "B"
    ),
    # ── planning.py ──────────────────────────────────────────────────────
    Route("POST", "/projects/my/calendar/plan", "", "X", _PLANNER_REASON),
    Route("POST", "/projects/my/calendar/replan", "", "X", _PLANNER_REASON),
    Route("POST", "/projects/my/calendar/rollover", "", "X", _PLANNER_REASON),
    Route("GET", "/projects/my/calendar/estimate-stats", "", "X", _PLANNER_REASON),
    # ── focus_sessions.py (WS-MDC CC-5a) ─────────────────────────────────
    Route("POST", "/projects/my/focus-sessions", "", "X", _FOCUS_LOG_REASON),
    Route("PATCH", "/projects/my/focus-sessions/{session_id}", "", "X", _FOCUS_LOG_REASON),
    Route("GET", "/projects/my/focus-sessions", "", "X", _FOCUS_LOG_REASON),
    # ── calendar.py · search.py · export.py · delta.py ───────────────────
    Route("GET", "/projects/calendar", "calendar", "A"),
    Route("GET", "/projects/search", "find_tasks", "A"),
    # WS-SF SF-2: the tasks most like a report. The MCP tool of the same name
    # reads the same route.
    Route("GET", "/projects/search/similar", "find_similar_tasks", "A"),
    Route(
        "GET",
        "/projects/search/refs",
        "",
        "X",
        "The chat's own pills read it to link a #n in an answer "
        "(lib/taskRefs.ts). The model finds a task with find_tasks.",
    ),
    # WS-64 OP-6c: the CSV comes back as a document of the chat. A read, so no card.
    Route("GET", "/projects/export/tasks.csv", "export_tasks", "A"),
    # Task 4139: the Excel twin of the CSV export, for the Export menu. The
    # chat makes Excel with make_document (format spreadsheet).
    Route("GET", "/projects/export/tasks.xlsx", "", "X", _SPREADSHEET_REASON),
    # DOC-6 (chat_parity.md): the Excel file of a task query. The platform tool
    # make_document (format spreadsheet) calls it. No tool of this skill does.
    Route("GET", "/projects/export/workbook.xlsx", "", "X", _SPREADSHEET_REASON),
    Route(
        "GET",
        "/projects/delta/tasks",
        "",
        "X",
        "The sync feed for a client cache. A chat holds no cache.",
    ),
    # ── imports.py (WS-41, D80) ──────────────────────────────────────────
    Route("POST", "/projects/import/runs", "", "X", _IMPORT_REASON),
    Route("GET", "/projects/import/runs", "", "X", _IMPORT_REASON),
    Route("GET", "/projects/import/runs/{run_id}", "", "X", _IMPORT_REASON),
    Route("PUT", "/projects/import/runs/{run_id}/mapping", "", "X", _IMPORT_REASON),
    Route("POST", "/projects/import/runs/{run_id}/apply", "", "X", _IMPORT_REASON),
    Route("POST", "/projects/import/runs/{run_id}/discard", "", "X", _IMPORT_REASON),
    # ── vocabulary.py (WS-42 PS-3) ───────────────────────────────────────
    Route(
        "GET",
        "/projects/vocabulary",
        "",
        "X",
        "A settings list for people. The chat reads a space's effective tags, "
        "fields and types through the per-space reads, which include these rows.",
    ),
    Route(
        "GET",
        "/projects/vocabulary/{kind}/{row_id}/impact",
        "",
        "X",
        "The count shown before an admin deletes or merges a shared entry in "
        "Projects settings. The chat neither deletes nor merges shared entries.",
    ),
    # HRD-9a (chat_failure_modes.md §6): the space of a node, and how many
    # projects its own tags, fields and types reach. The card of each
    # vocabulary write reads it before the card, and a failed read shows the
    # card with no count.
    Route("GET", "/projects/nodes/{project_id}/vocabulary/reach", "vocabulary", "A"),
    # ── assignees.py ─────────────────────────────────────────────────────
    Route("GET", "/projects/people/names", "people_for", "A"),
    # Task 3636: which known people cannot open a task given to them. A card
    # reads it before the Approve, as it reads `names`.
    Route("GET", "/projects/people/reach", "people_for", "A"),
    Route("GET", "/projects/assignees", "people_for", "A"),
    # ── analytics.py · reports.py ────────────────────────────────────────
    Route("GET", "/projects/analytics/stuck", "analytics_stuck", "A"),
    Route("GET", "/projects/analytics/load", "analytics_load", "A"),
    Route("GET", "/projects/analytics/throughput", "analytics_throughput", "A"),
    Route("GET", "/projects/analytics/finished", "analytics_finished", "A"),
    # WS-SF SF-9 (software_factory.md §5.2): the stage entry times of a project
    # scope, dark behind AGENT_MAP_ORGS. The Agents map reads it (AMR-14).
    Route("GET", "/projects/analytics/stage-times", "", "X", _STAGE_TIMES_REASON),
    Route("GET", "/projects/analytics/outlook", "analytics_outlook", "A"),
    # S7a — capacity (analytics_capacity.py). The HR tier is the route's.
    Route("GET", "/projects/analytics/capacity", "team_capacity", "A"),
    # S7b — fit and rebalancing (candidates.py, analytics_rebalance.py).
    # `fit_for_task`, not `suggest_assignees`: that is the picker's route
    # function in assignees.py. The HR tier is the routes'.
    Route("GET", "/projects/tasks/{task_id}/candidates", "fit_for_task", "A"),
    Route("GET", "/projects/candidates", "fit_for_task", "A"),
    Route("GET", "/projects/analytics/rebalance", "rebalance", "A"),
    # S7c — conflicts (analytics_conflicts.py). The HR kinds are the route's.
    Route("GET", "/projects/analytics/conflicts", "find_conflicts", "A"),
    # S7e — on-the-fly analysis (analytics_dataset.py). The server groups;
    # the per-person values are the route's HR tier.
    Route("GET", "/projects/analytics/dataset", "task_dataset", "A"),
    # S7d — the plan preview (plan_preview.py). It writes nothing, so it is
    # in READ_ONLY_POSTS. Its class is the tool's: propose_plan is class B.
    Route("POST", "/projects/plan/preview", "propose_plan", "B"),
    # PJP-6a: the plan engine's read. SP-12 gives it the chat tool `get_plan`
    # (class A), the same read that the MCP tool `get_plan` makes.
    Route("GET", "/projects/plan/analysis", "get_plan", "A"),
    # WS-PKG PKG-14a: the extension values of a package on a task
    # (package_fields.py, package_host.md §8.3). Dark behind PACKAGE_HOST_ORGS.
    # PKG-14b adds the panel and the chat tool, and moves both rows.
    Route(
        "GET",
        "/projects/tasks/{task_id}/package-fields",
        "",
        "X",
        "A dark read with no chat tool yet. PKG-14b adds the tool with the task panel.",
    ),
    Route(
        "PUT",
        "/projects/tasks/{task_id}/package-fields/{install_id}/{field_key}",
        "",
        "X",
        "A dark write with no chat tool yet. PKG-14b adds the tool with the task panel.",
    ),
    Route("GET", "/projects/reports", "report_list", "A"),
    # WS-27bn R2 - the template gallery. It must sit ABOVE the
    # {report_id} row, because route_for takes the first match. R-final:
    # render_report resolves a template name through it.
    Route("GET", "/projects/reports/templates", "render_report", "A"),
    # WS-27bn R5a - the picker's subjects. Above {report_id} for the same
    # reason as the templates row. R-final: render_report resolves a person
    # or a team through it. It lists only what the reader may report on.
    Route("GET", "/projects/reports/subjects", "render_report", "A"),
    Route("POST", "/projects/reports", "report_save", "B"),
    Route("GET", "/projects/reports/{report_id}", "report_render", "A"),
    Route("PATCH", "/projects/reports/{report_id}", "report_save", "B"),
    Route("DELETE", "/projects/reports/{report_id}", "report_delete", "C"),
    Route("GET", "/projects/reports/{report_id}/render", "report_render", "A"),
    # WS-27bn R1 - the builder's unsaved preview. It writes nothing, so it
    # is in READ_ONLY_POSTS. R-final: render_report renders a template and a
    # subject through it, so the server runs the §7.1 check.
    Route("POST", "/projects/reports/preview", "render_report", "A"),
    # WS-64 OP-6d (D-OP-9): the recipients and the schedule. Each write takes a
    # card. The route decides who may change them (the author or an admin), and
    # the send switch of the deployment is not a tool's (CLAUDE.md §3a rule 3).
    Route("GET", "/projects/reports/{report_id}/recipients", "report_recipients", "A"),
    Route("POST", "/projects/reports/{report_id}/recipients", "add_report_recipient", "C"),
    Route(
        "DELETE",
        "/projects/reports/{report_id}/recipients/{email}",
        "remove_report_recipient",
        "C",
    ),
    Route("PATCH", "/projects/reports/{report_id}/schedule", "set_report_schedule", "C"),
    # ── attachments.py ───────────────────────────────────────────────────
    # WS-64 OP-6c (G21): the bytes come from a file the member uploaded to THIS chat.
    Route("POST", "/projects/tasks/{task_id}/attachments", "attach_to_task", "C"),
    Route("GET", "/projects/tasks/{task_id}/attachments", "task_detail", "A"),
    Route(
        "GET",
        "/projects/attachments/{attachment_id}/{filename}",
        "",
        "X",
        "Raw file bytes. A chat answer carries text.",
    ),
    Route(
        "DELETE", "/projects/tasks/{task_id}/attachments/{attachment_id}", "delete_attachment", "C"
    ),
    # ── recurrence.py · relations.py · watchers.py ───────────────────────
    Route("GET", "/projects/tasks/{task_id}/recurrence", "recurrence", "A"),
    Route("PUT", "/projects/tasks/{task_id}/recurrence", "set_recurrence", "B"),
    Route("DELETE", "/projects/tasks/{task_id}/recurrence", "set_recurrence", "B"),
    Route("GET", "/projects/tasks/{task_id}/relations", "task_detail", "A"),
    # SW-25: the unread affects notes of the tasks that `my_work` holds.
    Route("GET", "/projects/affects-notes", "my_work", "A"),
    # ── refs.py — a task's URL references (WS-57 TR-1, TR-3) ─────────────
    Route("GET", "/projects/tasks/{task_id}/refs", "task_detail", "A"),
    Route("POST", "/projects/tasks/{task_id}/refs", "add_task_ref", "B"),
    Route("DELETE", "/projects/tasks/{task_id}/refs/{ref_id}", "remove_task_ref", "B"),
    # ── sequences.py — project sequences (SW-27a, task 861) ─────────────
    Route(
        "POST",
        "/projects/nodes/{project_id}/sequences/{name}/reserve",
        "",
        "X",
        "SW-27b (task 3893): the MCP door only. An outside agent reserves a number "
        "through reserve_number. The chat has no need to reserve a number.",
    ),
    Route(
        "POST",
        "/projects/reservations/{reservation_id}/mark",
        "",
        "X",
        "SW-27c1 (task 3938): the MCP door only. The agent of the run marks its "
        "number through mark_number. A person's release comes with SW-27c3.",
    ),
    # ── agent_runs.py — agent runs on a task (WS-55 EA-12a, EA12-9) ──────
    # The routes serve an OUTSIDE agent over MCP (external_agent_access.md
    # §12.1). The in-product chat gets them in EA-12e.
    Route("GET", "/projects/tasks/{task_id}/agent-runs", "agent_runs", "A"),
    # WS-64 OP-6e (D-OP-13): the chat lists the member's waiting requests.
    Route("GET", "/projects/agent-runs", "waiting_agent_requests", "A"),
    Route("GET", "/projects/agent-runs/{run_id}", "agent_runs", "A"),
    Route("POST", "/projects/tasks/{task_id}/agent-runs", "start_agent_run", "B"),
    Route("POST", "/projects/agent-runs/{run_id}/activities", "post_agent_activity", "B"),
    Route("POST", "/projects/agent-runs/{run_id}/finish", "finish_agent_run", "B"),
    # WS-55 EA-14a. The holder, the run's member, an assignee or an admin gives
    # a task up. The assignees stay, and the task moves to its lane (task 3648), a
    # status write on a task the caller holds, so class B.
    Route("POST", "/projects/agent-runs/{run_id}/release", "release_agent_run", "B"),
    # WS-MCP SW-62 item 4 (task 4137). A person releases the open runs of one
    # session node of the Agents map, dark behind AGENT_BULK_RELEASE_ORGS.
    Route("POST", "/projects/agents/sessions/{node_id}/release", "", "X",
          _SESSION_RELEASE_REASON),
    # WS-55 SW-11a (spec §12.7). A person hands a stalled run back to an agent:
    # one member prompt, with the rule of Release. The task does not change, so
    # class B. The chat gets the tool with the other run tools in EA-12e.
    Route("POST", "/projects/agent-runs/{run_id}/resume", "resume_agent_run", "B"),
    # SW-43a (spec agent_coordination.md §3.9). The run's member takes back an
    # answer that no agent has read. It writes one marker prompt and changes
    # no task. SW-43b: the same member swaps the answer for a new one in one
    # write, a withdraw marker and a new prompt. SW-43c builds ONE chat tool for
    # both, class C as `answer_decision` is: an agent acts on an answer as soon
    # as it reads it, so the change is hard to undo, and a held chat holds the
    # tool off (RX-1, D169). One card for each act. One tool, because the plan
    # pack has room for one tool more (`test_projects_packs.py`).
    Route("POST", "/projects/agent-runs/{run_id}/answer/withdraw", "change_agent_answer", "C"),
    Route("POST", "/projects/agent-runs/{run_id}/answer/replace", "change_agent_answer", "C"),
    # WS-55 MCP-G15. An outside agent records a decision that its member made
    # outside Metorite, on its own awaiting run. It writes an agent response
    # and changes no task, so class B. The chat acts as the member, and the
    # member answers the question on the task, so the chat waits for EA-12e.
    Route("POST", "/projects/agent-runs/{run_id}/outside-decision",
          "record_outside_decision", "B"),
    # WS-MCP SW-32 (task 1049). An outside agent sets the checklist of its own
    # run. It writes a plan on the run and an action line, and changes no
    # task, so class B. The chat has no run of its own, so it gets no tool.
    Route("PUT", "/projects/agent-runs/{run_id}/plan", "set_run_plan", "B"),
    # WS-55 EA-6g (EA3-40). An outside agent ASKS to archive over MCP: the
    # request writes a question and archives nothing, so it is class B. The
    # run's member answers on the task. The approval archives, so it is
    # class C, and it stays out of MCP_ROUTES (external_agent_access.md §9.5).
    Route("POST", "/projects/tasks/{task_id}/archive-request", "request_task_archive", "B"),
    # WS-64 OP-6e (D-OP-13): only the run's member answers, on the task card.
    # The chat lists the request (`waiting_agent_requests`) and links the card.
    Route("POST", "/projects/agent-runs/{run_id}/archive-approval", "", "X", _CARD_ANSWER_REASON),
    # AP-16 (task 5284): the take is a person act on the Everyone tab.
    Route("POST", "/projects/agent-runs/{run_id}/questions/{question_id}/take", "", "X",
          _TAKE_QUESTION_REASON),
    # SW-121a (task 5037): the stand-in record. SW-121c maps the chat tools.
    Route("GET", "/projects/answer-stand-ins", "", "X", _STAND_IN_REASON),
    Route("GET", "/projects/answer-stand-ins/candidates", "", "X", _STAND_IN_REASON),
    Route("POST", "/projects/answer-stand-ins", "", "X", _STAND_IN_REASON),
    Route("DELETE", "/projects/answer-stand-ins/{record_id}", "", "X", _STAND_IN_REASON),
    # SW-39: the child runs of a run. Not a chat act (see the reason). SW-114:
    # the POST is a pair of MCP_WRITE_ROUTES, the route of `report_subagent`,
    # and `test_mcp_edge_coverage.py` names it in CLASS_X_WRITES.
    Route("GET", "/projects/agent-runs/{run_id}/children", "", "X", _CHILD_RUN_REASON),
    Route("POST", "/projects/agent-runs/{run_id}/children", "", "X", _CHILD_RUN_REASON),
    # SW-116: the jobs of a run. A pair of MCP_WRITE_ROUTES, the route of
    # `report_job`, and `test_mcp_edge_coverage.py` names it in CLASS_X_WRITES.
    Route("POST", "/projects/agent-runs/{run_id}/jobs", "", "X", _JOB_REASON),
    Route("POST", "/projects/agent-runs/{run_id}/dispatches", "", "X", _DISPATCH_REASON),
    # WS-MCP SW-64 (task 5462): a steer or a pause to a running agent, by a person.
    Route("POST", "/projects/agent-runs/{run_id}/notices", "", "X", _NOTICE_REASON),
    # WS-MCP EOS-3 (task 5463): one steer or pause to each run of a target.
    Route("POST", "/projects/agent-notices", "", "X", _NOTICE_REASON),
    # WS-55 EA-6h (EA3-51). The ONE destructive pair of MCP_WRITE_ROUTES. It
    # is class X: the chat never reaches it. `test_mcp_edge_coverage.py`
    # names it as the one class X pair that the edge may hold (§9.5).
    Route("POST", "/projects/tasks/{task_id}/agent-delete", "", "X", _AGENT_DELETE_REASON),
    # ── agent_summary.py — the strip above the board (WS-55 EA-13e, EA3-43) ──
    # Five counts over the tasks the caller can see. A read, so class A. The
    # chat reads the same counts through a tool after EA-12e.
    Route("GET", "/projects/{project_id}/agent-summary", "agent_summary", "A"),
    # WS-AGA AGA-7 (agents_view.md §6): the member view of agents, dark behind
    # AGENTS_VIEW_ORGS. A read, so class A. AGA-11 (task 2125) built its chat
    # tool `agents_list`. It is in no door set (no MCP_ROUTES row).
    # WS-MCP SW-102 adds `shape=map` (the map read, dark behind
    # AGENT_MAP_ORGS too) to the same route. The manifest keys on the method
    # and the path, so the map shares this class A row and its tool.
    Route("GET", "/projects/agents/overview", "agents_list", "A"),
    # WS-AGA AGA-9: the drill-down, the last 40 runs of one agent, dark behind
    # the same flag. A read, so class A. Its tool is `agent_recent_runs`
    # (AGA-11, task 2125). It is in no door set.
    Route("GET", "/projects/agents/{agent_key}/runs", "agent_recent_runs", "A"),
    # ── needs_attention.py — Needs attention (WS-55 SW-11a, spec §12.7) ──────
    # Stalled runs, open runs of closed tasks and tasks blocked by parked work,
    # over the tasks the caller can see. A read, so class A, and the chat asks
    # nothing for it.
    Route("GET", "/projects/needs-attention", "needs_attention", "A"),
    # ── agent_questions.py — Questions for me (WS-55 EA-18a, spec §12.8) ─────
    # The agent questions that wait on the reader. A read, so class A. The chat
    # reads it through `agent_questions` (WS-55 EA-18d). The member answers
    # through `answer_agent_question`, a composite of `post_agent_activity`.
    Route("GET", "/projects/agent-questions", "agent_questions", "A"),
    Route("PUT", "/projects/tasks/{task_id}/watch", "watch", "B"),
    Route("DELETE", "/projects/tasks/{task_id}/watch", "watch", "B"),
    Route("GET", "/projects/tasks/{task_id}/watchers", "watchers", "A"),
    Route("PUT", "/projects/nodes/{project_id}/watch", "watch", "B"),
    Route("DELETE", "/projects/nodes/{project_id}/watch", "watch", "B"),
    Route("GET", "/projects/nodes/{project_id}/watchers", "watchers", "A"),
    # ── intake.py · notifications.py ─────────────────────────────────────
    Route("POST", "/projects/intake", "capture_intake", "B"),
    Route("GET", "/projects/intake", "intake_queue", "A"),
    Route("POST", "/projects/intake/{task_id}/accept", "triage_intake", "B"),
    Route("POST", "/projects/intake/{task_id}/decline", "triage_intake", "B"),
    Route("POST", "/projects/intake/{task_id}/duplicate", "triage_intake", "B"),
    Route("POST", "/projects/intake/{task_id}/snooze", "triage_intake", "B"),
    # WS-SF SF-4 (task 4310): the Undo of an attach on the Triage rail. The
    # app can undo it, so class B. The chat undoes it with the
    # `undo_duplicate` action of `triage_intake`.
    Route("POST", "/projects/intake/{task_id}/undo-duplicate", "triage_intake", "B"),
    # WS-SF SF-4d (task 4649): the stored triage verdicts of the queue, for
    # the Triage rail. Dark behind TRIAGE_VERDICT_ORGS. SF-5b (task 4385)
    # built the read tool `triage_verdict`, so the row is class A. The class B
    # `check_known_bug` reads it before its card (COMPOSITE). It is in no door
    # set (no MCP_ROUTES row): SF-5c waits on an owner ruling.
    Route("GET", "/projects/intake/verdicts", "triage_verdict", "A"),
    Route("GET", "/projects/notifications", "notifications", "A"),
    Route("POST", "/projects/notifications/read", "mark_notifications_read", "B"),
    # ── templates.py (WS-39 TPL-1a, task 18) ─────────────────────────────
    # Dark behind PROJECTS_TEMPLATES_ORGS. A template is org-wide. The save
    # and the apply are class C: one card each, and neither has an undo in
    # the app. The MCP edge reaches the list only. The save and the apply
    # stay off it until each has a preview and a confirm step (§14.8).
    Route("GET", "/projects/templates", "list_templates", "A"),
    Route("POST", "/projects/templates", "save_as_template", "C"),
    Route("POST", "/projects/templates/{template_id}/apply", "create_project_from_template", "C"),
    # ── teams.py (WS-39 T-1, task 2532) ──────────────────────────────────
    # Dark behind TEAMS_ORGS. The teams of the member and the spaces of each.
    # A read, so class A. T-6 (task 2537) builds the chat and MCP read.
    Route("GET", "/projects/teams", "list_teams", "A"),
)

#: Tools the manifest names that no slice has built yet, with the slice that
#: builds each. The coverage fence holds this against ``__all__``: a tool is
#: exported OR it is here, never both and never neither.
PLANNED: dict[str, str] = {
    # MCP-G21: the route is built. The chat reads people through `people_for`.
    "assignable_members": "Metorite task 2216, chat parity for the assignable member list",
    # MCP-G19a: the route is built. The chat tool waits on Metorite task 2223.
    "board_stats": "Metorite task 2223, chat parity for the board count",
    # SW-45 (task 1878): the route is built, and the MCP `my_work` reads it.
    # The chat `my_work` does not show the group yet (agent_coordination.md SW-45).
    "own_app_free": "WS-MCP SW-45 follow-up, chat parity for the own_app_free group of my_work",
    # LBB-2 (task 4041): the route is built, and the MCP `my_work` reads it with the
    # agent label of the session. A person's chat holds no PR of an agent label, so
    # the chat tool waits (engineering_practice.md section 7b.2).
    "land_your_pr": "LBB-2 follow-up, chat parity for the land_your_pr rows of my_work",
    # S2 (2026-09-22) shipped the fifteen daily class B verbs. S2b
    # (2026-09-23) shipped the rest of class B and the two reads it needed
    # (`recurrence`, `my_task`).
    # S3 (2026-09-23) shipped the seventeen class C acts (`guarded.py`).
    # WS-39 S6b (2026-09-23) added the personal-areas read, and WS-46 P7
    # (2026-10-06) built it (G17).
    # S4 (2026-09-23) shipped the workflows, the views and the forms. S5
    # (2026-09-23) shipped the rest: views, calendar, contexts, watchers,
    # intake, notifications, grants (`inbox.py`). Every other tool the
    # manifest names is built.
    # WS-55 EA-12a (2026-10-14) added the agent-run routes for an outside
    # agent. The in-product chat gets their tools in EA-12e (EA12-9).
    "agent_runs": "WS-55 EA-12e, in-product chat parity",
    "start_agent_run": "WS-55 EA-12e, in-product chat parity",
    "post_agent_activity": "WS-55 EA-12e, in-product chat parity",
    "finish_agent_run": "WS-55 EA-12e, in-product chat parity",
    # WS-55 EA-14a. A person releases a run from the card. The chat gets the
    # tool with the other run tools in EA-12e.
    "release_agent_run": "WS-55 EA-12e, in-product chat parity",
    # WS-39 SP-1 built the cycle routes. SP-5a (task 964) built six of their
    # tools in the chat. These two wait for a later slice.
    "update_cycle": "Metorite task 964, a later SP-5 slice: edit a cycle in the chat",
    "delete_cycle": "Metorite task 964, a later SP-5 slice: delete a planned cycle in the chat",
    # WS-55 SW-11a. A person resumes a stalled run from Needs attention. The
    # chat gets the tool with the other run tools in EA-12e.
    "resume_agent_run": "WS-55 EA-12e, in-product chat parity",
    # SW-43c (2026-11-11) built `change_agent_answer` for the withdraw and the
    # replace of SW-43a and SW-43b.
    # WS-55 EA-13e (2026-10-18) added the summary route for the board strip.
    "agent_summary": "WS-55, in-product chat parity, after EA-12e",
    # WS-AGA AGA-11 (task 2125) built `agents_list` and `agent_recent_runs`
    # in the projects-authority pack.
    # WS-55 EA-6b (2026-10-15) added the claim route for an outside agent.
    # The chat assigns through `assign` and moves through `update_task`.
    "claim_task": "WS-55, in-product chat parity, after EA-12e",
    # WS-MCP SW-23 (2026-11-11) added the report of a Check for an outside
    # agent. The chat moves a task through `update_task`.
    "report_check": "WS-MCP SW-23 follow-up, in-product chat parity, after EA-12e",
    # WS-MCP SW-18a (2026-11-11) added the approve of agent work, a person's
    # act, dark. SW-18b added the request for changes on the same route. The
    # chat gets both in SW-18c (task 4581), with one card, and a refusal of a
    # run with no person present before the card. The setting is a key of the
    # policy store (`POST /agent-policies`, SW-94), not a route of this
    # manifest.
    "approve_agent_work": "WS-MCP SW-18c (task 4581), in-product chat parity",
    # WS-55 EA-6g (2026-10-15) added the archive request and its approval.
    # The chat archives through `archive_task`.
    "request_task_archive": "WS-55, in-product chat parity, after EA-12e",
    # WS-55 MCP-G15 (2026-11-04) added the outside decision for an outside
    # agent. The chat acts as the member, who answers on the task.
    "record_outside_decision": "WS-55, in-product chat parity, after EA-12e",
    # WS-MCP SW-32 (2026-11-11) added the run plan for an outside agent. The
    # chat has no run of its own.
    "set_run_plan": "WS-MCP SW-32, in-product chat parity, after EA-12e",
    # WS-39 T-1 (2026-11-11) added the read of the teams of a member. The chat
    # and the MCP get it through the app door in T-6.
    "list_teams": "Metorite task 2537, T-6 the teams in the chat and over the MCP",
    # ⚠️ `approve_task_archive` is NOT a chat tool, ever (EA3-40, D-OP-13). Its
    # route is class X with a reason, and `waiting_agent_requests` lists it.
    # WS-66 RM-3 (2026-10-25) built the seven reminder tools that RM-1 planned.
}


#: A COMPOSITE tool writes through another tool's routes under ONE card, so
#: the member signs once for one act. ``create_task`` assigns through
#: ``assign``'s route after the create; ``add_subtasks`` creates through
#: ``create_task``'s. The class of a composite is the class of what it
#: reaches. ``test_projects_agent_writes.py`` holds every non-GET a tool
#: issues to its own routes or to these.
COMPOSITE: dict[str, frozenset[str]] = {
    # WS-46 P1 (D91): a repeating task is one act, so the rule is the second
    # write under the create's one card (`PUT …/recurrence`). WS-46 P6 sends
    # the custom values in the create itself, which checks them (#679).
    # WS-46 P7: a weekly rule with no day takes today in the member's zone,
    # from my_work's `GET /projects/my/today`.
    # WS-IMG IMG-2: `files` posts each file through `attach_to_task`'s route
    # and then patches the description through `update_task`'s, under the
    # same card. Its own row makes it class B. A held chat refuses `files`.
    "create_task": frozenset({"assign", "set_recurrence", "my_work", "attach_to_task"}),
    "set_recurrence": frozenset({"my_work"}),
    # WS-46 P7: a block time with no offset is read in the member's zone.
    "set_my_overlay": frozenset({"my_work"}),
    "bulk_update": frozenset({"my_work"}),
    # WS-46 P1: the detail prints "Repeats:" from the `recurrence` read.
    "task_detail": frozenset({"recurrence"}),
    # D-OP-10 (OP-7): the card lists the subtasks it offers before it asks.
    "delete_task": frozenset({"task_detail"}),
    # WS-AP AP-10a: each ask tool reads the asks of the member on the task
    # (`GET /projects/decisions?task_id=`) before its one card.
    "ask_person": frozenset({"my_decisions"}),
    "withdraw_ask": frozenset({"my_decisions"}),
    "add_subtasks": frozenset({"create_task"}),
    # WS-SF SF-5b (task 4385): the verdict card of one intake item. It reads
    # the verdict through `triage_verdict`'s route, and Approve writes through
    # `triage_intake`'s duplicate or accept route under the one card.
    "check_known_bug": frozenset({"triage_verdict", "triage_intake"}),
    # WS-55 EA-18d (spec §12.8): the member answers one agent question under
    # one card. The write is ONE `prompt` on `POST …/agent-runs/{id}/activities`,
    # which stays the route of `post_agent_activity` (PLANNED for EA-12e). The
    # server decides who may answer (`may_answer_run`).
    "answer_agent_question": frozenset({"post_agent_activity"}),
    # The create route's INSERT has no `required` column; the flag is a
    # PATCH under the same card (S2b verifier).
    "create_field": frozenset({"update_field"}),
    # S4 — the views read through the reads' routes and draw a template.
    "render_timeline": frozenset({"task_detail"}),
    "render_board": frozenset({"project_summary", "vocabulary", "list_tasks"}),
    "render_tasks": frozenset({"list_tasks", "vocabulary"}),
    "render_report": frozenset({"report_render"}),
    # WS-64 OP-6d: each tool reads the report (for its name and `can_edit`), and the
    # three writes read the list and the directory names before their card.
    "report_recipients": frozenset({"report_render", "people_for"}),
    "add_report_recipient": frozenset({"report_render", "report_recipients", "people_for"}),
    "remove_report_recipient": frozenset({"report_render", "report_recipients", "people_for"}),
    "set_report_schedule": frozenset({"report_render", "report_recipients", "people_for"}),
    "status_report": frozenset(
        {"project_summary", "analytics_stuck", "analytics_load", "analytics_outlook"}
    ),
    # S4 — the forms draw an editable card, then write through the class B
    # tools' routes under those tools' own confirmation card.
    # S5 — three reads name the row through another read's route.
    "watchers": frozenset({"task_detail", "project_summary"}),
    "project_access": frozenset({"project_summary"}),
    "project_authorities": frozenset({"project_summary"}),
    # WS-39 LP-1a: both tools read the node to name the project. The post
    # also reads the newest update first, so a dark flag shows no card.
    "list_project_updates": frozenset({"project_summary"}),
    "post_project_update": frozenset({"project_summary", "list_project_updates"}),
    "delete_project_update": frozenset({"project_summary", "list_project_updates"}),
    # WS-39 SP-5a: the cycle tools read the node, the cycle and the task
    # before a card, so a dark flag or a wrong id shows a sentence and no card.
    "list_cycles": frozenset({"project_summary"}),
    "create_cycle": frozenset({"project_summary", "list_cycles"}),
    "plan_cycle": frozenset({"cycle_detail", "task_detail"}),
    "start_cycle": frozenset({"cycle_detail", "list_cycles"}),
    "close_cycle": frozenset({"cycle_detail", "list_cycles"}),
    "project_views": frozenset({"project_summary"}),
    "edit_task": frozenset({"update_task"}),
    "edit_project": frozenset({"update_project"}),
    # S7d — the plan also writes its `blocks` links under the same card.
    "propose_plan": frozenset({"create_project", "create_task", "link_tasks"}),
    # WS-46 P13 — several new tasks in one project under ONE confirmation
    # card. Each row is create_task's own write, and its assign PUT after.
    # Review round 2: the read before the card sends `include_triage` on
    # list_tasks' route, so F2 holds that claim too.
    "create_tasks": frozenset({"create_task", "list_tasks"}),
    # H-273 — several new tags, or several new types, under ONE confirmation
    # card. Each ticked row is one POST to the single tool's own route.
    "create_tags": frozenset({"create_tag"}),
    "create_types": frozenset({"create_type"}),
    # 2026-10-18 — several tasks filed into their projects under ONE card
    # with a checkbox for each task. Each ticked row is move_task's own
    # planned write (`_plan_move`, `_Move.send`), on move_task's routes.
    "file_tasks": frozenset({"move_task"}),
    # 2026-10-19 — several links under ONE card with a checkbox for each
    # link. Each ticked row is link_tasks' own POST.
    "link_tasks_batch": frozenset({"link_tasks"}),
    # WS-PJP PJP-4 — several edits under ONE card with a checkbox for each
    # task. Each ticked row is update_task's own planned PATCH
    # (`_plan_task_edit`), on update_task's route.
    "update_tasks": frozenset({"update_task"}),
    # S6 — navigation reads the row it opens, then dispatches to the page.
    "open_in_app": frozenset({"task_detail", "project_summary"}),
    # WS-66 RM-3 (D114): the reminder tools read the member's saved zone
    # (my_work's `GET /projects/my/today`), and the writes read the member's
    # own list (list_reminders' route) to name the reminder on the card. No
    # route reads one reminder. `reschedule_reminder` reaches both moves.
    "list_reminders": frozenset({"my_work"}),
    "set_reminder": frozenset({"my_work"}),
    "update_reminder": frozenset({"list_reminders", "my_work"}),
    "reschedule_reminder": frozenset({"list_reminders", "my_work"}),
    "resolve_reminder": frozenset({"list_reminders"}),
    "reopen_reminder": frozenset({"list_reminders"}),
    "promote_reminder": frozenset({"list_reminders"}),
    # WS-46 P11 — what the page shows: the node read, and the views read for a
    # saved view by name. It writes nothing.
    "show_view": frozenset({"project_summary", "project_views"}),
    # WS-39 TPL-1a: each template write reads the template list before its
    # card, the save for a taken name and the apply for its one template by
    # id. Each also reads the project (project_summary's route).
    "save_as_template": frozenset({"list_templates", "project_summary"}),
    "create_project_from_template": frozenset({"list_templates", "project_summary"}),
    # SF-7a: before the card, the tool reads the project, to name it.
    "set_project_github_repo": frozenset({"project_summary"}),
    # SW-43c: before the card, the tool reads the task, the runs of the task
    # and the one run, to name the question and the answer.
    "change_agent_answer": frozenset({"task_detail", "agent_runs"}),
}

#: POST routes that WRITE NOTHING. A preview computes what an act would do
#: and returns it. The fences treat these as reads, so a tool may call one
#: before its card — it is how the card gets its numbers (D-PM-29).
READ_ONLY_POSTS: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", "/projects/tasks/move/preview"),
        ("POST", "/projects/nodes/{project_id}/status-set/preview"),
        ("POST", "/projects/plan/preview"),
        ("POST", "/projects/reports/preview"),
    }
)


# ── WS-46 P4 (D91, fence F2) — every request FIELD, not only every route ─────
#
# Spec: ``project-docs/specs/projects_agent_parity.md`` §6.3. D-PM-37 holds
# each ROUTE to a decision. These three tables hold each FIELD of a mapped
# route's request to one. ``tests/unit/test_projects_field_parity.py`` reads
# the fields from FastAPI's own ``route.dependant`` (the body model's fields,
# the query parameters and the route's own headers), and fails on a field
# that is in none of the three, or in more than one. So a new field on a
# Projects route cannot merge until its author decides what the chat does
# with it. Class X routes have no tool, and their fields are not held here.
#
# The wire name is the key: an alias (``from``, ``If-Match``) where the route
# declares one. A dict body with no model is one field, the parameter name.

#: Headers a route's DEPENDENCY declares. They are the auth seam, and the
#: client sets each one from the run binding, never from a tool argument
#: (R11, user_management_contract.md). The fence ignores these four and
#: fails on any other header a dependency adds.
IDENTITY_HEADERS: frozenset[str] = frozenset(
    {"x-user-email", "x-user-role", "authorization", "x-actor-via", "x-run-agent",
     "x-run-task"}
)

#: For each mapped route: request field -> the tool that sends it. The value is
#: ``"tool.argument"`` when an argument sets the field, or ``"tool"`` when the
#: tool sets it by itself (a fixed page size, ``include_subtree``). One witness
#: per field is enough. The fence calls each witness through the fake gateway
#: and asserts that the request carries the field, so a claim the tool does
#: not honour fails.
#:
#: WS-46 P13: a value may also be a TUPLE of witnesses, when a second tool
#: sends the same field. ``"tool.argument.key"`` names one key of a JSON row
#: argument, for example ``create_tasks.tasks.due``. The fence checks each
#: witness of the tuple on the wire.
SENDS: dict[tuple[str, str], dict[str, str | tuple[str, ...]]] = {
    # ── the plan engine (SP-12) ──────────────────────────────────────────
    ("GET", "/projects/plan/analysis"): {"root_task_id": "get_plan"},
    # ── agent runs (WS-64 OP-6e) ─────────────────────────────────────────
    ("GET", "/projects/agent-runs"): {
        "status": "waiting_agent_requests",
        "limit": "waiting_agent_requests",
        "order": "waiting_agent_requests",
    },
    # ── Questions for me (WS-55 EA-18d, spec §12.8) ──────────────────────
    ("GET", "/projects/agent-questions"): {
        "scope": "agent_questions.scope",
        "project": "agent_questions.project_id",
        "sort": "agent_questions.sort",
        "offset": "agent_questions.offset",
        "limit": "agent_questions",
    },
    # ── the member's own answer to an agent (SW-43c) ─────────────────────
    ("POST", "/projects/agent-runs/{run_id}/answer/withdraw"): {
        "answer_id": "change_agent_answer.withdraw",
        "idempotency_key": "change_agent_answer.withdraw",
    },
    ("POST", "/projects/agent-runs/{run_id}/answer/replace"): {
        "answer_id": "change_agent_answer.option",
        "selected": "change_agent_answer.option",
        "body": "change_agent_answer.answer",
        "idempotency_key": "change_agent_answer.option",
    },
    # ── Needs attention (WS-55 SW-11a) ───────────────────────────────────
    ("GET", "/projects/needs-attention"): {
        "project_id": "needs_attention.project_id",
        "mine": "needs_attention.mine",
        "offset": "needs_attention.offset",
        "limit": "needs_attention",
    },
    # ── tasks ────────────────────────────────────────────────────────────
    ("PUT", "/projects/nodes/{project_id}/github-repo"): {
        "full_name": "set_project_github_repo.repository",
    },
    ("GET", "/projects/tasks"): {
        "project_id": "list_tasks.project_id",
        "include_subtree": "list_tasks.include_subtree",
        "q": "list_tasks.query",
        "include_archived": "list_tasks.include_archived",
        "status_category": "list_tasks.status_category",
        "assignees": "list_tasks.assignee",
        "unassigned": "list_tasks.unassigned",
        "overdue": "list_tasks.overdue",
        "due_before": "list_tasks.due_before",
        "tags": "list_tasks.tags",
        "watching": "list_tasks.watching",
        "page": "list_tasks.page",
        "page_size": "list_tasks.page_size",
        # WS-46 P13 review round 2: the read before a batch's card takes the
        # triage lane too, so a twin in triage starts unticked.
        "include_triage": "create_tasks",
    },
    # WS-46 P13: create_tasks sends each field from one key of each row.
    ("POST", "/projects/tasks"): {
        "project_id": ("create_task.project_id", "create_tasks.project_id"),
        "parent_task_id": (
            "create_task.parent_task_id",
            "create_tasks.tasks.parent_task_id",
        ),
        "status_id": ("create_task.status", "create_tasks.tasks.status"),
        "title": ("create_task.title", "create_tasks.tasks.title"),
        "description": ("create_task.description", "create_tasks.tasks.description"),
        "importance": ("create_task.important", "create_tasks.tasks.important"),
        "leveraged": ("create_task.leveraged", "create_tasks.tasks.leveraged"),
        "estimate_mins": ("create_task.estimate_mins", "create_tasks.tasks.estimate_mins"),
        "due_at": ("create_task.due", "create_tasks.tasks.due"),
        "tags": ("create_task.tags", "create_tasks.tasks.tags"),
        # WS-46 P6: G5, G6 and G7. The route checks each custom value
        # through `custom_fields.apply_values` (#679), before the insert.
        "start_date": ("create_task.start", "create_tasks.tasks.start"),
        "type_id": ("create_task.type", "create_tasks.tasks.type"),
        "custom_fields": ("create_task.fields", "create_tasks.tasks.fields"),
        # WS-46 P9 (G10): where a task came from. The chat sends `email` for
        # a task made from a mail that email-assistant described.
        "source": ("create_task.source", "create_tasks.tasks.source"),
    },
    ("PATCH", "/projects/tasks/{task_id}"): {
        "status_id": "update_task.status",
        "title": "update_task.title",
        "description": "update_task.description",
        "importance": "update_task.important",
        "leveraged": "update_task.leveraged",
        "estimate_mins": "update_task.estimate_mins",
        "start_date": "update_task.start",
        "due_at": "update_task.due",
        "tags": "update_task.tags",
        # WS-46 P6: G6, G7 and G9.
        "type_id": "update_task.type",
        "custom_fields": "update_task.fields",
        "include_subtasks": "update_task.include_subtasks",
    },
    # D-OP-10 (OP-7): the card sends the ids that the member ticked.
    ("DELETE", "/projects/tasks/{task_id}"): {
        "delete_subtask_ids": "delete_task.subtasks_to_delete",
        "delete_all_subtasks": "delete_task.subtasks_to_delete",
    },
    ("POST", "/projects/tasks/{task_id}/move"): {
        "parent_task_id": "move_task.parent_task_id",
        # WS-46 P6 (G8): a move WITH the destination's required fields is
        # this route, one task at a time, as the app's promote door is.
        "project_id": "move_task.destination_project_id",
        "custom_fields": "move_task.fields",
        "include_subtasks": "move_task.include_subtasks",
    },
    ("PUT", "/projects/tasks/{task_id}/assignees"): {
        "assignees": ("assign.assignees", "create_tasks.tasks.assignees"),
    },
    ("POST", "/projects/tasks/{task_id}/links"): {
        "target_task_id": "link_tasks.other_task_id",
        "link_type": "link_tasks.link_type",
    },
    # SP-8a: the whole contract, from the tool's parts.
    ("PUT", "/projects/tasks/{task_id}/epic-contract"): {
        "epic_contract": "set_epic_contract.acceptance",
    },
    # WS-57 TR-3: the chat's reads take the stored rows and call no GitHub.
    ("GET", "/projects/tasks/{task_id}/refs"): {"refresh": "task_detail"},
    # WS-57 TR-3: the URL and the optional title the member gave.
    ("POST", "/projects/tasks/{task_id}/refs"): {
        "url": "add_task_ref.url",
        "title": "add_task_ref.title",
        # The chat stores the link and reads no GitHub (open_world=False).
        "refresh": "add_task_ref",
    },
    ("POST", "/projects/tasks/bulk"): {
        "task_ids": "bulk_update.task_ids",
        "patch": "bulk_update.status",
        "assignees_add": "bulk_update.assignees_add",
        "assignees_remove": "bulk_update.assignees_remove",
        "tags_add": "bulk_update.tags_add",
        "tags_remove": "bulk_update.tags_remove",
        "action": "bulk_update.action",
        "include_subtasks": "bulk_update.include_subtasks",
        # WS-46 P7 (G16): the member's own overlay on every task of a selection.
        "personal": "bulk_update.personal",
    },
    ("POST", "/projects/tasks/move/preview"): {
        "task_ids": "move_task.task_ids",
        "destination_project_id": "move_task.destination_project_id",
        "include_subtasks": "move_task.include_subtasks",
    },
    ("POST", "/projects/tasks/move"): {
        "task_ids": "move_task.task_ids",
        "destination_project_id": "move_task.destination_project_id",
        "accept_drops": "move_task",
        "accepted_drops": "move_task",
        "include_subtasks": "move_task.include_subtasks",
    },
    # WS-46 P6 (G9, D-PM-38): the two lifecycle doors read it as a query flag.
    ("POST", "/projects/tasks/{task_id}/archive"): {
        "include_subtasks": "archive_task.include_subtasks",
    },
    ("POST", "/projects/tasks/{task_id}/complete"): {
        "include_subtasks": "complete.include_subtasks",
    },
    ("POST", "/projects/tasks/{task_id}/merge"): {"sources": "merge_tasks.source_task_ids"},
    ("GET", "/projects/search"): {
        "q": "find_tasks.query", "limit": "find_tasks.limit",
        # reads.py sends it with every search, so it is not an argument.
        "most_words": "find_tasks",
    },
    # WS-SF SF-2: the tasks most like a report, by text or by a capture.
    ("GET", "/projects/search/similar"): {
        "q": "find_similar_tasks.text", "task_id": "find_similar_tasks.task_id",
        "source": "find_similar_tasks.source",
        "source_ref": "find_similar_tasks.source_ref",
        "limit": "find_similar_tasks.limit",
    },
    # ── activity ─────────────────────────────────────────────────────────
    ("GET", "/projects/tasks/{task_id}/timeline"): {
        "kind": "render_timeline.kind",
        "page": "task_detail",
        "page_size": "task_detail",
    },
    ("POST", "/projects/tasks/{task_id}/comments"): {
        "body": "comment.body",
        "parent_id": "comment.reply_to",
    },
    ("PATCH", "/projects/comments/{activity_id}"): {"body": "edit_comment.body"},
    # ── statuses, types, fields, tags ────────────────────────────────────
    ("POST", "/projects/nodes/{project_id}/statuses"): {
        "name": "create_status.name",
        "color": "create_status.color",
        "position": "create_status",
        "category": "create_status.category",
    },
    ("PATCH", "/projects/statuses/{status_id}"): {
        "name": "update_status.name",
        "color": "update_status.color",
        "position": "update_status.position",
        "category": "update_status.category",
    },
    ("DELETE", "/projects/statuses/{status_id}"): {"move_to": "delete_status.move_to"},
    ("POST", "/projects/nodes/{project_id}/status-set/preview"): {
        "mode": "set_status_set.mode",
        "copy_from": "set_status_set.copy_from",
    },
    ("POST", "/projects/nodes/{project_id}/status-set"): {
        "mode": "set_status_set.mode",
        "copy_from": "set_status_set.copy_from",
    },
    # H-273: create_types sends each field from one key of each row.
    ("POST", "/projects/nodes/{project_id}/types"): {
        "name": ("create_type.name", "create_types.types.name"),
        "icon": ("create_type.icon", "create_types.types.icon"),
        "color": ("create_type.color", "create_types.types.color"),
        "is_default": "create_type.is_default",
        "scope": "create_type.org_wide",
        "is_epic": ("create_type.is_epic", "create_types.types.is_epic"),
    },
    ("PATCH", "/projects/types/{type_id}"): {
        "name": "update_type.name",
        "icon": "update_type.icon",
        "color": "update_type.color",
        "is_default": "update_type.make_default",
        "is_epic": "update_type.epic",
    },
    ("POST", "/projects/nodes/{project_id}/fields"): {
        "name": "create_field.name",
        "description": "create_field.description",
        "field_type": "create_field.field_type",
        "options": "create_field.options",
        "scope": "create_field.org_wide",
    },
    ("PATCH", "/projects/fields/{field_id}"): {
        "name": "update_field.name",
        "description": "update_field.description",
        "field_type": "update_field.field_type",
        "options": "update_field.options",
        "required": "update_field.required",
    },
    # H-273: create_tags sends each field from one key of each row.
    ("POST", "/projects/nodes/{project_id}/tags"): {
        "name": ("create_tag.name", "create_tags.tags.name"),
        "color": ("create_tag.color", "create_tags.tags.color"),
        "description": ("create_tag.description", "create_tags.tags.description"),
        "scope": "create_tag.org_wide",
    },
    ("PATCH", "/projects/tags/{tag_id}"): {
        "name": "update_tag.name",
        "color": "update_tag.color",
        "description": "update_tag.description",
    },
    ("POST", "/projects/tags/{tag_id}/merge"): {"into_tag_id": "merge_tags.into"},
    # ── the tree and the views ───────────────────────────────────────────
    ("POST", "/projects/nodes"): {
        "name": "create_project.name",
        "description": "create_project.description",
        "parent_project_id": "create_project.parent_project_id",
        "kind": "create_project.kind",
        "lead": "create_project.lead",
    },
    ("PATCH", "/projects/nodes/{project_id}"): {
        "name": "update_project.name",
        "description": "update_project.description",
        "status": "update_project.status",
        "lead": "update_project.lead",
        # WS-46 P7 (G12): Space Settings and the Lifecycle panel.
        "icon": "update_project.icon",
        "icon_slot": "update_project.icon_slot",
        "archive_after_months": "update_project.archive_after_months",
        "close_after_months": "update_project.close_after_months",
        "timezone": "update_project.timezone",
    },
    ("POST", "/projects/nodes/{project_id}/move"): {
        "parent_project_id": "move_project.parent_project_id",
        # WS-46 P7 (G13): the tree drag's order among the siblings.
        "position": "move_project.place",
    },
    # WS-64 OP-10: the one direction, which the tool sets by itself.
    ("POST", "/projects/nodes/{project_id}/convert"): {
        "to": "convert_folder_to_project",
    },
    ("POST", "/projects/nodes/{project_id}/views"): {
        "name": "save_view.name",
        "view_type": "save_view.view_type",
        # WS-46 P7 (G14): the filters and the grouping of the view.
        "config": "save_view.filters",
    },
    ("PATCH", "/projects/views/{view_id}"): {
        "name": "save_view.view_id",
        "config": "save_view.filters",
    },
    # ── the member's own work ────────────────────────────────────────────
    ("GET", "/projects/assigned-to-me"): {
        "include_done": "my_work.include_done",
        "page": "my_work.page",
        "page_size": "my_work",
    },
    ("GET", "/projects/my/inbox"): {
        "include_done": "my_work.include_done",
        "page": "my_work.page",
        "page_size": "my_work",
        # WS-46 P7 (G18): "what landed on my plate".
        "untriaged": "my_work.untriaged",
    },
    # WS-46 P7 (G17)
    ("GET", "/projects/my/areas"): {"include_archived": "my_areas.include_archived"},
    # WS-64 OP-6c: the export takes the filters of list_tasks, and the columns.
    ("GET", "/projects/export/tasks.csv"): {
        "project_id": "export_tasks.project_id",
        "include_subtree": "export_tasks.include_subtree",
        "q": "export_tasks.query",
        "include_archived": "export_tasks.include_archived",
        "status_category": "export_tasks.status_category",
        "assignees": "export_tasks.assignee",
        "unassigned": "export_tasks.unassigned",
        "overdue": "export_tasks.overdue",
        "due_before": "export_tasks.due_before",
        "tags": "export_tasks.tags",
        "watching": "export_tasks.watching",
        "shown_fields": "export_tasks.shown_fields",
    },
    # WS-64 OP-6c: the file is the one part of the multipart body.
    ("POST", "/projects/tasks/{task_id}/attachments"): {"file": "attach_to_task.file_name"},
    # WS-64 OP-6b: the one field of a grant.
    ("POST", "/projects/nodes/{project_id}/grants"): {"subject": "grant_access.subject"},
    # WS-ALN ALN-4: the one field of a pin, and the removed pins of a read.
    ("GET", "/projects/nodes/{project_id}/authorities"): {
        "include_removed": "project_authorities.include_removed"
    },
    ("POST", "/projects/nodes/{project_id}/authorities"): {"page_id": "pin_authority.page_id"},
    # WS-39 LP-1a: the page of the updates, and the two fields of a post.
    ("GET", "/projects/nodes/{project_id}/updates"): {
        "limit": "list_project_updates.limit",
        "before": "list_project_updates.before",
    },
    ("POST", "/projects/nodes/{project_id}/updates"): {
        "health": "post_project_update.health",
        "body": "post_project_update.body",
    },
    # WS-39 SP-5a: the cycle routes. The page of the cycles has no query. The
    # edit, the two optional plan fields and the capacity stay in FIELD_PLANNED.
    ("POST", "/projects/nodes/{project_id}/cycles"): {
        "name": "create_cycle.name",
        "goal": "create_cycle.goal",
        "starts_on": "create_cycle.starts_on",
        "ends_on": "create_cycle.ends_on",
    },
    ("POST", "/projects/cycles/{cycle_id}/tasks"): {"task_id": "plan_cycle.add_task_ids"},
    ("POST", "/projects/cycles/{cycle_id}/start"): {"goal": "start_cycle.goal"},
    ("POST", "/projects/cycles/{cycle_id}/close"): {"choices": "close_cycle.carry_over"},
    # WS-AP AP-10a: the two ask tools read the asks of the member on ONE task.
    # my_decisions lists the decisions that name the member, across tasks.
    ("GET", "/projects/decisions"): {
        "task_id": ("ask_person.task_id", "withdraw_ask.task_id"),
    },
    # WS-ALN ALN-2a: the one field of an answer.
    ("POST", "/projects/decisions/{decision_id}/answer"): {
        "answer_key": "answer_decision.answer_key"
    },
    # WS-AP AP-10a: the person ask. The body holds no author (R5).
    ("POST", "/projects/tasks/{task_id}/asks"): {
        "addressee": "ask_person.addressee",
        "question": "ask_person.question",
        "choices": "ask_person.choices",
        "due_at": "ask_person.due_at",
    },
    # WS-64 OP-6d: one address, and the on/off of the schedule.
    ("POST", "/projects/reports/{report_id}/recipients"): {
        "payload": "add_report_recipient.recipient"
    },
    ("PATCH", "/projects/reports/{report_id}/schedule"): {
        "payload": "set_report_schedule.enabled"
    },
    # WS-64 OP-6a
    ("POST", "/projects/my/areas"): {"name": "create_area.name"},
    ("PATCH", "/projects/my/areas/{area_id}"): {"name": "rename_area.new_name"},
    ("POST", "/projects/my/tasks"): {
        "title": "create_personal_task.title",
        "next_action": "create_personal_task.next_action",
        "context": "create_personal_task.context",
        "due_at": "create_personal_task.due",
        "notes": "create_personal_task.notes",
        # WS-47 WAC-4b: a capture with a block on my calendar.
        "scheduled_start": "create_personal_task.block_start",
        "scheduled_end": "create_personal_task.block_end",
    },
    ("PATCH", "/projects/tasks/{task_id}/personal"): {
        "disposition": "set_my_overlay.disposition",
        "next_action": "set_my_overlay.next_action",
        "context": "set_my_overlay.context",
        "energy": "set_my_overlay.energy",
        "is_two_minute": "set_my_overlay.two_minute",
        # WS-46 P7 (G15): the block, the actual times, deep work and the chase.
        "scheduled_start": "set_my_overlay.block_start",
        "scheduled_end": "set_my_overlay.block_end",
        "flexible": "set_my_overlay.flexible",
        "is_hard_date": "set_my_overlay.hard_date",
        "actual_start": "set_my_overlay.actual_start",
        "actual_end": "set_my_overlay.actual_end",
        "deep_work": "set_my_overlay.deep_work",
        "waiting_on": "set_my_overlay.waiting_on",
        "delegated_at": "set_my_overlay.waiting_since",
        "expected_by": "set_my_overlay.expected_by",
        # WS-MDC CC-2: today's focus, the member's today or null.
        "focus_on": "set_my_overlay.todays_focus",
    },
    ("POST", "/projects/tasks/{task_id}/defer"): {"until": "defer.until"},
    ("GET", "/projects/my/calendar"): {"start": "calendar.start", "end": "calendar.end"},
    ("GET", "/projects/calendar"): {
        "from": "calendar.start",
        "to": "calendar.end",
        "project_id": "calendar.project_id",
        # WS-46 P5: the app's calendar sends it, so the chat's does too.
        "include_subtree": "calendar.include_subtree",
    },
    # ── recurrence ───────────────────────────────────────────────────────
    ("PUT", "/projects/tasks/{task_id}/recurrence"): {
        "freq": "set_recurrence.freq",
        "interval": "set_recurrence.interval",
        "anchor": "set_recurrence.anchor",
        "weekdays": "set_recurrence.weekdays",
        "day_of_month": "set_recurrence.day_of_month",
        "month_of_year": "set_recurrence.month_of_year",
        "until_at": "set_recurrence.until",
        "max_occurrences": "set_recurrence.max_occurrences",
    },
    # ── intake and the bell ──────────────────────────────────────────────
    ("POST", "/projects/intake"): {
        "project_id": "capture_intake.project_id",
        "title": "capture_intake.title",
        "description": "capture_intake.description",
        "importance": "capture_intake.important",
        "leveraged": "capture_intake.leveraged",
        "due_at": "capture_intake.due",
        # WS-46 P9 (G11): the app that sent it, and the reference there.
        "source": "capture_intake.source",
        "source_ref": "capture_intake.source_ref",
    },
    ("GET", "/projects/intake"): {
        "project_id": "intake_queue.project_id",
        "page": "intake_queue",
        "page_size": "intake_queue",
    },
    # WS-SF SF-5b: the verdict read. `check_known_bug` sends the one item.
    ("GET", "/projects/intake/verdicts"): {
        "project_id": "triage_verdict.project_id",
        "page": "triage_verdict",
        "page_size": "triage_verdict",
        "task_id": ("triage_verdict.task_id", "check_known_bug.task_id"),
    },
    ("POST", "/projects/intake/{task_id}/accept"): {"status_id": "triage_intake.status"},
    ("POST", "/projects/intake/{task_id}/duplicate"): {
        "duplicate_of_task_id": "triage_intake.duplicate_of",
        # WS-SF SF-5b: Approve on a duplicate verdict attaches the report.
        "attach": "check_known_bug",
    },
    ("POST", "/projects/intake/{task_id}/snooze"): {"until": "triage_intake.until"},
    ("GET", "/projects/notifications"): {
        "unread_only": "notifications.unread_only",
        "page": "notifications",
        "page_size": "notifications",
    },
    ("POST", "/projects/notifications/read"): {
        "ids": "mark_notifications_read.ids",
        "all": "mark_notifications_read.all_unread",
    },
    # ── people, fit and analytics ────────────────────────────────────────
    ("GET", "/projects/people/names"): {"emails": "people_for.emails"},
    ("GET", "/projects/assignees"): {"q": "people_for.query", "due": "people_for.due"},
    ("GET", "/projects/candidates"): {
        "title": "fit_for_task.title",
        "tags": "fit_for_task.tags",
        "due": "fit_for_task.due",
    },
    ("GET", "/projects/analytics/stuck"): {
        "project_id": "analytics_stuck.project_id",
        "include_subtree": "analytics_stuck",
    },
    ("GET", "/projects/analytics/load"): {
        "project_id": "analytics_load.project_id",
        "include_subtree": "analytics_load",
        # 2026-10-14: the page of people (test_read_tool_paging.py).
        "people_offset": "analytics_load.offset",
    },
    ("GET", "/projects/analytics/throughput"): {
        "project_id": "analytics_throughput.project_id",
        "include_subtree": "analytics_throughput",
        "weeks": "analytics_throughput.weeks",
    },
    ("GET", "/projects/analytics/finished"): {
        "project_id": "analytics_finished.project_id",
        "include_subtree": "analytics_finished",
        "weeks": "analytics_finished.weeks",
        "skip_current_week": "analytics_finished.skip_current_week",
    },
    ("GET", "/projects/analytics/outlook"): {
        "project_id": "analytics_outlook.project_id",
        "include_subtree": "analytics_outlook",
    },
    ("GET", "/projects/analytics/capacity"): {
        "project_id": "team_capacity.project_id",
        "include_subtree": "team_capacity",
        "horizon_days": "team_capacity.horizon_days",
    },
    ("GET", "/projects/analytics/conflicts"): {
        "project_id": "find_conflicts.project_id",
        "include_subtree": "find_conflicts",
        "horizon_days": "find_conflicts.horizon_days",
    },
    ("GET", "/projects/analytics/rebalance"): {
        "project_id": "rebalance.project_id",
        "include_subtree": "rebalance",
        "horizon_days": "rebalance.horizon_days",
    },
    # ── plans and reports ────────────────────────────────────────────────
    ("POST", "/projects/plan/preview"): {"rows": "propose_plan.tasks"},
    ("POST", "/projects/reports"): {"payload": "report_save.name"},
    ("PATCH", "/projects/reports/{report_id}"): {"payload": "report_save.report_id"},
    ("POST", "/projects/reports/preview"): {"payload": "render_report.template"},
    # ── the member's reminders (WS-66 RM-3, D114, G24) ───────────────────
    # The tool sets `tz` by itself: the member's saved zone, sent with each
    # time. `at` is the tool's word for `fire_at`.
    ("GET", "/projects/my/reminders"): {
        "state": "list_reminders.state",
        "start": "list_reminders.start",
        "end": "list_reminders.end",
        "limit": "list_reminders.limit",
    },
    ("POST", "/projects/my/reminders"): {
        "title": "set_reminder.title",
        "fire_at": "set_reminder.at",
        "tz": "set_reminder",
        "kind": "set_reminder.kind",
        "notes": "set_reminder.notes",
        "subject_kind": "set_reminder.subject_kind",
        "subject_id": "set_reminder.subject_id",
        "estimate_minutes": "set_reminder.estimate_minutes",
        "important": "set_reminder.important",
    },
    ("PATCH", "/projects/my/reminders/{reminder_id}"): {
        "title": "update_reminder.title",
        "fire_at": "update_reminder.at",
        "tz": "update_reminder",
        "kind": "update_reminder.kind",
        "notes": "update_reminder.notes",
        "subject_kind": "update_reminder.subject_kind",
        "subject_id": "update_reminder.subject_id",
        "estimate_minutes": "update_reminder.estimate_minutes",
        "important": "update_reminder.important",
    },
    ("POST", "/projects/my/reminders/{reminder_id}/resolve"): {
        "action": "resolve_reminder.answer",
    },
    ("POST", "/projects/my/reminders/{reminder_id}/snooze"): {
        "fire_at": "reschedule_reminder.in_minutes",
        "tz": "reschedule_reminder",
    },
    ("POST", "/projects/my/reminders/{reminder_id}/reschedule"): {
        "fire_at": "reschedule_reminder.at",
        "tz": "reschedule_reminder",
    },
    # ── templates (WS-39 TPL-1a) ─────────────────────────────────────────
    # The apply reads its one template by id before the card.
    ("GET", "/projects/templates"): {
        "template_id": "create_project_from_template.template_id",
    },
    # The tool makes the key itself, one for each approved card.
    ("POST", "/projects/templates"): {
        "project_id": "save_as_template.project_id",
        "name": "save_as_template.name",
        "description": "save_as_template.description",
        "start_date": "save_as_template.start_date",
    },
    ("POST", "/projects/templates/{template_id}/apply"): {
        "idempotency_key": "create_project_from_template",
        "parent_project_id": "create_project_from_template.parent_id",
        "name": "create_project_from_template.name",
        "description": "create_project_from_template.description",
        "start_date": "create_project_from_template.start_date",
    },
}

_ORDER_REASON = "The order of rows on screen, which a person drags in the app."
_MAPPING_CARD_REASON = (
    "The answer on the app's mapping card. Without it the server's own rule maps "
    "each row, and the preview the chat card shows already counts that rule."
)
#: MCP-G19a (task 1957). The audit filters of the agent door. The chat
#: gets them with its count tool, Metorite task 2223.
_AUDIT_FILTER_REASON = (
    "An audit filter of the agent door (MCP-G19a). The chat gets it with "
    "the board count tool, Metorite task 2223."
)
#: MCP-G19c (task 2315). The type filters of the agent door.
_AGENT_DOOR_TYPE_REASON = (
    "A type filter of the agent door (MCP-G19c). The chat tool for it is "
    "part of Metorite task 2223."
)
_STATS_ROUTE_REASON = (
    "A field of the board count route of the agent door (MCP-G19a). Its "
    "chat tool is Metorite task 2223."
)
_MEMBERS_ROUTE_REASON = (
    "The project filter of the assignable member route of the agent door "
    "(MCP-G21). Its chat tool is Metorite task 2216."
)
_READ_FILTER_REASON = (
    "A filter of the app's list. The chat narrows tasks through list_tasks, "
    "which prints the facts this filter reads."
)
#: WS-64 OP-11. The My tasks space of the app sends these. The chat has its
#: own door to the same set.
_MINE_SCOPE_REASON = (
    "The My tasks space of the app (WS-64 OP-11). The chat reads the member's "
    "own tasks through my_work, which reads the same set."
)
_MINE_OVERLAY_REASON = (
    "The member's own overlay on each row of the app's My tasks tabs. The chat "
    "reads it through my_work and my_task, and sets it through set_my_overlay."
)
_SUBJECT_ME_REASON = (
    "The Reports tab of My tasks (WS-64 OP-11). The chat reads a report on the "
    "member through a saved report with a subject."
)
_SCOPE_AT_CREATE_REASON = (
    "Where a NEW row lands. The PATCH route drops it, because a row keeps its scope."
)
_TRIAGE_READ_REASON = "Intake rows. The chat reads them through intake_queue."
_SETTINGS_AFTER_CREATE_REASON = (
    "The app sets it after the create, in Space Settings or Lifecycle. "
    "update_project sets it."
)
#: WS-46 P7. The gap table named the prefix, and no screen writes it: Space
#: Settings sends a name, an icon and a slot, and no route checks a prefix.
_TASK_PREFIX_REASON = (
    "No screen sets it. Space Settings writes a name, an icon and a colour "
    "(page.tsx saveSpaceSettings), and no route checks a prefix."
)

#: A field the chat does not set, and why. A reason names the tool or the
#: rule that answers the need, so a reviewer can check the claim.
#: RX-1: a field that the card of a chat that read outside mail sets from the rows
#: it read. The model never names it.
_HELD_CARD_REASON = "The card of a held chat sets it from the rows it read."

#: WS-MCP SW-23. The Check of a task and the report of its run. An outside
#: agent sets and reports them over MCP. The chat gets them after EA-12e.
_CHECK_TEXT_REASON = (
    "The Check of a task (SW-23). An outside agent sets it over MCP with the check "
    "input of create_task and update_task. The chat sets none yet."
)
_CHECK_REPORT_REASON = (
    "The report of a run of a Check (SW-23). An outside agent sends it over MCP "
    "with report_check. The chat has no report tool."
)
#: WS-MCP SW-18a and SW-18b. The approve of agent work and the request for
#: changes, a person's act in the app. The chat gets both in SW-18c.
_AGENT_REVIEW_REASON = (
    "The review of agent work (SW-18a, SW-18b): an approve or a request for "
    "changes, a person's act that ships dark. The chat tool comes in SW-18c "
    "(task 4581)."
)
_STATUS_PLACE_REASON = (
    "create_status and update_status send it when the model passes slot or after, in "
    "every organization, and the route accepts it at all times. "
    "test_projects_status_chat.py proves the send."
)
#: WS-39 T-1 (task 2532). The team scope of the app, dark behind TEAMS_ORGS.
_TEAM_SCOPE_REASON = (
    "The team scope of the app (WS-39 T-1, dark behind TEAMS_ORGS). The chat "
    "and the MCP get it through the app door in T-6, Metorite task 2537."
)


#: WS-MCP SW-7b (``agent_coordination.md`` §3.7 item 2). The name that an
#: outside agent gives its own MCP session. The gateway answers 422 when a
#: person sends it, so the chat, which acts as its member, never sends it.
_AGENT_LABEL_REASON = (
    "The display name of an outside agent session (SW-7b). Only a signed agent "
    "sends it, and the gateway refuses it from a person, so the chat sends none."
)
_DISPATCHED_BY_REASON = (
    "The run that dispatched an outside agent session (SW-107). Only a signed "
    "agent sends it, and the gateway refuses it from a person, so the chat sends none."
)

_AGENT_FILTER_REASON = (
    "An agent filter of the board (AGA). The chat reads the agents with the run tools."
)
_AGENT_SESSION_REASON = (
    "A fact about an outside agent session. Only a signed agent sends it, so the "
    "chat, which acts as its member, sends none."
)
_AGENT_OVERVIEW_REASON = (
    "A shape of the Agents at work section of the web app (AGA-7). The chat has no "
    "such section."
)

_REVIEW_READ_REASON = (
    "A field of the review-round read (SF-10b, shape=reviews). The chat has no "
    "review-round tool, and software_factory.md gives the MCP tool to SF-14."
)

FIELD_EXEMPT: dict[tuple[str, str], dict[str, str]] = {
    # WS-39 T-1: the team scope (`team_scope.py`). T-6 gives it to the chat.
    ("GET", "/projects/teams"): {"team": _TEAM_SCOPE_REASON},
    ("GET", "/projects/tree"): {"team": _TEAM_SCOPE_REASON},
    ("GET", "/projects/assignable-members"): {"project_id": _MEMBERS_ROUTE_REASON},
    # LBB-2 (engineering_practice.md section 7b.2): the label of an agent session. A
    # person's chat has no session label and holds no PR of a lane.
    ("GET", "/projects/agent-work/landing"): {
        "agent_label": "The label of an outside agent session (LBB-2). The MCP `my_work` sends it. A chat has no session label.",
    },
    # LBB-2: the landing mark of a pull request. A lane sends it over the MCP
    # `add_task_reference` after a hand-over to a merger. The chat hands
    # nothing to a merger.
    ("POST", "/projects/tasks/{task_id}/refs"): {
        "landing": "The landing mark of a PR that a lane handed to a merger (LBB-2). Only the MCP `add_task_reference` sends it.",
    },
    # SP-12: `get_plan` and the MCP tool plan from today. A first working day
    # is a web planner override, and the chat has no use for it.
    ("GET", "/projects/plan/analysis"): {
        "start": "A web planner override of the first working day. The chat and the MCP plan from today (SP-12).",
    },
    # SW-68a: `my_work` sends the ids of the rows it just listed. The member sets no id.
    ("GET", "/projects/plan/order"): {
        "task_ids": "The ids of the rows that `my_work` just read, in their order. The tool has no argument for it (SW-68a).",
    },
    # SW-25: the note of an `affects` or `relates_to` link. The MCP
    # `add_task_link` sends it. The chat `link_tasks` makes no affects link.
    ("POST", "/projects/tasks/{task_id}/links"): {
        "note": "Only the MCP `add_task_link` sends it, for an affects or relates_to link. The chat `link_tasks` makes no affects link (SW-25).",
    },
    # SW-25: the MCP `get_task_context` of the agent session that holds the
    # task marks its affects notes read. A person who opens the panel marks nothing.
    ("GET", "/projects/tasks/{task_id}/relations"): {
        "mark_read": "Only the MCP `get_task_context` of the agent session that holds the task sets it. The chat never sets it (SW-25).",
    },
    ("GET", "/projects/tasks/stats"): {
        "assigned": _STATS_ROUTE_REASON,
        "assignee": _STATS_ROUTE_REASON,
        "created_after": _STATS_ROUTE_REASON,
        "due_before": _STATS_ROUTE_REASON,
        "group_by": _STATS_ROUTE_REASON,
        "has_parent": _STATS_ROUTE_REASON,
        "include_archived": _STATS_ROUTE_REASON,
        "include_subtree": _STATS_ROUTE_REASON,
        "is_epic": _STATS_ROUTE_REASON,
        "parent_task_id": _STATS_ROUTE_REASON,
        "project_id": _STATS_ROUTE_REASON,
        "q": _STATS_ROUTE_REASON,
        "status_category": _STATS_ROUTE_REASON,
        "status_id": _STATS_ROUTE_REASON,
        "tags": _STATS_ROUTE_REASON,
        "title_prefix": _STATS_ROUTE_REASON,
        "unheld": _STATS_ROUTE_REASON,
        "updated_after": _STATS_ROUTE_REASON,
        "updated_before": _STATS_ROUTE_REASON,
        "team": _TEAM_SCOPE_REASON,
    },
    # WS-42 PST-4: the place of a lane. The tools send them when the model
    # passes a place, and this fence's witnesses pass none.
    ("POST", "/projects/nodes/{project_id}/statuses"): {
        "slot": _STATUS_PLACE_REASON,
        "after": _STATUS_PLACE_REASON,
    },
    ("PATCH", "/projects/statuses/{status_id}"): {
        "slot": _STATUS_PLACE_REASON,
        "after": _STATUS_PLACE_REASON,
    },
    ("POST", "/projects/decisions/{decision_id}/answer"): {
        "reason": "The chat answer carries no reason. The card shows the option only."
    },
    ("PUT", "/projects/nodes/{project_id}/github-repo"): {
        "repo_id": "The picker of the screen sends the id. The chat sends full_name.",
    },
    ("GET", "/projects/tasks"): {
        "from_issues": (
            "The Issues filter of the project list and board (SF-7a, task 4380). "
            "It is page state of that view. The chat reads the same tasks with "
            "list_tasks, with no filter for the repository."
        ),
        "assigned": _AUDIT_FILTER_REASON,
        "created_after": _AUDIT_FILTER_REASON,
        "has_parent": _AUDIT_FILTER_REASON,
        "is_epic": _AUDIT_FILTER_REASON,
        "title_prefix": _AUDIT_FILTER_REASON,
        "updated_after": _AUDIT_FILTER_REASON,
        "updated_before": _AUDIT_FILTER_REASON,
        "compact": "A row shape of the agent door (MCP-G19a), not a filter. The chat prints its own rows.",
        "type_id": _AGENT_DOOR_TYPE_REASON,
        "type_name": _AGENT_DOOR_TYPE_REASON,
        "task_number": (
            "A task number of the agent door (MCP-G19c). The chat finds a task by "
            "its number through search."
        ),
        "agent_focus": _AGENT_FILTER_REASON,
        "agent_worked": _AGENT_FILTER_REASON,
        "with_status_counts": (
            "The count of each status beside the rows, for the board header. The chat "
            "counts the rows it reads."
        ),
        "parent_task_id": "Subtasks are read through task_detail, which lists them.",
        "status_id": (
            "One lane by id. list_tasks filters by status_category, and render_board "
            "groups the tasks by lane."
        ),
        "assignee": "The older single form. list_tasks sends assignees.",
        "sort": "The order of the app's list. The chat orders its own answer.",
        "direction": "The order of the app's list. The chat orders its own answer.",
        "archived_only": "The archive view. include_archived reads archived rows with the rest.",
        "importance_gte": _READ_FILTER_REASON,
        "tags_all": "Every tag rather than any tag. task_dataset takes tags_all.",
        "view_id": "The hand-arranged order of a saved view, which only the board reads.",
        "top_level": "The board's subtask toggle. Each row the chat reads names its parent.",
        "unheld": (
            "WS-55 EA-14a: an outside agent skips a task that another agent holds. "
            "The chat does not claim tasks, and no screen sends it."
        ),
        "include_descendants": (
            "MCP-G5: an outside agent reads a whole subtree in one call. The chat "
            "reads subtasks through task_detail, and no screen sends it."
        ),
        "scope": _MINE_SCOPE_REASON,
        "with_overlay": _MINE_OVERLAY_REASON,
        "team": _TEAM_SCOPE_REASON,
    },
    # WS-64 OP-6c: the export takes the same subset as list_tasks.
    ("GET", "/projects/export/tasks.csv"): {
        "assigned": _AUDIT_FILTER_REASON,
        "created_after": _AUDIT_FILTER_REASON,
        "has_parent": _AUDIT_FILTER_REASON,
        "is_epic": _AUDIT_FILTER_REASON,
        "title_prefix": _AUDIT_FILTER_REASON,
        "updated_after": _AUDIT_FILTER_REASON,
        "updated_before": _AUDIT_FILTER_REASON,
        "agent_focus": _AGENT_FILTER_REASON,
        "agent_worked": _AGENT_FILTER_REASON,
        "parent_task_id": "Subtasks are read through task_detail, which lists them.",
        "status_id": (
            "One lane by id. export_tasks filters by status_category, as list_tasks does."
        ),
        "scope": (
            "WS-64 OP-11: the My tasks roll-up. The export takes it so a file of "
            "My tasks holds only the member's own rows. The chat's my_work reads "
            "the same set through the mine rule, so no tool argument sets it."
        ),
        "assignee": "The older single form. export_tasks sends assignees.",
        "sort": "The order of the app's list. The file holds the rows in the route's own order.",
        "direction": "The order of the app's list. The file holds the rows in the route's own order.",
        "archived_only": "The archive view. include_archived exports archived rows with the rest.",
        "importance_gte": _READ_FILTER_REASON,
        "tags_all": "Every tag rather than any tag. task_dataset takes tags_all.",
        "include_triage": "The Triage lane is intake, and the chat reads it through intake_queue.",
        "top_level": "The board's subtask toggle. A subtask row in the file names its number.",
    },
    ("POST", "/projects/tasks/{task_id}/claim"): {
        "If-Match": (
            "The edit guard of an outside agent (D-PM-20, WS-55 EA-6b). The chat "
            "has no claim tool."
        ),
        "agent_label": _AGENT_LABEL_REASON,
        "external_link": _AGENT_SESSION_REASON,
        "host": _AGENT_SESSION_REASON,
        "host_kind": _AGENT_SESSION_REASON,
        "model": _AGENT_SESSION_REASON,
        "role": _AGENT_SESSION_REASON,  # SW-59a
        "dispatched_by": _DISPATCHED_BY_REASON,
        "skip_reason": (  # EOS-7
            "Why an agent session skips a higher ready slice of the plan. The "
            "chat has no claim tool, and no screen sends it."
        ),
    },
    # SW-7b. The start route keeps its other fields in FIELD_PLANNED (G23).
    ("POST", "/projects/tasks/{task_id}/agent-runs"): {
        "agent_label": _AGENT_LABEL_REASON,
        "host": _AGENT_SESSION_REASON,
        "host_kind": _AGENT_SESSION_REASON,
        "model": _AGENT_SESSION_REASON,
        "role": _AGENT_SESSION_REASON,  # SW-59a
        "dispatched_by": _DISPATCHED_BY_REASON,
    },
    # SW-115: the topology of the team that the run leads. Only a signed agent sends it.
    ("PUT", "/projects/agent-runs/{run_id}/plan"): {
        "topology": _AGENT_SESSION_REASON,
    },
    # The read of the agents overview (AGA-7). The chat reads the plain list
    # with `agents_list` (AGA-11), which sends no field. These fields shape the
    # web section only.
    ("GET", "/projects/agents/overview"): {
        "project_id": _AGENT_OVERVIEW_REASON,
        "shape": _AGENT_OVERVIEW_REASON,
        "show_quiet": _AGENT_OVERVIEW_REASON,
        "detail": _AGENT_OVERVIEW_REASON,
        "session": _AGENT_OVERVIEW_REASON,
        "pr": _REVIEW_READ_REASON,
        "run": _REVIEW_READ_REASON,
        "days": _REVIEW_READ_REASON,
    },
    # WS-MCP SW-18a and SW-18b: the approve of agent work and the request for
    # changes. No chat tool sends a field yet.
    ("POST", "/projects/tasks/{task_id}/agent-review"): {
        "decision": _AGENT_REVIEW_REASON,
        "comment": _AGENT_REVIEW_REASON,
        "If-Match": _AGENT_REVIEW_REASON,
    },
    # WS-MCP SW-23: the report of a Check. An outside agent sends each field
    # over MCP (`report_check`). The chat has no report tool.
    ("POST", "/projects/tasks/{task_id}/check-result"): {
        "result": _CHECK_REPORT_REASON,
        "evidence": _CHECK_REPORT_REASON,
        "If-Match": _CHECK_REPORT_REASON,
    },
    ("PATCH", "/projects/tasks/{task_id}"): {
        "If-Match": (
            "The browser's edit guard (D-PM-20). A chat edit reads the row first. "
            "The image PATCH of create_task with files sends it, and the witness fence "
            "cannot run it, because the stub upload is a PDF. update_task sends it only "
            "behind CHAT_CARD_PRECONDITION_ORGS (HRD-10a, default off), and "
            "test_card_precondition.py is its witness."
        ),
        "completed_at": (
            "The finish time of a task. The route sets it when the status moves to a done "
            "lane, and the chat moves the status with update_task."
        ),
        "project_id": "The route refuses it: a move goes through move_task.",
        "parent_task_id": "The route refuses it: a re-parent goes through move_task.",
        "source": "Where a task came from is a fact of its create. An edit keeps it.",
        "check_text": _CHECK_TEXT_REASON,
    },
    ("POST", "/projects/tasks/{task_id}/move"): {
        "assignees": (
            "Promote-and-assign is the Clarify card's one transaction. The chat "
            "assigns through assign."
        ),
        "If-Match": (
            "The edit guard of an outside agent (D-PM-20, WS-55 MCP-G2). A chat "
            "write reads the row first."
        ),
    },
    # WS-55 MCP-G2: the two fields an outside agent sends and the chat does not.
    ("POST", "/projects/tasks"): {
        "assignees": (
            "An outside agent assigns in the create's own transaction. The chat "
            "assigns through assign, after the create."
        ),
        "check_text": _CHECK_TEXT_REASON,
        # SP-8a.
        "epic_contract": (
            "An outside agent sets the contract of a new epic in the create's own "
            "transaction. The chat sets it through set_epic_contract, after the create, "
            "so the member sees each part on its own card."
        ),
    },
    # SP-8a: the edit guard of an outside agent.
    ("PUT", "/projects/tasks/{task_id}/epic-contract"): {
        "If-Match": (
            "The edit guard of an outside agent (D-PM-20, SP-8a). A chat write reads "
            "the contract first, and the member approves the card."
        ),
    },
    ("PUT", "/projects/tasks/{task_id}/assignees"): {
        "If-Match": (
            "The edit guard of an outside agent (D-PM-20, WS-55 MCP-G2). A chat "
            "write reads the row first."
        ),
        # LBB-2c (engineering_practice.md section 7b.10): the claim gate of a
        # self-add reads the label of the session.
        "agent_label": _AGENT_LABEL_REASON,
    },
    # one_assistant_context.md §9.4 WT-6a: the browser's Undo of a chat receipt.
    ("POST", "/projects/tasks/{task_id}/unarchive"): {
        "If-Match": (
            "The Undo of an archive receipt in the chat (WT-6a). The browser sends "
            "the version that the archive gave. The unarchive tool reads the row first."
        ),
    },
    ("POST", "/projects/nodes/{project_id}/unarchive"): {
        "If-Match": (
            "The Undo of an archive receipt in the chat (WT-6a). The browser sends "
            "the version after the archive. The unarchive tool reads the row first."
        ),
    },
    ("POST", "/projects/tasks/move/preview"): {
        "status_map": _MAPPING_CARD_REASON,
        "field_map": _MAPPING_CARD_REASON,
        "accept_drops": "A preview writes nothing, so it has nothing to accept.",
        "accepted_drops": "A preview writes nothing, so it has nothing to accept.",
    },
    ("POST", "/projects/tasks/move"): {
        "status_map": _MAPPING_CARD_REASON,
        "field_map": _MAPPING_CARD_REASON,
    },
    ("GET", "/projects/search"): {
        "exclude_relatives_of": "The link picker's filter in the app. task_detail reads links.",
        "include_triage": _TRIAGE_READ_REASON,
        "team": _TEAM_SCOPE_REASON,
    },
    ("PATCH", "/projects/comments/{activity_id}"): {
        "parent_id": "Only POST reads it. An edit cannot re-parent a comment (activities.py).",
    },
    ("POST", "/projects/nodes/{project_id}/status-set/preview"): {
        "mapping": _MAPPING_CARD_REASON,
    },
    ("POST", "/projects/nodes/{project_id}/status-set"): {"mapping": _MAPPING_CARD_REASON},
    # Task 3636: a card reads which known people cannot open a task. The card
    # passes the addresses of its own assignees. No tool argument names them.
    ("GET", "/projects/people/reach"): {
        "emails": "A card passes the assignees that it names (task 3636)."},
    # RX-1: a held card reads these. No tool argument names them.
    ("GET", "/projects/nodes/{project_id}/audience"): {
        "people": _HELD_CARD_REASON,
        "beyond": _HELD_CARD_REASON,
    },
    ("GET", "/projects/tasks/{task_id}/watchers"): {"audience": _HELD_CARD_REASON},
    ("PATCH", "/projects/types/{type_id}"): {"scope": _SCOPE_AT_CREATE_REASON},
    ("POST", "/projects/nodes/{project_id}/fields"): {
        "field_key": "The route makes the key from the name.",
        "position": _ORDER_REASON,
        "required": (
            "The create route stores no required flag. create_field sets it with a "
            "PATCH under the same card."
        ),
    },
    ("PATCH", "/projects/fields/{field_id}"): {
        "field_key": "The route refuses it: a key is the identity of every stored value.",
        "position": _ORDER_REASON,
        "scope": _SCOPE_AT_CREATE_REASON,
    },
    ("PATCH", "/projects/tags/{tag_id}"): {"scope": _SCOPE_AT_CREATE_REASON},
    ("POST", "/projects/nodes"): {
        # WS-46 P9 decided G10 for a node: no. Only mail and the CRM give the
        # chat an origin, and a space or a project is not made from either.
        "source": "A node the chat makes starts as manual. P9 gives the chat an origin for tasks only.",
        "status": "A new node starts active. update_project sets another status.",
        # WS-46 P7: the app's create sends a name, a parent and a kind only
        # (page.tsx `submitProject`). The settings are set after the create.
        "icon": _SETTINGS_AFTER_CREATE_REASON,
        "icon_slot": _SETTINGS_AFTER_CREATE_REASON,
        "archive_after_months": _SETTINGS_AFTER_CREATE_REASON,
        "close_after_months": _SETTINGS_AFTER_CREATE_REASON,
        "timezone": _SETTINGS_AFTER_CREATE_REASON,
        "task_prefix": _TASK_PREFIX_REASON,
        "position": "A new node takes no position, as the app's create sends none. move_project sets its place.",
        # WS-39 SP-3a: the app's create sends no style, and a new node is Flow.
        "work_style": (
            "A new node starts as Flow. The app sets the style after the create, in "
            "How this team works."
        ),
    },
    ("PATCH", "/projects/nodes/{project_id}"): {
        "If-Match": (
            "The edit guard of an outside agent (D-PM-20, WS-55 MCP-G1). A chat "
            "write reads the row first."
        ),
        "parent_project_id": "The route refuses it: a re-parent goes through move_project.",
        "kind": "The route refuses it: a node's kind is set at its create.",
        "source": "Where a node came from is a fact of its create. An edit keeps it.",
        "task_prefix": _TASK_PREFIX_REASON,
        "position": (
            "The order of the tree. move_project sets it through the move route, "
            "as the app's tree drag does."
        ),
    },
    ("POST", "/projects/nodes/{project_id}/views"): {"position": _ORDER_REASON},
    ("PATCH", "/projects/views/{view_id}"): {
        "view_type": "A view keeps its type. The app has no control that changes it.",
        "position": _ORDER_REASON,
    },
    ("GET", "/projects/my/inbox"): {
        "disposition": "A chip of the lens. my_work prints the disposition of each row.",
        "context": "A chip of the lens. my_work prints the context of each row.",
        "include_deferred": (
            "A deferred task leaves the lens until its date, as in the app. list_tasks reads it."
        ),
        "include_archived": "Archived work is read through list_tasks include_archived.",
    },
    ("PATCH", "/projects/tasks/{task_id}/personal"): {
        "time_estimate_mins": (
            "Retired by D77. The route refuses it by name. update_task sets the estimate."
        ),
        "defer_until": "defer writes it, through POST /projects/tasks/{task_id}/defer.",
        "important": "Retired by D78. The route refuses it by name. update_task sets it.",
        "leveraged": "Retired by D78. The route refuses it by name. update_task sets it.",
        "kept_mine": "The member's dismissal of the app's delegate hint. The chat shows no hint.",
        "sort_key": _ORDER_REASON,
        "last_nudged_at": "The nudge route writes it, and nudge_task calls that route.",
    },
    ("GET", "/projects/my/calendar"): {
        "include_done": "Done work is read through my_work include_done.",
    },
    ("GET", "/projects/my/today"): {
        "with_tasks": (
            "The Today set of My Day (my_day_command_centre.md §9.2, CC-2). The "
            "chat reads the day with its plan tools in CC-10."
        ),
    },
    ("GET", "/projects/calendar"): {
        "status_id": _READ_FILTER_REASON,
        "status_category": _READ_FILTER_REASON,
        "assignee": _READ_FILTER_REASON,
        "assignees": _READ_FILTER_REASON,
        "unassigned": _READ_FILTER_REASON,
        "overdue": _READ_FILTER_REASON,
        "importance_gte": _READ_FILTER_REASON,
        "q": _READ_FILTER_REASON,
        "tags": _READ_FILTER_REASON,
        "tags_all": _READ_FILTER_REASON,
        "include_archived": _READ_FILTER_REASON,
        "archived_only": _READ_FILTER_REASON,
        "include_links": "The dependency lines on the app's calendar. task_detail reads links.",
        "include_undated": "A task with no date is not on a calendar. list_tasks reads it.",
        "include_triage": _TRIAGE_READ_REASON,
        "watching": _READ_FILTER_REASON,
        "top_level": _READ_FILTER_REASON,
        "scope": _MINE_SCOPE_REASON,
        "with_overlay": _MINE_OVERLAY_REASON,
    },
    ("GET", "/projects/analytics/outlook"): {
        "weeks": "The app sends no horizon either. The tool reads the route's default.",
        "subject": (
            "The route refuses subject=me, as a report refuses a subject on its "
            "outlook section (NO_SUBJECT_SECTIONS)."
        ),
    },
    ("GET", "/projects/analytics/stuck"): {"subject": _SUBJECT_ME_REASON},
    ("GET", "/projects/analytics/load"): {"subject": _SUBJECT_ME_REASON},
    ("GET", "/projects/analytics/throughput"): {"subject": _SUBJECT_ME_REASON},
    ("GET", "/projects/analytics/finished"): {"subject": _SUBJECT_ME_REASON},
}

#: The open gaps of ``projects_agent_parity.md`` §3.3 that a field waits on,
#: and the slice of §12 that closes each. The fence reads the spec: a gap id
#: must be a row of the gap table, and its slice must not be marked built.
FIELD_GAPS: dict[str, str] = {
    # G5 to G9 closed in WS-46 P6 (2026-10-06), and G12 to G18 in P7
    # (2026-10-06), and G10 and G11 in P9 (2026-10-25). Their rows are in
    # SENDS or FIELD_EXEMPT.
    # WS-55 EA-12a (EA12-9): the agent-run routes, for the chat in EA-12e.
    "G23": "EA-12e",
    # G24 (the reminder routes of WS-66 RM-1) closed in RM-3 (2026-10-25).
    # Its rows are in SENDS.
    # G25 (the person ask of WS-AP AP-8a) closed in AP-10a (2026-11-29).
    # Its rows are in SENDS.
    # WS-39 SP-1: the cycle routes. SP-5a sent the fields of the plan, the
    # start and the close. The edit fields and the capacity wait.
    "G26": "SP-5",
    # WS-39 WM-5: the Goal of an epic and the Goal type. `get_task` reads the
    # roll-up of a Goal now. A later slice gives the chat and the MCP a tool
    # argument for each field.
    "G27": "WM-5 follow-up",
}

#: A field that a later slice gives the chat: field -> its gap id. The slice
#: that closes a gap moves its rows to ``SENDS``, so this table only shrinks.
FIELD_PLANNED: dict[tuple[str, str], dict[str, str]] = {
    # G27 (WS-39 WM-5, Metorite task 984): the Goal fields. Dark behind
    # PROJECTS_GOALS_ORGS. A signed agent cannot send them yet either
    # (`tasks.AGENT_CREATE_FIELDS` and `AGENT_PATCH_FIELDS` leave them out).
    ("POST", "/projects/tasks"): {"goal_task_id": "G27"},
    ("PATCH", "/projects/tasks/{task_id}"): {"goal_task_id": "G27"},
    ("POST", "/projects/nodes/{project_id}/types"): {"is_goal": "G27"},
    ("PATCH", "/projects/types/{type_id}"): {"is_goal": "G27"},
    # G26 (WS-39 SP-1): the cycle routes. SP-5a (Metorite task 964) sends the
    # fields of the plan, the add, the start and the close. The edit and the
    # two optional fields of a plan stay planned.
    ("POST", "/projects/nodes/{project_id}/cycles"): {
        "cooldown_days": "G26", "credit_budget": "G26",
    },
    ("PATCH", "/projects/cycles/{cycle_id}"): {
        "name": "G26", "goal": "G26", "starts_on": "G26", "ends_on": "G26",
        "cooldown_days": "G26", "credit_budget": "G26", "If-Match": "G26",
    },
    ("POST", "/projects/cycles/{cycle_id}/start"): {"capacity": "G26"},
    # G26 (WS-39 SP-3a): the style picker and the backlog read of the Backlog
    # canvas. SP-5 sends each field.
    ("PATCH", "/projects/nodes/{project_id}"): {"work_style": "G26"},
    ("GET", "/projects/tasks"): {"cycle": "G26"},
    # G23 (WS-55 EA-12a, EA12-9): the agent-run routes. The chat gets them in
    # EA-12e. Today an outside agent reaches them over MCP.
    # `status` and `limit` are sent by `waiting_agent_requests` (OP-6e, SENDS).
    ("GET", "/projects/agent-runs"): {
        "needs_agent": "G23", "task_id": "G23",
        "client_via": "G23", "cursor": "G23",
        # CIV-14k: the Approvals page asks for the task facts. The chat reads
        # each task itself.
        "with_task": "G23",
        # SW-122: the runs that wait on a named person, by the rule of For
        # me. The MCP edge tool `list_agent_runs` sends it.
        "waiting_on": "G23",
    },
    # SW-125: `order` (oldest or newest) is a read field like `after`. The
    # MCP edge tool `get_agent_run` sends it. The chat has no run tool yet.
    ("GET", "/projects/agent-runs/{run_id}"): {
        "after": "G23", "wait_s": "G23", "order": "G23",
    },
    ("POST", "/projects/tasks/{task_id}/agent-runs"): {
        "external_link": "G23", "idempotency_key": "G23",
        "connection_id": "G23", "body": "G23",
    },
    ("POST", "/projects/agent-runs/{run_id}/activities"): {
        "type": "G23", "idempotency_key": "G23", "body": "G23", "options": "G23",
        "allow_multiple": "G23", "selected": "G23", "action": "G23",
        "parameters": "G23", "signal": "G23", "waiting": "G23",
        # CIV-14b: the images of an outside agent's question, with the run tools.
        "attachment_ids": "G23",
        # AP-16 (task 4346): the member that an outside agent's question names.
        # The chat gets it with the run tools.
        "for": "G23",
        # SW-121g (task 5459): the question kind that no stand-in may answer.
        # The chat gets it with the run tools.
        "giver_only": "G23",
    },
    ("POST", "/projects/agent-runs/{run_id}/finish"): {
        "summary": "G23", "idempotency_key": "G23", "handoff": "G23",
    },
    ("POST", "/projects/agent-runs/{run_id}/release"): {"handoff": "G23"},
    # WS-55 EA-6g (EA3-40): the archive request. Its approval is class X (D-OP-13).
    ("POST", "/projects/tasks/{task_id}/archive-request"): {"idempotency_key": "G23"},
    # WS-55 SW-11a: the resume of a stalled run, with the other run tools.
    ("POST", "/projects/agent-runs/{run_id}/resume"): {"idempotency_key": "G23"},
    # WS-55 MCP-G15: the outside decision, with the other run tools.
    ("POST", "/projects/agent-runs/{run_id}/outside-decision"): {
        "decision": "G23", "where": "G23", "selected": "G23", "idempotency_key": "G23",
    },
    # WS-MCP SW-32: the run plan, with the other run tools.
    ("PUT", "/projects/agent-runs/{run_id}/plan"): {"steps": "G23"},
}


# ── WS-46 P5 (D91, fence F3) — every UI client METHOD, not only every field ──
#
# Spec: ``project-docs/specs/projects_agent_parity.md`` §6.4. A UI action can
# be new while its route is old, so F1 and F2 cannot see it. The client method
# is where a UI action first exists in code. ``tests/unit/test_projects_ui_actions.py``
# reads each method of the Projects client files as TEXT, reads the verb and
# the path that the method calls, and holds the method to one of these three
# tables. A method that is in none of them fails by its name and its file.
#
# The key is ``object.method``, for example ``projectsApi.createTask``. A free
# function that builds a gateway path takes the stem of its file as the
# object, for example ``export.exportPath``.

#: A UI client method -> the tool that does the same act. The fence asserts
#: that the tool may reach the route that the method calls (``reaches``), and
#: that the route is not class X. So a false claim fails.
UI_ACTIONS: dict[str, str] = {
    # ── projectsApi: the tree and the roll-ups ───────────────────────────
    "projectsApi.tree": "projects_tree",
    # SF-7a (task 4380): the GitHub repository dialog. One tool reads the link,
    # sets it and clears it.
    "projectsApi.githubRepo": "set_project_github_repo",
    "projectsApi.linkGithubRepo": "set_project_github_repo",
    "projectsApi.unlinkGithubRepo": "set_project_github_repo",
    "projectsApi.summary": "project_summary",
    "projectsApi.node": "project_summary",
    "projectsApi.portfolio": "project_summary",
    "projectsApi.createProject": "create_project",
    "projectsApi.patchProject": "update_project",
    "projectsApi.moveNode": "move_project",
    "projectsApi.archiveProject": "archive_project",
    "projectsApi.unarchiveProject": "unarchive_project",
    "projectsApi.deleteProject": "delete_project",
    "projectsApi.convertFolder": "convert_folder_to_project",
    "projectsApi.grants": "project_access",
    # WS-MDC CC-2: the Today set (`GET /projects/my/today?with_tasks=true`) for
    # the Today chip of My work. ⚠️ my_work has NO Today view: it reads this
    # route for the member's day and zone only, and sends no `with_tasks`
    # (FIELD_EXEMPT). The row names my_work because the fence takes no other
    # shape: UI_PLANNED needs a class X route and a gap of
    # `projects_agent_parity.md` §3.3, and UI_EXEMPT needs a class X route.
    # The chat gets the set with its plan tools in CC-10 (task 1978).
    "projectsApi.myTodaySet": "my_work",
    # ── projectsApi: the cycles of the Backlog canvas (WS-39 SP-3a) ──────
    # SP-5a (Metorite task 964) built each tool, so no row is debt.
    "projectsApi.cycles": "list_cycles",
    "projectsApi.cycle": "cycle_detail",
    "projectsApi.createCycle": "create_cycle",
    "projectsApi.addCycleTask": "plan_cycle",
    "projectsApi.removeCycleTask": "plan_cycle",
    # ── projectsApi: analytics and reports ───────────────────────────────
    "projectsApi.stuck": "analytics_stuck",
    "projectsApi.load": "analytics_load",
    "projectsApi.throughput": "analytics_throughput",
    "projectsApi.finished": "analytics_finished",
    "projectsApi.outlook": "analytics_outlook",
    "projectsApi.capacity": "team_capacity",
    "projectsApi.conflicts": "find_conflicts",
    "projectsApi.reports": "report_list",
    "projectsApi.reportTemplates": "render_report",
    "projectsApi.reportSubjects": "render_report",
    "projectsApi.createReport": "report_save",
    "projectsApi.patchReport": "report_save",
    "projectsApi.renderReport": "report_render",
    "projectsApi.previewReport": "render_report",
    "projectsApi.deleteReport": "report_delete",
    # ── projectsApi: statuses and status sets ────────────────────────────
    "projectsApi.statuses": "vocabulary",
    "projectsApi.statusSet": "vocabulary",
    "projectsApi.previewStatusSet": "set_status_set",
    "projectsApi.setStatusSet": "set_status_set",
    "projectsApi.createStatus": "create_status",
    "projectsApi.patchStatus": "update_status",
    "projectsApi.deleteStatus": "delete_status",
    # ── projectsApi: tasks ───────────────────────────────────────────────
    "projectsApi.tasks": "list_tasks",
    "projectsApi.calendar": "calendar",
    "projectsApi.search": "find_tasks",
    "projectsApi.task": "task_detail",
    "projectsApi.timeline": "task_detail",
    "projectsApi.relations": "task_detail",
    "projectsApi.taskSubtree": "delete_task",
    "projectsApi.createTask": "create_task",
    "projectsApi.patchTask": "update_task",
    "projectsApi.archiveTask": "archive_task",
    "projectsApi.unarchiveTask": "unarchive_task",
    "projectsApi.deleteTask": "delete_task",
    "projectsApi.previewMove": "move_task",
    "projectsApi.moveTasks": "move_task",
    "projectsApi.mergeTasks": "merge_tasks",
    "projectsApi.bulkEdit": "bulk_update",
    "projectsApi.setAssignees": "assign",
    "projectsApi.comment": "comment",
    "projectsApi.createLink": "link_tasks",
    "projectsApi.deleteLink": "unlink_tasks",
    "projectsApi.recurrence": "recurrence",
    "projectsApi.setRecurrence": "set_recurrence",
    "projectsApi.clearRecurrence": "set_recurrence",
    # ── projectsApi: people and fit ──────────────────────────────────────
    "projectsApi.suggestAssignees": "people_for",
    "projectsApi.personNames": "people_for",
    "projectsApi.taskCandidates": "fit_for_task",
    # ── projectsApi: tags, types and fields ──────────────────────────────
    "projectsApi.tags": "vocabulary",
    "projectsApi.createTag": "create_tag",
    "projectsApi.patchTag": "update_tag",
    "projectsApi.tagImpact": "delete_tag",
    "projectsApi.mergeTag": "merge_tags",
    "projectsApi.deleteTag": "delete_tag",
    "projectsApi.types": "vocabulary",
    "projectsApi.createType": "create_type",
    "projectsApi.patchType": "update_type",
    "projectsApi.deleteType": "delete_type",
    "projectsApi.fields": "vocabulary",
    "projectsApi.createField": "create_field",
    "projectsApi.patchField": "update_field",
    "projectsApi.deleteField": "delete_field",
    # ── projectsApi: saved views ─────────────────────────────────────────
    "projectsApi.views": "project_views",
    "projectsApi.createView": "save_view",
    "projectsApi.patchView": "save_view",
    "projectsApi.deleteView": "delete_view",
    # ── attachmentsApi ───────────────────────────────────────────────────
    "attachmentsApi.list": "task_detail",
    "attachmentsApi.detach": "delete_attachment",
    # WS-64 OP-6c (G21): the chat attaches a file the member gave it in this thread.
    "attachmentsApi.upload": "attach_to_task",
    # ── refsApi (WS-57 TR-2): a task's URL references ────────────────────
    "refsApi.list": "task_detail",
    "refsApi.add": "add_task_ref",
    "refsApi.remove": "remove_task_ref",
    # ── agentRunsApi (WS-55 EA-12c): agent runs on a task ────────────────
    # The tools are PLANNED for EA-12e, the in-product chat (EA12-9).
    "agentRunsApi.list": "agent_runs",
    "agentRunsApi.get": "agent_runs",
    "agentRunsApi.post": "post_agent_activity",
    # EA-12d: "Ask an agent", a member starts a run for their own agent.
    "agentRunsApi.start": "start_agent_run",
    "agentRunsApi.enabled": "waiting_agent_requests",
    # CIV-14k: the Approvals list reads the same rows as the chat tool.
    "agentRunsApi.waiting": "waiting_agent_requests",
    # EA-13e: the strip's five counts. The chat reads the same route through a
    # tool after EA-12e (`PLANNED`).
    "agentRunsApi.summary": "agent_summary",
    # WS-55 EA-14a: a person releases a run from the card (`release_agent_run`, PLANNED for EA-12e).
    "agentRunsApi.release": "release_agent_run",
    # WS-55 SW-11a: a person resumes a stalled run from Needs attention
    # (`resume_agent_run`, PLANNED for EA-12e), and the list itself.
    "agentRunsApi.resume": "resume_agent_run",
    # SW-43a and SW-43b: a member takes back or changes an answer on the run
    # card. SW-43c gives the chat both acts in one tool.
    "agentRunsApi.withdrawAnswer": "change_agent_answer",
    "agentRunsApi.replaceAnswer": "change_agent_answer",
    "attentionApi.list": "needs_attention",
    # The Needs attention lens of My tasks: the same route with `mine=true`.
    "attentionApi.mine": "needs_attention",
    # The decisions of one task and the answer of one decision (D173).
    "decisionsApi.forTask": "my_decisions",
    "decisionsApi.answer": "answer_decision",
    # WS-AP AP-9a: the task card asks and withdraws. The route is class C with
    # the planned tools, so the fence wants UI_ACTIONS (UI_PLANNED takes class
    # X routes only). AP-10a built both tools and closed gap G25.
    "decisionsApi.askPerson": "ask_person",
    "decisionsApi.withdrawAsk": "withdraw_ask",
    # EA-6g: the run's member approves or declines an archive request. It is in
    # UI_EXEMPT: the chat never answers one (D-OP-13).
    # ── notificationsApi ─────────────────────────────────────────────────
    "notificationsApi.list": "notifications",
    "notificationsApi.markRead": "mark_notifications_read",
    "notificationsApi.markAllRead": "mark_notifications_read",
    # ── watchersApi · projectWatchersApi ─────────────────────────────────
    "watchersApi.get": "watchers",
    "watchersApi.watch": "watch",
    "watchersApi.unwatch": "watch",
    "projectWatchersApi.get": "watchers",
    "projectWatchersApi.watch": "watch",
    "projectWatchersApi.unwatch": "watch",
    # ── intakeApi ────────────────────────────────────────────────────────
    "intakeApi.queue": "intake_queue",
    "intakeApi.capture": "capture_intake",
    "intakeApi.accept": "triage_intake",
    "intakeApi.decline": "triage_intake",
    "intakeApi.duplicate": "triage_intake",
    "intakeApi.snooze": "triage_intake",
    "intakeApi.undoDuplicate": "triage_intake",
    # ── questionsApi (WS-55 EA-18b): Questions for me ────────────────────
    "questionsApi.list": "agent_questions",
    # ── agentsOverviewApi · agentMapApi · agentRecentRunsApi (WS-AGA AGA-11) ─
    # The Agents at work section, the Agents map and the Recent runs list.
    # The map is `shape=map` of the overview route, so it shares its tool.
    "agentsOverviewApi.read": "agents_list",
    "agentMapApi.read": "agents_list",
    "agentRecentRunsApi.read": "agent_recent_runs",
    # ── templatesApi (WS-39 TPL-1b): project templates ───────────────────
    "templatesApi.list": "list_templates",
    "templatesApi.save": "save_as_template",
    "templatesApi.apply": "create_project_from_template",
    # WS-SF SF-5b (task 4385): the verdict read of the Triage rail. The chat
    # reads it and shows the one card of the verdict.
    "intakeApi.verdicts": "check_known_bug",
    # ── export (WS-64 OP-6c) ─────────────────────────────────────────────
    # Task 4038: the CSV and the Excel path are two functions, so each path
    # has one decision. The Excel twin is in UI_EXEMPT.
    "export.exportCsvPath": "export_tasks",
}

#: A UI client method the chat does not mirror, and why. The fence allows an
#: exemption only where the route the method calls is class X. Where a tool
#: reaches the route, the method names the tool in ``UI_ACTIONS``.
UI_EXEMPT: dict[str, str] = {
    "agentRunsApi.releaseSession": (
        "The Release all runs button of a session on the Agents map (SW-62 item 4). "
        "The route is class X until SW-62 item 5 builds its chat tool."
    ),
    "agentRunsApi.archiveApproval": (
        "The run's member answers an agent's request on the task card only "
        "(EA3-40, D-OP-13). The chat lists the request and links the card."
    ),
    "agentRunsApi.takeQuestion": _TAKE_QUESTION_REASON,
    # SW-121b: the "Who answers for me" panel. SW-121c maps the chat tools.
    "answerStandInsApi.list": _STAND_IN_REASON,
    "answerStandInsApi.candidates": _STAND_IN_REASON,
    "answerStandInsApi.add": _STAND_IN_REASON,
    "answerStandInsApi.remove": _STAND_IN_REASON,
    "projectsApi.setViewState": (
        "The member's own overlay on a saved view (WS-27ae). " + _UI_STATE_REASON
    ),
    "projectsApi.setPositions": (
        "The hand-dragged order of cards on a saved view. " + _UI_STATE_REASON
    ),
    "projectsApi.mySummary": (
        "The counts that the Overview tab of My tasks draws (WS-64 OP-11). The "
        "route is class X: the chat reads the same tasks with my_work and "
        "list_tasks, and it counts them in its answer."
    ),
    "projectsApi.vocabulary": (
        "The shared vocabulary list of Projects settings. The chat reads a "
        "space's effective tags, fields and types through vocabulary."
    ),
    "projectsApi.vocabularyImpact": (
        "The count shown before an admin deletes or merges a shared entry. "
        "The chat neither deletes nor merges shared entries."
    ),
    # Task 4139: the Excel twin of the CSV export. Its route is class X.
    "export.exportXlsxPath": (
        "The Excel file of the Export menu (task 4139). " + _SPREADSHEET_REASON
    ),
    "importApi.upload": _IMPORT_REASON,
    "importApi.get": _IMPORT_REASON,
    "importApi.saveMapping": _IMPORT_REASON,
    "importApi.list": _IMPORT_REASON,
    "importApi.discard": _IMPORT_REASON,
    "importApi.apply": _IMPORT_REASON,
}

#: A UI client method that a later slice gives the chat: method -> its gap id
#: in the gap table of ``projects_agent_parity.md`` §3.3. The fence reads the
#: spec, and fails when the slice of that gap is marked built. The slice that
#: closes the gap moves its rows to ``UI_ACTIONS``, so this table only shrinks.
UI_PLANNED: dict[str, str] = {}


def witnesses(value: str | tuple[str, ...]) -> tuple[str, ...]:
    """The witnesses of one ``SENDS`` value: one string, or a tuple of them."""
    return (value,) if isinstance(value, str) else tuple(value)


def tool_class(name: str) -> str | None:
    """The class a tool acts at: its own rows, or its composite's."""
    own = {r.cls for r in MANIFEST if r.tool == name}
    if own:
        return sorted(own)[0]
    reached = COMPOSITE.get(name)
    if not reached:
        return None
    classes = {c for t in reached for c in [tool_class(t)] if c}
    return sorted(classes)[-1] if classes else None


def tools_by_class(cls: str) -> set[str]:
    """Every tool name the manifest puts in ``cls``, composites included."""
    direct = {r.tool for r in MANIFEST if r.cls == cls and r.tool}
    return direct | {t for t in COMPOSITE if tool_class(t) == cls}


#: A tool that also writes through another tool's route, but is NOT a composite
#: of it. ``create_task`` with ``files`` patches the description once, to put
#: each image in it (IMG-2). Its values go in the create itself, with no PATCH
#: (``test_projects_task_fields.py`` holds that), so ``update_task`` stays out
#: of COMPOSITE.
ALSO_WRITES_THROUGH: dict[str, frozenset[str]] = {
    "create_task": frozenset({"update_task"}),
}


def reaches(tool: str, route_tool: str) -> bool:
    """May ``tool`` issue a call on a route the manifest gives ``route_tool``?"""
    if tool == route_tool or route_tool in ALSO_WRITES_THROUGH.get(tool, ()):
        return True
    return any(reaches(t, route_tool) for t in COMPOSITE.get(tool, ()))


def is_read(method: str, path: str) -> bool:
    """A GET, or a POST the manifest records as writing nothing."""
    if method.upper() == "GET":
        return True
    row = route_for(method, path)
    return row is not None and (row.method, row.path) in READ_ONLY_POSTS


def _template_regex(template: str) -> re.Pattern[str]:
    parts = re.split(r"(\{[^}]+\})", template)
    out = "".join("[^/]+" if p.startswith("{") else re.escape(p) for p in parts)
    return re.compile(f"^{out}$")


_COMPILED: tuple[tuple[Route, re.Pattern[str]], ...] = tuple(
    (r, _template_regex(r.path)) for r in MANIFEST
)


def route_for(method: str, path: str) -> Route | None:
    """The manifest row a concrete ``method path`` falls under, or ``None``.

    ``path`` is the concrete path with ids filled in and no query string.
    """
    bare = path.split("?", 1)[0]
    verb = method.upper()
    for route, pattern in _COMPILED:
        if route.method == verb and pattern.match(bare):
            return route
    return None


def allowed(method: str, path: str) -> tuple[bool, str]:
    """May a tool issue ``method path``? ``(ok, why_not)``.

    The client asks this before it builds a request. A route the manifest does
    not carry is refused, and so is a class X route: both are decisions
    nobody took, or took the other way.
    """
    route = route_for(method, path)
    if route is None:
        return False, f"{method.upper()} {path} is not in the Projects route manifest."
    if route.cls == "X":
        return False, f"{method.upper()} {path} is not on the chat surface: {route.reason}"
    return True, ""
