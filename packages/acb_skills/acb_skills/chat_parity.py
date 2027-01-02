"""The chat parity table: each UI action, and the chat tool that does it.

Spec: ``project-docs/specs/chat_parity.md`` (P-0 of the chat parity epic,
Metorite task 1238). The owner's rule, 2026-11-01: each action that a member
can do by a click in the app is also possible from the chat.

**An action** is one request that the control plane can send to its BFF: a
verb and a path under ``/api/``, with ``{}`` for each id. The fence
``tests/unit/test_chat_parity.py`` reads every request of the UI from the
TypeScript source. It holds each one to exactly one decision:

* :data:`COVERED` names the chat tool that sends the same request to the
  gateway. The fence reads the tool's own source and checks that it names
  that gateway route. :data:`ALSO` names the other tools of a covered
  request that more than one tool sends, and the fence checks each one too.
* :data:`EXEMPT` names a kind from :data:`EXEMPT_KINDS` and a reason. It is
  only for a request that is not a member's act in any sense, or for a read
  that the owner keeps in the UI (the kind ``operator-ui``).
* :data:`DEBT` names the wave that will give the chat a tool. The count of
  each app may only go down (:data:`DEBT_CEILING`).
  :data:`DEBT_HALF_PAID` names the chat tool of one act of a DEBT row whose
  one UI action holds two acts. That row stays debt.

Three apps keep their own tables, and this module does not copy them:

* **Projects.** Fence F3 holds each method of the Projects client
  (``skill_projects.manifest.UI_ACTIONS``, ``UI_EXEMPT``, ``UI_PLANNED``). A
  request to ``/api/projects/...`` from any other file takes its decision
  from the Projects manifest row of its route.
* **Knowledge.** A request to ``/api/knowledge/...`` takes its decision
  from the Knowledge manifest row (``acb_skills.knowledge_manifest``).
* **CRM.** A request to ``/api/crm/...`` takes its decision from the CRM
  manifest row (``acb_common.app_manifests.crm``, WS-CRM CRM-M2a). The fence
  of that table is ``tests/unit/test_crm_ui_actions.py``.

A row here for a route of those three apps is allowed only where the manifest
gives no built tool, for example a route of the day planner that a Tasks
tool reaches.

This module is data. It imports nothing, so any reader can load it.
"""

from __future__ import annotations

__all__ = [
    "ALSO",
    "APPS",
    "APP_OF",
    "APP_PAGE",
    "COVERED",
    "DEBT",
    "DEBT_CEILING",
    "DEBT_HALF_PAID",
    "EXEMPT",
    "EXEMPT_KINDS",
    "F3_FILES",
    "P0_CEILING",
    "TOOL_SOURCES",
    "UNREAD_CEILING",
    "WAVES",
    "app_of",
]

#: An app of the control plane -> its name for a person.
APPS: dict[str, str] = {
    "projects": "Projects",
    "tasks": "Tasks",
    "calendar": "Calendar",
    "email": "Email",
    "crm": "CRM",
    "notes": "Notes",
    "whatsapp": "WhatsApp",
    "people": "People",
    "knowledge": "Knowledge",
    "memory": "Memory",
    "workflows": "Workflows",
    "apps": "Custom Apps",
    "agents": "Agent Registry",
    "chat": "Chat",
    "shell": "Shell, Home and approvals",
    "settings": "Settings and the assistant profile",
    "admin": "Admin, members and billing",
    "integrations": "Integrations",
    "studio": "AI Studio",
    "team_chats": "Team chats",
}

#: An app -> the live page where its member does the acts that no chat tool does
#: yet (PAR-1, ``chat_parity.md`` §6). When a member asks for an act that has no
#: tool, the chat opens this page with ``show_in_app`` and says what to press.
#: ``None`` is an app with no live page (its pane is a preview pane in ``nav.ts``),
#: so the chat says that there is none. ``test_chat_parity.py`` holds each page
#: equal to ``orchestrator.in_app_path`` (an admin may open it) and holds the
#: ``None`` apps to the apps with no live pane: an app that goes live needs a page.
APP_PAGE: dict[str, str | None] = {
    "projects": "/projects",
    "tasks": "/projects",  # My work is a section of Projects; /tasks redirects there
    "calendar": "/calendar",
    "email": "/email",
    "crm": "/crm",
    "notes": None,  # preview in nav.ts
    "whatsapp": None,  # preview in nav.ts (D241.14, QW-4)
    "people": "/people",
    "knowledge": "/knowledge",
    "memory": None,  # preview in nav.ts
    "workflows": "/studio",  # apps, workflows and skills are one library (D179)
    "apps": "/studio",
    "agents": None,  # the Agent Registry is an operator concern, preview in nav.ts
    "chat": "/chat",
    "shell": "/",
    "settings": "/settings/appearance",
    "admin": "/settings/organization",
    "integrations": "/integrations",
    "studio": "/studio",
    "team_chats": "/team-chats",  # live in nav.ts since 2026-12-11 (TC-L1, task 6161)
}

#: A BFF path prefix -> its app. The longest prefix that matches wins.
APP_OF: tuple[tuple[str, str], ...] = (
    ("/api/projects/my/calendar", "calendar"),
    ("/api/projects/my/reminders", "calendar"),
    ("/api/tasks/calendar", "calendar"),
    ("/api/calendar", "calendar"),
    ("/api/projects/my", "tasks"),
    ("/api/tasks/people", "people"),
    ("/api/tasks", "tasks"),
    ("/api/projects", "projects"),
    ("/api/email", "email"),
    ("/api/crm", "crm"),
    ("/api/notes", "notes"),
    ("/api/whatsapp", "whatsapp"),
    ("/api/me/whatsapp-link", "whatsapp"),
    ("/api/people", "people"),
    ("/api/me/reach", "people"),
    # ACC-3b (task 4093): the integrations of the My access tab of People.
    ("/api/me/integrations", "people"),
    # ORG-USAGE-3a (task 6261): the member's own usage page, Your usage, and its
    # check. It is the usage report of Organisation (launch_surface.md section
    # 12), so its debt sits with the admin read of the same counts. It is not
    # in `settings`, because three fences pin the settings ceiling at 0
    # (test_chat_parity.py and test_guidance_chat_tools.py).
    ("/api/me/usage", "admin"),
    ("/api/knowledge", "knowledge"),
    ("/api/memory", "memory"),
    ("/api/chat/memories", "memory"),
    ("/api/workflows", "workflows"),
    ("/api/apps", "apps"),
    ("/api/agent/chat", "chat"),
    ("/api/agent/cancel", "chat"),
    ("/api/agent/respond-input", "chat"),
    # projects_ai_chat.md §31 VOX-1: the mic of the composer.
    ("/api/agent/transcribe", "chat"),
    ("/api/agent/workspace", "chat"),
    ("/api/agent/artifacts", "chat"),
    ("/api/agent", "agents"),
    ("/api/observability", "agents"),
    # MCAP-3 (task 4490): the Machines panel of the Agents map reads the machine record.
    ("/api/agent-machines", "agents"),
    ("/api/chat", "chat"),
    ("/api/models", "chat"),
    ("/api/feedback", "chat"),
    ("/api/artifacts", "chat"),
    ("/api/documents", "chat"),
    ("/api/shell", "shell"),
    ("/api/brief", "shell"),
    ("/api/push", "shell"),
    ("/api/health", "shell"),
    ("/api/actions", "shell"),
    ("/api/settings", "settings"),
    # SW-31b: Settings, Agents, Guidance. The gateway serves `/agent-guidance`.
    ("/api/agent-guidance", "settings"),
    ("/api/auth", "settings"),
    ("/api/accounts", "settings"),
    ("/api/admin", "admin"),
    ("/api/billing", "admin"),
    ("/api/org", "admin"),
    ("/api/signup", "admin"),
    ("/api/integrations", "integrations"),
    ("/api/agent-access", "integrations"),
    ("/api/agent-kit", "integrations"),
    # WS-STU. The gateway serves `/studio` (STU-B1). The skill creator sends to it (STU-F2b).
    ("/api/studio", "studio"),
    # TC-4 (task 6038): the page Team chats. The gateway serves `/team-chats`.
    ("/api/team-chats", "team_chats"),
    # STU-MAPS 11c (task 6242): the one map part of the shell. MAPS-1a (task 6249)
    # serves `/maps` through `src/app/api/maps/[[...path]]/route.ts`.
    ("/api/maps", "shell"),
    # USG-2 (task 7035): the app shell records which module is on the screen.
    ("/api/usage", "shell"),
)


def app_of(path: str) -> str | None:
    """The app of a BFF path, or ``None`` when no prefix holds it."""
    best = ""
    found: str | None = None
    for prefix, app in APP_OF:
        if (path == prefix or path.startswith(prefix + "/")) and len(prefix) > len(best):
            best, found = prefix, app
    return found


#: A wave of the epic -> what it gives the chat, the apps it covers, and the
#: Metorite tasks of the board that build it (PAR-1b, task 3100). A wave with no
#: task is a wave that nobody builds, so ``test_chat_parity.py`` refuses it. A
#: wave that splits into slices lists the task of each slice.
#: P-1 is the next slice: P-1a (task 3112), P-1b (task 3922) and P-1c (task 3923).
#: The epic sets the order of the waves after it.
WAVES: dict[str, tuple[str, tuple[str, ...], tuple[int, ...]]] = {
    "P-1": ("Calendar and Tasks", ("calendar", "tasks"), (3112, 3922, 3923, 5000, 5071, 5919)),
    "P-2": ("Email", ("email",), (3111, 3919, 3918, 2182)),
    # P-3 (task 3678): task 3951 built the add and change of the CRM set-up (CRM-M2e).
    # Task 3954 built the suggestions of the field map and the AI analysis.
    # Task 3953 built the Field map and the mapping plan (CRM-M2f, CRM-M2i).
    # Task 3955 built the open setup questions (CRM-M2h, six of nine rows).
    # Task 3994 built the delete of a stage and a lost reason, and the order.
    # Task 3955 (P-3e) then built the last three question rows.
    # Task 3952 built the Field studio and the lead conversion map (nine rows).
    # Task 3956 (P-3f) built the business rules, the saved views and the
    # digests (nine rows). Task 3957 (P-3g) built the delete of a record, the
    # module timeline and edit, and the deal contacts, and exempted the CSV
    # export (six UI actions). Task 3958 (P-3h) built the reads of the Zoho
    # connection and the sync, Sync now and the hold of one module, and by the
    # owner answer e060acd8 named disconnect_integration on the disconnect and
    # made the stage import class X (seven rows). Task 3959 (P-3i) built the
    # reads of the cutover preview and status, the settings and the record
    # counts, and the rename of the record types (five rows). It then made the
    # cutover start, the switch, the reset and the settings PATCH class X.
    # Task 7297 (CRX 10g-4) builds the two tools of the quotes of a deal.
    "P-3": ("CRM", ("crm",), (3678, 3951, 3954, 3953, 3955, 3994, 3952, 3956, 3957,
                              3958, 3959, 7297)),
    "P-4": ("Notes and WhatsApp", ("notes", "whatsapp"), (3113,)),
    # P-5b (task 3114) splits into P-5b-1 (3114) and P-5b-2 to P-5b-6 (3943 to 3947).
    # ACC-3c (task 5235) pays the read of My access integrations that ACC-3b added.
    "P-5": ("People, Knowledge and Memory", ("people", "knowledge", "memory"),
            (3105, 3114, 3943, 3944, 3945, 3946, 3947, 5235)),
    # Task 3970 (PAR-10 part a) built the reads and the avatar write of the Agent
    # Registry. PAR-10b-1 (task 4018) built the skills write and the rename. Task
    # 4818 holds the other writes and the diff read, which wait for the owner.
    # PAR-10b-2a (task 4834) built the register, the pull and the remove.
    # PAR-10b-2b (task 4835) built the reject, the re-mutate, the delete and the
    # dismiss of the self-mutation queue, and made the diff read operator-ui.
    # MCAP-4 (task 4491) built the read of the agent machines and their room.
    "P-6": ("Workflows, Custom Apps and the Agent Registry", ("workflows", "apps", "agents"),
            (3115, 3903, 3950, 3970, 4018, 4491, 4818, 4834, 4835, 6794, 7143)),
    # PAR-11 part a (task 4012): the chat list of the member, in the pack chat-threads.
    # PAR-11 part b (task 4013): who is in a chat, in the same pack.
    # PAR-11 part c (task 4014): the files of this chat, in the pack chat-files.
    # STU-MAPS MAPS-2 (task 6250): task 6297 builds the chat tool `map_route`, which pays the route of a screen.
    "P-7": ("Chat threads and the shell", ("chat", "shell"), (3115, 3903, 4012, 4013, 4014, 6297, 2227)),
    # Task 4662: the read of the member's own access and of the AI tiers, in the
    # pack settings. PAR-14 (task 5117): the five deletes of the assistant profile.
    # CON-6 (task 7093): the draft of the company details from an old quote.
    "P-8": ("Settings, Admin and Integrations", ("settings", "admin", "integrations"),
            (3102, 3925, 3107, 3935, 3936, 3108, 3109, 3932, 3990, 4662, 5117, 7093)),
    # PAR-12 (task 4129): Keep, Restore, the version read and the tool gaps.
    # PAR-9b (task 4816): the install POST of the consent screen.
    # STU-G16c-2 (task 5162): the files read and save of G8c, paid by the tools of G16a.
    "P-9": ("AI Studio", ("studio",), (3115, 4129, 4816, 4787, 5162, 6698, 6734, 6863, 6981)),
    # TC-3b (task 6037, team_chats.md section 6): the pack team-chats. Its first three tools read,
    # so they cover three of the six rows. No task pays the change and the remove of a group, and
    # no task pays the read of What happened (TC-5b). TC-WA-3b (task 6231) pays the groups, the
    # link and the unlink of Connect WhatsApp (TC-WA-3, task 6218). TC-9b (task 6321) adds
    # the day of the groups, a fourth read. Task 6764 paid the eight rows of Mira's answers.
    "P-10": ("Team chats", ("team_chats",), (6037, 6231, 6321, 6764)),
}

#: The kinds of a request that is not a member's act. An exemption names one.
EXEMPT_KINDS: dict[str, str] = {
    "oauth": "An OAuth redirect, consent or callback. The provider needs the browser.",
    "download": "A file stream for a download, a preview or a picture. The chat reads the record.",
    "stream": "A live stream or a poll that refreshes a view. The chat reads the same data.",
    "webhook": "A call that a provider or a machine makes, not a member.",
    "health": "A health ping or a probe of the session.",
    "session": "Sign-in, sign-up, sign-out or a switch of account. The browser owns its session.",
    "chat": "The chat's own transport: a turn, a stop, an answer to a card, the saved thread.",
    "secret": "The member types a password, a key or a token. A secret never goes through the chat.",
    # PAR-13a (task 4928): the owner added this kind (answer cb7b2e30).
    "device": "An act of one device: only the browser holds the push address and its key. A chat "
              "turn runs on the server and cannot subscribe that browser.",
    # PAR-13c (task 5006): the owner added this kind (answer 5072291e on task 4920).
    "file-upload": "The bytes of a file come from the member's device, through a file picker or "
                   "the chat paperclip. A model cannot hold the bytes of a file.",
    # PAR-13b (task 4948): the owner added this kind (ruling 2, answer 144a6c64 on task 4920).
    "member-only": "Only the member does this act, in the app, and never an agent. It sets the "
                   "agent's own access, makes a credential, or is the yes of a person to work "
                   "that an agent prepared.",
    # Owner answer e9ef8df1 on task 4818 (chat_parity.md section 7, item 22).
    "operator-ui": (
        "An operator read that stays in the UI by an owner decision, because the chat cannot "
        "show it safely, such as a code diff that no pattern can prove free of a secret."
    ),
}

#: The Projects client files. Fence F3 holds their methods, so this fence
#: does not hold their requests a second time.
F3_FILES: tuple[str, ...] = (
    "app/projects/lib/api.ts",
    "app/projects/lib/importApi.ts",
    "app/projects/lib/export.ts",
)

#: The Python files that hold chat tools that call the gateway over HTTP.
#: The fence reads the paths that each tool function names, and the paths of
#: the helpers of its module that it calls.
TOOL_SOURCES: tuple[str, ...] = (
    "apps/agents/agent-email-assistant/agents.py",
    "apps/agents/agent-crm/agents.py",
    "apps/agents/agent-whatsapp-assistant/agents.py",
    "apps/skills/skill-my-tasks/skill_my_tasks/core.py",
    "packages/acb_skills/acb_skills/chat_pin_tools.py",
    # PAR-11 part a (task 4012): the chat-threads pack sends the routes of the chat list.
    "packages/acb_skills/acb_skills/chat_thread_tools.py",
    # PAR-11 part b (task 4013): the same pack sends the routes of the room.
    "packages/acb_skills/acb_skills/chat_room_tools.py",
    # PAR-11 part c (task 4014): the chat-files pack sends the routes of the Files panel.
    "packages/acb_skills/acb_skills/chat_workspace_tools.py",
    "packages/acb_skills/acb_skills/crm_tools.py",
    # PAR-9 (task 3950): the studio-apps pack sends the routes of the Custom Apps.
    "packages/acb_skills/acb_skills/custom_app_tools.py",
    # PAR-8b: the Home tools send the shell routes, the brief and the test push.
    "packages/acb_skills/acb_skills/home_tools.py",
    # NDG-6 (task 7008): the pause of the nudges sends the Reach pause routes.
    "packages/acb_skills/acb_skills/reach_tools.py",
    # SEM-8: ``org_facts`` sends the verified-question routes of the CRM.
    "packages/acb_skills/acb_skills/org_facts_tools.py",
    # PAR-2a: the org-admin pack sends the admin routes of the Members tab.
    "packages/acb_skills/acb_skills/org_admin_tools.py",
    # PAR-4a: the groups, roles, overrides and name of the org, in the same pack.
    "packages/acb_skills/acb_skills/org_admin_more_tools.py",
    # WN-6 (task 7157): the invite of the team to WhatsApp sends its two admin routes.
    "packages/acb_skills/acb_skills/whatsapp_team_tools.py",
    # PAR-6a: the org-admin pack sends the routes of the Integrations app.
    "packages/acb_skills/acb_skills/integrations_admin_tools.py",
    # P-5b-1: the people pack sends the People routes and the two Reach reads.
    # P-5b-5: it sends the brief of Reach too.
    "packages/acb_skills/acb_skills/people_tools.py",
    # Tasks 3963 and 4271: the notes read tools send the Notes routes. They read only.
    "packages/acb_skills/acb_skills/notes_read_tools.py",
    # Task 4117: the four writes of the notes pack, each after one card.
    "packages/acb_skills/acb_skills/notes_write_tools.py",
    # Task 4345: the seven meeting writes of the notes pack, each after one card.
    "packages/acb_skills/acb_skills/notes_meeting_write_tools.py",
    # Task 4645: the create, the delete and the two action decisions of the notes pack.
    "packages/acb_skills/acb_skills/notes_meeting_lifecycle_tools.py",
    # Task 4727: the AI question of the notes pack.
    "packages/acb_skills/acb_skills/notes_ai_tools.py",
    # Task 3970: the agent registry tools send the Agent Registry and office routes.
    "packages/acb_skills/acb_skills/agent_registry_tools.py",
    "packages/acb_skills/acb_skills/profile_tools.py",
    # PAR-5 (task 3108): the tools of the settings pack.
    "packages/acb_skills/acb_skills/settings_tools.py",
    # SW-31c (task 1531): the read and the save of the agent guidance, in the settings pack.
    "packages/acb_skills/acb_skills/guidance_tools.py",
    "packages/acb_skills/acb_skills/studio_tools.py",
    # J7-CHAT (task 5031): the tool of who writes code, over the ``_send`` of studio_tools.
    "packages/acb_skills/acb_skills/studio_writer_tools.py",
    # TC-3b (task 6037) and TC-9b (task 6321): the team-chats pack sends the four reads of the page Team chats.
    "packages/acb_skills/acb_skills/team_chat_tools.py",
    # TC-WA-3b (task 6231): the whatsapp-groups pack lists, links and unlinks a group.
    "packages/acb_skills/acb_skills/whatsapp_group_tools.py",
    # Task 6764: the whatsapp-answers pack holds the settings of Mira's answers and the people.
    "packages/acb_skills/acb_skills/whatsapp_answer_tools.py",
    # STU-MAPS MAPS-1b-i (task 6256): the maps pack reads the points of named CRM records.
    "packages/acb_skills/acb_skills/map_tools.py",
)

#: An action -> the tool that sends its request to the gateway. A tuple
#: gives the gateway route too, as ``"VERB /path"``, where the BFF route does
#: not name it in a form the fence can read.
COVERED: dict[str, str | tuple[str, str]] = {
    # ── Team chats ── TC-3b (task 6037): the reads of the page (TC-4, task 6038, and TC-9b, task 6321).
    "GET /api/team-chats": ("list_team_chats", "GET /team-chats"),
    "GET /api/team-chats/{}/messages": ("read_team_chat", "GET /team-chats/{}/messages"),
    "GET /api/team-chats/{}/files": ("search_team_chats", "POST /team-chats/search"),
    "GET /api/team-chats/{}/files/{}/content": (
        "open_team_chat_file", "GET /team-chats/{}/files/{}/content"),
    "POST /api/team-chats/search": ("search_team_chats", "POST /team-chats/search"),
    # TC-9b (task 6321): the day of each group, for the Daily brief of the page (TC-9c).
    "GET /api/team-chats/day": ("team_chats_day", "GET /team-chats/day"),
    # TC-WA-3b (task 6231): the groups of the connected number, in the dark pack whatsapp-groups.
    "GET /api/team-chats/whatsapp/groups": ("whatsapp_groups", "GET /team-chats/whatsapp/groups"),
    "POST /api/team-chats/whatsapp/link": (
        "link_whatsapp_group", "POST /team-chats/whatsapp/link"),
    "POST /api/team-chats/whatsapp/unlink": (
        "unlink_whatsapp_group", "POST /team-chats/whatsapp/unlink"),
    # Task 6764: Mira's answers in a linked group, in the dark pack whatsapp-answers.
    "GET /api/team-chats/{}/answers": ("whatsapp_answers", "GET /team-chats/{}/answers"),
    "POST /api/team-chats/{}/answers": ("set_whatsapp_answers", "POST /team-chats/{}/answers"),
    "POST /api/team-chats/{}/answers/pause": (
        "pause_whatsapp_answers", "POST /team-chats/{}/answers/pause"),
    "GET /api/team-chats/people": ("whatsapp_people", "GET /team-chats/people"),
    "POST /api/team-chats/people/refresh": (
        "whatsapp_people", "POST /team-chats/people/refresh"),
    "POST /api/team-chats/people/match": ("say_who_is", "POST /team-chats/people/match"),
    "POST /api/team-chats/people/unmatch": ("say_who_is", "POST /team-chats/people/unmatch"),
    "POST /api/team-chats/people/guest": ("say_who_is", "POST /team-chats/people/guest"),
    # ── Maps ── STU-MAPS MAPS-2 slice B (task 6297): a screen asks one road route (`fetchRoute`), and the chat tool
    # `map_route` asks the same gateway action as the member.
    "POST /api/maps/route": ("map_route", "POST /maps/route"),
    # MAPS-3b (task 6452): a screen looks up one place (`fetchPlace`), as the chat tool `map_place` does.
    "POST /api/maps/place": ("map_place", "POST /maps/place"),
    # ── Projects ──
    "GET /api/projects/nodes": "my_tasks_list_projects",
    # ── Tasks ──
    "POST /api/projects/my/tasks/batch": "my_tasks_capture_many",
    "POST /api/tasks/ai/atomize": "my_tasks_capture_many",
    "POST /api/tasks/items/{}/clarify": "my_tasks_clarify",
    "POST /api/tasks/plan": "my_tasks_plan_project",
    "POST /api/tasks/plan/apply": "my_tasks_plan_project",
    # P-1a (task 3112): the two proposals of the task page. Each tool writes nothing.
    "POST /api/tasks/items/{}/enrich": "my_tasks_enrich",
    "POST /api/tasks/items/{}/suggest-title": "my_tasks_suggest_title",
    # P-1b (task 3922): the Add to Tasks popup of a mail, and the task from a reply
    # that the member sent. The draft reads, and the write shows one card.
    "POST /api/tasks/capture/from-email": "my_tasks_capture_from_mail",
    "POST /api/tasks/capture/from-email/create": "my_tasks_capture_from_mail",
    "POST /api/tasks/capture/from-email/enhance": "my_tasks_draft_from_mail",
    "POST /api/tasks/capture/from-email/preview": "my_tasks_draft_from_mail",
    "POST /api/tasks/capture/from-reply/create": "my_tasks_capture_from_mail",
    "POST /api/tasks/capture/from-reply/detect": "my_tasks_draft_from_mail",
    # ── Calendar ──
    "GET /api/projects/my/calendar/estimate-stats": "my_tasks_estimate_stats",
    # CAL-1a (task 1675): the `calendar-day` pack puts these planner tools in the main
    # chat. The `{}` key covers plan-today, replan-today and rollover-today
    # (my_tasks_plan_day, my_tasks_replan_day, my_tasks_rollover). Fence:
    # tests/unit/test_calendar_day_pack.py.
    "POST /api/tasks/calendar/{}": "my_tasks_plan_day",
    "PUT /api/tasks/calendar/day-state": "my_tasks_set_one_thing",
    # P-1a (task 3112): the read of the Connected calendars section (CE-10c). No token shows.
    "GET /api/calendar/connections": "my_tasks_list_calendar_connections",
    "GET /api/tasks/calendar/invites/new": "my_tasks_list_events",
    # P-1c (task 3923): Sync now and the task switch (CE-13d). The tool takes the
    # provider, reads the list, and sends one write after one card. It is in the
    # dark pack calendar-connections. Disconnect is not here (C-04).
    "POST /api/calendar/connections/{}/sync": "my_tasks_calendar_connection",
    "PATCH /api/calendar/connections/{}": "my_tasks_calendar_connection",
    # CAL-2 (task 1676): the CALENDAR fields of the settings (the standing instruction,
    # the working hours, capacity, buffer, focus run, break, lunch, energy windows,
    # auto rollover, time zone). The model choices, the sync flags and capture_dedup
    # are not here: the tool has no parameter for them. The day rules
    # (day_templates) are written by the four day rule tools of CAL-3 (task 1677),
    # through the same route with an If-Match token. Fence:
    # tests/unit/test_calendar_settings_tools.py and tests/unit/test_day_rules_tools.py.
    "GET /api/tasks/settings": "my_tasks_get_calendar_settings",
    "PUT /api/tasks/settings": "my_tasks_update_calendar_settings",
    # CAL-6a (task 1680): the saved day state. The roll-over log is read by
    # my_tasks_rollover_log, and no screen sends that request, so it has no row.
    "GET /api/tasks/calendar/day-state": "my_tasks_get_day_state",
    # ── Email ──
    "DELETE /api/email/accounts/{}": "update_account",
    "DELETE /api/email/knowledge/{}": "delete_knowledge",
    "DELETE /api/email/learned-patterns/{}": "forget_pattern",
    "DELETE /api/email/rules/guidance/{}": "rule_guidance",
    "DELETE /api/email/rules/patterns/{}": "forget_pattern",
    "DELETE /api/email/rules/{}": "delete_rule",
    "DELETE /api/email/voice-profile": "voice_profile",
    "GET /api/email/accounts": "list_accounts",
    "GET /api/email/accounts/{}/hard-resync": "sync_account",
    "GET /api/email/accounts/{}/labels": "list_labels",
    "GET /api/email/analytics/overview": "get_account_overview",
    "GET /api/email/assistant/always-copy": "get_rules_and_settings",
    "GET /api/email/assistant/settings": "get_rules_and_settings",
    "GET /api/email/cleanup/status": "auto_categorize_inbox",
    "GET /api/email/cleanup/uncategorized": "auto_categorize_inbox",
    "GET /api/email/cold-senders": "list_senders",
    "GET /api/email/contacts/card": "find_contact",
    "GET /api/email/contacts/sent-from": "send_email",
    "GET /api/email/contacts/suggest": "find_contact",
    "GET /api/email/digest": "digest",
    "GET /api/email/knowledge": "list_knowledge",
    "GET /api/email/learned-patterns": "list_patterns",
    "GET /api/email/messages": "query_inbox",
    "GET /api/email/messages/{}": "read_email",
    "GET /api/email/messages/{}/full-body": "read_email",
    "GET /api/email/messages/{}/timeline": "read_email",
    "GET /api/email/rules": "get_rules_and_settings",
    "GET /api/email/rules/guidance": "rule_guidance",
    "GET /api/email/rules/history": "list_rule_history",
    "GET /api/email/rules/patterns": "list_patterns",
    "GET /api/email/rules/policies": "rule_guidance",
    "GET /api/email/rules/process-past/estimate": "run_rules",
    "GET /api/email/rules/process-past/status": "run_rules",
    "GET /api/email/senders": "list_senders",
    "GET /api/email/senders/categories": "list_senders",
    "GET /api/email/voice-profile": "voice_profile",
    "GET /api/email/voice-profile/preview": "voice_profile",
    "GET /api/email/voice-profile/status": "voice_profile",
    # P-2a (task 3111): five reads of the Email app. Each is a mode of an email tool
    # that the email packs already hold, so no pack line changes.
    "GET /api/email/accounts/{}/folders": "list_labels",
    "GET /api/email/accounts/{}/storage/older": "get_account_overview",
    # HIST-3b (task 5383) paid the three rows of the mail history (§14.4.5b). The
    # estimate is a mode of get_rules_and_settings. The extend and Stop are modes of
    # update_account, each on one card. The UI also sends the extend with the body
    # {} as its gate, which writes nothing. The tool sends the same request as its
    # gate, so a dark route shows no card.
    "GET /api/email/accounts/{}/import/estimate": "get_rules_and_settings",
    "POST /api/email/accounts/{}/import/extend": "update_account",
    "POST /api/email/accounts/{}/import/stop": "update_account",
    "GET /api/email/admin/connections": "list_accounts",
    "GET /api/email/messages/facets": "query_inbox",
    "GET /api/email/search": "query_inbox",
    # P-2b (task 3918, owner answer 6e45d0eb): three writes, each on one card.
    # manage_inbox trashes a mail. It sends this DELETE only on the draft path
    # of task 3977, with CHAT_DRAFT_CHOICE_ORGS on. The ordinary trash sends
    # POST /messages/bulk, which has the same effect. The load and the removal
    # act only in a pack call of the main chat that read no mail.
    "DELETE /api/email/messages/{}": "manage_inbox",
    "POST /api/email/accounts/{}/backfill": "sync_account",
    "POST /api/email/accounts/{}/storage/remove-older": "update_account",
    "PATCH /api/email/accounts/{}": "update_account",
    "PATCH /api/email/accounts/{}/labels": "create_label",
    "PATCH /api/email/knowledge/{}": "save_knowledge",
    "PATCH /api/email/messages/{}": "manage_inbox",
    "PATCH /api/email/rules/{}": "update_rule",
    "POST /api/email/accounts/{}/default": "update_account",
    "POST /api/email/accounts/{}/folders": "create_label",
    "POST /api/email/accounts/{}/resync": "sync_account",
    "POST /api/email/assistant/writing-style/generate": "generate_writing_style",
    "POST /api/email/cleanup/auto-categorize": "auto_categorize_inbox",
    "POST /api/email/cleanup/backfill": "auto_categorize_inbox",
    "POST /api/email/cleanup/restore-labels": "auto_categorize_inbox",
    "POST /api/email/cold-senders": "set_sender_status",
    "POST /api/email/compose-assist": "edit_draft",
    "POST /api/email/digest/send": "digest",
    "POST /api/email/draft-reply": "draft_reply",
    "POST /api/email/drafts/send": "send_draft",
    "POST /api/email/follow-ups/scan": "find_follow_ups",
    "POST /api/email/forward": "forward_email",
    "POST /api/email/knowledge": "save_knowledge",
    "POST /api/email/knowledge/{}/approve": "voice_profile",
    "POST /api/email/messages/bulk": "bulk_manage_inbox",
    "POST /api/email/messages/{}/snooze": "snooze_email",
    "POST /api/email/newsletters": "unsubscribe_sender",
    "POST /api/email/reply-zero/resolve": "mark_thread_done",
    "POST /api/email/rules": "create_rule",
    "POST /api/email/rules/copy": "copy_rules",
    "POST /api/email/rules/feedback": "learn_rule_pattern",
    "POST /api/email/rules/guidance": "rule_guidance",
    "POST /api/email/rules/history/retry-failed": "run_rules",
    "POST /api/email/rules/history/{}/approve": "resolve_execution",
    "POST /api/email/rules/history/{}/reject": "resolve_execution",
    "POST /api/email/rules/history/{}/undo": "resolve_execution",
    # P-2c (task 3919): forget_pattern(action="review") approves or rejects one pattern.
    "POST /api/email/rules/patterns/review": "forget_pattern",
    "POST /api/email/rules/install-presets": "install_default_rules",
    "POST /api/email/rules/process-past": "run_rules",
    "POST /api/email/rules/reset": "install_default_rules",
    "POST /api/email/rules/run": "run_rules",
    "POST /api/email/rules/run-message": "run_rules",
    "POST /api/email/rules/test": "test_rule_match",
    "POST /api/email/rules/test/recent": "test_rule_match",
    "POST /api/email/send": "send_email",
    "POST /api/email/senders/categorize": "categorize_senders",
    "POST /api/email/sync": "sync_account",
    "POST /api/email/unsubscribe": "unsubscribe_sender",
    "POST /api/email/voice-profile/build": "voice_profile",
    "POST /api/email/voice-profile/sample": "voice_profile",
    "PUT /api/email/assistant/always-copy": "update_assistant_settings",
    "PUT /api/email/assistant/settings": "update_assistant_settings",
    "PUT /api/email/drafts": "edit_draft",
    "PUT /api/email/voice-profile": "voice_profile",
    # ── WhatsApp ──
    "GET /api/whatsapp/accounts": "list_whatsapp_accounts",
    "GET /api/whatsapp/chats": "list_whatsapp_chats",
    "GET /api/whatsapp/chats/{}/context": "whatsapp_chat_context",
    "GET /api/whatsapp/chats/{}/messages": "read_whatsapp_chat",
    # Task 3963 (P-4d): the notes read tools. Each of the 6 routes is owner-checked or per member.
    "GET /api/notes/copilot/instructions": "notes_copilot_instructions",
    "GET /api/notes/glossary": "notes_glossary",
    "GET /api/notes/meetings": "notes_meetings",
    "GET /api/notes/meetings/{}": "notes_meeting",
    "GET /api/notes/settings": "notes_settings",
    "GET /api/notes/templates": "notes_templates",
    # Task 4117 (PAR-4e-1): the four writes of the member's own Note Taker setup.
    "DELETE /api/notes/glossary/{}": "notes_delete_glossary_term",
    "POST /api/notes/glossary": "notes_add_glossary_term",
    "PUT /api/notes/copilot/instructions": "notes_set_copilot_instructions",
    "PUT /api/notes/settings": "notes_update_settings",
    # Task 4271: eight reads with no write. Each meeting route checks the owner, and each list is per member.
    "GET /api/notes/bots/status": "notes_bot_status",
    "GET /api/notes/live/sessions": "notes_live_sessions",
    "GET /api/notes/meetings/{}/actions": "notes_meeting_actions",
    "GET /api/notes/meetings/{}/agenda": "notes_meeting_agenda",
    "GET /api/notes/meetings/{}/agenda/progress": "notes_agenda_progress",
    "GET /api/notes/meetings/{}/bot/diagnostics": "notes_bot_diagnostics",
    "GET /api/notes/meetings/{}/live/session": "notes_live_session",
    "GET /api/notes/meetings/{}/note": "notes_meeting_note",
    # Task 4345 (P-4e-2): seven writes of one meeting of the member, each after one card. Each route checks the owner and binds the tenant.
    "PATCH /api/notes/meetings/{}": "notes_update_meeting",
    "PUT /api/notes/meetings/{}/agenda": "notes_set_meeting_agenda",
    "PUT /api/notes/meetings/{}/attendees": "notes_set_meeting_attendees",
    "PUT /api/notes/meetings/{}/brief": "notes_set_meeting_brief",
    "PUT /api/notes/meetings/{}/note": "notes_set_meeting_note",
    "PUT /api/notes/meetings/{}/scratch": "notes_set_meeting_scratch",
    "PUT /api/notes/meetings/{}/speakers": "notes_name_meeting_speakers",
    # Task 4645 (P-4e3): create and delete one meeting of the member, and approve or reject one action item, each after one card. Each route checks the owner and binds the tenant.
    "POST /api/notes/meetings": "notes_create_meeting",
    "DELETE /api/notes/meetings/{}": "notes_delete_meeting",
    "POST /api/notes/actions/{}/approve": "notes_approve_action",
    "POST /api/notes/actions/{}/reject": "notes_reject_action",
    # Task 4727 (P-4g): one question about one meeting of the member, after one card that names the meeting, the question and the AI credits (owner answer 1c674848, 2026-12-01). The route checks the owner before the model runs, and binds the tenant. A held chat keeps the tool through egress.HELD_CARD_WRITE_TOOLS.
    "POST /api/notes/meetings/{}/ask": "notes_ask_meeting",
    # P-4a (task 3960): the read tools of the WhatsApp settings, rules and link.
    "GET /api/me/whatsapp-link": "whatsapp_link_status",
    "GET /api/whatsapp/categories": "list_whatsapp_categories",
    "GET /api/whatsapp/connection/info": "whatsapp_connection_info",
    "GET /api/whatsapp/labels": "list_whatsapp_labels",
    "GET /api/whatsapp/pulse": "whatsapp_pulse",
    "GET /api/whatsapp/rules/preview": "whatsapp_rules_preview",
    "GET /api/whatsapp/saved-replies": "list_whatsapp_saved_replies",
    "GET /api/whatsapp/streams": "whatsapp_streams",
    "GET /api/whatsapp/templates": "list_whatsapp_templates",
    "POST /api/whatsapp/chats/{}/draft": "draft_whatsapp_reply",
    "POST /api/whatsapp/commitments/{}/nudge": "draft_waiting_on_nudge",
    "POST /api/whatsapp/messages/{}/transcribe": "transcribe_whatsapp_voice_note",
    # P-4b (task 3961): seven writes of the WhatsApp agent, each on one card.
    # None sends a message. Fence: tests/unit/test_whatsapp_write_tools.py.
    "DELETE /api/whatsapp/saved-replies/{}": "delete_whatsapp_saved_reply",
    "PATCH /api/whatsapp/categories/{}": "update_whatsapp_category",
    "POST /api/whatsapp/accounts/{}/categories/bootstrap": "seed_whatsapp_categories",
    "POST /api/whatsapp/capture-task": "capture_whatsapp_task",
    "POST /api/whatsapp/chats/{}/snooze": "snooze_whatsapp_chat",
    "POST /api/whatsapp/chats/{}/unsnooze": "unsnooze_whatsapp_chat",
    "POST /api/whatsapp/saved-replies": "create_whatsapp_saved_reply",
    # ── People ──
    "GET /api/tasks/people": "my_tasks_people",
    # P-5b-1 (task 3114): four reads of the people pack. Each tool sends the route as
    # the member, and the route projects each field by the right of the member.
    "GET /api/people": "people_directory",
    "GET /api/people/me": "people_me",
    "GET /api/people/me/work": "people_work",
    "GET /api/people/{}/work": "people_work",
    "GET /api/me/reach/preview": "reach_preview",
    # P-5b-5 (task 3946, OD7 A): send my brief now, on one card each time. The
    # tool sends the route as the verified member of the run, with no body.
    "POST /api/me/reach/brief": "reach_send_brief",
    # NDG-6 (task 7008): the pause, a core tool of the orchestrator behind REACH_PAUSE_ORGS.
    "GET /api/me/reach/pause": "pause_nudges",
    "PUT /api/me/reach/pause": "pause_nudges",
    # WN-3 (task 7154): the settings of the member, core tools of the orchestrator
    # behind REACH_SETTINGS_ORGS. The yes to WhatsApp and the removal of a phone show a card.
    "GET /api/me/reach/settings": "reach_get_preferences",
    "PUT /api/me/reach/settings": "reach_set_preferences",
    "PUT /api/me/whatsapp-link/nudges": "reach_set_preferences",
    "DELETE /api/me/whatsapp-link/{}": "reach_set_preferences",
    # ACC-3c (task 5235): may I use each integration, and why (My access). The
    # tool sends the gateway route as the member of the run, with no parameter.
    "GET /api/me/integrations": ("people_my_integrations", "GET /auth/me/integrations"),
    # ── Agent Registry ──
    # Task 3970 (PAR-10 part a): the agent registry tools. Each sends the route of
    # the UI as the member, so the gate of each route decides.
    "GET /api/agent/config": "agent_registry_config",
    "GET /api/agent/list": "agent_registry_list",
    "GET /api/agent/mutations": "agent_registry_mutations",
    "GET /api/agent/{}/skills": "agent_registry_skills",
    "GET /api/observability/activity/recent": "agent_registry_office",
    "GET /api/observability/avatars": "agent_registry_office",
    "GET /api/observability/cost": "agent_registry_office",
    "GET /api/observability/roster": "agent_registry_office",
    "GET /api/observability/runs": "agent_registry_runs",
    # MCAP-4 (task 4491): the machine list of the Agents map, with its room.
    "GET /api/agent-machines": "agent_registry_machines",
    "POST /api/agent-machines/in-use": "agent_registry_set_machine_in_use",
    "PUT /api/observability/avatars/{}": "agent_registry_set_avatar",
    # PAR-10b-1 (task 4018): the skills write and the display name, each on one card.
    # The rename sends display_name only.
    "PUT /api/agent/{}/skills": "agent_registry_set_skills",
    "PATCH /api/agent/{}": "agent_registry_rename",
    # PAR-10b-2a (task 4834, owner answer e9ef8df1 on task 4818): the register, the
    # pull and the remove, each on one card. The register sends an owner/repo slug
    # only, and never a path on the server.
    "POST /api/agent/register": "agent_registry_register",
    "POST /api/agent/{}/pull": "agent_registry_pull",
    "DELETE /api/agent/{}": "agent_registry_remove",
    # PAR-10b-2b (task 4835, owner answer e9ef8df1 on task 4818): the re-mutate, the
    # delete and the dismiss of the self-mutation queue, each on one card. The approve
    # and the reject share one row of DEBT, and DEBT_HALF_PAID names the reject.
    "POST /api/agent/mutations/{}/remutate": "agent_registry_remutate",
    "DELETE /api/agent/mutations/{}/delete": "agent_registry_delete_mutation",
    "DELETE /api/agent/mutations/{}/dismiss": "agent_registry_dismiss_mutation",
    # P-5b-2 (task 3943, OD1 B): five self writes of the people pack. Each tool sends
    # the self route of selfservice.py (/people/me...) as the member, after one card.
    # The server finds the caller's row, and no tool sends email. The admin half of
    # each row (an admin edits another person) is open: ADMIN_HALF_OPEN.
    "PATCH /api/people/{}": "update_my_profile",
    "PUT /api/people/{}/skills": "set_my_skills",
    "PUT /api/people/{}/credentials": "set_my_credentials",
    "POST /api/people/{}/absences": "add_my_absence",
    "DELETE /api/people/{}/absences/{}": "remove_my_absence",
    # P-5b-4 (task 3945): the schedule of the company, on one card with the dry-run impact.
    # The tool also reads the schedule and asks for a dry run before the card.
    "PUT /api/people/schedule": "set_work_schedule",
    # ── Chat ──
    # CO-11b (task 3563): Pin and Unpin of THIS chat. The tool takes no chat
    # id: it acts on the chat of the run, as the member of the run.
    "DELETE /api/chat/sessions/{}/pin": "pin_chat",
    "GET /api/agent/artifacts": "list_artifacts",
    # PAR-11 part c (task 4014): the Files panel of this chat, in the dark pack
    # chat-files (chat_workspace_tools.py). Each tool sends the route of the panel
    # as the member of the run, for the chat of the run. Each write shows one card.
    "GET /api/agent/workspace/{}": "list_chat_files",
    "GET /api/agent/workspace/{}/history": "list_chat_files",
    "PUT /api/agent/workspace/{}/file": "edit_chat_file",
    "POST /api/agent/workspace/{}/promote": "promote_chat_file",
    "DELETE /api/agent/workspace/{}/file": "delete_chat_file",
    "PUT /api/chat/sessions/{}/pin": "pin_chat",
    # PAR-11 part a (task 4012): the chat list of the member, in the dark pack
    # chat-threads (chat_thread_tools.py). Each tool sends the route of the dock
    # as the member of the run. A delete always shows one card.
    "GET /api/chat/sessions": "list_chats",
    "GET /api/chat/topics": "list_chats",
    "PATCH /api/chat/sessions/{}": "edit_chat",
    "POST /api/chat/topics": "edit_chat",
    "PUT /api/chat/sessions/{}/topic": "edit_chat",
    "DELETE /api/chat/sessions/{}": "delete_chat",
    # PAR-11 part b (task 4013): who is in a chat, in the same dark pack
    # (chat_room_tools.py). Each write shows one card, from the member's own solo
    # chat, on a chat that the member names, never the chat of the run.
    "GET /api/chat/sessions/{}/room": "chat_room",
    "GET /api/chat/directory": "share_directory",
    "POST /api/chat/sessions/{}/participants": "share_chat",
    "PATCH /api/chat/sessions/{}/participants/{}": "change_chat_role",
    "DELETE /api/chat/sessions/{}/participants/{}": "remove_from_chat",
    "PATCH /api/chat/sessions/{}/room": "set_chat_history",
    "POST /api/chat/sessions/{}/agents": "add_chat_agent",
    "DELETE /api/chat/sessions/{}/agents/{}": "remove_chat_agent",
    # ── Shell, Home and approvals ──
    # PAR-8b (task 3903, chat_parity.md section 6.4 rung 5): the Home tools of the
    # orchestrator, dark behind HOME_TOOLS_ORGS. Each sends the route as the member of the run.
    "GET /api/shell/feed": "home_read",
    "GET /api/shell/needs": "home_read",
    "GET /api/shell/search": "home_read",
    "GET /api/shell/feed/prefs": "home_read",
    "GET /api/brief/today": "home_read",
    # OB-5 (task 1346): the setup steps of the Get started card.
    "GET /api/shell/setup": "home_read",
    # OB-15a (task 1356): the rows of "Connect your work", inside the setup view.
    "GET /api/shell/connect": "home_read",
    # AP-10b (task 2227): the list "For you" of /waiting and the count of its row. The view
    # `waiting` reads the list once, and its answer holds the total. So the count row names the
    # list route, which is the route that the tool sends.
    "GET /api/shell/waiting": "home_read",
    "GET /api/shell/waiting/count": ("home_read", "GET /shell/waiting"),
    "POST /api/shell/feed/state": "home_card",
    "PUT /api/shell/feed/prefs": "home_prefs",
    "PUT /api/shell/layout": "home_layout",
    "POST /api/push/test": "home_test_push",
    # ── Settings and the assistant profile ──
    "DELETE /api/auth/me/assistant-profile/aliases/{}": (
        "profile_alias",
        "DELETE /auth/me/assistant-profile/aliases/{}",
    ),
    "DELETE /api/auth/me/assistant-profile/facts/{}": (
        "profile_forget",
        "DELETE /auth/me/assistant-profile/facts/{}",
    ),
    "PATCH /api/auth/me/assistant-profile/aliases/{}": (
        "profile_alias",
        "PATCH /auth/me/assistant-profile/aliases/{}",
    ),
    "PATCH /api/auth/me/assistant-profile/facts/{}": (
        "profile_remember",
        "PATCH /auth/me/assistant-profile/facts/{}",
    ),
    "POST /api/auth/me/assistant-profile/aliases": (
        "profile_alias",
        "POST /auth/me/assistant-profile/aliases",
    ),
    "POST /api/auth/me/assistant-profile/facts": (
        "profile_remember",
        "POST /auth/me/assistant-profile/facts",
    ),
    "POST /api/auth/me/assistant-profile/interview": (
        "profile_interview",
        "POST /auth/me/assistant-profile/interview",
    ),
    "PUT /api/auth/me/assistant-profile": ("profile_set", "PUT /auth/me/assistant-profile"),
    # PAR-14 (task 5117, owner answer cda8cbf1): the five deletes of the
    # profile, each after ONE card that names the count. The gateway takes the
    # chat call only with the yes of the card, while
    # ASSISTANT_PROFILE_CHAT_DELETES_ORGS names the org. Fence:
    # tests/unit/test_profile_chat_delete.py.
    "DELETE /api/auth/me/assistant-profile": (
        "profile_delete", "DELETE /auth/me/assistant-profile"),
    "DELETE /api/auth/me/assistant-profile/interview": (
        "profile_delete", "DELETE /auth/me/assistant-profile/interview"),
    "DELETE /api/auth/me/assistant-profile/interview/{}": (
        "profile_delete", "DELETE /auth/me/assistant-profile/interview/{}"),
    "DELETE /api/auth/me/assistant-profile/summaries": (
        "profile_delete", "DELETE /auth/me/assistant-profile/summaries"),
    "DELETE /api/auth/me/assistant-profile/summaries/{}": (
        "profile_delete", "DELETE /auth/me/assistant-profile/summaries/{}"),
    # PAR-5 (task 3108): the settings pack. Each tool sends the route as the
    # member. A change to the member's own setting acts at once with an undo,
    # and a change to an organization default or to the logo shows one card.
    # The logo PUT sends the stored images back with a new dark-mode style
    # only: a new image is an upload in Settings. The shell PUT stars or
    # unstars one app. Fence: tests/unit/test_settings_tools.py.
    "GET /api/auth/me/agent-access": "settings_read",
    "GET /api/auth/me/appearance": "settings_read",
    "GET /api/auth/me/assistant-profile": ("profile_read", "GET /auth/me/assistant-profile"),
    "GET /api/auth/me/assistant-profile/address": (
        "profile_read", "GET /auth/me/assistant-profile/address"),
    "GET /api/auth/me/assistant-profile/block": (
        "profile_read", "GET /auth/me/assistant-profile/block"),
    "GET /api/auth/me/assistant-profile/export": (
        "profile_read", "GET /auth/me/assistant-profile/export"),
    "GET /api/auth/me/assistant-profile/summaries": (
        "profile_read", "GET /auth/me/assistant-profile/summaries"),
    "GET /api/auth/me/shell": "settings_read",
    "GET /api/auth/me/zone": "settings_read",
    "GET /api/settings/appearance": ("settings_read", "GET /settings/appearance"),
    "GET /api/settings/branding": ("settings_read", "GET /settings/branding"),
    "GET /api/settings/number-system": ("settings_read", "GET /settings/number-system"),
    # Task 4662 (wave P-8): two more parts of settings_read. access reads the
    # member's own access (the sidebar read), and models reads the AI tiers (the
    # My Tasks settings). Neither route answers a secret. The tool keeps an
    # allow-list of fields, and adds no rule of its own.
    "GET /api/auth/me": "settings_read",
    "GET /api/settings/llm": "settings_read",
    "PUT /api/auth/me/appearance": "settings_set_appearance",
    "PUT /api/auth/me/shell": "settings_star_app",
    "PUT /api/auth/me/zone": "settings_set_time_zone",
    "PUT /api/settings/appearance": ("settings_set_org_appearance", "PUT /settings/appearance"),
    "PUT /api/settings/branding": ("settings_set_logo_style", "PUT /settings/branding"),
    "DELETE /api/settings/branding": ("settings_remove_logo", "DELETE /settings/branding"),
    "PUT /api/settings/number-system": (
        "settings_set_number_system", "PUT /settings/number-system"),
    "PUT /api/settings/number-system/me": (
        "settings_set_number_system", "PUT /settings/number-system/me"),
    # SW-31c (task 1531): Settings, Agents, Guidance, from the chat. The two
    # tools are in the settings pack, and each sends the route as the
    # member. The read gives the versions of one scope, and the save shows one
    # card that names the scope and the whole new text.
    # Fence: tests/unit/test_guidance_chat_tools.py.
    "GET /api/agent-guidance/history": "agent_guidance",
    "POST /api/agent-guidance": "set_agent_guidance",
    # Task 7329: "Rules an agent gets here". The chat read ends with the
    # built-in rules of the same route.
    "GET /api/agent-guidance/effective": "agent_guidance",
    # ── AI Studio (STU-F2d) ──
    "GET /api/studio/actions": "studio_list_actions",
    # STU-D2b: the READ side of a package page. The door POST of a package page is a list,
    # a create, an update or a delete, by its action id. The list is the row here, and
    # ALSO names the three write tools of B2c-2b, which send the same route.
    "GET /api/studio/packages": "studio_package_get",
    "GET /api/studio/packages/{}": "studio_package_get",
    # STU-G3a: "Build it" in the Studio IDE makes a draft package first
    # (lib/studio/packageDraft.ts createDraftPackage). studio_save makes one with
    # the same POST when it gets no package_id.
    "POST /api/studio/packages": "studio_save",
    # STU-G3c: the IDE saves a draft with the PUT that studio_save sends (based_on in the query).
    "PUT /api/studio/packages/{}/draft": "studio_save",
    # STU-LOGO (task 5588): the bar of the IDE makes a logo with the POST that studio_logo sends.
    # The upload (PUT) and the picture read (GET) have no chat form: a chat holds no file bytes,
    # and the GET is the src of an image. The rows below say so.
    "POST /api/studio/packages/{}/logo": "studio_logo",
    # STU-ART-4 (task 6547): the graphics sheet makes a picture with the POST that studio_image sends.
    "POST /api/studio/packages/{}/assets/{}": "studio_image",
    # STU-ART (task 6705): the sheet deletes a graphic with the DELETE that the chat sends after a card.
    "DELETE /api/studio/packages/{}/assets/{}": "studio_image_delete",
    # STU-G5: the IDE publishes with the POST that studio_publish sends (notes, based_on and origin in the body).
    "POST /api/studio/packages/{}/versions": "studio_publish",
    # STU-A5c-2: the app page deletes a package (BETA-1) with the preview and the DELETE
    # that studio_delete_package sends, after its one card.
    "GET /api/studio/packages/{}/delete-preview": "studio_delete_package",
    "DELETE /api/studio/packages/{}": "studio_delete_package",
    # PAR-12 (task 4129): the end-date bar of an app page sends Keep and Restore (PKG-10e-2).
    # studio_delete_package with act keep or restore sends each, after the lifetime read.
    "POST /api/studio/packages/{}/keep": "studio_delete_package",
    "POST /api/studio/packages/{}/restore": "studio_delete_package",
    # PAR-12: the Publish dialog reads one version (STU-G5). studio_package_get with a
    # version sends it, and shows the outline only, as the dialog shows names only.
    "GET /api/studio/packages/{}/versions/{}": "studio_package_get",
    # SHARE-1g-2 (task 6601): the dialog "Who can use this app" reads who has the app. The list of
    # studio_app_people sends the same GET.
    "GET /api/studio/packages/{}/audience": "studio_app_people",
    # SHARE-3a-2a (task 6861): the same dialog shares the app with a person and takes the share back. The acts share and
    # unshare of studio_app_people send each one, after one card.
    "POST /api/studio/packages/{}/share": "studio_app_people",
    "POST /api/studio/packages/{}/share/check": "studio_app_people",
    "DELETE /api/studio/packages/{}/share/{}": "studio_app_people",
    # SHARE-1c-3b (task 6698): the acts roles, give_role and take_role of the same tool. A change
    # sends the PUT after one card and a second check.
    "GET /api/studio/packages/{}/install/roles": "studio_app_people",
    "PUT /api/studio/packages/{}/install/roles": "studio_app_people",
    # J7-CHAT (task 5031): the admin card of who may write code. One tool reads it, and it sends
    # each of the three writes after one card.
    "GET /api/studio/settings/code": "studio_code_writers",
    "PUT /api/studio/settings/code": "studio_code_writers",
    "POST /api/studio/settings/code/pause": "studio_code_writers",
    "POST /api/studio/settings/code/resume": "studio_code_writers",
    # PAR-12: the Tool gaps section of /studio (SBX-1b). studio_list_actions with gaps sends it.
    "GET /api/studio/tool-gaps": "studio_list_actions",
    # STU-K1d (task 2967): the "Start from a ready app" section lists the templates and makes one.
    # studio_template_list sends the GET. studio_create_from_template sends the POST after its one card.
    "GET /api/studio/templates": "studio_template_list",
    "POST /api/studio/packages/from-template": "studio_create_from_template",
    # J2b-3 (task 3090): the approvals screen. studio_list_approvals sends the GET.
    # studio_approve and studio_reject send the decisions. Each decision is a human gate.
    "GET /api/studio/approvals": "studio_list_approvals",
    "POST /api/studio/packages/{}/versions/{}/approval": "studio_request_approval",
    "POST /api/studio/packages/{}/versions/{}/approval/approve": "studio_approve",
    "POST /api/studio/packages/{}/versions/{}/approval/reject": "studio_reject",
    # PAR-9b (task 4816): the Install button of the consent screen (J6b-2). studio_install_package
    # reads the same terms, shows them on one card, and sends the POST with their consent_hash.
    "POST /api/studio/packages/{}/install": "studio_install_package",
    # BRAIN-4c (task 6719): the consent line of the named member (STU-B6c-3). The list tool sends the
    # GET. The install tool with act consent or withdraw sends the POST or the DELETE after one card.
    # The reader sees the first verb of `consent ? "POST" : "DELETE"`, so the DELETE has no row.
    # test_brain4c_the_consent_tool_sends_the_delete_too holds that claim.
    "GET /api/studio/run-as/consent": "studio_list_approvals",
    "POST /api/studio/packages/{}/install/run-as/consent": "studio_install_package",
    # STU-I8b-2 (task 3298): Ask an admin and Withdraw on the connect line of the IDE send the
    # two ask routes of I8b-1a. studio_connection_ask sends each one, as the member. The route
    # decides who may ask, and the tool gives its refusal text plainly.
    "POST /api/studio/packages/{}/connections/ask": "studio_connection_ask",
    "DELETE /api/studio/packages/{}/connections/ask": "studio_connection_ask",
    # STU-G16c-2 (task 5162) paid the two rows of the Files branch (G8c, task 4859). The chat
    # tools of G16a (task 4787) send each one: studio_files reads the draft files and
    # studio_file_save saves them, with one card.
    "GET /api/studio/packages/{}/files": "studio_files",
    "PUT /api/studio/packages/{}/files": "studio_file_save",
    "POST /api/studio/apps/{}/actions/{}": "studio_record_list",
    # AF-10b-2 (task 3291): the saved-view strip above a Studio list sends the four routes of
    # AF-10a. studio_view_manage (AF-10b-3) sends each one: list, save, update and delete.
    "GET /api/studio/packages/{}/views": "studio_view_manage",
    "POST /api/studio/packages/{}/views": "studio_view_manage",
    "PATCH /api/studio/packages/{}/views/{}": "studio_view_manage",
    "DELETE /api/studio/packages/{}/views/{}": "studio_view_manage",
    # BRAIN-4a (task 6662) paid the two rows of the History list of the IDE (STU-ONE-1c, task
    # 5294). studio_revisions sends each one, and a restore always shows its one card first.
    "GET /api/studio/packages/{}/revisions": "studio_revisions",
    "POST /api/studio/packages/{}/revisions/{}/revert": "studio_revisions",
    # STU-MCP S5 (task 6734) paid the rows of the Backups sheet (S3c) and the read of a prepared
    # version (S3d). The restore and the delete always show one card first.
    "GET /api/studio/packages/{}/backups": "studio_backups",
    # STU-MCP S5b (task 6981) paid the start of a backup (S2b).
    "POST /api/studio/packages/{}/backups": "studio_backups",
    "POST /api/studio/packages/{}/backups/{}/restore": "studio_backups",
    "DELETE /api/studio/packages/{}/backups/{}": "studio_backups",
    "GET /api/studio/packages/{}/backups/{}/{}": "studio_backups",
    "GET /api/studio/skills": "studio_skill_list",
    "GET /api/studio/skills/{}": "studio_skill_list",
    "PATCH /api/studio/skills/{}/state": "studio_skill_state",
    "POST /api/studio/skills": "studio_skill_save",
    "POST /api/studio/skills/{}/versions": "studio_skill_save",
    # ── Workflows (STB-6a, ai_studio.md E13a) ──
    # The two reads of the Workflows app, as the member, in ONE tool (no id: the list).
    # The read of one workflow drops the webhook token, and shows the steps as a count by type.
    "GET /api/workflows": "studio_workflow_read",
    "GET /api/workflows/{}": "studio_workflow_read",
    # STB-6b (ai_studio.md E13b): the four live routes of publish.py, as the member,
    # after the right check and ONE card. Pause and resume are disable and enable.
    "POST /api/workflows/{}/publish": "studio_workflow_publish",
    "POST /api/workflows/{}/versions/{}/rollback": "studio_workflow_publish",
    "POST /api/workflows/{}/disable": "studio_workflow_live",
    "POST /api/workflows/{}/enable": "studio_workflow_live",
    # ── Admin, members (PAR-2a, task 3102, chat_parity.md section 6.3) ──
    # The org-admin pack calls each admin route as the member, and the guard of
    # the route is the only check. A write shows ONE card first.
    "GET /api/admin/members": "list_members",
    "GET /api/admin/members/requests": "list_members",
    # set_member_roles reads the roles of the org before its card.
    "GET /api/admin/roles": "set_member_roles",
    "PATCH /api/admin/members/{}": "set_member_status",
    "PUT /api/admin/members/{}/roles": "set_member_roles",
    # The approve and the deny of a sign-in request: the last part is the verb.
    "POST /api/admin/members/requests/{}/{}": "answer_access_request",
    # WN-6 (task 7157): who linked WhatsApp, and the invite. Core tools of the
    # orchestrator behind WHATSAPP_TEAM_INVITE_ORGS. The invite shows ONE card first.
    "GET /api/admin/whatsapp-team": "whatsapp_team",
    "POST /api/admin/whatsapp-team/invites": "invite_to_whatsapp",
    # ── Admin, groups, roles, access and the org name (PAR-4a, task 3107) ──
    # The same pack and the same rule: each write reads GET /auth/me first and
    # shows ONE card. A role create and an overrides write give only rights
    # that the caller holds (stricter than the page).
    "GET /api/admin/groups": "list_org_groups",
    "POST /api/admin/groups": "create_org_group",
    "PATCH /api/admin/groups/{}": "edit_org_group",
    "DELETE /api/admin/groups/{}": "delete_org_group",
    "POST /api/admin/groups/{}/members": "add_org_group_member",
    "DELETE /api/admin/groups/{}/members/{}": "remove_org_group_member",
    "GET /api/admin/features": "list_roles_and_rights",
    "POST /api/admin/roles": "create_org_role",
    "DELETE /api/admin/roles/{}": "delete_org_role",
    "GET /api/admin/members/{}/access": "read_member_access",
    "PUT /api/admin/members/{}/overrides": "set_member_overrides",
    # A read only. remove_member shows the same numbers on its card.
    "GET /api/admin/members/{}/seal-preview": "preview_member_removal",
    # PAR-4c (task 3935): the removal, and the purge for good. The purge acts
    # only on the member's own typed address of this turn.
    "DELETE /api/admin/members/{}": "remove_member",
    "DELETE /api/admin/members/{}/purge": "purge_member",
    "PATCH /api/admin/organization": "rename_org",
    # ── Admin, the seats (PAR-4d, task 3936) ──
    # The seat routes relay the Customer Console. The tools send no org and no
    # actor (R11). The Billing page reads the counts through a helper that the
    # fence cannot follow, so that row names its gateway route.
    "GET /api/billing/seats": ("read_seats", "GET /billing/seats"),
    "GET /api/org/seats": "read_seats",
    "POST /api/billing/seats/assign": "set_seat",
    "POST /api/billing/seats/release": "set_seat",
    # SeatsTab sends `/api/billing/seats/${kind}`, assign or release. One tool sends both.
    "POST /api/billing/seats/{}": "set_seat",
    # ── Integrations (PAR-6a, task 3109, chat_parity.md section 6.3 rung 3) ──
    # The org-admin pack calls each Integrations route as the member, and the
    # guard of the route is the only check. A write shows ONE card first. The
    # BFF of the agent-access rows names its gateway path in a relay, so those
    # rows take the tuple form.
    "GET /api/agent-access/connections": (
        "read_agent_access", "GET /agent-access/connections"),
    "GET /api/agent-access/requests": ("read_agent_access", "GET /agent-access/requests"),
    "GET /api/integrations/agent-connections": (
        "read_agent_access", "GET /integrations/agent-connections"),
    "GET /api/integrations/connections": "read_integrations",
    # IN-10a (task 3173): what uses one connection. The kind `used_by` sends it.
    "GET /api/integrations/connections/{}/users": (
        "read_integrations", "GET /integrations/connections/{}/users"),
    "GET /api/integrations/github/account": "read_integrations",
    # SF-7a (task 4380): the repository list and the opt-in of the GitHub tile.
    "GET /api/integrations/github/app/repos": (
        "read_integrations", "GET /integrations/github/app/repos"),
    "PUT /api/integrations/github/app/repos/{}": (
        "set_github_repo_issues", "PUT /integrations/github/app/repos/{}"),
    "GET /api/integrations/skills": "read_integrations",
    "GET /api/integrations/status": "read_integrations",
    # The two probes and the proposal leave the org (open_world=True).
    "GET /api/integrations/test": "probe_integration",
    "POST /api/integrations/mcp/{}/test": "probe_integration",
    "POST /api/integrations/discover": "discover_api_setup",
    "DELETE /api/agent-access/connections/{}": (
        "revoke_agent_connection", "DELETE /agent-access/connections/{}"),
    "DELETE /api/integrations/agent-connections/{}": (
        "revoke_agent_connection", "DELETE /integrations/agent-connections/{}"),
    "POST /api/integrations/connections/{}/disconnect": "disconnect_integration",
    "DELETE /api/integrations/github": "disconnect_integration",
    "PATCH /api/integrations/mcp/{}": "set_mcp_server",
    # PAR-8a (task 3903, chat_parity.md section 6.4 rung 5): the other 18 acts of the
    # Workflows app, as the member, in the dark pack studio-workflows. Each write that a
    # card guards sends after approved only.
    "GET /api/workflows/{}/runs": "studio_workflow_runs",
    "GET /api/workflows/runs/{}": "studio_workflow_runs",
    "POST /api/workflows/{}/validate": "studio_workflow_check",
    "GET /api/workflows/catalog": "studio_workflow_catalog",
    "GET /api/workflows/catalog/search": "studio_workflow_catalog",
    "GET /api/workflows/modules": "studio_workflow_catalog",
    "GET /api/workflows/modules/{}": "studio_workflow_catalog",
    "POST /api/workflows/{}/run": "studio_workflow_run",
    "POST /api/workflows/{}/safe-test": "studio_workflow_run",
    "POST /api/workflows": "studio_workflow_save",
    "PUT /api/workflows/{}": "studio_workflow_save",
    "POST /api/workflows/{}/duplicate": "studio_workflow_save",
    "DELETE /api/workflows/{}": "studio_workflow_save",
    # The Copilot of the editor: the helper gives new steps, and the tool saves them
    # to the draft with the PUT of the editor after one card.
    "POST /api/workflows/{}/copilot": "studio_workflow_build",
    "POST /api/workflows/modules/generate": "studio_workflow_module",
    "POST /api/workflows/modules/test": "studio_workflow_module",
    "POST /api/workflows/modules": "studio_workflow_module",
    "PUT /api/workflows/modules/{}": "studio_workflow_module",
    "DELETE /api/workflows/modules/{}": "studio_workflow_module",
    # PAR-9 (task 3950, chat_parity.md section 6.4 rung 8): 26 acts of the Custom Apps,
    # as the member, in the dark pack studio-apps. A publish, a roll back, a share act,
    # a file delete, a restore and a data delete each show ONE card first.
    "GET /api/apps": "custom_app_read",
    "GET /api/apps/pins": "custom_app_read",
    "GET /api/apps/{}": "custom_app_read",
    "GET /api/apps/{}/versions": "custom_app_read",
    "GET /api/apps/{}/usage": "custom_app_read",
    "GET /api/apps/{}/grants": "custom_app_read",
    "GET /api/apps/{}/checkpoints": "custom_app_read",
    "GET /api/apps/{}/me": "custom_app_read",
    "GET /api/apps/{}/files": "custom_app_read",
    "GET /api/apps/{}/files/content": "custom_app_read",
    "GET /api/apps/{}/data/{}": "custom_app_read",
    "GET /api/apps/{}/data/{}/{}": "custom_app_read",
    "PATCH /api/apps/{}": "custom_app_save",
    "POST /api/apps/{}/fork": "custom_app_save",
    "DELETE /api/apps/{}/pin": "custom_app_save",
    "PUT /api/apps/{}/files/content": "custom_app_files",
    "DELETE /api/apps/{}/files/content": "custom_app_files",
    "POST /api/apps/{}/build": "custom_app_files",
    "POST /api/apps/{}/sync": "custom_app_files",
    "POST /api/apps/{}/restore": "custom_app_files",
    "POST /api/apps/{}/publish": "custom_app_publish",
    "POST /api/apps/{}/rollback": "custom_app_publish",
    "POST /api/apps/{}/grants": "custom_app_share",
    "DELETE /api/apps/{}/grants/{}": "custom_app_share",
    "PUT /api/apps/{}/data/{}/{}": "custom_app_data",
    "DELETE /api/apps/{}/data/{}/{}": "custom_app_data",
}

#: A covered action that more than one chat tool sends -> the other tools.
#: The first tool is the row of :data:`COVERED`. The fence checks each tool
#: here as it checks that row: a registered tool whose source names the
#: gateway route of the action. A key must be a key of :data:`COVERED`.
ALSO: dict[str, tuple[str, ...]] = {
    # STU-B2c-2b: one door route, an action id for each verb. A write from chat asks the
    # member first (ask=1), and the resend after the approval runs the stored call.
    "POST /api/studio/apps/{}/actions/{}": (
        "studio_record_create",
        "studio_record_update",
        "studio_record_delete",
        # STU-B2b-2c: a read of a door op (<app>.<op>) through the same route.
        "studio_app_read",
    ),
    # PAR-8a: the change of the draft by the workflow helper saves its steps with the
    # PUT of the editor too.
    "PUT /api/workflows/{}": ("studio_workflow_build",),
    # IN-10b (task 5215): the disconnect card reads what uses the connection first.
    "GET /api/integrations/connections/{}/users": ("disconnect_integration",),
}

#: An action -> (kind, reason). The kind is a key of :data:`EXEMPT_KINDS`.
EXEMPT: dict[str, tuple[str, str]] = {
    # ── The map part (STU-MAPS 11c, task 6242) ──
    "GET /api/maps/tiles/{}/{}/{}": (
        "download",
        "The bytes of one tile of our own street map, which the map part draws. It is no act of a member. "
        "The chat draws a map through its own tool (STU-MAPS MAPS-1b).",
    ),
    "GET /api/maps/boundary/{}": (
        "download",
        "A boundary file that the map part draws: the official outline of India, its states or the "
        "countries (CRX rule 7). It is no act of a member.",
    ),
    # ── Integrations: local connector pairing (LNK-4, task 3661) ──
    "POST /api/integrations/connectors/pair/lookup": (
        "secret",
        "An admin types the one-time code that the connector program shows on the customer's machine. "
        "The code is a device-grant secret (integrations_console.md section 3.8.4). It never goes through "
        "the chat, so a chat message cannot pair a machine.",
    ),
    "POST /api/integrations/connectors/pair/approve": (
        "secret",
        "The admin approves the pairing with that same one-time code, in the console, after reading the "
        "machine, the domain and the data notice. A chat turn must not give access to the books "
        "(integrations_console.md section 3.8.4, remote phishing).",
    ),
    # ── Email ──
    # Task 5536: the chat mail card draws its formatted view.
    "POST /api/email/markdown/preview": (
        "stream",
        "The chat mail card reads the formatted view of its own body, to draw it, and reads it again "
        "after each pause in typing. It sends, saves and changes nothing, and reads no mailbox. The "
        "chat writes the body itself, and the send converts it with the same converter.",
    ),
    "GET /api/email/reply-zero/mark-done": (
        "stream",
        "The Email page reads whether Mark done is on for the organization, to draw its buttons. "
        "No member click sends it. In chat, mark_thread_done marks a thread done on the same route.",
    ),
    # ── Shell ──
    # PAR-13a (task 4928, the owner answer cb7b2e30): the four push rows are acts of one device.
    "GET /api/push/public-key": (
        "device",
        "The browser reads the public key of the server to subscribe its own device to push. "
        "Only that browser can use the key.",
    ),
    "POST /api/push/subscriptions": (
        "device",
        "The browser saves the push address and the keys of its own device. Only that browser "
        "holds them, so a chat turn cannot send them.",
    ),
    "POST /api/push/subscriptions/status": (
        "device",
        "The browser asks if the push address of its own device is still saved. Only that "
        "browser knows its address.",
    ),
    "DELETE /api/push/subscriptions": (
        "device",
        "The browser removes the push address of its own device. Only that browser holds the "
        "address. In chat, home_test_push sends a test notification.",
    ),
    "GET /api/shell/manifest": (
        "stream",
        "The shell reads the installed packages to draw the sidebar and the command bar, and reads them "
        "again every few seconds (PKG-6). No member click sends it. The chat acts on the same records.",
    ),
    "POST /api/shell/feed/open-chat": (
        "chat",
        "\"Open chat\" of a My Day item opens the one chat of that item (NDG-4). A member in a chat is "
        "there already. In chat, home_read lists the same items.",
    ),
    "POST /api/shell/feed/open-item": (
        "stream",
        "The page /open sends it when it loads, to turn the code in the link of a WhatsApp nudge into the "
        "address of the item (WN-4). No member click sends it. With ITEM_CHAT_ORGS on, it can also make the "
        "chat of the item and mark its card as seen. In chat, home_read lists the same items.",
    ),
    "GET /api/shell/layout": (
        "stream",
        "The shell reads the org default of the star set and the preset, to draw the sidebar for a member "
        "with no choice of their own (PKG-17b). No member click sends it. The chat sets no org default here.",
    ),
    # ── AI Studio ──
    "POST /api/studio/skills/match": (
        "stream",
        "The card \"Save this as a skill?\" asks whether a saved skill matches the words of a finished turn, "
        "so it shows no offer for a turn that ran a skill (task 3830). No member click sends it. It reads "
        "only, and it answers a boolean. The chat loads a matched skill on its own.",
    ),
    "GET /api/studio/packages/{}/lifetime": (
        "stream",
        "The app page reads the end date of the private install of the owner, to draw the end-date bar "
        "(PKG-10e-2). No member click sends it. The chat keeps or restores an app with the Keep and Restore rows.",
    ),
    "GET /api/studio/packages/{}/connections": (
        "stream",
        "The IDE reads whether each connection of the draft is met, to draw the Connect lines (I8a). It reads "
        "again after each save and on focus. No member click sends it. In chat, a saved draft that names an unmet connection shows the same Connect card (I8d). The card reads this route, and Mira never asks for a key.",
    ),
    "GET /api/studio/packages/{}/install/consent": (
        "stream",
        "The install consent screen of the app page reads what an install at a scope asks the installer to "
        "agree to (J6b-2, task 1426). It reads again after a 409 consent_changed. No member click sends it, "
        "and it changes nothing. The chat installs with studio_install_package, which shows the same terms on a card first (PAR-9b).",
    ),
    # ── Calendar ──
    "POST /api/calendar/connections/{}/connect": (
        "oauth",
        "Connect Google Calendar or Outlook (CE-10c). The consent happens in the browser, on the page of the "
        "provider. The chat points the member to Calendar settings.",
    ),
    # ── Email ──
    "GET /api/email/attachments/{}/download": (
        "download",
        "The bytes of a mail attachment for a download. The chat reads it with read_email_attachment.",
    ),
    "GET /api/email/messages/{}/html": (
        "download",
        "The HTML body for the reading pane's sandbox frame. The chat reads the text with read_email.",
    ),
    "GET /api/email/messages/{}/inline": (
        "download",
        "An inline picture of a mail for the reading pane. The chat reads the text of the mail.",
    ),
    # P-2c (task 3919): three buttons on the chat's own draft and reply cards.
    "POST /api/email/drafts/save": (
        "chat",
        "The Save to Drafts button of the chat's own draft card, which draft_reply raised. The "
        "member answers that card. The gateway route says that it powers the chat's draft card.",
    ),
    "POST /api/email/reply-card/bcc": (
        "chat",
        "The Bcc row of the chat's own reply card, which compose_reply raised. The member types "
        "an answer on that card. The gateway route says that no tool calls it.",
    ),
    "POST /api/email/reply-card/discard": (
        "chat",
        "The Discard button of the chat's own reply card, which compose_reply raised. The member "
        "answers that card. The gateway route says that the model never calls it.",
    ),
    "GET /api/email/rules/notify-channels": (
        "stream",
        "The rule editor reads which channels of Notify me can deliver, to draw its choices "
        "(task 6997). No member click sends it. In chat, create_rule makes the rule.",
    ),
    "GET /api/email/reply-card/draft-state": (
        "stream",
        "A chat reply card polls whether its own draft is still in Drafts, to refresh its view "
        "(task 1526). No member click sends it. compose_reply reads the same state.",
    ),
    "GET /api/email/oauth/providers": (
        "oauth",
        "The providers that the Connect step offers before it hands the browser to Google or Microsoft.",
    ),
    "GET /api/email/oauth/{}/app": (
        "oauth",
        "The OAuth app of a provider, read by the Connect step before the browser leaves for the provider.",
    ),
    "GET /api/email/oauth/{}/authorize": (
        "oauth",
        "The browser goes to Google or Microsoft to sign in a mailbox. A chat cannot sign in for the member.",
    ),
    "POST /api/email/accounts": (
        "secret",
        "Connects an IMAP mailbox with its password. A secret never goes through the chat.",
    ),
    "POST /api/email/compose-assist/stream": (
        "stream",
        "The streamed form of compose assist in the composer. The chat writes a draft with edit_draft.",
    ),
    # PAR-13c (task 5006, the owner answer 5072291e on task 4920): an upload from the device.
    "POST /api/email/signature/images": (
        "file-upload",
        "The member picks an image on the device for the mail signature. The bytes come from "
        "that device, and a model cannot hold them.",
    ),
    # STU-LOGO (task 5588): the logo of an app. The picture is the src of an image, and an upload
    # comes from the device. The chat makes a logo with studio_logo (the POST row above).
    "GET /api/studio/packages/{}/logo": (
        "download",
        "The PNG of the app logo, as the src of an image. The chat makes a logo with studio_logo.",
    ),
    "PUT /api/studio/packages/{}/logo": (
        "file-upload",
        "The member picks an image on the device as the app logo. A model cannot hold the bytes.",
    ),
    # STU-ART (task 6545): a graphic of an app, which `AppImage` draws in a screen. The chat makes
    # one with studio_image (task 6546).
    "GET /api/studio/packages/{}/assets": (
        "download",
        "The WebP of one graphic of an app, as the picture that a screen draws. It reads, and makes no change.",
    ),
    # STU-ART-4 (task 6547): the graphics sheet of the IDE. The chat makes a graphic with studio_image.
    "GET /api/studio/packages/{}/assets/{}": (
        "download",
        "The WebP of one graphic, as the picture that the graphics sheet shows. It makes no change.",
    ),
    "PUT /api/studio/packages/{}/assets/{}": (
        "file-upload",
        "The member picks an image on the device as a graphic of the app. A model cannot hold the bytes.",
    ),
    # STORE-2 (task 5573): "Upload an app folder". The member picks a zip on the device, and the
    # browser sends its files. An outside agent has studio_check and studio_push for the same act.
    "POST /api/studio/folder/check": (
        "file-upload",
        "The check of a zip that the member picks on the device. It writes nothing.",
    ),
    "POST /api/studio/packages/tree": (
        "file-upload",
        "The save of that zip as a new private draft. A model cannot hold the bytes.",
    ),
    # STU-MCP S2b (task 6521): "Replace an app" with that zip. studio_check and studio_push do the same
    # act for an outside agent.
    "POST /api/studio/packages/{}/tree/check": (
        "file-upload",
        "What a zip that the member picks on the device changes in one app. It writes nothing.",
    ),
    "PUT /api/studio/packages/{}/tree": (
        "file-upload",
        "The save of that zip over the draft of one app. A model cannot hold the bytes.",
    ),
    # ── Team chats ──
    # TC-4 (task 6038, team_chats.md section 7.5 item 7): a group comes from a file that the
    # phone of the admin exports. Both requests send that file.
    "POST /api/team-chats": (
        "file-upload",
        "The admin picks the file that the phone exported for a new group. The bytes come from "
        "that device, and a model cannot hold them.",
    ),
    "POST /api/team-chats/{}/import": (
        "file-upload",
        "The admin picks a newer file of the same group on the device. A model cannot hold the bytes.",
    ),
    # FILES-6b (task 6840, section 7.15.9): the page opens the zip and sends each file by itself.
    "POST /api/team-chats/{}/files/{}": (
        "file-upload",
        "One photo or file of an export that the admin picks on the device. A model cannot hold the bytes.",
    ),
    # TC-WA-3 (task 6218, team_chats.md section 7.12.6): the pairing of the company number.
    "GET /api/team-chats/whatsapp": (
        "member-only",
        "Pairing makes and ends a linked-device credential of the company number. The QR is "
        "that credential, and it goes only to the browser of the admin who scans it. No agent "
        "pairs a number (team_chats.md section 7.12.6).",
    ),
    "POST /api/team-chats/whatsapp/connect": (
        "member-only",
        "Pairing makes and ends a linked-device credential of the company number. The QR is "
        "that credential, and it goes only to the browser of the admin who scans it. No agent "
        "pairs a number (team_chats.md section 7.12.6).",
    ),
    "POST /api/team-chats/whatsapp/cancel": (
        "member-only",
        "Pairing makes and ends a linked-device credential of the company number. The QR is "
        "that credential, and it goes only to the browser of the admin who scans it. No agent "
        "pairs a number (team_chats.md section 7.12.6).",
    ),
    "POST /api/team-chats/whatsapp/disconnect": (
        "member-only",
        "Pairing makes and ends a linked-device credential of the company number. The QR is "
        "that credential, and it goes only to the browser of the admin who scans it. No agent "
        "pairs a number (team_chats.md section 7.12.6).",
    ),
    "POST /api/team-chats/whatsapp/team": (
        "member-only",
        "An admin reads that WhatsApp can block the number, ticks it, and lets the number "
        "write to the team. No agent makes that choice (team_chats.md section 7.12.8).",
    ),
    # ── Notes ──
    "GET /api/notes/meetings/{}/audio": (
        "download",
        "The audio file of a meeting for the player. The chat reads the transcript and the note.",
    ),
    "GET /api/notes/meetings/{}/bot/screenshot": (
        "download",
        "A screenshot of the meeting bot's screen for the diagnostics panel.",
    ),
    "GET /api/notes/meetings/{}/copilot/stream": (
        "stream",
        "The live stream of the meeting copilot during a call.",
    ),
    "GET /api/notes/meetings/{}/events": (
        "stream",
        "The live event stream of a meeting page while it records or transcribes.",
    ),
    "GET /api/notes/meetings/{}/live": (
        "stream",
        "The live transcript stream of the live console during a call.",
    ),
    "POST /api/notes/meetings/{}/live/browser-segment": (
        "stream",
        "A segment of live text that the browser posts while it records. The member starts the recording.",
    ),
    "POST /api/notes/meetings/{}/recordings/{}/chunk": (
        "stream",
        "A chunk of audio that the recorder uploads while it records. The member starts the recording.",
    ),
    "POST /api/notes/stt/live-token": (
        "stream",
        "A short token for the live speech stream of the recorder. It is not an act of the member.",
    ),
    # ── WhatsApp ──
    # PAR-13b (task 4948, ruling 2 of the owner answer 144a6c64 on task 4920).
    # WhatsApp stays under the D115 freeze, so only the label of the row changes.
    "POST /api/me/whatsapp-link/code": (
        "member-only",
        "The link code of the phone is a credential. Only the member makes it, in the app, "
        "and never an agent.",
    ),
    "POST /api/whatsapp/accounts": (
        "secret",
        "Connects a WhatsApp number with its Meta access token. A secret never goes through the chat.",
    ),
    "POST /api/whatsapp/accounts/verify": (
        "secret",
        "Checks a Meta access token before the number connects. A secret never goes through the chat.",
    ),
    "POST /api/whatsapp/org/numbers/{}/reconnect": (
        "secret",
        "Saves a new Meta access token for a company number. A secret never goes through the chat.",
    ),
    "POST /api/whatsapp/connect/embedded": (
        "oauth",
        "The return step of Meta's embedded sign-up, after the member signs in to Meta.",
    ),
    # ── Knowledge ──
    "POST /api/knowledge/sources/google_drive/connect": (
        "oauth",
        "Starts the Google Drive sign-in. The browser goes to Google, and the member consents there.",
    ),
    # ── Workflows ──
    "GET /api/workflows/runs/{}/stream": (
        "stream",
        "The live event stream of a workflow run in the editor. The run itself is a row of its own.",
    ),
    # ── Custom Apps ──
    "GET /api/apps/{}/bundle": (
        "download",
        "The built bundle of a Custom App that the sandbox frame loads. It is code, not an act.",
    ),
    "POST /api/apps/{}/consent": (
        "oauth",
        "The member's consent to the data that a Custom App asks for, given on the app's consent screen.",
    ),
    # ── Agent Registry ──
    "GET /api/observability/activity/stream": (
        "stream",
        "The live activity stream of the Agent Registry's office view.",
    ),
    # ── People ──
    # PAR-13c (task 5006, the owner answer 5072291e on task 4920): uploads from the device.
    "POST /api/people/{}/avatar": (
        "file-upload",
        "The member picks a profile picture on the device. The bytes come from that device, and "
        "a model cannot hold them.",
    ),
    "DELETE /api/people/{}/avatar": (
        "file-upload",
        "It clears the picture that the member uploaded from the device. The paired upload is an "
        "act of the UI, so the owner ruled that the clear goes with it.",
    ),
    "POST /api/people/{}/resume": (
        "file-upload",
        "The member picks a resume file on the device. The bytes come from that device, and a "
        "model cannot hold them.",
    ),
    "POST /api/tasks/people/{}/resume": (
        "file-upload",
        "The member picks a resume file on the device for the people record. The bytes come "
        "from that device, and a model cannot hold them.",
    ),
    # ── Memory ──
    # P-5b-1 (task 3114, owner answer OD5 A of 2026-11-25): an EXEMPT row of an
    # existing kind counts as paid. The P-2c precedent (task 3919) is the kind chat.
    "POST /api/chat/memories": (
        "chat",
        "The chat files its own conversation in the member's memory when its panel closes "
        "(lib/chatMemorySave.ts, H-236 follow-up). No member click sends it. It is the "
        "chat's own transport, and the gateway extracts the memory of each named-agent turn "
        "at the end of the run.",
    ),
    # ── Chat ──
    "GET /api/agent/artifacts/file": (
        "download",
        "The bytes of an agent's file for a preview or a download. The chat lists files with list_artifacts.",
    ),
    # STU-D13d (task 1421): the "Open PDF" link of the recordPdf block. BRAIN-3 (task 6535):
    # the chat makes the PDF with `pdf_field` of studio_record_update, through the same declared
    # render action, after one approval card. It is dark behind STUDIO_CHAT_RENDER_ORGS.
    # STU-L1b (task 4877): the source of an approved screen, which the sandbox frame of a code
    # view compiles and runs. It is code, not an act, like the bundle of a Custom App.
    "GET /api/studio/packages/{}/screen": (
        "download",
        "The source of an approved Studio screen that the sandbox frame loads. It is code, not an act.",
    ),
    # STU-FILE Q6 (task 5774): the upload of a file for a file field of a record. The parent page opens
    # the picker and sends the bytes. The chat saves the {id} with the write that names it.
    "POST /api/studio/packages/{}/objects/{}/files": (
        "file-upload",
        "The member picks a file on the device for a file field of a Studio record. A model cannot hold the bytes.",
    ),
    "GET /api/studio/packages/{}/objects/{}/records/{}/files/{}": (
        "download",
        "The bytes of a stored file of a Studio record, opened in a new tab. The chat reads the record.",
    ),
    # STU-MCP S2b (task 6521): "Download the data" puts one backup in a zip on the device.
    "GET /api/studio/packages/{}/backups/{}": (
        "download",
        "The tables of a data backup, for the zip that the member downloads. studio_backups lists the backup.",
    ),
    "GET /api/studio/packages/{}/backups/{}/records": (
        "download",
        "The records of a data backup, for the zip that the member downloads. studio_backups lists the backup.",
    ),
    "GET /api/studio/packages/{}/backups/{}/files": (
        "download",
        "The file list of a data backup, for the zip that the member downloads. studio_backups lists the backup.",
    ),
    "GET /api/studio/packages/{}/backups/{}/files/{}": (
        "download",
        "The bytes of a file of a data backup, for the zip that the member downloads. studio_backups lists the backup.",
    ),
    "GET /api/agent/workspace/{}/file": (
        "download",
        "The bytes of a chat file for the viewer and the download button. The chat writes and reads its files itself.",
    ),
    # PAR-13c (task 5006, the owner answer 5072291e on task 4920): two file
    # uploads from the device. The chat paperclip calls the workspace upload,
    # and the email rule editor calls the artifacts upload.
    "POST /api/agent/artifacts/upload": (
        "file-upload",
        "The member uploads a file from the device in the email rule editor. The bytes come "
        "from that device, and a model cannot hold them.",
    ),
    "POST /api/agent/workspace/{}/upload": (
        "file-upload",
        "The member uploads a file from the device into the folder of a chat. The bytes come "
        "from that device, and a model cannot hold them.",
    ),
    # PAR-11 part c (task 4014): three requests that are no act of a member in the
    # chat. Task 4014 says that a row only the browser can do takes a reason,
    # and no new kind. PAR-13c (task 5006) later exempted the two file uploads as
    # `file-upload`, a kind that the owner added.
    "PATCH /api/agent/workspace/{}": (
        "chat",
        "The app builder binds its own chat to the folder of the app when the page opens "
        "(build/apps/[slug]/edit/page.tsx). No member click sends it. It sets the folder of the "
        "chat's own saved thread.",
    ),
    "POST /api/artifacts/compile": (
        "download",
        "The preview of a React file that an agent wrote. The card builds it to draw it "
        "(SandboxedReact.tsx), and no member click sends it. The workbench runs the build, and "
        "the gateway only counts the slot (artifact_compile.py). The chat writes the source "
        "itself.",
    ),
    "POST /api/documents/pdf": (
        "download",
        "The Download PDF button of a saved report (reportFiles.ts). The browser saves the PDF as "
        "a file on the device. The chat reads the report itself, and make_document makes a PDF in "
        "the chat.",
    ),
    "GET /api/auth/me/chat-decisions": (
        "chat",
        "Reads the kept decisions of this chat to draw the chips under the answer (HRD-12b). "
        "It is the chat's own card. Mira holds the same list in her context.",
    ),
    "POST /api/auth/me/chat-decisions/undo": (
        "chat",
        "The Undo of a kept decision, on the chip in the chat (HRD-12b). It is the chat's own card. "
        "In the chat, the member says it and Mira calls drop_correction.",
    ),
    "GET /api/chat/active-sessions": (
        "stream",
        "A poll of the runs that are live, for the rail's spinners. The chat is the run.",
    ),
    "GET /api/chat/sessions/{}/messages": (
        "chat",
        "Reads the saved turns of a thread to draw it. It is the chat's own record.",
    ),
    # WS-60 AM-10 (task 6041): the count in the delete dialog of a chat.
    "GET /api/artifacts": (
        "chat",
        "The delete dialog of a chat counts the files that stay (lib/chatDelete.ts). The read has "
        "no click of its own. The member's act is the delete, and delete_chat sends it.",
    ),
    # WS-60 AM-2a (task 6146): the page of one kept file.
    "GET /api/artifacts/{}": (
        "chat",
        "The page /artifacts/<id> reads the row that its address names, to draw the viewer. "
        "The member's act is the click on a row of the library, and a link is its twin.",
    ),
    "GET /api/artifacts/{}/content": (
        "chat",
        "The viewer of a kept file reads its bytes to draw them. No member act of its own: "
        "the open is the click on a row of the library.",
    ),
    # PAR-11 part a (task 4012): three requests that the chat sends by itself.
    "GET /api/chat/pending-asks": (
        "chat",
        "The chat draws its own cards again after a reload or a parked run (WS-51 S2, "
        "lib/pendingAsks.ts). No member click sends it. It is the chat's own card, and the "
        "member answers the card.",
    ),
    "POST /api/chat/suggestions": (
        "chat",
        "The chat asks a model for three follow-up chips after each answer (AgentChat.tsx). "
        "No member click sends it. It is part of the chat's own composer, and the member "
        "types the same words as a turn.",
    ),
    "GET /api/models/all": (
        "chat",
        "The chat reads the model list for the picker of its own composer when the picker "
        "loads (AgentChat.tsx). No member click sends it. The model of a turn is the chat's "
        "own setting.",
    ),
    "GET /api/chat/sessions/{}/room-stream": (
        "stream",
        "The live event stream of a shared chat room. The chat reads the room as it runs.",
    ),
    "POST /api/agent/cancel": (
        "chat",
        "Stops the running turn. It is the chat's own stop button.",
    ),
    "POST /api/agent/chat": (
        "chat",
        "Sends a turn to the assistant. The member does it by typing in the chat.",
    ),
    "GET /api/agent/transcribe": (
        "chat",
        "Reads whether the message box shows the mic (VOX-1). It is part of the chat's own composer.",
    ),
    "POST /api/agent/transcribe": (
        "chat",
        "Turns the member's spoken words into text in the message box (VOX-1). The member then sends it as a turn.",
    ),
    "POST /api/agent/respond-input": (
        "chat",
        "Answers a card that the chat asked. It is the chat's own transport.",
    ),
    "POST /api/chat/sessions": (
        "chat",
        "Saves a new thread when the member starts a chat. It is the chat's own record.",
    ),
    "POST /api/chat/sessions/{}/brief": (
        "chat",
        "Asks the assistant for the brief as a turn of the thread.",
    ),
    "POST /api/chat/sessions/{}/buddy-hello": (
        "chat",
        "Posts the hello once, on a member's first visit (BUD-1). The shell sends it, not the member.",
    ),
    "POST /api/chat/sessions/{}/continue": (
        "chat",
        "The pill of a held chat carries the member's last typed words to a fresh chat (WT-2). "
        "It is the chat's own move, and the member sends the text. CO-19a: the move mode opens "
        "a new chat for the words that the member typed in the message box.",
    ),
    "POST /api/chat/sessions/{}/supersede": (
        "chat",
        "Removes the member's newest turn before its words move to a new chat (CO-19a). "
        "It is the chat's own edit step.",
    ),
    "POST /api/chat/sessions/{}/compact": (
        "chat",
        "Folds the old turns of a thread into a summary. It is the chat's own context step.",
    ),
    "POST /api/chat/sessions/{}/messages": (
        "chat",
        "Saves the turns of a thread. It is the chat's own record.",
    ),
    "POST /api/chat/sessions/{}/presence": (
        "stream",
        "The heartbeat that shows who is in a shared room. It is not an act of the member.",
    ),
    "POST /api/chat/sessions/{}/reminder-open": (
        "chat",
        "Opens a reminder as a turn of the thread. It is the chat's own transport.",
    ),
    # ── Shell, Home and approvals ──
    "GET /api/health": (
        "health",
        "The gateway health ping that the chat recovery and the service banner read.",
    ),
    # USG-2 (task 7035, operator_usage_analytics.md section 5.1).
    "POST /api/usage/presence": (
        "stream",
        "The heartbeat of the app shell: which module is on the screen, once a minute. It is no act "
        "of the member, and the gateway writes nothing for an agent.",
    ),
    # ── Settings and the assistant profile ──
    "GET /api/accounts": (
        "session",
        "The accounts of this browser for the account switcher. A chat runs inside one account.",
    ),
    "GET /api/auth/session": (
        "health",
        "The probe that confirms a sign-out. It reads the browser's own session.",
    ),
    # SGN-3 (task 6616): the control "Who can join" (signin_and_joining.md section 4.2).
    "GET /api/admin/organization/domain-join": (
        "member-only",
        "The state of the switch below. Only an owner reads it, on Settings, beside the switch. "
        "The gateway refuses an agent.",
    ),
    "PUT /api/admin/organization/domain-join": (
        "member-only",
        "The switch opens the company to each person with an address at its domain, with no more "
        "approval. It decides who becomes a member, so an owner does it in person, and the "
        "gateway refuses an agent.",
    ),
    # SGN-4a (task 6944): the same control takes the domain away from the company.
    "DELETE /api/admin/organization/domain-join": (
        "member-only",
        "It takes each mail domain away from the company, so people at that address no longer "
        "find it. It decides who can become a member, so an owner does it in person, and the "
        "gateway refuses an agent.",
    ),
    # ORG-USAGE-1 fix round 1 (task 6259): the check that draws the Usage tab.
    "GET /api/admin/usage/status": (
        "health",
        "A probe with no data: it says only whether the usage report is on for this org and this "
        "admin, so the page draws the Usage tab. The report read itself is a DEBT row of P-8.",
    ),
    # ORG-USAGE-2c (task 6260): the CSV of the usage report (launch_surface.md section 12.8).
    "GET /api/admin/usage/members.csv": (
        "download",
        "Streams the CSV file of the usage report for an admin to open in a spreadsheet. A file "
        "is for the browser. The report read itself is a DEBT row of P-8.",
    ),
    "GET /api/me/usage/status": (
        "health",
        "A probe with no data: it says only whether the own usage page is on for this org and "
        "this member, so the account menu draws Your usage. The own read is a DEBT row of P-8.",
    ),
    "POST /api/accounts/{}": (
        "session",
        "Switches or signs out an account of this browser. The browser owns its session.",
    ),
    # PUSH-ASK (task 4960). Both act on the web push subscription of this browser.
    "POST /api/accounts/push-enable": (
        "session",
        "Saves this browser's own push subscription for another signed-in account. A chat has "
        "no browser subscription and runs inside one account.",
    ),
    "POST /api/accounts/push-status": (
        "session",
        "Reads which accounts of this browser get its pushes, for the account switcher. A chat "
        "runs inside one account.",
    ),
    "POST /api/auth/callback/resend": (
        "session",
        "Sends the sign-in code again from the sign-in form. A chat runs only after sign-in.",
    ),
    # PAR-13b (task 4948, ruling 2 of the owner answer 144a6c64 on task 4920).
    "PUT /api/auth/me/agent-access": (
        "member-only",
        "Only the member sets the agent-access switch, in the app, and never an agent "
        "(external_agent_access.md EA-6h). A model must never change its own access.",
    ),
    # ── Admin, members and billing ──
    "POST /api/signup": (
        "session",
        "Creates an account and an organization. A person who signs up has no chat yet.",
    ),
    # Task 6206: the no-company screen asks whether signup is open.
    "GET /api/signup/status": (
        "session",
        "Tells the no-company screen whether signup is open. The person has no company, so no chat.",
    ),
    # ── Integrations ──
    "GET /api/agent-access/requests/{}": (
        "chat",
        "The approval card in the chat reads its own request to draw it, also after a reload "
        "(STU-B2c-2c). It is the chat's own card. The tool result gives Mira the request.",
    ),
    "GET /api/agent-kit": (
        "download",
        "Lists the clients of the agent kit for the download block (KIT-4b). The chat reads the playbook.",
    ),
    "GET /api/agent-kit/{}": (
        "download",
        "Streams the zip of the agent kit for one client (KIT-4b). A zip is a file for the browser.",
    ),
    "GET /api/agent-kit/studio-app.zip": (
        "download",
        "Streams the outside kit of a Studio app (ONE-6). A zip is a file for the browser. The chat"
        " reads the same rules with read_playbook, topic studio-app.",
    ),
    "POST /api/agent-access/authorize/approve": (
        "oauth",
        "The member's approval on the consent screen of an outside agent (MCP OAuth).",
    ),
    "POST /api/agent-access/authorize/check": (
        "oauth",
        "The consent screen of an outside agent (MCP OAuth). The member answers it in the browser.",
    ),
    # EA-19d (D-EA-5, spec §10.9): the box token routes. The page shows the token once, so a
    # secret never goes through the chat. The routes are person-only: an agent cannot mint.
    "POST /api/agent-access/box-tokens": (
        "secret",
        "Makes a box token and shows it once. A secret never goes through the chat, and an agent may not mint.",
    ),
    "POST /api/agent-access/box-tokens/check": (
        "secret",
        "Asks for the one-time ticket of a box token. The token is a secret, and the route is person-only.",
    ),
    "POST /api/agent-access/box-tokens/revoke-all": (
        "secret",
        "Revokes every box token of the organization. An admin acts on a box token only in the page.",
    ),
    "POST /api/agent-access/box-tokens/{}/rotate": (
        "secret",
        "Gives a box a new token and shows it once. A secret never goes through the chat.",
    ),
    # STU-MCP S3d (task 6516, ai_studio.md section 6.9): the press of Publish on a prepared version.
    # Owner answer 62e27de6 on task 6734, 2026-12-27: "Only my press in Studio".
    "POST /api/studio/packages/{}/backups/{}/{}": (
        "member-only",
        "An agent prepared this version for an app that other people use. Only a person presses "
        "Publish, in Studio. studio_backups tells the member what the version changes.",
    ),
    # CLD-3b (task 6562, metorite_forge.md section 19.3): the member's Claude cloud place.
    "POST /api/agent-access/cloud-places": (
        "member-only",
        "Adds the member's own Claude cloud place, where an agent can start on the member's paid "
        "plan. The gateway refuses a signed agent (metorite_forge.md section 19.5).",
    ),
    "DELETE /api/agent-access/cloud-places/{}": (
        "member-only",
        "Removes the member's own Claude cloud place. The gateway refuses a signed agent "
        "(metorite_forge.md section 19.5).",
    ),
    "GET /api/integrations/api/salesforce": (
        "oauth",
        "API-11. Reads whether the org's Salesforce connection is set up, for the admin's form.",
    ),
    "GET /api/integrations/api/zoho_books": (
        "oauth",
        "API-5. Reads the state of the Zoho Books consent and the choices of the admin's own pending pick.",
    ),
    "POST /api/integrations/api/salesforce/connect": (
        "secret",
        "API-11. The admin gives the app's key and secret. A secret never goes through the chat.",
    ),
    "POST /api/integrations/api/zoho_books/cancel": (
        "oauth",
        "API-5. The admin leaves the Zoho Books consent: the gateway revokes the pending sign-in.",
    ),
    "POST /api/integrations/api/zoho_books/pick": (
        "oauth",
        "API-5. The return step of the Zoho Books consent: the admin picks one Books organization.",
    ),
    "POST /api/integrations/api/zoho_books/start": (
        "oauth",
        "API-5. Starts the Zoho Books consent. The browser goes to Zoho, and the admin approves it there.",
    ),
    "POST /api/integrations/configure": (
        "secret",
        "Saves the keys of an integration. A secret never goes through the chat.",
    ),
    "POST /api/integrations/github/app/confirm": (
        "oauth",
        "The return step of the GitHub App install, after GitHub sends the browser back.",
    ),
    "POST /api/integrations/github/app/start": (
        "oauth",
        "Starts the GitHub App install. The browser goes to GitHub, and the member approves it there.",
    ),
    "POST /api/integrations/mcp/{}/oauth/start": (
        "oauth",
        "Starts the OAuth sign-in of an MCP server. The browser goes to the provider.",
    ),
    # IN-8e (integrations_console.md §3.6.12): the form of the company's own client.
    "GET /api/integrations/mcp/{}/oauth/client": (
        "oauth",
        "The form of the company's own OAuth client of an MCP server, before the sign-in. "
        "Its secret never goes through the chat.",
    ),
    "PUT /api/integrations/github/token": (
        "secret",
        "Saves a GitHub token. A secret never goes through the chat.",
    ),
    # PAR-6a (task 3109): the Add form of an MCP server sends its headers, its env vars
    # and its command in the body. The owner decided that secrets stay in the UI (D-PAR-7).
    # An add by URL only, with no secret, is the open question of PAR-6b (task 3932).
    "POST /api/integrations/mcp": (
        "secret",
        "Adds an MCP server with its headers, env vars or command. A secret never goes "
        "through the chat. An add by URL only is the open question of PAR-6b (task 3932).",
    ),
    # ── Agent Registry ──
    # PAR-10b-2b (task 4835, owner answer e9ef8df1 on task 4818, section 7 item 22).
    "GET /api/agent/mutations/{}/diff": (
        "operator-ui",
        "The Show diff of a pending commit on the Agents page. The diff is the source of a "
        "shared agent, and no pattern can prove that a code diff holds no secret. The chat "
        "reads the queue without it.",
    ),
}

#: An action -> the wave that gives the chat a tool for it.
DEBT: dict[str, str] = {
    # B1b-4 (task 3374): /studio/mcp-tools refreshes the cached tool list of one MCP server
    # and approves the text of one tool. No chat tool sends either. A later chat tool pays both.
    # ⚠️ The call of the refresh is a POST (mcpToolsApi.refreshServer). The reader of the fence
    # finds the path in refreshPath, with no fetch beside it, so it names the action GET.
    "GET /api/studio/mcp/{}/refresh": "P-9",
    "POST /api/studio/mcp/{}/tools/{}/approve": "P-9",
    # CONN-2 (task 7421): /studio/approvals approves the company account that an app reads with.
    # No chat tool sends it. The approve is a decision of a second person, on the screen.
    "POST /api/studio/packages/{}/versions/{}/approval/account": "P-9",
    # SHARE-3a-2b (task 6862): the window "Who can use this app" takes the app from a team or from everyone.
    # SHARE-3a-5 (task 6863) builds the chat twin.
    "DELETE /api/studio/packages/{}/install": "P-9",
    # ── Tasks ──
    # The owner decides: retire the /tasks button, or build a tool with a card.
    "POST /api/tasks/ai/backfill-context": "P-1",
    # ── Calendar ──
    # CE-10c (task 66): the Connected calendars section of Calendar settings. P-1a (task 3112)
    # paid the list read, and P-1c (task 3923) paid Sync now and the switch.
    # Disconnect waits for the owner's decision on C-04 (task 3923): the C-04 eval
    # allows no destructive My Tasks tool, and only the owner may amend it.
    "DELETE /api/calendar/connections/{}": "P-1",
    # CE-19 (task 3774): Accept, Maybe or Decline of an Outlook meeting. The reply
    # reaches a real person, so the chat tool (task 5000) needs its own card.
    "POST /api/tasks/calendar/entries/{}/rsvp": "P-1",
    # CE-19b (task 4997): the same answer for a mailed invite, by one reply mail.
    "POST /api/tasks/calendar/invites/{}/reply": "P-1",
    # CE-16f (task 5056): Add to calendar or Dismiss. The chat tool (task 5071)
    # needs its own card.
    "POST /api/tasks/calendar/invites/{}/choice": "P-1",
    # MEET-2 (task 5916): the New event window makes a meeting, tries a failed send again and reads
    # what an account can send. The invite reaches a real person, so the chat tool (MEET-4, task 5919)
    # needs its own card and a press of the member.
    "POST /api/tasks/calendar/entries": "P-1",
    "POST /api/tasks/calendar/entries/{}/send": "P-1",
    "GET /api/tasks/calendar/connections/{}/send-options": "P-1",
    # MEET-3 (task 5917): the change and the cancel of a sent meeting. Each one mails the guests,
    # so the chat tool (MEET-4, task 5919) needs its own card and a press of the member.
    "PATCH /api/tasks/calendar/entries/{}": "P-1",
    "DELETE /api/tasks/calendar/entries/{}": "P-1",
    # ── Email ──
    # P-2c (task 3919) left it here. create_rules_from_prompt does the same act
    # through generate/preview and rules/batch, behind its card. /rules/generate
    # runs the model again and saves what it makes, so the card would not show
    # the saved rules. The owner accepts the debt, or the gateway changes.
    "POST /api/email/rules/generate": "P-2",
    # SG-3b (task 2496) and SG-3c (task 2497): the signature form. SG-6 (task 2182) pays the four rows with
    # get_signature and set_signature, whose card draws the preview.
    "GET /api/email/signature/settings": "P-2",
    "PUT /api/email/signature/settings": "P-2",
    "POST /api/email/signature/preview": "P-2",
    "POST /api/email/signature/fix-images": "P-2",
    # PAR-13c (task 5006) exempted POST /api/email/signature/images as `file-upload`.
    # ── Notes ──
    # Task 4271 built the reads with no side effect. These five GET rows stay, each for its side effect.
    # The status check calls the worker, which opens Chromium on the bot profile (meeting_bot.py:1145, google_login.py:163).
    "GET /api/notes/bot/identity": "P-4",
    # Poll-on-read: _refresh_bot writes meeting_bot and meeting rows and can start an ingest (meeting_bot.py:931, 583-618).
    "GET /api/notes/bots/active": "P-4",
    # Poll-on-read: _refresh_bot of an active bot writes rows and can start an ingest (meeting_bot.py:964).
    "GET /api/notes/meetings/{}/bot": "P-4",
    # The read fills the context cache that the copilot then uses with no deep lookups (copilot_context.py:365, copilot.py:315).
    "GET /api/notes/meetings/{}/context": "P-4",
    # The read makes a speaker registry that no path drops after the pipeline ran (live_speakers.py:294-295).
    "GET /api/notes/meetings/{}/live/roster": "P-4",
    "POST /api/notes/actions/{}/dispatch": "P-4",
    "POST /api/notes/bot/identity/interactive": "P-4",
    "POST /api/notes/bot/identity/sign-in": "P-4",
    "POST /api/notes/meetings/bot-join": "P-4",
    "POST /api/notes/meetings/{}/actions/approve-all": "P-4",
    # P-4g (task 4727): no card can show the agenda that the model writes before the model runs.
    "POST /api/notes/meetings/{}/agenda/chat": "P-4",
    "POST /api/notes/meetings/{}/bot/stop": "P-4",
    # P-4g (task 4727): AGENT-SAFE, but no owner-checked read shows deep_context today, so no card can show the old value. It waits for a gateway change.
    "POST /api/notes/meetings/{}/context/deep": "P-4",
    # P-4g (task 4727): no card can show the speaker names that the model gives before the model runs.
    "POST /api/notes/meetings/{}/identify-speakers": "P-4",
    "POST /api/notes/meetings/{}/live/copilot": "P-4",
    "POST /api/notes/meetings/{}/recordings/start": "P-4",
    "POST /api/notes/meetings/{}/recordings/{}/complete": "P-4",
    "POST /api/notes/meetings/{}/retranscribe": "P-4",
    "POST /api/notes/meetings/{}/share/email/draft": "P-4",
    # P-4g (task 4727): owner-gated (task 4728). It overwrites the member's note, and its auto-dispatch can mail a real person.
    "POST /api/notes/meetings/{}/summarize": "P-4",
    "POST /api/notes/meetings/{}/upload": "P-4",
    # ── WhatsApp ──
    "DELETE /api/whatsapp/accounts/{}": "P-4",
    # PAR-13b (task 4948) exempted POST /api/me/whatsapp-link/code as `member-only`.
    "POST /api/whatsapp/accounts/{}/history-sync": "P-4",
    "POST /api/whatsapp/chats/{}/send": "P-4",
    # ── People ──
    # PAR-13c (task 5006) exempted the avatar upload and clear and the two resume
    # uploads as `file-upload`.
    "PATCH /api/tasks/people/{}": "P-5",
    # ── Memory ──
    "DELETE /api/memory/{}/{}": "P-5",
    "GET /api/memory/{}": "P-5",
    "GET /api/memory/{}/status": "P-5",
    "POST /api/memory/{}/search": "P-5",
    # ── Workflows ──
    # PAR-8a (task 3903) paid each Workflows row. The Workflows app has no debt.
    # ── Custom Apps ──
    # PAR-9 (task 3950) paid 26 rows. The code of an app sends these two through the
    # cc bridge (ccBridge.ts), and no member click sends them. No kind of EXEMPT_KINDS
    # fits, so each waits for an owner ruling (chat_parity.md section 6.4, PAR-9).
    # Task 5280: the library card deletes an App Workshop app. Task 5291 builds the chat tool.
    "DELETE /api/apps/{}": "P-6",
    "POST /api/apps/{}/ai/complete": "P-6",
    "POST /api/apps/{}/tools/{}": "P-6",
    # ── Agent Registry ──
    # Task 3970 (PAR-10 part a) paid 9 reads and the avatar write. PAR-10b-1
    # (task 4018) paid the skills write and the rename. PAR-10b-2a (task 4834)
    # paid the register, the pull and the remove. PAR-10b-2b (task 4835) paid the
    # re-mutate, the delete and the dismiss, and made the diff read an exemption.
    # The approve and the reject of a commit are ONE action of the page
    # (act(id, "approve" | "reject")). The owner kept the approve on the page only
    # (chat_parity.md section 7, item 20), so the row stays debt for good: a member
    # cannot approve from the chat. agent_registry_reject_mutation does the reject
    # half, and DEBT_HALF_PAID names it, so no table claims the whole row.
    "POST /api/agent/mutations/{}/{}": "P-6",
    # MCAP-3 (task 4490) added the machine list of the Agents map. MCAP-4 (task 4491)
    # paid it with agent_registry_machines (COVERED).
    # ── Chat ──
    # PAR-11 part c (task 4014) left the two file uploads here. PAR-13c (task 5006,
    # the owner answer 5072291e on task 4920) exempted both as `file-upload`.
    # PAR-11 part a (task 4012): the thumbs up or down on one answer of the chat
    # (MessageActionBar.tsx) is a click of the member, so no kind fits by the rule
    # of section 2. The vote names the id of one saved answer, and a turn of the chat
    # cannot tell which answer the member means. It waits for an owner ruling: a
    # button of the chat's own answer, as the cards of P-2c, would make it a chat row.
    "POST /api/feedback": "P-7",
    # ── Shell, Home and approvals ──
    # PAR-8b (task 3903) paid 9 of the 16 shell rows. The two rows of the
    # approval queue stay: the safety fence test_no_person_present.py refuses a tool that
    # names /actions/pending, a read too, and the decision waits for the owner
    # (chat_parity.md section 7, item 6). pending_actions has no requester column, so a
    # tool cannot tell an action that the chat itself asked for.
    "GET /api/actions/pending": "P-7",
    "POST /api/actions/pending/{}/{}": "P-7",
    # PAR-8b: five rows that no kind of EXEMPT_KINDS fitted. PAR-13a (task 4928, the owner
    # answer cb7b2e30) exempted the four push rows as `device`. Only the intent row still waits.
    # The model step of the command bar: the member's own turn does that job in the chat. It
    # needs an owner ruling on the kind.
    "POST /api/shell/intent": "P-7",
    # ── AI Studio ──
    # STU-G16c-2 (task 5162): the preview of the draft screens sends the compile result of each
    # screen, from the browser of the author. No chat tool sends it, because only a browser
    # compiles (D202.4). studio_check_screen reads the results with the GET. No exemption kind
    # fits, and a new kind is an owner decision.
    "PUT /api/studio/packages/{}/files/check": "P-9",
    # LOOK-4c-2 (task 5183): the preview page sends the layout report of the first page, from the
    # browser of the owner. No chat tool sends it, because only a browser measures a page, and the
    # model never passes a report. studio_check_look reads it. The same case as the row above.
    "PUT /api/studio/packages/{}/layout-report": "P-9",
    # SBX-6d (task 4802): /studio/approvals reads the files, the scopes, the packages and the
    # last runs of one pending tool version (SBX-6c route). No chat tool reads it yet. A
    # chat read for the approver pays it in P-9 (task 3115), beside studio_list_approvals.
    "GET /api/studio/approvals/{}/versions/{}": "P-9",
    # ── Settings and the assistant profile ──
    # PAR-14 (task 5117) paid Forget everything, the interview reset and the
    # summary deletes with profile_delete (COVERED).
    # PAR-5 (task 3108) left the write of the agent switch here. PAR-13b (task
    # 4948, owner answer 144a6c64) exempted it as `member-only` (EA-6h).
    # OI-6a (task 7092): the company details that a quote prints, dark behind
    # ORG_DOCUMENT_DETAILS_ORGS. CON-6 (task 7093) pays both: Mira drafts the
    # details from an old quote, and an admin confirms them.
    "GET /api/settings/document-details": "P-8",
    "PUT /api/settings/document-details": "P-8",
    # ── Admin, members and billing ──
    "GET /api/billing/catalog": "P-8",
    "GET /api/billing/members": "P-8",
    "GET /api/billing/orders/{}": "P-8",
    "GET /api/billing/summary": "P-8",
    "GET /api/billing/usage/activity": "P-8",
    "GET /api/billing/usage/apps": "P-8",
    "GET /api/billing/usage/members": "P-8",
    "POST /api/admin/members/invite": "P-8",
    # Task 7139: "Add credits" and "Ask an admin". Neither moves a credit.
    "POST /api/billing/credit-ask": "P-8",
    "POST /api/billing/credit-request": "P-8",
    "POST /api/billing/orders": "P-8",
    "POST /api/billing/orders/{}/redeem": "P-8",
    # ACC-2 (task 3988): "Who can use" on a connection. A write of a rule is an
    # access write. The chat tool is ACC-4 (task 3990), and it waits for the owner
    # decision of PAR-6b (task 3932).
    # SRV-5d (task 7396): the switch of the work log of agent sessions, dark
    # behind FORGE_LOG_ORGS. No chat tool reads or sets it. The write takes a
    # person only on the server. Neither row reads the text of a log.
    # ⚠️ No tool may pay these two rows (metorite_forge.md §23.5 E). Their right
    # kind is a member-only exemption, and they wait for that ruling of the owner.
    "GET /api/admin/agent-work-log": "P-8",
    "PUT /api/admin/agent-work-log": "P-8",
    "GET /api/admin/integration-access": "P-8",
    "PUT /api/admin/integration-access/{}": "P-8",
    # ORG-USAGE-1 (task 6259, launch_surface.md section 12): the usage report of
    # Organisation, dark behind MEMBER_USAGE_ORGS. No chat tool reads it yet. A
    # read of the counts in the org-admin pack pays it in P-8.
    "GET /api/admin/usage/members": "P-8",
    # SGN-7 (task 6620, signin_and_joining.md section 4.5): the members who wait
    # for a seat, dark behind SEAT_WAITING_ORGS. No chat tool reads them yet. A
    # field of `list_members` in the org-admin pack pays it in P-8.
    "GET /api/admin/members/waiting": "P-8",
    # ORG-USAGE-3a (task 6261, launch_surface.md section 12): the member's own
    # usage counts, behind MEMBER_USAGE_ORGS, which is `*` since 2026-12-13. No
    # chat tool reads them yet. A read of the member's own counts in the
    # org-admin pack, beside the read of the report, pays it in P-8.
    "GET /api/me/usage": "P-8",
    # ── Integrations ──
    # PAR-6a (task 3109) paid 17 rows. The four left wait for an owner decision
    # (PAR-6b, task 3932).
    # EA-17c-2: Change access in the AI agents view. The chat tool is not built:
    # a change of a grant waits for the owner.
    "PATCH /api/agent-access/connections/{}": "P-8",
    # MCP-P1b-1: Approve or Decline on AppRequestCard. In a chat, the card of
    # STU-B2c-2c (task 1866) is the chat surface of the decision: the member
    # presses Approve or Decline on the card. No chat tool decides, because
    # Mira calls as the member and would approve her own change. So the
    # decision stays debt of P-8. Fence: test_integrations_admin_tools.py.
    "POST /api/agent-access/requests/{}/decision": "P-8",
    # A save of a custom API definition.
    "POST /api/integrations/custom": "P-8",
    # MIR-2a (task 4710): the Salesforce copy on the connection sheet. Its read, Sync
    # and Delete are admin acts with no chat tool yet. Paid by task 3932 (PAR-6b).
    "GET /api/integrations/api/salesforce/mirror": "P-8",
    "POST /api/integrations/api/salesforce/mirror/sync": "P-8",
    "DELETE /api/integrations/api/salesforce/mirror": "P-8",
    # MIR-2c (task 4908): the objects to include on the same sheet. The admin
    # saves the list in the UI, and no chat tool does it yet. Paid by task 3932.
    "PUT /api/integrations/api/salesforce/mirror/include": "P-8",
    # CSY-9 (task 3409): the side panel of an MCP server reads what the chat reads
    # (the server brief) and the chat use in 7 days. Both are admin reads, and no
    # chat tool reads them yet. No task of P-8 pays them yet.
    "GET /api/integrations/mcp/{}/brief": "P-8",
    "GET /api/integrations/mcp/{}/use": "P-8",
    # SEM-16a (task 3746): the data model part of the same panel. The read, Accept or
    # Reject of one item, Approve and Read it again are admin acts on a dark flag
    # (CONNECTION_MODEL_ORGS), and no chat tool does them yet. No task of P-8 pays them yet.
    "GET /api/integrations/mcp/{}/model": "P-8",
    "POST /api/integrations/mcp/{}/model/{}/part": "P-8",
    "POST /api/integrations/mcp/{}/model/{}/approve": "P-8",
    "POST /api/integrations/mcp/{}/model/read-again": "P-8",
    # ── Team chats ──
    # The change of a group names the people who read it, and so it names whose chat reads it.
    # The remove erases the history of the group, and it has no undo. An admin does both on the
    # page. No task pays these rows. They name P-10 only because a row names the wave of
    # its app. An exemption of the kind `member-only` needs the owner (test_par13b).
    # TC-5b (task 6077): the tab "What happened". No chat tool reads an insight yet
    # (team_chats.md section 6.2). A tool that does must mark the chat as one that read a team chat.
    "GET /api/team-chats/{}/insights": "P-10",
    # TC-6 (task 6078, team_chats.md section 6.3): the three items of a team chat in My Day.
    # No chat tool reads an insight (section 6.2). One that does must mark the chat first
    # (`egress.mark_team_chat_read`), and no task builds it yet.
    "GET /api/team-chats/my-day": "P-10",
    "POST /api/team-chats/insights/{}/not-needed": "P-10",
    "POST /api/team-chats/insights/{}/task": "P-10",
    "PATCH /api/team-chats/{}": "P-10",
    "DELETE /api/team-chats/{}": "P-10",
}

#: The DEBT rows whose ONE action of the UI holds two acts, where a chat tool does
#: one act and the owner kept the other on the page. The row stays in DEBT and in
#: its ceiling, because a member cannot do the whole action from the chat. The
#: action -> each chat tool of the paid act, with the gateway route that it sends.
#: Fence: ``test_chat_parity.py``. Each key is a DEBT row, and each tool is a
#: registered tool whose source sends the route. A BFF route that serves the
#: action proxies to that route.
DEBT_HALF_PAID: dict[str, tuple[tuple[str, str], ...]] = {
    # PAR-10b-2b (task 4835): Approve & Push stays on the page (section 7, item 20).
    "POST /api/agent/mutations/{}/{}": (
        ("agent_registry_reject_mutation", "POST /agent/mutations/pending/{}/reject"),
    ),
}

#: The COVERED rows whose chat tool does only the member's own half. The UI
#: sends each route for an admin too, on the row of another person, and no
#: tool does that yet. Each row names the task that builds the admin half:
#: P-5b-3 (task 3944), which waits for the owner (OD1 C). A row leaves this
#: list in the change that builds its admin half. Fence:
#: ``test_people_tools.py`` (each key is in COVERED and named here).
ADMIN_HALF_OPEN: dict[str, int] = {
    "PATCH /api/people/{}": 3944,
    "PUT /api/people/{}/skills": 3944,
    "PUT /api/people/{}/credentials": 3944,
    "POST /api/people/{}/absences": 3944,
    "DELETE /api/people/{}/absences/{}": 3944,
}

#: The debt of each app at P-0 (2026-11-01, ``0ffbd35d3``), the baseline. A ceiling of
#: ``DEBT_CEILING`` above its baseline went UP, and its comment must name the task
#: that pays it: "paid by task N", with N a task of the wave of that app
#: (:data:`WAVES`). An app that P-0 did not hold (AI Studio) has the baseline 0.
#: PAR-1b (task 3100). Fence: ``test_chat_parity.py``.
P0_CEILING: dict[str, int] = {
    "projects": 7, "tasks": 11, "calendar": 1, "email": 13, "crm": 74, "notes": 51,
    "whatsapp": 25, "people": 19, "knowledge": 17, "memory": 5, "workflows": 24,
    "apps": 29, "agents": 20, "chat": 25, "shell": 15, "settings": 21, "admin": 36,
    "integrations": 19, "studio": 0, "team_chats": 0,
}

#: The most debt that each app may carry. A count may go down, never up.
#: Lower the number in the change that pays the debt.
DEBT_CEILING: dict[str, int] = {
    "projects": 6,  # FORGE-W4 (task 5993) built the chat tool of agentRunsApi.start (7 to 6). F3: UI_PLANNED, and UI_ACTIONS rows whose tool is PLANNED. SW-43c (task 1802) built the chat tools of agentRunsApi.withdrawAnswer and agentRunsApi.replaceAnswer (9 to 7). AP-9a (task 4370) added decisionsApi.askPerson and withdrawAsk, whose tools were PLANNED (gap G25, 7 to 9). AP-10a (task 4371) built ask_person and withdraw_ask (9 to 7).
    "tasks": 1,  # P-1a (task 3112) paid enrich and suggest-title (9 to 7). P-1b (task 3922) paid the six capture rows of mail (7 to 1).
    "calendar": 9,  # MEET-3 (task 5917) added the change and the cancel of a sent meeting (7 to 9), paid by task 5919. MEET-2 (task 5916) added the create of a meeting, Try again and the send options (4 to 7), paid by task 5919. CE-19b (task 4997) added the reply to a mailed invite (3 to 4), paid by task 5000. CE-16e (task 5050) paid the read of the "New invites" list (4 to 3). CE-16f (task 5056) added Add to calendar and Dismiss (3 to 4), paid by task 5071. CE-16d (task 4993) added the read of the "New invites" list (2 to 3), paid by task 5050. CE-19 (task 3774) added the meeting answer, paid by P-1 (1 to 2). Paid by task 5000. CE-10c (task 66) added the list read, Sync now and Disconnect of the calendar connections, paid by P-1 (1 to 4). The switch of CE-10c follow-up (task 66) added the PATCH, paid by P-1 (5). P-1a (task 3112) paid the list read (5 to 4). P-1c (task 3923) paid Sync now and the switch (4 to 2). Disconnect waits for the owner's decision on C-04. Paid by task 3923. CAL-6a (task 1680) paid the day-state read with my_tasks_get_day_state (2 to 1).
    "email": 5,  # SG-3c (task 2497) added "Fix it" for an embedded signature image (4 to 5), under the baseline of 13, paid by SG-6 (task 2182). SG-3b (task 2496) added the read, the save and the preview of the signature form (1 to 4), under the baseline of 13, paid by SG-6 (task 2182). HIST-3 (task 5264) added the estimate read, the extend and Stop of the mail history (1 to 4), under the baseline of 13. HIST-3b (task 5383) paid the three rows with modes of get_rules_and_settings and update_account (4 to 1). SG-1 (task 2177, 2026-11-07) added the signature image upload, paid by SG-6 (task 2182). Paid by task 3111. P-2c (task 3919) exempted drafts/save, reply-card/bcc and reply-card/discard as the chat's own cards, and paid rules/patterns/review (14 to 10). P-2a (task 3111) paid the search, the facets, the folders, the older-mail read and the org counts (10 to 5). P-2b (task 3918, owner answer 6e45d0eb) paid the delete of a mail, the load of older mail and the removal of older mail, each on one card (5 to 2). PAR-13c (task 5006, owner answer 5072291e) exempted the signature image upload as `file-upload` (2 to 1).
    "crm": 0,  # CRX 10g-2 (task 7295) added the list and the create of the quotes of a deal (0 to 2), and CRX 10g-4 (task 7297) paid both with crm_deal_quotes and crm_make_quote (2 to 0). CRM-M2a: the manifest decides. The count is UI actions with no built tool. Field Studio GET /fields reaches crm_list_fields, so it left the debt (73 to 72). Task 3951 (CRM-M2e) paid the add, change and order reset of a stage and the add and change of a lost reason with crm_edit_status and crm_edit_lost_reason (72 to 67). The two DELETE rows and the PUT of the order stay debt: the agent sends no DELETE and no PUT (apps/AGENTS.md). Task 3954 (P-3) paid the suggestions of the field map (list, preview, approve, undo, dismiss) and the AI analysis (status, re-run) with five CRM agent tools (67 to 60). Task 3953 (CRM-M2f, CRM-M2i) paid the Field map read, a rule add and decide, and the five plan routes with six tools (eight rows, 60 to 52). Task 3955 (CRM-M2h) paid the read, the answer, the dismissal, the batch, my picks and the sum check of the setup questions with six tools (52 to 46). The DELETE of a dismissal, the DELETE of my pick and the PUT of the catalogue stay debt. Task 3994 (owner answer 47891971, "Allow DELETE and PUT on listed paths only") paid the two DELETE rows and the PUT of the order with crm_delete_status, crm_delete_lost_reason and crm_order_statuses, counted from the rows. (46 to 43). Task 3955 (P-3e, the same owner answer) paid the DELETE of a dismissal, the DELETE of my pick and the PUT of the catalogue with crm_undo_dismissal, crm_clear_my_question_pick and crm_change_setup_answer, counted from the rows (43 to 40). Task 3952 (CRM-M2f, CRM-M2i) paid the add, change and retire of a field, the add, rename and delete of a section, the PUT of the layout, and the read and PUT of the lead conversion map with seven CRM agent tools, counted from the rows (40 to 31). Task 3956 (P-3f) paid the read, add, change and delete of a business rule, the read, save, change and delete of a saved view, and the read of the digests with seven CRM agent tools, counted from the rows (31 to 22). Task 3957 (P-3g) paid the delete of a record, the timeline and the edit of a module record, and the add and the removal of a deal contact with five CRM agent tools, and the CSV export became class X (download, DOC-6 makes the file), counted from the rows (22 to 16). Task 3958 (P-3h) paid the read of the Zoho connection, the reads of the sync status and the sync health, Sync now and the hold of one module with five CRM agent tools, counted from the rows. The owner answer e060acd8 on task 3958 (2026-12-01) paid the disconnect with the org-admin tool disconnect_integration, and made the stage import class X (it reads the global env Zoho credential, and its apply is an owner gate) (16 to 9). Task 3959 (P-3i) paid the reads of the cutover preview and the cutover status, the read of the settings and of the record counts, and the rename of the record types with five CRM agent tools, counted from the rows (9 to 4). The recommended option of question 61a5bd20 on task 3959 then made the cutover start, the switch, the reset and the settings PATCH class X, because each is destructive or an access write that an admin does in CRM settings (4 to 0). CRM-M10 S9 (task 4942) added the nine form requests of the builder UI (list, targets, create, get, change, publish, pause, close, delete): 0 to 9, paid by task 4943 (CRM-M10 S10, chat tools), as the CRM-M10 slice table records. CRM-M10 S6 (task 4939) restored three requests of the Embed tab (the codes, the token rotate and the QR image): 9 to 12, paid by task 4943. CRM-M10 S10a (task 4943) paid the four reads of the builder UI and the Embed tab (the list, the targets, one form and the codes) with crm_list_forms, crm_form_targets, crm_get_form and crm_form_embed, counted from the rows (12 to 8). CRM-M10 S10b (task 5352) paid the create, the change, the publish, the pause, the close, the token rotate and the delete with crm_create_form, crm_update_form, crm_publish_form, crm_pause_form, crm_close_form, crm_new_form_link and crm_delete_form, and the owner answer a235d46f on task 4943 made the QR image class X (the chat gives its address), counted from the rows (8 to 0).
    "notes": 21,  # Task 3963 paid the 6 GET rows of Notes that are owner-checked or per member with 6 read tools (51 to 45). Task 4117 paid the 4 writes of the member's own setup (45 to 41). Task 4271 paid the 8 GET rows with no side effect with 8 read tools (41 to 33). Five GET rows stay for their side effects. Task 4345 paid the PATCH and the six PUT rows of one meeting with 7 card tools, counted from the rows (33 to 26). Task 4645 paid the create, the delete, and the approve and reject of one action item with 4 card tools, counted from the rows (26 to 22). The approve-all and the dispatch stay: they can send an email to an attendee. Task 4727 (P-4g) paid the question about one meeting with notes_ask_meeting, counted from the rows (22 to 21). The deep context switch stays: no owner-checked read shows its value. The summarize stays for the owner (task 4728): it overwrites the note and can mail a real person. The agenda chat and the speaker names stay: no card can show the row before the model runs.
    "whatsapp": 3,  # P-4a (task 3960) paid the 12 read rows of WhatsApp with 12 read tools (25 to 13). P-4b (task 3961) paid the saved reply add and delete, the category change, the default categories, the snooze, the wake and the task capture with seven card tools (13 to 6). Paid by task 3961. PAR-13b (task 4948, owner answer 144a6c64) exempted the link code of the phone (POST /api/me/whatsapp-link/code) as `member-only`: it is a credential (6 to 5). FO-70d (task 6492) deleted the Calls page, so its two debt rows went (5 to 3).
    "people": 1,  # ACC-3b (task 4093) added the read of My access integrations, GET /api/me/integrations (1 to 2). Paid by task 5235. ACC-3c (task 5235) paid it with people_my_integrations (2 to 1). P-5b-1 (task 3114) paid the directory, my row, my work, the work of a person, and the Reach status and preview (19 to 13). P-5b-6 (task 3947, owner answer OD3 A) deleted the dead client code that created a person, so POST /api/tasks/people left the UI (13 to 12). The gateway route stays. P-5b-2 (task 3943) paid the self writes: the profile PATCH, the skills and credentials PUTs, and the absence add and remove (12 to 7). P-5b-4 (task 3945) paid PUT /api/people/schedule (7 to 6). P-5b-5 (task 3946, OD7 A) paid POST /api/me/reach/brief with reach_send_brief, on one card each time (6 to 5). PAR-13c (task 5006, owner answer 5072291e) exempted the avatar upload and clear and the two resume uploads as `file-upload` (5 to 1).
    "knowledge": 4,  # PAR-3 (task 3105) built create_page, edit_page, create_space and edit_space, which pay POST and PATCH of a page and of a space (19 to 15). PAR-3b (task 3901) built move_page, revert_page and eight reads (15 to 4). Publish, archive, restore (chat_parity.md §7 item 7) and the search (AD-11) stay.
    "memory": 4,  # P-5b-1 (task 3114, owner answer OD5 A) made the unmount save of the chat (POST /api/chat/memories) a chat exemption (5 to 4). The four Mem0 rows stay debt until KG-11 (OD2 A).
    "workflows": 0,  # Task 6794 paid Safe test (1 to 0). FO-61a (task 4475) added it (0 to 1). STB-6a (task 3117) paid the list and the read of one workflow (24 to 22). STB-6b (task 3118) paid publish, rollback, disable and enable (22 to 18). PAR-8a (task 3903) paid the other 18 with seven tools of studio-workflows (18 to 0).
    "apps": 3,  # Task 5280 added the delete of an app on its library card (2 to 3), paid by task 5291. PAR-9: 26 rows paid by task 3950 with the six tools of studio-apps (28 to 2). The model call and the tool call of the cc bridge wait for an owner ruling on their kind.
    "agents": 1,  # MCAP-6b (task 7142) added the set aside of a machine, POST /api/agent-machines/in-use (1 to 2), and task 7143 paid it with agent_registry_set_machine_in_use (2 to 1). Task 3970 (PAR-10 part a) paid 9 reads of the Agent Registry and its office view and the avatar write with the seven tools of agent-registry (20 to 10). Paid by task 3970. The 9 writes of the registry and of the mutation queue, and the diff read of a pending commit, wait for task 4018. The chat shows no code diff: no pattern can prove that a diff holds no secret. MCAP-3 (task 4490) added the machine list read, GET /api/agent-machines (10 to 11). MCAP-4 (task 4491) builds its chat read. PAR-10b-1 (task 4018) paid the skills write and the rename with agent_registry_set_skills and agent_registry_rename (11 to 9). PAR-10b-2a (task 4834) paid register, pull and remove with agent_registry_register, agent_registry_pull and agent_registry_remove (9 to 6). PAR-10b-2b (task 4835, owner answer e9ef8df1 on task 4818) paid the re-mutate, the delete and the dismiss of the self-mutation queue with agent_registry_remutate, agent_registry_delete_mutation and agent_registry_dismiss_mutation, and made the diff read an operator-ui exemption (6 to 2). The approve and reject row stays debt for good, because the approve stays on the page. DEBT_HALF_PAID names agent_registry_reject_mutation on it. MCAP-4 (task 4491) paid the machine list read with agent_registry_machines (2 to 1). The one row left is the approve and reject row.
    "chat": 1,  # CO-11 (task 3510) added Pin and Unpin of a chat (25 to 27). CO-2b (task 3588) added the topic read, the topic create and the move of a chat (27 to 30). CO-11b (task 3563) paid both pin routes with pin_chat (30 to 28). PAR-11 part a, paid by task 4012: list_chats, edit_chat and delete_chat pay the list, the rename and archive, the delete and the three topic rows, and the pending asks, the suggestions and the model list are chat exemptions (28 to 19). PAR-11 part b, paid by task 4013: chat_room, share_directory, share_chat, change_chat_role, remove_from_chat, set_chat_history, add_chat_agent and remove_chat_agent pay the room read and write, the participant add, change and remove, the agent add and remove, and the directory (19 to 11). The vote of POST /api/feedback waits for an owner ruling. PAR-11 part c (task 4014) decided the ten rows of the chat files: five paid with the four tools of chat-files, and three exemptions. The two file uploads stay debt (11 to 3). PAR-13c (task 5006, owner answer 5072291e) exempted the two file uploads as `file-upload` (3 to 1).
    "shell": 3,  # STU-MAPS MAPS-2 slice A (task 6250) added the road route of a screen, POST /api/maps/route (5 to 6). Slice B (task 6297) paid it with the chat tool map_route (6 to 5). PKG-17c-1 (task 2969) added the PUT of the org shell layout. PAR-8b (task 3903) paid 9 rows with the Home tools (16 to 7). The two rows of the approval queue wait for the owner (chat_parity.md section 7, item 6). The intent row waits for an owner ruling on its kind (section 2). WS-AP AP-2a added GET /api/shell/waiting and its /count (7 to 9). PAR-13a (task 4928, owner answer cb7b2e30) exempted the four push rows as `device` (9 to 5). AP-10b (task 2227) paid the two reads of AP-2a with the view `waiting` of home_read (5 to 3).
    "settings": 2,  # OI-6a (task 7092, 2026-12-29) added the read and the save of the company details (0 to 2), below the P-0 baseline of 21. Paid by task 7093 (CON-6). PZ-35 added the three chat summary actions, and RX-7 the zone read and write. SW-31b added the guidance read and save, paid by SW-31c (task 1531). PKG-20 added the appearance read and write. PAR-5 paid 20 rows with the settings pack (30 to 10). Paid by task 3108. Task 4662 paid GET /api/auth/me and GET /api/settings/llm with two parts of settings_read (10 to 8). SW-31c (task 1531) then paid the guidance read and save (8 to 6). PAR-13b (task 4948, owner answer 144a6c64) exempted the agent-access switch (PUT /api/auth/me/agent-access) as `member-only` (6 to 5). PAR-14 (task 5117, owner answer cda8cbf1) paid Forget everything, the two interview resets and the two summary deletes with profile_delete, each after one card, counted from the rows (5 to 0).
    "admin": 19,  # SRV-5d (task 7396) added the read and the write of the work log switch of agent sessions (17 to 19). No task of P-8 pays them yet. Task 7139 added "Add credits" and "Ask an admin", two asks that move no credit (15 to 17). No task of P-8 pays them yet. SGN-7 (task 6620) added the read of the members who wait for a seat (14 to 15). No task of P-8 pays it yet. ORG-USAGE-3a (task 6261) added the read of the member's own usage counts (13 to 14). No task of P-8 pays it yet. ORG-USAGE-1 (task 6259) added the read of the usage report (12 to 13). No task of P-8 pays it yet. ACC-2 (task 3988) added the read and the write of who can use an integration (10 to 12). The chat tool is ACC-4 (task 3990), which waits for the owner decision of PAR-6b (task 3932). Paid by task 3990. PAR-2a (task 3102) paid the member list, the requests, the role list, the status, the roles and the answer of a request (36 to 30). PAR-4a (task 3107) paid the six group rows, the features read, the role create and delete, the access read, the overrides write, the removal preview and the org rename (30 to 17). PAR-4c (task 3935) paid the remove and the purge, and PAR-4d (task 3936) paid the five seat rows with read_seats and set_seat (17 to 10).
    "integrations": 13,  # INT-SHAPE (task 6557) removed the Plugins view, and the plugin install with it (14 to 13). SEM-16a (task 3746) added the read, the verdict, Approve and Read it again of the model panel (10 to 14), below the P-0 baseline of 19. No task of P-8 pays them yet. CSY-9 (task 3409) added the brief read and the use read of the MCP side panel (8 to 10). No task of P-8 pays them yet. MCP-P1b-1 added the app-request list and decision (task 1703). EA-17c-2 (task 1814) added the PATCH of Change access. PAR-6a (task 3109) paid 17 rows with the org-admin pack and made the MCP add a secret exemption (22 to 4). The grant change, the decision, the plugin install and the custom API wait for the owner (task 3932). MIR-2a (task 4710) added the read, Sync and Delete of the Salesforce copy (4 to 7), paid by task 3932. MIR-2c (task 4908) added the PUT of the include list (7 to 8), paid by task 3932.
    "studio": 7,  # J7-CHAT (task 5031) paid the four rows of who may write code with studio_code_writers (11 to 7). SHARE-1c-3b (task 6698) paid the read and the save of the roles of an install with studio_app_people (13 to 11). CONN-2 (task 7421) added the approve of the account of the company (12 to 13). No task pays it yet. STU-MCP S5b (task 6981) paid the start of a data backup with the act make of studio_backups (13 to 12). SHARE-3a-2b (task 6862) added the removal of the install of a team or of the company (12 to 13), paid by task 6863. STU-MCP S2b (task 6521) added the start of a data backup (11 to 12), paid by task 6981. SHARE-1g-2 (task 6601) added the read and the save of the roles of an install (9 to 11), paid by task 6698. Task 6734, owner answer 62e27de6 ("Only my press in Studio"), exempted the publish of a prepared version as `member-only` (10 to 9). Task 6734 (STU-MCP S5) paid the list, the restore and the delete of a data backup and the read of a prepared version with studio_backups, and the approval request with studio_request_approval (15 to 10). STU-MCP S3d (task 6516) added the read, the publish and the approval request of a prepared version (12 to 15), paid by task 6734. STU-MCP S3c (task 6509) added the list, the restore and the delete of a data backup (9 to 12), paid by task 6734. Task 6705 paid the delete of a graphic with studio_image_delete (10 to 9). STU-ART-4 (task 6547) added it (9 to 10). BRAIN-4c (task 6719) paid the run-as consent read and write (11 to 9). BRAIN-4a (task 6662) paid the revisions read and the restore with studio_revisions (13 to 11). STU-ONE-1c (task 5294) added the revisions read and the restore of the History list (11 to 13), paid by P-9. LOOK-4c-2 (task 5183) added the layout report PUT of the preview page (10 to 11). SBX-6d (task 4802) added the read of one pending tool version (9 to 10), paid by task 3115. STU-G16c-2 (task 5162) added the check PUT of the screen preview (10 to 11), and paid the files read and save with studio_files and studio_file_save (11 to 9). STU-B6c-3 (task 5025) added the run-as consent read and write (8 to 10), paid by P-9. J7-UI (task 4868) added the read, the save, the pause and the resume of the code right (4 to 8). A chat write waits for the owner. B1b-4 (task 3374) added the refresh and the approve of /studio/mcp-tools, paid by P-9 (2 to 4). G8c (task 4859) added the draft files read and save of the Files branch (0 to 2). The chat tools are G16a (task 4787), which pays both rows. J6b-2 (task 1426) added the install POST of the consent screen (0 to 1). Paid by task 3115. J2b-4b (task 3377) added the pending list, the approve and the reject of /studio/approvals (4 to 7). J2b-3 (task 3090) paid all three (7 to 4). PKG-10e-2 added Keep and Restore of the end-date bar (task 2971), paid by P-9 (1 to 3). G5 adds the version read. A5c-2 paid the two delete requests of BETA-1. B2c-2b adds no debt: its writes are ALSO rows of the door route. STU-K1a-ui (task 1203) added the template list and the one-step install, which STU-K1d (task 2967) paid with studio_template_list and studio_create_from_template (5 to 3). SBX-1b (task 3984) added the tool-gaps read (3 to 4). PAR-12 (task 4129) paid Keep, Restore, the version read and the tool gaps (4 to 0). PAR-9b (task 4816) paid the install POST with studio_install_package, counted from the rows (1 to 0).
    "team_chats": 6,  # FO-71b part 5 (task 6753) added the settings of Mira's answers and the people of a linked group (6 to 14). Paid by task 6764, with the five tools of the pack whatsapp-answers (14 to 6). TC-WA-3b (task 6231) paid the groups, the link and the unlink with the three tools of the pack whatsapp-groups (9 to 6). TC-WA-3 (task 6218) added the groups, the link and the unlink of Connect WhatsApp (6 to 9), paid by task 6231 (TC-WA-3b). The four pairing routes are EXEMPT member-only. TC-6 (task 6078) added the three calls of My Day (3 to 6). No task pays them yet. TC-5b (task 6077) added the read of What happened (2 to 3). No task pays it yet: no chat tool reads an insight (team_chats.md section 6.2). TC-4 (task 6038) added the page: the list, the messages, the search, the change and the remove of a group (0 to 5). Paid by task 6037 (TC-3b): the three reads (5 to 2). The change and the remove stay: one is an access write, and the other erases.
}

#: A UI file -> the most requests in it that the fence cannot read. A new
#: request that the reader cannot follow fails. Write its path as a literal.
UNREAD_CEILING: dict[str, int] = {
    # `call(request.path)`: the export path comes from the caller.
    "app/crm/lib/api.ts": 1,
    # `call(id)`: the path is a person id, from the caller.
    "app/people/lib/api.ts": 1,
    # `usePdfDownload(pdfUrl)`: a PDF of a chat card.
    "components/genUITemplates.tsx": 2,
    # The Undo of a profile tool: the verb comes with the card.
    "components/profile/ProfileToolCards.tsx": 1,
    # The reminder chips: `actRequest` returns the url, and the verb is set where it is sent.
    # RX-2 to RX-4 (epic task 1402): Done, Snooze, Later, Undo and Change time
    # of a reminder go through `postReminder` and `moveRequest`, so the fence
    # cannot read the verb. Each act has a chat tool: resolve_reminder,
    # reschedule_reminder and reopen_reminder. The receipt's Change time is the
    # one of `reminderReceipt.ts`.
    "lib/reminderReceipt.ts": 1,
    "lib/shell/reminderOpen.ts": 8,
    # STU-L1a (task 4785): the browser compile of a custom screen reads its own
    # static files from `/studio/screen/` (the runtime, the CSS, the compiler
    # worker and the wasm). They are assets of the app, not actions of a
    # member, so no chat tool can stand for them.
    # STU-CF-R1 (task 5547): the vendor files of the curated libraries are read from the app origin.
    "lib/studio/screenCompile.ts": 5,
}
