"""Skill-family registry — WS-23 S1 (specs/skills_registry.md §3, §4).

``SKILL_FAMILIES`` is the single code-declared mapping of family slug →
{label, description, tool names} covering EVERY platform tool the injection
seam (``orchestrator._tool_injection``) offers an agent. One registry, three
consumers (per the spec's single-source rule): the read-only catalog API
(``GET /integrations/skills``), the S2 toggle enforcement (future), and the
S3 generated addendum (future). ``tests/unit/test_skills_registry.py`` is the
drift gate: it fails CI if a tool is injected but missing here, appears in two
families, or is registered here but no longer injectable.

Family-set reality check (S1 acceptance says follow the CODE, not the spec's
provisional list): the spec named files-artifacts / email / whatsapp /
tasks-gtd / calendar / notes / web-research / diagrams families, but

* files-artifacts, notes, web-research and most of coding are inside the
  guaranteed ``_CORE_STANDARD_TOOL_NAMES`` floor (which grew after the spec's
  list was drafted) — they are the non-toggleable ``core`` family;
* email / whatsapp / tasks-gtd / calendar tools are agents' OWN repo-baked
  tools (governed by ``own_tool_scope``), never injected by
  ``_tool_injection.py``. Since WS-67 OA-7a (D117) the email tools join as
  TOOL PACKS (below), not as injected families;
* ``diagrams`` was explicitly "(future)" in the spec and stays out.

What remains outside the core floor: memory, history, crm, coding extras,
workflows, and the dynamic Custom-App action tools.

**Tool packs (WS-67 OA-7a, ``specs/one_assistant_context.md`` §4.2.1).** A
family with an ``owner`` key is a PACK. Its tools are the OWNER agent's own
tools (``own_tool_scope``), which injection never offers. The main assistant
loads a pack for the turns that need it (OA-7c), and
``acb_skills.tool_packs`` holds its rules block, references, words and the
flag reader. Until OA-7c no run loads a pack, so every consumer that speaks
about INJECTED tools reads :func:`injected_families` and skips a pack: the
injected scope resolve, the skill index, the per-agent matrix and the
``total_injected_tokens`` of the catalog. ``build_catalog`` still prices a
pack, from its owner's tools and its rules block, and an admin toggle of a
pack is stored and changes nothing yet.

This module is pure data + dependency-injected helpers: it never imports the
orchestrator or gateway (packages sit below apps in the import graph). The
gateway route wires in the real addendum renderer, tool callables, and the
``assemble_run_context`` tokenizer (``acb_llm.context.count_message_tokens``).
"""
from __future__ import annotations

import hashlib
import inspect
import json
import typing
from collections.abc import Callable, Mapping
from typing import Any

from acb_common.brand import branded

# ---------------------------------------------------------------------------
# The registry (code-declared data; keep alphabetised inside each family)
# ---------------------------------------------------------------------------
# ``scope_governed`` — whether a ``config.json: tool_scope`` narrows this
# family today. The core floor is always injected (never narrowable), and the
# workflow trio + granted-app tools are added AFTER scope filtering in
# ``_inject_agent_tools`` (deliberately: a grant is a per-agent permission,
# not a platform tool a static scope names).
# ``dynamic`` — tools exist only at run time (per-grant ``app_<slug>_<action>``
# functions); the static ``tools`` tuple is empty and drift-checking skips it.
# ``owner`` — WS-67 OA-7a: the agent whose OWN tools the family holds. A family
# with an owner is a tool pack (see the module docstring). Its tools are in the
# owner's ``config.json: own_tool_scope``, each in one pack only, and a pack
# holds at most ``tool_packs.MAX_PACK_TOOLS``. The drift gate checks them
# against the owner, never against injection (tests/unit/test_skills_registry.py
# and tests/unit/test_tool_packs_registry.py).

SKILL_FAMILIES: dict[str, dict[str, Any]] = {
    "core": {
        "label": "Core floor",
        # ``summary`` — ONE sentence, the line the QM-2 skill INDEX carries in
        # the prompt when ``SKILLS_INDEX_ONLY`` is on (acb_skills.skill_index).
        # It must be enough to decide "do I need this family right now?"; the
        # full guidance is the on-demand body. ``description`` stays the
        # longer admin-facing catalog text.
        "summary": (
            "Web access, file writing and rich generative UI, todo tracking, "
            "asking the user a question, diagnostics, working notes, the "
            "coding skill, delegation to other agents, fast typed "
            "decisions, and the text of a file attached in this chat."
        ),
        "description": (
            "The guaranteed baseline every agent receives regardless of "
            "tool_scope: web access, file writing & generative UI, task "
            "tracking, HITL questions, diagnostics, working notes, the "
            "coding skill, inter-agent delegation, fast typed "
            "decisions (decide, WS-31 CP-13d), the text of a chat "
            "attachment (read_attachment, H-229), and a look at an "
            "attached image (analyze_image, WS-VOX VOX-3). Not toggleable "
            "(skills_registry.md rule 2)."
        ),
        "tools": (
            "analyze_image",
            "ask_questions",
            "call_agent",
            "call_agent_background",
            "call_agents_parallel",
            "code_task",
            "decide",
            "emit_generative_ui",
            "fetch_page",
            "get_errors",
            "list_integrations",
            "load_artifact_kit",
            "load_design_system",
            "manage_todo_list",
            "package_artifacts",
            "read_attachment",
            "recall_notes",
            "run_diagnostics",
            "run_script",
            "save_note",
            "share_artifact",
            "web_search",
            "write_artifact",
        ),
        "core": True,
        "scope_governed": False,
        "dynamic": False,
    },
    "memory": {
        "label": "Memory & knowledge graph",
        "summary": (
            "Read and write durable memory in three scopes (this user, this "
            "agent, the whole organisation) plus timeline recall and episode "
            "capture."
        ),
        "description": (
            "Episodic + bi-temporal memory across the three Mem0 scopes: "
            "this user's private memory, the agent's shared memory, and "
            "organisation-wide memory, plus timeline recall and episode "
            "capture."
        ),
        "tools": (
            "recall_agent",
            "recall_org",
            "recall_timeline",
            "remember",
            "save_agent_memory",
            "save_episode",
            "save_memory",
            "save_org_memory",
        ),
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # H-315 (WS-47 WAC-12, owner 2026-10-15): a deck or a report as a PDF
    # file in the chat, through the one PDF seam. A family, not the floor:
    # its spec is long, and only the assistants that make documents hold it.
    # projects_ai_chat.md §14.10 (2026-10-16): make_report joins it. A report
    # is a card in the chat, a full view and the same PDF.
    "documents": {
        "label": "Documents",
        "summary": (
            branded("Make a report or a deck, with charts, tiles and tables, from "
            "Metorite's data.")
        ),
        "description": (
            "A report shows as a card in the chat, with a full view and a "
            "PDF (make_report). A sales or pitch deck (16:9 slides) or A4 "
            "pages come as a PDF file (make_document). The gateway's PDF seam "
            "lays out both, with the product's charts and cards. WhatsApp "
            "sends the same PDF as a file."
        ),
        "tools": ("make_document", "make_report"),
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # SBX-19 (agent_sandbox.md rung 6a'): Python over the tool results of the
    # chat, in the sealed `compute` target. A family that no org toggles: the
    # flag COMPUTE_RUN_ORGS decides, and `_tool_injection._compute_withheld`
    # drops the tool for an org that is off.
    "compute": {
        "label": "Compute",
        "summary": "Run Python over the tool results of this chat, with no network.",
        "description": (
            branded("compute_run writes Python and runs it on tool results that the "
            "chat already holds, by reference. The code has no network, no "
            "secret and no access to Metorite. Files it writes show as cards.")
        ),
        "tools": ("compute_run",),
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    "history": {
        "label": "Conversation history",
        "summary": (
            "Recall what was discussed in earlier sessions by searching the "
            "chat history."
        ),
        "description": (
            "Search past conversations by text, thread, agent or recency — "
            "recall what was discussed in prior sessions."
        ),
        "tools": ("query_history",),
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-53 CRM-C7 (crm_platform.md §20.10 item 5): the CRM read tools of
    # ``acb_skills.crm_tools``. Each one reads a ``/crm`` route as the member,
    # so the kill switch, ``feature:crm`` and the access rule decide.
    "crm": {
        "label": "CRM",
        "summary": (
            "Read the CRM as the member: records, fields, pipelines, deal "
            "contacts, owners, reports, totals by group, stage dwell and "
            "notes by meaning."
        ),
        "description": (
            "Read-only CRM tools over the /crm routes, called as the acting "
            "member: list and open records with field labels, the fields, "
            "pipelines, deal contacts and owners, the four reports, "
            "server-side totals by group, stage dwell, the mirrored Zoho "
            "modules, a search of note text by meaning, and the Change "
            "history of the CRM set-up. A member without CRM access gets a "
            "refusal."
        ),
        "tools": (
            "crm_aggregate",
            # WS-CRM CRM-M1: the Change history of the CRM set-up.
            "crm_change_history",
            "crm_deal_contacts",
            "crm_get_module_record",
            "crm_get_record",
            "crm_list_fields",
            "crm_list_module_records",
            "crm_list_modules",
            "crm_list_owners",
            "crm_list_pipelines",
            "crm_list_records",
            "crm_report",
            "crm_search_notes",
            "crm_stage_dwell",
            # WS-53 CRM-Q32-5: the org-facts read loads with this family only,
            # so the core floor does not change (crm_platform.md §18.14.4).
            "org_facts",
            # WS-53 CRM-Q32-8: the reply of a CRM question card, on the same
            # terms. The gateway gates it by CRM_QUESTIONS_ORGS.
            "crm_answer_question",
            # WS-53 CRM-Q33: a business rule from the chat, held for the
            # member's confirm. The gateway gates it by CRM_ANSWER_FIRST_ORGS.
            "crm_propose_rule",
        ),
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # There is no "attachments" family since 2026-10-09: read_attachment is
    # in the core floor, because every chat can attach a file. A stored
    # toggle row for the old slug is ignored (``_resolve_declared_scope``
    # reads only slugs that are here).
    "coding": {
        "label": "Coding extras",
        "summary": (
            "Install a Python package into the agent runtime mid-task, and "
            "search public GitHub repositories for code."
        ),
        "description": (
            "Additions beyond the core coding floor (code_task/run_script "
            "are core): runtime Python package install and GitHub code "
            "search."
        ),
        "tools": ("github_repo_search", "github_search", "install_dependency"),
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    "workflows": {
        "label": "Workflows",
        "summary": (
            "List the organisation's published workflows, start a run, and "
            "check a run's status."
        ),
        "description": (
            "Run governed automations from the Workflows app: list published "
            "workflows, start a run, check a run's status. Injected for "
            "every agent regardless of tool_scope (writes inside a workflow "
            "are already broker-gated)."
        ),
        "tools": ("get_workflow_run", "list_workflows", "run_workflow"),
        "core": False,
        "scope_governed": False,
        "dynamic": False,
    },
    "apps": {
        "label": "Custom Apps",
        "summary": (
            "Actions of the Custom Apps granted to you, one tool per declared "
            "manifest action (app_<slug>_<action>)."
        ),
        "description": (
            "Actions of Custom Apps granted to an agent (app_grants), "
            "injected as one tool per declared manifest action "
            "(app_<slug>_<action>). Per-grant and resolved at run time — "
            "no static tool list."
        ),
        "tools": (),
        "core": False,
        "scope_governed": False,
        "dynamic": True,
        "tool_pattern": "app_<slug>_<action>",
    },
    # ── Tool packs (WS-67 OA-7a, one_assistant_context.md §4.2.1) ──────────
    # The email assistant's 59 own tools, split in two so that a mail turn
    # does not carry the setup tools (OA-5 measured about 20,800 input tokens
    # for 58 of them). ``scope_governed`` is True only so that no surface
    # calls a pack "always injected": every scope helper skips a pack before
    # it reads that key. From OA-7c a run loads a pack only where the owner
    # turned tool packs on, and the description says so, because the admin
    # reads it beside the toggle. Turned off, the toggle stops the pack.
    "email": {
        "label": "Email",
        "summary": (
            "The member's mailboxes: find, read and summarise mail, reply, "
            "send, forward, drafts, send later, follow-ups and inbox acts."
        ),
        "description": (
            "A tool pack: the Email Assistant's own tools for daily mail "
            "work, for the main assistant to load in an email turn. It holds "
            "the tools to read, find, summarise, reply, send, forward, keep "
            "drafts, send later, follow up and act on the inbox. A run loads "
            "a pack only where tool packs are on, so until then this switch "
            "has no effect."
        ),
        "tools": (
            "bulk_manage_inbox",
            "cancel_scheduled_send",
            "compose_reply",
            "create_label",
            "digest",
            "draft_reply",
            "edit_draft",
            "find_contact",
            "find_follow_ups",
            "find_priority",
            "forward_email",
            "get_account_overview",
            "list_accounts",
            "list_artifacts",
            "list_labels",
            "list_scheduled_sends",
            "manage_inbox",
            "mark_thread_done",
            # Built only while NARROWING_AGENTS names the owner
            # (agents.py ``_narrow_tool``). It is in own_tool_scope.
            "narrow_and_read",
            "present_email_groups",
            "query_inbox",
            "query_insights",
            "read_email",
            "read_email_attachment",
            "read_thread",
            "reclassify_reply_zero",
            "schedule_send",
            "send_draft",
            "send_email",
            "snooze_email",
            "sync_account",
        ),
        "owner": "email-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    "email-setup": {
        "label": "Email setup",
        "summary": (
            "Set up the email assistant: rules, settings, knowledge, writing "
            "voice, senders and categories."
        ),
        "description": (
            "A tool pack: the Email Assistant's own tools to set it up, for "
            "the main assistant to load when a turn needs them. It holds the "
            "rules, the mailbox and assistant settings, the knowledge, the "
            "writing voice, the senders and the categories. A run loads a "
            "pack only where tool packs are on, so until then this switch "
            "has no effect."
        ),
        "tools": (
            "apply_settings_to_mailboxes",
            "auto_categorize_inbox",
            "categorize_senders",
            "copy_rules",
            "create_rule",
            "create_rules_from_prompt",
            "delete_knowledge",
            "delete_rule",
            "forget_pattern",
            "generate_writing_style",
            "get_rules_and_settings",
            "install_default_rules",
            "learn_rule_pattern",
            "list_knowledge",
            "list_patterns",
            "list_rule_history",
            "list_senders",
            "resolve_execution",
            "rule_guidance",
            "run_rules",
            "save_knowledge",
            "set_sender_status",
            "test_rule_match",
            "unsubscribe_sender",
            "update_account",
            "update_assistant_settings",
            "update_rule",
            "voice_profile",
        ),
        "owner": "email-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-67 OA-8a (one_assistant_context.md §4.3.2): the CRM assistant's own
    # ten tools, for the one assistant to hold in a CRM turn. The four reads
    # and the four writes are the specialist's own tools. ``crm_search_notes``
    # and ``crm_change_history`` are also in the injected ``crm`` family: the
    # orchestrator does not hold them in its ``tool_scope``, and a run that
    # holds one skips the pack copy. WS-CRM CRM-M1 put ``crm_change_history``
    # here and not in the orchestrator's base, because the base was at the
    # 110-tool cap beside the email and Projects core packs
    # (``tests/unit/test_projects_packs.py``).
    "crm-records": {
        "label": "CRM records",
        "summary": (
            "Work the CRM records: find a lead, deal or contact, read the "
            "pipeline and a record, read its timeline, create a lead, move "
            "a deal, log an activity, convert a lead, read who changed "
            "the CRM set-up and create a deal or lead pipeline."
        ),
        "description": (
            "A tool pack: the CRM Assistant's own tools for daily record "
            "work, for the main assistant to load in a CRM turn. It holds "
            "the tools to search, read the pipeline, open a record and its "
            "timeline, search notes, create a lead, move a deal, log an "
            "activity and convert a lead. It also reads the Change history "
            "of the CRM set-up, and an admin can create a deal or a lead "
            "pipeline. "
            "Each write asks the member first. "
            "A run loads a pack only where tool packs are on, so until then "
            "this switch has no effect."
        ),
        "tools": (
            "convert_lead",
            "create_lead",
            # WS-CRM CRM-M1: the read of the Change history of the CRM set-up.
            "crm_change_history",
            # WS-CRM CRM-M3a: a new deal pipeline, on one card (admin only).
            # CRM-M4a: the same tool makes a lead pipeline (kind="lead").
            "crm_create_pipeline",
            "crm_search_notes",
            "crm_update_record",
            "crm_update_task",
            "get_pipeline",
            "get_record",
            "get_timeline",
            "log_activity",
            "search_crm",
            "update_deal_status",
        ),
        "owner": "crm-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # CRM-FORMS WF-6a (task 5905): the web forms of the CRM, all 13 tools of the
    # CRM assistant. A pack of the same owner, after crm-records. It follows that
    # pack (tool_packs.FOLLOWS), so the pack list of a box needs no new line. Fence:
    # test_crm_forms_pack.py.
    "crm-forms": {
        "label": "CRM web forms",
        "summary": (
            "The web forms of the CRM: make a form, change it, publish, pause or "
            "close it, embed it on a website, and read its submissions."
        ),
        "description": (
            "A tool pack: the CRM Assistant's own tools for the web forms of the "
            "CRM, for the main assistant to load when a turn needs them. It holds "
            "the tools to list, read, make, change, test, publish, pause, close "
            "and delete a form, to give it a new link, and to read its "
            "submissions and its embed state. A draft form saves at once. Each "
            "other write asks the member first. A run loads a pack only where "
            "tool packs are on, so until then this switch has no effect."
        ),
        "tools": (
            "crm_close_form",
            "crm_create_form",
            "crm_delete_form",
            "crm_form_embed",
            "crm_form_submissions",
            "crm_form_targets",
            "crm_get_form",
            "crm_list_forms",
            "crm_new_form_link",
            "crm_pause_form",
            "crm_publish_form",
            "crm_test_form",
            "crm_update_form",
        ),
        "owner": "crm-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-67 OA-8b (one_assistant_context.md §4.3.3): the Projects assistant's
    # 120 own tools in four packs. Each holds 35 tools or fewer. The core pack
    # holds 23, so that it fits beside the 31 email tools and the measured
    # base under the 110-tool request cap. The four together equal
    # ``skill_projects.__all__`` and the owner's ``own_tool_scope``.
    "projects": {
        "label": "Projects",
        "summary": (
            "The daily work on tasks: my work, find and read tasks and "
            "projects, the tree, a summary, the calendar, draw a board or a "
            "task table, create, update, assign, comment, complete, defer "
            "and move a task, subtasks, private tasks and the member's own "
            "triage."
        ),
        "description": (
            "A tool pack: the Projects Assistant's own tools for the daily "
            "work on tasks, for the main assistant to load in a Projects, "
            "Tasks or Calendar turn. It holds the tools to read the tree, a "
            "project and its tasks, find a task, show the member's own work "
            "and the calendar, draw a board, and to create, update, assign, "
            "comment on, complete, defer and move a task. Each write asks "
            "the member first. A run loads a pack only where tool packs are "
            "on, so until then this switch has no effect."
        ),
        "tools": (
            "add_subtasks",
            "assign",
            "calendar",
            "comment",
            "complete",
            "create_personal_task",
            "create_task",
            "defer",
            "find_tasks",
            "list_tasks",
            "move_task",
            "my_task",
            "my_work",
            "open_in_app",
            "people_for",
            "project_summary",
            "projects_tree",
            "render_board",
            "render_tasks",
            "set_my_overlay",
            "task_detail",
            "update_task",
            "vocabulary",
        ),
        "owner": "projects-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    "projects-plan": {
        "label": "Projects planning",
        "summary": (
            "Plan projects: analytics, team capacity, who fits a task, "
            "conflicts, a task table, a timeline, a plan from a goal, task "
            "links, repeat rules and project settings."
        ),
        "description": (
            "A tool pack: the Projects Assistant's own tools to plan, for "
            "the main assistant to load when a turn needs them. "
            "It holds the five analytics reads, the team's capacity, who "
            "fits a task, plan conflicts, the task table, the "
            "timeline, a plan from a goal, links between tasks, repeat "
            "rules, and the settings of a project with its GitHub "
            "repository. It also lists the "
            "agent requests that wait for the member, and it takes back or "
            "changes the member's answer to an agent. The reports are in "
            "projects-reports. A run loads a pack "
            "only where tool packs are on, so until then this switch has no "
            "effect."
        ),
        "tools": (
            "add_task_ref",
            "analytics_finished",
            "analytics_load",
            "analytics_outlook",
            "analytics_stuck",
            "analytics_throughput",
            # SW-43c: the member takes back or changes an answer to an agent,
            # beside the list of the agent requests. It takes the last room of
            # the pack in the sticky-pack case (test_projects_packs.py).
            "change_agent_answer",
            "edit_project",
            "find_conflicts",
            "fit_for_task",
            "get_plan",
            "link_tasks",
            "link_tasks_batch",
            "needs_attention",
            "propose_plan",
            "rebalance",
            "recurrence",
            "remove_task_ref",
            "render_timeline",
            "set_project_github_repo",
            "set_recurrence",
            "task_dataset",
            "team_capacity",
            "unlink_tasks",
            "update_project",
            "waiting_agent_requests",
        ),
        "owner": "projects-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    "projects-structure": {
        "label": "Projects structure",
        "summary": (
            "Shape a project: the statuses, types, fields and tags, who can "
            "see a project, saved views, watchers and project templates."
        ),
        "description": (
            "A tool pack: the Projects Assistant's own tools to shape a "
            "project, for the main assistant to load when a turn needs "
            "them. It holds the tools for statuses, task types, fields and "
            "tags, who can see a project, saved views, watchers and the "
            "project templates of the organization. "
            "A run loads a pack only where tool packs are on, so until "
            "then this switch has no effect."
        ),
        "tools": (
            "create_field",
            "create_project_from_template",
            "create_status",
            "create_tag",
            "create_tags",
            "create_type",
            "create_types",
            "delete_field",
            "delete_status",
            "delete_tag",
            "delete_type",
            "delete_view",
            "grant_access",
            "list_templates",
            "merge_tags",
            "project_access",
            "project_views",
            "revoke_access",
            "save_as_template",
            "save_view",
            "set_status_set",
            "show_view",
            "update_field",
            "update_status",
            "update_tag",
            "update_type",
            "watchers",
        ),
        "owner": "projects-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    "projects-bulk": {
        "label": "Projects bulk and guarded acts",
        "summary": (
            "New projects and sub-projects, many tasks at once, and the acts "
            "that are hard to undo: "
            "create, file, merge or bulk-edit tasks, archive, restore, "
            "move or delete a task or a project, comments and attachments, "
            "a nudge, a revert, watch, and the edit forms."
        ),
        "description": (
            "A tool pack: the Projects Assistant's own tools for bulk work "
            "and for guarded acts, for the main assistant to load when a "
            "turn needs them. It holds the tool to make a space, a folder, a "
            "project or a sub-project, and the tools to create, file, merge and "
            "bulk-edit tasks, to archive, restore, move and delete a task "
            "or a project, to edit or delete a comment or an attachment, "
            "a nudge, a revert, a watch, and the edit forms. "
            "Each act asks the member first. A run loads a pack only where "
            "tool packs are on, so until then this switch has no effect."
        ),
        "tools": (
            "archive_project",
            "archive_task",
            "attach_to_task",
            "bulk_update",
            "convert_folder_to_project",
            # Task 6857: beside create_tasks, so one pack makes a whole plan.
            "create_project",
            "create_tasks",
            "delete_attachment",
            "delete_comment",
            "delete_project",
            "delete_task",
            "edit_comment",
            "edit_task",
            "file_tasks",
            "merge_tasks",
            "move_project",
            "my_led_projects",
            "nudge_task",
            "revert_activity",
            "unarchive_project",
            "unarchive_task",
            "update_tasks",
            "watch",
        ),
        "owner": "projects-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    "projects-reminders": {
        "label": "Projects reminders and own organising",
        "summary": (
            "The member's own organising: reminders, which are not tasks, the "
            "decisions that wait for the member, the task inbox, areas, "
            "contexts and notifications."
        ),
        "description": (
            "A tool pack: the Projects Assistant's own tools for the "
            "member's reminders, for the main assistant to load when a turn "
            "says \"remind me\" or names a reminder. A reminder is its own "
            "object. It is not a task, and it may name a task as its "
            "subject. The pack holds the tools to set, list, change, "
            "reschedule, resolve, reopen and promote a reminder. It also "
            "holds the task inbox, the member's own areas and contexts, and "
            "the notifications, and the decisions that wait for the member. A reminder acts at once with Undo. Each other write asks the member first. A run loads a pack only where tool "
            "packs are on, so until then this switch has no effect."
        ),
        "tools": (
            "answer_decision",
            "capture_intake",
            "create_area",
            "delete_area",
            "intake_queue",
            "list_reminders",
            "mark_notifications_read",
            "my_areas",
            "my_contexts",
            "my_decisions",
            "notifications",
            "promote_reminder",
            "rename_area",
            "reopen_reminder",
            "reschedule_reminder",
            "resolve_reminder",
            "set_reminder",
            "triage_intake",
            "update_reminder",
        ),
        "owner": "projects-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    "projects-reports": {
        "label": "Projects reports",
        "summary": (
            "Reports on projects: a status report, saved reports, their "
            "recipients and schedule, and the export of tasks."
        ),
        "description": (
            "A tool pack: the Projects Assistant's own tools for reports, "
            "for the main assistant to load when a turn needs them. It "
            "holds the status report, the saved reports with their "
            "recipients and schedule, and the export of tasks. A run loads "
            "a pack only where tool packs are on, so until then this switch "
            "has no effect."
        ),
        "tools": (
            "add_report_recipient",
            "export_tasks",
            "remove_report_recipient",
            "render_report",
            "report_delete",
            "report_list",
            "report_recipients",
            "report_render",
            "report_save",
            "set_report_schedule",
            "status_report",
        ),
        "owner": "projects-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-ALN ALN-4: the authority page of a project. It has its own pack, because
    # the reminders and bulk packs must fit under MAX_REQUEST_TOOLS in their
    # measured turns. WS-39 LP-1a adds the two tools of a project update here,
    # for the same reason: the reports pack fills the room of a measured turn.
    # SP-8a: the contract of an epic joins it too. The plan pack has one tool
    # of room in the sticky-pack case of test_pack_room.py.
    "projects-authority": {
        "label": "Projects authority page and updates",
        "summary": (
            "The authority page and the updates of a project, and the "
            "contract of an epic: read the pinned pages, pin or unpin one, "
            "read, post or delete an update, set the contract of an epic, "
            "list or answer the questions that agents put to the member, "
            "name or remove an admin who answers them for the member, "
            "find the tasks most like a report, read or act on the triage "
            "verdict of an intake item, and list the agents at work and the "
            "recent runs of one agent."
        ),
        "description": (
            "A tool pack: the Projects Assistant's own tools for the "
            "authority page and the updates of a project, for the main "
            "assistant to load when a turn names them. The pack holds the "
            "tools to read the pins of a project, to pin a page and to "
            "remove a pin. It also holds the tools to read the updates of a "
            "project, to post one with the health that the member picks, and "
            "to delete one, and the tool that sets the contract of an epic. "
            "It also holds the read that finds the known tasks most like a "
            "report (\"is this a known bug?\"), the read of the stored triage "
            "verdicts, and the card that acts on the verdict of one item. "
            "It also holds the reads of the agents that the member can see "
            "and of the recent runs of one agent, and the tools that list, "
            "add and remove an admin who answers agent questions for the "
            "member. "
            "Each change asks the member first. A run loads a pack only "
            "where tool packs are on, so until then this switch has no "
            "effect."
        ),
        "tools": (
            "add_answer_stand_in",
            "agent_questions",
            "agent_recent_runs",
            "agents_list",
            "answer_agent_question",
            "answer_stand_ins",
            "check_known_bug",
            "delete_project_update",
            "find_similar_tasks",
            "list_project_updates",
            "pin_authority",
            "post_project_update",
            "project_authorities",
            "remove_answer_stand_in",
            "set_epic_contract",
            "triage_verdict",
            "unpin_authority",
        ),
        "owner": "projects-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-AP AP-10a: the two tools that ask a member about a task. The pack has
    # its own slug, because the reminders pack is at its budget in its measured
    # turns. It follows `projects` (tool_packs.FOLLOWS). SW-18c adds
    # approve_agent_work here: after SW-121c the authority pack holds 17 tools,
    # and one more leaves no room beside the plan pack (test_pack_requests.py).
    "projects-waiting": {
        "label": "Projects waiting asks",
        "summary": (
            "Ask a member a question about a task, withdraw the ask, and "
            "approve the agent work that waits for review or send it back."
        ),
        "description": (
            "A tool pack: the Projects Assistant's own tools to ask one "
            "member a question about one task, and to withdraw an open ask, "
            "for the main assistant to load when a turn says to wait for "
            "someone or to ask a person. It also holds the card that "
            "approves the agent work that waits for review or sends it "
            "back. Each change asks the member first. "
            "A run loads a pack only where tool packs are on, so until then "
            "this switch has no effect."
        ),
        "tools": (
            "approve_agent_work",
            "ask_person",
            "withdraw_ask",
        ),
        "owner": "projects-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # FORGE-W4 (metorite_forge.md §11.5): the coding agents of the member. A pack
    # of its own, so no line of `projects-waiting` changes for an organization
    # with the flag off. `tool_packs.AGENTS_PACK` hides it there.
    "projects-agents": {
        "label": "Coding agents",
        "summary": (
            "Start a coding agent on a machine of the member, see the agents "
            "that work, stop one, and start the stopped ones again."
        ),
        "description": (
            "A tool pack: the Projects Assistant's own tools to start a coding "
            "agent on a machine of the member, to list the machines and the "
            "agent sessions, to stop a session, and to start the agents again "
            "that stopped before they finished. Each start and each stop "
            "asks the member first. The pack is hidden until the organization "
            "is on AGENT_CHAT_START_ORGS. "
            "A run loads a pack only where tool packs are on, so until then "
            "this switch has no effect."
        ),
        "tools": (
            "agent_places",
            "agent_sessions",
            "start_agent",
            "stop_agent",
            "stopped_agents",
            "restart_agents",
            "restart_silent_agent",
        ),
        "owner": "projects-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # CAL-1a (task 1675): the day planner, for the main chat. The tools are
    # the My Tasks planner and calendar settings tools (skill_my_tasks.core). The Projects assistant
    # builds them in `_agent_tools()` only, so the specialist's own tool list and
    # `skill_projects.__all__` stay as they were. The pack follows `projects`
    # (tool_packs.FOLLOWS), so the flag list needs no new line.
    "calendar-day": {
        "label": "Calendar day planner",
        "summary": (
            "The member's day: rebuild it, plan what is left, roll over, "
            "set the One Thing, block or release time, read or change the calendar settings, keep the day rules, "
            "list the connected calendars, and propose a clearer title or the missing fields of a task."
        ),
        "description": (
            "A tool pack: the day planner, for the main assistant to load "
            "when a turn says \"rebuild my day\", \"start my day\" or "
            "\"I fell behind\". The pack holds the tools to propose and apply "
            "a plan of the day, to fit what is left, to roll over unfinished "
            "work, to read the digest of the day, to set the One Thing, and to "
            "block, release and read the schedule. It also holds the tools to read and change the calendar settings: the standing instruction, the working hours, the capacity, the lunch window, the energy windows and auto rollover. It holds four tools for the day rules too: list, add, edit and delete a recurring focus window or block. Two tools run the day flows in one reply, start my day and close my day: they propose and change nothing. Three reads list the connected calendars, propose a clearer title for a task, and propose the missing fields of a task (P-1a, task 3112): they change nothing. A plan is proposed first "
            "and applied after the member agrees. A run loads a pack only "
            "where tool packs are on, so until then this switch has no effect."
        ),
        "tools": (
            "my_tasks_add_day_rule",
            "my_tasks_close_my_day",
            "my_tasks_day_digest",
            "my_tasks_delete_day_rule",
            "my_tasks_edit_day_rule",
            "my_tasks_enrich",
            "my_tasks_get_calendar_settings",
            "my_tasks_list_calendar_connections",
            "my_tasks_list_day_rules",
            "my_tasks_list_events",
            "my_tasks_list_schedule",
            "my_tasks_plan_day",
            "my_tasks_replan_day",
            "my_tasks_rollover",
            "my_tasks_schedule",
            "my_tasks_set_one_thing",
            "my_tasks_start_my_day",
            "my_tasks_suggest_title",
            "my_tasks_unschedule",
            "my_tasks_update_calendar_settings",
        ),
        "owner": "projects-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # P-1b (task 3922): a task from a mail, for the main chat. The two tools are
    # My Tasks tools (skill_my_tasks.core), built by the Projects assistant in
    # `_agent_tools()` only, as the calendar-day tools are. The pack follows
    # `projects` (tool_packs.FOLLOWS), so the flag list needs no new line.
    "mail-tasks": {
        "label": "Tasks from mail",
        "summary": (
            "Make a task from an email, or from a reply that the member sent: "
            "draft it, then make it after one card."
        ),
        "description": (
            "A tool pack: the task from a mail, for the main assistant to load "
            "when a turn says \"make a task from this email\". One tool drafts "
            "the task from a mail or from a reply that the member sent, and "
            "changes nothing. One tool makes the task in the member's own task "
            "list after one card. A run loads a pack only where tool packs are "
            "on, so until then this switch has no effect."
        ),
        "tools": (
            "my_tasks_capture_from_mail",
            "my_tasks_draft_from_mail",
        ),
        "owner": "projects-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # CAL-6a (task 1680): the saved day and the roll-over log, for the main chat.
    # Two My Tasks reads, built by the Projects assistant in `_agent_tools()` only.
    # A pack of their own, so `calendar-day` keeps its size and no turn changes
    # (owner, 2026-11-28). The pack follows `projects` (tool_packs.FOLLOWS).
    "calendar-day-state": {
        "label": "Calendar day state",
        "summary": (
            "Read the saved day (the One Thing and the seeded tasks) and the "
            "roll-over log."
        ),
        "description": (
            "A tool pack: two reads of the member's day, for the main assistant "
            "to load when a turn says \"my day state\" or \"what did I roll "
            "over\". One tool reads the One Thing and the seeded tasks that the "
            "member saved for one day. One tool reads what the roll-over moved "
            "and when. Both change nothing. A run loads a pack only where tool "
            "packs are on, so until then this switch has no effect."
        ),
        "tools": (
            "my_tasks_get_day_state",
            "my_tasks_rollover_log",
        ),
        "owner": "projects-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-39 SP-5a (task 964): the cycles (sprints) of a project. Own pack, because
    # the other Projects packs are full in their measured turns.
    "projects-cycles": {
        "label": "Projects cycles",
        "summary": (
            "The cycles (sprints) of a project: list them, read one, plan one, "
            "add or remove tasks, then start or close it, and read the "
            "history of a project."
        ),
        "description": (
            "A tool pack: the Projects Assistant's own tools for the cycles "
            "of a project, for the main assistant to load when a turn names "
            "a cycle or a sprint. The pack holds the tools to list the "
            "cycles of a project and to read one with its tasks. It also "
            "holds the tools to plan a cycle, to add tasks to it or take "
            "them out, to start it and to close it. It also reads who "
            "changed a project. Each change asks the "
            "member first. A run loads a pack only where tool packs are on, "
            "so until then this switch has no effect."
        ),
        "tools": (
            "close_cycle",
            "create_cycle",
            "cycle_detail",
            # LOG-6: the same reason as project_history.
            "find_deleted_work",
            "list_cycles",
            "plan_cycle",
            # LOG-1: the other Projects packs are full. One tool more in them
            # takes a pack away from a member's turn.
            "project_history",
            "start_cycle",
        ),
        "owner": "projects-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # PAR-5 (task 3108, chat_parity.md §6.3 rung 3): the member's settings from the
    # chat. The owner is the pack-only owner `settings-keeper`. The pack has no
    # surface and is NOT in FOLLOWS: only the owner's pack list turns it on.
    # Task 4662: settings_read reads my access and the AI tiers too (the parts
    # access and models). Fence: test_settings_access_read.py.
    "settings": {
        "label": "Settings",
        "summary": (
            "Read and change your look, time zone, starred apps and number system, "
            "read your assistant profile, your access and the AI tiers, change the "
            "default look and the logo, and read or change the agent guidance."
        ),
        "description": (
            "A tool pack: the tools that read the member's settings and assistant "
            "profile, for the main assistant to load when a turn asks about a "
            "setting. A change to the member's own setting acts at once and says "
            "how to undo it. A change to an organization default or to the logo "
            "shows one card first, and only an admin can make it. The pack also "
            "reads the agent guidance nearest first, and saves a new version of one "
            "scope after one card. A run loads a "
            "pack only where tool packs are on, so until then this switch has no "
            "effect."
        ),
        "tools": (
            "settings_read",
            "profile_read",
            "settings_set_appearance",
            "settings_set_time_zone",
            "settings_star_app",
            "settings_set_number_system",
            "settings_set_org_appearance",
            "settings_set_logo_style",
            "settings_remove_logo",
            # PAR-14 (task 5117): the deletes of the assistant profile, after one
            # card, dark behind ASSISTANT_PROFILE_CHAT_DELETES_ORGS.
            "profile_delete",
            # SW-31c (task 1531): the agent guidance of Settings, Agents.
            "agent_guidance",
            "set_agent_guidance",
        ),
        "owner": "settings-keeper",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # STU-G1 (ai_studio.md section 6.2): the AI Studio builder tools, for the
    # one assistant to hold in a Studio turn. The owner is `studio-builder`,
    # which is NOT a second assistant. The history of the tools, now in two packs: eight
    # stateless builder tools (G1b added the describe tool, G2 the interview and the plan
    # card), three skill tools (F2d) and three package tools (G1c: save and publish over the
    # A5 routes; A5c-2: delete over the A5c-1 routes, after one card). STB-6a (E13a) added ONE
    # workflow read over the Workflows routes, as the member. No write.
    # WS-67 TS-1b (one_assistant_context.md section 4.2.9, "The Studio split"): the 23 tools
    # are two packs. ``studio`` keeps a core of 10 tools, the build of an app. ``studio-more``
    # holds the other 13, and it follows ``studio`` (tool_packs.FOLLOWS). A Studio turn takes
    # both by its surface. Beside the email pack that is 110 tools (MAX_REQUEST_TOOLS).
    # STB-6b put its writes in studio-workflows.
    # STU-J2b-3a put the approval tools in `studio-approvals` below, a dark pack of the same owner.
    # A run loads a pack only where tool packs are on, and the pack builds nothing for an org that
    # STUDIO_ORGS does not hold.
    "studio": {
        "label": "AI Studio builder",
        "summary": (
            "Build an AI Studio app: draft a manifest from a brief, patch it, "
            "check it, outline it, list the actions it may use, read the live schema, ask the interview, show the plan card, save and publish the app."
        ),
        "description": (
            "A tool pack: the builder tools of AI Studio, for the main "
            "assistant to load in a Studio turn. It holds the tools to draft "
            "an app manifest, patch it, validate it, outline it and list the "
            "actions an app may use. It also holds the tools to ask the interview "
            "and to show the plan card, and to save an app as a draft and publish it. "
            "The tools keep no draft: the chat holds the manifest. A run loads a pack "
            "only where tool packs are on, so until then this switch has no effect."
        ),
        "tools": (
            "studio_describe",
            "studio_draft",
            "studio_interview",
            "studio_list_actions",
            "studio_outline",
            "studio_patch",
            "studio_plan",
            "studio_validate",
            "studio_save",
            "studio_publish",
        ),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-67 TS-1b: the other 13 Studio tools. The same owner, after ``studio``. It follows
    # ``studio`` (tool_packs.FOLLOWS), so it is on wherever ``studio`` is on, and the owner
    # filter (``_tool_injection._PACK_OWNER_FILTERS``) applies to it too: STUDIO_ORGS,
    # ``feature:studio`` and the drop of the three record writes.
    "studio-more": {
        "label": "AI Studio skills, records and workflows",
        "summary": (
            "Save, publish, pause and list your AI Studio skills, delete an app, start from a "
            "ready app, read and change the records of a package, read from another app, and "
            "list and read the organisation's workflows and the steps of a run."
        ),
        "description": (
            "A tool pack: the other tools of AI Studio, for the main assistant "
            "to load in a Studio turn. It holds the skill tools: save, publish, "
            "pause and list the skills of a member. It holds the tools to delete "
            "an app after one card, to keep or restore an app of the member, and "
            "to list the ready apps and make one. Two "
            "read tools list the packages of a member and read the records of an "
            "object. Three write tools add, change and delete a record, and each "
            "asks the member first. One read tool reads from another app through "
            "an action of a package. One read tool lists the workflows of the "
            "organization, reads one, or lists the human steps of one run. A run "
            "loads a pack only where tool packs are on, so until then this switch "
            "has no effect."
        ),
        "tools": (
            "studio_skill_list",
            "studio_skill_save",
            "studio_skill_state",
            "studio_delete_package",
            "studio_template_list",
            "studio_create_from_template",
            "studio_package_get",
            "studio_record_list",
            "studio_record_create",
            "studio_record_update",
            "studio_record_delete",
            "studio_app_read",
            "studio_workflow_read",
        ),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # STU-J2b-3a (task 3090): the four approval tools of the org share, as a dark pack of
    # the studio owner. The studio family is at its room limit (23 tools, STB-6a), so the
    # approval tools live in their own pack. It is NOT in tool_packs.FOLLOWS, so it is off
    # until the owner names it in the pack list of the box. It loads by its own words only, never by the
    # Studio surface, so a Studio turn that also loads the email pack keeps its room.
    # PAR-9b (task 4816): the install for the org or a group joins this dark pack. In studio-more it
    # would go live at the next release, and studio with studio-more is at its room limit.
    # STU-I8b-2 (task 3298): the ask of an admin to connect joins it for the same reason.
    "studio-approvals": {
        "label": "AI Studio approvals",
        "summary": (
            "Ask for the approval of an app version for the organization, list the versions "
            "that wait, approve or reject one, install an app for the organization or a group, "
            "answer an app that asks to run as you, and ask an admin to connect what an app needs."
        ),
        "description": (
            "A tool pack: the approval and install tools of AI Studio, for the main assistant "
            "to load when a turn names an approval or an install for the organization. The "
            "owner of an app asks for the approval of one version. A holder of studio:publish "
            "lists the versions that wait, and approves or rejects one after one card. The "
            "owner installs the app for the organization or a group after one card with its "
            "terms. The owner of an app asks the admins to connect a connection that the app "
            "needs, or withdraws that ask. A run loads a pack only where tool packs are on, so "
            "until then this switch has no effect."
        ),
        "tools": (
            "studio_request_approval",
            "studio_list_approvals",
            "studio_approve",
            "studio_reject",
            "studio_install_package",
            "studio_connection_ask",
        ),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # STB-6b (ai_studio.md E13b): the two workflow writes, publish (or roll back)
    # and live (enable or disable), as the member. The studio pack is full, so
    # they form a small pack of the same owner, after it. It is NOT in
    # tool_packs.FOLLOWS: it ships dark, and it is on only where the tool-pack flag
    # names it (an owner-only line). Fence: test_studio_workflow_write_tools.py.
    # PAR-8a (chat_parity.md section 6.4, rung 5, task 3903): seven more tools of the
    # Workflows app join this pack, so it stays the one dark pack of workflow acts.
    # CH-TEAM-2d-1 (task 6314): the tenth tool moves the level of a channel post step.
    "studio-workflows": {
        "label": "AI Studio workflows",
        "summary": (
            "Run a workflow and read its runs, check it, read the parts of a step, "
            "make, rename, copy or delete it, change its draft with the workflow helper, "
            "manage its code modules, publish it, roll it back, pause it or turn it on again, "
            "or move a step that posts to a team channel to Act and report or back."
        ),
        "description": (
            "A tool pack: the acts of the Workflows app, for the main assistant to "
            "load when a turn asks to test, run, change, publish or pause a workflow. "
            "A real run, a delete, a change of the draft by the workflow helper and a save "
            "of a code module each show one card. A safe test sends nothing and shows no "
            "card. A move of a post step to Act and report "
            "shows one card with the whole post text. A publish, a roll back and a turn "
            "on need the right to publish workflows, and show one card with the "
            "version, the triggers that are on and whether the organization runs "
            "workflows with no person present. A run loads a pack only where tool "
            "packs are on, so until then this switch has no effect."
        ),
        "tools": (
            "studio_workflow_publish",
            "studio_workflow_live",
            "studio_workflow_runs",
            "studio_workflow_check",
            "studio_workflow_catalog",
            "studio_workflow_run",
            "studio_workflow_save",
            "studio_workflow_build",
            "studio_workflow_module",
            "studio_workflow_post_level",
        ),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-TOF TOF-3a F12c: the repair of a skill and its undo, two tools in a
    # small pack of the same owner. The spec placed them in ``studio-more``, but
    # that pack counts against the cap of a request (MAX_REQUEST_TOOLS), and two
    # more tools there drop ``studio-more`` from a Studio turn with email words
    # (test_exact_tool_count.py, D222 decision 13). So, as ``studio-share``, the
    # pack has no surface and is not in FOLLOWS. The pack filter of the owner
    # also drops both tools while the org is off STUDIO_SKILL_REPAIR_ORGS
    # (_tool_injection._drop_studio_repair_unless_open).
    "studio-repair": {
        "label": "AI Studio skill repair",
        "summary": "Fix a skill that failed, with nothing saved until you approve, or undo a version.",
        "description": (
            "A tool pack: the tools that try a fix of a skill of a member on a "
            "failed run, with each change held, and save it after one card. The "
            "undo goes back one version. A run loads a pack only where tool packs "
            "are on, so until then this switch has no effect."
        ),
        "tools": ("studio_skill_repair", "studio_skill_undo"),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # PAR-9 (chat_parity.md section 6.4, rung 8, task 3950): the Custom Apps of
    # the App Workshop. Six tools call the /apps routes as the member
    # (custom_app_tools.py). It has no surface and is NOT in FOLLOWS: only the
    # owner's pack list turns it on. Fence: test_custom_app_tools.py.
    "studio-apps": {
        "label": "AI Studio Custom Apps",
        "summary": (
            "Read the Custom Apps of the App Workshop, change their files and stored data, "
            "rename, copy or pin one, publish it, roll it back, or share it."
        ),
        "description": (
            "A tool pack: the acts of the Custom Apps of the App Workshop, for the main "
            "assistant to load when a turn asks to read, change, publish or share a "
            "Custom App. A publish, a roll back, each share act, a file delete, a "
            "restore and a delete of a stored value show one card. A run loads a pack "
            "only where tool packs are on, so until then this switch has no effect."
        ),
        "tools": (
            "custom_app_read",
            "custom_app_save",
            "custom_app_files",
            "custom_app_publish",
            "custom_app_share",
            "custom_app_data",
        ),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # STU-AF10b-3 (ai_studio.md AF-10b, task 3292): the one tool of the saved views of
    # an app, to list, save, change, share and delete a view as the member. It forms a
    # one-tool pack of the same owner, before studio-share, so the share pack stays the
    # last Studio pack. It has no surface, and it is NOT in tool_packs.FOLLOWS: it ships
    # dark, and only the owner's pack list turns it on. Fence: test_studio_view_tool.py.
    "studio-views": {
        "label": "AI Studio saved views",
        "summary": (
            "List, save, change, share and delete the saved views of a Studio app."
        ),
        "description": (
            "A tool pack: the one tool that manages the saved views of an app, for "
            "the main assistant to load when a turn asks to save, share, change or "
            "delete a view of a Studio app. A share, an unshare, and a change or a "
            "delete of a shared view always show one card. A write of a private view "
            "shows a card only in a chat that read outside mail. A run loads a pack "
            "only where tool packs are on, so until then this switch has no effect."
        ),
        "tools": (
            "studio_view_manage",
        ),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-STU G16a (ai_studio_rows/G16.md, task 4787): the tools that read and
    # change the code files of the draft of an app. G16c-1 (task 4902) adds the
    # check. A pack of the same owner, before studio-share. It has no surface, and
    # it is NOT in tool_packs.FOLLOWS: it ships dark, and only the owner's pack list
    # turns it on. STU-LAND (task 5554): an org on STUDIO_CODE_FIRST_ORGS is the
    # exception (tool_packs.CODE_FIRST_FOLLOWS). The orchestrator also drops each
    # tool of the pack for a member without the code right (J7). Fence:
    # test_studio_code_tools.py.
    "studio-code": {
        "label": "AI Studio code files",
        "summary": (
            "Read and change the TS and TSX code files of the draft of a Studio app."
        ),
        "description": (
            "A tool pack: the three tools that read, change and check the code files of the "
            "draft of an app, for the main assistant to load when a turn asks to write or fix "
            "a custom screen. Only a member with the code right gets them. A save in a "
            "chat that read outside mail shows one card first. A run loads a pack only "
            "where tool packs are on, so until then this switch has no effect."
        ),
        "tools": (
            "studio_files",
            "studio_file_save",
            "studio_check_screen",
        ),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-STU LOOK-4c-1 (specs/studio_layouts.md §11.7, task 5074): the tool that
    # checks the look of the first page of a draft against the look rubric. A
    # pack of the same owner, before studio-share. It has no surface, and it is
    # NOT in tool_packs.FOLLOWS: it ships dark, and only the owner's pack list
    # turns it on. It needs no code right, because a block page holds no code.
    # Fence: test_studio_look_tool.py.
    "studio-look": {
        "label": "AI Studio look check",
        "summary": (
            "Check the look of the first page of a Studio app against the look rubric."
        ),
        "description": (
            "A tool pack: the one tool that checks the look of the first page of the draft "
            "of an app, from the layout report that the browser of the member measured. It "
            "changes nothing. A run loads a pack only where tool packs are on, so until then "
            "this switch has no effect."
        ),
        "tools": (
            "studio_check_look",
        ),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-STU STU-LOGO (task 5588): the tool that makes the logo of an app with the picture tier of
    # the Console. A pack of the same owner, after studio-look and before studio-share. It has no
    # surface, and it is NOT in tool_packs.FOLLOWS: a Studio turn holds no new tool, and the
    # 110-tool budget of the turn stays as measured. Only the owner's pack list turns it on.
    # Fence: test_studio_logo_tool.py.
    "studio-logo": {
        "label": "AI Studio app logo",
        "summary": (
            "Make the logo of a Studio app with the picture service."
        ),
        "description": (
            "A tool pack: the one tool that makes the logo of an app of the member, once, "
            "with the picture tier of the Console. It replaces the old logo, and each picture "
            "is charged. A run loads a pack only where tool packs are on, so until then this "
            "switch has no effect."
        ),
        "tools": (
            "studio_logo",
        ),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-STU STU-ART (task 6546): the tool that makes a graphic of an app with the same picture
    # tier. A dark pack as studio-logo: no surface and NOT in tool_packs.FOLLOWS.
    # Fence: test_studio_art_tool.py.
    "studio-art": {
        "label": "AI Studio app graphics",
        "summary": (
            "Make or remove a graphic of a Studio app."
        ),
        "description": (
            "A tool pack: one tool makes a graphic of an app of the member, such as an icon "
            "or a banner, with the picture tier of the Console, and one removes it after "
            "a card. Each picture is "
            "charged. A run loads a pack only where tool packs are on, so until then this "
            "switch has no effect."
        ),
        "tools": (
            "studio_image",
            "studio_image_delete",
        ),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-STU BRAIN-4a (task 6662): the tool that lists the saved versions of the draft of an
    # app and restores one. A pack of the same owner, after studio-art and before studio-share.
    # It has no surface, and it is NOT in tool_packs.FOLLOWS, because a Studio turn is at its
    # tool cap. Only the owner's pack list turns it on. Fence: test_studio_revision_tool.py.
    # STU-MCP S5 (task 6734): the data backups of an app too. Fence: test_studio_backup_tool.py.
    "studio-history": {
        "label": "AI Studio version history",
        "summary": (
            "List the saved versions or the data backups of a Studio app, restore one, or back up its data."
        ),
        "description": (
            "A tool pack: the tool that lists the saved versions of the draft of an app of the "
            "member and restores one, and the tool that lists, makes, restores and deletes the backups "
            "of its records and files. A restore and a delete always show one card first. Only "
            "the restore of a backup changes the live app. A run loads a pack only where tool packs are on, so until "
            "then this switch has no effect."
        ),
        "tools": (
            "studio_revisions",
            "studio_backups",
        ),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-STU SHARE-3a-3b (task 6701): the tool that lists who can use an app, and shares or
    # unshares it with people. A pack of the same owner, after studio-history and before
    # studio-share. It has no surface, and it is NOT in tool_packs.FOLLOWS: only the owner's
    # pack list turns it on. Fence: test_studio_people_tool.py.
    "studio-people": {
        "label": "AI Studio app sharing",
        "summary": (
            "List who can use a Studio app of the member, share or unshare it with people, or "
            "give or take a role in it."
        ),
        "description": (
            "A tool pack: the one tool that reads who can use an app of the member, and shares "
            "or unshares it with named people of the organization. It also gives or takes a role "
            "in the app, where roles are open. Each change shows one card first, and no message goes out. A run loads a pack only where tool "
            "packs are on, so until then this switch has no effect."
        ),
        "tools": (
            "studio_app_people",
        ),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-STU J7-CHAT (task 5031): the tool of an admin that reads and changes who writes code,
    # and pauses or resumes all code. A pack of the same owner, after studio-people and before
    # studio-share. It has no surface, and it is NOT in tool_packs.FOLLOWS: only the owner's
    # pack list turns it on. Fence: test_studio_code_writers_tool.py.
    "studio-writers": {
        "label": "AI Studio code writers",
        "summary": (
            "Read or change who can write code in AI Studio, or pause and resume all code."
        ),
        "description": (
            "A tool pack: the one tool that lets an admin read and change who can write code in "
            "AI Studio, and pause or resume code for the organization. Each change shows one card "
            "first. A run loads a pack only where tool packs are on, so until then this switch has "
            "no effect."
        ),
        "tools": (
            "studio_code_writers",
        ),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # WS-STU J2d (TOF-4b): the share of a skill with the org is one tool, in a
    # small pack of the same owner. It has no surface, so a plain Studio turn
    # holds no new tool. It is not in FOLLOWS: only the owner's pack list turns it
    # on (tool_packs.packs_on).
    "studio-share": {
        "label": "AI Studio skill share",
        "summary": (
            "Share a skill with the organization, read or end its share, or approve or "
            "reject a skill share that waits for you."
        ),
        "description": (
            "A tool pack: the one tool that shares a skill of a member with the "
            "organization, for the main assistant to load when a turn asks to share a "
            "skill. The owner asks, and a holder of studio:publish approves or rejects "
            "the ask. Each write shows one card first. A run loads a pack only where "
            "tool packs are on, so until then this switch has no effect."
        ),
        "tools": ("studio_skill_share",),
        "owner": "studio-builder",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # PAR-2a (chat_parity.md section 6.3, rung 1, task 3102): the members of the
    # org from the chat. Each tool calls an admin route as the member, and the
    # guard of the route is the only check. The owner never runs as an agent, as
    # studio-builder does. It is NOT in FOLLOWS: only the owner's pack list turns
    # it on (tool_packs.packs_on). Fence: test_org_admin_tools.py.
    # PAR-4a (rung 3, task 3107) adds the groups, the custom roles, the
    # overrides of a member, the removal preview and the name of the org
    # (org_admin_more_tools.py). Fence: test_org_admin_more_tools.py.
    # PAR-4c (rung 3, task 3935) adds the removal and the purge of a member in
    # the same module.
    # PAR-4d (rung 3, task 3936) adds the read of the seats and the assign or
    # release of one seat (org_admin_more_tools.py). Fences:
    # test_org_admin_more_tools.py, test_org_admin_seats_console_stub.py.
    # PAR-6a (rung 3, task 3109): the seven tools of the Integrations app join
    # the same pack (integrations_admin_tools.py). Fence:
    # test_integrations_admin_tools.py.
    "org-admin": {
        "label": "Organization members and Integrations",
        "summary": (
            "Manage the members, the sign-in requests, the groups, the roles, the access "
            "of a member, the seats and the name of the organization, remove or purge a "
            "member, or read, test and disconnect the Integrations, the agent connections "
            "and the MCP servers."
        ),
        "description": (
            "A tool pack: the tools of Organisation and of the Integrations app, for the "
            "main assistant to load when a turn asks about the members or the "
            "Integrations of the organization. Each tool calls the routes as the member, "
            "so a member without the right gets a refusal. Each change shows one card "
            "first. A run loads a pack only where tool packs are on, so until then this "
            "switch has no effect."
        ),
        "tools": (
            "list_members",
            "set_member_roles",
            "set_member_status",
            "answer_access_request",
            "list_org_groups",
            "create_org_group",
            "edit_org_group",
            "delete_org_group",
            "add_org_group_member",
            "remove_org_group_member",
            "list_roles_and_rights",
            "create_org_role",
            "delete_org_role",
            "read_member_access",
            "set_member_overrides",
            "preview_member_removal",
            "rename_org",
            "remove_member",
            "purge_member",
            "read_seats",
            "set_seat",
            "read_integrations",
            "read_agent_access",
            "probe_integration",
            "discover_api_setup",
            "revoke_agent_connection",
            "disconnect_integration",
            "set_mcp_server",
            "set_github_repo_issues",
        ),
        "owner": "org-admin",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # P-5b-1 (chat_parity.md section 6.4, task 3114, owner answer OD4 A of
    # 2026-11-25): four reads of the People app and of the Reach preview. Each
    # tool calls a route as the member, and the route projects each field by
    # the right of the member (D-PC-10). P-5b-5 (task 3946, OD7 A) adds one
    # send: reach_send_brief sends the member's own brief to the member's own
    # WhatsApp, after one card each time. The owner is org-admin, which never
    # runs as an agent. It is NOT in FOLLOWS: only the owner's pack list turns
    # it on (tool_packs.packs_on). Fence: test_people_tools.py.
    # P-5b-2 (task 3943, owner answer OD1 B): five writes of the member's own
    # record, each after one card. No tool sends email.
    # ACC-3c (task 5235): people_my_integrations reads the member's own access
    # to each integration (GET /auth/me/integrations), never a room's access.
    "people": {
        "label": "People directory",
        "summary": (
            "Read the people directory, your own row, the open work of a person and "
            "what Reach would send you now, read which integrations you may use, "
            "change your own row, and send your own brief to your WhatsApp, each "
            "write after one card."
        ),
        "description": (
            "A tool pack: five reads of the People app, of the Reach preview and of the member's "
            "own access to each integration, for the "
            "main assistant to load when a turn asks about the people of the "
            "organization or about the brief. Each tool calls the routes as the member, "
            "so the member sees only the fields that the People app shows to that "
            "member. Five writes change only the member's own record: the profile, the "
            "skills, the credentials and the absences. Each write shows one card first, "
            "and no write changes the email address. One more write changes the work "
            "schedule of the company, for an admin, after one card. One send sends the "
            "member's own brief only to the member's own WhatsApp, and it shows one card "
            "first, each time. A run loads a pack only where tool packs are on, so until "
            "then this switch has no effect."
        ),
        "tools": (
            "people_directory",
            "people_me",
            "people_work",
            "reach_preview",
            "people_my_integrations",
            "update_my_profile",
            "set_my_skills",
            "set_my_credentials",
            "add_my_absence",
            "remove_my_absence",
            "set_work_schedule",
            "reach_send_brief",
        ),
        "owner": "org-admin",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # P-1c (chat_parity.md section 6.4, task 3923, owner answer aa02d28f of
    # 2026-11-23): the one act on a connected calendar. Sync now, and the switch
    # that shows the member's tasks in it. Each act shows one card first. The
    # owner is org-admin, which never runs as an agent (option a, the owner's
    # answer on task 3923 is open). It is NOT in FOLLOWS: only the owner's pack
    # list turns it on (tool_packs.packs_on). Fence:
    # test_calendar_connections_pack.py.
    "calendar-connections": {
        "label": "Calendar connections",
        "summary": (
            "Sync a connected Google or Outlook calendar now, or show or hide your tasks in it."
        ),
        "description": (
            "A tool pack: one act on a connected calendar, for the main assistant to load "
            "when a turn asks to sync Google Calendar or Outlook now, or to show or hide "
            "the member's tasks in it. Each act asks on one card first, and the route "
            "acts as the member. To connect, reconnect or disconnect a calendar, the "
            "member uses Calendar settings. A run loads a pack only where tool packs are "
            "on, so until then this switch has no effect."
        ),
        "tools": (
            "my_tasks_calendar_connection",
        ),
        "owner": "org-admin",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # Task 3963 (chat_parity.md section 6.4, P-4d): six reads of the Notes app,
    # the notes read tools. Each calls GET routes as the member. Each route checks
    # the owner of a meeting or reads the rows of the member only. Task 4271 adds
    # eight reads of one meeting and of the live state. Five reads stay out for
    # their side effects (chat_parity.DEBT). Task 4117 adds four writes of the member's own
    # settings, copilot instructions and glossary, each after one card
    # (notes_write_tools). Task 4345 adds seven writes of one meeting of the
    # member, each after one card (notes_meeting_write_tools). Task 4645 adds
    # the create and the delete of one meeting and the approve and reject of one
    # action item, each after one card (notes_meeting_lifecycle_tools). Task 4727
    # adds one question about one meeting, which the AI answers from the
    # transcript and which spends AI credits, after one card (notes_ai_tools,
    # owner answer 1c674848 of 2026-12-01). The pack
    # follows the example of "people": owned by
    # org-admin, which never runs as an agent, and NOT in FOLLOWS. A run loads it
    # where the owner lists it in the pack list of the box, or where the list is
    # "*" (tool_packs.packs_on). Fences: test_notes_read_tools.py and
    # test_notes_write_tools.py.
    "notes": {
        "label": "Meeting notes",
        "summary": (
            "Read your meetings, their transcripts, notes, actions and agenda, the live "
            "state, the notetaker and your Note Taker setup, and change your settings, "
            "copilot instructions, glossary and own meetings after one card."
        ),
        "description": (
            "A tool pack: fourteen reads of the Notes app, for the main assistant to "
            "load when a turn asks about your meetings, their notes, actions and "
            "agenda, the live meetings, the notetaker or the Note Taker settings. "
            "Each tool calls the routes as the member. Four writes change only your "
            "own Note Taker settings, your copilot instructions and your glossary. "
            "Seven writes change one of your own meetings: the details, the note, the "
            "rough notes, the brief, the agenda, the attendees and the speaker names. "
            "Four writes create or delete one of your own meetings, and approve or "
            "reject one of its action items. An approved item becomes a task in your "
            "own task list. Each write shows one card first. One more tool asks the AI "
            "one question about one of your meetings, and the AI answers from the "
            "transcript. It shows one card first, uses AI credits and changes nothing. "
            "No tool shares a "
            "meeting, sends an action, joins a meeting or starts a bot. A run loads a "
            "pack only "
            "where tool packs are "
            "on, so until then this switch has no effect."
        ),
        "tools": (
            "notes_meetings",
            "notes_meeting",
            "notes_settings",
            "notes_templates",
            "notes_glossary",
            "notes_copilot_instructions",
            "notes_meeting_note",
            "notes_meeting_actions",
            "notes_meeting_agenda",
            "notes_agenda_progress",
            "notes_bot_diagnostics",
            "notes_live_session",
            "notes_live_sessions",
            "notes_bot_status",
            "notes_update_settings",
            "notes_set_copilot_instructions",
            "notes_add_glossary_term",
            "notes_delete_glossary_term",
            "notes_update_meeting",
            "notes_set_meeting_note",
            "notes_set_meeting_scratch",
            "notes_set_meeting_brief",
            "notes_set_meeting_agenda",
            "notes_set_meeting_attendees",
            "notes_name_meeting_speakers",
            "notes_create_meeting",
            "notes_delete_meeting",
            "notes_approve_action",
            "notes_reject_action",
            "notes_ask_meeting",
        ),
        "owner": "org-admin",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # TC-3b (team_chats.md §6, task 6037): the group chats of the company, such as
    # a WhatsApp group. Five reads and one save to the chat, each through a route that asks the one read
    # rule (D271). The owner is org-admin, which never runs as an agent. It is
    # hidden for an org off TEAM_CHATS_ORGS (tool_packs.hidden_packs). Fences:
    # test_team_chats_pack.py and test_team_chats_pack_r8.py.
    "team-chats": {
        "label": "Team chats",
        "summary": (
            "Read and search the group chats of the company, such as a WhatsApp group, that "
            "the member may read."
        ),
        "description": (
            "A tool pack: the group chats of the company, for the main assistant to load "
            "when a turn asks what people said, promised, asked or decided in a group. "
            "Five tools read, and one saves files of a group to the chat. Each member "
            "reads only the groups that an admin named the member for. A run loads a pack only where tool packs are "
            "on, so until then this switch has no effect."
        ),
        "tools": (
            "list_team_chats",
            "search_team_chats",
            "read_team_chat",
            "team_chats_day",
            "open_team_chat_file",
            "save_team_chat_files",
        ),
        "owner": "org-admin",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # PAR-11 part a (chat_parity.md wave P-7, task 4012): the chat list of the
    # member. List, rename, archive, restore, delete and move a chat, and make a
    # topic. A delete always shows one card. The owner is org-admin, which never
    # runs as an agent. It is NOT in FOLLOWS: only the owner's pack list turns it
    # on (tool_packs.packs_on). Fence: test_chat_thread_tools.py.
    # PAR-11 part b (task 4013): eight tools of who is in a chat join the same
    # pack (chat_room_tools.py). Each write shows one card. Fence:
    # test_chat_room_tools.py.
    "chat-threads": {
        "label": "Chat list",
        "summary": (
            "List your chats and topics, rename, archive, restore, delete or move a chat, "
            "make a topic, and see or change who is in a chat."
        ),
        "description": (
            "A tool pack: the chat list of the member, for the main assistant to load when "
            "a turn asks to list, rename, archive, restore, delete or move a chat, to "
            "make a topic, or to see or change who is in a chat. A delete and each change "
            "of who is in a chat always show one card, and the route acts as the member. "
            "A run loads a pack only where tool packs are on, so until then this switch "
            "has no effect."
        ),
        "tools": (
            "list_chats",
            "edit_chat",
            "delete_chat",
            "chat_room",
            "share_directory",
            "share_chat",
            "change_chat_role",
            "remove_from_chat",
            "set_chat_history",
            "add_chat_agent",
            "remove_chat_agent",
        ),
        "owner": "org-admin",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # PAR-11 part c (chat_parity.md wave P-7, task 4014): the files of this chat.
    # List the files and the history of a file, save the text of a file, move an
    # upload into Agent Data, and delete a file. Each write ALWAYS shows one card.
    # The owner is org-admin, which never runs as an agent. It is NOT in FOLLOWS:
    # only the owner's pack list turns it on (tool_packs.packs_on). Fence:
    # test_chat_workspace_tools.py.
    "chat-files": {
        "label": "Chat files",
        "summary": (
            "List the files of this chat and the history of a file, save the text of a "
            "file, move an upload into Agent Data, or delete a file."
        ),
        "description": (
            "A tool pack: the files of this chat, for the main assistant to load when a "
            "turn asks to list, read the history of, save, move into Agent Data or delete "
            "a file of the chat. Each write shows one card, and the routes act as the "
            "member. A run loads a pack only where tool packs are on, so until then this "
            "switch has no effect."
        ),
        "tools": (
            "list_chat_files",
            "edit_chat_file",
            "promote_chat_file",
            "delete_chat_file",
        ),
        "owner": "org-admin",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # Task 3970 (chat_parity.md wave P-6, PAR-10 part a): the Agent Registry
    # and its office view, the agent registry tools. Each calls the route of
    # the UI as the member, so the gate of each route decides. Six tools read.
    # One gives an agent a character of the avatar library. PAR-10b-1 (task
    # 4018) adds two writes: the skill switches and the display name. The pack follows
    # the example of "notes": owned by org-admin, which never runs as an
    # agent, and NOT in FOLLOWS. A run loads it where the owner lists it in the
    # pack list of the box, or where the list is "*" (tool_packs.packs_on).
    # Fence: test_agent_registry_read_tools.py.
    "agent-registry": {
        "label": "Agent Registry",
        "summary": (
            "Read the agents, their skill switches, an agent repository's config, the "
            "self-mutation queue, the office roster, the AI cost, the activity, the run "
            "history and the agent machines with their room, and give an agent an avatar, "
            "turn its skill families off or on, set its display name, register, pull or "
            "remove an agent, or reject, clear, delete or dismiss a commit of the "
            "self-mutation queue."
        ),
        "description": (
            "A tool pack: the Agent Registry and its office view, for the main assistant "
            "to load when a turn asks about the agents of the organization. Each tool "
            "calls the routes as the member. The tools change the skills, the display "
            "name and the avatar of an agent, and register, pull or remove an agent, each "
            "on one card. One tool sets a machine aside, on one card. They reject, clear for a new try, delete or dismiss a row of "
            "the self-mutation queue, each on one card. No tool approves a commit or reads "
            "a diff. A run loads a pack only where tool packs are on, "
            "so until then this switch has no effect."
        ),
        "tools": (
            "agent_registry_list",
            "agent_registry_skills",
            "agent_registry_config",
            "agent_registry_mutations",
            "agent_registry_office",
            "agent_registry_runs",
            "agent_registry_machines",
            "agent_registry_set_avatar",
            "agent_registry_set_skills",
            "agent_registry_rename",
            "agent_registry_set_machine_in_use",
            "agent_registry_register",
            "agent_registry_pull",
            "agent_registry_remove",
            "agent_registry_reject_mutation",
            "agent_registry_remutate",
            "agent_registry_delete_mutation",
            "agent_registry_dismiss_mutation",
        ),
        "owner": "org-admin",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # CRX-1b (task 2734): the tools of the modules that a company makes. A dark pack:
    # no surface, not in FOLLOWS. ``tool_packs.packs_on`` adds it only for an org on
    # CRM_MODULES_ORGS that already has ``crm-records``, so a company off the flag gets
    # no tool, no pack and no words.
    "crm-modules": {
        "label": "CRM modules",
        "summary": (
            "The modules that a company makes in the CRM: make a module, also from "
            "a web form, and add a record to one."
        ),
        "description": (
            "A tool pack: the CRM Assistant's three tools for the modules of the "
            "company. One makes a module, with its stages and fields. One makes a "
            "module from the questions of a web form. One adds a record to a module. "
            "Each one asks the member first. A run loads a pack only where tool packs "
            "are on, and this one only for a company on the modules switch."
        ),
        "tools": (
            "crm_add_module_record",
            "crm_create_module",
            "crm_module_from_form",
        ),
        "owner": "crm-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # CRX 4f (task 6059): the one tool of the funnel of drop-offs. A dark pack, as
    # ``crm-modules`` is: no surface, and it follows ``crm-records`` (FOLLOWS). ``tool_packs.packs_on`` adds it only for an org
    # on CRM_FUNNEL_ORGS that already has ``crm-records``.
    "crm-funnel": {
        "label": "CRM funnel",
        "summary": "Where leads and deals drop off in the CRM, step by step.",
        "description": (
            "A tool pack: the CRM Assistant's one tool for the funnel. It reads one "
            "pipeline, or the leads chained into their deals, for a date range, a lead "
            "source and an owner. It gives each step with its count and its drop. It "
            "changes nothing. A run loads a pack only where tool packs are on, and this "
            "one only for a company on the funnel switch."
        ),
        "tools": ("crm_funnel",),
        "owner": "crm-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # CRM-FORMS WF-3c (task 6092): the two tools of the draft of a live web form. A dark
    # pack, as ``crm-funnel`` is: no surface, and it follows ``crm-records`` (FOLLOWS).
    # ``tool_packs.packs_on`` adds it only for an org on CRM_FORM_DRAFT_ORGS and
    # CRM_FORMS_ORGS that already has ``crm-records``.
    "crm-form-drafts": {
        "label": "CRM web form changes",
        "summary": "Publish the saved changes of a live web form, or go back to an old version.",
        "description": (
            "A tool pack: the CRM Assistant's two tools for the changes of a live web "
            "form. One publishes the changes that wait, and one brings an old version "
            "back as changes that wait. Each one asks the member first. A run loads a "
            "pack only where tool packs are on, and this one only for a company on the "
            "form draft switch."
        ),
        "tools": (
            "crm_publish_form_changes",
            "crm_restore_form",
        ),
        "owner": "crm-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # CRX 10f-1 (task 6199): the four tools of the products and their prices. A dark pack,
    # as ``crm-funnel`` is: no surface, and it follows ``crm-records`` (FOLLOWS).
    # ``tool_packs.packs_on`` adds it only for an org on CRM_PRICES_ORGS and
    # CRM_PRODUCTS_ORGS that already has ``crm-records``.
    "crm-prices": {
        "label": "CRM prices",
        "summary": "Read the catalog products, and read, add or change their prices.",
        "description": (
            "A tool pack: the CRM Assistant's four tools for the catalog products and "
            "their prices. Two read the products and the prices of one. One adds a "
            "price, and one changes a price that has not started. Each write asks the "
            "member first. A run loads a pack only where tool packs are on, and this "
            "one only for a company on the prices switch."
        ),
        "tools": (
            "crm_add_price",
            "crm_change_price",
            "crm_list_prices",
            "crm_list_products",
        ),
        "owner": "crm-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # CRX 10g-4 (task 7297): the two tools of the quotes of a deal. A dark pack, as
    # ``crm-prices`` is: no surface, and it follows ``crm-records`` (FOLLOWS).
    # ``tool_packs.packs_on`` adds it only for an org on CRM_QUOTES_ORGS, CRM_PRICES_ORGS
    # and CRM_PRODUCTS_ORGS that already has ``crm-records``.
    "crm-quotes": {
        "label": "CRM quotes",
        "summary": "See or make the quotes of a deal, and set the GST rate of a product.",
        "description": (
            "A tool pack: the CRM Assistant's three tools for the quotes of a deal. One "
            "reads them. One makes a draft from products and quantities, with the "
            "prices of the CRM. One sets the GST rate and the HSN code of a product. "
            "Each write asks the member first. A run loads a pack only "
            "where tool packs are on, and this one only for a company on the quotes "
            "switch."
        ),
        "tools": (
            "crm_deal_quotes",
            "crm_make_quote",
            "crm_set_product_tax",
        ),
        "owner": "crm-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # RSA-2a (task 4564, one_assistant_context.md §10.7): the tools of the CRM assistant
    # that no other pack holds. Four dark packs: ``tool_packs.packs_on`` adds them only for
    # an org on SPECIALISTS_RETIRED_ORGS that already has ``crm-records``. Fence:
    # test_crm_setup_packs.py.
    "crm-setup": {
        "label": "CRM set-up",
        "summary": (
            "The set-up of the CRM: stages, lost reasons, the fields of a form, business "
            "rules and settings."
        ),
        "description": (
            "A tool pack: the CRM Assistant's own tools for the set-up of the CRM. It holds "
            "the tools to set up the pipelines, to change the stages and the lost reasons, to "
            "change the fields of a record form, and to read and change the business rules. "
            "Each write asks the member first, and most need a CRM admin. A run loads a pack "
            "only where tool packs are on, and this one only for a company whose chat has no "
            "CRM Assistant."
        ),
        "tools": (
            "crm_apply_setup",
            "crm_conversion_mapping",
            "crm_delete_field_section",
            "crm_delete_lost_reason",
            "crm_delete_rule",
            "crm_delete_status",
            "crm_edit_field",
            "crm_edit_field_section",
            "crm_edit_lost_reason",
            "crm_edit_rule",
            "crm_edit_status",
            "crm_field_layout",
            "crm_list_rules",
            "crm_map_conversion_field",
            "crm_order_fields",
            "crm_order_statuses",
            "crm_retire_field",
            "crm_settings",
        ),
        "owner": "crm-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    "crm-mapping": {
        "label": "CRM field map",
        "summary": (
            "The map of the Zoho fields, the AI analysis, the mapping plans and the set-up "
            "questions of a CRM that mirrors Zoho."
        ),
        "description": (
            "A tool pack: the CRM Assistant's own tools for a CRM that mirrors Zoho. It holds "
            "the tools to read and change the field map, the mapping plans and the AI "
            "analysis, and to answer the set-up questions. Each write asks the member first. "
            "A run loads a pack only where tool packs are on, and this one only for a company "
            "whose chat has no CRM Assistant."
        ),
        "tools": (
            "crm_accept_best_guesses",
            "crm_analysis_status",
            "crm_answer_setup_question",
            "crm_approve_mapping_plan",
            "crm_change_setup_answer",
            "crm_check_question_sum",
            "crm_clear_my_question_pick",
            "crm_decide_suggestion",
            "crm_dismiss_question",
            "crm_draft_mapping_plan",
            "crm_edit_field_rule",
            "crm_field_map",
            "crm_list_mapping_plans",
            "crm_list_questions",
            "crm_mapping_suggestions",
            "crm_my_question_picks",
            "crm_preview_suggestion",
            "crm_rerun_analysis",
            "crm_restore_mapping_plan",
            "crm_undo_dismissal",
        ),
        "owner": "crm-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    "crm-sync": {
        "label": "CRM Zoho sync",
        "summary": (
            branded("The Zoho connection of the CRM, its sync, and the move from Zoho to the CRM of "
                    "Metorite.")
        ),
        "description": (
            "A tool pack: the CRM Assistant's own tools for the Zoho sync. Five read the "
            "connection, the last run, its health and the move away from Zoho. One starts a "
            "sync, and one turns the sync of a module on or off. Each write asks the member "
            "first. A run loads a pack only where tool packs are on, and this one only for a "
            "company whose chat has no CRM Assistant."
        ),
        "tools": (
            "crm_cutover_preview",
            "crm_cutover_status",
            "crm_set_module_sync",
            "crm_sync_health",
            "crm_sync_now",
            "crm_sync_status",
            "crm_zoho_connection",
        ),
        "owner": "crm-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    "crm-more": {
        "label": "CRM views and records",
        "summary": (
            "The saved views, the weekly digests, a record delete, the contacts of a deal and "
            "the records of a module."
        ),
        "description": (
            "A tool pack: the CRM Assistant's other tools. It holds the saved views of a CRM "
            "list, the weekly digests, the delete of a record, the contacts of a deal, the "
            "change of a module record, the record counts and the names of the record types. "
            "Each write asks the member first. A run loads a pack only where tool packs are "
            "on, and this one only for a company whose chat has no CRM Assistant."
        ),
        "tools": (
            "crm_add_deal_contact",
            "crm_delete_record",
            "crm_delete_view",
            "crm_edit_view",
            "crm_list_digests",
            "crm_list_views",
            "crm_module_timeline",
            "crm_record_counts",
            "crm_remove_deal_contact",
            "crm_rename_records",
            "crm_update_module_record",
        ),
        "owner": "crm-assistant",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # STU-MAPS MAPS-1b-i (task 6256): the map card of the chat, one tool. The owner is
    # org-admin, which never runs as an agent. It is hidden for an org off MAPS_ORGS
    # (tool_packs.hidden_packs). Fences: test_map_tools.py, test_maps_pack_dark.py and
    # test_map_pack_words.py.
    "maps": {
        "label": "Maps",
        "summary": "Show places on a map in the chat: CRM records as pins, figures by region, or a road route.",
        "description": (
            "A tool pack: the map card of the chat, for the main assistant to load when a "
            "turn asks where things are, or for figures by state or by country. The one tool "
            "reads the places of CRM records as the member and changes nothing. A run loads "
            "a pack only where tool packs are on, and this one only for a company on the "
            "maps switch."
        ),
        "tools": ("show_map", "map_route", "map_place"),
        "owner": "org-admin",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # TC-WA-3b (team_chats.md §7.12.7, task 6231): the groups of the connected WhatsApp
    # number, for an admin. One read, and two writes that each show one card. The owner is
    # org-admin, which never runs as an agent. It is hidden for an org off
    # TEAM_CHATS_CONNECT_ORGS (tool_packs.hidden_packs), and it is NOT in FOLLOWS, so only the
    # pack list of the owner turns it on. Fence: test_whatsapp_group_tools.py.
    "whatsapp-groups": {
        "label": "WhatsApp groups",
        "summary": (
            "For an admin: list the groups of the connected WhatsApp number, and link or "
            "unlink one."
        ),
        "description": (
            "A tool pack: the groups of the company's connected WhatsApp number, for the main "
            "assistant to load when an admin asks to link or unlink a group. A link names the "
            "people who read the group. Each change shows one card first, and the route "
            "checks the admin right. It never connects a number and never shows a QR code. A "
            "run loads a pack only where tool packs are on, and this one only for a company "
            "on the Connect WhatsApp switch."
        ),
        "tools": ("whatsapp_groups", "link_whatsapp_group", "unlink_whatsapp_group"),
        "owner": "org-admin",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
    # FO-71b (whatsapp_assistant_channel.md §19.3, task 6764): what Mira answers in a linked
    # group, for an admin. Two reads, and three writes that each show one card. A pack of its
    # own, so that it is hidden for an org off TEAM_CHATS_REPLY_ORGS (tool_packs.hidden_packs)
    # while whatsapp-groups is live. Fence: test_whatsapp_answer_tools.py.
    "whatsapp-answers": {
        "label": "Mira in WhatsApp groups",
        "summary": (
            "For an admin: let Mira answer in a linked WhatsApp group, pause her, choose what "
            "she may share there, and say who each person is."
        ),
        "description": (
            "A tool pack: what Mira answers in a linked WhatsApp group, for the main assistant "
            "to load when an admin asks for it. The admin turns the answers on or off, picks "
            "what she may share, pauses them, and says who each person of a group is. Each "
            "change shows one card first, and the route checks the admin right. A run loads a "
            "pack only where tool packs are on, and this one only for a company on the switch "
            "of the answers."
        ),
        "tools": ("whatsapp_answers", "set_whatsapp_answers", "pause_whatsapp_answers",
                  "whatsapp_people", "say_who_is"),
        "owner": "org-admin",
        "core": False,
        "scope_governed": True,
        "dynamic": False,
    },
}


# ---------------------------------------------------------------------------
# The named default profile (WS-23 S3 — prepared, NOT active)
# ---------------------------------------------------------------------------
# The GENERAL skill set an agent without a ``config.json: tool_scope`` receives
# WHEN the owner-gated fail-closed flip is ON (``SKILLS_FAIL_CLOSED`` in
# ``orchestrator._tool_injection`` — ships OFF; flipping it is an OWNER
# decision, work_plan.md §6). Membership is evidence-based, from the WS-23
# scope-out (specs/skills_scope_out.md):
#
# * ``core``      — the guaranteed floor; automatic, listed for completeness.
# * ``memory``    — the one toggleable family that is genuinely general: 5 of
#   the 6 registered agents declare memory tools in their tool_scope, and the
#   orchestrator/email-assistant prompts instruct calling them; cross-session
#   personalisation is platform-wide behaviour, not a specialty.
# * ``workflows`` — injected scope-independently by design (spec §2 decision
#   note: org-governed automations offered to every agent); listed so the
#   profile documents the real default surface.
# * ``apps``      — dynamic, governed by app_grants (its own surface), never
#   by profiles; listed so "what does a default agent get" reads complete.
# * ``crm``       — the CRM read tools (WS-53 CRM-C7). Owner decision D2,
#   2026-10-13: "ensure the data is available for any agent". The gateway
#   (kill switch, ``feature:crm``, the access rule) is the only gate.
#
# Deliberately EXCLUDED (specialised — per-agent tool_scope/toggle only):
# ``history`` (only the orchestrator declares query_history) and ``coding``
# extras (only apis-config declares install_dependency; nobody declares the
# GitHub search pair). A tool pack (WS-67 OA-7a) never joins the profile: its
# tools are its owner's, and injection never offers them.

DEFAULT_PROFILE: tuple[str, ...] = ("core", "memory", "crm", "workflows", "apps")


def default_profile_tools() -> frozenset[str]:
    """Static tool names of the DEFAULT_PROFILE families.

    What the fail-closed resolve unions with the core floor for an unscoped
    agent. Dynamic families (``apps``) contribute nothing here — grants are
    appended at their own site; the ``workflows`` trio is likewise appended
    per-agent after scope filtering, so listing it here is documentation, not
    the mechanism that injects it.
    """
    return frozenset(
        name
        for slug in DEFAULT_PROFILE
        for name in SKILL_FAMILIES[slug]["tools"]
    )


# ---------------------------------------------------------------------------
# Pure lookups
# ---------------------------------------------------------------------------

def family_of(tool_name: str) -> str | None:
    """Family slug a statically-registered tool belongs to (or None)."""
    for slug, fam in SKILL_FAMILIES.items():
        if tool_name in fam["tools"]:
            return slug
    return None


def all_registered_tool_names() -> frozenset[str]:
    """Every statically-declared tool name across all families, packs too.

    The answer to "is this name in any family?". For the names that
    injection can offer, read :func:`injected_tool_names`.
    """
    return frozenset(
        name for fam in SKILL_FAMILIES.values() for name in fam["tools"]
    )


def is_pack(slug: str) -> bool:
    """True when family *slug* is a tool pack: it names an ``owner`` (OA-7a)."""
    fam = SKILL_FAMILIES.get(slug)
    return bool(fam and fam.get("owner"))


def pack_slugs() -> tuple[str, ...]:
    """The slug of each tool pack, in registry order."""
    return tuple(slug for slug in SKILL_FAMILIES if is_pack(slug))


def injected_families() -> dict[str, dict[str, Any]]:
    """The families that injection offers: every family that is not a pack.

    The ONE view for each consumer that speaks about injected tools: the
    scope resolve in ``orchestrator._tool_injection``, the skill index, the
    per-agent matrix and the catalog total. With no pack in the registry it
    equals ``SKILL_FAMILIES``, so each of them stays byte-identical.
    """
    return {
        slug: fam for slug, fam in SKILL_FAMILIES.items() if not is_pack(slug)
    }


def injected_tool_names() -> frozenset[str]:
    """Every static tool name that injection can offer (no pack tool)."""
    return frozenset(
        name for fam in injected_families().values() for name in fam["tools"]
    )


def registry_content_hash() -> str:
    """Deterministic registry-content hash (the token-cost cache key)."""
    canon = json.dumps(
        {slug: {**fam, "tools": list(fam["tools"])}
         for slug, fam in SKILL_FAMILIES.items()},
        sort_keys=True, ensure_ascii=True,
    )
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Token-cost measurement (measured, not estimated — spec §3)
# ---------------------------------------------------------------------------

def tool_json_schema(fn: Any) -> dict[str, Any]:
    """Derive the OpenAI-style function schema an LLM runtime would see.

    Both runtimes build their tool schema from the callable's signature +
    docstring, so rendering the same shape here prices what the model context
    actually pays per tool.

    A MAF ``FunctionTool`` already holds the schema that MAF sends, so it is
    priced by that schema. Its signature and docstring are the ones of the
    ``FunctionTool`` class, which the model never sees. The MCP tools of a run
    are such objects (WS-8c item 24, ``orchestrator._maf_mcp``).
    """
    spec = _maf_function_schema(fn)
    if spec is not None:
        return spec
    name = getattr(fn, "__name__", None) or getattr(fn, "name", str(fn))
    doc = inspect.getdoc(fn) or ""
    props: dict[str, Any] = {}
    required: list[str] = []
    hidden = _hidden_params(fn)
    try:
        sig = inspect.signature(fn)
        for pname, param in sig.parameters.items():
            if pname in ("self", "cls") or pname in hidden or param.kind in (
                inspect.Parameter.VAR_POSITIONAL,
                inspect.Parameter.VAR_KEYWORD,
            ):
                continue
            props[pname] = {"type": _schema_type(param.annotation)}
            if param.default is inspect.Parameter.empty:
                required.append(pname)
    except (TypeError, ValueError):
        pass
    return {
        "type": "function",
        "function": {
            "name": str(name),
            "description": doc,
            "parameters": {
                "type": "object",
                "properties": props,
                "required": required,
            },
        },
    }


def _maf_function_schema(fn: Any) -> dict[str, Any] | None:
    """The schema of a MAF ``FunctionTool``, as MAF sends it, or None."""
    try:
        from agent_framework import FunctionTool
    except ImportError:  # pragma: no cover — MAF is a dependency
        return None
    if not isinstance(fn, FunctionTool):
        return None
    try:
        spec = fn.to_json_schema_spec()
    except Exception:  # a pricing helper, never a failure
        return None
    return spec if isinstance(spec, dict) else None


def _hidden_params(fn: Any) -> frozenset[str]:
    """The parameters the runtime keeps OUT of the schema the model reads.

    A removed tool argument stays in the signature as ``SkipJsonSchema[...]``
    so the tool can refuse a stale call by name (H-196). Pydantic, and so the
    agent framework, drops it from the JSON schema. This price follows.
    """
    try:
        hints = typing.get_type_hints(fn, include_extras=True)
    except Exception:  # a pricing helper, never a failure
        return frozenset()
    return frozenset(
        name
        for name, hint in hints.items()
        if typing.get_origin(hint) is typing.Annotated
        and any(type(m).__name__ == "SkipJsonSchema" for m in typing.get_args(hint)[1:])
    )


def _schema_type(annotation: Any) -> str:
    txt = str(annotation)
    if annotation is inspect.Parameter.empty:
        return "string"
    if "int" in txt:
        return "integer"
    if "float" in txt:
        return "number"
    if "bool" in txt:
        return "boolean"
    if "list" in txt or "List" in txt:
        return "array"
    if "dict" in txt or "Dict" in txt:
        return "object"
    return "string"


# In-process cost cache: (family slug | "__total__", registry hash) → tokens.
# NOTE: the key deliberately does NOT include the injected dependencies — in a
# gateway process they are process-stable. Tests that swap fakes in must call
# :func:`clear_cost_cache` first.
_COST_CACHE: dict[tuple[str, str], int] = {}


def clear_cost_cache() -> None:
    """Reset the in-process token-cost cache (tests / registry hot-reload)."""
    _COST_CACHE.clear()


def _schema_tokens(
    names: tuple[str, ...] | frozenset[str],
    tools_by_name: Mapping[str, Any],
    count_tokens: Callable[[str], int],
) -> int:
    total = 0
    for n in sorted(names):
        fn = tools_by_name.get(n)
        if fn is not None:
            total += count_tokens(json.dumps(tool_json_schema(fn)))
    return total


def build_catalog(
    *,
    tools_by_name: Mapping[str, Any],
    addendum_for_scope: Callable[[frozenset[str] | None], str],
    count_tokens: Callable[[str], int],
    core_tool_names: frozenset[str],
) -> dict[str, Any]:
    """The full catalog with per-family MEASURED token cost.

    Cost per family = the marginal system-prompt addendum the family adds on
    top of the core floor (rendered with the real addendum builder) + the JSON
    schemas of its tools, counted with the injected tokenizer (the same one
    ``assemble_run_context`` uses). Cached per (family, registry-content hash)
    in-process.

    Dependencies are parameters so this package never imports the orchestrator
    (the gateway route composes the real ones; tests inject fakes).

    A tool pack (WS-67 OA-7a) is priced as a turn that loads it pays: its
    rules block (``acb_skills.tool_packs``) plus the schemas of its owner's
    tools. The caller puts the owner's tools in *tools_by_name*; injection
    never offers them, so a name that is absent prices nothing. A pack is not
    in ``total_injected_tokens``, because no run is injected with it.
    """
    rhash = registry_content_hash()
    core_floor = frozenset(core_tool_names)
    baseline_key = ("__core_addendum__", rhash)
    if baseline_key not in _COST_CACHE:
        _COST_CACHE[baseline_key] = count_tokens(
            addendum_for_scope(core_floor)
        )
    baseline = _COST_CACHE[baseline_key]

    families: list[dict[str, Any]] = []
    for slug, fam in SKILL_FAMILIES.items():
        key = (slug, rhash)
        if key not in _COST_CACHE:
            if fam.get("dynamic"):
                cost = 0
            elif is_pack(slug):
                # No addendum section names a pack tool, so the addendum
                # delta is not what a pack costs. Its rules block is.
                from acb_skills.tool_packs import rules_for

                cost = count_tokens(rules_for(slug)) + _schema_tokens(
                    fam["tools"], tools_by_name, count_tokens,
                )
            elif fam.get("core"):
                cost = baseline + _schema_tokens(
                    fam["tools"], tools_by_name, count_tokens,
                )
            else:
                with_fam = count_tokens(
                    addendum_for_scope(core_floor | frozenset(fam["tools"]))
                )
                cost = max(0, with_fam - baseline) + _schema_tokens(
                    fam["tools"], tools_by_name, count_tokens,
                )
            _COST_CACHE[key] = cost
        families.append({
            "slug": slug,
            "label": fam["label"],
            "description": fam["description"],
            "tools": list(fam["tools"]),
            "tool_count": len(fam["tools"]),
            "core": bool(fam.get("core")),
            "scope_governed": bool(fam.get("scope_governed")),
            "dynamic": bool(fam.get("dynamic")),
            **({"tool_pattern": fam["tool_pattern"]}
               if "tool_pattern" in fam else {}),
            # WS-67 OA-7a: the agent whose own tools a pack holds.
            **({"owner": fam["owner"]} if is_pack(slug) else {}),
            "token_cost": _COST_CACHE[key],
        })

    total_key = ("__total__", rhash)
    if total_key not in _COST_CACHE:
        # The WS-12 baseline: the full unscoped addendum + every static
        # schema that injection offers (no pack tool, WS-67 OA-7a).
        _COST_CACHE[total_key] = count_tokens(
            addendum_for_scope(None)
        ) + _schema_tokens(
            injected_tool_names(), tools_by_name, count_tokens,
        )
    return {
        "registry_hash": rhash,
        "families": families,
        "total_injected_tokens": _COST_CACHE[total_key],
    }


def families_for_scope(
    tool_scope: list[str] | None,
    *,
    resolved_scope: frozenset[str] | None,
) -> list[str]:
    """Which family slugs an agent's resolved injected scope intersects.

    ``resolved_scope`` is what ``_resolve_injected_scope`` returned (already
    core-floor-unioned); ``None`` means the agent declares no ``tool_scope``
    and — injection being fail-open today (spec rule 3) — receives every
    family. Families that are not scope-governed (core floor, workflows,
    apps) are always present.

    A tool pack is never in the list (WS-67 OA-7a): no agent is injected
    with one. Its owner holds the tools as own tools, which this matrix of
    injected families does not show.
    """
    del tool_scope  # reserved for S2 (declared-vs-effective display)
    out: list[str] = []
    for slug, fam in injected_families().items():
        if not fam.get("scope_governed") or resolved_scope is None or resolved_scope & frozenset(fam["tools"]):
            out.append(slug)
    return out
