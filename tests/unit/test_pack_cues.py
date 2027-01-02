"""WS-67 OA-8f: the cues that tell the model WHEN to load a pack.

``project-docs/specs/one_assistant_context.md``, the note "As built, OA-8f".
The live run of OA-8e (2026-10-28) showed four misses:

* ``pm_new_tasks``: the Projects page loaded the core pack, and the model
  called ``create_task`` three times (three cards). It never loaded
  ``projects-bulk`` for ``create_tasks`` (one card).
* ``pm_miss``, ``pm_capacity_open``: the model loaded no pack, or loaded the
  core pack when planning was the need, and then handed the work to the
  Projects assistant.
* ``crm_miss``: the model answered "who did we speak to last" with the 12 CRM
  reads that the base already holds. That is no product miss. The check of
  the harness expected ``crm-records``, which holds the writes and the
  timeline. The ``when`` line of the pack now says so.

Each text is pinned here, and each test names its mutation (R7).

Run: ``uv run pytest tests/unit/test_pack_cues.py -q``.
"""
from __future__ import annotations

import re

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from acb_skills import skill_families as sf
from acb_skills import tool_packs as tp

#: The line of each pack, in the member's terms. A change here is a reviewed
#: change of what the model reads in every call of ``load_skill_tools``.
WHEN = {
    "email": "Load for mail: read, search, summarise, reply, send, forward, send later, drafts, follow-ups, my inbox.",
    "email-setup": "Load to set up mail: rules, settings, knowledge, writing style, senders and categories.",
    # WS-CRM CRM-M1: the pack holds the read of the CRM Change history, so
    # its line names it. "A record's" left the line to stay under 130.
    "crm-records": (
        "Load to change deals, leads and contacts, or to read a timeline or CRM change history. "
        "Plain reads of the pipeline need no load."),
    # CRM-FORMS WF-6a (task 5905): the web forms, of the same owner. WF-4 (task
    # 5900): a landing page is a form with parts around it.
    "crm-forms": (
        "Load to make, change, publish, embed or read a web form or a landing page that "
        "captures leads, or its submissions."),
    "projects": (
        "Load for tasks, projects and my work: find, create, update, assign and complete. "
        "Also for a question on a named project or task."),
    # SW-43c: the plan pack holds the change of an answer to an agent.
    "projects-plan": "Load for team load, capacity, a timeline, a plan from a goal, task links, repeats, project settings or to change an unread answer.",
    "projects-structure": "Load to change statuses, task types, custom fields, tags, project access, saved views or project templates.",
    "projects-bulk": "Load for new projects or sub-projects, many tasks at once, and to archive, delete, move, merge, attach, watch, nudge or undo.",
    "projects-reminders": (
        'Load for "remind me", or to list, move, snooze or resolve a reminder (not a task). '
        "Also my areas, task inbox and notifications."),
    "projects-reports": "Load for a status report, saved reports, who gets a report and when, or to export tasks.",
    # SP-8a and WS-39 LP-1a share the authority pack.
    # SF-2: a known bug. AGA-11: the agents at work and their runs.
    "projects-authority": "Load for agents at work, their runs and questions, a project's authority page or update, an epic contract or a known bug.",
    # WS-39 SP-5a: the cycles pack.
    "projects-cycles": "Load for cycles (sprints): to list, plan, fill, start or close one, or for the history of a project and who changed it.",
    # SW-18d: the waiting pack holds approve_agent_work, so its line names it.
    "projects-waiting": "Load to ask a member about a task, wait on someone, withdraw an ask, or approve or send back agent work that waits for review.",
    # FORGE-W4: the coding agents of the member. Hidden off AGENT_CHAT_START_ORGS.
    "projects-agents": "Load to start a coding agent on a machine of the member, to see the agents that work, or to stop one.",
    # CAL-1a: the day planner pack.
    "calendar-day": (
        "Load to rebuild the day, start or close it, block time, set the One Thing, roll over, or change calendar settings and day rules."),
    # P-1b (task 3922): the task from a mail.
    "mail-tasks": "Load to make a task from an email, or from a reply that the member sent.",
    # CAL-6a (task 1680): the two reads of the saved day.
    "calendar-day-state": "Load to read the saved day (the One Thing and the seeded tasks) or the roll-over log.",
    # STU-G1: the Studio builder pack. STU-B2c-2b adds the record write tools,
    # so the line says "read and change". STB-6a adds the workflow reads.
    # WS-67 TS-1b: the core builds an app, and studio-more holds the rest.
    "studio": (
        "Load for AI Studio, or a new tracker, register, log or approval flow: offer a small app first, then build and publish it."),
    "studio-more": (
        "Load for AI Studio: manage skills, ready apps, delete an app, read workflows, "
        "or read and change the records of a package."),
    # STU-J2b-3a: the dark approval pack of the studio owner. It loads by its own words.
    "studio-approvals": "Load to ask for, list, approve or reject the approval of an AI Studio app version for the organization.",
    # STB-6b: the small pack of the workflow writes, of the studio owner.
    # PAR-8a: the pack holds each act of the Workflows app.
    "studio-workflows": (
        "Load to safe test or run a workflow, read its runs, make, change or delete it, its code modules, or to publish or pause it."),
    # STU-AF10b-3 (task 3292): the one-tool pack of the saved views, of the studio owner.
    "studio-views": (
        "Load to list, save, rename, share or delete the saved views of a Studio app."),
    # WS-STU G16a (task 4787): the two-tool pack of the code files, of the studio owner.
    "studio-code": "Load to read or change the code files of a custom screen of a Studio app.",
    # WS-STU LOOK-4c-1 (task 5074): the one-tool pack of the look check, of the studio owner.
    "studio-look": (
        "Load to check the look of the first page of a Studio app against the look rubric."),
    # WS-STU STU-LOGO (task 5588): the one-tool pack of the app logo, of the studio owner.
    "studio-logo": "Load to make or replace the logo of a Studio app.",
    "studio-art": "Load to make or remove an icon, a banner or a picture of a Studio app.",
    # WS-STU BRAIN-4a (task 6662): the one-tool pack of the saved versions, of the studio owner.
    "studio-history": (
        "Load to list or restore the saved versions or the data backups of a Studio app, or to back up its data."),
    # WS-STU SHARE-3a-3b (task 6701): the one-tool pack of the people of an app, of the same owner.
    "studio-people": "Load to see who can use a Studio app, share or unshare it with people, or give a role in it.",
    # WS-STU J7-CHAT (task 5031): the one-tool pack of who writes code, of the same owner.
    "studio-writers": "Load to see or change who can write code in AI Studio, or to pause or resume all code.",
    # TOF-3a F12c: the small pack of the repair of a skill, of the studio owner.
    "studio-repair": "Load to fix a skill that failed, or to undo the newest version of a skill.",
    # WS-STU J2d: the small pack of the share of a skill, of the studio owner.
    "studio-share": (
        "Load to share a skill with the organization, end its share, or approve or reject "
        "a skill share."),
    # PAR-5 (task 3108): the member's settings, of the pack-only owner settings-keeper.
    # SW-31c (task 1531): the agent guidance joined the settings pack. Task 4662: the read of my access and of the AI tiers.
    "settings": (
        "Load to read or change your look, time zone, starred apps, number system, "
        "profile, logo, access, AI tiers or agent guidance."),
    # PAR-9 (task 3950): the small pack of the Custom Apps, of the studio owner.
    "studio-apps": (
        "Load to read, change, publish, share or pin a Custom App of the App Workshop, its "
        "files or its stored data."),
    # PAR-2a (task 3102): the members of the org. PAR-4a (task 3107): the groups,
    # the roles, the overrides and the name of the org. PAR-6a (task 3109): the
    # Integrations. PAR-4d (task 3936): the seats.
    "org-admin": (
        "Load for org members, seats, sign-in requests, groups, roles, overrides or name, or "
        "integrations, MCP servers, plugins, GitHub."),
    # P-5b-1 (task 3114): the dark people pack of the same owner. P-5b-2 (task
    # 3943) added the changes of your own row and your absences. P-5b-5 (task
    # 3946) added the send of my brief. ACC-3c (task 5235) added my integrations.
    "people": (
        "Load for the people directory, your row, changes or absences, a colleague's "
        "work, Reach preview, my brief or my integrations."),
    # P-1c (task 3923): the dark calendar-connections pack of the same owner.
    "calendar-connections": (
        "Load to sync a connected Google or Outlook calendar now, or to show or hide "
        "your tasks in it."),
    # Task 3963: the notes pack of the same owner. Task 4271 added the reads of one meeting.
    "notes": (
        "Load for your meetings, transcripts, notes, actions, agenda or notetaker, "
        "or Note Taker settings, copilot instructions, glossary."),
    # TC-3b (task 6037): the team-chats pack of the same owner.
    "team-chats": (
        "Load for what people said, promised, asked or decided in a WhatsApp group or "
        "chat, or for the daily summary of the groups."),
    # PAR-11 part a (task 4012): the dark chat-threads pack of the same owner.
    # PAR-11 part b (task 4013): and who is in a chat.
    "chat-threads": (
        "Load to list, rename, archive, restore, delete or move a chat, make a topic, "
        "or see or change who is in a chat."),
    # PAR-11c (task 4014): the dark chat-files pack of the same owner.
    "chat-files": (
        "Load to list the files of this chat, see the history of a file, or save, delete or "
        "move a file."),
    # Task 3970: the agent-registry pack of the same owner.
    "agent-registry": (
        "Load for the Agent Registry, the mutation queue, the office roster, the AI cost, "
        "the run history, the machines or an agent avatar."),
    # CRX-1b (task 2734): the dark pack of the modules that a company makes. The catalog
    # names it only to an org on CRM_MODULES_ORGS (``hidden_packs``, ``packs_on``).
    "crm-modules": "Load to make a module of the company's own in the CRM, or to add a record to one.",
    "crm-funnel": "Load to read where leads or deals drop off in the CRM, step by step.",
    # WF-3c (task 6092): dark, off CRM_FORM_DRAFT_ORGS.
    "crm-form-drafts": (
        "Load to publish the changes of a live web form, or to go back to an old version of one."),
    # CRX 10f-1 (task 6199): dark, off CRM_PRICES_ORGS.
    "crm-prices": "Load to read the catalog products, or to read, add or change the price of one.",
    # CRX 10g-4 (task 7297): dark, off CRM_QUOTES_ORGS.
    "crm-quotes": "Load to see or make a quote of a deal, or to set the GST rate or HSN code of a product.",
    # RSA-2a (task 4564): dark, off SPECIALISTS_RETIRED_ORGS.
    "crm-setup": (
        "Load to set up the CRM: stages, lost reasons, the fields of its forms, business "
        "rules or settings."),
    "crm-mapping": (
        "Load for the Zoho field map of the CRM, its mapping plans, its AI analysis or its "
        "set-up questions."),
    "crm-sync": "Load for the Zoho sync of the CRM: its state, a sync now, or the move away from Zoho.",
    "crm-more": (
        "Load for a CRM record delete, contacts of a deal, a module record, a "
        "rename of a record type, CRM views, digests or record counts."),
    # STU-MAPS MAPS-1b-i (task 6256): dark, off MAPS_ORGS. No route words (task 6297).
    # Task 6440: a map of India loads the pack, and no file draws a border by hand.
    "maps": "Load for a map: places, figures by region, or India, its states and districts. Never draw a border in a file.",
    # TC-WA-3b (task 6231): hidden off TEAM_CHATS_CONNECT_ORGS.
    "whatsapp-groups": (
        "Load for an admin who wants to link or unlink a WhatsApp group of the company, or to "
        "see which groups can be linked."),
    # Task 6764: hidden off TEAM_CHATS_REPLY_ORGS.
    "whatsapp-answers": (
        "Load to let Mira answer in a WhatsApp group, to pause her there, or to say who a "
        "person of a group is."),
}


def test_each_pack_has_its_when_line() -> None:
    """Mutation: empty the ``when`` of one pack → its catalog line falls back to
    the long summary → red. Mutation: change a word of a line → red."""
    assert set(WHEN) == set(tp.PACKS)
    for slug, line in WHEN.items():
        assert tp.PACKS[slug].when == line, slug


def test_the_catalog_line_is_the_when_line_and_is_short() -> None:
    """The catalog rides in every call, so a line stays short. Mutation: the
    catalog uses the summary again → the line is 100+ characters longer → red."""
    for slug, line in WHEN.items():
        entry = tp.catalog([slug])
        assert entry.startswith(f"- {slug}: {line}"), entry
        summary = str(sf.SKILL_FAMILIES[slug]["summary"])
        assert summary not in entry
        assert len(line) <= 130, (slug, len(line))
        assert line.startswith("Load "), slug


def test_the_lines_use_the_members_words() -> None:
    """The cue is in the member's terms: deals, leads, tasks, projects, mail.
    Mutation: write a tool name in a line → red."""
    text = " ".join(WHEN.values()).lower()
    for word in ("deals", "leads", "pipeline", "tasks", "projects", "my work", "mail", "inbox"):
        assert word in text, word
    names = set().union(*(set(sf.SKILL_FAMILIES[s]["tools"]) for s in WHEN))
    for name in sorted(n for n in names if "_" in n):  # a plain word may be a tool too
        assert re.search(rf"\b{re.escape(name)}\b", text) is None, name


def test_the_load_tool_description_carries_the_lines() -> None:
    """The tool the model reads holds the catalog, so the cue rides in each call.
    Mutation: format the description without the catalog → red."""
    tool = tp.load_tool(tuple(WHEN))
    description = str(getattr(tool, "description", ""))
    for slug, line in WHEN.items():
        assert f"- {slug}: {line}" in description, slug


def test_the_crm_line_says_that_plain_reads_need_no_load() -> None:
    """The base holds 12 CRM reads, and a question such as "Who at Orbit did we
    speak to last?" needs none of the pack. The line says so, so a harness
    check that expects ``crm-records`` there is a check problem. Mutation: drop
    the sentence → the model loads a pack for a read it already can do → red."""
    assert "Plain reads of the pipeline need no load." in tp.PACKS["crm-records"].when
    base_reads = {"crm_list_records", "crm_get_record", "crm_list_pipelines", "crm_aggregate"}
    pack_tools = set(sf.SKILL_FAMILIES["crm-records"]["tools"])
    assert not base_reads & pack_tools, "the base reads are not in the pack"


# ── The bulk rule ───────────────────────────────────────────────────────────

BULK_RULE = (
    "- For two or more new tasks at once, make the set in one step, so the member\n"
    "  sees one card. When load_skill_tools offers the pack projects-bulk, load it.\n"
    "  Else give the set to projects-assistant with call_agent. Do not make the\n"
    "  tasks one by one.\n"
)


def test_the_core_projects_rules_send_many_tasks_to_the_bulk_pack() -> None:
    """The core rules say: for two or more tasks at once, load ``projects-bulk``
    and use ``create_tasks`` (one card). Mutation: drop the bullet, or name
    ``create_task`` for the set → red."""
    assert BULK_RULE in tp._PROJECTS_RULES
    rules = tp.PACKS["projects"].rules
    assert "projects-bulk" in rules and "projects-assistant" in rules and "one card" in rules
    # The core rule names no tool of another pack (test_tool_packs_registry).
    assert "create_tasks" not in rules
    assert "create_tasks" in sf.SKILL_FAMILIES["projects-bulk"]["tools"]


def test_the_bulk_rule_reaches_the_persona_of_a_run_that_holds_the_core_pack() -> None:
    """The rule rides in the persona, not only in the registry. Mutation: build
    the persona without the core rules → red."""
    persona = tp.persona_for("Base persona.\n", [("projects", False)], {})
    assert BULK_RULE in persona


@pytest.mark.parametrize(("label", "base", "bulk_offered"), [
    # MT-1228: projects-bulk lost the 7 reminder tools (28 to 21), so it fits at
    # the two real bases. The 70 case keeps the "not offered" path under test.
    ("real base, trim off", 61, True),
    ("org on the CRM list, trim off", 64, True),
    # PJP-2: the Projects owner is reached when one pack fits, and a pack that
    # does not fit stays on offer: its load fails on the cap and opens the
    # hand-off (LOAD_NO_PATH, project_planning.md §3.3).
    ("a larger base, trim off", 70, True),
    ("trim on", 52, True),
])
def test_the_bulk_rule_has_a_path_at_each_real_base(
    label: str, base: int, bulk_offered: bool,
) -> None:
    """With the core pack held (23 tools) and the load tool (1), the plan offers
    ``projects-bulk`` only at the trimmed base. Where it is not offered, the
    rule sends the set to ``projects-assistant``, and the specialist stays
    while the core pack is held alone. Mutation: the rule says "load
    projects-bulk" with no else → the text pin fails. Mutation: lift the cap
    check from the plan → ``projects-bulk`` is offered at 61 → red."""
    plan = tp.plan_loader(
        set(tp.PACKS), ["projects"], current=base + 1 + 23, removable={"projects-assistant": 1})
    assert ("projects-bulk" in plan.offered) is bulk_offered, (label, plan.offered)
    assert "projects-assistant" not in plan.via_loader or bulk_offered, label
    assert "call_agent" in tp.PACKS["projects"].rules


def test_the_email_when_lines_keep_the_cues_of_run_4() -> None:
    """A turn with no pack word ("What follow-ups am I waiting on?") reaches the
    pack through the catalog, so the line keeps the words that OA-7h run 4
    measured. Mutation: drop "follow-ups" or the bare "send" from the ``email`` line → red."""
    mail = tp.PACKS["email"].when.lower()
    for word in ("follow-ups", "forward", "send", "send later", "summarise"):
        assert word in mail, word
    setup = tp.PACKS["email-setup"].when.lower()
    for word in ("settings", "knowledge", "rules", "writing style"):
        assert word in setup, word
