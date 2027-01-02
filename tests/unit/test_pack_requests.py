"""MT-1228: how a member asks for each pack tool, and the pack that it loads.

The reminder bug was one case of a class. A tool sat in a pack whose words did
not match the plain way a member asks for it, so the model never held the tool
and used a worse one. This table holds, for EVERY tool of EVERY pack, one or
more plain requests. The test runs the real pack choice (:func:`tp.choose`, the
function that the executor calls) on each request in a chat with no app
surface, and asserts that a chosen pack holds the tool.

The ratchet: a new pack tool has no row, so
:func:`test_every_pack_tool_has_a_request` fails until someone writes how a
member asks for it. The controls keep the packs of ordinary turns.

Run: ``uv run pytest tests/unit/test_pack_requests.py -q``.
"""
from __future__ import annotations

import pytest
from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp

from tests.unit.test_tool_packs_choice import EVERY, MEMBER, ORG, SESSION

#: The base of the real run, in tools (the staging shape of OA-8e).
BASE = 56

REQUESTS: dict[str, tuple[str, ...]] = {
    # -- email --
    "bulk_manage_inbox": ("archive all the newsletters in my inbox",),
    "cancel_scheduled_send": ("cancel the scheduled email to Ravi",),
    "compose_reply": ("write a reply to Ravi's email",),
    "create_label": ("create an email label called Invoices",),
    "digest": ("give me my email digest",),
    "draft_reply": ("draft a reply to the email from Ravi",),
    "edit_draft": ("edit my email draft to Ravi",),
    "find_contact": ("find Ravi's email address",),
    "find_follow_ups": ("which emails am I waiting on a reply for?",),
    "find_priority": ("what are my priority emails?",),
    "forward_email": ("forward that email to Anita",),
    "get_account_overview": ("show an overview of my mailbox",),
    "list_accounts": ("which mailboxes are connected?",),
    "list_artifacts": ("list the files from my emails",),
    "list_labels": ("list my email labels",),
    "list_scheduled_sends": ("show my scheduled emails",),
    "manage_inbox": ("archive this email",),
    "mark_thread_done": ("mark this email thread as done",),
    "narrow_and_read": ("read the latest email from Ravi",),
    "present_email_groups": ("group my emails by sender",),
    "query_inbox": ("search my inbox for the invoice",),
    "query_insights": ("how many emails did I get this week?",),
    "read_email": ("open the email from Ravi",),
    "read_email_attachment": ("read the attachment in that email",),
    "read_thread": ("read the whole email thread",),
    "reclassify_reply_zero": ("re-check which emails need a reply",),
    "schedule_send": ("send this email tomorrow at 9",),
    "send_draft": ("send the email draft",),
    "send_email": ("send an email to Ravi about the quote",),
    "snooze_email": ("snooze this email until Monday",),
    "sync_account": ("sync my mailbox",),
    # -- email-setup --
    "apply_settings_to_mailboxes": ("apply these email rules to all my mailboxes",),
    "auto_categorize_inbox": ("auto-categorize my inbox",),
    "categorize_senders": ("categorize senders in my inbox",),
    "copy_rules": ("copy my email rules to the other mailbox",),
    "create_rule": ("create an email rule to label invoices",),
    "create_rules_from_prompt": ("set up email rules from this description",),
    "delete_knowledge": ("delete the email knowledge entry about pricing",),
    "delete_rule": ("delete my email rule for invoices",),
    "forget_pattern": ("forget the learned email rule pattern",),
    "generate_writing_style": ("learn my writing style from my sent emails",),
    "get_rules_and_settings": ("show the estimate of mail to import older mail in my mailbox",
                               "show my email rules",),
    "install_default_rules": ("install the default email rules",),
    "learn_rule_pattern": ("learn an email rule from this",),
    "list_knowledge": ("list the email knowledge you saved",),
    "list_patterns": ("list the learned patterns for my email rules",),
    "list_rule_history": ("show the email rule history",),
    "list_senders": ("list the senders in my inbox",),
    "resolve_execution": ("approve the pending email rule action",),
    "rule_guidance": ("how should I write an email rule for newsletters?",),
    "run_rules": ("run my email rules on the inbox",),
    "save_knowledge": ("save to the email knowledge: our refund window is 30 days",),
    "set_sender_status": ("mark this sender as a newsletter in my inbox",),
    "test_rule_match": ("test if this email rule matches the email",),
    "unsubscribe_sender": ("unsubscribe me from this sender",),
    # HIST-3b (task 5383): the extend and Stop of the mail history are modes of update_account.
    "update_account": ("rename my mailbox account to Sales mail",
                       "import older mail for the last 6 months into my mailbox",
                       "stop the import of older mail",
                       "extend my mail history to 12 months"),
    "update_assistant_settings": ("turn on auto-drafting of replies",),
    "update_rule": ("change my email rule for invoices",),
    "voice_profile": ("show my writing style",),
    # -- crm-setup (RSA-2a, task 4564) --
    "crm_apply_setup": ("set up our crm with a sales and a service pipeline",),
    "crm_conversion_mapping": ("show the conversion map of our leads",),
    "crm_delete_field_section": ("delete the Billing section of the crm fields",),
    "crm_delete_lost_reason": ("take Too expensive off the lost reasons",),
    "crm_delete_rule": ("remove the business rule about GST",),
    "crm_delete_status": ("remove Demo from the crm stages",),
    "crm_edit_field": ("add a GST number to the crm fields of a deal",),
    "crm_edit_field_section": ("add a Billing section to the crm fields",),
    "crm_edit_lost_reason": ("add No budget to the lost reasons",),
    "crm_edit_rule": ("add a business rule: all amounts are net of GST",),
    "crm_edit_status": ("add Site visit to the crm stages",),
    "crm_field_layout": ("which crm fields does the deal form have?",),
    "crm_list_rules": ("what are our business rules?",),
    "crm_map_conversion_field": ("change the conversion map so Source fills the deal",),
    "crm_order_fields": ("change the order of the crm fields on the deal form",),
    "crm_order_statuses": ("change the stage order: Demo before Quote",),
    "crm_retire_field": ("retire the Fax number from the crm fields",),
    "crm_settings": ("show me the crm settings",),
    # -- crm-mapping (RSA-2a, task 4564) --
    "crm_accept_best_guesses": ("accept the best guess for the open setup questions",),
    "crm_analysis_status": ("how far is the crm analysis?",),
    "crm_answer_setup_question": ("answer the setup question about the Sites module",),
    "crm_approve_mapping_plan": ("approve the draft mapping plan",),
    "crm_change_setup_answer": ("change my answer to the setup question about Sites",),
    "crm_check_question_sum": ("check the sum for the setup question about the deal amount",),
    "crm_clear_my_question_pick": ("clear my pick on that setup question",),
    "crm_decide_suggestion": ("use the suggestion of the field map for Deals",),
    "crm_dismiss_question": ("mark that setup question as not relevant",),
    "crm_draft_mapping_plan": ("draft a mapping plan with these changes",),
    "crm_edit_field_rule": ("make a rule in the field map for Region",),
    "crm_field_map": ("show the field map of deals",),
    "crm_list_mapping_plans": ("list the versions of the mapping plan",),
    "crm_list_questions": ("what crm questions are open?",),
    "crm_mapping_suggestions": ("what does the field map suggest for the empty lists?",),
    "crm_my_question_picks": ("which setup questions did I pick an answer for?",),
    "crm_preview_suggestion": ("preview that field map suggestion on real records",),
    "crm_rerun_analysis": ("run the crm analysis again",),
    "crm_restore_mapping_plan": ("go back to the older mapping plan",),
    "crm_undo_dismissal": ("bring back the setup question I dismissed",),
    # -- crm-sync (RSA-2a, task 4564) --
    "crm_cutover_preview": ("what moves when we leave Zoho?",),
    "crm_cutover_status": ("how far are we with the move off Zoho?",),
    "crm_set_module_sync": ("turn off the Zoho sync of the Invoices module",),
    "crm_sync_health": ("how many Zoho credits did we use today?",),
    "crm_sync_now": ("sync with Zoho now",),
    "crm_sync_status": ("when did the last Zoho sync run?",),
    "crm_zoho_connection": ("who set up the Zoho connection?",),
    # -- crm-more (RSA-2a, task 4564) --
    "crm_delete_record": ("delete the Acme deal from the crm",),
    "crm_delete_view": ("delete my crm view of cold leads",),
    "crm_edit_view": ("save this list as a crm view",),
    "crm_list_digests": ("show the last weekly crm digest",),
    "crm_list_views": ("list my crm views",),
    # -- crm-records --
    "convert_lead": ("convert the lead Acme to a deal",),
    # WS-CRM CRM-M2b: the edit of any field, and the task change.
    "crm_update_record": ("change the amount of the Acme deal in the crm to 50000",),
    "crm_update_task": ("mark my crm follow-up task with Acme as done",),
    "create_lead": ("create a lead for Acme",),
    "crm_search_notes": ("search my crm notes for pricing",),
    # WS-CRM CRM-M1: the read of the CRM Change history.
    "crm_change_history": ("what changed in the crm last tuesday",
                           "who changed the crm setup this week"),
    # WS-CRM CRM-M3a: a new deal pipeline.
    "crm_create_pipeline": ("create a new crm pipeline for AMC contracts",),
    "get_pipeline": ("show the sales pipeline",),
    "get_record": ("show the Acme record in the crm",),
    "get_timeline": ("show the timeline of the Acme deals",),
    "log_activity": ("log a call with Acme",),
    "search_crm": ("search the crm for Acme",),
    # -- crm-forms (WF-6a, task 5905) --
    "crm_add_module_record": ("add Asha to the Event sign-ups module",),
    "crm_close_form": ("close the contact form for good",),
    "crm_create_form": ("make a quote form with name, work email and what do you need to print",
                        "make a form", "I need a landing page form for the Bengaluru launch",
                        "set up a lead capture form", "create an event sign-up form"),
    "crm_create_module": ("make a module for event sign-ups with company size and city",),
    "crm_delete_form": ("delete the old demo form",),
    "crm_form_embed": ("embed a form on our pricing page", "how do I embed the form"),
    "crm_form_submissions": ("show today's form submissions",),
    "crm_form_targets": ("which crm fields can a web form fill",),
    "crm_funnel": ("where do website leads drop off?",),
    "crm_get_form": ("show me the contact form",),
    # WF-2d (task 5897): a module from the questions of a form.
    "crm_module_from_form": ("make a module from this form", "turn this form into a module"),
    "crm_list_forms": ("list my web forms",),
    "crm_new_form_link": ("give the lead form a new link",),
    "crm_pause_form": ("pause the demo form",),
    "crm_publish_form": ("publish the contact form",),
    # WF-3c (task 6092): the changes of a live form.
    "crm_publish_form_changes": ("publish the changes of the contact form",
                                 "update the live form with my edits"),
    "crm_restore_form": ("go back to the old version of the quote form",
                         "restore the last version of the form"),
    "crm_test_form": ("test the enquiry form with a sample answer",),
    # CRX 10f-1 (task 6199): the products and their prices.
    "crm_list_products": ("list our catalog products",),
    "crm_list_prices": ("what is the price list of PRN-1?",),
    "crm_add_price": ("add a new price for PRN-1 from next month",),
    "crm_change_price": ("change the price that starts in April",),
    # CRX 10g-4 (task 7297): the quotes of a deal.
    "crm_deal_quotes": ("does the Acme deal have a quote?",),
    "crm_make_quote": ("make a quote for 3 printers for the Acme deal",),
    "crm_set_product_tax": ("set the GST rate of PRN-1 to 18%", "the HSN code of the printer is 8485"),
    "crm_update_form": ("add a question to the form", "add an optional phone question to this form"),
    "update_deal_status": ("mark the Acme deal as won",),
    # -- projects (the core pack) --
    "add_subtasks": ("add subtasks to the website task",),
    "assign": ("assign the task to Ravi",),
    "calendar": ("what is on my agenda today?",),
    "comment": ("comment on the task that I will finish tomorrow",),
    "complete": ("mark the task as done",),
    "create_personal_task": ("create a private task to buy filters",),
    "create_task": ("create a task in Website Relaunch",),
    "defer": ("defer this task to next week",),
    "find_tasks": ("find the task about the extruder",),
    "list_tasks": ("list the tasks in Website Relaunch",),
    "move_task": ("move the task to the Done column",),
    "my_task": ("show my task about the quote",),
    "my_work": ("what should I work on today?",),
    "open_in_app": ("open the task in the app",),
    "people_for": ("who could take this task?",),
    "project_summary": ("give me a project summary of Website Relaunch",),
    "projects_tree": ("show me all my projects",),
    "render_board": ("show the board for Website Relaunch",),
    "render_tasks": ("show the tasks as a table",),
    "set_my_overlay": ("block two hours on my calendar for the task",),
    "task_detail": ("show me the details of the task",),
    "update_task": ("change the due date of the task",),
    "vocabulary": ("which statuses can I give a task?",),
    # -- projects-plan --
    "add_report_recipient": ("add Ravi to the weekly status report",),
    "add_task_ref": ("add a reference link to the task",),
    "analytics_finished": ("how many tasks did we finish last month?",),
    "analytics_load": ("what is the workload per person?",),
    "analytics_outlook": ("what is the outlook for the sprint?",),
    "analytics_stuck": ("which tasks are stuck?",),
    "analytics_throughput": ("what is our task throughput?",),
    "create_project": ("create a new project called Website Relaunch",),
    "edit_project": ("edit the project settings",),
    "export_tasks": ("export the tasks to CSV",),
    "find_conflicts": ("are there scheduling conflicts in the project plan?",),
    "fit_for_task": ("who is the best fit for this task?",),
    "get_plan": ("what can start now in this epic?",),
    "link_tasks": ("make this task block the other task",),
    "link_tasks_batch": ("link these tasks in order as dependencies",),
    "update_tasks": ("update these tasks, a different due date for each",),
    "needs_attention": ("which tasks need attention?",),
    "propose_plan": ("propose a project plan for launching the site",),
    "rebalance": ("rebalance the workload",),
    "recurrence": ("when does the recurring task repeat?",),
    "remove_report_recipient": ("remove Ravi from the status report",),
    "remove_task_ref": ("remove the reference from the task",),
    "render_report": ("show the status report",),
    "render_timeline": ("show a gantt of the project",),
    "report_delete": ("delete the status report",),
    "report_list": ("list my status reports",),
    "report_recipients": ("who gets the status report?",),
    "report_render": ("render the weekly status report",),
    "report_save": ("save this as a status report",),
    "set_recurrence": ("make this a recurring task",),
    "set_report_schedule": ("send the status report every Friday",),
    "status_report": ("give me a status report for the project",),
    "task_dataset": ("pull a dataset of all the tasks",),
    "team_capacity": ("what is the team capacity next week?",),
    "unlink_tasks": ("unlink these two tasks",),
    "update_project": ("change the project deadline",),
    "waiting_agent_requests": ("which agent requests are waiting for me?",),
    # SW-43c: the member's own answer to an agent.
    "change_agent_answer": ("change my answer to the agent to Not now",),
    # -- projects-structure --
    "capture_intake": ("capture this into the intake queue",),
    "create_area": ("create an area called Health",),
    "create_field": ("add a custom field Budget",),
    "create_status": ("add a task status Blocked",),
    "create_tag": ("create a task tag urgent",),
    "create_tags": ("create task tags urgent and later",),
    "create_type": ("add a task type Bug",),
    "create_types": ("create task types Bug and Chore",),
    "delete_area": ("delete the area Health",),
    "delete_field": ("delete the custom field Budget",),
    "delete_status": ("delete the task status Blocked",),
    "delete_tag": ("delete the task tag urgent",),
    "delete_type": ("delete the task type Bug",),
    "delete_view": ("delete my saved view Overdue",),
    "grant_access": ("give Ravi project access",),
    "intake_queue": ("show my intake queue",),
    # WS-SF SF-2: a pasted report, with no word of intake.
    "find_similar_tasks": ("is this a known bug? the pump at plant 7 leaks oil",
                           "was this reported before? the login page shows a blank screen"),
    "mark_notifications_read": ("mark my notifications as read",),
    "merge_tags": ("merge the task tags urgent and asap",),
    "my_areas": ("list my areas",),
    "my_contexts": ("list my contexts",),
    "notifications": ("what are my notifications?",),
    "project_access": ("who has project access?",),
    "my_decisions": ("show my decisions that wait for me",),
    "answer_decision": ("answer the decision on the extruder task",),
    "project_views": ("show my saved views",),
    "rename_area": ("rename the area Health to Fitness",),
    "revoke_access": ("revoke Ravi's project access",),
    "save_view": ("save this as a saved view",),
    "set_status_set": ("use the status set Kanban for the project",),
    "show_view": ("open my saved view Overdue",),
    "triage_intake": ("triage the intake queue",),
    "update_field": ("rename the custom field Budget",),
    "update_status": ("rename the task status Blocked",),
    "update_tag": ("rename the task tag urgent",),
    "update_type": ("rename the task type Bug",),
    "watchers": ("who watches this task?",),
    # -- projects-bulk --
    "archive_project": ("archive the project Website Relaunch",),
    "archive_task": ("archive this task",),
    "attach_to_task": ("attach this file to the task",),
    "bulk_update": ("bulk update the due date of these tasks",),
    "convert_folder_to_project": ("convert the folder Sales to a project",),
    "create_tasks": ("create tasks for each of these: brief, copy",),
    "delete_attachment": ("delete the attachment from the task",),
    "delete_comment": ("delete my comment on the task",),
    "delete_project": ("delete the project Old Site",),
    "delete_task": ("delete the task about the extruder",),
    "edit_comment": ("edit my comment on the task",),
    "edit_task": ("open the edit form for the task",),
    "file_tasks": ("file these tasks under Website Relaunch",),
    "merge_tasks": ("merge these two tasks",),
    "move_project": ("move the project under Sales",),
    "my_led_projects": ("which projects do I lead?",),
    "nudge_task": ("nudge the assignee of the quote task",),
    "revert_activity": ("undo that change",),
    # WS-SF SF-7a: the GitHub repository of a project.
    "set_project_github_repo": ("link the github repo acme/widgets to this project",),
    "unarchive_project": ("unarchive the project Website Relaunch",),
    "unarchive_task": ("restore the archived task",),
    "watch": ("watch this task",),
    # -- projects-authority (WS-ALN ALN-4) --
    "project_authorities": ("which page is the authority page of this project?",),
    "pin_authority": ("pin this page as the authority of the project",),
    "unpin_authority": ("remove the authority page of the project",
                        # CO-11b (task 3563): the three phrases that took the
                        # place of the bare "unpin".
                        "unpin this page from the project",
                        "unpin the page from the board", "unpin a page"),
    # WS-39 LP-1a: the updates of a project sit in the same pack.
    "list_project_updates": ("show the project updates of Website Relaunch",),
    # WS-39 LOG-1: the history of a project sits in the cycles pack, which has room.
    "project_history": ("who changed this project last week?",
                        "who created the Launch project?", "who made this project?",
                        "who created the project Launch?",
                        "who changed the project Acme North last week?",
                        "who archived this project?", "who changed the project lead?",
                        "show the project history of Website Relaunch"),
    # WS-39 LOG-6: deleted work sits beside it.
    "find_deleted_work": ("who deleted the Launch project?", "who deleted the task Steel order?",
                          "who deleted my task?", "find the deleted tasks of last week"),
    "post_project_update": ("post a project update: the vendor slipped a week",),
    "delete_project_update": ("remove my last project update",),
    # WS-39 TPL-1a: the project templates of the organization.
    "list_templates": ("which project templates do we have?",),
    "save_as_template": ("save this project as a template",),
    "create_project_from_template": ("use the project template Install kit for the Acme job",
                                     "start the Acme job from the template Install kit"),
    # WS-39 SP-5a: the cycles pack.
    "list_cycles": ("show the cycles of Website Relaunch",),
    "cycle_detail": ("how is the current sprint of Website Relaunch going?",),
    "create_cycle": ("plan a new cycle on Website Relaunch from Monday to Friday",),
    "plan_cycle": ("add these six tasks to the next cycle",),
    "start_cycle": ("start the planned cycle of Website Relaunch",),
    "close_cycle": ("close the active cycle and send the unfinished tasks to the backlog",),
    # SP-8a: the contract of an epic sits in the authority pack.
    "set_epic_contract": ("set the epic contract of this epic",),
    # WS-55 EA-18d: the authority pack holds the question tools. The phrasings are
    # the ones of the review: none may load the plan pack alone.
    "agent_questions": ("what agent questions wait on me?",
                        "which questions wait on me?"),
    "answer_agent_question": (
        "answer the agent question: use the staging box",
        "give my answer to the agent on the extruder task: use the staging box",
        "the agent asked me which box to use. tell it the staging box.",
        "reply to the agent's question: use the staging box",
    ),
    # WS-SF SF-5b: the stored verdict, and the card of one verdict. Each says
    # "known bug", a word of the authority pack.
    "triage_verdict": ("show the triage verdict: is this report a known bug?",),
    "check_known_bug": ("I captured the report. Is it a known bug? Act on its verdict.",),
    # WS-AGA AGA-11: the agents at work, and the recent runs of one agent.
    "agents_list": ("show the agents at work", "what are the agents at work doing?"),
    "agent_recent_runs": ("show the runs of the agent", "list this agent's runs"),
    # WS-MCP SW-121c: who answers agent questions for the member.
    "answer_stand_ins": ("who answers for me?", "who can answer agent questions for me?"),
    "add_answer_stand_in": ("let Ravi answer for me", "let an admin answer agent questions for me"),
    "remove_answer_stand_in": ("stop letting Ravi answer for me", "remove my stand-in"),
    # -- projects-waiting (WS-AP AP-10a) --
    "ask_person": ("ask her about this task",),
    "withdraw_ask": ("withdraw my ask on this task",),
    # SW-18c: the review of agent work. The authority pack is full after SW-121c.
    "approve_agent_work": ("approve the agent's work on the extruder task",
                           "send the work back to the agent: add the unit tests"),
    # FORGE-W4: the member's own coding agents.
    "agent_places": ("where can an agent work for me?",),
    "start_agent": ("start an agent on the extruder task",
                    "ask an agent to fix the login bug",
                    "have an agent write the price page"),
    "agent_sessions": ("what are my agents doing?", "show the agent sessions"),
    "stop_agent": ("stop the agent on the extruder task",),
    # FORGE-10b: the agents that stopped before they finished.
    "stopped_agents": ("did my agents crash?", "which agents stopped?"),
    "restart_agents": ("start the stopped agents again",),
    # FORGE-4c-2: the agent of a silent machine, with the saved answer.
    "restart_silent_agent": ("start the agent again on another machine, its machine is silent",),
    # -- studio (STU-G1) --
    "studio_describe": ("which field types can a studio app manifest use?",),
    "studio_draft": ("draft an app manifest in AI Studio",),
    "studio_interview": ("interview me about the studio app I want to build",),
    "studio_list_actions": ("which actions can my studio app use?",),
    "studio_outline": ("outline my studio app",),
    "studio_patch": ("change the title in the app manifest",),
    "studio_plan": ("plan the studio app",),
    "studio_validate": ("validate the app manifest",),
    # -- studio skills (STU-F2d) --
    "studio_skill_list": ("list my studio skills",),
    "studio_skill_save": ("save a new studio skill that summarises a meeting",),
    "studio_skill_state": ("publish my studio skill",),
    # -- studio packages (STU-G1c) --
    "studio_save": ("save my studio app",),
    "studio_publish": ("publish my studio app",),
    # -- studio package delete (STU-A5c-2) --
    "studio_delete_package": ("delete my studio app", "delete the studio package of Ravi, who left",
                              "keep my studio app"),
    # -- studio ready apps (STU-K1d) --
    "studio_template_list": ("list my studio app templates",),
    "studio_create_from_template": ("create my studio app from a template",),
    # -- studio records (STU-D2b) --
    "studio_package_get": ("list my studio packages",),
    "studio_record_list": ("show the records of my studio package",),
    # -- studio record writes (STU-B2c-2b) --
    "studio_record_create": ("add a record to my studio package",),
    "studio_record_update": ("change a record in my studio package",),
    "studio_record_delete": ("delete a record from my studio package",),
    # -- studio door read (STU-B2b-2c) --
    "studio_app_read": ("read a knowledge page through my studio app",),
    # -- studio workflow read (STB-6a) --
    "studio_workflow_read": ("list my studio workflows",
                             "read the studio workflow that chases invoices",
                             # STU-E4b: the run id mode, the steps of a run.
                             "list the steps of the playbook run in my studio app"),
    # -- studio-approvals, the dark approval pack of the studio owner (STU-J2b-3a) --
    "studio_request_approval": ("ask for the org approval of my studio app",),
    "studio_list_approvals": ("list the pending approvals of studio apps",),
    "studio_approve": ("approve version 2 of the studio app for the org",),
    "studio_reject": ("reject version 2 of the studio app",),
    # PAR-9b (task 4816): the install for the org or a group, in the same pack.
    "studio_install_package": ("install the app for the organization",
                               "install the app for the group ops"),
    # STU-I8b-2 (task 3298): the ask of an admin to connect, in the same pack.
    "studio_connection_ask": ("ask an admin to connect gmail for my studio app",
                              "withdraw my ask for the gmail connection"),
    # -- studio-views, the dark pack of the saved views of an app (STU-AF10b-3) --
    "studio_view_manage": ("save this view of my studio app",
                           "share the studio view with my team",
                           "delete the view of my studio app"),
    # -- studio-code, the dark pack of the code files of a draft (WS-STU G16a) --
    "studio_files": ("read the code of the custom screen",
                     "show me the screen files of my studio app"),
    "studio_file_save": ("fix the screen code of my studio app",
                         "write a custom screen for the scanner"),
    # WS-STU G16c-1 (task 4902): the compile result of the screens, in the same pack.
    "studio_check_screen": ("does the custom screen of my studio app compile",
                            "check the screen code of my studio app"),
    # -- studio-look, the dark pack of the look check (WS-STU LOOK-4c-1) --
    "studio_check_look": ("check the look of my studio app",
                          "does my app looks good on a phone",
                          "read the layout report of the first page"),
    # STU-LOGO (task 5588): the logo of an app, in the dark pack studio-logo.
    "studio_logo": ("make a logo for my studio app",
                    "make a new logo for my studio app"),
    # STU-ART (task 6546): a graphic of an app, in the dark pack studio-art.
    "studio_image": ("make icons for my studio app",
                     "make a banner for my app"),
    "studio_image_delete": ("remove the banner from my app",
                            "delete the hero image of my app"),
    # BRAIN-4a (task 6662): the saved versions of a draft, in the dark pack studio-history.
    "studio_revisions": ("which versions of my claims app do I have?",
                         "undo my last change to the app",
                         "restore version 4 of my claims app"),
    # STU-MCP S5 (task 6734): the data backups of an app, in the same pack.
    "studio_backups": ("which backups does my claims app have?",
                       "restore the backup of my claims app",
                       "back up my claims app",
                       "bring back the records of my claims app"),
    # SHARE-3a-3b (task 6701): the people of an app, in the dark pack studio-people.
    "studio_app_people": ("who can use my claims app?",
                          "share the leave app with Ana",
                          "stop sharing my claims app with Ben",
                          # SHARE-1c-3b (task 6698): the roles of the people in an app.
                          "give Ana the role clerk in my claims app",
                          "which roles does my claims app have?"),
    # J7-CHAT (task 5031): who writes code, in the dark pack studio-writers.
    "studio_code_writers": ("who can write code?",
                            "let Ana write code",
                            "pause all code"),
    # -- studio-workflows: the workflow writes (STB-6b) --
    "studio_workflow_publish": ("publish the workflow that chases invoices",
                                "roll back the workflow to version 2"),
    "studio_workflow_live": ("pause the workflow that chases invoices",
                             "turn on the workflow again"),
    # -- studio-workflows: the other Workflows acts (PAR-8a, task 3903) --
    "studio_workflow_runs": ("show the last run of the workflow that chases invoices",
                             "why did the workflow run fail?"),
    "studio_workflow_check": ("check the workflow before I publish it",),
    "studio_workflow_catalog": ("which code modules can a workflow step use?",
                                "list the workflow modules"),
    "studio_workflow_run": ("run the workflow that chases invoices",
                            "test run the workflow with this lead",
                            "do a safe test of my workflow",
                            "test my workflow", "test this workflow", "test my flow",
                            "safe test my workflow", "safely test the booking workflow",
                            "run a safe test of the Booking workflow",
                            "safe test the Booking workflow",
                            "can you test my New patient intake workflow please?",
                            "do a dry run of my workflow",
                            "I want to test if my booking workflow works",
                            'test the "Booking" workflow', "test the “Booking” workflow",
                            "test the «Booking» workflow", "test the 'Booking' workflow",
                            "safe-test the booking workflow", "retest my workflow",
                            "re-test the booking workflow", "test Booking workflow",
                            "run the booking workflow in test mode",
                            "run the booking workflow as a test",
                            "run the booking workflow safely",
                            "run the booking workflow in safe mode",
                            "try the booking workflow", "try out the booking workflow",
                            "simulate my workflow", "do a trial of the booking workflow",
                            "test all my workflows",
                            "test the Follow up with patients workflow",
                            "test the email to CRM workflow",
                            "test the order of service workflow",
                            "test the Leads to CRM workflow", "test the v2.1 booking workflow",
                            "test my booking flow please", "test the flow"),
    "studio_workflow_save": ("create a workflow called Weekly digest",
                             "delete the workflow that chases invoices"),
    "studio_workflow_build": ("change the workflow so it also sends a summary",),
    "studio_workflow_module": ("write a code module that splits a full name",),
    # CH-TEAM-2d-1 (task 6314): the level of a channel post step.
    "studio_workflow_post_level": ("move the post step of my workflow to act and report",
                                   "set the post step back to ask each run"),
    # -- studio-apps: the Custom Apps of the App Workshop (PAR-9, task 3950) --
    "custom_app_read": ("list my custom apps", "show the files of the custom app expenses"),
    "custom_app_save": ("rename the custom app expenses to Team expenses",
                        "pin the app expenses to my sidebar"),
    "custom_app_files": ("change the index.html of my custom app",
                         "restore the app checkpoint from this morning"),
    "custom_app_publish": ("publish the custom app expenses",
                           "roll back the custom app to version 2"),
    "custom_app_share": ("share the custom app with ravi@acme.test",),
    "custom_app_data": ("delete the stored data of the app for key q3",),
    # -- studio-share: the share of a skill with the org (WS-STU J2d) --
    "studio_skill_share": ("share my skill with the team",
                           "approve the skill share that waits for me"),
    # -- org-admin: the members of the org (PAR-2a, task 3102) --
    "list_members": ("list the members of our organization", "who are our org members?",
                     "which sign-in requests wait?"),
    "set_member_roles": ("give ravi@acme.test the admin role",
                         "change the member roles of ravi@acme.test"),
    "set_member_status": ("suspend the member ravi@acme.test",
                          "reactivate the member ravi@acme.test"),
    "answer_access_request": ("approve the sign-in request from kim@acme.test",
                              "deny the access request from kim@acme.test"),
    # -- org-admin: groups, roles, access and the org name (PAR-4a, task 3107) --
    "list_org_groups": ("list the org groups", "who is in the organization groups?"),
    "create_org_group": ("make a new org group called design",),
    "edit_org_group": ("rename the org group design to Design team",),
    "delete_org_group": ("delete the org group design",),
    "add_org_group_member": ("add ravi@acme.test to the org group design",),
    "remove_org_group_member": ("take ravi@acme.test out of the org group design",),
    "list_roles_and_rights": ("list the roles and rights of our organization",
                              "which custom roles do we have?"),
    "create_org_role": ("make a custom role called auditor",),
    "delete_org_role": ("delete the custom role auditor",),
    "read_member_access": ("show the member access of ravi@acme.test",),
    "set_member_overrides": ("set the permission overrides of ravi@acme.test",
                             "deny ravi@acme.test the CRM with an access override"),
    "preview_member_removal": ("what would the removal of a member like ravi@acme.test seal?",),
    "rename_org": ("rename the organization to Acme Labs",),
    # -- org-admin: the removal and the purge of a member (PAR-4c, task 3935) --
    "remove_member": ("remove the member ravi@acme.test",),
    "purge_member": ("purge the member ravi@acme.test",),
    # -- org-admin: the seats (PAR-4d, task 3936) --
    "read_seats": ("how many org seats are in use?", "show the seat assignments",
                   "who holds a seat in our organization?"),
    "set_seat": ("assign a seat to ravi@acme.test", "release the seat of ravi@acme.test",
                 "free a seat for kim@acme.test"),
    # -- org-admin: the Integrations app (PAR-6a, task 3109) --
    "read_integrations": ("which integrations are connected?", "list our plugins",
                          "is github connected?"),
    "read_agent_access": ("which agent connections do I have?",
                          "list the app requests that wait for me"),
    "probe_integration": ("test the apollo integration", "test the MCP server tools-a"),
    "discover_api_setup": ("how do I set up the Notion integration?",),
    "revoke_agent_connection": ("revoke the agent connection of Claude Desktop",),
    "disconnect_integration": ("disconnect the zoho integration", "remove the plugin weather",
                               "disconnect github"),
    "set_mcp_server": ("turn on always confirm for the MCP server tools-a",),
    # WS-SF SF-7a: the issues of a GitHub repository.
    "set_github_repo_issues": ("turn on the github issues of acme/widgets",),
    # -- people: four reads of the People app and of Reach (P-5b-1, task 3114) --
    "people_directory": ("search the people directory for Priya",
                         "who works here in sales?"),
    "people_me": ("show my person record", "what does my people profile say?"),
    "people_work": ("what is on the plate of a colleague? show the work of a colleague",),
    "reach_preview": ("show me the reach preview", "what would reach send me now?"),
    # ACC-3c (task 5235): the member's own access to each integration.
    "people_my_integrations": ("which integrations may I use?",
                               "show my access to integrations"),
    # -- people: five self writes of my own record (P-5b-2, task 3943) --
    "update_my_profile": ("set my pronouns to she/her", "change my people record",
                          "update my emergency contact"),
    "set_my_skills": ("add python to the skills on my people profile",),
    "set_my_credentials": ("add my AWS certificate to the credentials on my people profile",),
    "add_my_absence": ("record my holiday from 24 to 31 December",
                       "add my absence for next Friday"),
    "remove_my_absence": ("remove my absence on Friday", "delete one of my absences"),
    "set_work_schedule": ("change the company work schedule to four days",
                          "set the working week of the company"),
    # -- calendar-connections: Sync now and the task switch (P-1c, task 3923) --
    # The pack is dark, and EVERY names each pack, so this table reads the pack
    # set of a box whose TOOL_PACKS line names it.
    "my_tasks_calendar_connection": ("sync my google calendar", "sync my outlook calendar",
                                     "show my tasks in google calendar",
                                     "stop sending my tasks to outlook",
                                     "send my tasks to google calendar"),
    # -- notes: six reads of the Notes app (task 3963) --
    "notes_meetings": ("list my meetings", "search my meetings for the budget review"),
    "notes_meeting": ("show the meeting transcript of the sales sync",
                      "show the meeting summary of the sales sync"),
    "notes_settings": ("show my note taker settings",),
    "notes_templates": ("list the meeting templates",),
    "notes_glossary": ("show my notes glossary",),
    "notes_copilot_instructions": ("show my copilot instructions",),
    # P-5b-5 (task 3946): the send of my own brief, on one card each time.
    "reach_send_brief": ("send my brief now", "send the brief to my whatsapp"),
    # -- notes: eight reads of one meeting and of the live state (task 4271) --
    "notes_meeting_note": ("show my edited meeting notes of the sales sync",),
    "notes_meeting_actions": ("list the meeting action items of the sales sync",
                              "what action items came out of my meetings"),
    "notes_meeting_agenda": ("show the meeting agenda of the board review",),
    "notes_agenda_progress": ("how far through the meeting agenda are we",),
    "notes_bot_diagnostics": ("why did the notetaker not join my call",),
    "notes_live_session": ("is the copilot on in my live meeting",),
    "notes_live_sessions": ("which live meetings do I have now",),
    "notes_bot_status": ("is the notetaker set up",),
    # -- notes: four writes of the Note Taker setup (task 4117) --
    "notes_update_settings": ("change my note taker settings",
                              "turn off live transcription"),
    "notes_set_copilot_instructions": ("replace my copilot instructions with: be brief",),
    "notes_add_glossary_term": ("add Metorite to my notes glossary",),
    "notes_delete_glossary_term": ("remove a term from my transcript glossary",),
    # -- notes: seven writes of one meeting of the member (task 4345) --
    "notes_update_meeting": ("rename my meeting notes of the sales sync to Pilot review",),
    "notes_set_meeting_note": ("replace my edited meeting notes of the sales sync",),
    "notes_set_meeting_scratch": ("save my rough notes for the meeting transcript",),
    "notes_set_meeting_brief": ("set the meeting brief of the board review",),
    "notes_set_meeting_agenda": ("replace the meeting agenda of the board review",),
    "notes_set_meeting_attendees": ("add Dev to the meeting attendees of the sales sync",),
    "notes_name_meeting_speakers": ("name the speakers of the meeting transcript",),
    # -- notes: the create, the delete and the action decisions (task 4645) --
    "notes_create_meeting": ("add a meeting to my meeting library for the board review",),
    "notes_delete_meeting": ("delete my meeting notes of the old sales sync",),
    "notes_approve_action": ("approve the meeting action items of the sales sync",),
    "notes_reject_action": ("reject a meeting action item of the sales sync",),
    # -- notes: the AI question about one meeting (task 4727) --
    "notes_ask_meeting": ("ask the meeting transcript of the sales sync who owns the quote",),
    # -- team-chats: the group chats of the company (TC-3b, task 6037) --
    "list_team_chats": ("which WhatsApp groups can you read?", "list my team chats"),
    "search_team_chats": ("did anyone in the WhatsApp group promise something to Kaveri Foods?",
                          "what did Arun say about the boxes in the group chat?"),
    "read_team_chat": ("what happened in the Dispatch WhatsApp group this week?",
                       "is any question still open in the team chat Site visits?"),
    # TC-9b (task 6321): the day of every group of the member.
    "team_chats_day": ("what happened in my WhatsApp groups today?",
                       "give me the daily brief of my group chats for yesterday"),
    # FILES-3b (task 6784): the text of a file of a group.
    "open_team_chat_file": ("what does the PDF in the Dispatch WhatsApp group say?",),
    # FILES-3c (task 6785): the files themselves, for a zip too.
    "save_team_chat_files": ("save the files of the Dispatch WhatsApp group as a zip",
                             "give me the photos from the group chat"),
    # -- whatsapp-groups: the groups of the connected number (TC-WA-3b, task 6231) --
    "whatsapp_groups": ("which WhatsApp groups can I link?", "show the linked WhatsApp groups"),
    "link_whatsapp_group": ("link the WhatsApp group Dispatch for Arun and Meena",),
    "unlink_whatsapp_group": ("unlink the WhatsApp group Dispatch",),
    # -- whatsapp-answers: what Mira answers in a linked group (task 6764) --
    "whatsapp_answers": ("does Mira answer in the WhatsApp group Dispatch?",),
    "set_whatsapp_answers": ("let Mira answer in the WhatsApp group Dispatch",),
    "pause_whatsapp_answers": ("pause Mira in every WhatsApp group",),
    "whatsapp_people": ("who is in the WhatsApp group Dispatch?",),
    "say_who_is": ("approve the guest in the WhatsApp group Dispatch",),
    # -- maps: the map card of the chat (STU-MAPS MAPS-1b-i, task 6256) --
    "show_map": ("show our customers on a map", "sales by state for this quarter",
                 "where are our customer sites?"),
    # STU-MAPS MAPS-2 slice B (task 6297): the road route of the chat.
    "map_route": ("how far is it by road from 12.9716, 77.5946 to 13.0827, 80.2707?",
                  "road distance from 18.5204, 73.8567 to 19.0760, 72.8777 by car"),
    # STU-MAPS MAPS-3a (task 6251): a place name to a point, dark behind MAPS_PLACE_ORGS.
    "map_place": ("show Pune and Nagpur on a map",),
    # -- chat-threads: the chat list of the member (PAR-11 part a, task 4012) --
    # The pack is dark, and EVERY names each pack, so this table reads the pack
    # set of a box whose TOOL_PACKS line names it.
    "list_chats": ("list my chats", "show my archived chats", "which chat topics do I have?"),
    "edit_chat": ("rename this chat to Budget", "archive this chat",
                  "move this chat to the topic Finance"),
    "delete_chat": ("delete the chat about the old offsite",),
    # PAR-11 part b (task 4013): who is in a chat, in the same dark pack.
    "chat_room": ("who is in the chat about the offsite?",),
    "share_directory": ("who can I share the chat with?",),
    "share_chat": ("share the chat about the offsite with Bo",),
    "change_chat_role": ("make Bo a watcher in the chat about the offsite, his role in the chat",),
    "remove_from_chat": ("take Bo out of the chat about the offsite", "leave the chat about the offsite"),
    "set_chat_history": ("in the chat about the offsite, new people read only from when they join",),
    "add_chat_agent": ("add the CRM agent to the chat about the offsite",),
    "remove_chat_agent": ("remove the CRM agent from the chat about the offsite",),
    # -- chat-files: the Files panel of this chat (PAR-11c, task 4014) --
    "list_chat_files": ("list the files of this chat", "show the file history of the report"),
    "edit_chat_file": ("fix the typo in the chat files report",),
    "promote_chat_file": ("move the upload into agent data",),
    "delete_chat_file": ("delete the old draft from the files of this chat",),
    # -- agent-registry: the Agent Registry and its office view (task 3970) --
    "agent_registry_list": ("list the agents of the agent registry", "show the registered agents"),
    "agent_registry_skills": ("show the agent skill switches of the sales agent",),
    "agent_registry_config": ("read the agent config.json of acme/sales-agent",),
    "agent_registry_mutations": ("show the mutation queue", "show the pending commit diff"),
    "agent_registry_office": ("show the agent roster", "what is the ai cost this week"),
    "agent_registry_runs": ("show the agent run history of the sales agent",),
    "agent_registry_machines": ("show the agent machines and their room for more agents",
                                "which machines are down?", "tell me when a machine is down"),
    "agent_registry_set_machine_in_use": ("set the agent machine metorite-home to not in use",),
    "agent_registry_set_avatar": ("change the avatar of the agent sales to exec-f",),
    "agent_registry_set_skills": ("turn off the memory skill in the agent skill switches of sales",),
    "agent_registry_rename": ("rename the sales agent in the agent registry",),
    "agent_registry_register": ("register acme/sales-agent in the agent registry",),
    "agent_registry_pull": ("pull the new code of the sales agent in the agent registry",),
    "agent_registry_remove": ("remove the sales agent from the agent registry",),
    "agent_registry_reject_mutation": ("reject the pending commit in the mutation queue",),
    "agent_registry_remutate": ("re-mutate the failed commit in the mutation queue",),
    "agent_registry_delete_mutation": ("delete the approved commit from the mutation queue",),
    "agent_registry_dismiss_mutation": ("dismiss the events of the sales agent in the "
                                        "mutation queue",),
    # -- studio-repair: the repair of a skill (TOF-3a F12c) --
    "studio_skill_repair": ("fix my skill, it failed", "the skill was wrong, repair the skill"),
    "studio_skill_undo": ("undo my skill to the version before",),
    # -- projects-reminders --
    "list_reminders": ("what reminders do I have?",),
    "promote_reminder": ("turn the reminder into a task",),
    "reopen_reminder": ("reopen the reminder about the quote",),
    "reschedule_reminder": ("move the reminder to tomorrow",),
    "resolve_reminder": ("mark the reminder as done",),
    "set_reminder": ("remind me to call Ravi at 5pm",),
    "update_reminder": ("change the reminder text",),
    # -- calendar-day (CAL-1a, task 1675) --
    "my_tasks_day_digest": ("start my day",),
    "my_tasks_list_schedule": ("show my calendar for today",),
    "my_tasks_plan_day": ("rebuild my day",),
    "my_tasks_replan_day": ("I fell behind, fit what's left",),
    "my_tasks_rollover": ("roll over my tasks from yesterday",),
    "my_tasks_schedule": ("block an hour for the report",),
    "my_tasks_set_one_thing": ("make the report my one thing for today",),
    "my_tasks_unschedule": ("block an hour, then take that block off",),
    # -- calendar-day settings (CAL-2, task 1676) --
    "my_tasks_get_calendar_settings": ("what are my working hours?",),
    "my_tasks_update_calendar_settings": (
        "I work 8 to 6", "never book meetings before 10", "I'm sharpest 9 to 12",
        "turn on auto rollover"),
    # -- calendar-day rules (CAL-3, task 1677) --
    "my_tasks_list_day_rules": ("what are my day rules?",),
    "my_tasks_add_day_rule": ("keep mornings for deep work", "protect my mornings",
                              "add a focus block on Fridays"),
    "my_tasks_edit_day_rule": ("move my focus block to 9 to 12",),
    "my_tasks_delete_day_rule": ("delete the second day rule",),
    # -- calendar-day flows (CAL-4, task 1678) --
    "my_tasks_start_my_day": ("start my day", "good morning plan"),
    "my_tasks_close_my_day": ("close my day", "wrap up my day"),
    # -- calendar-day state reads (CAL-6a, task 1680) --
    "my_tasks_get_day_state": ("show my day state",),
    "my_tasks_rollover_log": ("what did I roll over last week?", "show the rollover log"),
    # -- calendar-day events (CE-15, task 3463) --
    "my_tasks_list_events": ("what is on my calendar this week?",
                             "which meetings are on my calendar tomorrow?"),
    # -- calendar-day P-1a (task 3112) --
    "my_tasks_list_calendar_connections": ("what calendars are connected",
                                           "which calendars do I have connected",
                                           "list my calendar connections"),
    "my_tasks_suggest_title": ("improve the title of this task", "suggest a title for this task"),
    "my_tasks_enrich": ("fill in the details of this task", "enrich this task"),
    # -- settings (PAR-5, task 3108) --
    "settings_read": ("am I on dark mode?", "what is my time zone?",
                      "which number system do we use?",
                      # Task 4662: the parts access and models.
                      "what are my roles and my rights?", "which apps can I open?",
                      "which model tiers does the chat use?",
                      "which model does each tier use?", "what access do I have?"),
    "profile_read": ("what do you know about me?", "show my assistant profile"),
    "settings_set_appearance": ("switch me to light mode", "make the density compact"),
    "settings_set_time_zone": ("change my time zone to Europe/London",),
    "settings_star_app": ("star the app CRM in my sidebar",),
    "settings_set_number_system": ("show numbers in million and billion",
                                   "use lakh and crore for the number system"),
    "settings_set_org_appearance": ("set the default look of the company to light mode",),
    "settings_set_logo_style": ("show the logo in dark mode on a plate",),
    "settings_remove_logo": ("remove the logo of our company",),
    # PAR-14 (task 5117): the deletes of the assistant profile.
    "profile_delete": ("forget everything about me", "delete my chat summaries"),
    # SW-31c (task 1531): the agent guidance of Settings, Agents.
    "agent_guidance": ("show the agent guidance of the Website project",
                       "what are the rules for agents in Marketing?"),
    "set_agent_guidance": ("change the agent guidance of the company to: ship small PRs",),
    # P-1b (task 3922): a task from a mail, or from a reply that the member sent.
    "my_tasks_draft_from_mail": ("make a task from this email", "draft a task from my reply"),
    "my_tasks_capture_from_mail": ("turn this email into a task",
                                   "add this email to my tasks"),
}

#: RSA-2a (task 4564). Requests that read as daily CRM work, so no word of ``crm-more``
#: holds them: each such word loaded the pack on turns that did not need it. They load
#: ``crm-records``, and the model then loads ``crm-more`` by its catalog line. Each row
#: holds the request and the words of that line that name the act.
TWO_STEP: dict[str, tuple[str, str]] = {
    "crm_add_deal_contact": (
        "add Asha as a contact on the Acme deal in the crm", "contacts of a deal"),
    "crm_module_timeline": (
        "what happened to the Mumbai record of the Sites module in the crm?", "module record"),
    "crm_record_counts": (
        "how many deals and contacts are in the crm?", "record counts"),
    "crm_remove_deal_contact": (
        "take Asha off the Acme deal in the crm", "contacts of a deal"),
    "crm_rename_records": (
        "call contacts Existing Sites across the crm", "rename of a record type"),
    "crm_update_module_record": (
        "change the address of the Mumbai record of the Sites module in the crm", "module record"),
}

#: Known gaps, kept out of the table on purpose. A bare "calendar" or "project"
#: stays out of every word list (OA-8b audit: a Google, Notion or CRM turn uses
#: them, and ``test_the_bare_words_load_no_projects_pack`` holds that). So these
#: asks load no Projects pack in a chat with no app surface. The Calendar and
#: Projects apps load the core pack by surface, and the offered-pack lines in the
#: rules of the loader show the member's model where the tools are.
KNOWN_GAPS: dict[str, str] = {
    "summarise the Website Relaunch project": "a name sits between 'the' and 'project'",
    # CO-11b (task 3563): the bare "unpin" left the authority words, so "unpin
    # this chat" loads no pack. cal-tasks approved exactly three phrases:
    # "unpin this page", "unpin the page" and "unpin a page". These asks of
    # the authority pack load no pack by their words now.
    "unpin that page": "only this, the and a stand before 'page' in the words",
    "unpin the authority": "the bare 'unpin' is out, and 'authority' alone is no word",
    "unpin the doc from the project": "the bare 'unpin' is out, and 'doc' is no word",
    "unpin": "the bare 'unpin' is out, and no three-phrase form matches",
    "unpin it": "the bare 'unpin' is out, and no three-phrase form matches",
    "unpin that": "the bare 'unpin' is out, and no three-phrase form matches",
    "unpin this doc": "the bare 'unpin' is out, and no three-phrase form matches",
    "unpin the spec page": "the bare 'unpin' is out, and no three-phrase form matches",
    "please unpin": "the bare 'unpin' is out, and no three-phrase form matches",
    "unpin the project page": "the bare 'unpin' is out, and no three-phrase form matches",
    "unpin page": "the bare 'unpin' is out, and no three-phrase form matches",
    "unpin my page": "the bare 'unpin' is out, and no three-phrase form matches",
    "unpin the pinned page": "the bare 'unpin' is out, and no three-phrase form matches",
    "unpin our page": "the bare 'unpin' is out, and no three-phrase form matches",
}

#: Ordinary turns and the packs that they load. A change of a word list must
#: not move any of them.
CONTROLS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("create a task to call Ravi", ("projects",)),
    ("show my overdue tasks", ("projects",)),
    ("summarise my inbox", ("email",)),
    ("what is the weather today?", ()),
    ("write a poem about autumn", ()),
    ("show the sales pipeline", ("crm-records",)),
    # MT-1228 repair: a word that was too broad once loaded a pack for these.
    ("nudge the prospect about the proposal", ()),
    ("nudge the lead about the deal", ()),
    ("undo that email I just sent", ("email",)),
    ("undo that send", ()),
    ("revert that draft", ()),
    ("revert that deal update", ()),
    # AP-10a: a broad cue once loaded projects-waiting for these three turns.
    # A named ask ("ask ravi about this task") loads only projects by words. Layer (b)
    # offers projects-waiting, and projects-assistant holds both tools. No word list holds a name.
    ("what's waiting on me?", ()),
    ("which emails am I waiting on a reply for?", ("email",)),
    ("plan my day, I wait for the courier", ("calendar-day",)),
    ("what senders email me most about the crm deals", ("email", "crm-records")),
    # CO-11b (task 3563): the pin of a chat is a core tool of the orchestrator,
    # so these turns load no pack. A bare "unpin" once loaded projects-authority.
    ("unpin this chat", ()),
    ("pin this chat", ()),
    # AGA-11 review: a bare "our agents" or "my agents" once moved these turns.
    # "list my agents" is a phrase of the Agent Registry pack.
    ("assign this task to one of our agents", ("projects",)),
    ("email the status report to our agents", ("email", "projects-reports")),
    ("list my agents", ("agent-registry",)),
    # LOG-1: a question about a thing in a project, or of one, is no history of it.
    ("who created the task in the Launch project?", ("projects",)),
    ("who created the project report?", ("projects-reports",)),
    ("who deleted the deal for the Acme project?", ()),
    ("who deleted the comment on the task?", ("projects",)),
    ("who created the project template?", ("projects-structure",)),
    ("who created the project Launch report?", ()),
    ("who created the deal for the Acme project?", ()),
)


#: Task 4662: turns that name an access, a role, a right or a model tier, but
#: do not ask to read the member's settings. None of them loads the pack
#: ``settings``.
SETTINGS_NOT_ASKED: tuple[str, ...] = (
    "my access card", "restore my access", "my roles in the project",
    "my rights as a tenant", "model tier pricing", "set the model tier of this agent",
    "the llm settings of this workflow", "give Kim my permissions", "renew my access pass",
)


def _all_tools() -> list[tuple[str, str]]:
    return [(slug, name) for slug in sf.pack_slugs() for name in sf.SKILL_FAMILIES[slug]["tools"]]


def _chosen(words: str) -> tuple[str, ...]:
    turn = tp.PackTurn(ORG, SESSION, tp._member_part(MEMBER), 1, (), words, True, surface="")
    # FORGE-W4: with the pack that AGENT_CHAT_START_ORGS hides, as an org on it has.
    # TC-3b: and with the one that TEAM_CHATS_ORGS hides.
    # MAPS-1b-i: and with the one that MAPS_ORGS hides.
    return tp.choose(turn, allowed=EVERY | {tp.AGENTS_PACK, tp.TEAM_CHATS_PACK, tp.MAPS_PACK,
                                              tp.WA_GROUPS_PACK, tp.WA_ANSWERS_PACK},
                     base_tools=BASE).slugs


def holders(tool: str) -> set[str]:
    return {slug for slug in sf.pack_slugs() if tool in sf.SKILL_FAMILIES[slug]["tools"]}


def test_every_pack_tool_has_a_request() -> None:
    """The ratchet. A new pack tool fails here until a row says how a member
    asks for it. Mutation: add a tool to a pack family with no row -> red."""
    missing = [name for _slug, name in _all_tools()
               if not REQUESTS.get(name) and name not in TWO_STEP]
    assert not missing, f"no plain request for: {sorted(missing)}"
    assert not set(TWO_STEP) & set(REQUESTS)
    stale = sorted((set(REQUESTS) | set(TWO_STEP)) - {name for _s, name in _all_tools()})
    assert not stale, f"rows for tools that no pack holds: {stale}"


@pytest.mark.parametrize(("tool", "words"), [
    (tool, words) for tool, reqs in REQUESTS.items() for words in reqs])
def test_a_plain_request_loads_a_pack_that_holds_the_tool(tool: str, words: str) -> None:
    """The class fence. Mutation: remove a word from a pack, or move a tool to
    a pack that its request does not load -> that row is red."""
    slugs = _chosen(words)
    assert set(slugs) & holders(tool), (tool, words, slugs)


@pytest.mark.parametrize("tool", sorted(TWO_STEP))
def test_a_two_step_request_loads_crm_records_and_the_catalog_names_the_act(tool: str) -> None:
    """Mutation: drop the act from the catalog line of ``crm-more``, or add a word that
    loads it in one step (move the row to ``REQUESTS``) -> red."""
    words, act = TWO_STEP[tool]
    assert holders(tool) == {"crm-more"}, "only this pack may use the table"
    chosen = _chosen(words)
    assert "crm-records" in chosen and "crm-more" not in chosen, (words, chosen)
    assert act in tp.PACKS["crm-more"].when


def test_the_known_gaps_stay_listed_with_a_reason() -> None:
    """A gap that a word fixes must leave this list. Mutation: add the bare
    word -> the gap loads a pack -> red, and the list must shrink."""
    for words, reason in KNOWN_GAPS.items():
        assert reason and not [s for s in _chosen(words) if s.startswith("projects")], words


@pytest.mark.parametrize(("words", "slugs"), CONTROLS)
def test_an_ordinary_turn_keeps_its_packs(words: str, slugs: tuple[str, ...]) -> None:
    """Mutation: add a bare common word to a pack -> a control gains a pack."""
    assert _chosen(words) == slugs


def test_the_question_tools_are_routed_to_the_authority_pack_and_no_rule_refuses_them() -> None:
    """EA-18d review. Every phrasing loads ``projects-authority``. The plan rule
    no longer tells the model to refuse an answer. The authority pack says when
    to use the tools, and its catalog line names agent questions."""
    for words in REQUESTS["answer_agent_question"] + REQUESTS["agent_questions"]:
        assert "projects-authority" in _chosen(words), words
    plan = tp.PACKS["projects-plan"]
    assert "Never answer a question" not in plan.rules
    assert "answer_agent_question" in tp.PACKS["projects-authority"].rules
    assert "agent" in tp.PACKS["projects-authority"].when
    assert "answer to an agent" not in plan.when


@pytest.mark.parametrize("words", [
    "open a pull request on github", "push the branch to github",
    "clone the repo from github and fix the build",
])
def test_a_coding_turn_that_names_github_does_not_load_org_admin(words: str) -> None:
    """PAR-6a fix round: a bare "github" once loaded the admin tools. Mutation:
    add "github" back to ``_ORG_ADMIN_WORDS`` -> red."""
    assert tp.matched_layer("org-admin", words) is None, words
    assert "org-admin" not in _chosen(words)


@pytest.mark.parametrize("words", [
    "book a window seat on the flight to Pune", "reserve a seat at the conference",
    "how many seats does the meeting room have?",
])
def test_a_turn_about_a_seat_elsewhere_does_not_load_org_admin(words: str) -> None:
    """PAR-4d (task 3936): a bare "seat" is out of the words. Mutation: add
    "seat" or "seats" to ``_ORG_ADMIN_WORDS`` -> red."""
    assert tp.matched_layer("org-admin", words) is None, words
    assert "org-admin" not in _chosen(words)


@pytest.mark.parametrize("words", [
    "test the email rule", "load test the website", "the flow of the test", "test the flow rate",
    "test my flow meter", "test the contact form", "show the latest workflow news",
    "Test the email rule. Then open the workflow board", "test the form\nlist the workflow names",
    "test one two three four five six seven eight nine ten eleven workflow",
])
def test_a_test_of_another_thing_does_not_load_the_workflows(words: str) -> None:
    """Task 6794. Mutation: let the pattern cross a sentence, take more than ten words,
    or take a bare "flow" -> red."""
    assert "studio-workflows" not in _chosen(words), words


@pytest.mark.parametrize("part", [
    "test ", "test my ", "a ", "a", " ", ".", ". ", "test a-", "workflow ", "my flow x ", "test\"",
])
def test_the_pattern_of_a_workflow_test_is_linear(part: str) -> None:
    """Task 6794. 100,000 characters. Mutation: drop the bounds of the pattern -> red."""
    import time

    text = "test " + (part * (100_000 // len(part)))
    start = time.perf_counter()
    tp._WORKFLOW_TEST.search(text)
    assert time.perf_counter() - start < 2.0, part


def test_the_older_run_tool_sends_a_test_to_the_studio_tool() -> None:
    """Task 6794. A turn that loads no pack holds only ``run_workflow``, which runs the live
    version after one yes of the member (task 6820). Mutation: drop a line from its docstring
    -> red."""
    from orchestrator.workflow_tools import run_workflow

    text = " ".join((run_workflow.__doc__ or "").split())
    assert "for real" in text.split(".")[0] and "It can send messages." in text
    assert "It asks the member first." in text
    assert "Never for a test: use studio_workflow_run with safe." in text
    assert ("If it is not visible to you, say that no test can run here, and run nothing."
            in text)


def test_a_plain_test_is_a_safe_test_in_the_rules() -> None:
    """Task 6794. Mutation: drop the rule -> red."""
    rules = " ".join(tp.PACKS["studio-workflows"].rules.split())
    assert "When the member asks to test, send safe" in rules
    assert "Send draft only when the member asks for a real test that sends." in rules
    assert "A safe test sends nothing and shows no card." in (
        sf.SKILL_FAMILIES["studio-workflows"]["description"])


@pytest.mark.parametrize("words", SETTINGS_NOT_ASKED)
def test_a_turn_that_does_not_ask_for_my_settings_does_not_load_settings(words: str) -> None:
    """Task 4662. Mutation: put back the bare words "my access", "my roles",
    "my rights", "my permissions", "model tier" or "llm settings" -> red."""
    assert "settings" not in _chosen(words), (words, _chosen(words))


#: Review of task 5235: turns that name "my access" but are not about the
#: member's integrations. A bare "my access" loaded the people pack in each.
PEOPLE_NOT_ASKED = (
    "my access card", "restore my access", "renew my access pass",
    "I need my access reset on the vpn", "give Kim my access to the CRM",
    "mail Ravi that I lost my access to the drive",
)


@pytest.mark.parametrize("words", PEOPLE_NOT_ASKED)
def test_a_turn_about_other_access_does_not_load_people(words: str) -> None:
    """Mutation: put the bare "my access" back in ``_PEOPLE_WORDS`` -> red."""
    assert "people" not in _chosen(words), words


def test_a_plain_read_of_mail_history_does_not_add_email_setup() -> None:
    """HIST-3b (task 5383): "my email history with Anita" is a read of mail. It
    loads no setup pack. Mutation: add "email history" to the words of
    ``email-setup`` -> red."""
    assert "email-setup" not in _chosen("show my email history with Anita")
    assert "email-setup" in _chosen("extend the mail history of my mailbox")


#: WS-39 EM-5 (project_management_app.md §13.10.7): each sentence that names an
#: epic or a milestone, for an org on ``PROJECTS_PLAN_VIEW_ORGS``.
MILESTONE_REQUESTS: tuple[str, ...] = (
    "Make an epic for the launch",
    "Put these three tasks in a milestone",
    "Which milestones are late?",
    "Change the outcome of the Online booking milestone",
    "Delete the launch milestone",
    "Add a task to the epic",
    "Are our epics on track?",
)


@pytest.fixture
def milestones_on(monkeypatch):
    from acb_common import get_settings
    from acb_common.db import bind_tenant, release_tenant

    monkeypatch.setattr(get_settings(), "projects_plan_view_orgs", ORG)
    token = bind_tenant(ORG)
    yield
    release_tenant(token)


@pytest.mark.parametrize("words", MILESTONE_REQUESTS)
def test_an_epic_or_a_milestone_loads_the_plan_and_the_contract_packs(
    milestones_on, words: str,
) -> None:
    """Both packs load: the card of propose_plan, and set_epic_contract.
    Mutation: drop one word of ``MILESTONE_WORDS``, or one of the two packs."""
    assert holders("propose_plan") == {"projects-plan"}
    assert holders("set_epic_contract") == {"projects-authority"}
    assert {"projects-plan", "projects-authority"} <= set(_chosen(words)), _chosen(words)


def test_milestone_or_subproject_loads_the_pack_that_holds_the_answer(milestones_on) -> None:
    """"subproject" is a word of two more packs, so the authority pack has no
    room here. It needs none: the answer is a rule of the plan pack, and no
    write follows. Mutation: drop "milestone" from ``MILESTONE_WORDS``."""
    assert "projects-plan" in _chosen("Milestone or subproject?")
    assert "Milestone or subproject?" in tp.pack_rules(tp.PACKS["projects-plan"])


@pytest.mark.parametrize("words", [
    "We want online booking on the website", "What is at risk?",
    "Move the launch to 20 February", "The payment test passed",
])
def test_a_sentence_with_no_such_word_loads_no_plan_pack(milestones_on, words: str) -> None:
    """The words are too common, so §13.10.7 adds none. The model loads the pack:
    the catalog line of the pack names the act."""
    assert not {"projects-plan", "projects-authority"} & set(_chosen(words))
    line = tp.pack_when(tp.PACKS["projects-plan"])
    assert "milestone" in line and "at risk" in line


@pytest.mark.parametrize(("words", "slugs"), CONTROLS)
def test_an_ordinary_turn_keeps_its_packs_with_milestones_on(
    milestones_on, words: str, slugs: tuple[str, ...],
) -> None:
    assert _chosen(words) == slugs
