"""skill-projects — the Projects tool family over the gateway ``/projects`` API.

Spec: ``project-docs/specs/projects_ai_chat.md``.

``__all__`` is the tool surface. The declarative builder
(``orchestrator/declarative.py``) reads it, and
``tests/unit/test_projects_chat_coverage.py`` holds it against
``manifest.py``: every exported name is a manifest tool, and every manifest
tool that is not exported is in ``manifest.PLANNED`` with its slice.
"""

from skill_projects.agent_starts import (
    agent_places,
    agent_sessions,
    restart_agents,
    restart_silent_agent,
    start_agent,
    stop_agent,
    stopped_agents,
)
from skill_projects.cycles import (
    close_cycle,
    create_cycle,
    cycle_detail,
    list_cycles,
    plan_cycle,
    start_cycle,
)
from skill_projects.forms import (
    create_tags,
    create_tasks,
    create_types,
    edit_project,
    edit_task,
    propose_plan,
)
from skill_projects.guarded import (
    add_report_recipient,
    answer_decision,
    approve_agent_work,
    archive_project,
    archive_task,
    ask_person,
    attach_to_task,
    bulk_update,
    change_agent_answer,
    convert_folder_to_project,
    create_project_from_template,
    delete_area,
    delete_attachment,
    delete_comment,
    delete_field,
    delete_project,
    delete_project_update,
    delete_status,
    delete_tag,
    delete_task,
    delete_type,
    delete_view,
    grant_access,
    merge_tags,
    merge_tasks,
    move_project,
    nudge_task,
    pin_authority,
    promote_reminder,
    remove_report_recipient,
    rename_area,
    report_delete,
    revert_activity,
    revoke_access,
    save_as_template,
    set_report_schedule,
    set_status_set,
    unarchive_project,
    unpin_authority,
    withdraw_ask,
)
from skill_projects.inbox import (
    calendar,
    capture_intake,
    check_known_bug,
    create_area,
    find_deleted_work,
    intake_queue,
    list_project_updates,
    list_templates,
    mark_notifications_read,
    my_areas,
    my_contexts,
    my_decisions,
    my_led_projects,
    notifications,
    post_project_update,
    project_access,
    project_authorities,
    project_history,
    project_views,
    save_view,
    triage_intake,
    triage_verdict,
    watchers,
)
from skill_projects.nav import open_in_app, show_view
from skill_projects.question_answers import answer_agent_question
from skill_projects.reads import (
    agent_questions,
    agent_recent_runs,
    agents_list,
    analytics_finished,
    analytics_load,
    analytics_outlook,
    analytics_stuck,
    analytics_throughput,
    find_conflicts,
    find_similar_tasks,
    find_tasks,
    fit_for_task,
    get_plan,
    list_reminders,
    list_tasks,
    my_task,
    my_work,
    needs_attention,
    people_for,
    project_summary,
    projects_tree,
    rebalance,
    recurrence,
    report_list,
    report_recipients,
    report_render,
    task_dataset,
    task_detail,
    team_capacity,
    vocabulary,
    waiting_agent_requests,
)
from skill_projects.stand_ins import (
    add_answer_stand_in,
    answer_stand_ins,
    remove_answer_stand_in,
)
from skill_projects.views import (
    export_tasks,
    render_board,
    render_report,
    render_tasks,
    render_timeline,
    status_report,
)
from skill_projects.writes import (
    add_subtasks,
    add_task_ref,
    assign,
    comment,
    complete,
    create_field,
    create_personal_task,
    create_project,
    create_status,
    create_tag,
    create_task,
    create_type,
    defer,
    edit_comment,
    file_tasks,
    link_tasks,
    link_tasks_batch,
    move_task,
    remove_task_ref,
    reopen_reminder,
    report_save,
    reschedule_reminder,
    resolve_reminder,
    set_epic_contract,
    set_my_overlay,
    set_project_github_repo,
    set_recurrence,
    set_reminder,
    unarchive_task,
    unlink_tasks,
    update_field,
    update_project,
    update_reminder,
    update_status,
    update_tag,
    update_task,
    update_tasks,
    update_type,
    watch,
)

__all__ = [  # noqa: RUF022 — grouped by class, which is the reader's question
    # Class A — reads (S1)
    "analytics_finished",
    "analytics_load",
    "analytics_outlook",
    "analytics_stuck",
    "analytics_throughput",
    "find_tasks",
    # WS-SF SF-2: the tasks most like a report
    "find_similar_tasks",
    # WS-SF SF-5b: the stored triage verdicts of the intake queue
    "triage_verdict",
    "list_tasks",
    "my_work",
    "people_for",
    "project_summary",
    "projects_tree",
    "report_list",
    "report_recipients",
    "report_render",
    "task_detail",
    "vocabulary",
    "waiting_agent_requests",
    # Class A — WS-55 SW-11a, what needs a person (spec §12.7)
    "needs_attention",
    # Class A — WS-55 EA-18d, the agent questions that wait on the member (spec §12.8)
    "agent_questions",
    # Class A — SW-121c, who answers for the member (agent_coordination.md §5.13.8)
    "answer_stand_ins",
    # Class A — FORGE-W4, the machines and the sessions of the member's own agents
    # (metorite_forge.md §11.5)
    "agent_places",
    "agent_sessions",
    "stopped_agents",
    # Class A — WS-AGA AGA-11, the member view of agents (agents_view.md §6)
    "agents_list",
    "agent_recent_runs",
    # Class A — the two reads S2b needed
    "my_task",
    "recurrence",
    # Class A — the views: reads that draw a card (S4)
    "render_board",
    "render_report",
    "render_tasks",
    "render_timeline",
    "status_report",
    # Class A — WS-64 OP-6c, the filtered list as a file of the chat
    "export_tasks",
    # Class A — the rest of the reads (S5)
    "calendar",
    "intake_queue",
    "my_contexts",
    # Class A — WS-39 S6e, the projects I lead
    "my_led_projects",
    # Class A — WS-46 P7, the member's own areas (G17)
    "my_areas",
    "notifications",
    "project_access",
    "project_authorities",
    "project_views",
    "watchers",
    "my_decisions",
    # Class A — WS-39 LP-1a, the updates of a project with their health
    "list_project_updates",
    # Class A — WS-39 LOG-1, who made a project, who leads it and who changed it
    "project_history",
    # Class A — WS-39 LOG-6, an admin finds a deleted project or task
    "find_deleted_work",
    # Class A — WS-39 TPL-1a, the templates of the organization
    "list_templates",
    # Class A — WS-39 SP-5a, the cycles (sprints) of a node and one cycle's status
    "list_cycles",
    "cycle_detail",
    # Class A — navigation (S6)
    "open_in_app",
    "show_view",
    # Class A — team intelligence (S7a capacity, S7b fit and rebalancing,
    # S7c conflicts, S7e on-the-fly analysis)
    "team_capacity",
    "fit_for_task",
    "rebalance",
    "find_conflicts",
    "get_plan",
    "task_dataset",
    # Class A — WS-66 RM-3 (D114), the member's own reminders
    "list_reminders",
    # Class B — reversible writes, one card each (S2)
    "add_subtasks",
    "assign",
    "comment",
    "complete",
    "create_project",
    "create_task",
    "defer",
    "link_tasks",
    "move_task",
    "report_save",
    "unarchive_task",
    "unlink_tasks",
    "update_project",
    "update_task",
    "update_tasks",
    "watch",
    # Class B — WS-55 EA-18d, the member answers one agent question (spec §12.8)
    "answer_agent_question",
    # Class B — FORGE-W4, the member starts or stops a coding agent, one card each
    "start_agent",
    "stop_agent",
    "restart_agents",
    "restart_silent_agent",
    # Class B — SW-121c, the member names or ends a stand-in, one card each
    "add_answer_stand_in",
    "remove_answer_stand_in",
    # Class B — the rest: vocabulary, a comment of one's own, the repeat
    # rule, the private capture and the overlay (S2b)
    "create_field",
    "create_personal_task",
    "create_status",
    "create_tag",
    "create_type",
    "edit_comment",
    "set_my_overlay",
    "set_recurrence",
    "update_field",
    "update_status",
    "update_tag",
    "update_type",
    # Class B — the GitHub repository of a project (WS-SF SF-7a, task 4380)
    "set_project_github_repo",
    # Class B — a task's URL references (WS-57 TR-3)
    "add_task_ref",
    "remove_task_ref",
    # Class B — the forms: an editable card, then the class B card (S4)
    "edit_project",
    "edit_task",
    "propose_plan",
    # Class B — several new tasks in one project, one batch (WS-46 P13)
    "create_tasks",
    # Class B — several new tags or types, one batch (H-273)
    "create_tags",
    "create_types",
    # Class B — several tasks filed into their projects, one card (2026-10-18)
    "file_tasks",
    # Class B — several links between tasks, one card (2026-10-19)
    "link_tasks_batch",
    # Class B — the contract of an epic, one card (SP-8a)
    "set_epic_contract",
    # Class B — WS-64 OP-6a, a new area of the member's own
    "create_area",
    # Class B — the rest of the writes (S5)
    "capture_intake",
    "mark_notifications_read",
    "save_view",
    "triage_intake",
    # Class B — WS-SF SF-5b: the verdict card of one intake item
    "check_known_bug",
    # Class B — WS-66 RM-3 (D114), the member's reminders. One card each
    # until CF-6 gives them an act-at-once door with Undo.
    "set_reminder",
    "update_reminder",
    "resolve_reminder",
    "reopen_reminder",
    "reschedule_reminder",
    # Class B — WS-39 LP-1a, an update of a project with its health, one card
    "post_project_update",
    # Class B — WS-39 SP-5a, plan a cycle and plan its tasks, one card each
    "create_cycle",
    "plan_cycle",
    # Class C — hard to undo, one act one card, the impact first (S3)
    "archive_project",
    "archive_task",
    "attach_to_task",
    "bulk_update",
    "convert_folder_to_project",
    "delete_area",
    "delete_attachment",
    "delete_comment",
    "delete_field",
    "delete_project",
    "delete_status",
    "delete_tag",
    "delete_task",
    "delete_type",
    "delete_view",
    "grant_access",
    "pin_authority",
    "answer_decision",
    "ask_person",
    "withdraw_ask",
    "merge_tags",
    "merge_tasks",
    "move_project",
    "nudge_task",
    "rename_area",
    "report_delete",
    "revoke_access",
    "unpin_authority",
    # Class C — WS-39 SP-5a, a cycle starts and a cycle closes, one card each
    "start_cycle",
    "close_cycle",
    # Class C — WS-39 LP-1a, the delete of a project update, one card
    "delete_project_update",
    "add_report_recipient",
    "remove_report_recipient",
    "set_report_schedule",
    "revert_activity",
    "set_status_set",
    "unarchive_project",
    # Class C — WS-66 RM-3: a reminder becomes a task, and it cannot reopen
    "promote_reminder",
    # Class C — WS-39 TPL-1a: an org-wide template, and a project made from one
    "save_as_template",
    "create_project_from_template",
    # Class C — SW-43c: the member takes back or changes an answer to an agent
    "change_agent_answer",
    # Class C — SW-18c: a person approves agent work, or sends it back
    "approve_agent_work",
]
