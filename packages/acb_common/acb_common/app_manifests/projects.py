"""The ONE Projects route manifest: every ``/projects`` route, for both doors.

Spec: ``project-docs/specs/external_agent_access.md`` §19.16 (MCP-G24 and
MCP-G24c), §19.3 (the manifest contract), §19.11 and AD-1 to AD-19 of §19.12,
and ``projects_ai_chat.md`` §5.2 and §7.1. Decisions D208 and D136.1. Metorite
tasks 2520 and 2861.

**One table, two doors (AD-1, D136.1).** Each row names a route, its class
and the chat tool that reaches it. That half is the allowlist of the Projects
chat client. The same row names the door half: a door ``op``, or an
``off_door`` reason (AD-2). Since MCP-G24c, ``skill_projects.manifest``
re-exports :data:`PROJECTS_DOOR.routes <PROJECTS_DOOR>` as its ``MANIFEST``,
the same tuple object. So a new Projects route needs ONE row, here. The
chat-only tables (``SENDS``, ``FIELD_*``, ``UI_*``, ``PLANNED``,
``COMPOSITE``, ``READ_ONLY_POSTS``) and the chat readers (``route_for``,
``allowed``) stay in ``skill_projects.manifest``.

**Row order matters.** The chat reader ``route_for`` takes the first row
whose template matches a concrete path. So a literal path, for example
``/projects/reports/templates``, stays above the ``{report_id}`` row that
would also match it.

**A class X row has one reason, for both doors.** The chat shows it to the
member, and the door reads it as the reason it has no op.

**The typed tools stay (§9, §19.3).** A row whose route is in
``agent_oauth.MCP_ROUTES`` names no op. Its typed tool serves it, and
``MCP_ROUTES`` stays its allowlist. So no pair is a door pair and a typed
pair at once (AD-3).

**The door ops (§19.16).** 11 ops: eight for cycles and three for saved
views. Three are class A, six are class B and two are class C. Each class B
or C op asks the member for each call (§19.5). No op is a proposal, and no
op sends.

* Status editing stays off the door. The chat client holds guards that the
  routes lack: the PST-4 guard of a shared status set, and the counts of the
  preview. The route itself checks that the member can see ``copy_from``
  (task 6484), and ``GET .../status-set`` masks a hidden project (task 3885).
  The registration slice (MCP-G24b) moves each guard to the route first.
* Template apply stays off the door (EA3-53). An MCP write of a template
  needs a preview and a confirm step, and the apply adds vocabulary to the
  whole space.
* Import stays class X. Its routes need ``admin:access:manage``, the right
  of an admin (§19.11), and its upload is a file, not JSON.
* Goals have no route in the Projects router. A goal object is later work
  (task 977). A team is a filter (D87). Its one read, ``GET /projects/teams``,
  stays off the door until T-6 (task 2537).

**What never gets an op (§19.11).** A grant or a pin that acts as one, the
answer of a person, a bulk export, and an act that reaches another person.
No op deletes a record for good: a project, a task, a cycle, a view, a
status, a tag, a report or a file. Two ops delete the link row of a task in
an open cycle: ``remove_cycle_task``, and ``close_cycle`` with the choice
``backlog``. The task stays in each case.

**Dark.** :data:`PROJECTS_DOOR` is not in ``app_manifests.APPS``. So the
edge, branch 0, ``describe_app`` and the Studio catalog serve no op of it.
MCP-G24b, the registration slice, registers it after MCP-P1b-2 builds the
spend. It also moves the guards of status editing to the routes and builds
the preview of a template apply.

**The fences.** ``tests/unit/test_projects_door_coverage.py`` walks the real
Projects router. It fails on a served route with no row, on a row that
names a route the router does not serve, on a second Projects route list,
and on an op where §19.11 or AD-3 forbids one.
``tests/unit/test_projects_chat_coverage.py`` holds the chat half: the tools,
the classes and the client.
"""

from __future__ import annotations

from acb_common.app_manifests.base import App, Route

# ── The off-door reasons ────────────────────────────────────────────────────

#: AD-3: the typed tools of §9 serve this route through ``MCP_ROUTES``.
TYPED = (
    "A typed tool of §9 serves this route, and MCP_ROUTES stays its "
    "allowlist. So no door op names it (AD-3, §19.3)."
)

#: MCP-G24 sets the ops of the seven acts of §19.16 first.
LATER = (
    "MCP-G24 opens the seven acts of §19.16 first. A later slice decides the "
    "door op of this row."
)

#: §19.11 and D-PM-40: grants, and the pins that act as grants.
GRANT = (
    "§19.11 and D-PM-40: an agent writes no grant. The grants of a project, "
    "and the authority pins that act as grants, stay in Projects."
)

#: §19.11: the answer of a person.
DECISION = (
    "§19.11: the person whom a decision asks answers it in Projects. An agent "
    "never answers for that person."
)

#: WS-MCP SW-18a: a person accepts agent work.
AGENT_REVIEW = (
    "SW-18a: a person accepts agent work in Projects. An agent never approves "
    "agent work, its own or another agent's, so the door has no op for it."
)

#: WS-39 T-1: the read of the teams of a member waits for its own slice.
TEAMS_READ = (
    "T-6 (task 2537) builds the chat and MCP read of the teams of a member. It "
    "decides the door op of this row."
)

#: The door never deletes a record for good.
HARD_DELETE = (
    "This route deletes a record for good. The door never does that. A member "
    "deletes it in Projects."
)

#: The count that a delete card shows.
DELETE_COUNT = (
    "The chat reads this count for the card of a delete or a merge. The door "
    "deletes no record for good, so it needs no count."
)

#: PST-4: the chat client guards a change to a shared status set.
STATUS_GUARD = (
    "The chat client holds the PST-4 guard of a shared status set "
    "(skill_projects/writes.py, status_edit_refusal), and this route does not. "
    "The registration slice (MCP-G24b) moves the guard to the route before the "
    "door opens it."
)

#: The chat client shows the preview counts.
STATUS_SET_GUARDS = (
    "The chat client shows the counts of the preview on its card "
    "(skill_projects/guarded.py), and this route does not. The route checks that "
    "the member can see the copy_from project. The registration slice (MCP-G24b) "
    "adds the counts before the door opens it."
)

#: SF-7a (task 4380): the GitHub repository of a project.
REPO_LINK = (
    "A repository link changes what an integration does, and a write needs "
    "integrations:manage. The chat sets it behind one card. No MCP tool does."
)

#: The status-set read waits with the rest of status editing.
STATUS_SET_NAMES = (
    "The answer names the owner project and the project to inherit from. The "
    "route masks each one that the caller cannot see (task 3885), so a pinned "
    "connection learns no name outside its pin (D-EA-12). The registration "
    "slice (MCP-G24b) decides the door op of status editing."
)

#: EA3-53: a template write needs a preview and a confirm step.
TEMPLATE_APPLY = (
    "EA3-53: an MCP write of a template needs a preview and a confirm step, as "
    "move_tasks has. The apply also adds task types, fields and tags to the "
    "whole space. The registration slice (MCP-G24b) builds the preview first."
)

#: The typed tool ``delete_task`` deletes through the agent-delete route.
TASK_DELETE = (
    "The typed tool delete_task of §9 deletes a task through the agent-delete "
    "route, after the yes of the member (EA3-51). This route stays off the MCP."
)

#: An act that reaches another person: a mail, a nudge or a question.
REACHES_PERSON = (
    "This act reaches another person: a mail, a nudge or a question. A later "
    "slice decides it with the sends rule of AD-19."
)

#: §19.11: a bulk export.
EXPORT = (
    "§19.11: a bulk export is a file of the app. The typed tool list_tasks "
    "reads the tasks."
)

#: The two Excel exports. The menu of the app calls the first.
_SPREADSHEET = (
    "The Excel download of the Export menu of Projects. The chat makes its task "
    "files with export_tasks (CSV) and make_document (spreadsheet)."
)
#: DOC-6: the platform tool, not a tool of skill_projects, calls it.
_WORKBOOK = (
    "The platform tool make_document (format spreadsheet, chat_parity.md DOC-6) "
    "calls this route as the member. No Projects chat tool and no door op calls it."
)

#: §19.3: a door read is a GET.
PREVIEW_POST = (
    "A door read is a GET (§19.3), and this preview is a POST that writes "
    "nothing. The card of a status-set change shows its counts, so the preview "
    "joins the door with that change."
)

# ── The class X reasons ─────────────────────────────────────────────────────
#
# A class X row is on neither door, so its one reason must be true for both
# readers. The chat client shows it to the member when a tool asks for the
# route (``skill_projects.manifest.allowed``: "... is not on the chat surface:
# <reason>"). The MCP door reads it as the reason it has no op. So each reason
# names what the chat does instead, and what an outside agent does instead.

_FLAT_TREE = (
    "The flat form of GET /projects/tree. The chat tool projects_tree and the "
    "typed tool list_projects (§9) read the tree."
)
#: Per-client screen state and board order. The browser owns these.
_SCREEN = (
    "The state of the screen of one member. The browser writes it, and a chat "
    "or an agent has no screen."
)
_POSITIONS = (
    "The order of the cards of a view, which a person drags in the app. All who "
    "see the view share it. No chat tool and no door op sets this order."
)
_MY_PROJECT = (
    "Projects makes the personal project of a member at the first capture "
    "(personal.py, ensure_personal_project). No person, no chat and no agent "
    "makes it."
)
_CAPTURE_BATCH = (
    "The capture box of My Tasks for many lines at once (WS-39 S6a). The chat "
    "captures one thought for each turn through create_personal_task, and the "
    "typed tools of §9 make a task."
)
_ORGANIZE = (
    "The Sort card of My Tasks decides in one transaction (WS-39 S6a). The "
    "chat holds each half as its own tool: set_my_overlay, move_task, assign, "
    "complete and add_subtasks."
)
_MY_SUBTASKS = (
    "The checklist door of My Tasks for new steps (D-PM-38 S4). The chat adds "
    "steps through add_subtasks, on POST /projects/tasks. Both doors take the "
    "lane from core.parent_lane_status (spec 11.42). Only the NEXT rule stays "
    "on this door."
)
_MY_SUMMARY = (
    "The counts that the Overview tab of My Tasks shows (WS-64 OP-11). The "
    "chat reads the same tasks through my_work and list_tasks, and it counts "
    "them in its answer."
)
#: The chat deletes a task through ``delete_task`` (owner, 2026-10-22, over
#: D-PM-35, one card for each act). The purge is the last step of the member
#: on a soft delete, and it stays in the app.
_PURGE = (
    "The purge of a soft-deleted personal task is the last step of the member "
    "in My Tasks. The chat deletes a task through delete_task, and the door "
    "never deletes a row for good."
)
#: The day planner belongs to the Calendar app and the Tasks assistant
#: (``calendar_ai_review.md`` §4). A second caller would be a second planner.
#: CAL-1a (task 1675): the main chat reaches it through the ``calendar-day``
#: pack, which holds the My Tasks planner tools. No Projects tool calls these
#: routes.
_PLANNER = (
    "The day planner belongs to the Calendar app and the Tasks assistant "
    "(calendar_ai_review.md §4). The chat reaches it through the calendar-day "
    "pack (my_tasks_plan_day and its siblings)."
)
_REFS = (
    "The pills of the chat read it to link a task number in an answer "
    "(lib/taskRefs.ts). The chat finds a task with find_tasks, and the typed "
    "tool search_tasks finds one over MCP."
)
_DELTA = "The sync feed of a client cache. A chat or an agent holds no cache."
#: A file import is the upload of an admin through a wizard
#: (``project_import.md`` §7.7).
_IMPORT = (
    "§19.11: an import needs admin:access:manage, the right of an admin "
    "(project_import.md §7.4). It is an upload and a review in the import "
    "wizard (§7.7). A chat holds no file and makes no bulk write, and the door "
    "sends JSON only."
)
_SETTINGS_LIST = (
    "A list of Projects settings for a person. The chat reads the statuses, "
    "types, fields and tags of a space through the reads of each space, and an "
    "agent reads them through the typed tools (§9)."
)
_SETTINGS_IMPACT = (
    "The count that Projects settings shows before an admin deletes or merges "
    "a shared entry. The chat does not delete or merge a shared entry, and the "
    "door never deletes a row for good."
)
_BYTES = (
    "The bytes of a file. A chat answer carries text. The typed tool "
    "get_attachment reads the bytes through MCP_ROUTES (IMG-3)."
)
#: An agent's archive request is answered on the task card only (EA3-40,
#: D-OP-13). A chat tool that answered it would be a second door to the answer.
_ARCHIVE_ANSWER = (
    "§19.11: only the member of the run answers the request of an agent, on "
    "the task card (EA3-40, D-OP-13). The chat lists the request and links the "
    "card."
)
_TAKE_QUESTION = (
    "AP-16 (task 5284): a person takes a question that names no decider, in "
    "the Everyone tab of Questions. The route refuses an agent caller with a "
    "403. No chat tool and no door op names it."
)
#: SW-39 (task 3799). A child run is a sub-agent of an open run. A hook of
#: the agent writes it, and only a signed agent may (a person gets 422).
_CHILD_RUN = (
    "SW-39: a child run is a sub-agent of an open run. Only a signed agent "
    "starts one, through its hook, and the parent run shows it. The chat starts "
    "no sub-agent. The read of the children is no act of an agent, so no door "
    "op names it."
)
#: MCP-G28b (task 2541): the batch path of the typed tool ``update_tasks``.
_BATCH = (
    "MCP-G28b: the typed tool update_tasks of §9 sends its whole call here as "
    "one signed write. Each item has its own fields and its own version. The "
    "chat changes many tasks through bulk_update and update_tasks of its own. "
    "MCP_ROUTES stays its allowlist."
)
#: SW-114: the POST is the route of the typed tool ``report_subagent``.
_CHILD_REPORT = (
    "The typed tool report_subagent of §9 serves this route (SW-114). Only a "
    "signed agent starts or stops a child run, through its hook. The chat "
    "starts no sub-agent. MCP_ROUTES stays its allowlist."
)
#: SW-62 item 4: the release of a session on the Agents map. SW-62 item 5
#: gives the chat its own tool (class B, one confirm card).
_SESSION_RELEASE = (
    "SW-62 item 4: a member releases the open runs of one session node of the "
    "Agents map, in the map dock. SW-62 item 5 builds its chat tool. Until then "
    "no chat tool releases a run, and the MCP tool release_task releases one "
    "run at a time."
)
#: WS-39 EM-5 (task 7177): the undo of a saved plan is a press, not a tool.
_PLAN_UNDO = (
    "WS-39 EM-5: Undo on the receipt of the plan card of propose_plan "
    "(project_management_app.md §13.10.7 rule 6). The member presses it, and the "
    "browser calls the route under the session of the member. The assistant "
    "takes no saved plan back by itself. Dark behind PROJECTS_PLAN_VIEW_ORGS."
)
#: PKG-14b adds the panel and the chat tool, and moves both rows.
_PACKAGE_FIELDS = (
    "WS-PKG PKG-14a: the dark door of the extension values of a package "
    "(package_host.md §8.3). No chat tool reaches it yet. PKG-14b adds the "
    "tool with the task panel, and the door adds nothing before then."
)
#: WS-MDC CC-5a ships the focus-session log with no chat tool. CC-10 adds the
#: tools (``my_day_command_centre.md`` §9.3), and ``test_projects_chat_x_pin.py``
#: holds these rows as pending for that slice.
_FOCUS_LOG = (
    "WS-MDC CC-5a: the dark focus-session log of the member "
    "(my_day_command_centre.md §9.3). No chat tool reaches it yet. CC-10 adds "
    "the tools, and the door adds nothing before then."
)
#: WS-64 PF-2 (task 6577). The guess under the capture box.
_GUESS = (
    "WS-64 PF-2: the guess that the capture box shows while a member types "
    "(one_projects_app.md §9f.5). The chat finds the project itself, through "
    "projects_tree and find_tasks, and then files the task. An agent names the "
    "project of its task."
)
#: SW-121a: the stand-in record. SW-121c (task 5039) gives the chat its three
#: tools (one read, and two class C writes with one card each: a stand-in is a
#: grant, so D169 keeps each write off a held chat). Q24f keeps each route off
#: the MCP door.
_STAND_IN_OFF_DOOR = (
    "Q24f (agent_coordination.md §5.13.8): who may answer for a member is an "
    "identity write of that member. Only a person writes it, in the panel of "
    "SW-121b or on one chat card of SW-121c. The routes refuse an agent caller."
)
#: SW-116. A job of a run is a child run with a job kind. A lane hook reports it.
_JOB_REPORT = (
    "The typed tool report_job of §9 serves this route (SW-116). Only a "
    "signed agent reports an external job under its run, such as CI or the "
    "merge queue, through its hook. The chat runs no job. MCP_ROUTES stays "
    "its allowlist."
)
#: WS-MCP SW-64 (task 5462). A person steers a running agent from the run
#: panel or the map. SW-86 builds that control, and SW-65 gives agents their
#: own notices.
_NOTICE = (
    "SW-64 (task 5462): a person steers a running agent from its run panel. "
    "SW-86 owns the steer act, and SW-65 owns agent notices. The chat has no "
    "run of its own to steer, and the route refuses an agent caller."
)
#: FORGE-3 (task 5956). The start order of Metorite Forge. FORGE-9 builds its
#: chat twin and its MCP tools, and then moves the two routes out of class X.
_FORGE_START = (
    "FORGE-3 (task 5956): a member orders a start of a coding agent at an own "
    "seat, dark behind FORGE_ORGS. FORGE-9 (task 5962) builds the chat twin "
    "and the MCP tools start_job and stop_job. The route refuses an agent caller."
)
#: FORGE-W8 (task 6065). The seen mark of the board card.
_RUN_SEEN = (
    "FORGE-W8 (task 6065): a member marks the end of an agent run as seen, so "
    "the board card stops saying Ready for that member. Only the card of a "
    "person sends it, dark behind AGENT_READY_ORGS. The route refuses an agent "
    "caller, and the chat has no card to mark."
)
#: SRV-5a (task 7391). The work log of an agent session.
_WORK_LOG = (
    "SRV-5a (task 7391): the work log of an agent session is display data for "
    "the task card (metorite_forge.md §23.5 E). An agent wrote its text, so no "
    "chat tool, MCP tool or prompt reads it, ever. The route answers 404 to a "
    "caller that is no person, dark behind FORGE_LOG_ORGS."
)
#: FORGE-STEER (task 6526). How to reach a live session.
_SESSION_REACH = (
    "The typed tool report_session_reach of §9 serves this route. Only a signed "
    "agent reports how to reach the session of its own open run, dark behind "
    "FORGE_STEER_ORGS. The chat starts no session on a machine."
)
#: WS-MCP SW-108b-1.
_DISPATCH_RECORD = (
    "The typed tool dispatch_task of §9 serves this route (SW-108b). Only a "
    "signed agent records a task that it gives out from its own open run. The "
    "chat gives out no task. MCP_ROUTES stays its allowlist."
)
_STAGE_TIMES = (
    "The stage entry times of a project scope feed the flow figures of the Agents "
    "map (SF-9, AMR-14). No chat tool and no door tool read them yet."
)
#: WS-55 EA-6h (EA3-51). An outside agent deletes a task over MCP, after the
#: member said yes in the agent and turned on their own switch. The chat
#: deletes through ``delete_task`` and its card (D-PM-35 binds the chat).
_AGENT_DELETE = (
    "The typed tool delete_task of §9 serves this route, after the yes of the "
    "member (EA3-51). MCP_ROUTES stays its allowlist. The chat deletes through "
    "its own delete_task and its card."
)
#: SW-27b (task 3893): the typed MCP tool ``reserve_number``.
_RESERVE = (
    "SW-27b (task 3893): the typed MCP tool reserve_number reaches this route, "
    "as delete_task reaches the agent-delete route. The door adds nothing, and "
    "the chat has no need to reserve a number."
)
#: SW-27c1 (task 3938): the typed MCP tool ``mark_number``.
_MARK = (
    "SW-27c1 (task 3938): the typed MCP tool mark_number reaches this route. "
    "Only the agent of the run marks its number, and the door adds nothing. "
    "The release of a person comes with SW-27c3."
)

#: AD-10: the keys of a Projects answer that may leave as plain strings. The
#: edge sends each one plain only in a plain shape: an id, a time or a short
#: token. Each other string leaves as untrusted text. Only the keys that the
#: server makes: ids, times, the task number and the cycle state. No key of
#: a saved view's ``config`` is here, because a member writes its values
#: (``filters.status_id`` holds any text). The fence holds that.
PLAIN: tuple[str, ...] = (
    "id", "project_id", "cycle_id", "task_id", "view_id", "short_id", "state",
    "created_at", "updated_at", "starts_on", "ends_on", "started_at", "closed_at",
)

#: BRAIN-8b-2: the columns that a table view of a Studio app may show of the tasks.
#: ``status_category`` is the kind of the status: the list answers no status name.
_TASK_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("task_number", "Number", "number"),
    ("title", "Task", "text"),
    ("status_category", "Status", "stage"),
    ("start_date", "Start", "date"),
    ("due_at", "Due", "datetime"),
    ("completed_at", "Completed", "datetime"),
    ("estimate_mins", "Estimate (minutes)", "number"),
    ("tags", "Tags", "tags"),
    ("created_at", "Created", "datetime"),
)
PROJECTS_DOOR = App(
    id="projects",
    name="Projects",
    reach="The projects and tasks that the member can see.",
    pane="/projects",
    feature="projects",
    router="gateway.routes.projects",
    routes=(
        # ── tree.py ──────────────────────────────────────────────────────────
        Route("GET", "/projects/tree", "projects_tree", "A", off_door=TYPED, sandbox=True),
        Route("GET", "/projects/nodes", "", "X", reason=_FLAT_TREE),
        Route("GET", "/projects/nodes/{project_id}", "project_summary", "A", off_door=TYPED,
              sandbox=True),
        Route("GET", "/projects/summary", "project_summary", "A", off_door=LATER, sandbox=True),
        Route("GET", "/projects/nodes/{project_id}/summary", "project_summary", "A", off_door=LATER,
              sandbox=True),
        Route("POST", "/projects/nodes", "create_project", "B", off_door=TYPED),
        Route("PATCH", "/projects/nodes/{project_id}", "update_project", "B", off_door=TYPED),
        Route("POST", "/projects/nodes/{project_id}/move", "move_project", "C", off_door=LATER),
        # WS-64 OP-10 (D-OP-16): a folder becomes a project, one card per folder.
        Route("POST", "/projects/nodes/{project_id}/convert", "convert_folder_to_project", "C",
              off_door=LATER),
        Route("DELETE", "/projects/nodes/{project_id}", "delete_project", "C",
              off_door=HARD_DELETE),
        Route("POST", "/projects/nodes/{project_id}/archive", "archive_project", "C",
              off_door=LATER),
        Route("POST", "/projects/nodes/{project_id}/unarchive", "unarchive_project", "C",
              off_door=LATER),
        Route("GET", "/projects/nodes/{project_id}/grants", "project_access", "A", off_door=GRANT),
        # WS-64 PJM-2: the members and their roles, with the projects above.
        Route("GET", "/projects/nodes/{project_id}/members", "project_access", "A",
              off_door=GRANT),
        # RX-1: who can see a project, for the card of a held chat.
        Route("GET", "/projects/nodes/{project_id}/audience", "project_access", "A",
              off_door=GRANT),
        # WS-64 OP-6b (D-OP-9 reverses D-PM-40): one grant per card. The route
        # decides who may write it (D-OP-11, `authority.assert_may_write_grant`).
        Route("POST", "/projects/nodes/{project_id}/grants", "grant_access", "C", off_door=GRANT),
        Route("DELETE", "/projects/nodes/{project_id}/grants/{grant_id}", "revoke_access", "C",
              off_door=GRANT),
        # WS-ALN ALN-4 repair (D-OP-9): the pin of a Knowledge page to a project.
        # The route decides who may pin (`authority.assert_may_write_grant`).
        Route("GET", "/projects/nodes/{project_id}/authorities", "project_authorities", "A",
              off_door=GRANT),
        Route("POST", "/projects/nodes/{project_id}/authorities", "pin_authority", "C",
              off_door=GRANT),
        Route("DELETE", "/projects/nodes/{project_id}/authorities/{pin_id}", "unpin_authority", "C",
              off_door=GRANT),
        # WS-39 LP-1a (project_management_app.md §14.2a): the updates of a project.
        # The post is class B: one card, and a newer update takes its place. An
        # outside agent reaches both routes over MCP (MCP_ROUTES).
        Route("GET", "/projects/nodes/{project_id}/updates", "list_project_updates", "A",
              off_door=TYPED, sandbox=True),
        Route("POST", "/projects/nodes/{project_id}/updates", "post_project_update", "B",
              off_door=TYPED, sandbox_write=True),
        # The soft delete: the author or a Projects admin. Class C, one card. It
        # stays off the MCP in LP-1a (test_mcp_edge_coverage.NEVER_ON_THE_EDGE).
        Route("DELETE", "/projects/nodes/{project_id}/updates/{update_id}", "delete_project_update",
              "C", off_door=LATER),
        # WS-39 LOG-1 (project_management_app.md §3.8a.9): the history of a project.
        # No outside agent and no dispatched run reaches it: the pair is on
        # neither MCP_ROUTES nor RUN_ALLOWED_ROUTES.
        Route("GET", "/projects/nodes/{project_id}/history", "project_history", "A",
              off_door=LATER),
        # WS-39 LOG-6 (§3.8a.9): an admin looks up deleted work. As above, no
        # outside agent and no dispatched run reaches it.
        Route("GET", "/projects/deleted", "find_deleted_work", "A", off_door=LATER),
        Route("GET", "/projects/deleted/{kind}/{item_id}", "find_deleted_work", "A",
              off_door=LATER),
        # WS-ALN ALN-2a (D-OP-9): one person decides. The reader is the decider
        # only, and the route is dark behind DECISIONS_ORGS. The answer is the
        # person's word: the tool refuses a run with no person present, then raises
        # one card, and the route refuses an agent connection.
        Route("GET", "/projects/decisions", "my_decisions", "A", off_door=LATER),
        Route("POST", "/projects/decisions/{decision_id}/answer", "answer_decision", "C",
              off_door=DECISION),
        # WS-AP AP-8a (waiting_on_me.md §7.2): a member asks a member. Dark behind
        # WAITING_ORGS and DECISIONS_ORGS. The route refuses an agent connection
        # and a run with no person present. AP-10a built the tool `ask_person`.
        Route("POST", "/projects/tasks/{task_id}/asks", "ask_person", "C", off_door=REACHES_PERSON),
        # The asker withdraws an ask on its card (AP-9). A member does it by a
        # click, so D-OP-9 gives it a chat tool: AP-10a built `withdraw_ask`.
        Route("POST", "/projects/asks/{ask_id}/withdraw", "withdraw_ask", "C", off_door=LATER),
        # ── cycles.py — the cycle store (WS-39 SP-1, D195) ───────────────────
        # Dark behind PROJECTS_SPRINTS_ORGS. SP-5a (Metorite task 964) built six
        # tools: list_cycles, cycle_detail, create_cycle, plan_cycle, start_cycle
        # and close_cycle (skill_projects/cycles.py). update_cycle and delete_cycle
        # stay PLANNED. A delete of a planned cycle, a start and a close are hard
        # to undo, so they are class C. A plan and an edit change rows that the app
        # can change back, so they are class B. §19.16 act 1: the eight cycle
        # ops of the door. PROJECTS_SPRINTS_ORGS keeps each route at 404.
        Route("GET", "/projects/nodes/{project_id}/cycles", "list_cycles", "A", op="list_cycles",
              title="List the cycles of a project, a folder or a space.", plain=PLAIN),
        Route("POST", "/projects/nodes/{project_id}/cycles", "create_cycle", "B", op="create_cycle",
              title="Plan a new cycle on a project, a folder or a space.", plain=PLAIN),
        Route("GET", "/projects/cycles/{cycle_id}", "cycle_detail", "A", op="get_cycle",
              title="Read one cycle, with the tasks in it that the member can see.", plain=PLAIN),
        Route("PATCH", "/projects/cycles/{cycle_id}", "update_cycle", "B", op="update_cycle",
              title="Change the name, the goal, the dates or the budget of a cycle.", plain=PLAIN),
        Route("DELETE", "/projects/cycles/{cycle_id}", "delete_cycle", "C", off_door=HARD_DELETE),
        Route("POST", "/projects/cycles/{cycle_id}/tasks", "plan_cycle", "B", op="add_cycle_task",
              title="Add one task to a planned or active cycle.", plain=PLAIN),
        Route("DELETE", "/projects/cycles/{cycle_id}/tasks/{task_id}", "plan_cycle", "B",
              op="remove_cycle_task",
              title="Take one task out of a cycle. The task stays, in the backlog.", plain=PLAIN),
        Route("POST", "/projects/cycles/{cycle_id}/start", "start_cycle", "C", op="start_cycle",
              title="Start a planned cycle. Metorite keeps the tasks and the estimates "
                    "of the start.",
              plain=PLAIN),
        Route("POST", "/projects/cycles/{cycle_id}/close", "close_cycle", "C", op="close_cycle",
              title="Close an active cycle, with a choice for each task that is not done.",
              plain=PLAIN),
        # ── tasks.py ─────────────────────────────────────────────────────────
        Route("GET", "/projects/tasks", "list_tasks", "A", off_door=TYPED, sandbox=True,
              studio_op="list_tasks", studio_title="List the project tasks that you can see",
              studio_columns=_TASK_COLUMNS),
        # MCP-G19a (task 1957): the count read. The chat tool is task 2223.
        Route("GET", "/projects/tasks/stats", "board_stats", "A", off_door=TYPED, sandbox=True),
        # MCP-G21 (task 2216): the members a task can go to. The chat tool waits.
        Route("GET", "/projects/assignable-members", "assignable_members", "A", off_door=TYPED,
              sandbox=True),
        Route("GET", "/projects/tasks/{task_id}", "task_detail", "A", off_door=TYPED, sandbox=True,
              studio_op="get_task", studio_title="Read one project task"),
        # D-OP-10 (OP-7): the subtasks a delete card offers, hidden ones counted.
        Route("GET", "/projects/tasks/{task_id}/subtree", "delete_task", "C", off_door=TASK_DELETE),
        # BRAIN-8c: no assignee (an `agent:` one starts a run) and no Check from a Studio app.
        Route("POST", "/projects/tasks", "create_task", "B", off_door=TYPED, sandbox_write=True,
              studio_write="create_task", studio_write_title="Add a project task",
              studio_write_keys=("project_id", "title", "description", "importance",
                                 "estimate_mins", "start_date", "due_at"),
              studio_write_notes=(
                  ("project_id", "A project. A space and a folder hold no tasks."),
                  ("importance", "A whole number from 0 to 3. From 2 up, the task is Important."),
                  ("estimate_mins", "Minutes, as a whole number from 0."),
                  ("start_date", "A date as YYYY-MM-DD."),
                  ("due_at", "A date as YYYY-MM-DD, or a date and a time WITH a zone, for "
                             "example 2027-01-05T10:00:00+05:30 or the toISOString() of a Date. "
                             "A time with no zone is refused."))),
        Route("PATCH", "/projects/tasks/{task_id}", "update_task", "B", off_door=TYPED,
              sandbox_write=True),
        Route("POST", "/projects/tasks/{task_id}/move", "move_task", "B", off_door=TYPED,
              sandbox_write=True),
        Route("DELETE", "/projects/tasks/{task_id}", "delete_task", "C", off_door=TASK_DELETE),
        Route("POST", "/projects/tasks/{task_id}/archive", "archive_task", "C", off_door=LATER,
              sandbox_write=True),
        Route("POST", "/projects/tasks/{task_id}/unarchive", "unarchive_task", "B", off_door=LATER),
        Route("PUT", "/projects/tasks/{task_id}/assignees", "assign", "B", off_door=TYPED,
              sandbox_write=True),
        # WS-55 EA-6b (EA3-34). An outside agent reaches it over MCP as
        # `claim_task` (external_agent_access.md §9.2). The chat has no tool yet.
        Route("POST", "/projects/tasks/{task_id}/claim", "claim_task", "B", off_door=TYPED),
        # WS-MCP SW-23 (agent_coordination.md SW-23). An outside agent reports a
        # run of the task's Check over MCP as `report_check`. A pass moves the task
        # to done, which a member moves back. A newer run replaces the result. So
        # class B. Dark behind AGENT_TASK_CHECKS_ENABLED. The chat has no tool yet.
        Route("POST", "/projects/tasks/{task_id}/check-result", "report_check", "B",
              off_door=TYPED),
        # WS-MCP SW-18a and SW-18b (agent_coordination.md). A person approves the
        # agent work that waits in review: the task moves to done and the agent
        # run closes, so class C. SW-18b: the same route asks for changes, which
        # wakes the agent. A signed agent and a run with no person present get
        # 403, and the pair is off MCP_ROUTES. Dark behind AGENT_REVIEW_ENABLED.
        # SW-18c (task 4581) built the chat tool, with one card. It stays off
        # MCP_ROUTES, so an agent never reaches it.
        Route("POST", "/projects/tasks/{task_id}/agent-review", "approve_agent_work", "C",
              off_door=AGENT_REVIEW),
        Route("POST", "/projects/tasks/{task_id}/links", "link_tasks", "B", off_door=TYPED,
              sandbox_write=True),
        Route("DELETE", "/projects/tasks/{task_id}/links/{link_id}", "unlink_tasks", "B",
              off_door=TYPED),
        # ── epic_contract.py (SP-8a, project_management_app.md §13.3) ────────
        # The tool reads the contract before its card, and the PUT replaces it.
        # An outside agent reaches the PUT through the `epic_contract` block of
        # `update_task` (external_agent_access.md §9.2).
        Route("GET", "/projects/tasks/{task_id}/epic-contract", "set_epic_contract", "B",
              off_door=LATER),
        Route("PUT", "/projects/tasks/{task_id}/epic-contract", "set_epic_contract", "B",
              off_door=TYPED),
        # ── bulk.py · move.py · merge.py ─────────────────────────────────────
        Route("POST", "/projects/tasks/bulk", "bulk_update", "C", off_door=LATER),
        # MCP-G28b (external_agent_access.md §9.2): the one batch path. A pair
        # of MCP_WRITE_ROUTES, so `test_mcp_edge_coverage.py` names it in
        # CLASS_X_WRITES.
        Route("POST", "/projects/tasks/batch", "", "X", reason=_BATCH),
        Route("POST", "/projects/tasks/move/preview", "move_task", "B", off_door=TYPED),
        Route("POST", "/projects/tasks/move", "move_task", "B", off_door=TYPED),
        Route("POST", "/projects/tasks/{task_id}/merge", "merge_tasks", "C", off_door=LATER),
        # ── activities.py ────────────────────────────────────────────────────
        Route("GET", "/projects/tasks/{task_id}/timeline", "task_detail", "A", off_door=TYPED,
              sandbox=True),
        Route("POST", "/projects/tasks/{task_id}/comments", "comment", "B", off_door=TYPED,
              sandbox_write=True),
        Route("PATCH", "/projects/comments/{activity_id}", "edit_comment", "B", off_door=TYPED),
        Route("DELETE", "/projects/comments/{activity_id}", "delete_comment", "C", off_door=TYPED),
        Route("POST", "/projects/activities/{activity_id}/revert", "revert_activity", "C",
              off_door=LATER),
        # ── github_repo.py (WS-SF SF-7a, task 4380) ──────────────────────────
        # One tool sets or clears the repository of a project. It reads the link
        # before its card. Dark behind GITHUB_APP_ENABLED and GITHUB_APP_ORGS.
        Route("GET", "/projects/nodes/{project_id}/github-repo", "set_project_github_repo", "B",
              off_door=REPO_LINK),
        Route("PUT", "/projects/nodes/{project_id}/github-repo", "set_project_github_repo", "B",
              off_door=REPO_LINK),
        Route("DELETE", "/projects/nodes/{project_id}/github-repo", "set_project_github_repo", "B",
              off_door=REPO_LINK),
        # ── admin.py — statuses, status sets, types ──────────────────────────
        # §19.16 act 4, status editing. The registration slice (MCP-G24b) moves
        # the chat guards to the routes before the door opens them.
        Route("GET", "/projects/nodes/{project_id}/statuses", "vocabulary", "A", off_door=TYPED,
              sandbox=True),
        Route("POST", "/projects/nodes/{project_id}/statuses", "create_status", "B",
              off_door=STATUS_GUARD),
        Route("PATCH", "/projects/statuses/{status_id}", "update_status", "B",
              off_door=STATUS_GUARD),
        Route("DELETE", "/projects/statuses/{status_id}", "delete_status", "C",
              off_door=HARD_DELETE),
        Route("GET", "/projects/nodes/{project_id}/status-set", "vocabulary", "A",
              off_door=STATUS_SET_NAMES),
        Route("POST", "/projects/nodes/{project_id}/status-set/preview", "set_status_set", "C",
              off_door=PREVIEW_POST),
        Route("POST", "/projects/nodes/{project_id}/status-set", "set_status_set", "C",
              off_door=STATUS_SET_GUARDS),
        Route("GET", "/projects/nodes/{project_id}/types", "vocabulary", "A", off_door=TYPED,
              sandbox=True),
        Route("POST", "/projects/nodes/{project_id}/types", "create_type", "B", off_door=LATER),
        Route("PATCH", "/projects/types/{type_id}", "update_type", "B", off_door=LATER),
        Route("DELETE", "/projects/types/{type_id}", "delete_type", "C", off_door=HARD_DELETE),
        # ── custom_fields.py ─────────────────────────────────────────────────
        Route("GET", "/projects/nodes/{project_id}/fields", "vocabulary", "A", off_door=TYPED,
              sandbox=True),
        Route("POST", "/projects/nodes/{project_id}/fields", "create_field", "B", off_door=LATER),
        Route("PATCH", "/projects/fields/{field_id}", "update_field", "B", off_door=LATER),
        Route("DELETE", "/projects/fields/{field_id}", "delete_field", "C", off_door=HARD_DELETE),
        # ── tags.py ──────────────────────────────────────────────────────────
        Route("GET", "/projects/nodes/{project_id}/tags", "vocabulary", "A", off_door=TYPED,
              sandbox=True),
        Route("POST", "/projects/nodes/{project_id}/tags", "create_tag", "B", off_door=LATER),
        Route("PATCH", "/projects/tags/{tag_id}", "update_tag", "B", off_door=LATER),
        Route("GET", "/projects/tags/{tag_id}/impact", "delete_tag", "C", off_door=DELETE_COUNT),
        Route("POST", "/projects/tags/{tag_id}/merge", "merge_tags", "C", off_door=LATER),
        Route("DELETE", "/projects/tags/{tag_id}", "delete_tag", "C", off_door=HARD_DELETE),
        # ── views.py ─────────────────────────────────────────────────────────
        # §19.16 act 2: the three saved-view ops of the door.
        Route("GET", "/projects/nodes/{project_id}/views", "project_views", "A", op="list_views",
              title="List the saved views of a project.", plain=PLAIN, sandbox=True),
        Route("POST", "/projects/nodes/{project_id}/views", "save_view", "B", op="create_view",
              title="Save a new view on a project.", plain=PLAIN),
        Route("PATCH", "/projects/views/{view_id}", "save_view", "B", op="update_view",
              title="Change one saved view of a project.", plain=PLAIN),
        Route("DELETE", "/projects/views/{view_id}", "delete_view", "C", off_door=HARD_DELETE),
        Route("GET", "/projects/views/{view_id}/state", "", "X", reason=_SCREEN),
        Route("PUT", "/projects/views/{view_id}/state", "", "X", reason=_SCREEN),
        Route("GET", "/projects/views/{view_id}/positions", "", "X", reason=_POSITIONS),
        Route("PUT", "/projects/views/{view_id}/positions", "", "X", reason=_POSITIONS),
        # ── me.py · personal.py ──────────────────────────────────────────────
        Route("GET", "/projects/assigned-to-me", "my_work", "A", off_door=LATER),
        # SW-68a: the plan order of the member's tasks. The MCP `my_work` reads it.
        Route("GET", "/projects/plan/order", "my_work", "A", off_door=TYPED, sandbox=True),
        # SW-45: the free tasks of the member's own apps. The MCP `my_work` reads
        # it. The chat `my_work` does not read it yet, so its tool is PLANNED.
        Route("GET", "/projects/my/own-app-free", "own_app_free", "A", off_door=TYPED),
        # LBB-2: the open PRs to land of an agent session. The MCP `my_work`
        # reads it. A person's chat holds no PR of an agent label, so the chat
        # `my_work` never reads it, and the route answers no row for a person.
        Route("GET", "/projects/agent-work/landing", "land_your_pr", "A", off_door=TYPED),
        Route("GET", "/projects/my/project", "my_work", "A", off_door=LATER, sandbox=True),
        # WS-64 PJM-3: "My projects | All projects" of the sidebar. A view state.
        Route("PUT", "/projects/my/scope", "", "X", reason=_SCREEN),
        Route("POST", "/projects/my/project", "", "X", reason=_MY_PROJECT),
        Route("POST", "/projects/my/tasks", "create_personal_task", "B", off_door=LATER,
              sandbox_write=True),
        Route("POST", "/projects/my/tasks/batch", "", "X", reason=_CAPTURE_BATCH),
        Route("POST", "/projects/my/tasks/{task_id}/organize", "", "X", reason=_ORGANIZE),
        Route("POST", "/projects/my/tasks/{task_id}/subtasks", "", "X", reason=_MY_SUBTASKS),
        Route("PATCH", "/projects/tasks/{task_id}/personal", "set_my_overlay", "B", off_door=LATER,
              sandbox_write=True),
        # WS-39 S6e — `?untriaged=true` is a query flag on this same route, so
        # it needs no row: the manifest keys on the verb and the path, and
        # `my_work` may pass the flag ("what landed on my plate").
        Route("GET", "/projects/my/inbox", "my_work", "A", off_door=LATER),
        Route("GET", "/projects/my/tasks/{task_id}", "my_task", "A", off_door=LATER),
        # WS-64 OP-11 — the Overview of My tasks: counts over the one "mine".
        Route("GET", "/projects/my/summary", "", "X", reason=_MY_SUMMARY),
        # RSA-2e: the counts, the oldest capture and the old waiting tasks.
        Route("GET", "/projects/my/health", "my_work", "A", off_door=LATER),
        # WS-39 S6g — My Tasks' purge: the hard delete that finalises a soft
        # delete, and only for a task in the caller's personal tree. A delete is
        # never a chat act, for the reason `DELETE /projects/tasks/{id}` gives.
        Route("DELETE", "/projects/my/tasks/{task_id}", "", "X", reason=_PURGE),
        Route("GET", "/projects/my/tasks/{task_id}/lanes", "vocabulary", "A", off_door=LATER),
        Route("GET", "/projects/my/calendar", "calendar", "A", off_door=LATER),
        Route("GET", "/projects/my/contexts", "my_contexts", "A", off_door=LATER, sandbox=True),
        # WS-46 P7 - the member's date and zone (`user_settings.timezone`). It is
        # my_work's read, and the tools that guess a day reach it as a composite.
        # WS-MDC CC-2: `with_tasks=true` adds the Today set of the one predicate.
        # The chat sends no `with_tasks` until CC-10 (FIELD_EXEMPT below).
        Route("GET", "/projects/my/today", "my_work", "A", off_door=LATER, sandbox=True),
        # WS-39 S6e — the projects I lead, with their open work and mine.
        Route("GET", "/projects/my/led", "my_led_projects", "A", off_door=LATER),
        # WS-39 S6b — a member's own categories. WS-64 OP-6a (2026-10-23, D-OP-9):
        # the chat now makes, renames and deletes an area. Before this, the three
        # writes were class X on the worry that a guess renames the wrong
        # category. The tools answer that worry: a name resolves among the
        # member's own areas only, two near-equal names are a question to the
        # member (`_my_area`), and a rename or a delete shows a card first. The
        # card is a brake and not authority: the route finds an area by its owner,
        # so another member's area is NOT FOUND (`_load_my_area`).
        Route("GET", "/projects/my/areas", "my_areas", "A", off_door=LATER, sandbox=True),
        Route("POST", "/projects/my/areas", "create_area", "B", off_door=LATER),
        Route("PATCH", "/projects/my/areas/{area_id}", "rename_area", "C", off_door=LATER),
        Route("DELETE", "/projects/my/areas/{area_id}", "delete_area", "C", off_door=HARD_DELETE),
        Route("POST", "/projects/tasks/{task_id}/complete", "complete", "B", off_door=LATER,
              sandbox_write=True),
        Route("POST", "/projects/tasks/{task_id}/defer", "defer", "B", off_door=LATER,
              sandbox_write=True),
        # WS-64 OP-6c (D-OP-9, 2026-10-23): a card names the person and the task, and
        # the route writes one in-app notification. It sends no mail.
        Route("POST", "/projects/tasks/{task_id}/nudge", "nudge_task", "C",
              off_door=REACHES_PERSON),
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
        Route("GET", "/projects/my/reminders", "list_reminders", "A", off_door=LATER, sandbox=True),
        Route("POST", "/projects/my/reminders", "set_reminder", "B", off_door=LATER),
        Route("PATCH", "/projects/my/reminders/{reminder_id}", "update_reminder", "B",
              off_door=LATER),
        Route("POST", "/projects/my/reminders/{reminder_id}/resolve", "resolve_reminder", "B",
              off_door=LATER),
        Route("POST", "/projects/my/reminders/{reminder_id}/reopen", "reopen_reminder", "B",
              off_door=LATER),
        Route("POST", "/projects/my/reminders/{reminder_id}/promote", "promote_reminder", "C",
              off_door=LATER),
        Route("POST", "/projects/my/reminders/{reminder_id}/snooze", "reschedule_reminder", "B",
              off_door=LATER),
        Route("POST", "/projects/my/reminders/{reminder_id}/reschedule", "reschedule_reminder", "B",
              off_door=LATER),
        # ── planning.py ──────────────────────────────────────────────────────
        Route("POST", "/projects/my/calendar/plan", "", "X", reason=_PLANNER),
        Route("POST", "/projects/my/calendar/replan", "", "X", reason=_PLANNER),
        Route("POST", "/projects/my/calendar/rollover", "", "X", reason=_PLANNER),
        Route("GET", "/projects/my/calendar/estimate-stats", "", "X", reason=_PLANNER),
        # ── focus_sessions.py (WS-MDC CC-5a) ─────────────────────────────────
        Route("POST", "/projects/my/focus-sessions", "", "X", reason=_FOCUS_LOG),
        Route("PATCH", "/projects/my/focus-sessions/{session_id}", "", "X", reason=_FOCUS_LOG),
        Route("GET", "/projects/my/focus-sessions", "", "X", reason=_FOCUS_LOG),
        # ── guess.py (WS-64 PF-2) ────────────────────────────────────────────
        Route("POST", "/projects/my/guess", "", "X", reason=_GUESS),
        # ── calendar.py · search.py · export.py · delta.py ───────────────────
        Route("GET", "/projects/calendar", "calendar", "A", off_door=LATER, sandbox=True),
        Route("GET", "/projects/search", "find_tasks", "A", off_door=TYPED, sandbox=True),
        # WS-SF SF-2: the tasks most like a report. The MCP tool of the same name
        # reads the same route. It is off the sandbox door, because a text
        # search by a member makes an embed call.
        Route("GET", "/projects/search/similar", "find_similar_tasks", "A", off_door=TYPED),
        Route("GET", "/projects/search/refs", "", "X", reason=_REFS),
        # WS-64 OP-6c: the CSV comes back as a document of the chat. A read, so no card.
        Route("GET", "/projects/export/tasks.csv", "export_tasks", "A", off_door=EXPORT),
        # Task 4139: the Excel twin of the CSV export, for the Export menu. The
        # chat makes Excel with make_document (format spreadsheet).
        Route("GET", "/projects/export/tasks.xlsx", "", "X", reason=_SPREADSHEET),
        # DOC-6 (chat_parity.md): the Excel file of a task query. The platform tool
        # make_document (format spreadsheet) calls it. No tool of this skill does.
        Route("GET", "/projects/export/workbook.xlsx", "", "X", reason=_WORKBOOK),
        Route("GET", "/projects/delta/tasks", "", "X", reason=_DELTA),
        # ── imports.py (WS-41, D80) ──────────────────────────────────────────
        # §19.16 act 3: class X by §19.11, on neither door.
        Route("POST", "/projects/import/runs", "", "X", reason=_IMPORT),
        Route("GET", "/projects/import/runs", "", "X", reason=_IMPORT),
        Route("GET", "/projects/import/runs/{run_id}", "", "X", reason=_IMPORT),
        Route("PUT", "/projects/import/runs/{run_id}/mapping", "", "X", reason=_IMPORT),
        Route("POST", "/projects/import/runs/{run_id}/apply", "", "X", reason=_IMPORT),
        Route("POST", "/projects/import/runs/{run_id}/discard", "", "X", reason=_IMPORT),
        # ── vocabulary.py (WS-42 PS-3) ───────────────────────────────────────
        Route("GET", "/projects/vocabulary", "", "X", reason=_SETTINGS_LIST),
        Route("GET", "/projects/vocabulary/{kind}/{row_id}/impact", "", "X",
              reason=_SETTINGS_IMPACT),
        # HRD-9a (chat_failure_modes.md §6): the space of a node, and how many
        # projects its own tags, fields and types reach. The card of each
        # vocabulary write reads it before the card, and a failed read shows the
        # card with no count.
        Route("GET", "/projects/nodes/{project_id}/vocabulary/reach", "vocabulary", "A",
              off_door=LATER),
        # ── assignees.py ─────────────────────────────────────────────────────
        Route("GET", "/projects/people/names", "people_for", "A", off_door=LATER),
        # Task 3636: which known people cannot open a task given to them. A card
        # reads it before the Approve, as it reads `names`.
        Route("GET", "/projects/people/reach", "people_for", "A", off_door=LATER),
        Route("GET", "/projects/assignees", "people_for", "A", off_door=LATER),
        # ── analytics.py · reports.py ────────────────────────────────────────
        Route("GET", "/projects/analytics/stuck", "analytics_stuck", "A", off_door=LATER,
              sandbox=True),
        Route("GET", "/projects/analytics/load", "analytics_load", "A", off_door=LATER,
              sandbox=True),
        Route("GET", "/projects/analytics/throughput", "analytics_throughput", "A", off_door=LATER,
              sandbox=True),
        Route("GET", "/projects/analytics/finished", "analytics_finished", "A", off_door=LATER,
              sandbox=True),
        # WS-SF SF-9 (software_factory.md §5.2): the stage entry times of a project
        # scope, dark behind AGENT_MAP_ORGS. The Agents map reads it (AMR-14).
        Route("GET", "/projects/analytics/stage-times", "", "X", reason=_STAGE_TIMES),
        Route("GET", "/projects/analytics/outlook", "analytics_outlook", "A", off_door=LATER),
        # S7a — capacity (analytics_capacity.py). The HR tier is the route's.
        Route("GET", "/projects/analytics/capacity", "team_capacity", "A", off_door=LATER),
        # S7b — fit and rebalancing (candidates.py, analytics_rebalance.py).
        # `fit_for_task`, not `suggest_assignees`: that is the picker's route
        # function in assignees.py. The HR tier is the routes'.
        Route("GET", "/projects/tasks/{task_id}/candidates", "fit_for_task", "A", off_door=LATER),
        Route("GET", "/projects/candidates", "fit_for_task", "A", off_door=LATER),
        Route("GET", "/projects/analytics/rebalance", "rebalance", "A", off_door=LATER),
        # S7c — conflicts (analytics_conflicts.py). The HR kinds are the route's.
        Route("GET", "/projects/analytics/conflicts", "find_conflicts", "A", off_door=LATER),
        # S7e — on-the-fly analysis (analytics_dataset.py). The server groups;
        # the per-person values are the route's HR tier.
        Route("GET", "/projects/analytics/dataset", "task_dataset", "A", off_door=LATER),
        # S7d — the plan preview (plan_preview.py). It writes nothing, so it is
        # in READ_ONLY_POSTS. Its class is the tool's: propose_plan is class B.
        Route("POST", "/projects/plan/preview", "propose_plan", "B", off_door=LATER),
        # WS-39 EM-2 (plan_apply.py): save a plan, undo it, and read the plan of
        # a project. EM-5: the wide propose_plan and get_plan reach the first and
        # the last, for an org on PROJECTS_PLAN_VIEW_ORGS.
        Route("POST", "/projects/plan/apply", "propose_plan", "B", off_door=LATER),
        Route("POST", "/projects/plan/undo", "", "X", reason=_PLAN_UNDO),
        Route("GET", "/projects/nodes/{project_id}/plan", "get_plan", "A", off_door=LATER),
        # PJP-6a: the plan engine's read. SP-12 gives it the chat tool `get_plan`
        # (class A), the same read that the MCP tool `get_plan` makes.
        Route("GET", "/projects/plan/analysis", "get_plan", "A", off_door=TYPED, sandbox=True),
        # WS-PKG PKG-14a: the extension values of a package on a task
        # (package_fields.py, package_host.md §8.3). Dark behind PACKAGE_HOST_ORGS.
        # PKG-14b adds the panel and the chat tool, and moves both rows.
        Route("GET", "/projects/tasks/{task_id}/package-fields", "", "X", reason=_PACKAGE_FIELDS),
        Route("PUT", "/projects/tasks/{task_id}/package-fields/{install_id}/{field_key}", "", "X",
              reason=_PACKAGE_FIELDS),
        Route("GET", "/projects/reports", "report_list", "A", off_door=LATER, sandbox=True),
        # WS-27bn R2 - the template gallery. It must sit ABOVE the
        # {report_id} row, because route_for takes the first match. R-final:
        # render_report resolves a template name through it.
        Route("GET", "/projects/reports/templates", "render_report", "A", off_door=LATER,
              sandbox=True),
        # WS-27bn R5a - the picker's subjects. Above {report_id} for the same
        # reason as the templates row. R-final: render_report resolves a person
        # or a team through it. It lists only what the reader may report on.
        Route("GET", "/projects/reports/subjects", "render_report", "A", off_door=LATER,
              sandbox=True),
        Route("POST", "/projects/reports", "report_save", "B", off_door=LATER),
        Route("GET", "/projects/reports/{report_id}", "report_render", "A", off_door=LATER,
              sandbox=True),
        Route("PATCH", "/projects/reports/{report_id}", "report_save", "B", off_door=LATER),
        Route("DELETE", "/projects/reports/{report_id}", "report_delete", "C",
              off_door=HARD_DELETE),
        Route("GET", "/projects/reports/{report_id}/render", "report_render", "A", off_door=LATER,
              sandbox=True),
        # WS-27bn R1 - the builder's unsaved preview. It writes nothing, so it
        # is in READ_ONLY_POSTS. R-final: render_report renders a template and a
        # subject through it, so the server runs the §7.1 check.
        Route("POST", "/projects/reports/preview", "render_report", "A", off_door=LATER),
        # WS-64 OP-6d (D-OP-9): the recipients and the schedule. Each write takes a
        # card. The route decides who may change them (the author or an admin), and
        # the send switch of the deployment is not a tool's (CLAUDE.md §3a rule 3).
        Route("GET", "/projects/reports/{report_id}/recipients", "report_recipients", "A",
              off_door=LATER),
        Route("POST", "/projects/reports/{report_id}/recipients", "add_report_recipient", "C",
              off_door=REACHES_PERSON),
        Route("DELETE", "/projects/reports/{report_id}/recipients/{email}",
              "remove_report_recipient", "C", off_door=LATER),
        Route("PATCH", "/projects/reports/{report_id}/schedule", "set_report_schedule", "C",
              off_door=REACHES_PERSON),
        # ── attachments.py ───────────────────────────────────────────────────
        # WS-64 OP-6c (G21): the bytes come from a file the member uploaded to THIS chat.
        # CIV-14b: the MCP tool `upload_task_image` sends this pair, so the
        # typed tool covers it (`agent_oauth.MCP_WRITE_ROUTES`).
        Route("POST", "/projects/tasks/{task_id}/attachments", "attach_to_task", "C",
              off_door=TYPED),
        Route("GET", "/projects/tasks/{task_id}/attachments", "task_detail", "A", off_door=TYPED,
              sandbox=True),
        Route("GET", "/projects/attachments/{attachment_id}/{filename}", "", "X", reason=_BYTES),
        Route("DELETE", "/projects/tasks/{task_id}/attachments/{attachment_id}",
              "delete_attachment", "C", off_door=HARD_DELETE),
        # ── recurrence.py · relations.py · watchers.py ───────────────────────
        Route("GET", "/projects/tasks/{task_id}/recurrence", "recurrence", "A", off_door=LATER,
              sandbox=True),
        Route("PUT", "/projects/tasks/{task_id}/recurrence", "set_recurrence", "B", off_door=LATER,
              sandbox_write=True),
        Route("DELETE", "/projects/tasks/{task_id}/recurrence", "set_recurrence", "B",
              off_door=LATER),
        Route("GET", "/projects/tasks/{task_id}/relations", "task_detail", "A", off_door=TYPED,
              sandbox=True),
        # SW-25: the unread affects notes of the tasks that `my_work` holds.
        Route("GET", "/projects/affects-notes", "my_work", "A", off_door=TYPED),
        # ── refs.py — a task's URL references (WS-57 TR-1, TR-3) ─────────────
        Route("GET", "/projects/tasks/{task_id}/refs", "task_detail", "A", off_door=TYPED),
        Route("POST", "/projects/tasks/{task_id}/refs", "add_task_ref", "B", off_door=TYPED),
        Route("DELETE", "/projects/tasks/{task_id}/refs/{ref_id}", "remove_task_ref", "B",
              off_door=LATER),
        # ── sequences.py — project sequences (SW-27a, task 861) ─────────────
        Route("POST", "/projects/nodes/{project_id}/sequences/{name}/reserve", "", "X",
              reason=_RESERVE),
        Route("POST", "/projects/reservations/{reservation_id}/mark", "", "X", reason=_MARK),
        # ── agent_runs.py — agent runs on a task (WS-55 EA-12a, EA12-9) ──────
        # The routes serve an OUTSIDE agent over MCP (external_agent_access.md
        # §12.1). The in-product chat gets the rest in EA-12e.
        Route("GET", "/projects/tasks/{task_id}/agent-runs", "agent_runs", "A", off_door=TYPED),
        # WS-64 OP-6e (D-OP-13): the chat lists the member's waiting requests.
        Route("GET", "/projects/agent-runs", "waiting_agent_requests", "A", off_door=TYPED),
        Route("GET", "/projects/agent-runs/{run_id}", "agent_runs", "A", off_door=TYPED),
        # FORGE-W4 (metorite_forge.md §11.5): the chat starts an agent of the
        # member with `start_agent`, after one card. The same route is "Ask an
        # agent" of the app, and the start of an outside agent over MCP.
        Route("POST", "/projects/tasks/{task_id}/agent-runs", "start_agent", "B",
              off_door=TYPED),
        Route("POST", "/projects/agent-runs/{run_id}/activities", "post_agent_activity", "B",
              off_door=TYPED),
        Route("POST", "/projects/agent-runs/{run_id}/finish", "finish_agent_run", "B",
              off_door=TYPED),
        # WS-55 EA-14a. The holder, the run's member, an assignee or an admin gives
        # a task up. The assignees stay, and the task moves to its lane (task 3648), a
        # status write on a task the caller holds, so class B.
        Route("POST", "/projects/agent-runs/{run_id}/release", "release_agent_run", "B",
              off_door=TYPED),
        # WS-MCP SW-62 item 4 (task 4137). A person releases the open runs of one
        # session node of the Agents map, dark behind AGENT_BULK_RELEASE_ORGS.
        Route("POST", "/projects/agents/sessions/{node_id}/release", "", "X",
              reason=_SESSION_RELEASE),
        # WS-55 SW-11a (spec §12.7). A person hands a stalled run back to an agent:
        # one member prompt, with the rule of Release. The task does not change, so
        # class B. The chat gets the tool with the other run tools in EA-12e.
        Route("POST", "/projects/agent-runs/{run_id}/resume", "resume_agent_run", "B",
              off_door=LATER),
        # SW-43a (spec agent_coordination.md §3.9). The run's member takes back an
        # answer that no agent has read. It writes one marker prompt and changes
        # no task. SW-43b: the same member swaps the answer for a new one in one
        # write, a withdraw marker and a new prompt. SW-43c builds ONE chat tool for
        # both, class C as `answer_decision` is: an agent acts on an answer as soon
        # as it reads it, so the change is hard to undo, and a held chat holds the
        # tool off (RX-1, D169). One card for each act. One tool, because the plan
        # pack has room for one tool more (`test_projects_packs.py`).
        Route("POST", "/projects/agent-runs/{run_id}/answer/withdraw", "change_agent_answer", "C",
              off_door=LATER),
        Route("POST", "/projects/agent-runs/{run_id}/answer/replace", "change_agent_answer", "C",
              off_door=LATER),
        # WS-55 MCP-G15. An outside agent records a decision that its member made
        # outside Metorite, on its own awaiting run. It writes an agent response
        # and changes no task, so class B. The chat acts as the member, and the
        # member answers the question on the task, so the chat waits for EA-12e.
        Route("POST", "/projects/agent-runs/{run_id}/outside-decision", "record_outside_decision",
              "B", off_door=TYPED),
        # WS-MCP SW-32 (task 1049). An outside agent sets the checklist of its own
        # run. It writes a plan on the run and an action line, and changes no
        # task, so class B. The chat has no run of its own, so it gets no tool.
        Route("PUT", "/projects/agent-runs/{run_id}/plan", "set_run_plan", "B", off_door=TYPED),
        # WS-55 EA-6g (EA3-40). An outside agent ASKS to archive over MCP: the
        # request writes a question and archives nothing, so it is class B. The
        # run's member answers on the task. The approval archives, so it is
        # class C, and it stays out of MCP_ROUTES (external_agent_access.md §9.5).
        Route("POST", "/projects/tasks/{task_id}/archive-request", "request_task_archive", "B",
              off_door=TYPED),
        # WS-64 OP-6e (D-OP-13): only the run's member answers, on the task card.
        # The chat lists the request (`waiting_agent_requests`) and links the card.
        Route("POST", "/projects/agent-runs/{run_id}/archive-approval", "", "X",
              reason=_ARCHIVE_ANSWER),
        # AP-16 (task 5284): the take is a person act on the Everyone tab.
        Route("POST", "/projects/agent-runs/{run_id}/questions/{question_id}/take", "", "X",
              reason=_TAKE_QUESTION),
        # SW-121a (task 5037): the stand-in record. SW-121c (task 5039): the three
        # chat tools. The read lists the records, and with `candidates` the
        # picker. Each write is class C, one card: a stand-in is a grant, and
        # D169 keeps a change of access off a held chat. Not on the MCP door (Q24f).
        Route("GET", "/projects/answer-stand-ins", "answer_stand_ins", "A",
              off_door=_STAND_IN_OFF_DOOR),
        Route("GET", "/projects/answer-stand-ins/candidates", "answer_stand_ins", "A",
              off_door=_STAND_IN_OFF_DOOR),
        Route("POST", "/projects/answer-stand-ins", "add_answer_stand_in", "C",
              off_door=_STAND_IN_OFF_DOOR),
        Route("DELETE", "/projects/answer-stand-ins/{record_id}", "remove_answer_stand_in", "C",
              off_door=_STAND_IN_OFF_DOOR),
        # SW-39: the child runs of a run. Not a chat act (see the reason). SW-114:
        # the POST is a pair of MCP_WRITE_ROUTES, the route of `report_subagent`,
        # and `test_mcp_edge_coverage.py` names it in CLASS_X_WRITES.
        Route("GET", "/projects/agent-runs/{run_id}/children", "", "X", reason=_CHILD_RUN),
        Route("POST", "/projects/agent-runs/{run_id}/children", "", "X", reason=_CHILD_REPORT),
        # SW-116: the jobs of a run. A pair of MCP_WRITE_ROUTES, the route of
        # `report_job`, and `test_mcp_edge_coverage.py` names it in CLASS_X_WRITES.
        Route("POST", "/projects/agent-runs/{run_id}/jobs", "", "X", reason=_JOB_REPORT),
        Route("POST", "/projects/agent-runs/{run_id}/dispatches", "", "X", reason=_DISPATCH_RECORD),
        Route("POST", "/projects/agent-runs/{run_id}/reach", "", "X", reason=_SESSION_REACH),
        # WS-MCP SW-64 (task 5462): a steer or a pause to a running agent, by a person.
        Route("POST", "/projects/agent-runs/{run_id}/notices", "", "X", reason=_NOTICE),
        # WS-MCP EOS-3 (task 5463): one steer or pause to each run of a target.
        Route("POST", "/projects/agent-notices", "", "X", reason=_NOTICE),
        # FORGE-3 (task 5956): the start order of Metorite Forge. FORGE-9 adds
        # the chat tools.
        Route("POST", "/projects/tasks/{task_id}/starts", "", "X", reason=_FORGE_START),
        Route("GET", "/projects/tasks/{task_id}/starts", "", "X", reason=_FORGE_START),
        # FORGE-10 (task 5963): the agents of an own machine that stopped before
        # they finished, and the press that starts them again. Dark behind
        # FORGE_ORGS. The route refuses an agent caller.
        Route("GET", "/projects/agent-seats/{connection_id}/lost-jobs", "stopped_agents", "A",
              off_door=LATER),
        Route("POST", "/projects/agent-seats/{connection_id}/lost-jobs", "restart_agents", "B",
              off_door=LATER),
        # FORGE-4c (task 6139): the agents that a silent machine holds while a
        # saved answer waits, and the press that starts one again. Dark behind
        # FORGE_ORGS. The route refuses an agent caller.
        Route("GET", "/projects/agent-seats/silent-jobs", "stopped_agents", "A", off_door=LATER),
        Route("POST", "/projects/agent-runs/{run_id}/restart-silent", "restart_silent_agent", "B",
              off_door=LATER),
        # FORGE-W8 (task 6065): a member marks the end of a run as seen.
        Route("POST", "/projects/agent-runs/{run_id}/seen", "", "X", reason=_RUN_SEEN),
        # SRV-5a (task 7391): the card reads the work log of a run. Never a tool.
        Route("GET", "/projects/agent-runs/{run_id}/log", "", "X", reason=_WORK_LOG),
        # WS-55 EA-6h (EA3-51). The ONE destructive pair of MCP_WRITE_ROUTES. It
        # is class X: the chat never reaches it. `test_mcp_edge_coverage.py`
        # names it as the one class X pair that the edge may hold (§9.5).
        Route("POST", "/projects/tasks/{task_id}/agent-delete", "", "X", reason=_AGENT_DELETE),
        # ── agent_summary.py — the strip above the board (WS-55 EA-13e, EA3-43) ──
        # Five counts over the tasks the caller can see. A read, so class A. The
        # chat reads the same counts through a tool after EA-12e.
        Route("GET", "/projects/{project_id}/agent-summary", "agent_summary", "A", off_door=LATER),
        # WS-AGA AGA-7 (agents_view.md §6): the member view of agents, dark behind
        # AGENTS_VIEW_ORGS. A read, so class A. AGA-11 (task 2125) built its chat
        # tool `agents_list`. It is in no door set (no MCP_ROUTES row).
        # WS-MCP SW-102 adds `shape=map` (the map read, dark behind
        # AGENT_MAP_ORGS too) to the same route. The manifest keys on the method
        # and the path, so the map shares this class A row and its tool.
        # SW-113: the typed MCP tool `get_agent_map` reads the map shape.
        Route("GET", "/projects/agents/overview", "agents_list", "A", off_door=TYPED),
        # WS-AGA AGA-9: the drill-down, the last 40 runs of one agent, dark behind
        # the same flag. A read, so class A. Its tool is `agent_recent_runs`
        # (AGA-11, task 2125). It is in no door set.
        Route("GET", "/projects/agents/{agent_key}/runs", "agent_recent_runs", "A", off_door=LATER),
        # ── needs_attention.py — Needs attention (WS-55 SW-11a, spec §12.7) ──────
        # Stalled runs, open runs of closed tasks and tasks blocked by parked work,
        # over the tasks the caller can see. A read, so class A, and the chat asks
        # nothing for it.
        Route("GET", "/projects/needs-attention", "needs_attention", "A", off_door=LATER),
        # ── agent_questions.py — Questions for me (WS-55 EA-18a, spec §12.8) ─────
        # The agent questions that wait on the reader. A read, so class A. The chat
        # reads it through `agent_questions` (WS-55 EA-18d). The member answers
        # through `answer_agent_question`, a composite of `post_agent_activity`.
        # FORGE-W4: `stop_agent` is the second one, and it sends a stop only.
        Route("GET", "/projects/agent-questions", "agent_questions", "A", off_door=LATER),
        # ── watchers.py ──────────────────────────────────────────────────────
        Route("PUT", "/projects/tasks/{task_id}/watch", "watch", "B", off_door=LATER),
        Route("DELETE", "/projects/tasks/{task_id}/watch", "watch", "B", off_door=LATER),
        Route("GET", "/projects/tasks/{task_id}/watchers", "watchers", "A", off_door=LATER),
        Route("PUT", "/projects/nodes/{project_id}/watch", "watch", "B", off_door=LATER),
        Route("DELETE", "/projects/nodes/{project_id}/watch", "watch", "B", off_door=LATER),
        Route("GET", "/projects/nodes/{project_id}/watchers", "watchers", "A", off_door=LATER),
        # ── intake.py · notifications.py ─────────────────────────────────────
        Route("POST", "/projects/intake", "capture_intake", "B", off_door=LATER),
        Route("GET", "/projects/intake", "intake_queue", "A", off_door=LATER, sandbox=True),
        Route("POST", "/projects/intake/{task_id}/accept", "triage_intake", "B", off_door=LATER),
        Route("POST", "/projects/intake/{task_id}/decline", "triage_intake", "B", off_door=LATER),
        Route("POST", "/projects/intake/{task_id}/duplicate", "triage_intake", "B", off_door=LATER),
        Route("POST", "/projects/intake/{task_id}/snooze", "triage_intake", "B", off_door=LATER),
        # WS-SF SF-4 (task 4310): the Undo of an attach on the Triage rail. The
        # app can undo it, so class B. The chat undoes it with the
        # `undo_duplicate` action of `triage_intake`.
        Route("POST", "/projects/intake/{task_id}/undo-duplicate", "triage_intake", "B",
              off_door=LATER),
        # WS-SF SF-4d (task 4649): the stored triage verdicts of the queue, for
        # the Triage rail. Dark behind TRIAGE_VERDICT_ORGS. SF-5b (task 4385)
        # built the read tool `triage_verdict`, so the row is class A. The class B
        # `check_known_bug` reads it before its card (COMPOSITE). It is in no door
        # set (no MCP_ROUTES row): SF-5c waits on an owner ruling. D11 keeps a
        # task in triage from a connected agent until then.
        Route("GET", "/projects/intake/verdicts", "triage_verdict", "A", off_door=LATER),
        Route("GET", "/projects/notifications", "notifications", "A", off_door=LATER, sandbox=True),
        Route("POST", "/projects/notifications/read", "mark_notifications_read", "B",
              off_door=LATER),
        # ── templates.py (WS-39 TPL-1a, task 18) ─────────────────────────────
        # Dark behind PROJECTS_TEMPLATES_ORGS. A template is org-wide. The save
        # and the apply are class C: one card each, and neither has an undo in
        # the app. The MCP edge reaches the list only. The save and the apply
        # stay off it until each has a preview and a confirm step (§14.8).
        # §19.16 act 5. PROJECTS_TEMPLATES_ORGS keeps each route at 404.
        Route("GET", "/projects/templates", "list_templates", "A", off_door=TYPED),
        Route("POST", "/projects/templates", "save_as_template", "C", off_door=LATER),
        Route("POST", "/projects/templates/{template_id}/apply", "create_project_from_template",
              "C", off_door=TEMPLATE_APPLY),
        # ── teams.py (WS-39 T-1, task 2532) ──────────────────────────────────
        # Dark behind TEAMS_ORGS. The teams of the member and the spaces of each.
        # A read, so class A. T-6 (task 2537) builds the chat and MCP read.
        Route("GET", "/projects/teams", "list_teams", "A", off_door=TEAMS_READ),
    ),
)

#: The seven acts of §19.16, and the door ops that MCP-G24 gives each one.
#: Status editing, template apply, import, Goals and teams have none: see the
#: docstring of this module.
FIRST_ACTS: dict[str, tuple[str, ...]] = {
    "cycles": ("list_cycles", "create_cycle", "get_cycle", "update_cycle",
               "add_cycle_task", "remove_cycle_task", "start_cycle", "close_cycle"),
    "saved views": ("list_views", "create_view", "update_view"),
    "import": (),
    "status editing": (),
    "template apply": (),
    "goals": (),
    "teams": (),
}

#: The ops that delete a link row: a task leaves an open cycle, and the task
#: stays. No other op deletes a row (the fence reads each route's source).
LINK_DELETE_OPS: frozenset[str] = frozenset({"remove_cycle_task", "close_cycle"})

__all__ = [
    "DECISION",
    "DELETE_COUNT",
    "EXPORT",
    "FIRST_ACTS",
    "GRANT",
    "HARD_DELETE",
    "LATER",
    "LINK_DELETE_OPS",
    "PLAIN",
    "PREVIEW_POST",
    "PROJECTS_DOOR",
    "REACHES_PERSON",
    "STATUS_GUARD",
    "STATUS_SET_GUARDS",
    "STATUS_SET_NAMES",
    "TASK_DELETE",
    "TEMPLATE_APPLY",
    "TYPED",
]
