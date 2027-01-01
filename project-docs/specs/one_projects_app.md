# One Projects app — My Tasks becomes a view, and the phone shows the work

**Status: ACTIVE, 2026-10-23. PF-1 (the plain words, §9f.4) is BUILT 2026-12-23 (task 6576, no migration, no flag). PF-2 of §9f (the guess, task 6577, D274) is BUILT 2026-12-23, no migration, dark behind `PLAIN_FLOW_ORGS`. Its eval has not run on real tasks. §9g (project members and roles, task 6503, D-OP-18) is written 2026-12-23. PJM-1 to PJM-8 are BUILT 2026-12-24 (tasks 6511 to 6515, 6647, 6721 and 6744, migrations 811, 815 and 821), dark. ARC-1 is BUILT 2026-11-09 (task 1545, no migration): the Archive chip of My tasks lists the member's archived tasks across projects, and Restore works for one task or many (§9b.4). MOB-2 is BUILT 2026-11-07 (task 1537, no migration): the List draws a phone row at 390 px and 360 px, behind the compact-chrome flag (§9b.4). PJP-14 is BUILT 2026-11-04 (task 1605, no migration): a ready agent task is not New (D170 amendment, §4.2). INB-1 is BUILT 2026-11-03 (D170, task 1522, no migration): the task inbox holds only captures, and assigned untriaged work shows in My tasks as New. OP-12b is BUILT 2026-10-30 (task 1108, UI only, no migration): one name and one heading for the private space (§4.1, D-OP-2).** The owner accepted D-OP-1 to D-OP-8 (§8). Owner directive of 2026-10-23, recorded in §1.
Verified against code on 2026-10-23, at `origin/main` `f206f5251`. Board row
**WS-64**. OP-1 is merged (#1255), dark behind `NEXT_PUBLIC_PROJECTS_COMPACT_CHROME`. OP-7 is merged (#1258), and done-when 4 is met (visual review passed 2026-10-23 at 390 and 1280 px, light, compact, changed accent). OP-6a is merged (#1260). OP-8 is merged (#1261), with fix round 1 (D-OP-14 and the lead write of D-OP-11). OP-6c is merged (#1262): `nudge_task`, `export_tasks` and `attach_to_task`, with eval cases PO-15 to PO-17 and an R8 test (`test_projects_nudge_attach_r8.py`). OP-6b is BUILT 2026-10-24, with fix round 1, in review: `grant_access` and `revoke_access`, with eval cases PO-18 to PO-20 and an R8 test (`test_projects_grant_tools_r8.py`). The OP-3 precondition of task #304 is BUILT 2026-10-24: each node of a private tree carries `personal_owner` (migration 297). OP-6d is BUILT 2026-10-24: `report_recipients`, `add_report_recipient`, `remove_report_recipient` and `set_report_schedule`, with eval cases PO-21 to PO-25 and an R8 test (`test_projects_report_delivery_r8.py`). OP-6 now owes no route, and `PENDING_OP6` is empty. OP-6e is BUILT 2026-10-24 (task #301): `waiting_agent_requests` lists the agent requests that wait for the member, with a card link for each, and answers none. The archive approval is class X (reason: D-OP-13, EA3-40), with eval cases PO-26 and PO-27 and an R8 test (`test_projects_agent_requests_r8.py`). OP-2 is BUILT 2026-10-24, dark, with fix round 2. OP-3 is BUILT 2026-10-24 (task #297), dark behind the OP-2 flag: the server half and the sidebar half. OP-10 is BUILT 2026-10-24, with fix rounds 1 and 2 (D-OP-16): a folder becomes a project through `POST /projects/nodes/{id}/convert`, with the tree menu entry, the chat tool `convert_folder_to_project`, eval case PO-28 and an R8 test (`test_projects_folder_convert.py`). OP-2b is BUILT 2026-10-24 and meets §4.3. OP-5 is not built. OP-4 is BUILT 2026-10-24 (task #298), dark behind the OP-2 flag, with fix round 2: the /tasks redirect keeps the NS-4b `fill.*` keys and opens capture through the `capture` ShellJob, and `chatLink` no longer rewrites /tasks. Post-merge fixes are BUILT 2026-10-25, with no migration. #128 has a stopgap: the board and My work read again on a chat write, and on focus or on a return to the tab (at most once in 15 s). #8 is fixed: the page closes the phone drawer only when it opened it. #11 is fixed: a move refreshes My work and the open panel. The feed names the app My work, and "Show all" opens `/projects?app=my-today`. "New task" falls back to `/tasks?do=capture` for a member with `feature:tasks` and no `feature:projects`. The visible "My Tasks" labels of Email, Notes and the chat cards now say My work. The labels of the two lists are renamed (WS-64, 2026-10-27, labels only): Inbox is now "My task inbox", and "My Next Actions" is now "My tasks". The internal ids `my-inbox`, `my-next`, `INBOX` and `NEXT` stay. The same change keeps archived projects out of the summaries, My work and every picker (§9, OP-11 slice 1). OP-11 "My tasks" is IN PROGRESS. Its server half is BUILT 2026-10-27, with no migration: one "mine" (`core.mine_clause`), `scope=mine` on the list and the calendar, `GET /projects/my/summary`, `subject=me` on Analytics, and the MCP edge fixes of audit P1-3 and P1-4 (§9 OP-11, "The server half"). Its UI half is BUILT 2026-10-27 on branch `ws64-op11-my-tasks-ui`, with fix round 1, behind the My work flag: the My tasks roll-up space with the project tabs, the chips, a board by stage, a project chip on each row, and the old list ids as aliases (§9 OP-11, "The UI half"). The Timeline tab is not built.

§7 holds **D-OP-1** to **D-OP-8**. The owner accepted every default on
2026-10-23 (§8). Every slice in §9 is
AGENT-SAFE to build dark, except where §9 says OWNER-GATE.

**What this spec owns.**

1. **One app for all tasks.** Projects (`/projects`) holds the company work
   and the personal work. My Tasks stops being a separate app and becomes the
   **My work** section of Projects.
2. **The personal space.** The Areas of My Tasks become the folders of one
   private space in the Projects tree.
3. **Capture and clarify in Projects.** The inbox, the Clarify flow and the
   lists of Getting Things Done (GTD) move into Projects.
4. **The phone layout of Projects.** The filter and view controls fold away,
   so a phone shows tasks first. Part of this also goes to the desktop.

**What this spec does not own.**

- **The store.** `pm_tasks` and `pm_task_personal` stay the one task store
  (D52, D53). This spec adds no table and no column.
- **The GTD rules.** `task_manager_app.md` §13.4 keeps every disposition, the
  rule for `expected_by`, and the overlay of each member.
- **The Calendar.** `/calendar` stays its own app (D54). It reads the same
  store.
- **The shell.** `navigation_shell.md` (D87 to D89) keeps the shell bar, the
  one assistant and the manifest. This spec only changes the manifest entries
  of Projects and My Tasks.
- **The chat tools.** `skill_my_tasks` and `skill_projects` keep their tools.
  A later spec can merge them.

---

## 1. What the owner asked for

Verbatim, 2026-10-23:

> "I want the tasks app to just become a specific view of the projects app,
> where we basically look at our own tasks"

> "the projects app itself gains the ability for task inbox capturing,
> clarification, etc., before some things are actually put into a proper
> project process"

> "So it's always the projects app"

> "spaces and areas is more or less the same, but can become like a personal
> space in the projects app"

> "we should be able to see personal tasks and projects, the personal task
> inbox, and basically one cohesive app"

> "a large part of the work area is taken by filters and options and can't
> really actually see the tasks at hand"

> "some of this can also get carried over to desktop if needed"

**What this reverses.** On 2026-08-31 the owner removed "My work" from the
Projects sidebar, because `/tasks` was the personal door
(`projects/lib/projectApps.ts:44`). D73 (2026-09-23) named the separate app
"My Tasks". This directive keeps the store of D53 and D73, and reverses only
the surface: one app, one door. It is a new owner directive, not a re-opened
decision. D-OP-1 records it.

---

## 2. Why one app

The store is already one store. Two apps on one store make three costs.

1. **The member must choose.** A task assigned to me shows in both apps. The
   member does not know where to work on it.
2. **Two sets of controls.** Projects has `FilterBar.tsx`. My Tasks has
   `TaskToolbar.tsx`. They filter the same rows in two ways.
3. **Two detail panels.** `my_tasks_cutover.md` §4.8 item 3 found
   `ItemDetail.tsx` and `TaskPanel.tsx`. S6e joined them, and the two shells
   around them still differ.

One app removes the choice. The GTD method stays. It becomes the way that
Projects treats **my** work.

---

## 3. What is true today (measured 2026-10-23)

All paths are under `workbench/control_plane/src` unless the path says
otherwise.

### 3.1 The two apps

| Thing | My Tasks (`/tasks`) | Projects (`/projects`) |
|---|---|---|
| Page | `app/tasks/page.tsx` (450 lines) | `app/projects/page.tsx` (4933 lines) |
| Sidebar | `app/tasks/components/ListsSidebar.tsx`: Inbox, My Next Actions, Waiting For, Someday / Maybe, Done, Archive (:34-47), then Areas (:234) | `PROJECT_APP_SECTIONS` in `app/projects/lib/projectApps.ts` (Reports, AI chat, Settings), then the Spaces tree |
| Lists | `ItemList.tsx`, `InboxView.tsx`, `EngageView.tsx`, `WaitingForView.tsx`, `LedProjectView.tsx` | `TaskBoard.tsx`, `TaskList.tsx`, `TableView.tsx`, `CalendarView.tsx`, `TimelineView.tsx` |
| Filters | `TaskToolbar.tsx:88`, from `useTaskStore` | `FilterBar.tsx` (922 lines) |
| Store | `app/tasks/lib/taskStore.ts` | page state in `app/projects/page.tsx` |
| Phone tabs | Inbox, Lists, Capture, Assistant (`components/AppShell.tsx` :806-832) | Menu, Projects, Views, Search, Ask (`AppShell.tsx` :828-846) |
| Gate | `feature:tasks` | `feature:projects` |

### 3.2 Areas and spaces

- **An Area** is a child of the member's personal root. It carries
  `personal_owner`. The routes are `GET/POST/PATCH/DELETE /projects/my/areas`
  in `apps/services/gateway/gateway/routes/projects/personal.py`.
- **A space** is a company node with level `"space"` in the tree
  portfolio > space > folder > project > subproject (`app/projects/lib/api.ts:240`).
- `GET /projects/tree` (`routes/projects/tree.py:254`) leaves out every node
  with `personal_owner`. So Projects cannot show the personal root today.
- `assert_move_keeps_privacy` refuses a move of a personal node under a team
  node. That guard stays.

**Conclusion.** The personal root is already a node of the one tree. It is
only hidden. The personal space of this spec is that root, shown to its owner
alone.

### 3.3 The phone chrome of Projects

The owner's phone capture (2026-10-23, 923 × 2000 px) shows the first task
card at about **y = 1340**. The chrome above it is **about 60 %** of the
screen. The bottom tab bar takes about 10 % more.

| # | Element | File | Phone logic |
|---|---|---|---|
| 1 | Title bar | `components/AppTopBar.tsx:140` | compact on phone |
| 2 | Search, stage, assignee, four chips, Archived, Group by, Lanes, Subtasks, Fields, Export | `app/projects/components/FilterBar.tsx:362-718` | none, it only wraps |
| 3 | Tag chips with counts | `FilterBar.tsx:736-770` | none |
| 4 | Saved views, "Save view" | `FilterBar.tsx:771-870`, `components/ViewChips.tsx` | `sm:px-4` only |
| 5 | Agent strip (five counts, three at zero) | `app/projects/components/AgentWorkStrip.tsx:43` | none |
| 6 | "Showing 100 of 219" banner | `app/projects/components/MoreTasksBar.tsx:49` | none |
| 7 | Card action row (done, subtask, edit, more) | `app/projects/components/TaskCardActions.tsx` | always shown on touch |

The page knows it is on a phone: `useViewMode()` at `app/projects/page.tsx:627`,
and the phone branch at :4670-4695. The list view is the phone default
(:733). `components/ui/Modal.tsx` has `placement="sheet"` (:147-153), a
bottom sheet. Nothing uses it for filters.

---

## 4. The shape of the one app

### 4.1 The sidebar

```
Projects
├── My work                     ← new section, for me only
│   ├── My task inbox    12     capture lands here (D170: captures only)
│   ├── Today             5     my tasks with a date of today or before
│   ├── My tasks         31
│   ├── Waiting for       4
│   ├── Someday / Maybe   9
│   └── Done
├── Personal  🔒  4             ← the HEADING is the personal root. A press opens the space
│   ├── Health                  ← an Area, now a folder of the space
│   ├── Home
│   └── Side project
├── Spaces                      ← the company tree, as today
│   ├── Engineering
│   └── Sales
└── Reports · AI chat · Settings
```

**One name for each place (OP-12b, owner, 2026-10-30).** The owner asked, with a screenshot: "I am still confused about the difference between my tasks and the space that shows up as my tasks under a personal rollup [...] Why does that exist in two places?" The rules:

- The **Personal heading IS the private space**. A press on it opens the board, list and overview of the personal root. The root never draws as its own row. Its Areas sit directly under the heading.
- The display name is **"Personal"** everywhere: the sidebar, the page title, the breadcrumb, the project chip, the pickers and the search results. One function does it, `displayNodeName` in `lib/tree.ts`. The stored name stays "My tasks", and no migration renames it.
- **My tasks** is only the roll-up of every task that is mine. A private task wears a lock labelled "Private" in My tasks.
- **Counts say what they count.** Each sidebar number is open tasks (not done, not cancelled). The Overview tile "Tasks" is now "Open", with the same number, and "Done" stays beside it.
- The private space says "Only you can see this. These tasks also show in My tasks." under its title.
- With no folder or project under Personal, the sidebar shows "No personal folders or projects yet." and an "Add one" link (owner, 2026-10-30: "in case the user has not explicitly created any personal spaces, it should show that there are no personal spaces available"). The "+" of the heading offers New project and New folder, so the line names both.
- Fences: `personalTree.test.ts` (the root is no row, the display name, the empty line, the count agreement).

- **My work** is a set of views across every project, company and personal.
  It shows the tasks assigned to me, and the tasks of my personal space. It is
  the lens of D53: the disposition comes from `pm_task_personal`.
- **Personal** is a space like any other, with the board, list, table,
  calendar and timeline views. Only its owner sees it. It has a lock mark.
- **Spaces** is the company tree. Nothing changes there.

### 4.2 The flow of a task

1. **Capture.** A quick add in My work, or the capture tab on the phone, makes
   a task in the personal root with no disposition. It shows in My task inbox.
   Changed 2026-11-03 by D170 (INB-1): the inbox holds only captures. Assigned untriaged work shows in My tasks as New.
   Amended 2026-11-04 by D170 (PJP-14, task 1605): a ready agent task is never New. Ready means all of these hold.
   The task is on a company board, and its `source` is `mcp`. It has an assignee, a description and a type. Its status is not in the `triage` stage.
   My assignment was made by the task's creator, so a person's hand-off still shows New.
   A date or an estimate is not required. A ready task keeps its derived disposition, Next or Someday.
   The rule writes nothing. An edit that breaks a condition makes the task New again.
   `mine.is_ready_agent_task` and `mine.READY_AGENT_SQL` hold the rule. `personal.UNTRIAGED_CLAUSE` composes the SQL.
   A `#project` token or a project chip sends it straight to a project
   (S6g already built this in My Tasks).
2. **Clarify.** My task inbox opens the Clarify flow of `ClarifyPanel.tsx`. The
   member picks: do it, a next action, waiting for, someday, delete, or move
   to a project.
3. **Organise.** "Move to a project" is the one promote path of S6g, through
   `move.py`. A task can also stay in a personal folder.
4. **Engage.** Today and My tasks show my work with context and energy.
   A company task keeps its own stage. My disposition is mine (D53).

### 4.3 What the member sees in a task

One panel, `TaskPanel.tsx`. In a My work view, the overlay strip of S6e
(disposition, context, energy, estimate, defer) sits above the fields. In a
company view, the strip shows only when I hold an overlay row. This is the
rule of `my_tasks_cutover.md` §4.8 item 4.

### 4.4 Routes

- `/projects` keeps its URL state grammar. My work adds a view key in that
  same grammar. OP-2 chose the keys, one `?app=` value for each view:
  `my-inbox`, `my-today`, `my-next`, `my-waiting`, `my-someday` and
  `my-done`. They draw the task store views `inbox`, `today`, `next`,
  `waiting`, `someday` and `done`. `?task=<id>` still opens a task over any
  view.
- `/tasks` and each of its deep links redirect to the matching My work view.
  Links in My Day cards, WhatsApp replies and email stay valid.
- `/calendar` does not change.

### 4.5 The gate

`feature:tasks` keeps the My work section and the Personal space.
`feature:projects` keeps the Spaces tree. A member who holds only
`feature:tasks` opens `/projects` and sees My work and Personal, and no
company tree. D-OP-4 holds this. With the flat seat (`core`) every member
holds both today, so the case is rare.

---

## 5. The phone layout

### 5.1 The rule

**On a phone, the first task row shows in the top third of the screen.** The
chrome above the list is one bar and an optional row of active filters, no
more. Every other control opens in a bottom sheet.

### 5.2 Top to bottom

```
┌──────────────────────────────────────┐
│ ☰  Metorite Application    ↶ ↷  ⋯   │  title bar (as today)
├──────────────────────────────────────┤
│ 🔍 Search tasks…   [⚲ Filters 2] [▤] │  one tool row
│ (Overdue ✕) (Feature ✕)   Clear      │  active filters only, scrolls sideways
├──────────────────────────────────────┤
│ Backlog 41 · To do 22 · Doing 9 · …  │  status tabs, scroll sideways, sticky
├──────────────────────────────────────┤
│ ○ Link artifacts into agent memory   │
│   AI Agent · Feature   #137     ⋯   │  task rows
│ ○ Govern agent memory: access…       │
│   …                                  │
│         Load 100 more (100 of 219)   │  at the end of the list
├──────────────────────────────────────┤
│  ☰ Menu   ✓ My work   ＋   🔍   ✦ Ask │  tab bar
└──────────────────────────────────────┘
```

1. **The tool row.** A search field, a **Filters** button with the number of
   active filters, and a **View** button (▤).
2. **The Filters sheet** (`Modal placement="sheet"`). It holds stage,
   assignee, Overdue, Watching, Waiting on me, Agent work, Archived, and the
   tags with their counts. It has "Clear" and "Done".
3. **The View sheet.** It holds Board, List or Table, Group by, Lanes,
   Subtasks, Fields, Export, and the saved views with "Save view".
4. **The active-filter row.** It shows only when a filter is on. Each chip
   has a ✕. The row scrolls sideways and never wraps.
5. **The agent strip** folds into one chip in the active-filter row, for
   example "1 waiting · 2 working". A count of zero does not show. With no
   count above zero, the strip does not show.
6. **The load banner** moves to the end of the list, as a "Load 100 more"
   row. The note "Lane counts and grouping describe what is loaded" moves to
   the help text of the View sheet. The tool row shows "100 of 219" in small
   type when the list is not complete.
7. **The status tabs.** On a board view, the phone shows one status at a
   time, full width, with a sideways row of status tabs and their counts.
   A swipe moves to the next status. This replaces columns that the screen
   cuts in half.
8. **The card actions.** On touch, the row of done, subtask and edit does
   not show on each card. A tap opens the task. A long press or the ⋯ opens
   the actions. The tick to complete stays on the left of each row.
9. **The tab bar.** Menu, My work, a capture button (＋), Search and Ask.
   The capture button opens quick add, which writes to the Inbox. "Projects"
   and "Views" leave the tab bar. Decision (supervisor, 2026-10-25, owner-visible):
   Menu stays the global drawer on every page, so a phone member always
   reaches the other apps, the account and the theme. My work opens the
   Projects sheet (My work, then Personal, then Spaces). The views open from
   the View button.

### 5.3 What goes to the desktop

| Phone change | Desktop |
|---|---|
| Filters and View sheets | Yes, as two popovers (`AnchoredPanel`). The tool row is one line |
| Active-filter row | Yes |
| Zero counts hidden in the agent strip | Yes |
| Load banner at the end of the list | Yes |
| Status tabs in place of columns | No. The desktop keeps the columns |
| Card actions on long press | No. The desktop keeps them on hover |

D-OP-7 holds this split.

**Plan joins the row (D285, planned).** EM-4 (task 7176) adds one canvas, Plan, beside Overview. `project_management_app.md` §13.10.6 owns it.

**View tabs (D-OP-17, proposed, built in OP-12, owner preview pending).** On
the desktop and the tablet, the View popover no longer holds the canvas strip
or the list of saved views. They are one tab row under the title bar:

```
Overview  Board  List  Table  Calendar  Timeline │ My open bugs  Sprint │ + View
```

`ViewTabs` draws the row with `ModeSwitch`, so the tab on screen wears the ON
pair. `lib/viewTabs.ts` holds the fold rule. Below 1280 px of window, or when
the labels do not fit, the canvas tabs show their icon alone, and the tooltip
names the key (o, b, l, t, c, m). The tabs that still do not fit fold into a
"More" menu, last first, and the tab on screen never folds. The row never
scrolls sideways. A new canvas is one entry in `VIEW_MODES`. The phone keeps
the View sheet of §5.2, with the canvases and the saved views as a vertical
list. The popover keeps its other rows until OP-13.

### 5.4 The same layout in My work

The My work views use the same tool row and sheets. The Filters sheet of My
work adds context, energy and source (All, Mine, From Projects), from
`TaskToolbar.tsx`. One filter component serves both, with a set of facets
for each view. `TaskToolbar.tsx` retires in OP-5.

---

## 5a. Every act of the app from the chat (D-OP-9)

Owner, 2026-10-23, verbatim:

> "The in-app chat should also be allowed to delete with permissions. So it'll
> just show a permission card and it should be allowed to delete."

> "every single aspect of the control of the project's app should be possible
> to do with the chat application, including deleting"

**What is true today (measured 2026-10-23).** The chat deletes a task and a
project behind one card (`skill_projects/guarded.py:287` and :329, #1223,
in production since 2026-10-22). `skill_projects/manifest.py` maps 167
Projects routes. The chat reached 128 of them. 39 were class X (an earlier
count said 38). OP-6a gave the three area routes a tool, OP-6c gave three more, and OP-6b gave the two grant routes a tool, so 31 are class X now.

**The rule.** Every act that a member can do in the Projects app, the chat
can do too. A class C card guards each act that destroys data, writes access
or reaches another person. The card is a brake on a mistake. It is not
authority: the route still checks the member's own access.

**The class X routes, sorted.**

| Group | Routes | OP-6 does |
|---|---|---|
| Areas, now Personal folders | `POST/PATCH/DELETE /projects/my/areas…` | Three tools: `create_area`, `rename_area`, `delete_area`. **BUILT in OP-6a.** Rename and delete take a card |
| Grants | `POST/DELETE /projects/nodes/{id}/grants…` | Two tools, each behind a card. **This reverses D-PM-40** (owner, 2026-10-23). **BUILT in OP-6b** as `grant_access` and `revoke_access` |
| Nudge | `POST /projects/tasks/{id}/nudge` | One tool behind a card, because it reaches a colleague. **BUILT in OP-6c** as `nudge_task` |
| Export | `GET /projects/export/tasks.csv` | One tool. The file comes back as a chat document (S8). **BUILT in OP-6c** as `export_tasks` |
| Attachments | `POST /projects/tasks/{id}/attachments` | One tool that attaches a file the member uploaded to the chat (H-229). **BUILT in OP-6c** as `attach_to_task` |
| Report delivery | recipients and schedule | Four tools: `report_recipients` (a read) and three writes behind a card. **BUILT in OP-6d.** The send switch stays the owner's (§3a rule 3), and no tool reads it or sets it |
| Agent runs | `waiting_agent_requests` (BUILT, OP-6e). FORGE-W4 built the start, the sessions and the stop (`metorite_forge.md` §11.5). The other `PLANNED` tools wait for EA-12e | The chat lists the waiting requests and links each to its task card. It answers none (D-OP-13, OP-6e) |
| Stays X | view state, positions, delta, raw bytes, `/projects/nodes`, `/search/refs`, `/vocabulary` | These are client plumbing or a second door to a read the chat has. There is no act to give |
| Stays X | the import wizard, the Calendar planner routes | The import needs the review grid. The Calendar app owns the planner. Both have a door in their own app |
| Stays X | the six `/my/...` doors of My Tasks (project, batch capture, organize, checklist, purge, lanes), `GET /vocabulary/{kind}/{id}/impact`, `POST /tasks/{id}/agent-delete`, `POST /nodes/{id}/sequences/{name}/reserve` and `POST /reservations/{id}/mark` | The chat gives the same acts through `create_personal_task`, `update_task`, `add_subtasks` and `delete_task`. The impact count belongs to the admin screen. The agent-delete door is for an outside agent (EA3-51, pinned by `test_mcp_edge_coverage.py`). So is the reserve door (SW-27a): an agent reserves a number, and SW-27b gives it the MCP tool. So is the mark door (SW-27c1): the agent of the run marks its number. So is the batch path (`POST /tasks/batch`, MCP-G28b): it is the gateway side of the MCP tool `update_tasks`, and the chat edits many tasks through `bulk_edit`. The release of a session of the Agents map (`POST /agents/sessions/{id}/release`, SW-62 item 4) is a member act in the map dock. SW-62 item 5 gives the chat its tool. The stage times read (`GET /analytics/stage-times`, SF-9) feeds the flow figures of the Agents map only (`software_factory.md` §5.2). The seen mark of an agent run (`POST /agent-runs/{id}/seen`, FORGE-W8) is a member act on the board card. It refuses an agent caller, and the chat has no card to mark (`metorite_forge.md` §11.6a) |

`tests/unit/test_projects_chat_x_pin.py` pins the whole list. It names the 29
routes that stay class X. OP-11 added `GET /projects/my/summary` to the
plumbing group, because `my_work` and `list_tasks` read the same tasks. Its
list of pending OP-6 routes is empty since OP-6d. A second list names a route whose chat tool a later slice builds. PJP-6a (2026-11-08) put `GET /projects/plan/analysis`, the read route of the one plan engine, on it. SP-12 gave that route the chat tool `get_plan` and moved it to class A, so the second list was empty again. Since PKG-14a (2026-11-08) the second list holds `GET` and `PUT` on `/projects/tasks/{task_id}/package-fields`. These routes are the door of the package extension values (`package_host.md` §8.3). PKG-14b gives them a chat tool. Since SF-4d the second list also holds `GET /projects/intake/verdicts` (`software_factory.md` §3.4.1). SF-5b gives it a chat tool. FORGE-10a (2026-12-24) put `GET` and `POST` on `/projects/agent-seats/{connection_id}/lost-jobs` there (`metorite_forge.md` §14.2). FORGE-10b (2026-12-25) gave them the chat tools `stopped_agents` and `restart_agents`. FORGE-4c-1 (2026-12-27) put the two routes of a silent machine there. FORGE-4c-2 (2026-12-28) gave them the chat tools `stopped_agents` and `restart_silent_agent`. WS-39 EM-2 (2026-12-30) put the two POST routes of `/projects/plan` and `GET /projects/nodes/{project_id}/plan` there. EM-5 (task 7177) gives them to the plan card. In all, 56 routes are class X: 46 stay, and 10 wait for a chat tool.

---

## 6. Risks

1. **A personal task leaks to a team view.** The personal root enters the
   tree response. Every team read must still leave it out. Fence: OP-3 adds a
   two-member case to `tests/unit/test_personal_tree.py` and to
   `live_ws39_personal_tree.sql`. R8 applies.
2. **A broken link.** `/tasks` links live in My Day, Reach and WhatsApp
   replies. Fence: OP-4 adds a redirect test for every route that
   `app/tasks` serves.
3. **The page grows.** `app/projects/page.tsx` has 4933 lines. My work must
   not add its views inline. OP-2 mounts the existing My Tasks views as
   components, imported and not copied.
4. **Two stores in the client.** `useTaskStore` and the Projects page state
   both hold tasks. OP-2 keeps `useTaskStore` for My work views. OP-5 decides
   if one client store is worth the cost. It is not a goal of this spec.

---

## 7. Proposed decisions

| Id | Decision | Default |
|---|---|---|
| **D-OP-1** | My Tasks stops being an app. Projects holds it as the My work section. The store of D53 does not change | Accept (owner directive) |
| **D-OP-2** | The personal root shows in Projects as one private space, named "Personal". Areas are its folders. Amended 2026-10-30 (OP-12b): the PERSONAL heading IS the space and the root draws as no row. "Personal" is the display name everywhere, whatever the stored name. Each sidebar count is open tasks. **Amended by the owner, 2026-11-18 (§9d, MW-3):** the display name is "Personal space", and the company tree is "Org spaces" | Accept. Owner, 2026-10-30, verbatim: "I am still confused about the difference between my tasks and the space that shows up as my tasks under a personal rollup [...] Why does that exist in two places?" |
| **D-OP-3** | The name of the section is **My work** | Accept. Other names: "My tasks", "Me" |
| **D-OP-4** | `feature:tasks` gates My work and Personal. `feature:projects` gates the company tree | Accept |
| **D-OP-5** | `/tasks` redirects. The nav entry "My Tasks" leaves `launch_surface.md` §2, so fourteen panes are live (fifteen today, 2026-10-24) | Accept, in OP-4. **Applied 2026-10-25.** **Amended by the owner, 2026-11-18 (§9d, MW-4):** "My tasks" returns to Personal Center as a link into Projects. It opens the same app, and `/tasks` still redirects |
| **D-OP-6** | On a phone, every filter and view control lives in two bottom sheets. The first task row shows in the top third | Accept |
| **D-OP-7** | The desktop takes the sheets as popovers, the active-filter row, the hidden zero counts and the load row at the end. It keeps the columns and the hover actions | Accept |
| **D-OP-9** | Every act of the Projects app is reachable from the chat. A class C card guards each act that destroys data, writes access or reaches a person. Reverses D-PM-40 | Owner directive, 2026-10-23 (§5a) |
| **D-OP-10** | A delete shows the task's subtasks as a tree and lets the member mark each one: keep or delete. Every subtask is kept by default. A kept subtask under a deleted one moves up to its nearest kept ancestor. A delete never removes a subtask that the caller cannot see: it stays, and it moves up too (§9 OP-7, "The rule of the core"). One transaction, with one tombstone for each deleted row. The same choice is in the app, the chat card and the MCP tool. It amends D-PM-38 B10, which only promoted | Owner directive, 2026-10-23 (§9 OP-7) |
| **D-OP-11** | A project's access grants are written by its lead and by a member who may manage Projects settings (`can_manage_settings`), and by nobody else. The rule is the same in the app, the chat and MCP. **The lead is that authority, so a write to `lead` is a grant write.** A change of `lead` on a project needs the grant authority on that project: a lead of it or of an ancestor, or a settings admin. A new project that names a lead needs the grant authority on its parent. One exception: a member who creates a new root may name themself its lead, because a member may lead the space they create | Owner, 2026-10-23, in chat ("Lead + admins"). The lead write: supervisor decision, OP-8 fix round 1, 2026-10-23 |
| **D-OP-12** | A task, a project or a sub-project is deleted by the member who created it, by the lead of its project, or by a member who may manage Projects settings. A member who only sees it cannot delete it. The rule is the same in the app, the chat and MCP | Owner, 2026-10-23, verbatim: "Any person who has created a task or a project, even if they're not an admin or a project lead, should be able to delete the task [...] or project or sub project that they themselves have added." |
| **D-OP-14** | A move changes who sees a row, so a view of the row is not enough to move it. A re-parent of a project needs the grant authority of D-OP-11 on the moved project. A move of a task to another project needs the delete authority of D-OP-12 on the task where it is now. A reorder under the same parent, and a status move inside one project, need only a view. The 403 names who may move it. A subtask that a move carries follows the check on the task the member names, as a delete does | Supervisor decision, OP-8 fix round 1, 2026-10-23. Review finding: a member who leads a space of their own could move another member's project or task into it, and then delete it |
| **D-OP-13** | An agent's archive or delete request is answered only on the card of the task in Metorite (EA3-40 stands). The chat may list the waiting requests and link to each card. It never answers one | Owner, 2026-10-23, in chat ("Keep it on the task card") |
| **D-OP-15** | A task in a member's personal space is shown to that member only. A member who may read every project (`data:org:read`) does not read it, in the app, the chat, search, reports or an outside agent. A Projects admin does not read it either. The owner's own reads do not change. A grant on a personal node shows it to nobody but the owner, so a stray `org`, `group:` or email grant written before OP-6b is inert. Three exceptions are accepted. (a) The assignee arm: a task that a member explicitly handed to another member (D63, H-304) shows to that assignee. `assert_assignable_here` refuses a new assignment into another member's personal tree. (b) `people/core.py compute_load` counts the open tasks assigned to a person, their own personal tasks too, as a number with no title. (c) `projects/vocabulary.py` counts the tasks that use each tag, field and type on the admin vocabulary page, org-wide and personal tasks too, as a number with no title | Owner, 2026-10-24, in chat ("go ahead with your recommendation"). The grant arm and the three exceptions: supervisor decision, OP-9 fix round 1, 2026-10-24 |
| **D-OP-16** | A folder can become a project, and only in that direction. `POST /projects/nodes/{id}/convert` changes the kind in one transaction. The projects inside become subprojects, because the code derives a level from the kind and the place. The grammar decides through `assert_node_grammar`: a child project with subprojects of its own is too deep, and the 422 names it. The grant authority of D-OP-11 applies, and the owner of a personal tree may convert their own folder. The grants, the lead, the name, the place and `personal_owner` do not change | Owner, 2026-10-24, in chat ("please allow the conversion of a folder into a project"). The shape: supervisor decision, OP-10, 2026-10-24 |
| **D-OP-8** | The phone tab bar of Projects is Menu, My work, Capture, Search, Ask | Accept |
| **D-OP-17** | On desktop and tablet, the six canvases and the saved views are one tab row under the title bar. The View popover becomes Display, and it holds only the settings of the canvas on screen. It amends D-OP-7 for the View sheet. The phone keeps the sheet of §5.2, with a vertical list in place of the sideways strip (OP-12 to OP-14) | Proposed by the agent from the owner's report of 2026-10-27. **Proposed, built in OP-12 (2026-11-08), owner preview pending.** The owner's preview decides it, and the owner may overrule it |
| **D-OP-18** | **A project has members and project admins.** A member is named by an email or a `group:` grant, on the project or above it. A member does all the work in it: any task, with delete and move, and its status columns and templates. A project admin also adds people, sets roles, chooses who can see the project, and archives or deletes it. The creator is the first project admin. The sidebar shows my projects, and an open project shows in "Browse projects" with Join. **It amends D-OP-11** (project admins write grants), **D-OP-12** (any member deletes a task) and **D-OP-14** (the move follows the new delete). It also ends the admin-only status set and the `org` grant of a new space. Dark behind `PROJECT_MEMBERS_ORGS` (§9g) | Owner, 2026-12-23, in chat, on task 6503. Verbatim: "if somebody is added to a particular project, then they should have full permission to be able to make changes to the statuses and tasks of that project". The four answers: "Browse and Join", "All work, incl. delete", "Project admins", "Auto-add, switch at once" |

---

## 8. The owner's answers (2026-10-23)

The owner accepted every default in chat on 2026-10-23: "go ahead with your
recommendations for all the open questions". So D-OP-1 to D-OP-8 are
**ACCEPTED**.

1. **The name** is **My work**.
2. **The landing view.** Projects opens on My work → Today. A deep link to a
   space still opens that space.
3. **The nav.** "My Tasks" leaves the left nav when the OP-4 flag goes on.
   `/tasks` redirects from that release.
4. **Sharing.** A member cannot share a Personal folder. "Move to a project"
   makes a company project, and that is the way to share.

---

## 8a. The board of the project "Projects/Tasks App" (2026-10-23)

The Metorite project "Projects/Tasks App" held 41 tasks on 2026-10-23. Each
open task was checked against the code and the git history.

**New tasks for this spec.** #295 OP-1, #296 OP-2, #297 OP-3, #298 OP-4,
#299 OP-5, and #300 EA-6h (`external_agent_access.md`).

**Folded into a slice.**

| Task | Slice | Why |
|---|---|---|
| #20 sideways scroll | OP-1 | The phone gets status tabs. The desktop keeps the scrollbar |
| #151 compact My Task Inbox | OP-2 | The Inbox is built again in My work |
| #175 waiting-on state | OP-2 | "Waiting for" becomes a My work view |
| #132 full name on hover | OP-2 | OP-2 changes the same sidebar |
| #8 phone Menu button | OP-4 | OP-4 rebuilds the phone tab bar |

**Closed as built** (moved to Done, with the evidence).

| Task | Evidence |
|---|---|
| #264 Archive view in the sidebar | `ProjectTree.tsx:558-580`, #1218 |
| #263 Archived projects hidden by default | `splitArchived` puts them in a closed fold |
| #262 Delete a project from the chat with approval | `skill_projects/guarded.py:287`, a guarded card |
| #169 Auto-link a task named in text | `routes/projects/text_links.py` |
| #165 Auto-link GitHub refs | `routes/projects/github_autolink.py`, #1142 |
| #164 GitHub refs on a task | `pm_task_refs`, `routes/projects/refs.py` |
| #154 Paste an image into a field | `useInlineUploads.ts` |
| #126, #125 One title bar per app | `AppTopBar.tsx`, #473, #725, #826 |
| #13 Add Task button | `QuickAdd.tsx`, `CardInput.tsx` |
| #5 Notification engine | `NotificationBell.tsx`, `routes/projects/notifications.py` |
| #153 Paused project's tasks | `project_management_app.md` D-PM-32: the state is derived |

**Built, still open on the board.** The session's permission check refused
the status change of #155 (paste artifacts onto a task, `useInlineUploads.ts`),
#15 (edit the title in the panel, `TaskPanel.tsx:264`) and #43 (delegate to an
agent, `DelegateDialog.tsx`, #1045). The owner moves them to Done.

**Leaves the board.** #129 (rename to "My Task Inbox") names a surface that
D73 and this spec retire. An archive request waits for the owner's approval
on the task.

**Stays open, not part of WS-64.** #168, #166, #128, #50, #49, #48, #47, #46,
#45, #44, #19, #18, #14, #11 and #7. Each is a real gap or a bug that needs a
browser check.

---

## 9. Slices

Each slice ships dark behind `NEXT_PUBLIC_PROJECTS_MY_WORK`, default off,
except OP-1. OP-1 is a layout change of a live app, and it ships behind
`NEXT_PUBLIC_PROJECTS_COMPACT_CHROME`, default off.

### OP-1 — the phone chrome · AGENT-SAFE

**Status.** BUILT DARK, 2026-10-23. Done-when 2, 3 and 4 and the structure half of 1 pass in `compactChrome.test.ts`. Done-when 1 passes: `e2e/projects-compact-chrome.spec.ts` gave 2 passed, and the first row sits at y = 164 with the flag on (y = 421 with it off). Done-when 5 passes: a visual review at 390, 768 and 1280 px in light mode, compact density and a changed accent found no P0 or P1. Follow-ups: a laned board on a phone has no status tabs, and the View sheet lists Overview and Timeline on a phone.

**Scope.** §5.2 items 1 to 8 for the Projects company views, and the desktop
changes of §5.3. No change to the tab bar (that is OP-4).

**Flag.** `app/projects/lib/compactChrome.ts` reads the literal
`process.env.NEXT_PUBLIC_PROJECTS_COMPACT_CHROME`, in the idiom of
`importFlow.ts:22-28`. Add the flag to `publicFlags.test.ts`.

**Files.** `app/projects/components/FilterBar.tsx` (split into the tool row,
`FilterSheet` and `ViewSheet`), `AgentWorkStrip.tsx`, `MoreTasksBar.tsx`,
`TaskBoard.tsx` (status tabs on a phone), `TaskCardActions.tsx`.

**Done when.**
1. At 390 × 844 with the flag on, the top of the first task row is at
   y ≤ 281 (one third), with no filter on. Fence: a new
   `e2e/projects-compact-chrome.spec.ts` that sets the viewport to
   390 × 844. The flag is inlined at build time, so the e2e server starts with
   `NEXT_PUBLIC_PROJECTS_COMPACT_CHROME=1`. A vitest test also asserts the
   structure: one tool row, and the other controls in the sheets.
2. With two filters on, both show as chips with ✕, and the Filters button
   reads "Filters 2". Fence: a vitest test of the tool row.
3. A count of zero never shows in the agent strip. Fence: vitest.
4. Every control of today's `FilterBar` is reachable in a sheet or a popover.
   Fence: a vitest test that lists the controls by role and name.
5. The visual-review skill passes in light mode, compact density and a
   changed accent, at 390, 768 and 1280 px.

### OP-2 — My work in the Projects sidebar · MEDIUM · AGENT-SAFE

Re-audited 2026-10-24 against `main` (after OP-1, OP-6 to OP-9 and task #304).
The four gaps that audit found are closed here.

**Scope.** The My work section of §4.1, dark behind
`NEXT_PUBLIC_PROJECTS_MY_WORK`.

1. **The flag.** A new `app/projects/lib/myWork.ts` exports
   `myWorkEnabled(env?)`. It reads the literal
   `process.env.NEXT_PUBLIC_PROJECTS_MY_WORK` in the idiom of
   `compactChrome.ts`. Add the flag to `src/lib/publicFlags.test.ts`.
2. **The view keys.** `ProjectAppId` in `projectApps.ts` gains `my-inbox`,
   `my-today`, `my-next`, `my-waiting`, `my-someday` and `my-done`.
   `projectAppSections()` returns a "My work" section with those six items
   only when the flag is on, as it does for `chatEnabled`. A deep link
   `?app=my-today` (and each other key) opens the view through
   `resolveAppLink`. `?task=<id>` still opens the task panel over any view.
3. **Today.** Today is a client rule over the hydrated lens, because no
   server filter exists. A task is in Today when it is open, its disposition
   is Next (stated, or derived by D53), it is not deferred past today, and
   its `due_at` or `start_date` is on or before the member's today. "Today"
   is the date of `GET /projects/my/today` in the member's zone. Overdue
   tasks are in Today. Put the rule in one pure function in
   `app/tasks/lib/` with a vitest test, so My Tasks can use it too.
4. **The mount.** A new `MyWorkHost` component mounts, once, the hosts that
   `app/tasks/page.tsx` owns today: the hydrate call, QuickCapture,
   ClarifyModal, UndoToast, PromoteHost, StagePromptHost and
   DeleteConfirmModal. `useTaskStore.hydrate()` runs only when a My work view
   opens. Each view (`InboxView`, `EngageView`, `ItemList`,
   `WaitingForView`) is imported by path from `app/tasks/components`. Nothing
   imports `app/tasks/page.tsx`.
5. **The landing view (§8 answer 2).** With the flag on, `/projects` with no
   `?project=`, `?task=` or `?app=` opens `my-today`. This must win over the
   effect that selects `visibleRoots[0]` today (`page.tsx`, the
   `selected` effect). The links `?assignee=` (the People "Assign work"
   link) and `?center=` also win over the landing.
6. **The gate.** D-OP-4 is scoped out. The one seat (`core`) holds both
   `feature:tasks` and `feature:projects`, and `access.ts` maps `/projects`
   to `feature:projects`. A member with only `feature:tasks` keeps `/tasks`
   until OP-4. If the seat ever splits, a gate spec comes first.

**Done when.**
1. With the flag on, the section shows the six entries, and each count
   equals the count that `/tasks` shows for the same member. Fence: vitest
   on the section and the Today rule, and
   `e2e/projects-my-work.spec.ts` that compares the counts.
2. `?app=my-today` and each other key open their view. `/projects` with
   nothing opens Today. With the flag off, `/projects` behaves exactly as
   before. Fence: vitest on `resolveAppLink` and the landing rule.
3. No NEW file under `app/projects` has the basename of a file in
   `app/tasks/components`, and nothing imports `app/tasks/page.tsx`. Fence:
   a source test. No new basename clash: two existed before OP-2
   (`AssistantRail.tsx` and `TaskBoard.tsx`), and the test pins them by full
   path.
4. The visual review at 390 and 1280 px, in light mode, compact density and
   a changed accent, with the flag on.

**Verify.** In `workbench/control_plane`: `npx tsc --noEmit`,
`npx vitest run src/app/projects src/app/tasks src/lib/nav.test.ts
src/lib/publicFlags.test.ts`, then
`NEXT_PUBLIC_PROJECTS_MY_WORK=1 npx playwright test e2e/projects-my-work.spec.ts`.

**Status: BUILT 2026-10-24** (branch `ws64-op2-my-work-mt-7cb37509`, task
#296), dark behind `NEXT_PUBLIC_PROJECTS_MY_WORK`, with fix round 1: Today has
its own title and empty state, My work gives the store view back on exit, it
claims its own undo scope, `?assignee=` and `?center=` win over the landing,
Today reads instants in the member's zone and reloads the date on return, and
the basename allowlist is pinned by full path. Fix round 2: the count e2e
reads only settled counts, and a My work view shows its name once, because
`ItemList` and `InboxView` take an `embedded` prop. One source,
`tasks/lib/viewTitles.ts`, names the six views for `/tasks` and for My work.
§4.3 is NOT met by OP-2. A row
click in a My work view still opens `TaskFocusModal`. OP-2b met it (below).

### OP-2b — the task panel in My work · MEDIUM · AGENT-SAFE

Builds after OP-2, dark behind the same flag. It meets §4.3.

**Scope.** A row click in a My work view opens the Projects `TaskPanel.tsx`
with the overlay strip of S6e (disposition, context, energy, estimate,
defer), and not `TaskFocusModal`.

**Done when.** A vitest test on the open rule passes, and an e2e spec opens
`TaskPanel` from a My work row.

**Status: BUILT 2026-10-24** (branch `ws64-op2b-taskpanel`), dark behind the
same flag. `MyWorkHost` mounts no `TaskFocusModal`. It takes an `onOpenTask`
prop. It calls the prop through `openFromFocus` (`lib/myWork.ts`) when the
store raises `focusedItemId`. A row click, Enter and the undo toast all open
the Projects panel. `/tasks` keeps its modal.

The panel opens over the My work view and does not leave it. `TaskPanel` takes
`myWork` and draws `MyWorkStrip` above the fields. The strip holds disposition,
context, energy and defer. The shared body keeps the estimate (D77).
`ItemDetail.tsx` exports `PlanningRows`, and both apps use it.

A change in the panel goes back into the task store with `refreshItem`.
Fences: `lib/myWorkPanel.test.ts`, and the e2e case in
`e2e/projects-my-work.spec.ts`. Gap: in a company view the strip shows only
when the task store holds the task. The store loads in My work, and a `/tasks`
visit loads it too.

Fix round 1 (2026-10-24). The strip and the badge need the flag
(`showMyWorkStrip`, `pickMine`), and a company view keeps the server read. A
chat task card on `/projects` opens the panel through `?task=` and never raises
the store focus (`chatTaskTarget`). `MyWorkHost` takes only a focus raised
inside its own subtree (`watchInsideFocus`). `stay` is an argument of
`openTaskById`. A status that the strip moves is read again into the panel
(`statusDrifted`). The fence file ran no test before, because vitest includes
only `*.test.ts`, so it is now `lib/myWorkPanel.test.ts`.

### OP-3 — the Personal space · AGENT-SAFE · R8

**Scope.** `GET /projects/tree` returns the caller's own personal root and its
Areas as a space, marked `personal: true`. No other member's root returns.
The sidebar draws it with a lock. The Areas routes stay as they are.

**How (re-audited 2026-10-24).** Do not change `_visible_projects`
(`tree.py`): `GET /nodes`, the chat and the agent reads call it, and it must
keep leaving personal nodes out. `get_tree` adds a separate read of the
caller's own tree only: `lower(personal_owner) = :vis_email`. It never uses
`vis.project_clause`, so a `data:org:read` holder and a Projects admin get
nothing. Since task #304 every node of the tree is stamped, so one query
returns the root, its Areas and every deeper node. OP-3 nests the whole
tree, not only the Areas, and that closes the gap below.

The response keeps `rows` as it is and adds a separate `personal` key with
the caller's tree, so an old client sees no change (R6). Task counts come
from the existing progress query. A personal node offers no "New space", no
share or grant action and no move out of the tree. The sidebar draw is a
second step, after OP-2 lands, because both edit the Projects page and nav.

**Done when.**
1. Member A sees their personal root and a node two levels under it.
   B with `data:org:read`, B as a Projects admin, and C with a stray `org`,
   `group:` or email grant see none of it, in `/tree`, `/nodes` and
   `/nodes/{id}`. Fence: R8 in `tests/unit/test_personal_tree.py` and
   `test_personal_privacy_r8.py`, red first under a named mutation (drop the
   `lower(personal_owner) = :vis_email` line).
2. A move of the personal space, or of a folder in it, under a team node
   fails. Fence: the existing `assert_move_keeps_privacy` test, with the new
   shape.

**Status: the server half is BUILT 2026-10-24** (task #297). `GET /projects/tree`
adds a `personal` key with the caller's own tree, nested at every depth, with
the same counts. Each personal node carries `personal: true` and
`can_write_grants` false. `rows` does not change (R6). An agent without
`include_personal` gets an empty list (D-EA-4). Fence: `TestThePersonalSpace`
in `test_personal_privacy_r8.py`, and `test_personal_owner_stamp.py` (R8). The
sidebar draw waits on OP-2. A team node under the caller's root (the stop rule
of 297) stays in `rows`, and the sidebar must draw it there.

**Status: the sidebar half is BUILT 2026-10-24** (task #297), dark behind
`NEXT_PUBLIC_PROJECTS_MY_WORK`. `ProjectNav` draws "Personal" with a lock
between My work and Spaces, from `personal`, with the same row and counts. The
section has no "+" and no drag. A personal node opens like any project, because
the page looks nodes up in `lookupRoots` (`lib/personalTree.ts`). The row menu
(`projectMenu.ts`) offers the personal root no Move and no Archive. A personal
Area keeps Move, and `MoveDialog` shows it the personal tree alone, with no
"Top level" row. Delete follows `can_delete`. The menu has no share item. A
team node under the root stays in Spaces. Fence: `personalTree.test.ts`, and
the e2e case in `e2e/projects-my-work.spec.ts` (passed 2026-10-24 in a browser, 5 of 5). The phone Projects-tab sheet
reuses `ProjectNav`, so it carries the section.

Fix round 1 (2026-10-24). An archived personal Area leaves the live Personal
tree. It waits in an "Archived" fold inside the Personal section, apart from
the team fold (`splitPersonal`). The Move tasks card offers the team tree for
team tasks and the personal tree for personal tasks. A mixed selection gets no
destination and a sentence (`moveDestinationRoots`). The shared vocabulary
anchors on the first team space (`firstTeamSpaceId`). The e2e mock now puts the
kept team node in `rows` as a root. Fence: `personalTree.test.ts`.

**Verify.** `bash scripts/dev_db.sh`, `eval "$(bash scripts/dev_db.sh --export)"`,
then `uv run pytest tests/unit/test_personal_tree.py
tests/unit/test_personal_owner_stamp.py tests/unit/test_personal_privacy_r8.py`.
A new R8 suite carries `pytestmark = _DB_GATE`.

**A precondition, BUILT 2026-10-24 (task #304).** Each node of a private tree
carries `personal_owner`, at every depth. `POST /projects/nodes` under a
personal parent now stamps the child with the tree owner and the owner grant.
Only the tree owner may file a node there, and anyone else gets 404. Migration
297 stamps the children that the old route wrote without the owner.
Fence: `tests/unit/test_personal_owner_stamp.py` (R8).

Before this, such a child showed in each org reader's tree. An agent with
`include_personal=false` could read it. A move could take it to a team space.

**Fix round 1 of task #304, the migration.** Migration 297 does not stamp an
unstamped node that carries a grant to a subject other than the tree owner.
That node is team work, and the walk stops there. The old move check read
only the direct parent, so a team root could sit under an unstamped personal
child. 297 keeps that team node and its subtree as they are. A NOTICE names
them in the deploy log.

**Fix round 1 of task #304, the move guard.** The guard now walks up from the
new parent. A team node cannot move under any node of a private tree. A node
with its own `personal_owner` cannot leave. A team node that 297 left under a
private tree can move out to a team space.

**Fix round 2 of task #304, one walk.** `core.personal_tree_owner` is the
one walk of a private tree, with the stop rule of 297. The nearest stamped
ancestor names the owner. A team node between them makes the answer "team".
The stamp of `create_node`, the move guard and the grant writes all call it.
So the team of a node that 297 kept files, moves and shares work under it.

**A known gap until OP-3.** After 297, a node two levels under a personal root
is not in `/projects/tree`. Its URL and My Tasks still reach it. OP-3 shows
the Personal space, and that closes the gap.

### OP-4 — capture, the tab bar, and the redirect · MEDIUM · OWNER-GATE for the nav

**Status: DONE 2026-10-25. The owner flip is applied (D-OP-5).** The "My Tasks" pane (`/tasks`) is `preview` in `nav.ts`. Fourteen panes are live (`launch_surface.md` §2).

The owner said on 2026-10-25, "go ahead and turn on all the flags". The build switches `NEXT_PUBLIC_PROJECTS_MY_WORK=1` and `NEXT_PUBLIC_PROJECTS_COMPACT_CHROME=1` are set in `.env.local` on the production and staging boxes. They apply at the next build. Task #298 built the slice on 2026-10-24 (branch `ws64-op4-tabbar-redirect-mt-b20534fd`).

The pane is `preview` whatever the switch says. Each consumer of the live pane list follows it:

- The "New task" job belongs to Projects (`/projects?do=capture`).
- The due-task count shows on the Projects row (`NEEDS_APP_HREF`).
- The assistant keeps the page when a member asks from `/tasks` (`ALSO_SERVES`).
- The `/tasks` route and the `feature:tasks` grant stay, and Calendar keeps the same grant.
- A preset pin for `/tasks` draws nothing and breaks nothing.

Done: the tab bar (`phoneTabs.ts`), the page listeners for `projects-mywork` and
`projects-capture`, the `?do=capture` read once, the client redirect in
`app/tasks/page.tsx` (`tasksRedirectTarget`), and the repointed links
(`email/page.tsx`, `TaskCaptureModal.tsx`, `TaskToolCards.tsx`, `commands.ts`,
`centers.ts`, `runActivity.ts`). Done by the flip on 2026-10-25: the `nav.ts` entry, `nav.test.ts` and
`launch_surface.md` §2. Two points the build settled. The shell draws the first
tab of every bar, "Menu", and it keeps opening the global drawer on `/projects`.
The Projects branch draws My work, Capture and Search, and My work opens the
Projects sheet. Capture
opens the Inbox and sets the store's capture flag, so no second capture host
exists. `shell/search.py` keeps its `/tasks` scope key, because it is a scope
token and not a link. Any other `?do=` (the `open-chat` job) stays on `/tasks`.
MOB-10 (§9b.4, 2026-11-07) removed `projects-mywork`. The Projects tab sends
`projects-tree`, and the registry `lib/shell/phoneBar.ts` draws the bar.

**Scope.** Builds after OP-2, dark behind the same flag.

1. **The phone tab bar** (`components/AppShell.tsx`, the `isProjectsPage`
   branch). With the flag on it reads Menu, My work, Capture, Search, Ask.
   Menu keeps opening the global drawer (supervisor decision 2026-10-25). My
   work fires a new `projects-mywork`, which opens the Projects sheet. Capture fires a new `projects-capture`, which opens the
   quick capture of `MyWorkHost`. Ask keeps the D99 `data-ask-tab`. With the
   flag off the bar is exactly as before.
2. **The redirect.** `/tasks` is one route with a query and fragment
   grammar. With the flag on it redirects on the client:

   | From | To |
   |---|---|
   | `/tasks` | `/projects?app=my-today` |
   | `/tasks#today` | `/projects?app=my-today` |
   | `/tasks?do=capture` | `/projects?app=my-inbox` with capture open |
   | `/tasks?task=<id>` or `?item=<id>` | `/projects?task=<id>` |

   Do not use `next.config` redirects. Repoint the in-app links that name
   `/tasks` when the flag is on: `email/page.tsx`, `TaskCaptureModal.tsx`,
   `TaskToolCards.tsx`, `projects/lib/commands.ts` (key "t"), `centers.ts`,
   `runActivity.ts` (`CHAT_IN_APP`) and `shell/search.py`. `access.ts` keeps
   its `/tasks` row.
3. **The e2e specs** that open `/tasks` (shell bar, presets, row counts,
   My Day and others) run with the flag off and stay green.

**Gate.** Building it is AGENT-SAFE, dark. Taking "My Tasks" out of the nav
changes the live surface for every org, so the flip is the owner's. The flip
PR, not the dark PR, sets the flag in the build, marks the `nav.ts` entry
`preview` and takes `nav.test.ts` and `launch_surface.md` §2 from FIFTEEN
live panes to FOURTEEN. A flag-dependent nav entry would fail `nav.test.ts`,
so these edits cannot ship dark.

**Done when.**
1. A vitest test covers each row of the redirect table.
2. With the flag on, at 390 and 1280 px: the tab bar reads Menu, My work,
   Capture, Search, Ask. A capture writes to the Inbox.
   `/tasks?do=capture` lands on capture. Fence: Playwright.
3. In the flip PR only: `nav.test.ts` and `launch_surface.md` §2 agree on
   fourteen live panes.

### OP-6 — every act from the chat · AGENT-SAFE · split into OP-6a to OP-6e

The spec-auditor split OP-6 on 2026-10-23, because one slice cannot hold a
HIGH grant change, a file upload and a report schedule. **Scope.** §5a. New
tools in `skill_projects` for each row that leaves class X. Each moves its
route from class X to class B or C in `manifest.py`.
`test_projects_chat_coverage.py` stays the fence, and
`test_projects_chat_x_pin.py` pins the routes that stay X.

**Done when, for the whole of OP-6.**
1. Only the routes in the three "Stays X" rows of §5a are class X. Fence:
   `test_projects_chat_x_pin.py`, when `PENDING_OP6` is empty.
2. Each new class C tool shows a card before the request, and a declined
   card writes nothing. Fence: `test_projects_agent_writes.py`.
3. A grant write from the chat succeeds only where the member could write the
   grant in the app. Fence: an R8 test with two members.
4. The chat eval `evals/projects_ops/` gains one case for each new tool.

#### OP-6a — the member's areas, and the pin · MEDIUM · AGENT-SAFE

**Status: BUILT 2026-10-23 on branch `ws64-op6a-chat-areas-mt-e22721d2`, not yet merged.**
Three tools in `skill_projects`. `create_area` (class B) is in `inbox.py`.
`rename_area` and `delete_area` (class C) are in `guarded.py`. A name resolves
among the member's own live areas only. Two near-equal names ("Home" and
"home!") are a question to the member, never a guess.

The delete card says what the route does. An area with no task at all is
deleted for good. An area with any task, open or done, is archived and its
tasks stay. The card shows the open count, and the receipt says which one
happened. The card is not authority. `_load_my_area` in
`routes/projects/personal.py` finds an area by its owner, so another member's
area is not found.

Fences: the three tools in `test_projects_agent_writes.py`, then
`test_projects_area_tools_r8.py` (R8, two members) and
`test_projects_chat_x_pin.py`. The cases PO-12 to PO-14 in
`evals/projects_ops/` run the tools end to end.

⚠️ The auditor wrote "class B, no card" for `create_area`. The fence
`test_every_class_b_tool_awaits_the_one_confirm_door` holds that every class B
tool shows one card. So `create_area` shows a short card with the name. A tool
with no card is a new class, and the owner must decide on it.

#### OP-6b — grants from the chat · HIGH · after OP-8

**Status: BUILT 2026-10-24 on branch `ws64-op6b-chat-grants-mt-e22721d2`, with fix round 1. Not yet merged.**

Two tools for `POST/DELETE /projects/nodes/{id}/grants…`, each behind a class
C card. **This reverses D-PM-40.** OP-8 first puts D-OP-11 on the two routes,
so the chat can write a grant only where the member may write it in the app.
Invert the D-PM-40 sentence in `agent-projects/instructions.md` and its pin in
`test_projects_agent_grants.py`.

**As built (2026-10-24).**
- `grant_access(project_id, subject)` and `revoke_access(project_id, grant)`
  are class C in `guarded.py`. One subject or one grant goes on each card.
  `revoke_access` takes a `grant_id` or the subject of the grant.
  `project_access` now lists each grant with its `grant_id` and in plain words.
- The subject goes through `acb_auth.permissions.normalize_grant_subject`, the
  one grammar of D12, which the route also calls. The grammar is `org`,
  `group:<slug>` or one email address. The tool refuses a subject outside it
  before any request.
- `GET /projects/nodes/{id}` carries `can_write_grants`, and `grant_refusal`
  where it is false. Both come from `authority.attach_can_write_grants`, which
  calls `may_write_grant`. The tool refuses before the card where the flag is
  false, and quotes the 403 sentence. The route still decides.
- The card names the project path and the subject in plain words, such as
  "everyone in the organization". It gives no count of people, because no
  cheap read counts them. It says that access widens or narrows.
- Fences: `test_projects_grant_tools.py` (hermetic),
  `test_projects_grant_tools_r8.py` (R8: lead, admin, viewer, creator who is not
  a lead, and a member outside the grant), `test_projects_chat_x_pin.py` and
  eval cases PO-18 to PO-20.

**Fix round 1 (2026-10-24, adversarial review).**
- **A personal tree.** No grant on a node of a personal tree changes by a
  grant route, for anyone. That includes the owner and a Projects admin
  (D-OP-2, §8 Q4). `authority.grant_write_refusal` is the one answer for both
  routes and for `can_write_grants`. It walks up the tree, so a node under a
  personal root without `personal_owner` is personal too. The 403 says
  "Access to a personal space cannot be changed. Move the work to a team
  project to share it." The bootstraps of the tree (`personal._grant_owner`
  and `item_lens`) write the owner's grant directly, and they still work.
- **The last grant.** `GET /projects/nodes/{id}/grants` marks each grant
  `yours` and gives `you_see_all`. On a top project, the revoke card first
  warns "This is the last grant". It warns "You will lose sight of this
  project" when the member has no other way in. A sub-project stays in sight of each member
  who sees its parent. The instructions tell the model to grant the new
  audience before it revokes the old one.
- **A group that does not exist.** `POST /projects/nodes/{id}/grants` answers
  422 for a `group:<slug>` that the organization does not have, and the
  sentence lists the groups. The same list comes in `groups` on
  `GET /projects/nodes/{id}/grants`, so the chat refuses before its card.
  Both read `core.org_groups`, one statement. A revoke of a grant to a
  deleted group still works, so a stale grant can go.
- Fences: four new R8 cases in `test_projects_grant_tools_r8.py` and three
  hermetic cases in `test_projects_grant_tools.py`, each red under a named
  mutation (R6 to R9, G4 to G6).

#### OP-6c — nudge, export, attach · MEDIUM · BUILT 2026-10-23

1. **Nudge.** One tool behind a class C card, because it reaches a colleague.
   It sends an in-app notification only, and it never loops.
2. **Export.** One tool. The file comes back as a chat document through the
   safe write of `acb_skills/documents.py`. The route answers 422 above
   `MAX_EXPORT_ROWS`, and the tool says that in words.
3. **Attach.** One tool that attaches a file the member uploaded to the chat.
   The bytes come through `read_attachment` in `acb_skills/attachment_tools.py`.
   A task that others share takes a card.

**As built (2026-10-23).**
- `nudge_task` is class C in `guarded.py`. It reads the member's own overlay of
  the task (`GET /projects/my/tasks/{id}`) and names the person who is waited
  on. It refuses a task that is done, that nobody is waited on for, or that is
  held by an agent, in the words of the route, before any card. The route
  writes one in-app `pm_notifications` row and no mail. One call is one nudge.
  The old `_NUDGE_REASON` is gone, because D-OP-9 answers it.
- `export_tasks` is class A in `views.py`. It takes the filters of
  `list_tasks` and `shown_fields`, and an empty `shown_fields` asks for eight
  usual columns. The CSV is saved through `documents.save_outputs`, the safe
  write of H-236, with a file card. A 422 above `MAX_EXPORT_ROWS` comes back
  with the count, the limit and a next step.
- `attach_to_task` is class C in `guarded.py`. The bytes come through the new
  `read_attachment_bytes` of `attachment_tools.py`, which shares the thread
  folder, the safe opener and the history check of `read_attachment` and parses
  nothing. The tool refuses an empty file, a blocked type and a file over the
  10 MB budget of the task before the card. `client.post_file` sends the
  multipart body. `UI_PLANNED` is empty, and `attachmentsApi.upload` and
  `export.exportPath` are in `UI_ACTIONS`.
- Fences: `test_projects_nudge_attach_tools.py`, `test_projects_nudge_attach_r8.py`,
  `test_projects_chat_x_pin.py` and eval cases PO-15 to PO-17.

#### OP-6d — report recipients and schedule · HIGH-adjacent · BUILT 2026-10-24

Tools for the four recipient and schedule routes, each behind a class C card.
They never touch `PROJECT_REPORT_EMAIL_ENABLED`, which stays the owner's
(§3a rule 3). A recipient is a person outside the chat, so the card names the
address.

**What was built.**

- `report_recipients` is class A in `reads.py`. It lists each address with the
  directory name, the schedule, and a line that says the member may not change
  the list where `can_edit` is false.
- `add_report_recipient`, `remove_report_recipient` and `set_report_schedule`
  are class C in `guarded.py`, one card each. The add card names the address,
  the name, the report and its schedule. The schedule card names the report,
  "every week" and the people on the list. A tool refuses before its card where
  `GET /projects/reports/{id}` says `can_edit` false, in the words of
  `reports.CHANGE_REFUSED`. That flag existed (WS-27bn R5d), so no gateway
  change was needed. The route still decides, and its 403 and 422 come back as
  text (the author or an admin, and a known directory member only).
- The tools read the report and the list before the card, so a person already on
  the list, a stranger, a schedule already in the state asked, and a schedule with
  nobody on the list each get one sentence and no card.
- **Delivery.** No read of the deployment switch exists before the write, so
  every card says "Delivery may be switched off". The schedule receipt reads
  `delivery_armed_on_this_deployment`, which the schedule route answers and the
  Reports app shows. It says "Reports are not emailed yet: delivery is switched
  off." when that field is false. No file of the skill, the agent or its
  instructions names the switch.
- Fences: `test_projects_report_delivery_tools.py` (the unit half and the grep
  fence on the switch), `test_projects_report_delivery_r8.py` (the real routes,
  with the SMTP door shut), `test_projects_chat_x_pin.py` (the four routes left
  class X, and `PENDING_OP6` is empty), and eval cases PO-21 to PO-25.

#### OP-6e — agent runs in the chat · MEDIUM · BUILT 2026-10-24

**Built.** `waiting_agent_requests` is a class A read over `GET /projects/agent-runs`
with `status=awaiting`. Each row has the task number and title, the agent, the
request in plain words, its age and the link `/projects?task=<id>`. Text that
an agent wrote is fenced as data. `POST …/archive-approval` is class X with a
reason that cites D-OP-13 and EA3-40, and `test_projects_agent_requests_tools.py`
fails if a tool of the skill names an answer route. `agent_summary` and the
post, finish and claim tools stay `PLANNED` for EA-12e. FORGE-W4 built the start
(`metorite_forge.md` §11.5).

D-OP-13. The chat lists the waiting agent requests of the member, and each
row links to its task card. No chat tool answers a request, and
`approve_task_archive` stays out of the chat. The other parity tools of
`PLANNED` go to EA-12e.

### OP-8 — who may delete and who may write a grant · HIGH · AGENT-SAFE

**Scope.** D-OP-11 and D-OP-12 on the server. One helper in
`routes/projects/`, for example `may_delete(db, user, row)` and
`may_write_grant(db, user, project)`. Every door calls it:

- `DELETE /projects/tasks/{id}`, `POST /projects/tasks/{id}/agent-delete` and
  the chat's `delete_task`.
- `DELETE /projects/nodes/{id}` and the chat's `delete_project`. A project
  delete also takes the tasks of other members inside it. The card and the
  dialog name that count.
- `POST/DELETE /projects/nodes/{id}/grants…` (`tree.py` `create_grant`,
  `delete_grant`).
- The bulk delete of the board.

A refusal is 403 with a sentence that names who may do it, for example "Only
the person who created this task, the project lead or a Projects admin can
delete it." The app hides or disables Delete where the member may not use it.
The MCP tool and the chat card say the same sentence.

**Done when.** Each is an R8 test with three members, red first under a named
mutation:

1. The creator of a task deletes it. A member who only sees it gets 403, and
   nothing changes.
2. The lead of the project deletes a task that another member made.
3. A member with `can_manage_settings` deletes any task and any project.
4. The creator of a sub-project deletes it, with its tasks.
5. A grant write by the lead and by an admin succeeds. A grant write by a
   member who only sees the project gets 403.
6. The agent route, the chat tool and the app route give the same answer for
   the same member.

**Status: BUILT, 2026-10-23,** on branch `ws64-op8-write-authority`, not
merged. The rule is `routes/projects/authority.py`. The fence is
`tests/unit/test_projects_write_authority.py` (R8), with each mutation named
in its docstring. Done-when 1 to 6 are met. Fix round 1 closed three review
findings:

- **The lead (D-OP-11).** `POST /nodes` and `PATCH /nodes/{id}` check a
  write to `lead`. The chat tools `create_project` and `update_project` call
  those routes. No other write path sets `lead`: the importer, the personal
  tree and the item lens insert projects with no lead.
- **The moves (D-OP-14).** `POST /nodes/{id}/move` checks a re-parent.
  `tasks.move_task_in` checks a task move, so `POST /tasks/{id}/move` and the
  My Tasks organize check it. `POST /tasks/move` and its preview check each
  named task. `PATCH /tasks/{id}` refuses `project_id` (422). The chat tools
  `move_project` and `move_task` call these routes. The MCP edge has no move
  tool. The rule of a task move is the rule of a delete, so a client that
  hides Move reads `can_delete`. The app does not hide Move yet, so the
  server refuses the move with the 403.
- **The recurrence successor.** It keeps the creator of the series. The
  member who completed the task is in the activity row only.

### OP-7 — choose which subtasks go, in the app and in the chat · AGENT-SAFE

**Status: BUILT 2026-10-23 on branch `ws64-op7-subtask-pick-mt-b78601e2`, not yet merged.**
The app dialog is `projects/components/DeleteTaskDialog.tsx`, and its tree rules
are `projects/lib/deleteSubtasks.ts`. Both read `GET /projects/tasks/{id}/subtree`,
a new read that shows the visible subtasks and counts the hidden ones. The chat
card is `delete_task(subtasks_to_delete=)` in `skill_projects/guarded.py`. It uses
the card with rows, with the task as the first row. Done-when 4 (the visual
review at 390 and 1280 px) is **met**: it passed on 2026-10-23, at 390 and
1280 px, in light mode, at compact density and under a changed accent.

**Fix round 1 (2026-10-23).** (1) The chat card draws the tree depth first, so
a grandchild sits under its own parent. (2) A long list of ids overran the URL.
`DELETE /projects/tasks/{id}` now takes `?delete_all_subtasks=true`, the core's
own `delete_all`. The dialog and the chat send it for "all". A list holds at
most 200 ids, with the message "Pick up to 200 subtasks, or choose Delete all."
(3) The app always opens the dialog, so a task with only archived or hidden
subtasks shows the plain words. (4) The summary counts only what the member can
see, and says "N you cannot see stay". (5) The tag "moves up" wraps under the
title on a phone. (6) R8 cases for the subtree read are in
`tests/unit/test_mcp_edge_delete.py`, class `TestTheSubtreeRead`.

Owner, 2026-10-23, verbatim: "Sub tasks should also be deleted. The user
should be shown that the task has what subtasks and if the subtasks should be
promoted to tasks or be deleted as well." Then: "What if you only want to
delete some of subtasks? [...] select which subtasks to keep, and which
subtasks to delete."

**Scope.** D-OP-10. EA-6h builds the core:
`delete_task_in(..., delete_ids=)`, the field on `DELETE /projects/tasks/{id}`,
and `subtasks_to_delete` on the MCP tool. OP-7 builds the app and the chat.

**The rule of the core.**

- Only the subtasks that the member marks are deleted. Deleting a subtask does
  not delete its own subtasks unless the member marks them too.
- A kept subtask moves up to its nearest kept ancestor. With no kept ancestor,
  it moves to the parent of the deleted task. A task at the top has no parent,
  so its kept subtasks become top-level tasks.
- An id that is not a subtask of this task gets 422, and nothing changes.
- **A delete removes only the subtasks that the caller can see** (supervisor
  decision, 2026-10-23, EA-6h fix 1). A hidden subtask is never deleted. It
  is kept, and it moves up under the rule above. "Delete all" means every
  subtask that the caller can see. For an agent, "see" also means inside the
  pins of its connection. An id of a hidden subtask gets the same 422 as a
  wrong id, so the answer says nothing about the hidden task. The response
  gives `subtasks_kept_hidden`, a count with no titles.
- One `pm.task.deleted` event goes out for the task and one for each deleted
  subtask, after the commit. The agent's events carry `via`.

**The app dialog.**

```
┌ Delete "Launch the beta" ─────────────────────────┐
│ This task has 5 subtasks. Mark the ones to delete. │
│ The others stay, and move up one level.             │
│                                                     │
│ [Keep all]  [Delete all]                            │
│                                                     │
│ ☐ Write the release notes                           │
│ ☑ Set up the beta list              ▸ 2 subtasks    │
│    ☑ Import the waitlist                            │
│    ☐ Write the invite email       → moves up        │
│ ☐ Book the demo call                                │
│                                                     │
│ Deletes 3 tasks · keeps 3                           │
│                    [Cancel]  [Delete 3 tasks]       │
└─────────────────────────────────────────────────────┘
```

1. The dialog shows the subtasks as an indented tree, with each title and its
   status. Every box is clear at first, so the default is the old behaviour.
2. A tick on a parent ticks its subtasks too, and the member can clear any of
   them again. Clearing a parent clears nothing below it.
3. A kept row under a ticked parent shows "→ moves up", so the member sees
   where it goes.
4. "Keep all" and "Delete all" set every box at once.
5. The summary line and the button name the counts. The task itself is always
   in the count.
6. On a phone the dialog is a bottom sheet (`Modal placement="sheet"`), and a
   whole row is the tap target.
7. A task with no subtasks shows the plain confirm and no tree.

**The chat card.** `delete_task` in `skill_projects/guarded.py` gains
`subtasks_to_delete`: "none", "all", or a list of ids. The card shows the same
tree with check boxes, through the multi-select of the chat cards
(`allow_multiple`). The model can pre-tick the subtasks that the member named,
and the member confirms or changes the ticks on the card. The impact line
names the counts.

**Done when.**
1. A mixed choice deletes only the marked subtasks, and a kept grandchild
   moves up to its nearest kept ancestor. Fence: vitest on the dialog state,
   and `test_projects_agent_writes.py` for the card.
2. A tick on a parent ticks its subtree, and a clear on a child keeps the
   parent ticked. Fence: vitest.
3. The counts in the summary, on the button and on the card match what the
   route reports after the delete. Fence: vitest and the R8 tests of EA-6h.
4. The visual-review skill passes on the dialog at 390 and 1280 px.

### OP-9 — personal tasks stay with their owner · HIGH · AGENT-SAFE

**Scope.** D-OP-15. Today `task_visibility_clause` (`routes/projects/core.py`)
gives a caller who may read every project `_TENANT_PROJECTS_SQL`. That read
leaves out sealed trees only, so such a caller reads every member's personal
tasks through `GET /projects/tasks`, search, reports and the chat. OP-9 adds
`personal_owner IS NULL OR lower(personal_owner) = :me` to that arm, on the
tree read, the task read and every read built on them.

**Find each read first.** List every read that uses the unrestricted arm, and
say for each how OP-9 covers it: the task list and detail, `/projects/tree`
and `/projects/nodes`, search and `#` references, analytics and reports, the
delta feed, My Day, the chat's dataset read, and the agent reads.

**Done when.** Each is an R8 test with an owner, a `data:org:read` member and
a Projects admin, red first under a named mutation:

1. The owner reads their personal task in every read listed above.
2. The org reader and the admin read it in none of them, and a direct
   `GET /projects/tasks/{id}` answers 404.
3. Team projects read as before for the org reader.
4. The counts of reports and analytics leave out personal tasks for the org
   reader.

**Status: BUILT 2026-10-24 on branch `ws64-op9-personal-privacy`, with fix
round 1. Not yet merged.** There is one line on each arm of the visibility
seam in `routes/projects/core.py`. Each arm keeps out every personal node
whose owner is not the reader. The bell, the file read, the People reads and
the item lens scope on `t.project_id`, so a team task stays visible. Fence `tests/unit/test_personal_privacy_r8.py`.

### OP-10 — a folder becomes a project · MEDIUM · AGENT-SAFE

**Scope.** D-OP-16. Owner directive of 2026-10-24: a folder that holds
projects can become a project, and its projects become subprojects. One way
only. A project does not turn back into a folder.

**What the code said first (2026-10-24, `origin/main` `f32244eac`).**

- `pm_projects.kind` is `project` or `folder` (migration 193). A level is
  derived from the kind and the place (`core.node_level`). Nothing stores a
  level, so the children of a converted folder become subprojects with no
  write to them.
- `PATCH /nodes/{id}` refuses a change of `kind` with 422. It still does. The
  conversion has its own route, so no caller can go around the grammar check.
- A space owns the status set, the types, the custom fields and the task
  counter. Each node below a space reads them from the nearest owner
  (migration 196). `create_node` seeds a set only for a new root, and a
  folder is never a root. So a project below a space needs nothing that a
  folder lacks, and the conversion writes only `kind`. The run state column
  defaults to `active`. A value outside `RUN_STATES` becomes `active`.
- A folder holds no tasks. `POST /tasks` and both task moves refuse a
  folder.

**Done when.**

1. `POST /projects/nodes/{id}/convert` with `{"to": "project"}` changes the
   kind in one transaction, with a timeline row "Converted from a folder to a
   project" and the event `pm.project.updated`.
2. `core.assert_folder_converts` decides through `assert_node_grammar`. A
   child project with subprojects of its own gives 422 that names it. A
   folder inside a project converts only when it is empty.
3. `authority.may_convert_node` is the grant rule of D-OP-11, and the owner
   of a personal tree may convert their own folder. The 403 names who may.
4. `/projects/tree` and `/projects/nodes/{id}` carry `can_convert`. The tree
   row menu offers "Convert to project" only on `true`, with a confirmation
   that says the children become subprojects.
5. The chat has `convert_folder_to_project`, class C, one card for each
   folder (D-OP-9), with eval case PO-28.

**Status: BUILT 2026-10-24 on branch `ws64-op10-folder-to-project`, with
fix round 1 and fix round 2. Not yet merged.** Fence `tests/unit/test_projects_folder_convert.py`:
seven database-free tests, three chat tests and nine R8 tests, each red under
a named mutation.

**Fix round 1 (2026-10-24).** Four changes from the review:

- The tree read reads `personal_owner` from each row and makes no walk per
  folder (`attach_can_convert(walk=False)`). The single-node routes keep the
  walk.
- `create_node` and `move_node` take `FOR SHARE` on the ancestor chain of the
  destination before the grammar read. So a convert and a create or a move
  below the folder wait for each other, and the tree cannot reach four
  project generations.
- The chat card lists at most `CONVERT_LIST_LIMIT` names, then "and N more",
  as the dialog does.
- Migration 297 kept some team nodes under a personal tree. When the 422
  names one, it says that a lead of it or a Projects admin can move it.

**Fix round 2 (2026-10-24).** Three changes from the second review:

- One lock order for the tree writes: the own row exclusive first, then the
  other rows shared. `move_node` locks the moved row `FOR UPDATE` and reads
  its kind from the locked row. `convert_node` locks the ancestor chain of
  the folder's parent. So a move of the folder, or of an ancestor, and a
  convert wait for each other, and the second one gets the 422.
- A deadlock (40P01) or a lock timeout (55P03) in a create, a move or a
  convert gives a 409, not a 500. The SQLSTATE set is
  `core.TRANSIENT_SQLSTATES`, which the import writer also uses.
- The race tests count only the sessions that their own holder blocks.
  They wait up to 15 seconds. They skip when the admin role cannot read
  the lock waits.


### OP-5 — one filter component, and the old shell retires · MEDIUM · AGENT-SAFE

**When.** After the OP-4 flip has been live for one release.

**Scope (re-audited 2026-10-24).** Several surfaces outside My Tasks import
`app/tasks/components` and `app/tasks/lib` today: the Calendar page
(TaskFocusModal, SchedulePopup, DeleteConfirmModal, UndoToast), `AppShell.tsx`
(FocusSession, SubtaskPromptHost), and `projects/components/TaskBody.tsx` and
`MyFocusRow.tsx` (PriorityControls). The Calendar, Notes and Projects read
`app/tasks/lib` (the store, the lens and the API). So:

1. `app/tasks/lib` stays where it is. It is the client of the one task store.
2. Each component that another app imports moves to `src/components/tasks/`.
3. Each component that only My work uses moves to
   `app/projects/components/my-work/`.
4. `app/tasks/page.tsx`, `TaskToolbar.tsx` and the My Tasks phone tabs
   retire. `/tasks` stays as the redirect of OP-4.
5. **One filter component.** The tool row and sheets of OP-1
   (`CompactFilterBar`, `FilterSheet`, `ViewSheet`) take a facet set. The
   company set is today's. The My work set adds context, energy and source
   (All, Mine, From Projects), from `TaskToolbar.tsx`.

**Done when.**
1. A vitest source test lists the allowed importers of each moved folder,
   and fails on any other importer.
2. The OP-2 and OP-4 e2e specs still pass.
3. The visual review at 390, 768 and 1280 px.

### OP-11 — My tasks · IN PROGRESS · the server half and the UI half are BUILT

**Status: IN PROGRESS, 2026-10-27.** This section records the owner's design.
Slice 1 is the rename of the two lists and the archive filters, and it is
BUILT (WS-64, 2026-10-27). The server half of slices 2 to 5, and slice 7, are
BUILT 2026-10-27 (rows S2 and S3 below). The UI half is BUILT 2026-10-27 on
branch `ws64-op11-my-tasks-ui` (row U below), behind `NEXT_PUBLIC_PROJECTS_MY_WORK`.
The Timeline tab and the context, energy and defer facets are not built.

**The design.** My tasks is a virtual roll-up space. It is not a project and
it is not stored. It reads the one task store through one definition of
"mine".

1. **The tabs.** My tasks has the project tabs: Overview, Board, List, Table,
   Calendar, Timeline, Needs attention and Reports.
2. **The chips.** The Getting Things Done (GTD) lists are filter chips inside
   those tabs. The chips are Today, Next, Waiting, Someday and Done.
3. **One definition of "mine".** A task is mine when one of three rules is
   true, and the task is inside my grants:
   - I am an assignee of the task.
   - The task sits in my personal tree.
   - My overlay on the task says WAITING.
4. **The overlay narrows and never widens.** The WAITING rule stays inside my
   grants, as `MY_TASKS_FROM` does today.
5. **Archived work is out.** A task of an archived project is not mine. This
   part is BUILT in slice 1.

**Slices.**

| Slice | Scope | State |
|---|---|---|
| 1 | Rename the two lists. Keep archived projects out of the summaries, My work and the pickers. | BUILT 2026-10-27 |
| 2 | The roll-up space in the sidebar, with the Overview tab. | BUILT 2026-10-27, in U |
| 3 | The Board, List and Table tabs over the roll-up. | BUILT 2026-10-27, in U |
| 4 | The Calendar and Timeline tabs. | Calendar BUILT 2026-10-27, in U. Timeline PLANNED |
| 5 | The Needs attention and Reports tabs, scoped to my tasks. | BUILT 2026-10-27, in U |
| 6 | The five GTD chips as filters in each tab. | BUILT 2026-10-27, in U |
| 7 | One server fragment for "mine". It replaces `MY_TASKS_FROM` and `assigned-to-me`. | BUILT 2026-10-27, in S2 |
| 8 | Retire the My work section rows. The old ids keep redirecting. | BUILT 2026-10-27, in U |
| U | The UI half of slices 2 to 6 and 8. See "The UI half (U)" below. | BUILT 2026-10-27 with fix round 1, branch `ws64-op11-my-tasks-ui` |
| S2 | The server half of slices 2 to 4: `scope=mine` and `with_overlay` on the list and the calendar. The MCP edge fixes of audit P1-3 and P1-4. | BUILT 2026-10-27 |
| S3 | The server half of slices 2 and 5: `GET /projects/my/summary`, and `subject=me` on Analytics. | BUILT 2026-10-27 |

**The server half (S2 and S3).** It adds no migration and no flag. Each read
is dark until a UI slice calls it.

1. **One "mine".** `core.mine_clause(alias, arm=None)` holds the three arms.
   `arm="assigned"` gives the assignee arm alone. `core.mine_binds` reads the
   member, the tenant and the groups from the directory. `MY_TASKS_FROM`
   composes the clause under its tenant line. `/projects/assigned-to-me`
   reads the `assigned` arm, because its contract is "assigned to me" and
   `my_work` view "assigned" reads it.
2. **`GET /projects/tasks?scope=mine`.** `scope` takes `mine` or nothing, and
   any other value is a 422. The clause joins the visibility clause, so every
   filter, sort, page and archive rule of the list still applies. With no
   `project_id` the read is org-wide. With a `project_id` and
   `include_subtree`, it is mine inside that node.
3. **`with_overlay=1`.** Each row takes the caller's `disposition` (the
   effective one, by `effective_disposition`), `is_triaged`, `is_mine`,
   `context`, `energy` and `defer_until`.
4. **`GET /projects/calendar?scope=mine`.** The same clause and the same
   `with_overlay` as the list.
5. **`GET /projects/my/summary`.** It takes no parameter. It returns the
   `NodeSummary` keys `id` ("mine"), `name`, `level` ("mine"), `tasks`,
   `overdue`, `by_category`, `projects`, `own` and `children`. It adds
   `due_soon` (open work due in the next 7 days), `due_soon_days`, `today`
   and `by_disposition`. The keys of `by_disposition` are `inbox`, `today`,
   `next`, `waiting`, `someday` and `done`, by the rules of `viewCounts` and
   `today.ts`. It counts the rows that the list with `scope=mine` gives.
6. **No row names a hidden project (audit P1-8).** A child is the space of a
   task when the member may see the space, else the project when the member
   may see it. Any other task counts in `own`. `fold_node_summary` keeps its
   walk: the fix there is not a one-line reuse, because a child that is
   hidden would break its sum rule.
7. **`subject=me` on Analytics.** `/analytics/stuck`, `/load`, `/throughput`
   and `/finished` take `subject=me`. It narrows each read to the tasks that
   the caller holds now, through `report_scope.subject_me`. Any other value
   is a 422. `/analytics/outlook` gives a 422 for `subject=me` too, because
   `projects_reports.md` refuses a subject on the outlook.
8. **Needs attention.** `/needs-attention?mine=true` works with no project and
   does not change. Its "mine" is the assignee of a blocked task, so its
   rows are a part of the list with `scope=mine`. AP-Q11 (owner, 2026-11-08)
   folds the lens tab into one "Needs you" control (`waiting_on_me.md` §5.8,
   AP-18). The route stays.
9. **The MCP edge.** `list_tasks` takes `include_subtree`, and its default
   is true when the call names a project. `list_projects` rows and the
   `get_project` project carry `kind` and `level`. The gateway derives the
   level by `core.node_level` (`/projects/tree` and `/projects/nodes/{id}`).
10. **The inbox count.** `by_disposition.inbox` is the count of the "My task
    inbox" badge (`inbox.ts` `inboxCount`). It holds the INBOX rows that do
    not wait for their date. Changed 2026-11-03 by D170 (INB-1): the inbox holds only captures. Assigned untriaged work shows in My tasks as New.
    The untriaged board row is open and on a company board. A colleague
    assigned it to me, and I set no disposition. This is
    `personal.UNTRIAGED_CLAUSE`, the set of `/my/inbox?untriaged=true`. It
    counts in `by_disposition.new` and in `next` or `someday`. A ready agent
    task (D170 amendment) is not here. It shows under Next or Someday. The client
    counters are independent.
11. **Cost: measured, and not fixed here.** `/my/inbox` takes about 1.5 to
    2.3 s at 5000 tasks. This change did not cause it. The overlay join uses
    `lower(member_email)`, so it cannot use `idx_pm_task_personal_member`.
    `scope=mine` costs 60 to 90 ms for each query. **Follow-up for the UI
    slice:** keyset paging, and an index on `lower(member_email)`.
12. **Fences.** `tests/unit/test_projects_mine.py` (hermetic) and
    `tests/unit/test_projects_mine_r8.py` (R8, two members and a second
    organization). The R8 suite asserts that the list, the calendar, the
    summary and `/my/inbox` give the same set.
    `TestTheMemberTestsAreFenced` kills two mutations. The first removes the
    member test from the WAITING arm. The second removes it from the overlay
    join of the summary.

**The UI half (U).** It adds no flag and no migration. It lives in
`components/MyTasksSpace.tsx` and `lib/myTasks.ts`, so `page.tsx` only mounts
it.

1. **The rows.** The My work section holds "My task inbox" and "My tasks".
   Each count comes from `GET /projects/my/summary`. The inbox row shows
   `by_disposition.inbox`, and My tasks shows the open tasks.
2. **The old ids.** `my-today`, `my-next`, `my-waiting`, `my-someday` and
   `my-done` open My tasks with their chip (`APP_ALIASES`, `LEGACY_CHIP`).
   `/tasks` opens `/projects?app=my-tasks&chip=today`. The address keeps the
   chip while My tasks shows.
3. **The tabs.** Overview, Board, List, Table and Calendar, the Needs
   attention lens (`/needs-attention?mine=true`) and Reports ("My day"). The
   canvases are the project canvases, through their props.
4. **The reads.** The list pages through `/projects/tasks?scope=mine&with_overlay=1`.
   A chip filters on the client by the rules of `fold_dispositions`, so a chip
   reads each page, up to 20. The task store does not hydrate for My tasks.
5. **The board.** The columns are the stages. A drop writes the first status
   of that stage in the task's own project (`landingLane`). The gateway adds
   `status_category` to each overlay row for this (additive).
6. **The project chip.** Each row and card names its project path.
7. **The panel.** A task opened from My tasks keeps a disposition control.
   It writes to the server, because the store does not hold the task.
8. **The phone.** The bar reads Menu, My tasks, Capture, Search, Ask. My
   tasks opens its List with the chip row. A second tap opens the Projects
   sheet. MOB-10 (§9b.4, 2026-11-07) replaced this: the bar reads Menu,
   Projects, Capture, Search, Ask, and Projects opens the sheet at once.
9. **The assistant.** The page facts say that My tasks is the member's
   roll-up and not a project.

Fences: `lib/myTasks.test.ts`, `lib/myWork.test.ts`, `e2e/projects-my-work.spec.ts`
and `e2e/projects-capture.spec.ts`.

**Fix round 1 of U (2026-10-27).** The review of #1391 found 15 defects. This
round fixes them, and each fix has a test that fails without it.

1. **One board write.** The tick, the Status menu and a drag all go through
   `planMineDrop`. A drag sends the stage from the task's own project and the
   lane half in one PATCH. The menu and the tick offer the card's own statuses.
2. **The subtask question.** A move into Done goes through
   `useSubtaskComplete`, with the question, the receipt and Undo. The Table
   asks with the row's own lanes.
3. **The reads.** A chip read stops at 2,000 rows and then says so. The load
   effect sends each request once, and the page reads no board behind My tasks.
4. **The errors.** When the read of the summary fails, the Overview shows Retry. A write
   error stays until the next write or Dismiss. A failed status read says that
   the read failed.
5. **The zone.** `GET /projects/my/summary` returns `time_zone`, and every
   Today filter of My tasks uses it.
6. **The rest.** The panel strip from My tasks writes to the server and says
   when a pick fails. My tasks draws no per-group quick add, and a day add only
   with a personal root. My tasks has its own undo scope, `projects:my-tasks`.
   A chip click pushes, so Back and Forward walk the chips. The capture link
   keeps `?app=my-inbox` (`linkKeepsApp`). The feed opens the Today chip
   directly. On a phone, the View sheet holds Needs attention and Reports.

**Not built in U.** The Timeline tab. Disposition, context, energy and defer
as facets and table columns, because the filter bar and the table have no
seam for them. The bulk bar, because each project has its own statuses. A
project chip on the Calendar. The server filter `disposition=` on the list,
which would remove the cap of 2,000 rows. It needs the derived disposition
and the Today rule in SQL, beside `fold_dispositions`.

**Not decided.** The Timeline tab and the facets need an audit before dispatch. A slice must
not change a colour, a typeface or a control style (DESIGN_SYSTEM.md).

### OP-12 to OP-14 — view tabs and the Display popover · PLANNED · AGENT-SAFE

**Status: OP-12 BUILT 2026-11-08 (task 839), branch `mt-ca3c2088-op12-view-tabs`, owner preview pending. OP-13 and OP-14 PLANNED.** Owner report with a screenshot: the canvas
strip in the View popover scrolls sideways, and the popover mixes three jobs.
D-OP-17 holds the design. It amends D-OP-7 for the View sheet only. The
phone layout of §5.2 stays.

```
☰ Metorite Application                                    ↶ ↷  ⋯
Overview  Board  List  Table  Calendar  Timeline │ My open bugs  Sprint │ + View
🔍 Search tasks…                          [Filters 2]  [Display]
```

| Slice | What | Metorite |
|---|---|---|
| **OP-12** | One tab row under the title bar: the six canvases, then the saved views, then "+ View". Icons only below 1280 px, and a "More" menu for the tabs that do not fit. No sideways scroll. The phone sheet lists them vertically (`ModeSwitch layout="sheet"`) | 839 |
| **OP-13** | "View" becomes "Display". It holds only the rows that the canvas honours: Columns, Swimlanes, Subtasks, Sort and Fields. The footer holds Reset, "Save to <view>" and "Save as new view". Export moves to the `⋯` menu | 840 |
| **OP-14** | A `⋯` on each saved-view tab: Rename, Duplicate, Update, Make default and Delete. Drag to reorder | 841 |

Each slice is frontend only. Each one passes the visual review in light mode,
compact density and a changed accent, at 1440, 1024, 768 and 390 px.


## 9b. The phone, the inbox, Undo, select many and the archive (2026-11-03)

**Status:** 📋 SPEC. MOB-2 is BUILT 2026-11-07 (`listPhoneRow.ts`, `TaskList.tsx`, fences `listPhoneRow.test.ts` and `e2e/projects-list-phone.spec.ts`). MOB-1 and INB-1 are in build. Decisions: D170 and D171. Metorite: epic 1500 (the phone), tasks 1521 (MOB-1), 1522 (INB-1) and 1523 (this section).

### 9b.1 The owner's asks

On 2026-11-02 and 2026-11-03 the owner asked for five things.

1. The Projects app must work very well on a phone. The owner asked for a full review of the phone view.
2. "Shouldn't my task inbox be explicitly the task that I capture? Why are other tasks also coming in from elsewhere?" The owner chose captures only (D170).
3. "When I make a mistake in the projects app, like reopening a task, I should be able to undo what I did."
4. Select many tasks in every view, Done too, archive them in one act, and find them in an archive view. The owner chose no auto-archive (D170.4).
5. When My tasks is empty, point to projects and spaces where the member can pick up work. WS-PJP owns this as PJP-12. MOB-5 below is the same slice.

On 2026-11-07 the owner asked for four more phone changes. MOB-9 to MOB-12 below build them.

6. "have the bottom menu bar always show. currently the popup end up covering the menu." This is MOB-9.
7. "the icon of "My Tasks" is a little misleading. because i want to be able to see all tasks across the company." This is MOB-10.
8. On a phone board, the status editor is "very prominently there". This is MOB-11.
9. Every app's bar must make it "as obvious as possible to the user how to use the app". This is MOB-12.

### 9b.2 What the code does on 2026-11-03

- **The inbox.** `inboxRows` (`app/tasks/lib/inbox.ts:53-58`) adds each untriaged company task assigned to the member, under "From Projects". The count (`gateway/routes/projects/mine.py:257-310`) adds them too. So a project task shows twice.
- **The chat tools.** `my_work(view="inbox")` lists all open work (`skill_projects/reads.py:654-668`). `my_tasks_list("inbox")` misses the untriaged rows (`skill_my_tasks/core.py:662`).
- **Undo.** One shared engine exists (`lib/undo.ts`, Ctrl+Z, 50 steps). A plain status change has no Undo, and that includes a reopen. Panel edits, moves, merges and bulk acts have no Undo either. Delete asks first and has no Undo. My tasks has Undo only on the subtask cascade.
- **Select many.** Only the List and the Board of one project select tasks (`page.tsx:2742-2761`, `BulkBar.tsx`). My tasks, its Done chip, Table, Calendar and Timeline select nothing. No Ctrl+A exists.
- **The archive.** Archived tasks show only behind each project's Archived filter. No view lists them across projects. Done tasks never archive by themselves, unless a project opts in.

### 9b.3 The phone audit

The audit captured every Projects surface at 390 px and 360 px, in dark and light. It found 1 P0, 12 P1, 12 P2 and 7 P3. The record is `project-docs/research/projects_phone_audit_2026-11.md`.

- **P0.** On a phone, a member cannot leave Overview. Only a reload gets out.
- **The weakest surface.** The List is the landing screen. On a phone it draws the 640 px desktop table, so the due date is off-screen and a finish takes four taps.
- **What holds up.** No page scrolls sideways. The bottom bar never covers content. The phone board and the task detail work well.

### 9b.4 The slices

| Slice | Task | What | Done when | Tier |
|---|---|---|---|---|
| MOB-1 | 1521 | Leave Overview on a phone | From each Overview at 390 px, one tap returns to the List. The command "List view" works from Overview | LOW |
| MOB-2 | 1537 | A phone row for the List: tick, title, project, due, status | At 390 px and 360 px, the row shows all five with no sideways scroll. One tap finishes a task | MEDIUM |
| MOB-3 | 1538 | The address follows the phone: `?task=` on open, Back closes the task, `?project=` stays | Back closes an open task. A reload keeps the project and the task | MEDIUM |
| MOB-4 | 1539 | Find, add, capture: a title button opens the Projects sheet, capture stays in place, an empty project offers "Add a task" | Each of the three works at 390 px. No keyboard hint shows on a touch screen | MEDIUM |
| MOB-5 | 1499 | Empty My tasks names projects with open work (PJP-12) | With no open task, up to 5 projects or spaces show, each with its count and a link | MEDIUM |
| MOB-6 | 1540 | Phone shapes for Calendar (an agenda), Timeline (off the phone) and the View sheet (a grid) | No mode is hidden at 360 px. Calendar reads as a list of days | LOW |
| MOB-7 | 1541 | Touch sizes and sheets: the bulk bar, card menus, remove buttons, `SelectButton` | Each control is 44 px or larger. The bulk bar takes at most 20% of the screen | LOW |
| MOB-8 | 1542 | States: the phone skeleton, the search error, a failed tree read | Each state says what happened and offers the next step | LOW |
| MOB-9 | 2002 | The phone's bar shows at all times. A sheet, a card, a dialog or the assistant ends at its top edge (`navigation_shell.md` §9.1) | At 390 px, with each overlay open, every tab stays tappable. A confirmation still paints above the bar | STANDARD |
| MOB-10 | 2003 | The Projects bar opens the whole company: Projects, Capture, Search | One tap on Projects opens My tasks, Personal and every space. The tab shows selected while the sheet is open | LOW |
| MOB-11 | 2004 | The phone board draws no Statuses row. "⋯ Manage this project" keeps Statuses | The status tabs are the board's first row at 390 px. Desktop does not change | LOW |
| MOB-12 | 2005 | Every app's bar follows one rule from one registry (`navigation_shell.md` §9.2) | Each live app declares its bar. No bar holds more than 3 tabs | STANDARD |
| INB-1 | 1522 | The inbox holds captures only (D170) | The list, the count and both chat tools hold only captures. An assigned untriaged task shows in My tasks as New | MEDIUM |
| PJP-14 | 1605 | A ready agent task is not New (D170 amendment) | An `mcp` task with an assignee, a description and a type, on a company board, outside triage, shows under Next or Someday and not under New. Breaking a condition makes it New again | MEDIUM |
| UNDO-1 | 1528 | Undo for a status change (and a reopen), each panel edit, a move, archive and unarchive | Each act shows a toast with Undo and answers Ctrl+Z. Undo restores the exact state before | MEDIUM |
| UNDO-2 | 1543 | Undo for bulk acts and delete | One Undo restores every task of a bulk act. Delete acts at once with Undo, as D109.5 asks | MEDIUM |
| SEL-1 | 1544 | Select many in My tasks (each chip, Done too) and in Table, with Ctrl+A and a bulk bar across projects | The member selects every done task and archives them in one act, with Undo | MEDIUM |
| ARC-1 | 1545 | One Archive view across projects in My work | It lists the member's archived tasks. Restore works for one task or many | LOW. BUILT 2026-11-09 as the Archive chip of My tasks (`MyArchiveView`). It reads `scope=mine` with `archived_only`. A row of an archived project keeps Restore off. The chat read is `my_work(view="archived")` |
| ARC-2a | 2502 | The bar on an archived space, project or subproject, with Restore (§9b.6 rule 1) | An archived project shows the bar with its date, and names the ancestor it was filed with. Restore returns it to the live tree with no reload | LOW |
| ARC-2b | 2503 | The server refuses task writes in an archived project (§9b.6 rule 2) | Each refused route answers 409 with the sentence. Each read and each allowed act still answers. Chat and MCP show the same words | STANDARD |
| ARC-2c | 2504 | The app draws an archived project read-only (§9b.6 rule 3) | Board, List, Table, Calendar, Timeline and the panel draw no write control. Filters, views, search and export stay | STANDARD |

### 9b.5 Fences

- MOB-1: a vitest of the rule that decides which chrome shows in each mode.
- INB-1: a test that a capture is in the inbox, that an assigned untriaged task is not, and that the count equals the list. The SQL runs against a real database (R8).
- UNDO-1 and UNDO-2: a test for each act that its inverse restores the row it changed.
- SEL-1 and ARC-1: a test that a bulk archive of the Done chip writes one request and that the Archive view lists the rows.
- ARC-2a: a vitest of the bar's words for an archive root and for a row filed with its parent.
- ARC-2b: an R8 test for each refused route family, and a test that each read and each allowed act still answers.
- ARC-2c: a vitest of the one read-only rule, for each write control it hides.
- MOB-9: `lib/layers.test.ts`, `lib/phoneBarTap.test.ts`, `lib/menuClamp.test.ts` and `e2e/phone-bar-always.spec.ts`.
- MOB-10: `lib/tasksRedirect.test.ts`. MOB-11: `components/TaskBoardPhone.test.ts`. MOB-12: `lib/shell/phoneBar.test.ts`.

Each fence is advisory until its slice builds.

### 9b.6 An archived project opens read-only (2026-11-09)

**Status:** ARC-2a BUILT 2026-11-09. ARC-2b BUILT 2026-11-22 (PR pending). ARC-2c is 📋 SPEC. The hidden case of rule 1 is BUILT 2026-12-23, not merged (task 6484). The owner accepted this on 2026-11-09, in chat. Metorite: tasks 2502 (ARC-2a), 2503 (ARC-2b) and 2504 (ARC-2c).

On 2026-11-08 the owner asked whether the archive design was settled. A review found that an archived project opened from the rail's Archived section gave no sign that it was archived. Its board also kept every edit control. The rail itself drew a filed project twice (ARC-BUG-1, task 2325, merged 69c40d08e).

**What archive does today.** `archive_node` stamps `archived_at` and `archived_root_id` on each project of the subtree. It never touches a task row (D-PM-26). The server keeps automation and reports out of an archived project (`runnable_project_clause`, `reportable_project_clause`). It refuses no task write.

**Rules.**

1. **The bar.** A space, a project or a subproject with `archived_at` shows one bar under its title.
   - It says "Archived on <date>. Restore it to change its work."
   - A row that was filed with an ancestor (`archived_root_id` is not its own id) says "Archived with <ancestor name> on <date>."
   - The bar holds one Restore button. Restore runs the unarchive of `archived_root_id`, the same act as Unarchive on the rail menu. The whole filed branch returns.
   - The hidden case (task 6484, row HP-3a of `project_management_app.md` §14.9). When the member cannot see the row that filed this one, the bar has no Restore button. It says "Archived on <date> together with a space or project that you cannot open. Ask a person who can open it to restore it." The rail menu of that row has no Unarchive.
2. **Read-only on the server.** A task write into a project with `archived_at` answers 409: "This project is archived. Restore it to change its work."
   - Refused: make a task, edit a field, change the status, assignees, tags, dates or the parent, move a task, set positions, add a subtask, a comment, an attachment or a relation, and unarchive a task. The server also refuses a task delete, an agent delete, a move OUT of an archived project, a Check result and an epic contract save. A bulk act follows the bulk refusal rule that exists. It names each refused task.
   - The overlay exception: NEXT, INBOX or WAITING on a closed task reopens it (D77). The reopen changes the status, so the server refuses it. The bulk overlay act names the task as failed.
   - Subtasks: a parent in a live project can hold a subtask in an archived project. Complete and archive with the subtasks skip that subtask, as they skip a hidden one. Delete all keeps it, and it moves up with the other kept subtasks. The server refuses a delete that names it.
   - Allowed: every read and export, Restore, Delete of the project (its own gate), and the agent-run routes. A run keeps its own lifecycle, so an agent can still finish or release it. The member's own overlay, watch, asks, cycles, tag, field and status registry edits, and the importer stay open. An overlay write that reopens nothing stays open.
   - Allowed: the purge of a task in the member's own personal tree (`DELETE /projects/my/tasks/{id}`). It ends the member's own TRASH, and no other member is on the task. It is the member's own data, not team work.
   - Chat and MCP reach the same routes. So they show the same words, and no tool needs its own check.
3. **Read-only in the app.** The views of an archived project draw no write control. That means no New task, no quick add, no drag, no inline edit and no bulk bar. The task panel shows its fields as text. Filters, views, search and export stay. ARC-2c builds after ARC-2b, so a control that the app misses still meets the server's refusal.
4. **What does not change.** Archive still stamps projects and never tasks. Reports and automation still skip archived work. The rail keeps one Archived section (task 2325).
5. **An archived task takes no new work (task 7325, BUILT 2027-01-01, not merged).** A new assignee or a new link on an archived task answers 409: "This task is archived. Unarchive it first."
   - An archived task is on no list, so the person who got it never saw it. A claim and the add to a cycle already refused it.
   - The doors for a person: the assignees of a task, a move that adds a person, and a bulk assign. The doors for a link: a link that a member or an agent makes at either end. A merge into the task brings both, so it is refused too. A bulk act names each refused task, and the other tasks apply.
   - A plan (`plan_apply.py`) refuses an archived task as a step to wait on, in its own words.
   - Allowed: to take a person or a link off, to send the same people again, and to comment. A note is a record, and an agent writes its evidence on a finished task.
   - Exempt: the link that a text makes ("see #12"), because it is part of the text. Exempt too: an intake report marked as a duplicate of a filed task, and the importer, which copies what its source says.
   - The panel, the table and the link form show the sentence. The bulk bar says how many tasks are archived. The chat and the MCP show the sentence too.
   - The one rule is `core.assert_task_takes_new_work`. Fence: `test_projects_archived_readonly_r8.py` (R8).

## 9c. The task card (D172, 2026-11-03)

**Status:** 📋 SPEC. The design record is `project-docs/research/task_card_redesign_2026-11.md`. Its mockup put an Ask line on the card. D172.4 replaced that with the AI pill.

**The frame and the tabs:** `one_record_card.md` (D181) owns them. ORC-2 and ORC-3 move this card onto them. This section keeps the card's content.

### 9c.1 What is wrong today

- **The chat goes away.** The card covers it. The Calendar card is a `fixed inset-0 z-[80]` window (`TaskFocusModal.tsx:64`). The Projects full card is `fixed z-50` (`projects/page.tsx:5809`). The phone card is `z-[60]`, over the bottom bar and its Ask tab (`:5575`).
- **Two status truths.** "Next action" (the member's list) sits beside the board status "Backlog".
- **Priority in four places.** "Urgent (auto)", "Low Priority", `Eliminate?` and "Not yet judged" all show at once.
- **Duplicates.** The title shows twice, and the project shows twice.
- **Too many live controls.** Ten controls sit in the header. Nine Details rows are all live controls.
- **Two cards for one task.** Calendar draws `TaskDetail`, and Projects draws its own panel.

### 9c.2 The slices

Each slice except TC-1 ships behind `NEXT_PUBLIC_TASK_CARD_V2`. None needs a migration.

| Slice | Task | What | Done when | Tier |
|---|---|---|---|---|
| TC-1 | 1527 | The pill stays. No card covers the AI pill, and Calendar publishes its open task to the assistant's facts | At each width, with a card open (side or full), the pill shows and opens the assistant. The facts name the open task in Projects, Tasks and Calendar | MEDIUM |
| TC-2 | 1546 | The task chip in the pill (D172.4 to D172.6): a removable reference, one chat per task, and the Re-clarify and Fill details chips | A message with the chip goes to the task's chat and carries the task as context. Removing the chip sends to the normal chat. A change still asks on its card | MEDIUM, with the full review |
| TC-3 | 1547 | One card everywhere: Calendar and `/tasks` use the Projects card. The side panel by default, and expand to full screen | The same component draws the card on the three surfaces. Expand and Escape work on each | MEDIUM |
| TC-4 | 1548 | Read first: the header, the title and status pill, the five facts, edit on click, "More details" | Each fact reads as text and opens its editor on one click. The header holds at most five controls | LOW |
| TC-5 | 1549 | The My plan line | My plan folds to one line by default and opens in place. Only the member sees it | MEDIUM |

### 9c.3 Fences

- TC-1: a test that the card layers sit below the pill's layer at each width.
- TC-2: a test that the chip adds the task to the assistant's facts and routes to the task's chat.
- TC-3: a source scan that no surface draws a second task card.

Each fence is advisory until its slice builds.

## 9d. Personal work: Done in the inbox, a task with no project, the two space names, and My tasks in the sidebar (2026-11-18)

**Status:** 🔨 MW-1 is merged (task 3753, PR 4915). MW-2 is built (task 3754, 2026-12-27). MW-3 and MW-4 are not built. The owner asked for this on 2026-11-18, in chat, with a capture of My tasks. The owner accepted the recommendations of §9d.5 the same day. Verified against `origin/main` at `f4c6ff08f`. Metorite: spec task 3759, slices MW-1 to MW-4 are tasks 3753 to 3756, and the demo is task 3757.

### 9d.1 The owner's asks

The words are the owner's, so they sit in a block that the linter does not read.

```text
In my task inbox, I might want to close a task directly in the task inbox in
case I've already done it without clarifying, so that capability should be
there.

My tasks should be able to just hold tasks without the need to be in a
particular personal or company project.

Instead of personal, call it personal space. Which, when hovered, you can
specify that these are the personal spaces that are visible only to you and
separate from the organization, which can house personal projects. Similarly,
the other spaces, instead of spaces, you call it Org Spaces. And simply tells
the user that this is the space for company organization, which is shared with
everybody in the company.

Just check out whether the specs for being able to change the visibility and
create teams and groups that will have different kinds of visibility for the
projects have been factored in. This will eventually be built out later.

On the left sidebar inside personal center. I want my tasks to also appear.
Basically, that's just the projects app, but the view with my tasks. [...] it
opens the same app, basically.
```

The owner also asked for a brainstorm about Calendar and the chat. The reply to the owner holds it, and it points at the slices that exist (§9d.6).

### 9d.2 What the code does on 2026-11-18

- **The inbox has no Done.** An inbox row offers Edit, Snooze, Someday, Reference and Clarify (`app/tasks/components/InboxCard.tsx:313-350`). The row menu offers Move to project and Delete, or Not mine and Open on board (`app/tasks/lib/inbox.ts:96-140`). No row closes a task. The server already has the close: `POST /projects/tasks/{id}/complete` (`gateway/routes/projects/personal.py:2729`), whose docstring says "Tick a task off from my inbox". The store calls it for a DONE disposition (`app/tasks/lib/taskStore.ts:1134`). No spec forbids a close from the inbox. D170 says only that the inbox holds captures.
- **Every task has a project.** `pm_tasks.project_id` is `NOT NULL` (`infra/postgres/146_projects.sql:192`). A personal task is a private task in the member's personal project (D53.3). `ensure_personal_project` makes that root once for each member (`personal.py:481`).
- **A quick add in My tasks goes to the inbox.** It files the task to the personal root (`app/projects/lib/myTasks.ts:516`), where it reads as INBOX (`MyTasksSpace.tsx:24`). So a task added under Today or Next does not show in Today or Next. Only the Board view offers a quick add (`MyTasksSpace.tsx:757`).
- **The two section names.** "Personal" is `PERSONAL_SECTION_LABEL` (`app/projects/lib/personalTree.ts:20`). Its hint "Private to you" (`:23`) shows through a native `title` (`page.tsx:738-741`). "Spaces" is `SPACES_SECTION_LABEL` (`app/projects/lib/projectApps.ts:211`), drawn at `page.tsx:857` with no tip.
- **An org space is not always open to everyone.** Visibility is a set of grants in `pm_project_grants` (D-PM-3). A new space gets an `org` grant, so everyone in the company sees it. Its lead or a settings admin can remove `org` and grant a team (`group:<slug>`) or one person (D12, D-OP-11).
- **My Tasks left the sidebar on 2026-10-25** (D-OP-1, D-OP-5). The `/tasks` pane is `preview` (`lib/nav.ts:201-212`), and `/tasks` redirects to `/projects?app=my-tasks&chip=today` (`lib/tasksRedirect.ts`). The shell marks an entry active by its path only (`lib/shell/shellNav.ts:394-397`). So an entry whose address holds `?app=my-tasks` never shows active.

**The visibility check (the owner's fourth ask).**

| Part | State | Where |
|---|---|---|
| Grants on a space or a project: everyone, a team, or one person | BUILT on the server | `GET`, `POST` and `DELETE /projects/nodes/{id}/grants` (`routes/projects/tree.py`), D12, D-PM-3 |
| Change access from the chat | BUILT, with an approve card | `grant_access` and `revoke_access` (OP-6b) |
| Teams | BUILT. A team is a group, and an admin makes it | `/settings/groups` ("Teams"), `routes/admin/groups.py` |
| A team view, a team chip, and sharing a space with a team | PLANNED, not built | `project_management_app.md` §14.9, T-1 to T-7 (tasks 2532 to 2538), flag `TEAMS_ORGS` |
| A screen in Projects that shows and changes who can see a space or a project | NOT SPECIFIED until this section | The app reads the grants (`app/projects/lib/api.ts:2490`, `page.tsx:1693`) and writes none. §14.9 now holds it as T-8, Later |
| A personal space shared with anyone | Refused by design | D-OP-2, D-OP-15. "Move to a project" is the way to share |

### 9d.3 The design

1. **Done in the inbox.** Each inbox row, card and table, gets one Done act beside Clarify. It closes the task through the store's DONE path, so the request is `POST /projects/tasks/{id}/complete`. A parent with open subtasks asks first (D-PM-38). The act shows a toast with Undo, and Undo puts the task back in the inbox. Clarify stays the main act of a row. A close is not a clarify, and D170 does not change.
2. **A task with no project, in the member's eyes.** D53.3 does not change: the personal root holds the task. The change is what the member sees and where the task lands.
   - A quick add in My tasks takes the chip on screen. Today gives Next with a start date of today. Next, Waiting and Someday give that disposition. All and New give Next.
   - The task never lands in the inbox. Only Capture and the inbox's own add make a capture (D170).
   - One add row sits above the List, the Board and the Table. Its words name the list, such as "Add a task to Today". Done and Archive draw no add row. A day of the Calendar takes the same rule, with that day as the due date.
   - An add under New lands in Next, so the new row does not show under New. A toast says "Added to Next" and offers "Show Next". Behind a filter, the toast says that the filter can hide the task.
   - A task in the personal root shows no project chip on its row. The task panel shows "No project", with "Move to a project" (D53.4).
   - `POST /projects/my/tasks` takes two optional fields: `disposition` (NEXT, WAITING or SOMEDAY) and `start_date`. Any other list is a 422, and nothing is saved. With no `disposition`, the task is a capture, as before. No migration.
3. **The two names, with tips.** The name and the tip come from the two constants of §9d.2. So every place that reads them changes at once.
   - "Personal" becomes **"Personal space"**. Tip: "Only you can see this space. It is separate from your company's spaces. Keep your personal projects and tasks here."
   - "Spaces" becomes **"Org spaces"**. Tip, accepted (Q-MW-1): "Your company's shared spaces. A new space is open to everyone in the company. Its lead can limit it to a team." The owner's words were "shared with everybody in the company". That is false for a space that its lead limited, so the owner accepted this text.
   - Each tip uses `InfoTip`, so it opens on hover, on keyboard focus and on a tap. The native `title` at `page.tsx:738-741` goes (rule 12 of the UI contract).
   - This amends the display name of D-OP-2. The stored name does not change.
4. **My tasks in the sidebar.** "My tasks" returns to Personal Center as a link into Projects. It opens the same app, in the My tasks view. It is not a second app.
   - Flip the `/tasks` pane (`lib/nav.ts:201`) to `live`, with the label "My tasks". Keep its manifest and its gate, `feature:tasks` (D-OP-4).
   - While the My work flag is on, the entry links straight to `/projects?app=my-tasks`. So the click makes no redirect hop. A member with `feature:tasks` and no `feature:projects` keeps `/tasks`.
   - The shell's active rule gets one case. On `/projects` with `app=my-tasks` or `app=my-inbox`, "My tasks" is active and "Projects" is not.
   - The live set grows by one, in three files at once: `lib/nav.ts`, `launch_surface.md` §2 and `lib/nav.test.ts` (`LIVE_SET`).
   - This amends D-OP-5, by the owner, 2026-11-18.

### 9d.4 The slices

One rung (D211). Its demo is task 3757, on production. The owner closes a capture from the inbox and adds a task under Today with no project. Then the owner reads both tips and opens My tasks from the sidebar.

| Slice | Task | What | Done when | Tier |
|---|---|---|---|---|
| MW-1 | 3753 | Done on each inbox row, card and table, with Undo (§9d.3 item 1) | One tap closes a capture. The count drops at once. Undo puts it back in the inbox. A parent with open subtasks asks first | LOW. UI gate |
| MW-2 | 3754 | A quick add in My tasks takes the chip on screen, in the Board and the List. A task in the personal root shows "No project" (§9d.3 item 2) | On each chip, the new task shows in that chip at once, and never in the inbox. Its row has no project chip. "Move to a project" moves it | STANDARD. UI gate |
| MW-3 | 3755 | "Personal space" and "Org spaces", each with its tip (§9d.3 item 3) | Both names show in the rail, the pickers and the phone sheet. Each tip opens on hover, focus and tap. No native `title` stays | LOW. UI gate. Q-MW-1 answered |
| MW-4 | 3756 | "My tasks" in Personal Center, linked into Projects, with the active rule (§9d.3 item 4) | One click opens My tasks in Projects. The entry shows active there, and "Projects" does not. The three files agree | STANDARD. UI gate |
| T-8 | 3758 | The access panel of a space or a project. Owned by `project_management_app.md` §14.9 | Later. Not on this rung | — |

MW-1, MW-2 and MW-3 touch different files, so they can run at once. MW-4 touches the shell, so it runs alone. Each UI slice states its interaction in one sentence and puts its captures on the "Visual review:" line (rule 14). This adds no new flag. Each change sits inside My work, behind the My work flag.

### 9d.5 Questions for the owner

**The owner answered on 2026-11-18, in chat: "go ahead with your recommendations".** So Q-MW-1 to Q-MW-3 are ACCEPTED as recommended, and MW-3 no longer waits.

| # | Question | Recommendation |
|---|---|---|
| Q-MW-1 | The tip of "Org spaces" | The accurate text of §9d.3 item 3: a new space is open to everyone, and its lead can limit it to a team |
| Q-MW-2 | A task with no project | The member sees "No project", and the personal root holds the task. The store and D53.3 do not change |
| Q-MW-3 | A quick add under All or New | It makes a Next task. It never makes a capture |

### 9d.6 Fences

- MW-1: a vitest that the Done act calls the DONE path and that Undo restores the inbox row (`app/tasks/lib/inboxDone.test.ts`). `tests/unit/test_chat_parity.py` stays green, because the request already exists.
- MW-2: a vitest of the chip-to-disposition rule (`app/projects/lib/myTasks.test.ts`). An R8 test that the create route stores the disposition that it takes (`tests/unit/test_projects_my_tasks_add_r8.py`).
- MW-3: a vitest that each name and tip comes from its one constant, and that the rail draws no native `title`.
- MW-4: `lib/nav.test.ts` (`LIVE_SET`), and a vitest of the active rule for `app=my-tasks`.

Each fence is advisory until its slice builds.

**The brainstorm, by its owners.** The chat that changes the calendar is CE-7b (`calendar_events_reminders.md`). A capture with a time is CC-1, task 1968 (`my_day_command_centre.md`). A drag from a list onto the day is CC-6, task 1974. Chat parity for the day is CC-10, task 1978. This section adds no slice for them.

## 9e. The project header: the title, one plain line, and About (2026-11-27)

**Status: HDR-1 is built on branch hdr1-header-mt-0e18ffaf (task 4072). HDR-2 is not built. ORD-0 (task 4069) wrote this section.** PR 2915 dropped it, and ORD-0b (task 4161) landed it on 2026-11-28. HDR-1 is rung 1 of the ladder in `project_management_app.md` §13.9.5.

### 9e.1 The owner's ask

```text
You can also plan on fixing the description or the title of the project in the
project view. It just looks a little weird. It should just display the title of
the project with a small description underneath. Right now, it is just a
hodgepodge of text on the top. Think of a really good UX and UI to display this.
```

The capture showed the header of Metorite Application with the compact chrome on. The first line read "▍## Start here: the project map (2026-11-11, by the gratification ladder) Metorite is one platform with one task store. Each app below is ...", then "36 need attention", "Needs attention 36" and "Agents".

### 9e.2 What the code does on 2026-11-28

The lines are those of `src/app/projects/page.tsx` at main c750d72b5.

- **The title loses its room.** `page.tsx` (lines 6538 to 6551) puts the title (`h2`) and the description (`p`) in one flex line. Both truncate. A long description takes the line, and the title shrinks to one character. That is the "▍" in the capture.
- **The description is raw Markdown.** `subtitle` (line 5049) is the stored `description`, joined with the aggregate note. One line of plain text shows the heading marks and runs the paragraphs together. The description of a big project is an agent brief of some kilobytes, and agents read it through `get_project`. So the fix is in the display, and the stored field does not change.
- **The attention count shows twice.** The SW-11a badge (line 6561) reads "36 need attention". The lens button in `headerTools` (line 5095) reads "Needs attention 36".
- **Two doors are named Agents.** The lens button in `headerTools` (line 5123) opens Agents at work. The Agents tab (SW-112) opens the map of the project.

### 9e.3 The design

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ Metorite ›  Metorite Application                ⚠ 36 need attention  ⋯ │
│ Metorite is one platform with one task store. More · 12 sub-projects     │
│ Overview  Board  List  Table  Calendar  Timeline  Agents  + View         │
└──────────────────────────────────────────────────────────────────────────┘
```

The sketch shows the layout. Its counts are examples.

1. **The title has its own line.** The title is the first thing in the header, in the subhead size. It never shares its width with the description. It truncates only at the edge of the line, and its tooltip holds the full name.
2. **The place comes before the title.** The muted name of the parent and "›" come before the title. The parent of a project is its space, and the parent of a sub-project is its project. A click on the parent opens it.
3. **One plain line under the title.** The summary line shows one line, made from the description by `projectSummary`:
   - It skips headings, tables, lists, code and quotes.
   - It takes the first paragraph that is left, and drops a bold label at its start, such as "**What this app is.**".
   - It removes the Markdown marks.
   - It keeps the first sentence. Under 40 characters, it adds the next sentence.
   - It keeps at most 160 characters. A longer line stops at the end of a word, with "…".
   - When no paragraph is left, the line is the text of the first heading, with its marks removed and the same cut. "More" shows when anything else follows. An empty description gives no line.
4. **More opens About.** When the description holds more than the line, "More" ends the line. It opens **About this project**: a popover on a desktop and a sheet on a phone. About draws the whole description with `MarkdownBody`.
5. **The facts follow the line.** "12 sub-projects" replaces "Includes 12 subprojects" at the end of the summary line, after a dot.
6. **No description, no second line.** The header then shows the title only. HDR-2 adds "Add a description" for a member who may edit the project.
7. **One attention control.** The badge and the lens button become one button, "36 need attention". It is pressed while the lens is open, and it hides when the count is 0.
8. **The phone.** On a real phone (below 768 px, `isMobile`) the page draws the compact `AppTopBar` and no header. The title in that bar opens About as a sheet. In a narrow desktop pane (below 640 px), the summary line hides. A tap on the title opens About.
9. **The one look.** The title, the line and About take their colours and sizes from `globals.css` and the tokens of `DESIGN_SYSTEM.md`. They add no colour of their own.

**The real descriptions are the test.** The rule must give a useful line for the two long briefs on the board:

| Project | The line that `projectSummary` gives |
|---|---|
| Metorite Application | "Metorite is one platform with one task store." |
| Projects/Tasks App | "The Projects and Tasks app: spaces, projects, tasks, the board canvases, planning (cycles, epics, Goals), templates, and the same acts in chat and over the MCP." (160 characters, so it fits) |

### 9e.4 The slices

| Slice | Task | Scope | Done when | Risk |
|---|---|---|---|---|
| **HDR-1** | 4072 | **Built** (branch hdr1-header-mt-0e18ffaf). Rules 1 to 5 and 7 to 9, and HDR-Q1 (§9e.5). `lib/projectSummary.ts` is new, with its test | Metorite Application shows its full title and the line of the table above. More opens the whole description. The attention count shows once. The header shows no Agents button while the Agents tab shows. `visual-review` passes at four widths, in light mode, at compact density and under a changed accent. The owner sees the captures on the task before the merge (D145), because the owner asked for this look | STANDARD UI |
| **HDR-2** | 4073 | Rule 6. Edit in About for a member who may edit the project, through the existing project update route | A member who may edit sees "Add a description" and Edit. A member who only reads sees neither. No new route | STANDARD UI |

HDR-2 depends on HDR-1. The demo of HDR-1 is task 4074.

### 9e.5 The owner's decision

| # | Question | Decision |
|---|---|---|
| HDR-Q1 | The header has an Agents button (the lens Agents at work) beside the Agents tab (the map). Must the button leave the header while the Agents tab shows? | **Yes. Decided by the owner on 2026-11-28, in Claude Code chat ("go ahead with your recommendations").** One name opens one place. HDR-1 builds it, because HDR-1 already changes `headerTools`. Where the Agents tab does not show, the button stays. AMR-21 (task 4379, 2026-11-30) keeps this rule. Whether the button goes where the tab does not show is an open question for metorite-78 (`agent_coordination.md` §3.12.22) |

### 9e.6 Fences

- HDR-1: `src/app/projects/lib/projectSummary.test.ts` (new). It holds the two real descriptions above, a description that is only a heading, an empty one, and a long first sentence. `src/app/projects/components/compactChrome.test.ts` (extended): the title and the line sit on two lines, one attention control shows, and no Agents button shows while the Agents tab shows. `src/lib/theme/conformance.test.ts`.
- HDR-2: a vitest of who sees Edit. `tests/unit/test_chat_parity.py` stays green, because no route is new.

Each fence is advisory until its slice builds (R7).

## 9f. The plain flow: plain words, the guess before Enter, and the sort card (2026-12-23)

**Status:** ACTIVE, approved by the owner on 2026-12-23 in chat, on the clickable mock of task 6559. PF-1 (§9f.4) is BUILT 2026-12-23 (task 6576). PF-2 (§9f.5) is BUILT 2026-12-23, dark behind `PLAIN_FLOW_ORGS`. PF-3a, the safety of the guess (§9f.5), is BUILT 2026-12-27, dark behind the same flag. PF-3 (§9f.6) is BUILT 2026-12-27, for one task and for a paste of several lines, dark behind the same flag. The box of My tasks (PF-3c) is BUILT 2026-12-27, dark behind the same flag. PF-4, the sort card (§9f.7), is BUILT 2026-12-27, dark behind the same flag. The eval of PF-2 has not run on real tasks, so do not flip the flag. Verified against code on 2026-12-23, at `c1415b498a`. The board holds the state (D118): epic 6575. The decision is D274.

**Intent page.** `project-docs/research/projects_plain_flow_2026-12/README.md` holds the owner's words, the mock and the counts. The mock sets the look and the flow. Where this section and the mock disagree, this section wins.

### 9f.1 The rule

The fewest steps from capture to done. The app shows a guess, and the member confirms it. The GTD method stays below the screen, and its words leave the screen.

### 9f.2 Scope and non-goals

**In scope.** The words (§9f.4), the guess (§9f.5), the capture line (§9f.6) and the sort card (§9f.7).

**Not in scope.** Each of these needs its own word from the owner:

- **Filing with no Enter.** The member always sees the guess and presses Enter.
- **Fewer dispositions.** The store keeps every disposition of `task_manager_app.md` §13.4.
- **The inbox as a strip with no list of its own.** To sort keeps its place in the sidebar.
- **The warning that somebody else is on the same work.** The owner asked for it on 2026-12-23. It belongs to `agent_coordination.md` and `project_alignment.md`.
- **The Friday tidy-up card in My Day.**

### 9f.3 What the code does on 2026-12-23

- **The capture box already takes a project.** `CaptureProjectChip.tsx` opens on a click or on `#`, and `captureLine` and `captureTo` (`app/tasks/lib/taskStore.ts`) file the line. The chip reads "My task inbox" until the member picks, so nothing tells a new member about it. My Day passes no targets, so `#` does nothing there.
- **A capture that names a project still waits in the inbox.** `inboxRows` (`app/tasks/lib/inbox.ts`) reads the disposition, and D170 item 1 keeps the capture there until the member plans it.
- **The AI proposal cannot run before Enter.** `POST /tasks/items/{id}/clarify` (`routes/tasks/ai.py`) needs a saved task, and it waits for a model.
- **The AI proposal sees personal projects only.** `projects_for` (`item_lens.py`) reads the personal tree. CL-2 (task 1610) owns that gap and is not built.
- **The similar-task search does not fit this job.** `similar.find_similar_tasks` runs under the member's grants. But it returns only bugs, tickets and untyped intake tasks. Its vector of a typed text is a metered call with a limit of 2 seconds.
- **A grant has no level.** A member who can see a project can add a task to it. `core.assert_holds_tasks` refuses a space and a folder.
- **A capture saves first.** `captureTo` creates the task in the personal root at once. Only the move to a company project waits for Undo, and the disposition stays INBOX after it.
- **The panel asks in two steps.** `ClarifyPanel.tsx` asks Sort (five picks) and Shape (size, owner, when, where). A company board also asks for its lane and required fields. "Accept & next" already accepts a proposal in one press.
- **Undo exists.** `deferCommit` (`app/tasks/lib/promote.ts`) waits 5 seconds before it sends, so Undo stops a move before anybody gets a notification.
- **Letter keys are gone.** The owner removed them on 2026-10-13. Fence: `app/tasks/lib/noLetterKeys.test.ts`.

### 9f.4 The words (PF-1)

`app/tasks/lib/viewTitles.ts` becomes the one source of these words. A screen reads the word from there and never types it.

| Today | The new word |
|---|---|
| My task inbox, and "Inbox" alone where it means this list | To sort |
| Capture now, clarify later | Write it down now. Sort it later. |
| Clarify, Clarify next | Sort, Sort now |
| N to process | N to sort |
| Mind sweep | Add many at once |
| Tickler | Comes back on a date |
| Sort it — what kind of thing is this? | Is this something to do? |
| Do now · 2 min | Do it now |
| Actionable | A task |
| Reference | Keep as a note |
| Someday, Someday / Maybe | Maybe later |
| Trash | Delete |
| Shape it — these combine freely | Details |
| The next physical, visible step… | What do you do first? |
| Waiting For | Waiting on someone |
| Accept & next | Looks right |
| Re-clarify | Change |
| Next action, as the label of the first step | What to do first |
| Next action, as the list that holds a task | My tasks |
| Trigger list | Ideas to jog your memory |
| Un-snooze | Bring back now |

1. **"Do it now" and "Done already" are two acts.** The first is the two-minute pick of the panel, and its behaviour does not change. The second closes the task (MW-1, §9d.3 item 1).
2. **Only the words change.** The ids `my-inbox`, `INBOX`, `SOMEDAY` and `REFERENCE`, the routes, the tool names and the log keys stay.
3. **The chat uses the new words too.** The text of `skill_my_tasks`, `skill_projects` and the Projects manifest changes where a member reads it. The old words stay as words that Mira understands, so "clarify my inbox" still works.
4. **"Personal space" and "Org spaces" are MW-3** (task 3755). PF-1 does not touch them.
5. **The rule that keeps it so is U16.** The UX lint reports a GTD word that a member can read: Clarify, Re-clarify, Tickler, Mind sweep, Actionable, Someday, Waiting For, "next physical", "Next action", "Trigger list" and "Un-snooze". It reads the surfaces of Projects, My Day and the task cards. It skips text that a member wrote, such as a task title. The rule lives in `e2e/visual/uxRules.ts`, with its row in `UX_RUBRIC.md`, one ledger row and one fixture.
6. **The email inbox keeps its name.** The word "Inbox" changes only for the task list.
7. **A removed task says only what the code knows.** A personal task says "Deleted", a board task says "Removed from my lists", and an unknown or mixed set says "Removed" (`placeOf` in `removal.ts`, fence `removal.test.ts`).

### 9f.5 The guess (PF-2)

`POST /projects/my/guess` takes `{text}`, at most 500 characters. A longer text gets a 422, and the route does not cut it. So a screen sends the first 500 characters. It writes nothing. The answer is:

```text
{ strength: "strong" | "weak" | "none",
  project: {id, name} | null,
  why: {kind: "name" | "similar", words: [..]} | null,
  others: [{id, name}] }          at most 2
```

1. **It ranks and does not ask a model.** The first signal is a project name, or a clear part of it, in the text. The second is the projects of tasks that share words with the text. That is a new read in `similar.py`. It takes tasks of all types, and it reuses the visibility clause and the word rules of that file. Epic 1607 keeps the one clarifier, so this route adds no prompt. Four rules bind the words:
   - **Title only.** A like task matches on its title, and not on its description. On synthetic data, a read of the descriptions took more than ten times as long.
   - **Whole words in any script.** A vowel sign stays in its word, so Hindi and Tamil names work.
   - **A short word needs the whole name.** A word below 3 characters counts only when the text holds the whole name as one phrase. "Vitamin C or D" does not find the project "C D". A name of short words only ("PM", "R&D") is never strong by itself, because "call Ravi at 5 PM" says nothing about the project PM. Like tasks that agree on two words or more can still make it strong. One shared word cannot: "Lunch at 5 PM" stays weak when the project PM holds the task "Team lunch".
   - **A known limit.** Japanese, Chinese and Thai put no space between words. The guess finds a name there only when a space or a sign stands around it. A test of the letters alone gives wrong answers: the name of Tokyo (東京都) holds the name of Kyoto (京都). So the guess misses the project, and the screen shows "To sort".
2. **It answers only projects where the member may add a task.** The rule has three parts: `vis.project_clause`, no archived project or parent, and no space or folder (`core.assert_holds_tasks`). The guess answers no personal project and no Area. The rule binds the similar tasks too, because an assignee can see a task in a project that is closed to them. The organization comes from the session (R5). The `why` words come from the member's own text, so they show nothing about a hidden task.
3. **It makes no embed call.** It uses the text search only, so it costs nothing and does not wait. The target is 300 ms at p95. Each statement has a time limit of one second (`READ_MS`). Past it the answer is `none` with a 200, and the log says `timeout`. The limit binds each statement and not the request, and a wait for a connection is outside it. So the screen has its own limit too (§9f.6 item 4).
4. **A strong guess has a bar and a gap.** The first project must reach a score of **0.75**, and it must lead the second one by **0.25**. Both run from 0 to 1, and they are `STRONG_SCORE` and `STRONG_LEAD` in `guess.py`. ⚠️ **They are starting values.** The eval has not run, because no reduced production copy was on the build PC on 2026-12-23. With these values, the whole name of a project is strong, except a name of short words only. **A finished project is never strong.** Its run state, or the state of a parent, is done or stopped. It still takes a task, so the guess offers it as a weak one. One shared word of a task title is never strong. Run the eval before PF-3 shows a guess. Then set both numbers from its last table, and write them here with the shares.
5. **The eval comes before the screen.** It takes tasks that people filed on company boards, hides the project, and asks for it again. The new read takes a list of task ids to leave out, so a task never counts as its own similar task. It reports the share of strong guesses and the share of them that are right. The bar is 80% right. The script is `scripts/eval_project_guess.py` (new). It runs on the reduced production copy, and its report holds counts only.
6. **The flag is `PLAIN_FLOW_ORGS`**, default empty. Off, the route answers 404 before any SQL. The screens read that 404 as off, and they keep the capture line and the panel of today. A screen draws the controls of today until the route answers 200. The route does not need `SIMILAR_TASKS_ORGS` or `TASK_VECTORS_ORGS`. A body that is not JSON gets a 422 while the flag is off, because the server reads the JSON first. It runs no SQL either.
7. **The log holds no text.** One line for each guess holds the strength, the kind and the time. Each refused body gets a 422 that holds none of its text (`gateway/no_echo.py`). ⚠️ For a body with a dict field, the 422 holds the KEY of the dict. This body has no such field. Fence: `tests/unit/test_projects_guess_body.py`. PF-3 adds one line, `projects.filing`, for each task that a capture line made: kept, changed or none. The client sends the word in `filed`, on the organize request, or on the capture when the task stays private. "Changed" is a pick that took the place of a strong guess. An Undo sends no request, so it writes no line. When you read the share for the flip, compare the lines with the strong guesses too.
8. **A weak guess fills `project` too.** `project` is the best one, and `others` holds at most two more. So a weak answer can hold three projects. A screen shows two: `project` first, then the first of `others`. It reads `strength` before it files, and it never files a weak guess.
9. **The chat has no tool for it.** The route is class X in the manifest of Projects. The chat finds a project through its own tools and then files the task.

### 9f.6 The capture line (PF-3)

One shared component draws the line under each capture box: To sort, My tasks, My Day (`MyDayCapture.tsx`) and Quick Capture. The interaction in one sentence: the member types, the line says where the task goes, and Enter files it there.

1. **A strong guess.** "Goes to Website redesign · You · Tomorrow", then "Enter to add · Tab to change". Each part is a button that opens its own picker. The project picker is `WherePicker`.
2. **A weak guess.** "Goes to To sort", with up to two projects to press: `project`, then the first of `others` (§9f.5 item 8). A person in the line has no effect there, because a private task cannot go to a colleague. The line says so: "Pick a project to give this to Ravi". In My tasks, MW-2 rules: the line reads "Goes to My tasks", and the task never lands in To sort (§9d.3 item 2). There the task is in the list on the screen at once (`fileInList`), and the project comes after the Undo time. A project keeps it in Waiting or Maybe later, when the member typed it there. A line with a person goes to Waiting, from each list. Undo and a refusal keep it in My tasks. A paste of several lines in this box makes one title, as today.
3. **What the words set.** `#` picks a project, as today. `@` picks a person. A date word sets the due date, and a line with two different days sets none. A day that names no due day sets none: "every Monday", "last Friday", "Monday's minutes", "Black Friday". "Ask", "tell" or "remind" before the name of one member sets that person. The app shows the person before Enter, and offers only people who can open the project. When two members match the name, or the second word is the name of somebody else, the person stays "You". A lower-case word after `@name` is no part of the name, as in "@ravi check the pump".
4. **Enter never waits.** The request starts 250 ms after the last key. The line drops a request that has no answer after 2 seconds. When no answer has arrived, the line goes where a weak guess goes. The app does not move the task when the answer comes later.
5. **The member's pick wins.** A guess that arrives after a pick changes nothing. An answer for an older text is dropped.
6. **A filed task is planned (D274).** Enter on a visible project sets the disposition: Next for the member, Waiting for another person. So the task shows on the board and in My tasks, and not in To sort. The write is one call to `POST /projects/my/tasks/{id}/organize` with the kind, `project_id`, `assignee` and `due_at`. It is one transaction, so no half-filed task exists. `next_action` is the title, because the route refuses a filing without it. `assignee` goes only for another person, as `{name, email}`, because the route reads any assignee as a hand-over.
7. **Undo.** The capture saves at once, so no text is lost. The filing waits 5 seconds in `schedulePromote`, and To sort hides the row in that time. Undo stops the filing, and the task shows in To sort. Nobody gets a notification before the 5 seconds end. When the tab closes in that time, the task stays in To sort. A reminder that the line made stays with the task. For a capture that goes to To sort, the Undo of My Day keeps its act of today and removes the capture. `PromoteToast` and `PromoteHost` mount only in `/tasks` and `MyWorkHost.tsx` today. PF-3 mounts each one once for the whole app and removes the other mounts.
8. **A required field.** When the project needs a field, Enter opens the existing promote dialog (`PromoteDialog`) with the project, the person and the field in it. Move then sends the one organize request, with `custom_fields`.
9. **Many lines.** A paste of several lines makes one row for each, at most 20 at a time. The other lines come after the first 20 are in. Each row shows its own guess, and one Enter files them all with one Undo. `fileMany` saves the lines in one transaction (`POST /projects/my/tasks/batch`), and `schedulePromote` holds the batch. A line with no project stays in To sort, and so does a line whose project needs a field. The toast says how many stay. A task that the member deletes in the 5 seconds leaves the batch, and the others still go. At most four guesses run at one time. A paste makes no reminder. Shift+Enter keeps its act of today, "AI split".
10. **On a board,** the box of that project keeps its project. The guess does not run there.
11. **A named time today** keeps its reminder (D-MD-7). In Quick Capture, a reminder makes no task, so no line shows with it. The line holds the due date there, so the form offers only the reminder.
12. **The phone.** At 390 px the parts wrap below the box, and the key hints do not show. Each target is 44 px high.

### 9f.7 The sort card (PF-4)

To sort opens on one card. A switch shows the list, and the app remembers the choice. The interaction in one sentence: read one sentence, press one button, and the next card comes.

1. **The card.** It shows the source, the title and one sentence: "Put it in Website redesign for you, no date". Each part is a button. A line below says why, for example "It mentions 'pricing page'".
2. **Looks right** is the one main button. It files the task as §9f.6 items 6 to 8 say.
3. **A weak guess** says "I'm not sure where this goes". It shows up to two projects, "Another project" and the main button "Keep in My tasks". That button makes a Next task with no project (MW-2).
4. **Change** opens the project picker. "All details" in it opens the full panel, so no field is lost.
5. **Done already** closes the task through the DONE path of MW-1. **Maybe later** sets Someday. **Not a task** offers "Keep as a note", which is the Reference of today, and "Delete".
6. **The project comes from PF-2.** The card shows at once. The main button waits for the guess, 2 seconds at most. So no Enter files a place that the member did not see. The steps and a clearer name still come from the clarify proposal. The app asks the model only when the member presses "Suggest steps". A member can also rename the task on the card.
7. **The keys** are Enter for the main button, the left and right arrows for back and skip, Escape, and Ctrl+Z for Undo of the last card, through `isUndoShortcut` (`src/lib/keyboard.ts`). The card lives in `app/tasks`, and it adds no letter key.
8. **The end** says "All sorted", with one button to My tasks. A skipped card comes again before the end.
9. **The phone.** The card fills the width. The main button is full width at the bottom, in reach of the thumb. The other acts wrap above it.
10. **Undo.** One Ctrl+Z takes back the last act only. A filing that is sent has no Undo (D62), and the key then does nothing. To sort hides a task while its filing is on its way (`sendingIds`). A refusal shows the task again. The key also brings back the last card, after "All sorted" shows.
11. **What the task has already wins.** An Area, a board and a due date of the task are the first picks. On a board task, a name in the words never picks another person. "Tomorrow" counts from the day of the capture, and a day that is past sets no date.
12. **A changed date goes last.** Organize cannot clear a date, and a hand-over keeps the old one. So that date is written after the filing, and an Undo or a refusal leaves the old date. An Undo of a task in My tasks or an Area puts its place and its date back. Steps that were made stay. A hand-over on a board has no Undo.
13. **The flag.** The card and the switch show only after the guess route answers. With the flag off, To sort is the list of today.

### 9f.8 The slices

| Slice | Task | Rung | Done when | Tier and gate |
|---|---|---|---|---|
| PF-1 The words (BUILT 2026-12-23) | 6576 | 1 | Each word of §9f.4 shows and no old word shows. U16 reports its fixture. "Clarify my inbox" still works in chat | STANDARD UI. AGENT-SAFE |
| PF-2 The guess | 6577 | 2 | The R8 suite proves that no hidden, archived or foreign project shows, and no space or folder. The eval passes the 80% bar. p95 is 300 ms or less | HIGH. AGENT-SAFE. Dark |
| PF-3a The guess is safe to show | 6925 | 2 | "Call Ravi at 5 PM" does not file in the project PM. A finished project is weak at most. A read past its limit answers `none` | HIGH. AGENT-SAFE. Dark |
| PF-3 The capture line, one task | 6578 | 2 | In To sort, My Day and Quick Capture, one Enter files a strong guess, and it is not in To sort. A slow guess never blocks Enter. Undo stops the filing, and nobody is notified | STANDARD UI. AGENT-SAFE. Dark |
| PF-3b Many lines | 6578 | 2 | Item 9 of §9f.6. One Enter files up to 20 lines, with one Undo | STANDARD UI. AGENT-SAFE. Dark |
| PF-3c The box of My tasks | 6955 | 2 | Item 2 (My tasks) of §9f.6. It needs the quick add of MW-2, so it merges after MW-2. The box never puts a task in To sort | STANDARD UI. AGENT-SAFE. Dark |
| The flip of `PLAIN_FLOW_ORGS` | 6580 | 2 | HathiLabs first. Every organization after seven days with 80% of strong guesses kept | OWNER-GATE (`enforcement-flip`) |
| PF-4 The sort card | 6579 | 3 | Ten items sort with Enter and the arrows. Undo works on the last card | STANDARD UI. AGENT-SAFE. Dark |

**The demos** are tasks 6581, 6582 and 6583, one for each rung. MW-1 (task 3753) is part of rung 1.

**The order.** PF-1, PF-2 and MW-1 can run at once. PF-3 waits for PF-1, PF-2 and PF-3a. PF-4 waits for PF-3. No slice needs a migration. Each UI slice shows its captures to the owner before the merge (D145), phone included.

### 9f.9 Fences

- PF-1: `viewTitles.test.ts` pins the words. `uxLint.test.ts` holds U16, its rubric row and the ledger row. These files pin old words, so the slice changes them: `captureTo.test.ts`, `myWork.test.ts`, `myWorkPanel.test.ts`, and the e2e specs `my-day-capture`, `projects-capture` and `projects-my-work`.
- PF-2: `tests/unit/test_projects_guess_r8.py` (new), against a real database. It also proves the 404 with the flag off, and that the log holds no text.
- PF-3: `captureLine.test.ts` (new) for items 3 to 8 of §9f.6: the late answer, the pick that wins and the cancelled send. `tests/unit/test_projects_plain_capture_r8.py` (new) proves the disposition of D274 against a real database. `tests/unit/test_chat_parity.py` reads the new fetch, and the manifest of Projects already holds its decision (class X), so it needs no row.
- PF-3b: `fileCapture.test.ts` ("fileMany") for the batch, its Undo and a delete in the window. `captureLine.test.ts` ("many lines") for the list marks and the limit of four guesses.
- PF-4: `sortCard.test.ts` for the walk, the sentence, the request and the Undo, and `fileSorted.test.ts` for the date and the place. `noLetterKeys.test.ts` stays as it is.

Each fence is advisory until its slice builds.

### 9f.10 Verification

```bash
uv run pytest tests/unit/test_projects_guess_r8.py tests/unit/test_projects_plain_capture_r8.py tests/unit/test_chat_parity.py
cd workbench/control_plane && npx tsc --noEmit
npx vitest run src/app/tasks src/app/projects src/lib/shell src/lib/theme/uxLint.test.ts
```

The eval is `uv run python scripts/eval_project_guess.py` (new, PF-2). It prints the share of strong guesses, the share that is right, and p95. Run it on the reduced production copy.

Run `bash scripts/dev_db.sh` first, or the R8 suite skips and reads green. Then run `visual-review` at four widths, in light mode, at compact density and under a changed accent.

## 9g. Project members and roles (PJ-MEMBERS, 2026-12-23)

**Status: ACTIVE, 2026-12-24. PJM-1 to PJM-8 are BUILT (tasks 6511 to 6515, 6647, 6721 and 6744, migrations 811, 815 and 821), dark behind `PROJECT_MEMBERS_ORGS`. PJM-6 and PJM-7 end and refuse the roles of a removed person with the flag off too. The switch-over of a company and the flip wait for the owner (§9g.4).** Verified against code on 2026-12-23, at `origin/main` `54d673e743`.

Epic: task 6503. The decision is **D-OP-18** (§7). Tier: HIGH, each slice. Shell manifest: no change, because this section adds no app, no nav entry and no command.

### 9g.1 The owner's ask and the four answers

```text
Can you make it such that if somebody is added to a particular project, then
they should have full permission to be able to make changes to the statuses
and tasks of that project? Make it such that if somebody is not admin, they do
not see all the projects and only see the projects that they have been added
to. There should be a setting somewhere where an admin should be able to see
all projects or only the project that they have been added to.
```

| Question | The owner's answer (2026-12-23, task 6503) |
|---|---|
| A project that is open to the company | "Browse and Join". The sidebar shows my projects only. An open project shows in "Browse projects", with Join |
| What a member may do | "All work, incl. delete". Any task in the project, its status columns and its templates. People, visibility and the project itself stay with project admins |
| Who adds people | "Project admins". The creator is the first one, and can make others. Org admins can do it everywhere |
| The change of existing projects | "Auto-add, switch at once". The people of the last 90 days become members, and each project becomes members-only in one step for each company |

### 9g.2 What the code does on 2026-12-23

- `pm_project_grants` holds `(project_id, subject)`. The subject is an email, `group:<slug>` or `org`. The row holds no role (`infra/postgres/146_projects.sql`).
- Three routes in `routes/projects/tree.py` read, add and remove a grant. No screen calls the two writes. The chat tools `grant_access` and `revoke_access` do.
- `tree.create_node_in` gives each new space an `org` grant. So each team project on production is open to everyone.
- Four routes in `routes/projects/admin.py` call `assert_can_manage_settings`: `create_status`, `patch_status`, `delete_status` and `set_status_set`. The apply of a template asks the same right in `templates.py` `_apply_statuses`.
- `authority.py` gives the delete of a task to its creator, to a lead and to an org admin. A move to another project follows the delete.
- `archive_node` and `unarchive_node` need only a view.

### 9g.3 The design

**1. One seam.** A member of a project is named by an email grant or a `group:` grant. The grant is on the project or on a project above it. No membership table exists. An `org` grant opens a project, and it makes nobody a member.

**2. The role.** `pm_project_grants.role` is `member` or `admin`, nullable, and NULL reads as `member` (R6). A `CHECK` holds the two words. An `org` grant takes no role: the route refuses `admin` on it with 422.

**3. A project admin** is a person with a grant of the role `admin`, on the project or above it. The `lead` of the project, or of a project above it, is one too. A write of `lead` also writes that person a grant of the role `admin`, because the `lead` column alone opens nothing. An org admin (`projects:settings:write`) is one everywhere.

**4. The membership read keeps the lines of `_VISIBLE_PROJECTS_SQL`.** It filters by the tenant, drops a sealed project, and drops a personal node of another person. So a stray grant on a personal tree gives no right (D-OP-15). The visibility SQL itself does not change in any slice.

**5. The rights.** `authority.py` is the one place. Each row adds to what a person may do today, except the row on archive.

| Act | Viewer (`org` grant only) | Member | Project admin | Org admin |
|---|---|---|---|---|
| See the project and its tasks | yes | yes | yes | yes |
| Create and edit a task, move it between statuses | yes, as today | yes | yes | yes |
| Delete a task, or move it to another project | own tasks | any task | any task | any task |
| Change the status columns | no | yes, as a member of the project that owns the set | the same | yes |
| Apply a template with its statuses | no, it maps to the parent's | yes, as a member of the parent | yes | yes |
| Add or remove people, set a role, choose who can see it | no | no | yes | yes |
| Set the lead, move the project, turn a folder into a project | no | no | yes | yes |
| Archive or restore the project | no | no | yes | yes |
| Delete the project | what they created | what they created | yes | yes |
| Rename, describe and set the run state of the project | yes, as today | yes | yes | yes |
| Join an open project, leave a project | join | leave | leave | both |

- **Archive narrows.** Today a view is enough. With the flag on, it follows the delete of the project. The creator of a sub-project keeps both acts, by the owner's words in D-OP-12.
- **Three rules keep the lead only.** They are the approval of agent work (SW-18a), the own apps of a member (SW-45) and the claim scope. A project admin may set the lead and the agent policies of the project, as a lead may today. The timeline records each such write.
- **Everything that D-OP-11 gives to the lead goes to a project admin too.** That includes the agent guidance, the project rules, the agent policies and the authority page, because each one asks `may_write_grant`.
- **An outside agent acts with the rights of its member**, as today (D-OP-12). So the agent of a member may delete a task that its member may delete. The switch `agent-delete` still holds it.
- **The owner of the status set decides** (the design of the owner, 2026-12-23). A person who is a member of a sub-project, and not of the owner of its set, gets 403 for a change of a lane. That person may still give the sub-project a set of its own, or take the parent's back. Such a switch changes the sub-project only. `GET /nodes/{id}/status-set` says both: `may_edit` for the lanes and `may_switch` for the switch.
- **A copy reads only a visible set.** `copy_from` must name a project that the caller can see.

**6. The words.** No refusal and no screen shows `projects:settings:write`. A refusal says who can do the act, and `GET /nodes/{id}/grants` gives the names of the project admins. With the flag off, the server keeps its old answers.

**7. The Members panel.** The project header gets a **Share** button with the avatars of the members. It opens a dialog:

```text
┌──────────────────────────────────────────────────────────┐
│ Share “Website relaunch”                              ✕  │
│ Who can see this project   ( Only members ▾ )            │
│ [ Add people or a group…                ] [Member ▾][Add]│
│ Asha Rao            asha@…              Project admin ▾  │
│ Design team         8 people            Member ▾         │
│ From Marketing (space above)                             │
│ Ravi Kumar          ravi@…              Project admin    │
└──────────────────────────────────────────────────────────┘
```

- "Everyone at <company>" is the `org` grant, and "Only members" is its absence.
- A person whose access comes from a project above shows under the name of that project, read-only. A hidden project above shows as "a space you cannot see" (§14.9 rule 4 of `project_management_app.md`).
- A viewer and a member read the same dialog with no controls. One line names the project admins to ask.
- A personal project has no Share button (D-OP-2).
- Share is also in the row menu of the sidebar, for a space, a folder and a project. On a phone, the "⋯" menu of the project holds Share.
- The row of the project lead has no role picker and no Remove. The lead is a project admin by the lead (rule 3).
- The tree read carries `members_on` while the flag holds the organization. The clients draw Share only then.
- `GET /nodes/{id}/members` (new in PJM-2) is the one read of the dialog. It gives the people and groups of the project, and of each project above it, with the role. A person's name shows also when their access comes from a hidden space. The name of that space never shows (task 3885).
- The dialog asks before a write that takes the reader's own access or their own admin role. The read says which write does (`last_sight`, `last_admin`, `open_last_sight`). The removal of another person has an Undo, which gives the old role back.
- The dialog opens at once and reads the members again each time. A read that fails shows why, with Try again.
- A stray grant on a personal tree, or above a sealed project, never shows as a member.
- It writes through `POST` and `DELETE /nodes/{id}/grants`. A `POST` for a subject that has a grant changes its role. A `POST` with no role keeps the stored role.

**8. The last project admin.** A person who is the last project admin cannot leave, and cannot give up the role. The answer is 409: "Make another person a project admin first." An org admin may still do it.

The check runs on a grant write, and it reads the project and each project above it. It counts an active person with the role `admin`, and a group with that role and an active member.

**9. The sidebar.** The tree read carries `my_role` (`admin`, `member` or null) and `open_to_all` on each node, and `members_on` on the answer. The sidebar draws the nodes with a role, and the projects above them that the person can see.

- **Browse projects** lists the open projects with no role, each with Join. It is an entry at the end of the sidebar tree.
- **Join** writes my own email grant with the role `member`, through `POST /nodes/{id}/grants`. **Leave** removes it, through the `DELETE`. `authority.py` permits a write of one's own `member` grant only where an `org` grant opens the project. It permits the removal of one's own grant always, except for rule 8. A signed agent does neither. The refusals of a personal tree and of a group come first. A Join never lowers a role that exists.
- **The switch.** A person with `data:org:read` gets "My projects | All projects" at the top of the sidebar. It is stored in `user_settings.projects_scope` (one expand migration, R6), and it starts on My projects. It filters the drawn tree and changes no permission.
- **The first visit.** A person with no project reads "You are not in a project yet" with a button to Browse projects.
- A link to a task or a project that I can see opens, also when the sidebar does not draw it.

**10. Assign.** The picker groups the rows as Members, Other people and Agents. A project admin who picks a person from Other people adds them as a member and assigns them, in one transaction. The toast has Undo, which reverses both. A plain member sees Other people greyed, with "Only a project admin can add people".

The server refuses the same act with 403, so a client cannot skip the rule. A person who has a grant already gets no second one.

- **Other people** are the people whom no grant lets into the project. In a project that is open to everyone, each person of the company can open it, so nobody is greyed and nothing is refused. This keeps the rule of today for an open project.
- **Assign to me** always works for a person who can see the task.
- **The doors** are the create of a task, the write of its assignees, the bulk act and the move with an assignee. An import, a recurrence and a workflow keep their rule of today.
- **A signed agent never adds a member.** `tasks._refuse_agent_assignees` stands (MCP-G21).
- A hand-over of the work of a person who leaves (D63) is not touched.
- **One answer.** `authority.assign_scope` answers the picker, the chat card and each door. The chat card names who joins the project, and it refuses a plain member before the card.
- **Undo** puts the assignees back first, and then removes the membership. A move from My tasks waits before it writes, so its Undo cancels both. An assign from the chat has no toast.
- **Undo keeps a membership in use.** The person can get another task of the project by then, or be a project admin. A task that they held before the assign does not count. The toast then says that they stay in the project.
- **Undo of a removal** puts the person back on the task and adds no member. A plain member cannot put back a person who is not in the project.
- **My tasks and the People dashboard** have no Undo of an assign. They say who joined the project, and that Share removes a person.
- **`my_tasks_delegate` and `my_tasks_organize`** ask with a card before a hand-over adds a person (D-OP-9). A hand-over that adds nobody has no card, as today.
- **A task in a project that the caller does not see** keeps the rule of today in the picker and on the card. The write decides.

**11. A new space** starts members-only, and no `org` grant is written. The creator of each new space, project and sub-project gets a grant with the role `admin`. A template does the same. A personal project gets its owner's grant, as today. An import keeps the grant that the member chose on its form, and adds the person who imports as a project admin.

**12. Dark.** `PROJECT_MEMBERS_ORGS` holds the org ids, or `*`. The default is empty. While it does not hold the org, each route gives its answer of today, and a stored role changes nothing.

`flags.project_members_allowed` is the one reader of the flag, and `authority.members_on` asks it for a caller. A reload applies a change (`docs/flag_reload.md`). The flip is OWNER-GATE (`enforcement-flip`).

**13. The end of a role.** A grant names a slug or an address, and it outlives the group or the person. So the act that ends the group or the person ends the grant, in the same transaction.

- **A deleted group** loses each project grant of its slug (`authority.drop_group_grants`). A new group with the same slug starts with no project. A grant to a group, in Share or in an import, locks the row of the group. So it waits for a delete that runs.
- **A removed person** loses each grant on the company projects (`authority.end_person_roles`). The removal, the change of status to `removed` and the purge all call it. A new invitation of the same address gives no old project role.
- **The lead** is a project admin (rule 3). So the lead of a removed person becomes empty, and the timeline of the project records it. The "No lead" finding of Needs attention then shows the project to an org admin. This part runs only while the flag holds the organization.
- **A suspension keeps the roles**, because the person can come back.
- **The personal tree keeps its grants.** The seal closes it (D63), and an unseal gives it back whole.
- **The person's groups stay as they are today.** A removal does not empty them, so a person who comes back is in them again. An org admin sees them in the group.
- The two deletes run in each organization, with the flag on or off.
- **The record.** The timeline of each project gets the line "Revoked" with the subject, as for a normal revoke. The purge also counts the grants.
- **No new role for a removed person (PJM-7).** Share, the join of an assign, a change of lead, and a create by or for that person refuse an address whose account is `removed`, with 422 and "Invite them again first". With the flag off, Share, a change of lead and a create for that person still refuse. An assign and the creator get no role then, so nothing checks them. With the flag on, an import that makes a space also stops when an admin removed its person since the start. An address with no account keeps its rule. The assign picker of a members-only project, with its Suggested group, leaves a removed person out. The chat card of an assign says it before a Confirm.
- **A removal and a new role at the same moment.** Each door locks the account `FOR SHARE` (`authority.removed_among`), and a removal writes the account first. So the second act waits, and no new role stays behind. Share, a change of lead and a create lock the account before the project. An assign in a create or a move holds its project first, because a removal does not lock a project where the person has no role. A purge deletes the account, so an account that vanished during the wait counts as removed. After the purge, the address has no account, and a person can add it as a new address.
- **The order of the locks.** Each of the two acts locks the projects first and then deletes the grants, with the flag on or off. A delete of one project uses the same order, so it cannot deadlock with them. A revoke in Share uses it only with the flag on. A delete of a project with sub-projects locks the parent first, so it can still meet a deadlock. Then the database stops one act, that act changes nothing, and a retry works.
- **Old rows.** This rule cleans nothing that ended before it shipped. The switch-over (§9g.4) clears a lead or a grant of a removed person, and a grant of a group that is gone.

### 9g.4 The switch-over (PJM-5)

`scripts/project_members_switch.py` works on ONE organization at a time. It connects through the tenant session, so RLS bounds each statement.

1. `--org <id>` with no other option is the dry run. It does the work of the apply in one transaction and rolls it back, so its list is the list of the apply. It locks the projects of the company for that moment. It writes nothing. For each project with an `org` grant, it lists:
   - each person that it would add, with the role and the reason
   - each person who would lose sight of the project, with a mark for a person who changed a task there in the last 90 days
   - a warning when the project would have no project admin
   - each person who holds an open task there and may not sign in now, such as an invited person. The run does not add them
   - each team channel whose group stops reading a project. An org admin then gives the group the project in Share
   - each open project under a personal or a sealed project. The run leaves it open, because with no grant it would read as personal
2. `--apply` refuses while the flag does not hold the company. It does the work in one transaction:
   - It adds the active people of the company who worked in the tree of the project in the last 90 days. That means they created a task, were assigned one, or commented.
   - It adds each person who holds an open task there, at any age.
   - It gives the role `admin` to the creator and to the lead of that project, when they are active. The lead of a project below gets the role on that project.
   - It never lowers a role that exists. It never touches a personal project or a sealed one.
   - It removes the `org` grant.
   - It ends the old roles that rule 13 did not reach: a lead or a grant of a removed person, and a grant of a group that is gone. The dry run lists them, and only listed rows go. A personal and a sealed tree keep theirs. An undo does not put them back.
   - It keeps a grant to an address with no account, because an admin may name a person before the invitation. The dry run lists those.
   - It writes an undo record before it commits.
3. `--apply` runs once for each company. A second one refuses, and it names the run. So a project that an admin opens again stays open. After an undo, the company can run it again.
4. `--org <id> --undo <run id>` puts each `org` grant back. `--apply` and `--undo` need `--by <email>`, for the record and the timeline. The record holds the role before and the role written for each row. A row goes back only when its role is still the one that the run wrote. A row stays when it is the only way in, because its project moved into a closed space.

**Where the grant goes.** It goes on the node that holds the `org` grant today, which is the space in most trees. So a person who works in one project of a space keeps the whole space. That is the least loss of access in a one-step change.

This is a supervisor decision of 2026-12-23. The dry run shows it to the owner before each run.

**The undo record** is a table, `pm_member_switch_runs`, tenant-scoped with FORCE RLS (R5). It holds the run id, the org, the time, the person who ran it and the changed rows.

**The order on production.** The dry run and the owner's yes come first. Then flip the flag for the company, and run the job in the same few minutes. Between the two, each open project shows in "Browse projects" and nobody loses access. The job is not dark: it removes access at once. So the Share button and the sidebar must be live before it, and the flag does that.

After the run, "Browse projects" is empty until a project admin opens a project to everyone. Both acts are OWNER-GATE.

### 9g.5 The slices

Rung 1 of this section is "I add a person to my project, and they can do the work there". Rung 2 is "I see only my projects". Rung 3 is "the company moves over".

| Slice | Task | Rung | Scope | Done when | Risk and gate |
|---|---|---|---|---|---|
| **PJM-1** | 6511 | 1 | Server only. Rules 1 to 6, and 8, and the grant of a new lead. The `role` column, the flag, `authority.py`, the four status-set routes, the template statuses, the archive, and `role` on the grant routes | With the flag on, R8 proves each row of the rights table for the four people. With the flag off, each answer is the answer of today. A stray grant on a personal tree, a grant on a sealed tree and a grant of another org give no right | HIGH · AGENT-SAFE, dark |
| **PJM-2** | 6512 | 1 | Rule 7. The Share button, the dialog, and the plain words of `statusSetCopy.ts`, `templates.ts` and `guidance.ts`. The app and the chat read `may_switch` for a switch of a status set, and not `may_edit`. The chat: a role on `grant_access`, and the role in `project_access` | A project admin adds a person, changes the role and removes them, in the app and in the chat. A member reads the names of the project admins. The chat shows a class C card for each write | HIGH UI · AGENT-SAFE, dark |
| **PJM-3** | 6513 | 2 | Rule 9. `my_role` and `open_to_all` on the tree, the sidebar filter, Browse projects, Join and Leave, the switch and its setting | A person who is not an admin sees only their projects. Join adds one, and Leave removes it. An admin moves the switch, and it holds after a reload and on a second device. The chat joins and leaves | HIGH UI · AGENT-SAFE, dark |
| **PJM-4** | 6514 | 1 | Rule 10 | The three groups draw. At each door of rule 10, the add and the assign commit together or not at all, and Undo reverses both. A plain member gets 403 for the same act, and assigns a colleague in an open project. A signed agent adds nobody | HIGH UI · AGENT-SAFE, dark |
| **PJM-5** | 6515 | 3 | Rule 11 and §9g.4 | R8 proves the dry run writes nothing, and the apply adds each class of person. A second apply refuses, and a project that was opened again stays open. An undo keeps a role that changed after the run. A sealed tree, a personal tree and another org are untouched | HIGH · AGENT-SAFE to build. The run and the flip are OWNER-GATE |
| **PJM-6** | 6647 | 3 | Rule 13 | R8 proves the delete of a group and each door that removes a person. A new group or a new invitation gives no old role. Another organization, a suspended person and a personal tree are untouched | HIGH · AGENT-SAFE. Before the first flip |
| **PJM-7** | 6721 | 3 | Rule 13 | R8 proves that Share, an assign, a change of lead and a create refuse a removed person, in sequence and beside an open removal or purge of the account. An address with no account keeps its rule | HIGH · AGENT-SAFE. Before the first flip |
| **PJM-8** | 6744 | 4 | Rule 10 | The message after an assign shows the directory name of each added person, on Projects, My tasks, Calendar and People. With no name it shows the left half of the address (`personDisplayName`) | LOW · AGENT-SAFE. Before the flip |

PJM-2 and PJM-3 depend on PJM-1. PJM-4 depends on PJM-2. PJM-5 depends on PJM-1 only. Its run waits for PJM-2, PJM-3 and the owner's preview of them.

**Out of scope.** A guest from outside the company. A role that can only read. A change of `data:org:read` or of an org role. A change of who sees a task that is assigned to them.

### 9g.6 The answered question of the owner

| # | Question | Answer |
|---|---|---|
| Q-PJM-1 | An agent that a member starts on a task reads the project tree only through an `org` grant or a `group:` grant (H-444 gap 4, owner answer 88bdf55e, `core.run_scope`). After the switch-over most grants name a person. The agent then sees its own task and no other task of the project. Must a grant to the person count for the agent? | Yes, for a team project, while the flag holds the org. The personal space stays out, as today. The owner answered yes on 2026-12-23 (task 6503, answer 1c6ee5c2). PJM-5 builds it |

### 9g.7 Fences

- PJM-1: `tests/unit/test_project_members_r8.py` (new), and `tests/unit/test_projects_write_authority.py`, `test_personal_privacy_r8.py` and `test_projects_tenancy.py` stay green. `test_flag_reload.py` holds the flag.
- PJM-2: a vitest of the dialog rules, `tests/unit/test_chat_parity.py`, and a vitest that no product string holds `projects:settings:write`.
- PJM-3: a vitest of the filter of the tree, and R8 for `my_role`, Join and Leave.
- PJM-4: R8 for the one transaction, and a vitest of the groups.
- PJM-5: `tests/unit/test_project_members_switch_r8.py` (new).
- PJM-6: `tests/unit/test_project_roles_end_r8.py` (new).
- PJM-7: `tests/unit/test_project_removed_person_r8.py` (new).
- PJM-8: `tests/unit/test_project_assign_adds_r8.py` (A13), `src/lib/joinedNotice.test.ts` and `src/app/people/lib/helperReceipt.test.ts` (new).

Each fence is advisory until its slice builds (R7).


## 10. Verification

For OP-1, in `workbench/control_plane`: `npx tsc --noEmit`,
`npx vitest run src/app/projects src/components/ui`, and
`npx playwright test e2e/projects-compact-chrome.spec.ts` with the flag set.

```
cd workbench/control_plane && npx tsc --noEmit && npx vitest run src/app/projects src/app/tasks src/lib/nav.test.ts
uv run pytest tests/unit/test_personal_tree.py
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)" && uv run pytest tests/unit/test_personal_tree.py
```

For OP-1 and OP-2, also run the visual-review skill at 390, 768 and 1280 px.

For §9g (PJM-1 to PJM-5), with a scratch database:

```
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_project_members_r8.py tests/unit/test_projects_write_authority.py tests/unit/test_personal_privacy_r8.py tests/unit/test_projects_tenancy.py
uv run pytest tests/unit/test_project_members_switch_r8.py tests/unit/test_chat_parity.py tests/unit/test_flag_reload.py
```
